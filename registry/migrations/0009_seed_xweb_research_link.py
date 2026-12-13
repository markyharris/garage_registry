# Add the XWeb Forums link to the Fiat X1/9 registry's research links
# (Mark's pick, Dec 13, 2026). Same pattern as 0007: idempotent
# get_or_create keyed on registry + URL, so re-running never
# duplicates, and a registry that has since been edited in the admin
# keeps its edits (defaults only fill a new row). If the fiat-x1-9
# registry does not exist in the target database the seed silently
# does nothing — the link can be added in the admin.

from django.db import migrations

SEED_LINKS = (
    (
        "X1/9 Owners Forum — XWeb Forums",
        "https://xwebforums.com/forum/index.php",
        "The Fiat X1/9 community forum: tech help, classifieds, "
        "and events.",
        40,
    ),
)


def seed_links(apps, schema_editor):
    Registry = apps.get_model("registry", "Registry")
    ResearchLink = apps.get_model("registry", "ResearchLink")
    try:
        fiat = Registry.objects.get(slug="fiat-x1-9")
    except Registry.DoesNotExist:
        return
    for title, url, description, sort_order in SEED_LINKS:
        ResearchLink.objects.get_or_create(
            registry=fiat,
            url=url,
            defaults={
                "title": title,
                "description": description,
                "sort_order": sort_order,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("registry", "0008_alter_car_transmission"),
    ]

    operations = [
        # Reverse is a no-op on purpose: the seeded row is ordinary
        # admin-editable data once created.
        migrations.RunPython(seed_links, migrations.RunPython.noop),
    ]
