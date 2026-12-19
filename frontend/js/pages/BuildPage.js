/**
 * BuildPage — Generic Division Work Centers Explorer.
 * Hero banner + 4 KPIs + rich 3-col Work Center cards + 4 admin modals
 * (Add/Edit Work Center, Configure BoM, Assign Params, Parameter Catalog).
 * Zero hardcoded stage keys (`BUILD`/`ASSEMBLY`).
 */
import { defaultServerClient } from '../core/ServerClient.js';
import { defaultUserManager } from '../core/UserManager.js';
import { defaultStateStore, StateStore } from '../core/StateStore.js';
import { AppHeaderNav } from '../gui/AppHeaderNav.js';
import { ModalDialog } from '../gui/ModalDialog.js';
import { toast } from '../gui/ToastNotifier.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class BuildPage {
  constructor() {
    this.client = defaultServerClient;
    this.userManager = defaultUserManager;
    this.stateStore = defaultStateStore;
    this.nav = new AppHeaderNav();
    this.modal = new ModalDialog({ id: 'build-oop-modal', maxWidth: 'max-w-2xl' });
    this.puId = '';
    this.pu = null;
    this.divisionKey = '';
    this.division = null;
    this.workCenters = [];
    this.parameters = [];
    this.bomComponents = [];
    this.isAdmin = false;
  }

  async init() {
    await this.nav.init();
    const params = new URLSearchParams(window.location.search);
    this.puId = params.get('pu') || params.get('pu_id') || this.stateStore.getActivePuId();
    this.divisionKey = (params.get('division') || '').trim().toUpperCase();
    this.isAdmin = this.userManager.isServerAdmin() || this.userManager.isPUAdmin(this.puId);
    this.pu = this.nav.productionUnits.find((p) => String(p.id) === String(this.puId)) || null;
    await this.loadAll();
  }

  async loadAll() {
    const root = document.getElementById('build-app-root') || document.getElementById('build-work-centers-grid');
    if (!root || !this.puId) return;
    try {
      const [stRes, wcRes, pRes, bomRes] = await Promise.all([
        this.client.get(`/auth/production-units/${this.puId}/stages`),
        this.client.get(`/auth/production-units/${this.puId}/work-centers`).catch(() => ({ work_centers: [] })),
        this.client.get(`/auth/production-units/${this.puId}/parameters`).catch(() => ({ parameters: [] })),
        this.client.get(`/settings/bom-components?pu_id=${encodeURIComponent(this.puId)}`).catch(() => ({ data: [] })),
      ]);
      const allStages = stRes.stages || stRes.data || [];
      const divisions = allStages.filter((s) => s.is_division || String(s.unit_category || '').toUpperCase() === 'DIVISION');
      this.division = this.divisionKey
        ? divisions.find((d) => String(d.stage_key).toUpperCase() === this.divisionKey)
        : divisions[0] || null;
      const allWcs = wcRes.work_centers || wcRes.data || allStages.filter((s) => !s.is_division);
      this.workCenters = this.division
        ? allWcs.filter((w) => String(w.parent_stage_key || '').toUpperCase() === String(this.division.stage_key).toUpperCase())
        : allWcs;
      this.parameters = pRes.parameters || [];
      this.bomComponents = bomRes.data || bomRes.components || [];
      this._render(root);
    } catch (err) {
      root.innerHTML = `<div class="p-6 bg-rose-50 border border-rose-200 rounded-xl text-xs font-bold text-rose-700">Failed to load Division Work Centers: ${esc(err.message)}</div>`;
    }
  }

  _render(root) {
    const divName = this.division?.name || 'All Work Centers';
    const divKey = this.division?.stage_key || 'WORK-CENTERS';
    const divSeq = this.division?.sequence_num || 1;
    const totalWip = this.workCenters.reduce((acc, w) => acc + (Number(w.wip_count) || 0), 0);
    const puLabel = this.pu ? `${this.pu.code} - ${this.pu.name}` : 'Production Unit';

    const cardsHtml = this.workCenters.length === 0
      ? `<div class="col-span-full p-10 bg-white border border-dashed border-amber-300 rounded-2xl text-center text-xs text-gray-500">No Work Centers found in this Division.</div>`
      : this.workCenters
          .sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0))
          .map((wc, idx) => {
            const bom = Array.isArray(wc.bom_inputs) ? wc.bom_inputs : [];
            const procuredCount = bom.filter((b) => (b.source_type || b.type) !== 'PREVIOUS_STAGE' && !b.source_stage_key).length;
            const subOutCount = bom.length - procuredCount;
            const assigned = Array.isArray(wc.assigned_parameters) ? wc.assigned_parameters : [];
            const canWork = !this.isAdmin && this.userManager.canWorkInWorkCenter(wc, this.puId);
            return `
              <div class="bg-white border-2 border-amber-200 hover:border-amber-400 rounded-2xl p-5 shadow-sm flex flex-col justify-between space-y-4">
                <div class="space-y-2.5">
                  <div class="flex items-center justify-between gap-2">
                    <div class="flex items-center gap-2">
                      <span class="w-7 h-7 rounded-lg bg-amber-500 text-slate-950 font-black text-xs flex items-center justify-center">${wc.sequence_num || idx + 1}</span>
                      <span class="font-mono text-[10px] font-bold px-2 py-0.5 rounded bg-slate-100 text-slate-700">${esc(wc.stage_key)}</span>
                    </div>
                    <span class="text-lg">${StateStore.getStageIcon(wc.stage_key, wc.stage_role)}</span>
                  </div>
                  <h3 class="text-base font-extrabold text-gray-900">${esc(wc.name)}</h3>
                  <p class="text-xs text-gray-500 line-clamp-2">${esc(wc.description || 'Operational Work Center.')}</p>
                  ${wc.output_product_name || wc.output_product_code ? `
                    <div class="p-2.5 rounded-xl bg-purple-50 border border-purple-100 text-[11px]">
                      <div class="text-[9px] font-bold uppercase text-purple-600">Output Product</div>
                      <div class="font-bold text-purple-950">${esc(wc.output_product_name || wc.output_product_code)} <span class="font-mono text-[10px] text-purple-700">${esc(wc.output_product_code || '')}</span></div>
                    </div>` : ''}
                  <div class="grid grid-cols-2 gap-2 text-[10px]">
                    <div class="p-2 rounded-lg bg-slate-50 border border-slate-100">
                      <div class="font-bold uppercase text-gray-400">BoM Sourcing</div>
                      <div class="font-bold text-slate-800 mt-0.5">📥 ${procuredCount} · ⚙️ ${subOutCount}</div>
                    </div>
                    <div class="p-2 rounded-lg bg-slate-50 border border-slate-100">
                      <div class="font-bold uppercase text-gray-400">Parameters</div>
                      <div class="font-bold text-emerald-700 mt-0.5">${assigned.length} / ${this.parameters.length}</div>
                    </div>
                  </div>
                  ${assigned.length > 0 ? `
                    <div class="flex flex-wrap gap-1">
                      ${assigned.slice(0, 3).map((k) => `<span class="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-mono text-[9px] font-bold">${esc(k)}</span>`).join('')}
                      ${assigned.length > 3 ? `<span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[9px] font-bold">+${assigned.length - 3}</span>` : ''}
                    </div>` : ''}
                </div>
                <div class="space-y-2 pt-3 border-t border-gray-100">
                  <a href="stage.html?stage=${encodeURIComponent(wc.stage_key)}&pu=${encodeURIComponent(this.puId)}"
                     class="block w-full py-2 rounded-xl bg-slate-900 hover:bg-indigo-600 text-white text-xs font-bold text-center transition-colors">
                    ${canWork ? '🚀 Open Execution Console' : '📊 View Unit Status'}
                  </a>
                  ${this.isAdmin ? `
                    <div class="grid grid-cols-3 gap-1.5 text-[10px] font-bold">
                      <button type="button" data-wc-bom="${esc(wc.stage_key)}" class="py-1.5 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200">📦 BoM</button>
                      <button type="button" data-wc-params="${esc(wc.stage_key)}" class="py-1.5 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-200">📊 Params</button>
                      <button type="button" data-wc-edit="${esc(wc.stage_key)}" class="py-1.5 rounded-lg bg-amber-50 hover:bg-amber-100 text-amber-900 border border-amber-200">✏️ Edit</button>
                    </div>` : ''}
                </div>
              </div>`;
          })
          .join('');

    root.innerHTML = `
      <div class="space-y-5">
        <div class="text-xs text-gray-500 flex flex-wrap items-center gap-1.5">
          <a href="index.html" class="hover:text-indigo-700 font-semibold">Main Page</a>
          <span>/</span>
          <a href="pipeline.html?pu=${encodeURIComponent(this.puId)}" class="hover:text-indigo-700 font-semibold">${esc(puLabel)}</a>
          <span>/</span>
          <span class="font-bold text-gray-900">Division ${divSeq}: ${esc(divName)}</span>
        </div>

        <div class="masar-page-banner-dark bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 text-white rounded-2xl p-6 shadow-md space-y-5">
          <div class="flex flex-wrap items-start justify-between gap-4">
            <div class="flex items-center gap-4 min-w-0">
              <div class="w-12 h-12 rounded-xl bg-amber-500 text-slate-950 font-black text-lg flex items-center justify-center shrink-0">${divSeq}</div>
              <div class="min-w-0">
                <div class="flex items-center gap-2 mb-1">
                  <span class="px-2 py-0.5 rounded bg-amber-400/20 text-amber-200 border border-amber-400/30 font-mono text-[10px] font-bold">${esc(divKey)}</span>
                  <span class="text-[10px] uppercase tracking-wider text-teal-300 font-bold">Division Work Centers</span>
                </div>
                <h1 class="text-xl font-extrabold">${esc(divName)}</h1>
                ${this.division?.description ? `<p class="text-xs text-slate-300 mt-0.5">${esc(this.division.description)}</p>` : ''}
              </div>
            </div>
            <div class="flex flex-wrap items-center gap-2 shrink-0">
              ${this.isAdmin && this.division ? `<a href="settings.html?pu=${encodeURIComponent(this.puId)}&tab=stages&edit=${encodeURIComponent(this.division.id)}" class="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/20 border border-white/20 text-xs font-bold">✏️ Customize Division</a>` : ''}
              ${this.isAdmin ? `<button type="button" id="bld-add-wc" class="px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-600 text-slate-950 text-xs font-bold">+ Add Work Center</button>` : ''}
              ${this.isAdmin ? `<button type="button" id="bld-catalog" class="px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-400/30 text-emerald-200 text-xs font-bold">⚙️ Parameter Catalog</button>` : ''}
              <a href="pipeline.html?pu=${encodeURIComponent(this.puId)}" class="px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/20 border border-white/20 text-xs font-bold">← System Units</a>
            </div>
          </div>

          <div class="grid grid-cols-2 md:grid-cols-4 gap-3 text-center">
            <div class="p-3 rounded-xl bg-white/10 border border-white/10"><div class="text-lg font-black text-amber-300">${this.workCenters.length}</div><div class="text-[10px] uppercase text-slate-300 font-bold">Work Centers</div></div>
            <div class="p-3 rounded-xl bg-white/10 border border-white/10"><div class="text-lg font-black text-emerald-300">${this.parameters.length}</div><div class="text-[10px] uppercase text-slate-300 font-bold">Parameter Catalog</div></div>
            <div class="p-3 rounded-xl bg-white/10 border border-white/10"><div class="text-lg font-black text-sky-300">${this.bomComponents.length}</div><div class="text-[10px] uppercase text-slate-300 font-bold">BoM Components</div></div>
            <div class="p-3 rounded-xl bg-white/10 border border-white/10"><div class="text-lg font-black text-indigo-300">${totalWip}</div><div class="text-[10px] uppercase text-slate-300 font-bold">Active WIP Lots</div></div>
          </div>
        </div>

        <div class="flex items-center justify-between">
          <h2 class="text-sm font-extrabold text-gray-900">Work Centers (${this.workCenters.length})</h2>
        </div>

        <div class="masar-card-grid grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">${cardsHtml}</div>
      </div>`;

    document.getElementById('bld-add-wc')?.addEventListener('click', () => this._openWorkCenterModal(null));
    document.getElementById('bld-catalog')?.addEventListener('click', () => this._openCatalogModal());
    root.querySelectorAll('[data-wc-edit]').forEach((b) => b.addEventListener('click', () => {
      const wc = this.workCenters.find((w) => w.stage_key === b.dataset.wcEdit);
      if (wc) this._openWorkCenterModal(wc);
    }));
    root.querySelectorAll('[data-wc-params]').forEach((b) => b.addEventListener('click', () => {
      const wc = this.workCenters.find((w) => w.stage_key === b.dataset.wcParams);
      if (wc) this._openParamsModal(wc);
    }));
    root.querySelectorAll('[data-wc-bom]').forEach((b) => b.addEventListener('click', () => {
      const wc = this.workCenters.find((w) => w.stage_key === b.dataset.wcBom);
      if (wc) this._openBomModal(wc);
    }));
  }

  _openWorkCenterModal(wc) {
    const isNew = !wc;
    this.modal.open(
      isNew ? '+ Add Work Center' : `✏️ Edit Work Center — ${wc.stage_key}`,
      `
        <form id="bld-wc-form" class="space-y-3 text-xs">
          <div class="grid grid-cols-2 gap-3">
            <div><label class="block font-bold mb-1">Stage Key *</label><input id="bwc-key" required ${!isNew ? 'disabled' : ''} value="${esc(wc?.stage_key || '')}" class="w-full px-3 py-2 border rounded-lg font-mono uppercase disabled:bg-slate-100"></div>
            <div><label class="block font-bold mb-1">Sequence</label><input id="bwc-seq" type="number" value="${wc?.sequence_num || this.workCenters.length + 1}" class="w-full px-3 py-2 border rounded-lg font-mono"></div>
          </div>
          <div><label class="block font-bold mb-1">Display Name *</label><input id="bwc-name" required value="${esc(wc?.name || '')}" class="w-full px-3 py-2 border rounded-lg"></div>
          <div><label class="block font-bold mb-1">Description</label><textarea id="bwc-desc" rows="2" class="w-full px-3 py-2 border rounded-lg">${esc(wc?.description || '')}</textarea></div>
          <div class="grid grid-cols-2 gap-3">
            <div><label class="block font-bold mb-1">Output Product Name</label><input id="bwc-oname" value="${esc(wc?.output_product_name || '')}" class="w-full px-3 py-2 border rounded-lg"></div>
            <div><label class="block font-bold mb-1">Output Product Code</label><input id="bwc-ocode" value="${esc(wc?.output_product_code || '')}" class="w-full px-3 py-2 border rounded-lg font-mono"></div>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t">
            <button type="button" data-cancel class="px-4 py-2 border rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" class="px-4 py-2 bg-indigo-600 text-white rounded-lg font-bold">${isNew ? 'Create' : 'Save'}</button>
          </div>
        </form>`,
      { maxWidth: 'max-w-lg' }
    );
    this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    this.modal.body.querySelector('#bld-wc-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = {
        stage_key: document.getElementById('bwc-key').value.trim().toUpperCase(),
        sequence_num: Number(document.getElementById('bwc-seq').value) || 1,
        name: document.getElementById('bwc-name').value.trim(),
        description: document.getElementById('bwc-desc').value.trim(),
        output_product_name: document.getElementById('bwc-oname').value.trim(),
        output_product_code: document.getElementById('bwc-ocode').value.trim(),
        parent_stage_key: this.division?.stage_key || '',
      };
      try {
        if (isNew) await this.client.post(`/auth/production-units/${this.puId}/work-centers`, payload);
        else await this.client.put(`/auth/production-units/${this.puId}/work-centers/${encodeURIComponent(wc.stage_key)}`, payload);
        toast.show('Saved Work Center.', 'success');
        this.modal.close();
        await this.loadAll();
      } catch (err) { toast.show(err.message, 'error'); }
    });
  }

  _openBomModal(wc) {
    const items = JSON.parse(JSON.stringify(wc.bom_inputs || []));
    const draw = () => {
      this.modal.open(
        `📦 Configure BoM — ${wc.name}`,
        `
          <div class="space-y-4 text-xs">
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <select id="bbom-comp" class="sm:col-span-2 px-3 py-2 border rounded-lg bg-white">
                ${this.bomComponents.map((b) => `<option value="${esc(b.component_id)}" data-name="${esc(b.component_name)}" data-unit="${esc(b.unit || 'PCS')}">${esc(b.component_id)} — ${esc(b.component_name)}</option>`).join('')}
              </select>
              <div class="flex gap-1.5">
                <input id="bbom-qty" type="number" step="any" min="0.01" value="1" class="w-20 px-2 py-2 border rounded-lg font-mono text-right">
                <button type="button" id="bbom-add" class="flex-1 px-3 py-2 bg-indigo-600 text-white rounded-lg font-bold">+ Add</button>
              </div>
            </div>
            <div class="border rounded-xl overflow-hidden">
              <table class="w-full text-left">
                <thead class="bg-slate-50 border-b text-[10px] font-bold uppercase text-gray-500">
                  <tr><th class="px-3 py-2">Code</th><th class="px-3 py-2">Name</th><th class="px-3 py-2">Qty</th><th class="px-3 py-2 text-right">Action</th></tr>
                </thead>
                <tbody class="divide-y">
                  ${items.length === 0 ? '<tr><td colspan="4" class="p-4 text-center text-gray-400 italic">No BoM items configured.</td></tr>' : items.map((it, i) => `
                    <tr><td class="px-3 py-2 font-mono font-bold">${esc(it.item_code || it.component_id)}</td><td class="px-3 py-2">${esc(it.name || it.component_name)}</td><td class="px-3 py-2 font-mono">${esc(it.quantity || 1)}</td><td class="px-3 py-2 text-right"><button type="button" data-rm-bbom="${i}" class="text-rose-600 font-bold">✕</button></td></tr>`).join('')}
                </tbody>
              </table>
            </div>
            <div class="flex justify-end gap-2 pt-3 border-t">
              <button type="button" data-cancel class="px-4 py-2 border rounded-lg font-semibold text-gray-600">Cancel</button>
              <button type="button" id="bbom-save" class="px-4 py-2 bg-emerald-600 text-white rounded-lg font-bold">Save BoM</button>
            </div>
          </div>`
      );
      this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
      this.modal.body.querySelector('#bbom-add')?.addEventListener('click', () => {
        const sel = document.getElementById('bbom-comp');
        if (!sel?.value) return;
        items.push({
          item_code: sel.value,
          name: sel.selectedOptions[0]?.dataset?.name || sel.value,
          unit: sel.selectedOptions[0]?.dataset?.unit || 'PCS',
          quantity: Number(document.getElementById('bbom-qty').value) || 1,
        });
        draw();
      });
      this.modal.body.querySelectorAll('[data-rm-bbom]').forEach((b) => b.addEventListener('click', () => {
        items.splice(Number(b.dataset.rmBbom), 1);
        draw();
      }));
      this.modal.body.querySelector('#bbom-save')?.addEventListener('click', async () => {
        try {
          await this.client.put(`/auth/production-units/${this.puId}/work-centers/${encodeURIComponent(wc.stage_key)}`, { bom_inputs: items });
          toast.show('BoM updated.', 'success');
          this.modal.close();
          await this.loadAll();
        } catch (err) { toast.show(err.message, 'error'); }
      });
    };
    draw();
  }

  _openParamsModal(wc) {
    const selected = new Set(wc.assigned_parameters || []);
    this.modal.open(
      `📊 Assign Parameters — ${wc.name}`,
      `
        <div class="space-y-4 text-xs">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-72 overflow-y-auto">
            ${this.parameters.map((p) => `
              <label class="flex items-start gap-2 p-2.5 rounded-xl border border-gray-200 hover:bg-emerald-50 cursor-pointer">
                <input type="checkbox" data-bp-check="${esc(p.param_key)}" ${selected.has(p.param_key) ? 'checked' : ''} class="mt-0.5 rounded text-emerald-600">
                <div class="min-w-0">
                  <div class="font-bold text-gray-900 truncate">${esc(p.name)}</div>
                  <div class="font-mono text-[10px] text-gray-500">${esc(p.param_key)} · ${esc(p.data_type)}${p.unit ? ` (${esc(p.unit)})` : ''}</div>
                </div>
              </label>`).join('')}
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t">
            <button type="button" data-cancel class="px-4 py-2 border rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="button" id="bp-save" class="px-4 py-2 bg-emerald-600 text-white rounded-lg font-bold">Save Parameters</button>
          </div>
        </div>`
    );
    this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    this.modal.body.querySelector('#bp-save')?.addEventListener('click', async () => {
      const keys = Array.from(this.modal.body.querySelectorAll('[data-bp-check]:checked')).map((c) => c.dataset.bpCheck);
      try {
        await this.client.post(`/auth/production-units/${this.puId}/stages/${encodeURIComponent(wc.stage_key)}/parameters`, { parameter_keys: keys });
        toast.show('Parameters updated.', 'success');
        this.modal.close();
        await this.loadAll();
      } catch (err) { toast.show(err.message, 'error'); }
    });
  }

  _openCatalogModal() {
    this.modal.open(
      '⚙️ Global Tracking Parameter Catalog',
      `
        <div class="border rounded-xl overflow-hidden max-h-96 overflow-y-auto text-xs">
          <table class="w-full text-left border-collapse">
            <thead class="bg-slate-50 border-b text-[10px] font-bold uppercase text-gray-500">
              <tr><th class="px-3 py-2">Key</th><th class="px-3 py-2">Name</th><th class="px-3 py-2">Type</th><th class="px-3 py-2">Unit</th><th class="px-3 py-2">Flags</th></tr>
            </thead>
            <tbody class="divide-y">
              ${this.parameters.map((p) => `
                <tr>
                  <td class="px-3 py-2 font-mono font-bold text-indigo-800">${esc(p.param_key)}</td>
                  <td class="px-3 py-2 font-semibold">${esc(p.name)}</td>
                  <td class="px-3 py-2 font-mono text-[10px]">${esc(p.data_type)}</td>
                  <td class="px-3 py-2 font-mono text-gray-500">${esc(p.unit || '—')}</td>
                  <td class="px-3 py-2">${p.is_required ? '<span class="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 text-[9px] font-bold">REQ</span>' : ''} ${p.is_critical ? '<span class="px-1.5 py-0.5 rounded bg-rose-50 text-rose-800 text-[9px] font-bold">CRIT</span>' : ''}</td>
                </tr>`).join('')}
            </tbody>
          </table>
        </div>`,
      { maxWidth: 'max-w-3xl' }
    );
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new BuildPage().init();
});
