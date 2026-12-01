import uuid
from django.utils import timezone
from django.db import models, transaction
from django.http import JsonResponse
from rest_framework.views import APIView
from rest_framework import status
from identity.models import (
    ProductionUnit, TenantUser,
    UserRole, PipelineStage,
    StageFinishedProduct, ApiToken, TrackingParameter,
    ProcuredComponent
)

def api_response(success=True, data=None, error=None, status_code=200):
    payload = {"success": success}
    if data is not None:
        payload["data"] = data
    if error is not None:
        payload["error"] = error
    return JsonResponse(payload, status=status_code)

class UnifiedLoginView(APIView):
    """POST /api/v1/identity/login: authenticates ServerAdmin, then TenantUser."""
    def post(self, request):
        email = request.data.get('email', '').strip()
        password = request.data.get('password', '')

        if not email or not password:
            return JsonResponse({"error": "Invalid login request payload"}, status=status.HTTP_400_BAD_REQUEST)

        # Failsafe: bootstrap default admin and production unit if empty
        if TenantUser.objects.filter(is_server_admin=True).count() == 0:
            from identity.seed import seed_initial_data
            seed_initial_data()

        # 1. Check Server Admin
        admin = TenantUser.objects.filter(email__iexact=email, is_server_admin=True).first()
        if not admin and email.lower() in ('admin', 'admin@tii.ae', 'gangaram', 'ganga.ram@tii.ae', 'administrator'):
            admin = TenantUser.objects.filter(is_server_admin=True, is_active=True).first()

        if admin and admin.check_password(password):
            if not admin.is_active:
                return JsonResponse({"error": "Administrator account is inactive"}, status=status.HTTP_403_FORBIDDEN)
            token = f"adm_{uuid.uuid4().hex}"
            ApiToken.objects.create(token=token, user=admin, is_server_admin=True)
            admin.last_login_at = timezone.now()
            admin.save()
            admin_name = admin.full_name
            if not admin_name or admin_name == password or admin.check_password(admin_name):
                admin_name = "Server Admin"
            return JsonResponse({
                "is_server_admin": True,
                "token": token,
                "admin": {
                    "id": str(admin.id),
                    "email": admin.email,
                    "full_name": admin_name,
                    "role": admin.role,
                    "is_active": admin.is_active,
                }
            })

        # 2. Check Tenant User
        user = TenantUser.objects.filter(email__iexact=email).first()
        if not user and email.lower() in ('operator', 'operator@tii.ae'):
            user = TenantUser.objects.filter(email__iexact='operator@tii.ae').first()

        if user and user.check_password(password):
            if not user.is_active:
                return JsonResponse({
                    "error": "Account is not yet activated. Please use the 'Accept Invitation & Register' tab with your one-time password to complete registration."
                }, status=status.HTTP_403_FORBIDDEN)
            token = f"usr_{uuid.uuid4().hex}"
            ApiToken.objects.create(token=token, user=user, is_server_admin=False)
            user.last_login_at = timezone.now()
            roles = []
            for r in user.roles.select_related('production_unit').all():
                roles.append({
                    "role": r.role,
                    "production_unit_id": str(r.production_unit_id) if r.production_unit_id else None,
                    "production_unit_code": r.production_unit.code if r.production_unit else "",
                    "production_unit_name": r.production_unit.name if r.production_unit else ""
                })
            user_name = user.full_name
            if not user_name or user_name == password or user.check_password(user_name):
                user_name = user.email.split('@')[0].replace('.', ' ').title()
            return JsonResponse({
                "is_server_admin": False,
                "token": token,
                "user": {
                    "id": str(user.id),
                    "email": user.email,
                    "full_name": user_name,
                    "is_active": user.is_active,
                    "roles": roles,
                }
            })

        return JsonResponse({"error": "Invalid email or password"}, status=status.HTTP_401_UNAUTHORIZED)

class RegisterInviteView(APIView):
    def post(self, request):
        email = request.data.get('email', '').strip()
        otp = request.data.get('one_time_password', '')
        full_name = request.data.get('full_name', '').strip()
        new_password = request.data.get('new_password', '')

        user = TenantUser.objects.filter(email=email).first()
        if not user:
            return JsonResponse({"error": "User invitation not found"}, status=status.HTTP_404_NOT_FOUND)

        if not user.check_password(otp):
            return JsonResponse({"error": "Invalid one-time password"}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        if full_name:
            user.full_name = full_name
        user.is_active = True
        user.save()

        token = f"usr_{uuid.uuid4().hex}"
        ApiToken.objects.create(token=token, user=user, is_server_admin=False)
        roles = []
        for r in user.roles.select_related('production_unit').all():
            roles.append({
                "role": r.role,
                "production_unit_id": str(r.production_unit_id) if r.production_unit_id else None,
                "production_unit_code": r.production_unit.code if r.production_unit else "",
                "production_unit_name": r.production_unit.name if r.production_unit else ""
            })
        return JsonResponse({
            "token": token,
            "user": {
                "id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "is_active": user.is_active,
                "roles": roles
            }
        })

class CurrentUserView(APIView):
    def get(self, request):
        user = getattr(request, 'current_user', None)
        is_admin = getattr(request, 'is_server_admin', False)

        if not user:
            auth_header = request.headers.get('Authorization') or request.META.get('HTTP_AUTHORIZATION')
            if auth_header and auth_header.startswith('Bearer '):
                token_str = auth_header[7:].strip()
                tok = ApiToken.objects.filter(token=token_str).first()
                if tok:
                    user = tok.user
                    is_admin = tok.is_server_admin

        if not user:
            return JsonResponse({"error": "Unauthorized session"}, status=status.HTTP_401_UNAUTHORIZED)

        roles = []
        for r in user.roles.select_related('production_unit').all():
            roles.append({
                "role": r.role,
                "production_unit_id": str(r.production_unit_id) if r.production_unit_id else None,
                "production_unit_code": r.production_unit.code if r.production_unit else "",
                "production_unit_name": r.production_unit.name if r.production_unit else ""
            })

        user_name = user.full_name
        if not user_name:
            user_name = user.email.split('@')[0].replace('.', ' ').title()

        return JsonResponse({
            "is_server_admin": is_admin,
            "user": {
                "id": str(user.id),
                "email": user.email,
                "full_name": user_name,
                "is_active": user.is_active,
                "is_server_admin": is_admin,
                "roles": roles
            }
        })

class DedicatedProductionUnitsView(APIView):
    def get(self, request):
        pus = ProductionUnit.objects.all().order_by('code')
        res = []
        for pu in pus:
            res.append({
                "id": str(pu.id),
                "code": pu.code,
                "name": pu.name,
                "description": pu.description,
                "created_at": pu.created_at.isoformat()
            })
        return JsonResponse({
            "production_units": res,
            "data": res
        })

    def post(self, request):
        code = request.data.get('code', '').strip()
        name = request.data.get('name', '').strip()
        description = request.data.get('description', '').strip()
        if not code or not name:
            return JsonResponse({"error": "Code and name are required"}, status=status.HTTP_400_BAD_REQUEST)
        pu, created = ProductionUnit.objects.get_or_create(
            code=code,
            defaults={'name': name, 'description': description}
        )
        from customization.views import ensure_default_stages
        ensure_default_stages(pu)
        return JsonResponse({
            "id": str(pu.id),
            "code": pu.code,
            "name": pu.name,
            "description": pu.description
        }, status=status.HTTP_201_CREATED)

class ProductionUnitDetailView(APIView):
    def get(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production unit not found"}, status=status.HTTP_404_NOT_FOUND)
        return JsonResponse({
            "id": str(pu.id),
            "code": pu.code,
            "name": pu.name,
            "description": pu.description,
            "created_at": pu.created_at.isoformat(),
        })

    def _update_pu(self, request, pu_id, partial=False):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production unit not found"}, status=status.HTTP_404_NOT_FOUND)

        has_code = 'code' in request.data
        has_name = 'name' in request.data
        has_desc = 'description' in request.data

        if not partial:
            new_code = str(request.data.get('code', '')).strip()
            new_name = str(request.data.get('name', '')).strip()
            if not new_code or not new_name:
                return JsonResponse({"error": "Code and name are required"}, status=status.HTTP_400_BAD_REQUEST)
        else:
            new_code = str(request.data.get('code', '')).strip() if has_code else pu.code
            new_name = str(request.data.get('name', '')).strip() if has_name else pu.name
            if has_code and not new_code:
                return JsonResponse({"error": "Code cannot be empty"}, status=status.HTTP_400_BAD_REQUEST)
            if has_name and not new_name:
                return JsonResponse({"error": "Name cannot be empty"}, status=status.HTTP_400_BAD_REQUEST)

        if len(new_code) > 64:
            return JsonResponse({"error": "Production unit code cannot exceed 64 characters"}, status=status.HTTP_400_BAD_REQUEST)
        if len(new_name) > 255:
            return JsonResponse({"error": "Production unit name cannot exceed 255 characters"}, status=status.HTTP_400_BAD_REQUEST)

        if ProductionUnit.objects.filter(code__iexact=new_code).exclude(id=pu.id).exists():
            return JsonResponse(
                {"error": f"Production unit code '{new_code}' is already in use"},
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            pu.code = new_code
            pu.name = new_name
            if has_desc:
                pu.description = str(request.data.get('description', '')).strip()
            pu.save(update_fields=['code', 'name', 'description'])

        return JsonResponse({
            "id": str(pu.id),
            "code": pu.code,
            "name": pu.name,
            "description": pu.description,
            "created_at": pu.created_at.isoformat(),
        })

    def put(self, request, pu_id):
        return self._update_pu(request, pu_id, partial=False)

    def patch(self, request, pu_id):
        return self._update_pu(request, pu_id, partial=True)

    def delete(self, request, pu_id):
        ProductionUnit.objects.filter(id=pu_id).delete()
        return JsonResponse({"message": "Production unit deleted successfully"})

class MyProductionUnitsView(APIView):
    def get(self, request):
        user = getattr(request, 'current_user', None)
        is_admin = getattr(request, 'is_server_admin', False)
        if user and not is_admin:
            pu_ids = UserRole.objects.filter(user=user).values_list('production_unit_id', flat=True).distinct()
            pus = ProductionUnit.objects.filter(id__in=pu_ids).order_by('code')
        else:
            pus = ProductionUnit.objects.all().order_by('code')
        res = []
        for pu in pus:
            res.append({
                "id": str(pu.id),
                "code": pu.code,
                "name": pu.name,
                "description": pu.description
            })
        return JsonResponse({
            "production_units": res,
            "data": res
        })

class PUUsersView(APIView):
    def get(self, request, pu_id):
        roles = UserRole.objects.filter(production_unit_id=pu_id).select_related('user')
        users_map = {}
        for r in roles:
            uid = str(r.user.id)
            if uid not in users_map:
                u_name = r.user.full_name
                if not u_name or r.user.check_password(u_name):
                    u_name = r.user.email.split('@')[0].replace('.', ' ').title()
                users_map[uid] = {
                    "id": uid,
                    "email": r.user.email,
                    "full_name": u_name,
                    "is_active": r.user.is_active,
                    "roles": []
                }
            users_map[uid]["roles"].append({
                "role": r.role,
                "role_key": r.role,
                "production_unit_id": str(r.production_unit_id) if r.production_unit_id else None
            })
        users_list = list(users_map.values())
        return JsonResponse({"users": users_list, "data": users_list})

class CreatePUAdminView(APIView):
    def post(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production unit not found"}, status=status.HTTP_404_NOT_FOUND)
        email = request.data.get('email', '').strip()
        full_name = request.data.get('full_name', '').strip()
        raw_password = request.data.get('password', '')

        user, created = TenantUser.objects.get_or_create(
            email=email,
            defaults={'full_name': full_name, 'is_active': True}
        )
        user.set_password(raw_password)
        user.save()
        UserRole.objects.get_or_create(user=user, role='PU_ADMIN', production_unit=pu)
        return JsonResponse({"id": str(user.id), "email": user.email, "full_name": user.full_name})

class InviteUserView(APIView):
    def post(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production unit not found"}, status=status.HTTP_404_NOT_FOUND)
        email = request.data.get('email', '').strip()
        otp = request.data.get('one_time_password', '')
        roles = list(request.data.get('roles', []))
        stages = request.data.get('stages', [])

        # Identify parent stages that have sub-units (e.g. INVENTORY, BUILD)
        parent_keys = set(
            PipelineStage.objects.filter(production_unit=pu)
            .exclude(parent_stage_key='')
            .values_list('parent_stage_key', flat=True)
        )

        resolved_roles = []
        for r in roles:
            r_clean = r.strip()
            if not r_clean:
                continue
            stage_part = r_clean.split(':')[-1] if ':' in r_clean else r_clean
            if stage_part in parent_keys:
                children = PipelineStage.objects.filter(production_unit=pu, parent_stage_key=stage_part).values_list('stage_key', flat=True)
                for ch in children:
                    role_str = f"Operator:{ch}"
                    if role_str not in resolved_roles:
                        resolved_roles.append(role_str)
            else:
                if r_clean not in resolved_roles:
                    resolved_roles.append(r_clean)

        for s in stages:
            s_clean = s.strip()
            if not s_clean:
                continue
            stage_part = s_clean.split(':')[-1] if ':' in s_clean else s_clean
            if stage_part in parent_keys:
                children = PipelineStage.objects.filter(production_unit=pu, parent_stage_key=stage_part).values_list('stage_key', flat=True)
                for ch in children:
                    role_str = f"Operator:{ch}"
                    if role_str not in resolved_roles:
                        resolved_roles.append(role_str)
            else:
                role_str = s_clean if ':' in s_clean else f"Operator:{s_clean}"
                if role_str not in resolved_roles:
                    resolved_roles.append(role_str)

        user, created = TenantUser.objects.get_or_create(
            email=email,
            defaults={'full_name': 'Invited Member', 'is_active': False}
        )
        user.set_password(otp)
        user.save()
        for r in resolved_roles:
            UserRole.objects.get_or_create(user=user, role=r, production_unit=pu)
        return JsonResponse({"message": "User invited successfully", "id": str(user.id), "roles": resolved_roles})

class AddUserRoleView(APIView):
    def post(self, request, pu_id, user_id):
        role = request.data.get('role', '').strip()
        user = TenantUser.objects.filter(id=user_id).first()
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not user or not pu:
            return JsonResponse({"error": "User or Production unit not found"}, status=status.HTTP_404_NOT_FOUND)
        
        parent_keys = set(
            PipelineStage.objects.filter(production_unit=pu)
            .exclude(parent_stage_key='')
            .values_list('parent_stage_key', flat=True)
        )
        stage_part = role.split(':')[-1] if ':' in role else role
        if stage_part in parent_keys:
            children = PipelineStage.objects.filter(production_unit=pu, parent_stage_key=stage_part).values_list('stage_key', flat=True)
            for ch in children:
                UserRole.objects.get_or_create(user=user, role=f"Operator:{ch}", production_unit=pu)
        else:
            UserRole.objects.get_or_create(user=user, role=role, production_unit=pu)
        return JsonResponse({"message": "Unit assigned successfully"})

class RemoveUserRoleView(APIView):
    def delete(self, request, pu_id, user_id, role):
        UserRole.objects.filter(production_unit_id=pu_id, user_id=user_id, role=role).delete()
        return JsonResponse({"message": "Role removed"})

class RemoveUserFromPUView(APIView):
    def delete(self, request, pu_id, user_id):
        UserRole.objects.filter(production_unit_id=pu_id, user_id=user_id).delete()
        return JsonResponse({"message": "User unassigned from production unit"})

class PipelineStagesView(APIView):
    def get(self, request, pu_id):
        from customization.views import ensure_default_stages
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if pu:
            ensure_default_stages(pu)
        stages = PipelineStage.objects.filter(production_unit_id=pu_id).order_by('sequence_num')
        assembly_type = request.query_params.get('assembly_type')
        if assembly_type and assembly_type != 'ALL':
            if assembly_type == 'CHAIN':
                stages = stages.filter(models.Q(assembly_type='CHAIN') | models.Q(parent_stage_key='', is_subassembly=False))
            else:
                stages = stages.filter(assembly_type=assembly_type)
        res = []
        for s in stages:
            if s.unit_category in ('GROUP', 'PARENT') or s.assembly_type in ('BUILD_UNIT', 'GROUP_CONTAINER') or s.stage_key in ('BUILD', 'INVENTORY', 'INCOMING_INSPECTION', 'SUBASSEMBLY', 'MAIN_ASSEMBLY', 'PRODUCTION_TEST'):
                cat = 'GROUP'
            else:
                cat = 'UNIT'
            is_grp = (cat == 'GROUP')
            res.append({
                "id": str(s.id),
                "production_unit_id": str(s.production_unit_id),
                "stage_key": s.stage_key,
                "name": s.name,
                "sequence_num": s.sequence_num,
                "description": s.description,
                "output_product_name": "" if is_grp else s.output_product_name,
                "output_product_code": "" if is_grp else s.output_product_code,
                "output_items": [] if is_grp else (s.output_items or []),
                "input_items": [] if is_grp else (s.input_items or []),
                "intermediate_statuses": s.intermediate_statuses,
                "custom_fields": [] if is_grp else (s.custom_fields or []),
                "assembly_type": s.assembly_type,
                "parent_stage_key": s.parent_stage_key,
                "assigned_parameters": [] if is_grp else (s.assigned_parameters or []),
                "is_subassembly": s.is_subassembly,
                "bom_inputs": [] if is_grp else (s.bom_inputs or []),
                "unit_category": cat,
                "is_group_unit": is_grp,
                "enabled_widgets": {} if is_grp else (s.enabled_widgets or {}),
            })
        return JsonResponse({"stages": res, "data": res})

    def post(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage_key = request.data.get('stage_key')
        name = request.data.get('name')
        seq = request.data.get('sequence_num', 0)
        desc = request.data.get('description', '')
        assembly_type = request.data.get('assembly_type', '')
        parent_stage_key = request.data.get('parent_stage_key', '')
        assigned_params = request.data.get('assigned_parameters', [])
        bom_inputs = request.data.get('bom_inputs', [])
        is_sub = request.data.get('is_subassembly', False)
        out_items = request.data.get('output_items', [])
        out_name = request.data.get('output_product_name', '')
        out_code = request.data.get('output_product_code', '')
        if not out_items and (out_code or out_name):
            out_items = [{"item_code": out_code, "name": out_name, "unit": "pcs", "description": ""}]
        elif out_items and (not out_code or not out_name):
            out_code = out_items[0].get('item_code', '')
            out_name = out_items[0].get('name', '')

        stage, created = PipelineStage.objects.get_or_create(
            production_unit=pu, stage_key=stage_key,
            defaults={
                'name': name,
                'sequence_num': seq,
                'description': desc,
                'assembly_type': assembly_type,
                'parent_stage_key': parent_stage_key,
                'assigned_parameters': assigned_params,
                'bom_inputs': bom_inputs,
                'is_subassembly': is_sub,
                'output_product_name': out_name,
                'output_product_code': out_code,
                'output_items': out_items,
            }
        )
        return JsonResponse({"id": str(stage.id), "stage_key": stage.stage_key, "name": stage.name}, status=status.HTTP_201_CREATED)

class PipelineStageDetailView(APIView):
    def put(self, request, pu_id, stage_id):
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, id=stage_id).first()
        if not stage:
            return JsonResponse({"error": "Stage not found"}, status=status.HTTP_404_NOT_FOUND)
        if 'name' in request.data: stage.name = request.data['name']
        if 'sequence_num' in request.data: stage.sequence_num = request.data['sequence_num']
        if 'description' in request.data: stage.description = request.data['description']
        stage.save()
        return JsonResponse({"id": str(stage.id), "message": "Updated successfully"})

    def delete(self, request, pu_id, stage_id):
        PipelineStage.objects.filter(production_unit_id=pu_id, id=stage_id).delete()
        return JsonResponse({"message": "Stage deleted"})

class PipelineStageConfigView(APIView):
    def put(self, request, pu_id, stage_id):
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, id=stage_id).first()
        if not stage:
            return JsonResponse({"error": "Stage not found"}, status=status.HTTP_404_NOT_FOUND)
        if 'output_items' in request.data:
            stage.output_items = request.data['output_items'] if isinstance(request.data['output_items'], list) else []
            if stage.output_items and len(stage.output_items) > 0:
                first = stage.output_items[0]
                stage.output_product_code = first.get('item_code', '')
                stage.output_product_name = first.get('name', '')
        if 'output_product_name' in request.data: stage.output_product_name = request.data['output_product_name']
        if 'output_product_code' in request.data: stage.output_product_code = request.data['output_product_code']
        if 'input_items' in request.data: stage.input_items = request.data['input_items']
        if 'intermediate_statuses' in request.data: stage.intermediate_statuses = request.data['intermediate_statuses']
        if 'custom_fields' in request.data: stage.custom_fields = request.data['custom_fields']
        if 'assigned_parameters' in request.data: stage.assigned_parameters = request.data['assigned_parameters']
        if 'bom_inputs' in request.data: stage.bom_inputs = request.data['bom_inputs']
        if 'is_subassembly' in request.data: stage.is_subassembly = request.data['is_subassembly']
        stage.save()
        return JsonResponse({"id": str(stage.id), "message": "Configuration updated"})

class StageFinishedProductsView(APIView):
    def get(self, request, pu_id, stage_key):
        if stage_key in ['VERIFY', 'INSPECT', 'VERIFY_STORE']:
            prods = StageFinishedProduct.objects.filter(
                models.Q(production_unit_id=pu_id, stage_key__in=['VERIFY', 'VERIFY_STORE', 'INSPECT']) |
                models.Q(production_unit_id=pu_id, stage_key='RECEIVE', status__in=['PENDING_INSPECTION', 'AVAILABLE'])
            ).order_by('-created_at')
        elif stage_key in ['SCAN', 'STORE', 'STORE_KIT']:
            prods = StageFinishedProduct.objects.filter(
                models.Q(production_unit_id=pu_id, stage_key__in=['SCAN', 'STORE', 'STORE_KIT']) |
                models.Q(production_unit_id=pu_id, stage_key__in=['VERIFY', 'VERIFY_STORE'], status='AVAILABLE', inspection_status='OK')
            ).order_by('-created_at')
        else:
            prods = StageFinishedProduct.objects.filter(production_unit_id=pu_id, stage_key=stage_key).order_by('-created_at')

        insp_status = request.query_params.get('inspection_status')
        if insp_status and insp_status != 'ALL':
            prods = prods.filter(inspection_status=insp_status)
        res = []
        for p in prods:
            res.append({
                "id": str(p.id),
                "stage_key": p.stage_key,
                "serial_number": p.serial_number,
                "product_code": p.product_code,
                "product_name": p.product_name,
                "status": p.status,
                "inspection_status": p.inspection_status,
                "defect_reason": p.defect_reason,
                "component_origin": p.component_origin,
                "immutable_fields": p.immutable_fields,
                "bom_components": p.bom_components,
                "parameter_values": p.parameter_values or {},
                "created_by": p.created_by,
                "created_at": p.created_at.isoformat()
            })
        return JsonResponse({"products": res, "data": res})

    def post(self, request, pu_id, stage_key):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        # Capture user identity for common database tracking
        user_name = request.data.get('created_by')
        if not user_name and getattr(request, 'current_user', None):
            user_name = getattr(request.current_user, 'full_name', '') or getattr(request.current_user, 'email', '')
        if not user_name:
            user_name = 'Operator'

        # Batch production support: multiple outputs produced in one run
        items = request.data.get('items')
        if items and isinstance(items, list):
            created_list = []
            for item in items:
                prod_code = item.get('product_code', '')
                prod_name = item.get('product_name', '')
                imm = dict(item.get('immutable_fields') or {})
                qty_raw = item.get('quantity') or imm.get('quantity', '1')
                try:
                    qty_count = max(1, int(float(qty_raw)))
                except (ValueError, TypeError):
                    qty_count = 1

                unit_str = str(item.get('unit') or imm.get('unit') or 'pcs')
                imm['unit'] = unit_str
                serials_list = item.get('serial_numbers') or []
                base_sn = item.get('serial_number') or f"SN-{prod_code}-{uuid.uuid4().hex[:6].upper()}"

                for u_idx in range(qty_count):
                    if u_idx < len(serials_list) and str(serials_list[u_idx]).strip():
                        unit_sn = str(serials_list[u_idx]).strip()
                    elif qty_count > 1:
                        unit_sn = f"{base_sn}-{str(u_idx + 1).zfill(2)}"
                    else:
                        unit_sn = base_sn

                    while StageFinishedProduct.objects.filter(serial_number=unit_sn).exists():
                        unit_sn = f"SN-{prod_code}-{uuid.uuid4().hex[:6].upper()}-{str(u_idx + 1).zfill(2)}"

                    unit_imm = dict(imm)
                    unit_imm['quantity'] = "1"
                    unit_imm['Quantity'] = "1"
                    unit_imm['is_traceable'] = True
                    if qty_count > 1:
                        unit_imm['unit_index'] = u_idx + 1
                        unit_imm['total_batch_qty'] = qty_count

                    p = StageFinishedProduct.objects.create(
                        production_unit=pu,
                        stage_key=stage_key,
                        serial_number=unit_sn,
                        product_code=prod_code,
                        product_name=prod_name,
                        status=item.get('status', request.data.get('status', 'AVAILABLE')),
                        inspection_status=item.get('inspection_status', request.data.get('inspection_status', 'OK')),
                        defect_reason=item.get('defect_reason', ''),
                        component_origin=item.get('component_origin', 'MANUFACTURED'),
                        immutable_fields=unit_imm,
                        bom_components=item.get('bom_components', request.data.get('bom_components', [])),
                        parameter_values=item.get('parameter_values', request.data.get('parameter_values', {})),
                        created_by=user_name
                    )
                    created_list.append({"id": str(p.id), "serial_number": p.serial_number, "product_code": p.product_code})
            return JsonResponse({"message": f"Successfully recorded {len(created_list)} items", "products": created_list}, status=status.HTTP_201_CREATED)

        sn = request.data.get('serial_number') or f"SN-{uuid.uuid4().hex[:8].upper()}"
        p = StageFinishedProduct.objects.create(
            production_unit=pu,
            stage_key=stage_key,
            serial_number=sn,
            product_code=request.data.get('product_code', ''),
            product_name=request.data.get('product_name', ''),
            status=request.data.get('status', 'AVAILABLE'),
            inspection_status=request.data.get('inspection_status', 'OK'),
            defect_reason=request.data.get('defect_reason', ''),
            component_origin=request.data.get('component_origin', 'PROCURED'),
            immutable_fields=request.data.get('immutable_fields', {}),
            bom_components=request.data.get('bom_components', []),
            parameter_values=request.data.get('parameter_values', {}),
            created_by=user_name
        )
        return JsonResponse({"id": str(p.id), "serial_number": p.serial_number}, status=status.HTTP_201_CREATED)

class FinishedProductDetailView(APIView):
    def get(self, request, pu_id, stage_key=None, product_id=None):
        query = StageFinishedProduct.objects.filter(production_unit_id=pu_id)
        p = None
        if product_id:
            try:
                p_uuid = uuid.UUID(str(product_id))
                p = query.filter(id=p_uuid).first()
            except (ValueError, TypeError):
                p = query.filter(serial_number=str(product_id)).first()
        if not p and 'serial_number' in request.query_params:
            p = query.filter(serial_number=request.query_params['serial_number']).first()
        if not p:
            return JsonResponse({"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND)

        data = {
            "id": str(p.id),
            "production_unit_id": str(p.production_unit_id),
            "stage_key": p.stage_key,
            "serial_number": p.serial_number,
            "product_code": p.product_code,
            "product_name": p.product_name,
            "status": p.status,
            "inspection_status": p.inspection_status,
            "defect_reason": p.defect_reason,
            "component_origin": p.component_origin,
            "immutable_fields": p.immutable_fields or {},
            "bom_components": p.bom_components or [],
            "parameter_values": p.parameter_values or {},
            "created_by": p.created_by,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        return JsonResponse({"product": data, "data": data})

    def put(self, request, pu_id, stage_key=None, product_id=None):
        p = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=product_id).first()
        if not p:
            return JsonResponse({"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND)
        if 'stage_key' in request.data:
            p.stage_key = request.data['stage_key']
        if 'serial_number' in request.data:
            p.serial_number = request.data['serial_number']
        if 'properties' in request.data:
            p.immutable_fields.update(request.data['properties'])
        if 'inspection_status' in request.data:
            p.inspection_status = request.data['inspection_status']
        if 'defect_reason' in request.data:
            p.defect_reason = request.data['defect_reason']
        if 'parameter_values' in request.data:
            p.parameter_values.update(request.data['parameter_values'])
        p.save()
        return JsonResponse({"id": str(p.id), "message": "Updated product"})

class FinishedProductBoMView(APIView):
    def get(self, request, pu_id, product_id):
        p = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=product_id).first()
        if not p:
            return JsonResponse({"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND)
        return JsonResponse({"bom_components": p.bom_components, "product": p.product_name})

class CustomRolesView(APIView):
    def get(self, request, pu_id):
        built_in_roles = [
            {"role_key": "PU_ADMIN", "name": "Production Unit Admin", "description": "Full administrative control over production line."},
            {"role_key": "LINE_ENGINEER", "name": "Line Engineer", "description": "Assembly execution and rework authorization."},
            {"role_key": "QA_INSPECTOR", "name": "QA Inspector", "description": "Quality gate approval and test reporting."},
            {"role_key": "CLEANROOM_OPERATOR", "name": "Cleanroom Operator", "description": "Stock movements and assembly workstation processing."}
        ]
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        custom = list(pu.custom_roles) if (pu and pu.custom_roles) else []
        return JsonResponse({"roles": built_in_roles + custom})

    def post(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production unit not found"}, status=status.HTTP_404_NOT_FOUND)
        role_key = request.data.get('role_key', '').strip()
        name = request.data.get('name', '').strip()
        desc = request.data.get('description', '').strip()
        roles = list(pu.custom_roles or [])
        existing = next((r for r in roles if r.get('role_key') == role_key), None)
        if not existing:
            roles.append({"role_key": role_key, "name": name, "description": desc})
            pu.custom_roles = roles
            pu.save()
        return JsonResponse({"role_key": role_key, "name": name}, status=status.HTTP_201_CREATED)

class CustomRoleDetailView(APIView):
    def delete(self, request, pu_id, role_key):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if pu and pu.custom_roles:
            pu.custom_roles = [r for r in pu.custom_roles if r.get('role_key') != role_key]
            pu.save()
        return JsonResponse({"message": "Role deleted"})

class TrackingParametersView(APIView):
    def get(self, request, pu_id):
        params = TrackingParameter.objects.filter(production_unit_id=pu_id).order_by('name')
        res = []
        for p in params:
            res.append({
                "id": str(p.id),
                "param_key": p.param_key,
                "name": p.name,
                "unit": p.unit,
                "data_type": p.data_type,
                "default_value": p.default_value,
                "is_critical": p.is_critical,
                "options": p.options or []
            })
        return JsonResponse({"parameters": res, "data": res})

    def post(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)
        key = request.data.get('param_key', '').strip().lower().replace(' ', '_')
        if not key:
            return JsonResponse({"error": "param_key is required"}, status=status.HTTP_400_BAD_REQUEST)
        param, created = TrackingParameter.objects.update_or_create(
            production_unit=pu, param_key=key,
            defaults={
                'name': request.data.get('name', key),
                'unit': request.data.get('unit', ''),
                'data_type': request.data.get('data_type', 'NUMERIC'),
                'default_value': request.data.get('default_value', ''),
                'is_critical': request.data.get('is_critical', False),
                'options': request.data.get('options', [])
            }
        )
        return JsonResponse({"param_key": param.param_key, "name": param.name, "created": created}, status=status.HTTP_201_CREATED)

class TrackingParameterDetailView(APIView):
    def put(self, request, pu_id, param_key):
        param = TrackingParameter.objects.filter(production_unit_id=pu_id, param_key=param_key).first()
        if not param:
            return JsonResponse({"error": "Parameter not found"}, status=status.HTTP_404_NOT_FOUND)
        if 'name' in request.data: param.name = request.data['name']
        if 'unit' in request.data: param.unit = request.data['unit']
        if 'data_type' in request.data: param.data_type = request.data['data_type']
        if 'default_value' in request.data: param.default_value = request.data['default_value']
        if 'is_critical' in request.data: param.is_critical = request.data['is_critical']
        if 'options' in request.data: param.options = request.data['options']
        param.save()
        return JsonResponse({"param_key": param.param_key, "message": "Parameter updated"})

    def delete(self, request, pu_id, param_key):
        TrackingParameter.objects.filter(production_unit_id=pu_id, param_key=param_key).delete()
        return JsonResponse({"message": "Parameter deleted"})

class StageParametersView(APIView):
    def get(self, request, pu_id, stage_key):
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        if not stage:
            return JsonResponse({"error": "Stage not found"}, status=status.HTTP_404_NOT_FOUND)
        if stage.unit_category in ('PARENT', 'GROUP'):
            return JsonResponse({"parameter_keys": [], "parameters": [], "data": []})
        keys = stage.assigned_parameters or []
        params = TrackingParameter.objects.filter(production_unit_id=pu_id, param_key__in=keys)
        param_map = {p.param_key: p for p in params}
        res = []
        for k in keys:
            if k in param_map:
                p = param_map[k]
                res.append({
                    "id": str(p.id),
                    "param_key": p.param_key,
                    "name": p.name,
                    "unit": p.unit,
                    "data_type": p.data_type,
                    "default_value": p.default_value,
                    "is_critical": p.is_critical,
                    "options": p.options or []
                })
            else:
                res.append({"param_key": k, "name": k, "unit": "", "data_type": "TEXT", "default_value": "", "is_critical": False, "options": []})
        return JsonResponse({"parameter_keys": keys, "parameters": res, "data": res})

    def post(self, request, pu_id, stage_key):
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        if not stage:
            return JsonResponse({"error": "Stage not found"}, status=status.HTTP_404_NOT_FOUND)
        if stage.unit_category in ('PARENT', 'GROUP'):
            return JsonResponse({
                "error": "High-level group units are purely containers of grouped units and do not track property specifications or parameters."
            }, status=status.HTTP_400_BAD_REQUEST)
        keys = request.data.get('parameter_keys', [])
        stage.assigned_parameters = keys
        stage.save()
        return JsonResponse({"stage_key": stage.stage_key, "assigned_parameters": stage.assigned_parameters})

class ProcuredComponentsView(APIView):
    def get(self, request, pu_id):
        items = ProcuredComponent.objects.filter(production_unit_id=pu_id, is_active=True).order_by('component_name')
        res = []
        for it in items:
            res.append({
                "id": str(it.id),
                "item_code": it.item_code,
                "name": it.name,
                "category": it.category,
                "supplier": it.supplier,
                "unit": it.unit,
                "specifications": it.specifications or {},
                "created_at": it.created_at.isoformat()
            })
        return JsonResponse({"components": res, "data": res})

    def post(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)
        code = request.data.get('item_code', '').strip().upper()
        if not code:
            return JsonResponse({"error": "item_code is required"}, status=status.HTTP_400_BAD_REQUEST)
        comp, created = ProcuredComponent.objects.update_or_create(
            production_unit=pu, component_id=code,
            defaults={
                'component_name': request.data.get('name', code),
                'category': request.data.get('category', ''),
                'supplier': request.data.get('supplier', ''),
                'unit': request.data.get('unit', 'PCS'),
                'specifications': request.data.get('specifications', {}),
                'is_active': True
            }
        )
        return JsonResponse({"item_code": comp.item_code, "name": comp.name, "created": created}, status=status.HTTP_201_CREATED)

class ProcuredComponentDetailView(APIView):
    def delete(self, request, pu_id, item_code):
        ProcuredComponent.objects.filter(production_unit_id=pu_id, component_id=item_code).delete()
        return JsonResponse({"message": "Component deleted"})

class SubAssembliesView(APIView):
    def get(self, request, pu_id):
        top_build = PipelineStage.objects.filter(
            production_unit_id=pu_id, parent_stage_key='', is_subassembly=False
        ).filter(
            models.Q(assembly_type='BUILD_UNIT') | models.Q(stage_key='BUILD') | models.Q(stage_key__icontains='BUILD') | models.Q(name__icontains='Build') | models.Q(stage_key__in=['SUBASSEMBLY', 'MAIN_ASSEMBLY']) | models.Q(name__icontains='Assembly')
        ).first()
        build_key = top_build.stage_key if top_build else 'SUBASSEMBLY'

        sub_assemblies = PipelineStage.objects.filter(
            production_unit_id=pu_id
        ).filter(
            models.Q(parent_stage_key=build_key) | models.Q(is_subassembly=True) | models.Q(stage_key__startswith='BUILD_')
        ).order_by('sequence_num')
        res = []
        for sa in sub_assemblies:
            wip_count = StageFinishedProduct.objects.filter(production_unit_id=pu_id, stage_key=sa.stage_key).count()
            res.append({
                "id": str(sa.id),
                "stage_key": sa.stage_key,
                "name": sa.name,
                "sequence_num": sa.sequence_num,
                "description": sa.description,
                "output_product_name": sa.output_product_name,
                "output_product_code": sa.output_product_code,
                "parent_stage_key": sa.parent_stage_key or build_key,
                "is_subassembly": True,
                "bom_inputs": sa.bom_inputs or [],
                "assigned_parameters": sa.assigned_parameters or [],
                "intermediate_statuses": sa.intermediate_statuses or ['PENDING', 'ASSEMBLING', 'ALIGNMENT', 'INSPECTION', 'COMPLETED'],
                "wip_count": wip_count
            })
        return JsonResponse({"sub_assemblies": res, "data": res})

    def post(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)
        key = request.data.get('stage_key', '').strip().upper()
        if not key:
            key = f"BUILD_SUB_{uuid.uuid4().hex[:6].upper()}"
        if not key.startswith('BUILD_'):
            key = f"BUILD_{key}"
        name = request.data.get('name', 'New Sub-Assembly')
        seq = request.data.get('sequence_num', 1)
        desc = request.data.get('description', '')
        out_name = request.data.get('output_product_name', '')
        out_code = request.data.get('output_product_code', '')
        bom_inputs = request.data.get('bom_inputs', [])
        assigned_params = request.data.get('assigned_parameters', [])

        top_build = PipelineStage.objects.filter(
            production_unit=pu, parent_stage_key='', is_subassembly=False
        ).filter(
            models.Q(assembly_type='BUILD_UNIT') | models.Q(stage_key='BUILD') | models.Q(stage_key__icontains='BUILD') | models.Q(name__icontains='Build') | models.Q(stage_key__in=['SUBASSEMBLY', 'MAIN_ASSEMBLY']) | models.Q(name__icontains='Assembly')
        ).first()
        build_key = top_build.stage_key if top_build else 'SUBASSEMBLY'
        parent_key = request.data.get('parent_stage_key') or build_key

        stage, created = PipelineStage.objects.update_or_create(
            production_unit=pu, stage_key=key,
            defaults={
                'name': name,
                'sequence_num': seq,
                'description': desc,
                'output_product_name': out_name,
                'output_product_code': out_code,
                'assembly_type': 'BUILD_SUBASSEMBLY',
                'parent_stage_key': parent_key,
                'is_subassembly': True,
                'bom_inputs': bom_inputs,
                'assigned_parameters': assigned_params,
                'intermediate_statuses': ['PENDING', 'ASSEMBLING', 'ALIGNMENT', 'INSPECTION', 'COMPLETED']
            }
        )
        return JsonResponse({"id": str(stage.id), "stage_key": stage.stage_key, "name": stage.name}, status=status.HTTP_201_CREATED)

class SubAssemblyDetailView(APIView):
    def put(self, request, pu_id, stage_key):
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        if not stage:
            return JsonResponse({"error": "Sub-assembly not found"}, status=status.HTTP_404_NOT_FOUND)
        if 'name' in request.data: stage.name = request.data['name']
        if 'sequence_num' in request.data: stage.sequence_num = request.data['sequence_num']
        if 'description' in request.data: stage.description = request.data['description']
        if 'output_product_name' in request.data: stage.output_product_name = request.data['output_product_name']
        if 'output_product_code' in request.data: stage.output_product_code = request.data['output_product_code']
        if 'output_items' in request.data:
            stage.output_items = request.data['output_items'] if isinstance(request.data['output_items'], list) else []
            if stage.output_items and len(stage.output_items) > 0:
                stage.output_product_code = stage.output_items[0].get('item_code', '')
                stage.output_product_name = stage.output_items[0].get('name', '')
        if 'bom_inputs' in request.data: stage.bom_inputs = request.data['bom_inputs']
        if 'assigned_parameters' in request.data: stage.assigned_parameters = request.data['assigned_parameters']
        stage.save()
        return JsonResponse({"stage_key": stage.stage_key, "message": "Sub-assembly updated"})

    def delete(self, request, pu_id, stage_key):
        PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).delete()
        return JsonResponse({"message": "Sub-assembly deleted"})

class InspectProductView(APIView):
    def post(self, request, pu_id, product_id):
        p = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=product_id).first()
        if not p:
            return JsonResponse({"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND)

        serialized_units = request.data.get('serialized_units')
        recorded_by = request.data.get('recorded_by')
        if not recorded_by and getattr(request, 'current_user', None):
            recorded_by = getattr(request.current_user, 'full_name', '') or getattr(request.current_user, 'email', '')
        if not recorded_by:
            recorded_by = 'QA Inspector'
        now_iso = timezone.now().isoformat()

        # 1. Traceable item: expanded to individual rows per unit
        insp_stage_key = p.stage_key if p.stage_key in ['INSPECT', 'VERIFY', 'VERIFY_STORE'] else 'VERIFY'
        if serialized_units and isinstance(serialized_units, list) and len(serialized_units) > 0:
            created_units = []
            for u in serialized_units:
                sn = u.get('serial_number') or f"SN-{uuid.uuid4().hex[:8].upper()}"
                u_verdict = (u.get('inspection_status') or u.get('verdict') or 'OK').upper()
                u_defect = u.get('defect_reason', '') if u_verdict == 'FAULTY' else ''
                u_stage = 'SCAN' if u_verdict == 'OK' else 'VERIFY'
                u_status = 'AVAILABLE' if u_verdict == 'OK' else 'REJECTED'

                # Merge properties
                merged_props = dict(p.immutable_fields or {})
                merged_props['is_traceable'] = True
                merged_props['quantity'] = '1'
                merged_props['Quantity'] = '1'
                if 'properties' in u and isinstance(u['properties'], dict):
                    merged_props.update(u['properties'])

                # Parameters
                u_params = {}
                for pk, pv in (u.get('parameters') or {}).items():
                    u_params[pk] = {
                        'value': str(pv),
                        'unit': u.get('units', {}).get(pk, ''),
                        'stage_key': insp_stage_key,
                        'recorded_by': recorded_by,
                        'recorded_at': now_iso
                    }

                unit_prod = StageFinishedProduct.objects.create(
                    production_unit=p.production_unit,
                    stage_key=u_stage,
                    serial_number=sn,
                    product_code=p.product_code,
                    product_name=p.product_name,
                    status=u_status,
                    inspection_status=u_verdict,
                    defect_reason=u_defect,
                    component_origin='PROCURED',
                    immutable_fields=merged_props,
                    bom_components=p.bom_components,
                    parameter_values=u_params,
                    created_by=recorded_by
                )
                created_units.append({
                    "id": str(unit_prod.id),
                    "serial_number": unit_prod.serial_number,
                    "stage_key": unit_prod.stage_key,
                    "status": u_verdict
                })

            # Mark original intake batch as inspected
            p.status = 'INSPECTED'
            p.inspection_status = 'OK'
            p.save()

            return JsonResponse({
                "message": f"Successfully serialized and inspected {len(created_units)} units",
                "units": created_units
            })

        # 2. Non-traceable / single bulk batch inspection
        status_val = request.data.get('inspection_status', 'OK').upper()
        p.inspection_status = status_val
        p.defect_reason = request.data.get('defect_reason', '')
        if status_val == 'FAULTY':
            p.status = 'REJECTED'
            p.stage_key = 'VERIFY'
        else:
            p.status = 'AVAILABLE'
            p.stage_key = 'SCAN'

        if 'properties' in request.data and isinstance(request.data['properties'], dict):
            p.immutable_fields.update(request.data['properties'])
        p.immutable_fields['is_traceable'] = False

        params = request.data.get('parameters', {})
        if params and isinstance(params, dict):
            current_vals = p.parameter_values or {}
            for k, v in params.items():
                unit = request.data.get('units', {}).get(k, '')
                current_vals[k] = {
                    'value': str(v),
                    'unit': unit,
                    'stage_key': insp_stage_key,
                    'recorded_by': recorded_by,
                    'recorded_at': now_iso
                }
            p.parameter_values = current_vals
        p.created_by = recorded_by
        p.save()

        return JsonResponse({
            "id": str(p.id),
            "serial_number": p.serial_number,
            "stage_key": p.stage_key,
            "inspection_status": p.inspection_status,
            "defect_reason": p.defect_reason,
            "parameter_values": p.parameter_values
        })

class RecordStageParametersView(APIView):
    def post(self, request, pu_id, stage_key):
        product_id = request.data.get('product_id')
        serial_number = request.data.get('serial_number')
        query = StageFinishedProduct.objects.filter(production_unit_id=pu_id)
        if product_id:
            p = query.filter(id=product_id).first()
        elif serial_number:
            p = query.filter(serial_number=serial_number).first()
        else:
            return JsonResponse({"error": "product_id or serial_number required"}, status=status.HTTP_400_BAD_REQUEST)
        if not p:
            return JsonResponse({"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND)

        new_params = request.data.get('parameters', {})
        units = request.data.get('units', {})
        recorded_by = request.data.get('recorded_by', 'Operator')
        now_iso = timezone.now().isoformat()

        # Carry forward previous parameters and merge new ones
        vals = p.parameter_values or {}
        for k, v in new_params.items():
            vals[k] = {
                'value': str(v),
                'unit': units.get(k, ''),
                'stage_key': stage_key,
                'recorded_by': recorded_by,
                'recorded_at': now_iso
            }
        p.parameter_values = vals
        p.save()
        return JsonResponse({
            "id": str(p.id),
            "serial_number": p.serial_number,
            "parameter_values": p.parameter_values,
            "message": "Parameters recorded and carried forward successfully"
        })

