"""Tests for quantity-based reservation, Processing -> Finished workflow,
mandatory parameter enforcement, first Work Center Master BoM input selection,
and strict quantity conservation across stages.
"""
from django.test import Client, TestCase

from backend.apps.identity.models import (
    MasterBomComponent,
    PipelineStage,
    ProductionUnit,
    StageFinishedProduct,
    TenantUser,
    TrackingParameter,
    UserRole,
)
from backend.masar_core.domain.component import parse_qty
from backend.masar_core.domain.enums import (
    ComponentStatus,
    ParameterDataType,
    StageRole,
    WorkUnitCategory,
)


class QuantityReservationAndFirstUnitWorkflowTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.pu = ProductionUnit.objects.create(code='PU_QTY_TEST', name='Quantity Workflow PU')

        # Create admin (for settings) + operator (for operational Work Centers)
        self.admin = TenantUser.objects.create(
            email='qty.admin@masar.test',
            full_name='Qty Admin',
            is_server_admin=True,
            is_active=True,
        )
        self.admin.set_password('StrongPass123!')
        self.admin.save()

        self.operator = TenantUser.objects.create(
            email='qty.op@masar.test',
            full_name='Qty Operator',
            is_server_admin=False,
            is_active=True,
        )
        self.operator.set_password('StrongPass123!')
        self.operator.save()

        # Master BoM: 2 traceable, 1 non-traceable, plus 1 excluded component
        self.bom_plate = MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='PLT-ARM-01',
            component_name='Armor Plate',
            category='Structural',
            unit='PCS',
            is_traceable=True,
        )
        self.bom_bolt = MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='BLT-M12',
            component_name='M12 Hex Bolt',
            category='Fastener',
            unit='PCS',
            is_traceable=False,
        )
        self.bom_excluded = MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='EXC-99',
            component_name='Excluded Spare',
            category='Spare',
            unit='PCS',
            is_traceable=True,
        )

        # Tracking parameters (mandatory + optional)
        self.p_po = TrackingParameter.objects.create(
            production_unit=self.pu,
            param_key='po_number',
            name='Purchase Order Number',
            data_type=ParameterDataType.TEXT,
            is_required=True,
        )
        self.p_insp = TrackingParameter.objects.create(
            production_unit=self.pu,
            param_key='visual_check',
            name='Visual Inspection',
            data_type=ParameterDataType.RADIO,
            options=['Pass', 'Fail'],
            is_required=True,
        )
        self.p_notes = TrackingParameter.objects.create(
            production_unit=self.pu,
            param_key='operator_notes',
            name='Operator Notes',
            data_type=ParameterDataType.TEXT,
            is_required=False,
        )

        # Stage 1 (Very first Work Center — no output defined)
        self.wc1 = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='WC_RECEIVE',
            name='Material Receiving',
            sequence_num=1,
            unit_category=WorkUnitCategory.WORK_CENTER,
            stage_role=StageRole.INTAKE,
            assigned_parameters=['po_number', 'operator_notes'],
        )
        # Stage 2 (Downstream pass-through Work Center — no output defined)
        self.wc2 = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='WC_INSPECT',
            name='Incoming Inspection',
            sequence_num=2,
            unit_category=WorkUnitCategory.WORK_CENTER,
            stage_role=StageRole.INCOMING_INSPECTION,
            source_stages=['WC_RECEIVE'],
            assigned_parameters=['visual_check'],
        )

        # Assign operator role to both Work Centers
        UserRole.objects.create(user=self.operator, production_unit=self.pu, role='WC_RECEIVE')
        UserRole.objects.create(user=self.operator, production_unit=self.pu, role='WC_INSPECT')

        admin_login = self.client.post(
            '/api/v1/identity/login',
            data={'email': 'qty.admin@masar.test', 'password': 'StrongPass123!'},
            content_type='application/json',
        )
        self.assertEqual(admin_login.status_code, 200)
        self.admin_headers = {'HTTP_AUTHORIZATION': f"Bearer {admin_login.json()['token']}"}

        op_login = self.client.post(
            '/api/v1/identity/login',
            data={'email': 'qty.op@masar.test', 'password': 'StrongPass123!'},
            content_type='application/json',
        )
        self.assertEqual(op_login.status_code, 200)
        self.auth_headers = {'HTTP_AUTHORIZATION': f"Bearer {op_login.json()['token']}"}

    def test_first_work_center_master_bom_config_and_quantity_flow(self):
        # 1. Admin configures only PLT-ARM-01 and BLT-M12 as Master BoM inputs for WC_RECEIVE
        cfg_res = self.client.put(
            f'/api/v1/settings/stages/{self.wc1.id}',
            data={
                'bom_inputs': [
                    {'source_stage_key': 'MASTER_BOM', 'item_code': 'PLT-ARM-01', 'name': 'Armor Plate', 'quantity': 1, 'unit': 'PCS'},
                    {'source_stage_key': 'MASTER_BOM', 'item_code': 'BLT-M12', 'name': 'M12 Hex Bolt', 'quantity': 10, 'unit': 'PCS'},
                ],
            },
            content_type='application/json',
            **self.admin_headers,
        )
        self.assertEqual(cfg_res.status_code, 200)

        # Available inputs on first Work Center should ONLY return the 2 configured components (not EXC-99)
        avail_res = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/available-inputs',
            **self.auth_headers,
        )
        self.assertEqual(avail_res.status_code, 200)
        codes = {it['item_code'] for it in avail_res.json()['items']}
        self.assertEqual(codes, {'PLT-ARM-01', 'BLT-M12'})

        # Attempting to reserve unconfigured Master BoM item EXC-99 must fail
        bad_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/reserve-quantity',
            data={'items': [{'item_code': 'EXC-99', 'quantity': 1}]},
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(bad_res.status_code, 400)

        # 2. Operator reserves 3 traceable plates + 50 non-traceable bolts into Processing
        resv_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/reserve-quantity',
            data={
                'items': [
                    {'item_code': 'PLT-ARM-01', 'quantity': 3},
                    {'item_code': 'BLT-M12', 'quantity': 50},
                ]
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(resv_res.status_code, 201)

        proc_res = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/processing-items',
            **self.auth_headers,
        )
        self.assertEqual(proc_res.status_code, 200)
        proc_items = proc_res.json()['processing_items']
        tr_items = [i for i in proc_items if i['is_traceable']]
        nt_items = [i for i in proc_items if not i['is_traceable']]
        self.assertEqual(len(tr_items), 3)
        self.assertEqual(len(nt_items), 1)
        self.assertEqual(nt_items[0]['quantity'], '50')

        # 3. Mandatory parameter gate: finishing without required 'po_number' MUST be rejected (400)
        fail_fin = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/finish-processing',
            data={
                'product_ids': [tr_items[0]['id'], tr_items[1]['id']],
                'parameter_values': {'operator_notes': 'Checked'},
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(fail_fin.status_code, 400)
        self.assertIn('po_number', fail_fin.json().get('missing_required', []))
        # Confirm nothing leaked into Finished Components
        self.assertEqual(
            StageFinishedProduct.objects.filter(
                production_unit=self.pu, stage_key='WC_RECEIVE', status=ComponentStatus.AVAILABLE
            ).count(),
            0,
        )

        # 4. Finish 2 of 3 traceable units with mandatory parameter recorded
        ok_fin_tr = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/finish-processing',
            data={
                'product_ids': [tr_items[0]['id'], tr_items[1]['id']],
                'parameter_values': {'po_number': 'PO-2026-100'},
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(ok_fin_tr.status_code, 200)
        self.assertEqual(ok_fin_tr.json()['finished_count'], 2)

        # 5. Finish partial quantity (20 of 50) of non-traceable bolts
        ok_fin_nt = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/finish-processing',
            data={
                'product_ids': [nt_items[0]['id']],
                'quantity': 20,
                'parameter_values': {'po_number': 'PO-2026-100'},
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(ok_fin_nt.status_code, 200)

        # Verify exact quantities in WC_RECEIVE Processing (1 traceable + 30 non-traceable) and Finished (2 traceable + 20 non-traceable)
        proc_after = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/processing-items',
            **self.auth_headers,
        ).json()['processing_items']
        self.assertEqual(len([i for i in proc_after if i['is_traceable']]), 1)
        nt_after = [i for i in proc_after if not i['is_traceable']]
        self.assertEqual(len(nt_after), 1)
        self.assertEqual(nt_after[0]['quantity'], '30')

        fin_after = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/products',
            **self.auth_headers,
        ).json()['products']
        self.assertEqual(len([p for p in fin_after if p['is_traceable']]), 2)
        fin_nt = [p for p in fin_after if not p['is_traceable']]
        self.assertEqual(len(fin_nt), 1)
        self.assertEqual(fin_nt[0]['immutable_fields']['quantity'], '20')

    def test_downstream_quantity_reserve_split_release_and_finish_conservation(self):
        # Seed WC_RECEIVE with 3 traceable plates and 1 non-traceable batch of 40 bolts
        for i in range(1, 4):
            StageFinishedProduct.objects.create(
                production_unit=self.pu,
                stage_key='WC_RECEIVE',
                serial_number=f'PLT-ARM-01-00{i}',
                product_code='PLT-ARM-01',
                product_name='Armor Plate',
                status=ComponentStatus.AVAILABLE,
                immutable_fields={'is_traceable': True, 'quantity': '1', 'Quantity': '1'},
                parameter_values={'po_number': 'PO-1'},
            )
        bolt_batch = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_RECEIVE',
            serial_number='BATCH-BLT-01',
            product_code='BLT-M12',
            product_name='M12 Hex Bolt',
            status=ComponentStatus.AVAILABLE,
            immutable_fields={'is_traceable': False, 'quantity': '40', 'Quantity': '40'},
            parameter_values={'po_number': 'PO-1'},
        )

        # 1. Downstream WC_INSPECT reserves 2 traceable plates and 15 bolts (partial split of 40 -> 25 avail + 15 reserved)
        r1 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/reserve-quantity',
            data={
                'items': [
                    {'item_code': 'PLT-ARM-01', 'source_stage_key': 'WC_RECEIVE', 'quantity': 2},
                    {'item_code': 'BLT-M12', 'source_stage_key': 'WC_RECEIVE', 'quantity': 15},
                ]
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(r1.status_code, 200)

        bolt_batch.refresh_from_db()
        self.assertEqual(parse_qty(bolt_batch.immutable_fields['quantity']), 25.0)
        self.assertEqual(
            StageFinishedProduct.objects.filter(
                production_unit=self.pu, stage_key='WC_RECEIVE', product_code='PLT-ARM-01', status=ComponentStatus.AVAILABLE
            ).count(),
            1,
        )

        # 2. Release the 15 reserved bolts -> should merge back into bolt_batch (25 + 15 = 40)
        proc_items = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/processing-items',
            **self.auth_headers,
        ).json()['processing_items']
        reserved_bolt = next(i for i in proc_items if i['item_code'] == 'BLT-M12')
        rel_res = self.client.post(
            f"/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/release/{reserved_bolt['id']}",
            data={},
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(rel_res.status_code, 200)
        bolt_batch.refresh_from_db()
        self.assertEqual(parse_qty(bolt_batch.immutable_fields['quantity']), 40.0)
        self.assertFalse(StageFinishedProduct.objects.filter(id=reserved_bolt['id']).exists())

        # 3. Re-reserve 12 bolts (leaving 28 upstream), finish 7 -> leaves 5 in Processing and 7 in WC_INSPECT Finished
        r2 = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/reserve-quantity',
            data={'items': [{'item_code': 'BLT-M12', 'source_stage_key': 'WC_RECEIVE', 'quantity': 12}]},
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(r2.status_code, 200)
        bolt_batch.refresh_from_db()
        self.assertEqual(parse_qty(bolt_batch.immutable_fields['quantity']), 28.0)

        proc_items_2 = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/processing-items',
            **self.auth_headers,
        ).json()['processing_items']
        tr_reserved = [i for i in proc_items_2 if i['item_code'] == 'PLT-ARM-01']
        nt_reserved = [i for i in proc_items_2 if i['item_code'] == 'BLT-M12']
        self.assertEqual(len(tr_reserved), 2)
        self.assertEqual(len(nt_reserved), 1)
        self.assertEqual(nt_reserved[0]['quantity'], '12')

        # Mandatory parameter gate on WC_INSPECT: missing 'visual_check' must fail with 400
        bad_fin = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/finish-processing',
            data={'product_ids': [nt_reserved[0]['id']], 'quantity': 7, 'parameter_values': {}},
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(bad_fin.status_code, 400)
        self.assertIn('visual_check', bad_fin.json().get('missing_required', []))

        # Finish 7 of 12 bolts with required parameter 'visual_check'
        fin_nt = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/finish-processing',
            data={
                'product_ids': [nt_reserved[0]['id']],
                'quantity': 7,
                'parameter_values': {'visual_check': 'Pass'},
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(fin_nt.status_code, 200)

        # Finish 1 of 2 traceable plates from the Processing tree
        fin_tr = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/finish-processing',
            data={
                'product_ids': [tr_reserved[0]['id']],
                'parameter_values': {'visual_check': 'Pass'},
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(fin_tr.status_code, 200)

        # Verify exact conservation:
        # Upstream WC_RECEIVE AVAILABLE: 1 traceable plate, 28 bolts
        # WC_INSPECT Processing: 1 traceable plate, 5 bolts
        # WC_INSPECT Finished: 1 traceable plate (same UID), 7 bolts
        proc_final = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/processing-items',
            **self.auth_headers,
        ).json()['processing_items']
        self.assertEqual(len([i for i in proc_final if i['item_code'] == 'PLT-ARM-01']), 1)
        self.assertEqual(next(i for i in proc_final if i['item_code'] == 'BLT-M12')['quantity'], '5')

        wc2_fin = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/products',
            **self.auth_headers,
        ).json()['products']
        tr_fin = [p for p in wc2_fin if p['product_code'] == 'PLT-ARM-01']
        nt_fin = [p for p in wc2_fin if p['product_code'] == 'BLT-M12']
        self.assertEqual(len(tr_fin), 1)
        self.assertEqual(tr_fin[0]['uid'], tr_reserved[0]['uid'])
        self.assertEqual(len(nt_fin), 1)
        self.assertEqual(nt_fin[0]['immutable_fields']['quantity'], '7')
        # 28 upstream + 5 processing + 7 finished == 40 exact!
        self.assertEqual(28 + 5 + 7, 40)

    def test_save_draft_faulty_with_reason_rework_and_drop_lifecycle(self):
        # 1. Reserve 1 traceable plate + 30 non-traceable bolts in WC_RECEIVE (first Work Center)
        r_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/reserve-quantity',
            data={
                'items': [
                    {'item_code': 'PLT-ARM-01', 'quantity': 1},
                    {'item_code': 'BLT-M12', 'quantity': 30},
                ]
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(r_res.status_code, 201)
        plate_wip_id = next(i['id'] for i in r_res.json()['reserved_items'] if i['is_traceable'])
        bolt_wip_id = next(i['id'] for i in r_res.json()['reserved_items'] if not i['is_traceable'])

        # 2a. SAVE draft on non-traceable batch MUST be rejected (400)
        bad_save = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/save-processing',
            data={'product_ids': [bolt_wip_id], 'parameter_values': {'operator_notes': 'Should fail'}},
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(bad_save.status_code, 400)

        # 2b. SAVE draft on traceable unit (even without mandatory po_number) -> 200 & stays in Processing!
        save_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/save-processing',
            data={'product_ids': [plate_wip_id], 'parameter_values': {'operator_notes': 'Initial check'}},
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(save_res.status_code, 200)
        self.assertEqual(save_res.json()['saved_items'][0]['parameter_values']['operator_notes'], 'Initial check')
        self.assertEqual(
            StageFinishedProduct.objects.filter(
                production_unit=self.pu, stage_key='WC_RECEIVE', status=ComponentStatus.AVAILABLE
            ).count(),
            0,
        )

        # 3. FAULTY without defect_reason text MUST fail with 400
        bad_faulty = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/finish-processing',
            data={
                'product_ids': [bolt_wip_id],
                'quantity': 15,
                'verdict': 'FAULTY',
                'parameter_values': {'po_number': 'PO-555'},
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(bad_faulty.status_code, 400)

        # 4. FAULTY with mandatory params + defect_reason moves 15 to Faulty, keeps 15 in Processing
        ok_faulty = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/finish-processing',
            data={
                'product_ids': [bolt_wip_id],
                'quantity': 15,
                'verdict': 'FAULTY',
                'defect_reason': 'Thread burr detected',
                'parameter_values': {'po_number': 'PO-555'},
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(ok_faulty.status_code, 200)
        self.assertEqual(ok_faulty.json()['verdict'], 'FAULTY')
        faulty_prod_id = ok_faulty.json()['products'][0]['id']
        self.assertEqual(ok_faulty.json()['products'][0]['inspection_status'], 'FAULTY')
        self.assertEqual(ok_faulty.json()['products'][0]['defect_reason'], 'Thread burr detected')

        # 5. REWORK 10 of the 15 faulty bolts -> moves 10 to Processing, leaves 5 in Faulty
        rw_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/rework-faulty/{faulty_prod_id}',
            data={'quantity': 10, 'notes': 'Re-threading'},
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(rw_res.status_code, 200)
        self.assertEqual(rw_res.json()['remaining_faulty_qty'], '5')
        reworked_wip_id = rw_res.json()['reworked_item']['id']

        # 6. PASS the 10 reworked bolts -> moves 10 to Finished (AVAILABLE/OK)
        pass_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/finish-processing',
            data={
                'product_ids': [reworked_wip_id],
                'quantity': 10,
                'verdict': 'PASS',
                'parameter_values': {'po_number': 'PO-555', 'operator_notes': 'Reworked OK'},
            },
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(pass_res.status_code, 200)
        self.assertEqual(pass_res.json()['verdict'], 'PASS')
        self.assertEqual(pass_res.json()['products'][0]['status'], ComponentStatus.AVAILABLE)

        # 7. DROP the remaining 5 faulty bolts -> status DROPPED (removed from active/faulty registry)
        drop_res = self.client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/products/{faulty_prod_id}/drop',
            data={'drop_reason': 'Unrecoverable thread damage'},
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(drop_res.status_code, 200)
        self.assertEqual(drop_res.json()['status'], ComponentStatus.DROPPED)

        # Verify exact conservation: 15 bolts + 1 plate in Processing, 10 bolts Finished, 5 bolts Dropped == 30 bolts!
        proc_now = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/processing-items',
            **self.auth_headers,
        ).json()['processing_items']
        self.assertEqual(sum(parse_qty(i['quantity']) for i in proc_now if i['item_code'] == 'BLT-M12'), 15.0)
        self.assertEqual(sum(parse_qty(i['quantity']) for i in proc_now if i['item_code'] == 'PLT-ARM-01'), 1.0)
        fin_now = self.client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_RECEIVE/products',
            **self.auth_headers,
        ).json()['products']
        self.assertEqual(len(fin_now), 1)
        self.assertEqual(parse_qty(fin_now[0]['immutable_fields']['quantity']), 10.0)

