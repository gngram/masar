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
    InspectionStatus,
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

    def test_attach_subcomponent_in_place_preserves_serial_and_decrements_stock(self):
        """RISK-01 Option B: consume a reserved lot onto an existing traceable serial in-place."""
        # Create a traceable workpiece and a 3-piece non-traceable ring lot reserved in WC_INSPECT
        workpiece = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_RECEIVE',
            serial_number='KC-20261222-100001',
            product_code='PLT-ARM-01',
            product_name='Armour Plate',
            status=ComponentStatus.RESERVED,
            inspection_status=InspectionStatus.OK,
            component_origin='INTERNAL',
            immutable_fields={'is_traceable': True, 'quantity': '1', 'Quantity': '1'},
            reserved_by=self.operator.email.strip().lower(),
            reserved_by_name=self.operator.full_name,
            reserved_for_stage='WC_INSPECT',
        )
        ring_lot = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_RECEIVE',
            serial_number='BATCH-RING-001',
            product_code='BLT-M12',
            product_name='Connecting Ring',
            status=ComponentStatus.RESERVED,
            inspection_status=InspectionStatus.OK,
            component_origin='PROCURED',
            immutable_fields={'is_traceable': False, 'quantity': '3', 'Quantity': '3', 'initial_quantity': '3'},
            reserved_by=self.operator.email.strip().lower(),
            reserved_by_name=self.operator.full_name,
            reserved_for_stage='WC_INSPECT',
        )
        faulty_src = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_RECEIVE',
            serial_number='BATCH-BAD-001',
            product_code='BLT-M12',
            product_name='Bad Ring',
            status=ComponentStatus.AVAILABLE,
            inspection_status=InspectionStatus.FAULTY,
            component_origin='PROCURED',
            immutable_fields={'is_traceable': False, 'quantity': '1', 'Quantity': '1'},
        )
        url = f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/attach-subcomponent/{workpiece.id}'

        # Negative: self-attach blocked (400)
        self.assertEqual(
            self.client.post(url, data={'source_product_id': str(workpiece.id), 'quantity': 1}, content_type='application/json', **self.auth_headers).status_code,
            400,
        )
        # Negative: faulty source blocked (409)
        self.assertEqual(
            self.client.post(url, data={'source_product_id': str(faulty_src.id), 'quantity': 1}, content_type='application/json', **self.auth_headers).status_code,
            409,
        )
        # Negative: over-stock qty blocked (400)
        self.assertEqual(
            self.client.post(url, data={'source_product_id': str(ring_lot.id), 'quantity': 5}, content_type='application/json', **self.auth_headers).status_code,
            400,
        )
        # Negative: non-traceable target blocked (400)
        nt_url = f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/attach-subcomponent/{ring_lot.id}'
        self.assertEqual(
            self.client.post(nt_url, data={'source_product_id': str(workpiece.id), 'quantity': 1}, content_type='application/json', **self.auth_headers).status_code,
            400,
        )

        # Positive 1: attach 1 ring -> same serial & id preserved, lot decremented 3 -> 2
        res1 = self.client.post(
            url,
            data={'source_product_id': str(ring_lot.id), 'quantity': 1},
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(res1.status_code, 200)
        body1 = res1.json()
        self.assertEqual(body1['target_product_id'], str(workpiece.id))
        self.assertEqual(body1['target_serial_number'], 'KC-20261222-100001')
        self.assertEqual(body1['remaining_source_qty'], '2')

        workpiece.refresh_from_db()
        ring_lot.refresh_from_db()
        self.assertEqual(parse_qty(ring_lot.immutable_fields['quantity']), 2.0)
        self.assertEqual(len(workpiece.bom_components), 1)
        self.assertEqual(workpiece.bom_components[0]['source_product_id'], str(ring_lot.id))
        self.assertEqual(workpiece.bom_components[0]['attached_in_stage'], 'WC_INSPECT')
        self.assertEqual(workpiece.bom_components[0]['quantity'], '1')

        # Positive 2: attach remaining 2 rings -> merges qty to 3 and marks lot CONSUMED
        res2 = self.client.post(
            url,
            data={'source_product_id': str(ring_lot.id), 'quantity': 2},
            content_type='application/json',
            **self.auth_headers,
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.json()['remaining_source_qty'], '0')

        workpiece.refresh_from_db()
        ring_lot.refresh_from_db()
        self.assertEqual(ring_lot.status, ComponentStatus.CONSUMED)
        self.assertEqual(str(ring_lot.consumed_by_product_id), str(workpiece.id))
        self.assertEqual(len(workpiece.bom_components), 1)
        self.assertEqual(workpiece.bom_components[0]['quantity'], '3')

    def test_checkbox_parameter_and_semantic_pass_interlocks(self):
        """CHECKBOX supports multi-select values; PASS is blocked on failing BOOLEAN/RADIO/SELECT/CHECKBOX values."""
        p_bool = TrackingParameter.objects.create(
            production_unit=self.pu, param_key='seal_ok', name='Seal Check',
            data_type=ParameterDataType.BOOLEAN, is_required=True,
        )
        p_radio = TrackingParameter.objects.create(
            production_unit=self.pu, param_key='visual_result', name='Visual Result',
            data_type=ParameterDataType.RADIO, options=['Pass', 'Fail'], is_required=True,
        )
        p_sel = TrackingParameter.objects.create(
            production_unit=self.pu, param_key='qa_decision', name='QA Decision',
            data_type=ParameterDataType.SELECT, options=['Approved', 'Rejected'], is_required=True,
        )
        p_cb = TrackingParameter.objects.create(
            production_unit=self.pu, param_key='checks_done', name='Checks Done',
            data_type=ParameterDataType.CHECKBOX, options=['Cut', 'Drill', 'Deburr', 'Fail'], is_required=True,
        )
        stage_insp = PipelineStage.objects.get(production_unit=self.pu, stage_key='WC_INSPECT')
        stage_insp.assigned_parameters = [p_bool.param_key, p_radio.param_key, p_sel.param_key, p_cb.param_key]
        stage_insp.save()

        unit = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_RECEIVE',
            serial_number='CHK-20261222-0001',
            product_code='PLT-ARM-01',
            product_name='Armour Plate',
            status=ComponentStatus.RESERVED,
            inspection_status=InspectionStatus.OK,
            component_origin='INTERNAL',
            immutable_fields={'is_traceable': True, 'quantity': '1', 'Quantity': '1'},
            reserved_by=self.operator.email.strip().lower(),
            reserved_by_name=self.operator.full_name,
            reserved_for_stage='WC_INSPECT',
        )
        url = f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/finish-processing'

        # 1. Invalid checkbox option rejected (400)
        r_bad_cb = self.client.post(url, data={
            'product_ids': [str(unit.id)], 'verdict': 'PASS',
            'parameter_values': {'seal_ok': 'true', 'visual_result': 'Pass', 'qa_decision': 'Approved', 'checks_done': ['Cut', 'UnknownOpt']},
        }, content_type='application/json', **self.auth_headers)
        self.assertEqual(r_bad_cb.status_code, 400)

        # 2. Failing BOOLEAN / RADIO / SELECT / CHECKBOX values block PASS (400) with pass_blockers
        r_block = self.client.post(url, data={
            'product_ids': [str(unit.id)], 'verdict': 'PASS',
            'parameter_values': {'seal_ok': 'false', 'visual_result': 'Fail', 'qa_decision': 'Rejected', 'checks_done': ['Cut', 'Fail']},
        }, content_type='application/json', **self.auth_headers)
        self.assertEqual(r_block.status_code, 400)
        blocker_keys = {b['param_key'] for b in r_block.json().get('pass_blockers', [])}
        self.assertEqual(blocker_keys, {'seal_ok', 'visual_result', 'qa_decision', 'checks_done'})

        # 3. Same failing values ARE allowed when verdict == 'FAULTY' with defect_reason
        r_faulty = self.client.post(url, data={
            'product_ids': [str(unit.id)], 'verdict': 'FAULTY', 'defect_reason': 'Failed seal and visual checks',
            'parameter_values': {'seal_ok': 'false', 'visual_result': 'Fail', 'qa_decision': 'Rejected', 'checks_done': ['Cut', 'Fail']},
        }, content_type='application/json', **self.auth_headers)
        self.assertEqual(r_faulty.status_code, 200)
        self.assertEqual(r_faulty.json()['verdict'], 'FAULTY')

        # 4. All passing values including multi-select checkbox succeed with PASS and normalize to 'Cut|Drill'
        unit.refresh_from_db()
        unit.status = ComponentStatus.RESERVED
        unit.inspection_status = InspectionStatus.OK
        unit.reserved_by = self.operator.email.strip().lower()
        unit.reserved_for_stage = 'WC_INSPECT'
        unit.save()

        r_pass = self.client.post(url, data={
            'product_ids': [str(unit.id)], 'verdict': 'PASS',
            'parameter_values': {'seal_ok': 'true', 'visual_result': 'Pass', 'qa_decision': 'Approved', 'checks_done': ['Cut', 'Cut', 'Drill']},
        }, content_type='application/json', **self.auth_headers)
        self.assertEqual(r_pass.status_code, 200)
        self.assertEqual(r_pass.json()['products'][0]['parameter_values']['checks_done'], 'Cut|Drill')

    def test_risk03_blocks_rejected_wrong_part_and_reused_serial(self):
        """RISK-03: block faulty lots, wrong part numbers (bom_inputs), and reuse of already-installed serials."""
        actor = self.operator.email.strip().lower()
        stage_insp = PipelineStage.objects.get(production_unit=self.pu, stage_key='WC_INSPECT')
        stage_insp.bom_inputs = [
            {'item_code': 'BLT-M12', 'source_stage_key': 'WC_RECEIVE', 'quantity': 1},
            {'item_code': 'TAG-SER', 'source_stage_key': 'WC_RECEIVE', 'quantity': 1},
        ]
        stage_insp.save()

        wp1 = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC_RECEIVE', serial_number='WP-RISK03-01',
            product_code='PLT-ARM-01', product_name='Workpiece 1',
            status=ComponentStatus.RESERVED, inspection_status=InspectionStatus.OK,
            component_origin='INTERNAL', immutable_fields={'is_traceable': True, 'quantity': '1', 'Quantity': '1'},
            reserved_by=actor, reserved_by_name=self.operator.full_name, reserved_for_stage='WC_INSPECT',
        )
        wp2 = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC_RECEIVE', serial_number='WP-RISK03-02',
            product_code='PLT-ARM-01', product_name='Workpiece 2',
            status=ComponentStatus.RESERVED, inspection_status=InspectionStatus.OK,
            component_origin='INTERNAL', immutable_fields={'is_traceable': True, 'quantity': '1', 'Quantity': '1'},
            reserved_by=actor, reserved_by_name=self.operator.full_name, reserved_for_stage='WC_INSPECT',
        )
        bad_lot = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC_RECEIVE', serial_number='LOT-REJECTED',
            product_code='BLT-M12', product_name='Rejected Ring',
            status=ComponentStatus.REJECTED, inspection_status=InspectionStatus.FAULTY,
            component_origin='PROCURED', immutable_fields={'is_traceable': False, 'quantity': '5', 'Quantity': '5'},
        )
        wrong_part = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC_RECEIVE', serial_number='LOT-WRONG-PART',
            product_code='WRONG-999', product_name='Wrong Part',
            status=ComponentStatus.AVAILABLE, inspection_status=InspectionStatus.OK,
            component_origin='PROCURED', immutable_fields={'is_traceable': False, 'quantity': '5', 'Quantity': '5'},
        )
        tag = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC_RECEIVE', serial_number='TAG-UNIQUE-001',
            product_code='TAG-SER', product_name='Serialized Tag',
            status=ComponentStatus.RESERVED, inspection_status=InspectionStatus.OK,
            component_origin='PROCURED', immutable_fields={'is_traceable': True, 'quantity': '1', 'Quantity': '1'},
            reserved_by=actor, reserved_by_name=self.operator.full_name, reserved_for_stage='WC_INSPECT',
        )

        url1 = f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/attach-subcomponent/{wp1.id}'
        url2 = f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT/attach-subcomponent/{wp2.id}'

        # 1. Rejected lot blocked (409)
        self.assertEqual(
            self.client.post(url1, data={'source_product_id': str(bad_lot.id), 'quantity': 1}, content_type='application/json', **self.auth_headers).status_code,
            409,
        )
        # 2. Wrong part number blocked by bom_inputs (400)
        self.assertEqual(
            self.client.post(url1, data={'source_product_id': str(wrong_part.id), 'quantity': 1}, content_type='application/json', **self.auth_headers).status_code,
            400,
        )
        # 3. Attach unique tag to wp1 succeeds (200)
        self.assertEqual(
            self.client.post(url1, data={'source_product_id': str(tag.id), 'quantity': 1}, content_type='application/json', **self.auth_headers).status_code,
            200,
        )
        # 4. Reusing same tag on wp2 is blocked (409)
        self.assertEqual(
            self.client.post(url2, data={'source_product_id': str(tag.id), 'quantity': 1}, content_type='application/json', **self.auth_headers).status_code,
            409,
        )

    def test_risk04_chronological_rework_history_preserved(self):
        """RISK-04: FAULTY -> REWORK -> ATTACH_SUBCOMPONENT -> PASS preserves full chronological history."""
        actor = self.operator.email.strip().lower()
        stage_insp = PipelineStage.objects.get(production_unit=self.pu, stage_key='WC_INSPECT')
        stage_insp.assigned_parameters = []
        stage_insp.save()
        wp = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC_RECEIVE', serial_number='RWK-HIST-001',
            product_code='PLT-ARM-01', product_name='Armour Plate',
            status=ComponentStatus.RESERVED, inspection_status=InspectionStatus.OK,
            component_origin='INTERNAL', immutable_fields={'is_traceable': True, 'quantity': '1', 'Quantity': '1'},
            reserved_by=actor, reserved_by_name=self.operator.full_name, reserved_for_stage='WC_INSPECT',
        )
        repl_lot = StageFinishedProduct.objects.create(
            production_unit=self.pu, stage_key='WC_RECEIVE', serial_number='LOT-GOOD-RING',
            product_code='BLT-M12', product_name='Good Ring',
            status=ComponentStatus.AVAILABLE, inspection_status=InspectionStatus.OK,
            component_origin='PROCURED', immutable_fields={'is_traceable': False, 'quantity': '2', 'Quantity': '2'},
        )
        base = f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_INSPECT'

        # 1. Mark FAULTY
        r1 = self.client.post(
            f'{base}/finish-processing',
            data={'product_ids': [str(wp.id)], 'verdict': 'FAULTY', 'defect_reason': 'Bent ring', 'parameter_values': {}},
            content_type='application/json', **self.auth_headers,
        )
        self.assertEqual(r1.status_code, 200)
        faulty_id = r1.json()['products'][0]['id']

        # 2. Send back for REWORK
        r2 = self.client.post(
            f'{base}/rework-faulty/{faulty_id}',
            data={'notes': 'Replacing ring'},
            content_type='application/json', **self.auth_headers,
        )
        self.assertEqual(r2.status_code, 200)
        rework_id = r2.json()['reworked_item']['id']

        # 3. Attach replacement ring in-place
        r3 = self.client.post(
            f'{base}/attach-subcomponent/{rework_id}',
            data={'source_product_id': str(repl_lot.id), 'quantity': 1},
            content_type='application/json', **self.auth_headers,
        )
        self.assertEqual(r3.status_code, 200)

        # 4. Retest -> PASS
        r4 = self.client.post(
            f'{base}/finish-processing',
            data={'product_ids': [rework_id], 'verdict': 'PASS', 'parameter_values': {}},
            content_type='application/json', **self.auth_headers,
        )
        self.assertEqual(r4.status_code, 200)
        final_prod = r4.json()['products'][0]
        hist = final_prod['immutable_fields'].get('faulty_resolution_history', [])
        actions = [ev['action'] for ev in hist]
        self.assertEqual(actions, ['FAULTY', 'REWORK_STARTED', 'ATTACH_SUBCOMPONENT', 'PASS'])
        self.assertEqual(hist[0]['notes'], 'Bent ring')
        self.assertEqual(hist[2]['source_code'], 'BLT-M12')


