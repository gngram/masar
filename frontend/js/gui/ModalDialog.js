/**
 * ModalDialog — reusable accessible modal wrapper with Escape close, stacking z-index, and custom headers.
 */
import { GuiComponent } from './GuiComponent.js';

export class ModalDialog extends GuiComponent {
  constructor({
    id = '',
    title = '',
    subtitle = '',
    maxWidth = 'max-w-lg',
    zIndex = 'z-50',
    headerClass = 'bg-white text-gray-900 border-b border-gray-100',
    closeBtnClass = 'text-gray-400 hover:text-gray-700',
    bodyClass = 'p-6',
    onClose = null,
  } = {}) {
    super(null);
    this.id = id || `masar-modal-${Math.random().toString(36).slice(2, 8)}`;
    this.title = title;
    this.subtitle = subtitle;
    this.maxWidth = maxWidth;
    this.zIndex = zIndex;
    this.headerClass = headerClass;
    this.closeBtnClass = closeBtnClass;
    this.bodyClass = bodyClass;
    this.onClose = onClose;
    this.bodyHtml = '';
    this._onEsc = (e) => {
      if (e.key === 'Escape' && this.isOpen) {
        this.close();
      }
    };
  }

  get isOpen() {
    return Boolean(this.root && !this.root.classList.contains('hidden'));
  }

  open(title = null, bodyHtml = null, opts = {}) {
    if (title !== null) this.title = title;
    if (bodyHtml !== null) this.bodyHtml = bodyHtml;
    if (opts.subtitle !== undefined) this.subtitle = opts.subtitle;
    if (opts.maxWidth !== undefined) this.maxWidth = opts.maxWidth;
    if (opts.zIndex !== undefined) this.zIndex = opts.zIndex;
    if (opts.headerClass !== undefined) this.headerClass = opts.headerClass;
    if (opts.closeBtnClass !== undefined) this.closeBtnClass = opts.closeBtnClass;
    if (opts.bodyClass !== undefined) this.bodyClass = opts.bodyClass;
    this.render();
    this.root.classList.remove('hidden');
    document.addEventListener('keydown', this._onEsc);
    return this;
  }

  close() {
    document.removeEventListener('keydown', this._onEsc);
    if (this.root) {
      this.root.classList.add('hidden');
    }
    if (typeof this.onClose === 'function') this.onClose();
  }

  render() {
    this.destroy();
    let el = document.getElementById(this.id);
    if (!el) {
      el = document.createElement('div');
      el.id = this.id;
      document.body.appendChild(el);
    }
    this.root = el;
    this.root.className = `fixed inset-0 ${this.zIndex} bg-black/60 backdrop-blur-sm flex items-center justify-center p-4`;
    this.root.innerHTML = `
      <div class="bg-white rounded-2xl ${this.maxWidth} w-full shadow-2xl border border-gray-100 max-h-[92vh] overflow-y-auto text-gray-800">
        <div class="flex items-center justify-between px-6 py-4 sticky top-0 rounded-t-2xl z-10 ${this.headerClass}">
          <div class="min-w-0 pr-3">
            <h3 class="text-sm font-extrabold truncate">${this.escapeHtml(this.title)}</h3>
            ${this.subtitle ? `<p class="text-[11px] opacity-80 mt-0.5 truncate">${this.escapeHtml(this.subtitle)}</p>` : ''}
          </div>
          <button type="button" data-modal-close class="${this.closeBtnClass} font-bold text-lg px-1 shrink-0" aria-label="Close modal">✕</button>
        </div>
        <div class="${this.bodyClass}" data-modal-body>${this.bodyHtml}</div>
      </div>`;
    const closeBtn = this.root.querySelector('[data-modal-close]');
    this.on(closeBtn, 'click', () => this.close());
    this.on(this.root, 'click', (e) => {
      if (e.target === this.root) this.close();
    });
  }

  get body() {
    return this.root?.querySelector('[data-modal-body]') || null;
  }
}
