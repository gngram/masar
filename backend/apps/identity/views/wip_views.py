"""Thin DRF WIP output views delegating to WipService."""
from django.http import JsonResponse
from rest_framework import status
from rest_framework.views import APIView

from backend.apps.identity.views.component_views import _forbidden_response
from backend.masar_core.managers.user_manager import UserManager
from backend.masar_core.services.wip_service import WipService


class StageWipOutputsView(APIView):
    def get(self, request, pu_id, stage_key):
        if not UserManager.can_view_pu(request, pu_id):
            return JsonResponse({'error': 'Access denied.'}, status=status.HTTP_403_FORBIDDEN)
        actor_id, _ = UserManager.get_actor(request)
        is_admin = UserManager.is_admin(request, pu_id)
        payload, code = WipService.list_wips(pu_id, stage_key, actor_id, is_admin=is_admin)
        return JsonResponse(payload, status=code)

    def post(self, request, pu_id, stage_key):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        payload, code = WipService.start_wip(pu_id, stage_key, request.data, actor_id, actor_name)
        return JsonResponse(payload, status=code)


class StageWipOutputDetailView(APIView):
    def get(self, request, pu_id, stage_key, wip_id):
        actor_id, _ = UserManager.get_actor(request)
        is_admin = UserManager.is_admin(request, pu_id)
        payload, code = WipService.get_wip(pu_id, stage_key, wip_id, actor_id, is_admin=is_admin)
        return JsonResponse(payload, status=code)

    def _update(self, request, pu_id, stage_key, wip_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, _ = UserManager.get_actor(request)
        payload, code = WipService.update_wip(pu_id, stage_key, wip_id, request.data, actor_id)
        return JsonResponse(payload, status=code)

    def put(self, request, pu_id, stage_key, wip_id):
        return self._update(request, pu_id, stage_key, wip_id)

    def patch(self, request, pu_id, stage_key, wip_id):
        return self._update(request, pu_id, stage_key, wip_id)

    def delete(self, request, pu_id, stage_key, wip_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, _ = UserManager.get_actor(request)
        payload, code = WipService.cancel_wip(pu_id, stage_key, wip_id, actor_id)
        return JsonResponse(payload, status=code)


class StageWipSubcomponentsView(APIView):
    def post(self, request, pu_id, stage_key, wip_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        payload, code = WipService.bind_subcomponent(
            pu_id, stage_key, wip_id, request.data, actor_id, actor_name
        )
        return JsonResponse(payload, status=code)

    def delete(self, request, pu_id, stage_key, wip_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        src_id = request.query_params.get('source_product_id') or request.data.get('source_product_id') or ''
        actor_id, _ = UserManager.get_actor(request)
        payload, code = WipService.remove_subcomponent(pu_id, stage_key, wip_id, src_id, actor_id)
        return JsonResponse(payload, status=code)


class StageWipFinishView(APIView):
    def post(self, request, pu_id, stage_key, wip_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, _ = UserManager.get_actor(request)
        payload, code = WipService.finish_wip(pu_id, stage_key, wip_id, request.data, actor_id)
        return JsonResponse(payload, status=code)
