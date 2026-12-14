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
        # Deliberately NOT the stock recipe: it folds in last_login,
        # which is right for a password-reset link (it should die
        # once used) but wrong here. A verification link is minted at
        # signup, and the sign-in that usually follows — often before
        # the email is even opened — changes last_login and kills the
        # link. Jim Decker hit exactly that on Dec 14, 2026: his
        # first link reported itself expired, while the resend,
        # minted after his sign-in, worked. Password changes still
        # invalidate outstanding links, the timestamp still expires
        # them, and the verified flag still makes a used link
        # un-replayable.
        return (
            f"{user.pk}|{user.password}|{timestamp}"
            f"|{user.email}|{verified}"
        )


email_verification_token = EmailVerificationTokenGenerator()
