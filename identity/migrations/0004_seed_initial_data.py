# Generated manually for Masar initial bootstrap data seeding
from django.db import migrations

def seed_data(apps, schema_editor):
    from identity.seed import seed_initial_data
    seed_initial_data(apps=apps)

def unseed_data(apps, schema_editor):
    pass

class Migration(migrations.Migration):

    dependencies = [
        ('identity', '0003_pipelinestage_output_items'),
        ('customization', '0004_componentpropertydefinition_production_unit_and_more'),
    ]

    operations = [
        migrations.RunPython(seed_data, reverse_code=unseed_data),
    ]
