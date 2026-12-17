/*
 * Masar Admin
 * Handles Login Gate, Production Units Management, and PU Admin Provisioning
 */

const AdminPortal = {
  selectedPU: null,
  productionUnits: [],

  _getStoredPU: function() {
    try {
      return JSON.parse(
        sessionStorage.getItem('masar_selected_pu') || 
        sessionStorage.getItem('masar_selected_bu') || 
        null
      );
    } catch (e) { return null; }
  },
  _setStoredPU: function(pu) {
    if (pu) {
      sessionStorage.setItem('masar_selected_pu', JSON.stringify(pu));
    } else {
      sessionStorage.removeItem('masar_selected_pu');
      sessionStorage.removeItem('masar_selected_bu');
    }
  },

  pendingDelete: null,

  isPUAdmin: function(userObj = null) {
    const user = userObj || (typeof AuthState !== 'undefined' ? AuthState.getUser() : null);
    if (!user) return false;
    if (String(user.role || '').trim().toUpperCase() === 'PU_ADMIN') return true;
    const roles = Array.isArray(user.roles) ? user.roles : [];
    return roles.some(r => {
      const val = typeof r === 'string' ? r : (r && r.role ? r.role : '');
      const up = String(val || '').trim().toUpperCase();
      return up === 'PU_ADMIN' || up === 'PUADMIN';
    });
  },

  init: function() {
    this.bindEvents();
    this.render();
  },

  bindEvents: function() {
    // Global delegated click listeners for modal closers
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        this.closeAllModals();
        const loginSection = document.getElementById('section-login');
        const landingSection = document.getElementById('section-landing-gateway');
        if (!AuthState.getToken() && loginSection && !loginSection.classList.contains('hidden') && landingSection) {
          this.backToLandingCards();
        }
      }
    });
  },

  openTraceLogin: function() {
    const landingSection = document.getElementById('section-landing-gateway');
    const loginSection = document.getElementById('section-login');
    if (landingSection) landingSection.classList.add('hidden');
    if (loginSection) loginSection.classList.remove('hidden');
    if (window.TraceabilityBg) {
      window.TraceabilityBg.start('masar-traceability-canvas');
    }
    const emailInput = document.getElementById('login-email');
    if (emailInput) setTimeout(() => emailInput.focus(), 50);
  },

  backToLandingCards: function() {
    const landingSection = document.getElementById('section-landing-gateway');
    const loginSection = document.getElementById('section-login');
    const errEl = document.getElementById('login-error-msg');
    const successEl = document.getElementById('login-success-msg');
    if (errEl) errEl.classList.add('hidden');
    if (successEl) successEl.classList.add('hidden');
    if (loginSection) loginSection.classList.add('hidden');
    if (landingSection) landingSection.classList.remove('hidden');
    if (window.history && window.history.replaceState) {
      const url = new URL(window.location.href);
      if (url.searchParams.has('action') || url.hash === '#trace') {
        url.searchParams.delete('action');
        url.hash = '';
        window.history.replaceState({}, '', url.pathname + url.search);
      }
    }
  },

  render: async function() {
    const token = AuthState.getToken();
    const isServerAdmin = AuthState.isServerAdmin();
    const currentPath = window.location.pathname.split('/').pop() || 'index.html';
    const isLanding = currentPath === 'index.html' || currentPath === '';

    const landingSection = document.getElementById('section-landing-gateway');
    const loginSection = document.getElementById('section-login');
    const adminSection = document.getElementById('section-admin-portal');
    const operatorSection = document.getElementById('section-operator-workspace');
    const puSelectionSection = document.getElementById('section-pu-selection');
    const headerEl = document.querySelector('header');
    const footerEl = document.querySelector('footer');

    if (!token) {
      if (isLanding) {
        document.documentElement.classList.add('auth-guest');
        if (headerEl) headerEl.style.display = 'none';
        if (footerEl) footerEl.style.display = 'none';
        if (window.TraceabilityBg) {
          window.TraceabilityBg.start('masar-traceability-canvas');
        }
      }
      const params = new URLSearchParams(window.location.search);
      const wantDirectLogin = params.get('action') === 'login' || window.location.hash === '#trace';
      if (landingSection && !wantDirectLogin) {
        landingSection.classList.remove('hidden');
        if (loginSection) loginSection.classList.add('hidden');
      } else {
        if (landingSection) landingSection.classList.add('hidden');
        if (loginSection) loginSection.classList.remove('hidden');
      }
      if (adminSection) adminSection.classList.add('hidden');
      if (operatorSection) operatorSection.classList.add('hidden');
      if (puSelectionSection) puSelectionSection.classList.add('hidden');
      if (window.MasarLayout) {
        if (MasarLayout.renderTopNav) MasarLayout.renderTopNav();
        if (MasarLayout.updateHeaderUserDisplay) MasarLayout.updateHeaderUserDisplay();
      }
      return;
    }

    // Authenticated state: stop guest animation and restore header/footer
    document.documentElement.classList.remove('auth-guest');
    if (window.TraceabilityBg) {
      window.TraceabilityBg.stop('masar-traceability-canvas');
    }
    if (headerEl) headerEl.style.display = '';
    if (footerEl) footerEl.style.display = '';

    if (window.MasarLayout) {
      MasarLayout.enhanceSiteHeader();
      MasarLayout.injectUserProfileModal();
      MasarLayout.injectChangePasswordModal();
      MasarLayout.renderTopNav();
      MasarLayout.updateHeaderUserDisplay();
      MasarLayout.initEvenColumnObserver();
      MasarLayout.loadProductionUnits();
    }

    if (landingSection) landingSection.classList.add('hidden');
    if (loginSection) loginSection.classList.add('hidden');

    if (isServerAdmin) {
      if (adminSection) adminSection.classList.remove('hidden');
      if (operatorSection) operatorSection.classList.add('hidden');
      if (puSelectionSection) puSelectionSection.classList.add('hidden');

      if (!this.selectedPU) {
        this.selectedPU = this._getStoredPU();
      }

      if (!this.selectedPU) {
        this.loadProductionUnits();
      } else {
        this.loadPUUsers(this.selectedPU);
      }
    } else {
      let currentUser = typeof AuthState !== 'undefined' ? AuthState.getUser() : null;
      if (typeof AuthState !== 'undefined' && AuthState.refreshUser) {
        const refreshed = await AuthState.refreshUser();
        if (!refreshed) {
          document.documentElement.classList.add('auth-guest');
          if (headerEl) headerEl.style.display = 'none';
          if (footerEl) footerEl.style.display = 'none';
          if (window.TraceabilityBg) window.TraceabilityBg.start('masar-traceability-canvas');
          if (landingSection) landingSection.classList.add('hidden');
          if (loginSection) loginSection.classList.remove('hidden');
          if (adminSection) adminSection.classList.add('hidden');
          if (operatorSection) operatorSection.classList.add('hidden');
          if (puSelectionSection) puSelectionSection.classList.add('hidden');
          return;
        }
        currentUser = refreshed;
        if (window.MasarLayout && MasarLayout.updateHeaderUserDisplay) {
          MasarLayout.updateHeaderUserDisplay();
        }
      }
      if (this.isPUAdmin(currentUser)) {
        if (adminSection) adminSection.classList.remove('hidden');
        if (operatorSection) operatorSection.classList.add('hidden');
        if (puSelectionSection) puSelectionSection.classList.add('hidden');

        if (!this.selectedPU) {
          this.selectedPU = this._getStoredPU();
        }

        if (!this.selectedPU) {
          this.loadProductionUnits();
        } else {
          this.loadPUUsers(this.selectedPU);
        }
        return;
      }
      if (adminSection) adminSection.classList.add('hidden');
      this.loadOperatorWorkspace();
    }
  },


  switchLoginTab: function(tab) {
    const tabSignin = document.getElementById('tab-login-signin');
    const tabRegister = document.getElementById('tab-login-register');
    const formSignin = document.getElementById('form-login-signin');
    const formRegister = document.getElementById('form-login-register');
    const errEl = document.getElementById('login-error-msg');
    const successEl = document.getElementById('login-success-msg');

    if (errEl) errEl.classList.add('hidden');
    if (successEl) successEl.classList.add('hidden');

    const activeCls = ['active', 'bg-white', 'text-indigo-700', 'shadow-sm', 'border-indigo-200'];
    const inactiveCls = ['text-gray-500', 'hover:text-gray-800', 'border-transparent'];

    if (tab === 'register') {
      if (tabSignin) {
        tabSignin.classList.remove(...activeCls);
        tabSignin.classList.add(...inactiveCls);
      }
      if (tabRegister) {
        tabRegister.classList.remove(...inactiveCls);
        tabRegister.classList.add(...activeCls);
      }
      if (formSignin) formSignin.classList.add('hidden');
      if (formRegister) formRegister.classList.remove('hidden');
      const emailInput = document.getElementById('invite-reg-email');
      if (emailInput) emailInput.focus();
    } else {
      if (tabRegister) {
        tabRegister.classList.remove(...activeCls);
        tabRegister.classList.add(...inactiveCls);
      }
      if (tabSignin) {
        tabSignin.classList.remove(...inactiveCls);
        tabSignin.classList.add(...activeCls);
      }
      if (formRegister) formRegister.classList.add('hidden');
      if (formSignin) formSignin.classList.remove('hidden');
      const emailInput = document.getElementById('login-email');
      if (emailInput) emailInput.focus();
    }
  },

  handleInvitationRegisterSubmit: async function(e) {
    if (e) e.preventDefault();
    const email = document.getElementById('invite-reg-email').value.trim().toLowerCase();
    const otp = document.getElementById('invite-reg-otp').value;
    const fullName = document.getElementById('invite-reg-name').value.trim();
    const newPass = document.getElementById('invite-reg-newpass').value;
    const confirmPass = document.getElementById('invite-reg-confirmpass').value;
    const errEl = document.getElementById('login-error-msg');
    const successEl = document.getElementById('login-success-msg');
    const submitBtn = document.getElementById('invite-reg-submit-btn');

    if (errEl) errEl.classList.add('hidden');
    if (successEl) successEl.classList.add('hidden');

    if (!email || !otp || !fullName || !newPass || !confirmPass) {
      if (errEl) {
        errEl.textContent = 'Please fill out all registration fields.';
        errEl.classList.remove('hidden');
      }
      return;
    }

    if (newPass !== confirmPass) {
      if (errEl) {
        errEl.textContent = 'New passwords do not match. Please verify.';
        errEl.classList.remove('hidden');
      }
      return;
    }

    if (newPass.length < 8) {
      if (errEl) {
        errEl.textContent = 'New password must be at least 8 characters in length.';
        errEl.classList.remove('hidden');
      }
      return;
    }

    if (newPass === otp) {
      if (errEl) {
        errEl.textContent = 'For security, your new password must be different from your one-time password.';
        errEl.classList.remove('hidden');
      }
      return;
    }

    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.innerHTML = `<span>Activating Account...</span>`;
    }

    try {
      const resp = await AuthAPI.registerInvite(email, otp, fullName, newPass);
      AuthState.setSession(resp.token, resp.user, false);
      sessionStorage.removeItem('masar_active_tenant_pu_id');
      document.documentElement.classList.remove('auth-guest');
      showToast(`Welcome to Masar, ${resp.user.full_name}! Registration activated successfully.`, 'success');
      this.render();
      window.location.href = 'index.html';
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message || 'Invitation registration failed. Please check your credentials.';
        errEl.classList.remove('hidden');
      }
      showToast('Registration failed', 'error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = `<span>Activate Account & Sign In</span><span class="text-xs">→</span>`;
      }
    }
  },

  handleLoginSubmit: async function(e) {

    if (e) e.preventDefault();
    const email = document.getElementById('login-email').value.trim();
    const password = document.getElementById('login-password').value;
    const errorEl = document.getElementById('login-error-msg');
    const submitBtn = document.getElementById('login-submit-btn');

    if (!email || !password) {
      if (errorEl) {
        errorEl.textContent = 'Please enter both email and password.';
        errorEl.classList.remove('hidden');
      }
      return;
    }

    if (errorEl) errorEl.classList.add('hidden');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.innerHTML = `<span>Authenticating...</span>`;
    }

    try {
      const resp = await AuthAPI.login(email, password);
      const isServerAdmin = resp.is_server_admin === true;
      const userObj = isServerAdmin ? resp.admin : resp.user;

      AuthState.setSession(resp.token, userObj, isServerAdmin);
      const puFromRoles = (userObj && userObj.roles && userObj.roles.length > 0)
        ? (userObj.roles.find(r => r && r.production_unit_id)?.production_unit_id || null)
        : null;
      if (puFromRoles) {
        sessionStorage.setItem('masar_active_tenant_pu_id', puFromRoles);
      } else {
        sessionStorage.removeItem('masar_active_tenant_pu_id');
      }
      document.documentElement.classList.remove('auth-guest');
      showToast(`Welcome back, ${userObj.full_name || userObj.email}!`, 'success');

      this.selectedPU = null;
      this.render();
      window.location.href = 'index.html';
    } catch (err) {
      if (errorEl) {
        errorEl.textContent = err.message || 'Invalid email or password.';
        errorEl.classList.remove('hidden');
      }
      showToast('Authentication failed', 'error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerHTML = `<span>Sign In</span><span class="text-xs">→</span>`;
      }
    }
  },

  signOut: function() {
    if (typeof AuthAPI !== 'undefined' && AuthAPI.logout && AuthState.getToken()) {
      AuthAPI.logout().catch(() => {});
    }
    AuthState.clearSession();
    this.selectedPU = null;
    this.myProductionUnits = [];
    sessionStorage.removeItem('masar_active_tenant_pu_id');
    this._setStoredPU(null);
    document.documentElement.classList.add('auth-guest');
    const headerEl = document.querySelector('header');
    if (headerEl) headerEl.style.display = 'none';
    const footerEl = document.querySelector('footer');
    if (footerEl) footerEl.style.display = 'none';
    showToast('Signed out of session', 'info');
    this.render();
  },

  /* -------------------------------------------------------------
   * TENANT PRODUCTION UNIT GOVERNANCE & MULTI-PU SWITCHER
   * ------------------------------------------------------------- */
  myProductionUnits: [],

  loadOperatorWorkspace: async function() {
    try {
      const resp = await AuthAPI.getMyProductionUnits();
      this.myProductionUnits = Array.isArray(resp) ? resp : (resp.production_units || resp.business_units || resp.data || []);

      if (this.myProductionUnits.length === 0) {
        const user = AuthState.getUser();
        if (user && user.roles && user.roles.length > 0) {
          user.roles.forEach(r => {
            if (r.production_unit_id && !this.myProductionUnits.some(p => p.id === r.production_unit_id)) {
              this.myProductionUnits.push({
                id: r.production_unit_id,
                code: r.production_unit_code || 'PU',
                name: r.production_unit_name || 'Production Line'
              });
            }
          });
        }
      }

      const puSelectionSection = document.getElementById('section-pu-selection');
      const operatorSection = document.getElementById('section-operator-workspace');

      if (this.myProductionUnits.length > 1) {
        let activePUId = sessionStorage.getItem('masar_active_tenant_pu_id');
        if (!activePUId) {
          const user = AuthState.getUser();
          const userPUs = user && user.roles
            ? Array.from(new Set(user.roles.map(r => r.production_unit_id).filter(Boolean)))
            : [];
          if (userPUs.length === 1 && this.myProductionUnits.some(p => p.id === userPUs[0])) {
            activePUId = userPUs[0];
            sessionStorage.setItem('masar_active_tenant_pu_id', activePUId);
          }
        }
        const exists = this.myProductionUnits.find(p => p.id === activePUId);

        if (!exists) {
          if (operatorSection) operatorSection.classList.add('hidden');
          if (puSelectionSection) puSelectionSection.classList.remove('hidden');
          this.renderPUSelectionCards();
          return;
        }

        if (puSelectionSection) puSelectionSection.classList.add('hidden');
        if (operatorSection) operatorSection.classList.remove('hidden');

        const breadcrumbSep = document.getElementById('tenant-breadcrumb-pu-sep');
        const breadcrumbLink = document.getElementById('tenant-breadcrumb-pu-link');
        const breadcrumbActive = document.getElementById('tenant-breadcrumb-active-pu');
        if (breadcrumbSep) breadcrumbSep.classList.remove('hidden');
        if (breadcrumbLink) breadcrumbLink.classList.remove('hidden');
        if (breadcrumbActive && exists) breadcrumbActive.textContent = `${exists.code} - ${exists.name}`;

        await this.renderAssignedWorkstations();
      } else if (this.myProductionUnits.length === 1) {
        const singlePU = this.myProductionUnits[0];
        sessionStorage.setItem('masar_active_tenant_pu_id', singlePU.id);

        if (puSelectionSection) puSelectionSection.classList.add('hidden');
        if (operatorSection) operatorSection.classList.remove('hidden');

        const breadcrumbSep = document.getElementById('tenant-breadcrumb-pu-sep');
        const breadcrumbLink = document.getElementById('tenant-breadcrumb-pu-link');
        const breadcrumbActive = document.getElementById('tenant-breadcrumb-active-pu');
        if (breadcrumbSep) breadcrumbSep.classList.add('hidden');
        if (breadcrumbLink) breadcrumbLink.classList.add('hidden');
        if (breadcrumbActive) breadcrumbActive.textContent = `${singlePU.code} - ${singlePU.name}`;

        await this.renderAssignedWorkstations();
      } else {
        if (puSelectionSection) puSelectionSection.classList.add('hidden');
        if (operatorSection) operatorSection.classList.remove('hidden');
        await this.renderAssignedWorkstations();
      }
    } catch (err) {
      console.warn('Failed to load operator workspace:', err);
      await this.renderAssignedWorkstations();
    }
  },

  showPUSelection: function() {
    sessionStorage.removeItem('masar_active_tenant_pu_id');
    const puSelectionSection = document.getElementById('section-pu-selection');
    const operatorSection = document.getElementById('section-operator-workspace');
    const adminSection = document.getElementById('section-admin-portal');
    if (adminSection) adminSection.classList.add('hidden');
    if (operatorSection) operatorSection.classList.add('hidden');
    if (puSelectionSection) puSelectionSection.classList.remove('hidden');
    this.renderPUSelectionCards();
  },

  openProductionUnitWorkspace: function(puId) {
    this.switchProductionUnit(puId);
  },

  setActivePUContext: function(puId) {
    if (!puId) return;
    sessionStorage.setItem('masar_active_tenant_pu_id', puId);
    const list = (this.productionUnits || []).concat(this.myProductionUnits || []);
    const found = list.find(p => String(p.id) === String(puId));
    if (found && found.name) {
      sessionStorage.setItem('masar_active_pu_name', found.name);
    }
  },

  renderPUSelectionCards: function() {
    const container = document.getElementById('pu-selection-cards-grid');
    const badge = document.getElementById('pu-selection-count-badge');
    if (badge) {
      badge.textContent = `${this.myProductionUnits.length} Production Lines Assigned`;
    }
    if (!container) return;

    if (this.myProductionUnits.length === 0) {
      container.innerHTML = `
        <div class="col-span-full bg-white border border-gray-200 rounded-xl p-8 text-center text-xs text-gray-500">
          No Production Units are currently assigned to your account. Please contact your Server Administrator.
        </div>
      `;
      return;
    }

    const user = AuthState.getUser();
    const isServerAdmin = AuthState.isServerAdmin();

    container.innerHTML = this.myProductionUnits.map(pu => {
      return `
        <div class="bg-white border-2 border-gray-200 hover:border-indigo-500 rounded-2xl p-6 shadow-sm hover:shadow-xl transition-all flex flex-col justify-between group">
          <div>
            <div class="flex items-center justify-between mb-4">
              <span class="font-mono text-xs font-black bg-slate-900 text-emerald-300 px-3 py-1 rounded-lg border border-slate-700">
                ${pu.code}
              </span>
              ${isServerAdmin ? `
                <span class="px-2.5 py-0.5 rounded-full text-[10px] font-black uppercase tracking-wide bg-amber-100 text-amber-900 border border-amber-300 flex items-center space-x-1 font-mono">
                  <span>👑</span><span>Server Admin</span>
                </span>
              ` : `
                <span class="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-indigo-50 text-indigo-700 border border-indigo-200">
                  Operator
                </span>
              `}
            </div>

            <h2 class="text-lg font-bold text-gray-900 group-hover:text-indigo-600 transition-colors">
              ${pu.name}
            </h2>
            <p class="text-xs text-gray-500 mt-2 leading-relaxed">
              ${pu.description || 'Dedicated manufacturing facility, cleanroom optical assembly, characterization, and hardware verification.'}
            </p>

            <div class="mt-5 pt-4 border-t border-gray-100 flex items-center justify-between text-xs text-gray-600">
              <div class="flex items-center space-x-1.5">
                <span>🏭</span>
                <span class="font-medium">${pu.user_count ?? 0} Enrolled ${(pu.user_count ?? 0) === 1 ? 'User' : 'Users'}</span>
              </div>
              <div class="flex items-center space-x-1.5 text-emerald-600 font-bold">
                <span class="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
                <span>Operational</span>
              </div>
            </div>
          </div>

          <div class="mt-6 pt-4 border-t border-gray-100 flex flex-wrap items-center gap-2">
            <button onclick="AdminPortal.openProductionUnitWorkspace('${pu.id}')"
                    class="flex-1 py-2.5 px-3 bg-indigo-600 hover:bg-indigo-700 text-white rounded-xl text-xs font-bold shadow-sm transition-all flex items-center justify-center space-x-1.5 group-hover:shadow">
              <span>Open Workspace</span>
              <span class="transform group-hover:translate-x-1 transition-transform">→</span>
            </button>
            <a href="settings.html?pu=${encodeURIComponent(pu.id)}"
               onclick="AdminPortal.setActivePUContext('${pu.id}')"
               class="py-2.5 px-3 bg-slate-100 hover:bg-indigo-50 hover:text-indigo-600 text-slate-700 border border-slate-200 rounded-xl text-xs font-bold transition-all flex items-center justify-center space-x-1 shadow-sm"
               title="Customize BoM components and units for ${pu.name}">
              <span>⚙️</span><span>Customize</span>
            </a>
          </div>
        </div>
      `;
    }).join('');
  },

  switchProductionUnit: function(puId) {
    sessionStorage.setItem('masar_active_tenant_pu_id', puId);
    const found = this.myProductionUnits.find(p => p.id === puId);
    if (found) {
      showToast(`Switched active line to ${found.name}`, 'info');
    }

    const puSelectionSection = document.getElementById('section-pu-selection');
    const operatorSection = document.getElementById('section-operator-workspace');
    if (puSelectionSection) puSelectionSection.classList.add('hidden');
    if (operatorSection) operatorSection.classList.remove('hidden');

    const breadcrumbSep = document.getElementById('tenant-breadcrumb-pu-sep');
    const breadcrumbLink = document.getElementById('tenant-breadcrumb-pu-link');
    const breadcrumbActive = document.getElementById('tenant-breadcrumb-active-pu');

    if (this.myProductionUnits.length > 1) {
      if (breadcrumbSep) breadcrumbSep.classList.remove('hidden');
      if (breadcrumbLink) breadcrumbLink.classList.remove('hidden');
    } else {
      if (breadcrumbSep) breadcrumbSep.classList.add('hidden');
      if (breadcrumbLink) breadcrumbLink.classList.add('hidden');
    }

    if (breadcrumbActive && found) {
      breadcrumbActive.textContent = `${found.code} - ${found.name}`;
    }

    this.renderAssignedWorkstations();
  },

  getActiveTenantPU: function() {
    if (!this.myProductionUnits || this.myProductionUnits.length === 0) return null;
    const storedId = sessionStorage.getItem('masar_active_tenant_pu_id');
    const found = this.myProductionUnits.find(p => p.id === storedId);
    return found || this.myProductionUnits[0];
  },

  renderAssignedWorkstations: async function() {
    const container = document.getElementById('section-my-assigned-workstations');
    if (!container) return;

    const user = typeof AuthState !== 'undefined' ? AuthState.getUser() : null;
    const activePU = this.getActiveTenantPU();
    const activePUId = (activePU && activePU.id) || sessionStorage.getItem('masar_active_tenant_pu_id') || '';

    try {
      const prodRes = await ProductionAPI.getStatus(activePUId).catch(() => null);
      let stages = ((prodRes && prodRes.data && prodRes.data.unit_availability) || []).map(s => ({
        stage_key: s.stage_key,
        name: s.name,
        sequence_num: s.sequence_num,
        parent_stage_key: s.parent_stage_key || '',
        wip_units_count: s.reserved_count || 0,
        completed_units_count: s.available_count || 0,
        faulty_count: s.faulty_count || 0,
        health_status: (s.faulty_count || 0) > 0 ? 'QUARANTINE_ALERT' : 'NOMINAL'
      }));

      if (stages.length === 0 && activePUId && typeof AuthAPI !== 'undefined' && AuthAPI.listPipelineStages) {
        const stageResp = await AuthAPI.listPipelineStages(activePUId).catch(() => ({ stages: [] }));
        stages = (stageResp && stageResp.stages || []).map(s => ({
          stage_key: s.stage_key,
          name: s.name,
          sequence_num: s.sequence_num,
          parent_stage_key: s.parent_stage_key || '',
          wip_units_count: 0,
          completed_units_count: 0,
          faulty_count: 0,
          health_status: 'NOMINAL'
        }));
      }

      const rawRoles = (user && user.roles) || [];
      const activePUIdNorm = String(activePUId || '').toLowerCase().trim();
      let relevantRoles = rawRoles.filter(r => {
        if (!r) return false;
        const rPuId = typeof r === 'object' ? String(r.production_unit_id || '').toLowerCase().trim() : '';
        return !rPuId || !activePUIdNorm || rPuId === activePUIdNorm;
      });
      if (relevantRoles.length === 0 && rawRoles.length > 0) relevantRoles = rawRoles;
      const roleStrings = relevantRoles.map(r => (typeof r === 'string' ? r : (r.role || '')));

      const parentStageKeys = new Set(stages.map(s => (s.parent_stage_key || '').trim()).filter(Boolean));
      const executableStages = stages.filter(st => !parentStageKeys.has(st.stage_key));

      const isAssignedToStage = (stage) => {
        const stageKeyUpper = (stage.stage_key || '').toUpperCase();
        const parentKeyUpper = (stage.parent_stage_key || '').toUpperCase();
        const normStageKey = stageKeyUpper.replace(/_/g, '-');
        const normParentKey = parentKeyUpper.replace(/_/g, '-');

        for (const r of roleStrings) {
          if (!r) continue;
          const rUpper = r.toUpperCase();
          const unitPart = r.includes(':') ? r.split(':').slice(1).join(':').toUpperCase() : rUpper;
          const normUnitPart = unitPart.replace(/_/g, '-');

          if (unitPart === stageKeyUpper || normUnitPart === normStageKey ||
              unitPart.endsWith('.' + stageKeyUpper) || normUnitPart.endsWith('.' + normStageKey) ||
              (parentKeyUpper && (unitPart === `${parentKeyUpper}.${stageKeyUpper}` || normUnitPart === `${normParentKey}.${normStageKey}`))) {
            return true;
          }
          if (parentKeyUpper && (unitPart === parentKeyUpper || normUnitPart === normParentKey ||
              unitPart.endsWith('.' + parentKeyUpper) || normUnitPart.endsWith('.' + normParentKey))) {
            return true;
          }
          if (rUpper.includes(`:${stageKeyUpper}`) || rUpper.replace(/_/g, '-').includes(`:${normStageKey}`) ||
              (parentKeyUpper && (rUpper.includes(`:${parentKeyUpper}`) || rUpper.replace(/_/g, '-').includes(`:${normParentKey}`)))) {
            return true;
          }
          if (r.includes(':')) continue;
          const rLower = r.toLowerCase();
          if (rLower === 'operator' || rLower === 'cleanroom operator' || rLower === 'line operator') {
            return true;
          }
        }
        return false;
      };

      const assignedStages = executableStages.filter(isAssignedToStage);

      if (assignedStages.length === 0) {
        container.innerHTML = `
          <div class="masar-page-banner-dark bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 border border-indigo-900/60 rounded-xl p-6 text-white shadow-lg">
            <div class="py-6 text-center">
              <div class="text-3xl mb-2">📋</div>
              <h3 class="text-sm font-bold text-white">No Pipeline Workstations Assigned</h3>
              <p class="text-xs text-indigo-200/80 mt-1 max-w-md mx-auto">
                You are not currently assigned to any operational workstations. Please contact your administrator.
              </p>
            </div>
          </div>
        `;
        return;
      }

      container.innerHTML = `
        <div class="space-y-6">
          <div class="masar-page-banner-dark bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 border border-indigo-900/60 rounded-xl p-5 text-white shadow-lg flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 class="text-lg font-bold text-white tracking-tight">My Assigned Workstations</h2>
              <p class="text-xs text-sky-100/80 mt-0.5">${assignedStages.length} Assigned ${assignedStages.length === 1 ? 'Workstation' : 'Workstations'}</p>
            </div>
          </div>

          <div class="masar-card-grid grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8">
            ${assignedStages.map(st => {
              const unitCode = st.parent_stage_key ? `${st.parent_stage_key.toLowerCase()}.${st.stage_key.toLowerCase()}` : st.stage_key.toLowerCase();
              const consoleUrl = `stage.html?stage=${encodeURIComponent(st.stage_key)}&pu=${encodeURIComponent(activePUId)}`;
              return `
                <div class="group bg-white border border-gray-200 rounded-xl p-5 shadow-sm transition-all flex flex-col justify-between">
                  <div>
                    <span class="px-2 py-0.5 bg-indigo-50 text-indigo-800 border border-indigo-200 rounded text-[10px] font-mono font-bold">
                      📍 ${this._escapeAttr(unitCode)}
                    </span>
                    <h3 class="text-sm font-bold text-gray-900 mt-2.5 truncate" title="${this._escapeAttr(st.name)}">${this._escapeAttr(st.name)}</h3>
                    <div class="grid grid-cols-3 gap-2 p-2.5 bg-slate-50 border border-slate-200 rounded-lg text-center my-4">
                      <div>
                        <span class="text-[10px] text-gray-500 block uppercase font-bold">WIP</span>
                        <span class="text-sm font-bold text-amber-600">${st.wip_units_count || 0}</span>
                      </div>
                      <div>
                        <span class="text-[10px] text-gray-500 block uppercase font-bold">Done</span>
                        <span class="text-sm font-bold text-emerald-600">${st.completed_units_count || 0}</span>
                      </div>
                      <div>
                        <span class="text-[10px] text-gray-500 block uppercase font-bold">Faulty</span>
                        <span class="text-sm font-bold text-rose-600">${st.faulty_count || 0}</span>
                      </div>
                    </div>
                  </div>
                  <a href="${consoleUrl}"
                     class="w-full py-2 px-3 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold text-center transition-all flex items-center justify-center space-x-1.5 shadow-xs">
                    <span>⚡</span><span>Enter Workstation</span><span>→</span>
                  </a>
                </div>
              `;
            }).join('')}
          </div>
        </div>
      `;
    } catch (err) {
      console.error('Error rendering assigned workstations:', err);
    }
  },


  /* -------------------------------------------------------------
   * LEVEL 2: Production Units View
   * ------------------------------------------------------------- */
  loadProductionUnits: async function() {
    this.selectedPU = null;
    this._setStoredPU(null);

    const container = document.getElementById('admin-content-area');
    if (!container) return;

    this.renderAdminBreadcrumbs([
      { title: 'Production Units', active: true }
    ]);

    container.innerHTML = `
      <div class="flex items-center justify-center p-12 text-gray-400">
        <div class="animate-spin rounded-full h-8 w-8 border-b-2 border-indigo-600 mr-3"></div>
        <span>Loading Production Units...</span>
      </div>
    `;

    try {
      const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
      const resp = isServerAdmin
        ? await AuthAPI.listDedicatedProductionUnits()
        : await AuthAPI.getMyProductionUnits();
      const pus = Array.isArray(resp) ? resp : (resp.production_units || resp.business_units || resp.data || []);
      this.productionUnits = pus;
      if (!isServerAdmin && pus.length === 1 && pus[0].id) {
        this.setActivePUContext(pus[0].id);
      }

      let cardsHtml = '';
      if (pus.length === 0) {
        cardsHtml = `
          <div class="col-span-full bg-white border border-dashed border-gray-300 rounded-xl p-12 text-center">
            <div class="w-16 h-16 mx-auto mb-4 rounded-full bg-emerald-50 text-emerald-500 flex items-center justify-center text-2xl font-bold">🏭</div>
            <h3 class="text-base font-bold text-gray-800">No Production Units Configured</h3>
            <p class="text-xs text-gray-500 mt-1 max-w-md mx-auto">${isServerAdmin ? "Use the '+ Add Production Unit' button above to create a new manufacturing facility or cleanroom line." : "No Production Units are currently assigned to your administrator account."}</p>
          </div>
        `;
      } else {
        cardsHtml = pus.map(pu => {
          return `
            <div class="group bg-white border border-gray-200 hover:border-emerald-500 rounded-xl p-6 shadow-sm hover:shadow-lg transition-all duration-200 flex flex-col justify-between relative">
              
              <div>
                <div class="flex items-center justify-between mb-4">
                  <span class="font-mono text-xs font-bold px-2.5 py-1 rounded bg-slate-900 text-emerald-300 tracking-wider">
                    ${pu.code}
                  </span>
                  <!-- User Count Badge, Edit and Delete Buttons -->
                  <div class="flex items-center space-x-1.5">
                    <span class="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
                      👥 ${pu.user_count ?? 0} ${(pu.user_count ?? 0) === 1 ? 'User' : 'Users'}
                    </span>
                    ${isServerAdmin ? `
                      <button type="button"
                              onclick="event.stopPropagation(); AdminPortal.openEditPUModal('${pu.id}')"
                              class="p-1 rounded-lg text-gray-400 hover:text-indigo-600 hover:bg-indigo-50 transition-colors"
                              title="Edit Production Unit (Rename / Change ID)">
                        ✏️
                      </button>
                      <button type="button"
                              onclick="event.stopPropagation(); AdminPortal.openDeletePUModal('${pu.id}')"
                              class="p-1 rounded-lg text-gray-400 hover:text-rose-600 hover:bg-rose-50 transition-colors"
                              title="Delete Production Unit">
                        🗑️
                      </button>
                    ` : ''}
                  </div>
                </div>

                <h3 class="text-base font-extrabold text-gray-900 group-hover:text-emerald-600 transition-colors">
                  ${pu.name}
                </h3>
                <p class="text-xs text-gray-500 mt-2 line-clamp-2 leading-relaxed">
                  ${pu.description || 'Hardware Assembly & Traceability Production Unit.'}
                </p>
              </div>

              <!-- Actions on Card -->
              <div class="mt-6 pt-4 border-t border-gray-100 grid grid-cols-3 gap-1.5 text-xs">
                <a href="pipeline.html?pu=${encodeURIComponent(pu.id)}"
                   onclick="AdminPortal.setActivePUContext('${pu.id}')"
                   class="py-2 px-2 bg-indigo-50 hover:bg-indigo-600 text-indigo-700 hover:text-white rounded-lg font-bold transition-all text-center flex items-center justify-center space-x-1"
                   title="View Traceability Chain">
                  <span>⚡</span><span>Trace</span>
                </a>
                <a href="settings.html?pu=${encodeURIComponent(pu.id)}"
                   onclick="AdminPortal.setActivePUContext('${pu.id}')"
                   class="py-2 px-2 bg-slate-100 hover:bg-indigo-50 hover:text-indigo-600 text-slate-700 border border-slate-200 rounded-lg font-bold transition-all text-center flex items-center justify-center space-x-1"
                   title="Customize BoM components and units">
                  <span>⚙️</span><span>Customize</span>
                </a>
                <button onclick="AdminPortal.selectPU('${pu.id}')"
                        class="py-2 px-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-bold transition-all flex items-center justify-center space-x-1"
                        title="Manage Team">
                  <span>👥</span><span>Team</span>
                </button>
              </div>
            </div>
          `;
        }).join('');
      }

      container.innerHTML = `
        <div class="space-y-6">
          <!-- Top Bar: Action Buttons & PU Header -->
          <div class="masar-page-banner bg-white border border-gray-200 rounded-xl p-5 shadow-sm flex flex-wrap items-center justify-between gap-4">
            <div class="flex items-center space-x-4">
              ${isServerAdmin ? `
                <!-- Plus Sign at Top Left Corner to Add PU (Server Admin Only) -->
                <button onclick="AdminPortal.openAddPUModal()" 
                        class="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-bold flex items-center space-x-2 shadow-sm transition-all hover:shadow">
                  <span class="text-base leading-none font-bold">+</span>
                  <span>Add Production Unit</span>
                </button>
              ` : ''}

              <div class="${isServerAdmin ? 'border-l border-gray-200 pl-4' : ''}">
                <div class="flex items-center space-x-2">
                  <span class="text-sm font-bold text-gray-900">Production Units</span>
                  <span class="px-2 py-0.5 rounded text-[10px] font-bold bg-slate-900 text-emerald-400">${isServerAdmin ? 'Dedicated Portal' : 'PU Admin Portal'}</span>
                </div>
                <p class="text-[11px] text-gray-500">${isServerAdmin ? 'Dedicated manufacturing facilities, cleanroom assembly lines, and user rosters.' : 'Configure divisions, work centers, BoM, parameters, and team members for your assigned Production Unit.'}</p>
              </div>
            </div>

            <div class="flex items-center space-x-2">
              <span class="px-2.5 py-1 bg-gray-100 text-gray-700 rounded-md font-semibold text-[11px]">
                Total Facilities: <strong>${pus.length}</strong>
              </span>
              <button onclick="AdminPortal.loadProductionUnits()" class="px-3 py-1.5 bg-white hover:bg-gray-50 border border-gray-300 rounded text-gray-600 text-xs font-medium">
                🔄 Refresh
              </button>
            </div>
          </div>

          <!-- Production Units Cards Grid -->
          <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8">
            ${cardsHtml}
          </div>
        </div>
      `;
    } catch (err) {
      container.innerHTML = `
        <div class="bg-rose-50 border border-rose-200 text-rose-700 p-6 rounded-xl text-xs">
          <strong>Failed to load production units:</strong> ${err.message}
          <div class="mt-3">
            <button onclick="AdminPortal.loadProductionUnits()" class="px-3 py-1 bg-rose-600 text-white rounded font-medium">Retry</button>
          </div>
        </div>
      `;
    }
  },

  _escapeAttr: function(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  },

  selectPU: function(id) {
    const pu = (this.productionUnits || []).find(b => b.id === id);
    if (!pu) return;
    this.selectedPU = pu;
    this._setStoredPU(pu);
    this.loadPUUsers(this.selectedPU);
  },

  /* -------------------------------------------------------------
   * LEVEL 3: Production Unit Users View (PU Admin at Top)
   * ------------------------------------------------------------- */
  loadPUUsers: async function(pu) {
    const container = document.getElementById('admin-content-area');
    if (!container) return;

    if (!pu) {
      pu = this._getStoredPU();
    }
    if (!pu) {
      this.loadProductionUnits();
      return;
    }

    this.selectedPU = pu;
    this._setStoredPU(pu);

    const orgName = 'TII Industrial';

    const breadcrumbs = [
      { title: 'Production Units', click: 'AdminPortal.loadProductionUnits()', active: false },
      { title: pu.name, active: true }
    ];
    this.renderAdminBreadcrumbs(breadcrumbs);

    container.innerHTML = `
      <div class="flex items-center justify-center p-12 text-gray-400">
        <div class="animate-spin rounded-full h-8 w-8 border-b-2 border-indigo-600 mr-3"></div>
        <span>Loading User Roster for ${pu.name}...</span>
      </div>
    `;

    try {
      const [resp, respStages] = await Promise.all([
        AuthAPI.listPUUsers(pu.id),
        AuthAPI.listPipelineStages(pu.id).catch(() => ({ stages: [] }))
      ]);
      const users = Array.isArray(resp) ? resp : (resp.users || resp.data || []);
      const stages = respStages.stages || [];

      // Build parent lookup and detect parent stages
      const stageMap = {};
      const parentStageKeys = new Set();
      stages.forEach(s => {
        stageMap[s.stage_key] = s;
        if (s.parent_stage_key) {
          parentStageKeys.add(s.parent_stage_key);
        }
      });

      // Render Operator Users Table
      let allUsersHtml = '';
      if (users.length === 0) {
        allUsersHtml = `
          <tr>
            <td colspan="5" class="py-12 text-center text-xs text-gray-400">
              <div class="text-2xl mb-2">👥</div>
              <p class="font-bold text-gray-700">No team members currently enrolled in this production unit.</p>
            </td>
          </tr>
        `;
      } else {
        const sortedUsers = [...users].sort((a, b) => (a.full_name || '').localeCompare(b.full_name || ''));

        allUsersHtml = sortedUsers.map(u => {
          const unitBadges = [];
          (u.roles || []).forEach(r => {
            const rawRole = typeof r === 'string' ? r : (r && r.role ? r.role : '');
            if (!rawRole) return;

            // System Admin role
            if (rawRole === 'PU_ADMIN' || rawRole === 'PUAdmin') {
              unitBadges.push(`
                <span class="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold bg-purple-100 text-purple-900 border border-purple-300 mr-1.5 mb-1">
                  <span class="mr-1">🔑</span>
                  <span>PU Admin</span>
                  <button onclick="AdminPortal.removeUserRole('${pu.id}', '${u.id}', '${rawRole}')"
                          class="ml-1.5 text-purple-400 hover:text-rose-600 font-bold transition-colors" title="Remove role">✕</button>
                </span>
              `);
              return;
            }

            let stageKey = rawRole;
            if (rawRole.includes(':')) {
              stageKey = rawRole.split(':').slice(1).join(':');
            }

            // Exclude parent grouping units (like INVENTORY or BUILD) that have child sub-units
            if (parentStageKeys.has(stageKey)) {
              return;
            }

            // Format as parent.child in lowercase, e.g. "inventory.receive", "inventory.verify&store"
            const stageObj = stageMap[stageKey];
            let unitFormatted = stageKey.toLowerCase();
            if (stageKey === 'VERIFY_STORE' || stageKey === 'inventory.verify&store') {
              unitFormatted = 'inventory.verify&store';
            } else if (stageObj && stageObj.parent_stage_key) {
              unitFormatted = `${stageObj.parent_stage_key.toLowerCase()}.${stageKey.toLowerCase()}`;
            } else if (stageKey.includes('.')) {
              unitFormatted = stageKey.toLowerCase();
            }

            unitBadges.push(`
              <span class="inline-flex items-center px-2.5 py-0.5 rounded text-[11px] font-mono font-bold bg-indigo-50 text-indigo-700 border border-indigo-200 mr-1.5 mb-1 shadow-xs">
                <span class="mr-1 text-xs">📍</span>
                <span>${unitFormatted}</span>
                <button onclick="AdminPortal.removeUserRole('${pu.id}', '${u.id}', '${rawRole}')"
                        class="ml-1.5 text-gray-400 hover:text-rose-600 font-bold transition-colors" title="Remove unit access">✕</button>
              </span>
            `);
          });

          const unitsHtml = unitBadges.join('') || '<span class="text-gray-400 italic text-[11px]">No units assigned</span>';

          const statusBadge = u.is_active
            ? `<span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">🟢 Active</span>`
            : `<span class="inline-flex items-center px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800 border border-amber-200">🟡 Inactive (Invited)</span>`;

          return `
            <tr class="hover:bg-gray-50/80 transition-colors border-b border-gray-100 text-xs">
              <td class="py-3 px-4 text-gray-900">
                <div class="flex items-center space-x-2">
                  <span>👤</span>
                  <span class="font-bold">${u.full_name || 'Invited Operator'}</span>
                </div>
              </td>
              <td class="py-3 px-4 text-gray-600 font-mono">${u.email}</td>
              <td class="py-3 px-4">${unitsHtml}</td>
              <td class="py-3 px-4">${statusBadge}</td>
              <td class="py-3 px-4 text-right space-x-1.5 whitespace-nowrap">
                <button onclick="AdminPortal.openAddUserRoleModal('${u.id}', '${(u.full_name || u.email).replace(/'/g, "\\'")}')"
                        class="px-2.5 py-1 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 rounded text-[11px] font-bold transition-all inline-flex items-center space-x-1">
                  <span>➕</span><span>Assign Units</span>
                </button>
                <button onclick="AdminPortal.openResetPasswordModal('${pu.id}', '${u.id}', '${(u.full_name || u.email).replace(/'/g, "\\'")}', '${(u.email || '').replace(/'/g, "\\'")}')"
                        class="px-2.5 py-1 bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200 rounded text-[11px] font-bold transition-all inline-flex items-center space-x-1"
                        title="Reset password for this user">
                  <span>🔑</span><span>Reset Password</span>
                </button>
                <button onclick="AdminPortal.removeUserFromPU('${pu.id}', '${u.id}', '${(u.full_name || u.email).replace(/'/g, "\\'")}')"
                        class="px-2.5 py-1 bg-white hover:bg-rose-50 text-rose-600 hover:text-rose-700 border border-rose-200 hover:border-rose-300 rounded text-[11px] font-bold shadow-sm transition-all inline-flex items-center space-x-1">
                  <span>🗑️</span><span>Remove</span>
                </button>
              </td>
            </tr>
          `;
        }).join('');
      }

      const headerTooltip = this._escapeAttr(
        pu.description
          ? `${pu.description} — Facility Team & Member Units (${users.length} ${users.length === 1 ? 'Member' : 'Members'})`
          : `Facility Team & Member Units (${users.length} ${users.length === 1 ? 'Member' : 'Members'})`
      );

      container.innerHTML = `
        <div class="space-y-6">
          <!-- Top Bar: PU Header & Back Navigation -->
          <div title="${headerTooltip}" class="masar-page-banner bg-white border border-gray-200 rounded-xl p-5 shadow-sm flex flex-wrap items-center justify-between gap-4 cursor-help">
            <div class="flex items-center space-x-2">
              <span class="font-mono text-xs font-bold bg-slate-900 text-emerald-300 px-2 py-0.5 rounded">${this._escapeAttr(pu.code)}</span>
              <h1 class="text-base font-bold text-gray-900">${this._escapeAttr(pu.name)} — Team Management</h1>
            </div>

            <div class="flex items-center space-x-2">
              <button onclick="AdminPortal.loadProductionUnits()" class="px-3 py-1.5 bg-gray-100 hover:bg-gray-200 rounded text-gray-700 text-xs font-semibold flex items-center space-x-1">
                <span>←</span><span>Back to Production Units</span>
              </button>
            </div>
          </div>

          <div class="bg-white border border-gray-200 rounded-xl shadow-sm overflow-hidden">
            <div title="Add new team members and manage assigned operational pipeline units" class="px-6 py-4 border-b border-gray-200 flex items-center justify-between cursor-help">
              <div>
                <h3 class="text-xs font-extrabold uppercase tracking-wider text-gray-700">Team Members & Assigned Units</h3>
              </div>
              <div class="flex items-center space-x-2">
                <span class="text-xs font-semibold text-gray-600 bg-gray-100 px-2.5 py-1 rounded-full">
                  ${users.length} ${users.length === 1 ? 'Member' : 'Members'}
                </span>
                <button onclick="AdminPortal.openInvitePUUserModal()" class="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded text-xs font-bold flex items-center space-x-1 shadow-sm transition-all">
                  <span>+</span><span>Add User</span>
                </button>
              </div>
            </div>

            <div class="overflow-x-auto">
              <table class="w-full text-left border-collapse">
                <thead>
                  <tr class="bg-gray-50 border-b border-gray-200 text-[10px] uppercase tracking-wider font-extrabold text-gray-500">
                    <th class="py-3 px-4">Full Name</th>
                    <th class="py-3 px-4">Email Address</th>
                    <th class="py-3 px-4">Assigned Units</th>
                    <th class="py-3 px-4">Status</th>
                    <th class="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  ${allUsersHtml}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      `;
    } catch (err) {
      container.innerHTML = `
        <div class="bg-rose-50 border border-rose-200 text-rose-700 p-6 rounded-xl text-xs">
          <strong>Failed to load PU users:</strong> ${err.message}
          <div class="mt-3">
            <button onclick="AdminPortal.loadPUUsers(AdminPortal.selectedPU)" class="px-3 py-1 bg-rose-600 text-white rounded font-medium">Retry</button>
          </div>
        </div>
      `;
    }
  },

  renderAdminBreadcrumbs: function(crumbs) {
    const el = document.getElementById('admin-breadcrumbs');
    if (!el) return;

    el.innerHTML = crumbs.map((crumb, idx) => {
      const isLast = idx === crumbs.length - 1;
      if (isLast) {
        return `<span class="font-extrabold text-gray-800 uppercase tracking-wider text-[11px]">${crumb.title}</span>`;
      }
      return `
        <button onclick="${crumb.click}" class="hover:text-indigo-600 font-medium">
          ${crumb.title}
        </button>
        <span class="text-gray-400">/</span>
      `;
    }).join(' ');
  },

  /* -------------------------------------------------------------
   * MODALS: Add PU, Add PU Admin
   * ------------------------------------------------------------- */
  openAddPUModal: function() {
    const modal = document.getElementById('modal-add-pu') || document.getElementById('modal-add-bu');
    if (modal) modal.classList.remove('hidden');
    const input = document.getElementById('new-pu-code') || document.getElementById('new-bu-code');
    if (input) input.focus();
  },

  submitAddPU: async function(e) {
    if (e) e.preventDefault();
    const codeEl = document.getElementById('new-pu-code') || document.getElementById('new-bu-code');
    const nameEl = document.getElementById('new-pu-name') || document.getElementById('new-bu-name');
    const descEl = document.getElementById('new-pu-desc') || document.getElementById('new-bu-desc');
    const errEl = document.getElementById('new-pu-error') || document.getElementById('new-bu-error');

    const code = codeEl ? codeEl.value.trim().toUpperCase() : '';
    const name = nameEl ? nameEl.value.trim() : '';
    const desc = descEl ? descEl.value.trim() : '';

    if (!code || !name) {
      if (errEl) {
        errEl.textContent = 'Please specify both production unit code and name.';
        errEl.classList.remove('hidden');
      }
      return;
    }

    try {
      await AuthAPI.createDedicatedProductionUnit(code, name, desc);
      showToast(`Production unit '${name}' created successfully!`, 'success');
      this.closeAllModals();
      this.loadProductionUnits();
      if (window.MasarLayout && typeof MasarLayout.loadProductionUnits === 'function') {
        MasarLayout.loadProductionUnits();
      }
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      }
    }
  },

  openEditPUModal: function(id) {
    const pu = (this.productionUnits || []).find(b => b.id === id)
      || (this.selectedPU && this.selectedPU.id === id ? this.selectedPU : null)
      || (this.myProductionUnits || []).find(b => b.id === id);
    if (!pu) {
      showToast('Production unit not found', 'error');
      return;
    }

    const modal = document.getElementById('modal-edit-pu');
    const idEl = document.getElementById('edit-pu-id');
    const codeEl = document.getElementById('edit-pu-code');
    const nameEl = document.getElementById('edit-pu-name');
    const descEl = document.getElementById('edit-pu-desc');
    const errEl = document.getElementById('edit-pu-error');

    if (idEl) idEl.value = pu.id;
    if (codeEl) codeEl.value = pu.code || '';
    if (nameEl) nameEl.value = pu.name || '';
    if (descEl) descEl.value = pu.description || '';
    if (errEl) errEl.classList.add('hidden');
    if (modal) modal.classList.remove('hidden');
    if (codeEl) codeEl.focus();
  },

  submitEditPU: async function(e) {
    if (e) e.preventDefault();
    const idEl = document.getElementById('edit-pu-id');
    const codeEl = document.getElementById('edit-pu-code');
    const nameEl = document.getElementById('edit-pu-name');
    const descEl = document.getElementById('edit-pu-desc');
    const errEl = document.getElementById('edit-pu-error');
    const submitBtn = document.getElementById('edit-pu-submit-btn');

    const puId = idEl ? idEl.value.trim() : '';
    const code = codeEl ? codeEl.value.trim() : '';
    const name = nameEl ? nameEl.value.trim() : '';
    const desc = descEl ? descEl.value.trim() : '';

    if (!puId || !code || !name) {
      if (errEl) {
        errEl.textContent = 'Please specify both production unit ID / code and name.';
        errEl.classList.remove('hidden');
      }
      return;
    }

    if (errEl) errEl.classList.add('hidden');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Saving...';
    }

    try {
      const updated = await AuthAPI.updateProductionUnit(puId, code, name, desc);
      showToast(`Production unit updated to '${updated.code} - ${updated.name}'.`, 'success');
      this.closeAllModals();

      // Keep local caches and sessionStorage in sync
      if (Array.isArray(this.productionUnits)) {
        this.productionUnits = this.productionUnits.map(p => (p.id === puId ? { ...p, ...updated } : p));
      }
      if (Array.isArray(this.myProductionUnits)) {
        this.myProductionUnits = this.myProductionUnits.map(p => (p.id === puId ? { ...p, ...updated } : p));
      }

      if (this.selectedPU && this.selectedPU.id === puId) {
        this.selectedPU = { ...this.selectedPU, ...updated };
        this._setStoredPU(this.selectedPU);
        await this.loadPUUsers(this.selectedPU);
      } else {
        await this.loadProductionUnits();
      }

      if (window.MasarLayout && typeof MasarLayout.loadProductionUnits === 'function') {
        MasarLayout.loadProductionUnits();
      }
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      }
      showToast('Update failed: ' + err.message, 'error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Save Changes';
      }
    }
  },

  /* -------------------------------------------------------------
   * MODAL: Confirm Deletion (PU)
   * ------------------------------------------------------------- */
  openDeletePUModal: function(id) {
    const pu = (this.productionUnits || []).find(b => b.id === id);
    const name = pu ? pu.name : 'Production Unit';
    const code = pu ? pu.code : '';
    this.pendingDelete = { type: 'pu', id: id, name: name, code: code };
    const modal = document.getElementById('modal-confirm-delete');
    const titleEl = document.getElementById('confirm-delete-title');
    const msgEl = document.getElementById('confirm-delete-message');
    const subtextEl = document.getElementById('confirm-delete-subtext');
    const errEl = document.getElementById('confirm-delete-error');

    if (titleEl) titleEl.innerHTML = `<span class="text-rose-500">🗑️</span><span>Delete Production Unit</span>`;
    if (msgEl) msgEl.innerHTML = `Are you sure you want to delete production unit <strong>${code} - ${name}</strong>?`;
    if (subtextEl) subtextEl.innerHTML = `<strong>Account Update Policy:</strong> PU Administrator and user memberships in this production unit will be unlinked. If users hold roles in other production units, their accounts and other assignments will remain intact.`;
    if (errEl) errEl.classList.add('hidden');

    if (modal) modal.classList.remove('hidden');
  },

  submitConfirmDelete: async function() {
    if (!this.pendingDelete) return;
    const btn = document.getElementById('confirm-delete-btn');
    const errEl = document.getElementById('confirm-delete-error');
    if (errEl) errEl.classList.add('hidden');

    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Deleting...';
    }

    try {
      await AuthAPI.deleteProductionUnit(this.pendingDelete.id);
      showToast(`Production Unit '${this.pendingDelete.name}' deleted successfully.`, 'success');
      this.closeAllModals();
      this.pendingDelete = null;
      this.loadProductionUnits();
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      }
      showToast('Deletion failed: ' + err.message, 'error');
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = 'Delete Permanently';
      }
    }
  },

  togglePasswordVisibility: function(inputId) {
    const el = document.getElementById(inputId);
    if (!el) return;
    el.type = el.type === 'password' ? 'text' : 'password';
  },

  getCurrentPU: function() {
    const adminSection = document.getElementById('section-admin');
    if (adminSection && !adminSection.classList.contains('hidden') && this.selectedPU && this.selectedPU.id) {
      return this.selectedPU;
    }
    const active = this.getActiveTenantPU();
    if (active && active.id) return active;
    if (this.selectedPU && this.selectedPU.id) return this.selectedPU;
    return null;
  },

  refreshCurrentViews: async function() {
    if (this.selectedPU) {
      const adminSection = document.getElementById('section-admin-portal');
      if (adminSection && !adminSection.classList.contains('hidden')) {
        await this.loadPUUsers(this.selectedPU);
      }
    }
    const operatorSection = document.getElementById('section-operator-workspace');
    if (operatorSection && !operatorSection.classList.contains('hidden')) {
      await this.renderAssignedWorkstations();
    }
  },

  generateRandomOTP: function(inputId) {
    const charset = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%';
    let otp = '';
    const randomVals = new Uint8Array(12);
    window.crypto.getRandomValues(randomVals);
    for (let i = 0; i < 12; i++) {
      otp += charset[randomVals[i] % charset.length];
    }
    const input = document.getElementById(inputId);
    if (input) {
      input.value = otp;
      input.type = 'text';
    }
  },

  /* -------------------------------------------------------------
   * PIPELINE STAGES TREE BUILDER & RENDERER
   * ------------------------------------------------------------- */
  buildStagesHierarchy: function(stages) {
    const stageMap = {};
    const rootStages = [];

    // Index all stages
    stages.forEach(st => {
      stageMap[st.stage_key] = { ...st, children: [] };
    });

    // Partition into roots and children based on parent_stage_key
    stages.forEach(st => {
      const node = stageMap[st.stage_key];
      if (st.parent_stage_key && stageMap[st.parent_stage_key] && st.parent_stage_key !== st.stage_key) {
        stageMap[st.parent_stage_key].children.push(node);
      } else {
        rootStages.push(node);
      }
    });

    // Sort roots by sequence_num
    rootStages.sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));

    // Sort children within each root
    rootStages.forEach(root => {
      root.children.sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));
    });

    return rootStages;
  },

  renderStagesTree: function(containerId, stages, cbName, countBadgeId) {
    const container = document.getElementById(containerId);
    if (!container) return;

    if (!stages || stages.length === 0) {
      container.innerHTML = `<div class="p-4 text-center text-xs text-gray-400 italic">No pipeline stages defined for this production unit.</div>`;
      return;
    }

    const tree = this.buildStagesHierarchy(stages);

    const getIcon = (key, isSub, asmType) => {
      const k = (key || '').toUpperCase();
      if (k.includes('RECEIVE')) return '📥';
      if (k.includes('VERIFY') || k.includes('INSPECT')) return '🔍';
      if (k.includes('STORE')) return '📦';
      if (asmType === 'SOURCE' || k.startsWith('SRC_')) return '📡';
      if (asmType === 'RECEIVER' || k.startsWith('RCV_')) return '🛰️';
      if (isSub || k.startsWith('BUILD_')) return '⚙️';
      if (k.includes('BUILD')) return '🏭';
      if (k.includes('TEST')) return '🧪';
      if (k.includes('PACK')) return '📦';
      if (k.includes('RELEASE')) return '🚀';
      return '🏷️';
    };

    const getTypeBadge = (st) => {
      if (st.is_work_center || st.is_subunit || st.is_subassembly || st.parent_stage_key) {
        return `<span class="px-1.5 py-0.2 rounded text-[9px] font-mono bg-amber-100 text-amber-800 border border-amber-200">Work Center</span>`;
      }
      return `<span class="px-1.5 py-0.2 rounded text-[9px] font-mono bg-slate-100 text-slate-700 border border-slate-200">Seq ${st.sequence_num || 0}</span>`;
    };

    let html = '';

    tree.forEach((root, idx) => {
      const hasChildren = root.children && root.children.length > 0;
      const rootId = `tree-branch-${idx}-${root.stage_key}`;
      const rootIcon = getIcon(root.stage_key, root.is_subassembly, root.assembly_type);

      if (!hasChildren) {
        // Leaf root stage (e.g. Test, Package, Release)
        const unitDisplay = root.stage_key.toLowerCase();
        html += `
          <div class="stage-tree-item bg-white border border-gray-200 rounded-lg p-2.5 hover:border-indigo-300 transition-all shadow-xs flex items-center justify-between">
            <label class="flex items-center space-x-2.5 cursor-pointer flex-1">
              <input type="checkbox" name="${cbName}" value="${root.stage_key}" id="cb_${root.stage_key}"
                     onchange="AdminPortal.onStageTreeCheckboxChange('${cbName}', '${countBadgeId}')"
                     class="rounded text-indigo-600 focus:ring-indigo-500 w-4 h-4">
              <span class="text-base">${rootIcon}</span>
              <div>
                <div class="font-bold text-gray-900 text-xs flex items-center space-x-1.5">
                  <span>${root.name}</span>
                  <span class="text-[10px] text-gray-400 font-mono font-normal">(${unitDisplay})</span>
                </div>
                ${root.description ? `<p class="text-[10px] text-gray-500 line-clamp-1">${root.description}</p>` : ''}
              </div>
            </label>
            ${getTypeBadge(root)}
          </div>
        `;
      } else {
        // Branch parent stage with sub-units (e.g. Inventory, Build)
        html += `
          <div class="stage-tree-branch border border-gray-200 rounded-lg overflow-hidden bg-white shadow-xs" id="${rootId}">
            <!-- Parent Branch Header -->
            <div class="flex items-center justify-between p-2.5 bg-gray-50/90 border-b border-gray-200 hover:bg-gray-100/80 transition-colors">
              <div class="flex items-center space-x-2 flex-1">
                <button type="button" onclick="AdminPortal.toggleStageTreeBranch('${rootId}')"
                        class="tree-branch-toggle text-gray-500 hover:text-indigo-600 w-5 h-5 rounded flex items-center justify-center font-bold text-xs hover:bg-gray-200 transition-colors"
                        title="Expand / Collapse">
                  ▼
                </button>
                <input type="checkbox" id="cb_${root.stage_key}"
                       data-is-parent="true" data-stage-key="${root.stage_key}"
                       onchange="AdminPortal.onStageTreeParentToggle('${root.stage_key}', '${cbName}', '${countBadgeId}')"
                       class="rounded text-indigo-600 focus:ring-indigo-500 w-4 h-4">
                <label for="cb_${root.stage_key}" class="cursor-pointer font-bold text-gray-900 text-xs flex items-center space-x-1.5">
                  <span class="text-base">${rootIcon}</span>
                  <span>Stage ${root.sequence_num || 0}: ${root.name}</span>
                  <span class="text-[10px] text-gray-400 font-mono font-normal">(${root.stage_key.toLowerCase()})</span>
                </label>
              </div>
              <div class="flex items-center space-x-2">
                <span class="text-[10px] px-2 py-0.5 rounded-full font-bold bg-indigo-50 text-indigo-700 border border-indigo-200">
                  ${root.children.length} Units
                </span>
              </div>
            </div>

            <!-- Children Sub-Units List -->
            <div class="tree-branch-children p-2 pl-7 space-y-1.5 bg-gray-50/20 border-t border-gray-100">
              ${root.children.map(child => {
                const childIcon = getIcon(child.stage_key, child.is_subassembly, child.assembly_type);
                const childUnitDisplay = child.stage_key === 'VERIFY_STORE' ? 'inventory.verify&store' : `${root.stage_key.toLowerCase()}.${child.stage_key.toLowerCase()}`;
                return `
                  <div class="flex items-center justify-between p-1.5 rounded hover:bg-white border border-transparent hover:border-gray-200 transition-colors">
                    <label class="flex items-center space-x-2 cursor-pointer flex-1">
                      <input type="checkbox" name="${cbName}" value="${child.stage_key}" id="cb_${child.stage_key}"
                             data-parent-key="${root.stage_key}"
                             onchange="AdminPortal.onStageTreeCheckboxChange('${cbName}', '${countBadgeId}')"
                             class="rounded text-indigo-600 focus:ring-indigo-500 w-3.5 h-3.5">
                      <span class="text-xs">${childIcon}</span>
                      <span class="text-xs font-semibold text-gray-800">${child.name}</span>
                      <span class="text-[10px] text-gray-400 font-mono">(${childUnitDisplay})</span>
                    </label>
                    ${getTypeBadge(child)}
                  </div>
                `;
              }).join('')}
            </div>
          </div>
        `;
      }
    });

    container.innerHTML = html;
    this.updateStageTreeCount(cbName, countBadgeId);
  },

  onStageTreeParentToggle: function(parentKey, cbName, countBadgeId) {
    const parentCb = document.querySelector(`input[data-stage-key="${parentKey}"][data-is-parent="true"]`);
    if (!parentCb) return;
    const isChecked = parentCb.checked;
    const childCbs = document.querySelectorAll(`input[name="${cbName}"][data-parent-key="${parentKey}"]`);
    childCbs.forEach(cb => { cb.checked = isChecked; });
    this.updateStageTreeCount(cbName, countBadgeId);
  },

  onStageTreeCheckboxChange: function(cbName, countBadgeId) {
    const parentCbs = document.querySelectorAll(`input[data-is-parent="true"]`);
    parentCbs.forEach(parentCb => {
      const parentKey = parentCb.dataset.stageKey;
      const childCbs = Array.from(document.querySelectorAll(`input[name="${cbName}"][data-parent-key="${parentKey}"]`));
      if (childCbs.length > 0) {
        const checkedCount = childCbs.filter(cb => cb.checked).length;
        if (checkedCount === childCbs.length && checkedCount > 0) {
          parentCb.checked = true;
          parentCb.indeterminate = false;
        } else if (checkedCount > 0) {
          parentCb.checked = false;
          parentCb.indeterminate = true;
        } else {
          parentCb.checked = false;
          parentCb.indeterminate = false;
        }
      }
    });
    this.updateStageTreeCount(cbName, countBadgeId);
  },

  updateStageTreeCount: function(cbName, countBadgeId) {
    const badge = document.getElementById(countBadgeId);
    if (!badge) return;
    const checked = document.querySelectorAll(`input[name="${cbName}"]:checked:not([data-is-parent="true"])`);
    badge.textContent = `${checked.length} ${checked.length === 1 ? 'Unit' : 'Units'} Selected`;
    if (checked.length > 0) {
      badge.classList.remove('bg-gray-100', 'text-gray-600', 'border-gray-200');
      badge.classList.add('bg-emerald-50', 'text-emerald-700', 'border-emerald-200');
    } else {
      badge.classList.remove('bg-emerald-50', 'text-emerald-700', 'border-emerald-200');
      badge.classList.add('bg-gray-100', 'text-gray-600', 'border-gray-200');
    }
  },

  toggleStageTreeBranch: function(branchId) {
    const branch = document.getElementById(branchId);
    if (!branch) return;
    const childrenContainer = branch.querySelector('.tree-branch-children');
    const toggleBtn = branch.querySelector('.tree-branch-toggle');
    if (!childrenContainer) return;
    const isHidden = childrenContainer.classList.contains('hidden');
    if (isHidden) {
      childrenContainer.classList.remove('hidden');
      if (toggleBtn) toggleBtn.textContent = '▼';
    } else {
      childrenContainer.classList.add('hidden');
      if (toggleBtn) toggleBtn.textContent = '▶';
    }
  },

  expandAllStageTreeBranches: function(containerId, expand) {
    const container = document.getElementById(containerId);
    if (!container) return;
    const childrenContainers = container.querySelectorAll('.tree-branch-children');
    const toggleBtns = container.querySelectorAll('.tree-branch-toggle');
    childrenContainers.forEach(c => {
      if (expand) c.classList.remove('hidden');
      else c.classList.add('hidden');
    });
    toggleBtns.forEach(btn => {
      btn.textContent = expand ? '▼' : '▶';
    });
  },

  toggleAllStageTreeCheckboxes: function(cbName, countBadgeId, selectAll) {
    const cbs = document.querySelectorAll(`input[name="${cbName}"]`);
    cbs.forEach(cb => {
      cb.checked = selectAll;
      cb.indeterminate = false;
    });
    const parentCbs = document.querySelectorAll(`input[data-is-parent="true"]`);
    parentCbs.forEach(cb => {
      cb.checked = selectAll;
      cb.indeterminate = false;
    });
    this.updateStageTreeCount(cbName, countBadgeId);
  },

  openInvitePUUserModal: async function() {
    const pu = this.getCurrentPU();
    if (!pu) {
      showToast('No active Production Unit selected.', 'error');
      return;
    }

    const titleEl = document.getElementById('invite-pu-name-modal');
    if (titleEl) titleEl.textContent = `${pu.code} - ${pu.name}`;

    const emailInput = document.getElementById('invite-user-email');
    if (emailInput) emailInput.value = '';

    const errEl = document.getElementById('invite-pu-error');
    if (errEl) errEl.classList.add('hidden');

    this.generateRandomOTP('invite-user-otp');

    const treeContainer = document.getElementById('invite-stages-tree');
    if (treeContainer) {
      treeContainer.innerHTML = `
        <div class="flex items-center space-x-2 text-gray-400 p-4 text-xs">
          <div class="animate-spin rounded-full h-4 w-4 border-b-2 border-indigo-600"></div>
          <span>Loading pipeline stages tree...</span>
        </div>
      `;
    }

    const modal = document.getElementById('modal-invite-pu-user');
    if (modal) modal.classList.remove('hidden');

    try {
      const respStages = await AuthAPI.listPipelineStages(pu.id).catch(() => ({ stages: [] }));
      const stages = respStages.stages || [];
      this.renderStagesTree('invite-stages-tree', stages, 'invite-stage-cb', 'invite-selected-stages-count');
    } catch (err) {
      if (treeContainer) {
        treeContainer.innerHTML = `<p class="text-xs text-rose-500 p-2">Failed to load stages: ${err.message}</p>`;
      }
    }
  },

  submitInvitePUUser: async function(event) {
    if (event) event.preventDefault();
    const pu = this.getCurrentPU();
    if (!pu) {
      showToast('No active Production Unit selected.', 'error');
      return;
    }

    const email = (document.getElementById('invite-user-email')?.value || '').trim();
    const otp = (document.getElementById('invite-user-otp')?.value || '').trim();
    const checkedStages = Array.from(document.querySelectorAll('input[name="invite-stage-cb"]:checked:not([data-is-parent="true"])')).map(cb => cb.value);

    const errEl = document.getElementById('invite-pu-error');
    if (errEl) errEl.classList.add('hidden');

    if (!email) {
      if (errEl) {
        errEl.textContent = 'Please enter a valid member email address.';
        errEl.classList.remove('hidden');
      }
      return;
    }
    if (!otp || otp.length < 8) {
      if (errEl) {
        errEl.textContent = 'One-time password must be at least 8 characters long.';
        errEl.classList.remove('hidden');
      }
      return;
    }
    if (checkedStages.length === 0) {
      if (errEl) {
        errEl.textContent = 'Please assign access to at least one unit in the production pipeline.';
        errEl.classList.remove('hidden');
      }
      return;
    }

    const finalRoles = checkedStages.map(st => `Operator:${st}`);

    const submitBtn = event?.target?.querySelector('button[type="submit"]');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Sending Invitation...';
    }

    try {
      await AuthAPI.inviteUser(pu.id, email, otp, finalRoles, checkedStages);
      showToast(`Invited ${email} with access to ${checkedStages.length} stage workstation(s). OTP: ${otp}`, 'success');
      this.closeAllModals();
      await this.refreshCurrentViews();
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      }
      showToast('Invitation failed: ' + err.message, 'error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Send Invitation';
      }
    }
  },

  openAddUserRoleModal: async function(userId, userName) {
    const pu = this.getCurrentPU();
    if (!pu) {
      showToast('No active Production Unit selected.', 'error');
      return;
    }

    const targetUserIdInput = document.getElementById('target-user-role-id');
    const targetUserNameEl = document.getElementById('target-user-role-name');
    const treeContainer = document.getElementById('add-role-stages-tree');
    const errEl = document.getElementById('add-role-error');

    if (targetUserIdInput) targetUserIdInput.value = userId;
    if (targetUserNameEl) targetUserNameEl.textContent = userName || 'Member';
    if (errEl) errEl.classList.add('hidden');

    if (treeContainer) {
      treeContainer.innerHTML = `
        <div class="flex items-center space-x-2 text-gray-400 p-4 text-xs">
          <div class="animate-spin rounded-full h-4 w-4 border-b-2 border-indigo-600"></div>
          <span>Loading pipeline units...</span>
        </div>
      `;
    }

    const modal = document.getElementById('modal-add-user-role');
    if (modal) modal.classList.remove('hidden');

    try {
      const respStages = await AuthAPI.listPipelineStages(pu.id).catch(() => ({ stages: [] }));
      const stages = respStages.stages || [];
      this.renderStagesTree('add-role-stages-tree', stages, 'add-unit-cb', 'add-role-selected-count');
    } catch (err) {
      if (treeContainer) {
        treeContainer.innerHTML = `<p class="text-xs text-rose-500 p-2">Failed to load units: ${err.message}</p>`;
      }
    }
  },

  submitAddUserRole: async function(event) {
    if (event) event.preventDefault();
    const pu = this.getCurrentPU();
    if (!pu) {
      showToast('No active Production Unit selected.', 'error');
      return;
    }

    const userId = document.getElementById('target-user-role-id')?.value;
    const checkedStages = Array.from(document.querySelectorAll('input[name="add-unit-cb"]:checked:not([data-is-parent="true"])')).map(cb => cb.value);
    const errEl = document.getElementById('add-role-error');
    if (errEl) errEl.classList.add('hidden');

    if (!userId) {
      if (errEl) {
        errEl.textContent = 'Invalid member selected.';
        errEl.classList.remove('hidden');
      }
      return;
    }
    if (checkedStages.length === 0) {
      if (errEl) {
        errEl.textContent = 'Please select at least one unit to assign.';
        errEl.classList.remove('hidden');
      }
      return;
    }

    const submitBtn = event?.target?.querySelector('button[type="submit"]');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Saving...';
    }

    try {
      for (const st of checkedStages) {
        await AuthAPI.addUserRole(pu.id, userId, `Operator:${st}`);
      }
      showToast(`Assigned ${checkedStages.length} unit(s) to member.`, 'success');
      this.closeAllModals();
      await this.refreshCurrentViews();
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      }
      showToast('Failed to assign units: ' + err.message, 'error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Save Unit Assignments';
      }
    }
  },

  removeUserRole: async function(puId, userId, role) {
    if (!puId) {
      const pu = this.getCurrentPU();
      puId = pu ? pu.id : null;
    }
    if (!puId) {
      showToast('No active Production Unit specified.', 'error');
      return;
    }

    const unitDisplay = role.includes(':') ? role.split(':').slice(1).join(':') : role;
    if (!confirm(`Are you sure you want to remove access to unit '${unitDisplay}' for this member?`)) {
      return;
    }

    try {
      await AuthAPI.removeUserRole(puId, userId, role);
      showToast(`Unit '${unitDisplay}' access removed successfully.`, 'success');
      await this.refreshCurrentViews();
    } catch (err) {
      showToast('Failed to remove unit: ' + err.message, 'error');
    }
  },

  removeUserFromPU: async function(puId, userId, userName) {
    if (!puId) {
      const pu = this.getCurrentPU() || this.selectedPU;
      puId = pu ? pu.id : null;
    }
    if (!puId) {
      showToast('No active Production Unit specified.', 'error');
      return;
    }

    const displayName = userName || 'this user';
    if (!confirm(`Are you sure you want to remove ${displayName} from this Production Unit? All associated roles in this unit will be removed.`)) {
      return;
    }

    try {
      await AuthAPI.removeUserFromPU(puId, userId);
      showToast(`${displayName} was successfully removed from this Production Unit.`, 'success');
      if (this.selectedPU) {
        await this.loadPUUsers(this.selectedPU);
      } else {
        await this.refreshCurrentViews();
      }
    } catch (err) {
      showToast('Failed to remove user: ' + err.message, 'error');
    }
  },

  openResetPasswordModal: function(puId, userId, userName, userEmail) {
    const modal = document.getElementById('modal-admin-reset-password');
    if (!modal) return;
    document.getElementById('reset-pass-pu-id').value = puId || '';
    document.getElementById('reset-pass-user-id').value = userId || '';
    const nameEl = document.getElementById('reset-pass-user-name');
    const emailEl = document.getElementById('reset-pass-user-email');
    if (nameEl) nameEl.textContent = userName || userEmail || 'User';
    if (emailEl) emailEl.textContent = userEmail || '';
    const newInp = document.getElementById('reset-pass-new');
    const confirmInp = document.getElementById('reset-pass-confirm');
    const errEl = document.getElementById('reset-pass-error');
    if (newInp) newInp.value = '';
    if (confirmInp) confirmInp.value = '';
    if (errEl) {
      errEl.textContent = '';
      errEl.classList.add('hidden');
    }
    modal.classList.remove('hidden');
    if (newInp) setTimeout(() => newInp.focus(), 50);
  },

  generateRandomPasswordForReset: function() {
    const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$';
    let pw = 'Msr';
    for (let i = 0; i < 9; i++) {
      pw += chars.charAt(Math.floor(Math.random() * chars.length));
    }
    const newInp = document.getElementById('reset-pass-new');
    const confirmInp = document.getElementById('reset-pass-confirm');
    if (newInp) newInp.value = pw;
    if (confirmInp) confirmInp.value = pw;
  },

  handleAdminResetPasswordSubmit: async function(e) {
    if (e) e.preventDefault();
    const puId = document.getElementById('reset-pass-pu-id')?.value || '';
    const userId = document.getElementById('reset-pass-user-id')?.value || '';
    const newPass = document.getElementById('reset-pass-new')?.value?.trim() || '';
    const confirmPass = document.getElementById('reset-pass-confirm')?.value?.trim() || '';
    const errEl = document.getElementById('reset-pass-error');
    const submitBtn = document.getElementById('reset-pass-submit-btn');

    if (errEl) errEl.classList.add('hidden');
    if (newPass.length < 8) {
      if (errEl) {
        errEl.textContent = 'Password must be at least 8 characters long.';
        errEl.classList.remove('hidden');
      }
      return;
    }
    if (newPass !== confirmPass) {
      if (errEl) {
        errEl.textContent = 'New password and confirmation do not match.';
        errEl.classList.remove('hidden');
      }
      return;
    }

    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Resetting...';
    }
    try {
      const res = await AuthAPI.resetUserPassword(puId, userId, newPass);
      this.closeAllModals();
      showToast(res.message || 'User password reset successfully.', 'success');
      if (this.selectedPU) {
        await this.loadPUUsers(this.selectedPU);
      }
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message || 'Failed to reset password.';
        errEl.classList.remove('hidden');
      }
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Reset Password';
      }
    }
  },

  closeAllModals: function() {
    [
      'modal-add-org', 'modal-add-pu', 'modal-edit-pu', 'modal-add-bu', 'modal-add-pu-admin', 'modal-add-bu-admin',
      'modal-confirm-delete', 'modal-invite-pu-user', 'modal-add-user-role', 'modal-admin-reset-password'
    ].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.classList.add('hidden');
    });

    // Reset error messages and fields
    [
      'new-org-error', 'new-pu-error', 'edit-pu-error', 'new-bu-error', 'new-admin-error', 'confirm-delete-error',
      'invite-pu-error', 'add-role-error'
    ].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.classList.add('hidden');
    });

    this.pendingDelete = null;
  }
};

// Auto-initialize on DOM ready
document.addEventListener('DOMContentLoaded', () => {
  AdminPortal.init();
});
