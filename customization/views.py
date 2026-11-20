import json
import uuid
from django.http import JsonResponse
from django.conf import settings as django_settings
from rest_framework.views import APIView
from rest_framework import status
from django.db import transaction, models
from customization.models import (
    InvenTreeSetting, MasterBomComponent, ComponentPropertyDefinition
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
        from identity.models import ServerAdmin, TenantUser, PipelineStage
        active_admins = ServerAdmin.objects.filter(is_active=True).count()
        active_users = TenantUser.objects.filter(is_active=True).count()
        stages_count = PipelineStage.objects.count()

        data = {
            "service": "masar-manufacturing-portal",
            "page_title": "Masar Customization",
            "auth_mode": "Local bcrypt database",
            "active_admins_count": active_admins,
            "active_users_count": active_users,
            "master_bom_components_count": MasterBomComponent.objects.count(),
            "component_properties_count": ComponentPropertyDefinition.objects.count(),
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
        "component_id": c.component_id,
        "component_name": c.component_name,
        "description": c.description,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }

def serialize_component_property_def(p):
    return {
        "id": str(p.id),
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
    """GET/POST /api/v1/settings/bom-components: master superset of BoM components."""
    def get(self, request):
        qs = MasterBomComponent.objects.all().order_by('component_id')
        search = request.query_params.get('search')
        if search:
            qs = qs.filter(
                models.Q(component_id__icontains=search) |
                models.Q(component_name__icontains=search) |
                models.Q(description__icontains=search)
            )
        
        # Seed default components if none exist
        if not qs.exists() and not search:
            defaults = [
                ("COMP-OPT-001", "1550nm CW Laser Diode", "Continuous Wave DFB laser source for optical transmission"),
                ("COMP-OPT-002", "Single-Photon Detector", "InGaAs avalanche photodiode quantum receiver module"),
                ("COMP-ELEC-001", "FPGA Modulation Board", "High-speed pulse pattern generator and carrier processing board"),
                ("COMP-MECH-001", "IP67 Enclosure Chassis", "Precision machined anodized aluminum cleanroom enclosure"),
            ]
            for cid, cname, cdesc in defaults:
                MasterBomComponent.objects.create(
                    component_id=cid,
                    component_name=cname,
                    description=cdesc
                )
            qs = MasterBomComponent.objects.all().order_by('component_id')

        return api_response(data=[serialize_master_bom_component(c) for c in qs])

    def post(self, request):
        cid = request.data.get('component_id', '').strip()
        cname = request.data.get('component_name', '').strip()
        desc = request.data.get('description', '').strip()

        if not cid or not cname:
            return api_response(success=False, error="Component ID and Component Name are required", status_code=status.HTTP_400_BAD_REQUEST)

        if len(cid) > 32:
            return api_response(success=False, error="Component ID cannot exceed 32 characters", status_code=status.HTTP_400_BAD_REQUEST)

        if len(cname) > 64:
            return api_response(success=False, error="Component Name cannot exceed 64 characters", status_code=status.HTTP_400_BAD_REQUEST)

        if MasterBomComponent.objects.filter(component_id=cid).exists():
            return api_response(success=False, error=f"Component ID '{cid}' already exists", status_code=status.HTTP_409_CONFLICT)

        with transaction.atomic():
            comp = MasterBomComponent.objects.create(
                component_id=cid,
                component_name=cname,
                description=desc
            )
        return api_response(data=serialize_master_bom_component(comp), status_code=status.HTTP_201_CREATED)

class MasterBomComponentDetailView(APIView):
    """GET/PUT/DELETE /api/v1/settings/bom-components/<component_id>"""
    def get(self, request, component_id):
        comp = MasterBomComponent.objects.filter(component_id=component_id).first()
        if not comp:
            comp = MasterBomComponent.objects.filter(id=component_id).first() if len(component_id) == 36 else None
        if not comp:
            return api_response(success=False, error="Component not found", status_code=status.HTTP_404_NOT_FOUND)
        return api_response(data=serialize_master_bom_component(comp))

    def put(self, request, component_id):
        comp = MasterBomComponent.objects.filter(component_id=component_id).first()
        if not comp:
            comp = MasterBomComponent.objects.filter(id=component_id).first() if len(component_id) == 36 else None
        if not comp:
            return api_response(success=False, error="Component not found", status_code=status.HTTP_404_NOT_FOUND)

        new_cid = request.data.get('component_id', '').strip()
        if new_cid and new_cid != comp.component_id:
            if len(new_cid) > 32:
                return api_response(success=False, error="Component ID cannot exceed 32 characters", status_code=status.HTTP_400_BAD_REQUEST)
            if MasterBomComponent.objects.filter(component_id=new_cid).exclude(id=comp.id).exists():
                return api_response(success=False, error=f"Component ID '{new_cid}' already in use", status_code=status.HTTP_409_CONFLICT)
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
        if not comp:
            comp = MasterBomComponent.objects.filter(id=component_id).first() if len(component_id) == 36 else None
        if not comp:
            return api_response(success=False, error="Component not found", status_code=status.HTTP_404_NOT_FOUND)
        comp.delete()
        return api_response(data={"message": f"Component '{component_id}' deleted successfully"})

class ComponentPropertyDefinitionListView(APIView):
    """GET/POST /api/v1/settings/component-properties: superset of component properties."""
    def get(self, request):
        qs = ComponentPropertyDefinition.objects.all().order_by('property_key')
        
        # Seed default properties if empty
        if not qs.exists():
            defaults = [
                ("serial_number", "Serial Number", "TEXT", True, "Unique serial number, barcode, or UID for item-level tracking"),
                ("manufacturer", "Manufacturer", "TEXT", False, "OEM brand, fab foundry, or supplier manufacturer name"),
                ("batch_lot", "Batch / Lot Number", "TEXT", False, "Cleanroom synthesis batch or wafer lot number"),
                ("part_number", "Manufacturer Part Number (MPN)", "TEXT", False, "Official manufacturer or vendor part reference code"),
            ]
            for pkey, pname, ptype, preq, pdesc in defaults:
                ComponentPropertyDefinition.objects.create(
                    property_key=pkey,
                    property_name=pname,
                    data_type=ptype,
                    is_required=preq,
                    description=pdesc
                )
            qs = ComponentPropertyDefinition.objects.all().order_by('property_key')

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

        if ComponentPropertyDefinition.objects.filter(property_key=pkey).exists():
            return api_response(success=False, error=f"Property Key '{pkey}' already exists", status_code=status.HTTP_409_CONFLICT)

        with transaction.atomic():
            prop = ComponentPropertyDefinition.objects.create(
                property_key=pkey,
                property_name=pname,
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
        prop = ComponentPropertyDefinition.objects.filter(property_key=property_key).first()
        if not prop:
            prop = ComponentPropertyDefinition.objects.filter(id=property_key).first() if len(property_key) == 36 else None
        if not prop:
            return api_response(success=False, error="Property definition not found", status_code=status.HTTP_404_NOT_FOUND)
        return api_response(data=serialize_component_property_def(prop))

    def put(self, request, property_key):
        prop = ComponentPropertyDefinition.objects.filter(property_key=property_key).first()
        if not prop:
            prop = ComponentPropertyDefinition.objects.filter(id=property_key).first() if len(property_key) == 36 else None
        if not prop:
            return api_response(success=False, error="Property definition not found", status_code=status.HTTP_404_NOT_FOUND)

        if 'property_name' in request.data:
            pname = request.data.get('property_name', '').strip()
            if not pname:
                return api_response(success=False, error="Property Name cannot be empty", status_code=status.HTTP_400_BAD_REQUEST)
            if len(pname) > 128:
                return api_response(success=False, error="Property Name cannot exceed 128 characters", status_code=status.HTTP_400_BAD_REQUEST)
            prop.property_name = pname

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
        prop = ComponentPropertyDefinition.objects.filter(property_key=property_key).first()
        if not prop:
            prop = ComponentPropertyDefinition.objects.filter(id=property_key).first() if len(property_key) == 36 else None
        if not prop:
            return api_response(success=False, error="Property definition not found", status_code=status.HTTP_404_NOT_FOUND)
        prop.delete()
        return api_response(data={"message": f"Property '{property_key}' deleted successfully"})

def serialize_customization_stage(s):
    return {
        "id": str(s.id),
        "stage_key": s.stage_key,
        "name": s.name,
        "sequence_num": s.sequence_num,
        "description": s.description,
        "assembly_type": s.assembly_type,
        "is_subassembly": s.is_subassembly,
        "parent_stage_key": s.parent_stage_key,
        "output_product_name": s.output_product_name,
        "output_product_code": s.output_product_code,
        "bom_inputs": s.bom_inputs or [],
        "assigned_parameters": s.assigned_parameters or [],
        "created_at": s.created_at.isoformat(),
    }

class StageCustomizationListView(APIView):
    """GET/POST /api/v1/settings/stages: lists and creates customizable stages & sub-assemblies."""
    def get(self, request):
        from identity.models import PipelineStage, ProductionUnit, Organization
        pu_id = request.query_params.get('pu_id')
        if pu_id:
            stages = PipelineStage.objects.filter(production_unit_id=pu_id).order_by('sequence_num')
        else:
            stages = PipelineStage.objects.all().order_by('sequence_num')

        # Auto-seed standard stages if none exist
        if not stages.exists():
            org = Organization.objects.first()
            if not org:
                org = Organization.objects.create(slug="tii-industrial", name="Technology Innovation Institute (TII)")
            pu = ProductionUnit.objects.filter(organization=org).first()
            if not pu:
                pu = ProductionUnit.objects.create(organization=org, code="PU-CLEANROOM-01", name="Cleanroom Unit 01")

            default_stages = [
                ("OPTICAL_ALIGNMENT", "Optical Bench Alignment", 1, "Precision laser and collimator beam alignment", False, "", "COMP-OPT-001", "1550nm Laser Diode Assembly", [{"item_code": "COMP-OPT-001", "name": "1550nm CW Laser Diode", "quantity": 1}], ["serial_number", "manufacturer"]),
                ("BUILD_SUB_LASER", "Laser Diode Sub-Assembly", 2, "Laser diode sub-assembly with thermal TEC mount", True, "BUILD", "COMP-OPT-001", "1550nm Laser Diode Sub-Assembly", [{"item_code": "COMP-OPT-001", "name": "1550nm CW Laser Diode", "quantity": 1}], ["serial_number", "manufacturer", "batch_lot"]),
                ("BUILD_SUB_RECEIVER", "Quantum Receiver Sub-Assembly", 3, "Single-photon detector and optical receiver assembly", True, "BUILD", "COMP-OPT-002", "Single-Photon Detector Module", [{"item_code": "COMP-OPT-002", "name": "Single-Photon Detector", "quantity": 1}], ["serial_number", "manufacturer"]),
                ("INSPECTION_QA", "Quality Assurance Gate", 4, "Final acceptance and optical FAT characterization", False, "", "COMP-MECH-001", "Certified QKD Module", [{"item_code": "COMP-MECH-001", "name": "IP67 Enclosure Chassis", "quantity": 1}], ["serial_number", "batch_lot"]),
            ]
            for skey, sname, sseq, sdesc, is_sub, parent_k, out_code, out_name, bom_in, params in default_stages:
                PipelineStage.objects.create(
                    production_unit=pu,
                    stage_key=skey,
                    name=sname,
                    sequence_num=sseq,
                    description=sdesc,
                    is_subassembly=is_sub,
                    assembly_type="BUILD_SUBASSEMBLY" if is_sub else "STANDARD_STAGE",
                    parent_stage_key=parent_k,
                    output_product_code=out_code,
                    output_product_name=out_name,
                    bom_inputs=bom_in,
                    assigned_parameters=params
                )
            stages = PipelineStage.objects.all().order_by('sequence_num')

        return api_response(data=[serialize_customization_stage(s) for s in stages])

    def post(self, request):
        from identity.models import PipelineStage, ProductionUnit, Organization
        pu_id = request.data.get('pu_id')
        pu = None
        if pu_id:
            pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            pu = ProductionUnit.objects.first()
        if not pu:
            org = Organization.objects.first()
            if not org:
                org = Organization.objects.create(slug="tii-industrial", name="Technology Innovation Institute (TII)")
            pu = ProductionUnit.objects.create(organization=org, code="PU-CLEANROOM-01", name="Cleanroom Unit 01")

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
        bom_inputs = request.data.get('bom_inputs', [])
        assigned_params = request.data.get('assigned_parameters', [])

        with transaction.atomic():
            stage = PipelineStage.objects.create(
                production_unit=pu,
                stage_key=skey,
                name=sname,
                sequence_num=seq,
                description=desc,
                is_subassembly=is_sub,
                assembly_type="BUILD_SUBASSEMBLY" if is_sub else "STANDARD_STAGE",
                parent_stage_key="BUILD" if is_sub else request.data.get('parent_stage_key', ''),
                output_product_code=out_code,
                output_product_name=out_name,
                bom_inputs=bom_inputs if isinstance(bom_inputs, list) else [],
                assigned_parameters=assigned_params if isinstance(assigned_params, list) else []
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
        from identity.models import PipelineStage
        stage = PipelineStage.objects.filter(id=stage_id).first()
        if not stage:
            return api_response(success=False, error="Stage not found", status_code=status.HTTP_404_NOT_FOUND)

        if 'name' in request.data: stage.name = request.data['name'].strip()
        if 'sequence_num' in request.data: stage.sequence_num = int(request.data['sequence_num'])
        if 'description' in request.data: stage.description = request.data['description']
        if 'is_subassembly' in request.data:
            stage.is_subassembly = bool(request.data['is_subassembly'])
            stage.assembly_type = "BUILD_SUBASSEMBLY" if stage.is_subassembly else "STANDARD_STAGE"
            if stage.is_subassembly and not stage.parent_stage_key:
                stage.parent_stage_key = "BUILD"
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
        stage.delete()
        return api_response(data={"message": f"Stage '{stage_id}' deleted successfully"})


