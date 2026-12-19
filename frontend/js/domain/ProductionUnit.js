/**
 * ProductionUnit domain class.
 * 1:1 mirror of masar_core/domain/production_unit.py.
 */
import { defaultServerClient } from '../core/ServerClient.js';
import { WorkCenterFactory } from './WorkCenters.js';

export class ProductionUnit {
  constructor(data = {}) {
    this.id = data.id || null;
    this.code = String(data.code || '').trim();
    this.name = String(data.name || '').trim();
    this.description = String(data.description || '').trim();
    this.customRoles = Array.isArray(data.custom_roles) ? [...data.custom_roles] : [];
    this.userCount = typeof data.user_count === 'number' ? data.user_count : null;
    this.createdAt = data.created_at || null;
  }

  static fromJSON(json) {
    return new ProductionUnit(json || {});
  }

  toJSON() {
    return {
      id: this.id,
      code: this.code,
      name: this.name,
      description: this.description,
      custom_roles: [...this.customRoles],
      ...(this.userCount !== null ? { user_count: this.userCount } : {}),
      created_at: this.createdAt,
    };
  }

  static async listAll(client = defaultServerClient) {
    const res = await client.get('/auth/production-units');
    return (res.production_units || res.data || []).map((p) => ProductionUnit.fromJSON(p));
  }

  static async listMine(client = defaultServerClient) {
    const res = await client.get('/auth/my-production-units');
    return (res.production_units || res.data || []).map((p) => ProductionUnit.fromJSON(p));
  }

  async fetchWorkUnits(client = defaultServerClient) {
    const res = await client.get(`/auth/production-units/${this.id}/stages`);
    return (res.stages || res.work_units || []).map((s) => WorkCenterFactory.fromJSON(s));
  }
}
