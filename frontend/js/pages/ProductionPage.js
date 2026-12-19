/**
 * ProductionPage — Production Status with Breadcrumb, .masar-page-banner PU switcher + Refresh,
 * 4 KPI cards, Final Products (Released & Passed) table, and collapsible Work Centers Status accordion.
 */
import { AppHeaderNav } from '../gui/AppHeaderNav.js';
import { StateStore } from '../core/StateStore.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { toast } from '../gui/ToastNotifier.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class ProductionPage {
  constructor() {
    this.nav = new AppHeaderNav();
    this.activePu = null;
    this.payload = null;
    this.wcExpanded = false;
  }

  async init() {
    await this.nav.init();
    const main = document.querySelector('main');
    if (!main) return;
    main.innerHTML = `<div id="production-app-root" class="space-y-5"></div>`;
    const root = document.getElementById('production-app-root');
    root.innerHTML = `
      <div class="text-xs text-gray-500 flex items-center gap-2">
        <a href="index.html" class="hover:text-indigo-700 font-semibold">Main Page</a>
        <span>/</span>
        <span class="font-bold text-gray-900">Production Status</span>
      </div>
      <div class="masar-page-banner bg-white border border-gray-200 rounded-xl p-6 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 class="text-xl font-extrabold text-gray-900">🏭 Production Status</h1>
          <p class="text-xs text-gray-500 mt-1">Released final units, available stock across Work Centers, and active defects.</p>
        </div>
        <div class="flex items-center gap-2">
          <div class="flex items-center gap-2 bg-slate-50 border border-gray-200 rounded-xl px-3 py-1.5">
            <span class="text-[10px] font-bold uppercase text-gray-400">PU</span>
            <select id="pu-gate-select" class="bg-transparent text-xs font-bold text-gray-800 focus:outline-none"></select>
          </div>
          <button type="button" id="btn-prod-refresh" class="px-3.5 py-2 bg-white border border-gray-300 hover:bg-gray-50 rounded-lg text-xs font-bold text-gray-700">↻ Refresh</button>
        </div>
      </div>
      <div id="prod-kpi-row" class="masar-card-grid grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5"></div>
      <div id="prod-final-root"></div>
      <div id="prod-wc-root"></div>`;
    document.getElementById('btn-prod-refresh')?.addEventListener('click', () => this.loadProduction());

    await this.nav.resolvePuContext({
      headerSwitcherId: 'pu-gate-select',
      onSelect: async (pu) => {
        this.activePu = pu;
        await this.loadProduction();
      },
    });
  }

  async loadProduction() {
    if (!this.activePu) return;
    try {
      const res = await defaultServerClient.get(`/cards/production-status?pu_id=${encodeURIComponent(this.activePu.id)}`);
      this.payload = res.data || res;
      this._renderBody();
    } catch (err) {
      toast.show(`Failed to load production status: ${err.message}`, 'error');
    }
  }

  _renderBody() {
    const d = this.payload || {};
    const finalStage = d.final_stage || null;
    const released = d.final_stage_released_count ?? d.units_released ?? 0;
    const avail = d.total_available_components ?? 0;
    const stagesTot = d.total_operational_units ?? (d.unit_availability || []).length;
    const faulty = d.total_faulty_components ?? 0;
    const outputs = d.final_stage_outputs || [];
    const wcList = d.unit_availability || [];

    document.getElementById('prod-kpi-row').innerHTML = `
      <div class="bg-white border-2 border-emerald-200 rounded-2xl p-5 shadow-sm">
        <div class="text-xs font-bold text-emerald-800 uppercase">Released / Passed</div>
        <div class="text-3xl font-black text-emerald-700 mt-1">${released}</div>
        <div class="text-[10px] text-gray-500 mt-1">${finalStage ? `Final Stage: ${esc(finalStage.name)}` : 'No final stage'}</div>
      </div>
      <div class="bg-white border-2 border-indigo-200 rounded-2xl p-5 shadow-sm">
        <div class="text-xs font-bold text-indigo-800 uppercase">Available Components</div>
        <div class="text-3xl font-black text-indigo-700 mt-1">${avail}</div>
        <div class="text-[10px] text-gray-500 mt-1">Across all units</div>
      </div>
      <div class="bg-white border-2 border-slate-200 rounded-2xl p-5 shadow-sm">
        <div class="text-xs font-bold text-slate-600 uppercase">Operational Units</div>
        <div class="text-3xl font-black text-slate-900 mt-1">${stagesTot}</div>
        <div class="text-[10px] text-gray-500 mt-1">Configured stages</div>
      </div>
      <div class="bg-white border-2 border-rose-200 rounded-2xl p-5 shadow-sm">
        <div class="text-xs font-bold text-rose-800 uppercase">Faulty / Quarantined</div>
        <div class="text-3xl font-black text-rose-700 mt-1">${faulty}</div>
        <div class="text-[10px] text-gray-500 mt-1">Active defects</div>
      </div>`;

    document.getElementById('prod-final-root').innerHTML = `
      <div class="bg-white border border-emerald-200 rounded-2xl shadow-sm overflow-hidden">
        <div class="px-5 py-3.5 bg-gradient-to-r from-emerald-50 to-teal-50 border-b border-emerald-200 flex items-center justify-between">
          <h2 class="text-sm font-extrabold text-emerald-950">Final Products (Released &amp; Passed)${finalStage ? ` — ${esc(finalStage.name)}` : ''}</h2>
          <span class="px-2.5 py-0.5 rounded-full bg-white border border-emerald-200 text-[10px] font-mono font-bold text-emerald-800">${outputs.length} released</span>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full text-left border-collapse">
            <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
              <tr>
                <th class="px-4 py-2.5">Serial Number</th>
                <th class="px-4 py-2.5">Product Code</th>
                <th class="px-4 py-2.5">Product Name</th>
                <th class="px-4 py-2.5">Status</th>
                <th class="px-4 py-2.5">Recorded By</th>
                <th class="px-4 py-2.5">Recorded At</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-gray-100 text-xs">
              ${outputs.length === 0
                ? `<tr><td colspan="6" class="p-6 text-center text-gray-400 italic">No final released products recorded yet.</td></tr>`
                : outputs.map((o) => `
                  <tr class="hover:bg-emerald-50/40">
                    <td class="px-4 py-2.5 font-mono font-bold text-indigo-800">${esc(o.serial_number)}</td>
                    <td class="px-4 py-2.5 font-mono text-gray-700">${esc(o.product_code)}</td>
                    <td class="px-4 py-2.5 font-bold text-gray-900">${esc(o.product_name)}</td>
                    <td class="px-4 py-2.5"><span class="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-bold">${esc(o.status || 'AVAILABLE')}</span></td>
                    <td class="px-4 py-2.5 text-gray-600">${esc(o.created_by || '—')}</td>
                    <td class="px-4 py-2.5 text-gray-500">${StateStore.formatDate(o.created_at)}</td>
                  </tr>`).join('')}
            </tbody>
          </table>
        </div>
      </div>`;

    const wcHost = document.getElementById('prod-wc-root');
    wcHost.innerHTML = `
      <div class="bg-white border border-gray-200 rounded-2xl shadow-sm overflow-hidden">
        <button type="button" id="btn-prod-wc-toggle" class="w-full px-5 py-3.5 bg-slate-50 border-b border-gray-200 flex items-center justify-between text-left">
          <div class="flex items-center gap-2.5">
            <span class="text-xs font-bold text-gray-600">${this.wcExpanded ? '▼' : '▶'}</span>
            <h2 class="text-sm font-extrabold text-gray-900">Work Centers Status</h2>
            <span class="px-2 py-0.5 rounded-full bg-white border border-gray-200 text-[10px] font-mono font-bold text-gray-700">${wcList.length} work centers</span>
          </div>
          <span class="text-[10px] text-gray-500 font-semibold">${this.wcExpanded ? 'Click to collapse' : 'Click to expand'}</span>
        </button>
        ${this.wcExpanded ? `
          <div class="overflow-x-auto">
            <table class="w-full text-left border-collapse">
              <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
                <tr>
                  <th class="px-4 py-2.5">#</th>
                  <th class="px-4 py-2.5">Work Center</th>
                  <th class="px-4 py-2.5">Division</th>
                  <th class="px-4 py-2.5">Available</th>
                  <th class="px-4 py-2.5">In Progress / Reserved</th>
                  <th class="px-4 py-2.5">Faulty</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-gray-100 text-xs">
                ${wcList.map((r) => `
                  <tr class="${r.is_final_stage ? 'bg-emerald-50/40' : 'hover:bg-slate-50'}" title="${esc(r.description || '')}">
                    <td class="px-4 py-2.5 font-mono text-gray-500">${esc(r.order ?? r.sequence_num ?? '')}</td>
                    <td class="px-4 py-2.5 font-bold text-gray-900">
                      ${esc(r.name)}
                      <span class="font-mono text-[10px] text-gray-500 ml-1">(${esc(r.stage_key)})</span>
                      ${r.is_final_stage ? `<span class="ml-1.5 px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 border border-emerald-200 text-[9px] font-bold">🏁 Final Stage</span>` : ''}
                    </td>
                    <td class="px-4 py-2.5 text-gray-600">${esc(r.parent_name || '—')}</td>
                    <td class="px-4 py-2.5"><span class="px-2 py-0.5 rounded-full font-mono font-bold text-[10px] ${(r.available_count || 0) > 0 ? 'bg-emerald-50 text-emerald-700 border border-emerald-200' : 'bg-slate-100 text-slate-600'}">${r.available_count ?? 0}</span></td>
                    <td class="px-4 py-2.5 font-mono text-indigo-700 font-bold">${r.reserved_count ?? 0}</td>
                    <td class="px-4 py-2.5">${(r.faulty_count || 0) > 0 ? `<span class="px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 border border-rose-200 font-mono font-bold text-[10px]">${r.faulty_count}</span>` : `<span class="text-gray-300 font-mono">0</span>`}</td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>` : ''}
      </div>`;
    wcHost.querySelector('#btn-prod-wc-toggle')?.addEventListener('click', () => {
      this.wcExpanded = !this.wcExpanded;
      this._renderBody();
    });
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new ProductionPage().init();
});
