import uuid
from django.utils import timezone
from django.http import JsonResponse
from rest_framework.views import APIView
from rest_framework import status
from backend.apps.production.models import ProductionUnit, BuildOrder

def api_response(success=True, data=None, error=None, status_code=200):
    payload = {"success": success}
    if data is not None:
        payload["data"] = data
    if error is not None:
        payload["error"] = error
    return JsonResponse(payload, status=status_code)

def _parse_pu_uuid(raw_pu_id):
    if not raw_pu_id:
        return None, False
    try:
        return uuid.UUID(str(raw_pu_id)), True
    except (ValueError, TypeError):
        return None, True


def serialize_unit(u):
    return {
        "id": str(u.id),
        "production_unit_id": str(u.production_unit_id) if u.production_unit_id else None,
        "serial_number": u.serial_number,
        "unit_type": u.unit_type,
        "system_set_id": u.system_set_id,
        "paired_peer_serial": u.paired_peer_serial,
        "product_baseline": u.product_baseline,
        "hw_revision": u.hw_revision,
        "mechanical_revision": u.mechanical_revision,
        "sw_version": u.sw_version,
        "fw_version": u.fw_version,
        "fw_checksum_sha256": u.fw_checksum_sha256,
        "critical_components": u.critical_components,
        "deviations": u.deviations,
        "rework_history": u.rework_history,
        "inspection_records": u.inspection_records,
        "test_executions": u.test_executions,
        "release_status": u.release_status,
        "created_at": u.created_at.isoformat(),
        "updated_at": u.updated_at.isoformat(),
    }

class ProductionUnitListView(APIView):
    def get(self, request):
        units = ProductionUnit.objects.all().order_by('-created_at')
        pu_uuid, has_filter = _parse_pu_uuid(request.query_params.get('pu_id') or request.query_params.get('pu'))
        if has_filter:
            units = units.filter(production_unit_id=pu_uuid) if pu_uuid else units.none()
        unit_type = request.query_params.get('unit_type')
        if unit_type:
            units = units.filter(unit_type=unit_type)
        return api_response(data=[serialize_unit(u) for u in units])

    def post(self, request):
        d = request.data
        sn = d.get('serial_number')
        ut = d.get('unit_type')
        if not sn or not ut:
            return api_response(success=False, error="serial_number and unit_type are required", status_code=status.HTTP_400_BAD_REQUEST)

        if ProductionUnit.objects.filter(serial_number=sn).exists():
            return api_response(success=False, error="unit serial number already exists", status_code=status.HTTP_409_CONFLICT)

        pu_uuid, _ = _parse_pu_uuid(d.get('production_unit_id') or d.get('pu_id'))
        unit = ProductionUnit.objects.create(
            production_unit_id=pu_uuid,
            serial_number=sn,
            unit_type=ut,
            product_baseline=d.get('product_baseline', {}),
            hw_revision=d.get('hw_revision', 'REV-3.2-A'),
            mechanical_revision=d.get('mechanical_revision', 'MECH-ENC-IP67-R2'),
            sw_version=d.get('sw_version', 'v2.4.1'),
            fw_version=d.get('fw_version', 'v4.1.0-sec'),
            fw_checksum_sha256=d.get('fw_checksum_sha256', ''),
            critical_components=d.get('critical_components', []),
            release_status=d.get('release_status', 'IN_ASSEMBLY')
        )
        return api_response(data=serialize_unit(unit), status_code=status.HTTP_201_CREATED)

class ProductionUnitDetailView(APIView):
    def get(self, request, unit_id):
        u = ProductionUnit.objects.filter(id=unit_id).first()
        if not u:
            return api_response(success=False, error="Production unit not found", status_code=status.HTTP_404_NOT_FOUND)
        return api_response(data=serialize_unit(u))

class PairUnitsView(APIView):
    def post(self, request):
        primary_unit_id = request.data.get('primary_unit_id')
        peer_unit_id = request.data.get('peer_unit_id')
        system_set_id = request.data.get('system_set_id', '').strip()

        if not primary_unit_id or not peer_unit_id or not system_set_id:
            return api_response(
                success=False,
                error="primary_unit_id, peer_unit_id, and system_set_id are required",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        primary = ProductionUnit.objects.filter(id=primary_unit_id).first()
        peer = ProductionUnit.objects.filter(id=peer_unit_id).first()

        if not primary or not peer:
            return api_response(success=False, error="One or both units not found", status_code=status.HTTP_404_NOT_FOUND)

        if primary.id == peer.id:
            return api_response(success=False, error="Cannot pair a unit with itself", status_code=status.HTTP_400_BAD_REQUEST)

        primary.pair_with(peer, system_set_id)
        return api_response(data={"message": "Units paired successfully", "system_set_id": system_set_id})

class UnpairUnitView(APIView):
    def post(self, request, unit_id):
        unit = ProductionUnit.objects.filter(id=unit_id).first()
        if not unit:
            return api_response(success=False, error="Unit not found", status_code=status.HTTP_404_NOT_FOUND)

        peer = None
        if unit.paired_peer_serial:
            peer = ProductionUnit.objects.filter(serial_number=unit.paired_peer_serial).first()
        unit.unpair(peer)
        return api_response(data={"message": "Unit unpaired successfully"})

class AddReworkView(APIView):
    def post(self, request, unit_id):
        unit = ProductionUnit.objects.filter(id=unit_id).first()
        if not unit:
            return api_response(success=False, error="Unit not found", status_code=status.HTTP_404_NOT_FOUND)

        rework = {
            "id": str(uuid.uuid4()),
            "rework_ticket": request.data.get('rework_ticket', f"RWK-{uuid.uuid4().hex[:6].upper()}"),
            "description": request.data.get('description', ''),
            "action_taken": request.data.get('action_taken', ''),
            "before_status": request.data.get('before_status', ''),
            "after_status": request.data.get('after_status', ''),
            "technician": request.data.get('technician', 'Technician'),
            "rework_date": timezone.now().isoformat()
        }
        unit.rework_history.append(rework)
        unit.save()
        return api_response(data={"message": "Rework recorded", "rework": rework})

class AddDeviationView(APIView):
    def post(self, request, unit_id):
        unit = ProductionUnit.objects.filter(id=unit_id).first()
        if not unit:
            return api_response(success=False, error="Unit not found", status_code=status.HTTP_404_NOT_FOUND)

        deviation = {
            "id": str(uuid.uuid4()),
            "deviation_ref": request.data.get('deviation_ref', f"DEV-{uuid.uuid4().hex[:6].upper()}"),
            "description": request.data.get('description', ''),
            "reason": request.data.get('reason', ''),
            "approved_by": request.data.get('approved_by', 'Lead Architect'),
            "approval_date": timezone.now().isoformat(),
            "status": "APPROVED"
        }
        unit.deviations.append(deviation)
        unit.save()
        return api_response(data={"message": "Deviation recorded", "deviation": deviation})

class AddTestExecutionView(APIView):
    def post(self, request, unit_id):
        unit = ProductionUnit.objects.filter(id=unit_id).first()
        if not unit:
            return api_response(success=False, error="Unit not found", status_code=status.HTTP_404_NOT_FOUND)

        passed = bool(request.data.get('passed', True))
        test = {
            "id": str(uuid.uuid4()),
            "test_procedure_rev": request.data.get('test_procedure_rev', 'PROC-FAT-REV-3'),
            "test_date": timezone.now().isoformat(),
            "passed": passed,
            "metrics": request.data.get('metrics', {}),
            "test_report_id": request.data.get('test_report_id', f"TR-{uuid.uuid4().hex[:6].upper()}"),
            "test_report_revision": request.data.get('test_report_revision', 'Rev 1.0'),
            "report_url": request.data.get('report_url', ''),
            "operator": request.data.get('operator', 'QA Officer')
        }
        unit.test_executions.append(test)
        unit.release_status = 'TEST_PASSED' if passed else 'QUARANTINED'
        unit.save()
        return api_response(data={"message": "Test execution recorded", "test": test})

class BuildOrderListView(APIView):
    def get(self, request):
        orders = BuildOrder.objects.all().order_by('-created_at')
        res = []
        for bo in orders:
            res.append({
                "id": str(bo.id),
                "reference": bo.reference,
                "title": bo.title,
                "bom_component": (
                    {"id": str(bo.bom_component.id), "name": bo.bom_component.component_name, "code": bo.bom_component.component_id}
                    if bo.bom_component else None
                ),
                "quantity": bo.quantity,
                "status": bo.status,
                "created_at": bo.created_at.isoformat()
            })
        return api_response(data=res)

    def post(self, request):
        d = request.data
        ref = d.get('reference') or f"BO-{uuid.uuid4().hex[:6].upper()}"
        bo = BuildOrder.objects.create(
            reference=ref,
            title=d.get('title', 'Assembly Build Run'),
            quantity=float(d.get('quantity', 1.0)),
            status=d.get('status', 'PENDING'),
            notes=d.get('notes', '')
        )
        return api_response(data={"id": str(bo.id), "reference": bo.reference}, status_code=status.HTTP_201_CREATED)

class ProductionStatusCardView(APIView):
    def get(self, request):
        from django.db import models as dj_models
        from backend.apps.identity.models import PipelineStage, StageFinishedProduct, StageRole

        units = ProductionUnit.objects.all().order_by('-created_at')
        pu_uuid, has_filter = _parse_pu_uuid(request.query_params.get('pu_id') or request.query_params.get('pu'))
        if has_filter:
            units = units.filter(production_unit_id=pu_uuid) if pu_uuid else units.none()
        unit_type_counts = {}
        for u in units:
            utype = (u.unit_type or 'UNSPECIFIED').strip()
            unit_type_counts[utype] = unit_type_counts.get(utype, 0) + 1
        paired = len(set(u.system_set_id for u in units if u.system_set_id))
        reworks = sum(1 for u in units if len(u.rework_history) > 0)
        deviations = sum(len(u.deviations) for u in units)

        # Generic PU-scoped pipeline unit availability & final-stage released outputs
        if has_filter and not pu_uuid:
            all_stages = []
            stage_prods_qs = StageFinishedProduct.objects.none()
        elif pu_uuid:
            all_stages = list(PipelineStage.objects.filter(production_unit_id=pu_uuid).order_by('sequence_num', 'id'))
            stage_prods_qs = StageFinishedProduct.objects.filter(production_unit_id=pu_uuid).exclude(status='DROPPED')
        else:
            all_stages = list(PipelineStage.objects.all().order_by('sequence_num', 'id'))
            stage_prods_qs = StageFinishedProduct.objects.exclude(status='DROPPED')

        parent_meta = {}
        for st in all_stages:
            if st.is_division:
                parent_meta[st.stage_key] = (st.sequence_num, st.name)

        work_centers = [st for st in all_stages if st.is_work_center]
        op_stages = work_centers
        op_stages.sort(
            key=lambda s: (
                parent_meta.get(s.parent_stage_key, (s.sequence_num, ''))[0] if s.parent_stage_key else s.sequence_num,
                1 if s.parent_stage_key else 0,
                s.sequence_num,
                str(s.id),
            )
        )

        # Determine final operational stage (explicit RELEASE role if configured, else final stage in sequence)
        release_stages = [st for st in op_stages if st.resolve_stage_role() == StageRole.RELEASE]
        final_stage_obj = release_stages[-1] if release_stages else (op_stages[-1] if op_stages else None)

        agg_rows = stage_prods_qs.values('stage_key').annotate(
            available=dj_models.Count(
                'id',
                filter=(
                    dj_models.Q(status__in=['AVAILABLE', 'DONE', 'COMPLETED', 'INSPECTED', 'RELEASED'])
                    & ~dj_models.Q(inspection_status='FAULTY')
                ),
            ),
            reserved=dj_models.Count(
                'id',
                filter=(
                    dj_models.Q(status__in=['RESERVED', 'IN_PROGRESS', 'WIP', 'PENDING_INSPECTION', 'QUALITY_CHECK'])
                    & ~dj_models.Q(inspection_status='FAULTY')
                ),
            ),
            faulty=dj_models.Count(
                'id',
                filter=(dj_models.Q(inspection_status='FAULTY') | dj_models.Q(status='REJECTED')),
            ),
            conforming=dj_models.Count(
                'id',
                filter=~(dj_models.Q(inspection_status='FAULTY') | dj_models.Q(status='REJECTED')),
            ),
            total=dj_models.Count('id'),
        )
        agg_by_key = {r['stage_key']: r for r in agg_rows}

        unit_availability = []
        total_available = 0
        total_faulty = 0
        for idx, st in enumerate(op_stages, start=1):
            row = agg_by_key.get(st.stage_key, {})
            avail = row.get('available', 0)
            resv = row.get('reserved', 0)
            flt = row.get('faulty', 0)
            total_available += avail
            total_faulty += flt
            parent_name = parent_meta.get(st.parent_stage_key, (0, ''))[1] if st.parent_stage_key else ''
            is_final = bool(final_stage_obj and st.id == final_stage_obj.id)
            unit_availability.append({
                "order": idx,
                "stage_key": st.stage_key,
                "name": st.name,
                "description": st.description or "",
                "sequence_num": st.sequence_num,
                "parent_stage_key": st.parent_stage_key or "",
                "parent_name": parent_name,
                "stage_role": st.resolve_stage_role(),
                "is_final_stage": is_final,
                "available_count": avail,
                "reserved_count": resv,
                "faulty_count": flt,
                "total_active_count": row.get('total', 0),
            })

        final_stage_released_count = 0
        final_stage_outputs = []
        final_stage_meta = None
        if final_stage_obj:
            final_stage_meta = {
                "stage_key": final_stage_obj.stage_key,
                "name": final_stage_obj.name,
                "sequence_num": final_stage_obj.sequence_num,
            }
            final_qs = stage_prods_qs.filter(
                stage_key=final_stage_obj.stage_key
            ).exclude(
                dj_models.Q(inspection_status='FAULTY') | dj_models.Q(status='REJECTED')
            ).order_by('-created_at')
            final_stage_released_count = final_qs.count()
            final_stage_outputs = [
                {
                    "id": str(p.id),
                    "serial_number": p.serial_number,
                    "product_code": p.product_code,
                    "product_name": p.product_name,
                    "status": p.status,
                    "inspection_status": p.inspection_status,
                    "created_by": p.created_by,
                    "created_at": p.created_at.isoformat(),
                }
                for p in final_qs[:100]
            ]

        from backend.masar_core.domain.status import ProductionStatus
        status_summary = ProductionStatus(production_unit_id=str(pu_uuid) if pu_uuid else None).to_dict()

        return api_response(data={
            "production_unit_id": str(pu_uuid) if pu_uuid else None,
            "summary": status_summary,
            "final_stage": final_stage_meta,
            "final_stage_released_count": final_stage_released_count,
            "units_released": final_stage_released_count,
            "total_available_components": total_available,
            "total_faulty_components": total_faulty,
            "total_operational_units": len(op_stages),
            "unit_availability": unit_availability,
            "final_stage_outputs": final_stage_outputs,
            "units": [serialize_unit(u) for u in units],
            "total_units": len(units),
            "unit_type_counts": unit_type_counts,
            "total_paired_sets": paired,
            "units_under_rework": reworks,
            "active_deviations": deviations,
        })
