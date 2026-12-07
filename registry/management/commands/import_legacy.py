"""Import the legacy DaDaBIK `xregistry` table from a phpMyAdmin MySQL dump.

The dump cannot be split on ';' (history text contains semicolons and
escaped quotes), so it is parsed line by line: each row tuple sits on its
own line starting with '('. Fields are split with a quote-aware parser
that understands MySQL backslash escapes. The `picture` BLOB column holds
a filename as a hex literal (0x...) or an empty string.

Photos are linked from a directory of rescued image files by exact
(case-sensitive) filename match, following PHOTO_RESCUE.md: car 106 keeps
X19.jpg; cars 96, 179 and 228 have no photo on the server, so they get
none here either.

Usage:
    python manage.py import_legacy \
        --sql ~/workspace/user/files/xregistry.sql \
        --photos-dir ~/workspace/xregistry/photos
"""

import datetime
import os

from django.core.files import File
from django.core.management.base import BaseCommand

from registry.models import Car, Photo, Registry

COLUMNS = [
    "id", "vin", "year", "country", "state", "title_designation",
    "owner_name", "registered", "titled", "history", "ID_user",
    "date_entered", "url", "engine_size", "fuel_delivery", "picture",
    "email", "build_date", "orig_color_int", "orig_color_ext",
    "curr_color_int", "curr_color_ext", "date_changed", "mileage",
]

MYSQL_ESCAPES = {
    "0": "\0", "'": "'", '"': '"', "b": "\b", "n": "\n",
    "r": "\r", "t": "\t", "Z": "\x1a", "\\": "\\",
}


def parse_tuple(line):
    """Parse one '(...)' row line into a list of Python values.

    Quoted strings become str, bare integers become int, NULL becomes
    None, and 0x hex literals become bytes.
    """
    text = line.strip()
    if text.endswith(";"):
        text = text[:-1]
    if text.endswith(","):
        text = text[:-1]
    if not (text.startswith("(") and text.endswith(")")):
        raise ValueError(f"not a tuple line: {line[:60]!r}")
    body = text[1:-1]
    fields = []
    i, n = 0, len(body)
    while i < n:
        # Skip separators between fields.
        while i < n and body[i] in " \t,":
            i += 1
        if i >= n:
            break
        if body[i] == "'":
            i += 1
            chars = []
            while i < n:
                ch = body[i]
                if ch == "\\" and i + 1 < n:
                    nxt = body[i + 1]
                    chars.append(MYSQL_ESCAPES.get(nxt, nxt))
                    i += 2
                elif ch == "'":
                    i += 1
                    break
                else:
                    chars.append(ch)
                    i += 1
            fields.append("".join(chars))
        else:
            start = i
            while i < n and body[i] != ",":
                i += 1
            token = body[start:i].strip()
            if token.upper() == "NULL":
                fields.append(None)
            elif token.lower().startswith("0x"):
                fields.append(bytes.fromhex(token[2:]))
            else:
                try:
                    fields.append(int(token))
                except ValueError:
                    fields.append(token)
    return fields


def parse_date(value):
    if not value or value == "0000-00-00":
        return None
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def as_text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value).strip()


def as_int(value):
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class Command(BaseCommand):
    help = "Import the legacy xregistry dump (cars + rescued photos)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--sql",
            default=os.path.expanduser("~/workspace/user/files/xregistry.sql"),
        )
        parser.add_argument(
            "--photos-dir",
            default=os.path.expanduser("~/workspace/xregistry/photos"),
        )

    def handle(self, *args, **options):
        sql_path = options["sql"]
        photos_dir = options["photos_dir"]

        registry, _ = Registry.objects.get_or_create(
            slug="fiat-x1-9",
            defaults={
                "name": "Fiat X1/9 Registry",
                "make": "Fiat",
                "model": "X1/9",
                "description": (
                    "Owner registry for the Fiat X1/9 (and Bertone X1/9), "
                    "imported from the legacy registry database."
                ),
            },
        )

        # Re-imports start clean for this registry.
        for photo in Photo.objects.filter(car__registry=registry):
            photo.image.delete(save=False)
        registry.cars.all().delete()

        rows = []
        with open(sql_path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("("):
                    values = parse_tuple(line)
                    if len(values) != len(COLUMNS):
                        raise ValueError(
                            f"expected {len(COLUMNS)} fields, got "
                            f"{len(values)}: {line[:80]!r}"
                        )
                    rows.append(dict(zip(COLUMNS, values)))

        cars_created = 0
        photos_linked = 0
        missing_photos = []
        for row in rows:
            picture = row["picture"]
            if isinstance(picture, bytes):
                # Exact recorded name, NOT stripped: car 134's legacy
                # filename really is " blue.JPG" (leading space), and the
                # rescued file on disk carries that exact name.
                picture_name = picture.decode("utf-8", "replace")
            else:
                picture_name = as_text(picture)

            car = Car.objects.create(
                registry=registry,
                legacy_id=as_int(row["id"]),
                vin=as_text(row["vin"]),
                year=as_text(row["year"]),
                country=as_text(row["country"]),
                state=as_text(row["state"]),
                title_designation=as_text(row["title_designation"]),
                owner_name=as_text(row["owner_name"]),
                registered=as_text(row["registered"]),
                titled=as_text(row["titled"]),
                history=as_text(row["history"]),
                legacy_user_id=as_text(row["ID_user"]),
                date_entered=parse_date(row["date_entered"]),
                url=as_text(row["url"]),
                engine_size=as_text(row["engine_size"]),
                fuel_delivery=as_text(row["fuel_delivery"]),
                legacy_picture=picture_name,
                owner_email_private=as_text(row["email"]),
                build_date=as_text(row["build_date"]),
                orig_color_int=as_text(row["orig_color_int"]),
                orig_color_ext=as_text(row["orig_color_ext"]),
                curr_color_int=as_text(row["curr_color_int"]),
                curr_color_ext=as_text(row["curr_color_ext"]),
                date_changed=parse_date(row["date_changed"]),
                mileage=as_int(row["mileage"]),
                # Legacy entries were live on the old public registry,
                # so they enter the new one already approved (the field
                # default of "pending" is for future submissions).
                moderation_status=Car.ModerationStatus.APPROVED,
            )
            cars_created += 1

            if picture_name:
                candidate = os.path.join(photos_dir, picture_name)
                if os.path.isfile(candidate):
                    photo = Photo(car=car, sort_order=0)
                    with open(candidate, "rb") as fh:
                        # Store under the trimmed name (no leading spaces
                        # in media files / URLs).
                        photo.image.save(
                            picture_name.strip(), File(fh), save=True
                        )
                    photos_linked += 1
                else:
                    missing_photos.append((car.legacy_id, picture_name))

        self.stdout.write(f"Rows parsed: {len(rows)}")
        self.stdout.write(f"Cars imported: {cars_created}")
        self.stdout.write(f"Photos linked: {photos_linked}")
        for legacy_id, name in missing_photos:
            self.stdout.write(
                f"  no photo file for car {legacy_id}: {name} (not on server)"
            )
