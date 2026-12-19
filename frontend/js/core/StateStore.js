/**
 * StateStore — client-side state/cache mirror of masar_core/managers/database_manager.py.
 */
import { defaultServerClient } from './ServerClient.js';

export class StateStore {
  constructor(client = defaultServerClient) {
    this.client = client;
    this.activePuId = sessionStorage.getItem('masar_active_tenant_pu_id') || '';
    this.productionUnits = [];
    this.workUnitsByPU = new Map();
    this._listeners = new Map();
  }

  setActivePuId(puId) {
    this.activePuId = String(puId || '');
    if (this.activePuId) {
      sessionStorage.setItem('masar_active_tenant_pu_id', this.activePuId);
    } else {
      sessionStorage.removeItem('masar_active_tenant_pu_id');
    }
    this.emit('activePuChanged', this.activePuId);
  }

  getActivePuId() {
    const params = new URLSearchParams(window.location.search);
    return params.get('pu') || this.activePuId || (this.productionUnits[0]?.id ?? '');
  }

  subscribe(event, fn) {
    if (!this._listeners.has(event)) {
      this._listeners.set(event, new Set());
    }
    this._listeners.get(event).add(fn);
    return () => this._listeners.get(event)?.delete(fn);
  }

  emit(event, payload) {
    const handlers = this._listeners.get(event);
    if (!handlers) return;
    handlers.forEach((fn) => {
      try {
        fn(payload);
      } catch (err) {
        console.error(`StateStore listener error (${event}):`, err);
      }
    });
  }

  async checkHealth() {
    const resp = await fetch('/healthz');
    return resp.json();
  }

  static formatCurrency(amount, currency = 'USD') {
    const num = Number(amount || 0);
    try {
      return new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency: currency || 'USD',
        maximumFractionDigits: 2,
      }).format(Number.isFinite(num) ? num : 0);
    } catch {
      return `${currency || 'USD'} ${(Number.isFinite(num) ? num : 0).toFixed(2)}`;
    }
  }

  static formatDate(dateStr) {
    if (!dateStr) return '—';
    const d = new Date(dateStr);
    if (Number.isNaN(d.getTime())) return String(dateStr);
    return d.toLocaleDateString('en-GB', { year: 'numeric', month: 'short', day: '2-digit' });
  }

  static formatDateTime(dateStr) {
    if (!dateStr) return '—';
    const d = new Date(dateStr);
    if (Number.isNaN(d.getTime())) return String(dateStr);
    return d.toLocaleString('en-GB', {
      year: 'numeric',
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  static formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (!Number.isFinite(n) || n <= 0) return '0 B';
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  static getStageIcon(stageKey, stageRole = '') {
    const role = String(stageRole || '').toUpperCase();
    if (role === 'INTAKE') return '📥';
    if (role === 'INCOMING_INSPECTION') return '🔍';
    if (role === 'STORE') return '📦';
    if (role === 'BUILD') return '⚙️';
    if (role === 'TEST') return '🔬';
    if (role === 'PACKAGE') return '🎁';
    if (role === 'RELEASE') return '🛡️';
    const k = String(stageKey || '').toUpperCase();
    if (k.includes('RECEIVE') || k.includes('INTAKE')) return '📥';
    if (k.includes('VERIFY') || k.includes('INSPECT')) return '🔍';
    if (k.includes('STORE') || k.includes('STOCK')) return '📦';
    if (k.includes('KIT')) return '📋';
    if (k.includes('BUILD') || k.includes('ASSEM') || k.includes('SUB')) return '⚙️';
    if (k.includes('CALIBRAT') || k.includes('ALIGN')) return '📐';
    if (k.includes('TEST') || k.includes('QA')) return '🔬';
    if (k.includes('PACK')) return '🎁';
    if (k.includes('RELEASE') || k.includes('SHIP')) return '🛡️';
    return '⚡';
  }

  static isProductFaulty(product) {
    if (!product || typeof product !== 'object') return false;
    if (product.is_faulty === true) return true;
    const insp = String(product.inspection_status || '').toUpperCase();
    const st = String(product.status || '').toUpperCase();
    if (insp === 'FAULTY' || st === 'FAULTY' || st === 'REJECTED') return true;
    const badCond = new Set(['DAMAGED', 'FAULTY', 'DEFECTIVE', 'FAIL', 'FAILED', 'REJECTED', 'BROKEN', 'NG']);
    const badTest = new Set(['FAIL', 'FAILED', 'FAULTY', 'NG', 'REJECTED']);
    const sources = [product.parameter_values, product.immutable_fields];
    for (const src of sources) {
      if (!src || typeof src !== 'object') continue;
      const rawCond = src.physical_condition ?? src['Physical Condition'];
      const condVal = String((rawCond && typeof rawCond === 'object') ? rawCond.value : (rawCond ?? '')).trim().toUpperCase();
      if (badCond.has(condVal)) return true;
      const rawTest = src.test_status ?? src['Test Status'];
      const testVal = String((rawTest && typeof rawTest === 'object') ? rawTest.value : (rawTest ?? '')).trim().toUpperCase();
      if (badTest.has(testVal)) return true;
      const rawInv = src.inventory_status ?? src['Inventory Status'];
      const invVal = String((rawInv && typeof rawInv === 'object') ? rawInv.value : (rawInv ?? '')).trim().toUpperCase();
      if (badTest.has(invVal)) return true;
    }
    return false;
  }
}

export const defaultStateStore = new StateStore();
