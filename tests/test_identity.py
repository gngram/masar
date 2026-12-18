from django.test import TestCase, Client
from identity.models import (
    ServerAdmin, ProductionUnit, TenantUser, UserRole,
    PipelineStage, StageFinishedProduct, WorkUnitCategory, StageRole, MasterBomComponent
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

    def test_strict_auth_enforcement_logout_expiry_and_audit_trail(self):
        from datetime import timedelta
        from django.test import override_settings
        from django.utils import timezone
        from identity.models import ApiToken, AuditEvent

        # 1. Backdoor passwords must NOT work
        self.admin.set_password('StrongTestPass!2026')
        self.admin.save()
        for bad_pw in ('admin123', 'admin', 'operator123', 'operator'):
            r = self.client.post(
                '/api/v1/identity/login',
                {'email': 'admin@tii.ae', 'password': bad_pw},
                content_type='application/json',
            )
            self.assertEqual(r.status_code, 401, f"Backdoor password '{bad_pw}' should be rejected")

        # 2. When AUTH_BYPASS_ENABLED=False, protected endpoints require Bearer token (even with X-Bypass-Token)
        with override_settings(AUTH_BYPASS_ENABLED=False):
            for path in (
                '/api/v1/parts',
                '/api/v1/stock/items',
                '/api/v1/production/units',
                '/api/v1/procurement/orders',
                '/api/v1/cards/production-status',
                '/api/v1/audit/events',
            ):
                r_unauth = self.client.get(path, HTTP_X_BYPASS_TOKEN='masar-dev-bypass-secret-token-2026')
                self.assertEqual(r_unauth.status_code, 401, f"{path} should reject unauthenticated access")

            # Login still works (AllowAny) and issues a token with expires_at
            login_res = self.client.post(
                '/api/v1/identity/login',
                {'email': 'admin@tii.ae', 'password': 'StrongTestPass!2026'},
                content_type='application/json',
            )
            self.assertEqual(login_res.status_code, 200)
            tok = login_res.json()['token']
            tok_obj = ApiToken.objects.get(token=tok)
            self.assertIsNotNone(tok_obj.expires_at)

            # Authenticated request succeeds
            r_ok = self.client.get('/api/v1/cards/production-status', HTTP_AUTHORIZATION=f'Bearer {tok}')
            self.assertEqual(r_ok.status_code, 200)

            # Expired token is rejected with 401
            tok_obj.expires_at = timezone.now() - timedelta(minutes=1)
            tok_obj.save(update_fields=['expires_at'])
            r_exp = self.client.get('/api/v1/cards/production-status', HTTP_AUTHORIZATION=f'Bearer {tok}')
            self.assertEqual(r_exp.status_code, 401)

            # Restore expiry, then logout revokes token immediately
            tok_obj.expires_at = timezone.now() + timedelta(hours=1)
            tok_obj.save(update_fields=['expires_at'])
            r_logout = self.client.post('/api/v1/auth/logout', HTTP_AUTHORIZATION=f'Bearer {tok}')
            self.assertEqual(r_logout.status_code, 200)
            self.assertEqual(r_logout.json()['revoked'], 1)
            r_after = self.client.get('/api/v1/auth/me', HTTP_AUTHORIZATION=f'Bearer {tok}')
            self.assertEqual(r_after.status_code, 401)

        # 3. Audit events recorded for LOGIN and LOGOUT
        actions = list(AuditEvent.objects.values_list('action', flat=True))
        self.assertIn('LOGIN', actions)
        self.assertIn('LOGOUT', actions)

    def test_admin_can_configure_pu_but_cannot_work_on_workstations_and_widgets_are_workstation_user_only(self):
        """Task 1: Admin (Server Admin & PU Admin) can configure the PU and view status,
        cannot perform workstation operations, and widgets are loaded for assigned workstation users only.
        """
        from procurement.models import PurchaseOrder

        widgets_cfg = {
            'auto_tag_generator': {'enabled': True, 'prefix': 'QKD-INC-', 'digits': 5, 'include_date': True},
            'tag_scanner': {'enabled': True, 'verify_against_bom': True},
            'tag_printer': {'enabled': True, 'label_size': 'standard_sticker'},
        }
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='INCOMING_INSPECTION',
            name='Incoming Inspection', sequence_num=1, unit_category='COMPOSITE_UNIT',
        )
        st1 = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='ITP-01.01',
            name='Incoming identity and condition', parent_stage_key='INCOMING_INSPECTION',
            sequence_num=1, unit_category='SUBUNIT', is_subassembly=True,
            enabled_widgets=widgets_cfg,
        )
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='ITP-01.02',
            name='Critical incoming inspection', parent_stage_key='INCOMING_INSPECTION',
            sequence_num=2, unit_category='SUBUNIT', is_subassembly=True,
            source_stages=['ITP-01.01'], enabled_widgets=widgets_cfg,
        )

        # Log in as Server Admin
        admin_tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'admin@tii.ae', 'password': 'AdminPass123!'},
            content_type='application/json',
        ).json()['token']

        # Create a PU Admin and log in
        pu_admin = TenantUser.objects.create(email='puadmin@tii.ae', full_name='PU Admin', is_active=True)
        pu_admin.set_password('PuAdminPass123!')
        pu_admin.save()
        UserRole.objects.create(user=pu_admin, role='PU_ADMIN', production_unit=self.pu)
        pu_admin_tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'puadmin@tii.ae', 'password': 'PuAdminPass123!'},
            content_type='application/json',
        ).json()['token']

        # Create workstation operator assigned strictly to ITP-01.01
        op = TenantUser.objects.create(email='ws.op@tii.ae', full_name='WS Op', is_active=True)
        op.set_password('OpPass123!')
        op.save()
        UserRole.objects.create(user=op, role='Operator:ITP-01.01', production_unit=self.pu)
        op_tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'ws.op@tii.ae', 'password': 'OpPass123!'},
            content_type='application/json',
        ).json()['token']

        # 1. Server Admin CAN configure the production unit (update PU, update stage config, view settings stages with widgets)
        cfg_pu = self.client.patch(
            f'/api/v1/auth/production-units/{self.pu.id}',
            {'description': 'Admin configured line'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {admin_tok}',
        )
        self.assertEqual(cfg_pu.status_code, 200)

        cfg_stage = self.client.put(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/{st1.id}',
            {'name': 'Incoming identity and condition', 'sequence_num': 1, 'description': 'Updated by admin'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {admin_tok}',
        )
        self.assertEqual(cfg_stage.status_code, 200)

        settings_stages = self.client.get(
            f'/api/v1/settings/stages?pu_id={self.pu.id}',
            HTTP_AUTHORIZATION=f'Bearer {admin_tok}',
        )
        self.assertEqual(settings_stages.status_code, 200)
        st1_settings = next(s for s in settings_stages.json()['data'] if s['stage_key'] == 'ITP-01.01')
        self.assertIn('auto_tag_generator', st1_settings['enabled_widgets'])

        # 2. Workstation user creates a product in ITP-01.01 (allowed)
        op_create = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products',
            {'product_code': 'QKD-OPT-01', 'product_name': 'Laser Module', 'serial_number': 'SN-WS-001'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {op_tok}',
        )
        self.assertEqual(op_create.status_code, 201)
        prod_id = op_create.json()['id']

        # 3. Widgets in /stages endpoint are loaded ONLY for assigned workstation users
        op_stages = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages',
            HTTP_AUTHORIZATION=f'Bearer {op_tok}',
        ).json()['stages']
        op_st1 = next(s for s in op_stages if s['stage_key'] == 'ITP-01.01')
        op_st2 = next(s for s in op_stages if s['stage_key'] == 'ITP-01.02')
        self.assertTrue(op_st1['can_work'])
        self.assertIn('auto_tag_generator', op_st1['enabled_widgets'])
        self.assertFalse(op_st2['can_work'])
        self.assertEqual(op_st2['enabled_widgets'], {})

        # Workstation user can preview auto-tag next-id for their assigned stage, but not unassigned stage
        self.assertEqual(
            self.client.get(
                f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/next-id',
                HTTP_AUTHORIZATION=f'Bearer {op_tok}',
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.02/next-id',
                HTTP_AUTHORIZATION=f'Bearer {op_tok}',
            ).status_code,
            403,
        )

        # 4. Both Server Admin and PU Admin can ONLY see status (can_work=False, enabled_widgets={}) and CANNOT perform workstation actions
        po = PurchaseOrder.objects.create(
            po_number='PO-ADM-BLOCK-1',
            supplier_name='Thorlabs',
            status='Submitted',
            items=[{'item_code': 'QKD-OPT-01', 'name': 'Laser Module', 'quantity': 2, 'received_quantity': 0}],
        )
        for tok in (admin_tok, pu_admin_tok):
            # Can read status & products list
            st_list = self.client.get(
                f'/api/v1/auth/production-units/{self.pu.id}/stages',
                HTTP_AUTHORIZATION=f'Bearer {tok}',
            )
            self.assertEqual(st_list.status_code, 200)
            for s in st_list.json()['stages']:
                self.assertFalse(s['can_work'])
                self.assertEqual(s['enabled_widgets'], {})

            prod_list = self.client.get(
                f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products',
                HTTP_AUTHORIZATION=f'Bearer {tok}',
            )
            self.assertEqual(prod_list.status_code, 200)
            self.assertFalse(prod_list.json()['can_work'])
            self.assertEqual(len(prod_list.json()['products']), 1)

            avail = self.client.get(
                f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.02/available-inputs',
                HTTP_AUTHORIZATION=f'Bearer {tok}',
            )
            self.assertEqual(avail.status_code, 200)
            self.assertFalse(avail.json()['can_work'])

            # Cannot use widgets next-id or perform ANY workstation write operation (all 403)
            self.assertEqual(
                self.client.get(
                    f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/next-id',
                    HTTP_AUTHORIZATION=f'Bearer {tok}',
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products',
                    {'product_code': 'QKD-OPT-01', 'product_name': 'Blocked'},
                    content_type='application/json',
                    HTTP_AUTHORIZATION=f'Bearer {tok}',
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.put(
                    f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products/{prod_id}',
                    {'properties': {'Quantity': '2'}},
                    content_type='application/json',
                    HTTP_AUTHORIZATION=f'Bearer {tok}',
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.02/reserve/{prod_id}',
                    HTTP_AUTHORIZATION=f'Bearer {tok}',
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.02/release/{prod_id}',
                    HTTP_AUTHORIZATION=f'Bearer {tok}',
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    f'/api/v1/auth/production-units/{self.pu.id}/inspect/{prod_id}',
                    {'inspection_status': 'FAULTY', 'defect_reason': 'Blocked'},
                    content_type='application/json',
                    HTTP_AUTHORIZATION=f'Bearer {tok}',
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/record-parameters',
                    {'product_id': prod_id, 'parameters': {'temp': '22'}},
                    content_type='application/json',
                    HTTP_AUTHORIZATION=f'Bearer {tok}',
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    f'/api/v1/procurement/orders/{po.id}/receive',
                    {
                        'pu_id': str(self.pu.id),
                        'received_items': [{'item_code': 'QKD-OPT-01', 'name': 'Laser Module', 'received_qty': 1}],
                    },
                    content_type='application/json',
                    HTTP_AUTHORIZATION=f'Bearer {tok}',
                ).status_code,
                403,
            )

    def test_drop_faulty_component_in_incoming_inspection(self):
        """Task 2: Workstation users in Incoming Inspection can drop faulty components,
        removing them from active lists and downstream inputs while recording an audit event.
        """
        from identity.models import AuditEvent

        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='INCOMING_INSPECTION',
            name='Incoming Inspection', sequence_num=1, unit_category='COMPOSITE_UNIT',
        )
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='ITP-01.01',
            name='Incoming identity and condition', parent_stage_key='INCOMING_INSPECTION',
            sequence_num=1, unit_category='SUBUNIT', is_subassembly=True,
        )
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='ITP-01.02',
            name='Critical incoming inspection', parent_stage_key='INCOMING_INSPECTION',
            sequence_num=2, unit_category='SUBUNIT', is_subassembly=True,
            source_stages=['ITP-01.01'],
        )
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='ITP-02',
            name='Kitting verification', sequence_num=2, unit_category='STANDALONE_UNIT',
            source_stages=['ITP-01.02'],
        )

        # Operator assigned to Incoming Inspection subunits + another operator on ITP-02 + Server Admin
        inc_op = TenantUser.objects.create(email='inc.op@tii.ae', full_name='Incoming Inspector', is_active=True)
        inc_op.set_password('IncPass123!')
        inc_op.save()
        UserRole.objects.create(user=inc_op, role='Operator:ITP-01.01', production_unit=self.pu)
        UserRole.objects.create(user=inc_op, role='Operator:ITP-01.02', production_unit=self.pu)
        inc_tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'inc.op@tii.ae', 'password': 'IncPass123!'},
            content_type='application/json',
        ).json()['token']

        kit_op = TenantUser.objects.create(email='kit.op@tii.ae', full_name='Kitting Op', is_active=True)
        kit_op.set_password('KitPass123!')
        kit_op.save()
        UserRole.objects.create(user=kit_op, role='Operator:ITP-02', production_unit=self.pu)
        kit_tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'kit.op@tii.ae', 'password': 'KitPass123!'},
            content_type='application/json',
        ).json()['token']

        admin_tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'admin@tii.ae', 'password': 'AdminPass123!'},
            content_type='application/json',
        ).json()['token']

        # 1. Record a conforming component and a damaged (faulty) component in ITP-01.01
        ok_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products',
            {
                'product_code': 'QKD-OPT-SPD',
                'product_name': 'SPD Detector',
                'serial_number': 'SN-OK-100',
                'parameter_values': {'physical_condition': 'OK'},
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {inc_tok}',
        )
        self.assertEqual(ok_res.status_code, 201)
        ok_id = ok_res.json()['id']

        damaged_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products',
            {
                'product_code': 'QKD-OPT-SPD',
                'product_name': 'SPD Detector',
                'serial_number': 'SN-DMG-200',
                'parameter_values': {'physical_condition': 'Damaged'},
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {inc_tok}',
        )
        self.assertEqual(damaged_res.status_code, 201)
        damaged_id = damaged_res.json()['id']

        damaged_obj = StageFinishedProduct.objects.get(id=damaged_id)
        self.assertEqual(damaged_obj.inspection_status, 'FAULTY')
        self.assertEqual(damaged_obj.status, 'REJECTED')

        # 2. Cannot drop a non-faulty (OK) component (400)
        drop_ok = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products/{ok_id}/drop',
            {'drop_reason': 'Should fail'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {inc_tok}',
        )
        self.assertEqual(drop_ok.status_code, 400)

        # 3. Admin and unassigned operator CANNOT drop the faulty component (403)
        for bad_tok in (admin_tok, kit_tok):
            forbid = self.client.post(
                f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products/{damaged_id}/drop',
                {'drop_reason': 'Unauthorized'},
                content_type='application/json',
                HTTP_AUTHORIZATION=f'Bearer {bad_tok}',
            )
            self.assertEqual(forbid.status_code, 403)

        # 4. Cannot drop a faulty component in a non-incoming-inspection stage (400)
        non_inc_faulty = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='ITP-02',
            serial_number='SN-KIT-FAULTY-1',
            product_code='QKD-KIT-01',
            product_name='Kit Box',
            status='REJECTED',
            inspection_status='FAULTY',
            defect_reason='Missing cable',
            created_by='Kitting Op',
        )
        drop_non_inc = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-02/products/{non_inc_faulty.id}/drop',
            {'drop_reason': 'Not incoming'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {kit_tok}',
        )
        self.assertEqual(drop_non_inc.status_code, 400)

        # 5. Incoming inspection operator drops the faulty component -> 200 OK
        drop_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products/{damaged_id}/drop',
            {'drop_reason': 'Returned to supplier under RMA-44'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {inc_tok}',
        )
        self.assertEqual(drop_res.status_code, 200)
        drop_data = drop_res.json()
        self.assertEqual(drop_data['status'], 'DROPPED')
        self.assertEqual(drop_data['drop_reason'], 'Returned to supplier under RMA-44')

        # 6. Verify DB state, audit event, removal from active stage list & downstream inputs & production status faulty count
        damaged_obj.refresh_from_db()
        self.assertEqual(damaged_obj.status, 'DROPPED')
        self.assertEqual(damaged_obj.immutable_fields['drop_reason'], 'Returned to supplier under RMA-44')
        self.assertTrue(
            AuditEvent.objects.filter(action='PRODUCT_DROPPED', entity_id=str(damaged_obj.id)).exists()
        )

        # Active list in ITP-01.01 no longer contains the dropped faulty component
        active_list = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products',
            HTTP_AUTHORIZATION=f'Bearer {inc_tok}',
        ).json()
        self.assertTrue(active_list['is_incoming_inspection'])
        active_sns = [p['serial_number'] for p in active_list['products']]
        self.assertIn('SN-OK-100', active_sns)
        self.assertNotIn('SN-DMG-200', active_sns)

        # Downstream ITP-01.02 available-inputs excludes the dropped component
        avail_02 = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.02/available-inputs',
            HTTP_AUTHORIZATION=f'Bearer {inc_tok}',
        ).json()['items']
        self.assertEqual([it['serial_number'] for it in avail_02], ['SN-OK-100'])

        # Production Status active faulty counts exclude the dropped ITP-01.01 component while retaining ITP-02's active defect
        ps_data = self.client.get(
            f'/api/v1/cards/production-status?pu_id={self.pu.id}',
            HTTP_AUTHORIZATION=f'Bearer {admin_tok}',
        ).json()['data']
        ps_by_stage = {row['stage_key']: row for row in ps_data['unit_availability']}
        self.assertEqual(ps_by_stage['ITP-01.01']['faulty_count'], 0)
        self.assertEqual(ps_by_stage['ITP-02']['faulty_count'], 1)

        # 7. Dropping again, editing, inspecting, or reserving a dropped component returns 409 Conflict
        self.assertEqual(
            self.client.post(
                f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products/{damaged_id}/drop',
                content_type='application/json',
                HTTP_AUTHORIZATION=f'Bearer {inc_tok}',
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.put(
                f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.01/products/{damaged_id}',
                {'properties': {'Quantity': '5'}},
                content_type='application/json',
                HTTP_AUTHORIZATION=f'Bearer {inc_tok}',
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                f'/api/v1/auth/production-units/{self.pu.id}/stages/ITP-01.02/reserve/{damaged_id}',
                HTTP_AUTHORIZATION=f'Bearer {inc_tok}',
            ).status_code,
            409,
        )

    def test_no_hardcoded_admin_and_terminal_admin_bootstrap(self):
        """Tasks 1-3: No hardcoded admin credentials in code or default DB;
        use existing DB admin when present, otherwise prompt on terminal to create one.
        """
        import os
        import sqlite3
        from django.conf import settings
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from identity import seed

        # 1. No hardcoded DEFAULT_ADMIN_* constants exist in identity.seed
        for attr in ('DEFAULT_ADMIN_EMAIL', 'DEFAULT_ADMIN_PASSWORD', 'DEFAULT_ADMIN_NAME'):
            self.assertFalse(hasattr(seed, attr), f"Hardcoded constant {attr} must be removed from identity.seed")

        # 2. Hardcoded aliases cannot authenticate against another admin account
        for alias in ('admin', 'administrator', 'gangaram', 'ganga.ram@tii.ae'):
            res_alias = self.client.post(
                '/api/v1/identity/login',
                {'email': alias, 'password': 'AdminPass123!'},
                content_type='application/json',
            )
            self.assertEqual(res_alias.status_code, 401, f"Hardcoded alias '{alias}' must not bypass email matching")

        # 3. When an active admin already exists in DB, ensure_admin_account_interactive uses it without prompting
        prompt_called = {'count': 0}

        def _unexpected_prompt(_msg):
            prompt_called['count'] += 1
            return 'should-not-be-called'

        self.assertTrue(seed.ensure_admin_account_interactive(input_fn=_unexpected_prompt, password_fn=_unexpected_prompt))
        self.assertEqual(prompt_called['count'], 0)

        # 4. When NO admin exists in DB:
        #    - seed_initial_data() with no args does NOT create any hardcoded admin
        #    - login does NOT auto-seed a hardcoded admin
        #    - ensure_admin_account_interactive() prompts on terminal and creates the admin
        TenantUser.objects.all().delete()
        self.assertIsNone(seed.seed_initial_data())
        self.assertEqual(TenantUser.objects.count(), 0)

        res_no_admin = self.client.post(
            '/api/v1/identity/login',
            {'email': 'anyone@example.com', 'password': 'SomePassword123!'},
            content_type='application/json',
        )
        self.assertEqual(res_no_admin.status_code, 401)
        self.assertEqual(TenantUser.objects.count(), 0)

        inputs = iter(['custom.admin@factory.io', 'Factory Super Admin'])
        passwords = iter(['SecureFactory#2026', 'SecureFactory#2026'])
        created = seed.ensure_admin_account_interactive(
            input_fn=lambda _p: next(inputs),
            password_fn=lambda _p: next(passwords),
        )
        self.assertTrue(created)
        db_admin = TenantUser.objects.get(email='custom.admin@factory.io')
        self.assertTrue(db_admin.is_server_admin)
        self.assertTrue(db_admin.is_active)
        self.assertEqual(db_admin.full_name, 'Factory Super Admin')

        # Newly created terminal admin can log in immediately
        login_res = self.client.post(
            '/api/v1/identity/login',
            {'email': 'custom.admin@factory.io', 'password': 'SecureFactory#2026'},
            content_type='application/json',
        )
        self.assertEqual(login_res.status_code, 200)
        self.assertTrue(login_res.json()['is_server_admin'])

        # 5. initadmin --non-interactive rejects missing explicit credentials and works when explicit flags are given
        with self.assertRaises(CommandError):
            call_command('initadmin', non_interactive=True)

        call_command(
            'initadmin',
            non_interactive=True,
            email='cli.admin@factory.io',
            name='CLI Admin',
            password='CliPassword!2026',
        )
        self.assertTrue(TenantUser.objects.filter(email='cli.admin@factory.io', is_server_admin=True).exists())

        # 6. Default template database has zero user accounts and zero finished products
        default_db = os.path.join(settings.BASE_DIR, 'customization', 'defaults', 'masar_default.db')
        if os.path.exists(default_db):
            conn = sqlite3.connect(default_db)
            try:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM users').fetchone()[0], 0)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM user_roles').fetchone()[0], 0)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM api_tokens').fetchone()[0], 0)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM pu_stage_finished_products').fetchone()[0], 0)
            finally:
                conn.close()

    def test_production_unit_user_count_accurate_for_distinct_users(self):
        """Production Unit endpoints accurately count distinct assigned users (not role rows)."""
        admin_tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'admin@tii.ae', 'password': 'AdminPass123!'},
            content_type='application/json',
        ).json()['token']
        auth = {'HTTP_AUTHORIZATION': f'Bearer {admin_tok}'}

        pu2 = ProductionUnit.objects.create(code='PU-COUNT-2', name='Count Line 2')
        baseline_pu1 = UserRole.objects.filter(production_unit=self.pu).values('user_id').distinct().count()

        # Initially matches baseline users on self.pu and 0 on brand-new pu2
        list_res = self.client.get('/api/v1/auth/production-units', **auth)
        self.assertEqual(list_res.status_code, 200)
        counts = {p['id']: p['user_count'] for p in list_res.json()['production_units']}
        self.assertEqual(counts[str(self.pu.id)], baseline_pu1)
        self.assertEqual(counts[str(pu2.id)], 0)

        # Assign 1 user with 2 distinct roles in self.pu -> must still add only 1 user
        u1 = TenantUser.objects.create(email='op1@tii.ae', full_name='Op One', is_active=True)
        u1.set_password('OpPass123!')
        u1.save()
        UserRole.objects.create(user=u1, role='STAGE_OPERATOR:RECEIVE', production_unit=self.pu)
        UserRole.objects.create(user=u1, role='STAGE_OPERATOR:VERIFY', production_unit=self.pu)

        # Assign a 2nd user to self.pu and also to pu2
        u2 = TenantUser.objects.create(email='op2@tii.ae', full_name='Op Two', is_active=True)
        u2.set_password('OpPass123!')
        u2.save()
        UserRole.objects.create(user=u2, role='STAGE_OPERATOR:BUILD', production_unit=self.pu)
        UserRole.objects.create(user=u2, role='PU_ADMIN', production_unit=pu2)

        # Verify list endpoint
        list_res2 = self.client.get('/api/v1/auth/production-units', **auth)
        counts2 = {p['id']: p['user_count'] for p in list_res2.json()['production_units']}
        self.assertEqual(counts2[str(self.pu.id)], baseline_pu1 + 2)
        self.assertEqual(counts2[str(pu2.id)], 1)

        # Verify detail endpoint
        det_res = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}', **auth)
        self.assertEqual(det_res.status_code, 200)
        self.assertEqual(det_res.json()['user_count'], baseline_pu1 + 2)

        # Verify my-production-units endpoint
        my_res = self.client.get('/api/v1/auth/my-production-units', **auth)
        my_counts = {p['id']: p['user_count'] for p in my_res.json()['production_units']}
        self.assertEqual(my_counts[str(self.pu.id)], baseline_pu1 + 2)
        self.assertEqual(my_counts[str(pu2.id)], 1)

    def test_landing_about_page_and_public_contact_inquiry(self):
        """Landing page exposes animated background + About/Trace cards; About page & public contact API work for guests."""
        from django.test import override_settings
        from identity.models import ContactInquiry, AuditEvent

        # 1. Landing page includes animated canvas, About & Trace cards, and login dialog
        landing_res = self.client.get('/')
        self.assertEqual(landing_res.status_code, 200)
        landing_html = landing_res.content.decode('utf-8')
        self.assertIn('masar-traceability-canvas', landing_html)
        self.assertIn('landing-btn-about', landing_html)
        self.assertIn('landing-btn-trace', landing_html)
        self.assertIn('section-login', landing_html)

        # 2. About page serves cleanly on both /about and /about.html
        for url in ('/about', '/about.html'):
            res = self.client.get(url)
            self.assertEqual(res.status_code, 200)
            html = res.content.decode('utf-8')
            self.assertIn('about-hero-canvas', html)
            self.assertIn('about-contact-form', html)

        # 3. Public contact inquiry works unauthenticated even when AUTH_BYPASS_ENABLED=False
        with override_settings(AUTH_BYPASS_ENABLED=False):
            # Validation rejects missing/invalid fields
            bad_res = self.client.post(
                '/api/v1/public/contact',
                {'full_name': 'Alex', 'email': 'not-an-email', 'organization': '', 'message': 'Hi'},
                content_type='application/json',
            )
            self.assertEqual(bad_res.status_code, 400)

            # Valid inquiry persists to ContactInquiry & audit log
            ok_res = self.client.post(
                '/api/v1/public/contact',
                {
                    'full_name': 'Alex Morgan',
                    'email': 'alex.morgan@optics.example',
                    'organization': 'Precision Optics Corp',
                    'phone': '+971 50 123 4567',
                    'interest': 'Custom Production Line Configuration',
                    'message': 'We would like a walkthrough for our 3 assembly lines.',
                },
                content_type='application/json',
            )
            self.assertEqual(ok_res.status_code, 201)
            body = ok_res.json()
            self.assertTrue(body['success'])
            self.assertTrue(ContactInquiry.objects.filter(id=body['id'], email='alex.morgan@optics.example').exists())
            self.assertTrue(AuditEvent.objects.filter(action='CONTACT_INQUIRY_SUBMITTED', entity_id=body['id']).exists())

    def test_bulk_lot_partial_consumption_serial_preservation_and_qa_drop(self):
        """Regression tests for Pen PU E2E fixes:
        - Master BoM intake excludes downstream manufactured output codes
        - Pass-through serial numbers stay unchanged across sequential Work Centers
        - Downstream non-traceable stages preserve assigned parameters & fault checks
        - Untraced bulk consumables deduct partial quantity and remain AVAILABLE for multiple builds
        - Upstream stage parameters carry forward onto downstream/final products
        - QA Testing stages (stage_role=TEST) permit dropping/scrapping failed units
        """
        from identity.models import MasterBomComponent
        MasterBomComponent.objects.create(
            production_unit=self.pu, component_id='RAW-NIB', component_name='Nib', is_traceable=True,
        )
        MasterBomComponent.objects.create(
            production_unit=self.pu, component_id='CON-INK', component_name='Ink Bulk', is_traceable=False, unit='ML',
        )
        MasterBomComponent.objects.create(
            production_unit=self.pu, component_id='OUT-PEN', component_name='Finished Pen', is_traceable=True,
        )
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-01', name='Receiving', sequence_num=1,
            unit_category='WORK_CENTER', stage_role='INTAKE',
            assigned_parameters=['po_number', 'batch_lot', 'physical_condition'],
        )
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-02', name='IQC', sequence_num=2,
            unit_category='WORK_CENTER', stage_role='INCOMING_INSPECTION', source_stages=['WC-01'],
            assigned_parameters=['iqc_inspector', 'test_status'],
        )
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-03', name='Assembly', sequence_num=3,
            unit_category='WORK_CENTER', stage_role='BUILD', source_stages=['WC-02'],
            output_items=[{'item_code': 'OUT-PEN', 'name': 'Finished Pen'}],
            output_product_code='OUT-PEN', output_product_name='Finished Pen',
            assigned_parameters=['assembly_tech'],
        )
        PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-04', name='QA Test', sequence_num=4,
            unit_category='WORK_CENTER', stage_role='TEST', source_stages=['WC-03'],
            assigned_parameters=['actuation_force_n', 'test_status'],
        )

        # 1. Master BoM intake at first Work Center excludes downstream output code OUT-PEN
        avail_01 = self.client.get(f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-01/available-inputs').json()
        codes_01 = {it['item_code'] for it in avail_01['items']}
        self.assertIn('RAW-NIB', codes_01)
        self.assertIn('CON-INK', codes_01)
        self.assertNotIn('OUT-PEN', codes_01)

        # 2. Receive 2 traceable nibs and 1 bulk ink lot (500 ML) at WC-01
        r_nib1 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-01/products',
            {'product_code': 'RAW-NIB', 'product_name': 'Nib', 'serial_number': 'SN-NIB-01', 'parameter_values': {'po_number': 'PO-1'}},
            content_type='application/json',
        ).json()
        r_nib2 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-01/products',
            {'product_code': 'RAW-NIB', 'product_name': 'Nib', 'serial_number': 'SN-NIB-02', 'parameter_values': {'po_number': 'PO-1'}},
            content_type='application/json',
        ).json()
        r_ink = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-01/products',
            {'product_code': 'CON-INK', 'product_name': 'Ink Bulk', 'is_traceable': False, 'quantity': '500', 'parameter_values': {'batch_lot': 'INK-L1', 'po_number': 'PO-1', 'quantity': '500'}},
            content_type='application/json',
        ).json()

        # 3. Advance nib1, nib2, and ink lot through WC-02 (IQC)
        #    - Pass-through serial number SN-NIB-01 stays exact (no -WC-02 mutation)
        #    - Downstream non-traceable ink lot retains IQC stage parameters (iqc_inspector, test_status)
        r_iqc_nib1 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-02/products',
            {'product_code': 'RAW-NIB', 'product_name': 'Nib', 'reserved_product_ids': [r_nib1['id']], 'parameter_values': {'iqc_inspector': 'Aisha', 'test_status': 'PASS'}},
            content_type='application/json',
        ).json()
        self.assertEqual(r_iqc_nib1['serial_number'], 'SN-NIB-01')

        r_iqc_nib2 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-02/products',
            {'product_code': 'RAW-NIB', 'product_name': 'Nib', 'serial_number': 'SN-NIB-02', 'reserved_product_ids': [r_nib2['id']], 'parameter_values': {'iqc_inspector': 'Aisha', 'test_status': 'PASS'}},
            content_type='application/json',
        ).json()
        self.assertEqual(r_iqc_nib2['serial_number'], 'SN-NIB-02')

        r_iqc_ink = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-02/products',
            {
                'product_code': 'CON-INK', 'product_name': 'Ink Bulk', 'is_traceable': False, 'quantity': '500',
                'reserved_product_ids': [r_ink['id']],
                'parameter_values': {'batch_lot': 'INK-L1', 'po_number': 'PO-1', 'quantity': '500', 'iqc_inspector': 'Aisha', 'test_status': 'PASS'},
            },
            content_type='application/json',
        ).json()
        iqc_ink_obj = StageFinishedProduct.objects.get(id=r_iqc_ink['id'])
        self.assertEqual(iqc_ink_obj.parameter_values.get('iqc_inspector'), 'Aisha')
        self.assertEqual(iqc_ink_obj.parameter_values.get('test_status'), 'PASS')

        # 4. Build 2 separate pens at WC-03 drawing 2 ML each from the SAME 500 ML ink bulk lot
        r_pen1 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-03/products',
            {
                'product_code': 'OUT-PEN', 'product_name': 'Finished Pen', 'serial_number': 'PEN-0001',
                'reserved_product_ids': [r_iqc_nib1['id'], r_iqc_ink['id']],
                'bom_components': [
                    {'source_product_id': r_iqc_nib1['id'], 'item_code': 'RAW-NIB', 'source_type': 'PREVIOUS_STAGE'},
                    {'source_product_id': r_iqc_ink['id'], 'item_code': 'CON-INK', 'source_type': 'PREVIOUS_STAGE', 'consume_quantity': '2'},
                ],
                'parameter_values': {'assembly_tech': 'Omar'},
            },
            content_type='application/json',
        )
        self.assertEqual(r_pen1.status_code, 201)
        iqc_ink_obj.refresh_from_db()
        self.assertEqual(iqc_ink_obj.status, 'AVAILABLE')
        self.assertEqual(iqc_ink_obj.immutable_fields['quantity'], '498')

        r_pen2 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-03/products',
            {
                'product_code': 'OUT-PEN', 'product_name': 'Finished Pen', 'serial_number': 'PEN-0002',
                'reserved_product_ids': [r_iqc_nib2['id'], r_iqc_ink['id']],
                'bom_components': [
                    {'source_product_id': r_iqc_nib2['id'], 'item_code': 'RAW-NIB', 'source_type': 'PREVIOUS_STAGE'},
                    {'source_product_id': r_iqc_ink['id'], 'item_code': 'CON-INK', 'source_type': 'PREVIOUS_STAGE', 'consume_quantity': '2'},
                ],
                'parameter_values': {'assembly_tech': 'Omar'},
            },
            content_type='application/json',
        )
        self.assertEqual(r_pen2.status_code, 201)
        iqc_ink_obj.refresh_from_db()
        self.assertEqual(iqc_ink_obj.status, 'AVAILABLE')
        self.assertEqual(iqc_ink_obj.immutable_fields['quantity'], '496')

        # Upstream parameters carried forward onto PEN-0001
        pen1_obj = StageFinishedProduct.objects.get(id=r_pen1.json()['id'])
        self.assertIn('iqc_inspector', pen1_obj.parameter_values)
        self.assertEqual(pen1_obj.parameter_values['assembly_tech'], 'Omar')

        # 5. QA Test stage (WC-04) fails PEN-0002 -> rejected and can be dropped/scrapped (200 OK)
        r_qa_fail = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-04/products',
            {
                'product_code': 'OUT-PEN', 'product_name': 'Finished Pen',
                'reserved_product_ids': [r_pen2.json()['id']],
                'parameter_values': {'actuation_force_n': '14.2', 'test_status': 'FAIL'},
            },
            content_type='application/json',
        )
        self.assertEqual(r_qa_fail.status_code, 201)
        qa_fail_id = r_qa_fail.json()['id']
        qa_fail_obj = StageFinishedProduct.objects.get(id=qa_fail_id)
        self.assertEqual(qa_fail_obj.status, 'REJECTED')
        self.assertEqual(qa_fail_obj.inspection_status, 'FAULTY')
        self.assertIn('assembly_tech', qa_fail_obj.parameter_values)

        r_drop_qa = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-04/products/{qa_fail_id}/drop',
            {'drop_reason': 'Click mechanism jammed'},
            content_type='application/json',
        )
        self.assertEqual(r_drop_qa.status_code, 200)
        self.assertEqual(r_drop_qa.json()['status'], 'DROPPED')


class StageProcessingAndFinishedTabsTest(TestCase):
    """Tests for:
    - Cumulative Finished Components list hiding items once reserved by next stage
    - User-specific Processing (reserved) queue scoped to user & stage
    - Discarding a reserved input as faulty returning it to the originating stage's Finished list
    """

    def setUp(self):
        self.pu = ProductionUnit.objects.create(code='PU_PROC_TAB', name='Processing Tab Test PU')
        self.stg1 = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='STG-1',
            name='Receiving',
            sequence_num=1,
            unit_category=WorkUnitCategory.WORK_CENTER,
            stage_role=StageRole.INTAKE,
            assigned_parameters=['heat_no'],
        )
        self.stg2 = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='STG-2',
            name='Inspection',
            sequence_num=2,
            unit_category=WorkUnitCategory.WORK_CENTER,
            stage_role=StageRole.INCOMING_INSPECTION,
            source_stages=['STG-1'],
            assigned_parameters=['insp_verdict'],
        )
        self.stg3 = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='STG-3',
            name='Parallel Bench',
            sequence_num=3,
            unit_category=WorkUnitCategory.WORK_CENTER,
            stage_role=StageRole.BUILD,
            source_stages=['STG-1'],
            assigned_parameters=['bench_note'],
        )
        MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='CMP-A',
            component_name='Plate A',
            category='RAW',
            is_traceable=True,
        )

        self.u_s1_a, self.tok_s1_a = self._make_user('s1a@test.local', 'S1 Op A', ['Operator:STG-1'])
        self.u_s1_b, self.tok_s1_b = self._make_user('s1b@test.local', 'S1 Op B', ['Operator:STG-1'])
        self.u_s2_a, self.tok_s2_a = self._make_user('s2a@test.local', 'S2 Op A', ['Operator:STG-2', 'Operator:STG-3'])
        self.u_s2_b, self.tok_s2_b = self._make_user('s2b@test.local', 'S2 Op B', ['Operator:STG-2'])

    def _make_user(self, email, full_name, roles):
        user = TenantUser.objects.create(email=email, full_name=full_name, is_active=True)
        user.set_password('TestPass123!')
        user.save()
        for r in roles:
            UserRole.objects.create(user=user, production_unit=self.pu, role=r)
        login = self.client.post(
            '/api/v1/identity/login',
            {'email': email, 'password': 'TestPass123!'},
            content_type='application/json',
        )
        self.assertEqual(login.status_code, 200)
        return user, login.json()['token']

    def test_processing_is_user_specific_finished_is_cumulative_and_discard_returns_faulty(self):
        # 1. Two Stage 1 users each create a finished component -> cumulative list shows both
        r1 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-1/products',
            {'product_code': 'CMP-A', 'product_name': 'Plate A', 'serial_number': 'SN-PA-01', 'parameter_values': {'heat_no': 'H-1'}},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s1_a}',
        )
        r2 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-1/products',
            {'product_code': 'CMP-A', 'product_name': 'Plate A', 'serial_number': 'SN-PA-02', 'parameter_values': {'heat_no': 'H-2'}},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s1_b}',
        )
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        p1_id = r1.json()['id']
        p2_id = r2.json()['id']

        fin_s1 = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-1/products',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s1_a}',
        ).json()['products']
        self.assertEqual({p['id'] for p in fin_s1}, {p1_id, p2_id})

        # 2. Stage 2 Op A reserves p1 -> p1 disappears from Stage 1 Finished Components list
        res_resv = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-2/reserve/{p1_id}',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s2_a}',
        )
        self.assertEqual(res_resv.status_code, 200)

        fin_s1_after_reserve = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-1/products',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s1_a}',
        ).json()['products']
        self.assertEqual([p['id'] for p in fin_s1_after_reserve], [p2_id])

        # Stage 2 Op A sees p1 in Processing (reserved_by_me=True), while Stage 2 Op B does NOT
        avail_s2_a = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-2/available-inputs',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s2_a}',
        ).json()['items']
        avail_s2_b = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-2/available-inputs',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s2_b}',
        ).json()['items']
        self.assertEqual([i['id'] for i in avail_s2_a if i['reserved_by_me']], [p1_id])
        self.assertEqual([i['id'] for i in avail_s2_b if i['reserved_by_me']], [])

        # Even for Op A (assigned to both STG-2 and STG-3), p1 reserved for STG-2 is NOT in STG-3 Processing
        avail_s3_a = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-3/available-inputs',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s2_a}',
        ).json()['items']
        self.assertEqual([i['id'] for i in avail_s3_a if i['reserved_by_me']], [])

        # 3. Stage 2 Op B cannot discard Op A's reserved component (403)
        disc_forbidden = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-2/discard-input/{p1_id}',
            {'defect_reason': 'Unauthorized discard'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s2_b}',
        )
        self.assertEqual(disc_forbidden.status_code, 403)

        # 4. Stage 2 Op A discards p1 as faulty -> leaves Processing & returns to Stage 1 Finished Components as FAULTY
        disc_ok = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-2/discard-input/{p1_id}',
            {'defect_reason': 'Surface crack detected'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s2_a}',
        )
        self.assertEqual(disc_ok.status_code, 200)
        self.assertEqual(disc_ok.json()['returned']['inspection_status'], 'FAULTY')
        self.assertEqual(disc_ok.json()['returned']['status'], 'REJECTED')

        # Gone from Stage 2 Processing & available inputs
        avail_s2_after_discard = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-2/available-inputs',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s2_a}',
        ).json()['items']
        self.assertNotIn(p1_id, [i['id'] for i in avail_s2_after_discard])

        # Back in Stage 1 Finished Components marked FAULTY with returned_from_stage='STG-2'
        fin_s1_after_discard = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-1/products',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s1_b}',
        ).json()['products']
        by_id = {p['id']: p for p in fin_s1_after_discard}
        self.assertIn(p1_id, by_id)
        self.assertTrue(by_id[p1_id]['is_faulty'])
        self.assertEqual(by_id[p1_id]['defect_reason'], 'Surface crack detected')
        self.assertEqual(by_id[p1_id]['immutable_fields'].get('returned_from_stage'), 'STG-2')

        # 5. Stage 1 Op A fixes p1 -> back to AVAILABLE / OK and reservable again at Stage 2
        fix_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-1/products/{p1_id}/resolve-faulty',
            {'action': 'FIX', 'notes': 'Ground & re-certified'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s1_a}',
        )
        self.assertEqual(fix_res.status_code, 200)
        avail_s2_after_fix = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/STG-2/available-inputs',
            HTTP_AUTHORIZATION=f'Bearer {self.tok_s2_b}',
        ).json()['items']
        self.assertIn(p1_id, [i['id'] for i in avail_s2_after_fix])


class SourceScopedConsumedInputsTest(TestCase):
    """Tests that Work Center consumed inputs (`bom_inputs`) are strictly scoped to the
    Work Center's selected `source_stages` both at configuration time and at runtime."""

    def setUp(self):
        self.pu = ProductionUnit.objects.create(code='PU_SRC_INP', name='Source Scoped Inputs PU')
        self.admin = ServerAdmin.objects.create(
            email='src.admin@test.local', full_name='Source Admin', role='SERVER_SUPER_ADMIN'
        )
        self.admin.set_password('AdminPass123!')
        self.admin.save()
        adm_login = self.client.post(
            '/api/v1/identity/login',
            {'email': 'src.admin@test.local', 'password': 'AdminPass123!'},
            content_type='application/json',
        )
        self.adm_tok = adm_login.json()['token']

        MasterBomComponent.objects.create(production_unit=self.pu, component_id='RAW-PLATE', component_name='Armour Plate', is_traceable=True)
        MasterBomComponent.objects.create(production_unit=self.pu, component_id='RAW-BOLT', component_name='M16 Bolt', is_traceable=False)
        MasterBomComponent.objects.create(production_unit=self.pu, component_id='OUT-CUT', component_name='Cut Plate', is_traceable=True)

        self.wc_rcv = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-RCV', name='Receiving',
            sequence_num=1, unit_category=WorkUnitCategory.WORK_CENTER, stage_role=StageRole.INTAKE,
        )
        self.wc_fab = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-FAB', name='Plates Fab',
            sequence_num=2, unit_category=WorkUnitCategory.WORK_CENTER, stage_role=StageRole.BUILD,
            source_stages=['WC-RCV'],
            output_items=[{'item_code': 'OUT-CUT', 'name': 'Cut Plate', 'unit': 'pcs'}],
            output_product_code='OUT-CUT', output_product_name='Cut Plate',
        )
        self.wc_kit = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-KIT', name='Kitting',
            sequence_num=3, unit_category=WorkUnitCategory.WORK_CENTER, stage_role=StageRole.PACKAGE,
            source_stages=['WC-FAB', 'WC-RCV'],
        )

        self.op = TenantUser.objects.create(email='op.src@test.local', full_name='Op Src', is_active=True)
        self.op.set_password('TestPass123!')
        self.op.save()
        for rk in ('Operator:WC-RCV', 'Operator:WC-FAB', 'Operator:WC-KIT'):
            UserRole.objects.create(user=self.op, production_unit=self.pu, role=rk)
        self.op_tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'op.src@test.local', 'password': 'TestPass123!'},
            content_type='application/json',
        ).json()['token']

    def test_customize_validation_and_runtime_filtering(self):
        # 1. Invalid: picking an input from a source NOT in source_stages -> 400
        bad_src = self.client.put(
            f'/api/v1/settings/stages/{self.wc_fab.id}',
            {
                'source_stages': ['WC-RCV'],
                'bom_inputs': [{'source_stage_key': 'WC-KIT', 'item_code': 'RAW-PLATE', 'quantity': 1}],
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.adm_tok}',
        )
        self.assertEqual(bad_src.status_code, 400)

        # 2. Invalid: picking OUT-CUT from WC-RCV (WC-RCV only supplies procured RAW-PLATE / RAW-BOLT) -> 400
        bad_comp = self.client.put(
            f'/api/v1/settings/stages/{self.wc_fab.id}',
            {
                'source_stages': ['WC-RCV'],
                'bom_inputs': [{'source_stage_key': 'WC-RCV', 'item_code': 'OUT-CUT', 'quantity': 1}],
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.adm_tok}',
        )
        self.assertEqual(bad_comp.status_code, 400)

        # 3. Valid: configure WC-FAB to consume ONLY RAW-PLATE from WC-RCV
        ok_fab = self.client.put(
            f'/api/v1/settings/stages/{self.wc_fab.id}',
            {
                'source_stages': ['WC-RCV'],
                'bom_inputs': [{'source_stage_key': 'WC-RCV', 'item_code': 'RAW-PLATE', 'quantity': 1}],
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.adm_tok}',
        )
        self.assertEqual(ok_fab.status_code, 200)
        self.assertEqual(len(ok_fab.json()['data']['bom_inputs']), 1)
        self.assertEqual(ok_fab.json()['data']['bom_inputs'][0]['item_code'], 'RAW-PLATE')

        # 4. Seed both RAW-PLATE and RAW-BOLT at WC-RCV -> WC-FAB available-inputs MUST show ONLY RAW-PLATE
        p_plate = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC-RCV', serial_number='SN-PL-01',
            product_code='RAW-PLATE', product_name='Armour Plate', status='AVAILABLE', inspection_status='OK',
            immutable_fields={'is_traceable': True, 'quantity': '1'},
        )
        p_bolt = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC-RCV', serial_number='BATCH-BOLT-01',
            product_code='RAW-BOLT', product_name='M16 Bolt', status='AVAILABLE', inspection_status='OK',
            immutable_fields={'is_traceable': False, 'quantity': '100'},
        )

        avail_fab = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-FAB/available-inputs',
            HTTP_AUTHORIZATION=f'Bearer {self.op_tok}',
        ).json()['items']
        self.assertEqual([i['id'] for i in avail_fab], [str(p_plate.id)])

        # 5. Attempting to reserve RAW-BOLT at WC-FAB must fail with 400
        resv_bolt = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-FAB/reserve/{p_bolt.id}',
            HTTP_AUTHORIZATION=f'Bearer {self.op_tok}',
        )
        self.assertEqual(resv_bolt.status_code, 400)

        # Reserving RAW-PLATE at WC-FAB succeeds
        resv_plate = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-FAB/reserve/{p_plate.id}',
            HTTP_AUTHORIZATION=f'Bearer {self.op_tok}',
        )
        self.assertEqual(resv_plate.status_code, 200)

        # 6. Direct consumption of unconfigured RAW-BOLT at WC-FAB fails with 400
        bad_consume = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-FAB/products',
            {'product_code': 'OUT-CUT', 'product_name': 'Cut Plate', 'reserved_product_ids': [str(p_bolt.id)]},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.op_tok}',
        )
        self.assertEqual(bad_consume.status_code, 400)


class TraceableServerTimestampUidTest(TestCase):
    """Tests server-date/time UID generation for all newly introduced traceable items,
    with default prefix = product_code editable by the stage user, pass-through UID
    preservation, and UID serialization in available-inputs & BoM trees."""

    def setUp(self):
        self.pu = ProductionUnit.objects.create(code='PU_UID_TEST', name='UID Test PU')
        MasterBomComponent.objects.create(
            production_unit=self.pu, component_id='SHL-ARM-MILL', component_name='6 mm Armour Mill Plate', is_traceable=True
        )
        MasterBomComponent.objects.create(
            production_unit=self.pu, component_id='SHL-PLT-CUT', component_name='Cut Armour Plate', is_traceable=True
        )
        self.wc1 = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-01', name='Receiving',
            sequence_num=1, unit_category=WorkUnitCategory.WORK_CENTER, stage_role=StageRole.INTAKE,
            enabled_widgets={},
        )
        self.wc2 = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-02', name='Inspection',
            sequence_num=2, unit_category=WorkUnitCategory.WORK_CENTER, stage_role=StageRole.INCOMING_INSPECTION,
            source_stages=['WC-01'],
            enabled_widgets={},
        )
        self.wc3 = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-03', name='Plates Fab',
            sequence_num=3, unit_category=WorkUnitCategory.WORK_CENTER, stage_role=StageRole.BUILD,
            source_stages=['WC-02'],
            output_items=[{'item_code': 'SHL-PLT-CUT', 'name': 'Cut Armour Plate', 'unit': 'pcs'}],
            output_product_code='SHL-PLT-CUT', output_product_name='Cut Armour Plate',
            enabled_widgets={},
        )
        self.op = TenantUser.objects.create(email='uid.op@test.local', full_name='UID Op', is_active=True)
        self.op.set_password('TestPass123!')
        self.op.save()
        for rk in ('Operator:WC-01', 'Operator:WC-02', 'Operator:WC-03'):
            UserRole.objects.create(user=self.op, production_unit=self.pu, role=rk)
        self.tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'uid.op@test.local', 'password': 'TestPass123!'},
            content_type='application/json',
        ).json()['token']

    def test_server_time_uid_default_and_custom_prefix_and_bom_propagation(self):
        import re

        # 1. Preview next-id returns server-time UID with default product_code prefix & editable custom prefix
        prev_default = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-01/next-id?product_code=SHL-ARM-MILL',
            HTTP_AUTHORIZATION=f'Bearer {self.tok}',
        )
        self.assertEqual(prev_default.status_code, 200)
        self.assertRegex(prev_default.json()['uid'], r'^SHL-ARM-MILL-\d{8}-\d{6}(-\d{2})?$')
        self.assertRegex(prev_default.json()['server_timestamp'], r'^\d{8}-\d{6}$')

        prev_custom = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-01/next-id?product_code=SHL-ARM-MILL&prefix=LOT1-PLT',
            HTTP_AUTHORIZATION=f'Bearer {self.tok}',
        )
        self.assertEqual(prev_custom.status_code, 200)
        self.assertRegex(prev_custom.json()['uid'], r'^LOT1-PLT-\d{8}-\d{6}(-\d{2})?$')

        # 2. Introduce two traceable items at WC-01: one with default prefix (product_code), one with edited prefix
        r1 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-01/products',
            {'product_code': 'SHL-ARM-MILL', 'product_name': '6 mm Armour Mill Plate'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.tok}',
        )
        self.assertEqual(r1.status_code, 201)
        uid1 = r1.json()['uid']
        self.assertRegex(uid1, r'^SHL-ARM-MILL-\d{8}-\d{6}(-\d{2})?$')

        r2 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-01/products',
            {'product_code': 'SHL-ARM-MILL', 'product_name': '6 mm Armour Mill Plate', 'uid_prefix': 'CUSTOM-ARM'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.tok}',
        )
        self.assertEqual(r2.status_code, 201)
        uid2 = r2.json()['uid']
        self.assertRegex(uid2, r'^CUSTOM-ARM-\d{8}-\d{6}(-\d{2})?$')
        self.assertNotEqual(uid1, uid2)

        # 3. Available inputs at WC-02 expose `uid` for tree expansion
        avail2 = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-02/available-inputs',
            HTTP_AUTHORIZATION=f'Bearer {self.tok}',
        ).json()['items']
        self.assertEqual({i['uid'] for i in avail2}, {uid1, uid2})

        # 4. Pass-through at WC-02 preserves original UID (`uid1`)
        self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-02/reserve/{r1.json()["id"]}',
            HTTP_AUTHORIZATION=f'Bearer {self.tok}',
        )
        r_iqc = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-02/products',
            {
                'product_code': 'SHL-ARM-MILL',
                'product_name': '6 mm Armour Mill Plate',
                'reserved_product_ids': [r1.json()['id']],
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.tok}',
        )
        self.assertEqual(r_iqc.status_code, 201)
        self.assertEqual(r_iqc.json()['uid'], uid1)

        # 5. Creating a NEW output product at WC-03 generates a new server-time UID with edited prefix,
        #    while preserving parent/child UIDs in BoM tree
        self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-03/reserve/{r_iqc.json()["id"]}',
            HTTP_AUTHORIZATION=f'Bearer {self.tok}',
        )
        r_cut = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-03/products',
            {
                'product_code': 'SHL-PLT-CUT',
                'product_name': 'Cut Armour Plate',
                'uid_prefix': 'FAB-CUT',
                'reserved_product_ids': [r_iqc.json()['id']],
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.tok}',
        )
        self.assertEqual(r_cut.status_code, 201)
        cut_uid = r_cut.json()['uid']
        self.assertTrue(re.match(r'^FAB-CUT-\d{8}-\d{6}(-\d{2})?$', cut_uid))

        bom_data = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/products/{r_cut.json()["id"]}/bom',
            HTTP_AUTHORIZATION=f'Bearer {self.tok}',
        ).json()
        self.assertEqual(bom_data['product']['uid'], cut_uid)
        self.assertEqual(bom_data['bom'][0]['uid'], uid1)


class WipOutputStartWorkWorkflowTest(TestCase):
    """Tests Start Work on an output-creating Work Center:
    1. Starting work records stage parameters and creates an IN_PROGRESS entry in Processing (hidden from Finished).
    2. Operator adds traced & untraced sub-components matching Input BoM quantities (deducting batch qty cleanly).
    3. Finishing is strictly blocked (HTTP 400) until ALL Input BoM sub-components & quantities are added.
    4. Removing a sub-component or cancelling WIP restores upstream stock quantities & AVAILABLE status.
    5. Finishing once all sub-components are added releases the product to Finished Components and consumes traced units.
    """

    def setUp(self):
        from identity.models import TrackingParameter
        self.pu = ProductionUnit.objects.create(code='PU_WIP_TEST', name='WIP Start Work PU')
        MasterBomComponent.objects.create(
            production_unit=self.pu, component_id='SUB-TR', component_name='Traced Core', is_traceable=True
        )
        MasterBomComponent.objects.create(
            production_unit=self.pu, component_id='SUB-NT', component_name='Fastener Bolt', is_traceable=False
        )
        MasterBomComponent.objects.create(
            production_unit=self.pu, component_id='OUT-KIT', component_name='Assembled Kit', is_traceable=True
        )
        TrackingParameter.objects.create(
            production_unit=self.pu,
            param_key='build_notes',
            name='Build Notes',
            param_type='COMPONENT_PROPERTY',
            data_type='TEXT',
            is_required=True,
        )

        self.wc_in = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-IN', name='Upstream Store',
            sequence_num=1, unit_category=WorkUnitCategory.WORK_CENTER, stage_role=StageRole.INTAKE,
        )
        self.wc_out = PipelineStage.objects.create(
            production_unit=self.pu, stage_key='WC-OUT', name='Kit Assembly',
            sequence_num=2, unit_category=WorkUnitCategory.WORK_CENTER, stage_role=StageRole.PACKAGE,
            source_stages=['WC-IN'],
            bom_inputs=[
                {'source_stage_key': 'WC-IN', 'item_code': 'SUB-TR', 'name': 'Traced Core', 'quantity': 2, 'unit': 'PCS'},
                {'source_stage_key': 'WC-IN', 'item_code': 'SUB-NT', 'name': 'Fastener Bolt', 'quantity': 10, 'unit': 'PCS'},
            ],
            output_items=[{'item_code': 'OUT-KIT', 'name': 'Assembled Kit', 'unit': 'PCS'}],
            output_product_code='OUT-KIT',
            output_product_name='Assembled Kit',
            assigned_parameters=['build_notes'],
        )

        self.op = TenantUser.objects.create(email='wip.op@test.local', full_name='WIP Operator', is_active=True)
        self.op.set_password('TestPass123!')
        self.op.save()
        UserRole.objects.create(user=self.op, production_unit=self.pu, role='Operator:WC-OUT')
        self.tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'wip.op@test.local', 'password': 'TestPass123!'},
            content_type='application/json',
        ).json()['token']
        self.hdr = {'HTTP_AUTHORIZATION': f'Bearer {self.tok}'}

        # Seed 2 traced cores + 1 batch of 25 bolts at WC-IN
        self.tr1 = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC-IN', serial_number='SUB-TR-20261218-000001',
            product_code='SUB-TR', product_name='Traced Core', status='AVAILABLE', inspection_status='OK',
            immutable_fields={'is_traceable': True, 'uid': 'SUB-TR-20261218-000001', 'quantity': '1'},
            created_by='Upstream Op',
        )
        self.tr2 = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC-IN', serial_number='SUB-TR-20261218-000002',
            product_code='SUB-TR', product_name='Traced Core', status='AVAILABLE', inspection_status='OK',
            immutable_fields={'is_traceable': True, 'uid': 'SUB-TR-20261218-000002', 'quantity': '1'},
            created_by='Upstream Op',
        )
        self.nt_lot = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC-IN', serial_number='LOT-BOLT-01',
            product_code='SUB-NT', product_name='Fastener Bolt', status='AVAILABLE', inspection_status='OK',
            immutable_fields={'is_traceable': False, 'quantity': '25', 'batch_lot': 'B-BOLT-1'},
            created_by='Upstream Op',
        )

    def test_start_work_add_subcomponents_and_strict_finish(self):
        base = f'/api/v1/auth/production-units/{self.pu.id}/stages/WC-OUT'

        # 1. Start Work creates a blank IN_PROGRESS entry with NO data filled and NO UID assigned
        r_start = self.client.post(
            f'{base}/wip-outputs',
            {'product_code': 'OUT-KIT'},
            content_type='application/json',
            **self.hdr,
        )
        self.assertEqual(r_start.status_code, 201)
        wip = r_start.json()['wip_output']
        wip_id = wip['id']
        self.assertEqual(wip['uid'], '')
        self.assertEqual(wip['serial_number'], '')
        self.assertEqual(wip['parameter_values'], {})
        self.assertFalse(wip['bom_complete'])
        self.assertFalse(wip['data_complete'])
        self.assertFalse(wip['can_finish'])
        self.assertEqual(wip['total_required_types'], 2)
        self.assertEqual(wip['completed_types'], 0)

        # Verify hidden from Finished Components list while IN_PROGRESS
        fin_before = self.client.get(f'{base}/products', **self.hdr).json()['products']
        self.assertEqual(len(fin_before), 0)

        # 2. Trying to Mark Completed before adding sub-components -> blocked with 400
        r_early = self.client.post(f'{base}/wip-outputs/{wip_id}/finish', {}, content_type='application/json', **self.hdr)
        self.assertEqual(r_early.status_code, 400)
        self.assertEqual(len(r_early.json()['missing_components']), 2)

        # 3. Add 1st traced unit + 10 bolts from 25-lot (leaving 15 in lot) -> still missing 2nd traced unit
        r_add_tr1 = self.client.post(
            f'{base}/wip-outputs/{wip_id}/subcomponents',
            {'source_product_id': str(self.tr1.id)},
            content_type='application/json',
            **self.hdr,
        )
        self.assertEqual(r_add_tr1.status_code, 200)
        self.assertFalse(r_add_tr1.json()['wip_output']['bom_complete'])

        r_add_nt = self.client.post(
            f'{base}/wip-outputs/{wip_id}/subcomponents',
            {'source_product_id': str(self.nt_lot.id), 'quantity': '10'},
            content_type='application/json',
            **self.hdr,
        )
        self.assertEqual(r_add_nt.status_code, 200)
        self.assertEqual(r_add_nt.json()['wip_output']['completed_types'], 1)
        self.nt_lot.refresh_from_db()
        self.assertEqual(self.nt_lot.immutable_fields['quantity'], '15')
        self.assertEqual(self.nt_lot.status, 'AVAILABLE')

        # Remove bolts and verify lot quantity restores to 25, then re-add 10
        r_rem_nt = self.client.delete(
            f'{base}/wip-outputs/{wip_id}/subcomponents?source_product_id={self.nt_lot.id}',
            **self.hdr,
        )
        self.assertEqual(r_rem_nt.status_code, 200)
        self.nt_lot.refresh_from_db()
        self.assertEqual(self.nt_lot.immutable_fields['quantity'], '25')

        self.client.post(
            f'{base}/wip-outputs/{wip_id}/subcomponents',
            {'source_product_id': str(self.nt_lot.id), 'quantity': '10'},
            content_type='application/json',
            **self.hdr,
        )

        # 4. Add 2nd traced core -> bom_complete is True, but required data is NOT recorded yet so Mark Completed is blocked (400)
        r_add_tr2 = self.client.post(
            f'{base}/wip-outputs/{wip_id}/subcomponents',
            {'source_product_id': str(self.tr2.id)},
            content_type='application/json',
            **self.hdr,
        )
        self.assertEqual(r_add_tr2.status_code, 200)
        self.assertTrue(r_add_tr2.json()['wip_output']['bom_complete'])
        self.assertFalse(r_add_tr2.json()['wip_output']['data_complete'])
        self.assertFalse(r_add_tr2.json()['wip_output']['can_finish'])

        r_no_data = self.client.post(f'{base}/wip-outputs/{wip_id}/finish', {}, content_type='application/json', **self.hdr)
        self.assertEqual(r_no_data.status_code, 400)

        # 5. Record Data via dedicated PUT endpoint (UID still not assigned until completed)
        r_rec = self.client.put(
            f'{base}/wip-outputs/{wip_id}',
            {'parameter_values': {'build_notes': 'Shift 1'}, 'uid_prefix': 'KIT-A'},
            content_type='application/json',
            **self.hdr,
        )
        self.assertEqual(r_rec.status_code, 200)
        rec_wip = r_rec.json()['wip_output']
        self.assertEqual(rec_wip['uid'], '')
        self.assertTrue(rec_wip['data_complete'])
        self.assertTrue(rec_wip['can_finish'])

        # 6. Mark Completed -> assigns unique server-time UID, consumes traced units, and moves to Finished Components
        r_fin = self.client.post(f'{base}/wip-outputs/{wip_id}/finish', {}, content_type='application/json', **self.hdr)
        self.assertEqual(r_fin.status_code, 200)
        assigned_uid = r_fin.json()['uid']
        self.assertTrue(assigned_uid.startswith('KIT-A-'))

        fin_after = self.client.get(f'{base}/products', **self.hdr).json()['products']
        self.assertEqual(len(fin_after), 1)
        self.assertEqual(fin_after[0]['id'], wip_id)
        self.assertEqual(fin_after[0]['uid'], assigned_uid)
        self.assertEqual(fin_after[0]['status'], 'AVAILABLE')

        self.tr1.refresh_from_db()
        self.tr2.refresh_from_db()
        self.assertEqual(self.tr1.status, 'CONSUMED')
        self.assertEqual(self.tr2.status, 'CONSUMED')

        # 7. Verify BoM Explorer returns the finished kit's stage data and all sub-components
        bom_res = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/products/{wip_id}/bom',
            **self.hdr,
        ).json()
        self.assertEqual(len(bom_res['stage_history']), 1)
        self.assertEqual(bom_res['stage_history'][0]['parameter_values']['build_notes'], 'Shift 1')
        self.assertEqual(len(bom_res['sub_components']), 3)
















