from django.conf import settings
from django.db import models

from modules.organizations.models import Organization
from modules.roles.models import Role


class Profile(models.Model):
    DOWNLOAD_INHERIT = 'inherit'
    DOWNLOAD_ALLOW = 'allow'
    DOWNLOAD_BLOCK = 'block'
    DOWNLOAD_ACCESS_CHOICES = [
        (DOWNLOAD_INHERIT, 'Same as organisation'),
        (DOWNLOAD_ALLOW, 'Allow downloads'),
        (DOWNLOAD_BLOCK, 'Block downloads'),
    ]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    photo = models.ImageField(upload_to='users/photos/', blank=True, null=True)
    title = models.CharField(max_length=150, blank=True, help_text="Byline title shown on authored reports, e.g. \"Head of Research\".")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, null=True, blank=True, related_name='profiles')
    organizations = models.ManyToManyField(Organization, blank=True, related_name='members')
    is_author = models.BooleanField(default=True, help_text="Whether this user is featured in the Taxonomy authors list.")
    download_access = models.CharField(
        max_length=10, choices=DOWNLOAD_ACCESS_CHOICES, default=DOWNLOAD_INHERIT,
        help_text='Whether this client user may download report files. "Same as organisation" follows '
                  'the organisation setting.',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.user.get_username()} ({self.role.name if self.role else "No role"})'

    @property
    def is_internal(self):
        return bool(self.role and self.role.is_internal)

    def can_download_files(self):
        """Internal staff always can. A per-user Allow/Block wins; otherwise the user may
        download when any of their active organisations allows it (or they have none)."""
        if self.is_internal or self.download_access == self.DOWNLOAD_ALLOW:
            return True
        if self.download_access == self.DOWNLOAD_BLOCK:
            return False
        orgs = self.organizations.filter(is_active=True)
        if not orgs.exists():
            return True
        return orgs.filter(allow_downloads=True).exists()


class ActivityLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='activity_logs'
    )
    action = models.CharField(max_length=255)
    target = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        who = self.actor.get_username() if self.actor else 'System'
        return f'{who}: {self.action} {self.target}'.strip()
