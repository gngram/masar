/**
 * ParameterFormView — polymorphic Parameter form renderer/collector.
 * Supports all 6 ParameterDataTypes (NUMERIC, TEXT, BOOLEAN, SELECT, RADIO tick-pills, PDF upload/view/download/replace/clear).
 */
import { GuiComponent } from './GuiComponent.js';
import { ParameterDataType } from '../core/enums.js';
import { CheckboxParameterType } from '../domain/Parameter.js';
import { defaultFileManager } from '../core/FileManager.js';
import { toast } from './ToastNotifier.js';

const PDF_REF_RE = /^pdf:([0-9a-fA-F-]{36}):(.+)$/;

export class ParameterFormView extends GuiComponent {
  constructor(rootEl, {
    parameters = [],
    values = {},
    mutableKeys = null,
    readOnly = false,
    puId = '',
    stageKey = '',
    productId = '',
  } = {}) {
    super(rootEl);
    this.parameters = Array.isArray(parameters) ? parameters : [];
    this.values = { ...(values || {}) };
    this.mutableKeys = mutableKeys instanceof Set ? mutableKeys : (Array.isArray(mutableKeys) ? new Set(mutableKeys) : null);
    this.readOnly = Boolean(readOnly);
    this.puId = puId;
    this.stageKey = stageKey;
    this.productId = productId;
  }

  static parsePdfRef(val) {
    const s = String(val && typeof val === 'object' ? (val.value ?? '') : (val ?? '')).trim();
    const m = PDF_REF_RE.exec(s);
    return m ? { id: m[1], filename: m[2], ref: s } : null;
  }

  static formatDisplayValue(raw, unit = '') {
    const val = raw && typeof raw === 'object' ? raw.value : raw;
    if (val === undefined || val === null || val === '') return '—';
    const pdf = ParameterFormView.parsePdfRef(val);
    if (pdf) return `📄 ${pdf.filename}`;
    return `${String(val)}${unit ? ` ${unit}` : ''}`;
  }

  _extractVal(key) {
    const raw = this.values[key];
    if (raw && typeof raw === 'object' && 'value' in raw) return raw.value ?? '';
    return raw ?? '';
  }

  _isFieldReadOnly(param) {
    if (this.readOnly) return true;
    const key = param.param_key || param.paramKey;
    if (['internal_component_id', 'serial_number'].includes(key) && this._extractVal(key)) return true;
    if (this.mutableKeys && this.mutableKeys.size > 0 && this._extractVal(key) !== '') {
      return !this.mutableKeys.has(key);
    }
    return false;
  }

  render() {
    if (!this.root) return;
    this.destroy();
    if (this.parameters.length === 0) {
      this.root.innerHTML = `<div class="text-xs text-gray-400 italic py-2">No stage parameters assigned.</div>`;
      return;
    }

    this.root.innerHTML = `<div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5 text-xs">
      ${this.parameters
        .map((p) => {
          const key = p.param_key || p.paramKey;
          const label = p.name || key;
          const dt = String(p.data_type || p.dataType || ParameterDataType.TEXT).toUpperCase();
          const unit = p.unit || '';
          const req = Boolean(p.is_required || p.isRequired);
          const ro = this._isFieldReadOnly(p);
          const curVal = String(this._extractVal(key) ?? '');
          const lockBadge = ro
            ? `<span class="text-[9px] px-1.5 py-0.2 rounded bg-slate-100 text-slate-500 border border-slate-200 font-bold">🔒 Locked</span>`
            : (this.mutableKeys?.has(key) ? `<span class="text-[9px] px-1.5 py-0.2 rounded bg-amber-100 text-amber-800 border border-amber-200 font-bold">Mutable</span>` : '');

          let control = '';
          if (dt === ParameterDataType.NUMERIC) {
            control = `<input type="number" step="any" data-pf-key="${this.escapeHtml(key)}" value="${this.escapeHtml(curVal)}"
                              ${ro ? 'disabled' : ''} ${req ? 'required' : ''}
                              class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono disabled:bg-slate-100 disabled:text-gray-500">`;
          } else if (dt === ParameterDataType.BOOLEAN) {
            control = `<select data-pf-key="${this.escapeHtml(key)}" ${ro ? 'disabled' : ''} class="w-full px-3 py-2 border border-gray-300 rounded-lg bg-white disabled:bg-slate-100">
              <option value="">-- Select --</option>
              <option value="true" ${curVal.toLowerCase() === 'true' ? 'selected' : ''}>Yes / True</option>
              <option value="false" ${curVal.toLowerCase() === 'false' ? 'selected' : ''}>No / False</option>
            </select>`;
          } else if (dt === ParameterDataType.SELECT) {
            const opts = Array.isArray(p.options) ? p.options : [];
            control = `<select data-pf-key="${this.escapeHtml(key)}" ${ro ? 'disabled' : ''} class="w-full px-3 py-2 border border-gray-300 rounded-lg bg-white disabled:bg-slate-100">
              <option value="">-- Select --</option>
              ${opts.map((o) => `<option value="${this.escapeHtml(o)}" ${curVal === o ? 'selected' : ''}>${this.escapeHtml(o)}</option>`).join('')}
            </select>`;
          } else if (dt === ParameterDataType.RADIO) {
            const opts = Array.isArray(p.options) ? p.options : [];
            control = `<div class="flex flex-wrap gap-1.5" data-pf-radio-group="${this.escapeHtml(key)}">
              ${opts.map((o) => {
                const active = curVal === o;
                return `<label class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border cursor-pointer font-bold transition-colors ${active ? 'bg-teal-600 text-white border-teal-700 shadow-sm' : 'bg-white text-gray-700 border-gray-300 hover:border-teal-400'} ${ro ? 'opacity-60 pointer-events-none' : ''}">
                  <input type="radio" name="pf-radio-${this.escapeHtml(key)}" data-pf-key="${this.escapeHtml(key)}" value="${this.escapeHtml(o)}" ${active ? 'checked' : ''} ${ro ? 'disabled' : ''} class="sr-only">
                  <span>${active ? '☑' : '☐'}</span>
                  <span>${this.escapeHtml(o)}</span>
                </label>`;
              }).join('')}
            </div>`;
          } else if (dt === ParameterDataType.CHECKBOX) {
            const opts = Array.isArray(p.options) ? p.options : [];
            const selectedSet = new Set(CheckboxParameterType.toList(curVal));
            control = `<div class="flex flex-wrap gap-1.5" data-pf-checkbox-group="${this.escapeHtml(key)}">
              ${opts.map((o) => {
                const active = selectedSet.has(String(o));
                return `<label class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border cursor-pointer font-bold transition-colors ${active ? 'bg-indigo-600 text-white border-indigo-700 shadow-sm' : 'bg-white text-gray-700 border-gray-300 hover:border-indigo-400'} ${ro ? 'opacity-60 pointer-events-none' : ''}">
                  <input type="checkbox" data-pf-key="${this.escapeHtml(key)}" value="${this.escapeHtml(o)}" ${active ? 'checked' : ''} ${ro ? 'disabled' : ''} class="sr-only">
                  <span>${active ? '☑' : '☐'}</span>
                  <span>${this.escapeHtml(o)}</span>
                </label>`;
              }).join('')}
            </div>`;
          } else if (dt === ParameterDataType.PDF) {
            const pdf = ParameterFormView.parsePdfRef(curVal);
            control = `
              <div data-pf-pdf-box="${this.escapeHtml(key)}" class="space-y-1.5">
                <input type="hidden" data-pf-key="${this.escapeHtml(key)}" value="${this.escapeHtml(curVal)}">
                ${pdf ? `
                  <div class="flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg bg-rose-50 border border-rose-200">
                    <span class="truncate font-bold text-rose-900 text-[11px]">📄 ${this.escapeHtml(pdf.filename)}</span>
                    <div class="flex items-center gap-1 shrink-0">
                      <button type="button" data-pdf-view="${this.escapeHtml(pdf.id)}" data-pdf-name="${this.escapeHtml(pdf.filename)}" class="px-2 py-0.5 rounded bg-white border border-rose-200 text-rose-800 hover:bg-rose-100 text-[10px] font-bold">View</button>
                      <button type="button" data-pdf-dl="${this.escapeHtml(pdf.id)}" data-pdf-name="${this.escapeHtml(pdf.filename)}" class="px-2 py-0.5 rounded bg-white border border-rose-200 text-rose-800 hover:bg-rose-100 text-[10px] font-bold">⬇</button>
                      ${!ro ? `<button type="button" data-pdf-clear="${this.escapeHtml(key)}" class="px-1.5 py-0.5 rounded text-rose-600 hover:bg-rose-100 font-bold text-[10px]" title="Remove PDF">✕</button>` : ''}
                    </div>
                  </div>` : ''}
                ${!ro ? `
                  <label class="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-dashed border-rose-300 bg-white hover:bg-rose-50 cursor-pointer text-[11px] font-bold text-rose-700">
                    <span>${pdf ? 'Replace PDF' : '⬆ Upload PDF (max 25 MB)'}</span>
                    <input type="file" accept="application/pdf,.pdf" data-pf-pdf-input="${this.escapeHtml(key)}" class="hidden">
                  </label>` : ''}
              </div>`;
          } else {
            control = `<input type="text" data-pf-key="${this.escapeHtml(key)}" value="${this.escapeHtml(curVal)}"
                              ${ro ? 'disabled' : ''} ${req ? 'required' : ''}
                              class="w-full px-3 py-2 border border-gray-300 rounded-lg disabled:bg-slate-100 disabled:text-gray-500">`;
          }

          return `
            <div class="space-y-1 ${dt === ParameterDataType.RADIO || dt === ParameterDataType.CHECKBOX || dt === ParameterDataType.PDF ? 'sm:col-span-2' : ''}">
              <div class="flex items-center justify-between gap-2">
                <label class="font-bold text-gray-700 truncate">
                  ${this.escapeHtml(label)}${unit ? ` <span class="text-gray-400 font-mono font-normal">(${this.escapeHtml(unit)})</span>` : ''}${req ? ' <span class="text-rose-500">*</span>' : ''}
                </label>
                ${lockBadge}
              </div>
              ${control}
            </div>`;
        })
        .join('')}
    </div>`;

    // Bind RADIO tick-pill visual toggles
    this.root.querySelectorAll('[data-pf-radio-group] input[type="radio"]').forEach((rb) => {
      this.on(rb, 'change', () => {
        const key = rb.dataset.pfKey;
        this.values[key] = rb.value;
        this.render();
      });
    });

    // Bind CHECKBOX multi-select pill toggles
    this.root.querySelectorAll('[data-pf-checkbox-group] input[type="checkbox"]').forEach((cb) => {
      this.on(cb, 'change', () => {
        const key = cb.dataset.pfKey;
        const checked = [...this.root.querySelectorAll(`input[type="checkbox"][data-pf-key="${key}"]:checked`)].map((el) => el.value);
        this.values = { ...this.values, ...this.collectValues(), [key]: checked.join('|') };
        this.render();
      });
    });

    // Bind PDF view/download/clear/upload
    this.root.querySelectorAll('[data-pdf-view]').forEach((b) => {
      this.on(b, 'click', () => defaultFileManager.openParameterPdf(this.puId, b.dataset.pdfView, b.dataset.pdfName, false));
    });
    this.root.querySelectorAll('[data-pdf-dl]').forEach((b) => {
      this.on(b, 'click', () => defaultFileManager.openParameterPdf(this.puId, b.dataset.pdfDl, b.dataset.pdfName, true));
    });
    this.root.querySelectorAll('[data-pdf-clear]').forEach((b) => {
      this.on(b, 'click', () => {
        this.values = { ...this.values, ...this.collectValues(), [b.dataset.pdfClear]: '' };
        this.render();
      });
    });
    this.root.querySelectorAll('[data-pf-pdf-input]').forEach((inp) => {
      this.on(inp, 'change', async () => {
        const file = inp.files?.[0];
        const key = inp.dataset.pfPdfInput;
        if (!file) return;
        if (!file.name.toLowerCase().endsWith('.pdf')) {
          toast.show('Only PDF files are accepted.', 'error');
          inp.value = '';
          return;
        }
        if (file.size > 25 * 1024 * 1024) {
          toast.show('PDF exceeds 25 MB maximum size.', 'error');
          inp.value = '';
          return;
        }
        try {
          toast.show('Uploading PDF...', 'info');
          const res = await defaultFileManager.uploadParameterPdf(this.puId, this.stageKey, key, file, this.productId);
          const att = res.attachment || res.data || res;
          const ref = att.ref || `pdf:${att.id}:${att.filename}`;
          this.values = { ...this.values, ...this.collectValues(), [key]: ref };
          toast.show(`Attached ${att.filename}`, 'success');
          this.render();
        } catch (err) {
          toast.show(err.message, 'error');
        }
      });
    });
  }

  collectValues() {
    const out = {};
    if (!this.root) return out;
    this.parameters.forEach((p) => {
      const key = p.param_key || p.paramKey;
      const dt = String(p.data_type || p.dataType || ParameterDataType.TEXT).toUpperCase();
      if (dt === ParameterDataType.RADIO) {
        const checked = this.root.querySelector(`input[type="radio"][data-pf-key="${key}"]:checked`);
        out[key] = checked ? checked.value : '';
      } else if (dt === ParameterDataType.CHECKBOX) {
        const checked = [...this.root.querySelectorAll(`input[type="checkbox"][data-pf-key="${key}"]:checked`)].map((el) => el.value);
        out[key] = checked.join('|');
      } else {
        const el = this.root.querySelector(`[data-pf-key="${key}"]`);
        if (el) out[key] = el.value;
      }
    });
    return out;
  }

  validateRequired() {
    const vals = this.collectValues();
    const missing = [];
    this.parameters.forEach((p) => {
      const key = p.param_key || p.paramKey;
      if ((p.is_required || p.isRequired) && !String(vals[key] ?? '').trim()) {
        missing.push(p.name || key);
      }
    });
    return { valid: missing.length === 0, missing, values: vals };
  }
}
