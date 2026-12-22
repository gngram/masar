"""Thin DRF component lifecycle views delegating to ComponentFlowService."""
from django.http import JsonResponse
from rest_framework import status
from rest_framework.views import APIView

from backend.apps.identity.models import StageFinishedProduct
from backend.masar_core.domain.enums import ComponentStatus
from backend.masar_core.managers.user_manager import UserManager
from backend.masar_core.services.component_flow_service import ComponentFlowService
from backend.masar_core.services.reservation_service import ReservationService


def _forbidden_response(request, pu_id, stage_key):
    if getattr(request, 'auth_mode', None) == 'invalid-token':
        return JsonResponse({'error': 'Unauthorized session.'}, status=status.HTTP_401_UNAUTHORIZED)
    return JsonResponse(
        {'error': f"You are not assigned to work in Work Center '{stage_key}'. Access is read-only."},
        status=status.HTTP_403_FORBIDDEN,
    )


class StageNextComponentIdView(APIView):
    def get(self, request, pu_id, stage_key):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        payload, code = ComponentFlowService.get_next_component_id(
            pu_id,
            stage_key,
            product_code=request.query_params.get('product_code') or '',
            custom_prefix=request.query_params.get('prefix') or '',
        )
        return JsonResponse(payload, status=code)


class StageAvailableInputsView(APIView):
    def get(self, request, pu_id, stage_key):
        actor_id, _ = UserManager.get_actor(request)
        can_work = UserManager.can_work_in_work_center(request, pu_id, stage_key)
        payload, code = ComponentFlowService.list_available_inputs(
            pu_id,
            stage_key,
            query=request.query_params.get('q') or '',
            actor_id=actor_id,
            can_work=can_work,
        )
        return JsonResponse(payload, status=code)


class StageReserveComponentView(APIView):
    def post(self, request, pu_id, stage_key, product_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        payload, code = ComponentFlowService.reserve_component(
            pu_id, stage_key, product_id, actor_id, actor_name
        )
        return JsonResponse(payload, status=code)


class StageReleaseComponentView(APIView):
    def post(self, request, pu_id, stage_key, product_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, _ = UserManager.get_actor(request)
        is_admin = UserManager.is_admin(request, pu_id)
        qty = request.data.get('quantity') if isinstance(request.data, dict) else None
        payload, code = ReservationService.release_reservation(
            pu_id, stage_key, product_id, actor_id, is_admin=is_admin, quantity=qty
        )
        return JsonResponse(payload, status=code)


class StageReserveQuantityView(APIView):
    def post(self, request, pu_id, stage_key):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        payload, code = ReservationService.reserve_by_quantity(
            pu_id, stage_key, request.data if isinstance(request.data, dict) else {}, actor_id, actor_name
        )
        return JsonResponse(payload, status=code)


class StageProcessingItemsView(APIView):
    def get(self, request, pu_id, stage_key):
        if not UserManager.can_view_pu(request, pu_id):
            return JsonResponse({'error': 'Access denied.'}, status=status.HTTP_403_FORBIDDEN)
        actor_id, _ = UserManager.get_actor(request)
        is_admin = UserManager.is_admin(request, pu_id)
        payload, code = ReservationService.list_processing_items(
            pu_id, stage_key, actor_id, is_admin=is_admin
        )
        return JsonResponse(payload, status=code)


class StageFinishProcessingView(APIView):
    def post(self, request, pu_id, stage_key):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        is_admin = UserManager.is_admin(request, pu_id)
        payload, code = ReservationService.finish_processing_items(
            pu_id, stage_key, request.data if isinstance(request.data, dict) else {}, actor_id, actor_name, is_admin=is_admin
        )
        return JsonResponse(payload, status=code)


class StageSaveProcessingView(APIView):
    def post(self, request, pu_id, stage_key):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, _ = UserManager.get_actor(request)
        is_admin = UserManager.is_admin(request, pu_id)
        payload, code = ReservationService.save_processing_draft(
            pu_id, stage_key, request.data if isinstance(request.data, dict) else {}, actor_id, is_admin=is_admin
        )
        return JsonResponse(payload, status=code)


class StageReworkFaultyView(APIView):
    def post(self, request, pu_id, stage_key, product_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        payload, code = ReservationService.rework_faulty_item(
            pu_id, stage_key, product_id, request.data if isinstance(request.data, dict) else {}, actor_id, actor_name
        )
        return JsonResponse(payload, status=code)


class StageFinishedProductsView(APIView):
    def get(self, request, pu_id, stage_key):
        if not UserManager.can_view_pu(request, pu_id):
            return JsonResponse({'error': 'Access denied.'}, status=status.HTTP_403_FORBIDDEN)
        can_work = UserManager.can_work_in_work_center(request, pu_id, stage_key)
        payload, code = ComponentFlowService.list_stage_products(
            pu_id, stage_key, request.query_params, can_work=can_work
        )
        return JsonResponse(payload, status=code)

    def post(self, request, pu_id, stage_key):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        is_admin = UserManager.is_admin(request, pu_id)
        payload, code = ComponentFlowService.record_finished_product(
            pu_id, stage_key, request.data, actor_id, actor_name, is_admin=is_admin
        )
        return JsonResponse(payload, status=code)


class FinishedProductDetailView(APIView):
    def get(self, request, pu_id, stage_key=None, product_id=None):
        payload, code = ComponentFlowService.get_product_detail(pu_id, product_id)
        return JsonResponse(payload, status=code)

    def put(self, request, pu_id, stage_key=None, product_id=None):
        p = ComponentFlowService._find_product(pu_id, product_id)
        if not p:
            return JsonResponse({'error': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
        if p.status == ComponentStatus.DROPPED:
            return JsonResponse({'error': 'Dropped faulty components cannot be modified.'}, status=status.HTTP_409_CONFLICT)
        target_stage_key = stage_key or p.stage_key
        if not UserManager.can_work_in_work_center(request, pu_id, target_stage_key):
            return _forbidden_response(request, pu_id, target_stage_key)
        payload, code = ComponentFlowService.update_product_detail(p, target_stage_key, request.data)
        return JsonResponse(payload, status=code)


class FinishedProductBoMView(APIView):
    def get(self, request, pu_id, product_id):
        payload, code = ComponentFlowService.get_product_bom_chain(pu_id, product_id)
        return JsonResponse(payload, status=code)


class InspectProductView(APIView):
    def post(self, request, pu_id, product_id):
        p = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=product_id).first()
        if not p:
            return JsonResponse({'error': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
        if not UserManager.can_work_in_work_center(request, pu_id, p.stage_key):
            return _forbidden_response(request, pu_id, p.stage_key)
        _, actor_name = UserManager.get_actor(request)
        payload, code = ComponentFlowService.inspect_product(p, request.data, actor_name)
        return JsonResponse(payload, status=code)


class DropFaultyProductView(APIView):
    def post(self, request, pu_id, product_id, stage_key=None):
        p = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=product_id).first()
        if not p:
            return JsonResponse({'error': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
        if p.status == ComponentStatus.DROPPED:
            return JsonResponse({'error': 'Dropped faulty components cannot be modified.'}, status=status.HTTP_409_CONFLICT)
        target_stage_key = stage_key or p.stage_key
        if not UserManager.can_work_in_work_center(request, pu_id, target_stage_key):
            return _forbidden_response(request, pu_id, target_stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        payload, code = ComponentFlowService.drop_faulty_product(
            p, target_stage_key, request.data, actor_id, actor_name
        )
        return JsonResponse(payload, status=code)


class ResolveFaultyProductView(APIView):
    def post(self, request, pu_id, product_id, stage_key=None):
        p = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=product_id).first()
        if not p:
            return JsonResponse({'error': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
        if not UserManager.can_work_in_work_center(request, pu_id, p.stage_key):
            return _forbidden_response(request, pu_id, p.stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        payload, code = ComponentFlowService.resolve_faulty_product(
            p, request.data, actor_id, actor_name
        )
        return JsonResponse(payload, status=code)


class StageReplaceInputComponentView(APIView):
    def post(self, request, pu_id, stage_key, product_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        payload, code = ComponentFlowService.replace_input_component(
            pu_id, stage_key, product_id, request.data, actor_id, actor_name
        )
        return JsonResponse(payload, status=code)


class StageDiscardInputAsFaultyView(APIView):
    def post(self, request, pu_id, stage_key, product_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        payload, code = ComponentFlowService.discard_input_as_faulty(
            pu_id, stage_key, product_id, request.data, actor_id, actor_name
        )
        return JsonResponse(payload, status=code)


class RecordStageParametersView(APIView):
    def post(self, request, pu_id, stage_key):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        _, actor_name = UserManager.get_actor(request)
        payload, code = ComponentFlowService.record_stage_parameters(
            pu_id, stage_key, request.data, actor_name
        )
        return JsonResponse(payload, status=code)


class StageAttachSubcomponentView(APIView):
    """Attach/consume a reserved (or upstream available) component in-place onto a traceable serial."""
    def post(self, request, pu_id, stage_key, product_id):
        if not UserManager.can_work_in_work_center(request, pu_id, stage_key):
            return _forbidden_response(request, pu_id, stage_key)
        actor_id, actor_name = UserManager.get_actor(request)
        payload, code = ReservationService.attach_subcomponent(
            pu_id, stage_key, product_id, request.data, actor_id, actor_name
        )
        return JsonResponse(payload, status=code)
