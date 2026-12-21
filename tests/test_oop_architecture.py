"""OOP Architecture verification suite for Masar.

Verifies:
1. Strict 1:1 class parity between backend (`masar_core/`) and frontend (`web/js/`).
2. All 8 WorkCenter subclasses, Division, and WorkCenterFactory.
3. All 6 ParameterType subclasses, ParameterTypeRegistry, and Parameter.
4. All 4 Widget subclasses and WidgetRegistry.
5. BomComponent and TrackedComponent lifecycle (reserve, release, consume, drop_faulty, resolve_faulty, BoM tree).
6. StockStatus, ProcurementStatus, and ProductionStatus aggregators.
7. DatabaseManager, UserManager, and FileManager.
8. HttpServer and HttpsServer configuration & validation.
"""
import ast
import glob
import re
from pathlib import Path

from django.conf import settings
from django.test import TestCase

from backend.apps.identity.models import (
    MasterBomComponent,
    PipelineStage,
    ProductionUnit,
    StageFinishedProduct,
    TenantUser,
    TrackingParameter,
)
from backend.masar_core.domain import (
    AutoTagGeneratorWidget,
    BomComponent,
    BooleanParameterType,
    BuildWorkCenter,
    ComponentStatus,
    Division,
    GeneralWorkCenter,
    IncomingInspectionWorkCenter,
    InspectionStatus,
    InstructionsPdfWidget,
    IntakeWorkCenter,
    NumericParameterType,
    PackageWorkCenter,
    Parameter,
    ParameterDataType,
    ParameterTypeRegistry,
    PdfParameterType,
    ProcurementStatus,
    ProductionStatus,
    ProductionUnitDomain,
    RadioParameterType,
    ReleaseWorkCenter,
    SelectParameterType,
    StageRole,
    StockStatus,
    StoreWorkCenter,
    TagPrinterWidget,
    TagScannerWidget,
    TestWorkCenter,
    TextParameterType,
    TrackedComponent,
    WidgetRegistry,
    WorkCenterFactory,
    WorkUnitCategory,
)
from backend.masar_core.managers import DatabaseManager, FileManager, UserManager
from backend.masar_core.server import HttpServer, HttpsServer


class OopArchitectureParityTests(TestCase):
    """Enforces 1:1 Backend <-> Frontend OOP class parity."""

    def test_backend_frontend_class_parity(self):
        base = Path(settings.BASE_DIR)

        py_classes: set[str] = set()
        for py_path in glob.glob(str(base / 'backend' / 'masar_core' / '**' / '*.py'), recursive=True):
            tree = ast.parse(Path(py_path).read_text(encoding='utf-8'))
            for node in tree.body:
                if isinstance(node, ast.ClassDef) and not node.name.startswith('_'):
                    py_classes.add(node.name)

        js_classes: set[str] = set()
        for js_path in glob.glob(str(base / 'frontend' / 'js' / '**' / '*.js'), recursive=True):
            text = Path(js_path).read_text(encoding='utf-8')
            js_classes.update(re.findall(r'export\s+class\s+(\w+)', text))

        # Intentional name aliases for infrastructure classes only:
        infra_map = {
            'ProductionUnitDomain': 'ProductionUnit',
            'DatabaseManager': 'StateStore',
            'PuDbContext': 'StateStore',
            'BaseServer': 'ServerClient',
            'HttpServer': 'ServerClient',
            'HttpsServer': 'ServerClient',
        }
        expected_in_js = {infra_map.get(c, c) for c in py_classes}
        missing_in_js = sorted(expected_in_js - js_classes)
        self.assertEqual(missing_in_js, [], f'Backend OOP classes missing 1:1 ES6 mirror: {missing_in_js}')

    def test_all_js_relative_imports_use_js_extension_and_resolve(self):
        base = Path(settings.BASE_DIR)
        import_re = re.compile(r"""(?:import|export)\s+(?:[\s\S]*?\s+from\s+)?['"](\.{1,2}/[^'"]+)['"]""")
        for js_path in sorted(glob.glob(str(base / 'frontend' / 'js' / '**' / '*.js'), recursive=True)):
            src = Path(js_path).read_text(encoding='utf-8')
            stripped = re.sub(r'/\*[\s\S]*?\*/', '', src)
            stripped = re.sub(r'(^|[^:])//.*', r'\1', stripped, flags=re.M)
            for spec in import_re.findall(stripped):
                self.assertTrue(spec.endswith('.js'), f'{js_path}: missing .js extension on {spec}')
                target = (Path(js_path).parent / spec).resolve()
                self.assertTrue(target.is_file(), f'{js_path}: unresolved import {spec}')


class OopDomainClassesTests(TestCase):
    def setUp(self):
        self.pu = ProductionUnit.objects.create(code='PU_OOP', name='OOP Test Line')

    def test_work_center_factory_and_all_8_subtypes(self):
        div_model = PipelineStage.objects.create(
            production_unit=self.pu,
            stage_key='DIV_A',
            name='Division A',
            unit_category=WorkUnitCategory.DIVISION,
        )
        div = WorkCenterFactory.from_model(div_model)
        self.assertIsInstance(div, Division)
        self.assertTrue(div.is_division)
        self.assertFalse(div.is_work_center)

        role_to_cls = {
            StageRole.GENERAL: GeneralWorkCenter,
            StageRole.INTAKE: IntakeWorkCenter,
            StageRole.INCOMING_INSPECTION: IncomingInspectionWorkCenter,
            StageRole.STORE: StoreWorkCenter,
            StageRole.BUILD: BuildWorkCenter,
            StageRole.TEST: TestWorkCenter,
            StageRole.PACKAGE: PackageWorkCenter,
            StageRole.RELEASE: ReleaseWorkCenter,
        }
        for idx, (role, expected_cls) in enumerate(role_to_cls.items(), start=1):
            st = PipelineStage.objects.create(
                production_unit=self.pu,
                stage_key=f'WC_{idx}',
                name=f'Work Center {role}',
                sequence_num=idx,
                unit_category=WorkUnitCategory.WORK_CENTER,
                stage_role=role,
            )
            wc = WorkCenterFactory.from_model(st, is_first_work_center=(idx == 1))
            self.assertIsInstance(wc, expected_cls)
            self.assertEqual(wc.stage_role, role)
            self.assertTrue(wc.is_work_center)
            self.assertEqual(wc.is_first_work_center, idx == 1)
            self.assertIn('stage_role', wc.to_dict())

    def test_parameter_types_and_registry(self):
        expected = {
            ParameterDataType.NUMERIC: NumericParameterType,
            ParameterDataType.TEXT: TextParameterType,
            ParameterDataType.BOOLEAN: BooleanParameterType,
            ParameterDataType.SELECT: SelectParameterType,
            ParameterDataType.RADIO: RadioParameterType,
            ParameterDataType.PDF: PdfParameterType,
        }
        for key, cls in expected.items():
            pt = ParameterTypeRegistry.get(key)
            self.assertIsInstance(pt, cls)
            self.assertEqual(pt.type_key, key)

        param_model = TrackingParameter.objects.create(
            production_unit=self.pu,
            param_key='voltage_v',
            param_type='COMPONENT_PROPERTY',
            name='Voltage',
            data_type=ParameterDataType.NUMERIC,
            unit='V',
            is_required=True,
        )
        p = Parameter.from_model(param_model)
        ok, err = p.validate_value('12.5')
        self.assertTrue(ok)
        self.assertEqual(err, '')
        bad_ok, bad_err = p.validate_value('not-a-number')
        self.assertFalse(bad_ok)
        self.assertTrue(bool(bad_err))
        self.assertEqual(p.to_dict()['param_key'], 'voltage_v')

    def test_widgets_and_registry(self):
        expected = [
            ('auto_tag_generator', AutoTagGeneratorWidget),
            ('tag_scanner', TagScannerWidget),
            ('tag_printer', TagPrinterWidget),
            ('instructions_pdf', InstructionsPdfWidget),
        ]
        default_map = WidgetRegistry.default_map('WC_X')
        for key, cls in expected:
            self.assertIn(key, default_map)
            w = WidgetRegistry.create(key)
            self.assertIsInstance(w, cls)
            self.assertEqual(w.widget_key, key)

    def test_bom_and_tracked_component_lifecycle(self):
        bom_model = MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='OPT-01',
            component_name='Optical Core',
            is_traceable=True,
        )
        bom = BomComponent.from_model(bom_model)
        self.assertIsNone(bom.to_dict()['tracked_fields'])

        bulk_model = MasterBomComponent.objects.create(
            production_unit=self.pu,
            component_id='SCR-M3',
            component_name='M3 Screw',
            is_traceable=False,
        )
        bulk = BomComponent.from_model(bulk_model)
        self.assertEqual(bulk.to_dict()['tracked_fields'], ['batch_lot', 'po_number', 'quantity'])

        child_model = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_1',
            serial_number='OPT-01-SN1',
            product_code='OPT-01',
            product_name='Optical Core',
            status=ComponentStatus.AVAILABLE,
            inspection_status=InspectionStatus.OK,
            immutable_fields={'is_traceable': True, 'quantity': '1'},
        )
        parent_model = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_2',
            serial_number='ASM-01-SN1',
            product_code='ASM-01',
            product_name='Assembly',
            status=ComponentStatus.AVAILABLE,
            inspection_status=InspectionStatus.OK,
            bom_components=[{
                'source_product_id': str(child_model.id),
                'item_code': 'OPT-01',
                'name': 'Optical Core',
                'serial_number': 'OPT-01-SN1',
                'source_stage_key': 'WC_1',
                'quantity': '1',
                'is_traceable': True,
            }],
        )

        child_tc = TrackedComponent.from_model(child_model)
        child_tc.reserve('op@masar.local', 'Op', 'WC_2')
        self.assertEqual(child_model.status, ComponentStatus.RESERVED)

        child_tc.release('op@masar.local')
        self.assertEqual(child_model.status, ComponentStatus.AVAILABLE)

        child_tc.consume_into(parent_model, 'WC_2')
        self.assertEqual(child_model.status, ComponentStatus.CONSUMED)

        tree = TrackedComponent.build_bom_tree(self.pu.id, parent_model)
        self.assertEqual(len(tree), 1)
        self.assertEqual(tree[0]['uid'], 'OPT-01-SN1')

        faulty_model = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='WC_1',
            serial_number='OPT-01-BAD',
            product_code='OPT-01',
            product_name='Optical Core',
            status=ComponentStatus.REJECTED,
            inspection_status=InspectionStatus.FAULTY,
        )
        ftc = TrackedComponent.from_model(faulty_model)
        ftc.resolve_faulty('FIX', 'Reworked', 'Tech')
        self.assertEqual(faulty_model.status, ComponentStatus.AVAILABLE)
        self.assertEqual(faulty_model.inspection_status, InspectionStatus.OK)
        ftc.drop_faulty('Unrecoverable', 'Tech', 'WC_1')
        self.assertEqual(faulty_model.status, ComponentStatus.DROPPED)

    def test_status_classes_and_managers(self):
        self.assertIn('total_items', StockStatus(self.pu.id).to_dict())
        self.assertIn('total_orders', ProcurementStatus(self.pu.id).to_dict())
        self.assertIn('stage_products_total', ProductionStatus(self.pu.id).to_dict())

        healthy, db_msg = DatabaseManager.check_health()
        self.assertTrue(healthy)
        self.assertEqual(db_msg, 'ok')
        self.assertIn('production_units', DatabaseManager.table_counts())
        self.assertGreaterEqual(ProductionUnitDomain.provision_from_template(self.pu), 1)

        admin, created = UserManager.ensure_default_admin(email='oop.admin@masar.local', password='StrongPassword1!')
        self.assertIsNotNone(admin)
        self.assertTrue(TenantUser.objects.filter(id=admin.id, is_server_admin=True).exists())
        if created:
            payload, err, code = UserManager.authenticate('oop.admin@masar.local', 'StrongPassword1!')
            self.assertEqual(code, 200)
            self.assertIsNone(err)
            self.assertTrue(payload['is_server_admin'])

        validated, errors = FileManager.validate_bom_components_csv(
            ['component_id', 'component_name', 'is_traceable', 'category'],
            [(2, {'component_id': 'C-1', 'component_name': 'Comp One', 'is_traceable': 'true', 'category': 'Optics'})],
        )
        self.assertEqual(errors, [])
        self.assertEqual(len(validated), 1)
        self.assertEqual(FileManager.sanitize_pdf_filename('../evil name?.pdf'), 'evil name_.pdf')

    def test_http_and_https_server_classes(self):
        http_srv = HttpServer(host='127.0.0.1', port=8000)
        self.assertEqual(http_srv.describe()['protocol'], 'http')
        self.assertEqual(http_srv.describe()['port'], 8000)

        with self.assertRaises(ValueError):
            HttpServer(host='127.0.0.1', port=0)

        https_srv = HttpsServer(host='127.0.0.1', port=8443, cert_file='/nonexistent/cert.pem', key_file='/nonexistent/key.pem')
        self.assertEqual(https_srv.describe()['protocol'], 'https')
        with self.assertRaises(FileNotFoundError):
            https_srv.build_ssl_context()

    def test_domain_services_and_reverse_traceability(self):
        from backend.masar_core.services import (
            ComponentFlowService,
            StageConfigService,
            WipService,
        )

        # StageConfigService direct call (no HTTP)
        bom_payload, bom_code = StageConfigService.create_bom_component(
            self.pu,
            {
                'component_id': 'LOT-SCR-M2',
                'component_name': 'M2 Screw Lot',
                'is_traceable': False,
            },
        )
        self.assertEqual(bom_code, 201)
        self.assertEqual(bom_payload['data']['component_id'], 'LOT-SCR-M2')

        st_in_p, st_in_c = StageConfigService.create_stage(
            self.pu,
            {
                'stage_key': 'SVC_IN',
                'name': 'Service Intake',
                'unit_category': WorkUnitCategory.WORK_CENTER,
                'stage_role': StageRole.INTAKE,
            },
        )
        self.assertEqual(st_in_c, 201)
        st_out_p, st_out_c = StageConfigService.create_stage(
            self.pu,
            {
                'stage_key': 'SVC_OUT',
                'name': 'Service Build',
                'unit_category': WorkUnitCategory.WORK_CENTER,
                'stage_role': StageRole.BUILD,
                'source_stages': ['SVC_IN'],
                'output_items': [{'item_code': 'UNIT-A', 'name': 'Unit A', 'is_traceable': True}],
            },
        )
        self.assertEqual(st_out_c, 201)
        self.assertEqual(st_in_p['data']['stage_key'], 'SVC_IN')
        self.assertEqual(st_out_p['data']['stage_key'], 'SVC_OUT')

        # WipService direct call (no HTTP)
        wip_payload, wip_code = WipService.start_wip(
            self.pu.id, 'SVC_OUT', {'product_code': 'UNIT-A'}, 'svc-op', 'Svc Operator'
        )
        self.assertEqual(wip_code, 201)
        self.assertEqual(wip_payload['serial_number'], '')
        list_payload, list_code = WipService.list_wips(self.pu.id, 'SVC_OUT', 'svc-op')
        self.assertEqual(list_code, 200)
        self.assertEqual(list_payload['count'], 1)
        del_payload, del_code = WipService.cancel_wip(self.pu.id, 'SVC_OUT', wip_payload['id'], 'svc-op')
        self.assertEqual(del_code, 200)
        self.assertTrue(del_payload['success'])

        # TrackedComponent.find_where_used for traceable unit and shared bulk lot
        bulk_lot = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='SVC_IN',
            serial_number='BATCH-SCR-01',
            product_code='LOT-SCR-M2',
            product_name='M2 Screw Lot',
            status=ComponentStatus.AVAILABLE,
            immutable_fields={'is_traceable': False, 'quantity': '50', 'Quantity': '50'},
        )
        tr_child = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='SVC_IN',
            serial_number='TR-CHILD-01',
            product_code='OPT-99',
            product_name='Optical Sensor',
            status=ComponentStatus.CONSUMED,
        )
        parent_1 = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='SVC_OUT',
            serial_number='PARENT-01',
            product_code='UNIT-A',
            product_name='Unit A',
            status=ComponentStatus.AVAILABLE,
            bom_components=[
                {'source_product_id': str(bulk_lot.id), 'quantity': '4', 'is_traceable': False},
                {'source_product_id': str(tr_child.id), 'quantity': '1', 'is_traceable': True},
            ],
        )
        parent_2 = StageFinishedProduct.objects.create(
            production_unit=self.pu,
            stage_key='SVC_OUT',
            serial_number='PARENT-02',
            product_code='UNIT-A',
            product_name='Unit A',
            status=ComponentStatus.AVAILABLE,
            bom_components=[
                {'source_product_id': str(bulk_lot.id), 'quantity': '6', 'is_traceable': False},
            ],
        )
        tr_child.consumed_by_product_id = parent_1.id
        tr_child.save(update_fields=['consumed_by_product_id'])

        lot_users = TrackedComponent.find_where_used(self.pu.id, bulk_lot.id)
        self.assertEqual({u['id'] for u in lot_users}, {str(parent_1.id), str(parent_2.id)})
        tr_users = TrackedComponent.find_where_used(self.pu.id, tr_child.id)
        self.assertEqual([u['id'] for u in tr_users], [str(parent_1.id)])

        # ComponentFlowService.get_product_bom_chain exposes where_used
        bom_chain, chain_code = ComponentFlowService.get_product_bom_chain(self.pu.id, bulk_lot.id)
        self.assertEqual(chain_code, 200)
        self.assertEqual(len(bom_chain['where_used']), 2)

    def test_frontend_nav_rename_and_gui_inheritance(self):
        base = Path(settings.BASE_DIR) / 'frontend' / 'js'
        self.assertTrue((base / 'gui' / 'AppHeaderNav.js').is_file())
        self.assertFalse((base / 'gui' / 'SidebarNav.js').exists())

        sidebar_refs = []
        for js_path in sorted(base.rglob('*.js')):
            if 'SidebarNav' in js_path.read_text(encoding='utf-8'):
                sidebar_refs.append(str(js_path))
        self.assertEqual(sidebar_refs, [], f'Unexpected leftover SidebarNav references: {sidebar_refs}')

        expected_gui_subclasses = [
            'AppHeaderNav',
            'AdminPortalView',
            'TeamManagementView',
            'OperatorWorkspaceView',
            'CameraScannerModal',
            'ComponentInspectorModal',
            'CsvImportModal',
            'FaultyDispositionModals',
            'RecordOutputModal',
            'ReserveComponentsModal',
            'CompleteProcessingModal',
            'WipAssemblyModal',
        ]
        for cls_name in expected_gui_subclasses:
            js_file = base / 'gui' / f'{cls_name}.js'
            self.assertTrue(js_file.is_file(), f'Missing {js_file}')
            src = js_file.read_text(encoding='utf-8')
            self.assertRegex(
                src,
                rf'export\s+class\s+{cls_name}\s+extends\s+GuiComponent\b',
                f'{cls_name} must extend GuiComponent',
            )
        res_svc_js = base / 'services' / 'ReservationService.js'
        self.assertTrue(res_svc_js.is_file(), f'Missing {res_svc_js}')
        self.assertIn('export class ReservationService', res_svc_js.read_text(encoding='utf-8'))
