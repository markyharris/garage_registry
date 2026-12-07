from django.apps import AppConfig


class RegistryConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'registry'

    def ready(self):
        # Every account gets an AccountProfile (email-verification
        # state) at creation time.
        from django.contrib.auth import get_user_model
        from django.db.models.signals import post_save

        from .models import AccountProfile

        def _create_profile(sender, instance, created, **kwargs):
            if created:
                AccountProfile.objects.get_or_create(user=instance)

        post_save.connect(_create_profile, sender=get_user_model())
