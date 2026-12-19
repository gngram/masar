/**
 * MultiSelectDropdown — reusable searchable checkbox popover dropdown.
 * Used for Yielded Output Products selection in WorkUnitEditorView.
 */
import { GuiComponent } from './GuiComponent.js';

export class MultiSelectDropdown extends GuiComponent {
  constructor(rootEl, { items = [], existingCodes = [], placeholder = 'Select outputs...', onAddSelected = null } = {}) {
    super(rootEl);
    this.items = Array.isArray(items) ? items : [];
    this.existingCodes = new Set((existingCodes || []).map((c) => String(c).toUpperCase()));
    this.selectedCodes = new Set();
    this.searchTerm = '';
    this.isOpen = false;
    this.placeholder = placeholder;
    this.onAddSelected = onAddSelected;
    this._onDocClick = (e) => {
      if (this.isOpen && this.root && !this.root.contains(e.target)) {
        this.isOpen = false;
        this.render();
      }
    };
    this._onEsc = (e) => {
      if (e.key === 'Escape' && this.isOpen) {
        this.isOpen = false;
        this.render();
      }
    };
  }

  setItems(items, existingCodes = []) {
    this.items = Array.isArray(items) ? items : [];
    this.existingCodes = new Set((existingCodes || []).map((c) => String(c).toUpperCase()));
    this.render();
  }

  destroy() {
    document.removeEventListener('click', this._onDocClick);
    document.removeEventListener('keydown', this._onEsc);
    super.destroy();
  }

  _filteredItems() {
    const q = this.searchTerm.trim().toLowerCase();
    if (!q) return this.items;
    return this.items.filter((it) => {
      const hay = `${it.component_id || it.item_code || ''} ${it.component_name || it.name || ''} ${it.description || ''}`.toLowerCase();
      return hay.includes(q);
    });
  }

  _commitSelected() {
    if (this.selectedCodes.size === 0) return;
    const chosen = this.items.filter((it) =>
      this.selectedCodes.has(String(it.component_id || it.item_code || '').toUpperCase())
    );
    this.selectedCodes.clear();
    this.isOpen = false;
    this.searchTerm = '';
    if (typeof this.onAddSelected === 'function') this.onAddSelected(chosen);
    this.render();
  }

  render() {
    if (!this.root) return;
    this.destroy();
    const filtered = this._filteredItems();
    const selCount = this.selectedCodes.size;
    let triggerText = this.placeholder;
    if (selCount === 1) {
      const code = Array.from(this.selectedCodes)[0];
      const match = this.items.find((i) => String(i.component_id || i.item_code || '').toUpperCase() === code);
      triggerText = `1 Selected: ${match?.component_name || match?.name || code} (${code})`;
    } else if (selCount > 1) {
      triggerText = `${selCount} Outputs Selected (${Array.from(this.selectedCodes).slice(0, 2).join(', ')}${selCount > 2 ? ', …' : ''})`;
    }

    this.root.innerHTML = `
      <div class="flex flex-wrap items-center gap-2 relative">
        <div class="relative flex-1 min-w-[220px]">
          <button type="button" data-ms-trigger class="w-full px-3 py-2 rounded-lg bg-white border border-purple-300 text-left text-xs flex items-center justify-between gap-2 hover:border-purple-400">
            <span class="truncate ${selCount > 0 ? 'text-purple-900 font-bold' : 'text-gray-500'}">${this.escapeHtml(triggerText)}</span>
            <span class="text-purple-500 shrink-0">${this.isOpen ? '▴' : '▾'}</span>
          </button>
          ${this.isOpen ? `
            <div class="absolute left-0 right-0 mt-1.5 z-50 bg-white border border-purple-200 rounded-xl shadow-2xl overflow-hidden">
              <div class="p-2.5 bg-purple-50/70 border-b border-purple-100 space-y-2">
                <div class="relative">
                  <input type="text" data-ms-search value="${this.escapeHtml(this.searchTerm)}"
                         placeholder="Search BoM components by code or name..."
                         class="w-full px-3 py-1.5 pr-7 text-xs bg-white border border-purple-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-purple-400">
                  ${this.searchTerm ? `<button type="button" data-ms-clear-search class="absolute right-2 top-1.5 text-gray-400 hover:text-gray-700 text-xs font-bold">✕</button>` : ''}
                </div>
                <div class="flex items-center justify-between text-[10px]">
                  <div class="space-x-2">
                    <button type="button" data-ms-all class="font-bold text-purple-700 hover:underline">Select All Filtered</button>
                    <span class="text-gray-300">•</span>
                    <button type="button" data-ms-none class="font-bold text-gray-600 hover:underline">Deselect All</button>
                  </div>
                  <span class="font-mono text-purple-800">${selCount} selected (${filtered.length} visible)</span>
                </div>
              </div>
              <div class="max-h-56 overflow-y-auto divide-y divide-gray-100 p-1">
                ${filtered.length === 0
                  ? `<div class="p-4 text-center text-xs text-gray-400 italic">No matching BoM components.</div>`
                  : filtered.map((it) => {
                      const code = String(it.component_id || it.item_code || '');
                      const codeU = code.toUpperCase();
                      const name = it.component_name || it.name || code;
                      const already = this.existingCodes.has(codeU);
                      const checked = this.selectedCodes.has(codeU);
                      return `
                        <label class="flex items-start gap-2 px-2.5 py-2 rounded-lg hover:bg-purple-50/70 cursor-pointer text-xs">
                          <input type="checkbox" data-ms-check="${this.escapeHtml(codeU)}" ${checked ? 'checked' : ''} class="mt-0.5 rounded text-purple-600">
                          <div class="min-w-0 flex-1">
                            <div class="flex items-center gap-1.5 flex-wrap">
                              <span class="font-mono text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-700">${this.escapeHtml(code)}</span>
                              <span class="font-bold text-gray-900 truncate">${this.escapeHtml(name)}</span>
                              ${already ? `<span class="text-[9px] px-1.5 py-0.2 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 font-bold">in stage</span>` : ''}
                            </div>
                            ${it.description ? `<div class="text-[10px] text-gray-500 truncate mt-0.5">${this.escapeHtml(it.description)}</div>` : ''}
                          </div>
                          <span class="text-[10px] font-mono text-gray-400 shrink-0">${this.escapeHtml(it.unit || 'PCS')}</span>
                        </label>`;
                    }).join('')}
              </div>
              <div class="px-3 py-2 bg-slate-50 border-t border-gray-100 flex items-center justify-between gap-2">
                <button type="button" data-ms-done class="px-3 py-1 rounded-lg border border-gray-300 text-xs font-semibold text-gray-600 bg-white">Done</button>
                <button type="button" data-ms-add class="px-3 py-1 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-xs font-bold ${selCount === 0 ? 'opacity-50' : ''}" ${selCount === 0 ? 'disabled' : ''}>
                  + Add Selected (${selCount})
                </button>
              </div>
            </div>` : ''}
        </div>
        <button type="button" data-ms-add-outer class="px-3.5 py-2 rounded-lg bg-purple-600 hover:bg-purple-700 text-white text-xs font-bold shadow-sm ${selCount === 0 ? 'opacity-50' : ''}" ${selCount === 0 ? 'disabled' : ''}>
          + Add Output(s)
        </button>
      </div>`;

    if (this.isOpen) {
      document.addEventListener('click', this._onDocClick);
      document.addEventListener('keydown', this._onEsc);
      const searchEl = this.root.querySelector('[data-ms-search]');
      if (searchEl) {
        searchEl.focus();
        searchEl.setSelectionRange(searchEl.value.length, searchEl.value.length);
      }
    }

    this.on(this.root.querySelector('[data-ms-trigger]'), 'click', (e) => {
      e.stopPropagation();
      this.isOpen = !this.isOpen;
      this.render();
    });
    this.on(this.root.querySelector('[data-ms-search]'), 'input', (e) => {
      this.searchTerm = e.target.value;
      this.render();
    });
    this.on(this.root.querySelector('[data-ms-clear-search]'), 'click', () => {
      this.searchTerm = '';
      this.render();
    });
    this.on(this.root.querySelector('[data-ms-all]'), 'click', () => {
      filtered.forEach((it) => this.selectedCodes.add(String(it.component_id || it.item_code || '').toUpperCase()));
      this.render();
    });
    this.on(this.root.querySelector('[data-ms-none]'), 'click', () => {
      this.selectedCodes.clear();
      this.render();
    });
    this.on(this.root.querySelector('[data-ms-done]'), 'click', () => {
      this.isOpen = false;
      this.render();
    });
    this.on(this.root.querySelector('[data-ms-add]'), 'click', () => this._commitSelected());
    this.on(this.root.querySelector('[data-ms-add-outer]'), 'click', () => this._commitSelected());
    this.root.querySelectorAll('[data-ms-check]').forEach((cb) => {
      this.on(cb, 'change', () => {
        if (cb.checked) this.selectedCodes.add(cb.dataset.msCheck);
        else this.selectedCodes.delete(cb.dataset.msCheck);
        this.render();
      });
    });
  }
}
