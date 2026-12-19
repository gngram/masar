/**
 * AppHeaderNav — universal Masar Top Navigation Bar, User Profile & Change Password modals,
 * responsive mobile drawer, card-grid divider/checkerboard polish engine, and PU context resolver.
 * Preserves the canonical `AppHeaderNav` class name while rendering the exact `masar-bak`
 * top-navigation layout styled by `frontend/css/style.css`.
 * Pure ES6 OOP GuiComponent — zero inline event handlers, zero global singletons.
 */
import { GuiComponent } from './GuiComponent.js';
import { ModalDialog } from './ModalDialog.js';
import { toast } from './ToastNotifier.js';
import { defaultUserManager } from '../core/UserManager.js';
import { defaultStateStore } from '../core/StateStore.js';
import { ProductionUnit } from '../domain/ProductionUnit.js';

export class AppHeaderNav extends GuiComponent {
  constructor(userManager = defaultUserManager, stateStore = defaultStateStore) {
    super(null);
    this.userManager = userManager;
    this.stateStore = stateStore;
    this.productionUnits = [];
    this.onGoHome = null;
    this._globalListenersBound = false;
    this._evenColObserver = null;
    this._layoutResizeObserver = null;
    this._evenColTimer = null;
    this._evenColObserverInitialized = false;
    this.profileModal = new ModalDialog({
      id: 'modal-user-profile',
      title: 'User Profile',
      maxWidth: 'max-w-lg',
      headerClass: 'bg-gradient-to-r from-slate-900 via-indigo-950 to-teal-900 text-white',
      closeBtnClass: 'text-gray-300 hover:text-white',
      bodyClass: 'p-5',
    });
    this.passwordModal = new ModalDialog({
      id: 'modal-change-password',
      title: '🔑 Change Password',
      maxWidth: 'max-w-md',
    });
  }

  async init({ skipRefresh = false } = {}) {
    const currentPath = window.location.pathname.split('/').pop() || 'index.html';
    const isLanding = currentPath === 'index.html' || currentPath === '';
    if (!this.userManager.isAuthenticated() && isLanding) {
      return;
    }

    this.enhanceSiteHeader();
    this.renderTopNav();
    this.updateHeaderUserDisplay();
    this.initEvenColumnObserver();

    if (!skipRefresh && this.userManager.isAuthenticated()) {
      const user = await this.userManager.refreshUser();
      if (!user && !isLanding) {
        window.location.href = 'index.html';
        return;
      }
    }

    await this.loadProductionUnits();
    this.renderTopNav();
    this.updateHeaderUserDisplay();
  }

  _bindGlobalNavListeners() {
    if (this._globalListenersBound) return;
    this._globalListenersBound = true;

    document.addEventListener('click', (e) => {
      if (
        !e.target.closest('.masar-nav-dropdown') &&
        !e.target.closest('.masar-mobile-nav-btn') &&
        !e.target.closest('#masar-mobile-nav-drawer')
      ) {
        this.closeAllDropdowns();
      }
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        this.closeAllDropdowns();
      }
    });
  }

  enhanceSiteHeader() {
    const header = document.querySelector('body > header');
    if (!header) return;

    this._bindGlobalNavListeners();

    if (header.dataset.masarHeaderEnhanced !== 'true') {
      header.dataset.masarHeaderEnhanced = 'true';

      const logoImg = header.querySelector('a[href="index.html"] img');
      const logoLink = logoImg ? logoImg.closest('a') : null;
      if (logoLink) logoLink.classList.add('masar-header-logo-link');

      const brandLink = Array.from(header.querySelectorAll('a[href="index.html"]')).find(
        (a) => !a.querySelector('img') && (a.textContent || '').trim().toUpperCase().startsWith('MASAR')
      );
      if (brandLink) {
        brandLink.classList.add('masar-header-brand-title');
        const titleRow = brandLink.parentElement;
        if (titleRow && !titleRow.querySelector('.masar-header-arabic-pill')) {
          const pill = document.createElement('span');
          pill.className = 'masar-header-arabic-pill px-2 py-0.5 rounded-md text-[11px] font-bold bg-teal-400/20 text-teal-200 border border-teal-400/35';
          pill.textContent = 'مسار';
          brandLink.insertAdjacentElement('afterend', pill);
        }
        if (titleRow) {
          Array.from(titleRow.querySelectorAll('span')).forEach((sp) => {
            if (!sp.classList.contains('masar-header-arabic-pill')) {
              sp.classList.add('hidden');
            }
          });
        }
        const brandContainer = titleRow ? titleRow.parentElement : null;
        if (brandContainer) {
          const sub = Array.from(brandContainer.children).find((el) => el.tagName === 'SPAN');
          if (sub) sub.classList.add('masar-header-subtitle');
        }
      }

      header.querySelectorAll('a[href="index.html"]').forEach((link) => {
        link.addEventListener('click', (e) => this.goHome(e));
      });
    }

    const topBar = header.firstElementChild;
    if (!topBar) return;

    const brandBlock = topBar.firstElementChild;
    if (brandBlock) brandBlock.classList.add('shrink-0');

    let userSlot = document.getElementById('masar-header-user-slot') || document.getElementById('header-user-controls');
    if (userSlot) {
      userSlot.id = 'masar-header-user-slot';
      userSlot.className = 'flex items-center gap-2 shrink-0';
    } else {
      userSlot = document.createElement('div');
      userSlot.id = 'masar-header-user-slot';
      userSlot.className = 'flex items-center gap-2 shrink-0';
      topBar.appendChild(userSlot);
    }

    let topNav = document.getElementById('masar-top-nav');
    if (!topNav) {
      topNav = document.createElement('nav');
      topNav.id = 'masar-top-nav';
      topNav.setAttribute('aria-label', 'Primary Navigation');
      topBar.insertBefore(topNav, userSlot);
    }

    let mobileDrawer = document.getElementById('masar-mobile-nav-drawer');
    if (!mobileDrawer) {
      mobileDrawer = document.createElement('div');
      mobileDrawer.id = 'masar-mobile-nav-drawer';
      header.appendChild(mobileDrawer);
    }

    this.root = topNav;
  }

  toggleTopDropdown(menuKey, event) {
    if (event) event.stopPropagation();
    const target = document.querySelector(`.masar-nav-dropdown[data-nav-menu="${menuKey}"]`);
    if (!target) return;
    const wasOpen = target.classList.contains('open');
    this.closeAllDropdowns();
    if (!wasOpen) {
      target.classList.add('open');
      const btn = target.querySelector('.masar-topnav-trigger');
      if (btn) btn.setAttribute('aria-expanded', 'true');
    }
  }

  toggleMobileNav(event) {
    if (event) event.stopPropagation();
    const drawer = document.getElementById('masar-mobile-nav-drawer');
    if (drawer) drawer.classList.toggle('open');
  }

  closeAllDropdowns() {
    document.querySelectorAll('.masar-nav-dropdown.open').forEach((el) => {
      el.classList.remove('open');
      const btn = el.querySelector('.masar-topnav-trigger');
      if (btn) btn.setAttribute('aria-expanded', 'false');
    });
    document.querySelectorAll('.masar-pu-menu-item.sub-open').forEach((el) => {
      el.classList.remove('sub-open');
    });
    const drawer = document.getElementById('masar-mobile-nav-drawer');
    if (drawer) drawer.classList.remove('open');
  }

  togglePuSubmenu(puId, event) {
    if (event) event.stopPropagation();
    const target = Array.from(document.querySelectorAll('.masar-pu-menu-item')).find(
      (el) => el.dataset.puId === String(puId)
    );
    if (!target) return;
    const wasOpen = target.classList.contains('sub-open');
    document.querySelectorAll('.masar-pu-menu-item.sub-open').forEach((el) => {
      el.classList.remove('sub-open');
    });
    if (!wasOpen) target.classList.add('sub-open');
  }

  async loadProductionUnits() {
    if (!this.userManager.isAuthenticated()) {
      this.productionUnits = [];
      return [];
    }
    try {
      let pus = [];
      try {
        pus = await ProductionUnit.listMine();
      } catch {
        pus = [];
      }
      if (pus.length === 0 && this.userManager.isServerAdmin()) {
        try {
          pus = await ProductionUnit.listAll();
        } catch {
          pus = [];
        }
      }
      this.productionUnits = pus;
      this.stateStore.productionUnits = pus;
      this.renderTopNav();
      return pus;
    } catch {
      return this.productionUnits;
    }
  }

  renderTopNav() {
    const topNav = document.getElementById('masar-top-nav');
    const mobileDrawer = document.getElementById('masar-mobile-nav-drawer');
    if (!topNav) return;

    if (!this.userManager.isAuthenticated()) {
      topNav.innerHTML = '';
      if (mobileDrawer) mobileDrawer.innerHTML = '';
      return;
    }

    const currentPath = window.location.pathname.split('/').pop() || 'index.html';
    const isLanding = currentPath === 'index.html' || currentPath === '';
    const urlParams = new URLSearchParams(window.location.search);
    const activePuId =
      urlParams.get('pu') ||
      urlParams.get('pu_id') ||
      sessionStorage.getItem('masar_active_tenant_pu_id') ||
      '';
    const pus = this.productionUnits || [];

    const puPageFiles = [
      'procurement.html', 'production.html', 'stock.html',
      'pipeline.html', 'stage.html', 'build.html', 'instructions.html',
    ];
    const isPuSectionActive = puPageFiles.includes(currentPath);

    const puOptions = [
      { label: 'Procurement', icon: '📑', page: 'procurement.html' },
      { label: 'Production Status', icon: '🏭', page: 'production.html' },
      { label: 'Stock', icon: '📦', page: 'stock.html' },
      { label: 'Units', icon: '🔗', page: 'pipeline.html' },
    ];

    const puMenuItemsHtml =
      pus.length === 0
        ? `<div class="px-3.5 py-3 text-xs text-slate-400 italic">No production units assigned</div>`
        : pus
            .map((pu) => {
              const isThisPuActive = isPuSectionActive && String(activePuId) === String(pu.id);
              const puName = this.escapeHtml(pu.name || pu.code);
              const puCode = this.escapeHtml(pu.code || '');
              const puTip = this.escapeHtml(
                pu.description ? `${pu.name} — ${pu.description}` : pu.name || pu.code
              );

              const submenuLinks = puOptions
                .map((opt) => {
                  const isOptActive =
                    isThisPuActive &&
                    (currentPath === opt.page ||
                      (opt.page === 'pipeline.html' &&
                        ['pipeline.html', 'stage.html', 'build.html', 'instructions.html'].includes(currentPath)));
                  return `
                    <a href="${opt.page}?pu=${encodeURIComponent(pu.id)}"
                       data-select-pu="${this.escapeHtml(pu.id)}"
                       data-select-pu-name="${this.escapeHtml(pu.name || pu.code || '')}"
                       class="masar-dropdown-item ${isOptActive ? 'active' : ''}">
                      <span class="flex items-center gap-2 min-w-0">
                        <span class="masar-dropdown-icon">${opt.icon}</span>
                        <span class="truncate">${opt.label}</span>
                      </span>
                    </a>`;
                })
                .join('');

              return `
                <div class="masar-pu-menu-item" data-pu-id="${this.escapeHtml(pu.id)}">
                  <button type="button"
                          data-toggle-pu-submenu="${this.escapeHtml(pu.id)}"
                          class="masar-pu-menu-trigger ${isThisPuActive ? 'active' : ''}"
                          title="${puTip}">
                    <span class="flex items-center gap-2 min-w-0">
                      <span class="text-sm shrink-0">🏭</span>
                      <span class="truncate">${puName}</span>
                      ${puCode && puCode !== puName ? `<span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200 shrink-0">${puCode}</span>` : ''}
                    </span>
                    <span class="masar-pu-chevron">▸</span>
                  </button>
                  <div class="masar-submenu-panel">
                    <div class="masar-dropdown-header flex items-center justify-between gap-2">
                      <span class="truncate">${puName}</span>
                      ${puCode ? `<span class="font-mono text-[10px] text-teal-700">${puCode}</span>` : ''}
                    </div>
                    <div class="py-1.5">${submenuLinks}</div>
                  </div>
                </div>`;
            })
            .join('');

    topNav.innerHTML = `
      <a href="index.html" data-nav-home class="masar-topnav-trigger ${isLanding ? 'active' : ''}">
        <span>Main Page</span>
      </a>
      <div class="masar-nav-dropdown" data-nav-menu="production-units">
        <button type="button"
                data-toggle-dropdown="production-units"
                class="masar-topnav-trigger ${isPuSectionActive ? 'active' : ''}"
                aria-haspopup="true"
                aria-expanded="false">
          <span>Production Units</span>
          <span class="masar-nav-caret">▾</span>
        </button>
        <div class="masar-dropdown-panel masar-pu-dropdown-panel" data-dropdown-panel="production-units">
          <div class="masar-dropdown-header">Production Units (${pus.length})</div>
          <div class="py-1.5">${puMenuItemsHtml}</div>
        </div>
      </div>`;

    topNav.querySelector('[data-nav-home]')?.addEventListener('click', (e) => this.goHome(e));
    topNav.querySelector('[data-toggle-dropdown="production-units"]')?.addEventListener('click', (e) => {
      this.toggleTopDropdown('production-units', e);
    });
    topNav.querySelectorAll('[data-toggle-pu-submenu]').forEach((btn) => {
      btn.addEventListener('click', (e) => this.togglePuSubmenu(btn.dataset.togglePuSubmenu, e));
    });
    topNav.querySelectorAll('[data-select-pu]').forEach((a) => {
      a.addEventListener('click', () => {
        this.stateStore.setActivePuId(a.dataset.selectPu);
        if (a.dataset.selectPuName) {
          sessionStorage.setItem('masar_active_pu_name', a.dataset.selectPuName);
        }
      });
    });

    if (mobileDrawer) {
      const mobilePusHtml =
        pus.length === 0
          ? `<div class="text-xs text-slate-500 italic py-1">No production units assigned</div>`
          : pus
              .map(
                (pu) => `
              <div class="py-2 border-b border-slate-800 last:border-b-0">
                <div class="text-xs font-bold text-white mb-1.5 flex items-center gap-1.5">
                  <span>🏭</span>
                  <span>${this.escapeHtml(pu.name || pu.code)}</span>
                  ${pu.code ? `<span class="text-[10px] font-mono px-1.5 py-0.2 rounded bg-slate-800 text-cyan-300">${this.escapeHtml(pu.code)}</span>` : ''}
                </div>
                <div class="flex flex-wrap gap-1.5">
                  ${puOptions
                    .map(
                      (opt) => `
                    <a href="${opt.page}?pu=${encodeURIComponent(pu.id)}"
                       data-select-pu="${this.escapeHtml(pu.id)}"
                       data-select-pu-name="${this.escapeHtml(pu.name || pu.code || '')}"
                       class="px-2.5 py-1 rounded-md text-[11px] font-semibold bg-slate-800 text-slate-200 hover:bg-indigo-600 hover:text-white">
                      ${opt.icon} ${opt.label}
                    </a>`
                    )
                    .join('')}
                </div>
              </div>`
              )
              .join('');

      mobileDrawer.innerHTML = `
        <div class="max-w-7xl mx-auto space-y-1 text-xs">
          <a href="index.html" data-nav-home class="block py-2 font-bold text-white hover:text-cyan-300 border-b border-slate-800">
            🏠 Main Page
          </a>
          <div class="pt-1">
            <div class="text-[10px] font-bold uppercase tracking-wider text-cyan-300/80 mb-1">Production Units</div>
            ${mobilePusHtml}
          </div>
        </div>`;
      mobileDrawer.querySelector('[data-nav-home]')?.addEventListener('click', (e) => this.goHome(e));
      mobileDrawer.querySelectorAll('[data-select-pu]').forEach((a) => {
        a.addEventListener('click', () => {
          this.stateStore.setActivePuId(a.dataset.selectPu);
          if (a.dataset.selectPuName) {
            sessionStorage.setItem('masar_active_pu_name', a.dataset.selectPuName);
          }
        });
      });
    }
  }

  updateHeaderUserDisplay() {
    const slot = document.getElementById('masar-header-user-slot') || document.getElementById('header-user-controls');
    if (!slot) return;

    if (!this.userManager.isAuthenticated()) {
      slot.innerHTML = '';
      return;
    }

    const user = this.userManager.getUser();
    const displayName =
      (user && (user.full_name || user.email)) ||
      localStorage.getItem('masar_user_full_name') ||
      localStorage.getItem('masar_user_email') ||
      'User';
    const email = (user && user.email) || localStorage.getItem('masar_user_email') || '';
    const initial = String(displayName).trim().charAt(0).toUpperCase() || 'U';

    slot.innerHTML = `
      <button type="button"
              data-toggle-mobile-nav
              class="masar-mobile-nav-btn"
              aria-label="Toggle Navigation Menu"
              title="Menu">☰</button>
      <div class="masar-user-menu-group">
        <div class="masar-nav-dropdown masar-user-dropdown" data-nav-menu="user">
          <button type="button"
                  id="masar-header-user-btn"
                  data-toggle-dropdown="user"
                  class="masar-topnav-trigger masar-user-trigger"
                  aria-haspopup="true"
                  aria-expanded="false"
                  title="User Menu">
            <span class="masar-user-avatar">${this.escapeHtml(initial)}</span>
            <span class="font-bold text-xs tracking-wide max-w-[140px] truncate">${this.escapeHtml(displayName)}</span>
            <span class="masar-nav-caret">▾</span>
          </button>
          <div class="masar-dropdown-panel masar-dropdown-panel-right" data-dropdown-panel="user">
            <div class="px-3.5 py-2.5 border-b border-slate-100 bg-slate-50/80 rounded-t-lg">
              <div class="text-xs font-extrabold text-slate-900 truncate">${this.escapeHtml(displayName)}</div>
              ${email ? `<div class="text-[11px] font-mono text-slate-500 truncate mt-0.5">${this.escapeHtml(email)}</div>` : ''}
            </div>
            <div class="py-1.5">
              <button type="button" data-open-profile class="masar-dropdown-item w-full text-left">
                <span class="flex items-center gap-2">
                  <span class="masar-dropdown-icon">👤</span>
                  <span>Profile</span>
                </span>
              </button>
              <button type="button" data-open-chgpass class="masar-dropdown-item w-full text-left">
                <span class="flex items-center gap-2">
                  <span class="masar-dropdown-icon">🔑</span>
                  <span>Change Password</span>
                </span>
              </button>
            </div>
          </div>
        </div>
        <span class="masar-user-sep" aria-hidden="true"></span>
        <button type="button" id="masar-header-logout-btn" data-logout class="masar-logout-btn" title="Logout">
          <span>⏻</span><span>Logout</span>
        </button>
      </div>`;

    slot.querySelector('[data-toggle-mobile-nav]')?.addEventListener('click', (e) => this.toggleMobileNav(e));
    slot.querySelector('[data-toggle-dropdown="user"]')?.addEventListener('click', (e) => this.toggleTopDropdown('user', e));
    slot.querySelector('[data-open-profile]')?.addEventListener('click', () => {
      this.closeAllDropdowns();
      this.openUserProfileModal();
    });
    slot.querySelector('[data-open-chgpass]')?.addEventListener('click', () => {
      this.closeAllDropdowns();
      this.openChangePasswordModal();
    });
    slot.querySelector('[data-logout]')?.addEventListener('click', () => this.signOut());
  }

  goHome(event) {
    sessionStorage.removeItem('masar_selected_pu');
    sessionStorage.removeItem('masar_selected_bu');
    this.closeAllDropdowns();
    const currentPath = window.location.pathname.split('/').pop() || 'index.html';
    const isLanding = currentPath === 'index.html' || currentPath === '';
    if (isLanding && typeof this.onGoHome === 'function') {
      if (event) event.preventDefault();
      this.onGoHome();
    }
  }

  async signOut() {
    await this.userManager.logout();
    window.location.href = 'index.html';
  }

  async resolvePuContext({ headerSwitcherId = 'pu-gate-select', onSelect = null } = {}) {
    const switcherEl = document.getElementById(headerSwitcherId);
    const pus = this.productionUnits.length > 0 ? this.productionUnits : await this.loadProductionUnits();

    const applySelection = (pu) => {
      if (!pu) return;
      this.stateStore.setActivePuId(pu.id);
      if (pu.name) sessionStorage.setItem('masar_active_pu_name', pu.name);
      const url = new URL(window.location.href);
      url.searchParams.set('pu', pu.id);
      window.history.replaceState({}, '', url.toString());
      if (switcherEl) switcherEl.value = pu.id;
      this.renderTopNav();
      if (typeof onSelect === 'function') onSelect(pu);
    };

    if (switcherEl) {
      switcherEl.innerHTML =
        pus.length === 0
          ? `<option value="">No Production Units</option>`
          : pus.map((p) => `<option value="${this.escapeHtml(p.id)}">${this.escapeHtml(p.code)} — ${this.escapeHtml(p.name)}</option>`).join('');
      this._switcherPus = pus;
      if (!switcherEl.dataset.boundPuSwitch) {
        switcherEl.dataset.boundPuSwitch = "1";
        switcherEl.addEventListener("change", () => {
          const pool = this._switcherPus || this.productionUnits || [];
          const chosen = pool.find((p) => String(p.id) === String(switcherEl.value)) || null;
          if (chosen) applySelection(chosen);
        });
      }
    }

    const urlParams = new URLSearchParams(window.location.search);
    const requestedPuId =
      urlParams.get('pu') ||
      urlParams.get('pu_id') ||
      sessionStorage.getItem('masar_active_tenant_pu_id');
    const selected = (requestedPuId && pus.find((p) => String(p.id) === String(requestedPuId))) || pus[0] || null;
    if (selected) applySelection(selected);
    return { pus, selected, selectPu: applySelection };
  }

  async openUserProfileModal() {
    let user = this.userManager.getUser();
    const fresh = await this.userManager.refreshUser().catch(() => null);
    if (fresh) user = fresh;
    this.updateHeaderUserDisplay();

    const fullName = (user && user.full_name) || localStorage.getItem('masar_user_full_name') || '—';
    const email = (user && user.email) || localStorage.getItem('masar_user_email') || '—';
    const isServerAdmin = this.userManager.isServerAdmin();
    const isPUAdmin = !isServerAdmin && this.userManager.isPUAdmin();
    const roleLabel = isServerAdmin
      ? 'Server Administrator'
      : isPUAdmin
        ? 'Production Unit Administrator'
        : user?.role || 'Workstation User';

    const pus = this.productionUnits.length > 0 ? this.productionUnits : await this.loadProductionUnits();
    let countText = '0 Units';
    let unitsHtml = '';

    if (isServerAdmin) {
      countText = `${pus.length} ${pus.length === 1 ? 'Production Unit' : 'Production Units'} (All)`;
      unitsHtml =
        pus.length === 0
          ? `<span class="inline-flex items-center px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-800 border border-indigo-200 font-semibold text-[11px]">All Production Units (Administrator Access)</span>`
          : `<div class="text-[11px] text-indigo-800 font-semibold mb-1.5">Full Administrator Configuration &amp; Status Access:</div>
             <div class="flex flex-wrap gap-1.5">
               ${pus.map((p) => `
                 <span class="inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-lg bg-white border border-indigo-200 text-gray-800 font-semibold text-[11px]">
                   <span>🏭</span>
                   <span>${this.escapeHtml(p.name || p.code)}</span>
                   <span class="font-mono text-[10px] text-indigo-700 bg-indigo-50 px-1.5 rounded">${this.escapeHtml(p.code)}</span>
                 </span>`).join('')}
             </div>`;
    } else {
      const roles = Array.isArray(user?.roles) ? user.roles : [];
      const puLookup = new Map(pus.map((p) => [String(p.id), p]));
      const grouped = new Map();
      roles.forEach((r) => {
        if (!r) return;
        const roleStr = typeof r === 'string' ? r : (r.role || '');
        if (!roleStr) return;
        const puId = typeof r === 'object' ? String(r.production_unit_id || '') : '';
        const puObj = puLookup.get(puId);
        const puLabel =
          (puObj && `${puObj.name} (${puObj.code})`) ||
          (typeof r === 'object' && (r.production_unit_name || r.production_unit_code)) ||
          'Assigned Facility';
        if (!grouped.has(puLabel)) grouped.set(puLabel, new Set());
        const unitLabel = roleStr.includes(':') ? roleStr.split(':').slice(1).join(':') : roleStr;
        grouped.get(puLabel).add(unitLabel);
      });
      let totalUnits = 0;
      grouped.forEach((s) => { totalUnits += s.size; });
      countText = `${totalUnits} ${totalUnits === 1 ? 'Unit' : 'Units'}`;
      unitsHtml =
        totalUnits === 0
          ? `<span class="text-gray-400 italic text-[11px]">No operational units currently assigned to your account.</span>`
          : Array.from(grouped.entries())
              .map(
                ([puLabel, unitSet]) => `
                <div class="p-2.5 rounded-lg bg-white border border-gray-200 space-y-1.5">
                  <div class="font-bold text-gray-800 text-[11px] flex items-center space-x-1.5">
                    <span>🏭</span><span>${this.escapeHtml(puLabel)}</span>
                  </div>
                  <div class="flex flex-wrap gap-1.5">
                    ${Array.from(unitSet).map((u) => `
                      <span class="px-2 py-0.5 rounded bg-indigo-50 text-indigo-800 border border-indigo-200 font-mono text-[10px] font-bold">
                        📍 ${this.escapeHtml(u)}
                      </span>`).join('')}
                  </div>
                </div>`
              )
              .join('');
    }

    const initial = String(fullName || email || 'U').trim().charAt(0).toUpperCase() || 'U';
    this.profileModal.open(
      'User Profile',
      `
        <div class="space-y-4 text-xs">
          <div class="flex items-center space-x-3 pb-3 border-b border-gray-100">
            <div class="w-11 h-11 rounded-full bg-gradient-to-br from-teal-400 to-indigo-500 text-white font-black text-base flex items-center justify-center shadow">
              ${this.escapeHtml(initial)}
            </div>
            <div>
              <div class="text-sm font-extrabold text-gray-900">${this.escapeHtml(fullName)}</div>
              <span class="inline-block mt-0.5 px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-indigo-50 text-indigo-700 border border-indigo-200">
                ${this.escapeHtml(roleLabel)}
              </span>
            </div>
          </div>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div class="p-3 rounded-xl bg-slate-50 border border-slate-200">
              <span class="text-[10px] font-bold uppercase tracking-wider text-gray-400 block">User Name</span>
              <div class="text-sm font-extrabold text-gray-900 mt-0.5 break-words">${this.escapeHtml(fullName)}</div>
            </div>
            <div class="p-3 rounded-xl bg-slate-50 border border-slate-200">
              <span class="text-[10px] font-bold uppercase tracking-wider text-gray-400 block">Mail ID</span>
              <div class="text-xs font-mono font-bold text-indigo-800 mt-1 break-all">${this.escapeHtml(email)}</div>
            </div>
          </div>
          <div class="p-3.5 rounded-xl bg-slate-50 border border-slate-200 space-y-2">
            <div class="flex items-center justify-between">
              <span class="text-[10px] font-bold uppercase tracking-wider text-gray-500">Allowed Units</span>
              <span class="text-[10px] font-mono font-bold text-indigo-700 bg-indigo-50 border border-indigo-200 px-2 py-0.5 rounded-full">${this.escapeHtml(countText)}</span>
            </div>
            <div class="max-h-44 overflow-y-auto space-y-2 pt-1">${unitsHtml}</div>
          </div>
          <div class="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-profile-chgpass class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm transition-colors">
              🔑 Change Password
            </button>
            <div class="flex items-center space-x-2">
              <button type="button" data-profile-logout class="px-3.5 py-2 bg-rose-50 hover:bg-rose-600 text-rose-700 hover:text-white border border-rose-200 rounded-lg text-xs font-bold transition-colors">
                Logout
              </button>
              <button type="button" data-profile-close class="px-3.5 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-600 hover:bg-gray-50">
                Close
              </button>
            </div>
          </div>
        </div>`,
      { subtitle: roleLabel }
    );

    const body = this.profileModal.body;
    body?.querySelector('[data-profile-chgpass]')?.addEventListener('click', () => {
      this.profileModal.close();
      this.openChangePasswordModal();
    });
    body?.querySelector('[data-profile-logout]')?.addEventListener('click', () => this.signOut());
    body?.querySelector('[data-profile-close]')?.addEventListener('click', () => this.profileModal.close());
  }

  openChangePasswordModal() {
    this.passwordModal.open(
      '🔑 Change Password',
      `
        <p class="text-xs text-gray-500 mb-4">
          Update your account password. Other active sessions will be signed out automatically.
        </p>
        <div id="chgpass-error" class="hidden mb-3 p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 text-xs font-semibold"></div>
        <div id="chgpass-success" class="hidden mb-3 p-2.5 bg-emerald-50 border border-emerald-200 rounded-lg text-emerald-700 text-xs font-semibold"></div>
        <form id="chgpass-form" class="space-y-3.5">
          <div>
            <label class="block text-xs font-bold text-gray-700 mb-1" for="chgpass-current">Current Password *</label>
            <input type="password" id="chgpass-current" required autocomplete="current-password"
                   placeholder="Enter current password"
                   class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500">
          </div>
          <div>
            <label class="block text-xs font-bold text-gray-700 mb-1" for="chgpass-new">New Password * <span class="text-[10px] font-normal text-gray-400">(min 8 chars)</span></label>
            <input type="password" id="chgpass-new" required minlength="8" autocomplete="new-password"
                   placeholder="Enter new password"
                   class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500">
          </div>
          <div>
            <label class="block text-xs font-bold text-gray-700 mb-1" for="chgpass-confirm">Confirm New Password *</label>
            <input type="password" id="chgpass-confirm" required minlength="8" autocomplete="new-password"
                   placeholder="Re-enter new password"
                   class="w-full px-3 py-2 text-xs border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500">
          </div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-modal-cancel class="px-4 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-600 hover:bg-gray-50">Cancel</button>
            <button type="submit" id="chgpass-submit-btn" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm">
              Update Password
            </button>
          </div>
        </form>`
    );

    const form = document.getElementById('chgpass-form');
    const curInp = document.getElementById('chgpass-current');
    if (curInp) setTimeout(() => curInp.focus(), 50);
    this.passwordModal.body?.querySelector('[data-modal-cancel]')?.addEventListener('click', () => this.passwordModal.close());

    form?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const curPass = document.getElementById('chgpass-current')?.value || '';
      const newPass = document.getElementById('chgpass-new')?.value || '';
      const confirmPass = document.getElementById('chgpass-confirm')?.value || '';
      const errEl = document.getElementById('chgpass-error');
      const okEl = document.getElementById('chgpass-success');
      const btn = document.getElementById('chgpass-submit-btn');

      errEl.classList.add('hidden');
      okEl.classList.add('hidden');

      if (newPass.trim().length < 8) {
        errEl.textContent = 'New password must be at least 8 characters long.';
        errEl.classList.remove('hidden');
        return;
      }
      if (newPass !== confirmPass) {
        errEl.textContent = 'New password and confirmation do not match.';
        errEl.classList.remove('hidden');
        return;
      }

      btn.disabled = true;
      btn.textContent = 'Updating...';
      try {
        const res = await this.userManager.changePassword(curPass, newPass, confirmPass);
        const msg = res.message || 'Password updated successfully.';
        okEl.textContent = msg;
        okEl.classList.remove('hidden');
        toast.show(msg, 'success');
        setTimeout(() => this.passwordModal.close(), 900);
      } catch (err) {
        errEl.textContent = err.message || 'Failed to change password.';
        errEl.classList.remove('hidden');
      } finally {
        btn.disabled = false;
        btn.textContent = 'Update Password';
      }
    });
  }

  /* ================================================================== */
  /* Visual Polish Engine: Header Dividers, Grid Separators, Shading    */
  /* ================================================================== */
  isCardGrid(grid) {
    if (!grid || !grid.classList || !grid.classList.contains('grid')) return false;
    if (grid.closest('form') || grid.closest('[id^="modal-"]') || grid.closest('#section-login')) return false;
    if (grid.classList.contains('masar-card-grid')) return true;

    const parentGrid = grid.parentElement ? grid.parentElement.closest('.grid') : null;
    if (parentGrid && this.isCardGrid(parentGrid)) return false;

    const children = Array.from(grid.children).filter(
      (el) =>
        el.nodeType === 1 &&
        !el.classList.contains('masar-grid-dividers') &&
        !el.classList.contains('hidden') &&
        el.style.display !== 'none' &&
        !el.classList.contains('col-span-full')
    );
    if (children.length < 2) return false;
    const cardLikeCount = children.filter((el) => {
      if (['BUTTON', 'LABEL', 'INPUT', 'SELECT'].includes(el.tagName)) return false;
      const cls = el.className || '';
      return /rounded-(lg|xl|2xl)/.test(cls) && /\b(bg-white|bg-gradient-|bg-slate-800|border)\b/.test(cls);
    }).length;
    return cardLikeCount >= 2;
  }

  applyHeaderCardDividers(mainEl) {
    if (!mainEl) return;
    mainEl.querySelectorAll('.masar-page-banner, .masar-page-banner-dark').forEach((banner) => {
      if (banner.closest('[id^="modal-"]') || banner.closest('#section-login')) return;
      const cs = window.getComputedStyle(banner);
      const isVisible = cs.display !== 'none' && cs.visibility !== 'hidden' && banner.offsetParent !== null;
      const next = banner.nextElementSibling;
      const hasDivider = Boolean(next && next.classList.contains('masar-header-divider'));
      if (isVisible) {
        banner.classList.add('masar-has-divider');
        if (!hasDivider) {
          const hr = document.createElement('hr');
          hr.className = 'masar-header-divider';
          hr.setAttribute('aria-hidden', 'true');
          banner.insertAdjacentElement('afterend', hr);
        }
      } else {
        banner.classList.remove('masar-has-divider');
        if (hasDivider) next.remove();
      }
    });
    mainEl.querySelectorAll('hr.masar-header-divider').forEach((hr) => {
      const prev = hr.previousElementSibling;
      if (!prev || (!prev.classList.contains('masar-page-banner') && !prev.classList.contains('masar-page-banner-dark'))) {
        hr.remove();
      }
    });
  }

  renderCardGridDividers(grid, visibleCards, colCount) {
    if (!grid) return;
    let overlay = Array.from(grid.children).find((el) => el.classList?.contains('masar-grid-dividers'));
    if (!visibleCards || visibleCards.length < 2) {
      if (overlay) overlay.remove();
      grid.classList.remove('masar-separated-grid', 'masar-kpi-strip');
      return;
    }
    grid.classList.add('masar-separated-grid');
    grid.classList.toggle('masar-kpi-strip', colCount >= 5);
    if (!overlay) {
      overlay = document.createElement('div');
      overlay.className = 'masar-grid-dividers';
      overlay.setAttribute('aria-hidden', 'true');
      grid.appendChild(overlay);
    }

    const sorted = [...visibleCards].sort((a, b) => a.offsetTop - b.offsetTop || a.offsetLeft - b.offsetLeft);
    const rows = [];
    sorted.forEach((card) => {
      const top = card.offsetTop;
      let targetRow = rows.find((r) => Math.abs(r.top - top) <= 12);
      if (!targetRow) {
        targetRow = { top, cards: [] };
        rows.push(targetRow);
      }
      targetRow.cards.push(card);
    });

    rows.forEach((r) => {
      r.cards.sort((a, b) => a.offsetLeft - b.offsetLeft);
      r.rowTop = Math.min(...r.cards.map((c) => c.offsetTop));
      r.rowBottom = Math.max(...r.cards.map((c) => c.offsetTop + c.offsetHeight));
    });

    const lines = [];
    rows.forEach((r) => {
      const inset = Math.min(10, Math.max(4, Math.floor((r.rowBottom - r.rowTop) * 0.08)));
      const lineTop = r.rowTop + inset;
      const lineHeight = Math.max(0, r.rowBottom - r.rowTop - inset * 2);
      if (lineHeight <= 4) return;
      for (let i = 0; i < r.cards.length - 1; i++) {
        const leftEdge = r.cards[i].offsetLeft + r.cards[i].offsetWidth;
        const rightEdge = r.cards[i + 1].offsetLeft;
        if (rightEdge > leftEdge + 2) {
          lines.push(`<span class="masar-card-sep-v" style="left:${((leftEdge + rightEdge) / 2).toFixed(1)}px;top:${lineTop.toFixed(1)}px;height:${lineHeight.toFixed(1)}px;"></span>`);
        }
      }
    });
    for (let rIdx = 0; rIdx < rows.length - 1; rIdx++) {
      if (rows[rIdx + 1].rowTop > rows[rIdx].rowBottom + 2) {
        const midY = (rows[rIdx].rowBottom + rows[rIdx + 1].rowTop) / 2;
        lines.push(`<span class="masar-card-sep-h" style="top:${midY.toFixed(1)}px;"></span>`);
      }
    }
    const nextHtml = lines.join('');
    if (overlay.innerHTML !== nextHtml) overlay.innerHTML = nextHtml;
  }

  applyEvenColumnCardShading() {
    const mainEl = document.querySelector('main');
    if (!mainEl) return;
    if (this._evenColObserver) this._evenColObserver.disconnect();
    const ALL_CARD_TONES = ['masar-card-c1', 'masar-card-c2', 'masar-card-c1-dark', 'masar-card-c2-dark'];
    try {
      this.applyHeaderCardDividers(mainEl);
      mainEl.querySelectorAll('.grid').forEach((grid) => {
        const allChildren = Array.from(grid.children).filter(
          (el) => el.nodeType === 1 && !el.classList.contains('masar-grid-dividers')
        );
        const setCardTone = (el, targetClass) => {
          ALL_CARD_TONES.forEach((cls) => el.classList.toggle(cls, cls === targetClass));
        };
        if (!this.isCardGrid(grid)) {
          allChildren.forEach((el) => setCardTone(el, null));
          this.renderCardGridDividers(grid, [], 1);
          return;
        }
        const style = window.getComputedStyle(grid);
        const colsStr = (style.gridTemplateColumns || '').trim();
        const colCount = !colsStr || colsStr === 'none' ? 1 : Math.max(1, colsStr.split(/\s+/).filter(Boolean).length);
        const visibleSet = new Set();
        const visibleCards = [];
        allChildren.forEach((el) => {
          if (el.classList.contains('hidden') || el.style.display === 'none' || el.classList.contains('col-span-full')) return;
          const cs = window.getComputedStyle(el);
          if (cs.display !== 'none' && cs.visibility !== 'hidden') {
            visibleSet.add(el);
            visibleCards.push(el);
          }
        });
        allChildren.forEach((el) => {
          if (!visibleSet.has(el)) setCardTone(el, null);
        });
        visibleCards.forEach((card, idx) => {
          const row = Math.floor(idx / colCount);
          const col = idx % colCount;
          const isC2 = (row + col) % 2 === 1;
          const cls = card.className || '';
          const isDark = /\bbg-slate-(800|900)/.test(cls) || /\bbg-gray-(800|900)/.test(cls);
          setCardTone(card, isDark ? (isC2 ? 'masar-card-c2-dark' : 'masar-card-c1-dark') : (isC2 ? 'masar-card-c2' : 'masar-card-c1'));
        });
        this.renderCardGridDividers(grid, visibleCards, colCount);
      });
    } finally {
      if (this._evenColObserver && mainEl) {
        this._evenColObserver.observe(mainEl, {
          childList: true,
          subtree: true,
          attributes: true,
          attributeFilter: ['class', 'style'],
        });
      }
    }
  }

  scheduleEvenColumnShading() {
    if (this._evenColTimer) clearTimeout(this._evenColTimer);
    this._evenColTimer = setTimeout(() => this.applyEvenColumnCardShading(), 30);
  }

  initEvenColumnObserver() {
    if (this._evenColObserverInitialized) {
      this.scheduleEvenColumnShading();
      return;
    }
    this._evenColObserverInitialized = true;
    const mainEl = document.querySelector('main');
    if (mainEl && typeof MutationObserver !== 'undefined') {
      this._evenColObserver = new MutationObserver(() => this.scheduleEvenColumnShading());
      this._evenColObserver.observe(mainEl, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ['class', 'style'],
      });
    }
    if (mainEl && typeof ResizeObserver !== 'undefined') {
      this._layoutResizeObserver = new ResizeObserver(() => this.scheduleEvenColumnShading());
      this._layoutResizeObserver.observe(mainEl);
    }
    window.addEventListener('resize', () => this.scheduleEvenColumnShading());
    this.scheduleEvenColumnShading();
  }

  render() {}
}
