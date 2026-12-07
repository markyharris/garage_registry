# Seed the Fiat X1/9 registry's first research links (Mark's picks,
# Dec 7, 2026). Idempotent: get_or_create keyed on registry + URL, so
# re-running never duplicates, and a registry that has since been
# edited in the admin keeps its edits (defaults only fill a new row).
# If the fiat-x1-9 registry does not exist in the target database the
# seed silently does nothing — the links can be added in the admin.

from django.db import migrations

SEED_LINKS = (
    (
        "Shipping Calculator — The Daily Vroom",
        "https://thedailyvroom.com/shipping-calculator",
        "Estimate what it costs to ship a car.",
        10,
    ),
    (
        "Market Check — Go Ask Sam",
        "https://goasksam.com/market-check",
        "Check current market values.",
        20,
    ),
    (
        "Fiat X1/9 on Bring a Trailer",
        "https://bringatrailer.com/fiat/x19/",
        "Fiat X1/9 listings and auction results on Bring a Trailer.",
        30,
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
        ("registry", "0006_researchlink"),
    ]

    operations = [
        # Reverse is a no-op on purpose: the seeded rows are ordinary
        # admin-editable data once created, and un-applying the schema
        # migration drops the table anyway.
        migrations.RunPython(seed_links, migrations.RunPython.noop),
    ]
