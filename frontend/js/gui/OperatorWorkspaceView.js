/**
 * OperatorWorkspaceView — Multi-PU selector cards and assigned Work Centers grid
 * (with WIP / Done / Faulty KPIs). Extends GuiComponent.
 */
import { GuiComponent } from './GuiComponent.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { defaultStateStore, StateStore } from '../core/StateStore.js';
import { ProductionUnit } from '../domain/ProductionUnit.js';

export class OperatorWorkspaceView extends GuiComponent {
  constructor(root, { userManager, nav, onShowSection } = {}) {
    super(root);
    this.client = defaultServerClient;
    this.stateStore = defaultStateStore;
    this.userManager = userManager;
    this.nav = nav;
    this.onShowSection = onShowSection;
    this.productionUnits = [];
  }

  render() {
    return this.loadTenantUnits();
  }

  async loadTenantUnits({ forceSelect = false } = {}) {
    let pus = [];
    try {
      pus = await ProductionUnit.listMine();
    } catch {
      pus = [];
    }
    this.productionUnits = pus;

    if (pus.length === 1 && !forceSelect) {
      await this.openOperatorWorkspace(pus[0]);
      return;
    }

    this.onShowSection?.('puSelect');
    const badge = document.getElementById('pu-selection-count-badge');
    if (badge) badge.textContent = `${pus.length} Production ${pus.length === 1 ? 'Line' : 'Lines'} Assigned`;

    const grid = document.getElementById('pu-selection-cards-grid');
    if (!grid) return;
    if (pus.length === 0) {
      grid.innerHTML = `
        <div class="col-span-full p-10 bg-white border border-dashed border-gray-300 rounded-2xl text-center text-xs text-gray-500">
          No Production Units are assigned to your account. Contact an administrator.
        </div>`;
      return;
    }

    const esc = (v) => this.escapeHtml(v);
    const isAdmin = this.userManager.isServerAdmin();
    grid.innerHTML = pus
      .map((pu) => {
        const isPuAdm = this.userManager.isPUAdmin(pu.id);
        return `
          <div class="bg-white border border-gray-200 rounded-2xl p-6 shadow-sm hover:shadow-md transition-all flex flex-col justify-between min-h-[210px]">
            <div>
              <div class="flex items-center justify-between gap-2 mb-3">
                <span class="px-2.5 py-1 rounded-md bg-slate-900 text-emerald-300 font-mono text-[11px] font-bold">${esc(pu.code)}</span>
                <span class="px-2 py-0.5 rounded-full text-[10px] font-bold ${isAdmin || isPuAdm ? 'bg-amber-50 text-amber-800 border border-amber-200' : 'bg-indigo-50 text-indigo-800 border border-indigo-200'}">
                  ${isAdmin ? '👑 Server Admin' : isPuAdm ? '🔑 PU Admin' : 'Operator'}
                </span>
              </div>
              <h3 class="text-base font-extrabold text-gray-900 mb-1">${esc(pu.name)}</h3>
              <p class="text-xs text-gray-500 line-clamp-2">${esc(pu.description || 'Assigned manufacturing traceability workspace.')}</p>
            </div>
            <div class="space-y-3 pt-4 mt-4 border-t border-gray-100">
              <div class="flex items-center justify-between text-[11px] text-gray-500">
                <span>🏭 ${pu.userCount ?? 0} Enrolled Users</span>
                <span class="flex items-center gap-1.5 font-semibold text-emerald-700">
                  <span class="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>Operational
                </span>
              </div>
              <div class="flex items-center gap-2">
                <button type="button" data-enter-pu="${esc(pu.id)}" class="flex-1 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm">
                  Open Workspace →
                </button>
                ${isAdmin || isPuAdm ? `<a href="settings.html?pu=${encodeURIComponent(pu.id)}" class="px-3 py-2 bg-slate-100 hover:bg-slate-200 text-slate-800 rounded-lg text-xs font-bold">⚙️</a>` : ''}
              </div>
            </div>
          </div>`;
      })
      .join('');

    grid.querySelectorAll('[data-enter-pu]').forEach((b) => {
      this.on(b, 'click', () => {
        const pu = pus.find((p) => String(p.id) === String(b.dataset.enterPu));
        if (pu) this.openOperatorWorkspace(pu);
      });
    });
  }

  async openOperatorWorkspace(pu) {
    this.onShowSection?.('operator');
    this.stateStore.setActivePuId(pu.id);
    sessionStorage.setItem('masar_active_pu_name', pu.name || pu.code);
    if (this.nav) this.nav.renderTopNav();

    const activeEl = document.getElementById('tenant-breadcrumb-active-pu');
    if (activeEl) activeEl.textContent = `${pu.name} (${pu.code})`;

    const host = this.root || document.getElementById('section-my-assigned-workstations');
    if (!host) return;
    const esc = (v) => this.escapeHtml(v);
    host.innerHTML = `
      <div class="p-10 text-center text-xs text-gray-500">
        <div class="inline-block w-6 h-6 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mb-2"></div>
        <div>Loading assigned workstations...</div>
      </div>`;

    try {
      const [stRes, prodRes] = await Promise.all([
        this.client.get(`/auth/production-units/${pu.id}/stages`),
        this.client.get(`/cards/production-status?pu_id=${encodeURIComponent(pu.id)}`).catch(() => ({ data: {} })),
      ]);
      const allStages = stRes.stages || stRes.data || [];
      const unitStats = new Map();
      (prodRes.data?.unit_availability || []).forEach((row) => {
        unitStats.set(String(row.stage_key).toUpperCase(), row);
      });
      const assigned = allStages.filter(
        (s) => !s.is_division && String(s.unit_category || '').toUpperCase() !== 'DIVISION' && (s.can_work || this.userManager.canWorkInWorkCenter(s, pu.id))
      );

      if (assigned.length === 0) {
        host.innerHTML = `
          <div class="masar-page-banner-dark bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 text-white rounded-2xl p-8 shadow-md">
            <h2 class="text-lg font-extrabold">No Pipeline Workstations Assigned</h2>
            <p class="text-xs text-slate-300 mt-1">Ask your Production Unit Administrator to assign one or more Work Centers in ${esc(pu.name)}.</p>
          </div>`;
        return;
      }

      const cardsHtml = assigned
        .map((s) => {
          const stat = unitStats.get(String(s.stage_key).toUpperCase()) || {};
          const pathLabel = s.parent_stage_key
            ? `${s.parent_stage_key}.${s.stage_key}`.toLowerCase()
            : s.stage_key.toLowerCase();
          return `
            <div class="bg-white border border-gray-200 rounded-2xl p-5 shadow-sm hover:shadow-md transition-all flex flex-col justify-between min-h-[195px]">
              <div>
                <div class="flex items-center justify-between gap-2 mb-2.5">
                  <span class="px-2 py-0.5 rounded bg-indigo-50 text-indigo-800 border border-indigo-200 font-mono text-[10px] font-bold">📍 ${esc(pathLabel)}</span>
                  <span class="text-sm">${StateStore.getStageIcon(s.stage_key, s.stage_role)}</span>
                </div>
                <h3 class="text-sm font-extrabold text-gray-900 mb-3">${esc(s.name)}</h3>
                <div class="grid grid-cols-3 gap-2 text-center bg-slate-50 border border-slate-100 rounded-xl p-2.5">
                  <div>
                    <div class="text-base font-black text-indigo-700">${stat.reserved_count ?? 0}</div>
                    <div class="text-[9px] font-bold uppercase text-gray-400">WIP</div>
                  </div>
                  <div>
                    <div class="text-base font-black text-emerald-700">${stat.available_count ?? 0}</div>
                    <div class="text-[9px] font-bold uppercase text-gray-400">Done</div>
                  </div>
                  <div>
                    <div class="text-base font-black text-rose-700">${stat.faulty_count ?? 0}</div>
                    <div class="text-[9px] font-bold uppercase text-gray-400">Faulty</div>
                  </div>
                </div>
              </div>
              <a href="stage.html?stage=${encodeURIComponent(s.stage_key)}&pu=${encodeURIComponent(pu.id)}"
                 class="mt-4 w-full py-2.5 rounded-xl bg-slate-900 hover:bg-indigo-600 text-white text-xs font-bold text-center transition-colors block">
                ⚡ Enter Workstation →
              </a>
            </div>`;
        })
        .join('');

      host.innerHTML = `
        <div class="masar-page-banner-dark bg-gradient-to-r from-slate-900 via-indigo-950 to-teal-900 text-white rounded-2xl p-6 shadow-md flex flex-wrap items-center justify-between gap-4">
          <div>
            <div class="text-[11px] font-mono uppercase tracking-wider text-teal-300 font-bold mb-1">${esc(pu.code)}</div>
            <h1 class="text-xl font-extrabold">My Assigned Workstations</h1>
            <p class="text-xs text-slate-300 mt-0.5">Select an authorized Work Center below to operate or view status.</p>
          </div>
          <span class="px-3 py-1 rounded-full bg-white/10 border border-white/20 text-xs font-mono font-bold text-emerald-300">
            ${assigned.length} Assigned
          </span>
        </div>
        <div class="masar-card-grid grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8">
          ${cardsHtml}
        </div>`;
    } catch (err) {
      host.innerHTML = `<div class="p-6 bg-rose-50 border border-rose-200 rounded-xl text-xs font-bold text-rose-700">Failed to load workstations: ${esc(err.message)}</div>`;
    }
  }
}
