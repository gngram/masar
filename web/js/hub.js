/*
 * Masar Main Hub Card Loader
 * Loads live metrics concurrently for the core dashboard cards and operator assigned workstations
 */

async function renderAssignedWorkstations() {
  const container = document.getElementById('section-my-assigned-workstations');
  if (!container) return;

  const user = typeof AuthState !== 'undefined' ? AuthState.getUser() : null;
  const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
  const activePUId = sessionStorage.getItem('masar_active_tenant_pu_id') || '';

  try {
    // 1. Fetch dashboard metrics (which includes stages_status accumulator)
    const dashRes = await CardAPI.getDashboard(activePUId).catch(() => null);
    let stages = (dashRes && dashRes.data && dashRes.data.stages_status) || [];

    // Fallback: If stages_status is empty, fetch stages directly from pipeline stages API
    if (stages.length === 0 && activePUId && typeof AuthAPI !== 'undefined' && AuthAPI.listPipelineStages) {
      const stageResp = await AuthAPI.listPipelineStages(activePUId).catch(() => ({ stages: [] }));
      if (stageResp && stageResp.stages) {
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

    if (stages.length === 0) {
      container.innerHTML = '';
      container.classList.add('hidden');
      return;
    }

    container.classList.remove('hidden');

    // 2. Extract user roles
    const rawRoles = (user && user.roles) || [];
    const roleStrings = rawRoles.map(r => (typeof r === 'string' ? r : (r.role || '')));

    // Helper to evaluate stage qualification and assigned role label
    function evaluateStageAssignment(stage) {
      if (isServerAdmin) {
        return { assigned: true, roleLabel: 'Server Admin', isDirect: true };
      }

      for (const r of roleStrings) {
        if (!r) continue;
        // Direct match: e.g. "AssemblyOperator:BUILD_BASEPLATE" or "QAInspector:INSPECT"
        if (r.includes(`:${stage.stage_key}`)) {
          const rolePart = r.split(':')[0];
          return { assigned: true, roleLabel: rolePart, isDirect: true };
        }
        if (r.toUpperCase() === stage.stage_key.toUpperCase()) {
          return { assigned: true, roleLabel: 'Assigned Operator', isDirect: true };
        }
        const rLower = r.toLowerCase();
        const kLower = stage.stage_key.toLowerCase();
        if (rLower.includes('admin') || rLower.includes('lead') || rLower.includes('manager')) {
          return { assigned: true, roleLabel: r, isDirect: true };
        }
        if ((rLower.includes('qa') || rLower.includes('inspect')) && (kLower.includes('inspect') || kLower.includes('test') || kLower.includes('qa'))) {
          return { assigned: true, roleLabel: 'QA Inspector', isDirect: true };
        }
        if ((rLower.includes('assembly') || rLower.includes('build') || rLower.includes('operator')) && (kLower.includes('build') || stage.is_subassembly || kLower.includes('assemble'))) {
          return { assigned: true, roleLabel: 'Assembly Operator', isDirect: true };
        }
        if ((rLower.includes('inventory') || rLower.includes('store') || rLower.includes('cleanroom')) && (kLower.includes('receive') || kLower.includes('store') || kLower.includes('stock') || kLower.includes('inventory'))) {
          return { assigned: true, roleLabel: 'Cleanroom Specialist', isDirect: true };
        }
        if (rLower.includes('pack') && (kLower.includes('pack') || kLower.includes('ship') || kLower.includes('release'))) {
          return { assigned: true, roleLabel: 'Packaging Specialist', isDirect: true };
        }
      }

      return { assigned: false, roleLabel: null, isDirect: false };
    }

    // 3. Classify assigned stages vs available stages
    const matchedStages = [];
    stages.forEach(st => {
      const evalResult = evaluateStageAssignment(st);
      if (evalResult.assigned) {
        matchedStages.push({ ...st, roleLabel: evalResult.roleLabel, isDirect: evalResult.isDirect });
      }
    });

    // If server admin, show all stages. If non-admin, strictly show ONLY matchedStages (assigned stages).
    const stagesToDisplay = isServerAdmin 
      ? stages.map(s => ({ ...s, roleLabel: 'Server Admin', isDirect: true }))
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
      if (k.includes('INSPECT')) return '🔍';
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
      let label = stage.sequence_num ? `Seq ${stage.sequence_num}` : 'Stage';
      const k = stage.stage_key.toUpperCase();
      if (k === 'RECEIVE') label = '1.1 Receive';
      else if (k === 'INSPECT') label = '1.2 Inspect';
      else if (k === 'STORE') label = '1.3 Store';
      else if (stage.is_subassembly) label = `2.${stage.sequence_num || 'x'} Sub-Assembly`;
      else if (k === 'BUILD') label = '2.0 Build';
      else if (k === 'TEST') label = '3.0 Test';
      else if (k === 'PACKAGE') label = '4.0 Package';
      else if (k === 'RELEASE') label = '5.0 Release';
      return label;
    }

    const userName = (user && user.full_name) || (user && user.email) || 'Line Operator';
    const primaryRole = roleStrings[0] || (isServerAdmin ? 'Server Administrator' : 'Manufacturing Staff');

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
            const seqBadge = getSeqBadge(st);
            const consoleUrl = `stage.html?stage=${encodeURIComponent(st.stage_key)}&pu=${encodeURIComponent(activePUId)}&mode=user`;
            const adminUrl = `stage.html?stage=${encodeURIComponent(st.stage_key)}&pu=${encodeURIComponent(activePUId)}&mode=manager`;

            return `
              <div class="group bg-slate-800/80 hover:bg-slate-800 border border-slate-700 hover:border-indigo-500/80 rounded-xl p-5 shadow-sm transition-all flex flex-col justify-between">
                <div>
                  <div class="flex items-center justify-between mb-3">
                    <span class="px-2 py-0.5 bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 rounded text-[10px] font-mono font-bold">
                      ${seqBadge}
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
                        <span class="text-[10px] font-mono text-gray-400 uppercase tracking-wider">${st.stage_key}</span>
                        ${st.roleLabel ? `
                          <span class="text-gray-500">·</span>
                          <span class="text-[10px] font-semibold text-emerald-400 bg-emerald-950/60 px-1.5 py-0.2 rounded border border-emerald-800/50">
                            ${st.roleLabel}
                          </span>
                        ` : ''}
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
                     class="flex-1 py-2 px-3 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg text-xs font-bold text-center shadow hover:shadow-indigo-500/20 transition-all flex items-center justify-center space-x-1.5">
                    <span>⚡</span>
                    <span>Enter Workstation</span>
                    <span class="text-[10px]">→</span>
                  </a>
                  ${isServerAdmin ? `
                    <a href="${adminUrl}" 
                       title="Open Manager View"
                       class="py-2 px-2.5 bg-slate-700 hover:bg-slate-600 text-gray-300 hover:text-white rounded-lg text-xs transition-colors">
                      ⚙️
                    </a>
                  ` : ''}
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

