/**
 * DataTable — generic OOP table renderer with empty states and typed column callbacks.
 */
import { GuiComponent } from './GuiComponent.js';

export class DataTable extends GuiComponent {
  constructor(root, { columns = [], rows = [], emptyMessage = 'No records found.' } = {}) {
    super(root);
    this.columns = columns;
    this.rows = rows;
    this.emptyMessage = emptyMessage;
  }

  setRows(rows) {
    this.rows = Array.isArray(rows) ? rows : [];
    this.render();
  }

  render() {
    if (!this.root) return;
    const thead = this.columns
      .map((c) => `<th class="py-2.5 px-3 text-left text-[10px] font-extrabold uppercase tracking-wider text-gray-500 ${c.align === 'right' ? 'text-right' : (c.align === 'center' ? 'text-center' : '')}">${this.escapeHtml(c.label)}</th>`)
      .join('');

    const tbody = this.rows.length === 0
      ? `<tr><td colspan="${Math.max(1, this.columns.length)}" class="py-8 text-center text-xs text-gray-400 italic">${this.escapeHtml(this.emptyMessage)}</td></tr>`
      : this.rows.map((row, idx) => `
          <tr class="hover:bg-slate-50 transition-colors border-t border-gray-100">
            ${this.columns.map((c) => {
              const content = typeof c.render === 'function' ? c.render(row, idx) : this.escapeHtml(row[c.key] ?? '—');
              return `<td class="py-2.5 px-3 text-xs ${c.align === 'right' ? 'text-right' : (c.align === 'center' ? 'text-center' : '')}">${content}</td>`;
            }).join('')}
          </tr>`).join('');

    this.root.innerHTML = `
      <div class="overflow-x-auto">
        <table class="w-full border-collapse">
          <thead class="bg-slate-50 border-b border-gray-200"><tr>${thead}</tr></thead>
          <tbody>${tbody}</tbody>
        </table>
      </div>`;
  }
}
