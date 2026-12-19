/**
 * WipService — frontend 1:1 mirror of backend/masar_core/services/wip_service.py.
 */
import { defaultServerClient } from '../core/ServerClient.js';

export class WipService {
  static _wipBase(puId, stageKey) {
    return `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/wip-outputs`;
  }

  static listWips(puId, stageKey, client = defaultServerClient) {
    return client.get(this._wipBase(puId, stageKey));
  }

  static startWip(puId, stageKey, payload, client = defaultServerClient) {
    return client.post(this._wipBase(puId, stageKey), payload);
  }

  static getWip(puId, stageKey, wipId, client = defaultServerClient) {
    return client.get(`${this._wipBase(puId, stageKey)}/${wipId}`);
  }

  static updateWip(puId, stageKey, wipId, payload, client = defaultServerClient) {
    return client.put(`${this._wipBase(puId, stageKey)}/${wipId}`, payload);
  }

  static cancelWip(puId, stageKey, wipId, client = defaultServerClient) {
    return client.delete(`${this._wipBase(puId, stageKey)}/${wipId}`);
  }

  static bindSubcomponent(puId, stageKey, wipId, payload, client = defaultServerClient) {
    return client.post(`${this._wipBase(puId, stageKey)}/${wipId}/subcomponents`, payload);
  }

  static removeSubcomponent(puId, stageKey, wipId, sourceProductId, client = defaultServerClient) {
    return client.delete(
      `${this._wipBase(puId, stageKey)}/${wipId}/subcomponents?source_product_id=${encodeURIComponent(sourceProductId)}`
    );
  }

  static finishWip(puId, stageKey, wipId, payload = {}, client = defaultServerClient) {
    return client.post(`${this._wipBase(puId, stageKey)}/${wipId}/finish`, payload);
  }
}
