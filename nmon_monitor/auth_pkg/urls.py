"""
URL routes for authentication, audit log, API keys, admin user management.
"""
from django.urls import path
from . import views as auth_views

urlpatterns = [
    # Login / register / logout
    path('login/', auth_views.login_view, name='auth-login'),
    path('logout/', auth_views.logout_view, name='auth-logout'),
    path('register/', auth_views.register_view, name='auth-register'),
    path('pending/', auth_views.pending_view, name='auth-pending'),

    # Admin: user management
    path('admin/users/', auth_views.admin_users_view, name='auth-admin-users'),
    path('admin/users/<int:user_id>/approve/', auth_views.admin_approve_user, name='auth-admin-approve'),
    path('admin/users/<int:user_id>/reject/', auth_views.admin_reject_user, name='auth-admin-reject'),
    path('admin/users/<int:user_id>/role/', auth_views.admin_change_role, name='auth-admin-role'),
    path('admin/users/<int:user_id>/delete/', auth_views.admin_delete_user, name='auth-admin-delete'),

    # Admin: audit log
    path('admin/audit/', auth_views.admin_audit_log_view, name='auth-admin-audit'),
    path('admin/audit/api/', auth_views.admin_audit_log_api, name='auth-admin-audit-api'),

    # API keys
    path('keys/', auth_views.api_keys_view, name='auth-api-keys'),
    path('keys/create/', auth_views.api_keys_create, name='auth-api-keys-create'),
    path('keys/<int:key_id>/revoke/', auth_views.api_keys_revoke, name='auth-api-keys-revoke'),
]
