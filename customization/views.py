import os
import json
from django.http import JsonResponse
from rest_framework.views import APIView
from rest_framework import status
from django.db import transaction, models
from identity.models import (
    MasterBomComponent, ComponentPropertyDefinition, UnitCategory, StageRole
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
        comp = MasterBomComponent.objects.filter(component_id=component_id).first()
        if not comp and len(component_id) == 36:
            comp = MasterBomComponent.objects.filter(id=component_id).first()
        if not comp:
            return api_response(success=False, error="Component not found", status_code=status.HTTP_404_NOT_FOUND)
        comp.delete()
        return api_response(data={"message": f"Component '{component_id}' deleted successfully"})

class ComponentPropertyDefinitionListView(APIView):
    """GET/POST /api/v1/settings/component-properties: superset of component properties."""
    def get(self, request):
        qs = ComponentPropertyDefinition.objects.filter(param_type='COMPONENT_PROPERTY').order_by('param_key')
        
        # Seed default properties from dynamic configuration definition if empty
        if not qs.exists():
            definition, _ = load_default_stages_definition()
            prop_defs = definition.get("component_properties", [])
            for p in prop_defs:
                pkey = p.get("property_key") or p.get("param_key")
                pname = p.get("property_name") or p.get("name")
                ComponentPropertyDefinition.objects.create(
                    param_key=pkey,
                    name=pname,
                    param_type='COMPONENT_PROPERTY',
                    data_type=p.get("data_type", "TEXT"),
                    default_value=p.get("default_value", ""),
                    options=p.get("options", []) if isinstance(p.get("options"), list) else [],
                    is_required=p.get("is_required", False),
                    is_critical=p.get("is_critical", False),
                    description=p.get("description", "")
                )
            qs = ComponentPropertyDefinition.objects.filter(param_type='COMPONENT_PROPERTY').order_by('param_key')

        return api_response(data=[serialize_component_property_def(p) for p in qs])

    def post(self, request):
        pkey = request.data.get('property_key', '').strip().lower().replace(' ', '_')
        pname = request.data.get('property_name', '').strip()
        data_type = request.data.get('data_type', 'TEXT').strip().upper()
        is_req = bool(request.data.get('is_required', False))
        desc = request.data.get('description', '').strip()
        default_val = str(request.data.get('default_value', '')).strip()
        options = request.data.get('options', [])

        if not pkey or not pname:
            return api_response(success=False, error="Property Key and Property Name are required", status_code=status.HTTP_400_BAD_REQUEST)

        if len(pkey) > 64:
            return api_response(success=False, error="Property Key cannot exceed 64 characters", status_code=status.HTTP_400_BAD_REQUEST)

        if len(pname) > 128:
            return api_response(success=False, error="Property Name cannot exceed 128 characters", status_code=status.HTTP_400_BAD_REQUEST)

        valid_types = ['TEXT', 'NUMERIC', 'BOOLEAN', 'SELECT']
        if data_type not in valid_types:
            data_type = 'TEXT'

        if ComponentPropertyDefinition.objects.filter(param_key=pkey, param_type='COMPONENT_PROPERTY').exists():
            return api_response(success=False, error=f"Property Key '{pkey}' already exists", status_code=status.HTTP_409_CONFLICT)

        with transaction.atomic():
            prop = ComponentPropertyDefinition.objects.create(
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

class ComponentPropertyDefinitionDetailView(APIView):
    """GET/PUT/DELETE /api/v1/settings/component-properties/<property_key>"""
    def get(self, request, property_key):
        prop = ComponentPropertyDefinition.objects.filter(param_key=property_key, param_type='COMPONENT_PROPERTY').first()
        if not prop and len(property_key) == 36:
            prop = ComponentPropertyDefinition.objects.filter(id=property_key, param_type='COMPONENT_PROPERTY').first()
        if not prop:
            return api_response(success=False, error="Property definition not found", status_code=status.HTTP_404_NOT_FOUND)
        return api_response(data=serialize_component_property_def(prop))

    def put(self, request, property_key):
        prop = ComponentPropertyDefinition.objects.filter(param_key=property_key, param_type='COMPONENT_PROPERTY').first()
        if not prop and len(property_key) == 36:
            prop = ComponentPropertyDefinition.objects.filter(id=property_key, param_type='COMPONENT_PROPERTY').first()
        if not prop:
            return api_response(success=False, error="Property definition not found", status_code=status.HTTP_404_NOT_FOUND)

        if 'property_name' in request.data:
            pname = request.data.get('property_name', '').strip()
            if not pname:
                return api_response(success=False, error="Property Name cannot be empty", status_code=status.HTTP_400_BAD_REQUEST)
            if len(pname) > 128:
                return api_response(success=False, error="Property Name cannot exceed 128 characters", status_code=status.HTTP_400_BAD_REQUEST)
            prop.name = pname

        if 'data_type' in request.data:
            dt = request.data.get('data_type', '').strip().upper()
            if dt in ['TEXT', 'NUMERIC', 'BOOLEAN', 'SELECT']:
                prop.data_type = dt

        if 'is_required' in request.data:
            prop.is_required = bool(request.data['is_required'])

        if 'description' in request.data:
            prop.description = request.data['description']

        if 'default_value' in request.data:
            prop.default_value = str(request.data['default_value'])

        if 'options' in request.data:
            prop.options = request.data['options'] if isinstance(request.data['options'], list) else []

        prop.save()
        return api_response(data=serialize_component_property_def(prop))

    def delete(self, request, property_key):
        prop = ComponentPropertyDefinition.objects.filter(param_key=property_key, param_type='COMPONENT_PROPERTY').first()
        if not prop and len(property_key) == 36:
            prop = ComponentPropertyDefinition.objects.filter(id=property_key, param_type='COMPONENT_PROPERTY').first()
        if not prop:
            return api_response(success=False, error="Property definition not found", status_code=status.HTTP_404_NOT_FOUND)
        prop.delete()
        return api_response(data={"message": f"Property '{property_key}' deleted successfully"})

def serialize_customization_stage(s):
    category = s.resolve_unit_category()
    is_composite = (category == UnitCategory.COMPOSITE_UNIT)
    is_subunit = (category == UnitCategory.SUBUNIT)
    is_standalone = (category == UnitCategory.STANDALONE_UNIT)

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
    # Strictly enforce: Composite Units coordinate Subunits and hold no widgets, inputs, outputs, or property specs
    from identity.views import _get_first_operational_stage_key
    first_op_key = _get_first_operational_stage_key(s.production_unit) if s.production_unit_id else ''
    is_first_op = (not is_composite and s.stage_key == first_op_key)
    parent_key = '' if is_composite else (s.parent_stage_key or '')
    bom_inputs = [] if is_composite else (s.bom_inputs or [])
    source_stages = [] if (is_composite or is_first_op) else (s.source_stages or [])
    output_items = [] if is_composite else (s.output_items or [])
    out_code = '' if is_composite else s.output_product_code
    out_name = '' if is_composite else s.output_product_name
    assigned_params = [] if is_composite else (s.assigned_parameters or [])
    mutable_params = [] if is_composite else (s.mutable_parameters or [])
    raw_widgets = s.enabled_widgets if (s.enabled_widgets and isinstance(s.enabled_widgets, dict)) else default_widgets
    widgets = {} if is_composite else merge_widgets_with_instructions_meta(s, raw_widgets)

    return {
        "id": str(s.id),
        "stage_key": s.stage_key,
        "name": s.name,
        "sequence_num": s.sequence_num,
        "description": s.description,
        "assembly_type": s.assembly_type,
        "parent_stage_key": parent_key,
        "unit_category": category,
        # Standardized flags
        "is_composite_unit": is_composite,
        "is_standalone_unit": is_standalone,
        "is_subunit": is_subunit,
        "is_first_operational_unit": is_first_op,
        "stage_role": "" if is_composite else s.resolve_stage_role(),
        "stage_role_explicit": "" if is_composite else (s.stage_role or ""),
        "allow_drop_faulty": False if is_composite else s.resolve_allow_drop_faulty(),
        "allow_drop_faulty_explicit": None if is_composite else s.allow_drop_faulty,
        # Backward-compatible legacy aliases
        "is_group_unit": is_composite,
        "is_standalone": is_standalone,
        "is_subassembly": is_subunit,
        "enabled_widgets": widgets,
        "output_product_name": out_name,
        "output_product_code": out_code,
        "output_items": output_items,
        "bom_inputs": bom_inputs,
        "source_stages": source_stages,
        "assigned_parameters": assigned_params,
        "mutable_parameters": mutable_params,
        "created_at": s.created_at.isoformat(),
    }

def load_default_stages_definition():
    """Load baseline stages, component properties, and tracking parameters from the SQLite database.
    If the active database or tables have no baseline stages, checks the repository default database
    (customization/defaults/masar_default.db) or fallback JSON definition.
    """
    import sqlite3
    from django.conf import settings
    from identity.models import PipelineStage, TrackingParameter, ComponentPropertyDefinition

    # First attempt: load directly from existing database records (from any established PU)
    stages_qs = PipelineStage.objects.all().order_by('sequence_num')
    if stages_qs.exists():
        seen_keys = set()
        stages_data = []
        for st in stages_qs:
            if st.stage_key in seen_keys:
                continue
            seen_keys.add(st.stage_key)
            stages_data.append({
                "stage_key": st.stage_key,
                "name": st.name,
                "sequence_num": st.sequence_num,
                "description": st.description,
                "is_subassembly": st.is_subassembly,
                "assembly_type": st.assembly_type,
                "unit_category": st.unit_category,
                "parent_stage_key": st.parent_stage_key,
                "assigned_parameters": st.assigned_parameters or [],
                "mutable_parameters": st.mutable_parameters or [],
                "bom_inputs": st.bom_inputs or [],
                "source_stages": st.source_stages or [],
                "output_items": st.output_items or [],
                "output_product_code": st.output_product_code or "",
                "output_product_name": st.output_product_name or "",
            })

        props_qs = ComponentPropertyDefinition.objects.filter(param_type='COMPONENT_PROPERTY').order_by('param_key')
        seen_props = set()
        props_data = []
        for p in props_qs:
            if p.param_key in seen_props:
                continue
            seen_props.add(p.param_key)
            props_data.append({
                "property_key": p.param_key,
                "property_name": p.name,
                "data_type": p.data_type,
                "default_value": p.default_value or "",
                "options": p.options if isinstance(p.options, list) else [],
                "is_required": p.is_required,
                "is_critical": p.is_critical,
                "description": p.description,
            })

        params_qs = TrackingParameter.objects.filter(param_type='STAGE').order_by('param_key')
        seen_params = set()
        params_data = []
        for tp in params_qs:
            if tp.param_key in seen_params:
                continue
            seen_params.add(tp.param_key)
            params_data.append({
                "param_key": tp.param_key,
                "name": tp.name,
                "unit": tp.unit or "",
                "data_type": tp.data_type or "TEXT",
                "is_critical": tp.is_critical,
            })

        if stages_data:
            return {
                "stages": stages_data,
                "component_properties": props_data,
                "tracking_parameters": params_data,
            }, "database"

    # Second attempt: read baseline from the default template sqlite database
    default_db_path = os.path.join(settings.BASE_DIR, 'customization', 'defaults', 'masar_default.db')
    if os.path.exists(default_db_path):
        try:
            conn = sqlite3.connect(default_db_path)
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            stage_cols = {col[1] for col in c.execute("PRAGMA table_info(pu_pipeline_stages);").fetchall()}
            has_mutable = "mutable_parameters" in stage_cols
            has_source = "source_stages" in stage_cols
            stage_select = (
                "SELECT stage_key, name, sequence_num, description, is_subassembly, assembly_type, "
                "unit_category, parent_stage_key, assigned_parameters, bom_inputs, output_items, "
                "output_product_code, output_product_name"
                + (", mutable_parameters" if has_mutable else "")
                + (", source_stages" if has_source else "")
                + " FROM pu_pipeline_stages ORDER BY sequence_num;"
            )
            rows = c.execute(stage_select).fetchall()
            stages_data = []
            seen_keys = set()
            for r in rows:
                k = r["stage_key"]
                if k in seen_keys:
                    continue
                seen_keys.add(k)
                stages_data.append({
                    "stage_key": k,
                    "name": r["name"],
                    "sequence_num": r["sequence_num"],
                    "description": r["description"] or "",
                    "is_subassembly": bool(r["is_subassembly"]),
                    "assembly_type": r["assembly_type"] or "",
                    "unit_category": r["unit_category"] or "UNIT",
                    "parent_stage_key": r["parent_stage_key"] or "",
                    "assigned_parameters": json.loads(r["assigned_parameters"]) if r["assigned_parameters"] else [],
                    "mutable_parameters": json.loads(r["mutable_parameters"]) if (has_mutable and r["mutable_parameters"]) else [],
                    "bom_inputs": json.loads(r["bom_inputs"]) if r["bom_inputs"] else [],
                    "source_stages": json.loads(r["source_stages"]) if (has_source and r["source_stages"]) else [],
                    "output_items": json.loads(r["output_items"]) if r["output_items"] else [],
                    "output_product_code": r["output_product_code"] or "",
                    "output_product_name": r["output_product_name"] or "",
                })

            param_cols = {col[1] for col in c.execute("PRAGMA table_info(pu_tracking_parameters);").fetchall()}
            has_default = "default_value" in param_cols
            has_options = "options" in param_cols
            has_critical = "is_critical" in param_cols
            prop_select = (
                "SELECT param_key, name, data_type, is_required, description"
                + (", default_value" if has_default else "")
                + (", options" if has_options else "")
                + (", is_critical" if has_critical else "")
                + " FROM pu_tracking_parameters WHERE param_type = 'COMPONENT_PROPERTY' ORDER BY param_key;"
            )
            prop_rows = c.execute(prop_select).fetchall()
            props_data = []
            for pr in prop_rows:
                raw_opts = pr["options"] if has_options else None
                parsed_opts = json.loads(raw_opts) if raw_opts else []
                props_data.append({
                    "property_key": pr["param_key"],
                    "property_name": pr["name"],
                    "data_type": pr["data_type"] or "TEXT",
                    "default_value": (pr["default_value"] or "") if has_default else "",
                    "options": parsed_opts if isinstance(parsed_opts, list) else [],
                    "is_required": bool(pr["is_required"]),
                    "is_critical": bool(pr["is_critical"]) if has_critical else False,
                    "description": pr["description"] or "",
                })

            param_rows = c.execute("SELECT param_key, name, unit, data_type, is_critical FROM pu_tracking_parameters WHERE param_type = 'STAGE' ORDER BY param_key;").fetchall()
            params_data = []
            for pr in param_rows:
                params_data.append({
                    "param_key": pr["param_key"],
                    "name": pr["name"],
                    "unit": pr["unit"] or "",
                    "data_type": pr["data_type"] or "TEXT",
                    "is_critical": bool(pr["is_critical"]),
                })
            conn.close()

            if stages_data:
                return {
                    "stages": stages_data,
                    "component_properties": props_data,
                    "tracking_parameters": params_data,
                }, default_db_path
        except Exception:
            pass

    return {"stages": [], "component_properties": [], "tracking_parameters": []}, "none"


def persist_default_stages_definition(definition_data):
    """Persist modified default stages definition into the SQLite database.
    Since humans modify stages through the web application, this updates the active database.
    """
    return "sqlite"

def ensure_default_stages(pu):
    """Ensure standard lifecycle stages, component properties, and tracking parameters
    are provisioned for a ProductionUnit from the SQLite database template.
    """
    from identity.models import PipelineStage
    definition, _ = load_default_stages_definition()
    default_stages = definition.get("stages", [])

    for item in default_stages:
        skey = item["stage_key"]
        raw_cat = (item.get("unit_category") or "").strip().upper()
        parent_key = (item.get("parent_stage_key") or "").strip()
        if (
            raw_cat in UnitCategory.COMPOSITE_ALIASES
            or item.get("assembly_type") in UnitCategory.LEGACY_COMPOSITE_ASSEMBLY_TYPES
            or skey in UnitCategory.LEGACY_COMPOSITE_KEYS
        ):
            canonical_cat = UnitCategory.COMPOSITE_UNIT
        elif raw_cat in UnitCategory.SUBUNIT_ALIASES or bool(parent_key):
            canonical_cat = UnitCategory.SUBUNIT
        else:
            canonical_cat = UnitCategory.STANDALONE_UNIT

        st = PipelineStage.objects.filter(production_unit=pu, stage_key=skey).first()
        if not st:
            default_widgets = {} if canonical_cat == UnitCategory.COMPOSITE_UNIT else {
                "tag_printer": {"enabled": True, "label_size": "standard_sticker", "include_qr": True, "include_barcode": True},
                "auto_tag_generator": {"enabled": True, "prefix": f"{skey[:3]}-", "digits": 5, "include_date": True},
                "tag_scanner": {"enabled": True, "verify_against_bom": True},
            }
            PipelineStage.objects.create(
                production_unit=pu,
                stage_key=skey,
                name=item["name"],
                sequence_num=item["sequence_num"],
                description=item["description"],
                is_subassembly=(canonical_cat == UnitCategory.SUBUNIT),
                assembly_type='COMPOSITE_UNIT' if canonical_cat == UnitCategory.COMPOSITE_UNIT else item["assembly_type"],
                unit_category=canonical_cat,
                parent_stage_key='' if canonical_cat == UnitCategory.COMPOSITE_UNIT else parent_key,
                assigned_parameters=[] if canonical_cat == UnitCategory.COMPOSITE_UNIT else item.get("assigned_parameters", []),
                mutable_parameters=[] if canonical_cat == UnitCategory.COMPOSITE_UNIT else item.get("mutable_parameters", []),
                bom_inputs=[] if canonical_cat == UnitCategory.COMPOSITE_UNIT else item.get("bom_inputs", []),
                source_stages=[] if canonical_cat == UnitCategory.COMPOSITE_UNIT else item.get("source_stages", []),
                output_items=[] if canonical_cat == UnitCategory.COMPOSITE_UNIT else item.get("output_items", []),
                output_product_code='' if canonical_cat == UnitCategory.COMPOSITE_UNIT else item.get("output_product_code", ""),
                output_product_name='' if canonical_cat == UnitCategory.COMPOSITE_UNIT else item.get("output_product_name", ""),
                enabled_widgets=default_widgets,
            )
        else:
            changed = False
            resolved = st.resolve_unit_category()
            if st.unit_category != resolved:
                st.unit_category = resolved
                changed = True
            if st.unit_category == UnitCategory.COMPOSITE_UNIT:
                if st.bom_inputs or st.output_items or st.output_product_code or st.output_product_name or st.assigned_parameters or st.custom_fields or st.enabled_widgets or st.parent_stage_key:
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

    # Backfill any remaining stages for this PU
    for st in PipelineStage.objects.filter(production_unit=pu):
        changed = False
        normalized_cat = st.resolve_unit_category()
        if st.unit_category != normalized_cat:
            st.unit_category = normalized_cat
            changed = True
        if st.unit_category == UnitCategory.COMPOSITE_UNIT:
            if st.bom_inputs or st.output_items or st.output_product_code or st.output_product_name or st.assigned_parameters or st.custom_fields or st.enabled_widgets or st.parent_stage_key:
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

    # Provision component properties for the PU from definition
    prop_defs = definition.get("component_properties", [])
    for p in prop_defs:
        pkey = p.get("property_key") or p.get("param_key")
        pname = p.get("property_name") or p.get("name")
        if not ComponentPropertyDefinition.objects.filter(production_unit=pu, param_key=pkey, param_type='COMPONENT_PROPERTY').exists():
            ComponentPropertyDefinition.objects.create(
                production_unit=pu,
                param_key=pkey,
                name=pname,
                param_type='COMPONENT_PROPERTY',
                data_type=p.get("data_type", "TEXT"),
                default_value=p.get("default_value", ""),
                options=p.get("options", []) if isinstance(p.get("options"), list) else [],
                is_required=p.get("is_required", False),
                is_critical=p.get("is_critical", False),
                description=p.get("description", "")
            )

    # Provision tracking parameters for the PU from definition
    from identity.models import TrackingParameter
    tracking_params = definition.get("tracking_parameters", [])
    for tp in tracking_params:
        if not TrackingParameter.objects.filter(production_unit=pu, param_key=tp["param_key"]).exists():
            TrackingParameter.objects.create(
                production_unit=pu,
                param_key=tp["param_key"],
                name=tp["name"],
                unit=tp.get("unit", ""),
                data_type=tp.get("data_type", "TEXT"),
                is_critical=tp.get("is_critical", False)
            )

class StageCustomizationListView(APIView):
    """GET/POST /api/v1/settings/stages: lists and creates customizable stages & sub-assemblies."""
    def get(self, request):
        from identity.models import PipelineStage, ProductionUnit
        pu_id = request.query_params.get('pu_id')
        if pu_id:
            pu = ProductionUnit.objects.filter(id=pu_id).first()
            if pu:
                ensure_default_stages(pu)
            stages = PipelineStage.objects.filter(production_unit_id=pu_id).order_by('sequence_num', 'id')
        else:
            active_pu = ProductionUnit.objects.first()
            if active_pu:
                ensure_default_stages(active_pu)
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
        parent_input = request.data.get('parent_stage_key', '').strip().upper()
        if raw_category in UnitCategory.COMPOSITE_ALIASES:
            unit_category = UnitCategory.COMPOSITE_UNIT
        elif raw_category in UnitCategory.SUBUNIT_ALIASES:
            unit_category = UnitCategory.SUBUNIT
        elif raw_category in UnitCategory.STANDALONE_ALIASES:
            unit_category = UnitCategory.SUBUNIT if (parent_input or is_sub) else UnitCategory.STANDALONE_UNIT
        elif not raw_category:
            if not is_sub and not parent_input and 'BUILD' in skey:
                unit_category = UnitCategory.COMPOSITE_UNIT
            elif is_sub or parent_input:
                unit_category = UnitCategory.SUBUNIT
            else:
                unit_category = UnitCategory.STANDALONE_UNIT
        else:
            return api_response(
                success=False,
                error=f"Invalid unit category '{raw_category}'. Must be 'COMPOSITE_UNIT', 'STANDALONE_UNIT', or 'SUBUNIT'.",
                status_code=status.HTTP_400_BAD_REQUEST
            )

        # STRICT VALIDATION: Composite Units coordinate Subunits and cannot define inputs, outputs, property specs, or widgets
        if unit_category == UnitCategory.COMPOSITE_UNIT:
            has_inputs = bool(bom_inputs) or bool(source_stages)
            has_outputs = bool(out_items or out_code or out_name)
            has_params = bool(assigned_params)
            has_fields = bool(request.data.get('custom_fields'))
            if has_inputs or has_outputs or has_params or has_fields:
                return api_response(
                    success=False,
                    error="Composite Units are containers that coordinate Subunits and cannot define inputs, outputs, or property tracking specifications. All specs must be defined in their constituent Subunits or Standalone Units.",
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
            assembly_type = 'COMPOSITE_UNIT'
            stage_role = ''
            allow_drop_faulty = False
            enabled_widgets = {}
        else:  # STANDALONE_UNIT or SUBUNIT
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
            if not parent_stage_key and (is_sub or unit_category == UnitCategory.SUBUNIT):
                fallback_parent = PipelineStage.objects.filter(
                    production_unit=pu, stage_key__in=['SUBASSEMBLY', 'MAIN_ASSEMBLY', 'BUILD']
                ).first() or PipelineStage.objects.filter(
                    production_unit=pu, unit_category__in=UnitCategory.COMPOSITE_ALIASES
                ).first()
                parent_stage_key = fallback_parent.stage_key if fallback_parent else 'SUBASSEMBLY'
            if parent_stage_key:
                parent_stage = PipelineStage.objects.filter(production_unit=pu, stage_key=parent_stage_key).first()
                if not parent_stage:
                    return api_response(success=False, error=f"Parent Composite Unit '{parent_stage_key}' does not exist in this production unit", status_code=status.HTTP_404_NOT_FOUND)
                # Ensure parent is a COMPOSITE_UNIT
                if parent_stage.unit_category not in UnitCategory.COMPOSITE_ALIASES:
                    parent_stage.unit_category = UnitCategory.COMPOSITE_UNIT
                    parent_stage.assembly_type = 'COMPOSITE_UNIT'
                    parent_stage.bom_inputs = []
                    parent_stage.output_items = []
                    parent_stage.output_product_code = ''
                    parent_stage.output_product_name = ''
                    parent_stage.assigned_parameters = []
                    parent_stage.custom_fields = []
                    parent_stage.enabled_widgets = {}
                    parent_stage.save()
                unit_category = UnitCategory.SUBUNIT
                is_sub = True
                assembly_type = 'SUBUNIT'
            else:
                unit_category = UnitCategory.STANDALONE_UNIT
                is_sub = False
                assembly_type = 'STANDALONE_UNIT'
            enabled_widgets = request.data.get('enabled_widgets', {})
            if not enabled_widgets:
                enabled_widgets = {
                    "tag_printer": {"enabled": True, "label_size": "standard_sticker", "include_qr": True, "include_barcode": True},
                    "auto_tag_generator": {"enabled": True, "prefix": f"{skey[:3]}-", "digits": 5, "include_date": True},
                    "tag_scanner": {"enabled": True, "verify_against_bom": True},
                    "instructions_pdf": {"enabled": False, "title": "Workstation Instructions"},
                }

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
                bom_inputs=bom_inputs if isinstance(bom_inputs, list) else [],
                source_stages=[str(k).strip() for k in source_stages if str(k).strip()] if isinstance(source_stages, list) else [],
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
                if new_cat in UnitCategory.COMPOSITE_ALIASES:
                    new_cat = UnitCategory.COMPOSITE_UNIT
                elif new_cat in UnitCategory.SUBUNIT_ALIASES:
                    new_cat = UnitCategory.SUBUNIT
                elif new_cat in UnitCategory.STANDALONE_ALIASES:
                    parent_after = request.data.get('parent_stage_key', stage.parent_stage_key).strip().upper()
                    new_cat = UnitCategory.SUBUNIT if parent_after else UnitCategory.STANDALONE_UNIT
                else:
                    return api_response(
                        success=False,
                        error=f"Invalid unit category '{new_cat}'. Must be 'COMPOSITE_UNIT', 'STANDALONE_UNIT', or 'SUBUNIT'.",
                        status_code=status.HTTP_400_BAD_REQUEST
                    )
                stage.unit_category = new_cat

            # STRICT VALIDATION: Composite Units coordinate Subunits and cannot have inputs, outputs, parameters, or widgets
            if stage.unit_category in UnitCategory.COMPOSITE_ALIASES:
                stage.unit_category = UnitCategory.COMPOSITE_UNIT
                has_inputs = ('bom_inputs' in request.data and bool(request.data['bom_inputs'])) or ('source_stages' in request.data and bool(request.data['source_stages']))
                has_outputs = ('output_items' in request.data and bool(request.data['output_items']))
                has_out_code = bool(request.data.get('output_product_code'))
                has_out_name = bool(request.data.get('output_product_name'))
                has_params = ('assigned_parameters' in request.data and bool(request.data['assigned_parameters']))
                has_fields = ('custom_fields' in request.data and bool(request.data['custom_fields']))
                if has_inputs or has_outputs or has_out_code or has_out_name or has_params or has_fields:
                    return api_response(
                        success=False,
                        error="Composite Units are containers that coordinate Subunits and cannot define inputs, outputs, or property tracking specifications. All specs must be defined in their constituent Subunits or Standalone Units.",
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
                stage.assembly_type = 'COMPOSITE_UNIT'
            else:  # STANDALONE_UNIT or SUBUNIT
                if 'parent_stage_key' in request.data:
                    stage.parent_stage_key = request.data['parent_stage_key'].strip().upper()
                if stage.parent_stage_key:
                    stage.unit_category = UnitCategory.SUBUNIT
                    stage.is_subassembly = True
                else:
                    stage.unit_category = UnitCategory.STANDALONE_UNIT
                    stage.is_subassembly = False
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

            if stage.unit_category not in UnitCategory.COMPOSITE_ALIASES:
                if 'output_items' in request.data:
                    stage.output_items = request.data['output_items'] if isinstance(request.data['output_items'], list) else []
                    if stage.output_items and len(stage.output_items) > 0:
                        first = stage.output_items[0]
                        stage.output_product_code = first.get('item_code', '')
                        stage.output_product_name = first.get('name', '')
                if 'output_product_code' in request.data: stage.output_product_code = request.data['output_product_code'].strip()
                if 'output_product_name' in request.data: stage.output_product_name = request.data['output_product_name'].strip()
                if 'bom_inputs' in request.data:
                    stage.bom_inputs = request.data['bom_inputs'] if isinstance(request.data['bom_inputs'], list) else []
                if 'source_stages' in request.data:
                    raw_srcs = request.data['source_stages']
                    stage.source_stages = [str(k).strip() for k in raw_srcs if str(k).strip() and str(k).strip() != stage.stage_key] if isinstance(raw_srcs, list) else []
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



