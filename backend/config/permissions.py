from rest_framework import authentication, exceptions, permissions


class _DevBypassPrincipal:
    """Lightweight principal used strictly when AUTH_BYPASS_ENABLED=True."""
    id = None
    email = 'dev-bypass@masar.local'
    full_name = 'Dev Bypass Admin'
    is_active = True
    is_server_admin = True
    is_authenticated = True


class MasarRequestAuthentication(authentication.BaseAuthentication):
    """Bridges MasarAuthMiddleware request attributes into DRF authentication."""

    def authenticate(self, request):
        django_req = getattr(request, '_request', request)
        auth_mode = getattr(django_req, 'auth_mode', 'none')
        if auth_mode == 'invalid-token':
            raise exceptions.AuthenticationFailed('Invalid, expired, or revoked authentication token.')
        if getattr(django_req, 'is_authenticated', False):
            user = getattr(django_req, 'current_user', None) or _DevBypassPrincipal()
            return (user, auth_mode)
        return None

    def authenticate_header(self, request):
        return 'Bearer realm="masar-api"'


class IsMasarAuthenticated(permissions.BasePermission):
    """Requires a valid authenticated Masar session (or active dev-bypass in dev mode)."""

    def has_permission(self, request, view):
        django_req = getattr(request, '_request', request)
        return bool(getattr(django_req, 'is_authenticated', False))


class IsMasarServerAdmin(permissions.BasePermission):
    """Requires Server Super Admin privilege."""

    def has_permission(self, request, view):
        django_req = getattr(request, '_request', request)
        return bool(
            getattr(django_req, 'is_authenticated', False)
            and getattr(django_req, 'is_server_admin', False)
        )
