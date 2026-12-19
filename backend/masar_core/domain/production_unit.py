"""ProductionUnitDomain entity and lifecycle methods.

Mirrored 1:1 by web/js/domain/ProductionUnit.js.
"""
from backend.masar_core.domain.enums import WorkUnitCategory
from backend.masar_core.domain.widgets import WidgetRegistry
from backend.masar_core.domain.work_centers import WorkCenterFactory
from backend.masar_core.domain.work_unit import Division, WorkCenter, WorkUnit


class ProductionUnitDomain:
    """Domain representation of a ProductionUnit and its ordered WorkUnit hierarchy."""

    def __init__(
        self,
        id: str | None = None,
        code: str = '',
        name: str = '',
        description: str = '',
        custom_roles: list | None = None,
        created_at: str | None = None,
    ):
        self.id = str(id) if id else None
        self.code = str(code or '').strip()
        self.name = str(name or '').strip()
        self.description = str(description or '').strip()
        self.custom_roles = list(custom_roles) if isinstance(custom_roles, list) else []
        self.created_at = created_at

    @classmethod
    def from_model(cls, model) -> 'ProductionUnitDomain':
        return cls(
            id=str(model.id),
            code=model.code,
            name=model.name,
            description=model.description,
            custom_roles=model.custom_roles or [],
            created_at=model.created_at.isoformat() if model.created_at else None,
        )

    def to_dict(self, user_count: int | None = None) -> dict:
        data = {
            'id': self.id,
            'code': self.code,
            'name': self.name,
            'description': self.description,
            'custom_roles': list(self.custom_roles),
            'created_at': self.created_at,
        }
        if user_count is not None:
            data['user_count'] = user_count
        return data

    @staticmethod
    def get_work_units(pu_model) -> list[WorkUnit]:
        from backend.apps.identity.models import PipelineStage
        stages = list(PipelineStage.objects.filter(production_unit=pu_model).order_by('sequence_num', 'id'))
        first_key = ProductionUnitDomain.get_first_work_center_key(pu_model, stages=stages)
        return [
            WorkCenterFactory.from_model(s, is_first_work_center=(s.stage_key == first_key))
            for s in stages
        ]

    @staticmethod
    def get_divisions(pu_model) -> list[Division]:
        return [u for u in ProductionUnitDomain.get_work_units(pu_model) if isinstance(u, Division)]

    @staticmethod
    def get_work_centers(pu_model) -> list[WorkCenter]:
        return [u for u in ProductionUnitDomain.get_work_units(pu_model) if isinstance(u, WorkCenter)]

    @staticmethod
    def get_first_work_center_key(pu_model, stages: list | None = None) -> str:
        if stages is None:
            from backend.apps.identity.models import PipelineStage
            stages = list(PipelineStage.objects.filter(production_unit=pu_model).order_by('sequence_num', 'id'))
        if not stages:
            return ''
        top_level = [s for s in stages if not (s.parent_stage_key or '').strip()]
        children_by_parent: dict[str, list] = {}
        for s in stages:
            pkey = (s.parent_stage_key or '').strip()
            if pkey:
                children_by_parent.setdefault(pkey, []).append(s)
        for top in top_level:
            if top.is_division:
                children = children_by_parent.get(top.stage_key, [])
                if children:
                    return children[0].stage_key
            else:
                return top.stage_key
        return ''

    @staticmethod
    def compute_producible_components(pu_model, stages: list | None = None) -> dict[str, list[dict]]:
        """Compute producible output components for every Work Center in `pu_model`.

        Returns `{stage_key: [{item_code, name, unit, is_traceable, source_type}]}`.
        """
        from backend.apps.identity.models import MasterBomComponent, PipelineStage

        if stages is None:
            stages = list(PipelineStage.objects.filter(production_unit=pu_model).order_by('sequence_num', 'id'))
        stage_map = {s.stage_key: s for s in stages}

        all_bom = list(MasterBomComponent.objects.filter(production_unit=pu_model, is_active=True).order_by('component_id'))
        bom_by_code = {b.component_id.strip().upper(): b for b in all_bom}

        downstream_output_codes: set[str] = set()
        for s in stages:
            if s.output_product_code:
                downstream_output_codes.add(str(s.output_product_code).strip().upper())
            for oi in (s.output_items or []):
                if isinstance(oi, dict):
                    oc = str(oi.get('item_code') or oi.get('component_id') or '').strip().upper()
                    if oc:
                        downstream_output_codes.add(oc)

        procured_list = [
            {
                'item_code': b.component_id,
                'name': b.component_name,
                'unit': b.unit or 'PCS',
                'is_traceable': bool(b.is_traceable),
                'source_type': 'BOM',
            }
            for b in all_bom
            if b.component_id.strip().upper() not in downstream_output_codes
        ]

        cache: dict[str, list[dict]] = {}

        def _resolve(skey: str, visiting: set[str]) -> list[dict]:
            if skey in cache:
                return cache[skey]
            st = stage_map.get(skey)
            if not st or st.is_division or skey in visiting:
                return []
            next_v = visiting | {skey}
            results: dict[str, dict] = {}
            out_items = st.output_items if isinstance(st.output_items, list) else []
            for oi in out_items:
                if isinstance(oi, dict):
                    code = str(oi.get('item_code') or oi.get('component_id') or '').strip()
                    if code:
                        b = bom_by_code.get(code.upper())
                        results[code.upper()] = {
                            'item_code': code,
                            'name': str(oi.get('name') or oi.get('component_name') or (b.component_name if b else code)),
                            'unit': str(oi.get('unit') or (b.unit if b else 'PCS')),
                            'is_traceable': bool(b.is_traceable) if b else True,
                            'source_type': 'OUTPUT',
                        }
            if st.output_product_code:
                code = str(st.output_product_code).strip()
                if code.upper() not in results:
                    b = bom_by_code.get(code.upper())
                    results[code.upper()] = {
                        'item_code': code,
                        'name': str(st.output_product_name or (b.component_name if b else code)),
                        'unit': b.unit if b else 'PCS',
                        'is_traceable': bool(b.is_traceable) if b else True,
                        'source_type': 'OUTPUT',
                    }
            if not results:
                # Pass-through Work Center: inherit from explicit bom_inputs, else source_stages, else procured BoM
                bom_in = st.bom_inputs if isinstance(st.bom_inputs, list) else []
                if bom_in:
                    for bi in bom_in:
                        if isinstance(bi, dict):
                            code = str(bi.get('item_code') or bi.get('component_id') or '').strip()
                            if code and code.upper() not in results:
                                b = bom_by_code.get(code.upper())
                                results[code.upper()] = {
                                    'item_code': code,
                                    'name': str(bi.get('name') or bi.get('component_name') or (b.component_name if b else code)),
                                    'unit': str(bi.get('unit') or (b.unit if b else 'PCS')),
                                    'is_traceable': bool(b.is_traceable) if b else True,
                                    'source_type': 'PASSTHROUGH',
                                }
                elif st.source_stages:
                    for src_k in st.source_stages:
                        for item in _resolve(str(src_k).strip().upper(), next_v):
                            results.setdefault(item['item_code'].upper(), item)
                else:
                    for item in procured_list:
                        results.setdefault(item['item_code'].upper(), item)
            out = list(results.values())
            cache[skey] = out
            return out

        return {s.stage_key: ([] if s.is_division else _resolve(s.stage_key, set())) for s in stages}

    @staticmethod
    def provision_from_template(pu_model) -> int:
        """Seed a newly created ProductionUnit from pu_base_template.db (only if empty)."""
        from backend.apps.identity.models import PipelineStage
        from backend.masar_core.managers.database_manager import DatabaseManager

        if PipelineStage.objects.filter(production_unit=pu_model).exists():
            return 0
        template_rows = DatabaseManager.load_pu_template_units()
        created = 0
        for row in template_rows:
            cat = str(row.get('unit_category') or WorkUnitCategory.WORK_CENTER).strip().upper()
            if cat not in WorkUnitCategory.VALID:
                cat = WorkUnitCategory.WORK_CENTER
            is_div = cat == WorkUnitCategory.DIVISION
            skey = str(row['stage_key']).strip().upper()
            widgets = {} if is_div else WidgetRegistry.normalize_map(row.get('enabled_widgets'), skey)
            PipelineStage.objects.create(
                production_unit=pu_model,
                stage_key=skey,
                name=str(row.get('name') or skey),
                sequence_num=int(row.get('sequence_num') or 0),
                description=str(row.get('description') or ''),
                unit_category=cat,
                parent_stage_key='' if is_div else str(row.get('parent_stage_key') or '').strip().upper(),
                stage_role='GENERAL' if is_div else str(row.get('stage_role') or 'GENERAL').strip().upper(),
                allow_drop_faulty=None if is_div else row.get('allow_drop_faulty'),
                source_stages=[] if is_div else list(row.get('source_stages') or []),
                intermediate_statuses=[] if is_div else list(row.get('intermediate_statuses') or []),
                enabled_widgets=widgets,
            )
            created += 1
        return created
