/**
 * UserManager — authentication, sessions, RBAC, password management, and invitations.
 * 1:1 mirror of masar_core/managers/user_manager.py.
 */
import { defaultServerClient } from './ServerClient.js';

export class UserManager {
  constructor(client = defaultServerClient) {
    this.client = client;
  }

  getToken() {
    return localStorage.getItem('masar_token');
  }

  getUser() {
    try {
      return JSON.parse(localStorage.getItem('masar_user') || 'null');
    } catch {
      return null;
    }
  }

  isAuthenticated() {
    return Boolean(this.getToken());
  }

  isServerAdmin() {
    return localStorage.getItem('masar_is_server_admin') === 'true';
  }

  isPUAdmin(puId = null) {
    if (this.isServerAdmin()) return true;
    const user = this.getUser();
    if (!user || !Array.isArray(user.roles)) return false;
    const puNorm = puId ? String(puId).toLowerCase().trim() : '';
    return user.roles.some((r) => {
      if (!r) return false;
      const roleStr = typeof r === 'string' ? r : (r.role || '');
      const up = String(roleStr || '').trim().toUpperCase();
      if (up !== 'PU_ADMIN' && up !== 'PUADMIN') return false;
      if (!puNorm) return true;
      const rPu = typeof r === 'object' ? String(r.production_unit_id || '').toLowerCase().trim() : '';
      return !rPu || rPu === puNorm;
    });
  }

  _clearPuSession() {
    [
      'masar_selected_pu',
      'masar_selected_bu',
      'masar_active_tenant_pu_id',
      'masar_active_pu_name',
    ].forEach((k) => sessionStorage.removeItem(k));
  }

  setSession(token, user, isServerAdmin = false) {
    localStorage.setItem('masar_token', token);
    localStorage.setItem('masar_user', JSON.stringify(user || null));
    localStorage.setItem('masar_is_server_admin', isServerAdmin ? 'true' : 'false');
    localStorage.setItem('masar_user_roles', JSON.stringify((user && user.roles) || []));
    if (user) {
      if (user.full_name) localStorage.setItem('masar_user_full_name', user.full_name);
      if (user.email) localStorage.setItem('masar_user_email', user.email);
      localStorage.setItem('masar_user_is_server_admin', isServerAdmin ? 'true' : 'false');
    }
  }

  clearSession() {
    [
      'masar_token',
      'masar_user',
      'masar_is_server_admin',
      'masar_user_roles',
      'masar_user_full_name',
      'masar_user_email',
      'masar_user_is_server_admin',
    ].forEach((k) => localStorage.removeItem(k));
    this._clearPuSession();
  }

  async login(email, password) {
    const resp = await this.client.post('/identity/login', { email, password });
    const userObj = resp.admin || resp.user;
    this._clearPuSession();
    this.setSession(resp.token, userObj, resp.is_server_admin === true);
    return resp;
  }

  async registerInvite(email, oneTimePassword, fullName, newPassword) {
    const resp = await this.client.post('/auth/register-invite', {
      email,
      one_time_password: oneTimePassword,
      full_name: fullName,
      new_password: newPassword,
    });
    this._clearPuSession();
    this.setSession(resp.token, resp.user, false);
    return resp;
  }

  async logout() {
    try {
      if (this.getToken()) {
        await this.client.post('/auth/logout', {});
      }
    } catch {
      // Ignore network errors during sign-out
    } finally {
      this.clearSession();
    }
  }

  async refreshUser() {
    const token = this.getToken();
    if (!token) return null;
    try {
      const resp = await this.client.get('/auth/me');
      if (resp && resp.user) {
        this.setSession(token, resp.user, resp.is_server_admin === true);
        return resp.user;
      }
    } catch (err) {
      if (err && (err.status === 401 || err.status === 403)) {
        this.clearSession();
        return null;
      }
    }
    return this.getUser();
  }

  async changePassword(currentPassword, newPassword, confirmPassword) {
    return this.client.post('/auth/change-password', {
      current_password: currentPassword,
      new_password: newPassword,
      confirm_password: confirmPassword,
    });
  }

  async resetUserPassword(puId, userId, newPassword) {
    const path = puId
      ? `/auth/production-units/${puId}/users/${userId}/reset-password`
      : `/auth/users/${userId}/reset-password`;
    return this.client.post(path, { new_password: newPassword });
  }

  async inviteUser(puId, email, otp, roles = [], stages = []) {
    return this.client.post(`/auth/production-units/${puId}/invite-user`, {
      email,
      one_time_password: otp,
      roles,
      stages,
    });
  }

  async listPUUsers(puId) {
    return this.client.get(`/auth/production-units/${puId}/users`);
  }

  async addUserRole(puId, userId, role) {
    return this.client.post(`/auth/production-units/${puId}/users/${userId}/roles`, { role });
  }

  async removeUserRole(puId, userId, role) {
    return this.client.delete(
      `/auth/production-units/${puId}/users/${userId}/roles/${encodeURIComponent(role)}`
    );
  }

  async removeUserFromPU(puId, userId) {
    return this.client.delete(`/auth/production-units/${puId}/users/${userId}`);
  }

  canWorkInWorkCenter(workCenter, puId) {
    if (this.isServerAdmin()) return false;
    const user = this.getUser();
    if (!user || !Array.isArray(user.roles) || !workCenter) return false;
    const puNorm = String(puId || workCenter.production_unit_id || '').toLowerCase().trim();
    const stageKey = String(workCenter.stage_key || workCenter.stageKey || '').toUpperCase().trim();
    const normStage = stageKey.replace(/_/g, '-');
    const parentKey = String(workCenter.parent_stage_key || workCenter.parentStageKey || '').toUpperCase().trim();
    const normParent = parentKey.replace(/_/g, '-');

    for (const r of user.roles) {
      if (!r) continue;
      const rPu = typeof r === 'object' ? String(r.production_unit_id || '').toLowerCase().trim() : '';
      if (rPu && puNorm && rPu !== puNorm) continue;
      const roleStr = typeof r === 'string' ? r : (r.role || '');
      const rUpper = roleStr.toUpperCase().trim();
      if (rUpper === 'PU_ADMIN' || rUpper === 'SERVER_ADMIN' || rUpper === 'SERVER_SUPER_ADMIN') {
        continue;
      }
      const unitPart = roleStr.includes(':') ? roleStr.split(':').slice(1).join(':').toUpperCase().trim() : rUpper;
      const normUnit = unitPart.replace(/_/g, '-');
      if (
        unitPart === stageKey ||
        normUnit === normStage ||
        unitPart.endsWith(`.${stageKey}`) ||
        normUnit.endsWith(`.${normStage}`)
      ) {
        return true;
      }
      if (
        parentKey &&
        (unitPart === parentKey ||
          normUnit === normParent ||
          unitPart.endsWith(`.${parentKey}`) ||
          normUnit.endsWith(`.${normParent}`))
      ) {
        return true;
      }
    }
    return false;
  }
}

export const defaultUserManager = new UserManager();
