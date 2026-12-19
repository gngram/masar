/**
 * StockPage — Cleanroom Inventory Stock with Breadcrumb, .masar-page-banner PU switcher + Refresh,
 * 3 KPI cards (Procured, Good Tested OK, Faulty), and 3 collapsible gradient accordion tables.
 */
import { AppHeaderNav } from '../gui/AppHeaderNav.js';
import { StockStatus } from '../domain/Status.js';
import { toast } from '../gui/ToastNotifier.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class StockPage {
  constructor() {
    this.nav = new AppHeaderNav();
    this.activePu = null;
    this.items = [];
    this.openCats = new Set(['procured', 'good', 'faulty']);
  }

  async init() {
    await this.nav.init();
    const main = document.querySelector('main');
    if (!main) return;
    main.innerHTML = `<div id="stock-app-root" class="space-y-5"></div>`;
    const root = document.getElementById('stock-app-root');
    this._renderChrome(root);
    await this.nav.resolvePuContext({
      headerSwitcherId: 'pu-gate-select',
      onSelect: async (pu) => {
        this.activePu = pu;
        await this.loadStock();
      },
    });
  }

  _renderChrome(root) {
    root.innerHTML = `
      <div class="text-xs text-gray-500 flex items-center gap-2">
        <a href="index.html" class="hover:text-indigo-700 font-semibold">Main Page</a>
        <span>/</span>
        <span class="font-bold text-gray-900">Stock</span>
      </div>
      <div class="masar-page-banner bg-white border border-gray-200 rounded-xl p-6 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 class="text-xl font-extrabold text-gray-900" title="Cleanroom stock levels grouped by incoming, verified OK, and faulty items">📦 Cleanroom Inventory Stock</h1>
          <p class="text-xs text-gray-500 mt-1">Monitor received lots, verified components, and quarantined items.</p>
        </div>
        <div class="flex items-center gap-2">
          <div class="flex items-center gap-2 bg-slate-50 border border-gray-200 rounded-xl px-3 py-1.5">
            <span class="text-[10px] font-bold uppercase text-gray-400">PU</span>
            <select id="pu-gate-select" class="bg-transparent text-xs font-bold text-gray-800 focus:outline-none"></select>
          </div>
          <button type="button" id="btn-stock-refresh" class="px-3.5 py-2 bg-white border border-gray-300 hover:bg-gray-50 rounded-lg text-xs font-bold text-gray-700">↻ Refresh</button>
        </div>
      </div>
      <div id="stock-kpi-row" class="masar-card-grid grid grid-cols-1 md:grid-cols-3 gap-6"></div>
      <div id="stock-accordions-root" class="space-y-4"></div>`;
    document.getElementById('btn-stock-refresh')?.addEventListener('click', () => this.loadStock());
  }

  async loadStock() {
    if (!this.activePu) return;
    try {
      const status = await StockStatus.fetch(this.activePu.id);
      this.items = status.items || [];
      this._renderBody();
    } catch (err) {
      toast.show(`Failed to load stock: ${err.message}`, 'error');
    }
  }

  _bucket(item) {
    const cat = String(item.category || '').toUpperCase();
    const st = String(item.status || '').toUpperCase();
    if (cat.includes('FAULTY') || cat.includes('QUARANTINE') || st.includes('FAULTY') || st.includes('QUARANTINE')) return 'faulty';
    if (cat === 'GOOD' || cat.includes('TESTED OK')) return 'good';
    return 'procured';
  }

  _renderBody() {
    const groups = { procured: [], good: [], faulty: [] };
    this.items.forEach((it) => groups[this._bucket(it)].push(it));

    document.getElementById('stock-kpi-row').innerHTML = `
      <div class="bg-white border-2 border-blue-200 rounded-2xl p-5 shadow-sm" title="Materials received in warehouse">
        <div class="text-xs font-bold text-blue-800 uppercase tracking-wider">📥 Procured</div>
        <div class="text-3xl font-black text-slate-900 mt-1">${groups.procured.length}</div>
      </div>
      <div class="bg-white border-2 border-emerald-200 rounded-2xl p-5 shadow-sm" title="Verified & cleanroom compliant">
        <div class="text-xs font-bold text-emerald-800 uppercase tracking-wider">✅ Good (Tested OK)</div>
        <div class="text-3xl font-black text-emerald-700 mt-1">${groups.good.length}</div>
      </div>
      <div class="bg-white border-2 border-rose-200 rounded-2xl p-5 shadow-sm" title="Defective / quarantined units">
        <div class="text-xs font-bold text-rose-800 uppercase tracking-wider">⚠️ Faulty</div>
        <div class="text-3xl font-black text-rose-700 mt-1">${groups.faulty.length}</div>
      </div>`;

    const defs = [
      { key: 'procured', title: '📥 Procured Materials', header: 'from-blue-50 to-sky-50 border-blue-200 text-blue-950' },
      { key: 'good', title: '✅ Good (Tested OK)', header: 'from-emerald-50 to-teal-50 border-emerald-200 text-emerald-950' },
      { key: 'faulty', title: '⚠️ Faulty / Quarantined', header: 'from-rose-50 to-amber-50 border-rose-200 text-rose-950' },
    ];

    const host = document.getElementById('stock-accordions-root');
    host.innerHTML = defs
      .map((d) => {
        const list = groups[d.key];
        const open = this.openCats.has(d.key);
        const rows = list.length === 0
          ? `<tr><td colspan="6" class="p-6 text-center text-xs text-gray-400 italic">No items in this category.</td></tr>`
          : list
              .map((it) => {
                const sns = Array.isArray(it.serial_numbers) ? it.serial_numbers.join(', ') : (it.serial_number || '—');
                const isGood = String(it.status || '').toUpperCase() === 'AVAILABLE' || String(it.status || '').toUpperCase() === 'GOOD';
                return `
                  <tr class="hover:bg-slate-50/70 border-b border-gray-100 text-xs">
                    <td class="px-4 py-2.5 font-mono font-bold text-indigo-800">${esc(it.item_code)}</td>
                    <td class="px-4 py-2.5 font-bold text-gray-900">${esc(it.name)}</td>
                    <td class="px-4 py-2.5 font-mono text-[11px] text-gray-600 max-w-[200px] truncate" title="${esc(sns)}">${esc(sns || '—')}</td>
                    <td class="px-4 py-2.5 text-gray-600">${esc(it.storage_location || '—')}</td>
                    <td class="px-4 py-2.5 font-mono text-gray-600">${esc(it.batch_lot_number || '—')}</td>
                    <td class="px-4 py-2.5">
                      <span class="px-2 py-0.5 rounded-full text-[10px] font-bold border ${isGood ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-amber-50 text-amber-800 border-amber-200'}">${esc(it.status)}</span>
                    </td>
                  </tr>`;
              })
              .join('');

        return `
          <div class="border rounded-2xl overflow-hidden bg-white shadow-sm ${d.header.split(' ').find((c) => c.startsWith('border-'))}">
            <button type="button" data-st-toggle="${d.key}" class="w-full px-5 py-3.5 bg-gradient-to-r ${d.header} flex items-center justify-between text-left">
              <div class="flex items-center gap-2.5">
                <span class="text-xs font-bold">${open ? '▼' : '▶'}</span>
                <span class="text-sm font-extrabold">${d.title}</span>
                <span class="px-2 py-0.5 rounded-full bg-white border text-[10px] font-mono font-bold">${list.length}</span>
              </div>
              <span class="text-[10px] font-semibold opacity-70">${open ? 'Click to collapse' : 'Click to expand'}</span>
            </button>
            ${open ? `
              <div class="overflow-x-auto">
                <table class="w-full text-left border-collapse">
                  <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
                    <tr>
                      <th class="px-4 py-2.5">Item Code</th>
                      <th class="px-4 py-2.5">Product / Component Name</th>
                      <th class="px-4 py-2.5">Serial Numbers</th>
                      <th class="px-4 py-2.5">Storage Location</th>
                      <th class="px-4 py-2.5">Batch / Lot</th>
                      <th class="px-4 py-2.5">Status</th>
                    </tr>
                  </thead>
                  <tbody>${rows}</tbody>
                </table>
              </div>` : ''}
          </div>`;
      })
      .join('');

    host.querySelectorAll('[data-st-toggle]').forEach((b) => {
      b.addEventListener('click', () => {
        const k = b.dataset.stToggle;
        if (this.openCats.has(k)) this.openCats.delete(k);
        else this.openCats.add(k);
        this._renderBody();
      });
    });
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new StockPage().init();
});
