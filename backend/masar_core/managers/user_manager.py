"""UserManager — centralizes authentication, tokens, invitations, RBAC, password management, and audit logs.

Mirrored 1:1 by web/js/core/UserManager.js.
"""
import os
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from backend.masar_core.domain.enums import AuditAction


class UserManager:
    """Manages TenantUser lifecycle, bearer tokens, RBAC checks, and audit trail."""

    DEFAULT_ADMIN_EMAIL_ENV = 'MASAR_ADMIN_EMAIL'
    DEFAULT_ADMIN_PASSWORD_ENV = 'MASAR_ADMIN_PASSWORD'
    DEFAULT_ADMIN_NAME_ENV = 'MASAR_ADMIN_NAME'

    @classmethod
    def token_expiry(cls):
        ttl_hours = getattr(settings, 'API_TOKEN_TTL_HOURS', 168)
        return timezone.now() + timedelta(hours=ttl_hours) if ttl_hours and ttl_hours > 0 else None

    @classmethod
    def log_audit(
        cls,
        actor: str,
        action: str,
        entity_type: str,
        entity_id: str = '',
        production_unit_id=None,
        details: dict | None = None,
    ) -> None:
        from backend.apps.identity.models import AuditEvent
        try:
            AuditEvent.objects.create(
                actor=str(actor or 'system')[:255],
                action=str(action)[:64],
                entity_type=str(entity_type)[:64],
                entity_id=str(entity_id or '')[:128],
                production_unit_id=production_unit_id,
                details=details if isinstance(details, dict) else {},
            )
        except Exception:
            pass

    @classmethod
    def serialize_roles(cls, user) -> list[dict]:
        roles = []
        for r in user.roles.select_related('production_unit').all():
            roles.append({
                'role': r.role,
                'production_unit_id': str(r.production_unit_id) if r.production_unit_id else None,
                'production_unit_code': r.production_unit.code if r.production_unit else '',
                'production_unit_name': r.production_unit.name if r.production_unit else '',
            })
        return roles

    @classmethod
    def serialize_user(cls, user, include_roles: bool = True) -> dict:
        full_name = user.full_name or user.email.split('@')[0].replace('.', ' ').title()
        data = {
            'id': str(user.id),
            'email': user.email,
            'full_name': full_name,
            'role': user.role,
            'is_active': bool(user.is_active),
            'is_server_admin': bool(user.is_server_admin),
            'created_at': user.created_at.isoformat() if user.created_at else None,
            'last_login_at': user.last_login_at.isoformat() if user.last_login_at else None,
        }
        if include_roles:
            data['roles'] = cls.serialize_roles(user)
        return data

    @classmethod
    def create_token(cls, user, is_server_admin: bool = False):
        from backend.apps.identity.models import ApiToken
        prefix = 'adm_' if is_server_admin else 'usr_'
        token_str = f'{prefix}{uuid.uuid4().hex}'
        return ApiToken.objects.create(
            token=token_str,
            user=user,
            is_server_admin=bool(is_server_admin),
            expires_at=cls.token_expiry(),
        )

    @classmethod
    def authenticate(cls, email: str, password: str) -> tuple[dict | None, str | None, int]:
        """Authenticate a Server Admin or Tenant User. Returns (payload, error_message, status_code)."""
        from backend.apps.identity.models import TenantUser

        clean_email = str(email or '').strip()
        if not clean_email or not password:
            return None, 'Email and password are required.', 400

        user = TenantUser.objects.filter(email__iexact=clean_email).first()
        if not user or not user.check_password(password):
            cls.log_audit(clean_email, AuditAction.LOGIN_FAILED, 'TenantUser', clean_email)
            return None, 'Invalid email or password', 401

        if user.is_server_admin:
            if not user.is_active:
                return None, 'Administrator account is inactive', 403
            tok = cls.create_token(user, is_server_admin=True)
            user.last_login_at = timezone.now()
            user.save(update_fields=['last_login_at'])
            admin_data = cls.serialize_user(user, include_roles=False)
            if not admin_data['full_name'] or user.check_password(admin_data['full_name']):
                admin_data['full_name'] = 'Server Admin'
            cls.log_audit(user.email, AuditAction.LOGIN_SUCCESS, 'TenantUser', str(user.id))
            return {
                'is_server_admin': True,
                'token': tok.token,
                'expires_at': tok.expires_at.isoformat() if tok.expires_at else None,
                'admin': admin_data,
                'user': admin_data,
            }, None, 200

        if not user.is_active:
            return (
                None,
                "Account is not yet activated. Please use the 'Accept Invitation' tab with your one-time password to complete registration.",
                403,
            )
        if not user.roles.exists():
            return (
                None,
                'Account has no assigned production units or roles. Please contact an administrator.',
                403,
            )

        tok = cls.create_token(user, is_server_admin=False)
        user.last_login_at = timezone.now()
        user.save(update_fields=['last_login_at'])
        user_data = cls.serialize_user(user, include_roles=True)
        if not user_data['full_name'] or user.check_password(user_data['full_name']):
            user_data['full_name'] = user.email.split('@')[0].replace('.', ' ').title()
        cls.log_audit(user.email, AuditAction.LOGIN_SUCCESS, 'TenantUser', str(user.id))
        return {
            'is_server_admin': False,
            'token': tok.token,
            'expires_at': tok.expires_at.isoformat() if tok.expires_at else None,
            'user': user_data,
        }, None, 200

    @classmethod
    def logout(cls, token_str: str | None, actor: str = 'system') -> int:
        from backend.apps.identity.models import ApiToken
        if token_str:
            deleted, _ = ApiToken.objects.filter(token=token_str).delete()
            cls.log_audit(actor, AuditAction.LOGOUT, 'ApiToken', '')
            return deleted
        return 0

    @classmethod
    def register_invite(
        cls,
        email: str,
        one_time_password: str,
        full_name: str,
        new_password: str,
    ) -> tuple[dict | None, str | None, int]:
        from backend.apps.identity.models import TenantUser

        clean_email = str(email or '').strip()
        user = TenantUser.objects.filter(email__iexact=clean_email).first()
        if not user:
            return None, 'User invitation not found', 404
        if not user.is_server_admin and not user.roles.exists():
            return None, 'User invitation has been revoked', 403
        if not user.check_password(one_time_password):
            return None, 'Invalid one-time password', 400
        if len(str(new_password or '').strip()) < 8:
            return None, 'New password must be at least 8 characters long.', 400

        with transaction.atomic():
            user.set_password(new_password)
            if full_name and str(full_name).strip():
                user.full_name = str(full_name).strip()
            user.is_active = True
            user.save()
            tok = cls.create_token(user, is_server_admin=bool(user.is_server_admin))

        cls.log_audit(user.email, AuditAction.REGISTER_INVITE, 'TenantUser', str(user.id))
        return {
            'token': tok.token,
            'expires_at': tok.expires_at.isoformat() if tok.expires_at else None,
            'user': cls.serialize_user(user, include_roles=True),
        }, None, 200

    @classmethod
    def reset_password(
        cls,
        target_user_id: str,
        new_password: str,
        actor_is_server_admin: bool,
        actor_email: str = 'admin',
    ) -> tuple[dict | None, str | None, int]:
        from backend.apps.identity.models import ApiToken, TenantUser

        clean_pw = str(new_password or '').strip()
        if len(clean_pw) < 8:
            return None, 'New password must be at least 8 characters long.', 400

        target = TenantUser.objects.filter(id=target_user_id).first()
        if not target:
            return None, 'User not found', 404
        if not actor_is_server_admin and target.is_server_admin:
            return None, "Only a Server Admin can reset another Server Admin's password.", 403

        with transaction.atomic():
            target.set_password(clean_pw)
            target.is_active = True
            target.save(update_fields=['password_hash', 'is_active', 'updated_at'])
            ApiToken.objects.filter(user=target).delete()

        cls.log_audit(actor_email, AuditAction.RESET_PASSWORD, 'TenantUser', str(target.id), details={'email': target.email})
        return {
            'message': f'Password reset successfully for {target.email}',
            'user_id': str(target.id),
            'email': target.email,
        }, None, 200

    @classmethod
    def change_password(
        cls,
        user,
        current_password: str,
        new_password: str,
        confirm_password: str | None = None,
        current_token: str | None = None,
    ) -> tuple[dict | None, str | None, int]:
        from backend.apps.identity.models import ApiToken

        if not user or not user.is_active:
            return None, 'Authentication required to change password.', 401
        if not current_password or not new_password:
            return None, 'Current password and new password are required.', 400
        if not user.check_password(current_password):
            return None, 'Current password is incorrect.', 400
        if len(str(new_password).strip()) < 8:
            return None, 'New password must be at least 8 characters long.', 400
        if confirm_password is not None and new_password != str(confirm_password):
            return None, 'New password and confirmation do not match.', 400
        if new_password == current_password:
            return None, 'New password must be different from your current password.', 400

        with transaction.atomic():
            user.set_password(new_password)
            user.save(update_fields=['password_hash', 'updated_at'])
            others = ApiToken.objects.filter(user=user)
            if current_token:
                others = others.exclude(token=current_token)
            others.delete()

        cls.log_audit(user.email, AuditAction.CHANGE_PASSWORD, 'TenantUser', str(user.id))
        return {'message': 'Password changed successfully.'}, None, 200

    @classmethod
    def get_actor(cls, request) -> tuple[str, str]:
        user = getattr(request, 'current_user', None)
        if user:
            actor_id = (user.email or str(user.id)).strip().lower()
            actor_name = (user.full_name or user.email or 'Operator').strip()
            return actor_id, actor_name
        if getattr(request, 'is_server_admin', False) or getattr(request, 'auth_mode', None) == 'dev-bypass':
            return 'admin', 'Server Admin'
        return '', 'Operator'

    @classmethod
    def is_admin(cls, request, pu_id=None) -> bool:
        from backend.apps.identity.models import UserRole

        if getattr(request, 'auth_mode', None) == 'invalid-token':
            return False
        if getattr(request, 'is_server_admin', False) or getattr(request, 'auth_mode', None) == 'dev-bypass':
            return True
        user = getattr(request, 'current_user', None)
        if not user or not user.is_active:
            return False
        if user.is_server_admin:
            return True
        if pu_id:
            return UserRole.objects.filter(user=user, production_unit_id=pu_id, role='PU_ADMIN').exists()
        return False

    @classmethod
    def is_authenticated_admin(cls, request, pu_id=None) -> bool:
        """Return True ONLY when an authenticated Server Admin or PU_ADMIN is signed in."""
        from backend.apps.identity.models import UserRole

        if getattr(request, 'auth_mode', None) in ('invalid-token', 'dev-bypass'):
            return False
        if getattr(request, 'is_server_admin', False):
            return True
        user = getattr(request, 'current_user', None)
        if not user or not user.is_active:
            return False
        if user.is_server_admin:
            return True
        if pu_id:
            return UserRole.objects.filter(user=user, production_unit_id=pu_id, role='PU_ADMIN').exists()
        return False

    @classmethod
    def can_view_pu(cls, request, pu_id) -> bool:
        from backend.apps.identity.models import UserRole

        if cls.is_admin(request, pu_id):
            return True
        user = getattr(request, 'current_user', None)
        if not user or not user.is_active or getattr(request, 'auth_mode', None) == 'invalid-token':
            return False
        return UserRole.objects.filter(user=user, production_unit_id=pu_id).exists()

    @classmethod
    def can_work_in_work_center(cls, request, pu_id, stage_key: str) -> bool:
        """Strictly verify whether the current user is assigned to execute work in `stage_key`.

        Admins (Server Admin / PU_ADMIN) configure Production Units and view status,
        but CANNOT execute workstation operations (separation of duties).
        """
        from backend.apps.identity.models import PipelineStage, UserRole

        auth_mode = getattr(request, 'auth_mode', None)
        if auth_mode == 'invalid-token':
            return False
        user = getattr(request, 'current_user', None)
        if auth_mode == 'dev-bypass' and user is None:
            return True
        if getattr(request, 'is_server_admin', False) or (user and user.is_server_admin):
            return False
        if not user or not user.is_active:
            return False

        roles = list(
            UserRole.objects.filter(user=user, production_unit_id=pu_id).values_list('role', flat=True)
        )
        if not roles:
            return False

        stage = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        stage_upper = str(stage_key or '').strip().upper()
        norm_stage = stage_upper.replace('_', '-')
        parent_upper = str(stage.parent_stage_key or '').strip().upper() if stage else ''
        norm_parent = parent_upper.replace('_', '-')

        for raw_role in roles:
            r_str = str(raw_role or '').strip()
            if not r_str:
                continue
            r_upper = r_str.upper()
            if r_upper in ('PU_ADMIN', 'SERVER_ADMIN', 'SERVER_SUPER_ADMIN'):
                continue
            unit_part = r_str.split(':', 1)[1].strip().upper() if ':' in r_str else r_upper
            norm_unit = unit_part.replace('_', '-')
            if unit_part == stage_upper or norm_unit == norm_stage:
                return True
            if parent_upper and (unit_part == parent_upper or norm_unit == norm_parent):
                return True
        return False

    @classmethod
    def ensure_default_admin(cls, email: str | None = None, password: str | None = None, full_name: str | None = None):
        """Ensure at least one Server Admin exists in the database."""
        from backend.apps.identity.models import TenantUser

        existing = TenantUser.objects.filter(is_server_admin=True).first()
        if existing:
            return existing, False

        admin_email = (email or os.environ.get(cls.DEFAULT_ADMIN_EMAIL_ENV) or 'admin@masar.local').strip()
        admin_pass = password or os.environ.get(cls.DEFAULT_ADMIN_PASSWORD_ENV) or 'Admin@2026!'
        admin_name = (full_name or os.environ.get(cls.DEFAULT_ADMIN_NAME_ENV) or 'Server Admin').strip()

        admin = TenantUser(
            email=admin_email,
            full_name=admin_name,
            role='SERVER_SUPER_ADMIN',
            is_server_admin=True,
            is_active=True,
        )
        admin.set_password(admin_pass)
        admin.save()
        return admin, True
