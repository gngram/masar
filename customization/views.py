import os
import re
import json
from django.http import JsonResponse
from rest_framework.views import APIView
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework import status
from django.db import transaction, models
from identity.models import (
    MasterBomComponent, ComponentPropertyDefinition, WorkUnitCategory, StageRole
)

def api_response(success=True, data=None, error=None, status_code=200):
    payload = {"success": success}
    if data is not None:
        payload["data"] = data
    if error is not None:
        payload["error"] = error
    return JsonResponse(payload, status=status_code)

class SettingsView(APIView):
    """GET/PUT /api/v1/settings: System configuration & status."""
    def get(self, request):
        from identity.models import TenantUser, PipelineStage
        active_admins = TenantUser.objects.filter(is_server_admin=True, is_active=True).count()
        active_users = TenantUser.objects.filter(is_active=True).count()
        stages_count = PipelineStage.objects.count()

        data = {
            "service": "masar-manufacturing-portal",
            "page_title": "Masar Customization",
            "auth_mode": "Local bcrypt database",
            "active_admins_count": active_admins,
            "active_users_count": active_users,
            "master_bom_components_count": MasterBomComponent.objects.count(),
            "component_properties_count": ComponentPropertyDefinition.objects.filter(param_type='COMPONENT_PROPERTY').count(),
            "stages_count": stages_count,
            "system_version": "v2.0.0-django",
            "environment": "development"
        }
        return api_response(data=data)

    def put(self, request):
        return api_response(data={"message": "Settings updated"})

def _parse_bool(val, default=True):
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    s = str(val).strip().lower()
    if s in ('true', '1', 'yes', 'y'):
        return True
    if s in ('false', '0', 'no', 'n'):
        return False
    return default


def serialize_master_bom_component(c):
    is_traceable = bool(getattr(c, 'is_traceable', True))
    return {
        "id": str(c.id),
        "production_unit_id": str(c.production_unit_id) if c.production_unit_id else None,
        "component_id": c.component_id,
        "component_name": c.component_name,
        "description": c.description,
        "category": c.category or "",
        "supplier": c.supplier or "",
        "unit": c.unit or "PCS",
        "is_traceable": is_traceable,
        "tracked_fields": None if is_traceable else ["batch_lot", "po_number", "quantity"],
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }

def serialize_component_property_def(p):
    return {
        "id": str(p.id),
        "production_unit_id": str(p.production_unit_id) if p.production_unit_id else None,
        "property_key": p.property_key,
        "property_name": p.property_name,
        "data_type": p.data_type,
        "is_required": p.is_required,
        "description": p.description,
        "default_value": p.default_value,
        "options": p.options or [],
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
    }

class MasterBomComponentListView(APIView):
    """GET/POST /api/v1/settings/bom-components: Master BoM components per Production Unit."""
    def get(self, request):
        from identity.models import ProductionUnit
        pu_id = request.query_params.get('pu_id')
        if pu_id:
            qs = MasterBomComponent.objects.filter(
                models.Q(production_unit_id=pu_id) | models.Q(production_unit__isnull=True)
            ).order_by('component_id')
        else:
            pu = ProductionUnit.objects.first()
            if pu:
                qs = MasterBomComponent.objects.filter(
                    models.Q(production_unit=pu) | models.Q(production_unit__isnull=True)
                ).order_by('component_id')
            else:
                qs = MasterBomComponent.objects.all().order_by('component_id')

        search = request.query_params.get('search')
        if search:
            qs = qs.filter(
                models.Q(component_id__icontains=search) |
                models.Q(component_name__icontains=search) |
                models.Q(description__icontains=search) |
                models.Q(category__icontains=search)
            )

        traceable_param = request.query_params.get('is_traceable')
        if traceable_param is not None and str(traceable_param).strip() != '':
            qs = qs.filter(is_traceable=_parse_bool(traceable_param, default=True))

        return api_response(data=[serialize_master_bom_component(c) for c in qs])

    def post(self, request):
        from identity.models import ProductionUnit
        pu_id = request.data.get('pu_id') or request.query_params.get('pu_id')
        pu = None
        if pu_id:
            pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            pu = ProductionUnit.objects.first()
        if not pu:
            return api_response(success=False, error="No Production Unit found. Please create a Production Unit first.", status_code=status.HTTP_400_BAD_REQUEST)

        cid = request.data.get('component_id', '').strip()
        cname = request.data.get('component_name', '').strip()
        desc = request.data.get('description', '').strip()
        category = request.data.get('category', '').strip()
        is_traceable = _parse_bool(request.data.get('is_traceable'), default=True)

        if not cid or not cname:
            return api_response(success=False, error="Component ID and Component Name are required", status_code=status.HTTP_400_BAD_REQUEST)

        if len(cid) > 32:
            return api_response(success=False, error="Component ID cannot exceed 32 characters", status_code=status.HTTP_400_BAD_REQUEST)

        if len(cname) > 64:
            return api_response(success=False, error="Component Name cannot exceed 64 characters", status_code=status.HTTP_400_BAD_REQUEST)

        if MasterBomComponent.objects.filter(production_unit=pu, component_id=cid).exists():
            return api_response(success=False, error=f"Component ID '{cid}' already exists in this production unit", status_code=status.HTTP_409_CONFLICT)

        with transaction.atomic():
            comp = MasterBomComponent.objects.create(
                production_unit=pu,
                component_id=cid,
                component_name=cname,
                description=desc,
                category=category,
                is_traceable=is_traceable,
            )
        return api_response(data=serialize_master_bom_component(comp), status_code=status.HTTP_201_CREATED)

class MasterBomComponentDetailView(APIView):
    """GET/PUT/DELETE /api/v1/settings/bom-components/<component_id>"""
    def get(self, request, component_id):
        pu_id = request.query_params.get('pu_id')
        qs = MasterBomComponent.objects.all()
        if pu_id:
            qs = qs.filter(models.Q(production_unit_id=pu_id) | models.Q(production_unit__isnull=True))

        comp = qs.filter(component_id=component_id).first()
        if not comp and len(component_id) == 36:
            comp = qs.filter(id=component_id).first()
        if not comp:
            comp = MasterBomComponent.objects.filter(component_id=component_id).first()
            if not comp and len(component_id) == 36:
                comp = MasterBomComponent.objects.filter(id=component_id).first()

        if not comp:
            return api_response(success=False, error="Component not found", status_code=status.HTTP_404_NOT_FOUND)
        return api_response(data=serialize_master_bom_component(comp))

    def put(self, request, component_id):
        comp = MasterBomComponent.objects.filter(component_id=component_id).first()
        if not comp and len(component_id) == 36:
            comp = MasterBomComponent.objects.filter(id=component_id).first()
        if not comp:
            return api_response(success=False, error="Component not found", status_code=status.HTTP_404_NOT_FOUND)

        new_cid = request.data.get('component_id', '').strip()
        if new_cid and new_cid != comp.component_id:
            if len(new_cid) > 32:
                return api_response(success=False, error="Component ID cannot exceed 32 characters", status_code=status.HTTP_400_BAD_REQUEST)
            if MasterBomComponent.objects.filter(production_unit=comp.production_unit, component_id=new_cid).exclude(id=comp.id).exists():
                return api_response(success=False, error=f"Component ID '{new_cid}' already in use in this production unit", status_code=status.HTTP_409_CONFLICT)
            comp.component_id = new_cid

        if 'component_name' in request.data:
            cname = request.data.get('component_name', '').strip()
            if not cname:
                return api_response(success=False, error="Component Name cannot be empty", status_code=status.HTTP_400_BAD_REQUEST)
            if len(cname) > 64:
                return api_response(success=False, error="Component Name cannot exceed 64 characters", status_code=status.HTTP_400_BAD_REQUEST)
            comp.component_name = cname

        if 'description' in request.data:
            comp.description = request.data['description']

        if 'category' in request.data:
            comp.category = str(request.data.get('category') or '').strip()

        if 'is_traceable' in request.data:
            comp.is_traceable = _parse_bool(request.data.get('is_traceable'), default=comp.is_traceable)

        comp.save()
        return api_response(data=serialize_master_bom_component(comp))

    def patch(self, request, component_id):
        return self.put(request, component_id)

    def delete(self, request, component_id):
        from identity.models import PipelineStage
        comp = MasterBomComponent.objects.filter(component_id=component_id).first()
        if not comp and len(component_id) == 36:
            comp = MasterBomComponent.objects.filter(id=component_id).first()
        if not comp:
            return api_response(success=False, error="Component not found", status_code=status.HTTP_404_NOT_FOUND)
        del_code_up = (comp.component_id or '').strip().upper()
        pu_id = comp.production_unit_id
        with transaction.atomic():
            comp.delete()
            if del_code_up:
                stage_qs = PipelineStage.objects.filter(production_unit_id=pu_id) if pu_id else PipelineStage.objects.all()
                for st in stage_qs:
                    changed = False
                    if isinstance(st.bom_inputs, list) and st.bom_inputs:
                        new_in = [
                            bi for bi in st.bom_inputs
                            if str((bi or {}).get('item_code') or (bi or {}).get('component_id') or (bi or {}).get('code') or '').strip().upper() != del_code_up
                        ]
                        if len(new_in) != len(st.bom_inputs):
                            st.bom_inputs = new_in
                            changed = True
                    if isinstance(st.output_items, list) and st.output_items:
                        new_out = [
                            oi for oi in st.output_items
                            if str((oi or {}).get('item_code') or (oi or {}).get('code') or (oi or {}).get('component_id') or '').strip().upper() != del_code_up
                        ]
                        if len(new_out) != len(st.output_items):
                            st.output_items = new_out
                            changed = True
                    if str(st.output_product_code or '').strip().upper() == del_code_up:
                        if isinstance(st.output_items, list) and st.output_items:
                            st.output_product_code = st.output_items[0].get('item_code', '')
                            st.output_product_name = st.output_items[0].get('name', '')
                        else:
                            st.output_product_code = ''
                            st.output_product_name = ''
                        changed = True
                    if changed:
                        st.save(update_fields=['bom_inputs', 'output_items', 'output_product_code', 'output_product_name'])
        return api_response(data={"message": f"Component '{component_id}' deleted successfully"})

class ComponentPropertyDefinitionListView(APIView):
    """GET/POST /api/v1/settings/component-properties: recorded parameter definitions (scoped by pu_id when provided)."""
    def get(self, request):
        pu_id = (request.query_params.get('pu_id') or '').strip()
        qs = ComponentPropertyDefinition.objects.filter(param_type='COMPONENT_PROPERTY')
        if pu_id:
            qs = qs.filter(production_unit_id=pu_id)
        qs = qs.order_by('param_key')
        return api_response(data=[serialize_component_property_def(p) for p in qs])

    def post(self, request):
        pkey = request.data.get('property_key', '').strip().lower().replace(' ', '_')
        pname = request.data.get('property_name', '').strip()
        data_type = request.data.get('data_type', 'TEXT').strip().upper()
        is_req = bool(request.data.get('is_required', False))
        desc = request.data.get('description', '').strip()
        default_val = str(request.data.get('default_value', '')).strip()
        options = request.data.get('options', [])
        pu_id = (request.data.get('pu_id') or request.query_params.get('pu_id') or '').strip()

        if not pkey or not pname:
            return api_response(success=False, error="Property Key and Property Name are required", status_code=status.HTTP_400_BAD_REQUEST)

        if len(pkey) > 64:
            return api_response(success=False, error="Property Key cannot exceed 64 characters", status_code=status.HTTP_400_BAD_REQUEST)

        if len(pname) > 128:
            return api_response(success=False, error="Property Name cannot exceed 128 characters", status_code=status.HTTP_400_BAD_REQUEST)

        valid_types = ['TEXT', 'NUMERIC', 'BOOLEAN', 'SELECT', 'RADIO', 'PDF']
        if data_type not in valid_types:
            data_type = 'TEXT'

        target_pu = None
        if pu_id:
            from identity.models import ProductionUnit
            target_pu = ProductionUnit.objects.filter(id=pu_id).first()

        dup_qs = ComponentPropertyDefinition.objects.filter(param_key=pkey, param_type='COMPONENT_PROPERTY')
        if target_pu is not None:
            dup_qs = dup_qs.filter(production_unit=target_pu)
        else:
            dup_qs = dup_qs.filter(production_unit__isnull=True)
        if dup_qs.exists():
            return api_response(success=False, error=f"Property Key '{pkey}' already exists", status_code=status.HTTP_409_CONFLICT)

        with transaction.atomic():
            prop = ComponentPropertyDefinition.objects.create(
                production_unit=target_pu,
                param_key=pkey,
                name=pname,
                param_type='COMPONENT_PROPERTY',
                data_type=data_type,
                is_required=is_req,
                description=desc,
                default_value=default_val,
                options=options if isinstance(options, list) else []
            )
        return api_response(data=serialize_component_property_def(prop), status_code=status.HTTP_201_CREATED)

def _cascade_rename_parameter_key(production_unit, old_key, new_key):
    """Cascade a renamed TrackingParameter key across stages, finished products, and PDF attachments."""
    if not old_key or not new_key or old_key == new_key:
        return
    from identity.models import PipelineStage, StageFinishedProduct, ComponentPdfAttachment

    stage_qs = PipelineStage.objects.filter(production_unit=production_unit) if production_unit is not None else PipelineStage.objects.all()
    for st in stage_qs:
        assigned = st.assigned_parameters or []
        if old_key in assigned:
            updated = []
            seen = set()
            for k in assigned:
                nk = new_key if k == old_key else k
                if nk not in seen:
                    seen.add(nk)
                    updated.append(nk)
            st.assigned_parameters = updated
            st.save(update_fields=['assigned_parameters'])

    prod_qs = StageFinishedProduct.objects.filter(production_unit=production_unit) if production_unit is not None else StageFinishedProduct.objects.all()
    for prod in prod_qs:
        pvals = prod.parameter_values or {}
        if isinstance(pvals, dict) and old_key in pvals:
            new_pvals = dict(pvals)
            val = new_pvals.pop(old_key)
            if new_key not in new_pvals:
                new_pvals[new_key] = val
            prod.parameter_values = new_pvals
            prod.save(update_fields=['parameter_values'])

    att_qs = ComponentPdfAttachment.objects.filter(param_key=old_key)
    if production_unit is not None:
        att_qs = att_qs.filter(production_unit=production_unit)
    att_qs.update(param_key=new_key)


class ComponentPropertyDefinitionDetailView(APIView):
    """GET/PUT/DELETE /api/v1/settings/component-properties/<property_key>"""
    def _resolve_prop(self, request, property_key):
        pu_id = (request.query_params.get('pu_id') or (request.data.get('pu_id') if isinstance(request.data, dict) else '') or '').strip()
        qs = ComponentPropertyDefinition.objects.filter(param_type='COMPONENT_PROPERTY')
        if pu_id:
            prop = qs.filter(production_unit_id=pu_id, param_key=property_key).first()
            if not prop and len(property_key) == 36:
                prop = qs.filter(production_unit_id=pu_id, id=property_key).first()
            return prop
        prop = qs.filter(param_key=property_key).first()
        if not prop and len(property_key) == 36:
            prop = qs.filter(id=property_key).first()
        return prop

    def get(self, request, property_key):
        prop = self._resolve_prop(request, property_key)
        if not prop:
            return api_response(success=False, error="Property definition not found", status_code=status.HTTP_404_NOT_FOUND)
        return api_response(data=serialize_component_property_def(prop))

    def put(self, request, property_key):
        prop = self._resolve_prop(request, property_key)
        if not prop:
            return api_response(success=False, error="Property definition not found", status_code=status.HTTP_404_NOT_FOUND)

        old_key = prop.param_key
        new_key = old_key
        if 'property_key' in request.data or 'param_key' in request.data:
            raw_new_key = request.data.get('property_key', request.data.get('param_key', ''))
            new_key = re.sub(r'\s+', '_', str(raw_new_key or '').strip().lower())
            if not new_key:
                return api_response(success=False, error="Property Key cannot be empty", status_code=status.HTTP_400_BAD_REQUEST)
            if len(new_key) > 64:
                return api_response(success=False, error="Property Key cannot exceed 64 characters", status_code=status.HTTP_400_BAD_REQUEST)
            if not re.match(r'^[a-z0-9_]+$', new_key):
                return api_response(
                    success=False,
                    error="Property Key must contain only lowercase letters, digits, and underscores",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            if new_key != old_key:
                dup_qs = ComponentPropertyDefinition.objects.filter(
                    param_key=new_key,
                    param_type=prop.param_type,
                ).exclude(id=prop.id)
                if prop.production_unit_id is not None:
                    dup_qs = dup_qs.filter(production_unit_id=prop.production_unit_id)
                else:
                    dup_qs = dup_qs.filter(production_unit__isnull=True)
                if dup_qs.exists():
                    return api_response(
                        success=False,
                        error=f"Property Key '{new_key}' already exists",
                        status_code=status.HTTP_409_CONFLICT,
                    )

        if 'property_name' in request.data:
            pname = request.data.get('property_name', '').strip()
            if not pname:
                return api_response(success=False, error="Property Name cannot be empty", status_code=status.HTTP_400_BAD_REQUEST)
            if len(pname) > 128:
                return api_response(success=False, error="Property Name cannot exceed 128 characters", status_code=status.HTTP_400_BAD_REQUEST)
            prop.name = pname

        if 'data_type' in request.data:
            dt = request.data.get('data_type', '').strip().upper()
            if dt in ['TEXT', 'NUMERIC', 'BOOLEAN', 'SELECT', 'RADIO', 'PDF']:
                prop.data_type = dt

        if 'is_required' in request.data:
            prop.is_required = bool(request.data['is_required'])

        if 'description' in request.data:
            prop.description = request.data['description']

        if 'default_value' in request.data:
            prop.default_value = str(request.data['default_value'])

        if 'options' in request.data:
            prop.options = request.data['options'] if isinstance(request.data['options'], list) else []

        with transaction.atomic():
            if new_key != old_key:
                prop.param_key = new_key
            prop.save()
            if new_key != old_key:
                _cascade_rename_parameter_key(prop.production_unit, old_key, new_key)

        return api_response(data=serialize_component_property_def(prop))

    def patch(self, request, property_key):
        return self.put(request, property_key)

    def delete(self, request, property_key):
        prop = self._resolve_prop(request, property_key)
        if not prop:
            return api_response(success=False, error="Property definition not found", status_code=status.HTTP_404_NOT_FOUND)
        prop.delete()
        return api_response(data={"message": f"Property '{property_key}' deleted successfully"})

def serialize_customization_stage(s):
    category = s.resolve_unit_category()
    is_division = (category == WorkUnitCategory.DIVISION)
    is_work_center = (category == WorkUnitCategory.WORK_CENTER)
    parent_key = '' if is_division else (s.parent_stage_key or '')
    is_division_wc = is_work_center and bool(parent_key)
    is_standalone_wc = is_work_center and not bool(parent_key)

    from customization.instructions_pdf import (
        build_instructions_pdf_widget_meta,
        merge_widgets_with_instructions_meta,
    )

    default_widgets = {
        "tag_printer": {
            "enabled": True,
            "label_size": "standard_sticker",
            "include_qr": True,
            "include_barcode": True,
        },
        "auto_tag_generator": {
            "enabled": True,
            "prefix": f"{s.stage_key[:3]}-" if s.stage_key else "SN-",
            "digits": 5,
            "include_date": True,
        },
        "tag_scanner": {
            "enabled": True,
            "verify_against_bom": True,
        },
        "instructions_pdf": build_instructions_pdf_widget_meta(s, {"enabled": False}),
    }
    # Strictly enforce: Divisions coordinate Work Centers and hold no widgets, inputs, outputs, or parameter specs
    from identity.views import _get_first_work_center_key, _resolve_stage_producible_components
    first_wc_key = _get_first_work_center_key(s.production_unit) if s.production_unit_id else ''
    is_first_wc = (is_work_center and s.stage_key == first_wc_key)
    bom_inputs = [] if is_division else (s.bom_inputs or [])
    source_stages = [] if (is_division or is_first_wc) else (s.source_stages or [])
    producible_components = [] if (is_division or not s.production_unit_id) else _resolve_stage_producible_components(s.production_unit, s.stage_key)
    output_items = [] if is_division else (s.output_items or [])
    out_code = '' if is_division else s.output_product_code
    out_name = '' if is_division else s.output_product_name
    assigned_params = [] if is_division else (s.assigned_parameters or [])
    mutable_params = [] if is_division else (s.mutable_parameters or [])
    raw_widgets = s.enabled_widgets if (s.enabled_widgets and isinstance(s.enabled_widgets, dict)) else default_widgets
    widgets = {} if is_division else merge_widgets_with_instructions_meta(s, raw_widgets)

    return {
        "id": str(s.id),
        "stage_key": s.stage_key,
        "name": s.name,
        "sequence_num": s.sequence_num,
        "description": s.description,
        "assembly_type": s.assembly_type,
        "parent_stage_key": parent_key,
        "parent_division_key": parent_key,
        "unit_category": category,
        # Standardized Division / Work Center flags
        "is_division": is_division,
        "is_work_center": is_work_center,
        "is_division_work_center": is_division_wc,
        "is_first_work_center": is_first_wc,
        "stage_role": "" if is_division else s.resolve_stage_role(),
        "stage_role_explicit": "" if is_division else (s.stage_role or ""),
        "allow_drop_faulty": False if is_division else s.resolve_allow_drop_faulty(),
        "allow_drop_faulty_explicit": None if is_division else s.allow_drop_faulty,
        # Backward-compatible legacy aliases
        "is_composite_unit": is_division,
        "is_standalone_unit": is_standalone_wc,
        "is_subunit": is_division_wc,
        "is_first_operational_unit": is_first_wc,
        "is_group_unit": is_division,
        "is_standalone": is_standalone_wc,
        "is_subassembly": is_division_wc,
        "enabled_widgets": widgets,
        "output_product_name": out_name,
        "output_product_code": out_code,
        "output_items": output_items,
        "bom_inputs": bom_inputs,
        "source_stages": source_stages,
        "producible_components": producible_components,
        "assigned_parameters": assigned_params,
        "mutable_parameters": mutable_params,
        "created_at": s.created_at.isoformat(),
    }

def get_base_pu_template_db_path():
    """Return the path to the immutable generic base PU template SQLite database."""
    from django.conf import settings
    return os.path.join(settings.BASE_DIR, 'customization', 'defaults', 'pu_base_template.db')


def load_default_stages_definition():
    """Load generic baseline PU units strictly from the separate read-only base template DB
    (customization/defaults/pu_base_template.db).

    Intentionally excludes Master BoM items and Recorded Parameters so every newly created
    Production Unit starts with a clean, domain-neutral unit structure that can be customized
    independently without mutating the original template or leaking units from other PUs.
    """
    import sqlite3

    template_db_path = get_base_pu_template_db_path()
    if os.path.exists(template_db_path):
        conn = None
        try:
            # Open strictly read-only so runtime PU customizations can never alter the template DB
            conn = sqlite3.connect(f"file:{template_db_path}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            stage_cols = {col[1] for col in c.execute("PRAGMA table_info(pu_pipeline_stages);").fetchall()}
            has_role = "stage_role" in stage_cols
            has_drop = "allow_drop_faulty" in stage_cols
            has_source = "source_stages" in stage_cols
            has_statuses = "intermediate_statuses" in stage_cols
            has_widgets = "enabled_widgets" in stage_cols
            stage_select = (
                "SELECT stage_key, name, sequence_num, description, is_subassembly, assembly_type, "
                "unit_category, parent_stage_key"
                + (", stage_role" if has_role else "")
                + (", allow_drop_faulty" if has_drop else "")
                + (", source_stages" if has_source else "")
                + (", intermediate_statuses" if has_statuses else "")
                + (", enabled_widgets" if has_widgets else "")
                + " FROM pu_pipeline_stages ORDER BY sequence_num, stage_key;"
            )
            rows = c.execute(stage_select).fetchall()
            stages_data = []
            seen_keys = set()
            for r in rows:
                k = r["stage_key"]
                if k in seen_keys:
                    continue
                seen_keys.add(k)
                raw_drop = r["allow_drop_faulty"] if has_drop else None
                drop_val = None if raw_drop is None else bool(raw_drop)
                stages_data.append({
                    "stage_key": k,
                    "name": r["name"],
                    "sequence_num": r["sequence_num"],
                    "description": r["description"] or "",
                    "is_subassembly": bool(r["is_subassembly"]),
                    "assembly_type": r["assembly_type"] or "",
                    "unit_category": r["unit_category"] or WorkUnitCategory.WORK_CENTER,
                    "parent_stage_key": r["parent_stage_key"] or "",
                    "stage_role": (r["stage_role"] or "") if has_role else "",
                    "allow_drop_faulty": drop_val,
                    "assigned_parameters": [],
                    "mutable_parameters": [],
                    "bom_inputs": [],
                    "source_stages": json.loads(r["source_stages"]) if (has_source and r["source_stages"]) else [],
                    "intermediate_statuses": json.loads(r["intermediate_statuses"]) if (has_statuses and r["intermediate_statuses"]) else [],
                    "output_items": [],
                    "output_product_code": "",
                    "output_product_name": "",
                    "enabled_widgets": json.loads(r["enabled_widgets"]) if (has_widgets and r["enabled_widgets"]) else {},
                })

            if stages_data:
                return {
                    "stages": stages_data,
                    "component_properties": [],
                    "tracking_parameters": [],
                }, template_db_path
        except Exception:
            pass
        finally:
            if conn is not None:
                conn.close()

    return {"stages": [], "component_properties": [], "tracking_parameters": []}, "none"


def persist_default_stages_definition(definition_data):
    """Runtime customizations are stored per Production Unit in the active SQLite database;
    the read-only base template DB is never modified.
    """
    return "sqlite"


def normalize_pu_stages(pu):
    """Ensure unit_category (DIVISION / WORK_CENTER) and Division container invariants on
    existing stages of a PU without ever re-inserting template stages.
    """
    from identity.models import PipelineStage
    for st in PipelineStage.objects.filter(production_unit=pu):
        changed = False
        normalized_cat = st.resolve_unit_category()
        if st.unit_category != normalized_cat:
            st.unit_category = normalized_cat
            changed = True
        if st.unit_category == WorkUnitCategory.DIVISION:
            if (
                st.bom_inputs or st.output_items or st.output_product_code or st.output_product_name
                or st.assigned_parameters or st.custom_fields or st.enabled_widgets or st.parent_stage_key
            ):
                st.bom_inputs = []
                st.output_items = []
                st.output_product_code = ''
                st.output_product_name = ''
                st.assigned_parameters = []
                st.custom_fields = []
                st.enabled_widgets = {}
                st.parent_stage_key = ''
                st.is_subassembly = False
                changed = True
        if changed:
            st.save()


def ensure_default_stages(pu):
    """Provision generic baseline Divisions and Work Centers from the immutable base PU
    template DB ONLY when the Production Unit currently has zero stages.

    Never injects template units, Master BoM items, or parameters into an existing or
    already-customized Production Unit.
    """
    from identity.models import PipelineStage

    if PipelineStage.objects.filter(production_unit=pu).exists():
        normalize_pu_stages(pu)
        return

    definition, _ = load_default_stages_definition()
    default_stages = definition.get("stages", [])

    for item in default_stages:
        skey = item["stage_key"]
        raw_cat = (item.get("unit_category") or "").strip().upper()
        parent_key = (item.get("parent_stage_key") or "").strip()
        if (
            raw_cat in WorkUnitCategory.DIVISION_ALIASES
            or item.get("assembly_type") in WorkUnitCategory.LEGACY_DIVISION_ASSEMBLY_TYPES
            or skey in WorkUnitCategory.LEGACY_DIVISION_KEYS
        ):
            canonical_cat = WorkUnitCategory.DIVISION
        else:
            canonical_cat = WorkUnitCategory.WORK_CENTER

        is_div = (canonical_cat == WorkUnitCategory.DIVISION)
        widgets = {} if is_div else (
            dict(item.get("enabled_widgets"))
            if isinstance(item.get("enabled_widgets"), dict) and item.get("enabled_widgets")
            else {
                "tag_printer": {"enabled": True, "label_size": "standard_sticker", "include_qr": True, "include_barcode": True},
                "auto_tag_generator": {"enabled": True, "prefix": f"{skey[:3]}-", "digits": 5, "include_date": True},
                "tag_scanner": {"enabled": True, "verify_against_bom": True},
            }
        )
        PipelineStage.objects.create(
            production_unit=pu,
            stage_key=skey,
            name=item["name"],
            sequence_num=item["sequence_num"],
            description=item["description"],
            is_subassembly=(not is_div and bool(parent_key)),
            assembly_type=WorkUnitCategory.DIVISION if is_div else WorkUnitCategory.WORK_CENTER,
            unit_category=canonical_cat,
            parent_stage_key='' if is_div else parent_key,
            stage_role='' if is_div else (item.get("stage_role") or ''),
            allow_drop_faulty=None if is_div else item.get("allow_drop_faulty"),
            assigned_parameters=[],
            mutable_parameters=[],
            bom_inputs=[],
            source_stages=[] if is_div else list(item.get("source_stages") or []),
            intermediate_statuses=[] if is_div else list(item.get("intermediate_statuses") or []),
            output_items=[],
            output_product_code='',
            output_product_name='',
            enabled_widgets=widgets,
        )

class StageCustomizationListView(APIView):
    """GET/POST /api/v1/settings/stages: lists and creates customizable stages & sub-assemblies."""
    def get(self, request):
        from identity.models import PipelineStage, ProductionUnit
        pu_id = request.query_params.get('pu_id')
        if pu_id:
            pu = ProductionUnit.objects.filter(id=pu_id).first()
            if pu:
                normalize_pu_stages(pu)
            stages = PipelineStage.objects.filter(production_unit_id=pu_id).order_by('sequence_num', 'id')
        else:
            active_pu = ProductionUnit.objects.first()
            if active_pu:
                normalize_pu_stages(active_pu)
                stages = PipelineStage.objects.filter(production_unit=active_pu).order_by('sequence_num', 'id')
            else:
                stages = []

        return api_response(data=[serialize_customization_stage(s) for s in stages])

    def post(self, request):
        from identity.models import PipelineStage, ProductionUnit
        pu_id = request.data.get('pu_id')
        pu = None
        if pu_id:
            pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            pu = ProductionUnit.objects.first()
        if not pu:
            return api_response(success=False, error="No Production Unit found. Please create a Production Unit first.", status_code=status.HTTP_400_BAD_REQUEST)


        skey = request.data.get('stage_key', '').strip().upper()
        sname = request.data.get('name', '').strip()
        if not skey or not sname:
            return api_response(success=False, error="Stage Key and Name are required", status_code=status.HTTP_400_BAD_REQUEST)

        if PipelineStage.objects.filter(production_unit=pu, stage_key=skey).exists():
            return api_response(success=False, error=f"Stage with key '{skey}' already exists in this production unit", status_code=status.HTTP_409_CONFLICT)

        is_sub = bool(request.data.get('is_subassembly', False))
        seq = int(request.data.get('sequence_num', 1))
        desc = request.data.get('description', '').strip()
        out_code = request.data.get('output_product_code', '').strip()
        out_name = request.data.get('output_product_name', '').strip()
        out_items = request.data.get('output_items', [])
        if not out_items and (out_code or out_name):
            out_items = [{"item_code": out_code, "name": out_name, "unit": "pcs", "description": ""}]
        elif out_items and (not out_code or not out_name):
            out_code = out_items[0].get('item_code', '')
            out_name = out_items[0].get('name', '')
        bom_inputs = request.data.get('bom_inputs', [])
        source_stages = request.data.get('source_stages', [])
        assigned_params = request.data.get('assigned_parameters', [])
        mutable_params = request.data.get('mutable_parameters', [])

        raw_category = request.data.get('unit_category', '').strip().upper()
        parent_input = (request.data.get('parent_division_key') or request.data.get('parent_stage_key') or '').strip().upper()
        if raw_category in WorkUnitCategory.DIVISION_ALIASES:
            unit_category = WorkUnitCategory.DIVISION
        elif raw_category in WorkUnitCategory.WORK_CENTER_ALIASES:
            unit_category = WorkUnitCategory.WORK_CENTER
        elif not raw_category:
            if not is_sub and not parent_input and 'BUILD' in skey:
                unit_category = WorkUnitCategory.DIVISION
            else:
                unit_category = WorkUnitCategory.WORK_CENTER
        else:
            return api_response(
                success=False,
                error=f"Invalid unit category '{raw_category}'. Must be 'DIVISION' or 'WORK_CENTER'.",
                status_code=status.HTTP_400_BAD_REQUEST
            )

        # STRICT VALIDATION: Divisions coordinate Work Centers and cannot define inputs, outputs, parameter specs, or widgets
        if unit_category == WorkUnitCategory.DIVISION:
            has_inputs = bool(bom_inputs) or bool(source_stages)
            has_outputs = bool(out_items or out_code or out_name)
            has_params = bool(assigned_params)
            has_fields = bool(request.data.get('custom_fields'))
            if has_inputs or has_outputs or has_params or has_fields:
                return api_response(
                    success=False,
                    error="Divisions are containers that coordinate Work Centers and cannot define inputs, outputs, or parameter tracking specifications. All specs must be defined in Work Centers.",
                    status_code=status.HTTP_400_BAD_REQUEST
                )
            bom_inputs = []
            source_stages = []
            out_items = []
            out_code = ''
            out_name = ''
            assigned_params = []
            mutable_params = []
            parent_stage_key = ''
            is_sub = False
            assembly_type = WorkUnitCategory.DIVISION
            stage_role = ''
            allow_drop_faulty = False
            enabled_widgets = {}
        else:  # WORK_CENTER (top-level or belonging to a Division)
            raw_role = str(request.data.get('stage_role', '') or '').strip().upper()
            if raw_role and raw_role not in StageRole.VALID:
                return api_response(
                    success=False,
                    error=f"Invalid stage_role '{raw_role}'. Must be one of: {', '.join(sorted(StageRole.VALID))}.",
                    status_code=status.HTTP_400_BAD_REQUEST
                )
            stage_role = raw_role
            raw_drop = request.data.get('allow_drop_faulty', None)
            allow_drop_faulty = None if raw_drop is None or raw_drop == '' else _parse_bool(raw_drop, default=False)
            parent_stage_key = parent_input
            if not parent_stage_key and (is_sub or raw_category in WorkUnitCategory.SUBUNIT_ALIASES):
                fallback_parent = PipelineStage.objects.filter(
                    production_unit=pu, stage_key__in=['SUBASSEMBLY', 'MAIN_ASSEMBLY', 'BUILD']
                ).first() or PipelineStage.objects.filter(
                    production_unit=pu, unit_category__in=WorkUnitCategory.DIVISION_ALIASES
                ).first()
                parent_stage_key = fallback_parent.stage_key if fallback_parent else 'SUBASSEMBLY'
            if parent_stage_key:
                parent_stage = PipelineStage.objects.filter(production_unit=pu, stage_key=parent_stage_key).first()
                if not parent_stage:
                    return api_response(success=False, error=f"Parent Division '{parent_stage_key}' does not exist in this production unit", status_code=status.HTTP_404_NOT_FOUND)
                # Ensure parent is a DIVISION
                if parent_stage.unit_category not in WorkUnitCategory.DIVISION_ALIASES:
                    parent_stage.unit_category = WorkUnitCategory.DIVISION
                    parent_stage.assembly_type = WorkUnitCategory.DIVISION
                    parent_stage.bom_inputs = []
                    parent_stage.output_items = []
                    parent_stage.output_product_code = ''
                    parent_stage.output_product_name = ''
                    parent_stage.assigned_parameters = []
                    parent_stage.custom_fields = []
                    parent_stage.enabled_widgets = {}
                    parent_stage.save()
                unit_category = WorkUnitCategory.WORK_CENTER
                is_sub = True
                assembly_type = WorkUnitCategory.WORK_CENTER
            else:
                unit_category = WorkUnitCategory.WORK_CENTER
                is_sub = False
                assembly_type = WorkUnitCategory.WORK_CENTER
            enabled_widgets = request.data.get('enabled_widgets', {})
            if not enabled_widgets:
                enabled_widgets = {
                    "tag_printer": {"enabled": True, "label_size": "standard_sticker", "include_qr": True, "include_barcode": True},
                    "auto_tag_generator": {"enabled": True, "prefix": f"{skey[:3]}-", "digits": 5, "include_date": True},
                    "tag_scanner": {"enabled": True, "verify_against_bom": True},
                    "instructions_pdf": {"enabled": False, "title": "Workstation Instructions"},
                }

        clean_source_stages = [str(k).strip() for k in source_stages if str(k).strip() and str(k).strip() != skey] if isinstance(source_stages, list) else []
        validated_bom_inputs = []
        if unit_category != WorkUnitCategory.DIVISION and isinstance(bom_inputs, list) and len(bom_inputs) > 0:
            from identity.views import _validate_stage_bom_inputs_for_sources
            validated_bom_inputs, bom_err = _validate_stage_bom_inputs_for_sources(
                pu, skey, clean_source_stages, bom_inputs
            )
            if bom_err:
                return api_response(success=False, error=bom_err, status_code=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            stage = PipelineStage.objects.create(
                production_unit=pu,
                stage_key=skey,
                name=sname,
                sequence_num=seq,
                description=desc,
                is_subassembly=is_sub,
                assembly_type=assembly_type,
                unit_category=unit_category,
                stage_role=stage_role,
                allow_drop_faulty=allow_drop_faulty,
                parent_stage_key=parent_stage_key,
                output_product_code=out_code,
                output_product_name=out_name,
                output_items=out_items if isinstance(out_items, list) else [],
                bom_inputs=validated_bom_inputs,
                source_stages=clean_source_stages,
                assigned_parameters=assigned_params if isinstance(assigned_params, list) else [],
                mutable_parameters=mutable_params if isinstance(mutable_params, list) else [],
                enabled_widgets=enabled_widgets if isinstance(enabled_widgets, dict) else {}
            )
        return api_response(data=serialize_customization_stage(stage), status_code=status.HTTP_201_CREATED)

class StageCustomizationDetailView(APIView):
    """GET/PUT/DELETE /api/v1/settings/stages/<stage_id>"""
    def get(self, request, stage_id):
        from identity.models import PipelineStage
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(success=False, error="Stage not found", status_code=status.HTTP_404_NOT_FOUND)
        return api_response(data=serialize_customization_stage(stage))

    def put(self, request, stage_id):
        from identity.models import PipelineStage, StageFinishedProduct
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(success=False, error="Stage not found", status_code=status.HTTP_404_NOT_FOUND)

        with transaction.atomic():
            if 'stage_key' in request.data:
                new_key = request.data['stage_key'].strip().upper()
                old_key = stage.stage_key
                if new_key and new_key != old_key:
                    if PipelineStage.objects.filter(production_unit=stage.production_unit, stage_key=new_key).exclude(id=stage.id).exists():
                        return api_response(success=False, error=f"Stage with key '{new_key}' already exists in this production unit", status_code=status.HTTP_409_CONFLICT)
                    stage.stage_key = new_key
                    # Cascade parent_stage_key for child subassemblies
                    PipelineStage.objects.filter(production_unit=stage.production_unit, parent_stage_key=old_key).update(parent_stage_key=new_key)
                    # Update finished products referencing this stage
                    StageFinishedProduct.objects.filter(production_unit=stage.production_unit, stage_key=old_key).update(stage_key=new_key)

            if 'unit_category' in request.data:
                new_cat = request.data['unit_category'].strip().upper()
                if new_cat in WorkUnitCategory.DIVISION_ALIASES:
                    new_cat = WorkUnitCategory.DIVISION
                elif new_cat in WorkUnitCategory.WORK_CENTER_ALIASES:
                    new_cat = WorkUnitCategory.WORK_CENTER
                else:
                    return api_response(
                        success=False,
                        error=f"Invalid unit category '{new_cat}'. Must be 'DIVISION' or 'WORK_CENTER'.",
                        status_code=status.HTTP_400_BAD_REQUEST
                    )
                stage.unit_category = new_cat

            # STRICT VALIDATION: Divisions coordinate Work Centers and cannot have inputs, outputs, parameters, or widgets
            if stage.unit_category in WorkUnitCategory.DIVISION_ALIASES:
                stage.unit_category = WorkUnitCategory.DIVISION
                has_inputs = ('bom_inputs' in request.data and bool(request.data['bom_inputs'])) or ('source_stages' in request.data and bool(request.data['source_stages']))
                has_outputs = ('output_items' in request.data and bool(request.data['output_items']))
                has_out_code = bool(request.data.get('output_product_code'))
                has_out_name = bool(request.data.get('output_product_name'))
                has_params = ('assigned_parameters' in request.data and bool(request.data['assigned_parameters']))
                has_fields = ('custom_fields' in request.data and bool(request.data['custom_fields']))
                if has_inputs or has_outputs or has_out_code or has_out_name or has_params or has_fields:
                    return api_response(
                        success=False,
                        error="Divisions are containers that coordinate Work Centers and cannot define inputs, outputs, or parameter tracking specifications. All specs must be defined in Work Centers.",
                        status_code=status.HTTP_400_BAD_REQUEST
                    )
                stage.bom_inputs = []
                stage.source_stages = []
                stage.output_items = []
                stage.output_product_code = ''
                stage.output_product_name = ''
                stage.assigned_parameters = []
                stage.mutable_parameters = []
                stage.custom_fields = []
                stage.enabled_widgets = {}
                from customization.instructions_pdf import delete_stage_instructions_pdf
                delete_stage_instructions_pdf(stage, save_model=False)
                stage.stage_role = ''
                stage.allow_drop_faulty = False
                stage.parent_stage_key = ''
                stage.is_subassembly = False
                stage.assembly_type = WorkUnitCategory.DIVISION
            else:  # WORK_CENTER
                if 'parent_division_key' in request.data:
                    stage.parent_stage_key = (request.data['parent_division_key'] or '').strip().upper()
                elif 'parent_stage_key' in request.data:
                    stage.parent_stage_key = (request.data['parent_stage_key'] or '').strip().upper()
                stage.unit_category = WorkUnitCategory.WORK_CENTER
                stage.is_subassembly = bool(stage.parent_stage_key)
                if 'enabled_widgets' in request.data:
                    from customization.instructions_pdf import merge_widgets_with_instructions_meta
                    raw_w = request.data['enabled_widgets'] if isinstance(request.data['enabled_widgets'], dict) else {}
                    stage.enabled_widgets = merge_widgets_with_instructions_meta(stage, raw_w)
                if 'stage_role' in request.data:
                    raw_role = str(request.data.get('stage_role') or '').strip().upper()
                    if raw_role and raw_role not in StageRole.VALID:
                        return api_response(
                            success=False,
                            error=f"Invalid stage_role '{raw_role}'. Must be one of: {', '.join(sorted(StageRole.VALID))}.",
                            status_code=status.HTTP_400_BAD_REQUEST
                        )
                    stage.stage_role = raw_role
                if 'allow_drop_faulty' in request.data:
                    raw_drop = request.data.get('allow_drop_faulty')
                    stage.allow_drop_faulty = None if raw_drop is None or raw_drop == '' else _parse_bool(raw_drop, default=False)

            if 'name' in request.data: stage.name = request.data['name'].strip()
            if 'sequence_num' in request.data: stage.sequence_num = int(request.data['sequence_num'])
            if 'description' in request.data: stage.description = request.data['description']
            if 'assembly_type' in request.data: stage.assembly_type = request.data['assembly_type'].strip()

            if stage.unit_category not in WorkUnitCategory.DIVISION_ALIASES:
                if 'output_items' in request.data:
                    stage.output_items = request.data['output_items'] if isinstance(request.data['output_items'], list) else []
                    if stage.output_items and len(stage.output_items) > 0:
                        first = stage.output_items[0]
                        stage.output_product_code = first.get('item_code', '')
                        stage.output_product_name = first.get('name', '')
                if 'output_product_code' in request.data: stage.output_product_code = request.data['output_product_code'].strip()
                if 'output_product_name' in request.data: stage.output_product_name = request.data['output_product_name'].strip()
                if 'source_stages' in request.data:
                    raw_srcs = request.data['source_stages']
                    stage.source_stages = [str(k).strip() for k in raw_srcs if str(k).strip() and str(k).strip() != stage.stage_key] if isinstance(raw_srcs, list) else []
                if 'bom_inputs' in request.data:
                    raw_bi = request.data['bom_inputs'] if isinstance(request.data['bom_inputs'], list) else []
                    if raw_bi:
                        from identity.views import _validate_stage_bom_inputs_for_sources
                        validated_bi, bom_err = _validate_stage_bom_inputs_for_sources(
                            stage.production_unit, stage.stage_key, stage.source_stages or [], raw_bi
                        )
                        if bom_err:
                            return api_response(success=False, error=bom_err, status_code=status.HTTP_400_BAD_REQUEST)
                        stage.bom_inputs = validated_bi
                    else:
                        stage.bom_inputs = []
                elif 'source_stages' in request.data and stage.bom_inputs:
                    # Prune any existing bom_inputs whose source_stage_key is no longer in source_stages
                    allowed_src_set = set(stage.source_stages or [])
                    stage.bom_inputs = [
                        bi for bi in (stage.bom_inputs or [])
                        if isinstance(bi, dict) and (not bi.get('source_stage_key') or bi.get('source_stage_key') in allowed_src_set)
                    ]
                if 'assigned_parameters' in request.data: stage.assigned_parameters = request.data['assigned_parameters'] if isinstance(request.data['assigned_parameters'], list) else []
                if 'mutable_parameters' in request.data: stage.mutable_parameters = request.data['mutable_parameters'] if isinstance(request.data['mutable_parameters'], list) else []

            stage.save()
        return api_response(data=serialize_customization_stage(stage))

    def delete(self, request, stage_id):
        from identity.models import PipelineStage
        from customization.instructions_pdf import delete_stage_instructions_pdf
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(success=False, error="Stage not found", status_code=status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            # Clean up stored instructions PDFs for child stages and this stage
            for child in PipelineStage.objects.filter(production_unit=stage.production_unit, parent_stage_key=stage.stage_key):
                delete_stage_instructions_pdf(child, save_model=False)
            delete_stage_instructions_pdf(stage, save_model=False)
            # Cascade delete child stages to avoid orphans
            PipelineStage.objects.filter(production_unit=stage.production_unit, parent_stage_key=stage.stage_key).delete()
            stage.delete()
        return api_response(data={"message": f"Stage '{stage_id}' deleted successfully"})


def _is_stage_admin(request, stage) -> bool:
    django_req = getattr(request, '_request', request)
    if getattr(django_req, 'is_server_admin', False):
        return True
    user = getattr(django_req, 'current_user', None)
    if not user:
        return False
    from identity.models import UserRole
    return UserRole.objects.filter(
        user=user,
        production_unit_id=stage.production_unit_id,
        role__in=['PU_ADMIN', 'SERVER_ADMIN', 'SERVER_SUPER_ADMIN'],
    ).exists()


def _request_actor_label(request) -> str:
    django_req = getattr(request, '_request', request)
    user = getattr(django_req, 'current_user', None)
    if user:
        return getattr(user, 'email', '') or getattr(user, 'full_name', '') or 'Admin'
    return 'Admin'


class StageInstructionsPdfView(APIView):
    """GET/POST/DELETE /api/v1/settings/stages/<stage_id>/instructions-pdf
    Admin uploads or deletes a PDF instructions document for a standalone unit or subunit.
    Authorized workstation users (when widget enabled) or admins can stream the PDF.
    """

    def get(self, request, stage_id):
        from django.http import FileResponse
        from identity.models import PipelineStage
        from identity.views import _user_can_work_in_stage
        from customization.instructions_pdf import (
            is_instructions_pdf_widget_enabled,
            resolve_stage_pdf_abspath,
        )

        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(success=False, error="Stage not found", status_code=status.HTTP_404_NOT_FOUND)

        is_admin = _is_stage_admin(request, stage)
        if not is_admin:
            if not _user_can_work_in_stage(request, stage.production_unit_id, stage.stage_key):
                return api_response(success=False, error="You are not authorized to access instructions for this unit.", status_code=status.HTTP_403_FORBIDDEN)
            if not is_instructions_pdf_widget_enabled(stage):
                return api_response(success=False, error="Instructions PDF widget is not enabled for this unit.", status_code=status.HTTP_403_FORBIDDEN)

        pdf_path = resolve_stage_pdf_abspath(stage)
        if not pdf_path or not pdf_path.is_file():
            return api_response(success=False, error="No instructions PDF uploaded for this unit.", status_code=status.HTTP_404_NOT_FOUND)

        resp = FileResponse(open(pdf_path, 'rb'), content_type='application/pdf')
        filename = stage.instructions_pdf_name or f"{stage.stage_key}_instructions.pdf"
        resp['Content-Disposition'] = f'inline; filename="{filename}"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-store'
        return resp

    def post(self, request, stage_id):
        from identity.models import PipelineStage
        from identity.views import _log_audit
        from customization.instructions_pdf import save_stage_instructions_pdf

        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(success=False, error="Stage not found", status_code=status.HTTP_404_NOT_FOUND)
        if not _is_stage_admin(request, stage):
            return api_response(success=False, error="Only administrators can upload workstation instructions.", status_code=status.HTTP_403_FORBIDDEN)

        uploaded_file = request.FILES.get('file') or request.FILES.get('pdf')
        title = request.data.get('title')
        raw_enable = request.data.get('enable')
        enable_flag = None if raw_enable in (None, '') else _parse_bool(raw_enable, default=True)
        actor = _request_actor_label(request)

        try:
            save_stage_instructions_pdf(stage, uploaded_file, actor=actor, title=title, enable=enable_flag)
        except ValueError as exc:
            return api_response(success=False, error=str(exc), status_code=status.HTTP_400_BAD_REQUEST)

        _log_audit(
            actor=actor,
            action='STAGE_INSTRUCTIONS_PDF_UPLOADED',
            entity_type='PipelineStage',
            entity_id=str(stage.id),
            production_unit_id=stage.production_unit_id,
            details={
                "stage_key": stage.stage_key,
                "filename": stage.instructions_pdf_name,
                "size_bytes": stage.instructions_pdf_size,
            },
        )
        return api_response(data=serialize_customization_stage(stage), status_code=status.HTTP_200_OK)

    def delete(self, request, stage_id):
        from identity.models import PipelineStage
        from identity.views import _log_audit
        from customization.instructions_pdf import delete_stage_instructions_pdf

        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(success=False, error="Stage not found", status_code=status.HTTP_404_NOT_FOUND)
        if not _is_stage_admin(request, stage):
            return api_response(success=False, error="Only administrators can remove workstation instructions.", status_code=status.HTTP_403_FORBIDDEN)

        old_name = stage.instructions_pdf_name
        delete_stage_instructions_pdf(stage, save_model=True)
        _log_audit(
            actor=_request_actor_label(request),
            action='STAGE_INSTRUCTIONS_PDF_DELETED',
            entity_type='PipelineStage',
            entity_id=str(stage.id),
            production_unit_id=stage.production_unit_id,
            details={"stage_key": stage.stage_key, "removed_filename": old_name},
        )
        return api_response(data=serialize_customization_stage(stage), status_code=status.HTTP_200_OK)


class StageReorderView(APIView):
    """POST /api/v1/settings/stages/reorder: swap or explicitly reorder peer stages or subunits."""
    def post(self, request):
        from identity.models import PipelineStage

        ordered_ids = request.data.get('ordered_ids')
        if ordered_ids and isinstance(ordered_ids, list):
            stages_by_id = {
                str(s.id): s
                for s in PipelineStage.objects.filter(id__in=ordered_ids)
            }
            ordered_stages = [stages_by_id[str(sid)] for sid in ordered_ids if str(sid) in stages_by_id]
            if not ordered_stages:
                return api_response(success=False, error="No valid stages found for ordered_ids", status_code=status.HTTP_404_NOT_FOUND)
            pu = ordered_stages[0].production_unit
            parent_key = ordered_stages[0].parent_stage_key
            if any(s.production_unit_id != pu.id or s.parent_stage_key != parent_key for s in ordered_stages):
                return api_response(
                    success=False,
                    error="All reordered items must belong to the same production unit and parent container",
                    status_code=status.HTTP_400_BAD_REQUEST
                )
            with transaction.atomic():
                for idx, st in enumerate(ordered_stages, start=1):
                    st.sequence_num = idx
                    st.save(update_fields=['sequence_num'])
            all_stages = PipelineStage.objects.filter(production_unit=pu).order_by('sequence_num', 'id')
            return api_response(data=[serialize_customization_stage(s) for s in all_stages])

        stage_id = request.data.get('stage_id')
        direction = request.data.get('direction', 'up').lower()

        if not stage_id:
            return api_response(success=False, error="stage_id or ordered_ids is required", status_code=status.HTTP_400_BAD_REQUEST)

        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(success=False, error="Stage not found", status_code=status.HTTP_404_NOT_FOUND)

        pu = stage.production_unit
        # Reorder peer units within the same container (all top-level units when parent_stage_key == '',
        # or all constituent Subunits sharing the same parent_stage_key)
        peers = list(PipelineStage.objects.filter(
            production_unit=pu,
            parent_stage_key=stage.parent_stage_key,
        ).order_by('sequence_num', 'id'))

        idx = next((i for i, s in enumerate(peers) if s.id == stage.id), -1)
        if idx == -1:
            return api_response(success=False, error="Stage not found in peer group", status_code=status.HTTP_400_BAD_REQUEST)

        target_idx = idx - 1 if direction in ['up', 'earlier', 'left'] else idx + 1
        if 0 <= target_idx < len(peers):
            peers[idx], peers[target_idx] = peers[target_idx], peers[idx]
            with transaction.atomic():
                for pos, p_stage in enumerate(peers, start=1):
                    if p_stage.sequence_num != pos:
                        p_stage.sequence_num = pos
                        p_stage.save(update_fields=['sequence_num'])

        all_stages = PipelineStage.objects.filter(production_unit=pu).order_by('sequence_num', 'id')
        return api_response(data=[serialize_customization_stage(s) for s in all_stages])


class MasterBomComponentCsvImportView(APIView):
    """POST /api/v1/settings/bom-components/import-csv: bulk import/update Master BoM components via CSV."""
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        from identity.models import ProductionUnit
        from customization.csv_import import read_uploaded_csv, validate_bom_components_csv

        pu_id = (
            request.data.get('pu_id')
            or request.query_params.get('pu_id')
            or ''
        ).strip()
        pu = ProductionUnit.objects.filter(id=pu_id).first() if pu_id else ProductionUnit.objects.first()
        if not pu:
            return api_response(
                success=False,
                error="Production Unit not found. Select a Production Unit before uploading BoM CSV.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        headers, rows, parse_err = read_uploaded_csv(request)
        if parse_err:
            return JsonResponse({"success": False, "error": parse_err, "errors": [{"row": 1, "field": "file", "error": parse_err}]}, status=status.HTTP_400_BAD_REQUEST)

        validated, errors = validate_bom_components_csv(headers, rows)
        if errors:
            return JsonResponse({
                "success": False,
                "error": f"CSV validation failed with {len(errors)} error(s). No BoM components were imported.",
                "errors": errors,
            }, status=status.HTTP_400_BAD_REQUEST)

        created_count = 0
        updated_count = 0
        saved_items = []
        with transaction.atomic():
            for item in validated:
                comp, created = MasterBomComponent.objects.update_or_create(
                    production_unit=pu,
                    component_id=item["component_id"],
                    defaults={
                        "component_name": item["component_name"],
                        "category": item["category"],
                        "is_traceable": item["is_traceable"],
                        "description": item["description"],
                        "is_active": True,
                    },
                )
                if created:
                    created_count += 1
                else:
                    updated_count += 1
                saved_items.append(serialize_master_bom_component(comp))

        return api_response(
            data={
                "message": f"Imported {len(saved_items)} BoM component(s) ({created_count} created, {updated_count} updated).",
                "created_count": created_count,
                "updated_count": updated_count,
                "total_processed": len(saved_items),
                "components": saved_items,
            },
            status_code=status.HTTP_201_CREATED if created_count > 0 else status.HTTP_200_OK,
        )


class ComponentPropertyCsvImportView(APIView):
    """POST /api/v1/settings/component-properties/import-csv: bulk import/update Recorded Parameters via CSV."""
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        from identity.models import ProductionUnit
        from customization.csv_import import read_uploaded_csv, validate_parameters_csv

        pu_id = (
            request.data.get('pu_id')
            or request.query_params.get('pu_id')
            or ''
        ).strip()
        pu = ProductionUnit.objects.filter(id=pu_id).first() if pu_id else ProductionUnit.objects.first()
        if not pu:
            return api_response(
                success=False,
                error="Production Unit not found. Select a Production Unit before uploading Parameters CSV.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        headers, rows, parse_err = read_uploaded_csv(request)
        if parse_err:
            return JsonResponse({"success": False, "error": parse_err, "errors": [{"row": 1, "field": "file", "error": parse_err}]}, status=status.HTTP_400_BAD_REQUEST)

        validated, errors = validate_parameters_csv(headers, rows)
        if errors:
            return JsonResponse({
                "success": False,
                "error": f"CSV validation failed with {len(errors)} error(s). No parameters were imported.",
                "errors": errors,
            }, status=status.HTTP_400_BAD_REQUEST)

        created_count = 0
        updated_count = 0
        saved_items = []
        with transaction.atomic():
            for item in validated:
                prop, created = ComponentPropertyDefinition.objects.update_or_create(
                    production_unit=pu,
                    param_key=item["param_key"],
                    param_type='COMPONENT_PROPERTY',
                    defaults={
                        "name": item["name"],
                        "data_type": item["data_type"],
                        "unit": item["unit"],
                        "options": item["options"],
                        "default_value": item["default_value"],
                        "is_required": item["is_required"],
                        "is_critical": item["is_critical"],
                        "description": item["description"],
                    },
                )
                if created:
                    created_count += 1
                else:
                    updated_count += 1
                saved_items.append(serialize_component_property_def(prop))

        return api_response(
            data={
                "message": f"Imported {len(saved_items)} parameter(s) ({created_count} created, {updated_count} updated).",
                "created_count": created_count,
                "updated_count": updated_count,
                "total_processed": len(saved_items),
                "parameters": saved_items,
            },
            status_code=status.HTTP_201_CREATED if created_count > 0 else status.HTTP_200_OK,
        )



