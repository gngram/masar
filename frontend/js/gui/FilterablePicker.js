/**
 * FilterablePicker — reusable searchable list picker component.
 */
import { GuiComponent } from './GuiComponent.js';

export class FilterablePicker extends GuiComponent {
  constructor(root, { items = [], placeholder = 'Filter by name or code...', renderItem = null, emptyMessage = 'No matching items.' } = {}) {
    super(root);
    this.items = items;
    this.placeholder = placeholder;
    this.renderItem = renderItem;
    this.emptyMessage = emptyMessage;
    this.query = '';
  }

  setItems(items) {
    this.items = Array.isArray(items) ? items : [];
    this._renderList();
  }

  _filtered() {
    const q = this.query.trim().toLowerCase();
    if (!q) return this.items;
    return this.items.filter((it) => JSON.stringify(it).toLowerCase().includes(q));
  }

  _renderList() {
    const listEl = this.root?.querySelector('[data-picker-list]');
    const countEl = this.root?.querySelector('[data-picker-count]');
    if (!listEl) return;
    const filtered = this._filtered();
    if (countEl) countEl.textContent = `Showing ${filtered.length} of ${this.items.length}`;
    if (filtered.length === 0) {
      listEl.innerHTML = `<div class="p-6 text-center text-xs text-gray-400 italic">${this.escapeHtml(this.emptyMessage)}</div>`;
      return;
    }
    listEl.innerHTML = filtered
      .map((item, i) => (this.renderItem ? this.renderItem(item, i) : `<div class="px-3 py-2 text-xs bg-white">${this.escapeHtml(item.name || item.code || String(item))}</div>`))
      .join('');
  }

  render() {
    if (!this.root) return;
    this.destroy();
    this.root.innerHTML = `
      <div class="space-y-2.5">
        <div class="relative">
          <span class="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 text-xs">🔍</span>
          <input type="text" data-picker-search value="${this.escapeHtml(this.query)}" placeholder="${this.escapeHtml(this.placeholder)}"
                 class="w-full pl-8 pr-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 bg-white">
        </div>
        <div data-picker-list class="max-h-72 overflow-y-auto border border-gray-200 rounded-xl divide-y divide-gray-100 bg-slate-50/40"></div>
        <div data-picker-count class="text-[11px] text-gray-500"></div>
      </div>`;
    const search = this.root.querySelector('[data-picker-search]');
    this.on(search, 'input', (e) => {
      this.query = e.target.value;
      this._renderList();
    });
    this._renderList();
  }
}
