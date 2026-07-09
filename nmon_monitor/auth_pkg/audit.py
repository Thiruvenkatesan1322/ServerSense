"""
Audit log helper functions.
"""
from ..managed_models import AuditLog


def log_action(request, action, target='', details=None, user=None):
    """Record an audit log entry. Safe to call without auth.

    Args:
        request: Django HttpRequest (optional, for IP/UA capture). Can be None.
        action: One of AuditLog.ACTION_* constants.
        target: Target identifier (username, file id, server name, etc.).
        details: Dict of action-specific details.
        user: Override user (e.g., for actions taken on behalf of another user).
    """
    if user is None and request is not None:
        user = getattr(request, 'user', None)
        if user is not None and not user.is_authenticated:
            user = None

    username = ''
    if user is not None:
        username = user.username
    elif request is not None and hasattr(request, '_audit_username'):
        username = request._audit_username

    ip = ''
    ua = ''
    if request is not None:
        ip = _client_ip(request) or ''
        ua = (request.META.get('HTTP_USER_AGENT') or '')[:512]

    try:
        AuditLog.objects.create(
            user=user,
            username=username,
            action=action,
            target=target or '',
            details=details or {},
            ip_address=ip or None,
            user_agent=ua,
        )
    except Exception as e:
        # Audit logging must never break the request flow
        print(f"[audit] failed to log action {action}: {e}")


def _client_ip(request):
    """Extract real client IP, considering reverse proxies."""
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')
