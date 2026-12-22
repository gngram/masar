/**
 * ComponentInspectorModal — cohesive modal suite for:
 *   1. Component Info & Sub-Component Tree overlay (z-[60], Back history stack, aggregated all_pdf_attachments)
 *   2. Component Traceability Lifecycle (3-step view)
 *   3. Carried-Forward Parameters Ledger
 */
import { GuiComponent } from './GuiComponent.js';
import { ModalDialog } from './ModalDialog.js';
import { ParameterFormView } from './ParameterFormView.js';
import { StateStore } from '../core/StateStore.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { defaultFileManager } from '../core/FileManager.js';
import { toast } from './ToastNotifier.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class ComponentInspectorModal extends GuiComponent {
  constructor() {
    super(null);
    this.infoModal = new ModalDialog({
      id: 'modal-input-component-info',
      maxWidth: 'max-w-3xl',
      zIndex: 'z-[60]',
      headerClass: 'bg-slate-900 text-white',
      closeBtnClass: 'text-slate-300 hover:text-white',
    });
    this.traceModal = new ModalDialog({
      id: 'modal-component-traceability',
      maxWidth: 'max-w-2xl',
      headerClass: 'bg-gradient-to-r from-slate-900 to-indigo-950 text-white',
      closeBtnClass: 'text-slate-300 hover:text-white',
    });
    this.ledgerModal = new ModalDialog({
      id: 'modal-params-ledger',
      maxWidth: 'max-w-3xl',
    });
    this._history = [];
  }

  render() {
    return this;
  }

  async openComponentInfo(puId, productId, { push = false } = {}) {
    if (!push) this._history = [];
    this._history.push(productId);
    try {
      const res = await defaultServerClient.get(`/auth/production-units/${puId}/products/${encodeURIComponent(productId)}/bom`);
      const p = res.product || {};
      const allPdfs = Array.isArray(res.all_pdf_attachments) ? res.all_pdf_attachments : [];
      const subs = Array.isArray(res.sub_components) ? res.sub_components : (res.bom || []);
      const merged = { ...(p.immutable_fields || {}), ...(p.parameter_values || {}) };
      const skipKeys = new Set(['is_traceable', 'faulty_resolution_history', 'consumptions']);
      const paramRows = Object.entries(merged)
        .filter(([k]) => !skipKeys.has(k))
        .map(([k, raw]) => {
          const val = raw && typeof raw === 'object' ? raw.value : raw;
          const pdf = ParameterFormView.parsePdfRef(val);
          const vHtml = pdf
            ? `<button type="button" data-ci-pdf="${esc(pdf.id)}" data-ci-name="${esc(pdf.filename)}" class="px-1.5 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[10px] font-bold">📄 ${esc(pdf.filename)}</button>`
            : esc(ParameterFormView.formatDisplayValue(raw));
          return `<tr class="border-b border-gray-100 text-xs">
                    <td class="px-3 py-1.5 font-mono text-[11px] font-bold text-slate-700">${esc(k)}</td>
                    <td class="px-3 py-1.5 text-gray-900">${vHtml}</td>
                  </tr>`;
        })
        .join('');

      const pdfsHtml = allPdfs.length === 0
        ? ''
        : `<div class="p-3.5 rounded-xl bg-rose-50/60 border border-rose-200 space-y-2">
             <div class="text-[11px] font-extrabold uppercase tracking-wider text-rose-900">📎 Aggregated PDF Documents (${allPdfs.length})</div>
             <div class="space-y-1.5">
               ${allPdfs.map((a) => `
                 <div class="flex flex-wrap items-center justify-between gap-2 p-2 rounded-lg bg-white border border-rose-200 text-xs">
                   <div class="min-w-0">
                     <div class="font-bold text-gray-900 truncate">📄 ${esc(a.filename)}</div>
                     <div class="text-[10px] text-gray-500 font-mono">${esc(a.param_key || '')}${a.source_product_code ? ` · ${esc(a.source_product_code)}` : ''}${a.source_stage_name ? ` (${esc(a.source_stage_name)})` : ''}</div>
                   </div>
                   <div class="flex items-center gap-1 shrink-0">
                     <button type="button" data-ci-pdf="${esc(a.id)}" data-ci-name="${esc(a.filename)}" class="px-2 py-1 rounded bg-rose-50 hover:bg-rose-100 text-rose-800 text-[10px] font-bold">View</button>
                     <button type="button" data-ci-pdf-dl="${esc(a.id)}" data-ci-name="${esc(a.filename)}" class="px-2 py-1 rounded bg-slate-100 hover:bg-slate-200 text-slate-800 text-[10px] font-bold">⬇</button>
                   </div>
                 </div>`).join('')}
             </div>
           </div>`;

      const renderSub = (list, depth = 0) => list.length === 0 ? '' : list.map((n) => `
        <div class="${depth > 0 ? 'ml-5 border-l-2 border-indigo-100 pl-3' : ''} space-y-1.5">
          <div class="flex flex-wrap items-center justify-between gap-2 p-2 rounded-lg bg-slate-50 border border-gray-200 text-xs">
            <div class="min-w-0">
              <span class="font-mono text-[10px] font-bold text-indigo-800">${esc(n.item_code)}</span>
              <span class="font-bold text-gray-900 ml-1">${esc(n.name || n.component_name || n.item_code)}</span>
              ${n.uid ? `<span class="font-mono text-[10px] text-emerald-700 ml-1.5">🆔 ${esc(n.uid)}</span>` : `<span class="text-[10px] text-amber-700 ml-1.5">Qty ${esc(n.quantity)}</span>`}
            </div>
            ${n.source_product_id ? `<button type="button" data-ci-drill="${esc(n.source_product_id)}" class="px-2 py-0.5 rounded bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 text-[10px] font-bold">ℹ️ Info</button>` : ''}
          </div>
          ${renderSub(n.children || [], depth + 1)}
        </div>`).join('');

      this.infoModal.open(
        `ℹ️ ${p.product_name || p.product_code || 'Component Info'}`,
        `
          <div class="space-y-4 text-xs">
            ${this._history.length > 1 ? `<button type="button" id="ci-btn-back" class="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 font-bold text-slate-700">← Back</button>` : ''}
            <div class="p-4 rounded-xl bg-slate-50 border border-slate-200 flex flex-wrap items-center justify-between gap-3">
              <div>
                <div class="text-sm font-extrabold text-gray-900">${esc(p.product_name)}</div>
                <div class="font-mono text-[11px] text-indigo-700 font-bold">${esc(p.product_code)} · ${esc(p.uid || p.serial_number || '')}</div>
                <div class="text-[10px] text-gray-500 mt-0.5">Origin: ${esc(p.component_origin || '—')} · By ${esc(p.created_by || '—')} on ${StateStore.formatDateTime(p.created_at)}</div>
              </div>
              <span class="px-2.5 py-1 rounded-full text-[10px] font-bold ${StateStore.isProductFaulty(p) ? 'bg-rose-50 text-rose-700 border border-rose-200' : 'bg-emerald-50 text-emerald-700 border border-emerald-200'}">
                ${esc(p.status || 'AVAILABLE')} / ${esc(p.inspection_status || 'OK')}
              </span>
            </div>
            ${p.defect_reason ? `<div class="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 font-semibold">Defect: ${esc(p.defect_reason)}</div>` : ''}
            ${pdfsHtml}
            <div class="space-y-1.5">
              <div class="text-[11px] font-extrabold uppercase tracking-wider text-gray-500">All Recorded Parameters</div>
              <div class="border border-gray-200 rounded-xl overflow-hidden max-h-56 overflow-y-auto">
                <table class="w-full text-left border-collapse">
                  <tbody>${paramRows || '<tr><td class="p-3 text-gray-400 italic">No parameters recorded.</td></tr>'}</tbody>
                </table>
              </div>
            </div>
            <div class="space-y-1.5">
              <div class="text-[11px] font-extrabold uppercase tracking-wider text-gray-500">Constituent Sub-Components (${subs.length})</div>
              <div class="space-y-1.5">${subs.length > 0 ? renderSub(subs) : '<div class="text-gray-400 italic">None linked.</div>'}</div>
            </div>
          </div>`,
        { subtitle: `${p.stage_name || p.stage_key || ''}` }
      );

      const body = this.infoModal.body;
      body.querySelector('#ci-btn-back')?.addEventListener('click', () => {
        this._history.pop();
        const prev = this._history.pop();
        if (prev) this.openComponentInfo(puId, prev, { push: true });
      });
      body.querySelectorAll('[data-ci-pdf]').forEach((b) => b.addEventListener('click', () => defaultFileManager.openParameterPdf(puId, b.dataset.ciPdf, b.dataset.ciName, false)));
      body.querySelectorAll('[data-ci-pdf-dl]').forEach((b) => b.addEventListener('click', () => defaultFileManager.openParameterPdf(puId, b.dataset.ciPdfDl, b.dataset.ciName, true)));
      body.querySelectorAll('[data-ci-drill]').forEach((b) => b.addEventListener('click', () => this.openComponentInfo(puId, b.dataset.ciDrill, { push: true })));
    } catch (err) {
      toast.show(`Failed to load component info: ${err.message}`, 'error');
    }
  }

  async openTraceabilityLifecycle(puId, idOrSerial) {
    try {
      const res = await defaultServerClient.get(`/auth/production-units/${puId}/products/${encodeURIComponent(idOrSerial)}`);
      const p = res.product || res.data || res;
      const imm = p.immutable_fields || {};
      const pv = p.parameter_values || {};
      const pRows = Object.entries(pv)
        .map(([k, raw]) => {
          const pdf = ParameterFormView.parsePdfRef(raw);
          const vHtml = pdf
            ? `<button type="button" data-tr-pdf="${esc(pdf.id)}" data-tr-name="${esc(pdf.filename)}" class="px-1.5 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[10px] font-bold">📄 ${esc(pdf.filename)}</button>`
            : esc(ParameterFormView.formatDisplayValue(raw));
          return `<tr class="border-b border-gray-100 text-xs"><td class="px-3 py-1.5 font-mono text-[11px] font-bold">${esc(k)}</td><td class="px-3 py-1.5">${vHtml}</td></tr>`;
        })
        .join('');

      this.traceModal.open(
        `🔗 Traceability — ${p.uid || p.serial_number}`,
        `
          <div class="space-y-4 text-xs">
            <div class="p-4 rounded-xl bg-slate-900 text-white">
              <div class="text-sm font-extrabold">${esc(p.product_name)}</div>
              <div class="font-mono text-[11px] text-emerald-300 mt-0.5">${esc(p.product_code)} · ${esc(p.uid || p.serial_number)}</div>
            </div>
            <div class="p-4 rounded-xl bg-blue-50/60 border border-blue-200 space-y-1">
              <div class="font-extrabold text-blue-950">1. Inbound Procurement &amp; Receipt</div>
              <div class="text-slate-700">PO: <strong class="font-mono">${esc(imm.po_number || '—')}</strong> · Batch: <strong class="font-mono">${esc(imm.batch_lot || '—')}</strong> · Vendor: <strong>${esc(imm.manufacturer || imm.Manufacturer || '—')}</strong></div>
              <div class="text-[10px] text-slate-500">Registered by ${esc(p.created_by || '—')} on ${StateStore.formatDateTime(p.created_at)}</div>
            </div>
            <div class="p-4 rounded-xl bg-emerald-50/60 border border-emerald-200 space-y-2">
              <div class="flex items-center justify-between">
                <span class="font-extrabold text-emerald-950">2. QA Verification &amp; Parameters</span>
                <span class="px-2 py-0.5 rounded-full text-[10px] font-bold ${StateStore.isProductFaulty(p) ? 'bg-rose-100 text-rose-800' : 'bg-emerald-100 text-emerald-800'}">${esc(p.inspection_status || 'OK')}</span>
              </div>
              ${p.defect_reason ? `<div class="text-rose-700 font-semibold">${esc(p.defect_reason)}</div>` : ''}
              <div class="bg-white rounded-lg border border-emerald-100 overflow-hidden">
                <table class="w-full text-left"><tbody>${pRows || '<tr><td class="p-2.5 text-gray-400 italic">No parameters recorded.</td></tr>'}</tbody></table>
              </div>
            </div>
            <div class="p-3.5 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-between">
              <span class="text-slate-600">3. Current Location: <strong>${esc(imm.storage_location || imm['Storage Location'] || '—')}</strong></span>
              <span class="font-mono font-bold text-indigo-700">Stage: ${esc(p.stage_key)}</span>
            </div>
            ${Array.isArray(imm.faulty_resolution_history) && imm.faulty_resolution_history.length > 0 ? `
              <div class="p-4 rounded-xl bg-amber-50/60 border border-amber-200 space-y-2">
                <div class="font-extrabold text-amber-950">4. Lifecycle &amp; Rework Timeline (${imm.faulty_resolution_history.length} event(s))</div>
                <ol class="space-y-1.5">
                  ${imm.faulty_resolution_history.map((ev, idx) => `
                    <li class="px-2.5 py-1.5 rounded-lg bg-white border border-amber-100 text-[11px] flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span class="font-mono text-[10px] font-bold text-slate-500 mr-1.5">#${idx + 1}</span>
                        <span class="px-1.5 py-0.5 rounded font-mono text-[10px] font-bold ${ev.action === 'FAULTY' ? 'bg-rose-100 text-rose-800' : (ev.action === 'PASS' ? 'bg-emerald-100 text-emerald-800' : 'bg-indigo-100 text-indigo-800')}">${esc(ev.action || 'EVENT')}</span>
                        <span class="font-mono text-[10px] text-slate-600 ml-1">${esc(ev.stage_key || '')}</span>
                        ${ev.notes ? `<span class="text-slate-700 ml-1.5">— ${esc(ev.notes)}</span>` : ''}
                      </div>
                      <span class="text-[10px] text-slate-500 font-mono">${esc(ev.resolved_by || '—')} · ${StateStore.formatDateTime(ev.resolved_at)}</span>
                    </li>`).join('')}
                </ol>
              </div>` : ''}
          </div>`,
        { subtitle: p.product_code }
      );
      this.traceModal.body?.querySelectorAll('[data-tr-pdf]').forEach((b) => {
        b.addEventListener('click', () => defaultFileManager.openParameterPdf(puId, b.dataset.trPdf, b.dataset.trName, false));
      });
    } catch (err) {
      toast.show(`Traceability lookup failed: ${err.message}`, 'error');
    }
  }

  openParamsLedger(puId, product) {
    const pv = product?.parameter_values || {};
    const entries = Object.entries(pv);
    const rowsHtml = entries.length === 0
      ? `<tr><td colspan="5" class="p-6 text-center text-xs text-gray-400 italic">No parameters recorded for this component.</td></tr>`
      : entries
          .map(([k, raw]) => {
            const val = raw && typeof raw === 'object' ? raw.value : raw;
            const unit = raw && typeof raw === 'object' ? (raw.unit || '') : '';
            const stage = raw && typeof raw === 'object' ? (raw.stage_key || product.stage_key) : product.stage_key;
            const by = raw && typeof raw === 'object' ? (raw.recorded_by || product.created_by) : product.created_by;
            const at = raw && typeof raw === 'object' ? raw.recorded_at : product.created_at;
            const pdf = ParameterFormView.parsePdfRef(val);
            const vHtml = pdf
              ? `<button type="button" data-pl-pdf="${esc(pdf.id)}" data-pl-name="${esc(pdf.filename)}" class="px-2 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[10px] font-bold">📄 ${esc(pdf.filename)}</button>`
              : esc(ParameterFormView.formatDisplayValue(val, unit));
            return `
              <tr class="border-b border-gray-100 text-xs">
                <td class="px-3 py-2 font-bold text-gray-900">${esc(k.replace(/_/g, ' '))}</td>
                <td class="px-3 py-2 font-mono text-[10px] text-indigo-700">${esc(k)}</td>
                <td class="px-3 py-2 font-mono font-bold">${vHtml}</td>
                <td class="px-3 py-2 font-mono text-[10px] text-gray-600">${esc(stage || '—')}</td>
                <td class="px-3 py-2 text-[10px] text-gray-500">${esc(by || '—')} · ${StateStore.formatDate(at)}</td>
              </tr>`;
          })
          .join('');

    this.ledgerModal.open(
      `📊 Parameters Ledger — ${product.product_name}`,
      `
        <div class="border border-gray-200 rounded-xl overflow-hidden">
          <table class="w-full text-left border-collapse">
            <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase text-gray-500">
              <tr>
                <th class="px-3 py-2">Parameter</th>
                <th class="px-3 py-2">Key</th>
                <th class="px-3 py-2">Value</th>
                <th class="px-3 py-2">Stage</th>
                <th class="px-3 py-2">Recorded</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>`,
      { subtitle: `${product.product_code} · ${product.uid || product.serial_number}` }
    );
    this.ledgerModal.body?.querySelectorAll('[data-pl-pdf]').forEach((b) => {
      b.addEventListener('click', () => defaultFileManager.openParameterPdf(puId, b.dataset.plPdf, b.dataset.plName, false));
    });
  }
}
