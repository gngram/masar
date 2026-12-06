/**
 * Masar Universal Layout Engine
 * Manages the Collapsible Left Sidebar, Vertical Navigation Workspace,
 * Expandable Production Units Tree, and Workspace Customization.
 */

const DEFAULT_STAGES = [
  { stage_key: 'RECEIVE', name: 'Receive', icon: '📥' },
  { stage_key: 'VERIFY', name: 'Verify', icon: '🔍' },
  { stage_key: 'SCAN', name: 'Scan', icon: '🏷️' },
  { stage_key: 'BUILD', name: 'Build', icon: '⚙️' },
  { stage_key: 'TEST', name: 'Test', icon: '🔬' },
  { stage_key: 'PACKAGE', name: 'Package', icon: '🎁' },
  { stage_key: 'RELEASE', name: 'Release', icon: '🛡️' }
];

const MasarLayout = {
  productionUnits: [],

  async init() {
    const token = typeof AuthState !== 'undefined' ? AuthState.getToken() : (localStorage.getItem('masar_token'));
    const currentPath = window.location.pathname.split('/').pop() || 'index.html';
    const isLanding = currentPath === 'index.html' || currentPath === '';

    if (!token && isLanding) {
      return;
    }

    this.injectSidebar();
    this.injectCustomizerModal();
    this.injectChangePasswordModal();
    this.loadCustomization();
    await this.loadProductionUnits();
  },

  injectSidebar() {
    const token = typeof AuthState !== 'undefined' ? AuthState.getToken() : (localStorage.getItem('masar_token'));
    const currentPath = window.location.pathname.split('/').pop() || 'index.html';
    const isLanding = currentPath === 'index.html' || currentPath === '';
    if (!token && isLanding) return;

    const mainEl = document.querySelector('main');
    if (!mainEl || document.getElementById('masar-sidebar')) return;

    // Wrap main content
    const wrapper = document.createElement('div');
    wrapper.id = 'masar-layout-wrapper';

    const sidebar = document.createElement('aside');
    sidebar.id = 'masar-sidebar';
    sidebar.className = localStorage.getItem('masar_sidebar_collapsed') === 'true' ? 'collapsed' : '';

    sidebar.innerHTML = `
      <!-- Sidebar Header / Brand & Toggle -->
      <div class="p-3 border-b border-gray-800 flex items-center justify-between text-xs text-gray-400">
        <div class="sidebar-label font-bold text-gray-200 tracking-wider flex items-center space-x-2 uppercase text-[11px]">
          <span class="text-sm">⚡</span>
          <span>MASAR (مسار)</span>
        </div>
        <button onclick="MasarLayout.toggleSidebar()" class="p-1 hover:text-white rounded hover:bg-gray-800 transition-colors" title="Toggle Sidebar">
          ☰
        </button>
      </div>

      <!-- Quick Actions / Workspace Customizer -->
      <div class="p-2 border-b border-gray-800/80">
        <button onclick="MasarLayout.openCustomizer()" class="w-full sidebar-item bg-indigo-600/20 text-indigo-300 hover:bg-indigo-600/40 border border-indigo-500/30 font-bold py-1.5 justify-center">
          <span class="sidebar-icon">🎨</span>
          <span class="sidebar-label">Customize View</span>
        </button>
      </div>

      <!-- Main Navigation Links -->
      <div class="py-2 flex-1 overflow-y-auto space-y-0.5 text-xs">
        <div class="sidebar-label px-3 py-1 text-[10px] font-bold text-gray-400 uppercase tracking-wider">
          Navigation
        </div>
        <a href="index.html" class="sidebar-item ${isLanding ? 'active' : ''}">
          <span class="sidebar-icon">🏠</span><span class="sidebar-label">Home</span>
        </a>
        <a href="dashboard.html" class="sidebar-item ${currentPath === 'dashboard.html' ? 'active' : ''}">
          <span class="sidebar-icon">📊</span><span class="sidebar-label">Dashboard</span>
        </a>
        <a id="sidebar-traceability-chain-link" href="pipeline.html" class="sidebar-item ${currentPath === 'pipeline.html' ? 'active' : ''}" title="Traceability Chain">
          <span class="sidebar-icon">🔗</span><span class="sidebar-label">Traceability Chain</span>
        </a>

        <!-- Production Units Section -->
        <div class="sidebar-label px-3 pt-3 pb-1 text-[10px] font-bold text-gray-400 uppercase tracking-wider border-t border-gray-800 flex items-center justify-between">
          <span>Production Units</span>
          <span id="sidebar-pu-count" class="text-[9px] px-1.5 py-0.2 bg-gray-800 text-gray-400 rounded-full font-mono">0</span>
        </div>
        <div id="sidebar-production-units-container" class="space-y-1 py-1 px-1">
          <span class="px-3 text-[10px] text-gray-400 block italic">Loading units...</span>
        </div>
      </div>

      <!-- Account & Workspace Settings Footer -->
      <div class="p-2 border-t border-gray-800 space-y-1.5">
        <button onclick="MasarLayout.openChangePasswordModal()" class="w-full sidebar-item bg-slate-800/80 text-gray-200 hover:bg-indigo-600/30 hover:text-white border border-gray-700/80 font-semibold py-1.5 text-xs justify-start" title="Change Your Password">
          <span class="sidebar-icon">🔑</span>
          <span class="sidebar-label">Change Password</span>
        </button>
        <div class="px-1 pt-1 text-[11px] text-gray-400 flex items-center justify-between">
          <div class="sidebar-label truncate">
            <span class="text-gray-400 block text-[9px] uppercase font-bold">Workspace:</span>
            <span class="font-bold text-gray-200">Masar Industrial</span>
          </div>
          <button onclick="MasarLayout.openCustomizer()" class="text-indigo-400 hover:text-indigo-300 text-xs" title="Customize View">⚙️</button>
        </div>
      </div>
    `;

    mainEl.parentNode.insertBefore(wrapper, mainEl);
    wrapper.appendChild(sidebar);

    const mainContainer = document.createElement('div');
    mainContainer.id = 'masar-main-content';
    wrapper.appendChild(mainContainer);
    mainContainer.appendChild(mainEl);

    // Add Sidebar toggle button into global header if present
    const headerLeft = document.querySelector('header .flex.items-center.space-x-3');
    if (headerLeft && !document.getElementById('header-sidebar-toggle-btn')) {
      const toggleBtn = document.createElement('button');
      toggleBtn.id = 'header-sidebar-toggle-btn';
      toggleBtn.className = 'mr-2 p-1 text-gray-400 hover:text-white rounded hover:bg-gray-800 transition-colors text-base';
      toggleBtn.title = 'Toggle Left Sidebar (Masar Navigation)';
      toggleBtn.innerHTML = '☰';
      toggleBtn.onclick = () => MasarLayout.toggleSidebar();
      headerLeft.insertBefore(toggleBtn, headerLeft.firstChild);
    }
  },

  toggleSidebar() {
    const sidebar = document.getElementById('masar-sidebar');
    if (!sidebar) return;
    sidebar.classList.toggle('collapsed');
    const isCollapsed = sidebar.classList.contains('collapsed');
    localStorage.setItem('masar_sidebar_collapsed', isCollapsed ? 'true' : 'false');
  },

  stagesByPU: {},

  getStageIcon(key) {
    const k = (key || '').toUpperCase();
    if (k.includes('RECEIVE') || k === 'ITP-01') return '📥';
    if (k.includes('VERIFY') || k.includes('INSPECT') || k === 'ITP-02') return '🔍';
    if (k.includes('STORE') || k === 'ITP-03') return '📦';
    if (k.includes('KIT') || k === 'ITP-04') return '📋';
    if (k.includes('BUILD') || k.includes('SUB') || k === 'ITP-05' || k === 'ITP-06') return '⚙️';
    if (k.includes('CALIBRATE') || k.includes('ALIGN') || k === 'ITP-07') return '📐';
    if (k.includes('TEST') || k === 'ITP-08' || k === 'ITP-09' || k === 'ITP-10') return '🔬';
    if (k.includes('PACK') || k === 'ITP-11') return '🎁';
    if (k.includes('RELEASE') || k === 'ITP-12') return '🛡️';
    return '⚡';
  },

  isStageAssigned(stage, puId) {
    const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
    if (isServerAdmin) return true;
    const user = typeof AuthState !== 'undefined' ? AuthState.getUser() : null;
    if (!user || !user.roles) return false;

    const puIdNorm = String(puId || '').toLowerCase().trim();
    let roles = user.roles.filter(r => {
      if (!r) return false;
      const rPuId = typeof r === 'object' ? String(r.production_unit_id || '').toLowerCase().trim() : '';
      return !rPuId || !puIdNorm || rPuId === puIdNorm;
    });
    if (roles.length === 0 && user.roles.length > 0) {
      roles = user.roles;
    }

    const stageKeyUpper = (stage.stage_key || '').toUpperCase();
    const parentKeyUpper = (stage.parent_stage_key || '').toUpperCase();
    const normStageKey = stageKeyUpper.replace(/_/g, '-');
    const normParentKey = parentKeyUpper.replace(/_/g, '-');

    for (const r of roles) {
      const roleStr = typeof r === 'string' ? r : (r.role || '');
      if (!roleStr) continue;
      const rUpper = roleStr.toUpperCase();
      const unitPart = roleStr.includes(':') ? roleStr.split(':').slice(1).join(':').toUpperCase() : rUpper;
      const normUnitPart = unitPart.replace(/_/g, '-');

      if (unitPart === stageKeyUpper || normUnitPart === normStageKey ||
          unitPart.endsWith('.' + stageKeyUpper) || normUnitPart.endsWith('.' + normStageKey) ||
          (parentKeyUpper && (unitPart === `${parentKeyUpper}.${stageKeyUpper}` || normUnitPart === `${normParentKey}.${normStageKey}`))) {
        return true;
      }
      if (parentKeyUpper && (unitPart === parentKeyUpper || normUnitPart === normParentKey ||
          unitPart.endsWith('.' + parentKeyUpper) || normUnitPart.endsWith('.' + normParentKey))) {
        return true;
      }
      if (rUpper.includes(`:${stageKeyUpper}`) || rUpper.replace(/_/g, '-').includes(`:${normStageKey}`) ||
          (parentKeyUpper && (rUpper.includes(`:${parentKeyUpper}`) || rUpper.replace(/_/g, '-').includes(`:${normParentKey}`)))) {
        return true;
      }
      const rLower = roleStr.toLowerCase();
      if (rLower === 'operator' || rLower === 'cleanroom operator' || rLower === 'line operator') {
        return true;
      }
    }
    return false;
  },

  async loadProductionUnits() {
    try {
      if (typeof AuthState !== 'undefined' && AuthState.getToken && AuthState.getToken() && AuthState.refreshUser) {
        const refreshed = await AuthState.refreshUser().catch(() => null);
        if (!refreshed) {
          window.location.href = 'index.html';
          return;
        }
      }
      let pus = [];
      if (typeof AuthAPI !== 'undefined' && AuthAPI.getMyProductionUnits) {
        const myRes = await AuthAPI.getMyProductionUnits().catch(() => null);
        if (myRes && myRes.production_units && myRes.production_units.length > 0) {
          pus = myRes.production_units;
        }
      }
      const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
      if (pus.length === 0 && isServerAdmin && typeof AuthAPI !== 'undefined' && AuthAPI.listDedicatedProductionUnits) {
        const allRes = await AuthAPI.listDedicatedProductionUnits().catch(() => null);
        if (allRes && (allRes.production_units || allRes.data)) {
          pus = allRes.production_units || allRes.data;
        }
      }
      this.productionUnits = pus;

      // Fetch live stages per PU concurrently
      if (typeof AuthAPI !== 'undefined' && AuthAPI.listPipelineStages) {
        await Promise.all(
          pus.map(async (pu) => {
            try {
              const res = await AuthAPI.listPipelineStages(pu.id);
              if (res && res.stages) {
                this.stagesByPU[pu.id] = res.stages;
              }
            } catch (e) {}
          })
        );
      }

      this.renderProductionUnitsTree();
    } catch (e) {
      console.warn('Failed to load production units for sidebar:', e);
    }
  },

  getPinnedStages(puId) {
    try {
      const raw = localStorage.getItem('masar_pinned_stages_' + puId);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          return parsed;
        }
      }
    } catch (e) {}
    return null;
  },

  togglePuExpansion(puId) {
    let expanded = [];
    try {
      const raw = localStorage.getItem('masar_expanded_pus');
      if (raw) expanded = JSON.parse(raw);
    } catch (e) {}

    const idx = expanded.indexOf(String(puId));
    if (idx >= 0) {
      expanded.splice(idx, 1);
    } else {
      expanded.push(String(puId));
    }
    localStorage.setItem('masar_expanded_pus', JSON.stringify(expanded));
    this.renderProductionUnitsTree();
  },

  renderProductionUnitsTree() {
    const container = document.getElementById('sidebar-production-units-container');
    if (!container) return;

    const countBadge = document.getElementById('sidebar-pu-count');
    if (countBadge) {
      countBadge.textContent = this.productionUnits.length;
    }

    if (this.productionUnits.length === 0) {
      container.innerHTML = `
        <div class="px-3 py-2 text-[11px] text-gray-400 italic">
          No Production Units provisioned.
          <button onclick="if(window.AdminPortal && AdminPortal.openAddPuModal) { AdminPortal.openAddPuModal(); } else { window.location.href='index.html?view=admin'; }"
                  class="mt-1.5 text-indigo-400 hover:text-indigo-300 font-semibold not-italic block underline cursor-pointer">
            + Add Production Unit
          </button>
        </div>
      `;
      return;
    }

    const urlParams = new URLSearchParams(window.location.search);
    const currentPath = window.location.pathname.split('/').pop() || 'index.html';
    const activePuId = urlParams.get('pu') || sessionStorage.getItem('masar_active_tenant_pu_id') || (this.productionUnits[0] && this.productionUnits[0].id);
    const currentStage = urlParams.get('stage') || '';
    const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();

    const traceLink = document.getElementById('sidebar-traceability-chain-link');
    if (traceLink && activePuId) {
      traceLink.href = `pipeline.html?pu=${encodeURIComponent(activePuId)}`;
      traceLink.onclick = () => sessionStorage.setItem('masar_active_tenant_pu_id', activePuId);
    }

    let expandedPus = [];
    try {
      const raw = localStorage.getItem('masar_expanded_pus');
      if (raw) expandedPus = JSON.parse(raw);
      else if (activePuId) expandedPus = [String(activePuId)];
    } catch (e) {
      if (activePuId) expandedPus = [String(activePuId)];
    }

    container.innerHTML = this.productionUnits.map(pu => {
      const isExpanded = expandedPus.includes(String(pu.id));
      const rawStages = this.stagesByPU[pu.id] || DEFAULT_STAGES;
      
      // Determine parent container keys
      const parentKeys = new Set(rawStages.map(s => (s.parent_stage_key || '').trim()).filter(Boolean));
      // Executable workstations are stages without children
      const executableStages = rawStages.filter(s => !parentKeys.has(s.stage_key));

      // For non-admin: find assigned stages
      let visibleStages = [];
      if (isServerAdmin) {
        const pinnedKeys = this.getPinnedStages(pu.id);
        visibleStages = pinnedKeys 
          ? executableStages.filter(s => pinnedKeys.includes(s.stage_key))
          : executableStages;
      } else {
        const assigned = executableStages.filter(s => this.isStageAssigned(s, pu.id));
        visibleStages = assigned.length > 0 ? assigned : executableStages;
      }

      return `
        <div class="pu-tree-node rounded-lg mb-1">
          <div class="sidebar-item flex items-center justify-between font-bold text-gray-200 cursor-pointer hover:bg-gray-800/80 transition-colors"
               onclick="MasarLayout.togglePuExpansion('${pu.id}')"
               title="${pu.name} (${pu.code})">
            <div class="flex items-center space-x-2 truncate min-w-0">
              <span class="sidebar-icon text-xs">🏭</span>
              <span class="sidebar-label truncate text-[11px] font-semibold">${pu.name || pu.code}</span>
            </div>
            <span class="pu-arrow sidebar-label text-[9px] text-gray-400 transition-transform inline-block ${isExpanded ? 'rotate-90' : ''}">▶</span>
          </div>

          <div id="pu-stages-${pu.id}" class="pu-stages-container space-y-0.5 pl-3 py-0.5 ${isExpanded ? '' : 'hidden'}">
            ${visibleStages.length === 0 ? `
              <div class="px-3 py-1 text-[10px] text-gray-400 italic">No stages provisioned</div>
            ` : visibleStages.map(st => {
              const icon = st.icon || MasarLayout.getStageIcon(st.stage_key);
              const isAssigned = MasarLayout.isStageAssigned(st, pu.id);
              const isStageActive = currentPath === 'stage.html' && String(activePuId) === String(pu.id) && currentStage.toUpperCase() === st.stage_key.toUpperCase();
              return `
                <a href="stage.html?pu=${encodeURIComponent(pu.id)}&stage=${encodeURIComponent(st.stage_key)}"
                   onclick="sessionStorage.setItem('masar_active_tenant_pu_id', '${pu.id}')"
                   class="sidebar-item py-1 text-xs pl-3 ${isStageActive ? 'active' : ''} text-gray-300 hover:text-white flex items-center justify-between"
                   title="${st.name} (${st.stage_key})">
                  <div class="flex items-center space-x-1.5 truncate min-w-0">
                    <span class="sidebar-icon text-xs">${icon}</span>
                    <span class="sidebar-label truncate">${st.name || st.stage_key}</span>
                  </div>
                  ${isAssigned && !isServerAdmin ? `<span class="text-[9px] text-emerald-400" title="Assigned Workstation">●</span>` : ''}
                </a>
              `;
            }).join('')}
          </div>
        </div>
      `;
    }).join('');
  },

  loadCustomization() {
    try {
      const saved = localStorage.getItem('masar_workspace_customization');
      if (saved) {
        const config = JSON.parse(saved);
        this.applyConfig(config);
      }
    } catch (e) {
      console.warn('Customization load error:', e);
    }
  },

  applyConfig(config) {
    if (!config) return;
    if (config.active_theme) {
      document.body.setAttribute('data-theme', config.active_theme);
    }
    if (window.location.pathname.endsWith('index.html') || window.location.pathname.endsWith('/') || window.location.pathname === '') {
      this.applyHubCardVisibility(config);
    }
  },

  applyHubCardVisibility(config) {
    const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
    const visibleCards = config.visible_cards || ['admin', 'dashboard', 'production', 'stock', 'procurement', 'settings'];
    
    const cardMap = {
      'admin': document.getElementById('hub-admin-card'),
      'dashboard': document.querySelector('a[href="dashboard.html"]'),
      'production': document.querySelector('a[href="production.html"]'),
      'stock': document.querySelector('a[href="stock.html"]'),
      'procurement': document.querySelector('a[href="procurement.html"]'),
      'settings': document.getElementById('hub-customization-card') || document.querySelector('a[href="settings.html"]')
    };

    Object.keys(cardMap).forEach(key => {
      const el = cardMap[key];
      if (el) {
        if (key === 'settings' && !isServerAdmin) {
          el.style.display = 'none';
        } else if (key === 'admin' && !isServerAdmin) {
          el.style.display = 'none';
        } else if (visibleCards.includes(key)) {
          el.style.display = '';
        } else {
          el.style.display = 'none';
        }
      }
    });
  },

  injectCustomizerModal() {
    if (document.getElementById('masar-customizer-modal')) return;

    const modal = document.createElement('div');
    modal.id = 'masar-customizer-modal';
    modal.className = 'fixed inset-0 bg-slate-900/60 backdrop-blur-sm z-50 hidden flex items-center justify-center p-4';
    modal.innerHTML = `
      <div class="bg-white rounded-2xl max-w-lg w-full shadow-2xl border border-gray-200 overflow-hidden flex flex-col max-h-[90vh]">
        <!-- Modal Header -->
        <div class="p-5 border-b border-gray-200 bg-slate-900 text-white flex items-center justify-between">
          <div class="flex items-center space-x-2">
            <span class="text-xl">🎨</span>
            <div>
              <h3 class="font-bold text-sm">Workspace Customizer</h3>
              <p class="text-[11px] text-gray-400">Pin stages under Production Units & customize workspace</p>
            </div>
          </div>
          <button onclick="MasarLayout.closeCustomizer()" class="text-gray-400 hover:text-white text-lg font-bold">✕</button>
        </div>

        <!-- Modal Body -->
        <div class="p-5 overflow-y-auto space-y-5 text-xs flex-1">
          <!-- Pin Stages under Production Units Section -->
          <div class="space-y-2">
            <div class="flex items-center justify-between">
              <label class="font-bold text-gray-800 uppercase text-[10px] tracking-wider block">
                📌 Pin Stages under Production Units
              </label>
              <span class="text-[10px] text-gray-500">Visible in left workspace</span>
            </div>
            <p class="text-[11px] text-gray-500">
              Select which stages appear under each Production Unit in the left sidebar. By default, all operational stages are reachable.
            </p>
            <div id="customizer-pu-pinning-container" class="space-y-3 pt-1">
              <!-- Rendered dynamically per Production Unit -->
            </div>
          </div>

          <!-- Visible Cards Configuration -->
          <div class="space-y-2 pt-2 border-t border-gray-100">
            <label class="font-bold text-gray-800 uppercase text-[10px] tracking-wider block">
              🎛️ Main Hub Cards Visibility
            </label>
            <div class="grid grid-cols-2 gap-2" id="customizer-cards-toggles">
              <label class="customizer-card-pill cursor-pointer">
                <span class="font-medium text-gray-800">👑 Line Admin</span>
                <input type="checkbox" id="card-toggle-admin" class="rounded text-indigo-600">
              </label>
              <label class="customizer-card-pill cursor-pointer">
                <span class="font-medium text-gray-800">📊 Dashboard</span>
                <input type="checkbox" id="card-toggle-dashboard" class="rounded text-indigo-600" checked>
              </label>
              <label class="customizer-card-pill cursor-pointer">
                <span class="font-medium text-gray-800">🏭 Production Status</span>
                <input type="checkbox" id="card-toggle-production" class="rounded text-indigo-600" checked>
              </label>
              <label class="customizer-card-pill cursor-pointer">
                <span class="font-medium text-gray-800">📦 Cleanroom Stock</span>
                <input type="checkbox" id="card-toggle-stock" class="rounded text-indigo-600" checked>
              </label>
              <label class="customizer-card-pill cursor-pointer">
                <span class="font-medium text-gray-800">📑 Procurement</span>
                <input type="checkbox" id="card-toggle-procurement" class="rounded text-indigo-600" checked>
              </label>
              <label class="customizer-card-pill cursor-pointer">
                <span class="font-medium text-gray-800">⚙️ Customization</span>
                <input type="checkbox" id="card-toggle-settings" class="rounded text-indigo-600" checked>
              </label>
            </div>
          </div>

          <!-- Theme Accent -->
          <div class="space-y-2 pt-2 border-t border-gray-100">
            <label class="font-bold text-gray-800 uppercase text-[10px] tracking-wider block">
              ✨ Accent Theme
            </label>
            <select id="customizer-theme-select" class="w-full border border-gray-300 rounded-lg p-2 font-medium bg-white text-xs">
              <option value="dark-slate">Dark Slate (Masar Default)</option>
              <option value="emerald-tech">Emerald Tech (Cleanroom Style)</option>
              <option value="indigo-enterprise">Indigo Enterprise</option>
              <option value="cyber-amber">Cyber Amber</option>
            </select>
          </div>
        </div>

        <!-- Modal Footer -->
        <div class="p-4 bg-gray-50 border-t border-gray-200 flex justify-end space-x-2">
          <button onclick="MasarLayout.closeCustomizer()" class="px-4 py-2 border border-gray-300 bg-white hover:bg-gray-100 font-semibold rounded-lg text-gray-700 text-xs">
            Cancel
          </button>
          <button onclick="MasarLayout.saveWorkspaceCustomization()" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white font-bold rounded-lg text-xs transition-colors shadow-sm">
            Save Preferences
          </button>
        </div>
      </div>
    `;

    document.body.appendChild(modal);
  },

  selectAllStagesForPu(puId) {
    document.querySelectorAll(`input[name="pin_stage_${puId}"]`).forEach(cb => {
      cb.checked = true;
    });
  },

  clearAllStagesForPu(puId) {
    document.querySelectorAll(`input[name="pin_stage_${puId}"]`).forEach(cb => {
      cb.checked = false;
    });
  },

  openCustomizer() {
    const modal = document.getElementById('masar-customizer-modal');
    if (!modal) return;

    let config = {};
    try {
      const saved = localStorage.getItem('masar_workspace_customization');
      if (saved) config = JSON.parse(saved);
    } catch (e) {}

    const visibleCards = config.visible_cards || ['admin', 'dashboard', 'production', 'stock', 'procurement', 'settings'];
    ['admin', 'dashboard', 'production', 'stock', 'procurement', 'settings'].forEach(id => {
      const cb = document.getElementById(`card-toggle-${id}`);
      if (cb) cb.checked = visibleCards.includes(id);
    });

    const themeSelect = document.getElementById('customizer-theme-select');
    if (themeSelect && config.active_theme) {
      themeSelect.value = config.active_theme;
    }

    // Populate PU Stage Pinning UI
    const puContainer = document.getElementById('customizer-pu-pinning-container');
    if (puContainer) {
      if (!this.productionUnits || this.productionUnits.length === 0) {
        puContainer.innerHTML = `<p class="text-gray-400 italic text-[11px] py-2">No Production Units found.</p>`;
      } else {
        puContainer.innerHTML = this.productionUnits.map(pu => {
          const pinned = this.getPinnedStages(pu.id);
          return `
            <div class="border border-gray-200 rounded-xl p-3 bg-slate-50/70 space-y-2">
              <div class="flex items-center justify-between">
                <span class="font-bold text-gray-800 text-xs flex items-center space-x-1.5">
                  <span>🏭</span><span>${pu.name || pu.code} (${pu.code})</span>
                </span>
                <div class="flex items-center space-x-2 text-[10px]">
                  <button type="button" onclick="MasarLayout.selectAllStagesForPu('${pu.id}')" class="text-indigo-600 hover:underline font-semibold">Select All</button>
                  <span class="text-gray-300">|</span>
                  <button type="button" onclick="MasarLayout.clearAllStagesForPu('${pu.id}')" class="text-gray-500 hover:underline">Clear</button>
                </div>
              </div>
              <div class="grid grid-cols-2 gap-1.5 pt-1">
                ${DEFAULT_STAGES.map(st => `
                  <label class="flex items-center space-x-2 px-2.5 py-1.5 bg-white border border-gray-200 rounded-lg cursor-pointer hover:bg-indigo-50/50 transition-colors text-[11px]">
                    <input type="checkbox" name="pin_stage_${pu.id}" value="${st.stage_key}"
                           class="rounded text-indigo-600 focus:ring-indigo-500"
                           ${pinned.includes(st.stage_key) ? 'checked' : ''}>
                    <span>${st.icon}</span>
                    <span class="font-medium text-gray-700">${st.name}</span>
                  </label>
                `).join('')}
              </div>
            </div>
          `;
        }).join('');
      }
    }

    modal.classList.remove('hidden');
  },

  closeCustomizer() {
    const modal = document.getElementById('masar-customizer-modal');
    if (modal) modal.classList.add('hidden');
  },

  saveWorkspaceCustomization() {
    // 1. Save Hub cards visibility
    const visibleCards = [];
    ['admin', 'dashboard', 'production', 'stock', 'procurement', 'settings'].forEach(id => {
      const cb = document.getElementById(`card-toggle-${id}`);
      if (cb && cb.checked) visibleCards.push(id);
    });

    // 2. Save active theme
    const themeSelect = document.getElementById('customizer-theme-select');
    const activeTheme = themeSelect ? themeSelect.value : 'dark-slate';

    const layoutConfig = {
      visible_cards: visibleCards,
      active_theme: activeTheme,
      sidebar_collapsed: localStorage.getItem('masar_sidebar_collapsed') === 'true'
    };

    localStorage.setItem('masar_workspace_customization', JSON.stringify(layoutConfig));
    this.applyConfig(layoutConfig);

    // 3. Save pinned stages per Production Unit
    if (this.productionUnits && this.productionUnits.length > 0) {
      this.productionUnits.forEach(pu => {
        const checkedStages = Array.from(document.querySelectorAll(`input[name="pin_stage_${pu.id}"]:checked`))
          .map(cb => cb.value);
        localStorage.setItem(`masar_pinned_stages_${pu.id}`, JSON.stringify(checkedStages));
      });
    }

    // Immediately re-render sidebar tree to reflect changes
    this.renderProductionUnitsTree();
    this.closeCustomizer();
  },

  injectChangePasswordModal() {
    if (document.getElementById('modal-change-password')) return;
    const div = document.createElement('div');
    div.id = 'modal-change-password';
    div.className = 'hidden fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4';
    div.innerHTML = `
      <div class="bg-white rounded-2xl max-w-md w-full shadow-2xl p-6 border border-gray-100 text-gray-800">
        <div class="flex items-center justify-between mb-3">
          <h3 class="text-base font-bold text-gray-900 flex items-center space-x-2">
            <span>🔑</span><span>Change Password</span>
          </h3>
          <button type="button" onclick="MasarLayout.closeChangePasswordModal()" class="text-gray-400 hover:text-gray-600 text-lg font-bold">✕</button>
        </div>
        <p class="text-xs text-gray-500 mb-4">
          Update your account password. Other active sessions will be signed out automatically.
        </p>

        <div id="chgpass-error" class="hidden mb-3 p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 text-xs font-semibold"></div>
        <div id="chgpass-success" class="hidden mb-3 p-2.5 bg-emerald-50 border border-emerald-200 rounded-lg text-emerald-700 text-xs font-semibold"></div>

        <form onsubmit="MasarLayout.handleChangePasswordSubmit(event)" class="space-y-3.5">
          <div>
            <label class="block text-xs font-bold text-gray-700 mb-1" for="chgpass-current">Current Password *</label>
            <input type="password" id="chgpass-current" required autocomplete="current-password"
                   placeholder="Enter current password"
                   class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500">
          </div>
          <div>
            <label class="block text-xs font-bold text-gray-700 mb-1" for="chgpass-new">New Password * <span class="text-[10px] font-normal text-gray-400">(min 8 chars)</span></label>
            <input type="password" id="chgpass-new" required minlength="8" autocomplete="new-password"
                   placeholder="Enter new password"
                   class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500">
          </div>
          <div>
            <label class="block text-xs font-bold text-gray-700 mb-1" for="chgpass-confirm">Confirm New Password *</label>
            <input type="password" id="chgpass-confirm" required minlength="8" autocomplete="new-password"
                   placeholder="Re-enter new password"
                   class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500">
          </div>
          <div class="flex items-center justify-end space-x-2 pt-3 border-t border-gray-100">
            <button type="button" onclick="MasarLayout.closeChangePasswordModal()" class="px-4 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-600 hover:bg-gray-50">Cancel</button>
            <button type="submit" id="chgpass-submit-btn" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm">
              Update Password
            </button>
          </div>
        </form>
      </div>
    `;
    document.body.appendChild(div);
  },

  openChangePasswordModal() {
    this.injectChangePasswordModal();
    const modal = document.getElementById('modal-change-password');
    if (!modal) return;
    ['chgpass-current', 'chgpass-new', 'chgpass-confirm'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = '';
    });
    const errEl = document.getElementById('chgpass-error');
    const okEl = document.getElementById('chgpass-success');
    if (errEl) { errEl.textContent = ''; errEl.classList.add('hidden'); }
    if (okEl) { okEl.textContent = ''; okEl.classList.add('hidden'); }
    modal.classList.remove('hidden');
    const curInp = document.getElementById('chgpass-current');
    if (curInp) setTimeout(() => curInp.focus(), 50);
  },

  closeChangePasswordModal() {
    const modal = document.getElementById('modal-change-password');
    if (modal) modal.classList.add('hidden');
  },

  async handleChangePasswordSubmit(e) {
    if (e) e.preventDefault();
    const curPass = document.getElementById('chgpass-current')?.value || '';
    const newPass = document.getElementById('chgpass-new')?.value || '';
    const confirmPass = document.getElementById('chgpass-confirm')?.value || '';
    const errEl = document.getElementById('chgpass-error');
    const okEl = document.getElementById('chgpass-success');
    const btn = document.getElementById('chgpass-submit-btn');

    if (errEl) errEl.classList.add('hidden');
    if (okEl) okEl.classList.add('hidden');

    if (newPass.trim().length < 8) {
      if (errEl) { errEl.textContent = 'New password must be at least 8 characters long.'; errEl.classList.remove('hidden'); }
      return;
    }
    if (newPass !== confirmPass) {
      if (errEl) { errEl.textContent = 'New password and confirmation do not match.'; errEl.classList.remove('hidden'); }
      return;
    }

    if (btn) { btn.disabled = true; btn.textContent = 'Updating...'; }
    try {
      const fn = (typeof AuthAPI !== 'undefined' && AuthAPI.changePassword)
        ? AuthAPI.changePassword(curPass, newPass, confirmPass)
        : apiFetch('/auth/change-password', { method: 'POST', body: { current_password: curPass, new_password: newPass, confirm_password: confirmPass } });
      const res = await fn;
      if (okEl) {
        okEl.textContent = res.message || 'Password changed successfully.';
        okEl.classList.remove('hidden');
      }
      if (typeof showToast === 'function') {
        showToast(res.message || 'Password changed successfully.', 'success');
      }
      setTimeout(() => this.closeChangePasswordModal(), 900);
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message || 'Failed to change password.';
        errEl.classList.remove('hidden');
      }
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Update Password'; }
    }
  }
};

// Initialize Layout on DOM ready
document.addEventListener('DOMContentLoaded', () => {
  MasarLayout.init();
});
