"""
Custom password validator: requires at least 1 uppercase letter and 1 digit.
"""
import re
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


class UppercaseAndDigitValidator:
    """Password must contain at least one uppercase letter and one digit."""

    def validate(self, password, user=None):
        if not re.search(r'[A-Z]', password):
            raise ValidationError(
                _("Password must contain at least one uppercase letter."),
                code='password_no_upper',
            )
        if not re.search(r'\d', password):
            raise ValidationError(
                _("Password must contain at least one digit."),
                code='password_no_digit',
            )

    def get_help_text(self):
        return _("Your password must contain at least one uppercase letter and one digit.")
