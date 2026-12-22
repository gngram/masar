/**
 * ParameterCatalogView — Recorded Parameters tab with live search, CSV import,
 * emerald expandable accordion, color-coded badges for all 6 ParameterDataTypes, and Add/Edit modal.
 */
import { GuiComponent } from './GuiComponent.js';
import { ModalDialog } from './ModalDialog.js';
import { ParameterDataType } from '../core/enums.js';
import { ParameterTypeRegistry } from '../domain/Parameter.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { toast } from './ToastNotifier.js';

const TYPE_STYLES = {
  TEXT: 'bg-slate-100 text-slate-800 border-slate-200',
  NUMERIC: 'bg-blue-50 text-blue-800 border-blue-200',
  BOOLEAN: 'bg-purple-50 text-purple-800 border-purple-200',
  SELECT: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  RADIO: 'bg-teal-50 text-teal-800 border-teal-200',
  CHECKBOX: 'bg-indigo-50 text-indigo-800 border-indigo-200',
  PDF: 'bg-rose-50 text-rose-800 border-rose-200',
};

export class ParameterCatalogView extends GuiComponent {
  constructor(rootEl, { puId = '', parameters = [], csvModal = null, onChanged = null } = {}) {
    super(rootEl);
    this.puId = puId;
    this.parameters = Array.isArray(parameters) ? parameters : [];
    this.csvModal = csvModal;
    this.onChanged = onChanged;
    this.searchTerm = '';
    this.expanded = false;
    this.modal = new ModalDialog({ id: 'modal-parameter-def', maxWidth: 'max-w-md' });
  }

  setData({ puId, parameters }) {
    if (puId !== undefined) this.puId = puId;
    if (Array.isArray(parameters)) this.parameters = parameters;
    this.render();
  }

  _filter(list) {
    const q = this.searchTerm.trim().toLowerCase();
    if (!q) return list;
    return list.filter((p) => `${p.param_key} ${p.name} ${p.data_type} ${p.description || ''}`.toLowerCase().includes(q));
  }

  render() {
    if (!this.root) return;
    this.destroy();
    const filtered = this._filter(this.parameters);
    const showBody = this.expanded || this.searchTerm.trim().length > 0;

    const rowsHtml = filtered.length === 0
      ? `<tr><td colspan="6" class="p-6 text-center text-xs text-gray-400 italic">No parameters match.</td></tr>`
      : filtered
          .map((p) => {
            const dt = String(p.data_type || 'TEXT').toUpperCase();
            const badgeCls = TYPE_STYLES[dt] || TYPE_STYLES.TEXT;
            let extra = '';
            if ((dt === 'SELECT' || dt === 'RADIO' || dt === 'CHECKBOX') && Array.isArray(p.options) && p.options.length > 0) {
              extra = `<div class="flex flex-wrap gap-1 mt-1">
                ${p.options.map((opt) => `<span class="px-1.5 py-0.2 rounded bg-slate-100 text-slate-600 border border-slate-200 text-[9px] font-mono">${dt === 'RADIO' || dt === 'CHECKBOX' ? '☑ ' : ''}${this.escapeHtml(opt)}</span>`).join('')}
              </div>`;
            } else if (dt === 'PDF') {
              extra = `<div class="text-[9px] text-rose-700 font-semibold mt-0.5">📎 .pdf file upload (max 25 MB)</div>`;
            } else if (p.unit) {
              extra = `<div class="text-[9px] text-gray-500 font-mono mt-0.5">unit: ${this.escapeHtml(p.unit)}</div>`;
            }
            return `
              <tr class="hover:bg-emerald-50/40">
                <td class="px-4 py-2.5"><span class="px-2 py-0.5 rounded bg-indigo-50 text-indigo-800 border border-indigo-200 font-mono text-[11px] font-bold">${this.escapeHtml(p.param_key)}</span></td>
                <td class="px-4 py-2.5 font-bold text-gray-900 text-xs">${this.escapeHtml(p.name)}</td>
                <td class="px-4 py-2.5">
                  <span class="px-2 py-0.5 rounded-full border text-[10px] font-bold font-mono ${badgeCls}">${this.escapeHtml(dt)}</span>
                  ${extra}
                </td>
                <td class="px-4 py-2.5">
                  ${p.is_required
                    ? `<span class="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200 text-[10px] font-bold">🔒 Mandatory</span>`
                    : `<span class="px-2 py-0.5 rounded-full bg-gray-100 text-gray-600 text-[10px] font-semibold">Optional</span>`}
                </td>
                <td class="px-4 py-2.5 text-xs text-gray-500 max-w-xs truncate">${this.escapeHtml(p.description || '—')}</td>
                <td class="px-4 py-2.5 text-right whitespace-nowrap space-x-1">
                  <button type="button" data-p-edit="${this.escapeHtml(p.param_key)}" class="p-1.5 rounded hover:bg-indigo-50 text-indigo-700" title="Edit">✏️</button>
                  <button type="button" data-p-del="${this.escapeHtml(p.param_key)}" class="p-1.5 rounded hover:bg-rose-50 text-rose-600" title="Delete">🗑️</button>
                </td>
              </tr>`;
          })
          .join('');

    this.root.innerHTML = `
      <div class="space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 class="text-base font-extrabold text-gray-900">🏷️ Recorded Parameters</h2>
            <p class="text-xs text-gray-500">Define measurements, checklists, choices, and PDF attachments captured across Work Centers.</p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <input type="text" id="param-search-input" value="${this.escapeHtml(this.searchTerm)}"
                   placeholder="Search parameters..."
                   class="px-3 py-1.5 text-xs border border-gray-300 rounded-lg bg-white w-52">
            <button type="button" data-param-csv class="px-3 py-1.5 border border-emerald-200 bg-emerald-50 hover:bg-emerald-100 text-emerald-800 rounded-lg text-xs font-bold">📤 Upload CSV</button>
            <button type="button" data-param-add class="px-3.5 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-bold shadow-sm">+ Define Parameter</button>
          </div>
        </div>

        <div class="border border-emerald-200/90 rounded-2xl overflow-hidden bg-white shadow-sm">
          <button type="button" data-toggle-params class="w-full px-5 py-3.5 bg-gradient-to-r from-emerald-50/90 to-teal-50/70 flex items-center justify-between text-left">
            <div class="flex items-center gap-2.5">
              <span class="text-xs font-bold text-emerald-800">${showBody ? '▼' : '▶'}</span>
              <span class="text-sm font-extrabold text-emerald-950">📋 Defined Parameters</span>
              <span class="px-2 py-0.5 rounded-full bg-white border border-emerald-200 text-[10px] font-mono font-bold text-emerald-800">${filtered.length} parameters</span>
            </div>
            <span class="text-[10px] text-emerald-800/70 font-semibold">${showBody ? 'Click to collapse' : 'Click to expand'}</span>
          </button>
          ${showBody ? `
            <div class="overflow-x-auto border-t border-emerald-100">
              <table class="w-full text-left border-collapse">
                <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
                  <tr>
                    <th class="px-4 py-2.5">Parameter Key</th>
                    <th class="px-4 py-2.5">Display Name</th>
                    <th class="px-4 py-2.5">Data Type</th>
                    <th class="px-4 py-2.5">Requirement</th>
                    <th class="px-4 py-2.5">Description</th>
                    <th class="px-4 py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-gray-100">${rowsHtml}</tbody>
              </table>
            </div>` : ''}
        </div>
      </div>`;

    this.on(this.root.querySelector('#param-search-input'), 'input', (e) => {
      this.searchTerm = e.target.value;
      this.render();
      const inp = this.root.querySelector('#param-search-input');
      if (inp) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
    });
    this.on(this.root.querySelector('[data-toggle-params]'), 'click', () => {
      this.expanded = !this.expanded;
      this.render();
    });
    this.on(this.root.querySelector('[data-param-csv]'), 'click', () => {
      this.csvModal?.open({
        mode: 'parameters',
        puId: this.puId,
        onSuccess: async () => {
          this.expanded = true;
          if (typeof this.onChanged === 'function') await this.onChanged(true);
        },
      });
    });
    this.on(this.root.querySelector('[data-param-add]'), 'click', () => this.openEditModal(null));
    this.root.querySelectorAll('[data-p-edit]').forEach((b) => {
      this.on(b, 'click', () => {
        const param = this.parameters.find((p) => p.param_key === b.dataset.pEdit);
        if (param) this.openEditModal(param);
      });
    });
    this.root.querySelectorAll('[data-p-del]').forEach((b) => {
      this.on(b, 'click', async () => {
        const key = b.dataset.pDel;
        if (!window.confirm(`Delete parameter '${key}'?`)) return;
        try {
          await defaultServerClient.delete(`/settings/component-properties/${encodeURIComponent(key)}?pu_id=${encodeURIComponent(this.puId)}`);
          toast.show(`Deleted ${key}`, 'success');
          if (typeof this.onChanged === 'function') await this.onChanged(true);
        } catch (err) {
          toast.show(err.message, 'error');
        }
      });
    });
  }

  openEditModal(param) {
    const isNew = !param;
    const dt = String(param?.data_type || ParameterDataType.TEXT).toUpperCase();
    const optsText = Array.isArray(param?.options) ? param.options.join('\n') : '';

    this.modal.open(
      isNew ? '+ Define Parameter' : `✏️ Edit Parameter — ${param.param_key}`,
      `
        <div id="pdef-err" class="hidden mb-3 p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-xs font-semibold text-rose-700"></div>
        <form id="pdef-form" class="space-y-3.5 text-xs">
          <div>
            <label class="block font-bold text-gray-700 mb-1">Parameter Key * <span class="text-[10px] font-normal text-gray-400">(lowercase snake_case)</span></label>
            <input type="text" id="pdef-key" required maxlength="64" value="${this.escapeHtml(param?.param_key || '')}"
                   placeholder="e.g. insertion_loss_db"
                   class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono lowercase">
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Display Name *</label>
            <input type="text" id="pdef-name" required maxlength="128" value="${this.escapeHtml(param?.name || '')}"
                   class="w-full px-3 py-2 border border-gray-300 rounded-lg">
          </div>
          <div class="grid grid-cols-2 gap-3 items-end">
            <div>
              <label class="block font-bold text-gray-700 mb-1">Data Type</label>
              <select id="pdef-type" class="w-full px-3 py-2 border border-gray-300 rounded-lg bg-white">
                ${ParameterTypeRegistry.all().map((t) => `<option value="${t.typeKey}" ${dt === t.typeKey ? 'selected' : ''}>${this.escapeHtml(t.label)} (${t.typeKey})</option>`).join('')}
              </select>
            </div>
            <label class="flex items-center gap-2 p-2.5 rounded-lg bg-amber-50 border border-amber-200 cursor-pointer">
              <input type="checkbox" id="pdef-req" ${param?.is_required ? 'checked' : ''} class="rounded text-amber-600">
              <span class="font-bold text-amber-900">Mandatory?</span>
            </label>
          </div>
          <div id="pdef-options-wrap" class="${dt === 'SELECT' || dt === 'RADIO' || dt === 'CHECKBOX' ? '' : 'hidden'}">
            <label id="pdef-options-label" class="block font-bold text-gray-700 mb-1">${dt === 'CHECKBOX' ? 'Checkable Options (Multi-Select) *' : (dt === 'RADIO' ? 'Tickable Options *' : 'Dropdown Options *')}</label>
            <textarea id="pdef-options" rows="3" placeholder="One option per line or comma-separated..." class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono">${this.escapeHtml(optsText)}</textarea>
          </div>
          <div id="pdef-unit-wrap" class="${dt === 'PDF' ? 'hidden' : ''}">
            <label class="block font-bold text-gray-700 mb-1">Unit (Optional)</label>
            <input type="text" id="pdef-unit" maxlength="32" value="${this.escapeHtml(param?.unit || '')}" placeholder="e.g. dB, mm, V, °C" class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono">
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Description</label>
            <textarea id="pdef-desc" rows="2" class="w-full px-3 py-2 border border-gray-300 rounded-lg">${this.escapeHtml(param?.description || '')}</textarea>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" id="pdef-save" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-bold">${isNew ? 'Create Parameter' : 'Save Changes'}</button>
          </div>
        </form>`
    );

    const body = this.modal.body;
    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    const keyInp = document.getElementById('pdef-key');
    const typeSel = document.getElementById('pdef-type');
    const optWrap = document.getElementById('pdef-options-wrap');
    const optLbl = document.getElementById('pdef-options-label');
    const unitWrap = document.getElementById('pdef-unit-wrap');

    keyInp?.addEventListener('input', () => {
      keyInp.value = keyInp.value.toLowerCase().replace(/\s+/g, '_');
    });
    typeSel?.addEventListener('change', () => {
      const val = typeSel.value;
      const needsOpts = val === 'SELECT' || val === 'RADIO' || val === 'CHECKBOX';
      optWrap.classList.toggle('hidden', !needsOpts);
      optLbl.textContent = val === 'CHECKBOX' ? 'Checkable Options (Multi-Select) *' : (val === 'RADIO' ? 'Tickable Options *' : 'Dropdown Options *');
      unitWrap.classList.toggle('hidden', val === 'PDF');
    });

    document.getElementById('pdef-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const errEl = document.getElementById('pdef-err');
      errEl.classList.add('hidden');
      const selectedType = typeSel.value;
      const rawOpts = document.getElementById('pdef-options').value
        .split(/[\n,]/)
        .map((s) => s.trim())
        .filter(Boolean);
      if ((selectedType === 'SELECT' || selectedType === 'RADIO' || selectedType === 'CHECKBOX') && rawOpts.length === 0) {
        errEl.textContent = `Provide at least one option for ${selectedType} parameter.`;
        errEl.classList.remove('hidden');
        return;
      }
      const payload = {
        pu_id: this.puId,
        param_key: keyInp.value.trim().toLowerCase().replace(/\s+/g, '_'),
        name: document.getElementById('pdef-name').value.trim(),
        data_type: selectedType,
        is_required: document.getElementById('pdef-req').checked,
        unit: selectedType === 'PDF' ? '' : document.getElementById('pdef-unit').value.trim(),
        options: selectedType === 'SELECT' || selectedType === 'RADIO' || selectedType === 'CHECKBOX' ? rawOpts : [],
        description: document.getElementById('pdef-desc').value.trim(),
      };
      try {
        const keyChanged = !isNew && payload.param_key !== param.param_key;
        if (isNew) {
          await defaultServerClient.post(`/settings/component-properties?pu_id=${encodeURIComponent(this.puId)}`, payload);
        } else {
          await defaultServerClient.put(`/settings/component-properties/${encodeURIComponent(param.param_key)}?pu_id=${encodeURIComponent(this.puId)}`, payload);
        }
        toast.show(isNew ? `Created ${payload.param_key}` : `Updated ${payload.param_key}`, 'success');
        this.modal.close();
        if (typeof this.onChanged === 'function') await this.onChanged(keyChanged);
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      }
    });
  }
}
