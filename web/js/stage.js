/**
 * Masar Manufacturing Platform - Stage Team Governance & Production Console
 * Dual-Mode: Stage Manager (Admin Mode) & Stage User (Execution Mode)
 */

const StagePage = {
  currentPU: null,
  currentStageKey: null,
  currentStage: null,
  stages: [],
  users: [],
  finishedProducts: [],
  procuredComponents: [],
  assignedParameters: [],
  availableInputItems: [],
  availableInputSource: 'BOM',
  isFirstOperationalUnit: false,
  activeStageTab: 'finished',
  _stageTabUserSelected: false,
  processingSelectedIds: new Set(),
  expandedProcessingGroups: new Set(),
  _lastServerUidTimestamp: '',
  _uidPrefixManuallyEdited: false,
  currentInspectionFilter: 'ALL',
  pendingGeneratedTag: null,

  init: async function() {
    const token = localStorage.getItem('masar_token');
    if (!token) {
      window.location.href = 'index.html';
      return;
    }

    this.updateUserHeader();

    const urlParams = new URLSearchParams(window.location.search);
    this.currentStageKey = urlParams.get('stage');

    if (!this.currentStageKey) {
      showToast('No pipeline stage specified. Returning to pipeline flow...', 'error');
      setTimeout(() => { window.location.href = 'pipeline.html'; }, 1500);
      return;
    }

    try {
      await this.resolveContext();
      await this.loadStageData();
    } catch (err) {
      console.error('Stage page error:', err);
      this.showAlert('Failed to load stage console: ' + err.message, 'error');
    }
  },

  updateUserHeader: function() {
    const user = AuthState.getUser();
    const name = (user && user.full_name) || localStorage.getItem('masar_user_full_name') || 'Operator';
    const isServerAdmin = localStorage.getItem('masar_user_is_server_admin') === 'true' || 
                          localStorage.getItem('masar_is_server_admin') === 'true' ||
                          (typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin());
    const nameEl = document.getElementById('header-user-name');
    const roleEl = document.getElementById('header-user-role');
    if (nameEl) nameEl.textContent = name;
    if (roleEl) roleEl.textContent = isServerAdmin ? '(Server Admin)' : '(Operator)';
  },

  signOut: function() {
    AuthState.clearSession();
    localStorage.removeItem('masar_user_email');
    localStorage.removeItem('masar_user_full_name');
    localStorage.removeItem('masar_user_roles');
    localStorage.removeItem('masar_user_is_server_admin');
    sessionStorage.removeItem('masar_active_tenant_pu_id');
    window.location.href = 'index.html';
  },

  resolveContext: async function() {
    const urlParams = new URLSearchParams(window.location.search);
    const puIdParam = urlParams.get('pu');
    const storedPuId = sessionStorage.getItem('masar_active_tenant_pu_id');

    const resp = await AuthAPI.getMyProductionUnits();
    const pus = resp.production_units || [];

    if (pus.length === 0) {
      throw new Error('You do not belong to any Production Unit.');
    }

    const targetId = puIdParam || storedPuId;
    if (targetId) {
      this.currentPU = pus.find(p => p.id === targetId) || pus[0];
    } else {
      this.currentPU = pus[0];
    }

    sessionStorage.setItem('masar_active_tenant_pu_id', this.currentPU.id);

    const breadcrumbPu = document.getElementById('breadcrumb-pu-name');
    if (breadcrumbPu) breadcrumbPu.textContent = `${this.currentPU.code} - ${this.currentPU.name}`;

    const isSubAssembly = this.currentStageKey && (this.currentStageKey.startsWith('RCV_') || this.currentStageKey.startsWith('SRC_'));
    const sysType = this.currentStageKey && this.currentStageKey.startsWith('RCV_') ? 'RECEIVER' : (this.currentStageKey && this.currentStageKey.startsWith('SRC_') ? 'SOURCE' : '');
    const parentLink = isSubAssembly ? `assembly.html?pu=${encodeURIComponent(this.currentPU.id)}&type=${encodeURIComponent(sysType)}` : `pipeline.html?pu=${encodeURIComponent(this.currentPU.id)}`;
    const parentTitle = isSubAssembly ? `${sysType === 'RECEIVER' ? 'Receiver' : 'Source'} Assembly` : 'Traceability Chain';

    const pipelineLink = document.getElementById('breadcrumb-pipeline-link');
    if (pipelineLink) {
      pipelineLink.href = parentLink;
      pipelineLink.textContent = parentTitle;
    }

    const backBtn = document.getElementById('back-to-pipeline-btn');
    if (backBtn) {
      backBtn.href = parentLink;
      backBtn.innerHTML = `<span>←</span><span>Go to ${parentTitle}</span>`;
    }
  },

  isAdmin: function() {
    if (
      localStorage.getItem('masar_user_is_server_admin') === 'true' ||
      localStorage.getItem('masar_is_server_admin') === 'true' ||
      (typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin())
    ) {
      return true;
    }
    const user = (typeof AuthState !== 'undefined' && AuthState.getUser) ? AuthState.getUser() : null;
    if (!user || !Array.isArray(user.roles)) return false;
    const puIdNorm = String((this.currentPU && this.currentPU.id) || '').toLowerCase().trim();
    return user.roles.some(r => {
      if (!r) return false;
      const rPuId = typeof r === 'object' ? String(r.production_unit_id || '').toLowerCase().trim() : '';
      if (rPuId && puIdNorm && rPuId !== puIdNorm) return false;
      const rUpper = (typeof r === 'string' ? r : (r.role || '')).toUpperCase().trim();
      return rUpper === 'PU_ADMIN' || rUpper === 'SERVER_ADMIN' || rUpper === 'SERVER_SUPER_ADMIN';
    });
  },

  isIncomingInspectionStage: function(stageObj) {
    if (!stageObj && typeof this.isIncomingInspectionFromBackend === 'boolean') {
      return this.isIncomingInspectionFromBackend;
    }
    const st = stageObj || this.currentStage;
    if (st) {
      if (st.allow_drop_faulty === true) return true;
      if (st.allow_drop_faulty === false) return false;
      if (st.is_incoming_inspection === true) return true;
      if (st.is_incoming_inspection === false) return false;
      const roleUpper = String(st.stage_role || '').toUpperCase().trim();
      if (roleUpper) return roleUpper === 'INCOMING_INSPECTION' || roleUpper === 'INTAKE' || roleUpper === 'TEST';
    }
    const keyUpper = String((st && st.stage_key) || this.currentStageKey || '').toUpperCase().trim();
    const parentUpper = String((st && st.parent_stage_key) || '').toUpperCase().trim();
    const nameUpper = String((st && st.name) || '').toUpperCase().trim();
    if (parentUpper.includes('INCOMING')) return true;
    if (['INCOMING_INSPECTION', 'INCOMING', 'INSPECT', 'VERIFY', 'VERIFY_STORE', 'RECEIVE'].includes(keyUpper)) return true;
    if (keyUpper.startsWith('ITP-01')) return true;
    if (nameUpper.includes('INCOMING')) return true;
    return false;
  },

  isProductFaulty: function(p) {
    if (!p) return false;
    if (p.is_faulty === true) return true;
    const insp = String(p.inspection_status || '').toUpperCase().trim();
    const st = String(p.status || '').toUpperCase().trim();
    if (insp === 'FAULTY' || st === 'FAULTY' || st === 'REJECTED') return true;
    const imm = (p.immutable_fields && typeof p.immutable_fields === 'object') ? p.immutable_fields : {};
    const pvals = (p.parameter_values && typeof p.parameter_values === 'object') ? p.parameter_values : {};
    const getVal = (k) => {
      let v = pvals[k];
      if (v && typeof v === 'object' && 'value' in v) v = v.value;
      if (v === undefined || v === null || v === '') v = imm[k];
      if (v && typeof v === 'object' && 'value' in v) v = v.value;
      return String(v || '').toUpperCase().trim();
    };
    if (['DAMAGED', 'FAULTY', 'DEFECTIVE'].includes(getVal('physical_condition'))) return true;
    if (['FAILED', 'FAIL', 'FAULTY'].includes(getVal('test_status'))) return true;
    if (['REJECTED', 'FAULTY'].includes(getVal('inventory_status'))) return true;
    return false;
  },

  canWorkInCurrentStage: function() {
    // Administrators can configure production units and monitor status, but cannot work on any workstation
    if (this.isAdmin()) return false;
    if (typeof this.canWorkFromBackend === 'boolean') {
      return this.canWorkFromBackend;
    }
    const user = (typeof AuthState !== 'undefined' && AuthState.getUser) ? AuthState.getUser() : null;
    if (!user || !Array.isArray(user.roles) || !this.currentStage) return false;
    const puIdNorm = String((this.currentPU && this.currentPU.id) || '').toLowerCase().trim();
    const stageUpper = String(this.currentStage.stage_key || '').toUpperCase().trim();
    const normStage = stageUpper.replace(/_/g, '-');
    const parentUpper = String(this.currentStage.parent_stage_key || '').toUpperCase().trim();
    const normParent = parentUpper.replace(/_/g, '-');

    for (const r of user.roles) {
      if (!r) continue;
      const rPuId = typeof r === 'object' ? String(r.production_unit_id || '').toLowerCase().trim() : '';
      if (rPuId && puIdNorm && rPuId !== puIdNorm) continue;
      const roleStr = typeof r === 'string' ? r : (r.role || '');
      const rUpper = roleStr.toUpperCase().trim();
      if (rUpper === 'PU_ADMIN' || rUpper === 'SERVER_ADMIN' || rUpper === 'SERVER_SUPER_ADMIN') continue;
      const unitPart = roleStr.includes(':') ? roleStr.split(':').slice(1).join(':').toUpperCase().trim() : rUpper;
      const normUnit = unitPart.replace(/_/g, '-');
      if (unitPart === stageUpper || normUnit === normStage) return true;
      if (parentUpper && (unitPart === parentUpper || normUnit === normParent)) return true;
    }
    return false;
  },

  loadStageData: async function() {
    try {
      const [stagesResp, usersResp, prodsResp, procResp, paramsResp, availResp] = await Promise.all([
        AuthAPI.listAssemblyStages(this.currentPU.id, "ALL"),
        AuthAPI.listPUUsers(this.currentPU.id).catch(() => ({ users: [] })),
        AuthAPI.listFinishedProducts(this.currentPU.id, this.currentStageKey).catch(() => ({ products: [] })),
        AuthAPI.listProcuredComponents(this.currentPU.id).catch(() => ({ components: [] })),
        AuthAPI.getStageParameters(this.currentPU.id, this.currentStageKey).catch(() => ({ parameters: [] })),
        AuthAPI.getStageAvailableInputs(this.currentPU.id, this.currentStageKey).catch(() => null)
      ]);

      this.stages = (stagesResp.stages || []).sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));
      this.users = usersResp.users || [];
      this.finishedProducts = prodsResp.products || [];
      this.canWorkFromBackend = (typeof prodsResp.can_work === 'boolean') ? prodsResp.can_work : undefined;
      this.isIncomingInspectionFromBackend = (typeof prodsResp.is_incoming_inspection === 'boolean') ? prodsResp.is_incoming_inspection : undefined;
      this.procuredComponents = procResp.components || [];
      this.assignedParameters = paramsResp.parameters || [];
      if (availResp && Array.isArray(availResp.items)) {
        this.availableInputItems = availResp.items;
        this.availableInputSource = availResp.input_source || 'BOM';
        this.isFirstOperationalUnit = Boolean(availResp.is_first_operational_unit);
        this.previousStagesInfo = Array.isArray(availResp.source_stages)
          ? availResp.source_stages
          : (Array.isArray(availResp.previous_stages) ? availResp.previous_stages : []);
      }

      this.currentStage = this.stages.find(s => s.stage_key === this.currentStageKey);
      if (!this.currentStage) {
        throw new Error(`Pipeline stage '${this.currentStageKey}' does not exist in this Production Unit.`);
      }

      this.renderHero();

      const parentSection = document.getElementById('section-parent-stage-view');
      const widgetsSection = document.getElementById('section-operational-widgets-deck');
      const regEl = document.getElementById('section-stage-products-registry');
      const wsEl = document.getElementById('section-receive-workspace');
      const canWork = this.canWorkInCurrentStage();

      const hasChildWorkCenters = (this.stages || []).some(s => (s.parent_stage_key || '').trim() === this.currentStage.stage_key);
      if (this.currentStage.is_division || this.currentStage.is_composite_unit || this.currentStage.unit_category === 'DIVISION' || this.currentStage.unit_category === 'COMPOSITE_UNIT' || this.currentStage.unit_category === 'GROUP' || this.currentStage.unit_category === 'PARENT' || this.currentStage.is_group_unit || hasChildWorkCenters) {
        if (parentSection) parentSection.classList.remove('hidden');
        if (widgetsSection) widgetsSection.classList.add('hidden');
        if (regEl) regEl.classList.add('hidden');
        if (wsEl) wsEl.classList.add('hidden');
        this.renderParentStageView();
      } else {
        if (parentSection) parentSection.classList.add('hidden');
        if (widgetsSection) {
          if (canWork) {
            widgetsSection.classList.remove('hidden');
            this.initWidgetsDeck();
            this._prefetchAvailableInputsForScanner();
          } else {
            widgetsSection.classList.add('hidden');
          }
        }

        if (this.currentStageKey === 'RECEIVE' && canWork) {
          if (regEl) regEl.classList.add('hidden');
          await ReceiveWorkspace.init(this.currentPU, this.currentStage);
        } else {
          if (wsEl) wsEl.classList.add('hidden');
          if (regEl) regEl.classList.remove('hidden');
          this.renderProductsRegistry();
          this.renderProcessingQueue();
          this._syncStageWorkspaceTabs(false);
        }
      }
    } catch (err) {
      this.showAlert(err.message, 'error');
    }
  },

  renderHero: function() {
    const st = this.currentStage;
    if (!st) return;

    const descTooltip = st.description || 'Quality gate checklist, component integrity testing, and standard operating procedure verification.';

    const heroCard = document.getElementById('stage-hero-card');
    if (heroCard) heroCard.title = descTooltip;

    const heroSeq = document.getElementById('stage-hero-seq');
    if (heroSeq) heroSeq.textContent = st.sequence_num || '1';

    const heroName = document.getElementById('stage-hero-name');
    if (heroName) {
      heroName.textContent = st.name;
      heroName.title = descTooltip;
    }

    const heroKey = document.getElementById('stage-hero-key');
    if (heroKey) {
      heroKey.textContent = st.stage_key;
      heroKey.title = descTooltip;
    }

    const breadcrumbStage = document.getElementById('breadcrumb-stage-name');
    if (breadcrumbStage) breadcrumbStage.textContent = `${st.name} (${st.stage_key})`;

    // Sub-unit navigation back to its parent high-level unit (works dynamically for all existing and future units)
    const parentKey = (st.parent_stage_key || '').trim();
    const backParentBtn = document.getElementById('back-to-parent-unit-btn');
    const backParentLabel = document.getElementById('back-to-parent-unit-label');
    const bcParentSep = document.getElementById('breadcrumb-parent-sep');
    const bcParentLink = document.getElementById('breadcrumb-parent-link');

    if (parentKey && this.currentPU) {
      const parentStage = (this.stages || []).find(s => s.stage_key === parentKey);
      const parentName = (parentStage && parentStage.name) ? parentStage.name : parentKey;
      const parentUrl = `stage.html?stage=${encodeURIComponent(parentKey)}&pu=${encodeURIComponent(this.currentPU.id)}`;

      if (backParentBtn) {
        backParentBtn.href = parentUrl;
        backParentBtn.title = `Go to high-level unit: ${parentName} (${parentKey})`;
        backParentBtn.classList.remove('hidden');
      }
      if (backParentLabel) {
        backParentLabel.textContent = `Go to ${parentName}`;
      }
      if (bcParentSep) bcParentSep.classList.remove('hidden');
      if (bcParentLink) {
        bcParentLink.href = parentUrl;
        bcParentLink.textContent = parentName;
        bcParentLink.classList.remove('hidden');
      }
    } else {
      if (backParentBtn) backParentBtn.classList.add('hidden');
      if (bcParentSep) bcParentSep.classList.add('hidden');
      if (bcParentLink) bcParentLink.classList.add('hidden');
    }
  },

  refreshStageWorkspace: async function() {
    await Promise.all([
      this.loadFinishedProducts(),
      this._prefetchAvailableInputsForScanner()
    ]);
  },

  loadFinishedProducts: async function() {
    try {
      const resp = await AuthAPI.listFinishedProducts(this.currentPU.id, this.currentStageKey);
      this.finishedProducts = resp.products || [];
      this.renderProductsRegistry();
      if (this.canWorkInCurrentStage()) {
        await this._prefetchAvailableInputsForScanner();
      }
    } catch (err) {
      console.error('Failed to load finished products:', err);
    }
  },

  _prefetchAvailableInputsForScanner: async function() {
    if (!this.currentPU || !this.currentStageKey) return;
    try {
      const resp = (typeof AuthAPI !== 'undefined' && typeof AuthAPI.getStageAvailableInputs === 'function')
        ? await AuthAPI.getStageAvailableInputs(this.currentPU.id, this.currentStageKey)
        : await apiFetch(`/auth/production-units/${this.currentPU.id}/stages/${encodeURIComponent(this.currentStageKey)}/available-inputs`);
      if (resp && Array.isArray(resp.items)) {
        this.availableInputItems = resp.items;
        this.availableInputSource = resp.input_source || this.availableInputSource || 'BOM';
        this.isFirstOperationalUnit = Boolean(resp.is_first_operational_unit);
        this.previousStagesInfo = Array.isArray(resp.source_stages)
          ? resp.source_stages
          : (Array.isArray(resp.previous_stages) ? resp.previous_stages : (this.previousStagesInfo || []));
        this.renderProcessingQueue();
        this._syncStageWorkspaceTabs(false);
      }
    } catch (err) {
      // Non-blocking background prefetch for Tag Scanner & Processing queue
    }
  },

  getMyProcessingItems: function() {
    return (this.availableInputItems || []).filter(
      it => it && it.source_type === 'PREVIOUS_STAGE' && Boolean(it.reserved_by_me)
    );
  },

  _hasProcessingTab: function() {
    return Boolean(
      this.canWorkInCurrentStage()
      && this.availableInputSource === 'PREVIOUS_STAGE'
      && !this.isFirstOperationalUnit
    );
  },

  _syncStageWorkspaceTabs: function(preserveTab = true) {
    const showProcessing = this._hasProcessingTab();
    const btnProc = document.getElementById('tab-btn-stage-processing');
    const btnFin = document.getElementById('tab-btn-stage-finished');
    const paneProc = document.getElementById('pane-stage-processing');
    const paneFin = document.getElementById('pane-stage-finished');
    const addBtnIcon = document.getElementById('btn-registry-add-product-icon');
    const addBtnLabel = document.getElementById('btn-registry-add-product-label');

    if (addBtnIcon && addBtnLabel) {
      if (showProcessing) {
        addBtnIcon.textContent = '🔒';
        addBtnLabel.textContent = 'Reserve Components';
      } else {
        addBtnIcon.textContent = '+';
        addBtnLabel.textContent = 'Add Product';
      }
    }

    if (!showProcessing) {
      this.activeStageTab = 'finished';
      if (btnProc) btnProc.classList.add('hidden');
      if (paneProc) paneProc.classList.add('hidden');
      if (paneFin) paneFin.classList.remove('hidden');
      if (btnFin) {
        btnFin.className = 'px-4 py-2 rounded-xl text-xs font-extrabold transition-all flex items-center space-x-2 border bg-indigo-600 text-white border-indigo-600 shadow-sm';
        const finBadge = document.getElementById('tab-badge-stage-finished');
        if (finBadge) finBadge.className = 'px-2 py-0.5 rounded-full text-[10px] font-bold bg-white/20 text-white';
      }
      return;
    }

    if (btnProc) btnProc.classList.remove('hidden');

    if (!preserveTab && !this._stageTabUserSelected) {
      const myCount = this.getMyProcessingItems().length;
      this.activeStageTab = myCount > 0 ? 'processing' : 'finished';
    }

    const active = (this.activeStageTab === 'processing') ? 'processing' : 'finished';
    this.activeStageTab = active;

    if (paneProc) paneProc.classList.toggle('hidden', active !== 'processing');
    if (paneFin) paneFin.classList.toggle('hidden', active !== 'finished');

    const activeBtnCls = 'px-4 py-2 rounded-xl text-xs font-extrabold transition-all flex items-center space-x-2 border bg-indigo-600 text-white border-indigo-600 shadow-sm';
    const inactiveBtnCls = 'px-4 py-2 rounded-xl text-xs font-extrabold transition-all flex items-center space-x-2 border bg-white text-gray-700 border-gray-200 hover:bg-indigo-50 hover:text-indigo-700 hover:border-indigo-200';
    const activeBadgeCls = 'px-2 py-0.5 rounded-full text-[10px] font-bold bg-white/20 text-white';
    const inactiveBadgeCls = 'px-2 py-0.5 rounded-full text-[10px] font-bold bg-indigo-100 text-indigo-800';

    if (btnProc) btnProc.className = active === 'processing' ? activeBtnCls : inactiveBtnCls;
    if (btnFin) btnFin.className = active === 'finished' ? activeBtnCls : inactiveBtnCls;

    const procBadge = document.getElementById('tab-badge-stage-processing');
    const finBadge = document.getElementById('tab-badge-stage-finished');
    if (procBadge) procBadge.className = active === 'processing' ? activeBadgeCls : inactiveBadgeCls;
    if (finBadge) finBadge.className = active === 'finished' ? activeBadgeCls : inactiveBadgeCls;
  },

  switchStageTab: function(tab) {
    if (tab === 'processing' && !this._hasProcessingTab()) {
      tab = 'finished';
    }
    this.activeStageTab = tab === 'processing' ? 'processing' : 'finished';
    this._stageTabUserSelected = true;
    this._syncStageWorkspaceTabs(true);
    if (this.activeStageTab === 'processing') {
      this.renderProcessingQueue();
    } else {
      this.renderProductsRegistry();
    }
  },

  toggleSelectProcessingItem: function(productId, isChecked) {
    if (!this.processingSelectedIds) this.processingSelectedIds = new Set();
    if (isChecked) this.processingSelectedIds.add(productId);
    else this.processingSelectedIds.delete(productId);
    this.renderProcessingQueue();
  },

  toggleSelectProcessingGroup: function(groupKey, isChecked) {
    if (!this.processingSelectedIds) this.processingSelectedIds = new Set();
    const groups = this._groupProcessingItems(this.getMyProcessingItems());
    const grp = groups.find(g => g.key === groupKey);
    if (!grp) return;
    grp.items.forEach(it => {
      if (isChecked) this.processingSelectedIds.add(it.id);
      else this.processingSelectedIds.delete(it.id);
    });
    this.renderProcessingQueue();
  },

  toggleProcessingGroupExpand: function(groupKey) {
    if (!this.expandedProcessingGroups) this.expandedProcessingGroups = new Set();
    if (this.expandedProcessingGroups.has(groupKey)) {
      this.expandedProcessingGroups.delete(groupKey);
    } else {
      this.expandedProcessingGroups.add(groupKey);
    }
    this.renderProcessingQueue();
  },

  _groupProcessingItems: function(items) {
    const groups = [];
    const map = new Map();
    (items || []).forEach(it => {
      const codePart = String(it.item_code || it.name || it.id).toUpperCase();
      const stagePart = String(it.stage_key || '').toUpperCase();
      const key = `${codePart}::${stagePart}`;
      if (!map.has(key)) {
        const g = {
          key,
          item_code: it.item_code || '',
          name: it.name || it.item_code || 'Component',
          stage_key: it.stage_key || '',
          stage_name: it.stage_name || it.stage_key || 'Previous Unit',
          items: []
        };
        map.set(key, g);
        groups.push(g);
      }
      map.get(key).items.push(it);
    });
    return groups;
  },

  toggleSelectAllProcessing: function(isChecked) {
    const items = this.getMyProcessingItems();
    if (!this.processingSelectedIds) this.processingSelectedIds = new Set();
    this.processingSelectedIds.clear();
    if (isChecked) {
      items.forEach(it => this.processingSelectedIds.add(it.id));
    }
    this.renderProcessingQueue();
  },

  _updateProcessingWorkSelectedBtn: function() {
    const btn = document.getElementById('btn-processing-work-selected');
    const lbl = document.getElementById('btn-processing-work-selected-label');
    const selAll = document.getElementById('processing-select-all');
    const items = this.getMyProcessingItems();
    const count = this.processingSelectedIds ? this.processingSelectedIds.size : 0;
    if (btn) btn.disabled = count === 0;
    if (lbl) lbl.textContent = `Work on Selected (${count})`;
    if (selAll) {
      selAll.checked = items.length > 0 && count === items.length;
      selAll.indeterminate = count > 0 && count < items.length;
    }
  },

  renderProcessingQueue: function() {
    const tbody = document.getElementById('stage-processing-tbody');
    const badgeEl = document.getElementById('tab-badge-stage-processing');
    const myItems = this.getMyProcessingItems();

    if (badgeEl) badgeEl.textContent = String(myItems.length);

    // Keep only still-valid selections
    const validIds = new Set(myItems.map(it => it.id));
    this.processingSelectedIds = new Set(
      Array.from(this.processingSelectedIds || []).filter(id => validIds.has(id))
    );
    this._updateProcessingWorkSelectedBtn();

    if (!tbody) return;

    if (myItems.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="5" class="py-12 text-center text-gray-500">
            <div class="text-2xl mb-1.5">⚙️</div>
            <p class="font-bold text-xs text-gray-700">No components currently in your Processing queue.</p>
            <p class="text-[11px] text-gray-500 mt-1">Reserve available components from the previous Work Center to start working on them here.</p>
            <button type="button" onclick="StagePage.openAddProductModal()"
                    class="mt-3 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold inline-flex items-center space-x-1.5 shadow-sm">
              <span>🔒</span><span>Reserve Components</span>
            </button>
          </td>
        </tr>`;
      return;
    }

    if (!this.expandedProcessingGroups) this.expandedProcessingGroups = new Set();
    const groups = this._groupProcessingItems(myItems);

    const rowsHtml = [];
    groups.forEach(group => {
      const allBulk = group.items.every(it => it.is_traceable === false);

      // Non-traceable (batch) components: flat row(s) with no expandable tree
      if (allBulk) {
        group.items.forEach(item => {
          const itemChecked = this.processingSelectedIds.has(item.id);
          rowsHtml.push(`
            <tr class="hover:bg-indigo-50/30 transition-colors ${itemChecked ? 'bg-indigo-50/50' : 'bg-white'}">
              <td class="py-3 px-3 text-center">
                <input type="checkbox" ${itemChecked ? 'checked' : ''}
                       onchange="StagePage.toggleSelectProcessingItem('${item.id}', this.checked)"
                       class="rounded border-gray-300 text-indigo-600 focus:ring-indigo-500 cursor-pointer"
                       title="Select ${this._escapeHtml(item.name || item.item_code)}">
              </td>
              <td class="py-3 px-3">
                <div class="font-bold text-gray-900">${this._escapeHtml(item.name || item.item_code)}</div>
                <div class="flex items-center space-x-1.5 mt-0.5">
                  <span class="font-mono text-[10px] text-indigo-700 bg-indigo-50 px-1.5 py-0.2 rounded border border-indigo-100 font-bold">${this._escapeHtml(item.item_code || '')}</span>
                  <span class="px-1.5 py-0.2 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[9px] font-bold">📦 Batch</span>
                </div>
              </td>
              <td class="py-3 px-3">
                <span class="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 border border-slate-200 text-[11px] font-semibold">
                  ${this._escapeHtml(item.stage_name || item.stage_key || 'Previous Unit')}
                </span>
              </td>
              <td class="py-3 px-2 text-center font-extrabold text-emerald-700">
                ${this._escapeHtml(item.quantity || '1')}
              </td>
              <td class="py-3 px-3 text-right whitespace-nowrap space-x-1">
                <button type="button" onclick="StagePage.workOnProcessingItem('${item.id}')"
                        class="px-2.5 py-1 bg-indigo-600 hover:bg-indigo-700 text-white rounded text-xs font-bold transition-all inline-flex items-center space-x-1 shadow-xs"
                        title="Record stage parameters and release output">
                  <span>▶</span><span>Work</span>
                </button>
                <button type="button" onclick="StagePage.openInputComponentInfoModal('${item.id}')"
                        class="px-2 py-1 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 rounded text-xs font-bold transition-all inline-flex items-center space-x-1"
                        title="View recorded parameters & attached PDFs">
                  <span>ℹ️</span><span>Info</span>
                </button>
                <button type="button" onclick="StagePage.openDiscardInputFaultyModal('${item.id}')"
                        class="px-2 py-1 bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 rounded text-xs font-bold transition-all inline-flex items-center space-x-1"
                        title="Mark as faulty and return to originating Work Center">
                  <span>❌</span><span>Mark Faulty</span>
                </button>
                <button type="button" onclick="StagePage.releaseInputComponent('${item.id}')"
                        class="px-2 py-1 bg-white hover:bg-gray-50 text-gray-600 border border-gray-300 rounded text-xs font-semibold transition-all inline-flex items-center space-x-1"
                        title="Release reservation back to available stock">
                  <span>↩</span><span>Release</span>
                </button>
              </td>
            </tr>
          `);
        });
        return;
      }

      // Traceable component group: expandable tree (▸ / ▾) revealing indexed serial numbers
      const escKey = this._escapeHtml(group.key);
      const isExpanded = this.expandedProcessingGroups.has(group.key);
      const selectedInGroup = group.items.filter(it => this.processingSelectedIds.has(it.id)).length;
      const allSelected = selectedInGroup === group.items.length;
      const qtyDisplay = String(group.items.length);

      rowsHtml.push(`
        <tr class="hover:bg-indigo-50/30 transition-colors ${allSelected ? 'bg-indigo-50/50' : (isExpanded ? 'bg-slate-50/60' : 'bg-white')}">
          <td class="py-3 px-3 text-center">
            <input type="checkbox" ${allSelected ? 'checked' : ''}
                   data-proc-group-cb="${escKey}"
                   onchange="StagePage.toggleSelectProcessingGroup('${escKey}', this.checked)"
                   class="rounded border-gray-300 text-indigo-600 focus:ring-indigo-500 cursor-pointer"
                   title="Select all reserved units of ${this._escapeHtml(group.name)}">
          </td>
          <td class="py-3 px-3">
            <div class="flex items-center space-x-2.5">
              <button type="button" onclick="StagePage.toggleProcessingGroupExpand('${escKey}')"
                      class="w-6 h-6 rounded-md bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 flex items-center justify-center font-extrabold text-xs shrink-0 transition-colors"
                      title="${isExpanded ? 'Collapse serial numbers' : 'Expand to view individual serial numbers'}">
                ${isExpanded ? '▾' : '▸'}
              </button>
              <div class="min-w-0 cursor-pointer" onclick="StagePage.toggleProcessingGroupExpand('${escKey}')">
                <div class="font-bold text-gray-900">${this._escapeHtml(group.name)}</div>
                <div class="flex items-center space-x-1.5 mt-0.5">
                  <span class="font-mono text-[10px] text-indigo-700 bg-indigo-50 px-1.5 py-0.2 rounded border border-indigo-100 font-bold">${this._escapeHtml(group.item_code || '')}</span>
                  <span class="text-[10px] text-gray-500">click ▸ for UIDs</span>
                </div>
              </div>
            </div>
          </td>
          <td class="py-3 px-3">
            <span class="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 border border-slate-200 text-[11px] font-semibold">
              ${this._escapeHtml(group.stage_name)}
            </span>
          </td>
          <td class="py-3 px-2 text-center font-extrabold text-emerald-700">
            ${this._escapeHtml(qtyDisplay)}
          </td>
          <td class="py-3 px-3 text-right whitespace-nowrap space-x-1">
            <button type="button" onclick="StagePage.workOnProcessingGroup('${escKey}')"
                    class="px-2.5 py-1 bg-indigo-600 hover:bg-indigo-700 text-white rounded text-xs font-bold transition-all inline-flex items-center space-x-1 shadow-xs"
                    title="Record stage parameters and release output for this component">
              <span>▶</span><span>Work</span>
            </button>
            <button type="button" onclick="StagePage.toggleProcessingGroupExpand('${escKey}')"
                    class="px-2 py-1 bg-slate-100 hover:bg-indigo-50 text-slate-700 hover:text-indigo-700 border border-slate-200 rounded text-xs font-bold transition-all inline-flex items-center space-x-1"
                    title="Expand to view serial numbers, inspect info, or mark faulty">
              <span>${isExpanded ? '▾' : '▸'}</span><span>Units (${group.items.length})</span>
            </button>
          </td>
        </tr>
      `);

      // Expanded Tree: Index + UID followed by ▶Work, ℹ️Info, ❌Mark Faulty, ↩Release
      if (isExpanded) {
        group.items.forEach((item, idx) => {
          const itemChecked = this.processingSelectedIds.has(item.id);
          const itemUid = item.uid || item.serial_number || 'N/A';
          rowsHtml.push(`
            <tr class="bg-slate-50/80 hover:bg-indigo-50/40 transition-colors border-t border-slate-200/70">
              <td class="py-2.5 px-3 text-center">
                <input type="checkbox" ${itemChecked ? 'checked' : ''}
                       onchange="StagePage.toggleSelectProcessingItem('${item.id}', this.checked)"
                       class="rounded border-gray-300 text-indigo-600 focus:ring-indigo-500 cursor-pointer"
                       title="Select ${this._escapeHtml(itemUid)}">
              </td>
              <td class="py-2.5 px-3 pl-10" colspan="3">
                <div class="flex items-center space-x-2.5 border-l-2 border-indigo-300 pl-3">
                  <span class="inline-flex items-center justify-center min-w-[22px] h-5 px-1.5 rounded-full bg-indigo-100 text-indigo-800 font-mono font-bold text-[10px]">
                    ${idx + 1}
                  </span>
                  <button type="button" onclick="StagePage.openInputComponentInfoModal('${item.id}')"
                          class="font-mono font-extrabold text-indigo-800 bg-white hover:bg-indigo-50 px-2.5 py-0.5 rounded border border-indigo-200 text-[11px] transition-colors text-left shadow-2xs"
                          title="Open component info, recorded parameters & attached PDFs">
                    🆔 ${this._escapeHtml(itemUid)}
                  </button>
                </div>
              </td>
              <td class="py-2.5 px-3 text-right whitespace-nowrap space-x-1">
                <button type="button" onclick="StagePage.workOnProcessingItem('${item.id}')"
                        class="px-2 py-1 bg-indigo-600 hover:bg-indigo-700 text-white rounded text-[11px] font-bold transition-all inline-flex items-center space-x-1"
                        title="Work on this specific serial number">
                  <span>▶</span><span>Work</span>
                </button>
                <button type="button" onclick="StagePage.openInputComponentInfoModal('${item.id}')"
                        class="px-2 py-1 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 rounded text-[11px] font-bold transition-all inline-flex items-center space-x-1"
                        title="View recorded parameters, sub-components & attached PDFs">
                  <span>ℹ️</span><span>Info</span>
                </button>
                <button type="button" onclick="StagePage.openDiscardInputFaultyModal('${item.id}')"
                        class="px-2 py-1 bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 rounded text-[11px] font-bold transition-all inline-flex items-center space-x-1"
                        title="Mark this serial number as faulty and return to originating Work Center">
                  <span>❌</span><span>Mark Faulty</span>
                </button>
                <button type="button" onclick="StagePage.releaseInputComponent('${item.id}')"
                        class="px-2 py-1 bg-white hover:bg-gray-50 text-gray-600 border border-gray-300 rounded text-[11px] font-semibold transition-all inline-flex items-center space-x-1"
                        title="Release reservation back to available stock">
                  <span>↩</span><span>Release</span>
                </button>
              </td>
            </tr>
          `);
        });
      }
    });

    tbody.innerHTML = rowsHtml.join('');

    // Apply indeterminate checkbox states for partially selected traceable groups
    groups.forEach(group => {
      if (group.items.every(it => it.is_traceable === false)) return;
      const selectedInGroup = group.items.filter(it => this.processingSelectedIds.has(it.id)).length;
      if (selectedInGroup > 0 && selectedInGroup < group.items.length) {
        const cb = tbody.querySelector(`input[data-proc-group-cb="${CSS.escape(group.key)}"]`);
        if (cb) cb.indeterminate = true;
      }
    });
  },

  workOnProcessingGroup: async function(groupKey) {
    const groups = this._groupProcessingItems(this.getMyProcessingItems());
    const grp = groups.find(g => g.key === groupKey);
    if (!grp || grp.items.length === 0) {
      showToast('Reserved component group not found. Refreshing...', 'error');
      await this.refreshStageWorkspace();
      return;
    }
    const selectedSubset = grp.items.filter(it => this.processingSelectedIds && this.processingSelectedIds.has(it.id));
    await this._openWorkModalForReservedItems(selectedSubset.length > 0 ? selectedSubset : grp.items);
  },

  workOnProcessingItem: async function(productId) {
    const item = this.getMyProcessingItems().find(it => it.id === productId);
    if (!item) {
      showToast('Reserved component not found. Refreshing...', 'error');
      await this.refreshStageWorkspace();
      return;
    }
    await this._openWorkModalForReservedItems([item]);
  },

  workOnSelectedProcessingItems: async function() {
    const selIds = Array.from(this.processingSelectedIds || []);
    const chosen = this.getMyProcessingItems().filter(it => selIds.includes(it.id));
    if (chosen.length === 0) {
      showToast('Select at least one reserved component in Processing first.', 'error');
      return;
    }
    await this._openWorkModalForReservedItems(chosen);
  },

  _openWorkModalForReservedItems: async function(chosenItems) {
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: you are not assigned to work in this unit.', 'error');
      return;
    }
    const nameEl = document.getElementById('modal-product-stage-name');
    if (nameEl && this.currentStage) nameEl.textContent = this.currentStage.name;

    this.selectedReservedIds = new Set(chosenItems.map(it => it.id));
    this.selectedInputItems = chosenItems;
    const primaryIdx = (this.availableInputItems || []).findIndex(it => it.id === chosenItems[0].id);
    if (primaryIdx === -1) {
      this.availableInputItems = [...chosenItems, ...(this.availableInputItems || [])];
    }
    const idxToUse = (this.availableInputItems || []).findIndex(it => it.id === chosenItems[0].id);

    const modal = document.getElementById('modal-add-stage-product');
    if (modal) modal.classList.remove('hidden');

    await this.selectAddProductInput(idxToUse >= 0 ? idxToUse : 0, chosenItems);
  },

  openBoMModal: async function(productId) {
    try {
      const resp = await AuthAPI.getFinishedProductBoM(this.currentPU.id, productId);
      const prod = (resp.product && typeof resp.product === 'object') ? resp.product : { product_name: resp.product || 'Component', product_code: '', serial_number: '' };
      const bom = resp.bom || resp.bom_components || [];

      const modalTitle = document.getElementById('bom-modal-title');
      const modalSerial = document.getElementById('bom-modal-serial');
      const immContainer = document.getElementById('bom-modal-immutable-fields');
      const compContainer = document.getElementById('bom-modal-components-list');

      if (modalTitle) modalTitle.textContent = `${prod.product_name || 'Component'}${prod.product_code ? ` (${prod.product_code})` : ''}`;
      if (modalSerial) modalSerial.textContent = `SERIAL: ${prod.serial_number || 'N/A'}${prod.stage_name ? ` • ${prod.stage_name}` : ''}`;

      // Immutable Fields
      if (immContainer) {
        const imm = prod.immutable_fields || {};
        const entries = Object.entries(imm).filter(([k, v]) => v !== '' && v !== null && v !== undefined && !k.startsWith('source_'));
        if (entries.length === 0) {
          immContainer.innerHTML = `<span class="col-span-2 text-gray-400 italic">No custom immutable attributes recorded.</span>`;
        } else {
          immContainer.innerHTML = entries.map(([k, v]) => `
            <div class="p-2 bg-white rounded border border-gray-200">
              <span class="text-gray-500 font-bold block text-[10px]">${this._escapeHtml(k.replace(/_/g, ' '))}:</span>
              <span class="font-mono text-gray-900 font-bold text-xs">${this._formatDisplayParamValue(v)}</span>
            </div>
          `).join('');
        }
      }

      // Recursive Multi-Level BoM Component Tree
      const renderBomNodes = (nodes, depth = 0) => {
        return nodes.map((item, idx) => {
          const children = Array.isArray(item.children) ? item.children : [];
          const indentStyle = depth > 0 ? `margin-left: ${Math.min(depth, 4) * 18}px; border-left: 2px solid #c7d2fe;` : '';
          const snVal = item.allocated_serial_number || item.serial_number || '';
          const srcLabel = item.source_stage_name || item.source_stage_key || 'Master BoM';
          const compName = item.component_name || item.name || item.item_code || 'Component';
          const pdfList = Array.isArray(item.pdf_attachments) ? item.pdf_attachments : [];
          const pdfRowHtml = pdfList.length > 0 ? `
            <div class="mt-1.5 flex flex-wrap gap-1.5">
              ${pdfList.map(att => this._formatDisplayParamValue(att.ref || `pdf:${att.id}:${att.filename}`)).join('')}
            </div>` : '';
          return `
            <div style="${indentStyle}" class="${depth > 0 ? 'pl-3 bg-indigo-50/20' : 'bg-white'}">
              <div class="p-3 hover:bg-slate-50 transition-colors flex items-center justify-between gap-2">
                <div class="flex items-center space-x-3 min-w-0">
                  <div class="w-6 h-6 ${depth === 0 ? 'bg-indigo-50 text-indigo-700 border-indigo-200' : 'bg-purple-50 text-purple-700 border-purple-200'} font-mono font-bold text-[10px] flex items-center justify-center rounded border shrink-0">
                    ${depth === 0 ? idx + 1 : '↳'}
                  </div>
                  <div class="min-w-0">
                    <span class="font-bold text-gray-900 text-xs block truncate">${this._escapeHtml(compName)}</span>
                    <span class="font-mono text-gray-500 block text-[10px]">
                      Code: ${this._escapeHtml(item.item_code || 'N/A')} • Source: ${this._escapeHtml(srcLabel)} • Qty: ${this._escapeHtml(item.quantity || '1')}
                    </span>
                    ${pdfRowHtml}
                  </div>
                </div>
                <div class="text-right shrink-0">
                  <span class="text-[9px] text-gray-500 uppercase font-bold block">Allocated Serial</span>
                  <span class="font-mono font-bold text-[11px] ${snVal ? 'text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200' : 'text-gray-400 italic'}">
                    ${this._escapeHtml(snVal || 'Unserialized')}
                  </span>
                </div>
              </div>
              ${children.length > 0 ? `<div class="divide-y divide-indigo-100/60 border-t border-indigo-100/60">${renderBomNodes(children, depth + 1)}</div>` : ''}
            </div>`;
        }).join('');
      };

      if (compContainer) {
        if (bom.length === 0) {
          compContainer.innerHTML = `<div class="p-4 text-center text-gray-400 italic text-xs">No sub-components attached to this product's BoM.</div>`;
        } else {
          compContainer.innerHTML = renderBomNodes(bom, 0);
        }
      }

      const modal = document.getElementById('modal-interactive-bom');
      if (modal) modal.classList.remove('hidden');
    } catch (err) {
      showToast('Failed to load Bill of Materials: ' + err.message, 'error');
    }
  },

  openComponentTraceabilityModal: async function(productIdOrSerial) {
    if (!this.currentPU || !productIdOrSerial) return;
    try {
      const res = await AuthAPI.getProductDetail(this.currentPU.id, productIdOrSerial);
      const prod = res.product || res.data;
      if (!prod) {
        showToast('Component traceability record not found.', 'error');
        return;
      }

      const container = document.getElementById('comp-trace-content');
      if (!container) return;

      const imm = prod.immutable_fields || {};
      const params = prod.parameter_values || {};
      const isDropped = prod.status === 'DROPPED';
      const isFaulty = this.isProductFaulty(prod);
      const isPending = prod.status === 'PENDING_INSPECTION' || prod.inspection_status === 'PENDING';
      const poNum = imm.po_number || '—';
      const supplier = imm.supplier || imm.Manufacturer || imm.manufacturer || 'Approved Supplier';
      const createdDate = prod.created_at ? new Date(prod.created_at).toLocaleString() : '—';
      const stageName = prod.stage_key === 'RECEIVE' ? '1.1 Receive' : (prod.stage_key === 'VERIFY' ? '1.2 Verify' : (prod.stage_key === 'SCAN' ? '1.3 Scan' : (prod.stage_key === 'VERIFY_STORE' ? '1.2 Verify & Store' : prod.stage_key)));

      let statusBadge = `<span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">✅ AVAILABLE / IN STOCK</span>`;
      if (isDropped) {
        statusBadge = `<span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-slate-200 text-slate-800 border border-slate-400">🗑️ DROPPED (FAULTY)</span>`;
      } else if (isFaulty) {
        statusBadge = `<span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-rose-100 text-rose-800 border border-rose-300">❌ QUARANTINED / FAULTY</span>`;
      } else if (isPending) {
        statusBadge = `<span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300">⏳ PENDING VERIFICATION</span>`;
      }

      const paramEntries = Object.entries(params);
      let paramsTable = `<p class="text-gray-400 italic">No stage parameters recorded yet.</p>`;
      if (paramEntries.length > 0) {
        paramsTable = `
          <table class="w-full text-left border border-gray-200 rounded-lg overflow-hidden mt-1.5 text-xs">
            <thead class="bg-gray-50 text-[10px] font-bold text-gray-500 uppercase border-b border-gray-200">
              <tr>
                <th class="py-1.5 px-2">Parameter</th>
                <th class="py-1.5 px-2">Value & Unit</th>
                <th class="py-1.5 px-2">Verified At</th>
                <th class="py-1.5 px-2">Inspector</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-gray-100">
              ${paramEntries.map(([k, v]) => {
                const isObj = (v && typeof v === 'object');
                const valTxt = isObj ? (v.value ?? '') : v;
                const unitTxt = isObj ? (v.unit || '') : '';
                const stageTxt = isObj ? (v.stage_key || stageName) : stageName;
                const byTxt = isObj ? (v.recorded_by || 'Operator') : 'Operator';
                return `
                <tr class="hover:bg-gray-50">
                  <td class="py-1.5 px-2 font-bold text-gray-900">${this._escapeHtml(k)}</td>
                  <td class="py-1.5 px-2 font-mono font-bold text-indigo-700">${this._formatDisplayParamValue(valTxt, unitTxt)}</td>
                  <td class="py-1.5 px-2 text-gray-500 font-mono text-[10px]">${this._escapeHtml(stageTxt)}</td>
                  <td class="py-1.5 px-2 text-gray-600">${this._escapeHtml(byTxt)}</td>
                </tr>
              `;
              }).join('')}
            </tbody>
          </table>
        `;
      }

      container.innerHTML = `
        <!-- Header Banner -->
        <div class="p-3.5 bg-slate-900 text-white rounded-xl flex items-center justify-between">
          <div>
            <div class="text-[10px] uppercase font-bold text-indigo-300">Traceable Component Unit</div>
            <div class="font-bold text-sm text-white mt-0.5">${prod.product_name || 'Component'}</div>
            <div class="font-mono text-[11px] text-gray-300">Code: ${prod.product_code}</div>
          </div>
          <div class="text-right">
            <span class="font-mono font-extrabold text-xs px-2.5 py-1 rounded bg-indigo-500/30 border border-indigo-400 text-indigo-200 block">
              🏷️ ${prod.serial_number}
            </span>
            <div class="mt-1">${statusBadge}</div>
          </div>
        </div>

        <!-- Lifecycle Milestones -->
        <div class="space-y-3 pt-1">
          <!-- Step 1: Procurement & Inbound -->
          <div class="p-3 bg-white border border-gray-200 rounded-xl">
            <div class="flex items-center space-x-2 font-bold text-gray-900 text-xs mb-2">
              <span class="w-5 h-5 rounded-full bg-blue-100 text-blue-700 flex items-center justify-center text-[10px] font-extrabold">1</span>
              <span>Inbound Procurement & Receipt</span>
            </div>
            <div class="grid grid-cols-2 sm:grid-cols-3 gap-2 text-[11px]">
              <div>
                <span class="text-gray-400 block text-[10px] uppercase font-bold">PO Number</span>
                <span class="font-mono font-bold text-indigo-700">${poNum}</span>
              </div>
              <div>
                <span class="text-gray-400 block text-[10px] uppercase font-bold">Supplier / Vendor</span>
                <span class="font-medium text-gray-800">${supplier}</span>
              </div>
              <div>
                <span class="text-gray-400 block text-[10px] uppercase font-bold">Received Location</span>
                <span class="font-medium text-gray-800">${imm.storage_location || imm['Storage Location'] || 'Receiving Bay'}</span>
              </div>
              <div>
                <span class="text-gray-400 block text-[10px] uppercase font-bold">Received By</span>
                <span class="font-medium text-gray-800">${prod.created_by || 'Operator'}</span>
              </div>
              <div class="sm:col-span-2">
                <span class="text-gray-400 block text-[10px] uppercase font-bold">Received Date</span>
                <span class="font-mono text-gray-600">${createdDate}</span>
              </div>
            </div>
          </div>

          <!-- Step 2: Quality Inspection & Verification -->
          <div class="p-3 bg-white border border-gray-200 rounded-xl">
            <div class="flex items-center space-x-2 font-bold text-gray-900 text-xs mb-2">
              <span class="w-5 h-5 rounded-full ${isFaulty ? 'bg-rose-100 text-rose-700' : 'bg-emerald-100 text-emerald-700'} flex items-center justify-center text-[10px] font-extrabold">2</span>
              <span>QA Verification Gate (Verify & Store)</span>
            </div>
            <div class="grid grid-cols-2 gap-2 text-[11px] mb-2">
              <div>
                <span class="text-gray-400 block text-[10px] uppercase font-bold">Inspection Verdict</span>
                <span class="font-bold ${isFaulty ? 'text-rose-700' : (isPending ? 'text-amber-700' : 'text-emerald-700')}">
                  ${prod.inspection_status || 'OK'}
                </span>
              </div>
              <div>
                <span class="text-gray-400 block text-[10px] uppercase font-bold">Current Work Center</span>
                <span class="font-mono font-bold text-gray-800">${stageName}</span>
              </div>
              ${isFaulty ? `
                <div class="col-span-2 p-2 bg-rose-50 border border-rose-200 rounded text-rose-900">
                  <span class="font-bold block text-[10px] uppercase text-rose-700">Quarantine Defect Notes:</span>
                  ${prod.defect_reason || imm.defect_reason || 'Out of tolerance'}
                </div>
              ` : ''}
            </div>
            <div>
              <span class="text-gray-500 font-bold block text-[10px] uppercase mb-1">Carried-Forward Parameters:</span>
              ${paramsTable}
            </div>
          </div>

          <!-- Step 3: Physical Storage & Identification -->
          <div class="p-3 bg-slate-50 border border-gray-200 rounded-xl">
            <div class="flex items-center justify-between text-[11px]">
              <div>
                <span class="text-gray-500 font-bold">Storage Location:</span>
                <span class="font-mono text-gray-800 font-bold ml-1">${imm['Storage Location'] || imm.storage_location || 'Component Storage'}</span>
              </div>
              <div class="font-mono text-gray-400 text-[10px]">
                UID: ${prod.id}
              </div>
            </div>
          </div>
        </div>
      `;

      const modal = document.getElementById('modal-component-traceability');
      if (modal) modal.classList.remove('hidden');
    } catch (err) {
      console.error('Failed to open component traceability:', err);
      showToast('Failed to load traceability record: ' + err.message, 'error');
    }
  },

  openEditStageModal: function() {
    if (!this.currentStage) return;
    const nameEl = document.getElementById('edit-stage-name');
    const seqEl = document.getElementById('edit-stage-seq');
    const descEl = document.getElementById('edit-stage-desc');

    if (nameEl) nameEl.value = this.currentStage.name;
    if (seqEl) seqEl.value = this.currentStage.sequence_num;
    if (descEl) descEl.value = this.currentStage.description || '';

    const modal = document.getElementById('modal-edit-stage');
    if (modal) modal.classList.remove('hidden');
  },

  submitUpdateStage: async function(event) {
    if (event) event.preventDefault();
    const name = document.getElementById('edit-stage-name')?.value.trim();
    const seq = parseInt(document.getElementById('edit-stage-seq')?.value, 10);
    const desc = document.getElementById('edit-stage-desc')?.value.trim();

    if (!name || isNaN(seq)) return;

    try {
      await AuthAPI.updatePipelineStage(this.currentPU.id, this.currentStage.id, {
        name: name,
        sequence_num: seq,
        description: desc
      });
      showToast('Pipeline stage updated successfully!', 'success');
      this.closeModals();
      await this.loadStageData();
    } catch (err) {
      showToast('Failed to update stage: ' + err.message, 'error');
    }
  },

  closeOverlayModal: function(modalId) {
    const el = document.getElementById(modalId);
    if (el) el.classList.add('hidden');
    if (modalId === 'modal-input-component-info') {
      this._compInfoHistory = [];
    }
  },

  closeModals: function() {
    this.pendingGeneratedTag = null;
    this._compInfoHistory = [];
    const modals = [
      'modal-edit-stage',
      'modal-interactive-bom',
      'modal-add-stage-product',
      'modal-add-stage-field',
      'modal-receive-intake',
      'modal-inspect-action',
      'modal-params-ledger',
      'modal-edit-product-properties',
      'modal-receive-create-po',
      'modal-receive-order-items',
      'modal-add-item-to-order',
      'modal-component-traceability',
      'modal-drop-faulty',
      'modal-bom-lot-csv',
      'modal-input-component-info',
      'modal-replace-input',
      'modal-discard-input-faulty',
      'modal-resolve-faulty'
    ];
    modals.forEach(id => {
      const el = document.getElementById(id);
      if (el) el.classList.add('hidden');
    });
  },

  filterByInspection: function(status) {
    this.currentInspectionFilter = status;
    this.renderProductsRegistry();
  },

  renderProductsRegistry: function() {
    const tbody = document.getElementById('stage-registry-tbody');
    const thead = document.getElementById('stage-registry-thead');
    const badgeEl = document.getElementById('stage-registry-count-badge');
    const btnAddProd = document.getElementById('btn-registry-add-product');
    const btnReceiveMat = document.getElementById('btn-receive-material');
    const btnUploadBomLotCsv = document.getElementById('btn-upload-bom-lot-csv');

    if (!tbody || !thead) return;

    const st = this.currentStage;
    const products = this.finishedProducts || [];
    const canWork = this.canWorkInCurrentStage();
    const stageKey = (this.currentStageKey || '').toUpperCase();

    // Strictly restrict Add Product / Receive Material / Upload BoM Lot CSV to assigned operators
    if (btnAddProd) {
      if (canWork && stageKey !== 'RECEIVE') btnAddProd.classList.remove('hidden');
      else btnAddProd.classList.add('hidden');
    }

    if (btnUploadBomLotCsv) {
      const isBomIntake = Boolean(st && (st.is_first_operational_unit || String(st.stage_role || '').toUpperCase() === 'INTAKE'));
      if (canWork && isBomIntake && stageKey !== 'RECEIVE') {
        btnUploadBomLotCsv.classList.remove('hidden');
      } else {
        btnUploadBomLotCsv.classList.add('hidden');
      }
    }

    // Receive Material Button visibility
    if (btnReceiveMat) {
      if (canWork && stageKey === 'RECEIVE') {
        btnReceiveMat.classList.remove('hidden');
      } else {
        btnReceiveMat.classList.add('hidden');
      }
    }

    // Render Faulty Quarantine Table for Incoming Inspection stages (VERIFY, VERIFY_STORE, INSPECT, ITP-01.*, etc.)
    const faultySection = document.getElementById('section-faulty-quarantine');
    const faultyTbody = document.getElementById('faulty-items-tbody');
    const faultyBadge = document.getElementById('faulty-items-count-badge');
    const isIncomingInspection = this.isIncomingInspectionStage();
    const isLegacyVerifyStage = (stageKey === 'VERIFY' || stageKey === 'VERIFY_STORE' || stageKey === 'INSPECT');
    const faultyProducts = products.filter(p => this.isProductFaulty(p));

    if (isLegacyVerifyStage) {
      if (faultySection) faultySection.classList.remove('hidden');
      if (faultyBadge) faultyBadge.textContent = `${faultyProducts.length} Faulty`;

      if (faultyTbody) {
        if (faultyProducts.length === 0) {
          faultyTbody.innerHTML = `
            <tr>
              <td colspan="7" class="py-6 text-center text-emerald-700 bg-emerald-50/20 text-xs font-semibold">
                <span>🛡️ No faulty items quarantined. All inspected components passed quality specifications!</span>
              </td>
            </tr>
          `;
        } else {
          faultyTbody.innerHTML = faultyProducts.map(p => {
            const imm = p.immutable_fields || {};
            const mfr = imm.Manufacturer || imm.manufacturer || '—';
            const inspectedBy = imm.returned_by || p.created_by || 'QA Inspector';
            const dateStr = imm.returned_at
              ? new Date(imm.returned_at).toLocaleString()
              : (p.created_at ? new Date(p.created_at).toLocaleString() : '—');
            const returnedTag = imm.returned_from_stage
              ? `<div class="mt-1"><span class="px-1.5 py-0.5 rounded bg-amber-100 text-amber-900 border border-amber-300 text-[10px] font-bold">↩ Returned from ${this._escapeHtml(imm.returned_from_stage_name || imm.returned_from_stage)}</span></div>`
              : '';
            const confirmedTag = imm.faulty_confirmed
              ? `<div class="mt-0.5 text-[10px] font-semibold text-rose-700">Confirmed Faulty by ${this._escapeHtml(imm.faulty_confirmed_by || 'Operator')}</div>`
              : '';
            return `
              <tr class="hover:bg-rose-50/40 transition-colors">
                <td class="py-2.5 px-3">
                  <button type="button" onclick="StagePage.openInputComponentInfoModal('${p.id}')"
                          class="font-mono font-bold text-rose-900 bg-rose-100/70 hover:bg-rose-200/80 px-2 py-0.5 rounded border border-rose-300 text-[11px] transition-colors"
                          title="Inspect recorded parameters & attached PDFs">
                    ${this._escapeHtml(p.serial_number)}
                  </button>
                </td>
                <td class="py-2.5 px-3">
                  <div class="font-bold text-gray-900">${this._escapeHtml(p.product_name)}</div>
                  <div class="font-mono text-[10px] text-gray-500">${this._escapeHtml(p.product_code)}</div>
                </td>
                <td class="py-2.5 px-3 max-w-sm">
                  <span class="font-bold text-rose-800 text-xs">${this._escapeHtml(p.defect_reason || 'Non-conforming item')}</span>
                  ${returnedTag}
                  ${confirmedTag}
                </td>
                <td class="py-2.5 px-3 text-center">
                  <span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-rose-200 text-rose-900 border border-rose-400">
                    ❌ FAULTY
                  </span>
                </td>
                <td class="py-2.5 px-3 text-gray-700 font-medium">${this._escapeHtml(mfr)}</td>
                <td class="py-2.5 px-3 text-gray-700 text-xs">
                  <div class="inline-flex items-center space-x-1.5 font-bold text-rose-900">
                    <span class="w-2 h-2 rounded-full bg-rose-500"></span>
                    <span class="truncate max-w-[130px]" title="${this._escapeHtml(inspectedBy)}">${this._escapeHtml(inspectedBy)}</span>
                  </div>
                  <div class="text-[10px] text-gray-400 mt-0.5">${dateStr}</div>
                </td>
                <td class="py-2.5 px-3 text-right whitespace-nowrap space-x-1">
                  ${canWork ? `
                    <button type="button" onclick="StagePage.openResolveFaultyModal('${p.id}')"
                            class="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded text-xs font-bold transition-all inline-flex items-center space-x-1 shadow-sm"
                            title="Fix this faulty component or confirm it as faulty">
                      <span>🔧</span><span>Fix / Disposition</span>
                    </button>
                    ${isIncomingInspection ? `
                      <button type="button" onclick="StagePage.openDropFaultyModal('${p.id}', 'stage')"
                              class="px-2.5 py-1 bg-rose-600 hover:bg-rose-700 text-white rounded text-xs font-bold transition-all inline-flex items-center space-x-1 shadow-sm"
                              title="Drop / scrap this faulty component">
                        <span>🗑️</span><span>Drop</span>
                      </button>
                    ` : ''}
                  ` : `
                    <button type="button" onclick="StagePage.openInputComponentInfoModal('${p.id}')"
                            class="px-2.5 py-1 bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 rounded text-xs font-bold transition-all inline-flex items-center space-x-1"
                            title="View component info (Read-only)">
                      <span>ℹ️</span><span>Info</span>
                    </button>
                  `}
                </td>
              </tr>
            `;
          }).join('');
        }
      }
    } else {
      if (faultySection) faultySection.classList.add('hidden');
    }

    // Determine products to show in Main Table
    let mainTableProducts = products;
    if (isLegacyVerifyStage) {
      // In Verify, the main table displays incoming intakes awaiting inspection or active items
      mainTableProducts = products.filter(p => !this.isProductFaulty(p));
    }

    // Update Inspection Filter Tab Counts & Active Styles
    const allCount = mainTableProducts.length;
    const okCount = mainTableProducts.filter(p => !this.isProductFaulty(p) && p.status !== 'PENDING_INSPECTION').length;
    const faultyTotalCount = faultyProducts.length;

    const cAll = document.getElementById('filter-count-all');
    const cOk = document.getElementById('filter-count-ok');
    const cFlt = document.getElementById('filter-count-faulty');
    if (cAll) cAll.textContent = allCount;
    if (cOk) cOk.textContent = okCount;
    if (cFlt) cFlt.textContent = faultyTotalCount;

    const btnFilterAll = document.getElementById('filter-btn-all');
    const btnFilterOk = document.getElementById('filter-btn-ok');
    const btnFilterFaulty = document.getElementById('filter-btn-faulty');
    const currentFilter = this.currentInspectionFilter || 'ALL';

    if (btnFilterAll) {
      btnFilterAll.className = currentFilter === 'ALL'
        ? 'px-3 py-1.5 rounded-lg font-bold bg-indigo-600 text-white shadow-sm transition-all flex items-center space-x-1'
        : 'px-3 py-1.5 rounded-lg font-bold bg-white text-gray-700 hover:bg-gray-50 border border-gray-200 transition-all flex items-center space-x-1';
    }
    if (btnFilterOk) {
      btnFilterOk.className = currentFilter === 'OK'
        ? 'px-3 py-1.5 rounded-lg font-bold bg-emerald-600 text-white shadow-sm transition-all flex items-center space-x-1'
        : 'px-3 py-1.5 rounded-lg font-bold bg-white text-emerald-700 hover:bg-emerald-50 border border-emerald-300 transition-all flex items-center space-x-1';
    }
    if (btnFilterFaulty) {
      btnFilterFaulty.className = currentFilter === 'FAULTY'
        ? 'px-3 py-1.5 rounded-lg font-bold bg-rose-600 text-white shadow-sm transition-all flex items-center space-x-1'
        : 'px-3 py-1.5 rounded-lg font-bold bg-white text-rose-700 hover:bg-rose-50 border border-rose-300 transition-all flex items-center space-x-1';
    }

    // Apply Filter
    let displayProducts = mainTableProducts;
    if (currentFilter === 'OK') {
      displayProducts = mainTableProducts.filter(p => !this.isProductFaulty(p) && p.status !== 'PENDING_INSPECTION');
    } else if (currentFilter === 'FAULTY') {
      displayProducts = faultyProducts;
    }

    if (badgeEl) badgeEl.textContent = `${displayProducts.length} of ${products.length} Products`;
    const finTabBadge = document.getElementById('tab-badge-stage-finished');
    if (finTabBadge) finTabBadge.textContent = String(mainTableProducts.length);

    // Dynamic custom fields defined on this stage
    const customFields = (st && st.custom_fields && Array.isArray(st.custom_fields)) ? st.custom_fields : [];
    const standardKeys = ['quantity', 'storage location', 'storage', 'manufacturer', 'manufacture'];
    const dynamicFields = customFields.filter(f => !standardKeys.includes(f.toLowerCase().trim()));

    // Dynamic thead
    thead.innerHTML = `
      <tr>
        <th class="py-2.5 px-3">UID / Serial</th>
        <th class="py-2.5 px-3">Product Name & Code</th>
        <th class="py-2.5 px-3 text-center">Status</th>
        <th class="py-2.5 px-3">Notes / Defect</th>
        <th class="py-2.5 px-2 text-center">Quantity</th>
        <th class="py-2.5 px-3">Storage Location</th>
        <th class="py-2.5 px-3">Manufacturer / Vendor</th>
        ${dynamicFields.map(f => `<th class="py-2.5 px-3">${f}</th>`).join('')}
        <th class="py-2.5 px-3 text-center">Parameters</th>
        <th class="py-2.5 px-3">Registered By / Date</th>
        <th class="py-2.5 px-3 text-right">Actions</th>
      </tr>
    `;

    // Dynamic tbody
    if (displayProducts.length === 0) {
      const colSpan = 10 + dynamicFields.length;
      let emptyMsg = 'No products registered in this stage yet.';
      if (stageKey === 'RECEIVE') {
        emptyMsg = 'No material received yet. Click "📥 Receive Material" above to log vendor parts.';
      } else if (stageKey === 'VERIFY' || stageKey === 'VERIFY_STORE' || stageKey === 'INSPECT') {
        emptyMsg = 'No pending intakes found. Received items from Receive will appear here for verification.';
      } else if (stageKey === 'SCAN' || stageKey === 'STORE' || stageKey === 'STORE_KIT') {
        emptyMsg = 'No conforming inventory in store yet. Verified OK items from Verify will automatically move here.';
      } else if (currentFilter === 'FAULTY') {
        emptyMsg = 'No faulty/rejected products recorded.';
      }

      tbody.innerHTML = `
        <tr>
          <td colspan="${colSpan}" class="py-12 text-center text-gray-400">
            <div class="text-2xl mb-1">${currentFilter === 'FAULTY' ? '🛡️' : (stageKey === 'RECEIVE' ? '📥' : '📦')}</div>
            <p class="font-medium text-xs text-gray-600">${emptyMsg}</p>
            ${stageKey === 'RECEIVE' && canWork ? `
              <button onclick="StagePage.openReceiveIntakeModal()" class="mt-3 px-4 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-xs font-bold inline-flex items-center space-x-1">
                <span>📥</span><span>Receive Material</span>
              </button>
            ` : ''}
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = displayProducts.map(p => {
      const imm = p.immutable_fields || {};
      const qty = imm['Quantity'] || imm['quantity'] || '1';
      const storage = imm['Storage Location'] || imm['storage'] || imm['Storage'] || '—';
      const manufacturer = imm['Manufacturer'] || imm['manufacturer'] || imm['Manufacture'] || '—';
      const dateStr = p.created_at ? new Date(p.created_at).toLocaleDateString() : '--';
      const createdBy = p.created_by || 'Admin';

      const isFaulty = this.isProductFaulty(p);
      const isPending = p.status === 'PENDING_INSPECTION' || p.inspection_status === 'PENDING';
      const isReserved = p.status === 'RESERVED';
      const bomCount = typeof p.bom_count === 'number' ? p.bom_count : ((p.bom_components || []).length);

      let statusBadge = `<span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">✅ AVAILABLE</span>`;
      if (isReserved) {
        statusBadge = `<span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-purple-100 text-purple-900 border border-purple-300" title="Reserved for ${this._escapeHtml(p.reserved_for_stage || 'downstream unit')}">🔒 RESERVED (${this._escapeHtml(p.reserved_by_name || p.reserved_by || 'User')})</span>`;
      } else if (isFaulty) {
        statusBadge = `<span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-rose-100 text-rose-800 border border-rose-300">❌ FAULTY</span>`;
      } else if (isPending) {
        statusBadge = `<span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300">⏳ PENDING INSPECTION</span>`;
      } else if (stageKey === 'RECEIVE') {
        statusBadge = `<span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-blue-100 text-blue-900 border border-blue-300">📥 RECEIVED</span>`;
      } else if (stageKey === 'SCAN' || stageKey === 'VERIFY_STORE' || stageKey === 'STORE' || stageKey === 'STORE_KIT') {
        statusBadge = `<span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">📦 IN STOCK</span>`;
      }

      const returnedFromPill = (isFaulty && imm.returned_from_stage)
        ? `<div class="mt-1"><span class="inline-block px-1.5 py-0.5 rounded bg-amber-100 text-amber-900 border border-amber-300 text-[10px] font-bold">↩ Returned from ${this._escapeHtml(imm.returned_from_stage_name || imm.returned_from_stage)}</span></div>`
        : '';
      const defectNote = isFaulty
        ? `<span class="text-rose-700 font-bold text-xs leading-snug line-clamp-2" title="${this._escapeHtml(p.defect_reason || 'Out of spec')}">${this._escapeHtml(p.defect_reason || 'Out of spec')}</span>${returnedFromPill}`
        : (isPending ? `<span class="text-amber-700 font-medium text-[11px]">Awaiting QA verification</span>` : `<span class="text-gray-400 italic text-[11px]">Conforming</span>`);

      const recordedParamsCount = Object.keys(p.parameter_values || {}).length;

      const dynamicCells = dynamicFields.map(f => {
        const val = imm[f];
        const rendered = val ? this._formatDisplayParamValue(val) : '—';
        return `<td class="py-2.5 px-3 font-medium text-gray-700">${rendered}</td>`;
      }).join('');

      return `
        <tr class="hover:bg-slate-50 transition-colors ${isFaulty ? 'bg-rose-50/20' : (isPending ? 'bg-amber-50/20' : '')}">
          <td class="py-2.5 px-3">
            <div class="flex flex-col space-y-0.5">
              <button type="button" onclick="StagePage.openComponentTraceabilityModal('${p.id}')"
                      class="font-mono font-extrabold text-indigo-700 bg-indigo-50/70 hover:bg-indigo-100/90 px-2 py-0.5 rounded border border-indigo-100 text-[11px] transition-colors cursor-pointer text-left w-fit"
                      title="Click to view full component traceability lifecycle">
                🆔 ${this._escapeHtml(p.uid || p.serial_number)}
              </button>
              ${p.uid && p.serial_number && p.uid !== p.serial_number ? `<span class="font-mono text-[10px] text-gray-500 pl-1">SN: ${this._escapeHtml(p.serial_number)}</span>` : ''}
            </div>
          </td>
          <td class="py-2.5 px-3">
            <div class="font-bold text-gray-900">${p.product_name}</div>
            <div class="font-mono text-[10px] text-gray-500">${p.product_code}</div>
          </td>
          <td class="py-2.5 px-3 text-center">
            ${statusBadge}
          </td>
          <td class="py-2.5 px-3 max-w-xs">
            ${defectNote}
          </td>
          <td class="py-2.5 px-2 text-center font-bold text-emerald-700 bg-emerald-50/30 rounded">
            ${qty}
          </td>
          <td class="py-2.5 px-3 text-gray-700 font-medium">
            <span class="inline-flex items-center space-x-1">
              <span>📍</span><span>${storage}</span>
            </span>
          </td>
          <td class="py-2.5 px-3 text-gray-700 font-medium">
            <span class="inline-flex items-center space-x-1">
              <span>🏭</span><span>${manufacturer}</span>
            </span>
          </td>
          ${dynamicCells}
          <td class="py-2.5 px-3 text-center">
            <button onclick="StagePage.openParametersLedgerModal('${p.id}')"
                    class="px-2 py-0.5 rounded text-[10px] font-bold bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 transition-all inline-flex items-center space-x-1"
                    title="View Carried-Forward Parameters Ledger">
              <span>📊</span><span>${recordedParamsCount} Params</span>
            </button>
          </td>
          <td class="py-2.5 px-3 text-gray-700 text-xs">
            <div class="inline-flex items-center space-x-1.5 font-bold text-gray-800">
              <span class="w-2 h-2 rounded-full bg-indigo-500"></span>
              <span class="truncate max-w-[140px]" title="${createdBy}">${createdBy}</span>
            </div>
            <div class="text-[10px] text-gray-400 mt-0.5">${dateStr}</div>
          </td>
          <td class="py-2.5 px-3 text-right space-x-1 whitespace-nowrap">
            ${canWork && (stageKey === 'VERIFY' || stageKey === 'VERIFY_STORE' || stageKey === 'INSPECT' || isPending) ? `
              <button onclick="StagePage.openInspectActionModal('${p.id}')"
                      class="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded text-xs font-bold transition-all inline-flex items-center space-x-1 shadow-sm"
                      title="Perform Quality Inspection & Categorize Traceability">
                <span>🔍</span><span>Inspect</span>
              </button>
            ` : ''}
            ${canWork ? `
              <button onclick="StagePage.openEditProductPropertiesModal('${p.id}')"
                      class="px-2.5 py-1 bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-300 rounded text-xs font-bold transition-all inline-flex items-center space-x-1"
                      title="Edit mutable properties">
                <span>✏️</span><span>Edit</span>
              </button>
            ` : ''}
            ${canWork && isFaulty ? `
              <button type="button" onclick="StagePage.openResolveFaultyModal('${p.id}')"
                      class="px-2.5 py-1 bg-emerald-600 hover:bg-emerald-700 text-white rounded text-xs font-bold transition-all inline-flex items-center space-x-1 shadow-sm"
                      title="Fix this faulty component or keep it as faulty">
                <span>🔧</span><span>Fix</span>
              </button>
            ` : ''}
            ${canWork && isIncomingInspection && isFaulty ? `
              <button type="button" onclick="StagePage.openDropFaultyModal('${p.id}', 'stage')"
                      class="px-2.5 py-1 bg-rose-600 hover:bg-rose-700 text-white rounded text-xs font-bold transition-all inline-flex items-center space-x-1 shadow-sm"
                      title="Drop / scrap this faulty component">
                <span>🗑️</span><span>Drop</span>
              </button>
            ` : ''}
            <button onclick="StagePage.openBoMModal('${p.id}')"
                    class="px-2.5 py-1 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 rounded text-xs font-bold transition-all inline-flex items-center space-x-1"
                    title="View full component Bill of Materials">
              <span>🧬</span><span>BoM${bomCount > 0 ? ` (${bomCount})` : ''}</span>
            </button>
          </td>
        </tr>
      `;
    }).join('');
  },

  // ==========================================
  // RECEIVE MATERIAL INTAKE CONTROLLERS
  // ==========================================
  openReceiveIntakeModal: async function() {
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can receive material.', 'error');
      return;
    }
    try {
      const select = document.getElementById('receive-comp-select');
      const submitBtn = document.querySelector('#form-receive-intake button[type="submit"]');
      const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();

      // Retrieve admin-configured inputs for current stage
      const stageInputs = (this.currentStage && ((this.currentStage.bom_inputs && this.currentStage.bom_inputs.length > 0) ? this.currentStage.bom_inputs : this.currentStage.input_items)) || [];

      if (select) {
        if (!isServerAdmin) {
          // For non-admin user: ONLY show components defined in input by admin
          if (stageInputs.length === 0) {
            select.innerHTML = '<option value="">⚠️ No input components configured for this stage by the administrator.</option>';
            if (submitBtn) submitBtn.disabled = true;
          } else {
            if (submitBtn) submitBtn.disabled = false;
            select.innerHTML = '<option value="">-- Select Configured Input Component --</option>' +
              stageInputs.map(c => {
                const code = c.item_code || c.component_id || c.code;
                const name = c.name || c.component_name || code;
                const qty = c.quantity || 1;
                const unit = c.unit || 'PCS';
                return `
                  <option value="${code}" data-name="${encodeURIComponent(name)}" data-unit="${encodeURIComponent(unit)}" data-desc="${encodeURIComponent(c.description || '')}">
                    ${name}(${code}) (${qty} ${unit})
                  </option>
                `;
              }).join('');
          }
        } else {
          // Server Admin: can pick from defined stage inputs or full Master BoM
          if (submitBtn) submitBtn.disabled = false;
          const puId = this.puId || sessionStorage.getItem('masar_active_tenant_pu_id');
          const resp = await SettingsAPI.listMasterBomComponents('', puId);
          const components = (resp && (resp.components || resp.data)) || [];
          if (components.length === 0) {
            select.innerHTML = '<option value="">No components in Master BoM superset. Define in Settings.</option>';
          } else {
            select.innerHTML = '<option value="">-- Select Master BoM Component --</option>' +
              components.map(c => `
                <option value="${c.component_id}" data-name="${encodeURIComponent(c.component_name)}" data-desc="${encodeURIComponent(c.description || '')}">
                  ${c.component_name}(${c.component_id})
                </option>
              `).join('');
          }
        }
      }
      document.getElementById('receive-qty-input').value = '1';
      document.getElementById('receive-unit-input').value = 'pcs';
      document.getElementById('receive-vendor-input').value = '';
      document.getElementById('receive-po-input').value = '';
      document.getElementById('receive-notes-input').value = '';

      const modal = document.getElementById('modal-receive-intake');
      if (modal) modal.classList.remove('hidden');
    } catch (err) {
      console.error('Failed to load components for receive intake:', err);
      showToast('Failed to load components: ' + err.message, 'error');
    }
  },

  onReceiveCompChange: function(compId) {
    const select = document.getElementById('receive-comp-select');
    if (!select || !compId) return;
    const selectedOption = select.options[select.selectedIndex];
    const unit = selectedOption ? decodeURIComponent(selectedOption.getAttribute('data-unit') || '') : '';
    if (unit) {
      const unitInput = document.getElementById('receive-unit-input');
      if (unitInput) unitInput.value = unit;
    }
  },

  submitReceiveIntake: async function(event) {
    if (event) event.preventDefault();
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can receive material.', 'error');
      return;
    }
    const select = document.getElementById('receive-comp-select');
    const compId = select ? select.value : '';
    if (!compId) {
      showToast('Please select a valid input component.', 'error');
      return;
    }
    const selectedOption = select.options[select.selectedIndex];
    const compName = selectedOption ? decodeURIComponent(selectedOption.getAttribute('data-name') || '') : compId;

    const qty = parseInt(document.getElementById('receive-qty-input').value) || 1;
    const unit = document.getElementById('receive-unit-input').value.trim() || 'pcs';
    const vendor = document.getElementById('receive-vendor-input').value.trim() || 'External Supplier';
    const po = document.getElementById('receive-po-input').value.trim() || '';
    const notes = document.getElementById('receive-notes-input').value.trim() || '';

    const batchSerial = `INTAKE-${compId}-${Date.now().toString(36).toUpperCase()}`;

    const user = AuthState.getUser();
    const operator = (user && (user.full_name || user.email)) || 'Receiving Operator';

    try {
      await AuthAPI.createFinishedProduct(this.currentPU.id, 'RECEIVE', {
        product_code: compId,
        product_name: compName,
        serial_number: batchSerial,
        status: 'PENDING_INSPECTION',
        inspection_status: 'PENDING',
        component_origin: 'PROCURED',
        created_by: operator,
        immutable_fields: {
          'Quantity': String(qty),
          'quantity': String(qty),
          'Unit': unit,
          'unit': unit,
          'Storage Location': 'Receiving Bay / Airlock',
          'storage': 'Receiving Bay / Airlock',
          'Manufacturer': vendor,
          'manufacturer': vendor,
          'po_number': po,
          'notes': notes,
          'intake_batch': batchSerial
        }
      });

      showToast(`Material ${compId} (${qty} ${unit}) received! Flowed to Inspect unit.`, 'success');
      this.closeModals();
      await this.loadFinishedProducts();
    } catch (err) {
      console.error('Receive Intake error:', err);
      showToast('Failed to receive intake: ' + err.message, 'error');
    }
  },

  // ==========================================
  // QA INSPECTION & TRACEABILITY CONTROLLERS
  // ==========================================
  onTraceabilityChange: function() {
    const radios = document.getElementsByName('inspect-traceability');
    let isTraceable = true;
    radios.forEach(r => {
      if (r.checked) isTraceable = (r.value === 'TRACEABLE');
    });

    const traceableSec = document.getElementById('inspect-traceable-section');
    const nonTraceableSec = document.getElementById('inspect-nontraceable-section');
    if (isTraceable) {
      if (traceableSec) traceableSec.classList.remove('hidden');
      if (nonTraceableSec) nonTraceableSec.classList.add('hidden');
    } else {
      if (traceableSec) traceableSec.classList.add('hidden');
      if (nonTraceableSec) nonTraceableSec.classList.remove('hidden');
    }
  },

  onInspectBatchVerdictChange: function() {
    const radios = document.getElementsByName('inspect-batch-verdict');
    let verdict = 'OK';
    radios.forEach(r => { if (r.checked) verdict = r.value; });

    const defectGroup = document.getElementById('inspect-batch-defect-group');
    if (defectGroup) {
      if (verdict === 'FAULTY') {
        defectGroup.classList.remove('hidden');
      } else {
        defectGroup.classList.add('hidden');
      }
    }
  },

  renderInspectUnitsTable: function(qty, prod) {
    const tbody = document.getElementById('inspect-units-tbody');
    if (!tbody) return;

    qty = Math.max(1, parseInt(qty) || 1);
    const code = prod.product_code || 'UNIT';
    const imm = prod.immutable_fields || {};
    const defaultMfr = imm.Manufacturer || imm.manufacturer || '';
    const timestamp = Date.now().toString(36).toUpperCase();

    let rowsHtml = '';
    for (let i = 1; i <= qty; i++) {
      const defaultSn = qty === 1 && prod.serial_number && !prod.serial_number.startsWith('INTAKE-')
        ? prod.serial_number
        : `SN-${code}-${timestamp}-${String(i).padStart(3, '0')}`;

      rowsHtml += `
        <tr class="inspect-unit-row hover:bg-slate-50 transition-colors" data-unit-index="${i}">
          <td class="py-2 px-3 font-bold text-gray-500 font-mono text-[11px]">
            #${i}
          </td>
          <td class="py-2 px-3">
            <input type="text" class="inspect-unit-sn w-full px-2.5 py-1 text-xs border border-gray-300 rounded-lg font-mono font-bold text-indigo-900 focus:ring-1 focus:ring-indigo-500"
                   value="${defaultSn}" required placeholder="Unique SN (e.g. SN-${code}-00${i})">
          </td>
          <td class="py-2 px-3">
            <input type="text" class="inspect-unit-mfr w-full px-2.5 py-1 text-xs border border-gray-300 rounded-lg focus:ring-1 focus:ring-indigo-500"
                   value="${defaultMfr}" placeholder="Manufacturer / Lot">
          </td>
          <td class="py-2 px-3 text-center whitespace-nowrap">
            <select class="inspect-unit-verdict px-2 py-1 text-xs font-bold rounded-lg border border-gray-300 bg-white focus:ring-1 focus:ring-indigo-500"
                    onchange="StagePage.onUnitVerdictChange(this, ${i})">
              <option value="OK" class="text-emerald-700 font-bold">✅ OK</option>
              <option value="FAULTY" class="text-rose-700 font-bold">❌ FAULTY</option>
            </select>
          </td>
          <td class="py-2 px-3">
            <input type="text" class="inspect-unit-defect w-full px-2.5 py-1 text-xs border border-rose-200 rounded-lg bg-rose-50/20 text-rose-900 hidden placeholder-rose-400"
                   placeholder="Defect non-conformance notes...">
          </td>
        </tr>
      `;
    }
    tbody.innerHTML = rowsHtml;
  },

  onUnitVerdictChange: function(selectEl, unitIndex) {
    const row = selectEl.closest('tr');
    if (!row) return;
    const defectInput = row.querySelector('.inspect-unit-defect');
    if (selectEl.value === 'FAULTY') {
      selectEl.className = 'inspect-unit-verdict px-2 py-1 text-xs font-bold rounded-lg border-2 border-rose-400 bg-rose-50 text-rose-800';
      row.classList.add('bg-rose-50/30');
      if (defectInput) {
        defectInput.classList.remove('hidden');
        defectInput.focus();
      }
    } else {
      selectEl.className = 'inspect-unit-verdict px-2 py-1 text-xs font-bold rounded-lg border border-gray-300 bg-white text-emerald-700';
      row.classList.remove('bg-rose-50/30');
      if (defectInput) {
        defectInput.classList.add('hidden');
        defectInput.value = '';
      }
    }
  },

  openInspectActionModal: function(productId) {
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can perform inspections.', 'error');
      return;
    }
    const prod = this.finishedProducts.find(p => p.id === productId);
    if (!prod) return;

    document.getElementById('inspect-product-id').value = prod.id;
    document.getElementById('inspect-prod-name').textContent = prod.product_name || 'Component';
    document.getElementById('inspect-prod-code').textContent = prod.product_code || '—';
    document.getElementById('inspect-prod-serial').textContent = prod.serial_number || '—';

    const imm = prod.immutable_fields || {};
    const qty = parseInt(imm.Quantity || imm.quantity || '1') || 1;
    document.getElementById('inspect-batch-qty').value = qty;

    const qtyBadge = document.getElementById('inspect-prod-qty-badge');
    if (qtyBadge) qtyBadge.textContent = `${qty} ${imm.unit || 'pcs'}`;

    const unitsCountBadge = document.getElementById('inspect-units-count-badge');
    if (unitsCountBadge) unitsCountBadge.textContent = `${qty} Units`;

    // Reset radios
    const traceRadios = document.getElementsByName('inspect-traceability');
    traceRadios.forEach(r => { r.checked = (r.value === 'TRACEABLE'); });

    // Populate units table
    this.renderInspectUnitsTable(qty, prod);
    this.onTraceabilityChange();

    // Reset non-traceable options
    const batchRadios = document.getElementsByName('inspect-batch-verdict');
    batchRadios.forEach(r => { r.checked = (r.value === 'OK'); });
    const defectGroup = document.getElementById('inspect-batch-defect-group');
    if (defectGroup) defectGroup.classList.add('hidden');
    const defectReasonInput = document.getElementById('inspect-batch-defect-reason');
    if (defectReasonInput) defectReasonInput.value = '';

    const modal = document.getElementById('modal-inspect-action');
    if (modal) modal.classList.remove('hidden');
  },

  submitInspectAction: async function(event) {
    if (event) event.preventDefault();
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can record inspections.', 'error');
      return;
    }
    const prodId = document.getElementById('inspect-product-id').value;
    if (!prodId) return;

    const traceRadios = document.getElementsByName('inspect-traceability');
    let isTraceable = true;
    traceRadios.forEach(r => { if (r.checked) isTraceable = (r.value === 'TRACEABLE'); });

    const user = AuthState.getUser();
    const inspector = (user && user.full_name) || 'QA Inspector';

    try {
      if (isTraceable) {
        const rows = document.querySelectorAll('#inspect-units-tbody .inspect-unit-row');
        const serializedUnits = [];
        const seenSns = new Set();

        for (let row of rows) {
          const snInput = row.querySelector('.inspect-unit-sn');
          const sn = snInput ? snInput.value.trim() : '';
          if (!sn) {
            showToast('Every traceable unit requires a unique serial number.', 'error');
            if (snInput) snInput.focus();
            return;
          }
          if (seenSns.has(sn)) {
            showToast(`Duplicate serial number "${sn}" entered. Serial numbers must be unique.`, 'error');
            if (snInput) snInput.focus();
            return;
          }
          seenSns.add(sn);

          const verdictSelect = row.querySelector('.inspect-unit-verdict');
          const verdict = verdictSelect ? verdictSelect.value : 'OK';

          const defectInput = row.querySelector('.inspect-unit-defect');
          const defectReason = defectInput ? defectInput.value.trim() : '';

          if (verdict === 'FAULTY' && !defectReason) {
            showToast(`Please specify defect reason for faulty unit (${sn}).`, 'error');
            if (defectInput) defectInput.focus();
            return;
          }

          const mfrInput = row.querySelector('.inspect-unit-mfr');
          const mfr = mfrInput ? mfrInput.value.trim() : '';

          serializedUnits.push({
            serial_number: sn,
            inspection_status: verdict,
            defect_reason: verdict === 'FAULTY' ? defectReason : '',
            properties: {
              'Manufacturer': mfr,
              'manufacturer': mfr,
              'Storage Location': verdict === 'OK' ? 'Approved Store' : 'Quarantine Bay',
              'storage': verdict === 'OK' ? 'Approved Store' : 'Quarantine Bay',
              'inspected_by': inspector
            }
          });
        }

        await AuthAPI.inspectProduct(this.currentPU.id, prodId, {
          serialized_units: serializedUnits,
          recorded_by: inspector
        });

        const okCount = serializedUnits.filter(u => u.inspection_status === 'OK').length;
        const faultyCount = serializedUnits.length - okCount;
        showToast(`Inspection completed! ${okCount} units moved to Scan, ${faultyCount} quarantined.`, 'success');

      } else {
        // Non-Traceable bulk batch inspection
        const batchRadios = document.getElementsByName('inspect-batch-verdict');
        let batchVerdict = 'OK';
        batchRadios.forEach(r => { if (r.checked) batchVerdict = r.value; });

        const batchDefect = (document.getElementById('inspect-batch-defect-reason') ? document.getElementById('inspect-batch-defect-reason').value.trim() : '');
        if (batchVerdict === 'FAULTY' && !batchDefect) {
          showToast('Please specify defect reason for rejected batch.', 'error');
          return;
        }

        await AuthAPI.inspectProduct(this.currentPU.id, prodId, {
          inspection_status: batchVerdict,
          defect_reason: batchVerdict === 'FAULTY' ? batchDefect : '',
          recorded_by: inspector,
          properties: {
            'Storage Location': batchVerdict === 'OK' ? 'Approved Store' : 'Quarantine Bay',
            'storage': batchVerdict === 'OK' ? 'Approved Store' : 'Quarantine Bay'
          }
        });

        showToast(batchVerdict === 'OK' ? 'Bulk batch accepted and moved to Store!' : 'Bulk batch rejected and sent to Quarantine.', 'success');
      }

      this.closeModals();
      await this.loadFinishedProducts();
    } catch (err) {
      console.error('Inspection submit error:', err);
      showToast('Failed to record inspection: ' + err.message, 'error');
    }
  },

  // ==========================================
  // DROP FAULTY COMPONENT (INCOMING INSPECTION)
  // ==========================================
  openDropFaultyModal: function(productId, source = 'stage') {
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can drop faulty components.', 'error');
      return;
    }
    const pool = source === 'receive'
      ? (ReceiveWorkspace.faultyProducts || [])
      : (this.finishedProducts || []);
    const prod = pool.find(p => p.id === productId)
      || (this.finishedProducts || []).find(p => p.id === productId)
      || (ReceiveWorkspace.faultyProducts || []).find(p => p.id === productId);
    if (!prod) {
      showToast('Faulty component not found.', 'error');
      return;
    }

    const idEl = document.getElementById('drop-faulty-product-id');
    const srcEl = document.getElementById('drop-faulty-source');
    const snEl = document.getElementById('drop-faulty-serial');
    const nameEl = document.getElementById('drop-faulty-name');
    const codeEl = document.getElementById('drop-faulty-code');
    const defectEl = document.getElementById('drop-faulty-defect');
    const reasonEl = document.getElementById('drop-faulty-reason');

    if (idEl) idEl.value = prod.id;
    if (srcEl) srcEl.value = source || 'stage';
    if (snEl) snEl.textContent = prod.serial_number || '--';
    if (nameEl) nameEl.textContent = prod.product_name || 'Component';
    if (codeEl) codeEl.textContent = `Code: ${prod.product_code || '--'}`;
    if (defectEl) {
      const imm = prod.immutable_fields || {};
      defectEl.textContent = prod.defect_reason || imm.defect_reason || 'Non-conforming faulty item';
    }
    if (reasonEl) reasonEl.value = '';

    const modal = document.getElementById('modal-drop-faulty');
    if (modal) modal.classList.remove('hidden');
  },

  submitDropFaulty: async function(event) {
    if (event) event.preventDefault();
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can drop faulty components.', 'error');
      return;
    }

    const prodId = document.getElementById('drop-faulty-product-id')?.value || '';
    const source = document.getElementById('drop-faulty-source')?.value || 'stage';
    const dropReason = (document.getElementById('drop-faulty-reason')?.value || '').trim();
    const submitBtn = document.getElementById('btn-confirm-drop-faulty');

    if (!prodId || !this.currentPU) return;

    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Dropping...';
    }

    try {
      const stageKey = source === 'receive' ? 'RECEIVE' : (this.currentStageKey || '');
      const resp = await AuthAPI.dropFaultyProduct(this.currentPU.id, prodId, dropReason, stageKey);
      this.closeModals();
      showToast(resp.message || 'Faulty component dropped from incoming inspection.', 'success');
      if (source === 'receive') {
        await ReceiveWorkspace.refreshAll();
      } else {
        await this.loadFinishedProducts();
      }
    } catch (err) {
      console.error('Failed to drop faulty component:', err);
      showToast('Failed to drop faulty component: ' + err.message, 'error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = '<span>🗑️</span><span>Drop Component</span>';
      }
    }
  },

  // ==========================================
  // RECEIVED BoM LOT CSV UPLOAD CONTROLLERS
  // ==========================================
  openBomLotCsvModal: function() {
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation operators can upload BoM lots.', 'error');
      return;
    }
    const fileEl = document.getElementById('bom-lot-csv-file-input');
    if (fileEl) fileEl.value = '';
    const errBox = document.getElementById('bom-lot-csv-error-box');
    if (errBox) errBox.classList.add('hidden');
    document.getElementById('modal-bom-lot-csv')?.classList.remove('hidden');
  },

  downloadBomLotCsvSample: async function() {
    const header = 'component_id,component_name,category,is_traceable,description,po_number,batch_lot,quantity,serial_number,physical_condition,coc_received';
    const rows = [header];
    const puId = this.currentPU && this.currentPU.id;
    try {
      const res = await SettingsAPI.listMasterBomComponents('', puId);
      const comps = (res && (res.data || res.components)) || [];
      const traced = comps.find(c => c.is_traceable !== false);
      const untraced = comps.find(c => c.is_traceable === false);
      const csvEsc = (v) => {
        const s = String(v == null ? '' : v);
        return (s.includes(',') || s.includes('"') || s.includes('\n')) ? `"${s.replace(/"/g, '""')}"` : s;
      };
      if (traced) {
        rows.push([
          traced.component_id, traced.component_name, traced.category || '', 'true', traced.description || '',
          'PO-2026-001', 'LOT-2026-A1', '2', `${traced.component_id}-SN001|${traced.component_id}-SN002`, 'OK', 'YES'
        ].map(csvEsc).join(','));
      }
      if (untraced) {
        rows.push([
          untraced.component_id, untraced.component_name, untraced.category || '', 'false', untraced.description || '',
          'PO-2026-001', 'LOT-2026-B1', '100', '', 'OK', 'YES'
        ].map(csvEsc).join(','));
      }
    } catch (e) {
      // Fallback to generic example rows if catalog fetch fails
    }
    if (rows.length === 1) {
      rows.push('COMP-001,Example Traced Component,Mechanical,true,Serialized assembly component,PO-2026-001,LOT-001,1,SN-COMP-001,OK,YES');
      rows.push('COMP-002,Example Untraced Consumable,Consumable,false,Batch-tracked consumable item,PO-2026-001,LOT-002,50,,OK,YES');
    }
    const blob = new Blob([rows.join('\n') + '\n'], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `bom_lot_received_${this.currentStageKey || 'intake'}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  },

  submitBomLotCsvUpload: async function(event) {
    event.preventDefault();
    const fileInput = document.getElementById('bom-lot-csv-file-input');
    const file = fileInput && fileInput.files && fileInput.files[0];
    const errBox = document.getElementById('bom-lot-csv-error-box');
    const errSummary = document.getElementById('bom-lot-csv-error-summary');
    const errTbody = document.getElementById('bom-lot-csv-error-tbody');
    const submitBtn = document.getElementById('btn-submit-bom-lot-csv');

    if (!file) {
      showToast('Please select a CSV file to upload.', 'error');
      return;
    }

    if (errBox) errBox.classList.add('hidden');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.innerHTML = '<span>⏳</span><span>Verifying Against BoM...</span>';
    }

    try {
      const puId = this.currentPU && this.currentPU.id;
      const res = await AuthAPI.importStageBomLotCsv(puId, this.currentStageKey, file);
      showToast((res && res.message) || 'BoM lot CSV verified and uploaded.', 'success');
      this.closeModals();
      await this.loadFinishedProducts();
    } catch (err) {
      const errs = Array.isArray(err.errors) ? err.errors : [];
      if (errBox && errSummary && errTbody) {
        errSummary.textContent = err.message || 'BoM verification failed.';
        errTbody.innerHTML = (errs.length > 0 ? errs : [{ row: 1, component_id: '-', field: 'file', error: err.message }]).map(e => `
          <tr>
            <td class="py-1.5 px-2.5 font-mono font-bold">${this._escapeHtml(e.row || '-')}</td>
            <td class="py-1.5 px-2.5 font-mono">${this._escapeHtml(e.component_id || '-')}</td>
            <td class="py-1.5 px-2.5 font-mono text-rose-700">${this._escapeHtml(e.field || '-')}</td>
            <td class="py-1.5 px-2.5">${this._escapeHtml(e.error || 'Mismatch with stored BoM')}</td>
          </tr>
        `).join('');
        errBox.classList.remove('hidden');
      }
      showToast(err.message || 'BoM verification failed.', 'error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = '<span>✅</span><span>Verify Against BoM &amp; Upload</span>';
      }
    }
  },

  // ==========================================
  // VIEW CARRIED-FORWARD PARAMETERS LEDGER
  // ==========================================
  openParametersLedgerModal: function(productId) {
    const prod = this.finishedProducts.find(p => p.id === productId);
    if (!prod) return;

    const subtitle = document.getElementById('ledger-modal-subtitle');
    if (subtitle) {
      subtitle.textContent = `Historical audit ledger for: ${prod.product_name} (Serial: ${prod.serial_number})`;
    }

    const tbody = document.getElementById('ledger-params-table-body');
    if (!tbody) return;

    const values = prod.parameter_values || {};
    const entries = Object.entries(values);

    if (entries.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="6" class="py-8 text-center text-gray-400 italic text-xs">
            No parameter values recorded for this serialized unit yet. Use '🔍 Inspect' to record measurements.
          </td>
        </tr>
      `;
    } else {
      tbody.innerHTML = entries.map(([key, data]) => {
        const valStr = typeof data === 'object' ? data.value : data;
        const unit = typeof data === 'object' ? (data.unit || '') : '';
        const stage = typeof data === 'object' ? (data.stage_key || '—') : '—';
        const by = typeof data === 'object' ? (data.recorded_by || 'Operator') : 'Operator';
        const timeStr = typeof data === 'object' && data.recorded_at ? new Date(data.recorded_at).toLocaleString() : '—';

        const paramDef = this.assignedParameters.find(p => p.param_key === key);
        const displayName = paramDef ? paramDef.name : key.replace(/_/g, ' ').toUpperCase();

        return `
          <tr class="hover:bg-slate-50 transition-colors">
            <td class="py-2.5 px-3 font-bold text-gray-900">${this._escapeHtml(displayName)}</td>
            <td class="py-2.5 px-3 font-mono text-indigo-700">${this._escapeHtml(key)}</td>
            <td class="py-2.5 px-3 font-mono font-bold text-gray-900 bg-indigo-50/50 rounded">${this._formatDisplayParamValue(valStr, unit)}</td>
            <td class="py-2.5 px-3 font-bold text-amber-800">
              <span class="px-2 py-0.5 rounded text-[10px] bg-amber-50 border border-amber-200">${this._escapeHtml(stage)}</span>
            </td>
            <td class="py-2.5 px-3 text-gray-700">${this._escapeHtml(by)}</td>
            <td class="py-2.5 px-3 text-gray-400 text-[11px]">${this._escapeHtml(timeStr)}</td>
          </tr>
        `;
      }).join('');
    }

    const modal = document.getElementById('modal-params-ledger');
    if (modal) modal.classList.remove('hidden');
  },

  _escapeHtml: function(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  },

  openAddProductModal: async function() {
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: you are not assigned to work in this unit.', 'error');
      return;
    }
    const nameEl = document.getElementById('modal-product-stage-name');
    if (nameEl && this.currentStage) nameEl.textContent = this.currentStage.name;

    this.availableInputItems = [];
    this.availableInputSource = 'BOM';
    this.previousStagesInfo = [];
    this.selectedInputItem = null;
    this.selectedInputItems = [];
    this.selectedReservedIds = new Set();

    const pickerSec = document.getElementById('newprod-input-picker-section');
    const entryForm = document.getElementById('newprod-entry-form');
    const filterInp = document.getElementById('newprod-input-filter');
    const listEl = document.getElementById('newprod-input-list');
    const badgeEl = document.getElementById('newprod-input-source-badge');
    const countEl = document.getElementById('newprod-input-count');
    const continueBtn = document.getElementById('btn-newprod-continue-reserved');

    if (pickerSec) pickerSec.classList.remove('hidden');
    if (entryForm) entryForm.classList.add('hidden');
    if (filterInp) filterInp.value = '';
    if (continueBtn) continueBtn.classList.add('hidden');
    if (badgeEl) {
      badgeEl.textContent = 'Loading inputs...';
      badgeEl.className = 'text-[10px] font-semibold px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200';
    }
    if (listEl) {
      listEl.innerHTML = `<div class="p-6 text-center text-xs text-gray-400">Loading available input components...</div>`;
    }
    if (countEl) countEl.textContent = '';

    const modal = document.getElementById('modal-add-stage-product');
    if (modal) modal.classList.remove('hidden');

    await this._loadAvailableInputsIntoModal('');
    if (filterInp) setTimeout(() => filterInp.focus(), 50);
  },

  _loadAvailableInputsIntoModal: async function(currentFilter) {
    const listEl = document.getElementById('newprod-input-list');
    const badgeEl = document.getElementById('newprod-input-source-badge');
    try {
      const resp = (typeof AuthAPI !== 'undefined' && typeof AuthAPI.getStageAvailableInputs === 'function')
        ? await AuthAPI.getStageAvailableInputs(this.currentPU.id, this.currentStageKey)
        : await apiFetch(`/auth/production-units/${this.currentPU.id}/stages/${encodeURIComponent(this.currentStageKey)}/available-inputs`);
      this.availableInputItems = Array.isArray(resp.items) ? resp.items : [];
      this.availableInputSource = resp.input_source || 'BOM';
      this.previousStagesInfo = Array.isArray(resp.source_stages)
        ? resp.source_stages
        : (Array.isArray(resp.previous_stages) ? resp.previous_stages : []);

      // Keep only still-valid reserved selections
      const myReservedIds = new Set(
        this.availableInputItems.filter(it => it.reserved_by_me).map(it => it.id)
      );
      this.selectedReservedIds = new Set(
        Array.from(this.selectedReservedIds || []).filter(id => myReservedIds.has(id))
      );

      if (badgeEl) {
        if (this.availableInputSource === 'PREVIOUS_STAGE') {
          const prevNames = this.previousStagesInfo.map(s => s.name).join(', ') || 'Source Unit';
          badgeEl.textContent = `Inputs from Source Unit(s): ${prevNames}`;
          badgeEl.className = 'text-[10px] font-semibold px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200';
        } else {
          badgeEl.textContent = 'Master BoM (First Operational Unit)';
          badgeEl.className = 'text-[10px] font-semibold px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200';
        }
      }

      this.renderAddProductInputList(currentFilter || '');
      this.renderProcessingQueue();
      this._syncStageWorkspaceTabs(true);
    } catch (err) {
      console.error('Failed to load available inputs:', err);
      if (listEl) {
        listEl.innerHTML = `<div class="p-5 text-center text-xs text-red-600">Failed to load input components: ${this._escapeHtml(err.message)}</div>`;
      }
    }
  },

  reserveInputComponent: async function(productId) {
    try {
      const fn = (typeof AuthAPI !== 'undefined' && AuthAPI.reserveStageComponent)
        ? AuthAPI.reserveStageComponent(this.currentPU.id, this.currentStageKey, productId)
        : apiFetch(`/auth/production-units/${this.currentPU.id}/stages/${encodeURIComponent(this.currentStageKey)}/reserve/${productId}`, { method: 'POST' });
      const res = await fn;
      showToast(res.message || 'Component reserved and assigned to you', 'success');
      if (!this.selectedReservedIds) this.selectedReservedIds = new Set();
      this.selectedReservedIds.add(productId);
      const q = document.getElementById('newprod-input-filter')?.value || '';
      await this._loadAvailableInputsIntoModal(q);
      this.renderProcessingQueue();
      this._syncStageWorkspaceTabs(true);
    } catch (err) {
      showToast('Reserve failed: ' + err.message, 'error');
    }
  },

  releaseInputComponent: async function(productId) {
    try {
      const fn = (typeof AuthAPI !== 'undefined' && AuthAPI.releaseStageComponent)
        ? AuthAPI.releaseStageComponent(this.currentPU.id, this.currentStageKey, productId)
        : apiFetch(`/auth/production-units/${this.currentPU.id}/stages/${encodeURIComponent(this.currentStageKey)}/release/${productId}`, { method: 'POST' });
      const res = await fn;
      showToast(res.message || 'Reservation released', 'info');
      if (this.selectedReservedIds) this.selectedReservedIds.delete(productId);
      if (this.processingSelectedIds) this.processingSelectedIds.delete(productId);
      const modalOpen = !document.getElementById('modal-add-stage-product')?.classList.contains('hidden');
      if (modalOpen) {
        const q = document.getElementById('newprod-input-filter')?.value || '';
        await this._loadAvailableInputsIntoModal(q);
      } else {
        await this._prefetchAvailableInputsForScanner();
      }
      this.renderProcessingQueue();
      this._syncStageWorkspaceTabs(true);
    } catch (err) {
      showToast('Release failed: ' + err.message, 'error');
    }
  },

  toggleReservedInputSelection: function(productId, isChecked) {
    if (!this.selectedReservedIds) this.selectedReservedIds = new Set();
    if (isChecked) this.selectedReservedIds.add(productId);
    else this.selectedReservedIds.delete(productId);
    this._updateContinueReservedButton();
  },

  _updateContinueReservedButton: function() {
    const continueBtn = document.getElementById('btn-newprod-continue-reserved');
    if (!continueBtn) return;
    if (this.availableInputSource !== 'PREVIOUS_STAGE') {
      continueBtn.classList.add('hidden');
      return;
    }
    const count = this.selectedReservedIds ? this.selectedReservedIds.size : 0;
    continueBtn.classList.remove('hidden');
    continueBtn.disabled = count === 0;
    continueBtn.textContent = `Continue with Selected (${count}) →`;
  },

  proceedWithSelectedInputs: async function() {
    const selectedIds = Array.from(this.selectedReservedIds || []);
    if (selectedIds.length === 0) {
      showToast('Please reserve and select at least one input component first.', 'error');
      return;
    }
    const chosenItems = (this.availableInputItems || []).filter(it => selectedIds.includes(it.id));
    if (chosenItems.length === 0) return;
    this.selectedInputItems = chosenItems;
    const primaryIdx = (this.availableInputItems || []).indexOf(chosenItems[0]);
    await this.selectAddProductInput(primaryIdx, chosenItems);
  },

  filterAddProductInputs: function(query) {
    this.renderAddProductInputList(query || '');
  },

  renderAddProductInputList: function(query) {
    const listEl = document.getElementById('newprod-input-list');
    const countEl = document.getElementById('newprod-input-count');
    if (!listEl) return;

    const q = String(query || '').trim().toLowerCase();
    const allItems = this.availableInputItems || [];
    const filtered = q
      ? allItems.filter(it => {
          const hay = `${it.name || ''} ${it.item_code || ''} ${it.serial_number || ''} ${it.internal_component_id || ''} ${it.category || ''} ${it.stage_name || ''} ${it.reserved_by_name || ''}`.toLowerCase();
          return hay.includes(q);
        })
      : allItems;

    if (countEl) {
      countEl.textContent = `Showing ${filtered.length} of ${allItems.length} component(s)`;
    }
    this._updateContinueReservedButton();

    if (allItems.length === 0) {
      if (this.availableInputSource === 'PREVIOUS_STAGE') {
        const prevNames = (this.previousStagesInfo || []).map(s => s.name).join(', ') || 'source unit';
        listEl.innerHTML = `
          <div class="p-6 text-center space-y-1.5">
            <div class="text-2xl">📭</div>
            <div class="text-xs font-bold text-gray-700">No unconsumed outputs available from ${this._escapeHtml(prevNames)}</div>
            <div class="text-[11px] text-gray-500">Complete and save items in <strong>${this._escapeHtml(prevNames)}</strong> first so they can be reserved here.</div>
          </div>`;
      } else {
        listEl.innerHTML = `<div class="p-6 text-center text-xs text-gray-500">No input components found in the Master BoM.</div>`;
      }
      return;
    }

    if (filtered.length === 0) {
      listEl.innerHTML = `<div class="p-6 text-center text-xs text-gray-500">No input components match "<strong>${this._escapeHtml(query)}</strong>".</div>`;
      return;
    }

    listEl.innerHTML = filtered.map(item => {
      const origIdx = allItems.indexOf(item);
      const isPrev = item.source_type === 'PREVIOUS_STAGE';
      const itemUid = item.uid || item.serial_number || '';
      const snBadge = itemUid
        ? `<span class="px-1.5 py-0.5 rounded font-mono bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px]">UID: ${this._escapeHtml(itemUid)}</span>`
        : '';

      if (!isPrev) {
        // First operational unit: Master BoM 1-click selection
        const isNonTraceable = (item.is_traceable === false);
        const traceBadge = isNonTraceable
          ? `<span class="px-1.5 py-0.5 rounded font-bold bg-amber-50 text-amber-800 border border-amber-200 text-[9px]">📦 Non-Traceable (Batch)</span>`
          : `<span class="px-1.5 py-0.5 rounded font-bold bg-emerald-50 text-emerald-700 border border-emerald-200 text-[9px]">🔒 Traceable</span>`;
        const subMeta = `${this._escapeHtml(item.category || 'Component')} • Unit: ${this._escapeHtml(item.unit || 'pcs')}${item.manufacturer ? ' • ' + this._escapeHtml(item.manufacturer) : ''}${isNonTraceable ? ' • Tracks Batch #, PO #, Qty only' : ''}`;
        return `
          <button type="button" onclick="StagePage.selectAddProductInput(${origIdx})"
                  class="w-full text-left px-3.5 py-2.5 hover:bg-indigo-50/70 transition-colors flex items-center justify-between gap-3 bg-white">
            <div class="min-w-0 flex-1">
              <div class="flex items-center space-x-2 flex-wrap gap-y-1">
                <span class="px-2 py-0.5 rounded font-mono font-bold bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px]">
                  ${this._escapeHtml(item.item_code || 'N/A')}
                </span>
                <span class="font-bold text-gray-900 text-xs truncate">${this._escapeHtml(item.name || item.item_code)}</span>
                ${traceBadge}
              </div>
              <div class="text-[10px] text-gray-500 mt-0.5 truncate">${subMeta}</div>
            </div>
            <span class="shrink-0 text-xs font-bold text-indigo-600">Select →</span>
          </button>`;
      }

      // Downstream unit: Reserve -> Assigned to User -> Select 1 or multiple for BoM
      const isReserved = item.status === 'RESERVED';
      const isMine = Boolean(item.reserved_by_me);
      const isChecked = isMine && this.selectedReservedIds && this.selectedReservedIds.has(item.id);
      const isBulkLot = (item.is_traceable === false);
      const qtyBadge = isBulkLot
        ? `<span class="px-1.5 py-0.5 rounded font-bold bg-amber-50 text-amber-800 border border-amber-200 text-[10px]">📦 Bulk Qty: ${this._escapeHtml(item.quantity || '1')}</span>`
        : '';
      const subMeta = `From ${this._escapeHtml(item.stage_name || item.stage_key)} • Status: ${this._escapeHtml(item.status || 'AVAILABLE')}`;

      const infoBtnHtml = `
        <button type="button" onclick="event.stopPropagation(); StagePage.openInputComponentInfoModal('${item.id}')"
                class="px-2 py-1 text-[10px] font-bold text-indigo-700 bg-indigo-50 hover:bg-indigo-100 border border-indigo-200 rounded-lg transition-colors"
                title="View all recorded parameters & attached PDFs">
          ℹ️ Info
        </button>`;
      let rightControls = '';
      if (!isReserved) {
        rightControls = `
          <div class="flex items-center space-x-1.5">
            ${infoBtnHtml}
            <button type="button" onclick="StagePage.reserveInputComponent('${item.id}')"
                    class="px-2.5 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-[11px] font-bold shadow-xs transition-colors">
              🔒 Reserve
            </button>
          </div>`;
      } else if (isMine) {
        rightControls = `
          <div class="flex items-center space-x-1.5">
            ${infoBtnHtml}
            <span class="px-2 py-0.5 rounded-full bg-purple-100 text-purple-800 border border-purple-200 text-[10px] font-bold">✓ Reserved</span>
            <button type="button" onclick="event.stopPropagation(); StagePage.openDiscardInputFaultyModal('${item.id}')"
                    class="px-2 py-1 text-[10px] font-bold text-rose-700 bg-rose-50 hover:bg-rose-100 border border-rose-200 rounded-lg transition-colors"
                    title="Discard as faulty and return to originating Work Center">
              ❌ Faulty
            </button>
            <button type="button" onclick="StagePage.releaseInputComponent('${item.id}')"
                    class="px-2 py-1 text-[10px] font-semibold text-gray-600 hover:bg-gray-50 border border-gray-300 rounded-lg transition-colors">
              Release
            </button>
          </div>`;
      } else {
        rightControls = `
          <div class="flex items-center space-x-1.5">
            ${infoBtnHtml}
            <span class="px-2.5 py-1 rounded-lg bg-gray-100 text-gray-500 border border-gray-200 text-[10px] font-bold">
              🔒 Reserved by ${this._escapeHtml(item.reserved_by_name || item.reserved_by || 'Another User')}
            </span>
          </div>`;
      }

      return `
        <div class="px-3.5 py-2.5 flex items-center justify-between gap-3 ${isMine ? 'bg-purple-50/40' : (isReserved ? 'bg-gray-50/70 opacity-75' : 'bg-white hover:bg-slate-50')} transition-colors">
          <div class="flex items-center space-x-2.5 min-w-0 flex-1">
            ${isMine ? `
              <input type="checkbox" ${isChecked ? 'checked' : ''}
                     onchange="StagePage.toggleReservedInputSelection('${item.id}', this.checked)"
                     class="rounded border-purple-400 text-indigo-600 focus:ring-indigo-500 shrink-0 cursor-pointer"
                     title="Include this reserved component in your assembly BoM">
            ` : `<span class="w-4 shrink-0 text-center text-[11px]">${isReserved ? '🔒' : '📦'}</span>`}
            <div class="min-w-0 flex-1">
              <div class="flex items-center space-x-2 flex-wrap gap-y-1">
                <span class="px-2 py-0.5 rounded font-mono font-bold bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px]">
                  ${this._escapeHtml(item.item_code || 'N/A')}
                </span>
                <span class="font-bold text-gray-900 text-xs truncate">${this._escapeHtml(item.name || item.item_code)}</span>
                ${snBadge}
                ${qtyBadge}
              </div>
              <div class="text-[10px] text-gray-500 mt-0.5 truncate">${subMeta}</div>
            </div>
          </div>
          <div class="shrink-0">${rightControls}</div>
        </div>`;
    }).join('');
  },

  clearSelectedAddProductInput: function() {
    this.selectedInputItem = null;
    const pickerSec = document.getElementById('newprod-input-picker-section');
    const entryForm = document.getElementById('newprod-entry-form');
    const filterInp = document.getElementById('newprod-input-filter');
    if (entryForm) entryForm.classList.add('hidden');
    if (pickerSec) pickerSec.classList.remove('hidden');
    this._updateContinueReservedButton();
    if (filterInp) setTimeout(() => filterInp.focus(), 50);
  },

  _parsePdfParamRef: function(val) {
    if (val && typeof val === 'object' && 'value' in val) {
      val = val.value;
    }
    const text = String(val ?? '').trim();
    const m = text.match(/^pdf:([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}):(.+)$/);
    if (!m) return null;
    return { id: m[1], filename: m[2] };
  },

  _renderItemPdfChipsHtml: function(item) {
    if (!item || typeof item !== 'object') return '';
    const seen = new Set();
    const refs = [];
    const scanObj = (obj) => {
      if (!obj || typeof obj !== 'object') return;
      Object.values(obj).forEach(v => {
        const parsed = this._parsePdfParamRef(v);
        if (parsed && !seen.has(parsed.id)) {
          seen.add(parsed.id);
          refs.push(parsed);
        }
      });
    };
    scanObj(item.parameter_values);
    scanObj(item.immutable_fields);
    if (refs.length === 0) return '';
    const chips = refs.map(r => {
      const encName = encodeURIComponent(r.filename);
      const escName = this._escapeHtml(r.filename);
      return `
        <span class="inline-flex items-center space-x-1">
          <button type="button" onclick="event.stopPropagation(); StagePage._openPdfAttachment('${r.id}', '${encName}', false)"
                  class="inline-flex items-center space-x-1 px-1.5 py-0.5 rounded bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-200 text-[10px] font-bold transition-colors"
                  title="View attached PDF: ${escName}">
            <span>📄</span><span class="truncate max-w-[150px]">${escName}</span>
          </button>
          <button type="button" onclick="event.stopPropagation(); StagePage._openPdfAttachment('${r.id}', '${encName}', true)"
                  class="px-1 py-0.5 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-200 text-[9px] font-bold transition-colors"
                  title="Download ${escName}">⬇</button>
        </span>`;
    }).join('');
    return `<div class="mt-1 flex flex-wrap gap-1.5">${chips}</div>`;
  },

  _openPdfAttachment: async function(attachmentId, encodedFilename, download = false) {
    if (!this.currentPU || !attachmentId) return;
    const filename = decodeURIComponent(encodedFilename || 'document.pdf');
    try {
      await AuthAPI.openComponentParameterPdf(this.currentPU.id, attachmentId, filename, Boolean(download));
    } catch (err) {
      console.error('Failed to open PDF attachment:', err);
      showToast('Failed to open PDF: ' + err.message, 'error');
    }
  },

  _formatDisplayParamValue: function(val, unit = '') {
    const parsed = this._parsePdfParamRef(val);
    if (parsed) {
      const encName = encodeURIComponent(parsed.filename);
      const escName = this._escapeHtml(parsed.filename);
      return `
        <span class="inline-flex items-center flex-wrap gap-1">
          <button type="button" onclick="StagePage._openPdfAttachment('${parsed.id}', '${encName}', false)"
                  class="inline-flex items-center space-x-1 px-2 py-0.5 rounded-md bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-200 text-[11px] font-sans font-bold transition-colors"
                  title="Open attached PDF: ${escName}">
            <span>📄</span><span class="truncate max-w-[180px]">${escName}</span>
          </button>
          <button type="button" onclick="StagePage._openPdfAttachment('${parsed.id}', '${encName}', true)"
                  class="px-1.5 py-0.5 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-200 text-[10px] font-bold transition-colors"
                  title="Download ${escName}">⬇</button>
        </span>`;
    }
    const valStr = (val && typeof val === 'object' && 'value' in val) ? val.value : val;
    const unitStr = unit ? ` ${this._escapeHtml(unit)}` : '';
    return `${this._escapeHtml(valStr ?? '')}${unitStr}`;
  },

  _renderPdfControlInnerHtml: function(inputId, paramKey, val, readOnly, productId = '') {
    const parsed = this._parsePdfParamRef(val);
    const escId = this._escapeHtml(inputId);
    const escKey = this._escapeHtml(paramKey);
    const escProdId = this._escapeHtml(productId || '');

    if (parsed) {
      const encName = encodeURIComponent(parsed.filename);
      const escName = this._escapeHtml(parsed.filename);
      return `
        <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg border border-rose-200 bg-rose-50/50">
          <div class="flex items-center space-x-2 min-w-0">
            <span class="text-base shrink-0">📄</span>
            <span class="text-xs font-bold text-rose-900 truncate max-w-[220px]" title="${escName}">${escName}</span>
            <span class="px-1.5 py-0.5 rounded bg-white text-rose-700 border border-rose-200 text-[9px] font-mono font-bold">PDF</span>
          </div>
          <div class="flex items-center space-x-1.5 shrink-0">
            <button type="button" onclick="StagePage._openPdfAttachment('${parsed.id}', '${encName}', false)"
                    class="px-2.5 py-1 bg-white hover:bg-indigo-50 text-indigo-700 border border-indigo-200 rounded-md text-[11px] font-bold transition-colors">
              View
            </button>
            <button type="button" onclick="StagePage._openPdfAttachment('${parsed.id}', '${encName}', true)"
                    class="px-2 py-1 bg-white hover:bg-slate-100 text-slate-700 border border-slate-200 rounded-md text-[11px] font-bold transition-colors"
                    title="Download PDF">
              ⬇
            </button>
            ${!readOnly ? `
              <label class="px-2.5 py-1 bg-white hover:bg-amber-50 text-amber-800 border border-amber-300 rounded-md text-[11px] font-bold cursor-pointer transition-colors">
                <span>Replace</span>
                <input type="file" accept="application/pdf,.pdf" class="sr-only"
                       onchange="StagePage._onPdfParamFileChange('${escId}', '${escKey}', this, '${escProdId}')">
              </label>
              <button type="button" onclick="StagePage._clearPdfParamValue('${escId}', '${escKey}', '${escProdId}')"
                      class="px-2 py-1 bg-white hover:bg-rose-100 text-rose-700 border border-rose-200 rounded-md text-[11px] font-bold transition-colors"
                      title="Remove PDF attachment">
                ✕
              </button>
            ` : ''}
          </div>
        </div>`;
    }

    if (readOnly) {
      return `
        <div class="px-3 py-2 rounded-lg border border-gray-200 bg-slate-100 text-xs text-gray-400 italic">
          No PDF document attached
        </div>`;
    }

    return `
      <label class="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-dashed border-rose-300 bg-rose-50/30 hover:bg-rose-50 cursor-pointer transition-colors">
        <span class="inline-flex items-center space-x-2 text-xs font-bold text-rose-800">
          <span>📎</span><span>Attach PDF File...</span>
        </span>
        <span class="text-[10px] font-mono text-gray-500">.pdf (max 25 MB)</span>
        <input type="file" accept="application/pdf,.pdf" class="sr-only"
               onchange="StagePage._onPdfParamFileChange('${escId}', '${escKey}', this, '${escProdId}')">
      </label>`;
  },

  _onPdfParamFileChange: async function(inputId, paramKey, fileInputEl, productId = '') {
    const file = fileInputEl && fileInputEl.files && fileInputEl.files[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      showToast('Only PDF (.pdf) files can be attached.', 'error');
      fileInputEl.value = '';
      return;
    }
    if (file.size > 25 * 1024 * 1024) {
      showToast('PDF file exceeds the maximum allowed size of 25 MB.', 'error');
      fileInputEl.value = '';
      return;
    }

    const hidden = document.getElementById(inputId);
    const wrap = document.getElementById(`${inputId}__pdfwrap`);
    const prevVal = hidden ? hidden.value : '';
    if (wrap) {
      wrap.innerHTML = `
        <div class="flex items-center space-x-2 px-3 py-2 rounded-lg border border-indigo-200 bg-indigo-50 text-indigo-800 text-xs font-semibold">
          <span class="inline-block w-3.5 h-3.5 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin"></span>
          <span>Uploading ${this._escapeHtml(file.name)}...</span>
        </div>`;
    }

    try {
      const resp = await AuthAPI.uploadStageParameterPdf(
        this.currentPU.id,
        this.currentStageKey,
        paramKey,
        file,
        productId || ''
      );
      const att = resp.attachment || resp.data;
      if (!att || !att.ref) {
        throw new Error('Server did not return PDF attachment reference.');
      }
      if (hidden) hidden.value = att.ref;
      if (wrap) {
        wrap.innerHTML = this._renderPdfControlInnerHtml(inputId, paramKey, att.ref, false, productId);
      }
      showToast(`Attached PDF "${att.filename}"`, 'success');
    } catch (err) {
      console.error('PDF parameter upload failed:', err);
      showToast('Failed to attach PDF: ' + err.message, 'error');
      if (wrap) {
        wrap.innerHTML = this._renderPdfControlInnerHtml(inputId, paramKey, prevVal, false, productId);
      }
    }
  },

  _clearPdfParamValue: function(inputId, paramKey, productId = '') {
    const hidden = document.getElementById(inputId);
    const wrap = document.getElementById(`${inputId}__pdfwrap`);
    if (hidden) hidden.value = '';
    if (wrap) {
      wrap.innerHTML = this._renderPdfControlInnerHtml(inputId, paramKey, '', false, productId);
    }
  },

  _onRadioTickSelect: function(hiddenInputId, radioEl) {
    if (!radioEl) return;
    const hidden = document.getElementById(hiddenInputId);
    if (hidden) hidden.value = radioEl.value;
    const group = radioEl.closest('[data-radio-tick-group]');
    if (!group) return;
    group.querySelectorAll('[data-radio-tick-pill]').forEach(pill => {
      const inp = pill.querySelector('input[type="radio"]');
      const box = pill.querySelector('[data-tick-box]');
      const isChecked = Boolean(inp && inp.checked);
      if (isChecked) {
        pill.classList.remove('bg-white', 'border-gray-300', 'text-gray-700', 'hover:bg-slate-50');
        pill.classList.add('bg-teal-50', 'border-teal-500', 'text-teal-900', 'ring-1', 'ring-teal-400', 'shadow-2xs');
        if (box) {
          box.classList.remove('bg-white', 'border-gray-300', 'text-transparent');
          box.classList.add('bg-teal-600', 'border-teal-600', 'text-white');
          box.textContent = '✓';
        }
      } else {
        pill.classList.remove('bg-teal-50', 'border-teal-500', 'text-teal-900', 'ring-1', 'ring-teal-400', 'shadow-2xs');
        pill.classList.add('bg-white', 'border-gray-300', 'text-gray-700', 'hover:bg-slate-50');
        if (box) {
          box.classList.remove('bg-teal-600', 'border-teal-600', 'text-white');
          box.classList.add('bg-white', 'border-gray-300', 'text-transparent');
          box.textContent = '✓';
        }
      }
    });
  },

  _renderParameterControlHtml: function(p, inputId, initialVal, cfg = {}) {
    const pKey = cfg.keyVal || p.param_key || '';
    const pNameLbl = p.name || pKey;
    const attrName = cfg.attrName || 'data-param-key';
    const readOnly = Boolean(cfg.readOnly);
    const focusRing = cfg.accent === 'amber' ? 'focus:ring-amber-500' : 'focus:ring-indigo-500';
    const dType = String(p.data_type || 'TEXT').toUpperCase();
    const opts = Array.isArray(p.options) ? p.options : [];
    const initStr = String(initialVal ?? '');
    const escKey = this._escapeHtml(pKey);
    const escId = this._escapeHtml(inputId);

    if (dType === 'PDF') {
      const prodId = cfg.productId || '';
      const innerHtml = this._renderPdfControlInnerHtml(inputId, pKey, initStr, readOnly, prodId);
      return `
        <input type="hidden" id="${escId}" ${attrName}="${escKey}" value="${this._escapeHtml(initStr)}">
        <div id="${escId}__pdfwrap" data-pdf-param-wrap="1">${innerHtml}</div>`;
    }

    if (dType === 'RADIO' && opts.length > 0) {
      const radioName = `${escId}__radio`;
      const pillsHtml = opts.map((opt, oIdx) => {
        const optStr = String(opt);
        const isChecked = initStr.toLowerCase() === optStr.toLowerCase() && initStr !== '';
        const pillCls = isChecked
          ? 'bg-teal-50 border-teal-500 text-teal-900 ring-1 ring-teal-400 shadow-2xs'
          : 'bg-white border-gray-300 text-gray-700 hover:bg-slate-50';
        const boxCls = isChecked
          ? 'bg-teal-600 border-teal-600 text-white'
          : 'bg-white border-gray-300 text-transparent';
        const roCls = readOnly ? 'opacity-65 cursor-not-allowed pointer-events-none' : 'cursor-pointer';
        return `
          <label data-radio-tick-pill class="inline-flex items-center space-x-2 px-3 py-1.5 rounded-lg border text-xs font-semibold transition-all select-none ${pillCls} ${roCls}">
            <input type="radio" id="${escId}-opt-${oIdx}" name="${radioName}" value="${this._escapeHtml(optStr)}"
                   ${isChecked ? 'checked' : ''} ${readOnly ? 'disabled' : ''}
                   onchange="StagePage._onRadioTickSelect('${escId}', this)"
                   class="sr-only">
            <span data-tick-box class="w-4 h-4 rounded flex items-center justify-center border text-[11px] font-extrabold leading-none ${boxCls}">✓</span>
            <span>${this._escapeHtml(optStr)}</span>
          </label>`;
      }).join('');
      return `
        <input type="hidden" id="${escId}" ${attrName}="${escKey}" value="${this._escapeHtml(initStr)}">
        <div role="radiogroup" data-radio-tick-group class="flex flex-wrap gap-2 pt-0.5">${pillsHtml}</div>`;
    }

    const baseCls = `w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 ${focusRing} ${readOnly ? 'bg-slate-100 text-gray-500 cursor-not-allowed' : 'bg-white'}`;

    if (opts.length > 0) {
      const optHtml = ['<option value="">-- Select --</option>'].concat(
        opts.map(opt => `<option value="${this._escapeHtml(opt)}" ${initStr === String(opt) ? 'selected' : ''}>${this._escapeHtml(opt)}</option>`)
      ).join('');
      return `<select id="${escId}" ${attrName}="${escKey}" ${readOnly ? 'disabled' : ''} class="${baseCls}">${optHtml}</select>`;
    }
    if (dType === 'BOOLEAN') {
      const low = initStr.toLowerCase();
      return `
        <select id="${escId}" ${attrName}="${escKey}" ${readOnly ? 'disabled' : ''} class="${baseCls}">
          <option value="">-- Select --</option>
          <option value="Yes" ${low === 'yes' || low === 'true' ? 'selected' : ''}>Yes / Pass</option>
          <option value="No" ${low === 'no' || low === 'false' ? 'selected' : ''}>No / Fail</option>
        </select>`;
    }
    if (dType === 'NUMBER' || dType === 'NUMERIC') {
      return `<input type="number" step="any" id="${escId}" ${attrName}="${escKey}" value="${this._escapeHtml(initStr)}" ${readOnly ? 'readonly' : ''} placeholder="Enter ${this._escapeHtml(pNameLbl)}" class="${baseCls}">`;
    }
    if (dType === 'DATE') {
      return `<input type="date" id="${escId}" ${attrName}="${escKey}" value="${this._escapeHtml(initStr)}" ${readOnly ? 'readonly' : ''} class="${baseCls}">`;
    }
    return `<input type="text" id="${escId}" ${attrName}="${escKey}" value="${this._escapeHtml(initStr)}" ${readOnly ? 'readonly' : ''} placeholder="Enter ${this._escapeHtml(pNameLbl)}" class="${baseCls}">`;
  },

  selectAddProductInput: async function(itemIndex, multiItems = null) {
    const item = (this.availableInputItems || [])[itemIndex];
    if (!item) return;
    this.selectedInputItem = item;
    this.selectedInputItems = Array.isArray(multiItems) && multiItems.length > 0 ? multiItems : [item];

    const pickerSec = document.getElementById('newprod-input-picker-section');
    const entryForm = document.getElementById('newprod-entry-form');
    if (pickerSec) pickerSec.classList.add('hidden');
    if (entryForm) entryForm.classList.remove('hidden');

    // Update Selected Input Banner
    const originEl = document.getElementById('newprod-selected-input-origin');
    const selCodeEl = document.getElementById('newprod-selected-input-code');
    const selNameEl = document.getElementById('newprod-selected-input-name');
    const selSnEl = document.getElementById('newprod-selected-input-sn');
    const bomChipsEl = document.getElementById('newprod-selected-bom-chips');

    if (originEl) {
      if (this.selectedInputItems.length > 1) {
        originEl.textContent = `${this.selectedInputItems.length} Reserved Input Components Attached to BoM`;
      } else {
        originEl.textContent = item.source_type === 'PREVIOUS_STAGE'
          ? `Selected Reserved Input from ${item.stage_name || item.stage_key}`
          : 'Selected Input Component (Master BoM)';
      }
    }
    if (selCodeEl) selCodeEl.textContent = item.item_code || '';
    if (selNameEl) selNameEl.textContent = this.selectedInputItems.length > 1 ? `${item.name} (+${this.selectedInputItems.length - 1} more)` : (item.name || '');
    if (selSnEl) {
      const dispUid = item.uid || item.serial_number || '';
      if (dispUid && this.selectedInputItems.length === 1) {
        selSnEl.textContent = `UID: ${dispUid}`;
        selSnEl.classList.remove('hidden');
      } else {
        selSnEl.classList.add('hidden');
      }
    }
    this._expandedInputGroups = new Set();
    this._renderSelectedInputsTree();

    // Output Product Choice (for stages that define explicit outputs like assemblies/kits)
    const isWorkingOnReserved = (item.source_type === 'PREVIOUS_STAGE');
    const outputItems = (this.currentStage && Array.isArray(this.currentStage.output_items)) ? this.currentStage.output_items : [];
    const choiceSec = document.getElementById('newprod-output-choice-section');
    const choiceSel = document.getElementById('newprod-output-choice');
    const outSummaryPill = document.getElementById('newprod-output-summary-pill');

    let defaultOutName = item.name || '';
    let defaultOutCode = item.item_code || '';

    if (outputItems.length > 0 && choiceSec && choiceSel) {
      const matchingOut = outputItems.find(o => String(o.item_code || '').toUpperCase() === String(item.item_code || '').toUpperCase());
      const optionsHtml = [
        `<option value="__INPUT__">Keep Selected Input: ${this._escapeHtml(item.item_code)} — ${this._escapeHtml(item.name)}</option>`,
        ...outputItems.map((o, i) => `<option value="${i}">Stage Output: ${this._escapeHtml(o.item_code)} — ${this._escapeHtml(o.name)}</option>`)
      ].join('');
      choiceSel.innerHTML = optionsHtml;

      if (matchingOut) {
        choiceSel.value = String(outputItems.indexOf(matchingOut));
        defaultOutName = matchingOut.name || item.name;
        defaultOutCode = matchingOut.item_code || item.item_code;
      } else if (isWorkingOnReserved) {
        // Default to the stage's first defined output (e.g. Sub-assembly or Kit output)
        choiceSel.value = '0';
        defaultOutName = outputItems[0].name || item.name;
        defaultOutCode = outputItems[0].item_code || item.item_code;
      } else {
        choiceSel.value = '__INPUT__';
      }

      // When working on reserved components, only show the Output dropdown if the stage has multiple outputs to choose from
      if (isWorkingOnReserved && outputItems.length <= 1) {
        choiceSec.classList.add('hidden');
      } else {
        choiceSec.classList.remove('hidden');
      }
    } else if (choiceSec) {
      choiceSec.classList.add('hidden');
    }

    if (outSummaryPill) {
      if (isWorkingOnReserved && defaultOutCode && String(defaultOutCode).toUpperCase() !== String(item.item_code || '').toUpperCase()) {
        outSummaryPill.textContent = `→ Output: ${defaultOutName} (${defaultOutCode})`;
        outSummaryPill.classList.remove('hidden');
      } else {
        outSummaryPill.classList.add('hidden');
      }
    }

    // Populate base fields
    const pName = document.getElementById('newprod-name');
    const pCode = document.getElementById('newprod-code');
    const pSerial = document.getElementById('newprod-serial');
    const pQty = document.getElementById('newprod-quantity');
    const pStorage = document.getElementById('newprod-storage');
    const pMfg = document.getElementById('newprod-manufacturer');

    const isPassThroughTraceable = (
      this.selectedInputItems.length === 1
      && isWorkingOnReserved
      && item.is_traceable !== false
      && item.serial_number
      && String(defaultOutCode || '').toUpperCase() === String(item.item_code || '').toUpperCase()
    );

    if (pName) pName.value = defaultOutName;
    if (pCode) pCode.value = defaultOutCode;
    if (pSerial) {
      if (this.pendingGeneratedTag) {
        pSerial.value = this.pendingGeneratedTag;
        this.pendingGeneratedTag = null;
      } else if (isPassThroughTraceable) {
        pSerial.value = item.serial_number;
      } else {
        pSerial.value = '';
      }
    }
    if (pQty) pQty.value = item.quantity || '1';
    if (pStorage) pStorage.value = item.storage_location || '';
    if (pMfg) pMfg.value = item.manufacturer || '';

    // Render Stage Assigned Properties (TrackingParameters) OR Non-Traceable Batch Form
    const isNonTraceable = (this.selectedInputItems.length === 1 && item.is_traceable === false);
    const uidSec = document.getElementById('newprod-uid-section');
    const uidPrefixInput = document.getElementById('newprod-uid-prefix');
    this._uidPrefixManuallyEdited = false;
    const isIntroducingTraceable = !isNonTraceable && !isPassThroughTraceable;
    if (uidSec) {
      if (isIntroducingTraceable) {
        uidSec.classList.remove('hidden');
        if (uidPrefixInput) uidPrefixInput.value = defaultOutCode || '';
        this.refreshServerUidPreview(defaultOutCode || '', defaultOutCode || '');
      } else {
        uidSec.classList.add('hidden');
        if (uidPrefixInput) uidPrefixInput.value = '';
      }
    }
    const ntSec = document.getElementById('newprod-nontraceable-section');
    const singleOutSec = document.getElementById('newprod-single-output-section');
    const serialRow = document.getElementById('newprod-traceable-serial-row');
    const commonMetaSec = document.getElementById('newprod-common-metadata-section');
    const paramsSec = document.getElementById('newprod-assigned-params-section');
    const paramsContainer = document.getElementById('newprod-assigned-params-container');
    const dynSection = document.getElementById('newprod-dynamic-fields-section');
    const dynContainer = document.getElementById('newprod-dynamic-fields-container');
    const assignedParams = Array.isArray(this.assignedParameters) ? this.assignedParameters : [];
    const upstreamParams = (item.parameter_values && typeof item.parameter_values === 'object') ? item.parameter_values : {};
    const upstreamImm = (item.immutable_fields && typeof item.immutable_fields === 'object') ? item.immutable_fields : {};
    const unwrapParamVal = (v) => (v && typeof v === 'object' && 'value' in v) ? v.value : v;

    if (isNonTraceable) {
      // On downstream stages working on a reserved non-traceable lot, keep Batch/PO/Qty populated silently
      // and show ONLY the parameters to be recorded at this stage.
      if (ntSec) ntSec.classList.toggle('hidden', isWorkingOnReserved);
      if (singleOutSec) singleOutSec.classList.toggle('hidden', isWorkingOnReserved);
      if (serialRow) serialRow.classList.add('hidden');
      if (commonMetaSec) commonMetaSec.classList.add('hidden');
      if (dynSection) dynSection.classList.add('hidden');
      if (dynContainer) dynContainer.innerHTML = '';

      const ntBatchEl = document.getElementById('newprod-nt-batch');
      const ntPoEl = document.getElementById('newprod-nt-po');
      const ntQtyEl = document.getElementById('newprod-nt-qty');
      if (ntBatchEl) ntBatchEl.value = unwrapParamVal(upstreamParams.batch_lot) || unwrapParamVal(upstreamImm.batch_lot) || '';
      if (ntPoEl) ntPoEl.value = unwrapParamVal(upstreamParams.po_number) || unwrapParamVal(upstreamImm.po_number) || '';
      if (ntQtyEl) ntQtyEl.value = unwrapParamVal(upstreamParams.quantity) || unwrapParamVal(upstreamImm.quantity) || item.quantity || '1';

      // On downstream Work Centers, show strictly this stage's assigned parameters
      const ntHiddenKeys = new Set(['batch_lot', 'po_number', 'quantity', 'serial_number', 'internal_component_id']);
      const downstreamNtParams = isWorkingOnReserved
        ? assignedParams.filter(p => !ntHiddenKeys.has(String(p.param_key || '').toLowerCase()))
        : [];
      if (paramsSec && paramsContainer) {
        if (downstreamNtParams.length > 0) {
          paramsSec.classList.remove('hidden');
          paramsContainer.innerHTML = downstreamNtParams.map((p, idx) => {
            const pKey = p.param_key || '';
            const pNameLbl = p.name || pKey;
            const unitBadge = p.unit ? ` <span class="text-[10px] text-gray-400 font-normal">(${this._escapeHtml(p.unit)})</span>` : '';
            const critBadge = p.is_critical ? ` <span class="text-[9px] px-1 py-0.2 rounded bg-rose-50 text-rose-700 border border-rose-200 font-bold">Critical</span>` : '';
            const initialVal = unwrapParamVal(upstreamParams[pKey]) ?? unwrapParamVal(upstreamImm[pKey]) ?? p.default_value ?? '';
            const inputId = `newprod-param-${idx}`;
            const controlHtml = this._renderParameterControlHtml(p, inputId, initialVal, { attrName: 'data-param-key', keyVal: pKey });
            const colSpanCls = ['RADIO', 'PDF'].includes(String(p.data_type || '').toUpperCase()) ? 'sm:col-span-2' : '';
            return `
              <div class="${colSpanCls}">
                <label class="block text-xs font-bold text-gray-700 mb-1" for="${inputId}">${this._escapeHtml(pNameLbl)}${unitBadge}${critBadge}</label>
                ${controlHtml}
              </div>`;
          }).join('');
        } else if (isWorkingOnReserved) {
          paramsSec.classList.remove('hidden');
          paramsContainer.innerHTML = `<div class="col-span-full p-3 rounded-lg bg-slate-50 border border-slate-200 text-[11px] text-gray-600">No additional parameters configured for this Work Center. Click <strong>Save &amp; Record Output</strong> to complete and release.</div>`;
        } else {
          paramsSec.classList.add('hidden');
          paramsContainer.innerHTML = '';
        }
      }
      return;
    }

    if (ntSec) ntSec.classList.add('hidden');
    // When working on reserved component(s), show ONLY the parameters to be recorded at this stage
    // (hide generic Product Identity and Storage/Manufacturer metadata sections)
    if (singleOutSec) singleOutSec.classList.toggle('hidden', isWorkingOnReserved);
    if (serialRow) serialRow.classList.toggle('hidden', isWorkingOnReserved);
    if (commonMetaSec) commonMetaSec.classList.toggle('hidden', isWorkingOnReserved || assignedParams.length > 0);

    let needsNextId = false;
    if (paramsSec && paramsContainer) {
      if (assignedParams.length > 0) {
        paramsSec.classList.remove('hidden');
        paramsContainer.innerHTML = assignedParams.map((p, idx) => {
          const pKey = p.param_key || '';
          const pNameLbl = p.name || pKey;
          const unitBadge = p.unit ? ` <span class="text-[10px] text-gray-400 font-normal">(${this._escapeHtml(p.unit)})</span>` : '';
          const critBadge = p.is_critical ? ` <span class="text-[9px] px-1 py-0.2 rounded bg-rose-50 text-rose-700 border border-rose-200 font-bold">Critical</span>` : '';

          // Carry forward value from previous stage or selected BoM component (unwrapping structured ledger entries)
          let initialVal = unwrapParamVal(upstreamParams[pKey]) ?? unwrapParamVal(upstreamImm[pKey]) ?? p.default_value ?? '';
          if (!initialVal && pKey === 'internal_pn') initialVal = item.item_code || '';
          if (!initialVal && pKey === 'manufacturer') initialVal = item.manufacturer || '';
          if (!initialVal && pKey === 'serial_number' && item.serial_number) initialVal = item.serial_number;
          if (!initialVal && pKey === 'quantity') initialVal = item.quantity || '1';
          if (!initialVal && pKey === 'storage_location') initialVal = item.storage_location || '';
          if (pKey === 'internal_component_id' && !initialVal) needsNextId = true;

          const inputId = `newprod-param-${idx}`;
          const controlHtml = this._renderParameterControlHtml(p, inputId, initialVal, { attrName: 'data-param-key', keyVal: pKey });
          const colSpanCls = ['RADIO', 'PDF'].includes(String(p.data_type || '').toUpperCase()) ? 'sm:col-span-2' : '';

          return `
            <div class="${colSpanCls}">
              <label class="block text-xs font-bold text-gray-700 mb-1" for="${inputId}">${this._escapeHtml(pNameLbl)}${unitBadge}${critBadge}</label>
              ${controlHtml}
            </div>`;
        }).join('');
      } else if (isWorkingOnReserved) {
        paramsSec.classList.remove('hidden');
        paramsContainer.innerHTML = `<div class="col-span-full p-3 rounded-lg bg-slate-50 border border-slate-200 text-[11px] text-gray-600">No parameters are configured to record at this Work Center. Click <strong>Save &amp; Record Output</strong> to finish.</div>`;
      } else {
        paramsSec.classList.add('hidden');
        paramsContainer.innerHTML = '';
      }
    }

    // Auto-fill widget-prefixed internal_component_id if applicable
    if (needsNextId && AuthAPI.getStageNextComponentId) {
      try {
        const nextIdResp = await AuthAPI.getStageNextComponentId(this.currentPU.id, this.currentStageKey);
        if (nextIdResp && nextIdResp.next_id) {
          const icidInput = paramsContainer?.querySelector('[data-param-key="internal_component_id"]');
          if (icidInput && !icidInput.value) {
            icidInput.value = nextIdResp.next_id;
          }
        }
      } catch (e) {
        console.warn('Could not pre-fetch next component ID:', e);
      }
    }

    // Render dynamic custom fields inputs
    const customFields = (this.currentStage && this.currentStage.custom_fields && Array.isArray(this.currentStage.custom_fields)) ? this.currentStage.custom_fields : [];
    const standardKeys = ['quantity', 'storage location', 'storage', 'manufacturer', 'manufacture'];
    const dynamicFields = customFields.filter(f => !standardKeys.includes(f.toLowerCase().trim()));

    if (dynSection && dynContainer) {
      if (dynamicFields.length > 0) {
        dynSection.classList.remove('hidden');
        dynContainer.innerHTML = dynamicFields.map((f, i) => `
          <div>
            <label class="block text-xs font-bold text-gray-700 mb-1" for="dynfield-${i}">${this._escapeHtml(f)}</label>
            <input type="text" id="dynfield-${i}" data-field-name="${this._escapeHtml(f)}" placeholder="Enter ${this._escapeHtml(f)}"
                   class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500">
          </div>
        `).join('');
      } else {
        dynSection.classList.add('hidden');
        dynContainer.innerHTML = '';
      }
    }
  },

  onAddProductOutputChoiceChange: function(val) {
    const pName = document.getElementById('newprod-name');
    const pCode = document.getElementById('newprod-code');
    if (!this.selectedInputItem) return;
    let newCode = this.selectedInputItem.item_code || '';
    if (val === '__INPUT__') {
      if (pName) pName.value = this.selectedInputItem.name || '';
      if (pCode) pCode.value = newCode;
    } else {
      const outputItems = (this.currentStage && Array.isArray(this.currentStage.output_items)) ? this.currentStage.output_items : [];
      const chosen = outputItems[parseInt(val, 10)];
      if (chosen) {
        if (pName) pName.value = chosen.name || '';
        newCode = chosen.item_code || '';
        if (pCode) pCode.value = newCode;
      }
    }
    const uidSec = document.getElementById('newprod-uid-section');
    const uidPrefixInp = document.getElementById('newprod-uid-prefix');
    const isPassThrough = (
      this.selectedInputItems.length === 1
      && this.selectedInputItem.source_type === 'PREVIOUS_STAGE'
      && this.selectedInputItem.is_traceable !== false
      && String(newCode || '').toUpperCase() === String(this.selectedInputItem.item_code || '').toUpperCase()
    );
    if (uidSec) {
      if (isPassThrough || (this.selectedInputItems.length === 1 && this.selectedInputItem.is_traceable === false)) {
        uidSec.classList.add('hidden');
      } else {
        uidSec.classList.remove('hidden');
        if (uidPrefixInp && !this._uidPrefixManuallyEdited) {
          uidPrefixInp.value = newCode;
        }
        this.refreshServerUidPreview(newCode, uidPrefixInp ? uidPrefixInp.value.trim() : newCode);
      }
    }
  },

  _sanitizeUidPrefixClient: function(raw, fallback = 'UID') {
    const t = String(raw || '').trim() || String(fallback || '').trim() || 'UID';
    const cleaned = t.replace(/[^A-Za-z0-9_-]+/g, '-').replace(/^[-_]+|[-_]+$/g, '').toUpperCase();
    return cleaned || 'UID';
  },

  onUidPrefixInput: function(val) {
    this._uidPrefixManuallyEdited = true;
    const previewEl = document.getElementById('newprod-uid-preview');
    const fallbackCode = document.getElementById('newprod-code')?.value?.trim() || this.selectedInputItem?.item_code || 'UID';
    const cleanPrefix = this._sanitizeUidPrefixClient(val, fallbackCode);
    if (previewEl) {
      if (this._lastServerUidTimestamp) {
        previewEl.textContent = `${cleanPrefix}-${this._lastServerUidTimestamp}`;
      } else {
        this.refreshServerUidPreview(fallbackCode, cleanPrefix);
      }
    }
  },

  refreshServerUidPreview: async function(productCodeOverride = null, prefixOverride = null) {
    const previewEl = document.getElementById('newprod-uid-preview');
    const prefixInp = document.getElementById('newprod-uid-prefix');
    const code = productCodeOverride ?? (document.getElementById('newprod-code')?.value?.trim() || this.selectedInputItem?.item_code || '');
    const prefix = prefixOverride ?? (prefixInp?.value?.trim() || code);
    if (previewEl) previewEl.textContent = 'Syncing server time...';
    if (!this.currentPU || !this.currentStageKey || !AuthAPI.getStageNextComponentId) return;
    try {
      const resp = await AuthAPI.getStageNextComponentId(this.currentPU.id, this.currentStageKey, code, prefix);
      if (resp && resp.server_timestamp) {
        this._lastServerUidTimestamp = resp.server_timestamp;
      }
      if (previewEl) {
        const cleanPrefix = this._sanitizeUidPrefixClient(prefixInp?.value?.trim() || prefix, code || 'UID');
        previewEl.textContent = resp && resp.server_timestamp
          ? `${cleanPrefix}-${resp.server_timestamp}`
          : (resp && resp.uid ? resp.uid : `${cleanPrefix}-SERVER-TIME`);
      }
    } catch (err) {
      if (previewEl) previewEl.textContent = `${this._sanitizeUidPrefixClient(prefix, code)}-(server time on save)`;
    }
  },

  // =========================================================================
  // SELECTED INPUTS TREE (MULTI-QUANTITY >), COMPONENT INFO, REPLACE & FIX
  // =========================================================================
  toggleSelectedInputGroup: function(groupKey) {
    if (!this._expandedInputGroups) this._expandedInputGroups = new Set();
    if (this._expandedInputGroups.has(groupKey)) {
      this._expandedInputGroups.delete(groupKey);
    } else {
      this._expandedInputGroups.add(groupKey);
    }
    this._renderSelectedInputsTree();
  },

  _renderSingleSelectedInputRowHtml: function(it, nested = false) {
    const isBulk = (it.is_traceable === false);
    const availQty = parseFloat(it.quantity || '1') || 1;
    const prevQtyEl = it.id ? document.querySelector(`[data-consume-qty-for="${it.id}"]`) : null;
    const savedQtyVal = prevQtyEl ? prevQtyEl.value : '1';
    const bulkQtyCtrl = isBulk
      ? `<label class="inline-flex items-center space-x-1 ml-1 pl-1.5 border-l border-indigo-200 text-[10px] font-sans text-amber-800">
           <span>Use:</span>
           <input type="number" step="any" min="0.01" max="${availQty}" value="${this._escapeHtml(savedQtyVal)}"
                  data-consume-qty-for="${this._escapeHtml(it.id)}"
                  class="w-14 px-1 py-0.5 text-[10px] font-mono border border-amber-300 rounded bg-amber-50 text-amber-900 focus:outline-none focus:ring-1 focus:ring-amber-500"
                  title="Quantity to consume from this bulk lot (available: ${availQty})">
           <span class="text-gray-400">/ ${this._escapeHtml(it.quantity || '1')}</span>
         </label>`
      : '';
    const srcName = it.stage_name || it.stage_key || 'Previous Unit';
    const uidText = it.uid || it.serial_number || it.name || 'Unit';
    return `
      <div class="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-white border ${nested ? 'border-indigo-100' : 'border-indigo-200'} text-[11px]">
        <div class="flex flex-wrap items-center gap-1.5 min-w-0">
          ${nested ? '<span class="text-indigo-400 font-bold">↳</span>' : `<span class="px-1.5 py-0.5 rounded font-mono font-bold bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px]">${this._escapeHtml(it.item_code || 'N/A')}</span>`}
          <span class="font-mono font-bold text-emerald-800 bg-emerald-50 px-1.5 py-0.5 rounded border border-emerald-200 text-[10px]">🆔 ${this._escapeHtml(uidText)}</span>
          ${nested ? '' : `<span class="font-semibold text-gray-800 truncate max-w-[160px]">${this._escapeHtml(it.name || '')}</span>`}
          <span class="text-[10px] text-gray-500">from ${this._escapeHtml(srcName)}</span>
          ${bulkQtyCtrl}
        </div>
        <div class="flex items-center space-x-1.5 shrink-0">
          <button type="button" onclick="StagePage.openInputComponentInfoModal('${it.id}')"
                  class="px-2 py-0.5 rounded-md bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 text-[10px] font-bold transition-colors"
                  title="View all recorded parameters, sub-components & attached PDFs">
            ℹ️ Info
          </button>
          <button type="button" onclick="StagePage.openReplaceInputModal('${it.id}')"
                  class="px-2 py-0.5 rounded-md bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200 text-[10px] font-bold transition-colors"
                  title="Mark this component as faulty, return to originating Work Center, and get a replacement">
            🔄 Replace
          </button>
          <button type="button" onclick="StagePage.openDiscardInputFaultyModal('${it.id}')"
                  class="px-2 py-0.5 rounded-md bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 text-[10px] font-bold transition-colors"
                  title="Discard this component as faulty and return it to its originating Work Center's Finished list">
            ❌ Faulty
          </button>
        </div>
      </div>`;
  },

  _renderSelectedInputsTree: function() {
    const bomChipsEl = document.getElementById('newprod-selected-bom-chips');
    if (!bomChipsEl) return;

    const items = Array.isArray(this.selectedInputItems) ? this.selectedInputItems : [];
    const upstreamItems = items.filter(it => it && it.source_type === 'PREVIOUS_STAGE' && it.id);

    if (upstreamItems.length === 0) {
      bomChipsEl.classList.add('hidden');
      bomChipsEl.innerHTML = '';
      return;
    }

    // Group selected upstream parts by item_code so multi-quantity inputs form a collapsible tree (>)
    const groups = [];
    const groupMap = new Map();
    upstreamItems.forEach(it => {
      const codeKey = String(it.item_code || it.name || it.id).toUpperCase();
      if (!groupMap.has(codeKey)) {
        const g = { key: codeKey, item_code: it.item_code || '', name: it.name || it.item_code || 'Component', items: [] };
        groupMap.set(codeKey, g);
        groups.push(g);
      }
      groupMap.get(codeKey).items.push(it);
    });

    if (!this._expandedInputGroups) this._expandedInputGroups = new Set();

    bomChipsEl.classList.remove('hidden');
    bomChipsEl.innerHTML = groups.map(g => {
      if (g.items.length === 1) {
        return this._renderSingleSelectedInputRowHtml(g.items[0], false);
      }
      const isOpen = this._expandedInputGroups.has(g.key);
      const escKey = this._escapeHtml(g.key);
      const childrenHtml = isOpen
        ? `<div class="mt-1.5 ml-4 pl-2.5 border-l-2 border-indigo-200 space-y-1.5">
             ${g.items.map(child => this._renderSingleSelectedInputRowHtml(child, true)).join('')}
           </div>`
        : '';
      return `
        <div class="rounded-lg bg-white/90 border border-indigo-200 p-2">
          <button type="button" onclick="StagePage.toggleSelectedInputGroup('${escKey}')"
                  class="w-full flex items-center justify-between gap-2 text-left text-[11px] hover:bg-indigo-50/60 rounded px-1 py-0.5 transition-colors">
            <span class="flex items-center space-x-2 min-w-0">
              <span class="w-4 h-4 rounded bg-indigo-100 text-indigo-800 flex items-center justify-center font-extrabold text-[10px] shrink-0">${isOpen ? '▾' : '▸'}</span>
              <span class="px-1.5 py-0.5 rounded font-mono font-bold bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px]">${this._escapeHtml(g.item_code)}</span>
              <span class="font-bold text-gray-900 truncate">${this._escapeHtml(g.name)}</span>
              <span class="px-2 py-0.5 rounded-full bg-purple-100 text-purple-800 border border-purple-200 text-[10px] font-bold shrink-0">${g.items.length} parts</span>
            </span>
            <span class="text-[10px] font-semibold text-indigo-600 shrink-0">${isOpen ? 'Hide parts' : 'Expand parts ▸'}</span>
          </button>
          ${childrenHtml}
        </div>`;
    }).join('');
  },

  toggleInfoSubtreeNode: function(domId) {
    const el = document.getElementById(domId);
    const caret = document.getElementById(`${domId}-caret`);
    if (!el) return;
    const willOpen = el.classList.contains('hidden');
    el.classList.toggle('hidden', !willOpen);
    if (caret) caret.textContent = willOpen ? '▾' : '▸';
  },

  _renderInfoSubtreeHtml: function(nodes, depth = 0, prefix = 'sub') {
    if (!Array.isArray(nodes) || nodes.length === 0) return '';
    return nodes.map((node, idx) => {
      const children = Array.isArray(node.children) ? node.children : [];
      const hasChildren = children.length > 0;
      const domId = `${prefix}-${depth}-${idx}`;
      const uidVal = node.uid || node.allocated_serial_number || node.serial_number || 'Unserialized';
      const srcLabel = node.source_stage_name || node.source_stage_key || 'Master BoM';
      const compName = node.component_name || node.name || node.item_code || 'Component';
      const pdfs = Array.isArray(node.pdf_attachments) ? node.pdf_attachments : [];
      const pdfChips = pdfs.length > 0
        ? `<div class="mt-1 flex flex-wrap gap-1.5">${pdfs.map(a => this._formatDisplayParamValue(a.ref || `pdf:${a.id}:${a.filename}`)).join('')}</div>`
        : '';
      const infoBtn = node.source_product_id
        ? `<button type="button" onclick="StagePage.openInputComponentInfoModal('${node.source_product_id}', true)"
                   class="px-2 py-0.5 rounded bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 text-[10px] font-bold transition-colors shrink-0">
             ℹ️ Info
           </button>`
        : '';
      const toggleBtn = hasChildren
        ? `<button type="button" onclick="StagePage.toggleInfoSubtreeNode('${domId}')"
                   class="w-5 h-5 rounded bg-indigo-100 hover:bg-indigo-200 text-indigo-800 flex items-center justify-center font-extrabold text-[10px] shrink-0"
                   title="Expand/collapse sub-components">
             <span id="${domId}-caret">▸</span>
           </button>`
        : `<span class="w-5 h-5 rounded bg-slate-100 text-slate-500 flex items-center justify-center text-[10px] shrink-0">•</span>`;

      return `
        <div class="${depth > 0 ? 'ml-4 pl-2.5 border-l-2 border-indigo-200' : ''}">
          <div class="p-2.5 rounded-lg bg-white border border-gray-200 flex items-start justify-between gap-2">
            <div class="flex items-start space-x-2 min-w-0 flex-1">
              ${toggleBtn}
              <div class="min-w-0 flex-1">
                <div class="flex flex-wrap items-center gap-1.5">
                  <span class="px-1.5 py-0.5 rounded font-mono font-bold bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px]">${this._escapeHtml(node.item_code || 'N/A')}</span>
                  <span class="font-bold text-gray-900 text-xs">${this._escapeHtml(compName)}</span>
                  <span class="px-1.5 py-0.5 rounded font-mono font-bold bg-emerald-50 text-emerald-800 border border-emerald-200 text-[10px]">🆔 ${this._escapeHtml(uidVal)}</span>
                  ${hasChildren ? `<span class="text-[10px] text-purple-700 font-semibold">(${children.length} sub-part${children.length === 1 ? '' : 's'})</span>` : ''}
                </div>
                <div class="text-[10px] text-gray-500 mt-0.5">Origin: ${this._escapeHtml(srcLabel)} · Qty: ${this._escapeHtml(node.quantity || '1')}</div>
                ${pdfChips}
              </div>
            </div>
            <div class="shrink-0">${infoBtn}</div>
          </div>
          ${hasChildren ? `<div id="${domId}" class="hidden mt-1.5 space-y-1.5">${this._renderInfoSubtreeHtml(children, depth + 1, domId)}</div>` : ''}
        </div>`;
    }).join('');
  },

  openInputComponentInfoModal: async function(productId, pushHistory = false, preserveHistory = false) {
    if (!this.currentPU || !productId) return;
    if (!Array.isArray(this._compInfoHistory)) this._compInfoHistory = [];
    if (pushHistory && this._currentCompInfoId && this._currentCompInfoId !== productId) {
      this._compInfoHistory.push(this._currentCompInfoId);
    } else if (!pushHistory && !preserveHistory) {
      this._compInfoHistory = [];
    }
    this._currentCompInfoId = productId;

    const modal = document.getElementById('modal-input-component-info');
    const titleEl = document.getElementById('compinfo-modal-title');
    const subEl = document.getElementById('compinfo-modal-subtitle');
    const bodyEl = document.getElementById('compinfo-modal-body');
    const backBtn = document.getElementById('btn-compinfo-back');

    if (backBtn) backBtn.classList.toggle('hidden', this._compInfoHistory.length === 0);
    if (titleEl) titleEl.textContent = 'Component Information';
    if (subEl) subEl.textContent = 'Loading recorded parameters & sub-components...';
    if (bodyEl) bodyEl.innerHTML = `<div class="py-10 text-center text-gray-400">Loading component traceability details...</div>`;
    if (modal) modal.classList.remove('hidden');

    try {
      const resp = await AuthAPI.getFinishedProductBoM(this.currentPU.id, productId);
      const prod = resp.product || {};
      const bom = resp.bom || resp.bom_components || [];
      const allPdfs = resp.all_pdf_attachments || prod.all_pdf_attachments || [];

      const prodUid = prod.uid || prod.serial_number || 'N/A';
      if (titleEl) titleEl.textContent = `${prod.product_name || 'Component'} (${prod.product_code || 'N/A'})`;
      if (subEl) subEl.textContent = `UID: ${prodUid} · Origin: ${prod.stage_name || prod.stage_key || '—'}`;

      const isFaulty = String(prod.inspection_status || '').toUpperCase() === 'FAULTY' || String(prod.status || '').toUpperCase() === 'REJECTED';
      const statusBadge = isFaulty
        ? `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-rose-100 text-rose-800 border border-rose-300">❌ FAULTY</span>`
        : `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">✅ ${this._escapeHtml(prod.status || 'OK')}</span>`;

      // 1. Aggregated PDF documents from this component & all sub-components
      const docsHtml = allPdfs.length > 0 ? `
        <div class="p-3.5 rounded-xl bg-rose-50/60 border border-rose-200 space-y-2">
          <div class="flex items-center justify-between">
            <h4 class="text-[11px] font-extrabold uppercase tracking-wider text-rose-900">📎 Attached PDF Documents (${allPdfs.length}) — Component &amp; Sub-Components</h4>
          </div>
          <div class="space-y-1.5">
            ${allPdfs.map(att => `
              <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 rounded-lg bg-white border border-rose-200">
                <div class="min-w-0">
                  <div class="font-bold text-gray-900 text-xs truncate">📄 ${this._escapeHtml(att.filename)}</div>
                  <div class="text-[10px] text-gray-500 font-mono">
                    Param: ${this._escapeHtml(att.param_key || 'pdf')} · From: ${this._escapeHtml(att.source_product_code || '')} (${this._escapeHtml(att.source_serial || '')}) @ ${this._escapeHtml(att.source_stage_name || att.source_stage_key || '—')}
                  </div>
                </div>
                <div class="shrink-0">${this._formatDisplayParamValue(att.ref || `pdf:${att.id}:${att.filename}`)}</div>
              </div>
            `).join('')}
          </div>
        </div>` : '';

      // 2. All Recorded Parameters till now (parameter_values + non-internal immutable_fields)
      const pvals = (prod.parameter_values && typeof prod.parameter_values === 'object') ? prod.parameter_values : {};
      const imm = (prod.immutable_fields && typeof prod.immutable_fields === 'object') ? prod.immutable_fields : {};
      const skipKeys = new Set(['is_traceable', 'rework_history', 'consumptions', 'source_item_code', 'source_item_name', 'source_product_id', 'source_stage_key', 'source_serial_number']);
      const rows = [];
      const seenNorm = new Set();

      Object.entries(pvals).forEach(([k, v]) => {
        if (v === '' || v === null || v === undefined || skipKeys.has(k)) return;
        const isObj = (v && typeof v === 'object' && 'value' in v);
        rows.push({
          key: k,
          value: isObj ? v.value : v,
          unit: isObj ? (v.unit || '') : '',
          stage: isObj ? (v.stage_key || prod.stage_key || '—') : (prod.stage_key || '—'),
          by: isObj ? (v.recorded_by || prod.created_by || 'Operator') : (prod.created_by || 'Operator')
        });
        seenNorm.add(k.toLowerCase());
      });
      Object.entries(imm).forEach(([k, v]) => {
        if (v === '' || v === null || v === undefined || typeof v === 'object' || skipKeys.has(k) || seenNorm.has(k.toLowerCase())) return;
        rows.push({
          key: k,
          value: v,
          unit: '',
          stage: prod.stage_key || '—',
          by: prod.created_by || 'Operator'
        });
      });

      const paramsTableHtml = rows.length > 0 ? `
        <div class="bg-white border border-gray-200 rounded-xl overflow-hidden">
          <div class="px-3.5 py-2 bg-slate-50 border-b border-gray-200 text-[11px] font-extrabold uppercase tracking-wider text-slate-700">
            📊 All Recorded Parameters Till Now (${rows.length})
          </div>
          <div class="overflow-x-auto">
            <table class="w-full text-left text-xs border-collapse">
              <thead class="bg-gray-50 text-[10px] font-bold text-gray-500 uppercase border-b border-gray-200">
                <tr>
                  <th class="py-2 px-3">Parameter</th>
                  <th class="py-2 px-3">Recorded Value</th>
                  <th class="py-2 px-3">Work Center</th>
                  <th class="py-2 px-3">Recorded By</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-gray-100">
                ${rows.map(r => `
                  <tr class="hover:bg-slate-50">
                    <td class="py-2 px-3 font-bold text-gray-800">${this._escapeHtml(r.key.replace(/_/g, ' '))}</td>
                    <td class="py-2 px-3 font-mono font-bold text-indigo-700">${this._formatDisplayParamValue(r.value, r.unit)}</td>
                    <td class="py-2 px-3 font-mono text-[10px] text-amber-800">${this._escapeHtml(r.stage)}</td>
                    <td class="py-2 px-3 text-gray-600">${this._escapeHtml(r.by)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>` : `
        <div class="p-4 bg-white border border-gray-200 rounded-xl text-center text-gray-400 italic">
          No parameters recorded on this component yet.
        </div>`;

      // 3. Sub-components tree
      const subTreeHtml = bom.length > 0 ? `
        <div class="bg-white border border-gray-200 rounded-xl p-3.5 space-y-2">
          <div class="text-[11px] font-extrabold uppercase tracking-wider text-indigo-800">
            🧬 Constituent Sub-Components (${bom.length})
          </div>
          <div class="space-y-1.5">
            ${this._renderInfoSubtreeHtml(bom, 0, 'compinfo')}
          </div>
        </div>` : '';

      const createdDate = prod.created_at ? new Date(prod.created_at).toLocaleString() : '—';
      if (bodyEl) {
        bodyEl.innerHTML = `
          <div class="p-3.5 bg-white border border-gray-200 rounded-xl flex flex-wrap items-center justify-between gap-3">
            <div>
              <div class="text-[10px] uppercase font-bold text-gray-400">Component Details</div>
              <div class="font-extrabold text-gray-900 text-sm">${this._escapeHtml(prod.product_name || 'Component')}</div>
              <div class="text-[11px] text-gray-600 mt-0.5">
                Code: <span class="font-mono font-bold">${this._escapeHtml(prod.product_code || 'N/A')}</span> ·
                Origin: <span class="font-semibold">${this._escapeHtml(prod.stage_name || prod.stage_key || '—')}</span> ·
                By: ${this._escapeHtml(prod.created_by || 'Operator')} (${this._escapeHtml(createdDate)})
              </div>
              ${prod.defect_reason ? `<div class="mt-1 text-[11px] font-bold text-rose-700">Defect: ${this._escapeHtml(prod.defect_reason)}</div>` : ''}
            </div>
            <div class="text-right space-y-1">
              <div class="font-mono font-extrabold text-xs px-2.5 py-1 rounded bg-indigo-50 border border-indigo-200 text-indigo-900">🆔 ${this._escapeHtml(prodUid)}</div>
              ${prod.uid && prod.serial_number && prod.uid !== prod.serial_number ? `<div class="font-mono text-[10px] text-gray-500">SN: ${this._escapeHtml(prod.serial_number)}</div>` : ''}
              <div>${statusBadge}</div>
            </div>
          </div>
          ${docsHtml}
          ${paramsTableHtml}
          ${subTreeHtml}
        `;
      }
    } catch (err) {
      console.error('Failed to load component info:', err);
      if (bodyEl) {
        bodyEl.innerHTML = `<div class="p-4 bg-rose-50 border border-rose-200 rounded-xl text-rose-800 font-semibold">Failed to load component info: ${this._escapeHtml(err.message)}</div>`;
      }
    }
  },

  goBackInputComponentInfo: function() {
    if (!Array.isArray(this._compInfoHistory) || this._compInfoHistory.length === 0) return;
    const prevId = this._compInfoHistory.pop();
    this._currentCompInfoId = null;
    this.openInputComponentInfoModal(prevId, false, true);
  },

  openReplaceInputModal: function(productId) {
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can replace components.', 'error');
      return;
    }
    const item = (this.selectedInputItems || []).find(it => it.id === productId)
      || (this.availableInputItems || []).find(it => it.id === productId);
    if (!item) {
      showToast('Input component not found.', 'error');
      return;
    }

    document.getElementById('replace-input-product-id').value = item.id;
    document.getElementById('replace-input-comp-name').textContent = `${item.name || item.item_code} (${item.item_code || 'N/A'})`;
    document.getElementById('replace-input-comp-sn').textContent = `SN: ${item.serial_number || 'N/A'}`;
    document.getElementById('replace-input-origin-stage').textContent = `Origin: ${item.stage_name || item.stage_key}`;
    const reasonEl = document.getElementById('replace-input-reason');
    if (reasonEl) reasonEl.value = '';

    // List conforming AVAILABLE candidates of the same component from the originating Work Center
    const candidates = (this.availableInputItems || []).filter(c =>
      c.id !== item.id
      && String(c.stage_key || '') === String(item.stage_key || '')
      && String(c.item_code || '').toUpperCase() === String(item.item_code || '').toUpperCase()
      && c.status === 'AVAILABLE'
    );
    const sel = document.getElementById('replace-input-candidate');
    const hint = document.getElementById('replace-input-availability-hint');
    if (sel) {
      sel.innerHTML = `<option value="">Auto-select next available conforming unit (FIFO)</option>` +
        candidates.map(c => `<option value="${this._escapeHtml(c.id)}">${this._escapeHtml(c.serial_number || c.id)} (${this._escapeHtml(c.stage_name || c.stage_key)})</option>`).join('');
    }
    if (hint) {
      if (candidates.length > 0) {
        hint.textContent = `${candidates.length} conforming replacement unit(s) currently available in ${item.stage_name || item.stage_key}.`;
        hint.className = 'text-[10px] text-emerald-700 font-semibold mt-1';
      } else {
        hint.textContent = `⚠️ No conforming replacement currently visible in ${item.stage_name || item.stage_key} — server will verify live stock on submit.`;
        hint.className = 'text-[10px] text-amber-700 font-semibold mt-1';
      }
    }

    const modal = document.getElementById('modal-replace-input');
    if (modal) modal.classList.remove('hidden');
    if (reasonEl) setTimeout(() => reasonEl.focus(), 50);
  },

  submitReplaceInputComponent: async function(event) {
    if (event) event.preventDefault();
    const productId = document.getElementById('replace-input-product-id')?.value || '';
    const reason = (document.getElementById('replace-input-reason')?.value || '').trim();
    const replacementId = (document.getElementById('replace-input-candidate')?.value || '').trim();
    if (!productId || !reason) {
      showToast('Please provide a defect/return reason before replacing the component.', 'error');
      return;
    }

    const btn = document.getElementById('btn-confirm-replace-input');
    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Replacing...';
    }
    try {
      const resp = await AuthAPI.replaceStageInputComponent(
        this.currentPU.id,
        this.currentStageKey,
        productId,
        reason,
        replacementId
      );
      const rep = resp.replacement;
      if (rep) {
        // Swap old component for newly reserved replacement inside selectedInputItems & availableInputItems
        this.selectedInputItems = (this.selectedInputItems || []).map(it => it.id === productId ? rep : it);
        if (this.selectedInputItem && this.selectedInputItem.id === productId) {
          this.selectedInputItem = rep;
          const selSnEl = document.getElementById('newprod-selected-input-sn');
          if (selSnEl && this.selectedInputItems.length === 1 && rep.serial_number) {
            selSnEl.textContent = `SN: ${rep.serial_number}`;
          }
          const pSerial = document.getElementById('newprod-serial');
          if (pSerial && this.selectedInputItems.length === 1 && rep.serial_number) {
            const pCode = document.getElementById('newprod-code')?.value?.trim() || '';
            if (pCode.toUpperCase() === String(rep.item_code || '').toUpperCase()) {
              pSerial.value = rep.serial_number;
            }
          }
        }
        if (this.selectedReservedIds) {
          this.selectedReservedIds.delete(productId);
          this.selectedReservedIds.add(rep.id);
        }
        this.availableInputItems = (this.availableInputItems || [])
          .filter(it => it.id !== productId)
          .map(it => it.id === rep.id ? rep : it);
        if (!this.availableInputItems.some(it => it.id === rep.id)) {
          this.availableInputItems.unshift(rep);
        }
        this._renderSelectedInputsTree();
        this.renderProcessingQueue();
      }
      this.closeOverlayModal('modal-replace-input');
      showToast(resp.message || 'Component replaced successfully.', 'success');
    } catch (err) {
      console.error('Replace input failed:', err);
      showToast('Replace failed: ' + err.message, 'error');
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = '<span>🔄</span><span>Return Faulty &amp; Get Replacement</span>';
      }
    }
  },

  openDiscardInputFaultyModal: function(productId) {
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can discard components.', 'error');
      return;
    }
    const item = (this.selectedInputItems || []).find(it => it.id === productId)
      || (this.availableInputItems || []).find(it => it.id === productId);
    if (!item) {
      showToast('Input component not found.', 'error');
      return;
    }

    document.getElementById('discard-input-product-id').value = item.id;
    document.getElementById('discard-input-comp-name').textContent = `${item.name || item.item_code} (${item.item_code || 'N/A'})`;
    document.getElementById('discard-input-comp-sn').textContent = `SN: ${item.serial_number || 'N/A'}`;
    document.getElementById('discard-input-origin-stage').textContent = `Origin: ${item.stage_name || item.stage_key}`;
    const reasonEl = document.getElementById('discard-input-reason');
    if (reasonEl) reasonEl.value = '';

    const modal = document.getElementById('modal-discard-input-faulty');
    if (modal) modal.classList.remove('hidden');
    if (reasonEl) setTimeout(() => reasonEl.focus(), 50);
  },

  submitDiscardInputAsFaulty: async function(event) {
    if (event) event.preventDefault();
    const productId = document.getElementById('discard-input-product-id')?.value || '';
    const reason = (document.getElementById('discard-input-reason')?.value || '').trim();
    if (!productId || !reason) {
      showToast('Please provide a defect/fault reason before discarding the component.', 'error');
      return;
    }

    const btn = document.getElementById('btn-confirm-discard-input');
    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Discarding...';
    }
    try {
      const resp = await AuthAPI.discardStageInputAsFaulty(
        this.currentPU.id,
        this.currentStageKey,
        productId,
        reason
      );

      // Remove discarded component from local reserved/selected lists
      this.availableInputItems = (this.availableInputItems || []).filter(it => it.id !== productId);
      this.selectedInputItems = (this.selectedInputItems || []).filter(it => it.id !== productId);
      if (this.selectedReservedIds) this.selectedReservedIds.delete(productId);
      if (this.processingSelectedIds) this.processingSelectedIds.delete(productId);

      this.closeOverlayModal('modal-discard-input-faulty');

      // If the Work modal is open, either update remaining selected inputs or close if none remain
      const addModal = document.getElementById('modal-add-stage-product');
      const entryForm = document.getElementById('newprod-entry-form');
      if (addModal && !addModal.classList.contains('hidden') && entryForm && !entryForm.classList.contains('hidden')) {
        if (this.selectedInputItems.length === 0) {
          this.closeModals();
        } else {
          this.selectedInputItem = this.selectedInputItems[0];
          this._renderSelectedInputsTree();
        }
      } else if (addModal && !addModal.classList.contains('hidden')) {
        const q = document.getElementById('newprod-input-filter')?.value || '';
        this.renderAddProductInputList(q);
      }

      this.renderProcessingQueue();
      this._syncStageWorkspaceTabs(true);
      showToast(resp.message || 'Component marked faulty and returned to its originating Work Center.', 'success');
    } catch (err) {
      console.error('Discard input failed:', err);
      showToast('Discard failed: ' + err.message, 'error');
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = '<span>❌</span><span>Mark Faulty &amp; Return</span>';
      }
    }
  },

  openResolveFaultyModal: function(productId) {
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned operators in this Work Center can fix or disposition faulty components.', 'error');
      return;
    }
    const prod = (this.finishedProducts || []).find(p => p.id === productId);
    if (!prod) {
      showToast('Component not found.', 'error');
      return;
    }
    const imm = prod.immutable_fields || {};
    document.getElementById('resolve-faulty-product-id').value = prod.id;
    document.getElementById('resolve-faulty-name').textContent = `${prod.product_name || 'Component'} (${prod.product_code || 'N/A'})`;
    document.getElementById('resolve-faulty-sn').textContent = `SN: ${prod.serial_number || 'N/A'}`;
    document.getElementById('resolve-faulty-reason').textContent = `Defect: ${prod.defect_reason || 'Marked as faulty'}`;

    const retMeta = document.getElementById('resolve-faulty-return-meta');
    if (retMeta) {
      if (imm.returned_from_stage) {
        retMeta.textContent = `Returned faulty from ${imm.returned_from_stage_name || imm.returned_from_stage} by ${imm.returned_by || 'Downstream Operator'}${imm.replaced_by_serial ? ` (replaced with ${imm.replaced_by_serial})` : ''}`;
        retMeta.classList.remove('hidden');
      } else {
        retMeta.classList.add('hidden');
      }
    }

    const radios = document.getElementsByName('resolve-faulty-action');
    radios.forEach(r => { r.checked = (r.value === 'FIX'); });
    const notesEl = document.getElementById('resolve-faulty-notes');
    if (notesEl) notesEl.value = '';

    const modal = document.getElementById('modal-resolve-faulty');
    if (modal) modal.classList.remove('hidden');
  },

  submitResolveFaulty: async function(event) {
    if (event) event.preventDefault();
    const productId = document.getElementById('resolve-faulty-product-id')?.value || '';
    const notes = (document.getElementById('resolve-faulty-notes')?.value || '').trim();
    let action = 'FIX';
    document.getElementsByName('resolve-faulty-action').forEach(r => {
      if (r.checked) action = r.value;
    });
    if (!productId) return;

    const btn = document.getElementById('btn-confirm-resolve-faulty');
    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Saving...';
    }
    try {
      const resp = await AuthAPI.resolveFaultyProduct(
        this.currentPU.id,
        this.currentStageKey,
        productId,
        action,
        notes
      );
      this.closeOverlayModal('modal-resolve-faulty');
      showToast(resp.message || 'Faulty component disposition saved.', 'success');
      await this.loadFinishedProducts();
    } catch (err) {
      console.error('Resolve faulty failed:', err);
      showToast('Failed to update component: ' + err.message, 'error');
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = 'Save Decision';
      }
    }
  },

  submitAddProduct: async function(event) {
    if (event) event.preventDefault();
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can record outputs.', 'error');
      return;
    }

    const name = document.getElementById('newprod-name')?.value?.trim() || '';
    const code = (document.getElementById('newprod-code')?.value?.trim() || '').toUpperCase();
    const isNonTraceable = (
      this.selectedInputItem
      && this.selectedInputItem.is_traceable === false
      && (!Array.isArray(this.selectedInputItems) || this.selectedInputItems.length <= 1)
    );

    if (!name || !code) {
      showToast('Output product name and code are required', 'error');
      return;
    }

    const user = AuthState.getUser();
    const createdBy = (user && (user.full_name || user.email)) || localStorage.getItem('masar_user_full_name') || localStorage.getItem('masar_user_email') || 'Operator';

    if (isNonTraceable) {
      const ntBatch = document.getElementById('newprod-nt-batch')?.value?.trim() || '';
      const ntPo = document.getElementById('newprod-nt-po')?.value?.trim() || '';
      const ntQty = document.getElementById('newprod-nt-qty')?.value?.trim() || '1';
      if (!ntBatch || !ntPo || !ntQty) {
        showToast('For non-traceable items, Batch Number, PO Number, and Quantity are required', 'error');
        return;
      }

      const sel = this.selectedInputItem;
      const ntParams = { batch_lot: ntBatch, po_number: ntPo, quantity: ntQty };
      const ntImm = {
        is_traceable: false,
        batch_lot: ntBatch,
        po_number: ntPo,
        quantity: ntQty,
        Quantity: ntQty,
        source_item_code: sel.item_code || '',
        source_item_name: sel.name || ''
      };
      // Collect any downstream stage-assigned parameters rendered for this non-traceable batch
      const ntParamsContainer = document.getElementById('newprod-assigned-params-container');
      if (ntParamsContainer) {
        ntParamsContainer.querySelectorAll('[data-param-key]').forEach(ctrl => {
          const pKey = ctrl.getAttribute('data-param-key');
          const pVal = (ctrl.value || '').trim();
          if (pKey && pVal !== '') {
            ntParams[pKey] = pVal;
            ntImm[pKey] = pVal;
          }
        });
      }
      const reservedIds = [];
      if (sel.source_type === 'PREVIOUS_STAGE' && sel.id) {
        ntImm.source_product_id = sel.id;
        ntImm.source_stage_key = sel.stage_key || '';
        reservedIds.push(sel.id);
      }
      try {
        await AuthAPI.createFinishedProduct(this.currentPU.id, this.currentStageKey, {
          product_name: name,
          product_code: code,
          is_traceable: false,
          quantity: ntQty,
          created_by: createdBy,
          component_origin: reservedIds.length > 0 ? 'STAGE_OUTPUT' : 'PROCURED',
          immutable_fields: ntImm,
          parameter_values: ntParams,
          bom_components: [{
            item_code: sel.item_code || code,
            component_name: sel.name || name,
            name: sel.name || name,
            source_type: sel.source_type || 'BOM',
            source_product_id: sel.source_type === 'PREVIOUS_STAGE' ? sel.id : null,
            source_stage_key: sel.stage_key || '',
            quantity: ntQty
          }],
          reserved_product_ids: reservedIds
        });
        this.closeModals();
        showToast(`Recorded non-traceable batch '${ntBatch}' (${ntQty}) for '${name}'`, 'success');
        await this.refreshStageWorkspace();
      } catch (err) {
        console.error('Failed to record non-traceable item:', err);
        showToast('Failed to record item: ' + err.message, 'error');
      }
      return;
    }

    const serial = document.getElementById('newprod-serial')?.value?.trim() || '';
    const qty = document.getElementById('newprod-quantity')?.value?.trim() || '1';
    const commonMetaHidden = document.getElementById('newprod-common-metadata-section')?.classList.contains('hidden');
    const storageRaw = document.getElementById('newprod-storage')?.value?.trim() || '';
    const mfgRaw = document.getElementById('newprod-manufacturer')?.value?.trim() || '';
    const storage = storageRaw || (commonMetaHidden ? (this.selectedInputItem?.storage_location || '') : 'Main Storage Bay');
    const mfg = mfgRaw || (commonMetaHidden ? (this.selectedInputItem?.manufacturer || '') : 'In-House Assembly');

    // Gather stage assigned properties
    const parameterValues = {};
    const paramsContainer = document.getElementById('newprod-assigned-params-container');
    if (paramsContainer) {
      const controls = paramsContainer.querySelectorAll('[data-param-key]');
      controls.forEach(ctrl => {
        const pKey = ctrl.getAttribute('data-param-key');
        const pVal = (ctrl.value || '').trim();
        if (pKey && pVal !== '') {
          parameterValues[pKey] = pVal;
        }
      });
    }

    // Gather dynamic custom fields
    const dynamicFields = {};
    const dynContainer = document.getElementById('newprod-dynamic-fields-container');
    if (dynContainer) {
      const inputs = dynContainer.querySelectorAll('input[data-field-name]');
      inputs.forEach(inp => {
        const fName = inp.getAttribute('data-field-name');
        const fVal = inp.value.trim();
        if (fName && fVal) {
          dynamicFields[fName] = fVal;
        }
      });
    }

    const immutable = {
      'Quantity': qty,
      'Storage Location': storage,
      'Manufacturer': mfg,
      ...parameterValues,
      ...dynamicFields
    };

    const bomComponents = [];
    const reservedProductIds = [];
    const selectedList = (Array.isArray(this.selectedInputItems) && this.selectedInputItems.length > 0)
      ? this.selectedInputItems
      : (this.selectedInputItem ? [this.selectedInputItem] : []);

    selectedList.forEach((sel, idx) => {
      if (idx === 0) {
        immutable.source_item_code = sel.item_code || '';
        immutable.source_item_name = sel.name || '';
        if (sel.source_type === 'PREVIOUS_STAGE') {
          immutable.source_product_id = sel.id;
          immutable.source_stage_key = sel.stage_key || '';
          if (sel.serial_number) immutable.source_serial_number = sel.serial_number;
        }
      }
      if (sel.source_type === 'PREVIOUS_STAGE' && sel.id) {
        reservedProductIds.push(sel.id);
      }
      const consumeQtyInput = (sel.id && document.querySelector(`[data-consume-qty-for="${sel.id}"]`)) || null;
      const consumeQtyVal = consumeQtyInput ? consumeQtyInput.value.trim() : '';
      const entryObj = {
        item_code: sel.item_code || '',
        component_name: sel.name || '',
        name: sel.name || '',
        source_type: sel.source_type || 'BOM',
        source_product_id: sel.source_type === 'PREVIOUS_STAGE' ? sel.id : null,
        source_stage_key: sel.stage_key || '',
        serial_number: sel.serial_number || '',
        allocated_serial_number: sel.serial_number || '',
        quantity: consumeQtyVal || (sel.is_traceable === false && selectedList.length > 1 ? '1' : (sel.quantity || qty))
      };
      if (consumeQtyVal) {
        entryObj.consume_quantity = consumeQtyVal;
      } else if (sel.is_traceable === false && selectedList.length > 1) {
        entryObj.consume_quantity = '1';
      }
      bomComponents.push(entryObj);
    });

    try {
      const payload = {
        product_name: name,
        product_code: code,
        created_by: createdBy,
        component_origin: reservedProductIds.length > 0 ? 'STAGE_OUTPUT' : 'PROCURED',
        immutable_fields: immutable,
        parameter_values: parameterValues,
        bom_components: bomComponents,
        reserved_product_ids: reservedProductIds
      };
      const uidSecVisible = !document.getElementById('newprod-uid-section')?.classList.contains('hidden');
      const uidPrefixVal = document.getElementById('newprod-uid-prefix')?.value?.trim() || '';
      if (uidSecVisible && uidPrefixVal) {
        payload.uid_prefix = uidPrefixVal;
      }
      if (serial) {
        payload.serial_number = serial;
      } else if (parameterValues.internal_component_id) {
        payload.internal_component_id = parameterValues.internal_component_id;
      }

      await AuthAPI.createFinishedProduct(this.currentPU.id, this.currentStageKey, payload);
      this.closeModals();
      showToast(`Saved '${name}' as output of ${this.currentStage ? this.currentStage.name : this.currentStageKey}`, 'success');
      await this.refreshStageWorkspace();
    } catch (err) {
      console.error('Failed to add product:', err);
      showToast('Failed to add product: ' + err.message, 'error');
    }
  },

  openAddFieldModal: function() {
    if (!this.isAdmin()) {
      showToast('Admin privilege required to add custom fields', 'error');
      return;
    }
    const nameEl = document.getElementById('modal-field-stage-name');
    if (nameEl && this.currentStage) nameEl.textContent = this.currentStage.name;

    const input = document.getElementById('newfield-name');
    if (input) input.value = '';

    const modal = document.getElementById('modal-add-stage-field');
    if (modal) modal.classList.remove('hidden');
  },

  submitAddField: async function(event) {
    if (event) event.preventDefault();
    if (!this.isAdmin()) {
      showToast('Admin privilege required to add custom fields', 'error');
      return;
    }

    const input = document.getElementById('newfield-name');
    const fieldName = input ? input.value.trim() : '';
    if (!fieldName) {
      showToast('Field name is required', 'error');
      return;
    }

    const currentFields = (this.currentStage && Array.isArray(this.currentStage.custom_fields)) ? [...this.currentStage.custom_fields] : [];
    if (currentFields.some(f => f.toLowerCase() === fieldName.toLowerCase())) {
      showToast(`Field '${fieldName}' already exists on this stage`, 'error');
      return;
    }

    currentFields.push(fieldName);

    try {
      await AuthAPI.updateStageConfig(this.currentPU.id, this.currentStage.id, {
        output_product_name: this.currentStage.output_product_name || '',
        output_product_code: this.currentStage.output_product_code || '',
        input_items: this.currentStage.input_items || [],
        intermediate_statuses: this.currentStage.intermediate_statuses || [],
        custom_fields: currentFields
      });

      this.currentStage.custom_fields = currentFields;
      this.closeModals();
      showToast(`Dynamic field '${fieldName}' added successfully`, 'success');
      this.renderProductsRegistry();
    } catch (err) {
      console.error('Failed to add custom field:', err);
      showToast('Failed to save field: ' + err.message, 'error');
    }
  },

  openEditProductPropertiesModal: function(productId) {
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can modify product properties.', 'error');
      return;
    }

    const prod = (this.finishedProducts || []).find(p => p.id === productId);
    if (!prod) {
      showToast('Product not found in registry', 'error');
      return;
    }

    const idInput = document.getElementById('editprod-id');
    const nameInput = document.getElementById('editprod-name');
    const codeInput = document.getElementById('editprod-code');
    const serialInput = document.getElementById('editprod-serial');
    const qtyInput = document.getElementById('editprod-quantity');
    const storageInput = document.getElementById('editprod-storage');
    const mfrInput = document.getElementById('editprod-manufacturer');
    const dynContainer = document.getElementById('editprod-dynamic-fields-container');

    const imm = prod.immutable_fields || {};

    if (idInput) idInput.value = prod.id;
    if (nameInput) nameInput.value = prod.product_name;
    if (codeInput) codeInput.value = prod.product_code;
    if (serialInput) serialInput.value = prod.serial_number;
    if (qtyInput) qtyInput.value = imm['Quantity'] || imm['quantity'] || '1';
    if (storageInput) storageInput.value = imm['Storage Location'] || imm['storage'] || imm['Storage'] || '';
    if (mfrInput) mfrInput.value = imm['Manufacturer'] || imm['manufacturer'] || imm['Manufacture'] || '';

    // Render dynamic custom fields & stage assigned properties with mutability enforcement
    if (dynContainer) {
      const customFields = (this.currentStage && Array.isArray(this.currentStage.custom_fields)) ? this.currentStage.custom_fields : [];
      const assignedParams = (this.currentStage && Array.isArray(this.currentStage.assigned_parameters)) ? this.currentStage.assigned_parameters : [];
      const mutableParams = (this.currentStage && Array.isArray(this.currentStage.mutable_parameters)) ? this.currentStage.mutable_parameters : [];
      const standardKeys = ['quantity', 'storage location', 'storage', 'manufacturer', 'manufacture'];
      const combinedFields = Array.from(new Set([...customFields, ...assignedParams]));
      const dynamicFields = combinedFields.filter(f => !standardKeys.includes(f.toLowerCase().trim()));

      if (dynamicFields.length === 0) {
        dynContainer.innerHTML = `<p class="col-span-2 text-[11px] text-gray-400 italic">No additional dynamic fields configured for this stage.</p>`;
      } else {
        const paramDefs = Array.isArray(this.assignedParameters) ? this.assignedParameters : [];
        const pvals = (prod.parameter_values && typeof prod.parameter_values === 'object') ? prod.parameter_values : {};
        const unwrapVal = (v) => (v && typeof v === 'object' && 'value' in v) ? v.value : v;
        dynContainer.innerHTML = dynamicFields.map(field => {
          const fieldId = `editprod-field-${field.replace(/[^a-zA-Z0-9]/g, '_').toLowerCase()}`;
          const normField = field.toLowerCase().trim();
          const paramDef = paramDefs.find(p => String(p.param_key || '').toLowerCase() === normField) || { param_key: field, name: field, data_type: 'TEXT', options: [] };
          const currentVal = (imm[field] !== undefined && imm[field] !== '') ? imm[field] : (unwrapVal(pvals[field]) ?? unwrapVal(pvals[normField]) ?? '');
          const isAlwaysImmutable = normField === 'internal_component_id' || normField === 'serial_number';
          const isMutable = !isAlwaysImmutable && (mutableParams.length === 0 || mutableParams.includes(field) || mutableParams.includes(normField));
          const displayLbl = paramDef.name || field;
          const colSpanCls = ['RADIO', 'PDF'].includes(String(paramDef.data_type || '').toUpperCase()) ? 'sm:col-span-2' : '';
          const controlHtml = this._renderParameterControlHtml(paramDef, fieldId, currentVal, {
            attrName: 'data-field-name',
            keyVal: field,
            readOnly: !isMutable,
            accent: 'amber',
            productId: prod.id
          });
          return `
            <div class="${colSpanCls}">
              <label class="flex items-center justify-between text-xs font-bold text-gray-700 mb-1" for="${fieldId}">
                <span>${this._escapeHtml(displayLbl)}</span>
                <span class="text-[9px] font-mono px-1.5 py-0.2 rounded ${isMutable ? 'bg-amber-50 text-amber-700 border border-amber-200' : 'bg-slate-100 text-slate-500 border border-slate-200'}">
                  ${isMutable ? 'Mutable' : '🔒 Immutable'}
                </span>
              </label>
              ${controlHtml}
            </div>
          `;
        }).join('');
      }
    }

    const modal = document.getElementById('modal-edit-product-properties');
    if (modal) modal.classList.remove('hidden');
  },

  submitEditProductProperties: async function(event) {
    if (event) event.preventDefault();
    if (!this.canWorkInCurrentStage()) {
      showToast('Read-only access: only assigned workstation users can modify product properties.', 'error');
      return;
    }

    const idInput = document.getElementById('editprod-id');
    const prodId = idInput ? idInput.value : '';
    if (!prodId) {
      showToast('Missing product ID', 'error');
      return;
    }

    const prod = (this.finishedProducts || []).find(p => p.id === prodId);
    if (!prod) {
      showToast('Product not found in local registry', 'error');
      return;
    }

    const qty = (document.getElementById('editprod-quantity')?.value || '1').trim();
    const storage = (document.getElementById('editprod-storage')?.value || '').trim();
    const manufacturer = (document.getElementById('editprod-manufacturer')?.value || '').trim();

    // Start with existing immutable fields to preserve any extra properties
    const properties = Object.assign({}, prod.immutable_fields || {});
    properties['Quantity'] = qty;
    properties['Storage Location'] = storage;
    properties['Manufacturer'] = manufacturer;

    // Read dynamic fields (supports text, number, select, boolean, and RADIO tick options)
    const dynContainer = document.getElementById('editprod-dynamic-fields-container');
    if (dynContainer) {
      const controls = dynContainer.querySelectorAll('[data-field-name]');
      controls.forEach(ctrl => {
        const fieldName = ctrl.getAttribute('data-field-name');
        if (fieldName) {
          properties[fieldName] = (ctrl.value || '').trim();
        }
      });
    }

    const submitBtn = document.getElementById('btn-save-editprod');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Saving...';
    }

    try {
      const resp = await AuthAPI.updateProductProperties(this.currentPU.id, this.currentStageKey, prodId, properties);
      const updatedProduct = resp.product || resp;

      // Update in local array
      const idx = this.finishedProducts.findIndex(p => p.id === prodId);
      if (idx !== -1) {
        this.finishedProducts[idx].immutable_fields = properties;
        if (updatedProduct.immutable_fields) {
          this.finishedProducts[idx].immutable_fields = updatedProduct.immutable_fields;
        }
      }

      this.closeModals();
      showToast('Product properties updated successfully (Product identity remains immutable).', 'success');
      await this.loadFinishedProducts();
    } catch (err) {
      console.error('Failed to update product properties:', err);
      showToast('Failed to update product properties: ' + err.message, 'error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = '<span>💾</span><span>Save Properties</span>';
      }
    }
  },

  /* =================================================================== */
  /* PARENT STAGE CONTAINER VIEW                                         */
  /* =================================================================== */
  renderParentStageView: function() {
    const parentViewTitle = document.getElementById('parent-view-title');
    const parentViewHeader = document.getElementById('parent-view-header');
    if (parentViewTitle && this.currentStage) {
      parentViewTitle.textContent = this.currentStage.name;
    }
    if (parentViewHeader && this.currentStage) {
      parentViewHeader.title = this.currentStage.description || this.currentStage.name;
    }

    const grid = document.getElementById('parent-child-units-grid');
    if (!grid) return;

    const children = (this.stages || [])
      .filter(s => s.parent_stage_key === this.currentStageKey)
      .sort((a, b) => ((a.sequence_num ?? 0) - (b.sequence_num ?? 0)) || String(a.id || '').localeCompare(String(b.id || '')));

    if (children.length === 0) {
      grid.innerHTML = `
        <div class="col-span-full p-8 text-center bg-white rounded-xl border border-dashed border-indigo-300">
          <div class="text-3xl mb-2">⚙️</div>
          <h4 class="font-bold text-gray-800 text-sm">No Work Centers Defined in this Division</h4>
          <p class="text-xs text-gray-500 mt-1 max-w-md mx-auto">
            This Division currently does not have any Work Centers assigned to it.
            Workstations, BoM inputs, outputs, parameter tracking specifications, and operational tools are configured inside Work Centers.
          </p>
          <a href="settings.html?tab=stages" class="inline-flex items-center space-x-1.5 mt-4 px-4 py-2 bg-gradient-to-r from-sky-100 to-indigo-100 hover:from-sky-200 hover:to-indigo-200 text-indigo-900 border border-indigo-200 rounded-xl text-xs font-bold transition-all shadow-xs">
            <span>⚙️</span><span>Configure Divisions &amp; Work Centers in Settings</span>
          </a>
        </div>
      `;
      return;
    }

    grid.innerHTML = children.map(child => {
      const bomCount = (child.bom_inputs || []).length;
      const outCount = (child.output_items || []).length || (child.output_product_name ? 1 : 0);
      const propsCount = (child.assigned_parameters || []).length;
      const widgets = child.enabled_widgets || {};

      const widgetPills = [];
      if (widgets.auto_tag_generator && widgets.auto_tag_generator.enabled === true) {
        widgetPills.push('<span class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-purple-100 text-purple-800 border border-purple-200">🏷️ Auto-Tag</span>');
      }
      if (widgets.tag_scanner && widgets.tag_scanner.enabled === true) {
        widgetPills.push('<span class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">📷 Scanner</span>');
      }
      if (widgets.tag_printer && widgets.tag_printer.enabled === true) {
        widgetPills.push('<span class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-indigo-100 text-indigo-800 border border-indigo-200">🖨️ Printer</span>');
      }
      if (widgets.instructions_pdf && widgets.instructions_pdf.enabled === true) {
        widgetPills.push('<span class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-sky-100 text-sky-800 border border-sky-200">📄 Instructions</span>');
      }

      const childTooltip = this._escapeHtml(child.description || `${child.name} (${child.stage_key})`);
      return `
        <div title="${childTooltip}" class="bg-white border-2 border-indigo-200 hover:border-teal-500 rounded-xl p-4 shadow-2xs hover:shadow-md transition-all flex flex-col justify-between space-y-3">
          <div>
            <div class="flex items-center justify-between mb-1.5">
              <span class="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-indigo-100 text-indigo-900 border border-indigo-200">
                Stage ${child.sequence_num || '--'}: ${this._escapeHtml(child.stage_key)}
              </span>
            </div>
            <h4 class="font-extrabold text-gray-900 text-sm tracking-tight mb-1">${this._escapeHtml(child.name)}</h4>

            <div class="mt-3 pt-2.5 border-t border-gray-100 flex items-center justify-between text-[11px] text-gray-600">
              <span class="flex items-center space-x-1" title="Input BoM items">
                <span>📥</span><span><strong>${bomCount}</strong> Inputs</span>
              </span>
              <span class="flex items-center space-x-1" title="Output products">
                <span>📦</span><span><strong>${outCount}</strong> Outputs</span>
              </span>
              <span class="flex items-center space-x-1" title="Property tracking specifications">
                <span>🏷️</span><span><strong>${propsCount}</strong> Specs</span>
              </span>
            </div>

            ${widgetPills.length > 0 ? `
              <div class="mt-2.5 flex flex-wrap gap-1 items-center">
                <span class="text-[9px] text-gray-400 font-bold uppercase">Widgets:</span>
                ${widgetPills.join('')}
              </div>
            ` : ''}
          </div>

          <div class="pt-2 border-t border-gray-100">
            <a href="stage.html?stage=${encodeURIComponent(child.stage_key)}&pu=${encodeURIComponent(this.currentPU.id)}"
               class="w-full py-2 px-3 bg-gradient-to-r from-sky-100 to-indigo-100 hover:from-sky-200 hover:to-indigo-200 text-indigo-900 border border-indigo-200/90 rounded-lg text-xs font-bold text-center block shadow-2xs transition-all">
              ${this.isAdmin() ? '📊 View Workstation Status →' : 'Launch Workstation Console →'}
            </a>
          </div>
        </div>
      `;
    }).join('');
  },

  /* =================================================================== */
  /* OPERATIONAL WIDGETS DECK (Auto Tag Gen, Scanner, Label Printer)     */
  /* =================================================================== */
  initWidgetsDeck: function() {
    if (!this.canWorkInCurrentStage()) {
      const widgetsSection = document.getElementById('section-operational-widgets-deck');
      if (widgetsSection) widgetsSection.classList.add('hidden');
      return;
    }
    const st = this.currentStage;
    if (!st) return;

    const widgets = st.enabled_widgets || {};

    // Auto Tag Generator Card (shown strictly when explicitly enabled)
    const autotagCard = document.getElementById('widget-card-autotag');
    if (autotagCard) {
      if (widgets.auto_tag_generator && widgets.auto_tag_generator.enabled === true) {
        autotagCard.classList.remove('hidden');
      } else {
        autotagCard.classList.add('hidden');
      }
    }

    // Tag Scanner Card (shown strictly when explicitly enabled)
    const scannerCard = document.getElementById('widget-card-scanner');
    if (scannerCard) {
      if (widgets.tag_scanner && widgets.tag_scanner.enabled === true) {
        scannerCard.classList.remove('hidden');
      } else {
        scannerCard.classList.add('hidden');
      }
    }

    // Tag Printer Card (shown strictly when explicitly enabled)
    const printerCard = document.getElementById('widget-card-printer');
    if (printerCard) {
      if (widgets.tag_printer && widgets.tag_printer.enabled === true) {
        printerCard.classList.remove('hidden');
      } else {
        printerCard.classList.add('hidden');
      }
    }

    // Workstation Instructions PDF Card (shown strictly when enabled by admin)
    const instrCard = document.getElementById('widget-card-instructions');
    const instrCfg = widgets.instructions_pdf || {};
    const instrEnabled = instrCfg.enabled === true;
    if (instrCard) {
      if (instrEnabled) {
        instrCard.classList.remove('hidden');
        const titleEl = document.getElementById('widget-instructions-card-title');
        const metaEl = document.getElementById('widget-instructions-card-meta');
        const openBtn = document.getElementById('btn-open-stage-instructions');
        if (titleEl) titleEl.textContent = instrCfg.title || 'Workstation Instructions';

        const hasPdf = Boolean(instrCfg.has_pdf && instrCfg.filename);
        if (metaEl) {
          if (hasPdf) {
            const bytes = Number(instrCfg.size_bytes) || 0;
            const sizeTxt = bytes >= 1024 * 1024
              ? `${(bytes / (1024 * 1024)).toFixed(2)} MB`
              : `${Math.max(1, Math.round(bytes / 1024))} KB`;
            metaEl.innerHTML = `
              <div class="font-bold text-sky-950 truncate" title="${this._escapeHtml(instrCfg.filename)}">📄 ${this._escapeHtml(instrCfg.filename)}</div>
              <div class="text-[10px] text-sky-700 font-mono mt-0.5">${sizeTxt} · Ready to view as slides</div>
            `;
          } else {
            metaEl.innerHTML = `<span class="text-amber-700 font-medium">No PDF uploaded by administrator yet.</span>`;
          }
        }
        if (openBtn) {
          if (hasPdf && this.currentPU && st.stage_key) {
            openBtn.href = `instructions.html?pu=${encodeURIComponent(this.currentPU.id)}&stage=${encodeURIComponent(st.stage_key)}`;
            openBtn.classList.remove('opacity-50', 'pointer-events-none');
            openBtn.setAttribute('aria-disabled', 'false');
          } else {
            openBtn.href = '#';
            openBtn.classList.add('opacity-50', 'pointer-events-none');
            openBtn.setAttribute('aria-disabled', 'true');
          }
        }
      } else {
        instrCard.classList.add('hidden');
      }
    }

    // Hide the widgets deck entirely if all widgets are disabled
    const visibleWidgets = [autotagCard, scannerCard, printerCard, instrCard]
      .filter(el => el && !el.classList.contains('hidden')).length;
    const widgetsSection = document.getElementById('section-operational-widgets-deck');
    if (widgetsSection) {
      widgetsSection.classList.toggle('hidden', visibleWidgets === 0);
    }

    // Generate initial unique tag & update sticker preview
    this.generateNextUniqueTag();
  },

  generateNextUniqueTag: function() {
    const st = this.currentStage || {};
    const widgets = st.enabled_widgets || {};
    const cfg = widgets.auto_tag_generator || {};

    const prefix = (cfg.prefix !== undefined && cfg.prefix !== null && cfg.prefix !== '') 
      ? cfg.prefix 
      : ((st.stage_key ? st.stage_key + '-' : 'SN-'));
    const digits = parseInt(cfg.digits, 10) || 5;
    const includeDate = cfg.include_date !== false;

    const now = new Date();
    const datePart = includeDate ? `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, '0')}${String(now.getDate()).padStart(2, '0')}-` : '';
    const randomSeq = Math.floor(Math.random() * Math.pow(10, digits)).toString().padStart(digits, '0');
    
    const cleanPrefix = prefix.endsWith('-') ? prefix : `${prefix}-`;
    const uniqueTag = `${cleanPrefix}${datePart}${randomSeq}`;

    // Update autotag display
    const displayEl = document.getElementById('widget-autotag-display');
    if (displayEl) {
      displayEl.textContent = uniqueTag;
    }

    // Auto-populate any empty internal_component_id input with the widget-prefixed unique tag
    const icidInput = document.querySelector('input[data-field-name="internal_component_id"], #addprod-field-internal_component_id');
    if (icidInput && !icidInput.value) {
      icidInput.value = uniqueTag;
    }

    // Update printer preview
    const printSn = document.getElementById('widget-print-preview-sn');
    if (printSn) {
      printSn.textContent = uniqueTag;
    }

    const printCode = document.getElementById('widget-print-preview-code');
    if (printCode) {
      const code = st.output_product_code || (st.output_items && st.output_items[0] && st.output_items[0].item_code) || `PROD-${st.stage_key || 'UNIT'}`;
      printCode.textContent = code;
    }

    const printDate = document.getElementById('widget-print-preview-date');
    if (printDate) {
      printDate.textContent = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
    }

    // Render QR Code SVG
    this.renderLiveQrSvg(uniqueTag);

    return uniqueTag;
  },

  copyGeneratedTag: function() {
    const displayEl = document.getElementById('widget-autotag-display');
    const tag = displayEl ? displayEl.textContent.trim() : '';
    if (!tag || tag === '--') {
      showToast('No tag generated yet.', 'info');
      return;
    }

    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(tag).then(() => {
        showToast(`Copied tag: ${tag}`, 'success');
      }).catch(() => {
        this.fallbackCopyText(tag);
      });
    } else {
      this.fallbackCopyText(tag);
    }
  },

  fallbackCopyText: function(text) {
    const textArea = document.createElement('textarea');
    textArea.value = text;
    textArea.style.position = 'fixed';
    textArea.style.left = '-9999px';
    document.body.appendChild(textArea);
    textArea.focus();
    textArea.select();
    try {
      document.execCommand('copy');
      showToast(`Copied tag: ${text}`, 'success');
    } catch (err) {
      showToast('Could not copy tag automatically.', 'error');
    }
    document.body.removeChild(textArea);
  },

  useGeneratedTagInProduct: function() {
    const displayEl = document.getElementById('widget-autotag-display');
    let tag = displayEl ? displayEl.textContent.trim() : '';
    if (!tag || tag === '--') {
      tag = this.generateNextUniqueTag();
    }

    this.pendingGeneratedTag = tag;
    this.openAddProductModal();

    const serialInput = document.getElementById('newprod-serial');
    if (serialInput) {
      serialInput.value = tag;
    }

    showToast(`Generated tag "${tag}" queued for new product — select an input component to apply.`, 'success');
  },

  handleScannerInput: function(val) {
    const inputStr = (val || '').trim();
    const resultEl = document.getElementById('widget-scanner-result');
    if (!resultEl) return;

    if (!inputStr) {
      resultEl.className = 'mt-2 text-[11px] p-2 rounded-lg border bg-slate-50 text-gray-500';
      resultEl.innerHTML = 'Ready for scanner input. Scan component barcode or enter serial number.';
      return;
    }

    const lowerVal = inputStr.toLowerCase();

    // 1. Check live upstream source_stages inputs (availableInputItems)
    const availInputs = Array.isArray(this.availableInputItems) ? this.availableInputItems : [];
    const matchedUpstream = availInputs.find(it =>
      (it.serial_number && String(it.serial_number).toLowerCase() === lowerVal) ||
      (it.internal_component_id && String(it.internal_component_id).toLowerCase() === lowerVal) ||
      (it.item_code && String(it.item_code).toLowerCase() === lowerVal) ||
      (it.id && String(it.id).toLowerCase() === lowerVal)
    );

    if (matchedUpstream) {
      const srcLabel = matchedUpstream.source_type === 'PREVIOUS_STAGE'
        ? `From ${matchedUpstream.stage_name || matchedUpstream.stage_key}`
        : 'Master BoM Component';
      const snText = matchedUpstream.serial_number ? `SN: ${matchedUpstream.serial_number} | ` : '';
      const qtyText = matchedUpstream.quantity ? `Qty: ${matchedUpstream.quantity}` : '';
      const statusText = matchedUpstream.status ? `Status: ${matchedUpstream.status}` : 'Ready';
      resultEl.className = 'mt-2 text-[11px] p-2.5 rounded-lg border border-emerald-300 bg-emerald-50 text-emerald-900';
      resultEl.innerHTML = `
        <div class="flex items-center space-x-1.5 font-bold mb-0.5">
          <span>✅</span><span>Upstream Source Input Verified:</span>
        </div>
        <div>
          <strong>${this._escapeHtml(matchedUpstream.name || matchedUpstream.item_code)}</strong> (${this._escapeHtml(matchedUpstream.item_code || 'N/A')})
          <span class="block text-[10px] text-emerald-700 mt-0.5">${this._escapeHtml(srcLabel)} | ${this._escapeHtml(snText)}${this._escapeHtml(statusText)}${qtyText ? ' | ' + this._escapeHtml(qtyText) : ''}</span>
        </div>
      `;
      const printCode = document.getElementById('widget-print-preview-code');
      if (printCode) printCode.textContent = matchedUpstream.item_code || 'INPUT-ITEM';
      const printSn = document.getElementById('widget-print-preview-sn');
      if (printSn) printSn.textContent = matchedUpstream.serial_number || inputStr;
      this.renderLiveQrSvg(matchedUpstream.serial_number || inputStr);
      return;
    }

    // 2. Check BoM inputs configured on current stage
    const bomInputs = (this.currentStage && Array.isArray(this.currentStage.bom_inputs)) ? this.currentStage.bom_inputs : [];
    const matchedBom = bomInputs.find(b => 
      (b.component_id && b.component_id.toLowerCase() === lowerVal) ||
      (b.part_number && b.part_number.toLowerCase() === lowerVal) ||
      (b.name && b.name.toLowerCase().includes(lowerVal))
    );

    if (matchedBom) {
      resultEl.className = 'mt-2 text-[11px] p-2.5 rounded-lg border border-emerald-300 bg-emerald-50 text-emerald-900';
      resultEl.innerHTML = `
        <div class="flex items-center space-x-1.5 font-bold mb-0.5">
          <span>✅</span><span>BoM Component Verified:</span>
        </div>
        <div>
          <strong>${this._escapeHtml(matchedBom.name)}</strong> (${this._escapeHtml(matchedBom.component_id || matchedBom.part_number || 'N/A')})
          <span class="block text-[10px] text-emerald-700 mt-0.5">Required Quantity: ${this._escapeHtml(matchedBom.quantity_required || 1)} | Unit: ${matchedBom.is_subassembly ? 'Yes' : 'No'}</span>
        </div>
      `;
      const printCode = document.getElementById('widget-print-preview-code');
      if (printCode) printCode.textContent = matchedBom.component_id || matchedBom.part_number || 'BOM-ITEM';
      const printSn = document.getElementById('widget-print-preview-sn');
      if (printSn) printSn.textContent = inputStr;
      this.renderLiveQrSvg(inputStr);
      return;
    }

    // 3. Check finished products in current stage
    const prods = this.finishedProducts || [];
    const matchedProd = prods.find(p => 
      (p.serial_number && p.serial_number.toLowerCase() === lowerVal) ||
      (p.product_code && p.product_code.toLowerCase() === lowerVal) ||
      (p.id && String(p.id) === lowerVal)
    );

    if (matchedProd) {
      resultEl.className = 'mt-2 text-[11px] p-2.5 rounded-lg border border-indigo-300 bg-indigo-50 text-indigo-900';
      resultEl.innerHTML = `
        <div class="flex items-center space-x-1.5 font-bold mb-0.5">
          <span>📦</span><span>Stage Product Match:</span>
        </div>
        <div>
          <strong>${this._escapeHtml(matchedProd.product_name)}</strong> (${this._escapeHtml(matchedProd.product_code)})
          <span class="block text-[10px] text-indigo-700 mt-0.5">SN: ${this._escapeHtml(matchedProd.serial_number)} | Status: ${this._escapeHtml(matchedProd.status || 'AVAILABLE')}</span>
        </div>
      `;
      const printCode = document.getElementById('widget-print-preview-code');
      if (printCode) printCode.textContent = matchedProd.product_code;
      const printSn = document.getElementById('widget-print-preview-sn');
      if (printSn) printSn.textContent = matchedProd.serial_number;
      this.renderLiveQrSvg(matchedProd.serial_number);
      return;
    }

    // 4. Check procured inventory components
    const procured = this.procuredComponents || [];
    const matchedProc = procured.find(c => 
      (c.lot_number && c.lot_number.toLowerCase() === lowerVal) ||
      (c.item_code && c.item_code.toLowerCase() === lowerVal) ||
      (c.item_name && c.item_name.toLowerCase().includes(lowerVal))
    );

    if (matchedProc) {
      resultEl.className = 'mt-2 text-[11px] p-2.5 rounded-lg border border-teal-300 bg-teal-50 text-teal-900';
      resultEl.innerHTML = `
        <div class="flex items-center space-x-1.5 font-bold mb-0.5">
          <span>📥</span><span>Procured Inventory Match:</span>
        </div>
        <div>
          <strong>${this._escapeHtml(matchedProc.item_name)}</strong> (${this._escapeHtml(matchedProc.item_code || 'N/A')})
          <span class="block text-[10px] text-teal-700 mt-0.5">Lot: ${this._escapeHtml(matchedProc.lot_number || 'N/A')} | Qty: ${this._escapeHtml(matchedProc.received_quantity || matchedProc.quantity || 1)}</span>
        </div>
      `;
      return;
    }

    // 5. No exact match
    resultEl.className = 'mt-2 text-[11px] p-2 rounded-lg border border-amber-300 bg-amber-50 text-amber-900';
    resultEl.innerHTML = `
      <div class="flex items-center space-x-1 font-semibold">
        <span>⚠️</span><span>Scanned: "<strong>${this._escapeHtml(inputStr)}</strong>"</span>
      </div>
      <span class="block text-[10px] text-amber-800 mt-0.5">No direct BoM or Inventory match. Tag can be assigned as a new product serial.</span>
    `;
    this.renderLiveQrSvg(inputStr);
  },

  clearScannerInput: function() {
    const input = document.getElementById('widget-scanner-input');
    if (input) {
      input.value = '';
      input.focus();
    }
    this.handleScannerInput('');
  },

  renderLiveQrSvg: function(text) {
    const container = document.getElementById('widget-print-qr-svg');
    if (!container) return;

    const data = String(text || 'MASAR');
    let hash = 0;
    for (let i = 0; i < data.length; i++) {
      hash = ((hash << 5) - hash) + data.charCodeAt(i);
      hash |= 0;
    }

    const size = 21;
    const matrix = Array.from({ length: size }, () => Array(size).fill(false));

    // Finder patterns helper (7x7 at ox, oy)
    const drawFinder = (ox, oy) => {
      for (let r = 0; r < 7; r++) {
        for (let c = 0; c < 7; c++) {
          const isBorder = (r === 0 || r === 6 || c === 0 || c === 6);
          const isCenter = (r >= 2 && r <= 4 && c >= 2 && c <= 4);
          matrix[oy + r][ox + c] = (isBorder || isCenter);
        }
      }
    };

    drawFinder(0, 0);
    drawFinder(size - 7, 0);
    drawFinder(0, size - 7);

    // Timing patterns
    for (let i = 8; i < size - 8; i++) {
      matrix[6][i] = (i % 2 === 0);
      matrix[i][6] = (i % 2 === 0);
    }

    // Function to check if (r, c) is inside finder pattern areas
    const inFinderArea = (r, c) => {
      if (r <= 7 && c <= 7) return true;
      if (r <= 7 && c >= size - 8) return true;
      if (r >= size - 8 && c <= 7) return true;
      return false;
    };

    let h = Math.abs(hash) || 12345;
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (inFinderArea(r, c) || (r === 6) || (c === 6)) {
          continue;
        }
        const bit = ((h ^ (r * 33 + c * 47)) * 1103515245 + 12345) & 0x7FFFFFFF;
        matrix[r][c] = (bit % 100) < 48;
      }
    }

    let rects = '';
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (matrix[r][c]) {
          rects += `<rect x="${c}" y="${r}" width="1.02" height="1.02" fill="#0f172a" />`;
        }
      }
    }

    container.innerHTML = `
      <svg viewBox="0 0 ${size} ${size}" class="w-full h-full" shape-rendering="crispEdges">
        <rect width="${size}" height="${size}" fill="#ffffff" />
        ${rects}
      </svg>
    `;
  },

  printTagSticker: function() {
    const codeEl = document.getElementById('widget-print-preview-code');
    const snEl = document.getElementById('widget-print-preview-sn');
    const dateEl = document.getElementById('widget-print-preview-date');
    const qrContainer = document.getElementById('widget-print-qr-svg');

    const code = codeEl ? codeEl.textContent.trim() : 'PROD';
    const sn = snEl ? snEl.textContent.trim() : 'SN-0000';
    const dateStr = dateEl ? dateEl.textContent.trim() : new Date().toISOString().slice(0, 10);
    const stageName = this.currentStage ? this.currentStage.name : 'Manufacturing Unit';
    const qrSvg = qrContainer ? qrContainer.innerHTML : '';

    const printWin = window.open('', '_blank', 'width=480,height=320');
    if (printWin) {
      printWin.document.write(`
        <!DOCTYPE html>
        <html>
        <head>
          <meta charset="utf-8">
          <title>Sticker Tag - ${sn}</title>
          <style>
            @page {
              size: 50mm 30mm;
              margin: 0;
            }
            body {
              margin: 0;
              padding: 2mm;
              font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace;
              background: #fff;
              color: #000;
              -webkit-print-color-adjust: exact;
              print-color-adjust: exact;
            }
            .label-card {
              width: 46mm;
              height: 26mm;
              box-sizing: border-box;
              border: 1px solid #111;
              border-radius: 2mm;
              padding: 1.5mm;
              display: flex;
              align-items: center;
              justify-content: space-between;
              overflow: hidden;
            }
            .qr-col {
              width: 19mm;
              height: 19mm;
              flex-shrink: 0;
              display: flex;
              align-items: center;
              justify-content: center;
            }
            .qr-col svg {
              width: 100%;
              height: 100%;
            }
            .meta-col {
              flex: 1;
              min-width: 0;
              margin-left: 2mm;
              display: flex;
              flex-direction: column;
              justify-content: center;
              line-height: 1.15;
            }
            .item-code {
              font-size: 8pt;
              font-weight: 900;
              white-space: nowrap;
              overflow: hidden;
              text-overflow: ellipsis;
            }
            .serial-no {
              font-size: 7pt;
              font-weight: 700;
              word-break: break-all;
              margin-top: 0.5mm;
            }
            .unit-info {
              font-size: 5.5pt;
              color: #444;
              margin-top: 0.5mm;
              white-space: nowrap;
              overflow: hidden;
              text-overflow: ellipsis;
            }
            .qa-badge {
              display: inline-block;
              background: #000;
              color: #fff;
              font-size: 5.5pt;
              font-weight: 900;
              padding: 0.5mm 1.5mm;
              border-radius: 0.5mm;
              margin-top: 1mm;
              align-self: flex-start;
              letter-spacing: 0.5px;
            }
          </style>
        </head>
        <body onload="window.focus(); window.print(); window.close();">
          <div class="label-card">
            <div class="qr-col">
              ${qrSvg}
            </div>
            <div class="meta-col">
              <div class="item-code">${code}</div>
              <div class="serial-no">${sn}</div>
              <div class="unit-info">${stageName}</div>
              <div class="unit-info">${dateStr}</div>
              <div class="qa-badge">QA PASSED</div>
            </div>
          </div>
        </body>
        </html>
      `);
      printWin.document.close();
      showToast(`Triggered thermal sticker print for ${sn}`, 'success');
    } else {
      window.print();
    }
  },

  quickPrintLastProduct: function() {
    if (this.finishedProducts && this.finishedProducts.length > 0) {
      const last = this.finishedProducts[0];
      const printCode = document.getElementById('widget-print-preview-code');
      const printSn = document.getElementById('widget-print-preview-sn');
      if (printCode) printCode.textContent = last.product_code;
      if (printSn) printSn.textContent = last.serial_number;
      this.renderLiveQrSvg(last.serial_number);
      this.printTagSticker();
    } else {
      showToast('No finished products recorded yet. Printing active sticker tag.', 'info');
      this.printTagSticker();
    }
  },

  showAlert: function(msg, type) {
    const el = document.getElementById('stage-alert');
    if (!el) return;
    el.textContent = msg;
    el.classList.remove('hidden', 'bg-rose-50', 'text-rose-800', 'border-rose-200', 'bg-emerald-50', 'text-emerald-800', 'border-emerald-200');
    if (type === 'error') {
      el.classList.add('bg-rose-50', 'text-rose-800', 'border-rose-200');
    } else {
      el.classList.add('bg-emerald-50', 'text-emerald-800', 'border-emerald-200');
    }
  }
};

/* =================================================================== */
/* RECEIVE WORKSPACE CONTROLLER (PO Tracking, Receipt & Faulty Lots)   */
/* =================================================================== */
const ReceiveWorkspace = {
  currentPU: null,
  currentStage: null,
  activeTab: 'pos', // 'pos', 'items', 'faulty', 'catalog'

  orders: [],
  receivedProducts: [],
  faultyProducts: [],
  catalogItems: [],
  suppliers: [],

  // New PO State
  newOrderBasket: [],
  selectedCatalogItem: null,
  currentPOForReceipt: null,

  init: async function(pu, stage) {
    this.currentPU = pu;
    this.currentStage = stage;

    const wsEl = document.getElementById('section-receive-workspace');
    const regEl = document.getElementById('section-stage-products-registry');
    const filterEl = document.getElementById('stage-inspection-filter-bar');
    const faultyEl = document.getElementById('section-faulty-quarantine');
    const userSec = document.getElementById('section-user-view');

    if (wsEl) wsEl.classList.remove('hidden');
    if (regEl) regEl.classList.add('hidden');
    if (filterEl) filterEl.classList.add('hidden');
    if (faultyEl) faultyEl.classList.add('hidden');
    if (userSec) userSec.classList.add('hidden');

    this.bindEvents();
    await this.refreshAll();
  },

  bindEvents: function() {
    // General Receive Workspace event listeners
  },

  refreshAll: async function() {
    try {
      await Promise.all([
        this.loadPurchaseOrders(),
        this.loadReceivedAndFaultyItems(),
        this.loadCatalogItems(),
        this.loadSuppliers()
      ]);
      this.updateCounters();
    } catch (err) {
      console.error('Error refreshing receive workspace:', err);
    }
  },

  updateCounters: function() {
    const elPos = document.getElementById('receive-stat-pos-count');
    const elRec = document.getElementById('receive-stat-received-count');
    const elFlt = document.getElementById('receive-stat-faulty-count');
    const tabPos = document.getElementById('tab-badge-receive-pos');
    const tabRec = document.getElementById('tab-badge-receive-items');
    const tabFlt = document.getElementById('tab-badge-receive-faulty');
    const tabCat = document.getElementById('tab-badge-receive-catalog');
    const fltBadge = document.getElementById('faulty-quarantine-count-badge');

    if (elPos) elPos.textContent = this.orders.length;
    if (tabPos) tabPos.textContent = this.orders.length;
    if (elRec) elRec.textContent = this.receivedProducts.length;
    if (tabRec) tabRec.textContent = this.receivedProducts.length;
    if (elFlt) elFlt.textContent = this.faultyProducts.length;
    if (tabFlt) tabFlt.textContent = this.faultyProducts.length;
    if (fltBadge) fltBadge.textContent = `${this.faultyProducts.length} Isolated`;
    if (tabCat) tabCat.textContent = this.catalogItems.length;
  },

  switchTab: function(tab) {
    this.activeTab = tab;
    const tabs = ['pos', 'items', 'faulty', 'catalog'];
    tabs.forEach(t => {
      const btn = document.getElementById(`tab-btn-receive-${t}`);
      const pane = document.getElementById(`pane-receive-${t}`);
      if (t === tab) {
        if (btn) {
          btn.classList.add('active');
          btn.classList.remove('text-gray-500');
        }
        if (pane) pane.classList.remove('hidden');
      } else {
        if (btn) {
          btn.classList.remove('active');
          btn.classList.add('text-gray-500');
        }
        if (pane) pane.classList.add('hidden');
      }
    });
  },

  // 1. PURCHASE ORDERS
  loadPurchaseOrders: async function() {
    try {
      const res = await ProcurementAPI.listOrders(this.currentPU ? this.currentPU.id : null);
      this.orders = (res && res.data) || [];
      this.renderPurchaseOrdersTable(this.orders);
    } catch (err) {
      console.error('Failed to load purchase orders:', err);
    }
  },

  renderPurchaseOrdersTable: function(ordersList) {
    const tbody = document.getElementById('receive-pos-tbody');
    if (!tbody) return;

    if (!ordersList || ordersList.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="7" class="py-10 text-center text-gray-400">
            <div class="text-3xl mb-2">📋</div>
            <p class="font-bold text-gray-600">No Purchase Orders Tracked</p>
            <p class="text-xs text-gray-400 mt-1">Click "Create Order" above to place your first vendor purchase order.</p>
            <button onclick="ReceiveWorkspace.openCreateOrderModal()" class="mt-3 px-3.5 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-xs inline-flex items-center space-x-1 transition-all">
              <span>➕</span><span>Create Order</span>
            </button>
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = ordersList.map(po => {
      const totalOrd = po.total_ordered_qty || 0;
      const totalRec = po.total_received_qty || 0;
      const pct = Math.min(100, Math.round(po.fulfillment_percentage || 0));

      let statusBadge = '';
      const s = (po.status || 'Opened').trim();
      if (s === 'Opened' || s === 'OPENED' || s === 'Open') {
        statusBadge = '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800 border border-amber-200">🟡 Opened</span>';
      } else if (s === 'Submitted' || s === 'SUBMITTED') {
        statusBadge = '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-blue-100 text-blue-800 border border-blue-200">🔵 Submitted</span>';
      } else if (s === 'Partially Received' || s === 'PARTIALLY_RECEIVED') {
        statusBadge = '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-100 text-purple-800 border border-purple-200">🟣 Partially Received</span>';
      } else if (s === 'Received' || s === 'RECEIVED' || s === 'FULFILLED' || s === 'COMPLETED') {
        statusBadge = '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">🟢 Received</span>';
      } else if (s === 'Closed' || s === 'CLOSED') {
        statusBadge = '<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-gray-100 text-gray-700 border border-gray-300">⚪ Closed</span>';
      } else {
        statusBadge = `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-gray-100 text-gray-800 border border-gray-200">${s}</span>`;
      }

      const itemsSummary = (po.items && po.items.length > 0)
        ? po.items.map(it => `<span class="inline-block px-1.5 py-0.5 mr-1 mb-1 bg-gray-100 border border-gray-200 rounded font-mono text-[10px] text-gray-700">${it.quantity}x ${it.name || it.item_code}</span>`).join('')
        : '<span class="text-gray-400 italic">No items listed</span>';

      const progressColor = pct >= 100 ? 'bg-emerald-500' : (pct > 0 ? 'bg-indigo-600' : 'bg-gray-300');

      let actionButtons = '';
      if (s === 'Opened' || s === 'OPENED' || s === 'Open') {
        const hasItems = po.items && po.items.length > 0;
        actionButtons = `
          <button onclick="ReceiveWorkspace.submitOrder('${po.id}')"
                  class="px-3 py-1.5 ${hasItems ? 'bg-blue-50 hover:bg-blue-100 text-blue-700 border border-blue-300 cursor-pointer' : 'bg-gray-100 text-gray-400 border border-gray-200 cursor-not-allowed'} rounded-lg text-xs font-bold shadow-xs transition-all inline-flex items-center space-x-1"
                  ${hasItems ? '' : 'disabled title="Add items from catalog before submitting"'}>
            <span>📤</span><span>Submit Order</span>
          </button>
        `;
      } else if (s === 'Submitted' || s === 'SUBMITTED' || s === 'Partially Received' || s === 'PARTIALLY_RECEIVED' || s === 'ORDERED' || s === 'APPROVED') {
        actionButtons = `
          <button onclick="ReceiveWorkspace.openReceiveModal('${po.id || po.po_number}')"
                  class="px-3 py-1.5 bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border border-emerald-300 rounded-lg text-xs font-bold shadow-xs transition-all inline-flex items-center space-x-1">
            <span>📥</span><span>Received</span>
          </button>
        `;
      } else if (s === 'Received' || s === 'RECEIVED' || s === 'FULFILLED' || s === 'COMPLETED') {
        actionButtons = `
          <button onclick="ReceiveWorkspace.closeOrder('${po.id}')"
                  class="px-3 py-1.5 bg-gray-100 hover:bg-gray-200 text-gray-700 border border-gray-300 rounded-lg text-xs font-bold shadow-xs transition-all inline-flex items-center space-x-1">
            <span>🔒</span><span>Close</span>
          </button>
        `;
      } else if (s === 'Closed' || s === 'CLOSED') {
        actionButtons = `<span class="text-xs text-gray-400 font-semibold italic">✓ Closed</span>`;
      } else {
        actionButtons = `
          <button onclick="ReceiveWorkspace.openReceiveModal('${po.id || po.po_number}')"
                  class="px-3 py-1.5 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-300 rounded-lg text-xs font-bold shadow-xs transition-all inline-flex items-center space-x-1">
            <span>📥</span><span>Received</span>
          </button>
        `;
      }

      return `
        <tr class="hover:bg-slate-50/80 transition-colors">
          <td class="py-3 px-4 font-mono font-bold text-indigo-700 whitespace-nowrap">
            <span class="inline-flex items-center px-2 py-0.5 rounded bg-indigo-50 border border-indigo-200">
              ${po.po_number}
            </span>
          </td>
          <td class="py-3 px-4 font-semibold text-gray-900">${po.supplier_name}</td>
          <td class="py-3 px-4 text-gray-500 font-mono text-[11px] whitespace-nowrap">
            ${po.issued_date ? new Date(po.issued_date).toLocaleDateString() : '--'}
          </td>
          <td class="py-3 px-4 max-w-xs">${itemsSummary}</td>
          <td class="py-3 px-4">
            <div class="space-y-1">
              <div class="flex items-center justify-between text-[11px] font-mono">
                <span class="text-gray-600 font-semibold">${totalRec} / ${totalOrd}</span>
                <span class="font-bold text-gray-800">${pct}%</span>
              </div>
              <div class="w-full bg-gray-200 rounded-full h-2 overflow-hidden shadow-inner">
                <div class="${progressColor} h-2 rounded-full transition-all duration-300" style="width: ${pct}%"></div>
              </div>
            </div>
          </td>
          <td class="py-3 px-4 text-center whitespace-nowrap">${statusBadge}</td>
          <td class="py-3 px-4 text-right whitespace-nowrap">
            ${actionButtons}
          </td>
        </tr>
      `;
    }).join('');
  },

  filterPOs: function() {
    const searchVal = (document.getElementById('receive-po-search')?.value || '').toLowerCase().trim();
    const statusVal = document.getElementById('receive-po-status-filter')?.value || 'ALL';

    const filtered = this.orders.filter(po => {
      const matchSearch = !searchVal || 
        po.po_number.toLowerCase().includes(searchVal) ||
        po.supplier_name.toLowerCase().includes(searchVal) ||
        (po.items && po.items.some(it => (it.name || '').toLowerCase().includes(searchVal) || (it.item_code || '').toLowerCase().includes(searchVal)));

      const s = po.status || '';
      const matchStatus = statusVal === 'ALL' ||
        s === statusVal ||
        (statusVal === 'Received' && (s === 'RECEIVED' || s === 'FULFILLED' || s === 'COMPLETED')) ||
        (statusVal === 'Partially Received' && s === 'PARTIALLY_RECEIVED') ||
        (statusVal === 'Opened' && (s === 'OPENED' || s === 'Open')) ||
        (statusVal === 'Submitted' && s === 'SUBMITTED') ||
        (statusVal === 'Closed' && s === 'CLOSED');

      return matchSearch && matchStatus;
    });

    this.renderPurchaseOrdersTable(filtered);
  },

  // 2. RECEIVED & FAULTY ITEMS
  loadReceivedAndFaultyItems: async function() {
    if (!this.currentPU) return;
    try {
      const res = await AuthAPI.listFinishedProducts(this.currentPU.id, 'RECEIVE');
      const products = (res && res.products) || [];

      this.receivedProducts = products.filter(p => p.inspection_status !== 'FAULTY');
      this.faultyProducts = products.filter(p => p.inspection_status === 'FAULTY');

      this.renderReceivedItemsTable(this.receivedProducts);
      this.renderFaultyItemsTable(this.faultyProducts);
    } catch (err) {
      console.error('Failed to load finished products for RECEIVE:', err);
    }
  },

  renderReceivedItemsTable: function(itemsList) {
    const tbody = document.getElementById('receive-items-tbody');
    if (!tbody) return;

    if (!itemsList || itemsList.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="9" class="py-10 text-center text-gray-400">
            <div class="text-3xl mb-2">📦</div>
            <p class="font-bold text-gray-600">No Received Lots Logged</p>
            <p class="text-xs text-gray-400 mt-1">When items are received against purchase orders or material intake, they will appear here.</p>
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = itemsList.map(item => {
      const imm = item.immutable_fields || {};
      const poNum = imm.po_number || '--';
      const qty = imm.quantity || 1;
      const unit = imm.unit || 'pcs';
      const supplier = imm.supplier || 'External Supplier';
      const dateStr = item.created_at ? new Date(item.created_at).toLocaleString() : '--';

      return `
        <tr class="hover:bg-emerald-50/40 transition-colors">
          <td class="py-3 px-4 font-mono font-bold text-emerald-800 whitespace-nowrap">
            <button type="button" onclick="StagePage.openComponentTraceabilityModal('${item.id || item.serial_number}')"
                    class="inline-flex items-center px-2 py-0.5 rounded bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 text-emerald-800 transition-colors cursor-pointer text-left"
                    title="Click to view full component traceability lifecycle">
              🏷️ ${item.serial_number}
            </button>
          </td>
          <td class="py-3 px-4">
            <div class="font-bold text-gray-900">${item.product_name}</div>
            <div class="font-mono text-[10px] text-gray-400">${item.product_code}</div>
          </td>
          <td class="py-3 px-4 font-mono text-indigo-700 font-semibold whitespace-nowrap">
            ${poNum !== '--' ? `<span class="px-1.5 py-0.5 rounded bg-indigo-50 border border-indigo-200">${poNum}</span>` : '--'}
          </td>
          <td class="py-3 px-4 font-mono font-bold text-gray-800 whitespace-nowrap">
            ${qty} ${unit}
          </td>
          <td class="py-3 px-4 text-gray-700 font-medium">${supplier}</td>
          <td class="py-3 px-4 text-gray-500 font-mono text-[11px] whitespace-nowrap">${dateStr}</td>
          <td class="py-3 px-4 text-gray-600 whitespace-nowrap">${item.created_by || 'Operator'}</td>
          <td class="py-3 px-4 text-center whitespace-nowrap">
            <span class="px-2.5 py-1 rounded-full text-[10px] font-bold bg-blue-100 text-blue-900 border border-blue-200">
              📥 Ready for Inspect
            </span>
          </td>
          <td class="py-3 px-4 text-right whitespace-nowrap">
            <button onclick="StagePage.openComponentTraceabilityModal('${item.id || item.serial_number}')"
                    class="px-2.5 py-1 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 rounded font-bold text-xs inline-flex items-center space-x-1 transition-all">
              <span>🔍</span><span>Trace</span>
            </button>
          </td>
        </tr>
      `;
    }).join('');
  },

  filterReceivedItems: function() {
    const q = (document.getElementById('receive-items-search')?.value || '').toLowerCase().trim();
    const filtered = this.receivedProducts.filter(item => {
      const imm = item.immutable_fields || {};
      return !q ||
        item.serial_number.toLowerCase().includes(q) ||
        item.product_name.toLowerCase().includes(q) ||
        item.product_code.toLowerCase().includes(q) ||
        (imm.po_number || '').toLowerCase().includes(q);
    });
    this.renderReceivedItemsTable(filtered);
  },

  renderFaultyItemsTable: function(itemsList) {
    const tbody = document.getElementById('receive-faulty-tbody');
    if (!tbody) return;

    if (!itemsList || itemsList.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="8" class="py-10 text-center text-gray-400">
            <div class="text-3xl mb-2">✅</div>
            <p class="font-bold text-gray-600">No Faulty or Damaged Items</p>
            <p class="text-xs text-gray-400 mt-1">Zero intake rejections currently quarantined. Incoming intake is nominal.</p>
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = itemsList.map(item => {
      const imm = item.immutable_fields || {};
      const poNum = imm.po_number || '--';
      const qty = imm.quantity || 1;
      const unit = imm.unit || 'pcs';
      const defect = item.defect_reason || imm.defect_reason || 'Damage upon delivery';
      const loc = imm.quarantine_location || 'Quarantine Bay 1';
      const dateStr = item.created_at ? new Date(item.created_at).toLocaleString() : '--';

      return `
        <tr class="hover:bg-rose-50/40 transition-colors">
          <td class="py-3 px-4 font-mono font-bold text-rose-800 whitespace-nowrap">
            <button type="button" onclick="StagePage.openComponentTraceabilityModal('${item.id || item.serial_number}')"
                    class="inline-flex items-center px-2 py-0.5 rounded bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-800 transition-colors cursor-pointer text-left"
                    title="Click to view full component traceability lifecycle">
              🛡️ ${item.serial_number}
            </button>
          </td>
          <td class="py-3 px-4">
            <div class="font-bold text-gray-900">${item.product_name}</div>
            <div class="font-mono text-[10px] text-gray-400">${item.product_code}</div>
          </td>
          <td class="py-3 px-4 font-mono text-indigo-700 font-semibold whitespace-nowrap">
            ${poNum !== '--' ? `<span class="px-1.5 py-0.5 rounded bg-indigo-50 border border-indigo-200">${poNum}</span>` : '--'}
          </td>
          <td class="py-3 px-4 font-mono font-bold text-rose-700 whitespace-nowrap">
            ${qty} ${unit}
          </td>
          <td class="py-3 px-4 text-rose-900 font-medium text-xs max-w-xs">
            ${defect}
          </td>
          <td class="py-3 px-4 font-mono text-[11px] text-gray-600 whitespace-nowrap">${loc}</td>
          <td class="py-3 px-4 text-gray-500 font-mono text-[11px] whitespace-nowrap">
            ${item.created_by || 'Tech'} · ${dateStr}
          </td>
          <td class="py-3 px-4 text-right whitespace-nowrap space-x-1">
            ${StagePage.canWorkInCurrentStage() ? `
              <button type="button" onclick="StagePage.openDropFaultyModal('${item.id}', 'receive')"
                      class="px-2.5 py-1 bg-rose-600 hover:bg-rose-700 text-white rounded font-bold text-xs inline-flex items-center space-x-1 shadow-xs transition-all"
                      title="Drop this faulty component from incoming inspection">
                <span>🗑️</span><span>Drop</span>
              </button>
            ` : ''}
            <button onclick="StagePage.openComponentTraceabilityModal('${item.id || item.serial_number}')"
                    class="px-2.5 py-1 bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 rounded font-bold text-xs inline-flex items-center space-x-1 transition-all">
              <span>🔍</span><span>Trace</span>
            </button>
          </td>
        </tr>
      `;
    }).join('');
  },

  filterFaultyItems: function() {
    const q = (document.getElementById('receive-faulty-search')?.value || '').toLowerCase().trim();
    const filtered = this.faultyProducts.filter(item => {
      const imm = item.immutable_fields || {};
      return !q ||
        item.serial_number.toLowerCase().includes(q) ||
        item.product_name.toLowerCase().includes(q) ||
        item.product_code.toLowerCase().includes(q) ||
        (item.defect_reason || '').toLowerCase().includes(q) ||
        (imm.po_number || '').toLowerCase().includes(q);
    });
    this.renderFaultyItemsTable(filtered);
  },

  // 3. ADMIN DEFINED ITEMS CATALOG
  loadCatalogItems: async function() {
    try {
      const puId = this.puId || sessionStorage.getItem('masar_active_tenant_pu_id');
      const bomResp = await SettingsAPI.listMasterBomComponents('', puId).catch(() => ({ components: [] }));
      const masterComponents = (bomResp && (bomResp.components || bomResp.data)) || [];
      const stageInputs = (this.currentStage && ((this.currentStage.bom_inputs && this.currentStage.bom_inputs.length > 0) ? this.currentStage.bom_inputs : this.currentStage.input_items)) || [];

      const map = new Map();

      // Add stage inputs
      stageInputs.forEach(it => {
        const code = it.item_code || it.component_id || it.code;
        const name = it.name || it.component_name || code;
        if (code && !map.has(code)) {
          map.set(code, {
            item_code: code,
            name: name,
            description: it.description || 'Configured stage input component',
            unit: it.unit || 'pcs',
            source: 'Receive Stage BoM Input'
          });
        }
      });

      // Add master bom components
      masterComponents.forEach(mc => {
        const code = mc.component_id;
        const name = mc.component_name || code;
        if (code && !map.has(code)) {
          map.set(code, {
            item_code: code,
            name: name,
            description: mc.description || 'Master BoM definition',
            unit: 'pcs',
            source: 'Master BoM Superset'
          });
        }
      });

      this.catalogItems = Array.from(map.values());
      this.renderCatalogItemsTable(this.catalogItems);
    } catch (err) {
      console.error('Failed to load admin catalog items:', err);
    }
  },

  renderCatalogItemsTable: function(itemsList) {
    const tbody = document.getElementById('receive-catalog-tbody');
    if (!tbody) return;

    if (!itemsList || itemsList.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="6" class="py-10 text-center text-gray-400">
            <div class="text-3xl mb-2">📑</div>
            <p class="font-bold text-gray-600">No Catalog Items Defined</p>
            <p class="text-xs text-gray-400 mt-1">Administrators define components in Master BoM Settings or Pipeline Stages.</p>
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = itemsList.map(it => {
      const escapedCode = (it.item_code || '').replace(/'/g, "\\'");
      return `
        <tr class="hover:bg-teal-50/40 transition-colors">
          <td class="py-3 px-4 font-mono font-bold text-teal-800 whitespace-nowrap">
            <span class="inline-flex items-center px-2 py-0.5 rounded bg-teal-50 border border-teal-200">
              ${it.item_code}
            </span>
          </td>
          <td class="py-3 px-4 font-bold text-gray-900">${it.name}</td>
          <td class="py-3 px-4 text-gray-600 text-xs">${it.description || '--'}</td>
          <td class="py-3 px-4 font-mono text-center uppercase font-bold text-gray-700">${it.unit || 'PCS'}</td>
          <td class="py-3 px-4 text-xs">
            <span class="px-2 py-0.5 rounded text-[10px] font-semibold bg-gray-100 text-gray-700 border border-gray-200">
              ${it.source}
            </span>
          </td>
          <td class="py-3 px-4 text-right whitespace-nowrap">
            <button onclick="ReceiveWorkspace.openAddToOrderModal('${escapedCode}')"
                    class="px-3 py-1 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-xs transition-all inline-flex items-center space-x-1">
              <span>➕</span><span>Add to Order</span>
            </button>
          </td>
        </tr>
      `;
    }).join('');
  },

  filterCatalogItems: function() {
    const q = (document.getElementById('receive-catalog-search')?.value || '').toLowerCase().trim();
    const filtered = this.catalogItems.filter(it => {
      return !q ||
        it.item_code.toLowerCase().includes(q) ||
        it.name.toLowerCase().includes(q) ||
        (it.description || '').toLowerCase().includes(q);
    });
    this.renderCatalogItemsTable(filtered);
  },

  loadSuppliers: async function() {
    try {
      const res = await ProcurementAPI.listSuppliers().catch(() => ({ data: [] }));
      this.suppliers = (res && res.data) || [];
      const datalist = document.getElementById('suppliers-datalist');
      if (datalist && this.suppliers.length > 0) {
        datalist.innerHTML = this.suppliers.map(s => `<option value="${s.name}">`).join('');
      }
    } catch (err) {
      console.warn('Failed to load suppliers:', err);
    }
  },

  // 4. CREATE ORDER MODAL LOGIC
  generateNewPONumber: function() {
    const poInput = document.getElementById('create-po-number');
    const randomHex = Math.random().toString(36).substring(2, 6).toUpperCase();
    const poNum = `PO-${new Date().getFullYear()}-${randomHex}`;
    if (poInput) poInput.value = poNum;
    return poNum;
  },

  openCreateOrderModal: function() {
    this.generateNewPONumber();
    const suppInput = document.getElementById('create-po-supplier');
    const dateInput = document.getElementById('create-po-delivery-date');
    const notesInput = document.getElementById('create-po-notes');
    const errBox = document.getElementById('create-po-error');

    if (suppInput) suppInput.value = '';
    if (dateInput) dateInput.value = '';
    if (notesInput) notesInput.value = '';
    if (errBox) errBox.classList.add('hidden');

    const modal = document.getElementById('modal-receive-create-po');
    if (modal) modal.classList.remove('hidden');
  },

  submitCreateOrder: async function(e) {
    if (e) e.preventDefault();
    const poNum = (document.getElementById('create-po-number')?.value || '').trim();
    const supplier = (document.getElementById('create-po-supplier')?.value || '').trim();
    const deliveryDate = document.getElementById('create-po-delivery-date')?.value || null;
    const notes = document.getElementById('create-po-notes')?.value || '';
    const errBox = document.getElementById('create-po-error');
    const submitBtn = document.getElementById('create-po-submit-btn');

    if (!poNum || !supplier) {
      if (errBox) {
        errBox.textContent = 'Please fill out both PO Number and Supplier name.';
        errBox.classList.remove('hidden');
      }
      return;
    }

    if (errBox) errBox.classList.add('hidden');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Creating Order...';
    }

    try {
      const orderPayload = {
        po_number: poNum,
        supplier_name: supplier,
        expected_delivery: deliveryDate,
        notes: notes,
        status: 'Opened',
        production_unit_id: this.currentPU ? this.currentPU.id : null,
        items: []
      };

      await ProcurementAPI.createOrder(orderPayload);
      showToast(`Purchase order '${poNum}' created in Opened state!`, 'success');
      this.closeModals();
      this.switchTab('pos');
      await this.loadPurchaseOrders();
      this.updateCounters();
    } catch (err) {
      if (errBox) {
        errBox.textContent = err.message || 'Failed to create purchase order.';
        errBox.classList.remove('hidden');
      }
      showToast('Failed to create purchase order: ' + err.message, 'error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = `<span>➕</span><span>Create Purchase Order</span>`;
      }
    }
  },

  submitOrder: async function(poId) {
    const po = this.orders.find(o => o.id === poId);
    if (po && (!po.items || po.items.length === 0)) {
      showToast('Cannot submit an order with no items. Please add items from catalog first.', 'warning');
      return;
    }
    if (!confirm(`Are you sure you want to submit purchase order '${po ? po.po_number : poId}'? Once submitted, no more items can be added.`)) {
      return;
    }
    try {
      await ProcurementAPI.updateOrderStatus(poId, 'Submitted');
      showToast('Purchase order submitted successfully! It is now ready for intake receipt.', 'success');
      await this.loadPurchaseOrders();
      this.updateCounters();
    } catch (err) {
      showToast('Failed to submit purchase order: ' + err.message, 'error');
    }
  },

  closeOrder: async function(poId) {
    const po = this.orders.find(o => o.id === poId);
    if (!confirm(`Are you sure you want to close purchase order '${po ? po.po_number : poId}'?`)) {
      return;
    }
    try {
      await ProcurementAPI.updateOrderStatus(poId, 'Closed');
      showToast('Purchase order closed successfully!', 'success');
      await this.loadPurchaseOrders();
      this.updateCounters();
    } catch (err) {
      showToast('Failed to close purchase order: ' + err.message, 'error');
    }
  },

  // 4b. ADD ITEM TO ORDER MODAL LOGIC
  openAddToOrderModal: function(itemCode) {
    const item = this.catalogItems.find(it => it.item_code === itemCode);
    if (!item) {
      showToast(`Catalog item '${itemCode}' not found.`, 'error');
      return;
    }
    this.selectedCatalogItem = item;

    const nameEl = document.getElementById('add-item-modal-name');
    const codeEl = document.getElementById('add-item-modal-code');
    const unitEl = document.getElementById('add-item-modal-unit');
    const unitBadge = document.getElementById('add-item-qty-unit-badge');
    const descEl = document.getElementById('add-item-modal-desc');
    const qtyInput = document.getElementById('add-item-qty-input');
    const priceInput = document.getElementById('add-item-unit-price-input');
    const notesInput = document.getElementById('add-item-line-notes');
    const errBox = document.getElementById('add-item-to-order-error');
    const selectOrder = document.getElementById('select-opened-order');
    const warnEl = document.getElementById('no-opened-orders-warning');
    const submitBtn = document.getElementById('btn-submit-add-item-to-order');

    if (nameEl) nameEl.textContent = item.name;
    if (codeEl) codeEl.textContent = item.item_code;
    if (unitEl) unitEl.textContent = (item.unit || 'PCS').toUpperCase();
    if (unitBadge) unitBadge.textContent = (item.unit || 'PCS').toUpperCase();
    if (descEl) {
      if (item.description) {
        descEl.textContent = item.description;
        descEl.classList.remove('hidden');
      } else {
        descEl.classList.add('hidden');
      }
    }
    if (qtyInput) qtyInput.value = '1';
    if (priceInput) priceInput.value = '0.00';
    if (notesInput) notesInput.value = '';
    if (errBox) errBox.classList.add('hidden');

    // Populate dropdown with Opened purchase orders only
    const openedOrders = (this.orders || []).filter(po => {
      const s = (po.status || '').toLowerCase();
      return s === 'opened' || s === 'open';
    });

    if (selectOrder) {
      if (openedOrders.length === 0) {
        selectOrder.innerHTML = '<option value="">-- No Opened Orders Available --</option>';
        selectOrder.disabled = true;
        if (warnEl) warnEl.classList.remove('hidden');
        if (submitBtn) submitBtn.disabled = true;
        this.onSelectOpenedOrderChange('');
      } else {
        selectOrder.disabled = false;
        selectOrder.innerHTML = openedOrders.map(po => 
          `<option value="${po.id}">${po.po_number} - ${po.supplier_name} (${(po.items || []).length} items)</option>`
        ).join('');
        if (warnEl) warnEl.classList.add('hidden');
        if (submitBtn) submitBtn.disabled = false;
        this.onSelectOpenedOrderChange(selectOrder.value);
      }
    }

    const modal = document.getElementById('modal-add-item-to-order');
    if (modal) modal.classList.remove('hidden');
  },

  onSelectOpenedOrderChange: function(orderId) {
    const dialog = document.getElementById('dialog-order-quantity');
    if (dialog) {
      if (orderId) {
        dialog.classList.remove('opacity-40', 'pointer-events-none');
      } else {
        dialog.classList.add('opacity-40', 'pointer-events-none');
      }
    }
  },

  submitAddItemToOrder: async function(e) {
    if (e) e.preventDefault();
    if (!this.selectedCatalogItem) {
      showToast('No catalog item selected.', 'error');
      return;
    }

    const selectOrder = document.getElementById('select-opened-order');
    const poId = selectOrder ? selectOrder.value : '';
    const errBox = document.getElementById('add-item-to-order-error');
    const submitBtn = document.getElementById('btn-submit-add-item-to-order');

    if (!poId) {
      if (errBox) {
        errBox.textContent = 'Please select an opened purchase order from the dropdown.';
        errBox.classList.remove('hidden');
      }
      return;
    }

    const qty = parseFloat(document.getElementById('add-item-qty-input')?.value || '1') || 1;
    const unitPrice = parseFloat(document.getElementById('add-item-unit-price-input')?.value || '0') || 0;
    const lineNotes = (document.getElementById('add-item-line-notes')?.value || '').trim();

    if (qty <= 0) {
      if (errBox) {
        errBox.textContent = 'Quantity must be at least 1.';
        errBox.classList.remove('hidden');
      }
      return;
    }

    if (errBox) errBox.classList.add('hidden');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Adding to Order...';
    }

    try {
      const payload = {
        item_code: this.selectedCatalogItem.item_code,
        name: this.selectedCatalogItem.name,
        quantity: qty,
        unit: this.selectedCatalogItem.unit || 'pcs',
        unit_price: unitPrice,
        notes: lineNotes,
        description: this.selectedCatalogItem.description || ''
      };

      await ProcurementAPI.addItemToOrder(poId, payload);
      showToast(`Added ${qty}x ${this.selectedCatalogItem.name} to order!`, 'success');
      this.closeModals();
      await this.loadPurchaseOrders();
      this.updateCounters();
    } catch (err) {
      if (errBox) {
        errBox.textContent = err.message || 'Failed to add item to order.';
        errBox.classList.remove('hidden');
      }
      showToast('Failed to add item to order: ' + err.message, 'error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = `<span>➕</span><span>Add to Order</span>`;
      }
    }
  },

  // 5. RECEIVE ORDER ITEMS MODAL LOGIC
  openReceiveModal: async function(poId) {
    let po = null;
    if (poId) {
      po = this.orders.find(o => o.id === poId || o.po_number === poId);
      if (!po) {
        try {
          const res = await ProcurementAPI.getOrder(poId);
          po = res.data;
        } catch (e) {
          console.warn('Could not fetch PO by ID:', e);
        }
      }
    }

    if (!po && this.orders.length > 0) {
      po = this.orders.find(o => o.status !== 'RECEIVED' && o.status !== 'FULFILLED') || this.orders[0];
    }

    if (!po) {
      showToast('No active purchase orders found. Please create a purchase order first.', 'warning');
      this.openCreateOrderModal();
      return;
    }

    this.currentPOForReceipt = po;

    const poBadge = document.getElementById('receive-order-po-badge');
    const suppName = document.getElementById('receive-order-supplier-name');
    const statusBadge = document.getElementById('receive-order-status-badge');
    const operatorInput = document.getElementById('receive-order-operator');
    const defectSec = document.getElementById('receive-order-defect-section');
    const errBox = document.getElementById('receive-order-error');

    if (poBadge) poBadge.textContent = po.po_number;
    if (suppName) suppName.textContent = po.supplier_name;
    if (statusBadge) statusBadge.textContent = po.status;
    if (defectSec) defectSec.classList.add('hidden');
    if (errBox) errBox.classList.add('hidden');

    const user = AuthState.getUser();
    if (operatorInput) {
      operatorInput.value = (user && (user.full_name || user.email)) || 'Receiving Operator';
    }

    const tbody = document.getElementById('receive-order-items-tbody');
    if (tbody) {
      const items = po.items || [];
      if (items.length === 0) {
        tbody.innerHTML = `<tr><td colspan="6" class="py-4 text-center text-gray-400 italic">No line items recorded on this PO.</td></tr>`;
      } else {
        tbody.innerHTML = items.map(it => {
          const ordered = it.quantity || 1;
          const prevRecv = it.received_quantity || 0;
          const remaining = Math.max(0, ordered - prevRecv);
          const defaultRecvNow = remaining > 0 ? remaining : 0;

          return `
            <tr class="hover:bg-gray-50/60 text-xs receive-item-main-row" data-item-code="${it.item_code}">
              <td class="py-2.5 px-3">
                <div class="font-bold text-gray-900">${it.name || it.item_code}</div>
                <div class="font-mono text-[10px] text-gray-400">${it.item_code}</div>
                <input type="hidden" class="receive-row-code" value="${it.item_code}">
                <input type="hidden" class="receive-row-name" value="${it.name || it.item_code}">
                <input type="hidden" class="receive-row-unit" value="${it.unit || 'pcs'}">
              </td>
              <td class="py-2.5 px-3 text-center font-mono font-semibold text-gray-700">${ordered}</td>
              <td class="py-2.5 px-3 text-center font-mono text-emerald-700 font-bold">${prevRecv}</td>
              <td class="py-2.5 px-3 text-center font-mono text-amber-700 font-bold">${remaining}</td>
              <td class="py-2.5 px-3">
                <input type="number" min="0" step="1" value="${defaultRecvNow}"
                       oninput="ReceiveWorkspace.onReceiveQtyChange(this)"
                       class="receive-row-qty w-20 px-2 py-1 text-xs border border-gray-300 rounded font-mono font-bold focus:ring-2 focus:ring-emerald-500">
              </td>
              <td class="py-2.5 px-3">
                <input type="number" min="0" step="1" value="0"
                       oninput="ReceiveWorkspace.onReceiveQtyChange(this)"
                       class="receive-row-faulty w-16 px-2 py-1 text-xs border border-rose-300 rounded font-mono font-bold text-rose-700 focus:ring-2 focus:ring-rose-500">
              </td>
            </tr>
            <tr class="receive-serials-row bg-slate-50/70 border-b border-gray-100 hidden" data-item-code="${it.item_code}">
              <td colspan="6" class="px-3 py-2">
                <div class="receive-serials-preview space-y-1"></div>
              </td>
            </tr>
          `;
        }).join('');

        tbody.querySelectorAll('.receive-row-qty').forEach(qInp => {
          ReceiveWorkspace.onReceiveQtyChange(qInp);
        });
      }
    }

    const modal = document.getElementById('modal-receive-order-items');
    if (modal) modal.classList.remove('hidden');
  },

  onReceiveQtyChange: function(inp) {
    this.onFaultyQtyChange();
    if (!inp) return;
    const mainRow = inp.closest('.receive-item-main-row');
    if (!mainRow) return;
    const itemCode = mainRow.getAttribute('data-item-code');
    const serialsRow = document.querySelector(`.receive-serials-row[data-item-code="${itemCode}"]`);
    if (!serialsRow) return;

    const qtyInp = mainRow.querySelector('.receive-row-qty');
    const faultyInp = mainRow.querySelector('.receive-row-faulty');
    const qty = parseInt(qtyInp ? qtyInp.value : '0') || 0;
    const faulty = parseInt(faultyInp ? faultyInp.value : '0') || 0;
    const conforming = Math.max(0, qty - faulty);

    const previewDiv = serialsRow.querySelector('.receive-serials-preview');
    if (!previewDiv) return;

    if (qty <= 0) {
      serialsRow.classList.add('hidden');
      previewDiv.innerHTML = '';
      return;
    }

    serialsRow.classList.remove('hidden');
    const poNum = (this.currentPOForReceipt && this.currentPOForReceipt.po_number) || 'PO';
    const cleanPo = poNum.replace(/[^A-Za-z0-9]/g, '').slice(-4).toUpperCase();

    let html = `
      <div class="text-[10px] font-bold text-gray-500 uppercase flex items-center justify-between">
        <span>🏷️ Traceable Unique IDs (${conforming} Conforming, ${faulty} Faulty)</span>
        <span class="text-gray-400 font-normal">Auto-generated unique serials (editable)</span>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-1.5 mt-1">
    `;

    for (let i = 1; i <= conforming; i++) {
      const defaultSn = `SN-${itemCode}-${cleanPo}-${String(i).padStart(2, '0')}`;
      html += `
        <div class="flex items-center space-x-1.5 bg-white px-2 py-1 rounded border border-emerald-200 shadow-xs">
          <span class="text-[10px] font-bold text-emerald-800 font-mono">#${i}</span>
          <input type="text" class="receive-unit-sn w-full text-xs font-mono font-bold text-emerald-900 border-none bg-transparent focus:outline-none p-0"
                 value="${defaultSn}" placeholder="Unit Serial Number">
        </div>
      `;
    }

    for (let f = 1; f <= faulty; f++) {
      const defaultFaultySn = `FAULTY-${itemCode}-${cleanPo}-${String(f).padStart(2, '0')}`;
      html += `
        <div class="flex items-center space-x-1.5 bg-rose-50 px-2 py-1 rounded border border-rose-300 shadow-xs">
          <span class="text-[10px] font-bold text-rose-800 font-mono">❌#${f}</span>
          <input type="text" class="receive-faulty-unit-sn w-full text-xs font-mono font-bold text-rose-900 border-none bg-transparent focus:outline-none p-0"
                 value="${defaultFaultySn}" placeholder="Faulty Serial Number">
        </div>
      `;
    }
    html += '</div>';
    previewDiv.innerHTML = html;
  },

  onFaultyQtyChange: function() {
    const faultyInputs = document.querySelectorAll('.receive-row-faulty');
    let totalFaulty = 0;
    faultyInputs.forEach(inp => {
      totalFaulty += parseFloat(inp.value || '0') || 0;
    });

    const defectSec = document.getElementById('receive-order-defect-section');
    if (defectSec) {
      if (totalFaulty > 0) {
        defectSec.classList.remove('hidden');
      } else {
        defectSec.classList.add('hidden');
      }
    }
  },

  submitReceiveOrder: async function(e) {
    if (e) e.preventDefault();
    if (!this.currentPOForReceipt) return;

    const po = this.currentPOForReceipt;
    const location = (document.getElementById('receive-order-location')?.value || 'Receiving Bay 1').trim();
    const operator = (document.getElementById('receive-order-operator')?.value || 'Receiving Operator').trim();
    const defectReason = (document.getElementById('receive-order-defect-reason')?.value || '').trim();
    const errBox = document.getElementById('receive-order-error');
    const submitBtn = document.getElementById('receive-order-submit-btn');

    const rows = document.querySelectorAll('#receive-order-items-tbody .receive-item-main-row');
    const receivedItems = [];
    let totalRecNow = 0;
    let totalFaultyNow = 0;

    rows.forEach(row => {
      const code = row.querySelector('.receive-row-code')?.value;
      const name = row.querySelector('.receive-row-name')?.value;
      const unit = row.querySelector('.receive-row-unit')?.value;
      const qty = parseFloat(row.querySelector('.receive-row-qty')?.value || '0') || 0;
      const faulty = parseFloat(row.querySelector('.receive-row-faulty')?.value || '0') || 0;

      if (qty > 0) {
        totalRecNow += qty;
        totalFaultyNow += faulty;

        const serialsRow = document.querySelector(`.receive-serials-row[data-item-code="${code}"]`);
        const conformingSerials = [];
        const faultySerials = [];
        if (serialsRow) {
          serialsRow.querySelectorAll('.receive-unit-sn').forEach(snInp => {
            if (snInp.value.trim()) conformingSerials.push(snInp.value.trim());
          });
          serialsRow.querySelectorAll('.receive-faulty-unit-sn').forEach(snInp => {
            if (snInp.value.trim()) faultySerials.push(snInp.value.trim());
          });
        }

        receivedItems.push({
          item_code: code,
          name: name,
          unit: unit,
          received_qty: qty,
          faulty_qty: faulty,
          defect_reason: defectReason,
          storage_location: location,
          serial_numbers: conformingSerials,
          faulty_serial_numbers: faultySerials
        });
      }
    });

    if (totalRecNow <= 0) {
      if (errBox) {
        errBox.textContent = 'Please enter at least 1 received quantity to confirm receipt.';
        errBox.classList.remove('hidden');
      }
      return;
    }

    if (totalFaultyNow > 0 && !defectReason) {
      if (errBox) {
        errBox.textContent = 'You entered faulty quantities. Please specify the defect reason / damage description.';
        errBox.classList.remove('hidden');
      }
      return;
    }

    if (errBox) errBox.classList.add('hidden');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Processing Receipt...';
    }

    try {
      const payload = {
        pu_id: this.currentPU ? this.currentPU.id : '',
        operator: operator,
        received_items: receivedItems
      };

      await ProcurementAPI.receiveOrder(po.id || po.po_number, payload);
      showToast(`Receipt confirmed for ${po.po_number}! Received ${totalRecNow} traceable item(s).`, 'success');
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = `<span>📥</span><span>Confirm Receipt</span>`;
      }
      this.closeModals();
      await this.refreshAll();
    } catch (err) {
      if (errBox) {
        errBox.textContent = err.message || 'Failed to process receipt.';
        errBox.classList.remove('hidden');
      }
      showToast('Failed to process receipt: ' + err.message, 'error');
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = `<span>📥</span><span>Confirm Receipt</span>`;
      }
    }
  },

  closeModals: function() {
    const m1 = document.getElementById('modal-receive-create-po');
    const m2 = document.getElementById('modal-receive-order-items');
    const m3 = document.getElementById('modal-add-item-to-order');
    if (m1) m1.classList.add('hidden');
    if (m2) m2.classList.add('hidden');
    if (m3) m3.classList.add('hidden');
    if (typeof StagePage !== 'undefined' && StagePage.closeModals) {
      StagePage.closeModals();
    }
  }
};

document.addEventListener('DOMContentLoaded', () => {
  StagePage.init();
});

