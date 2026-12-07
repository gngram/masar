from django.db import migrations, models


TRACEABLE_CATEGORIES = {
    'electronics',
    'electronic',
    'optical',
    'photonic',
    'photonics',
    'sub-assembly',
    'subassembly',
    'system',
    'kit',
}


def forwards_classify_bom_traceability(apps, schema_editor):
    MasterBomComponent = apps.get_model('identity', 'MasterBomComponent')
    for comp in MasterBomComponent.objects.all():
        cat = (comp.category or '').strip().lower()
        # Keep electronic, photonic/optical, and assembly/system/kit items traceable;
        # mark fasteners, mechanical, cables, connectors, and other raw components non-traceable.
        is_traceable = cat in TRACEABLE_CATEGORIES
        if comp.is_traceable != is_traceable:
            comp.is_traceable = is_traceable
            comp.save(update_fields=['is_traceable'])


def backwards_noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('identity', '0013_unify_component_test_properties'),
    ]

    operations = [
        migrations.AddField(
            model_name='masterbomcomponent',
            name='is_traceable',
            field=models.BooleanField(default=True),
        ),
        migrations.RunPython(
            forwards_classify_bom_traceability,
            backwards_noop,
        ),
    ]
