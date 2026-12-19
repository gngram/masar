/**
 * GuiComponent — abstract base class for all Masar OOP UI components.
 */

export class GuiComponent {
  constructor(root = null) {
    this.root = typeof root === 'string' ? document.querySelector(root) : root;
    this._listeners = [];
  }

  mount(target) {
    this.root = typeof target === 'string' ? document.querySelector(target) : target;
    if (this.root) {
      this.render();
    }
    return this;
  }

  render() {
    throw new Error('render() must be implemented by GuiComponent subclass');
  }

  on(el, event, handler, options = undefined) {
    if (!el) return;
    el.addEventListener(event, handler, options);
    this._listeners.push({ el, event, handler, options });
  }

  destroy() {
    for (const { el, event, handler, options } of this._listeners) {
      el.removeEventListener(event, handler, options);
    }
    this._listeners = [];
  }

  escapeHtml(val) {
    return String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }
}
