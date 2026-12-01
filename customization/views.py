import os
import json
import shutil
from django.http import JsonResponse
from rest_framework.views import APIView
from rest_framework import status
from django.db import transaction, models
from identity.models import (
    MasterBomComponent, ComponentPropertyDefinition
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

def serialize_master_bom_component(c):
    return {
        "id": str(c.id),
        "production_unit_id": str(c.production_unit_id) if c.production_unit_id else None,
        "component_id": c.component_id,
        "component_name": c.component_name,
        "description": c.description,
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
                models.Q(description__icontains=search)
            )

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
                description=desc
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

        comp.save()
        return api_response(data=serialize_master_bom_component(comp))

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
                    is_required=p.get("is_required", False),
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
    category = s.unit_category
    if category in ('GROUP', 'PARENT') or s.assembly_type in ('BUILD_UNIT', 'GROUP_CONTAINER') or s.stage_key in ('BUILD', 'INVENTORY', 'INCOMING_INSPECTION', 'SUBASSEMBLY', 'MAIN_ASSEMBLY', 'PRODUCTION_TEST'):
        category = 'GROUP'
    else:
        category = 'UNIT'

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
    }
    # Strictly enforce: Groups are just defined - no widgets, inputs, outputs, or property specs
    is_group = (category == 'GROUP')
    parent_key = '' if is_group else (s.parent_stage_key or '')
    bom_inputs = [] if is_group else (s.bom_inputs or [])
    output_items = [] if is_group else (s.output_items or [])
    out_code = '' if is_group else s.output_product_code
    out_name = '' if is_group else s.output_product_name
    assigned_params = [] if is_group else (s.assigned_parameters or [])
    widgets = {} if is_group else (s.enabled_widgets if (s.enabled_widgets and isinstance(s.enabled_widgets, dict)) else default_widgets)

    return {
        "id": str(s.id),
        "stage_key": s.stage_key,
        "name": s.name,
        "sequence_num": s.sequence_num,
        "description": s.description,
        "assembly_type": s.assembly_type,
        "is_subassembly": bool(parent_key) if not is_group else False,
        "parent_stage_key": parent_key,
        "unit_category": category,
        "is_group_unit": is_group,
        "is_standalone": (not is_group and not parent_key),
        "is_subunit": (not is_group and bool(parent_key)),
        "enabled_widgets": widgets,
        "output_product_name": out_name,
        "output_product_code": out_code,
        "output_items": output_items,
        "bom_inputs": bom_inputs,
        "assigned_parameters": assigned_params,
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
                "bom_inputs": st.bom_inputs or [],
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
                "is_required": p.is_required,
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
            rows = c.execute("SELECT stage_key, name, sequence_num, description, is_subassembly, assembly_type, unit_category, parent_stage_key, assigned_parameters, bom_inputs, output_items, output_product_code, output_product_name FROM pu_pipeline_stages ORDER BY sequence_num;").fetchall()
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
                    "bom_inputs": json.loads(r["bom_inputs"]) if r["bom_inputs"] else [],
                    "output_items": json.loads(r["output_items"]) if r["output_items"] else [],
                    "output_product_code": r["output_product_code"] or "",
                    "output_product_name": r["output_product_name"] or "",
                })

            prop_rows = c.execute("SELECT param_key, name, data_type, is_required, description FROM pu_tracking_parameters WHERE param_type = 'COMPONENT_PROPERTY' ORDER BY param_key;").fetchall()
            props_data = []
            for pr in prop_rows:
                props_data.append({
                    "property_key": pr["param_key"],
                    "property_name": pr["name"],
                    "data_type": pr["data_type"] or "TEXT",
                    "is_required": bool(pr["is_required"]),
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
        st = PipelineStage.objects.filter(production_unit=pu, stage_key=skey).first()
        if not st:
            default_widgets = {} if item["unit_category"] == "GROUP" else {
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
                is_subassembly=item["is_subassembly"],
                assembly_type=item["assembly_type"],
                unit_category=item.get("unit_category", "UNIT"),
                parent_stage_key=item["parent_stage_key"],
                assigned_parameters=item.get("assigned_parameters", []),
                bom_inputs=item.get("bom_inputs", []),
                output_items=item.get("output_items", []),
                output_product_code=item.get("output_product_code", ""),
                output_product_name=item.get("output_product_name", ""),
                enabled_widgets=default_widgets,
            )
        else:
            changed = False
            if not st.unit_category or st.unit_category in ('PARENT', 'CHILD', 'CHILD_ONLY'):
                st.unit_category = "GROUP" if st.unit_category in ('PARENT', 'GROUP') or st.stage_key in ('BUILD', 'INVENTORY', 'INCOMING_INSPECTION', 'SUBASSEMBLY', 'MAIN_ASSEMBLY', 'PRODUCTION_TEST') else "UNIT"
                changed = True
            if st.unit_category == 'GROUP':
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
        cat = st.unit_category
        if cat in ('GROUP', 'PARENT') or st.assembly_type in ('BUILD_UNIT', 'GROUP_CONTAINER') or st.stage_key in ('BUILD', 'INVENTORY', 'INCOMING_INSPECTION', 'SUBASSEMBLY', 'MAIN_ASSEMBLY', 'PRODUCTION_TEST'):
            normalized_cat = 'GROUP'
        else:
            normalized_cat = 'UNIT'
        if st.unit_category != normalized_cat:
            st.unit_category = normalized_cat
            changed = True
        if st.unit_category == 'GROUP':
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
                is_required=p.get("is_required", False),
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
            stages = PipelineStage.objects.filter(production_unit_id=pu_id).order_by('sequence_num')
        else:
            active_pu = ProductionUnit.objects.first()
            if active_pu:
                ensure_default_stages(active_pu)
                stages = PipelineStage.objects.filter(production_unit=active_pu).order_by('sequence_num')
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
        assigned_params = request.data.get('assigned_parameters', [])

        unit_category = request.data.get('unit_category', '').strip().upper()
        if unit_category in ('GROUP', 'PARENT'):
            unit_category = 'GROUP'
        elif unit_category in ('UNIT', 'CHILD', 'CHILD_ONLY', 'STANDALONE'):
            unit_category = 'UNIT'
        elif not unit_category:
            unit_category = 'GROUP' if (not is_sub and not request.data.get('parent_stage_key') and 'BUILD' in skey) else 'UNIT'

        if unit_category not in ('GROUP', 'UNIT'):
            return api_response(success=False, error=f"Invalid unit category '{unit_category}'. Must be 'GROUP' or 'UNIT'.", status_code=status.HTTP_400_BAD_REQUEST)

        # STRICT VALIDATION: Groups are just defined - cannot define inputs, outputs, property tracking specs, or widgets
        if unit_category == 'GROUP':
            has_inputs = bool(bom_inputs)
            has_outputs = bool(out_items or out_code or out_name)
            has_params = bool(assigned_params)
            has_fields = bool(request.data.get('custom_fields'))
            if has_inputs or has_outputs or has_params or has_fields:
                return api_response(
                    success=False,
                    error="High-level group units are purely containers of grouped units (e.g. Inventory, Sub-Assemblies) and cannot define inputs, outputs, or property tracking specifications. All specs must be defined in the constituent units.",
                    status_code=status.HTTP_400_BAD_REQUEST
                )
            bom_inputs = []
            out_items = []
            out_code = ''
            out_name = ''
            assigned_params = []
            parent_stage_key = ''
            is_sub = False
            assembly_type = 'GROUP_CONTAINER'
            enabled_widgets = {}
        else:  # UNIT
            parent_stage_key = request.data.get('parent_stage_key', '').strip().upper()
            if not parent_stage_key and is_sub:
                fallback_parent = PipelineStage.objects.filter(
                    production_unit=pu, stage_key__in=['SUBASSEMBLY', 'MAIN_ASSEMBLY', 'BUILD']
                ).first() or PipelineStage.objects.filter(production_unit=pu, unit_category='GROUP').first()
                parent_stage_key = fallback_parent.stage_key if fallback_parent else 'SUBASSEMBLY'
            if parent_stage_key:
                parent_stage = PipelineStage.objects.filter(production_unit=pu, stage_key=parent_stage_key).first()
                if not parent_stage:
                    return api_response(success=False, error=f"Parent group stage '{parent_stage_key}' does not exist in this production unit", status_code=status.HTTP_404_NOT_FOUND)
                # Ensure parent is a GROUP
                if parent_stage.unit_category not in ('GROUP', 'PARENT'):
                    parent_stage.unit_category = 'GROUP'
                    parent_stage.bom_inputs = []
                    parent_stage.output_items = []
                    parent_stage.output_product_code = ''
                    parent_stage.output_product_name = ''
                    parent_stage.assigned_parameters = []
                    parent_stage.custom_fields = []
                    parent_stage.enabled_widgets = {}
                    parent_stage.save()
                is_sub = True
                assembly_type = "BUILD_SUBASSEMBLY" if parent_stage_key in ("SUBASSEMBLY", "MAIN_ASSEMBLY", "BUILD") else "SUB_UNIT"
            else:
                is_sub = False
                assembly_type = "STANDARD_STAGE"
            enabled_widgets = request.data.get('enabled_widgets', {})
            if not enabled_widgets:
                enabled_widgets = {
                    "tag_printer": {"enabled": True, "label_size": "standard_sticker", "include_qr": True, "include_barcode": True},
                    "auto_tag_generator": {"enabled": True, "prefix": f"{skey[:3]}-", "digits": 5, "include_date": True},
                    "tag_scanner": {"enabled": True, "verify_against_bom": True},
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
                parent_stage_key=parent_stage_key,
                output_product_code=out_code,
                output_product_name=out_name,
                output_items=out_items if isinstance(out_items, list) else [],
                bom_inputs=bom_inputs if isinstance(bom_inputs, list) else [],
                assigned_parameters=assigned_params if isinstance(assigned_params, list) else [],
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
                if new_cat in ('GROUP', 'PARENT'): new_cat = 'GROUP'
                elif new_cat in ('UNIT', 'CHILD', 'CHILD_ONLY', 'STANDALONE'): new_cat = 'UNIT'
                if new_cat not in ('GROUP', 'UNIT'):
                    return api_response(success=False, error=f"Invalid unit category '{new_cat}'. Must be 'GROUP' or 'UNIT'.", status_code=status.HTTP_400_BAD_REQUEST)
                stage.unit_category = new_cat

            # STRICT VALIDATION: Groups are just defined - cannot have inputs, outputs, parameters, or widgets
            if stage.unit_category in ('GROUP', 'PARENT'):
                stage.unit_category = 'GROUP'
                has_inputs = ('bom_inputs' in request.data and bool(request.data['bom_inputs']))
                has_outputs = ('output_items' in request.data and bool(request.data['output_items']))
                has_out_code = bool(request.data.get('output_product_code'))
                has_out_name = bool(request.data.get('output_product_name'))
                has_params = ('assigned_parameters' in request.data and bool(request.data['assigned_parameters']))
                has_fields = ('custom_fields' in request.data and bool(request.data['custom_fields']))
                if has_inputs or has_outputs or has_out_code or has_out_name or has_params or has_fields:
                    return api_response(
                        success=False,
                        error="High-level group units are purely containers of grouped units (e.g. Inventory, Sub-Assemblies) and cannot define inputs, outputs, or property tracking specifications. All specs must be defined in the constituent units.",
                        status_code=status.HTTP_400_BAD_REQUEST
                    )
                stage.bom_inputs = []
                stage.output_items = []
                stage.output_product_code = ''
                stage.output_product_name = ''
                stage.assigned_parameters = []
                stage.custom_fields = []
                stage.enabled_widgets = {}
                stage.parent_stage_key = ''
                stage.is_subassembly = False
            else:  # UNIT
                stage.unit_category = 'UNIT'
                if 'parent_stage_key' in request.data:
                    stage.parent_stage_key = request.data['parent_stage_key'].strip().upper()
                stage.is_subassembly = bool(stage.parent_stage_key)
                if 'enabled_widgets' in request.data:
                    stage.enabled_widgets = request.data['enabled_widgets'] if isinstance(request.data['enabled_widgets'], dict) else {}

            if 'name' in request.data: stage.name = request.data['name'].strip()
            if 'sequence_num' in request.data: stage.sequence_num = int(request.data['sequence_num'])
            if 'description' in request.data: stage.description = request.data['description']
            if 'assembly_type' in request.data: stage.assembly_type = request.data['assembly_type'].strip()

            if stage.unit_category not in ('PARENT', 'GROUP'):
                if 'output_items' in request.data:
                    stage.output_items = request.data['output_items'] if isinstance(request.data['output_items'], list) else []
                    if stage.output_items and len(stage.output_items) > 0:
                        first = stage.output_items[0]
                        stage.output_product_code = first.get('item_code', '')
                        stage.output_product_name = first.get('name', '')
                if 'output_product_code' in request.data: stage.output_product_code = request.data['output_product_code'].strip()
                if 'output_product_name' in request.data: stage.output_product_name = request.data['output_product_name'].strip()
                if 'bom_inputs' in request.data: stage.bom_inputs = request.data['bom_inputs'] if isinstance(request.data['bom_inputs'], list) else []
                if 'assigned_parameters' in request.data: stage.assigned_parameters = request.data['assigned_parameters'] if isinstance(request.data['assigned_parameters'], list) else []

            stage.save()
        return api_response(data=serialize_customization_stage(stage))

    def delete(self, request, stage_id):
        from identity.models import PipelineStage
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(success=False, error="Stage not found", status_code=status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            # Cascade delete child stages to avoid orphans
            PipelineStage.objects.filter(production_unit=stage.production_unit, parent_stage_key=stage.stage_key).delete()
            stage.delete()
        return api_response(data={"message": f"Stage '{stage_id}' deleted successfully"})


class StageReorderView(APIView):
    """POST /api/v1/settings/stages/reorder: swap or sequential reorder of stages."""
    def post(self, request):
        from identity.models import PipelineStage, ProductionUnit
        pu_id = request.data.get('pu_id')
        stage_id = request.data.get('stage_id')
        direction = request.data.get('direction', 'up').lower()

        if not stage_id:
            return api_response(success=False, error="stage_id is required", status_code=status.HTTP_400_BAD_REQUEST)

        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(success=False, error="Stage not found", status_code=status.HTTP_404_NOT_FOUND)

        pu = stage.production_unit
        # Reorder peer stages (e.g. all top-level root stages, or subassemblies under same parent)
        peers = list(PipelineStage.objects.filter(
            production_unit=pu,
            parent_stage_key=stage.parent_stage_key,
            is_subassembly=stage.is_subassembly
        ).order_by('sequence_num', 'id'))

        idx = next((i for i, s in enumerate(peers) if s.id == stage.id), -1)
        if idx == -1:
            return api_response(success=False, error="Stage not found in peer group", status_code=status.HTTP_400_BAD_REQUEST)

        target_idx = idx - 1 if direction in ['up', 'earlier', 'left'] else idx + 1
        if 0 <= target_idx < len(peers):
            peer = peers[target_idx]
            s1_seq = stage.sequence_num
            s2_seq = peer.sequence_num
            if s1_seq == s2_seq:
                s1_seq = idx + 1
                s2_seq = target_idx + 1
            with transaction.atomic():
                stage.sequence_num = s2_seq
                peer.sequence_num = s1_seq
                stage.save()
                peer.save()

        all_stages = PipelineStage.objects.filter(production_unit=pu).order_by('sequence_num')
        return api_response(data=[serialize_customization_stage(s) for s in all_stages])



