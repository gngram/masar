"""ComponentFlowService — operational component lifecycle & traceability service.

Mirrored 1:1 by frontend/js/services/ComponentFlowService.js.
All methods return `(payload_dict, http_status_int)` so DRF views remain thin.
"""
import uuid
from datetime import datetime, timezone as dt_timezone

from django.db import models

from backend.apps.identity.models import (
    ComponentPdfAttachment,
    MasterBomComponent,
    PipelineStage,
    ProductionUnit,
    StageFinishedProduct,
    TrackingParameter,
)
from backend.masar_core.domain.component import (
    BomComponent,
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


class ComponentFlowService:
    """Domain service orchestrating Work Center component flows and BoM traceability."""

    @staticmethod
    def get_source_stages(pu, stage):
        configured = [str(k).strip().upper() for k in (stage.source_stages or []) if str(k).strip()]
        if configured:
            return list(
                PipelineStage.objects.filter(
                    production_unit=pu, stage_key__in=configured
                ).order_by('sequence_num', 'id')
            )
        all_stages = list(
            PipelineStage.objects.filter(production_unit=pu).order_by('sequence_num', 'id')
        )
        top_level = [s for s in all_stages if not (s.parent_stage_key or '').strip()]
        children_by_parent: dict[str, list] = {}
        for s in all_stages:
            pkey = (s.parent_stage_key or '').strip()
            if pkey:
                children_by_parent.setdefault(pkey, []).append(s)
        ordered_wcs = []
        for top in top_level:
            if top.is_division:
                ordered_wcs.extend(children_by_parent.get(top.stage_key, []))
            else:
                ordered_wcs.append(top)
        idx = next((i for i, w in enumerate(ordered_wcs) if w.stage_key == stage.stage_key), -1)
        if idx > 0:
            if (stage.parent_stage_key or '').strip():
                top_idx = next((i for i, t in enumerate(top_level) if t.stage_key == stage.parent_stage_key), -1)
                prev_siblings = children_by_parent.get(stage.parent_stage_key, [])
                sib_idx = next((i for i, s in enumerate(prev_siblings) if s.stage_key == stage.stage_key), 0)
                if sib_idx > 0 and not (stage.output_items or []):
                    return [prev_siblings[sib_idx - 1]]
                if top_idx > 0:
                    prev_top = top_level[top_idx - 1]
                    if prev_top.is_division:
                        chs = children_by_parent.get(prev_top.stage_key, [])
                        if len(chs) > 1 and all(not (c.source_stages or []) for c in chs[1:]):
                            return chs
                        return [chs[-1]] if chs else []
                    return [prev_top]
            return [ordered_wcs[idx - 1]]
        return []

    @staticmethod
    def generate_server_time_uid(
        pu,
        stage,
        stage_key: str,
        product_code: str = '',
        custom_prefix: str = '',
        prefer_widget_prefix: bool = False,
        extra_used=None,
    ) -> tuple[str, str]:
        """Generate a unique server-time UID (`<PREFIX>-YYYYMMDD-HHMMSS[-NN]`)."""
        widgets = (stage.enabled_widgets if stage and isinstance(stage.enabled_widgets, dict) else {}) or {}
        cfg = widgets.get('auto_tag_generator') or {}
        widget_enabled = bool(cfg.get('enabled'))
        widget_prefix = str(cfg.get('prefix') or '').strip().rstrip('-')

        clean_custom = str(custom_prefix or '').strip().rstrip('-')
        clean_code = str(product_code or '').strip().rstrip('-')
        if clean_custom:
            prefix = clean_custom
        elif prefer_widget_prefix and widget_enabled and widget_prefix:
            prefix = widget_prefix
        elif clean_code:
            prefix = clean_code
        elif widget_prefix:
            prefix = widget_prefix
        else:
            prefix = (stage_key or 'UID')[:3].upper()

        ts = datetime.now(dt_timezone.utc).strftime('%Y%m%d-%H%M%S')
        base = f'{prefix}-{ts}'
        used = set(extra_used or [])

        def _uid_taken(candidate: str) -> bool:
            return candidate in used or StageFinishedProduct.objects.filter(
                models.Q(serial_number=candidate) | models.Q(immutable_fields__internal_component_id=candidate),
                production_unit=pu,
            ).exists()

        if not _uid_taken(base):
            return base, ts
        seq = 1
        while True:
            candidate = f'{base}-{str(seq).zfill(2)}'
            if not _uid_taken(candidate):
                return candidate, ts
            seq += 1

    @classmethod
    def generate_unique_uid(cls, pu, stage, stage_key: str, extra_used=None) -> str:
        uid, _ = cls.generate_server_time_uid(
            pu, stage, stage_key, prefer_widget_prefix=True, extra_used=extra_used
        )
        return uid

    @staticmethod
    def detect_faulty_from_fields(imm_fields: dict, param_values: dict) -> bool:
        """Return True when recorded physical_condition / test_status / inventory_status indicates faulty."""
        def _extract_val(d, key):
            raw = d.get(key)
            if isinstance(raw, dict):
                raw = raw.get('value')
            return str(raw or '').strip().lower()

        faulty_cond = {'damaged', 'faulty', 'defective', 'fail', 'failed', 'rejected', 'broken', 'ng'}
        for source in (param_values, imm_fields):
            if not isinstance(source, dict):
                continue
            cond = _extract_val(source, 'physical_condition') or _extract_val(source, 'Physical Condition')
            if cond in faulty_cond:
                return True
            tstat = _extract_val(source, 'test_status') or _extract_val(source, 'Test Status')
            if tstat in {'fail', 'failed', 'faulty', 'ng', 'rejected'}:
                return True
            istat = _extract_val(source, 'inventory_status') or _extract_val(source, 'Inventory Status')
            if istat in {'rejected', 'faulty', 'fail', 'failed'}:
                return True
        return False

    @staticmethod
    def resolve_is_traceable(pu, product_code: str, payload=None, imm_fields=None) -> bool:
        code = str(product_code or '').strip()
        if code and pu is not None:
            comp = MasterBomComponent.objects.filter(
                models.Q(production_unit=pu) | models.Q(production_unit__isnull=True),
                component_id__iexact=code,
            ).first()
            if comp is not None and not comp.is_traceable:
                return False
        for source in (payload, imm_fields):
            if isinstance(source, dict) and 'is_traceable' in source:
                val = source['is_traceable']
                if isinstance(val, bool):
                    return val
                s = str(val).strip().lower()
                if s in ('false', '0', 'no', 'n'):
                    return False
                if s in ('true', '1', 'yes', 'y'):
                    return True
        return True

    @staticmethod
    def validate_stage_params(
        pu,
        stage,
        raw_params: dict,
        enforce_required: bool = False,
    ) -> tuple[dict, str | None]:
        if not isinstance(raw_params, dict):
            raw_params = {}
        keys = stage.assigned_parameters or []
        param_models = list(TrackingParameter.objects.filter(production_unit=pu, param_key__in=keys))
        params = [Parameter.from_model(p) for p in param_models]
        wc = WorkCenterFactory.from_model(stage)
        return wc.validate_parameter_values(params, raw_params, enforce_required=enforce_required)

    @staticmethod
    def _find_product(pu_id, product_id):
        qs = StageFinishedProduct.objects.filter(production_unit_id=pu_id)
        try:
            return qs.filter(id=uuid.UUID(str(product_id))).first()
        except (ValueError, TypeError):
            return qs.filter(serial_number=str(product_id)).first()

    @classmethod
    def get_next_component_id(cls, pu_id, stage_key: str, product_code: str = '', custom_prefix: str = '') -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        if not pu:
            return {'error': 'Production unit not found'}, 404
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first()
        product_code = str(product_code or '').strip()
        custom_prefix = str(custom_prefix or '').strip()
        widgets = (stage.enabled_widgets if stage and isinstance(stage.enabled_widgets, dict) else {}) or {}
        widget_cfg = widgets.get('auto_tag_generator') or {}
        prefer_widget = bool(widget_cfg.get('enabled')) and not custom_prefix and not product_code
        wc = WorkCenterFactory.from_model(stage) if stage else None
        raw_widget_prefix = str(widget_cfg.get('prefix') or '').strip()
        uid_prefix = (custom_prefix or product_code or raw_widget_prefix.rstrip('-') or stage_key[:3].upper()).rstrip('-')
        prefix = custom_prefix or (
            raw_widget_prefix
            if prefer_widget and raw_widget_prefix
            else (product_code or (wc.get_autotag_prefix() if wc else f'{stage_key[:3].upper()}-'))
        )
        uid_val, server_ts = cls.generate_server_time_uid(
            pu,
            stage,
            stage_key,
            product_code=product_code,
            custom_prefix=custom_prefix,
            prefer_widget_prefix=prefer_widget or (not product_code),
        )
        try:
            digits = max(1, min(12, int(widget_cfg.get('digits', 5))))
        except (ValueError, TypeError):
            digits = 5
        include_date = bool(widget_cfg.get('include_date', True))
        seq_prefix = raw_widget_prefix or (f'{uid_prefix}-' if uid_prefix else 'ID-')
        if include_date:
            date_part = datetime.now(dt_timezone.utc).strftime('%Y%m%d')
            seq_base = f'{seq_prefix}{date_part}-'
        else:
            seq_base = seq_prefix
        seq_num = 1
        existing_icids = set(
            StageFinishedProduct.objects.filter(production_unit=pu)
            .exclude(immutable_fields__internal_component_id__isnull=True)
            .values_list('immutable_fields__internal_component_id', flat=True)
        )
        for cand_val in existing_icids:
            cs = str(cand_val or '')
            if cs.startswith(seq_base):
                tail = cs[len(seq_base):]
                if tail.isdigit():
                    seq_num = max(seq_num, int(tail) + 1)
        next_internal_id = f'{seq_base}{str(seq_num).zfill(digits)}'
        now_iso = datetime.now(dt_timezone.utc).isoformat()
        return {
            'stage_key': stage_key,
            'prefix': prefix,
            'uid_prefix': uid_prefix,
            'uid': uid_val,
            'next_id': next_internal_id,
            'internal_component_id': next_internal_id,
            'server_timestamp': server_ts,
            'server_iso': now_iso,
        }, 200

    @classmethod
    def list_available_inputs(cls, pu_id, stage_key: str, query: str = '', actor_id: str = '', can_work: bool = False) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Production unit or Work Center not found'}, 404

        q = str(query or '').strip().lower()
        first_key = ProductionUnitDomain.get_first_work_center_key(pu)
        is_first = (not stage.is_division and stage.stage_key == first_key)

        if is_first:
            configured_bom_map: dict[str, dict] = {}
            for bi in (stage.bom_inputs or []):
                if isinstance(bi, dict):
                    bc = str(bi.get('item_code') or bi.get('component_id') or '').strip().upper()
                    if bc:
                        configured_bom_map[bc] = bi

            output_codes: set[str] = set()
            if not configured_bom_map:
                for st in PipelineStage.objects.filter(production_unit=pu):
                    if st.output_product_code:
                        output_codes.add(str(st.output_product_code).strip().upper())
                    for oi in (st.output_items or []):
                        if isinstance(oi, dict):
                            oc = str(oi.get('item_code') or oi.get('component_id') or '').strip().upper()
                            if oc:
                                output_codes.add(oc)
            items = []
            qs = MasterBomComponent.objects.filter(
                models.Q(production_unit=pu) | models.Q(production_unit__isnull=True),
                is_active=True,
            ).order_by('component_name', 'component_id')
            for mc in qs:
                cid_u = mc.component_id.strip().upper()
                if configured_bom_map:
                    if cid_u not in configured_bom_map:
                        continue
                elif cid_u in output_codes:
                    continue
                if q and q not in mc.component_name.lower() and q not in mc.component_id.lower() and q not in (mc.category or '').lower():
                    continue
                d = BomComponent.from_model(mc).to_dict()
                cfg_entry = configured_bom_map.get(cid_u) or {}
                d.update({
                    'item_code': mc.component_id,
                    'name': mc.component_name,
                    'manufacturer': mc.supplier or '',
                    'default_quantity': format_qty(parse_qty(cfg_entry.get('quantity'), 1.0)) if cfg_entry else '1',
                    'source_type': 'BOM',
                })
                items.append(d)
            return {
                'input_source': 'BOM',
                'is_first_work_center': True,
                'has_configured_inputs': bool(configured_bom_map),
                'can_work': can_work,
                'source_stages': [],
                'items': items,
                'count': len(items),
            }, 200

        source_objs = cls.get_source_stages(pu, stage)
        prev_keys = [s.stage_key for s in source_objs]
        prev_names = {s.stage_key: s.name for s in source_objs}
        wc = WorkCenterFactory.from_model(stage)

        upstream_qs = (
            StageFinishedProduct.objects.filter(production_unit=pu, stage_key__in=prev_keys)
            .exclude(status__in=(ComponentStatus.CONSUMED, ComponentStatus.DROPPED, ComponentStatus.REJECTED))
            .exclude(inspection_status=InspectionStatus.FAULTY)
            .order_by('-created_at')
            if prev_keys
            else StageFinishedProduct.objects.none()
        )

        items = []
        allowed_input_codes = {
            str(b.get('item_code') or b.get('component_id') or '').strip().upper()
            for b in (stage.bom_inputs or [])
            if isinstance(b, dict) and (b.get('item_code') or b.get('component_id'))
        }
        for p in upstream_qs:
            if allowed_input_codes and (p.product_code or '').strip().upper() not in allowed_input_codes:
                continue
            if not wc.allows_input_component(p.stage_key, p.product_code):
                continue
            tc = TrackedComponent.from_model(p)
            imm = tc.immutable_fields
            pvals = tc.parameter_values
            icid = imm.get('internal_component_id') or pvals.get('internal_component_id') or ''
            if q:
                hay = f'{p.product_name} {p.product_code} {p.serial_number} {icid}'.lower()
                if q not in hay:
                    continue
            is_reserved = p.status == ComponentStatus.RESERVED
            reserved_by_me = (
                is_reserved
                and bool(actor_id)
                and (p.reserved_for_stage or '').strip().upper() == stage_key.upper()
                and (p.reserved_by or '').strip().lower() == actor_id
            )
            items.append({
                'id': str(p.id),
                'item_code': p.product_code,
                'name': p.product_name,
                'serial_number': p.serial_number,
                'uid': p.serial_number,
                'internal_component_id': str(icid),
                'stage_key': p.stage_key,
                'stage_name': prev_names.get(p.stage_key, p.stage_key),
                'status': p.status,
                'inspection_status': p.inspection_status,
                'is_traceable': tc.is_traceable,
                'manufacturer': str(imm.get('Manufacturer') or imm.get('manufacturer') or ''),
                'storage_location': str(imm.get('Storage Location') or imm.get('storage_location') or ''),
                'quantity': format_qty(tc.quantity),
                'initial_quantity': format_qty(imm.get('initial_quantity', tc.quantity)),
                'immutable_fields': imm,
                'parameter_values': pvals,
                'created_by': p.created_by,
                'created_at': p.created_at.isoformat() if p.created_at else None,
                'reserved_by': p.reserved_by or '',
                'reserved_by_name': p.reserved_by_name or '',
                'reserved_for_stage': p.reserved_for_stage or '',
                'reserved_at': p.reserved_at.isoformat() if p.reserved_at else None,
                'reserved_for_this_stage': is_reserved and (p.reserved_for_stage or '').strip().upper() == stage_key.upper(),
                'reserved_by_me': reserved_by_me,
                'can_reserve': can_work and p.status == ComponentStatus.AVAILABLE,
                'can_use': can_work and (p.status == ComponentStatus.AVAILABLE or reserved_by_me),
                'source_type': 'PREVIOUS_STAGE',
            })

        source_meta = [{'stage_key': s.stage_key, 'name': s.name} for s in source_objs]
        return {
            'input_source': 'PREVIOUS_STAGE',
            'is_first_work_center': False,
            'can_work': can_work,
            'source_stages': source_meta,
            'previous_stages': source_meta,
            'items': items,
            'count': len(items),
        }, 200

    @classmethod
    def reserve_component(cls, pu_id, stage_key: str, product_id, actor_id: str, actor_name: str) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Production unit or Work Center not found'}, 404
        source_keys = {s.stage_key for s in cls.get_source_stages(pu, stage)}

        with DatabaseManager.atomic():
            comp = StageFinishedProduct.objects.select_for_update().filter(production_unit=pu, id=product_id).first()
            if not comp:
                return {'error': 'Component not found'}, 404
            if source_keys and comp.stage_key not in source_keys:
                return {'error': f"Component from '{comp.stage_key}' is not a valid source input for '{stage_key}'."}, 400
            allowed_input_codes = {
                str(b.get('item_code') or b.get('component_id') or '').strip().upper()
                for b in (stage.bom_inputs or [])
                if isinstance(b, dict) and (b.get('item_code') or b.get('component_id'))
            }
            if allowed_input_codes and (comp.product_code or '').strip().upper() not in allowed_input_codes:
                return {'error': f"Component '{comp.product_code}' is not in the configured inputs for '{stage_key}'."}, 400
            tc = TrackedComponent.from_model(comp)
            try:
                tc.reserve(actor_id, actor_name, stage_key)
            except (PermissionError, ValueError) as exc:
                return {'error': str(exc)}, 409

        UserManager.log_audit(actor_id, AuditAction.RESERVE_COMPONENT, 'StageFinishedProduct', str(comp.id), pu.id, {'stage_key': stage_key})
        return {
            'message': f"Component '{comp.product_name}' ({comp.serial_number}) reserved for {actor_name}",
            'id': str(comp.id),
            'status': comp.status,
            'reserved_by': comp.reserved_by,
            'reserved_by_name': comp.reserved_by_name,
            'reserved_for_stage': comp.reserved_for_stage,
        }, 200

    @staticmethod
    def release_component(pu_id, stage_key: str, product_id, actor_id: str, is_admin: bool = False) -> tuple[dict, int]:
        with DatabaseManager.atomic():
            comp = StageFinishedProduct.objects.select_for_update().filter(production_unit_id=pu_id, id=product_id).first()
            if not comp:
                return {'error': 'Component not found'}, 404
            tc = TrackedComponent.from_model(comp)
            try:
                tc.release(actor_id, is_admin=is_admin)
            except PermissionError as exc:
                return {'error': str(exc)}, 403
            except ValueError as exc:
                return {'error': str(exc)}, 409

        UserManager.log_audit(actor_id, AuditAction.RELEASE_COMPONENT, 'StageFinishedProduct', str(comp.id), pu_id, {'stage_key': stage_key})
        return {'message': f"Reservation released for '{comp.product_name}'", 'id': str(comp.id), 'status': comp.status}, 200

    @staticmethod
    def list_stage_products(pu_id, stage_key: str, query_params: dict, can_work: bool = False) -> tuple[dict, int]:
        qs = StageFinishedProduct.objects.filter(production_unit_id=pu_id, stage_key=stage_key).order_by('-created_at')
        truthy = ('true', '1', 'yes')
        include_consumed = str(query_params.get('include_consumed', '')).lower() in truthy
        include_reserved = str(query_params.get('include_reserved', '')).lower() in truthy
        include_dropped = str(query_params.get('include_dropped', '')).lower() in truthy
        include_wip = str(query_params.get('include_wip', '')).lower() in truthy
        excluded_statuses = []
        if not include_consumed:
            excluded_statuses.append(ComponentStatus.CONSUMED)
            if 'include_dropped' not in query_params:
                excluded_statuses.append(ComponentStatus.DROPPED)
            if 'include_wip' not in query_params:
                excluded_statuses.append(ComponentStatus.WIP)
            if 'include_reserved' not in query_params:
                excluded_statuses.append(ComponentStatus.RESERVED)
        if 'include_dropped' in query_params and not include_dropped:
            excluded_statuses.append(ComponentStatus.DROPPED)
        if 'include_wip' in query_params and not include_wip:
            excluded_statuses.append(ComponentStatus.WIP)
        if 'include_reserved' in query_params and not include_reserved:
            excluded_statuses.append(ComponentStatus.RESERVED)
        if excluded_statuses:
            qs = qs.exclude(status__in=set(excluded_statuses))
        insp_status = (query_params.get('inspection_status') or '').strip().upper()
        if insp_status and insp_status != 'ALL':
            qs = qs.filter(inspection_status=insp_status)

        res = [TrackedComponent.from_model(p).to_dict() for p in qs]
        stage_obj = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        is_inc = bool(stage_obj and WorkCenterFactory.from_model(stage_obj).allows_drop_faulty())
        return {
            'products': res,
            'data': res,
            'can_work': can_work,
            'is_incoming_inspection': is_inc,
        }, 200

    @classmethod
    def record_finished_product(
        cls,
        pu_id,
        stage_key: str,
        payload: dict,
        actor_id: str,
        actor_name: str,
        is_admin: bool = False,
    ) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Production unit or Work Center not found'}, 404
        if stage.is_division:
            return {'error': 'Cannot record products directly in a Division.'}, 400

        created_by = str(payload.get('created_by') or actor_name or 'Operator').strip()

        raw_items = payload.get('items')
        if isinstance(raw_items, list) and raw_items:
            created_list = []
            used_sns = set()
            with DatabaseManager.atomic():
                for item in raw_items:
                    p_code = str(item.get('product_code') or '').strip()
                    p_name = str(item.get('product_name') or p_code).strip()
                    imm = dict(item.get('immutable_fields') or {})
                    pvals = dict(item.get('parameter_values') or {})
                    is_tr = cls.resolve_is_traceable(pu, p_code, item, imm)
                    imm['is_traceable'] = is_tr
                    qty = max(1, int(parse_qty(item.get('quantity', imm.get('Quantity', 1)), 1.0))) if is_tr else parse_qty(item.get('quantity', imm.get('Quantity', 1)), 1.0)
                    if is_tr:
                        for _ in range(qty):
                            sn = str(item.get('serial_number') or '').strip()
                            if not sn or sn in used_sns or StageFinishedProduct.objects.filter(production_unit=pu, stage_key=stage_key, serial_number=sn).exists():
                                sn = cls.generate_unique_uid(pu, stage, stage_key, extra_used=used_sns)
                            used_sns.add(sn)
                            u_imm = {**imm, 'Quantity': '1', 'quantity': '1', 'is_traceable': True}
                            p = StageFinishedProduct.objects.create(
                                production_unit=pu,
                                stage_key=stage_key,
                                serial_number=sn,
                                product_code=p_code,
                                product_name=p_name,
                                status=item.get('status', ComponentStatus.AVAILABLE),
                                inspection_status=item.get('inspection_status', InspectionStatus.OK),
                                defect_reason=item.get('defect_reason', ''),
                                component_origin=item.get('component_origin', 'MANUFACTURED'),
                                immutable_fields=u_imm,
                                bom_components=list(item.get('bom_components') or []),
                                parameter_values=pvals,
                                created_by=created_by,
                            )
                            FileManager.link_pdf_attachments_to_product(pu, p, u_imm, pvals)
                            created_list.append(TrackedComponent.from_model(p).to_dict())
                    else:
                        sn = str(item.get('serial_number') or f'BATCH-{p_code}-{uuid.uuid4().hex[:6].upper()}').strip()
                        u_imm = {**imm, 'Quantity': format_qty(qty), 'quantity': format_qty(qty), 'is_traceable': False}
                        p = StageFinishedProduct.objects.create(
                            production_unit=pu,
                            stage_key=stage_key,
                            serial_number=sn,
                            product_code=p_code,
                            product_name=p_name,
                            status=item.get('status', ComponentStatus.AVAILABLE),
                            inspection_status=item.get('inspection_status', InspectionStatus.OK),
                            component_origin=item.get('component_origin', 'PROCURED'),
                            immutable_fields=u_imm,
                            parameter_values={**pvals, 'quantity': format_qty(qty)},
                            created_by=created_by,
                        )
                        created_list.append(TrackedComponent.from_model(p).to_dict())
            return {'message': f'Created {len(created_list)} item(s).', 'products': created_list}, 201

        p_code = str(payload.get('product_code') or '').strip()
        p_name = str(payload.get('product_name') or p_code).strip()
        imm_fields = dict(payload.get('immutable_fields') or {})
        raw_params = dict(payload.get('parameter_values') or {})
        pvals, param_err = cls.validate_stage_params(pu, stage, raw_params, enforce_required=True)
        if param_err:
            return {'error': param_err}, 400

        is_tr = cls.resolve_is_traceable(pu, p_code, payload, imm_fields)
        imm_fields['is_traceable'] = is_tr
        if not is_tr and payload.get('quantity') is not None:
            q_str = format_qty(parse_qty(payload.get('quantity'), 1.0))
            imm_fields['quantity'] = q_str
            imm_fields['Quantity'] = q_str

        raw_sn = str(payload.get('serial_number') or '').strip()
        uid_prefix = str(payload.get('uid_prefix') or '').strip()
        raw_bom = list(payload.get('bom_components') or [])
        consume_ids = []
        for rid in (payload.get('reserved_product_ids') or []):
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

        with DatabaseManager.atomic():
            upstream_objs = []
            for cid in consume_ids:
                try:
                    c_uuid = uuid.UUID(cid)
                except (ValueError, TypeError):
                    continue
                up = StageFinishedProduct.objects.select_for_update().filter(production_unit=pu, id=c_uuid).first()
                if not up:
                    return {'error': f"Referenced input component '{cid}' not found."}, 404
                if up.status == ComponentStatus.CONSUMED:
                    return {'error': f"Component '{up.product_name}' ({up.serial_number}) is already consumed."}, 409
                if up.status == ComponentStatus.RESERVED and not is_admin and (up.reserved_by or '').strip().lower() != actor_id:
                    return {'error': f"Component '{up.product_name}' is reserved by {up.reserved_by_name or up.reserved_by}."}, 409
                allowed_input_codes = {
                    str(b.get('item_code') or b.get('component_id') or '').strip().upper()
                    for b in (stage.bom_inputs or [])
                    if isinstance(b, dict) and (b.get('item_code') or b.get('component_id'))
                }
                if allowed_input_codes and (up.product_code or '').strip().upper() not in allowed_input_codes:
                    return {'error': f"Component '{up.product_code}' is not in the configured inputs for '{stage_key}'."}, 400
                upstream_objs.append(up)

            if is_tr:
                if raw_sn and not StageFinishedProduct.objects.filter(production_unit=pu, stage_key=stage_key, serial_number=raw_sn).exists():
                    sn = raw_sn
                elif (
                    not uid_prefix
                    and len(upstream_objs) == 1
                    and TrackedComponent.from_model(upstream_objs[0]).is_traceable
                    and upstream_objs[0].product_code.strip().upper() == p_code.strip().upper()
                ):
                    sn = upstream_objs[0].serial_number
                else:
                    sn, _ = cls.generate_server_time_uid(
                        pu,
                        stage,
                        stage_key,
                        product_code=p_code,
                        custom_prefix=uid_prefix,
                        prefer_widget_prefix=False,
                    )
            else:
                sn = raw_sn or TrackedComponent.generate_batch_key(
                    p_code or 'ITEM',
                    str(pvals.get('batch_lot') or imm_fields.get('batch_lot') or ''),
                )

            widgets = (stage.enabled_widgets if isinstance(stage.enabled_widgets, dict) else {}) or {}
            has_auto_tag = bool((widgets.get('auto_tag_generator') or {}).get('enabled'))
            needs_icid = ('internal_component_id' in (stage.assigned_parameters or [])) or has_auto_tag
            if needs_icid and not imm_fields.get('internal_component_id'):
                auto_icid, _ = cls.generate_server_time_uid(
                    pu, stage, stage_key, product_code=p_code, custom_prefix=uid_prefix, prefer_widget_prefix=True
                )
                imm_fields['internal_component_id'] = auto_icid

            if not is_tr:
                allowed_nt = {'is_traceable', 'batch_lot', 'po_number', 'quantity', 'Quantity', 'unit'}
                imm_fields = {k: v for k, v in imm_fields.items() if k in allowed_nt}
                imm_fields['is_traceable'] = False
                if not upstream_objs:
                    pvals = {k: v for k, v in pvals.items() if k in {'batch_lot', 'po_number', 'quantity'}}

            is_faulty = cls.detect_faulty_from_fields(imm_fields, pvals)
            final_insp = InspectionStatus.FAULTY if is_faulty else payload.get('inspection_status', InspectionStatus.OK)
            final_status = ComponentStatus.REJECTED if is_faulty else payload.get('status', ComponentStatus.AVAILABLE)

            bom_qty_by_src: dict[str, float] = {}
            for bc in raw_bom:
                if isinstance(bc, dict) and bc.get('source_product_id'):
                    bom_qty_by_src[str(bc['source_product_id']).strip()] = parse_qty(
                        bc.get('consume_quantity') if bc.get('consume_quantity') is not None else bc.get('quantity'),
                        0.0,
                    )

            carried_pvals: dict = {}
            for up in upstream_objs:
                if isinstance(up.parameter_values, dict):
                    for pk, pv in up.parameter_values.items():
                        if pk not in carried_pvals and pk not in pvals:
                            carried_pvals[pk] = pv
                        else:
                            existing_v = carried_pvals.get(pk) if pk in carried_pvals else pvals.get(pk)
                            if existing_v != pv:
                                tag = (up.serial_number or str(up.id)[:6]).replace(' ', '_')
                                carried_pvals[f'{pk}__{tag}'] = pv
            merged_pvals = {**carried_pvals, **pvals}

            attached_bom = []
            seen_ids = set()
            for up in upstream_objs:
                up_id_str = str(up.id)
                seen_ids.add(up_id_str)
                up_tc = TrackedComponent.from_model(up)
                req_qty = bom_qty_by_src.get(up_id_str, 0.0)
                if not up_tc.is_traceable and req_qty <= 0:
                    req_qty = parse_qty(payload.get('quantity', imm_fields.get('quantity', up_tc.quantity)), up_tc.quantity)
                attached_bom.append({
                    'source_product_id': up_id_str,
                    'item_code': up.product_code,
                    'component_name': up.product_name,
                    'name': up.product_name,
                    'serial_number': up.serial_number,
                    'uid': up.serial_number,
                    'allocated_serial_number': up.serial_number,
                    'internal_component_id': up_tc.immutable_fields.get('internal_component_id', ''),
                    'source_stage_key': up.stage_key,
                    'source_type': 'PREVIOUS_STAGE',
                    'quantity': format_qty(req_qty if not up_tc.is_traceable else up_tc.quantity),
                    'is_traceable': up_tc.is_traceable,
                })
            for bc in raw_bom:
                if not isinstance(bc, dict):
                    continue
                sid = str(bc.get('source_product_id') or '').strip()
                if sid and sid in seen_ids:
                    continue
                attached_bom.append({
                    'source_product_id': sid or None,
                    'item_code': bc.get('item_code') or bc.get('code') or '',
                    'component_name': bc.get('component_name') or bc.get('name') or '',
                    'name': bc.get('name') or bc.get('component_name') or '',
                    'serial_number': bc.get('serial_number') or bc.get('allocated_serial_number') or '',
                    'uid': bc.get('serial_number') or bc.get('allocated_serial_number') or '',
                    'allocated_serial_number': bc.get('allocated_serial_number') or bc.get('serial_number') or '',
                    'source_stage_key': bc.get('source_stage_key') or '',
                    'source_type': bc.get('source_type') or 'BOM',
                    'quantity': str(bc.get('quantity') or '1'),
                    'is_traceable': bool(bc.get('is_traceable', True)),
                })

            p = StageFinishedProduct.objects.create(
                production_unit=pu,
                stage_key=stage_key,
                serial_number=sn,
                product_code=p_code,
                product_name=p_name,
                status=final_status,
                inspection_status=final_insp,
                defect_reason=payload.get('defect_reason', ''),
                component_origin=payload.get('component_origin', 'STAGE_OUTPUT' if upstream_objs else 'PROCURED'),
                immutable_fields=imm_fields,
                bom_components=attached_bom,
                parameter_values=merged_pvals,
                created_by=created_by,
            )
            FileManager.link_pdf_attachments_to_product(pu, p, imm_fields, merged_pvals)

            for up in upstream_objs:
                up_tc = TrackedComponent.from_model(up)
                if not up_tc.is_traceable:
                    req_qty = bom_qty_by_src.get(str(up.id), 0.0)
                    if req_qty <= 0:
                        req_qty = parse_qty(payload.get('quantity', imm_fields.get('quantity', up_tc.quantity)), up_tc.quantity)
                    avail_qty = up_tc.quantity
                    if req_qty > avail_qty + 1e-9:
                        DatabaseManager.set_rollback(True)
                        return {'error': f"Requested quantity ({format_qty(req_qty)}) exceeds available quantity ({format_qty(avail_qty)}) for '{up.product_name}'."}, 400
                    u_imm = dict(up.immutable_fields or {})
                    if 'initial_quantity' not in u_imm:
                        u_imm['initial_quantity'] = format_qty(avail_qty)
                    cons_hist = list(u_imm.get('consumptions') or [])
                    cons_hist.append({
                        'consumed_by_product_id': str(p.id),
                        'consumed_by_serial': p.serial_number,
                        'stage_key': stage_key,
                        'quantity': format_qty(req_qty),
                        'consumed_at': datetime.now(dt_timezone.utc).isoformat(),
                    })
                    u_imm['consumptions'] = cons_hist
                    if 0 < req_qty < avail_qty - 1e-9:
                        rem = avail_qty - req_qty
                        u_imm['quantity'] = format_qty(rem)
                        u_imm['Quantity'] = format_qty(rem)
                        up.immutable_fields = u_imm
                        up_pv = dict(up.parameter_values or {})
                        if 'quantity' in up_pv:
                            up_pv['quantity'] = format_qty(rem)
                            up.parameter_values = up_pv
                        up.status = ComponentStatus.AVAILABLE
                        up.reserved_by = ''
                        up.reserved_by_name = ''
                        up.reserved_for_stage = ''
                        up.reserved_at = None
                        up.save(update_fields=[
                            'immutable_fields', 'parameter_values', 'status',
                            'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at',
                        ])
                        continue
                    up.immutable_fields = u_imm
                up_tc.consume_into(p, stage_key)

        UserManager.log_audit(actor_id, AuditAction.CREATE_COMPONENT, 'StageFinishedProduct', str(p.id), pu.id, {'stage_key': stage_key, 'serial_number': p.serial_number})
        return {
            'id': str(p.id),
            'uid': p.serial_number,
            'serial_number': p.serial_number,
            'internal_component_id': imm_fields.get('internal_component_id', ''),
            'inspection_status': p.inspection_status,
            'status': p.status,
            'is_traceable': is_tr,
            'tracked_fields': None if is_tr else ['batch_lot', 'po_number', 'quantity'],
            'consumed_count': len(upstream_objs),
            'bom_count': len(attached_bom),
        }, 201

    @classmethod
    def get_product_detail(cls, pu_id, product_id) -> tuple[dict, int]:
        p = cls._find_product(pu_id, product_id)
        if not p:
            return {'error': 'Product not found'}, 404
        data = TrackedComponent.from_model(p).to_dict()
        data['pdf_attachments'] = FileManager.extract_pdf_refs_from_dicts(p.immutable_fields, p.parameter_values)
        return {'product': data, 'data': data}, 200

    @classmethod
    def update_product_detail(cls, p, target_stage_key: str, payload: dict) -> tuple[dict, int]:
        pu_id = p.production_unit_id
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=target_stage_key).first()
        is_tr = TrackedComponent.from_model(p).is_traceable
        nt_allowed = {'batch_lot', 'po_number', 'quantity', 'Quantity'}
        if 'properties' in payload and isinstance(payload['properties'], dict):
            mutable_keys = set(stage.mutable_parameters or []) if stage else set()
            existing_imm = dict(p.immutable_fields or {})
            existing_pv = dict(p.parameter_values or {})
            pv_changed = False
            for k, v in payload['properties'].items():
                if not is_tr and k not in nt_allowed:
                    continue
                norm_k = k.strip().lower().replace(' ', '_')
                if norm_k in ('internal_component_id', 'serial_number') and existing_imm.get(k):
                    continue
                if mutable_keys and k not in mutable_keys and norm_k not in mutable_keys and k in existing_imm and existing_imm.get(k) not in ('', None):
                    continue
                existing_imm[k] = v
                if k in existing_pv:
                    existing_pv[k] = v
                    pv_changed = True
            p.immutable_fields = existing_imm
            if pv_changed:
                p.parameter_values = existing_pv
        if 'inspection_status' in payload:
            p.inspection_status = str(payload['inspection_status']).upper()
        if 'defect_reason' in payload:
            p.defect_reason = str(payload['defect_reason'])
        if 'parameter_values' in payload and isinstance(payload['parameter_values'], dict):
            updated_params = dict(p.parameter_values or {})
            for k, v in payload['parameter_values'].items():
                if not is_tr and k not in nt_allowed:
                    continue
                updated_params[k] = v
            p.parameter_values = updated_params
        p.save()
        FileManager.link_pdf_attachments_to_product(p.production_unit, p, p.immutable_fields, p.parameter_values)
        return {'id': str(p.id), 'message': 'Updated product'}, 200

    @staticmethod
    def get_product_bom_chain(pu_id, product_id) -> tuple[dict, int]:
        p = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=product_id).first()
        if not p:
            return {'error': 'Product not found'}, 404
        stage_names = {s.stage_key: s.name for s in PipelineStage.objects.filter(production_unit_id=pu_id)}
        param_defs = {
            tp.param_key: tp
            for tp in TrackingParameter.objects.filter(production_unit_id=pu_id)
        }
        chain = TrackedComponent.walk_passthrough_chain(pu_id, p)
        origin_prod = chain[0] if chain else p
        expanded = TrackedComponent.build_bom_tree(pu_id, origin_prod, stage_name_map=stage_names)
        prod_dict = TrackedComponent.from_model(p).to_dict()
        prod_dict['stage_name'] = stage_names.get(p.stage_key, p.stage_key)

        all_pdf_attachments: list[dict] = []
        seen_pdf_ids: set[str] = set()

        def _hydrate_refs_for(owner_prod_code, owner_prod_name, owner_serial, owner_stage_key, imm_d, pv_d):
            raw_refs = FileManager.extract_pdf_refs_from_dicts(imm_d, pv_d)
            out = []
            for ref in raw_refs:
                aid = ref.get('id') if isinstance(ref, dict) else str(ref)
                pkey = ref.get('param_key', '') if isinstance(ref, dict) else ''
                try:
                    att = ComponentPdfAttachment.objects.filter(production_unit_id=pu_id, id=uuid.UUID(str(aid))).first()
                    if att:
                        ser = FileManager.serialize_component_pdf_attachment(att)
                        enriched = {
                            **ser,
                            'param_key': pkey or ser.get('param_key', ''),
                            'source_product_code': owner_prod_code,
                            'source_product_name': owner_prod_name,
                            'source_serial': owner_serial,
                            'source_stage_key': owner_stage_key,
                            'source_stage_name': stage_names.get(owner_stage_key, owner_stage_key),
                        }
                        out.append(enriched)
                        if str(att.id) not in seen_pdf_ids:
                            seen_pdf_ids.add(str(att.id))
                            all_pdf_attachments.append(enriched)
                except (ValueError, TypeError):
                    pass
            return out

        def _walk_nodes(nodes):
            for n in nodes:
                n_imm = n.get('immutable_fields') or {}
                n_pv = n.get('parameter_values') or {}
                n['pdf_attachments'] = _hydrate_refs_for(
                    n.get('item_code', ''),
                    n.get('name', ''),
                    n.get('serial_number', ''),
                    n.get('source_stage_key', ''),
                    n_imm,
                    n_pv,
                )
                n['stage_history_count'] = 1
                _walk_nodes(n.get('children') or [])

        stage_history = []
        for step in chain:
            step_pdfs = _hydrate_refs_for(
                step.product_code,
                step.product_name,
                step.serial_number,
                step.stage_key,
                step.immutable_fields or {},
                step.parameter_values or {},
            )
            pv = step.parameter_values if isinstance(step.parameter_values, dict) else {}
            params_list = []
            for pk, raw_v in pv.items():
                pdef = param_defs.get(pk)
                val = raw_v.get('value') if isinstance(raw_v, dict) else raw_v
                params_list.append({
                    'key': pk,
                    'label': pdef.name if pdef else pk.replace('_', ' ').title(),
                    'unit': (raw_v.get('unit') if isinstance(raw_v, dict) else '') or (pdef.unit if pdef else ''),
                    'data_type': pdef.data_type if pdef else 'TEXT',
                    'value': '' if val is None else str(val),
                })
            stage_history.append({
                'product_id': str(step.id),
                'stage_key': step.stage_key,
                'stage_name': stage_names.get(step.stage_key, step.stage_key),
                'status': step.status,
                'inspection_status': step.inspection_status,
                'defect_reason': step.defect_reason or '',
                'created_by': step.created_by,
                'created_at': step.created_at.isoformat() if step.created_at else None,
                'parameter_values': dict(pv),
                'immutable_fields': dict(step.immutable_fields or {}),
                'parameters': params_list,
                'pdf_attachments': step_pdfs,
                'recorded_by': step.created_by,
            })

        prod_dict['pdf_attachments'] = stage_history[-1]['pdf_attachments'] if stage_history else []
        _walk_nodes(expanded)
        prod_dict['all_pdf_attachments'] = all_pdf_attachments
        where_used = TrackedComponent.find_where_used(pu_id, p.id)

        return {
            'product': prod_dict,
            'bom': expanded,
            'bom_components': expanded,
            'sub_components': expanded,
            'stage_history': stage_history,
            'all_pdf_attachments': all_pdf_attachments,
            'where_used': where_used,
        }, 200

    @staticmethod
    def inspect_product(p, payload: dict, actor_name: str) -> tuple[dict, int]:
        recorded_by = str(payload.get('recorded_by') or actor_name or 'QA Inspector')
        verdict = str(payload.get('inspection_status') or InspectionStatus.OK).upper()
        p.inspection_status = verdict if verdict in InspectionStatus.VALID else InspectionStatus.OK
        p.defect_reason = str(payload.get('defect_reason') or '') if p.inspection_status == InspectionStatus.FAULTY else ''
        p.status = ComponentStatus.REJECTED if p.inspection_status == InspectionStatus.FAULTY else ComponentStatus.AVAILABLE
        if isinstance(payload.get('properties'), dict):
            imm = dict(p.immutable_fields or {})
            imm.update(payload['properties'])
            p.immutable_fields = imm
        if isinstance(payload.get('parameters'), dict):
            now_iso = datetime.now(dt_timezone.utc).isoformat()
            vals = dict(p.parameter_values or {})
            units = payload.get('units') or {}
            for k, v in payload['parameters'].items():
                vals[k] = {
                    'value': str(v),
                    'unit': units.get(k, ''),
                    'stage_key': p.stage_key,
                    'recorded_by': recorded_by,
                    'recorded_at': now_iso,
                }
            p.parameter_values = vals
        p.save()
        FileManager.link_pdf_attachments_to_product(p.production_unit, p, p.immutable_fields, p.parameter_values)
        UserManager.log_audit(recorded_by, AuditAction.INSPECT_COMPONENT, 'StageFinishedProduct', str(p.id), p.production_unit_id, {'verdict': p.inspection_status})
        return TrackedComponent.from_model(p).to_dict(), 200

    @staticmethod
    def drop_faulty_product(p, target_stage_key: str, payload: dict, actor_id: str, actor_name: str) -> tuple[dict, int]:
        pu_id = p.production_unit_id
        if p.status == ComponentStatus.DROPPED:
            return {'error': 'Dropped faulty components cannot be modified.'}, 409
        if p.status == ComponentStatus.CONSUMED:
            return {'error': 'Consumed components cannot be dropped.'}, 409
        if p.inspection_status != InspectionStatus.FAULTY and p.status != ComponentStatus.REJECTED:
            return {'error': 'Only faulty/rejected components can be dropped.'}, 400
        reason = str(payload.get('drop_reason') or payload.get('reason') or p.defect_reason or 'Dropped as faulty').strip()
        with DatabaseManager.atomic():
            locked = StageFinishedProduct.objects.select_for_update().get(id=p.id)
            TrackedComponent.from_model(locked).drop_faulty(reason, actor_name, target_stage_key)
        UserManager.log_audit(actor_id, 'PRODUCT_DROPPED', 'StageFinishedProduct', str(p.id), pu_id, {'reason': reason, 'stage_key': target_stage_key})
        return {
            'success': True,
            'message': 'Component dropped as faulty.',
            'id': str(p.id),
            'serial_number': locked.serial_number,
            'stage_key': locked.stage_key,
            'status': ComponentStatus.DROPPED,
            'inspection_status': InspectionStatus.FAULTY,
            'drop_reason': reason,
            'dropped_by': actor_name,
            'dropped_at': (locked.immutable_fields or {}).get('dropped_at'),
        }, 200

    @staticmethod
    def resolve_faulty_product(p, payload: dict, actor_id: str, actor_name: str) -> tuple[dict, int]:
        action = str(payload.get('action') or '').strip().upper()
        if action not in ('FIX', 'KEEP_FAULTY'):
            return {'error': "action must be 'FIX' or 'KEEP_FAULTY'."}, 400
        notes = str(payload.get('notes') or '').strip()
        with DatabaseManager.atomic():
            locked = StageFinishedProduct.objects.select_for_update().get(id=p.id)
            TrackedComponent.from_model(locked).resolve_faulty(action, notes, actor_name)
        audit_act = 'FAULTY_COMPONENT_FIXED' if action == 'FIX' else 'FAULTY_COMPONENT_KEPT_FAULTY'
        UserManager.log_audit(actor_id, audit_act, 'StageFinishedProduct', str(p.id), p.production_unit_id, {'action': action})
        return TrackedComponent.from_model(locked).to_dict(), 200

    @classmethod
    def replace_input_component(cls, pu_id, stage_key: str, product_id, payload: dict, actor_id: str, actor_name: str) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        if not pu or not stage:
            return {'error': 'Work Center not found.'}, 404
        source_objs = cls.get_source_stages(pu, stage)
        source_keys = {s.stage_key for s in source_objs}
        stage_names = {s.stage_key: s.name for s in PipelineStage.objects.filter(production_unit=pu)}
        replacement_id = str(payload.get('replacement_product_id') or '').strip()
        reason = str(payload.get('defect_reason') or payload.get('reason') or 'Faulty input replaced').strip()
        with DatabaseManager.atomic():
            old_p = StageFinishedProduct.objects.select_for_update().filter(production_unit_id=pu_id, id=product_id).first()
            if not old_p:
                return {'error': 'Original component not found.'}, 404
            if source_keys and old_p.stage_key not in source_keys:
                return {'error': f"Component from '{old_p.stage_key}' is not a source input for '{stage_key}'."}, 400
            if old_p.status in (ComponentStatus.CONSUMED, ComponentStatus.DROPPED):
                return {'error': 'Consumed or dropped components cannot be replaced.'}, 409
            if old_p.status == ComponentStatus.RESERVED and (old_p.reserved_by or '').strip().lower() != actor_id:
                return {'error': f"Component is reserved by {old_p.reserved_by_name or old_p.reserved_by}."}, 403
            if replacement_id:
                new_p = StageFinishedProduct.objects.select_for_update().filter(production_unit_id=pu_id, id=replacement_id).first()
                if not new_p:
                    return {'error': 'Replacement component not found.'}, 404
                if new_p.status != ComponentStatus.AVAILABLE or new_p.inspection_status == InspectionStatus.FAULTY:
                    return {'error': 'Replacement component must be AVAILABLE and conforming.'}, 409
                if new_p.product_code != old_p.product_code or new_p.stage_key != old_p.stage_key:
                    return {'error': 'Replacement must match the same product_code and originating Work Center.'}, 400
            else:
                new_p = (
                    StageFinishedProduct.objects.select_for_update()
                    .filter(
                        production_unit_id=pu_id,
                        stage_key=old_p.stage_key,
                        product_code=old_p.product_code,
                        status=ComponentStatus.AVAILABLE,
                        inspection_status=InspectionStatus.OK,
                    )
                    .exclude(id=old_p.id)
                    .order_by('created_at')
                    .first()
                )
            if not new_p:
                return {'error': 'No conforming replacement component available.'}, 409

            imm = dict(old_p.immutable_fields or {})
            imm['returned_from_stage'] = stage_key
            imm['returned_from_stage_name'] = stage_names.get(stage_key, stage_key)
            imm['returned_by'] = actor_name
            imm['returned_at'] = datetime.now(dt_timezone.utc).isoformat()
            imm['replaced_by_product_id'] = str(new_p.id)
            imm['replaced_by_serial'] = new_p.serial_number
            hist = list(imm.get('faulty_resolution_history') or [])
            hist.append({
                'action': 'RETURNED_FAULTY',
                'notes': reason,
                'resolved_by': actor_name,
                'resolved_at': imm['returned_at'],
            })
            imm['faulty_resolution_history'] = hist
            old_p.status = ComponentStatus.REJECTED
            old_p.inspection_status = InspectionStatus.FAULTY
            old_p.defect_reason = reason
            old_p.reserved_by = ''
            old_p.reserved_by_name = ''
            old_p.reserved_for_stage = ''
            old_p.reserved_at = None
            old_p.immutable_fields = imm
            old_p.save()

            TrackedComponent.from_model(new_p).reserve(actor_id, actor_name, stage_key)

        UserManager.log_audit(actor_id, 'INPUT_COMPONENT_REPLACED', 'StageFinishedProduct', str(old_p.id), pu_id, {'replacement_id': str(new_p.id), 'reason': reason})
        returned_dict = {
            **TrackedComponent.from_model(old_p).to_dict(),
            'stage_name': stage_names.get(old_p.stage_key, old_p.stage_key),
        }
        replacement_dict = {
            **TrackedComponent.from_model(new_p).to_dict(),
            'item_code': new_p.product_code,
            'name': new_p.product_name,
            'stage_name': stage_names.get(new_p.stage_key, new_p.stage_key),
            'reserved_by_me': True,
            'can_reserve': False,
            'can_use': True,
            'source_type': 'PREVIOUS_STAGE',
        }
        return {
            'success': True,
            'message': 'Input component replaced successfully.',
            'returned': returned_dict,
            'replacement': replacement_dict,
            'reserved_replacement': replacement_dict,
        }, 200

    @classmethod
    def discard_input_as_faulty(cls, pu_id, stage_key: str, product_id, payload: dict, actor_id: str, actor_name: str) -> tuple[dict, int]:
        pu = ProductionUnit.objects.filter(id=pu_id).first()
        stage = PipelineStage.objects.filter(production_unit=pu, stage_key=stage_key).first() if pu else None
        source_keys = {s.stage_key for s in cls.get_source_stages(pu, stage)} if pu and stage else set()
        stage_names = {s.stage_key: s.name for s in PipelineStage.objects.filter(production_unit_id=pu_id)}
        reason = str(payload.get('defect_reason') or payload.get('reason') or 'Discarded as faulty').strip()
        with DatabaseManager.atomic():
            comp = StageFinishedProduct.objects.select_for_update().filter(production_unit_id=pu_id, id=product_id).first()
            if not comp:
                return {'error': 'Component not found.'}, 404
            if source_keys and comp.stage_key not in source_keys:
                return {'error': f"Component from '{comp.stage_key}' is not a source input for '{stage_key}'."}, 400
            if comp.status in (ComponentStatus.CONSUMED, ComponentStatus.DROPPED):
                return {'error': 'Consumed or dropped components cannot be discarded.'}, 409
            if comp.status == ComponentStatus.RESERVED and (comp.reserved_by or '').strip().lower() != actor_id:
                return {'error': f"Component is reserved by {comp.reserved_by_name or comp.reserved_by}."}, 403
            imm = dict(comp.immutable_fields or {})
            imm['returned_from_stage'] = stage_key
            imm['returned_from_stage_name'] = stage_names.get(stage_key, stage_key)
            imm['returned_by'] = actor_name
            imm['returned_at'] = datetime.now(dt_timezone.utc).isoformat()
            hist = list(imm.get('faulty_resolution_history') or [])
            hist.append({
                'action': 'RETURNED_FAULTY',
                'notes': reason,
                'resolved_by': actor_name,
                'resolved_at': imm['returned_at'],
            })
            imm['faulty_resolution_history'] = hist
            comp.status = ComponentStatus.REJECTED
            comp.inspection_status = InspectionStatus.FAULTY
            comp.defect_reason = reason
            comp.reserved_by = ''
            comp.reserved_by_name = ''
            comp.reserved_for_stage = ''
            comp.reserved_at = None
            comp.immutable_fields = imm
            comp.save()
        UserManager.log_audit(actor_id, AuditAction.DISCARD_INPUT, 'StageFinishedProduct', str(comp.id), pu_id, {'reason': reason})
        returned_dict = {
            **TrackedComponent.from_model(comp).to_dict(),
            'stage_name': stage_names.get(comp.stage_key, comp.stage_key),
        }
        return {
            'success': True,
            'message': 'Input component returned as faulty to originating Work Center.',
            'id': str(comp.id),
            'status': comp.status,
            'inspection_status': comp.inspection_status,
            'returned': returned_dict,
        }, 200

    @classmethod
    def record_stage_parameters(cls, pu_id, stage_key: str, payload: dict, actor_name: str) -> tuple[dict, int]:
        product_id = payload.get('product_id')
        serial_number = payload.get('serial_number')
        qs = StageFinishedProduct.objects.filter(production_unit_id=pu_id)
        p = qs.filter(id=product_id).first() if product_id else (qs.filter(serial_number=serial_number).first() if serial_number else None)
        if not p:
            return {'error': 'Product not found'}, 404
        stage = PipelineStage.objects.filter(production_unit_id=pu_id, stage_key=stage_key).first()
        cleaned, err = cls.validate_stage_params(p.production_unit, stage, payload.get('parameters', {})) if stage else (payload.get('parameters', {}), None)
        if err:
            return {'error': err}, 400
        recorded_by = str(payload.get('recorded_by') or actor_name)
        now_iso = datetime.now(dt_timezone.utc).isoformat()
        units = payload.get('units') or {}
        vals = dict(p.parameter_values or {})
        for k, v in cleaned.items():
            vals[k] = {
                'value': str(v),
                'unit': units.get(k, ''),
                'stage_key': stage_key,
                'recorded_by': recorded_by,
                'recorded_at': now_iso,
            }
        p.parameter_values = vals
        p.save(update_fields=['parameter_values'])
        FileManager.link_pdf_attachments_to_product(p.production_unit, p, p.parameter_values)
        return {
            'id': str(p.id),
            'serial_number': p.serial_number,
            'parameter_values': p.parameter_values,
            'message': 'Parameters recorded successfully',
        }, 200
