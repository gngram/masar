/**
 * Masar Production Status Controller (Read-Only Status Review)
 * Displays Final Products (Released & Passed output from the PU's final stage)
 * above an expandable Operational Units Status table for every unit and subunit.
 */

let selectedProductionPuId = null;
let opStatusCardExpanded = false;

function _escProd(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function _formatProdDate(dt) {
  if (!dt) return '—';
  if (typeof formatDate === 'function') return formatDate(dt);
  return new Date(dt).toLocaleString();
}

function toggleOperationalStatusCard() {
  opStatusCardExpanded = !opStatusCardExpanded;
  const panel = document.getElementById('prod-op-status-panel');
  const caret = document.getElementById('caret-op-status-card');
  const hint = document.getElementById('hint-op-status-card');
  if (panel) panel.classList.toggle('hidden', !opStatusCardExpanded);
  if (caret) caret.textContent = opStatusCardExpanded ? '▼' : '▶';
  if (hint) hint.textContent = opStatusCardExpanded ? 'Click to collapse' : 'Click to expand';
}

async function loadProduction(puIdOverride) {
  const puId = puIdOverride || selectedProductionPuId;
  if (!puId) return;

  try {
    const res = await ProductionAPI.getStatus(puId);
    if (!res.success) return;
    const d = res.data || {};

    const releasedCount = d.final_stage_released_count ?? d.units_released ?? 0;
    const totalAvailable = d.total_available_components ?? 0;
    const totalStages = d.total_operational_units ?? (d.unit_availability ? d.unit_availability.length : 0);
    const totalFaulty = d.total_faulty_components ?? 0;
    const finalStage = d.final_stage || null;

    const elReleased = document.getElementById('prod-released');
    const elReleasedCard = document.getElementById('prod-released-card');
    const elFinalHint = document.getElementById('prod-final-stage-hint');
    const elTotalAvail = document.getElementById('prod-total-available');
    const elTotalStages = document.getElementById('prod-total-stages');
    const elFaulty = document.getElementById('prod-faulty');
    const elUnitCount = document.getElementById('prod-unit-count');
    const elFinalTitle = document.getElementById('prod-final-outputs-title');
    const elFinalCount = document.getElementById('prod-final-output-count');

    if (elReleased) elReleased.innerText = releasedCount;
    if (elTotalAvail) elTotalAvail.innerText = totalAvailable;
    if (elTotalStages) elTotalStages.innerText = totalStages;
    if (elFaulty) elFaulty.innerText = totalFaulty;
    if (elUnitCount) elUnitCount.innerText = `${totalStages} ${totalStages === 1 ? 'unit' : 'units'}`;

    if (finalStage) {
      if (elFinalHint) elFinalHint.innerText = `Final Stage: ${finalStage.name}`;
      if (elReleasedCard) elReleasedCard.title = `Output units from final stage: ${finalStage.name}`;
      if (elFinalTitle) elFinalTitle.innerText = `Final Products (Released & Passed) — ${finalStage.name}`;
    } else {
      if (elFinalHint) elFinalHint.innerText = 'No final stage configured';
      if (elFinalTitle) elFinalTitle.innerText = 'Final Products (Released & Passed)';
    }

    if (elFinalCount) elFinalCount.innerText = `${releasedCount} released`;

    renderFinalOutputsTable(d.final_stage_outputs || [], finalStage);
    renderUnitAvailabilityTable(d.unit_availability || []);
  } catch (err) {
    console.error('Failed to load production status:', err);
    if (typeof showToast === 'function') {
      showToast('Failed to load production status: ' + err.message, 'error');
    }
  }
}

function renderUnitAvailabilityTable(rows) {
  const tbody = document.getElementById('prod-availability-body');
  if (!tbody) return;

  if (!rows || rows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" class="py-6 text-center text-gray-400">No operational units configured for this Production Unit.</td></tr>`;
    return;
  }

  tbody.innerHTML = rows.map(r => {
    const availClass = r.available_count > 0
      ? 'bg-emerald-100 text-emerald-900 border-emerald-300'
      : 'bg-slate-100 text-slate-500 border-slate-200';
    const faultyClass = r.faulty_count > 0
      ? 'bg-rose-100 text-rose-800 border-rose-200 font-bold'
      : 'text-gray-400';
    const rowHighlight = r.is_final_stage ? 'bg-emerald-50/40' : '';

    return `
      <tr class="hover:bg-indigo-50/30 transition-colors ${rowHighlight}"
          title="${_escProd(r.description || r.name)}">
        <td class="py-2.5 px-3 font-mono font-bold text-gray-500">${r.order}</td>
        <td class="py-2.5 px-3 font-bold text-gray-900">
          <div class="flex flex-wrap items-center gap-2">
            <span>${_escProd(r.name)}</span>
            ${r.is_final_stage ? '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300">🏁 Final Stage</span>' : ''}
          </div>
        </td>
        <td class="py-2.5 px-3 text-gray-600">${r.parent_name ? _escProd(r.parent_name) : '<span class="text-gray-400">Standalone</span>'}</td>
        <td class="py-2.5 px-3 text-center">
          <span class="inline-flex items-center justify-center min-w-[2.25rem] px-2.5 py-0.5 rounded-full text-xs font-mono font-extrabold border ${availClass}">
            ${r.available_count}
          </span>
        </td>
        <td class="py-2.5 px-3 text-center font-mono text-gray-700 font-semibold">${r.reserved_count || 0}</td>
        <td class="py-2.5 px-3 text-center">
          ${r.faulty_count > 0
            ? `<span class="px-2 py-0.5 rounded text-[10px] font-mono border ${faultyClass}">${r.faulty_count}</span>`
            : '<span class="text-gray-400 font-mono">0</span>'}
        </td>
      </tr>
    `;
  }).join('');
}

function renderFinalOutputsTable(outputs, finalStage) {
  const tbody = document.getElementById('prod-final-outputs-body');
  if (!tbody) return;

  if (!outputs || outputs.length === 0) {
    const stageHint = finalStage ? ` in ${_escProd(finalStage.name)}` : '';
    tbody.innerHTML = `<tr><td colspan="6" class="py-6 text-center text-gray-400">No final products recorded${stageHint} yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = outputs.map(item => {
    const dt = item.updated_at || item.created_at;
    return `
      <tr class="hover:bg-emerald-50/30 transition-colors">
        <td class="py-2.5 px-3 font-mono font-bold text-gray-900">${_escProd(item.serial_number)}</td>
        <td class="py-2.5 px-3 font-mono font-semibold text-indigo-700">${_escProd(item.product_code || '—')}</td>
        <td class="py-2.5 px-3 font-medium text-gray-800">${_escProd(item.product_name || '—')}</td>
        <td class="py-2.5 px-3">
          <span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
            ${_escProd(item.status || 'RELEASED')}
          </span>
        </td>
        <td class="py-2.5 px-3 text-gray-600">${_escProd(item.created_by || '—')}</td>
        <td class="py-2.5 px-3 font-mono text-[11px] text-gray-500">${_escProd(_formatProdDate(dt))}</td>
      </tr>
    `;
  }).join('');
}

document.addEventListener('DOMContentLoaded', () => {
  MasarLayout.resolvePuContext({
    onSelect: (pu) => {
      selectedProductionPuId = pu.id;
      loadProduction(pu.id);
    }
  });
});
