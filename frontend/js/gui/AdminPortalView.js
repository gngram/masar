/**
 * AdminPortalView — Production Units governance dashboard & CRUD modals
 * (Server Admin & PU Admin portal). Extends GuiComponent.
 */
import { GuiComponent } from './GuiComponent.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { defaultStateStore } from '../core/StateStore.js';
import { ProductionUnit } from '../domain/ProductionUnit.js';
import { toast } from './ToastNotifier.js';

export class AdminPortalView extends GuiComponent {
  constructor(root, { modal, userManager, nav, onSelectPU, onSetBreadcrumbs, onShowSection } = {}) {
    super(root);
    this.client = defaultServerClient;
    this.stateStore = defaultStateStore;
    this.modal = modal;
    this.userManager = userManager;
    this.nav = nav;
    this.onSelectPU = onSelectPU;
    this.onSetBreadcrumbs = onSetBreadcrumbs;
    this.onShowSection = onShowSection;
    this.productionUnits = [];
  }

  render() {
    return this.loadProductionUnits();
  }

  async loadProductionUnits() {
    const isServerAdmin = this.userManager.isServerAdmin();
    const isPUAdmin = this.userManager.isPUAdmin();
    if (!isServerAdmin && !isPUAdmin) return;
    this.onShowSection?.('admin');
    sessionStorage.removeItem('masar_selected_pu');
    this.onSetBreadcrumbs?.([
      { label: isServerAdmin ? 'Server Admin Governance' : 'PU Admin Portal' },
    ]);

    const area = this.root || document.getElementById('admin-content-area');
    if (!area) return;
    area.innerHTML = `
      <div class="p-10 text-center text-xs text-gray-500">
        <div class="inline-block w-6 h-6 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mb-2"></div>
        <div>Loading production facilities...</div>
      </div>`;

    try {
      const rawPus = isServerAdmin ? await ProductionUnit.listAll() : await ProductionUnit.listMine();
      const pus = isServerAdmin ? rawPus : rawPus.filter((pu) => this.userManager.isPUAdmin(pu.id));
      this.productionUnits = pus;
      if (this.nav) {
        this.nav.productionUnits = pus;
        this.nav.renderTopNav();
      }
      const esc = (v) => this.escapeHtml(v);

      area.innerHTML = `
        <div class="masar-page-banner bg-white border border-gray-200 rounded-xl p-6 shadow-sm flex flex-wrap items-center justify-between gap-4">
          <div>
            <div class="flex items-center space-x-2 mb-1">
              <span class="px-2.5 py-0.5 bg-slate-900 text-teal-300 rounded text-[11px] font-mono font-bold uppercase">
                ${isServerAdmin ? 'Dedicated Portal' : 'PU Admin Portal'}
              </span>
              <span class="text-xs text-gray-400">·</span>
              <span class="px-2 py-0.5 bg-indigo-50 text-indigo-800 border border-indigo-200 rounded-full text-[11px] font-bold">
                Total Facilities: ${pus.length}
              </span>
            </div>
            <h1 class="text-xl font-extrabold text-gray-900">Production Units</h1>
            <p class="text-xs text-gray-500 mt-1">
              ${isServerAdmin
                ? 'Manage manufacturing facilities, customize workflows & BoMs, and govern user assignments.'
                : 'Manage personnel, review traceability status, and customize assigned production units.'}
            </p>
          </div>
          <div class="flex items-center gap-2">
            <button type="button" id="btn-refresh-pus" class="px-3.5 py-2 bg-white border border-gray-300 hover:bg-gray-50 rounded-lg text-xs font-bold text-gray-700">
              🔄 Refresh
            </button>
            ${isServerAdmin ? `
              <button type="button" id="btn-add-pu" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm">
                + Add Production Unit
              </button>` : ''}
          </div>
        </div>

        <div class="masar-card-grid grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8 mt-6">
          ${pus.length === 0
            ? `<div class="col-span-full p-10 bg-white border border-dashed border-gray-300 rounded-2xl text-center text-xs text-gray-500">
                 No Production Units configured yet.${isServerAdmin ? ' Click "+ Add Production Unit" to provision your first facility.' : ''}
               </div>`
            : pus
                .map(
                  (pu) => `
              <div class="bg-white border border-gray-200 rounded-2xl p-6 shadow-sm hover:shadow-md transition-all flex flex-col justify-between min-h-[210px]">
                <div>
                  <div class="flex flex-wrap items-start justify-between gap-2 mb-3">
                    <span class="px-2.5 py-1 rounded-md bg-slate-900 text-emerald-300 font-mono text-[11px] font-bold min-w-0 max-w-full break-all" title="${esc(pu.code)}">
                      ${esc(pu.code)}
                    </span>
                    <div class="flex items-center gap-1.5 shrink-0">
                      <span class="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-bold whitespace-nowrap">
                        👥 ${pu.userCount ?? 0} Users
                      </span>
                      ${isServerAdmin ? `
                        <button type="button" data-edit-pu="${esc(pu.id)}" class="p-1 text-gray-400 hover:text-indigo-700 rounded hover:bg-indigo-50 shrink-0" title="Edit Production Unit" aria-label="Edit Production Unit ${esc(pu.code)}">✏️</button>
                        <button type="button" data-del-pu="${esc(pu.id)}" class="p-1 text-gray-400 hover:text-rose-700 rounded hover:bg-rose-50 shrink-0" title="Delete Production Unit" aria-label="Delete Production Unit ${esc(pu.code)}">🗑️</button>` : ''}
                    </div>
                  </div>
                  <h3 class="text-base font-extrabold text-gray-900 mb-1">${esc(pu.name)}</h3>
                  <p class="text-xs text-gray-500 line-clamp-2">${esc(pu.description || 'Dedicated manufacturing traceability facility.')}</p>
                </div>
                <div class="grid grid-cols-3 gap-2 pt-4 mt-4 border-t border-gray-100 text-[11px] font-bold">
                  <a href="pipeline.html?pu=${encodeURIComponent(pu.id)}"
                     data-set-active-pu="${esc(pu.id)}"
                     data-set-active-name="${esc(pu.name)}"
                     class="py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-center transition-colors">
                    ⚡ Trace
                  </a>
                  <a href="settings.html?pu=${encodeURIComponent(pu.id)}"
                     data-set-active-pu="${esc(pu.id)}"
                     data-set-active-name="${esc(pu.name)}"
                     class="py-2 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 text-center transition-colors">
                    ⚙️ Customize
                  </a>
                  <button type="button" data-team-pu="${esc(pu.id)}"
                          class="py-2 rounded-lg bg-teal-50 hover:bg-teal-100 text-teal-800 border border-teal-200 text-center transition-colors">
                    👥 Team
                  </button>
                </div>
              </div>`
                )
                .join('')}
        </div>`;

      this.on(area.querySelector('#btn-refresh-pus'), 'click', () => this.loadProductionUnits());
      this.on(area.querySelector('#btn-add-pu'), 'click', () => this.openAddPUModal());
      area.querySelectorAll('[data-set-active-pu]').forEach((a) => {
        this.on(a, 'click', () => {
          this.stateStore.setActivePuId(a.dataset.setActivePu);
          sessionStorage.setItem('masar_active_pu_name', a.dataset.setActiveName || '');
        });
      });
      area.querySelectorAll('[data-team-pu]').forEach((b) => {
        this.on(b, 'click', () => {
          const pu = pus.find((p) => String(p.id) === String(b.dataset.teamPu));
          if (pu) this.onSelectPU?.(pu);
        });
      });
      area.querySelectorAll('[data-edit-pu]').forEach((b) => {
        this.on(b, 'click', () => {
          const pu = pus.find((p) => String(p.id) === String(b.dataset.editPu));
          if (pu) this.openEditPUModal(pu);
        });
      });
      area.querySelectorAll('[data-del-pu]').forEach((b) => {
        this.on(b, 'click', () => {
          const pu = pus.find((p) => String(p.id) === String(b.dataset.delPu));
          if (pu) this.openDeletePUModal(pu);
        });
      });
    } catch (err) {
      area.innerHTML = `
        <div class="p-8 bg-rose-50 border border-rose-200 rounded-xl text-center space-y-3">
          <div class="text-sm font-bold text-rose-800">Failed to load Production Units: ${this.escapeHtml(err.message)}</div>
          <button type="button" id="btn-retry-pus" class="px-4 py-2 bg-rose-600 text-white rounded-lg text-xs font-bold">Retry</button>
        </div>`;
      this.on(area.querySelector('#btn-retry-pus'), 'click', () => this.loadProductionUnits());
    }
  }

  openAddPUModal() {
    this.modal.open(
      '🏭 Add Production Unit',
      `
        <div id="pu-form-err" class="hidden mb-3 p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 text-xs font-semibold"></div>
        <form id="form-add-pu" class="space-y-3.5 text-xs">
          <div>
            <label class="block font-bold text-gray-700 mb-1">Unit Code * <span class="text-[10px] font-normal text-gray-400">(auto-uppercase)</span></label>
            <input type="text" id="new-pu-code" required maxlength="64" placeholder="e.g. PU_OPTICS" class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono uppercase">
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Display Name *</label>
            <input type="text" id="new-pu-name" required maxlength="255" placeholder="e.g. Precision Optics Line" class="w-full px-3 py-2 border border-gray-300 rounded-lg">
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Description</label>
            <textarea id="new-pu-desc" rows="2" placeholder="Optional facility description..." class="w-full px-3 py-2 border border-gray-300 rounded-lg"></textarea>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" id="btn-save-new-pu" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-bold">Create Production Unit</button>
          </div>
        </form>`,
      { maxWidth: 'max-w-md' }
    );
    const body = this.modal.body;
    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    const codeInp = document.getElementById('new-pu-code');
    codeInp?.addEventListener('input', () => { codeInp.value = codeInp.value.toUpperCase(); });
    setTimeout(() => codeInp?.focus(), 40);
    document.getElementById('form-add-pu')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const errEl = document.getElementById('pu-form-err');
      const btn = document.getElementById('btn-save-new-pu');
      errEl.classList.add('hidden');
      btn.disabled = true;
      btn.textContent = 'Creating...';
      try {
        await this.client.post('/auth/production-units', {
          code: codeInp.value.trim().toUpperCase(),
          name: document.getElementById('new-pu-name').value.trim(),
          description: document.getElementById('new-pu-desc').value.trim(),
        });
        toast.show('Production Unit created.', 'success');
        this.modal.close();
        if (this.nav) await this.nav.loadProductionUnits();
        await this.loadProductionUnits();
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      } finally {
        btn.disabled = false;
        btn.textContent = 'Create Production Unit';
      }
    });
  }

  openEditPUModal(pu) {
    const esc = (v) => this.escapeHtml(v);
    this.modal.open(
      `✏️ Edit Production Unit — ${pu.code}`,
      `
        <div id="edit-pu-err" class="hidden mb-3 p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 text-xs font-semibold"></div>
        <form id="form-edit-pu" class="space-y-3.5 text-xs">
          <div>
            <label class="block font-bold text-gray-700 mb-1">Unit Code *</label>
            <input type="text" id="edit-pu-code" required maxlength="64" value="${esc(pu.code)}" class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono uppercase">
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Display Name *</label>
            <input type="text" id="edit-pu-name" required maxlength="255" value="${esc(pu.name)}" class="w-full px-3 py-2 border border-gray-300 rounded-lg">
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Description</label>
            <textarea id="edit-pu-desc" rows="2" class="w-full px-3 py-2 border border-gray-300 rounded-lg">${esc(pu.description || '')}</textarea>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" id="btn-save-edit-pu" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold">Save Changes</button>
          </div>
        </form>`,
      { maxWidth: 'max-w-md' }
    );
    const body = this.modal.body;
    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    const codeInp = document.getElementById('edit-pu-code');
    codeInp?.addEventListener('input', () => { codeInp.value = codeInp.value.toUpperCase(); });
    document.getElementById('form-edit-pu')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const errEl = document.getElementById('edit-pu-err');
      const btn = document.getElementById('btn-save-edit-pu');
      errEl.classList.add('hidden');
      btn.disabled = true;
      btn.textContent = 'Saving...';
      try {
        await this.client.put(`/auth/production-units/${pu.id}`, {
          code: codeInp.value.trim().toUpperCase(),
          name: document.getElementById('edit-pu-name').value.trim(),
          description: document.getElementById('edit-pu-desc').value.trim(),
        });
        toast.show('Production Unit updated.', 'success');
        this.modal.close();
        if (this.nav) await this.nav.loadProductionUnits();
        await this.loadProductionUnits();
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      } finally {
        btn.disabled = false;
        btn.textContent = 'Save Changes';
      }
    });
  }

  openDeletePUModal(pu) {
    const esc = (v) => this.escapeHtml(v);
    this.modal.open(
      '🗑️ Delete Production Unit',
      `
        <div class="space-y-4 text-xs">
          <div class="p-3 bg-amber-50 border border-amber-300 rounded-xl text-amber-900">
            <strong>⚠️ Warning:</strong> Deleting <strong>${esc(pu.name)} (${esc(pu.code)})</strong> permanently removes all Divisions, Work Centers, BoM definitions, recorded parameters, component history, and role assignments linked to this facility.
          </div>
          <div id="del-pu-err" class="hidden p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 font-semibold"></div>
          <div class="flex justify-end gap-2 pt-2 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="button" id="btn-confirm-del-pu" class="px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white rounded-lg font-bold">Delete Permanently</button>
          </div>
        </div>`,
      { maxWidth: 'max-w-md' }
    );
    const body = this.modal.body;
    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    document.getElementById('btn-confirm-del-pu')?.addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      const errEl = document.getElementById('del-pu-err');
      errEl.classList.add('hidden');
      btn.disabled = true;
      btn.textContent = 'Deleting...';
      try {
        await this.client.delete(`/auth/production-units/${pu.id}`);
        toast.show(`Deleted ${pu.code}`, 'success');
        this.modal.close();
        if (this.nav) await this.nav.loadProductionUnits();
        await this.loadProductionUnits();
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
        btn.disabled = false;
        btn.textContent = 'Delete Permanently';
      }
    });
  }
}
