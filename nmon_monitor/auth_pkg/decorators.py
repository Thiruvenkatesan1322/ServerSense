"""
Authorization decorators for ServerSense.
"""
from functools import wraps
from django.http import JsonResponse
from django.shortcuts import redirect
from django.contrib.auth.decorators import login_required as django_login_required


def _is_api_request(request):
    """Heuristic: API requests get JSON 401, browser requests get redirect."""
    path = request.path or ''
    if path.startswith('/api/'):
        return True
    accept = request.META.get('HTTP_ACCEPT', '')
    if 'application/json' in accept and 'text/html' not in accept:
        return True
    if request.META.get('HTTP_X_REQUESTED_WITH') == 'XMLHttpRequest':
        return True
    return False


def login_required(view_func):
    """Login required, but return JSON 401 for API endpoints."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            if _is_api_request(request):
                return JsonResponse(
                    {'error': 'Authentication required', 'login_url': '/auth/login/'},
                    status=401,
                )
            return redirect(f'/auth/login/?next={request.path}')

        # Check approval status (admins are always approved)
        profile = getattr(request.user, 'profile', None)
        if profile and not profile.approved and not request.user.is_superuser:
            if _is_api_request(request):
                return JsonResponse(
                    {'error': 'Account pending approval'},
                    status=403,
                )
            return redirect('/auth/pending/')

        return view_func(request, *args, **kwargs)
    return wrapper


def admin_required(view_func):
    """Require admin role (or superuser)."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            if _is_api_request(request):
                return JsonResponse({'error': 'Authentication required'}, status=401)
            return redirect(f'/auth/login/?next={request.path}')

        is_admin = request.user.is_superuser or (
            hasattr(request.user, 'profile') and request.user.profile.role == 'admin'
        )
        if not is_admin:
            if _is_api_request(request):
                return JsonResponse({'error': 'Admin access required'}, status=403)
            return redirect('/')

        return view_func(request, *args, **kwargs)
    return wrapper
