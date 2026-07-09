"""
Signals for ServerSense:
- Auto-create UserProfile + UserPreference for new users.
- Superusers are auto-approved with admin role.
"""
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth.models import User
from django.utils import timezone

from .managed_models import UserProfile, UserPreference


@receiver(post_save, sender=User)
def create_user_extras(sender, instance, created, **kwargs):
    """Ensure every User has a UserProfile and UserPreference."""
    if not created:
        return

    role = UserProfile.ROLE_ADMIN if instance.is_superuser else UserProfile.ROLE_VIEWER
    approved = bool(instance.is_superuser)
    approved_at = timezone.now() if approved else None

    UserProfile.objects.get_or_create(
        user=instance,
        defaults={
            'role': role,
            'approved': approved,
            'approved_at': approved_at,
        },
    )
    UserPreference.objects.get_or_create(user=instance)
