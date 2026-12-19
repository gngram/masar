/**
 * PipelinePage — Generic 3-column Traceability Chain explorer.
 * Uniform min-h-[172px] cards: blue-bordered Divisions with embedded 2-col child Work Center pills,
 * and standalone Work Center cards with sequence badge, BoM count, and assigned operator count.
 * Zero hardcoded stage keys (`ASSEMBLY`/`Receiver`/`Source`).
 */
import { defaultServerClient } from '../core/ServerClient.js';
import { defaultUserManager } from '../core/UserManager.js';
import { defaultStateStore, StateStore } from '../core/StateStore.js';
import { AppHeaderNav } from '../gui/AppHeaderNav.js';

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export class PipelinePage {
  constructor() {
    this.client = defaultServerClient;
    this.userManager = defaultUserManager;
    this.stateStore = defaultStateStore;
    this.nav = new AppHeaderNav();
  }

  async init() {
    await this.nav.init();
    const params = new URLSearchParams(window.location.search);
    const puId = params.get('pu') || params.get('pu_id') || this.stateStore.getActivePuId();
    const heroEl = document.getElementById('pipeline-hero-card');
    const gridEl = document.getElementById('pipeline-stages-container');
    if (!gridEl) return;

    if (!puId) {
      gridEl.innerHTML = `<div class="p-8 bg-amber-50 border border-amber-200 rounded-2xl text-xs font-bold text-amber-900 text-center">No Production Unit selected. <a href="index.html" class="underline ml-1">Go Home</a></div>`;
      return;
    }

    this.stateStore.setActivePuId(puId);
    gridEl.innerHTML = `<div class="p-10 text-center text-xs text-gray-500"><div class="inline-block w-6 h-6 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mb-2"></div><div>Loading traceability chain...</div></div>`;

    try {
      const [puRes, stRes, uRes] = await Promise.all([
        this.client.get(`/auth/production-units/${puId}`),
        this.client.get(`/auth/production-units/${puId}/stages`),
        this.client.get(`/auth/production-units/${puId}/users`).catch(() => ({ users: [] })),
      ]);
      const pu = puRes.production_unit || puRes;
      const stages = (stRes.stages || stRes.data || []).sort((a, b) => (a.sequence_num || 0) - (b.sequence_num || 0));
      const users = uRes.users || uRes.data || [];
      const isAdmin = this.userManager.isServerAdmin() || this.userManager.isPUAdmin(puId);
      document.title = `${pu.name} - Traceability Chain - Masar`;

      // Count assigned operators per stage_key
      const opCount = new Map();
      users.forEach((u) => {
        (u.roles || []).forEach((r) => {
          const roleStr = typeof r === 'string' ? r : (r.role || '');
          const unitPart = roleStr.includes(':') ? roleStr.split(':').slice(1).join(':').toUpperCase() : '';
          if (unitPart) opCount.set(unitPart, (opCount.get(unitPart) || 0) + 1);
        });
      });

      const topLevel = stages.filter((s) => !String(s.parent_stage_key || '').trim());
      const childrenByParent = new Map();
      stages.forEach((s) => {
        const pkey = String(s.parent_stage_key || '').trim().toUpperCase();
        if (pkey) {
          if (!childrenByParent.has(pkey)) childrenByParent.set(pkey, []);
          childrenByParent.get(pkey).push(s);
        }
      });

      if (heroEl) {
        heroEl.innerHTML = `
          <div class="masar-page-banner bg-white border border-gray-200 rounded-2xl p-6 shadow-sm flex flex-wrap items-center justify-between gap-4">
            <div>
              <div class="flex items-center gap-2 mb-1">
                <span class="px-2.5 py-0.5 rounded bg-slate-900 text-emerald-300 font-mono text-[11px] font-bold">${esc(pu.code)}</span>
                <span class="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200 text-[10px] font-bold">${stages.length} Units</span>
              </div>
              <h1 class="text-xl font-extrabold text-gray-900" title="${esc(pu.description || '')}">${esc(pu.name)} — Traceability Chain</h1>
              ${pu.description ? `<p class="text-xs text-gray-500 mt-1">${esc(pu.description)}</p>` : ''}
            </div>
            <div class="flex items-center gap-2">
              ${isAdmin ? `<a href="settings.html?pu=${encodeURIComponent(pu.id)}" class="px-3.5 py-2 rounded-lg bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 text-xs font-bold">⚙️ Customize</a>` : ''}
              <a href="index.html" class="px-3.5 py-2 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 text-xs font-bold text-gray-700">← Production Units</a>
            </div>
          </div>`;
      }

      const cardsHtml = topLevel
        .map((unit, idx) => {
          const kids = childrenByParent.get(String(unit.stage_key).toUpperCase()) || [];
          const isDiv = unit.is_division || String(unit.unit_category || '').toUpperCase() === 'DIVISION' || kids.length > 0;
          const seq = unit.sequence_num || idx + 1;

          if (isDiv) {
            const pills = kids
              .map((wc) => {
                const assigned = Boolean(wc.can_work || this.userManager.canWorkInWorkCenter(wc, puId));
                return `<a href="stage.html?stage=${encodeURIComponent(wc.stage_key)}&pu=${encodeURIComponent(puId)}"
                           class="px-2 py-1.5 rounded-lg bg-white border border-blue-200 hover:border-indigo-400 hover:bg-indigo-50 text-[10px] font-bold text-gray-800 flex items-center gap-1.5 truncate">
                          <span class="w-1.5 h-1.5 rounded-full shrink-0 ${assigned ? 'bg-emerald-500' : 'bg-slate-300'}"></span>
                          <span class="truncate">${esc(wc.name)}</span>
                        </a>`;
              })
              .join('');

            return `
              <div class="bg-blue-50/40 border-2 border-blue-300 rounded-2xl p-5 shadow-sm flex flex-col justify-between min-h-[172px]">
                <div>
                  <div class="flex items-center justify-between gap-2 mb-2">
                    <div class="flex items-center gap-2">
                      <span class="w-7 h-7 rounded-lg bg-blue-700 text-white font-black text-xs flex items-center justify-center">${seq}</span>
                      <span class="font-mono text-[10px] font-bold px-2 py-0.5 rounded bg-blue-100 text-blue-900">${esc(unit.stage_key)}</span>
                    </div>
                    <a href="build.html?pu=${encodeURIComponent(puId)}&division=${encodeURIComponent(unit.stage_key)}" class="text-[10px] font-bold text-blue-800 hover:underline">Explore →</a>
                  </div>
                  <h3 class="text-sm font-extrabold text-gray-900 mb-2" title="${esc(unit.description || '')}">${esc(unit.name)}</h3>
                  <div class="text-[10px] font-bold uppercase text-blue-800/70 mb-1.5">Work Centers (${kids.length}):</div>
                  <div class="grid grid-cols-2 gap-1.5 max-h-28 overflow-y-auto pr-0.5">
                    ${pills || '<span class="col-span-2 text-[10px] text-gray-400 italic">No Work Centers</span>'}
                  </div>
                </div>
              </div>`;
          }

          const bomCount = (unit.bom_inputs || []).length;
          const usersHere = opCount.get(String(unit.stage_key).toUpperCase()) || 0;
          const canWork = Boolean(unit.can_work || this.userManager.canWorkInWorkCenter(unit, puId));
          return `
            <a href="stage.html?stage=${encodeURIComponent(unit.stage_key)}&pu=${encodeURIComponent(puId)}"
               class="bg-white border border-gray-200 hover:border-indigo-400 rounded-2xl p-5 shadow-sm hover:shadow-md transition-all flex flex-col justify-between min-h-[172px] no-underline text-gray-800">
              <div>
                <div class="flex items-center justify-between gap-2 mb-2.5">
                  <div class="flex items-center gap-2">
                    <span class="w-7 h-7 rounded-lg bg-slate-900 text-emerald-300 font-black text-xs flex items-center justify-center">${seq}</span>
                    <span class="font-mono text-[10px] font-bold px-2 py-0.5 rounded bg-slate-100 text-slate-700">${esc(unit.stage_key)}</span>
                  </div>
                  <span class="text-base">${StateStore.getStageIcon(unit.stage_key, unit.stage_role)}</span>
                </div>
                <h3 class="text-sm font-extrabold text-gray-900 mb-2" title="${esc(unit.description || '')}">${esc(unit.name)}</h3>
                <div class="flex flex-wrap gap-1.5 text-[10px] font-bold">
                  <span class="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-800 border border-indigo-200">📦 ${bomCount} BoM Item(s)</span>
                  <span class="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200">👥 ${usersHere}</span>
                </div>
              </div>
              <div class="pt-3 mt-3 border-t border-gray-100 text-xs font-bold text-indigo-700">
                ${canWork ? 'Open Stage →' : 'View Stage Status →'}
              </div>
            </a>`;
        })
        .join('');

      gridEl.innerHTML = `<div class="masar-card-grid grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6 items-stretch">${cardsHtml}</div>`;
    } catch (err) {
      gridEl.innerHTML = `
        <div class="p-8 bg-rose-50 border border-rose-200 rounded-2xl text-center space-y-3">
          <div class="text-xs font-bold text-rose-700">Failed to load pipeline: ${esc(err.message)}</div>
          <button type="button" id="btn-pipe-retry" class="px-4 py-1.5 bg-rose-600 text-white rounded-lg text-xs font-bold">Retry</button>
        </div>`;
      gridEl.querySelector('#btn-pipe-retry')?.addEventListener('click', () => this.init());
    }
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new PipelinePage().init();
});
