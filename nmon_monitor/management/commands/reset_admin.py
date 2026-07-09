"""
Management command: reset the admin account's username and/or password.

Run whenever you need to recover access. Examples:

    # Interactive (prompts for new username + password, hidden input):
    python manage.py reset_admin

    # Non-interactive (handy for scripts):
    python manage.py reset_admin --username admin --password "NewPass123"

    # Only change the password of the existing admin:
    python manage.py reset_admin --password "NewPass123"

    # Target a specific existing user by their current username:
    python manage.py reset_admin --current admin --username newadmin --password "NewPass123"

The account is always (re)granted superuser + staff + an approved Admin
UserProfile so it can log into both the Django admin and the app.
"""
import getpass

from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from nmon_monitor.managed_models import UserProfile


class Command(BaseCommand):
    help = "Reset the admin account's username and/or password."

    def add_arguments(self, parser):
        parser.add_argument(
            '--current', default=None,
            help="Current username of the account to reset. "
                 "Defaults to the first superuser found."
        )
        parser.add_argument(
            '--username', default=None,
            help="New username. Omit to keep the current username."
        )
        parser.add_argument(
            '--password', default=None,
            help="New password. Omit to be prompted securely."
        )
        parser.add_argument(
            '--skip-validation', action='store_true',
            help="Skip Django's password strength validation."
        )

    def handle(self, *args, **opts):
        target = self._resolve_user(opts['current'])

        # ---- New username ----
        new_username = opts['username']
        if new_username is None and not opts['password']:
            # Fully interactive mode: offer to change username
            entered = input(f"New username [{target.username}]: ").strip()
            new_username = entered or None

        if new_username and new_username != target.username:
            if User.objects.filter(username=new_username).exclude(pk=target.pk).exists():
                raise CommandError(f"Username '{new_username}' is already taken.")

        # ---- New password ----
        new_password = opts['password']
        if not new_password:
            new_password = self._prompt_password()

        if not opts['skip_validation']:
            try:
                validate_password(new_password, user=target)
            except ValidationError as exc:
                raise CommandError(
                    "Password rejected by validators:\n  - "
                    + "\n  - ".join(exc.messages)
                    + "\nUse --skip-validation to override."
                )

        # ---- Apply changes ----
        old_username = target.username
        if new_username:
            target.username = new_username
        target.set_password(new_password)
        target.is_superuser = True
        target.is_staff = True
        target.is_active = True
        target.save()

        UserProfile.objects.update_or_create(
            user=target,
            defaults={'role': UserProfile.ROLE_ADMIN, 'approved': True},
        )

        renamed = f" (renamed from '{old_username}')" if new_username and new_username != old_username else ""
        self.stdout.write(self.style.SUCCESS(
            f"\nAdmin account reset successfully.\n"
            f"  Username: {target.username}{renamed}\n"
            f"  Password: updated\n"
            f"  Superuser/Staff/Approved-Admin: yes\n"
        ))

    # ------------------------------------------------------------------
    def _resolve_user(self, current):
        if current:
            try:
                return User.objects.get(username=current)
            except User.DoesNotExist:
                raise CommandError(f"No user found with username '{current}'.")

        superuser = User.objects.filter(is_superuser=True).order_by('pk').first()
        if superuser:
            return superuser

        # Fall back to an approved admin profile
        profile = (UserProfile.objects
                   .filter(role=UserProfile.ROLE_ADMIN)
                   .select_related('user')
                   .order_by('pk')
                   .first())
        if profile:
            return profile.user

        raise CommandError(
            "No admin/superuser exists. Create one first with: "
            "python manage.py init_admin"
        )

    def _prompt_password(self):
        while True:
            pw1 = getpass.getpass("New password: ")
            if not pw1:
                self.stderr.write("Password cannot be empty.")
                continue
            pw2 = getpass.getpass("Confirm new password: ")
            if pw1 != pw2:
                self.stderr.write("Passwords do not match. Try again.")
                continue
            return pw1
