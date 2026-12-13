from .models import Registry


def all_registries(request):
    """Every registry, for the site menu shown on pages that have no
    single registry in context (home, My cars, moderation, account
    pages) — see base.html."""
    return {"all_registries": Registry.objects.all().order_by("name")}
