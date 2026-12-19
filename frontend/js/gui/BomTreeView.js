/**
 * BomTreeView — recursive read-only BoM traceability tree + stacked BomExplorerModal.
 */
import { GuiComponent } from './GuiComponent.js';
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

export class BomTreeView extends GuiComponent {
  constructor(rootEl, { nodes = [], puId = '', title = 'Bill of Materials Traceability Tree' } = {}) {
    super(rootEl);
    this.nodes = Array.isArray(nodes) ? nodes : [];
    this.puId = puId;
    this.title = title;
  }

  _renderNodes(nodes, depth = 0) {
    if (!Array.isArray(nodes) || nodes.length === 0) return '';
    return `<ul class="${depth > 0 ? 'ml-5 border-l-2 border-indigo-100 pl-3 mt-1.5 space-y-1.5' : 'space-y-2'}">
      ${nodes
        .map((n) => {
          const isTr = n.is_traceable !== false;
          const uid = n.uid || n.serial_number || n.allocated_serial_number || '';
          const pdfs = Array.isArray(n.pdf_attachments) ? n.pdf_attachments : [];
          const pdfHtml = pdfs
            .map(
              (a) => `<button type="button" data-bt-pdf="${esc(a.id)}" data-bt-pdf-name="${esc(a.filename)}"
                        class="px-1.5 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[9px] font-bold">📄 ${esc(a.filename)}</button>`
            )
            .join('');
          return `<li class="p-2.5 bg-slate-50 border border-slate-200 rounded-lg text-xs">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2 min-w-0">
                <span class="font-mono font-bold text-indigo-800">${esc(n.item_code)}</span>
                <span class="font-semibold text-gray-900 truncate">${esc(n.name || n.component_name || n.item_code)}</span>
                <span class="px-1.5 py-0.5 rounded text-[9px] font-bold ${isTr ? 'bg-indigo-100 text-indigo-800' : 'bg-amber-100 text-amber-800'}">
                  ${isTr ? 'TRACED' : `LOT ×${esc(n.quantity || '1')}`}
                </span>
              </div>
              <div class="text-[10px] font-mono text-gray-500 flex items-center gap-1.5">
                ${uid ? `<span class="text-emerald-700 font-bold">${esc(uid)}</span>` : ''}
                <span>${esc(n.source_stage_name || n.source_stage_key || 'Master BoM')}</span>
                ${pdfHtml}
              </div>
            </div>
            ${this._renderNodes(n.children || [], depth + 1)}
          </li>`;
        })
        .join('')}
    </ul>`;
  }

  render() {
    if (!this.root) return;
    this.destroy();
    this.root.innerHTML =
      this.nodes.length === 0
        ? `<div class="p-4 text-xs text-gray-400 italic text-center bg-slate-50 rounded-xl border border-dashed border-gray-200">No sub-components linked.</div>`
        : `<div class="space-y-2">
             <h4 class="text-xs font-bold uppercase tracking-wider text-gray-500">${esc(this.title)}</h4>
             ${this._renderNodes(this.nodes, 0)}
           </div>`;
    this.root.querySelectorAll('[data-bt-pdf]').forEach((b) => {
      this.on(b, 'click', () => defaultFileManager.openParameterPdf(this.puId, b.dataset.btPdf, b.dataset.btPdfName, false));
    });
  }

  /**
   * Open a stacked overlapping BoM Explorer window showing stage_history & sub_components.
   */
  static async openExplorerWindow(puId, productId) {
    let stackRoot = document.getElementById('bom-explorer-windows-root');
    if (!stackRoot) {
      stackRoot = document.createElement('div');
      stackRoot.id = 'bom-explorer-windows-root';
      document.body.appendChild(stackRoot);
    }

    try {
      const res = await defaultServerClient.get(`/auth/production-units/${puId}/products/${encodeURIComponent(productId)}/bom`);
      const p = res.product || {};
      const history = Array.isArray(res.stage_history) ? res.stage_history : [];
      const subs = Array.isArray(res.sub_components) ? res.sub_components : (res.bom || []);
      const winIndex = stackRoot.children.length;
      const offsetX = Math.min(winIndex * 18, 90);
      const offsetY = Math.min(winIndex * 14, 70);
      const zIdx = 50 + winIndex * 5;

      const wrap = document.createElement('div');
      wrap.className = 'fixed inset-0 bg-black/40 backdrop-blur-[1px] flex items-center justify-center p-4';
      wrap.style.zIndex = String(zIdx);

      const historyHtml = history.length === 0
        ? `<div class="text-xs text-gray-400 italic">No stage history recorded.</div>`
        : history
            .map((h, i) => {
              const params = Array.isArray(h.parameters) && h.parameters.length > 0
                ? h.parameters
                : Object.entries(h.parameter_values || {}).map(([k, v]) => ({ key: k, label: k.replace(/_/g, ' '), unit: '', value: typeof v === 'object' ? v.value : v }));
              const paramCards = params
                .map((pr) => {
                  const pdf = ParameterFormView.parsePdfRef(pr.value);
                  const valHtml = pdf
                    ? `<button type="button" data-exp-pdf="${esc(pdf.id)}" data-exp-pdf-name="${esc(pdf.filename)}" class="px-1.5 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[10px] font-bold">📄 ${esc(pdf.filename)}</button>`
                    : `<span class="font-mono font-bold text-gray-900">${esc(ParameterFormView.formatDisplayValue(pr.value, pr.unit))}</span>`;
                  return `<div class="p-2 rounded-lg bg-slate-50 border border-slate-200 text-[11px]">
                            <div class="text-[9px] font-bold uppercase text-gray-400">${esc(pr.label || pr.key)}</div>
                            <div class="mt-0.5 truncate">${valHtml}</div>
                          </div>`;
                })
                .join('');
              return `
                <div class="p-3.5 rounded-xl border border-gray-200 bg-white space-y-2">
                  <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div class="font-extrabold text-gray-900">${i + 1}. ${esc(h.stage_name || h.stage_key)} <span class="font-mono text-[10px] text-gray-500">(${esc(h.stage_key)})</span></div>
                    <div class="flex items-center gap-1.5">
                      <span class="px-2 py-0.5 rounded-full text-[9px] font-bold ${h.inspection_status === 'FAULTY' ? 'bg-rose-50 text-rose-700 border border-rose-200' : 'bg-emerald-50 text-emerald-700 border border-emerald-200'}">${esc(h.inspection_status || 'OK')}</span>
                      <span class="text-[10px] text-gray-400">${esc(h.created_by || h.recorded_by || '—')} · ${StateStore.formatDate(h.created_at)}</span>
                    </div>
                  </div>
                  ${h.defect_reason ? `<div class="p-2 rounded bg-rose-50 border border-rose-200 text-[11px] text-rose-800 font-semibold">${esc(h.defect_reason)}</div>` : ''}
                  ${paramCards ? `<div class="grid grid-cols-1 sm:grid-cols-2 gap-2">${paramCards}</div>` : '<div class="text-[11px] text-gray-400 italic">No parameters recorded at this stage.</div>'}
                </div>`;
            })
            .join('');

      const subsHtml = subs.length === 0
        ? `<div class="text-xs text-gray-400 italic p-3 bg-slate-50 rounded-xl border border-dashed border-gray-200">No constituent sub-components.</div>`
        : subs
            .map((s) => {
              const uid = s.uid || s.serial_number || '';
              return `
                <div class="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-xl bg-slate-50 border border-gray-200 text-xs">
                  <div class="min-w-0">
                    <div class="flex items-center gap-1.5 flex-wrap">
                      <span class="font-mono text-[10px] font-bold px-1.5 rounded bg-indigo-50 text-indigo-800 border border-indigo-200">${esc(s.item_code)}</span>
                      <span class="font-bold text-gray-900">${esc(s.name || s.component_name || s.item_code)}</span>
                      <span class="text-[9px] font-bold px-1.5 rounded-full ${s.is_traceable !== false ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800'}">${s.is_traceable !== false ? 'TRACED' : `QTY ${esc(s.quantity)}`}</span>
                    </div>
                    <div class="text-[10px] text-gray-500 mt-0.5 font-mono">${uid ? `🆔 ${esc(uid)} · ` : ''}From ${esc(s.source_stage_name || s.source_stage_key || 'Master BoM')}</div>
                  </div>
                  ${s.source_product_id ? `<button type="button" data-exp-drill="${esc(s.source_product_id)}" class="px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[10px] font-bold">🧬 BoM Explorer ↗</button>` : ''}
                </div>`;
            })
            .join('');

      wrap.innerHTML = `
        <div class="bg-white rounded-2xl max-w-3xl w-full shadow-2xl border border-gray-200 max-h-[88vh] overflow-y-auto"
             style="transform: translate(${offsetX}px, ${offsetY}px);">
          <div class="sticky top-0 z-10 px-6 py-4 bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 text-white rounded-t-2xl flex items-center justify-between gap-3">
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <span class="px-2 py-0.5 rounded bg-teal-400/20 text-teal-200 border border-teal-400/30 text-[10px] font-mono font-bold">Window #${winIndex + 1}</span>
                <h3 class="text-sm font-extrabold truncate">🧬 ${esc(p.product_name || p.product_code)}</h3>
              </div>
              <div class="text-[11px] font-mono text-slate-300 mt-0.5">${esc(p.product_code)} · ${esc(p.uid || p.serial_number || '')}</div>
            </div>
            <div class="flex items-center gap-2 shrink-0">
              ${winIndex > 0 ? `<button type="button" data-exp-close-all class="px-2.5 py-1 rounded bg-white/10 hover:bg-white/20 text-[11px] font-bold">Close All (${winIndex + 1})</button>` : ''}
              <button type="button" data-exp-close class="text-slate-300 hover:text-white font-bold text-lg px-1">✕</button>
            </div>
          </div>
          <div class="p-5 space-y-5">
            <div class="space-y-2">
              <h4 class="text-xs font-extrabold uppercase tracking-wider text-gray-500">1. Data Recorded Across Stages (${history.length})</h4>
              <div class="space-y-2.5">${historyHtml}</div>
            </div>
            <div class="space-y-2">
              <h4 class="text-xs font-extrabold uppercase tracking-wider text-gray-500">2. Component BoM — Sub-Components (${subs.length})</h4>
              <div class="space-y-2">${subsHtml}</div>
            </div>
          </div>
        </div>`;

      wrap.querySelector('[data-exp-close]')?.addEventListener('click', () => wrap.remove());
      wrap.querySelector('[data-exp-close-all]')?.addEventListener('click', () => { stackRoot.innerHTML = ''; });
      wrap.addEventListener('click', (e) => { if (e.target === wrap) wrap.remove(); });
      wrap.querySelectorAll('[data-exp-pdf]').forEach((b) => {
        b.addEventListener('click', () => defaultFileManager.openParameterPdf(puId, b.dataset.expPdf, b.dataset.expPdfName, false));
      });
      wrap.querySelectorAll('[data-exp-drill]').forEach((b) => {
        b.addEventListener('click', () => BomTreeView.openExplorerWindow(puId, b.dataset.expDrill));
      });

      stackRoot.appendChild(wrap);
    } catch (err) {
      toast.show(`Failed to open BoM Explorer: ${err.message}`, 'error');
    }
  }
}
