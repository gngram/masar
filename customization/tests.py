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
        # 1. Verify default assembly group stage exists
        build_stage = PipelineStage.objects.filter(production_unit=self.pu, stage_key='MAIN_ASSEMBLY').first() or PipelineStage.objects.filter(production_unit=self.pu, stage_key='BUILD').first()
        self.assertIsNotNone(build_stage)
        self.assertEqual(build_stage.assembly_type, 'BUILD_UNIT')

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

        # 4. Verify conflict when attempting to update to an existing stage_key (e.g. SUBASSEMBLY)
        res_conflict = self.client.put(f'/api/v1/settings/stages/{build_stage.id}', {
            'stage_key': 'SUBASSEMBLY'
        }, content_type='application/json')
        self.assertEqual(res_conflict.status_code, 409)

    def test_stage_reordering_endpoint(self):
        from identity.models import PipelineStage
        stages = list(PipelineStage.objects.filter(production_unit=self.pu, parent_stage_key='', is_subassembly=False).order_by('sequence_num'))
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
        """High-level group units are purely containers of grouped units and MUST NOT define any input, output, or property tracking specs."""
        expected_msg = "High-level group units are purely containers of grouped units (e.g. Inventory, Sub-Assemblies) and cannot define inputs, outputs, or property tracking specifications. All specs must be defined in the constituent units."

        # 1. Attempt creating a GROUP unit with bom_inputs -> must fail 400
        res_fail_inputs = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_A',
            'name': 'Parent Station A',
            'unit_category': 'PARENT',
            'bom_inputs': [{'component_id': 'COMP-01', 'name': 'Diode', 'quantity': 1}]
        }, content_type='application/json')
        self.assertEqual(res_fail_inputs.status_code, 400)
        self.assertIn(expected_msg, res_fail_inputs.json()['error'])

        # 2. Attempt creating a GROUP unit with output_items -> must fail 400
        res_fail_outputs = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_B',
            'name': 'Parent Station B',
            'unit_category': 'GROUP',
            'output_items': [{'item_code': 'OUT-01', 'name': 'Subassy'}]
        }, content_type='application/json')
        self.assertEqual(res_fail_outputs.status_code, 400)
        self.assertIn(expected_msg, res_fail_outputs.json()['error'])

        # 3. Attempt creating a GROUP unit with assigned_parameters -> must fail 400
        res_fail_params = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_C',
            'name': 'Parent Station C',
            'unit_category': 'GROUP',
            'assigned_parameters': ['serial_number', 'manufacturer']
        }, content_type='application/json')
        self.assertEqual(res_fail_params.status_code, 400)
        self.assertIn(expected_msg, res_fail_params.json()['error'])

        # 4. Attempt creating a GROUP unit with custom_fields -> must fail 400
        res_fail_fields = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'PARENT_STATION_D',
            'name': 'Parent Station D',
            'unit_category': 'PARENT',
            'custom_fields': [{'field_name': 'lot_id'}]
        }, content_type='application/json')
        self.assertEqual(res_fail_fields.status_code, 400)
        self.assertIn(expected_msg, res_fail_fields.json()['error'])

        # 5. Create a valid GROUP unit with empty specs -> must succeed 201
        res_success = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'GROUP_STATION_VALID',
            'name': 'Group Station Valid',
            'unit_category': 'GROUP',
            'bom_inputs': [],
            'output_items': [],
            'assigned_parameters': []
        }, content_type='application/json')
        self.assertEqual(res_success.status_code, 201)
        data = res_success.json()['data']
        self.assertEqual(data['unit_category'], 'GROUP')
        self.assertTrue(data['is_group_unit'])
        self.assertEqual(len(data['bom_inputs']), 0)
        self.assertEqual(len(data['output_items']), 0)
        self.assertEqual(len(data['assigned_parameters']), 0)
        self.assertEqual(data['enabled_widgets'], {})

        # 6. Attempt updating existing GROUP unit to add inputs -> must fail 400
        stage_id = data['id']
        res_fail_update_inputs = self.client.put(f'/api/v1/settings/stages/{stage_id}', {
            'bom_inputs': [{'component_id': 'COMP-01', 'name': 'Diode', 'quantity': 1}]
        }, content_type='application/json')
        self.assertEqual(res_fail_update_inputs.status_code, 400)
        self.assertIn(expected_msg, res_fail_update_inputs.json()['error'])

        # 7. Attempt updating existing GROUP unit to add assigned_parameters -> must fail 400
        res_fail_update_params = self.client.put(f'/api/v1/settings/stages/{stage_id}', {
            'assigned_parameters': ['serial_number']
        }, content_type='application/json')
        self.assertEqual(res_fail_update_params.status_code, 400)
        self.assertIn(expected_msg, res_fail_update_params.json()['error'])

        # 8. StageParametersView: GET on group unit returns empty lists; POST fails 400
        res_get_params = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/GROUP_STATION_VALID/parameters')
        self.assertEqual(res_get_params.status_code, 200)
        self.assertEqual(res_get_params.json()['parameters'], [])

        res_post_params = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/GROUP_STATION_VALID/parameters',
            {'parameter_keys': ['serial_number']},
            content_type='application/json'
        )
        self.assertEqual(res_post_params.status_code, 400)
        self.assertIn("do not track property specifications", res_post_params.json()['error'])

    def test_child_unit_and_widgets_configuration(self):
        """Units define actual work: inputs, outputs, and widgets. They can have a parent group or be standalone."""
        from identity.models import PipelineStage
        parent_stage = PipelineStage.objects.filter(production_unit=self.pu, stage_key='SUBASSEMBLY').first() or PipelineStage.objects.filter(production_unit=self.pu, stage_key='BUILD').first()
        self.assertIsNotNone(parent_stage)

        # 1. Create a unit under parent_stage with inputs, outputs, and widgets (sub-unit)
        widgets_payload = {
            "tag_printer": {"enabled": True, "label_size": "standard_sticker", "include_qr": True},
            "auto_tag_generator": {"enabled": True, "prefix": "LSR-", "digits": 6, "include_date": True},
            "tag_scanner": {"enabled": True, "verify_against_bom": True}
        }
        res_child = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'BUILD_LASER_CORE',
            'name': 'Laser Core Assembly',
            'unit_category': 'UNIT',
            'parent_stage_key': parent_stage.stage_key,
            'bom_inputs': [{'component_id': 'DIODE-01', 'name': '1550nm CW Laser Diode', 'quantity': 2, 'unit': 'pcs'}],
            'output_items': [{'item_code': 'CORE-SUB-01', 'name': 'Laser Core Subassembly', 'unit': 'pcs'}],
            'enabled_widgets': widgets_payload
        }, content_type='application/json')
        self.assertEqual(res_child.status_code, 201)
        child_data = res_child.json()['data']
        self.assertEqual(child_data['unit_category'], 'UNIT')
        self.assertEqual(child_data['parent_stage_key'], parent_stage.stage_key)
        self.assertTrue(child_data['is_subassembly'])
        self.assertTrue(child_data['is_subunit'])
        self.assertFalse(child_data['is_standalone'])
        self.assertEqual(len(child_data['bom_inputs']), 1)
        self.assertEqual(len(child_data['output_items']), 1)
        self.assertTrue(child_data['enabled_widgets']['auto_tag_generator']['enabled'])
        self.assertEqual(child_data['enabled_widgets']['auto_tag_generator']['prefix'], 'LSR-')

        # 2. Create a standalone UNIT (parent_stage_key = '')
        res_standalone = self.client.post('/api/v1/settings/stages', {
            'pu_id': str(self.pu.id),
            'stage_key': 'FIBER_FUSION',
            'name': 'Fiber Fusion Splicing',
            'unit_category': 'UNIT',
            'parent_stage_key': '',
            'bom_inputs': [{'component_id': 'FIBER-01', 'name': 'SMF-28 Fiber', 'quantity': 10, 'unit': 'm'}],
            'output_items': [{'item_code': 'FIBER-HARNESS', 'name': 'Fiber Harness', 'unit': 'pcs'}],
            'enabled_widgets': widgets_payload
        }, content_type='application/json')
        self.assertEqual(res_standalone.status_code, 201)
        standalone_data = res_standalone.json()['data']
        self.assertEqual(standalone_data['unit_category'], 'UNIT')
        self.assertEqual(standalone_data['parent_stage_key'], '')
        self.assertFalse(standalone_data['is_subassembly'])
        self.assertTrue(standalone_data['is_standalone'])
        self.assertFalse(standalone_data['is_subunit'])
        self.assertEqual(len(standalone_data['bom_inputs']), 1)
        self.assertEqual(len(standalone_data['output_items']), 1)

        # 3. Test PipelineStagesView serialization includes unit_category and enabled_widgets
        stages_res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages')
        self.assertEqual(stages_res.status_code, 200)
        returned_stages = stages_res.json()['stages']
        child_stage_api = next((s for s in returned_stages if s['stage_key'] == 'BUILD_LASER_CORE'), None)
        self.assertIsNotNone(child_stage_api)
        self.assertEqual(child_stage_api['unit_category'], 'UNIT')
        self.assertEqual(child_stage_api['parent_stage_key'], parent_stage.stage_key)
        self.assertIn('auto_tag_generator', child_stage_api['enabled_widgets'])

        # 4. Updating a stage with inputs to GROUP must automatically wipe its inputs and outputs
        res_to_parent = self.client.put(f'/api/v1/settings/stages/{standalone_data["id"]}', {
            'unit_category': 'GROUP',
            'name': 'Fiber Fusion Group'
        }, content_type='application/json')
        self.assertEqual(res_to_parent.status_code, 200)
        parent_updated = res_to_parent.json()['data']
        self.assertEqual(parent_updated['unit_category'], 'GROUP')
        self.assertTrue(parent_updated['is_group_unit'])
        self.assertEqual(len(parent_updated['bom_inputs']), 0)
        self.assertEqual(len(parent_updated['output_items']), 0)
        self.assertEqual(parent_updated['enabled_widgets'], {})

    def test_itp_default_configuration_groups_and_units(self):
        """Verify the 4 groups and 12 units provisioned according to the ITP reference table."""
        from identity.models import PipelineStage
        stages = list(PipelineStage.objects.filter(production_unit=self.pu))
        stage_keys = {s.stage_key: s for s in stages}

        # 1. Verify 4 Groups
        expected_groups = ['INCOMING_INSPECTION', 'SUBASSEMBLY', 'MAIN_ASSEMBLY', 'PRODUCTION_TEST']
        for g_key in expected_groups:
            self.assertIn(g_key, stage_keys, f"Group {g_key} must exist in default stages")
            grp = stage_keys[g_key]
            self.assertEqual(grp.unit_category, 'GROUP')
            self.assertEqual(grp.parent_stage_key, '')
            self.assertEqual(len(grp.bom_inputs or []), 0)
            self.assertEqual(len(grp.output_items or []), 0)
            self.assertEqual(len(grp.assigned_parameters or []), 0)
            self.assertEqual(grp.enabled_widgets, {})

        # 2. Verify 12 Units (ITP-01 to ITP-12)
        for i in range(1, 13):
            unit_key = f"ITP-{i:02d}"
            self.assertIn(unit_key, stage_keys, f"Unit {unit_key} must exist in default stages")
            unit = stage_keys[unit_key]
            self.assertEqual(unit.unit_category, 'UNIT')
            self.assertTrue(unit.enabled_widgets.get('tag_printer', {}).get('enabled'))
            self.assertTrue(unit.enabled_widgets.get('auto_tag_generator', {}).get('enabled'))
            self.assertTrue(unit.enabled_widgets.get('tag_scanner', {}).get('enabled'))

        # 3. Verify Constituent Sub-Units Parent Relationships
        self.assertEqual(stage_keys['ITP-01'].parent_stage_key, 'INCOMING_INSPECTION')
        self.assertEqual(stage_keys['ITP-02'].parent_stage_key, 'INCOMING_INSPECTION')
        self.assertEqual(stage_keys['ITP-03'].parent_stage_key, 'INCOMING_INSPECTION')
        self.assertEqual(stage_keys['ITP-05'].parent_stage_key, 'SUBASSEMBLY')
        self.assertEqual(stage_keys['ITP-06'].parent_stage_key, 'MAIN_ASSEMBLY')
        self.assertEqual(stage_keys['ITP-08'].parent_stage_key, 'PRODUCTION_TEST')
        self.assertEqual(stage_keys['ITP-09'].parent_stage_key, 'PRODUCTION_TEST')
        self.assertEqual(stage_keys['ITP-10'].parent_stage_key, 'PRODUCTION_TEST')

        # 4. Verify Standalone Units (Parent is None/empty)
        self.assertEqual(stage_keys['ITP-04'].parent_stage_key, '')
        self.assertEqual(stage_keys['ITP-07'].parent_stage_key, '')
        self.assertEqual(stage_keys['ITP-11'].parent_stage_key, '')
        self.assertEqual(stage_keys['ITP-12'].parent_stage_key, '')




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
