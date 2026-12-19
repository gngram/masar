/**
 * RecordOutputModal — 2-step wizard for Add Product (Master BoM intake) and Work on Reserved inputs.
 * Step 1: Filterable picker (1-click for BoM, or Reserve/Release/Faulty/Multi-select for downstream)
 * Step 2: Entry form (Selected Inputs tree w/ bulk qty + Info/Replace/Faulty, output selector,
 *         server-time UID preview, non-traceable 3-field form, ParameterFormView, custom fields).
 */
import { GuiComponent } from './GuiComponent.js';
import { ModalDialog } from './ModalDialog.js';
import { ParameterFormView } from './ParameterFormView.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { toast } from './ToastNotifier.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class RecordOutputModal extends GuiComponent {
  constructor({ onOpenInfo = null, onReplaceInput = null, onDiscardInput = null } = {}) {
    super(null);
    this.modal = new ModalDialog({ id: 'modal-add-stage-product', maxWidth: 'max-w-2xl' });
    this.onOpenInfo = onOpenInfo;
    this.onReplaceInput = onReplaceInput;
    this.onDiscardInput = onDiscardInput;
  }

  render() {
    return this;
  }

  open({
    puId,
    stage,
    inputSource = 'BOM',
    availableInputs = [],
    parameters = [],
    preselectedItems = null,
    prefillTag = '',
    onCreated = null,
    onRefreshInputs = null,
  }) {
    const state = {
      step: preselectedItems && preselectedItems.length > 0 ? 2 : 1,
      search: '',
      selected: preselectedItems ? [...preselectedItems] : [],
      available: [...availableInputs],
      isWorkingOnReserved: Boolean(preselectedItems && preselectedItems.length > 0 && inputSource !== 'BOM'),
      uidPreview: prefillTag || '',
      uidPrefix: '',
    };

    const renderStep = () => {
      const stageKey = stage.stage_key;
      const customFields = Array.isArray(stage.custom_fields) ? stage.custom_fields : [];
      const outputItems = Array.isArray(stage.output_items) ? stage.output_items : [];

      if (state.step === 1) {
        const q = state.search.trim().toLowerCase();
        const filtered = q
          ? state.available.filter((it) =>
              `${it.name || it.product_name || ''} ${it.item_code || it.product_code || ''} ${it.uid || it.serial_number || ''} ${it.internal_component_id || ''} ${it.category || ''} ${it.stage_name || ''}`
                .toLowerCase()
                .includes(q)
            )
          : state.available;

        const listHtml = filtered.length === 0
          ? `<div class="p-8 text-center text-xs text-gray-400 italic">No matching input components available.</div>`
          : inputSource === 'BOM'
            ? filtered
                .map(
                  (it, i) => `
                <button type="button" data-pick-bom="${i}" class="w-full px-3.5 py-2.5 rounded-xl border border-gray-200 hover:border-indigo-400 hover:bg-indigo-50/50 flex items-center justify-between gap-2 text-left text-xs">
                  <div class="min-w-0">
                    <div class="flex items-center gap-1.5 flex-wrap">
                      <span class="font-mono text-[10px] font-bold px-1.5 py-0.2 rounded bg-slate-100 text-slate-700">${esc(it.item_code || it.component_id)}</span>
                      <span class="font-bold text-gray-900 truncate">${esc(it.name || it.component_name)}</span>
                      <span class="text-[9px] px-1.5 rounded-full border font-bold ${it.is_traceable !== false ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-amber-50 text-amber-800 border-amber-200'}">
                        ${it.is_traceable !== false ? '🔒 Traceable' : '📦 Non-Traceable'}
                      </span>
                    </div>
                    <div class="text-[10px] text-gray-500 mt-0.5">${esc(it.category || 'General')} · ${esc(it.unit || 'PCS')}${it.manufacturer ? ` · ${esc(it.manufacturer)}` : ''}</div>
                  </div>
                  <span class="text-indigo-700 font-bold shrink-0">Select →</span>
                </button>`
                )
                .join('')
            : filtered
                .map((it) => {
                  const sel = state.selected.some((s) => String(s.id) === String(it.id));
                  return `
                    <div class="p-3 rounded-xl border ${sel ? 'border-indigo-400 bg-indigo-50/50' : 'border-gray-200 bg-white'} flex flex-wrap items-center justify-between gap-2 text-xs">
                      <label class="flex items-center gap-2 min-w-0 flex-1 ${it.reserved_by_me ? 'cursor-pointer' : ''}">
                        ${it.reserved_by_me ? `<input type="checkbox" data-ds-check="${esc(it.id)}" ${sel ? 'checked' : ''} class="rounded text-indigo-600">` : ''}
                        <div class="min-w-0">
                          <div class="flex items-center gap-1.5 flex-wrap">
                            <span class="font-mono text-[10px] font-bold px-1.5 rounded bg-slate-100 text-slate-700">${esc(it.item_code)}</span>
                            <span class="font-bold text-gray-900 truncate">${esc(it.name)}</span>
                            <span class="font-mono text-[10px] text-indigo-700">${it.is_traceable !== false ? esc(it.uid || it.serial_number) : `📦 Qty ${esc(it.quantity)}`}</span>
                          </div>
                          <div class="text-[10px] text-gray-500">From ${esc(it.stage_name || it.stage_key)} · ${esc(it.status)}</div>
                        </div>
                      </label>
                      <div class="flex items-center gap-1 shrink-0">
                        <button type="button" data-ds-info="${esc(it.id)}" class="px-2 py-1 rounded bg-slate-100 text-slate-700 text-[10px] font-bold">ℹ️</button>
                        ${it.can_reserve ? `<button type="button" data-ds-res="${esc(it.id)}" class="px-2 py-1 rounded bg-indigo-600 text-white text-[10px] font-bold">🔒 Reserve</button>` : ''}
                        ${it.reserved_by_me ? `
                          <button type="button" data-ds-faulty="${esc(it.id)}" class="px-2 py-1 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[10px] font-bold">❌</button>
                          <button type="button" data-ds-rel="${esc(it.id)}" class="px-2 py-1 rounded border border-gray-300 text-gray-600 text-[10px] font-bold">Release</button>` : ''}
                        ${it.status === 'RESERVED' && !it.reserved_by_me ? `<span class="text-[10px] text-amber-700 font-bold">By ${esc(it.reserved_by_name || 'other')}</span>` : ''}
                      </div>
                    </div>`;
                })
                .join('');

        this.modal.open(
          `+ Select Input Component — ${stage.name}`,
          `
            <div class="space-y-3 text-xs">
              <div class="flex items-center justify-between gap-2">
                <span class="px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200 font-bold text-[10px]">
                  ${inputSource === 'BOM' ? 'Master BoM (First Operational Unit)' : 'Inputs from Source Work Center(s)'}
                </span>
                <span class="text-[10px] text-gray-400 font-mono">Showing ${filtered.length} of ${state.available.length}</span>
              </div>
              <input type="text" id="ro-picker-search" value="${esc(state.search)}" placeholder="Filter by name, code, UID, category..." class="w-full px-3 py-2 border border-gray-300 rounded-lg">
              <div class="max-h-72 overflow-y-auto space-y-1.5 pr-1">${listHtml}</div>
              ${inputSource !== 'BOM' ? `
                <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
                  <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
                  <button type="button" id="ro-btn-continue" ${state.selected.length === 0 ? 'disabled' : ''} class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold disabled:opacity-40">
                    Continue with Selected (${state.selected.length}) →
                  </button>
                </div>` : ''}
            </div>`,
          { maxWidth: 'max-w-2xl' }
        );

        const body = this.modal.body;
        const srch = body.querySelector('#ro-picker-search');
        srch?.addEventListener('input', () => {
          state.search = srch.value;
          renderStep();
          const nf = this.modal.body.querySelector('#ro-picker-search');
          if (nf) { nf.focus(); nf.setSelectionRange(nf.value.length, nf.value.length); }
        });
        body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
        body.querySelectorAll('[data-pick-bom]').forEach((b) => {
          b.addEventListener('click', () => {
            const chosen = filtered[Number(b.dataset.pickBom)];
            state.selected = [chosen];
            state.uidPrefix = chosen.item_code || chosen.component_id || stageKey;
            state.step = 2;
            renderStep();
          });
        });
        body.querySelectorAll('[data-ds-check]').forEach((cb) => {
          cb.addEventListener('change', () => {
            const item = state.available.find((x) => String(x.id) === cb.dataset.dsCheck);
            if (!item) return;
            if (cb.checked) {
              if (!state.selected.some((s) => String(s.id) === String(item.id))) state.selected.push(item);
            } else {
              state.selected = state.selected.filter((s) => String(s.id) !== String(item.id));
            }
            renderStep();
          });
        });
        body.querySelectorAll('[data-ds-info]').forEach((b) => b.addEventListener('click', () => this.onOpenInfo?.(b.dataset.dsInfo)));
        body.querySelectorAll('[data-ds-res]').forEach((b) => b.addEventListener('click', async () => {
          try {
            await defaultServerClient.post(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/reserve/${b.dataset.dsRes}`, {});
            toast.show('Reserved.', 'success');
            const fresh = await onRefreshInputs?.();
            if (fresh) state.available = fresh;
            renderStep();
          } catch (err) { toast.show(err.message, 'error'); }
        }));
        body.querySelectorAll('[data-ds-rel]').forEach((b) => b.addEventListener('click', async () => {
          try {
            await defaultServerClient.post(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/release/${b.dataset.dsRel}`, {});
            toast.show('Released.', 'info');
            state.selected = state.selected.filter((s) => String(s.id) !== b.dataset.dsRel);
            const fresh = await onRefreshInputs?.();
            if (fresh) state.available = fresh;
            renderStep();
          } catch (err) { toast.show(err.message, 'error'); }
        }));
        body.querySelectorAll('[data-ds-faulty]').forEach((b) => b.addEventListener('click', () => {
          const item = state.available.find((x) => String(x.id) === b.dataset.dsFaulty);
          if (item) this.onDiscardInput?.(item, async () => {
            const fresh = await onRefreshInputs?.();
            if (fresh) state.available = fresh;
            renderStep();
          });
        }));
        body.querySelector('#ro-btn-continue')?.addEventListener('click', () => {
          state.isWorkingOnReserved = true;
          state.step = 2;
          renderStep();
        });
        return;
      }

      // STEP 2: Entry Form
      const primary = state.selected[0] || {};
      const isNonTraced = primary.is_traceable === false;
      const isPassThrough = state.isWorkingOnReserved && state.selected.length === 1 && !isNonTraced;
      const pCode = primary.item_code || primary.component_id || primary.product_code || '';
      const pName = primary.name || primary.component_name || primary.product_name || pCode;
      if (!state.uidPrefix) state.uidPrefix = pCode || stageKey;

      const selectedChipsHtml = state.selected
        .map(
          (it, idx) => `
          <div class="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-lg bg-slate-50 border border-gray-200 text-xs">
            <div class="min-w-0">
              <span class="font-mono text-[10px] font-bold text-indigo-800">${esc(it.item_code || it.component_id)}</span>
              <span class="font-bold text-gray-900 ml-1">${esc(it.name || it.component_name)}</span>
              ${it.uid ? `<span class="font-mono text-[10px] text-emerald-700 ml-1">🆔 ${esc(it.uid)}</span>` : ''}
            </div>
            <div class="flex items-center gap-1.5">
              ${state.isWorkingOnReserved && it.is_traceable === false ? `
                <span class="text-[10px] text-gray-500 font-bold">Use:</span>
                <input type="number" step="any" min="0.01" max="${esc(it.quantity)}" value="${esc(it.quantity || '1')}" data-use-qty-idx="${idx}" class="w-16 px-1.5 py-0.5 border border-gray-300 rounded font-mono text-[11px] text-right">
                <span class="text-[10px] text-gray-400">/ ${esc(it.quantity)}</span>` : ''}
              ${state.isWorkingOnReserved ? `
                <button type="button" data-sel-info="${esc(it.id)}" class="px-1.5 py-0.5 rounded bg-white border border-gray-200 text-[10px] font-bold">ℹ️</button>
                <button type="button" data-sel-rep="${idx}" class="px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px] font-bold">🔄 Replace</button>
                <button type="button" data-sel-faulty="${idx}" class="px-1.5 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[10px] font-bold">❌</button>` : ''}
            </div>
          </div>`
        )
        .join('');

      const customFieldsHtml = customFields
        .map((cf) => {
          const k = typeof cf === 'string' ? cf : (cf.key || cf.name);
          const lbl = typeof cf === 'string' ? cf : (cf.label || cf.name || k);
          return `<div><label class="block font-bold text-gray-700 mb-1">${esc(lbl)}</label>
                    <input type="text" data-ro-cf="${esc(k)}" class="w-full px-3 py-1.5 border border-gray-300 rounded-lg"></div>`;
        })
        .join('');

      this.modal.open(
        `Record Output — ${stage.name}`,
        `
          <form id="ro-entry-form" class="space-y-4 text-xs">
            <div class="flex items-center justify-between gap-2">
              <button type="button" id="ro-btn-back" class="text-xs font-bold text-indigo-700 hover:underline">← Change Input</button>
              <span class="text-[10px] font-mono text-gray-500">${state.selected.length} input(s) selected</span>
            </div>

            <div class="space-y-1.5">${selectedChipsHtml}</div>

            ${outputItems.length > 0 ? `
              <div>
                <label class="block font-bold text-gray-700 mb-1">Output Product</label>
                <select id="ro-out-choice" class="w-full px-3 py-2 border border-purple-200 bg-purple-50/40 rounded-lg">
                  <option value="">Keep Selected Input (${esc(pName)} — ${esc(pCode)})</option>
                  ${outputItems.map((o) => `<option value="${esc(o.item_code)}" data-name="${esc(o.name)}">${esc(o.name)} (${esc(o.item_code)})</option>`).join('')}
                </select>
              </div>` : ''}

            ${!isNonTraced && !isPassThrough ? `
              <div class="p-3.5 rounded-xl bg-indigo-50/60 border border-indigo-200 space-y-2">
                <div class="flex items-center justify-between">
                  <span class="font-bold text-indigo-950">🆔 Server-Time Unique ID (UID)</span>
                  <button type="button" id="ro-sync-uid" class="text-[10px] font-bold text-indigo-700 hover:underline">↻ Sync Server Time</button>
                </div>
                <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <input type="text" id="ro-uid-prefix" value="${esc(state.uidPrefix)}" placeholder="Prefix" class="px-3 py-1.5 border border-indigo-200 rounded-lg bg-white font-mono uppercase">
                  <input type="text" id="ro-serial" value="${esc(state.uidPreview)}" placeholder="Auto-generated if empty" class="px-3 py-1.5 border border-indigo-200 rounded-lg bg-white font-mono">
                </div>
              </div>` : ''}

            ${isNonTraced && !state.isWorkingOnReserved ? `
              <div class="p-3.5 rounded-xl bg-amber-50 border border-amber-200 space-y-2.5">
                <div class="font-bold text-amber-950">📦 Non-Traceable Bulk Lot Intake</div>
                <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <input type="text" id="ro-nt-batch" required placeholder="Batch / Lot *" class="px-3 py-1.5 bg-white border border-amber-300 rounded-lg font-mono">
                  <input type="text" id="ro-nt-po" required placeholder="PO Number *" class="px-3 py-1.5 bg-white border border-amber-300 rounded-lg font-mono">
                  <input type="number" step="any" min="0.01" id="ro-nt-qty" required placeholder="Quantity *" value="1" class="px-3 py-1.5 bg-white border border-amber-300 rounded-lg font-mono">
                </div>
              </div>` : ''}

            ${!state.isWorkingOnReserved && !isNonTraced ? `
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <input type="text" id="ro-meta-loc" placeholder="Storage Location" class="px-3 py-1.5 border border-gray-300 rounded-lg">
                <input type="text" id="ro-meta-mfg" value="${esc(primary.manufacturer || '')}" placeholder="Manufacturer / Vendor" class="px-3 py-1.5 border border-gray-300 rounded-lg">
                <input type="text" id="ro-meta-po" placeholder="PO Number" class="px-3 py-1.5 border border-gray-300 rounded-lg font-mono">
              </div>` : ''}

            <div id="ro-params-mount"></div>
            ${customFieldsHtml ? `<div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">${customFieldsHtml}</div>` : ''}

            <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
              <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
              <button type="submit" id="ro-btn-save" class="px-5 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-bold shadow-sm">💾 Save Output</button>
            </div>
          </form>`,
        { maxWidth: 'max-w-2xl' }
      );

      const body = this.modal.body;
      const filteredParams = isNonTraced && !state.isWorkingOnReserved
        ? []
        : parameters.filter((p) => {
            const k = p.param_key;
            if (isNonTraced && ['batch_lot', 'po_number', 'quantity', 'serial_number', 'internal_component_id'].includes(k)) return false;
            return true;
          });
      const initialVals = {};
      if (state.isWorkingOnReserved && primary.parameter_values) {
        Object.assign(initialVals, primary.parameter_values);
      }
      if (prefillTag && !initialVals.internal_component_id) {
        initialVals.internal_component_id = prefillTag;
      }

      const pForm = new ParameterFormView(body.querySelector('#ro-params-mount'), {
        parameters: filteredParams,
        values: initialVals,
        puId,
        stageKey,
      });
      pForm.render();

      const syncUid = async () => {
        const pref = (body.querySelector('#ro-uid-prefix')?.value || pCode).trim().toUpperCase();
        try {
          const res = await defaultServerClient.get(
            `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/next-id?product_code=${encodeURIComponent(pCode)}&prefix=${encodeURIComponent(pref)}`
          );
          const serEl = body.querySelector('#ro-serial');
          if (serEl) serEl.value = res.uid || res.next_id || '';
          state.uidPreview = res.uid || '';
        } catch { /* ignore */ }
      };
      if (!isNonTraced && !isPassThrough && !state.uidPreview) syncUid();
      body.querySelector('#ro-sync-uid')?.addEventListener('click', syncUid);

      body.querySelector('#ro-btn-back')?.addEventListener('click', () => {
        state.step = 1;
        renderStep();
      });
      body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
      body.querySelectorAll('[data-sel-info]').forEach((b) => b.addEventListener('click', () => this.onOpenInfo?.(b.dataset.selInfo)));
      body.querySelectorAll('[data-sel-rep]').forEach((b) => b.addEventListener('click', () => {
        const idx = Number(b.dataset.selRep);
        this.onReplaceInput?.(state.selected[idx], state.available, async (res) => {
          if (res?.replacement) state.selected[idx] = res.replacement;
          const fresh = await onRefreshInputs?.();
          if (fresh) state.available = fresh;
          renderStep();
        });
      }));
      body.querySelectorAll('[data-sel-faulty]').forEach((b) => b.addEventListener('click', () => {
        const idx = Number(b.dataset.selFaulty);
        this.onDiscardInput?.(state.selected[idx], async () => {
          state.selected.splice(idx, 1);
          const fresh = await onRefreshInputs?.();
          if (fresh) state.available = fresh;
          if (state.selected.length === 0) state.step = 1;
          renderStep();
        });
      }));

      body.querySelector('#ro-entry-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const check = pForm.validateRequired();
        if (!check.valid) {
          toast.show(`Missing required parameter(s): ${check.missing.join(', ')}`, 'warning');
          return;
        }
        const outSel = body.querySelector('#ro-out-choice');
        const outCode = outSel?.value || pCode;
        const outName = outSel?.value ? (outSel.selectedOptions[0]?.dataset?.name || outCode) : pName;
        const imm = { is_traceable: !isNonTraced };
        body.querySelectorAll('[data-ro-cf]').forEach((inp) => {
          if (inp.value.trim()) imm[inp.dataset.roCf] = inp.value.trim();
        });

        let qty = 1;
        if (isNonTraced && !state.isWorkingOnReserved) {
          imm.batch_lot = body.querySelector('#ro-nt-batch').value.trim();
          imm.po_number = body.querySelector('#ro-nt-po').value.trim();
          qty = Number(body.querySelector('#ro-nt-qty').value) || 1;
          imm.quantity = String(qty);
          imm.Quantity = String(qty);
        } else if (!state.isWorkingOnReserved) {
          const loc = body.querySelector('#ro-meta-loc')?.value?.trim();
          const mfg = body.querySelector('#ro-meta-mfg')?.value?.trim();
          const po = body.querySelector('#ro-meta-po')?.value?.trim();
          if (loc) imm.storage_location = loc;
          if (mfg) imm.manufacturer = mfg;
          if (po) imm.po_number = po;
        }

        const bomPayload = state.isWorkingOnReserved
          ? state.selected.map((it, idx) => {
              const qInp = body.querySelector(`[data-use-qty-idx="${idx}"]`);
              return {
                source_product_id: it.id,
                item_code: it.item_code,
                name: it.name,
                serial_number: it.uid || it.serial_number,
                source_stage_key: it.stage_key,
                source_type: 'PREVIOUS_STAGE',
                is_traceable: it.is_traceable !== false,
                consume_quantity: qInp ? Number(qInp.value) || 1 : (it.is_traceable === false ? Number(it.quantity) || 1 : 1),
              };
            })
          : [];

        const btn = body.querySelector('#ro-btn-save');
        btn.disabled = true;
        btn.textContent = 'Saving...';
        try {
          await defaultServerClient.post(
            `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products`,
            {
              product_code: outCode,
              product_name: outName,
              serial_number: body.querySelector('#ro-serial')?.value?.trim() || '',
              uid_prefix: body.querySelector('#ro-uid-prefix')?.value?.trim().toUpperCase() || '',
              is_traceable: !isNonTraced,
              quantity: qty,
              immutable_fields: imm,
              parameter_values: check.values,
              reserved_product_ids: state.isWorkingOnReserved ? state.selected.map((s) => s.id) : [],
              bom_components: bomPayload,
            }
          );
          toast.show(`Recorded '${outName}'.`, 'success');
          this.modal.close();
          await onCreated?.();
        } catch (err) {
          toast.show(err.message, 'error');
        } finally {
          btn.disabled = false;
          btn.textContent = '💾 Save Output';
        }
      });
    };

    renderStep();
  }
}
