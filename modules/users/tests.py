import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from pypdf import PdfWriter

from modules.organizations.models import Organization
from modules.reports.models import Report
from modules.roles.models import Role
from modules.users.models import Profile

TEMP_MEDIA = tempfile.mkdtemp()


def _pdf_file(name='attachment.pdf'):
    buf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(buf)
    return SimpleUploadedFile(name, buf.getvalue(), content_type='application/pdf')


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class ClientDownloadAccessTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def setUp(self):
        User = get_user_model()
        self.client_role = Role.objects.get(slug='client-user')
        self.super_role = Role.objects.get(slug='super-admin')

        self.org = Organization.objects.create(name='Acme Capital')
        self.client_user = User.objects.create_user('client', 'client@example.com', 'pass')
        self.client_user.profile.role = self.client_role
        self.client_user.profile.save()
        self.client_user.profile.organizations.add(self.org)

        self.super_admin = User.objects.create_user('super', 'super@example.com', 'pass')
        self.super_admin.profile.role = self.super_role
        self.super_admin.profile.save()

        self.report = Report.objects.create(
            title='Rates outlook',
            status=Report.STATUS_PUBLISHED,
            published_at=timezone.now(),
            content_type=Report.CONTENT_TEXT,
            body='<p>Body</p>',
            article_attachment=_pdf_file(),
            author=self.super_admin,
        )

    def _set(self, org_allows, user_access):
        self.org.allow_downloads = org_allows
        self.org.save()
        profile = Profile.objects.get(user=self.client_user)
        profile.download_access = user_access
        profile.save()
        return profile

    # --- permission rule -------------------------------------------------------------

    def test_permission_matrix(self):
        cases = [
            (True, Profile.DOWNLOAD_INHERIT, True),
            (False, Profile.DOWNLOAD_INHERIT, False),
            (False, Profile.DOWNLOAD_ALLOW, True),   # enable just this user
            (True, Profile.DOWNLOAD_BLOCK, False),   # block just this user
            (False, Profile.DOWNLOAD_BLOCK, False),
            (True, Profile.DOWNLOAD_ALLOW, True),
        ]
        for org_allows, access, expected in cases:
            with self.subTest(org_allows=org_allows, access=access):
                self.assertEqual(self._set(org_allows, access).can_download_files(), expected)

    def test_defaults_keep_current_behaviour(self):
        self.assertTrue(Organization.objects.create(name='New Org').allow_downloads)
        self.assertEqual(Profile.objects.get(user=self.client_user).download_access, Profile.DOWNLOAD_INHERIT)
        self.assertTrue(self.client_user.profile.can_download_files())

    def test_any_allowing_organisation_is_enough(self):
        self._set(False, Profile.DOWNLOAD_INHERIT)
        other = Organization.objects.create(name='Other Org', allow_downloads=True)
        self.client_user.profile.organizations.add(other)
        self.assertTrue(Profile.objects.get(user=self.client_user).can_download_files())

    def test_inactive_allowing_organisation_does_not_count(self):
        self._set(False, Profile.DOWNLOAD_INHERIT)
        other = Organization.objects.create(name='Old Org', allow_downloads=True, is_active=False)
        self.client_user.profile.organizations.add(other)
        self.assertFalse(Profile.objects.get(user=self.client_user).can_download_files())

    def test_staff_can_always_download(self):
        profile = Profile.objects.get(user=self.super_admin)
        profile.download_access = Profile.DOWNLOAD_BLOCK
        profile.save()
        self.assertTrue(profile.can_download_files())

    # --- report page -------------------------------------------------------------------

    def _report_page(self):
        self.client.force_login(self.client_user)
        response = self.client.get(reverse('client_report_detail', args=[self.report.id]))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_report_page_shows_download_when_allowed(self):
        self._set(True, Profile.DOWNLOAD_INHERIT)
        html = self._report_page()
        self.assertIn('Download PDF', html)
        self.assertIn(' download ', html)
        # Normal browser viewer; no read-only canvas viewer.
        self.assertNotIn('id="pdf-viewer-pages"', html)

    def test_report_page_hides_download_when_organisation_off(self):
        self._set(False, Profile.DOWNLOAD_INHERIT)
        html = self._report_page()
        self.assertNotIn('Download PDF', html)
        self.assertNotIn(' download ', html)
        # Reading online still works, through the read-only pdf.js viewer (no browser toolbar).
        self.assertIn('View PDF', html)
        self.assertIn('id="pdf-viewer-pages"', html)
        self.assertIn('pdf.min.js', html)
        self.assertIn('const canDownload = false;', html)

    def test_report_page_user_allow_overrides_organisation_off(self):
        self._set(False, Profile.DOWNLOAD_ALLOW)
        self.assertIn('Download PDF', self._report_page())

    def test_report_page_user_block_overrides_organisation_on(self):
        self._set(True, Profile.DOWNLOAD_BLOCK)
        self.assertNotIn('Download PDF', self._report_page())

    # --- admin forms -------------------------------------------------------------------

    def test_organisation_form_saves_allow_downloads(self):
        self.client.force_login(self.super_admin)
        url = reverse('organization_edit', args=[self.org.id])
        page = self.client.get(url).content.decode()
        self.assertIn('Allow Downloads', page)
        response = self.client.post(url, {
            'name': self.org.name, 'theme': Organization.THEME_CLASSIC, 'is_active': 'on',
            # allow_downloads left unticked -> off
        })
        self.assertEqual(response.status_code, 302)
        self.org.refresh_from_db()
        self.assertFalse(self.org.allow_downloads)

    def test_user_form_saves_download_access(self):
        self.client.force_login(self.super_admin)
        url = reverse('user_edit', args=[self.client_user.id])
        page = self.client.get(url).content.decode()
        self.assertIn('File downloads', page)
        response = self.client.post(url, {
            'first_name': 'Client', 'last_name': 'User', 'email': 'client@example.com',
            'role': self.client_role.id, 'organizations': [self.org.id],
            'download_access': Profile.DOWNLOAD_ALLOW,
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Profile.objects.get(user=self.client_user).download_access, Profile.DOWNLOAD_ALLOW)
