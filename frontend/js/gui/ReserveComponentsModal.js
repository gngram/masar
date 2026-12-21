/**
 * ReserveComponentsModal — quantity-only reservation modal opened by "▶ Start Work"
 * on pass-through Work Centers (no output defined) and on the very first Work Center.
 *
 * Groups available upstream components by `(item_code, source_stage_key)` so operators
 * only enter desired quantities — never individual UIDs — when reserving into Processing.
 */
import { GuiComponent } from './GuiComponent.js';
import { ModalDialog } from './ModalDialog.js';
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

function fmtQty(num) {
  const n = Number(num);
  if (!Number.isFinite(n)) return '0';
  if (Math.abs(n - Math.round(n)) < 1e-9) return String(Math.round(n));
  return Number(n.toFixed(4)).toString();
}

export class ReserveComponentsModal extends GuiComponent {
  constructor() {
    super(null);
    this.modal = new ModalDialog({ id: 'modal-reserve-components', maxWidth: 'max-w-2xl' });
  }

  render() {
    return this;
  }

  /**
   * Build grouped rows `{ key, item_code, name, unit, is_traceable, source_stage_key, source_name, available_qty, is_bom }`.
   */
  _buildGroups(availableInputs, isFirstWorkCenter) {
    if (isFirstWorkCenter) {
      return (availableInputs || []).map((it) => {
        const code = it.item_code || it.component_id || '';
        return {
          key: `BOM::${code.toUpperCase()}`,
          item_code: code,
          name: it.name || it.component_name || code,
          unit: it.unit || 'PCS',
          category: it.category || '',
          is_traceable: it.is_traceable !== false,
          source_stage_key: '',
          source_name: 'Master BoM',
          available_qty: null, // Unbounded intake from Master BoM
          is_bom: true,
        };
      });
    }

    const map = new Map();
    (availableInputs || []).forEach((it) => {
      if (it.status !== 'AVAILABLE' || it.inspection_status === 'FAULTY') return;
      const code = it.item_code || it.product_code || '';
      const srcKey = String(it.stage_key || '').toUpperCase();
      const key = `${srcKey}::${code.toUpperCase()}`;
      const isTr = it.is_traceable !== false;
      const qtyNum = isTr ? 1 : (Number(it.quantity) || 0);
      if (!map.has(key)) {
        map.set(key, {
          key,
          item_code: code,
          name: it.name || it.product_name || code,
          unit: it.unit || 'PCS',
          category: it.category || '',
          is_traceable: isTr,
          source_stage_key: srcKey,
          source_name: it.stage_name || srcKey,
          available_qty: 0,
          is_bom: false,
        });
      }
      map.get(key).available_qty += qtyNum;
    });
    return Array.from(map.values()).sort((a, b) => a.name.localeCompare(b.name));
  }

  open({
    puId,
    stage,
    isFirstWorkCenter = false,
    availableInputs = [],
    onReserved = null,
  }) {
    const groups = this._buildGroups(availableInputs, isFirstWorkCenter);
    const quantities = new Map(); // key -> string value
    let search = '';
    let submitting = false;

    const renderBody = () => {
      const q = search.trim().toLowerCase();
      const filtered = q
        ? groups.filter((g) => `${g.name} ${g.item_code} ${g.source_name} ${g.category}`.toLowerCase().includes(q))
        : groups;

      const selectedEntries = [];
      let totalSelectedQty = 0;
      groups.forEach((g) => {
        const raw = quantities.get(g.key);
        const val = Number(raw);
        if (Number.isFinite(val) && val > 0) {
          selectedEntries.push({ group: g, qty: val });
          totalSelectedQty += val;
        }
      });

      const rowsHtml = filtered.length === 0
        ? `<tr><td colspan="4" class="p-8 text-center text-xs text-gray-400 italic">
             ${groups.length === 0
               ? (isFirstWorkCenter
                   ? 'No Master BoM input components configured for this Work Center.'
                   : 'No available components in upstream source Work Center(s).')
               : 'No matching components found.'}
           </td></tr>`
        : filtered
            .map((g) => {
              const curVal = quantities.get(g.key) ?? '';
              const maxAttr = g.available_qty !== null ? `max="${esc(fmtQty(g.available_qty))}"` : '';
              const active = Number(curVal) > 0;
              return `
                <tr class="border-b border-gray-100 text-xs ${active ? 'bg-indigo-50/50' : 'hover:bg-slate-50'}">
                  <td class="px-3.5 py-2.5">
                    <div class="font-bold text-gray-900">${esc(g.name)}</div>
                    <div class="flex items-center gap-1.5 mt-0.5 flex-wrap">
                      <span class="font-mono text-[10px] font-bold px-1.5 rounded bg-slate-100 text-slate-700">${esc(g.item_code)}</span>
                      <span class="text-[9px] px-1.5 rounded-full border font-bold ${g.is_traceable ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-amber-50 text-amber-800 border-amber-200'}">
                        ${g.is_traceable ? '🔒 Traceable' : '📦 Non-Traceable'}
                      </span>
                    </div>
                  </td>
                  <td class="px-3 py-2.5 text-[11px] text-gray-600">${esc(g.source_name)}</td>
                  <td class="px-3 py-2.5 font-mono font-bold text-gray-700">
                    ${g.available_qty !== null
                      ? `<span class="text-emerald-700">${esc(fmtQty(g.available_qty))}</span> <span class="text-[10px] text-gray-400 font-normal">${esc(g.unit)}</span>`
                      : `<span class="text-indigo-700 text-[10px] font-sans font-bold">Master BoM</span>`}
                  </td>
                  <td class="px-3.5 py-2.5 text-right whitespace-nowrap">
                    <div class="inline-flex items-center gap-1.5">
                      <input type="number" min="0" ${maxAttr} step="1" inputmode="numeric"
                             value="${esc(curVal)}"
                             placeholder="0"
                             data-res-qty-key="${esc(g.key)}"
                             class="w-28 px-2.5 py-1.5 border ${active ? 'border-indigo-400 bg-white' : 'border-gray-300 bg-white'} rounded-lg font-mono text-sm font-semibold text-right focus:ring-2 focus:ring-indigo-500 focus:outline-none">
                      <span class="text-[10px] text-gray-400 w-7 text-left">${esc(g.unit)}</span>
                    </div>
                  </td>
                </tr>`;
            })
            .join('');

      this.modal.open(
        `▶ Start Work — Reserve Components (${stage.name})`,
        `
          <form id="rcm-form" class="space-y-4 text-xs">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200 font-bold text-[10px]">
                ${isFirstWorkCenter ? 'Master BoM Inputs (First Work Center)' : 'Available Stock from Upstream Source Work Center(s)'}
              </span>
              <span class="text-[10px] text-gray-500">Enter quantities to move into your <strong>Processing</strong> queue.</span>
            </div>

            <input type="text" id="rcm-search" value="${esc(search)}" placeholder="Filter components by name, code, or source..." class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:outline-none">

            <div class="border border-gray-200 rounded-xl overflow-hidden max-h-80 overflow-y-auto">
              <table class="w-full text-left border-collapse">
                <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500 sticky top-0">
                  <tr>
                    <th class="px-3.5 py-2">Component</th>
                    <th class="px-3 py-2">Source</th>
                    <th class="px-3 py-2">Available</th>
                    <th class="px-3.5 py-2 text-right">Reserve Qty</th>
                  </tr>
                </thead>
                <tbody>${rowsHtml}</tbody>
              </table>
            </div>

            <div class="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-gray-100">
              <div class="text-[11px] font-semibold text-gray-600">
                Selected: <strong class="text-indigo-700">${selectedEntries.length}</strong> component type(s) · Total Qty: <strong class="font-mono text-indigo-700">${esc(fmtQty(totalSelectedQty))}</strong>
              </div>
              <div class="flex items-center gap-2">
                <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600 hover:bg-gray-50">Cancel</button>
                <button type="submit" id="rcm-submit" ${selectedEntries.length === 0 || submitting ? 'disabled' : ''}
                        class="px-5 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold shadow-sm disabled:opacity-40 disabled:cursor-not-allowed">
                  ${submitting ? 'Reserving...' : '🔒 Reserve to Processing'}
                </button>
              </div>
            </div>
          </form>`,
        { maxWidth: 'max-w-2xl' }
      );

      const body = this.modal.body;
      const srchEl = body.querySelector('#rcm-search');
      srchEl?.addEventListener('input', () => {
        search = srchEl.value;
        renderBody();
        const nf = this.modal.body.querySelector('#rcm-search');
        if (nf) { nf.focus(); nf.setSelectionRange(nf.value.length, nf.value.length); }
      });

      body.querySelectorAll('[data-res-qty-key]').forEach((inp) => {
        inp.addEventListener('input', () => {
          const k = inp.dataset.resQtyKey;
          quantities.set(k, inp.value);
          // Update summary + submit button state without losing input focus
          let cnt = 0;
          let tot = 0;
          groups.forEach((g) => {
            const v = Number(quantities.get(g.key));
            if (Number.isFinite(v) && v > 0) { cnt++; tot += v; }
          });
          const btn = body.querySelector('#rcm-submit');
          if (btn) btn.disabled = cnt === 0 || submitting;
          const summaryDiv = body.querySelector('#rcm-form > div:last-child > div:first-child');
          if (summaryDiv) {
            summaryDiv.innerHTML = `Selected: <strong class="text-indigo-700">${cnt}</strong> component type(s) · Total Qty: <strong class="font-mono text-indigo-700">${esc(fmtQty(tot))}</strong>`;
          }
        });
      });

      body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());

      body.querySelector('#rcm-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (submitting) return;
        const payloadItems = [];
        for (const g of groups) {
          const raw = quantities.get(g.key);
          const val = Number(raw);
          if (!Number.isFinite(val) || val <= 0) continue;
          if (g.is_traceable && Math.abs(val - Math.round(val)) > 1e-9) {
            toast.show(`Traceable component '${g.name}' requires a whole number quantity.`, 'warning');
            return;
          }
          if (g.available_qty !== null && val > g.available_qty + 1e-9) {
            toast.show(`Requested quantity (${fmtQty(val)}) exceeds available (${fmtQty(g.available_qty)}) for '${g.name}'.`, 'warning');
            return;
          }
          payloadItems.push({
            item_code: g.item_code,
            source_stage_key: g.source_stage_key,
            quantity: val,
          });
        }
        if (payloadItems.length === 0) {
          toast.show('Enter a quantity greater than 0 for at least one component.', 'warning');
          return;
        }
        submitting = true;
        const btn = body.querySelector('#rcm-submit');
        if (btn) { btn.disabled = true; btn.textContent = 'Reserving...'; }
        try {
          const res = await ReservationService.reserveByQuantity(puId, stage.stage_key, payloadItems);
          toast.show(res.message || 'Components reserved into Processing.', 'success');
          this.modal.close();
          await onReserved?.(res);
        } catch (err) {
          submitting = false;
          if (btn) { btn.disabled = false; btn.textContent = '🔒 Reserve to Processing'; }
          toast.show(err.message || 'Failed to reserve components.', 'error');
        }
      });
    };

    renderBody();
  }
}
