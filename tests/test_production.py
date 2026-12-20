from django.test import TestCase, Client
from backend.apps.production.models import ProductionUnit

class ProductionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.unit_a = ProductionUnit.objects.create(
            serial_number="UNIT-A-01",
            unit_type="MODULE_A",
            hw_revision="REV-3.2-A",
            mechanical_revision="MECH-IP67",
            sw_version="v2.4.1",
            fw_version="v4.1.0",
            fw_checksum_sha256="hash-unit-a"
        )
        self.unit_b = ProductionUnit.objects.create(
            serial_number="UNIT-B-01",
            unit_type="MODULE_B",
            hw_revision="REV-3.2-A",
            mechanical_revision="MECH-IP67",
            sw_version="v2.4.1",
            fw_version="v4.1.0",
            fw_checksum_sha256="hash-unit-b"
        )

    def test_pair_and_unpair_units(self):
        # Reject self-pairing
        res_self = self.client.post('/api/v1/production/pair', {
            'primary_unit_id': str(self.unit_a.id),
            'peer_unit_id': str(self.unit_a.id),
            'system_set_id': 'SET-SELF-01'
        }, content_type='application/json')
        self.assertEqual(res_self.status_code, 400)

        # Pair
        res = self.client.post('/api/v1/production/pair', {
            'primary_unit_id': str(self.unit_a.id),
            'peer_unit_id': str(self.unit_b.id),
            'system_set_id': 'SET-ALPHA-01'
        }, content_type='application/json')
        self.assertEqual(res.status_code, 200)

        self.unit_a.refresh_from_db()
        self.unit_b.refresh_from_db()
        self.assertEqual(self.unit_a.system_set_id, 'SET-ALPHA-01')
        self.assertEqual(self.unit_a.paired_peer_serial, self.unit_b.serial_number)
        self.assertEqual(self.unit_b.paired_peer_serial, self.unit_a.serial_number)

        # Unpair
        res_unpair = self.client.post(f'/api/v1/production/units/{self.unit_a.id}/unpair')
        self.assertEqual(res_unpair.status_code, 200)
        self.unit_a.refresh_from_db()
        self.unit_b.refresh_from_db()
        self.assertIsNone(self.unit_a.system_set_id)
        self.assertIsNone(self.unit_b.system_set_id)

    def test_add_rework_and_test(self):
        # Add rework
        res_rwk = self.client.post(f'/api/v1/production/units/{self.unit_a.id}/rework', {
            'rework_ticket': 'RWK-001',
            'description': 'Thermal alignment',
            'action_taken': 'Adjusted heatsink'
        }, content_type='application/json')
        self.assertEqual(res_rwk.status_code, 200)
        self.unit_a.refresh_from_db()
        self.assertEqual(len(self.unit_a.rework_history), 1)

        # Add test
        res_test = self.client.post(f'/api/v1/production/units/{self.unit_a.id}/tests', {
            'passed': True,
            'metrics': {'pass_rate': 99.2}
        }, content_type='application/json')
        self.assertEqual(res_test.status_code, 200)
        self.unit_a.refresh_from_db()
        self.assertEqual(self.unit_a.release_status, 'TEST_PASSED')

    def test_settings_and_healthz(self):
        self.assertEqual(self.client.get('/api/v1/cards/settings').status_code, 404)

        res = self.client.get('/api/v1/settings')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn('auth_mode', data['data'])
        self.assertEqual(data['data']['auth_mode'], 'Local bcrypt database')

        health = self.client.get('/healthz')
        self.assertEqual(health.status_code, 200)
        body = health.json()
        self.assertEqual(body['status'], 'healthy')
        self.assertEqual(body['database'], 'ok')

    def test_dashboard_routes_removed(self):
        self.assertEqual(self.client.get('/dashboard').status_code, 404)
        self.assertEqual(self.client.get('/dashboard.html').status_code, 404)
        self.assertEqual(self.client.get('/api/v1/cards/dashboard').status_code, 404)

    def test_procurement_production_stock_pu_scoping(self):
        from backend.apps.identity.models import ProductionUnit as OrgPU
        from backend.apps.procurement.models import PurchaseOrder
        from backend.apps.production.models import ProductionUnit as HardwareUnit
        from backend.apps.stock.models import StockItem

        pu_a = OrgPU.objects.create(code='PU-ALPHA', name='Alpha Line')
        pu_b = OrgPU.objects.create(code='PU-BETA', name='Beta Line')

        PurchaseOrder.objects.create(
            production_unit=pu_a, po_number='PO-ALPHA-1', supplier_name='Supp A', status='Submitted', total_amount=1500.0
        )
        PurchaseOrder.objects.create(
            production_unit=pu_b, po_number='PO-BETA-1', supplier_name='Supp B', status='Submitted', total_amount=2500.0
        )

        HardwareUnit.objects.create(
            production_unit=pu_a, serial_number='SN-ALPHA-1', unit_type='MODULE_A',
            hw_revision='R1', mechanical_revision='M1', sw_version='1.0', fw_version='1.0', fw_checksum_sha256='abc'
        )
        HardwareUnit.objects.create(
            production_unit=pu_b, serial_number='SN-BETA-1', unit_type='MODULE_B',
            hw_revision='R1', mechanical_revision='M1', sw_version='1.0', fw_version='1.0', fw_checksum_sha256='def'
        )

        StockItem.objects.create(production_unit=pu_a, item_code='STK-A1', name='Component A', category='GOOD', quantity_on_hand=5)
        StockItem.objects.create(production_unit=pu_b, item_code='STK-B1', name='Component B', category='FAULTY', quantity_on_hand=3)

        # Procurement scoped to PU-A
        proc_res = self.client.get(f'/api/v1/cards/procurement?pu_id={pu_a.id}')
        self.assertEqual(proc_res.status_code, 200)
        proc_data = proc_res.json()['data']
        self.assertEqual(proc_data['open_orders_count'], 1)
        self.assertEqual([o['po_number'] for o in proc_data['orders']], ['PO-ALPHA-1'])

        # Production Status scoped to PU-A
        prod_res = self.client.get(f'/api/v1/cards/production-status?pu_id={pu_a.id}')
        self.assertEqual(prod_res.status_code, 200)
        prod_data = prod_res.json()['data']
        self.assertEqual(prod_data['total_units'], 1)
        self.assertEqual(prod_data['unit_type_counts'], {'MODULE_A': 1})
        self.assertEqual([u['serial_number'] for u in prod_data['units']], ['SN-ALPHA-1'])

        # Stock scoped to PU-B
        stock_res = self.client.get(f'/api/v1/stock/items?pu_id={pu_b.id}')
        self.assertEqual(stock_res.status_code, 200)
        stock_items = stock_res.json()['data']
        self.assertEqual([i['item_code'] for i in stock_items], ['STK-B1'])

        # Invalid PU UUID returns empty cleanly (no 500)
        bad_res = self.client.get('/api/v1/cards/procurement?pu_id=not-a-uuid')
        self.assertEqual(bad_res.status_code, 200)
        self.assertEqual(bad_res.json()['data']['orders'], [])

    def test_custom_stage_roles_drop_faulty_and_generic_production_status(self):
        """Verify allow_drop_faulty on custom-named stages, StageRole resolution,
        and generic Production Status (final stage output as released/passed + per-unit availability).
        """
        from backend.apps.identity.models import (
            ProductionUnit as OrgPU, PipelineStage, StageFinishedProduct,
            TenantUser, UserRole, StageRole
        )

        pu = OrgPU.objects.create(code='PU-CUSTOM-GENERIC', name='Custom Generic Line')

        st_gate = PipelineStage.objects.create(
            production_unit=pu, stage_key='GATE_ALPHA', name='Entry Gate',
            sequence_num=1, unit_category='WORK_CENTER',
            stage_role=StageRole.INTAKE, allow_drop_faulty=True,
        )
        st_vault = PipelineStage.objects.create(
            production_unit=pu, stage_key='VAULT_BETA', name='Vault Bay',
            sequence_num=2, unit_category='WORK_CENTER',
            stage_role=StageRole.STORE, allow_drop_faulty=False,
        )
        st_bench = PipelineStage.objects.create(
            production_unit=pu, stage_key='BENCH_GAMMA', name='Characterization Bench',
            sequence_num=3, unit_category='WORK_CENTER',
            stage_role=StageRole.TEST, allow_drop_faulty=False,
        )
        st_final = PipelineStage.objects.create(
            production_unit=pu, stage_key='DISPATCH_OMEGA', name='Final Dispatch',
            sequence_num=4, unit_category='WORK_CENTER',
            stage_role=StageRole.GENERAL, allow_drop_faulty=False,
        )
        st_no_drop = PipelineStage.objects.create(
            production_unit=pu, stage_key='INCOMING_LOCKED', name='Incoming No-Drop',
            sequence_num=0, unit_category='WORK_CENTER',
            stage_role=StageRole.GENERAL, allow_drop_faulty=False,
        )

        self.assertTrue(st_gate.resolve_allow_drop_faulty())
        self.assertFalse(st_vault.resolve_allow_drop_faulty())
        self.assertFalse(st_no_drop.resolve_allow_drop_faulty())
        self.assertEqual(st_gate.resolve_stage_role(), StageRole.INTAKE)
        self.assertEqual(st_vault.resolve_stage_role(), StageRole.STORE)
        self.assertEqual(st_bench.resolve_stage_role(), StageRole.TEST)
        self.assertEqual(st_final.resolve_stage_role(), StageRole.GENERAL)

        StageFinishedProduct.objects.create(
            production_unit=pu, stage_key='GATE_ALPHA', product_code='C-1', product_name='Comp 1',
            serial_number='SN-G-1', status='AVAILABLE', inspection_status='OK'
        )
        faulty_gate = StageFinishedProduct.objects.create(
            production_unit=pu, stage_key='GATE_ALPHA', product_code='C-1', product_name='Comp 1',
            serial_number='SN-G-BAD', status='AVAILABLE', inspection_status='FAULTY', defect_reason='Cracked'
        )
        StageFinishedProduct.objects.create(
            production_unit=pu, stage_key='VAULT_BETA', product_code='C-2', product_name='Comp 2',
            serial_number='SN-V-1', status='AVAILABLE', inspection_status='OK'
        )
        StageFinishedProduct.objects.create(
            production_unit=pu, stage_key='VAULT_BETA', product_code='C-2', product_name='Comp 2',
            serial_number='SN-V-2', status='AVAILABLE', inspection_status='OK'
        )
        StageFinishedProduct.objects.create(
            production_unit=pu, stage_key='VAULT_BETA', product_code='C-2', product_name='Comp 2',
            serial_number='SN-V-USED', status='CONSUMED', inspection_status='OK'
        )
        StageFinishedProduct.objects.create(
            production_unit=pu, stage_key='BENCH_GAMMA', product_code='C-3', product_name='Comp 3',
            serial_number='SN-B-1', status='IN_PROGRESS', inspection_status='OK'
        )
        StageFinishedProduct.objects.create(
            production_unit=pu, stage_key='DISPATCH_OMEGA', product_code='FIN-1', product_name='Final Assembly',
            serial_number='SN-FIN-1', status='DONE', inspection_status='OK'
        )
        StageFinishedProduct.objects.create(
            production_unit=pu, stage_key='DISPATCH_OMEGA', product_code='FIN-1', product_name='Final Assembly',
            serial_number='SN-FIN-2', status='AVAILABLE', inspection_status='OK'
        )
        StageFinishedProduct.objects.create(
            production_unit=pu, stage_key='DISPATCH_OMEGA', product_code='FIN-1', product_name='Final Assembly',
            serial_number='SN-FIN-BAD', status='REJECTED', inspection_status='FAULTY'
        )

        # Operator assigned to GATE_ALPHA can drop faulty item despite custom stage name
        op = TenantUser.objects.create(email='gate_op@tii.ae', full_name='Gate Op', is_active=True)
        op.set_password('GateOpPass123!')
        op.save()
        UserRole.objects.create(user=op, role='Operator:GATE_ALPHA', production_unit=pu)
        op_tok = self.client.post(
            '/api/v1/identity/login',
            {'email': 'gate_op@tii.ae', 'password': 'GateOpPass123!'},
            content_type='application/json',
        ).json()['token']
        drop_res = self.client.post(
            f'/api/v1/auth/production-units/{pu.id}/stages/GATE_ALPHA/products/{faulty_gate.id}/drop',
            {'reason': 'Confirmed crack'},
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {op_tok}',
        )
        self.assertEqual(drop_res.status_code, 200)

        # Production Status: final stage output as released/passed + available components per unit
        ps_res = self.client.get(f'/api/v1/cards/production-status?pu_id={pu.id}')
        self.assertEqual(ps_res.status_code, 200)
        ps = ps_res.json()['data']
        self.assertEqual(ps['final_stage']['stage_key'], 'DISPATCH_OMEGA')
        self.assertEqual(ps['final_stage_released_count'], 2)
        self.assertEqual(ps['units_released'], 2)
        self.assertEqual(len(ps['final_stage_outputs']), 2)

        avail_by_key = {row['stage_key']: row for row in ps['unit_availability']}
        self.assertEqual(avail_by_key['GATE_ALPHA']['available_count'], 1)
        self.assertEqual(avail_by_key['VAULT_BETA']['available_count'], 2)
        self.assertEqual(avail_by_key['BENCH_GAMMA']['available_count'], 0)
        self.assertEqual(avail_by_key['BENCH_GAMMA']['reserved_count'], 1)
        self.assertEqual(avail_by_key['DISPATCH_OMEGA']['available_count'], 2)
        self.assertEqual(avail_by_key['DISPATCH_OMEGA']['faulty_count'], 1)
        self.assertTrue(avail_by_key['DISPATCH_OMEGA']['is_final_stage'])
        self.assertEqual(ps['total_available_components'], 5)
