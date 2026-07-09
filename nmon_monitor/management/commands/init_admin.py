"""
Management command: create the initial admin user if none exists.

Run automatically after migrations. Usage:
    python manage.py init_admin
    python manage.py init_admin --username admin --password Admin123 --email admin@example.com
"""
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from nmon_monitor.managed_models import UserProfile


class Command(BaseCommand):
    help = "Create the first admin user if no admin exists."

    def add_arguments(self, parser):
        parser.add_argument('--username', default='admin')
        parser.add_argument('--password', default='ServerSense2026')
        parser.add_argument('--email', default='admin@serversense.local')
        parser.add_argument('--force', action='store_true', help='Recreate even if admin exists')

    def handle(self, *args, **opts):
        username = opts['username']
        password = opts['password']
        email = opts['email']
        force = opts['force']

        # Check if any admin exists
        existing_admins = UserProfile.objects.filter(role=UserProfile.ROLE_ADMIN, approved=True).count()
        existing_superusers = User.objects.filter(is_superuser=True).count()

        if existing_admins > 0 or existing_superusers > 0:
            if not force:
                self.stdout.write(self.style.WARNING(
                    f"Admin already exists ({existing_admins} approved admins, "
                    f"{existing_superusers} superusers). Use --force to create another."
                ))
                return

        if User.objects.filter(username=username).exists():
            if force:
                User.objects.filter(username=username).delete()
                self.stdout.write(f"Deleted existing user '{username}'")
            else:
                self.stdout.write(self.style.ERROR(f"User '{username}' already exists. Use --force."))
                return

        user = User.objects.create_superuser(
            username=username,
            email=email,
            password=password,
        )
        # Signal already created profile; ensure it's admin + approved
        UserProfile.objects.filter(user=user).update(
            role=UserProfile.ROLE_ADMIN,
            approved=True,
        )

        self.stdout.write(self.style.SUCCESS(
            f"\n✓ Admin user created!\n"
            f"  Username: {username}\n"
            f"  Password: {password}\n"
            f"  Login at: /auth/login/\n"
            f"  Admin panel at: /auth/admin/users/\n"
            f"\n⚠ Change this password after first login.\n"
        ))
