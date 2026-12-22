/**
 * ReservationService — frontend 1:1 mirror of backend/masar_core/services/reservation_service.py.
 */
import { defaultServerClient } from '../core/ServerClient.js';

export class ReservationService {
  static _stageBase(puId, stageKey) {
    return `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}`;
  }

  static listProcessingItems(puId, stageKey, client = defaultServerClient) {
    return client.get(`${this._stageBase(puId, stageKey)}/processing-items`);
  }

  static reserveByQuantity(puId, stageKey, items, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/reserve-quantity`, { items });
  }

  static releaseReservation(puId, stageKey, productId, quantity = null, client = defaultServerClient) {
    const body = quantity !== null && quantity !== undefined ? { quantity } : {};
    return client.post(`${this._stageBase(puId, stageKey)}/release/${productId}`, body);
  }

  static saveProcessingDraft(puId, stageKey, payload, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/save-processing`, payload);
  }

  static finishProcessingItems(puId, stageKey, payload, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/finish-processing`, payload);
  }

  static reworkFaultyItem(puId, stageKey, productId, payload = {}, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/rework-faulty/${productId}`, payload);
  }

  static attachSubcomponent(puId, stageKey, targetProductId, payload = {}, client = defaultServerClient) {
    return client.post(`${this._stageBase(puId, stageKey)}/attach-subcomponent/${targetProductId}`, payload);
  }
}
