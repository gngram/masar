/**
 * CsvImportModal — reusable bulk CSV upload modal with columns guide, sample CSV download,
 * loading state, and structured row-level validation error table.
 * Supports modes: 'bom', 'parameters', 'bom-lot'.
 */
import { GuiComponent } from './GuiComponent.js';
import { ModalDialog } from './ModalDialog.js';
import { toast } from './ToastNotifier.js';
import { defaultFileManager } from '../core/FileManager.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class CsvImportModal extends GuiComponent {
  constructor({ fileManager = defaultFileManager } = {}) {
    super(null);
    this.fileManager = fileManager;
    this.modal = new ModalDialog({
      id: 'modal-settings-csv-import',
      maxWidth: 'max-w-2xl',
      headerClass: 'bg-gradient-to-r from-[#0f1d3a] to-[#1a315e] text-white',
      closeBtnClass: 'text-slate-300 hover:text-white',
    });
  }

  render() {
    return this;
  }

  open({
    mode = 'bom',
    puId = '',
    stageKey = '',
    sampleRows = null,
    onSuccess = null,
  } = {}) {
    const specs = {
      bom: {
        title: '📤 Bulk Import Bill of Materials (CSV)',
        subtitle: 'Upload procured or manufactured component definitions into this Production Unit.',
        filename: 'master_bom_template.csv',
        required: 'component_id, component_name',
        optional: 'category, is_traceable (true/false), description',
        defaultSample: [
          ['component_id', 'component_name', 'category', 'is_traceable', 'description'],
          ['OPT-LENS-01', 'Precision Focusing Lens', 'Optics', 'true', 'Serialized optical lens'],
          ['SCR-M3-06', 'M3 x 6mm Socket Screw', 'Fasteners', 'false', 'Bulk consumable fastener'],
        ],
      },
      parameters: {
        title: '📤 Bulk Import Recorded Parameters (CSV)',
        subtitle: 'Define tracking & quality parameters supporting all 6 data types.',
        filename: 'recorded_parameters_template.csv',
        required: 'property_key (or param_key), property_name (or name)',
        optional: 'data_type (TEXT|NUMERIC|BOOLEAN|SELECT|RADIO|PDF), unit, options (pipe | separated), default_value, is_required, is_critical, description',
        defaultSample: [
          ['param_key', 'name', 'data_type', 'unit', 'options', 'default_value', 'is_required', 'is_critical', 'description'],
          ['serial_label', 'Manufacturer Label', 'TEXT', '', '', '', 'false', 'false', 'Free text note'],
          ['insertion_loss_db', 'Insertion Loss', 'NUMERIC', 'dB', '', '', 'true', 'true', 'Measured optical loss'],
          ['coc_verified', 'CoC Verified', 'BOOLEAN', '', '', 'true', 'true', 'false', 'Certificate received'],
          ['physical_condition', 'Physical Condition', 'SELECT', '', 'OK|DAMAGED|QUARANTINE', 'OK', 'true', 'true', 'Incoming condition'],
          ['test_status', 'Test Status', 'RADIO', '', 'PASS|FAIL', 'PASS', 'true', 'true', 'Functional test result'],
          ['calibration_pdf', 'Calibration Certificate', 'PDF', '', '', '', 'false', 'false', 'Attach calibration PDF'],
        ],
      },
      'bom-lot': {
        title: '📤 Upload Received BoM Lot (CSV)',
        subtitle: `Bulk register received components into Work Center ${stageKey}.`,
        filename: `bom_lot_template_${stageKey || 'intake'}.csv`,
        required: 'component_id, component_name, is_traceable, po_number, batch_lot, quantity',
        optional: 'serial_numbers (semicolon/comma separated for traced), physical_condition, manufacturer, coc_received, inspection_status, defect_reason, internal_component_id',
        defaultSample: [
          ['component_id', 'component_name', 'is_traceable', 'po_number', 'batch_lot', 'quantity', 'serial_numbers', 'physical_condition', 'manufacturer', 'coc_received', 'inspection_status', 'defect_reason'],
          ['OPT-LENS-01', 'Precision Focusing Lens', 'true', 'PO-2026-001', 'LOT-A1', '2', 'OPT-SN-001;OPT-SN-002', 'OK', 'VendorX', 'true', 'OK', ''],
          ['SCR-M3-06', 'M3 x 6mm Socket Screw', 'false', 'PO-2026-001', 'LOT-B1', '100', '', 'OK', 'FastenCo', 'true', 'OK', ''],
        ],
      },
    };
    const cfg = specs[mode] || specs.bom;
    const rowsToDownload = Array.isArray(sampleRows) && sampleRows.length > 0 ? sampleRows : cfg.defaultSample;

    this.modal.open(
      cfg.title,
      `
        <div class="space-y-4 text-xs">
          <div class="p-3.5 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="font-extrabold text-slate-800 uppercase tracking-wider text-[10px]">CSV Column Specification</span>
              <button type="button" id="csv-btn-sample" class="px-2.5 py-1 rounded-lg bg-white border border-indigo-200 text-indigo-700 hover:bg-indigo-50 font-bold text-[11px]">
                ⬇️ Download Sample CSV
              </button>
            </div>
            <div><span class="font-bold text-emerald-700">Required:</span> <span class="font-mono text-[11px] text-slate-700">${esc(cfg.required)}</span></div>
            <div><span class="font-bold text-slate-600">Optional:</span> <span class="font-mono text-[11px] text-slate-600">${esc(cfg.optional)}</span></div>
          </div>

          <form id="csv-import-form" class="space-y-3">
            <div>
              <label class="block font-bold text-gray-700 mb-1.5" for="csv-file-input">Select CSV File (.csv)</label>
              <input type="file" id="csv-file-input" accept=".csv,text/csv" required
                     class="w-full text-xs text-gray-700 file:mr-3 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-xs file:font-bold file:bg-indigo-50 file:text-indigo-700 hover:file:bg-indigo-100 border border-gray-300 rounded-lg p-1.5">
            </div>

            <div id="csv-import-errors" class="hidden rounded-xl bg-rose-50 border border-rose-200 overflow-hidden">
              <div id="csv-import-errors-hdr" class="px-3 py-2 bg-rose-100/80 text-rose-900 font-bold text-[11px]"></div>
              <div class="max-h-52 overflow-y-auto">
                <table class="w-full text-left text-[11px]">
                  <thead class="bg-rose-50 text-rose-700 font-bold uppercase text-[10px]">
                    <tr>
                      <th class="px-3 py-1.5">Row</th>
                      <th class="px-3 py-1.5">Item / Key</th>
                      <th class="px-3 py-1.5">Field</th>
                      <th class="px-3 py-1.5">Error</th>
                    </tr>
                  </thead>
                  <tbody id="csv-import-errors-body" class="divide-y divide-rose-100"></tbody>
                </table>
              </div>
            </div>

            <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
              <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600 hover:bg-gray-50">Cancel</button>
              <button type="submit" id="csv-btn-submit" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold shadow-sm">
                📤 Validate &amp; Upload CSV
              </button>
            </div>
          </form>
        </div>`,
      { subtitle: cfg.subtitle }
    );

    const body = this.modal.body;
    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    body.querySelector('#csv-btn-sample')?.addEventListener('click', () => {
      this.fileManager.downloadCsv(cfg.filename, rowsToDownload);
    });

    body.querySelector('#csv-import-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const file = body.querySelector('#csv-file-input')?.files?.[0];
      if (!file) return;
      const errBox = body.querySelector('#csv-import-errors');
      const errHdr = body.querySelector('#csv-import-errors-hdr');
      const errBody = body.querySelector('#csv-import-errors-body');
      const submitBtn = body.querySelector('#csv-btn-submit');
      errBox.classList.add('hidden');
      submitBtn.disabled = true;
      submitBtn.textContent = '⏳ Validating & Uploading...';

      try {
        let res;
        if (mode === 'bom') res = await this.fileManager.importBomComponentsCsv(puId, file);
        else if (mode === 'parameters') res = await this.fileManager.importParametersCsv(puId, file);
        else res = await this.fileManager.importBomLotCsv(puId, stageKey, file);

        const data = res?.data || res || {};
        const c = data.created_count ?? res?.created_count ?? 0;
        const u = data.updated_count ?? res?.updated_count ?? 0;
        toast.show(`CSV imported: ${c} created, ${u} updated.`, 'success');
        this.modal.close();
        if (typeof onSuccess === 'function') await onSuccess(res);
      } catch (err) {
        const list =
          (Array.isArray(err.errors) && err.errors.length > 0 && err.errors) ||
          (Array.isArray(err.payload?.data?.errors) && err.payload.data.errors) ||
          [{ row: '-', error: err.message }];
        errHdr.textContent = `Validation failed (${list.length} error${list.length === 1 ? '' : 's'}): ${err.message}`;
        errBody.innerHTML = list
          .map(
            (rowErr) => `
            <tr>
              <td class="px-3 py-1.5 font-mono text-rose-800">${esc(rowErr.row ?? '-')}</td>
              <td class="px-3 py-1.5 font-mono text-slate-700">${esc(rowErr.component_id || rowErr.param_key || rowErr.key || '—')}</td>
              <td class="px-3 py-1.5 font-mono text-slate-600">${esc(rowErr.field || '—')}</td>
              <td class="px-3 py-1.5 text-rose-700 font-medium">${esc(rowErr.error || rowErr.message || String(rowErr))}</td>
            </tr>`
          )
          .join('');
        errBox.classList.remove('hidden');
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = '📤 Validate & Upload CSV';
      }
    });
  }
}
