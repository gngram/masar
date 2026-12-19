/**
 * CameraScannerModal — Pure ES6 OOP live camera QR/barcode scanner.
 * Native BarcodeDetector -> lazy jsQR fallback -> offline photo capture fallback.
 * Includes emerald laser reticle, switch camera, torch toggle, haptic & 1320Hz audio beep.
 */
import { GuiComponent } from './GuiComponent.js';
import { toast } from './ToastNotifier.js';

export class CameraScannerModal extends GuiComponent {
  constructor() {
    super(null);
    this.id = 'modal-camera-scanner';
    this._stream = null;
    this._timer = null;
    this._detector = null;
    this._facingMode = 'environment';
    this._torchEnabled = false;
    this._onDecoded = null;
    this._jsQrPromise = null;
    this._el = null;
  }

  render() {
    return this._ensureDom();
  }

  static isMobileDevice() {
    const ua = navigator.userAgent || '';
    const mobileUa = /Android|iPhone|iPad|iPod|webOS|BlackBerry|IEMobile|Opera Mini/i.test(ua);
    const coarse = Boolean(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
    const narrow = (window.innerWidth || 1200) <= 1024;
    return mobileUa || (coarse && narrow);
  }

  static supportsCamera() {
    return Boolean(navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === 'function');
  }

  _ensureDom() {
    let modal = document.getElementById(this.id);
    if (modal) {
      this._el = modal;
      return modal;
    }
    modal = document.createElement('div');
    modal.id = this.id;
    modal.className = 'hidden fixed inset-0 z-[65] bg-black/75 backdrop-blur-sm flex items-center justify-center p-4';
    modal.innerHTML = `
      <div class="bg-white rounded-2xl max-w-md w-full shadow-2xl overflow-hidden border border-gray-200">
        <div class="px-5 py-3.5 bg-slate-900 text-white flex items-center justify-between">
          <h3 id="cam-scan-title" class="text-sm font-extrabold">📷 Camera Barcode / QR Scanner</h3>
          <button type="button" data-cam-close class="text-slate-300 hover:text-white font-bold text-lg px-1">✕</button>
        </div>
        <div class="p-4 space-y-3">
          <div class="relative aspect-[4/3] bg-slate-950 rounded-xl overflow-hidden">
            <video id="cam-scan-video" playsinline autoplay muted class="w-full h-full object-cover"></video>
            <div class="pointer-events-none absolute inset-0 flex items-center justify-center">
              <div class="w-56 h-36 border-2 border-emerald-400 rounded-xl shadow-[0_0_0_999px_rgba(0,0,0,0.38)] relative overflow-hidden">
                <div class="absolute inset-x-0 top-1/2 h-0.5 bg-emerald-400/90 animate-pulse shadow-[0_0_8px_#34d399]"></div>
              </div>
            </div>
          </div>
          <div id="cam-scan-status" class="text-xs font-medium text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">Opening camera...</div>
          <div class="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div class="flex items-center gap-1.5">
              <button type="button" data-cam-flip class="px-2.5 py-1.5 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 font-bold text-gray-700">🔄 Switch</button>
              <button type="button" data-cam-torch class="hidden px-2.5 py-1.5 rounded-lg border border-amber-300 bg-amber-50 hover:bg-amber-100 font-bold text-amber-800">🔦 Flash</button>
              <label class="px-2.5 py-1.5 rounded-lg border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 font-bold text-indigo-800 cursor-pointer">
                📸 Photo
                <input type="file" accept="image/*" capture="environment" data-cam-photo class="hidden">
              </label>
            </div>
            <button type="button" data-cam-close class="px-3 py-1.5 rounded-lg bg-slate-900 text-white font-bold">Close</button>
          </div>
        </div>
      </div>`;
    document.body.appendChild(modal);
    modal.querySelectorAll('[data-cam-close]').forEach((b) => b.addEventListener('click', () => this.stop()));
    modal.querySelector('[data-cam-flip]')?.addEventListener('click', () => this.toggleFacing());
    modal.querySelector('[data-cam-torch]')?.addEventListener('click', () => this.toggleTorch());
    modal.querySelector('[data-cam-photo]')?.addEventListener('change', (e) => this.decodeImageFile(e.target));
    modal.addEventListener('click', (e) => { if (e.target === modal) this.stop(); });
    this._el = modal;
    return modal;
  }

  _setStatus(msg, tone = 'info') {
    const el = this._el?.querySelector('#cam-scan-status');
    if (!el) return;
    el.textContent = msg;
    el.className = tone === 'error'
      ? 'text-xs font-bold text-rose-700 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2'
      : tone === 'success'
        ? 'text-xs font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2'
        : 'text-xs font-medium text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2';
  }

  _playFeedback() {
    try { if (navigator.vibrate) navigator.vibrate(70); } catch {}
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        const ctx = new AudioCtx();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.value = 1320;
        gain.gain.value = 0.08;
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start();
        setTimeout(() => { osc.stop(); ctx.close().catch(() => {}); }, 90);
      }
    } catch {}
  }

  _loadJsQr() {
    if (typeof window.jsQR === 'function') return Promise.resolve(window.jsQR);
    if (this._jsQrPromise) return this._jsQrPromise;
    this._jsQrPromise = new Promise((resolve) => {
      const s = document.createElement('script');
      s.src = 'https://cdn.jsdelivr.net/npm/jsqr@1.4.0/dist/jsQR.min.js';
      s.async = true;
      s.onload = () => resolve(window.jsQR || null);
      s.onerror = () => resolve(null);
      document.head.appendChild(s);
    });
    return this._jsQrPromise;
  }

  async _initEngine() {
    if ('BarcodeDetector' in window) {
      try {
        const supported = typeof window.BarcodeDetector.getSupportedFormats === 'function'
          ? await window.BarcodeDetector.getSupportedFormats()
          : ['qr_code', 'code_128', 'code_39', 'ean_13', 'ean_8', 'upc_a', 'data_matrix'];
        const wanted = ['qr_code', 'code_128', 'code_39', 'ean_13', 'ean_8', 'upc_a', 'upc_e', 'data_matrix', 'itf', 'codabar']
          .filter((f) => supported.includes(f));
        if (wanted.length > 0) {
          this._detector = new window.BarcodeDetector({ formats: wanted });
          return 'native';
        }
      } catch {
        this._detector = null;
      }
    }
    const fn = await this._loadJsQr();
    return fn ? 'jsqr' : 'none';
  }

  async start(onDecoded, { title = '📷 Camera Barcode / QR Scanner' } = {}) {
    this._onDecoded = onDecoded;
    if (!window.isSecureContext && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1') {
      toast.show('Camera scanning requires HTTPS. Use manual / USB scanner input.', 'error');
      return false;
    }
    if (!CameraScannerModal.supportsCamera()) {
      toast.show('Camera API is not supported in this browser.', 'error');
      return false;
    }
    this.stop();
    const modal = this._ensureDom();
    const titleEl = modal.querySelector('#cam-scan-title');
    if (titleEl) titleEl.textContent = title;
    modal.classList.remove('hidden');
    this._setStatus('Opening camera...', 'info');

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: this._facingMode }, width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      this._stream = stream;
      const video = modal.querySelector('#cam-scan-video');
      video.srcObject = stream;
      video.setAttribute('playsinline', 'true');
      await video.play();

      const torchBtn = modal.querySelector('[data-cam-torch]');
      const vTrack = stream.getVideoTracks()[0];
      const caps = vTrack && typeof vTrack.getCapabilities === 'function' ? vTrack.getCapabilities() : {};
      torchBtn?.classList.toggle('hidden', !caps.torch);

      const engine = await this._initEngine();
      if (engine === 'none') {
        this._setStatus('Live decoder unavailable offline. Use "Photo" or manual entry.', 'error');
        return true;
      }
      this._setStatus(
        engine === 'native'
          ? 'Point camera at QR code or 1D barcode...'
          : 'Point camera at QR code (QR fallback mode)...',
        'info'
      );

      const canvas = document.createElement('canvas');
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      let busy = false;

      this._timer = setInterval(async () => {
        if (busy || !this._stream || video.readyState < 2) return;
        busy = true;
        try {
          let decoded = '';
          if (engine === 'native' && this._detector) {
            const found = await this._detector.detect(video);
            if (found?.length > 0 && found[0].rawValue) decoded = String(found[0].rawValue).trim();
          } else if (typeof window.jsQR === 'function') {
            const w = video.videoWidth;
            const h = video.videoHeight;
            if (w > 0 && h > 0) {
              const scale = Math.min(1, 640 / Math.max(w, h));
              canvas.width = Math.round(w * scale);
              canvas.height = Math.round(h * scale);
              ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
              const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
              const qr = window.jsQR(imgData.data, canvas.width, canvas.height, { inversionAttempts: 'dontInvert' });
              if (qr?.data) decoded = String(qr.data).trim();
            }
          }
          if (decoded) {
            this._playFeedback();
            this._setStatus(`Scanned: ${decoded}`, 'success');
            const cb = this._onDecoded;
            this.stop();
            if (typeof cb === 'function') cb(decoded);
          }
        } catch {
          // ignore transient frame errors
        } finally {
          busy = false;
        }
      }, 180);
      return true;
    } catch (err) {
      this.stop();
      toast.show(
        err?.name === 'NotAllowedError'
          ? 'Camera permission denied. Allow access or enter code manually.'
          : `Unable to start camera: ${err?.message || 'unavailable'}`,
        'error'
      );
      return false;
    }
  }

  stop() {
    if (this._timer) {
      clearInterval(this._timer);
      this._timer = null;
    }
    if (this._stream) {
      this._stream.getTracks().forEach((t) => { try { t.stop(); } catch {} });
      this._stream = null;
    }
    this._torchEnabled = false;
    const modal = this._el || document.getElementById(this.id);
    if (modal) {
      const video = modal.querySelector('#cam-scan-video');
      if (video) video.srcObject = null;
      modal.classList.add('hidden');
    }
  }

  async toggleFacing() {
    this._facingMode = this._facingMode === 'environment' ? 'user' : 'environment';
    await this.start(this._onDecoded);
  }

  async toggleTorch() {
    if (!this._stream) return;
    const vTrack = this._stream.getVideoTracks()[0];
    if (!vTrack || typeof vTrack.applyConstraints !== 'function') return;
    this._torchEnabled = !this._torchEnabled;
    try {
      await vTrack.applyConstraints({ advanced: [{ torch: this._torchEnabled }] });
    } catch {
      this._torchEnabled = false;
    }
  }

  async decodeImageFile(fileInput) {
    const file = fileInput?.files?.[0];
    if (!file) return;
    this._setStatus('Decoding photo...', 'info');
    try {
      const bitmap = await createImageBitmap(file);
      let decoded = '';
      const engine = await this._initEngine();
      if (engine === 'native' && this._detector) {
        const res = await this._detector.detect(bitmap);
        if (res?.length > 0 && res[0].rawValue) decoded = String(res[0].rawValue).trim();
      }
      if (!decoded && typeof window.jsQR === 'function') {
        const c = document.createElement('canvas');
        const scale = Math.min(1, 900 / Math.max(bitmap.width, bitmap.height));
        c.width = Math.round(bitmap.width * scale);
        c.height = Math.round(bitmap.height * scale);
        const cx = c.getContext('2d');
        cx.drawImage(bitmap, 0, 0, c.width, c.height);
        const idata = cx.getImageData(0, 0, c.width, c.height);
        const qr = window.jsQR(idata.data, c.width, c.height);
        if (qr?.data) decoded = String(qr.data).trim();
      }
      if (decoded) {
        this._playFeedback();
        const cb = this._onDecoded;
        this.stop();
        if (typeof cb === 'function') cb(decoded);
      } else {
        this._setStatus('No QR code or barcode detected in that photo.', 'error');
      }
    } catch (err) {
      this._setStatus(`Failed to read image: ${err.message}`, 'error');
    } finally {
      fileInput.value = '';
    }
  }
}
