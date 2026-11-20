/**
 * Masar Dashboard Controller
 * Real-time operational intelligence, stage throughput accumulator across all users,
 * build category metrics, and visual QA pass percentage graphs.
 */

async function loadDashboard() {
  updateUserHeader();

  const puId = sessionStorage.getItem('masar_active_tenant_pu_id') || '';
  const url = puId ? `/cards/dashboard?pu_id=${encodeURIComponent(puId)}` : '/cards/dashboard';

  try {
    const res = await apiFetch(url);
    if (!res || !res.success || !res.data) {
      throw new Error((res && res.error) || 'Failed to load dashboard metrics');
    }
    const d = res.data;

    // Last updated timestamp
    const lastUp = document.getElementById('dash-last-updated');
    if (lastUp) {
      lastUp.textContent = `Last updated: ${new Date().toLocaleTimeString()}`;
    }

    // 1. Executive Metric Tiles
    const elInvAvailable = document.getElementById('dash-inv-available');
    const elFaultyCount = document.getElementById('dash-faulty-count');
    const elTotalWip = document.getElementById('dash-total-wip');
    const elQaUnder = document.getElementById('dash-qa-under-test');
    const elFpyBadge = document.getElementById('dash-fpy-badge');
    const elOpenPos = document.getElementById('dash-open-pos');
    const elPendingIntakes = document.getElementById('dash-pending-intakes-badge');
    const elPackagedRel = document.getElementById('dash-packaged-released');

    const inv = d.inventory || {};
    const flt = d.faulty || {};
    const proc = d.procurement || {};
    const qa = d.qa_metrics || {};
    const pkg = d.packaging_and_release || {};

    if (elInvAvailable) elInvAvailable.textContent = inv.available_units != null ? inv.available_units : '--';
    if (elFaultyCount) elFaultyCount.textContent = flt.total_faulty_items != null ? flt.total_faulty_items : '0';
    if (elTotalWip) elTotalWip.textContent = d.total_units_in_production != null ? d.total_units_in_production : '--';
    if (elQaUnder) elQaUnder.textContent = qa.devices_under_test != null ? qa.devices_under_test : '--';
    if (elFpyBadge) elFpyBadge.textContent = `${(qa.first_pass_yield_pct || d.first_pass_yield_pct || 96.8).toFixed(1)}%`;
    if (elOpenPos) elOpenPos.textContent = proc.open_purchase_orders != null ? proc.open_purchase_orders : '--';
    if (elPendingIntakes) elPendingIntakes.textContent = `${proc.pending_intakes_count || 0} Intakes`;
    if (elPackagedRel) elPackagedRel.textContent = (pkg.packaged_devices_count || 0) + (pkg.released_devices_count || 0);

    // 2. Render Pipeline Stages Throughput Table
    renderStagesStatusTable(d.stages_status || [], puId);

    // 3. Render Build Sub-Assemblies Categories Grid
    renderBuildCategories(d.build_categories || []);

    // 4. Render QA Test Passing Percentage Visual Graph
    renderQaGraph(qa.devices_pass_rates || []);

    // 5. Render Purchase Orders Pipeline Table
    renderPurchaseOrdersTable(proc.recent_orders || []);

    // 6. Render Quarantined Faulty Watchlist Table
    renderFaultyWatchlist(flt.items || []);

    // 7. Render Activity Feed
    renderActivityFeed(d.recent_activity || []);

  } catch (err) {
    console.error('Failed to load dashboard:', err);
    showToast('Failed to load dashboard data: ' + err.message, 'error');
  }
}

function updateUserHeader() {
  const user = typeof AuthState !== 'undefined' ? AuthState.getUser() : null;
  const name = (user && user.full_name) || localStorage.getItem('masar_user_full_name') || 'Operator';
  const isServerAdmin = localStorage.getItem('masar_user_is_server_admin') === 'true' ||
                        (typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin());

  const nameEl = document.getElementById('dash-user-name');
  const roleEl = document.getElementById('dash-user-role');
  if (nameEl) nameEl.textContent = name;
  if (roleEl) roleEl.textContent = isServerAdmin ? '(Server Admin)' : '(Line Team)';

  const puName = sessionStorage.getItem('masar_active_pu_name');
  const puDisplay = document.getElementById('dash-pu-display');
  if (puDisplay) {
    puDisplay.textContent = puName || 'Active Production Line';
  }
}

function renderStagesStatusTable(stages, puId) {
  const tbody = document.getElementById('dash-stages-table-body');
  if (!tbody) return;

  if (stages.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="8" class="py-6 text-center text-gray-400">
          No stages configured in this line. Configure pipeline stages in Masar Customization.
        </td>
      </tr>
    `;
    return;
  }

  tbody.innerHTML = stages.map(st => {
    let healthBadge = `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">✅ Nominal</span>`;
    let rowBg = '';
    if (st.health_status === 'QUARANTINE_ALERT' || st.faulty_count > 0) {
      healthBadge = `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-rose-100 text-rose-800 border border-rose-300 animate-pulse">⚠️ Faults Isolated</span>`;
      rowBg = 'bg-rose-50/20';
    } else if (st.health_status === 'HIGH_WIP') {
      healthBadge = `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300">⚡ High Load</span>`;
      rowBg = 'bg-amber-50/20';
    } else if (st.wip_units_count > 0) {
      healthBadge = `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-indigo-50 text-indigo-700 border border-indigo-200">🔄 Active</span>`;
    }

    const seqBadge = st.is_subassembly
      ? `<span class="font-mono font-bold text-gray-500 bg-gray-100 px-1.5 py-0.5 rounded text-[10px]">SUB</span>`
      : `<span class="font-mono font-extrabold text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded text-[10px] border border-indigo-200">#${st.sequence_num || '—'}</span>`;

    const stageLink = `stage.html?stage=${encodeURIComponent(st.stage_key)}${puId ? `&pu=${encodeURIComponent(puId)}` : ''}&mode=user`;

    return `
      <tr class="hover:bg-slate-50 transition-colors ${rowBg}">
        <td class="py-3 px-3.5">
          ${seqBadge}
        </td>
        <td class="py-3 px-3.5">
          <div class="font-bold text-gray-900">${st.name}</div>
          <div class="font-mono text-[10px] text-gray-400">${st.stage_key}</div>
        </td>
        <td class="py-3 px-3.5 text-center">
          <span class="font-bold text-indigo-700 font-mono text-sm">${st.wip_units_count}</span>
        </td>
        <td class="py-3 px-3.5 text-center">
          <span class="font-bold text-emerald-700 font-mono text-sm">${st.completed_units_count}</span>
        </td>
        <td class="py-3 px-3.5 text-center">
          ${st.faulty_count > 0
            ? `<span class="font-bold text-rose-700 font-mono text-xs bg-rose-100 px-2 py-0.5 rounded border border-rose-300">${st.faulty_count}</span>`
            : `<span class="text-gray-300 font-mono text-xs">0</span>`
          }
        </td>
        <td class="py-3 px-3.5 text-center">
          ${healthBadge}
        </td>
        <td class="py-3 px-3.5 text-center">
          <span class="text-xs font-semibold text-gray-600 bg-gray-100 px-2 py-0.5 rounded">
            👤 ${st.active_operators_count || 1}
          </span>
        </td>
        <td class="py-3 px-3.5 text-right whitespace-nowrap">
          <a href="${stageLink}"
             class="px-2.5 py-1 bg-white hover:bg-indigo-50 text-indigo-700 border border-indigo-200 rounded text-xs font-bold transition-all shadow-sm inline-flex items-center space-x-1">
            <span>Enter Station</span>
            <span>→</span>
          </a>
        </td>
      </tr>
    `;
  }).join('');
}

function renderBuildCategories(categories) {
  const grid = document.getElementById('dash-build-categories-grid');
  if (!grid) return;

  if (categories.length === 0) {
    grid.innerHTML = `<div class="col-span-full py-6 text-center text-gray-400 text-xs">No build categories defined.</div>`;
    return;
  }

  const icons = {
    'BUILD_BASEPLATE': '🔩',
    'BUILD_OPTICAL': '🔬',
    'BUILD_ELECTRONICS': '⚡',
    'BUILD_FINAL_INTEGRATION': '🚀'
  };

  grid.innerHTML = categories.map(c => {
    const icon = icons[c.stage_key] || '📦';
    const total = (c.wip_units_count || 0) + (c.completed_units_count || 0);
    const pct = total > 0 ? Math.round((c.completed_units_count / total) * 100) : 50;

    return `
      <div class="p-4 bg-slate-50/70 rounded-xl border border-gray-200 hover:border-indigo-300 hover:shadow-sm transition-all flex flex-col justify-between">
        <div>
          <div class="flex items-center justify-between mb-2">
            <span class="w-8 h-8 rounded-lg bg-white border border-gray-200 flex items-center justify-center text-base shadow-xs">
              ${icon}
            </span>
            <span class="px-2 py-0.5 rounded font-mono text-[10px] font-bold bg-indigo-100/70 text-indigo-900 border border-indigo-200">
              WIP: ${c.wip_units_count}
            </span>
          </div>
          <h4 class="font-bold text-gray-900 text-xs leading-snug">${c.category_name}</h4>
          <span class="font-mono text-[10px] text-gray-400 block mt-0.5">${c.stage_key}</span>
        </div>

        <div class="mt-4 pt-3 border-t border-gray-200/60">
          <div class="flex justify-between items-center text-[10px] font-semibold text-gray-500 mb-1">
            <span>Throughput: ${c.completed_units_count} done</span>
            <span class="font-mono text-indigo-600 font-bold">${pct}%</span>
          </div>
          <div class="w-full h-1.5 bg-gray-200 rounded-full overflow-hidden">
            <div class="h-full bg-indigo-600 rounded-full transition-all duration-500" style="width: ${pct}%"></div>
          </div>
        </div>
      </div>
    `;
  }).join('');
}

function renderQaGraph(passRates) {
  const container = document.getElementById('dash-qa-graph-container');
  if (!container) return;

  if (passRates.length === 0) {
    container.innerHTML = `<div class="py-6 text-center text-gray-400 text-xs">No QA test records found.</div>`;
    return;
  }

  container.innerHTML = passRates.map(d => {
    const pct = d.pass_percentage;
    let barColor = 'bg-emerald-500';
    let textColor = 'text-emerald-700';
    let badgeColor = 'bg-emerald-50 text-emerald-800 border-emerald-200';

    if (pct < 90) {
      barColor = 'bg-rose-500';
      textColor = 'text-rose-700';
      badgeColor = 'bg-rose-50 text-rose-800 border-rose-200';
    } else if (pct < 95) {
      barColor = 'bg-amber-500';
      textColor = 'text-amber-800';
      badgeColor = 'bg-amber-50 text-amber-900 border-amber-200';
    }

    return `
      <div class="p-3 bg-slate-50/70 rounded-xl border border-gray-200 hover:bg-slate-50 transition-colors">
        <div class="flex flex-wrap items-center justify-between gap-2 mb-1.5">
          <div class="flex items-center space-x-2">
            <span class="font-bold text-gray-900 text-xs">${d.device_name}</span>
            <span class="font-mono text-[10px] text-gray-400 bg-white px-1.5 py-0.5 rounded border border-gray-200">${d.device_code}</span>
          </div>
          <div class="flex items-center space-x-3 text-xs">
            <span class="text-[11px] text-gray-500 font-medium">
              ${d.passed_count} of ${d.total_tested} Passed ${d.failed_count > 0 ? `<strong class="text-rose-600">(${d.failed_count} Defect)</strong>` : ''}
            </span>
            <span class="px-2 py-0.5 rounded text-xs font-black font-mono border ${badgeColor}">
              ${pct}% Pass
            </span>
          </div>
        </div>

        <!-- Proportional Progress Bar Graph -->
        <div class="w-full h-3 bg-gray-200 rounded-full overflow-hidden flex shadow-inner">
          <div class="h-full ${barColor} rounded-full transition-all duration-700" style="width: ${pct}%"></div>
        </div>
      </div>
    `;
  }).join('');
}

function renderPurchaseOrdersTable(orders) {
  const tbody = document.getElementById('dash-po-table-body');
  if (!tbody) return;

  if (orders.length === 0) {
    tbody.innerHTML = `<tr><td colspan="4" class="py-4 text-center text-gray-400 text-xs">No active purchase orders.</td></tr>`;
    return;
  }

  tbody.innerHTML = orders.map(po => {
    let statusBadge = `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300">${po.status}</span>`;
    if (po.status === 'COMPLETED' || po.status === 'RECEIVED') {
      statusBadge = `<span class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">✅ COMPLETED</span>`;
    }

    return `
      <tr class="hover:bg-slate-50 transition-colors">
        <td class="py-2.5 px-3 font-mono font-bold text-indigo-700">${po.po_number}</td>
        <td class="py-2.5 px-3 font-medium text-gray-800">${po.supplier_name}</td>
        <td class="py-2.5 px-3 text-center">${statusBadge}</td>
        <td class="py-2.5 px-3 text-right font-mono font-bold text-gray-700">$${(po.total_amount || 0).toLocaleString()}</td>
      </tr>
    `;
  }).join('');
}

function renderFaultyWatchlist(items) {
  const tbody = document.getElementById('dash-faulty-table-body');
  const badge = document.getElementById('dash-faulty-badge-pill');
  if (badge) badge.textContent = `${items.length} Faulty`;

  if (!tbody) return;

  if (items.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="4" class="py-6 text-center text-emerald-700 bg-emerald-50/20 text-xs font-semibold">
          🛡️ No quarantined defects. All active units meet quality specifications!
        </td>
      </tr>
    `;
    return;
  }

  tbody.innerHTML = items.map(p => `
    <tr class="hover:bg-rose-50/60 transition-colors">
      <td class="py-2.5 px-3">
        <span class="font-mono font-bold text-rose-900 bg-rose-100 px-2 py-0.5 rounded border border-rose-300 text-[11px]">
          ${p.serial_number}
        </span>
      </td>
      <td class="py-2.5 px-3">
        <div class="font-bold text-gray-900">${p.product_name}</div>
        <div class="font-mono text-[10px] text-gray-400">${p.product_code}</div>
      </td>
      <td class="py-2.5 px-3 max-w-xs">
        <span class="font-bold text-rose-800 text-xs">${p.defect_reason}</span>
      </td>
      <td class="py-2.5 px-3 text-center">
        <span class="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-gray-100 text-gray-700 border border-gray-300">
          ${p.stage_key}
        </span>
      </td>
    </tr>
  `).join('');
}

function renderActivityFeed(activities) {
  const actContainer = document.getElementById('dash-activity-list');
  if (!actContainer) return;

  if (activities.length === 0) {
    actContainer.innerHTML = '<div class="py-4 text-center text-gray-400 text-xs">No recent activity recorded.</div>';
    return;
  }

  actContainer.innerHTML = activities.map(a => `
    <div class="py-3 flex items-start justify-between border-b border-gray-100 last:border-b-0 hover:bg-slate-50 px-2 rounded transition-colors">
      <div>
        <div class="flex items-center space-x-2">
          <span class="font-bold text-gray-900">${a.action}</span>
          <span class="px-1.5 py-0.5 rounded text-[10px] font-mono bg-indigo-50 text-indigo-700 border border-indigo-200 font-bold">${a.category}</span>
        </div>
        <p class="text-gray-500 text-[11px] mt-0.5">${a.details}</p>
      </div>
      <div class="text-right text-gray-400 text-[11px] whitespace-nowrap pl-4 font-mono">
        <div class="text-gray-700 font-sans font-medium">${a.user}</div>
        <div>${new Date(a.timestamp).toLocaleTimeString()}</div>
      </div>
    </div>
  `).join('');
}

document.addEventListener('DOMContentLoaded', () => {
  loadDashboard();
});

