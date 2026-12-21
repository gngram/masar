/**
 * FinishedRegistryPanel — Finished Components tab inside StagePage.
 * Features All / OK / Faulty filter bar, grouped collapsible UID rows for traceable components
 * (flat for untraced), dynamic custom_fields cols, Parameters Ledger trigger, and role-gated actions.
 */
import { GuiComponent } from './GuiComponent.js';
import { StateStore } from '../core/StateStore.js';
import { ParameterFormView } from './ParameterFormView.js';

export class FinishedRegistryPanel extends GuiComponent {
  constructor(rootEl, {
    products = [],
    customFields = [],
    canWork = false,
    allowsDropFaulty = false,
    onInspect = null,
    onEdit = null,
    onInfo = null,
    onRework = null,
    onFix = null,
    onDrop = null,
    onOpenBom = null,
    onOpenParamsLedger = null,
    onOpenTraceability = null,
  } = {}) {
    super(rootEl);
    this.products = Array.isArray(products) ? products : [];
    this.customFields = Array.isArray(customFields) ? customFields : [];
    this.canWork = Boolean(canWork);
    this.allowsDropFaulty = Boolean(allowsDropFaulty);
    this.filter = 'ALL';
    this.expandedGroups = new Set();
    this.onInspect = onInspect;
    this.onEdit = onEdit;
    this.onInfo = onInfo;
    this.onRework = onRework;
    this.onFix = onFix;
    this.onDrop = onDrop;
    this.onOpenBom = onOpenBom;
    this.onOpenParamsLedger = onOpenParamsLedger;
    this.onOpenTraceability = onOpenTraceability;
  }

  setData({ products, customFields, canWork, allowsDropFaulty }) {
    if (Array.isArray(products)) this.products = products;
    if (Array.isArray(customFields)) this.customFields = customFields;
    if (canWork !== undefined) this.canWork = Boolean(canWork);
    if (allowsDropFaulty !== undefined) this.allowsDropFaulty = Boolean(allowsDropFaulty);
    this.render();
  }

  _renderStatusBadge(p) {
    const faulty = StateStore.isProductFaulty(p);
    if (faulty) return `<span class="px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200 text-[10px] font-bold">❌ FAULTY</span>`;
    if (p.inspection_status === 'PENDING') return `<span class="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200 text-[10px] font-bold">⏳ PENDING</span>`;
    if (p.status === 'RESERVED') return `<span class="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px] font-bold">🔒 RESERVED${p.reserved_by_name ? ` (${this.escapeHtml(p.reserved_by_name)})` : ''}</span>`;
    return `<span class="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-bold">✅ ${this.escapeHtml(p.status || 'AVAILABLE')}</span>`;
  }

  _renderUnitActions(p) {
    const faulty = StateStore.isProductFaulty(p);
    if (faulty) {
      const fBtns = [
        `<button type="button" data-fr-info="${this.escapeHtml(p.id)}" class="px-2 py-1 rounded bg-slate-100 hover:bg-slate-200 text-slate-800 text-[10px] font-bold">ℹ️ Info</button>`,
      ];
      if (this.canWork) {
        fBtns.push(`<button type="button" data-fr-rework="${this.escapeHtml(p.id)}" class="px-2 py-1 rounded bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 text-[10px] font-bold">🔄 Rework</button>`);
        fBtns.push(`<button type="button" data-fr-drop="${this.escapeHtml(p.id)}" class="px-2 py-1 rounded bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 text-[10px] font-bold">🗑️ Drop</button>`);
      }
      return fBtns.join(' ');
    }
    const bomCount = (p.bom_components || []).length || p.bom_count || 0;
    const btns = [];
    if (this.canWork && p.inspection_status === 'PENDING') {
      btns.push(`<button type="button" data-fr-inspect="${this.escapeHtml(p.id)}" class="px-2 py-1 rounded bg-amber-500 hover:bg-amber-600 text-white text-[10px] font-bold">🔍 Inspect</button>`);
    }
    if (this.canWork) {
      btns.push(`<button type="button" data-fr-edit="${this.escapeHtml(p.id)}" class="px-2 py-1 rounded bg-slate-100 hover:bg-slate-200 text-slate-800 text-[10px] font-bold" title="Edit Properties">✏️</button>`);
    }
    btns.push(`<button type="button" data-fr-bom="${this.escapeHtml(p.id)}" class="px-2 py-1 rounded bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 text-[10px] font-bold">🧬 BoM (${bomCount})</button>`);
    return btns.join(' ');
  }

  _renderSingleRow(p, isChild = false) {
    const imm = p.immutable_fields || {};
    const pv = p.parameter_values || {};
    const pCount = Object.keys(pv).length;
    const retFrom = imm.returned_from_stage || '';
    const extraCols = this.customFields
      .map((cf) => {
        const key = typeof cf === 'string' ? cf : (cf.key || cf.name);
        return `<td class="px-3 py-2 text-[11px] text-gray-600">${this.escapeHtml(ParameterFormView.formatDisplayValue(pv[key] ?? imm[key]))}</td>`;
      })
      .join('');
    const qty = imm.quantity ?? imm.Quantity ?? '1';
    const loc = imm['Storage Location'] ?? imm.storage_location ?? '—';
    const mfg = imm.Manufacturer ?? imm.manufacturer ?? '—';

    return `
      <tr class="hover:bg-slate-50/70 border-b border-gray-100 text-xs ${isChild ? 'bg-white' : ''}">
        <td class="px-4 py-2.5 ${isChild ? 'pl-10' : ''}">
          ${isChild
            ? `<button type="button" data-fr-trace="${this.escapeHtml(p.id)}" class="font-mono text-[11px] font-bold text-indigo-800 hover:underline">🆔 ${this.escapeHtml(p.uid || p.serial_number)}</button>`
            : `<div class="font-bold text-gray-900">${this.escapeHtml(p.product_name)}</div>
               <div class="flex items-center gap-1.5 mt-0.5">
                 <span class="font-mono text-[10px] px-1.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-bold">${this.escapeHtml(p.product_code)}</span>
                 <span class="text-[9px] text-amber-700 font-bold">📦 Batch</span>
               </div>`}
        </td>
        <td class="px-3 py-2.5">${this._renderStatusBadge(p)}</td>
        <td class="px-3 py-2.5 text-[11px] text-gray-600 max-w-[180px]">
          ${p.defect_reason ? `<div class="text-rose-700 font-semibold truncate" title="${this.escapeHtml(p.defect_reason)}">${this.escapeHtml(p.defect_reason)}</div>` : '<span class="text-gray-300">—</span>'}
          ${retFrom ? `<span class="inline-block mt-0.5 px-1.5 py-0.2 rounded bg-rose-50 text-rose-800 border border-rose-200 text-[9px] font-bold">↩ Returned from ${this.escapeHtml(retFrom)}</span>` : ''}
        </td>
        <td class="px-3 py-2.5 font-mono font-bold text-gray-700">${this.escapeHtml(String(qty))}</td>
        <td class="px-3 py-2.5 text-[11px] text-gray-600">${this.escapeHtml(String(loc))}</td>
        <td class="px-3 py-2.5 text-[11px] text-gray-600">${this.escapeHtml(String(mfg))}</td>
        ${extraCols}
        <td class="px-3 py-2.5">
          <button type="button" data-fr-params="${this.escapeHtml(p.id)}" class="px-2 py-0.5 rounded bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-200 text-[10px] font-bold">
            📊 ${pCount} Params
          </button>
        </td>
        <td class="px-3 py-2.5 text-[10px] text-gray-500">
          <div class="font-semibold text-gray-700">${this.escapeHtml(p.created_by || '—')}</div>
          <div>${StateStore.formatDate(p.created_at)}</div>
        </td>
        <td class="px-3 py-2.5 text-right whitespace-nowrap">${this._renderUnitActions(p)}</td>
      </tr>`;
  }

  render() {
    if (!this.root) return;
    this.destroy();

    const okList = this.products.filter((p) => !StateStore.isProductFaulty(p));
    const faultyList = this.products.filter((p) => StateStore.isProductFaulty(p));
    const visible = this.filter === 'OK' ? okList : this.filter === 'FAULTY' ? faultyList : this.products;

    const untraced = visible.filter((p) => p.is_traceable === false);
    const tracedGroups = new Map();
    visible
      .filter((p) => p.is_traceable !== false)
      .forEach((p) => {
        const key = `${p.product_code}||T`;
        if (!tracedGroups.has(key)) tracedGroups.set(key, { key, code: p.product_code, name: p.product_name, items: [] });
        tracedGroups.get(key).items.push(p);
      });

    const extraHeaders = this.customFields
      .map((cf) => `<th class="px-3 py-2.5">${this.escapeHtml(typeof cf === 'string' ? cf : (cf.label || cf.name || cf.key))}</th>`)
      .join('');
    const colSpan = 9 + this.customFields.length;

    const rowsHtml = [];
    untraced.forEach((p) => rowsHtml.push(this._renderSingleRow(p, false)));
    tracedGroups.forEach((grp) => {
      const exp = this.expandedGroups.has(grp.key);
      const grpOk = grp.items.filter((x) => !StateStore.isProductFaulty(x)).length;
      const grpBad = grp.items.length - grpOk;
      rowsHtml.push(`
        <tr class="bg-slate-50/80 border-b border-gray-200 text-xs">
          <td class="px-4 py-2.5" colspan="2">
            <button type="button" data-fr-toggle="${this.escapeHtml(grp.key)}" class="flex items-center gap-2 text-left w-full">
              <span class="text-xs font-bold text-indigo-700 w-4">${exp ? '▾' : '▸'}</span>
              <div>
                <div class="font-extrabold text-gray-900">${this.escapeHtml(grp.name)}</div>
                <div class="flex items-center gap-1.5 mt-0.5">
                  <span class="font-mono text-[10px] px-1.5 rounded bg-indigo-50 text-indigo-800 border border-indigo-200 font-bold">${this.escapeHtml(grp.code)}</span>
                  <span class="text-[10px] text-emerald-700 font-bold">${grpOk} OK</span>
                  ${grpBad > 0 ? `<span class="text-[10px] text-rose-700 font-bold">· ${grpBad} Faulty</span>` : ''}
                </div>
              </div>
            </button>
          </td>
          <td class="px-3 py-2.5 text-[11px] text-gray-400">—</td>
          <td class="px-3 py-2.5 font-mono font-black text-indigo-900">${grp.items.length}</td>
          <td colspan="${colSpan - 4}" class="px-3 py-2.5 text-right">
            <button type="button" data-fr-toggle="${this.escapeHtml(grp.key)}" class="text-[11px] font-bold text-indigo-700 hover:underline">
              ${exp ? 'Hide Units' : `▸ Units (${grp.items.length})`}
            </button>
          </td>
        </tr>`);
      if (exp) grp.items.forEach((p) => rowsHtml.push(this._renderSingleRow(p, true)));
    });

    this.root.innerHTML = `
      <div class="space-y-3">
        <div class="flex flex-wrap items-center gap-2 text-xs">
          ${[
            ['ALL', `All Finished (${this.products.length})`, 'bg-slate-900 text-white'],
            ['OK', `✅ OK / Conforming (${okList.length})`, 'bg-emerald-600 text-white'],
            ['FAULTY', `❌ Faulty / Returned (${faultyList.length})`, 'bg-rose-600 text-white'],
          ].map(([k, lbl, activeCls]) => `
            <button type="button" data-fr-filter="${k}" class="px-3 py-1.5 rounded-lg font-bold border transition-colors ${this.filter === k ? `${activeCls} border-transparent shadow-sm` : 'bg-white text-gray-700 border-gray-300 hover:bg-gray-50'}">
              ${lbl}
            </button>`).join('')}
        </div>

        <div class="overflow-x-auto">
          <table class="w-full text-left border-collapse">
            <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
              <tr>
                <th class="px-4 py-2.5">Component Name &amp; Code</th>
                <th class="px-3 py-2.5">Status</th>
                <th class="px-3 py-2.5">Notes / Defect</th>
                <th class="px-3 py-2.5">Qty</th>
                <th class="px-3 py-2.5">Location</th>
                <th class="px-3 py-2.5">Manufacturer</th>
                ${extraHeaders}
                <th class="px-3 py-2.5">Parameters</th>
                <th class="px-3 py-2.5">Registered</th>
                <th class="px-3 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              ${rowsHtml.length > 0 ? rowsHtml.join('') : `<tr><td colspan="${colSpan}" class="p-8 text-center text-xs text-gray-400 italic">No finished components match this filter.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>`;

    this.root.querySelectorAll('[data-fr-filter]').forEach((b) => this.on(b, 'click', () => {
      this.filter = b.dataset.frFilter;
      this.render();
    }));
    this.root.querySelectorAll('[data-fr-toggle]').forEach((b) => this.on(b, 'click', () => {
      const k = b.dataset.frToggle;
      if (this.expandedGroups.has(k)) this.expandedGroups.delete(k);
      else this.expandedGroups.add(k);
      this.render();
    }));
    const bindById = (attr, fn) => {
      this.root.querySelectorAll(`[${attr}]`).forEach((b) => this.on(b, 'click', () => {
        const p = this.products.find((x) => String(x.id) === b.getAttribute(attr));
        if (p && typeof fn === 'function') fn(p);
      }));
    };
    bindById('data-fr-inspect', this.onInspect);
    bindById('data-fr-edit', this.onEdit);
    bindById('data-fr-info', this.onInfo);
    bindById('data-fr-rework', this.onRework);
    bindById('data-fr-fix', this.onFix);
    bindById('data-fr-drop', this.onDrop);
    bindById('data-fr-bom', this.onOpenBom);
    bindById('data-fr-params', this.onOpenParamsLedger);
    bindById('data-fr-trace', this.onOpenTraceability);
  }
}
