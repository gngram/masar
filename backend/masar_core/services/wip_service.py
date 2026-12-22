"""WipService — Work-in-Progress (WIP) assembly lifecycle service.

Mirrored 1:1 by frontend/js/services/WipService.js.
All methods return `(payload_dict, http_status_int)` so DRF views remain thin.
"""
import re
import uuid

from django.utils import timezone

from backend.apps.identity.models import (
    MasterBomComponent,
    PipelineStage,
    ProductionUnit,
    StageFinishedProduct,
    TrackingParameter,
)
from backend.masar_core.domain.component import TrackedComponent, format_qty, parse_qty
from backend.masar_core.domain.enums import (
    AuditAction,
    ComponentStatus,
    InspectionStatus,
)
from backend.masar_core.domain.work_centers import WorkCenterFactory
from backend.masar_core.managers.database_manager import DatabaseManager
from backend.masar_core.managers.file_manager import FileManager
from backend.masar_core.managers.user_manager import UserManager
from backend.masar_core.services.component_flow_service import ComponentFlowService

_WIP_SERIAL_PREFIX = '__WIP__-'


class WipService:
    """Domain service orchestrating multi-operator WIP assembly outputs."""

    @staticmethod
    def sanitize_uid_prefix(raw: str) -> str:
        cleaned = re.sub(r'[^A-Za-z0-9_-]+', '-', str(raw or '').strip()).strip('-')
        return cleaned[:48]

    @staticmethod
    def is_wip_placeholder(serial: str) -> bool:
        return not serial or str(serial).startswith(_WIP_SERIAL_PREFIX)

    @staticmethod
    def owner_matches(wip_prod, actor_id: str) -> bool:
        owner = str(wip_prod.reserved_by or '').strip().lower()
        if not owner:
            return True
        return bool(actor_id) and owner == actor_id.strip().lower()

    @staticmethod
    def evaluate_bom_requirements(pu, stage_obj, wip_prod) -> dict:
        required = [
            b for b in (stage_obj.bom_inputs or [])
            if isinstance(b, dict) and (b.get('component_id') or b.get('item_code'))
        ]
        attached = [b for b in (wip_prod.bom_components or []) if isinstance(b, dict)]
        stage_names = {s.stage_key: s.name for s in PipelineStage.objects.filter(production_unit=pu)}
        bom_trace_map = {
            b.component_id.strip().upper(): bool(b.is_traceable)
            for b in MasterBomComponent.objects.filter(production_unit=pu)
        }

        requirements = []
        progress_items = []
        missing_components = []
        complete_count = 0

        for req in required:
            code = str(req.get('component_id') or req.get('item_code') or '').strip()
            code_upper = code.upper()
            req_name = str(req.get('component_name') or req.get('name') or code)
            req_unit = str(req.get('unit') or 'PCS')
            src_stage_key = str(req.get('source_stage_key') or '').strip().upper()
            req_qty_num = parse_qty(req.get('quantity'), 1.0)
            is_tr = bom_trace_map.get(code_upper, bool(req.get('is_traceable', True)))

            added_items = []
            added_qty_num = 0.0
            for entry in attached:
                e_code = str(entry.get('item_code') or entry.get('component_id') or '').strip().upper()
                e_src = str(entry.get('source_stage_key') or '').strip().upper()
                if e_code != code_upper:
                    continue
                if src_stage_key and e_src and e_src != src_stage_key:
                    continue
                e_qty = parse_qty(entry.get('quantity'), 1.0)
                added_qty_num += e_qty
                added_items.append({
                    'source_product_id': str(entry.get('source_product_id') or ''),
                    'item_code': entry.get('item_code') or code,
                    'name': entry.get('name') or entry.get('component_name') or req_name,
                    'serial_number': entry.get('serial_number') or entry.get('allocated_serial_number') or '',
                    'uid': entry.get('uid') or entry.get('serial_number') or '',
                    'source_stage_key': e_src or src_stage_key,
                    'source_stage_name': stage_names.get(e_src or src_stage_key, e_src or src_stage_key),
                    'quantity': format_qty(e_qty),
                    'is_traceable': bool(entry.get('is_traceable', is_tr)),
                })

            rem_num = max(0.0, req_qty_num - added_qty_num)
            is_ok = added_qty_num + 1e-9 >= req_qty_num
            if is_ok:
                complete_count += 1
            else:
                missing_components.append({
                    'item_code': code,
                    'name': req_name,
                    'source_stage_key': src_stage_key,
                    'required_qty': format_qty(req_qty_num),
                    'bound_qty': format_qty(added_qty_num),
                    'remaining_qty': format_qty(rem_num),
                    'complete': False,
                })

            requirements.append({
                'item_code': code,
                'name': req_name,
                'unit': req_unit,
                'source_stage_key': src_stage_key,
                'source_stage_name': stage_names.get(src_stage_key, src_stage_key or 'Upstream'),
                'is_traceable': is_tr,
                'required_qty': format_qty(req_qty_num),
                'required_qty_num': req_qty_num,
                'added_qty': format_qty(added_qty_num),
                'added_qty_num': added_qty_num,
                'remaining_qty': format_qty(rem_num),
                'remaining_qty_num': rem_num,
                'is_complete': is_ok,
                'added_items': added_items,
            })
            progress_items.append({
                'item_code': code.upper(),
                'name': req_name,
                'required_qty': format_qty(req_qty_num),
                'bound_qty': format_qty(added_qty_num),
                'complete': is_ok,
            })

        return {
            'bom_requirements': requirements,
            'missing_components': missing_components,
            'bom_progress': {
                'required_count': len(required),
                'complete_count': complete_count,
                'all_complete': complete_count == len(required),
                'items': progress_items,
            },
        }

    @staticmethod
    def evaluate_params_progress(pu, stage_obj, wip_prod) -> dict:
        keys = stage_obj.assigned_parameters or []
        param_map = {p.param_key: p for p in TrackingParameter.objects.filter(production_unit=pu, param_key__in=keys)}
        vals = wip_prod.parameter_values if isinstance(wip_prod.parameter_values, dict) else {}
        missing_required = []
        missing_required_names = []
        required_count = 0
        recorded_count = 0

        for k in keys:
            pdef = param_map.get(k)
            raw = vals.get(k)
            val_str = str(raw.get('value') if isinstance(raw, dict) else (raw or '')).strip()
            if val_str:
                recorded_count += 1
            if pdef and pdef.is_required:
                required_count += 1
                if not val_str:
                    missing_required.append(k)
                    missing_required_names.append(pdef.name or k)

        return {
            'assigned_count': len(keys),
            'total_params': len(keys),
            'required_params_count': required_count,
            'recorded_params_count': recorded_count,
            'missing_required': missing_required,
            'missing_required_params': missing_required_names,
            'all_required_complete': len(missing_required) == 0,
        }

    @classmethod
    def serialize_wip(cls, pu, stage_obj, wip_prod) -> dict:
        data = TrackedComponent.from_model(wip_prod).to_dict()
        if cls.is_wip_placeholder(wip_prod.serial_number):
            data['serial_number'] = ''
            data['uid'] = ''

        bom_eval = cls.evaluate_bom_requirements(pu, stage_obj, wip_prod)
        bom_prog = bom_eval['bom_progress']
        params_prog = cls.evaluate_params_progress(pu, stage_obj, wip_prod)
        imm = data.get('immutable_fields') or {}

        assigned_keys = stage_obj.assigned_parameters or []
        has_any_recorded = params_prog['recorded_params_count'] > 0
        data_complete = params_prog['all_required_complete'] and (not assigned_keys or has_any_recorded)
        bom_complete = bom_prog['all_complete']

        data.update({
            'bom_requirements': bom_eval['bom_requirements'],
            'bom_progress': bom_prog,
            'params_progress': params_prog,
            'bom_complete': bom_complete,
            'data_complete': data_complete,
            'can_finish': bom_complete and data_complete,
            'total_required_types': bom_prog['required_count'],
            'completed_types': bom_prog['complete_count'],
            'missing_components': bom_eval['missing_components'],
            'missing_required': params_prog['missing_required'],
            'missing_required_params': params_prog['missing_required_params'],
            'total_params': params_prog['total_params'],
            'required_params_count': params_prog['required_params_count'],
            'recorded_params_count': params_prog['recorded_params_count'],
            'uid_prefix': str(imm.get('uid_prefix') or ''),
            'quantity': format_qty(imm.get('quantity', imm.get('Quantity', 1))),
        })
        return data

    @classmethod
    def list_wips(cls, pu_id, stage_key: str, actor_id: str, is_admin: bool = False) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Work Center not found.'}, 404

        wc = WorkCenterFactory.from_model(stage)
        defined_outputs = wc.get_defined_outputs()

        qs = [
            w for w in StageFinishedProduct.objects.filter(
                production_unit=pu, stage_key=stage_key, status=ComponentStatus.WIP
            ).order_by('-created_at')
            if not (isinstance(w.immutable_fields, dict) and w.immutable_fields.get('intake_wip'))
        ]
        if not is_admin and actor_id:
            qs = [w for w in qs if cls.owner_matches(w, actor_id)]
        items = [cls.serialize_wip(pu, stage, w) for w in qs]
        return {
            'wip_outputs': items,
            'data': items,
            'count': len(items),
            'defined_outputs': defined_outputs,
        }, 200

    @classmethod
    def start_wip(cls, pu_id, stage_key: str, payload: dict, actor_id: str, actor_name: str) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Work Center not found.'}, 404

        wc = WorkCenterFactory.from_model(stage)
        defined_outputs = wc.get_defined_outputs()
        req_code = str(payload.get('product_code') or '').strip()
        if defined_outputs:
            if not req_code:
                prod_code = defined_outputs[0]['item_code']
                prod_name = defined_outputs[0]['name']
            else:
                matched = next((o for o in defined_outputs if o['item_code'].upper() == req_code.upper()), None)
                if not matched:
                    return {'error': f"Output product '{req_code}' is not configured for Work Center '{stage_key}'."}, 400
                prod_code = matched['item_code']
                prod_name = str(payload.get('product_name') or matched['name']).strip()
        else:
            prod_code = req_code
            prod_name = str(payload.get('product_name') or prod_code).strip()
        if not prod_code:
            return {'error': 'product_code is required to start a WIP output.'}, 400

        is_tr = ComponentFlowService.resolve_is_traceable(pu, prod_code, payload)
        qty_str = '1' if is_tr else format_qty(parse_qty(payload.get('quantity'), 1.0))
        uid_prefix = cls.sanitize_uid_prefix(payload.get('uid_prefix') or '')
        placeholder_sn = f'{_WIP_SERIAL_PREFIX}{uuid.uuid4().hex[:12].upper()}'

        with DatabaseManager.atomic():
            wip = StageFinishedProduct.objects.create(
                production_unit=pu,
                stage_key=stage_key,
                serial_number=placeholder_sn,
                product_code=prod_code,
                product_name=prod_name,
                status=ComponentStatus.WIP,
                inspection_status=InspectionStatus.PENDING,
                component_origin='MANUFACTURED',
                immutable_fields={
                    'is_traceable': is_tr,
                    'Quantity': qty_str,
                    'quantity': qty_str,
                    'uid_prefix': uid_prefix,
                },
                bom_components=[],
                parameter_values={},
                reserved_by=actor_id,
                reserved_by_name=actor_name,
                reserved_for_stage=stage_key,
                reserved_at=timezone.now(),
                created_by=actor_name,
            )
        UserManager.log_audit(actor_id, AuditAction.START_WIP, 'StageFinishedProduct', str(wip.id), pu.id, {'product_code': prod_code})
        ser = cls.serialize_wip(pu, stage, wip)
        return {'success': True, 'message': f"Started work on '{prod_name}'.", 'wip_output': ser, **ser}, 201

    @classmethod
    def get_wip(cls, pu_id, stage_key: str, wip_id, actor_id: str, is_admin: bool = False) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        wip = StageFinishedProduct.objects.filter(production_unit=pu, stage_key=stage_key, id=wip_id).first() if pu else None
        if not wip or not stage:
            return {'error': 'WIP output not found.'}, 404
        if not is_admin and not cls.owner_matches(wip, actor_id):
            return {'error': 'This WIP output belongs to another operator.'}, 403
        ser = cls.serialize_wip(pu, stage, wip)
        return {'wip_output': ser, **ser}, 200

    @classmethod
    def update_wip(cls, pu_id, stage_key: str, wip_id, payload: dict, actor_id: str) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        wip = StageFinishedProduct.objects.filter(
            production_unit=pu, stage_key=stage_key, id=wip_id, status=ComponentStatus.WIP
        ).first() if pu else None
        if not wip or not stage:
            return {'error': 'Active WIP output not found.'}, 404
        if not cls.owner_matches(wip, actor_id):
            return {'error': 'Only the owning operator can update this WIP output.'}, 403

        if 'parameter_values' in payload and isinstance(payload['parameter_values'], dict):
            cleaned, err = ComponentFlowService.validate_stage_params(pu, stage, payload['parameter_values'])
            if err:
                return {'error': err}, 400
            merged = dict(wip.parameter_values or {})
            merged.update(cleaned)
            wip.parameter_values = merged
        imm = dict(wip.immutable_fields or {})
        imm_changed = False
        if 'uid_prefix' in payload:
            imm['uid_prefix'] = cls.sanitize_uid_prefix(payload.get('uid_prefix') or '')
            imm_changed = True
        if 'quantity' in payload and not bool(imm.get('is_traceable', True)):
            q_val = parse_qty(payload.get('quantity'), 1.0)
            if q_val <= 0:
                return {'error': 'Output quantity must be greater than 0.'}, 400
            q_str = format_qty(q_val)
            imm['quantity'] = q_str
            imm['Quantity'] = q_str
            imm_changed = True
        if imm_changed:
            wip.immutable_fields = imm
        wip.save()
        FileManager.link_pdf_attachments_to_product(pu, wip, wip.immutable_fields, wip.parameter_values)
        ser = cls.serialize_wip(pu, stage, wip)
        return {'success': True, 'message': 'WIP stage data saved.', 'wip_output': ser, **ser}, 200

    @classmethod
    def cancel_wip(cls, pu_id, stage_key: str, wip_id, actor_id: str) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        with DatabaseManager.atomic():
            wip = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, stage_key=stage_key, id=wip_id, status=ComponentStatus.WIP
            ).first()
            if not wip:
                return {'error': 'Active WIP output not found.'}, 404
            if not cls.owner_matches(wip, actor_id):
                return {'error': 'Only the owning operator can cancel this WIP output.'}, 403
            for entry in (wip.bom_components or []):
                if isinstance(entry, dict):
                    TrackedComponent.restore_wip_subcomponent_stock(pu, entry)
            wip.delete()
        UserManager.log_audit(actor_id, AuditAction.DELETE_WIP, 'StageFinishedProduct', str(wip_id), pu.id)
        return {'success': True, 'message': 'WIP output discarded and subcomponents restored.'}, 200

    @classmethod
    def bind_subcomponent(cls, pu_id, stage_key: str, wip_id, payload: dict, actor_id: str, actor_name: str) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Work Center not found.'}, 404

        src_id = str(payload.get('source_product_id') or '').strip()
        if not src_id:
            return {'error': 'source_product_id is required.'}, 400
        try:
            src_uuid = uuid.UUID(src_id)
        except (ValueError, TypeError):
            return {'error': 'Invalid source_product_id UUID.'}, 400
        bind_qty = parse_qty(payload.get('quantity'), 1.0)

        with DatabaseManager.atomic():
            wip = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, stage_key=stage_key, id=wip_id, status=ComponentStatus.WIP
            ).first()
            src = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, id=src_uuid
            ).first()
            if not wip or not src:
                return {'error': 'WIP output or source component not found.'}, 404
            if not cls.owner_matches(wip, actor_id):
                return {'error': 'Only the owning operator can modify this WIP output.'}, 403

            src_tc = TrackedComponent.from_model(src)
            if src_tc.is_faulty:
                return {'error': 'Faulty or rejected components cannot be added to a WIP output.'}, 409

            bom_eval = cls.evaluate_bom_requirements(pu, stage, wip)
            reqs = bom_eval['bom_requirements']
            matched_req = None
            if reqs:
                src_code_u = (src.product_code or '').strip().upper()
                src_stage_u = (src.stage_key or '').strip().upper()
                matched_req = next(
                    (
                        r for r in reqs
                        if r['item_code'].upper() == src_code_u
                        and (not r['source_stage_key'] or r['source_stage_key'] == src_stage_u)
                    ),
                    None,
                )
                if not matched_req:
                    return {'error': f"Component '{src.product_code}' from '{src.stage_key}' is not in the configured input BoM for '{stage_key}'."}, 400

            if src_tc.is_traceable:
                if src.status == ComponentStatus.CONSUMED:
                    return {'error': 'Component is already consumed.'}, 409
                if src.status == ComponentStatus.DROPPED:
                    return {'error': 'Component has been dropped as faulty.'}, 409
                if src.consumed_by_product_id and str(src.consumed_by_product_id) != str(wip.id):
                    return {'error': f"Serialized component '{src.serial_number}' is already installed in another assembly."}, 409
                if src.status == ComponentStatus.RESERVED and (src.reserved_by or '').strip().lower() != actor_id:
                    return {'error': f'Component is reserved by {src.reserved_by_name or src.reserved_by}.'}, 409
                # Global reuse guard: ensure no other active/finished product already claims this serial in bom_components
                already_used = StageFinishedProduct.objects.filter(
                    production_unit=pu
                ).exclude(id=wip.id).exclude(status=ComponentStatus.DROPPED)
                src_sn_u = (src.serial_number or '').strip().upper()
                for other in already_used:
                    for b_entry in (other.bom_components or []):
                        if not isinstance(b_entry, dict):
                            continue
                        b_sid = str(b_entry.get('source_product_id') or '').strip()
                        b_sn = str(b_entry.get('serial_number') or b_entry.get('uid') or '').strip().upper()
                        if b_sid == str(src.id) or (src_sn_u and b_sn == src_sn_u and b_entry.get('is_traceable') is not False):
                            return {'error': f"Serialized component '{src.serial_number}' is already allocated to '{other.serial_number}'."}, 409
                if matched_req and matched_req['remaining_qty_num'] < 1.0 - 1e-9:
                    return {'error': f"Required quantity for '{matched_req['name']}' is already satisfied."}, 400
                src.status = ComponentStatus.RESERVED
                src.reserved_by = actor_id
                src.reserved_by_name = actor_name
                src.reserved_for_stage = stage_key
                src.reserved_at = timezone.now()
                src.consumed_by_product_id = wip.id
                src.consumed_in_stage = stage_key
                src.save(update_fields=[
                    'status', 'reserved_by', 'reserved_by_name', 'reserved_for_stage',
                    'reserved_at', 'consumed_by_product_id', 'consumed_in_stage',
                ])
                qty_used = 1.0
            else:
                avail = src_tc.quantity
                if bind_qty <= 0 or bind_qty > avail + 1e-9:
                    return {'error': f'Insufficient quantity (available {format_qty(avail)}).'}, 400
                if matched_req and bind_qty > matched_req['remaining_qty_num'] + 1e-9:
                    return {'error': f"Quantity exceeds remaining required amount ({matched_req['remaining_qty']}) for '{matched_req['name']}'."}, 400
                rem = avail - bind_qty
                imm = dict(src.immutable_fields or {})
                imm['quantity'] = format_qty(rem)
                imm['Quantity'] = format_qty(rem)
                src.immutable_fields = imm
                if rem <= 1e-9:
                    src.status = ComponentStatus.CONSUMED
                    src.consumed_by_product_id = wip.id
                    src.consumed_in_stage = stage_key
                src.save()
                qty_used = bind_qty

            bom = list(wip.bom_components or [])
            merged_existing = False
            if not src_tc.is_traceable:
                for entry in bom:
                    if isinstance(entry, dict) and str(entry.get('source_product_id')) == str(src.id):
                        new_q = parse_qty(entry.get('quantity'), 0.0) + qty_used
                        entry['quantity'] = format_qty(new_q)
                        merged_existing = True
                        break
            if not merged_existing:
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
                })
            wip.bom_components = bom
            wip.save(update_fields=['bom_components'])

        UserManager.log_audit(actor_id, AuditAction.BIND_WIP_SUBCOMPONENT, 'StageFinishedProduct', str(wip.id), pu.id, {'source_id': str(src.id)})
        ser = cls.serialize_wip(pu, stage, wip)
        return {'success': True, 'message': f"Added '{src.product_name}' to WIP output.", 'wip_output': ser, **ser}, 200

    @classmethod
    def remove_subcomponent(cls, pu_id, stage_key: str, wip_id, src_id: str, actor_id: str) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        src_id = str(src_id or '').strip()
        if not pu or not stage or not src_id:
            return {'error': 'source_product_id is required.'}, 400
        with DatabaseManager.atomic():
            wip = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, stage_key=stage_key, id=wip_id, status=ComponentStatus.WIP
            ).first()
            if not wip:
                return {'error': 'Active WIP output not found.'}, 404
            if not cls.owner_matches(wip, actor_id):
                return {'error': 'Only the owning operator can modify this WIP output.'}, 403
            kept = []
            removed = None
            for entry in (wip.bom_components or []):
                if not removed and isinstance(entry, dict) and str(entry.get('source_product_id')) == src_id:
                    removed = entry
                else:
                    kept.append(entry)
            if not removed:
                return {'error': 'Subcomponent not bound to this WIP output.'}, 404
            TrackedComponent.restore_wip_subcomponent_stock(pu, removed)
            wip.bom_components = kept
            wip.save(update_fields=['bom_components'])
        ser = cls.serialize_wip(pu, stage, wip)
        return {'success': True, 'message': 'Subcomponent removed and restored to stock.', 'wip_output': ser, **ser}, 200

    @classmethod
    def finish_wip(cls, pu_id, stage_key: str, wip_id, payload: dict, actor_id: str) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Work Center not found.'}, 404
        with DatabaseManager.atomic():
            wip = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, stage_key=stage_key, id=wip_id, status=ComponentStatus.WIP
            ).first()
            if not wip:
                return {'error': 'Active WIP output not found.'}, 404
            if not cls.owner_matches(wip, actor_id):
                return {'error': 'Only the owning operator can finish this WIP output.'}, 403
            if isinstance(payload.get('parameter_values'), dict):
                cleaned, err = ComponentFlowService.validate_stage_params(pu, stage, payload['parameter_values'])
                if err:
                    return {'error': err}, 400
                merged = dict(wip.parameter_values or {})
                merged.update(cleaned)
                wip.parameter_values = merged
            ser_check = cls.serialize_wip(pu, stage, wip)
            if not ser_check['bom_complete']:
                return {
                    'error': 'Cannot finish WIP output until all required BoM sub-components are added.',
                    'missing_components': ser_check['missing_components'],
                }, 400
            if not ser_check['data_complete']:
                return {
                    'error': 'Cannot finish WIP output until required stage parameters are recorded.',
                    'missing_required': ser_check['missing_required'],
                    'missing_required_params': ser_check['missing_required_params'],
                }, 400

            imm = dict(wip.immutable_fields or {})
            is_tr = bool(imm.get('is_traceable', True))
            if cls.is_wip_placeholder(wip.serial_number):
                if is_tr:
                    custom_prefix = cls.sanitize_uid_prefix(payload.get('uid_prefix') or imm.get('uid_prefix') or '')
                    uid, _ = ComponentFlowService.generate_server_time_uid(
                        pu, stage, stage_key, product_code=wip.product_code, custom_prefix=custom_prefix, prefer_widget_prefix=False
                    )
                    wip.serial_number = uid
                else:
                    wip.serial_number = TrackedComponent.generate_batch_key(wip.product_code or 'ITEM', 'LOT')

            now_ts = timezone.now()
            for entry in (wip.bom_components or []):
                if not isinstance(entry, dict) or not bool(entry.get('is_traceable', True)):
                    continue
                src_id = str(entry.get('source_product_id') or '').strip()
                if not src_id:
                    continue
                try:
                    src = StageFinishedProduct.objects.select_for_update().filter(
                        production_unit=pu, id=uuid.UUID(src_id)
                    ).first()
                    if src and src.status != ComponentStatus.CONSUMED:
                        TrackedComponent.from_model(src).consume_into(wip, stage_key)
                except (ValueError, TypeError):
                    pass

            wip.status = ComponentStatus.AVAILABLE
            wip.inspection_status = str(payload.get('inspection_status') or InspectionStatus.OK).upper()
            wip.reserved_by = ''
            wip.reserved_by_name = ''
            wip.reserved_for_stage = ''
            wip.reserved_at = None
            wip.created_at = now_ts
            wip.save()

        FileManager.link_pdf_attachments_to_product(pu, wip, wip.immutable_fields, wip.parameter_values)
        UserManager.log_audit(actor_id, AuditAction.FINISH_WIP, 'StageFinishedProduct', str(wip.id), pu.id, {'serial_number': wip.serial_number})
        prod_dict = TrackedComponent.from_model(wip).to_dict()
        return {
            'success': True,
            'message': f"Completed '{wip.product_name}' ({wip.serial_number}).",
            'product': prod_dict,
            'wip_output': prod_dict,
            **prod_dict,
        }, 200
