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
    this._opener = null;
    this._onKeyDown = (e) => {
      if (!this.isOpen) return;
      if (e.key === 'Escape' || e.key === 'Esc' || e.code === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        this.close();
        return;
      }
      if (e.key === 'Tab') {
        const panel = this.root?.querySelector('[data-modal-panel]');
        if (!panel) return;
        const focusables = [...panel.querySelectorAll(
          'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
        )].filter((el) => el.offsetParent !== null || el === document.activeElement);
        if (focusables.length === 0) {
          e.preventDefault();
          panel.focus();
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && (document.activeElement === first || !panel.contains(document.activeElement))) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && (document.activeElement === last || !panel.contains(document.activeElement))) {
          e.preventDefault();
          first.focus();
        }
      }
    };
  }

  get isOpen() {
    return Boolean(this.root && !this.root.hidden && !this.root.classList.contains('hidden'));
  }

  destroy() {
    document.removeEventListener('keydown', this._onKeyDown, true);
    super.destroy();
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
    if (typeof document !== 'undefined' && !this.isOpen) {
      this._opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    }
    this.render();
    this.root.hidden = false;
    this.root.removeAttribute('aria-hidden');
    this.root.style.display = '';
    this.root.classList.remove('hidden');
    this.root.classList.add('flex');
    document.removeEventListener('keydown', this._onKeyDown, true);
    document.addEventListener('keydown', this._onKeyDown, true);
    const panel = this.root.querySelector('[data-modal-panel]');
    if (panel) {
      const firstFocusable = panel.querySelector(
        '[data-modal-body] input:not([disabled]):not([type="hidden"]), [data-modal-body] select:not([disabled]), [data-modal-body] textarea:not([disabled]), [data-modal-body] button:not([disabled]), [data-modal-body] a[href], [data-modal-close]'
      );
      if (firstFocusable instanceof HTMLElement) {
        firstFocusable.focus();
      } else {
        panel.focus();
      }
    }
    return this;
  }

  close() {
    document.removeEventListener('keydown', this._onKeyDown, true);
    if (this.root) {
      this.root.classList.add('hidden');
      this.root.classList.remove('flex');
      this.root.hidden = true;
      this.root.setAttribute('aria-hidden', 'true');
      this.root.style.display = 'none';
    }
    const opener = this._opener;
    this._opener = null;
    if (opener && opener.isConnected && typeof opener.focus === 'function') {
      opener.focus();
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
      <div data-modal-panel role="dialog" aria-modal="true" aria-labelledby="${this.escapeHtml(this.id)}-title" tabindex="-1"
           class="bg-white rounded-2xl ${this.maxWidth} w-full shadow-2xl border border-gray-100 max-h-[92vh] overflow-y-auto text-gray-800 outline-none">
        <div class="flex items-center justify-between px-6 py-4 sticky top-0 rounded-t-2xl z-10 ${this.headerClass}">
          <div class="min-w-0 pr-3">
            <h3 id="${this.escapeHtml(this.id)}-title" class="text-sm font-extrabold truncate">${this.escapeHtml(this.title)}</h3>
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
