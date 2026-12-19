/**
 * WidgetDeckView — rich 4-widget operator deck for Work Centers:
 *   1. AutoTagGeneratorWidget (server /next-id, Copy, Use in Product, syncs printer)
 *   2. TagScannerWidget (mobile detect, HID Enter, Camera button, 5-tier verification cascade)
 *   3. TagPrinterWidget (live 50x30mm ISO QR + Code128B preview, Print popup, Last Item)
 *   4. InstructionsPdfWidget (metadata, formatted size, target="_blank" slide viewer link)
 * Hidden completely when !canWork or 0 widgets enabled.
 */
import { GuiComponent } from './GuiComponent.js';
import { BarcodeRenderer } from './BarcodeRenderer.js';
import { CameraScannerModal } from './CameraScannerModal.js';
import { StateStore } from '../core/StateStore.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { toast } from './ToastNotifier.js';

export class WidgetDeckView extends GuiComponent {
  constructor(rootEl, {
    workCenter = null,
    puId = '',
    canWork = false,
    cameraModal = null,
    getContextData = null,
    onUseGeneratedTag = null,
    onOpenBom = null,
    onOpenInfo = null,
    onOpenTraceability = null,
    onQuickAddToWip = null,
    onStartWork = null,
  } = {}) {
    super(rootEl);
    this.workCenter = workCenter;
    this.puId = puId;
    this.canWork = canWork;
    this.cameraModal = cameraModal || new CameraScannerModal();
    this.getContextData = getContextData;
    this.onUseGeneratedTag = onUseGeneratedTag;
    this.onOpenBom = onOpenBom;
    this.onOpenInfo = onOpenInfo;
    this.onOpenTraceability = onOpenTraceability;
    this.onQuickAddToWip = onQuickAddToWip;
    this.onStartWork = onStartWork;
    this.currentTag = { code: '', serial: '', dateStr: new Date().toISOString().slice(0, 10) };
    this.lastScanHtml = '';
  }

  _enabledMap() {
    return this.workCenter?.enabledWidgets || this.workCenter?.enabled_widgets || {};
  }

  updatePrinterPreview({ code = '', serial = '', dateStr = '' }) {
    this.currentTag = {
      code: code || this.workCenter?.stageKey || this.workCenter?.stage_key || 'MASAR',
      serial: serial || this.currentTag.serial || 'PREVIEW-0001',
      dateStr: dateStr || new Date().toISOString().slice(0, 10),
    };
    const qrBox = this.root?.querySelector('[data-printer-qr]');
    const barBox = this.root?.querySelector('[data-printer-bar]');
    const codeEl = this.root?.querySelector('[data-printer-code]');
    const snEl = this.root?.querySelector('[data-printer-sn]');
    const dtEl = this.root?.querySelector('[data-printer-date]');
    if (qrBox) qrBox.innerHTML = BarcodeRenderer.generateQrSvg(this.currentTag.serial);
    if (barBox) barBox.innerHTML = BarcodeRenderer.generateCode128Svg(this.currentTag.serial, 28);
    if (codeEl) codeEl.textContent = this.currentTag.code;
    if (snEl) snEl.textContent = this.currentTag.serial;
    if (dtEl) dtEl.textContent = this.currentTag.dateStr;
  }

  async fetchNextTag() {
    const stageKey = this.workCenter?.stageKey || this.workCenter?.stage_key;
    try {
      const res = await defaultServerClient.get(`/auth/production-units/${this.puId}/stages/${encodeURIComponent(stageKey)}/next-id`);
      const nextTag = res.internal_component_id || res.next_id || res.uid || '';
      const disp = this.root?.querySelector('[data-autotag-value]');
      if (disp) disp.textContent = nextTag;
      this.updatePrinterPreview({ code: res.prefix || stageKey, serial: nextTag });
      return nextTag;
    } catch (err) {
      toast.show(err.message, 'error');
      return '';
    }
  }

  _runScanCascade(rawVal) {
    const q = String(rawVal || '').trim();
    const outEl = this.root?.querySelector('[data-scan-result]');
    if (!outEl) return;
    if (!q) {
      outEl.innerHTML = '';
      return;
    }
    const qLow = q.toLowerCase();
    const ctx = typeof this.getContextData === 'function' ? this.getContextData() : {};
    const avail = ctx.availableInputs || [];
    const finished = ctx.finishedProducts || [];
    const bomInputs = this.workCenter?.bomInputs || this.workCenter?.bom_inputs || [];
    const hasWip = (ctx.wipOutputs || []).length > 0;

    // 1. Upstream available inputs
    const mIn = avail.find((it) => [it.uid, it.serial_number, it.internal_component_id, it.item_code, it.id].some((v) => String(v || '').toLowerCase() === qLow));
    if (mIn) {
      this.updatePrinterPreview({ code: mIn.item_code, serial: mIn.uid || mIn.serial_number || q });
      outEl.innerHTML = `
        <div class="p-2.5 rounded-lg bg-emerald-50 border border-emerald-300 text-[11px] space-y-1.5">
          <div class="font-bold text-emerald-900">✅ Upstream Input Verified: ${this.escapeHtml(mIn.name)} (${this.escapeHtml(mIn.item_code)})</div>
          <div class="font-mono text-[10px] text-emerald-800">${this.escapeHtml(mIn.uid || mIn.serial_number)} · ${this.escapeHtml(mIn.status)}</div>
          <div class="flex flex-wrap gap-1">
            ${hasWip ? `<button type="button" data-sc-wip="${this.escapeHtml(mIn.id)}" class="px-2 py-0.5 rounded bg-indigo-600 text-white font-bold text-[10px]">➕ Add to Active Output</button>` : ''}
            <button type="button" data-sc-info="${this.escapeHtml(mIn.id)}" class="px-2 py-0.5 rounded bg-white border border-emerald-300 text-emerald-900 font-bold text-[10px]">ℹ️ Info</button>
          </div>
        </div>`;
      outEl.querySelector('[data-sc-wip]')?.addEventListener('click', () => this.onQuickAddToWip?.(mIn));
      outEl.querySelector('[data-sc-info]')?.addEventListener('click', () => this.onOpenInfo?.(mIn.id));
      return;
    }

    // 2. Configured BoM inputs
    const mBom = bomInputs.find((b) => String(b.item_code || b.component_id || '').toLowerCase() === qLow || String(b.name || '').toLowerCase().includes(qLow));
    if (mBom) {
      this.updatePrinterPreview({ code: mBom.item_code || mBom.component_id, serial: q });
      outEl.innerHTML = `<div class="p-2.5 rounded-lg bg-emerald-50 border border-emerald-300 text-[11px] font-bold text-emerald-900">✅ BoM Input Match: ${this.escapeHtml(mBom.name || mBom.item_code)}</div>`;
      return;
    }

    // 3. Finished products at this Work Center
    const mFin = finished.find((p) => [p.uid, p.serial_number, p.product_code, p.id].some((v) => String(v || '').toLowerCase() === qLow));
    if (mFin) {
      this.updatePrinterPreview({ code: mFin.product_code, serial: mFin.uid || mFin.serial_number });
      outEl.innerHTML = `
        <div class="p-2.5 rounded-lg bg-indigo-50 border border-indigo-200 text-[11px] space-y-1.5">
          <div class="font-bold text-indigo-900">📦 Finished Unit: ${this.escapeHtml(mFin.product_name)} (${this.escapeHtml(mFin.product_code)})</div>
          <div class="flex flex-wrap gap-1">
            <button type="button" data-sc-bom="${this.escapeHtml(mFin.id)}" class="px-2 py-0.5 rounded bg-indigo-600 text-white font-bold text-[10px]">🧬 BoM Explorer</button>
            <button type="button" data-sc-trace="${this.escapeHtml(mFin.id)}" class="px-2 py-0.5 rounded bg-white border border-indigo-200 text-indigo-800 font-bold text-[10px]">ℹ️ Traceability</button>
          </div>
        </div>`;
      outEl.querySelector('[data-sc-bom]')?.addEventListener('click', () => this.onOpenBom?.(mFin.id));
      outEl.querySelector('[data-sc-trace]')?.addEventListener('click', () => this.onOpenTraceability?.(mFin.id));
      return;
    }

    // 4. Fallback preview
    this.updatePrinterPreview({ code: this.workCenter?.stageKey || 'SCAN', serial: q });
    outEl.innerHTML = `<div class="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-[11px] font-semibold text-amber-900">⚠️ No local match for <span class="font-mono">${this.escapeHtml(q)}</span>. Preview updated for printing.</div>`;
  }

  render() {
    if (!this.root) return;
    this.destroy();
    const widgets = this._enabledMap();
    const at = widgets.auto_tag_generator;
    const sc = widgets.tag_scanner;
    const pr = widgets.tag_printer;
    const ip = widgets.instructions_pdf;
    const anyEnabled = this.canWork && (at?.enabled || sc?.enabled || pr?.enabled || ip?.enabled);

    if (!anyEnabled) {
      this.root.innerHTML = '';
      this.root.classList.add('hidden');
      return;
    }
    this.root.classList.remove('hidden');

    const isMobile = CameraScannerModal.isMobileDevice();
    const stageKey = this.workCenter?.stageKey || this.workCenter?.stage_key || '';
    const stageName = this.workCenter?.name || stageKey;
    const instrHref = `instructions.html?pu=${encodeURIComponent(this.puId)}&stage=${encodeURIComponent(stageKey)}`;
    const cards = [];

    if (at?.enabled) {
      cards.push(`
        <div class="bg-white border border-purple-200 rounded-2xl p-4 shadow-sm flex flex-col justify-between space-y-3 text-xs">
          <div class="flex items-center justify-between">
            <span class="font-extrabold text-purple-950">🏷️ Auto Unique Tag Gen</span>
            <span class="px-2 py-0.5 rounded-full bg-purple-50 text-purple-700 border border-purple-200 font-mono text-[9px] font-bold">${this.escapeHtml(at.prefix || 'SN-')}</span>
          </div>
          <div data-autotag-value class="p-2.5 rounded-lg bg-slate-900 text-emerald-300 font-mono text-xs font-bold text-center select-all truncate">Click Next Tag</div>
          <div class="grid grid-cols-3 gap-1.5 text-[11px] font-bold">
            <button type="button" data-at-next class="py-1.5 rounded-lg bg-purple-600 hover:bg-purple-700 text-white">🔄 Next</button>
            <button type="button" data-at-copy class="py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-800">📋 Copy</button>
            <button type="button" data-at-use class="py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white">+ Use</button>
          </div>
        </div>`);
    }

    if (sc?.enabled) {
      cards.push(`
        <div class="bg-white border border-emerald-200 rounded-2xl p-4 shadow-sm flex flex-col justify-between space-y-2.5 text-xs">
          <div class="flex items-center justify-between">
            <span class="font-extrabold text-emerald-950">📷 Tag / Barcode Scanner</span>
            <span class="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 font-mono text-[9px] font-bold">${isMobile ? 'Phone Camera' : 'USB / Camera'}</span>
          </div>
          <div class="flex gap-1.5">
            <input type="text" data-scan-input placeholder="Scan or type UID / Code..." class="flex-1 px-2.5 py-1.5 border border-emerald-300 rounded-lg font-mono text-xs">
            <button type="button" data-scan-clear class="px-2 py-1.5 rounded-lg border border-gray-200 text-gray-500 hover:bg-gray-50 font-bold">✕</button>
          </div>
          <div class="flex gap-1.5 text-[11px] font-bold">
            <button type="button" data-scan-focus class="flex-1 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white">${isMobile ? '📷 Open Camera' : '🎯 Focus Scanner'}</button>
            <button type="button" data-scan-cam class="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white" title="Launch Camera Scanner">📷</button>
          </div>
          <div data-scan-result></div>
        </div>`);
    }

    if (pr?.enabled) {
      const ser = this.currentTag.serial || `${stageKey}-READY`;
      const code = this.currentTag.code || stageKey;
      cards.push(`
        <div class="bg-white border border-indigo-200 rounded-2xl p-4 shadow-sm flex flex-col justify-between space-y-2.5 text-xs">
          <div class="flex items-center justify-between">
            <span class="font-extrabold text-indigo-950">🖨️ Print Tag / Label</span>
            <span class="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200 font-mono text-[9px] font-bold">Thermal 50×30</span>
          </div>
          <div class="border border-slate-900 rounded-lg p-2 bg-white space-y-1.5">
            <div class="flex items-center gap-2">
              <div data-printer-qr class="w-12 h-12 shrink-0">${BarcodeRenderer.generateQrSvg(ser)}</div>
              <div class="min-w-0 font-mono text-[9px] leading-tight">
                <div data-printer-code class="font-black text-slate-900 text-[10px] truncate">${this.escapeHtml(code)}</div>
                <div data-printer-sn class="font-bold text-slate-700 truncate">${this.escapeHtml(ser)}</div>
                <div class="flex items-center gap-1 mt-0.5">
                  <span data-printer-date class="text-slate-500">${this.escapeHtml(this.currentTag.dateStr)}</span>
                  <span class="px-1 rounded bg-emerald-100 text-emerald-800 font-bold">QA OK</span>
                </div>
              </div>
            </div>
            <div data-printer-bar class="w-full h-6">${BarcodeRenderer.generateCode128Svg(ser, 24)}</div>
          </div>
          <div class="flex gap-1.5 text-[11px] font-bold">
            <button type="button" data-print-go class="flex-1 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white">🖨️ Print Sticker Tag</button>
            <button type="button" data-print-last class="px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-800">Last Item</button>
          </div>
        </div>`);
    }

    if (ip?.enabled) {
      const hasPdf = Boolean(ip.has_pdf);
      cards.push(`
        <div class="bg-white border border-sky-200 rounded-2xl p-4 shadow-sm flex flex-col justify-between space-y-3 text-xs">
          <div class="flex items-center justify-between">
            <span class="font-extrabold text-sky-950">📄 ${this.escapeHtml(ip.title || 'Workstation Instructions')}</span>
            <span class="px-2 py-0.5 rounded-full bg-sky-50 text-sky-700 border border-sky-200 font-mono text-[9px] font-bold">SOP PDF</span>
          </div>
          ${hasPdf
            ? `<div class="p-2.5 rounded-lg bg-sky-50 border border-sky-100 text-[11px]">
                 <div class="font-bold text-sky-900 truncate">📎 ${this.escapeHtml(ip.filename || 'instructions.pdf')}</div>
                 <div class="text-[10px] text-sky-700 mt-0.5">${StateStore.formatBytes(ip.size_bytes)}</div>
               </div>`
            : `<div class="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-[11px] text-amber-900 italic">No instructions PDF uploaded yet.</div>`}
          <a href="${hasPdf ? instrHref : '#'}" ${hasPdf ? 'target="_blank" rel="noopener"' : ''}
             class="py-2 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-center font-bold text-[11px] ${hasPdf ? '' : 'opacity-50 pointer-events-none'}">
            📖 Open Instructions ↗
          </a>
        </div>`);
    }

    this.root.innerHTML = `<div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">${cards.join('')}</div>`;

    if (at?.enabled) this.fetchNextTag();

    this.on(this.root.querySelector('[data-at-next]'), 'click', () => this.fetchNextTag());
    this.on(this.root.querySelector('[data-at-copy]'), 'click', async () => {
      const val = this.root.querySelector('[data-autotag-value]')?.textContent?.trim() || '';
      if (!val || val === 'Click Next Tag') return;
      try {
        await navigator.clipboard.writeText(val);
        toast.show(`Copied ${val}`, 'success');
      } catch {
        toast.show('Select and copy manually.', 'info');
      }
    });
    this.on(this.root.querySelector('[data-at-use]'), 'click', async () => {
      let val = this.root.querySelector('[data-autotag-value]')?.textContent?.trim() || '';
      if (!val || val === 'Click Next Tag') val = await this.fetchNextTag();
      if (val && typeof this.onUseGeneratedTag === 'function') this.onUseGeneratedTag(val);
    });

    const scanInp = this.root.querySelector('[data-scan-input]');
    this.on(scanInp, 'input', () => this._runScanCascade(scanInp.value));
    this.on(scanInp, 'keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); this._runScanCascade(scanInp.value); }
    });
    this.on(this.root.querySelector('[data-scan-clear]'), 'click', () => {
      if (scanInp) scanInp.value = '';
      this._runScanCascade('');
      scanInp?.focus();
    });
    const launchCam = () => this.cameraModal.start((decoded) => {
      if (scanInp) scanInp.value = decoded;
      this._runScanCascade(decoded);
    });
    this.on(this.root.querySelector('[data-scan-cam]'), 'click', launchCam);
    this.on(this.root.querySelector('[data-scan-focus]'), 'click', () => {
      if (isMobile) launchCam();
      else scanInp?.focus();
    });

    this.on(this.root.querySelector('[data-print-go]'), 'click', () => {
      BarcodeRenderer.printThermalLabel({
        code: this.currentTag.code || stageKey,
        serial: this.currentTag.serial || stageKey,
        stageName,
        dateStr: this.currentTag.dateStr,
        includeQr: pr?.include_qr !== false,
        includeBarcode: true,
      });
    });
    this.on(this.root.querySelector('[data-print-last]'), 'click', () => {
      const ctx = typeof this.getContextData === 'function' ? this.getContextData() : {};
      const last = (ctx.finishedProducts || [])[0];
      if (!last) {
        toast.show('No finished item yet to print.', 'info');
        return;
      }
      this.updatePrinterPreview({ code: last.product_code, serial: last.uid || last.serial_number });
      BarcodeRenderer.printThermalLabel({
        code: last.product_code,
        serial: last.uid || last.serial_number,
        stageName,
        dateStr: new Date().toISOString().slice(0, 10),
        includeQr: pr?.include_qr !== false,
        includeBarcode: true,
      });
    });
  }
}
