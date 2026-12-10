/**
 * Masar Manufacturing Platform - Traceability Chain Page
 * Displays square cards in 4 columns for sequential manufacturing units
 */

const PipelinePage = {
  currentPU: null,
  stages: [],
  users: [],

  init: async function() {
    const token = localStorage.getItem('masar_token');
    if (!token) {
      window.location.href = 'index.html';
      return;
    }

    this.updateUserHeader();

    try {
      await this.resolveActivePU();
      if (!this.currentPU) {
        showToast('No active Production Unit selected. Redirecting to hub...', 'error');
        setTimeout(() => { window.location.href = 'index.html'; }, 1500);
        return;
      }

      await this.loadPipelineData();
    } catch (err) {
      console.error('Initialization error:', err);
      const grid = document.getElementById('pipeline-stages-grid');
      if (grid) {
        grid.innerHTML = `
          <div class="col-span-full p-8 bg-rose-50 border border-rose-200 rounded-2xl text-center text-rose-700 text-xs">
            <strong>Failed to initialize Traceability Chain:</strong> ${err.message}
            <div class="mt-3">
              <button onclick="PipelinePage.loadPipelineData()" class="px-4 py-1.5 bg-rose-600 text-white rounded-lg font-bold">Retry</button>
            </div>
          </div>
        `;
      }
    }
  },

  updateUserHeader: function() {
    const name = localStorage.getItem('masar_user_full_name') || 'Admin User';
    const isServerAdmin = localStorage.getItem('masar_user_is_server_admin') === 'true' || 
                          localStorage.getItem('masar_is_server_admin') === 'true' ||
                          (typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin());
    const nameEl = document.getElementById('header-user-name');
    const roleEl = document.getElementById('header-user-role');
    if (nameEl) nameEl.textContent = name;
    if (roleEl) roleEl.textContent = isServerAdmin ? '(Server Admin)' : '(Operator)';
  },

  signOut: function() {
    localStorage.removeItem('masar_token');
    localStorage.removeItem('masar_user');
    localStorage.removeItem('masar_user_email');
    localStorage.removeItem('masar_user_full_name');
    localStorage.removeItem('masar_user_roles');
    localStorage.removeItem('masar_user_is_server_admin');
    sessionStorage.removeItem('masar_active_tenant_pu_id');
    window.location.href = 'index.html';
  },

  resolveActivePU: async function() {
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
    if (this.currentPU.name) {
      sessionStorage.setItem('masar_active_pu_name', this.currentPU.name);
    }
    this.renderHeaderCard();
  },

  renderHeaderCard: function() {
    if (!this.currentPU) return;
    const puNameEl = document.getElementById('pipeline-pu-name');
    const puCodeEl = document.getElementById('pipeline-pu-code');
    const heroCard = document.getElementById('pipeline-hero-card');
    if (puNameEl) puNameEl.textContent = this.currentPU.name || this.currentPU.code || 'Production Unit';
    if (puCodeEl) puCodeEl.textContent = this.currentPU.code || '--';
    if (heroCard) {
      heroCard.title = this.currentPU.description || `${this.currentPU.name} (${this.currentPU.code})`;
    }
    document.title = `${this.currentPU.name || 'Traceability Chain'} - Masar Manufacturing`;
  },

  isAdmin: function() {
    return localStorage.getItem('masar_user_is_server_admin') === 'true' || 
           localStorage.getItem('masar_is_server_admin') === 'true' ||
           (typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin());
  },

  loadPipelineData: async function() {
    const grid = document.getElementById('pipeline-stages-grid');
    if (!grid) return;

    try {
      const [stagesResp, usersResp] = await Promise.all([
        AuthAPI.listPipelineStages(this.currentPU.id, "CHAIN"),
        AuthAPI.listPUUsers(this.currentPU.id).catch(() => ({ users: [] }))
      ]);

      this.allStages = stagesResp.stages || [];
      let chainStages = this.allStages.filter(s => !s.parent_stage_key && !s.is_subassembly);
      if (chainStages.length === 0) {
        chainStages = this.allStages.filter(s => !s.assembly_type || s.assembly_type === 'CHAIN');
      }
      this.stages = chainStages.sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));
      this.users = usersResp.users || [];

      const countEl = document.getElementById('pipeline-stage-count');
      if (countEl) {
        countEl.textContent = `${this.stages.length} ${this.stages.length === 1 ? 'Unit' : 'Units'}`;
      }

      this.renderStagesGrid();
    } catch (err) {
      grid.innerHTML = `
        <div class="col-span-full p-8 bg-rose-50 border border-rose-200 rounded-2xl text-center text-rose-700 text-xs">
          <strong>Failed to load Traceability Chain units:</strong> ${err.message}
          <div class="mt-3">
            <button onclick="PipelinePage.loadPipelineData()" class="px-4 py-1.5 bg-rose-600 text-white rounded-lg font-bold">Retry</button>
          </div>
        </div>
      `;
    }
  },

  _escapeAttr: function(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  },

  renderStagesGrid: function() {
    const grid = document.getElementById('pipeline-stages-grid');
    if (!grid) return;

    if (this.stages.length === 0) {
      grid.innerHTML = `
        <div class="col-span-full py-16 text-center text-gray-500 bg-white rounded-2xl border border-gray-200">
          <div class="text-3xl mb-2">⛓️</div>
          <h3 class="text-sm font-bold text-gray-800">No Traceability Units Initialized</h3>
          <p class="text-xs text-gray-500 mt-1 max-w-sm mx-auto">
            Traceability Chain units are automatically seeded on production unit creation.
          </p>
        </div>
      `;
      return;
    }

    grid.innerHTML = this.stages.map((st, idx) => {
      const isBuild = st.stage_key === 'BUILD' || st.assembly_type === 'BUILD_UNIT' || (this.stages.some(s => s.parent_stage_key === st.stage_key)) || st.stage_key.includes('BUILD') || (st.name && st.name.toLowerCase().includes('build'));
      const isAssembly = st.stage_key === 'ASSEMBLY';
      const descTooltip = this._escapeAttr(st.description || `${st.name} (${st.stage_key})`);

      const stageUsers = this.users.filter(u =>
        (u.roles || []).some(r => {
          const roleStr = typeof r === 'string' ? r : (r && r.role ? r.role : '');
          return roleStr.includes(`:${st.stage_key}`);
        })
      );

      const bomCount = (st.input_items && Array.isArray(st.input_items)) ? st.input_items.length : 0;
      const bomBadge = isAssembly || isBuild
        ? ''
        : `<span class="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold bg-blue-50 text-blue-700 border border-blue-200">📦 ${bomCount} BoM Item(s)</span>`;

      // Check if this parent stage has child sub-units (e.g. INCOMING_INSPECTION, SUBASSEMBLY, INVENTORY, or any future composite unit)
      const subStages = (this.allStages || []).filter(s => s.parent_stage_key === st.stage_key);
      if (subStages.length > 0) {
        return `
          <div onclick="PipelinePage.openStageDetail('${st.stage_key}')"
               title="${descTooltip}"
               class="min-h-[172px] h-full bg-white border-2 border-blue-300 hover:border-blue-500 rounded-xl p-4 shadow-sm hover:shadow-md transition-all cursor-pointer group flex flex-col justify-between gap-3">
            <div>
              <div class="flex items-center justify-between mb-2.5">
                <span class="w-7 h-7 rounded-lg bg-blue-600 text-white font-mono text-[11px] font-black flex items-center justify-center shadow-xs">
                  ${st.sequence_num || (idx + 1)}
                </span>
                <span class="px-2 py-0.5 rounded font-mono text-[10px] font-black bg-blue-100 text-blue-900 border border-blue-300 uppercase">
                  ${this._escapeAttr(st.stage_key)}
                </span>
              </div>

              <h3 class="text-sm font-extrabold text-gray-900 group-hover:text-blue-700 transition-colors leading-snug">
                ${this._escapeAttr(st.name)}
              </h3>
            </div>

            <div class="pt-2.5 border-t border-blue-200/70 space-y-1.5">
              <div class="text-[10px] font-bold uppercase tracking-wider text-blue-800">
                Sub-units (${subStages.length}):
              </div>
              <div class="grid grid-cols-2 gap-1.5 max-h-28 overflow-y-auto pr-0.5">
                ${subStages.map(sub => {
                  const isAssigned = !this.isAdmin() && ((localStorage.getItem('masar_user_roles') || '').includes(sub.stage_key));
                  const subTooltip = this._escapeAttr(sub.description ? `${sub.name} (${sub.stage_key}) — ${sub.description}` : `${sub.name} (${sub.stage_key})`);
                  return `
                    <button type="button"
                            onclick="event.stopPropagation(); PipelinePage.openStageDetail('${sub.stage_key}')"
                            class="px-2 py-1 bg-blue-50 hover:bg-blue-100 text-blue-800 border border-blue-200 rounded-md text-[10px] font-bold transition-all text-center truncate relative"
                            title="${subTooltip}">
                      ${isAssigned ? '<span class="text-emerald-500 mr-0.5">●</span>' : ''}${this._escapeAttr(sub.stage_key)}
                    </button>
                  `;
                }).join('')}
              </div>
            </div>
          </div>
        `;
      }

      if (isBuild) {
        // Special BUILD Card
        return `
          <div onclick="PipelinePage.openBuildPage()"
               title="${descTooltip}"
               class="min-h-[172px] h-full bg-white border-2 border-amber-300 hover:border-amber-500 rounded-xl p-4 shadow-sm hover:shadow-md transition-all cursor-pointer group flex flex-col justify-between gap-3">
            <div>
              <div class="flex items-center justify-between mb-2.5">
                <span class="w-7 h-7 rounded-lg bg-amber-500 text-slate-950 font-mono text-[11px] font-black flex items-center justify-center shadow-xs">
                  ${st.sequence_num || 4}
                </span>
                <span class="px-2 py-0.5 rounded font-mono text-[10px] font-black bg-amber-100 text-amber-900 border border-amber-300 uppercase">
                  ${this._escapeAttr(st.stage_key)}
                </span>
              </div>

              <h3 class="text-sm font-extrabold text-gray-900 group-hover:text-amber-700 transition-colors leading-snug">
                ${this._escapeAttr(st.name)}
              </h3>
            </div>

            <div class="pt-2.5 border-t border-amber-200/70">
              <div class="flex items-center justify-between text-xs font-bold text-amber-700 group-hover:text-amber-900">
                <span>Explore Sub-units</span>
                <span class="transform group-hover:translate-x-1 transition-transform">→</span>
              </div>
            </div>
          </div>
        `;
      }

      if (isAssembly) {
        // Special ASSEMBLY Card
        return `
          <div onclick="PipelinePage.openAssemblyPage()"
               title="${descTooltip}"
               class="min-h-[172px] h-full bg-white border-2 border-amber-300 hover:border-amber-500 rounded-xl p-4 shadow-sm hover:shadow-md transition-all cursor-pointer group flex flex-col justify-between gap-3">
            <div>
              <div class="flex items-center justify-between mb-2.5">
                <span class="w-7 h-7 rounded-lg bg-amber-500 text-slate-950 font-mono text-[11px] font-black flex items-center justify-center shadow-xs">
                  ${st.sequence_num || 4}
                </span>
                <span class="px-2 py-0.5 rounded font-mono text-[10px] font-black bg-amber-100 text-amber-900 border border-amber-300 uppercase">
                  ASSEMBLY
                </span>
              </div>

              <h3 class="text-sm font-extrabold text-gray-900 group-hover:text-amber-700 transition-colors leading-snug">
                ${this._escapeAttr(st.name)}
              </h3>
            </div>

            <div class="pt-2.5 border-t border-amber-200/70 space-y-2">
              <div class="text-[10px] font-bold uppercase tracking-wider text-amber-800">
                Select Assembly System:
              </div>
              <div class="grid grid-cols-2 gap-1.5">
                <button type="button"
                        onclick="event.stopPropagation(); PipelinePage.openAssemblyPage('RECEIVER')"
                        class="px-2 py-1.5 bg-gradient-to-r from-teal-500 to-emerald-600 hover:from-teal-600 hover:to-emerald-700 text-white rounded-lg text-[11px] font-bold shadow-xs transition-all flex items-center justify-center space-x-1">
                  <span>📡</span><span>Receiver</span>
                </button>
                <button type="button"
                        onclick="event.stopPropagation(); PipelinePage.openAssemblyPage('SOURCE')"
                        class="px-2 py-1.5 bg-gradient-to-r from-indigo-500 to-purple-600 hover:from-indigo-600 hover:to-purple-700 text-white rounded-lg text-[11px] font-bold shadow-xs transition-all flex items-center justify-center space-x-1">
                  <span>💡</span><span>Source</span>
                </button>
              </div>
            </div>
          </div>
        `;
      }

      // Standard Traceability Unit Card
      return `
        <div onclick="PipelinePage.openStageDetail('${st.stage_key}')"
             title="${descTooltip}"
             class="min-h-[172px] h-full bg-white border-2 border-gray-200 hover:border-indigo-500 rounded-xl p-4 shadow-sm hover:shadow-md transition-all cursor-pointer group flex flex-col justify-between gap-3">
          <div>
            <div class="flex items-center justify-between mb-2.5">
              <span class="w-7 h-7 rounded-lg bg-slate-900 text-emerald-300 font-mono text-[11px] font-black flex items-center justify-center shadow-xs">
                ${st.sequence_num || (idx + 1)}
              </span>
              <span class="px-2 py-0.5 rounded font-mono text-[10px] font-bold bg-slate-100 text-slate-700 border border-slate-200 uppercase">
                ${this._escapeAttr(st.stage_key)}
              </span>
            </div>

            <h3 class="text-sm font-extrabold text-gray-900 group-hover:text-indigo-600 transition-colors leading-snug">
              ${this._escapeAttr(st.name)}
            </h3>
          </div>

          <div class="pt-2.5 border-t border-gray-100 space-y-2">
            <div class="flex flex-wrap items-center gap-1.5">
              ${bomBadge}
              <span class="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold bg-indigo-50 text-indigo-700 border border-indigo-200">
                👥 ${stageUsers.length}
              </span>
            </div>
            <div class="flex items-center justify-between text-xs font-bold text-indigo-600 group-hover:text-indigo-800">
              <span>${this.isAdmin() ? 'View Stage Status' : 'Open Stage'}</span>
              <span class="transform group-hover:translate-x-1 transition-transform">→</span>
            </div>
          </div>
        </div>
      `;
    }).join('');
  },

  openBuildPage: function() {
    if (!this.currentPU) return;
    window.location.href = `build.html?pu=${encodeURIComponent(this.currentPU.id)}`;
  },

  openAssemblyPage: function(type) {
    if (!this.currentPU) return;
    const url = type 
      ? `assembly.html?pu=${encodeURIComponent(this.currentPU.id)}&type=${encodeURIComponent(type)}`
      : `assembly.html?pu=${encodeURIComponent(this.currentPU.id)}`;
    window.location.href = url;
  },

  openStageDetail: function(stageKey) {
    if (!this.currentPU || !stageKey) return;
    const foundStage = (this.allStages || this.stages || []).find(s => s.stage_key === stageKey);
    const hasSubStages = (this.allStages || []).some(s => s.parent_stage_key === stageKey);
    const isBuild = !hasSubStages && foundStage && (foundStage.stage_key === 'BUILD' || foundStage.assembly_type === 'BUILD_UNIT');
    if (isBuild) {
      this.openBuildPage();
      return;
    }
    if (stageKey === 'ASSEMBLY') {
      this.openAssemblyPage();
      return;
    }
    window.location.href = `stage.html?stage=${encodeURIComponent(stageKey)}&pu=${encodeURIComponent(this.currentPU.id)}`;
  }
};
