"""Thin DRF Parameter views delegating to Parameter and ParameterTypeRegistry."""
from django.http import JsonResponse
from rest_framework import status
from rest_framework.views import APIView

from backend.apps.identity.models import PipelineStage, ProductionUnit, TrackingParameter
from backend.masar_core.domain.enums import ParameterDataType
from backend.masar_core.domain.parameter import Parameter, ParameterTypeRegistry
from backend.masar_core.managers.user_manager import UserManager


class TrackingParametersView(APIView):
    def get(self, request, pu_id):
        params = TrackingParameter.objects.filter(production_unit_id=pu_id).order_by('name')
        res = [Parameter.from_model(p).to_dict() for p in params]
        return JsonResponse({
            'parameters': res,
            'data': res,
            'supported_types': [t.to_dict() for t in ParameterTypeRegistry.all()],
        })

    def post(self, request, pu_id):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return JsonResponse({'error': 'Production unit not found'}, status=status.HTTP_404_NOT_FOUND)
        param_key = str(request.data.get('param_key') or request.data.get('property_key') or '').strip().lower()
        name = str(request.data.get('name') or request.data.get('property_name') or '').strip()
        if not param_key or not name:
            return JsonResponse({'error': 'param_key and name are required.'}, status=status.HTTP_400_BAD_REQUEST)
        dtype = str(request.data.get('data_type') or ParameterDataType.TEXT).strip().upper()
        if not ParameterTypeRegistry.is_valid(dtype):
            return JsonResponse({'error': f"Invalid data_type '{dtype}'."}, status=status.HTTP_400_BAD_REQUEST)
        p, _ = TrackingParameter.objects.update_or_create(
            production_unit=pu,
            param_key=param_key,
            param_type=str(request.data.get('param_type') or 'COMPONENT_PROPERTY').strip().upper(),
            defaults={
                'name': name,
                'unit': '' if dtype == ParameterDataType.PDF else str(request.data.get('unit') or ''),
                'data_type': dtype,
                'default_value': '' if dtype == ParameterDataType.PDF else str(request.data.get('default_value') or ''),
                'is_critical': bool(request.data.get('is_critical', False)),
                'is_required': bool(request.data.get('is_required', False)),
                'description': str(request.data.get('description') or ''),
                'options': list(request.data.get('options') or []) if ParameterTypeRegistry.get(dtype).requires_options else [],
            },
        )
        return JsonResponse(Parameter.from_model(p).to_dict(), status=status.HTTP_201_CREATED)


class TrackingParameterDetailView(APIView):
    def get(self, request, pu_id, param_key):
        p = TrackingParameter.objects.filter(production_unit_id=pu_id, param_key=param_key).first()
        if not p:
            return JsonResponse({'error': 'Parameter not found'}, status=status.HTTP_404_NOT_FOUND)
        return JsonResponse(Parameter.from_model(p).to_dict())

    def put(self, request, pu_id, param_key):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        p = TrackingParameter.objects.filter(production_unit_id=pu_id, param_key=param_key).first()
        if not p:
            return JsonResponse({'error': 'Parameter not found'}, status=status.HTTP_404_NOT_FOUND)
        if 'name' in request.data:
            p.name = str(request.data['name']).strip()
        if 'data_type' in request.data:
            dt = str(request.data['data_type']).strip().upper()
            if not ParameterTypeRegistry.is_valid(dt):
                return JsonResponse({'error': f"Invalid data_type '{dt}'."}, status=status.HTTP_400_BAD_REQUEST)
            p.data_type = dt
        for field in ('unit', 'default_value', 'description'):
            if field in request.data:
                setattr(p, field, str(request.data[field] or ''))
        for bfield in ('is_critical', 'is_required'):
            if bfield in request.data:
                setattr(p, bfield, bool(request.data[bfield]))
        if 'options' in request.data and isinstance(request.data['options'], list):
            p.options = request.data['options']
        p.save()
        return JsonResponse(Parameter.from_model(p).to_dict())

    def delete(self, request, pu_id, param_key):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        TrackingParameter.objects.filter(production_unit_id=pu_id, param_key=param_key).delete()
        return JsonResponse({'message': 'Parameter deleted'})


class StageParametersView(APIView):
    def get(self, request, pu_id, stage_key):
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        if not stage:
            return JsonResponse({'error': 'Work unit not found'}, status=status.HTTP_404_NOT_FOUND)
        if stage.is_division:
            return JsonResponse({'parameter_keys': [], 'mutable_parameters': [], 'parameters': [], 'data': []})
        keys = stage.assigned_parameters or []
        param_map = {
            p.param_key: Parameter.from_model(p).to_dict()
            for p in TrackingParameter.objects.filter(production_unit_id=pu_id, param_key__in=keys)
        }
        res = [
            param_map.get(k, {
                'param_key': k, 'name': k, 'unit': '', 'data_type': ParameterDataType.TEXT,
                'default_value': '', 'is_critical': False, 'is_required': False, 'options': [],
            })
            for k in keys
        ]
        return JsonResponse({
            'parameter_keys': keys,
            'mutable_parameters': stage.mutable_parameters or [],
            'parameters': res,
            'data': res,
        })

    def post(self, request, pu_id, stage_key):
        if not UserManager.is_admin(request, pu_id):
            return JsonResponse({'error': 'Admin privileges required.'}, status=status.HTTP_403_FORBIDDEN)
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        if not stage:
            return JsonResponse({'error': 'Work unit not found'}, status=status.HTTP_404_NOT_FOUND)
        if stage.is_division:
            return JsonResponse(
                {'error': 'Divisions coordinate Work Centers and cannot track parameters.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        stage.assigned_parameters = list(request.data.get('parameter_keys', []))
        if 'mutable_parameters' in request.data:
            stage.mutable_parameters = list(request.data.get('mutable_parameters', []))
        stage.save(update_fields=['assigned_parameters', 'mutable_parameters'])
        return JsonResponse({
            'stage_key': stage.stage_key,
            'assigned_parameters': stage.assigned_parameters,
            'mutable_parameters': stage.mutable_parameters,
        })
