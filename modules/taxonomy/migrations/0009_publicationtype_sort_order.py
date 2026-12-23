from django.db import migrations, models

# Publication types are listed by frequency: Daily first, then Weekly, Monthly, ...
# Types not listed here keep the default (100) and sort after these, by name.
SORT_ORDER = {
    'daily-note': 10,
    'weekly-insight': 20,
    'monthly-digest': 30,
    'quarterly-review': 40,
    'annual-outlook': 50,
    'special-report': 60,
}


def set_sort_order(apps, schema_editor):
    PublicationType = apps.get_model('taxonomy', 'PublicationType')
    for slug, order in SORT_ORDER.items():
        PublicationType.objects.filter(slug=slug).update(sort_order=order)


class Migration(migrations.Migration):

    dependencies = [
        ('taxonomy', '0008_seed_exclusive_reports_series_name'),
    ]

    operations = [
        migrations.AddField(
            model_name='publicationtype',
            name='sort_order',
            field=models.PositiveSmallIntegerField(
                default=100, help_text='Lower numbers are listed first (Daily, Weekly, Monthly, ...).'
            ),
        ),
        migrations.AlterModelOptions(
            name='publicationtype',
            options={'ordering': ['sort_order', 'name']},
        ),
        migrations.RunPython(set_sort_order, migrations.RunPython.noop),
    ]
