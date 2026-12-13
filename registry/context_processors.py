from .models import Registry


def all_registries(request):
    """Navigation context for base.html's single, site-wide menu.

    `menu_registry` is the registry the menu points at: the one in
    the page's URL when there is one, otherwise the first registry —
    so the menu is identical on every page. `show_all_registries`:
    the "All registries" link is an admin shortcut, shown only to
    staff, superusers and users who moderate a registry (the same
    rule as the car list's back link)."""
    registries = Registry.objects.all().order_by("name")
    menu_registry = None
    resolver = getattr(request, "resolver_match", None)
    slug = (resolver.kwargs or {}).get("slug") if resolver else None
    if slug:
        menu_registry = registries.filter(slug=slug).first()
    if menu_registry is None:
        menu_registry = registries.first()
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
        "all_registries": registries,
        "menu_registry": menu_registry,
        "show_all_registries": show_all,
    }
