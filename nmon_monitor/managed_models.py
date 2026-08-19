"""
Managed Django models for ServerSense AI features.
These tables are created and managed by Django migrations (unlike the
unmanaged TimescaleDB metric tables in models.py).

Includes:
- UserProfile: extends User with role (admin/viewer) and approval status
- PendingRegistration: queue of users awaiting admin approval
- AuditLog: tracks user actions for compliance
- APIKey: 90-day expiring keys for external tools
- ChatSession: persistent chat conversations (replaces Django cache)
- ChatMessage: individual messages in a chat session
- Bookmark: starred/pinned chatbot responses
- UserPreference: theme preference and other per-user settings
"""
import secrets
import hashlib
from datetime import timedelta
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


# ────────────────────────────────────────────────────────────────────
# Auth / Roles
# ────────────────────────────────────────────────────────────────────

class UserProfile(models.Model):
    """Extends Django's built-in User with role and approval status."""

    ROLE_ADMIN = 'admin'
    ROLE_VIEWER = 'viewer'
    ROLE_CHOICES = [
        (ROLE_ADMIN, 'Admin'),
        (ROLE_VIEWER, 'Viewer'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_VIEWER)
    approved = models.BooleanField(default=False, help_text="Set to True after admin approval")
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='approved_profiles'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'serversense_user_profile'
        verbose_name = 'User Profile'

    def __str__(self):
        return f"{self.user.username} ({self.role})"

    @property
    def is_admin(self):
        return self.role == self.ROLE_ADMIN

    @property
    def is_viewer(self):
        return self.role == self.ROLE_VIEWER


# ────────────────────────────────────────────────────────────────────
# Audit Log
# ────────────────────────────────────────────────────────────────────

class AuditLog(models.Model):
    """Track user actions for compliance/security audit."""

    ACTION_LOGIN = 'login'
    ACTION_LOGOUT = 'logout'
    ACTION_LOGIN_FAILED = 'login_failed'
    ACTION_REGISTER = 'register'
    ACTION_APPROVE_USER = 'approve_user'
    ACTION_REJECT_USER = 'reject_user'
    ACTION_DELETE_USER = 'delete_user'
    ACTION_ROLE_CHANGE = 'role_change'
    ACTION_CHATBOT_QUERY = 'chatbot_query'
    ACTION_EXPORT_CSV = 'export_csv'
    ACTION_EXPORT_PDF = 'export_pdf'
    ACTION_API_KEY_CREATE = 'api_key_create'
    ACTION_API_KEY_DELETE = 'api_key_delete'
    ACTION_API_KEY_USED = 'api_key_used'

    ACTION_CHOICES = [
        (ACTION_LOGIN, 'Login'),
        (ACTION_LOGOUT, 'Logout'),
        (ACTION_LOGIN_FAILED, 'Login Failed'),
        (ACTION_REGISTER, 'Register'),
        (ACTION_APPROVE_USER, 'Approve User'),
        (ACTION_REJECT_USER, 'Reject User'),
        (ACTION_DELETE_USER, 'Delete User'),
        (ACTION_ROLE_CHANGE, 'Role Change'),
        (ACTION_CHATBOT_QUERY, 'Chatbot Query'),
        (ACTION_EXPORT_CSV, 'Export CSV'),
        (ACTION_EXPORT_PDF, 'Export PDF'),
        (ACTION_API_KEY_CREATE, 'API Key Created'),
        (ACTION_API_KEY_DELETE, 'API Key Deleted'),
        (ACTION_API_KEY_USED, 'API Key Used'),
    ]

    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='audit_logs')
    username = models.CharField(max_length=150, blank=True, help_text="Snapshot of username at time of action")
    action = models.CharField(max_length=50, choices=ACTION_CHOICES)
    target = models.CharField(max_length=255, blank=True, help_text="Target of action (e.g., username, server)")
    details = models.JSONField(default=dict, blank=True, help_text="Action-specific details (query text, file id, etc.)")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True)
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = 'serversense_audit_log'
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['action', '-timestamp']),
            models.Index(fields=['user', '-timestamp']),
        ]

    def __str__(self):
        return f"{self.username or 'anon'} - {self.action} @ {self.timestamp:%Y-%m-%d %H:%M}"


# ────────────────────────────────────────────────────────────────────
# API Keys
# ────────────────────────────────────────────────────────────────────

class APIKey(models.Model):
    """API key for external tools/scripts. Expires after 90 days."""

    DEFAULT_VALIDITY_DAYS = 90

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='api_keys')
    name = models.CharField(max_length=100, help_text="Friendly name for this key")
    key_hash = models.CharField(max_length=128, unique=True, db_index=True)
    key_prefix = models.CharField(max_length=12, help_text="First 8 chars of key for display")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked = models.BooleanField(default=False)

    class Meta:
        db_table = 'serversense_api_key'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username}: {self.name} ({self.key_prefix}...)"

    @classmethod
    def generate_key(cls, user, name, validity_days=DEFAULT_VALIDITY_DAYS):
        """Generate a new API key. Returns (api_key_obj, raw_key_string).
        The raw key is shown ONCE to the user; only its hash is stored.
        """
        raw_key = f"sk_{secrets.token_urlsafe(32)}"
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        obj = cls.objects.create(
            user=user,
            name=name,
            key_hash=key_hash,
            key_prefix=raw_key[:8],
            expires_at=timezone.now() + timedelta(days=validity_days),
        )
        return obj, raw_key

    @classmethod
    def verify_key(cls, raw_key):
        """Verify a raw key. Returns the APIKey obj if valid, else None."""
        if not raw_key:
            return None
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        try:
            obj = cls.objects.select_related('user').get(key_hash=key_hash)
        except cls.DoesNotExist:
            return None
        if obj.revoked:
            return None
        if obj.expires_at < timezone.now():
            return None
        return obj

    @property
    def is_expired(self):
        return self.expires_at < timezone.now()

    @property
    def is_active(self):
        return not self.revoked and not self.is_expired


# ────────────────────────────────────────────────────────────────────
# Chat History (replaces Django cache for persistence)
# ────────────────────────────────────────────────────────────────────

class ChatSession(models.Model):
    """A conversation session. Replaces in-memory Django cache."""

    session_id = models.CharField(max_length=64, unique=True, db_index=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='chat_sessions')
    title = models.CharField(max_length=255, blank=True, help_text="Auto-generated from first question")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_archived = models.BooleanField(default=False)

    class Meta:
        db_table = 'serversense_chat_session'
        ordering = ['-updated_at']
        indexes = [
            models.Index(fields=['user', '-updated_at']),
        ]

    def __str__(self):
        return f"{self.user.username}: {self.title or self.session_id[:8]}"


class ChatMessage(models.Model):
    """Individual message in a chat session."""

    ROLE_USER = 'user'
    ROLE_ASSISTANT = 'assistant'
    ROLE_CHOICES = [(ROLE_USER, 'User'), (ROLE_ASSISTANT, 'Assistant')]

    session = models.ForeignKey(ChatSession, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    content = models.TextField()
    metadata = models.JSONField(default=dict, blank=True, help_text="intent, server, metric, charts, etc.")
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = 'serversense_chat_message'
        ordering = ['timestamp']
        indexes = [
            models.Index(fields=['session', 'timestamp']),
        ]

    def __str__(self):
        return f"{self.role}: {self.content[:60]}"


# ────────────────────────────────────────────────────────────────────
# Bookmarks
# ────────────────────────────────────────────────────────────────────

class Bookmark(models.Model):
    """User-pinned chatbot response."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='bookmarks')
    message = models.ForeignKey(ChatMessage, on_delete=models.CASCADE, related_name='bookmarks')
    note = models.CharField(max_length=255, blank=True, help_text="Optional user note")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'serversense_bookmark'
        ordering = ['-created_at']
        unique_together = [('user', 'message')]

    def __str__(self):
        return f"{self.user.username} ★ msg#{self.message_id}"


# ────────────────────────────────────────────────────────────────────
# Operator Feedback
# ────────────────────────────────────────────────────────────────────

class OperatorFeedback(models.Model):
    """Human feedback on an assistant answer, retrieved match, or playbook."""

    RATING_HELPFUL = 'helpful'
    RATING_NOT_HELPFUL = 'not_helpful'
    RATING_CORRECT_INCIDENT = 'correct_incident'
    RATING_WRONG_MATCH = 'wrong_match'
    RATING_RESOLUTION_WORKED = 'resolution_worked'
    RATING_RESOLUTION_FAILED = 'resolution_failed'
    RATING_CHOICES = [
        (RATING_HELPFUL, 'Helpful'),
        (RATING_NOT_HELPFUL, 'Not Helpful'),
        (RATING_CORRECT_INCIDENT, 'Correct Incident'),
        (RATING_WRONG_MATCH, 'Wrong Match'),
        (RATING_RESOLUTION_WORKED, 'Resolution Worked'),
        (RATING_RESOLUTION_FAILED, 'Resolution Failed'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='operator_feedback')
    message = models.ForeignKey(
        ChatMessage, null=True, blank=True, on_delete=models.CASCADE,
        related_name='operator_feedback'
    )
    rating = models.CharField(max_length=32, choices=RATING_CHOICES)
    comment = models.CharField(max_length=500, blank=True)
    context = models.JSONField(
        default=dict, blank=True,
        help_text='Retrieved vector ids, incident type, playbook, server, and metric context.'
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'serversense_operator_feedback'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['rating', '-created_at']),
            models.Index(fields=['user', '-created_at']),
        ]

    def __str__(self):
        return f"{self.user.username}: {self.rating}"


class TicketAgentRun(models.Model):
    """Durable state for a governed LangGraph ticket investigation."""

    STATUS_RUNNING = 'running'
    STATUS_AWAITING_APPROVAL = 'awaiting_approval'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_FAILED = 'failed'
    STATUS_NO_ISSUE = 'no_issue'
    STATUS_RESOLVED = 'resolved'
    STATUS_ESCALATED = 'escalated'
    STATUS_CHOICES = [
        (STATUS_RUNNING, 'Running'),
        (STATUS_AWAITING_APPROVAL, 'Awaiting Approval'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED, 'Rejected'),
        (STATUS_FAILED, 'Failed'),
        (STATUS_NO_ISSUE, 'No Issue'),
        (STATUS_RESOLVED, 'Resolved'),
        (STATUS_ESCALATED, 'Escalated'),
    ]

    run_id = models.CharField(max_length=64, unique=True, db_index=True)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='ticket_agent_runs'
    )
    session = models.ForeignKey(
        ChatSession, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='ticket_agent_runs'
    )
    ticket_text = models.TextField()
    status = models.CharField(
        max_length=32, choices=STATUS_CHOICES, default=STATUS_RUNNING,
        db_index=True,
    )
    state = models.JSONField(default=dict, blank=True)
    proposed_action = models.JSONField(default=dict, blank=True)
    decision_comment = models.CharField(max_length=500, blank=True)
    decided_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='ticket_agent_decisions'
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'serversense_ticket_agent_run'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at']),
            models.Index(fields=['status', '-updated_at']),
        ]

    def __str__(self):
        return f"{self.run_id}: {self.status}"


# ────────────────────────────────────────────────────────────────────
# User Preferences (theme, etc.)
# ────────────────────────────────────────────────────────────────────

class UserPreference(models.Model):
    """Per-user UI preferences."""

    THEME_AUTO = 'auto'
    THEME_LIGHT = 'light'
    THEME_DARK = 'dark'
    THEME_CHOICES = [
        (THEME_AUTO, 'Follow OS'),
        (THEME_LIGHT, 'Light'),
        (THEME_DARK, 'Dark'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='preferences')
    theme = models.CharField(max_length=10, choices=THEME_CHOICES, default=THEME_AUTO)
    sidebar_collapsed = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'serversense_user_preference'

    def __str__(self):
        return f"{self.user.username} prefs (theme={self.theme})"
