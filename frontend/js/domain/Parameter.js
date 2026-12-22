/**
 * Parameter and polymorphic ParameterType hierarchy.
 * 1:1 mirror of masar_core/domain/parameter.py.
 */
import { ParameterDataType } from '../core/enums.js';

const PDF_REF_PATTERN = /^pdf:([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}):(.+)$/;

const FAIL_INTERLOCK_TOKENS = new Set([
  'fail', 'failed', 'nok', 'ng', 'no', 'reject', 'rejected',
  'hold', 'damaged', 'faulty', 'defective', 'broken',
]);

export class ParameterType {
  static typeKey = '';
  static label = '';
  static requiresOptions = false;

  get typeKey() { return this.constructor.typeKey; }
  get label() { return this.constructor.label; }
  get requiresOptions() { return this.constructor.requiresOptions; }

  normalize(value) {
    if (value && typeof value === 'object' && 'value' in value) {
      value = value.value;
    }
    if (value === null || value === undefined) return '';
    return String(value).trim();
  }

  validate(_value, _options = []) {
    return { valid: true, error: '' };
  }

  checkPassInterlock(_value, _options = []) {
    return { allowed: true, reason: '' };
  }

  renderInput(_param, _value, _disabled = false) {
    throw new Error('renderInput must be implemented by subclass');
  }

  toJSON() {
    return {
      type_key: this.typeKey,
      label: this.label,
      requires_options: this.requiresOptions,
    };
  }
}

export class NumericParameterType extends ParameterType {
  static typeKey = ParameterDataType.NUMERIC;
  static label = 'Numeric';
  static requiresOptions = false;

  validate(value) {
    const norm = this.normalize(value);
    if (norm === '') return { valid: true, error: '' };
    const ok = !Number.isNaN(Number(norm));
    return ok ? { valid: true, error: '' } : { valid: false, error: `Expected a numeric value, got '${norm}'.` };
  }

  renderInput(param, value = '', disabled = false) {
    return `<input type="number" step="any" data-param-key="${esc(param.paramKey)}" value="${esc(this.normalize(value))}"
      ${disabled ? 'disabled' : ''} placeholder="Enter ${esc(param.name)}"
      class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:bg-gray-100">`;
  }
}

export class TextParameterType extends ParameterType {
  static typeKey = ParameterDataType.TEXT;
  static label = 'Text';
  static requiresOptions = false;

  renderInput(param, value = '', disabled = false) {
    return `<input type="text" data-param-key="${esc(param.paramKey)}" value="${esc(this.normalize(value))}"
      ${disabled ? 'disabled' : ''} placeholder="Enter ${esc(param.name)}"
      class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:bg-gray-100">`;
  }
}

export class BooleanParameterType extends ParameterType {
  static typeKey = ParameterDataType.BOOLEAN;
  static label = 'Boolean';
  static requiresOptions = false;

  static TRUE_VALUES = new Set(['true', '1', 'yes', 'y', 'pass', 'ok']);
  static FALSE_VALUES = new Set(['false', '0', 'no', 'n', 'fail', 'nok']);

  normalize(value) {
    const raw = super.normalize(value);
    const low = raw.toLowerCase();
    if (BooleanParameterType.TRUE_VALUES.has(low)) return 'true';
    if (BooleanParameterType.FALSE_VALUES.has(low)) return 'false';
    return raw;
  }

  validate(value) {
    const raw = super.normalize(value);
    if (raw === '') return { valid: true, error: '' };
    const low = raw.toLowerCase();
    if (BooleanParameterType.TRUE_VALUES.has(low) || BooleanParameterType.FALSE_VALUES.has(low)) {
      return { valid: true, error: '' };
    }
    return { valid: false, error: `Expected a boolean value, got '${raw}'.` };
  }

  checkPassInterlock(value) {
    if (this.normalize(value) === 'false') {
      return { allowed: false, reason: 'recorded as No / Fail' };
    }
    return { allowed: true, reason: '' };
  }

  renderInput(param, value = '', disabled = false) {
    const norm = this.normalize(value);
    return `<select data-param-key="${esc(param.paramKey)}" ${disabled ? 'disabled' : ''}
      class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:bg-gray-100">
      <option value="">-- Select --</option>
      <option value="true" ${norm === 'true' ? 'selected' : ''}>Yes / Pass</option>
      <option value="false" ${norm === 'false' ? 'selected' : ''}>No / Fail</option>
    </select>`;
  }
}

export class SelectParameterType extends ParameterType {
  static typeKey = ParameterDataType.SELECT;
  static label = 'Select Dropdown';
  static requiresOptions = true;

  validate(value, options = []) {
    const norm = this.normalize(value);
    if (norm === '') return { valid: true, error: '' };
    if (options.length > 0 && !options.map((o) => String(o).trim()).includes(norm)) {
      return { valid: false, error: `Value '${norm}' is not in allowed options.` };
    }
    return { valid: true, error: '' };
  }

  checkPassInterlock(value) {
    const norm = this.normalize(value);
    if (norm && FAIL_INTERLOCK_TOKENS.has(norm.toLowerCase())) {
      return { allowed: false, reason: `selected '${norm}'` };
    }
    return { allowed: true, reason: '' };
  }

  renderInput(param, value = '', disabled = false) {
    const norm = this.normalize(value);
    const opts = (param.options || [])
      .map((o) => `<option value="${esc(o)}" ${norm === String(o) ? 'selected' : ''}>${esc(o)}</option>`)
      .join('');
    return `<select data-param-key="${esc(param.paramKey)}" ${disabled ? 'disabled' : ''}
      class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:bg-gray-100">
      <option value="">-- Select --</option>${opts}</select>`;
  }
}

export class RadioParameterType extends ParameterType {
  static typeKey = ParameterDataType.RADIO;
  static label = 'Radio Choice';
  static requiresOptions = true;

  validate(value, options = []) {
    const norm = this.normalize(value);
    if (norm === '') return { valid: true, error: '' };
    if (options.length > 0 && !options.map((o) => String(o).trim()).includes(norm)) {
      return { valid: false, error: `Value '${norm}' is not in allowed choices.` };
    }
    return { valid: true, error: '' };
  }

  checkPassInterlock(value) {
    const norm = this.normalize(value);
    if (norm && FAIL_INTERLOCK_TOKENS.has(norm.toLowerCase())) {
      return { allowed: false, reason: `selected '${norm}'` };
    }
    return { allowed: true, reason: '' };
  }

  renderInput(param, value = '', disabled = false) {
    const norm = this.normalize(value);
    return `<div class="flex flex-wrap gap-2 py-1" data-radio-group="${esc(param.paramKey)}">
      ${(param.options || []).map((o) => `
        <label class="inline-flex items-center space-x-1.5 text-xs bg-white border border-gray-200 rounded-lg px-2.5 py-1.5 cursor-pointer">
          <input type="radio" name="param_radio_${esc(param.paramKey)}" data-param-key="${esc(param.paramKey)}"
                 value="${esc(o)}" ${norm === String(o) ? 'checked' : ''} ${disabled ? 'disabled' : ''}
                 class="text-indigo-600 focus:ring-indigo-500">
          <span>${esc(o)}</span>
        </label>
      `).join('')}
    </div>`;
  }
}

export class CheckboxParameterType extends ParameterType {
  static typeKey = ParameterDataType.CHECKBOX;
  static label = 'Multi-Select Checkbox';
  static requiresOptions = true;

  static toList(value) {
    if (value && typeof value === 'object' && !Array.isArray(value) && 'value' in value) {
      value = value.value;
    }
    if (value === null || value === undefined) return [];
    let rawItems;
    if (Array.isArray(value)) {
      rawItems = value.map((v) => String(v).trim());
    } else {
      const raw = String(value).trim();
      if (!raw) return [];
      const sep = raw.includes('|') ? '|' : (raw.includes(';') ? ';' : ',');
      rawItems = raw.split(sep).map((s) => s.trim());
    }
    const seen = new Set();
    const out = [];
    for (const item of rawItems) {
      if (item && !seen.has(item)) {
        seen.add(item);
        out.push(item);
      }
    }
    return out;
  }

  normalize(value) {
    return CheckboxParameterType.toList(value).join('|');
  }

  validate(value, options = []) {
    const selected = CheckboxParameterType.toList(value);
    if (selected.length === 0) return { valid: true, error: '' };
    const allowed = (options || []).map((o) => String(o).trim()).filter(Boolean);
    if (allowed.length > 0) {
      const invalid = selected.filter((s) => !allowed.includes(s));
      if (invalid.length > 0) {
        return { valid: false, error: `Invalid checkbox value(s): ${invalid.join(', ')}.` };
      }
    }
    return { valid: true, error: '' };
  }

  checkPassInterlock(value, options = []) {
    const selected = CheckboxParameterType.toList(value);
    if (selected.length === 0) return { allowed: true, reason: '' };
    const allowed = (options || []).map((o) => String(o).trim()).filter(Boolean);
    if (allowed.length > 0) {
      const invalid = selected.filter((s) => !allowed.includes(s));
      if (invalid.length > 0) {
        return { allowed: false, reason: `invalid selection(s): ${invalid.join(', ')}` };
      }
    }
    const flagged = selected.filter((s) => FAIL_INTERLOCK_TOKENS.has(s.toLowerCase()));
    if (flagged.length > 0) {
      return { allowed: false, reason: `checked fail option(s): ${flagged.join(', ')}` };
    }
    return { allowed: true, reason: '' };
  }

  renderInput(param, value = '', disabled = false) {
    const selected = new Set(CheckboxParameterType.toList(value));
    return `<div class="flex flex-wrap gap-2 py-1" data-checkbox-group="${esc(param.paramKey)}">
      ${(param.options || []).map((o) => `
        <label class="inline-flex items-center space-x-1.5 text-xs bg-white border border-gray-200 rounded-lg px-2.5 py-1.5 cursor-pointer">
          <input type="checkbox" data-param-key="${esc(param.paramKey)}"
                 value="${esc(o)}" ${selected.has(String(o)) ? 'checked' : ''} ${disabled ? 'disabled' : ''}
                 class="rounded text-indigo-600 focus:ring-indigo-500">
          <span>${esc(o)}</span>
        </label>
      `).join('')}
    </div>`;
  }
}

export class PdfParameterType extends ParameterType {
  static typeKey = ParameterDataType.PDF;
  static label = 'PDF Attachment';
  static requiresOptions = false;

  validate(value) {
    const norm = this.normalize(value);
    if (norm === '') return { valid: true, error: '' };
    return PDF_REF_PATTERN.test(norm)
      ? { valid: true, error: '' }
      : { valid: false, error: "Expected a PDF reference 'pdf:<uuid>:<filename>'." };
  }

  renderInput(param, value = '', disabled = false) {
    const norm = this.normalize(value);
    const filename = norm.startsWith('pdf:') ? norm.split(':').slice(2).join(':') : '';
    return `<div class="space-y-1.5">
      <input type="hidden" data-param-key="${esc(param.paramKey)}" value="${esc(norm)}">
      <input type="file" accept=".pdf,application/pdf" data-pdf-upload-key="${esc(param.paramKey)}"
        ${disabled ? 'disabled' : ''}
        class="w-full text-[11px] text-gray-600 file:mr-2 file:py-1 file:px-2.5 file:rounded file:border-0 file:text-[11px] file:font-semibold file:bg-indigo-50 file:text-indigo-700 hover:file:bg-indigo-100">
      <div class="text-[10px] text-gray-500 font-mono" data-pdf-status-key="${esc(param.paramKey)}">
        ${filename ? `Attached: ${esc(filename)}` : 'No PDF attached'}
      </div>
    </div>`;
  }
}

export class ParameterTypeRegistry {
  static _types = {
    [ParameterDataType.NUMERIC]: new NumericParameterType(),
    [ParameterDataType.TEXT]: new TextParameterType(),
    [ParameterDataType.BOOLEAN]: new BooleanParameterType(),
    [ParameterDataType.SELECT]: new SelectParameterType(),
    [ParameterDataType.RADIO]: new RadioParameterType(),
    [ParameterDataType.CHECKBOX]: new CheckboxParameterType(),
    [ParameterDataType.PDF]: new PdfParameterType(),
  };

  static get(typeKey) {
    const key = String(typeKey || ParameterDataType.TEXT).trim().toUpperCase();
    return ParameterTypeRegistry._types[key] || ParameterTypeRegistry._types[ParameterDataType.TEXT];
  }

  static isValid(typeKey) {
    return Object.prototype.hasOwnProperty.call(
      ParameterTypeRegistry._types,
      String(typeKey || '').trim().toUpperCase()
    );
  }

  static all() {
    return Object.values(ParameterTypeRegistry._types);
  }

  static validKeys() {
    return new Set(Object.keys(ParameterTypeRegistry._types));
  }
}

export class Parameter {
  constructor(data = {}) {
    this.id = data.id || null;
    this.productionUnitId = data.production_unit_id || null;
    this.paramKey = String(data.param_key || '').trim();
    this.name = String(data.name || this.paramKey).trim();
    this.unit = String(data.unit || '').trim();
    const normType = String(data.data_type || ParameterDataType.TEXT).trim().toUpperCase();
    this.dataType = ParameterTypeRegistry.isValid(normType) ? normType : ParameterDataType.TEXT;
    this.parameterType = ParameterTypeRegistry.get(this.dataType);
    this.defaultValue = String(data.default_value || '');
    this.isCritical = Boolean(data.is_critical);
    this.isRequired = Boolean(data.is_required);
    this.description = String(data.description || '');
    this.paramType = String(data.param_type || 'COMPONENT_PROPERTY').trim().toUpperCase();
    this.options = Array.isArray(data.options) ? [...data.options] : [];
    this.createdAt = data.created_at || null;
    this.updatedAt = data.updated_at || null;
  }

  static fromJSON(json) {
    return new Parameter(json || {});
  }

  validateValue(value) {
    const norm = this.parameterType.normalize(value);
    if (this.isRequired && norm === '') {
      return { valid: false, error: `Parameter '${this.name}' (${this.paramKey}) is required.` };
    }
    return this.parameterType.validate(value, this.options);
  }

  renderInput(value = '', disabled = false) {
    return this.parameterType.renderInput(this, value, disabled);
  }

  toJSON() {
    return {
      id: this.id,
      production_unit_id: this.productionUnitId,
      param_key: this.paramKey,
      name: this.name,
      unit: this.unit,
      data_type: this.dataType,
      default_value: this.defaultValue,
      is_critical: this.isCritical,
      is_required: this.isRequired,
      description: this.description,
      param_type: this.paramType,
      options: [...this.options],
      created_at: this.createdAt,
      updated_at: this.updatedAt,
    };
  }
}

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
