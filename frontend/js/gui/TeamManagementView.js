/**
 * TeamManagementView — PU team governance table, inline role removal,
 * Invite Member modal (crypto OTP + StageTreePicker), Assign Units modal,
 * and Admin Reset Password modal. Extends GuiComponent.
 */
import { GuiComponent } from './GuiComponent.js';
import { defaultServerClient } from '../core/ServerClient.js';
import { defaultStateStore } from '../core/StateStore.js';
import { StageTreePicker } from './StageTreePicker.js';
import { toast } from './ToastNotifier.js';

function generateCryptoOtp(length = 12) {
  const upper = 'ABCDEFGHJKLMNPQRSTUVWXYZ';
  const lower = 'abcdefghijkmnopqrstuvwxyz';
  const digits = '23456789';
  const special = '!@#$%&*';
  const all = upper + lower + digits + special;
  const arr = new Uint32Array(length);
  crypto.getRandomValues(arr);
  const chars = [
    upper[arr[0] % upper.length],
    lower[arr[1] % lower.length],
    digits[arr[2] % digits.length],
    special[arr[3] % special.length],
  ];
  for (let i = 4; i < length; i++) {
    chars.push(all[arr[i] % all.length]);
  }
  return chars.join('');
}

export class TeamManagementView extends GuiComponent {
  constructor(root, { modal, userManager, onBackToUnits, onSetBreadcrumbs, onShowSection } = {}) {
    super(root);
    this.client = defaultServerClient;
    this.stateStore = defaultStateStore;
    this.modal = modal;
    this.userManager = userManager;
    this.onBackToUnits = onBackToUnits;
    this.onSetBreadcrumbs = onSetBreadcrumbs;
    this.onShowSection = onShowSection;
    this.selectedPu = null;
  }

  render() {
    if (this.selectedPu) {
      return this.loadPUUsers(this.selectedPu);
    }
    return this;
  }

  async selectPU(pu) {
    if (!this.userManager.isServerAdmin() && !this.userManager.isPUAdmin(pu?.id)) return;
    this.onShowSection?.('admin');
    this.selectedPu = pu;
    this.stateStore.setActivePuId(pu.id);
    sessionStorage.setItem('masar_selected_pu', JSON.stringify({ id: pu.id, code: pu.code, name: pu.name, description: pu.description }));
    const isServerAdmin = this.userManager.isServerAdmin();
    this.onSetBreadcrumbs?.([
      {
        label: isServerAdmin ? 'Server Admin Governance' : 'PU Admin Portal',
        onClick: () => this.onBackToUnits?.(),
      },
      { label: `${pu.name} (${pu.code}) — Team` },
    ]);
    await this.loadPUUsers(pu);
  }

  async loadPUUsers(pu) {
    const area = this.root || document.getElementById('admin-content-area');
    if (!area) return;
    const esc = (v) => this.escapeHtml(v);
    area.innerHTML = `
      <div class="p-10 text-center text-xs text-gray-500">
        <div class="inline-block w-6 h-6 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mb-2"></div>
        <div>Loading team members for ${esc(pu.name)}...</div>
      </div>`;

    try {
      const [uRes, sRes] = await Promise.all([
        this.userManager.listPUUsers(pu.id),
        this.client.get(`/auth/production-units/${pu.id}/stages`).catch(() => ({ stages: [] })),
      ]);
      const users = [...(uRes.users || uRes.data || [])].sort((a, b) =>
        String(a.full_name || a.email).localeCompare(String(b.full_name || b.email))
      );
      const stages = sRes.stages || sRes.data || [];
      const stageMap = new Map(stages.map((s) => [String(s.stage_key).toUpperCase(), s]));

      const rowsHtml = users.length === 0
        ? `<tr><td colspan="4" class="p-8 text-center text-xs text-gray-400 italic">No team members assigned to this Production Unit yet.</td></tr>`
        : users
            .map((u) => {
              const roles = Array.isArray(u.roles) ? u.roles : [];
              const badges = roles
                .map((r) => {
                  const roleStr = typeof r === 'string' ? r : (r.role || '');
                  const rUp = roleStr.toUpperCase();
                  if (rUp === 'PU_ADMIN') {
                    return `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-purple-50 text-purple-800 border border-purple-200 text-[10px] font-bold">
                              <span>🔑 PU Admin</span>
                              <button type="button" data-rm-role="${esc(u.id)}" data-role-val="${esc(roleStr)}" class="text-purple-400 hover:text-rose-600 font-bold" title="Remove role">✕</button>
                            </span>`;
                  }
                  const unitKey = roleStr.includes(':') ? roleStr.split(':').slice(1).join(':') : roleStr;
                  const st = stageMap.get(unitKey.toUpperCase());
                  const label = st?.parent_stage_key
                    ? `${st.parent_stage_key}.${st.stage_key}`.toLowerCase()
                    : unitKey.toLowerCase();
                  return `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px] font-mono font-bold">
                            <span>📍 ${esc(label)}</span>
                            <button type="button" data-rm-role="${esc(u.id)}" data-role-val="${esc(roleStr)}" class="text-indigo-400 hover:text-rose-600 font-bold" title="Remove unit assignment">✕</button>
                          </span>`;
                })
                .join(' ');
              const statusBadge = u.is_active
                ? `<span class="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-bold">🟢 Active</span>`
                : `<span class="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200 text-[10px] font-bold">🟡 Inactive (Invited)</span>`;
              return `
                <tr class="hover:bg-slate-50/70">
                  <td class="px-4 py-3">
                    <div class="text-xs font-extrabold text-gray-900">${esc(u.full_name || u.email)}</div>
                    <div class="text-[11px] font-mono text-gray-500">${esc(u.email)}</div>
                  </td>
                  <td class="px-4 py-3">${statusBadge}</td>
                  <td class="px-4 py-3"><div class="flex flex-wrap gap-1">${badges || '<span class="text-[11px] text-gray-400 italic">No units</span>'}</div></td>
                  <td class="px-4 py-3 text-right whitespace-nowrap space-x-1.5">
                    <button type="button" data-assign-user="${esc(u.id)}" class="px-2.5 py-1 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 text-[11px] font-bold">➕ Assign Units</button>
                    <button type="button" data-reset-user="${esc(u.id)}" class="px-2.5 py-1 rounded-lg bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200 text-[11px] font-bold">🔑 Reset</button>
                    <button type="button" data-remove-user="${esc(u.id)}" class="px-2.5 py-1 rounded-lg bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 text-[11px] font-bold">🗑️</button>
                  </td>
                </tr>`;
            })
            .join('');

      area.innerHTML = `
        <div class="masar-page-banner bg-white border border-gray-200 rounded-xl p-6 shadow-sm flex flex-wrap items-center justify-between gap-4">
          <div>
            <div class="flex items-center space-x-2 mb-1">
              <span class="px-2.5 py-0.5 bg-slate-900 text-emerald-300 rounded text-[11px] font-mono font-bold">${esc(pu.code)}</span>
              <span class="px-2 py-0.5 bg-indigo-50 text-indigo-700 border border-indigo-200 rounded-full text-[11px] font-bold">${users.length} Members</span>
            </div>
            <h1 class="text-xl font-extrabold text-gray-900" title="${esc(pu.description || '')}">${esc(pu.name)} — Team Governance</h1>
            <p class="text-xs text-gray-500 mt-1">Invite members with one-time passwords, assign Work Centers, or reset credentials.</p>
          </div>
          <div class="flex items-center gap-2">
            <button type="button" id="btn-back-pus" class="px-3.5 py-2 border border-gray-300 bg-white hover:bg-gray-50 rounded-lg text-xs font-bold text-gray-700">← Back to Production Units</button>
            <button type="button" id="btn-invite-member" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-bold shadow-sm">➕ Invite Member</button>
          </div>
        </div>

        <div class="bg-white border border-gray-200 rounded-2xl shadow-sm overflow-hidden mt-6">
          <div class="overflow-x-auto">
            <table class="w-full text-left border-collapse">
              <thead class="bg-slate-50 border-b border-gray-200 text-[10px] font-bold uppercase tracking-wider text-gray-500">
                <tr>
                  <th class="px-4 py-3">Member</th>
                  <th class="px-4 py-3">Status</th>
                  <th class="px-4 py-3">Assigned Roles &amp; Units</th>
                  <th class="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-gray-100">${rowsHtml}</tbody>
            </table>
          </div>
        </div>`;

      this.on(area.querySelector('#btn-back-pus'), 'click', () => this.onBackToUnits?.());
      this.on(area.querySelector('#btn-invite-member'), 'click', () => this.openInviteUserModal(pu, stages));
      area.querySelectorAll('[data-assign-user]').forEach((b) => {
        this.on(b, 'click', () => {
          const u = users.find((x) => String(x.id) === String(b.dataset.assignUser));
          if (u) this.openAssignUnitsModal(pu, u, stages);
        });
      });
      area.querySelectorAll('[data-reset-user]').forEach((b) => {
        this.on(b, 'click', () => {
          const u = users.find((x) => String(x.id) === String(b.dataset.resetUser));
          if (u) this.openResetPasswordModal(pu, u);
        });
      });
      area.querySelectorAll('[data-remove-user]').forEach((b) => {
        this.on(b, 'click', async () => {
          const u = users.find((x) => String(x.id) === String(b.dataset.removeUser));
          if (!u) return;
          if (!window.confirm(`Remove ${u.email} from ${pu.name}?`)) return;
          try {
            await this.userManager.removeUserFromPU(pu.id, u.id);
            toast.show(`Removed ${u.email}`, 'success');
            await this.loadPUUsers(pu);
          } catch (err) {
            toast.show(err.message, 'error');
          }
        });
      });
      area.querySelectorAll('[data-rm-role]').forEach((b) => {
        this.on(b, 'click', async () => {
          try {
            await this.userManager.removeUserRole(pu.id, b.dataset.rmRole, b.dataset.roleVal);
            toast.show('Role removed.', 'success');
            await this.loadPUUsers(pu);
          } catch (err) {
            toast.show(err.message, 'error');
          }
        });
      });
    } catch (err) {
      area.innerHTML = `
        <div class="p-8 bg-rose-50 border border-rose-200 rounded-xl text-center space-y-3">
          <div class="text-sm font-bold text-rose-800">Failed to load team: ${esc(err.message)}</div>
          <button type="button" id="btn-retry-users" class="px-4 py-2 bg-rose-600 text-white rounded-lg text-xs font-bold">Retry</button>
        </div>`;
      this.on(area.querySelector('#btn-retry-users'), 'click', () => this.loadPUUsers(pu));
    }
  }

  openInviteUserModal(pu, stages) {
    const esc = (v) => this.escapeHtml(v);
    const initialOtp = generateCryptoOtp(12);
    this.modal.open(
      `➕ Invite Member to ${pu.name}`,
      `
        <div class="space-y-3.5 text-xs">
          <div class="p-2.5 bg-indigo-50 border border-indigo-200 rounded-lg text-[11px] text-indigo-900">
            <strong>Invitation Model:</strong> Share the email &amp; one-time password (OTP) with the member. They activate their account via the <strong>Accept Invitation</strong> tab on the Sign In screen.
          </div>
          <div id="inv-err" class="hidden p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 font-semibold"></div>
          <form id="form-invite-user" class="space-y-3.5">
            <div>
              <label class="block font-bold text-gray-700 mb-1">Email Address *</label>
              <input type="email" id="inv-email" required placeholder="member@organization.com" class="w-full px-3 py-2 border border-gray-300 rounded-lg">
            </div>
            <div>
              <div class="flex items-center justify-between mb-1">
                <label class="font-bold text-gray-700">One-Time Password (OTP) *</label>
                <button type="button" id="btn-gen-otp" class="text-[11px] font-bold text-indigo-600 hover:text-indigo-800">🎲 Generate Secure OTP</button>
              </div>
              <div class="flex gap-1.5">
                <input type="text" id="inv-otp" required minlength="8" value="${esc(initialOtp)}" class="flex-1 px-3 py-2 border border-gray-300 rounded-lg font-mono">
                <button type="button" id="btn-toggle-otp" class="px-2.5 py-2 border border-gray-300 rounded-lg bg-slate-50 hover:bg-slate-100" title="Show/Hide OTP">👁</button>
              </div>
            </div>
            <label class="flex items-center gap-2 p-2.5 rounded-lg bg-purple-50 border border-purple-200 cursor-pointer">
              <input type="checkbox" id="inv-pu-admin" class="rounded text-purple-600">
              <span class="font-bold text-purple-900">Grant PU Administrator role (PU_ADMIN)</span>
            </label>
            <div id="inv-stage-tree-wrap">
              <label class="block font-bold text-gray-700 mb-1">Assign Work Centers</label>
              <div id="inv-stage-tree"></div>
            </div>
            <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
              <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
              <button type="submit" id="btn-send-invite" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold">Send Invitation</button>
            </div>
          </form>
        </div>`,
      { maxWidth: 'max-w-xl' }
    );

    const tree = new StageTreePicker(document.getElementById('inv-stage-tree'), { stages });
    tree.render();

    const body = this.modal.body;
    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    const otpInp = document.getElementById('inv-otp');
    document.getElementById('btn-gen-otp')?.addEventListener('click', () => { otpInp.value = generateCryptoOtp(12); });
    document.getElementById('btn-toggle-otp')?.addEventListener('click', () => {
      otpInp.type = otpInp.type === 'password' ? 'text' : 'password';
    });

    document.getElementById('form-invite-user')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const errEl = document.getElementById('inv-err');
      const btn = document.getElementById('btn-send-invite');
      errEl.classList.add('hidden');
      const otpVal = otpInp.value.trim();
      const isPuAdm = document.getElementById('inv-pu-admin').checked;
      const stageKeys = tree.getSelectedKeys();
      const roles = isPuAdm ? ['PU_ADMIN', ...tree.getSelectedRoles()] : tree.getSelectedRoles();
      if (otpVal.length < 8) {
        errEl.textContent = 'OTP must be at least 8 characters.';
        errEl.classList.remove('hidden');
        return;
      }
      if (!isPuAdm && stageKeys.length === 0) {
        errEl.textContent = 'Select at least one Work Center or grant PU_ADMIN.';
        errEl.classList.remove('hidden');
        return;
      }
      btn.disabled = true;
      btn.textContent = 'Inviting...';
      try {
        await this.userManager.inviteUser(pu.id, document.getElementById('inv-email').value.trim(), otpVal, roles, stageKeys);
        toast.show(`Invited member! Temporary OTP: ${otpVal}`, 'success');
        this.modal.close();
        await this.loadPUUsers(pu);
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      } finally {
        btn.disabled = false;
        btn.textContent = 'Send Invitation';
      }
    });
  }

  openAssignUnitsModal(pu, user, stages) {
    const existingKeys = (user.roles || [])
      .map((r) => {
        const s = typeof r === 'string' ? r : (r.role || '');
        return s.includes(':') ? s.split(':').slice(1).join(':').toUpperCase() : '';
      })
      .filter(Boolean);

    this.modal.open(
      `➕ Assign Units — ${user.full_name || user.email}`,
      `
        <div class="space-y-3.5 text-xs">
          <div id="assign-err" class="hidden p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 font-semibold"></div>
          <div id="assign-stage-tree"></div>
          <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
            <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
            <button type="button" id="btn-save-assign" class="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg font-bold">Save Assignments</button>
          </div>
        </div>`,
      { maxWidth: 'max-w-xl' }
    );

    const tree = new StageTreePicker(document.getElementById('assign-stage-tree'), { stages, selectedKeys: existingKeys });
    tree.render();

    const body = this.modal.body;
    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    document.getElementById('btn-save-assign')?.addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      const errEl = document.getElementById('assign-err');
      errEl.classList.add('hidden');
      const selected = new Set(tree.getSelectedKeys());
      const existing = new Set(existingKeys);
      const toAdd = [...selected].filter((k) => !existing.has(k));
      const toRemove = [...existing].filter((k) => !selected.has(k));

      btn.disabled = true;
      btn.textContent = 'Updating...';
      try {
        for (const k of toAdd) {
          await this.userManager.addUserRole(pu.id, user.id, `Operator:${k}`);
        }
        for (const k of toRemove) {
          await this.userManager.removeUserRole(pu.id, user.id, `Operator:${k}`);
        }
        toast.show('Unit assignments updated.', 'success');
        this.modal.close();
        await this.loadPUUsers(pu);
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      } finally {
        btn.disabled = false;
        btn.textContent = 'Save Assignments';
      }
    });
  }

  openResetPasswordModal(pu, user) {
    const esc = (v) => this.escapeHtml(v);
    this.modal.open(
      '🔑 Reset User Password',
      `
        <div class="space-y-3.5 text-xs">
          <div class="p-2.5 bg-amber-50 border border-amber-200 rounded-lg text-amber-900">
            Resetting password for <strong>${esc(user.full_name || user.email)}</strong> (<span class="font-mono">${esc(user.email)}</span>). All active sessions for this user will be signed out immediately.
          </div>
          <div id="reset-pw-err" class="hidden p-2.5 bg-rose-50 border border-rose-200 rounded-lg text-rose-700 font-semibold"></div>
          <form id="form-reset-pw" class="space-y-3">
            <div>
              <div class="flex items-center justify-between mb-1">
                <label class="font-bold text-gray-700">New Password *</label>
                <button type="button" id="btn-gen-reset-pw" class="text-[11px] font-bold text-indigo-600 hover:text-indigo-800">🎲 Generate Strong Password</button>
              </div>
              <input type="text" id="reset-pass-new" required minlength="8" class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono">
            </div>
            <div>
              <label class="block font-bold text-gray-700 mb-1">Confirm New Password *</label>
              <input type="text" id="reset-pass-confirm" required minlength="8" class="w-full px-3 py-2 border border-gray-300 rounded-lg font-mono">
            </div>
            <div class="flex justify-end gap-2 pt-3 border-t border-gray-100">
              <button type="button" data-cancel class="px-4 py-2 border border-gray-300 rounded-lg font-semibold text-gray-600">Cancel</button>
              <button type="submit" id="btn-submit-reset-pw" class="px-4 py-2 bg-amber-600 hover:bg-amber-700 text-white rounded-lg font-bold">Reset Password</button>
            </div>
          </form>
        </div>`,
      { maxWidth: 'max-w-md' }
    );

    const body = this.modal.body;
    body.querySelector('[data-cancel]')?.addEventListener('click', () => this.modal.close());
    const newInp = document.getElementById('reset-pass-new');
    const cfInp = document.getElementById('reset-pass-confirm');
    document.getElementById('btn-gen-reset-pw')?.addEventListener('click', () => {
      const pw = generateCryptoOtp(12);
      newInp.value = pw;
      cfInp.value = pw;
    });
    document.getElementById('form-reset-pw')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const errEl = document.getElementById('reset-pw-err');
      const btn = document.getElementById('btn-submit-reset-pw');
      errEl.classList.add('hidden');
      if (newInp.value.length < 8) {
        errEl.textContent = 'Password must be at least 8 characters.';
        errEl.classList.remove('hidden');
        return;
      }
      if (newInp.value !== cfInp.value) {
        errEl.textContent = 'Passwords do not match.';
        errEl.classList.remove('hidden');
        return;
      }
      btn.disabled = true;
      btn.textContent = 'Resetting...';
      try {
        await this.userManager.resetUserPassword(pu.id, user.id, newInp.value);
        toast.show(`Password reset for ${user.email}`, 'success');
        this.modal.close();
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove('hidden');
      } finally {
        btn.disabled = false;
        btn.textContent = 'Reset Password';
      }
    });
  }
}
