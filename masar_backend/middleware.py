from django.conf import settings

class MasarAuthMiddleware:
    """Enterprise security and authentication middleware for Masar REST API.
    Supports OIDC Bearer tokens, API Tokens, and Developer Bypass mode.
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
                from identity.models import ApiToken
                token_obj = ApiToken.objects.select_related('user').filter(token=token_str).first()
                if (
                    token_obj
                    and token_obj.user
                    and token_obj.user.is_active
                    and (token_obj.is_server_admin or token_obj.user.is_server_admin or token_obj.user.roles.exists())
                ):
                    request.is_authenticated = True
                    request.current_user = token_obj.user
                    request.is_server_admin = bool(token_obj.is_server_admin or token_obj.user.is_server_admin)
                    request.auth_mode = 'bearer-token'
                else:
                    # Explicit Bearer token was provided but is invalid, revoked, or belongs to a removed/inactive user.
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
        elif bypass_token == settings.AUTH_BYPASS_MASTER_TOKEN or settings.AUTH_BYPASS_ENABLED:
            request.is_authenticated = True
            request.is_server_admin = True
            request.auth_mode = 'dev-bypass'

        response = self.get_response(request)
        response['X-Auth-Mode'] = request.auth_mode
        return response
