/**
 * BarcodeRenderer — Zero-dependency ISO/IEC 15417 Code 128B, ISO/IEC 18004 QR Code (v1-6 ECC M),
 * legacy Code 39 helper, and 50x30mm thermal label print sheet generator.
 */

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
  '114131','311141','411131','211412','211214','211232','2331112',
];

const QR_V_M = [
  null,
  { v: 1, size: 21, dataCW: 16, ecCW: 10, blocks: 1, align: [] },
  { v: 2, size: 25, dataCW: 28, ecCW: 16, blocks: 1, align: [6, 18] },
  { v: 3, size: 29, dataCW: 44, ecCW: 26, blocks: 1, align: [6, 22] },
  { v: 4, size: 33, dataCW: 64, ecCW: 18, blocks: 2, align: [6, 26] },
  { v: 5, size: 37, dataCW: 86, ecCW: 24, blocks: 2, align: [6, 30] },
  { v: 6, size: 41, dataCW: 108, ecCW: 16, blocks: 4, align: [6, 34] },
];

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
      for (let j = 0; j < ecLen; j++) rem[j] ^= gfMul(gen[j + 1], factor);
    }
  }
  return rem;
}

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class BarcodeRenderer {
  static generateCode128Svg(text, height = 34) {
    const raw = String(text || 'MASAR').replace(/[^\x20-\x7E]/g, '').slice(0, 64) || 'MASAR';
    const codes = [104];
    let checksum = 104;
    for (let i = 0; i < raw.length; i++) {
      const val = raw.charCodeAt(i) - 32;
      codes.push(val);
      checksum += val * (i + 1);
    }
    codes.push(checksum % 103);
    codes.push(106);

    const quiet = 10;
    let x = quiet;
    let rects = '';
    for (let c = 0; c < codes.length; c++) {
      const pat = CODE128_PATTERNS[codes[c]];
      if (!pat) continue;
      for (let i = 0; i < pat.length; i++) {
        const w = Number(pat[i]);
        if (i % 2 === 0) rects += `<rect x="${x}" y="0" width="${w}" height="${height}" fill="#0f172a"/>`;
        x += w;
      }
    }
    const totalW = x + quiet;
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${totalW} ${height}" class="w-full h-full" preserveAspectRatio="none" shape-rendering="crispEdges"><rect width="${totalW}" height="${height}" fill="#ffffff"/>${rects}</svg>`;
  }

  static encodeQrMatrix(text) {
    const bytes = Array.from(new TextEncoder().encode(String(text || 'MASAR')));
    let spec = null;
    for (let v = 1; v <= 6; v++) {
      if (bytes.length <= QR_V_M[v].dataCW - 2) {
        spec = QR_V_M[v];
        break;
      }
    }
    if (!spec) {
      spec = QR_V_M[6];
      bytes.length = spec.dataCW - 2;
    }

    const bits = [];
    const pushBits = (val, len) => {
      for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
    };
    pushBits(0b0100, 4);
    pushBits(bytes.length, 8);
    bytes.forEach((b) => pushBits(b, 8));

    const maxDataBits = spec.dataCW * 8;
    pushBits(0, Math.min(4, maxDataBits - bits.length));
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

    const finalCW = [];
    for (let i = 0; i < blockSize; i++) {
      for (let b = 0; b < spec.blocks; b++) finalCW.push(dataBlocks[b][i]);
    }
    for (let i = 0; i < spec.ecCW; i++) {
      for (let b = 0; b < spec.blocks; b++) finalCW.push(ecBlocks[b][i]);
    }

    const n = spec.size;
    const mat = Array.from({ length: n }, () => new Int8Array(n));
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
          const dark = inBox && (dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4));
          setFunc(r, c, dark);
        }
      }
    };

    drawFinder(0, 0);
    drawFinder(0, n - 7);
    drawFinder(n - 7, 0);

    for (let i = 8; i < n - 8; i++) {
      setFunc(6, i, i % 2 === 0);
      setFunc(i, 6, i % 2 === 0);
    }

    for (const cr of spec.align) {
      for (const cc of spec.align) {
        if (isFunc[cr][cc]) continue;
        for (let dr = -2; dr <= 2; dr++) {
          for (let dc = -2; dc <= 2; dc++) {
            setFunc(cr + dr, cc + dc, Math.max(Math.abs(dr), Math.abs(dc)) !== 1);
          }
        }
      }
    }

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
    setFunc(n - 8, 8, true);

    const allBits = [];
    finalCW.forEach((cw) => {
      for (let i = 7; i >= 0; i--) allBits.push((cw >> i) & 1);
    });
    let bitIdx = 0;
    let upward = true;
    for (let col = n - 1; col >= 1; col -= 2) {
      if (col === 6) col--;
      for (let step = 0; step < n; step++) {
        const r = upward ? n - 1 - step : step;
        for (let dx = 0; dx < 2; dx++) {
          const c = col - dx;
          if (!isFunc[r][c]) mat[r][c] = bitIdx < allBits.length ? allBits[bitIdx++] : 0;
        }
      }
      upward = !upward;
    }

    const maskIdx = 0;
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        if (!isFunc[r][c] && (r + c) % 2 === 0) mat[r][c] ^= 1;
      }
    }

    const fmtData = (0b00 << 3) | maskIdx;
    let rem = fmtData << 10;
    for (let i = 14; i >= 10; i--) {
      if ((rem >> i) & 1) rem ^= 0x537 << (i - 10);
    }
    const fmtBits = ((fmtData << 10) | rem) ^ 0x5412;
    const getFmtBit = (i) => (fmtBits >> i) & 1;
    for (let i = 0; i <= 5; i++) mat[8][i] = getFmtBit(14 - i);
    mat[8][7] = getFmtBit(8);
    mat[8][8] = getFmtBit(7);
    mat[7][8] = getFmtBit(6);
    for (let i = 0; i <= 5; i++) mat[5 - i][8] = getFmtBit(5 - i);
    for (let i = 0; i <= 6; i++) mat[n - 1 - i][8] = getFmtBit(14 - i);
    for (let i = 0; i <= 7; i++) mat[8][n - 8 + i] = getFmtBit(7 - i);

    return mat;
  }

  static generateQrSvg(text) {
    const mat = BarcodeRenderer.encodeQrMatrix(text);
    const n = mat.length;
    const quiet = 4;
    const total = n + quiet * 2;
    let pathD = '';
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        if (mat[r][c]) pathD += `M${c + quiet},${r + quiet}h1v1h-1z`;
      }
    }
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${total} ${total}" class="w-full h-full" shape-rendering="crispEdges"><rect width="${total}" height="${total}" fill="#ffffff"/><path d="${pathD}" fill="#0f172a"/></svg>`;
  }

  static buildCode39Svg(text, height = 40) {
    return BarcodeRenderer.generateCode128Svg(text, height);
  }

  static buildThermalLabelHtml({ code = '', serial = '', stageName = '', dateStr = '', includeQr = true, includeBarcode = true } = {}) {
    const payload = serial || code || 'MASAR';
    const qrSvg = includeQr ? BarcodeRenderer.generateQrSvg(payload) : '';
    const barSvg = includeBarcode ? BarcodeRenderer.generateCode128Svg(payload, 28) : '';
    return `<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Label ${esc(payload)}</title>
<style>
  @page { size: 50mm 30mm; margin: 0; }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { width: 50mm; height: 30mm; display: flex; align-items: center; justify-content: center; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; background: #fff; color: #0f172a; }
  .label-card { width: 47mm; height: 27mm; border: 0.35mm solid #0f172a; border-radius: 1mm; padding: 1.5mm; display: flex; flex-direction: column; justify-content: space-between; }
  .top { display: flex; gap: 1.5mm; align-items: center; }
  .qr-col { width: 16mm; height: 16mm; flex-shrink: 0; }
  .meta { flex: 1; min-width: 0; font-size: 6pt; line-height: 1.25; }
  .meta .code { font-size: 7.5pt; font-weight: 800; word-break: break-all; }
  .meta .sn { font-size: 6pt; font-weight: 700; word-break: break-all; margin-top: 0.5mm; }
  .meta .sub { font-size: 5pt; color: #475569; margin-top: 0.6mm; }
  .barcode-row { width: 100%; height: 6.5mm; margin-top: 0.6mm; }
  .barcode-row svg { width: 100%; height: 100%; }
</style></head>
<body onload="window.focus(); window.print(); window.close();">
  <div class="label-card">
    <div class="top">
      ${includeQr ? `<div class="qr-col">${qrSvg}</div>` : ''}
      <div class="meta">
        <div class="code">${esc(code || 'MASAR')}</div>
        <div class="sn">${esc(payload)}</div>
        <div class="sub">${esc(stageName || 'MASAR')}${dateStr ? ` · ${esc(dateStr)}` : ''}</div>
      </div>
    </div>
    ${includeBarcode ? `<div class="barcode-row">${barSvg}</div>` : ''}
  </div>
</body></html>`;
  }

  static printThermalLabel(opts) {
    const html = BarcodeRenderer.buildThermalLabelHtml(opts);
    const win = window.open('', '_blank', 'width=480,height=320');
    if (win) {
      win.document.open();
      win.document.write(html);
      win.document.close();
      return true;
    }
    window.print();
    return false;
  }
}
