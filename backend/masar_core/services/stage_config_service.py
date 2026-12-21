"""StageConfigService — BoM catalog, parameters, and work unit customization service.

Mirrored 1:1 by frontend/js/services/StageConfigService.js.
All methods return `(payload_dict, http_status_int)` so DRF views remain thin.
"""
import re


from backend.apps.identity.models import (
    ComponentPdfAttachment,
    MasterBomComponent,
    PipelineStage,
    StageFinishedProduct,
    TrackingParameter,
)
from backend.masar_core.domain.component import BomComponent
from backend.masar_core.domain.enums import (
    AuditAction,
    ParameterDataType,
    StageRole,
    WorkUnitCategory,
)
from backend.masar_core.domain.parameter import Parameter, ParameterTypeRegistry
from backend.masar_core.domain.production_unit import ProductionUnitDomain
from backend.masar_core.domain.widgets import WidgetRegistry
from backend.masar_core.domain.work_centers import WorkCenterFactory
from backend.masar_core.managers.database_manager import DatabaseManager
from backend.masar_core.managers.file_manager import FileManager
from backend.masar_core.managers.user_manager import UserManager

_PARAM_KEY_RE = re.compile(r'^[a-z][a-z0-9_]*$')


class StageConfigService:
    """Domain service managing PU BoM catalogs, parameters, and Division/Work Center hierarchy."""

    @staticmethod
    def serialize_stage(stage, first_key: str = '', producible_map: dict | None = None) -> dict:
        domain_unit = WorkCenterFactory.from_model(
            stage,
            is_first_work_center=(not stage.is_division and stage.stage_key == first_key),
        )
        data = domain_unit.to_dict()
        data['stage_role_explicit'] = (stage.stage_role or '').strip().upper()
        data['allow_drop_faulty_explicit'] = stage.allow_drop_faulty
        if domain_unit.is_work_center:
            data['enabled_widgets'] = FileManager.merge_widgets_with_instructions_meta(stage, data['enabled_widgets'])
            if producible_map is not None:
                data['producible_components'] = producible_map.get(stage.stage_key, [])
        else:
            data['producible_components'] = []
        return data

    @staticmethod
    def validate_bom_inputs_against_sources(pu, source_stages: list, bom_inputs: list) -> str | None:
        clean_sources = [str(k).strip().upper() for k in (source_stages or []) if str(k).strip()]
        if not bom_inputs:
            return None
        if not clean_sources:
            # First Work Center / Master BoM direct input selection
            valid_bom_codes = {
                c.strip().upper()
                for c in MasterBomComponent.objects.filter(production_unit=pu, is_active=True).values_list('component_id', flat=True)
            }
            for inp in bom_inputs:
                if not isinstance(inp, dict):
                    continue
                inp_src = str(inp.get('source_stage_key') or '').strip().upper()
                if inp_src and inp_src != 'MASTER_BOM':
                    return f"Input source '{inp_src}' is not valid when no upstream source Work Centers are selected."
                code = str(inp.get('item_code') or inp.get('component_id') or '').strip().upper()
                if code and valid_bom_codes and code not in valid_bom_codes:
                    return f"Input component '{code}' does not exist in this Production Unit's Master BoM."
            return None
        producible_map = ProductionUnitDomain.compute_producible_components(pu)
        allowed_by_source: dict[str, set[str]] = {
            sk: {
                str(item.get('item_code') or '').strip().upper()
                for item in producible_map.get(sk, [])
                if isinstance(item, dict) and str(item.get('item_code') or '').strip()
            }
            for sk in clean_sources
        }
        union_allowed: set[str] = set().union(*allowed_by_source.values()) if allowed_by_source else set()
        for inp in bom_inputs:
            if not isinstance(inp, dict):
                continue
            inp_src = str(inp.get('source_stage_key') or '').strip().upper()
            if inp_src and inp_src not in clean_sources:
                return (
                    f"Input source Work Center '{inp_src}' is not in the selected source Work Center(s): "
                    f"{', '.join(clean_sources)}."
                )
            code = str(inp.get('item_code') or inp.get('component_id') or '').strip().upper()
            allowed_pool = allowed_by_source.get(inp_src, union_allowed) if inp_src else union_allowed
            if code and allowed_pool and code not in allowed_pool:
                return (
                    f"Input component '{code}' is not produced by the selected source Work Center(s): "
                    f"{', '.join(clean_sources)}."
                )
        return None

    # ---- Master BoM Components ----

    @staticmethod
    def list_bom_components(pu=None, is_traceable: str = '', query: str = '') -> tuple[dict, int]:
        qs = MasterBomComponent.objects.filter(is_active=True).order_by('component_id')
        if pu:
            qs = qs.filter(production_unit=pu)
        is_tr_param = str(is_traceable or '').strip().lower()
        if is_tr_param in ('true', '1', 'yes'):
            qs = qs.filter(is_traceable=True)
        elif is_tr_param in ('false', '0', 'no'):
            qs = qs.filter(is_traceable=False)
        q = str(query or '').strip().lower()
        items = []
        for comp in qs:
            if q and q not in comp.component_id.lower() and q not in comp.component_name.lower() and q not in (comp.category or '').lower():
                continue
            items.append(BomComponent.from_model(comp).to_dict())
        return {'success': True, 'data': items, 'error': None}, 200

    @staticmethod
    def create_bom_component(pu, payload: dict) -> tuple[dict, int]:
        comp_id = str(payload.get('component_id') or '').strip()
        comp_name = str(payload.get('component_name') or '').strip()
        if not comp_id or not comp_name:
            return {'success': False, 'data': None, 'error': 'component_id and component_name are required.'}, 400
        if len(comp_id) > 32:
            return {'success': False, 'data': None, 'error': 'component_id must be 32 characters or fewer.'}, 400
        if MasterBomComponent.objects.filter(production_unit=pu, component_id=comp_id).exists():
            return {'success': False, 'data': None, 'error': f"BoM component '{comp_id}' already exists."}, 409
        comp = MasterBomComponent.objects.create(
            production_unit=pu,
            component_id=comp_id,
            component_name=comp_name,
            category=str(payload.get('category') or '').strip(),
            supplier=str(payload.get('supplier') or '').strip(),
            unit=str(payload.get('unit') or 'PCS').strip() or 'PCS',
            description=str(payload.get('description') or '').strip(),
            is_traceable=bool(payload.get('is_traceable', True)),
            is_active=True,
        )
        return {'success': True, 'data': BomComponent.from_model(comp).to_dict(), 'error': None}, 201

    @staticmethod
    def get_bom_component(pu, component_id: str) -> tuple[dict, int]:
        qs = MasterBomComponent.objects.filter(component_id=component_id)
        if pu:
            qs = qs.filter(production_unit=pu)
        comp = qs.first()
        if not comp:
            return {'success': False, 'data': None, 'error': 'BoM component not found.'}, 404
        return {'success': True, 'data': BomComponent.from_model(comp).to_dict(), 'error': None}, 200

    @staticmethod
    def update_bom_component(pu, component_id: str, payload: dict) -> tuple[dict, int]:
        comp = MasterBomComponent.objects.filter(production_unit=pu, component_id=component_id).first()
        if not comp:
            return {'success': False, 'data': None, 'error': 'BoM component not found.'}, 404
        if 'component_id' in payload:
            new_cid = str(payload['component_id'] or '').strip()
            if new_cid and new_cid != comp.component_id:
                if len(new_cid) > 32:
                    return {'success': False, 'data': None, 'error': 'component_id must be 32 characters or fewer.'}, 400
                if MasterBomComponent.objects.filter(production_unit=pu, component_id=new_cid).exclude(id=comp.id).exists():
                    return {'success': False, 'data': None, 'error': f"BoM component '{new_cid}' already exists."}, 409
                comp.component_id = new_cid
        for field in ('component_name', 'category', 'supplier', 'unit', 'description'):
            if field in payload:
                setattr(comp, field, str(payload[field] or '').strip())
        if 'is_traceable' in payload:
            comp.is_traceable = bool(payload['is_traceable'])
        if 'is_active' in payload:
            comp.is_active = bool(payload['is_active'])
        comp.save()
        return {'success': True, 'data': BomComponent.from_model(comp).to_dict(), 'error': None}, 200

    @staticmethod
    def delete_bom_component(pu, component_id: str) -> tuple[dict, int]:
        with DatabaseManager.atomic():
            MasterBomComponent.objects.filter(production_unit=pu, component_id=component_id).delete()
            cid_upper = component_id.strip().upper()
            for st in PipelineStage.objects.filter(production_unit=pu):
                changed = False
                if isinstance(st.bom_inputs, list):
                    new_bi = [
                        b for b in st.bom_inputs
                        if not (isinstance(b, dict) and str(b.get('item_code') or b.get('component_id') or '').strip().upper() == cid_upper)
                    ]
                    if len(new_bi) != len(st.bom_inputs):
                        st.bom_inputs = new_bi
                        changed = True
                if isinstance(st.output_items, list):
                    new_oi = [
                        o for o in st.output_items
                        if not (isinstance(o, dict) and str(o.get('item_code') or o.get('component_id') or '').strip().upper() == cid_upper)
                    ]
                    if len(new_oi) != len(st.output_items):
                        st.output_items = new_oi
                        if st.output_product_code and st.output_product_code.strip().upper() == cid_upper:
                            st.output_product_code = str(new_oi[0].get('item_code', '')) if new_oi else ''
                            st.output_product_name = str(new_oi[0].get('name', '')) if new_oi else ''
                        changed = True
                if changed:
                    st.save()
        return {'success': True, 'data': {'message': f"Component '{component_id}' deleted."}, 'error': None}, 200

    @staticmethod
    def import_bom_csv(pu, request, actor_id: str) -> tuple[dict, int]:
        headers, rows, parse_err = FileManager.read_uploaded_csv(request)
        if parse_err:
            err_list = [{'row': 1, 'error': parse_err}]
            return {'success': False, 'error': parse_err, 'errors': err_list, 'data': {'errors': err_list}}, 400
        validated, errors = FileManager.validate_bom_components_csv(headers, rows)
        if errors:
            return {'success': False, 'error': f'Validation failed ({len(errors)} error(s)).', 'errors': errors, 'data': {'errors': errors}}, 400

        created_count = 0
        updated_count = 0
        with DatabaseManager.atomic():
            for item in validated:
                _, created = MasterBomComponent.objects.update_or_create(
                    production_unit=pu,
                    component_id=item['component_id'],
                    defaults={
                        'component_name': item['component_name'],
                        'category': item['category'],
                        'is_traceable': item['is_traceable'],
                        'description': item['description'],
                        'is_active': True,
                    },
                )
                if created:
                    created_count += 1
                else:
                    updated_count += 1
        UserManager.log_audit(actor_id, AuditAction.IMPORT_CSV, 'MasterBomComponent', str(pu.id), pu.id, {'created': created_count, 'updated': updated_count})
        return {
            'success': True,
            'data': {'created_count': created_count, 'updated_count': updated_count},
            'error': None,
        }, (201 if created_count > 0 else 200)

    # ---- Tracking Parameters ----

    @staticmethod
    def list_properties(pu=None) -> tuple[dict, int]:
        qs = TrackingParameter.objects.all().order_by('param_key')
        if pu:
            qs = qs.filter(production_unit=pu)
        items = [Parameter.from_model(p).to_dict() for p in qs]
        return {'success': True, 'data': items, 'error': None}, 200

    @staticmethod
    def create_property(pu, payload: dict) -> tuple[dict, int]:
        pkey = str(payload.get('param_key') or payload.get('property_key') or '').strip().lower()
        pname = str(payload.get('name') or payload.get('property_name') or '').strip()
        if not pkey or not pname:
            return {'success': False, 'data': None, 'error': 'param_key and name are required.'}, 400
        if not _PARAM_KEY_RE.match(pkey):
            return {'success': False, 'data': None, 'error': 'param_key must start with a letter and contain only lowercase letters, digits, and underscores.'}, 400
        dtype = str(payload.get('data_type') or ParameterDataType.TEXT).strip().upper()
        if not ParameterTypeRegistry.is_valid(dtype):
            return {'success': False, 'data': None, 'error': f"Invalid data_type '{dtype}'."}, 400
        raw_opts = [str(o).strip() for o in (payload.get('options') or []) if str(o).strip()]
        if ParameterTypeRegistry.get(dtype).requires_options and not raw_opts:
            return {'success': False, 'data': None, 'error': f"Parameter type '{dtype}' requires at least one option."}, 400
        if TrackingParameter.objects.filter(production_unit=pu, param_key=pkey, param_type='COMPONENT_PROPERTY').exists():
            return {'success': False, 'data': None, 'error': f"Parameter '{pkey}' already exists."}, 409
        p = TrackingParameter.objects.create(
            production_unit=pu,
            param_key=pkey,
            param_type='COMPONENT_PROPERTY',
            name=pname,
            unit='' if dtype == ParameterDataType.PDF else str(payload.get('unit') or ''),
            data_type=dtype,
            default_value='' if dtype == ParameterDataType.PDF else str(payload.get('default_value') or ''),
            options=raw_opts if ParameterTypeRegistry.get(dtype).requires_options else [],
            is_critical=bool(payload.get('is_critical', False)),
            is_required=bool(payload.get('is_required', False)),
            description=str(payload.get('description') or ''),
        )
        return {'success': True, 'data': Parameter.from_model(p).to_dict(), 'error': None}, 201

    @staticmethod
    def get_property(pu, property_key: str) -> tuple[dict, int]:
        qs = TrackingParameter.objects.filter(param_key=property_key)
        if pu:
            qs = qs.filter(production_unit=pu)
        p = qs.first()
        if not p:
            return {'success': False, 'data': None, 'error': 'Parameter not found.'}, 404
        return {'success': True, 'data': Parameter.from_model(p).to_dict(), 'error': None}, 200

    @staticmethod
    def update_property(pu, property_key: str, payload: dict) -> tuple[dict, int]:
        p = TrackingParameter.objects.filter(production_unit=pu, param_key=property_key).first()
        if not p:
            return {'success': False, 'data': None, 'error': 'Parameter not found.'}, 404

        new_key_raw = payload.get('param_key') if 'param_key' in payload else payload.get('property_key')
        old_key = p.param_key
        new_key = str(new_key_raw).strip().lower() if new_key_raw is not None else old_key
        if new_key != old_key:
            if not _PARAM_KEY_RE.match(new_key):
                return {'success': False, 'data': None, 'error': 'param_key must start with a letter and contain only lowercase letters, digits, and underscores.'}, 400
            if TrackingParameter.objects.filter(production_unit=pu, param_key=new_key).exclude(id=p.id).exists():
                return {'success': False, 'data': None, 'error': f"Parameter key '{new_key}' already exists."}, 409

        if 'name' in payload or 'property_name' in payload:
            p.name = str(payload.get('name') or payload.get('property_name')).strip()
        if 'data_type' in payload:
            dt = str(payload['data_type']).strip().upper()
            if not ParameterTypeRegistry.is_valid(dt):
                return {'success': False, 'data': None, 'error': f"Invalid data_type '{dt}'."}, 400
            p.data_type = dt
        for field in ('unit', 'default_value', 'description'):
            if field in payload:
                setattr(p, field, str(payload[field] or ''))
        for bfield in ('is_critical', 'is_required'):
            if bfield in payload:
                setattr(p, bfield, bool(payload[bfield]))
        if 'options' in payload and isinstance(payload['options'], list):
            p.options = [str(o).strip() for o in payload['options'] if str(o).strip()]
        if ParameterTypeRegistry.get(p.data_type).requires_options and not p.options:
            return {'success': False, 'data': None, 'error': f"Parameter type '{p.data_type}' requires at least one option."}, 400

        with DatabaseManager.atomic():
            p.param_key = new_key
            p.save()
            if new_key != old_key:
                for st in PipelineStage.objects.filter(production_unit=pu):
                    changed = False
                    if isinstance(st.assigned_parameters, list) and old_key in st.assigned_parameters:
                        st.assigned_parameters = [new_key if k == old_key else k for k in st.assigned_parameters]
                        changed = True
                    if isinstance(st.mutable_parameters, list) and old_key in st.mutable_parameters:
                        st.mutable_parameters = [new_key if k == old_key else k for k in st.mutable_parameters]
                        changed = True
                    if changed:
                        st.save(update_fields=['assigned_parameters', 'mutable_parameters'])
                for prod in StageFinishedProduct.objects.filter(production_unit=pu):
                    changed = False
                    if isinstance(prod.parameter_values, dict) and old_key in prod.parameter_values:
                        pv = dict(prod.parameter_values)
                        pv[new_key] = pv.pop(old_key)
                        prod.parameter_values = pv
                        changed = True
                    if isinstance(prod.immutable_fields, dict) and old_key in prod.immutable_fields:
                        im = dict(prod.immutable_fields)
                        im[new_key] = im.pop(old_key)
                        prod.immutable_fields = im
                        changed = True
                    if changed:
                        prod.save(update_fields=['parameter_values', 'immutable_fields'])
                ComponentPdfAttachment.objects.filter(production_unit=pu, param_key=old_key).update(param_key=new_key)

        return {'success': True, 'data': Parameter.from_model(p).to_dict(), 'error': None}, 200

    @staticmethod
    def delete_property(pu, property_key: str) -> tuple[dict, int]:
        TrackingParameter.objects.filter(production_unit=pu, param_key=property_key).delete()
        return {'success': True, 'data': {'message': f"Parameter '{property_key}' deleted."}, 'error': None}, 200

    @staticmethod
    def import_properties_csv(pu, request, actor_id: str) -> tuple[dict, int]:
        headers, rows, parse_err = FileManager.read_uploaded_csv(request)
        if parse_err:
            err_list = [{'row': 1, 'error': parse_err}]
            return {'success': False, 'error': parse_err, 'errors': err_list, 'data': {'errors': err_list}}, 400
        validated, errors = FileManager.validate_parameters_csv(headers, rows)
        if errors:
            return {'success': False, 'error': f'Validation failed ({len(errors)} error(s)).', 'errors': errors, 'data': {'errors': errors}}, 400

        created_count = 0
        updated_count = 0
        with DatabaseManager.atomic():
            for item in validated:
                _, created = TrackingParameter.objects.update_or_create(
                    production_unit=pu,
                    param_key=item['param_key'],
                    param_type='COMPONENT_PROPERTY',
                    defaults={
                        'name': item['name'],
                        'data_type': item['data_type'],
                        'unit': item['unit'],
                        'options': item['options'],
                        'default_value': item['default_value'],
                        'is_required': item['is_required'],
                        'is_critical': item['is_critical'],
                        'description': item['description'],
                    },
                )
                if created:
                    created_count += 1
                else:
                    updated_count += 1
        UserManager.log_audit(actor_id, AuditAction.IMPORT_CSV, 'TrackingParameter', str(pu.id), pu.id, {'created': created_count, 'updated': updated_count})
        return {
            'success': True,
            'data': {'created_count': created_count, 'updated_count': updated_count},
            'error': None,
        }, (201 if created_count > 0 else 200)

    # ---- Divisions & Work Centers ----

    @classmethod
    def list_stages(cls, pu=None) -> tuple[dict, int]:
        if not pu:
            return {'success': True, 'data': [], 'error': None}, 200
        stages = list(PipelineStage.objects.filter(production_unit=pu).order_by('sequence_num', 'id'))
        first_key = ProductionUnitDomain.get_first_work_center_key(pu, stages=stages)
        producible_map = ProductionUnitDomain.compute_producible_components(pu, stages=stages)
        data = [cls.serialize_stage(s, first_key=first_key, producible_map=producible_map) for s in stages]
        return {'success': True, 'data': data, 'error': None}, 200

    @classmethod
    def create_stage(cls, pu, payload: dict) -> tuple[dict, int]:
        skey = str(payload.get('stage_key') or '').strip().upper()
        sname = str(payload.get('name') or '').strip()
        if not skey or not sname:
            return {'success': False, 'data': None, 'error': 'stage_key and name are required.'}, 400
        if PipelineStage.objects.filter(production_unit=pu, stage_key=skey).exists():
            return {'success': False, 'data': None, 'error': f"Work unit '{skey}' already exists."}, 409

        raw_cat = str(payload.get('unit_category') or WorkUnitCategory.WORK_CENTER).strip().upper()
        if raw_cat not in WorkUnitCategory.VALID:
            return {'success': False, 'data': None, 'error': "unit_category must be 'DIVISION' or 'WORK_CENTER'."}, 400

        is_div = raw_cat == WorkUnitCategory.DIVISION
        bom_inputs = payload.get('bom_inputs', []) or []
        source_stages = payload.get('source_stages', []) or []
        out_items = payload.get('output_items', []) or []
        out_code = str(payload.get('output_product_code') or '').strip()
        out_name = str(payload.get('output_product_name') or '').strip()
        assigned_params = payload.get('assigned_parameters', []) or []
        mutable_params = payload.get('mutable_parameters', []) or []
        custom_fields = payload.get('custom_fields', []) or []

        if is_div:
            if bom_inputs or source_stages or out_items or out_code or out_name or assigned_params or custom_fields:
                return {'success': False, 'data': None, 'error': 'Divisions coordinate Work Centers and cannot define inputs, outputs, parameters, or widgets.'}, 400
            stage_role = StageRole.GENERAL
            parent_key = ''
            widgets = {}
            allow_drop = None
        else:
            parent_key = str(payload.get('parent_stage_key') or '').strip().upper()
            if parent_key:
                parent_stage = PipelineStage.objects.filter(production_unit=pu, stage_key=parent_key).first()
                if not parent_stage or not parent_stage.is_division:
                    return {'success': False, 'data': None, 'error': f"Parent Division '{parent_key}' does not exist."}, 400
            raw_role = str(payload.get('stage_role') or StageRole.GENERAL).strip().upper()
            stage_role = raw_role if raw_role in StageRole.VALID else StageRole.GENERAL
            widgets = WidgetRegistry.normalize_map(payload.get('enabled_widgets'), skey)
            allow_drop = payload.get('allow_drop_faulty')
            if out_items and (not out_code or not out_name):
                out_code = str(out_items[0].get('item_code', ''))
                out_name = str(out_items[0].get('name', ''))
            bom_err = cls.validate_bom_inputs_against_sources(pu, source_stages, bom_inputs)
            if bom_err:
                return {'success': False, 'data': None, 'error': bom_err}, 400

        seq = int(payload.get('sequence_num') or payload.get('sequence') or 0)
        if seq <= 0:
            siblings = PipelineStage.objects.filter(production_unit=pu, parent_stage_key=parent_key)
            seq = siblings.count() + 1

        stage = PipelineStage.objects.create(
            production_unit=pu,
            stage_key=skey,
            name=sname,
            sequence_num=seq,
            description=str(payload.get('description') or ''),
            unit_category=raw_cat,
            parent_stage_key=parent_key,
            stage_role=stage_role,
            allow_drop_faulty=allow_drop,
            output_product_code=out_code,
            output_product_name=out_name,
            output_items=out_items,
            bom_inputs=bom_inputs,
            source_stages=[str(k).strip().upper() for k in source_stages if str(k).strip()],
            assigned_parameters=assigned_params,
            mutable_parameters=mutable_params,
            custom_fields=custom_fields,
            enabled_widgets=widgets,
        )
        first_key = ProductionUnitDomain.get_first_work_center_key(pu)
        return {'success': True, 'data': cls.serialize_stage(stage, first_key=first_key), 'error': None}, 201

    @classmethod
    def get_stage(cls, stage_id) -> tuple[dict, int]:
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return {'success': False, 'data': None, 'error': 'Work unit not found.'}, 404
        first_key = ProductionUnitDomain.get_first_work_center_key(stage.production_unit)
        return {'success': True, 'data': cls.serialize_stage(stage, first_key=first_key), 'error': None}, 200

    @classmethod
    def update_stage(cls, stage, payload: dict) -> tuple[dict, int]:
        if 'unit_category' in payload:
            new_cat = str(payload['unit_category']).strip().upper()
            if new_cat not in WorkUnitCategory.VALID:
                return {'success': False, 'data': None, 'error': "unit_category must be 'DIVISION' or 'WORK_CENTER'."}, 400
            stage.unit_category = new_cat

        if stage.is_division:
            if (
                payload.get('bom_inputs')
                or payload.get('source_stages')
                or payload.get('output_items')
                or payload.get('assigned_parameters')
            ):
                return {'success': False, 'data': None, 'error': 'Divisions coordinate Work Centers and cannot define inputs, outputs, parameters, or widgets.'}, 400
            stage.parent_stage_key = ''
            stage.stage_role = StageRole.GENERAL
            stage.bom_inputs = []
            stage.source_stages = []
            stage.output_items = []
            stage.output_product_code = ''
            stage.output_product_name = ''
            stage.assigned_parameters = []
            stage.mutable_parameters = []
            stage.custom_fields = []
            stage.enabled_widgets = {}
            stage.allow_drop_faulty = None
        else:
            if 'parent_stage_key' in payload:
                stage.parent_stage_key = str(payload['parent_stage_key'] or '').strip().upper()
            if 'stage_role' in payload:
                r = str(payload['stage_role'] or StageRole.GENERAL).strip().upper()
                if r in StageRole.VALID:
                    stage.stage_role = r
            if 'allow_drop_faulty' in payload:
                stage.allow_drop_faulty = payload['allow_drop_faulty']
            for list_field in ('output_items', 'bom_inputs', 'source_stages', 'assigned_parameters', 'mutable_parameters', 'custom_fields'):
                if list_field in payload and isinstance(payload[list_field], list):
                    setattr(stage, list_field, payload[list_field])
            if 'bom_inputs' in payload or 'source_stages' in payload:
                if 'source_stages' in payload and 'bom_inputs' not in payload and isinstance(stage.bom_inputs, list):
                    allowed_srcs = {str(k).strip().upper() for k in (stage.source_stages or []) if str(k).strip()}
                    if allowed_srcs:
                        stage.bom_inputs = [
                            b for b in stage.bom_inputs
                            if not (isinstance(b, dict) and b.get('source_stage_key') and str(b['source_stage_key']).strip().upper() not in allowed_srcs)
                        ]
                bom_err = cls.validate_bom_inputs_against_sources(stage.production_unit, stage.source_stages, stage.bom_inputs)
                if bom_err:
                    return {'success': False, 'data': None, 'error': bom_err}, 400
            if 'output_items' in payload and isinstance(stage.output_items, list):
                if stage.output_items:
                    first_oi = stage.output_items[0] if isinstance(stage.output_items[0], dict) else {}
                    stage.output_product_code = str(first_oi.get('item_code') or first_oi.get('component_id') or '').strip()
                    stage.output_product_name = str(first_oi.get('name') or first_oi.get('component_name') or stage.output_product_code).strip()
                elif 'output_product_code' not in payload:
                    stage.output_product_code = ''
                    stage.output_product_name = ''
            if 'output_product_code' in payload:
                stage.output_product_code = str(payload['output_product_code'] or '').strip()
            if 'output_product_name' in payload:
                stage.output_product_name = str(payload['output_product_name'] or '').strip()
            if 'enabled_widgets' in payload and isinstance(payload['enabled_widgets'], dict):
                normalized = WidgetRegistry.normalize_map(payload['enabled_widgets'], stage.stage_key)
                stage.enabled_widgets = FileManager.merge_widgets_with_instructions_meta(stage, normalized)

        if 'name' in payload:
            stage.name = str(payload['name']).strip()
        if 'description' in payload:
            stage.description = str(payload['description'] or '')
        if 'sequence_num' in payload:
            stage.sequence_num = int(payload['sequence_num'])
        stage.save()

        first_key = ProductionUnitDomain.get_first_work_center_key(stage.production_unit)
        return {'success': True, 'data': cls.serialize_stage(stage, first_key=first_key), 'error': None}, 200

    @staticmethod
    def delete_stage(stage) -> tuple[dict, int]:
        stage_id = stage.id
        with DatabaseManager.atomic():
            for child in PipelineStage.objects.filter(production_unit=stage.production_unit, parent_stage_key=stage.stage_key):
                FileManager.delete_stage_instructions_pdf(child, save_model=False)
                child.delete()
            FileManager.delete_stage_instructions_pdf(stage, save_model=False)
            stage.delete()
        return {'success': True, 'data': {'message': f"Work unit '{stage_id}' deleted."}, 'error': None}, 200

    @classmethod
    def reorder_stages(cls, pu, payload: dict) -> tuple[dict, int]:
        ordered_ids = payload.get('ordered_ids')
        parent_key = str(payload.get('parent_stage_key') or '').strip().upper()

        with DatabaseManager.atomic():
            if isinstance(ordered_ids, list) and ordered_ids:
                peers = list(
                    PipelineStage.objects.filter(production_unit=pu, parent_stage_key=parent_key)
                )
                peer_map = {str(s.id): s for s in peers}
                for sid in ordered_ids:
                    if str(sid) not in peer_map:
                        return {
                            'success': False,
                            'data': None,
                            'error': 'All ordered_ids must belong to the same parent Division scope.',
                        }, 400
                ordered_objs = [peer_map[str(sid)] for sid in ordered_ids]
                remaining = [s for s in peers if str(s.id) not in {str(x) for x in ordered_ids}]
                for idx, st in enumerate(ordered_objs + remaining, start=1):
                    st.sequence_num = idx
                    st.save(update_fields=['sequence_num'])
            else:
                stage_id = str(payload.get('stage_id') or '').strip()
                direction = str(payload.get('direction') or '').strip().lower()
                target = PipelineStage.objects.filter(production_unit=pu, id=stage_id).first()
                if not target:
                    return {'success': False, 'data': None, 'error': 'Work unit not found.'}, 404
                peers = list(
                    PipelineStage.objects.filter(
                        production_unit=pu, parent_stage_key=target.parent_stage_key
                    ).order_by('sequence_num', 'id')
                )
                idx = next((i for i, s in enumerate(peers) if s.id == target.id), -1)
                if direction == 'up' and idx > 0:
                    peers[idx], peers[idx - 1] = peers[idx - 1], peers[idx]
                elif direction == 'down' and 0 <= idx < len(peers) - 1:
                    peers[idx], peers[idx + 1] = peers[idx + 1], peers[idx]
                for seq_idx, st in enumerate(peers, start=1):
                    st.sequence_num = seq_idx
                    st.save(update_fields=['sequence_num'])

        all_stages = list(PipelineStage.objects.filter(production_unit=pu).order_by('sequence_num', 'id'))
        first_key = ProductionUnitDomain.get_first_work_center_key(pu, stages=all_stages)
        return {'success': True, 'data': {'stages': [cls.serialize_stage(s, first_key=first_key) for s in all_stages]}, 'error': None}, 200
