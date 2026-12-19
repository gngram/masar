/**
 * WidgetConfigDeckView — 2x2 operational widget configuration panel for WorkUnitEditorView.
 * Driven by WidgetRegistry (tag_printer, auto_tag_generator, tag_scanner, instructions_pdf).
 */
import { GuiComponent } from './GuiComponent.js';
import { WidgetRegistry } from '../domain/Widgets.js';
import { StateStore } from '../core/StateStore.js';
import { defaultFileManager } from '../core/FileManager.js';
import { toast } from './ToastNotifier.js';

export class WidgetConfigDeckView extends GuiComponent {
  constructor(rootEl, { puId = '', stageId = '', stageKey = '', widgets = {}, onStageUpdated = null } = {}) {
    super(rootEl);
    this.puId = puId;
    this.stageId = stageId;
    this.stageKey = stageKey;
    this.config = WidgetRegistry.normalizeMap(widgets, stageKey);
    this.pendingPdfFile = null;
    this.onStageUpdated = onStageUpdated;
  }

  getPendingPdfFile() {
    return this.pendingPdfFile;
  }

  getInstructionsMeta() {
    return {
      title: this.config.instructions_pdf?.title || 'Workstation Instructions',
      enabled: Boolean(this.config.instructions_pdf?.enabled),
    };
  }

  collectConfig(stageKeyOverride = '') {
    const key = stageKeyOverride || this.stageKey || 'UID';
    const r = this.root;
    if (!r) return WidgetRegistry.normalizeMap(this.config, key);

    const printer = {
      enabled: Boolean(r.querySelector('#wcfg-printer-enabled')?.checked),
      label_size: r.querySelector('#wcfg-printer-size')?.value || 'standard_sticker',
      include_qr: Boolean(r.querySelector('#wcfg-printer-qr')?.checked),
      include_barcode: true,
    };
    const autoTag = {
      enabled: Boolean(r.querySelector('#wcfg-autotag-enabled')?.checked),
      prefix: (r.querySelector('#wcfg-autotag-prefix')?.value || '').trim().toUpperCase() || `${key.slice(0, 3)}-`,
      digits: Math.max(3, Math.min(10, Number(r.querySelector('#wcfg-autotag-digits')?.value) || 5)),
      include_date: Boolean(r.querySelector('#wcfg-autotag-date')?.checked),
    };
    const scanner = {
      enabled: Boolean(r.querySelector('#wcfg-scanner-enabled')?.checked),
      verify_against_bom: Boolean(r.querySelector('#wcfg-scanner-bom')?.checked),
    };
    const instr = {
      ...(this.config.instructions_pdf || {}),
      enabled: Boolean(r.querySelector('#wcfg-instr-enabled')?.checked),
      title: (r.querySelector('#wcfg-instr-title')?.value || 'Workstation Instructions').trim().slice(0, 120),
    };
    this.config = {
      tag_printer: printer,
      auto_tag_generator: autoTag,
      tag_scanner: scanner,
      instructions_pdf: instr,
    };
    return this.config;
  }

  _updateActiveCount() {
    const badge = this.root?.querySelector('[data-wcfg-active-count]');
    if (!badge) return;
    const count = ['tag_printer', 'auto_tag_generator', 'tag_scanner', 'instructions_pdf'].filter(
      (k) => Boolean(this.root.querySelector(`#wcfg-${k === 'tag_printer' ? 'printer' : k === 'auto_tag_generator' ? 'autotag' : k === 'tag_scanner' ? 'scanner' : 'instr'}-enabled`)?.checked)
    ).length;
    badge.textContent = `${count} Widget${count === 1 ? '' : 's'} Active`;
  }

  render() {
    if (!this.root) return;
    this.destroy();
    const tp = this.config.tag_printer || {};
    const at = this.config.auto_tag_generator || {};
    const ts = this.config.tag_scanner || {};
    const ip = this.config.instructions_pdf || {};
    const activeCount = [tp, at, ts, ip].filter((w) => w.enabled === true).length;
    const previewHref = this.puId && this.stageKey
      ? `instructions.html?pu=${encodeURIComponent(this.puId)}&stage=${encodeURIComponent(this.stageKey)}`
      : '#';

    this.root.innerHTML = `
      <div class="bg-white border border-gray-200 rounded-xl p-5 shadow-sm space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-sm font-extrabold text-gray-900 flex items-center gap-2">
              <span>🧰</span><span>Unit Operational Widgets</span>
            </h3>
            <p class="text-[11px] text-gray-500 mt-0.5">Configure tools shown in the operator workstation console.</p>
          </div>
          <span data-wcfg-active-count class="px-2.5 py-0.5 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200 text-[11px] font-bold font-mono">${activeCount} Widget${activeCount === 1 ? '' : 's'} Active</span>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <!-- Printer -->
          <div class="p-4 rounded-xl border border-indigo-200 bg-indigo-50/40 space-y-3">
            <label class="flex items-center justify-between gap-2 cursor-pointer">
              <span class="font-extrabold text-indigo-950">🖨️ Print Tag / Label</span>
              <input type="checkbox" id="wcfg-printer-enabled" ${tp.enabled ? 'checked' : ''} class="rounded text-indigo-600">
            </label>
            <div class="space-y-2">
              <div>
                <label class="block text-[10px] font-bold uppercase text-indigo-800 mb-1">Label Format</label>
                <select id="wcfg-printer-size" class="w-full px-2.5 py-1.5 bg-white border border-indigo-200 rounded-lg text-xs">
                  <option value="standard_sticker" ${tp.label_size === 'standard_sticker' ? 'selected' : ''}>50×30mm Standard (QR + Barcode)</option>
                  <option value="compact_qr" ${tp.label_size === 'compact_qr' ? 'selected' : ''}>30×20mm Compact QR</option>
                  <option value="shipping_label" ${tp.label_size === 'shipping_label' ? 'selected' : ''}>100×50mm Shipping Label</option>
                </select>
              </div>
              <label class="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" id="wcfg-printer-qr" ${tp.include_qr !== false ? 'checked' : ''} class="rounded text-indigo-600">
                <span class="text-[11px] text-gray-700 font-medium">Include High-Density QR Code</span>
              </label>
            </div>
          </div>

          <!-- Auto Tag -->
          <div class="p-4 rounded-xl border border-purple-200 bg-purple-50/40 space-y-3">
            <label class="flex items-center justify-between gap-2 cursor-pointer">
              <span class="font-extrabold text-purple-950">🏷️ Auto Unique Tag Generator</span>
              <input type="checkbox" id="wcfg-autotag-enabled" ${at.enabled ? 'checked' : ''} class="rounded text-purple-600">
            </label>
            <div class="grid grid-cols-2 gap-2">
              <div>
                <label class="block text-[10px] font-bold uppercase text-purple-800 mb-1">Prefix</label>
                <input type="text" id="wcfg-autotag-prefix" value="${this.escapeHtml(at.prefix || '')}" placeholder="SN-" class="w-full px-2.5 py-1.5 bg-white border border-purple-200 rounded-lg font-mono uppercase">
              </div>
              <div>
                <label class="block text-[10px] font-bold uppercase text-purple-800 mb-1">Digits (3–10)</label>
                <input type="number" id="wcfg-autotag-digits" min="3" max="10" value="${Number(at.digits) || 5}" class="w-full px-2.5 py-1.5 bg-white border border-purple-200 rounded-lg font-mono">
              </div>
            </div>
            <label class="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" id="wcfg-autotag-date" ${at.include_date !== false ? 'checked' : ''} class="rounded text-purple-600">
              <span class="text-[11px] text-gray-700 font-medium">Embed Date Code (YYYYMMDD)</span>
            </label>
          </div>

          <!-- Scanner -->
          <div class="p-4 rounded-xl border border-emerald-200 bg-emerald-50/40 space-y-3">
            <label class="flex items-center justify-between gap-2 cursor-pointer">
              <span class="font-extrabold text-emerald-950">📷 Tag / Barcode Scanner</span>
              <input type="checkbox" id="wcfg-scanner-enabled" ${ts.enabled ? 'checked' : ''} class="rounded text-emerald-600">
            </label>
            <label class="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" id="wcfg-scanner-bom" ${ts.verify_against_bom !== false ? 'checked' : ''} class="rounded text-emerald-600">
              <span class="text-[11px] text-gray-700 font-medium">Auto-verify tags against Input BoM</span>
            </label>
            <p class="text-[10px] text-emerald-800/80">Supports USB HID scanners and mobile/webcam live QR + Code128 scanning.</p>
          </div>

          <!-- Instructions PDF -->
          <div class="p-4 rounded-xl border border-sky-200 bg-sky-50/40 space-y-2.5">
            <label class="flex items-center justify-between gap-2 cursor-pointer">
              <span class="font-extrabold text-sky-950">📄 Work Instructions (PDF)</span>
              <input type="checkbox" id="wcfg-instr-enabled" ${ip.enabled ? 'checked' : ''} class="rounded text-sky-600">
            </label>
            <div>
              <label class="block text-[10px] font-bold uppercase text-sky-800 mb-1">Instructions Title</label>
              <input type="text" id="wcfg-instr-title" maxlength="120" value="${this.escapeHtml(ip.title || 'Workstation Instructions')}" class="w-full px-2.5 py-1.5 bg-white border border-sky-200 rounded-lg text-xs">
            </div>
            ${ip.has_pdf ? `
              <div class="p-2 rounded-lg bg-white border border-sky-200 flex items-center justify-between gap-2 text-[11px]">
                <div class="min-w-0">
                  <div class="font-bold text-sky-900 truncate">📎 ${this.escapeHtml(ip.filename || 'instructions.pdf')}</div>
                  <div class="text-[10px] text-gray-500">${StateStore.formatBytes(ip.size_bytes)}${ip.uploaded_by ? ` · by ${this.escapeHtml(ip.uploaded_by)}` : ''}</div>
                </div>
                <div class="flex items-center gap-1 shrink-0">
                  <a href="${previewHref}" target="_blank" rel="noopener" class="px-2 py-1 rounded bg-sky-100 hover:bg-sky-200 text-sky-800 font-bold text-[10px]">👁 Preview Slides</a>
                  ${this.stageId ? `<button type="button" data-wcfg-del-pdf class="px-2 py-1 rounded bg-rose-50 hover:bg-rose-100 text-rose-700 font-bold text-[10px]">Remove</button>` : ''}
                </div>
              </div>` : `<div class="text-[10px] text-gray-500 italic">${this.pendingPdfFile ? `Queued for upload on save: ${this.escapeHtml(this.pendingPdfFile.name)}` : 'No PDF uploaded yet.'}</div>`}
            <div class="flex items-center gap-2">
              <input type="file" id="wcfg-instr-file" accept="application/pdf,.pdf" class="flex-1 text-[10px] text-gray-600 file:mr-2 file:py-1 file:px-2.5 file:rounded file:border-0 file:text-[10px] file:font-bold file:bg-sky-100 file:text-sky-800">
              <button type="button" data-wcfg-upload-pdf class="px-2.5 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-700 text-white font-bold text-[10px] shrink-0">⬆ Upload PDF</button>
            </div>
          </div>
        </div>
      </div>`;

    this.root.querySelectorAll('input[type="checkbox"][id^="wcfg-"][id$="-enabled"]').forEach((cb) => {
      this.on(cb, 'change', () => this._updateActiveCount());
    });

    this.on(this.root.querySelector('[data-wcfg-upload-pdf]'), 'click', async () => {
      const fileInp = this.root.querySelector('#wcfg-instr-file');
      const file = fileInp?.files?.[0];
      if (!file) {
        toast.show('Choose a PDF file first.', 'warning');
        return;
      }
      if (!file.name.toLowerCase().endsWith('.pdf')) {
        toast.show('Only PDF files are supported.', 'error');
        return;
      }
      if (file.size > 25 * 1024 * 1024) {
        toast.show('PDF exceeds 25 MB maximum size.', 'error');
        return;
      }
      if (!this.stageId) {
        this.pendingPdfFile = file;
        toast.show('PDF queued — it will upload automatically once you save this new Work Center.', 'info');
        this.render();
        return;
      }
      try {
        const title = this.root.querySelector('#wcfg-instr-title')?.value?.trim() || 'Workstation Instructions';
        const enabled = Boolean(this.root.querySelector('#wcfg-instr-enabled')?.checked);
        const res = await defaultFileManager.uploadInstructionsPdf(this.stageId, file, title, enabled);
        const updated = res.data || res;
        this.config = WidgetRegistry.normalizeMap(updated.enabled_widgets, this.stageKey);
        this.pendingPdfFile = null;
        toast.show('Instructions PDF uploaded.', 'success');
        if (typeof this.onStageUpdated === 'function') this.onStageUpdated(updated);
        this.render();
      } catch (err) {
        toast.show(err.message, 'error');
      }
    });

    this.on(this.root.querySelector('[data-wcfg-del-pdf]'), 'click', async () => {
      if (!this.stageId || !window.confirm('Remove the uploaded instructions PDF?')) return;
      try {
        const res = await defaultFileManager.deleteInstructionsPdf(this.stageId);
        const updated = res.data || res;
        this.config = WidgetRegistry.normalizeMap(updated.enabled_widgets, this.stageKey);
        toast.show('Instructions PDF removed.', 'success');
        if (typeof this.onStageUpdated === 'function') this.onStageUpdated(updated);
        this.render();
      } catch (err) {
        toast.show(err.message, 'error');
      }
    });
  }
}
