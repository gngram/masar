/**
 * FaultyDispositionModals — cohesive manager for:
 *   1. Replace Input Component (FIFO or manual swap)
 *   2. Discard Input as Faulty
 *   3. Resolve / Fix Faulty (FIX vs KEEP_FAULTY)
 *   4. Drop Faulty (modal replacing browser prompt)
 *   5. Edit Product Properties (enforces mutable_parameters & PDF controls)
 *   6. QA Inspection & Serialization (PENDING_INSPECTION items)
 */
import { GuiComponent } from './GuiComponent.js';
import { ModalDialog } from './ModalDialog.js';
import { ParameterFormView } from './ParameterFormView.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { ReservationService } from '../services/ReservationService.js';
import { toast } from './ToastNotifier.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class FaultyDispositionModals extends GuiComponent {
  constructor() {
    super(null);
    this.modal = new ModalDialog({ id: 'modal-faulty-disposition', maxWidth: 'max-w-lg', zIndex: 'z-[60]' });
  }

  render() {
    return this;
  }

  openReplaceInput({ puId, stageKey, item, availableCandidates = [], onReplaced }) {
    const code = item.item_code || item.product_code;
    const samePool = availableCandidates.filter(
      (c) =>
        String(c.id) !== String(item.id) &&
        String(c.item_code || c.product_code) === String(code) &&
        String(c.stage_key) === String(item.stage_key) &&
        c.status === 'AVAILABLE' &&
        c.inspection_status !== 'FAULTY'
    );
    this.modal.open(
      '🔄 Replace Faulty Input Component',
      `
        <form id="fd-replace-form" class="space-y-3.5 text-xs">
          <div class="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-900">
            Returning faulty: <strong>${esc(item.name || item.product_name)}</strong> (<span class="font-mono">${esc(item.uid || item.serial_number)}</span>) to <strong>${esc(item.stage_name || item.stage_key)}</strong>.
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Defect / Return Reason *</label>
            <textarea id="fd-replace-reason" required rows="2" placeholder="Describe the fault observed..." class="w-full px-3 py-2 border border-gray-300 rounded-lg"></textarea>
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Replacement Unit</label>
            <select id="fd-replace-pick" class="w-full px-3 py-2 border border-gray-300 rounded-lg bg-white">
              <option value="">Auto-select next available conforming unit (FIFO)</option>
              ${samePool.map((c) => `<option value="${esc(c.id)}">${esc(c.uid || c.serial_number)} (${esc(c.item_code)})</option>`).join('')}
            </select>
            <div class="text-[10px] text-gray-500 mt-1">${samePool.length} conforming replacement(s) currently available.</div>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold">🔄 Replace &amp; Return Faulty</button>
          </div>
        </form>`,
      { maxWidth: 'max-w-lg' }
    );
    this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    this.modal.body.querySelector('#fd-replace-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        const res = await defaultServerClient.post(
          `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/replace-input/${item.id}`,
          {
            defect_reason: document.getElementById('fd-replace-reason').value.trim(),
            replacement_product_id: document.getElementById('fd-replace-pick').value || '',
          }
        );
        toast.show(res.message || 'Input replaced.', 'success');
        this.modal.close();
        await onReplaced?.(res);
      } catch (err) {
        toast.show(err.message, 'error');
      }
    });
  }

  openDiscardInput({ puId, stageKey, item, onDiscarded }) {
    this.modal.open(
      '❌ Mark Input Component as Faulty',
      `
        <form id="fd-discard-form" class="space-y-3.5 text-xs">
          <div class="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-900">
            Return <strong>${esc(item.name || item.product_name)}</strong> (<span class="font-mono">${esc(item.uid || item.serial_number)}</span>) as FAULTY to <strong>${esc(item.stage_name || item.stage_key)}</strong>.
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Defect / Fault Reason *</label>
            <textarea id="fd-discard-reason" required rows="3" placeholder="Explain the defect..." class="w-full px-3 py-2 border border-gray-300 rounded-lg"></textarea>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" class="px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white rounded-lg font-bold">Return as Faulty</button>
          </div>
        </form>`,
      { maxWidth: 'max-w-lg' }
    );
    this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    this.modal.body.querySelector('#fd-discard-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await defaultServerClient.post(
          `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/discard-input/${item.id}`,
          { defect_reason: document.getElementById('fd-discard-reason').value.trim() }
        );
        toast.show('Component returned as faulty.', 'success');
        this.modal.close();
        await onDiscarded?.();
      } catch (err) {
        toast.show(err.message, 'error');
      }
    });
  }

  openResolveFaulty({ puId, stageKey, product, onResolved }) {
    const imm = product.immutable_fields || {};
    this.modal.open(
      '🔧 Resolve Faulty Component',
      `
        <form id="fd-resolve-form" class="space-y-3.5 text-xs">
          <div class="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-950 space-y-1">
            <div class="font-extrabold">${esc(product.product_name)} <span class="font-mono text-[11px]">(${esc(product.uid || product.serial_number)})</span></div>
            ${product.defect_reason ? `<div class="text-rose-700 font-semibold">Defect: ${esc(product.defect_reason)}</div>` : ''}
            ${imm.returned_from_stage ? `<div class="text-[10px]">Returned from ${esc(imm.returned_from_stage)} by ${esc(imm.returned_by || '—')}</div>` : ''}
          </div>
          <div class="grid grid-cols-2 gap-2">
            <label class="p-3 rounded-xl border border-emerald-300 bg-emerald-50/70 cursor-pointer flex items-center gap-2 font-bold text-emerald-900">
              <input type="radio" name="fd-res-act" value="FIX" checked class="text-emerald-600">
              <span>✅ Fix Component</span>
            </label>
            <label class="p-3 rounded-xl border border-rose-300 bg-rose-50/70 cursor-pointer flex items-center gap-2 font-bold text-rose-900">
              <input type="radio" name="fd-res-act" value="KEEP_FAULTY" class="text-rose-600">
              <span>❌ Keep as Faulty</span>
            </label>
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Rework / Disposition Notes</label>
            <textarea id="fd-resolve-notes" rows="2" placeholder="Describe rework performed or reason..." class="w-full px-3 py-2 border border-gray-300 rounded-lg"></textarea>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-bold">Submit Disposition</button>
          </div>
        </form>`,
      { maxWidth: 'max-w-lg' }
    );
    this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    this.modal.body.querySelector('#fd-resolve-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const action = this.modal.body.querySelector('input[name="fd-res-act"]:checked')?.value || 'FIX';
      try {
        await defaultServerClient.post(
          `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products/${product.id}/resolve-faulty`,
          { action, notes: document.getElementById('fd-resolve-notes').value.trim() }
        );
        toast.show(action === 'FIX' ? 'Component fixed and restored to AVAILABLE.' : 'Component confirmed as faulty.', 'success');
        this.modal.close();
        await onResolved?.();
      } catch (err) {
        toast.show(err.message, 'error');
      }
    });
  }

  openReworkFaulty({ puId, stageKey, product, onReworked }) {
    const imm = product.immutable_fields || {};
    const isNonTraced = product.is_traceable === false;
    const faultyQty = Number(imm.quantity ?? imm.Quantity ?? 1) || 1;
    const unit = imm.unit || imm.Unit || 'PCS';
    this.modal.open(
      '🔄 Move Faulty Component to Rework (Processing)',
      `
        <form id="fd-rework-form" class="space-y-3.5 text-xs">
          <div class="p-3 rounded-xl bg-indigo-50 border border-indigo-200 text-indigo-950 space-y-1">
            <div class="font-extrabold">${esc(product.product_name)} <span class="font-mono text-[11px]">(${esc(isNonTraced ? product.product_code : (product.uid || product.serial_number))})</span></div>
            ${product.defect_reason ? `<div class="text-rose-700 font-semibold">Fault: ${esc(product.defect_reason)}</div>` : ''}
            <div class="text-[11px] text-indigo-800">Moving this item to <strong>Processing</strong> lets you update parameters and re-evaluate as PASS or Faulty.</div>
          </div>
          ${isNonTraced ? `
            <div>
              <label for="fd-rework-qty" class="block font-bold text-gray-700 mb-1">Quantity to Rework * <span class="text-gray-400 font-normal">(Faulty: ${esc(faultyQty)} ${esc(unit)})</span></label>
              <input type="number" id="fd-rework-qty" step="1" min="1" inputmode="numeric" max="${esc(faultyQty)}" value="${esc(faultyQty)}" required
                     class="w-44 px-3.5 py-2 border border-gray-300 rounded-lg font-mono text-sm font-bold text-right">
            </div>` : ''}
          <div>
            <label for="fd-rework-notes" class="block font-bold text-gray-700 mb-1">Rework Notes (Optional)</label>
            <textarea id="fd-rework-notes" rows="2" placeholder="Describe planned rework action..." class="w-full px-3 py-2 border border-gray-300 rounded-lg"></textarea>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold">🔄 Move to Processing</button>
          </div>
        </form>`,
      { maxWidth: 'max-w-md' }
    );
    this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    this.modal.body.querySelector('#fd-rework-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const payload = { notes: (document.getElementById('fd-rework-notes')?.value || '').trim() };
      if (isNonTraced) {
        const q = Number(document.getElementById('fd-rework-qty')?.value);
        if (!Number.isInteger(q) || q < 1 || q > faultyQty + 1e-9) {
          toast.show(`Rework quantity must be a positive whole number between 1 and ${faultyQty}.`, 'warning');
          return;
        }
        payload.quantity = q;
      }
      try {
        const res = await ReservationService.reworkFaultyItem(puId, stageKey, product.id, payload);
        toast.show(res.message || 'Moved to Processing for rework.', 'success');
        this.modal.close();
        await onReworked?.(res);
      } catch (err) {
        toast.show(err.message || 'Failed to move to rework.', 'error');
      }
    });
  }

  openDropFaulty({ puId, stageKey, product, onDropped }) {
    this.modal.open(
      '🗑️ Drop Faulty Component',
      `
        <form id="fd-drop-form" class="space-y-3.5 text-xs">
          <div class="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 space-y-1">
            <div class="font-extrabold">${esc(product.product_name)} (${esc(product.uid || product.serial_number)})</div>
            <div>Permanently removes this faulty component from active inventory. Full audit history is preserved.</div>
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Drop / Scrap Reason</label>
            <textarea id="fd-drop-reason" rows="2" placeholder="Optional disposition notes..." class="w-full px-3 py-2 border border-gray-300 rounded-lg">${esc(product.defect_reason || '')}</textarea>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" class="px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white rounded-lg font-bold">🗑️ Confirm Drop</button>
          </div>
        </form>`,
      { maxWidth: 'max-w-md' }
    );
    this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    this.modal.body.querySelector('#fd-drop-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await defaultServerClient.post(
          `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products/${product.id}/drop`,
          { drop_reason: document.getElementById('fd-drop-reason').value.trim() || 'Dropped as faulty' }
        );
        toast.show('Component dropped permanently.', 'success');
        this.modal.close();
        await onDropped?.();
      } catch (err) {
        toast.show(err.message, 'error');
      }
    });
  }

  openEditProperties({ puId, stageKey, product, parameters = [], mutableKeys = [], onSaved }) {
    const imm = product.immutable_fields || {};
    this.modal.open(
      `✏️ Edit Properties — ${product.product_name}`,
      `
        <div class="space-y-4 text-xs">
          <div class="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-900">
            <strong>Identity is Immutable:</strong> Code <span class="font-mono font-bold">${esc(product.product_code)}</span> · UID <span class="font-mono font-bold">${esc(product.uid || product.serial_number)}</span>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label class="block font-bold text-gray-700 mb-1">Quantity</label>
              <input type="text" id="ep-qty" value="${esc(imm.quantity ?? imm.Quantity ?? '1')}" class="w-full px-3 py-1.5 border border-gray-300 rounded-lg font-mono">
            </div>
            <div>
              <label class="block font-bold text-gray-700 mb-1">Storage Location</label>
              <input type="text" id="ep-loc" value="${esc(imm.storage_location ?? imm['Storage Location'] ?? '')}" class="w-full px-3 py-1.5 border border-gray-300 rounded-lg">
            </div>
            <div>
              <label class="block font-bold text-gray-700 mb-1">Manufacturer</label>
              <input type="text" id="ep-mfg" value="${esc(imm.manufacturer ?? imm.Manufacturer ?? '')}" class="w-full px-3 py-1.5 border border-gray-300 rounded-lg">
            </div>
          </div>
          <div id="ep-params-mount"></div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="button" id="ep-save" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold">💾 Save Properties</button>
          </div>
        </div>`,
      { maxWidth: 'max-w-xl' }
    );
    const pForm = new ParameterFormView(this.modal.body.querySelector('#ep-params-mount'), {
      parameters,
      values: { ...imm, ...(product.parameter_values || {}) },
      mutableKeys: new Set(mutableKeys || []),
      puId,
      stageKey,
      productId: product.id,
    });
    pForm.render();
    this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    this.modal.body.querySelector('#ep-save')?.addEventListener('click', async () => {
      const pvals = pForm.collectValues();
      try {
        await defaultServerClient.put(
          `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products/${product.id}`,
          {
            properties: {
              quantity: document.getElementById('ep-qty').value.trim(),
              storage_location: document.getElementById('ep-loc').value.trim(),
              manufacturer: document.getElementById('ep-mfg').value.trim(),
              ...pvals,
            },
            parameter_values: pvals,
          }
        );
        toast.show('Properties updated.', 'success');
        this.modal.close();
        await onSaved?.();
      } catch (err) {
        toast.show(err.message, 'error');
      }
    });
  }

  openInspect({ puId, product, onInspected }) {
    this.modal.open(
      `🔍 QA Inspection — ${product.product_name}`,
      `
        <form id="fd-inspect-form" class="space-y-4 text-xs">
          <div class="p-3 rounded-xl bg-slate-50 border border-slate-200 font-mono text-[11px]">
            ${esc(product.product_code)} · ${esc(product.uid || product.serial_number)}
          </div>
          <div class="grid grid-cols-2 gap-2">
            <label class="p-3 rounded-xl border border-emerald-300 bg-emerald-50/70 cursor-pointer flex items-center gap-2 font-bold text-emerald-900">
              <input type="radio" name="fd-insp-verdict" value="OK" checked class="text-emerald-600">
              <span>✅ OK / Conforming</span>
            </label>
            <label class="p-3 rounded-xl border border-rose-300 bg-rose-50/70 cursor-pointer flex items-center gap-2 font-bold text-rose-900">
              <input type="radio" name="fd-insp-verdict" value="FAULTY" class="text-rose-600">
              <span>❌ FAULTY / Reject</span>
            </label>
          </div>
          <div>
            <label class="block font-bold text-gray-700 mb-1">Defect Reason (required if FAULTY)</label>
            <textarea id="fd-insp-reason" rows="2" class="w-full px-3 py-2 border border-gray-300 rounded-lg"></textarea>
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="submit" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-bold">Submit Verdict</button>
          </div>
        </form>`,
      { maxWidth: 'max-w-lg' }
    );
    this.modal.body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    this.modal.body.querySelector('#fd-inspect-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const verdict = this.modal.body.querySelector('input[name="fd-insp-verdict"]:checked')?.value || 'OK';
      const reason = document.getElementById('fd-insp-reason').value.trim();
      if (verdict === 'FAULTY' && !reason) {
        toast.show('Provide a defect reason for FAULTY verdict.', 'warning');
        return;
      }
      try {
        await defaultServerClient.post(`/auth/production-units/${puId}/inspect/${product.id}`, {
          inspection_status: verdict,
          defect_reason: reason,
        });
        toast.show(`Inspection recorded: ${verdict}`, 'success');
        this.modal.close();
        await onInspected?.();
      } catch (err) {
        toast.show(err.message, 'error');
      }
    });
  }
}
