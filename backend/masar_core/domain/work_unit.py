"""WorkUnit hierarchy: WorkUnit (ABC) -> Division, WorkCenter.

Mirrored 1:1 by web/js/domain/WorkUnit.js.
Zero legacy aliases; zero PU-specific logic.
"""
from abc import ABC, abstractmethod

from backend.masar_core.domain.enums import StageRole, WorkUnitCategory
from backend.masar_core.domain.parameter import Parameter
from backend.masar_core.domain.widgets import WidgetRegistry


class WorkUnit(ABC):
    """Abstract base class for every manufacturing node in a ProductionUnit."""

    def __init__(
        self,
        id: str | None = None,
        production_unit_id: str | None = None,
        stage_key: str = '',
        name: str = '',
        sequence_num: int = 0,
        description: str = '',
        created_at: str | None = None,
    ):
        self.id = str(id) if id else None
        self.production_unit_id = str(production_unit_id) if production_unit_id else None
        self.stage_key = str(stage_key or '').strip().upper()
        self.name = str(name or self.stage_key).strip()
        self.sequence_num = int(sequence_num or 0)
        self.description = str(description or '')
        self.created_at = created_at

    @property
    @abstractmethod
    def unit_category(self) -> str:
        """Canonical WorkUnitCategory."""

    @property
    def is_division(self) -> bool:
        return self.unit_category == WorkUnitCategory.DIVISION

    @property
    def is_work_center(self) -> bool:
        return self.unit_category == WorkUnitCategory.WORK_CENTER

    @abstractmethod
    def to_dict(self) -> dict:
        """Serialize to canonical API dict matching frontend JSON 1:1."""


class Division(WorkUnit):
    """Container WorkUnit that groups and coordinates child Work Centers.

    Divisions strictly hold NO widgets, BoM inputs, outputs, source_stages, or parameters.
    """

    def __init__(
        self,
        id: str | None = None,
        production_unit_id: str | None = None,
        stage_key: str = '',
        name: str = '',
        sequence_num: int = 0,
        description: str = '',
        work_centers: list['WorkCenter'] | None = None,
        created_at: str | None = None,
    ):
        super().__init__(
            id=id,
            production_unit_id=production_unit_id,
            stage_key=stage_key,
            name=name,
            sequence_num=sequence_num,
            description=description,
            created_at=created_at,
        )
        self.work_centers: list[WorkCenter] = list(work_centers or [])

    @property
    def unit_category(self) -> str:
        return WorkUnitCategory.DIVISION

    def get_work_centers(self, model_qs=None) -> list:
        if model_qs is not None:
            return list(model_qs)
        if not self.production_unit_id:
            return self.work_centers
        from backend.apps.identity.models import PipelineStage
        return list(
            PipelineStage.objects.filter(
                production_unit_id=self.production_unit_id,
                parent_stage_key=self.stage_key,
            ).order_by('sequence_num', 'id')
        )

    @classmethod
    def from_model(cls, stage) -> 'Division':
        return cls(
            id=str(stage.id),
            production_unit_id=str(stage.production_unit_id) if stage.production_unit_id else None,
            stage_key=stage.stage_key,
            name=stage.name,
            sequence_num=stage.sequence_num,
            description=stage.description,
            created_at=stage.created_at.isoformat() if stage.created_at else None,
        )

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'production_unit_id': self.production_unit_id,
            'stage_key': self.stage_key,
            'name': self.name,
            'sequence_num': self.sequence_num,
            'description': self.description,
            'parent_stage_key': '',
            'unit_category': WorkUnitCategory.DIVISION,
            'stage_role': StageRole.GENERAL,
            'is_division': True,
            'is_work_center': False,
            'is_first_work_center': False,
            'allow_drop_faulty': False,
            'output_product_name': '',
            'output_product_code': '',
            'output_items': [],
            'bom_inputs': [],
            'source_stages': [],
            'assigned_parameters': [],
            'mutable_parameters': [],
            'intermediate_statuses': [],
            'custom_fields': [],
            'enabled_widgets': {},
            'created_at': self.created_at,
        }


class WorkCenter(WorkUnit):
    """Operational execution station (top-level or inside a Division)."""

    role: str = StageRole.GENERAL
    default_allow_drop_faulty: bool = False
    supports_wip_build: bool = False
    is_intake_capable: bool = False

    def __init__(
        self,
        id: str | None = None,
        production_unit_id: str | None = None,
        stage_key: str = '',
        name: str = '',
        sequence_num: int = 0,
        description: str = '',
        parent_stage_key: str = '',
        stage_role: str | None = None,
        allow_drop_faulty: bool | None = None,
        output_product_name: str = '',
        output_product_code: str = '',
        output_items: list | None = None,
        bom_inputs: list | None = None,
        source_stages: list | None = None,
        assigned_parameters: list | None = None,
        mutable_parameters: list | None = None,
        intermediate_statuses: list | None = None,
        custom_fields: list | None = None,
        enabled_widgets: dict | None = None,
        instructions_pdf_name: str = '',
        instructions_pdf_size: int = 0,
        instructions_pdf_updated_at: str = '',
        instructions_pdf_uploaded_by: str = '',
        is_first_work_center: bool = False,
        created_at: str | None = None,
    ):
        super().__init__(
            id=id,
            production_unit_id=production_unit_id,
            stage_key=stage_key,
            name=name,
            sequence_num=sequence_num,
            description=description,
            created_at=created_at,
        )
        self.parent_stage_key = str(parent_stage_key or '').strip().upper()
        explicit_role = str(stage_role or self.role or StageRole.GENERAL).strip().upper()
        self.stage_role = explicit_role if explicit_role in StageRole.VALID else StageRole.GENERAL
        self._allow_drop_faulty = allow_drop_faulty
        self.output_product_name = str(output_product_name or '')
        self.output_product_code = str(output_product_code or '')
        self.output_items = list(output_items) if isinstance(output_items, list) else []
        self.bom_inputs = list(bom_inputs) if isinstance(bom_inputs, list) else []
        self.source_stages = [str(k).strip().upper() for k in (source_stages or []) if str(k).strip()]
        self.assigned_parameters = list(assigned_parameters) if isinstance(assigned_parameters, list) else []
        self.mutable_parameters = list(mutable_parameters) if isinstance(mutable_parameters, list) else []
        self.intermediate_statuses = list(intermediate_statuses) if isinstance(intermediate_statuses, list) else []
        self.custom_fields = list(custom_fields) if isinstance(custom_fields, list) else []
        self.enabled_widgets = WidgetRegistry.normalize_map(enabled_widgets, self.stage_key)
        self.instructions_pdf_name = str(instructions_pdf_name or '')
        self.instructions_pdf_size = int(instructions_pdf_size or 0)
        self.instructions_pdf_updated_at = str(instructions_pdf_updated_at or '')
        self.instructions_pdf_uploaded_by = str(instructions_pdf_uploaded_by or '')
        self.is_first_work_center = bool(is_first_work_center)

    @property
    def unit_category(self) -> str:
        return WorkUnitCategory.WORK_CENTER

    @property
    def is_in_division(self) -> bool:
        return bool(self.parent_stage_key)

    def allows_drop_faulty(self) -> bool:
        if self._allow_drop_faulty is not None:
            return bool(self._allow_drop_faulty)
        return bool(self.default_allow_drop_faulty)

    def allows_input_component(self, source_stage_key: str, product_code: str) -> bool:
        """Check whether an upstream component is permitted by this WorkCenter's bom_inputs."""
        if not self.bom_inputs:
            return True
        src_upper = str(source_stage_key or '').strip().upper()
        code_upper = str(product_code or '').strip().upper()
        if not code_upper:
            return False
        for entry in self.bom_inputs:
            if not isinstance(entry, dict):
                continue
            entry_code = str(entry.get('component_id') or entry.get('item_code') or '').strip().upper()
            if entry_code != code_upper:
                continue
            entry_src = str(entry.get('source_stage_key') or '').strip().upper()
            if not entry_src or not src_upper or entry_src == src_upper:
                return True
        return False

    def get_defined_outputs(self) -> list[dict]:
        outputs = []
        seen = set()
        for it in self.output_items:
            if not isinstance(it, dict):
                continue
            code = str(it.get('item_code') or it.get('component_id') or '').strip()
            name = str(it.get('name') or it.get('component_name') or code).strip()
            if code and code.upper() not in seen:
                seen.add(code.upper())
                outputs.append({
                    'item_code': code,
                    'name': name or code,
                    'unit': str(it.get('unit') or 'pcs'),
                })
        if not outputs and (self.output_product_code or self.output_product_name):
            code = self.output_product_code.strip()
            if code:
                outputs.append({
                    'item_code': code,
                    'name': self.output_product_name.strip() or code,
                    'unit': 'pcs',
                })
        return outputs

    def get_widget(self, widget_key: str):
        cfg = self.enabled_widgets.get(widget_key)
        return WidgetRegistry.create(widget_key, cfg)

    def get_autotag_prefix(self) -> str:
        cfg = self.enabled_widgets.get('auto_tag_generator') or {}
        raw = str(cfg.get('prefix') or '').strip()
        if raw:
            return raw
        base = ''.join(ch for ch in self.stage_key if ch.isalnum())[:3] or 'UID'
        return f'{base}-'

    @staticmethod
    def find_missing_required_parameters(parameters: list[Parameter], raw_values: dict) -> list[Parameter]:
        """Return all required Parameter definitions missing a non-empty value in `raw_values`."""
        vals = raw_values if isinstance(raw_values, dict) else {}
        missing: list[Parameter] = []
        for param in parameters:
            if not param.is_required:
                continue
            raw = vals.get(param.param_key)
            if isinstance(raw, dict):
                raw = raw.get('value')
            if str(raw if raw is not None else '').strip() == '':
                missing.append(param)
        return missing

    @staticmethod
    def find_pass_blockers(parameters: list[Parameter], raw_values: dict) -> list[tuple[Parameter, str]]:
        """Return (Parameter, reason) pairs whose values violate semantic PASS/release interlocks."""
        vals = raw_values if isinstance(raw_values, dict) else {}
        blockers: list[tuple[Parameter, str]] = []
        for param in parameters:
            if param.param_key not in vals:
                continue
            ok, reason = param.check_pass_interlock(vals.get(param.param_key))
            if not ok:
                blockers.append((param, reason))
        return blockers

    def validate_parameter_values(
        self,
        parameters: list[Parameter],
        raw_values: dict,
        enforce_required: bool = False,
        enforce_pass_interlocks: bool = False,
    ) -> tuple[dict, str | None]:
        """Validate parameter values using polymorphic ParameterType subclasses."""
        param_map = {p.param_key: p for p in parameters}
        cleaned = {}
        for k, v in (raw_values or {}).items():
            param = param_map.get(k)
            if not param:
                cleaned[k] = v
                continue
            ok, err = param.validate_value(v)
            if not ok:
                return {}, err
            cleaned[k] = param.normalize_value(v)
        if enforce_required:
            missing = self.find_missing_required_parameters(parameters, cleaned)
            if missing:
                names = ', '.join(p.name or p.param_key for p in missing)
                return {}, f'Missing mandatory parameter(s): {names}'
        if enforce_pass_interlocks:
            blockers = self.find_pass_blockers(parameters, cleaned)
            if blockers:
                details = '; '.join(f'{p.name or p.param_key} ({reason})' for p, reason in blockers)
                return {}, f'Cannot mark PASS due to failing parameter(s): {details}'
        return cleaned, None

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'production_unit_id': self.production_unit_id,
            'stage_key': self.stage_key,
            'name': self.name,
            'sequence_num': self.sequence_num,
            'description': self.description,
            'parent_stage_key': self.parent_stage_key,
            'unit_category': WorkUnitCategory.WORK_CENTER,
            'stage_role': self.stage_role,
            'is_division': False,
            'is_work_center': True,
            'is_first_work_center': self.is_first_work_center,
            'allow_drop_faulty': self.allows_drop_faulty(),
            'supports_wip_build': self.supports_wip_build,
            'is_intake_capable': self.is_intake_capable,
            'output_product_name': self.output_product_name,
            'output_product_code': self.output_product_code,
            'output_items': list(self.output_items),
            'bom_inputs': list(self.bom_inputs),
            'source_stages': list(self.source_stages),
            'assigned_parameters': list(self.assigned_parameters),
            'mutable_parameters': list(self.mutable_parameters),
            'intermediate_statuses': list(self.intermediate_statuses),
            'custom_fields': list(self.custom_fields),
            'enabled_widgets': dict(self.enabled_widgets),
            'created_at': self.created_at,
        }
