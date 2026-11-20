/**
 * Masar Customization Controller
 * Manages Master BoM Components, Component Properties Superset,
 * and Stage & Sub-Assembly Customization.
 */

async function loadSettings() {
  const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
  if (!isServerAdmin) {
    if (typeof showToast === 'function') {
      showToast('Access denied: Masar Customization is restricted to Server Administrators.', 'error');
    }
    window.location.href = 'index.html';
    return;
  }

  try {
    await Promise.all([
      loadMasterBomComponents(),
      loadComponentProperties()
    ]);
  } catch (err) {
    console.error('Failed to load settings:', err);
    showToast('Failed to load settings: ' + err.message, 'error');
  }
}

document.addEventListener('DOMContentLoaded', () => {
  loadSettings();
});

/* ==========================================================================
   Master BoM Components Controller
   ========================================================================== */
let masterBomList = [];

async function loadMasterBomComponents(search = '') {
  const tbody = document.getElementById('master-bom-table-body');
  if (!tbody) return;

  try {
    const res = await SettingsAPI.listMasterBomComponents(search);
    if (!res.success) throw new Error(res.error || 'Failed to fetch components');
    masterBomList = res.data || [];
    renderMasterBomTable();
  } catch (err) {
    console.error('Failed to load master BoM:', err);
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
      });
      showToast(`Component '${cid}' updated successfully`, 'success');
    } else {
      await SettingsAPI.createMasterBomComponent({
        component_id: cid,
        component_name: cname,
        description: desc
      });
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
let currentView = 'overview'; // 'overview', 'inventory', 'build', 'customize'
let currentCustomizationContext = 'overview'; // 'overview', 'inventory', or 'build'
let currentEditingStageId = null;

const STAGE_ICONS = {
  INVENTORY: '📦',
  RECEIVE: '📥',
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
    const res = await SettingsAPI.listCustomizationStages();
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
  const invSubCount = stagesList.filter(s => s.parent_stage_key === 'INVENTORY' || (s.is_subassembly && ['RECEIVE', 'INSPECT', 'STORE', 'STORE_KIT'].includes(s.stage_key))).length;
  const buildSubCount = stagesList.filter(s => s.parent_stage_key === 'BUILD' || (s.is_subassembly && s.parent_stage_key !== 'INVENTORY')).length;

  grid.innerHTML = highLevel.map(st => {
    const isInventory = st.stage_key === 'INVENTORY';
    const isBuild = st.stage_key === 'BUILD' || st.stage_key === 'ASSEMBLY';
    const icon = STAGE_ICONS[st.stage_key] || (isBuild ? '⚙️' : (isInventory ? '📦' : '🏭'));
    const inputsCount = (st.bom_inputs || []).length;
    const propsCount = (st.assigned_parameters || []).length;

    return `
      <div onclick="handleStageCardClick('${st.stage_key}', '${st.id}')"
           class="group bg-white border border-gray-200 hover:border-indigo-500 hover:shadow-lg rounded-2xl p-5 transition-all duration-200 cursor-pointer flex flex-col justify-between relative overflow-hidden card-hover-effect">
        
        <!-- Top Row: Sequence Badge & Stage Key -->
        <div>
          <div class="flex items-center justify-between mb-3 text-xs">
            <span class="px-2.5 py-0.5 rounded-full font-bold text-[10px] bg-slate-100 text-slate-700 border border-slate-200 font-mono">
              Step ${st.sequence_num || 1}
            </span>
            <span class="font-mono text-[10px] font-bold text-gray-400 uppercase tracking-wider">
              ${st.stage_key}
            </span>
          </div>

          <!-- Icon & Name -->
          <div class="space-y-1.5 mb-3">
            <div class="flex items-center space-x-2.5">
              <span class="text-2xl">${icon}</span>
              <h4 class="text-base font-extrabold text-gray-900 group-hover:text-indigo-600 transition-colors">
                ${st.name}
              </h4>
            </div>
            <p class="text-xs text-gray-500 line-clamp-2 leading-relaxed">
              ${st.description || 'Configurable pipeline stage unit'}
            </p>
          </div>
        </div>

        <!-- Middle Content / Badges -->
        <div>
          ${isInventory ? `
            <div class="mb-4 p-3 bg-gradient-to-r from-blue-50 to-indigo-50 border border-blue-200/80 rounded-xl">
              <div class="flex items-center space-x-1.5 text-blue-900 font-bold text-xs">
                <span>📦</span><span>Two-Level Inventory Unit</span>
              </div>
              <p class="text-[11px] text-blue-700 mt-1 font-medium">
                Contains <strong>${invSubCount || 3}</strong> sub-units: Receive, Inspect, Store
              </p>
            </div>
          ` : (isBuild ? `
            <div class="mb-4 p-3 bg-gradient-to-r from-purple-50 to-indigo-50 border border-purple-200/80 rounded-xl">
              <div class="flex items-center space-x-1.5 text-purple-900 font-bold text-xs">
                <span>⚙️</span><span>Two-Level Build Unit</span>
              </div>
              <p class="text-[11px] text-purple-700 mt-1 font-medium">
                Contains <strong>${buildSubCount}</strong> sub-assemblies &amp; assemblies
              </p>
            </div>
          ` : `
            <div class="mb-4 grid grid-cols-2 gap-2 text-[11px]">
              <div class="p-2 bg-slate-50 border border-slate-100 rounded-lg">
                <span class="text-gray-400 block text-[9px] uppercase font-bold">Input BoM</span>
                <span class="font-bold text-gray-800">${inputsCount} item${inputsCount === 1 ? '' : 's'}</span>
              </div>
              <div class="p-2 bg-slate-50 border border-slate-100 rounded-lg">
                <span class="text-gray-400 block text-[9px] uppercase font-bold">Properties</span>
                <span class="font-bold text-gray-800">${propsCount} tracked</span>
              </div>
            </div>
          `)}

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
              <span class="font-bold text-purple-700 flex items-center space-x-1 group-hover:translate-x-1 transition-transform">
                <span>Explore Sub-Assemblies</span><span>→</span>
              </span>
              <span class="text-[10px] text-purple-600 font-mono font-semibold px-2 py-0.5 rounded bg-purple-100/60">
                Level 1
              </span>
            ` : `
              <span class="font-bold text-gray-700 group-hover:text-indigo-600 flex items-center space-x-1 group-hover:translate-x-1 transition-transform">
                <span>Customize Unit</span><span>→</span>
              </span>
              <span class="text-[10px] text-gray-400 font-mono">
                Direct
              </span>
            `)}
          </div>
        </div>

      </div>
    `;
  }).join('');
}

/* --- View 2: Inventory Sub-Units (Receive, Inspect, Store) (3 Columns) --- */
function renderInventorySubunits() {
  const grid = document.getElementById('inventory-subunits-grid');
  if (!grid) return;

  const subunits = stagesList.filter(s => s.parent_stage_key === 'INVENTORY' || (s.is_subassembly && ['RECEIVE', 'INSPECT', 'STORE', 'STORE_KIT'].includes(s.stage_key)));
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
    const isInspect = s.stage_key === 'INSPECT';
    const isStore = s.stage_key === 'STORE' || s.stage_key === 'STORE_KIT';
    const icon = STAGE_ICONS[s.stage_key] || '📦';
    const inputsCount = (s.bom_inputs || []).length;
    const propsCount = (s.assigned_parameters || []).length;

    let subLabel = 'Inventory Sub-Unit';
    if (isReceive) subLabel = '1.1 Intake / Receive';
    else if (isInspect) subLabel = '1.2 Quality Inspect';
    else if (isStore) subLabel = '1.3 Conforming Store';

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
                <span>📥</span><span>Input BoM Intake (No Output Product)</span>
              </span>
              <span class="text-[10px] text-gray-500">Flows directly to Inspect for QA</span>
            ` : (isInspect ? `
              <span class="text-amber-800 font-bold block text-[10px] flex items-center space-x-1">
                <span>🔍</span><span>Inspection & Serialization Gate</span>
              </span>
              <span class="text-[10px] text-gray-500">Routes OK items to Store; Faulty to Quarantine</span>
            ` : `
              <span class="text-emerald-800 font-bold block text-[10px] flex items-center space-x-1">
                <span>🏬</span><span>Conforming Cleanroom Stock</span>
              </span>
              <span class="text-[10px] text-gray-500">Available for Build sub-assembly kits</span>
            `)}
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
function renderBuildSubassemblies() {
  const grid = document.getElementById('build-subassemblies-grid');
  if (!grid) return;

  // Filter sub-assemblies and assemblies under BUILD
  const subassemblies = stagesList.filter(s => s.parent_stage_key === 'BUILD' || (s.is_subassembly && s.parent_stage_key !== 'INVENTORY' && !['RECEIVE', 'INSPECT', 'STORE', 'STORE_KIT'].includes(s.stage_key)));
  subassemblies.sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));

  if (subassemblies.length === 0) {
    grid.innerHTML = `
      <div class="col-span-3 py-10 text-center text-gray-400 bg-white rounded-2xl border border-dashed border-gray-200">
        <span class="text-3xl block mb-2">⚙️</span>
        <p class="font-bold text-gray-700 text-sm">No sub-assemblies or assemblies defined under Build yet.</p>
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

function showBuildSubassembliesView() {
  currentView = 'build';
  const vOverview = document.getElementById('stages-view-overview');
  const vInv = document.getElementById('stages-view-inventory');
  const vBuild = document.getElementById('stages-view-build');
  const vCustomize = document.getElementById('stages-view-customize');

  if (vOverview) vOverview.classList.add('hidden');
  if (vInv) vInv.classList.add('hidden');
  if (vBuild) vBuild.classList.remove('hidden');
  if (vCustomize) vCustomize.classList.add('hidden');

  renderBuildSubassemblies();
}

async function showUnitCustomizationView(stageId, returnContext = 'overview') {
  currentView = 'customize';
  currentCustomizationContext = returnContext;
  currentEditingStageId = stageId;

  // Ensure supersets are populated
  if (masterBomList.length === 0) await loadMasterBomComponents();
  if (componentPropertiesList.length === 0) await loadComponentProperties();

  const stage = stagesList.find(s => String(s.id) === String(stageId));
  if (!stage) {
    showToast('Stage unit not found', 'error');
    showStagesOverviewView();
    return;
  }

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
    if (returnContext === 'inventory') {
      bContainer.innerHTML = `
        <button type="button" onclick="showInventorySubunitsView()" class="hover:text-blue-600 font-bold flex items-center space-x-1 text-blue-700">
          <span>←</span><span>Inventory Sub-Units (Receive, Inspect, Store)</span>
        </button>
        <span>/</span>
        <span class="font-bold text-gray-800 uppercase tracking-wider text-[11px]">${stage.name}</span>
      `;
    } else if (returnContext === 'build') {
      bContainer.innerHTML = `
        <button type="button" onclick="showBuildSubassembliesView()" class="hover:text-indigo-600 font-bold flex items-center space-x-1 text-purple-700">
          <span>←</span><span>Build Sub-Assemblies &amp; Assemblies</span>
        </button>
        <span>/</span>
        <span class="font-bold text-gray-800 uppercase tracking-wider text-[11px]">${stage.name}</span>
      `;
    } else {
      bContainer.innerHTML = `
        <button type="button" onclick="showStagesOverviewView()" class="hover:text-indigo-600 font-bold flex items-center space-x-1 text-indigo-600">
          <span>←</span><span>High-Level Stages</span>
        </button>
        <span>/</span>
        <span class="font-bold text-gray-800 uppercase tracking-wider text-[11px]">${stage.name}</span>
      `;
    }
  }

  populateUnitForm(stage);
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

async function openAddStagePage(type = 'pipeline') {
  currentView = 'customize';
  currentCustomizationContext = (type === 'inventory_subunit' ? 'inventory' : (type === 'subassembly' ? 'build' : 'overview'));
  currentEditingStageId = null;

  if (masterBomList.length === 0) await loadMasterBomComponents();
  if (componentPropertiesList.length === 0) await loadComponentProperties();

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

  // Header
  const isInvSub = type === 'inventory_subunit';
  const isSub = type === 'subassembly' || isInvSub;
  document.getElementById('unit-form-icon').innerText = isInvSub ? '📦' : (type === 'subassembly' ? '🧩' : '🏭');
  document.getElementById('unit-form-title').innerText = isInvSub ? 'Define New Inventory Sub-Unit' : (type === 'subassembly' ? 'Define New Sub-Assembly Unit' : 'Define New High-Level Pipeline Stage');
  document.getElementById('unit-form-badge').innerHTML = `
    <span class="px-2.5 py-0.5 rounded font-bold text-xs ${isInvSub ? 'bg-blue-100 text-blue-800 border border-blue-200' : (type === 'subassembly' ? 'bg-purple-100 text-purple-800 border border-purple-200' : 'bg-slate-100 text-slate-800 border border-slate-200')}">
      ${isInvSub ? 'Inventory Sub-Unit' : (type === 'subassembly' ? 'Sub-Assembly Unit' : 'High-Level Pipeline Stage')}
    </span>
  `;

  // Form Reset
  document.getElementById('stage-orig-id').value = '';
  const keyInput = document.getElementById('stage-key-input');
  keyInput.value = '';
  keyInput.readOnly = false;
  document.getElementById('stage-name-input').value = '';
  document.getElementById('stage-type-input').value = isSub ? 'subassembly' : 'pipeline';
  document.getElementById('stage-sequence-input').value = (stagesList.length + 1) * 10;
  document.getElementById('stage-desc-input').value = '';

  populateStageModalDropdowns();

  if (document.getElementById('stage-parent-input')) {
    document.getElementById('stage-parent-input').value = isInvSub ? 'INVENTORY' : (type === 'subassembly' ? 'BUILD' : '');
  }
  if (document.getElementById('stage-output-comp')) {
    document.getElementById('stage-output-comp').value = '';
  }

  currentStageInputs = [];
  renderStageInputsList();

  // Reset checkboxes
  document.querySelectorAll('input[name="stage_property_checkbox"]').forEach(cb => { cb.checked = false; });
  updateStagePropertiesBadge();

  // Hide Delete button on new
  const delBtn = document.getElementById('btn-delete-stage-unit');
  if (delBtn) delBtn.classList.add('hidden');

  toggleStageTypeUI(isSub ? 'subassembly' : 'pipeline');
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function populateUnitForm(stage) {
  const isInvSub = stage.parent_stage_key === 'INVENTORY' || ['RECEIVE', 'INSPECT', 'STORE', 'STORE_KIT'].includes(stage.stage_key);
  const icon = isInvSub ? (STAGE_ICONS[stage.stage_key] || '📦') : (stage.is_subassembly ? '🧩' : (STAGE_ICONS[stage.stage_key] || '🏭'));

  document.getElementById('unit-form-icon').innerText = icon;
  document.getElementById('unit-form-title').innerText = `Customize Unit: ${stage.name}`;
  document.getElementById('unit-form-badge').innerHTML = `
    <span class="px-2.5 py-0.5 rounded font-bold text-xs ${isInvSub ? 'bg-blue-100 text-blue-800 border border-blue-200' : (stage.is_subassembly ? 'bg-purple-100 text-purple-800 border border-purple-200' : 'bg-slate-100 text-slate-800 border border-slate-200')}">
      ${isInvSub ? 'Inventory Sub-Unit' : (stage.is_subassembly ? 'Sub-Assembly Unit' : 'High-Level Stage')}
    </span>
  `;

  document.getElementById('stage-orig-id').value = stage.id;
  const keyInput = document.getElementById('stage-key-input');
  keyInput.value = stage.stage_key;
  keyInput.readOnly = false;
  document.getElementById('stage-name-input').value = stage.name;
  document.getElementById('stage-type-input').value = stage.is_subassembly ? 'subassembly' : 'pipeline';
  document.getElementById('stage-sequence-input').value = stage.sequence_num || 10;
  document.getElementById('stage-desc-input').value = stage.description || '';

  populateStageModalDropdowns();

  if (document.getElementById('stage-parent-input')) {
    document.getElementById('stage-parent-input').value = stage.parent_stage_key || '';
  }
  if (document.getElementById('stage-output-comp')) {
    document.getElementById('stage-output-comp').value = stage.output_product_code || '';
  }

  // Handle Receive unit special notice (no output product)
  const isReceive = stage.stage_key === 'RECEIVE';
  const rcvNotice = document.getElementById('receive-no-output-notice');
  const outputSection = document.getElementById('stage-output-section');
  if (rcvNotice) {
    if (isReceive) rcvNotice.classList.remove('hidden');
    else rcvNotice.classList.add('hidden');
  }
  if (outputSection) {
    if (isReceive) outputSection.classList.add('hidden');
    else outputSection.classList.remove('hidden');
  }

  currentStageInputs = Array.isArray(stage.bom_inputs) ? JSON.parse(JSON.stringify(stage.bom_inputs)) : [];
  renderStageInputsList();

  const assigned = Array.isArray(stage.assigned_parameters) ? stage.assigned_parameters : [];
  document.querySelectorAll('input[name="stage_property_checkbox"]').forEach(cb => {
    cb.checked = assigned.includes(cb.value);
  });
  updateStagePropertiesBadge();

  // Show Delete button on existing
  const delBtn = document.getElementById('btn-delete-stage-unit');
  if (delBtn) delBtn.classList.remove('hidden');

  toggleStageTypeUI(stage.is_subassembly ? 'subassembly' : 'pipeline');
}

function handleStageCardClick(stageKey, stageId) {
  if (stageKey === 'INVENTORY') {
    showInventorySubunitsView();
  } else if (stageKey === 'BUILD' || stageKey === 'ASSEMBLY') {
    showBuildSubassembliesView();
  } else {
    showUnitCustomizationView(stageId, 'overview');
  }
}

function handleCancelUnitCustomization() {
  if (currentCustomizationContext === 'inventory') {
    showInventorySubunitsView();
  } else if (currentCustomizationContext === 'build') {
    showBuildSubassembliesView();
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
      masterBomList.map(c => `<option value="${c.component_id}">${c.component_id} - ${c.component_name}</option>`).join('');
  }

  // 3. Output Product dropdown (from Master BoM Superset)
  const outputCompSelect = document.getElementById('stage-output-comp');
  if (outputCompSelect) {
    outputCompSelect.innerHTML = `<option value="">-- (None / Not an output-producing stage) --</option>` +
      masterBomList.map(c => `<option value="${c.component_id}">${c.component_id} - ${c.component_name}</option>`).join('');
  }

  // 4. Component Properties checkboxes (from Component Properties Superset)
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

function addStageInputMaterial() {
  const select = document.getElementById('stage-new-input-comp');
  const qtyInput = document.getElementById('stage-new-input-qty');
  const unitInput = document.getElementById('stage-new-input-unit');

  const compId = select?.value;
  const qty = parseFloat(qtyInput?.value) || 1;
  const unit = unitInput?.value?.trim() || 'pcs';

  if (!compId) {
    showToast('Please select a component from the BoM superset', 'error');
    return;
  }

  const comp = masterBomList.find(c => c.component_id === compId);
  const compName = comp ? comp.component_name : compId;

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
      unit: unit
    });
  }

  select.value = '';
  qtyInput.value = '1';
  unitInput.value = 'pcs';
  renderStageInputsList();
}

function removeStageInputMaterial(index) {
  currentStageInputs.splice(index, 1);
  renderStageInputsList();
}

function renderStageInputsList() {
  const container = document.getElementById('stage-inputs-container');
  const countBadge = document.getElementById('stage-inputs-count-badge');
  if (countBadge) countBadge.innerText = `${currentStageInputs.length} Material${currentStageInputs.length === 1 ? '' : 's'} Added`;
  if (!container) return;

  if (currentStageInputs.length === 0) {
    container.innerHTML = `<p class="text-gray-400 italic text-[11px] text-center py-4 bg-slate-50/50 rounded-lg border border-dashed border-gray-200" id="stage-inputs-empty-msg">No input materials added yet. Select a component from the BoM superset above.</p>`;
    return;
  }

  container.innerHTML = currentStageInputs.map((item, idx) => `
    <div class="flex items-center justify-between p-2.5 rounded-xl bg-slate-50 border border-gray-200 text-xs shadow-2xs">
      <div class="flex items-center space-x-2">
        <span class="px-2 py-0.5 rounded font-mono font-bold bg-white text-indigo-900 border border-slate-200 text-[10px]">
          ${item.component_id || item.item_code}
        </span>
        <span class="font-bold text-gray-800">${item.component_name || item.name || ''}</span>
        <span class="text-gray-500 font-mono text-[11px]">(Qty: <strong>${item.quantity}</strong> ${item.unit || 'pcs'})</span>
      </div>
      <button type="button" onclick="removeStageInputMaterial(${idx})" class="text-rose-500 hover:text-rose-700 font-bold px-2 py-1 hover:bg-rose-50 rounded-lg transition-colors text-xs" title="Remove Input">
        ✕ Remove
      </button>
    </div>
  `).join('');
}

async function saveStageCustomization(event) {
  event.preventDefault();
  const origId = document.getElementById('stage-orig-id').value;
  const stageKey = document.getElementById('stage-key-input').value.trim().toUpperCase();
  const stageName = document.getElementById('stage-name-input').value.trim();
  const stageType = document.getElementById('stage-type-input').value;
  const seq = parseInt(document.getElementById('stage-sequence-input').value, 10) || 10;
  const parentKey = document.getElementById('stage-parent-input')?.value || (stageType === 'subassembly' ? 'BUILD' : '');
  const desc = document.getElementById('stage-desc-input')?.value.trim() || '';
  const isSubassembly = stageType === 'subassembly';

  const outputCompId = document.getElementById('stage-output-comp')?.value || '';
  let outputCompName = '';
  if (outputCompId) {
    const comp = masterBomList.find(c => c.component_id === outputCompId);
    outputCompName = comp ? comp.component_name : outputCompId;
  }

  const checkedProps = [];
  document.querySelectorAll('input[name="stage_property_checkbox"]:checked').forEach(cb => {
    checkedProps.push(cb.value);
  });

  if (!stageKey || !stageName) {
    showToast('Stage Code and Name are required', 'error');
    return;
  }

  const payload = {
    stage_key: stageKey,
    name: stageName,
    sequence_num: seq,
    sequence: seq,
    description: desc,
    is_subassembly: isSubassembly,
    parent_stage_key: parentKey,
    bom_inputs: currentStageInputs,
    output_product_code: outputCompId,
    output_product_name: outputCompName,
    assigned_parameters: checkedProps
  };

  try {
    if (origId) {
      await SettingsAPI.updateCustomizationStage(origId, payload);
      showToast(`Unit '${stageName}' updated successfully`, 'success');
    } else {
      await SettingsAPI.createCustomizationStage(payload);
      showToast(`Unit '${stageName}' created successfully`, 'success');
    }
    await loadCustomizationStages();
    handleCancelUnitCustomization();
  } catch (err) {
    console.error('Failed to save stage:', err);
    showToast(err.message, 'error');
  }
}



