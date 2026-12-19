/**
 * ProcurementPage — Breadcrumb, .masar-page-banner PU switcher + Refresh,
 * 3 KPI cards (Open POs, Monthly Committed Spend, Pending CoC Inspections), and styled POs table.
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

export class ProcurementPage {
  constructor() {
    this.nav = new AppHeaderNav();
    this.activePu = null;
  }

  async init() {
    await this.nav.init();
    const main = document.querySelector('main');
    if (!main) return;
    main.innerHTML = `
      <div class="space-y-5">
        <div class="text-xs text-gray-500 flex items-center gap-2">
          <a href="index.html" class="hover:text-indigo-700 font-semibold">Main Page</a>
          <span>/</span>
          <span class="font-bold text-gray-900">Procurement</span>
        </div>
        <div class="masar-page-banner bg-white border border-gray-200 rounded-xl p-6 shadow-sm flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 class="text-xl font-extrabold text-gray-900" title="Track vendor purchase orders, committed spend, and incoming CoC inspections">📑 Procurement</h1>
            <p class="text-xs text-gray-500 mt-1">Manage supplier purchase orders, monthly spend, and pending deliveries.</p>
          </div>
          <div class="flex items-center gap-2">
            <div class="flex items-center gap-2 bg-slate-50 border border-gray-200 rounded-xl px-3 py-1.5">
              <span class="text-[10px] font-bold uppercase text-gray-400">PU</span>
              <select id="pu-gate-select" class="bg-transparent text-xs font-bold text-gray-800 focus:outline-none"></select>
            </div>
            <button type="button" id="btn-proc-refresh" class="px-3.5 py-2 bg-white border border-gray-300 hover:bg-gray-50 rounded-lg text-xs font-bold text-gray-700">↻ Refresh</button>
          </div>
        </div>
        <div id="proc-kpi-row" class="masar-card-grid grid grid-cols-1 md:grid-cols-3 gap-6"></div>
        <div id="proc-orders-root"></div>
      </div>`;
    document.getElementById('btn-proc-refresh')?.addEventListener('click', () => this.loadProcurement());

    await this.nav.resolvePuContext({
      headerSwitcherId: 'pu-gate-select',
      onSelect: async (pu) => {
        this.activePu = pu;
        await this.loadProcurement();
      },
    });
  }

  async loadProcurement() {
    if (!this.activePu) return;
    try {
      const res = await defaultServerClient.get(`/cards/procurement?pu_id=${encodeURIComponent(this.activePu.id)}`);
      const d = res.data || res;
      const openOrders = d.open_orders_count ?? 0;
      const spend = d.monthly_spend_usd ?? 0;
      const pendingCoc = d.pending_coc_inspections ?? d.pending_delivery_count ?? 0;
      const orders = d.orders || [];

      document.getElementById('proc-kpi-row').innerHTML = `
        <div class="bg-white border-2 border-indigo-200 rounded-2xl p-5 shadow-sm">
          <div class="text-xs font-bold text-indigo-800 uppercase">Open Purchase Orders</div>
          <div class="text-3xl font-black text-indigo-700 mt-1">${openOrders}</div>
        </div>
        <div class="bg-white border-2 border-emerald-200 rounded-2xl p-5 shadow-sm">
          <div class="text-xs font-bold text-emerald-800 uppercase">Monthly Committed Spend</div>
          <div class="text-3xl font-black text-emerald-700 mt-1">${StateStore.formatCurrency(spend, 'USD')}</div>
        </div>
        <div class="bg-white border-2 border-amber-200 rounded-2xl p-5 shadow-sm">
          <div class="text-xs font-bold text-amber-800 uppercase">Pending CoC Inspections</div>
          <div class="text-3xl font-black text-amber-700 mt-1">${pendingCoc}</div>
        </div>`;

      document.getElementById('proc-orders-root').innerHTML = `
        <div class="bg-white border border-gray-200 rounded-2xl shadow-sm overflow-hidden">
          <div class="px-5 py-3.5 bg-slate-50 border-b border-gray-200 flex items-center justify-between">
            <h2 class="text-sm font-extrabold text-gray-900">Purchase Orders</h2>
            <span class="px-2 py-0.5 rounded-full bg-white border border-gray-200 text-[10px] font-mono font-bold text-gray-600">${orders.length} orders</span>
          </div>
          <div class="overflow-x-auto">
            <table class="w-full text-left border-collapse">
              <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
                <tr>
                  <th class="px-4 py-2.5">PO Number</th>
                  <th class="px-4 py-2.5">Supplier Name</th>
                  <th class="px-4 py-2.5">Issued Date</th>
                  <th class="px-4 py-2.5">Total Amount</th>
                  <th class="px-4 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-gray-100 text-xs">
                ${orders.length === 0
                  ? `<tr><td colspan="5" class="p-6 text-center text-gray-400 italic">No purchase orders recorded for this Production Unit.</td></tr>`
                  : orders.map((po) => `
                    <tr class="hover:bg-slate-50/70">
                      <td class="px-4 py-2.5 font-mono font-bold text-indigo-800">${esc(po.po_number)}</td>
                      <td class="px-4 py-2.5 font-semibold text-gray-900">${esc(po.supplier_name || '—')}</td>
                      <td class="px-4 py-2.5 text-gray-600">${StateStore.formatDate(po.issued_date || po.created_at)}</td>
                      <td class="px-4 py-2.5 font-mono font-bold text-gray-900">${StateStore.formatCurrency(po.total_amount, po.currency || 'USD')}</td>
                      <td class="px-4 py-2.5"><span class="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-bold">${esc(po.status)}</span></td>
                    </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </div>`;
    } catch (err) {
      toast.show(`Failed to load procurement: ${err.message}`, 'error');
    }
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new ProcurementPage().init();
});
