/**
 * IndexPage — Landing Gateway, Sign In / Accept Invitation tabbed Auth,
 * and thin orchestrator delegating to AdminPortalView, TeamManagementView,
 * and OperatorWorkspaceView.
 * Pure ES6 OOP module — zero inline handlers, zero global singletons.
 */
import { defaultUserManager } from '../core/UserManager.js';
import { ModalDialog } from '../gui/ModalDialog.js';
import { AppHeaderNav } from '../gui/AppHeaderNav.js';
import { AdminPortalView } from '../gui/AdminPortalView.js';
import { TeamManagementView } from '../gui/TeamManagementView.js';
import { OperatorWorkspaceView } from '../gui/OperatorWorkspaceView.js';
import { TraceabilityBackdrop } from '../gui/TraceabilityBackdrop.js';
import { toast } from '../gui/ToastNotifier.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class IndexPage {
  constructor() {
    this.userManager = defaultUserManager;
    this.nav = new AppHeaderNav();
    this.backdrop = null;
    this.modal = new ModalDialog({ id: 'index-oop-modal', maxWidth: 'max-w-lg' });
    this.currentView = 'landing';
    this._onLandingEsc = (e) => {
      if (e.key === 'Escape' && this.currentView === 'login' && !this.modal.isOpen) {
        this._backToLanding();
      }
    };

    this.adminView = new AdminPortalView(document.getElementById('admin-content-area'), {
      modal: this.modal,
      userManager: this.userManager,
      nav: this.nav,
      onSelectPU: (pu) => this.teamView.selectPU(pu),
      onSetBreadcrumbs: (crumbs) => this._setAdminBreadcrumbs(crumbs),
      onShowSection: (name) => this._showSection(name),
    });
    this.teamView = new TeamManagementView(document.getElementById('admin-content-area'), {
      modal: this.modal,
      userManager: this.userManager,
      onBackToUnits: () => this.adminView.loadProductionUnits(),
      onSetBreadcrumbs: (crumbs) => this._setAdminBreadcrumbs(crumbs),
      onShowSection: (name) => this._showSection(name),
    });
    this.operatorView = new OperatorWorkspaceView(document.getElementById('section-my-assigned-workstations'), {
      userManager: this.userManager,
      nav: this.nav,
      onShowSection: (name) => this._showSection(name),
    });
  }

  async init() {
    this.nav.onGoHome = () => {
      if (this.userManager.isServerAdmin() || this.userManager.isPUAdmin()) {
        this.adminView.loadProductionUnits();
      } else {
        this.operatorView.loadTenantUnits();
      }
    };
    this._bindLoginControls();
    document.getElementById('tenant-breadcrumb-pu-link')?.addEventListener('click', () => {
      this.operatorView.loadTenantUnits({ forceSelect: true });
    });

    if (!this.userManager.isAuthenticated()) {
      this._enterGuestMode();
      return;
    }

    const user = await this.userManager.refreshUser();
    if (!user) {
      this._enterGuestMode();
      return;
    }

    document.documentElement.classList.remove('auth-guest');
    this._stopBackdrop();
    await this.nav.init({ skipRefresh: true });

    const isServerAdmin = this.userManager.isServerAdmin();
    const isPUAdmin = this.userManager.isPUAdmin();
    if (isServerAdmin || isPUAdmin) {
      this._showSection('admin');
      const savedPuRaw = sessionStorage.getItem('masar_selected_pu');
      if (savedPuRaw) {
        try {
          const parsed = JSON.parse(savedPuRaw);
          if (parsed && parsed.id) {
            await this.teamView.selectPU(parsed);
            return;
          }
        } catch {
          sessionStorage.removeItem('masar_selected_pu');
        }
      }
      await this.adminView.loadProductionUnits();
    } else {
      await this.operatorView.loadTenantUnits();
    }
  }

  _enterGuestMode() {
    document.documentElement.classList.add('auth-guest');
    this._startBackdrop();
    const params = new URLSearchParams(window.location.search);
    const wantsLogin = params.get('action') === 'login' || window.location.hash === '#trace';
    if (wantsLogin) {
      this._showSection('login');
      setTimeout(() => document.getElementById('login-email')?.focus(), 60);
    } else {
      this._showSection('landing');
    }
    document.addEventListener('keydown', this._onLandingEsc);
  }

  _startBackdrop() {
    if (!this.backdrop && document.getElementById('masar-traceability-canvas')) {
      this.backdrop = new TraceabilityBackdrop('masar-traceability-canvas');
      this.backdrop.start();
    }
  }

  _stopBackdrop() {
    if (this.backdrop && typeof this.backdrop.stop === 'function') {
      this.backdrop.stop();
      this.backdrop = null;
    }
  }

  _backToLanding() {
    const url = new URL(window.location.href);
    url.searchParams.delete('action');
    url.hash = '';
    window.history.replaceState({}, '', url.toString());
    this._showSection('landing');
  }

  _showSection(name) {
    this.currentView = name;
    const map = {
      landing: 'section-landing-gateway',
      login: 'section-login',
      admin: 'section-admin-portal',
      puSelect: 'section-pu-selection',
      operator: 'section-operator-workspace',
    };
    Object.entries(map).forEach(([k, id]) => {
      document.getElementById(id)?.classList.toggle('hidden', k !== name);
    });
  }

  _bindLoginControls() {
    document.getElementById('landing-btn-trace')?.addEventListener('click', () => {
      this._showSection('login');
      setTimeout(() => document.getElementById('login-email')?.focus(), 60);
    });
    document.getElementById('btn-login-back')?.addEventListener('click', () => this._backToLanding());

    const tabSignin = document.getElementById('tab-login-signin');
    const tabRegister = document.getElementById('tab-login-register');
    const formSignin = document.getElementById('form-login-signin');
    const formRegister = document.getElementById('form-login-register');

    const switchTab = (tab) => {
      const active = ['active', 'bg-white', 'text-indigo-700', 'shadow-sm', 'border-indigo-200'];
      const inactive = ['text-gray-500', 'hover:text-gray-800', 'border-transparent'];
      const isReg = tab === 'register';
      tabSignin?.classList.remove(...(isReg ? active : inactive));
      tabSignin?.classList.add(...(isReg ? inactive : active));
      tabRegister?.classList.remove(...(isReg ? inactive : active));
      tabRegister?.classList.add(...(isReg ? active : inactive));
      formSignin?.classList.toggle('hidden', isReg);
      formRegister?.classList.toggle('hidden', !isReg);
      document.getElementById('login-error-msg')?.classList.add('hidden');
      document.getElementById('login-success-msg')?.classList.add('hidden');
      setTimeout(() => document.getElementById(isReg ? 'invite-reg-email' : 'login-email')?.focus(), 40);
    };

    tabSignin?.addEventListener('click', () => switchTab('signin'));
    tabRegister?.addEventListener('click', () => switchTab('register'));

    formSignin?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const errEl = document.getElementById('login-error-msg');
      const okEl = document.getElementById('login-success-msg');
      const btn = document.getElementById('login-submit-btn');
      errEl?.classList.add('hidden');
      okEl?.classList.add('hidden');
      btn.disabled = true;
      btn.innerHTML = '<span>Authenticating...</span>';
      try {
        await this.userManager.login(
          document.getElementById('login-email').value.trim(),
          document.getElementById('login-password').value
        );
        window.location.reload();
      } catch (err) {
        if (errEl) {
          errEl.textContent = err.message || 'Invalid credentials.';
          errEl.classList.remove('hidden');
        }
      } finally {
        btn.disabled = false;
        btn.innerHTML = '<span>Sign In</span><span class="text-xs">→</span>';
      }
    });

    formRegister?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const errEl = document.getElementById('login-error-msg');
      const okEl = document.getElementById('login-success-msg');
      const btn = document.getElementById('invite-reg-submit-btn');
      errEl?.classList.add('hidden');
      okEl?.classList.add('hidden');
      const otp = document.getElementById('invite-reg-otp').value;
      const newPass = document.getElementById('invite-reg-newpass').value;
      const cf = document.getElementById('invite-reg-confirmpass').value;
      if (newPass.length < 8) {
        errEl.textContent = 'New password must be at least 8 characters long.';
        errEl.classList.remove('hidden');
        return;
      }
      if (newPass !== cf) {
        errEl.textContent = 'New password and confirmation do not match.';
        errEl.classList.remove('hidden');
        return;
      }
      if (newPass === otp) {
        errEl.textContent = 'New password must be different from your one-time password.';
        errEl.classList.remove('hidden');
        return;
      }
      btn.disabled = true;
      btn.innerHTML = '<span>Activating Account...</span>';
      try {
        await this.userManager.registerInvite(
          document.getElementById('invite-reg-email').value.trim(),
          otp,
          document.getElementById('invite-reg-name').value.trim(),
          newPass
        );
        toast.show('Account activated! Redirecting...', 'success');
        window.location.reload();
      } catch (err) {
        if (errEl) {
          errEl.textContent = err.message || 'Activation failed.';
          errEl.classList.remove('hidden');
        }
      } finally {
        btn.disabled = false;
        btn.innerHTML = '<span>Activate Account &amp; Sign In</span><span class="text-xs">→</span>';
      }
    });
  }

  _setAdminBreadcrumbs(crumbs) {
    const el = document.getElementById('admin-breadcrumbs');
    if (!el) return;
    el.innerHTML = crumbs
      .map((c, idx) => {
        const sep = idx > 0 ? '<span class="text-gray-400">/</span>' : '';
        if (c.onClick) {
          return `${sep}<button type="button" data-crumb-idx="${idx}" class="hover:text-indigo-700 font-semibold text-gray-600">${esc(c.label)}</button>`;
        }
        return `${sep}<span class="font-bold text-gray-900">${esc(c.label)}</span>`;
      })
      .join('');
    crumbs.forEach((c, idx) => {
      if (c.onClick) {
        el.querySelector(`[data-crumb-idx="${idx}"]`)?.addEventListener('click', c.onClick);
      }
    });
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new IndexPage().init();
});
