"""Widget base class, concrete widget subclasses, and WidgetRegistry.

Mirrored 1:1 by web/js/domain/Widgets.js.
"""
from abc import ABC, abstractmethod


class Widget(ABC):
    """Abstract base class for a Work Center operational widget."""
    widget_key: str = ''
    label: str = ''
    description: str = ''

    def __init__(self, config: dict | None = None):
        self.config = dict(config) if isinstance(config, dict) else {}

    @property
    def enabled(self) -> bool:
        return bool(self.config.get('enabled') is True)

    @abstractmethod
    def default_config(self, stage_key: str = '') -> dict:
        """Return default configuration dict for a Work Center."""

    def normalize_config(self, raw: dict | None, stage_key: str = '') -> dict:
        defaults = self.default_config(stage_key)
        if not isinstance(raw, dict):
            return defaults
        merged = dict(defaults)
        merged.update(raw)
        merged['enabled'] = bool(raw.get('enabled', defaults.get('enabled', False)) is True)
        return merged

    def to_dict(self) -> dict:
        return {
            'widget_key': self.widget_key,
            'label': self.label,
            'description': self.description,
            'enabled': self.enabled,
            'config': dict(self.config),
        }


class AutoTagGeneratorWidget(Widget):
    widget_key = 'auto_tag_generator'
    label = 'Auto Tag / UID Generator'
    description = 'Generates sequential unique identifiers with configurable prefix, date stamp, and digit padding.'

    def default_config(self, stage_key: str = '') -> dict:
        prefix_base = ''.join(ch for ch in str(stage_key or 'UID').upper() if ch.isalnum())[:3] or 'UID'
        return {
            'enabled': True,
            'prefix': f'{prefix_base}-',
            'digits': 5,
            'include_date': True,
        }

    def normalize_config(self, raw: dict | None, stage_key: str = '') -> dict:
        cfg = super().normalize_config(raw, stage_key)
        raw_prefix = str(cfg.get('prefix') or '').strip()
        cfg['prefix'] = raw_prefix if raw_prefix else self.default_config(stage_key)['prefix']
        try:
            cfg['digits'] = max(1, min(12, int(cfg.get('digits', 5))))
        except (ValueError, TypeError):
            cfg['digits'] = 5
        cfg['include_date'] = bool(cfg.get('include_date', True))
        return cfg


class TagScannerWidget(Widget):
    widget_key = 'tag_scanner'
    label = 'Barcode / QR Tag Scanner'
    description = 'Scans barcode/QR tags and optionally verifies them against configured BoM components.'

    def default_config(self, stage_key: str = '') -> dict:
        return {
            'enabled': True,
            'verify_against_bom': True,
        }

    def normalize_config(self, raw: dict | None, stage_key: str = '') -> dict:
        cfg = super().normalize_config(raw, stage_key)
        cfg['verify_against_bom'] = bool(cfg.get('verify_against_bom', True))
        return cfg


class TagPrinterWidget(Widget):
    widget_key = 'tag_printer'
    label = 'Thermal Tag Printer'
    description = 'Generates printable QR/barcode labels for serialized components.'

    def default_config(self, stage_key: str = '') -> dict:
        return {
            'enabled': True,
            'label_size': 'standard_sticker',
            'include_qr': True,
            'include_barcode': True,
        }

    def normalize_config(self, raw: dict | None, stage_key: str = '') -> dict:
        cfg = super().normalize_config(raw, stage_key)
        cfg['label_size'] = str(cfg.get('label_size') or 'standard_sticker')
        cfg['include_qr'] = bool(cfg.get('include_qr', True))
        cfg['include_barcode'] = bool(cfg.get('include_barcode', True))
        return cfg


class InstructionsPdfWidget(Widget):
    widget_key = 'instructions_pdf'
    label = 'Workstation Instructions PDF'
    description = 'Attaches a PDF work instruction deck rendered as an interactive slide viewer.'

    def default_config(self, stage_key: str = '') -> dict:
        return {
            'enabled': False,
            'title': 'Workstation Instructions',
            'has_pdf': False,
            'filename': '',
            'size_bytes': 0,
            'uploaded_at': '',
            'uploaded_by': '',
        }

    def normalize_config(self, raw: dict | None, stage_key: str = '') -> dict:
        cfg = super().normalize_config(raw, stage_key)
        title = str(cfg.get('title') or 'Workstation Instructions').strip()[:120]
        cfg['title'] = title or 'Workstation Instructions'
        return cfg


class WidgetRegistry:
    """Registry managing all supported Work Center widgets."""
    _CLASSES: dict[str, type[Widget]] = {
        AutoTagGeneratorWidget.widget_key: AutoTagGeneratorWidget,
        TagScannerWidget.widget_key: TagScannerWidget,
        TagPrinterWidget.widget_key: TagPrinterWidget,
        InstructionsPdfWidget.widget_key: InstructionsPdfWidget,
    }

    @classmethod
    def get_class(cls, widget_key: str) -> type[Widget] | None:
        return cls._CLASSES.get(str(widget_key or '').strip())

    @classmethod
    def create(cls, widget_key: str, config: dict | None = None) -> Widget | None:
        widget_cls = cls.get_class(widget_key)
        if not widget_cls:
            return None
        return widget_cls(config=config)

    @classmethod
    def all_classes(cls) -> list[type[Widget]]:
        return list(cls._CLASSES.values())

    @classmethod
    def default_map(cls, stage_key: str = '') -> dict[str, dict]:
        return {
            key: widget_cls().default_config(stage_key)
            for key, widget_cls in cls._CLASSES.items()
        }

    @classmethod
    def normalize_map(cls, raw_widgets: dict | None, stage_key: str = '') -> dict[str, dict]:
        raw = raw_widgets if isinstance(raw_widgets, dict) else {}
        return {
            key: widget_cls().normalize_config(raw.get(key), stage_key)
            for key, widget_cls in cls._CLASSES.items()
        }
