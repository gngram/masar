"""Parameter and polymorphic ParameterType hierarchy.

Mirrored 1:1 by web/js/domain/Parameter.js.
"""
from abc import ABC, abstractmethod
import re

from backend.masar_core.domain.enums import ParameterDataType

PDF_REF_PATTERN = re.compile(
    r'^pdf:([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}):(.+)$'
)

FAIL_INTERLOCK_TOKENS = frozenset({
    'fail', 'failed', 'nok', 'ng', 'no', 'reject', 'rejected',
    'hold', 'damaged', 'faulty', 'defective', 'broken',
})


class ParameterType(ABC):
    """Abstract base class for a recorded parameter data type."""
    type_key: str = ''
    label: str = ''
    requires_options: bool = False

    @abstractmethod
    def validate(self, value, options: list | None = None) -> tuple[bool, str]:
        """Validate a value for this type. Returns (is_valid, error_message)."""

    def normalize(self, value):
        """Return normalized string representation for persistence."""
        if isinstance(value, dict) and 'value' in value:
            value = value.get('value')
        if value is None:
            return ''
        return str(value).strip()

    def check_pass_interlock(self, value, options: list | None = None) -> tuple[bool, str]:
        """Return (allowed_to_pass, reason). Override on types with semantic PASS/FAIL values."""
        return True, ''

    def to_dict(self) -> dict:
        return {
            'type_key': self.type_key,
            'label': self.label,
            'requires_options': self.requires_options,
        }


class NumericParameterType(ParameterType):
    type_key = ParameterDataType.NUMERIC
    label = 'Numeric'
    requires_options = False

    def validate(self, value, options: list | None = None) -> tuple[bool, str]:
        norm = self.normalize(value)
        if norm == '':
            return True, ''
        try:
            float(norm)
            return True, ''
        except (ValueError, TypeError):
            return False, f"Expected a numeric value, got '{norm}'."


class TextParameterType(ParameterType):
    type_key = ParameterDataType.TEXT
    label = 'Text'
    requires_options = False

    def validate(self, value, options: list | None = None) -> tuple[bool, str]:
        return True, ''


class BooleanParameterType(ParameterType):
    type_key = ParameterDataType.BOOLEAN
    label = 'Boolean'
    requires_options = False

    _TRUE_VALUES = {'true', '1', 'yes', 'y', 'pass', 'ok'}
    _FALSE_VALUES = {'false', '0', 'no', 'n', 'fail', 'nok'}

    def normalize(self, value):
        raw = super().normalize(value)
        low = raw.lower()
        if low in self._TRUE_VALUES:
            return 'true'
        if low in self._FALSE_VALUES:
            return 'false'
        return raw

    def validate(self, value, options: list | None = None) -> tuple[bool, str]:
        raw = super().normalize(value)
        if raw == '':
            return True, ''
        if raw.lower() in (self._TRUE_VALUES | self._FALSE_VALUES):
            return True, ''
        return False, f"Expected a boolean value (true/false/yes/no), got '{raw}'."

    def check_pass_interlock(self, value, options: list | None = None) -> tuple[bool, str]:
        if self.normalize(value) == 'false':
            return False, 'recorded as No / Fail'
        return True, ''


class SelectParameterType(ParameterType):
    type_key = ParameterDataType.SELECT
    label = 'Select Dropdown'
    requires_options = True

    def validate(self, value, options: list | None = None) -> tuple[bool, str]:
        norm = self.normalize(value)
        if norm == '':
            return True, ''
        allowed = [str(o).strip() for o in (options or []) if str(o).strip()]
        if allowed and norm not in allowed:
            return False, f"Value '{norm}' is not one of the allowed options: {', '.join(allowed)}."
        return True, ''

    def check_pass_interlock(self, value, options: list | None = None) -> tuple[bool, str]:
        norm = self.normalize(value)
        if norm and norm.lower() in FAIL_INTERLOCK_TOKENS:
            return False, f"selected '{norm}'"
        return True, ''


class RadioParameterType(ParameterType):
    type_key = ParameterDataType.RADIO
    label = 'Radio Choice'
    requires_options = True

    def validate(self, value, options: list | None = None) -> tuple[bool, str]:
        norm = self.normalize(value)
        if norm == '':
            return True, ''
        allowed = [str(o).strip() for o in (options or []) if str(o).strip()]
        if allowed and norm not in allowed:
            return False, f"Value '{norm}' is not one of the allowed choices: {', '.join(allowed)}."
        return True, ''

    def check_pass_interlock(self, value, options: list | None = None) -> tuple[bool, str]:
        norm = self.normalize(value)
        if norm and norm.lower() in FAIL_INTERLOCK_TOKENS:
            return False, f"selected '{norm}'"
        return True, ''


class CheckboxParameterType(ParameterType):
    """Multi-select checkbox parameter storing pipe-delimited values (`Opt1|Opt2`)."""
    type_key = ParameterDataType.CHECKBOX
    label = 'Multi-Select Checkbox'
    requires_options = True

    @staticmethod
    def to_list(value) -> list[str]:
        if isinstance(value, dict) and 'value' in value:
            value = value.get('value')
        if value is None:
            return []
        if isinstance(value, (list, tuple, set)):
            raw_items = [str(v).strip() for v in value]
        else:
            raw = str(value).strip()
            if not raw:
                return []
            if '|' in raw:
                raw_items = [p.strip() for p in raw.split('|')]
            elif ';' in raw:
                raw_items = [p.strip() for p in raw.split(';')]
            else:
                raw_items = [p.strip() for p in raw.split(',')]
        seen = set()
        out = []
        for item in raw_items:
            if item and item not in seen:
                seen.add(item)
                out.append(item)
        return out

    def normalize(self, value):
        return '|'.join(self.to_list(value))

    def validate(self, value, options: list | None = None) -> tuple[bool, str]:
        selected = self.to_list(value)
        if not selected:
            return True, ''
        allowed = [str(o).strip() for o in (options or []) if str(o).strip()]
        if allowed:
            invalid = [s for s in selected if s not in allowed]
            if invalid:
                return False, f"Invalid checkbox value(s): {', '.join(invalid)}. Allowed: {', '.join(allowed)}."
        return True, ''

    def check_pass_interlock(self, value, options: list | None = None) -> tuple[bool, str]:
        selected = self.to_list(value)
        if not selected:
            return True, ''
        allowed = [str(o).strip() for o in (options or []) if str(o).strip()]
        if allowed:
            invalid = [s for s in selected if s not in allowed]
            if invalid:
                return False, f"invalid selection(s): {', '.join(invalid)}"
        flagged = [s for s in selected if s.lower() in FAIL_INTERLOCK_TOKENS]
        if flagged:
            return False, f"checked fail option(s): {', '.join(flagged)}"
        return True, ''


class PdfParameterType(ParameterType):
    type_key = ParameterDataType.PDF
    label = 'PDF Attachment'
    requires_options = False

    def validate(self, value, options: list | None = None) -> tuple[bool, str]:
        norm = self.normalize(value)
        if norm == '':
            return True, ''
        if PDF_REF_PATTERN.match(norm):
            return True, ''
        return False, "Expected a PDF attachment reference in the form 'pdf:<uuid>:<filename>'."


class ParameterTypeRegistry:
    """Registry mapping ParameterDataType keys to ParameterType instances."""
    _TYPES: dict[str, ParameterType] = {
        ParameterDataType.NUMERIC: NumericParameterType(),
        ParameterDataType.TEXT: TextParameterType(),
        ParameterDataType.BOOLEAN: BooleanParameterType(),
        ParameterDataType.SELECT: SelectParameterType(),
        ParameterDataType.RADIO: RadioParameterType(),
        ParameterDataType.CHECKBOX: CheckboxParameterType(),
        ParameterDataType.PDF: PdfParameterType(),
    }

    @classmethod
    def get(cls, type_key: str) -> ParameterType:
        key = str(type_key or ParameterDataType.TEXT).strip().upper()
        if key not in cls._TYPES:
            return cls._TYPES[ParameterDataType.TEXT]
        return cls._TYPES[key]

    @classmethod
    def is_valid(cls, type_key: str) -> bool:
        return str(type_key or '').strip().upper() in cls._TYPES

    @classmethod
    def all(cls) -> list[ParameterType]:
        return list(cls._TYPES.values())

    @classmethod
    def valid_keys(cls) -> set[str]:
        return set(cls._TYPES.keys())


class Parameter:
    """Domain entity representing a recorded parameter / test property definition."""

    def __init__(
        self,
        id: str | None = None,
        production_unit_id: str | None = None,
        param_key: str = '',
        name: str = '',
        unit: str = '',
        data_type: str = ParameterDataType.TEXT,
        default_value: str = '',
        is_critical: bool = False,
        is_required: bool = False,
        description: str = '',
        param_type: str = 'COMPONENT_PROPERTY',
        options: list | None = None,
        created_at: str | None = None,
        updated_at: str | None = None,
    ):
        self.id = str(id) if id else None
        self.production_unit_id = str(production_unit_id) if production_unit_id else None
        self.param_key = str(param_key or '').strip()
        self.name = str(name or self.param_key).strip()
        self.unit = str(unit or '').strip()
        norm_type = str(data_type or ParameterDataType.TEXT).strip().upper()
        self.data_type = norm_type if ParameterTypeRegistry.is_valid(norm_type) else ParameterDataType.TEXT
        self.parameter_type: ParameterType = ParameterTypeRegistry.get(self.data_type)
        self.default_value = str(default_value or '')
        self.is_critical = bool(is_critical)
        self.is_required = bool(is_required)
        self.description = str(description or '')
        self.param_type = str(param_type or 'COMPONENT_PROPERTY').strip().upper()
        self.options = list(options) if isinstance(options, list) else []
        self.created_at = created_at
        self.updated_at = updated_at

    def validate_value(self, value) -> tuple[bool, str]:
        norm = self.parameter_type.normalize(value)
        if self.is_required and norm == '':
            return False, f"Parameter '{self.name}' ({self.param_key}) is required."
        return self.parameter_type.validate(value, options=self.options)

    def normalize_value(self, value) -> str:
        return self.parameter_type.normalize(value)

    def check_pass_interlock(self, value) -> tuple[bool, str]:
        return self.parameter_type.check_pass_interlock(value, options=self.options)

    @classmethod
    def from_model(cls, model) -> 'Parameter':
        return cls(
            id=str(model.id),
            production_unit_id=str(model.production_unit_id) if model.production_unit_id else None,
            param_key=model.param_key,
            name=model.name,
            unit=model.unit,
            data_type=model.data_type,
            default_value=model.default_value,
            is_critical=model.is_critical,
            is_required=model.is_required,
            description=model.description,
            param_type=model.param_type,
            options=model.options or [],
            created_at=model.created_at.isoformat() if model.created_at else None,
            updated_at=model.updated_at.isoformat() if model.updated_at else None,
        )

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'production_unit_id': self.production_unit_id,
            'param_key': self.param_key,
            'name': self.name,
            'unit': self.unit,
            'data_type': self.data_type,
            'default_value': self.default_value,
            'is_critical': self.is_critical,
            'is_required': self.is_required,
            'description': self.description,
            'param_type': self.param_type,
            'options': list(self.options),
            'created_at': self.created_at,
            'updated_at': self.updated_at,
        }
