/**
 * FileManager — PDF attachments, workstation instructions PDF/slides, and CSV imports.
 * 1:1 mirror of masar_core/managers/file_manager.py.
 */
import { defaultServerClient } from './ServerClient.js';

export class FileManager {
  constructor(client = defaultServerClient) {
    this.client = client;
  }

  async uploadInstructionsPdf(stageId, file, title = '', enable = true) {
    const form = new FormData();
    form.append('file', file);
    if (title) form.append('title', title);
    form.append('enable', enable ? 'true' : 'false');
    return this.client.post(`/settings/stages/${stageId}/instructions-pdf`, form);
  }

  async deleteInstructionsPdf(stageId) {
    return this.client.delete(`/settings/stages/${stageId}/instructions-pdf`);
  }

  async getInstructionsSlidesMeta(puId, stageKey) {
    return this.client.get(
      `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/instructions-pdf/slides`
    );
  }

  async fetchSlideBlob(url) {
    return this.client.fetchBlob(url);
  }

  async uploadParameterPdf(puId, stageKey, paramKey, file, productId = '') {
    const form = new FormData();
    form.append('param_key', paramKey);
    form.append('file', file);
    if (productId) form.append('product_id', productId);
    return this.client.post(
      `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/parameter-pdfs`,
      form
    );
  }

  async fetchParameterPdfBlob(puId, attachmentId, download = false) {
    const qs = download ? '?download=1' : '';
    return this.client.fetchBlob(
      `/auth/production-units/${puId}/parameter-pdfs/${encodeURIComponent(attachmentId)}${qs}`
    );
  }

  async openParameterPdf(puId, attachmentId, filename = 'document.pdf', download = false) {
    const blob = await this.fetchParameterPdfBlob(puId, attachmentId, download);
    const url = URL.createObjectURL(blob);
    if (download) {
      const a = document.createElement('a');
      a.href = url;
      a.download = filename || 'document.pdf';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } else {
      const win = window.open(url, '_blank', 'noopener');
      if (!win) {
        const a = document.createElement('a');
        a.href = url;
        a.target = '_blank';
        a.rel = 'noopener';
        a.click();
      }
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    }
    return url;
  }

  async importBomComponentsCsv(puId, file) {
    const form = new FormData();
    form.append('file', file);
    return this.client.post(`/settings/bom-components/import-csv?pu_id=${encodeURIComponent(puId)}`, form);
  }

  async importParametersCsv(puId, file) {
    const form = new FormData();
    form.append('file', file);
    return this.client.post(`/settings/component-properties/import-csv?pu_id=${encodeURIComponent(puId)}`, form);
  }

  async importBomLotCsv(puId, stageKey, file) {
    const form = new FormData();
    form.append('file', file);
    return this.client.post(
      `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/import-bom-lot-csv`,
      form
    );
  }

  downloadCsv(filename, rows) {
    const esc = (v) => {
      const s = String(v ?? '');
      return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const content = rows.map((r) => r.map(esc).join(',')).join('\n') + '\n';
    const blob = new Blob([content], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }
}

export const defaultFileManager = new FileManager();
