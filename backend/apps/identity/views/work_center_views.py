"""Thin DRF Division and Work Center views delegating to WorkCenterFactory & WidgetRegistry."""
from django.http import JsonResponse
from rest_framework import status
from rest_framework.views import APIView

from backend.apps.identity.models import PipelineStage, ProductionUnit
from backend.masar_core.domain.enums import StageRole, WorkUnitCategory
from backend.masar_core.domain.production_unit import ProductionUnitDomain
from backend.masar_core.domain.widgets import WidgetRegistry
from backend.masar_core.domain.work_centers import WorkCenterFactory
from backend.masar_core.managers.file_manager import FileManager
from backend.masar_core.managers.user_manager import UserManager


def serialize_work_unit(stage, first_key: str = '') -> dict:
    domain_unit = WorkCenterFactory.from_model(
        stage,
        is_first_work_center=(not stage.is_division and stage.stage_key == first_key),
    )
    data = domain_unit.to_dict()
    if domain_unit.is_work_center:
        data['enabled_widgets'] = FileManager.merge_widgets_with_instructions_meta(stage, data['enabled_widgets'])
    return data


def _normalize_category(raw_cat: str, parent_key: str) -> str:
    val = str(raw_cat or '').strip().upper()
    if val == WorkUnitCategory.DIVISION:
        return WorkUnitCategory.DIVISION
    return WorkUnitCategory.WORK_CENTER


class PipelineStagesView(APIView):
    def get(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        stages = list(PipelineStage.objects.filter(production_unit=pu).order_by('sequence_num', 'id'))
        first_key = ProductionUnitDomain.get_first_work_center_key(pu, stages=stages)
        res = []
        for s in stages:
            d = serialize_work_unit(s, first_key=first_key)
            can_work = (not s.is_division) and UserManager.can_work_in_work_center(request, pu_id, s.stage_key)
            d['can_work'] = can_work
            if not s.is_division and not can_work:
                d['enabled_widgets'] = {}
            res.append(d)
        return JsonResponse({'stages': res, 'work_units': res, 'data': res})

    def post(self, request, pu_id):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)

        stage_key = str(request.data.get('stage_key', '')).strip().upper()
        name = str(request.data.get('name', '')).strip()
        if not stage_key or not name:
            return JsonResponse({'error': 'stage_key and name are required.'}, status=status.HTTP_400_BAD_REQUEST)
        if PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).exists():
            return JsonResponse({'error': f"Work unit '{stage_key}' already exists."}, status=status.HTTP_409_CONFLICT)

        parent_key = str(request.data.get('parent_stage_key', '')).strip().upper()
        cat = _normalize_category(request.data.get('unit_category', ''), parent_key)
        is_div = cat == WorkUnitCategory.DIVISION

        if is_div:
            role = StageRole.GENERAL
            parent_key = ''
            widgets = {}
            out_items, bom_inputs, source_stages, assigned_params, mutable_params, custom_fields = [], [], [], [], [], []
            out_code = out_name = ''
            allow_drop = None
        else:
            raw_role = str(request.data.get('stage_role', StageRole.GENERAL) or StageRole.GENERAL).strip().upper()
            role = raw_role if raw_role in StageRole.VALID else StageRole.GENERAL
            widgets = WidgetRegistry.normalize_map(request.data.get('enabled_widgets'), stage_key)
            out_items = list(request.data.get('output_items') or [])
            out_code = str(request.data.get('output_product_code') or '')
            out_name = str(request.data.get('output_product_name') or '')
            if out_items and (not out_code or not out_name):
                out_code = str(out_items[0].get('item_code', ''))
                out_name = str(out_items[0].get('name', ''))
            bom_inputs = list(request.data.get('bom_inputs') or [])
            source_stages = [str(k).strip().upper() for k in (request.data.get('source_stages') or []) if str(k).strip()]
            assigned_params = list(request.data.get('assigned_parameters') or [])
            mutable_params = list(request.data.get('mutable_parameters') or [])
            custom_fields = list(request.data.get('custom_fields') or [])
            allow_drop = request.data.get('allow_drop_faulty')

        stage = PipelineStage.objects.create(
            production_unit=pu,
            stage_key=stage_key,
            name=name,
            sequence_num=int(request.data.get('sequence_num', 0) or 0),
            description=str(request.data.get('description', '')),
            unit_category=cat,
            parent_stage_key=parent_key,
            stage_role=role,
            allow_drop_faulty=allow_drop,
            output_product_code=out_code,
            output_product_name=out_name,
            output_items=out_items,
            bom_inputs=bom_inputs,
            source_stages=source_stages,
            assigned_parameters=assigned_params,
            mutable_parameters=mutable_params,
            custom_fields=custom_fields,
            enabled_widgets=widgets,
        )
        first_key = ProductionUnitDomain.get_first_work_center_key(pu)
        return JsonResponse(serialize_work_unit(stage, first_key=first_key), status=status.HTTP_201_CREATED)


class PipelineStageDetailView(APIView):
    def get(self, request, pu_id, stage_id):
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, id=stage_id).first()
        if not stage:
            return JsonResponse({'error': 'Work unit not found'}, status=status.HTTP_404_NOT_FOUND)
        first_key = ProductionUnitDomain.get_first_work_center_key(stage.production_unit)
        return JsonResponse(serialize_work_unit(stage, first_key=first_key))

    def put(self, request, pu_id, stage_id):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, id=stage_id).first()
        if not stage:
            return JsonResponse({'error': 'Work unit not found'}, status=status.HTTP_404_NOT_FOUND)
        for field in ('name', 'description'):
            if field in request.data:
                setattr(stage, field, str(request.data[field]).strip() if field == 'name' else str(request.data[field]))
        if 'sequence_num' in request.data:
            stage.sequence_num = int(request.data['sequence_num'])
        if 'stage_role' in request.data and not stage.is_division:
            r = str(request.data['stage_role']).strip().upper()
            if r in StageRole.VALID:
                stage.stage_role = r
        stage.save()
        first_key = ProductionUnitDomain.get_first_work_center_key(stage.production_unit)
        return JsonResponse(serialize_work_unit(stage, first_key=first_key))

    def delete(self, request, pu_id, stage_id):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, id=stage_id).first()
        if stage:
            PipelineStage.objects.filter(production_unit_id=pu_id, parent_stage_key=stage.stage_key).delete()
            FileManager.delete_stage_instructions_pdf(stage, save_model=False)
            stage.delete()
        return JsonResponse({'message': 'Work unit deleted'})


class PipelineStageConfigView(APIView):
    def put(self, request, pu_id, stage_id):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, id=stage_id).first()
        if not stage:
            return JsonResponse({'error': 'Work unit not found'}, status=status.HTTP_404_NOT_FOUND)
        if stage.is_division:
            return JsonResponse({'error': 'Divisions cannot hold operational configuration.'}, status=status.HTTP_400_BAD_REQUEST)
        for list_field in ('output_items', 'bom_inputs', 'source_stages', 'assigned_parameters', 'mutable_parameters', 'custom_fields', 'intermediate_statuses'):
            if list_field in request.data and isinstance(request.data[list_field], list):
                setattr(stage, list_field, request.data[list_field])
        if 'output_product_code' in request.data:
            stage.output_product_code = str(request.data['output_product_code']).strip()
        if 'output_product_name' in request.data:
            stage.output_product_name = str(request.data['output_product_name']).strip()
        if 'enabled_widgets' in request.data and isinstance(request.data['enabled_widgets'], dict):
            normalized = WidgetRegistry.normalize_map(request.data['enabled_widgets'], stage.stage_key)
            stage.enabled_widgets = FileManager.merge_widgets_with_instructions_meta(stage, normalized)
        if 'allow_drop_faulty' in request.data:
            stage.allow_drop_faulty = request.data['allow_drop_faulty']
        if 'stage_role' in request.data:
            r = str(request.data['stage_role']).strip().upper()
            if r in StageRole.VALID:
                stage.stage_role = r
        stage.save()
        first_key = ProductionUnitDomain.get_first_work_center_key(stage.production_unit)
        return JsonResponse(serialize_work_unit(stage, first_key=first_key))


class WorkCentersView(APIView):
    def get(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        stages = list(
            PipelineStage.objects.filter(production_unit=pu, unit_category=WorkUnitCategory.WORK_CENTER)
            .order_by('sequence_num', 'id')
        )
        parent_filter = (request.query_params.get('parent_stage_key') or '').strip().upper()
        if parent_filter:
            stages = [s for s in stages if (s.parent_stage_key or '').upper() == parent_filter]
        first_key = ProductionUnitDomain.get_first_work_center_key(pu)
        from backend.apps.identity.models import StageFinishedProduct
        from backend.masar_core.domain.enums import ComponentStatus
        wip_counts = {}
        for row in StageFinishedProduct.objects.filter(
            production_unit=pu, status__in=(ComponentStatus.WIP, ComponentStatus.RESERVED)
        ).values_list('stage_key', flat=True):
            wip_counts[row] = wip_counts.get(row, 0) + 1
        res = []
        for s in stages:
            d = serialize_work_unit(s, first_key=first_key)
            d['wip_count'] = wip_counts.get(s.stage_key, 0)
            res.append(d)
        return JsonResponse({'work_centers': res, 'data': res})

    def post(self, request, pu_id):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        stage_key = str(request.data.get('stage_key', '')).strip().upper()
        name = str(request.data.get('name', '')).strip()
        if not stage_key or not name:
            return JsonResponse({'error': 'stage_key and name are required.'}, status=status.HTTP_400_BAD_REQUEST)
        parent_key = str(request.data.get('parent_stage_key', '')).strip().upper()
        raw_role = str(request.data.get('stage_role', StageRole.GENERAL) or StageRole.GENERAL).strip().upper()
        role = raw_role if raw_role in StageRole.VALID else StageRole.GENERAL
        stage = PipelineStage.objects.create(
            production_unit=pu,
            stage_key=stage_key,
            name=name,
            sequence_num=int(request.data.get('sequence_num', 0) or 0),
            description=str(request.data.get('description', '')),
            unit_category=WorkUnitCategory.WORK_CENTER,
            parent_stage_key=parent_key,
            stage_role=role,
            output_product_code=str(request.data.get('output_product_code') or ''),
            output_product_name=str(request.data.get('output_product_name') or ''),
            output_items=list(request.data.get('output_items') or []),
            bom_inputs=list(request.data.get('bom_inputs') or []),
            source_stages=list(request.data.get('source_stages') or []),
            assigned_parameters=list(request.data.get('assigned_parameters') or []),
            mutable_parameters=list(request.data.get('mutable_parameters') or []),
            enabled_widgets=WidgetRegistry.normalize_map(request.data.get('enabled_widgets'), stage_key),
        )
        first_key = ProductionUnitDomain.get_first_work_center_key(pu)
        return JsonResponse(serialize_work_unit(stage, first_key=first_key), status=status.HTTP_201_CREATED)


class WorkCenterDetailView(APIView):
    def get(self, request, pu_id, stage_key):
        stage = PipelineStage.objects.filter(
            production_unit_id=pu_id, stage_key=stage_key, unit_category=WorkUnitCategory.WORK_CENTER
        ).first()
        if not stage:
            return JsonResponse({'error': 'Work Center not found'}, status=status.HTTP_404_NOT_FOUND)
        first_key = ProductionUnitDomain.get_first_work_center_key(stage.production_unit)
        return JsonResponse(serialize_work_unit(stage, first_key=first_key))

    def put(self, request, pu_id, stage_key):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        stage = PipelineStage.objects.filter(
            production_unit_id=pu_id, stage_key=stage_key, unit_category=WorkUnitCategory.WORK_CENTER
        ).first()
        if not stage:
            return JsonResponse({'error': 'Work Center not found'}, status=status.HTTP_404_NOT_FOUND)
        for field in ('name', 'description', 'output_product_code', 'output_product_name'):
            if field in request.data:
                setattr(stage, field, str(request.data[field]))
        if 'sequence_num' in request.data:
            try:
                seq_val = int(request.data['sequence_num'])
                if seq_val > 0:
                    stage.sequence_num = seq_val
            except (ValueError, TypeError):
                pass
        if 'parent_stage_key' in request.data:
            new_parent = str(request.data['parent_stage_key'] or '').strip().upper()
            if new_parent:
                parent_obj = PipelineStage.objects.filter(
                    production_unit_id=pu_id, stage_key=new_parent
                ).first()
                if not parent_obj or not parent_obj.is_division:
                    return JsonResponse(
                        {'error': f"Parent Division '{new_parent}' does not exist."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
            stage.parent_stage_key = new_parent
        for list_field in ('output_items', 'bom_inputs', 'source_stages', 'assigned_parameters', 'mutable_parameters'):
            if list_field in request.data and isinstance(request.data[list_field], list):
                setattr(stage, list_field, request.data[list_field])
        if 'output_product_code' in request.data and 'output_items' not in request.data:
            ocode = str(request.data['output_product_code'] or '').strip()
            oname = str(request.data.get('output_product_name', stage.output_product_name) or ocode).strip()
            if ocode:
                existing_items = list(stage.output_items) if isinstance(stage.output_items, list) else []
                if existing_items and isinstance(existing_items[0], dict):
                    existing_items[0] = {**existing_items[0], 'item_code': ocode, 'name': oname or ocode}
                    stage.output_items = existing_items
                else:
                    stage.output_items = [{'item_code': ocode, 'name': oname or ocode, 'unit': 'PCS'}]
            else:
                stage.output_items = []
        if 'stage_role' in request.data:
            r = str(request.data['stage_role']).strip().upper()
            if r in StageRole.VALID:
                stage.stage_role = r
        stage.save()
        first_key = ProductionUnitDomain.get_first_work_center_key(stage.production_unit)
        return JsonResponse(serialize_work_unit(stage, first_key=first_key))

    def delete(self, request, pu_id, stage_key):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        if stage:
            FileManager.delete_stage_instructions_pdf(stage, save_model=False)
            stage.delete()
        return JsonResponse({'message': 'Work Center deleted'})
