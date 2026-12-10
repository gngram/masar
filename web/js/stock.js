/**
 * Masar Cleanroom Inventory Stock Controller (Read-Only Status Review)
 * Displays PU-scoped components categorized into Procured, Good (Tested OK), and Faulty.
 */

const InventoryPage = {
  items: [],
  selectedPuId: null,
  expandedCategories: {
    procured: true,
    good: true,
    faulty: true
  },

  init: async function() {
    await MasarLayout.resolvePuContext({
      onSelect: (pu) => {
        this.selectedPuId = pu.id;
        this.loadAllStock(pu.id);
      }
    });
  },

  loadAllStock: async function(puIdOverride) {
    const puId = puIdOverride || this.selectedPuId;
    if (!puId) return;

    try {
      const res = await StockAPI.listItems(null, puId);
      const rawItems = res.data || [];
      this.items = rawItems;

      this.renderCategories();
    } catch (err) {
      console.error('Failed to load inventory stock:', err);
      showToast('Failed to load cleanroom inventory: ' + err.message, 'error');
    }
  },

  renderCategories: function() {
    const procured = [];
    const good = [];
    const faulty = [];

    this.items.forEach(item => {
      const cat = (item.category || '').toUpperCase().trim();
      if (cat === 'GOOD' || cat.includes('TESTED OK')) {
        good.push(item);
      } else if (cat === 'FAULTY' || cat === 'QUARANTINE') {
        faulty.push(item);
      } else {
        procured.push(item);
      }
    });

    const elProcCount = document.getElementById('stat-procured-count');
    const elGoodCount = document.getElementById('stat-good-count');
    const elFaultyCount = document.getElementById('stat-faulty-count');

    if (elProcCount) elProcCount.textContent = procured.length;
    if (elGoodCount) elGoodCount.textContent = good.length;
    if (elFaultyCount) elFaultyCount.textContent = faulty.length;

    const bProc = document.getElementById('badge-procured-count');
    const bGood = document.getElementById('badge-good-count');
    const bFaulty = document.getElementById('badge-faulty-count');

    if (bProc) bProc.textContent = `${procured.length} ${procured.length === 1 ? 'Item' : 'Items'}`;
    if (bGood) bGood.textContent = `${good.length} ${good.length === 1 ? 'Item' : 'Items'}`;
    if (bFaulty) bFaulty.textContent = `${faulty.length} ${faulty.length === 1 ? 'Item' : 'Items'}`;

    this.renderCategoryTable('table-procured-body', procured);
    this.renderCategoryTable('table-good-body', good);
    this.renderCategoryTable('table-faulty-body', faulty);
  },

  renderCategoryTable: function(tbodyId, items) {
    const tbody = document.getElementById(tbodyId);
    if (!tbody) return;

    if (!items || items.length === 0) {
      tbody.innerHTML = `<tr><td colspan="6" class="py-6 text-center text-gray-400">No components recorded in this category for the selected Production Unit.</td></tr>`;
      return;
    }

    tbody.innerHTML = items.map(item => {
      const serials = (item.serial_numbers && item.serial_numbers.length > 0)
        ? item.serial_numbers.join(', ')
        : (item.serial_number || '--');

      const isAvailable = item.status === 'AVAILABLE' || item.status === 'TESTED_OK' || item.status === 'GOOD';
      const statusBadge = isAvailable
        ? `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">GOOD</span>`
        : `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800 border border-amber-200">${item.status || 'LOW_STOCK'}</span>`;

      return `
        <tr class="hover:bg-slate-50 transition-colors border-b border-gray-100" data-item-id="${item.id}">
          <td class="py-2.5 px-3 font-mono font-bold text-gray-900">${item.item_code}</td>
          <td class="py-2.5 px-3 font-medium text-gray-900">${item.name}</td>
          <td class="py-2.5 px-3 font-mono text-indigo-700 font-bold">${serials}</td>
          <td class="py-2.5 px-3 text-gray-600 font-mono text-[11px]">${item.storage_location || '--'}</td>
          <td class="py-2.5 px-3 font-mono text-gray-700">${item.batch_lot_number || '--'}</td>
          <td class="py-2.5 px-3">${statusBadge}</td>
        </tr>
      `;
    }).join('');
  },

  toggleCategory: function(catName) {
    const container = document.getElementById(`container-${catName}`);
    const caret = document.getElementById(`caret-${catName}`);
    if (!container) return;

    this.expandedCategories[catName] = !this.expandedCategories[catName];
    if (this.expandedCategories[catName]) {
      container.classList.remove('hidden');
      if (caret) caret.textContent = '▼';
    } else {
      container.classList.add('hidden');
      if (caret) caret.textContent = '▶';
    }
  }
};

document.addEventListener('DOMContentLoaded', () => {
  InventoryPage.init();
});
