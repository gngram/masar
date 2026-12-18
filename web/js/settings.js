/**
 * Production Unit Customization Controller
 * Manages BoM Components and Stages/Sub-Assembly Units
 * scoped strictly to a Production Unit.
 */

let currentPuId = null;
let currentPuData = null;
let productionUnitsList = [];

async function resolveProductionUnit() {
  const urlParams = new URLSearchParams(window.location.search);
  const puParam = urlParams.get('pu') || urlParams.get('pu_id');

  try {
    const res = await AuthAPI.getMyProductionUnits().catch(() => null);
    productionUnitsList = (res && res.production_units) || [];
    if (productionUnitsList.length === 0) {
      const allRes = await AuthAPI.listDedicatedProductionUnits().catch(() => null);
      productionUnitsList = (allRes && (allRes.production_units || allRes.data)) || [];
    }
  } catch (e) {
    console.warn('Failed to fetch production units:', e);
  }

  if (puParam) {
    currentPuId = puParam;
  } else {
    currentPuId = sessionStorage.getItem('masar_active_tenant_pu_id');
  }

  if (productionUnitsList.length > 0) {
    const found = productionUnitsList.find(p => String(p.id) === String(currentPuId));
    if (found) {
      currentPuData = found;
      currentPuId = found.id;
    } else {
      currentPuData = productionUnitsList[0];
      currentPuId = currentPuData.id;
    }
  }

  if (currentPuId) {
    sessionStorage.setItem('masar_active_tenant_pu_id', currentPuId);
  }

  renderProductionUnitHeader();
}

function renderProductionUnitHeader() {
  const titleEl = document.getElementById('pu-customization-title');
  const badgeEl = document.getElementById('pu-customization-badge');
  const descEl = document.getElementById('pu-customization-desc');
  const breadcrumbEl = document.getElementById('breadcrumb-pu-name');
  const selectEl = document.getElementById('pu-switcher-select');
  const bomTitleEl = document.getElementById('bom-section-title');

  if (currentPuData) {
    if (titleEl) titleEl.textContent = `Customize Line: ${currentPuData.name}`;
    if (badgeEl) badgeEl.textContent = currentPuData.code;
    if (descEl) descEl.textContent = currentPuData.description || 'Dedicated manufacturing facility, cleanroom optical assembly, characterization, and hardware verification.';
    if (breadcrumbEl) breadcrumbEl.textContent = `Customize: ${currentPuData.name}`;
    if (bomTitleEl) bomTitleEl.textContent = `${currentPuData.name} — Bill of Materials`;
  }

  if (selectEl && productionUnitsList.length > 0) {
    selectEl.innerHTML = productionUnitsList.map(p => `
      <option value="${p.id}" ${String(p.id) === String(currentPuId) ? 'selected' : ''}>
        ${p.code} - ${p.name}
      </option>
    `).join('');
  }
}

function onSwitchProductionUnit(newPuId) {
  if (!newPuId || newPuId === currentPuId) return;
  currentPuId = newPuId;
  sessionStorage.setItem('masar_active_tenant_pu_id', newPuId);
  const found = productionUnitsList.find(p => String(p.id) === String(newPuId));
  if (found) currentPuData = found;

  const newUrl = new URL(window.location.href);
  newUrl.searchParams.set('pu', newPuId);
  window.history.replaceState({}, '', newUrl.toString());

  renderProductionUnitHeader();
  loadSettings();
}

async function loadSettings() {
  await resolveProductionUnit();

  try {
    await Promise.all([
      loadMasterBomComponents(),
      loadComponentProperties(),
      loadCustomizationStages()
    ]);
  } catch (err) {
    console.error('Failed to load customization:', err);
    if (typeof showToast === 'function') {
      showToast('Failed to load customization: ' + err.message, 'error');
    }
  }
}

document.addEventListener('DOMContentLoaded', async () => {
  await loadSettings();
  const urlParams = new URLSearchParams(window.location.search);
  const tabParam = urlParams.get('tab');
  const editParam = urlParams.get('edit');

  if (editParam) {
    if (typeof switchSettingsTab === 'function') {
      switchSettingsTab('stages', true);
    }
    await showUnitCustomizationView(editParam, 'overview');
  } else if (tabParam && typeof switchSettingsTab === 'function') {
    switchSettingsTab(tabParam);
  }
});

/* ==========================================================================
   Master BoM Components Controller
   ========================================================================== */
let masterBomList = [];
let bomSearchQuery = '';
const bomSectionExpanded = { traceable: false, nontraceable: false };

function setBomSectionExpanded(sectionKey, expanded) {
  bomSectionExpanded[sectionKey] = Boolean(expanded);
  const panel = document.getElementById(`bom-${sectionKey}-panel`);
  const caret = document.getElementById(`caret-bom-${sectionKey}`);
  const hint = document.getElementById(`hint-bom-${sectionKey}`);
  if (panel) panel.classList.toggle('hidden', !bomSectionExpanded[sectionKey]);
  if (caret) caret.textContent = bomSectionExpanded[sectionKey] ? '▼' : '▶';
  if (hint) hint.textContent = bomSectionExpanded[sectionKey] ? 'Click to collapse' : 'Click to expand';
}

function toggleBomSection(sectionKey) {
  setBomSectionExpanded(sectionKey, !bomSectionExpanded[sectionKey]);
}

async function loadMasterBomComponents(search = '') {
  const traceableBody = document.getElementById('master-bom-traceable-body');
  const nonTraceableBody = document.getElementById('master-bom-nontraceable-body');
  if (!traceableBody && !nonTraceableBody) return;
  bomSearchQuery = String(search || '').trim();

  try {
    const res = await SettingsAPI.listMasterBomComponents(bomSearchQuery, currentPuId);
    if (!res.success) throw new Error(res.error || 'Failed to fetch components');
    masterBomList = res.data || [];
    renderMasterBomTable();
  } catch (err) {
    console.error('Failed to load BoM components:', err);
    const errRow = `<tr><td colspan="5" class="py-4 text-center text-rose-500 font-semibold">Error: ${err.message}</td></tr>`;
    if (traceableBody) traceableBody.innerHTML = errRow;
    if (nonTraceableBody) nonTraceableBody.innerHTML = errRow;
  }
}

function renderMasterBomTable() {
  const traceableBody = document.getElementById('master-bom-traceable-body');
  const nonTraceableBody = document.getElementById('master-bom-nontraceable-body');
  const traceableCountEl = document.getElementById('bom-traceable-count');
  const nonTraceableCountEl = document.getElementById('bom-nontraceable-count');
  if (!traceableBody && !nonTraceableBody) return;

  const traceableItems = masterBomList.filter(c => c.is_traceable !== false);
  const nonTraceableItems = masterBomList.filter(c => c.is_traceable === false);

  if (traceableCountEl) traceableCountEl.textContent = `${traceableItems.length} ${traceableItems.length === 1 ? 'item' : 'items'}`;
  if (nonTraceableCountEl) nonTraceableCountEl.textContent = `${nonTraceableItems.length} ${nonTraceableItems.length === 1 ? 'item' : 'items'}`;

  // When searching, auto-expand matching group(s) so filtered results are immediately visible
  if (bomSearchQuery) {
    setBomSectionExpanded('traceable', traceableItems.length > 0);
    setBomSectionExpanded('nontraceable', nonTraceableItems.length > 0);
  }

  const renderRows = (items, badgeClasses, hoverClass, emptyLabel) => {
    if (items.length === 0) {
      return `
        <tr>
          <td colspan="5" class="py-6 text-center text-gray-400">
            <p class="font-semibold text-gray-500">${emptyLabel}</p>
          </td>
        </tr>
      `;
    }
    return items.map(comp => `
      <tr class="${hoverClass} transition-colors">
        <td class="py-2.5 px-4 font-mono font-bold text-gray-900">
          <span class="px-2 py-0.5 rounded border ${badgeClasses}">
            ${comp.component_id}
          </span>
        </td>
        <td class="py-2.5 px-4 font-bold text-gray-900">
          ${comp.component_name}
        </td>
        <td class="py-2.5 px-4">
          <span class="px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-100 text-slate-700 border border-slate-200">
            ${comp.category || 'Uncategorized'}
          </span>
        </td>
        <td class="py-2.5 px-4 text-gray-600">
          ${comp.description || '<span class="text-gray-300 italic">—</span>'}
        </td>
        <td class="py-2.5 px-4 text-right space-x-1 whitespace-nowrap">
          <button onclick="openEditBomComponentModal('${comp.component_id}')" class="px-2 py-1 text-indigo-600 hover:text-indigo-900 hover:bg-indigo-50 rounded font-semibold text-xs transition-colors" title="Edit Component">
            ✏️
          </button>
          <button onclick="deleteBomComponent('${comp.component_id}')" class="px-2 py-1 text-rose-600 hover:text-rose-900 hover:bg-rose-50 rounded font-semibold text-xs transition-colors" title="Delete Component">
            🗑️
          </button>
        </td>
      </tr>
    `).join('');
  };

  if (traceableBody) {
    traceableBody.innerHTML = renderRows(
      traceableItems,
      'bg-indigo-50 border-indigo-200 text-indigo-900',
      'hover:bg-slate-50/80',
      'No traced components found.'
    );
  }

  if (nonTraceableBody) {
    nonTraceableBody.innerHTML = renderRows(
      nonTraceableItems,
      'bg-amber-50 border-amber-200 text-amber-900',
      'hover:bg-amber-50/30',
      'No untraced components found.'
    );
  }
}

async function toggleBomComponentTraceability(cid, isTraceable) {
  try {
    await SettingsAPI.updateMasterBomComponent(cid, { is_traceable: isTraceable }, currentPuId);
    showToast(`Component '${cid}' moved to ${isTraceable ? 'Traceable' : 'Non-Traceable'} items`, 'success');
    const searchVal = document.getElementById('bom-search-input')?.value || '';
    loadMasterBomComponents(searchVal);
  } catch (err) {
    console.error('Failed to update traceability:', err);
    showToast(err.message, 'error');
  }
}

function openAddBomComponentModal() {
  document.getElementById('modal-bom-comp-title').innerHTML = '<span>🧩</span><span>Define Master BoM Component</span>';
  document.getElementById('bom-comp-orig-id').value = '';
  const idInput = document.getElementById('bom-comp-id');
  idInput.value = '';
  idInput.readOnly = false;
  document.getElementById('bom-comp-name').value = '';
  const catEl = document.getElementById('bom-comp-category');
  if (catEl) catEl.value = '';
  const traceEl = document.getElementById('bom-comp-traceable');
  if (traceEl) traceEl.value = 'true';
  document.getElementById('bom-comp-desc').value = '';
  document.getElementById('modal-bom-component').classList.remove('hidden');
  setTimeout(() => idInput.focus(), 50);
}

function openEditBomComponentModal(cid) {
  const comp = masterBomList.find(c => c.component_id === cid);
  if (!comp) return;

  document.getElementById('modal-bom-comp-title').innerHTML = `<span>✏️</span><span>Edit Master BoM Component (${comp.component_id})</span>`;
  document.getElementById('bom-comp-orig-id').value = comp.component_id;
  const idInput = document.getElementById('bom-comp-id');
  idInput.value = comp.component_id;
  idInput.readOnly = false;
  document.getElementById('bom-comp-name').value = comp.component_name;
  const catEl = document.getElementById('bom-comp-category');
  if (catEl) catEl.value = comp.category || '';
  const traceEl = document.getElementById('bom-comp-traceable');
  if (traceEl) traceEl.value = comp.is_traceable === false ? 'false' : 'true';
  document.getElementById('bom-comp-desc').value = comp.description || '';
  document.getElementById('modal-bom-component').classList.remove('hidden');
}

function closeBomComponentModal() {
  document.getElementById('modal-bom-component').classList.add('hidden');
}

async function saveBomComponent(event) {
  event.preventDefault();
  const origId = document.getElementById('bom-comp-orig-id').value.trim();
  const cid = document.getElementById('bom-comp-id').value.trim().toUpperCase();
  const cname = document.getElementById('bom-comp-name').value.trim();
  const category = (document.getElementById('bom-comp-category')?.value || '').trim();
  const isTraceable = (document.getElementById('bom-comp-traceable')?.value || 'true') === 'true';
  const desc = document.getElementById('bom-comp-desc').value.trim();

  if (!cid || !cname) {
    showToast('Component ID and Name are required', 'error');
    return;
  }

  try {
    const payload = {
      component_id: cid,
      component_name: cname,
      category: category,
      is_traceable: isTraceable,
      description: desc
    };
    if (origId) {
      await SettingsAPI.updateMasterBomComponent(origId, payload, currentPuId);
      showToast(`Component '${cid}' updated successfully`, 'success');
    } else {
      await SettingsAPI.createMasterBomComponent(payload, currentPuId);
      showToast(`Component '${cid}' created successfully`, 'success');
    }
    closeBomComponentModal();
    const searchVal = document.getElementById('bom-search-input')?.value || '';
    loadMasterBomComponents(searchVal);
  } catch (err) {
    console.error('Failed to save BoM component:', err);
    showToast(err.message, 'error');
  }
}

async function deleteBomComponent(cid) {
  if (!confirm(`Are you sure you want to remove Master BoM Component '${cid}'?`)) return;

  try {
    await SettingsAPI.deleteMasterBomComponent(cid);
    showToast(`Component '${cid}' deleted`, 'info');
    loadMasterBomComponents();
  } catch (err) {
    console.error('Failed to delete component:', err);
    showToast(err.message, 'error');
  }
}

/* ==========================================================================
   Recorded Parameters (Component Properties) Controller
   ========================================================================== */
let componentPropertiesList = [];
let paramSearchQuery = '';
let paramsSectionExpanded = false;

function setParametersSectionExpanded(expanded) {
  paramsSectionExpanded = Boolean(expanded);
  const panel = document.getElementById('params-accordion-panel');
  const caret = document.getElementById('caret-params-list');
  const hint = document.getElementById('hint-params-list');
  if (panel) panel.classList.toggle('hidden', !paramsSectionExpanded);
  if (caret) caret.textContent = paramsSectionExpanded ? '▼' : '▶';
  if (hint) hint.textContent = paramsSectionExpanded ? 'Click to collapse' : 'Click to expand';
}

function toggleParametersSection() {
  setParametersSectionExpanded(!paramsSectionExpanded);
}

function filterComponentProperties(search = '') {
  paramSearchQuery = String(search || '').trim();
  if (paramSearchQuery) {
    setParametersSectionExpanded(true);
  }
  renderComponentPropertiesTable();
}

async function loadComponentProperties() {
  const tbody = document.getElementById('component-properties-table-body');
  if (!tbody) return;

  try {
    const res = await SettingsAPI.listComponentProperties(currentPuId);
    if (!res.success) throw new Error(res.error || 'Failed to fetch parameters');
    componentPropertiesList = res.data || [];
    renderComponentPropertiesTable();
  } catch (err) {
    console.error('Failed to load recorded parameters:', err);
    tbody.innerHTML = `<tr><td colspan="6" class="py-4 text-center text-rose-500 font-semibold">Error: ${err.message}</td></tr>`;
  }
}

function renderComponentPropertiesTable() {
  const tbody = document.getElementById('component-properties-table-body');
  const countEl = document.getElementById('params-total-count');
  if (!tbody) return;

  const q = paramSearchQuery.toLowerCase();
  const filtered = q
    ? componentPropertiesList.filter(p =>
        String(p.property_key || '').toLowerCase().includes(q) ||
        String(p.property_name || '').toLowerCase().includes(q) ||
        String(p.data_type || '').toLowerCase().includes(q) ||
        String(p.description || '').toLowerCase().includes(q)
      )
    : componentPropertiesList;

  if (countEl) {
    countEl.textContent = `${filtered.length} ${filtered.length === 1 ? 'parameter' : 'parameters'}`;
  }

  if (filtered.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="6" class="py-8 text-center text-gray-400">
          <p class="font-semibold text-gray-500">${q ? 'No matching parameters found.' : 'No Recorded Parameters defined yet.'}</p>
          ${q ? '' : '<p class="text-[11px] mt-1">Click "+ Define Parameter" above to define recorded attributes (e.g. serial number, manufacturer).</p>'}
        </td>
      </tr>
    `;
    return;
  }

  const typeBadges = {
    TEXT: 'bg-slate-100 text-slate-800 border-slate-200',
    NUMERIC: 'bg-blue-50 text-blue-800 border-blue-200',
    BOOLEAN: 'bg-purple-50 text-purple-800 border-purple-200',
    SELECT: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    RADIO: 'bg-teal-50 text-teal-800 border-teal-200',
    PDF: 'bg-rose-50 text-rose-800 border-rose-200'
  };

  tbody.innerHTML = filtered.map(prop => `
    <tr class="hover:bg-slate-50/80 transition-colors">
      <td class="py-2.5 px-4 font-mono font-bold">
        <span class="px-2 py-0.5 rounded bg-indigo-50 border border-indigo-200 text-indigo-700">
          ${prop.property_key}
        </span>
      </td>
      <td class="py-2.5 px-4 font-bold text-gray-900">
        ${prop.property_name}
      </td>
      <td class="py-2.5 px-4">
        <span class="px-2 py-0.5 rounded text-[10px] font-bold border ${typeBadges[prop.data_type] || typeBadges.TEXT}">
          ${prop.data_type}
        </span>
        ${((prop.data_type === 'SELECT' || prop.data_type === 'RADIO') && Array.isArray(prop.options) && prop.options.length > 0) ? `
          <div class="mt-1 flex flex-wrap gap-1 max-w-xs">
            ${prop.options.map(o => `<span class="px-1.5 py-0.2 rounded text-[9px] ${prop.data_type === 'RADIO' ? 'bg-teal-50 text-teal-800 border border-teal-200' : 'bg-emerald-50 text-emerald-800 border border-emerald-200'} font-mono">${prop.data_type === 'RADIO' ? '☑ ' : ''}${o}</span>`).join('')}
          </div>
        ` : (prop.data_type === 'PDF' ? `
          <div class="mt-1">
            <span class="px-1.5 py-0.2 rounded text-[9px] bg-rose-50 text-rose-700 border border-rose-200 font-mono">📎 .pdf file upload (max 25 MB)</span>
          </div>
        ` : '')}
      </td>
      <td class="py-2.5 px-4">
        ${prop.is_required ? `
          <span class="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300 flex items-center space-x-1 w-max">
            <span>🔒</span><span>Mandatory</span>
          </span>
        ` : `
          <span class="px-2 py-0.5 rounded text-[10px] font-medium bg-gray-100 text-gray-600 border border-gray-200">
            Optional
          </span>
        `}
      </td>
      <td class="py-2.5 px-4 text-gray-600">
        ${prop.description || '<span class="text-gray-300 italic">—</span>'}
      </td>
      <td class="py-2.5 px-4 text-right space-x-1 whitespace-nowrap">
        <button onclick="openEditPropertyModal('${prop.property_key}')" class="px-2 py-1 text-emerald-600 hover:text-emerald-900 hover:bg-emerald-50 rounded font-semibold text-xs transition-colors" title="Edit Parameter">
          ✏️ Edit
        </button>
        <button onclick="deleteComponentProperty('${prop.property_key}')" class="px-2 py-1 text-rose-600 hover:text-rose-900 hover:bg-rose-50 rounded font-semibold text-xs transition-colors" title="Delete Parameter">
          🗑️
        </button>
      </td>
    </tr>
  `).join('');
}

function onPropTypeChange(type) {
  const container = document.getElementById('comp-prop-options-container');
  const lbl = document.getElementById('comp-prop-options-label');
  const help = document.getElementById('comp-prop-options-help');
  const ta = document.getElementById('comp-prop-options');
  if (!container) return;
  if (type === 'SELECT' || type === 'RADIO') {
    container.classList.remove('hidden');
    if (lbl) lbl.textContent = type === 'RADIO' ? 'Tickable Options' : 'Dropdown Options';
    if (ta) ta.placeholder = type === 'RADIO' ? 'e.g. analyzing, working, ready' : 'e.g. Pass, Fail, Rework';
    if (help) {
      help.textContent = type === 'RADIO'
        ? 'Enter choices separated by commas or new lines. Operators will tick one option (e.g. analyzing, working, ready) during stage entry or update.'
        : 'Enter choices separated by commas or new lines. Operators will pick from a dropdown containing these options during stage entry.';
    }
  } else {
    container.classList.add('hidden');
  }
}

function openAddPropertyModal() {
  document.getElementById('modal-comp-prop-title').innerHTML = '<span>🏷️</span><span>Define Parameter</span>';
  document.getElementById('comp-prop-orig-key').value = '';
  const keyInput = document.getElementById('comp-prop-key');
  keyInput.value = '';
  keyInput.readOnly = false;
  document.getElementById('comp-prop-name').value = '';
  document.getElementById('comp-prop-type').value = 'TEXT';
  document.getElementById('comp-prop-options').value = '';
  document.getElementById('comp-prop-required').checked = false;
  document.getElementById('comp-prop-desc').value = '';
  onPropTypeChange('TEXT');
  document.getElementById('modal-component-property').classList.remove('hidden');
  setTimeout(() => keyInput.focus(), 50);
}

function openEditPropertyModal(key) {
  const prop = componentPropertiesList.find(p => p.property_key === key);
  if (!prop) return;

  const type = prop.data_type || 'TEXT';
  document.getElementById('modal-comp-prop-title').innerHTML = `<span>✏️</span><span>Edit Parameter (${prop.property_key})</span>`;
  document.getElementById('comp-prop-orig-key').value = prop.property_key;
  const keyInput = document.getElementById('comp-prop-key');
  keyInput.value = prop.property_key;
  keyInput.readOnly = false;
  document.getElementById('comp-prop-name').value = prop.property_name;
  document.getElementById('comp-prop-type').value = type;
  document.getElementById('comp-prop-options').value = Array.isArray(prop.options) ? prop.options.join(', ') : '';
  document.getElementById('comp-prop-required').checked = Boolean(prop.is_required);
  document.getElementById('comp-prop-desc').value = prop.description || '';
  onPropTypeChange(type);
  document.getElementById('modal-component-property').classList.remove('hidden');
}

function closePropertyModal() {
  document.getElementById('modal-component-property').classList.add('hidden');
}

async function saveComponentProperty(event) {
  event.preventDefault();
  const origKey = document.getElementById('comp-prop-orig-key').value.trim();
  const pkey = document.getElementById('comp-prop-key').value.trim().toLowerCase().replace(/\s+/g, '_');
  const pname = document.getElementById('comp-prop-name').value.trim();
  const ptype = document.getElementById('comp-prop-type').value;
  const isReq = document.getElementById('comp-prop-required').checked;
  const desc = document.getElementById('comp-prop-desc').value.trim();

  if (!pkey || !pname) {
    showToast('Parameter Key and Display Name are required', 'error');
    return;
  }

  let options = [];
  if (ptype === 'SELECT' || ptype === 'RADIO') {
    const rawOptions = (document.getElementById('comp-prop-options').value || '').trim();
    options = rawOptions
      .split(/[,\n]/)
      .map(o => o.trim())
      .filter(o => o.length > 0);
    if (options.length === 0) {
      showToast(`Please provide at least one available option for ${ptype} data type (separated by comma or newline)`, 'error');
      return;
    }
  }

  try {
    if (origKey) {
      await SettingsAPI.updateComponentProperty(origKey, {
        property_key: pkey,
        property_name: pname,
        data_type: ptype,
        options: options,
        is_required: isReq,
        description: desc
      }, currentPuId);
      showToast(`Parameter '${pkey}' updated successfully`, 'success');
    } else {
      await SettingsAPI.createComponentProperty({
        property_key: pkey,
        property_name: pname,
        data_type: ptype,
        options: options,
        is_required: isReq,
        description: desc
      }, currentPuId);
      showToast(`Parameter '${pkey}' created successfully`, 'success');
    }
    closePropertyModal();
    loadComponentProperties();
    if (origKey && pkey !== origKey && typeof loadCustomizationStages === 'function') {
      loadCustomizationStages();
    }
  } catch (err) {
    console.error('Failed to save parameter:', err);
    showToast(err.message, 'error');
  }
}

async function deleteComponentProperty(key) {
  if (!confirm(`Are you sure you want to remove Recorded Parameter '${key}'?`)) return;

  try {
    await SettingsAPI.deleteComponentProperty(key, currentPuId);
    showToast(`Parameter '${key}' deleted`, 'info');
    loadComponentProperties();
  } catch (err) {
    console.error('Failed to delete parameter:', err);
    showToast(err.message, 'error');
  }
}

/* ==========================================================================
   Stage & Sub-Assembly Customization Controller (Multi-Level Cards Flow)
   ========================================================================== */
let stagesList = [];
let currentStageInputs = [];
let currentStageSources = [];
let currentEditingIsFirstUnit = false;
let currentEditingStageKey = '';
let currentStageOutputs = [];
let currentView = 'overview'; // 'overview', 'inventory', 'build', 'customize'
let currentCustomizationContext = 'overview'; // 'overview', 'inventory', or 'build'
let currentEditingStageId = null;

function getUnitIcon(stage, isDivision = false, isDivisionWorkCenter = false) {
  const key = String((stage && stage.stage_key) || '').toUpperCase();
  const name = String((stage && stage.name) || '').toUpperCase();
  const text = `${key} ${name}`;
  if (text.includes('RECEIVE') || text.includes('INTAKE')) return '📥';
  if (text.includes('INSPECT') || text.includes('VERIFY')) return '🔍';
  if (text.includes('STORE') || text.includes('INVENTORY') || text.includes('STOCK')) return '📦';
  if (text.includes('KIT')) return '📋';
  if (text.includes('TEST') || text.includes('QA')) return '🧪';
  if (text.includes('CALIBRAT') || text.includes('ALIGN')) return '🎯';
  if (text.includes('PACK')) return '🎁';
  if (text.includes('RELEASE') || text.includes('SHIP')) return '🛡️';
  if (isDivision) return '🏛️';
  if (isDivisionWorkCenter) return '⚙️';
  return '⚙️';
}

async function loadCustomizationStages() {
  try {
    const res = await SettingsAPI.listCustomizationStages(currentPuId);
    if (!res.success) throw new Error(res.error || 'Failed to fetch stages');
    stagesList = res.data || [];

    // Keep active view rendered
    if (currentView === 'inventory') {
      renderInventorySubunits();
    } else if (currentView === 'build') {
      renderBuildSubassemblies();
    } else if (currentView === 'customize' && currentEditingStageId) {
      // Re-populate if currently editing
      const st = stagesList.find(s => String(s.id) === String(currentEditingStageId));
      if (st) populateUnitForm(st);
    } else {
      renderStagesOverview();
    }
  } catch (err) {
    console.error('Failed to load stages:', err);
    const grid = document.getElementById('high-level-stages-grid');
    if (grid) grid.innerHTML = `<div class="col-span-3 py-6 text-center text-rose-500 font-semibold">Error loading stages: ${err.message}</div>`;
  }
}

/* --- Build Unit Helpers & Reordering --- */
let currentActiveBuildStageKey = null;
let currentActiveBuildStageId = null;

function isTopLevelBuildStage(st) {
  if (!st) return false;
  if (st.is_subassembly || (st.parent_stage_key && String(st.parent_stage_key).trim() !== '')) return false;
  if (currentActiveBuildStageId && String(st.id) === String(currentActiveBuildStageId)) return true;
  if (currentActiveBuildStageKey && st.stage_key === currentActiveBuildStageKey) return true;
  if (st.stage_key === 'BUILD' || st.stage_key === 'ASSEMBLY' || st.stage_key === 'SUBASSEMBLY' || st.stage_key === 'MAIN_ASSEMBLY' || st.assembly_type === 'BUILD_UNIT') return true;
  if ((st.stage_key && (st.stage_key.toUpperCase().includes('BUILD') || st.stage_key.toUpperCase().includes('ASSEMBLY'))) || (st.name && (st.name.toLowerCase().includes('build') || st.name.toLowerCase().includes('assembly')))) return true;
  if (stagesList && stagesList.some(s => s.parent_stage_key === st.stage_key && s.is_subassembly)) return true;
  return false;
}

function getTopLevelBuildStage() {
  if (currentActiveBuildStageId) {
    const activeById = stagesList.find(s => String(s.id) === String(currentActiveBuildStageId));
    if (activeById && isTopLevelBuildStage(activeById)) return activeById;
  }
  if (currentActiveBuildStageKey) {
    const activeByKey = stagesList.find(s => s.stage_key === currentActiveBuildStageKey);
    if (activeByKey && isTopLevelBuildStage(activeByKey)) return activeByKey;
  }
  const found = stagesList.find(s => isTopLevelBuildStage(s));
  if (found) return found;
  return stagesList.find(s => (!s.parent_stage_key || String(s.parent_stage_key).trim() === '') && !s.is_subassembly && (s.stage_key === 'BUILD' || s.assembly_type === 'BUILD_UNIT')) || null;
}

async function customizeTopLevelBuildUnit(stageIdOrKey = null) {
  try {
    if (!stagesList || stagesList.length === 0) {
      await loadCustomizationStages();
    }
    let targetStage = null;
    if (stageIdOrKey) {
      targetStage = stagesList.find(s => String(s.id) === String(stageIdOrKey) || s.stage_key === String(stageIdOrKey));
    }
    if (!targetStage && currentActiveBuildStageId) {
      targetStage = stagesList.find(s => String(s.id) === String(currentActiveBuildStageId));
    }
    if (!targetStage && currentActiveBuildStageKey) {
      targetStage = stagesList.find(s => s.stage_key === currentActiveBuildStageKey);
    }
    if (!targetStage) {
      targetStage = getTopLevelBuildStage();
    }
    if (targetStage) {
      await showUnitCustomizationView(targetStage.id, 'build');
    } else {
      showToast('Top-level Build unit not found', 'error');
    }
  } catch (err) {
    console.error('Failed to customize top-level build unit:', err);
    showToast('Failed to open build unit customization: ' + err.message, 'error');
  }
}

function compareStagesByOrder(a, b) {
  const seqDiff = (a.sequence_num ?? 0) - (b.sequence_num ?? 0);
  if (seqDiff !== 0) return seqDiff;
  return String(a.id || '').localeCompare(String(b.id || ''));
}

async function reorderStage(event, stageId, direction) {
  if (event && event.preventDefault) event.preventDefault();
  if (event && event.stopPropagation) event.stopPropagation();
  try {
    const res = await SettingsAPI.reorderCustomizationStages(stageId, direction, currentPuId);
    if (res && res.data) {
      stagesList = res.data;
    } else {
      await loadCustomizationStages();
    }
    renderStagesOverview();
    if (currentView === 'inventory') {
      renderInventorySubunits();
    } else if (currentView === 'build') {
      renderBuildSubassemblies(currentActiveBuildStageKey);
    } else if (currentView === 'customize') {
      const currentKey = document.getElementById('stage-key-input')?.value.trim().toUpperCase();
      if (currentKey) renderGroupMembers(currentKey);
    }
    showToast('Order updated successfully', 'success');
  } catch (err) {
    console.error('Failed to reorder unit:', err);
    showToast('Failed to reorder unit: ' + err.message, 'error');
  }
}

/* --- View 1: High-Level Stages Cards (3 Columns) --- */
function renderStagesOverview() {
  const grid = document.getElementById('high-level-stages-grid');
  if (!grid) return;

  // Filter high-level stages: root stages where parent_stage_key is empty and not subassembly
  const highLevel = stagesList.filter(s => !s.parent_stage_key && !s.is_subassembly);
  highLevel.sort(compareStagesByOrder);

  if (highLevel.length === 0) {
    grid.innerHTML = `
      <div class="col-span-3 py-10 text-center text-gray-400 bg-white rounded-2xl border border-dashed border-gray-200">
        <span class="text-3xl block mb-2">🏭</span>
        <p class="font-bold text-gray-700 text-sm">No high-level stages defined yet.</p>
        <p class="text-xs text-gray-400 mt-1">Click "+ Define High-Level Stage" above to create sequential lifecycle stages.</p>
      </div>
    `;
    return;
  }

  grid.innerHTML = highLevel.map((st, idx) => {
    const childUnits = stagesList.filter(s => s.parent_stage_key === st.stage_key);
    const childCount = childUnits.length;
    const isDivision = Boolean(
      st.is_division ||
      st.is_composite_unit ||
      st.unit_category === 'DIVISION' ||
      st.unit_category === 'COMPOSITE_UNIT' ||
      st.unit_category === 'GROUP' ||
      st.unit_category === 'PARENT' ||
      childCount > 0
    );
    const isDivisionWorkCenter = !isDivision && Boolean(st.parent_stage_key);
    const icon = getUnitIcon(st, isDivision, isDivisionWorkCenter);
    const sourceLabel = (st.is_first_work_center || st.is_first_operational_unit)
      ? 'Master BoM'
      : `${(st.source_stages || []).length} src`;
    const outputsCount = (st.output_items || []).length;
    const propsCount = (st.assigned_parameters || []).length;
    const isFirst = idx === 0;
    const isLast = idx === highLevel.length - 1;

    const seqNum = st.sequence_num || (idx + 1);
    const cardTooltip = escapeHtml(
      st.description || (isDivision
        ? `${st.name} — Division (${childCount} ${childCount === 1 ? 'Work Center' : 'Work Centers'})`
        : `${st.name} — Work Center`)
    );
    const circleColor = isDivision
      ? 'from-amber-500 to-orange-600'
      : 'from-indigo-600 to-teal-600';

    return `
      <div onclick="handleStageCardClick('${st.stage_key}', '${st.id}')"
           title="${cardTooltip}"
           class="group bg-white border border-gray-200 hover:border-indigo-500 hover:ring-2 hover:ring-indigo-300/60 hover:shadow-lg rounded-2xl p-5 transition-all duration-200 cursor-pointer flex flex-col justify-between relative overflow-hidden card-hover-effect">
        
        <!-- Top Row: Sequence Number Circle & Reorder Controls -->
        <div>
          <div class="flex items-center justify-between mb-3.5 text-xs">
            <div class="flex items-center space-x-2">
              <span class="w-7 h-7 rounded-full bg-gradient-to-br ${circleColor} text-white font-extrabold text-xs inline-flex items-center justify-center shadow-xs shrink-0"
                    title="Stage ${seqNum}">
                ${seqNum}
              </span>
              <!-- 1-Click Reorder Controls -->
              <div class="flex items-center space-x-0.5 bg-slate-100 p-0.5 rounded-md border border-slate-200 text-[10px]" title="Reorder Stage Sequence">
                <button type="button" onclick="reorderStage(event, '${st.id}', 'up')"
                        class="px-1.5 py-0.5 hover:bg-white rounded transition-colors ${isFirst ? 'opacity-30 cursor-not-allowed text-gray-400' : 'text-gray-700 hover:text-indigo-600 font-bold'}"
                        ${isFirst ? 'disabled' : ''} title="Move Earlier">◀</button>
                <button type="button" onclick="reorderStage(event, '${st.id}', 'down')"
                        class="px-1.5 py-0.5 hover:bg-white rounded transition-colors ${isLast ? 'opacity-30 cursor-not-allowed text-gray-400' : 'text-gray-700 hover:text-indigo-600 font-bold'}"
                        ${isLast ? 'disabled' : ''} title="Move Later">▶</button>
              </div>
            </div>
            <span class="text-xl shrink-0">${icon}</span>
          </div>

          <!-- Full Name, Full Code, and Unit Type Below -->
          <div class="space-y-1.5 mb-4">
            <h4 class="text-base font-extrabold text-gray-900 group-hover:text-indigo-600 transition-colors leading-snug break-words cursor-help"
                title="${cardTooltip}">
              ${st.name}
            </h4>
            <div class="font-mono text-[11px] font-bold text-slate-500 uppercase tracking-wider break-all">
              ${st.stage_key}
            </div>
            <div class="pt-0.5">
              <span class="inline-block px-2.5 py-0.5 rounded-md text-[10px] font-bold ${isDivision ? 'bg-amber-100 text-amber-900 border border-amber-300' : 'bg-indigo-50 text-indigo-800 border border-indigo-200'}">
                ${isDivision ? 'Division' : 'Work Center'}
              </span>
            </div>
          </div>
        </div>

        <!-- Bottom Summary Section -->
        <div class="pt-3 border-t border-gray-200/80">
          ${isDivision ? `
            <div class="flex items-center justify-between text-xs">
              <span class="text-[10px] uppercase tracking-wider font-bold text-gray-500">Work Centers</span>
              <span class="text-sm font-extrabold font-mono text-amber-800 underline decoration-amber-500 decoration-2 underline-offset-4">
                ${childCount}
              </span>
            </div>
          ` : `
            <div class="grid grid-cols-2 gap-2.5 text-[11px]">
              <div class="p-2 bg-slate-50/90 border border-slate-200/80 rounded-lg">
                <span class="text-gray-400 block text-[9px] uppercase font-bold">Work BoM</span>
                <span class="font-bold text-gray-800">${sourceLabel} / ${outputsCount} out</span>
              </div>
              <div class="p-2 bg-slate-50/90 border border-slate-200/80 rounded-lg text-center">
                <span class="text-gray-400 block text-[9px] uppercase font-bold">Parameters</span>
                <span class="text-sm font-extrabold font-mono text-gray-900">${propsCount}</span>
              </div>
            </div>
          `}
        </div>

      </div>
    `;
  }).join('');
}

/* --- View 2: Inventory Sub-Units (Receive, Verify, Scan) (3 Columns) --- */
function renderInventorySubunits() {
  const grid = document.getElementById('inventory-subunits-grid');
  if (!grid) return;

  const subunits = stagesList.filter(s => s.parent_stage_key === 'INVENTORY' || ['RECEIVE', 'VERIFY', 'SCAN', 'VERIFY_STORE', 'INSPECT', 'STORE', 'STORE_KIT'].includes(s.stage_key));
  subunits.sort(compareStagesByOrder);

  if (subunits.length === 0) {
    grid.innerHTML = `
      <div class="col-span-3 py-10 text-center text-gray-400 bg-white rounded-2xl border border-dashed border-gray-200">
        <span class="text-3xl block mb-2">📦</span>
        <p class="font-bold text-gray-700 text-sm">No inventory sub-units defined yet.</p>
        <p class="text-xs text-gray-400 mt-1">Click "+ Define Inventory Sub-Unit" to add intake and storage units.</p>
      </div>
    `;
    return;
  }

  grid.innerHTML = subunits.map((s, idx) => {
    const isReceive = s.stage_key === 'RECEIVE';
    const isVerify = s.stage_key === 'VERIFY' || s.stage_key === 'VERIFY_STORE' || s.stage_key === 'INSPECT';
    const isScan = s.stage_key === 'SCAN' || s.stage_key === 'STORE' || s.stage_key === 'STORE_KIT';
    const icon = getUnitIcon(s, false, true);
    const inputsCount = s.is_first_operational_unit ? 'Master BoM' : `${(s.source_stages || []).length} src`;
    const propsCount = (s.assigned_parameters || []).length;
    const isFirst = idx === 0;
    const isLast = idx === subunits.length - 1;

    let subLabel = 'Inventory Work Center';
    if (isReceive) subLabel = '1.1 Intake / Receive';
    else if (isVerify) subLabel = '1.2 Verify';
    else if (isScan) subLabel = '1.3 Scan';

    const seqNum = s.sequence_num || (idx + 1);
    const subTooltip = escapeHtml(s.description || 'Inventory sub-unit operation');

    return `
      <div onclick="showUnitCustomizationView('${s.id}', 'inventory')"
           title="${subTooltip}"
           class="group bg-white border border-gray-200 hover:border-blue-400 hover:shadow-lg rounded-2xl p-5 transition-all duration-200 cursor-pointer flex flex-col justify-between relative overflow-hidden card-hover-effect">
        <div>
          <!-- Top Row -->
          <div class="flex items-center justify-between mb-3 text-xs">
            <div class="flex items-center space-x-2">
              <span class="w-7 h-7 rounded-full bg-gradient-to-br from-sky-600 to-teal-600 text-white font-extrabold text-xs inline-flex items-center justify-center shadow-xs shrink-0"
                    title="Stage ${seqNum}">
                ${seqNum}
              </span>
              <div class="flex items-center space-x-0.5 bg-slate-100 p-0.5 rounded-md border border-slate-200 text-[10px]" title="Reorder Work Center Sequence">
                <button type="button" onclick="reorderStage(event, '${s.id}', 'up')"
                        class="px-1.5 py-0.5 hover:bg-white rounded transition-colors ${isFirst ? 'opacity-30 cursor-not-allowed text-gray-400' : 'text-gray-700 hover:text-blue-600 font-bold'}"
                        ${isFirst ? 'disabled' : ''} title="Move Earlier">◀</button>
                <button type="button" onclick="reorderStage(event, '${s.id}', 'down')"
                        class="px-1.5 py-0.5 hover:bg-white rounded transition-colors ${isLast ? 'opacity-30 cursor-not-allowed text-gray-400' : 'text-gray-700 hover:text-blue-600 font-bold'}"
                        ${isLast ? 'disabled' : ''} title="Move Later">▶</button>
              </div>
            </div>
            <span class="px-2 py-0.5 rounded font-bold text-[10px] bg-blue-100 text-blue-800 border border-blue-200">
              ${subLabel}
            </span>
          </div>

          <!-- Title & Code -->
          <div class="space-y-1 mb-3">
            <div class="flex items-center space-x-2">
              <span class="text-xl">${icon}</span>
              <h4 class="text-sm font-extrabold text-gray-900 group-hover:text-blue-700 transition-colors cursor-help" title="${subTooltip}">
                ${s.name}
              </h4>
            </div>
            <div class="font-mono text-[10px] font-bold text-gray-400 uppercase">
              ${s.stage_key}
            </div>
          </div>
        </div>

        <div>
          <!-- Summary Pills -->
          <div class="mb-4 grid grid-cols-2 gap-2 text-[11px]">
            <div class="p-1.5 bg-slate-50 border border-slate-100 rounded-lg text-center">
              <span class="font-bold text-gray-800">${inputsCount}</span>
              <span class="text-[10px] text-gray-500 block">BoM Inputs</span>
            </div>
            <div class="p-1.5 bg-slate-50 border border-slate-100 rounded-lg text-center">
              <span class="font-bold text-gray-800">${propsCount}</span>
              <span class="text-[10px] text-gray-500 block">Parameters</span>
            </div>
          </div>

          <!-- Footer CTA -->
          <div class="pt-3 border-t border-gray-100 flex items-center justify-between text-xs">
            <span class="font-bold text-blue-700 flex items-center space-x-1 group-hover:translate-x-1 transition-transform">
              <span>Customize Unit</span><span>→</span>
            </span>
            <span class="text-[10px] text-gray-400 font-mono">Level 2</span>
          </div>
        </div>
      </div>
    `;
  }).join('');
}

/* --- View 3: Build Sub-Assemblies & Assemblies (3 Columns) --- */
function renderBuildSubassemblies(buildStageKey = null) {
  const grid = document.getElementById('build-subassemblies-grid');
  if (!grid) return;

  const topBuild = buildStageKey 
    ? stagesList.find(s => s.stage_key === buildStageKey) 
    : getTopLevelBuildStage();
  const parentKey = topBuild ? topBuild.stage_key : 'BUILD';

  if (topBuild) {
    currentActiveBuildStageKey = topBuild.stage_key;
    currentActiveBuildStageId = topBuild.id;
  }

  // Update dynamic titles in settings.html
  const breadcrumbTitle = document.getElementById('build-view-breadcrumb-title');
  const headerTitle = document.getElementById('build-view-header-title');
  const headerSubtitle = document.getElementById('build-view-header-subtitle');
  const btnCustTop = document.getElementById('btn-customize-top-build');

  if (topBuild) {
    if (breadcrumbTitle) {
      breadcrumbTitle.textContent = `${topBuild.name} (${topBuild.stage_key}) - Level 1: Units`;
    }
    if (headerTitle) {
      headerTitle.textContent = `${topBuild.name} (${topBuild.stage_key}): Units`;
    }
    if (headerSubtitle) {
      headerSubtitle.textContent = `Modular units operating under ${topBuild.name}. Click any card to customize individual inputs, outputs, and parameters.`;
    }
    if (btnCustTop) {
      btnCustTop.onclick = (e) => {
        if (e && e.stopPropagation) e.stopPropagation();
        showUnitCustomizationView(topBuild.id, 'build');
      };
      btnCustTop.title = `Customize Division: ${topBuild.name} (${topBuild.stage_key})`;
    }
  }

  // Filter subunits strictly belonging to this composite unit so ordering operates on true siblings
  const subassemblies = stagesList.filter(s => s.parent_stage_key === parentKey);
  subassemblies.sort(compareStagesByOrder);

  if (subassemblies.length === 0) {
    grid.innerHTML = `
      <div class="col-span-3 py-10 text-center text-gray-400 bg-white rounded-2xl border border-dashed border-gray-200">
        <span class="text-3xl block mb-2">⚙️</span>
        <p class="font-bold text-gray-700 text-sm">No Work Centers defined under ${topBuild ? topBuild.name : 'Division'} yet.</p>
        <p class="text-xs text-gray-400 mt-1">Click "+ Define Work Center" to add modular Work Centers.</p>
      </div>
    `;
    return;
  }

  grid.innerHTML = subassemblies.map((s, idx) => {
    const isMainAssembly = s.stage_key.includes('MAIN') || s.stage_key.includes('INTEGRATION');
    const inputsCount = s.is_first_operational_unit ? 'Master BoM' : `${(s.source_stages || []).length} src`;
    const propsCount = (s.assigned_parameters || []).length;
    const isFirst = idx === 0;
    const isLast = idx === subassemblies.length - 1;

    const seqNum = s.sequence_num || (idx + 1);
    const subTooltip = escapeHtml(s.description || 'Modular unit operation');

    return `
      <div onclick="showUnitCustomizationView('${s.id}', 'build')"
           title="${subTooltip}"
           class="group bg-white border border-gray-200 hover:border-purple-400 hover:shadow-lg rounded-2xl p-5 transition-all duration-200 cursor-pointer flex flex-col justify-between relative overflow-hidden card-hover-effect">
        
        <div>
          <!-- Top Row: Unit Sequence Circle, Reorder Controls & Type Badge -->
          <div class="flex items-center justify-between mb-3 text-xs">
            <div class="flex items-center space-x-2">
              <span class="w-7 h-7 rounded-full bg-gradient-to-br from-indigo-600 to-teal-600 text-white font-extrabold text-xs inline-flex items-center justify-center shadow-xs shrink-0"
                    title="Stage ${seqNum}">
                ${seqNum}
              </span>
              <div class="flex items-center space-x-0.5 bg-slate-100 p-0.5 rounded-md border border-slate-200 text-[10px]" title="Reorder Work Center Sequence">
                <button type="button" onclick="reorderStage(event, '${s.id}', 'up')"
                        class="px-1.5 py-0.5 hover:bg-white rounded transition-colors ${isFirst ? 'opacity-30 cursor-not-allowed text-gray-400' : 'text-gray-700 hover:text-purple-600 font-bold'}"
                        ${isFirst ? 'disabled' : ''} title="Move Earlier">◀</button>
                <button type="button" onclick="reorderStage(event, '${s.id}', 'down')"
                        class="px-1.5 py-0.5 hover:bg-white rounded transition-colors ${isLast ? 'opacity-30 cursor-not-allowed text-gray-400' : 'text-gray-700 hover:text-purple-600 font-bold'}"
                        ${isLast ? 'disabled' : ''} title="Move Later">▶</button>
              </div>
            </div>
            <span class="px-2 py-0.5 rounded font-bold text-[10px] ${isMainAssembly ? 'bg-indigo-100 text-indigo-800 border border-indigo-200' : 'bg-purple-100 text-purple-800 border border-purple-200'}">
              ${isMainAssembly ? 'Main Unit' : 'Unit'}
            </span>
          </div>

          <!-- Title & Code -->
          <div class="space-y-1 mb-3">
            <div class="font-mono text-[10px] font-bold text-gray-400 uppercase">
              ${s.stage_key}
            </div>
            <h4 class="text-sm font-extrabold text-gray-900 group-hover:text-purple-700 transition-colors cursor-help" title="${subTooltip}">
              ${s.name}
            </h4>
          </div>
        </div>

        <div>
          <!-- Output Product Yield -->
          <div class="mb-3 p-2 bg-slate-50 border border-slate-100 rounded-lg">
            <span class="text-gray-400 block text-[9px] uppercase font-bold">Yielded Product (BoM)</span>
            ${s.output_product_code ? `
              <div class="flex items-center space-x-1.5 mt-0.5">
                <span class="font-mono font-bold text-xs text-purple-900">${s.output_product_code}</span>
                <span class="text-[10px] text-gray-600 truncate">${s.output_product_name || ''}</span>
              </div>
            ` : `
              <span class="text-[10px] text-gray-400 italic">No output product set</span>
            `}
          </div>

          <!-- Summary Pills -->
          <div class="mb-4 grid grid-cols-2 gap-2 text-[11px]">
            <div class="p-1.5 bg-slate-50 border border-slate-100 rounded-lg text-center">
              <span class="font-bold text-gray-800">${inputsCount}</span>
              <span class="text-[10px] text-gray-500 block">BoM Inputs</span>
            </div>
            <div class="p-1.5 bg-slate-50 border border-slate-100 rounded-lg text-center">
              <span class="font-bold text-gray-800">${propsCount}</span>
              <span class="text-[10px] text-gray-500 block">Parameters</span>
            </div>
          </div>

          <!-- Footer CTA -->
          <div class="pt-3 border-t border-gray-100 flex items-center justify-between text-xs">
            <span class="font-bold text-purple-700 flex items-center space-x-1 group-hover:translate-x-1 transition-transform">
              <span>Customize Unit</span><span>→</span>
            </span>
            <span class="text-[10px] text-gray-400 font-mono">Level 2</span>
          </div>
        </div>

      </div>
    `;
  }).join('');
}

/* --- View Switching Logic --- */
function showStagesOverviewView() {
  currentView = 'overview';
  const vOverview = document.getElementById('stages-view-overview');
  const vInv = document.getElementById('stages-view-inventory');
  const vBuild = document.getElementById('stages-view-build');
  const vCustomize = document.getElementById('stages-view-customize');

  if (vOverview) vOverview.classList.remove('hidden');
  if (vInv) vInv.classList.add('hidden');
  if (vBuild) vBuild.classList.add('hidden');
  if (vCustomize) vCustomize.classList.add('hidden');

  renderStagesOverview();
}

function showInventorySubunitsView() {
  currentView = 'inventory';
  const vOverview = document.getElementById('stages-view-overview');
  const vInv = document.getElementById('stages-view-inventory');
  const vBuild = document.getElementById('stages-view-build');
  const vCustomize = document.getElementById('stages-view-customize');

  if (vOverview) vOverview.classList.add('hidden');
  if (vInv) vInv.classList.remove('hidden');
  if (vBuild) vBuild.classList.add('hidden');
  if (vCustomize) vCustomize.classList.add('hidden');

  renderInventorySubunits();
}

function showBuildSubassembliesView(buildStageKey = null) {
  currentView = 'build';
  const vOverview = document.getElementById('stages-view-overview');
  const vInv = document.getElementById('stages-view-inventory');
  const vBuild = document.getElementById('stages-view-build');
  const vCustomize = document.getElementById('stages-view-customize');

  if (vOverview) vOverview.classList.add('hidden');
  if (vInv) vInv.classList.add('hidden');
  if (vBuild) vBuild.classList.remove('hidden');
  if (vCustomize) vCustomize.classList.add('hidden');

  renderBuildSubassemblies(buildStageKey);
}

async function showUnitCustomizationView(stageId, returnContext = 'overview') {
  try {
    currentView = 'customize';
    currentCustomizationContext = returnContext;
    currentEditingStageId = stageId;

    // 1. Ensure stages list is loaded
    if (!stagesList || stagesList.length === 0) {
      await loadCustomizationStages();
    }

    // 2. Find stage by id OR by stage_key
    const stage = stagesList.find(s => String(s.id) === String(stageId) || s.stage_key === String(stageId));
    if (!stage) {
      console.warn('Stage unit not found for ID/Key:', stageId, 'Available stages:', stagesList);
      showToast('Stage unit not found', 'error');
      showStagesOverviewView();
      return;
    }

    // Set canonical ID
    currentEditingStageId = stage.id;

    // 3. Ensure Master BoM and Properties are loaded (non-fatal if fail)
    if (masterBomList.length === 0) {
      await loadMasterBomComponents().catch(e => console.warn('Non-fatal: BoM fetch failed:', e));
    }
    if (componentPropertiesList.length === 0) {
      await loadComponentProperties().catch(e => console.warn('Non-fatal: Properties fetch failed:', e));
    }

    // 4. Ensure Tab Pane for Stages is active and visible
    const stagesPane = document.getElementById('tab-pane-stages');
    const bomPane = document.getElementById('tab-pane-bom');
    const paramsPane = document.getElementById('tab-pane-parameters');
    const stagesBtn = document.getElementById('tab-btn-stages');
    const bomBtn = document.getElementById('tab-btn-bom');
    const paramsBtn = document.getElementById('tab-btn-parameters');
    if (stagesPane) stagesPane.classList.remove('hidden');
    if (bomPane) bomPane.classList.add('hidden');
    if (paramsPane) paramsPane.classList.add('hidden');
    if (stagesBtn) stagesBtn.classList.add('active');
    if (bomBtn) bomBtn.classList.remove('active');
    if (paramsBtn) paramsBtn.classList.remove('active');

    // 5. Switch internal stage views
    const vOverview = document.getElementById('stages-view-overview');
    const vInv = document.getElementById('stages-view-inventory');
    const vBuild = document.getElementById('stages-view-build');
    const vCustomize = document.getElementById('stages-view-customize');

    if (vOverview) vOverview.classList.add('hidden');
    if (vInv) vInv.classList.add('hidden');
    if (vBuild) vBuild.classList.add('hidden');
    if (vCustomize) vCustomize.classList.remove('hidden');

    // 6. Breadcrumbs
    const bContainer = document.getElementById('unit-customization-breadcrumb-container');
    if (bContainer) {
      if (typeof returnContext === 'string' && returnContext.startsWith('parent:')) {
        const parentId = returnContext.slice('parent:'.length);
        const parentStage = stagesList.find(s => String(s.id) === String(parentId));
        const parentLabel = parentStage ? parentStage.name : 'Division';
        bContainer.innerHTML = `
          <button type="button" onclick="showStagesOverviewView()" class="hover:text-indigo-600 font-bold flex items-center space-x-1 text-indigo-600">
            <span>←</span><span>Divisions &amp; Work Centers</span>
          </button>
          <span>/</span>
          <button type="button" onclick="showUnitCustomizationView('${escapeHtml(parentId)}', 'overview')" class="hover:text-amber-700 font-bold text-amber-800">
            ${escapeHtml(parentLabel)}
          </button>
          <span>/</span>
          <span class="font-bold text-gray-800 uppercase tracking-wider text-[11px]">${escapeHtml(stage.name)}</span>
        `;
      } else if (returnContext === 'inventory') {
        bContainer.innerHTML = `
          <button type="button" onclick="showInventorySubunitsView()" class="hover:text-blue-600 font-bold flex items-center space-x-1 text-blue-700">
            <span>←</span><span>Inventory Sub-Units (Receive, Inspect, Store)</span>
          </button>
          <span>/</span>
          <span class="font-bold text-gray-800 uppercase tracking-wider text-[11px]">${escapeHtml(stage.name)}</span>
        `;
      } else if (returnContext === 'build') {
        const buildKey = stage.parent_stage_key || (isTopLevelBuildStage(stage) ? stage.stage_key : 'BUILD');
        bContainer.innerHTML = `
          <button type="button" onclick="showBuildSubassembliesView('${escapeHtml(buildKey)}')" class="hover:text-indigo-600 font-bold flex items-center space-x-1 text-purple-700">
            <span>←</span><span>Build Sub-Assemblies &amp; Assemblies</span>
          </button>
          <span>/</span>
          <span class="font-bold text-gray-800 uppercase tracking-wider text-[11px]">${escapeHtml(stage.name)}</span>
        `;
      } else {
        bContainer.innerHTML = `
          <button type="button" onclick="showStagesOverviewView()" class="hover:text-indigo-600 font-bold flex items-center space-x-1 text-indigo-600">
            <span>←</span><span>Divisions &amp; Work Centers</span>
          </button>
          <span>/</span>
          <span class="font-bold text-gray-800 uppercase tracking-wider text-[11px]">${escapeHtml(stage.name)}</span>
        `;
      }
    }

    populateUnitForm(stage);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  } catch (err) {
    console.error('Failed to open unit customization view:', err);
    showToast('Failed to open unit customization: ' + err.message, 'error');
  }
}

async function openAddStagePage(type = 'pipeline') {
  currentView = 'customize';
  currentCustomizationContext = (type === 'inventory_subunit' ? 'inventory' : (type === 'subassembly' ? 'build' : 'overview'));
  currentEditingStageId = null;

  if (masterBomList.length === 0) await loadMasterBomComponents();
  if (componentPropertiesList.length === 0) await loadComponentProperties();

  const stagesPane = document.getElementById('tab-pane-stages');
  const bomPane = document.getElementById('tab-pane-bom');
  const paramsPane = document.getElementById('tab-pane-parameters');
  const stagesBtn = document.getElementById('tab-btn-stages');
  const bomBtn = document.getElementById('tab-btn-bom');
  const paramsBtn = document.getElementById('tab-btn-parameters');
  if (stagesPane) stagesPane.classList.remove('hidden');
  if (bomPane) bomPane.classList.add('hidden');
  if (paramsPane) paramsPane.classList.add('hidden');
  if (stagesBtn) stagesBtn.classList.add('active');
  if (bomBtn) bomBtn.classList.remove('active');
  if (paramsBtn) paramsBtn.classList.remove('active');

  const vOverview = document.getElementById('stages-view-overview');
  const vInv = document.getElementById('stages-view-inventory');
  const vBuild = document.getElementById('stages-view-build');
  const vCustomize = document.getElementById('stages-view-customize');

  if (vOverview) vOverview.classList.add('hidden');
  if (vInv) vInv.classList.add('hidden');
  if (vBuild) vBuild.classList.add('hidden');
  if (vCustomize) vCustomize.classList.remove('hidden');

  // Breadcrumbs
  const bContainer = document.getElementById('unit-customization-breadcrumb-container');
  if (bContainer) {
    if (type === 'inventory_subunit') {
      bContainer.innerHTML = `
        <button type="button" onclick="showInventorySubunitsView()" class="hover:text-blue-600 font-bold flex items-center space-x-1 text-blue-700">
          <span>←</span><span>Inventory Sub-Units</span>
        </button>
        <span>/</span>
        <span class="font-bold text-gray-800 uppercase tracking-wider text-[11px]">Define New Inventory Sub-Unit</span>
      `;
    } else if (type === 'subassembly') {
      bContainer.innerHTML = `
        <button type="button" onclick="showBuildSubassembliesView()" class="hover:text-indigo-600 font-bold flex items-center space-x-1 text-purple-700">
          <span>←</span><span>Build Sub-Assemblies &amp; Assemblies</span>
        </button>
        <span>/</span>
        <span class="font-bold text-gray-800 uppercase tracking-wider text-[11px]">Define New Sub-Assembly</span>
      `;
    } else {
      bContainer.innerHTML = `
        <button type="button" onclick="showStagesOverviewView()" class="hover:text-indigo-600 font-bold flex items-center space-x-1 text-indigo-600">
          <span>←</span><span>High-Level Stages</span>
        </button>
        <span>/</span>
        <span class="font-bold text-gray-800 uppercase tracking-wider text-[11px]">Define New High-Level Stage</span>
      `;
    }
  }

  // Header & Classification
  let initialCategory = (type === 'parent' || type === 'group' || type === 'division') ? 'DIVISION' : 'WORK_CENTER';
  let initialParent = '';
  if (type === 'subassembly') {
    const topBuild = getTopLevelBuildStage();
    initialParent = topBuild ? topBuild.stage_key : 'BUILD';
  } else if (type === 'inventory_subunit') {
    initialParent = 'INVENTORY';
  }

  // Form Reset
  document.getElementById('stage-orig-id').value = '';
  const keyInput = document.getElementById('stage-key-input');
  keyInput.value = '';
  keyInput.readOnly = false;
  document.getElementById('stage-name-input').value = '';
  document.getElementById('stage-sequence-input').value = (stagesList.length + 1) * 10;
  document.getElementById('stage-desc-input').value = '';
  const roleInp = document.getElementById('stage-role-input');
  if (roleInp) roleInp.value = 'GENERAL';
  const dropCb = document.getElementById('stage-allow-drop-faulty');
  if (dropCb) dropCb.checked = false;

  resetStageMultiSelectDropdowns();
  populateStageModalDropdowns();

  // Re-assert parent Division selection after dropdowns are populated so it is never reset to None
  if (category === 'WORK_CENTER') {
    const savedParentKey = stage.parent_stage_key || stage.parent_division_key || '';
    populateParentStageSelect(savedParentKey);
    handleParentGroupChange(savedParentKey);
  }

  if (document.getElementById('stage-output-comp')) {
    document.getElementById('stage-output-comp').value = '';
  }

  currentStageInputs = [];
  currentStageSources = [];
  currentEditingIsFirstUnit = false;
  currentEditingStageKey = '';
  renderStageSourcesChecklist('');

  currentStageOutputs = [];
  renderStageOutputsList();

  // Reset checkboxes
  document.querySelectorAll('input[name="stage_property_checkbox"]').forEach(cb => { cb.checked = false; });
  updateStagePropertiesBadge();

  // Set default widgets
  const pEnable = document.getElementById('widget-printer-enable');
  if (pEnable) pEnable.checked = true;
  const pSize = document.getElementById('widget-printer-size');
  if (pSize) pSize.value = 'standard_sticker';
  const pQr = document.getElementById('widget-printer-qr');
  if (pQr) pQr.checked = true;

  const aEnable = document.getElementById('widget-autotag-enable');
  if (aEnable) aEnable.checked = true;
  const aPrefix = document.getElementById('widget-autotag-prefix');
  if (aPrefix) aPrefix.value = 'SN-';
  const aDigits = document.getElementById('widget-autotag-digits');
  if (aDigits) aDigits.value = 5;
  const aDate = document.getElementById('widget-autotag-date');
  if (aDate) aDate.checked = true;

  const sEnable = document.getElementById('widget-scanner-enable');
  if (sEnable) sEnable.checked = true;
  const sVerify = document.getElementById('widget-scanner-verify-bom');
  if (sVerify) sVerify.checked = true;

  const iEnable = document.getElementById('widget-instructions-enable');
  if (iEnable) iEnable.checked = false;
  const iTitle = document.getElementById('widget-instructions-title');
  if (iTitle) iTitle.value = 'Workstation Instructions';
  const iFile = document.getElementById('widget-instructions-file');
  if (iFile) iFile.value = '';
  renderInstructionsPdfStatus(null);

  // Set category & parent
  handleUnitCategoryChange(initialCategory);
  if (initialCategory === 'WORK_CENTER') {
    populateParentStageSelect(initialParent);
    const parentSelect = document.getElementById('stage-parent-input');
    if (parentSelect) parentSelect.value = initialParent;
    handleParentGroupChange(initialParent);
  }

  // Hide Delete button on new
  const delBtn = document.getElementById('btn-delete-stage-unit');
  if (delBtn) delBtn.classList.add('hidden');

  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function updateWidgetsBadge() {
  const p = document.getElementById('widget-printer-enable')?.checked;
  const a = document.getElementById('widget-autotag-enable')?.checked;
  const s = document.getElementById('widget-scanner-enable')?.checked;
  const pdf = document.getElementById('widget-instructions-enable')?.checked;
  let count = 0;
  if (p) count++;
  if (a) count++;
  if (s) count++;
  if (pdf) count++;
  const badge = document.getElementById('stage-widgets-count-badge');
  if (badge) {
    badge.innerText = `${count} Widget${count === 1 ? '' : 's'} Active`;
    if (count > 0) {
      badge.className = 'text-[11px] font-mono text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded border border-indigo-200 font-bold';
    } else {
      badge.className = 'text-[11px] font-mono text-gray-500 bg-gray-50 px-2 py-0.5 rounded border border-gray-200';
    }
  }
}

function _formatPdfSize(bytes) {
  const n = Number(bytes) || 0;
  if (n <= 0) return '0 B';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

function renderInstructionsPdfStatus(stage) {
  const container = document.getElementById('widget-instructions-current');
  if (!container) return;
  const pdfCfg = stage && stage.enabled_widgets && stage.enabled_widgets.instructions_pdf;
  if (!stage || !pdfCfg || !pdfCfg.has_pdf) {
    container.innerHTML = `<span class="text-gray-400 italic">No PDF uploaded yet. Select a .pdf file and click Upload PDF (or Save Customization).</span>`;
    return;
  }
  const viewerUrl = `instructions.html?pu=${encodeURIComponent(currentPuId || '')}&stage=${encodeURIComponent(stage.stage_key)}`;
  const sizeLabel = _formatPdfSize(pdfCfg.size_bytes);
  container.innerHTML = `
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="min-w-0 flex-1">
        <div class="font-bold text-sky-900 truncate" title="${escapeHtml(pdfCfg.filename)}">📄 ${escapeHtml(pdfCfg.filename)}</div>
        <div class="text-[10px] text-gray-500 font-mono">${sizeLabel}${pdfCfg.uploaded_by ? ` · by ${escapeHtml(pdfCfg.uploaded_by)}` : ''}</div>
      </div>
      <div class="flex items-center gap-1.5 shrink-0">
        <a href="${viewerUrl}" target="_blank" rel="noopener"
           class="px-2 py-1 rounded bg-sky-50 hover:bg-sky-100 text-sky-800 border border-sky-200 font-bold text-[10px] transition-colors">
          👁 Preview Slides
        </a>
        <button type="button" onclick="handleDeleteStageInstructionsPdf()"
                class="px-2 py-1 rounded bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 font-bold text-[10px] transition-colors">
          Remove
        </button>
      </div>
    </div>
  `;
}

async function handleUploadStageInstructionsPdf() {
  const stageId = document.getElementById('stage-orig-id')?.value;
  const fileInput = document.getElementById('widget-instructions-file');
  const file = fileInput && fileInput.files && fileInput.files[0];

  if (!file) {
    showToast('Please choose a PDF file first.', 'error');
    return;
  }
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    showToast('Only .pdf files are supported.', 'error');
    return;
  }
  if (!stageId) {
    showToast('New unit will upload this PDF automatically when you click Save Customization.', 'info');
    return;
  }

  const btn = document.getElementById('btn-upload-instructions-pdf');
  const titleVal = document.getElementById('widget-instructions-title')?.value.trim() || 'Workstation Instructions';
  const enableCb = document.getElementById('widget-instructions-enable');
  if (enableCb && !enableCb.checked) {
    enableCb.checked = true;
    updateWidgetsBadge();
  }

  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Uploading...';
  }
  try {
    const res = await SettingsAPI.uploadStageInstructionsPdf(stageId, file, titleVal, true);
    const updatedStage = res && res.data;
    if (updatedStage) {
      const idx = stagesList.findIndex(s => String(s.id) === String(updatedStage.id));
      if (idx !== -1) stagesList[idx] = updatedStage;
      renderInstructionsPdfStatus(updatedStage);
    }
    if (fileInput) fileInput.value = '';
    showToast(`Uploaded instructions PDF '${file.name}' successfully.`, 'success');
  } catch (err) {
    console.error('PDF upload failed:', err);
    showToast(err.message || 'Failed to upload instructions PDF', 'error');
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = '⬆ Upload PDF';
    }
  }
}

async function handleDeleteStageInstructionsPdf() {
  const stageId = document.getElementById('stage-orig-id')?.value;
  if (!stageId) return;
  if (!confirm('Remove the uploaded instructions PDF from this unit?')) return;
  try {
    const res = await SettingsAPI.deleteStageInstructionsPdf(stageId);
    const updatedStage = res && res.data;
    if (updatedStage) {
      const idx = stagesList.findIndex(s => String(s.id) === String(updatedStage.id));
      if (idx !== -1) stagesList[idx] = updatedStage;
      renderInstructionsPdfStatus(updatedStage);
    }
    showToast('Instructions PDF removed.', 'info');
  } catch (err) {
    console.error('PDF delete failed:', err);
    showToast(err.message || 'Failed to remove instructions PDF', 'error');
  }
}

function populateParentStageSelect(selectedParentKey = '') {
  const select = document.getElementById('stage-parent-input');
  if (!select) return;
  const currentId = document.getElementById('stage-orig-id')?.value;
  // Candidates: Divisions (strictly from database unit_category / is_division / child relationships)
  const divisions = stagesList.filter(s => {
    if (currentId && String(s.id) === String(currentId)) return false;
    const hasChildren = stagesList.some(ch => ch.parent_stage_key === s.stage_key);
    return Boolean(
      s.is_division ||
      s.is_composite_unit ||
      s.unit_category === 'DIVISION' ||
      s.unit_category === 'COMPOSITE_UNIT' ||
      s.unit_category === 'GROUP' ||
      s.unit_category === 'PARENT' ||
      s.assembly_type === 'DIVISION' ||
      s.assembly_type === 'COMPOSITE_UNIT' ||
      s.assembly_type === 'GROUP_CONTAINER' ||
      hasChildren
    );
  });

  select.innerHTML = '<option value="">-- None (Top-Level Work Center) --</option>' + divisions.map(p => `
    <option value="${escapeHtml(p.stage_key)}" ${p.stage_key === selectedParentKey ? 'selected' : ''}>
      ${escapeHtml(p.name)} (${escapeHtml(p.stage_key)})
    </option>
  `).join('');
  if (selectedParentKey) {
    select.value = selectedParentKey;
  }
}

function handleParentGroupChange(parentKey) {
  const badgeEl = document.getElementById('unit-form-badge');
  const iconEl = document.getElementById('unit-form-icon');
  const categorySelect = document.getElementById('unit-category-input');
  if (categorySelect && categorySelect.value !== 'DIVISION') {
    categorySelect.value = 'WORK_CENTER';
  }
  if (parentKey) {
    const parent = stagesList.find(s => s.stage_key === parentKey);
    const parentName = parent ? parent.name : parentKey;
    if (iconEl) iconEl.innerText = '⚙️';
    if (badgeEl) {
      badgeEl.innerHTML = `
        <span class="px-2.5 py-0.5 rounded font-bold text-xs bg-indigo-100 text-indigo-800 border border-indigo-200">
          ⚙️ Work Center in ${escapeHtml(parentName)}
        </span>
      `;
    }
  } else {
    if (iconEl) iconEl.innerText = '⚙️';
    if (badgeEl) {
      badgeEl.innerHTML = `
        <span class="px-2.5 py-0.5 rounded font-bold text-xs bg-slate-100 text-slate-800 border border-slate-200">
          ⚙️ Work Center
        </span>
      `;
    }
  }
}

function renderGroupMembers(stageKey) {
  const container = document.getElementById('group-members-list');
  const section = document.getElementById('group-members-section');
  if (!container || !section) return;

  if (!stageKey) {
    section.classList.add('hidden');
    return;
  }

  const workCenters = stagesList
    .filter(s => s.parent_stage_key === stageKey)
    .sort(compareStagesByOrder);
  section.classList.remove('hidden');

  if (workCenters.length === 0) {
    container.innerHTML = `
      <div class="p-4 text-center bg-slate-50 rounded-xl border border-dashed border-gray-300">
        <p class="text-xs text-gray-500 font-medium">No Work Centers currently assigned under "${escapeHtml(stageKey)}".</p>
        <p class="text-[11px] text-gray-400 mt-0.5">Click "Add Work Center" above to create functional Work Centers inside this Division.</p>
      </div>
    `;
    return;
  }

  const parentStage = stagesList.find(s => s.stage_key === stageKey);
  const parentReturnCtx = parentStage ? `parent:${parentStage.id}` : 'overview';

  container.innerHTML = workCenters.map((unit, idx) => {
    const bomCount = (unit.is_first_work_center || unit.is_first_operational_unit) ? 'Master BoM' : `${(unit.source_stages || []).length} source(s)`;
    const outCount = (unit.output_items || []).length || (unit.output_product_name ? 1 : 0);
    const propsCount = (unit.assigned_parameters || []).length;
    const isFirst = idx === 0;
    const isLast = idx === workCenters.length - 1;
    const seqNum = unit.sequence_num || (idx + 1);
    const unitTip = escapeHtml(unit.description || unit.name);
    return `
      <div class="flex items-center justify-between p-3 bg-slate-50 hover:bg-slate-100 rounded-xl border border-gray-200 transition-colors" title="${unitTip}">
        <div class="flex items-center space-x-3">
          <div class="flex flex-col space-y-0.5 bg-white p-0.5 rounded-md border border-gray-200 text-[10px]" title="Reorder Work Center">
            <button type="button" onclick="reorderStage(event, '${unit.id}', 'up')"
                    class="px-1 py-0.2 hover:bg-indigo-50 rounded transition-colors ${isFirst ? 'opacity-30 cursor-not-allowed text-gray-400' : 'text-gray-700 hover:text-indigo-600 font-bold'}"
                    ${isFirst ? 'disabled' : ''} title="Move Work Center Up">▲</button>
            <button type="button" onclick="reorderStage(event, '${unit.id}', 'down')"
                    class="px-1 py-0.2 hover:bg-indigo-50 rounded transition-colors ${isLast ? 'opacity-30 cursor-not-allowed text-gray-400' : 'text-gray-700 hover:text-indigo-600 font-bold'}"
                    ${isLast ? 'disabled' : ''} title="Move Work Center Down">▼</button>
          </div>
          <span class="w-7 h-7 rounded-full bg-gradient-to-br from-teal-600 to-indigo-600 text-white text-xs font-extrabold flex items-center justify-center shadow-xs shrink-0" title="Work Center ${seqNum}">
            ${seqNum}
          </span>
          <div>
            <div class="flex items-center space-x-2">
              <span class="font-bold text-gray-900 text-xs">${escapeHtml(unit.name)}</span>
              <span class="font-mono text-[10px] text-gray-500 bg-white px-1.5 py-0.5 rounded border border-gray-200">${escapeHtml(unit.stage_key)}</span>
            </div>
            <div class="flex items-center space-x-2 text-[10px] text-gray-500 mt-0.5">
              <span>🔗 <strong>${bomCount}</strong></span>
              <span>•</span>
              <span>📤 <strong>${outCount}</strong> output(s)</span>
              <span>•</span>
              <span>🏷️ <strong>${propsCount}</strong> parameter(s)</span>
            </div>
          </div>
        </div>
        <div class="flex items-center space-x-2">
          <button type="button" onclick="showUnitCustomizationView('${unit.id}', '${escapeHtml(parentReturnCtx)}')" class="px-2.5 py-1 text-xs font-semibold text-indigo-700 bg-white hover:bg-indigo-50 border border-indigo-200 rounded-lg shadow-2xs">
            Edit Work Center →
          </button>
        </div>
      </div>
    `;
  }).join('');
}

async function handleAddUnitIntoCurrentGroup() {
  const divisionKey = document.getElementById('stage-key-input')?.value.trim().toUpperCase();
  const divisionId = document.getElementById('stage-orig-id')?.value.trim();
  await openAddStagePage();
  if (divisionId) {
    currentCustomizationContext = `parent:${divisionId}`;
  }
  handleUnitCategoryChange('WORK_CENTER');
  if (divisionKey) {
    populateParentStageSelect(divisionKey);
    handleParentGroupChange(divisionKey);
  }
}

function onStageRoleChange(role) {
  const dropCb = document.getElementById('stage-allow-drop-faulty');
  if (dropCb && (role === 'INCOMING_INSPECTION' || role === 'INTAKE')) {
    dropCb.checked = true;
  }
}

function handleUnitCategoryChange(category) {
  const upperCat = String(category || '').toUpperCase();
  const isDivision = (upperCat === 'DIVISION' || upperCat === 'COMPOSITE_UNIT' || upperCat === 'GROUP' || upperCat === 'PARENT');
  const normCat = isDivision ? 'DIVISION' : 'WORK_CENTER';
  const categorySelect = document.getElementById('unit-category-input');
  if (categorySelect && categorySelect.value !== normCat) {
    categorySelect.value = normCat;
  }

  const parentNotice = document.getElementById('parent-unit-notice');
  const groupMembersSection = document.getElementById('group-members-section');
  const parentContainer = document.getElementById('stage-parent-container');
  const roleCapRow = document.getElementById('stage-role-capabilities-row');
  const inputsSection = document.getElementById('stage-inputs-section');
  const outputSection = document.getElementById('stage-output-section');
  const widgetsSection = document.getElementById('stage-widgets-section');
  const propertiesSection = document.getElementById('stage-properties-section');

  const currentKey = document.getElementById('stage-key-input')?.value.trim().toUpperCase();

  if (isDivision) {
    // Divisions coordinate Work Centers: no widgets, no inputs, no outputs, no parameters, no parent
    if (parentNotice) parentNotice.classList.remove('hidden');
    if (parentContainer) parentContainer.classList.add('hidden');
    if (roleCapRow) roleCapRow.classList.add('hidden');
    if (inputsSection) inputsSection.classList.add('hidden');
    if (outputSection) outputSection.classList.add('hidden');
    if (widgetsSection) widgetsSection.classList.add('hidden');
    if (propertiesSection) propertiesSection.classList.add('hidden');

    renderGroupMembers(currentKey);

    const iconEl = document.getElementById('unit-form-icon');
    if (iconEl) iconEl.innerText = '🏛️';
    const badgeEl = document.getElementById('unit-form-badge');
    if (badgeEl) {
      badgeEl.innerHTML = `
        <span class="px-2.5 py-0.5 rounded font-bold text-xs bg-amber-100 text-amber-900 border border-amber-300">
          🏛️ Division
        </span>
      `;
    }
  } else {
    // WORK_CENTER: can be top-level (no parent Division) or belong to a Division — show optional Parent Division & all specs
    if (parentNotice) parentNotice.classList.add('hidden');
    if (groupMembersSection) groupMembersSection.classList.add('hidden');
    if (parentContainer) parentContainer.classList.remove('hidden');
    if (roleCapRow) roleCapRow.classList.remove('hidden');
    if (inputsSection) inputsSection.classList.remove('hidden');
    if (outputSection) outputSection.classList.remove('hidden');
    if (widgetsSection) widgetsSection.classList.remove('hidden');
    if (propertiesSection) propertiesSection.classList.remove('hidden');

    const curParent = document.getElementById('stage-parent-input')?.value || '';
    populateParentStageSelect(curParent);
    handleParentGroupChange(curParent);
  }
  updateWidgetsBadge();
}

function populateUnitForm(stage) {
  const hasChildren = stagesList.some(ch => ch.parent_stage_key === stage.stage_key);
  let category = String(stage.unit_category || '').toUpperCase();
  if (
    stage.is_division ||
    stage.is_composite_unit ||
    category in {'DIVISION': 1, 'COMPOSITE_UNIT': 1, 'GROUP': 1, 'PARENT': 1} ||
    stage.assembly_type === 'DIVISION' ||
    stage.assembly_type === 'COMPOSITE_UNIT' ||
    stage.assembly_type === 'GROUP_CONTAINER' ||
    hasChildren
  ) {
    category = 'DIVISION';
  } else {
    category = 'WORK_CENTER';
  }

  document.getElementById('stage-orig-id').value = stage.id;
  const keyInput = document.getElementById('stage-key-input');
  keyInput.value = stage.stage_key;
  keyInput.readOnly = false;
  document.getElementById('stage-name-input').value = stage.name;
  document.getElementById('stage-sequence-input').value = stage.sequence_num || 10;
  document.getElementById('stage-desc-input').value = stage.description || '';

  // Set category UI state
  handleUnitCategoryChange(category);
  if (category === 'WORK_CENTER') {
    populateParentStageSelect(stage.parent_stage_key || '');
    handleParentGroupChange(stage.parent_stage_key || '');
  }

  // Handle Receive unit special notice (no output product)
  const isReceive = stage.stage_key === 'RECEIVE';
  const rcvNotice = document.getElementById('receive-no-output-notice');
  const outputSection = document.getElementById('stage-output-section');
  if (rcvNotice) {
    if (isReceive) rcvNotice.classList.remove('hidden');
    else rcvNotice.classList.add('hidden');
  }
  if (outputSection && category !== 'DIVISION') {
    if (isReceive) outputSection.classList.add('hidden');
    else outputSection.classList.remove('hidden');
  }

  // Output Products List
  currentStageOutputs = Array.isArray(stage.output_items) ? JSON.parse(JSON.stringify(stage.output_items)) : [];
  if (currentStageOutputs.length === 0 && (stage.output_product_code || stage.output_product_name) && category !== 'DIVISION') {
    currentStageOutputs = [{
      item_code: stage.output_product_code || '',
      name: stage.output_product_name || stage.output_product_code || '',
      unit: 'pcs',
      description: ''
    }];
  }
  renderStageOutputsList();

  currentStageSources = Array.isArray(stage.source_stages) ? [...stage.source_stages] : [];
  currentStageInputs = Array.isArray(stage.bom_inputs)
    ? JSON.parse(JSON.stringify(stage.bom_inputs)).map(bi => ({
        source_stage_key: (bi.source_stage_key || (currentStageSources.length === 1 ? currentStageSources[0] : '')).trim(),
        item_code: (bi.item_code || bi.component_id || bi.code || '').trim(),
        name: (bi.name || bi.component_name || bi.item_code || '').trim(),
        unit: (bi.unit || 'pcs').trim(),
        quantity: bi.quantity || 1
      })).filter(bi => bi.item_code)
    : [];
  currentEditingIsFirstUnit = Boolean(stage.is_first_operational_unit);
  currentEditingStageKey = stage.stage_key || '';
  renderStageSourcesChecklist('');

  resetStageMultiSelectDropdowns();
  populateStageModalDropdowns();

  // Re-assert parent Division selection after dropdowns are populated so it is never reset to None
  if (category === 'WORK_CENTER') {
    const savedParentKey = stage.parent_stage_key || stage.parent_division_key || '';
    populateParentStageSelect(savedParentKey);
    handleParentGroupChange(savedParentKey);
  }

  const assigned = Array.isArray(stage.assigned_parameters) ? stage.assigned_parameters : [];
  const mutable = Array.isArray(stage.mutable_parameters) ? stage.mutable_parameters : [];
  document.querySelectorAll('input[name="stage_property_checkbox"]').forEach(cb => {
    cb.checked = assigned.includes(cb.value);
  });
  document.querySelectorAll('input[name="stage_mutable_property_checkbox"]').forEach(cb => {
    cb.checked = mutable.includes(cb.value);
  });
  updateStagePropertiesBadge();

  // Populate operational role & drop-faulty capability
  const roleInp = document.getElementById('stage-role-input');
  if (roleInp) roleInp.value = stage.stage_role || 'GENERAL';
  const dropCb = document.getElementById('stage-allow-drop-faulty');
  if (dropCb) dropCb.checked = Boolean(stage.allow_drop_faulty);

  // Populate widgets
  const widgets = stage.enabled_widgets || {};
  const printer = widgets.tag_printer || {};
  const autotag = widgets.auto_tag_generator || {};
  const scanner = widgets.tag_scanner || {};

  const pEnable = document.getElementById('widget-printer-enable');
  if (pEnable) pEnable.checked = printer.enabled !== false;
  const pSize = document.getElementById('widget-printer-size');
  if (pSize) pSize.value = printer.label_size || 'standard_sticker';
  const pQr = document.getElementById('widget-printer-qr');
  if (pQr) pQr.checked = printer.include_qr !== false;

  const aEnable = document.getElementById('widget-autotag-enable');
  if (aEnable) aEnable.checked = autotag.enabled !== false;
  const aPrefix = document.getElementById('widget-autotag-prefix');
  if (aPrefix) aPrefix.value = autotag.prefix || (stage.stage_key ? `${stage.stage_key.slice(0, 3)}-` : 'SN-');
  const aDigits = document.getElementById('widget-autotag-digits');
  if (aDigits) aDigits.value = autotag.digits || 5;
  const aDate = document.getElementById('widget-autotag-date');
  if (aDate) aDate.checked = autotag.include_date !== false;

  const sEnable = document.getElementById('widget-scanner-enable');
  if (sEnable) sEnable.checked = scanner.enabled !== false;
  const sVerify = document.getElementById('widget-scanner-verify-bom');
  if (sVerify) sVerify.checked = scanner.verify_against_bom !== false;

  const instrPdf = widgets.instructions_pdf || {};
  const iEnable = document.getElementById('widget-instructions-enable');
  if (iEnable) iEnable.checked = instrPdf.enabled === true;
  const iTitle = document.getElementById('widget-instructions-title');
  if (iTitle) iTitle.value = instrPdf.title || 'Workstation Instructions';
  const iFile = document.getElementById('widget-instructions-file');
  if (iFile) iFile.value = '';
  renderInstructionsPdfStatus(stage);

  updateWidgetsBadge();

  // Show Delete button on existing
  const delBtn = document.getElementById('btn-delete-stage-unit');
  if (delBtn) delBtn.classList.remove('hidden');
}

function handleStageCardClick(stageKey, stageId) {
  showUnitCustomizationView(stageId, 'overview');
}

function handleCancelUnitCustomization() {
  if (typeof currentCustomizationContext === 'string' && currentCustomizationContext.startsWith('parent:')) {
    const parentId = currentCustomizationContext.slice('parent:'.length);
    showUnitCustomizationView(parentId, 'overview');
  } else if (currentCustomizationContext === 'inventory') {
    showInventorySubunitsView();
  } else if (currentCustomizationContext === 'build') {
    showBuildSubassembliesView(currentActiveBuildStageKey);
  } else {
    showStagesOverviewView();
  }
}

async function handleDeleteCurrentUnit() {
  const origId = document.getElementById('stage-orig-id').value;
  if (!origId) return;

  const stage = stagesList.find(s => String(s.id) === String(origId));
  const name = stage ? stage.name : 'this unit';
  if (!confirm(`Are you sure you want to permanently delete '${name}'?`)) return;

  try {
    await SettingsAPI.deleteCustomizationStage(origId);
    showToast(`Unit '${name}' deleted successfully`, 'info');
    await loadCustomizationStages();
    handleCancelUnitCustomization();
  } catch (err) {
    console.error('Failed to delete stage:', err);
    showToast(err.message, 'error');
  }
}

// Searchable Multi-Select State for Stage Customization
let selectedInputBomCodes = new Set();
let selectedOutputBomCodes = new Set();
let inputSearchFilterText = '';
let outputSearchFilterText = '';
let isInputDropdownOpen = false;
let isOutputDropdownOpen = false;

function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function resetStageMultiSelectDropdowns() {
  selectedInputBomCodes.clear();
  selectedOutputBomCodes.clear();
  inputSearchFilterText = '';
  outputSearchFilterText = '';
  const inSearchBox = document.getElementById('stage-input-search-box');
  if (inSearchBox) inSearchBox.value = '';
  const outSearchBox = document.getElementById('stage-output-search-box');
  if (outSearchBox) outSearchBox.value = '';
  const inClearBtn = document.getElementById('stage-input-clear-search-btn');
  if (inClearBtn) inClearBtn.classList.add('hidden');
  const outClearBtn = document.getElementById('stage-output-clear-search-btn');
  if (outClearBtn) outClearBtn.classList.add('hidden');
  toggleInputDropdown(false);
  toggleOutputDropdown(false);
}

function toggleInputDropdown(showOrEvent) {
  const panel = document.getElementById('stage-input-dropdown-panel');
  const chevron = document.getElementById('stage-input-chevron');
  if (!panel) return;

  if (typeof showOrEvent === 'boolean') {
    isInputDropdownOpen = showOrEvent;
  } else {
    if (showOrEvent && showOrEvent.stopPropagation) {
      showOrEvent.stopPropagation();
    }
    isInputDropdownOpen = !isInputDropdownOpen;
  }

  if (isInputDropdownOpen) {
    toggleOutputDropdown(false);
    panel.classList.remove('hidden');
    if (chevron) chevron.innerText = '▲';
    renderInputMultiSelectDropdown();
    const searchBox = document.getElementById('stage-input-search-box');
    if (searchBox) {
      setTimeout(() => searchBox.focus(), 60);
    }
  } else {
    panel.classList.add('hidden');
    if (chevron) chevron.innerText = '▼';
    updateInputDropdownTrigger();
  }
}

function toggleOutputDropdown(showOrEvent) {
  const panel = document.getElementById('stage-output-dropdown-panel');
  const chevron = document.getElementById('stage-output-chevron');
  if (!panel) return;

  if (typeof showOrEvent === 'boolean') {
    isOutputDropdownOpen = showOrEvent;
  } else {
    if (showOrEvent && showOrEvent.stopPropagation) {
      showOrEvent.stopPropagation();
    }
    isOutputDropdownOpen = !isOutputDropdownOpen;
  }

  if (isOutputDropdownOpen) {
    toggleInputDropdown(false);
    panel.classList.remove('hidden');
    if (chevron) chevron.innerText = '▲';
    renderOutputMultiSelectDropdown();
    const searchBox = document.getElementById('stage-output-search-box');
    if (searchBox) {
      setTimeout(() => searchBox.focus(), 60);
    }
  } else {
    panel.classList.add('hidden');
    if (chevron) chevron.innerText = '▼';
    updateOutputDropdownTrigger();
  }
}

function handleInputSearch(val) {
  inputSearchFilterText = (val || '').trim().toLowerCase();
  const clearBtn = document.getElementById('stage-input-clear-search-btn');
  if (clearBtn) {
    if (inputSearchFilterText) clearBtn.classList.remove('hidden');
    else clearBtn.classList.add('hidden');
  }
  renderInputMultiSelectDropdown();
}

function clearInputSearch() {
  inputSearchFilterText = '';
  const searchBox = document.getElementById('stage-input-search-box');
  if (searchBox) {
    searchBox.value = '';
    searchBox.focus();
  }
  const clearBtn = document.getElementById('stage-input-clear-search-btn');
  if (clearBtn) clearBtn.classList.add('hidden');
  renderInputMultiSelectDropdown();
}

function handleOutputSearch(val) {
  outputSearchFilterText = (val || '').trim().toLowerCase();
  const clearBtn = document.getElementById('stage-output-clear-search-btn');
  if (clearBtn) {
    if (outputSearchFilterText) clearBtn.classList.remove('hidden');
    else clearBtn.classList.add('hidden');
  }
  renderOutputMultiSelectDropdown();
}

function clearOutputSearch() {
  outputSearchFilterText = '';
  const searchBox = document.getElementById('stage-output-search-box');
  if (searchBox) {
    searchBox.value = '';
    searchBox.focus();
  }
  const clearBtn = document.getElementById('stage-output-clear-search-btn');
  if (clearBtn) clearBtn.classList.add('hidden');
  renderOutputMultiSelectDropdown();
}

function renderInputMultiSelectDropdown() {
  const container = document.getElementById('stage-input-options-list');
  const summary = document.getElementById('stage-input-selection-summary');
  const addBtn = document.getElementById('stage-input-add-btn');
  if (!container) return;

  if (masterBomList.length === 0) {
    container.innerHTML = `<div class="py-6 text-center text-gray-400 italic text-xs">No components in Master BoM yet. Add components to Master BoM first.</div>`;
    if (summary) summary.innerText = '0 components available';
    if (addBtn) addBtn.innerText = '+ Add Selected (0)';
    updateInputDropdownTrigger();
    return;
  }

  const query = inputSearchFilterText;
  const filtered = masterBomList.filter(c => {
    if (!query) return true;
    const cid = (c.component_id || '').toLowerCase();
    const cname = (c.component_name || '').toLowerCase();
    const ccat = (c.category || '').toLowerCase();
    const cdesc = (c.description || '').toLowerCase();
    return cid.includes(query) || cname.includes(query) || ccat.includes(query) || cdesc.includes(query);
  });

  if (summary) {
    summary.innerText = `${selectedInputBomCodes.size} selected (${filtered.length} visible)`;
  }
  if (addBtn) {
    addBtn.innerText = `+ Add Selected (${selectedInputBomCodes.size})`;
    if (selectedInputBomCodes.size === 0) {
      addBtn.classList.add('opacity-50', 'cursor-not-allowed');
    } else {
      addBtn.classList.remove('opacity-50', 'cursor-not-allowed');
    }
  }

  if (filtered.length === 0) {
    container.innerHTML = `<div class="py-6 text-center text-gray-400 italic text-xs">No components match "${escapeHtml(query)}"</div>`;
    updateInputDropdownTrigger();
    return;
  }

  container.innerHTML = filtered.map(c => {
    const isSelected = selectedInputBomCodes.has(c.component_id);
    const isAlreadyAdded = currentStageInputs.some(i => (i.component_id === c.component_id || i.item_code === c.component_id));
    return `
      <div onclick="toggleInputBomSelection('${escapeHtml(c.component_id)}', !selectedInputBomCodes.has('${escapeHtml(c.component_id)}'))"
           class="flex items-center justify-between p-2 rounded-lg cursor-pointer transition-colors ${isSelected ? 'bg-indigo-50 border border-indigo-200' : 'hover:bg-gray-50 border border-transparent'}">
        <div class="flex items-center space-x-2.5 truncate min-w-0 mr-2">
          <input type="checkbox" ${isSelected ? 'checked' : ''}
                 onclick="event.stopPropagation(); toggleInputBomSelection('${escapeHtml(c.component_id)}', this.checked)"
                 class="rounded text-indigo-600 focus:ring-indigo-500 w-4 h-4 shrink-0 cursor-pointer">
          <div class="truncate min-w-0 text-left">
            <div class="flex items-center space-x-1.5 flex-wrap">
              <span class="font-mono font-bold text-[11px] px-1.5 py-0.5 rounded ${isSelected ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-800'}">
                ${escapeHtml(c.component_id)}
              </span>
              <span class="font-semibold text-gray-900 text-xs truncate" title="${escapeHtml(c.component_name)}">
                ${escapeHtml(c.component_name)}
              </span>
              ${isAlreadyAdded ? '<span class="text-[9px] bg-slate-200 text-slate-600 px-1 rounded shrink-0 font-medium">in stage</span>' : ''}
            </div>
            ${c.description ? `<p class="text-[10px] text-gray-500 truncate mt-0.5" title="${escapeHtml(c.description)}">${escapeHtml(c.description)}</p>` : ''}
          </div>
        </div>
        <span class="text-[10px] font-mono text-gray-400 bg-gray-50 px-1.5 py-0.5 rounded shrink-0 border border-gray-100">
          ${escapeHtml(c.unit || 'pcs')}
        </span>
      </div>
    `;
  }).join('');

  updateInputDropdownTrigger();
}

function updateInputDropdownTrigger() {
  const triggerLabel = document.getElementById('stage-input-trigger-label');
  const countBadge = document.getElementById('stage-input-selected-count-badge');
  const mainBtnLabel = document.getElementById('stage-input-main-add-btn-label');
  const hiddenSelect = document.getElementById('stage-new-input-comp');

  const count = selectedInputBomCodes.size;
  if (countBadge) {
    if (count > 0) {
      countBadge.innerText = count;
      countBadge.classList.remove('hidden');
    } else {
      countBadge.classList.add('hidden');
    }
  }

  if (triggerLabel) {
    if (count === 0) {
      triggerLabel.innerText = 'Select Input Components from BoM...';
      triggerLabel.classList.remove('text-indigo-900');
      triggerLabel.classList.add('text-gray-700');
    } else if (count === 1) {
      const code = Array.from(selectedInputBomCodes)[0];
      const comp = masterBomList.find(c => c.component_id === code);
      triggerLabel.innerText = `1 Selected: ${comp ? comp.component_name : code} (${code})`;
      triggerLabel.classList.remove('text-gray-700');
      triggerLabel.classList.add('text-indigo-900');
    } else {
      const codes = Array.from(selectedInputBomCodes);
      triggerLabel.innerText = `${count} Components Selected (${codes.slice(0, 2).join(', ')}${count > 2 ? '...' : ''})`;
      triggerLabel.classList.remove('text-gray-700');
      triggerLabel.classList.add('text-indigo-900');
    }
  }

  if (mainBtnLabel) {
    mainBtnLabel.innerText = count > 0 ? `Add Selected (${count})` : 'Add Material(s)';
  }

  if (hiddenSelect) {
    if (count > 0) {
      hiddenSelect.value = Array.from(selectedInputBomCodes)[0];
    } else {
      hiddenSelect.value = '';
    }
  }
}

function toggleInputBomSelection(compId, isSelected) {
  if (isSelected) {
    selectedInputBomCodes.add(compId);
    const comp = masterBomList.find(c => c.component_id === compId);
    const unitInput = document.getElementById('stage-new-input-unit');
    if (unitInput && comp && comp.unit && selectedInputBomCodes.size === 1) {
      unitInput.value = comp.unit;
    }
  } else {
    selectedInputBomCodes.delete(compId);
  }
  renderInputMultiSelectDropdown();
}

function selectAllFilteredInputs() {
  const query = inputSearchFilterText;
  const filtered = masterBomList.filter(c => {
    if (!query) return true;
    const cid = (c.component_id || '').toLowerCase();
    const cname = (c.component_name || '').toLowerCase();
    const ccat = (c.category || '').toLowerCase();
    const cdesc = (c.description || '').toLowerCase();
    return cid.includes(query) || cname.includes(query) || ccat.includes(query) || cdesc.includes(query);
  });
  filtered.forEach(c => selectedInputBomCodes.add(c.component_id));
  renderInputMultiSelectDropdown();
}

function clearAllSelectedInputs() {
  selectedInputBomCodes.clear();
  renderInputMultiSelectDropdown();
}

function renderOutputMultiSelectDropdown() {
  const container = document.getElementById('stage-output-options-list');
  const summary = document.getElementById('stage-output-selection-summary');
  const addBtn = document.getElementById('stage-output-add-btn');
  if (!container) return;

  if (masterBomList.length === 0) {
    container.innerHTML = `<div class="py-6 text-center text-gray-400 italic text-xs">No components in Master BoM yet. Add components to Master BoM first.</div>`;
    if (summary) summary.innerText = '0 items available';
    if (addBtn) addBtn.innerText = '+ Add Selected (0)';
    updateOutputDropdownTrigger();
    return;
  }

  const query = outputSearchFilterText;
  const filtered = masterBomList.filter(c => {
    if (!query) return true;
    const cid = (c.component_id || '').toLowerCase();
    const cname = (c.component_name || '').toLowerCase();
    const ccat = (c.category || '').toLowerCase();
    const cdesc = (c.description || '').toLowerCase();
    return cid.includes(query) || cname.includes(query) || ccat.includes(query) || cdesc.includes(query);
  });

  if (summary) {
    summary.innerText = `${selectedOutputBomCodes.size} selected (${filtered.length} visible)`;
  }
  if (addBtn) {
    addBtn.innerText = `+ Add Selected (${selectedOutputBomCodes.size})`;
    if (selectedOutputBomCodes.size === 0) {
      addBtn.classList.add('opacity-50', 'cursor-not-allowed');
    } else {
      addBtn.classList.remove('opacity-50', 'cursor-not-allowed');
    }
  }

  if (filtered.length === 0) {
    container.innerHTML = `<div class="py-6 text-center text-gray-400 italic text-xs">No output products match "${escapeHtml(query)}"</div>`;
    updateOutputDropdownTrigger();
    return;
  }

  container.innerHTML = filtered.map(c => {
    const isSelected = selectedOutputBomCodes.has(c.component_id);
    const isAlreadyAdded = currentStageOutputs.some(o => (o.item_code || '').toUpperCase() === c.component_id.toUpperCase());
    return `
      <div onclick="toggleOutputBomSelection('${escapeHtml(c.component_id)}', !selectedOutputBomCodes.has('${escapeHtml(c.component_id)}'))"
           class="flex items-center justify-between p-2 rounded-lg cursor-pointer transition-colors ${isSelected ? 'bg-purple-50 border border-purple-200' : 'hover:bg-gray-50 border border-transparent'}">
        <div class="flex items-center space-x-2.5 truncate min-w-0 mr-2">
          <input type="checkbox" ${isSelected ? 'checked' : ''}
                 onclick="event.stopPropagation(); toggleOutputBomSelection('${escapeHtml(c.component_id)}', this.checked)"
                 class="rounded text-purple-600 focus:ring-purple-500 w-4 h-4 shrink-0 cursor-pointer">
          <div class="truncate min-w-0 text-left">
            <div class="flex items-center space-x-1.5 flex-wrap">
              <span class="font-mono font-bold text-[11px] px-1.5 py-0.5 rounded ${isSelected ? 'bg-purple-600 text-white' : 'bg-slate-100 text-slate-800'}">
                ${escapeHtml(c.component_id)}
              </span>
              <span class="font-semibold text-gray-900 text-xs truncate" title="${escapeHtml(c.component_name)}">
                ${escapeHtml(c.component_name)}
              </span>
              ${isAlreadyAdded ? '<span class="text-[9px] bg-slate-200 text-slate-600 px-1 rounded shrink-0 font-medium">in stage</span>' : ''}
            </div>
            ${c.description ? `<p class="text-[10px] text-gray-500 truncate mt-0.5" title="${escapeHtml(c.description)}">${escapeHtml(c.description)}</p>` : ''}
          </div>
        </div>
        <span class="text-[10px] font-mono text-gray-400 bg-gray-50 px-1.5 py-0.5 rounded shrink-0 border border-gray-100">
          ${escapeHtml(c.unit || 'pcs')}
        </span>
      </div>
    `;
  }).join('');

  updateOutputDropdownTrigger();
}

function updateOutputDropdownTrigger() {
  const triggerLabel = document.getElementById('stage-output-trigger-label');
  const countBadge = document.getElementById('stage-output-selected-count-badge');
  const mainBtnLabel = document.getElementById('stage-output-main-add-btn-label');
  const hiddenSelect = document.getElementById('stage-output-comp');

  const count = selectedOutputBomCodes.size;
  if (countBadge) {
    if (count > 0) {
      countBadge.innerText = count;
      countBadge.classList.remove('hidden');
    } else {
      countBadge.classList.add('hidden');
    }
  }

  if (triggerLabel) {
    if (count === 0) {
      triggerLabel.innerText = 'Select Output Products from Master BoM...';
      triggerLabel.classList.remove('text-purple-900');
      triggerLabel.classList.add('text-gray-700');
    } else if (count === 1) {
      const code = Array.from(selectedOutputBomCodes)[0];
      const comp = masterBomList.find(c => c.component_id === code);
      triggerLabel.innerText = `1 Selected: ${comp ? comp.component_name : code} (${code})`;
      triggerLabel.classList.remove('text-gray-700');
      triggerLabel.classList.add('text-purple-900');
    } else {
      const codes = Array.from(selectedOutputBomCodes);
      triggerLabel.innerText = `${count} Outputs Selected (${codes.slice(0, 2).join(', ')}${count > 2 ? '...' : ''})`;
      triggerLabel.classList.remove('text-gray-700');
      triggerLabel.classList.add('text-purple-900');
    }
  }

  if (mainBtnLabel) {
    mainBtnLabel.innerText = count > 0 ? `Add Selected (${count})` : 'Add Output(s)';
  }

  if (hiddenSelect) {
    if (count > 0) {
      hiddenSelect.value = Array.from(selectedOutputBomCodes)[0];
    } else {
      hiddenSelect.value = '';
    }
  }
}

function toggleOutputBomSelection(compId, isSelected) {
  if (isSelected) {
    selectedOutputBomCodes.add(compId);
  } else {
    selectedOutputBomCodes.delete(compId);
  }
  renderOutputMultiSelectDropdown();
}

function selectAllFilteredOutputs() {
  const query = outputSearchFilterText;
  const filtered = masterBomList.filter(c => {
    if (!query) return true;
    const cid = (c.component_id || '').toLowerCase();
    const cname = (c.component_name || '').toLowerCase();
    const ccat = (c.category || '').toLowerCase();
    const cdesc = (c.description || '').toLowerCase();
    return cid.includes(query) || cname.includes(query) || ccat.includes(query) || cdesc.includes(query);
  });
  filtered.forEach(c => selectedOutputBomCodes.add(c.component_id));
  renderOutputMultiSelectDropdown();
}

function clearAllSelectedOutputs() {
  selectedOutputBomCodes.clear();
  renderOutputMultiSelectDropdown();
}

function populateStageModalDropdowns() {
  // 1. Parent Division dropdown — preserve current selection using canonical Division filter
  const parentSelect = document.getElementById('stage-parent-input');
  if (parentSelect) {
    const currentParentVal = parentSelect.value || '';
    populateParentStageSelect(currentParentVal);
  }

  // 2. Input Component dropdown (from Master BoM Superset)
  const inputCompSelect = document.getElementById('stage-new-input-comp');
  if (inputCompSelect) {
    inputCompSelect.innerHTML = `<option value="">-- Select Master BoM Component --</option>` +
      masterBomList.map(c => `<option value="${c.component_id}">${c.component_name} (${c.component_id})</option>`).join('');
  }

  // 3. Output Product dropdown (from Master BoM Superset)
  const outputCompSelect = document.getElementById('stage-output-comp');
  if (outputCompSelect) {
    outputCompSelect.innerHTML = `<option value="">-- Select Output Product from Master BoM --</option>` +
      masterBomList.map(c => `<option value="${c.component_id}">${c.component_name} (${c.component_id})</option>`).join('');
  }

  // 4. Render Multi-Select searchable dropdowns
  renderInputMultiSelectDropdown();
  renderOutputMultiSelectDropdown();

  // 5. Recorded Parameters checkboxes
  const propsContainer = document.getElementById('stage-properties-container');
  if (propsContainer) {
    if (componentPropertiesList.length === 0) {
      propsContainer.innerHTML = `<p class="col-span-3 text-gray-400 italic text-[11px] py-2">No parameters defined yet.</p>`;
    } else {
      propsContainer.innerHTML = componentPropertiesList.map(p => `
        <div class="flex items-center justify-between space-x-2 p-2.5 rounded-xl border border-gray-200 bg-white hover:bg-slate-50 text-xs transition-colors">
          <label class="flex items-center space-x-2 min-w-0 flex-1 cursor-pointer">
            <input type="checkbox" name="stage_property_checkbox" value="${escapeHtml(p.property_key)}" onchange="updateStagePropertiesBadge()" class="rounded text-indigo-600 focus:ring-indigo-500">
            <span class="truncate font-medium text-gray-800" title="${escapeHtml(p.property_name)} (${escapeHtml(p.property_key)})">
              ${escapeHtml(p.property_name)}
              <span class="text-[10px] text-gray-400 block font-mono font-normal">${escapeHtml(p.property_key)}</span>
            </span>
          </label>
          <label class="flex items-center space-x-1 shrink-0 px-1.5 py-0.5 rounded bg-amber-50 border border-amber-200 text-[10px] font-semibold text-amber-800 cursor-pointer" title="Allow mutating this parameter at this stage">
            <input type="checkbox" name="stage_mutable_property_checkbox" value="${escapeHtml(p.property_key)}" class="rounded text-amber-600 focus:ring-amber-500">
            <span>Mutable</span>
          </label>
        </div>
      `).join('');
    }
  }
}

function updateStagePropertiesBadge() {
  const count = document.querySelectorAll('input[name="stage_property_checkbox"]:checked').length;
  const badge = document.getElementById('stage-properties-count-badge');
  if (badge) badge.innerText = `${count} Selected`;
}

function addSelectedStageInputMaterials() {
  const qtyInput = document.getElementById('stage-new-input-qty');
  const unitInput = document.getElementById('stage-new-input-unit');
  const qty = parseFloat(qtyInput?.value) || 1;
  const defaultUnit = unitInput?.value?.trim() || 'pcs';

  // Fallback to hidden select if no items selected in multi-select
  if (selectedInputBomCodes.size === 0) {
    const hiddenSelect = document.getElementById('stage-new-input-comp');
    if (hiddenSelect && hiddenSelect.value) {
      selectedInputBomCodes.add(hiddenSelect.value);
    }
  }

  if (selectedInputBomCodes.size === 0) {
    showToast('Please select one or more components from the BoM superset dropdown', 'warning');
    toggleInputDropdown(true);
    return;
  }

  let addedCount = 0;
  selectedInputBomCodes.forEach(compId => {
    const comp = masterBomList.find(c => c.component_id === compId);
    const compName = comp ? comp.component_name : compId;
    const itemUnit = (comp && comp.unit) ? comp.unit : defaultUnit;

    const existing = currentStageInputs.find(i => (i.component_id === compId || i.item_code === compId));
    if (existing) {
      existing.quantity = (parseFloat(existing.quantity) || 0) + qty;
    } else {
      currentStageInputs.push({
        component_id: compId,
        item_code: compId,
        component_name: compName,
        name: compName,
        quantity: qty,
        unit: itemUnit
      });
    }
    addedCount++;
  });

  selectedInputBomCodes.clear();
  if (qtyInput) qtyInput.value = '1';
  if (unitInput) unitInput.value = 'pcs';
  renderInputMultiSelectDropdown();
  renderStageInputsList();
  toggleInputDropdown(false);
  showToast(`Added ${addedCount} input material${addedCount === 1 ? '' : 's'}`, 'success');
}

function removeStageInputMaterial(index) {
  currentStageInputs.splice(index, 1);
  renderStageInputsList();
  renderInputMultiSelectDropdown();
}

function filterStageSourceOptions(query) {
  renderStageSourcesChecklist(query || '');
}

function toggleStageSource(stageKey, isChecked) {
  const idx = currentStageSources.indexOf(stageKey);
  if (isChecked && idx === -1) {
    currentStageSources.push(stageKey);
  } else if (!isChecked && idx !== -1) {
    currentStageSources.splice(idx, 1);
    // Prune any consumed inputs belonging to the unchecked source
    currentStageInputs = (currentStageInputs || []).filter(
      bi => String(bi.source_stage_key || '').trim() !== String(stageKey || '').trim()
    );
  }
  updateStageSourcesBadge();
  renderConsumedInputsBySource();
}

function updateStageSourcesBadge() {
  const countBadge = document.getElementById('stage-inputs-count-badge');
  if (!countBadge) return;
  if (currentEditingIsFirstUnit) {
    countBadge.innerText = 'Master BoM (Auto)';
    countBadge.className = 'text-[11px] font-mono text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200';
  } else {
    const n = currentStageSources.length;
    countBadge.innerText = `${n} Source${n === 1 ? '' : 's'} Selected`;
    countBadge.className = 'text-[11px] font-mono text-indigo-600 bg-indigo-50 px-2 py-0.5 rounded border border-indigo-200';
  }
  const inpBadge = document.getElementById('stage-consumed-inputs-count-badge');
  if (inpBadge) {
    const m = (currentStageInputs || []).length;
    inpBadge.innerText = `${m} Input${m === 1 ? '' : 's'} Selected`;
  }
}

function getProducibleComponentsForSourceStage(sourceStageKey, visited = new Set()) {
  const skey = String(sourceStageKey || '').trim();
  if (!skey || visited.has(skey)) return [];
  visited.add(skey);

  const st = (stagesList || []).find(s => s.stage_key === skey);
  if (!st) return [];
  if (Array.isArray(st.producible_components) && st.producible_components.length > 0) {
    return st.producible_components;
  }

  // Fallback client-side derivation (mirrors backend _resolve_stage_producible_components)
  const bomByCode = new Map((masterBomList || []).map(c => [String(c.component_id || '').toUpperCase(), c]));
  const enrich = (code, fallbackName = '', fallbackUnit = 'pcs') => {
    const up = String(code || '').trim().toUpperCase();
    const mc = bomByCode.get(up);
    return {
      item_code: mc ? mc.component_id : String(code || '').trim(),
      name: (mc && mc.component_name) || fallbackName || String(code || '').trim(),
      unit: (mc && mc.unit) || fallbackUnit || 'pcs',
      category: (mc && mc.category) || '',
      is_traceable: mc ? Boolean(mc.is_traceable) : true
    };
  };

  if (Array.isArray(st.output_items) && st.output_items.length > 0) {
    return st.output_items
      .filter(o => o && (o.item_code || o.code))
      .map(o => enrich(o.item_code || o.code, o.name || '', o.unit || 'pcs'));
  }
  if (st.output_product_code) {
    return [enrich(st.output_product_code, st.output_product_name || '', 'pcs')];
  }
  if (Array.isArray(st.bom_inputs) && st.bom_inputs.length > 0) {
    return st.bom_inputs
      .filter(b => b && (b.item_code || b.component_id || b.code))
      .map(b => enrich(b.item_code || b.component_id || b.code, b.name || '', b.unit || 'pcs'));
  }
  if (Array.isArray(st.source_stages) && st.source_stages.length > 0) {
    const seen = new Map();
    st.source_stages.forEach(upKey => {
      getProducibleComponentsForSourceStage(upKey, new Set(visited)).forEach(item => {
        const up = String(item.item_code || '').toUpperCase();
        if (up && !seen.has(up)) seen.set(up, item);
      });
    });
    return Array.from(seen.values());
  }

  // First operational unit (Intake): active procured Master BoM items excluding downstream outputs
  const downstreamOutputs = new Set();
  (stagesList || []).forEach(ds => {
    if (ds.stage_key === skey || ds.is_division || ds.unit_category === 'DIVISION') return;
    if (ds.output_product_code) downstreamOutputs.add(String(ds.output_product_code).toUpperCase());
    (ds.output_items || []).forEach(oi => {
      if (oi && (oi.item_code || oi.code)) downstreamOutputs.add(String(oi.item_code || oi.code).toUpperCase());
    });
  });
  return (masterBomList || [])
    .filter(c => !downstreamOutputs.has(String(c.component_id || '').toUpperCase()))
    .map(c => enrich(c.component_id, c.component_name, c.unit || 'pcs'));
}

let sourceInputsFilterMap = {};

function filterConsumedInputsForSource(srcKey, query) {
  sourceInputsFilterMap[srcKey] = String(query || '').trim().toLowerCase();
  renderConsumedInputsBySource();
}

function toggleConsumedInputFromSource(srcKey, itemCode, isChecked) {
  const codeUp = String(itemCode || '').trim().toUpperCase();
  const cleanSrc = String(srcKey || '').trim();
  const idx = (currentStageInputs || []).findIndex(
    bi => String(bi.source_stage_key || '').trim() === cleanSrc && String(bi.item_code || '').trim().toUpperCase() === codeUp
  );
  if (isChecked && idx === -1) {
    const prodList = getProducibleComponentsForSourceStage(cleanSrc);
    const meta = prodList.find(p => String(p.item_code || '').trim().toUpperCase() === codeUp) || {};
    currentStageInputs.push({
      source_stage_key: cleanSrc,
      item_code: meta.item_code || itemCode,
      name: meta.name || itemCode,
      unit: meta.unit || 'pcs',
      quantity: 1
    });
  } else if (!isChecked && idx !== -1) {
    currentStageInputs.splice(idx, 1);
  }
  updateStageSourcesBadge();
  renderConsumedInputsBySource();
}

function updateConsumedInputQty(srcKey, itemCode, rawVal) {
  const codeUp = String(itemCode || '').trim().toUpperCase();
  const cleanSrc = String(srcKey || '').trim();
  const item = (currentStageInputs || []).find(
    bi => String(bi.source_stage_key || '').trim() === cleanSrc && String(bi.item_code || '').trim().toUpperCase() === codeUp
  );
  if (!item) return;
  const parsed = parseFloat(rawVal);
  item.quantity = (!isNaN(parsed) && parsed > 0) ? parsed : 1;
}

function selectAllConsumedInputsForSource(srcKey, selectAll) {
  const cleanSrc = String(srcKey || '').trim();
  const q = sourceInputsFilterMap[cleanSrc] || '';
  const prodList = getProducibleComponentsForSourceStage(cleanSrc).filter(it => {
    if (!q) return true;
    return `${it.item_code || ''} ${it.name || ''} ${it.category || ''}`.toLowerCase().includes(q);
  });
  if (selectAll) {
    prodList.forEach(meta => {
      const codeUp = String(meta.item_code || '').trim().toUpperCase();
      const exists = (currentStageInputs || []).some(
        bi => String(bi.source_stage_key || '').trim() === cleanSrc && String(bi.item_code || '').trim().toUpperCase() === codeUp
      );
      if (!exists) {
        currentStageInputs.push({
          source_stage_key: cleanSrc,
          item_code: meta.item_code,
          name: meta.name || meta.item_code,
          unit: meta.unit || 'pcs',
          quantity: 1
        });
      }
    });
  } else {
    const codesToRemove = new Set(prodList.map(m => String(m.item_code || '').trim().toUpperCase()));
    currentStageInputs = (currentStageInputs || []).filter(
      bi => !(String(bi.source_stage_key || '').trim() === cleanSrc && codesToRemove.has(String(bi.item_code || '').trim().toUpperCase()))
    );
  }
  updateStageSourcesBadge();
  renderConsumedInputsBySource();
}

function renderConsumedInputsBySource() {
  const wrapper = document.getElementById('stage-source-consumed-inputs-wrapper');
  const listEl = document.getElementById('stage-source-consumed-inputs-list');
  updateStageSourcesBadge();

  if (!wrapper || !listEl) return;
  if (currentEditingIsFirstUnit) {
    wrapper.classList.add('hidden');
    return;
  }
  wrapper.classList.remove('hidden');

  if (!Array.isArray(currentStageSources) || currentStageSources.length === 0) {
    listEl.innerHTML = `
      <div class="p-4 rounded-xl border border-dashed border-gray-300 bg-slate-50/60 text-center text-[11px] text-gray-500">
        Select one or more <strong>Input Source Work Centers</strong> above to choose which components are consumed from each source.
      </div>`;
    return;
  }

  listEl.innerHTML = currentStageSources.map(srcKey => {
    const srcStage = (stagesList || []).find(s => s.stage_key === srcKey);
    const srcName = srcStage ? srcStage.name : srcKey;
    const allProducible = getProducibleComponentsForSourceStage(srcKey);
    const q = sourceInputsFilterMap[srcKey] || '';
    const filtered = q
      ? allProducible.filter(it => `${it.item_code || ''} ${it.name || ''} ${it.category || ''}`.toLowerCase().includes(q))
      : allProducible;

    const chosenMap = new Map();
    (currentStageInputs || []).forEach(bi => {
      if (String(bi.source_stage_key || '').trim() === srcKey) {
        chosenMap.set(String(bi.item_code || '').trim().toUpperCase(), bi);
      }
    });
    const chosenCount = chosenMap.size;
    const escSrc = escapeHtml(srcKey);

    const searchHtml = allProducible.length > 5
      ? `<div class="relative px-3 pt-2">
           <span class="absolute inset-y-0 left-5 top-2 flex items-center pointer-events-none text-gray-400 text-[11px]">🔍</span>
           <input type="text" value="${escapeHtml(q)}" oninput="filterConsumedInputsForSource('${escSrc}', this.value)"
                  placeholder="Filter components from ${escapeHtml(srcName)}..."
                  class="w-full pl-7 pr-2.5 py-1 border border-gray-300 rounded-lg text-[11px] bg-white focus:ring-2 focus:ring-emerald-500 focus:outline-none">
         </div>`
      : '';

    const itemsHtml = filtered.length === 0
      ? `<p class="text-gray-400 italic text-[11px] text-center py-3">No matching components available from ${escapeHtml(srcName)}.</p>`
      : filtered.map(comp => {
          const codeUp = String(comp.item_code || '').trim().toUpperCase();
          const chosen = chosenMap.get(codeUp);
          const isChecked = Boolean(chosen);
          const escCode = escapeHtml(comp.item_code);
          const traceBadge = comp.is_traceable === false
            ? `<span class="px-1.5 py-0.2 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[9px] font-bold">📦 Batch</span>`
            : `<span class="px-1.5 py-0.2 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 text-[9px] font-bold">🔒 Traceable</span>`;
          return `
            <div class="flex items-center justify-between gap-2 px-3 py-2 ${isChecked ? 'bg-emerald-50/40' : 'bg-white hover:bg-slate-50'} transition-colors">
              <label class="flex items-center space-x-2.5 min-w-0 flex-1 cursor-pointer">
                <input type="checkbox" ${isChecked ? 'checked' : ''}
                       onchange="toggleConsumedInputFromSource('${escSrc}', '${escCode}', this.checked)"
                       class="rounded border-gray-300 text-emerald-600 focus:ring-emerald-500 shrink-0">
                <span class="px-1.5 py-0.5 rounded font-mono font-bold bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px] shrink-0">${escCode}</span>
                <span class="font-semibold text-gray-800 text-[11px] truncate" title="${escapeHtml(comp.name)}">${escapeHtml(comp.name)}</span>
                ${traceBadge}
              </label>
              ${isChecked ? `
                <label class="flex items-center space-x-1 shrink-0 text-[10px] text-gray-600">
                  <span>Qty:</span>
                  <input type="number" min="0.01" step="any" value="${escapeHtml(chosen.quantity || 1)}"
                         oninput="updateConsumedInputQty('${escSrc}', '${escCode}', this.value)"
                         onchange="updateConsumedInputQty('${escSrc}', '${escCode}', this.value)"
                         class="w-16 px-1.5 py-0.5 border border-emerald-300 rounded bg-white font-mono text-[11px] text-gray-800 focus:ring-1 focus:ring-emerald-500 focus:outline-none">
                  <span class="text-gray-400">${escapeHtml(comp.unit || 'pcs')}</span>
                </label>
              ` : ''}
            </div>`;
        }).join('');

    return `
      <div class="border border-gray-200 rounded-xl overflow-hidden bg-slate-50/40">
        <div class="px-3 py-2 bg-slate-100/80 border-b border-gray-200 flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center space-x-2 min-w-0">
            <span class="text-[11px] font-bold text-gray-500">From:</span>
            <span class="px-2 py-0.5 rounded font-mono font-bold bg-indigo-600 text-white text-[10px]">${escSrc}</span>
            <span class="font-bold text-gray-800 text-xs truncate">${escapeHtml(srcName)}</span>
            <span class="px-2 py-0.5 rounded-full text-[10px] font-bold ${chosenCount > 0 ? 'bg-emerald-100 text-emerald-800 border border-emerald-200' : 'bg-gray-200 text-gray-600'}">
              ${chosenCount} / ${allProducible.length} selected
            </span>
          </div>
          <div class="flex items-center space-x-2 text-[11px] shrink-0">
            <button type="button" onclick="selectAllConsumedInputsForSource('${escSrc}', true)" class="text-emerald-700 hover:text-emerald-900 font-bold hover:underline">Select All</button>
            <span class="text-gray-300">|</span>
            <button type="button" onclick="selectAllConsumedInputsForSource('${escSrc}', false)" class="text-rose-600 hover:text-rose-800 font-semibold hover:underline">Clear</button>
          </div>
        </div>
        ${searchHtml}
        <div class="max-h-52 overflow-y-auto divide-y divide-gray-100 mt-1">
          ${itemsHtml}
        </div>
      </div>`;
  }).join('');
}

function renderStageSourcesChecklist(filterText = '') {
  const firstNotice = document.getElementById('stage-first-unit-bom-notice');
  const pickerWrapper = document.getElementById('stage-sources-picker-wrapper');
  const listEl = document.getElementById('stage-sources-checklist');

  updateStageSourcesBadge();

  if (currentEditingIsFirstUnit) {
    if (firstNotice) firstNotice.classList.remove('hidden');
    if (pickerWrapper) pickerWrapper.classList.add('hidden');
    renderConsumedInputsBySource();
    return;
  }

  if (firstNotice) firstNotice.classList.add('hidden');
  if (pickerWrapper) pickerWrapper.classList.remove('hidden');
  if (!listEl) return;

  const q = String(filterText || '').trim().toLowerCase();
  const candidates = (stagesList || []).filter(s => {
    const isDiv = s.is_division || s.is_composite_unit || s.unit_category === 'DIVISION' || s.unit_category === 'COMPOSITE_UNIT' || s.is_group_unit;
    if (isDiv) return false;
    if (currentEditingStageKey && s.stage_key === currentEditingStageKey) return false;
    if (!q) return true;
    const hay = `${s.stage_key || ''} ${s.name || ''} ${s.parent_stage_key || ''}`.toLowerCase();
    return hay.includes(q);
  });

  if (candidates.length === 0) {
    listEl.innerHTML = `<p class="text-gray-400 italic text-[11px] text-center py-4">No matching source units found.</p>`;
    renderConsumedInputsBySource();
    return;
  }

  listEl.innerHTML = candidates.map(s => {
    const checked = currentStageSources.includes(s.stage_key);
    const parentLabel = s.parent_stage_key ? `<span class="text-[10px] text-gray-400">in ${escapeHtml(s.parent_stage_key)}</span>` : `<span class="text-[10px] text-blue-500">Top-Level</span>`;
    return `
      <label class="flex items-center justify-between px-3 py-2 bg-white hover:bg-indigo-50/50 cursor-pointer transition-colors">
        <div class="flex items-center space-x-2.5 min-w-0">
          <input type="checkbox" ${checked ? 'checked' : ''}
                 onchange="toggleStageSource('${escapeHtml(s.stage_key)}', this.checked)"
                 class="rounded border-gray-300 text-indigo-600 focus:ring-indigo-500">
          <span class="px-2 py-0.5 rounded font-mono font-bold bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px] shrink-0">${escapeHtml(s.stage_key)}</span>
          <span class="font-semibold text-gray-800 truncate">${escapeHtml(s.name)}</span>
        </div>
        <div class="shrink-0 ml-2">${parentLabel}</div>
      </label>`;
  }).join('');

  renderConsumedInputsBySource();
}

function renderStageInputsList() {
  renderStageSourcesChecklist('');
}

function addSelectedStageOutputItems() {
  // Fallback to hidden select if no items selected in multi-select
  if (selectedOutputBomCodes.size === 0) {
    const hiddenSelect = document.getElementById('stage-output-comp');
    if (hiddenSelect && hiddenSelect.value) {
      selectedOutputBomCodes.add(hiddenSelect.value);
    }
  }

  if (selectedOutputBomCodes.size === 0) {
    showToast('Please select one or more output products from the dropdown', 'warning');
    toggleOutputDropdown(true);
    return;
  }

  let addedCount = 0;
  let alreadyExistCount = 0;

  selectedOutputBomCodes.forEach(code => {
    const existing = currentStageOutputs.find(o => (o.item_code || '').toUpperCase() === code.toUpperCase());
    if (existing) {
      alreadyExistCount++;
      return;
    }

    const comp = masterBomList.find(c => c.component_id === code);
    const name = comp ? comp.component_name : code;
    const unit = (comp && comp.unit) ? comp.unit : 'pcs';

    currentStageOutputs.push({
      item_code: code,
      name: name,
      unit: unit,
      description: comp?.description || ''
    });
    addedCount++;
  });

  selectedOutputBomCodes.clear();
  renderOutputMultiSelectDropdown();
  renderStageOutputsList();
  toggleOutputDropdown(false);

  if (addedCount > 0) {
    showToast(`Added ${addedCount} output product${addedCount === 1 ? '' : 's'}${alreadyExistCount > 0 ? ` (${alreadyExistCount} already defined)` : ''}`, 'success');
  } else if (alreadyExistCount > 0) {
    showToast(`Selected output product(s) are already defined for this unit`, 'info');
  }
}

function removeStageOutputItem(index) {
  currentStageOutputs.splice(index, 1);
  renderStageOutputsList();
  renderOutputMultiSelectDropdown();
}

function renderStageOutputsList() {
  const tbody = document.getElementById('stage-output-items-tbody');
  const badge = document.getElementById('stage-outputs-count-badge');
  if (badge) badge.innerText = `${currentStageOutputs.length} Output${currentStageOutputs.length === 1 ? '' : 's'} Defined`;
  if (!tbody) return;

  if (currentStageOutputs.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="4" class="py-4 text-center text-gray-400 italic text-[11px]">
          No output products defined for this unit yet. Use the form above to add outputs.
        </td>
      </tr>
    `;
    return;
  }

  tbody.innerHTML = currentStageOutputs.map((item, idx) => `
    <tr class="hover:bg-gray-50/80 border-b border-gray-100 transition-colors">
      <td class="py-2.5 px-3 font-mono font-bold text-indigo-700">${escapeHtml(item.item_code)}</td>
      <td class="py-2.5 px-3 font-semibold text-gray-800">${escapeHtml(item.name)}</td>
      <td class="py-2.5 px-3 font-mono text-gray-500">${escapeHtml(item.unit || 'pcs')}</td>
      <td class="py-2.5 px-3 text-right">
        <button type="button" onclick="removeStageOutputItem(${idx})" class="text-rose-500 hover:text-rose-700 font-bold px-2 py-1 hover:bg-rose-50 rounded-lg text-xs transition-colors">
          ✕ Remove
        </button>
      </td>
    </tr>
  `).join('');
}

// Dropdown click outside and Escape key listeners
document.addEventListener('click', function(event) {
  const inContainer = document.getElementById('stage-input-multiselect-container');
  if (inContainer && isInputDropdownOpen && !inContainer.contains(event.target)) {
    toggleInputDropdown(false);
  }
  const outContainer = document.getElementById('stage-output-multiselect-container');
  if (outContainer && isOutputDropdownOpen && !outContainer.contains(event.target)) {
    toggleOutputDropdown(false);
  }
});

document.addEventListener('keydown', function(event) {
  if (event.key === 'Escape') {
    if (isInputDropdownOpen) toggleInputDropdown(false);
    if (isOutputDropdownOpen) toggleOutputDropdown(false);
  }
});

async function saveStageCustomization(event) {
  event.preventDefault();
  const origId = document.getElementById('stage-orig-id').value;
  const stageKey = document.getElementById('stage-key-input').value.trim().toUpperCase();
  const stageName = document.getElementById('stage-name-input').value.trim();
  const unitCategory = document.getElementById('unit-category-input')?.value || 'WORK_CENTER';
  const isDivision = (unitCategory === 'DIVISION' || unitCategory === 'COMPOSITE_UNIT' || unitCategory === 'GROUP' || unitCategory === 'PARENT');
  const seq = parseInt(document.getElementById('stage-sequence-input').value, 10) || 10;
  const parentKey = isDivision ? '' : (document.getElementById('stage-parent-input')?.value?.trim() || '');
  const desc = document.getElementById('stage-desc-input')?.value.trim() || '';

  if (!stageKey || !stageName) {
    showToast('Code and Name are required', 'error');
    return;
  }

  const checkedProps = [];
  const mutableProps = [];
  if (!isDivision) {
    document.querySelectorAll('input[name="stage_property_checkbox"]:checked').forEach(cb => {
      checkedProps.push(cb.value);
    });
    document.querySelectorAll('input[name="stage_mutable_property_checkbox"]:checked').forEach(cb => {
      if (checkedProps.includes(cb.value)) {
        mutableProps.push(cb.value);
      }
    });
  }

  // Strict validation: Division cannot define sources, outputs, or parameter specs
  if (isDivision) {
    const hasProps = document.querySelectorAll('input[name="stage_property_checkbox"]:checked').length > 0;
    if (currentStageSources.length > 0 || currentStageOutputs.length > 0 || hasProps) {
      showToast('Divisions coordinate Work Centers and cannot define source units, outputs, or parameter tracking specifications.', 'error');
      return;
    }
  }

  const firstOutput = (!isDivision && currentStageOutputs.length > 0) ? currentStageOutputs[0] : null;
  const outputCompId = firstOutput ? firstOutput.item_code : (!isDivision ? (document.getElementById('stage-output-comp')?.value || '') : '');
  let outputCompName = firstOutput ? firstOutput.name : '';
  if (!outputCompName && outputCompId) {
    const comp = masterBomList.find(c => c.component_id === outputCompId);
    outputCompName = comp ? comp.component_name : outputCompId;
  }

  const widgetsConfig = isDivision ? {} : {
    tag_printer: {
      enabled: document.getElementById('widget-printer-enable')?.checked ?? true,
      label_size: document.getElementById('widget-printer-size')?.value || 'standard_sticker',
      include_qr: document.getElementById('widget-printer-qr')?.checked ?? true,
      include_barcode: true
    },
    auto_tag_generator: {
      enabled: document.getElementById('widget-autotag-enable')?.checked ?? true,
      prefix: document.getElementById('widget-autotag-prefix')?.value.trim() || (stageKey ? `${stageKey.slice(0, 3)}-` : 'SN-'),
      digits: parseInt(document.getElementById('widget-autotag-digits')?.value, 10) || 5,
      include_date: document.getElementById('widget-autotag-date')?.checked ?? true
    },
    tag_scanner: {
      enabled: document.getElementById('widget-scanner-enable')?.checked ?? true,
      verify_against_bom: document.getElementById('widget-scanner-verify-bom')?.checked ?? true
    },
    instructions_pdf: {
      enabled: document.getElementById('widget-instructions-enable')?.checked ?? false,
      title: document.getElementById('widget-instructions-title')?.value.trim() || 'Workstation Instructions'
    }
  };

  const resolvedCategory = isDivision ? 'DIVISION' : 'WORK_CENTER';
  const selectedRole = isDivision ? '' : (document.getElementById('stage-role-input')?.value || 'GENERAL');
  const allowDropFaulty = isDivision ? false : Boolean(document.getElementById('stage-allow-drop-faulty')?.checked);
  const payload = {
    pu_id: currentPuId,
    stage_key: stageKey,
    name: stageName,
    sequence_num: seq,
    sequence: seq,
    description: desc,
    unit_category: resolvedCategory,
    stage_role: selectedRole,
    allow_drop_faulty: allowDropFaulty,
    assembly_type: resolvedCategory,
    is_subassembly: !isDivision && Boolean(parentKey),
    parent_stage_key: isDivision ? '' : parentKey,
    parent_division_key: isDivision ? '' : parentKey,
    bom_inputs: (isDivision || currentEditingIsFirstUnit) ? [] : currentStageInputs,
    source_stages: (isDivision || currentEditingIsFirstUnit) ? [] : currentStageSources,
    output_items: isDivision ? [] : currentStageOutputs,
    output_product_code: isDivision ? '' : outputCompId,
    output_product_name: isDivision ? '' : outputCompName,
    assigned_parameters: isDivision ? [] : checkedProps,
    mutable_parameters: isDivision ? [] : mutableProps,
    enabled_widgets: widgetsConfig
  };

  try {
    let savedStageId = origId;
    if (origId) {
      const updRes = await SettingsAPI.updateCustomizationStage(origId, payload);
      savedStageId = (updRes && updRes.data && updRes.data.id) || origId;
      showToast(`${isDivision ? 'Division' : 'Work Center'} '${stageName}' updated successfully`, 'success');
    } else {
      const crtRes = await SettingsAPI.createCustomizationStage(payload, currentPuId);
      savedStageId = crtRes && crtRes.data && crtRes.data.id;
      showToast(`${isDivision ? 'Division' : 'Work Center'} '${stageName}' created successfully`, 'success');
    }
    // If Admin chose a PDF file on a Work Center, upload it automatically
    const pdfInput = document.getElementById('widget-instructions-file');
    const pendingPdf = !isDivision && pdfInput && pdfInput.files && pdfInput.files[0];
    if (pendingPdf && savedStageId) {
      const titleVal = document.getElementById('widget-instructions-title')?.value.trim() || 'Workstation Instructions';
      const enableFlag = document.getElementById('widget-instructions-enable')?.checked ?? true;
      await SettingsAPI.uploadStageInstructionsPdf(savedStageId, pendingPdf, titleVal, enableFlag);
      pdfInput.value = '';
      showToast(`Uploaded instructions PDF '${pendingPdf.name}'.`, 'success');
    }
    await loadCustomizationStages();
    handleCancelUnitCustomization();
  } catch (err) {
    console.error('Failed to save stage:', err);
    showToast(err.message, 'error');
  }
}

// =========================================================================
// CSV BULK UPLOAD CONTROLLERS (Master BoM Components & Recorded Parameters)
// =========================================================================

function _escapeCsvHtml(str) {
  return String(str == null ? '' : str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function openBomCsvModal() {
  document.getElementById('settings-csv-mode').value = 'bom';
  document.getElementById('settings-csv-modal-title').textContent = 'Upload Master BoM Components (CSV)';
  document.getElementById('settings-csv-modal-subtitle').textContent = 'Import new components or update existing BoM definitions for this Production Unit.';
  document.getElementById('settings-csv-columns-hint').innerHTML = `
    <div><strong class="text-slate-800">Required:</strong> <code class="px-1 py-0.5 rounded bg-indigo-50 text-indigo-800 font-mono">component_id</code>, <code class="px-1 py-0.5 rounded bg-indigo-50 text-indigo-800 font-mono">component_name</code></div>
    <div class="mt-1"><strong class="text-slate-800">Optional:</strong> <code class="font-mono">category</code>, <code class="font-mono">is_traceable</code> (true/false), <code class="font-mono">description</code></div>
  `;
  const fileEl = document.getElementById('settings-csv-file-input');
  if (fileEl) fileEl.value = '';
  document.getElementById('settings-csv-error-box')?.classList.add('hidden');
  document.getElementById('modal-settings-csv-import')?.classList.remove('hidden');
}

function openParamsCsvModal() {
  document.getElementById('settings-csv-mode').value = 'parameters';
  document.getElementById('settings-csv-modal-title').textContent = 'Upload Recorded Parameters (CSV)';
  document.getElementById('settings-csv-modal-subtitle').textContent = 'Import new parameters or update existing parameter definitions for this Production Unit.';
  document.getElementById('settings-csv-columns-hint').innerHTML = `
    <div><strong class="text-slate-800">Required:</strong> <code class="px-1 py-0.5 rounded bg-emerald-50 text-emerald-800 font-mono">property_key</code>, <code class="px-1 py-0.5 rounded bg-emerald-50 text-emerald-800 font-mono">property_name</code></div>
    <div class="mt-1"><strong class="text-slate-800">Optional:</strong> <code class="font-mono">data_type</code> (TEXT|NUMERIC|BOOLEAN|SELECT|RADIO|PDF), <code class="font-mono">unit</code>, <code class="font-mono">options</code> (pipe-separated for SELECT/RADIO, e.g. analyzing|working|ready), <code class="font-mono">default_value</code>, <code class="font-mono">is_required</code>, <code class="font-mono">is_critical</code>, <code class="font-mono">description</code></div>
  `;
  const fileEl = document.getElementById('settings-csv-file-input');
  if (fileEl) fileEl.value = '';
  document.getElementById('settings-csv-error-box')?.classList.add('hidden');
  document.getElementById('modal-settings-csv-import')?.classList.remove('hidden');
}

function closeSettingsCsvModal() {
  document.getElementById('modal-settings-csv-import')?.classList.add('hidden');
}

function downloadSettingsCsvSample() {
  const mode = document.getElementById('settings-csv-mode')?.value || 'bom';
  let filename = 'master_bom_template.csv';
  let content = '';
  if (mode === 'bom') {
    filename = 'master_bom_template.csv';
    content = [
      'component_id,component_name,category,is_traceable,description',
      'COMP-RAW-001,Precision Machined Housing,Mechanical,true,Serialized anodized aluminum housing',
      'COMP-CON-001,M3x8 Stainless Screw,Fastener,false,Batch-tracked mounting hardware'
    ].join('\n');
  } else {
    filename = 'recorded_parameters_template.csv';
    content = [
      'property_key,property_name,data_type,unit,options,default_value,is_required,is_critical,description',
      'po_number,PO Number,TEXT,,, ,true,false,Purchase Order reference number',
      'fill_weight_mg,Fill Weight,NUMERIC,mg,, ,true,true,Measured fill weight in milligrams',
      'physical_condition,Physical Condition,SELECT,,OK|Damaged,OK,true,true,Incoming visual inspection status',
      'work_status,Work Status,RADIO,,analyzing|working|ready,analyzing,true,false,Tick current processing status',
      'certificate_pdf,Certificate / Report (PDF),PDF,,, ,false,false,Attach CoC or inspection report PDF document',
      'seal_verified,Seal Verified,BOOLEAN,,, ,true,true,Confirm tamper seal integrity'
    ].join('\n').replace(/, ,/g, ',,');
  }
  const blob = new Blob([content + '\n'], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

async function submitSettingsCsvImport(event) {
  event.preventDefault();
  const mode = document.getElementById('settings-csv-mode')?.value || 'bom';
  const fileInput = document.getElementById('settings-csv-file-input');
  const file = fileInput && fileInput.files && fileInput.files[0];
  const errBox = document.getElementById('settings-csv-error-box');
  const errSummary = document.getElementById('settings-csv-error-summary');
  const errTbody = document.getElementById('settings-csv-error-tbody');
  const submitBtn = document.getElementById('btn-submit-settings-csv');

  if (!file) {
    showToast('Please select a CSV file to upload.', 'error');
    return;
  }

  if (errBox) errBox.classList.add('hidden');
  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span>⏳</span><span>Validating &amp; Uploading...</span>';
  }

  try {
    const res = mode === 'bom'
      ? await SettingsAPI.importMasterBomCsv(file, currentPuId)
      : await SettingsAPI.importComponentPropertiesCsv(file, currentPuId);

    const msg = (res && res.data && res.data.message) || 'CSV imported successfully.';
    showToast(msg, 'success');
    closeSettingsCsvModal();

    if (mode === 'bom') {
      await loadMasterBomComponents(bomSearchQuery);
      setBomSectionExpanded('traceable', true);
      setBomSectionExpanded('nontraceable', true);
    } else {
      await loadComponentProperties();
      setParametersSectionExpanded(true);
    }
  } catch (err) {
    const errs = Array.isArray(err.errors) ? err.errors : [];
    if (errBox && errSummary && errTbody) {
      errSummary.textContent = err.message || 'CSV validation failed.';
      errTbody.innerHTML = (errs.length > 0 ? errs : [{ row: 1, field: 'file', error: err.message }]).map(e => `
        <tr>
          <td class="py-1.5 px-2.5 font-mono font-bold">${_escapeCsvHtml(e.row || '-')}</td>
          <td class="py-1.5 px-2.5 font-mono">${_escapeCsvHtml(e.component_id || e.property_key || '-')}</td>
          <td class="py-1.5 px-2.5 font-mono text-rose-700">${_escapeCsvHtml(e.field || '-')}</td>
          <td class="py-1.5 px-2.5">${_escapeCsvHtml(e.error || 'Invalid value')}</td>
        </tr>
      `).join('');
      errBox.classList.remove('hidden');
    }
    showToast(err.message || 'CSV upload failed.', 'error');
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.innerHTML = '<span>📤</span><span>Validate &amp; Upload CSV</span>';
    }
  }
}



