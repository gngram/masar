/**
 * WipAssemblyModal — handles the 3 WIP modals for downstream Work Centers with defined outputs:
 *   1. Pick Output to Start Work (when multiple output_items configured)
 *   2. Add Sub-Components BoM checklist (traceable UID list, non-traceable lot+qty, camera scan-to-bind, Mark Completed)
 *   3. Record Stage Data (ParameterFormView + UID prefix / batch quantity)
 */
import { GuiComponent } from './GuiComponent.js';
import { ModalDialog } from './ModalDialog.js';
import { ParameterFormView } from './ParameterFormView.js';
import { CameraScannerModal } from './CameraScannerModal.js';
import { WipService } from '../services/WipService.js';
import { toast } from './ToastNotifier.js';

export class WipAssemblyModal extends GuiComponent {
  constructor({ cameraModal = null, onOpenInfo = null } = {}) {
    super(null);
    this.cameraModal = cameraModal || new CameraScannerModal();
    this.onOpenInfo = onOpenInfo;
    this.modal = new ModalDialog({ id: 'modal-wip-assembly', maxWidth: 'max-w-4xl' });
  }

  render() {
    return this;
  }

  openOutputPicker({ outputs = [], onPick }) {
    const esc = (v) => this.escapeHtml(v);
    this.modal.open(
      '▶ Pick Output Product to Start Work',
      `
        <div class="space-y-2 text-xs">
          ${outputs
            .map(
              (o) => `
            <button type="button" data-pick-out="${esc(o.item_code)}" data-pick-name="${esc(o.name)}"
                    class="w-full p-3.5 rounded-xl border border-gray-200 hover:border-indigo-400 hover:bg-indigo-50/60 flex items-center justify-between text-left transition-all">
              <div>
                <div class="font-extrabold text-gray-900">${esc(o.name)}</div>
                <div class="font-mono text-[10px] text-indigo-700 font-bold">${esc(o.item_code)}</div>
              </div>
              <span class="px-3 py-1 rounded-lg bg-indigo-600 text-white font-bold text-[11px]">▶ Start</span>
            </button>`
            )
            .join('')}
        </div>`,
      { maxWidth: 'max-w-md' }
    );
    this.modal.body.querySelectorAll('[data-pick-out]').forEach((b) => {
      b.addEventListener('click', async () => {
        this.modal.close();
        await onPick?.({ item_code: b.dataset.pickOut, name: b.dataset.pickName });
      });
    });
  }

  openAddSubcomponents({ puId, stageKey, wip, availableInputs = [], onUpdated, onFinish }) {
    const esc = (v) => this.escapeHtml(v);
    const reqs = Array.isArray(wip.bom_requirements) ? wip.bom_requirements : [];
    const doneCount = wip.completed_types ?? wip.bom_progress?.complete_count ?? 0;
    const totCount = wip.total_required_types ?? reqs.length;

    const reqHtml = reqs.length === 0
      ? `<div class="p-4 text-xs text-gray-400 italic text-center bg-slate-50 rounded-xl border border-dashed border-gray-200">No required input BoM items defined for this Work Center.</div>`
      : reqs
          .map((req) => {
            const added = Array.isArray(req.added_items) ? req.added_items : [];
            const matchingStock = availableInputs.filter(
              (a) =>
                String(a.item_code || a.product_code).toUpperCase() === String(req.item_code).toUpperCase() &&
                (!req.source_stage_key || String(a.stage_key).toUpperCase() === String(req.source_stage_key).toUpperCase()) &&
                (a.status === 'AVAILABLE' || a.reserved_by_me) &&
                a.inspection_status !== 'FAULTY'
            );

            const addedHtml = added
              .map(
                (it) => `
                <div class="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-emerald-50 border border-emerald-200 text-[11px]">
                  <div class="font-mono font-bold text-emerald-900">
                    ${it.is_traceable !== false ? `🆔 ${esc(it.uid || it.serial_number)}` : `📦 Qty ${esc(it.quantity)} (Batch)`}
                  </div>
                  <div class="flex items-center gap-1">
                    ${it.source_product_id ? `<button type="button" data-sub-info="${esc(it.source_product_id)}" class="px-1.5 py-0.5 rounded bg-white border border-emerald-200 text-emerald-800 text-[10px] font-bold">ℹ️</button>` : ''}
                    <button type="button" data-sub-rm="${esc(it.source_product_id)}" class="px-1.5 py-0.5 rounded bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 text-[10px] font-bold">✕ Remove</button>
                  </div>
                </div>`
              )
              .join('');

            let pickerHtml = '';
            if (!req.is_complete) {
              if (matchingStock.length === 0) {
                pickerHtml = `<div class="p-2 rounded-lg bg-amber-50 border border-amber-200 text-[11px] text-amber-800 italic">No conforming stock available upstream.</div>`;
              } else if (req.is_traceable !== false) {
                pickerHtml = `<div class="max-h-36 overflow-y-auto space-y-1">
                  ${matchingStock
                    .map(
                      (st) => `
                    <div class="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-white border border-gray-200 text-[11px]">
                      <span class="font-mono font-bold text-slate-800">🆔 ${esc(st.uid || st.serial_number)}</span>
                      <div class="flex items-center gap-1">
                        <button type="button" data-sub-info="${esc(st.id)}" class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 text-[10px] font-bold">ℹ️</button>
                        <button type="button" data-sub-add="${esc(st.id)}" class="px-2 py-0.5 rounded bg-indigo-600 hover:bg-indigo-700 text-white text-[10px] font-bold">+ Add</button>
                      </div>
                    </div>`
                    )
                    .join('')}
                </div>`;
              } else {
                pickerHtml = `
                  <div class="flex flex-wrap items-center gap-2">
                    <select data-lot-sel="${esc(req.item_code)}" class="flex-1 px-2.5 py-1.5 border border-gray-300 rounded-lg bg-white text-[11px] font-mono">
                      ${matchingStock.map((st) => `<option value="${esc(st.id)}" data-avail="${esc(st.quantity)}">${esc(st.immutable_fields?.batch_lot || st.serial_number)} — Avail: ${esc(st.quantity)}</option>`).join('')}
                    </select>
                    <input type="number" step="any" min="0.01" value="${esc(Math.min(req.remaining_qty_num || 1, Number(matchingStock[0].quantity) || 1))}"
                           data-lot-qty="${esc(req.item_code)}" class="w-20 px-2 py-1.5 border border-gray-300 rounded-lg font-mono text-[11px] text-right">
                    <button type="button" data-lot-add="${esc(req.item_code)}" class="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-bold">+ Add</button>
                  </div>`;
              }
            }

            return `
              <div class="border rounded-xl p-3.5 space-y-2.5 ${req.is_complete ? 'border-emerald-300 bg-emerald-50/30' : 'border-gray-200 bg-white'}">
                <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div>
                    <span class="font-extrabold text-gray-900">${esc(req.name)}</span>
                    <span class="font-mono text-[10px] px-1.5 rounded bg-slate-100 text-slate-700 ml-1">${esc(req.item_code)}</span>
                    <span class="text-[10px] text-gray-500 ml-1">From: ${esc(req.source_stage_name || req.source_stage_key)}</span>
                  </div>
                  <span class="px-2 py-0.5 rounded-full text-[10px] font-bold border ${req.is_complete ? 'bg-emerald-100 text-emerald-800 border-emerald-300' : 'bg-amber-50 text-amber-800 border-amber-200'}">
                    ${req.is_complete ? '✅' : '⏳'} ${esc(req.added_qty)} / ${esc(req.required_qty)} ${req.is_complete ? '' : `(Need ${esc(req.remaining_qty)})`}
                  </span>
                </div>
                ${addedHtml ? `<div class="space-y-1">${addedHtml}</div>` : ''}
                ${pickerHtml}
              </div>`;
          })
          .join('');

    this.modal.open(
      `➕ Add Sub-Components — ${wip.product_name} (${wip.product_code})`,
      `
        <div class="space-y-4 text-xs">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="px-2.5 py-1 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200 font-bold font-mono">
              ${doneCount} / ${totCount} Sub-Component Types Complete
            </span>
            <button type="button" id="wip-btn-scan-sub" class="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-bold">
              📷 Scan Sub-Component
            </button>
          </div>
          <div class="space-y-3 max-h-[55vh] overflow-y-auto pr-1">${reqHtml}</div>
          <div class="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-gray-100">
            <span class="text-[11px] font-semibold ${wip.can_finish ? 'text-emerald-700' : 'text-amber-700'}">
              ${wip.can_finish ? '✅ Ready to complete!' : `Pending — ${!wip.bom_complete ? 'add remaining sub-components' : 'record required stage data'}`}
            </span>
            <div class="flex items-center gap-2">
              <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Done</button>
              <button type="button" id="wip-btn-finish-sub" ${wip.can_finish ? '' : 'disabled'}
                      class="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-bold disabled:opacity-40">
                ✅ Mark Completed
              </button>
            </div>
          </div>
        </div>`,
      { maxWidth: 'max-w-4xl' }
    );

    const body = this.modal.body;
    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    body.querySelectorAll('[data-sub-info]').forEach((b) => b.addEventListener('click', () => this.onOpenInfo?.(b.dataset.subInfo)));

    const bindSrc = async (srcId, qty = 1) => {
      try {
        const res = await WipService.bindSubcomponent(puId, stageKey, wip.id, { source_product_id: srcId, quantity: qty });
        const fresh = res.wip_output || res;
        toast.show('Sub-component added.', 'success');
        const nextAvail = await onUpdated?.(fresh);
        this.openAddSubcomponents({ puId, stageKey, wip: fresh, availableInputs: nextAvail || availableInputs, onUpdated, onFinish });
      } catch (err) {
        toast.show(err.message, 'error');
      }
    };

    body.querySelectorAll('[data-sub-add]').forEach((b) => b.addEventListener('click', () => bindSrc(b.dataset.subAdd, 1)));
    body.querySelectorAll('[data-lot-add]').forEach((b) => b.addEventListener('click', () => {
      const code = b.dataset.lotAdd;
      const sel = body.querySelector(`[data-lot-sel="${code}"]`);
      const qtyInp = body.querySelector(`[data-lot-qty="${code}"]`);
      if (sel?.value) bindSrc(sel.value, Number(qtyInp?.value) || 1);
    }));
    body.querySelectorAll('[data-sub-rm]').forEach((b) => b.addEventListener('click', async () => {
      try {
        const res = await WipService.removeSubcomponent(puId, stageKey, wip.id, b.dataset.subRm);
        const fresh = res.wip_output || res;
        toast.show('Sub-component removed.', 'info');
        const nextAvail = await onUpdated?.(fresh);
        this.openAddSubcomponents({ puId, stageKey, wip: fresh, availableInputs: nextAvail || availableInputs, onUpdated, onFinish });
      } catch (err) {
        toast.show(err.message, 'error');
      }
    }));
    body.querySelector('#wip-btn-scan-sub')?.addEventListener('click', () => {
      this.cameraModal.start((decoded) => {
        const q = decoded.toLowerCase();
        const match = availableInputs.find((a) =>
          [a.uid, a.serial_number, a.internal_component_id, a.id].some((v) => String(v || '').toLowerCase() === q)
        );
        if (!match) {
          toast.show(`No available upstream unit matches '${decoded}'`, 'warning');
          return;
        }
        bindSrc(match.id, 1);
      }, { title: '📷 Scan Sub-Component to Bind' });
    });
    body.querySelector('#wip-btn-finish-sub')?.addEventListener('click', async () => {
      this.modal.close();
      await onFinish?.(wip);
    });
  }

  openRecordData({ puId, stageKey, wip, parameters = [], onSaved }) {
    const esc = (v) => this.escapeHtml(v);
    const isTr = wip.is_traceable !== false;
    this.modal.open(
      `📝 Record Stage Data — ${wip.product_name}`,
      `
        <div class="space-y-4 text-xs">
          ${isTr
            ? `<div>
                 <label class="block font-bold text-gray-700 mb-1">🆔 UID Prefix (optional — UID assigned on Mark Completed)</label>
                 <input type="text" id="wip-uid-prefix" value="${esc(wip.uid_prefix || wip.product_code)}" class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono uppercase">
               </div>`
            : `<div>
                 <label class="block font-bold text-gray-700 mb-1">📦 Output Batch Quantity</label>
                 <input type="number" step="any" min="0.01" id="wip-batch-qty" value="${esc(wip.quantity || '1')}" class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono">
               </div>`}
          <div id="wip-params-mount"></div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="button" id="wip-save-data" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold">💾 Save Data</button>
          </div>
        </div>`,
      { maxWidth: 'max-w-xl' }
    );

    const pForm = new ParameterFormView(this.modal.body.querySelector('#wip-params-mount'), {
      parameters,
      values: wip.parameter_values || {},
      puId,
      stageKey,
      productId: wip.id,
    });
    pForm.render();

    this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    this.modal.body.querySelector('#wip-save-data')?.addEventListener('click', async () => {
      const check = pForm.validateRequired();
      if (!check.valid) {
        toast.show(`Missing required parameter(s): ${check.missing.join(', ')}`, 'warning');
        return;
      }
      const payload = { parameter_values: check.values };
      if (isTr) payload.uid_prefix = (document.getElementById('wip-uid-prefix')?.value || '').trim().toUpperCase();
      else payload.quantity = Number(document.getElementById('wip-batch-qty')?.value) || 1;
      try {
        const res = await WipService.updateWip(puId, stageKey, wip.id, payload);
        toast.show('Stage data saved.', 'success');
        this.modal.close();
        await onSaved?.(res.wip_output || res);
      } catch (err) {
        toast.show(err.message, 'error');
      }
    });
  }
}
