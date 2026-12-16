"""Fold duplicate spellings in the free-text car fields into one
canonical value each, so the summary page stops showing the same
thing as two or three different rows ("Carb" / "carbueted" /
"Carbureted", "white" / "White", ...).

Only clear duplicates, misspellings, case variants and non-values
are mapped. Genuine oddballs — engine swaps, two-tone paint,
specific carb setups — are deliberately left exactly as their
owners entered them; the add/edit forms now steer new entries to
the standard values while keeping an "Other" type-in for those.

Deliberately uses queryset update(), bypassing Car.save(): this is
a janitorial fix, not an owner edit, so it must not stamp the
"Last changed" date on every car it touches.

Dry run by default; pass --apply to write.
"""

from django.core.management.base import BaseCommand

from registry.models import Car

FUEL_DELIVERY_MAP = {
    "Carb": "Carbureted",
    "carb": "Carbureted",
    "carbueted": "Carbureted",
    "Carburettor": "Carbureted",
    "EFI": "Fuel Injected",
    "Fuel Injection": "Fuel Injected",
    # A 1976 1300 car; "Gasoline" names the fuel, not the delivery
    # system, and a 1976 X1/9 was carbureted.
    "Gasoline": "Carbureted",
}

ENGINE_SIZE_MAP = {
    "1500 cc": "1500",
    "1500 (soon)": "1500",
    "1301": "1300",
    "None": "",
}

CURRENT_COLOR_MAP = {
    "white": "White",
    "red": "Red",
    "yellow": "Yellow",
    "rosso metalic": "Rosso Metallic",
    "drark red": "Dark Red",
    "light metallic red": "Light Metallic Red",
    "Lt. Blue Metallic": "Light Blue Metallic",
    "Dk. Green": "Dark Green",
    "Champaigne Silver": "Champagne Silver",
    "White-Diamond Pearl Mettalic": "White Diamond Pearl Metallic",
    "Black / Yello": "Black / Yellow",
    "red / graphite": "Red / Graphite",
    "Silver/Black": "Silver / Black",
    "White/Graphite": "White / Graphite",
    "White/Blue": "White / Blue",
    "Tan/ Black": "Tan / Black",
    "Light Blue/Dark Blue": "Light Blue / Dark Blue",
    "WHITE/GRAY": "White / Gray",
    # Not colors at all: a note and two keyboard-garbage entries.
    "unchanged from new": "",
    "In progress": "",
    "fPfoGTryiSgkMJpu": "",
    "KZvaqMOeO": "",
}

COUNTRY_MAP = {
    "USA": "United States",
    "United States of America": "United States",
    "CANADA": "Canada",
    # A Swiss town and canton entered as the country; the same car's
    # state field already says Switzerland.
    "Duebendorf / Zuerich": "Switzerland",
}

STATE_MAP = {
    "CA": "California",
    "CALIFORNIA": "California",
    "San Jose, CA": "California",
    "MO": "Missouri",
    "AZ": "Arizona",
    "IL": "Illinois",
    "NJ": "New Jersey",
    "NY": "New York",
    "OH": "Ohio",
    "NH": "New Hampshire",
    "Philadelphia, PA": "Pennsylvania",
    "BC": "British Columbia",
    # Not a state at all.
    "Not Applicable": "",
    "NOT APPLICABLE": "",
}

FIELD_MAPS = {
    "fuel_delivery": FUEL_DELIVERY_MAP,
    "engine_size": ENGINE_SIZE_MAP,
    "curr_color_ext": CURRENT_COLOR_MAP,
    "country": COUNTRY_MAP,
    "state": STATE_MAP,
}


class Command(BaseCommand):
    help = ("Fold duplicate spellings in fuel delivery, engine size, "
            "current exterior color, country and state into canonical "
            "values. Dry run unless --apply is given.")

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply", action="store_true",
            help="Write the changes (default is a dry run).")

    def handle(self, *args, **options):
        apply = options["apply"]
        total = 0
        for field, mapping in FIELD_MAPS.items():
            for old, new in mapping.items():
                rows = Car.objects.filter(**{field: old})
                count = rows.count()
                if not count:
                    continue
                total += count
                self.stdout.write(
                    f"{field}: {old!r} -> {new!r}: {count} car(s)")
                if apply:
                    rows.update(**{field: new})
        if apply:
            self.stdout.write(f"Applied: {total} car field(s) updated.")
        else:
            self.stdout.write(
                f"Dry run: {total} car field(s) would change. "
                "Re-run with --apply to write.")
