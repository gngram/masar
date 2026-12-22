/**
 * SettingsPage — Production Unit Customization Studio.
 * Left vertical tab rail:
 *   1. Divisions & Work Centers (WorkUnitHierarchyView <-> full-page WorkUnitEditorView)
 *   2. Bill of Materials (BomCatalogView with Traced/Untraced accordions + CSV import)
 *   3. Recorded Parameters (ParameterCatalogView with 6-type accordion + CSV import)
 * Supports URL deep-links: ?pu=<id>&tab=stages|bom|parameters&edit=<stageIdOrKey>
 */
import { defaultServerClient } from '../core/ServerClient.js';
import { defaultUserManager } from '../core/UserManager.js';
import { defaultStateStore } from '../core/StateStore.js';
import { AppHeaderNav } from '../gui/AppHeaderNav.js';
import { CsvImportModal } from '../gui/CsvImportModal.js';
import { WorkUnitHierarchyView } from '../gui/WorkUnitHierarchyView.js';
import { WorkUnitEditorView } from '../gui/WorkUnitEditorView.js';
import { BomCatalogView } from '../gui/BomCatalogView.js';
import { ParameterCatalogView } from '../gui/ParameterCatalogView.js';
import { StageConfigService } from '../services/StageConfigService.js';
import { ModalDialog } from '../gui/ModalDialog.js';
import { toast } from '../gui/ToastNotifier.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class SettingsPage {
  constructor() {
    this.client = defaultServerClient;
    this.userManager = defaultUserManager;
    this.stateStore = defaultStateStore;
    this.nav = new AppHeaderNav();
    this.csvModal = new CsvImportModal();
    this.activePu = null;
    this.activeTab = 'stages';
    this.stages = [];
    this.bomComponents = [];
    this.parameters = [];
    this.editingUnit = null;
    this.creatingUnit = false;
    this.returnParentDivision = null;
    this.activeView = null;
  }

  async init() {
    await this.nav.init();
    const params = new URLSearchParams(window.location.search);
    const reqTab = (params.get('tab') || 'stages').toLowerCase();
    this.activeTab = reqTab === 'properties' ? 'parameters' : (['stages', 'bom', 'parameters'].includes(reqTab) ? reqTab : 'stages');
    this._pendingEditKey = params.get('edit') || '';

    const root = document.getElementById('settings-app-root');
    if (!root) return;

    if (!this.userManager.isServerAdmin() && !this.userManager.isPUAdmin()) {
      root.innerHTML = this._renderAccessDenied('Administrator privileges are required to access Production Unit customization.');
      return;
    }

    this._renderShell(root);
    await this.nav.resolvePuContext({
      headerSwitcherId: 'pu-switcher-select',
      onSelect: async (pu) => {
        this.activePu = pu;
        this.editingUnit = null;
        this.creatingUnit = false;
        this.returnParentDivision = null;
        this._updateBanner();
        if (!this.userManager.isServerAdmin() && !this.userManager.isPUAdmin(pu.id)) {
          const host = document.getElementById('settings-pane-host');
          if (host) {
            host.innerHTML = this._renderAccessDenied(`You do not have administrator privileges for ${pu.name || pu.code}.`);
          }
          return;
        }
        await this.reloadAll();
        if (this._pendingEditKey) {
          const target = this.stages.find(
            (s) => String(s.id) === this._pendingEditKey || String(s.stage_key).toUpperCase() === this._pendingEditKey.toUpperCase()
          );
          this._pendingEditKey = '';
          if (target) {
            this.activeTab = 'stages';
            this.editingUnit = target;
            this._renderTabButtons();
            this._renderActivePane();
          }
        }
      },
    });
  }

  _renderAccessDenied(message) {
    return `
      <div class="bg-white border border-rose-200 rounded-2xl p-8 shadow-sm text-center max-w-xl mx-auto mt-6 space-y-4">
        <div class="text-4xl">🔒</div>
        <h1 class="text-lg font-extrabold text-gray-900">Administrator Access Required</h1>
        <p class="text-xs text-gray-600">${esc(message)}</p>
        <div>
          <a href="index.html" class="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold shadow-sm">
            ← Return to Main Page
          </a>
        </div>
      </div>`;
  }

  _renderShell(root) {
    root.innerHTML = `
      <div class="space-y-5">
        <div class="text-xs text-gray-500 flex items-center gap-2">
          <a href="index.html" class="hover:text-indigo-700 font-semibold">Main Page</a>
          <span>/</span>
          <span id="breadcrumb-pu-name" class="font-bold text-gray-900">Customize Line</span>
        </div>

        <div class="masar-page-banner bg-white border border-gray-200 rounded-xl p-6 shadow-sm flex flex-wrap items-center justify-between gap-4">
          <div class="min-w-0">
            <div class="flex items-center gap-2.5 flex-wrap">
              <span class="text-2xl">🏭</span>
              <h1 id="settings-pu-title" class="text-xl font-extrabold text-gray-900">Customize Line</h1>
              <span id="settings-pu-code" class="px-2.5 py-0.5 bg-slate-900 text-emerald-300 rounded font-mono text-[11px] font-bold">—</span>
            </div>
            <p id="settings-pu-desc" class="text-xs text-gray-500 mt-1">Configure Divisions, Work Centers, Bill of Materials, and Recorded Parameters.</p>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <div class="flex items-center gap-2 bg-slate-50 border border-gray-200 rounded-xl px-3 py-1.5">
              <span class="text-[10px] font-bold uppercase text-gray-400">Active Line</span>
              <select id="pu-switcher-select" class="bg-transparent text-xs font-bold text-gray-800 focus:outline-none"></select>
            </div>
            <button type="button" id="btn-settings-refresh" class="px-3.5 py-2 bg-white border border-gray-300 hover:bg-gray-50 rounded-lg text-xs font-bold text-gray-700">
              ↻ Refresh
            </button>
          </div>
        </div>

        <div class="bg-white border border-gray-200 rounded-2xl shadow-sm overflow-hidden flex flex-col md:flex-row">
          <aside class="w-full md:w-64 border-b md:border-b-0 md:border-r border-gray-200 bg-slate-50/80 p-4 space-y-2 flex-shrink-0">
            <div class="text-[10px] font-bold uppercase tracking-wider text-gray-400 px-2 pb-1">Customization</div>
            <button type="button" data-settings-tab="stages" class="masar-tab-btn-v"><span>🏭</span><span>Divisions &amp; Work Centers</span></button>
            <button type="button" data-settings-tab="bom" class="masar-tab-btn-v"><span>🧩</span><span>Bill of Materials</span></button>
            <button type="button" data-settings-tab="parameters" class="masar-tab-btn-v"><span>🏷️</span><span>Recorded Parameters</span></button>
          </aside>
          <div id="settings-pane-host" class="flex-1 p-6 min-w-0"></div>
        </div>
      </div>`;

    document.getElementById('btn-settings-refresh')?.addEventListener('click', () => this.reloadAll());
    root.querySelectorAll('[data-settings-tab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextTab = btn.dataset.settingsTab;
        const performSwitch = () => {
          this.activeTab = nextTab;
          this.editingUnit = null;
          this.creatingUnit = false;
          this.returnParentDivision = null;
          const url = new URL(window.location.href);
          url.searchParams.set('tab', this.activeTab);
          url.searchParams.delete('edit');
          window.history.replaceState({}, '', url.toString());
          this._renderTabButtons();
          this._renderActivePane();
        };
        if (this.activeView && typeof this.activeView.isDirty === 'function' && this.activeView.isDirty()) {
          if (!this._discardDialog) {
            this._discardDialog = new ModalDialog({
              id: 'settings-discard-draft-modal',
              title: 'Unsaved Changes',
              maxWidth: 'max-w-md',
            });
          }
          this._discardDialog.open(
            'Unsaved Changes',
            `
              <div class="space-y-4 text-xs text-gray-700">
                <p>You have unsaved changes in this editor. If you leave now, your draft will be lost.</p>
                <div class="flex items-center justify-end gap-2 pt-2 border-t border-gray-100">
                  <button type="button" id="btn-keep-editing" class="px-4 py-2 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 font-bold text-gray-700">Keep editing</button>
                  <button type="button" id="btn-discard-changes" class="px-4 py-2 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-bold">Discard changes</button>
                </div>
              </div>`
          );
          const body = this._discardDialog.body;
          body?.querySelector('#btn-keep-editing')?.addEventListener('click', () => this._discardDialog.close());
          body?.querySelector('#btn-discard-changes')?.addEventListener('click', () => {
            this._discardDialog.close();
            performSwitch();
          });
          return;
        }
        performSwitch();
      });
    });
    this._renderTabButtons();
  }

  _updateBanner() {
    if (!this.activePu) return;
    const name = this.activePu.name || this.activePu.code;
    document.getElementById('breadcrumb-pu-name').textContent = `Customize: ${name}`;
    document.getElementById('settings-pu-title').textContent = `Customize Line: ${name}`;
    document.getElementById('settings-pu-code').textContent = this.activePu.code || '';
    document.getElementById('settings-pu-desc').textContent =
      this.activePu.description || 'Configure Divisions, Work Centers, Bill of Materials, and Recorded Parameters.';
  }

  _renderTabButtons() {
    document.querySelectorAll('[data-settings-tab]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.settingsTab === this.activeTab);
    });
  }

  _syncEditUrlParam(editId = '') {
    const url = new URL(window.location.href);
    url.searchParams.set('tab', this.activeTab);
    if (editId) {
      url.searchParams.set('edit', String(editId));
    } else {
      url.searchParams.delete('edit');
    }
    window.history.replaceState({}, '', url.toString());
  }

  async reloadAll({ render = true } = {}) {
    if (!this.activePu) return;
    try {
      const [stRes, bomRes, prRes] = await Promise.all([
        StageConfigService.listStages(this.activePu.id),
        StageConfigService.listBomComponents(this.activePu.id),
        StageConfigService.listProperties(this.activePu.id),
      ]);
      this.stages = stRes.data || stRes.stages || [];
      this.bomComponents = bomRes.data || bomRes.components || [];
      this.parameters = prRes.data || prRes.parameters || [];
      if (render) this._renderActivePane();
    } catch (err) {
      toast.show(`Failed to load customization data: ${err.message}`, 'error');
    }
  }

  async _handleReorder(stageId, direction) {
    if (!this.activePu) return;
    try {
      const res = await StageConfigService.reorderStages(this.activePu.id, {
        stage_id: stageId,
        direction,
      });
      const updatedList = res.data?.stages || (Array.isArray(res.data) ? res.data : null);
      if (updatedList) {
        this.stages = updatedList;
        if (this.editingUnit) {
          this.editingUnit = this.stages.find((s) => String(s.id) === String(this.editingUnit.id)) || this.editingUnit;
        }
        this._renderActivePane();
      } else {
        await this.reloadAll();
      }
      toast.show('Order updated.', 'success');
    } catch (err) {
      toast.show(err.message, 'error');
    }
  }

  _renderActivePane() {
    const host = document.getElementById('settings-pane-host');
    if (!host) return;
    if (this.activeView && typeof this.activeView.destroy === 'function') {
      this.activeView.destroy();
    }

    if (this.activeTab === 'stages') {
      if (this.creatingUnit || this.editingUnit) {
        const isEditingDiv = this.editingUnit && (
          String(this.editingUnit.unit_category || '').toUpperCase() === 'DIVISION' ||
          this.editingUnit.is_division === true
        );
        let parentDiv = null;
        if (this.returnParentDivision) {
          parentDiv = this.stages.find((s) => String(s.id) === String(this.returnParentDivision.id)) || this.returnParentDivision;
        } else if (!isEditingDiv && this.editingUnit?.parent_stage_key) {
          const pKeyU = String(this.editingUnit.parent_stage_key).toUpperCase();
          parentDiv = this.stages.find(
            (s) =>
              (String(s.unit_category || '').toUpperCase() === 'DIVISION' || s.is_division === true) &&
              String(s.stage_key || '').toUpperCase() === pKeyU
          ) || null;
        }

        this.activeView = new WorkUnitEditorView(host, {
          puId: this.activePu?.id || '',
          unit: this.creatingUnit ? null : this.editingUnit,
          allUnits: this.stages,
          bomComponents: this.bomComponents,
          parameters: this.parameters,
          parentDivision: parentDiv,
          onNavigateRoot: () => {
            this.editingUnit = null;
            this.creatingUnit = false;
            this.returnParentDivision = null;
            this._syncEditUrlParam('');
            this._renderActivePane();
            window.scrollTo({ top: 0, behavior: 'smooth' });
          },
          onNavigateParent: (divObj) => {
            const candidate = divObj || parentDiv;
            const targetDiv = candidate
              ? this.stages.find((s) => String(s.id) === String(candidate.id) || String(s.stage_key || '').toUpperCase() === String(candidate.stage_key || '').toUpperCase()) || candidate
              : null;
            this.editingUnit = targetDiv || null;
            this.creatingUnit = false;
            this.returnParentDivision = null;
            this._syncEditUrlParam(targetDiv?.id || '');
            this._renderActivePane();
            window.scrollTo({ top: 0, behavior: 'smooth' });
          },
          onCancel: () => {
            if (parentDiv) {
              this.editingUnit = parentDiv;
              this.creatingUnit = false;
              this.returnParentDivision = null;
              this._syncEditUrlParam(parentDiv.id);
            } else {
              this.editingUnit = null;
              this.creatingUnit = false;
              this.returnParentDivision = null;
              this._syncEditUrlParam('');
            }
            this._renderActivePane();
            window.scrollTo({ top: 0, behavior: 'smooth' });
          },
          onSaved: async (saved) => {
            await this.reloadAll({ render: false });
            const savedIsDiv = saved && (
              String(saved.unit_category || '').toUpperCase() === 'DIVISION' ||
              saved.is_division === true
            );
            let targetParent = null;
            if (parentDiv) {
              targetParent = this.stages.find((s) => String(s.id) === String(parentDiv.id)) || null;
            } else if (saved && !savedIsDiv && saved.parent_stage_key) {
              const pKeyU = String(saved.parent_stage_key).toUpperCase();
              targetParent = this.stages.find(
                (s) =>
                  (String(s.unit_category || '').toUpperCase() === 'DIVISION' || s.is_division === true) &&
                  String(s.stage_key || '').toUpperCase() === pKeyU
              ) || null;
            }
            if (targetParent) {
              this.editingUnit = targetParent;
              this._syncEditUrlParam(targetParent.id);
            } else {
              this.editingUnit = null;
              this._syncEditUrlParam('');
            }
            this.creatingUnit = false;
            this.returnParentDivision = null;
            this._renderActivePane();
            window.scrollTo({ top: 0, behavior: 'smooth' });
          },
          onDeleted: async () => {
            await this.reloadAll({ render: false });
            const refreshedParent = parentDiv
              ? this.stages.find((s) => String(s.id) === String(parentDiv.id)) || null
              : null;
            if (refreshedParent) {
              this.editingUnit = refreshedParent;
              this._syncEditUrlParam(refreshedParent.id);
            } else {
              this.editingUnit = null;
              this._syncEditUrlParam('');
            }
            this.creatingUnit = false;
            this.returnParentDivision = null;
            this._renderActivePane();
            window.scrollTo({ top: 0, behavior: 'smooth' });
          },
          onAddChild: (divUnit) => {
            this.returnParentDivision = divUnit;
            this.editingUnit = null;
            this.creatingUnit = true;
            this._syncEditUrlParam('');
            this._renderActivePane();
            window.scrollTo({ top: 0, behavior: 'smooth' });
          },
          onEditChild: (childUnit, divUnit) => {
            this.returnParentDivision = divUnit;
            this.editingUnit = childUnit;
            this.creatingUnit = false;
            this._syncEditUrlParam(childUnit.id);
            this._renderActivePane();
            window.scrollTo({ top: 0, behavior: 'smooth' });
          },
          onReorderChild: (childId, dir) => this._handleReorder(childId, dir),
        });
        this.activeView.render();
      } else {
        this.activeView = new WorkUnitHierarchyView(host, {
          units: this.stages,
          onAddUnit: () => {
            this.creatingUnit = true;
            this.editingUnit = null;
            this.returnParentDivision = null;
            this._syncEditUrlParam('');
            this._renderActivePane();
            window.scrollTo({ top: 0, behavior: 'smooth' });
          },
          onSelectUnit: (u) => {
            this.editingUnit = u;
            this.creatingUnit = false;
            this.returnParentDivision = null;
            this._syncEditUrlParam(u.id);
            this._renderActivePane();
            window.scrollTo({ top: 0, behavior: 'smooth' });
          },
          onReorder: (id, dir) => this._handleReorder(id, dir),
        });
        this.activeView.render();
      }
      return;
    }

    if (this.activeTab === 'bom') {
      this.activeView = new BomCatalogView(host, {
        puId: this.activePu?.id || '',
        puName: this.activePu?.name || '',
        components: this.bomComponents,
        csvModal: this.csvModal,
        onChanged: async () => {
          await this.reloadAll();
        },
      });
      this.activeView.render();
      return;
    }

    this.activeView = new ParameterCatalogView(host, {
      puId: this.activePu?.id || '',
      parameters: this.parameters,
      csvModal: this.csvModal,
      onChanged: async () => {
        await this.reloadAll();
      },
    });
    this.activeView.render();
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new SettingsPage().init();
});
