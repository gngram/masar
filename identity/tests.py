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

    def test_deleted_user_cannot_login_or_access_units_with_old_token(self):
        from identity.models import ApiToken

        # 1. Log in as existing tenant user and verify access
        login_res = self.client.post('/api/v1/identity/login', {
            'email': 'engineer@tii.ae',
            'password': 'UserPass123!'
        }, content_type='application/json')
        self.assertEqual(login_res.status_code, 200)
        token = login_res.json()['token']

        me_res = self.client.get('/api/v1/auth/me', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(me_res.status_code, 200)

        pu_res = self.client.get('/api/v1/auth/my-production-units', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(pu_res.status_code, 200)
        self.assertEqual(len(pu_res.json()['production_units']), 1)

        # 2. Delete user from PU via Admin Console endpoint
        del_res = self.client.delete(f'/api/v1/auth/production-units/{self.pu.id}/users/{self.user.id}')
        self.assertEqual(del_res.status_code, 200)

        # 3. Verify user, roles, and tokens are completely cleaned from DB
        self.assertFalse(TenantUser.objects.filter(id=self.user.id).exists())
        self.assertFalse(UserRole.objects.filter(user_id=self.user.id).exists())
        self.assertFalse(ApiToken.objects.filter(token=token).exists())

        # 4. Verify deleted user cannot log in again
        relogin_res = self.client.post('/api/v1/identity/login', {
            'email': 'engineer@tii.ae',
            'password': 'UserPass123!'
        }, content_type='application/json')
        self.assertEqual(relogin_res.status_code, 401)

        # 5. Verify old Bearer token is rejected (even if X-Bypass-Token is also sent)
        me_after = self.client.get(
            '/api/v1/auth/me',
            HTTP_AUTHORIZATION=f'Bearer {token}',
            HTTP_X_BYPASS_TOKEN='masar-dev-bypass-secret-token-2026',
        )
        self.assertEqual(me_after.status_code, 401)

        pu_after = self.client.get(
            '/api/v1/auth/my-production-units',
            HTTP_AUTHORIZATION=f'Bearer {token}',
            HTTP_X_BYPASS_TOKEN='masar-dev-bypass-secret-token-2026',
        )
        self.assertEqual(pu_after.status_code, 401)

    def test_stage_available_inputs_and_stage_to_stage_flow(self):
        from identity.models import MasterBomComponent

        # Set up sequential Incoming Inspection (01.01 -> 01.02 -> 01.03) -> Kitting (02) -> Parallel Sub-assembly (03.01, 03.02)
        PipelineStage.objects.create(production_unit=self.pu, stage_key='INCOMING', name='Incoming Inspection', sequence_num=1, unit_category='COMPOSITE_UNIT')
        PipelineStage.objects.create(production_unit=self.pu, stage_key='ITP-01.01', name='Incoming identity and condition', parent_stage_key='INCOMING', sequence_num=1, unit_category='SUBUNIT', is_subassembly=True)
        PipelineStage.objects.create(production_unit=self.pu, stage_key='ITP-01.02', name='Critical incoming inspection', parent_stage_key='INCOMING', sequence_num=2, unit_category='SUBUNIT', is_subassembly=True)
        PipelineStage.objects.create(production_unit=self.pu, stage_key='ITP-01.03', name='Inventory release', parent_stage_key='INCOMING', sequence_num=3, unit_category='SUBUNIT', is_subassembly=True)
        PipelineStage.objects.create(production_unit=self.pu, stage_key='ITP-02', name='Kitting', sequence_num=2, unit_category='STANDALONE_UNIT')
        PipelineStage.objects.create(production_unit=self.pu, stage_key='ITP-03', name='Sub-assembly', sequence_num=3, unit_category='COMPOSITE_UNIT')
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='ITP-03.01', name='Source Baseplate', parent_stage_key='ITP-03', sequence_num=1,
            unit_category='SUBUNIT', is_subassembly=True,
            output_items=[{'item_code': 'QKD-ASM-SBP', 'name': 'Source Baseplate Sub-Assembly'}],
        )
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='ITP-03.02', name='Source LHS Panel', parent_stage_key='ITP-03', sequence_num=2,
            unit_category='SUBUNIT', is_subassembly=True,
            output_items=[{'item_code': 'QKD-ASM-SLH', 'name': 'Source LHS Panel Sub-Assembly'}],
        )

        MasterBomComponent.objects.create(production_unit=self.pu, component_id='QKD-OPT-SPD', component_name='SPD Detector', category='Optics', unit='pcs')
        MasterBomComponent.objects.create(production_unit=self.pu, component_id='QKD-ELC-SBC', component_name='Single Board Computer', category='Electronics', unit='pcs')

        # 1. First stage (ITP-01.01) returns Master BoM components and supports name filter
        res_01 = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/available-inputs')
        self.assertEqual(res_01.status_code, 200)
        d01 = res_01.json()
        self.assertEqual(d01['input_source'], 'BOM')
        self.assertEqual(len(d01['items']), 2)

        res_01_q = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/available-inputs?q=detector')
        self.assertEqual(len(res_01_q.json()['items']), 1)
        self.assertEqual(res_01_q.json()['items'][0]['item_code'], 'QKD-OPT-SPD')

        # 2. Save selected BoM component as output of ITP-01.01
        create_01 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products',
            {
                'product_code': 'QKD-OPT-SPD',
                'product_name': 'SPD Detector',
                'serial_number': 'SN-SPD-001',
                'parameter_values': {'po_number': 'PO-2026-01', 'packaging_condition': 'OK'},
                'immutable_fields': {'Quantity': '1', 'po_number': 'PO-2026-01'},
                'bom_components': [{'item_code': 'QKD-OPT-SPD', 'name': 'SPD Detector', 'source_type': 'BOM'}],
            },
            content_type='application/json',
        )
        self.assertEqual(create_01.status_code, 201)
        prod_01_id = create_01.json()['id']

        # 3. Next stage (ITP-01.02) sees ITP-01.01 output as its input
        res_02 = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.02/available-inputs')
        self.assertEqual(res_02.status_code, 200)
        d02 = res_02.json()
        self.assertEqual(d02['input_source'], 'PREVIOUS_STAGE')
        self.assertEqual(len(d02['items']), 1)
        self.assertEqual(d02['items'][0]['id'], prod_01_id)

        # 4. Save in ITP-01.02 carrying forward the same serial_number -> must not crash with UNIQUE collision
        create_02 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.02/products',
            {
                'product_code': 'QKD-OPT-SPD',
                'product_name': 'SPD Detector',
                'serial_number': 'SN-SPD-001',
                'parameter_values': {'thermal_stability': 'Pass'},
                'immutable_fields': {'source_product_id': prod_01_id, 'source_stage_key': 'ITP-01.01'},
                'bom_components': [{'item_code': 'QKD-OPT-SPD', 'name': 'SPD Detector', 'source_type': 'PREVIOUS_STAGE', 'source_product_id': prod_01_id}],
            },
            content_type='application/json',
        )
        self.assertEqual(create_02.status_code, 201)
        prod_02_id = create_02.json()['id']

        # 5. Consumed prod_01 is removed from active lists, and ITP-01.03 sees prod_02 as input
        res_02_after = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.02/available-inputs')
        self.assertEqual(len(res_02_after.json()['items']), 0)

        res_03 = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.03/available-inputs')
        self.assertEqual(res_03.json()['input_source'], 'PREVIOUS_STAGE')
        self.assertEqual(res_03.json()['items'][0]['id'], prod_02_id)

        # 6. Parallel subunits ITP-03.01 and ITP-03.02 both look at ITP-02 as previous stage
        res_0302 = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-03.02/available-inputs')
        self.assertEqual(res_0302.json()['previous_stages'][0]['stage_key'], 'ITP-02')

    def test_strict_unit_permissions_reservation_consumption_and_recursive_bom(self):
        # Create stages: ITP-02 (Kitting) -> ITP-03.01 (Sub-Assembly) -> ITP-04.01 (Main Assembly)
        PipelineStage.objects.create(production_unit=self.pu, stage_key='ITP-02', name='Kitting', sequence_num=1, unit_category='STANDALONE_UNIT')
        PipelineStage.objects.create(production_unit=self.pu, stage_key='ITP-03', name='Sub-assembly', sequence_num=2, unit_category='COMPOSITE_UNIT')
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='ITP-03.01', name='Source Baseplate', parent_stage_key='ITP-03',
            sequence_num=1, unit_category='SUBUNIT', is_subassembly=True, source_stages=['ITP-02']
        )
        PipelineStage.objects.create(production_unit=self.pu, stage_key='ITP-04', name='Main Assembly', sequence_num=3, unit_category='COMPOSITE_UNIT')
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='ITP-04.01', name='Sender Main Assembly', parent_stage_key='ITP-04',
            sequence_num=1, unit_category='SUBUNIT', is_subassembly=True, source_stages=['ITP-03.01']
        )

        # Create 3 operators: userA (ITP-03.01), userC (ITP-03.01), userB (ITP-04.01)
        def _make_op(email, name, role):
            u = TenantUser.objects.create(email=email, full_name=name, is_active=True)
            u.set_password('Pass123!')
            u.save()
            UserRole.objects.create(user=u, role=role, production_unit=self.pu)
            login = self.client.post('/api/v1/identity/login', {'email': email, 'password': 'Pass123!'}, content_type='application/json')
            return u, login.json()['token']

        _, tok_a = _make_op('op.a@tii.ae', 'Op A', 'Operator:ITP-03.01')
        _, tok_c = _make_op('op.c@tii.ae', 'Op C', 'Operator:ITP-03.01')
        _, tok_b = _make_op('op.b@tii.ae', 'Op B', 'Operator:ITP-04.01')

        # Seed 2 finished components in ITP-02 (via admin/dev-bypass)
        c1 = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='ITP-02', serial_number='QKD-KIT-001',
            product_code='QKD-OPT-LSR', product_name='Laser Module', status='AVAILABLE', created_by='Admin'
        )
        c2 = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='ITP-02', serial_number='QKD-KIT-002',
            product_code='QKD-ELC-SBC', product_name='SBC Board', status='AVAILABLE', created_by='Admin'
        )

        # 1. Strict unit permission: Op A (ITP-03.01) can READ ITP-02 & ITP-04.01, but CANNOT work in them (403)
        read_02 = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-02/products', HTTP_AUTHORIZATION=f'Bearer {tok_a}')
        self.assertEqual(read_02.status_code, 200)
        self.assertFalse(read_02.json()['can_work'])
        self.assertEqual(len(read_02.json()['products']), 2)

        write_04_by_a = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-04.01/products',
            {'product_code': 'QKD-SYS-SRC', 'product_name': 'Unauthorized Main'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {tok_a}',
        )
        self.assertEqual(write_04_by_a.status_code, 403)

        edit_02_by_a = self.client.put(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-02/products/{c1.id}',
            {'properties': {'storage_location': 'Bay X'}},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {tok_a}',
        )
        self.assertEqual(edit_02_by_a.status_code, 403)

        # 2. Reservation: Op A reserves c1 & c2 for ITP-03.01
        r1 = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-03.01/reserve/{c1.id}', HTTP_AUTHORIZATION=f'Bearer {tok_a}')
        r2 = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-03.01/reserve/{c2.id}', HTTP_AUTHORIZATION=f'Bearer {tok_a}')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)

        # Op C cannot reserve or release or consume Op A's reserved component
        r1_c = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-03.01/reserve/{c1.id}', HTTP_AUTHORIZATION=f'Bearer {tok_c}')
        self.assertEqual(r1_c.status_code, 409)
        rel_c = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-03.01/release/{c1.id}', HTTP_AUTHORIZATION=f'Bearer {tok_c}')
        self.assertEqual(rel_c.status_code, 403)
        consume_c = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-03.01/products',
            {'product_code': 'QKD-ASM-SBP', 'product_name': 'Stolen Sub', 'reserved_product_ids': [str(c1.id)]},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {tok_c}',
        )
        self.assertEqual(consume_c.status_code, 409)

        # 3. Op A finishes Source Baseplate Sub-Assembly using c1 & c2 -> attached to BoM & removed from all active lists
        sub_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-03.01/products',
            {
                'product_code': 'QKD-ASM-SBP',
                'product_name': 'Source Baseplate Sub-Assembly',
                'reserved_product_ids': [str(c1.id), str(c2.id)],
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {tok_a}',
        )
        self.assertEqual(sub_res.status_code, 201)
        sub_id = sub_res.json()['id']
        self.assertEqual(sub_res.json()['consumed_count'], 2)
        self.assertEqual(sub_res.json()['bom_count'], 2)

        # c1 & c2 are now CONSUMED and gone from ITP-02 products list and ITP-03.01 available inputs
        list_02_after = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-02/products', HTTP_AUTHORIZATION=f'Bearer {tok_a}')
        self.assertEqual(len(list_02_after.json()['products']), 0)
        avail_03_after = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-03.01/available-inputs', HTTP_AUTHORIZATION=f'Bearer {tok_a}')
        self.assertEqual(len(avail_03_after.json()['items']), 0)

        # 4. Op B reserves the Sub-Assembly and finishes Sender Main Assembly -> recursive BoM shows Sub-Assembly + c1 & c2
        res_sub_b = self.client.post(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-04.01/reserve/{sub_id}', HTTP_AUTHORIZATION=f'Bearer {tok_b}')
        self.assertEqual(res_sub_b.status_code, 200)
        main_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-04.01/products',
            {
                'product_code': 'QKD-SYS-SRC',
                'product_name': 'Sender Main Assembly',
                'reserved_product_ids': [sub_id],
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {tok_b}',
        )
        self.assertEqual(main_res.status_code, 201)
        main_id = main_res.json()['id']

        # Sub-Assembly is now removed from ITP-03.01 active list
        list_03_after = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-03.01/products', HTTP_AUTHORIZATION=f'Bearer {tok_a}')
        self.assertEqual(len(list_03_after.json()['products']), 0)

        # Recursive BoM of Main Assembly is viewable by ANY user (e.g. Op A in read-only mode)
        bom_res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/products/{main_id}/bom', HTTP_AUTHORIZATION=f'Bearer {tok_a}')
        self.assertEqual(bom_res.status_code, 200)
        bom_data = bom_res.json()
        self.assertEqual(bom_data['product']['product_code'], 'QKD-SYS-SRC')
        self.assertEqual(len(bom_data['bom']), 1)
        self.assertEqual(bom_data['bom'][0]['item_code'], 'QKD-ASM-SBP')
        self.assertEqual(len(bom_data['bom'][0]['children']), 2)
        child_codes = {ch['item_code'] for ch in bom_data['bom'][0]['children']}
        self.assertEqual(child_codes, {'QKD-OPT-LSR', 'QKD-ELC-SBC'})

    def test_admin_reset_password_and_user_change_password(self):
        # 1. Log in as admin and as regular user
        admin_tok = self.client.post('/api/v1/identity/login', {
            'email': 'admin@tii.ae', 'password': 'AdminPass123!'
        }, content_type='application/json').json()['token']

        user_tok_1 = self.client.post('/api/v1/identity/login', {
            'email': 'engineer@tii.ae', 'password': 'UserPass123!'
        }, content_type='application/json').json()['token']

        # 2. Regular user CANNOT reset passwords (403)
        forbid_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/users/{self.user.id}/reset-password',
            {'new_password': 'HackedPassword1!'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {user_tok_1}',
        )
        self.assertEqual(forbid_res.status_code, 403)

        # 3. Admin resets user's password -> old token revoked, new password works
        short_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/users/{self.user.id}/reset-password',
            {'new_password': 'short'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {admin_tok}',
        )
        self.assertEqual(short_res.status_code, 400)

        reset_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/users/{self.user.id}/reset-password',
            {'new_password': 'ResetPassword99!'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {admin_tok}',
        )
        self.assertEqual(reset_res.status_code, 200)

        # Old token must be revoked (401)
        me_old = self.client.get('/api/v1/auth/me', HTTP_AUTHORIZATION=f'Bearer {user_tok_1}')
        self.assertEqual(me_old.status_code, 401)

        # User logs in with reset password (create 2 sessions to verify other-session revocation)
        user_tok_2 = self.client.post('/api/v1/identity/login', {
            'email': 'engineer@tii.ae', 'password': 'ResetPassword99!'
        }, content_type='application/json').json()['token']
        user_tok_3 = self.client.post('/api/v1/identity/login', {
            'email': 'engineer@tii.ae', 'password': 'ResetPassword99!'
        }, content_type='application/json').json()['token']

        # 4. Self-service password change: wrong current password rejected (400)
        bad_cur = self.client.post(
            '/api/v1/auth/change-password',
            {'current_password': 'WrongPassword!', 'new_password': 'NewUserPass88!', 'confirm_password': 'NewUserPass88!'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {user_tok_2}',
        )
        self.assertEqual(bad_cur.status_code, 400)

        # Valid password change succeeds, preserves current session (user_tok_2), revokes other session (user_tok_3)
        chg_ok = self.client.post(
            '/api/v1/auth/change-password',
            {'current_password': 'ResetPassword99!', 'new_password': 'NewUserPass88!', 'confirm_password': 'NewUserPass88!'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {user_tok_2}',
        )
        self.assertEqual(chg_ok.status_code, 200)

        self.assertEqual(self.client.get('/api/v1/auth/me', HTTP_AUTHORIZATION=f'Bearer {user_tok_2}').status_code, 200)
        self.assertEqual(self.client.get('/api/v1/auth/me', HTTP_AUTHORIZATION=f'Bearer {user_tok_3}').status_code, 401)

        # New password works for fresh login, old password rejected
        self.assertEqual(
            self.client.post('/api/v1/identity/login', {'email': 'engineer@tii.ae', 'password': 'ResetPassword99!'}, content_type='application/json').status_code,
            401,
        )
        self.assertEqual(
            self.client.post('/api/v1/identity/login', {'email': 'engineer@tii.ae', 'password': 'NewUserPass88!'}, content_type='application/json').status_code,
            200,
        )

    def test_non_traceable_component_only_traces_batch_po_and_quantity(self):
        """Non-traceable Master BoM items record a single batch row tracing only batch_lot, po_number, and quantity."""
        from identity.models import MasterBomComponent
        from procurement.models import PurchaseOrder

        MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='QKD-FST-M3',
            component_name='M3 Stainless Screw',
            category='Fastener',
            is_traceable=False,
        )
        MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='QKD-OPT-LSR',
            component_name='1550nm Laser',
            category='Optical',
            is_traceable=True,
        )
        PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='ITP-01.01',
            name='Incoming Receipt',
            sequence_num=1,
            unit_category='STANDALONE_UNIT',
            assigned_parameters=['po_number', 'batch_lot', 'quantity', 'serial_number', 'test_status'],
        )

        # 1. Stage available-inputs reports is_traceable accurately
        avail = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/available-inputs').json()
        by_code = {it['item_code']: it for it in avail['items']}
        self.assertFalse(by_code['QKD-FST-M3']['is_traceable'])
        self.assertEqual(by_code['QKD-FST-M3']['tracked_fields'], ['batch_lot', 'po_number', 'quantity'])
        self.assertTrue(by_code['QKD-OPT-LSR']['is_traceable'])

        # 2. Recording a non-traceable component strips all extra properties (serial, test_status, manufacturer, storage)
        res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products',
            {
                'product_code': 'QKD-FST-M3',
                'product_name': 'M3 Stainless Screw',
                'quantity': '100',
                'immutable_fields': {
                    'batch_lot': 'LOT-2026-88',
                    'po_number': 'PO-2026-09',
                    'quantity': '100',
                    'Storage Location': 'Bay Z',
                    'Manufacturer': 'FastenCorp',
                    'test_status': 'PASSED',
                },
                'parameter_values': {
                    'batch_lot': 'LOT-2026-88',
                    'po_number': 'PO-2026-09',
                    'quantity': '100',
                    'serial_number': 'SHOULD-BE-STRIPPED',
                    'test_status': 'PASSED',
                },
            },
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertFalse(body['is_traceable'])
        self.assertTrue(body['serial_number'].startswith('BATCH-QKD-FST-M3-LOT-2026-88-'))

        prod = StageFinishedProduct.objects.get(id=body['id'])
        self.assertEqual(prod.parameter_values, {
            'batch_lot': 'LOT-2026-88',
            'po_number': 'PO-2026-09',
            'quantity': '100',
        })
        self.assertFalse(prod.immutable_fields['is_traceable'])
        self.assertNotIn('Storage Location', prod.immutable_fields)
        self.assertNotIn('Manufacturer', prod.immutable_fields)
        self.assertNotIn('test_status', prod.immutable_fields)

        # 3. Updating a non-traceable product via PUT also blocks extra fields
        upd = self.client.put(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products/{prod.id}',
            {'properties': {'quantity': '120', 'test_status': 'FAILED', 'Manufacturer': 'Ignored'}},
            content_type='application/json',
        )
        self.assertEqual(upd.status_code, 200)
        prod.refresh_from_db()
        self.assertEqual(prod.parameter_values['quantity'], '120')
        self.assertNotIn('test_status', prod.parameter_values)
        self.assertNotIn('Manufacturer', prod.immutable_fields)

        # 4. Receiving quantity=50 of a non-traceable item via PO creates 1 single batch row (not 50 rows)
        po = PurchaseOrder.objects.create(
            po_number='PO-NT-001',
            supplier_name='HardwareCo',
            status='Submitted',
            items=[{'item_code': 'QKD-FST-M3', 'name': 'M3 Stainless Screw', 'quantity': 50, 'received_quantity': 0}],
        )
        rec = self.client.post(
            f'/api/v1/procurement/orders/{po.id}/receive',
            {
                'pu_id': str(self.pu.id),
                'received_items': [{
                    'item_code': 'QKD-FST-M3',
                    'name': 'M3 Stainless Screw',
                    'received_qty': 50,
                    'batch_lot': 'B-FAST-50',
                }],
            },
            content_type='application/json',
        )
        self.assertEqual(rec.status_code, 200)
        self.assertEqual(len(rec.json()['data']['receipts_created']), 1)
        po_prod = StageFinishedProduct.objects.get(serial_number=rec.json()['data']['receipts_created'][0])
        self.assertFalse(po_prod.immutable_fields['is_traceable'])
        self.assertEqual(po_prod.parameter_values, {
            'po_number': 'PO-NT-001',
            'batch_lot': 'B-FAST-50',
            'quantity': '50',
        })








