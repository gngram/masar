/**
 * DivisionOverviewPanel — renders child Work Center cards when StagePage opens a Division.
 */
import { GuiComponent } from './GuiComponent.js';
import { StateStore } from '../core/StateStore.js';

export class DivisionOverviewPanel extends GuiComponent {
  constructor(rootEl, { division = null, children = [], puId = '', isAdmin = false } = {}) {
    super(rootEl);
    this.division = division;
    this.children = Array.isArray(children) ? children : [];
    this.puId = puId;
    this.isAdmin = Boolean(isAdmin);
  }

  render() {
    if (!this.root) return;
    this.destroy();
    const sorted = [...this.children].sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));

    if (sorted.length === 0) {
      this.root.innerHTML = `
        <div class="p-10 bg-white border border-dashed border-amber-300 rounded-2xl text-center text-xs text-gray-500">
          No Work Centers are configured inside <strong>${this.escapeHtml(this.division?.name || 'this Division')}</strong> yet.
        </div>`;
      return;
    }

    const cards = sorted
      .map((wc, idx) => {
        const w = wc.enabled_widgets || {};
        const pills = [];
        if (w.auto_tag_generator?.enabled) pills.push('Auto-Tag');
        if (w.tag_scanner?.enabled) pills.push('Scanner');
        if (w.tag_printer?.enabled) pills.push('Printer');
        if (w.instructions_pdf?.enabled) pills.push('Instructions');
        const inputsCount = (wc.bom_inputs || []).length || (wc.source_stages || []).length;
        const outputsCount = (wc.output_items || []).length;
        const specsCount = (wc.assigned_parameters || []).length;
        const ctaLabel = this.isAdmin || !wc.can_work ? '📊 View Workstation Status →' : 'Launch Workstation Console →';

        return `
          <div class="bg-white border border-gray-200 hover:border-indigo-400 rounded-2xl p-5 shadow-sm hover:shadow-md transition-all flex flex-col justify-between min-h-[210px]">
            <div>
              <div class="flex items-center justify-between gap-2 mb-2.5">
                <span class="px-2 py-0.5 rounded bg-slate-900 text-emerald-300 font-mono text-[10px] font-bold">
                  Stage ${wc.sequence_num || idx + 1}: ${this.escapeHtml(wc.stage_key)}
                </span>
                <span class="text-lg">${StateStore.getStageIcon(wc.stage_key, wc.stage_role)}</span>
              </div>
              <h3 class="text-base font-extrabold text-gray-900 mb-1">${this.escapeHtml(wc.name)}</h3>
              <p class="text-xs text-gray-500 line-clamp-2 mb-3">${this.escapeHtml(wc.description || 'Operational Work Center.')}</p>
              <div class="grid grid-cols-3 gap-1.5 text-center bg-slate-50 border border-slate-100 rounded-xl p-2 text-[10px]">
                <div><div class="font-black text-indigo-700">${inputsCount}</div><div class="text-gray-400 font-bold uppercase text-[9px]">Inputs</div></div>
                <div><div class="font-black text-purple-700">${outputsCount}</div><div class="text-gray-400 font-bold uppercase text-[9px]">Outputs</div></div>
                <div><div class="font-black text-emerald-700">${specsCount}</div><div class="text-gray-400 font-bold uppercase text-[9px]">Specs</div></div>
              </div>
              ${pills.length > 0 ? `<div class="flex flex-wrap gap-1 mt-2.5">${pills.map((p) => `<span class="px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-100 text-[9px] font-bold">${this.escapeHtml(p)}</span>`).join('')}</div>` : ''}
            </div>
            <a href="stage.html?stage=${encodeURIComponent(wc.stage_key)}&pu=${encodeURIComponent(this.puId)}"
               class="mt-4 w-full py-2.5 rounded-xl bg-slate-900 hover:bg-indigo-600 text-white text-xs font-bold text-center transition-colors block">
              ${ctaLabel}
            </a>
          </div>`;
      })
      .join('');

    this.root.innerHTML = `<div class="masar-card-grid grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">${cards}</div>`;
  }
}
