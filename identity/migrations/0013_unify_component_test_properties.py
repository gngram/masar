from django.db import migrations


REMOVED_TEST_PROPERTY_KEYS = {
    # Incoming component-level tests (ITP-01.02)
    'visual_dimensional_check',
    'functional_performance_check',
    'thermal_stability',
    'insertion_loss_db',
    'return_loss_db',
    'connector_endface_inspection',
    'pm_fibre_extinction_ratio_db',
    'optical_power',
    'supplier_test_report_reviewed',
    'supplier_test_report_ref',
    # Sub-assembly test (ITP-03.01..10)
    'subassembly_inspection_result',
    # Main assembly test / photo (ITP-04.01..02)
    'pre_lid_function_check',
    'endface_photo_record',
    # Calibration & alignment tests (ITP-05)
    'calibration_procedure_ref',
    'calibration_result',
    'clock_tuning_drift_check',
    'piezo_best_fidelity_setting',
    # Production & safety tests (ITP-06.01..03)
    'golden_unit_status',
    'equipment_calibration_status',
    'test_station_safety_cert',
    'esd_workstation_verified',
    'test_procedure_rev',
    'production_test_result',
    'protective_bonding_resistance_ohm',
    'electric_strength_test',
    'laser_safety_verified',
}

UNIFIED_TEST_PROPERTIES = [
    {
        'param_key': 'test_status',
        'name': 'Test Status',
        'data_type': 'SELECT',
        'default_value': 'NOT_TESTED',
        'options': ['PASSED', 'FAILED', 'NOT_TESTED'],
        'is_required': True,
        'is_critical': True,
        'description': 'Component / unit test verdict status (PASSED, FAILED, NOT_TESTED).',
    },
    {
        'param_key': 'test_reference',
        'name': 'Test Reference',
        'data_type': 'TEXT',
        'default_value': '',
        'options': [],
        'is_required': False,
        'is_critical': False,
        'description': 'Reference ID or link to the external test report or test record.',
    },
]


def _replace_keys(keys):
    if not isinstance(keys, list):
        return keys, False
    had_removed = any(k in REMOVED_TEST_PROPERTY_KEYS for k in keys)
    if not had_removed:
        return keys, False
    cleaned = [k for k in keys if k not in REMOVED_TEST_PROPERTY_KEYS]
    for new_key in ('test_status', 'test_reference'):
        if new_key not in cleaned:
            cleaned.append(new_key)
    return cleaned, True


def forwards_unify_component_test_properties(apps, schema_editor):
    TrackingParameter = apps.get_model('identity', 'TrackingParameter')
    PipelineStage = apps.get_model('identity', 'PipelineStage')
    ProductionUnit = apps.get_model('identity', 'ProductionUnit')

    # 1. Remove fragmented test properties from COMPONENT_PROPERTY catalog
    TrackingParameter.objects.filter(
        param_type='COMPONENT_PROPERTY',
        param_key__in=REMOVED_TEST_PROPERTY_KEYS,
    ).delete()

    # 2. Ensure unified test_status and test_reference exist for every PU (or global if no PUs)
    pus = list(ProductionUnit.objects.all())
    targets = pus if pus else [None]
    for pu in targets:
        for spec in UNIFIED_TEST_PROPERTIES:
            TrackingParameter.objects.update_or_create(
                production_unit=pu,
                param_key=spec['param_key'],
                param_type='COMPONENT_PROPERTY',
                defaults={
                    'name': spec['name'],
                    'data_type': spec['data_type'],
                    'default_value': spec['default_value'],
                    'options': spec['options'],
                    'is_required': spec['is_required'],
                    'is_critical': spec['is_critical'],
                    'description': spec['description'],
                },
            )

    # 3. Replace removed keys in all PipelineStage assigned_parameters & mutable_parameters
    for stage in PipelineStage.objects.all():
        new_assigned, changed_a = _replace_keys(stage.assigned_parameters or [])
        new_mutable, changed_m = _replace_keys(stage.mutable_parameters or [])
        if changed_a or changed_m:
            stage.assigned_parameters = new_assigned
            stage.mutable_parameters = new_mutable
            stage.save(update_fields=['assigned_parameters', 'mutable_parameters'])


def backwards_noop(apps, schema_editor):
    # Destructive consolidation of 26 legacy test fields is not automatically reversible.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('identity', '0012_stagefinishedproduct_reservation_fields'),
    ]

    operations = [
        migrations.RunPython(
            forwards_unify_component_test_properties,
            backwards_noop,
        ),
    ]
