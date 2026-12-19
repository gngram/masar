/**
 * ComponentFlowService — frontend 1:1 mirror of backend/masar_core/services/component_flow_service.py.
 */
import { defaultServerClient } from '../core/ServerClient.js';

export class ComponentFlowService {
  static _stageBase(puId, stageKey) {
    return `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}`;
  }

  static getNextComponentId(puId, stageKey, { productCode = '', prefix = '' } = {}, client = defaultServerClient) {
    const qs = new URLSearchParams();
    if (productCode) qs.set('product_code', productCode);
    if (prefix) qs.set('prefix', prefix);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return client.get(`${this._stageBase(puId, stageKey)}/next-id${suffix}`);
  }

  static listAvailableInputs(puId, stageKey, query = '', client = defaultServerClient) {
    const qs = query ? `?q=${encodeURIComponent(query)}` : '';
    return client.get(`${this._stageBase(puId, stageKey)}/available-inputs${qs}`);
  }

  static reserveComponent(puId, stageKey, productId, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/reserve/${productId}`, {});
  }

  static releaseComponent(puId, stageKey, productId, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/release/${productId}`, {});
  }

  static listStageProducts(puId, stageKey, params = {}, client = defaultServerClient) {
    const qs = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return client.get(`${this._stageBase(puId, stageKey)}/products${suffix}`);
  }

  static recordFinishedProduct(puId, stageKey, payload, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/products`, payload);
  }

  static getProductDetail(puId, productId, client = defaultServerClient) {
    return client.get(`/auth/production-units/${puId}/products/${productId}`);
  }

  static updateProductDetail(puId, stageKey, productId, payload, client = defaultServerClient) {
    return client.put(`${this._stageBase(puId, stageKey)}/products/${productId}`, payload);
  }

  static getProductBomChain(puId, productId, client = defaultServerClient) {
    return client.get(`/auth/production-units/${puId}/products/${productId}/bom`);
  }

  static inspectProduct(puId, productId, payload, client = defaultServerClient) {
    return client.post(`/auth/production-units/${puId}/inspect/${productId}`, payload);
  }

  static dropFaultyProduct(puId, stageKey, productId, payload, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/products/${productId}/drop`, payload);
  }

  static resolveFaultyProduct(puId, stageKey, productId, payload, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/products/${productId}/resolve-faulty`, payload);
  }

  static replaceInputComponent(puId, stageKey, productId, payload, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/replace-input/${productId}`, payload);
  }

  static discardInputAsFaulty(puId, stageKey, productId, payload, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/discard-input/${productId}`, payload);
  }

  static recordStageParameters(puId, stageKey, payload, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/record-parameters`, payload);
  }
}
