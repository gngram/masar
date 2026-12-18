/* =========================================================================
 * Masar Barcode & QR Tools (Zero-Dependency ISO QR + Code128B + Camera Scan)
 * - Real ISO/IEC 18004 QR Code SVG generator (Versions 1-6, ECC Level M)
 * - Real ISO/IEC 15417 Code 128B SVG 1D barcode generator
 * - Mobile device detection + Live Camera Barcode/QR Scanner
 *   (Native BarcodeDetector -> on-demand jsQR/ZXing fallback -> Photo capture)
 * ========================================================================= */

const MasarBarcodeTools = (() => {
  // -------------------------------------------------------------------------
  // 1. ISO/IEC 15417 CODE 128B 1D BARCODE ENCODER
  // -------------------------------------------------------------------------
  const CODE128_PATTERNS = [
    '212222','222122','222221','121223','121322','131222','122213','122312','132212','221213',
    '221312','231212','112232','122132','122231','113222','123122','123221','223211','221132',
    '221231','213212','223112','312131','311222','321122','321221','312212','322112','322211',
    '212123','212321','232121','111323','131123','131321','112313','132113','132311','211313',
    '231113','231311','112133','112331','132131','113123','113321','133121','313121','211331',
    '231131','213113','213311','213131','311123','311321','331121','312113','312311','332111',
    '314111','221411','431111','111224','111422','121124','121421','141122','141221','112214',
    '112412','122114','122411','142112','142211','241211','221114','413111','241112','134111',
    '111242','121142','121241','114212','124112','124211','411212','421112','421211','212141',
    '214121','412121','111143','111341','131141','114113','114311','411113','411311','113141',
    '114131','311141','411131','211412','211214','211232','2331112'
  ];

  function generateCode128Svg(text, height = 34) {
    const raw = String(text || 'MASAR').replace(/[^\x20-\x7E]/g, '').slice(0, 64) || 'MASAR';
    const codes = [104]; // Start Code B
    let checksum = 104;
    for (let i = 0; i < raw.length; i++) {
      const val = raw.charCodeAt(i) - 32;
      codes.push(val);
      checksum += val * (i + 1);
    }
    codes.push(checksum % 103);
    codes.push(106); // Stop pattern

    const quiet = 10;
    let x = quiet;
    let rects = '';
    for (let c = 0; c < codes.length; c++) {
      const pat = CODE128_PATTERNS[codes[c]];
      if (!pat) continue;
      for (let i = 0; i < pat.length; i++) {
        const w = Number(pat[i]);
        if (i % 2 === 0) {
          rects += `<rect x="${x}" y="0" width="${w}" height="${height}" fill="#0f172a"/>`;
        }
        x += w;
      }
    }
    const totalW = x + quiet;
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${totalW} ${height}" class="w-full h-full" preserveAspectRatio="none" shape-rendering="crispEdges"><rect width="${totalW}" height="${height}" fill="#ffffff"/>${rects}</svg>`;
  }

  // -------------------------------------------------------------------------
  // 2. ISO/IEC 18004 QR CODE ENCODER (Byte Mode, ECC Level M, Versions 1-6)
  // -------------------------------------------------------------------------
  // Version specs for ECC Level M: [version, size, totalDataCW, ecCWPerBlock, numBlocks, alignmentCenters]
  const QR_V_M = [
    null,
    { v: 1, size: 21, dataCW: 16, ecCW: 10, blocks: 1, align: [] },
    { v: 2, size: 25, dataCW: 28, ecCW: 16, blocks: 1, align: [6, 18] },
    { v: 3, size: 29, dataCW: 44, ecCW: 26, blocks: 1, align: [6, 22] },
    { v: 4, size: 33, dataCW: 64, ecCW: 18, blocks: 2, align: [6, 26] },
    { v: 5, size: 37, dataCW: 86, ecCW: 24, blocks: 2, align: [6, 30] },
    { v: 6, size: 41, dataCW: 108, ecCW: 16, blocks: 4, align: [6, 34] }
  ];

  // GF(256) with primitive polynomial 0x11d
  const GF_EXP = new Uint8Array(512);
  const GF_LOG = new Uint8Array(256);
  (() => {
    let x = 1;
    for (let i = 0; i < 255; i++) {
      GF_EXP[i] = x;
      GF_LOG[x] = i;
      x <<= 1;
      if (x & 0x100) x ^= 0x11d;
    }
    for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
  })();

  function gfMul(a, b) {
    if (a === 0 || b === 0) return 0;
    return GF_EXP[GF_LOG[a] + GF_LOG[b]];
  }

  function rsGeneratorPoly(deg) {
    let poly = [1];
    for (let i = 0; i < deg; i++) {
      const next = new Array(poly.length + 1).fill(0);
      const factor = GF_EXP[i];
      for (let j = 0; j < poly.length; j++) {
        next[j] ^= poly[j];
        next[j + 1] ^= gfMul(poly[j], factor);
      }
      poly = next;
    }
    return poly;
  }

  function rsComputeRemainder(dataBytes, ecLen) {
    const gen = rsGeneratorPoly(ecLen);
    const rem = new Uint8Array(ecLen);
    for (let i = 0; i < dataBytes.length; i++) {
      const factor = dataBytes[i] ^ rem[0];
      rem.copyWithin(0, 1);
      rem[ecLen - 1] = 0;
      if (factor !== 0) {
        for (let j = 0; j < ecLen; j++) {
          rem[j] ^= gfMul(gen[j + 1], factor);
        }
      }
    }
    return rem;
  }

  function encodeQrMatrix(text) {
    const bytes = Array.from(new TextEncoder().encode(String(text || 'MASAR')));
    let spec = null;
    for (let v = 1; v <= 6; v++) {
      // Byte mode header: 4 bits mode + 8 bits len = 12 bits -> max payload bytes = dataCW - 2
      if (bytes.length <= QR_V_M[v].dataCW - 2) {
        spec = QR_V_M[v];
        break;
      }
    }
    if (!spec) {
      spec = QR_V_M[6];
      bytes.length = spec.dataCW - 2;
    }

    // Build bit stream: 0100 (Byte mode), 8-bit length, payload, terminator, pad bytes
    const bits = [];
    const pushBits = (val, len) => {
      for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
    };
    pushBits(0b0100, 4);
    pushBits(bytes.length, 8);
    bytes.forEach(b => pushBits(b, 8));

    const maxDataBits = spec.dataCW * 8;
    const termLen = Math.min(4, maxDataBits - bits.length);
    pushBits(0, termLen);
    while (bits.length % 8 !== 0) bits.push(0);

    const dataCW = [];
    for (let i = 0; i < bits.length; i += 8) {
      let b = 0;
      for (let j = 0; j < 8; j++) b = (b << 1) | bits[i + j];
      dataCW.push(b);
    }
    const padBytes = [0xec, 0x11];
    let pIdx = 0;
    while (dataCW.length < spec.dataCW) {
      dataCW.push(padBytes[pIdx % 2]);
      pIdx++;
    }

    // Split into blocks & compute Reed-Solomon EC codewords
    const blockSize = Math.floor(spec.dataCW / spec.blocks);
    const dataBlocks = [];
    const ecBlocks = [];
    let offset = 0;
    for (let b = 0; b < spec.blocks; b++) {
      const blk = dataCW.slice(offset, offset + blockSize);
      offset += blockSize;
      dataBlocks.push(blk);
      ecBlocks.push(Array.from(rsComputeRemainder(blk, spec.ecCW)));
    }

    // Interleave data codewords then EC codewords
    const finalCW = [];
    for (let i = 0; i < blockSize; i++) {
      for (let b = 0; b < spec.blocks; b++) finalCW.push(dataBlocks[b][i]);
    }
    for (let i = 0; i < spec.ecCW; i++) {
      for (let b = 0; b < spec.blocks; b++) finalCW.push(ecBlocks[b][i]);
    }

    // Initialize matrix & function mask
    const n = spec.size;
    const mat = Array.from({ length: n }, () => new Int8Array(n)); // 0=white, 1=black
    const isFunc = Array.from({ length: n }, () => new Uint8Array(n));

    const setFunc = (r, c, dark) => {
      if (r < 0 || r >= n || c < 0 || c >= n) return;
      mat[r][c] = dark ? 1 : 0;
      isFunc[r][c] = 1;
    };

    const drawFinder = (r0, c0) => {
      for (let dr = -1; dr <= 7; dr++) {
        for (let dc = -1; dc <= 7; dc++) {
          const r = r0 + dr;
          const c = c0 + dc;
          if (r < 0 || r >= n || c < 0 || c >= n) continue;
          const inBox = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
          const dark = inBox && (
            dr === 0 || dr === 6 || dc === 0 || dc === 6 ||
            (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4)
          );
          setFunc(r, c, dark);
        }
      }
    };

    drawFinder(0, 0);
    drawFinder(0, n - 7);
    drawFinder(n - 7, 0);

    // Timing patterns
    for (let i = 8; i < n - 8; i++) {
      setFunc(6, i, i % 2 === 0);
      setFunc(i, 6, i % 2 === 0);
    }

    // Alignment patterns
    const centers = spec.align;
    for (let i = 0; i < centers.length; i++) {
      for (let j = 0; j < centers.length; j++) {
        const cr = centers[i];
        const cc = centers[j];
        if (isFunc[cr][cc]) continue;
        for (let dr = -2; dr <= 2; dr++) {
          for (let dc = -2; dc <= 2; dc++) {
            const dark = Math.max(Math.abs(dr), Math.abs(dc)) !== 1;
            setFunc(cr + dr, cc + dc, dark);
          }
        }
      }
    }

    // Reserve format info strips + dark module
    for (let i = 0; i <= 8; i++) {
      if (i !== 6) {
        setFunc(8, i, false);
        setFunc(i, 8, false);
      }
    }
    for (let i = n - 8; i < n; i++) {
      setFunc(8, i, false);
      setFunc(i, 8, false);
    }
    setFunc(n - 8, 8, true); // Dark module

    // Place data bits in upward/downward 2-column zig-zag
    const allBits = [];
    finalCW.forEach(cw => {
      for (let i = 7; i >= 0; i--) allBits.push((cw >> i) & 1);
    });
    let bitIdx = 0;
    let upward = true;
    for (let col = n - 1; col >= 1; col -= 2) {
      if (col === 6) col--;
      for (let step = 0; step < n; step++) {
        const r = upward ? (n - 1 - step) : step;
        for (let dx = 0; dx < 2; dx++) {
          const c = col - dx;
          if (!isFunc[r][c]) {
            mat[r][c] = bitIdx < allBits.length ? allBits[bitIdx++] : 0;
          }
        }
      }
      upward = !upward;
    }

    // Apply Mask 0 ((r + c) % 2 === 0) — standard, reliable across all scanners
    // Format bits for ECC Level M (00) + Mask 0 (000) -> 5-bit data = 00000 -> BCH + XOR 101010000010010 = 0x5412
    const maskIdx = 0;
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        if (!isFunc[r][c] && ((r + c) % 2 === 0)) {
          mat[r][c] ^= 1;
        }
      }
    }

    // Compute 15-bit format string for ECC M (00) and maskIdx
    let fmtData = (0b00 << 3) | maskIdx;
    let rem = fmtData << 10;
    const gFmt = 0x537;
    for (let i = 14; i >= 10; i--) {
      if ((rem >> i) & 1) rem ^= gFmt << (i - 10);
    }
    const fmtBits = ((fmtData << 10) | rem) ^ 0x5412;

    const getFmtBit = (i) => (fmtBits >> i) & 1;
    // Top-left format strip
    for (let i = 0; i <= 5; i++) mat[8][i] = getFmtBit(14 - i);
    mat[8][7] = getFmtBit(8);
    mat[8][8] = getFmtBit(7);
    mat[7][8] = getFmtBit(6);
    for (let i = 0; i <= 5; i++) mat[5 - i][8] = getFmtBit(5 - i);
    // Bottom-left & top-right format strips
    for (let i = 0; i <= 6; i++) mat[n - 1 - i][8] = getFmtBit(14 - i);
    for (let i = 0; i <= 7; i++) mat[8][n - 8 + i] = getFmtBit(7 - i);

    return mat;
  }

  function generateQrSvg(text) {
    const mat = encodeQrMatrix(text);
    const n = mat.length;
    const quiet = 4;
    const total = n + quiet * 2;
    let pathD = '';
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        if (mat[r][c]) {
          pathD += `M${c + quiet},${r + quiet}h1v1h-1z`;
        }
      }
    }
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${total} ${total}" class="w-full h-full" shape-rendering="crispEdges"><rect width="${total}" height="${total}" fill="#ffffff"/><path d="${pathD}" fill="#0f172a"/></svg>`;
  }

  // -------------------------------------------------------------------------
  // 3. MOBILE DEVICE DETECTION & LIVE CAMERA BARCODE/QR SCANNER
  // -------------------------------------------------------------------------
  function isMobileOrPhoneDevice() {
    const ua = navigator.userAgent || '';
    const mobileUa = /Android|iPhone|iPad|iPod|webOS|BlackBerry|IEMobile|Opera Mini/i.test(ua);
    const coarsePointer = Boolean(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
    const narrowViewport = (window.innerWidth || 1200) <= 1024;
    return mobileUa || (coarsePointer && narrowViewport);
  }

  function supportsCameraApi() {
    return Boolean(navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === 'function');
  }

  let _activeStream = null;
  let _scanTimer = null;
  let _detector = null;
  let _onDecodedCb = null;
  let _facingMode = 'environment';
  let _torchEnabled = false;
  let _fallbackDecoderPromise = null;

  function _loadJsQrFallback() {
    if (window.jsQR) return Promise.resolve(window.jsQR);
    if (_fallbackDecoderPromise) return _fallbackDecoderPromise;
    _fallbackDecoderPromise = new Promise((resolve) => {
      const s = document.createElement('script');
      s.src = 'https://cdn.jsdelivr.net/npm/jsqr@1.4.0/dist/jsQR.min.js';
      s.async = true;
      s.onload = () => resolve(window.jsQR || null);
      s.onerror = () => resolve(null);
      document.head.appendChild(s);
    });
    return _fallbackDecoderPromise;
  }

  function _playScanFeedback() {
    try {
      if (navigator.vibrate) navigator.vibrate(70);
    } catch (e) {}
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
        setTimeout(() => {
          osc.stop();
          ctx.close().catch(() => {});
        }, 90);
      }
    } catch (e) {}
  }

  function stopCameraScanner() {
    if (_scanTimer) {
      clearInterval(_scanTimer);
      _scanTimer = null;
    }
    if (_activeStream) {
      _activeStream.getTracks().forEach(t => {
        try { t.stop(); } catch (e) {}
      });
      _activeStream = null;
    }
    _torchEnabled = false;
    const videoEl = document.getElementById('camera-scanner-video');
    if (videoEl) videoEl.srcObject = null;
    const modal = document.getElementById('modal-camera-scanner');
    if (modal) modal.classList.add('hidden');
  }

  function _setCameraStatus(msg, tone = 'info') {
    const el = document.getElementById('camera-scanner-status');
    if (!el) return;
    el.textContent = msg;
    el.className = tone === 'error'
      ? 'text-xs font-bold text-rose-700 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2'
      : (tone === 'success'
        ? 'text-xs font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2'
        : 'text-xs font-medium text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2');
  }

  async function _initDecoderEngine() {
    if ('BarcodeDetector' in window) {
      try {
        const supported = typeof window.BarcodeDetector.getSupportedFormats === 'function'
          ? await window.BarcodeDetector.getSupportedFormats()
          : ['qr_code', 'code_128', 'code_39', 'ean_13', 'ean_8', 'upc_a', 'data_matrix'];
        const wanted = ['qr_code', 'code_128', 'code_39', 'ean_13', 'ean_8', 'upc_a', 'upc_e', 'data_matrix', 'itf', 'codabar']
          .filter(f => supported.includes(f));
        if (wanted.length > 0) {
          _detector = new window.BarcodeDetector({ formats: wanted });
          return 'native';
        }
      } catch (e) {
        _detector = null;
      }
    }
    const jsQr = await _loadJsQrFallback();
    return jsQr ? 'jsqr' : 'none';
  }

  async function startCameraScanner(onDecoded, opts = {}) {
    _onDecodedCb = onDecoded;
    const titleEl = document.getElementById('camera-scanner-title');
    if (titleEl) titleEl.textContent = opts.title || 'Camera Barcode / QR Scanner';

    if (!window.isSecureContext && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1') {
      if (typeof showToast === 'function') {
        showToast('Phone camera scanning requires HTTPS. Falling back to manual / Bluetooth scanner input.', 'error');
      }
      return false;
    }

    if (!supportsCameraApi()) {
      if (typeof showToast === 'function') {
        showToast('Camera API is not supported in this browser. Falling back to scanner text input.', 'error');
      }
      return false;
    }

    stopCameraScanner();
    const modal = document.getElementById('modal-camera-scanner');
    if (modal) modal.classList.remove('hidden');
    _setCameraStatus('Opening rear camera...', 'info');

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: _facingMode },
          width: { ideal: 1280 },
          height: { ideal: 720 }
        },
        audio: false
      });
      _activeStream = stream;
      const videoEl = document.getElementById('camera-scanner-video');
      if (!videoEl) {
        stopCameraScanner();
        return false;
      }
      videoEl.srcObject = stream;
      videoEl.setAttribute('playsinline', 'true');
      await videoEl.play();

      // Show torch button only if supported by device camera
      const torchBtn = document.getElementById('btn-camera-scanner-torch');
      const vTrack = stream.getVideoTracks()[0];
      const caps = vTrack && typeof vTrack.getCapabilities === 'function' ? vTrack.getCapabilities() : {};
      if (torchBtn) torchBtn.classList.toggle('hidden', !caps.torch);

      const engine = await _initDecoderEngine();
      if (engine === 'none') {
        _setCameraStatus('Live decoder unavailable offline. Use "Capture Photo" or type/scan manually.', 'error');
        return true;
      }

      _setCameraStatus(
        engine === 'native'
          ? 'Point camera at QR code or 1D barcode (Code 128, Code 39, EAN)...'
          : 'Point camera at QR code (Safari/Firefox QR mode active)...',
        'info'
      );

      const canvas = document.createElement('canvas');
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      let busy = false;

      _scanTimer = setInterval(async () => {
        if (busy || !_activeStream || videoEl.readyState < 2) return;
        busy = true;
        try {
          let decoded = '';
          if (engine === 'native' && _detector) {
            const barcodes = await _detector.detect(videoEl);
            if (barcodes && barcodes.length > 0 && barcodes[0].rawValue) {
              decoded = String(barcodes[0].rawValue).trim();
            }
          } else if (window.jsQR) {
            const w = videoEl.videoWidth;
            const h = videoEl.videoHeight;
            if (w > 0 && h > 0) {
              const scale = Math.min(1, 640 / Math.max(w, h));
              canvas.width = Math.round(w * scale);
              canvas.height = Math.round(h * scale);
              ctx.drawImage(videoEl, 0, 0, canvas.width, canvas.height);
              const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
              const qr = window.jsQR(imgData.data, canvas.width, canvas.height, { inversionAttempts: 'dontInvert' });
              if (qr && qr.data) decoded = String(qr.data).trim();
            }
          }
          if (decoded) {
            _playScanFeedback();
            _setCameraStatus(`Scanned: ${decoded}`, 'success');
            const cb = _onDecodedCb;
            stopCameraScanner();
            if (typeof cb === 'function') cb(decoded);
          }
        } catch (err) {
          // Ignore transient frame decode errors
        } finally {
          busy = false;
        }
      }, 180);

      return true;
    } catch (err) {
      stopCameraScanner();
      const msg = (err && err.name === 'NotAllowedError')
        ? 'Camera permission denied. Please allow camera access or enter the code manually.'
        : `Unable to start camera (${err && err.message ? err.message : 'unavailable'}).`;
      if (typeof showToast === 'function') showToast(msg, 'error');
      return false;
    }
  }

  async function toggleCameraFacing() {
    _facingMode = _facingMode === 'environment' ? 'user' : 'environment';
    const cb = _onDecodedCb;
    await startCameraScanner(cb);
  }

  async function toggleCameraTorch() {
    if (!_activeStream) return;
    const vTrack = _activeStream.getVideoTracks()[0];
    if (!vTrack || typeof vTrack.applyConstraints !== 'function') return;
    _torchEnabled = !_torchEnabled;
    try {
      await vTrack.applyConstraints({ advanced: [{ torch: _torchEnabled }] });
    } catch (e) {
      _torchEnabled = false;
    }
  }

  async function decodeImageFile(fileInput) {
    const file = fileInput && fileInput.files && fileInput.files[0];
    if (!file) return;
    _setCameraStatus('Decoding photo...', 'info');
    try {
      const bitmap = await createImageBitmap(file);
      let decoded = '';
      const engine = await _initDecoderEngine();
      if (engine === 'native' && _detector) {
        const res = await _detector.detect(bitmap);
        if (res && res.length > 0 && res[0].rawValue) decoded = String(res[0].rawValue).trim();
      }
      if (!decoded && window.jsQR) {
        const c = document.createElement('canvas');
        const scale = Math.min(1, 900 / Math.max(bitmap.width, bitmap.height));
        c.width = Math.round(bitmap.width * scale);
        c.height = Math.round(bitmap.height * scale);
        const cx = c.getContext('2d');
        cx.drawImage(bitmap, 0, 0, c.width, c.height);
        const idata = cx.getImageData(0, 0, c.width, c.height);
        const qr = window.jsQR(idata.data, c.width, c.height);
        if (qr && qr.data) decoded = String(qr.data).trim();
      }
      if (decoded) {
        _playScanFeedback();
        const cb = _onDecodedCb;
        stopCameraScanner();
        if (typeof cb === 'function') cb(decoded);
      } else {
        _setCameraStatus('No QR code or barcode detected in that photo. Try moving closer with good lighting.', 'error');
      }
    } catch (err) {
      _setCameraStatus('Failed to read image: ' + (err.message || 'error'), 'error');
    } finally {
      fileInput.value = '';
    }
  }

  return {
    generateQrSvg,
    generateCode128Svg,
    isMobileOrPhoneDevice,
    supportsCameraApi,
    startCameraScanner,
    stopCameraScanner,
    toggleCameraFacing,
    toggleCameraTorch,
    decodeImageFile
  };
})();
