/**
 * Masar Universal Layout Engine
 * Manages the Inexto-style Top Navigation Menu (including Production Units Mega-Menu),
 * User Profile / Password / Logout Header Bar, Page Header Dividers, Card Grid Separators,
 * Checkerboard Card Shading, and Production-Unit-Scoped Status Contexts.
 */

const MasarLayout = {
  productionUnits: [],
  _globalListenersBound: false,

  async init() {
    const token = typeof AuthState !== 'undefined' ? AuthState.getToken() : localStorage.getItem('masar_token');
    const currentPath = window.location.pathname.split('/').pop() || 'index.html';
    const isLanding = currentPath === 'index.html' || currentPath === '';

    if (!token && isLanding) {
      return;
    }

    this.enhanceSiteHeader();
    this.injectUserProfileModal();
    this.injectChangePasswordModal();
    this.renderTopNav();
    this.updateHeaderUserDisplay();
    this.initEvenColumnObserver();
    await this.loadProductionUnits();
    this.renderTopNav();
    this.updateHeaderUserDisplay();
  },

  _bindGlobalNavListeners() {
    if (this._globalListenersBound) return;
    this._globalListenersBound = true;

    document.addEventListener('click', (e) => {
      if (!e.target.closest('.masar-nav-dropdown') && !e.target.closest('.masar-mobile-nav-btn') && !e.target.closest('#masar-mobile-nav-drawer')) {
        this.closeAllDropdowns();
      }
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        this.closeAllDropdowns();
        this.closeUserProfileModal();
        this.closeChangePasswordModal();
      }
    });
  },

  enhanceSiteHeader() {
    const header = document.querySelector('body > header');
    if (!header) return;

    this._bindGlobalNavListeners();

    if (header.dataset.masarHeaderEnhanced !== 'true') {
      header.dataset.masarHeaderEnhanced = 'true';

      // Upgrade logo link & brand typography consistently across all pages
      const logoLink = header.querySelector('a[href="index.html"] img')?.closest('a');
      if (logoLink) {
        logoLink.classList.add('masar-header-logo-link');
      }

      const brandLink = Array.from(header.querySelectorAll('a[href="index.html"]'))
        .find(a => !a.querySelector('img') && (a.textContent || '').trim().toUpperCase().startsWith('MASAR'));
      if (brandLink) {
        brandLink.classList.add('masar-header-brand-title');
        const titleRow = brandLink.parentElement;
        if (titleRow && !titleRow.querySelector('.masar-header-arabic-pill')) {
          const pill = document.createElement('span');
          pill.className = 'masar-header-arabic-pill px-2 py-0.5 rounded-md text-[11px] font-bold bg-teal-400/20 text-teal-200 border border-teal-400/35';
          pill.textContent = 'مسار';
          brandLink.insertAdjacentElement('afterend', pill);
        }
        // Hide noisy industrial flow badge inside brand row so top nav stays clean & spacious
        if (titleRow) {
          Array.from(titleRow.querySelectorAll('span')).forEach(sp => {
            if (!sp.classList.contains('masar-header-arabic-pill')) {
              sp.classList.add('hidden');
            }
          });
        }
        const brandContainer = titleRow ? titleRow.parentElement : null;
        if (brandContainer) {
          const sub = Array.from(brandContainer.children).find(el => el.tagName === 'SPAN');
          if (sub) sub.classList.add('masar-header-subtitle');
        }
      }

      // Clicking MASAR logo/brand resets Team Management drill-down and jumps to Production Units home
      header.querySelectorAll('a[href="index.html"]').forEach(link => {
        link.addEventListener('click', (e) => this.goHome(e));
      });
    }

    const topBar = header.firstElementChild;
    if (!topBar) return;

    // Ensure topBar has: [Brand] [Top Navigation Menu] [Right Controls (Mobile Toggle + User Menu & Logout)]
    const brandBlock = topBar.firstElementChild;
    if (brandBlock) {
      brandBlock.classList.add('shrink-0');
    }

    let userSlot = document.getElementById('masar-header-user-slot');
    if (!userSlot) {
      const existingRight = topBar.children.length >= 2 ? topBar.children[topBar.children.length - 1] : null;
      if (existingRight && existingRight !== brandBlock && existingRight.id !== 'masar-top-nav') {
        userSlot = existingRight;
        userSlot.id = 'masar-header-user-slot';
        userSlot.className = 'flex items-center gap-2 shrink-0';
      } else {
        userSlot = document.createElement('div');
        userSlot.id = 'masar-header-user-slot';
        userSlot.className = 'flex items-center gap-2 shrink-0';
        topBar.appendChild(userSlot);
      }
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

    this.renderTopNav();
    this.updateHeaderUserDisplay();
  },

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
  },

  toggleMobileNav(event) {
    if (event) event.stopPropagation();
    const drawer = document.getElementById('masar-mobile-nav-drawer');
    if (drawer) drawer.classList.toggle('open');
  },

  closeAllDropdowns() {
    document.querySelectorAll('.masar-nav-dropdown.open').forEach(el => {
      el.classList.remove('open');
      const btn = el.querySelector('.masar-topnav-trigger');
      if (btn) btn.setAttribute('aria-expanded', 'false');
    });
    document.querySelectorAll('.masar-pu-menu-item.sub-open').forEach(el => {
      el.classList.remove('sub-open');
    });
    const drawer = document.getElementById('masar-mobile-nav-drawer');
    if (drawer) drawer.classList.remove('open');
  },

  togglePuSubmenu(puId, event) {
    if (event) event.stopPropagation();
    const target = document.querySelector(`.masar-pu-menu-item[data-pu-id="${puId}"]`);
    if (!target) return;
    const wasOpen = target.classList.contains('sub-open');
    document.querySelectorAll('.masar-pu-menu-item.sub-open').forEach(el => {
      el.classList.remove('sub-open');
    });
    if (!wasOpen) {
      target.classList.add('sub-open');
    }
  },

  renderTopNav() {
    const topNav = document.getElementById('masar-top-nav');
    const mobileDrawer = document.getElementById('masar-mobile-nav-drawer');
    if (!topNav) return;

    const token = typeof AuthState !== 'undefined' ? AuthState.getToken() : localStorage.getItem('masar_token');
    if (!token) {
      topNav.innerHTML = '';
      if (mobileDrawer) mobileDrawer.innerHTML = '';
      return;
    }

    const currentPath = window.location.pathname.split('/').pop() || 'index.html';
    const isLanding = currentPath === 'index.html' || currentPath === '';
    const urlParams = new URLSearchParams(window.location.search);
    const activePuId = urlParams.get('pu') || urlParams.get('pu_id') || sessionStorage.getItem('masar_active_tenant_pu_id') || '';
    const pus = this.productionUnits || [];

    const puPageFiles = ['procurement.html', 'production.html', 'stock.html', 'pipeline.html', 'stage.html', 'build.html', 'assembly.html'];
    const isPuSectionActive = puPageFiles.includes(currentPath);

    const puOptions = [
      { label: 'Procurement', icon: '📑', page: 'procurement.html' },
      { label: 'Production Status', icon: '🏭', page: 'production.html' },
      { label: 'Stock', icon: '📦', page: 'stock.html' },
      { label: 'Units', icon: '🔗', page: 'pipeline.html' }
    ];

    const puMenuItemsHtml = pus.length === 0
      ? `<div class="px-3.5 py-3 text-xs text-slate-400 italic">Loading production units...</div>`
      : pus.map(pu => {
          const isThisPuActive = isPuSectionActive && String(activePuId) === String(pu.id);
          const puName = this._escapeHtml(pu.name || pu.code);
          const puCode = this._escapeHtml(pu.code || '');
          const puTip = this._escapeHtml(pu.description ? `${pu.name} — ${pu.description}` : (pu.name || pu.code));
          const onSelectPu = `sessionStorage.setItem('masar_active_tenant_pu_id', '${this._escapeHtml(pu.id)}'); sessionStorage.setItem('masar_active_pu_name', '${this._escapeHtml(pu.name || pu.code || '')}')`;

          const submenuLinks = puOptions.map(opt => {
            const isOptActive = isThisPuActive && (
              currentPath === opt.page ||
              (opt.page === 'pipeline.html' && ['pipeline.html', 'stage.html', 'build.html', 'assembly.html'].includes(currentPath))
            );
            return `
              <a href="${opt.page}?pu=${encodeURIComponent(pu.id)}"
                 onclick="${onSelectPu}"
                 class="masar-dropdown-item ${isOptActive ? 'active' : ''}">
                <span class="flex items-center gap-2 min-w-0">
                  <span class="masar-dropdown-icon">${opt.icon}</span>
                  <span class="truncate">${opt.label}</span>
                </span>
              </a>
            `;
          }).join('');

          return `
            <div class="masar-pu-menu-item" data-pu-id="${this._escapeHtml(pu.id)}">
              <button type="button"
                      onclick="MasarLayout.togglePuSubmenu('${this._escapeHtml(pu.id)}', event)"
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
                <div class="py-1.5">
                  ${submenuLinks}
                </div>
              </div>
            </div>
          `;
        }).join('');

    topNav.innerHTML = `
      <a href="index.html"
         onclick="MasarLayout.goHome(event)"
         class="masar-topnav-trigger ${isLanding ? 'active' : ''}">
        <span>Main Page</span>
      </a>
      <div class="masar-nav-dropdown" data-nav-menu="production-units">
        <button type="button"
                class="masar-topnav-trigger ${isPuSectionActive ? 'active' : ''}"
                aria-haspopup="true"
                aria-expanded="false"
                onclick="MasarLayout.toggleTopDropdown('production-units', event)">
          <span>Production Units</span>
          <span class="masar-nav-caret">▾</span>
        </button>
        <div class="masar-dropdown-panel masar-pu-dropdown-panel" data-dropdown-panel="production-units">
          <div class="masar-dropdown-header">Production Units (${pus.length})</div>
          <div class="py-1.5">
            ${puMenuItemsHtml}
          </div>
        </div>
      </div>
    `;

    // Populate responsive mobile drawer mirroring Main Page + Production Units (with 4 options each)
    if (mobileDrawer) {
      const mobilePusHtml = pus.length === 0
        ? `<div class="text-xs text-slate-500 italic py-1">Loading production units...</div>`
        : pus.map(pu => {
            const onSelectPu = `sessionStorage.setItem('masar_active_tenant_pu_id', '${this._escapeHtml(pu.id)}'); sessionStorage.setItem('masar_active_pu_name', '${this._escapeHtml(pu.name || pu.code || '')}')`;
            return `
              <div class="py-2 border-b border-slate-800 last:border-b-0">
                <div class="text-xs font-bold text-white mb-1.5 flex items-center gap-1.5">
                  <span>🏭</span>
                  <span>${this._escapeHtml(pu.name || pu.code)}</span>
                  ${pu.code ? `<span class="text-[10px] font-mono px-1.5 py-0.2 rounded bg-slate-800 text-cyan-300">${this._escapeHtml(pu.code)}</span>` : ''}
                </div>
                <div class="flex flex-wrap gap-1.5">
                  ${puOptions.map(opt => `
                    <a href="${opt.page}?pu=${encodeURIComponent(pu.id)}"
                       onclick="${onSelectPu}"
                       class="px-2.5 py-1 rounded-md text-[11px] font-semibold bg-slate-800 text-slate-200 hover:bg-indigo-600 hover:text-white">
                      ${opt.icon} ${opt.label}
                    </a>
                  `).join('')}
                </div>
              </div>
            `;
          }).join('');

      mobileDrawer.innerHTML = `
        <div class="max-w-7xl mx-auto space-y-1 text-xs">
          <a href="index.html" onclick="MasarLayout.goHome(event)" class="block py-2 font-bold text-white hover:text-cyan-300 border-b border-slate-800">
            🏠 Main Page
          </a>
          <div class="pt-1">
            <div class="text-[10px] font-bold uppercase tracking-wider text-cyan-300/80 mb-1">Production Units</div>
            ${mobilePusHtml}
          </div>
        </div>
      `;
    }
  },

  updateHeaderUserDisplay() {
    const slot = document.getElementById('masar-header-user-slot');
    if (!slot) return;

    const token = typeof AuthState !== 'undefined' ? AuthState.getToken() : localStorage.getItem('masar_token');
    if (!token) {
      slot.innerHTML = '';
      return;
    }

    const user = typeof AuthState !== 'undefined' ? AuthState.getUser() : null;
    const displayName = (user && (user.full_name || user.email))
      || localStorage.getItem('masar_user_full_name')
      || localStorage.getItem('masar_user_email')
      || 'User';
    const email = (user && user.email) || localStorage.getItem('masar_user_email') || '';
    const initial = String(displayName).trim().charAt(0).toUpperCase() || 'U';

    slot.innerHTML = `
      <button type="button"
              class="masar-mobile-nav-btn"
              onclick="MasarLayout.toggleMobileNav(event)"
              aria-label="Toggle Navigation Menu"
              title="Menu">
        ☰
      </button>

      <div class="masar-user-menu-group">
        <div class="masar-nav-dropdown masar-user-dropdown" data-nav-menu="user">
          <button type="button"
                  id="masar-header-user-btn"
                  onclick="MasarLayout.toggleTopDropdown('user', event)"
                  class="masar-topnav-trigger masar-user-trigger"
                  aria-haspopup="true"
                  aria-expanded="false"
                  title="User Menu">
            <span class="masar-user-avatar">${this._escapeHtml(initial)}</span>
            <span class="font-bold text-xs tracking-wide max-w-[140px] truncate">${this._escapeHtml(displayName)}</span>
            <span class="masar-nav-caret">▾</span>
          </button>

          <div class="masar-dropdown-panel masar-dropdown-panel-right" data-dropdown-panel="user">
            <div class="px-3.5 py-2.5 border-b border-slate-100 bg-slate-50/80 rounded-t-lg">
              <div class="text-xs font-extrabold text-slate-900 truncate">${this._escapeHtml(displayName)}</div>
              ${email ? `<div class="text-[11px] font-mono text-slate-500 truncate mt-0.5">${this._escapeHtml(email)}</div>` : ''}
            </div>
            <div class="py-1.5">
              <button type="button"
                      onclick="MasarLayout.closeAllDropdowns(); MasarLayout.openUserProfileModal();"
                      class="masar-dropdown-item w-full text-left">
                <span class="flex items-center gap-2">
                  <span class="masar-dropdown-icon">👤</span>
                  <span>Profile</span>
                </span>
              </button>
              <button type="button"
                      onclick="MasarLayout.closeAllDropdowns(); MasarLayout.openChangePasswordModal();"
                      class="masar-dropdown-item w-full text-left">
                <span class="flex items-center gap-2">
                  <span class="masar-dropdown-icon">🔑</span>
                  <span>Change Password</span>
                </span>
              </button>
            </div>
          </div>
        </div>

        <span class="masar-user-sep" aria-hidden="true"></span>

        <button type="button"
                id="masar-header-logout-btn"
                onclick="MasarLayout.signOut()"
                class="masar-logout-btn"
                title="Logout">
          <span>⏻</span>
          <span>Logout</span>
        </button>
      </div>
    `;
  },

  goHome(event) {
    sessionStorage.removeItem('masar_selected_pu');
    sessionStorage.removeItem('masar_selected_bu');
    this.closeAllDropdowns();
    const currentPath = window.location.pathname.split('/').pop() || 'index.html';
    const isLanding = currentPath === 'index.html' || currentPath === '';
    if (isLanding && typeof AdminPortal !== 'undefined' && typeof AdminPortal.loadProductionUnits === 'function') {
      const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
      const isPUAdmin = typeof AdminPortal.isPUAdmin === 'function' && AdminPortal.isPUAdmin();
      if (isServerAdmin || isPUAdmin) {
        if (event) event.preventDefault();
        AdminPortal.loadProductionUnits();
      }
    }
  },

  signOut() {
    if (typeof AuthAPI !== 'undefined' && AuthAPI.logout) {
      AuthAPI.logout().catch(() => {});
    }
    if (typeof AuthState !== 'undefined' && AuthState.clearSession) {
      AuthState.clearSession();
    } else {
      localStorage.removeItem('masar_token');
      localStorage.removeItem('masar_user');
    }
    localStorage.removeItem('masar_user_email');
    localStorage.removeItem('masar_user_full_name');
    localStorage.removeItem('masar_user_roles');
    localStorage.removeItem('masar_user_is_server_admin');
    localStorage.removeItem('masar_is_server_admin');
    sessionStorage.removeItem('masar_selected_pu');
    sessionStorage.removeItem('masar_selected_bu');
    sessionStorage.removeItem('masar_active_tenant_pu_id');
    sessionStorage.removeItem('masar_active_pu_name');
    window.location.href = 'index.html';
  },

  _evenColObserverInitialized: false,
  _evenColObserver: null,
  _layoutResizeObserver: null,
  _evenColTimer: null,

  isCardGrid(grid) {
    if (!grid || !grid.classList || !grid.classList.contains('grid')) return false;
    if (grid.closest('form') || grid.closest('[id^="modal-"]') || grid.closest('#section-login')) {
      return false;
    }
    if (grid.classList.contains('masar-card-grid')) return true;

    const parentGrid = grid.parentElement ? grid.parentElement.closest('.grid') : null;
    if (parentGrid && this.isCardGrid(parentGrid)) return false;

    const children = Array.from(grid.children).filter(el => {
      if (el.nodeType !== 1) return false;
      if (el.classList.contains('masar-grid-dividers')) return false;
      if (el.classList.contains('hidden') || el.style.display === 'none' || el.classList.contains('col-span-full')) return false;
      return true;
    });
    if (children.length < 2) return false;

    const cardLikeCount = children.filter(el => {
      const tag = el.tagName;
      if (tag === 'BUTTON' || tag === 'LABEL' || tag === 'INPUT' || tag === 'SELECT') return false;
      const cls = el.className || '';
      const hasRounded = /rounded-(lg|xl|2xl)/.test(cls);
      const hasSurface = /\b(bg-white|bg-gradient-|bg-slate-800|border)\b/.test(cls);
      return hasRounded && hasSurface;
    }).length;

    return cardLikeCount >= 2;
  },

  applyHeaderCardDividers(mainEl) {
    if (!mainEl) return;
    const banners = mainEl.querySelectorAll('.masar-page-banner, .masar-page-banner-dark');
    banners.forEach(banner => {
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

    mainEl.querySelectorAll('hr.masar-header-divider').forEach(hr => {
      const prev = hr.previousElementSibling;
      if (!prev || (!prev.classList.contains('masar-page-banner') && !prev.classList.contains('masar-page-banner-dark'))) {
        hr.remove();
      }
    });
  },

  renderCardGridDividers(grid, visibleCards, colCount) {
    if (!grid) return;
    let overlay = Array.from(grid.children).find(el => el.classList && el.classList.contains('masar-grid-dividers'));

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

    // Group visible cards into visual rows by offsetTop (within 12px tolerance)
    const sorted = [...visibleCards].sort((a, b) => (a.offsetTop - b.offsetTop) || (a.offsetLeft - b.offsetLeft));
    const rows = [];
    sorted.forEach(card => {
      const top = card.offsetTop;
      let targetRow = rows.find(r => Math.abs(r.top - top) <= 12);
      if (!targetRow) {
        targetRow = { top, cards: [] };
        rows.push(targetRow);
      }
      targetRow.cards.push(card);
    });

    rows.forEach(r => {
      r.cards.sort((a, b) => a.offsetLeft - b.offsetLeft);
      r.rowTop = Math.min(...r.cards.map(c => c.offsetTop));
      r.rowBottom = Math.max(...r.cards.map(c => c.offsetTop + c.offsetHeight));
    });

    const lines = [];

    // Vertical lines centered in each column gutter per row
    rows.forEach(r => {
      const inset = Math.min(10, Math.max(4, Math.floor((r.rowBottom - r.rowTop) * 0.08)));
      const lineTop = r.rowTop + inset;
      const lineHeight = Math.max(0, (r.rowBottom - r.rowTop) - inset * 2);
      if (lineHeight <= 4) return;

      for (let i = 0; i < r.cards.length - 1; i++) {
        const leftCard = r.cards[i];
        const rightCard = r.cards[i + 1];
        const leftEdge = leftCard.offsetLeft + leftCard.offsetWidth;
        const rightEdge = rightCard.offsetLeft;
        if (rightEdge > leftEdge + 2) {
          const midX = (leftEdge + rightEdge) / 2;
          lines.push(
            `<span class="masar-card-sep-v" style="left:${midX.toFixed(1)}px;top:${lineTop.toFixed(1)}px;height:${lineHeight.toFixed(1)}px;"></span>`
          );
        }
      }
    });

    // Horizontal lines centered in each row gutter between consecutive rows
    for (let rIdx = 0; rIdx < rows.length - 1; rIdx++) {
      const curRow = rows[rIdx];
      const nextRow = rows[rIdx + 1];
      if (nextRow.rowTop > curRow.rowBottom + 2) {
        const midY = (curRow.rowBottom + nextRow.rowTop) / 2;
        lines.push(
          `<span class="masar-card-sep-h" style="top:${midY.toFixed(1)}px;"></span>`
        );
      }
    }

    const nextHtml = lines.join('');
    if (overlay.innerHTML !== nextHtml) {
      overlay.innerHTML = nextHtml;
    }
  },

  applyCardStackDividers(mainEl) {
    if (!mainEl) return;
    const isCardBlock = (el) => {
      if (!el || el.nodeType !== 1) return false;
      if (el.tagName === 'HR' || el.classList.contains('masar-header-divider') || el.classList.contains('masar-section-divider')) return false;
      if (el.classList.contains('masar-page-banner') || el.classList.contains('masar-page-banner-dark')) return false;
      if (el.classList.contains('hidden') || el.style.display === 'none') return false;
      const cs = window.getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || el.offsetParent === null) return false;
      if (el.classList.contains('masar-separated-grid')) return true;
      const cls = el.className || '';
      return /rounded-(lg|xl|2xl)/.test(cls) && /\b(bg-white|bg-gradient-|border)\b/.test(cls);
    };

    const stackSelectors = [
      ':scope > .space-y-6',
      '#pu-gate-content',
      '#section-parent-stage-view',
      '#section-workstation-view',
      '#section-receive-workspace'
    ];
    const containers = new Set();
    stackSelectors.forEach(sel => {
      mainEl.querySelectorAll(sel).forEach(el => containers.add(el));
    });

    containers.forEach(container => {
      Array.from(container.children).forEach(ch => {
        if (ch.classList && ch.classList.contains('masar-section-divider')) {
          ch.remove();
        }
      });

      const visibleBlocks = Array.from(container.children).filter(isCardBlock);
      for (let i = 0; i < visibleBlocks.length - 1; i++) {
        const block = visibleBlocks[i];
        const nextBlock = visibleBlocks[i + 1];
        if (!block || !nextBlock) continue;
        if (block.nextElementSibling && block.nextElementSibling.classList.contains('masar-header-divider')) continue;
        const hr = document.createElement('hr');
        hr.className = 'masar-section-divider';
        hr.setAttribute('aria-hidden', 'true');
        block.insertAdjacentElement('afterend', hr);
      }
    });
  },

  applyEvenColumnCardShading() {
    const mainEl = document.querySelector('main');
    if (!mainEl) return;

    if (this._evenColObserver) {
      this._evenColObserver.disconnect();
    }

    const ALL_CARD_TONES = ['masar-card-c1', 'masar-card-c2', 'masar-card-c1-dark', 'masar-card-c2-dark'];

    try {
      this.applyHeaderCardDividers(mainEl);

      const grids = mainEl.querySelectorAll('.grid');
      grids.forEach(grid => {
        const allChildren = Array.from(grid.children).filter(
          el => el.nodeType === 1 && !el.classList.contains('masar-grid-dividers')
        );
        const setCardTone = (el, targetClass) => {
          ALL_CARD_TONES.forEach(cls => {
            const want = cls === targetClass;
            if (el.classList.contains(cls) !== want) {
              el.classList.toggle(cls, want);
            }
          });
        };

        if (!this.isCardGrid(grid)) {
          allChildren.forEach(el => setCardTone(el, null));
          this.renderCardGridDividers(grid, [], 1);
          return;
        }

        const style = window.getComputedStyle(grid);
        const colsStr = (style.gridTemplateColumns || '').trim();
        const colCount = (!colsStr || colsStr === 'none') ? 1 : Math.max(1, colsStr.split(/\s+/).filter(Boolean).length);

        const visibleSet = new Set();
        const visibleCards = [];
        allChildren.forEach(el => {
          if (el.classList.contains('hidden') || el.style.display === 'none' || el.classList.contains('col-span-full')) {
            return;
          }
          const cs = window.getComputedStyle(el);
          if (cs.display !== 'none' && cs.visibility !== 'hidden') {
            visibleSet.add(el);
            visibleCards.push(el);
          }
        });

        allChildren.forEach(el => {
          if (!visibleSet.has(el)) setCardTone(el, null);
        });

        // Checkerboard alternating pattern across rows & columns:
        // c1  c2  c1
        // c2  c1  c2
        visibleCards.forEach((card, idx) => {
          const row = Math.floor(idx / colCount);
          const col = idx % colCount;
          const isC2 = (row + col) % 2 === 1;
          const cls = card.className || '';
          const isDark = /\bbg-slate-(800|900)/.test(cls) || /\bbg-gray-(800|900)/.test(cls);
          const toneClass = isDark
            ? (isC2 ? 'masar-card-c2-dark' : 'masar-card-c1-dark')
            : (isC2 ? 'masar-card-c2' : 'masar-card-c1');
          setCardTone(card, toneClass);
        });

        this.renderCardGridDividers(grid, visibleCards, colCount);
      });

      this.applyCardStackDividers(mainEl);
    } finally {
      if (this._evenColObserver && mainEl) {
        this._evenColObserver.observe(mainEl, {
          childList: true,
          subtree: true,
          attributes: true,
          attributeFilter: ['class', 'style']
        });
      }
    }
  },

  scheduleEvenColumnShading() {
    if (this._evenColTimer) clearTimeout(this._evenColTimer);
    this._evenColTimer = setTimeout(() => {
      this.applyEvenColumnCardShading();
    }, 30);
  },

  initEvenColumnObserver() {
    if (this._evenColObserverInitialized) {
      this.scheduleEvenColumnShading();
      return;
    }
    this._evenColObserverInitialized = true;

    const mainEl = document.querySelector('main');
    if (mainEl && typeof MutationObserver !== 'undefined') {
      this._evenColObserver = new MutationObserver(() => {
        this.scheduleEvenColumnShading();
      });
      this._evenColObserver.observe(mainEl, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ['class', 'style']
      });
    }

    if (mainEl && typeof ResizeObserver !== 'undefined') {
      this._layoutResizeObserver = new ResizeObserver(() => {
        this.scheduleEvenColumnShading();
      });
      this._layoutResizeObserver.observe(mainEl);
    }

    window.addEventListener('resize', () => this.scheduleEvenColumnShading());
    this.scheduleEvenColumnShading();
  },

  getStageIcon(key) {
    const k = (key || '').toUpperCase();
    if (k.includes('RECEIVE') || k.includes('INTAKE')) return '📥';
    if (k.includes('VERIFY') || k.includes('INSPECT')) return '🔍';
    if (k.includes('STORE') || k.includes('STOCK')) return '📦';
    if (k.includes('KIT')) return '📋';
    if (k.includes('BUILD') || k.includes('ASSEM') || k.includes('SUB')) return '⚙️';
    if (k.includes('CALIBRAT') || k.includes('ALIGN')) return '📐';
    if (k.includes('TEST') || k.includes('QA')) return '🔬';
    if (k.includes('PACK')) return '🎁';
    if (k.includes('RELEASE') || k.includes('SHIP')) return '🛡️';
    return '⚡';
  },

  isStageAssigned(stage, puId) {
    const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
    if (isServerAdmin) return true;
    const user = typeof AuthState !== 'undefined' ? AuthState.getUser() : null;
    if (!user || !user.roles) return false;

    const puIdNorm = String(puId || '').toLowerCase().trim();
    let roles = user.roles.filter(r => {
      if (!r) return false;
      const rPuId = typeof r === 'object' ? String(r.production_unit_id || '').toLowerCase().trim() : '';
      return !rPuId || !puIdNorm || rPuId === puIdNorm;
    });
    if (roles.length === 0 && user.roles.length > 0) {
      roles = user.roles;
    }

    const stageKeyUpper = (stage.stage_key || '').toUpperCase();
    const parentKeyUpper = (stage.parent_stage_key || '').toUpperCase();
    const normStageKey = stageKeyUpper.replace(/_/g, '-');
    const normParentKey = parentKeyUpper.replace(/_/g, '-');

    for (const r of roles) {
      const roleStr = typeof r === 'string' ? r : (r.role || '');
      if (!roleStr) continue;
      const rUpper = roleStr.toUpperCase();
      const unitPart = roleStr.includes(':') ? roleStr.split(':').slice(1).join(':').toUpperCase() : rUpper;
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
      const rLower = roleStr.toLowerCase();
      if (rLower === 'operator' || rLower === 'cleanroom operator' || rLower === 'line operator') {
        return true;
      }
    }
    return false;
  },

  async loadProductionUnits() {
    try {
      if (typeof AuthState !== 'undefined' && AuthState.getToken && AuthState.getToken() && AuthState.refreshUser) {
        const refreshed = await AuthState.refreshUser().catch(() => null);
        if (!refreshed) {
          window.location.href = 'index.html';
          return;
        }
      }
      let pus = [];
      if (typeof AuthAPI !== 'undefined' && AuthAPI.getMyProductionUnits) {
        const myRes = await AuthAPI.getMyProductionUnits().catch(() => null);
        if (myRes && myRes.production_units && myRes.production_units.length > 0) {
          pus = myRes.production_units;
        }
      }
      const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
      if (pus.length === 0 && isServerAdmin && typeof AuthAPI !== 'undefined' && AuthAPI.listDedicatedProductionUnits) {
        const allRes = await AuthAPI.listDedicatedProductionUnits().catch(() => null);
        if (allRes && (allRes.production_units || allRes.data)) {
          pus = allRes.production_units || allRes.data;
        }
      }
      this.productionUnits = pus;
      this.renderTopNav();
    } catch (e) {
      console.warn('Failed to load production units for navigation:', e);
    }
  },

  _escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  },

  async fetchAvailableProductionUnits() {
    let pus = [];
    if (typeof AuthAPI !== 'undefined' && AuthAPI.getMyProductionUnits) {
      const myRes = await AuthAPI.getMyProductionUnits().catch(() => null);
      if (myRes && myRes.production_units && myRes.production_units.length > 0) {
        pus = myRes.production_units;
      }
    }
    const isServerAdmin = typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin();
    if (pus.length === 0 && isServerAdmin && typeof AuthAPI !== 'undefined' && AuthAPI.listDedicatedProductionUnits) {
      const allRes = await AuthAPI.listDedicatedProductionUnits().catch(() => null);
      if (allRes && (allRes.production_units || allRes.data)) {
        pus = allRes.production_units || allRes.data;
      }
    }
    return pus;
  },

  /**
   * Resolves the active Production Unit context for PU-specific pages
   * (Procurement, Production Status, Stock) directly with no intermediate page.
   */
  async resolvePuContext(options) {
    const {
      headerSwitcherId = 'pu-gate-select',
      onSelect
    } = options || {};

    const switcherEl = document.getElementById(headerSwitcherId);

    const pus = await this.fetchAvailableProductionUnits();
    if (pus.length > 0 && (!this.productionUnits || this.productionUnits.length === 0)) {
      this.productionUnits = pus;
      this.renderTopNav();
    }

    const applySelection = (pu) => {
      if (!pu) return;
      sessionStorage.setItem('masar_active_tenant_pu_id', pu.id);
      if (pu.name) sessionStorage.setItem('masar_active_pu_name', pu.name);
      const url = new URL(window.location.href);
      url.searchParams.set('pu', pu.id);
      window.history.replaceState({}, '', url.toString());

      if (switcherEl) switcherEl.value = pu.id;
      this.renderTopNav();
      if (typeof onSelect === 'function') onSelect(pu);
    };

    if (switcherEl) {
      switcherEl.innerHTML = pus.length === 0
        ? `<option value="">No Production Units</option>`
        : pus.map(p => `<option value="${this._escapeHtml(p.id)}">${this._escapeHtml(p.code)} — ${this._escapeHtml(p.name)}</option>`).join('');
      switcherEl.onchange = () => {
        const chosen = pus.find(p => String(p.id) === String(switcherEl.value)) || null;
        if (chosen) applySelection(chosen);
      };
    }

    const urlParams = new URLSearchParams(window.location.search);
    const requestedPuId = urlParams.get('pu') || urlParams.get('pu_id') || sessionStorage.getItem('masar_active_tenant_pu_id');
    const selected = (requestedPuId && pus.find(p => String(p.id) === String(requestedPuId))) || pus[0] || null;
    applySelection(selected);

    return { pus, selected, selectPu: applySelection };
  },

  injectUserProfileModal() {
    if (document.getElementById('modal-user-profile')) return;
    const div = document.createElement('div');
    div.id = 'modal-user-profile';
    div.className = 'hidden fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4';
    div.innerHTML = `
      <div class="bg-white rounded-2xl max-w-lg w-full shadow-2xl border border-gray-200 overflow-hidden text-gray-800">
        <div class="p-5 bg-gradient-to-r from-slate-900 via-indigo-950 to-teal-900 text-white flex items-center justify-between">
          <div class="flex items-center space-x-3">
            <div id="profile-avatar-circle" class="w-11 h-11 rounded-full bg-gradient-to-br from-teal-400 to-indigo-400 text-slate-950 font-black text-base flex items-center justify-center shadow">
              U
            </div>
            <div>
              <h3 class="text-base font-extrabold tracking-tight">User Profile</h3>
              <span id="profile-role-badge" class="inline-block mt-0.5 px-2 py-0.2 rounded text-[10px] font-mono font-bold bg-white/15 text-teal-200 border border-white/20">
                User
              </span>
            </div>
          </div>
          <button type="button" onclick="MasarLayout.closeUserProfileModal()" class="text-gray-300 hover:text-white text-lg font-bold px-1">✕</button>
        </div>

        <div class="p-5 space-y-4 text-xs">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div class="p-3 rounded-xl bg-slate-50 border border-slate-200">
              <span class="text-[10px] font-bold uppercase tracking-wider text-gray-400 block">User Name</span>
              <div id="profile-full-name" class="text-sm font-extrabold text-gray-900 mt-0.5 break-words">—</div>
            </div>
            <div class="p-3 rounded-xl bg-slate-50 border border-slate-200">
              <span class="text-[10px] font-bold uppercase tracking-wider text-gray-400 block">Mail ID</span>
              <div id="profile-email" class="text-xs font-mono font-bold text-indigo-800 mt-1 break-all">—</div>
            </div>
          </div>

          <div class="p-3.5 rounded-xl bg-slate-50 border border-slate-200 space-y-2">
            <div class="flex items-center justify-between">
              <span class="text-[10px] font-bold uppercase tracking-wider text-gray-500">Allowed Units</span>
              <span id="profile-units-count" class="text-[10px] font-mono font-bold text-indigo-700 bg-indigo-50 border border-indigo-200 px-2 py-0.5 rounded-full">0</span>
            </div>
            <div id="profile-allowed-units-list" class="max-h-44 overflow-y-auto space-y-2 pt-1">
              <span class="text-gray-400 italic">Loading allowed units...</span>
            </div>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-gray-100">
            <button type="button" onclick="MasarLayout.openChangePasswordFromProfile()"
                    class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm transition-colors flex items-center space-x-1.5">
              <span>🔑</span><span>Change Password</span>
            </button>
            <div class="flex items-center space-x-2">
              <button type="button" onclick="MasarLayout.signOut()"
                      class="px-3.5 py-2 bg-rose-50 hover:bg-rose-600 text-rose-700 hover:text-white border border-rose-200 rounded-lg text-xs font-bold transition-colors">
                Logout
              </button>
              <button type="button" onclick="MasarLayout.closeUserProfileModal()"
                      class="px-3.5 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-600 hover:bg-gray-50">
                Close
              </button>
            </div>
          </div>
        </div>
      </div>
    `;
    div.addEventListener('click', (e) => {
      if (e.target === div) this.closeUserProfileModal();
    });
    document.body.appendChild(div);
  },

  async openUserProfileModal() {
    this.injectUserProfileModal();
    const modal = document.getElementById('modal-user-profile');
    if (!modal) return;
    modal.classList.remove('hidden');

    let user = typeof AuthState !== 'undefined' ? AuthState.getUser() : null;
    if (typeof AuthState !== 'undefined' && AuthState.refreshUser) {
      const fresh = await AuthState.refreshUser().catch(() => null);
      if (fresh) user = fresh;
    }
    this.updateHeaderUserDisplay();

    const fullName = (user && user.full_name) || localStorage.getItem('masar_user_full_name') || '—';
    const email = (user && user.email) || localStorage.getItem('masar_user_email') || '—';
    const isServerAdmin = (user && user.is_server_admin) || (typeof AuthState !== 'undefined' && AuthState.isServerAdmin && AuthState.isServerAdmin());

    const avatarEl = document.getElementById('profile-avatar-circle');
    const nameEl = document.getElementById('profile-full-name');
    const emailEl = document.getElementById('profile-email');
    const roleEl = document.getElementById('profile-role-badge');
    const countEl = document.getElementById('profile-units-count');
    const unitsListEl = document.getElementById('profile-allowed-units-list');

    const isPUAdmin = !isServerAdmin && Array.isArray(user?.roles) && user.roles.some(r => {
      const val = typeof r === 'string' ? r : (r && r.role ? r.role : '');
      const up = String(val || '').trim().toUpperCase();
      return up === 'PU_ADMIN' || up === 'PUADMIN';
    });

    if (avatarEl) avatarEl.textContent = String(fullName || email || 'U').trim().charAt(0).toUpperCase() || 'U';
    if (nameEl) nameEl.textContent = fullName;
    if (emailEl) emailEl.textContent = email;
    if (roleEl) roleEl.textContent = isServerAdmin ? 'Server Administrator' : (isPUAdmin ? 'Production Unit Administrator' : (user && user.role ? user.role : 'Workstation User'));

    if (!unitsListEl) return;

    let pus = this.productionUnits || [];
    if (pus.length === 0) {
      pus = await this.fetchAvailableProductionUnits();
      this.productionUnits = pus;
    }

    if (isServerAdmin) {
      if (countEl) countEl.textContent = `${pus.length} ${pus.length === 1 ? 'Production Unit' : 'Production Units'} (All)`;
      if (pus.length === 0) {
        unitsListEl.innerHTML = `<span class="inline-flex items-center px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-800 border border-indigo-200 font-semibold text-[11px]">All Production Units (Administrator Access)</span>`;
      } else {
        unitsListEl.innerHTML = `
          <div class="text-[11px] text-indigo-800 font-semibold mb-1.5">Full Administrator Configuration &amp; Status Access:</div>
          <div class="flex flex-wrap gap-1.5">
            ${pus.map(p => `
              <span class="inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-lg bg-white border border-indigo-200 text-gray-800 font-semibold text-[11px] shadow-2xs">
                <span>🏭</span>
                <span>${this._escapeHtml(p.name || p.code)}</span>
                <span class="font-mono text-[10px] text-indigo-700 bg-indigo-50 px-1.5 py-0.2 rounded">${this._escapeHtml(p.code)}</span>
              </span>
            `).join('')}
          </div>
        `;
      }
      return;
    }

    // Non-admin user: group assigned roles/units by Production Unit
    const roles = (user && Array.isArray(user.roles)) ? user.roles : [];
    const puLookup = new Map(pus.map(p => [String(p.id), p]));
    const grouped = new Map();

    roles.forEach(r => {
      if (!r) return;
      const roleStr = typeof r === 'string' ? r : (r.role || '');
      if (!roleStr) return;
      const puId = typeof r === 'object' ? String(r.production_unit_id || '') : '';
      const puObj = puLookup.get(puId);
      const puLabel = (puObj && `${puObj.name} (${puObj.code})`)
        || (typeof r === 'object' && (r.production_unit_name || r.production_unit_code))
        || 'Assigned Facility';

      if (!grouped.has(puLabel)) grouped.set(puLabel, new Set());
      const unitLabel = roleStr.includes(':') ? roleStr.split(':').slice(1).join(':') : roleStr;
      grouped.get(puLabel).add(unitLabel);
    });

    let totalUnits = 0;
    grouped.forEach(set => { totalUnits += set.size; });
    if (countEl) countEl.textContent = `${totalUnits} ${totalUnits === 1 ? 'Unit' : 'Units'}`;

    if (totalUnits === 0) {
      unitsListEl.innerHTML = `<span class="text-gray-400 italic text-[11px]">No operational units currently assigned to your account.</span>`;
      return;
    }

    unitsListEl.innerHTML = Array.from(grouped.entries()).map(([puLabel, unitSet]) => `
      <div class="p-2.5 rounded-lg bg-white border border-gray-200 space-y-1.5">
        <div class="font-bold text-gray-800 text-[11px] flex items-center space-x-1.5">
          <span>🏭</span><span>${this._escapeHtml(puLabel)}</span>
        </div>
        <div class="flex flex-wrap gap-1.5">
          ${Array.from(unitSet).map(u => `
            <span class="px-2 py-0.5 rounded bg-indigo-50 text-indigo-800 border border-indigo-200 font-mono text-[10px] font-bold">
              📍 ${this._escapeHtml(u)}
            </span>
          `).join('')}
        </div>
      </div>
    `).join('');
  },

  closeUserProfileModal() {
    const modal = document.getElementById('modal-user-profile');
    if (modal) modal.classList.add('hidden');
  },

  openChangePasswordFromProfile() {
    this.closeUserProfileModal();
    this.openChangePasswordModal();
  },

  injectChangePasswordModal() {
    if (document.getElementById('modal-change-password')) return;
    const div = document.createElement('div');
    div.id = 'modal-change-password';
    div.className = 'hidden fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4';
    div.innerHTML = `
      <div class="bg-white rounded-2xl max-w-md w-full shadow-2xl p-6 border border-gray-100 text-gray-800">
        <div class="flex items-center justify-between mb-3">
          <h3 class="text-base font-bold text-gray-900 flex items-center space-x-2">
            <span>🔑</span><span>Change Password</span>
          </h3>
          <button type="button" onclick="MasarLayout.closeChangePasswordModal()" class="text-gray-400 hover:text-gray-600 text-lg font-bold">✕</button>
        </div>
        <p class="text-xs text-gray-500 mb-4">
          Update your account password. Other active sessions will be signed out automatically.
        </p>

        <div id="chgpass-error" class="hidden mb-3 p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 text-xs font-semibold"></div>
        <div id="chgpass-success" class="hidden mb-3 p-2.5 bg-emerald-50 border border-emerald-200 rounded-lg text-emerald-700 text-xs font-semibold"></div>

        <form onsubmit="MasarLayout.handleChangePasswordSubmit(event)" class="space-y-3.5">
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
          <div class="flex items-center justify-end space-x-2 pt-3 border-t border-gray-100">
            <button type="button" onclick="MasarLayout.closeChangePasswordModal()" class="px-4 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-600 hover:bg-gray-50">Cancel</button>
            <button type="submit" id="chgpass-submit-btn" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm">
              Update Password
            </button>
          </div>
        </form>
      </div>
    `;
    div.addEventListener('click', (e) => {
      if (e.target === div) this.closeChangePasswordModal();
    });
    document.body.appendChild(div);
  },

  openChangePasswordModal() {
    this.injectChangePasswordModal();
    const modal = document.getElementById('modal-change-password');
    if (!modal) return;
    ['chgpass-current', 'chgpass-new', 'chgpass-confirm'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = '';
    });
    const errEl = document.getElementById('chgpass-error');
    const okEl = document.getElementById('chgpass-success');
    if (errEl) { errEl.textContent = ''; errEl.classList.add('hidden'); }
    if (okEl) { okEl.textContent = ''; okEl.classList.add('hidden'); }
    modal.classList.remove('hidden');
    const curInp = document.getElementById('chgpass-current');
    if (curInp) setTimeout(() => curInp.focus(), 50);
  },

  closeChangePasswordModal() {
    const modal = document.getElementById('modal-change-password');
    if (modal) modal.classList.add('hidden');
  },

  async handleChangePasswordSubmit(e) {
    if (e) e.preventDefault();
    const curPass = document.getElementById('chgpass-current')?.value || '';
    const newPass = document.getElementById('chgpass-new')?.value || '';
    const confirmPass = document.getElementById('chgpass-confirm')?.value || '';
    const errEl = document.getElementById('chgpass-error');
    const okEl = document.getElementById('chgpass-success');
    const btn = document.getElementById('chgpass-submit-btn');

    if (errEl) errEl.classList.add('hidden');
    if (okEl) okEl.classList.add('hidden');

    if (newPass.trim().length < 8) {
      if (errEl) { errEl.textContent = 'New password must be at least 8 characters long.'; errEl.classList.remove('hidden'); }
      return;
    }
    if (newPass !== confirmPass) {
      if (errEl) { errEl.textContent = 'New password and confirmation do not match.'; errEl.classList.remove('hidden'); }
      return;
    }

    if (btn) { btn.disabled = true; btn.textContent = 'Updating...'; }
    try {
      const fn = (typeof AuthAPI !== 'undefined' && AuthAPI.changePassword)
        ? AuthAPI.changePassword(curPass, newPass, confirmPass)
        : apiFetch('/auth/change-password', { method: 'POST', body: { current_password: curPass, new_password: newPass, confirm_password: confirmPass } });
      const res = await fn;
      if (okEl) {
        okEl.textContent = res.message || 'Password changed successfully.';
        okEl.classList.remove('hidden');
      }
      if (typeof showToast === 'function') {
        showToast(res.message || 'Password changed successfully.', 'success');
      }
      setTimeout(() => this.closeChangePasswordModal(), 900);
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message || 'Failed to change password.';
        errEl.classList.remove('hidden');
      }
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Update Password'; }
    }
  }
};

// Initialize Layout on DOM ready
document.addEventListener('DOMContentLoaded', () => {
  MasarLayout.init();
});
