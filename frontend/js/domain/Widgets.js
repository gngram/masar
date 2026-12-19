/**
 * Widget base class, concrete widget subclasses, and WidgetRegistry.
 * 1:1 mirror of masar_core/domain/widgets.py.
 */

export class Widget {
  static widgetKey = '';
  static label = '';
  static description = '';

  constructor(config = {}) {
    this.config = config && typeof config === 'object' ? { ...config } : {};
  }

  get widgetKey() { return this.constructor.widgetKey; }
  get label() { return this.constructor.label; }
  get description() { return this.constructor.description; }
  get enabled() { return this.config.enabled === true; }

  defaultConfig(_stageKey = '') {
    throw new Error('defaultConfig must be implemented by subclass');
  }

  normalizeConfig(raw, stageKey = '') {
    const cfg = this.defaultConfig(stageKey);
    if (raw && typeof raw === 'object') {
      Object.assign(cfg, raw);
    }
    cfg.enabled = Boolean(cfg.enabled);
    return cfg;
  }

  renderCard(_context = {}) {
    return '';
  }

  toJSON() {
    return {
      widget_key: this.widgetKey,
      label: this.label,
      description: this.description,
      enabled: this.enabled,
      config: { ...this.config },
    };
  }
}

export class AutoTagGeneratorWidget extends Widget {
  static widgetKey = 'auto_tag_generator';
  static label = 'Auto Tag / UID Generator';
  static description = 'Generates sequential unique identifiers with configurable prefix, date stamp, and digit padding.';

  defaultConfig(stageKey = '') {
    const base = String(stageKey || 'UID').replace(/[^a-zA-Z0-9]/g, '').toUpperCase().slice(0, 3) || 'UID';
    return { enabled: true, prefix: `${base}-`, digits: 5, include_date: true };
  }

  normalizeConfig(raw, stageKey = '') {
    const cfg = super.normalizeConfig(raw, stageKey);
    const base = String(stageKey || 'UID').replace(/[^a-zA-Z0-9]/g, '').toUpperCase().slice(0, 3) || 'UID';
    const rawPrefix = String(cfg.prefix || '').trim().toUpperCase();
    cfg.prefix = rawPrefix || `${base}-`;
    const parsedDigits = parseInt(cfg.digits, 10);
    cfg.digits = Number.isFinite(parsedDigits) ? Math.max(3, Math.min(10, parsedDigits)) : 5;
    cfg.include_date = cfg.include_date !== false;
    return cfg;
  }

  renderCard() {
    const prefix = this.config.prefix || 'UID-';
    return `<div class="p-4 rounded-xl bg-white border border-indigo-200 shadow-xs space-y-2" data-widget-card="${this.widgetKey}">
      <div class="flex items-center justify-between">
        <span class="text-xs font-extrabold text-indigo-900">🏷️ ${this.label}</span>
        <span class="text-[10px] font-mono px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-200">${prefix}</span>
      </div>
      <p class="text-[11px] text-gray-500">Generates unique sequential IDs (${this.config.digits || 5} digits${this.config.include_date !== false ? ', dated' : ''}).</p>
      <button type="button" data-action="generate-uid" class="w-full py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold">
        Generate Next UID
      </button>
      <div data-widget-output="uid" class="hidden font-mono text-xs font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg px-2.5 py-1.5 text-center"></div>
    </div>`;
  }
}

export class TagScannerWidget extends Widget {
  static widgetKey = 'tag_scanner';
  static label = 'Barcode / QR Tag Scanner';
  static description = 'Scans barcode/QR tags and optionally verifies them against configured BoM components.';

  defaultConfig() {
    return { enabled: true, verify_against_bom: true };
  }

  normalizeConfig(raw, stageKey = '') {
    const cfg = super.normalizeConfig(raw, stageKey);
    cfg.verify_against_bom = cfg.verify_against_bom !== false;
    return cfg;
  }

  renderCard() {
    return `<div class="p-4 rounded-xl bg-white border border-sky-200 shadow-xs space-y-2" data-widget-card="${this.widgetKey}">
      <div class="flex items-center justify-between">
        <span class="text-xs font-extrabold text-sky-900">📷 ${this.label}</span>
        <span class="text-[10px] px-2 py-0.5 rounded bg-sky-50 text-sky-700 border border-sky-200">${this.config.verify_against_bom !== false ? 'BoM Verify' : 'Free Scan'}</span>
      </div>
      <div class="flex gap-2">
        <input type="text" data-widget-input="scan" placeholder="Scan or paste serial / UID..."
               class="flex-1 px-2.5 py-1.5 text-xs font-mono border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-sky-500">
        <button type="button" data-action="scan-lookup" class="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-xs font-bold">Lookup</button>
      </div>
      <div data-widget-output="scan" class="text-[11px] text-gray-500">Ready for scanner input.</div>
    </div>`;
  }
}

export class TagPrinterWidget extends Widget {
  static widgetKey = 'tag_printer';
  static label = 'Thermal Tag Printer';
  static description = 'Generates printable QR/barcode labels for serialized components.';

  defaultConfig() {
    return { enabled: true, label_size: 'standard_sticker', include_qr: true, include_barcode: true };
  }

  normalizeConfig(raw, stageKey = '') {
    const cfg = super.normalizeConfig(raw, stageKey);
    cfg.label_size = String(cfg.label_size || 'standard_sticker');
    cfg.include_qr = cfg.include_qr !== false;
    cfg.include_barcode = cfg.include_barcode !== false;
    return cfg;
  }

  renderCard() {
    return `<div class="p-4 rounded-xl bg-white border border-purple-200 shadow-xs space-y-2" data-widget-card="${this.widgetKey}">
      <div class="flex items-center justify-between">
        <span class="text-xs font-extrabold text-purple-900">🖨️ ${this.label}</span>
        <span class="text-[10px] px-2 py-0.5 rounded bg-purple-50 text-purple-700 border border-purple-200">${this.config.label_size || 'standard_sticker'}</span>
      </div>
      <div class="flex gap-2">
        <input type="text" data-widget-input="print-code" placeholder="Enter serial / UID to print..."
               class="flex-1 px-2.5 py-1.5 text-xs font-mono border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-purple-500">
        <button type="button" data-action="print-label" class="px-3 py-1.5 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-xs font-bold">Print</button>
      </div>
      <div data-widget-output="print-preview" class="pt-1 flex items-center justify-center"></div>
    </div>`;
  }
}

export class InstructionsPdfWidget extends Widget {
  static widgetKey = 'instructions_pdf';
  static label = 'Workstation Instructions PDF';
  static description = 'Attaches a PDF work instruction deck rendered as an interactive slide viewer.';

  defaultConfig() {
    return {
      enabled: false,
      title: 'Workstation Instructions',
      has_pdf: false,
      filename: '',
      size_bytes: 0,
      uploaded_at: '',
      uploaded_by: '',
    };
  }

  normalizeConfig(raw, stageKey = '') {
    const cfg = super.normalizeConfig(raw, stageKey);
    const title = String(cfg.title || 'Workstation Instructions').trim().slice(0, 120);
    cfg.title = title || 'Workstation Instructions';
    cfg.has_pdf = Boolean(cfg.has_pdf);
    cfg.filename = String(cfg.filename || '');
    cfg.size_bytes = Number(cfg.size_bytes) || 0;
    cfg.uploaded_at = String(cfg.uploaded_at || '');
    cfg.uploaded_by = String(cfg.uploaded_by || '');
    return cfg;
  }

  renderCard({ puId = '', stageKey = '' } = {}) {
    const title = this.config.title || 'Workstation Instructions';
    const hasPdf = Boolean(this.config.has_pdf);
    const href = `instructions.html?pu=${encodeURIComponent(puId)}&stage=${encodeURIComponent(stageKey)}`;
    return `<div class="p-4 rounded-xl bg-white border border-amber-200 shadow-xs space-y-2" data-widget-card="${this.widgetKey}">
      <div class="flex items-center justify-between">
        <span class="text-xs font-extrabold text-amber-900">📄 ${title}</span>
        <span class="text-[10px] px-2 py-0.5 rounded ${hasPdf ? 'bg-emerald-50 text-emerald-700 border border-emerald-200' : 'bg-gray-100 text-gray-500'}">${hasPdf ? 'PDF Ready' : 'No PDF'}</span>
      </div>
      <p class="text-[11px] text-gray-500 truncate">${hasPdf ? (this.config.filename || 'Work instruction slides') : 'Upload a PDF in Settings to enable slides.'}</p>
      ${hasPdf ? `<a href="${href}" class="block text-center py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold">Open Slide Viewer →</a>` : ''}
    </div>`;
  }
}

export class WidgetRegistry {
  static _classes = {
    [AutoTagGeneratorWidget.widgetKey]: AutoTagGeneratorWidget,
    [TagScannerWidget.widgetKey]: TagScannerWidget,
    [TagPrinterWidget.widgetKey]: TagPrinterWidget,
    [InstructionsPdfWidget.widgetKey]: InstructionsPdfWidget,
  };

  static getClass(widgetKey) {
    return WidgetRegistry._classes[String(widgetKey || '').trim()] || null;
  }

  static create(widgetKey, config = {}) {
    const Cls = WidgetRegistry.getClass(widgetKey);
    return Cls ? new Cls(config) : null;
  }

  static allClasses() {
    return Object.values(WidgetRegistry._classes);
  }

  static defaultMap(stageKey = '') {
    const out = {};
    for (const [key, Cls] of Object.entries(WidgetRegistry._classes)) {
      out[key] = new Cls().defaultConfig(stageKey);
    }
    return out;
  }

  static normalizeMap(rawWidgets = {}, stageKey = '') {
    const raw = rawWidgets && typeof rawWidgets === 'object' ? rawWidgets : {};
    const out = {};
    for (const [key, Cls] of Object.entries(WidgetRegistry._classes)) {
      out[key] = new Cls().normalizeConfig(raw[key], stageKey);
    }
    return out;
  }

  static fromMap(rawWidgets = {}) {
    const out = [];
    for (const [key, Cls] of Object.entries(WidgetRegistry._classes)) {
      out.push(new Cls(rawWidgets?.[key] || {}));
    }
    return out;
  }
}
