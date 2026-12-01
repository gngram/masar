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
    if (bomTitleEl) bomTitleEl.textContent = `${currentPuData.name} BoM Components`;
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

async function loadMasterBomComponents(search = '') {
  const tbody = document.getElementById('master-bom-table-body');
  if (!tbody) return;

  try {
    const res = await SettingsAPI.listMasterBomComponents(search, currentPuId);
    if (!res.success) throw new Error(res.error || 'Failed to fetch components');
    masterBomList = res.data || [];
    renderMasterBomTable();
  } catch (err) {
    console.error('Failed to load BoM components:', err);
    tbody.innerHTML = `<tr><td colspan="4" class="py-4 text-center text-rose-500 font-semibold">Error: ${err.message}</td></tr>`;
  }
}

function renderMasterBomTable() {
  const tbody = document.getElementById('master-bom-table-body');
  if (!tbody) return;

  if (masterBomList.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="4" class="py-8 text-center text-gray-400">
          <p class="font-semibold text-gray-500">No Master BoM components defined yet.</p>
          <p class="text-[11px] mt-1">Click "+ Define Component" above to create universal components common across stages.</p>
        </td>
      </tr>
    `;
    return;
  }

  tbody.innerHTML = masterBomList.map(comp => `
    <tr class="hover:bg-slate-50/80 transition-colors">
      <td class="py-2.5 px-4 font-mono font-bold text-gray-900">
        <span class="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-indigo-900">
          ${comp.component_id}
        </span>
      </td>
      <td class="py-2.5 px-4 font-bold text-gray-900">
        ${comp.component_name}
      </td>
      <td class="py-2.5 px-4 text-gray-600">
        ${comp.description || '<span class="text-gray-300 italic">—</span>'}
      </td>
      <td class="py-2.5 px-4 text-right space-x-1 whitespace-nowrap">
        <button onclick="openEditBomComponentModal('${comp.component_id}')" class="px-2 py-1 text-indigo-600 hover:text-indigo-900 hover:bg-indigo-50 rounded font-semibold text-xs transition-colors" title="Edit Component">
          ✏️ Edit
        </button>
        <button onclick="deleteBomComponent('${comp.component_id}')" class="px-2 py-1 text-rose-600 hover:text-rose-900 hover:bg-rose-50 rounded font-semibold text-xs transition-colors" title="Delete Component">
          🗑️
        </button>
      </td>
    </tr>
  `).join('');
}

function openAddBomComponentModal() {
  document.getElementById('modal-bom-comp-title').innerHTML = '<span>🧩</span><span>Define Master BoM Component</span>';
  document.getElementById('bom-comp-orig-id').value = '';
  const idInput = document.getElementById('bom-comp-id');
  idInput.value = '';
  idInput.readOnly = false;
  document.getElementById('bom-comp-name').value = '';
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
  const desc = document.getElementById('bom-comp-desc').value.trim();

  if (!cid || !cname) {
    showToast('Component ID and Name are required', 'error');
    return;
  }

  try {
    if (origId) {
      await SettingsAPI.updateMasterBomComponent(origId, {
        component_id: cid,
        component_name: cname,
        description: desc
      }, currentPuId);
      showToast(`Component '${cid}' updated successfully`, 'success');
    } else {
      await SettingsAPI.createMasterBomComponent({
        component_id: cid,
        component_name: cname,
        description: desc
      }, currentPuId);
      showToast(`Component '${cid}' created successfully`, 'success');
    }
    closeBomComponentModal();
    loadMasterBomComponents();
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
   Master Component Properties Controller
   ========================================================================== */
let componentPropertiesList = [];

async function loadComponentProperties() {
  const tbody = document.getElementById('component-properties-table-body');
  if (!tbody) return;

  try {
    const res = await SettingsAPI.listComponentProperties();
    if (!res.success) throw new Error(res.error || 'Failed to fetch properties');
    componentPropertiesList = res.data || [];
    renderComponentPropertiesTable();
  } catch (err) {
    console.error('Failed to load component properties:', err);
    tbody.innerHTML = `<tr><td colspan="6" class="py-4 text-center text-rose-500 font-semibold">Error: ${err.message}</td></tr>`;
  }
}

function renderComponentPropertiesTable() {
  const tbody = document.getElementById('component-properties-table-body');
  if (!tbody) return;

  if (componentPropertiesList.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="6" class="py-8 text-center text-gray-400">
          <p class="font-semibold text-gray-500">No Component Properties defined yet.</p>
          <p class="text-[11px] mt-1">Click "+ Define Property" above to define universal attributes (e.g. serial number, manufacturer).</p>
        </td>
      </tr>
    `;
    return;
  }

  const typeBadges = {
    TEXT: 'bg-slate-100 text-slate-800 border-slate-200',
    NUMERIC: 'bg-blue-50 text-blue-800 border-blue-200',
    BOOLEAN: 'bg-purple-50 text-purple-800 border-purple-200',
    SELECT: 'bg-emerald-50 text-emerald-800 border-emerald-200'
  };

  tbody.innerHTML = componentPropertiesList.map(prop => `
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
        ${(prop.data_type === 'SELECT' && Array.isArray(prop.options) && prop.options.length > 0) ? `
          <div class="mt-1 flex flex-wrap gap-1 max-w-xs">
            ${prop.options.map(o => `<span class="px-1.5 py-0.2 rounded text-[9px] bg-emerald-50 text-emerald-800 border border-emerald-200 font-mono">${o}</span>`).join('')}
          </div>
        ` : ''}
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
        <button onclick="openEditPropertyModal('${prop.property_key}')" class="px-2 py-1 text-emerald-600 hover:text-emerald-900 hover:bg-emerald-50 rounded font-semibold text-xs transition-colors" title="Edit Property">
          ✏️ Edit
        </button>
        <button onclick="deleteComponentProperty('${prop.property_key}')" class="px-2 py-1 text-rose-600 hover:text-rose-900 hover:bg-rose-50 rounded font-semibold text-xs transition-colors" title="Delete Property">
          🗑️
        </button>
      </td>
    </tr>
  `).join('');
}

function onPropTypeChange(type) {
  const container = document.getElementById('comp-prop-options-container');
  if (!container) return;
  if (type === 'SELECT') {
    container.classList.remove('hidden');
  } else {
    container.classList.add('hidden');
  }
}

function openAddPropertyModal() {
  document.getElementById('modal-comp-prop-title').innerHTML = '<span>🏷️</span><span>Define Component Property</span>';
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
  document.getElementById('modal-comp-prop-title').innerHTML = `<span>✏️</span><span>Edit Property (${prop.property_key})</span>`;
  document.getElementById('comp-prop-orig-key').value = prop.property_key;
  const keyInput = document.getElementById('comp-prop-key');
  keyInput.value = prop.property_key;
  keyInput.readOnly = true;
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
    showToast('Property Key and Display Name are required', 'error');
    return;
  }

  let options = [];
  if (ptype === 'SELECT') {
    const rawOptions = (document.getElementById('comp-prop-options').value || '').trim();
    options = rawOptions
      .split(/[,\n]/)
      .map(o => o.trim())
      .filter(o => o.length > 0);
    if (options.length === 0) {
      showToast('Please provide at least one available option for SELECT data type (separated by comma or newline)', 'error');
      return;
    }
  }

  try {
    if (origKey) {
      await SettingsAPI.updateComponentProperty(origKey, {
        property_name: pname,
        data_type: ptype,
        options: options,
        is_required: isReq,
        description: desc
      });
      showToast(`Property '${pkey}' updated successfully`, 'success');
    } else {
      await SettingsAPI.createComponentProperty({
        property_key: pkey,
        property_name: pname,
        data_type: ptype,
        options: options,
        is_required: isReq,
        description: desc
      });
      showToast(`Property '${pkey}' created successfully`, 'success');
    }
    closePropertyModal();
    loadComponentProperties();
  } catch (err) {
    console.error('Failed to save component property:', err);
    showToast(err.message, 'error');
  }
}

async function deleteComponentProperty(key) {
  if (!confirm(`Are you sure you want to remove Component Property '${key}'?`)) return;

  try {
    await SettingsAPI.deleteComponentProperty(key);
    showToast(`Property '${key}' deleted`, 'info');
    loadComponentProperties();
  } catch (err) {
    console.error('Failed to delete property:', err);
    showToast(err.message, 'error');
  }
}

/* ==========================================================================
   Stage & Sub-Assembly Customization Controller (Multi-Level Cards Flow)
   ========================================================================== */
let stagesList = [];
let currentStageInputs = [];
let currentStageOutputs = [];
let currentView = 'overview'; // 'overview', 'inventory', 'build', 'customize'
let currentCustomizationContext = 'overview'; // 'overview', 'inventory', or 'build'
let currentEditingStageId = null;

const STAGE_ICONS = {
  INVENTORY: '📦',
  INCOMING_INSPECTION: '🔍',
  'ITP-01': '📋',
  'ITP-02': '🔬',
  'ITP-03': '📦',
  'ITP-04': '🗃️',
  SUBASSEMBLY: '⚙️',
  'ITP-05': '🧩',
  MAIN_ASSEMBLY: '🏭',
  'ITP-06': '🔧',
  'ITP-07': '🎯',
  PRODUCTION_TEST: '🧪',
  'ITP-08': '🔌',
  'ITP-09': '📊',
  'ITP-10': '⚡',
  'ITP-11': '🔎',
  'ITP-12': '🛡️',
  RECEIVE: '📥',
  VERIFY: '🔍',
  SCAN: '🏷️',
  VERIFY_STORE: '🔍',
  INSPECT: '🔍',
  STORE: '🏬',
  BUILD: '⚙️',
  TEST: '🔬',
  PACKAGE: '🎁',
  RELEASE: '🛡️',
  STORE_KIT: '🏬',
  ASSEMBLY: '🏭'
};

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

async function reorderStage(event, stageId, direction) {
  if (event && event.stopPropagation) event.stopPropagation();
  try {
    const res = await SettingsAPI.reorderCustomizationStages(stageId, direction, currentPuId);
    if (res && res.data) {
      stagesList = res.data;
    } else {
      await loadCustomizationStages();
    }
    renderStagesOverview();
    showToast('Stage reordered successfully', 'success');
  } catch (err) {
    console.error('Failed to reorder stage:', err);
    showToast('Failed to reorder stage: ' + err.message, 'error');
  }
}

/* --- View 1: High-Level Stages Cards (3 Columns) --- */
function renderStagesOverview() {
  const grid = document.getElementById('high-level-stages-grid');
  if (!grid) return;

  // Filter high-level stages: root stages where parent_stage_key is empty and not subassembly
  const highLevel = stagesList.filter(s => !s.parent_stage_key && !s.is_subassembly);
  highLevel.sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));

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

  // Count inventory sub-units & build sub-assemblies
  const topBuild = getTopLevelBuildStage();
  const buildKey = topBuild ? topBuild.stage_key : 'BUILD';
  const invSubCount = stagesList.filter(s => s.parent_stage_key === 'INVENTORY' || ['RECEIVE', 'VERIFY', 'SCAN', 'VERIFY_STORE', 'INSPECT', 'STORE', 'STORE_KIT'].includes(s.stage_key)).length;
  const buildSubCount = stagesList.filter(s => s.parent_stage_key === buildKey || (s.is_subassembly && s.parent_stage_key !== 'INVENTORY')).length;

  grid.innerHTML = highLevel.map((st, idx) => {
    const isInventory = st.stage_key === 'INVENTORY';
    const isBuild = isTopLevelBuildStage(st);
    const isGroup = st.unit_category === 'GROUP' || st.unit_category === 'PARENT' || isBuild || isInventory;
    const isSubunit = !isGroup && Boolean(st.parent_stage_key);
    const isStandalone = !isGroup && !st.parent_stage_key;
    const icon = STAGE_ICONS[st.stage_key] || (isBuild ? '⚙️' : (isInventory ? '📦' : (isGroup ? '🏛️' : (isSubunit ? '🧩' : '⚡'))));
    const inputsCount = (st.bom_inputs || []).length;
    const outputsCount = (st.output_items || []).length;
    const propsCount = (st.assigned_parameters || []).length;
    const isFirst = idx === 0;
    const isLast = idx === highLevel.length - 1;

    const childUnits = stagesList.filter(s => s.parent_stage_key === st.stage_key);
    const childCount = childUnits.length;

    const printerActive = st.enabled_widgets?.tag_printer?.enabled !== false;
    const autotagActive = st.enabled_widgets?.auto_tag_generator?.enabled !== false;
    const scannerActive = st.enabled_widgets?.tag_scanner?.enabled !== false;

    return `
      <div onclick="handleStageCardClick('${st.stage_key}', '${st.id}')"
           class="group bg-white border border-gray-200 hover:border-indigo-500 hover:shadow-lg rounded-2xl p-5 transition-all duration-200 cursor-pointer flex flex-col justify-between relative overflow-hidden card-hover-effect">
        
        <!-- Top Row: Sequence Badge, Reorder Controls, Stage Key, and Customize Action -->
        <div>
          <div class="flex items-center justify-between mb-3 text-xs">
            <div class="flex items-center space-x-1.5">
              <span class="px-2.5 py-0.5 rounded-full font-bold text-[10px] bg-slate-100 text-slate-700 border border-slate-200 font-mono">
                Step ${st.sequence_num || (idx + 1)}
              </span>
              <!-- 1-Click Reorder Controls -->
              <div class="flex items-center space-x-0.5 bg-slate-100 p-0.5 rounded-md border border-slate-200 text-[10px]" title="Reorder Stage Sequence">
                <button type="button" onclick="reorderStage(event, '${st.id}', 'up')"
                        class="px-1.5 py-0.5 hover:bg-white rounded transition-colors ${isFirst ? 'opacity-30 cursor-not-allowed text-gray-400' : 'text-gray-700 hover:text-indigo-600 font-bold'}"
                        ${isFirst ? 'disabled' : ''} title="Move Earlier (Step Up)">◀</button>
                <button type="button" onclick="reorderStage(event, '${st.id}', 'down')"
                        class="px-1.5 py-0.5 hover:bg-white rounded transition-colors ${isLast ? 'opacity-30 cursor-not-allowed text-gray-400' : 'text-gray-700 hover:text-indigo-600 font-bold'}"
                        ${isLast ? 'disabled' : ''} title="Move Later (Step Down)">▶</button>
              </div>
            </div>

            <div class="flex items-center space-x-1.5">
              <span class="font-mono text-[10px] font-bold text-gray-400 uppercase tracking-wider">
                ${st.stage_key}
              </span>
              <button type="button" onclick="event.stopPropagation(); showUnitCustomizationView('${st.id}', 'overview')"
                      class="px-2 py-0.5 rounded bg-slate-100 hover:bg-purple-100 text-slate-600 hover:text-purple-700 border border-slate-200 text-[10px] font-bold transition-colors flex items-center space-x-1"
                      title="Customize ${st.name}">
                <span>✏️</span><span>Customize</span>
              </button>
            </div>
          </div>

          <!-- Icon, Category Badge & Name -->
          <div class="space-y-1.5 mb-3">
            <div class="flex items-center justify-between">
              <div class="flex items-center space-x-2.5">
                <span class="text-2xl">${icon}</span>
                <h4 class="text-base font-extrabold text-gray-900 group-hover:text-indigo-600 transition-colors">
                  ${st.name}
                </h4>
              </div>
              <span class="px-2 py-0.5 rounded text-[9px] font-bold ${isGroup ? 'bg-amber-100 text-amber-900 border border-amber-300' : (isSubunit ? 'bg-purple-100 text-purple-800 border border-purple-200' : 'bg-slate-100 text-slate-700 border border-slate-200')}">
                ${isGroup ? '🏛️ Group' : (isSubunit ? `🧩 Sub-Unit (${escapeHtml(st.parent_stage_key)})` : '⚙️ Standalone Unit')}
              </span>
            </div>
            <p class="text-xs text-gray-500 line-clamp-2 leading-relaxed">
              ${st.description || (isGroup ? 'Logical group of units (no inputs, outputs, or property specs)' : 'Manufacturing workstation')}
            </p>
          </div>
        </div>

        <!-- Middle Content / Badges -->
        <div>
          ${isInventory ? `
            <div class="mb-4 p-3 bg-gradient-to-r from-blue-50 to-indigo-50 border border-blue-200/80 rounded-xl">
              <div class="flex items-center space-x-1.5 text-blue-900 font-bold text-xs">
                <span>📦</span><span>Group: Inventory</span>
              </div>
              <p class="text-[11px] text-blue-700 mt-1 font-medium">
                Groups <strong>${invSubCount || 3}</strong> constituent units: Receive, Verify, Scan
              </p>
            </div>
          ` : (isBuild ? `
            <div class="mb-4 p-3 bg-gradient-to-r from-purple-50 to-indigo-50 border border-purple-200/80 rounded-xl">
              <div class="flex items-center justify-between">
                <div class="flex items-center space-x-1.5 text-purple-900 font-bold text-xs">
                  <span>⚙️</span><span>Group: Sub-Assemblies</span>
                </div>
                <span class="text-[9px] font-mono px-1.5 py-0.5 rounded bg-purple-100 text-purple-800 font-bold">Group</span>
              </div>
              <p class="text-[11px] text-purple-700 mt-1 font-medium">
                Groups <strong>${buildSubCount}</strong> constituent units &amp; modular sub-assemblies
              </p>
            </div>
          ` : (isGroup ? `
            <div class="mb-4 p-3 bg-gradient-to-r from-amber-50 to-orange-50 border border-amber-200/80 rounded-xl">
              <div class="flex items-center justify-between">
                <div class="flex items-center space-x-1.5 text-amber-900 font-bold text-xs">
                  <span>🏛️</span><span>Group</span>
                </div>
                <span class="text-[9px] font-mono px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 font-bold">${childCount} Constituent Units</span>
              </div>
              <p class="text-[11px] text-amber-800 mt-1 font-medium">
                Groups <strong>${childCount}</strong> units. Groups are just defined; all work specs and widgets are defined in constituent units.
              </p>
            </div>
          ` : `
            <div class="mb-2 grid grid-cols-2 gap-2 text-[11px]">
              <div class="p-2 bg-slate-50 border border-slate-100 rounded-lg">
                <span class="text-gray-400 block text-[9px] uppercase font-bold">Work BoM</span>
                <span class="font-bold text-gray-800">${inputsCount} in / ${outputsCount} out</span>
              </div>
              <div class="p-2 bg-slate-50 border border-slate-100 rounded-lg">
                <span class="text-gray-400 block text-[9px] uppercase font-bold">Properties</span>
                <span class="font-bold text-gray-800">${propsCount} tracked</span>
              </div>
            </div>
            <!-- Widgets Pill Deck -->
            <div class="mb-4 flex flex-wrap gap-1 items-center">
              ${printerActive ? '<span class="text-[9px] font-mono font-bold bg-indigo-50 text-indigo-700 px-1.5 py-0.5 rounded border border-indigo-200">🖨️ Printer</span>' : ''}
              ${autotagActive ? '<span class="text-[9px] font-mono font-bold bg-purple-50 text-purple-700 px-1.5 py-0.5 rounded border border-purple-200">🏷️ Auto Tag</span>' : ''}
              ${scannerActive ? '<span class="text-[9px] font-mono font-bold bg-emerald-50 text-emerald-700 px-1.5 py-0.5 rounded border border-emerald-200">📷 Scanner</span>' : ''}
            </div>
          `))}

          <!-- Footer CTA -->
          <div class="pt-3 border-t border-gray-100 flex items-center justify-between text-xs">
            ${isInventory ? `
              <span class="font-bold text-blue-700 flex items-center space-x-1 group-hover:translate-x-1 transition-transform">
                <span>Explore Inventory Units</span><span>→</span>
              </span>
              <span class="text-[10px] text-blue-600 font-mono font-semibold px-2 py-0.5 rounded bg-blue-100/60">
                Level 1
              </span>
            ` : (isBuild ? `
              <button type="button" onclick="event.stopPropagation(); showUnitCustomizationView('${st.id}', 'overview')"
                      class="font-bold text-purple-700 hover:text-purple-900 flex items-center space-x-1 text-xs"
                      title="Customize Top-Level Build Unit: ${escapeHtml(st.name)} (${escapeHtml(st.stage_key)})">
                <span>✏️</span><span>Customize Group</span>
              </button>
              <button type="button" onclick="event.stopPropagation(); showBuildSubassembliesView('${st.stage_key}')"
                       class="px-2.5 py-1 bg-purple-50 hover:bg-purple-100 text-purple-700 font-bold rounded-lg border border-purple-200 text-xs flex items-center space-x-1 transition-colors">
                <span>Sub-Assemblies (${buildSubCount})</span><span>→</span>
              </button>
            ` : (isGroup ? `
              <span class="font-bold text-amber-800 flex items-center space-x-1 group-hover:translate-x-1 transition-transform">
                <span>Explore Constituent Units (${childCount})</span><span>→</span>
              </span>
              <span class="text-[10px] text-amber-700 font-mono font-semibold px-2 py-0.5 rounded bg-amber-100">
                Group
              </span>
            ` : `
              <span class="font-bold text-gray-700 group-hover:text-indigo-600 flex items-center space-x-1 group-hover:translate-x-1 transition-transform">
                <span>Customize Unit</span><span>→</span>
              </span>
              <span class="text-[10px] text-gray-400 font-mono">
                Direct
              </span>
            `))}
          </div>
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
  subunits.sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));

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

  grid.innerHTML = subunits.map(s => {
    const isReceive = s.stage_key === 'RECEIVE';
    const isVerify = s.stage_key === 'VERIFY' || s.stage_key === 'VERIFY_STORE' || s.stage_key === 'INSPECT';
    const isScan = s.stage_key === 'SCAN' || s.stage_key === 'STORE' || s.stage_key === 'STORE_KIT';
    const icon = STAGE_ICONS[s.stage_key] || (isVerify ? '🔍' : (isScan ? '🏷️' : '📦'));
    const inputsCount = (s.bom_inputs || []).length;
    const propsCount = (s.assigned_parameters || []).length;

    let subLabel = 'Inventory Sub-Unit';
    if (isReceive) subLabel = '1.1 Intake / Receive';
    else if (isVerify) subLabel = '1.2 Verify';
    else if (isScan) subLabel = '1.3 Scan';

    return `
      <div onclick="showUnitCustomizationView('${s.id}', 'inventory')"
           class="group bg-white border border-gray-200 hover:border-blue-400 hover:shadow-lg rounded-2xl p-5 transition-all duration-200 cursor-pointer flex flex-col justify-between relative overflow-hidden card-hover-effect">
        <div>
          <!-- Top Row -->
          <div class="flex items-center justify-between mb-3 text-xs">
            <span class="px-2 py-0.5 rounded font-bold text-[10px] bg-slate-100 text-slate-700 border border-slate-200 font-mono">
              Step 1.${s.sequence_num || 1}
            </span>
            <span class="px-2 py-0.5 rounded font-bold text-[10px] bg-blue-100 text-blue-800 border border-blue-200">
              ${subLabel}
            </span>
          </div>

          <!-- Title & Code -->
          <div class="space-y-1 mb-3">
            <div class="flex items-center space-x-2">
              <span class="text-xl">${icon}</span>
              <h4 class="text-sm font-extrabold text-gray-900 group-hover:text-blue-700 transition-colors">
                ${s.name}
              </h4>
            </div>
            <div class="font-mono text-[10px] font-bold text-gray-400 uppercase">
              ${s.stage_key}
            </div>
            <p class="text-[11px] text-gray-500 line-clamp-2 leading-relaxed">
              ${s.description || 'Inventory sub-unit operation'}
            </p>
          </div>
        </div>

        <div>
          <!-- Output / Role Notice -->
          <div class="mb-3 p-2 bg-slate-50 border border-slate-100 rounded-lg text-[11px]">
            ${isReceive ? `
              <span class="text-blue-800 font-bold block text-[10px] flex items-center space-x-1">
                <span>📥</span><span>Input BoM Intake &amp; Purchase Orders</span>
              </span>
              <span class="text-[10px] text-gray-500">Generates POs; flows to Verify for QA</span>
            ` : (isVerify ? `
              <span class="text-amber-800 font-bold block text-[10px] flex items-center space-x-1">
                <span>🔍</span><span>Quality Inspection &amp; Verification Gate</span>
              </span>
              <span class="text-[10px] text-gray-500">Routes OK items to Scan; Faulty to Quarantine</span>
            ` : (isScan ? `
              <span class="text-emerald-800 font-bold block text-[10px] flex items-center space-x-1">
                <span>🏷️</span><span>Cleanroom Stock &amp; Barcode Scanning</span>
              </span>
              <span class="text-[10px] text-gray-500">Tracked items available for Build kits</span>
            ` : `
              <span class="text-blue-800 font-bold block text-[10px] flex items-center space-x-1">
                <span>📦</span><span>Inventory Sub-Unit</span>
              </span>
              <span class="text-[10px] text-gray-500">Customizable inventory operation</span>
            `))}
          </div>

          <!-- Summary Pills -->
          <div class="mb-4 grid grid-cols-2 gap-2 text-[11px]">
            <div class="p-1.5 bg-slate-50 border border-slate-100 rounded-lg text-center">
              <span class="font-bold text-gray-800">${inputsCount}</span>
              <span class="text-[10px] text-gray-500 block">BoM Inputs</span>
            </div>
            <div class="p-1.5 bg-slate-50 border border-slate-100 rounded-lg text-center">
              <span class="font-bold text-gray-800">${propsCount}</span>
              <span class="text-[10px] text-gray-500 block">Properties</span>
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
      breadcrumbTitle.textContent = `${topBuild.name} (${topBuild.stage_key}) - Level 1: Sub-Assemblies`;
    }
    if (headerTitle) {
      headerTitle.textContent = `${topBuild.name} (${topBuild.stage_key}): Sub-Assemblies`;
    }
    if (headerSubtitle) {
      headerSubtitle.textContent = `Modular sub-assembly units operating under ${topBuild.name}. Click any card to customize individual inputs, outputs, and parameters.`;
    }
    if (btnCustTop) {
      btnCustTop.onclick = (e) => {
        if (e && e.stopPropagation) e.stopPropagation();
        showUnitCustomizationView(topBuild.id, 'build');
      };
      btnCustTop.title = `Customize Top-Level Build Stage: ${topBuild.name} (${topBuild.stage_key})`;
    }
  }

  // Filter sub-assemblies and assemblies under this build stage
  const subassemblies = stagesList.filter(s => s.parent_stage_key === parentKey || s.parent_stage_key === 'BUILD' || (s.is_subassembly && s.parent_stage_key !== 'INVENTORY' && !['RECEIVE', 'VERIFY', 'SCAN', 'VERIFY_STORE', 'INSPECT', 'STORE', 'STORE_KIT'].includes(s.stage_key)));
  subassemblies.sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));

  if (subassemblies.length === 0) {
    grid.innerHTML = `
      <div class="col-span-3 py-10 text-center text-gray-400 bg-white rounded-2xl border border-dashed border-gray-200">
        <span class="text-3xl block mb-2">⚙️</span>
        <p class="font-bold text-gray-700 text-sm">No sub-assemblies or assemblies defined under ${topBuild ? topBuild.name : 'Build'} yet.</p>
        <p class="text-xs text-gray-400 mt-1">Click "+ Define Sub-Assembly Unit" to add modular build units.</p>
      </div>
    `;
    return;
  }

  grid.innerHTML = subassemblies.map(s => {
    const isMainAssembly = s.stage_key.includes('MAIN') || s.stage_key.includes('INTEGRATION');
    const inputsCount = (s.bom_inputs || []).length;
    const propsCount = (s.assigned_parameters || []).length;

    return `
      <div onclick="showUnitCustomizationView('${s.id}', 'build')"
           class="group bg-white border border-gray-200 hover:border-purple-400 hover:shadow-lg rounded-2xl p-5 transition-all duration-200 cursor-pointer flex flex-col justify-between relative overflow-hidden card-hover-effect">
        
        <div>
          <!-- Top Row: Unit Sequence & Type Badge -->
          <div class="flex items-center justify-between mb-3 text-xs">
            <span class="px-2 py-0.5 rounded font-bold text-[10px] bg-slate-100 text-slate-700 border border-slate-200 font-mono">
              Unit ${s.sequence_num || 1}
            </span>
            <span class="px-2 py-0.5 rounded font-bold text-[10px] ${isMainAssembly ? 'bg-indigo-100 text-indigo-800 border border-indigo-200' : 'bg-purple-100 text-purple-800 border border-purple-200'}">
              ${isMainAssembly ? 'Main Assembly' : 'Sub-Assembly'}
            </span>
          </div>

          <!-- Title & Code -->
          <div class="space-y-1 mb-3">
            <div class="font-mono text-[10px] font-bold text-gray-400 uppercase">
              ${s.stage_key}
            </div>
            <h4 class="text-sm font-extrabold text-gray-900 group-hover:text-purple-700 transition-colors">
              ${s.name}
            </h4>
            <p class="text-[11px] text-gray-500 line-clamp-2 leading-relaxed">
              ${s.description || 'Modular assembly and subassembly operation'}
            </p>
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
              <span class="text-[10px] text-gray-500 block">Properties</span>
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
    const stagesBtn = document.getElementById('tab-btn-stages');
    const bomBtn = document.getElementById('tab-btn-bom');
    if (stagesPane) stagesPane.classList.remove('hidden');
    if (bomPane) bomPane.classList.add('hidden');
    if (stagesBtn) stagesBtn.classList.add('active');
    if (bomBtn) bomBtn.classList.remove('active');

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
      if (returnContext === 'inventory') {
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
            <span>←</span><span>High-Level Stages</span>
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
  const stagesBtn = document.getElementById('tab-btn-stages');
  const bomBtn = document.getElementById('tab-btn-bom');
  if (stagesPane) stagesPane.classList.remove('hidden');
  if (bomPane) bomPane.classList.add('hidden');
  if (stagesBtn) stagesBtn.classList.add('active');
  if (bomBtn) bomBtn.classList.remove('active');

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
  let initialCategory = (type === 'parent' || type === 'group') ? 'GROUP' : 'UNIT';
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

  resetStageMultiSelectDropdowns();
  populateStageModalDropdowns();

  if (document.getElementById('stage-output-comp')) {
    document.getElementById('stage-output-comp').value = '';
  }

  currentStageInputs = [];
  renderStageInputsList();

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

  // Set category & parent
  handleUnitCategoryChange(initialCategory);
  if (initialCategory === 'UNIT') {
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
  let count = 0;
  if (p) count++;
  if (a) count++;
  if (s) count++;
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

function populateParentStageSelect(selectedParentKey = '') {
  const select = document.getElementById('stage-parent-input');
  if (!select) return;
  const currentId = document.getElementById('stage-orig-id')?.value;
  // Candidates: stages that are GROUP or have children or root stages
  const groups = stagesList.filter(s => {
    if (currentId && String(s.id) === String(currentId)) return false;
    return s.unit_category === 'GROUP' || s.unit_category === 'PARENT' || s.assembly_type === 'BUILD_UNIT' || s.assembly_type === 'GROUP_CONTAINER' || s.stage_key === 'BUILD' || s.stage_key === 'INVENTORY' || s.stage_key === 'INCOMING_INSPECTION' || s.stage_key === 'SUBASSEMBLY' || s.stage_key === 'MAIN_ASSEMBLY' || s.stage_key === 'PRODUCTION_TEST';
  });

  select.innerHTML = '<option value="">-- None (Standalone Unit) --</option>' + groups.map(p => `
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
  if (parentKey) {
    const parent = stagesList.find(s => s.stage_key === parentKey);
    const parentName = parent ? parent.name : parentKey;
    if (iconEl) iconEl.innerText = '🧩';
    if (badgeEl) {
      badgeEl.innerHTML = `
        <span class="px-2.5 py-0.5 rounded font-bold text-xs bg-purple-100 text-purple-800 border border-purple-200">
          🧩 Sub-Unit under ${escapeHtml(parentName)}
        </span>
      `;
    }
  } else {
    if (iconEl) iconEl.innerText = '⚙️';
    if (badgeEl) {
      badgeEl.innerHTML = `
        <span class="px-2.5 py-0.5 rounded font-bold text-xs bg-slate-100 text-slate-800 border border-slate-200">
          ⚙️ Standalone Unit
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

  const memberUnits = stagesList.filter(s => s.parent_stage_key === stageKey);
  section.classList.remove('hidden');

  if (memberUnits.length === 0) {
    container.innerHTML = `
      <div class="p-4 text-center bg-slate-50 rounded-xl border border-dashed border-gray-300">
        <p class="text-xs text-gray-500 font-medium">No constituent units currently grouped under "${stageKey}".</p>
        <p class="text-[11px] text-gray-400 mt-0.5">Click "Add Unit into this Group" above to create operational units inside this group.</p>
      </div>
    `;
    return;
  }

  container.innerHTML = memberUnits.map(unit => {
    const bomCount = (unit.bom_inputs || []).length;
    const outCount = (unit.output_items || []).length || (unit.output_product_name ? 1 : 0);
    const propsCount = (unit.assigned_parameters || []).length;
    return `
      <div class="flex items-center justify-between p-3 bg-slate-50 hover:bg-slate-100 rounded-xl border border-gray-200 transition-colors">
        <div class="flex items-center space-x-3">
          <span class="w-7 h-7 rounded-lg bg-indigo-100 text-indigo-800 font-mono text-xs font-bold flex items-center justify-center">
            ${unit.sequence_num || '--'}
          </span>
          <div>
            <div class="flex items-center space-x-2">
              <span class="font-bold text-gray-900 text-xs">${escapeHtml(unit.name)}</span>
              <span class="font-mono text-[10px] text-gray-500 bg-white px-1.5 py-0.5 rounded border border-gray-200">${escapeHtml(unit.stage_key)}</span>
            </div>
            <div class="flex items-center space-x-2 text-[10px] text-gray-500 mt-0.5">
              <span>📥 <strong>${bomCount}</strong> input(s)</span>
              <span>•</span>
              <span>📤 <strong>${outCount}</strong> output(s)</span>
              <span>•</span>
              <span>🏷️ <strong>${propsCount}</strong> property spec(s)</span>
            </div>
          </div>
        </div>
        <div class="flex items-center space-x-2">
          <button type="button" onclick="showUnitCustomizationView('${unit.id}')" class="px-2.5 py-1 text-xs font-semibold text-indigo-700 bg-white hover:bg-indigo-50 border border-indigo-200 rounded-lg shadow-2xs">
            Edit Unit →
          </button>
        </div>
      </div>
    `;
  }).join('');
}

function handleAddUnitIntoCurrentGroup() {
  const groupKey = document.getElementById('stage-key-input')?.value.trim().toUpperCase();
  openAddStagePage();
  handleUnitCategoryChange('UNIT');
  if (groupKey) {
    populateParentStageSelect(groupKey);
    handleParentGroupChange(groupKey);
  }
}

function handleUnitCategoryChange(category) {
  const normCat = (category === 'GROUP' || category === 'PARENT') ? 'GROUP' : 'UNIT';
  const categorySelect = document.getElementById('unit-category-input');
  if (categorySelect && categorySelect.value !== normCat) {
    categorySelect.value = normCat;
  }

  const parentNotice = document.getElementById('parent-unit-notice');
  const groupMembersSection = document.getElementById('group-members-section');
  const parentContainer = document.getElementById('stage-parent-container');
  const inputsSection = document.getElementById('stage-inputs-section');
  const outputSection = document.getElementById('stage-output-section');
  const widgetsSection = document.getElementById('stage-widgets-section');
  const propertiesSection = document.getElementById('stage-properties-section');

  const currentKey = document.getElementById('stage-key-input')?.value.trim().toUpperCase();

  if (normCat === 'GROUP') {
    // Groups are purely containers: no widgets, no inputs, no outputs, no properties, no parent
    if (parentNotice) parentNotice.classList.remove('hidden');
    if (parentContainer) parentContainer.classList.add('hidden');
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
          🏛️ Group
        </span>
      `;
    }
  } else {
    // UNIT: Standalone when parent is None, sub-unit under group otherwise. All widgets & specs available!
    if (parentNotice) parentNotice.classList.add('hidden');
    if (groupMembersSection) groupMembersSection.classList.add('hidden');
    if (parentContainer) parentContainer.classList.remove('hidden');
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
  const isTopBuild = isTopLevelBuildStage(stage);
  
  let category = stage.unit_category;
  if (category in {'GROUP': 1, 'PARENT': 1} || isTopBuild || stage.stage_key === 'INVENTORY' || stage.stage_key === 'INCOMING_INSPECTION' || stage.stage_key === 'SUBASSEMBLY' || stage.stage_key === 'MAIN_ASSEMBLY' || stage.stage_key === 'PRODUCTION_TEST' || stage.assembly_type === 'BUILD_UNIT' || stage.assembly_type === 'GROUP_CONTAINER') {
    category = 'GROUP';
  } else {
    category = 'UNIT';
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
  if (category === 'UNIT') {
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
  if (outputSection && category !== 'GROUP') {
    if (isReceive) outputSection.classList.add('hidden');
    else outputSection.classList.remove('hidden');
  }

  // Output Products List
  currentStageOutputs = Array.isArray(stage.output_items) ? JSON.parse(JSON.stringify(stage.output_items)) : [];
  if (currentStageOutputs.length === 0 && (stage.output_product_code || stage.output_product_name) && category !== 'GROUP') {
    currentStageOutputs = [{
      item_code: stage.output_product_code || '',
      name: stage.output_product_name || stage.output_product_code || '',
      unit: 'pcs',
      description: ''
    }];
  }
  renderStageOutputsList();

  currentStageInputs = Array.isArray(stage.bom_inputs) ? JSON.parse(JSON.stringify(stage.bom_inputs)) : [];
  renderStageInputsList();

  resetStageMultiSelectDropdowns();
  populateStageModalDropdowns();

  const assigned = Array.isArray(stage.assigned_parameters) ? stage.assigned_parameters : [];
  document.querySelectorAll('input[name="stage_property_checkbox"]').forEach(cb => {
    cb.checked = assigned.includes(cb.value);
  });
  updateStagePropertiesBadge();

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

  updateWidgetsBadge();

  // Show Delete button on existing
  const delBtn = document.getElementById('btn-delete-stage-unit');
  if (delBtn) delBtn.classList.remove('hidden');
}

function handleStageCardClick(stageKey, stageId) {
  const stage = stagesList.find(s => String(s.id) === String(stageId));
  if (stageKey === 'INVENTORY') {
    showInventorySubunitsView();
  } else if (isTopLevelBuildStage(stage)) {
    showBuildSubassembliesView(stageKey);
  } else {
    showUnitCustomizationView(stageId, 'overview');
  }
}

function handleCancelUnitCustomization() {
  if (currentCustomizationContext === 'inventory') {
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

function toggleStageTypeUI(type) {
  const outputSection = document.getElementById('stage-output-section');
  if (outputSection) {
    if (type === 'subassembly') {
      outputSection.classList.add('ring-2', 'ring-purple-400/40');
    } else {
      outputSection.classList.remove('ring-2', 'ring-purple-400/40');
    }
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
  // 1. Parent stage dropdown
  const parentSelect = document.getElementById('stage-parent-input');
  if (parentSelect) {
    const parentStages = stagesList.filter(s => !s.is_subassembly && !s.parent_stage_key);
    parentSelect.innerHTML = `<option value="">(None / Root High-Level Stage)</option>` +
      parentStages.map(s => `<option value="${s.stage_key}">${s.name} (${s.stage_key})</option>`).join('');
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

  // 5. Component Properties checkboxes (from Component Properties Superset)
  const propsContainer = document.getElementById('stage-properties-container');
  if (propsContainer) {
    if (componentPropertiesList.length === 0) {
      propsContainer.innerHTML = `<p class="col-span-3 text-gray-400 italic text-[11px] py-2">No properties in superset yet.</p>`;
    } else {
      propsContainer.innerHTML = componentPropertiesList.map(p => `
        <label class="flex items-center space-x-2.5 p-2.5 rounded-xl border border-gray-200 bg-white hover:bg-slate-50 cursor-pointer text-xs transition-colors">
          <input type="checkbox" name="stage_property_checkbox" value="${p.property_key}" onchange="updateStagePropertiesBadge()" class="rounded text-indigo-600 focus:ring-indigo-500">
          <span class="truncate font-medium text-gray-800" title="${p.property_name} (${p.property_key})">
            ${p.property_name}
            <span class="text-[10px] text-gray-400 block font-mono font-normal">${p.property_key}</span>
          </span>
        </label>
      `).join('');
    }
  }
}

function updateStagePropertiesBadge() {
  const count = document.querySelectorAll('input[name="stage_property_checkbox"]:checked').length;
  const badge = document.getElementById('stage-properties-count-badge');
  if (badge) badge.innerText = `${count} Selected`;
}

function handleSelectInputCompFromBom(selectEl) {
  const compId = selectEl?.value;
  if (!compId) return;
  const comp = masterBomList.find(c => c.component_id === compId);
  const unitInput = document.getElementById('stage-new-input-unit');
  if (unitInput && comp && comp.unit) {
    unitInput.value = comp.unit;
  }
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

function addStageInputMaterial() {
  addSelectedStageInputMaterials();
}

function removeStageInputMaterial(index) {
  currentStageInputs.splice(index, 1);
  renderStageInputsList();
  renderInputMultiSelectDropdown();
}

function renderStageInputsList() {
  const container = document.getElementById('stage-inputs-container');
  const countBadge = document.getElementById('stage-inputs-count-badge');
  if (countBadge) countBadge.innerText = `${currentStageInputs.length} Material${currentStageInputs.length === 1 ? '' : 's'} Added`;
  if (!container) return;

  if (currentStageInputs.length === 0) {
    container.innerHTML = `<p class="text-gray-400 italic text-[11px] text-center py-4 bg-slate-50/50 rounded-lg border border-dashed border-gray-200" id="stage-inputs-empty-msg">No input materials added yet. Select components from the BoM superset above.</p>`;
    return;
  }

  container.innerHTML = currentStageInputs.map((item, idx) => `
    <div class="flex items-center justify-between p-2.5 rounded-xl bg-slate-50 border border-gray-200 text-xs shadow-2xs">
      <div class="flex items-center space-x-2">
        <span class="px-2 py-0.5 rounded font-mono font-bold bg-white text-indigo-900 border border-slate-200 text-[10px]">
          ${escapeHtml(item.component_id || item.item_code)}
        </span>
        <span class="font-bold text-gray-800">${escapeHtml(item.component_name || item.name || '')}</span>
        <span class="text-gray-500 font-mono text-[11px]">(Qty: <strong>${item.quantity}</strong> ${escapeHtml(item.unit || 'pcs')})</span>
      </div>
      <button type="button" onclick="removeStageInputMaterial(${idx})" class="text-rose-500 hover:text-rose-700 font-bold px-2 py-1 hover:bg-rose-50 rounded-lg transition-colors text-xs" title="Remove Input">
        ✕ Remove
      </button>
    </div>
  `).join('');
}

function handleSelectOutputFromBom(selectEl) {
  if (!selectEl || !selectEl.value) return;
  addStageOutputItem();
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

function addStageOutputItem() {
  addSelectedStageOutputItems();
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
  const unitCategory = document.getElementById('unit-category-input')?.value || 'UNIT';
  const isGroup = (unitCategory === 'GROUP' || unitCategory === 'PARENT');
  const seq = parseInt(document.getElementById('stage-sequence-input').value, 10) || 10;
  const parentKey = isGroup ? '' : (document.getElementById('stage-parent-input')?.value?.trim() || '');
  const desc = document.getElementById('stage-desc-input')?.value.trim() || '';
  const isTopBuild = origId ? isTopLevelBuildStage(stagesList.find(s => String(s.id) === String(origId))) : (stageKey === 'BUILD');

  if (!stageKey || !stageName) {
    showToast('Stage Code and Name are required', 'error');
    return;
  }

  const checkedProps = [];
  if (!isGroup) {
    document.querySelectorAll('input[name="stage_property_checkbox"]:checked').forEach(cb => {
      checkedProps.push(cb.value);
    });
  }

  // Strict validation: Group unit cannot define inputs, outputs, or property specs
  if (isGroup) {
    const hasProps = document.querySelectorAll('input[name="stage_property_checkbox"]:checked').length > 0;
    if (currentStageInputs.length > 0 || currentStageOutputs.length > 0 || hasProps) {
      showToast('Groups are purely containers of grouped units and cannot define inputs, outputs, or property tracking specifications.', 'error');
      return;
    }
  }

  const firstOutput = (!isGroup && currentStageOutputs.length > 0) ? currentStageOutputs[0] : null;
  const outputCompId = firstOutput ? firstOutput.item_code : (!isGroup ? (document.getElementById('stage-output-comp')?.value || '') : '');
  let outputCompName = firstOutput ? firstOutput.name : '';
  if (!outputCompName && outputCompId) {
    const comp = masterBomList.find(c => c.component_id === outputCompId);
    outputCompName = comp ? comp.component_name : outputCompId;
  }

  const widgetsConfig = isGroup ? {} : {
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
    }
  };

  const payload = {
    pu_id: currentPuId,
    stage_key: stageKey,
    name: stageName,
    sequence_num: seq,
    sequence: seq,
    description: desc,
    unit_category: isGroup ? 'GROUP' : 'UNIT',
    assembly_type: isGroup ? (isTopBuild ? 'BUILD_UNIT' : 'GROUP_CONTAINER') : (parentKey ? 'BUILD_SUBASSEMBLY' : 'STANDARD_STAGE'),
    is_subassembly: !isGroup && Boolean(parentKey),
    parent_stage_key: isGroup ? '' : parentKey,
    bom_inputs: isGroup ? [] : currentStageInputs,
    output_items: isGroup ? [] : currentStageOutputs,
    output_product_code: isGroup ? '' : outputCompId,
    output_product_name: isGroup ? '' : outputCompName,
    assigned_parameters: isGroup ? [] : checkedProps,
    enabled_widgets: widgetsConfig
  };

  try {
    if (origId) {
      await SettingsAPI.updateCustomizationStage(origId, payload);
      showToast(`Unit '${stageName}' updated successfully`, 'success');
    } else {
      await SettingsAPI.createCustomizationStage(payload, currentPuId);
      showToast(`Unit '${stageName}' created successfully`, 'success');
    }
    await loadCustomizationStages();
    handleCancelUnitCustomization();
  } catch (err) {
    console.error('Failed to save stage:', err);
    showToast(err.message, 'error');
  }
}



