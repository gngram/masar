from django.test import TestCase, Client
from identity.models import (
    ServerAdmin, ProductionUnit, TenantUser, UserRole,
    PipelineStage, StageFinishedProduct
)

class IdentityTests(TestCase):
    def setUp(self):
        self.client = Client()
        ServerAdmin.objects.filter(email="admin@tii.ae").delete()
        self.admin = ServerAdmin.objects.create(
            email="admin@tii.ae",
            full_name="Super Admin",
            role="SERVER_SUPER_ADMIN"
        )
        self.admin.set_password("AdminPass123!")
        self.admin.save()

        self.pu = ProductionUnit.objects.create(code="PU_01", name="Unit 1")

        self.user = TenantUser.objects.create(
            email="engineer@tii.ae",
            full_name="Alice Engineer",
            is_active=True
        )
        self.user.set_password("UserPass123!")
        self.user.save()
        UserRole.objects.create(user=self.user, role="LINE_ENGINEER", production_unit=self.pu)

    def test_admin_login(self):
        res = self.client.post('/api/v1/identity/login', {
            'email': 'admin@tii.ae',
            'password': 'AdminPass123!'
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['is_server_admin'])
        self.assertTrue(data['token'].startswith('adm_'))
        self.assertEqual(data['admin']['full_name'], 'Super Admin')

    def test_admin_login_sanitizes_password_full_name(self):
        # Even if admin.full_name is accidentally stored as their password
        self.admin.full_name = "AdminPass123!"
        self.admin.save()
        res = self.client.post('/api/v1/identity/login', {
            'email': 'admin@tii.ae',
            'password': 'AdminPass123!'
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertNotEqual(data['admin']['full_name'], 'AdminPass123!')
        self.assertEqual(data['admin']['full_name'], 'Server Admin')

    def test_user_login(self):
        res = self.client.post('/api/v1/identity/login', {
            'email': 'engineer@tii.ae',
            'password': 'UserPass123!'
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertFalse(data['is_server_admin'])
        self.assertTrue(data['token'].startswith('usr_'))

    def test_invalid_login(self):
        res = self.client.post('/api/v1/identity/login', {
            'email': 'admin@tii.ae',
            'password': 'WrongPassword'
        }, content_type='application/json')
        self.assertEqual(res.status_code, 401)

    def test_invite_user_with_stages(self):
        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/invite-user', {
            'email': 'cleanroom.tech@tii.ae',
            'one_time_password': 'TempPassword99!',
            'stages': ['RECEIVE', 'INSPECT']
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn('Operator:RECEIVE', data['roles'])
        self.assertIn('Operator:INSPECT', data['roles'])

        # Verify UserRole entries in DB
        invited_user = TenantUser.objects.get(email='cleanroom.tech@tii.ae')
        self.assertFalse(invited_user.is_active)
        roles = list(invited_user.roles.values_list('role', flat=True))
        self.assertIn('Operator:RECEIVE', roles)
        self.assertIn('Operator:INSPECT', roles)

    def test_invite_user_with_parent_stage_expands_to_subunits(self):
        from identity.models import PipelineStage
        PipelineStage.objects.get_or_create(production_unit=self.pu, stage_key='INVENTORY', defaults={'name': 'Inventory', 'sequence_num': 1})
        PipelineStage.objects.get_or_create(production_unit=self.pu, stage_key='RECEIVE', defaults={'name': 'Receive', 'parent_stage_key': 'INVENTORY', 'sequence_num': 1})
        PipelineStage.objects.get_or_create(production_unit=self.pu, stage_key='INSPECT', defaults={'name': 'Inspect', 'parent_stage_key': 'INVENTORY', 'sequence_num': 2})

        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/invite-user', {
            'email': 'parent.stage.user@tii.ae',
            'one_time_password': 'TempPassword99!',
            'stages': ['INVENTORY']
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertNotIn('Operator:INVENTORY', data['roles'])
        self.assertIn('Operator:RECEIVE', data['roles'])
        self.assertIn('Operator:INSPECT', data['roles'])

    def test_tracking_parameters_api(self):
        # 1. Create a tracking parameter
        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/parameters', {
            'param_key': 'optical_power',
            'name': 'Optical Output Power',
            'unit': 'dBm',
            'data_type': 'NUMERIC',
            'default_value': '13.5',
            'is_critical': True
        }, content_type='application/json')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()['param_key'], 'optical_power')

        # 2. List parameters
        res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/parameters')
        self.assertEqual(res.status_code, 200)
        params = res.json()['parameters']
        self.assertTrue(any(p['param_key'] == 'optical_power' for p in params))

        # 3. Assign to a stage
        stage = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='INSPECT',
            name='Inspect'
        )
        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/INSPECT/parameters', {
            'parameter_keys': ['optical_power']
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        self.assertIn('optical_power', res.json()['assigned_parameters'])

        # 4. Fetch stage parameters
        res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/INSPECT/parameters')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()['parameters']), 1)
        self.assertEqual(res.json()['parameters'][0]['unit'], 'dBm')

    def test_procured_components_api(self):
        # 1. Create procured component
        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/procured-components', {
            'item_code': 'OPT-LD-1550',
            'name': '1550nm Laser Diode',
            'category': 'Optics',
            'supplier': 'Eblana Photonics',
            'unit': 'PCS',
            'specifications': {'wavelength': '1550nm'}
        }, content_type='application/json')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()['item_code'], 'OPT-LD-1550')

        # 2. List procured components (accessible across Receive, Inspect, Store & Kit)
        res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/procured-components')
        self.assertEqual(res.status_code, 200)
        comps = res.json()['components']
        self.assertEqual(len(comps), 1)
        self.assertEqual(comps[0]['name'], '1550nm Laser Diode')

    def test_subassemblies_api(self):
        # 1. Create sub-assembly under Build with BoM inputs referencing procured part and subassembly output
        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/sub-assemblies', {
            'stage_key': 'BUILD_OPTICAL',
            'name': 'Optical Engine Assembly',
            'sequence_num': 2,
            'description': 'Assembles optical base and laser diode',
            'output_product_name': 'Optical Core Sub-Module',
            'output_product_code': 'ASM-OPT-001',
            'bom_inputs': [
                {'item_code': 'OPT-LD-1550', 'name': 'Laser Diode', 'quantity': 1, 'type': 'procured'},
                {'item_code': 'ASM-BASE-001', 'name': 'Baseplate', 'quantity': 1, 'type': 'subassembly_output'}
            ],
            'assigned_parameters': ['optical_power', 'operating_temperature']
        }, content_type='application/json')
        self.assertEqual(res.status_code, 201)

        # 2. List subassemblies
        res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/sub-assemblies')
        self.assertEqual(res.status_code, 200)
        sub_list = res.json()['sub_assemblies']
        self.assertEqual(len(sub_list), 1)
        sa = sub_list[0]
        self.assertEqual(sa['stage_key'], 'BUILD_OPTICAL')
        self.assertEqual(sa['output_product_code'], 'ASM-OPT-001')
        self.assertEqual(len(sa['bom_inputs']), 2)

    def test_inspect_defect_filtering_and_action(self):
        # Create stage and products
        stage = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='INSPECT',
            name='Inspect'
        )
        p1 = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='INSPECT',
            product_name='1550nm DFB Laser',
            serial_number='SN-OPT-001',
            status='AVAILABLE',
            inspection_status='PENDING'
        )
        p2 = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='INSPECT',
            product_name='1550nm DFB Laser',
            serial_number='SN-OPT-002',
            status='AVAILABLE',
            inspection_status='OK'
        )

        # Mark p1 as FAULTY with defect reason
        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/inspect/{p1.id}', {
            'inspection_status': 'FAULTY',
            'defect_reason': 'Cracked ferrule collar',
            'parameters': {'visual_score': '3.0'},
            'recorded_by': 'QA Engineer'
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['inspection_status'], 'FAULTY')
        self.assertEqual(data['defect_reason'], 'Cracked ferrule collar')

        # Filter by inspection_status=FAULTY
        res_faulty = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/INSPECT/products?inspection_status=FAULTY')
        self.assertEqual(res_faulty.status_code, 200)
        products_faulty = res_faulty.json().get('products', [])
        self.assertEqual(len(products_faulty), 1)
        self.assertEqual(products_faulty[0]['serial_number'], 'SN-OPT-001')
        self.assertEqual(products_faulty[0]['defect_reason'], 'Cracked ferrule collar')

        # Filter by inspection_status=OK
        res_ok = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/INSPECT/products?inspection_status=OK')
        self.assertEqual(res_ok.status_code, 200)
        products_ok = res_ok.json().get('products', [])
        self.assertEqual(len(products_ok), 1)
        self.assertEqual(products_ok[0]['serial_number'], 'SN-OPT-002')

    def test_parameter_carry_forward(self):
        # 1. Product is inspected at INSPECT and gets first parameter
        p = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='INSPECT',
            product_name='Quantum Receiver',
            serial_number='SN-QRX-900',
            status='AVAILABLE',
            inspection_status='OK'
        )
        self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/inspect/{p.id}', {
            'inspection_status': 'OK',
            'parameters': {'visual_score': '9.8'},
            'units': {'visual_score': '/10'},
            'recorded_by': 'Inspector Dave'
        }, content_type='application/json')

        p.refresh_from_db()
        self.assertIn('visual_score', p.parameter_values)
        self.assertEqual(p.parameter_values['visual_score']['value'], '9.8')
        self.assertEqual(p.parameter_values['visual_score']['stage_key'], 'INSPECT')

        # 2. Product progresses to TEST stage and records test parameters
        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/TEST/record-parameters', {
            'product_id': str(p.id),
            'parameters': {'optical_power': '14.2', 'extinction_ratio': '28.5'},
            'units': {'optical_power': 'dBm', 'extinction_ratio': 'dB'},
            'recorded_by': 'Test Eng Sarah'
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)

        p.refresh_from_db()
        # Verify carry-forward: ALL parameters preserved across stages!
        self.assertEqual(len(p.parameter_values), 3)
        self.assertEqual(p.parameter_values['visual_score']['value'], '9.8')
        self.assertEqual(p.parameter_values['visual_score']['stage_key'], 'INSPECT')
        self.assertEqual(p.parameter_values['optical_power']['value'], '14.2')
        self.assertEqual(p.parameter_values['optical_power']['stage_key'], 'TEST')
        self.assertEqual(p.parameter_values['extinction_ratio']['value'], '28.5')
        self.assertEqual(p.parameter_values['extinction_ratio']['stage_key'], 'TEST')

    def test_pu_users_roles_format(self):
        # Verify /auth/production-units/{pu_id}/users returns role objects with 'role' key
        res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/users')
        self.assertEqual(res.status_code, 200)
        users = res.json()['users']
        self.assertTrue(len(users) > 0)
        target_user = next((u for u in users if u['email'] == 'engineer@tii.ae'), None)
        self.assertIsNotNone(target_user)
        self.assertTrue(len(target_user['roles']) > 0)
        # Ensure role has 'role' string property
        self.assertIn('role', target_user['roles'][0])
        self.assertEqual(target_user['roles'][0]['role'], 'LINE_ENGINEER')

    def test_receive_intake_and_serialized_inspection(self):
        # 1. Receive Material Intake batch
        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/RECEIVE/products', {
            'product_code': 'COMP-OPT-001',
            'product_name': 'Optical Modulator',
            'serial_number': 'INTAKE-BATCH-001',
            'status': 'PENDING_INSPECTION',
            'inspection_status': 'PENDING',
            'component_origin': 'PROCURED',
            'immutable_fields': {
                'Quantity': '3',
                'quantity': '3',
                'unit': 'pcs',
                'Manufacturer': 'FiberLabs'
            }
        }, content_type='application/json')
        self.assertEqual(res.status_code, 201)
        intake_id = res.json()['id']

        # 2. Inspect Stage fetches pending intake from Receive
        res_inspect = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/INSPECT/products')
        self.assertEqual(res_inspect.status_code, 200)
        inspect_products = res_inspect.json().get('products', [])
        self.assertTrue(any(p['id'] == intake_id for p in inspect_products))

        # 3. Perform inspection with serialized units (2 OK, 1 FAULTY)
        res_serialize = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/inspect/{intake_id}', {
            'serialized_units': [
                {
                    'serial_number': 'SN-OPT-001',
                    'inspection_status': 'OK',
                    'properties': {'Manufacturer': 'FiberLabs', 'lot': 'LOT-A'}
                },
                {
                    'serial_number': 'SN-OPT-002',
                    'inspection_status': 'OK',
                    'properties': {'Manufacturer': 'FiberLabs', 'lot': 'LOT-A'}
                },
                {
                    'serial_number': 'SN-OPT-003',
                    'inspection_status': 'FAULTY',
                    'defect_reason': 'Cracked housing',
                    'properties': {'Manufacturer': 'FiberLabs', 'lot': 'LOT-A'}
                }
            ],
            'recorded_by': 'QA Lead'
        }, content_type='application/json')
        self.assertEqual(res_serialize.status_code, 200)

        # 4. Check STORE stage has the 2 OK units
        res_store = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/STORE/products')
        self.assertEqual(res_store.status_code, 200)
        store_prods = res_store.json().get('products', [])
        store_sns = [p['serial_number'] for p in store_prods]
        self.assertIn('SN-OPT-001', store_sns)
        self.assertIn('SN-OPT-002', store_sns)
        self.assertNotIn('SN-OPT-003', store_sns)

        # 5. Check INSPECT stage has the 1 FAULTY unit and original intake is INSPECTED
        res_inspect_after = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/INSPECT/products')
        self.assertEqual(res_inspect_after.status_code, 200)
        inspect_after_prods = res_inspect_after.json().get('products', [])
        inspect_after_sns = [p['serial_number'] for p in inspect_after_prods]
        self.assertIn('SN-OPT-003', inspect_after_sns)
        # Original batch is marked INSPECTED so should not appear in pending intakes
        self.assertNotIn('INTAKE-BATCH-001', inspect_after_sns)

    def test_product_detail_and_traceability_get(self):
        prod = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='VERIFY_STORE',
            serial_number='SN-TRACE-999',
            product_code='MOD-01',
            product_name='Modulator Unit',
            status='AVAILABLE',
            inspection_status='OK',
            immutable_fields={'po_number': 'PO-TEST-123', 'supplier': 'Thorlabs', 'is_traceable': True},
            parameter_values={'insertion_loss': {'value': '0.45', 'unit': 'dB'}},
            created_by='Test Operator'
        )
        # Fetch by UUID
        res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/products/{prod.id}')
        self.assertEqual(res.status_code, 200)
        data = res.json()['product']
        self.assertEqual(data['serial_number'], 'SN-TRACE-999')
        self.assertEqual(data['immutable_fields']['po_number'], 'PO-TEST-123')
        self.assertEqual(data['parameter_values']['insertion_loss']['value'], '0.45')

        # Fetch by Serial Number directly
        res_sn = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/products/{prod.serial_number}')
        self.assertEqual(res_sn.status_code, 200)
        self.assertEqual(res_sn.json()['product']['id'], str(prod.id))

    def test_batch_production_creates_individual_traceable_units(self):
        payload = {
            'items': [
                {
                    'product_code': 'OUT-SPLIT',
                    'product_name': 'Optical Splitter Output',
                    'quantity': 3,
                    'unit': 'pcs',
                    'immutable_fields': {'Storage Location': 'Bay 4'}
                }
            ]
        }
        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/BUILD/products', data=payload, content_type='application/json')
        self.assertEqual(res.status_code, 201)
        created = res.json()['products']
        self.assertEqual(len(created), 3)

        # Verify 3 individual units exist in DB with unique serial numbers
        units = StageFinishedProduct.objects.filter(production_unit=self.pu, stage_key='BUILD', product_code='OUT-SPLIT')
        self.assertEqual(units.count(), 3)
        serials = [u.serial_number for u in units]
        self.assertEqual(len(set(serials)), 3)
        for u in units:
            self.assertEqual(u.immutable_fields['quantity'], '1')
            self.assertTrue(u.immutable_fields['is_traceable'])

    def test_custom_roles_api(self):
        # 1. List roles (should include 4 built-in roles)
        res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/roles')
        self.assertEqual(res.status_code, 200)
        roles = res.json()['roles']
        self.assertGreaterEqual(len(roles), 4)

        # 2. Add custom role
        res = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/roles', {
            'role_key': 'FIBER_TECHNICIAN',
            'name': 'Fiber Splicing Technician',
            'description': 'Handles precision fiber cleaving and fusion splicing'
        }, content_type='application/json')
        self.assertEqual(res.status_code, 201)

        # Verify listed with custom role
        res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/roles')
        keys = [r['role_key'] for r in res.json()['roles']]
        self.assertIn('FIBER_TECHNICIAN', keys)

        # 3. Delete custom role
        res = self.client.delete(f'/api/v1/auth/production-units/{self.pu.id}/roles/FIBER_TECHNICIAN')
        self.assertEqual(res.status_code, 200)

        # Verify deleted
        res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/roles')
        keys = [r['role_key'] for r in res.json()['roles']]
        self.assertNotIn('FIBER_TECHNICIAN', keys)

    def test_production_unit_update_rename_and_change_code(self):
        # Create linked traceability & stage records to confirm they stay linked after edit
        stage = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='RECEIVE',
            name='Receive',
            sequence_num=1,
        )
        prod = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='RECEIVE',
            serial_number='SN-PU-EDIT-001',
            product_code='OPT-01',
            product_name='Laser Module',
            created_by='tester',
        )

        # GET detail
        res_get = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}')
        self.assertEqual(res_get.status_code, 200)
        self.assertEqual(res_get.json()['code'], 'PU_01')

        # PUT rename + change code + description
        res_put = self.client.put(
            f'/api/v1/auth/production-units/{self.pu.id}',
            {'code': 'PU_QKD_NEW', 'name': 'QKD Renamed', 'description': 'Updated QKD line'},
            content_type='application/json',
        )
        self.assertEqual(res_put.status_code, 200)
        data = res_put.json()
        self.assertEqual(data['id'], str(self.pu.id))
        self.assertEqual(data['code'], 'PU_QKD_NEW')
        self.assertEqual(data['name'], 'QKD Renamed')
        self.assertEqual(data['description'], 'Updated QKD line')

        # Verify persisted & linked records intact
        self.pu.refresh_from_db()
        self.assertEqual(self.pu.code, 'PU_QKD_NEW')
        self.assertEqual(self.pu.name, 'QKD Renamed')
        self.assertEqual(PipelineStage.objects.get(id=stage.id).production_unit_id, self.pu.id)
        self.assertEqual(StageFinishedProduct.objects.get(id=prod.id).production_unit_id, self.pu.id)
        self.assertTrue(UserRole.objects.filter(user=self.user, production_unit=self.pu).exists())

        # PATCH partial update (name only)
        res_patch = self.client.patch(
            f'/api/v1/auth/production-units/{self.pu.id}',
            {'name': 'QKD Patched'},
            content_type='application/json',
        )
        self.assertEqual(res_patch.status_code, 200)
        self.assertEqual(res_patch.json()['code'], 'PU_QKD_NEW')
        self.assertEqual(res_patch.json()['name'], 'QKD Patched')

    def test_production_unit_update_validation_and_conflict(self):
        other_pu = ProductionUnit.objects.create(code='PU_OTHER', name='Other Unit')

        # Empty code/name rejected (400)
        res_empty = self.client.put(
            f'/api/v1/auth/production-units/{self.pu.id}',
            {'code': '   ', 'name': 'Valid Name'},
            content_type='application/json',
        )
        self.assertEqual(res_empty.status_code, 400)

        # Duplicate code (case-insensitive) rejected (409)
        res_dup = self.client.put(
            f'/api/v1/auth/production-units/{self.pu.id}',
            {'code': 'pu_other', 'name': 'Conflict Unit'},
            content_type='application/json',
        )
        self.assertEqual(res_dup.status_code, 409)
        self.assertEqual(other_pu.code, 'PU_OTHER')

        # Unknown PU returns 404
        import uuid
        res_404 = self.client.put(
            f'/api/v1/auth/production-units/{uuid.uuid4()}',
            {'code': 'PU_X', 'name': 'Missing'},
            content_type='application/json',
        )
        self.assertEqual(res_404.status_code, 404)




