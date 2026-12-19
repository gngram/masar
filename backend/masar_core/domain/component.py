"""Component hierarchy: Component (ABC) -> BomComponent, TrackedComponent.

Mirrored 1:1 by web/js/domain/Component.js.
"""
from abc import ABC, abstractmethod
import re
import uuid

from django.db import transaction
from django.utils import timezone

from backend.masar_core.domain.enums import ComponentStatus, InspectionStatus


def parse_qty(val, default: float = 1.0) -> float:
    try:
        if val is None or val == '':
            return default
        if isinstance(val, dict) and 'value' in val:
            val = val.get('value')
        parsed = float(str(val).strip())
        return parsed if parsed >= 0 else default
    except (ValueError, TypeError):
        return default


def format_qty(val) -> str:
    try:
        f = float(val)
    except (ValueError, TypeError):
        return '1'
    if abs(f - round(f)) < 1e-9:
        return str(int(round(f)))
    return f'{f:.4f}'.rstrip('0').rstrip('.')


class Component(ABC):
    """Abstract base class for catalog and tracked components."""

    def __init__(
        self,
        id: str | None = None,
        production_unit_id: str | None = None,
        code: str = '',
        name: str = '',
        unit: str = 'PCS',
        is_traceable: bool = True,
        created_at: str | None = None,
    ):
        self.id = str(id) if id else None
        self.production_unit_id = str(production_unit_id) if production_unit_id else None
        self.code = str(code or '').strip()
        self.name = str(name or self.code).strip()
        self.unit = str(unit or 'PCS').strip()
        self.is_traceable = bool(is_traceable)
        self.created_at = created_at

    @abstractmethod
    def to_dict(self) -> dict:
        """Serialize to canonical JSON dict."""


class BomComponent(Component):
    """Master Bill of Materials catalog definition per ProductionUnit."""

    def __init__(
        self,
        id: str | None = None,
        production_unit_id: str | None = None,
        component_id: str = '',
        component_name: str = '',
        description: str = '',
        category: str = '',
        supplier: str = '',
        unit: str = 'PCS',
        specifications: dict | None = None,
        is_traceable: bool = True,
        is_active: bool = True,
        created_at: str | None = None,
        updated_at: str | None = None,
    ):
        super().__init__(
            id=id,
            production_unit_id=production_unit_id,
            code=component_id,
            name=component_name,
            unit=unit,
            is_traceable=is_traceable,
            created_at=created_at,
        )
        self.component_id = self.code
        self.component_name = self.name
        self.description = str(description or '')
        self.category = str(category or '')
        self.supplier = str(supplier or '')
        self.specifications = dict(specifications) if isinstance(specifications, dict) else {}
        self.is_active = bool(is_active)
        self.updated_at = updated_at

    @classmethod
    def from_model(cls, model) -> 'BomComponent':
        return cls(
            id=str(model.id),
            production_unit_id=str(model.production_unit_id) if model.production_unit_id else None,
            component_id=model.component_id,
            component_name=model.component_name,
            description=model.description,
            category=model.category,
            supplier=model.supplier,
            unit=model.unit,
            specifications=model.specifications or {},
            is_traceable=model.is_traceable,
            is_active=model.is_active,
            created_at=model.created_at.isoformat() if model.created_at else None,
            updated_at=model.updated_at.isoformat() if model.updated_at else None,
        )

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'production_unit_id': self.production_unit_id,
            'component_id': self.component_id,
            'component_name': self.component_name,
            'description': self.description,
            'category': self.category,
            'supplier': self.supplier,
            'unit': self.unit,
            'specifications': dict(self.specifications),
            'is_traceable': self.is_traceable,
            'tracked_fields': None if self.is_traceable else ['batch_lot', 'po_number', 'quantity'],
            'is_active': self.is_active,
            'created_at': self.created_at,
            'updated_at': self.updated_at,
        }


class TrackedComponent(Component):
    """Operational component instance / WIP / batch lot tracked across Work Centers."""

    def __init__(
        self,
        id: str | None = None,
        production_unit_id: str | None = None,
        stage_key: str = '',
        serial_number: str = '',
        product_code: str = '',
        product_name: str = '',
        status: str = ComponentStatus.AVAILABLE,
        inspection_status: str = InspectionStatus.OK,
        defect_reason: str = '',
        component_origin: str = 'PROCURED',
        immutable_fields: dict | None = None,
        bom_components: list | None = None,
        parameter_values: dict | None = None,
        reserved_by: str = '',
        reserved_by_name: str = '',
        reserved_for_stage: str = '',
        reserved_at: str | None = None,
        consumed_by_product_id: str | None = None,
        consumed_in_stage: str = '',
        consumed_at: str | None = None,
        created_by: str = '',
        created_at: str | None = None,
        model=None,
    ):
        imm = dict(immutable_fields) if isinstance(immutable_fields, dict) else {}
        is_tr = bool(imm.get('is_traceable', True)) if 'is_traceable' in imm else True
        super().__init__(
            id=id,
            production_unit_id=production_unit_id,
            code=product_code,
            name=product_name,
            unit=str(imm.get('unit') or imm.get('Unit') or 'PCS'),
            is_traceable=is_tr,
            created_at=created_at,
        )
        self.stage_key = str(stage_key or '').strip().upper()
        self.serial_number = str(serial_number or '')
        self.product_code = self.code
        self.product_name = self.name
        self.status = str(status or ComponentStatus.AVAILABLE)
        self.inspection_status = str(inspection_status or InspectionStatus.OK)
        self.defect_reason = str(defect_reason or '')
        self.component_origin = str(component_origin or 'PROCURED')
        self.immutable_fields = imm
        self.bom_components = list(bom_components) if isinstance(bom_components, list) else []
        self.parameter_values = dict(parameter_values) if isinstance(parameter_values, dict) else {}
        self.reserved_by = str(reserved_by or '')
        self.reserved_by_name = str(reserved_by_name or '')
        self.reserved_for_stage = str(reserved_for_stage or '')
        self.reserved_at = reserved_at
        self.consumed_by_product_id = str(consumed_by_product_id) if consumed_by_product_id else None
        self.consumed_in_stage = str(consumed_in_stage or '')
        self.consumed_at = consumed_at
        self.created_by = str(created_by or '')
        self._model = model

    @property
    def quantity(self) -> float:
        return parse_qty(
            self.immutable_fields.get('Quantity', self.immutable_fields.get('quantity', 1)),
            default=1.0,
        )

    @property
    def is_faulty(self) -> bool:
        return self.inspection_status == InspectionStatus.FAULTY or self.status == ComponentStatus.REJECTED

    @staticmethod
    def generate_batch_key(prefix: str, batch_lot: str = '') -> str:
        clean_prefix = re.sub(r'[^A-Za-z0-9_-]+', '-', str(prefix or 'ITEM').strip()).strip('-') or 'ITEM'
        clean_lot = re.sub(r'[^A-Za-z0-9_-]+', '-', str(batch_lot or 'LOT').strip()).strip('-') or 'LOT'
        return f'BATCH-{clean_prefix}-{clean_lot}-{uuid.uuid4().hex[:6].upper()}'

    @classmethod
    def from_model(cls, model) -> 'TrackedComponent':
        return cls(
            id=str(model.id),
            production_unit_id=str(model.production_unit_id) if model.production_unit_id else None,
            stage_key=model.stage_key,
            serial_number=model.serial_number,
            product_code=model.product_code,
            product_name=model.product_name,
            status=model.status,
            inspection_status=model.inspection_status,
            defect_reason=model.defect_reason,
            component_origin=model.component_origin,
            immutable_fields=model.immutable_fields or {},
            bom_components=model.bom_components or [],
            parameter_values=model.parameter_values or {},
            reserved_by=model.reserved_by,
            reserved_by_name=model.reserved_by_name,
            reserved_for_stage=model.reserved_for_stage,
            reserved_at=model.reserved_at.isoformat() if model.reserved_at else None,
            consumed_by_product_id=str(model.consumed_by_product_id) if model.consumed_by_product_id else None,
            consumed_in_stage=model.consumed_in_stage,
            consumed_at=model.consumed_at.isoformat() if model.consumed_at else None,
            created_by=model.created_by,
            created_at=model.created_at.isoformat() if model.created_at else None,
            model=model,
        )

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'production_unit_id': self.production_unit_id,
            'stage_key': self.stage_key,
            'serial_number': self.serial_number,
            'uid': self.serial_number,
            'product_code': self.product_code,
            'product_name': self.product_name,
            'status': self.status,
            'inspection_status': self.inspection_status,
            'defect_reason': self.defect_reason,
            'component_origin': self.component_origin,
            'is_traceable': self.is_traceable,
            'tracked_fields': None if self.is_traceable else ['batch_lot', 'po_number', 'quantity'],
            'is_faulty': self.is_faulty,
            'immutable_fields': dict(self.immutable_fields),
            'bom_components': list(self.bom_components),
            'bom_count': len(self.bom_components),
            'parameter_values': dict(self.parameter_values),
            'reserved_by': self.reserved_by,
            'reserved_by_name': self.reserved_by_name,
            'reserved_for_stage': self.reserved_for_stage,
            'reserved_at': self.reserved_at,
            'consumed_by_product_id': self.consumed_by_product_id,
            'consumed_in_stage': self.consumed_in_stage,
            'consumed_at': self.consumed_at,
            'created_by': self.created_by,
            'created_at': self.created_at,
        }

    def reserve(self, actor_id: str, actor_name: str, target_stage_key: str) -> None:
        """Reserve an AVAILABLE component for a specific operator and Work Center."""
        if not self._model:
            raise ValueError('TrackedComponent is not bound to a database record.')
        if self._model.status == ComponentStatus.CONSUMED:
            raise ValueError('Component has already been consumed.')
        if self._model.status == ComponentStatus.DROPPED:
            raise ValueError('Component has been dropped as faulty.')
        if self._model.inspection_status == InspectionStatus.FAULTY or self._model.status == ComponentStatus.REJECTED:
            raise ValueError('Faulty or rejected components cannot be reserved.')
        if self._model.status == ComponentStatus.RESERVED and (self._model.reserved_by or '').lower() != actor_id.lower():
            raise PermissionError(f'Component is already reserved by {self._model.reserved_by_name or self._model.reserved_by}.')
        self._model.status = ComponentStatus.RESERVED
        self._model.reserved_by = actor_id
        self._model.reserved_by_name = actor_name
        self._model.reserved_for_stage = target_stage_key
        self._model.reserved_at = timezone.now()
        self._model.save(update_fields=[
            'status', 'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at'
        ])
        self.status = self._model.status
        self.reserved_by = actor_id
        self.reserved_by_name = actor_name
        self.reserved_for_stage = target_stage_key
        self.reserved_at = self._model.reserved_at.isoformat()

    def release(self, actor_id: str, is_admin: bool = False) -> None:
        """Release a reserved component back to AVAILABLE."""
        if not self._model:
            raise ValueError('TrackedComponent is not bound to a database record.')
        if self._model.status == ComponentStatus.CONSUMED:
            raise ValueError('Consumed components cannot be released.')
        if self._model.status == ComponentStatus.DROPPED:
            raise ValueError('Dropped faulty components cannot be released.')
        if self._model.status == ComponentStatus.RESERVED and not is_admin:
            if (self._model.reserved_by or '').lower() != actor_id.lower():
                raise PermissionError(
                    f'Only {self._model.reserved_by_name or self._model.reserved_by} or an administrator can release this reservation.'
                )
        self._model.status = ComponentStatus.AVAILABLE
        self._model.reserved_by = ''
        self._model.reserved_by_name = ''
        self._model.reserved_for_stage = ''
        self._model.reserved_at = None
        self._model.save(update_fields=[
            'status', 'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at'
        ])
        self.status = self._model.status
        self.reserved_by = ''
        self.reserved_by_name = ''
        self.reserved_for_stage = ''
        self.reserved_at = None

    def consume_into(self, parent_product, stage_key: str) -> None:
        """Mark this component as permanently CONSUMED into `parent_product`."""
        if not self._model:
            raise ValueError('TrackedComponent is not bound to a database record.')
        now_ts = timezone.now()
        self._model.status = ComponentStatus.CONSUMED
        self._model.consumed_by_product_id = parent_product.id
        self._model.consumed_in_stage = stage_key
        self._model.consumed_at = now_ts
        self._model.reserved_by = ''
        self._model.reserved_by_name = ''
        self._model.reserved_for_stage = ''
        self._model.reserved_at = None
        self._model.save(update_fields=[
            'status', 'consumed_by_product_id', 'consumed_in_stage', 'consumed_at',
            'reserved_by', 'reserved_by_name', 'reserved_for_stage', 'reserved_at',
        ])
        self.status = ComponentStatus.CONSUMED
        self.consumed_by_product_id = str(parent_product.id)
        self.consumed_in_stage = stage_key
        self.consumed_at = now_ts.isoformat()

    def drop_faulty(self, reason: str, actor_name: str, dropped_stage_key: str) -> None:
        """Drop a faulty component so it leaves active stock permanently."""
        if not self._model:
            raise ValueError('TrackedComponent is not bound to a database record.')
        now_iso = timezone.now().isoformat()
        imm = dict(self._model.immutable_fields or {})
        imm['drop_reason'] = reason
        imm['dropped_reason'] = reason
        imm['dropped_by'] = actor_name
        imm['dropped_at'] = now_iso
        imm['dropped_in_stage'] = dropped_stage_key
        self._model.status = ComponentStatus.DROPPED
        self._model.inspection_status = InspectionStatus.FAULTY
        self._model.defect_reason = reason
        self._model.immutable_fields = imm
        self._model.reserved_by = ''
        self._model.reserved_by_name = ''
        self._model.reserved_for_stage = ''
        self._model.reserved_at = None
        self._model.save()
        self.status = self._model.status
        self.inspection_status = self._model.inspection_status
        self.defect_reason = reason
        self.immutable_fields = imm

    def resolve_faulty(self, action: str, notes: str, actor_name: str) -> None:
        """Resolve a faulty component either by fixing it (back to AVAILABLE/OK) or confirming faulty."""
        if not self._model:
            raise ValueError('TrackedComponent is not bound to a database record.')
        now_iso = timezone.now().isoformat()
        imm = dict(self._model.immutable_fields or {})
        history = list(imm.get('faulty_resolution_history') or [])
        hist_action = 'FIXED' if action.upper() == 'FIX' else 'KEPT_FAULTY'
        history.append({
            'action': hist_action,
            'notes': notes,
            'resolved_by': actor_name,
            'resolved_at': now_iso,
        })
        imm['faulty_resolution_history'] = history
        if action.upper() == 'FIX':
            self._model.status = ComponentStatus.AVAILABLE
            self._model.inspection_status = InspectionStatus.OK
            self._model.defect_reason = ''
            imm['faulty_resolved_at'] = now_iso
            imm['faulty_resolved_by'] = actor_name
            # Clear faulty parameter markers so derived checks report OK/PASS
            pv = dict(self._model.parameter_values or {})
            marker_resets = {
                'physical_condition': ('damaged', 'faulty', 'defective', 'fail', 'failed', 'rejected', 'broken', 'ng', 'OK'),
                'test_status': ('fail', 'failed', 'faulty', 'ng', 'rejected', 'PASS'),
                'inventory_status': ('rejected', 'faulty', 'fail', 'failed', 'OK'),
            }
            pv_changed = False
            for mkey, spec in marker_resets.items():
                bad_vals, reset_to = set(spec[:-1]), spec[-1]
                for target_d in (pv, imm):
                    if mkey in target_d:
                        raw = target_d[mkey]
                        cur_str = str(raw.get('value') if isinstance(raw, dict) else (raw or '')).strip().lower()
                        if cur_str in bad_vals:
                            if isinstance(raw, dict):
                                target_d[mkey] = {**raw, 'value': reset_to}
                            else:
                                target_d[mkey] = reset_to
                            if target_d is pv:
                                pv_changed = True
            if pv_changed:
                self._model.parameter_values = pv
        else:
            self._model.status = ComponentStatus.REJECTED
            self._model.inspection_status = InspectionStatus.FAULTY
            imm['faulty_confirmed'] = True
            if notes:
                self._model.defect_reason = notes
        self._model.immutable_fields = imm
        self._model.save()
        self.status = self._model.status
        self.inspection_status = self._model.inspection_status
        self.defect_reason = self._model.defect_reason
        self.immutable_fields = imm

    @staticmethod
    def build_bom_tree(pu_id, root_product, stage_name_map: dict | None = None) -> list[dict]:
        """Recursively expand bom_components tree across upstream TrackedComponents."""
        from backend.apps.identity.models import PipelineStage, StageFinishedProduct

        if stage_name_map is None:
            stage_name_map = {
                s.stage_key: s.name
                for s in PipelineStage.objects.filter(production_unit_id=pu_id)
            }

        def _expand(prod_obj, visited: set[str]) -> list[dict]:
            entries = []
            raw_list = prod_obj.bom_components if isinstance(prod_obj.bom_components, list) else []
            for item in raw_list:
                if not isinstance(item, dict):
                    continue
                src_id = str(item.get('source_product_id') or '').strip()
                src_stage = str(item.get('source_stage_key') or '').strip()
                entry = {
                    'source_product_id': src_id or None,
                    'item_code': item.get('item_code') or item.get('code') or '',
                    'component_name': item.get('component_name') or item.get('name') or item.get('item_code') or '',
                    'name': item.get('name') or item.get('component_name') or '',
                    'allocated_serial_number': item.get('allocated_serial_number') or item.get('serial_number') or '',
                    'serial_number': item.get('serial_number') or item.get('allocated_serial_number') or '',
                    'uid': item.get('serial_number') or item.get('allocated_serial_number') or '',
                    'internal_component_id': item.get('internal_component_id') or '',
                    'source_stage_key': src_stage,
                    'source_stage_name': stage_name_map.get(src_stage, src_stage or 'Master BoM'),
                    'source_type': item.get('source_type') or ('PREVIOUS_STAGE' if src_id else 'BOM'),
                    'quantity': str(item.get('quantity') or '1'),
                    'is_traceable': bool(item.get('is_traceable', True)),
                    'parameter_values': {},
                    'immutable_fields': {},
                    'children': [],
                }
                if src_id and src_id not in visited:
                    try:
                        child_uuid = uuid.UUID(src_id)
                        child_prod = StageFinishedProduct.objects.filter(
                            production_unit_id=pu_id, id=child_uuid
                        ).first()
                        if child_prod:
                            branch_visited = set(visited)
                            branch_visited.add(src_id)
                            entry['parameter_values'] = dict(child_prod.parameter_values or {})
                            entry['immutable_fields'] = dict(child_prod.immutable_fields or {})
                            entry['status'] = child_prod.status
                            entry['inspection_status'] = child_prod.inspection_status
                            entry['created_by'] = child_prod.created_by
                            entry['created_at'] = child_prod.created_at.isoformat() if child_prod.created_at else None
                            entry['uid'] = child_prod.serial_number
                            entry['serial_number'] = child_prod.serial_number
                            entry['sub_bom_count'] = len(child_prod.bom_components or [])
                            entry['has_bom_explorer'] = bool(child_prod.bom_components or child_prod.parameter_values)
                            entry['children'] = _expand(child_prod, branch_visited)
                    except (ValueError, TypeError):
                        pass
                entries.append(entry)
            return entries

        return _expand(root_product, {str(root_product.id)})

    @staticmethod
    def walk_passthrough_chain(pu_id, product_obj, max_depth: int = 20) -> list:
        """Walk backwards through single-input pass-through ancestry for the same product_code.

        Returns ordered list from oldest origin stage -> current `product_obj`.
        """
        from backend.apps.identity.models import StageFinishedProduct

        chain = [product_obj]
        seen = {str(product_obj.id)}
        cur = product_obj
        for _ in range(max_depth):
            bom = cur.bom_components if isinstance(cur.bom_components, list) else []
            if len(bom) != 1 or not isinstance(bom[0], dict):
                break
            entry = bom[0]
            src_id = str(entry.get('source_product_id') or '').strip()
            src_code = str(entry.get('item_code') or entry.get('code') or '').strip().upper()
            if not src_id or src_id in seen:
                break
            if src_code and src_code != str(cur.product_code or '').strip().upper():
                break
            try:
                src_uuid = uuid.UUID(src_id)
            except (ValueError, TypeError):
                break
            prev = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=src_uuid).first()
            if not prev:
                break
            seen.add(src_id)
            chain.append(prev)
            cur = prev
        chain.reverse()
        return chain

    @staticmethod
    def find_where_used(pu_id, product_id) -> list[dict]:
        """Reverse traceability lookup: find downstream products that consumed `product_id`.

        Matches both traceable `consumed_by_product_id` links and JSON `bom_components`
        entries referencing `product_id` as `source_product_id` (covers bulk lots).
        """
        from backend.apps.identity.models import PipelineStage, StageFinishedProduct

        target_id = str(product_id).strip()
        if not target_id:
            return []
        try:
            target_uuid = uuid.UUID(target_id)
        except (ValueError, TypeError):
            return []

        stage_names = {
            s.stage_key: s.name
            for s in PipelineStage.objects.filter(production_unit_id=pu_id)
        }
        results: list[dict] = []
        seen_ids: set[str] = set()

        def _append(parent, qty_used: str) -> None:
            pid = str(parent.id)
            if pid in seen_ids or pid == target_id:
                return
            seen_ids.add(pid)
            results.append({
                'id': pid,
                'serial_number': parent.serial_number,
                'uid': parent.serial_number,
                'product_code': parent.product_code,
                'product_name': parent.product_name,
                'stage_key': parent.stage_key,
                'stage_name': stage_names.get(parent.stage_key, parent.stage_key),
                'status': parent.status,
                'quantity_used': str(qty_used or '1'),
                'created_at': parent.created_at.isoformat() if parent.created_at else None,
            })

        target = StageFinishedProduct.objects.filter(production_unit_id=pu_id, id=target_uuid).first()
        if target and target.consumed_by_product_id:
            direct_parent = StageFinishedProduct.objects.filter(
                production_unit_id=pu_id, id=target.consumed_by_product_id
            ).first()
            if direct_parent:
                qty_val = '1'
                for entry in (direct_parent.bom_components or []):
                    if isinstance(entry, dict) and str(entry.get('source_product_id') or '').strip() == target_id:
                        qty_val = str(entry.get('quantity') or '1')
                        break
                _append(direct_parent, qty_val)

        # Scan downstream products referencing target_id in bom_components (bulk lots / multi-parent usage)
        qs = StageFinishedProduct.objects.filter(production_unit_id=pu_id).exclude(id=target_uuid).order_by('-created_at')
        for prod in qs:
            if str(prod.id) in seen_ids:
                continue
            bom = prod.bom_components if isinstance(prod.bom_components, list) else []
            for entry in bom:
                if isinstance(entry, dict) and str(entry.get('source_product_id') or '').strip() == target_id:
                    _append(prod, str(entry.get('quantity') or '1'))
                    break

        return results

    @staticmethod
    def restore_wip_subcomponent_stock(pu, entry: dict) -> None:
        """Return reserved/consumed quantity of a WIP subcomponent entry back to source stock."""
        from backend.apps.identity.models import StageFinishedProduct

        src_id = str(entry.get('source_product_id') or '').strip()
        if not src_id:
            return
        try:
            src_uuid = uuid.UUID(src_id)
        except (ValueError, TypeError):
            return
        with transaction.atomic():
            src = StageFinishedProduct.objects.select_for_update().filter(
                production_unit=pu, id=src_uuid
            ).first()
            if not src:
                return
            imm = dict(src.immutable_fields or {})
            is_tr = bool(entry.get('is_traceable', imm.get('is_traceable', True)))
            if is_tr:
                if src.status in (ComponentStatus.CONSUMED, ComponentStatus.RESERVED):
                    src.status = ComponentStatus.AVAILABLE
                    src.consumed_by_product_id = None
                    src.consumed_in_stage = ''
                    src.consumed_at = None
                    src.reserved_by = ''
                    src.reserved_by_name = ''
                    src.reserved_for_stage = ''
                    src.reserved_at = None
                    src.save()
            else:
                restore_qty = parse_qty(entry.get('quantity'), default=0.0)
                if restore_qty > 0:
                    cur_qty = parse_qty(imm.get('quantity', imm.get('Quantity', 0)), default=0.0)
                    new_qty = cur_qty + restore_qty
                    imm['quantity'] = format_qty(new_qty)
                    imm['Quantity'] = format_qty(new_qty)
                    src.immutable_fields = imm
                    if src.status == ComponentStatus.CONSUMED:
                        src.status = ComponentStatus.AVAILABLE
                        src.consumed_by_product_id = None
                        src.consumed_in_stage = ''
                        src.consumed_at = None
                    src.save()
