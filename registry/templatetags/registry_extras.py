"""Template filters for the registry app."""
from django import template

register = template.Library()


@register.filter(name="can_moderate")
def can_moderate(registry, user):
    """Usage: `{% if registry|can_moderate:user %}`.

    True when the signed-in user counts as a moderator of the
    registry — the rule itself lives in `Registry.can_moderate`;
    this filter exists only because templates cannot call model
    methods that take arguments.
    """
    return registry.can_moderate(user)
