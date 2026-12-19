/**
 * WorkUnitHierarchyView — 3-column card grid overview of top-level Divisions & Work Centers
 * with amber/indigo sequence circles, 1-click sibling reorder buttons, and summary pills.
 */
import { GuiComponent } from './GuiComponent.js';
import { StateStore } from '../core/StateStore.js';

export class WorkUnitHierarchyView extends GuiComponent {
  constructor(rootEl, { units = [], onSelectUnit = null, onAddUnit = null, onReorder = null } = {}) {
    super(rootEl);
    this.units = units;
    this.onSelectUnit = onSelectUnit;
    this.onAddUnit = onAddUnit;
    this.onReorder = onReorder;
  }

  setUnits(units) {
    this.units = Array.isArray(units) ? units : [];
    this.render();
  }

  render() {
    if (!this.root) return;
    this.destroy();
    const sorted = [...this.units].sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));
    const topLevel = sorted.filter((u) => !String(u.parent_stage_key || '').trim());
    const childrenByParent = new Map();
    sorted.forEach((u) => {
      const pkey = String(u.parent_stage_key || '').trim().toUpperCase();
      if (pkey) {
        if (!childrenByParent.has(pkey)) childrenByParent.set(pkey, []);
        childrenByParent.get(pkey).push(u);
      }
    });

    const cardsHtml =
      topLevel.length === 0
        ? `<div class="col-span-full p-10 bg-slate-50 border border-dashed border-gray-300 rounded-2xl text-center text-xs text-gray-500">
             No Divisions or Work Centers defined yet. Click "+ Define Division / Work Center" to begin.
           </div>`
        : topLevel
            .map((u, idx) => {
              const isDiv = String(u.unit_category || '').toUpperCase() === 'DIVISION' || u.is_division === true;
              const kids = childrenByParent.get(String(u.stage_key || '').toUpperCase()) || [];
              const seq = u.sequence_num || idx + 1;
              const icon = isDiv ? '🏛️' : StateStore.getStageIcon(u.stage_key, u.stage_role);
              const isFirst = idx === 0;
              const isLast = idx === topLevel.length - 1;
              const isFirstWc = Boolean(u.is_first_work_center);
              const srcCount = (u.source_stages || []).length;
              const outCount = (u.output_items || []).length;
              const paramCount = (u.assigned_parameters || []).length;

              return `
                <div data-unit-card="${this.escapeHtml(u.id)}"
                     class="card-hover-effect cursor-pointer bg-white border ${isDiv ? 'border-amber-200 hover:border-amber-400' : 'border-gray-200 hover:border-indigo-400'} rounded-2xl p-5 shadow-sm flex flex-col justify-between min-h-[195px]">
                  <div>
                    <div class="flex items-center justify-between gap-2 mb-3">
                      <div class="flex items-center gap-2">
                        <span class="w-8 h-8 rounded-full flex items-center justify-center text-xs font-black text-white shadow bg-gradient-to-br ${isDiv ? 'from-amber-500 to-orange-600' : 'from-indigo-600 to-teal-600'}">
                          ${seq}
                        </span>
                        <div class="flex items-center gap-0.5">
                          <button type="button" data-reorder-id="${this.escapeHtml(u.id)}" data-reorder-dir="up" ${isFirst ? 'disabled' : ''}
                                  class="w-6 h-6 rounded border border-gray-200 bg-slate-50 hover:bg-indigo-50 text-[10px] font-bold disabled:opacity-30" title="Move Earlier">◀</button>
                          <button type="button" data-reorder-id="${this.escapeHtml(u.id)}" data-reorder-dir="down" ${isLast ? 'disabled' : ''}
                                  class="w-6 h-6 rounded border border-gray-200 bg-slate-50 hover:bg-indigo-50 text-[10px] font-bold disabled:opacity-30" title="Move Later">▶</button>
                        </div>
                      </div>
                      <span class="text-xl">${icon}</span>
                    </div>

                    <h3 class="text-base font-extrabold text-gray-900 leading-tight">${this.escapeHtml(u.name)}</h3>
                    <div class="flex flex-wrap items-center gap-1.5 mt-1.5">
                      <span class="font-mono text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-700">${this.escapeHtml(u.stage_key)}</span>
                      <span class="text-[10px] font-bold px-2 py-0.5 rounded-full border ${isDiv ? 'bg-amber-100 text-amber-900 border-amber-300' : 'bg-indigo-50 text-indigo-800 border-indigo-200'}">
                        ${isDiv ? 'Division' : `Work Center${u.stage_role && u.stage_role !== 'GENERAL' ? ` · ${this.escapeHtml(u.stage_role)}` : ''}`}
                      </span>
                    </div>
                  </div>

                  <div class="pt-3 mt-4 border-t border-gray-100">
                    ${isDiv
                      ? `<div class="flex items-center justify-between text-[11px]">
                           <span class="uppercase font-bold text-gray-400 tracking-wider text-[10px]">Work Centers</span>
                           <span class="font-mono font-black text-amber-700 underline">${kids.length}</span>
                         </div>`
                      : `<div class="grid grid-cols-2 gap-2 text-[10px]">
                           <div class="px-2 py-1.5 rounded-lg bg-slate-50 border border-slate-100">
                             <div class="uppercase font-bold text-gray-400">Work BoM</div>
                             <div class="font-mono font-bold text-indigo-800">${isFirstWc ? 'Master BoM' : `${srcCount} src / ${outCount} out`}</div>
                           </div>
                           <div class="px-2 py-1.5 rounded-lg bg-slate-50 border border-slate-100">
                             <div class="uppercase font-bold text-gray-400">Parameters</div>
                             <div class="font-mono font-bold text-emerald-700">${paramCount} assigned</div>
                           </div>
                         </div>`}
                  </div>
                </div>`;
            })
            .join('');

    this.root.innerHTML = `
      <div class="space-y-5">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 class="text-base font-extrabold text-gray-900" title="Top-level Divisions and standalone Work Centers ordered by execution sequence">🏭 Divisions &amp; Work Centers</h2>
            <p class="text-xs text-gray-500 mt-0.5">Click any card to customize inputs, outputs, parameters, widgets, or child Work Centers.</p>
          </div>
          <button type="button" data-action="add-unit" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm">
            + Define Division / Work Center
          </button>
        </div>
        <div class="masar-card-grid grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          ${cardsHtml}
        </div>
      </div>`;

    this.on(this.root.querySelector('[data-action="add-unit"]'), 'click', () => {
      if (typeof this.onAddUnit === 'function') this.onAddUnit();
    });
    this.root.querySelectorAll('[data-reorder-id]').forEach((btn) => {
      this.on(btn, 'click', (e) => {
        e.stopPropagation();
        if (typeof this.onReorder === 'function') {
          this.onReorder(btn.dataset.reorderId, btn.dataset.reorderDir);
        }
      });
    });
    this.root.querySelectorAll('[data-unit-card]').forEach((card) => {
      this.on(card, 'click', () => {
        const u = this.units.find((x) => String(x.id) === String(card.dataset.unitCard));
        if (u && typeof this.onSelectUnit === 'function') this.onSelectUnit(u);
      });
    });
  }
}
