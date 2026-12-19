/**
 * StageConfigService — frontend 1:1 mirror of backend/masar_core/services/stage_config_service.py.
 */
import { defaultServerClient } from '../core/ServerClient.js';

export class StageConfigService {
  static listBomComponents(puId, { q = '', isTraceable = '' } = {}, client = defaultServerClient) {
    const qs = new URLSearchParams({ pu_id: puId });
    if (q) qs.set('q', q);
    if (isTraceable !== '') qs.set('is_traceable', String(isTraceable));
    return client.get(`/settings/bom-components?${qs.toString()}`);
  }

  static createBomComponent(puId, payload, client = defaultServerClient) {
    return client.post('/settings/bom-components', { ...payload, pu_id: puId });
  }

  static updateBomComponent(puId, componentId, payload, client = defaultServerClient) {
    return client.put(`/settings/bom-components/${encodeURIComponent(componentId)}`, { ...payload, pu_id: puId });
  }

  static deleteBomComponent(puId, componentId, client = defaultServerClient) {
    return client.delete(`/settings/bom-components/${encodeURIComponent(componentId)}?pu_id=${encodeURIComponent(puId)}`);
  }

  static listProperties(puId, client = defaultServerClient) {
    return client.get(`/settings/component-properties?pu_id=${encodeURIComponent(puId)}`);
  }

  static createProperty(puId, payload, client = defaultServerClient) {
    return client.post('/settings/component-properties', { ...payload, pu_id: puId });
  }

  static updateProperty(puId, paramKey, payload, client = defaultServerClient) {
    return client.put(`/settings/component-properties/${encodeURIComponent(paramKey)}`, { ...payload, pu_id: puId });
  }

  static deleteProperty(puId, paramKey, client = defaultServerClient) {
    return client.delete(`/settings/component-properties/${encodeURIComponent(paramKey)}?pu_id=${encodeURIComponent(puId)}`);
  }

  static listStages(puId, client = defaultServerClient) {
    return client.get(`/settings/stages?pu_id=${encodeURIComponent(puId)}`);
  }

  static createStage(puId, payload, client = defaultServerClient) {
    return client.post('/settings/stages', { ...payload, pu_id: puId });
  }

  static updateStage(stageId, payload, client = defaultServerClient) {
    return client.put(`/settings/stages/${stageId}`, payload);
  }

  static deleteStage(stageId, client = defaultServerClient) {
    return client.delete(`/settings/stages/${stageId}`);
  }

  static reorderStages(puId, payload, client = defaultServerClient) {
    return client.post('/settings/stages/reorder', { ...payload, pu_id: puId });
  }
}
