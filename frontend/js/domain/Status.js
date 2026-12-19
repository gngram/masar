/**
 * Operational Status oversight classes: StockStatus, ProcurementStatus, ProductionStatus.
 * 1:1 mirror of masar_core/domain/status.py.
 */
import { defaultServerClient } from '../core/ServerClient.js';

export class StockStatus {
  constructor(data = {}) {
    this.productionUnitId = data.production_unit_id || null;
    this.totalSkus = Number(data.total_skus || 0);
    this.totalItemsInStock = Number(data.total_items_in_stock || 0);
    this.lowStockAlertsCount = Number(data.low_stock_alerts_count || 0);
    this.quarantinedItemsCount = Number(data.quarantined_items_count || 0);
    this.summary = data.summary || {};
    this.items = Array.isArray(data.items) ? data.items : [];
  }

  static async fetch(puId = '', client = defaultServerClient) {
    const qs = puId ? `?pu_id=${encodeURIComponent(puId)}` : '';
    const res = await client.get(`/cards/stock${qs}`);
    return new StockStatus(res.data || res);
  }
}

export class ProcurementStatus {
  constructor(data = {}) {
    this.productionUnitId = data.production_unit_id || null;
    this.openOrdersCount = Number(data.open_orders_count || 0);
    this.pendingDeliveryCount = Number(data.pending_delivery_count || 0);
    this.monthlySpendUsd = Number(data.monthly_spend_usd || 0);
    this.summary = data.summary || {};
    this.orders = Array.isArray(data.orders) ? data.orders : [];
  }

  static async fetch(puId = '', client = defaultServerClient) {
    const qs = puId ? `?pu_id=${encodeURIComponent(puId)}` : '';
    const res = await client.get(`/cards/procurement${qs}`);
    return new ProcurementStatus(res.data || res);
  }
}

export class ProductionStatus {
  constructor(data = {}) {
    this.productionUnitId = data.production_unit_id || null;
    this.finalStage = data.final_stage || null;
    this.finalStageReleasedCount = Number(data.final_stage_released_count || 0);
    this.totalAvailableComponents = Number(data.total_available_components || 0);
    this.totalFaultyComponents = Number(data.total_faulty_components || 0);
    this.totalOperationalUnits = Number(data.total_operational_units || 0);
    this.unitAvailability = Array.isArray(data.unit_availability) ? data.unit_availability : [];
    this.finalStageOutputs = Array.isArray(data.final_stage_outputs) ? data.final_stage_outputs : [];
    this.summary = data.summary || {};
    this.units = Array.isArray(data.units) ? data.units : [];
  }

  static async fetch(puId = '', client = defaultServerClient) {
    const qs = puId ? `?pu_id=${encodeURIComponent(puId)}` : '';
    const res = await client.get(`/cards/production-status${qs}`);
    return new ProductionStatus(res.data || res);
  }
}
