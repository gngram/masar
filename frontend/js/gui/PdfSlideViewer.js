/**
 * PdfSlideViewer — full-featured interactive PDF slide deck viewer with:
 *   - Breadcrumb + .masar-page-banner (title, stage badge, filename · size · slides, Download PDF, Back)
 *   - Top & bottom quick navigation (First, Back, direct Slide <select>, Next)
 *   - Zoom controls (-, Fit/N%, +, Fit) clamped 50%..220%
 *   - Slide blob cache + next-slide prefetch + stale-request guard
 *   - Raw PDF iframe fallback when slide_count === 0
 *   - Keyboard shortcuts (ArrowRight/PageDown, ArrowLeft/PageUp, Home)
 */
import { GuiComponent } from './GuiComponent.js';
import { StateStore } from '../core/StateStore.js';
import { defaultFileManager } from '../core/FileManager.js';
import { defaultServerClient } from '../core/ServerClient.js';

export class PdfSlideViewer extends GuiComponent {
  constructor(rootEl, { puId, stageKey, fileManager = defaultFileManager } = {}) {
    super(rootEl);
    this.puId = puId;
    this.stageKey = stageKey;
    this.fileManager = fileManager;
    this.meta = null;
    this.currentSlide = 1;
    this.zoom = null; // null = Fit
    this._slideCache = new Map();
    this._pdfBlobUrl = '';
    this._onKeyDown = (e) => {
      const tag = (e.target?.tagName || '').toUpperCase();
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return;
      if (!this.meta || !this.meta.slide_count) return;
      if (e.key === 'ArrowRight' || e.key === 'PageDown') { e.preventDefault(); this.goToSlide(this.currentSlide + 1); }
      else if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); this.goToSlide(this.currentSlide - 1); }
      else if (e.key === 'Home') { e.preventDefault(); this.goToSlide(1); }
    };
  }

  destroy() {
    document.removeEventListener('keydown', this._onKeyDown);
    this._slideCache.forEach((url) => URL.revokeObjectURL(url));
    this._slideCache.clear();
    if (this._pdfBlobUrl) {
      URL.revokeObjectURL(this._pdfBlobUrl);
      this._pdfBlobUrl = '';
    }
    super.destroy();
  }

  async load() {
    if (!this.root) return;
    this.root.innerHTML = `<div class="p-10 text-center text-xs text-gray-500"><div class="inline-block w-6 h-6 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mb-2"></div><div>Loading work instructions...</div></div>`;
    try {
      const raw = await this.fileManager.getInstructionsSlidesMeta(this.puId, this.stageKey);
      this.meta = raw.data || raw;
      document.title = `${this.meta.title || 'Instructions'} - Masar`;
      document.addEventListener('keydown', this._onKeyDown);
      this.render();
      if ((this.meta.slide_count || 0) > 0) {
        await this.goToSlide(1);
      } else {
        await this._loadRawPdfFallback();
      }
    } catch (err) {
      this.root.innerHTML = `<div class="p-6 bg-rose-50 border border-rose-200 rounded-xl text-rose-700 text-xs font-bold">${this.escapeHtml(err.message)}</div>`;
    }
  }

  async _ensureSlideUrl(slideNum) {
    if (this._slideCache.has(slideNum)) return this._slideCache.get(slideNum);
    const urls = this.meta.slide_urls || (this.meta.slides || []).map((s) => s.url);
    const url = urls[slideNum - 1];
    if (!url) return '';
    const blob = await this.fileManager.fetchSlideBlob(url);
    const objUrl = URL.createObjectURL(blob);
    this._slideCache.set(slideNum, objUrl);
    return objUrl;
  }

  async _loadRawPdfFallback() {
    const vp = this.root?.querySelector('#instr-viewport');
    if (!vp || !this.meta?.pdf_url) return;
    try {
      const blob = await defaultServerClient.fetchBlob(this.meta.pdf_url);
      this._pdfBlobUrl = URL.createObjectURL(blob);
      vp.innerHTML = `<iframe id="instr-pdf-fallback-frame" src="${this._pdfBlobUrl}#page=1" class="w-full h-[72vh] rounded-lg border border-gray-200 bg-white"></iframe>`;
    } catch (err) {
      vp.innerHTML = `<div class="p-6 text-rose-700 text-xs font-bold">Unable to load PDF preview: ${this.escapeHtml(err.message)}</div>`;
    }
  }

  async goToSlide(target) {
    const total = this.meta?.slide_count || 0;
    if (total <= 0) return;
    const clamped = Math.max(1, Math.min(total, target));
    this.currentSlide = clamped;
    this._syncControls();

    const loading = this.root?.querySelector('#instr-slide-loading');
    const img = this.root?.querySelector('#instr-slide-img');
    const vp = this.root?.querySelector('#instr-viewport');
    if (loading) loading.classList.remove('hidden');
    try {
      const objUrl = await this._ensureSlideUrl(clamped);
      if (this.currentSlide !== clamped) return; // stale request guard
      if (img && objUrl) {
        img.src = objUrl;
        this._applyZoom();
      }
      if (vp) vp.scrollTop = 0;
      // Prefetch next slide
      if (clamped < total && !this._slideCache.has(clamped + 1)) {
        this._ensureSlideUrl(clamped + 1).catch(() => {});
      }
    } catch (err) {
      if (img) img.alt = err.message;
    } finally {
      if (loading && this.currentSlide === clamped) loading.classList.add('hidden');
    }
  }

  _applyZoom() {
    const img = this.root?.querySelector('#instr-slide-img');
    const lbl = this.root?.querySelector('#instr-zoom-label');
    if (!img) return;
    if (this.zoom === null) {
      img.style.width = '';
      img.className = 'max-w-full max-h-[70vh] rounded-lg shadow border border-gray-200 mx-auto';
      if (lbl) lbl.textContent = 'Fit';
    } else {
      img.className = 'rounded-lg shadow border border-gray-200 mx-auto';
      img.style.width = `${this.zoom}%`;
      if (lbl) lbl.textContent = `${this.zoom}%`;
    }
  }

  _syncControls() {
    const total = this.meta?.slide_count || 0;
    const sel = this.root?.querySelector('#instr-slide-select');
    if (sel) sel.value = String(this.currentSlide);
    this.root?.querySelectorAll('[data-sv-first], [data-sv-prev]').forEach((b) => { b.disabled = this.currentSlide <= 1; });
    this.root?.querySelectorAll('[data-sv-next]').forEach((b) => { b.disabled = this.currentSlide >= total; });
  }

  render() {
    if (!this.root || !this.meta) return;
    const total = this.meta.slide_count || 0;
    const backHref = `stage.html?pu=${encodeURIComponent(this.puId)}&stage=${encodeURIComponent(this.stageKey)}`;
    const puName = this.meta.pu_name || this.meta.pu_code || 'Production Unit';
    const stageName = this.meta.stage_name || this.stageKey;
    const optsHtml = Array.from({ length: total }, (_, i) => `<option value="${i + 1}">Slide ${i + 1}</option>`).join('');

    this.root.innerHTML = `
      <div class="space-y-4">
        <div class="text-xs text-gray-500 flex flex-wrap items-center gap-1.5">
          <a href="index.html" class="hover:text-indigo-700 font-semibold">Main Page</a>
          <span>/</span>
          <a href="pipeline.html?pu=${encodeURIComponent(this.puId)}" class="hover:text-indigo-700 font-semibold">${this.escapeHtml(puName)}</a>
          <span>/</span>
          <a href="${backHref}" class="hover:text-indigo-700 font-semibold">${this.escapeHtml(stageName)}</a>
          <span>/</span>
          <span class="font-bold text-gray-900">Instructions Viewer</span>
        </div>

        <div class="masar-page-banner bg-white border border-gray-200 rounded-xl p-5 shadow-sm flex flex-wrap items-center justify-between gap-4">
          <div class="min-w-0">
            <div class="flex items-center gap-2 flex-wrap">
              <span class="text-xl">📖</span>
              <h1 class="text-lg font-extrabold text-gray-900 truncate">${this.escapeHtml(this.meta.title || 'Workstation Instructions')}</h1>
              <span class="px-2 py-0.5 rounded bg-slate-900 text-emerald-300 font-mono text-[10px] font-bold">${this.escapeHtml(this.stageKey)}</span>
            </div>
            <p class="text-xs text-gray-500 mt-1 font-mono">
              ${this.escapeHtml(this.meta.filename || 'instructions.pdf')} · ${StateStore.formatBytes(this.meta.size_bytes)} · ${total} slide${total === 1 ? '' : 's'}
            </p>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <button type="button" id="btn-download-raw-pdf" class="px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold shadow-sm">⬇ Download PDF</button>
            <a href="${backHref}" class="px-3.5 py-2 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 text-xs font-bold text-gray-700">← Back to Workstation</a>
          </div>
        </div>

        <div id="instr-viewer-shell" class="bg-white border border-gray-200 rounded-2xl shadow-sm overflow-hidden">
          ${total > 0 ? `
            <div class="px-4 py-2.5 bg-slate-50 border-b border-gray-200 flex flex-wrap items-center justify-between gap-3 text-xs">
              <div class="flex items-center gap-1.5">
                <button type="button" data-sv-first class="px-2.5 py-1.5 rounded-lg border border-gray-300 bg-white hover:bg-gray-100 font-bold disabled:opacity-40">⏮ First</button>
                <button type="button" data-sv-prev class="px-2.5 py-1.5 rounded-lg border border-gray-300 bg-white hover:bg-gray-100 font-bold disabled:opacity-40">← Back</button>
                <select id="instr-slide-select" class="px-2 py-1.5 border border-gray-300 rounded-lg bg-white font-mono font-bold">${optsHtml}</select>
                <span class="font-mono text-gray-500">of ${total}</span>
                <button type="button" data-sv-next class="px-2.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white font-bold disabled:opacity-40">Next →</button>
              </div>
              <div class="flex items-center gap-1">
                <button type="button" data-zoom-out class="w-7 h-7 rounded border border-gray-300 bg-white hover:bg-gray-100 font-bold">−</button>
                <span id="instr-zoom-label" class="px-2 font-mono font-bold text-gray-700 min-w-[44px] text-center">Fit</span>
                <button type="button" data-zoom-in class="w-7 h-7 rounded border border-gray-300 bg-white hover:bg-gray-100 font-bold">+</button>
                <button type="button" data-zoom-fit class="px-2 py-1 rounded border border-gray-300 bg-white hover:bg-gray-100 font-bold text-[10px]">Fit</button>
              </div>
            </div>` : ''}

          <div id="instr-viewport" class="relative p-4 bg-slate-100 min-h-[60vh] overflow-auto flex items-center justify-center">
            ${total > 0 ? `
              <div id="instr-slide-loading" class="hidden absolute inset-0 bg-white/70 flex items-center justify-center z-10">
                <div class="w-7 h-7 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin"></div>
              </div>
              <img id="instr-slide-img" alt="Instruction Slide" class="max-w-full max-h-[70vh] rounded-lg shadow border border-gray-200 mx-auto">` : ''}
          </div>

          ${total > 0 ? `
            <div class="px-4 py-2.5 bg-slate-50 border-t border-gray-200 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span class="text-[11px] text-gray-500">Keys: <kbd class="px-1.5 py-0.5 bg-white border rounded font-mono text-[10px]">Home</kbd> First · <kbd class="px-1.5 py-0.5 bg-white border rounded font-mono text-[10px]">←</kbd> Back · <kbd class="px-1.5 py-0.5 bg-white border rounded font-mono text-[10px]">→</kbd> Next</span>
              <div class="flex items-center gap-1.5">
                <button type="button" data-sv-first class="px-2.5 py-1 rounded-lg border border-gray-300 bg-white font-bold disabled:opacity-40">⏮ First Slide</button>
                <button type="button" data-sv-prev class="px-2.5 py-1 rounded-lg border border-gray-300 bg-white font-bold disabled:opacity-40">← Back</button>
                <button type="button" data-sv-next class="px-2.5 py-1 rounded-lg bg-indigo-600 text-white font-bold disabled:opacity-40">Next →</button>
              </div>
            </div>` : ''}
        </div>
      </div>`;

    this.root.querySelector('#btn-download-raw-pdf')?.addEventListener('click', async () => {
      if (!this.meta?.pdf_url) return;
      const blob = await defaultServerClient.fetchBlob(this.meta.pdf_url);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = this.meta.filename || 'instructions.pdf';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    });

    this.root.querySelectorAll('[data-sv-first]').forEach((b) => this.on(b, 'click', () => this.goToSlide(1)));
    this.root.querySelectorAll('[data-sv-prev]').forEach((b) => this.on(b, 'click', () => this.goToSlide(this.currentSlide - 1)));
    this.root.querySelectorAll('[data-sv-next]').forEach((b) => this.on(b, 'click', () => this.goToSlide(this.currentSlide + 1)));
    this.on(this.root.querySelector('#instr-slide-select'), 'change', (e) => this.goToSlide(Number(e.target.value)));
    this.on(this.root.querySelector('[data-zoom-out]'), 'click', () => {
      this.zoom = Math.max(50, (this.zoom ?? 100) - 15);
      this._applyZoom();
    });
    this.on(this.root.querySelector('[data-zoom-in]'), 'click', () => {
      this.zoom = Math.min(220, (this.zoom ?? 100) + 15);
      this._applyZoom();
    });
    this.on(this.root.querySelector('[data-zoom-fit]'), 'click', () => {
      this.zoom = null;
      this._applyZoom();
    });
    this._syncControls();
  }
}
