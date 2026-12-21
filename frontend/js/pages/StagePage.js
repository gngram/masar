/**
 * StagePage — Generic Work Center / Division execution console orchestrator.
 * Composes DivisionOverviewPanel, WidgetDeckView, ProcessingQueuePanel, FinishedRegistryPanel,
 * WipAssemblyModal, RecordOutputModal, ComponentInspectorModal, FaultyDispositionModals,
 * BomTreeView.openExplorerWindow, and CsvImportModal.
 * Zero hardcoded stage keys (`RECEIVE`/`VERIFY`/`INSPECT`). 100% generic across PUs.
 */
import { defaultServerClient } from '../core/ServerClient.js';
import { defaultUserManager } from '../core/UserManager.js';
import { defaultStateStore } from '../core/StateStore.js';
import { WorkCenterFactory } from '../domain/WorkCenters.js';
import { AppHeaderNav } from '../gui/AppHeaderNav.js';
import { CameraScannerModal } from '../gui/CameraScannerModal.js';
import { DivisionOverviewPanel } from '../gui/DivisionOverviewPanel.js';
import { WidgetDeckView } from '../gui/WidgetDeckView.js';
import { ProcessingQueuePanel } from '../gui/ProcessingQueuePanel.js';
import { FinishedRegistryPanel } from '../gui/FinishedRegistryPanel.js';
import { WipAssemblyModal } from '../gui/WipAssemblyModal.js';
import { RecordOutputModal } from '../gui/RecordOutputModal.js';
import { ReserveComponentsModal } from '../gui/ReserveComponentsModal.js';
import { CompleteProcessingModal } from '../gui/CompleteProcessingModal.js';
import { ComponentInspectorModal } from '../gui/ComponentInspectorModal.js';
import { FaultyDispositionModals } from '../gui/FaultyDispositionModals.js';
import { BomTreeView } from '../gui/BomTreeView.js';
import { CsvImportModal } from '../gui/CsvImportModal.js';
import { ComponentFlowService } from '../services/ComponentFlowService.js';
import { ReservationService } from '../services/ReservationService.js';
import { WipService } from '../services/WipService.js';
import { StageConfigService } from '../services/StageConfigService.js';
import { toast } from '../gui/ToastNotifier.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class StagePage {
  constructor() {
    this.client = defaultServerClient;
    this.userManager = defaultUserManager;
    this.stateStore = defaultStateStore;
    this.nav = new AppHeaderNav();
    this.cameraModal = new CameraScannerModal();
    this.inspector = new ComponentInspectorModal();
    this.faultyModals = new FaultyDispositionModals();
    this.csvModal = new CsvImportModal();
    this.wipModal = new WipAssemblyModal({
      cameraModal: this.cameraModal,
      onOpenInfo: (id) => this.inspector.openComponentInfo(this.puId, id),
    });
    this.recordModal = new RecordOutputModal({
      onOpenInfo: (id) => this.inspector.openComponentInfo(this.puId, id),
      onReplaceInput: (item, candidates, cb) =>
        this.faultyModals.openReplaceInput({
          puId: this.puId,
          stageKey: this.stageKey,
          item,
          availableCandidates: candidates,
          onReplaced: cb,
        }),
      onDiscardInput: (item, cb) =>
        this.faultyModals.openDiscardInput({
          puId: this.puId,
          stageKey: this.stageKey,
          item,
          onDiscarded: cb,
        }),
    });

    this.reserveModal = new ReserveComponentsModal();
    this.completeModal = new CompleteProcessingModal({
      onOpenInfo: (id) => this.inspector.openComponentInfo(this.puId, id),
    });

    this.puId = '';
    this.pu = null;
    this.stageKey = '';
    this.allStages = [];
    this.rawStage = null;
    this.workCenter = null;
    this.parameters = [];
    this.finishedProducts = [];
    this.availableInputs = [];
    this.processingItems = [];
    this.inputSource = 'BOM';
    this.isFirstWorkCenter = false;
    this.wipOutputs = [];
    this.canWork = false;
    this.allowsDropFaulty = false;
    this.activeTab = 'finished';
  }

  async init() {
    await this.nav.init();
    const params = new URLSearchParams(window.location.search);
    this.puId = params.get('pu') || params.get('pu_id') || this.stateStore.getActivePuId();
    this.stageKey = (params.get('stage') || '').trim();

    const root = document.getElementById('stage-app-root');
    if (!root) return;
    if (!this.puId || !this.stageKey) {
      root.innerHTML = `<div class="p-8 bg-amber-50 border border-amber-200 rounded-2xl text-xs font-bold text-amber-900 text-center">Missing <code>?pu=</code> or <code>?stage=</code> parameter. <a href="index.html" class="underline ml-1">Return Home</a></div>`;
      return;
    }
    this.stateStore.setActivePuId(this.puId);
    this.pu = this.nav.productionUnits.find((p) => String(p.id) === String(this.puId)) || null;
    await this.loadAll(true);
  }

  async _fetchAvailableInputs() {
    const res = await ComponentFlowService.listAvailableInputs(this.puId, this.stageKey);
    this.availableInputs = res.items || [];
    this.inputSource = res.input_source || 'BOM';
    this.isFirstWorkCenter = Boolean(res.is_first_work_center);
    return this.availableInputs;
  }

  async loadAll(pickInitialTab = false) {
    const root = document.getElementById('stage-app-root');
    try {
      const stRes = await this.client.get(`/auth/production-units/${this.puId}/stages`);
      this.allStages = stRes.stages || stRes.data || [];
      this.rawStage = this.allStages.find((s) => String(s.stage_key).toUpperCase() === this.stageKey.toUpperCase()) || null;
      if (!this.rawStage) {
        root.innerHTML = `<div class="p-8 bg-rose-50 border border-rose-200 rounded-2xl text-xs font-bold text-rose-800 text-center">Work unit '${esc(this.stageKey)}' not found.</div>`;
        return;
      }
      this.stageKey = this.rawStage.stage_key;
      this.workCenter = WorkCenterFactory.fromJSON(this.rawStage);
      document.title = `${this.rawStage.name} - Masar`;

      if (this.workCenter.isDivision) {
        this._renderDivisionPage(root);
        return;
      }

      const [pRes, prodRes, availRes, procRes] = await Promise.all([
        this.client.get(`/auth/production-units/${this.puId}/stages/${encodeURIComponent(this.stageKey)}/parameters`).catch(() => ({ parameters: [] })),
        ComponentFlowService.listStageProducts(this.puId, this.stageKey),
        ComponentFlowService.listAvailableInputs(this.puId, this.stageKey).catch(() => ({ items: [] })),
        ReservationService.listProcessingItems(this.puId, this.stageKey).catch(() => ({ wip_outputs: [], processing_items: [] })),
      ]);

      this.parameters = pRes.parameters || [];
      this.finishedProducts = prodRes.products || prodRes.data || [];
      this.canWork = Boolean(prodRes.can_work);
      this.allowsDropFaulty = Boolean(prodRes.is_incoming_inspection || this.workCenter.allowsDropFaulty());
      this.availableInputs = availRes.items || [];
      this.inputSource = availRes.input_source || 'BOM';
      this.isFirstWorkCenter = Boolean(availRes.is_first_work_center || this.rawStage.is_first_work_center);
      this.wipOutputs = procRes.wip_outputs || [];
      this.processingItems = procRes.processing_items || [];

      const myReserved = this.processingItems;
      const showProcessingTab = this.canWork;
      if (pickInitialTab) {
        this.activeTab = showProcessingTab && (this.wipOutputs.length > 0 || myReserved.length > 0) ? 'processing' : 'finished';
      } else if (!showProcessingTab) {
        this.activeTab = 'finished';
      }

      this._renderWorkCenterPage(root, showProcessingTab, myReserved);
    } catch (err) {
      root.innerHTML = `<div class="p-6 bg-rose-50 border border-rose-200 rounded-xl text-xs font-bold text-rose-700">Failed to load Work Center: ${esc(err.message)}</div>`;
    }
  }

  _renderBreadcrumbAndHero(isDiv = false) {
    const puLabel = this.pu ? `${this.pu.code} - ${this.pu.name}` : 'Production Unit';
    const parentObj = this.rawStage.parent_stage_key
      ? this.allStages.find((s) => String(s.stage_key).toUpperCase() === String(this.rawStage.parent_stage_key).toUpperCase())
      : null;
    const seq = this.rawStage.sequence_num || 1;
    return `
      <div class="text-xs text-gray-500 flex flex-wrap items-center gap-1.5">
        <a href="index.html" class="hover:text-indigo-700 font-semibold">Main Page</a>
        <span>/</span>
        <a href="pipeline.html?pu=${encodeURIComponent(this.puId)}" class="hover:text-indigo-700 font-semibold">${esc(puLabel)}</a>
        <span>/</span>
        <a href="pipeline.html?pu=${encodeURIComponent(this.puId)}" class="hover:text-indigo-700 font-semibold">Traceability Chain</a>
        ${parentObj ? `<span>/</span><a href="stage.html?stage=${encodeURIComponent(parentObj.stage_key)}&pu=${encodeURIComponent(this.puId)}" class="hover:text-amber-700 font-semibold">${esc(parentObj.name)}</a>` : ''}
        <span>/</span>
        <span class="font-bold text-gray-900">${esc(this.rawStage.name)} (${esc(this.stageKey)})</span>
      </div>

      <div class="masar-page-banner-dark bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 text-white rounded-2xl p-6 shadow-md flex flex-wrap items-center justify-between gap-4">
        <div class="flex items-center gap-4 min-w-0">
          <div class="w-12 h-12 rounded-xl flex items-center justify-center font-black text-lg shrink-0 ${isDiv ? 'bg-amber-500 text-slate-950' : 'bg-emerald-400 text-slate-950'}">
            ${seq}
          </div>
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2 mb-1">
              <span class="px-2 py-0.5 rounded bg-amber-400/20 text-amber-200 border border-amber-400/30 font-mono text-[10px] font-bold">${esc(this.stageKey)}</span>
              <span class="px-2 py-0.5 rounded bg-white/10 text-teal-200 text-[10px] font-bold uppercase">${isDiv ? 'Division' : esc(this.rawStage.stage_role || 'GENERAL')}</span>
              ${!isDiv && !this.canWork ? `<span class="px-2 py-0.5 rounded bg-slate-700 text-slate-200 text-[10px] font-bold">Read-Only View</span>` : ''}
            </div>
            <h1 class="text-xl font-extrabold truncate" title="${esc(this.rawStage.description || '')}">${esc(this.rawStage.name)}</h1>
            ${this.rawStage.description ? `<p class="text-xs text-slate-300 mt-0.5 line-clamp-1">${esc(this.rawStage.description)}</p>` : ''}
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-2 shrink-0">
          ${parentObj ? `<a href="stage.html?stage=${encodeURIComponent(parentObj.stage_key)}&pu=${encodeURIComponent(this.puId)}" class="px-3.5 py-2 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-400/40 text-amber-200 text-xs font-bold">↑ Go to ${esc(parentObj.name)}</a>` : ''}
          <a href="pipeline.html?pu=${encodeURIComponent(this.puId)}" class="px-3.5 py-2 rounded-lg bg-white/10 hover:bg-white/20 border border-white/20 text-white text-xs font-bold">← Go to Traceability Chain</a>
        </div>
      </div>`;
  }

  _renderDivisionPage(root) {
    const children = this.allStages.filter(
      (s) => String(s.parent_stage_key || '').toUpperCase() === this.stageKey.toUpperCase()
    );
    root.innerHTML = `
      <div class="space-y-5">
        ${this._renderBreadcrumbAndHero(true)}
        <div id="section-parent-stage-view"></div>
      </div>`;
    new DivisionOverviewPanel(document.getElementById('section-parent-stage-view'), {
      division: this.rawStage,
      children,
      puId: this.puId,
      isAdmin: this.userManager.isServerAdmin() || this.userManager.isPUAdmin(this.puId),
    }).render();
  }

  _renderWorkCenterPage(root, showProcessingTab, myReserved) {
    const procQty = myReserved.reduce((s, r) => s + (Number(r.quantity_num ?? r.quantity) || 0), 0);
    const procBadge = this.wipOutputs.length + (Math.abs(procQty - Math.round(procQty)) < 1e-9 ? Math.round(procQty) : Number(procQty.toFixed(2)));
    const isIntakeCapable = this.isFirstWorkCenter || String(this.rawStage.stage_role || '').toUpperCase() === 'INTAKE';
    const hasOutputs = (this.rawStage.output_items || []).length > 0;

    root.innerHTML = `
      <div class="space-y-5">
        ${this._renderBreadcrumbAndHero(false)}
        <div id="stage-alert" class="hidden p-3 rounded-xl text-xs font-bold"></div>
        <div id="section-operational-widgets-deck"></div>

        <div id="section-stage-products-registry" class="bg-white border border-gray-200 rounded-2xl shadow-sm overflow-hidden">
          <div class="px-5 py-3.5 bg-slate-50/80 border-b border-gray-200 flex flex-wrap items-center justify-between gap-3">
            <div class="flex items-center gap-2">
              ${showProcessingTab ? `
                <button type="button" data-stage-tab="processing" class="px-3.5 py-1.5 rounded-lg text-xs font-bold transition-colors ${this.activeTab === 'processing' ? 'bg-indigo-600 text-white shadow-sm' : 'bg-white text-gray-700 border border-gray-300 hover:bg-gray-50'}">
                  ⚙️ Processing <span class="ml-1 px-1.5 py-0.2 rounded-full font-mono text-[10px] ${this.activeTab === 'processing' ? 'bg-white/20 text-white' : 'bg-indigo-50 text-indigo-700'}">${procBadge}</span>
                </button>` : ''}
              <button type="button" data-stage-tab="finished" class="px-3.5 py-1.5 rounded-lg text-xs font-bold transition-colors ${this.activeTab === 'finished' ? 'bg-emerald-600 text-white shadow-sm' : 'bg-white text-gray-700 border border-gray-300 hover:bg-gray-50'}">
                ✅ Finished Components <span class="ml-1 px-1.5 py-0.2 rounded-full font-mono text-[10px] ${this.activeTab === 'finished' ? 'bg-white/20 text-white' : 'bg-emerald-50 text-emerald-700'}">${this.finishedProducts.length}</span>
              </button>
            </div>
            <div class="flex flex-wrap items-center gap-2">
              ${this.canWork && isIntakeCapable ? `<button type="button" id="btn-stage-csv-lot" class="px-3 py-1.5 rounded-lg border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-800 text-xs font-bold">📤 Upload BoM Lot CSV</button>` : ''}
              ${this.canWork ? `<button type="button" id="btn-stage-start" class="px-3.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold shadow-sm">▶ Start Work</button>` : ''}
              <button type="button" id="btn-stage-refresh" class="px-3 py-1.5 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 text-gray-700 text-xs font-bold">↻ Refresh</button>
            </div>
          </div>
          <div id="stage-pane-body" class="p-5"></div>
        </div>
      </div>`;

    // Widgets Deck
    new WidgetDeckView(document.getElementById('section-operational-widgets-deck'), {
      workCenter: this.workCenter,
      puId: this.puId,
      canWork: this.canWork,
      cameraModal: this.cameraModal,
      getContextData: () => ({
        availableInputs: this.availableInputs,
        finishedProducts: this.finishedProducts,
        wipOutputs: this.wipOutputs,
      }),
      onUseGeneratedTag: (tag) => this._openAddOrStartModal({ prefillTag: tag }),
      onOpenBom: (id) => BomTreeView.openExplorerWindow(this.puId, id),
      onOpenInfo: (id) => this.inspector.openComponentInfo(this.puId, id),
      onOpenTraceability: (id) => this.inspector.openTraceabilityLifecycle(this.puId, id),
      onQuickAddToWip: (item) => {
        const wip = this.wipOutputs[0];
        if (!wip) return;
        this.wipModal.openAddSubcomponents({
          puId: this.puId,
          stageKey: this.stageKey,
          wip,
          availableInputs: this.availableInputs,
          onUpdated: async () => { await this.loadAll(); return this.availableInputs; },
          onFinish: (w) => this._finishWip(w),
        });
      },
    }).render();

    // Tab switching
    root.querySelectorAll('[data-stage-tab]').forEach((b) => {
      b.addEventListener('click', () => {
        this.activeTab = b.dataset.stageTab;
        this._renderWorkCenterPage(root, showProcessingTab, myReserved);
      });
    });

    // Header Actions
    document.getElementById('btn-stage-refresh')?.addEventListener('click', () => this.loadAll());
    document.getElementById('btn-stage-start')?.addEventListener('click', () => {
      if (hasOutputs) this._startWipOutput();
      else this._openReserveByQuantityModal();
    });
    document.getElementById('btn-stage-csv-lot')?.addEventListener('click', async () => {
      let sampleRows = null;
      try {
        const bomRes = await StageConfigService.listBomComponents(this.puId);
        const comps = bomRes.data || bomRes.components || [];
        const tr = comps.find((c) => c.is_traceable !== false);
        const nt = comps.find((c) => c.is_traceable === false);
        if (tr || nt) {
          sampleRows = [['component_id', 'component_name', 'is_traceable', 'po_number', 'batch_lot', 'quantity', 'serial_numbers', 'physical_condition', 'manufacturer', 'coc_received', 'inspection_status', 'defect_reason']];
          if (tr) sampleRows.push([tr.component_id, tr.component_name || tr.component_id, 'true', 'PO-2026-001', 'LOT-001', '2', `${tr.component_id}-001;${tr.component_id}-002`, 'OK', tr.supplier || 'Vendor', 'true', 'OK', '']);
          if (nt) sampleRows.push([nt.component_id, nt.component_name || nt.component_id, 'false', 'PO-2026-001', 'LOT-002', '50', '', 'OK', nt.supplier || 'Vendor', 'true', 'OK', '']);
        }
      } catch { /* fallback default */ }
      this.csvModal.open({
        mode: 'bom-lot',
        puId: this.puId,
        stageKey: this.stageKey,
        sampleRows,
        onSuccess: async () => {
          this.activeTab = 'processing';
          await this.loadAll();
        },
      });
    });

    const paneBody = document.getElementById('stage-pane-body');
    if (this.activeTab === 'processing' && showProcessingTab) {
      new ProcessingQueuePanel(paneBody, {
        wipOutputs: this.wipOutputs,
        myReserved,
        onAddSubcomponents: (w) => this.wipModal.openAddSubcomponents({
          puId: this.puId,
          stageKey: this.stageKey,
          wip: w,
          availableInputs: this.availableInputs,
          onUpdated: async () => {
            await this.loadAll();
            return this.availableInputs;
          },
          onFinish: (wipDone) => this._finishWip(wipDone),
        }),
        onRecordWipData: (w) => this.wipModal.openRecordData({
          puId: this.puId,
          stageKey: this.stageKey,
          wip: w,
          parameters: this.parameters,
          onSaved: () => this.loadAll(),
        }),
        onFinishWip: (w) => this._finishWip(w),
        onCancelWip: async (w) => {
          if (!window.confirm(`Cancel WIP output '${w.product_name}' and restore bound sub-components to stock?`)) return;
          try {
            await WipService.cancelWip(this.puId, this.stageKey, w.id);
            toast.show('WIP output cancelled.', 'info');
            await this.loadAll();
          } catch (err) { toast.show(err.message, 'error'); }
        },
        onWorkOnSelected: (chosen) => this._openCompleteProcessingModal(chosen),
        onWorkOnOne: (item) => this._openCompleteProcessingModal([item]),
        onOpenInfo: (id) => this.inspector.openComponentInfo(this.puId, id),
        onDiscardFaulty: (item) => this.faultyModals.openDiscardInput({
          puId: this.puId,
          stageKey: this.stageKey,
          item,
          onDiscarded: () => this.loadAll(),
        }),
        onRelease: async (item) => {
          try {
            await ReservationService.releaseReservation(this.puId, this.stageKey, item.id);
            toast.show('Reservation released.', 'info');
            await this.loadAll();
          } catch (err) { toast.show(err.message, 'error'); }
        },
      }).render();
    } else {
      new FinishedRegistryPanel(paneBody, {
        products: this.finishedProducts,
        customFields: this.rawStage.custom_fields || [],
        canWork: this.canWork,
        allowsDropFaulty: this.allowsDropFaulty,
        onInspect: (p) => this.faultyModals.openInspect({ puId: this.puId, product: p, onInspected: () => this.loadAll() }),
        onEdit: (p) => this.faultyModals.openEditProperties({
          puId: this.puId,
          stageKey: this.stageKey,
          product: p,
          parameters: this.parameters,
          mutableKeys: this.rawStage.mutable_parameters || [],
          onSaved: () => this.loadAll(),
        }),
        onInfo: (p) => this.inspector.openComponentInfo(this.puId, p.id),
        onRework: (p) => this.faultyModals.openReworkFaulty({
          puId: this.puId,
          stageKey: this.stageKey,
          product: p,
          onReworked: async () => {
            this.activeTab = 'processing';
            await this.loadAll();
          },
        }),
        onFix: (p) => this.faultyModals.openResolveFaulty({
          puId: this.puId,
          stageKey: this.stageKey,
          product: p,
          onResolved: () => this.loadAll(),
        }),
        onDrop: (p) => this.faultyModals.openDropFaulty({
          puId: this.puId,
          stageKey: this.stageKey,
          product: p,
          onDropped: () => this.loadAll(),
        }),
        onOpenBom: (p) => BomTreeView.openExplorerWindow(this.puId, p.id),
        onOpenParamsLedger: (p) => this.inspector.openParamsLedger(this.puId, p),
        onOpenTraceability: (p) => this.inspector.openTraceabilityLifecycle(this.puId, p.id),
      }).render();
    }
  }

  _openReserveByQuantityModal() {
    this.reserveModal.open({
      puId: this.puId,
      stage: this.rawStage,
      isFirstWorkCenter: this.isFirstWorkCenter,
      availableInputs: this.availableInputs,
      onReserved: async () => {
        this.activeTab = 'processing';
        await this.loadAll();
      },
    });
  }

  _openCompleteProcessingModal(items) {
    this.completeModal.open({
      puId: this.puId,
      stage: this.rawStage,
      selectedItems: items,
      parameters: this.parameters,
      onSaved: async () => {
        this.activeTab = 'processing';
        await this.loadAll();
      },
      onCompleted: async () => {
        await this.loadAll();
        if (this.processingItems.length === 0 && this.wipOutputs.length === 0) {
          this.activeTab = 'finished';
          this._renderWorkCenterPage(document.getElementById('stage-app-root'), this.canWork, this.processingItems);
        }
      },
    });
  }

  _openAddOrStartModal({ preselectedItems = null, prefillTag = '' }) {
    this.recordModal.open({
      puId: this.puId,
      stage: this.rawStage,
      inputSource: this.inputSource,
      availableInputs: this.availableInputs,
      parameters: this.parameters,
      preselectedItems,
      prefillTag,
      onRefreshInputs: () => this._fetchAvailableInputs(),
      onCreated: () => this.loadAll(),
    });
  }

  async _startWipOutput() {
    const outputs = this.rawStage.output_items || [];
    const createFor = async (out) => {
      try {
        await WipService.startWip(this.puId, this.stageKey, { product_code: out.item_code, product_name: out.name });
        toast.show(`Started WIP for '${out.name}'.`, 'success');
        this.activeTab = 'processing';
        await this.loadAll();
      } catch (err) {
        toast.show(err.message, 'error');
      }
    };
    if (outputs.length === 1) await createFor(outputs[0]);
    else this.wipModal.openOutputPicker({ outputs, onPick: createFor });
  }

  async _finishWip(wip) {
    try {
      const res = await WipService.finishWip(this.puId, this.stageKey, wip.id, {});
      toast.show(res.message || `Completed! UID: ${res.uid || ''}`, 'success');
      this.activeTab = 'finished';
      await this.loadAll();
    } catch (err) {
      toast.show(err.message, 'error');
    }
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new StagePage().init();
});
