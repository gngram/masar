import re
import uuid
from datetime import timedelta
from django.conf import settings
from django.utils import timezone
from django.db import models, transaction
from django.http import JsonResponse
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework import status
from identity.models import (
    ProductionUnit, TenantUser,
    UserRole, PipelineStage, WorkUnitCategory, StageRole,
    StageFinishedProduct, ComponentPdfAttachment, ApiToken, AuditEvent, TrackingParameter,
    ProcuredComponent, MasterBomComponent, ContactInquiry
)
from identity.parameter_pdf import (
    extract_pdf_refs_from_dicts,
    link_pdf_attachments_to_product,
    resolve_component_pdf_abspath,
    save_component_parameter_pdf,
    serialize_component_pdf_attachment,
)


def _token_expiry():
    ttl_hours = getattr(settings, 'API_TOKEN_TTL_HOURS', 168)
    return timezone.now() + timedelta(hours=ttl_hours) if ttl_hours and ttl_hours > 0 else None


def _log_audit(actor, action, entity_type, entity_id='', production_unit_id=None, details=None):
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


NON_TRACEABLE_TRACKED_FIELDS = ('batch_lot', 'po_number', 'quantity')


def _parse_bool_flag(val, default=True):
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


def _resolve_component_is_traceable(pu, product_code, payload=None, imm_fields=None):
    """Determine whether a component is traceable based on MasterBomComponent definition
    and optional payload/immutable flag. MasterBomComponent(is_traceable=False) is authoritative.
    """
    code = str(product_code or '').strip()
    if code and pu is not None:
        comp = MasterBomComponent.objects.filter(
            models.Q(production_unit=pu) | models.Q(production_unit__isnull=True),
            component_id__iexact=code,
        ).first()
        if comp is not None and not comp.is_traceable:
            return False
    if isinstance(payload, dict) and 'is_traceable' in payload:
        return _parse_bool_flag(payload.get('is_traceable'), default=True)
    if isinstance(imm_fields, dict) and 'is_traceable' in imm_fields:
        return _parse_bool_flag(imm_fields.get('is_traceable'), default=True)
    return True


def _parse_qty(val, default=1.0):
    try:
        if val is None or val == '':
            return default
        if isinstance(val, dict) and 'value' in val:
            val = val.get('value')
        parsed = float(str(val).strip())
        return parsed if parsed >= 0 else default
    except (ValueError, TypeError):
        return default


def _format_qty(val):
    try:
        f = float(val)
    except (ValueError, TypeError):
        return '1'
    if abs(f - round(f)) < 1e-9:
        return str(int(round(f)))
    return f"{f:.4f}".rstrip('0').rstrip('.')


def _extract_non_traceable_values(imm_fields, param_values, raw_qty=None, extra_param_keys=None):
    imm = imm_fields if isinstance(imm_fields, dict) else {}
    pvals = param_values if isinstance(param_values, dict) else {}

    def _unpack(val):
        if isinstance(val, dict) and 'value' in val:
            return str(val.get('value') or '').strip()
        return str(val or '').strip()

    batch_lot = (
        _unpack(pvals.get('batch_lot'))
        or _unpack(pvals.get('batch_number'))
        or _unpack(imm.get('batch_lot'))
        or _unpack(imm.get('batch_number'))
        or _unpack(imm.get('Batch / Lot Number'))
    )
    po_number = (
        _unpack(pvals.get('po_number'))
        or _unpack(imm.get('po_number'))
        or _unpack(imm.get('PO Number'))
    )
    qty = (
        _unpack(pvals.get('quantity'))
        or _unpack(imm.get('quantity'))
        or _unpack(imm.get('Quantity'))
        or _unpack(raw_qty)
        or '1'
    )

    clean_params = {}
    if batch_lot:
        clean_params['batch_lot'] = batch_lot
    if po_number:
        clean_params['po_number'] = po_number
    clean_params['quantity'] = qty

    clean_imm = {
        'is_traceable': False,
        'quantity': qty,
        'Quantity': qty,
    }
    if batch_lot:
        clean_imm['batch_lot'] = batch_lot
    if po_number:
        clean_imm['po_number'] = po_number
    for sys_key in ('source_item_code', 'source_item_name', 'source_product_id', 'source_stage_key', 'initial_quantity', 'consumptions'):
        if imm.get(sys_key) not in (None, ''):
            clean_imm[sys_key] = imm[sys_key]

    # On downstream stages (e.g. IQC / Store), preserve assigned stage parameters on the batch
    if extra_param_keys:
        disallowed = {'serial_number', 'internal_component_id', 'batch_lot', 'po_number', 'quantity'}
        for raw_k in extra_param_keys:
            k = str(raw_k or '').strip()
            if not k or k.lower() in disallowed:
                continue
            val = _unpack(pvals.get(k)) or _unpack(imm.get(k))
            if val:
                clean_params[k] = val
                clean_imm[k] = val

    return clean_imm, clean_params


def _generate_non_traceable_batch_key(prod_code, batch_lot=''):
    code_part = ''.join(ch for ch in str(prod_code or 'ITEM').upper() if ch.isalnum() or ch in ('-', '_'))[:24] or 'ITEM'
    batch_part = ''.join(ch for ch in str(batch_lot or '').upper() if ch.isalnum() or ch in ('-', '_'))[:24]
    base = f"BATCH-{code_part}-{batch_part}" if batch_part else f"BATCH-{code_part}"
    candidate = f"{base}-{uuid.uuid4().hex[:6].upper()}"
    while StageFinishedProduct.objects.filter(serial_number=candidate).exists():
        candidate = f"{base}-{uuid.uuid4().hex[:6].upper()}"
    return candidate

class UnifiedLoginView(APIView):
    """POST /api/v1/identity/login: authenticates ServerAdmin, then TenantUser."""
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        email = request.data.get('email', '').strip()
        password = request.data.get('password', '')

        if not email or not password:
            return JsonResponse({"error": "Invalid login request payload"}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Check Server Admin directly in database (no hardcoded accounts or aliases)
        admin = TenantUser.objects.filter(email__iexact=email, is_server_admin=True).first()

        if admin and admin.check_password(password):
            if not admin.is_active:
                return JsonResponse({"error": "Administrator account is inactive"}, status=status.HTTP_403_FORBIDDEN)
            token = f"adm_{uuid.uuid4().hex}"
            ApiToken.objects.create(token=token, user=admin, is_server_admin=True, expires_at=_token_expiry())
            admin.last_login_at = timezone.now()
            admin.save(update_fields=['last_login_at'])
            _log_audit(admin.email, 'LOGIN', 'TenantUser', admin.id, details={'is_server_admin': True})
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

        # 2. Check Tenant User directly in database
        user = TenantUser.objects.filter(email__iexact=email).first()

        if user and user.check_password(password):
            if not user.is_active:
                return JsonResponse({
                    "error": "Account is not yet activated. Please use the 'Accept Invitation & Register' tab with your one-time password to complete registration."
                }, status=status.HTTP_403_FORBIDDEN)
            if not user.is_server_admin and not user.roles.exists():
                return JsonResponse({
                    "error": "Account has no assigned production units or roles. Please contact an administrator."
                }, status=status.HTTP_403_FORBIDDEN)
            token = f"usr_{uuid.uuid4().hex}"
            ApiToken.objects.create(token=token, user=user, is_server_admin=False, expires_at=_token_expiry())
            user.last_login_at = timezone.now()
            user.save(update_fields=['last_login_at'])
            _log_audit(user.email, 'LOGIN', 'TenantUser', user.id, details={'is_server_admin': False})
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

        if not TenantUser.objects.filter(is_server_admin=True, is_active=True).exists():
            return JsonResponse(
                {"error": "No administrator account is configured in the database. Create one from the terminal using 'python manage.py initadmin'."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        return JsonResponse({"error": "Invalid email or password"}, status=status.HTTP_401_UNAUTHORIZED)

class RegisterInviteView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        email = request.data.get('email', '').strip()
        otp = request.data.get('one_time_password', '')
        full_name = request.data.get('full_name', '').strip()
        new_password = request.data.get('new_password', '')

        user = TenantUser.objects.filter(email=email).first()
        if not user:
            return JsonResponse({"error": "User invitation not found"}, status=status.HTTP_404_NOT_FOUND)

        if not user.is_server_admin and not user.roles.exists():
            return JsonResponse({"error": "User invitation has been revoked"}, status=status.HTTP_403_FORBIDDEN)

        if not user.check_password(otp):
            return JsonResponse({"error": "Invalid one-time password"}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        if full_name:
            user.full_name = full_name
        user.is_active = True
        user.save()

        token = f"usr_{uuid.uuid4().hex}"
        ApiToken.objects.create(token=token, user=user, is_server_admin=False, expires_at=_token_expiry())
        _log_audit(user.email, 'REGISTER_INVITE', 'TenantUser', user.id)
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

class LogoutView(APIView):
    """POST /api/v1/auth/logout: revokes the current Bearer token."""
    def post(self, request):
        auth_header = request.headers.get('Authorization') or request.META.get('HTTP_AUTHORIZATION') or ''
        revoked = 0
        if auth_header.startswith('Bearer '):
            token_str = auth_header[7:].strip()
            revoked, _ = ApiToken.objects.filter(token=token_str).delete()
        actor = getattr(getattr(request, 'current_user', None), 'email', None) or 'system'
        _log_audit(actor, 'LOGOUT', 'ApiToken', details={'revoked': revoked})
        return JsonResponse({"message": "Logged out successfully", "revoked": revoked})


class AuditEventListView(APIView):
    """GET /api/v1/audit/events: read-only append-only audit trail query."""
    def get(self, request):
        qs = AuditEvent.objects.all()
        entity_type = (request.query_params.get('entity_type') or '').strip()
        entity_id = (request.query_params.get('entity_id') or '').strip()
        action = (request.query_params.get('action') or '').strip()
        if entity_type:
            qs = qs.filter(entity_type=entity_type)
        if entity_id:
            qs = qs.filter(entity_id=entity_id)
        if action:
            qs = qs.filter(action=action)
        try:
            limit = min(500, max(1, int(request.query_params.get('limit', 100))))
        except (ValueError, TypeError):
            limit = 100
        events = [
            {
                "id": str(ev.id),
                "actor": ev.actor,
                "action": ev.action,
                "entity_type": ev.entity_type,
                "entity_id": ev.entity_id,
                "production_unit_id": str(ev.production_unit_id) if ev.production_unit_id else None,
                "details": ev.details or {},
                "created_at": ev.created_at.isoformat(),
            }
            for ev in qs[:limit]
        ]
        return JsonResponse({"events": events, "data": events, "count": len(events)})


class CurrentUserView(APIView):
    def get(self, request):
        if getattr(request, 'auth_mode', None) == 'invalid-token':
            return JsonResponse({"error": "Unauthorized or revoked session"}, status=status.HTTP_401_UNAUTHORIZED)

        user = getattr(request, 'current_user', None)
        is_admin = getattr(request, 'is_server_admin', False)

        if not user:
            auth_header = request.headers.get('Authorization') or request.META.get('HTTP_AUTHORIZATION')
            if auth_header and auth_header.startswith('Bearer '):
                token_str = auth_header[7:].strip()
                tok = ApiToken.objects.select_related('user').filter(token=token_str).first()
                if tok and tok.user:
                    user = tok.user
                    is_admin = bool(tok.is_server_admin or tok.user.is_server_admin)

        if not user or not user.is_active or (not is_admin and not user.roles.exists()):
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

def _get_pu_user_counts(pu_ids):
    if not pu_ids:
        return {}
    rows = (
        UserRole.objects.filter(production_unit_id__in=pu_ids)
        .values('production_unit_id')
        .annotate(user_count=models.Count('user_id', distinct=True))
    )
    return {str(row['production_unit_id']): row['user_count'] for row in rows}


class DedicatedProductionUnitsView(APIView):
    def get(self, request):
        pus = list(ProductionUnit.objects.all().order_by('code'))
        user_counts = _get_pu_user_counts([pu.id for pu in pus])
        res = []
        for pu in pus:
            res.append({
                "id": str(pu.id),
                "code": pu.code,
                "name": pu.name,
                "description": pu.description,
                "user_count": user_counts.get(str(pu.id), 0),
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
        if created:
            from customization.views import ensure_default_stages
            ensure_default_stages(pu)
        user_counts = _get_pu_user_counts([pu.id])
        return JsonResponse({
            "id": str(pu.id),
            "code": pu.code,
            "name": pu.name,
            "description": pu.description,
            "user_count": user_counts.get(str(pu.id), 0),
        }, status=status.HTTP_201_CREATED)

class ProductionUnitDetailView(APIView):
    def get(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production unit not found"}, status=status.HTTP_404_NOT_FOUND)
        user_counts = _get_pu_user_counts([pu.id])
        return JsonResponse({
            "id": str(pu.id),
            "code": pu.code,
            "name": pu.name,
            "description": pu.description,
            "user_count": user_counts.get(str(pu.id), 0),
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

        user_counts = _get_pu_user_counts([pu.id])
        return JsonResponse({
            "id": str(pu.id),
            "code": pu.code,
            "name": pu.name,
            "description": pu.description,
            "user_count": user_counts.get(str(pu.id), 0),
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
        if getattr(request, 'auth_mode', None) == 'invalid-token':
            return JsonResponse({"error": "Unauthorized or revoked session"}, status=status.HTTP_401_UNAUTHORIZED)
        user = getattr(request, 'current_user', None)
        is_admin = getattr(request, 'is_server_admin', False)
        if user and not is_admin:
            pu_ids = UserRole.objects.filter(user=user).values_list('production_unit_id', flat=True).distinct()
            pus = list(ProductionUnit.objects.filter(id__in=pu_ids).order_by('code'))
        else:
            pus = list(ProductionUnit.objects.all().order_by('code'))
        user_counts = _get_pu_user_counts([pu.id for pu in pus])
        res = []
        for pu in pus:
            res.append({
                "id": str(pu.id),
                "code": pu.code,
                "name": pu.name,
                "description": pu.description,
                "user_count": user_counts.get(str(pu.id), 0),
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
        with transaction.atomic():
            UserRole.objects.filter(production_unit_id=pu_id, user_id=user_id, role=role).delete()
            user = TenantUser.objects.filter(id=user_id).first()
            if user and not user.is_server_admin and not user.roles.exists():
                ApiToken.objects.filter(user=user).delete()
                user.delete()
        return JsonResponse({"message": "Role removed"})

class RemoveUserFromPUView(APIView):
    def delete(self, request, pu_id, user_id):
        with transaction.atomic():
            UserRole.objects.filter(production_unit_id=pu_id, user_id=user_id).delete()
            user = TenantUser.objects.filter(id=user_id).first()
            if user and not user.is_server_admin and not user.roles.exists():
                ApiToken.objects.filter(user=user).delete()
                user.delete()
        return JsonResponse({"message": "User removed from production unit"})


class AdminResetUserPasswordView(APIView):
    """POST /api/v1/auth/production-units/<pu_id>/users/<user_id>/reset-password
    or POST /api/v1/auth/users/<user_id>/reset-password
    Allows a Server Admin (or PU_ADMIN of that PU) to reset any user's password
    and revoke their existing sessions.
    """
    def post(self, request, user_id, pu_id=None):
        if getattr(request, 'auth_mode', None) == 'invalid-token':
            return JsonResponse({"error": "Unauthorized session"}, status=status.HTTP_401_UNAUTHORIZED)

        is_server_admin = bool(getattr(request, 'is_server_admin', False) or getattr(request, 'auth_mode', None) == 'dev-bypass')
        actor = getattr(request, 'current_user', None)
        is_pu_admin = False
        if not is_server_admin and actor and pu_id:
            is_pu_admin = UserRole.objects.filter(
                user=actor, production_unit_id=pu_id, role='PU_ADMIN'
            ).exists()

        if not is_server_admin and not is_pu_admin:
            return JsonResponse(
                {"error": "Administrator privileges required to reset user passwords."},
                status=status.HTTP_403_FORBIDDEN,
            )

        new_password = str(request.data.get('new_password', '')).strip()
        if len(new_password) < 8:
            return JsonResponse(
                {"error": "New password must be at least 8 characters long."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        target_user = TenantUser.objects.filter(id=user_id).first()
        if not target_user:
            return JsonResponse({"error": "User not found"}, status=status.HTTP_404_NOT_FOUND)

        if not is_server_admin and target_user.is_server_admin:
            return JsonResponse(
                {"error": "Only a Server Admin can reset another Server Admin's password."},
                status=status.HTTP_403_FORBIDDEN,
            )

        with transaction.atomic():
            target_user.set_password(new_password)
            target_user.is_active = True
            target_user.save(update_fields=['password_hash', 'is_active', 'updated_at'])
            # Revoke all active tokens so the user must sign in with the new password
            ApiToken.objects.filter(user=target_user).delete()

        return JsonResponse({
            "message": f"Password reset successfully for {target_user.email}",
            "user_id": str(target_user.id),
            "email": target_user.email,
        })


class ChangePasswordView(APIView):
    """POST /api/v1/auth/change-password
    Allows any authenticated user (Operator, PU Admin, or Server Admin) to change
    their own password after verifying their current password.
    """
    def post(self, request):
        if getattr(request, 'auth_mode', None) == 'invalid-token':
            return JsonResponse({"error": "Unauthorized session"}, status=status.HTTP_401_UNAUTHORIZED)

        user = getattr(request, 'current_user', None)
        current_token = None
        auth_header = request.headers.get('Authorization') or request.META.get('HTTP_AUTHORIZATION')
        if auth_header and auth_header.startswith('Bearer '):
            current_token = auth_header[7:].strip()
            if not user:
                tok = ApiToken.objects.select_related('user').filter(token=current_token).first()
                if tok and tok.user:
                    user = tok.user

        if not user or not user.is_active:
            return JsonResponse({"error": "Authentication required to change password."}, status=status.HTTP_401_UNAUTHORIZED)

        current_password = str(request.data.get('current_password', ''))
        new_password = str(request.data.get('new_password', ''))
        confirm_password = request.data.get('confirm_password')

        if not current_password or not new_password:
            return JsonResponse(
                {"error": "Current password and new password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not user.check_password(current_password):
            return JsonResponse(
                {"error": "Current password is incorrect."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(new_password.strip()) < 8:
            return JsonResponse(
                {"error": "New password must be at least 8 characters long."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if confirm_password is not None and new_password != str(confirm_password):
            return JsonResponse(
                {"error": "New password and confirmation do not match."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if new_password == current_password:
            return JsonResponse(
                {"error": "New password must be different from your current password."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            user.set_password(new_password)
            user.save(update_fields=['password_hash', 'updated_at'])
            # Revoke other sessions while preserving the current active token
            other_tokens = ApiToken.objects.filter(user=user)
            if current_token:
                other_tokens = other_tokens.exclude(token=current_token)
            other_tokens.delete()

        return JsonResponse({"message": "Password changed successfully."})

class PipelineStagesView(APIView):
    def get(self, request, pu_id):
        from customization.views import normalize_pu_stages
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if pu:
            normalize_pu_stages(pu)
        stages = PipelineStage.objects.filter(production_unit_id=pu_id).order_by('sequence_num', 'id')
        assembly_type = request.query_params.get('assembly_type')
        if assembly_type and assembly_type != 'ALL':
            if assembly_type == 'CHAIN':
                stages = stages.filter(models.Q(assembly_type='CHAIN') | models.Q(parent_stage_key='', is_subassembly=False))
            else:
                stages = stages.filter(assembly_type=assembly_type)
        first_wc_key = _get_first_work_center_key(pu) if pu else ''
        res = []
        for s in stages:
            cat = s.resolve_unit_category()
            is_division = (cat == WorkUnitCategory.DIVISION)
            is_work_center = (cat == WorkUnitCategory.WORK_CENTER)
            parent_key = "" if is_division else (s.parent_stage_key or "")
            is_division_wc = is_work_center and bool(parent_key)
            is_standalone_wc = is_work_center and not bool(parent_key)
            can_work = is_work_center and _user_can_work_in_stage(request, pu_id, s.stage_key)
            is_first_wc = (is_work_center and s.stage_key == first_wc_key)
            res.append({
                "id": str(s.id),
                "production_unit_id": str(s.production_unit_id),
                "stage_key": s.stage_key,
                "name": s.name,
                "sequence_num": s.sequence_num,
                "description": s.description,
                "output_product_name": "" if is_division else s.output_product_name,
                "output_product_code": "" if is_division else s.output_product_code,
                "output_items": [] if is_division else (s.output_items or []),
                "input_items": [] if is_division else (s.input_items or []),
                "intermediate_statuses": s.intermediate_statuses,
                "custom_fields": [] if is_division else (s.custom_fields or []),
                "assembly_type": s.assembly_type,
                "parent_stage_key": parent_key,
                "parent_division_key": parent_key,
                "assigned_parameters": [] if is_division else (s.assigned_parameters or []),
                "mutable_parameters": [] if is_division else (s.mutable_parameters or []),
                "bom_inputs": [] if is_division else (s.bom_inputs or []),
                "source_stages": [] if is_division else (s.source_stages or []),
                "is_first_work_center": is_first_wc,
                "is_first_operational_unit": is_first_wc,
                "stage_role": "" if is_division else s.resolve_stage_role(),
                "allow_drop_faulty": False if is_division else s.resolve_allow_drop_faulty(),
                "is_incoming_inspection": (is_work_center and _is_incoming_inspection_stage(s, s.stage_key)),
                "can_work": can_work,
                "unit_category": cat,
                # Standardized Division / Work Center flags
                "is_division": is_division,
                "is_work_center": is_work_center,
                "is_division_work_center": is_division_wc,
                # Backward-compatible legacy aliases
                "is_composite_unit": is_division,
                "is_standalone_unit": is_standalone_wc,
                "is_subunit": is_division_wc,
                "is_group_unit": is_division,
                "is_standalone": is_standalone_wc,
                "is_subassembly": is_division_wc,
                # Workstation widgets are loaded strictly for authorized workstation users
                "enabled_widgets": (
                    __import__('customization.instructions_pdf', fromlist=['merge_widgets_with_instructions_meta'])
                    .merge_widgets_with_instructions_meta(s, s.enabled_widgets or {})
                    if can_work else {}
                ),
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

def _get_stage_autotag_prefix(stage, stage_key=''):
    """Return normalized prefix from a stage's auto_tag_generator widget config."""
    widgets = (stage.enabled_widgets if stage and isinstance(stage.enabled_widgets, dict) else {}) or {}
    cfg = widgets.get('auto_tag_generator') or {}
    raw_prefix = cfg.get('prefix')
    if raw_prefix is None or str(raw_prefix).strip() == '':
        base_key = (stage.stage_key if stage else stage_key) or 'SN'
        raw_prefix = f"{base_key[:6]}-"
    raw_prefix = str(raw_prefix).strip().upper()
    return raw_prefix if raw_prefix.endswith('-') else f"{raw_prefix}-"


def _generate_unique_internal_component_id(pu, stage, stage_key=''):
    """Generate a unique Internal Component ID prefixed with the stage's auto_tag_generator widget prefix."""
    widgets = (stage.enabled_widgets if stage and isinstance(stage.enabled_widgets, dict) else {}) or {}
    cfg = widgets.get('auto_tag_generator') or {}
    prefix = _get_stage_autotag_prefix(stage, stage_key)
    try:
        digits = max(3, min(10, int(cfg.get('digits', 5))))
    except (ValueError, TypeError):
        digits = 5
    include_date = cfg.get('include_date', True) is not False
    date_part = f"{timezone.now().strftime('%Y%m%d')}-" if include_date else ""
    stem = f"{prefix}{date_part}"

    # Start sequence from existing items with the same stem for deterministic, human-readable IDs
    existing_qs = StageFinishedProduct.objects.filter(production_unit=pu)
    existing_sns = set(existing_qs.filter(serial_number__startswith=stem).values_list('serial_number', flat=True))
    existing_icids = set()
    for imm in existing_qs.values_list('immutable_fields', flat=True):
        if isinstance(imm, dict):
            icid = imm.get('internal_component_id')
            if isinstance(icid, str) and icid.startswith(stem):
                existing_icids.add(icid)
    used = existing_sns | existing_icids

    seq = len(used) + 1
    while True:
        candidate = f"{stem}{str(seq).zfill(digits)}"
        if candidate not in used and not StageFinishedProduct.objects.filter(serial_number=candidate).exists():
            return candidate
        seq += 1


def _sanitize_uid_prefix(raw_prefix: str = '', fallback_code: str = 'UID') -> str:
    """Normalize a user-editable UID prefix (defaults to product code / ID)."""
    text = str(raw_prefix or '').strip()
    if not text:
        text = str(fallback_code or '').strip()
    cleaned = re.sub(r'[^A-Za-z0-9_-]+', '-', text).strip('-_').upper()
    return cleaned or 'UID'


def _generate_server_timestamp_uid(pu, stage_key: str = '', prefix: str = '', prod_code: str = '', extra_used=None):
    """Generate a globally unique traceable UID representing server local date & time.

    Format: `<PREFIX>-<YYYYMMDD>-<HHMMSS>` (or `<PREFIX>-<YYYYMMDD>-<HHMMSS>-01`, `-02`, ...
    when multiple traceable items are introduced within the same second).
    Default prefix is `prod_code` (product ID), editable by the stage user via `prefix`.
    """
    clean_prefix = _sanitize_uid_prefix(prefix, fallback_code=prod_code or 'UID')
    now_local = timezone.localtime(timezone.now())
    ts_str = now_local.strftime('%Y%m%d-%H%M%S')
    base_uid = f"{clean_prefix}-{ts_str}"

    used = set(extra_used or ())
    if pu is not None:
        existing_sns = set(
            StageFinishedProduct.objects.filter(
                production_unit=pu, serial_number__startswith=base_uid
            ).values_list('serial_number', flat=True)
        )
        used |= existing_sns
        for imm in StageFinishedProduct.objects.filter(production_unit=pu).values_list('immutable_fields', flat=True):
            if isinstance(imm, dict):
                u_val = str(imm.get('uid') or '').strip()
                if u_val.startswith(base_uid):
                    used.add(u_val)

    candidate = base_uid
    seq = 1
    while candidate in used or StageFinishedProduct.objects.filter(serial_number=candidate).exists():
        candidate = f"{base_uid}-{str(seq).zfill(2)}"
        seq += 1

    return candidate, clean_prefix, ts_str, now_local.isoformat()


class StageNextComponentIdView(APIView):
    """GET /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/next-id:
    Preview next unique widget-prefixed ID and server date/time traceable UID.
    Accepts optional query params `?product_code=<CODE>&prefix=<PREFIX>`.
    """
    def get(self, request, pu_id, stage_key):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first()
        next_id = _generate_unique_internal_component_id(pu, stage, stage_key)
        prefix = _get_stage_autotag_prefix(stage, stage_key)
        req_prod_code = str(request.query_params.get('product_code') or '').strip()
        req_uid_prefix = str(request.query_params.get('prefix') or '').strip()
        uid, uid_prefix, server_ts, server_iso = _generate_server_timestamp_uid(
            pu, stage_key=stage_key, prefix=req_uid_prefix, prod_code=req_prod_code or (stage.output_product_code if stage else '') or stage_key
        )
        return JsonResponse({
            "internal_component_id": next_id,
            "next_id": next_id,
            "prefix": prefix,
            "stage_key": stage_key,
            "uid": uid,
            "uid_prefix": uid_prefix,
            "server_timestamp": server_ts,
            "server_iso": server_iso,
        })


def _get_request_actor(request):
    """Return (actor_email_or_id, actor_display_name) for the current request."""
    user = getattr(request, 'current_user', None)
    if user:
        actor_id = (user.email or str(user.id)).strip().lower()
        actor_name = (user.full_name or user.email or 'Operator').strip()
        return actor_id, actor_name
    if getattr(request, 'is_server_admin', False) or getattr(request, 'auth_mode', None) == 'dev-bypass':
        return 'admin', 'Server Admin'
    return '', 'Operator'


ADMIN_ROLE_KEYS = ('PU_ADMIN', 'SERVER_ADMIN', 'SERVER_SUPER_ADMIN')


def _is_admin_user(request, pu_id=None):
    """Return True if the request is authenticated as a Server Admin or PU Admin.
    Does not treat unauthenticated dev-bypass mode (current_user is None) as a logged-in admin.
    """
    if getattr(request, 'auth_mode', None) == 'dev-bypass' and getattr(request, 'current_user', None) is None:
        return False
    if getattr(request, 'is_server_admin', False):
        return True
    user = getattr(request, 'current_user', None)
    if not user:
        return False
    if getattr(user, 'is_server_admin', False) or str(getattr(user, 'role', '') or '').strip().upper() in ADMIN_ROLE_KEYS:
        return True
    if pu_id is not None:
        return UserRole.objects.filter(
            user=user,
            production_unit_id=pu_id,
            role__in=ADMIN_ROLE_KEYS,
        ).exists()
    return UserRole.objects.filter(user=user, role__in=ADMIN_ROLE_KEYS).exists()


def _workstation_forbidden_response(request, pu_id, stage_key):
    if _is_admin_user(request, pu_id):
        return JsonResponse(
            {"error": "Administrators can configure the production unit and view status, but cannot perform workstation operations."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return JsonResponse(
        {"error": f"You are not assigned to work in unit '{stage_key}'. Access is read-only."},
        status=status.HTTP_403_FORBIDDEN,
    )


def _user_can_view_pu(request, pu_id):
    """Return True if the requester is authenticated to view resources belonging to `pu_id`."""
    if getattr(request, 'auth_mode', None) == 'invalid-token':
        return False
    if getattr(request, 'auth_mode', None) == 'dev-bypass' and getattr(request, 'current_user', None) is None:
        return True
    if _is_admin_user(request, pu_id):
        return True
    user = getattr(request, 'current_user', None)
    if not user or not user.is_active:
        return False
    return UserRole.objects.filter(user=user, production_unit_id=pu_id).exists()


def _user_can_work_in_stage(request, pu_id, stage_key):
    """Strictly check whether the current user is allowed to perform work/write actions
    in `stage_key` of `pu_id`. Read-only viewing of finished products/status/BoM is allowed
    across all units, while workstation operations and widgets are strictly restricted
    to non-admin workstation users assigned to that unit. Administrators can configure
    production units and monitor status, but cannot work on any workstation.
    """
    if getattr(request, 'auth_mode', None) == 'invalid-token':
        return False
    if getattr(request, 'auth_mode', None) == 'dev-bypass' and getattr(request, 'current_user', None) is None:
        return True
    if _is_admin_user(request, pu_id):
        return False
    user = getattr(request, 'current_user', None)
    if not user or not user.is_active:
        return False

    roles = list(UserRole.objects.filter(user=user, production_unit_id=pu_id).values_list('role', flat=True))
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
        if r_upper in ADMIN_ROLE_KEYS:
            continue
        unit_part = r_str.split(':', 1)[1].strip().upper() if ':' in r_str else r_upper
        norm_unit = unit_part.replace('_', '-')
        if unit_part == stage_upper or norm_unit == norm_stage:
            return True
        if parent_upper and (unit_part == parent_upper or norm_unit == norm_parent):
            return True
    return False


def _is_incoming_inspection_stage(stage=None, stage_key=''):
    """Return True if faulty components may be dropped at this stage.
    Respects the configurable PipelineStage.allow_drop_faulty / stage_role fields first,
    with backward-compatible fallback only when those fields are unset.
    """
    if stage is not None:
        return stage.resolve_allow_drop_faulty()

    key_upper = str(stage_key or '').strip().upper()
    if key_upper in ('INCOMING_INSPECTION', 'INCOMING', 'INSPECT', 'VERIFY', 'VERIFY_STORE', 'RECEIVE'):
        return True
    if key_upper.startswith('ITP-01'):
        return True
    return False


def _derive_faulty_from_fields(imm_fields=None, param_values=None):
    """Inspect component fields/parameters for explicit incoming-inspection failure markers.
    Returns (is_faulty: bool, default_reason: str).
    """
    imm = imm_fields if isinstance(imm_fields, dict) else {}
    pvals = param_values if isinstance(param_values, dict) else {}

    def _get_val(key):
        val = pvals.get(key)
        if isinstance(val, dict) and 'value' in val:
            val = val.get('value')
        if val in (None, ''):
            val = imm.get(key)
            if isinstance(val, dict) and 'value' in val:
                val = val.get('value')
        return str(val or '').strip().upper()

    phys = _get_val('physical_condition')
    if phys in ('DAMAGED', 'FAULTY', 'DEFECTIVE'):
        return True, f"Physical condition: {phys.title()}"

    tstat = _get_val('test_status')
    if tstat in ('FAILED', 'FAIL', 'FAULTY'):
        return True, f"Incoming inspection test status: {tstat}"

    inv_stat = _get_val('inventory_status')
    if inv_stat in ('REJECTED', 'FAULTY'):
        return True, f"Inventory status: {inv_stat.title()}"

    return False, ''


def _is_product_faulty(prod):
    """Return True if a StageFinishedProduct is currently marked faulty/rejected."""
    if not prod:
        return False
    if str(prod.inspection_status or '').strip().upper() == 'FAULTY':
        return True
    if str(prod.status or '').strip().upper() in ('FAULTY', 'REJECTED'):
        return True
    is_flt, _ = _derive_faulty_from_fields(prod.immutable_fields, prod.parameter_values)
    return is_flt


def _get_source_stage_objects(pu, stage):
    """Resolve the source PipelineStage objects for a downstream operational unit."""
    configured_source_keys = [
        str(k).strip() for k in (stage.source_stages or []) if str(k).strip()
    ]
    if configured_source_keys:
        return list(
            PipelineStage.objects.filter(
                production_unit=pu,
                stage_key__in=configured_source_keys
            ).order_by('sequence_num', 'id')
        )
    return _resolve_previous_stages(pu, stage)


def _get_first_work_center_key(pu):
    """Return the stage_key of the very first Work Center in the Production Unit.
    Only this first Work Center takes Master BoM as its input.
    """
    all_stages = list(PipelineStage.objects.filter(production_unit=pu).order_by('sequence_num', 'id'))
    top_level = [s for s in all_stages if not (s.parent_stage_key or '').strip()]
    children_by_parent = {}
    for s in all_stages:
        pkey = (s.parent_stage_key or '').strip()
        if pkey:
            children_by_parent.setdefault(pkey, []).append(s)

    for top in top_level:
        if top.is_division:
            work_centers = children_by_parent.get(top.stage_key, [])
            if work_centers:
                return work_centers[0].stage_key
        else:
            return top.stage_key
    return ''


# Backward-compatible alias
_get_first_operational_stage_key = _get_first_work_center_key


def _are_work_centers_parallel(work_centers):
    """Return True if sibling Work Centers inside a Division represent parallel independent
    assemblies (i.e. they produce distinct non-overlapping output_items), False if sequential.
    """
    if len(work_centers) <= 1:
        return False
    output_sets = []
    for wc in work_centers:
        codes = {
            str(o.get('item_code') or o.get('code') or '').strip().upper()
            for o in (wc.output_items or [])
            if isinstance(o, dict) and (o.get('item_code') or o.get('code'))
        }
        output_sets.append(codes)
    # Must have non-empty outputs on at least 2 Work Centers and no overlap between them
    non_empty = [s for s in output_sets if s]
    if len(non_empty) < 2:
        return False
    seen = set()
    for s in non_empty:
        if seen & s:
            return False
        seen |= s
    return True


_are_subunits_parallel = _are_work_centers_parallel


def _resolve_previous_stages(pu, stage):
    """Determine the upstream Work Center(s) whose outputs feed into `stage`.
    Returns an empty list if `stage` is the initial executable Work Center in the pipeline.
    """
    all_stages = list(PipelineStage.objects.filter(production_unit=pu).order_by('sequence_num', 'id'))
    top_level = [s for s in all_stages if not (s.parent_stage_key or '').strip()]
    children_by_parent = {}
    for s in all_stages:
        pkey = (s.parent_stage_key or '').strip()
        if pkey:
            children_by_parent.setdefault(pkey, []).append(s)

    def _terminal_outputs_of_top_stage(top_stage):
        work_centers = children_by_parent.get(top_stage.stage_key, [])
        if not work_centers:
            return [top_stage]
        if _are_work_centers_parallel(work_centers):
            return work_centers
        return [work_centers[-1]]

    parent_key = (stage.parent_stage_key or '').strip()
    if parent_key:
        siblings = children_by_parent.get(parent_key, [])
        is_parallel = _are_work_centers_parallel(siblings)
        idx = next((i for i, s in enumerate(siblings) if s.stage_key == stage.stage_key), 0)
        if not is_parallel and idx > 0:
            return [siblings[idx - 1]]
        # First Work Center of a sequential Division, or any Work Center of a parallel Division:
        # look at the previous top-level unit before its parent Division.
        parent_idx = next((i for i, s in enumerate(top_level) if s.stage_key == parent_key), -1)
        if parent_idx <= 0:
            return []
        return _terminal_outputs_of_top_stage(top_level[parent_idx - 1])

    # Top-level Work Center
    top_idx = next((i for i, s in enumerate(top_level) if s.stage_key == stage.stage_key), -1)
    if top_idx <= 0:
        return []
    return _terminal_outputs_of_top_stage(top_level[top_idx - 1])


def _stage_allows_input_component(stage, source_stage_key: str, product_code: str) -> bool:
    """Return True if `stage` allows consuming `product_code` from `source_stage_key`.

    When `stage.bom_inputs` is empty, all outputs from `stage.source_stages` are allowed
    for backward compatibility. When `stage.bom_inputs` is configured, only components
    explicitly listed for that source Work Center (or legacy entries without source_stage_key
    matching `product_code`) are permitted.
    """
    bom_inputs = getattr(stage, 'bom_inputs', None) if stage else None
    if not isinstance(bom_inputs, list) or len(bom_inputs) == 0:
        return True
    target_code = str(product_code or '').strip().upper()
    target_src = str(source_stage_key or '').strip()
    if not target_code:
        return False
    for entry in bom_inputs:
        if not isinstance(entry, dict):
            continue
        code = str(entry.get('item_code') or entry.get('component_id') or entry.get('code') or '').strip().upper()
        src = str(entry.get('source_stage_key') or '').strip()
        if not code:
            continue
        if code == target_code and (not src or src == target_src):
            return True
    return False


def _resolve_stage_producible_components(
    pu,
    stage_key: str,
    *,
    stages_map=None,
    bom_map=None,
    downstream_output_codes=None,
    visited=None,
) -> list[dict]:
    """Resolve the list of components a Work Center `stage_key` can emit/pass through.

    100% generic & DB-driven:
    - If `stage` defines explicit `output_items` (or `output_product_code`), returns those.
    - Else if `stage` defines `bom_inputs`, returns those pass-through components.
    - Else if `stage` defines `source_stages`, recursively unions their producible components.
    - Else (first operational unit / Intake), returns all active Master BoM procured components
      (excluding in-house outputs of downstream Work Centers).
    - Also includes any existing `StageFinishedProduct` codes already recorded at `stage_key`.
    """
    if visited is None:
        visited = set()
    skey = str(stage_key or '').strip()
    if not skey or skey in visited:
        return []
    visited.add(skey)

    if stages_map is None:
        stages_map = {s.stage_key: s for s in PipelineStage.objects.filter(production_unit=pu)}
    if bom_map is None:
        bom_map = {}
        for mc in MasterBomComponent.objects.filter(
            models.Q(production_unit=pu) | models.Q(production_unit__isnull=True),
            is_active=True,
        ).order_by('component_name', 'component_id'):
            cid = str(mc.component_id or '').strip().upper()
            if cid and cid not in bom_map:
                bom_map[cid] = mc
    if downstream_output_codes is None:
        first_wc_key = _get_first_work_center_key(pu)
        downstream_output_codes = set()
        for ds in stages_map.values():
            if ds.stage_key == first_wc_key or ds.is_division:
                continue
            oc = str(ds.output_product_code or '').strip().upper()
            if oc:
                downstream_output_codes.add(oc)
            for oi in (ds.output_items or []):
                if isinstance(oi, dict):
                    oic = str(oi.get('item_code') or oi.get('code') or '').strip().upper()
                    if oic:
                        downstream_output_codes.add(oic)

    st = stages_map.get(skey)
    if not st or st.is_division:
        return []

    found = {}

    def _add_comp(code, name='', unit='pcs', category='', is_traceable=True):
        up = str(code or '').strip().upper()
        if not up or up in found:
            return
        mc = bom_map.get(up)
        found[up] = {
            "item_code": mc.component_id if mc else str(code).strip(),
            "name": (mc.component_name if mc else '') or str(name or code).strip(),
            "unit": (mc.unit if mc else '') or str(unit or 'pcs').strip(),
            "category": (mc.category if mc else '') or str(category or '').strip(),
            "is_traceable": bool(mc.is_traceable) if mc else bool(is_traceable),
        }

    # 1. Explicit outputs defined on this Work Center
    explicit_outputs = []
    if isinstance(st.output_items, list) and len(st.output_items) > 0:
        for oi in st.output_items:
            if isinstance(oi, dict):
                c = oi.get('item_code') or oi.get('code') or oi.get('component_id')
                if c:
                    explicit_outputs.append((c, oi.get('name') or '', oi.get('unit') or 'pcs'))
    elif str(st.output_product_code or '').strip():
        explicit_outputs.append((st.output_product_code, st.output_product_name or '', 'pcs'))

    if explicit_outputs:
        for c, n, u in explicit_outputs:
            _add_comp(c, n, u)
    elif isinstance(st.bom_inputs, list) and len(st.bom_inputs) > 0:
        # 2. Pass-through Work Center with explicit bom_inputs
        for bi in st.bom_inputs:
            if isinstance(bi, dict):
                c = bi.get('item_code') or bi.get('component_id') or bi.get('code')
                if c:
                    _add_comp(c, bi.get('name') or '', bi.get('unit') or 'pcs')
    elif isinstance(st.source_stages, list) and len(st.source_stages) > 0:
        # 3. Pass-through Work Center delegating to upstream sources
        for upstream_key in st.source_stages:
            for item in _resolve_stage_producible_components(
                pu,
                upstream_key,
                stages_map=stages_map,
                bom_map=bom_map,
                downstream_output_codes=downstream_output_codes,
                visited=set(visited),
            ):
                _add_comp(
                    item['item_code'],
                    item.get('name', ''),
                    item.get('unit', 'pcs'),
                    item.get('category', ''),
                    item.get('is_traceable', True),
                )
    else:
        # 4. First operational unit (Intake): active procured Master BoM components
        for cid, mc in bom_map.items():
            if cid in downstream_output_codes:
                continue
            _add_comp(mc.component_id, mc.component_name, mc.unit or 'pcs', mc.category or '', bool(mc.is_traceable))

    # Include any existing product codes already recorded in this stage (only if still in active Master BoM when defined)
    for row in StageFinishedProduct.objects.filter(
        production_unit=pu, stage_key=skey
    ).values('product_code', 'product_name').distinct():
        pcode = str(row['product_code'] or '').strip()
        if pcode and (not bom_map or pcode.upper() in bom_map):
            _add_comp(pcode, row['product_name'] or pcode)

    return list(found.values())


def _validate_stage_bom_inputs_for_sources(pu, stage_key: str, source_stages: list, raw_bom_inputs: list):
    """Validate and normalize `bom_inputs` so every chosen input belongs strictly to a
    selected source Work Center in `source_stages` and is producible by that source.

    Returns (normalized_list, error_message_or_None).
    """
    if not isinstance(raw_bom_inputs, list) or len(raw_bom_inputs) == 0:
        return [], None

    clean_sources = [str(k).strip() for k in (source_stages or []) if str(k).strip() and str(k).strip() != stage_key]
    if not clean_sources:
        # If no source_stages are defined yet, reject any entry referencing an unselected source_stage_key,
        # while remaining backward-compatible with legacy stage creation payloads that omit source_stages.
        legacy_normalized = []
        seen_legacy = set()
        for raw in raw_bom_inputs:
            if not isinstance(raw, dict):
                continue
            src_ref = str(raw.get('source_stage_key') or '').strip()
            if src_ref:
                return [], f"Input component references source '{src_ref}', which is not in this Work Center's selected Input Sources."
            code_raw = str(raw.get('item_code') or raw.get('component_id') or raw.get('code') or '').strip()
            if not code_raw:
                continue
            if code_raw.upper() in seen_legacy:
                continue
            seen_legacy.add(code_raw.upper())
            legacy_normalized.append({
                "source_stage_key": "",
                "item_code": code_raw,
                "name": str(raw.get('name') or raw.get('component_name') or code_raw).strip(),
                "unit": str(raw.get('unit') or 'pcs').strip(),
                "quantity": raw.get('quantity', 1),
            })
        return legacy_normalized, None

    stages_map = {s.stage_key: s for s in PipelineStage.objects.filter(production_unit=pu)}
    bom_map = {}
    for mc in MasterBomComponent.objects.filter(
        models.Q(production_unit=pu) | models.Q(production_unit__isnull=True),
        is_active=True,
    ):
        cid = str(mc.component_id or '').strip().upper()
        if cid and cid not in bom_map:
            bom_map[cid] = mc

    # Build producible map per selected source stage
    producible_by_source = {}
    for src_key in clean_sources:
        items = _resolve_stage_producible_components(
            pu, src_key, stages_map=stages_map, bom_map=bom_map
        )
        producible_by_source[src_key] = {str(it['item_code']).strip().upper(): it for it in items}

    normalized = []
    seen = set()
    for raw in raw_bom_inputs:
        if not isinstance(raw, dict):
            continue
        code_raw = str(raw.get('item_code') or raw.get('component_id') or raw.get('code') or '').strip()
        if not code_raw:
            continue
        code_up = code_raw.upper()
        src_key = str(raw.get('source_stage_key') or '').strip()
        if not src_key:
            if len(clean_sources) == 1:
                src_key = clean_sources[0]
            else:
                return [], f"Input component '{code_raw}' must specify a source_stage_key from the selected Input Source Work Centers."
        if src_key not in clean_sources:
            return [], f"Input component '{code_raw}' references source '{src_key}', which is not in this Work Center's selected Input Sources."

        allowed_for_src = producible_by_source.get(src_key, {})
        if allowed_for_src and code_up not in allowed_for_src:
            src_name = stages_map[src_key].name if src_key in stages_map else src_key
            return [], f"Component '{code_raw}' is not produced by or available from source Work Center '{src_name}' ({src_key})."

        pair = (src_key, code_up)
        if pair in seen:
            continue
        seen.add(pair)

        meta = allowed_for_src.get(code_up) or {}
        mc = bom_map.get(code_up)
        try:
            qty = float(raw.get('quantity', 1))
            if qty <= 0:
                qty = 1
            qty = int(qty) if qty.is_integer() else qty
        except (TypeError, ValueError):
            qty = 1

        normalized.append({
            "source_stage_key": src_key,
            "item_code": meta.get('item_code') or (mc.component_id if mc else code_raw),
            "name": raw.get('name') or meta.get('name') or (mc.component_name if mc else code_raw),
            "unit": raw.get('unit') or meta.get('unit') or (mc.unit if mc else 'pcs'),
            "quantity": qty,
        })

    return normalized, None


class StageAvailableInputsView(APIView):
    """GET /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/available-inputs
    Returns the selectable input components for this Work Center:
    - First Work Center in the PU: active Master BoM components (input_source = 'BOM').
    - All intermediate/downstream Work Centers: all finished products (StageFinishedProduct)
      of the Work Center's configured `source_stages` (falling back to `_resolve_previous_stages`
      only if `source_stages` is empty).
    """
    def get(self, request, pu_id, stage_key):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first()
        if not stage:
            return JsonResponse({"error": "Stage not found"}, status=status.HTTP_404_NOT_FOUND)

        q = (request.query_params.get('q') or '').strip().lower()
        first_wc_key = _get_first_work_center_key(pu)
        is_first_wc = (stage.is_work_center and stage.stage_key == first_wc_key)

        if is_first_wc:
            # First operational unit: Master BoM procured components (exclude in-house outputs of downstream Work Centers)
            downstream_output_codes = set()
            for ds in PipelineStage.objects.filter(production_unit=pu).exclude(stage_key=stage.stage_key):
                out_code = str(ds.output_product_code or '').strip().upper()
                if out_code:
                    downstream_output_codes.add(out_code)
                for oi in (ds.output_items or []):
                    if isinstance(oi, dict):
                        oi_code = str(oi.get('item_code') or oi.get('code') or '').strip().upper()
                        if oi_code:
                            downstream_output_codes.add(oi_code)

            items = []
            master_qs = MasterBomComponent.objects.filter(
                models.Q(production_unit=pu) | models.Q(production_unit__isnull=True),
                is_active=True
            ).order_by('component_name', 'component_id')
            for mc in master_qs:
                if str(mc.component_id or '').strip().upper() in downstream_output_codes:
                    continue
                if q and q not in (mc.component_name or '').lower() and q not in (mc.component_id or '').lower() and q not in (mc.category or '').lower():
                    continue
                items.append({
                    "id": str(mc.id),
                    "item_code": mc.component_id,
                    "name": mc.component_name,
                    "category": mc.category or 'Component',
                    "unit": mc.unit or 'pcs',
                    "manufacturer": mc.supplier or '',
                    "description": mc.description or '',
                    "is_traceable": bool(mc.is_traceable),
                    "tracked_fields": None if mc.is_traceable else list(NON_TRACEABLE_TRACKED_FIELDS),
                    "source_type": "BOM",
                })
            return JsonResponse({
                "input_source": "BOM",
                "is_first_operational_unit": True,
                "can_work": _user_can_work_in_stage(request, pu_id, stage_key),
                "source_stages": [],
                "previous_stages": [],
                "items": items,
                "count": len(items),
            })

        # Intermediate / downstream operational unit: use configured source_stages
        source_stage_objs = _get_source_stage_objects(pu, stage)
        prev_keys = [s.stage_key for s in source_stage_objs]
        prev_name_map = {s.stage_key: s.name for s in source_stage_objs}
        actor_id, _ = _get_request_actor(request)
        can_work = _user_can_work_in_stage(request, pu_id, stage_key)

        # Consumed, dropped, in-progress WIP, and faulty/rejected components are excluded from downstream active input lists
        upstream_prods = StageFinishedProduct.objects.filter(
            production_unit=pu,
            stage_key__in=prev_keys,
            consumed_by_product_id__isnull=True,
        ).exclude(status__in=['CONSUMED', 'DROPPED', 'REJECTED', 'FAULTY', 'IN_PROGRESS']).exclude(
            inspection_status='FAULTY'
        ).order_by('-created_at') if prev_keys else StageFinishedProduct.objects.none()

        items = []
        for p in upstream_prods:
            if not _stage_allows_input_component(stage, p.stage_key, p.product_code):
                continue
            imm = p.immutable_fields if isinstance(p.immutable_fields, dict) else {}
            pvals = p.parameter_values if isinstance(p.parameter_values, dict) else {}
            is_traceable = bool(imm.get('is_traceable', True))
            qty_str = str(imm.get('Quantity') or imm.get('quantity') or pvals.get('quantity') or '1')
            if not is_traceable and _parse_qty(qty_str, default=0.0) <= 0:
                continue
            icid = imm.get('internal_component_id') or pvals.get('internal_component_id') or ''
            if q:
                haystack = f"{p.product_name} {p.product_code} {p.serial_number} {icid}".lower()
                if q not in haystack:
                    continue
            is_reserved = (p.status == 'RESERVED')
            reserved_for_this_stage = is_reserved and (
                not (p.reserved_for_stage or '').strip()
                or (p.reserved_for_stage or '').strip() == stage_key
            )
            reserved_by_me = can_work and reserved_for_this_stage and bool(actor_id) and (
                (p.reserved_by or '').strip().lower() == actor_id
                or (getattr(request, 'auth_mode', None) == 'dev-bypass' and getattr(request, 'current_user', None) is None)
            )
            items.append({
                "id": str(p.id),
                "item_code": p.product_code,
                "name": p.product_name,
                "uid": str(imm.get('uid') or p.serial_number or ''),
                "serial_number": p.serial_number,
                "internal_component_id": str(icid),
                "stage_key": p.stage_key,
                "stage_name": prev_name_map.get(p.stage_key, p.stage_key),
                "status": p.status,
                "inspection_status": p.inspection_status,
                "manufacturer": str(imm.get('Manufacturer') or imm.get('manufacturer') or pvals.get('manufacturer') or ''),
                "storage_location": str(imm.get('Storage Location') or imm.get('storage_location') or pvals.get('storage_location') or ''),
                "quantity": qty_str,
                "initial_quantity": str(imm.get('initial_quantity') or qty_str),
                "is_traceable": is_traceable,
                "immutable_fields": imm,
                "parameter_values": pvals,
                "created_by": p.created_by,
                "created_at": p.created_at.isoformat(),
                "reserved_by": p.reserved_by or '',
                "reserved_by_name": p.reserved_by_name or '',
                "reserved_for_stage": p.reserved_for_stage or '',
                "reserved_for_this_stage": reserved_for_this_stage,
                "reserved_at": p.reserved_at.isoformat() if p.reserved_at else None,
                "reserved_by_me": reserved_by_me,
                "can_reserve": can_work and (p.status == 'AVAILABLE'),
                "can_use": can_work and (p.status == 'AVAILABLE' or reserved_by_me),
                "source_type": "PREVIOUS_STAGE",
            })

        source_stage_meta = [{"stage_key": s.stage_key, "name": s.name} for s in source_stage_objs]
        return JsonResponse({
            "input_source": "PREVIOUS_STAGE",
            "is_first_operational_unit": False,
            "can_work": can_work,
            "source_stages": source_stage_meta,
            "previous_stages": source_stage_meta,
            "items": items,
            "count": len(items),
        })


class StageReserveComponentView(APIView):
    """POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/reserve/<product_id>
    Reserves an AVAILABLE finished product from one of `stage_key`'s source units
    and assigns it to the current user so they can consume it into their assembly.
    """
    def post(self, request, pu_id, stage_key, product_id):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return JsonResponse({"error": "Production unit or stage not found"}, status=status.HTTP_404_NOT_FOUND)

        source_keys = {s.stage_key for s in _get_source_stage_objects(pu, stage)}
        actor_id, actor_name = _get_request_actor(request)

        with transaction.atomic():
            comp = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, id=product_id
            ).first()
            if not comp:
                return JsonResponse({"error": "Component not found"}, status=status.HTTP_404_NOT_FOUND)
            if source_keys and comp.stage_key not in source_keys:
                return JsonResponse(
                    {"error": f"Component from unit '{comp.stage_key}' is not a valid source input for '{stage_key}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not _stage_allows_input_component(stage, comp.stage_key, comp.product_code):
                return JsonResponse(
                    {"error": f"Component '{comp.product_code}' from '{comp.stage_key}' is not configured as a consumed input for '{stage_key}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if comp.status == 'DROPPED':
                return JsonResponse(
                    {"error": "Component has been dropped and cannot be reserved."},
                    status=status.HTTP_409_CONFLICT,
                )
            if _is_product_faulty(comp):
                return JsonResponse(
                    {"error": "Faulty or rejected components cannot be reserved for downstream production."},
                    status=status.HTTP_409_CONFLICT,
                )
            if comp.status == 'CONSUMED':
                return JsonResponse(
                    {"error": "Component has already been consumed and removed from active inventory."},
                    status=status.HTTP_409_CONFLICT,
                )
            if comp.status == 'RESERVED' and (comp.reserved_by or '').strip().lower() != actor_id:
                return JsonResponse(
                    {"error": f"Component is already reserved by {comp.reserved_by_name or comp.reserved_by}."},
                    status=status.HTTP_409_CONFLICT,
                )
            comp.status = 'RESERVED'
            comp.reserved_by = actor_id
            comp.reserved_by_name = actor_name
            comp.reserved_for_stage = stage_key
            comp.reserved_at = timezone.now()
            comp.save(update_fields=['status', 'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at'])

        return JsonResponse({
            "message": f"Component '{comp.product_name}' ({comp.serial_number}) reserved for {actor_name}",
            "id": str(comp.id),
            "status": comp.status,
            "reserved_by": comp.reserved_by,
            "reserved_by_name": comp.reserved_by_name,
            "reserved_for_stage": comp.reserved_for_stage,
        })


class StageReleaseComponentView(APIView):
    """POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/release/<product_id>
    Releases a reserved component back to AVAILABLE (only by the reserving user or admin).
    """
    def post(self, request, pu_id, stage_key, product_id):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)
        actor_id, _ = _get_request_actor(request)
        is_dev_bypass = bool(getattr(request, 'auth_mode', None) == 'dev-bypass' and getattr(request, 'current_user', None) is None)

        with transaction.atomic():
            comp = StageFinishedProduct.objects.select_for_update().filter(
                production_unit_id=pu_id, id=product_id
            ).first()
            if not comp:
                return JsonResponse({"error": "Component not found"}, status=status.HTTP_404_NOT_FOUND)
            if comp.status == 'DROPPED':
                return JsonResponse({"error": "Dropped components cannot be released."}, status=status.HTTP_409_CONFLICT)
            if comp.status == 'CONSUMED':
                return JsonResponse({"error": "Consumed components cannot be released."}, status=status.HTTP_409_CONFLICT)
            if comp.status == 'RESERVED' and not is_dev_bypass and (comp.reserved_by or '').strip().lower() != actor_id:
                return JsonResponse(
                    {"error": f"Only {comp.reserved_by_name or comp.reserved_by} can release this reservation."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            comp.status = 'AVAILABLE'
            comp.reserved_by = ''
            comp.reserved_by_name = ''
            comp.reserved_for_stage = ''
            comp.reserved_at = None
            comp.save(update_fields=['status', 'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at'])

        return JsonResponse({
            "message": f"Reservation released for '{comp.product_name}' ({comp.serial_number})",
            "id": str(comp.id),
            "status": comp.status,
        })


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

        include_consumed = str(request.query_params.get('include_consumed', '')).lower() in ('true', '1', 'yes')
        if not include_consumed:
            prods = prods.exclude(status='CONSUMED')

        include_reserved = str(request.query_params.get('include_reserved', '')).lower() in ('true', '1', 'yes')
        if not include_reserved:
            prods = prods.exclude(status='RESERVED')

        include_dropped = str(request.query_params.get('include_dropped', '')).lower() in ('true', '1', 'yes')
        if not include_dropped:
            prods = prods.exclude(status='DROPPED')

        include_wip = str(request.query_params.get('include_wip', '')).lower() in ('true', '1', 'yes')
        if not include_wip:
            prods = prods.exclude(status='IN_PROGRESS')

        insp_status = request.query_params.get('inspection_status')
        if insp_status and insp_status != 'ALL':
            prods = prods.filter(inspection_status=insp_status)

        stage_obj = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        is_incoming = _is_incoming_inspection_stage(stage_obj, stage_key)
        bom_trace_map = {
            c.component_id.strip().upper(): bool(c.is_traceable)
            for c in MasterBomComponent.objects.filter(production_unit_id=pu_id)
            if c.component_id
        }

        res = []
        for p in prods:
            bom_list = p.bom_components if isinstance(p.bom_components, list) else []
            imm_obj = p.immutable_fields if isinstance(p.immutable_fields, dict) else {}
            if 'is_traceable' in imm_obj:
                is_tr = bool(imm_obj.get('is_traceable'))
            else:
                is_tr = bom_trace_map.get(str(p.product_code or '').strip().upper(), True)
            res.append({
                "id": str(p.id),
                "stage_key": p.stage_key,
                "uid": str(imm_obj.get('uid') or p.serial_number or '') if is_tr else '',
                "serial_number": p.serial_number,
                "product_code": p.product_code,
                "product_name": p.product_name,
                "status": p.status,
                "inspection_status": p.inspection_status,
                "is_faulty": _is_product_faulty(p),
                "defect_reason": p.defect_reason,
                "component_origin": p.component_origin,
                "is_traceable": is_tr,
                "immutable_fields": p.immutable_fields,
                "bom_components": bom_list,
                "bom_count": len(bom_list),
                "parameter_values": p.parameter_values or {},
                "reserved_by": p.reserved_by or '',
                "reserved_by_name": p.reserved_by_name or '',
                "reserved_for_stage": p.reserved_for_stage or '',
                "reserved_at": p.reserved_at.isoformat() if p.reserved_at else None,
                "created_by": p.created_by,
                "created_at": p.created_at.isoformat()
            })
        return JsonResponse({
            "products": res,
            "data": res,
            "can_work": _user_can_work_in_stage(request, pu_id, stage_key),
            "is_incoming_inspection": is_incoming,
        })

    def post(self, request, pu_id, stage_key):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first()
        stage_params = (stage.assigned_parameters or []) if stage else []
        stage_widgets = (stage.enabled_widgets if stage and isinstance(stage.enabled_widgets, dict) else {}) or {}
        autotag_enabled = stage_widgets.get('auto_tag_generator', {}).get('enabled', False) is not False
        needs_internal_id = autotag_enabled and (
            'internal_component_id' in stage_params
            or 'KIT' in (stage_key or '').upper()
            or (stage and 'kitting' in (stage.name or '').lower())
        )
        widget_prefix = _get_stage_autotag_prefix(stage, stage_key) if needs_internal_id else ''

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
            with transaction.atomic():
                for item in items:
                    prod_code = item.get('product_code', '')
                    prod_name = item.get('product_name', '')
                    imm = dict(item.get('immutable_fields') or {})
                    item_params = dict(item.get('parameter_values', request.data.get('parameter_values', {})) or {})
                    qty_raw = item.get('quantity') or imm.get('quantity', '1')
                    item_traceable = _resolve_component_is_traceable(pu, prod_code, item, imm)

                    if not item_traceable:
                        clean_imm, clean_params = _extract_non_traceable_values(imm, item_params, raw_qty=qty_raw)
                        batch_key = _generate_non_traceable_batch_key(prod_code, clean_params.get('batch_lot', ''))
                        p = StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=stage_key,
                            serial_number=batch_key,
                            product_code=prod_code,
                            product_name=prod_name,
                            status=item.get('status', request.data.get('status', 'AVAILABLE')),
                            inspection_status=item.get('inspection_status', request.data.get('inspection_status', 'OK')),
                            defect_reason=item.get('defect_reason', ''),
                            component_origin=item.get('component_origin', 'PROCURED'),
                            immutable_fields=clean_imm,
                            bom_components=item.get('bom_components', request.data.get('bom_components', [])),
                            parameter_values=clean_params,
                            created_by=user_name
                        )
                        created_list.append({
                            "id": str(p.id),
                            "serial_number": p.serial_number,
                            "product_code": p.product_code,
                            "is_traceable": False,
                            "internal_component_id": "",
                        })
                        continue

                    try:
                        qty_count = max(1, int(float(qty_raw)))
                    except (ValueError, TypeError):
                        qty_count = 1

                    unit_str = str(item.get('unit') or imm.get('unit') or 'pcs')
                    imm['unit'] = unit_str
                    serials_list = item.get('serial_numbers') or []
                    item_uid_prefix = str(item.get('uid_prefix') or request.data.get('uid_prefix') or '').strip()
                    batch_used_uids = set()

                    for u_idx in range(qty_count):
                        unit_imm = dict(imm)
                        gen_uid, used_uid_prefix, _, _ = _generate_server_timestamp_uid(
                            pu,
                            stage_key=stage_key,
                            prefix=item_uid_prefix,
                            prod_code=prod_code,
                            extra_used=batch_used_uids,
                        )
                        batch_used_uids.add(gen_uid)
                        unit_imm['uid'] = gen_uid
                        unit_imm['uid_prefix'] = used_uid_prefix

                        if needs_internal_id:
                            supplied_icid = str(unit_imm.get('internal_component_id') or '').strip()
                            if not supplied_icid:
                                icid = _generate_unique_internal_component_id(pu, stage, stage_key)
                            elif not supplied_icid.upper().startswith(widget_prefix):
                                icid = f"{widget_prefix}{supplied_icid}"
                            else:
                                icid = supplied_icid
                            unit_imm['internal_component_id'] = icid
                        else:
                            icid = None

                        if u_idx < len(serials_list) and str(serials_list[u_idx]).strip():
                            unit_sn = str(serials_list[u_idx]).strip()
                        elif item.get('serial_number') and qty_count == 1:
                            unit_sn = str(item.get('serial_number')).strip()
                        elif item.get('serial_number') and qty_count > 1:
                            unit_sn = f"{str(item.get('serial_number')).strip()}-{str(u_idx + 1).zfill(2)}"
                        elif icid and not item_uid_prefix:
                            unit_sn = icid
                        else:
                            unit_sn = gen_uid

                        while StageFinishedProduct.objects.filter(serial_number=unit_sn).exists():
                            unit_sn, _, _, _ = _generate_server_timestamp_uid(
                                pu, stage_key=stage_key, prefix=item_uid_prefix, prod_code=prod_code, extra_used=batch_used_uids
                            )
                            batch_used_uids.add(unit_sn)
                            unit_imm['uid'] = unit_sn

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
                        created_list.append({
                            "id": str(p.id),
                            "uid": unit_imm.get('uid', p.serial_number),
                            "serial_number": p.serial_number,
                            "product_code": p.product_code,
                            "internal_component_id": unit_imm.get('internal_component_id', ''),
                        })
            return JsonResponse({"message": f"Successfully recorded {len(created_list)} items", "products": created_list}, status=status.HTTP_201_CREATED)

        with transaction.atomic():
            prod_code = request.data.get('product_code', '')
            imm_fields = dict(request.data.get('immutable_fields') or {})
            param_values = dict(request.data.get('parameter_values') or {})
            item_traceable = _resolve_component_is_traceable(pu, prod_code, request.data, imm_fields)
            first_wc_key = _get_first_work_center_key(pu)
            is_downstream_stage = bool(first_wc_key and stage_key != first_wc_key)

            actor_id, _ = _get_request_actor(request)
            is_dev_bypass = bool(getattr(request, 'auth_mode', None) == 'dev-bypass' and getattr(request, 'current_user', None) is None)

            # Collect all upstream StageFinishedProduct IDs being consumed into this finished component
            raw_bom = list(request.data.get('bom_components') or [])
            bom_requested_qty = {}
            for bc in raw_bom:
                if isinstance(bc, dict) and bc.get('source_product_id'):
                    sid = str(bc['source_product_id']).strip()
                    if bc.get('consume_quantity') not in (None, ''):
                        bom_requested_qty[sid] = _parse_qty(bc.get('consume_quantity'), default=1.0)
                    elif bc.get('quantity_used') not in (None, ''):
                        bom_requested_qty[sid] = _parse_qty(bc.get('quantity_used'), default=1.0)

            consume_ids = []
            for rid in (request.data.get('reserved_product_ids') or []):
                s_rid = str(rid).strip()
                if s_rid and s_rid not in consume_ids:
                    consume_ids.append(s_rid)
            for bc in raw_bom:
                if isinstance(bc, dict) and bc.get('source_product_id'):
                    s_rid = str(bc['source_product_id']).strip()
                    if s_rid and s_rid not in consume_ids:
                        consume_ids.append(s_rid)
            if imm_fields.get('source_product_id'):
                s_rid = str(imm_fields['source_product_id']).strip()
                if s_rid and s_rid not in consume_ids:
                    consume_ids.append(s_rid)

            upstream_to_consume = []
            if consume_ids:
                for cid in consume_ids:
                    try:
                        c_uuid = uuid.UUID(cid)
                    except (ValueError, TypeError):
                        continue
                    up = StageFinishedProduct.objects.select_for_update().filter(
                        production_unit=pu, id=c_uuid
                    ).first()
                    if not up:
                        return JsonResponse(
                            {"error": f"Referenced input component '{cid}' was not found."},
                            status=status.HTTP_404_NOT_FOUND,
                        )
                    if up.status == 'DROPPED':
                        return JsonResponse(
                            {"error": f"Component '{up.product_name}' ({up.serial_number}) has been dropped and cannot be consumed."},
                            status=status.HTTP_409_CONFLICT,
                        )
                    if up.status == 'CONSUMED':
                        return JsonResponse(
                            {"error": f"Component '{up.product_name}' ({up.serial_number}) has already been consumed."},
                            status=status.HTTP_409_CONFLICT,
                        )
                    if up.status == 'RESERVED' and not is_dev_bypass and (up.reserved_by or '').strip().lower() != actor_id:
                        return JsonResponse(
                            {"error": f"Component '{up.product_name}' ({up.serial_number}) is reserved by {up.reserved_by_name or up.reserved_by}."},
                            status=status.HTTP_409_CONFLICT,
                        )
                    if stage and not _stage_allows_input_component(stage, up.stage_key, up.product_code):
                        return JsonResponse(
                            {"error": f"Component '{up.product_code}' from '{up.stage_key}' is not configured as a consumed input for '{stage_key}'."},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    upstream_to_consume.append(up)

            # Validate bulk consumable quantities before mutating anything
            bulk_consumption_plan = {}
            for up in upstream_to_consume:
                up_id_str = str(up.id)
                up_imm = up.immutable_fields if isinstance(up.immutable_fields, dict) else {}
                up_pvals = up.parameter_values if isinstance(up.parameter_values, dict) else {}
                up_is_traceable = bool(up_imm.get('is_traceable', True))
                if not up_is_traceable:
                    avail_qty = _parse_qty(up_imm.get('Quantity') or up_imm.get('quantity') or up_pvals.get('quantity'), default=1.0)
                    # Pass-through bulk lot move (e.g. PEN-01.01 -> PEN-01.02 -> PEN-01.03): move full/requested lot qty
                    is_bulk_passthrough = (
                        not item_traceable
                        and len(upstream_to_consume) == 1
                        and up_id_str not in bom_requested_qty
                    )
                    if is_bulk_passthrough:
                        req_use = _parse_qty(request.data.get('quantity') or imm_fields.get('quantity') or param_values.get('quantity'), default=avail_qty)
                    else:
                        req_use = bom_requested_qty.get(up_id_str, 1.0)
                    if req_use <= 0:
                        req_use = 1.0
                    if req_use > avail_qty + 1e-9:
                        return JsonResponse(
                            {"error": f"Requested quantity ({_format_qty(req_use)}) for bulk lot '{up.product_name}' ({up.serial_number}) exceeds available quantity ({_format_qty(avail_qty)})."},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    bulk_consumption_plan[up_id_str] = (avail_qty, req_use)

            # Evaluate current-stage submitted parameters for faultiness BEFORE merging upstream historical parameters
            current_stage_imm = dict(imm_fields)
            current_stage_params = dict(param_values)

            if not item_traceable:
                extra_keys = stage_params if (is_downstream_stage or upstream_to_consume) else None
                imm_fields, param_values = _extract_non_traceable_values(
                    imm_fields,
                    param_values,
                    raw_qty=request.data.get('quantity'),
                    extra_param_keys=extra_keys,
                )
                current_stage_imm = dict(imm_fields)
                current_stage_params = dict(param_values)
                icid = None
                sn = _generate_non_traceable_batch_key(prod_code, param_values.get('batch_lot', ''))
            else:
                if needs_internal_id:
                    supplied_icid = str(
                        imm_fields.get('internal_component_id')
                        or param_values.get('internal_component_id')
                        or request.data.get('internal_component_id')
                        or ''
                    ).strip()
                    if not supplied_icid:
                        icid = _generate_unique_internal_component_id(pu, stage, stage_key)
                    elif not supplied_icid.upper().startswith(widget_prefix):
                        icid = f"{widget_prefix}{supplied_icid}"
                    else:
                        icid = supplied_icid
                    imm_fields['internal_component_id'] = icid
                    param_values['internal_component_id'] = icid
                else:
                    icid = None

                raw_sn = str(request.data.get('serial_number') or '').strip()
                raw_uid_prefix = str(request.data.get('uid_prefix') or imm_fields.get('uid_prefix') or '').strip()
                # Preserve physical UID & serial number automatically on single-item pass-through transitions
                passthrough_sn = ''
                passthrough_uid = ''
                if (
                    len(upstream_to_consume) == 1
                    and str(upstream_to_consume[0].product_code or '').strip().upper() == str(prod_code or '').strip().upper()
                    and bool((upstream_to_consume[0].immutable_fields or {}).get('is_traceable', True))
                ):
                    up0_imm = upstream_to_consume[0].immutable_fields if isinstance(upstream_to_consume[0].immutable_fields, dict) else {}
                    passthrough_sn = str(upstream_to_consume[0].serial_number or '').strip()
                    passthrough_uid = str(up0_imm.get('uid') or passthrough_sn).strip()

                # Generate server-time UID whenever a traceable item is newly introduced (or explicit uid_prefix given)
                if passthrough_uid and not raw_uid_prefix:
                    uid_val = passthrough_uid
                    imm_fields['uid'] = uid_val
                else:
                    uid_val, used_uid_prefix, _, _ = _generate_server_timestamp_uid(
                        pu, stage_key=stage_key, prefix=raw_uid_prefix, prod_code=prod_code
                    )
                    imm_fields['uid'] = uid_val
                    imm_fields['uid_prefix'] = used_uid_prefix

                if raw_sn:
                    sn = raw_sn
                elif passthrough_sn and not needs_internal_id and not raw_uid_prefix:
                    sn = passthrough_sn
                elif raw_uid_prefix:
                    sn = uid_val
                elif icid:
                    sn = icid
                elif autotag_enabled and not is_downstream_stage and stage and (stage.enabled_widgets or {}).get('auto_tag_generator', {}).get('prefix'):
                    sn = _generate_unique_internal_component_id(pu, stage, stage_key)
                else:
                    sn = uid_val

                # Scope uniqueness to (production_unit, stage_key, serial_number) so physical pass-through
                # serial numbers remain unchanged across sequential stages (e.g. PEN-01.01 -> PEN-01.02 -> PEN-01.03).
                if StageFinishedProduct.objects.filter(production_unit=pu, stage_key=stage_key, serial_number=sn).exists():
                    if raw_sn and not imm_fields.get('source_serial_number'):
                        imm_fields['source_serial_number'] = raw_sn
                    base_candidate = f"{sn}-{stage_key}"
                    if not StageFinishedProduct.objects.filter(production_unit=pu, stage_key=stage_key, serial_number=base_candidate).exists():
                        sn = base_candidate
                    else:
                        sn, _, _, _ = _generate_server_timestamp_uid(pu, stage_key=stage_key, prefix=raw_uid_prefix or prod_code, prod_code=prod_code)
                        imm_fields['uid'] = sn

                # Aggregate upstream stage parameter history onto downstream & final product records
                if upstream_to_consume:
                    skip_carry_keys = {'internal_component_id', 'serial_number', 'quantity', 'po_number', 'batch_lot'}
                    carried_params = {}
                    for up in upstream_to_consume:
                        up_pvals = up.parameter_values if isinstance(up.parameter_values, dict) else {}
                        for pk, pv in up_pvals.items():
                            if pk in skip_carry_keys or pv in (None, ''):
                                continue
                            if isinstance(pv, dict) and 'value' in pv:
                                entry = dict(pv)
                                if not entry.get('source_serial'):
                                    entry['source_serial'] = up.serial_number
                            else:
                                entry = {
                                    'value': str(pv),
                                    'stage_key': up.stage_key,
                                    'source_serial': up.serial_number,
                                    'recorded_by': up.created_by or 'Operator',
                                    'recorded_at': up.created_at.isoformat() if up.created_at else '',
                                }
                            target_key = pk
                            if target_key in carried_params and carried_params[target_key].get('value') != entry.get('value'):
                                stage_candidate = f"{up.stage_key}.{pk}"
                                if (
                                    stage_candidate not in carried_params
                                    and carried_params[target_key].get('stage_key') != up.stage_key
                                ):
                                    target_key = stage_candidate
                                else:
                                    sn_part = (entry.get('source_serial') or up.serial_number or str(up.id)[:8]).strip()
                                    sn_candidate = f"{up.stage_key}.{sn_part}.{pk}"
                                    suffix = 2
                                    target_key = sn_candidate
                                    while target_key in carried_params and carried_params[target_key].get('value') != entry.get('value'):
                                        target_key = f"{sn_candidate}.{suffix}"
                                        suffix += 1
                            carried_params[target_key] = entry
                    # Current stage's own parameters always take precedence over carried-forward values
                    merged_params = dict(carried_params)
                    merged_params.update(param_values)
                    param_values = merged_params

            # Build canonical attached BoM list (merging any non-consumed Master BoM entries + consumed upstream items)
            attached_bom = []
            seen_source_ids = set()
            for up in upstream_to_consume:
                up_id_str = str(up.id)
                seen_source_ids.add(up_id_str)
                up_imm = up.immutable_fields if isinstance(up.immutable_fields, dict) else {}
                if up_id_str in bulk_consumption_plan:
                    used_qty_str = _format_qty(bulk_consumption_plan[up_id_str][1])
                else:
                    used_qty_str = str(up_imm.get('Quantity') or up_imm.get('quantity') or '1')
                attached_bom.append({
                    "source_product_id": up_id_str,
                    "item_code": up.product_code,
                    "component_name": up.product_name,
                    "name": up.product_name,
                    "uid": str(up_imm.get('uid') or up.serial_number or ''),
                    "serial_number": up.serial_number,
                    "allocated_serial_number": up.serial_number,
                    "internal_component_id": up_imm.get('internal_component_id', ''),
                    "source_stage_key": up.stage_key,
                    "source_type": "PREVIOUS_STAGE",
                    "quantity": used_qty_str,
                })
            for bc in raw_bom:
                if not isinstance(bc, dict):
                    continue
                sid = str(bc.get('source_product_id') or '').strip()
                if sid and sid in seen_source_ids:
                    continue
                attached_bom.append({
                    "source_product_id": sid or None,
                    "item_code": bc.get('item_code') or bc.get('code') or '',
                    "component_name": bc.get('component_name') or bc.get('name') or '',
                    "name": bc.get('name') or bc.get('component_name') or '',
                    "uid": bc.get('uid') or bc.get('serial_number') or bc.get('allocated_serial_number') or '',
                    "serial_number": bc.get('serial_number') or bc.get('allocated_serial_number') or '',
                    "allocated_serial_number": bc.get('allocated_serial_number') or bc.get('serial_number') or '',
                    "source_stage_key": bc.get('source_stage_key') or '',
                    "source_type": bc.get('source_type') or 'BOM',
                    "quantity": str(bc.get('quantity') or '1'),
                })

            req_status = request.data.get('status', 'AVAILABLE')
            req_insp_status = request.data.get('inspection_status', 'OK')
            req_defect_reason = request.data.get('defect_reason', '')

            if item_traceable or is_downstream_stage:
                derived_faulty, derived_reason = _derive_faulty_from_fields(current_stage_imm, current_stage_params)
                if derived_faulty:
                    req_insp_status = 'FAULTY'
                    if req_status in ('AVAILABLE', '', None):
                        req_status = 'REJECTED'
                    if not req_defect_reason:
                        req_defect_reason = derived_reason

            p = StageFinishedProduct.objects.create(
                production_unit=pu,
                stage_key=stage_key,
                serial_number=sn,
                product_code=request.data.get('product_code', ''),
                product_name=request.data.get('product_name', ''),
                status=req_status,
                inspection_status=req_insp_status,
                defect_reason=req_defect_reason,
                component_origin=request.data.get('component_origin', 'PROCURED'),
                immutable_fields=imm_fields,
                bom_components=attached_bom,
                parameter_values=param_values,
                created_by=user_name
            )
            link_pdf_attachments_to_product(pu, p, imm_fields, param_values)

            # Mark traceable upstream components as CONSUMED, and partially deduct untraced bulk lots
            now_ts = timezone.now()
            fully_consumed_count = 0
            for up in upstream_to_consume:
                up_id_str = str(up.id)
                if up_id_str in bulk_consumption_plan:
                    avail_qty, used_qty = bulk_consumption_plan[up_id_str]
                    remaining_qty = max(0.0, avail_qty - used_qty)
                    up_imm = dict(up.immutable_fields or {})
                    up_pvals = dict(up.parameter_values or {})
                    if not up_imm.get('initial_quantity'):
                        up_imm['initial_quantity'] = _format_qty(avail_qty)
                    consumptions = list(up_imm.get('consumptions') or [])
                    consumptions.append({
                        'product_id': str(p.id),
                        'serial_number': p.serial_number,
                        'stage_key': stage_key,
                        'quantity_used': _format_qty(used_qty),
                        'consumed_at': now_ts.isoformat(),
                        'consumed_by': user_name,
                    })
                    up_imm['consumptions'] = consumptions
                    rem_str = _format_qty(remaining_qty)
                    up_imm['quantity'] = rem_str
                    up_imm['Quantity'] = rem_str
                    up_pvals['quantity'] = rem_str
                    up.immutable_fields = up_imm
                    up.parameter_values = up_pvals
                    up.reserved_by = ''
                    up.reserved_by_name = ''
                    up.reserved_for_stage = ''
                    up.reserved_at = None
                    if remaining_qty > 1e-9:
                        up.status = 'AVAILABLE'
                        up.save(update_fields=[
                            'status', 'immutable_fields', 'parameter_values',
                            'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at',
                        ])
                        continue
                    # Exhausted bulk lot -> mark CONSUMED
                    up.status = 'CONSUMED'
                    up.consumed_by_product_id = p.id
                    up.consumed_in_stage = stage_key
                    up.consumed_at = now_ts
                    up.save(update_fields=[
                        'status', 'immutable_fields', 'parameter_values',
                        'consumed_by_product_id', 'consumed_in_stage', 'consumed_at',
                        'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at',
                    ])
                    fully_consumed_count += 1
                    continue

                up.status = 'CONSUMED'
                up.consumed_by_product_id = p.id
                up.consumed_in_stage = stage_key
                up.consumed_at = now_ts
                up.reserved_by = ''
                up.reserved_by_name = ''
                up.reserved_for_stage = ''
                up.reserved_at = None
                up.save(update_fields=[
                    'status', 'consumed_by_product_id', 'consumed_in_stage', 'consumed_at',
                    'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at',
                ])
                fully_consumed_count += 1

            _log_audit(
                user_name,
                'PRODUCT_CREATED',
                'StageFinishedProduct',
                p.id,
                production_unit_id=pu.id if pu else None,
                details={
                    'stage_key': stage_key,
                    'serial_number': p.serial_number,
                    'product_code': p.product_code,
                    'is_traceable': item_traceable,
                    'consumed_count': len(upstream_to_consume),
                },
            )

        return JsonResponse({
            "id": str(p.id),
            "uid": str(imm_fields.get('uid') or p.serial_number or ''),
            "serial_number": p.serial_number,
            "is_traceable": item_traceable,
            "internal_component_id": imm_fields.get('internal_component_id', ''),
            "consumed_count": len(upstream_to_consume),
            "fully_consumed_count": fully_consumed_count,
            "bom_count": len(attached_bom),
        }, status=status.HTTP_201_CREATED)

class FinishedProductDetailView(APIView):
    def get(self, request, pu_id, stage_key=None, product_id=None):
        query = StageFinishedProduct.objects.filter(production_unit_id=pu_id)
        p = None
        if product_id:
            try:
                p_uuid = uuid.UUID(str(product_id))
                p = query.filter(id=p_uuid).first()
            except (ValueError, TypeError):
                p = query.filter(serial_number=str(product_id)).order_by('-created_at').first()
        if not p and 'serial_number' in request.query_params:
            p = query.filter(serial_number=request.query_params['serial_number']).order_by('-created_at').first()
        if not p:
            return JsonResponse({"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND)

        imm_dict = p.immutable_fields if isinstance(p.immutable_fields, dict) else {}
        data = {
            "id": str(p.id),
            "production_unit_id": str(p.production_unit_id),
            "stage_key": p.stage_key,
            "uid": str(imm_dict.get('uid') or p.serial_number or ''),
            "serial_number": p.serial_number,
            "product_code": p.product_code,
            "product_name": p.product_name,
            "status": p.status,
            "inspection_status": p.inspection_status,
            "defect_reason": p.defect_reason,
            "component_origin": p.component_origin,
            "is_traceable": bool(imm_dict.get('is_traceable', True)),
            "immutable_fields": imm_dict,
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
        target_stage_key = stage_key or p.stage_key
        if not _user_can_work_in_stage(request, pu_id, target_stage_key):
            return _workstation_forbidden_response(request, pu_id, target_stage_key)
        if p.status == 'DROPPED':
            return JsonResponse(
                {"error": "Dropped components are immutable and cannot be modified."},
                status=status.HTTP_409_CONFLICT,
            )
        is_non_traceable = (p.immutable_fields or {}).get('is_traceable') is False
        if 'stage_key' in request.data:
            p.stage_key = request.data['stage_key']
        if 'serial_number' in request.data and not is_non_traceable:
            p.serial_number = request.data['serial_number']
        if 'properties' in request.data and isinstance(request.data['properties'], dict):
            stage_obj = PipelineStage.objects.filter(
                production_unit_id=pu_id,
                stage_key=stage_key or p.stage_key,
            ).first()
            mutable_keys = set(stage_obj.mutable_parameters or []) if stage_obj else set()
            assigned_keys = {str(ak).strip().lower() for ak in (stage_obj.assigned_parameters or [])} if stage_obj else set()
            existing_imm = dict(p.immutable_fields or {})
            for k, v in request.data['properties'].items():
                norm_k = k.strip().lower().replace(' ', '_')
                if is_non_traceable and norm_k not in ('batch_lot', 'batch_number', 'po_number', 'quantity'):
                    continue
                # Protect identity fields and enforce stage mutable_parameters when configured
                if norm_k in ('internal_component_id', 'serial_number', 'uid', 'uid_prefix') and existing_imm.get(k):
                    continue
                if mutable_keys and k not in mutable_keys and norm_k not in mutable_keys and k in existing_imm and existing_imm.get(k) not in ('', None):
                    continue
                existing_imm[k] = v
                if not is_non_traceable and (norm_k in ('physical_condition', 'test_status', 'inventory_status') or k.lower() in assigned_keys or norm_k in assigned_keys):
                    pvals = dict(p.parameter_values or {})
                    target_pkey = k if k.lower() in assigned_keys else norm_k
                    pvals[target_pkey] = v
                    p.parameter_values = pvals
            if is_non_traceable:
                merged_pv = dict(p.parameter_values or {})
                for k in ('batch_lot', 'batch_number', 'po_number', 'quantity'):
                    if k in existing_imm:
                        merged_pv[k] = existing_imm[k]
                existing_imm, p.parameter_values = _extract_non_traceable_values(existing_imm, merged_pv)
            p.immutable_fields = existing_imm
        if 'inspection_status' in request.data:
            p.inspection_status = request.data['inspection_status']
        if 'defect_reason' in request.data:
            p.defect_reason = request.data['defect_reason']
        if 'parameter_values' in request.data and isinstance(request.data['parameter_values'], dict):
            if is_non_traceable:
                merged_pv = dict(p.parameter_values or {})
                merged_pv.update(request.data['parameter_values'])
                p.immutable_fields, p.parameter_values = _extract_non_traceable_values(p.immutable_fields or {}, merged_pv)
            else:
                p.parameter_values.update(request.data['parameter_values'])
        if not is_non_traceable and 'inspection_status' not in request.data:
            derived_faulty, derived_reason = _derive_faulty_from_fields(p.immutable_fields, p.parameter_values)
            if derived_faulty:
                p.inspection_status = 'FAULTY'
                if p.status in ('AVAILABLE', 'PENDING_INSPECTION'):
                    p.status = 'REJECTED'
                if not p.defect_reason:
                    p.defect_reason = derived_reason
        p.save()
        pu_obj = ProductionUnit.objects.filter(id=pu_id).first()
        if pu_obj:
            link_pdf_attachments_to_product(pu_obj, p, p.immutable_fields, p.parameter_values)
        return JsonResponse({"id": str(p.id), "message": "Updated product"})

class FinishedProductBoMView(APIView):
    def get(self, request, pu_id, product_id):
        p = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=product_id).first()
        if not p:
            return JsonResponse({"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND)

        stage_name_map = {
            s.stage_key: s.name
            for s in PipelineStage.objects.filter(production_unit_id=pu_id)
        }
        bom_meta_map = {
            c.component_id.strip().upper(): c
            for c in MasterBomComponent.objects.filter(production_unit_id=pu_id)
            if c.component_id
        }
        param_meta_map = {
            tp.param_key: {
                "label": tp.name or tp.param_key.replace('_', ' ').title(),
                "unit": tp.unit or "",
                "data_type": tp.data_type or "TEXT",
            }
            for tp in TrackingParameter.objects.filter(production_unit_id=pu_id)
        }

        def _is_traceable_for(code, imm_dict, fallback=True):
            if isinstance(imm_dict, dict) and 'is_traceable' in imm_dict:
                return bool(imm_dict.get('is_traceable'))
            mc = bom_meta_map.get(str(code or '').strip().upper())
            if mc is not None:
                return bool(mc.is_traceable)
            return bool(fallback)

        def _extract_src_id(item_dict):
            if not isinstance(item_dict, dict):
                return ''
            return str(
                item_dict.get('source_product_id')
                or item_dict.get('product_id')
                or item_dict.get('id')
                or ''
            ).strip()

        def _fetch_product(pid_str):
            if not pid_str:
                return None
            try:
                return StageFinishedProduct.objects.filter(
                    production_unit_id=pu_id, id=uuid.UUID(pid_str)
                ).first()
            except (ValueError, TypeError):
                return None

        def _build_stage_history_entry(sp):
            pvals = sp.parameter_values if isinstance(sp.parameter_values, dict) else {}
            params_list = []
            for k, v in pvals.items():
                if v is None or str(v).strip() == '':
                    continue
                if isinstance(v, dict):
                    raw_val = v.get('value', '')
                    val_unit = v.get('unit', '')
                else:
                    raw_val = v
                    val_unit = ''
                if raw_val is None or str(raw_val).strip() == '':
                    continue
                meta = param_meta_map.get(k, {})
                params_list.append({
                    "key": k,
                    "label": meta.get("label") or k.replace('_', ' ').title(),
                    "unit": val_unit or meta.get("unit") or "",
                    "data_type": meta.get("data_type") or "TEXT",
                    "value": raw_val,
                })
            return {
                "product_id": str(sp.id),
                "stage_key": sp.stage_key,
                "stage_name": stage_name_map.get(sp.stage_key, sp.stage_key),
                "status": sp.status,
                "inspection_status": sp.inspection_status,
                "defect_reason": sp.defect_reason or "",
                "created_by": sp.created_by,
                "created_at": sp.created_at.isoformat() if sp.created_at else None,
                "parameter_values": pvals,
                "parameters": params_list,
                "pdf_attachments": extract_pdf_refs_from_dicts(sp.immutable_fields, sp.parameter_values),
            }

        def _walk_passthrough_chain(prod_obj):
            """Return chronological list [earliest, ..., prod_obj] of same-component pass-through records."""
            chain = [prod_obj]
            seen = {str(prod_obj.id)}
            curr = prod_obj
            curr_code_up = str(prod_obj.product_code or '').strip().upper()
            while True:
                raw_bom = curr.bom_components if isinstance(curr.bom_components, list) else []
                parent_prod = None
                if len(raw_bom) == 1 and isinstance(raw_bom[0], dict):
                    entry_code = str(
                        raw_bom[0].get('item_code')
                        or raw_bom[0].get('product_code')
                        or raw_bom[0].get('code')
                        or ''
                    ).strip().upper()
                    src_id = _extract_src_id(raw_bom[0])
                    if src_id and src_id not in seen and entry_code == curr_code_up:
                        cand = _fetch_product(src_id)
                        if cand and str(cand.product_code or '').strip().upper() == curr_code_up:
                            parent_prod = cand
                elif len(raw_bom) == 0:
                    imm = curr.immutable_fields if isinstance(curr.immutable_fields, dict) else {}
                    src_id = str(imm.get('source_product_id') or '').strip()
                    if src_id and src_id not in seen:
                        cand = _fetch_product(src_id)
                        if cand and str(cand.product_code or '').strip().upper() == curr_code_up:
                            parent_prod = cand
                if not parent_prod:
                    break
                seen.add(str(parent_prod.id))
                chain.append(parent_prod)
                curr = parent_prod
            chain.reverse()
            return chain

        def _collect_all_pdfs(prod_chain, nodes, stage_map):
            all_pdfs = []
            seen_ids = set()

            def _add_from_list(pdf_list, src_code, src_name, src_serial, src_stage_key):
                for att in (pdf_list or []):
                    aid = att.get('id')
                    if not aid or aid in seen_ids:
                        continue
                    seen_ids.add(aid)
                    all_pdfs.append({
                        "param_key": att.get('param_key', ''),
                        "id": aid,
                        "filename": att.get('filename', 'document.pdf'),
                        "ref": att.get('ref') or f"pdf:{aid}:{att.get('filename', 'document.pdf')}",
                        "source_product_code": src_code,
                        "source_product_name": src_name,
                        "source_serial": src_serial,
                        "source_stage_key": src_stage_key,
                        "source_stage_name": stage_map.get(src_stage_key, src_stage_key or ''),
                    })

            for sp in prod_chain:
                _add_from_list(
                    extract_pdf_refs_from_dicts(sp.immutable_fields, sp.parameter_values),
                    sp.product_code,
                    sp.product_name,
                    sp.serial_number,
                    sp.stage_key,
                )

            def _walk(node_list):
                for n in (node_list or []):
                    _add_from_list(
                        n.get('pdf_attachments', []),
                        n.get('item_code', ''),
                        n.get('component_name') or n.get('name') or '',
                        n.get('serial_number') or n.get('allocated_serial_number') or '',
                        n.get('source_stage_key', ''),
                    )
                    if n.get('children'):
                        _walk(n['children'])

            _walk(nodes)
            return all_pdfs

        def _expand_bom(prod_obj, visited):
            entries = []
            raw_list = prod_obj.bom_components if isinstance(prod_obj.bom_components, list) else []
            for item in raw_list:
                if not isinstance(item, dict):
                    continue
                src_id = _extract_src_id(item)
                src_stage = item.get('source_stage_key') or ''
                item_code = item.get('item_code') or item.get('product_code') or item.get('code') or ''
                fallback_tr = item.get('is_traceable') if 'is_traceable' in item else True
                is_tr = _is_traceable_for(item_code, {}, fallback=fallback_tr)
                entry = {
                    "source_product_id": src_id or None,
                    "item_code": item_code,
                    "component_name": item.get('component_name') or item.get('name') or item_code or '',
                    "name": item.get('name') or item.get('component_name') or item_code or '',
                    "is_traceable": is_tr,
                    "uid": (item.get('uid') or item.get('allocated_serial_number') or item.get('serial_number') or '') if is_tr else '',
                    "allocated_serial_number": item.get('allocated_serial_number') or item.get('serial_number') or '',
                    "serial_number": item.get('serial_number') or item.get('allocated_serial_number') or '',
                    "internal_component_id": item.get('internal_component_id') or '',
                    "source_stage_key": src_stage,
                    "source_stage_name": stage_name_map.get(src_stage, src_stage or 'Master BoM'),
                    "quantity": str(item.get('quantity') or '1'),
                    "status": "",
                    "inspection_status": "",
                    "parameter_values": {},
                    "immutable_fields": {},
                    "pdf_attachments": [],
                    "has_bom_explorer": False,
                    "sub_bom_count": 0,
                    "stage_history_count": 0,
                    "children": [],
                }
                if src_id and src_id not in visited:
                    child_prod = _fetch_product(src_id)
                    if child_prod:
                        visited.add(src_id)
                        child_imm = child_prod.immutable_fields if isinstance(child_prod.immutable_fields, dict) else {}
                        child_tr = _is_traceable_for(child_prod.product_code, child_imm, fallback=is_tr)
                        child_chain = _walk_passthrough_chain(child_prod)
                        origin_child = child_chain[0]
                        origin_raw_bom = origin_child.bom_components if isinstance(origin_child.bom_components, list) else []
                        entry["is_traceable"] = child_tr
                        entry["uid"] = str(child_imm.get('uid') or child_prod.serial_number or entry.get("uid") or '') if child_tr else ''
                        entry["status"] = child_prod.status
                        entry["inspection_status"] = child_prod.inspection_status
                        entry["created_by"] = child_prod.created_by
                        entry["created_at"] = child_prod.created_at.isoformat() if child_prod.created_at else None
                        entry["parameter_values"] = child_prod.parameter_values or {}
                        entry["immutable_fields"] = child_imm
                        entry["pdf_attachments"] = extract_pdf_refs_from_dicts(
                            child_imm, child_prod.parameter_values
                        )
                        entry["stage_history_count"] = len(child_chain)
                        entry["sub_bom_count"] = len(origin_raw_bom)
                        entry["has_bom_explorer"] = True
                        entry["children"] = _expand_bom(child_prod, set(visited))
                entries.append(entry)
            return entries

        passthrough_chain = _walk_passthrough_chain(p)
        stage_history = [_build_stage_history_entry(sp) for sp in passthrough_chain]
        origin_prod = passthrough_chain[0]

        expanded_bom = _expand_bom(p, {str(p.id)})
        direct_sub_components = (
            _expand_bom(origin_prod, {str(sp.id) for sp in passthrough_chain})
            if str(origin_prod.id) != str(p.id)
            else expanded_bom
        )
        all_pdf_attachments = _collect_all_pdfs(passthrough_chain, expanded_bom, stage_name_map)

        p_imm = p.immutable_fields if isinstance(p.immutable_fields, dict) else {}
        p_tr = _is_traceable_for(p.product_code, p_imm, fallback=True)
        product_data = {
            "id": str(p.id),
            "stage_key": p.stage_key,
            "stage_name": stage_name_map.get(p.stage_key, p.stage_key),
            "product_name": p.product_name,
            "product_code": p.product_code,
            "is_traceable": p_tr,
            "uid": str(p_imm.get('uid') or p.serial_number or '') if p_tr else '',
            "serial_number": p.serial_number,
            "status": p.status,
            "inspection_status": p.inspection_status,
            "defect_reason": p.defect_reason,
            "immutable_fields": p_imm,
            "parameter_values": p.parameter_values or {},
            "pdf_attachments": extract_pdf_refs_from_dicts(p_imm, p.parameter_values),
            "all_pdf_attachments": all_pdf_attachments,
            "created_by": p.created_by,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        return JsonResponse({
            "product": product_data,
            "stage_history": stage_history,
            "sub_components": direct_sub_components,
            "bom": expanded_bom,
            "bom_components": expanded_bom,
            "all_pdf_attachments": all_pdf_attachments,
        })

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
        from customization.views import _cascade_rename_parameter_key
        param = TrackingParameter.objects.filter(production_unit_id=pu_id, param_key=param_key).first()
        if not param:
            return JsonResponse({"error": "Parameter not found"}, status=status.HTTP_404_NOT_FOUND)
        old_key = param.param_key
        new_key = old_key
        if 'param_key' in request.data or 'property_key' in request.data:
            raw_new_key = request.data.get('param_key', request.data.get('property_key', ''))
            new_key = re.sub(r'\s+', '_', str(raw_new_key or '').strip().lower())
            if not new_key:
                return JsonResponse({"error": "param_key cannot be empty"}, status=status.HTTP_400_BAD_REQUEST)
            if len(new_key) > 64:
                return JsonResponse({"error": "param_key cannot exceed 64 characters"}, status=status.HTTP_400_BAD_REQUEST)
            if not re.match(r'^[a-z0-9_]+$', new_key):
                return JsonResponse({"error": "param_key must contain only lowercase letters, digits, and underscores"}, status=status.HTTP_400_BAD_REQUEST)
            if new_key != old_key and TrackingParameter.objects.filter(
                production_unit_id=pu_id, param_key=new_key, param_type=param.param_type
            ).exclude(id=param.id).exists():
                return JsonResponse({"error": f"Parameter key '{new_key}' already exists"}, status=status.HTTP_409_CONFLICT)

        if 'name' in request.data: param.name = request.data['name']
        if 'unit' in request.data: param.unit = request.data['unit']
        if 'data_type' in request.data: param.data_type = request.data['data_type']
        if 'default_value' in request.data: param.default_value = request.data['default_value']
        if 'is_critical' in request.data: param.is_critical = request.data['is_critical']
        if 'options' in request.data: param.options = request.data['options']
        with transaction.atomic():
            if new_key != old_key:
                param.param_key = new_key
            param.save()
            if new_key != old_key:
                _cascade_rename_parameter_key(param.production_unit, old_key, new_key)
        return JsonResponse({"param_key": param.param_key, "message": "Parameter updated"})

    def delete(self, request, pu_id, param_key):
        TrackingParameter.objects.filter(production_unit_id=pu_id, param_key=param_key).delete()
        return JsonResponse({"message": "Parameter deleted"})

class StageParametersView(APIView):
    def get(self, request, pu_id, stage_key):
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        if not stage:
            return JsonResponse({"error": "Stage not found"}, status=status.HTTP_404_NOT_FOUND)
        if stage.is_division:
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
        if stage.is_division:
            return JsonResponse({
                "error": "Divisions are containers that coordinate Work Centers and do not track parameter specifications."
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
                "is_traceable": bool(it.is_traceable),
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
                'is_traceable': _parse_bool_flag(request.data.get('is_traceable'), default=True),
                'is_active': True
            }
        )
        return JsonResponse({"item_code": comp.item_code, "name": comp.name, "is_traceable": comp.is_traceable, "created": created}, status=status.HTTP_201_CREATED)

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
        ).order_by('sequence_num', 'id')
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
                "parent_division_key": sa.parent_stage_key or build_key,
                "unit_category": WorkUnitCategory.WORK_CENTER,
                "is_work_center": True,
                "is_division": False,
                "is_subunit": True,
                "is_subassembly": True,
                "bom_inputs": sa.bom_inputs or [],
                "assigned_parameters": sa.assigned_parameters or [],
                "intermediate_statuses": sa.intermediate_statuses or ['PENDING', 'ASSEMBLING', 'ALIGNMENT', 'INSPECTION', 'COMPLETED'],
                "wip_count": wip_count
            })
        return JsonResponse({"work_centers": res, "subunits": res, "sub_assemblies": res, "data": res})

    def post(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)
        key = request.data.get('stage_key', '').strip().upper()
        if not key:
            key = f"BUILD_WC_{uuid.uuid4().hex[:6].upper()}"
        if not key.startswith('BUILD_'):
            key = f"BUILD_{key}"
        name = request.data.get('name', 'New Work Center')
        seq = request.data.get('sequence_num', 1)
        desc = request.data.get('description', '')
        out_name = request.data.get('output_product_name', '')
        out_code = request.data.get('output_product_code', '')
        bom_inputs = request.data.get('bom_inputs', [])
        assigned_params = request.data.get('assigned_parameters', [])

        top_build = PipelineStage.objects.filter(
            production_unit=pu, parent_stage_key='', is_subassembly=False
        ).filter(
            models.Q(assembly_type__in=['DIVISION', 'BUILD_UNIT']) | models.Q(stage_key='BUILD') | models.Q(stage_key__icontains='BUILD') | models.Q(name__icontains='Build') | models.Q(stage_key__in=['SUBASSEMBLY', 'MAIN_ASSEMBLY']) | models.Q(name__icontains='Assembly')
        ).first()
        build_key = top_build.stage_key if top_build else 'SUBASSEMBLY'
        parent_key = request.data.get('parent_division_key') or request.data.get('parent_stage_key') or build_key

        stage, created = PipelineStage.objects.update_or_create(
            production_unit=pu, stage_key=key,
            defaults={
                'name': name,
                'sequence_num': seq,
                'description': desc,
                'output_product_name': out_name,
                'output_product_code': out_code,
                'unit_category': WorkUnitCategory.WORK_CENTER,
                'assembly_type': WorkUnitCategory.WORK_CENTER,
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
            return JsonResponse({"error": "Work Center not found"}, status=status.HTTP_404_NOT_FOUND)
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
        return JsonResponse({"stage_key": stage.stage_key, "message": "Work Center updated"})

    def delete(self, request, pu_id, stage_key):
        PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).delete()
        return JsonResponse({"message": "Work Center deleted"})

# Standardized Division/Work Center views + legacy aliases
WorkCentersView = SubAssembliesView
WorkCenterDetailView = SubAssemblyDetailView
SubunitsView = WorkCentersView
SubunitDetailView = WorkCenterDetailView

class InspectProductView(APIView):
    def post(self, request, pu_id, product_id):
        p = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=product_id).first()
        if not p:
            return JsonResponse({"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND)
        if not _user_can_work_in_stage(request, pu_id, p.stage_key):
            return _workstation_forbidden_response(request, pu_id, p.stage_key)
        if p.status == 'DROPPED':
            return JsonResponse(
                {"error": "Dropped components cannot be inspected."},
                status=status.HTTP_409_CONFLICT,
            )

        serialized_units = request.data.get('serialized_units')
        recorded_by = request.data.get('recorded_by')
        if not recorded_by and getattr(request, 'current_user', None):
            recorded_by = getattr(request.current_user, 'full_name', '') or getattr(request.current_user, 'email', '')
        if not recorded_by:
            recorded_by = 'QA Inspector'
        now_iso = timezone.now().isoformat()

        is_legacy_flow = p.stage_key in ('RECEIVE', 'VERIFY', 'VERIFY_STORE', 'INSPECT')

        # 1. Traceable item: expanded to individual rows per unit
        insp_stage_key = p.stage_key if (not is_legacy_flow or p.stage_key in ['INSPECT', 'VERIFY', 'VERIFY_STORE']) else 'VERIFY'
        if serialized_units and isinstance(serialized_units, list) and len(serialized_units) > 0:
            created_units = []
            for u in serialized_units:
                sn = u.get('serial_number') or f"SN-{uuid.uuid4().hex[:8].upper()}"
                u_verdict = (u.get('inspection_status') or u.get('verdict') or 'OK').upper()
                u_defect = u.get('defect_reason', '') if u_verdict == 'FAULTY' else ''
                if is_legacy_flow:
                    u_stage = 'SCAN' if u_verdict == 'OK' else 'VERIFY'
                else:
                    u_stage = p.stage_key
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

                # When inspecting a single already-serialized unit in-place on a non-legacy stage (e.g. ITP-01.01)
                if not is_legacy_flow and len(serialized_units) == 1 and sn == p.serial_number:
                    p.status = u_status
                    p.inspection_status = u_verdict
                    p.defect_reason = u_defect
                    p.immutable_fields = merged_props
                    if u_params:
                        existing_params = dict(p.parameter_values or {})
                        existing_params.update(u_params)
                        p.parameter_values = existing_params
                    p.created_by = recorded_by
                    p.save()
                    return JsonResponse({
                        "message": "Unit inspection recorded successfully",
                        "units": [{
                            "id": str(p.id),
                            "serial_number": p.serial_number,
                            "stage_key": p.stage_key,
                            "status": u_verdict,
                        }],
                    })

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
            if is_legacy_flow:
                p.stage_key = 'VERIFY'
        else:
            p.status = 'AVAILABLE'
            if is_legacy_flow:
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


class DropFaultyProductView(APIView):
    """POST /api/v1/auth/production-units/<pu_id>/products/<product_id>/drop
    or POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/products/<product_id>/drop
    Drops a faulty component in Incoming Inspection so it is removed from active inspection
    and barred from downstream consumption, while preserving full traceability & audit trail.
    Restricted strictly to assigned workstation users (admins cannot perform workstation actions).
    """
    def post(self, request, pu_id, product_id, stage_key=None):
        with transaction.atomic():
            p = StageFinishedProduct.objects.select_for_update().filter(
                production_unit_id=pu_id, id=product_id
            ).first()
            if not p:
                return JsonResponse({"error": "Component not found"}, status=status.HTTP_404_NOT_FOUND)

            effective_stage_key = stage_key or p.stage_key
            if not _user_can_work_in_stage(request, pu_id, effective_stage_key):
                return _workstation_forbidden_response(request, pu_id, effective_stage_key)

            stage_obj = PipelineStage.objects.filter(
                production_unit_id=pu_id, stage_key=p.stage_key
            ).first()
            req_stage_obj = (
                PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
                if stage_key and stage_key != p.stage_key
                else stage_obj
            )
            if not (
                _is_incoming_inspection_stage(stage_obj, p.stage_key)
                or _is_incoming_inspection_stage(req_stage_obj, effective_stage_key)
            ):
                return JsonResponse(
                    {"error": f"Dropping faulty components is only permitted in Incoming Inspection or QA Testing stages (not '{p.stage_key}')."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if p.status == 'DROPPED':
                return JsonResponse(
                    {"error": "This faulty component has already been dropped."},
                    status=status.HTTP_409_CONFLICT,
                )
            if p.status == 'CONSUMED':
                return JsonResponse(
                    {"error": "Consumed components cannot be dropped."},
                    status=status.HTTP_409_CONFLICT,
                )
            if not _is_product_faulty(p):
                return JsonResponse(
                    {"error": "Only faulty or rejected components can be dropped."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            actor_id, actor_name = _get_request_actor(request)
            drop_reason = str(request.data.get('drop_reason') or request.data.get('reason') or '').strip()
            now_iso = timezone.now().isoformat()

            imm = dict(p.immutable_fields or {})
            imm['dropped_by'] = actor_name
            imm['dropped_by_id'] = actor_id
            imm['dropped_at'] = now_iso
            if drop_reason:
                imm['drop_reason'] = drop_reason

            p.status = 'DROPPED'
            p.inspection_status = 'FAULTY'
            if drop_reason and not p.defect_reason:
                p.defect_reason = drop_reason
            p.immutable_fields = imm
            p.reserved_by = ''
            p.reserved_by_name = ''
            p.reserved_for_stage = ''
            p.reserved_at = None
            p.save(update_fields=[
                'status', 'inspection_status', 'defect_reason', 'immutable_fields',
                'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at',
            ])

            _log_audit(
                actor_id or actor_name,
                'PRODUCT_DROPPED',
                'StageFinishedProduct',
                p.id,
                production_unit_id=p.production_unit_id,
                details={
                    'stage_key': p.stage_key,
                    'serial_number': p.serial_number,
                    'product_code': p.product_code,
                    'product_name': p.product_name,
                    'defect_reason': p.defect_reason,
                    'drop_reason': drop_reason,
                    'dropped_by': actor_name,
                },
            )

        stage_role_str = (stage_obj.resolve_stage_role() if stage_obj else '')
        drop_context = "QA testing" if stage_role_str == StageRole.TEST else "incoming inspection"
        return JsonResponse({
            "message": f"Faulty component '{p.product_name}' ({p.serial_number}) dropped from {drop_context}.",
            "id": str(p.id),
            "serial_number": p.serial_number,
            "stage_key": p.stage_key,
            "status": p.status,
            "inspection_status": p.inspection_status,
            "dropped_by": actor_name,
            "dropped_at": now_iso,
            "drop_reason": drop_reason,
        })


class RecordStageParametersView(APIView):
    def post(self, request, pu_id, stage_key):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)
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


class PublicContactInquiryView(APIView):
    """Public endpoint allowing prospective users on the About page to request more information."""
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        full_name = str(request.data.get('full_name') or '').strip()
        email = str(request.data.get('email') or '').strip().lower()
        organization = str(request.data.get('organization') or '').strip()
        phone = str(request.data.get('phone') or '').strip()
        interest = str(request.data.get('interest') or 'Product Overview').strip()
        message = str(request.data.get('message') or '').strip()

        if not full_name:
            return JsonResponse({"success": False, "error": "Full name is required."}, status=status.HTTP_400_BAD_REQUEST)
        if not email or '@' not in email or '.' not in email.split('@')[-1]:
            return JsonResponse({"success": False, "error": "A valid email address is required."}, status=status.HTTP_400_BAD_REQUEST)
        if not organization:
            return JsonResponse({"success": False, "error": "Organization or company name is required."}, status=status.HTTP_400_BAD_REQUEST)
        if not message or len(message) < 5:
            return JsonResponse({"success": False, "error": "Please include a short message describing your inquiry."}, status=status.HTTP_400_BAD_REQUEST)

        inquiry = ContactInquiry.objects.create(
            full_name=full_name[:160],
            email=email[:255],
            organization=organization[:200],
            phone=phone[:64],
            interest=interest[:120] or 'Product Overview',
            message=message[:4000],
        )
        _log_audit(
            actor=email[:255],
            action='CONTACT_INQUIRY_SUBMITTED',
            entity_type='ContactInquiry',
            entity_id=str(inquiry.id),
            details={"organization": inquiry.organization, "interest": inquiry.interest},
        )
        return JsonResponse({
            "success": True,
            "id": str(inquiry.id),
            "message": "Thank you for reaching out. Our team has received your inquiry and will respond shortly.",
        }, status=status.HTTP_201_CREATED)


def _authorize_stage_instructions_access(request, pu_id, stage_key):
    """Return (stage, error_response) enforcing admin or authorized-workstation + widget-enabled access."""
    from customization.instructions_pdf import is_instructions_pdf_widget_enabled

    stage = PipelineStage.objects.select_related('production_unit').filter(
        production_unit_id=pu_id, stage_key=stage_key
    ).first()
    if not stage:
        return None, JsonResponse({"success": False, "error": "Unit not found"}, status=status.HTTP_404_NOT_FOUND)
    if stage.is_division:
        return None, JsonResponse(
            {"success": False, "error": "Divisions do not hold PDF instructions."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    django_req = getattr(request, '_request', request)
    is_admin = bool(getattr(django_req, 'is_server_admin', False))
    if not is_admin:
        user = getattr(django_req, 'current_user', None)
        if user:
            is_admin = UserRole.objects.filter(
                user=user,
                production_unit_id=pu_id,
                role__in=['PU_ADMIN', 'SERVER_ADMIN', 'SERVER_SUPER_ADMIN'],
            ).exists()

    if not is_admin:
        if not _user_can_work_in_stage(request, pu_id, stage.stage_key):
            return None, JsonResponse(
                {"success": False, "error": "You are not authorized to view instructions for this unit."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not is_instructions_pdf_widget_enabled(stage):
            return None, JsonResponse(
                {"success": False, "error": "Instructions PDF widget is not enabled for this unit."},
                status=status.HTTP_403_FORBIDDEN,
            )

    return stage, None


class StageInstructionsPdfByKeyView(APIView):
    """GET /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/instructions-pdf"""

    def get(self, request, pu_id, stage_key):
        from django.http import FileResponse
        from customization.instructions_pdf import resolve_stage_pdf_abspath

        stage, err = _authorize_stage_instructions_access(request, pu_id, stage_key)
        if err:
            return err

        pdf_path = resolve_stage_pdf_abspath(stage)
        if not pdf_path or not pdf_path.is_file():
            return JsonResponse(
                {"success": False, "error": "No instructions PDF uploaded for this unit."},
                status=status.HTTP_404_NOT_FOUND,
            )

        resp = FileResponse(open(pdf_path, 'rb'), content_type='application/pdf')
        filename = stage.instructions_pdf_name or f"{stage.stage_key}_instructions.pdf"
        resp['Content-Disposition'] = f'inline; filename="{filename}"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-store'
        return resp


class StageInstructionsSlidesMetaView(APIView):
    """GET /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/instructions-pdf/slides"""

    def get(self, request, pu_id, stage_key):
        from customization.instructions_pdf import (
            build_instructions_pdf_widget_meta,
            ensure_stage_pdf_slides,
            has_stage_instructions_pdf,
        )

        stage, err = _authorize_stage_instructions_access(request, pu_id, stage_key)
        if err:
            return err
        if not has_stage_instructions_pdf(stage):
            return JsonResponse(
                {"success": False, "error": "No instructions PDF uploaded for this unit."},
                status=status.HTTP_404_NOT_FOUND,
            )

        slides = ensure_stage_pdf_slides(stage)
        meta = build_instructions_pdf_widget_meta(stage)
        base_url = f"/api/v1/auth/production-units/{stage.production_unit_id}/stages/{stage.stage_key}/instructions-pdf"
        return JsonResponse({
            "success": True,
            "data": {
                "pu_id": str(stage.production_unit_id),
                "pu_name": stage.production_unit.name if stage.production_unit else "",
                "pu_code": stage.production_unit.code if stage.production_unit else "",
                "stage_id": str(stage.id),
                "stage_key": stage.stage_key,
                "stage_name": stage.name,
                "title": meta["title"],
                "filename": meta["filename"],
                "size_bytes": meta["size_bytes"],
                "uploaded_at": meta["uploaded_at"],
                "uploaded_by": meta["uploaded_by"],
                "slide_count": len(slides),
                "pdf_url": base_url,
                "slide_urls": [f"{base_url}/slides/{idx}" for idx in range(1, len(slides) + 1)],
            },
        })


class StageInstructionsSlideImageView(APIView):
    """GET /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/instructions-pdf/slides/<slide_num>"""

    def get(self, request, pu_id, stage_key, slide_num):
        from django.http import FileResponse
        from customization.instructions_pdf import ensure_stage_pdf_slides

        stage, err = _authorize_stage_instructions_access(request, pu_id, stage_key)
        if err:
            return err

        slides = ensure_stage_pdf_slides(stage)
        if not slides or slide_num < 1 or slide_num > len(slides):
            return JsonResponse(
                {"success": False, "error": f"Slide {slide_num} not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        resp = FileResponse(open(slides[slide_num - 1], 'rb'), content_type='image/png')
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-store'
        return resp


class StageBomLotCsvImportView(APIView):
    """POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/import-bom-lot-csv

    Allows an assigned workstation operator on a BoM-receiving operational unit to upload
    a CSV file to record or update received BoM lots. Every row is strictly verified against
    the stored Master BoM component definition (component_id, component_name, is_traceable,
    category, unit, supplier, description) and PU parameter types before any DB write occurs.
    """
    from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, pu_id, stage_key):
        from customization.csv_import import read_uploaded_csv, validate_bom_lot_received_csv

        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"success": False, "error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)

        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first()
        if not stage:
            return JsonResponse({"success": False, "error": "Stage not found"}, status=status.HTTP_404_NOT_FOUND)
        if stage.is_division:
            return JsonResponse(
                {"success": False, "error": "Divisions cannot receive BoM lots directly. Open a Work Center."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        first_wc_key = _get_first_work_center_key(pu)
        is_intake_stage = (stage.stage_key == first_wc_key) or (stage.resolve_stage_role() == StageRole.INTAKE)
        if not is_intake_stage:
            return JsonResponse(
                {
                    "success": False,
                    "error": f"BoM lot CSV upload is only permitted on the incoming/receiving Work Center (expected '{first_wc_key}').",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        headers, rows, parse_err = read_uploaded_csv(request)
        if parse_err:
            return JsonResponse(
                {"success": False, "error": parse_err, "errors": [{"row": 1, "field": "file", "error": parse_err}]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        validated, errors = validate_bom_lot_received_csv(headers, rows, pu, stage)
        if errors:
            return JsonResponse(
                {
                    "success": False,
                    "error": f"BoM verification failed with {len(errors)} mismatch/error(s). No received lots were created or updated.",
                    "errors": errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        user_name = ''
        if getattr(request, 'current_user', None):
            user_name = getattr(request.current_user, 'full_name', '') or getattr(request.current_user, 'email', '')
        if not user_name:
            user_name = 'Operator'

        stage_params = stage.assigned_parameters or []
        stage_widgets = (stage.enabled_widgets if isinstance(stage.enabled_widgets, dict) else {}) or {}
        autotag_enabled = stage_widgets.get('auto_tag_generator', {}).get('enabled', False) is not False
        needs_internal_id = autotag_enabled and ('internal_component_id' in stage_params)
        widget_prefix = _get_stage_autotag_prefix(stage, stage_key) if needs_internal_id else ''

        created_count = 0
        updated_count = 0
        results = []

        with transaction.atomic():
            for entry in validated:
                bom_comp = entry["bom_component"]
                prod_code = bom_comp.component_id
                prod_name = bom_comp.component_name
                po_number = entry["po_number"]
                batch_lot = entry["batch_lot"]
                qty_val = entry["quantity"]
                qty_str = str(int(qty_val)) if float(qty_val).is_integer() else str(qty_val)
                insp_status = entry["inspection_status"]
                defect_reason = entry["defect_reason"]

                if not bom_comp.is_traceable:
                    # Find existing received untraced lot matching (product_code, batch_lot, po_number) to update
                    existing_lot = None
                    for cand in StageFinishedProduct.objects.filter(
                        production_unit=pu, stage_key=stage_key, product_code=prod_code
                    ):
                        pvals = cand.parameter_values if isinstance(cand.parameter_values, dict) else {}
                        imms = cand.immutable_fields if isinstance(cand.immutable_fields, dict) else {}
                        cand_lot = str(pvals.get('batch_lot') or imms.get('batch_lot') or '').strip()
                        cand_po = str(pvals.get('po_number') or imms.get('po_number') or '').strip()
                        if cand_lot.lower() == batch_lot.lower() and cand_po.lower() == po_number.lower():
                            existing_lot = cand
                            break

                    clean_imm, clean_params = _extract_non_traceable_values(
                        {'batch_lot': batch_lot, 'po_number': po_number, 'quantity': qty_str},
                        {'batch_lot': batch_lot, 'po_number': po_number, 'quantity': qty_str},
                        raw_qty=qty_str,
                    )

                    if existing_lot:
                        existing_lot.immutable_fields = clean_imm
                        existing_lot.parameter_values = clean_params
                        existing_lot.inspection_status = insp_status
                        existing_lot.defect_reason = defect_reason
                        existing_lot.save()
                        updated_count += 1
                        results.append({
                            "id": str(existing_lot.id),
                            "action": "updated",
                            "serial_number": existing_lot.serial_number,
                            "product_code": prod_code,
                            "is_traceable": False,
                            "quantity": qty_str,
                        })
                    else:
                        batch_key = _generate_non_traceable_batch_key(prod_code, batch_lot)
                        p = StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=stage_key,
                            serial_number=batch_key,
                            product_code=prod_code,
                            product_name=prod_name,
                            status='AVAILABLE',
                            inspection_status=insp_status,
                            defect_reason=defect_reason,
                            component_origin='PROCURED',
                            immutable_fields=clean_imm,
                            bom_components=[],
                            parameter_values=clean_params,
                            created_by=user_name,
                        )
                        created_count += 1
                        results.append({
                            "id": str(p.id),
                            "action": "created",
                            "serial_number": p.serial_number,
                            "product_code": prod_code,
                            "is_traceable": False,
                            "quantity": qty_str,
                        })
                    continue

                # Traced component: 1 record per unit (update existing SN in this stage or create new)
                qty_int = max(1, int(qty_val))
                serials_list = entry["serials"]
                base_params = {
                    "po_number": po_number,
                    "batch_lot": batch_lot,
                    "quantity": "1",
                    "physical_condition": entry["physical_condition"],
                    "manufacturer": entry["manufacturer"],
                }
                if entry["coc_received"]:
                    base_params["coc_received"] = entry["coc_received"]
                for k, v in entry["extra_params"].items():
                    base_params[k] = v

                for u_idx in range(qty_int):
                    supplied_sn = serials_list[u_idx] if u_idx < len(serials_list) else ''
                    existing_sn_prod = (
                        StageFinishedProduct.objects.filter(
                            production_unit=pu,
                            stage_key=stage_key,
                            product_code=prod_code,
                            serial_number=supplied_sn,
                        ).first()
                        if supplied_sn
                        else None
                    )

                    unit_params = dict(base_params)
                    unit_imm = {
                        "po_number": po_number,
                        "batch_lot": batch_lot,
                        "manufacturer": entry["manufacturer"],
                        "unit": bom_comp.unit or "PCS",
                        "quantity": "1",
                        "Quantity": "1",
                        "is_traceable": True,
                        "physical_condition": entry["physical_condition"],
                    }
                    if entry["coc_received"]:
                        unit_imm["coc_received"] = entry["coc_received"]

                    if existing_sn_prod:
                        merged_imm = dict(existing_sn_prod.immutable_fields or {})
                        merged_imm.update(unit_imm)
                        merged_params = dict(existing_sn_prod.parameter_values or {})
                        merged_params.update(unit_params)
                        merged_params["serial_number"] = existing_sn_prod.serial_number
                        existing_sn_prod.immutable_fields = merged_imm
                        existing_sn_prod.parameter_values = merged_params
                        existing_sn_prod.inspection_status = insp_status
                        existing_sn_prod.defect_reason = defect_reason
                        existing_sn_prod.save()
                        updated_count += 1
                        results.append({
                            "id": str(existing_sn_prod.id),
                            "action": "updated",
                            "serial_number": existing_sn_prod.serial_number,
                            "product_code": prod_code,
                            "is_traceable": True,
                        })
                    else:
                        icid = ''
                        if needs_internal_id:
                            supplied_icid = entry["internal_component_id"] if qty_int == 1 else ''
                            if not supplied_icid:
                                icid = _generate_unique_internal_component_id(pu, stage, stage_key)
                            elif widget_prefix and not supplied_icid.upper().startswith(widget_prefix):
                                icid = f"{widget_prefix}{supplied_icid}"
                            else:
                                icid = supplied_icid
                            unit_imm["internal_component_id"] = icid
                            unit_params["internal_component_id"] = icid

                        if supplied_sn:
                            unit_sn = supplied_sn
                        elif icid:
                            unit_sn = icid
                        elif autotag_enabled:
                            unit_sn = _generate_unique_internal_component_id(pu, stage, stage_key)
                        else:
                            unit_sn = f"SN-{prod_code}-{uuid.uuid4().hex[:6].upper()}"

                        while StageFinishedProduct.objects.filter(serial_number=unit_sn).exists():
                            unit_sn = (
                                _generate_unique_internal_component_id(pu, stage, stage_key)
                                if needs_internal_id
                                else f"SN-{prod_code}-{uuid.uuid4().hex[:6].upper()}"
                            )

                        unit_params["serial_number"] = unit_sn
                        p = StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=stage_key,
                            serial_number=unit_sn,
                            product_code=prod_code,
                            product_name=prod_name,
                            status='AVAILABLE',
                            inspection_status=insp_status,
                            defect_reason=defect_reason,
                            component_origin='PROCURED',
                            immutable_fields=unit_imm,
                            bom_components=[],
                            parameter_values=unit_params,
                            created_by=user_name,
                        )
                        created_count += 1
                        results.append({
                            "id": str(p.id),
                            "action": "created",
                            "serial_number": p.serial_number,
                            "product_code": prod_code,
                            "is_traceable": True,
                            "internal_component_id": icid,
                        })

        return JsonResponse(
            {
                "success": True,
                "message": f"Verified and processed {len(validated)} CSV row(s): {created_count} created, {updated_count} updated.",
                "created_count": created_count,
                "updated_count": updated_count,
                "total_rows": len(validated),
                "products": results,
            },
            status=status.HTTP_201_CREATED if created_count > 0 else status.HTTP_200_OK,
        )


class StageParameterPdfUploadView(APIView):
    """POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/parameter-pdfs

    Allows an assigned workstation operator to upload a PDF document to attach to a
    PDF-type Recorded Parameter on a component in this Work Center.
    """
    from rest_framework.parsers import MultiPartParser, FormParser
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pu_id, stage_key):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"success": False, "error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)

        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first()
        if not stage:
            return JsonResponse({"success": False, "error": "Work Center not found"}, status=status.HTTP_404_NOT_FOUND)
        if stage.is_division:
            return JsonResponse(
                {"success": False, "error": "Divisions cannot hold component parameter attachments. Open a Work Center."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        uploaded_file = request.FILES.get('file') or request.FILES.get('pdf')
        param_key = (request.data.get('param_key') or '').strip()
        product_id = (request.data.get('product_id') or '').strip()

        product = None
        if product_id:
            try:
                product = StageFinishedProduct.objects.filter(
                    production_unit=pu, id=uuid.UUID(product_id)
                ).first()
            except (ValueError, TypeError):
                product = None

        user = getattr(request, 'current_user', None)
        actor = (getattr(user, 'full_name', '') or getattr(user, 'email', '') or 'Operator') if user else 'Operator'

        try:
            att = save_component_parameter_pdf(
                pu=pu,
                stage_key=stage_key,
                param_key=param_key,
                uploaded_file=uploaded_file,
                actor=actor,
                product=product,
            )
        except ValueError as exc:
            return JsonResponse({"success": False, "error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        _log_audit(
            actor=actor,
            action='COMPONENT_PARAMETER_PDF_UPLOADED',
            entity_type='ComponentPdfAttachment',
            entity_id=str(att.id),
            production_unit_id=pu.id,
            details={
                "stage_key": stage_key,
                "param_key": att.param_key,
                "filename": att.filename,
                "size_bytes": att.size_bytes,
                "product_id": str(product.id) if product else None,
            },
        )
        data = serialize_component_pdf_attachment(att)
        return JsonResponse({"success": True, "attachment": data, "data": data}, status=status.HTTP_201_CREATED)


class ComponentParameterPdfDownloadView(APIView):
    """GET /api/v1/auth/production-units/<pu_id>/parameter-pdfs/<attachment_id>

    Streams a stored component PDF attachment inline (or as download when ?download=1)
    to any authenticated user authorized for this Production Unit.
    """

    def get(self, request, pu_id, attachment_id):
        from django.http import FileResponse

        if not _user_can_view_pu(request, pu_id):
            return JsonResponse(
                {"success": False, "error": "You are not authorized to access attachments for this Production Unit."},
                status=status.HTTP_403_FORBIDDEN,
            )

        att = ComponentPdfAttachment.objects.filter(
            production_unit_id=pu_id, id=attachment_id
        ).first()
        if not att:
            return JsonResponse({"success": False, "error": "PDF attachment not found."}, status=status.HTTP_404_NOT_FOUND)

        pdf_path = resolve_component_pdf_abspath(att)
        if not pdf_path or not pdf_path.is_file():
            return JsonResponse({"success": False, "error": "PDF file is missing on disk."}, status=status.HTTP_404_NOT_FOUND)

        disposition = 'attachment' if str(request.query_params.get('download', '')).lower() in ('1', 'true', 'yes') else 'inline'
        resp = FileResponse(open(pdf_path, 'rb'), content_type='application/pdf')
        resp['Content-Disposition'] = f'{disposition}; filename="{att.filename}"'
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-store'
        return resp


class StageReplaceInputComponentView(APIView):
    """POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/replace-input/<product_id>

    Atomically returns a reserved/selected upstream input component to its originating
    Work Center marked as FAULTY (REJECTED) and reserves a fresh conforming replacement
    component of the same product_code from that originating Work Center for the current
    workstation user.
    """

    def post(self, request, pu_id, stage_key, product_id):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return JsonResponse({"error": "Production unit or Work Center not found."}, status=status.HTTP_404_NOT_FOUND)
        if stage.is_division:
            return JsonResponse({"error": "Divisions cannot replace workstation input components."}, status=status.HTTP_400_BAD_REQUEST)

        source_stage_objs = _get_source_stage_objects(pu, stage)
        source_keys = {s.stage_key for s in source_stage_objs}
        stage_name_map = {s.stage_key: s.name for s in PipelineStage.objects.filter(production_unit=pu)}

        actor_id, actor_name = _get_request_actor(request)
        is_dev_bypass = (
            getattr(request, 'auth_mode', None) == 'dev-bypass'
            and getattr(request, 'current_user', None) is None
        )
        defect_reason = str(request.data.get('defect_reason') or '').strip()
        if not defect_reason:
            defect_reason = f"Returned as faulty during replacement from {stage.name or stage_key}"
        replacement_id_raw = str(request.data.get('replacement_product_id') or '').strip()

        with transaction.atomic():
            old_comp = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, id=product_id
            ).first()
            if not old_comp:
                return JsonResponse({"error": "Input component not found."}, status=status.HTTP_404_NOT_FOUND)

            if source_keys and old_comp.stage_key not in source_keys:
                return JsonResponse(
                    {"error": f"Component from '{old_comp.stage_key}' is not a configured source input for '{stage_key}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if old_comp.status in ('CONSUMED', 'DROPPED'):
                return JsonResponse(
                    {"error": f"Component '{old_comp.serial_number}' is already {old_comp.status} and cannot be replaced."},
                    status=status.HTTP_409_CONFLICT,
                )
            if old_comp.status == 'RESERVED' and not is_dev_bypass:
                if (old_comp.reserved_by or '').strip().lower() != actor_id:
                    return JsonResponse(
                        {"error": f"Component is reserved by {old_comp.reserved_by_name or old_comp.reserved_by}."},
                        status=status.HTTP_403_FORBIDDEN,
                    )

            origin_stage_key = old_comp.stage_key
            origin_stage_name = stage_name_map.get(origin_stage_key, origin_stage_key)

            # Locate a conforming replacement from the originating Work Center
            candidate_qs = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu,
                stage_key=origin_stage_key,
                product_code=old_comp.product_code,
                status='AVAILABLE',
            ).exclude(id=old_comp.id).exclude(inspection_status='FAULTY').order_by('created_at', 'id')

            new_comp = None
            if replacement_id_raw:
                try:
                    rep_uuid = uuid.UUID(replacement_id_raw)
                except (ValueError, TypeError):
                    return JsonResponse({"error": "Invalid replacement_product_id."}, status=status.HTTP_400_BAD_REQUEST)
                picked = candidate_qs.filter(id=rep_uuid).first()
                if not picked or _is_product_faulty(picked):
                    return JsonResponse(
                        {"error": f"Selected replacement is not available or conforming in '{origin_stage_name}'."},
                        status=status.HTTP_409_CONFLICT,
                    )
                new_comp = picked
            else:
                for cand in candidate_qs:
                    if not _is_product_faulty(cand):
                        new_comp = cand
                        break

            if not new_comp:
                return JsonResponse(
                    {
                        "error": (
                            f"No conforming replacement for '{old_comp.product_name}' ({old_comp.product_code}) "
                            f"is currently available in originating Work Center '{origin_stage_name}'."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            now = timezone.now()
            now_iso = now.isoformat()

            # 1. Mark returned component as FAULTY in its originating Work Center
            old_imm = dict(old_comp.immutable_fields or {})
            history = list(old_imm.get('rework_history') or [])
            history.append({
                "action": "RETURNED_FAULTY",
                "from_stage": stage_key,
                "from_stage_name": stage.name or stage_key,
                "origin_stage": origin_stage_key,
                "by": actor_name,
                "at": now_iso,
                "reason": defect_reason,
                "replaced_by_product_id": str(new_comp.id),
                "replaced_by_serial": new_comp.serial_number,
            })
            old_imm['rework_history'] = history
            old_imm['returned_from_stage'] = stage_key
            old_imm['returned_from_stage_name'] = stage.name or stage_key
            old_imm['returned_by'] = actor_name
            old_imm['returned_at'] = now_iso
            old_imm['replaced_by_product_id'] = str(new_comp.id)
            old_imm['replaced_by_serial'] = new_comp.serial_number

            old_comp.status = 'REJECTED'
            old_comp.inspection_status = 'FAULTY'
            old_comp.defect_reason = defect_reason
            old_comp.immutable_fields = old_imm
            old_comp.reserved_by = ''
            old_comp.reserved_by_name = ''
            old_comp.reserved_for_stage = ''
            old_comp.reserved_at = None
            old_comp.save(update_fields=[
                'status', 'inspection_status', 'defect_reason', 'immutable_fields',
                'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at',
            ])

            # 2. Reserve the replacement component for this user & stage
            new_comp.status = 'RESERVED'
            new_comp.reserved_by = actor_id
            new_comp.reserved_by_name = actor_name
            new_comp.reserved_for_stage = stage_key
            new_comp.reserved_at = now
            new_comp.save(update_fields=[
                'status', 'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at',
            ])

            _log_audit(
                actor_name,
                'INPUT_COMPONENT_REPLACED',
                'StageFinishedProduct',
                old_comp.id,
                production_unit_id=pu.id,
                details={
                    "requesting_stage": stage_key,
                    "originating_stage": origin_stage_key,
                    "returned_product_id": str(old_comp.id),
                    "returned_serial": old_comp.serial_number,
                    "replacement_product_id": str(new_comp.id),
                    "replacement_serial": new_comp.serial_number,
                    "defect_reason": defect_reason,
                },
            )

        new_imm = new_comp.immutable_fields if isinstance(new_comp.immutable_fields, dict) else {}
        new_pvals = new_comp.parameter_values if isinstance(new_comp.parameter_values, dict) else {}
        new_qty = str(new_imm.get('Quantity') or new_imm.get('quantity') or new_pvals.get('quantity') or '1')
        new_icid = new_imm.get('internal_component_id') or new_pvals.get('internal_component_id') or ''

        replacement_item = {
            "id": str(new_comp.id),
            "item_code": new_comp.product_code,
            "name": new_comp.product_name,
            "uid": str(new_imm.get('uid') or new_comp.serial_number or ''),
            "serial_number": new_comp.serial_number,
            "internal_component_id": str(new_icid),
            "stage_key": new_comp.stage_key,
            "stage_name": origin_stage_name,
            "status": new_comp.status,
            "inspection_status": new_comp.inspection_status,
            "manufacturer": str(new_imm.get('Manufacturer') or new_imm.get('manufacturer') or new_pvals.get('manufacturer') or ''),
            "storage_location": str(new_imm.get('Storage Location') or new_imm.get('storage_location') or new_pvals.get('storage_location') or ''),
            "quantity": new_qty,
            "initial_quantity": str(new_imm.get('initial_quantity') or new_qty),
            "is_traceable": bool(new_imm.get('is_traceable', True)),
            "immutable_fields": new_imm,
            "parameter_values": new_pvals,
            "created_by": new_comp.created_by,
            "created_at": new_comp.created_at.isoformat() if new_comp.created_at else None,
            "reserved_by": new_comp.reserved_by or '',
            "reserved_by_name": new_comp.reserved_by_name or '',
            "reserved_for_stage": new_comp.reserved_for_stage or '',
            "reserved_at": new_comp.reserved_at.isoformat() if new_comp.reserved_at else None,
            "reserved_by_me": True,
            "can_reserve": False,
            "can_use": True,
            "source_type": "PREVIOUS_STAGE",
        }

        return JsonResponse({
            "success": True,
            "message": (
                f"Returned {old_comp.serial_number} as FAULTY to {origin_stage_name} "
                f"and reserved replacement {new_comp.serial_number}."
            ),
            "returned": {
                "id": str(old_comp.id),
                "serial_number": old_comp.serial_number,
                "product_code": old_comp.product_code,
                "product_name": old_comp.product_name,
                "stage_key": origin_stage_key,
                "stage_name": origin_stage_name,
                "status": old_comp.status,
                "inspection_status": old_comp.inspection_status,
                "defect_reason": old_comp.defect_reason,
            },
            "replacement": replacement_item,
        })


class StageDiscardInputAsFaultyView(APIView):
    """POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/discard-input/<product_id>

    Discards a reserved (or selectable) upstream input component by marking it FAULTY
    (REJECTED) and clearing its reservation so it returns immediately to its originating
    Work Center's Finished Components list for rework/disposition.
    """

    def post(self, request, pu_id, stage_key, product_id):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return JsonResponse({"error": "Production unit or Work Center not found."}, status=status.HTTP_404_NOT_FOUND)
        if stage.is_division:
            return JsonResponse({"error": "Divisions cannot discard workstation input components."}, status=status.HTTP_400_BAD_REQUEST)

        source_stage_objs = _get_source_stage_objects(pu, stage)
        source_keys = {s.stage_key for s in source_stage_objs}
        stage_name_map = {s.stage_key: s.name for s in PipelineStage.objects.filter(production_unit=pu)}

        actor_id, actor_name = _get_request_actor(request)
        is_dev_bypass = (
            getattr(request, 'auth_mode', None) == 'dev-bypass'
            and getattr(request, 'current_user', None) is None
        )
        defect_reason = str(request.data.get('defect_reason') or '').strip()
        if not defect_reason:
            defect_reason = f"Discarded as faulty from {stage.name or stage_key}"

        with transaction.atomic():
            comp = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, id=product_id
            ).first()
            if not comp:
                return JsonResponse({"error": "Input component not found."}, status=status.HTTP_404_NOT_FOUND)

            if source_keys and comp.stage_key not in source_keys:
                return JsonResponse(
                    {"error": f"Component from '{comp.stage_key}' is not a configured source input for '{stage_key}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if comp.status in ('CONSUMED', 'DROPPED'):
                return JsonResponse(
                    {"error": f"Component '{comp.serial_number}' is already {comp.status} and cannot be discarded."},
                    status=status.HTTP_409_CONFLICT,
                )
            if comp.status == 'RESERVED' and not is_dev_bypass:
                if (comp.reserved_by or '').strip().lower() != actor_id:
                    return JsonResponse(
                        {"error": f"Component is reserved by {comp.reserved_by_name or comp.reserved_by}."},
                        status=status.HTTP_403_FORBIDDEN,
                    )

            origin_stage_key = comp.stage_key
            origin_stage_name = stage_name_map.get(origin_stage_key, origin_stage_key)
            now_iso = timezone.now().isoformat()

            imm = dict(comp.immutable_fields or {})
            history = list(imm.get('rework_history') or [])
            history.append({
                "action": "RETURNED_FAULTY",
                "from_stage": stage_key,
                "from_stage_name": stage.name or stage_key,
                "origin_stage": origin_stage_key,
                "by": actor_name,
                "at": now_iso,
                "reason": defect_reason,
            })
            imm['rework_history'] = history
            imm['returned_from_stage'] = stage_key
            imm['returned_from_stage_name'] = stage.name or stage_key
            imm['returned_by'] = actor_name
            imm['returned_at'] = now_iso

            comp.status = 'REJECTED'
            comp.inspection_status = 'FAULTY'
            comp.defect_reason = defect_reason
            comp.immutable_fields = imm
            comp.reserved_by = ''
            comp.reserved_by_name = ''
            comp.reserved_for_stage = ''
            comp.reserved_at = None
            comp.save(update_fields=[
                'status', 'inspection_status', 'defect_reason', 'immutable_fields',
                'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at',
            ])

            _log_audit(
                actor_name,
                'INPUT_COMPONENT_DISCARDED_FAULTY',
                'StageFinishedProduct',
                comp.id,
                production_unit_id=pu.id,
                details={
                    "requesting_stage": stage_key,
                    "originating_stage": origin_stage_key,
                    "product_id": str(comp.id),
                    "serial_number": comp.serial_number,
                    "defect_reason": defect_reason,
                },
            )

        return JsonResponse({
            "success": True,
            "message": f"Discarded {comp.serial_number} as FAULTY and returned it to {origin_stage_name}.",
            "returned": {
                "id": str(comp.id),
                "serial_number": comp.serial_number,
                "product_code": comp.product_code,
                "product_name": comp.product_name,
                "stage_key": origin_stage_key,
                "stage_name": origin_stage_name,
                "status": comp.status,
                "inspection_status": comp.inspection_status,
                "defect_reason": comp.defect_reason,
            },
        })


class ResolveFaultyProductView(APIView):
    """POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/products/<product_id>/resolve-faulty
    POST /api/v1/auth/production-units/<pu_id>/products/<product_id>/resolve-faulty

    Allows workstation users assigned to the component's originating Work Center to either:
      - action='FIX': repair/rework the faulty component and restore it to AVAILABLE / OK, OR
      - action='KEEP_FAULTY': confirm and keep the component marked as FAULTY (REJECTED) with notes.
    """

    def post(self, request, pu_id, product_id, stage_key=None):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production unit not found."}, status=status.HTTP_404_NOT_FOUND)

        action = str(request.data.get('action') or '').strip().upper()
        if action not in ('FIX', 'KEEP_FAULTY'):
            return JsonResponse(
                {"error": "Invalid action. Must be 'FIX' or 'KEEP_FAULTY'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        notes = str(request.data.get('notes') or request.data.get('resolution_notes') or '').strip()
        _, actor_name = _get_request_actor(request)

        with transaction.atomic():
            prod = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, id=product_id
            ).first()
            if not prod:
                return JsonResponse({"error": "Component not found."}, status=status.HTTP_404_NOT_FOUND)

            # Enforce RBAC strictly against the component's own originating Work Center
            target_stage_key = prod.stage_key
            if stage_key and str(stage_key).strip().upper() != str(prod.stage_key).strip().upper():
                return JsonResponse(
                    {"error": f"Component '{prod.serial_number}' belongs to Work Center '{prod.stage_key}', not '{stage_key}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not _user_can_work_in_stage(request, pu_id, target_stage_key):
                return _workstation_forbidden_response(request, pu_id, target_stage_key)

            if prod.status in ('DROPPED', 'CONSUMED'):
                return JsonResponse(
                    {"error": f"Component '{prod.serial_number}' is already {prod.status} and cannot be modified."},
                    status=status.HTTP_409_CONFLICT,
                )
            if not _is_product_faulty(prod):
                return JsonResponse(
                    {"error": f"Component '{prod.serial_number}' is not marked as faulty."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            now_iso = timezone.now().isoformat()
            imm = dict(prod.immutable_fields or {})
            pvals = dict(prod.parameter_values or {})
            history = list(imm.get('rework_history') or [])
            prev_reason = prod.defect_reason or ''

            if action == 'FIX':
                # Clear faulty status & any derived-faulty parameter markers so unit is usable downstream again
                for bad_key, good_val in (
                    ('physical_condition', 'OK'),
                    ('test_status', 'PASS'),
                    ('inventory_status', 'OK'),
                ):
                    for d in (imm, pvals):
                        for k in list(d.keys()):
                            if str(k).strip().lower() == bad_key:
                                cur = d[k]
                                raw_v = str(cur.get('value') if isinstance(cur, dict) else cur or '').strip().lower()
                                if raw_v in ('damaged', 'fail', 'failed', 'faulty', 'rejected', 'ng', 'not ok'):
                                    if isinstance(cur, dict):
                                        updated_entry = dict(cur)
                                        updated_entry['value'] = good_val
                                        d[k] = updated_entry
                                    else:
                                        d[k] = good_val

                history.append({
                    "action": "FIXED",
                    "stage_key": prod.stage_key,
                    "by": actor_name,
                    "at": now_iso,
                    "notes": notes or "Reworked and verified OK",
                    "previous_defect_reason": prev_reason,
                })
                imm['rework_history'] = history
                imm['last_fixed_by'] = actor_name
                imm['last_fixed_at'] = now_iso
                imm['last_fix_notes'] = notes or "Reworked and verified OK"
                imm.pop('faulty_confirmed', None)

                prod.inspection_status = 'OK'
                prod.status = 'AVAILABLE'
                prod.defect_reason = ''
                prod.immutable_fields = imm
                prod.parameter_values = pvals
                prod.save(update_fields=[
                    'inspection_status', 'status', 'defect_reason', 'immutable_fields', 'parameter_values',
                ])

                _log_audit(
                    actor_name,
                    'FAULTY_COMPONENT_FIXED',
                    'StageFinishedProduct',
                    prod.id,
                    production_unit_id=pu.id,
                    details={
                        "stage_key": prod.stage_key,
                        "serial_number": prod.serial_number,
                        "notes": notes,
                        "previous_defect_reason": prev_reason,
                    },
                )
                msg = f"Component '{prod.serial_number}' marked as FIXED and returned to AVAILABLE stock."
            else:
                # KEEP_FAULTY: confirm faulty disposition and record optional updated notes
                history.append({
                    "action": "KEPT_FAULTY",
                    "stage_key": prod.stage_key,
                    "by": actor_name,
                    "at": now_iso,
                    "notes": notes or prev_reason or "Confirmed faulty",
                })
                imm['rework_history'] = history
                imm['faulty_confirmed'] = True
                imm['faulty_confirmed_by'] = actor_name
                imm['faulty_confirmed_at'] = now_iso

                prod.inspection_status = 'FAULTY'
                prod.status = 'REJECTED'
                if notes:
                    prod.defect_reason = notes
                prod.immutable_fields = imm
                prod.save(update_fields=['inspection_status', 'status', 'defect_reason', 'immutable_fields'])

                _log_audit(
                    actor_name,
                    'FAULTY_COMPONENT_CONFIRMED',
                    'StageFinishedProduct',
                    prod.id,
                    production_unit_id=pu.id,
                    details={
                        "stage_key": prod.stage_key,
                        "serial_number": prod.serial_number,
                        "defect_reason": prod.defect_reason,
                    },
                )
                msg = f"Component '{prod.serial_number}' kept as FAULTY."

        return JsonResponse({
            "success": True,
            "id": str(prod.id),
            "serial_number": prod.serial_number,
            "stage_key": prod.stage_key,
            "status": prod.status,
            "inspection_status": prod.inspection_status,
            "defect_reason": prod.defect_reason,
            "action": action,
            "message": msg,
        })


# =====================================================================
# WIP OUTPUT WORKFLOW (Start Work -> Add Sub-Components -> Finish)
# =====================================================================

def _fmt_wip_qty(val):
    try:
        f = float(val)
    except (TypeError, ValueError):
        return "0"
    if abs(f - round(f)) < 1e-6:
        return str(int(round(f)))
    return f"{f:.4f}".rstrip('0').rstrip('.')


def _parse_wip_qty(val, default=0.0):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _get_stage_defined_outputs(stage_obj):
    outputs = []
    if not stage_obj or stage_obj.is_division:
        return outputs
    if isinstance(stage_obj.output_items, list) and len(stage_obj.output_items) > 0:
        for oi in stage_obj.output_items:
            if isinstance(oi, dict):
                code = str(oi.get('item_code') or oi.get('code') or oi.get('component_id') or '').strip()
                if code:
                    outputs.append({
                        "item_code": code,
                        "name": str(oi.get('name') or oi.get('component_name') or code).strip(),
                        "unit": str(oi.get('unit') or 'PCS').strip(),
                    })
    elif str(stage_obj.output_product_code or '').strip():
        outputs.append({
            "item_code": str(stage_obj.output_product_code).strip(),
            "name": str(stage_obj.output_product_name or stage_obj.output_product_code).strip(),
            "unit": "PCS",
        })
    return outputs


def _evaluate_wip_bom_progress(pu, stage_obj, wip_prod):
    """Evaluate required Input BoM vs added sub-components on an IN_PROGRESS output."""
    stage_name_map = {
        s.stage_key: s.name
        for s in PipelineStage.objects.filter(production_unit=pu)
    }
    bom_meta_map = {
        c.component_id.strip().upper(): c
        for c in MasterBomComponent.objects.filter(production_unit=pu)
        if c.component_id
    }

    raw_inputs = stage_obj.bom_inputs if isinstance(stage_obj.bom_inputs, list) else []
    added_list = wip_prod.bom_components if isinstance(wip_prod.bom_components, list) else []

    requirements = []
    missing_list = []

    for bi in raw_inputs:
        if not isinstance(bi, dict):
            continue
        req_code = str(bi.get('item_code') or bi.get('component_id') or bi.get('code') or '').strip()
        if not req_code:
            continue
        req_code_up = req_code.upper()
        req_src = str(bi.get('source_stage_key') or '').strip()
        req_qty = _parse_wip_qty(bi.get('quantity'), 1.0)
        if req_qty <= 0:
            req_qty = 1.0

        mc = bom_meta_map.get(req_code_up)
        is_tr = bool(mc.is_traceable) if mc is not None else True
        comp_name = (mc.component_name if mc else '') or str(bi.get('name') or req_code).strip()

        matched_items = []
        added_qty = 0.0
        for entry in added_list:
            if not isinstance(entry, dict):
                continue
            ecode = str(entry.get('item_code') or entry.get('product_code') or entry.get('code') or '').strip().upper()
            esrc = str(entry.get('source_stage_key') or '').strip()
            if ecode != req_code_up:
                continue
            if req_src and esrc and esrc != req_src:
                continue
            eq = _parse_wip_qty(entry.get('quantity'), 1.0)
            added_qty += max(eq, 0.0)
            matched_items.append({
                "source_product_id": str(entry.get('source_product_id') or entry.get('product_id') or entry.get('id') or ''),
                "item_code": entry.get('item_code') or req_code,
                "name": entry.get('name') or entry.get('component_name') or comp_name,
                "source_stage_key": esrc or req_src,
                "source_stage_name": stage_name_map.get(esrc or req_src, esrc or req_src),
                "quantity": _fmt_wip_qty(eq),
                "is_traceable": bool(entry.get('is_traceable', is_tr)),
                "uid": str(entry.get('uid') or entry.get('serial_number') or '') if bool(entry.get('is_traceable', is_tr)) else '',
                "batch_lot": str(entry.get('batch_lot') or ''),
                "po_number": str(entry.get('po_number') or ''),
            })

        remaining = max(0.0, req_qty - added_qty)
        is_complete = (added_qty + 1e-6) >= req_qty
        req_obj = {
            "source_stage_key": req_src,
            "source_stage_name": stage_name_map.get(req_src, req_src or 'Upstream'),
            "item_code": mc.component_id if mc else req_code,
            "name": comp_name,
            "is_traceable": is_tr,
            "required_qty": _fmt_wip_qty(req_qty),
            "required_qty_num": req_qty,
            "added_qty": _fmt_wip_qty(added_qty),
            "added_qty_num": added_qty,
            "remaining_qty": _fmt_wip_qty(remaining),
            "remaining_qty_num": remaining,
            "is_complete": is_complete,
            "added_items": matched_items,
        }
        requirements.append(req_obj)
        if not is_complete:
            missing_list.append(req_obj)

    completed_count = sum(1 for r in requirements if r['is_complete'])
    return {
        "bom_requirements": requirements,
        "total_required_types": len(requirements),
        "completed_types": completed_count,
        "missing_components": [
            f"{m['name']} ({m['item_code']}: {m['added_qty']}/{m['required_qty']})"
            for m in missing_list
        ],
        "can_finish": len(missing_list) == 0,
    }


def _evaluate_wip_params_progress(pu, stage_obj, wip_prod):
    """Evaluate recorded stage parameters vs required assigned parameters on a WIP output."""
    assigned_keys = list(stage_obj.assigned_parameters or []) if stage_obj else []
    param_map = {
        p.param_key: p
        for p in TrackingParameter.objects.filter(production_unit=pu, param_key__in=assigned_keys)
    }
    pvals = wip_prod.parameter_values if isinstance(wip_prod.parameter_values, dict) else {}
    recorded_keys = [
        k for k in assigned_keys
        if k in pvals and pvals[k] is not None and str(pvals[k]).strip() != ''
    ]
    missing_req = []
    req_count = 0
    for pk in assigned_keys:
        pdef = param_map.get(pk)
        if pdef and pdef.is_required:
            req_count += 1
            if pk not in recorded_keys:
                missing_req.append(pdef.name or pk)
    return {
        "total_params": len(assigned_keys),
        "required_params_count": req_count,
        "recorded_params_count": len(recorded_keys),
        "missing_required_params": missing_req,
        "data_complete": len(missing_req) == 0,
    }


def _serialize_wip_output(pu, stage_obj, wip_prod):
    imm = wip_prod.immutable_fields if isinstance(wip_prod.immutable_fields, dict) else {}
    mc = MasterBomComponent.objects.filter(
        production_unit=pu, component_id__iexact=wip_prod.product_code
    ).first()
    if 'is_traceable' in imm:
        is_tr = bool(imm.get('is_traceable'))
    else:
        is_tr = bool(mc.is_traceable) if mc else True
    bom_progress = _evaluate_wip_bom_progress(pu, stage_obj, wip_prod)
    param_progress = _evaluate_wip_params_progress(pu, stage_obj, wip_prod)
    bom_complete = bool(bom_progress['can_finish'])
    data_complete = bool(param_progress['data_complete'])
    is_in_progress = (wip_prod.status == 'IN_PROGRESS')
    return {
        "id": str(wip_prod.id),
        "stage_key": wip_prod.stage_key,
        "product_code": wip_prod.product_code,
        "product_name": wip_prod.product_name,
        "is_traceable": is_tr,
        "uid": "" if is_in_progress else (str(imm.get('uid') or wip_prod.serial_number or '') if is_tr else ''),
        "uid_prefix": str(imm.get('uid_prefix') or wip_prod.product_code or ''),
        "serial_number": "" if is_in_progress else wip_prod.serial_number,
        "quantity": str(imm.get('quantity') or '1'),
        "status": wip_prod.status,
        "parameter_values": wip_prod.parameter_values or {},
        "bom_components": wip_prod.bom_components or [],
        "created_by": wip_prod.created_by,
        "created_at": wip_prod.created_at.isoformat() if wip_prod.created_at else None,
        **bom_progress,
        **param_progress,
        "bom_complete": bom_complete,
        "can_finish": bom_complete and data_complete,
    }


def _restore_wip_subcomponent_stock(pu, entry):
    """Restore a single attached sub-component back to AVAILABLE stock (atomic helper)."""
    if not isinstance(entry, dict):
        return
    src_id = str(entry.get('source_product_id') or entry.get('product_id') or entry.get('id') or '').strip()
    if not src_id:
        return
    try:
        src_uuid = uuid.UUID(src_id)
    except (ValueError, TypeError):
        return
    src = StageFinishedProduct.objects.select_for_update().filter(
        production_unit=pu, id=src_uuid
    ).first()
    if not src:
        return
    src_imm = dict(src.immutable_fields) if isinstance(src.immutable_fields, dict) else {}
    is_tr = bool(src_imm.get('is_traceable', entry.get('is_traceable', True)))
    if is_tr:
        src.status = 'AVAILABLE'
        src.reserved_by = ''
        src.reserved_by_name = ''
        src.reserved_for_stage = ''
        src.reserved_at = None
        src.consumed_by_product_id = None
        src.consumed_in_stage = ''
        src.consumed_at = None
        src.save(update_fields=[
            'status', 'reserved_by', 'reserved_by_name', 'reserved_for_stage',
            'reserved_at', 'consumed_by_product_id', 'consumed_in_stage', 'consumed_at',
        ])
    else:
        add_back = max(_parse_wip_qty(entry.get('quantity'), 0.0), 0.0)
        cur_qty = max(_parse_wip_qty(src_imm.get('quantity'), 0.0), 0.0)
        new_qty = cur_qty + add_back
        src_imm['quantity'] = _fmt_wip_qty(new_qty)
        src.immutable_fields = src_imm
        if new_qty > 1e-6:
            src.status = 'AVAILABLE'
            src.consumed_by_product_id = None
            src.consumed_in_stage = ''
            src.consumed_at = None
        src.save(update_fields=[
            'immutable_fields', 'status', 'consumed_by_product_id',
            'consumed_in_stage', 'consumed_at',
        ])


def _validate_stage_parameter_values(pu, stage_obj, raw_params):
    """Validate parameter_values against the Work Center's assigned TrackingParameters."""
    assigned_keys = list(stage_obj.assigned_parameters or []) if stage_obj else []
    param_map = {
        p.param_key: p
        for p in TrackingParameter.objects.filter(production_unit=pu, param_key__in=assigned_keys)
    }
    clean = {}
    for k, v in (raw_params or {}).items():
        if v is None:
            continue
        sval = str(v).strip() if not isinstance(v, dict) else str(v.get('value', '')).strip()
        if sval == '':
            continue
        pdef = param_map.get(k)
        if pdef:
            dtype = str(pdef.data_type or 'TEXT').upper()
            if dtype == 'NUMERIC':
                try:
                    float(sval)
                except ValueError:
                    return {}, f"Parameter '{pdef.name}' must be a valid number."
            elif dtype in ('SELECT', 'RADIO') and pdef.options:
                opt_map = {str(o).strip().lower(): str(o).strip() for o in pdef.options}
                if sval.lower() not in opt_map:
                    return {}, f"Invalid option '{sval}' for '{pdef.name}'. Allowed: {', '.join(str(o) for o in pdef.options)}."
                sval = opt_map[sval.lower()]
        clean[k] = sval

    for pk in assigned_keys:
        pdef = param_map.get(pk)
        if pdef and pdef.is_required and pk not in clean:
            return {}, f"Required parameter '{pdef.name}' must be recorded."

    return clean, None


class StageWipOutputsView(APIView):
    """GET/POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/wip-outputs

    Manages operator-specific IN_PROGRESS output entries for Work Centers that define outputs.
    """

    def get(self, request, pu_id, stage_key):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)
        stage_obj = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first()
        if not stage_obj:
            return JsonResponse({"error": "Work Center not found"}, status=status.HTTP_404_NOT_FOUND)

        user_email, _ = _get_request_actor(request)
        if not user_email:
            return JsonResponse({"error": "Authentication required"}, status=status.HTTP_401_UNAUTHORIZED)

        wips = StageFinishedProduct.objects.filter(
            production_unit=pu,
            stage_key=stage_key,
            status='IN_PROGRESS',
        ).order_by('-created_at')
        my_wips = [w for w in wips if str(w.reserved_by or '').strip().lower() == user_email]

        serialized = [_serialize_wip_output(pu, stage_obj, w) for w in my_wips]
        return JsonResponse({
            "wip_outputs": serialized,
            "data": serialized,
            "defined_outputs": _get_stage_defined_outputs(stage_obj),
            "count": len(serialized),
        })

    def post(self, request, pu_id, stage_key):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)
        stage_obj = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first()
        if not stage_obj or stage_obj.is_division:
            return JsonResponse({"error": "Work Center not found"}, status=status.HTTP_404_NOT_FOUND)

        defined_outputs = _get_stage_defined_outputs(stage_obj)
        if not defined_outputs:
            return JsonResponse(
                {"error": "This Work Center has no output component defined. Reserve upstream inputs instead."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        req_code = str(request.data.get('product_code') or '').strip()
        if not req_code:
            chosen_out = defined_outputs[0]
        else:
            chosen_out = next(
                (o for o in defined_outputs if o['item_code'].upper() == req_code.upper()),
                None,
            )
            if not chosen_out:
                return JsonResponse(
                    {"error": f"Output component '{req_code}' is not configured on Work Center '{stage_obj.name}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        mc = MasterBomComponent.objects.filter(
            production_unit=pu, component_id__iexact=chosen_out['item_code']
        ).first()
        product_code = mc.component_id if mc else chosen_out['item_code']
        product_name = (mc.component_name if mc else '') or chosen_out['name']
        is_traceable = bool(mc.is_traceable) if mc is not None else True

        actor_email, actor_name = _get_request_actor(request)

        # Create a clean IN_PROGRESS entry with NO recorded data and NO UID assigned yet.
        # Data is recorded via the "Record Data" button, and UID is assigned on completion.
        with transaction.atomic():
            placeholder_sn = f"__WIP__-{uuid.uuid4().hex[:12]}"
            imm_fields = {
                "is_traceable": is_traceable,
                "uid": "",
                "uid_prefix": _sanitize_uid_prefix(product_code, product_code) if is_traceable else "",
                "quantity": "1",
                "unit": (mc.unit if mc else chosen_out.get('unit')) or "PCS",
                "wip_output": True,
            }

            wip = StageFinishedProduct.objects.create(
                production_unit=pu,
                stage_key=stage_key,
                serial_number=placeholder_sn,
                product_code=product_code,
                product_name=product_name,
                status='IN_PROGRESS',
                inspection_status='OK',
                component_origin='SUBASSEMBLY_OUTPUT',
                immutable_fields=imm_fields,
                bom_components=[],
                parameter_values={},
                reserved_by=actor_email,
                reserved_by_name=actor_name,
                reserved_for_stage=stage_key,
                reserved_at=timezone.now(),
                created_by=actor_name,
            )

            _log_audit(
                actor_name,
                'WIP_OUTPUT_STARTED',
                'StageFinishedProduct',
                wip.id,
                production_unit_id=pu.id,
                details={
                    "stage_key": stage_key,
                    "product_code": product_code,
                    "is_traceable": is_traceable,
                },
            )

        return JsonResponse(
            {
                "success": True,
                "wip_output": _serialize_wip_output(pu, stage_obj, wip),
                "message": f"Started work on {product_name}. Add sub-components and record data before completing.",
            },
            status=status.HTTP_201_CREATED,
        )


class StageWipOutputDetailView(APIView):
    """PUT/DELETE /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/wip-outputs/<wip_id>"""

    def put(self, request, pu_id, stage_key, wip_id):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage_obj = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage_obj:
            return JsonResponse({"error": "Work Center not found"}, status=status.HTTP_404_NOT_FOUND)

        actor_email, _ = _get_request_actor(request)

        with transaction.atomic():
            wip = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, stage_key=stage_key, id=wip_id, status='IN_PROGRESS'
            ).first()
            if not wip:
                return JsonResponse({"error": "In-progress output entry not found."}, status=status.HTTP_404_NOT_FOUND)
            if str(wip.reserved_by or '').strip().lower() != actor_email:
                return JsonResponse({"error": "You can only edit your own in-progress output entry."}, status=status.HTTP_403_FORBIDDEN)

            if 'parameter_values' in request.data and isinstance(request.data['parameter_values'], dict):
                clean_params, param_err = _validate_stage_parameter_values(pu, stage_obj, request.data['parameter_values'])
                if param_err:
                    return JsonResponse({"error": param_err}, status=status.HTTP_400_BAD_REQUEST)
                wip.parameter_values = clean_params

            imm = dict(wip.immutable_fields) if isinstance(wip.immutable_fields, dict) else {}
            is_tr = bool(imm.get('is_traceable', True))
            if is_tr and 'uid_prefix' in request.data:
                raw_pref = str(request.data.get('uid_prefix') or '').strip()
                imm['uid_prefix'] = _sanitize_uid_prefix(raw_pref, wip.product_code)
                wip.immutable_fields = imm
            if not is_tr and 'quantity' in request.data:
                q = _parse_wip_qty(request.data.get('quantity'), 0.0)
                if q <= 0:
                    return JsonResponse({"error": "Output quantity must be greater than 0."}, status=status.HTTP_400_BAD_REQUEST)
                imm['quantity'] = _fmt_wip_qty(q)
                wip.immutable_fields = imm

            wip.save(update_fields=['parameter_values', 'immutable_fields'])
            link_pdf_attachments_to_product(pu, wip, wip.immutable_fields, wip.parameter_values)

        return JsonResponse({
            "success": True,
            "wip_output": _serialize_wip_output(pu, stage_obj, wip),
            "message": "Stage data recorded successfully.",
        })

    def delete(self, request, pu_id, stage_key, wip_id):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({"error": "Production Unit not found"}, status=status.HTTP_404_NOT_FOUND)

        actor_email, actor_name = _get_request_actor(request)

        with transaction.atomic():
            wip = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, stage_key=stage_key, id=wip_id, status='IN_PROGRESS'
            ).first()
            if not wip:
                return JsonResponse({"error": "In-progress output entry not found."}, status=status.HTTP_404_NOT_FOUND)
            if str(wip.reserved_by or '').strip().lower() != actor_email:
                return JsonResponse({"error": "You can only cancel your own in-progress output entry."}, status=status.HTTP_403_FORBIDDEN)

            for entry in (wip.bom_components or []):
                _restore_wip_subcomponent_stock(pu, entry)

            wip_code = wip.product_code
            wip_sn = wip.serial_number
            wip_uuid = wip.id
            wip.delete()

            _log_audit(
                actor_name,
                'WIP_OUTPUT_CANCELLED',
                'StageFinishedProduct',
                wip_uuid,
                production_unit_id=pu.id,
                details={"stage_key": stage_key, "product_code": wip_code, "serial_number": wip_sn},
            )

        return JsonResponse({"success": True, "message": "In-progress entry cancelled and sub-components returned to stock."})


class StageWipSubcomponentsView(APIView):
    """POST/DELETE /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/wip-outputs/<wip_id>/subcomponents"""

    def post(self, request, pu_id, stage_key, wip_id):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage_obj = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage_obj:
            return JsonResponse({"error": "Work Center not found"}, status=status.HTTP_404_NOT_FOUND)

        src_id_raw = str(request.data.get('source_product_id') or '').strip()
        if not src_id_raw:
            return JsonResponse({"error": "source_product_id is required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            src_uuid = uuid.UUID(src_id_raw)
        except (ValueError, TypeError):
            return JsonResponse({"error": "Invalid source_product_id."}, status=status.HTTP_400_BAD_REQUEST)

        actor_email, actor_name = _get_request_actor(request)

        with transaction.atomic():
            wip = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, stage_key=stage_key, id=wip_id, status='IN_PROGRESS'
            ).first()
            if not wip:
                return JsonResponse({"error": "In-progress output entry not found."}, status=status.HTTP_404_NOT_FOUND)
            if str(wip.reserved_by or '').strip().lower() != actor_email:
                return JsonResponse({"error": "You can only modify your own in-progress output entry."}, status=status.HTTP_403_FORBIDDEN)

            src = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, id=src_uuid
            ).first()
            if not src:
                return JsonResponse({"error": "Source component not found."}, status=status.HTTP_404_NOT_FOUND)
            if _is_product_faulty(src):
                return JsonResponse({"error": "Cannot add a FAULTY component as a sub-component."}, status=status.HTTP_409_CONFLICT)

            # Match against configured stage.bom_inputs
            progress = _evaluate_wip_bom_progress(pu, stage_obj, wip)
            src_code_up = str(src.product_code or '').strip().upper()
            req_match = next(
                (
                    r for r in progress['bom_requirements']
                    if r['item_code'].upper() == src_code_up
                    and (not r['source_stage_key'] or r['source_stage_key'] == src.stage_key)
                ),
                None,
            )
            if not req_match:
                return JsonResponse(
                    {"error": f"Component '{src.product_code}' from '{src.stage_key}' is not in this Work Center's configured Input BoM."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            remaining_req = req_match['remaining_qty_num']
            if remaining_req <= 1e-6:
                return JsonResponse(
                    {"error": f"Required quantity ({req_match['required_qty']}) for '{req_match['name']}' is already satisfied."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            src_imm = dict(src.immutable_fields) if isinstance(src.immutable_fields, dict) else {}
            is_tr = bool(src_imm.get('is_traceable', req_match['is_traceable']))
            bom_list = list(wip.bom_components) if isinstance(wip.bom_components, list) else []

            if is_tr:
                # Traceable unit: must be AVAILABLE or RESERVED by this same user for this stage (and not already attached)
                already_attached = any(
                    str((e or {}).get('source_product_id') or '') == str(src.id)
                    for e in bom_list
                )
                if already_attached:
                    return JsonResponse({"error": "This traceable unit is already added to this output."}, status=status.HTTP_409_CONFLICT)

                if src.status == 'AVAILABLE':
                    pass
                elif src.status == 'RESERVED' and str(src.reserved_by or '').strip().lower() == actor_email and src.reserved_for_stage == stage_key and src.consumed_by_product_id is None:
                    pass
                else:
                    return JsonResponse({"error": "This traceable unit is not available (already reserved or consumed)."}, status=status.HTTP_409_CONFLICT)

                src.status = 'RESERVED'
                src.reserved_by = actor_email
                src.reserved_by_name = actor_name
                src.reserved_for_stage = stage_key
                src.reserved_at = timezone.now()
                src.consumed_by_product_id = wip.id
                src.save(update_fields=[
                    'status', 'reserved_by', 'reserved_by_name',
                    'reserved_for_stage', 'reserved_at', 'consumed_by_product_id',
                ])

                uid_val = str(src_imm.get('uid') or src.serial_number or '')
                bom_list.append({
                    "source_product_id": str(src.id),
                    "product_id": str(src.id),
                    "item_code": src.product_code,
                    "component_name": src.product_name,
                    "name": src.product_name,
                    "source_stage_key": src.stage_key,
                    "quantity": "1",
                    "is_traceable": True,
                    "uid": uid_val,
                    "serial_number": src.serial_number,
                })
            else:
                # Non-traceable batch lot: deduct requested quantity from available stock
                if src.status != 'AVAILABLE' and not (
                    src.status == 'RESERVED' and str(src.reserved_by or '').strip().lower() == actor_email and src.reserved_for_stage == stage_key
                ):
                    return JsonResponse({"error": "This batch lot is not available."}, status=status.HTTP_409_CONFLICT)

                lot_avail = _parse_wip_qty(src_imm.get('quantity'), 0.0)
                if lot_avail <= 1e-6:
                    return JsonResponse({"error": "Selected batch lot has no remaining stock quantity."}, status=status.HTTP_409_CONFLICT)

                req_add_raw = request.data.get('quantity')
                if req_add_raw is None or str(req_add_raw).strip() == '':
                    qty_to_add = min(remaining_req, lot_avail)
                else:
                    qty_to_add = _parse_wip_qty(req_add_raw, 0.0)

                if qty_to_add <= 0:
                    return JsonResponse({"error": "Quantity to add must be greater than 0."}, status=status.HTTP_400_BAD_REQUEST)
                if qty_to_add > lot_avail + 1e-6:
                    return JsonResponse(
                        {"error": f"Requested quantity ({_fmt_wip_qty(qty_to_add)}) exceeds available stock in this lot ({_fmt_wip_qty(lot_avail)})."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if qty_to_add > remaining_req + 1e-6:
                    return JsonResponse(
                        {"error": f"Requested quantity ({_fmt_wip_qty(qty_to_add)}) exceeds remaining required BoM quantity ({_fmt_wip_qty(remaining_req)})."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                new_lot_qty = max(0.0, lot_avail - qty_to_add)
                src_imm['quantity'] = _fmt_wip_qty(new_lot_qty)
                src.immutable_fields = src_imm
                if new_lot_qty <= 1e-6:
                    src.status = 'CONSUMED'
                    src.consumed_by_product_id = wip.id
                    src.consumed_in_stage = stage_key
                    src.consumed_at = timezone.now()
                else:
                    src.status = 'AVAILABLE'
                    src.reserved_by = ''
                    src.reserved_by_name = ''
                    src.reserved_for_stage = ''
                    src.reserved_at = None
                src.save(update_fields=[
                    'immutable_fields', 'status', 'reserved_by', 'reserved_by_name',
                    'reserved_for_stage', 'reserved_at', 'consumed_by_product_id',
                    'consumed_in_stage', 'consumed_at',
                ])

                existing_entry = next(
                    (e for e in bom_list if str((e or {}).get('source_product_id') or '') == str(src.id)),
                    None,
                )
                if existing_entry:
                    merged_qty = _parse_wip_qty(existing_entry.get('quantity'), 0.0) + qty_to_add
                    existing_entry['quantity'] = _fmt_wip_qty(merged_qty)
                else:
                    bom_list.append({
                        "source_product_id": str(src.id),
                        "product_id": str(src.id),
                        "item_code": src.product_code,
                        "component_name": src.product_name,
                        "name": src.product_name,
                        "source_stage_key": src.stage_key,
                        "quantity": _fmt_wip_qty(qty_to_add),
                        "is_traceable": False,
                        "batch_lot": str(src_imm.get('batch_lot') or (src.parameter_values or {}).get('batch') or ''),
                        "po_number": str(src_imm.get('po_number') or (src.parameter_values or {}).get('po_number') or ''),
                    })

            wip.bom_components = bom_list
            wip.save(update_fields=['bom_components'])

        return JsonResponse({
            "success": True,
            "wip_output": _serialize_wip_output(pu, stage_obj, wip),
            "message": f"Added {src.product_name} to in-progress output.",
        })

    def delete(self, request, pu_id, stage_key, wip_id):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage_obj = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage_obj:
            return JsonResponse({"error": "Work Center not found"}, status=status.HTTP_404_NOT_FOUND)

        src_id_raw = str(
            request.query_params.get('source_product_id')
            or (request.data.get('source_product_id') if isinstance(request.data, dict) else '')
            or ''
        ).strip()
        if not src_id_raw:
            return JsonResponse({"error": "source_product_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        actor_email, _ = _get_request_actor(request)

        with transaction.atomic():
            wip = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, stage_key=stage_key, id=wip_id, status='IN_PROGRESS'
            ).first()
            if not wip:
                return JsonResponse({"error": "In-progress output entry not found."}, status=status.HTTP_404_NOT_FOUND)
            if str(wip.reserved_by or '').strip().lower() != actor_email:
                return JsonResponse({"error": "You can only modify your own in-progress output entry."}, status=status.HTTP_403_FORBIDDEN)

            bom_list = list(wip.bom_components) if isinstance(wip.bom_components, list) else []
            removed = [e for e in bom_list if str((e or {}).get('source_product_id') or '') == src_id_raw]
            if not removed:
                return JsonResponse({"error": "Sub-component not found on this output."}, status=status.HTTP_404_NOT_FOUND)

            for entry in removed:
                _restore_wip_subcomponent_stock(pu, entry)

            wip.bom_components = [e for e in bom_list if str((e or {}).get('source_product_id') or '') != src_id_raw]
            wip.save(update_fields=['bom_components'])

        return JsonResponse({
            "success": True,
            "wip_output": _serialize_wip_output(pu, stage_obj, wip),
            "message": "Sub-component removed and returned to available stock.",
        })


class StageWipFinishView(APIView):
    """POST /api/v1/auth/production-units/<pu_id>/stages/<stage_key>/wip-outputs/<wip_id>/finish

    Finalizes an IN_PROGRESS output ONLY when all Input BoM sub-components & quantities are satisfied.
    """

    def post(self, request, pu_id, stage_key, wip_id):
        if not _user_can_work_in_stage(request, pu_id, stage_key):
            return _workstation_forbidden_response(request, pu_id, stage_key)

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage_obj = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage_obj:
            return JsonResponse({"error": "Work Center not found"}, status=status.HTTP_404_NOT_FOUND)

        actor_email, actor_name = _get_request_actor(request)

        with transaction.atomic():
            wip = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, stage_key=stage_key, id=wip_id, status='IN_PROGRESS'
            ).first()
            if not wip:
                return JsonResponse({"error": "In-progress output entry not found."}, status=status.HTTP_404_NOT_FOUND)
            if str(wip.reserved_by or '').strip().lower() != actor_email:
                return JsonResponse({"error": "You can only finish your own in-progress output entry."}, status=status.HTTP_403_FORBIDDEN)

            progress = _evaluate_wip_bom_progress(pu, stage_obj, wip)
            if not progress['can_finish']:
                missing_str = ", ".join(progress['missing_components'])
                return JsonResponse(
                    {
                        "error": f"Cannot complete product until all required input BoM sub-components are added. Missing: {missing_str}",
                        "missing_components": progress['missing_components'],
                        "bom_requirements": progress['bom_requirements'],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if 'parameter_values' in request.data and isinstance(request.data['parameter_values'], dict):
                clean_params, param_err = _validate_stage_parameter_values(pu, stage_obj, request.data['parameter_values'])
                if param_err:
                    return JsonResponse({"error": param_err}, status=status.HTTP_400_BAD_REQUEST)
                wip.parameter_values = clean_params
            else:
                _, param_err = _validate_stage_parameter_values(pu, stage_obj, wip.parameter_values or {})
                if param_err:
                    return JsonResponse(
                        {"error": f"Cannot complete product before recording required stage data: {param_err}"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            now_ts = timezone.now()
            # Transition all attached traceable sub-components from RESERVED -> CONSUMED
            for entry in (wip.bom_components or []):
                if not isinstance(entry, dict):
                    continue
                if not bool(entry.get('is_traceable', True)):
                    continue
                src_id = str(entry.get('source_product_id') or '').strip()
                if not src_id:
                    continue
                try:
                    src = StageFinishedProduct.objects.select_for_update().filter(
                        production_unit=pu, id=uuid.UUID(src_id)
                    ).first()
                    if src:
                        src.status = 'CONSUMED'
                        src.consumed_by_product_id = wip.id
                        src.consumed_in_stage = stage_key
                        src.consumed_at = now_ts
                        src.save(update_fields=['status', 'consumed_by_product_id', 'consumed_in_stage', 'consumed_at'])
                except (ValueError, TypeError):
                    pass

            # Assign Unique ID (UID) right upon completion
            imm = dict(wip.immutable_fields) if isinstance(wip.immutable_fields, dict) else {}
            is_tr = bool(imm.get('is_traceable', True))
            if is_tr:
                req_prefix = str(
                    request.data.get('uid_prefix')
                    or imm.get('uid_prefix')
                    or wip.product_code
                ).strip()
                uid_val, clean_prefix, _, _ = _generate_server_timestamp_uid(pu, stage_key, req_prefix, wip.product_code)
                wip.serial_number = uid_val
                imm['uid'] = uid_val
                imm['uid_prefix'] = clean_prefix
            else:
                lot_sn, _, _, _ = _generate_server_timestamp_uid(pu, stage_key, f"LOT-{wip.product_code}", wip.product_code)
                wip.serial_number = lot_sn
                imm['uid'] = ''
            imm.pop('wip_output', None)
            wip.immutable_fields = imm

            wip.status = 'AVAILABLE'
            wip.reserved_by = ''
            wip.reserved_by_name = ''
            wip.reserved_for_stage = ''
            wip.reserved_at = None
            wip.created_at = now_ts
            wip.save(update_fields=[
                'serial_number', 'immutable_fields', 'status', 'parameter_values',
                'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at', 'created_at',
            ])
            link_pdf_attachments_to_product(pu, wip, wip.immutable_fields, wip.parameter_values)

            _log_audit(
                actor_name,
                'WIP_OUTPUT_COMPLETED',
                'StageFinishedProduct',
                wip.id,
                production_unit_id=pu.id,
                details={
                    "stage_key": stage_key,
                    "product_code": wip.product_code,
                    "uid": imm.get('uid', ''),
                    "serial_number": wip.serial_number,
                    "subcomponents_count": len(wip.bom_components or []),
                },
            )

        return JsonResponse({
            "success": True,
            "id": str(wip.id),
            "product_code": wip.product_code,
            "product_name": wip.product_name,
            "uid": imm.get('uid', ''),
            "serial_number": wip.serial_number,
            "status": wip.status,
            "message": (
                f"Completed {wip.product_name} (UID: {imm['uid']}) and moved to Finished Components."
                if imm.get('uid')
                else f"Completed {wip.product_name} and moved to Finished Components."
            ),
        })





