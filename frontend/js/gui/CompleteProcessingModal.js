/**
 * CompleteProcessingModal — modal for working on Processing items with 3 explicit actions:
 *  - ✅ PASS   : validates all mandatory parameters and moves selected unit(s) / quantity to Finished Components.
 *  - ❌ Faulty : validates all mandatory parameters + requires Fault Description text, then moves to Faulty.
 *  - 💾 Save   : saves entered parameters while keeping the component(s) in Processing.
 */
import { GuiComponent } from './GuiComponent.js';
import { ModalDialog } from './ModalDialog.js';
import { ParameterFormView } from './ParameterFormView.js';
import { ReservationService } from '../services/ReservationService.js';
import { WorkCenter } from '../domain/WorkUnit.js';
import { toast } from './ToastNotifier.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function fmtQty(num) {
  const n = Number(num);
  if (!Number.isFinite(n)) return '0';
  if (Math.abs(n - Math.round(n)) < 1e-9) return String(Math.round(n));
  return Number(n.toFixed(4)).toString();
}

export class CompleteProcessingModal extends GuiComponent {
  constructor({ onOpenInfo = null } = {}) {
    super(null);
    this.modal = new ModalDialog({ id: 'modal-complete-processing', maxWidth: 'max-w-2xl' });
    this.onOpenInfo = onOpenInfo;
  }

  render() {
    return this;
  }

  open({
    puId,
    stage,
    selectedItems = [],
    processingItems = [],
    parameters = [],
    onCompleted = null,
    onSaved = null,
    onAttached = null,
  }) {
    if (!selectedItems || selectedItems.length === 0) return;

    const stageKey = stage.stage_key;
    const isNonTraced = selectedItems.every((it) => it.is_traceable === false);
    const isIntake = selectedItems.every((it) => Boolean(it.intake_wip || it.source_type === 'BOM_INTAKE'));
    const isRework = selectedItems.some((it) => Boolean(it.immutable_fields?.rework_wip));
    const totalReservedQty = selectedItems.reduce((acc, it) => acc + (Number(it.quantity_num ?? it.quantity) || 0), 0);
    const primary = selectedItems[0];
    const isSingleTraceable = !isNonTraced && selectedItems.length === 1;
    const attachCandidates = isSingleTraceable
      ? (processingItems || []).filter(
          (it) => String(it.id) !== String(primary.id) && (Number(it.quantity_num ?? it.quantity) || 0) > 0
        )
      : [];
    const customFields = Array.isArray(stage.custom_fields) ? stage.custom_fields : [];
    const mandatoryCount = (parameters || []).filter((p) => Boolean(p.is_required)).length;

    const selectedListHtml = selectedItems
      .map(
        (it) => `
          <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-50 border border-gray-200 text-xs">
            <div class="min-w-0">
              <span class="font-mono text-[10px] font-bold text-indigo-800">${esc(it.item_code || it.product_code)}</span>
              <span class="font-bold text-gray-900 ml-1">${esc(it.name || it.product_name)}</span>
              ${it.is_traceable !== false
                ? `<span class="font-mono text-[10px] text-emerald-700 ml-1.5">🆔 ${esc(it.uid || it.serial_number)}</span>`
                : `<span class="font-mono text-[10px] text-amber-800 ml-1.5">📦 In Processing: ${esc(it.quantity)} ${esc(it.unit || 'PCS')}</span>`}
            </div>
            <button type="button" data-cp-info="${esc(it.id)}" class="px-2 py-0.5 rounded bg-white border border-gray-200 hover:bg-slate-100 text-[10px] font-bold">ℹ️ Info</button>
          </div>`
      )
      .join('');

    const customFieldsHtml = customFields
      .map((cf) => {
        const k = typeof cf === 'string' ? cf : (cf.key || cf.name);
        const lbl = typeof cf === 'string' ? cf : (cf.label || cf.name || k);
        const cur = (primary.immutable_fields || {})[k] || '';
        return `
          <div>
            <label class="block font-bold text-gray-700 mb-1">${esc(lbl)}</label>
            <input type="text" data-cp-cf="${esc(k)}" value="${esc(cur)}" class="w-full px-3 py-1.5 border border-gray-300 rounded-lg">
          </div>`;
      })
      .join('');

    this.modal.open(
      `⚙️ Work on Component — ${stage.name}`,
      `
        <form id="cp-form" class="space-y-4 text-xs">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="px-2.5 py-0.5 rounded-full ${isNonTraced ? 'bg-amber-50 text-amber-800 border-amber-200' : 'bg-indigo-50 text-indigo-800 border-indigo-200'} border font-bold text-[10px]">
              ${isNonTraced ? `📦 Non-Traceable Batch (${esc(fmtQty(totalReservedQty))} In Processing)` : `🔒 ${selectedItems.length} Traceable Unit(s) Selected`}
              ${isRework ? ' · 🔄 Rework' : ''}
            </span>
            <span class="text-[10px] font-semibold ${mandatoryCount > 0 ? 'text-rose-700' : 'text-gray-500'}">
              ${mandatoryCount > 0 ? `* ${mandatoryCount} mandatory parameter(s) required for PASS / Faulty` : 'No mandatory parameters'}
            </span>
          </div>

          <div class="space-y-1.5 max-h-40 overflow-y-auto pr-0.5">${selectedListHtml}</div>

          ${isNonTraced ? `
            <div class="p-3.5 rounded-xl bg-amber-50 border border-amber-200 space-y-2">
              <div class="flex items-center justify-between">
                <label for="cp-finish-qty" class="font-bold text-amber-950">Quantity to Work On <span class="text-rose-600">*</span></label>
                <span class="font-mono text-[10px] font-bold text-amber-800">Available in Processing: ${esc(fmtQty(totalReservedQty))} ${esc(primary.unit || 'PCS')}</span>
              </div>
              <div class="flex items-center gap-3">
                <input type="number" id="cp-finish-qty" step="1" min="1" inputmode="numeric" max="${esc(fmtQty(totalReservedQty))}" value="${esc(fmtQty(totalReservedQty))}" required
                       class="w-44 px-3.5 py-2 bg-white border border-amber-300 rounded-lg font-mono text-sm font-bold text-right focus:ring-2 focus:ring-amber-500 focus:outline-none">
                <span class="text-[11px] text-amber-900" id="cp-rem-hint">Remaining in Processing: <strong>0</strong></span>
              </div>
            </div>` : ''}

          ${isIntake && !isRework && !isNonTraced ? `
            <div class="p-3 rounded-xl bg-indigo-50/60 border border-indigo-200 flex flex-wrap items-center justify-between gap-2">
              <div>
                <div class="font-bold text-indigo-950">🆔 UID Prefix (Optional Override)</div>
                <div class="text-[10px] text-indigo-700">Leave blank to keep assigned server-time UID(s).</div>
              </div>
              <input type="text" id="cp-uid-prefix" placeholder="${esc(primary.item_code || '')}" class="w-40 px-2.5 py-1.5 bg-white border border-indigo-200 rounded-lg font-mono uppercase text-xs">
            </div>` : ''}

          <div id="cp-params-mount"></div>
          ${isSingleTraceable ? `
            <div id="cp-attach-panel" class="p-3.5 rounded-xl bg-indigo-50/60 border border-indigo-200 space-y-2.5">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div class="font-bold text-indigo-950">🔗 Attach Sub-Component (In-Place)</div>
                  <div class="text-[10px] text-indigo-700">Consume a reserved component onto this exact serial without creating a new workpiece.</div>
                </div>
                <span id="cp-attached-count" class="px-2 py-0.5 rounded-full bg-white border border-indigo-200 text-indigo-800 font-mono text-[10px] font-bold">
                  ${(Array.isArray(primary.bom_components) ? primary.bom_components : []).length} attached
                </span>
              </div>
              <div id="cp-attached-list" class="space-y-1"></div>
              <div class="flex flex-wrap items-end gap-2">
                <div class="flex-1 min-w-[200px]">
                  <label for="cp-attach-src" class="block text-[10px] font-bold text-indigo-900 mb-1">Reserved Component / Lot</label>
                  <select id="cp-attach-src" class="w-full px-2.5 py-1.5 bg-white border border-indigo-200 rounded-lg text-xs">
                    ${attachCandidates.length === 0
                      ? '<option value="">No other reserved components in Processing</option>'
                      : attachCandidates.map((c) => {
                          const label = c.is_traceable === false
                            ? `${c.item_code || c.product_code} — ${c.name || c.product_name} (Avail: ${fmtQty(c.quantity_num ?? c.quantity)})`
                            : `${c.item_code || c.product_code} — ${c.uid || c.serial_number}`;
                          return `<option value="${esc(c.id)}" data-max="${esc(fmtQty(c.quantity_num ?? c.quantity))}" data-traced="${c.is_traceable === false ? '0' : '1'}">${esc(label)}</option>`;
                        }).join('')}
                  </select>
                </div>
                <div class="w-24">
                  <label for="cp-attach-qty" class="block text-[10px] font-bold text-indigo-900 mb-1">Qty</label>
                  <input type="number" id="cp-attach-qty" min="1" step="1" inputmode="numeric" value="1"
                         class="w-full px-2.5 py-1.5 bg-white border border-indigo-200 rounded-lg font-mono text-xs font-bold text-right">
                </div>
                <button type="button" id="cp-btn-attach" ${attachCandidates.length === 0 ? 'disabled' : ''}
                        class="px-3.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:bg-indigo-300 text-white font-bold text-xs shadow-sm">
                  🔗 Attach
                </button>
              </div>
            </div>` : ''}
          ${customFieldsHtml ? `<div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">${customFieldsHtml}</div>` : ''}

          <div id="cp-fault-box" class="hidden p-3.5 rounded-xl bg-rose-50 border border-rose-300 space-y-1.5">
            <label for="cp-fault-reason" class="block font-bold text-rose-900">Fault Description <span class="text-rose-600">*</span></label>
            <textarea id="cp-fault-reason" rows="2" placeholder="Describe the fault / defect observed before moving to Faulty..."
                      class="w-full px-3 py-2 bg-white border border-rose-300 rounded-lg focus:ring-2 focus:ring-rose-500 focus:outline-none"></textarea>
          </div>

          <div id="cp-error" class="hidden p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 font-bold text-[11px]"></div>

          <div class="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-3.5 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600 hover:bg-gray-50">Cancel</button>
            <div class="flex flex-wrap items-center gap-2">
              ${!isNonTraced ? `
                <button type="button" id="cp-btn-save" class="px-4 py-2 bg-slate-700 hover:bg-slate-800 text-white rounded-lg font-bold shadow-sm">
                  💾 Save
                </button>` : ''}
              <button type="button" id="cp-btn-faulty" class="px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white rounded-lg font-bold shadow-sm">
                ❌ Faulty
              </button>
              <button type="button" id="cp-btn-pass" class="px-5 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-bold shadow-sm">
                ✅ PASS
              </button>
            </div>
          </div>
        </form>`,
      { maxWidth: 'max-w-2xl' }
    );

    const body = this.modal.body;
    const initialVals = {};
    if (primary.parameter_values && typeof primary.parameter_values === 'object') {
      const assignedSet = new Set((parameters || []).map((p) => p.param_key));
      Object.entries(primary.parameter_values).forEach(([k, v]) => {
        if (assignedSet.has(k)) initialVals[k] = v;
      });
    }

    const pForm = new ParameterFormView(body.querySelector('#cp-params-mount'), {
      parameters,
      values: initialVals,
      puId,
      stageKey,
    });
    pForm.render();

    const qtyInp = body.querySelector('#cp-finish-qty');
    const remHint = body.querySelector('#cp-rem-hint');
    const errEl = body.querySelector('#cp-error');
    const faultBox = body.querySelector('#cp-fault-box');
    const faultReasonEl = body.querySelector('#cp-fault-reason');
    const btnSave = body.querySelector('#cp-btn-save');
    const btnFaulty = body.querySelector('#cp-btn-faulty');
    const btnPass = body.querySelector('#cp-btn-pass');
    const btnAttach = body.querySelector('#cp-btn-attach');
    const attachSrcSel = body.querySelector('#cp-attach-src');
    const attachQtyInp = body.querySelector('#cp-attach-qty');
    const attachedListEl = body.querySelector('#cp-attached-list');
    const attachedCountEl = body.querySelector('#cp-attached-count');

    let currentBom = Array.isArray(primary.bom_components) ? [...primary.bom_components] : [];
    const renderAttachedList = () => {
      if (!attachedListEl) return;
      if (attachedCountEl) attachedCountEl.textContent = `${currentBom.length} attached`;
      if (currentBom.length === 0) {
        attachedListEl.innerHTML = `<div class="text-[10px] text-indigo-700/70 italic">No sub-components attached yet.</div>`;
        return;
      }
      attachedListEl.innerHTML = currentBom
        .map(
          (b) => `
            <div class="flex items-center justify-between gap-2 px-2.5 py-1 rounded bg-white border border-indigo-100 text-[11px]">
              <span class="min-w-0 truncate">
                <strong class="font-mono text-indigo-800">${esc(b.item_code || b.product_code || '')}</strong>
                <span class="ml-1 text-gray-800">${esc(b.name || b.component_name || '')}</span>
                ${b.attached_in_stage ? `<span class="ml-1 text-[9px] text-gray-500">(@ ${esc(b.attached_in_stage)})</span>` : ''}
              </span>
              <span class="font-mono font-bold text-emerald-700 shrink-0">×${esc(b.quantity || '1')}</span>
            </div>`
        )
        .join('');
    };
    renderAttachedList();

    btnAttach?.addEventListener('click', async () => {
      clearErr();
      const srcId = attachSrcSel?.value || '';
      if (!srcId) {
        showErr('Select a reserved component to attach.');
        return;
      }
      const opt = attachSrcSel.selectedOptions?.[0];
      const maxQty = Number(opt?.dataset?.max || 1);
      const isTracedSrc = opt?.dataset?.traced === '1';
      const attachQty = Number(attachQtyInp?.value);
      if (!Number.isInteger(attachQty) || attachQty < 1 || (isTracedSrc && attachQty !== 1) || attachQty > maxQty + 1e-9) {
        showErr(`Attach quantity must be a positive whole number between 1 and ${fmtQty(maxQty)}.`);
        return;
      }
      btnAttach.disabled = true;
      try {
        const res = await ReservationService.attachSubcomponent(puId, stageKey, primary.id, {
          source_product_id: srcId,
          quantity: attachQty,
        });
        currentBom = Array.isArray(res.bom_components) ? res.bom_components : currentBom;
        primary.bom_components = currentBom;
        renderAttachedList();
        const rem = Number(res.remaining_source_qty ?? 0);
        if (opt) {
          if (rem <= 1e-9) {
            opt.remove();
          } else {
            opt.dataset.max = fmtQty(rem);
            opt.textContent = opt.textContent.replace(/Avail:\s*[\d.]+/, `Avail: ${fmtQty(rem)}`);
          }
        }
        toast.show(res.message || 'Sub-component attached.', 'success');
        if (attachSrcSel && attachSrcSel.options.length === 0) {
          attachSrcSel.innerHTML = '<option value="">No other reserved components in Processing</option>';
        }
        btnAttach.disabled = !(attachSrcSel?.value);
        await onAttached?.(res);
      } catch (err) {
        btnAttach.disabled = false;
        showErr(err.message || 'Failed to attach sub-component.');
      }
    });

    const showErr = (msg) => {
      if (errEl) {
        errEl.textContent = msg;
        errEl.classList.remove('hidden');
      }
      toast.show(msg, 'warning');
    };
    const clearErr = () => {
      if (errEl) errEl.classList.add('hidden');
    };
    const setBusy = (busy) => {
      [btnSave, btnFaulty, btnPass].forEach((b) => { if (b) b.disabled = busy; });
    };

    const collectCustomFields = () => {
      const imm = {};
      body.querySelectorAll('[data-cp-cf]').forEach((inp) => {
        if (inp.value.trim()) imm[inp.dataset.cpCf] = inp.value.trim();
      });
      return imm;
    };

    qtyInp?.addEventListener('input', () => {
      const val = Number(qtyInp.value) || 0;
      const rem = Math.max(0, totalReservedQty - val);
      if (remHint) remHint.innerHTML = `Remaining in Processing: <strong>${esc(fmtQty(rem))}</strong>`;
    });

    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    body.querySelectorAll('[data-cp-info]').forEach((b) =>
      b.addEventListener('click', () => this.onOpenInfo?.(b.dataset.cpInfo))
    );

    // Prevent accidental form submit on Enter
    body.querySelector('#cp-form')?.addEventListener('submit', (e) => e.preventDefault());

    // 1. SAVE — save parameters and keep in Processing
    btnSave?.addEventListener('click', async () => {
      clearErr();
      const paramValues = pForm.collectValues();
      const payload = {
        product_ids: selectedItems.map((it) => it.id),
        parameter_values: paramValues,
        immutable_fields: collectCustomFields(),
      };
      setBusy(true);
      try {
        const res = await ReservationService.saveProcessingDraft(puId, stageKey, payload);
        toast.show(res.message || 'Parameters saved in Processing.', 'success');
        this.modal.close();
        await (onSaved || onCompleted)?.(res);
      } catch (err) {
        setBusy(false);
        showErr(err.message || 'Failed to save parameters.');
      }
    });

    const executeFinish = async (verdict) => {
      clearErr();
      const paramValues = pForm.collectValues();
      const uiCheck = pForm.validateRequired();
      const missingDomain = WorkCenter.findMissingRequiredParameters(parameters, paramValues);
      if (!uiCheck.valid || missingDomain.length > 0) {
        const names = uiCheck.missing.length > 0
          ? uiCheck.missing
          : missingDomain.map((p) => p.name || p.param_key);
        showErr(`Cannot mark ${verdict}: missing mandatory parameter(s): ${names.join(', ')}`);
        return;
      }
      if (verdict === 'PASS') {
        const blockers = WorkCenter.findPassBlockers(parameters, paramValues);
        if (blockers.length > 0) {
          const details = blockers.map((b) => `${b.name} (${b.reason})`).join('; ');
          showErr(`Cannot mark PASS due to failing parameter(s): ${details}`);
          return;
        }
      }

      let defectReason = '';
      if (verdict === 'FAULTY') {
        if (faultBox && faultBox.classList.contains('hidden')) {
          faultBox.classList.remove('hidden');
          faultReasonEl?.focus();
          showErr('Enter the Fault Description above, then click Faulty again to confirm.');
          return;
        }
        defectReason = (faultReasonEl?.value || '').trim();
        if (!defectReason) {
          faultReasonEl?.focus();
          showErr('Please enter text describing the fault before moving to Faulty.');
          return;
        }
      }

      let finishQty = null;
      if (isNonTraced) {
        finishQty = Number(qtyInp?.value);
        if (!Number.isInteger(finishQty) || finishQty < 1 || finishQty > totalReservedQty + 1e-9) {
          showErr(`Quantity to Work On must be a positive whole number between 1 and ${fmtQty(totalReservedQty)}.`);
          return;
        }
      }

      const payload = {
        product_ids: selectedItems.map((it) => it.id),
        parameter_values: paramValues,
        immutable_fields: collectCustomFields(),
        verdict,
      };
      if (defectReason) payload.defect_reason = defectReason;
      if (finishQty !== null) payload.quantity = finishQty;
      const uidPref = body.querySelector('#cp-uid-prefix')?.value?.trim();
      if (uidPref) payload.uid_prefix = uidPref;

      setBusy(true);
      try {
        const res = await ReservationService.finishProcessingItems(puId, stageKey, payload);
        toast.show(res.message || (verdict === 'FAULTY' ? 'Moved to Faulty.' : 'Moved to Finished Components.'), verdict === 'FAULTY' ? 'warning' : 'success');
        this.modal.close();
        await onCompleted?.(res);
      } catch (err) {
        setBusy(false);
        showErr(err.message || 'Failed to complete component(s).');
      }
    };

    // 2. FAULTY — requires fault text + mandatory parameters, moves to Faulty
    btnFaulty?.addEventListener('click', () => executeFinish('FAULTY'));

    // 3. PASS — requires mandatory parameters, moves to Finished Components
    btnPass?.addEventListener('click', () => executeFinish('PASS'));
  }
}
