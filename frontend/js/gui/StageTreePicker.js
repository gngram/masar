/**
 * StageTreePicker — reusable hierarchical Division -> Work Center tri-state checkbox tree.
 * Used by Invite Member and Assign Units modals in IndexPage.
 * Pure ES6 OOP GuiComponent — zero inline event handlers, zero global state.
 */
import { GuiComponent } from './GuiComponent.js';
import { StateStore } from '../core/StateStore.js';

export class StageTreePicker extends GuiComponent {
  constructor(rootEl, { stages = [], selectedKeys = [], onChange = null } = {}) {
    super(rootEl);
    this.stages = Array.isArray(stages) ? stages : [];
    this.selected = new Set((selectedKeys || []).map((k) => String(k).toUpperCase()));
    this.expanded = new Set();
    this.onChange = onChange;
    // Expand all divisions initially
    this.stages.forEach((s) => {
      if (this._isDivision(s)) this.expanded.add(s.stage_key.toUpperCase());
    });
  }

  _isDivision(s) {
    return String(s.unit_category || '').toUpperCase() === 'DIVISION' || s.is_division === true;
  }

  setStages(stages, selectedKeys = []) {
    this.stages = Array.isArray(stages) ? stages : [];
    this.selected = new Set((selectedKeys || []).map((k) => String(k).toUpperCase()));
    this.expanded = new Set();
    this.stages.forEach((s) => {
      if (this._isDivision(s)) this.expanded.add(s.stage_key.toUpperCase());
    });
    this.render();
  }

  getSelectedKeys() {
    return Array.from(this.selected);
  }

  getSelectedRoles() {
    return this.getSelectedKeys().map((k) => `Operator:${k}`);
  }

  _buildTree() {
    const sorted = [...this.stages].sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));
    const childrenByParent = new Map();
    const topLevel = [];
    sorted.forEach((s) => {
      const pkey = String(s.parent_stage_key || '').trim().toUpperCase();
      if (pkey) {
        if (!childrenByParent.has(pkey)) childrenByParent.set(pkey, []);
        childrenByParent.get(pkey).push(s);
      } else {
        topLevel.push(s);
      }
    });
    return { topLevel, childrenByParent };
  }

  _getAllLeafKeys() {
    const { topLevel, childrenByParent } = this._buildTree();
    const keys = [];
    topLevel.forEach((t) => {
      const kids = childrenByParent.get(t.stage_key.toUpperCase()) || [];
      if (kids.length > 0) {
        kids.forEach((k) => keys.push(k.stage_key.toUpperCase()));
      } else if (!this._isDivision(t)) {
        keys.push(t.stage_key.toUpperCase());
      }
    });
    return keys;
  }

  _emitChange() {
    const badge = this.root?.querySelector('[data-tree-count]');
    if (badge) {
      const n = this.selected.size;
      badge.textContent = `${n} ${n === 1 ? 'Unit' : 'Units'} Selected`;
    }
    if (typeof this.onChange === 'function') {
      this.onChange(this.getSelectedKeys());
    }
  }

  render() {
    if (!this.root) return;
    this.destroy();
    const { topLevel, childrenByParent } = this._buildTree();
    const countText = `${this.selected.size} ${this.selected.size === 1 ? 'Unit' : 'Units'} Selected`;

    const branchesHtml =
      topLevel.length === 0
        ? `<div class="p-4 text-center text-xs text-gray-400 italic">No Work Centers configured in this Production Unit.</div>`
        : topLevel
            .map((top) => {
              const tKey = top.stage_key.toUpperCase();
              const kids = childrenByParent.get(tKey) || [];
              const isDiv = this._isDivision(top) || kids.length > 0;
              const icon = isDiv ? '🏛️' : StateStore.getStageIcon(tKey, top.stage_role);

              if (isDiv) {
                const isExp = this.expanded.has(tKey);
                const selectedKids = kids.filter((k) => this.selected.has(k.stage_key.toUpperCase())).length;
                const allChecked = kids.length > 0 && selectedKids === kids.length;
                const childrenHtml = kids
                  .map((child) => {
                    const cKey = child.stage_key.toUpperCase();
                    const checked = this.selected.has(cKey);
                    const cIcon = StateStore.getStageIcon(cKey, child.stage_role);
                    return `
                      <label class="flex items-center space-x-2 px-3 py-1.5 rounded-lg hover:bg-indigo-50/70 cursor-pointer text-xs">
                        <input type="checkbox" data-leaf-key="${this.escapeHtml(cKey)}" data-parent-key="${this.escapeHtml(tKey)}"
                               ${checked ? 'checked' : ''}
                               class="rounded text-indigo-600 focus:ring-indigo-500">
                        <span>${cIcon}</span>
                        <span class="font-semibold text-gray-800 truncate">${this.escapeHtml(child.name || cKey)}</span>
                        <span class="font-mono text-[10px] text-gray-400 ml-auto shrink-0">${this.escapeHtml(cKey)}</span>
                      </label>`;
                  })
                  .join('');
                return `
                  <div class="border border-gray-200 rounded-xl overflow-hidden bg-white">
                    <div class="flex items-center gap-2 px-3 py-2 bg-amber-50/70 border-b border-amber-100">
                      <button type="button" data-toggle-branch="${this.escapeHtml(tKey)}" class="text-xs font-bold text-amber-800 w-5 text-center">
                        ${isExp ? '▼' : '▶'}
                      </button>
                      <input type="checkbox" data-parent-toggle="${this.escapeHtml(tKey)}"
                             ${allChecked ? 'checked' : ''}
                             ${kids.length === 0 ? 'disabled' : ''}
                             class="rounded text-amber-600 focus:ring-amber-500">
                      <span class="text-sm">${icon}</span>
                      <span class="text-xs font-extrabold text-gray-900 truncate">${this.escapeHtml(top.name || tKey)}</span>
                      <span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 border border-amber-200 ml-auto shrink-0">${selectedKids}/${kids.length}</span>
                    </div>
                    <div class="${isExp ? '' : 'hidden'} p-1.5 pl-6 space-y-0.5 bg-white">
                      ${kids.length > 0 ? childrenHtml : `<div class="text-[11px] text-gray-400 italic py-1 px-2">No child Work Centers</div>`}
                    </div>
                  </div>`;
              }

              const checked = this.selected.has(tKey);
              return `
                <label class="flex items-center gap-2 px-3 py-2 rounded-xl border border-gray-200 bg-white hover:bg-indigo-50/60 cursor-pointer text-xs">
                  <input type="checkbox" data-leaf-key="${this.escapeHtml(tKey)}"
                         ${checked ? 'checked' : ''}
                         class="rounded text-indigo-600 focus:ring-indigo-500">
                  <span class="text-sm">${icon}</span>
                  <span class="font-bold text-gray-900 truncate">${this.escapeHtml(top.name || tKey)}</span>
                  <span class="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 ml-auto shrink-0">${this.escapeHtml(tKey)}</span>
                </label>`;
            })
            .join('');

    this.root.innerHTML = `
      <div class="space-y-2">
        <div class="flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <span data-tree-count class="px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200 font-bold font-mono">${countText}</span>
          <div class="flex items-center gap-1.5">
            <button type="button" data-tree-action="select-all" class="px-2 py-0.5 rounded bg-slate-100 hover:bg-indigo-100 text-slate-700 font-semibold">Select All</button>
            <button type="button" data-tree-action="clear-all" class="px-2 py-0.5 rounded bg-slate-100 hover:bg-rose-100 text-slate-700 font-semibold">Clear</button>
            <button type="button" data-tree-action="expand-all" class="px-2 py-0.5 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold">⊞ Expand</button>
            <button type="button" data-tree-action="collapse-all" class="px-2 py-0.5 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold">⊟ Collapse</button>
          </div>
        </div>
        <div class="max-h-60 overflow-y-auto space-y-1.5 p-2 rounded-xl bg-slate-50 border border-gray-200">
          ${branchesHtml}
        </div>
      </div>`;

    // Set indeterminate state on parent toggles
    this.root.querySelectorAll('[data-parent-toggle]').forEach((cb) => {
      const pKey = cb.dataset.parentToggle;
      const kids = childrenByParent.get(pKey) || [];
      const selCount = kids.filter((k) => this.selected.has(k.stage_key.toUpperCase())).length;
      cb.indeterminate = selCount > 0 && selCount < kids.length;
    });

    this.on(this.root, 'change', (e) => {
      const leaf = e.target.closest('[data-leaf-key]');
      if (leaf) {
        const k = leaf.dataset.leafKey;
        if (leaf.checked) this.selected.add(k);
        else this.selected.delete(k);
        this.render();
        this._emitChange();
        return;
      }
      const parentToggle = e.target.closest('[data-parent-toggle]');
      if (parentToggle) {
        const pKey = parentToggle.dataset.parentToggle;
        const kids = childrenByParent.get(pKey) || [];
        kids.forEach((k) => {
          const ck = k.stage_key.toUpperCase();
          if (parentToggle.checked) this.selected.add(ck);
          else this.selected.delete(ck);
        });
        this.render();
        this._emitChange();
      }
    });

    this.on(this.root, 'click', (e) => {
      const toggleBtn = e.target.closest('[data-toggle-branch]');
      if (toggleBtn) {
        const pKey = toggleBtn.dataset.toggleBranch;
        if (this.expanded.has(pKey)) this.expanded.delete(pKey);
        else this.expanded.add(pKey);
        this.render();
        return;
      }
      const actBtn = e.target.closest('[data-tree-action]');
      if (!actBtn) return;
      const act = actBtn.dataset.treeAction;
      if (act === 'select-all') {
        this._getAllLeafKeys().forEach((k) => this.selected.add(k));
        this.render();
        this._emitChange();
      } else if (act === 'clear-all') {
        this.selected.clear();
        this.render();
        this._emitChange();
      } else if (act === 'expand-all') {
        this.stages.forEach((s) => {
          if (this._isDivision(s)) this.expanded.add(s.stage_key.toUpperCase());
        });
        this.render();
      } else if (act === 'collapse-all') {
        this.expanded.clear();
        this.render();
      }
    });
  }
}
