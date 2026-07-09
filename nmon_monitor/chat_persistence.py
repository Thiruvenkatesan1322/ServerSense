"""
Persistent chat history backed by PostgreSQL (replaces in-memory cache).

Key responsibilities:
- Map session_id -> ChatSession row (creating on first use)
- Store user + assistant messages to ChatMessage rows
- Attach optional metadata (intent, server, metric, charts)
- Support listing per-user sessions, searching, deleting
"""
from django.utils import timezone
from django.db.models import Q

from .managed_models import ChatSession, ChatMessage


def _truncate_title(text, max_len=80):
    text = (text or '').strip().replace('\n', ' ')
    if len(text) <= max_len:
        return text
    return text[:max_len - 1] + '…'


def get_or_create_session(session_id, user, title_seed=None):
    """Return a ChatSession for (session_id, user). Creates if missing."""
    if not session_id or user is None or not user.is_authenticated:
        return None
    try:
        session, created = ChatSession.objects.get_or_create(
            session_id=session_id,
            defaults={'user': user, 'title': _truncate_title(title_seed) if title_seed else ''},
        )
        # Belt-and-suspenders: ensure user matches (different users sharing a session is rare)
        if session.user_id != user.id:
            return None
        return session
    except Exception as e:
        print(f"[chat_persistence] get_or_create_session error: {e}")
        return None


def save_user_message(session_id, user, content, metadata=None):
    """Persist a user question. Returns the ChatMessage or None."""
    session = get_or_create_session(session_id, user, title_seed=content)
    if session is None:
        return None
    if not session.title:
        session.title = _truncate_title(content)
    session.updated_at = timezone.now()
    session.save(update_fields=['title', 'updated_at'])
    try:
        return ChatMessage.objects.create(
            session=session,
            role=ChatMessage.ROLE_USER,
            content=content or '',
            metadata=metadata or {},
        )
    except Exception as e:
        print(f"[chat_persistence] save_user_message error: {e}")
        return None


def save_assistant_message(session_id, user, content, metadata=None):
    """Persist an assistant response. Returns the ChatMessage or None."""
    session = get_or_create_session(session_id, user)
    if session is None:
        return None
    session.updated_at = timezone.now()
    session.save(update_fields=['updated_at'])
    try:
        return ChatMessage.objects.create(
            session=session,
            role=ChatMessage.ROLE_ASSISTANT,
            content=content or '',
            metadata=metadata or {},
        )
    except Exception as e:
        print(f"[chat_persistence] save_assistant_message error: {e}")
        return None


def list_sessions(user, limit=50, search=None):
    """List a user's sessions, newest first. Optional keyword search across messages."""
    if user is None or not user.is_authenticated:
        return []
    qs = ChatSession.objects.filter(user=user, is_archived=False)
    if search:
        # Match against title OR any message content
        matching_sessions = ChatMessage.objects.filter(
            session__user=user,
            content__icontains=search,
        ).values_list('session_id', flat=True).distinct()
        qs = qs.filter(Q(title__icontains=search) | Q(id__in=matching_sessions))
    qs = qs.order_by('-updated_at')[:limit]

    return [{
        'id': s.id,
        'session_id': s.session_id,
        'title': s.title or s.session_id[:8],
        'created_at': s.created_at.isoformat(),
        'updated_at': s.updated_at.isoformat(),
        'message_count': s.messages.count(),
    } for s in qs]


def get_session_messages(session_id, user):
    """Get all messages for a session, oldest first."""
    if user is None or not user.is_authenticated:
        return []
    try:
        session = ChatSession.objects.get(session_id=session_id, user=user)
    except ChatSession.DoesNotExist:
        return []

    messages = session.messages.all().order_by('timestamp')
    return [{
        'id': m.id,
        'role': m.role,
        'content': m.content,
        'metadata': m.metadata,
        'timestamp': m.timestamp.isoformat(),
    } for m in messages]


def delete_session(session_id, user):
    """Delete (archive) a session for the given user."""
    if user is None or not user.is_authenticated:
        return False
    try:
        session = ChatSession.objects.get(session_id=session_id, user=user)
    except ChatSession.DoesNotExist:
        return False
    session.delete()
    return True


def cleanup_old_sessions(retention_days=30):
    """Delete sessions older than retention_days. Call from a periodic task."""
    cutoff = timezone.now() - timezone.timedelta(days=retention_days)
    count, _ = ChatSession.objects.filter(updated_at__lt=cutoff).delete()
    return count
