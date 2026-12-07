"""Email-verification tokens.

Built on Django's password-reset token machinery (signed, timestamped,
time-limited), with the account's verification state folded into the
hash — so a link stops working the moment the address is verified,
and can't be replayed.
"""

from django.contrib.auth.tokens import PasswordResetTokenGenerator


class EmailVerificationTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        profile = getattr(user, "profile", None)
        verified = profile.email_verified if profile is not None else False
        return (
            f"{super()._make_hash_value(user, timestamp)}"
            f"|{user.email}|{verified}"
        )


email_verification_token = EmailVerificationTokenGenerator()
