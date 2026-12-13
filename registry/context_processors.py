from .models import Registry


def all_registries(request):
    """Every registry, for the site menu shown on pages that have no
    single registry in context (home, My cars, moderation, account
    pages) — see base.html. Also `show_all_registries`: the "All
    registries" link is an admin shortcut, shown only to staff,
    superusers and users who moderate a registry (the same rule as
    the car list's back link)."""
    user = getattr(request, "user", None)
    show_all = bool(
        user is not None
        and user.is_authenticated
        and (
            user.is_superuser
            or user.is_staff
            or user.moderated_registries.exists()
        )
    )
    return {
        "all_registries": Registry.objects.all().order_by("name"),
        "show_all_registries": show_all,
    }
