/*
 * Masar Main Hub Card Loader
 * Loads live metrics concurrently for the core dashboard cards and operator assigned workstations
 */

async function renderAssignedWorkstations() {
  const container = document.getElementById('section-my-assigned-workstations');
  if (!container) return;

  let user = typeof AuthState !== 'undefined' ? AuthState.getUser() : null;
  const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();

  // Always refresh user profile from backend to ensure live stage assignments
  if (!isServerAdmin && typeof AuthState !== 'undefined' && AuthState.refreshUser) {
    user = (await AuthState.refreshUser()) || user;
  }

  let activePUId = sessionStorage.getItem('masar_active_tenant_pu_id') || '';
  if (!activePUId && user && user.roles && user.roles.length > 0) {
    const puFromRole = user.roles.find(r => r && r.production_unit_id)?.production_unit_id;
    if (puFromRole) {
      activePUId = String(puFromRole);
      sessionStorage.setItem('masar_active_tenant_pu_id', activePUId);
    }
  }
  if (!activePUId && typeof AdminPortal !== 'undefined' && AdminPortal.getActiveTenantPU) {
    const pu = AdminPortal.getActiveTenantPU();
    if (pu && pu.id) {
      activePUId = String(pu.id);
      sessionStorage.setItem('masar_active_tenant_pu_id', activePUId);
    }
  }

  try {
    // 1. Fetch dashboard metrics (which includes stages_status accumulator)
    const dashRes = await CardAPI.getDashboard(activePUId).catch(() => null);
    let stages = (dashRes && dashRes.data && dashRes.data.stages_status) || [];

    // Fallback: If stages_status is empty, fetch stages directly from pipeline stages API
    if (stages.length === 0 && typeof AuthAPI !== 'undefined' && AuthAPI.listPipelineStages) {
      const puToFetch = activePUId || (user && user.roles && user.roles[0] && user.roles[0].production_unit_id);
      if (puToFetch) {
        const stageResp = await AuthAPI.listPipelineStages(puToFetch).catch(() => ({ stages: [] }));
        if (stageResp && stageResp.stages && stageResp.stages.length > 0) {
          stages = stageResp.stages.map(s => ({
            stage_key: s.stage_key,
            name: s.name,
            sequence_num: s.sequence_num,
            parent_stage_key: s.parent_stage_key || '',
            is_subassembly: !!s.is_subassembly,
            wip_units_count: 0,
            completed_units_count: 0,
            faulty_count: 0,
            health_status: 'NOMINAL',
            active_operators_count: 1
          }));
        }
      }
    }

    if (stages.length === 0) {
      container.innerHTML = '';
      container.classList.add('hidden');
      return;
    }

    container.classList.remove('hidden');

    // 2. Extract user roles (filtered by active PU if specified)
    const rawRoles = (user && user.roles) || [];
    const activePUIdNorm = String(activePUId || '').toLowerCase().trim();
    let relevantRoles = rawRoles.filter(r => {
      if (!r) return false;
      const rPuId = typeof r === 'object' ? String(r.production_unit_id || '').toLowerCase().trim() : '';
      return !rPuId || !activePUIdNorm || rPuId === activePUIdNorm;
    });
    if (relevantRoles.length === 0 && rawRoles.length > 0) {
      relevantRoles = rawRoles;
    }
    const roleStrings = relevantRoles.map(r => (typeof r === 'string' ? r : (r.role || '')));

    function evaluateStageAssignment(stage) {
      if (isServerAdmin) {
        return { assigned: true, roleLabel: 'Server Admin', isDirect: true };
      }

      const stageKeyUpper = (stage.stage_key || '').toUpperCase();
      const parentKeyUpper = (stage.parent_stage_key || '').toUpperCase();
      const normStageKey = stageKeyUpper.replace(/_/g, '-');
      const normParentKey = parentKeyUpper.replace(/_/g, '-');

      for (const r of roleStrings) {
        if (!r) continue;
        const rUpper = r.toUpperCase();
        const rolePart = r.includes(':') ? (r.split(':')[0] || 'Operator') : 'Operator';
        const unitPart = r.includes(':') ? r.split(':').slice(1).join(':').toUpperCase() : rUpper;
        const normUnitPart = unitPart.replace(/_/g, '-');

        // Direct match: e.g. "Operator:ITP-01", "ITP-01", "Operator:RECEIVE", "RECEIVE"
        if (unitPart === stageKeyUpper || normUnitPart === normStageKey || 
            unitPart.endsWith('.' + stageKeyUpper) || normUnitPart.endsWith('.' + normStageKey) || 
            (parentKeyUpper && (unitPart === `${parentKeyUpper}.${stageKeyUpper}` || normUnitPart === `${normParentKey}.${normStageKey}`))) {
          return { assigned: true, roleLabel: rolePart, isDirect: true };
        }
        // Match inventory.verify&store or VERIFY_STORE aliases
        if (stageKeyUpper === 'VERIFY_STORE' && (unitPart.includes('VERIFY') || unitPart.includes('STORE') || unitPart.includes('INSPECT'))) {
          return { assigned: true, roleLabel: rolePart, isDirect: true };
        }
        // Inherited match: e.g. role "Operator:INCOMING_INSPECTION" covers child stage "ITP-01"
        if (parentKeyUpper && (unitPart === parentKeyUpper || normUnitPart === normParentKey || 
            unitPart.endsWith('.' + parentKeyUpper) || normUnitPart.endsWith('.' + normParentKey))) {
          return { assigned: true, roleLabel: rolePart, isDirect: true };
        }
        // Substring / suffix match
        if (rUpper.includes(`:${stageKeyUpper}`) || rUpper.replace(/_/g, '-').includes(`:${normStageKey}`) || 
            (parentKeyUpper && (rUpper.includes(`:${parentKeyUpper}`) || rUpper.replace(/_/g, '-').includes(`:${normParentKey}`)))) {
          return { assigned: true, roleLabel: rolePart, isDirect: true };
        }
        // If role is scoped to a specific stage (contains ':'), do not leak into other stages via loose string matching
        if (r.includes(':')) {
          continue;
        }
        const rLower = r.toLowerCase();
        const kLower = stage.stage_key.toLowerCase();
        if (rLower.includes('admin') || rLower.includes('lead') || rLower.includes('manager')) {
          return { assigned: true, roleLabel: r, isDirect: true };
        }
        if ((rLower.includes('qa') || rLower.includes('inspect')) && (kLower.includes('inspect') || kLower.includes('test') || kLower.includes('qa'))) {
          return { assigned: true, roleLabel: 'QA Inspector', isDirect: true };
        }
        if ((rLower.includes('assembly') || rLower.includes('build')) && (kLower.includes('build') || stage.is_subassembly || kLower.includes('assemble'))) {
          return { assigned: true, roleLabel: 'Assembly Operator', isDirect: true };
        }
        if ((rLower.includes('inventory') || rLower.includes('store') || rLower.includes('cleanroom')) && (kLower.includes('receive') || kLower.includes('store') || kLower.includes('stock') || kLower.includes('inventory'))) {
          return { assigned: true, roleLabel: 'Cleanroom Specialist', isDirect: true };
        }
        if (rLower.includes('pack') && (kLower.includes('pack') || kLower.includes('ship') || kLower.includes('release'))) {
          return { assigned: true, roleLabel: 'Packaging Specialist', isDirect: true };
        }
        if (rLower === 'operator' || rLower === 'cleanroom operator' || rLower === 'line operator') {
          return { assigned: true, roleLabel: 'Operator', isDirect: false };
        }
      }

      return { assigned: false, roleLabel: null, isDirect: false };
    }

    // 3. Identify parent container stages (stages that have child sub-units, e.g. INVENTORY, BUILD).
    // Operators and execution consoles work strictly at actual sub-units or leaf units, not parent categories.
    const parentStageKeys = new Set(
      stages.map(s => (s.parent_stage_key || '').trim()).filter(Boolean)
    );

    // Only actual sub-units or leaf stages without children are executable workstations
    const executableStages = stages.filter(st => !parentStageKeys.has(st.stage_key));

    const matchedStages = [];
    executableStages.forEach(st => {
      const evalResult = evaluateStageAssignment(st);
      if (evalResult.assigned) {
        matchedStages.push({ ...st, roleLabel: evalResult.roleLabel, isDirect: evalResult.isDirect });
      }
    });

    // If server admin, show all executable stages. If non-admin, strictly show ONLY matchedStages (assigned stages).
    const stagesToDisplay = isServerAdmin 
      ? executableStages.map(s => ({ ...s, roleLabel: 'Server Admin', isDirect: true }))
      : matchedStages;

    if (!isServerAdmin && stagesToDisplay.length === 0) {
      container.innerHTML = `
        <div class="bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 border border-indigo-900/60 rounded-xl p-6 text-white shadow-lg">
          <div class="flex items-center space-x-2 pb-4 border-b border-indigo-800/50">
            <span class="px-2.5 py-0.5 bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 rounded text-[11px] font-bold font-mono uppercase tracking-wider">
              ⚡ My Assigned Workstations
            </span>
            <span class="px-2 py-0.5 bg-amber-500/20 text-amber-300 border border-amber-500/30 rounded text-[10px] font-mono">
              0 Assigned Stages
            </span>
          </div>
          <div class="py-8 text-center">
            <div class="text-3xl mb-2">📋</div>
            <h3 class="text-sm font-bold text-gray-200">No Pipeline Workstations Assigned</h3>
            <p class="text-xs text-indigo-200/70 mt-1 max-w-md mx-auto">
              You are not currently assigned to any pipeline stages or execution workstations. Please contact your line administrator to be provisioned for your station.
            </p>
          </div>
        </div>
      `;
      return;
    }

    const isFiltered = !isServerAdmin;

    // Icon helper by stage type
    function getStageIcon(key) {
      const k = (key || '').toUpperCase();
      if (k.includes('RECEIVE')) return '📥';
      if (k.includes('VERIFY') || k.includes('INSPECT')) return '🔍';
      if (k.includes('STORE')) return '📦';
      if (k.includes('BUILD') || k.includes('SRC_') || k.includes('RCV_')) return '⚙️';
      if (k.includes('TEST')) return '🧪';
      if (k.includes('PACK')) return '📦';
      if (k.includes('RELEASE')) return '🚀';
      return '🏭';
    }

    // Health badge helper
    function getHealthBadge(status) {
      if (status === 'QUARANTINE_ALERT') {
        return `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-rose-50 text-rose-700 border border-rose-200 flex items-center space-x-1"><span>⚠️</span><span>Defect Alert</span></span>`;
      }
      if (status === 'HIGH_WIP') {
        return `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-50 text-amber-700 border border-amber-200 flex items-center space-x-1"><span>⚡</span><span>High Queue</span></span>`;
      }
      if (status === 'ACTIVE') {
        return `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-blue-50 text-blue-700 border border-blue-200 flex items-center space-x-1"><span>🟢</span><span>Active WIP</span></span>`;
      }
      return `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200 flex items-center space-x-1"><span>✅</span><span>Nominal</span></span>`;
    }

    // Category / sequence badge helper
    function getSeqBadge(stage) {
      if (stage.parent_stage_key) {
        return `${stage.parent_stage_key.toLowerCase()}.${stage.stage_key.toLowerCase()}`;
      }
      return stage.stage_key.toLowerCase();
    }

    const userName = (user && user.full_name) || (user && user.email) || 'Line Operator';
    const primaryRole = isServerAdmin ? 'Server Administrator' : (stagesToDisplay.length > 0 ? `${stagesToDisplay.length} Assigned Unit${stagesToDisplay.length === 1 ? '' : 's'}` : 'Cleanroom Operator');

    container.innerHTML = `
      <div class="bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 border border-indigo-900/60 rounded-xl p-6 text-white shadow-lg">
        <div class="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-indigo-800/50">
          <div>
            <div class="flex items-center space-x-2 mb-1">
              <span class="px-2.5 py-0.5 bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 rounded text-[11px] font-bold font-mono uppercase tracking-wider flex items-center space-x-1">
                <span>⚡</span>
                <span>${isFiltered ? 'My Assigned Workstations' : 'Production Floor Workstations'}</span>
              </span>
              <span class="px-2 py-0.5 bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 rounded text-[10px] font-mono">
                ${stagesToDisplay.length} Qualified Station${stagesToDisplay.length === 1 ? '' : 's'}
              </span>
            </div>
            <h2 class="text-xl font-bold text-white tracking-tight">
              ${isFiltered ? 'Assigned Workstations & Execution Consoles' : 'Manufacturing Line Workstations'}
            </h2>
            <p class="text-xs text-indigo-200/80 mt-1">
              ${isFiltered 
                ? 'Your active line qualifications and assigned production stations. Review incoming WIP queues and launch execution consoles.'
                : 'Direct access to all line stages for authorized cleanroom personnel. Select a station console to log operations.'}
            </p>
          </div>
          <div class="flex items-center space-x-3 bg-white/5 border border-white/10 px-3.5 py-2 rounded-lg text-xs">
            <div class="w-8 h-8 rounded-full bg-indigo-600 flex items-center justify-center font-bold text-white shadow-inner">
              ${userName.charAt(0).toUpperCase()}
            </div>
            <div>
              <div class="font-bold text-white leading-tight">${userName}</div>
              <div class="text-[10px] text-indigo-300 font-mono">${primaryRole}</div>
            </div>
          </div>
        </div>

        <div class="mt-6 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          ${stagesToDisplay.map(st => {
            const icon = getStageIcon(st.stage_key);
            const healthBadge = getHealthBadge(st.health_status);
            const unitCode = st.parent_stage_key ? `${st.parent_stage_key.toLowerCase()}.${st.stage_key.toLowerCase()}` : st.stage_key.toLowerCase();
            const consoleUrl = `stage.html?stage=${encodeURIComponent(st.stage_key)}&pu=${encodeURIComponent(activePUId)}`;

            return `
              <div class="group bg-slate-800/80 hover:bg-slate-800 border border-slate-700 hover:border-indigo-500/80 rounded-xl p-5 shadow-sm transition-all flex flex-col justify-between">
                <div>
                  <div class="flex items-center justify-between mb-3">
                    <span class="px-2 py-0.5 bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 rounded text-[10px] font-mono font-bold">
                      📍 ${unitCode}
                    </span>
                    ${healthBadge}
                  </div>

                  <div class="flex items-start space-x-3 mb-3">
                    <div class="w-10 h-10 rounded-lg bg-indigo-950/80 border border-indigo-500/30 flex items-center justify-center text-xl shrink-0 group-hover:scale-105 transition-transform">
                      ${icon}
                    </div>
                    <div class="min-w-0 flex-1">
                      <h3 class="text-sm font-bold text-white group-hover:text-indigo-300 transition-colors truncate" title="${st.name}">
                        ${st.name}
                      </h3>
                      <div class="flex items-center space-x-1.5 mt-0.5">
                        <span class="text-[10px] font-mono text-emerald-400 font-semibold bg-emerald-950/60 border border-emerald-800/50 px-1.5 py-0.2 rounded">
                          ${unitCode}
                        </span>
                      </div>
                    </div>
                  </div>

                  <!-- WIP & Throughput Metrics Grid -->
                  <div class="grid grid-cols-3 gap-2 p-2.5 bg-slate-900/80 border border-slate-700/60 rounded-lg text-center mb-4">
                    <div>
                      <span class="text-[10px] text-gray-400 block uppercase font-medium">Waiting WIP</span>
                      <span class="text-sm font-bold ${st.wip_units_count > 0 ? 'text-amber-300' : 'text-gray-300'}">
                        ${st.wip_units_count || 0}
                      </span>
                    </div>
                    <div>
                      <span class="text-[10px] text-gray-400 block uppercase font-medium">Completed</span>
                      <span class="text-sm font-bold text-emerald-400">
                        ${st.completed_units_count || 0}
                      </span>
                    </div>
                    <div>
                      <span class="text-[10px] text-gray-400 block uppercase font-medium">Quarantine</span>
                      <span class="text-sm font-bold ${st.faulty_count > 0 ? 'text-rose-400' : 'text-gray-400'}">
                        ${st.faulty_count || 0}
                      </span>
                    </div>
                  </div>
                </div>

                <div class="pt-2 border-t border-slate-700/60 flex items-center justify-between gap-2">
                  <a href="${consoleUrl}" 
                     class="w-full py-2 px-3 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg text-xs font-bold text-center shadow hover:shadow-indigo-500/20 transition-all flex items-center justify-center space-x-1.5">
                    <span>⚡</span>
                    <span>Enter Workstation</span>
                    <span class="text-[10px]">→</span>
                  </a>
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </div>
    `;
  } catch (err) {
    console.error('Error rendering assigned workstations:', err);
    container.innerHTML = `
      <div class="p-4 bg-amber-50 border border-amber-200 rounded-xl text-amber-800 text-xs">
        ⚠️ Unable to load assigned workstations queue: ${err.message}
      </div>
    `;
  }
}

async function loadAllCards() {
  const refreshBtn = document.getElementById('hub-refresh-btn');
  if (refreshBtn) refreshBtn.classList.add('animate-spin');

  const activePUId = sessionStorage.getItem('masar_active_tenant_pu_id') || '';

  try {
    const [dashRes, prodRes, stockRes, procRes, settingsRes] = await Promise.all([
      CardAPI.getDashboard(activePUId).catch(err => ({ success: false, error: err.message })),
      CardAPI.getProductionStatus().catch(err => ({ success: false, error: err.message })),
      CardAPI.getStock().catch(err => ({ success: false, error: err.message })),
      CardAPI.getProcurement().catch(err => ({ success: false, error: err.message })),
      CardAPI.getSettings().catch(err => ({ success: false, error: err.message }))
    ]);

    /* Dashboard overview card */
    if (dashRes && dashRes.success && dashRes.data) {
      const elUnits = document.getElementById('hub-dash-units');
      const elYield = document.getElementById('hub-dash-yield');
      if (elUnits) elUnits.innerText = dashRes.data.total_units_in_production;
      if (elYield) elYield.innerText = `${dashRes.data.first_pass_yield_pct.toFixed(1)}%`;
    }

    /* Production status and pairing metrics */
    if (prodRes && prodRes.success && prodRes.data) {
      const elSenders = document.getElementById('hub-prod-senders');
      const elReceivers = document.getElementById('hub-prod-receivers');
      const elPairs = document.getElementById('hub-prod-pairs');
      if (elSenders) elSenders.innerText = prodRes.data.total_senders;
      if (elReceivers) elReceivers.innerText = prodRes.data.total_receivers;
      if (elPairs) elPairs.innerText = prodRes.data.total_paired_sets;
    }

    /* Stock and inventory status */
    if (stockRes && stockRes.success && stockRes.data) {
      const elSkus = document.getElementById('hub-stock-skus');
      const elAlerts = document.getElementById('hub-stock-alerts');
      if (elSkus) elSkus.innerText = stockRes.data.total_skus;
      if (elAlerts) elAlerts.innerText = stockRes.data.low_stock_alerts_count;
    }

    /* Procurement and purchase orders */
    if (procRes && procRes.success && procRes.data) {
      const elOrders = document.getElementById('hub-proc-orders');
      const elSpend = document.getElementById('hub-proc-spend');
      if (elOrders) elOrders.innerText = procRes.data.open_orders_count;
      if (elSpend) elSpend.innerText = formatCurrency(procRes.data.monthly_spend_usd);
    }

    /* Masar Customization & Authentication Status */
    if (settingsRes && settingsRes.success && settingsRes.data) {
      const elOidc = document.getElementById('hub-settings-oidc');
      const elBypass = document.getElementById('hub-settings-bypass');
      if (elOidc) elOidc.innerText = settingsRes.data.auth_mode ? 'bcrypt DB' : 'Local DB';
      if (elBypass) {
        elBypass.innerText = `${settingsRes.data.stages_count || 0} Stages`;
      }
    }

    /* Operator's Assigned Workstations & Stages */
    await renderAssignedWorkstations();

    /* Access Guard: Masar Customization is for Server Admin only */
    const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
    if (!isServerAdmin) {
      const custCard = document.getElementById('hub-customization-card') || document.querySelector('a[href="settings.html"]');
      if (custCard) custCard.style.display = 'none';
      const custBtn = document.getElementById('hub-customize-view-btn');
      if (custBtn) custBtn.style.display = 'none';
      document.querySelectorAll('a[href="settings.html"]').forEach(a => a.style.display = 'none');
    }
  } catch (err) {
    console.error('Error loading cards:', err);
    showToast('Failed to refresh some card data: ' + err.message, 'error');
  } finally {
    if (refreshBtn) refreshBtn.classList.remove('animate-spin');
  }
}

/* Initial auto-load when document finishes loading (only if authenticated) */
document.addEventListener('DOMContentLoaded', () => {
  const token = typeof AuthState !== 'undefined' ? AuthState.getToken() : null;
  if (!token) return;
  loadAllCards();
});

