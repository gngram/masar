/**
 * WorkUnitEditorView — full-page inline customization editor for Divisions and Work Centers.
 * Zero hardcoded stage keys (`RECEIVE`/`BUILD`/`INVENTORY`). 100% generic across PUs.
 */
import { GuiComponent } from './GuiComponent.js';
import { MultiSelectDropdown } from './MultiSelectDropdown.js';
import { WidgetConfigDeckView } from './WidgetConfigDeckView.js';
import { StageRole, WorkUnitCategory } from '../core/enums.js';
import { WorkCenterFactory } from '../domain/WorkCenters.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { defaultFileManager } from '../core/FileManager.js';
import { toast } from './ToastNotifier.js';

export class WorkUnitEditorView extends GuiComponent {
  constructor(rootEl, {
    puId = '',
    unit = null,
    allUnits = [],
    bomComponents = [],
    parameters = [],
    parentDivision = null,
    onSaved = null,
    onDeleted = null,
    onCancel = null,
    onNavigateRoot = null,
    onNavigateParent = null,
    onEditChild = null,
    onAddChild = null,
    onReorderChild = null,
  } = {}) {
    super(rootEl);
    this.puId = puId;
    this.unit = unit; // null when creating new
    this.isNew = !unit || !unit.id;
    this.allUnits = Array.isArray(allUnits) ? allUnits : [];
    this.bomComponents = Array.isArray(bomComponents) ? bomComponents : [];
    this.parameters = Array.isArray(parameters) ? parameters : [];
    this.parentDivision = parentDivision;
    this.onSaved = onSaved;
    this.onDeleted = onDeleted;
    this.onCancel = onCancel;
    this.onNavigateRoot = onNavigateRoot;
    this.onNavigateParent = onNavigateParent;
    this.onEditChild = onEditChild;
    this.onAddChild = onAddChild;
    this.onReorderChild = onReorderChild;

    // Editable draft state
    const isDiv = this.unit
      ? (String(this.unit.unit_category || '').toUpperCase() === WorkUnitCategory.DIVISION || this.unit.is_division === true)
      : false;
    this.draft = {
      stage_key: this.unit?.stage_key || '',
      name: this.unit?.name || '',
      unit_category: isDiv ? WorkUnitCategory.DIVISION : WorkUnitCategory.WORK_CENTER,
      sequence_num: this.unit?.sequence_num || (this.allUnits.length + 1),
      parent_stage_key: this.unit?.parent_stage_key || (parentDivision?.stage_key || ''),
      stage_role: this.unit?.stage_role || StageRole.GENERAL,
      allow_drop_faulty: this.unit?.allow_drop_faulty === true,
      description: this.unit?.description || '',
      source_stages: [...(this.unit?.source_stages || [])].map((k) => String(k).toUpperCase()),
      bom_inputs: JSON.parse(JSON.stringify(this.unit?.bom_inputs || [])),
      output_items: JSON.parse(JSON.stringify(this.unit?.output_items || [])),
      assigned_parameters: [...(this.unit?.assigned_parameters || [])],
      mutable_parameters: [...(this.unit?.mutable_parameters || [])],
      enabled_widgets: JSON.parse(JSON.stringify(this.unit?.enabled_widgets || {})),
    };
    this.srcFilter = '';
    this.bomInputFilters = new Map();
    this.outputDropdown = null;
    this.widgetConfig = null;
    this._resolvedParentDivision = null;
    this._initialSnapshot = this._serializeDraft();
  }

  _serializeDraft() {
    return JSON.stringify(this.draft);
  }

  isDirty() {
    this._syncFormInputsToDraft();
    return this._serializeDraft() !== this._initialSnapshot;
  }

  destroy() {
    if (this.outputDropdown) {
      this.outputDropdown.destroy();
      this.outputDropdown = null;
    }
    if (this.widgetConfig) {
      this.widgetConfig.destroy();
      this.widgetConfig = null;
    }
    super.destroy();
  }

  _isDivision() {
    return this.draft.unit_category === WorkUnitCategory.DIVISION;
  }

  _getDivisions() {
    return this.allUnits.filter(
      (u) =>
        (String(u.unit_category || '').toUpperCase() === WorkUnitCategory.DIVISION || u.is_division === true) &&
        (!this.unit?.id || String(u.id) !== String(this.unit.id))
    );
  }

  _getWorkCentersExcludingSelf() {
    const myKey = String(this.draft.stage_key || '').toUpperCase();
    return this.allUnits.filter((u) => {
      const isDiv = String(u.unit_category || '').toUpperCase() === WorkUnitCategory.DIVISION || u.is_division === true;
      if (isDiv) return false;
      if (this.unit?.id && String(u.id) === String(this.unit.id)) return false;
      if (myKey && String(u.stage_key || '').toUpperCase() === myKey) return false;
      return true;
    });
  }

  _getChildren() {
    if (!this.unit?.stage_key) return [];
    const myKey = String(this.unit.stage_key).toUpperCase();
    return this.allUnits
      .filter((u) => String(u.parent_stage_key || '').toUpperCase() === myKey)
      .sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));
  }

  _syncFormInputsToDraft() {
    const r = this.root;
    if (!r) return;
    const keyInp = r.querySelector('#wue-stage-key');
    if (keyInp && !keyInp.disabled) this.draft.stage_key = keyInp.value.trim().toUpperCase();
    const nameInp = r.querySelector('#wue-name');
    if (nameInp) this.draft.name = nameInp.value.trim();
    const seqInp = r.querySelector('#wue-seq');
    if (seqInp) this.draft.sequence_num = Number(seqInp.value) || 1;
    const descInp = r.querySelector('#wue-desc');
    if (descInp) this.draft.description = descInp.value;
    const parentSel = r.querySelector('#wue-parent');
    if (parentSel && !this._isDivision()) this.draft.parent_stage_key = parentSel.value;
    const roleSel = r.querySelector('#wue-role');
    if (roleSel && !this._isDivision()) this.draft.stage_role = roleSel.value;
    const dropCb = r.querySelector('#wue-allow-drop');
    if (dropCb && !this._isDivision()) this.draft.allow_drop_faulty = dropCb.checked;
    if (this.widgetConfig && !this._isDivision()) {
      this.draft.enabled_widgets = this.widgetConfig.collectConfig(this.draft.stage_key);
    }
  }

  _producibleFor(srcUnit) {
    if (Array.isArray(srcUnit.producible_components) && srcUnit.producible_components.length > 0) {
      return srcUnit.producible_components;
    }
    const out = (srcUnit.output_items || []).map((o) => ({
      item_code: o.item_code || o.component_id,
      name: o.name || o.component_name || o.item_code,
      unit: o.unit || 'PCS',
      is_traceable: o.is_traceable !== false,
    }));
    if (out.length > 0) return out;
    if (srcUnit.output_product_code) {
      return [{ item_code: srcUnit.output_product_code, name: srcUnit.output_product_name || srcUnit.output_product_code, unit: 'PCS', is_traceable: true }];
    }
    return this.bomComponents.map((b) => ({
      item_code: b.component_id,
      name: b.component_name,
      unit: b.unit || 'PCS',
      is_traceable: b.is_traceable !== false,
    }));
  }

  _renderSourceInputsSection() {
    if (this.unit?.is_first_work_center) {
      const sKey = 'MASTER_BOM';
      const filterVal = (this.bomInputFilters.get(sKey) || '').toLowerCase();
      const allBom = this.bomComponents || [];
      const visibleBom = filterVal
        ? allBom.filter((b) => `${b.component_id} ${b.component_name} ${b.category || ''}`.toLowerCase().includes(filterVal))
        : allBom;
      const chosenCount = allBom.filter((b) =>
        this.draft.bom_inputs.some(
          (bi) => String(bi.item_code || bi.component_id || '').toUpperCase() === String(b.component_id).toUpperCase()
        )
      ).length;

      const rowsHtml = visibleBom.length === 0
        ? `<div class="p-3 text-[11px] text-gray-400 italic">No matching Master BoM components.</div>`
        : visibleBom
            .map((b) => {
              const codeU = String(b.component_id).toUpperCase();
              const existing = this.draft.bom_inputs.find(
                (bi) => String(bi.item_code || bi.component_id || '').toUpperCase() === codeU
              );
              const checked = Boolean(existing);
              const qtyVal = existing?.quantity ?? 1;
              return `
                <div class="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg hover:bg-slate-50 text-xs">
                  <label class="flex items-center gap-2 min-w-0 flex-1 cursor-pointer">
                    <input type="checkbox" data-bom-in-src="${sKey}" data-bom-in-code="${this.escapeHtml(b.component_id)}"
                           data-bom-in-name="${this.escapeHtml(b.component_name)}" data-bom-in-unit="${this.escapeHtml(b.unit || 'PCS')}"
                           ${checked ? 'checked' : ''} class="rounded text-emerald-600">
                    <span class="font-mono text-[10px] font-bold text-slate-600 shrink-0">${this.escapeHtml(b.component_id)}</span>
                    <span class="font-semibold text-gray-900 truncate">${this.escapeHtml(b.component_name)}</span>
                    <span class="text-[9px] px-1.5 py-0.2 rounded-full border shrink-0 ${b.is_traceable !== false ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-amber-50 text-amber-800 border-amber-200'}">
                      ${b.is_traceable !== false ? '🔒 Traceable' : '📦 Batch'}
                    </span>
                  </label>
                  ${checked ? `
                    <div class="flex items-center gap-1 shrink-0">
                      <span class="text-[10px] text-gray-400 font-bold">Qty</span>
                      <input type="number" min="0.01" step="any" value="${qtyVal}"
                             data-bom-qty-src="${sKey}" data-bom-qty-code="${this.escapeHtml(b.component_id)}"
                             class="w-16 px-2 py-0.5 text-xs font-mono border border-gray-300 rounded text-right">
                      <span class="text-[10px] text-gray-400">${this.escapeHtml(b.unit || 'pcs')}</span>
                    </div>` : ''}
                </div>`;
            })
            .join('');

      return `
        <div class="bg-white border border-gray-200 rounded-xl p-5 shadow-sm space-y-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 class="text-sm font-extrabold text-gray-900">🔗 Master BoM Input Components (First Work Center)</h3>
              <p class="text-[11px] text-gray-500 mt-0.5">Select which Master BoM components are accepted at this first Work Center (leave empty to allow all procured Master BoM components).</p>
            </div>
            <span class="px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-bold font-mono">${chosenCount}/${allBom.length} Selected</span>
          </div>

          <div class="border border-emerald-200 rounded-xl overflow-hidden bg-white">
            <div class="px-3.5 py-2 bg-emerald-50/70 border-b border-emerald-100 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div class="font-bold text-emerald-950">Source: <span class="font-mono">MASTER_BOM</span> Master Bill of Materials</div>
              <div class="flex items-center gap-2 text-[10px]">
                <button type="button" data-src-select-all="${sKey}" class="font-bold text-emerald-700 hover:underline">Select All</button>
                <button type="button" data-src-clear="${sKey}" class="font-bold text-gray-500 hover:underline">Clear</button>
              </div>
            </div>
            <div class="p-2 border-b border-gray-100">
              <input type="text" data-bom-in-filter="${sKey}" value="${this.escapeHtml(this.bomInputFilters.get(sKey) || '')}"
                     placeholder="Filter Master BoM components by name, code, or category..."
                     class="w-full px-2.5 py-1 text-xs border border-gray-200 rounded-lg">
            </div>
            <div class="max-h-60 overflow-y-auto p-1.5 space-y-0.5">${rowsHtml}</div>
          </div>
        </div>`;
    }

    const candidates = this._getWorkCentersExcludingSelf();
    const sq = this.srcFilter.trim().toLowerCase();
    const filteredCandidates = sq
      ? candidates.filter((c) => `${c.stage_key} ${c.name}`.toLowerCase().includes(sq))
      : candidates;

    const srcChecklistHtml = filteredCandidates.length === 0
      ? `<div class="p-3 text-xs text-gray-400 italic text-center">No matching source Work Centers.</div>`
      : filteredCandidates
          .map((c) => {
            const keyU = c.stage_key.toUpperCase();
            const checked = this.draft.source_stages.includes(keyU);
            return `
              <label class="flex items-center justify-between gap-2 px-3 py-2 rounded-lg hover:bg-indigo-50/60 cursor-pointer text-xs">
                <div class="flex items-center gap-2 min-w-0">
                  <input type="checkbox" data-src-stage="${this.escapeHtml(keyU)}" ${checked ? 'checked' : ''} class="rounded text-indigo-600">
                  <span class="font-mono text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 shrink-0">${this.escapeHtml(c.stage_key)}</span>
                  <span class="font-semibold text-gray-900 truncate">${this.escapeHtml(c.name)}</span>
                </div>
                <span class="text-[10px] text-gray-400 shrink-0">${c.parent_stage_key ? `in ${this.escapeHtml(c.parent_stage_key)}` : 'Top-Level'}</span>
              </label>`;
          })
          .join('');

    const selectedSources = this.draft.source_stages
      .map((k) => candidates.find((c) => c.stage_key.toUpperCase() === k))
      .filter(Boolean);

    const perSourceHtml = selectedSources
      .map((src) => {
        const sKey = src.stage_key.toUpperCase();
        const producible = this._producibleFor(src);
        const filterVal = (this.bomInputFilters.get(sKey) || '').toLowerCase();
        const visibleProd = filterVal
          ? producible.filter((p) => `${p.item_code} ${p.name}`.toLowerCase().includes(filterVal))
          : producible;
        const chosenCount = producible.filter((p) =>
          this.draft.bom_inputs.some(
            (b) => String(b.source_stage_key || '').toUpperCase() === sKey &&
              String(b.item_code || b.component_id || '').toUpperCase() === String(p.item_code).toUpperCase()
          )
        ).length;

        const rowsHtml = visibleProd.length === 0
          ? `<div class="p-3 text-[11px] text-gray-400 italic">No matching producible components.</div>`
          : visibleProd
              .map((p) => {
                const codeU = String(p.item_code).toUpperCase();
                const existing = this.draft.bom_inputs.find(
                  (b) => String(b.source_stage_key || '').toUpperCase() === sKey &&
                    String(b.item_code || b.component_id || '').toUpperCase() === codeU
                );
                const checked = Boolean(existing);
                const qtyVal = existing?.quantity ?? 1;
                return `
                  <div class="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg hover:bg-slate-50 text-xs">
                    <label class="flex items-center gap-2 min-w-0 flex-1 cursor-pointer">
                      <input type="checkbox" data-bom-in-src="${this.escapeHtml(sKey)}" data-bom-in-code="${this.escapeHtml(p.item_code)}"
                             data-bom-in-name="${this.escapeHtml(p.name)}" data-bom-in-unit="${this.escapeHtml(p.unit || 'PCS')}"
                             ${checked ? 'checked' : ''} class="rounded text-indigo-600">
                      <span class="font-mono text-[10px] font-bold text-slate-600 shrink-0">${this.escapeHtml(p.item_code)}</span>
                      <span class="font-semibold text-gray-900 truncate">${this.escapeHtml(p.name)}</span>
                      <span class="text-[9px] px-1.5 py-0.2 rounded-full border shrink-0 ${p.is_traceable !== false ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-amber-50 text-amber-800 border-amber-200'}">
                        ${p.is_traceable !== false ? '🔒 Traceable' : '📦 Batch'}
                      </span>
                    </label>
                    ${checked ? `
                      <div class="flex items-center gap-1 shrink-0">
                        <span class="text-[10px] text-gray-400 font-bold">Qty</span>
                        <input type="number" min="0.01" step="any" value="${qtyVal}"
                               data-bom-qty-src="${this.escapeHtml(sKey)}" data-bom-qty-code="${this.escapeHtml(p.item_code)}"
                               class="w-16 px-2 py-0.5 text-xs font-mono border border-gray-300 rounded text-right">
                        <span class="text-[10px] text-gray-400">${this.escapeHtml(p.unit || 'pcs')}</span>
                      </div>` : ''}
                  </div>`;
              })
              .join('');

        return `
          <div class="border border-indigo-200 rounded-xl overflow-hidden bg-white">
            <div class="px-3.5 py-2 bg-indigo-50/70 border-b border-indigo-100 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div class="font-bold text-indigo-950">From: <span class="font-mono">${this.escapeHtml(sKey)}</span> ${this.escapeHtml(src.name)}</div>
              <div class="flex items-center gap-2 text-[10px]">
                <span class="px-2 py-0.5 rounded-full bg-white border border-indigo-200 font-mono font-bold text-indigo-700">${chosenCount}/${producible.length} selected</span>
                <button type="button" data-src-select-all="${this.escapeHtml(sKey)}" class="font-bold text-indigo-700 hover:underline">Select All</button>
                <button type="button" data-src-clear="${this.escapeHtml(sKey)}" class="font-bold text-gray-500 hover:underline">Clear</button>
              </div>
            </div>
            ${producible.length > 5 ? `
              <div class="p-2 border-b border-gray-100">
                <input type="text" data-bom-in-filter="${this.escapeHtml(sKey)}" value="${this.escapeHtml(this.bomInputFilters.get(sKey) || '')}"
                       placeholder="Filter components from ${this.escapeHtml(sKey)}..."
                       class="w-full px-2.5 py-1 text-xs border border-gray-200 rounded-lg">
              </div>` : ''}
            <div class="max-h-52 overflow-y-auto p-1.5 space-y-0.5">${rowsHtml}</div>
          </div>`;
      })
      .join('');

    return `
      <div class="bg-white border border-gray-200 rounded-xl p-5 shadow-sm space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-sm font-extrabold text-gray-900">🔗 Input Source Work Centers &amp; Consumed BoM Inputs</h3>
            <p class="text-[11px] text-gray-500 mt-0.5">Select upstream source Work Centers, then specify required input components &amp; quantities.</p>
          </div>
          <span class="px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200 text-[10px] font-bold font-mono">${selectedSources.length} Source(s) Selected</span>
        </div>

        <div class="space-y-2">
          <div class="text-[11px] font-bold uppercase tracking-wider text-gray-500">Step 1 — Source Work Centers</div>
          <input type="text" id="wue-src-filter" value="${this.escapeHtml(this.srcFilter)}" placeholder="Filter available source units by name or key..." class="w-full px-3 py-1.5 text-xs border border-gray-300 rounded-lg">
          <div class="max-h-52 overflow-y-auto border border-gray-200 rounded-xl p-1.5 bg-slate-50/50 space-y-0.5">${srcChecklistHtml}</div>
        </div>

        <div class="space-y-2 pt-2 border-t border-gray-100">
          <div class="flex items-center justify-between">
            <span class="text-[11px] font-bold uppercase tracking-wider text-gray-500">Step 2 — Input BoM &amp; Required Quantities</span>
            <span class="text-[10px] font-mono font-bold text-indigo-700">${this.draft.bom_inputs.length} Inputs Selected</span>
          </div>
          ${selectedSources.length === 0
            ? `<div class="p-4 text-xs text-gray-400 italic text-center bg-slate-50 rounded-xl border border-dashed border-gray-200">Select one or more source Work Centers above to configure consumed inputs.</div>`
            : `<div class="space-y-3">${perSourceHtml}</div>`}
        </div>
      </div>`;
  }

  _renderOutputsSection() {
    const rowsHtml = this.draft.output_items.length === 0
      ? `<tr><td colspan="4" class="p-4 text-center text-xs text-gray-400 italic">No explicit outputs defined (pass-through Work Center).</td></tr>`
      : this.draft.output_items
          .map((o, idx) => `
            <tr class="hover:bg-purple-50/40">
              <td class="px-3 py-2 font-mono text-[11px] font-bold text-purple-800">${this.escapeHtml(o.item_code)}</td>
              <td class="px-3 py-2 font-semibold text-gray-900 text-xs">${this.escapeHtml(o.name)}</td>
              <td class="px-3 py-2 font-mono text-[11px] text-gray-500">${this.escapeHtml(o.unit || 'PCS')}</td>
              <td class="px-3 py-2 text-right">
                <button type="button" data-rm-out-idx="${idx}" class="text-xs font-bold text-rose-600 hover:text-rose-800 px-2 py-0.5 rounded hover:bg-rose-50">✕ Remove</button>
              </td>
            </tr>`)
          .join('');

    return `
      <div class="bg-white border border-gray-200 rounded-xl p-5 shadow-sm space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-sm font-extrabold text-gray-900">📤 Yielded Output Products</h3>
            <p class="text-[11px] text-gray-500 mt-0.5">Define sub-assemblies or finished products produced by this Work Center.</p>
          </div>
          <span class="px-2.5 py-0.5 rounded-full bg-purple-50 text-purple-800 border border-purple-200 text-[10px] font-bold font-mono">${this.draft.output_items.length} Output(s) Defined</span>
        </div>
        <div id="wue-output-picker" class="p-3 rounded-xl bg-purple-50/50 border border-purple-100"></div>
        <div class="border border-gray-200 rounded-xl overflow-hidden">
          <table class="w-full text-left border-collapse">
            <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
              <tr>
                <th class="px-3 py-2">Item Code</th>
                <th class="px-3 py-2">Product Name</th>
                <th class="px-3 py-2">Unit</th>
                <th class="px-3 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-gray-100">${rowsHtml}</tbody>
          </table>
        </div>
      </div>`;
  }

  _renderParamsSection() {
    const assignedSet = new Set(this.draft.assigned_parameters);
    const mutableSet = new Set(this.draft.mutable_parameters);
    const cardsHtml = this.parameters.length === 0
      ? `<div class="col-span-full p-4 text-xs text-gray-400 italic text-center bg-slate-50 rounded-xl border border-dashed border-gray-200">No parameters defined yet. Create parameters in the Recorded Parameters tab.</div>`
      : this.parameters
          .map((p) => {
            const k = p.param_key;
            const isAssigned = assignedSet.has(k);
            const isMutable = mutableSet.has(k);
            return `
              <div class="p-3 rounded-xl border ${isAssigned ? 'bg-emerald-50/60 border-emerald-300' : 'bg-white border-gray-200'} flex items-start justify-between gap-2 text-xs">
                <label class="flex items-start gap-2 min-w-0 cursor-pointer">
                  <input type="checkbox" data-param-assign="${this.escapeHtml(k)}" ${isAssigned ? 'checked' : ''} class="mt-0.5 rounded text-emerald-600">
                  <div class="min-w-0">
                    <div class="font-bold text-gray-900 truncate">${this.escapeHtml(p.name)}</div>
                    <div class="font-mono text-[10px] text-gray-500 truncate">${this.escapeHtml(k)}</div>
                  </div>
                </label>
                <label class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border cursor-pointer shrink-0 ${isMutable ? 'bg-amber-100 border-amber-300 text-amber-900' : 'bg-slate-50 border-gray-200 text-gray-500'}" title="Allow editing after initial recording">
                  <input type="checkbox" data-param-mutable="${this.escapeHtml(k)}" ${isMutable ? 'checked' : ''} class="rounded text-amber-600">
                  <span class="text-[9px] font-bold uppercase">Mutable</span>
                </label>
              </div>`;
          })
          .join('');

    return `
      <div class="bg-white border border-gray-200 rounded-xl p-5 shadow-sm space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-sm font-extrabold text-gray-900">🏷️ Tracked Stage Parameters</h3>
            <p class="text-[11px] text-gray-500 mt-0.5">Assign parameters captured at this Work Center and toggle whether they are mutable.</p>
          </div>
          <span class="px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 text-[10px] font-bold font-mono">${assignedSet.size} Selected</span>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">${cardsHtml}</div>
      </div>`;
  }

  _renderDivisionChildrenSection() {
    const children = this._getChildren();
    const rowsHtml = children.length === 0
      ? `<div class="p-6 text-center text-xs text-amber-800/70 italic">No Work Centers inside this Division yet. Click "➕ Add Work Center" to create one.</div>`
      : children
          .map((c, idx) => {
            const srcCount = (c.source_stages || []).length;
            const outCount = (c.output_items || []).length;
            const pCount = (c.assigned_parameters || []).length;
            return `
              <div class="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl bg-white border border-amber-200 hover:border-amber-400">
                <div class="flex items-center gap-3 min-w-0">
                  <div class="flex flex-col gap-0.5">
                    <button type="button" data-child-reorder="${this.escapeHtml(c.id)}" data-child-dir="up" ${idx === 0 ? 'disabled' : ''} class="w-5 h-5 rounded border border-gray-200 bg-slate-50 hover:bg-amber-50 text-[9px] disabled:opacity-30">▲</button>
                    <button type="button" data-child-reorder="${this.escapeHtml(c.id)}" data-child-dir="down" ${idx === children.length - 1 ? 'disabled' : ''} class="w-5 h-5 rounded border border-gray-200 bg-slate-50 hover:bg-amber-50 text-[9px] disabled:opacity-30">▼</button>
                  </div>
                  <span class="w-7 h-7 rounded-full bg-gradient-to-br from-indigo-600 to-teal-600 text-white text-xs font-black flex items-center justify-center shrink-0">${c.sequence_num || idx + 1}</span>
                  <div class="min-w-0">
                    <div class="flex items-center gap-2 flex-wrap">
                      <span class="text-sm font-extrabold text-gray-900 truncate">${this.escapeHtml(c.name)}</span>
                      <span class="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 font-bold">${this.escapeHtml(c.stage_key)}</span>
                    </div>
                    <div class="text-[11px] text-gray-500 mt-0.5">
                      🔗 ${c.is_first_work_center ? 'Master BoM' : `${srcCount} source(s)`} • 📤 ${outCount} output(s) • 🏷️ ${pCount} parameter(s)
                    </div>
                  </div>
                </div>
                <button type="button" data-edit-child="${this.escapeHtml(c.id)}" class="px-3 py-1.5 rounded-lg bg-amber-50 hover:bg-amber-100 text-amber-900 border border-amber-300 text-xs font-bold shrink-0">
                  Edit Work Center →
                </button>
              </div>`;
          })
          .join('');

    return `
      <div class="p-4 rounded-xl bg-amber-50 border-2 border-amber-300 text-xs text-amber-950">
        <strong>🏛️ Division Container:</strong> Divisions coordinate child Work Centers and cannot directly hold inputs, outputs, parameters, or operational widgets.
      </div>
      <div id="group-members-section" class="bg-amber-50/40 border-2 border-amber-200 rounded-xl p-5 space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-sm font-extrabold text-amber-950">⚙️ Work Centers in this Division (${children.length})</h3>
            <p class="text-[11px] text-amber-800/80">Order and configure each operational Work Center below.</p>
          </div>
          ${!this.isNew ? `<button type="button" data-action="add-child" class="px-3.5 py-2 bg-amber-600 hover:bg-amber-700 text-white rounded-lg text-xs font-bold shadow-sm">➕ Add Work Center</button>` : `<span class="text-[11px] italic text-amber-700">Save this Division first to add child Work Centers.</span>`}
        </div>
        <div class="space-y-2.5">${rowsHtml}</div>
      </div>`;
  }

  render() {
    if (!this.root) return;
    this.destroy();
    const isDiv = this._isDivision();
    const divisions = this._getDivisions();
    const parentKeyUpper = String(this.draft.parent_stage_key || '').toUpperCase();
    const parentDivObj =
      this.parentDivision ||
      divisions.find((d) => String(d.stage_key || '').toUpperCase() === parentKeyUpper) ||
      null;
    this._resolvedParentDivision = parentDivObj;
    const parentName = parentDivObj?.name || '';

    const breadcrumbHtml = `
      <div class="flex flex-wrap items-center gap-1.5 text-xs text-gray-500">
        <button type="button" data-action="nav-root" class="hover:text-indigo-700 font-bold">← Divisions &amp; Work Centers</button>
        ${parentName && !isDiv ? `<span>/</span><button type="button" data-action="nav-parent" class="hover:text-amber-700 hover:underline font-bold text-amber-800">${this.escapeHtml(parentName)}</button>` : ''}
        <span>/</span>
        <span class="font-extrabold text-gray-900">${this.isNew ? 'New Unit' : this.escapeHtml(this.draft.name || this.draft.stage_key)}</span>
      </div>`;

    const badgeText = isDiv
      ? '🏛️ Division'
      : parentName
        ? `⚙️ Work Center in ${parentName}`
        : '⚙️ Work Center';

    this.root.innerHTML = `
      <div class="space-y-5">
        ${breadcrumbHtml}

        <div id="wue-error" class="hidden p-3 bg-rose-50 border border-rose-200 rounded-xl text-xs font-bold text-rose-700"></div>

        <!-- Card A: Identity & Classification -->
        <div class="bg-white border border-gray-200 rounded-xl p-5 shadow-sm space-y-4 text-xs">
          <div class="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-gray-100">
            <div class="flex items-center gap-2.5">
              <span class="text-xl">${isDiv ? '🏛️' : '⚙️'}</span>
              <div>
                <h2 class="text-sm font-extrabold text-gray-900">Identity &amp; Classification</h2>
                <p class="text-[11px] text-gray-500">Core unit identifier, hierarchy placement, and operational role.</p>
              </div>
            </div>
            <span class="px-2.5 py-1 rounded-full text-[10px] font-bold border ${isDiv ? 'bg-amber-100 text-amber-900 border-amber-300' : 'bg-indigo-50 text-indigo-800 border-indigo-200'}">
              ${this.escapeHtml(badgeText)}
            </span>
          </div>

          <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label for="wue-stage-key" class="block font-bold text-gray-700 mb-1">Stage Code / Key *</label>
              <input type="text" id="wue-stage-key" maxlength="64" required value="${this.escapeHtml(this.draft.stage_key)}"
                     ${!this.isNew ? 'disabled' : ''} placeholder="e.g. WC-OPTICS-01"
                     class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono uppercase disabled:bg-slate-100 disabled:text-gray-500">
            </div>
            <div>
              <label for="wue-name" class="block font-bold text-gray-700 mb-1">Unit Display Name *</label>
              <input type="text" id="wue-name" maxlength="128" required value="${this.escapeHtml(this.draft.name)}"
                     placeholder="e.g. Optical Alignment Station"
                     class="w-full px-3 py-2 border border-gray-300 rounded-lg">
            </div>
          </div>

          <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label for="wue-category" class="block font-bold text-gray-700 mb-1">Classification</label>
              <select id="wue-category" class="w-full px-3 py-2 border border-gray-300 rounded-lg bg-white">
                <option value="${WorkUnitCategory.WORK_CENTER}" ${!isDiv ? 'selected' : ''}>Work Center</option>
                <option value="${WorkUnitCategory.DIVISION}" ${isDiv ? 'selected' : ''}>Division (Container)</option>
              </select>
            </div>
            <div>
              <label for="wue-seq" class="block font-bold text-gray-700 mb-1">Sequence Order</label>
              <input type="number" id="wue-seq" min="1" max="999" value="${this.draft.sequence_num}"
                     class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono">
            </div>
            ${!isDiv ? `
              <div>
                <label for="wue-parent" class="block font-bold text-gray-700 mb-1">Parent Division (Optional)</label>
                <select id="wue-parent" class="w-full px-3 py-2 border border-gray-300 rounded-lg bg-white">
                  <option value="">-- None (Top-Level Work Center) --</option>
                  ${divisions.map((d) => `<option value="${this.escapeHtml(d.stage_key)}" ${String(this.draft.parent_stage_key || '').toUpperCase() === String(d.stage_key || '').toUpperCase() ? 'selected' : ''}>${this.escapeHtml(d.name)} (${this.escapeHtml(d.stage_key)})</option>`).join('')}
                </select>
              </div>` : `<div></div>`}
          </div>

          ${!isDiv ? `
            <div class="grid grid-cols-1 md:grid-cols-2 gap-4 items-end">
              <div>
                <label for="wue-role" class="block font-bold text-gray-700 mb-1">Operational Role</label>
                <select id="wue-role" class="w-full px-3 py-2 border border-gray-300 rounded-lg bg-white">
                  ${StageRole.CHOICES.map(({ value, label }) => `<option value="${this.escapeHtml(value)}" ${String(this.draft.stage_role || '').toUpperCase() === value ? 'selected' : ''}>${this.escapeHtml(label)}</option>`).join('')}
                </select>
              </div>
              <label for="wue-allow-drop" class="flex items-center gap-2.5 p-2.5 rounded-xl bg-rose-50/70 border border-rose-200 cursor-pointer">
                <input type="checkbox" id="wue-allow-drop" ${this.draft.allow_drop_faulty ? 'checked' : ''} class="rounded text-rose-600">
                <span class="font-bold text-rose-900">Allow Drop Faulty Components</span>
              </label>
            </div>` : ''}

          <div>
            <label for="wue-desc" class="block font-bold text-gray-700 mb-1">Description</label>
            <textarea id="wue-desc" rows="2" placeholder="Optional operational instructions summary..." class="w-full px-3 py-2 border border-gray-300 rounded-lg">${this.escapeHtml(this.draft.description)}</textarea>
          </div>
        </div>

        ${isDiv ? this._renderDivisionChildrenSection() : `
          ${this._renderSourceInputsSection()}
          ${this._renderOutputsSection()}
          <div id="wue-widgets-mount"></div>
          ${this._renderParamsSection()}
        `}

        <!-- Action Bar -->
        <div class="flex flex-wrap items-center justify-between gap-3 pt-4 border-t border-gray-200">
          <div>
            ${!this.isNew ? `<button type="button" data-action="delete" class="px-4 py-2 bg-rose-50 hover:bg-rose-600 text-rose-700 hover:text-white border border-rose-200 rounded-lg text-xs font-bold transition-colors">🗑️ Delete Unit</button>` : ''}
          </div>
          <div class="flex items-center gap-2">
            <button type="button" data-action="cancel" class="px-4 py-2 border border-gray-300 bg-white hover:bg-gray-50 rounded-lg text-xs font-bold text-gray-600">Cancel</button>
            <button type="button" id="wue-btn-save" class="px-5 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm">💾 Save Customization</button>
          </div>
        </div>
      </div>`;

    // Bind editor navigation and form events before mounting sub-components
    this._bindEvents();

    // Mount sub-components for Work Centers (isolated so widget issues never block Save/Cancel/Nav)
    if (!isDiv) {
      const pickerEl = this.root.querySelector('#wue-output-picker');
      if (pickerEl) {
        try {
          this.outputDropdown = new MultiSelectDropdown(pickerEl, {
            items: this.bomComponents,
            existingCodes: this.draft.output_items.map((o) => o.item_code),
            placeholder: 'Select yielded output product(s) from BoM...',
            onAddSelected: (chosen) => {
              chosen.forEach((it) => {
                const code = String(it.component_id || it.item_code);
                if (!this.draft.output_items.some((o) => String(o.item_code).toUpperCase() === code.toUpperCase())) {
                  this.draft.output_items.push({
                    item_code: code,
                    name: it.component_name || it.name || code,
                    unit: it.unit || 'PCS',
                  });
                }
              });
              this._syncFormInputsToDraft();
              this.render();
            },
          });
          this.outputDropdown.render();
        } catch (err) {
          console.error('Failed to mount output picker:', err);
          toast.show(`Output picker error: ${err.message}`, 'error');
        }
      }
      const wMount = this.root.querySelector('#wue-widgets-mount');
      if (wMount) {
        try {
          this.widgetConfig = new WidgetConfigDeckView(wMount, {
            puId: this.puId,
            stageId: this.unit?.id || '',
            stageKey: this.draft.stage_key,
            widgets: this.draft.enabled_widgets,
            onStageUpdated: (updated) => {
              this.draft.enabled_widgets = updated.enabled_widgets || this.draft.enabled_widgets;
            },
          });
          this.widgetConfig.render();
        } catch (err) {
          console.error('Failed to mount widget config deck:', err);
          toast.show(`Widget config error: ${err.message}`, 'error');
        }
      }
    }
  }

  _bindEvents() {
    this.root.querySelectorAll('[data-action="nav-root"]').forEach((b) => {
      this.on(b, 'click', () => {
        if (typeof this.onNavigateRoot === 'function') this.onNavigateRoot();
        else if (typeof this.onCancel === 'function') this.onCancel();
      });
    });

    this.root.querySelectorAll('[data-action="nav-parent"]').forEach((b) => {
      this.on(b, 'click', () => {
        if (typeof this.onNavigateParent === 'function') this.onNavigateParent(this._resolvedParentDivision);
        else if (typeof this.onCancel === 'function') this.onCancel();
      });
    });

    this.root.querySelectorAll('[data-action="cancel"]').forEach((b) => {
      this.on(b, 'click', () => {
        if (typeof this.onCancel === 'function') this.onCancel();
      });
    });

    this.on(this.root.querySelector('#wue-category'), 'change', (e) => {
      this._syncFormInputsToDraft();
      this.draft.unit_category = e.target.value;
      if (this.draft.unit_category === WorkUnitCategory.DIVISION) {
        this.draft.parent_stage_key = '';
      }
      this.render();
    });

    this.on(this.root.querySelector('#wue-role'), 'change', (e) => {
      this._syncFormInputsToDraft();
      const role = e.target.value;
      this.draft.stage_role = role;
      const cls = WorkCenterFactory.getClass(role);
      const dropCb = this.root.querySelector('#wue-allow-drop');
      if (dropCb && cls && typeof cls.defaultAllowDropFaulty === 'boolean') {
        dropCb.checked = cls.defaultAllowDropFaulty;
        this.draft.allow_drop_faulty = cls.defaultAllowDropFaulty;
      }
    });

    this.on(this.root.querySelector('#wue-stage-key'), 'input', (e) => {
      e.target.value = e.target.value.toUpperCase();
    });

    this.on(this.root.querySelector('#wue-src-filter'), 'input', (e) => {
      this._syncFormInputsToDraft();
      this.srcFilter = e.target.value;
      this.render();
      const f = this.root.querySelector('#wue-src-filter');
      if (f) { f.focus(); f.setSelectionRange(f.value.length, f.value.length); }
    });

    this.root.querySelectorAll('[data-src-stage]').forEach((cb) => {
      this.on(cb, 'change', () => {
        this._syncFormInputsToDraft();
        const k = cb.dataset.srcStage;
        if (cb.checked) {
          if (!this.draft.source_stages.includes(k)) this.draft.source_stages.push(k);
        } else {
          this.draft.source_stages = this.draft.source_stages.filter((x) => x !== k);
          this.draft.bom_inputs = this.draft.bom_inputs.filter(
            (b) => String(b.source_stage_key || '').toUpperCase() !== k
          );
        }
        this.render();
      });
    });

    this.root.querySelectorAll('[data-bom-in-filter]').forEach((inp) => {
      this.on(inp, 'input', () => {
        this._syncFormInputsToDraft();
        const k = inp.dataset.bomInFilter;
        this.bomInputFilters.set(k, inp.value);
        this.render();
        const nf = this.root.querySelector(`[data-bom-in-filter="${k}"]`);
        if (nf) { nf.focus(); nf.setSelectionRange(nf.value.length, nf.value.length); }
      });
    });

    this.root.querySelectorAll('[data-src-select-all]').forEach((btn) => {
      this.on(btn, 'click', () => {
        this._syncFormInputsToDraft();
        const k = btn.dataset.srcSelectAll;
        if (k === 'MASTER_BOM') {
          (this.bomComponents || []).forEach((b) => {
            const exists = this.draft.bom_inputs.some(
              (bi) => String(bi.item_code || bi.component_id || '').toUpperCase() === String(b.component_id).toUpperCase()
            );
            if (!exists) {
              this.draft.bom_inputs.push({
                source_stage_key: 'MASTER_BOM',
                item_code: b.component_id,
                name: b.component_name,
                quantity: 1,
                unit: b.unit || 'PCS',
              });
            }
          });
          this.render();
          return;
        }
        const src = this.allUnits.find((u) => u.stage_key.toUpperCase() === k);
        if (!src) return;
        this._producibleFor(src).forEach((p) => {
          const exists = this.draft.bom_inputs.some(
            (b) => String(b.source_stage_key || '').toUpperCase() === k &&
              String(b.item_code || b.component_id || '').toUpperCase() === String(p.item_code).toUpperCase()
          );
          if (!exists) {
            this.draft.bom_inputs.push({
              source_stage_key: k,
              item_code: p.item_code,
              name: p.name,
              quantity: 1,
              unit: p.unit || 'PCS',
            });
          }
        });
        this.render();
      });
    });

    this.root.querySelectorAll('[data-src-clear]').forEach((btn) => {
      this.on(btn, 'click', () => {
        this._syncFormInputsToDraft();
        const k = btn.dataset.srcClear;
        if (k === 'MASTER_BOM') {
          this.draft.bom_inputs = [];
        } else {
          this.draft.bom_inputs = this.draft.bom_inputs.filter(
            (b) => String(b.source_stage_key || '').toUpperCase() !== k
          );
        }
        this.render();
      });
    });

    this.root.querySelectorAll('[data-bom-in-code]').forEach((cb) => {
      this.on(cb, 'change', () => {
        this._syncFormInputsToDraft();
        const sKey = cb.dataset.bomInSrc;
        const code = cb.dataset.bomInCode;
        if (cb.checked) {
          this.draft.bom_inputs.push({
            source_stage_key: sKey,
            item_code: code,
            name: cb.dataset.bomInName,
            quantity: 1,
            unit: cb.dataset.bomInUnit || 'PCS',
          });
        } else {
          this.draft.bom_inputs = this.draft.bom_inputs.filter((b) => {
            const codeMatch = String(b.item_code || b.component_id || '').toUpperCase() === code.toUpperCase();
            if (sKey === 'MASTER_BOM') return !codeMatch;
            return !(String(b.source_stage_key || '').toUpperCase() === sKey && codeMatch);
          });
        }
        this.render();
      });
    });

    this.root.querySelectorAll('[data-bom-qty-code]').forEach((inp) => {
      this.on(inp, 'change', () => {
        const sKey = inp.dataset.bomQtySrc;
        const codeU = inp.dataset.bomQtyCode.toUpperCase();
        const target = this.draft.bom_inputs.find((b) => {
          const codeMatch = String(b.item_code || b.component_id || '').toUpperCase() === codeU;
          if (sKey === 'MASTER_BOM') return codeMatch;
          return String(b.source_stage_key || '').toUpperCase() === sKey && codeMatch;
        });
        if (target) target.quantity = Math.max(0.01, Number(inp.value) || 1);
      });
    });

    this.root.querySelectorAll('[data-rm-out-idx]').forEach((btn) => {
      this.on(btn, 'click', () => {
        this._syncFormInputsToDraft();
        const idx = Number(btn.dataset.rmOutIdx);
        this.draft.output_items.splice(idx, 1);
        this.render();
      });
    });

    this.root.querySelectorAll('[data-param-assign]').forEach((cb) => {
      this.on(cb, 'change', () => {
        const k = cb.dataset.paramAssign;
        if (cb.checked) {
          if (!this.draft.assigned_parameters.includes(k)) this.draft.assigned_parameters.push(k);
        } else {
          this.draft.assigned_parameters = this.draft.assigned_parameters.filter((x) => x !== k);
          this.draft.mutable_parameters = this.draft.mutable_parameters.filter((x) => x !== k);
        }
        this._syncFormInputsToDraft();
        this.render();
      });
    });

    this.root.querySelectorAll('[data-param-mutable]').forEach((cb) => {
      this.on(cb, 'change', () => {
        const k = cb.dataset.paramMutable;
        if (cb.checked) {
          if (!this.draft.assigned_parameters.includes(k)) this.draft.assigned_parameters.push(k);
          if (!this.draft.mutable_parameters.includes(k)) this.draft.mutable_parameters.push(k);
        } else {
          this.draft.mutable_parameters = this.draft.mutable_parameters.filter((x) => x !== k);
        }
        this._syncFormInputsToDraft();
        this.render();
      });
    });

    this.on(this.root.querySelector('[data-action="add-child"]'), 'click', () => {
      if (typeof this.onAddChild === 'function') this.onAddChild(this.unit);
    });
    this.root.querySelectorAll('[data-edit-child]').forEach((b) => {
      this.on(b, 'click', () => {
        const child = this.allUnits.find((u) => String(u.id) === String(b.dataset.editChild));
        if (child && typeof this.onEditChild === 'function') this.onEditChild(child, this.unit);
      });
    });
    this.root.querySelectorAll('[data-child-reorder]').forEach((b) => {
      this.on(b, 'click', () => {
        if (typeof this.onReorderChild === 'function') {
          this.onReorderChild(b.dataset.childReorder, b.dataset.childDir);
        }
      });
    });

    this.on(this.root.querySelector('[data-action="delete"]'), 'click', async () => {
      if (!this.unit?.id || !window.confirm(`Delete '${this.unit.name}' (${this.unit.stage_key})? Child Work Centers will also be deleted.`)) return;
      try {
        await defaultServerClient.delete(`/settings/stages/${this.unit.id}`);
        toast.show(`Deleted ${this.unit.stage_key}`, 'success');
        if (typeof this.onDeleted === 'function') this.onDeleted(this.unit);
      } catch (err) {
        toast.show(err.message, 'error');
      }
    });

    this.on(this.root.querySelector('#wue-btn-save'), 'click', () => this._handleSave());
  }

  async _handleSave() {
    this._syncFormInputsToDraft();
    const errEl = this.root.querySelector('#wue-error');
    const btn = this.root.querySelector('#wue-btn-save');
    errEl.classList.add('hidden');

    if (!this.draft.stage_key || !this.draft.name) {
      const msg = 'Stage Code / Key and Display Name are required.';
      errEl.textContent = msg;
      errEl.classList.remove('hidden');
      toast.show(msg, 'error');
      errEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }

    const isDiv = this._isDivision();
    const assignedSet = new Set(this.draft.assigned_parameters);
    const payload = {
      pu_id: this.puId,
      stage_key: this.draft.stage_key,
      name: this.draft.name,
      unit_category: this.draft.unit_category,
      sequence_num: this.draft.sequence_num,
      description: this.draft.description,
      parent_stage_key: isDiv ? '' : this.draft.parent_stage_key,
      stage_role: isDiv ? StageRole.GENERAL : this.draft.stage_role,
      allow_drop_faulty: isDiv ? null : this.draft.allow_drop_faulty,
      source_stages: isDiv ? [] : this.draft.source_stages,
      bom_inputs: isDiv ? [] : this.draft.bom_inputs,
      output_items: isDiv ? [] : this.draft.output_items,
      output_product_code: !isDiv && this.draft.output_items[0] ? this.draft.output_items[0].item_code : '',
      output_product_name: !isDiv && this.draft.output_items[0] ? this.draft.output_items[0].name : '',
      assigned_parameters: isDiv ? [] : this.draft.assigned_parameters,
      mutable_parameters: isDiv ? [] : this.draft.mutable_parameters.filter((k) => assignedSet.has(k)),
      enabled_widgets: isDiv ? {} : this.draft.enabled_widgets,
    };

    btn.disabled = true;
    btn.textContent = 'Saving...';
    try {
      const res = this.isNew
        ? await defaultServerClient.post(`/settings/stages?pu_id=${encodeURIComponent(this.puId)}`, payload)
        : await defaultServerClient.put(`/settings/stages/${this.unit.id}`, payload);
      const saved = res.data || res;

      const pendingPdf = this.widgetConfig?.getPendingPdfFile();
      if (!isDiv && pendingPdf && saved?.id) {
        const meta = this.widgetConfig.getInstructionsMeta();
        await defaultFileManager.uploadInstructionsPdf(saved.id, pendingPdf, meta.title, meta.enabled);
      }

      toast.show(`Saved '${saved.name || this.draft.name}'.`, 'success');
      if (typeof this.onSaved === 'function') await this.onSaved(saved);
    } catch (err) {
      const msg = err.message || 'Failed to save unit.';
      errEl.textContent = msg;
      errEl.classList.remove('hidden');
      toast.show(msg, 'error');
      errEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } finally {
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.textContent = '💾 Save Customization';
      }
    }
  }
}
