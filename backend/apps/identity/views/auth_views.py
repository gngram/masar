"""Thin DRF authentication, user management, role, and audit views delegating to UserManager."""
from django.db import transaction
from django.http import JsonResponse
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from backend.apps.identity.models import ApiToken, AuditEvent, PipelineStage, ProductionUnit, TenantUser, UserRole
from backend.masar_core.domain.enums import AuditAction, WorkUnitCategory
from backend.masar_core.managers.user_manager import UserManager


class UnifiedLoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        email = request.data.get('email', '')
        password = request.data.get('password', '')
        payload, err, code = UserManager.authenticate(email, password)
        if err:
            return JsonResponse({'error': err}, status=code)
        return JsonResponse(payload, status=code)


class RegisterInviteView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        payload, err, code = UserManager.register_invite(
            email=request.data.get('email', ''),
            one_time_password=request.data.get('one_time_password', ''),
            full_name=request.data.get('full_name', ''),
            new_password=request.data.get('new_password', ''),
        )
        if err:
            return JsonResponse({'error': err}, status=code)
        return JsonResponse(payload, status=code)


class LogoutView(APIView):
    def post(self, request):
        auth_header = request.headers.get('Authorization') or request.META.get('HTTP_AUTHORIZATION') or ''
        token_str = auth_header[7:].strip() if auth_header.startswith('Bearer ') else None
        actor_id, _ = UserManager.get_actor(request)
        revoked = UserManager.logout(token_str, actor=actor_id or 'system')
        return JsonResponse({'message': 'Signed out successfully.', 'revoked': revoked})


class CurrentUserView(APIView):
    def get(self, request):
        if getattr(request, 'auth_mode', None) == 'invalid-token':
            return JsonResponse({'error': 'Unauthorized or revoked session'}, status=status.HTTP_401_UNAUTHORIZED)
        user = getattr(request, 'current_user', None)
        is_admin = bool(getattr(request, 'is_server_admin', False))
        if not user and getattr(request, 'auth_mode', None) == 'dev-bypass':
            return JsonResponse({
                'is_server_admin': True,
                'user': {
                    'id': None,
                    'email': 'dev-bypass@masar.local',
                    'full_name': 'Dev Bypass Admin',
                    'is_active': True,
                    'is_server_admin': True,
                    'roles': [],
                },
            })
        if not user or not user.is_active or (not is_admin and not user.roles.exists()):
            return JsonResponse({'error': 'Unauthorized session'}, status=status.HTTP_401_UNAUTHORIZED)
        user_data = UserManager.serialize_user(user, include_roles=True)
        return JsonResponse({'is_server_admin': is_admin or user.is_server_admin, 'user': user_data})


class ChangePasswordView(APIView):
    def post(self, request):
        if getattr(request, 'auth_mode', None) == 'invalid-token':
            return JsonResponse({'error': 'Unauthorized session'}, status=status.HTTP_401_UNAUTHORIZED)
        user = getattr(request, 'current_user', None)
        auth_header = request.headers.get('Authorization') or request.META.get('HTTP_AUTHORIZATION') or ''
        current_token = auth_header[7:].strip() if auth_header.startswith('Bearer ') else None
        payload, err, code = UserManager.change_password(
            user=user,
            current_password=str(request.data.get('current_password', '')),
            new_password=str(request.data.get('new_password', '')),
            confirm_password=request.data.get('confirm_password'),
            current_token=current_token,
        )
        if err:
            return JsonResponse({'error': err}, status=code)
        return JsonResponse(payload, status=code)


class AuditEventListView(APIView):
    def get(self, request):
        if not UserManager.is_admin(request):
            return JsonResponse({'error': 'Administrator access required.'}, status=status.HTTP_403_FORBIDDEN)
        qs = AuditEvent.objects.all().order_by('-created_at')
        action = (request.query_params.get('action') or '').strip()
        entity_type = (request.query_params.get('entity_type') or '').strip()
        pu_id = (request.query_params.get('pu_id') or '').strip()
        if action:
            qs = qs.filter(action=action)
        if entity_type:
            qs = qs.filter(entity_type=entity_type)
        if pu_id:
            qs = qs.filter(production_unit_id=pu_id)
        try:
            limit = max(1, min(500, int(request.query_params.get('limit', 100))))
        except (ValueError, TypeError):
            limit = 100
        events = [
            {
                'id': str(ev.id),
                'actor': ev.actor,
                'action': ev.action,
                'entity_type': ev.entity_type,
                'entity_id': ev.entity_id,
                'production_unit_id': str(ev.production_unit_id) if ev.production_unit_id else None,
                'details': ev.details or {},
                'created_at': ev.created_at.isoformat() if ev.created_at else None,
            }
            for ev in qs[:limit]
        ]
        return JsonResponse({'events': events, 'count': len(events)})


class PUUsersView(APIView):
    def get(self, request, pu_id):
        if not UserManager.can_view_pu(request, pu_id):
            return JsonResponse({'error': 'Forbidden'}, status=status.HTTP_403_FORBIDDEN)
        roles = UserRole.objects.filter(production_unit_id=pu_id).select_related('user')
        users_map = {}
        for r in roles:
            uid = str(r.user.id)
            if uid not in users_map:
                data = UserManager.serialize_user(r.user, include_roles=False)
                data['roles'] = []
                users_map[uid] = data
            users_map[uid]['roles'].append({
                'role': r.role,
                'role_key': r.role,
                'production_unit_id': str(r.production_unit_id) if r.production_unit_id else None,
            })
        users_list = list(users_map.values())
        return JsonResponse({'users': users_list, 'data': users_list})


class CreatePUAdminView(APIView):
    def post(self, request, pu_id):
        if not UserManager.is_admin(request):
            return JsonResponse({'error': 'Server Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        email = str(request.data.get('email', '')).strip()
        full_name = str(request.data.get('full_name', '')).strip()
        raw_password = str(request.data.get('password', ''))
        if not email or len(raw_password) < 8:
            return JsonResponse({'error': 'Email and password (min 8 chars) are required.'}, status=status.HTTP_400_BAD_REQUEST)
        user, _ = TenantUser.objects.get_or_create(
            email=email,
            defaults={'full_name': full_name or email.split('@')[0], 'is_active': True},
        )
        if full_name:
            user.full_name = full_name
        user.is_active = True
        user.set_password(raw_password)
        user.save()
        UserRole.objects.get_or_create(user=user, role='PU_ADMIN', production_unit=pu)
        return JsonResponse({'id': str(user.id), 'email': user.email, 'full_name': user.full_name})


class InviteUserView(APIView):
    def post(self, request, pu_id):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        email = str(request.data.get('email', '')).strip()
        otp = str(request.data.get('one_time_password', ''))
        roles = list(request.data.get('roles', []))
        stages = list(request.data.get('stages', []))
        if not email or not otp:
            return JsonResponse({'error': 'Email and one-time password are required.'}, status=status.HTTP_400_BAD_REQUEST)

        division_keys = set(
            PipelineStage.objects.filter(production_unit=pu, unit_category=WorkUnitCategory.DIVISION)
            .values_list('stage_key', flat=True)
        )
        parent_keys = set(
            PipelineStage.objects.filter(production_unit=pu)
            .exclude(parent_stage_key='')
            .values_list('parent_stage_key', flat=True)
        )
        container_keys = division_keys | parent_keys

        resolved_roles = []
        for raw_entry in roles + [s if ':' in str(s) else f'Operator:{s}' for s in stages]:
            entry = str(raw_entry or '').strip()
            if not entry:
                continue
            stage_part = entry.split(':', 1)[1].strip() if ':' in entry else entry
            if stage_part in container_keys:
                children = PipelineStage.objects.filter(
                    production_unit=pu, parent_stage_key=stage_part
                ).values_list('stage_key', flat=True)
                for ch in children:
                    r_str = f'Operator:{ch}'
                    if r_str not in resolved_roles:
                        resolved_roles.append(r_str)
            elif entry not in resolved_roles:
                resolved_roles.append(entry)

        with transaction.atomic():
            user, created = TenantUser.objects.get_or_create(
                email=email,
                defaults={'full_name': 'Invited Member', 'is_active': False},
            )
            if created or not user.is_active:
                user.set_password(otp)
                user.save()
            for r in resolved_roles:
                UserRole.objects.get_or_create(user=user, role=r, production_unit=pu)

        actor_id, _ = UserManager.get_actor(request)
        UserManager.log_audit(actor_id, AuditAction.INVITE_USER, 'TenantUser', str(user.id), pu.id, {'email': email, 'roles': resolved_roles})
        return JsonResponse({'message': 'User invited successfully', 'id': str(user.id), 'roles': resolved_roles})


class AddUserRoleView(APIView):
    def post(self, request, pu_id, user_id):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        role = str(request.data.get('role', '')).strip()
        user = TenantUser.objects.filter(id=user_id).first()
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not user or not pu:
            return JsonResponse({'error': 'User or Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        if not role:
            return JsonResponse({'error': 'Role is required.'}, status=status.HTTP_400_BAD_REQUEST)

        stage_part = role.split(':', 1)[1].strip() if ':' in role else role
        is_container = (
            PipelineStage.objects.filter(
                production_unit=pu, stage_key=stage_part, unit_category=WorkUnitCategory.DIVISION
            ).exists()
            or PipelineStage.objects.filter(production_unit=pu, parent_stage_key=stage_part).exists()
        )
        if is_container:
            children = PipelineStage.objects.filter(
                production_unit=pu, parent_stage_key=stage_part
            ).values_list('stage_key', flat=True)
            for ch in children:
                UserRole.objects.get_or_create(user=user, role=f'Operator:{ch}', production_unit=pu)
        else:
            UserRole.objects.get_or_create(user=user, role=role, production_unit=pu)
        return JsonResponse({'message': 'Work Center assigned successfully'})


class RemoveUserRoleView(APIView):
    def delete(self, request, pu_id, user_id, role):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        with transaction.atomic():
            UserRole.objects.filter(production_unit_id=pu_id, user_id=user_id, role=role).delete()
            user = TenantUser.objects.filter(id=user_id).first()
            if user and not user.is_server_admin and not user.roles.exists():
                ApiToken.objects.filter(user=user).delete()
                user.delete()
        return JsonResponse({'message': 'Role removed'})


class RemoveUserFromPUView(APIView):
    def delete(self, request, pu_id, user_id):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        with transaction.atomic():
            UserRole.objects.filter(production_unit_id=pu_id, user_id=user_id).delete()
            user = TenantUser.objects.filter(id=user_id).first()
            if user and not user.is_server_admin and not user.roles.exists():
                ApiToken.objects.filter(user=user).delete()
                user.delete()
        return JsonResponse({'message': 'User removed from production unit'})


class AdminResetUserPasswordView(APIView):
    def post(self, request, user_id, pu_id=None):
        if getattr(request, 'auth_mode', None) == 'invalid-token':
            return JsonResponse({'error': 'Unauthorized session'}, status=status.HTTP_401_UNAUTHORIZED)
        is_server_admin = bool(getattr(request, 'is_server_admin', False) or getattr(request, 'auth_mode', None) == 'dev-bypass')
        is_pu_admin = UserManager.is_admin(request, pu_id) if pu_id else is_server_admin
        if not is_server_admin and not is_pu_admin:
            return JsonResponse({'error': 'Administrator privileges required to reset user passwords.'}, status=status.HTTP_403_FORBIDDEN)
        actor_id, _ = UserManager.get_actor(request)
        payload, err, code = UserManager.reset_password(
            target_user_id=user_id,
            new_password=str(request.data.get('new_password', '')),
            actor_is_server_admin=is_server_admin,
            actor_email=actor_id or 'admin',
        )
        if err:
            return JsonResponse({'error': err}, status=code)
        return JsonResponse(payload, status=code)


class CustomRolesView(APIView):
    def get(self, request, pu_id):
        built_in = [
            {'role_key': 'PU_ADMIN', 'name': 'Production Unit Admin', 'description': 'Full administrative control over production line.'},
            {'role_key': 'LINE_ENGINEER', 'name': 'Line Engineer', 'description': 'Assembly execution and rework authorization.'},
            {'role_key': 'QA_INSPECTOR', 'name': 'QA Inspector', 'description': 'Quality gate approval and test reporting.'},
            {'role_key': 'WORKSTATION_OPERATOR', 'name': 'Workstation Operator', 'description': 'Stock movements and workstation processing.'},
        ]
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        custom = list(pu.custom_roles) if (pu and pu.custom_roles) else []
        return JsonResponse({'roles': built_in + custom})

    def post(self, request, pu_id):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        role_key = str(request.data.get('role_key', '')).strip().upper()
        name = str(request.data.get('name', '')).strip()
        desc = str(request.data.get('description', '')).strip()
        if not role_key or not name:
            return JsonResponse({'error': 'role_key and name are required.'}, status=status.HTTP_400_BAD_REQUEST)
        roles = list(pu.custom_roles or [])
        if not any(r.get('role_key') == role_key for r in roles):
            roles.append({'role_key': role_key, 'name': name, 'description': desc})
            pu.custom_roles = roles
            pu.save(update_fields=['custom_roles'])
        return JsonResponse({'role_key': role_key, 'name': name, 'description': desc}, status=status.HTTP_201_CREATED)


class CustomRoleDetailView(APIView):
    def delete(self, request, pu_id, role_key):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        roles = [r for r in (pu.custom_roles or []) if r.get('role_key') != role_key]
        pu.custom_roles = roles
        pu.save(update_fields=['custom_roles'])
        return JsonResponse({'message': 'Role deleted'})
