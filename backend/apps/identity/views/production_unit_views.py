"""Thin DRF Production Unit views delegating to ProductionUnitDomain & DatabaseManager."""
from django.conf import settings
from django.db.models import Count
from django.http import JsonResponse
from rest_framework import status
from rest_framework.views import APIView

from backend.apps.identity.models import ProductionUnit, UserRole
from backend.masar_core.domain.enums import AuditAction
from backend.masar_core.domain.production_unit import ProductionUnitDomain
from backend.masar_core.managers.database_manager import DatabaseManager
from backend.masar_core.managers.pu_db_context import PuDbContext
from backend.masar_core.managers.user_manager import UserManager


def _get_pu_user_counts(pu_ids):
    if not pu_ids:
        return {}
    rows = (
        UserRole.objects.filter(production_unit_id__in=pu_ids)
        .values('production_unit_id')
        .annotate(cnt=Count('user_id', distinct=True))
    )
    return {str(r['production_unit_id']): r['cnt'] for r in rows}


class DedicatedProductionUnitsView(APIView):
    def get(self, request):
        pus = list(ProductionUnit.objects.all().order_by('code'))
        counts = _get_pu_user_counts([pu.id for pu in pus])
        res = [
            ProductionUnitDomain.from_model(pu).to_dict(user_count=counts.get(str(pu.id), 0))
            for pu in pus
        ]
        return JsonResponse({'production_units': res, 'data': res})

    def post(self, request):
        if not UserManager.is_admin(request):
            return JsonResponse({'error': 'Server Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        code = str(request.data.get('code', '')).strip()
        name = str(request.data.get('name', '')).strip()
        description = str(request.data.get('description', '')).strip()
        if not code or not name:
            return JsonResponse({'error': 'Code and name are required'}, status=status.HTTP_400_BAD_REQUEST)
        with DatabaseManager.atomic(using='default'):
            pu, created = ProductionUnit.objects.using('default').get_or_create(
                code=code,
                defaults={'name': name, 'description': description},
            )
        if created:
            if not getattr(settings, 'IS_TESTING', False):
                alias = DatabaseManager.register_pu_database(pu, migrate=True)
                with PuDbContext.use(alias, pu_id=str(pu.id)):
                    ProductionUnitDomain.provision_from_template(pu)
            else:
                ProductionUnitDomain.provision_from_template(pu)
        actor_id, _ = UserManager.get_actor(request)
        UserManager.log_audit(actor_id, AuditAction.CREATE_PRODUCTION_UNIT, 'ProductionUnit', str(pu.id), pu.id, {'code': pu.code})
        return JsonResponse(ProductionUnitDomain.from_model(pu).to_dict(), status=status.HTTP_201_CREATED)


class ProductionUnitDetailView(APIView):
    def get(self, request, pu_id):
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        counts = _get_pu_user_counts([pu.id])
        return JsonResponse(ProductionUnitDomain.from_model(pu).to_dict(user_count=counts.get(str(pu.id), 0)))

    def _update(self, request, pu_id, partial=False):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)

        has_code = 'code' in request.data
        has_name = 'name' in request.data
        has_desc = 'description' in request.data

        new_code = str(request.data.get('code', '')).strip() if (not partial or has_code) else pu.code
        new_name = str(request.data.get('name', '')).strip() if (not partial or has_name) else pu.name
        if not new_code or not new_name:
            return JsonResponse({'error': 'Code and name are required'}, status=status.HTTP_400_BAD_REQUEST)
        if len(new_code) > 64 or len(new_name) > 255:
            return JsonResponse({'error': 'Production unit code/name exceeds maximum length'}, status=status.HTTP_400_BAD_REQUEST)
        if ProductionUnit.objects.filter(code__iexact=new_code).exclude(id=pu.id).exists():
            return JsonResponse({'error': f"Production unit code '{new_code}' is already in use"}, status=status.HTTP_409_CONFLICT)

        old_code = pu.code
        with DatabaseManager.atomic(using='default'):
            pu.code = new_code
            pu.name = new_name
            if has_desc:
                pu.description = str(request.data.get('description', '')).strip()
            pu.save(update_fields=['code', 'name', 'description'])
        if old_code != new_code:
            DatabaseManager.rename_pu_database(old_code, pu)

        actor_id, _ = UserManager.get_actor(request)
        UserManager.log_audit(actor_id, AuditAction.UPDATE_PRODUCTION_UNIT, 'ProductionUnit', str(pu.id), pu.id, {'code': pu.code})
        return JsonResponse(ProductionUnitDomain.from_model(pu).to_dict())

    def put(self, request, pu_id):
        return self._update(request, pu_id, partial=False)

    def patch(self, request, pu_id):
        return self._update(request, pu_id, partial=True)

    def delete(self, request, pu_id):
        if not UserManager.is_admin(request):
            return JsonResponse({'error': 'Server Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        actor_id, _ = UserManager.get_actor(request)
        pu = ProductionUnit.objects.using('default').filter(id=pu_id).first()
        if pu:
            DatabaseManager.delete_pu_database(pu)
            pu.delete()
        UserManager.log_audit(actor_id, AuditAction.DELETE_PRODUCTION_UNIT, 'ProductionUnit', str(pu_id))
        return JsonResponse({'message': 'Production unit deleted successfully'})


class MyProductionUnitsView(APIView):
    def get(self, request):
        if getattr(request, 'auth_mode', None) == 'invalid-token':
            return JsonResponse({'error': 'Unauthorized or revoked session'}, status=status.HTTP_401_UNAUTHORIZED)
        user = getattr(request, 'current_user', None)
        is_admin = UserManager.is_admin(request)
        if user and not is_admin:
            pu_ids = UserRole.objects.filter(user=user).values_list('production_unit_id', flat=True).distinct()
            pus = ProductionUnit.objects.filter(id__in=pu_ids).order_by('code')
        else:
            pus = ProductionUnit.objects.all().order_by('code')
        pus = list(pus)
        counts = _get_pu_user_counts([pu.id for pu in pus])
        res = [
            ProductionUnitDomain.from_model(pu).to_dict(user_count=counts.get(str(pu.id), 0))
            for pu in pus
        ]
        return JsonResponse({'production_units': res, 'data': res})
