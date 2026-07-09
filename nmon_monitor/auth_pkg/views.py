"""
Authentication views: login, logout, register, pending approval, admin user mgmt.
"""
import json
import re
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.utils import timezone

from ..managed_models import UserProfile, AuditLog, APIKey, UserPreference
from .audit import log_action
from .decorators import admin_required, login_required


USERNAME_RE = re.compile(r'^[a-zA-Z0-9_.-]{3,30}$')


# ────────────────────────────────────────────────────────────────────
# Login / Logout
# ────────────────────────────────────────────────────────────────────

def login_view(request):
    """Render login page or process login form."""
    if request.user.is_authenticated:
        return redirect('/')

    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        next_url = request.POST.get('next') or '/'

        user = authenticate(request, username=username, password=password)

        if user is None:
            log_action(request, AuditLog.ACTION_LOGIN_FAILED, target=username,
                       details={'reason': 'invalid_credentials'})
            return render(request, 'auth/login.html', {
                'error': 'Invalid username or password.',
                'username': username,
                'next': next_url,
            })

        # Check approval status
        profile = getattr(user, 'profile', None)
        if profile and not profile.approved and not user.is_superuser:
            log_action(request, AuditLog.ACTION_LOGIN_FAILED, target=username,
                       details={'reason': 'pending_approval'}, user=user)
            return render(request, 'auth/login.html', {
                'error': 'Your account is pending admin approval.',
                'username': username,
            })

        auth_login(request, user)
        log_action(request, AuditLog.ACTION_LOGIN, target=username, user=user)

        # Redirect safely
        if next_url and next_url.startswith('/') and not next_url.startswith('//'):
            return redirect(next_url)
        return redirect('/')

    next_url = request.GET.get('next', '/')
    return render(request, 'auth/login.html', {'next': next_url})


def logout_view(request):
    """Log out the current user."""
    if request.user.is_authenticated:
        log_action(request, AuditLog.ACTION_LOGOUT, target=request.user.username)
    auth_logout(request)
    return redirect('/auth/login/')


# ────────────────────────────────────────────────────────────────────
# Registration
# ────────────────────────────────────────────────────────────────────

def register_view(request):
    """Self-registration page. Account is created but inactive until admin approves."""
    if request.user.is_authenticated:
        return redirect('/')

    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        email = (request.POST.get('email') or '').strip()
        password = request.POST.get('password') or ''
        password2 = request.POST.get('password2') or ''
        first_name = (request.POST.get('first_name') or '').strip()
        last_name = (request.POST.get('last_name') or '').strip()

        errors = []

        if not USERNAME_RE.match(username):
            errors.append('Username must be 3-30 chars (letters, digits, _, ., -).')

        if User.objects.filter(username=username).exists():
            errors.append('That username is already taken.')

        if email and User.objects.filter(email=email).exists():
            errors.append('That email is already registered.')

        if password != password2:
            errors.append('Passwords do not match.')

        if not errors:
            try:
                validate_password(password)
            except ValidationError as ve:
                errors.extend(ve.messages)

        if errors:
            return render(request, 'auth/register.html', {
                'errors': errors,
                'username': username,
                'email': email,
                'first_name': first_name,
                'last_name': last_name,
            })

        # Create user (inactive until approved? we use profile.approved instead so admin can still see them)
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
        )
        # Create profile (default role=viewer, approved=False)
        UserProfile.objects.create(user=user, role=UserProfile.ROLE_VIEWER, approved=False)

        log_action(request, AuditLog.ACTION_REGISTER, target=username, user=user)

        return render(request, 'auth/register_success.html', {'username': username})

    return render(request, 'auth/register.html')


def pending_view(request):
    """Shown to logged-in users whose account isn't approved yet."""
    return render(request, 'auth/pending.html', {
        'username': request.user.username if request.user.is_authenticated else '',
    })


# ────────────────────────────────────────────────────────────────────
# Admin: user management
# ────────────────────────────────────────────────────────────────────

@admin_required
def admin_users_view(request):
    """Admin page: pending users + all users + audit log."""
    pending = UserProfile.objects.filter(approved=False).select_related('user').order_by('-created_at')
    all_users = UserProfile.objects.filter(approved=True).select_related('user').order_by('-created_at')

    return render(request, 'auth/admin_users.html', {
        'pending_users': pending,
        'all_users': all_users,
    })


@admin_required
@csrf_exempt
@require_http_methods(['POST'])
def admin_approve_user(request, user_id):
    """Approve a pending user."""
    try:
        profile = UserProfile.objects.select_related('user').get(user_id=user_id)
    except UserProfile.DoesNotExist:
        return JsonResponse({'error': 'User not found'}, status=404)

    profile.approved = True
    profile.approved_at = timezone.now()
    profile.approved_by = request.user
    profile.save()

    log_action(request, AuditLog.ACTION_APPROVE_USER, target=profile.user.username)
    return JsonResponse({'success': True, 'username': profile.user.username})


@admin_required
@csrf_exempt
@require_http_methods(['POST'])
def admin_reject_user(request, user_id):
    """Reject a pending user (deletes the User and Profile)."""
    try:
        profile = UserProfile.objects.select_related('user').get(user_id=user_id)
    except UserProfile.DoesNotExist:
        return JsonResponse({'error': 'User not found'}, status=404)

    if profile.approved:
        return JsonResponse({'error': 'User is already approved; use delete instead'}, status=400)

    username = profile.user.username
    profile.user.delete()  # cascades to profile

    log_action(request, AuditLog.ACTION_REJECT_USER, target=username)
    return JsonResponse({'success': True})


@admin_required
@csrf_exempt
@require_http_methods(['POST'])
def admin_change_role(request, user_id):
    """Change a user's role."""
    try:
        body = json.loads(request.body or b'{}')
    except Exception:
        body = {}
    new_role = body.get('role')
    if new_role not in (UserProfile.ROLE_ADMIN, UserProfile.ROLE_VIEWER):
        return JsonResponse({'error': 'Invalid role'}, status=400)

    try:
        profile = UserProfile.objects.select_related('user').get(user_id=user_id)
    except UserProfile.DoesNotExist:
        return JsonResponse({'error': 'User not found'}, status=404)

    old_role = profile.role
    profile.role = new_role
    profile.save()

    log_action(request, AuditLog.ACTION_ROLE_CHANGE, target=profile.user.username,
               details={'from': old_role, 'to': new_role})
    return JsonResponse({'success': True})


@admin_required
@csrf_exempt
@require_http_methods(['POST'])
def admin_delete_user(request, user_id):
    """Delete a user (cannot delete yourself)."""
    if user_id == request.user.id:
        return JsonResponse({'error': 'Cannot delete yourself'}, status=400)

    try:
        u = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        return JsonResponse({'error': 'User not found'}, status=404)

    username = u.username
    u.delete()
    log_action(request, AuditLog.ACTION_DELETE_USER, target=username)
    return JsonResponse({'success': True})


# ────────────────────────────────────────────────────────────────────
# Admin: audit log viewer
# ────────────────────────────────────────────────────────────────────

@admin_required
def admin_audit_log_view(request):
    """Render audit log page."""
    return render(request, 'auth/admin_audit.html')


@admin_required
def admin_audit_log_api(request):
    """Return audit log entries as JSON, with optional filters."""
    qs = AuditLog.objects.all().select_related('user')

    action_filter = request.GET.get('action')
    if action_filter:
        qs = qs.filter(action=action_filter)

    user_filter = request.GET.get('username')
    if user_filter:
        qs = qs.filter(username__icontains=user_filter)

    limit = int(request.GET.get('limit', 200))
    limit = max(1, min(limit, 1000))

    rows = []
    for log in qs[:limit]:
        rows.append({
            'id': log.id,
            'username': log.username or 'anonymous',
            'action': log.action,
            'action_display': log.get_action_display(),
            'target': log.target,
            'details': log.details,
            'ip': log.ip_address,
            'timestamp': log.timestamp.isoformat(),
        })

    return JsonResponse({'logs': rows, 'count': len(rows)})


# ────────────────────────────────────────────────────────────────────
# API Key management
# ────────────────────────────────────────────────────────────────────

@login_required
def api_keys_view(request):
    """User's API keys page (also accessible to viewers for their own keys)."""
    keys = APIKey.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'auth/api_keys.html', {'keys': keys})


@login_required
@csrf_exempt
@require_http_methods(['POST'])
def api_keys_create(request):
    """Create a new API key. Returns the raw key ONCE."""
    try:
        body = json.loads(request.body or b'{}')
    except Exception:
        body = {}
    name = (body.get('name') or '').strip()[:100]
    if not name:
        return JsonResponse({'error': 'Name is required'}, status=400)

    obj, raw_key = APIKey.generate_key(user=request.user, name=name)
    log_action(request, AuditLog.ACTION_API_KEY_CREATE, target=name,
               details={'key_id': obj.id, 'expires_at': obj.expires_at.isoformat()})

    return JsonResponse({
        'success': True,
        'id': obj.id,
        'name': obj.name,
        'key': raw_key,  # SHOWN ONCE
        'prefix': obj.key_prefix,
        'expires_at': obj.expires_at.isoformat(),
        'message': 'Save this key now; it will not be shown again.',
    })


@login_required
@csrf_exempt
@require_http_methods(['POST'])
def api_keys_revoke(request, key_id):
    """Revoke (delete) an API key."""
    try:
        obj = APIKey.objects.get(id=key_id, user=request.user)
    except APIKey.DoesNotExist:
        return JsonResponse({'error': 'Key not found'}, status=404)

    name = obj.name
    obj.delete()
    log_action(request, AuditLog.ACTION_API_KEY_DELETE, target=name,
               details={'key_id': key_id})
    return JsonResponse({'success': True})
