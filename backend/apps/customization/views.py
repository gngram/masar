"""Thin DRF customization views delegating to StageConfigService.

Zero legacy aliases; zero PU-specific branching.
"""
from django.http import FileResponse, JsonResponse
from rest_framework.views import APIView

from backend.apps.identity.models import PipelineStage, ProductionUnit
from backend.masar_core.domain.enums import StageRole
from backend.masar_core.domain.parameter import ParameterTypeRegistry
from backend.masar_core.domain.production_unit import ProductionUnitDomain
from backend.masar_core.domain.widgets import WidgetRegistry
from backend.masar_core.managers.database_manager import DatabaseManager
from backend.masar_core.managers.file_manager import FileManager
from backend.masar_core.managers.user_manager import UserManager
from backend.masar_core.services.stage_config_service import StageConfigService


def api_response(success=True, data=None, error=None, status_code=200):
    return JsonResponse(
        {'success': success, 'data': data, 'error': error},
        status=status_code,
    )


def _resolve_pu(request, required=False):
    raw = (
        request.query_params.get('pu_id')
        or (request.data.get('pu_id') if isinstance(request.data, dict) else None)
    )
    if raw:
        pu = ProductionUnit.objects.filter(id=raw).first()
        if not pu and required:
            return None, api_response(False, error='Production unit not found', status_code=404)
        return pu, None
    pu = ProductionUnit.objects.order_by('code').first()
    if not pu and required:
        return None, api_response(False, error='No production unit exists', status_code=404)
    return pu, None


def _require_admin(request, pu_id=None):
    if not UserManager.is_admin(request, pu_id):
        return api_response(False, error='Administrator privileges required.', status_code=403)
    return None


class SettingsView(APIView):
    def get(self, request):
        counts = DatabaseManager.table_counts()
        healthy, db_status = DatabaseManager.check_health()
        return api_response(data={
            'service': 'masar-customization',
            'auth_mode': 'Local bcrypt database',
            'database': db_status,
            'healthy': healthy,
            'counts': counts,
            'master_bom_components_count': counts.get('bom_components', 0),
            'component_properties_count': counts.get('parameters', 0),
            'supported_parameter_types': [t.to_dict() for t in ParameterTypeRegistry.all()],
            'supported_widgets': [w().to_dict() for w in WidgetRegistry.all_classes()],
            'supported_work_center_roles': [
                {'role': r[0], 'label': r[1]} for r in StageRole.CHOICES
            ],
        })


class MasterBomComponentListView(APIView):
    def get(self, request):
        pu, _ = _resolve_pu(request)
        payload, code = StageConfigService.list_bom_components(
            pu=pu,
            is_traceable=request.query_params.get('is_traceable') or '',
            query=request.query_params.get('q') or request.query_params.get('search') or '',
        )
        return JsonResponse(payload, status=code)

    def post(self, request):
        pu, err = _resolve_pu(request, required=True)
        if err:
            return err
        deny = _require_admin(request, pu.id)
        if deny:
            return deny
        payload, code = StageConfigService.create_bom_component(pu, request.data)
        return JsonResponse(payload, status=code)


class MasterBomComponentDetailView(APIView):
    def get(self, request, component_id):
        pu, _ = _resolve_pu(request)
        payload, code = StageConfigService.get_bom_component(pu, component_id)
        return JsonResponse(payload, status=code)

    def put(self, request, component_id):
        pu, err = _resolve_pu(request, required=True)
        if err:
            return err
        deny = _require_admin(request, pu.id)
        if deny:
            return deny
        payload, code = StageConfigService.update_bom_component(pu, component_id, request.data)
        return JsonResponse(payload, status=code)

    def delete(self, request, component_id):
        pu, err = _resolve_pu(request, required=True)
        if err:
            return err
        deny = _require_admin(request, pu.id)
        if deny:
            return deny
        payload, code = StageConfigService.delete_bom_component(pu, component_id)
        return JsonResponse(payload, status=code)


class MasterBomComponentCsvImportView(APIView):
    def post(self, request):
        pu, err = _resolve_pu(request, required=True)
        if err:
            return err
        deny = _require_admin(request, pu.id)
        if deny:
            return deny
        actor_id, _ = UserManager.get_actor(request)
        payload, code = StageConfigService.import_bom_csv(pu, request, actor_id)
        return JsonResponse(payload, status=code)


class ComponentPropertyDefinitionListView(APIView):
    def get(self, request):
        pu, _ = _resolve_pu(request)
        payload, code = StageConfigService.list_properties(pu=pu)
        return JsonResponse(payload, status=code)

    def post(self, request):
        pu, err = _resolve_pu(request, required=True)
        if err:
            return err
        deny = _require_admin(request, pu.id)
        if deny:
            return deny
        payload, code = StageConfigService.create_property(pu, request.data)
        return JsonResponse(payload, status=code)


class ComponentPropertyDefinitionDetailView(APIView):
    def get(self, request, property_key):
        pu, _ = _resolve_pu(request)
        payload, code = StageConfigService.get_property(pu, property_key)
        return JsonResponse(payload, status=code)

    def put(self, request, property_key):
        pu, err = _resolve_pu(request, required=True)
        if err:
            return err
        deny = _require_admin(request, pu.id)
        if deny:
            return deny
        payload, code = StageConfigService.update_property(pu, property_key, request.data)
        return JsonResponse(payload, status=code)

    def delete(self, request, property_key):
        pu, err = _resolve_pu(request, required=True)
        if err:
            return err
        deny = _require_admin(request, pu.id)
        if deny:
            return deny
        payload, code = StageConfigService.delete_property(pu, property_key)
        return JsonResponse(payload, status=code)


class ComponentPropertyCsvImportView(APIView):
    def post(self, request):
        pu, err = _resolve_pu(request, required=True)
        if err:
            return err
        deny = _require_admin(request, pu.id)
        if deny:
            return deny
        actor_id, _ = UserManager.get_actor(request)
        payload, code = StageConfigService.import_properties_csv(pu, request, actor_id)
        return JsonResponse(payload, status=code)


class StageCustomizationListView(APIView):
    def get(self, request):
        pu, _ = _resolve_pu(request)
        payload, code = StageConfigService.list_stages(pu=pu)
        return JsonResponse(payload, status=code)

    def post(self, request):
        pu, err = _resolve_pu(request, required=True)
        if err:
            return err
        deny = _require_admin(request, pu.id)
        if deny:
            return deny
        payload, code = StageConfigService.create_stage(pu, request.data)
        return JsonResponse(payload, status=code)


class StageCustomizationDetailView(APIView):
    def get(self, request, stage_id):
        payload, code = StageConfigService.get_stage(stage_id)
        return JsonResponse(payload, status=code)

    def put(self, request, stage_id):
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(False, error='Work unit not found.', status_code=404)
        deny = _require_admin(request, stage.production_unit_id)
        if deny:
            return deny
        payload, code = StageConfigService.update_stage(stage, request.data)
        return JsonResponse(payload, status=code)

    def delete(self, request, stage_id):
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(False, error='Work unit not found.', status_code=404)
        deny = _require_admin(request, stage.production_unit_id)
        if deny:
            return deny
        payload, code = StageConfigService.delete_stage(stage)
        return JsonResponse(payload, status=code)


class StageReorderView(APIView):
    def post(self, request):
        pu, err = _resolve_pu(request, required=True)
        if err:
            return err
        deny = _require_admin(request, pu.id)
        if deny:
            return deny
        payload, code = StageConfigService.reorder_stages(pu, request.data)
        return JsonResponse(payload, status=code)


class StageInstructionsPdfView(APIView):
    def get(self, request, stage_id):
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(False, error='Work Center not found.', status_code=404)
        pdf_path = FileManager.resolve_stage_pdf_abspath(stage)
        if not pdf_path or not pdf_path.is_file():
            return api_response(False, error='No instructions PDF uploaded.', status_code=404)
        resp = FileResponse(open(pdf_path, 'rb'), content_type='application/pdf')
        resp['Content-Disposition'] = f'inline; filename="{stage.instructions_pdf_name or "instructions.pdf"}"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-store'
        return resp

    def post(self, request, stage_id):
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(False, error='Work Center not found.', status_code=404)
        deny = _require_admin(request, stage.production_unit_id)
        if deny:
            return deny
        uploaded = request.FILES.get('file') or request.FILES.get('pdf')
        title = request.data.get('title')
        enable = request.data.get('enable')
        enable_bool = None if enable is None else str(enable).lower() in ('true', '1', 'yes')
        _, actor_name = UserManager.get_actor(request)
        try:
            FileManager.save_stage_instructions_pdf(stage, uploaded, actor=actor_name, title=title, enable=enable_bool)
        except ValueError as exc:
            return api_response(False, error=str(exc), status_code=400)
        UserManager.log_audit(actor_name, 'STAGE_INSTRUCTIONS_PDF_UPLOADED', 'PipelineStage', str(stage.id), stage.production_unit_id, {'stage_key': stage.stage_key})
        first_key = ProductionUnitDomain.get_first_work_center_key(stage.production_unit)
        return api_response(data=StageConfigService.serialize_stage(stage, first_key=first_key))

    def delete(self, request, stage_id):
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(False, error='Work Center not found.', status_code=404)
        deny = _require_admin(request, stage.production_unit_id)
        if deny:
            return deny
        FileManager.delete_stage_instructions_pdf(stage, save_model=True)
        UserManager.log_audit(UserManager.get_actor(request)[1], 'STAGE_INSTRUCTIONS_PDF_DELETED', 'PipelineStage', str(stage.id), stage.production_unit_id, {'stage_key': stage.stage_key})
        first_key = ProductionUnitDomain.get_first_work_center_key(stage.production_unit)
        return api_response(data=StageConfigService.serialize_stage(stage, first_key=first_key))
