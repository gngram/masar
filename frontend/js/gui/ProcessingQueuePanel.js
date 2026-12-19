/**
 * ProcessingQueuePanel — Processing tab inside StagePage.
 * Renders:
 *   1. Operator's active WIP Outputs (Add Sub-Components, Record Data, Mark Completed, Cancel)
 *   2. Operator's reserved upstream inputs (non-traceable flat, traceable grouped & collapsible w/ bulk selection)
 */
import { GuiComponent } from './GuiComponent.js';

export class ProcessingQueuePanel extends GuiComponent {
  constructor(rootEl, {
    wipOutputs = [],
    myReserved = [],
    onAddSubcomponents = null,
    onRecordWipData = null,
    onFinishWip = null,
    onCancelWip = null,
    onWorkOnSelected = null,
    onWorkOnOne = null,
    onOpenInfo = null,
    onDiscardFaulty = null,
    onRelease = null,
  } = {}) {
    super(rootEl);
    this.wipOutputs = wipOutputs;
    this.myReserved = myReserved;
    this.expandedGroups = new Set();
    this.selectedIds = new Set();
    this.onAddSubcomponents = onAddSubcomponents;
    this.onRecordWipData = onRecordWipData;
    this.onFinishWip = onFinishWip;
    this.onCancelWip = onCancelWip;
    this.onWorkOnSelected = onWorkOnSelected;
    this.onWorkOnOne = onWorkOnOne;
    this.onOpenInfo = onOpenInfo;
    this.onDiscardFaulty = onDiscardFaulty;
    this.onRelease = onRelease;
  }

  setData({ wipOutputs, myReserved }) {
    if (Array.isArray(wipOutputs)) this.wipOutputs = wipOutputs;
    if (Array.isArray(myReserved)) {
      this.myReserved = myReserved;
      const validIds = new Set(myReserved.map((r) => String(r.id)));
      Array.from(this.selectedIds).forEach((id) => { if (!validIds.has(id)) this.selectedIds.delete(id); });
    }
    this.render();
  }

  render() {
    if (!this.root) return;
    this.destroy();

    if (this.wipOutputs.length === 0 && this.myReserved.length === 0) {
      this.root.innerHTML = `
        <div class="p-10 text-center text-xs text-gray-400 italic">
          No active WIP outputs or reserved components. Click <strong>▶ Start Work</strong> above to begin.
        </div>`;
      return;
    }

    const wipRows = this.wipOutputs
      .map((w) => {
        const bomDone = w.completed_types ?? w.bom_progress?.complete_count ?? 0;
        const bomTot = w.total_required_types ?? w.bom_progress?.required_count ?? 0;
        const recCount = w.recorded_params_count ?? 0;
        const totParams = w.total_params ?? w.params_progress?.assigned_count ?? 0;
        const canFinish = Boolean(w.can_finish);
        const blockers = [];
        if (!w.bom_complete) blockers.push(`Missing ${(w.missing_components || []).length} BoM item(s)`);
        if (!w.data_complete) blockers.push('Stage data incomplete');
        const isTr = w.is_traceable !== false;

        return `
          <tr class="hover:bg-indigo-50/40 border-b border-gray-100">
            <td class="px-4 py-3">
              <div class="flex items-center gap-2">
                <span class="text-base">⚙️</span>
                <div>
                  <div class="text-xs font-extrabold text-gray-900">${this.escapeHtml(w.product_name)}</div>
                  <div class="flex items-center gap-1.5 mt-0.5 flex-wrap">
                    <span class="font-mono text-[10px] px-1.5 py-0.2 rounded bg-slate-100 text-slate-700 font-bold">${this.escapeHtml(w.product_code)}</span>
                    <span class="text-[9px] px-1.5 py-0.2 rounded-full border font-bold ${isTr ? 'bg-indigo-50 text-indigo-700 border-indigo-200' : 'bg-amber-50 text-amber-800 border-amber-200'}">
                      ${isTr ? 'UID on Complete' : '📦 Batch'}
                    </span>
                  </div>
                </div>
              </div>
            </td>
            <td class="px-4 py-3">
              <div class="flex flex-wrap gap-1.5 text-[10px] font-bold">
                <span class="px-2 py-0.5 rounded-full border ${w.bom_complete ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-amber-50 text-amber-800 border-amber-200'}">
                  Sub-Components: ${bomDone}/${bomTot}
                </span>
                <span class="px-2 py-0.5 rounded-full border ${w.data_complete ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-slate-100 text-slate-700 border-slate-200'}">
                  Data: ${recCount}/${totParams}
                </span>
              </div>
            </td>
            <td class="px-4 py-3 font-mono text-xs font-bold text-gray-700">${this.escapeHtml(w.quantity || '1')}</td>
            <td class="px-4 py-3 text-right whitespace-nowrap space-x-1">
              <button type="button" data-wip-sub="${this.escapeHtml(w.id)}" class="px-2.5 py-1 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 text-[11px] font-bold">➕ Add Sub-Components</button>
              <button type="button" data-wip-data="${this.escapeHtml(w.id)}" class="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-800 border border-slate-200 text-[11px] font-bold">📝 Record Data</button>
              <button type="button" data-wip-finish="${this.escapeHtml(w.id)}" ${canFinish ? '' : 'disabled'}
                      title="${this.escapeHtml(canFinish ? 'Complete and assign UID' : blockers.join(' · '))}"
                      class="px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-bold disabled:opacity-40 disabled:cursor-not-allowed">
                ✅ Mark Completed
              </button>
              <button type="button" data-wip-cancel="${this.escapeHtml(w.id)}" class="px-2 py-1 rounded-lg bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 text-[11px] font-bold" title="Cancel WIP">✕</button>
            </td>
          </tr>`;
      })
      .join('');

    // Group reserved items
    const nonTraced = this.myReserved.filter((r) => r.is_traceable === false);
    const tracedGroups = new Map();
    this.myReserved
      .filter((r) => r.is_traceable !== false)
      .forEach((r) => {
        const gKey = `${r.item_code || r.product_code}::${r.stage_key}`;
        if (!tracedGroups.has(gKey)) tracedGroups.set(gKey, { key: gKey, name: r.name || r.product_name, code: r.item_code || r.product_code, stageName: r.stage_name || r.stage_key, items: [] });
        tracedGroups.get(gKey).items.push(r);
      });

    const reservedRows = [];
    nonTraced.forEach((r) => {
      const checked = this.selectedIds.has(String(r.id));
      reservedRows.push(`
        <tr class="hover:bg-amber-50/40 border-b border-gray-100 text-xs">
          <td class="px-4 py-2.5">
            <label class="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" data-res-check="${this.escapeHtml(r.id)}" ${checked ? 'checked' : ''} class="rounded text-indigo-600">
              <div>
                <div class="font-bold text-gray-900">${this.escapeHtml(r.name || r.product_name)}</div>
                <div class="flex items-center gap-1.5 mt-0.5">
                  <span class="font-mono text-[10px] text-amber-800 bg-amber-50 border border-amber-200 px-1.5 rounded font-bold">${this.escapeHtml(r.item_code || r.product_code)}</span>
                  <span class="text-[10px] text-gray-500">From ${this.escapeHtml(r.stage_name || r.stage_key)}</span>
                </div>
              </div>
            </label>
          </td>
          <td class="px-4 py-2.5"><span class="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200 text-[10px] font-bold">📦 Batch Reserved</span></td>
          <td class="px-4 py-2.5 font-mono font-bold text-gray-700">${this.escapeHtml(r.quantity || '1')}</td>
          <td class="px-4 py-2.5 text-right whitespace-nowrap space-x-1">
            <button type="button" data-res-work="${this.escapeHtml(r.id)}" class="px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-bold">▶ Work</button>
            <button type="button" data-res-info="${this.escapeHtml(r.id)}" class="px-2 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-[11px] font-bold">ℹ️ Info</button>
            <button type="button" data-res-faulty="${this.escapeHtml(r.id)}" class="px-2 py-1 rounded-lg bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 text-[11px] font-bold">❌ Mark Faulty</button>
            <button type="button" data-res-release="${this.escapeHtml(r.id)}" class="px-2 py-1 rounded-lg border border-gray-300 text-gray-600 hover:bg-gray-100 text-[11px] font-bold">↩ Release</button>
          </td>
        </tr>`);
    });

    tracedGroups.forEach((grp) => {
      const exp = this.expandedGroups.has(grp.key);
      const grpSelectedCount = grp.items.filter((i) => this.selectedIds.has(String(i.id))).length;
      const allSel = grpSelectedCount === grp.items.length;
      reservedRows.push(`
        <tr class="bg-slate-50/70 border-b border-gray-200 text-xs">
          <td class="px-4 py-2.5">
            <div class="flex items-center gap-2">
              <button type="button" data-res-toggle="${this.escapeHtml(grp.key)}" class="text-xs font-bold text-indigo-700 w-5 text-center">${exp ? '▾' : '▸'}</button>
              <input type="checkbox" data-res-grp-check="${this.escapeHtml(grp.key)}" ${allSel ? 'checked' : ''} class="rounded text-indigo-600">
              <div>
                <div class="font-extrabold text-gray-900">${this.escapeHtml(grp.name)}</div>
                <div class="text-[10px] text-gray-500 font-mono">${this.escapeHtml(grp.code)} · From ${this.escapeHtml(grp.stageName)}</div>
              </div>
            </div>
          </td>
          <td class="px-4 py-2.5"><span class="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px] font-bold">🔒 ${grp.items.length} Reserved</span></td>
          <td class="px-4 py-2.5 font-mono font-bold text-gray-700">${grp.items.length}</td>
          <td class="px-4 py-2.5 text-right text-[11px] text-indigo-700 font-bold">
            <button type="button" data-res-toggle="${this.escapeHtml(grp.key)}" class="hover:underline">${exp ? 'Hide Units' : 'Show Units'}</button>
          </td>
        </tr>`);
      if (exp) {
        grp.items.forEach((r) => {
          const checked = this.selectedIds.has(String(r.id));
          reservedRows.push(`
            <tr class="hover:bg-indigo-50/40 border-b border-gray-100 text-xs bg-white">
              <td class="px-4 py-2 pl-12">
                <label class="flex items-center gap-2 cursor-pointer">
                  <input type="checkbox" data-res-check="${this.escapeHtml(r.id)}" ${checked ? 'checked' : ''} class="rounded text-indigo-600">
                  <span class="font-mono text-[11px] font-bold text-indigo-900">🆔 ${this.escapeHtml(r.uid || r.serial_number)}</span>
                </label>
              </td>
              <td class="px-4 py-2"><span class="text-[10px] text-emerald-700 font-bold">Reserved by you</span></td>
              <td class="px-4 py-2 font-mono text-gray-600">1</td>
              <td class="px-4 py-2 text-right whitespace-nowrap space-x-1">
                <button type="button" data-res-work="${this.escapeHtml(r.id)}" class="px-2 py-0.5 rounded bg-indigo-600 text-white text-[10px] font-bold">▶ Work</button>
                <button type="button" data-res-info="${this.escapeHtml(r.id)}" class="px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-[10px] font-bold">ℹ️ Info</button>
                <button type="button" data-res-faulty="${this.escapeHtml(r.id)}" class="px-2 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[10px] font-bold">❌ Mark Faulty</button>
                <button type="button" data-res-release="${this.escapeHtml(r.id)}" class="px-2 py-0.5 rounded border border-gray-300 text-gray-600 text-[10px] font-bold">↩ Release</button>
              </td>
            </tr>`);
        });
      }
    });

    this.root.innerHTML = `
      <div class="space-y-4">
        ${this.myReserved.length > 0 ? `
          <div class="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 bg-indigo-50/70 border border-indigo-200 rounded-xl text-xs">
            <span class="font-bold text-indigo-900">Reserved Upstream Inputs: ${this.myReserved.length}</span>
            <button type="button" data-work-selected ${this.selectedIds.size === 0 ? 'disabled' : ''}
                    class="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white font-bold disabled:opacity-40">
              ▶ Work on Selected (${this.selectedIds.size})
            </button>
          </div>` : ''}
        <div class="overflow-x-auto">
          <table class="w-full text-left border-collapse">
            <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
              <tr>
                <th class="px-4 py-2.5">Component / Output</th>
                <th class="px-4 py-2.5">Progress / Status</th>
                <th class="px-4 py-2.5">Qty</th>
                <th class="px-4 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>${wipRows}${reservedRows.join('')}</tbody>
          </table>
        </div>
      </div>`;

    // WIP actions
    this.root.querySelectorAll('[data-wip-sub]').forEach((b) => this.on(b, 'click', () => {
      const w = this.wipOutputs.find((x) => String(x.id) === b.dataset.wipSub);
      if (w) this.onAddSubcomponents?.(w);
    }));
    this.root.querySelectorAll('[data-wip-data]').forEach((b) => this.on(b, 'click', () => {
      const w = this.wipOutputs.find((x) => String(x.id) === b.dataset.wipData);
      if (w) this.onRecordWipData?.(w);
    }));
    this.root.querySelectorAll('[data-wip-finish]').forEach((b) => this.on(b, 'click', () => {
      const w = this.wipOutputs.find((x) => String(x.id) === b.dataset.wipFinish);
      if (w) this.onFinishWip?.(w);
    }));
    this.root.querySelectorAll('[data-wip-cancel]').forEach((b) => this.on(b, 'click', () => {
      const w = this.wipOutputs.find((x) => String(x.id) === b.dataset.wipCancel);
      if (w) this.onCancelWip?.(w);
    }));

    // Reserved actions
    this.root.querySelectorAll('[data-res-toggle]').forEach((b) => this.on(b, 'click', () => {
      const k = b.dataset.resToggle;
      if (this.expandedGroups.has(k)) this.expandedGroups.delete(k);
      else this.expandedGroups.add(k);
      this.render();
    }));
    this.root.querySelectorAll('[data-res-grp-check]').forEach((cb) => this.on(cb, 'change', () => {
      const grp = tracedGroups.get(cb.dataset.resGrpCheck);
      grp?.items.forEach((i) => {
        if (cb.checked) this.selectedIds.add(String(i.id));
        else this.selectedIds.delete(String(i.id));
      });
      this.render();
    }));
    this.root.querySelectorAll('[data-res-check]').forEach((cb) => this.on(cb, 'change', () => {
      if (cb.checked) this.selectedIds.add(cb.dataset.resCheck);
      else this.selectedIds.delete(cb.dataset.resCheck);
      this.render();
    }));
    this.on(this.root.querySelector('[data-work-selected]'), 'click', () => {
      const chosen = this.myReserved.filter((r) => this.selectedIds.has(String(r.id)));
      if (chosen.length > 0) this.onWorkOnSelected?.(chosen);
    });
    this.root.querySelectorAll('[data-res-work]').forEach((b) => this.on(b, 'click', () => {
      const r = this.myReserved.find((x) => String(x.id) === b.dataset.resWork);
      if (r) this.onWorkOnOne?.(r);
    }));
    this.root.querySelectorAll('[data-res-info]').forEach((b) => this.on(b, 'click', () => this.onOpenInfo?.(b.dataset.resInfo)));
    this.root.querySelectorAll('[data-res-faulty]').forEach((b) => this.on(b, 'click', () => {
      const r = this.myReserved.find((x) => String(x.id) === b.dataset.resFaulty);
      if (r) this.onDiscardFaulty?.(r);
    }));
    this.root.querySelectorAll('[data-res-release]').forEach((b) => this.on(b, 'click', () => {
      const r = this.myReserved.find((x) => String(x.id) === b.dataset.resRelease);
      if (r) this.onRelease?.(r);
    }));
  }
}
