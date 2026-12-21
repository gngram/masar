import json
import re

from django.conf import settings
from django.utils import timezone

_PU_PATH_RE = re.compile(r'/production-units/([0-9a-fA-F-]{36})(?:/|$)')


class PuDatabaseContextMiddleware:
    """Resolves the active Production Unit for the request and binds its isolated SQLite DB alias.

    Checks URL path (`/production-units/<pu_id>/`), query string (`pu_id`/`pu`),
    and JSON body (`pu_id`/`production_unit_id`). Always resets context in `finally:`.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def _extract_pu_id(request) -> str:
        m = _PU_PATH_RE.search(request.path_info or '')
        if m:
            return m.group(1)
        qp = request.GET.get('pu_id') or request.GET.get('pu')
        if qp:
            return str(qp).strip()
        if request.method in ('POST', 'PUT', 'PATCH'):
            ctype = (request.META.get('CONTENT_TYPE') or '').lower()
            if 'application/json' in ctype:
                try:
                    raw = request.body
                    if raw:
                        data = json.loads(raw.decode('utf-8'))
                        if isinstance(data, dict):
                            val = data.get('pu_id') or data.get('production_unit_id')
                            if val:
                                return str(val).strip()
                except Exception:
                    pass
        return ''

    def __call__(self, request):
        from backend.masar_core.managers.database_manager import DatabaseManager
        from backend.masar_core.managers.pu_db_context import PuDbContext

        pu_id = self._extract_pu_id(request)
        if not pu_id:
            return self.get_response(request)

        alias = DatabaseManager.resolve_pu_alias_by_id(pu_id)
        if not alias:
            return self.get_response(request)

        with PuDbContext.use(alias, pu_id=pu_id):
            return self.get_response(request)


class MasarAuthMiddleware:
    """Enterprise security and authentication middleware for Masar REST API.
    Supports Bearer API tokens (with optional expiry) and opt-in Developer Bypass mode.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Attach defaults
        request.is_authenticated = False
        request.is_server_admin = False
        request.auth_mode = 'none'
        request.current_user = None

        bypass_token = request.headers.get('X-Bypass-Token') or request.META.get('HTTP_X_BYPASS_TOKEN')
        auth_header = request.headers.get('Authorization') or request.META.get('HTTP_AUTHORIZATION')

        if auth_header and auth_header.startswith('Bearer '):
            token_str = auth_header[7:].strip()
            try:
                from backend.apps.identity.models import ApiToken
                token_obj = ApiToken.objects.select_related('user').filter(token=token_str).first()
                is_expired = bool(
                    token_obj
                    and getattr(token_obj, 'expires_at', None)
                    and token_obj.expires_at <= timezone.now()
                )
                if (
                    token_obj
                    and not is_expired
                    and token_obj.user
                    and token_obj.user.is_active
                    and (token_obj.is_server_admin or token_obj.user.is_server_admin or token_obj.user.roles.exists())
                ):
                    request.is_authenticated = True
                    request.current_user = token_obj.user
                    request.is_server_admin = bool(token_obj.is_server_admin or token_obj.user.is_server_admin)
                    request.auth_mode = 'bearer-token'
                else:
                    # Explicit Bearer token was provided but is invalid, expired, revoked, or belongs to an inactive user.
                    # Never fall back to dev-bypass when an explicit Bearer token fails validation.
                    request.is_authenticated = False
                    request.current_user = None
                    request.is_server_admin = False
                    request.auth_mode = 'invalid-token'
            except Exception:
                request.is_authenticated = False
                request.current_user = None
                request.is_server_admin = False
                request.auth_mode = 'invalid-token'
        elif settings.AUTH_BYPASS_ENABLED:
            # Dev bypass is strictly gated on settings.AUTH_BYPASS_ENABLED.
            # If an explicit X-Bypass-Token header is supplied, verify it matches.
            if not bypass_token or bypass_token == settings.AUTH_BYPASS_MASTER_TOKEN:
                request.is_authenticated = True
                request.is_server_admin = True
                request.auth_mode = 'dev-bypass'

        response = self.get_response(request)
        response['X-Auth-Mode'] = request.auth_mode
        return response
