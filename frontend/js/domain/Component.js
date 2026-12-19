/**
 * Component hierarchy: Component -> BomComponent, TrackedComponent.
 * 1:1 mirror of masar_core/domain/component.py.
 */
import { ComponentStatus, InspectionStatus } from '../core/enums.js';
import { defaultServerClient } from '../core/ServerClient.js';

export class Component {
  constructor(data = {}) {
    this.id = data.id || null;
    this.productionUnitId = data.production_unit_id || null;
    this.code = String(data.code || data.component_id || data.product_code || '').trim();
    this.name = String(data.name || data.component_name || data.product_name || this.code).trim();
    this.unit = String(data.unit || 'PCS').trim();
    this.isTraceable = data.is_traceable !== false;
    this.createdAt = data.created_at || null;
  }

  toJSON() {
    throw new Error('toJSON must be implemented by subclass');
  }
}

export class BomComponent extends Component {
  constructor(data = {}) {
    super(data);
    this.componentId = String(data.component_id || this.code);
    this.componentName = String(data.component_name || this.name);
    this.description = String(data.description || '');
    this.category = String(data.category || '');
    this.supplier = String(data.supplier || '');
    this.specifications = data.specifications && typeof data.specifications === 'object' ? { ...data.specifications } : {};
    this.isActive = data.is_active !== false;
    this.updatedAt = data.updated_at || null;
  }

  static fromJSON(json) {
    return new BomComponent(json || {});
  }

  toJSON() {
    return {
      id: this.id,
      production_unit_id: this.productionUnitId,
      component_id: this.componentId,
      component_name: this.componentName,
      description: this.description,
      category: this.category,
      supplier: this.supplier,
      unit: this.unit,
      specifications: { ...this.specifications },
      is_traceable: this.isTraceable,
      is_active: this.isActive,
      created_at: this.createdAt,
      updated_at: this.updatedAt,
    };
  }
}

export class TrackedComponent extends Component {
  constructor(data = {}) {
    super(data);
    this.stageKey = String(data.stage_key || '').trim().toUpperCase();
    this.serialNumber = String(data.serial_number || '');
    this.productCode = String(data.product_code || this.code);
    this.productName = String(data.product_name || this.name);
    this.status = String(data.status || ComponentStatus.AVAILABLE);
    this.inspectionStatus = String(data.inspection_status || InspectionStatus.OK);
    this.defectReason = String(data.defect_reason || '');
    this.componentOrigin = String(data.component_origin || 'PROCURED');
    this.immutableFields = data.immutable_fields && typeof data.immutable_fields === 'object' ? { ...data.immutable_fields } : {};
    this.bomComponents = Array.isArray(data.bom_components) ? [...data.bom_components] : [];
    this.parameterValues = data.parameter_values && typeof data.parameter_values === 'object' ? { ...data.parameter_values } : {};
    this.reservedBy = String(data.reserved_by || '');
    this.reservedByName = String(data.reserved_by_name || '');
    this.reservedForStage = String(data.reserved_for_stage || '');
    this.reservedAt = data.reserved_at || null;
    this.consumedByProductId = data.consumed_by_product_id || null;
    this.consumedInStage = String(data.consumed_in_stage || '');
    this.consumedAt = data.consumed_at || null;
    this.createdBy = String(data.created_by || '');
  }

  get quantity() {
    return Number(this.immutableFields.Quantity ?? this.immutableFields.quantity ?? 1) || 1;
  }

  get isFaulty() {
    return this.inspectionStatus === InspectionStatus.FAULTY || this.status === ComponentStatus.REJECTED;
  }

  static fromJSON(json) {
    return new TrackedComponent(json || {});
  }

  async reserve(puId, stageKey, client = defaultServerClient) {
    return client.post(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/reserve/${this.id}`, {});
  }

  async release(puId, stageKey, client = defaultServerClient) {
    return client.post(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/release/${this.id}`, {});
  }

  async dropFaulty(puId, stageKey, reason, client = defaultServerClient) {
    return client.post(
      `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products/${this.id}/drop`,
      { drop_reason: reason }
    );
  }

  async resolveFaulty(puId, stageKey, action, notes = '', client = defaultServerClient) {
    return client.post(
      `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products/${this.id}/resolve-faulty`,
      { action, notes }
    );
  }

  async fetchBomTree(puId, client = defaultServerClient) {
    return client.get(`/auth/production-units/${puId}/products/${this.id}/bom`);
  }

  static async findWhereUsed(puId, productId, client = defaultServerClient) {
    const res = await client.get(`/auth/production-units/${puId}/products/${productId}/bom`);
    return Array.isArray(res?.where_used) ? res.where_used : [];
  }

  toJSON() {
    return {
      id: this.id,
      production_unit_id: this.productionUnitId,
      stage_key: this.stageKey,
      serial_number: this.serialNumber,
      product_code: this.productCode,
      product_name: this.productName,
      status: this.status,
      inspection_status: this.inspectionStatus,
      defect_reason: this.defectReason,
      component_origin: this.componentOrigin,
      is_traceable: this.isTraceable,
      is_faulty: this.isFaulty,
      immutable_fields: { ...this.immutableFields },
      bom_components: [...this.bomComponents],
      bom_count: this.bomComponents.length,
      parameter_values: { ...this.parameterValues },
      reserved_by: this.reservedBy,
      reserved_by_name: this.reservedByName,
      reserved_for_stage: this.reservedForStage,
      reserved_at: this.reservedAt,
      consumed_by_product_id: this.consumedByProductId,
      consumed_in_stage: this.consumedInStage,
      consumed_at: this.consumedAt,
      created_by: this.createdBy,
      created_at: this.createdAt,
    };
  }
}
