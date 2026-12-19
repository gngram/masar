"""Integration and domain parity tests for Masar backend OOP & API contracts."""
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from backend.apps.identity.models import (
    MasterBomComponent,
    PipelineStage,
    ProductionUnit,
    StageFinishedProduct,
    TenantUser,
    TrackingParameter,
    UserRole,
)
from backend.masar_core.domain.component import TrackedComponent
from backend.masar_core.domain.enums import (
    ComponentStatus,
    InspectionStatus,
    StageRole,
    WorkUnitCategory,
)


def _make_auth_client(email: str, password: str) -> tuple[Client, str]:
    client = Client()
    res = client.post(
        '/api/v1/identity/login',
        {'email': email, 'password': password},
        content_type='application/json',
    )
    assert res.status_code == 200, f'Login failed for {email}: {res.status_code} {res.content}'
    token = res.json()['token']
    return client, f'Bearer {token}'


class ParityIntegrationTests(TestCase):
    def setUp(self):
        self.pu = ProductionUnit.objects.create(code='PU_PARITY', name='Parity Test PU')
        self.admin = TenantUser.objects.create(
            email='parity.admin@masar.test',
            full_name='Parity Admin',
            role='SERVER_SUPER_ADMIN',
            is_server_admin=True,
            is_active=True,
        )
        self.admin.set_password('Pass123!')
        self.admin.save()

        self.op1 = TenantUser.objects.create(
            email='op1@masar.test',
            full_name='Operator One',
            is_active=True,
        )
        self.op1.set_password('Pass123!')
        self.op1.save()

        self.op2 = TenantUser.objects.create(
            email='op2@masar.test',
            full_name='Operator Two',
            is_active=True,
        )
        self.op2.set_password('Pass123!')
        self.op2.save()

        self.bom_lot = MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='FAST-M3',
            component_name='M3 Fastener Lot',
            unit='PCS',
            is_traceable=False,
        )
        self.bom_sub = MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='SUB-MOD',
            component_name='Sub Module',
            unit='PCS',
            is_traceable=True,
        )
        self.bom_top = MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='TOP-ASSY',
            component_name='Top Assembly',
            unit='PCS',
            is_traceable=True,
        )
        self.param_note = TrackingParameter.objects.create(
            production_unit=self.pu,
            param_key='operator_note',
            name='Operator Note',
            data_type='TEXT',
            is_required=True,
        )

        self.wc_intake = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='WC_INTAKE',
            name='Intake Center',
            unit_category=WorkUnitCategory.WORK_CENTER,
            stage_role=StageRole.INTAKE,
            sequence_num=1,
            output_items=[{'item_code': 'FAST-M3', 'name': 'M3 Fastener Lot', 'is_traceable': False}],
        )
        self.wc_build = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='WC_BUILD',
            name='Build Center',
            unit_category=WorkUnitCategory.WORK_CENTER,
            stage_role=StageRole.BUILD,
            sequence_num=2,
            source_stages=['WC_INTAKE'],
            bom_inputs=[
                {
                    'component_id': 'FAST-M3',
                    'component_name': 'M3 Fastener Lot',
                    'source_stage_key': 'WC_INTAKE',
                    'quantity': 1,
                    'is_traceable': False,
                },
                {
                    'component_id': 'SUB-MOD',
                    'component_name': 'Sub Module',
                    'source_stage_key': 'WC_INTAKE',
                    'quantity': 1,
                    'is_traceable': True,
                },
            ],
            output_items=[{'item_code': 'TOP-ASSY', 'name': 'Top Assembly', 'is_traceable': True}],
            assigned_parameters=['operator_note'],
        )
        self.wc_final = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='WC_FINAL',
            name='Final Center',
            unit_category=WorkUnitCategory.WORK_CENTER,
            stage_role=StageRole.RELEASE,
            sequence_num=3,
            source_stages=['WC_BUILD'],
            bom_inputs=[
                {
                    'component_id': 'TOP-ASSY',
                    'component_name': 'Top Assembly',
                    'source_stage_key': 'WC_BUILD',
                    'quantity': 1,
                    'is_traceable': True,
                }
            ],
        )

        for u in (self.op1, self.op2):
            UserRole.objects.create(user=u, role='Operator:WC_BUILD', production_unit=self.pu)
            UserRole.objects.create(user=u, role='Operator:WC_INTAKE', production_unit=self.pu)
            UserRole.objects.create(user=u, role='Operator:WC_FINAL', production_unit=self.pu)

        self.admin_client, self.admin_auth = _make_auth_client('parity.admin@masar.test', 'Pass123!')
        self.op1_client, self.op1_auth = _make_auth_client('op1@masar.test', 'Pass123!')
        self.op2_client, self.op2_auth = _make_auth_client('op2@masar.test', 'Pass123!')

    def test_concurrent_wips_and_operator_ownership(self):
        url = f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_BUILD/wip-outputs'
        r1 = self.op1_client.post(
            url,
            {'product_code': 'TOP-ASSY'},
            content_type='application/json',
            HTTP_AUTHORIZATION=self.op1_auth,
        )
        r2 = self.op1_client.post(
            url,
            {'product_code': 'TOP-ASSY'},
            content_type='application/json',
            HTTP_AUTHORIZATION=self.op1_auth,
        )
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        d1, d2 = r1.json(), r2.json()
        self.assertEqual(d1['serial_number'], '')
        self.assertEqual(d1['uid'], '')
        self.assertEqual(d2['serial_number'], '')
        self.assertEqual(d2['uid'], '')
        self.assertNotEqual(d1['id'], d2['id'])

        listing = self.op1_client.get(url, HTTP_AUTHORIZATION=self.op1_auth)
        self.assertEqual(listing.status_code, 200)
        body = listing.json()
        self.assertIn('defined_outputs', body)
        self.assertEqual(body['defined_outputs'][0]['item_code'], 'TOP-ASSY')
        first_wip = body['wip_outputs'][0]
        self.assertIn('bom_requirements', first_wip)
        self.assertIn('missing_required_params', first_wip)
        self.assertIn('Operator Note', first_wip['missing_required_params'])

        wip_url = f'{url}/{d1["id"]}'
        r_put = self.op2_client.put(
            wip_url,
            {'parameter_values': {'operator_note': 'hijack'}},
            content_type='application/json',
            HTTP_AUTHORIZATION=self.op2_auth,
        )
        self.assertEqual(r_put.status_code, 403)
        r_del = self.op2_client.delete(wip_url, HTTP_AUTHORIZATION=self.op2_auth)
        self.assertEqual(r_del.status_code, 403)
        r_fin = self.op2_client.post(
            f'{wip_url}/finish',
            {},
            content_type='application/json',
            HTTP_AUTHORIZATION=self.op2_auth,
        )
        self.assertEqual(r_fin.status_code, 403)

    def test_tracked_component_state_guards_and_resolve_faulty(self):
        faulty = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_INTAKE',
            serial_number='SN-FAULTY-1',
            product_code='SUB-MOD',
            product_name='Sub Module',
            status=ComponentStatus.REJECTED,
            inspection_status=InspectionStatus.FAULTY,
            parameter_values={
                'physical_condition': 'Damaged',
                'test_status': 'FAIL',
                'inventory_status': 'Rejected',
            },
            immutable_fields={
                'physical_condition': 'Damaged',
                'test_status': 'FAIL',
                'inventory_status': 'Rejected',
            },
        )
        dropped = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_INTAKE',
            serial_number='SN-DROPPED-1',
            product_code='SUB-MOD',
            product_name='Sub Module',
            status=ComponentStatus.DROPPED,
            inspection_status=InspectionStatus.FAULTY,
        )
        consumed = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_INTAKE',
            serial_number='SN-CONSUMED-1',
            product_code='SUB-MOD',
            product_name='Sub Module',
            status=ComponentStatus.CONSUMED,
            inspection_status=InspectionStatus.OK,
        )

        tc_faulty = TrackedComponent.from_model(faulty)
        with self.assertRaises(ValueError):
            tc_faulty.reserve('op1', 'Operator One', 'WC_BUILD')

        r_res = self.op1_client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_BUILD/reserve/{faulty.id}',
            {},
            content_type='application/json',
            HTTP_AUTHORIZATION=self.op1_auth,
        )
        self.assertEqual(r_res.status_code, 409)

        tc_dropped = TrackedComponent.from_model(dropped)
        with self.assertRaises(ValueError):
            tc_dropped.release('op1', is_admin=True)
        r_rel_drop = self.op1_client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_BUILD/release/{dropped.id}',
            {},
            content_type='application/json',
            HTTP_AUTHORIZATION=self.op1_auth,
        )
        self.assertEqual(r_rel_drop.status_code, 409)

        tc_consumed = TrackedComponent.from_model(consumed)
        with self.assertRaises(ValueError):
            tc_consumed.release('op1', is_admin=True)
        r_rel_con = self.op1_client.post(
            f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_BUILD/release/{consumed.id}',
            {},
            content_type='application/json',
            HTTP_AUTHORIZATION=self.op1_auth,
        )
        self.assertEqual(r_rel_con.status_code, 409)

        tc_faulty.resolve_faulty('FIX', 'Repaired connector', 'Operator One')
        faulty.refresh_from_db()
        self.assertEqual(faulty.status, ComponentStatus.AVAILABLE)
        self.assertEqual(faulty.inspection_status, InspectionStatus.OK)
        self.assertEqual(faulty.parameter_values['physical_condition'], 'OK')
        self.assertEqual(faulty.parameter_values['test_status'], 'PASS')
        self.assertEqual(faulty.parameter_values['inventory_status'], 'OK')
        self.assertEqual(faulty.immutable_fields['physical_condition'], 'OK')
        self.assertEqual(faulty.immutable_fields['test_status'], 'PASS')
        self.assertEqual(faulty.immutable_fields['inventory_status'], 'OK')

    def test_shared_bulk_lot_hydration_and_passthrough_stage_history(self):
        lot = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_INTAKE',
            serial_number='LOT-M3-001',
            product_code='FAST-M3',
            product_name='M3 Fastener Lot',
            status=ComponentStatus.AVAILABLE,
            inspection_status=InspectionStatus.OK,
            immutable_fields={'is_traceable': False, 'quantity': '100', 'Quantity': '100'},
            parameter_values={'batch_lot': 'B-100'},
        )
        sub_a = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_BUILD',
            serial_number='SUB-A-01',
            product_code='SUB-MOD',
            product_name='Sub Module A',
            status=ComponentStatus.CONSUMED,
            bom_components=[
                {
                    'source_product_id': str(lot.id),
                    'item_code': 'FAST-M3',
                    'name': 'M3 Fastener Lot',
                    'serial_number': 'LOT-M3-001',
                    'source_stage_key': 'WC_INTAKE',
                    'quantity': '2',
                    'is_traceable': False,
                }
            ],
        )
        sub_b = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_BUILD',
            serial_number='SUB-B-01',
            product_code='SUB-MOD',
            product_name='Sub Module B',
            status=ComponentStatus.CONSUMED,
            bom_components=[
                {
                    'source_product_id': str(lot.id),
                    'item_code': 'FAST-M3',
                    'name': 'M3 Fastener Lot',
                    'serial_number': 'LOT-M3-001',
                    'source_stage_key': 'WC_INTAKE',
                    'quantity': '3',
                    'is_traceable': False,
                }
            ],
        )
        top = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_BUILD',
            serial_number='TOP-001',
            product_code='TOP-ASSY',
            product_name='Top Assembly',
            status=ComponentStatus.CONSUMED,
            bom_components=[
                {
                    'source_product_id': str(sub_a.id),
                    'item_code': 'SUB-MOD',
                    'name': 'Sub Module A',
                    'serial_number': 'SUB-A-01',
                    'source_stage_key': 'WC_BUILD',
                    'quantity': '1',
                },
                {
                    'source_product_id': str(sub_b.id),
                    'item_code': 'SUB-MOD',
                    'name': 'Sub Module B',
                    'serial_number': 'SUB-B-01',
                    'source_stage_key': 'WC_BUILD',
                    'quantity': '1',
                },
            ],
        )
        tree = TrackedComponent.build_bom_tree(self.pu.id, top)
        self.assertEqual(len(tree), 2)
        self.assertEqual(tree[0]['children'][0]['parameter_values'].get('batch_lot'), 'B-100')
        self.assertEqual(tree[1]['children'][0]['parameter_values'].get('batch_lot'), 'B-100')

        final_prod = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_FINAL',
            serial_number='TOP-001',
            product_code='TOP-ASSY',
            product_name='Top Assembly',
            status=ComponentStatus.AVAILABLE,
            parameter_values={'operator_note': 'Released'},
            bom_components=[
                {
                    'source_product_id': str(top.id),
                    'item_code': 'TOP-ASSY',
                    'name': 'Top Assembly',
                    'serial_number': 'TOP-001',
                    'source_stage_key': 'WC_BUILD',
                    'quantity': '1',
                }
            ],
        )
        res = self.op1_client.get(
            f'/api/v1/auth/production-units/{self.pu.id}/products/{final_prod.id}/bom',
            HTTP_AUTHORIZATION=self.op1_auth,
        )
        self.assertEqual(res.status_code, 200)
        history = res.json().get('stage_history') or []
        self.assertGreaterEqual(len(history), 2)
        stage_keys = [h.get('stage_key') for h in history]
        self.assertIn('WC_FINAL', stage_keys)
        self.assertIn('WC_BUILD', stage_keys)

    def test_instructions_metadata_and_customization_parity(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(DATA_DIR=Path(tmpdir)):
                pdf_bytes = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'
                up = self.admin_client.post(
                    f'/api/v1/settings/stages/{self.wc_build.id}/instructions-pdf',
                    {'file': SimpleUploadedFile('work_guide.pdf', pdf_bytes, content_type='application/pdf')},
                    HTTP_AUTHORIZATION=self.admin_auth,
                )
                self.assertEqual(up.status_code, 200, up.content)
                self.wc_build.refresh_from_db()
                self.wc_build.enabled_widgets = {
                    **(self.wc_build.enabled_widgets or {}),
                    'instructions_pdf': {'enabled': True, 'title': 'Guide'},
                }
                self.wc_build.instructions_pdf_updated_at = timezone.now()
                self.wc_build.save()

                meta = self.admin_client.get(
                    f'/api/v1/auth/production-units/{self.pu.id}/stages/WC_BUILD/instructions-pdf/slides',
                    HTTP_AUTHORIZATION=self.admin_auth,
                )
                self.assertEqual(meta.status_code, 200, meta.content)
                m = meta.json()
                self.assertEqual(m['pu_name'], self.pu.name)
                self.assertEqual(m['stage_name'], self.wc_build.name)
                self.assertGreater(m['size_bytes'], 0)
                self.assertIsInstance(m['slide_urls'], list)
                self.assertIn('data', m)
                self.assertIn('title', m)
                self.assertIn('filename', m)
                self.assertIn('slide_count', m)
                self.assertIn('slides', m)
                self.assertIn('pdf_url', m)

        # ?search= matches ?q=
        r_q = self.admin_client.get(
            f'/api/v1/settings/bom-components?pu_id={self.pu.id}&q=Fastener',
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        r_s = self.admin_client.get(
            f'/api/v1/settings/bom-components?pu_id={self.pu.id}&search=Fastener',
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(r_q.status_code, 200)
        self.assertEqual(r_s.status_code, 200)
        self.assertEqual(r_q.json()['data'], r_s.json()['data'])
        self.assertEqual(len(r_s.json()['data']), 1)

        # Changing source_stages without bom_inputs auto-prunes stale bom_inputs
        wc_extra = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='WC_ALT',
            name='Alt Source',
            unit_category=WorkUnitCategory.WORK_CENTER,
            stage_role=StageRole.INTAKE,
            sequence_num=4,
        )
        upd = self.admin_client.put(
            f'/api/v1/settings/stages/{self.wc_build.id}',
            {'source_stages': [wc_extra.stage_key]},
            content_type='application/json',
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(upd.status_code, 200, upd.content)
        self.wc_build.refresh_from_db()
        self.assertEqual(self.wc_build.bom_inputs, [])

    def test_edit_child_work_center_in_division_and_passthrough_validation(self):
        div_a = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='DIV_A',
            name='Division A',
            unit_category=WorkUnitCategory.DIVISION,
            sequence_num=10,
        )
        div_b = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='DIV_B',
            name='Division B',
            unit_category=WorkUnitCategory.DIVISION,
            sequence_num=11,
        )
        wc_maker = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='WC_MAKER',
            name='Sub Maker',
            unit_category=WorkUnitCategory.WORK_CENTER,
            parent_stage_key=div_a.stage_key,
            stage_role=StageRole.BUILD,
            sequence_num=1,
            output_items=[{'item_code': 'SUB-MOD', 'name': 'Sub Module', 'unit': 'PCS'}],
        )
        wc_pass = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='WC_PASS',
            name='Pass Through QA',
            unit_category=WorkUnitCategory.WORK_CENTER,
            parent_stage_key=div_a.stage_key,
            stage_role=StageRole.TEST,
            sequence_num=2,
            source_stages=[wc_maker.stage_key],
            bom_inputs=[{'source_stage_key': wc_maker.stage_key, 'item_code': 'SUB-MOD', 'name': 'Sub Module', 'quantity': 1}],
        )
        wc_child = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='WC_CHILD',
            name='Child Consumer',
            unit_category=WorkUnitCategory.WORK_CENTER,
            parent_stage_key=div_a.stage_key,
            stage_role=StageRole.PACKAGE,
            sequence_num=3,
            source_stages=[wc_pass.stage_key],
            bom_inputs=[{'source_stage_key': wc_pass.stage_key, 'item_code': 'SUB-MOD', 'name': 'Sub Module', 'quantity': 1}],
        )

        # Edit child Work Center inside Division via /settings/stages/<id> with manufactured sub-assembly through pass-through source
        res = self.admin_client.put(
            f'/api/v1/settings/stages/{wc_child.id}',
            {
                'name': 'Child Consumer Updated',
                'parent_stage_key': div_a.stage_key,
                'source_stages': [wc_pass.stage_key],
                'bom_inputs': [{'source_stage_key': wc_pass.stage_key, 'item_code': 'SUB-MOD', 'name': 'Sub Module', 'quantity': 1}],
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(res.status_code, 200, res.content)
        wc_child.refresh_from_db()
        self.assertEqual(wc_child.name, 'Child Consumer Updated')

        # Edit child Work Center via /work-centers/<stage_key> updating sequence_num, parent_stage_key, and output_product_code
        res2 = self.admin_client.put(
            f'/api/v1/auth/production-units/{self.pu.id}/work-centers/{wc_child.stage_key}',
            {
                'name': 'Child Moved',
                'sequence_num': 5,
                'parent_stage_key': div_b.stage_key,
                'output_product_code': 'TOP-ASSY',
                'output_product_name': 'Top Assembly',
            },
            content_type='application/json',
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(res2.status_code, 200, res2.content)
        wc_child.refresh_from_db()
        self.assertEqual(wc_child.name, 'Child Moved')
        self.assertEqual(wc_child.sequence_num, 5)
        self.assertEqual(wc_child.parent_stage_key, div_b.stage_key)
        self.assertEqual(wc_child.output_product_code, 'TOP-ASSY')
        self.assertEqual(wc_child.output_items[0]['item_code'], 'TOP-ASSY')
        self.assertEqual(wc_child.output_items[0]['name'], 'Top Assembly')
