"""ReservationService — quantity-based component reservation, partial batch splitting,
first-unit Master BoM intake processing, and mandatory-parameter gated completion.

Mirrored 1:1 by frontend/js/services/ReservationService.js.
All methods return `(payload_dict, http_status_int)` so DRF views remain thin.
"""
import uuid
from datetime import datetime, timezone as dt_timezone

from django.db import models
from django.utils import timezone

from backend.apps.identity.models import (
    MasterBomComponent,
    PipelineStage,
    ProductionUnit,
    StageFinishedProduct,
    TrackingParameter,
)
from backend.masar_core.domain.component import (
    TrackedComponent,
    format_qty,
    parse_qty,
)
from backend.masar_core.domain.enums import (
    AuditAction,
    ComponentStatus,
    InspectionStatus,
)
from backend.masar_core.domain.parameter import Parameter
from backend.masar_core.domain.production_unit import ProductionUnitDomain
from backend.masar_core.domain.work_centers import WorkCenterFactory
from backend.masar_core.managers.database_manager import DatabaseManager
from backend.masar_core.managers.file_manager import FileManager
from backend.masar_core.managers.user_manager import UserManager
from backend.masar_core.services.component_flow_service import ComponentFlowService
from backend.masar_core.services.wip_service import WipService


class ReservationService:
    """Domain service orchestrating quantity-only reservation and Processing -> Finished transitions."""

    @staticmethod
    def _is_first_work_center(pu, stage) -> bool:
        if not pu or not stage or stage.is_division:
            return False
        first_key = ProductionUnitDomain.get_first_work_center_key(pu)
        return stage.stage_key == first_key

    @staticmethod
    def _is_intake_wip(prod) -> bool:
        imm = prod.immutable_fields if isinstance(prod.immutable_fields, dict) else {}
        return prod.status == ComponentStatus.WIP and bool(imm.get('intake_wip'))

    @staticmethod
    def _owner_matches(prod, actor_id: str, is_admin: bool = False) -> bool:
        if is_admin:
            return True
        owner = str(prod.reserved_by or '').strip().lower()
        if not owner:
            return True
        return bool(actor_id) and owner == str(actor_id).strip().lower()

    @staticmethod
    def _serialize_processing_item(prod, stage_names: dict[str, str], is_intake_wip: bool = False) -> dict:
        tc = TrackedComponent.from_model(prod)
        imm = tc.immutable_fields
        pvals = tc.parameter_values
        icid = imm.get('internal_component_id') or pvals.get('internal_component_id') or ''
        return {
            'id': str(prod.id),
            'item_code': prod.product_code,
            'product_code': prod.product_code,
            'name': prod.product_name,
            'product_name': prod.product_name,
            'serial_number': prod.serial_number,
            'uid': prod.serial_number,
            'internal_component_id': str(icid),
            'stage_key': prod.stage_key,
            'stage_name': 'Master BoM' if is_intake_wip else stage_names.get(prod.stage_key, prod.stage_key),
            'source_type': 'BOM_INTAKE' if is_intake_wip else 'PREVIOUS_STAGE',
            'intake_wip': is_intake_wip,
            'status': prod.status,
            'inspection_status': prod.inspection_status,
            'is_traceable': tc.is_traceable,
            'unit': tc.unit,
            'quantity': format_qty(tc.quantity),
            'quantity_num': tc.quantity,
            'initial_quantity': format_qty(imm.get('initial_quantity', tc.quantity)),
            'immutable_fields': imm,
            'parameter_values': pvals,
            'reserved_by': prod.reserved_by or '',
            'reserved_by_name': prod.reserved_by_name or '',
            'reserved_for_stage': prod.reserved_for_stage or '',
            'reserved_at': prod.reserved_at.isoformat() if prod.reserved_at else None,
            'reserved_by_me': True,
            'created_by': prod.created_by,
            'created_at': prod.created_at.isoformat() if prod.created_at else None,
        }

    @classmethod
    def list_processing_items(cls, pu_id, stage_key: str, actor_id: str, is_admin: bool = False) -> tuple[dict, int]:
        """Return unified Processing tab data: assembly WIPs + operator's intake/reserved items."""
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Production unit or Work Center not found.'}, 404

        is_first = cls._is_first_work_center(pu, stage)
        wc = WorkCenterFactory.from_model(stage, is_first_work_center=is_first)
        defined_outputs = wc.get_defined_outputs()
        stage_names = {s.stage_key: s.name for s in PipelineStage.objects.filter(production_unit=pu)}

        # 1. WIP records in this stage (split into assembly WIP outputs vs first-unit intake WIP items)
        stage_wips = list(
            StageFinishedProduct.objects.filter(
                production_unit=pu,
                stage_key=stage_key,
                status=ComponentStatus.WIP,
            ).order_by('-created_at', 'id')
        )
        wip_outputs = []
        intake_items = []
        for w in stage_wips:
            if not cls._owner_matches(w, actor_id, is_admin=is_admin):
                continue
            if cls._is_intake_wip(w):
                intake_items.append(cls._serialize_processing_item(w, stage_names, is_intake_wip=True))
            else:
                wip_outputs.append(WipService.serialize_wip(pu, stage, w))

        # 2. Downstream upstream items reserved for this Work Center by this operator
        reserved_qs = (
            StageFinishedProduct.objects.filter(
                production_unit=pu,
                status=ComponentStatus.RESERVED,
                reserved_for_stage__iexact=stage_key,
            )
            .exclude(inspection_status=InspectionStatus.FAULTY)
            .order_by('created_at', 'id')
        )
        reserved_items = []
        for r in reserved_qs:
            if not cls._owner_matches(r, actor_id, is_admin=is_admin):
                continue
            # Exclude items already bound as subcomponents of an active WIP output
            if r.consumed_by_product_id:
                continue
            reserved_items.append(cls._serialize_processing_item(r, stage_names, is_intake_wip=False))

        processing_items = intake_items + reserved_items
        total_proc_qty = sum(it['quantity_num'] for it in processing_items)

        return {
            'is_first_work_center': is_first,
            'has_defined_outputs': len(defined_outputs) > 0,
            'defined_outputs': defined_outputs,
            'wip_outputs': wip_outputs,
            'processing_items': processing_items,
            'summary': {
                'wip_output_count': len(wip_outputs),
                'processing_item_count': len(processing_items),
                'processing_total_qty': format_qty(total_proc_qty),
                'processing_total_qty_num': total_proc_qty,
            },
        }, 200

    @classmethod
    def reserve_by_quantity(
        cls,
        pu_id,
        stage_key: str,
        payload: dict,
        actor_id: str,
        actor_name: str,
    ) -> tuple[dict, int]:
        """Reserve components by quantity only (works for both first Work Center and downstream pass-through)."""
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Production unit or Work Center not found.'}, 404
        if stage.is_division:
            return {'error': 'Cannot reserve components directly in a Division.'}, 400

        raw_items = payload.get('items')
        if not isinstance(raw_items, list):
            if payload.get('item_code') or payload.get('component_id'):
                raw_items = [payload]
            else:
                return {'error': 'At least one component with a positive quantity is required.'}, 400
        if not raw_items:
            return {'error': 'At least one component with a positive quantity is required.'}, 400

        is_first = cls._is_first_work_center(pu, stage)
        wc = WorkCenterFactory.from_model(stage, is_first_work_center=is_first)
        stage_names = {s.stage_key: s.name for s in PipelineStage.objects.filter(production_unit=pu)}

        if is_first:
            return cls._reserve_from_master_bom(pu, stage, raw_items, actor_id, actor_name, stage_names)
        return cls._reserve_from_upstream(pu, stage, wc, raw_items, actor_id, actor_name, stage_names)

    @classmethod
    def _reserve_from_master_bom(
        cls,
        pu,
        stage,
        raw_items: list,
        actor_id: str,
        actor_name: str,
        stage_names: dict[str, str],
    ) -> tuple[dict, int]:
        allowed_codes = {
            str(b.get('item_code') or b.get('component_id') or '').strip().upper()
            for b in (stage.bom_inputs or [])
            if isinstance(b, dict) and (b.get('item_code') or b.get('component_id'))
        }
        bom_map = {
            mc.component_id.strip().upper(): mc
            for mc in MasterBomComponent.objects.filter(
                models.Q(production_unit=pu) | models.Q(production_unit__isnull=True),
                is_active=True,
            )
        }

        created_items = []
        total_qty = 0.0
        used_uids: set[str] = set()
        now_ts = timezone.now()

        with DatabaseManager.atomic():
            for entry in raw_items:
                if not isinstance(entry, dict):
                    continue
                code = str(entry.get('item_code') or entry.get('component_id') or '').strip()
                code_u = code.upper()
                qty = parse_qty(entry.get('quantity'), 0.0)
                if not code_u or qty <= 0:
                    DatabaseManager.set_rollback(True)
                    return {'error': f"Invalid component or quantity for '{code or 'unknown'}'."}, 400
                if allowed_codes and code_u not in allowed_codes:
                    DatabaseManager.set_rollback(True)
                    return {'error': f"Component '{code}' is not in the configured Master BoM inputs for '{stage.stage_key}'."}, 400
                mc = bom_map.get(code_u)
                if not mc:
                    DatabaseManager.set_rollback(True)
                    return {'error': f"Component '{code}' not found in Master BoM."}, 404

                if mc.is_traceable:
                    if abs(qty - round(qty)) > 1e-9 or int(round(qty)) < 1:
                        DatabaseManager.set_rollback(True)
                        return {'error': f"Traceable component '{mc.component_name}' requires a whole number quantity."}, 400
                    count = int(round(qty))
                    for _ in range(count):
                        uid, _ = ComponentFlowService.generate_server_time_uid(
                            pu,
                            stage,
                            stage.stage_key,
                            product_code=mc.component_id,
                            prefer_widget_prefix=False,
                            extra_used=used_uids,
                        )
                        used_uids.add(uid)
                        prod = StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=stage.stage_key,
                            serial_number=uid,
                            product_code=mc.component_id,
                            product_name=mc.component_name,
                            status=ComponentStatus.WIP,
                            inspection_status=InspectionStatus.PENDING,
                            component_origin='PROCURED',
                            immutable_fields={
                                'is_traceable': True,
                                'quantity': '1',
                                'Quantity': '1',
                                'unit': mc.unit or 'PCS',
                                'manufacturer': mc.supplier or '',
                                'intake_wip': True,
                            },
                            bom_components=[],
                            parameter_values={},
                            reserved_by=actor_id,
                            reserved_by_name=actor_name,
                            reserved_for_stage=stage.stage_key,
                            reserved_at=now_ts,
                            created_by=actor_name,
                        )
                        created_items.append(cls._serialize_processing_item(prod, stage_names, is_intake_wip=True))
                    total_qty += count
                else:
                    batch_sn = TrackedComponent.generate_batch_key(mc.component_id, 'WIP')
                    q_str = format_qty(qty)
                    prod = StageFinishedProduct.objects.create(
                        production_unit=pu,
                        stage_key=stage.stage_key,
                        serial_number=batch_sn,
                        product_code=mc.component_id,
                        product_name=mc.component_name,
                        status=ComponentStatus.WIP,
                        inspection_status=InspectionStatus.PENDING,
                        component_origin='PROCURED',
                        immutable_fields={
                            'is_traceable': False,
                            'quantity': q_str,
                            'Quantity': q_str,
                            'initial_quantity': q_str,
                            'unit': mc.unit or 'PCS',
                            'manufacturer': mc.supplier or '',
                            'intake_wip': True,
                        },
                        bom_components=[],
                        parameter_values={},
                        reserved_by=actor_id,
                        reserved_by_name=actor_name,
                        reserved_for_stage=stage.stage_key,
                        reserved_at=now_ts,
                        created_by=actor_name,
                    )
                    created_items.append(cls._serialize_processing_item(prod, stage_names, is_intake_wip=True))
                    total_qty += qty

        UserManager.log_audit(
            actor_id,
            AuditAction.RESERVE_COMPONENT,
            'StageFinishedProduct',
            stage.stage_key,
            pu.id,
            {'stage_key': stage.stage_key, 'source': 'MASTER_BOM', 'reserved_qty': format_qty(total_qty)},
        )
        return {
            'success': True,
            'message': f'Reserved {format_qty(total_qty)} component unit(s) into Processing.',
            'reserved_items': created_items,
            'reserved_count': len(created_items),
            'reserved_qty': format_qty(total_qty),
        }, 201

    @classmethod
    def _reserve_from_upstream(
        cls,
        pu,
        stage,
        wc,
        raw_items: list,
        actor_id: str,
        actor_name: str,
        stage_names: dict[str, str],
    ) -> tuple[dict, int]:
        source_objs = ComponentFlowService.get_source_stages(pu, stage)
        valid_source_keys = [s.stage_key for s in source_objs]
        if not valid_source_keys:
            return {'error': f"No upstream source Work Centers are configured for '{stage.stage_key}'."}, 400

        reserved_items = []
        total_qty = 0.0
        now_ts = timezone.now()

        with DatabaseManager.atomic():
            for entry in raw_items:
                if not isinstance(entry, dict):
                    continue
                code = str(entry.get('item_code') or entry.get('component_id') or '').strip()
                code_u = code.upper()
                req_src = str(entry.get('source_stage_key') or '').strip().upper()
                qty = parse_qty(entry.get('quantity'), 0.0)
                if not code_u or qty <= 0:
                    DatabaseManager.set_rollback(True)
                    return {'error': f"Invalid component or quantity for '{code or 'unknown'}'."}, 400

                if req_src and req_src not in valid_source_keys:
                    DatabaseManager.set_rollback(True)
                    return {'error': f"Source Work Center '{req_src}' is not configured for '{stage.stage_key}'."}, 400
                target_sources = [req_src] if req_src else valid_source_keys

                if not wc.allows_input_component(req_src, code):
                    DatabaseManager.set_rollback(True)
                    return {'error': f"Component '{code}' is not in the configured inputs for '{stage.stage_key}'."}, 400

                avail_rows = list(
                    StageFinishedProduct.objects.select_for_update()
                    .filter(
                        production_unit=pu,
                        stage_key__in=target_sources,
                        product_code__iexact=code,
                        status=ComponentStatus.AVAILABLE,
                    )
                    .exclude(inspection_status=InspectionStatus.FAULTY)
                    .order_by('created_at', 'id')
                )
                if not avail_rows:
                    DatabaseManager.set_rollback(True)
                    return {'error': f"No available stock for component '{code}' from source Work Center(s)."}, 400

                is_tr = TrackedComponent.from_model(avail_rows[0]).is_traceable
                if is_tr:
                    if abs(qty - round(qty)) > 1e-9 or int(round(qty)) < 1:
                        DatabaseManager.set_rollback(True)
                        return {'error': f"Traceable component '{code}' requires a whole number quantity."}, 400
                    need = int(round(qty))
                    if len(avail_rows) < need:
                        DatabaseManager.set_rollback(True)
                        return {
                            'error': f"Requested {need} unit(s) of '{code}', but only {len(avail_rows)} available."
                        }, 400
                    for row in avail_rows[:need]:
                        TrackedComponent.from_model(row).reserve(actor_id, actor_name, stage.stage_key)
                        reserved_items.append(cls._serialize_processing_item(row, stage_names, is_intake_wip=False))
                    total_qty += need
                else:
                    avail_total = sum(TrackedComponent.from_model(r).quantity for r in avail_rows)
                    if qty > avail_total + 1e-9:
                        DatabaseManager.set_rollback(True)
                        return {
                            'error': f"Requested quantity ({format_qty(qty)}) exceeds available quantity ({format_qty(avail_total)}) for '{code}'."
                        }, 400
                    remaining = qty
                    for row in avail_rows:
                        if remaining <= 1e-9:
                            break
                        row_tc = TrackedComponent.from_model(row)
                        row_qty = row_tc.quantity
                        if row_qty <= remaining + 1e-9:
                            row_tc.reserve(actor_id, actor_name, stage.stage_key)
                            reserved_items.append(cls._serialize_processing_item(row, stage_names, is_intake_wip=False))
                            remaining -= row_qty
                        else:
                            # Split upstream AVAILABLE batch atomically so remaining stays AVAILABLE
                            leftover = row_qty - remaining
                            orig_imm = dict(row.immutable_fields or {})
                            if 'initial_quantity' not in orig_imm:
                                orig_imm['initial_quantity'] = format_qty(row_qty)
                            orig_imm['quantity'] = format_qty(leftover)
                            orig_imm['Quantity'] = format_qty(leftover)
                            row.immutable_fields = orig_imm
                            orig_pv = dict(row.parameter_values or {})
                            if 'quantity' in orig_pv:
                                orig_pv['quantity'] = format_qty(leftover)
                                row.parameter_values = orig_pv
                            row.save(update_fields=['immutable_fields', 'parameter_values'])

                            slice_imm = dict(orig_imm)
                            slice_imm['quantity'] = format_qty(remaining)
                            slice_imm['Quantity'] = format_qty(remaining)
                            slice_imm['initial_quantity'] = format_qty(remaining)
                            slice_imm['is_traceable'] = False
                            slice_imm['split_from_product_id'] = str(row.id)
                            slice_pv = dict(row.parameter_values or {})
                            if 'quantity' in slice_pv:
                                slice_pv['quantity'] = format_qty(remaining)

                            slice_row = StageFinishedProduct.objects.create(
                                production_unit=pu,
                                stage_key=row.stage_key,
                                serial_number=TrackedComponent.generate_batch_key(row.product_code, 'RES'),
                                product_code=row.product_code,
                                product_name=row.product_name,
                                status=ComponentStatus.RESERVED,
                                inspection_status=row.inspection_status,
                                defect_reason=row.defect_reason,
                                component_origin=row.component_origin,
                                immutable_fields=slice_imm,
                                bom_components=list(row.bom_components or []),
                                parameter_values=slice_pv,
                                reserved_by=actor_id,
                                reserved_by_name=actor_name,
                                reserved_for_stage=stage.stage_key,
                                reserved_at=now_ts,
                                created_by=row.created_by,
                            )
                            reserved_items.append(cls._serialize_processing_item(slice_row, stage_names, is_intake_wip=False))
                            remaining = 0.0
                    total_qty += qty

        UserManager.log_audit(
            actor_id,
            AuditAction.RESERVE_COMPONENT,
            'StageFinishedProduct',
            stage.stage_key,
            pu.id,
            {'stage_key': stage.stage_key, 'reserved_qty': format_qty(total_qty)},
        )
        return {
            'success': True,
            'message': f'Reserved {format_qty(total_qty)} component unit(s) into Processing.',
            'reserved_items': reserved_items,
            'reserved_count': len(reserved_items),
            'reserved_qty': format_qty(total_qty),
        }, 200

    @classmethod
    def release_reservation(
        cls,
        pu_id,
        stage_key: str,
        product_id,
        actor_id: str,
        is_admin: bool = False,
        quantity=None,
    ) -> tuple[dict, int]:
        """Release a reserved upstream component (merging split slices back cleanly) or cancel first-unit intake WIP."""
        with DatabaseManager.atomic():
            comp = StageFinishedProduct.objects.select_for_update().filter(
                production_unit_id=pu_id, id=product_id
            ).first()
            if not comp:
                return {'error': 'Component not found.'}, 404

            tc = TrackedComponent.from_model(comp)

            # Case 1: First-unit intake WIP
            if cls._is_intake_wip(comp):
                if not cls._owner_matches(comp, actor_id, is_admin=is_admin):
                    return {'error': 'Only the owning operator or an administrator can release this item.'}, 403
                if not tc.is_traceable and quantity is not None:
                    rel_qty = parse_qty(quantity, tc.quantity)
                    if rel_qty <= 0 or rel_qty > tc.quantity + 1e-9:
                        return {'error': f'Invalid release quantity (reserved {format_qty(tc.quantity)}).'}, 400
                    if rel_qty < tc.quantity - 1e-9:
                        rem = tc.quantity - rel_qty
                        imm = dict(comp.immutable_fields or {})
                        imm['quantity'] = format_qty(rem)
                        imm['Quantity'] = format_qty(rem)
                        comp.immutable_fields = imm
                        comp.save(update_fields=['immutable_fields'])
                        return {
                            'message': f"Released {format_qty(rel_qty)} of '{comp.product_name}'.",
                            'id': str(comp.id),
                            'remaining_qty': format_qty(rem),
                            'status': comp.status,
                        }, 200
                comp_name = comp.product_name
                comp.delete()
                UserManager.log_audit(actor_id, AuditAction.RELEASE_COMPONENT, 'StageFinishedProduct', str(product_id), pu_id, {'stage_key': stage_key, 'intake_wip': True})
                return {'message': f"Removed '{comp_name}' from Processing.", 'id': str(product_id), 'status': 'REMOVED'}, 200

            # Case 2: Downstream RESERVED non-traceable (with optional split merge-back & partial release)
            if comp.status == ComponentStatus.RESERVED and not tc.is_traceable:
                if not cls._owner_matches(comp, actor_id, is_admin=is_admin):
                    return {'error': f'Only {comp.reserved_by_name or comp.reserved_by} or an administrator can release this reservation.'}, 403
                comp_qty = tc.quantity
                rel_qty = parse_qty(quantity, comp_qty) if quantity is not None else comp_qty
                if rel_qty <= 0 or rel_qty > comp_qty + 1e-9:
                    return {'error': f'Invalid release quantity (reserved {format_qty(comp_qty)}).'}, 400

                imm = dict(comp.immutable_fields or {})
                parent_id_str = str(imm.get('split_from_product_id') or '').strip()
                parent = None
                if parent_id_str:
                    try:
                        parent = StageFinishedProduct.objects.select_for_update().filter(
                            production_unit_id=pu_id,
                            id=uuid.UUID(parent_id_str),
                            status=ComponentStatus.AVAILABLE,
                        ).first()
                    except (ValueError, TypeError):
                        parent = None

                is_full = rel_qty >= comp_qty - 1e-9
                if parent is not None:
                    p_tc = TrackedComponent.from_model(parent)
                    new_p_qty = p_tc.quantity + rel_qty
                    p_imm = dict(parent.immutable_fields or {})
                    p_imm['quantity'] = format_qty(new_p_qty)
                    p_imm['Quantity'] = format_qty(new_p_qty)
                    parent.immutable_fields = p_imm
                    p_pv = dict(parent.parameter_values or {})
                    if 'quantity' in p_pv:
                        p_pv['quantity'] = format_qty(new_p_qty)
                        parent.parameter_values = p_pv
                    parent.save(update_fields=['immutable_fields', 'parameter_values'])
                    if is_full:
                        comp_name = comp.product_name
                        comp.delete()
                        UserManager.log_audit(actor_id, AuditAction.RELEASE_COMPONENT, 'StageFinishedProduct', str(parent.id), pu_id, {'stage_key': stage_key, 'merged_qty': format_qty(rel_qty)})
                        return {'message': f"Released {format_qty(rel_qty)} of '{comp_name}' back to stock.", 'id': str(parent.id), 'status': ComponentStatus.AVAILABLE}, 200
                    rem = comp_qty - rel_qty
                    imm['quantity'] = format_qty(rem)
                    imm['Quantity'] = format_qty(rem)
                    comp.immutable_fields = imm
                    comp.save(update_fields=['immutable_fields'])
                    UserManager.log_audit(actor_id, AuditAction.RELEASE_COMPONENT, 'StageFinishedProduct', str(comp.id), pu_id, {'stage_key': stage_key, 'released_qty': format_qty(rel_qty)})
                    return {'message': f"Released {format_qty(rel_qty)} of '{comp.product_name}'.", 'id': str(comp.id), 'remaining_qty': format_qty(rem), 'status': comp.status}, 200

                if not is_full:
                    rem = comp_qty - rel_qty
                    imm['quantity'] = format_qty(rem)
                    imm['Quantity'] = format_qty(rem)
                    comp.immutable_fields = imm
                    comp.save(update_fields=['immutable_fields'])
                    avail_imm = dict(imm)
                    avail_imm['quantity'] = format_qty(rel_qty)
                    avail_imm['Quantity'] = format_qty(rel_qty)
                    avail_imm.pop('split_from_product_id', None)
                    StageFinishedProduct.objects.create(
                        production_unit_id=pu_id,
                        stage_key=comp.stage_key,
                        serial_number=TrackedComponent.generate_batch_key(comp.product_code, 'REL'),
                        product_code=comp.product_code,
                        product_name=comp.product_name,
                        status=ComponentStatus.AVAILABLE,
                        inspection_status=comp.inspection_status,
                        component_origin=comp.component_origin,
                        immutable_fields=avail_imm,
                        bom_components=list(comp.bom_components or []),
                        parameter_values=dict(comp.parameter_values or {}),
                        created_by=comp.created_by,
                    )
                    UserManager.log_audit(actor_id, AuditAction.RELEASE_COMPONENT, 'StageFinishedProduct', str(comp.id), pu_id, {'stage_key': stage_key, 'released_qty': format_qty(rel_qty)})
                    return {'message': f"Released {format_qty(rel_qty)} of '{comp.product_name}'.", 'id': str(comp.id), 'remaining_qty': format_qty(rem), 'status': comp.status}, 200

            # Case 3: Standard release
            try:
                tc.release(actor_id, is_admin=is_admin)
            except PermissionError as exc:
                return {'error': str(exc)}, 403
            except ValueError as exc:
                return {'error': str(exc)}, 409

        UserManager.log_audit(actor_id, AuditAction.RELEASE_COMPONENT, 'StageFinishedProduct', str(comp.id), pu_id, {'stage_key': stage_key})
        return {'message': f"Reservation released for '{comp.product_name}'", 'id': str(comp.id), 'status': comp.status}, 200

    @classmethod
    def finish_processing_items(
        cls,
        pu_id,
        stage_key: str,
        payload: dict,
        actor_id: str,
        actor_name: str,
        is_admin: bool = False,
    ) -> tuple[dict, int]:
        """Complete chosen traceable unit(s) or a chosen non-traceable quantity from Processing -> Finished.

        Strictly rejects completion unless every mandatory (`is_required=True`) parameter for the
        Work Center has a non-empty, valid recorded value.
        """
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Production unit or Work Center not found.'}, 404
        if stage.is_division:
            return {'error': 'Cannot finish components directly in a Division.'}, 400

        raw_ids = payload.get('product_ids') or ([] if not payload.get('product_id') else [payload.get('product_id')])
        if not isinstance(raw_ids, list) or not raw_ids:
            return {'error': 'Select at least one component to finish.'}, 400

        uuids = []
        for rid in raw_ids:
            try:
                u = uuid.UUID(str(rid).strip())
                if u not in uuids:
                    uuids.append(u)
            except (ValueError, TypeError):
                return {'error': f"Invalid component ID '{rid}'."}, 400

        # 1. Strict mandatory parameter validation BEFORE touching any DB state
        raw_params = dict(payload.get('parameter_values') or {})
        extra_imm = dict(payload.get('immutable_fields') or {})
        assigned_keys = stage.assigned_parameters or []
        param_models = list(TrackingParameter.objects.filter(production_unit=pu, param_key__in=assigned_keys))
        param_objs = [Parameter.from_model(p) for p in param_models]
        wc = WorkCenterFactory.from_model(stage)

        verdict = str(payload.get('verdict') or '').strip().upper()
        cleaned_params, param_err = wc.validate_parameter_values(
            param_objs,
            raw_params,
            enforce_required=True,
            enforce_pass_interlocks=(verdict != 'FAULTY'),
        )
        if param_err:
            missing_objs = wc.find_missing_required_parameters(param_objs, raw_params)
            blocker_objs = wc.find_pass_blockers(param_objs, raw_params) if verdict != 'FAULTY' else []
            return {
                'error': param_err,
                'missing_required': [p.param_key for p in missing_objs],
                'missing_required_params': [p.name or p.param_key for p in missing_objs],
                'pass_blockers': [{'param_key': p.param_key, 'name': p.name or p.param_key, 'reason': r} for p, r in blocker_objs],
            }, 400

        uid_prefix = str(payload.get('uid_prefix') or '').strip()
        defect_reason = str(payload.get('defect_reason') or '').strip()
        if verdict == 'FAULTY':
            if not defect_reason:
                return {'error': 'Please record a fault description before marking as Faulty.'}, 400
            is_faulty = True
        elif verdict == 'PASS':
            is_faulty = False
        else:
            is_faulty = ComponentFlowService.detect_faulty_from_fields(extra_imm, cleaned_params)
        final_insp = InspectionStatus.FAULTY if is_faulty else str(payload.get('inspection_status') or InspectionStatus.OK).upper()
        final_status = ComponentStatus.REJECTED if is_faulty else ComponentStatus.AVAILABLE
        now_ts = timezone.now()
        created_by = str(payload.get('created_by') or actor_name or 'Operator').strip()

        finished_products = []

        with DatabaseManager.atomic():
            rows_by_id = {
                r.id: r
                for r in StageFinishedProduct.objects.select_for_update().filter(production_unit=pu, id__in=uuids)
            }
            if len(rows_by_id) != len(uuids):
                return {'error': 'One or more selected processing components were not found.'}, 404
            ordered_rows = [rows_by_id[u] for u in uuids]

            # Validate ownership & state of every row
            intake_flags = []
            trace_flags = []
            for r in ordered_rows:
                is_intake = cls._is_intake_wip(r) and r.stage_key.upper() == stage_key.upper()
                is_ds_res = (
                    r.status == ComponentStatus.RESERVED
                    and (r.reserved_for_stage or '').strip().upper() == stage_key.upper()
                )
                if not is_intake and not is_ds_res:
                    return {'error': f"Component '{r.product_name}' ({r.serial_number}) is not in Processing for '{stage_key}'."}, 409
                if not cls._owner_matches(r, actor_id, is_admin=is_admin):
                    return {'error': f"Component '{r.product_name}' is reserved by {r.reserved_by_name or r.reserved_by}."}, 403
                intake_flags.append(is_intake)
                trace_flags.append(TrackedComponent.from_model(r).is_traceable)

            if len(set(intake_flags)) > 1:
                return {'error': 'Cannot mix intake WIP and upstream reserved items in a single completion.'}, 400

            is_intake_mode = intake_flags[0]
            all_non_traceable = all(not t for t in trace_flags)

            if is_intake_mode:
                if all_non_traceable:
                    # Non-traceable intake WIP: allow partial or full quantity completion
                    total_reserved = sum(TrackedComponent.from_model(r).quantity for r in ordered_rows)
                    finish_qty = parse_qty(payload.get('quantity'), total_reserved) if payload.get('quantity') is not None else total_reserved
                    if abs(finish_qty - round(finish_qty)) > 1e-9 or int(round(finish_qty)) < 1:
                        return {'error': 'Quantity to Work On must be a positive integer.'}, 400
                    if finish_qty > total_reserved + 1e-9:
                        return {'error': f'Quantity to finish ({format_qty(finish_qty)}) must be between 1 and reserved quantity ({format_qty(total_reserved)}).'}, 400

                    # If single row and full finish -> transition in-place; otherwise split out finished row
                    first_row = ordered_rows[0]
                    if len(ordered_rows) == 1 and abs(finish_qty - total_reserved) <= 1e-9:
                        imm = {**(first_row.immutable_fields or {}), **extra_imm}
                        imm.pop('intake_wip', None)
                        imm['is_traceable'] = False
                        imm['quantity'] = format_qty(finish_qty)
                        imm['Quantity'] = format_qty(finish_qty)
                        ih_hist = list(imm.get('faulty_resolution_history') or [])
                        ih_hist.append({
                            'action': 'FAULTY' if is_faulty else 'PASS',
                            'stage_key': stage_key,
                            'quantity': format_qty(finish_qty),
                            'notes': str(payload.get('defect_reason') or '') if is_faulty else '',
                            'resolved_by': actor_name,
                            'resolved_at': datetime.now(dt_timezone.utc).isoformat(),
                        })
                        imm['faulty_resolution_history'] = ih_hist
                        first_row.immutable_fields = imm
                        first_row.parameter_values = {**(first_row.parameter_values or {}), **cleaned_params}
                        first_row.serial_number = TrackedComponent.generate_batch_key(
                            first_row.product_code,
                            str(cleaned_params.get('batch_lot') or imm.get('batch_lot') or 'LOT'),
                        )
                        first_row.status = final_status
                        first_row.inspection_status = final_insp
                        first_row.defect_reason = str(payload.get('defect_reason') or '')
                        first_row.reserved_by = ''
                        first_row.reserved_by_name = ''
                        first_row.reserved_for_stage = ''
                        first_row.reserved_at = None
                        first_row.created_by = created_by
                        first_row.created_at = now_ts
                        first_row.save()
                        FileManager.link_pdf_attachments_to_product(pu, first_row, imm, first_row.parameter_values)
                        finished_products.append(TrackedComponent.from_model(first_row).to_dict())
                    else:
                        rem_to_take = finish_qty
                        for row in ordered_rows:
                            if rem_to_take <= 1e-9:
                                break
                            r_qty = TrackedComponent.from_model(row).quantity
                            if r_qty <= rem_to_take + 1e-9:
                                rem_to_take -= r_qty
                                row.delete()
                            else:
                                left = r_qty - rem_to_take
                                r_imm = dict(row.immutable_fields or {})
                                r_imm['quantity'] = format_qty(left)
                                r_imm['Quantity'] = format_qty(left)
                                row.immutable_fields = r_imm
                                row.save(update_fields=['immutable_fields'])
                                rem_to_take = 0.0
                        fin_imm = {**(first_row.immutable_fields or {}), **extra_imm}
                        fin_imm.pop('intake_wip', None)
                        fin_imm['is_traceable'] = False
                        fin_imm['quantity'] = format_qty(finish_qty)
                        fin_imm['Quantity'] = format_qty(finish_qty)
                        fin_imm['initial_quantity'] = format_qty(finish_qty)
                        is_hist = list(fin_imm.get('faulty_resolution_history') or [])
                        is_hist.append({
                            'action': 'FAULTY' if is_faulty else 'PASS',
                            'stage_key': stage_key,
                            'quantity': format_qty(finish_qty),
                            'notes': str(payload.get('defect_reason') or '') if is_faulty else '',
                            'resolved_by': actor_name,
                            'resolved_at': datetime.now(dt_timezone.utc).isoformat(),
                        })
                        fin_imm['faulty_resolution_history'] = is_hist
                        fin_prod = StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=stage_key,
                            serial_number=TrackedComponent.generate_batch_key(
                                first_row.product_code,
                                str(cleaned_params.get('batch_lot') or fin_imm.get('batch_lot') or 'LOT'),
                            ),
                            product_code=first_row.product_code,
                            product_name=first_row.product_name,
                            status=final_status,
                            inspection_status=final_insp,
                            defect_reason=str(payload.get('defect_reason') or ''),
                            component_origin='PROCURED',
                            immutable_fields=fin_imm,
                            bom_components=[],
                            parameter_values=cleaned_params,
                            created_by=created_by,
                        )
                        FileManager.link_pdf_attachments_to_product(pu, fin_prod, fin_imm, cleaned_params)
                        finished_products.append(TrackedComponent.from_model(fin_prod).to_dict())
                else:
                    # Traceable intake WIP: finish each selected unit in-place
                    used_uids: set[str] = set()
                    for row in ordered_rows:
                        imm = {**(row.immutable_fields or {}), **extra_imm}
                        imm.pop('intake_wip', None)
                        imm['is_traceable'] = True
                        ti_hist = list(imm.get('faulty_resolution_history') or [])
                        ti_hist.append({
                            'action': 'FAULTY' if is_faulty else 'PASS',
                            'stage_key': stage_key,
                            'quantity': '1',
                            'notes': str(payload.get('defect_reason') or '') if is_faulty else '',
                            'resolved_by': actor_name,
                            'resolved_at': datetime.now(dt_timezone.utc).isoformat(),
                        })
                        imm['faulty_resolution_history'] = ti_hist
                        imm['quantity'] = '1'
                        imm['Quantity'] = '1'
                        if uid_prefix:
                            new_uid, _ = ComponentFlowService.generate_server_time_uid(
                                pu,
                                stage,
                                stage_key,
                                product_code=row.product_code,
                                custom_prefix=uid_prefix,
                                prefer_widget_prefix=False,
                                extra_used=used_uids,
                            )
                            used_uids.add(new_uid)
                            row.serial_number = new_uid
                        row.immutable_fields = imm
                        row.parameter_values = {**(row.parameter_values or {}), **cleaned_params}
                        row.status = final_status
                        row.inspection_status = final_insp
                        row.defect_reason = str(payload.get('defect_reason') or '')
                        row.reserved_by = ''
                        row.reserved_by_name = ''
                        row.reserved_for_stage = ''
                        row.reserved_at = None
                        row.created_by = created_by
                        row.created_at = now_ts
                        row.save()
                        FileManager.link_pdf_attachments_to_product(pu, row, imm, row.parameter_values)
                        finished_products.append(TrackedComponent.from_model(row).to_dict())
            else:
                # Downstream RESERVED items
                if all_non_traceable:
                    total_reserved = sum(TrackedComponent.from_model(r).quantity for r in ordered_rows)
                    finish_qty = parse_qty(payload.get('quantity'), total_reserved) if payload.get('quantity') is not None else total_reserved
                    if abs(finish_qty - round(finish_qty)) > 1e-9 or int(round(finish_qty)) < 1:
                        return {'error': 'Quantity to Work On must be a positive integer.'}, 400
                    if finish_qty > total_reserved + 1e-9:
                        return {'error': f'Quantity to finish ({format_qty(finish_qty)}) must be between 1 and reserved quantity ({format_qty(total_reserved)}).'}, 400

                    first_up = ordered_rows[0]
                    carried_pvals = {}
                    for up in ordered_rows:
                        if isinstance(up.parameter_values, dict):
                            for pk, pv in up.parameter_values.items():
                                if pk not in carried_pvals and pk not in cleaned_params:
                                    carried_pvals[pk] = pv
                    merged_pvals = {**carried_pvals, **cleaned_params}

                    # Deduct finish_qty FIFO from reserved rows, keeping any remainder RESERVED in Processing
                    attached_bom = []
                    rem_to_take = finish_qty
                    deducted_ops = []
                    for up in ordered_rows:
                        if rem_to_take <= 1e-9:
                            break
                        up_tc = TrackedComponent.from_model(up)
                        take = min(up_tc.quantity, rem_to_take)
                        deducted_ops.append((up, up_tc, take))
                        attached_bom.append({
                            'source_product_id': str(up.id),
                            'item_code': up.product_code,
                            'component_name': up.product_name,
                            'name': up.product_name,
                            'serial_number': up.serial_number,
                            'uid': up.serial_number,
                            'allocated_serial_number': up.serial_number,
                            'source_stage_key': up.stage_key,
                            'source_type': 'PREVIOUS_STAGE',
                            'quantity': format_qty(take),
                            'is_traceable': False,
                        })
                        rem_to_take -= take

                    fin_imm = {
                        'is_traceable': False,
                        'quantity': format_qty(finish_qty),
                        'Quantity': format_qty(finish_qty),
                        'initial_quantity': format_qty(finish_qty),
                        'unit': TrackedComponent.from_model(first_up).unit,
                        **extra_imm,
                    }
                    fin_imm['is_traceable'] = False
                    fin_imm['quantity'] = format_qty(finish_qty)
                    fin_imm['Quantity'] = format_qty(finish_qty)
                    nt_hist = list((first_up.immutable_fields or {}).get('faulty_resolution_history') or [])
                    nt_hist.append({
                        'action': 'FAULTY' if is_faulty else 'PASS',
                        'stage_key': stage_key,
                        'quantity': format_qty(finish_qty),
                        'notes': str(payload.get('defect_reason') or '') if is_faulty else '',
                        'resolved_by': actor_name,
                        'resolved_at': datetime.now(dt_timezone.utc).isoformat(),
                    })
                    fin_imm['faulty_resolution_history'] = nt_hist

                    fin_prod = StageFinishedProduct.objects.create(
                        production_unit=pu,
                        stage_key=stage_key,
                        serial_number=TrackedComponent.generate_batch_key(
                            first_up.product_code,
                            str(merged_pvals.get('batch_lot') or fin_imm.get('batch_lot') or 'LOT'),
                        ),
                        product_code=first_up.product_code,
                        product_name=first_up.product_name,
                        status=final_status,
                        inspection_status=final_insp,
                        defect_reason=str(payload.get('defect_reason') or ''),
                        component_origin='STAGE_OUTPUT',
                        immutable_fields=fin_imm,
                        bom_components=attached_bom,
                        parameter_values=merged_pvals,
                        created_by=created_by,
                    )
                    FileManager.link_pdf_attachments_to_product(pu, fin_prod, fin_imm, merged_pvals)

                    for up, up_tc, take in deducted_ops:
                        left = up_tc.quantity - take
                        u_imm = dict(up.immutable_fields or {})
                        cons_hist = list(u_imm.get('consumptions') or [])
                        cons_hist.append({
                            'consumed_by_product_id': str(fin_prod.id),
                            'consumed_by_serial': fin_prod.serial_number,
                            'stage_key': stage_key,
                            'quantity': format_qty(take),
                            'consumed_at': datetime.now(dt_timezone.utc).isoformat(),
                        })
                        u_imm['consumptions'] = cons_hist
                        if left > 1e-9:
                            # Keep remainder RESERVED in operator's Processing tab!
                            u_imm['quantity'] = format_qty(left)
                            u_imm['Quantity'] = format_qty(left)
                            up.immutable_fields = u_imm
                            up_pv = dict(up.parameter_values or {})
                            if 'quantity' in up_pv:
                                up_pv['quantity'] = format_qty(left)
                                up.parameter_values = up_pv
                            up.save(update_fields=['immutable_fields', 'parameter_values'])
                        else:
                            u_imm['quantity'] = '0'
                            u_imm['Quantity'] = '0'
                            up.immutable_fields = u_imm
                            up_tc.consume_into(fin_prod, stage_key)

                    finished_products.append(TrackedComponent.from_model(fin_prod).to_dict())
                else:
                    # Traceable downstream RESERVED: finish each selected UID independently into Finished Components
                    for up in ordered_rows:
                        up_tc = TrackedComponent.from_model(up)
                        carried_pvals = {}
                        if isinstance(up.parameter_values, dict):
                            for pk, pv in up.parameter_values.items():
                                if pk not in cleaned_params:
                                    carried_pvals[pk] = pv
                        merged_pvals = {**carried_pvals, **cleaned_params}
                        fin_imm = {
                            'is_traceable': True,
                            'quantity': '1',
                            'Quantity': '1',
                            'unit': up_tc.unit,
                            **extra_imm,
                        }
                        if up_tc.immutable_fields.get('internal_component_id'):
                            fin_imm['internal_component_id'] = up_tc.immutable_fields['internal_component_id']
                        tr_hist = list(up_tc.immutable_fields.get('faulty_resolution_history') or [])
                        tr_hist.append({
                            'action': 'FAULTY' if is_faulty else 'PASS',
                            'stage_key': stage_key,
                            'quantity': '1',
                            'notes': str(payload.get('defect_reason') or '') if is_faulty else '',
                            'resolved_by': actor_name,
                            'resolved_at': datetime.now(dt_timezone.utc).isoformat(),
                        })
                        fin_imm['faulty_resolution_history'] = tr_hist

                        attached_bom = [{
                            'source_product_id': str(up.id),
                            'item_code': up.product_code,
                            'component_name': up.product_name,
                            'name': up.product_name,
                            'serial_number': up.serial_number,
                            'uid': up.serial_number,
                            'allocated_serial_number': up.serial_number,
                            'internal_component_id': up_tc.immutable_fields.get('internal_component_id', ''),
                            'source_stage_key': up.stage_key,
                            'source_type': 'PREVIOUS_STAGE',
                            'quantity': '1',
                            'is_traceable': True,
                        }]

                        sn = up.serial_number
                        if StageFinishedProduct.objects.filter(production_unit=pu, stage_key=stage_key, serial_number=sn).exists():
                            sn, _ = ComponentFlowService.generate_server_time_uid(
                                pu, stage, stage_key, product_code=up.product_code, prefer_widget_prefix=False
                            )

                        fin_prod = StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=stage_key,
                            serial_number=sn,
                            product_code=up.product_code,
                            product_name=up.product_name,
                            status=final_status,
                            inspection_status=final_insp,
                            defect_reason=str(payload.get('defect_reason') or ''),
                            component_origin='STAGE_OUTPUT',
                            immutable_fields=fin_imm,
                            bom_components=attached_bom,
                            parameter_values=merged_pvals,
                            created_by=created_by,
                        )
                        FileManager.link_pdf_attachments_to_product(pu, fin_prod, fin_imm, merged_pvals)
                        up_tc.consume_into(fin_prod, stage_key)
                        finished_products.append(TrackedComponent.from_model(fin_prod).to_dict())

        UserManager.log_audit(
            actor_id,
            AuditAction.CREATE_COMPONENT,
            'StageFinishedProduct',
            stage_key,
            pu.id,
            {'stage_key': stage_key, 'finished_count': len(finished_products), 'verdict': 'FAULTY' if is_faulty else 'PASS'},
        )
        dest_label = 'Faulty' if is_faulty else 'Finished Components'
        return {
            'success': True,
            'message': f'Moved {len(finished_products)} component(s) to {dest_label}.',
            'verdict': 'FAULTY' if is_faulty else 'PASS',
            'products': finished_products,
            'finished_count': len(finished_products),
        }, 200

    @classmethod
    def save_processing_draft(
        cls,
        pu_id,
        stage_key: str,
        payload: dict,
        actor_id: str,
        is_admin: bool = False,
    ) -> tuple[dict, int]:
        """Save parameter values onto Processing item(s) while keeping them in Processing."""
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Production unit or Work Center not found.'}, 404
        if stage.is_division:
            return {'error': 'Cannot save processing data in a Division.'}, 400

        raw_ids = payload.get('product_ids') or ([] if not payload.get('product_id') else [payload.get('product_id')])
        if not isinstance(raw_ids, list) or not raw_ids:
            return {'error': 'Select at least one component to save.'}, 400
        uuids = []
        for rid in raw_ids:
            try:
                u = uuid.UUID(str(rid).strip())
                if u not in uuids:
                    uuids.append(u)
            except (ValueError, TypeError):
                return {'error': f"Invalid component ID '{rid}'."}, 400

        raw_params = dict(payload.get('parameter_values') or {})
        extra_imm = dict(payload.get('immutable_fields') or {})
        cleaned_params, param_err = ComponentFlowService.validate_stage_params(
            pu, stage, raw_params, enforce_required=False
        )
        if param_err:
            return {'error': param_err}, 400

        stage_names = {s.stage_key: s.name for s in PipelineStage.objects.filter(production_unit=pu)}
        saved_items = []
        with DatabaseManager.atomic():
            rows_by_id = {
                r.id: r
                for r in StageFinishedProduct.objects.select_for_update().filter(production_unit=pu, id__in=uuids)
            }
            if len(rows_by_id) != len(uuids):
                return {'error': 'One or more selected processing components were not found.'}, 404
            for u in uuids:
                r = rows_by_id[u]
                is_intake = cls._is_intake_wip(r) and r.stage_key.upper() == stage_key.upper()
                is_ds_res = (
                    r.status == ComponentStatus.RESERVED
                    and (r.reserved_for_stage or '').strip().upper() == stage_key.upper()
                )
                if not is_intake and not is_ds_res:
                    return {'error': f"Component '{r.product_name}' is not in Processing for '{stage_key}'."}, 409
                if not cls._owner_matches(r, actor_id, is_admin=is_admin):
                    return {'error': f"Component '{r.product_name}' is reserved by {r.reserved_by_name or r.reserved_by}."}, 403
                if not TrackedComponent.from_model(r).is_traceable:
                    return {'error': 'Save draft is only valid for traceable components.'}, 400

                merged_pv = dict(r.parameter_values or {})
                merged_pv.update(cleaned_params)
                r.parameter_values = merged_pv
                if extra_imm:
                    imm = dict(r.immutable_fields or {})
                    for k, v in extra_imm.items():
                        if k not in ('quantity', 'Quantity', 'is_traceable', 'intake_wip', 'split_from_product_id'):
                            imm[k] = v
                    r.immutable_fields = imm
                r.save(update_fields=['parameter_values', 'immutable_fields'])
                FileManager.link_pdf_attachments_to_product(pu, r, r.immutable_fields, r.parameter_values)
                saved_items.append(cls._serialize_processing_item(r, stage_names, is_intake_wip=is_intake))

        return {
            'success': True,
            'message': f'Saved parameters for {len(saved_items)} component(s) in Processing.',
            'saved_items': saved_items,
            'saved_count': len(saved_items),
        }, 200

    @classmethod
    def rework_faulty_item(
        cls,
        pu_id,
        stage_key: str,
        product_id,
        payload: dict,
        actor_id: str,
        actor_name: str,
    ) -> tuple[dict, int]:
        """Move a faulty component (or entered quantity for non-traceable) back into Processing for rework."""
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Production unit or Work Center not found.'}, 404
        if stage.is_division:
            return {'error': 'Cannot rework components in a Division.'}, 400

        notes = str(payload.get('notes') or payload.get('rework_notes') or '').strip()
        stage_names = {s.stage_key: s.name for s in PipelineStage.objects.filter(production_unit=pu)}
        now_ts = timezone.now()
        now_iso = now_ts.isoformat()

        with DatabaseManager.atomic():
            prod = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, stage_key=stage_key, id=product_id
            ).first()
            if not prod:
                return {'error': 'Faulty component not found in this Work Center.'}, 404
            tc = TrackedComponent.from_model(prod)
            if not tc.is_faulty:
                return {'error': 'Only faulty components can be moved to Rework.'}, 400
            if prod.status in (ComponentStatus.CONSUMED, ComponentStatus.DROPPED):
                return {'error': 'Consumed or dropped components cannot be reworked.'}, 409

            rework_entry = {
                'action': 'REWORK_STARTED',
                'notes': notes,
                'resolved_by': actor_name,
                'resolved_at': now_iso,
            }

            if not tc.is_traceable:
                avail_faulty = tc.quantity
                rework_qty = parse_qty(payload.get('quantity'), avail_faulty) if payload.get('quantity') is not None else avail_faulty
                if abs(rework_qty - round(rework_qty)) > 1e-9 or int(round(rework_qty)) < 1:
                    return {'error': 'Rework quantity must be a positive integer.'}, 400
                if rework_qty > avail_faulty + 1e-9:
                    return {
                        'error': f'Rework quantity ({format_qty(rework_qty)}) must be between 1 and faulty quantity ({format_qty(avail_faulty)}).'
                    }, 400

                if rework_qty < avail_faulty - 1e-9:
                    # Partial rework: reduce faulty batch and create a WIP Processing slice
                    left = avail_faulty - rework_qty
                    orig_imm = dict(prod.immutable_fields or {})
                    orig_imm['quantity'] = format_qty(left)
                    orig_imm['Quantity'] = format_qty(left)
                    hist = list(orig_imm.get('faulty_resolution_history') or [])
                    hist.append({**rework_entry, 'quantity': format_qty(rework_qty)})
                    orig_imm['faulty_resolution_history'] = hist
                    prod.immutable_fields = orig_imm
                    prod.save(update_fields=['immutable_fields'])

                    rw_imm = dict(orig_imm)
                    rw_imm['quantity'] = format_qty(rework_qty)
                    rw_imm['Quantity'] = format_qty(rework_qty)
                    rw_imm['initial_quantity'] = format_qty(rework_qty)
                    rw_imm['is_traceable'] = False
                    rw_imm['intake_wip'] = True
                    rw_imm['rework_wip'] = True
                    rw_imm['reworked_from_product_id'] = str(prod.id)
                    rw_prod = StageFinishedProduct.objects.create(
                        production_unit=pu,
                        stage_key=stage_key,
                        serial_number=TrackedComponent.generate_batch_key(prod.product_code, 'RWK'),
                        product_code=prod.product_code,
                        product_name=prod.product_name,
                        status=ComponentStatus.WIP,
                        inspection_status=InspectionStatus.PENDING,
                        defect_reason='',
                        component_origin=prod.component_origin,
                        immutable_fields=rw_imm,
                        bom_components=list(prod.bom_components or []),
                        parameter_values=dict(prod.parameter_values or {}),
                        reserved_by=actor_id,
                        reserved_by_name=actor_name,
                        reserved_for_stage=stage_key,
                        reserved_at=now_ts,
                        created_by=actor_name,
                    )
                    reworked_item = cls._serialize_processing_item(rw_prod, stage_names, is_intake_wip=True)
                    remaining_faulty = format_qty(left)
                else:
                    # Full batch rework: transition in-place into Processing
                    imm = dict(prod.immutable_fields or {})
                    hist = list(imm.get('faulty_resolution_history') or [])
                    hist.append({**rework_entry, 'quantity': format_qty(rework_qty)})
                    imm['faulty_resolution_history'] = hist
                    imm['intake_wip'] = True
                    imm['rework_wip'] = True
                    prod.immutable_fields = imm
                    prod.status = ComponentStatus.WIP
                    prod.inspection_status = InspectionStatus.PENDING
                    prod.defect_reason = ''
                    prod.reserved_by = actor_id
                    prod.reserved_by_name = actor_name
                    prod.reserved_for_stage = stage_key
                    prod.reserved_at = now_ts
                    prod.save()
                    reworked_item = cls._serialize_processing_item(prod, stage_names, is_intake_wip=True)
                    remaining_faulty = '0'
            else:
                # Traceable rework: move unit directly into Processing
                imm = dict(prod.immutable_fields or {})
                hist = list(imm.get('faulty_resolution_history') or [])
                hist.append(rework_entry)
                imm['faulty_resolution_history'] = hist
                imm['intake_wip'] = True
                imm['rework_wip'] = True
                prod.immutable_fields = imm
                prod.status = ComponentStatus.WIP
                prod.inspection_status = InspectionStatus.PENDING
                prod.defect_reason = ''
                prod.reserved_by = actor_id
                prod.reserved_by_name = actor_name
                prod.reserved_for_stage = stage_key
                prod.reserved_at = now_ts
                prod.save()
                reworked_item = cls._serialize_processing_item(prod, stage_names, is_intake_wip=True)
                remaining_faulty = '0'

        UserManager.log_audit(
            actor_id,
            'FAULTY_COMPONENT_REWORK',
            'StageFinishedProduct',
            str(reworked_item['id']),
            pu.id,
            {'stage_key': stage_key, 'reworked_qty': reworked_item['quantity']},
        )
        return {
            'success': True,
            'message': f"Moved {reworked_item['quantity']} unit(s) of '{reworked_item['name']}' to Processing for rework.",
            'reworked_item': reworked_item,
            'remaining_faulty_qty': remaining_faulty,
        }, 200

    @classmethod
    def attach_subcomponent(
        cls,
        pu_id,
        stage_key: str,
        target_product_id,
        payload: dict,
        actor_id: str,
        actor_name: str,
    ) -> tuple[dict, int]:
        """Attach/consume a reserved (or upstream available) component directly onto an
        existing traceable serial in Processing — preserving the target's id and serial_number
        while decrementing source stock and appending to bom_components (RISK-01 Option B).
        """
        from django.utils import timezone as dj_tz

        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Production unit or Work Center not found.'}, 404

        src_id = str(payload.get('source_product_id') or '').strip()
        if not src_id:
            return {'error': 'source_product_id is required.'}, 400
        try:
            target_uuid = uuid.UUID(str(target_product_id))
            src_uuid = uuid.UUID(src_id)
        except ValueError:
            return {'error': 'Invalid product UUID.'}, 400
        if target_uuid == src_uuid:
            return {'error': 'Cannot attach a component to itself.'}, 400

        req_qty_raw = payload.get('quantity', 1)
        try:
            req_qty = parse_qty(req_qty_raw, 0.0)
        except (TypeError, ValueError):
            req_qty = 0.0
        if req_qty <= 0:
            return {'error': 'Quantity must be a positive number.'}, 400

        now_iso = dj_tz.now().isoformat()
        with DatabaseManager.atomic():
            target = StageFinishedProduct.objects.select_for_update().filter(
                id=target_uuid, production_unit=pu
            ).first()
            if not target:
                return {'error': 'Target workpiece not found.'}, 404
            if target.status in (ComponentStatus.CONSUMED, ComponentStatus.DROPPED):
                return {'error': f"Target workpiece is '{target.status}' and cannot be modified."}, 409
            if target.reserved_by != actor_id or target.reserved_for_stage != stage_key:
                return {'error': 'Target workpiece must be reserved by you in this Work Center.'}, 403

            target_tc = TrackedComponent.from_model(target)
            if not target_tc.is_traceable:
                return {'error': 'In-place sub-component attachment requires a traceable target serial.'}, 400

            src = StageFinishedProduct.objects.select_for_update().filter(
                id=src_uuid, production_unit=pu
            ).first()
            if not src:
                return {'error': 'Source component not found.'}, 404
            if src.status in (ComponentStatus.CONSUMED, ComponentStatus.DROPPED):
                return {'error': f"Source component is already '{src.status}'."}, 409
            if src.inspection_status == InspectionStatus.FAULTY or src.status == ComponentStatus.REJECTED:
                return {'error': 'Cannot attach a FAULTY or REJECTED component.'}, 409

            reserved_by_me = (src.reserved_by == actor_id and src.reserved_for_stage == stage_key)
            allowed_sources = {str(s).upper() for s in (stage.source_stages or [])}
            available_upstream = (
                src.status == ComponentStatus.AVAILABLE
                and not src.reserved_by
                and (not allowed_sources or src.stage_key.upper() in allowed_sources)
            )
            if not reserved_by_me and not available_upstream:
                return {'error': 'Source component must be reserved by you in this Work Center or available from an upstream source.'}, 409

            # RISK-03: Enforce configured input BoM part-number check when bom_inputs is defined
            wc = WorkCenterFactory.from_model(stage)
            if wc.bom_inputs and not wc.allows_input_component(src.stage_key, src.product_code):
                return {'error': f"Component '{src.product_code}' from '{src.stage_key}' is not allowed in the configured input BoM for '{stage_key}'."}, 400

            src_tc = TrackedComponent.from_model(src)
            if src_tc.is_traceable:
                if src.consumed_by_product_id and str(src.consumed_by_product_id) != str(target.id):
                    return {'error': f"Serialized component '{src.serial_number}' is already installed in another assembly."}, 409
                src_sn_u = (src.serial_number or '').strip().upper()
                others = StageFinishedProduct.objects.filter(
                    production_unit=pu
                ).exclude(id=target.id).exclude(status=ComponentStatus.DROPPED)
                for other in others:
                    for b_entry in (other.bom_components or []):
                        if not isinstance(b_entry, dict):
                            continue
                        b_sid = str(b_entry.get('source_product_id') or '').strip()
                        b_sn = str(b_entry.get('serial_number') or b_entry.get('uid') or '').strip().upper()
                        if b_sid == str(src.id) or (src_sn_u and b_sn == src_sn_u and b_entry.get('is_traceable') is not False):
                            return {'error': f"Serialized component '{src.serial_number}' is already allocated to '{other.serial_number}'."}, 409
                if abs(req_qty - 1.0) > 1e-9:
                    return {'error': 'Traceable sub-component quantity must be 1.'}, 400
                qty_used = 1.0
                remaining_qty = 0.0
                src.status = ComponentStatus.CONSUMED
                src.consumed_by_product_id = target.id
                src.consumed_in_stage = stage_key
                src.reserved_by = ''
                src.reserved_by_name = ''
                src.reserved_for_stage = ''
                src.reserved_at = None
                src.save()
            else:
                avail = src_tc.quantity
                if req_qty > avail + 1e-9:
                    return {'error': f'Insufficient quantity (available {format_qty(avail)}).'}, 400
                qty_used = req_qty
                remaining_qty = max(0.0, avail - qty_used)
                src_imm = dict(src.immutable_fields or {})
                src_imm['quantity'] = format_qty(remaining_qty)
                src_imm['Quantity'] = format_qty(remaining_qty)
                src.immutable_fields = src_imm
                if remaining_qty <= 1e-9:
                    src.status = ComponentStatus.CONSUMED
                    src.consumed_by_product_id = target.id
                    src.consumed_in_stage = stage_key
                    src.reserved_by = ''
                    src.reserved_by_name = ''
                    src.reserved_for_stage = ''
                    src.reserved_at = None
                src.save()

            bom = list(target.bom_components or [])
            merged = False
            if not src_tc.is_traceable:
                for entry in bom:
                    if (
                        isinstance(entry, dict)
                        and str(entry.get('source_product_id') or '') == str(src.id)
                        and str(entry.get('attached_in_stage') or entry.get('source_stage_key') or '') == stage_key
                    ):
                        entry['quantity'] = format_qty(parse_qty(entry.get('quantity'), 0.0) + qty_used)
                        merged = True
                        break
            if not merged:
                bom.append({
                    'source_product_id': str(src.id),
                    'item_code': src.product_code,
                    'component_name': src.product_name,
                    'name': src.product_name,
                    'serial_number': src.serial_number,
                    'uid': src.serial_number,
                    'allocated_serial_number': src.serial_number,
                    'source_stage_key': src.stage_key,
                    'source_type': 'PREVIOUS_STAGE',
                    'quantity': format_qty(qty_used),
                    'is_traceable': src_tc.is_traceable,
                    'attached_in_stage': stage_key,
                    'attached_by': actor_name,
                    'attached_at': now_iso,
                })
            target.bom_components = bom
            t_imm = dict(target.immutable_fields or {})
            t_hist = list(t_imm.get('faulty_resolution_history') or [])
            t_hist.append({
                'action': 'ATTACH_SUBCOMPONENT',
                'stage_key': stage_key,
                'source_product_id': str(src.id),
                'source_code': src.product_code,
                'source_serial_number': src.serial_number,
                'quantity': format_qty(qty_used),
                'notes': f"Attached {format_qty(qty_used)} x {src.product_code} ({src.serial_number})",
                'resolved_by': actor_name,
                'resolved_at': now_iso,
            })
            t_imm['faulty_resolution_history'] = t_hist
            target.immutable_fields = t_imm
            target.save(update_fields=['bom_components', 'immutable_fields'])

        UserManager.log_audit(
            actor_id,
            'ATTACH_SUBCOMPONENT_IN_PLACE',
            'StageFinishedProduct',
            str(target.id),
            pu.id,
            {
                'stage_key': stage_key,
                'target_serial_number': target.serial_number,
                'source_product_id': str(src.id),
                'source_code': src.product_code,
                'source_serial_number': src.serial_number,
                'attached_qty': format_qty(qty_used),
                'remaining_source_qty': format_qty(remaining_qty),
            },
        )
        return {
            'success': True,
            'message': f"Attached {format_qty(qty_used)} x '{src.product_name}' to {target.serial_number}.",
            'target_product_id': str(target.id),
            'target_serial_number': target.serial_number,
            'source_product_id': str(src.id),
            'attached_qty': format_qty(qty_used),
            'remaining_source_qty': format_qty(remaining_qty),
            'bom_components': target.bom_components,
        }, 200
