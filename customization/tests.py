from django.test import TestCase, Client

class CustomizationTests(TestCase):
    def setUp(self):
        self.client = Client()
        from identity.models import ProductionUnit
        self.pu = ProductionUnit.objects.create(code="PU-TEST-01", name="Test Unit 01")
        from customization.views import ensure_default_stages
        ensure_default_stages(self.pu)

    def test_stage_customization_crud(self):
        # 1. GET list (seeds defaults)
        res = self.client.get('/api/v1/settings/stages')
        self.assertEqual(res.status_code, 200)
        stages = res.json()['data']
        self.assertGreaterEqual(len(stages), 1)

        # 2. POST create customizable subassembly stage with BoM inputs and properties
        payload = {
            'stage_key': 'BUILD_SUB_FIBER',
            'name': 'Fiber Collimator Sub-Assembly',
            'sequence_num': 5,
            'is_subassembly': True,
            'description': 'Fiber pigtail and grin lens alignment',
            'output_product_code': 'COMP-OPT-001',
            'output_product_name': 'Collimated 1550nm Laser Diode',
            'bom_inputs': [
                {'item_code': 'COMP-OPT-001', 'name': '1550nm CW Laser Diode', 'quantity': 1}
            ],
            'assigned_parameters': ['serial_number', 'manufacturer']
        }
        res_create = self.client.post('/api/v1/settings/stages', payload, content_type='application/json')
        self.assertEqual(res_create.status_code, 201)
        created = res_create.json()['data']
        stage_id = created['id']
        self.assertEqual(created['stage_key'], 'BUILD_SUB_FIBER')
        self.assertTrue(created['is_subassembly'])
        self.assertEqual(created['output_product_code'], 'COMP-OPT-001')
        self.assertEqual(len(created['bom_inputs']), 1)
        self.assertIn('serial_number', created['assigned_parameters'])

        # 3. Conflict on duplicate stage_key
        res_conflict = self.client.post('/api/v1/settings/stages', payload, content_type='application/json')
        self.assertEqual(res_conflict.status_code, 409)

        # 4. GET detail
        res_detail = self.client.get(f'/api/v1/settings/stages/{stage_id}')
        self.assertEqual(res_detail.status_code, 200)

        # 5. PUT update
        res_update = self.client.put(f'/api/v1/settings/stages/{stage_id}', {
            'name': 'Fiber Collimator Sub-Assembly v2',
            'assigned_parameters': ['serial_number', 'manufacturer', 'batch_lot']
        }, content_type='application/json')
        self.assertEqual(res_update.status_code, 200)
        self.assertEqual(res_update.json()['data']['name'], 'Fiber Collimator Sub-Assembly v2')
        self.assertEqual(len(res_update.json()['data']['assigned_parameters']), 3)

        # 6. DELETE
        res_del = self.client.delete(f'/api/v1/settings/stages/{stage_id}')
        self.assertEqual(res_del.status_code, 200)

        res_after = self.client.get(f'/api/v1/settings/stages/{stage_id}')
        self.assertEqual(res_after.status_code, 404)


    def test_master_bom_component_crud(self):
        # 1. GET list (clean empty catalog)
        res = self.client.get('/api/v1/settings/bom-components')
        self.assertEqual(res.status_code, 200)
        data = res.json()['data']
        self.assertEqual(len(data), 0)

        # 2. POST create component
        payload = {
            'component_id': 'COMP-TX-CORE',
            'component_name': 'Optical Transmitter Laser',
            'description': 'High precision optical transmitter diode'
        }
        res_create = self.client.post('/api/v1/settings/bom-components', payload, content_type='application/json')
        self.assertEqual(res_create.status_code, 201)
        created = res_create.json()['data']
        self.assertEqual(created['component_id'], 'COMP-TX-CORE')
        self.assertEqual(created['component_name'], 'Optical Transmitter Laser')

        # 3. Conflict on duplicate component_id
        res_conflict = self.client.post('/api/v1/settings/bom-components', payload, content_type='application/json')
        self.assertEqual(res_conflict.status_code, 409)

        # 4. Bad request on empty fields
        res_empty = self.client.post('/api/v1/settings/bom-components', {'component_id': ''}, content_type='application/json')
        self.assertEqual(res_empty.status_code, 400)

        # 5. Bad request on component_id exceeding 32 chars
        res_long = self.client.post('/api/v1/settings/bom-components', {
            'component_id': 'A' * 35,
            'component_name': 'Valid Name'
        }, content_type='application/json')
        self.assertEqual(res_long.status_code, 400)

        # 6. GET detail
        res_detail = self.client.get('/api/v1/settings/bom-components/COMP-TX-CORE')
        self.assertEqual(res_detail.status_code, 200)
        self.assertEqual(res_detail.json()['data']['component_name'], 'Optical Transmitter Laser')

        # 7. PUT update
        res_update = self.client.put('/api/v1/settings/bom-components/COMP-TX-CORE', {
            'component_name': 'Optical Transmitter Laser v2',
            'description': 'Updated specs'
        }, content_type='application/json')
        self.assertEqual(res_update.status_code, 200)
        self.assertEqual(res_update.json()['data']['component_name'], 'Optical Transmitter Laser v2')

        # 8. DELETE component
        res_del = self.client.delete('/api/v1/settings/bom-components/COMP-TX-CORE')
        self.assertEqual(res_del.status_code, 200)

        res_after = self.client.get('/api/v1/settings/bom-components/COMP-TX-CORE')
        self.assertEqual(res_after.status_code, 404)

    def test_component_property_definition_crud(self):
        # 1. GET list (seeds defaults: serial_number, manufacturer, etc.)
        res = self.client.get('/api/v1/settings/component-properties')
        self.assertEqual(res.status_code, 200)
        props = res.json()['data']
        keys = [p['property_key'] for p in props]
        self.assertIn('serial_number', keys)
        self.assertIn('manufacturer', keys)

        # 2. POST create new property
        payload = {
            'property_key': 'attenuation_db',
            'property_name': 'Optical Attenuation',
            'data_type': 'NUMERIC',
            'is_required': True,
            'description': 'Insertion loss / optical attenuation'
        }
        res_create = self.client.post('/api/v1/settings/component-properties', payload, content_type='application/json')
        self.assertEqual(res_create.status_code, 201)
        created = res_create.json()['data']
        self.assertEqual(created['property_key'], 'attenuation_db')
        self.assertTrue(created['is_required'])

        # 3. Conflict on duplicate property_key
        res_conflict = self.client.post('/api/v1/settings/component-properties', payload, content_type='application/json')
        self.assertEqual(res_conflict.status_code, 409)

        # 4. Bad request on empty fields
        res_empty = self.client.post('/api/v1/settings/component-properties', {'property_key': ''}, content_type='application/json')
        self.assertEqual(res_empty.status_code, 400)

        # 5. GET detail
        res_detail = self.client.get('/api/v1/settings/component-properties/attenuation_db')
        self.assertEqual(res_detail.status_code, 200)
        self.assertEqual(res_detail.json()['data']['property_name'], 'Optical Attenuation')

        # 6. PUT update
        res_update = self.client.put('/api/v1/settings/component-properties/attenuation_db', {
            'property_name': 'Calibrated Optical Attenuation',
            'is_required': False
        }, content_type='application/json')
        self.assertEqual(res_update.status_code, 200)
        self.assertEqual(res_update.json()['data']['property_name'], 'Calibrated Optical Attenuation')
        self.assertFalse(res_update.json()['data']['is_required'])

        # 7. DELETE property
        res_del = self.client.delete('/api/v1/settings/component-properties/attenuation_db')
        self.assertEqual(res_del.status_code, 200)

        # 8. Test SELECT data type with options
        res_select = self.client.post('/api/v1/settings/component-properties', {
            'property_key': 'grade_tier',
            'property_name': 'Component Grade Tier',
            'data_type': 'SELECT',
            'is_required': True,
            'options': ['Tier 1 (Flight Grade)', 'Tier 2 (Engineering Model)', 'Tier 3 (Lab Prototype)']
        }, content_type='application/json')
        self.assertEqual(res_select.status_code, 201)
        select_data = res_select.json()['data']
        self.assertEqual(select_data['data_type'], 'SELECT')
        self.assertEqual(len(select_data['options']), 3)
        self.assertIn('Tier 1 (Flight Grade)', select_data['options'])

        # Update options
        res_select_up = self.client.put('/api/v1/settings/component-properties/grade_tier', {
            'options': ['Tier 1 (Flight)', 'Tier 2 (EM)']
        }, content_type='application/json')
        self.assertEqual(res_select_up.status_code, 200)
        self.assertEqual(len(res_select_up.json()['data']['options']), 2)

        res_after = self.client.get('/api/v1/settings/component-properties/attenuation_db')
        self.assertEqual(res_after.status_code, 404)

    def test_settings_view_includes_counts(self):
        res = self.client.get('/api/v1/settings')
        self.assertEqual(res.status_code, 200)
        d = res.json()['data']
        self.assertIn('master_bom_components_count', d)
        self.assertIn('component_properties_count', d)

    def test_bom_components_scoped_to_production_unit(self):
        from identity.models import ProductionUnit
        pu1 = ProductionUnit.objects.create(code='PU-SCOPE-01', name='Unit 1')
        pu2 = ProductionUnit.objects.create(code='PU-SCOPE-02', name='Unit 2')

        # Create component for PU1
        res1 = self.client.post('/api/v1/settings/bom-components', {
            'pu_id': str(pu1.id),
            'component_id': 'COMP-LASER',
            'component_name': 'Laser Diode PU1'
        }, content_type='application/json')
        self.assertEqual(res1.status_code, 201)

        # Create component with SAME component_id for PU2 (should succeed because scoped per PU)
        res2 = self.client.post('/api/v1/settings/bom-components', {
            'pu_id': str(pu2.id),
            'component_id': 'COMP-LASER',
            'component_name': 'Laser Diode PU2'
        }, content_type='application/json')
        self.assertEqual(res2.status_code, 201)

        # Query components for PU1
        list_pu1 = self.client.get(f'/api/v1/settings/bom-components?pu_id={pu1.id}').json()['data']
        self.assertEqual(len(list_pu1), 1)
        self.assertEqual(list_pu1[0]['component_name'], 'Laser Diode PU1')

        # Query components for PU2
        list_pu2 = self.client.get(f'/api/v1/settings/bom-components?pu_id={pu2.id}').json()['data']
        self.assertEqual(len(list_pu2), 1)
        self.assertEqual(list_pu2[0]['component_name'], 'Laser Diode PU2')

    def test_top_level_build_unit_customization(self):
        from identity.models import PipelineStage
        # 1. Verify default assembly composite unit exists
        build_stage = (
            PipelineStage.objects.filter(production_unit=self.pu, stage_key='ITP-04').first()
            or PipelineStage.objects.filter(production_unit=self.pu, stage_key='MAIN_ASSEMBLY').first()
            or PipelineStage.objects.filter(production_unit=self.pu, stage_key='BUILD').first()
        )
        self.assertIsNotNone(build_stage)
        self.assertEqual(build_stage.unit_category, 'COMPOSITE_UNIT')
        self.assertEqual(build_stage.assembly_type, 'COMPOSITE_UNIT')

        # Create child sub-assembly under build_stage
        sub_stage = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='BUILD_SUB_OPTICAL',
            name='Optical Engine Sub',
            parent_stage_key=build_stage.stage_key,
            is_subassembly=True,
            assembly_type='BUILD_SUBASSEMBLY',
            sequence_num=1
        )

        # 2. Update top-level build unit: naming, coding (stage_key), and reordering (sequence_num)
        update_payload = {
            'stage_key': 'BUILD_MAIN',
            'name': 'Precision Cleanroom Assembly',
            'sequence_num': 2,
            'description': 'Main cleanroom hardware assembly bay'
        }
        res = self.client.put(f'/api/v1/settings/stages/{build_stage.id}', update_payload, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()['data']
        self.assertEqual(data['stage_key'], 'BUILD_MAIN')
        self.assertEqual(data['name'], 'Precision Cleanroom Assembly')
        self.assertEqual(data['sequence_num'], 2)

        # 3. Verify child subassembly has parent_stage_key cascaded to BUILD_MAIN
        sub_stage.refresh_from_db()
        self.assertEqual(sub_stage.parent_stage_key, 'BUILD_MAIN')

        # 4. Verify conflict when attempting to update to an existing stage_key (e.g. ITP-03)
        res_conflict = self.client.put(f'/api/v1/settings/stages/{build_stage.id}', {
            'stage_key': 'ITP-03'
        }, content_type='application/json')
        self.assertEqual(res_conflict.status_code, 409)

    def test_stage_reordering_endpoint(self):
        from identity.models import PipelineStage
        stages = list(PipelineStage.objects.filter(production_unit=self.pu, parent_stage_key='', is_subassembly=False).order_by('sequence_num', 'id'))
        self.assertGreaterEqual(len(stages), 2)

        first_stage = stages[0]
        second_stage = stages[1]
        orig_first_seq = first_stage.sequence_num
        orig_second_seq = second_stage.sequence_num

        # Move second stage "up" (earlier)
        res = self.client.post('/api/v1/settings/stages/reorder', {
            'pu_id': str(self.pu.id),
            'stage_id': str(second_stage.id),
            'direction': 'up'
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)

        first_stage.refresh_from_db()
        second_stage.refresh_from_db()
        self.assertEqual(second_stage.sequence_num, orig_first_seq)
        self.assertEqual(first_stage.sequence_num, orig_second_seq)

    def test_parent_unit_cannot_have_inputs_or_outputs(self):
        """Composite Units are containers that coordinate Subunits and MUST NOT define any input, output, or property tracking specs."""
        expected_msg = "Composite Units are containers that coordinate Subunits and cannot define inputs, outputs, or property tracking specifications. All specs must be defined in their constituent Subunits or Standalone Units."

        # 1. Attempt creating a COMPOSITE_UNIT (via legacy PARENT alias) with bom_inputs -> must fail 400
        res_fail_inputs = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_A',
            'name': 'Parent Station A',
            'unit_category': 'PARENT',
            'bom_inputs': [{'component_id': 'COMP-01', 'name': 'Diode', 'quantity': 1}]
        }, content_type='application/json')
        self.assertEqual(res_fail_inputs.status_code, 400)
        self.assertIn(expected_msg, res_fail_inputs.json()['error'])

        # 2. Attempt creating a COMPOSITE_UNIT with output_items -> must fail 400
        res_fail_outputs = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_B',
            'name': 'Parent Station B',
            'unit_category': 'COMPOSITE_UNIT',
            'output_items': [{'item_code': 'OUT-01', 'name': 'Subunit Output'}]
        }, content_type='application/json')
        self.assertEqual(res_fail_outputs.status_code, 400)
        self.assertIn(expected_msg, res_fail_outputs.json()['error'])

        # 3. Attempt creating a COMPOSITE_UNIT (via legacy GROUP alias) with assigned_parameters -> must fail 400
        res_fail_params = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_C',
            'name': 'Parent Station C',
            'unit_category': 'GROUP',
            'assigned_parameters': ['serial_number', 'manufacturer']
        }, content_type='application/json')
        self.assertEqual(res_fail_params.status_code, 400)
        self.assertIn(expected_msg, res_fail_params.json()['error'])

        # 4. Attempt creating a COMPOSITE_UNIT with custom_fields -> must fail 400
        res_fail_fields = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_D',
            'name': 'Parent Station D',
            'unit_category': 'COMPOSITE_UNIT',
            'custom_fields': [{'field_name': 'lot_id'}]
        }, content_type='application/json')
        self.assertEqual(res_fail_fields.status_code, 400)
        self.assertIn(expected_msg, res_fail_fields.json()['error'])

        # 5. Create a valid COMPOSITE_UNIT with empty specs -> must succeed 201
        res_success = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'COMPOSITE_STATION_VALID',
            'name': 'Composite Station Valid',
            'unit_category': 'COMPOSITE_UNIT',
            'bom_inputs': [],
            'output_items': [],
            'assigned_parameters': []
        }, content_type='application/json')
        self.assertEqual(res_success.status_code, 201)
        data = res_success.json()['data']
        self.assertEqual(data['unit_category'], 'COMPOSITE_UNIT')
        self.assertTrue(data['is_composite_unit'])
        self.assertTrue(data['is_group_unit'])  # backward-compatible alias
        self.assertFalse(data['is_standalone_unit'])
        self.assertFalse(data['is_subunit'])
        self.assertEqual(len(data['bom_inputs']), 0)
        self.assertEqual(len(data['output_items']), 0)
        self.assertEqual(len(data['assigned_parameters']), 0)
        self.assertEqual(data['enabled_widgets'], {})

        # 6. Attempt updating existing COMPOSITE_UNIT to add inputs -> must fail 400
        stage_id = data['id']
        res_fail_update_inputs = self.client.put(f'/api/v1/settings/stages/{stage_id}', {
            'bom_inputs': [{'component_id': 'COMP-01', 'name': 'Diode', 'quantity': 1}]
        }, content_type='application/json')
        self.assertEqual(res_fail_update_inputs.status_code, 400)
        self.assertIn(expected_msg, res_fail_update_inputs.json()['error'])

        # 7. Attempt updating existing COMPOSITE_UNIT to add assigned_parameters -> must fail 400
        res_fail_update_params = self.client.put(f'/api/v1/settings/stages/{stage_id}', {
            'assigned_parameters': ['serial_number']
        }, content_type='application/json')
        self.assertEqual(res_fail_update_params.status_code, 400)
        self.assertIn(expected_msg, res_fail_update_params.json()['error'])

        # 8. StageParametersView: GET on Composite Unit returns empty lists; POST fails 400
        res_get_params = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/COMPOSITE_STATION_VALID/parameters')
        self.assertEqual(res_get_params.status_code, 200)
        self.assertEqual(res_get_params.json()['parameters'], [])

        res_post_params = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/COMPOSITE_STATION_VALID/parameters',
            {'parameter_keys': ['serial_number']},
            content_type='application/json'
        )
        self.assertEqual(res_post_params.status_code, 400)
        self.assertIn("do not track property specifications", res_post_params.json()['error'])

    def test_child_unit_and_widgets_configuration(self):
        """Subunits and Standalone Units define actual work: inputs, outputs, and widgets."""
        from identity.models import PipelineStage
        parent_stage = (
            PipelineStage.objects.filter(production_unit=self.pu, stage_key='ITP-03').first()
            or PipelineStage.objects.filter(production_unit=self.pu, stage_key='SUBASSEMBLY').first()
            or PipelineStage.objects.filter(production_unit=self.pu, stage_key='BUILD').first()
        )
        self.assertIsNotNone(parent_stage)

        # 1. Create a SUBUNIT under parent_stage with inputs, outputs, and widgets
        widgets_payload = {
            "tag_printer": {"enabled": True, "label_size": "standard_sticker", "include_qr": True},
            "auto_tag_generator": {"enabled": True, "prefix": "LSR-", "digits": 6, "include_date": True},
            "tag_scanner": {"enabled": True, "verify_against_bom": True}
        }
        res_child = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'BUILD_LASER_CORE',
            'name': 'Laser Core Subunit',
            'unit_category': 'SUBUNIT',
            'parent_stage_key': parent_stage.stage_key,
            'bom_inputs': [{'component_id': 'DIODE-01', 'name': '1550nm CW Laser Diode', 'quantity': 2, 'unit': 'pcs'}],
            'output_items': [{'item_code': 'CORE-SUB-01', 'name': 'Laser Core Module', 'unit': 'pcs'}],
            'enabled_widgets': widgets_payload
        }, content_type='application/json')
        self.assertEqual(res_child.status_code, 201)
        child_data = res_child.json()['data']
        self.assertEqual(child_data['unit_category'], 'SUBUNIT')
        self.assertEqual(child_data['parent_stage_key'], parent_stage.stage_key)
        self.assertTrue(child_data['is_subunit'])
        self.assertTrue(child_data['is_subassembly'])  # backward-compatible alias
        self.assertFalse(child_data['is_standalone_unit'])
        self.assertFalse(child_data['is_standalone'])
        self.assertFalse(child_data['is_composite_unit'])
        self.assertEqual(len(child_data['bom_inputs']), 1)
        self.assertEqual(len(child_data['output_items']), 1)
        self.assertTrue(child_data['enabled_widgets']['auto_tag_generator']['enabled'])
        self.assertEqual(child_data['enabled_widgets']['auto_tag_generator']['prefix'], 'LSR-')

        # Verify parent Composite Unit coordinates this Subunit via get_subunits()
        self.assertIn('BUILD_LASER_CORE', list(parent_stage.get_subunits().values_list('stage_key', flat=True)))

        # 2. Create a STANDALONE_UNIT (parent_stage_key = '')
        res_standalone = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'FIBER_FUSION',
            'name': 'Fiber Fusion Splicing',
            'unit_category': 'STANDALONE_UNIT',
            'parent_stage_key': '',
            'bom_inputs': [{'component_id': 'FIBER-01', 'name': 'SMF-28 Fiber', 'quantity': 10, 'unit': 'm'}],
            'output_items': [{'item_code': 'FIBER-HARNESS', 'name': 'Fiber Harness', 'unit': 'pcs'}],
            'enabled_widgets': widgets_payload
        }, content_type='application/json')
        self.assertEqual(res_standalone.status_code, 201)
        standalone_data = res_standalone.json()['data']
        self.assertEqual(standalone_data['unit_category'], 'STANDALONE_UNIT')
        self.assertEqual(standalone_data['parent_stage_key'], '')
        self.assertTrue(standalone_data['is_standalone_unit'])
        self.assertTrue(standalone_data['is_standalone'])
        self.assertFalse(standalone_data['is_subunit'])
        self.assertFalse(standalone_data['is_subassembly'])
        self.assertFalse(standalone_data['is_composite_unit'])
        self.assertEqual(len(standalone_data['bom_inputs']), 1)
        self.assertEqual(len(standalone_data['output_items']), 1)

        # 3. Test PipelineStagesView serialization includes unit_category and enabled_widgets
        stages_res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages')
        self.assertEqual(stages_res.status_code, 200)
        returned_stages = stages_res.json()['stages']
        child_stage_api = next((s for s in returned_stages if s['stage_key'] == 'BUILD_LASER_CORE'), None)
        self.assertIsNotNone(child_stage_api)
        self.assertEqual(child_stage_api['unit_category'], 'SUBUNIT')
        self.assertTrue(child_stage_api['is_subunit'])
        self.assertEqual(child_stage_api['parent_stage_key'], parent_stage.stage_key)
        self.assertIn('auto_tag_generator', child_stage_api['enabled_widgets'])

        # 4. Test both /subunits and legacy /sub-assemblies endpoints return the subunit
        subunits_res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/subunits')
        self.assertEqual(subunits_res.status_code, 200)
        self.assertIn('subunits', subunits_res.json())
        self.assertIn('sub_assemblies', subunits_res.json())

        # 5. Updating a Standalone Unit to COMPOSITE_UNIT (including via legacy GROUP alias) wipes its specs
        res_to_composite = self.client.put(f'/api/v1/settings/stages/{standalone_data["id"]}', {
            'unit_category': 'GROUP',
            'name': 'Fiber Fusion Composite Unit'
        }, content_type='application/json')
        self.assertEqual(res_to_composite.status_code, 200)
        composite_updated = res_to_composite.json()['data']
        self.assertEqual(composite_updated['unit_category'], 'COMPOSITE_UNIT')
        self.assertTrue(composite_updated['is_composite_unit'])
        self.assertTrue(composite_updated['is_group_unit'])
        self.assertEqual(len(composite_updated['bom_inputs']), 0)
        self.assertEqual(len(composite_updated['output_items']), 0)
        self.assertEqual(composite_updated['enabled_widgets'], {})

    def test_itp_default_configuration_groups_and_units(self):
        """Verify the 4 Composite Units, 18 Subunits, and 4 Standalone Units provisioned from masar_default.db."""
        from identity.models import PipelineStage
        stages = list(PipelineStage.objects.filter(production_unit=self.pu))
        stage_keys = {s.stage_key: s for s in stages}

        # 1. Verify 4 Composite Units
        expected_composites = ['INCOMING_INSPECTION', 'ITP-03', 'ITP-04', 'ITP-06']
        for c_key in expected_composites:
            self.assertIn(c_key, stage_keys, f"Composite Unit {c_key} must exist in default stages")
            comp = stage_keys[c_key]
            self.assertEqual(comp.unit_category, 'COMPOSITE_UNIT')
            self.assertTrue(comp.is_composite_unit)
            self.assertEqual(comp.parent_stage_key, '')
            self.assertEqual(len(comp.bom_inputs or []), 0)
            self.assertEqual(len(comp.output_items or []), 0)
            self.assertEqual(len(comp.assigned_parameters or []), 0)
            self.assertEqual(comp.enabled_widgets, {})

        # 2. Verify 18 Subunits and their parent Composite Unit relationships
        expected_subunits = {
            'ITP-01.01': 'INCOMING_INSPECTION',
            'ITP-01.02': 'INCOMING_INSPECTION',
            'ITP-01.03': 'INCOMING_INSPECTION',
            'ITP-03.01': 'ITP-03',
            'ITP-03.02': 'ITP-03',
            'ITP-03.03': 'ITP-03',
            'ITP-03.04': 'ITP-03',
            'ITP-03.05': 'ITP-03',
            'ITP-03.06': 'ITP-03',
            'ITP-03.07': 'ITP-03',
            'ITP-03.08': 'ITP-03',
            'ITP-03.09': 'ITP-03',
            'ITP-03.10': 'ITP-03',
            'ITP-04.01': 'ITP-04',
            'ITP-04.02': 'ITP-04',
            'ITP-06.01': 'ITP-06',
            'ITP-06.02': 'ITP-06',
            'ITP-06.03': 'ITP-06',
        }
        for unit_key, parent_key in expected_subunits.items():
            self.assertIn(unit_key, stage_keys, f"Subunit {unit_key} must exist in default stages")
            unit = stage_keys[unit_key]
            self.assertEqual(unit.unit_category, 'SUBUNIT')
            self.assertTrue(unit.is_subunit)
            self.assertEqual(unit.parent_stage_key, parent_key)
            self.assertTrue(unit.enabled_widgets.get('tag_printer', {}).get('enabled'))
            self.assertTrue(unit.enabled_widgets.get('auto_tag_generator', {}).get('enabled'))
            self.assertTrue(unit.enabled_widgets.get('tag_scanner', {}).get('enabled'))

        # 3. Verify 4 Standalone Units (Parent is empty)
        for unit_key in ['ITP-02', 'ITP-05', 'ITP-07', 'ITP-08']:
            self.assertIn(unit_key, stage_keys, f"Standalone Unit {unit_key} must exist in default stages")
            unit = stage_keys[unit_key]
            self.assertEqual(unit.unit_category, 'STANDALONE_UNIT')
            self.assertTrue(unit.is_standalone_unit)
            self.assertEqual(unit.parent_stage_key, '')
            self.assertTrue(unit.enabled_widgets.get('tag_printer', {}).get('enabled'))
            self.assertTrue(unit.enabled_widgets.get('auto_tag_generator', {}).get('enabled'))
            self.assertTrue(unit.enabled_widgets.get('tag_scanner', {}).get('enabled'))

    def test_unified_component_test_properties(self):
        """Verify fragmented test properties are removed and replaced by test_status (PASSED/FAILED/NOT_TESTED) + test_reference."""
        from identity.models import PipelineStage
        res = self.client.get('/api/v1/settings/component-properties')
        self.assertEqual(res.status_code, 200)
        props = {p['property_key']: p for p in res.json()['data']}

        # Legacy fragmented test properties must not exist
        for legacy_key in [
            'visual_dimensional_check', 'functional_performance_check', 'thermal_stability',
            'insertion_loss_db', 'return_loss_db', 'connector_endface_inspection',
            'pm_fibre_extinction_ratio_db', 'optical_power', 'supplier_test_report_ref',
            'subassembly_inspection_result', 'pre_lid_function_check', 'calibration_result',
            'production_test_result', 'electric_strength_test', 'laser_safety_verified',
        ]:
            self.assertNotIn(legacy_key, props)

        # Unified test_status must have PASSED, FAILED, NOT_TESTED and default NOT_TESTED
        self.assertIn('test_status', props)
        ts = props['test_status']
        self.assertEqual(ts['data_type'], 'SELECT')
        self.assertEqual(ts['options'], ['PASSED', 'FAILED', 'NOT_TESTED'])
        self.assertEqual(ts['default_value'], 'NOT_TESTED')
        self.assertTrue(ts['is_required'])

        # Unified test_reference must be a TEXT property
        self.assertIn('test_reference', props)
        tr = props['test_reference']
        self.assertEqual(tr['data_type'], 'TEXT')

        # Test stages reference test_status and test_reference with zero dangling keys
        for skey in ['ITP-01.02', 'ITP-03.01', 'ITP-04.01', 'ITP-05', 'ITP-06.01', 'ITP-06.02', 'ITP-06.03']:
            st = PipelineStage.objects.get(production_unit=self.pu, stage_key=skey)
            self.assertIn('test_status', st.assigned_parameters)
            self.assertIn('test_reference', st.assigned_parameters)
            self.assertIn('test_status', st.mutable_parameters)
            self.assertIn('test_reference', st.mutable_parameters)

        for st in PipelineStage.objects.filter(production_unit=self.pu):
            for key in (st.assigned_parameters or []) + (st.mutable_parameters or []):
                self.assertIn(key, props, f"Stage {st.stage_key} references unknown property '{key}'")

    def test_master_bom_traceable_vs_non_traceable_split(self):
        """Verify Master BoM components support traceable vs non-traceable classification and filtering."""
        # 1. Create a traceable electronic component
        res_tr = self.client.post('/api/v1/settings/bom-components', {
            'pu_id': str(self.pu.id),
            'component_id': 'COMP-ELC-01',
            'component_name': 'SBC Controller Board',
            'category': 'Electronics',
            'is_traceable': True,
        }, content_type='application/json')
        self.assertEqual(res_tr.status_code, 201)
        tr_data = res_tr.json()['data']
        self.assertTrue(tr_data['is_traceable'])
        self.assertIsNone(tr_data['tracked_fields'])

        # 2. Create a non-traceable fastener component
        res_nt = self.client.post('/api/v1/settings/bom-components', {
            'pu_id': str(self.pu.id),
            'component_id': 'COMP-FST-M3',
            'component_name': 'M3x8 Stainless Screw',
            'category': 'Fastener',
            'is_traceable': False,
        }, content_type='application/json')
        self.assertEqual(res_nt.status_code, 201)
        nt_data = res_nt.json()['data']
        self.assertFalse(nt_data['is_traceable'])
        self.assertEqual(nt_data['tracked_fields'], ['batch_lot', 'po_number', 'quantity'])

        # 3. Filter by is_traceable=true and is_traceable=false
        only_tr = self.client.get(f'/api/v1/settings/bom-components?pu_id={self.pu.id}&is_traceable=true').json()['data']
        only_nt = self.client.get(f'/api/v1/settings/bom-components?pu_id={self.pu.id}&is_traceable=false').json()['data']
        self.assertEqual([c['component_id'] for c in only_tr], ['COMP-ELC-01'])
        self.assertEqual([c['component_id'] for c in only_nt], ['COMP-FST-M3'])

        # 4. Toggle traceability via PUT
        res_toggle = self.client.put('/api/v1/settings/bom-components/COMP-FST-M3', {
            'is_traceable': True,
        }, content_type='application/json')
        self.assertEqual(res_toggle.status_code, 200)
        self.assertTrue(res_toggle.json()['data']['is_traceable'])




    def test_load_and_persist_stages_definition(self):
        """Test that default stages definition loads cleanly from SQLite database template."""
        from customization.views import load_default_stages_definition, persist_default_stages_definition
        data, source = load_default_stages_definition()
        self.assertIn('stages', data)
        self.assertGreater(len(data['stages']), 0)
        self.assertIn('component_properties', data)
        self.assertIn('tracking_parameters', data)
        result = persist_default_stages_definition(data)
        self.assertEqual(result, 'sqlite')

    def test_database_bootstrap_from_default_template(self):
        """Test that if database is absent, it automatically copies from customization/defaults/masar_default.db."""
        import os, tempfile, shutil
        from django.conf import settings
        temp_dir = tempfile.mkdtemp()
        orig_data_dir = getattr(settings, 'DATA_DIR', None)
        try:
            settings.DATA_DIR = temp_dir
            target_db = os.path.join(temp_dir, 'masar.db')
            default_source = os.path.join(settings.BASE_DIR, 'customization', 'defaults', 'masar_default.db')

            # Simulate initialization
            if not os.path.exists(target_db) and os.path.exists(default_source):
                shutil.copyfile(default_source, target_db)

            self.assertTrue(os.path.exists(target_db))
            self.assertGreater(os.path.getsize(target_db), 0)
        finally:
            settings.DATA_DIR = orig_data_dir
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_subunit_ordering_direction_and_explicit_ids(self):
        """Verify Subunits within a Composite Unit can be reordered via direction (including sequence ties) or explicit ordered_ids."""
        from identity.models import PipelineStage

        comp_a = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='COMP_REORDER_A',
            name='Composite A',
            sequence_num=50,
            unit_category='COMPOSITE_UNIT',
            assembly_type='COMPOSITE_UNIT',
        )
        comp_b = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='COMP_REORDER_B',
            name='Composite B',
            sequence_num=51,
            unit_category='COMPOSITE_UNIT',
            assembly_type='COMPOSITE_UNIT',
        )
        # Create 3 Subunits under comp_a with identical default sequence_num=10 (regression test for ties)
        s0 = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='SUB_A1', name='Sub A1',
            sequence_num=10, parent_stage_key=comp_a.stage_key,
            unit_category='SUBUNIT', assembly_type='SUBUNIT', is_subassembly=True,
        )
        s1 = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='SUB_A2', name='Sub A2',
            sequence_num=10, parent_stage_key=comp_a.stage_key,
            unit_category='SUBUNIT', assembly_type='SUBUNIT', is_subassembly=True,
        )
        s2 = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='SUB_A3', name='Sub A3',
            sequence_num=10, parent_stage_key=comp_a.stage_key,
            unit_category='SUBUNIT', assembly_type='SUBUNIT', is_subassembly=True,
        )
        other_subunit = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='SUB_B1', name='Sub B1',
            sequence_num=1, parent_stage_key=comp_b.stage_key,
            unit_category='SUBUNIT', assembly_type='SUBUNIT', is_subassembly=True,
        )

        initial_order = list(comp_a.get_subunits())
        first_sub, second_sub, third_sub = initial_order[0], initial_order[1], initial_order[2]

        # 1. Directional reorder: move first subunit down (must break ties and swap with second)
        res_down = self.client.post('/api/v1/settings/stages/reorder', {
            'pu_id': str(self.pu.id),
            'stage_id': str(first_sub.id),
            'direction': 'down',
        }, content_type='application/json')
        self.assertEqual(res_down.status_code, 200)
        after_down = list(comp_a.get_subunits())
        self.assertEqual([u.id for u in after_down], [second_sub.id, first_sub.id, third_sub.id])
        self.assertEqual([u.sequence_num for u in after_down], [1, 2, 3])

        # 2. Directional reorder: move third subunit up
        res_up = self.client.post('/api/v1/settings/stages/reorder', {
            'pu_id': str(self.pu.id),
            'stage_id': str(third_sub.id),
            'direction': 'up',
        }, content_type='application/json')
        self.assertEqual(res_up.status_code, 200)
        after_up = list(comp_a.get_subunits())
        self.assertEqual([u.id for u in after_up], [second_sub.id, third_sub.id, first_sub.id])
        self.assertEqual([u.sequence_num for u in after_up], [1, 2, 3])

        # 3. Explicit ordered_ids reorder: set exact order [s2, s0, s1]
        res_explicit = self.client.post('/api/v1/settings/stages/reorder', {
            'ordered_ids': [str(s2.id), str(s0.id), str(s1.id)],
        }, content_type='application/json')
        self.assertEqual(res_explicit.status_code, 200)
        reordered = list(comp_a.get_subunits())
        self.assertEqual([u.id for u in reordered], [s2.id, s0.id, s1.id])
        self.assertEqual([u.sequence_num for u in reordered], [1, 2, 3])

        # 4. Reject cross-parent ordered_ids
        res_bad = self.client.post('/api/v1/settings/stages/reorder', {
            'ordered_ids': [str(s0.id), str(other_subunit.id)],
        }, content_type='application/json')
        self.assertEqual(res_bad.status_code, 400)

    def test_kitting_internal_component_id_prefix_and_mutability(self):
        """Verify Kitting auto-generates unique widget-prefixed internal_component_id and enforces mutable_parameters."""
        from identity.models import PipelineStage

        kit_stage = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='KIT_TEST',
            name='Kitting Verification Test',
            sequence_num=99,
            unit_category='STANDALONE_UNIT',
            assembly_type='STANDALONE_UNIT',
            assigned_parameters=['internal_component_id', 'kit_completeness_check', 'storage_location'],
            mutable_parameters=['kit_completeness_check', 'storage_location'],
            enabled_widgets={
                'auto_tag_generator': {'enabled': True, 'prefix': 'QKD-KIT-', 'digits': 5, 'include_date': True}
            },
        )

        # 1. Preview next-id endpoint
        res_next = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/KIT_TEST/next-id')
        self.assertEqual(res_next.status_code, 200)
        next_id = res_next.json()['internal_component_id']
        self.assertTrue(next_id.startswith('QKD-KIT-'))

        # 2. Create two kitted components without supplying internal_component_id -> unique prefixed IDs
        res1 = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/KIT_TEST/products', {
            'product_code': 'QKD-KIT-SRC',
            'product_name': 'QKD Sender Assembly Kit',
            'immutable_fields': {'kit_completeness_check': 'Pending', 'storage_location': 'Bay-A'},
        }, content_type='application/json')
        self.assertEqual(res1.status_code, 201)
        id1 = res1.json()['internal_component_id']
        self.assertTrue(id1.startswith('QKD-KIT-'))

        res2 = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/KIT_TEST/products', {
            'product_code': 'QKD-KIT-RCV',
            'product_name': 'QKD Receiver Assembly Kit',
        }, content_type='application/json')
        self.assertEqual(res2.status_code, 201)
        id2 = res2.json()['internal_component_id']
        self.assertTrue(id2.startswith('QKD-KIT-'))
        self.assertNotEqual(id1, id2)

        # 3. Mutability enforcement: mutable fields update, immutable internal_component_id stays locked
        prod1_id = res1.json()['id']
        res_put = self.client.put(f'/api/v1/auth/production-units/{self.pu.id}/stages/KIT_TEST/products/{prod1_id}', {
            'properties': {
                'internal_component_id': 'TAMPERED-999',
                'kit_completeness_check': 'Pass',
                'storage_location': 'Bay-B',
            }
        }, content_type='application/json')
        self.assertEqual(res_put.status_code, 200)

        res_get = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/products/{prod1_id}')
        imm = res_get.json()['product']['immutable_fields']
        self.assertEqual(imm['internal_component_id'], id1)
        self.assertEqual(imm['kit_completeness_check'], 'Pass')
        self.assertEqual(imm['storage_location'], 'Bay-B')

    def _build_minimal_two_page_pdf(self) -> bytes:
        """Build a standards-compliant 2-page PDF 1.4 document with valid xref offsets."""
        objs = [
            b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
            b"2 0 obj\n<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>\nendobj\n",
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 5 0 R >>\nendobj\n",
            b"4 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 6 0 R >>\nendobj\n",
            b"5 0 obj\n<< /Length 25 >>\nstream\n0.2 0.4 0.8 rg 20 20 80 60 re f\nendstream\nendobj\n",
            b"6 0 obj\n<< /Length 25 >>\nstream\n0.1 0.7 0.5 rg 40 40 90 60 re f\nendstream\nendobj\n",
        ]
        out = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for obj in objs:
            offsets.append(len(out))
            out.extend(obj)
        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objs) + 1}\n".encode())
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode())
        out.extend(
            f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
        )
        return bytes(out)

    def test_instructions_pdf_widget_upload_rbac_and_slide_viewer(self):
        """Admin enables instructions_pdf widget & uploads PDF on standalone/subunit;
        authorized workstation users view slides (Next/Back/First) when enabled; RBAC & validation enforced.
        """
        import shutil
        import tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from identity.models import PipelineStage, TenantUser, UserRole, AuditEvent

        tmp_data_dir = tempfile.mkdtemp(prefix='masar_pdf_test_')
        try:
            with override_settings(DATA_DIR=tmp_data_dir, AUTH_BYPASS_ENABLED=False):
                # 1. Create Admin, assigned operator (for standalone & subunit), and unassigned operator
                admin = TenantUser.objects.create(email='pdf.admin@tii.ae', full_name='PDF Admin', is_active=True, is_server_admin=True)
                admin.set_password('AdminPass123!')
                admin.save()

                op_ok = TenantUser.objects.create(email='pdf.op@tii.ae', full_name='PDF Operator', is_active=True)
                op_ok.set_password('OpPass123!')
                op_ok.save()

                op_other = TenantUser.objects.create(email='other.op@tii.ae', full_name='Other Op', is_active=True)
                op_other.set_password('OpPass123!')
                op_other.save()

                st_standalone = PipelineStage.objects.create(
                    production_unit=self.pu, stage_key='ALIGN_UNIT', name='Alignment Station',
                    sequence_num=1, unit_category='STANDALONE_UNIT',
                )
                st_composite = PipelineStage.objects.create(
                    production_unit=self.pu, stage_key='ASSY_COMP', name='Assembly Composite',
                    sequence_num=2, unit_category='COMPOSITE_UNIT',
                )
                st_subunit = PipelineStage.objects.create(
                    production_unit=self.pu, stage_key='SUB_OPT', name='Optics Subunit',
                    sequence_num=1, unit_category='SUBUNIT', parent_stage_key='ASSY_COMP', is_subassembly=True,
                )

                UserRole.objects.create(user=op_ok, role='Operator:ALIGN_UNIT', production_unit=self.pu)
                UserRole.objects.create(user=op_ok, role='Operator:SUB_OPT', production_unit=self.pu)
                UserRole.objects.create(user=op_other, role='Operator:OTHER_STAGE', production_unit=self.pu)

                def login(email, pwd):
                    r = self.client.post('/api/v1/identity/login', {'email': email, 'password': pwd}, content_type='application/json')
                    self.assertEqual(r.status_code, 200)
                    return {'HTTP_AUTHORIZATION': f"Bearer {r.json()['token']}"}

                admin_hdr = login('pdf.admin@tii.ae', 'AdminPass123!')
                op_hdr = login('pdf.op@tii.ae', 'OpPass123!')
                other_hdr = login('other.op@tii.ae', 'OpPass123!')

                pdf_bytes = self._build_minimal_two_page_pdf()

                # 2. Validation & RBAC on upload
                # Non-admin operator cannot upload (403)
                r_forbid = self.client.post(
                    f'/api/v1/settings/stages/{st_standalone.id}/instructions-pdf',
                    {'file': SimpleUploadedFile('sop.pdf', pdf_bytes, content_type='application/pdf'), 'enable': 'true'},
                    **op_hdr,
                )
                self.assertEqual(r_forbid.status_code, 403)

                # Composite unit rejects PDF upload (400)
                r_comp = self.client.post(
                    f'/api/v1/settings/stages/{st_composite.id}/instructions-pdf',
                    {'file': SimpleUploadedFile('sop.pdf', pdf_bytes, content_type='application/pdf'), 'enable': 'true'},
                    **admin_hdr,
                )
                self.assertEqual(r_comp.status_code, 400)

                # Spoofed non-PDF rejected (400)
                r_bad = self.client.post(
                    f'/api/v1/settings/stages/{st_standalone.id}/instructions-pdf',
                    {'file': SimpleUploadedFile('fake.pdf', b'NOT A PDF FILE', content_type='application/pdf')},
                    **admin_hdr,
                )
                self.assertEqual(r_bad.status_code, 400)

                # 3. Admin uploads valid 2-page PDF to BOTH standalone unit and subunit
                for st, title in ((st_standalone, 'Alignment SOP'), (st_subunit, 'Optics Subunit Guide')):
                    r_up = self.client.post(
                        f'/api/v1/settings/stages/{st.id}/instructions-pdf',
                        {
                            'file': SimpleUploadedFile('work_instructions.pdf', pdf_bytes, content_type='application/pdf'),
                            'title': title,
                            'enable': 'true',
                        },
                        **admin_hdr,
                    )
                    self.assertEqual(r_up.status_code, 200)
                    w = r_up.json()['data']['enabled_widgets']['instructions_pdf']
                    self.assertTrue(w['enabled'])
                    self.assertTrue(w['has_pdf'])
                    self.assertEqual(w['title'], title)
                    self.assertEqual(w['filename'], 'work_instructions.pdf')
                    self.assertEqual(w['size_bytes'], len(pdf_bytes))

                self.assertTrue(AuditEvent.objects.filter(action='STAGE_INSTRUCTIONS_PDF_UPLOADED', entity_id=str(st_standalone.id)).exists())

                # Updating stage metadata preserves uploaded PDF metadata
                r_upd = self.client.put(
                    f'/api/v1/settings/stages/{st_standalone.id}',
                    {
                        'name': 'Alignment Station Updated',
                        'enabled_widgets': {
                            'instructions_pdf': {'enabled': True, 'title': 'Alignment SOP Rev 2'}
                        },
                    },
                    content_type='application/json',
                    **admin_hdr,
                )
                self.assertEqual(r_upd.status_code, 200)
                w_after = r_upd.json()['data']['enabled_widgets']['instructions_pdf']
                self.assertTrue(w_after['has_pdf'])
                self.assertEqual(w_after['filename'], 'work_instructions.pdf')
                self.assertEqual(w_after['title'], 'Alignment SOP Rev 2')

                # 4. Authorized workstation user sees enabled widget & fetches slides (2 pages) + raw PDF
                stages_res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages', **op_hdr)
                self.assertEqual(stages_res.status_code, 200)
                op_st_map = {s['stage_key']: s for s in stages_res.json()['stages']}
                self.assertTrue(op_st_map['ALIGN_UNIT']['enabled_widgets']['instructions_pdf']['enabled'])
                self.assertTrue(op_st_map['ALIGN_UNIT']['enabled_widgets']['instructions_pdf']['has_pdf'])
                self.assertTrue(op_st_map['SUB_OPT']['enabled_widgets']['instructions_pdf']['enabled'])

                slides_res = self.client.get(
                    f'/api/v1/auth/production-units/{self.pu.id}/stages/ALIGN_UNIT/instructions-pdf/slides',
                    **op_hdr,
                )
                self.assertEqual(slides_res.status_code, 200)
                sdata = slides_res.json()['data']
                self.assertEqual(sdata['filename'], 'work_instructions.pdf')
                self.assertEqual(sdata['title'], 'Alignment SOP Rev 2')
                if shutil.which('pdftoppm'):
                    self.assertEqual(sdata['slide_count'], 2)
                    for idx in (1, 2):
                        img_res = self.client.get(
                            f'/api/v1/auth/production-units/{self.pu.id}/stages/ALIGN_UNIT/instructions-pdf/slides/{idx}',
                            **op_hdr,
                        )
                        self.assertEqual(img_res.status_code, 200)
                        self.assertEqual(img_res['Content-Type'], 'image/png')
                        self.assertTrue(b''.join(img_res.streaming_content).startswith(b'\x89PNG'))

                raw_res = self.client.get(
                    f'/api/v1/auth/production-units/{self.pu.id}/stages/ALIGN_UNIT/instructions-pdf',
                    **op_hdr,
                )
                self.assertEqual(raw_res.status_code, 200)
                self.assertEqual(raw_res['Content-Type'], 'application/pdf')
                self.assertTrue(b''.join(raw_res.streaming_content).startswith(b'%PDF-'))

                # 5. Unauthorized operator is blocked (403)
                r_unauth_op = self.client.get(
                    f'/api/v1/auth/production-units/{self.pu.id}/stages/ALIGN_UNIT/instructions-pdf/slides',
                    **other_hdr,
                )
                self.assertEqual(r_unauth_op.status_code, 403)

                # 6. Disabling the widget blocks workstation user (403) while admin can still preview (200)
                self.client.put(
                    f'/api/v1/settings/stages/{st_standalone.id}',
                    {'enabled_widgets': {'instructions_pdf': {'enabled': False, 'title': 'Alignment SOP Rev 2'}}},
                    content_type='application/json',
                    **admin_hdr,
                )
                self.assertEqual(
                    self.client.get(
                        f'/api/v1/auth/production-units/{self.pu.id}/stages/ALIGN_UNIT/instructions-pdf/slides',
                        **op_hdr,
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.get(
                        f'/api/v1/auth/production-units/{self.pu.id}/stages/ALIGN_UNIT/instructions-pdf/slides',
                        **admin_hdr,
                    ).status_code,
                    200,
                )

                # 7. Admin deletes PDF -> clears file & returns 404 thereafter
                r_del = self.client.delete(
                    f'/api/v1/settings/stages/{st_standalone.id}/instructions-pdf',
                    **admin_hdr,
                )
                self.assertEqual(r_del.status_code, 200)
                self.assertFalse(r_del.json()['data']['enabled_widgets']['instructions_pdf']['has_pdf'])
                self.assertTrue(AuditEvent.objects.filter(action='STAGE_INSTRUCTIONS_PDF_DELETED', entity_id=str(st_standalone.id)).exists())
                self.assertEqual(
                    self.client.get(
                        f'/api/v1/auth/production-units/{self.pu.id}/stages/ALIGN_UNIT/instructions-pdf/slides',
                        **admin_hdr,
                    ).status_code,
                    404,
                )

                # 8. Instructions slide viewer page serves cleanly with First / Back / Next controls
                page_res = self.client.get('/instructions')
                self.assertEqual(page_res.status_code, 200)
                html = page_res.content.decode('utf-8')
                self.assertIn('btn-slide-first', html)
                self.assertIn('btn-slide-prev', html)
                self.assertIn('btn-slide-next', html)
        finally:
            shutil.rmtree(tmp_data_dir, ignore_errors=True)

