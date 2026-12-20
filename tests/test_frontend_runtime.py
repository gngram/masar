"""Headless Chrome runtime smoke test for Masar native ES6 frontend pages.

Verifies that every HTML route loads cleanly in a real browser engine with zero
local ES6 module resolution failures or uncaught JavaScript runtime errors.
"""
import json
import re
import shutil
import subprocess
import threading
import unittest
from html import escape

from django.http import HttpResponse
from django.test import LiveServerTestCase, override_settings
from django.urls import path
from django.views.decorators.clickjacking import xframe_options_sameorigin

from backend.config import urls as masar_urls


_DB_LOCK = threading.Lock()


class _SerializedWSGIHandler:
    """Serialize per-request WSGI execution so LiveServerTestCase threads do not race on SQLite :memory:."""

    def __init__(self, application):
        self.application = application

    def __call__(self, environ, start_response):
        with _DB_LOCK:
            result = self.application(environ, start_response)
            try:
                return list(result)
            finally:
                if hasattr(result, 'close'):
                    result.close()


def _test_boot_settings_view(request):
    tok = request.GET.get('token', '')
    pu_id = request.GET.get('pu', '')
    edit_id = request.GET.get('edit', '')
    user_json = json.dumps({
        'email': 'chrome.admin@masar.test',
        'full_name': 'Chrome Admin',
        'is_server_admin': True,
        'roles': [],
    })
    target = f'/settings?pu={pu_id}&tab=stages&edit={edit_id}'
    html = (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head><body><script>'
        f'localStorage.setItem("masar_token", {json.dumps(tok)});'
        f'localStorage.setItem("masar_user", {json.dumps(user_json)});'
        'localStorage.setItem("masar_is_server_admin", "true");'
        'localStorage.setItem("masar_user_is_server_admin", "true");'
        'localStorage.setItem("masar_user_email", "chrome.admin@masar.test");'
        'localStorage.setItem("masar_user_full_name", "Chrome Admin");'
        f'window.location.replace({json.dumps(target)});'
        f'</script><a href="{escape(target)}">Continue</a></body></html>'
    )
    return HttpResponse(html)


def _test_boot_settings_flow_view(request):
    tok = request.GET.get('token', '')
    pu_id = request.GET.get('pu', '')
    user_json = json.dumps({
        'email': 'chrome.admin@masar.test',
        'full_name': 'Chrome Admin',
        'is_server_admin': True,
        'roles': [],
    })
    target = f'/settings?pu={pu_id}&tab=stages'
    html = (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>'
        '<pre id="__flow_result">PENDING</pre>'
        '<script>'
        f'localStorage.setItem("masar_token", {json.dumps(tok)});'
        f'localStorage.setItem("masar_user", {json.dumps(user_json)});'
        'localStorage.setItem("masar_is_server_admin", "true");'
        'localStorage.setItem("masar_user_is_server_admin", "true");'
        'localStorage.setItem("masar_user_email", "chrome.admin@masar.test");'
        'localStorage.setItem("masar_user_full_name", "Chrome Admin");'
        'const iframe = document.createElement("iframe");'
        'iframe.style.width = "1280px"; iframe.style.height = "900px";'
        f'iframe.src = {json.dumps(target)};'
        'const resultEl = document.getElementById("__flow_result");'
        'const errors = [];'
        'const waitFor = (fn, timeoutMs = 4000) => new Promise((resolve, reject) => {'
        '  const start = Date.now();'
        '  const tick = () => {'
        '    try { const v = fn(); if (v) return resolve(v); } catch (e) {}'
        '    if (Date.now() - start > timeoutMs) return reject(new Error("Timed out waiting for condition"));'
        '    setTimeout(tick, 30);'
        '  };'
        '  tick();'
        '});'
        'iframe.addEventListener("load", async () => {'
        '  const win = iframe.contentWindow;'
        '  const doc = iframe.contentDocument;'
        '  win.addEventListener("error", (e) => errors.push("ERR: " + (e.message || e.error)));'
        '  win.addEventListener("unhandledrejection", (e) => errors.push("REJ: " + (e.reason && e.reason.message || e.reason)));'
        '  const report = {};'
        '  try {'
        '    await waitFor(() => doc.querySelectorAll("[data-unit-card]").length === 2);'
        '    report.initialTopCards = doc.querySelectorAll("[data-unit-card]").length;'
        '    doc.querySelectorAll("[data-unit-card]")[0].click();'
        '    await waitFor(() => doc.querySelectorAll("[data-edit-child]").length === 1);'
        '    report.divChildren = doc.querySelectorAll("[data-edit-child]").length;'
        '    doc.querySelector("[data-edit-child]").click();'
        '    await waitFor(() => doc.querySelector("#wue-name"));'
        '    const nameInp = doc.querySelector("#wue-name");'
        '    nameInp.value = "Updated Child WC";'
        '    doc.querySelector("#wue-btn-save").click();'
        '    await waitFor(() => doc.querySelector("#wue-stage-key")?.value === "DIV_FLOW" && doc.querySelectorAll("[data-edit-child]").length === 1);'
        '    report.afterChildSaveDivChildren = doc.querySelectorAll("[data-edit-child]").length;'
        '    report.afterChildSaveHasUpdatedName = doc.body.textContent.includes("Updated Child WC");'
        '    report.afterChildSaveUrlHasDiv = new URL(win.location.href).searchParams.get("edit") !== null;'
        '    doc.querySelector("[data-edit-child]").click();'
        '    await waitFor(() => doc.querySelector("#wue-stage-key")?.value === "WC_FLOW_CHILD");'
        '    const cancels = doc.querySelectorAll("[data-action=\\"cancel\\"]");'
        '    cancels[cancels.length - 1].click();'
        '    await waitFor(() => doc.querySelector("#wue-stage-key")?.value === "DIV_FLOW" && doc.querySelectorAll("[data-edit-child]").length === 1);'
        '    report.afterCancelDivChildren = doc.querySelectorAll("[data-edit-child]").length;'
        '    doc.querySelector("[data-edit-child]").click();'
        '    await waitFor(() => doc.querySelector("#wue-stage-key")?.value === "WC_FLOW_CHILD" && doc.querySelector("[data-action=\\"nav-parent\\"]"));'
        '    doc.querySelector("[data-action=\\"nav-parent\\"]").click();'
        '    await waitFor(() => doc.querySelector("#wue-stage-key")?.value === "DIV_FLOW" && doc.querySelectorAll("[data-edit-child]").length === 1);'
        '    report.afterNavParentDivChildren = doc.querySelectorAll("[data-edit-child]").length;'
        '    doc.querySelector("[data-edit-child]").click();'
        '    await waitFor(() => doc.querySelector("#wue-stage-key")?.value === "WC_FLOW_CHILD" && doc.querySelector("[data-action=\\"nav-root\\"]"));'
        '    doc.querySelector("[data-action=\\"nav-root\\"]").click();'
        '    await waitFor(() => doc.querySelectorAll("[data-unit-card]").length === 2);'
        '    report.afterNavRootTopCards = doc.querySelectorAll("[data-unit-card]").length;'
        '    report.afterNavRootEditParam = new URL(win.location.href).searchParams.get("edit");'
        '    doc.querySelectorAll("[data-unit-card]")[1].click();'
        '    await waitFor(() => doc.querySelector("#wue-stage-key")?.value === "WC_STANDALONE");'
        '    doc.querySelector("#wue-name").value = "Updated Standalone WC";'
        '    doc.querySelector("#wue-btn-save").click();'
        '    await waitFor(() => doc.querySelectorAll("[data-unit-card]").length === 2 && !doc.querySelector("#wue-btn-save"));'
        '    report.afterStandaloneSaveTopCards = doc.querySelectorAll("[data-unit-card]").length;'
        '    report.afterStandaloneSaveHasUpdatedName = doc.body.textContent.includes("Updated Standalone WC");'
        '    report.afterStandaloneSaveEditParam = new URL(win.location.href).searchParams.get("edit");'
        '    report.errors = errors;'
        '    report.ok = true;'
        '  } catch (err) {'
        '    report.ok = false;'
        '    report.error = String(err && err.message || err);'
        '    report.errors = errors;'
        '  }'
        '  resultEl.textContent = JSON.stringify(report);'
        '});'
        'document.body.appendChild(iframe);'
        '</script></body></html>'
    )
    return HttpResponse(html)


def _test_boot_operator_rbac_view(request):
    tok = request.GET.get('token', '')
    pu_id = request.GET.get('pu', '')
    user_json = json.dumps({
        'email': 'chrome.operator@masar.test',
        'full_name': 'Chrome Operator',
        'role': 'OPERATOR',
        'is_server_admin': False,
        'roles': [{'role': 'Operator:WC_OP', 'production_unit_id': pu_id}],
    })
    settings_url = f'/settings?pu={pu_id}'
    html = (
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>'
        '<pre id="__rbac_result">PENDING</pre>'
        '<script>'
        f'localStorage.setItem("masar_token", {json.dumps(tok)});'
        f'localStorage.setItem("masar_user", {json.dumps(user_json)});'
        'localStorage.setItem("masar_is_server_admin", "false");'
        'localStorage.setItem("masar_user_is_server_admin", "false");'
        'localStorage.setItem("masar_user_email", "chrome.operator@masar.test");'
        'localStorage.setItem("masar_user_full_name", "Chrome Operator");'
        f'localStorage.setItem("masar_user_roles", {json.dumps(json.dumps([{"role": "Operator:WC_OP", "production_unit_id": pu_id}]))});'
        'const iframe = document.createElement("iframe");'
        'iframe.style.width = "1280px"; iframe.style.height = "900px";'
        'const resultEl = document.getElementById("__rbac_result");'
        'const errors = [];'
        'const report = {};'
        'let step = 0;'
        'const waitFor = (fn, timeoutMs = 5000) => new Promise((resolve, reject) => {'
        '  const start = Date.now();'
        '  const tick = () => {'
        '    try { const v = fn(); if (v) return resolve(v); } catch (e) {}'
        '    if (Date.now() - start > timeoutMs) return reject(new Error("Timed out at step " + step));'
        '    setTimeout(tick, 30);'
        '  };'
        '  tick();'
        '});'
        'iframe.addEventListener("load", async () => {'
        '  const win = iframe.contentWindow;'
        '  const doc = iframe.contentDocument;'
        '  win.addEventListener("error", (e) => errors.push("ERR: " + (e.message || e.error)));'
        '  win.addEventListener("unhandledrejection", (e) => errors.push("REJ: " + (e.reason && e.reason.message || e.reason)));'
        '  try {'
        '    if (step === 0) {'
        '      step = 1;'
        '      await waitFor(() => {'
        '        const op = doc.getElementById("section-operator-workspace");'
        '        return op && !op.classList.contains("hidden") && doc.querySelector("[data-nav-home]");'
        '      });'
        '      report.operatorVisibleInitially = !doc.getElementById("section-operator-workspace").classList.contains("hidden");'
        '      report.adminHiddenInitially = doc.getElementById("section-admin-portal").classList.contains("hidden");'
        '      doc.querySelector("[data-nav-home]").click();'
        '      await new Promise((r) => setTimeout(r, 350));'
        '      report.adminHiddenAfterGoHome = doc.getElementById("section-admin-portal").classList.contains("hidden");'
        '      report.operatorVisibleAfterGoHome = !doc.getElementById("section-operator-workspace").classList.contains("hidden");'
        '      report.hasPuAdminTextAfterGoHome = doc.body.textContent.includes("PU Admin Portal");'
        '      step = 2;'
        f'      iframe.src = {json.dumps(settings_url)};'
        '      return;'
        '    }'
        '    if (step === 2) {'
        '      await waitFor(() => doc.body && doc.body.textContent.includes("Administrator Access Required"));'
        '      report.settingsDeniedShown = doc.body.textContent.includes("Administrator Access Required");'
        '      report.settingsTabCount = doc.querySelectorAll("[data-settings-tab]").length;'
        '      report.errors = errors;'
        '      report.ok = true;'
        '      resultEl.textContent = JSON.stringify(report);'
        '    }'
        '  } catch (err) {'
        '    report.ok = false;'
        '    report.error = String(err && err.message || err);'
        '    report.errors = errors;'
        '    resultEl.textContent = JSON.stringify(report);'
        '  }'
        '});'
        'iframe.src = "/";'
        'document.body.appendChild(iframe);'
        '</script></body></html>'
    )
    return HttpResponse(html)


class _TestUrlConf:
    urlpatterns = [
        path('__test_boot_settings__', _test_boot_settings_view),
        path('__test_boot_settings_flow__', _test_boot_settings_flow_view),
        path('__test_boot_operator_rbac__', _test_boot_operator_rbac_view),
        path('', xframe_options_sameorigin(masar_urls.serve_page('index.html')), name='root'),
        path('index.html', xframe_options_sameorigin(masar_urls.serve_page('index.html')), name='index'),
        path('settings', xframe_options_sameorigin(masar_urls.serve_page('settings.html')), name='settings_alias'),
        *masar_urls.urlpatterns,
    ]


def _find_chrome() -> str | None:
    for binary in ('google-chrome', 'chromium', 'chromium-browser'):
        path = shutil.which(binary)
        if path:
            return path
    return None


CHROME_BIN = _find_chrome()


@unittest.skipUnless(CHROME_BIN, 'Headless Chrome/Chromium not available in environment')
@override_settings(STATIC_URL='/static/')
class FrontendRuntimeSmokeTests(LiveServerTestCase):
    static_handler = _SerializedWSGIHandler
    ROUTES = [
        ('/', 'section-landing-gateway'),
        ('/about', 'contact-full-name'),
        ('/settings', 'settings-app-root'),
        ('/pipeline', 'html'),
        ('/stage', 'stage-app-root'),
        ('/stock', 'html'),
        ('/production', 'html'),
        ('/procurement', 'html'),
        ('/build', 'build-app-root'),
        ('/instructions', 'instructions-viewer-root'),
    ]

    _FATAL_ERR_RE = re.compile(
        r'(Uncaught\s+(?:SyntaxError|ReferenceError|TypeError|RangeError|URIError)'
        r'|Failed to resolve module specifier'
        r'|has been blocked by CORS policy'
        r'|/js/[^\s"]*404)',
        re.IGNORECASE,
    )

    def _render_route(self, route: str, virtual_time_budget_ms: int = 2500) -> tuple[int, str, str]:
        url = f'{self.live_server_url}{route}'
        cmd = [
            CHROME_BIN,
            '--headless=new',
            '--no-sandbox',
            '--disable-gpu',
            '--disable-dev-shm-usage',
            f'--virtual-time-budget={virtual_time_budget_ms}',
            '--enable-logging=stderr',
            '--v=0',
            '--dump-dom',
            url,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return proc.returncode, proc.stdout, proc.stderr

    def test_all_pages_boot_without_es6_or_runtime_errors(self):
        failures = []
        for route, marker in self.ROUTES:
            rc, dom, stderr = self._render_route(route)
            if rc != 0:
                failures.append(f'{route}: Chrome exited {rc}\n{stderr[:400]}')
                continue
            if marker not in dom:
                failures.append(f'{route}: expected DOM marker {marker!r} missing')
                continue
            fatal_lines = []
            for line in stderr.splitlines():
                if 'cdn.tailwindcss.com' in line or 'fonts.googleapis.com' in line or 'jsdelivr.net' in line:
                    continue
                if self._FATAL_ERR_RE.search(line):
                    fatal_lines.append(line.strip())
            if fatal_lines:
                failures.append(f'{route}: JS runtime errors:\n  ' + '\n  '.join(fatal_lines[:5]))

        self.assertEqual(failures, [], 'Headless Chrome frontend errors:\n' + '\n'.join(failures))

    @override_settings(STATIC_URL='/static/', ROOT_URLCONF=_TestUrlConf)
    def test_settings_edit_child_work_center_in_chrome(self):
        from backend.apps.identity.models import PipelineStage, ProductionUnit, TenantUser
        from backend.masar_core.domain.enums import StageRole, WorkUnitCategory
        from backend.masar_core.managers.user_manager import UserManager

        admin = TenantUser.objects.create(
            email='chrome.admin@masar.test',
            full_name='Chrome Admin',
            role='SERVER_SUPER_ADMIN',
            is_server_admin=True,
            is_active=True,
        )
        admin.set_password('StrongPass1!')
        admin.save()
        token = UserManager.create_token(admin, is_server_admin=True).token

        pu = ProductionUnit.objects.create(code='PU_CHROME', name='Chrome Test Line')
        div = PipelineStage.objects.create(
            production_unit=pu,
            stage_key='DIV_TEST',
            name='Test Division',
            unit_category=WorkUnitCategory.DIVISION,
            sequence_num=1,
        )
        child = PipelineStage.objects.create(
            production_unit=pu,
            stage_key='WC_IN_DIV',
            name='Work Center Inside Division',
            unit_category=WorkUnitCategory.WORK_CENTER,
            parent_stage_key=div.stage_key,
            stage_role=StageRole.BUILD,
            sequence_num=1,
        )

        route = f'/__test_boot_settings__?token={token}&pu={pu.id}&edit={child.id}'
        rc, dom, stderr = self._render_route(route)
        self.assertEqual(rc, 0, f'Chrome exited {rc}\n{stderr[:400]}')

        fatal_lines = [
            line.strip()
            for line in stderr.splitlines()
            if 'cdn.tailwindcss.com' not in line
            and 'fonts.googleapis.com' not in line
            and 'jsdelivr.net' not in line
            and self._FATAL_ERR_RE.search(line)
        ]
        self.assertEqual(fatal_lines, [], 'JS runtime errors on child WC edit:\n' + '\n'.join(fatal_lines[:10]))

        for expected_id in ('wue-stage-key', 'wue-role', 'wue-parent', 'wcfg-printer-enabled', 'wue-btn-save'):
            self.assertIn(f'id="{expected_id}"', dom, f'Expected #{expected_id} missing from rendered child WC editor DOM')

    @override_settings(STATIC_URL='/static/', ROOT_URLCONF=_TestUrlConf)
    def test_settings_work_center_save_cancel_and_breadcrumbs_in_chrome(self):
        from backend.apps.identity.models import PipelineStage, ProductionUnit, TenantUser
        from backend.masar_core.domain.enums import StageRole, WorkUnitCategory
        from backend.masar_core.managers.user_manager import UserManager

        # 1. Verify Cache-Control: no-cache headers for HTML shells, JS modules, and CSS
        for asset_path in ('/settings.html', '/js/pages/SettingsPage.js', '/css/style.css'):
            resp = self.client.get(asset_path)
            self.assertEqual(resp.status_code, 200, f'Expected 200 for {asset_path}')
            self.assertEqual(
                resp.get('Cache-Control'),
                'no-cache',
                f'Expected Cache-Control: no-cache on {asset_path}, got {resp.get("Cache-Control")!r}',
            )

        # 2. Seed Division + child Work Center + standalone Work Center
        admin = TenantUser.objects.create(
            email='chrome.flow@masar.test',
            full_name='Chrome Flow Admin',
            role='SERVER_SUPER_ADMIN',
            is_server_admin=True,
            is_active=True,
        )
        admin.set_password('StrongPass1!')
        admin.save()
        token = UserManager.create_token(admin, is_server_admin=True).token

        pu = ProductionUnit.objects.create(code='PU_FLOW', name='Flow Test Line')
        div = PipelineStage.objects.create(
            production_unit=pu,
            stage_key='DIV_FLOW',
            name='Flow Division',
            unit_category=WorkUnitCategory.DIVISION,
            sequence_num=1,
        )
        child = PipelineStage.objects.create(
            production_unit=pu,
            stage_key='WC_FLOW_CHILD',
            name='Initial Child WC',
            unit_category=WorkUnitCategory.WORK_CENTER,
            parent_stage_key=div.stage_key,
            stage_role=StageRole.BUILD,
            sequence_num=1,
        )
        standalone = PipelineStage.objects.create(
            production_unit=pu,
            stage_key='WC_STANDALONE',
            name='Initial Standalone WC',
            unit_category=WorkUnitCategory.WORK_CENTER,
            parent_stage_key='',
            stage_role=StageRole.GENERAL,
            sequence_num=2,
        )

        route = f'/__test_boot_settings_flow__?token={token}&pu={pu.id}'
        rc, dom, stderr = self._render_route(route, virtual_time_budget_ms=12000)
        self.assertEqual(rc, 0, f'Chrome exited {rc}\n{stderr[:400]}')

        match = re.search(r'<pre id="__flow_result">([\s\S]*?)</pre>', dom)
        self.assertIsNotNone(match, f'Missing __flow_result in DOM:\n{dom[:500]}')
        raw = (
            match.group(1)
            .replace('&quot;', '"')
            .replace('&amp;', '&')
            .replace('&lt;', '<')
            .replace('&gt;', '>')
        )
        report = json.loads(raw)
        self.assertTrue(report.get('ok'), f'Chrome flow failed: {report}')
        self.assertEqual(report.get('errors'), [], f'Unexpected JS errors: {report.get("errors")}')
        self.assertEqual(report.get('initialTopCards'), 2)
        self.assertEqual(report.get('divChildren'), 1)
        self.assertEqual(report.get('afterChildSaveDivChildren'), 1)
        self.assertTrue(report.get('afterChildSaveHasUpdatedName'))
        self.assertTrue(report.get('afterChildSaveUrlHasDiv'))
        self.assertEqual(report.get('afterCancelDivChildren'), 1)
        self.assertEqual(report.get('afterNavParentDivChildren'), 1)
        self.assertEqual(report.get('afterNavRootTopCards'), 2)
        self.assertIsNone(report.get('afterNavRootEditParam'))
        self.assertEqual(report.get('afterStandaloneSaveTopCards'), 2)
        self.assertTrue(report.get('afterStandaloneSaveHasUpdatedName'))
        self.assertIsNone(report.get('afterStandaloneSaveEditParam'))

        child.refresh_from_db()
        standalone.refresh_from_db()
        self.assertEqual(child.name, 'Updated Child WC')
        self.assertEqual(standalone.name, 'Updated Standalone WC')

    @override_settings(STATIC_URL='/static/', ROOT_URLCONF=_TestUrlConf)
    def test_operator_cannot_access_admin_portal_or_settings_in_chrome(self):
        from backend.apps.identity.models import PipelineStage, ProductionUnit, TenantUser, UserRole
        from backend.masar_core.domain.enums import StageRole, WorkUnitCategory
        from backend.masar_core.managers.user_manager import UserManager

        pu = ProductionUnit.objects.create(code='PU_RBAC', name='RBAC Test Line')
        PipelineStage.objects.create(
            production_unit=pu,
            stage_key='WC_OP',
            name='Operator Work Center',
            unit_category=WorkUnitCategory.WORK_CENTER,
            stage_role=StageRole.BUILD,
            sequence_num=1,
        )
        operator = TenantUser.objects.create(
            email='chrome.operator@masar.test',
            full_name='Chrome Operator',
            role='OPERATOR',
            is_server_admin=False,
            is_active=True,
        )
        operator.set_password('StrongPass1!')
        operator.save()
        UserRole.objects.create(user=operator, production_unit=pu, role='Operator:WC_OP')
        token = UserManager.create_token(operator, is_server_admin=False).token

        route = f'/__test_boot_operator_rbac__?token={token}&pu={pu.id}'
        rc, dom, stderr = self._render_route(route, virtual_time_budget_ms=12000)
        self.assertEqual(rc, 0, f'Chrome exited {rc}\n{stderr[:400]}')

        match = re.search(r'<pre id="__rbac_result">([\s\S]*?)</pre>', dom)
        self.assertIsNotNone(match, f'Missing __rbac_result in DOM:\n{dom[:500]}')
        raw = (
            match.group(1)
            .replace('&quot;', '"')
            .replace('&amp;', '&')
            .replace('&lt;', '<')
            .replace('&gt;', '>')
        )
        report = json.loads(raw)
        self.assertTrue(report.get('ok'), f'Chrome RBAC test failed: {report}')
        self.assertEqual(report.get('errors'), [], f'Unexpected JS errors: {report.get("errors")}')
        self.assertTrue(report.get('operatorVisibleInitially'))
        self.assertTrue(report.get('adminHiddenInitially'))
        self.assertTrue(report.get('adminHiddenAfterGoHome'))
        self.assertTrue(report.get('operatorVisibleAfterGoHome'))
        self.assertFalse(report.get('hasPuAdminTextAfterGoHome'))
        self.assertTrue(report.get('settingsDeniedShown'))
        self.assertEqual(report.get('settingsTabCount'), 0)
