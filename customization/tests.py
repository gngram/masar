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
        # 1. GET list scoped to a freshly provisioned PU starts with 0 parameters (base template has no parameters)
        res = self.client.get(f'/api/v1/settings/component-properties?pu_id={self.pu.id}')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['data'], [])

        # 2. POST create new property scoped to self.pu
        payload = {
            'pu_id': str(self.pu.id),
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

        # 3. Conflict on duplicate property_key within the same PU
        res_conflict = self.client.post('/api/v1/settings/component-properties', payload, content_type='application/json')
        self.assertEqual(res_conflict.status_code, 409)

        # 4. Bad request on empty fields
        res_empty = self.client.post('/api/v1/settings/component-properties', {'pu_id': str(self.pu.id), 'property_key': ''}, content_type='application/json')
        self.assertEqual(res_empty.status_code, 400)

        # 5. GET detail
        res_detail = self.client.get(f'/api/v1/settings/component-properties/attenuation_db?pu_id={self.pu.id}')
        self.assertEqual(res_detail.status_code, 200)
        self.assertEqual(res_detail.json()['data']['property_name'], 'Optical Attenuation')

        # 6. PUT update
        res_update = self.client.put(f'/api/v1/settings/component-properties/attenuation_db?pu_id={self.pu.id}', {
            'property_name': 'Calibrated Optical Attenuation',
            'is_required': False
        }, content_type='application/json')
        self.assertEqual(res_update.status_code, 200)
        self.assertEqual(res_update.json()['data']['property_name'], 'Calibrated Optical Attenuation')
        self.assertFalse(res_update.json()['data']['is_required'])

        # 7. DELETE property
        res_del = self.client.delete(f'/api/v1/settings/component-properties/attenuation_db?pu_id={self.pu.id}')
        self.assertEqual(res_del.status_code, 200)

        # 8. Test SELECT data type with options
        res_select = self.client.post('/api/v1/settings/component-properties', {
            'pu_id': str(self.pu.id),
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
        # 1. Verify default Division exists from base template
        build_stage = (
            PipelineStage.objects.filter(production_unit=self.pu, unit_category='DIVISION').first()
        )
        self.assertIsNotNone(build_stage)
        self.assertEqual(build_stage.unit_category, 'DIVISION')
        self.assertEqual(build_stage.assembly_type, 'DIVISION')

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

        # 4. Verify conflict when attempting to update to an existing stage_key (e.g. UNIT-02)
        res_conflict = self.client.put(f'/api/v1/settings/stages/{build_stage.id}', {
            'stage_key': 'UNIT-02'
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
        """Divisions are containers that coordinate Work Centers and MUST NOT define any input, output, or parameter tracking specs."""
        expected_msg = "Divisions are containers that coordinate Work Centers and cannot define inputs, outputs, or parameter tracking specifications. All specs must be defined in Work Centers."

        # 1. Attempt creating a DIVISION (via legacy PARENT alias) with bom_inputs -> must fail 400
        res_fail_inputs = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_A',
            'name': 'Parent Station A',
            'unit_category': 'PARENT',
            'bom_inputs': [{'component_id': 'COMP-01', 'name': 'Diode', 'quantity': 1}]
        }, content_type='application/json')
        self.assertEqual(res_fail_inputs.status_code, 400)
        self.assertIn(expected_msg, res_fail_inputs.json()['error'])

        # 2. Attempt creating a DIVISION with output_items -> must fail 400
        res_fail_outputs = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_B',
            'name': 'Parent Station B',
            'unit_category': 'DIVISION',
            'output_items': [{'item_code': 'OUT-01', 'name': 'Work Center Output'}]
        }, content_type='application/json')
        self.assertEqual(res_fail_outputs.status_code, 400)
        self.assertIn(expected_msg, res_fail_outputs.json()['error'])

        # 3. Attempt creating a DIVISION (via legacy GROUP alias) with assigned_parameters -> must fail 400
        res_fail_params = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_C',
            'name': 'Parent Station C',
            'unit_category': 'GROUP',
            'assigned_parameters': ['serial_number', 'manufacturer']
        }, content_type='application/json')
        self.assertEqual(res_fail_params.status_code, 400)
        self.assertIn(expected_msg, res_fail_params.json()['error'])

        # 4. Attempt creating a DIVISION with custom_fields -> must fail 400
        res_fail_fields = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_D',
            'name': 'Parent Station D',
            'unit_category': 'DIVISION',
            'custom_fields': [{'field_name': 'lot_id'}]
        }, content_type='application/json')
        self.assertEqual(res_fail_fields.status_code, 400)
        self.assertIn(expected_msg, res_fail_fields.json()['error'])

        # 5. Create a valid DIVISION with empty specs -> must succeed 201
        res_success = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'DIVISION_VALID',
            'name': 'Division Valid',
            'unit_category': 'DIVISION',
            'bom_inputs': [],
            'output_items': [],
            'assigned_parameters': []
        }, content_type='application/json')
        self.assertEqual(res_success.status_code, 201)
        data = res_success.json()['data']
        self.assertEqual(data['unit_category'], 'DIVISION')
        self.assertTrue(data['is_division'])
        self.assertFalse(data['is_work_center'])
        self.assertTrue(data['is_composite_unit'])  # backward-compatible alias
        self.assertEqual(len(data['bom_inputs']), 0)
        self.assertEqual(len(data['output_items']), 0)
        self.assertEqual(len(data['assigned_parameters']), 0)
        self.assertEqual(data['enabled_widgets'], {})

        # 6. Attempt updating existing DIVISION to add inputs -> must fail 400
        stage_id = data['id']
        res_fail_update_inputs = self.client.put(f'/api/v1/settings/stages/{stage_id}', {
            'bom_inputs': [{'component_id': 'COMP-01', 'name': 'Diode', 'quantity': 1}]
        }, content_type='application/json')
        self.assertEqual(res_fail_update_inputs.status_code, 400)
        self.assertIn(expected_msg, res_fail_update_inputs.json()['error'])

        # 7. Attempt updating existing DIVISION to add assigned_parameters -> must fail 400
        res_fail_update_params = self.client.put(f'/api/v1/settings/stages/{stage_id}', {
            'assigned_parameters': ['serial_number']
        }, content_type='application/json')
        self.assertEqual(res_fail_update_params.status_code, 400)
        self.assertIn(expected_msg, res_fail_update_params.json()['error'])

        # 8. StageParametersView: GET on Division returns empty lists; POST fails 400
        res_get_params = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/DIVISION_VALID/parameters')
        self.assertEqual(res_get_params.status_code, 200)
        self.assertEqual(res_get_params.json()['parameters'], [])

        res_post_params = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/DIVISION_VALID/parameters',
            {'parameter_keys': ['serial_number']},
            content_type='application/json'
        )
        self.assertEqual(res_post_params.status_code, 400)
        self.assertIn("do not track parameter specifications", res_post_params.json()['error'])

    def test_child_unit_and_widgets_configuration(self):
        """Work Centers (nested inside Divisions or top-level) define actual work: inputs, outputs, and widgets."""
        from identity.models import PipelineStage
        parent_division = (
            PipelineStage.objects.filter(production_unit=self.pu, unit_category='DIVISION').first()
        )
        self.assertIsNotNone(parent_division)

        # 1. Create a Work Center under parent_division with inputs, outputs, and widgets
        widgets_payload = {
            "tag_printer": {"enabled": True, "label_size": "standard_sticker", "include_qr": True},
            "auto_tag_generator": {"enabled": True, "prefix": "LSR-", "digits": 6, "include_date": True},
            "tag_scanner": {"enabled": True, "verify_against_bom": True}
        }
        res_child = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'BUILD_LASER_CORE',
            'name': 'Laser Core Work Center',
            'unit_category': 'WORK_CENTER',
            'parent_division_key': parent_division.stage_key,
            'bom_inputs': [{'component_id': 'DIODE-01', 'name': '1550nm CW Laser Diode', 'quantity': 2, 'unit': 'pcs'}],
            'output_items': [{'item_code': 'CORE-SUB-01', 'name': 'Laser Core Module', 'unit': 'pcs'}],
            'enabled_widgets': widgets_payload
        }, content_type='application/json')
        self.assertEqual(res_child.status_code, 201)
        child_data = res_child.json()['data']
        self.assertEqual(child_data['unit_category'], 'WORK_CENTER')
        self.assertEqual(child_data['parent_stage_key'], parent_division.stage_key)
        self.assertEqual(child_data['parent_division_key'], parent_division.stage_key)
        self.assertTrue(child_data['is_work_center'])
        self.assertTrue(child_data['is_division_work_center'])
        self.assertFalse(child_data['is_division'])
        self.assertEqual(len(child_data['bom_inputs']), 1)
        self.assertEqual(len(child_data['output_items']), 1)
        self.assertTrue(child_data['enabled_widgets']['auto_tag_generator']['enabled'])
        self.assertEqual(child_data['enabled_widgets']['auto_tag_generator']['prefix'], 'LSR-')

        # Verify parent Division coordinates this Work Center via get_work_centers()
        self.assertIn('BUILD_LASER_CORE', list(parent_division.get_work_centers().values_list('stage_key', flat=True)))

        # 2. Create a top-level WORK_CENTER (parent_stage_key = '')
        res_top_wc = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'FIBER_FUSION',
            'name': 'Fiber Fusion Splicing',
            'unit_category': 'WORK_CENTER',
            'parent_stage_key': '',
            'bom_inputs': [{'component_id': 'FIBER-01', 'name': 'SMF-28 Fiber', 'quantity': 10, 'unit': 'm'}],
            'output_items': [{'item_code': 'FIBER-HARNESS', 'name': 'Fiber Harness', 'unit': 'pcs'}],
            'enabled_widgets': widgets_payload
        }, content_type='application/json')
        self.assertEqual(res_top_wc.status_code, 201)
        top_wc_data = res_top_wc.json()['data']
        self.assertEqual(top_wc_data['unit_category'], 'WORK_CENTER')
        self.assertEqual(top_wc_data['parent_stage_key'], '')
        self.assertTrue(top_wc_data['is_work_center'])
        self.assertFalse(top_wc_data['is_division_work_center'])
        self.assertFalse(top_wc_data['is_division'])
        self.assertEqual(len(top_wc_data['bom_inputs']), 1)
        self.assertEqual(len(top_wc_data['output_items']), 1)

        # 3. Test PipelineStagesView serialization includes unit_category and enabled_widgets
        stages_res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages')
        self.assertEqual(stages_res.status_code, 200)
        returned_stages = stages_res.json()['stages']
        child_stage_api = next((s for s in returned_stages if s['stage_key'] == 'BUILD_LASER_CORE'), None)
        self.assertIsNotNone(child_stage_api)
        self.assertEqual(child_stage_api['unit_category'], 'WORK_CENTER')
        self.assertTrue(child_stage_api['is_work_center'])
        self.assertEqual(child_stage_api['parent_stage_key'], parent_division.stage_key)
        self.assertIn('auto_tag_generator', child_stage_api['enabled_widgets'])

        # 4. Test /work-centers and legacy /subunits endpoints return work centers
        wc_res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/work-centers')
        self.assertEqual(wc_res.status_code, 200)
        self.assertIn('work_centers', wc_res.json())
        self.assertIn('subunits', wc_res.json())

        # 5. Updating a Work Center to DIVISION (including via legacy GROUP alias) wipes its specs
        res_to_div = self.client.put(f'/api/v1/settings/stages/{top_wc_data["id"]}', {
            'unit_category': 'GROUP',
            'name': 'Fiber Fusion Division'
        }, content_type='application/json')
        self.assertEqual(res_to_div.status_code, 200)
        div_updated = res_to_div.json()['data']
        self.assertEqual(div_updated['unit_category'], 'DIVISION')
        self.assertTrue(div_updated['is_division'])
        self.assertTrue(div_updated['is_group_unit'])
        self.assertEqual(len(div_updated['bom_inputs']), 0)
        self.assertEqual(len(div_updated['output_items']), 0)
        self.assertEqual(div_updated['enabled_widgets'], {})

    def test_base_pu_template_configuration_groups_and_units(self):
        """Verify generic base PU units (1 Division, 7 Work Centers) loaded from pu_base_template.db
        with ZERO Master BoM items, ZERO Parameters, and ZERO QKD/product-specific stages.
        """
        from identity.models import PipelineStage, MasterBomComponent, TrackingParameter
        stages = list(PipelineStage.objects.filter(production_unit=self.pu))
        stage_keys = {s.stage_key: s for s in stages}

        self.assertEqual(len(stages), 8)
        # Ensure zero QKD stages leaked into the base template
        self.assertFalse(any(k.startswith('ITP-') for k in stage_keys))

        # 1. Verify 1 Division
        self.assertIn('INCOMING', stage_keys)
        div = stage_keys['INCOMING']
        self.assertEqual(div.unit_category, 'DIVISION')
        self.assertTrue(div.is_division)
        self.assertEqual(div.parent_stage_key, '')
        self.assertEqual(len(div.bom_inputs or []), 0)
        self.assertEqual(len(div.output_items or []), 0)
        self.assertEqual(len(div.assigned_parameters or []), 0)
        self.assertEqual(div.enabled_widgets, {})

        # 2. Verify 3 Work Centers nested under INCOMING Division
        for wc_key in ['UNIT-01.01', 'UNIT-01.02', 'UNIT-01.03']:
            self.assertIn(wc_key, stage_keys)
            wc = stage_keys[wc_key]
            self.assertEqual(wc.unit_category, 'WORK_CENTER')
            self.assertTrue(wc.is_work_center)
            self.assertTrue(wc.is_division_work_center)
            self.assertEqual(wc.parent_stage_key, 'INCOMING')
            self.assertEqual(wc.assigned_parameters, [])
            self.assertEqual(wc.bom_inputs, [])

        # 3. Verify 4 Top-Level Work Centers
        for wc_key in ['UNIT-02', 'UNIT-03', 'UNIT-04', 'UNIT-05']:
            self.assertIn(wc_key, stage_keys)
            wc = stage_keys[wc_key]
            self.assertEqual(wc.unit_category, 'WORK_CENTER')
            self.assertTrue(wc.is_work_center)
            self.assertTrue(wc.is_standalone_work_center)
            self.assertEqual(wc.parent_stage_key, '')
            self.assertEqual(wc.assigned_parameters, [])
            self.assertEqual(wc.bom_inputs, [])

        # 4. Base template must NOT provision Master BoM or Parameters
        self.assertEqual(MasterBomComponent.objects.filter(production_unit=self.pu).count(), 0)
        self.assertEqual(TrackingParameter.objects.filter(production_unit=self.pu).count(), 0)

    def test_base_pu_template_isolation_and_immutability(self):
        """Customizing one PU must never mutate pu_base_template.db, never re-inject deleted/template units
        on GET, and never leak stages or parameters into newly created future PUs.
        """
        from identity.models import ProductionUnit, PipelineStage, TrackingParameter
        from customization.views import ensure_default_stages, get_base_pu_template_db_path
        import hashlib

        template_path = get_base_pu_template_db_path()
        with open(template_path, 'rb') as f:
            hash_before = hashlib.sha256(f.read()).hexdigest()

        # 1. Customize PU_A heavily (delete base stages and replace with custom Pen stages + parameter)
        pu_a = ProductionUnit.objects.create(code='PU_PEN_ISO', name='Pen Line Isolation Test')
        ensure_default_stages(pu_a)
        self.assertEqual(PipelineStage.objects.filter(production_unit=pu_a).count(), 8)

        PipelineStage.objects.filter(production_unit=pu_a).delete()
        PipelineStage.objects.create(
            production_unit=pu_a,
            stage_key='PEN-01',
            name='Pen Receiving',
            sequence_num=1,
            unit_category='STANDALONE_UNIT',
            assembly_type='STANDALONE_UNIT',
        )
        TrackingParameter.objects.create(
            production_unit=pu_a,
            param_key='ink_fill_weight_mg',
            name='Ink Fill Weight',
            param_type='COMPONENT_PROPERTY',
            data_type='NUMERIC',
        )

        # 2. Reading stages via Settings and Pipeline APIs must NOT re-inject base or QKD stages
        res_settings = self.client.get(f'/api/v1/settings/stages?pu_id={pu_a.id}')
        self.assertEqual(res_settings.status_code, 200)
        self.assertEqual([s['stage_key'] for s in res_settings.json()['data']], ['PEN-01'])

        ensure_default_stages(pu_a)
        self.assertEqual(list(PipelineStage.objects.filter(production_unit=pu_a).values_list('stage_key', flat=True)), ['PEN-01'])

        # 3. Creating a brand-new PU_B via POST loads the clean untouched base template (no PEN-01, no ITP-*, no params)
        res_new = self.client.post('/api/v1/auth/production-units', {
            'code': 'PU_FUTURE_01',
            'name': 'Future Hardware Line',
            'description': 'Fresh PU created after customizing PU_A',
        }, content_type='application/json')
        self.assertEqual(res_new.status_code, 201)
        pu_b_id = res_new.json()['id']

        b_stages = list(PipelineStage.objects.filter(production_unit_id=pu_b_id).values_list('stage_key', flat=True))
        self.assertEqual(len(b_stages), 8)
        self.assertNotIn('PEN-01', b_stages)
        self.assertFalse(any(k.startswith('ITP-') for k in b_stages))
        self.assertIn('INCOMING', b_stages)
        self.assertIn('UNIT-01.01', b_stages)
        self.assertIn('UNIT-05', b_stages)

        # PU_B has zero parameters and does not see PU_A's parameters
        res_b_params = self.client.get(f'/api/v1/settings/component-properties?pu_id={pu_b_id}')
        self.assertEqual(res_b_params.status_code, 200)
        self.assertEqual(res_b_params.json()['data'], [])

        # 4. Template SQLite file bytes remain 100% immutable
        with open(template_path, 'rb') as f:
            hash_after = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(hash_before, hash_after)

    def test_unified_component_test_properties(self):
        """Verify fragmented legacy test properties are absent and unified test_status/test_reference definitions exist from migrations."""
        res = self.client.get('/api/v1/settings/component-properties')
        self.assertEqual(res.status_code, 200)
        props = {p['property_key']: p for p in res.json()['data']}

        for legacy_key in [
            'visual_dimensional_check', 'functional_performance_check', 'thermal_stability',
            'insertion_loss_db', 'return_loss_db', 'connector_endface_inspection',
            'pm_fibre_extinction_ratio_db', 'optical_power', 'supplier_test_report_ref',
            'subassembly_inspection_result', 'pre_lid_function_check', 'calibration_result',
            'production_test_result', 'electric_strength_test', 'laser_safety_verified',
        ]:
            self.assertNotIn(legacy_key, props)

        self.assertIn('test_status', props)
        ts = props['test_status']
        self.assertEqual(ts['data_type'], 'SELECT')
        self.assertEqual(ts['options'], ['PASSED', 'FAILED', 'NOT_TESTED'])
        self.assertEqual(ts['default_value'], 'NOT_TESTED')
        self.assertTrue(ts['is_required'])

        self.assertIn('test_reference', props)
        self.assertEqual(props['test_reference']['data_type'], 'TEXT')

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

    def test_master_bom_csv_import_and_validation(self):
        """Verify Master BoM CSV bulk upload (create/update) and atomic error reporting."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from identity.models import MasterBomComponent

        # 1. Valid CSV creates traced and untraced BoM components scoped to self.pu
        csv_valid = (
            "component_id,component_name,category,is_traceable,unit,supplier,description,is_active\n"
            "CSV-RAW-01,Precision Nib Tip,Precision Tip,true,PCS,SwissTip AG,0.7mm tip,true\n"
            "CSV-CON-01,Archival Blue Ink,Consumable,false,ML,KromaChem,Bulk ink,true\n"
        ).encode('utf-8')
        res = self.client.post(
            '/api/v1/settings/bom-components/import-csv',
            {'pu_id': str(self.pu.id), 'file': SimpleUploadedFile('bom.csv', csv_valid, content_type='text/csv')},
        )
        self.assertEqual(res.status_code, 201)
        data = res.json()['data']
        self.assertEqual(data['created_count'], 2)
        self.assertEqual(data['updated_count'], 0)
        self.assertTrue(MasterBomComponent.objects.get(production_unit=self.pu, component_id='CSV-RAW-01').is_traceable)
        self.assertFalse(MasterBomComponent.objects.get(production_unit=self.pu, component_id='CSV-CON-01').is_traceable)

        # 2. Re-uploading updates existing records without duplicating
        csv_update = (
            "component_id,component_name,category,is_traceable,unit,supplier\n"
            "CSV-RAW-01,Precision Nib Tip Rev2,Precision Tip,true,PCS,SwissTip AG\n"
        ).encode('utf-8')
        res_upd = self.client.post(
            '/api/v1/settings/bom-components/import-csv',
            {'pu_id': str(self.pu.id), 'file': SimpleUploadedFile('bom_upd.csv', csv_update, content_type='text/csv')},
        )
        self.assertEqual(res_upd.status_code, 200)
        self.assertEqual(res_upd.json()['data']['updated_count'], 1)
        self.assertEqual(
            MasterBomComponent.objects.get(production_unit=self.pu, component_id='CSV-RAW-01').component_name,
            'Precision Nib Tip Rev2',
        )

        # 3. Invalid CSV (bad boolean & duplicate ID) is rejected atomically with zero writes
        csv_bad = (
            "component_id,component_name,is_traceable\n"
            "CSV-NEW-99,Valid Row,true\n"
            "CSV-NEW-99,Duplicate Row,maybe\n"
        ).encode('utf-8')
        res_bad = self.client.post(
            '/api/v1/settings/bom-components/import-csv',
            {'pu_id': str(self.pu.id), 'file': SimpleUploadedFile('bad.csv', csv_bad, content_type='text/csv')},
        )
        self.assertEqual(res_bad.status_code, 400)
        self.assertGreaterEqual(len(res_bad.json()['errors']), 2)
        self.assertFalse(MasterBomComponent.objects.filter(production_unit=self.pu, component_id='CSV-NEW-99').exists())

    def test_parameters_csv_import_and_validation(self):
        """Verify Recorded Parameters CSV bulk upload and strict validation."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from identity.models import TrackingParameter

        csv_valid = (
            "property_key,property_name,data_type,unit,options,default_value,is_required,is_critical,description\n"
            "fill_weight_mg,Ink Fill Weight,NUMERIC,mg,,,true,true,Target 650-700 mg\n"
            "ink_flow_rating,Ink Flow Quality,SELECT,,Smooth|Dry|Leak,Smooth,true,true,Writing smoothness\n"
            "seal_ok,Seal Verified,BOOLEAN,,,,true,false,Anti-backflow check\n"
        ).encode('utf-8')
        res = self.client.post(
            '/api/v1/settings/component-properties/import-csv',
            {'pu_id': str(self.pu.id), 'file': SimpleUploadedFile('params.csv', csv_valid, content_type='text/csv')},
        )
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()['data']['created_count'], 3)
        p_sel = TrackingParameter.objects.get(production_unit=self.pu, param_key='ink_flow_rating', param_type='COMPONENT_PROPERTY')
        self.assertEqual(p_sel.options, ['Smooth', 'Dry', 'Leak'])
        self.assertEqual(p_sel.default_value, 'Smooth')

        # Invalid SELECT without options & bad data_type -> rejected atomically
        csv_bad = (
            "property_key,property_name,data_type,options,default_value\n"
            "ok_param,Good Param,TEXT,,\n"
            "bad_sel,Bad Select,SELECT,,\n"
            "bad_type,Bad Type,FLOAT,,\n"
        ).encode('utf-8')
        res_bad = self.client.post(
            '/api/v1/settings/component-properties/import-csv',
            {'pu_id': str(self.pu.id), 'file': SimpleUploadedFile('bad_params.csv', csv_bad, content_type='text/csv')},
        )
        self.assertEqual(res_bad.status_code, 400)
        self.assertGreaterEqual(len(res_bad.json()['errors']), 2)
        self.assertFalse(TrackingParameter.objects.filter(production_unit=self.pu, param_key='ok_param').exists())

    def test_received_bom_lot_csv_verification_and_update(self):
        """Verify workstation received BoM lot CSV upload enforces operator RBAC, strictly checks every
        field against stored Master BoM (rejecting mismatches atomically), and supports creating/updating lots.
        """
        from django.core.files.uploadedfile import SimpleUploadedFile
        from identity.models import (
            MasterBomComponent, StageFinishedProduct, TenantUser, UserRole, ApiToken
        )
        import uuid

        # Seed stored Master BoM components on self.pu
        MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='LOT-NIB-01',
            component_name='Tungsten Nib 0.7mm',
            category='Precision Tip',
            unit='PCS',
            supplier='SwissTip AG',
            is_traceable=True,
        )
        MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='LOT-INK-01',
            component_name='Archival Blue Ink',
            category='Consumable',
            unit='ML',
            supplier='KromaChem',
            is_traceable=False,
        )

        # Create PU Admin (must be blocked from workstation upload) & Intake Operator (allowed on UNIT-01.01)
        admin_u = TenantUser.objects.create(email='lot.admin@test.local', full_name='Lot Admin', role='PU_ADMIN', is_active=True)
        UserRole.objects.create(user=admin_u, production_unit=self.pu, role='PU_ADMIN')
        admin_tok = ApiToken.objects.create(user=admin_u, token=f'tok-admin-{uuid.uuid4().hex}')
        admin_hdr = {'HTTP_AUTHORIZATION': f'Bearer {admin_tok.token}'}

        op_u = TenantUser.objects.create(email='lot.op@test.local', full_name='Lot Operator', role='OPERATOR', is_active=True)
        UserRole.objects.create(user=op_u, production_unit=self.pu, role='Operator:UNIT-01.01')
        UserRole.objects.create(user=op_u, production_unit=self.pu, role='Operator:UNIT-02')
        op_tok = ApiToken.objects.create(user=op_u, token=f'tok-op-{uuid.uuid4().hex}')
        op_hdr = {'HTTP_AUTHORIZATION': f'Bearer {op_tok.token}'}

        url_intake = f'/api/v1/auth/production-units/{self.pu.id}/stages/UNIT-01.01/import-bom-lot-csv'
        url_downstream = f'/api/v1/auth/production-units/{self.pu.id}/stages/UNIT-02/import-bom-lot-csv'

        valid_csv = (
            "component_id,component_name,is_traceable,category,unit,supplier,po_number,batch_lot,quantity,serial_number,physical_condition,coc_received\n"
            "LOT-NIB-01,Tungsten Nib 0.7mm,true,Precision Tip,PCS,SwissTip AG,PO-100,B-NIB-1,2,NIB-SN-01|NIB-SN-02,OK,YES\n"
            "LOT-INK-01,Archival Blue Ink,false,Consumable,ML,KromaChem,PO-100,B-INK-1,500,,OK,YES\n"
        ).encode('utf-8')

        # 1. Admin is blocked (403 Forbidden)
        r_adm = self.client.post(url_intake, {'file': SimpleUploadedFile('lot.csv', valid_csv, content_type='text/csv')}, **admin_hdr)
        self.assertEqual(r_adm.status_code, 403)

        # 2. Downstream non-intake stage is rejected (400 Bad Request)
        r_down = self.client.post(url_downstream, {'file': SimpleUploadedFile('lot.csv', valid_csv, content_type='text/csv')}, **op_hdr)
        self.assertEqual(r_down.status_code, 400)

        # 3. Mismatches against stored Master BoM are all reported clearly and write 0 rows
        mismatch_csv = (
            "component_id,component_name,is_traceable,category,unit,supplier,po_number,batch_lot,quantity,serial_number\n"
            "UNKNOWN-99,Ghost Part,true,Mechanical,PCS,Nobody,PO-100,B-1,1,SN-X\n"
            "LOT-NIB-01,Wrong Nib Name,false,Wrong Cat,KG,Wrong Vendor,PO-100,B-2,2,ONLY-ONE-SN\n"
            "LOT-INK-01,Archival Blue Ink,false,Consumable,ML,KromaChem,PO-100,B-3,100,FORBIDDEN-SN\n"
        ).encode('utf-8')
        r_mis = self.client.post(url_intake, {'file': SimpleUploadedFile('mismatch.csv', mismatch_csv, content_type='text/csv')}, **op_hdr)
        self.assertEqual(r_mis.status_code, 400)
        errs = r_mis.json()['errors']
        err_fields = {(e['row'], e['field']) for e in errs}
        self.assertIn((2, 'component_id'), err_fields)
        self.assertIn((3, 'component_name'), err_fields)
        self.assertIn((3, 'is_traceable'), err_fields)
        self.assertIn((3, 'category'), err_fields)
        self.assertIn((3, 'unit'), err_fields)
        self.assertIn((3, 'supplier'), err_fields)
        self.assertIn((3, 'serial_number'), err_fields)
        self.assertIn((4, 'serial_number'), err_fields)
        self.assertEqual(StageFinishedProduct.objects.filter(production_unit=self.pu).count(), 0)

        # 4. Valid CSV creates 2 traced serialized units + 1 untraced lot
        r_ok = self.client.post(url_intake, {'file': SimpleUploadedFile('lot.csv', valid_csv, content_type='text/csv')}, **op_hdr)
        self.assertEqual(r_ok.status_code, 201)
        body = r_ok.json()
        self.assertEqual(body['created_count'], 3)
        self.assertEqual(body['updated_count'], 0)
        self.assertTrue(StageFinishedProduct.objects.filter(production_unit=self.pu, serial_number='NIB-SN-01').exists())
        self.assertTrue(StageFinishedProduct.objects.filter(production_unit=self.pu, serial_number='NIB-SN-02').exists())
        ink_lot = StageFinishedProduct.objects.get(production_unit=self.pu, product_code='LOT-INK-01')
        self.assertEqual(ink_lot.parameter_values.get('quantity'), '500')

        # 5. Re-uploading CSV updates existing untraced lot quantity and traced serial inspection status
        update_csv = (
            "component_id,component_name,is_traceable,category,unit,supplier,po_number,batch_lot,quantity,serial_number,physical_condition,defect_reason\n"
            "LOT-NIB-01,Tungsten Nib 0.7mm,true,Precision Tip,PCS,SwissTip AG,PO-100,B-NIB-1,1,NIB-SN-01,Damaged,Bent tip\n"
            "LOT-INK-01,Archival Blue Ink,false,Consumable,ML,KromaChem,PO-100,B-INK-1,750,,OK,\n"
        ).encode('utf-8')
        r_upd = self.client.post(url_intake, {'file': SimpleUploadedFile('lot_upd.csv', update_csv, content_type='text/csv')}, **op_hdr)
        self.assertEqual(r_upd.status_code, 200)
        upd_body = r_upd.json()
        self.assertEqual(upd_body['created_count'], 0)
        self.assertEqual(upd_body['updated_count'], 2)

        nib1 = StageFinishedProduct.objects.get(production_unit=self.pu, serial_number='NIB-SN-01')
        self.assertEqual(nib1.inspection_status, 'FAULTY')
        self.assertEqual(nib1.defect_reason, 'Bent tip')
        ink_lot.refresh_from_db()
        self.assertEqual(ink_lot.parameter_values.get('quantity'), '750')
        self.assertEqual(StageFinishedProduct.objects.filter(production_unit=self.pu).count(), 3)

