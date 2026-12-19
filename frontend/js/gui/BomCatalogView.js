/**
 * BomCatalogView — Bill of Materials tab with live search, CSV import, Add/Edit/Delete modal,
 * and two color-coded expandable accordions: Traced (indigo/sky) and Untraced (amber/orange).
 */
import { GuiComponent } from './GuiComponent.js';
import { ModalDialog } from './ModalDialog.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { toast } from './ToastNotifier.js';

export class BomCatalogView extends GuiComponent {
  constructor(rootEl, { puId = '', puName = '', components = [], csvModal = null, onChanged = null } = {}) {
    super(rootEl);
    this.puId = puId;
    this.puName = puName;
    this.components = Array.isArray(components) ? components : [];
    this.csvModal = csvModal;
    this.onChanged = onChanged;
    this.searchTerm = '';
    this.expandedTraced = false;
    this.expandedUntraced = false;
    this.modal = new ModalDialog({ id: 'modal-bom-component', maxWidth: 'max-w-md' });
  }

  setData({ puId, puName, components }) {
    if (puId !== undefined) this.puId = puId;
    if (puName !== undefined) this.puName = puName;
    if (Array.isArray(components)) this.components = components;
    this.render();
  }

  _filter(list) {
    const q = this.searchTerm.trim().toLowerCase();
    if (!q) return list;
    return list.filter((c) => `${c.component_id} ${c.component_name} ${c.category || ''} ${c.description || ''}`.toLowerCase().includes(q));
  }

  _renderTableRows(items, isTraced) {
    if (items.length === 0) {
      return `<tr><td colspan="5" class="p-6 text-center text-xs text-gray-400 italic">No components in this group.</td></tr>`;
    }
    const pillClass = isTraced
      ? 'bg-indigo-50 text-indigo-800 border-indigo-200'
      : 'bg-amber-50 text-amber-900 border-amber-200';
    return items
      .map(
        (c) => `
        <tr class="hover:bg-slate-50/70">
          <td class="px-4 py-2.5"><span class="px-2 py-0.5 rounded border font-mono text-[11px] font-bold ${pillClass}">${this.escapeHtml(c.component_id)}</span></td>
          <td class="px-4 py-2.5 font-bold text-gray-900 text-xs">${this.escapeHtml(c.component_name)}</td>
          <td class="px-4 py-2.5"><span class="px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 text-[10px] font-semibold">${this.escapeHtml(c.category || 'Uncategorized')}</span></td>
          <td class="px-4 py-2.5 text-xs text-gray-500 max-w-xs truncate">${this.escapeHtml(c.description || '—')}</td>
          <td class="px-4 py-2.5 text-right whitespace-nowrap space-x-1">
            <button type="button" data-bom-edit="${this.escapeHtml(c.component_id)}" class="p-1.5 rounded hover:bg-indigo-50 text-indigo-700" title="Edit">✏️</button>
            <button type="button" data-bom-del="${this.escapeHtml(c.component_id)}" class="p-1.5 rounded hover:bg-rose-50 text-rose-600" title="Delete">🗑️</button>
          </td>
        </tr>`
      )
      .join('');
  }

  render() {
    if (!this.root) return;
    this.destroy();
    const filtered = this._filter(this.components);
    const traced = filtered.filter((c) => c.is_traceable !== false);
    const untraced = filtered.filter((c) => c.is_traceable === false);
    const searching = this.searchTerm.trim().length > 0;
    const showTraced = this.expandedTraced || (searching && traced.length > 0);
    const showUntraced = this.expandedUntraced || (searching && untraced.length > 0);

    this.root.innerHTML = `
      <div class="space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 class="text-base font-extrabold text-gray-900">${this.escapeHtml(this.puName || 'Line')} — Bill of Materials</h2>
            <p class="text-xs text-gray-500">Define traceable serialized components and non-traceable bulk consumables.</p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <input type="text" id="bom-search-input" value="${this.escapeHtml(this.searchTerm)}"
                   placeholder="Search BoM components..."
                   class="px-3 py-1.5 text-xs border border-gray-300 rounded-lg bg-white w-52">
            <button type="button" data-bom-csv class="px-3 py-1.5 border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-800 rounded-lg text-xs font-bold">📤 Upload CSV</button>
            <button type="button" data-bom-add class="px-3.5 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm">+ Define Component</button>
          </div>
        </div>

        <!-- Traced Accordion -->
        <div class="border border-indigo-200/90 rounded-2xl overflow-hidden bg-white shadow-sm">
          <button type="button" data-toggle-traced class="w-full px-5 py-3.5 bg-gradient-to-r from-indigo-50/90 to-sky-50/70 flex items-center justify-between text-left">
            <div class="flex items-center gap-2.5">
              <span class="text-xs font-bold text-indigo-700">${showTraced ? '▼' : '▶'}</span>
              <span class="text-sm font-extrabold text-indigo-950">🔒 Traced Components</span>
              <span class="px-2 py-0.5 rounded-full bg-white border border-indigo-200 text-[10px] font-mono font-bold text-indigo-700">${traced.length} items</span>
            </div>
            <span class="text-[10px] text-indigo-700/70 font-semibold">${showTraced ? 'Click to collapse' : 'Click to expand'}</span>
          </button>
          ${showTraced ? `
            <div class="overflow-x-auto border-t border-indigo-100">
              <table class="w-full text-left border-collapse">
                <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
                  <tr>
                    <th class="px-4 py-2.5">Component ID</th>
                    <th class="px-4 py-2.5">Component Name</th>
                    <th class="px-4 py-2.5">Category</th>
                    <th class="px-4 py-2.5">Description</th>
                    <th class="px-4 py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-gray-100">${this._renderTableRows(traced, true)}</tbody>
              </table>
            </div>` : ''}
        </div>

        <!-- Untraced Accordion -->
        <div class="border border-amber-200/90 rounded-2xl overflow-hidden bg-white shadow-sm">
          <button type="button" data-toggle-untraced class="w-full px-5 py-3.5 bg-gradient-to-r from-amber-50/90 to-orange-50/60 flex items-center justify-between text-left">
            <div class="flex items-center gap-2.5">
              <span class="text-xs font-bold text-amber-800">${showUntraced ? '▼' : '▶'}</span>
              <span class="text-sm font-extrabold text-amber-950">📦 Untraced Components</span>
              <span class="px-2 py-0.5 rounded-full bg-white border border-amber-200 text-[10px] font-mono font-bold text-amber-800">${untraced.length} items</span>
            </div>
            <span class="text-[10px] text-amber-800/70 font-semibold">${showUntraced ? 'Click to collapse' : 'Click to expand'}</span>
          </button>
          ${showUntraced ? `
            <div class="overflow-x-auto border-t border-amber-100">
              <table class="w-full text-left border-collapse">
                <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
                  <tr>
                    <th class="px-4 py-2.5">Component ID</th>
                    <th class="px-4 py-2.5">Component Name</th>
                    <th class="px-4 py-2.5">Category</th>
                    <th class="px-4 py-2.5">Description</th>
                    <th class="px-4 py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-gray-100">${this._renderTableRows(untraced, false)}</tbody>
              </table>
            </div>` : ''}
        </div>
      </div>`;

    this.on(this.root.querySelector('#bom-search-input'), 'input', (e) => {
      this.searchTerm = e.target.value;
      this.render();
      const inp = this.root.querySelector('#bom-search-input');
      if (inp) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
    });
    this.on(this.root.querySelector('[data-toggle-traced]'), 'click', () => {
      this.expandedTraced = !this.expandedTraced;
      this.render();
    });
    this.on(this.root.querySelector('[data-toggle-untraced]'), 'click', () => {
      this.expandedUntraced = !this.expandedUntraced;
      this.render();
    });
    this.on(this.root.querySelector('[data-bom-csv]'), 'click', () => {
      this.csvModal?.open({
        mode: 'bom',
        puId: this.puId,
        onSuccess: async () => {
          this.expandedTraced = true;
          this.expandedUntraced = true;
          if (typeof this.onChanged === 'function') await this.onChanged();
        },
      });
    });
    this.on(this.root.querySelector('[data-bom-add]'), 'click', () => this.openEditModal(null));
    this.root.querySelectorAll('[data-bom-edit]').forEach((b) => {
      this.on(b, 'click', () => {
        const comp = this.components.find((c) => c.component_id === b.dataset.bomEdit);
        if (comp) this.openEditModal(comp);
      });
    });
    this.root.querySelectorAll('[data-bom-del]').forEach((b) => {
      this.on(b, 'click', async () => {
        const cid = b.dataset.bomDel;
        if (!window.confirm(`Delete BoM component '${cid}'?`)) return;
        try {
          await defaultServerClient.delete(`/settings/bom-components/${encodeURIComponent(cid)}?pu_id=${encodeURIComponent(this.puId)}`);
          toast.show(`Deleted ${cid}`, 'success');
          if (typeof this.onChanged === 'function') await this.onChanged();
        } catch (err) {
          toast.show(err.message, 'error');
        }
      });
    });
  }

  openEditModal(comp) {
    const isNew = !comp;
    this.modal.open(
      isNew ? '+ Define BoM Component' : `✏️ Edit Component — ${comp.component_id}`,
      `
        <div id="bom-modal-err" class="hidden mb-3 p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-xs font-semibold text-rose-700"></div>
        <form id="bom-modal-form" class="space-y-3.5 text-xs">
          <div>
            <label class="block font-bold text-gray-700 mb-1">Component ID * <span class="text-[10px] font-normal text-gray-400">(max 32 chars)</span></label>
            <input type="text" id="bom-inp-id" required maxlength="32" value="${this.escapeHtml(comp?.component_id || '')}"
                   ${!isNew ? 'readonly' : ''} placeholder="e.g. OPT-LENS-01"
                   class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono uppercase ${!isNew ? 'bg-slate-100' : ''}">
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Component Name *</label>
            <input type="text" id="bom-inp-name" required maxlength="64" value="${this.escapeHtml(comp?.component_name || '')}"
                   class="w-full px-3 py-2 border border-gray-300 rounded-lg">
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Category</label>
            <input type="text" id="bom-inp-cat" maxlength="128" value="${this.escapeHtml(comp?.category || '')}"
                   placeholder="e.g. Optics, Fasteners, Electronics"
                   class="w-full px-3 py-2 border border-gray-300 rounded-lg">
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Traceability Classification *</label>
            <select id="bom-inp-trace" class="w-full px-3 py-2 border border-gray-300 rounded-lg bg-white">
              <option value="true" ${comp?.is_traceable !== false ? 'selected' : ''}>Traceable Item (Serialized — Full Stage Parameters)</option>
              <option value="false" ${comp?.is_traceable === false ? 'selected' : ''}>Non-Traceable Item (Batch Number, PO Number &amp; Quantity Only)</option>
            </select>
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Description</label>
            <textarea id="bom-inp-desc" rows="2" class="w-full px-3 py-2 border border-gray-300 rounded-lg">${this.escapeHtml(comp?.description || '')}</textarea>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" id="bom-btn-save" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold">
              ${isNew ? 'Create Component' : 'Save Changes'}
            </button>
          </div>
        </form>`
    );

    const body = this.modal.body;
    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    const idInp = document.getElementById('bom-inp-id');
    if (isNew) idInp?.addEventListener('input', () => { idInp.value = idInp.value.toUpperCase(); });
    document.getElementById('bom-modal-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const errEl = document.getElementById('bom-modal-err');
      errEl.classList.add('hidden');
      const payload = {
        pu_id: this.puId,
        component_id: idInp.value.trim().toUpperCase(),
        component_name: document.getElementById('bom-inp-name').value.trim(),
        category: document.getElementById('bom-inp-cat').value.trim(),
        is_traceable: document.getElementById('bom-inp-trace').value === 'true',
        description: document.getElementById('bom-inp-desc').value.trim(),
      };
      try {
        if (isNew) {
          await defaultServerClient.post(`/settings/bom-components?pu_id=${encodeURIComponent(this.puId)}`, payload);
        } else {
          await defaultServerClient.put(`/settings/bom-components/${encodeURIComponent(comp.component_id)}?pu_id=${encodeURIComponent(this.puId)}`, payload);
        }
        toast.show(isNew ? `Created ${payload.component_id}` : `Updated ${payload.component_id}`, 'success');
        this.modal.close();
        if (typeof this.onChanged === 'function') await this.onChanged();
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      }
    });
  }
}
