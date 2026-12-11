/**
 * Masar Workstation Instructions PDF Slide Viewer
 * Opens uploaded PDF instructions inside the Web GUI with First Slide, Back,
 * and Next navigation buttons, zoom controls, keyboard shortcuts, and PDF download.
 */

const InstructionsViewer = {
  puId: null,
  stageKey: null,
  meta: null,
  currentSlide: 1,
  totalSlides: 0,
  zoomPct: null, // null = Fit to viewport width
  slideBlobCache: new Map(),
  rawPdfBlobUrl: null,

  async init() {
    const token = typeof AuthState !== 'undefined' ? AuthState.getToken() : localStorage.getItem('masar_token');
    if (!token) {
      window.location.href = 'index.html?action=login';
      return;
    }

    const params = new URLSearchParams(window.location.search);
    this.puId = params.get('pu') || sessionStorage.getItem('masar_active_tenant_pu_id') || '';
    this.stageKey = params.get('stage') || '';

    if (!this.puId || !this.stageKey) {
      this.showError('Missing Production Unit or Unit identifier in URL.');
      return;
    }

    const stageUrl = `stage.html?pu=${encodeURIComponent(this.puId)}&stage=${encodeURIComponent(this.stageKey)}`;
    const backBtn = document.getElementById('btn-back-to-workstation');
    const stageCrumb = document.getElementById('instr-breadcrumb-stage');
    if (backBtn) backBtn.href = stageUrl;
    if (stageCrumb) stageCrumb.href = stageUrl;

    document.addEventListener('keydown', (e) => {
      if (e.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
      if (e.key === 'ArrowRight' || e.key === 'PageDown') {
        e.preventDefault();
        this.goNext();
      } else if (e.key === 'ArrowLeft' || e.key === 'PageUp') {
        e.preventDefault();
        this.goPrev();
      } else if (e.key === 'Home') {
        e.preventDefault();
        this.goFirst();
      }
    });

    await this.loadMetadata();
  },

  showError(message) {
    const errBox = document.getElementById('instr-error-box');
    const shell = document.getElementById('instr-viewer-shell');
    if (shell) shell.classList.add('hidden');
    if (errBox) {
      errBox.textContent = message;
      errBox.classList.remove('hidden');
    }
  },

  _formatBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n <= 0) return '0 B';
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  },

  async loadMetadata() {
    try {
      const resp = await AuthAPI.getStageInstructionsSlides(this.puId, this.stageKey);
      const data = resp && resp.data;
      if (!data) throw new Error('Unable to load instructions metadata.');
      this.meta = data;
      this.totalSlides = Number(data.slide_count) || 0;

      // Populate header & breadcrumbs
      const puCrumb = document.getElementById('instr-breadcrumb-pu');
      const stageCrumb = document.getElementById('instr-breadcrumb-stage');
      const titleEl = document.getElementById('instr-doc-title');
      const badgeEl = document.getElementById('instr-stage-badge');
      const subEl = document.getElementById('instr-doc-subtitle');
      const dlBtn = document.getElementById('btn-download-raw-pdf');

      if (puCrumb) puCrumb.textContent = data.pu_name || data.pu_code || 'Production Unit';
      if (stageCrumb) stageCrumb.textContent = data.stage_name || data.stage_key;
      if (titleEl) titleEl.textContent = data.title || 'Workstation Instructions';
      if (badgeEl) badgeEl.textContent = data.stage_name || data.stage_key;
      if (subEl) {
        const sizeLabel = this._formatBytes(data.size_bytes);
        const slideTxt = this.totalSlides > 0 ? `${this.totalSlides} ${this.totalSlides === 1 ? 'slide' : 'slides'}` : 'PDF document';
        subEl.textContent = `${data.filename} · ${sizeLabel} · ${slideTxt}`;
      }
      if (dlBtn) dlBtn.classList.remove('hidden');
      document.title = `${data.title || 'Instructions'} - ${data.stage_name || data.stage_key} - Masar`;

      const shell = document.getElementById('instr-viewer-shell');
      if (shell) shell.classList.remove('hidden');

      if (this.totalSlides > 0) {
        this._populateSlideSelect();
        await this.goTo(1);
      } else {
        // Graceful fallback if server-side slide renderer is unavailable
        await this._renderRawPdfFallback();
      }
    } catch (err) {
      console.error('Instructions viewer load error:', err);
      this.showError(err.message || 'Unable to open workstation instructions PDF.');
    }
  },

  _populateSlideSelect() {
    const sel = document.getElementById('instr-slide-select');
    const totalLbl = document.getElementById('instr-slide-total-label');
    if (sel) {
      sel.innerHTML = '';
      for (let i = 1; i <= this.totalSlides; i++) {
        const opt = document.createElement('option');
        opt.value = String(i);
        opt.textContent = String(i);
        sel.appendChild(opt);
      }
    }
    if (totalLbl) totalLbl.textContent = `of ${this.totalSlides}`;
  },

  _updateNavButtons() {
    const atFirst = this.currentSlide <= 1;
    const atLast = this.totalSlides <= 0 || this.currentSlide >= this.totalSlides;

    ['btn-slide-first', 'btn-slide-first-bottom'].forEach(id => {
      const b = document.getElementById(id);
      if (b) b.disabled = atFirst;
    });
    ['btn-slide-prev', 'btn-slide-prev-bottom'].forEach(id => {
      const b = document.getElementById(id);
      if (b) b.disabled = atFirst;
    });
    ['btn-slide-next', 'btn-slide-next-bottom'].forEach(id => {
      const b = document.getElementById(id);
      if (b) b.disabled = atLast;
    });

    const sel = document.getElementById('instr-slide-select');
    if (sel) sel.value = String(this.currentSlide);
  },

  async _fetchSlideBlobUrl(slideNum) {
    if (this.slideBlobCache.has(slideNum)) {
      return this.slideBlobCache.get(slideNum);
    }
    const url = this.meta && this.meta.slide_urls && this.meta.slide_urls[slideNum - 1];
    if (!url) throw new Error(`Slide ${slideNum} URL missing.`);
    const token = AuthState.getToken();
    const res = await fetch(url, {
      headers: token ? { Authorization: `Bearer ${token}` } : {}
    });
    if (!res.ok) throw new Error(`Failed to load slide ${slideNum} (HTTP ${res.status})`);
    const blob = await res.blob();
    const objUrl = URL.createObjectURL(blob);
    this.slideBlobCache.set(slideNum, objUrl);
    return objUrl;
  },

  async goTo(slideNum) {
    if (this.totalSlides <= 0) return;
    const target = Math.max(1, Math.min(this.totalSlides, Number(slideNum) || 1));
    this.currentSlide = target;
    this._updateNavButtons();

    const loadingEl = document.getElementById('instr-slide-loading');
    const imgEl = document.getElementById('instr-slide-image');
    const frameEl = document.getElementById('instr-pdf-fallback-frame');
    if (frameEl) frameEl.classList.add('hidden');

    if (!this.slideBlobCache.has(target)) {
      if (loadingEl) loadingEl.classList.remove('hidden');
      if (imgEl) imgEl.classList.add('hidden');
    }

    try {
      const blobUrl = await this._fetchSlideBlobUrl(target);
      if (this.currentSlide !== target) return; // superseded by newer click
      if (imgEl) {
        imgEl.src = blobUrl;
        imgEl.alt = `${this.meta.title || 'Instructions'} — Slide ${target} of ${this.totalSlides}`;
        imgEl.classList.remove('hidden');
        this._applyZoom();
      }
      if (loadingEl) loadingEl.classList.add('hidden');
      const vp = document.getElementById('instr-slide-viewport');
      if (vp) vp.scrollTop = 0;

      // Prefetch next slide quietly for instant transitions
      if (target < this.totalSlides && !this.slideBlobCache.has(target + 1)) {
        this._fetchSlideBlobUrl(target + 1).catch(() => {});
      }
    } catch (err) {
      if (loadingEl) loadingEl.classList.add('hidden');
      this.showError(err.message || `Failed to render slide ${target}.`);
    }
  },

  goFirst() {
    this.goTo(1);
  },

  goPrev() {
    if (this.currentSlide > 1) {
      this.goTo(this.currentSlide - 1);
    }
  },

  goNext() {
    if (this.currentSlide < this.totalSlides) {
      this.goTo(this.currentSlide + 1);
    }
  },

  adjustZoom(delta) {
    const base = this.zoomPct === null ? 100 : this.zoomPct;
    this.zoomPct = Math.max(50, Math.min(220, base + delta));
    this._applyZoom();
  },

  resetZoom() {
    this.zoomPct = null;
    this._applyZoom();
  },

  _applyZoom() {
    const imgEl = document.getElementById('instr-slide-image');
    const lbl = document.getElementById('instr-zoom-label');
    if (!imgEl) return;
    if (this.zoomPct === null) {
      imgEl.style.width = '';
      imgEl.style.maxWidth = '100%';
      imgEl.style.maxHeight = '70vh';
      if (lbl) lbl.textContent = 'Fit';
    } else {
      imgEl.style.maxWidth = 'none';
      imgEl.style.maxHeight = 'none';
      imgEl.style.width = `${this.zoomPct}%`;
      if (lbl) lbl.textContent = `${this.zoomPct}%`;
    }
  },

  async _fetchRawPdfBlobUrl() {
    if (this.rawPdfBlobUrl) return this.rawPdfBlobUrl;
    const url = this.meta && this.meta.pdf_url;
    if (!url) throw new Error('PDF download URL unavailable.');
    const token = AuthState.getToken();
    const res = await fetch(url, {
      headers: token ? { Authorization: `Bearer ${token}` } : {}
    });
    if (!res.ok) throw new Error(`Failed to fetch PDF (HTTP ${res.status})`);
    const blob = await res.blob();
    this.rawPdfBlobUrl = URL.createObjectURL(blob);
    return this.rawPdfBlobUrl;
  },

  async _renderRawPdfFallback() {
    const loadingEl = document.getElementById('instr-slide-loading');
    const imgEl = document.getElementById('instr-slide-image');
    const frameEl = document.getElementById('instr-pdf-fallback-frame');
    try {
      const pdfBlobUrl = await this._fetchRawPdfBlobUrl();
      if (loadingEl) loadingEl.classList.add('hidden');
      if (imgEl) imgEl.classList.add('hidden');
      if (frameEl) {
        frameEl.src = `${pdfBlobUrl}#page=1`;
        frameEl.classList.remove('hidden');
      }
      this._updateNavButtons();
    } catch (err) {
      if (loadingEl) loadingEl.classList.add('hidden');
      this.showError(err.message || 'Unable to display PDF document.');
    }
  },

  async downloadPdf() {
    try {
      const blobUrl = await this._fetchRawPdfBlobUrl();
      const a = document.createElement('a');
      a.href = blobUrl;
      a.download = (this.meta && this.meta.filename) || 'instructions.pdf';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
    } catch (err) {
      if (typeof showToast === 'function') showToast(err.message || 'Download failed', 'error');
    }
  }
};

document.addEventListener('DOMContentLoaded', () => {
  InstructionsViewer.init();
});
