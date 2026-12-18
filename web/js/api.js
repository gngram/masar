/*
 * Masar API Client
 * Manages communication with backend REST APIs and OIDC / Dev Bypass headers
 */

const API_CONFIG = {
  baseUrl: '/api/v1'
};

const AuthState = {
  getToken: () => localStorage.getItem('masar_token'),
  getUser: () => {
    try {
      const u = localStorage.getItem('masar_user');
      return JSON.parse(u || 'null');
    } catch (e) {
      return null;
    }
  },
  isServerAdmin: () => localStorage.getItem('masar_is_server_admin') === 'true',
  setSession: (token, user, isServerAdmin) => {
    localStorage.setItem('masar_token', token);
    localStorage.setItem('masar_user', JSON.stringify(user));
    localStorage.setItem('masar_is_server_admin', isServerAdmin ? 'true' : 'false');
    if (user) {
      if (user.roles) localStorage.setItem('masar_user_roles', JSON.stringify(user.roles));
      if (user.full_name) localStorage.setItem('masar_user_full_name', user.full_name);
      if (user.email) localStorage.setItem('masar_user_email', user.email);
      localStorage.setItem('masar_user_is_server_admin', isServerAdmin ? 'true' : 'false');
    }
  },
  refreshUser: async function() {
    const token = this.getToken();
    if (!token) return null;
    try {
      const resp = await apiFetch('/auth/me');
      if (resp && resp.user) {
        this.setSession(token, resp.user, resp.is_server_admin === true);
        return resp.user;
      }
    } catch (e) {
      if (e && (e.status === 401 || e.status === 403)) {
        this.clearSession();
        return null;
      }
      console.warn('Failed to refresh user:', e);
    }
    return this.getUser();
  },
  clearSession: () => {
    localStorage.removeItem('masar_token');
    localStorage.removeItem('masar_user');
    localStorage.removeItem('masar_is_server_admin');
    localStorage.removeItem('masar_user_roles');
    localStorage.removeItem('masar_user_full_name');
    localStorage.removeItem('masar_user_email');
    localStorage.removeItem('masar_user_is_server_admin');
  }
};

/* Universal JSON fetch helper with Bearer token authentication */
async function apiFetch(endpoint, options = {}) {
  const url = endpoint.startsWith('http') ? endpoint : `${API_CONFIG.baseUrl}${endpoint}`;

  const token = AuthState.getToken();
  const authHeaders = token ? { 'Authorization': `Bearer ${token}` } : {};

  const headers = {
    'Accept': 'application/json',
    ...authHeaders,
    ...(options.headers || {})
  };

  if (options.body && typeof options.body === 'object' && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(options.body);
  }

  try {
    const response = await fetch(url, { ...options, headers });
    const data = await response.json();
    if (!response.ok || (data.success === false)) {
      const errMsg = data.error || data.message || `HTTP error ${response.status}`;
      const err = new Error(errMsg);
      err.status = response.status;
      err.data = data;
      err.errors = Array.isArray(data.errors) ? data.errors : [];
      throw err;
    }
    return data;
  } catch (error) {
    console.error(`[MASAR API Error] ${url}:`, error);
    throw error;
  }
}

/* Card APIs */
const CardAPI = {
  getProductionStatus: (puId) => apiFetch(puId ? `/cards/production-status?pu_id=${encodeURIComponent(puId)}` : '/cards/production-status'),
  getStock: (puId) => apiFetch(puId ? `/cards/stock?pu_id=${encodeURIComponent(puId)}` : '/cards/stock'),
  getProcurement: (puId) => apiFetch(puId ? `/cards/procurement?pu_id=${encodeURIComponent(puId)}` : '/cards/procurement'),
  getSettings: () => apiFetch('/cards/settings')
};

/* Production & Traceability APIs */
const ProductionAPI = {
  getStatus: (puId) => apiFetch(puId ? `/cards/production-status?pu_id=${encodeURIComponent(puId)}` : '/cards/production-status'),
  listUnits: (puId) => apiFetch(puId ? `/production/units?pu_id=${encodeURIComponent(puId)}` : '/production/units'),
  pairUnits: (senderId, receiverId, systemSetId) => 
    apiFetch('/production/pair', {
      method: 'POST',
      body: {
        sender_id: senderId,
        receiver_id: receiverId,
        system_set_id: systemSetId
      }
    }),
  unpairUnit: (unitId) => 
    apiFetch(`/production/units/${unitId}/unpair`, { method: 'POST' }),
  addRework: (unitId, reworkData) =>
    apiFetch(`/production/units/${unitId}/rework`, {
      method: 'POST',
      body: reworkData
    }),
  addDeviation: (unitId, deviationData) =>
    apiFetch(`/production/units/${unitId}/deviations`, {
      method: 'POST',
      body: deviationData
    })
};

/* Stock & Inventory APIs */
const StockAPI = {
  getStock: (puId) => apiFetch(puId ? `/cards/stock?pu_id=${encodeURIComponent(puId)}` : '/cards/stock'),
  listItems: (category, puId) => {
    const params = new URLSearchParams();
    if (category) params.set('category', category);
    if (puId) params.set('pu_id', puId);
    const qs = params.toString();
    return apiFetch(qs ? `/stock/items?${qs}` : '/stock/items');
  },
  createItem: (item) => apiFetch('/stock/items', {
    method: 'POST',
    body: item
  }),
  updateItemCategory: (id, category) => apiFetch(`/stock/items/${id}/category`, {
    method: 'PATCH',
    body: { category }
  }),
  updateItemField: (id, field, value) => apiFetch(`/stock/items/${id}/field`, {
    method: 'PATCH',
    body: { field, value }
  }),
  deleteItem: (id) => apiFetch(`/stock/items/${id}`, {
    method: 'DELETE'
  })
};

/* Procurement APIs */
const ProcurementAPI = {
  getProcurement: (puId) => apiFetch(puId ? `/cards/procurement?pu_id=${encodeURIComponent(puId)}` : '/cards/procurement'),
  listOrders: (puId) => apiFetch(puId ? `/procurement/orders?pu_id=${encodeURIComponent(puId)}` : '/procurement/orders'),
  getOrder: (poId) => apiFetch(`/procurement/orders/${encodeURIComponent(poId)}`),
  createOrder: (orderData) => apiFetch('/procurement/orders', {
    method: 'POST',
    body: orderData
  }),
  addItemToOrder: (poId, itemData) => apiFetch(`/procurement/orders/${encodeURIComponent(poId)}/items`, {
    method: 'POST',
    body: itemData
  }),
  updateOrderStatus: (poId, status) => apiFetch(`/procurement/orders/${encodeURIComponent(poId)}/status`, {
    method: 'POST',
    body: { status }
  }),
  receiveOrder: (poId, receiveData) => apiFetch(`/procurement/orders/${encodeURIComponent(poId)}/receive`, {
    method: 'POST',
    body: receiveData
  }),
  listSuppliers: () => apiFetch('/procurement/suppliers')
};

/* Settings APIs */
const SettingsAPI = {
  getSettings: () => apiFetch('/cards/settings'),

  // Master BoM Components Superset
  listMasterBomComponents: (search, puId) => {
    let url = '/settings/bom-components';
    const params = [];
    if (search) params.push(`search=${encodeURIComponent(search)}`);
    if (puId) params.push(`pu_id=${encodeURIComponent(puId)}`);
    if (params.length) url += '?' + params.join('&');
    return apiFetch(url);
  },
  createMasterBomComponent: (comp, puId) => apiFetch('/settings/bom-components', {
    method: 'POST',
    body: puId ? { ...comp, pu_id: puId } : comp
  }),
  updateMasterBomComponent: (componentId, comp, puId) => apiFetch(`/settings/bom-components/${encodeURIComponent(componentId)}`, {
    method: 'PUT',
    body: puId ? { ...comp, pu_id: puId } : comp
  }),
  deleteMasterBomComponent: (componentId) => apiFetch(`/settings/bom-components/${encodeURIComponent(componentId)}`, {
    method: 'DELETE'
  }),
  importMasterBomCsv: (file, puId = '') => {
    const fd = new FormData();
    fd.append('file', file);
    if (puId) fd.append('pu_id', puId);
    return apiFetch('/settings/bom-components/import-csv', {
      method: 'POST',
      body: fd
    });
  },

  // Master Component Properties Superset (scoped per Production Unit when puId is provided)
  listComponentProperties: (puId = '') => {
    const qs = puId ? `?pu_id=${encodeURIComponent(puId)}` : '';
    return apiFetch(`/settings/component-properties${qs}`);
  },
  createComponentProperty: (prop, puId = '') => apiFetch('/settings/component-properties', {
    method: 'POST',
    body: puId ? { ...prop, pu_id: puId } : prop
  }),
  updateComponentProperty: (propertyKey, prop, puId = '') => {
    const qs = puId ? `?pu_id=${encodeURIComponent(puId)}` : '';
    return apiFetch(`/settings/component-properties/${encodeURIComponent(propertyKey)}${qs}`, {
      method: 'PUT',
      body: puId ? { ...prop, pu_id: puId } : prop
    });
  },
  deleteComponentProperty: (propertyKey, puId = '') => {
    const qs = puId ? `?pu_id=${encodeURIComponent(puId)}` : '';
    return apiFetch(`/settings/component-properties/${encodeURIComponent(propertyKey)}${qs}`, {
      method: 'DELETE'
    });
  },
  importComponentPropertiesCsv: (file, puId = '') => {
    const fd = new FormData();
    fd.append('file', file);
    if (puId) fd.append('pu_id', puId);
    return apiFetch('/settings/component-properties/import-csv', {
      method: 'POST',
      body: fd
    });
  },

  // Stage & Workflow Customization
  listCustomizationStages: (puId) => apiFetch(puId ? `/settings/stages?pu_id=${encodeURIComponent(puId)}` : '/settings/stages'),
  createCustomizationStage: (stageData, puId) => apiFetch('/settings/stages', {
    method: 'POST',
    body: puId ? { ...stageData, pu_id: puId } : stageData
  }),
  updateCustomizationStage: (stageId, stageData) => apiFetch(`/settings/stages/${encodeURIComponent(stageId)}`, {
    method: 'PUT',
    body: stageData
  }),
  deleteCustomizationStage: (stageId) => apiFetch(`/settings/stages/${encodeURIComponent(stageId)}`, {
    method: 'DELETE'
  }),
  reorderCustomizationStages: (stageId, direction, puId) => apiFetch('/settings/stages/reorder', {
    method: 'POST',
    body: { stage_id: stageId, direction, pu_id: puId }
  }),
  uploadStageInstructionsPdf: (stageId, file, title, enable) => {
    const fd = new FormData();
    fd.append('file', file);
    if (title !== undefined && title !== null) fd.append('title', title);
    if (enable !== undefined && enable !== null) fd.append('enable', enable ? 'true' : 'false');
    return apiFetch(`/settings/stages/${encodeURIComponent(stageId)}/instructions-pdf`, {
      method: 'POST',
      body: fd
    });
  },
  deleteStageInstructionsPdf: (stageId) => apiFetch(`/settings/stages/${encodeURIComponent(stageId)}/instructions-pdf`, {
    method: 'DELETE'
  })
};

/* Server Admin APIs */
const AuthAPI = {
  login: (email, password) => apiFetch('/identity/login', {
    method: 'POST',
    body: { email, password }
  }),
  logout: () => apiFetch('/auth/logout', {
    method: 'POST'
  }),
  getCurrentUser: () => apiFetch('/auth/me'),
  listDedicatedProductionUnits: () => apiFetch('/auth/production-units'),
  createDedicatedProductionUnit: (code, name, description) => apiFetch('/auth/production-units', {
    method: 'POST',
    body: { code, name, description }
  }),
  updateProductionUnit: (puId, code, name, description) => apiFetch(`/auth/production-units/${puId}`, {
    method: 'PUT',
    body: { code, name, description }
  }),
  deleteProductionUnit: (puId) => apiFetch(`/auth/production-units/${puId}`, {
    method: 'DELETE'
  }),
  listPUUsers: (puId) => apiFetch(`/auth/production-units/${puId}/users`),
  createPUAdmin: (puId, email, fullName, password) => apiFetch(`/auth/production-units/${puId}/admin`, {
    method: 'POST',
    body: { email, full_name: fullName, password }
  }),

  // Invitation & Registration
  registerInvite: (email, otp, fullName, newPassword) => apiFetch('/auth/register-invite', {
    method: 'POST',
    body: {
      email: email,
      one_time_password: otp,
      full_name: fullName,
      new_password: newPassword
    }
  }),

  // Multi-PU administration discovery
  getMyProductionUnits: () => apiFetch('/auth/my-production-units'),

  // Production Unit User Invitation & Role Management
  inviteUser: (puId, email, otp, roles, stages = []) => apiFetch(`/auth/production-units/${puId}/invite-user`, {
    method: 'POST',
    body: {
      email: email,
      one_time_password: otp,
      roles: roles,
      stages: stages
    }
  }),
  addUserRole: (puId, userId, role) => apiFetch(`/auth/production-units/${puId}/users/${userId}/roles`, {
    method: 'POST',
    body: { role }
  }),
  removeUserRole: (puId, userId, role) => apiFetch(`/auth/production-units/${puId}/users/${userId}/roles/${encodeURIComponent(role)}`, {
    method: 'DELETE'
  }),
  removeUserFromPU: (puId, userId) => apiFetch(`/auth/production-units/${puId}/users/${userId}`, {
    method: 'DELETE'
  }),
  resetUserPassword: (puId, userId, newPassword) => apiFetch(
    puId ? `/auth/production-units/${puId}/users/${userId}/reset-password` : `/auth/users/${userId}/reset-password`,
    {
      method: 'POST',
      body: { new_password: newPassword }
    }
  ),
  changePassword: (currentPassword, newPassword, confirmPassword) => apiFetch('/auth/change-password', {
    method: 'POST',
    body: {
      current_password: currentPassword,
      new_password: newPassword,
      confirm_password: confirmPassword
    }
  }),

  // Pipeline Stages Management & Assembly Filtering
  listPipelineStages: (puId, assemblyType) => apiFetch(assemblyType ? `/auth/production-units/${puId}/stages?assembly_type=${encodeURIComponent(assemblyType)}` : `/auth/production-units/${puId}/stages`),
  listAssemblyStages: (puId, assemblyType) => apiFetch(`/auth/production-units/${puId}/stages?assembly_type=${encodeURIComponent(assemblyType || 'ALL')}`),
  createPipelineStage: (puId, stage) => apiFetch(`/auth/production-units/${puId}/stages`, {
    method: 'POST',
    body: stage
  }),
  updatePipelineStage: (puId, stageId, stage) => apiFetch(`/auth/production-units/${puId}/stages/${stageId}`, {
    method: 'PUT',
    body: stage
  }),
  deletePipelineStage: (puId, stageId) => apiFetch(`/auth/production-units/${puId}/stages/${stageId}`, {
    method: 'DELETE'
  }),

  // Role Definitions (Built-in + Custom)
  listRoles: (puId) => apiFetch(`/auth/production-units/${puId}/roles`),
  createCustomRole: (puId, roleKey, name, description) => apiFetch(`/auth/production-units/${puId}/roles`, {
    method: 'POST',
    body: {
      role_key: roleKey,
      name: name,
      description: description
    }
  }),
  deleteCustomRole: (puId, roleKey) => apiFetch(`/auth/production-units/${puId}/roles/${encodeURIComponent(roleKey)}`, {
    method: 'DELETE'
  }),

  // Stage Operational Configuration
  updateStageConfig: (puId, stageId, config) => apiFetch(`/auth/production-units/${puId}/stages/${stageId}/config`, {
    method: 'PUT',
    body: config
  }),

  // Finished Products & BoM
  getStageAvailableInputs: (puId, stageKey) => apiFetch(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/available-inputs`),
  reserveStageComponent: (puId, stageKey, productId) => apiFetch(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/reserve/${productId}`, { method: 'POST' }),
  releaseStageComponent: (puId, stageKey, productId) => apiFetch(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/release/${productId}`, { method: 'POST' }),
  replaceStageInputComponent: (puId, stageKey, productId, defectReason = '', replacementProductId = '') => apiFetch(
    `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/replace-input/${productId}`,
    {
      method: 'POST',
      body: {
        defect_reason: defectReason,
        ...(replacementProductId ? { replacement_product_id: replacementProductId } : {})
      }
    }
  ),
  discardStageInputAsFaulty: (puId, stageKey, productId, defectReason = '') => apiFetch(
    `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/discard-input/${productId}`,
    {
      method: 'POST',
      body: { defect_reason: defectReason }
    }
  ),
  listStageWipOutputs: (puId, stageKey) => apiFetch(
    `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/wip-outputs`
  ),
  startStageWipOutput: (puId, stageKey, payload) => apiFetch(
    `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/wip-outputs`,
    { method: 'POST', body: payload }
  ),
  updateStageWipOutput: (puId, stageKey, wipId, payload) => apiFetch(
    `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/wip-outputs/${wipId}`,
    { method: 'PUT', body: payload }
  ),
  cancelStageWipOutput: (puId, stageKey, wipId) => apiFetch(
    `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/wip-outputs/${wipId}`,
    { method: 'DELETE' }
  ),
  addStageWipSubcomponent: (puId, stageKey, wipId, payload) => apiFetch(
    `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/wip-outputs/${wipId}/subcomponents`,
    { method: 'POST', body: payload }
  ),
  removeStageWipSubcomponent: (puId, stageKey, wipId, sourceProductId) => apiFetch(
    `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/wip-outputs/${wipId}/subcomponents?source_product_id=${encodeURIComponent(sourceProductId)}`,
    { method: 'DELETE' }
  ),
  finishStageWipOutput: (puId, stageKey, wipId, payload = {}) => apiFetch(
    `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/wip-outputs/${wipId}/finish`,
    { method: 'POST', body: payload }
  ),
  getStageNextComponentId: (puId, stageKey, productCode = '', prefix = '') => {
    const qs = new URLSearchParams();
    if (productCode) qs.set('product_code', productCode);
    if (prefix) qs.set('prefix', prefix);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return apiFetch(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/next-id${suffix}`);
  },
  createFinishedProduct: (puId, stageKey, product) => apiFetch(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products`, {
    method: 'POST',
    body: product
  }),
  updateProductProperties: (puId, stageKey, productId, properties) => apiFetch(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products/${productId}`, {
    method: 'PUT',
    body: { properties }
  }),
  listFinishedProducts: (puId, stageKey, inspectionStatus) => {
    let url = `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products`;
    if (inspectionStatus) {
      url += `?inspection_status=${encodeURIComponent(inspectionStatus)}`;
    }
    return apiFetch(url);
  },
  getFinishedProductBoM: (puId, productId) => apiFetch(`/auth/production-units/${puId}/products/${productId}/bom`),
  getProductDetail: (puId, productIdOrSerial) => apiFetch(`/auth/production-units/${puId}/products/${encodeURIComponent(productIdOrSerial)}`),

  // Tracking Parameters
  listTrackingParameters: (puId) => apiFetch(`/auth/production-units/${puId}/parameters`),
  createTrackingParameter: (puId, param) => apiFetch(`/auth/production-units/${puId}/parameters`, {
    method: 'POST',
    body: param
  }),
  updateTrackingParameter: (puId, paramKey, param) => apiFetch(`/auth/production-units/${puId}/parameters/${encodeURIComponent(paramKey)}`, {
    method: 'PUT',
    body: param
  }),
  deleteTrackingParameter: (puId, paramKey) => apiFetch(`/auth/production-units/${puId}/parameters/${encodeURIComponent(paramKey)}`, {
    method: 'DELETE'
  }),

  // Stage Parameters Assignment
  getStageParameters: (puId, stageKey) => apiFetch(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/parameters`),
  setStageParameters: (puId, stageKey, parameterKeys) => apiFetch(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/parameters`, {
    method: 'POST',
    body: { parameter_keys: parameterKeys }
  }),

  // Procured Components Catalog
  listProcuredComponents: (puId) => apiFetch(`/auth/production-units/${puId}/procured-components`),
  createProcuredComponent: (puId, comp) => apiFetch(`/auth/production-units/${puId}/procured-components`, {
    method: 'POST',
    body: comp
  }),
  deleteProcuredComponent: (puId, itemCode) => apiFetch(`/auth/production-units/${puId}/procured-components/${encodeURIComponent(itemCode)}`, {
    method: 'DELETE'
  }),

  // Division Work Centers (with backward-compatible subunits/sub-assemblies aliases)
  listWorkCenters: (puId) => apiFetch(`/auth/production-units/${puId}/work-centers`),
  createWorkCenter: (puId, workCenter) => apiFetch(`/auth/production-units/${puId}/work-centers`, {
    method: 'POST',
    body: workCenter
  }),
  updateWorkCenter: (puId, stageKey, workCenter) => apiFetch(`/auth/production-units/${puId}/work-centers/${encodeURIComponent(stageKey)}`, {
    method: 'PUT',
    body: workCenter
  }),
  deleteWorkCenter: (puId, stageKey) => apiFetch(`/auth/production-units/${puId}/work-centers/${encodeURIComponent(stageKey)}`, {
    method: 'DELETE'
  }),
  listSubunits: (puId) => apiFetch(`/auth/production-units/${puId}/work-centers`),
  createSubunit: (puId, subunit) => apiFetch(`/auth/production-units/${puId}/work-centers`, {
    method: 'POST',
    body: subunit
  }),
  updateSubunit: (puId, stageKey, subunit) => apiFetch(`/auth/production-units/${puId}/work-centers/${encodeURIComponent(stageKey)}`, {
    method: 'PUT',
    body: subunit
  }),
  deleteSubunit: (puId, stageKey) => apiFetch(`/auth/production-units/${puId}/work-centers/${encodeURIComponent(stageKey)}`, {
    method: 'DELETE'
  }),
  listSubAssemblies: (puId) => apiFetch(`/auth/production-units/${puId}/sub-assemblies`),
  createSubAssembly: (puId, subAssembly) => apiFetch(`/auth/production-units/${puId}/sub-assemblies`, {
    method: 'POST',
    body: subAssembly
  }),
  updateSubAssembly: (puId, stageKey, subAssembly) => apiFetch(`/auth/production-units/${puId}/sub-assemblies/${encodeURIComponent(stageKey)}`, {
    method: 'PUT',
    body: subAssembly
  }),
  deleteSubAssembly: (puId, stageKey) => apiFetch(`/auth/production-units/${puId}/sub-assemblies/${encodeURIComponent(stageKey)}`, {
    method: 'DELETE'
  }),

  // Inspect Product Action (OK vs Faulty)
  inspectProduct: (puId, productId, inspectionData) => apiFetch(`/auth/production-units/${puId}/inspect/${productId}`, {
    method: 'POST',
    body: inspectionData
  }),

  // Drop Faulty Component in Incoming Inspection
  dropFaultyProduct: (puId, productId, dropReason = '', stageKey = '') => {
    const endpoint = stageKey
      ? `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products/${productId}/drop`
      : `/auth/production-units/${puId}/products/${productId}/drop`;
    return apiFetch(endpoint, {
      method: 'POST',
      body: { drop_reason: dropReason }
    });
  },

  // Resolve Faulty Component in its originating Work Center (FIX or KEEP_FAULTY)
  resolveFaultyProduct: (puId, stageKey, productId, action, notes = '') => {
    const endpoint = stageKey
      ? `/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/products/${productId}/resolve-faulty`
      : `/auth/production-units/${puId}/products/${productId}/resolve-faulty`;
    return apiFetch(endpoint, {
      method: 'POST',
      body: { action, notes }
    });
  },

  // Parameter Carry-Forward Across Stages
  recordStageParameters: (puId, stageKey, recordData) => apiFetch(`/auth/production-units/${puId}/stages/${encodeURIComponent(stageKey)}/record-parameters`, {
    method: 'POST',
    body: recordData
  }),

  // Workstation Instructions PDF Slides Metadata
  getStageInstructionsSlides: (puId, stageKey) => apiFetch(
    `/auth/production-units/${encodeURIComponent(puId)}/stages/${encodeURIComponent(stageKey)}/instructions-pdf/slides`
  ),

  // Received BoM Lot CSV Import (verified strictly against stored Master BoM)
  importStageBomLotCsv: (puId, stageKey, file) => {
    const fd = new FormData();
    fd.append('file', file);
    return apiFetch(
      `/auth/production-units/${encodeURIComponent(puId)}/stages/${encodeURIComponent(stageKey)}/import-bom-lot-csv`,
      {
        method: 'POST',
        body: fd
      }
    );
  },

  // Component PDF Parameter Attachments (upload & authenticated view/download)
  uploadStageParameterPdf: (puId, stageKey, paramKey, file, productId = '') => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('param_key', paramKey);
    if (productId) fd.append('product_id', productId);
    return apiFetch(
      `/auth/production-units/${encodeURIComponent(puId)}/stages/${encodeURIComponent(stageKey)}/parameter-pdfs`,
      {
        method: 'POST',
        body: fd
      }
    );
  },

  openComponentParameterPdf: async (puId, attachmentId, filename = 'document.pdf', download = false) => {
    const url = `${API_CONFIG.baseUrl}/auth/production-units/${encodeURIComponent(puId)}/parameter-pdfs/${encodeURIComponent(attachmentId)}${download ? '?download=1' : ''}`;
    const token = AuthState.getToken();
    const res = await fetch(url, {
      headers: token ? { 'Authorization': `Bearer ${token}` } : {}
    });
    if (!res.ok) {
      let msg = `Failed to load PDF (HTTP ${res.status})`;
      try {
        const errData = await res.json();
        if (errData && errData.error) msg = errData.error;
      } catch (_) {}
      throw new Error(msg);
    }
    const blob = await res.blob();
    const objUrl = URL.createObjectURL(blob);
    if (download) {
      const a = document.createElement('a');
      a.href = objUrl;
      a.download = filename || 'document.pdf';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(objUrl), 10000);
    } else {
      const win = window.open(objUrl, '_blank', 'noopener,noreferrer');
      if (!win) {
        const a = document.createElement('a');
        a.href = objUrl;
        a.download = filename || 'document.pdf';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
      }
      setTimeout(() => URL.revokeObjectURL(objUrl), 60000);
    }
  }
};

