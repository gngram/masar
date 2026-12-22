/**
 * ServerClient — HTTP/HTTPS API transport layer.
 * 1:1 frontend counterpart of masar_core/server/ (BaseServer, HttpServer, HttpsServer).
 */

export class ServerClient {
  constructor(baseUrl = '/api/v1') {
    this.baseUrl = baseUrl;
  }

  get protocol() {
    return typeof window !== 'undefined' ? window.location.protocol.replace(':', '') : 'http';
  }

  getToken() {
    return localStorage.getItem('masar_token');
  }

  buildHeaders(options = {}) {
    const token = this.getToken();
    const headers = {
      Accept: 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    };
    return headers;
  }

  resolveUrl(endpoint) {
    if (!endpoint) return this.baseUrl;
    if (/^https?:\/\//i.test(endpoint)) return endpoint;
    const base = String(this.baseUrl || '').replace(/\/+$/, '');
    if (base && (endpoint === base || endpoint.startsWith(`${base}/`))) return endpoint;
    return `${base}${endpoint.startsWith('/') ? '' : '/'}${endpoint}`;
  }

  async request(endpoint, options = {}) {
    const url = this.resolveUrl(endpoint);
    const opts = { ...options };
    const headers = this.buildHeaders(opts);

    if (opts.body && typeof opts.body === 'object' && !(opts.body instanceof FormData)) {
      headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(opts.body);
    }

    const response = await fetch(url, { ...opts, headers });
    const contentType = response.headers.get('content-type') || '';
    const isJson = contentType.includes('application/json');
    const data = isJson ? await response.json() : await response.text();

    if (!response.ok || (isJson && data && data.success === false)) {
      const msg = (isJson && (data?.error || data?.message)) || `HTTP ${response.status}`;
      const err = new Error(msg);
      err.status = response.status;
      err.payload = data;
      err.data = data;
      err.errors = Array.isArray(data?.errors)
        ? data.errors
        : (Array.isArray(data?.data?.errors) ? data.data.errors : []);
      throw err;
    }
    return data;
  }

  get(endpoint, options = {}) {
    return this.request(endpoint, { ...options, method: 'GET' });
  }

  post(endpoint, body, options = {}) {
    return this.request(endpoint, { ...options, method: 'POST', body });
  }

  put(endpoint, body, options = {}) {
    return this.request(endpoint, { ...options, method: 'PUT', body });
  }

  patch(endpoint, body, options = {}) {
    return this.request(endpoint, { ...options, method: 'PATCH', body });
  }

  delete(endpoint, options = {}) {
    return this.request(endpoint, { ...options, method: 'DELETE' });
  }

  async fetchBlob(endpoint) {
    const url = this.resolveUrl(endpoint);
    const response = await fetch(url, { headers: this.buildHeaders() });
    if (!response.ok) {
      throw new Error(`Download failed (HTTP ${response.status})`);
    }
    return response.blob();
  }
}

export const defaultServerClient = new ServerClient();
