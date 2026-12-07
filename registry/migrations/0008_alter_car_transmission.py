# Transmission choices simplified Dec 2026: the 4-speed / 5-speed
# manual split and the "other" bucket go away, leaving manual /
# automatic / unknown. The data mapping runs first so stored values
# land on the new set before the field definition changes.

from django.db import migrations, models


def map_transmissions(apps, schema_editor):
    """Collapse stored values from the old choice set onto the new
    one: manual_4 and manual_5 both become "manual"; "other" becomes
    "unknown". "automatic" and "unknown" carry over unchanged."""
    Car = apps.get_model("registry", "Car")
    Car.objects.filter(transmission__in=["manual_4", "manual_5"]).update(
        transmission="manual"
    )
    Car.objects.filter(transmission="other").update(transmission="unknown")


class Migration(migrations.Migration):

    dependencies = [
        ('registry', '0007_seed_fiat_research_links'),
    ]

    operations = [
        # No reverse mapping: the 4/5-speed distinction, once
        # collapsed, cannot be recovered.
        migrations.RunPython(map_transmissions, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='car',
            name='transmission',
            field=models.CharField(choices=[('manual', 'Manual'), ('automatic', 'Automatic'), ('unknown', 'Unknown')], default='unknown', max_length=20),
        ),
    ]
