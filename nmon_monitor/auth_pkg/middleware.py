"""
Middleware:
- APIKeyAuthMiddleware: authenticates requests carrying X-API-Key header.
- AuditLogMiddleware: logs key events (login/logout, exports) automatically
  via signals; this middleware is mainly a hook for future expansion.
"""
from django.utils.deprecation import MiddlewareMixin
from django.contrib.auth import login as django_login
from django.utils import timezone


class APIKeyAuthMiddleware(MiddlewareMixin):
    """If request has X-API-Key header, authenticate the user from it.

    Allows external tools (Grafana, scripts, monitoring) to query the API
    using a long-lived expiring key instead of session cookies.
    """

    HEADER = 'HTTP_X_API_KEY'

    def process_request(self, request):
        # Skip if already authenticated via session
        if hasattr(request, 'user') and request.user.is_authenticated:
            return None

        raw_key = request.META.get(self.HEADER) or request.GET.get('api_key')
        if not raw_key:
            return None

        # Lazy import to avoid circulars at startup
        from ..managed_models import APIKey

        api_key = APIKey.verify_key(raw_key)
        if api_key is None:
            return None

        # Attach the user to the request without creating a session
        request.user = api_key.user
        request._api_key = api_key
        request._audit_username = api_key.user.username

        # Update last_used_at (best effort, don't block request)
        try:
            APIKey.objects.filter(pk=api_key.pk).update(last_used_at=timezone.now())
        except Exception:
            pass

        return None


class AuditLogMiddleware(MiddlewareMixin):
    """Marks API key requests for audit logging.

    Most audit events (login, query, export) are logged at their action
    site rather than via middleware to ensure rich context. This
    middleware simply ensures `request._audit_username` is populated for
    later log_action calls in the request lifecycle.
    """

    def process_request(self, request):
        if not hasattr(request, '_audit_username'):
            user = getattr(request, 'user', None)
            if user is not None and getattr(user, 'is_authenticated', False):
                request._audit_username = user.username
            else:
                request._audit_username = ''
        return None
