/**
 * ToastNotifier — reusable non-blocking toast notifications.
 */
import { GuiComponent } from './GuiComponent.js';

export class ToastNotifier extends GuiComponent {
  constructor() {
    super(null);
  }

  _ensureContainer() {
    let el = document.getElementById('masar-toast-container');
    if (!el) {
      el = document.createElement('div');
      el.id = 'masar-toast-container';
      el.className = 'fixed bottom-5 right-5 z-[100] space-y-2 max-w-sm pointer-events-none';
      document.body.appendChild(el);
    }
    return el;
  }

  show(message, type = 'info', durationMs = 3800) {
    const container = this._ensureContainer();
    const styles = {
      success: 'bg-emerald-900/95 text-emerald-50 border-emerald-500/50',
      error: 'bg-rose-900/95 text-rose-50 border-rose-500/50',
      warning: 'bg-amber-900/95 text-amber-50 border-amber-500/50',
      info: 'bg-slate-900/95 text-slate-50 border-slate-600/50',
    };
    const icons = { success: '✅', error: '❌', warning: '⚠️', info: 'ℹ️' };

    const toast = document.createElement('div');
    toast.className = `pointer-events-auto flex items-start gap-2 px-4 py-3 rounded-xl border shadow-xl text-xs font-semibold transition-all duration-200 ${styles[type] || styles.info}`;
    toast.innerHTML = `<span class="shrink-0">${icons[type] || icons.info}</span><span class="leading-snug">${this.escapeHtml(message)}</span>`;
    container.appendChild(toast);

    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(8px)';
      setTimeout(() => toast.remove(), 220);
    }, durationMs);
  }

  render() {}
}

export const toast = new ToastNotifier();
