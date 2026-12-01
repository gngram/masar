from django.db import migrations, models

def migrate_part_parameters(apps, schema_editor):
    try:
        PartParameter = apps.get_model('part', 'PartParameter')
        Part = apps.get_model('part', 'Part')
        for part in Part.objects.all():
            params = list(PartParameter.objects.filter(part=part).values('name', 'value', 'units'))
            if params:
                part.parameters = params
                part.save()
    except Exception:
        pass


class Migration(migrations.Migration):

    dependencies = [
        ('part', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='part',
            name='parameters',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.RunPython(migrate_part_parameters, migrations.RunPython.noop),
        migrations.DeleteModel(
            name='PartParameter',
        ),
    ]
