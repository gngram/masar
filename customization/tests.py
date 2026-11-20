from django.test import TestCase, Client
from customization.models import MasterBomComponent, ComponentPropertyDefinition

class CustomizationTests(TestCase):
    def setUp(self):
        self.client = Client()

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
        # 1. GET list (seeds defaults)
        res = self.client.get('/api/v1/settings/bom-components')
        self.assertEqual(res.status_code, 200)
        data = res.json()['data']
        self.assertGreaterEqual(len(data), 1)

        # 2. POST create component
        payload = {
            'component_id': 'COMP-QKD-TX',
            'component_name': 'Quantum Alice Transmitter Laser',
            'description': 'High precision optical transmitter diode'
        }
        res_create = self.client.post('/api/v1/settings/bom-components', payload, content_type='application/json')
        self.assertEqual(res_create.status_code, 201)
        created = res_create.json()['data']
        self.assertEqual(created['component_id'], 'COMP-QKD-TX')
        self.assertEqual(created['component_name'], 'Quantum Alice Transmitter Laser')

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
        res_detail = self.client.get('/api/v1/settings/bom-components/COMP-QKD-TX')
        self.assertEqual(res_detail.status_code, 200)
        self.assertEqual(res_detail.json()['data']['component_name'], 'Quantum Alice Transmitter Laser')

        # 7. PUT update
        res_update = self.client.put('/api/v1/settings/bom-components/COMP-QKD-TX', {
            'component_name': 'Alice Transmitter Laser v2',
            'description': 'Updated specs'
        }, content_type='application/json')
        self.assertEqual(res_update.status_code, 200)
        self.assertEqual(res_update.json()['data']['component_name'], 'Alice Transmitter Laser v2')

        # 8. DELETE component
        res_del = self.client.delete('/api/v1/settings/bom-components/COMP-QKD-TX')
        self.assertEqual(res_del.status_code, 200)

        res_after = self.client.get('/api/v1/settings/bom-components/COMP-QKD-TX')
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

