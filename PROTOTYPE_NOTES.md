# Vehicle Registry — Prototype Notes

Built Dec 6, 2026. A Django replacement for the dead DaDaBIK-based
X1/9 registry, designed from the start to host **multiple vehicle
registries** (one per make/model), each with its own cars and moderators.

## Stack

- Python 3.12, Django 5.2 LTS, SQLite, Pillow
- Server-rendered templates, no JavaScript framework
- Local prototype only — not deployed anywhere

## Project layout

```
app/
  config/                 Django project settings/URLs
  registry/               The registry app
    models.py             Registry, Car, Photo
    views.py              Home, car list (search + pagination), car detail,
                          per-registry summary statistics
    templates/registry/   base / home / car_list / car_detail /
                          registry_summary (+ _breakdown table include)
    management/commands/import_legacy.py   Legacy dump importer
  templates/registration/ Login page (Django auth URLs are wired)
  media/cars/             Imported car photos (84 files)
  verify.py               End-to-end verification checks
  db.sqlite3              Local database with the imported data
```

## Data model

- **Registry** — name, slug, make, model, description, and a
  `moderators` many-to-many to users (per-registry moderation, phase 2
  will enforce it).
- **Car** — belongs to a Registry. Carries every field from the legacy
  table (VIN, year and build date kept as text because the legacy values
  are messy), plus:
  - `owner_email_private` — the legacy email, stored **admin-only** and
    never rendered in any public template. It exists to support a future
    claim-your-car flow that matches owners by email.
  - `claimed_by` — nullable FK to a user account (unused until phase 2).
  - `legacy_id` — the row id in the old database.
  - Fields added beyond the legacy table (Dec 2026, at Mark's request):
    - `status` — driving / project / parts / scrapped / sold-abroad /
      unknown (default **unknown**).
    - `variant` — free-text market/trim variant (e.g. "US-spec"),
      blank by default; free text keeps it model-agnostic.
    - `transmission` — 4-speed manual / 5-speed manual / automatic /
      other / unknown (default **unknown**).
    - `engine_number`, `body_number` (the Bertone number on an X1/9),
      `city` — text, blank by default.
    - Owner display preferences: `show_owner_name` (default **on** —
      the legacy registry showed names publicly), `show_city` and
      `allow_contact` (default **off**). Public pages enforce them:
      a car with `show_owner_name` off renders no owner name on its
      detail page or in list/search output, and name search does not
      surface the car at all; the city shows only when `show_city`
      is on.
    - `moderation_status` — pending / approved / rejected. The field
      default is **pending** (for future submissions); the migration
      and the importer both set legacy cars to **approved**, since
      they were live on the old registry.
    - `created_at` / `updated_at` timestamps.
  - All 266 legacy cars therefore sit at status/transmission
    "unknown", moderation "approved", names shown, city/contact off —
    ready for owners to fill in as they claim their cars.
- **Photo** — belongs to a Car; a car can have any number of photos,
  with caption and sort order.

## Imported data

`python manage.py import_legacy` parses
`~/workspace/user/files/xregistry.sql` (266 rows) line by line with a
quote-aware parser (the history text contains semicolons and escaped
quotes, so the dump cannot be split naively) and links photos from
`~/workspace/xregistry/photos/` by exact recorded filename.

Result: **266 cars imported, 84 photos linked**, 205 owner emails stored
in the private field. Per PHOTO_RESCUE.md, cars 96, 179 and 228 have no
photo (their files are gone from the old server); car 106 keeps
`X19.jpg`. One legacy quirk found along the way: car 134's recorded
filename is `" blue.JPG"` — with a leading space — in both the database
and the rescued files; the importer matches it exactly and stores the
photo under the trimmed name.

## How to run

```bash
cd ~/workspace/xregistry/app
.venv/bin/python manage.py runserver
# then open http://127.0.0.1:8000/
```

The database and media are already imported/committed, so it runs as-is.
To rebuild from scratch:

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py import_legacy
.venv/bin/python verify.py        # 64 end-to-end checks
```

## Admin

- URL: http://127.0.0.1:8000/admin/
- Username: `admin`
- Password: `admin-prototype`  ← throwaway, local prototype only; change
  before any real deployment.

## Verification (all passing, Dec 6, 2026)

- Home page returns 200 and lists the Fiat X1/9 registry with 266 cars.
- Car list returns 200, paginates (25/page, 11 pages), search works on
  VIN, owner, country and year.
- Car 106's detail page shows its history and its `X19.jpg` photo; the
  photo file itself serves with 200.
- Cars 96, 179 and 228 correctly have no photos; car 134's photo linked.
- Privacy: all 266 car detail pages plus home and list pages were
  scanned — **no owner email appears in any public HTML**, while the
  emails are present in the admin-only field.
- Summary page (`/r/<slug>/summary/`, linked from the home page and
  each registry's car list): aggregate statistics only — total cars,
  registered/titled "yes" counts, and breakdowns by status,
  transmission, year, country, state (US cars), current exterior
  color, engine size and fuel delivery, each with its share of the
  registry total. (By status currently reads 266 "Unknown" — honest,
  until owners report their cars' states.) Its country and year
  figures were checked against direct ORM counts, and a privacy
  scan confirms **no owner email, owner name or VIN appears in the
  summary HTML**. The home page also shows site-wide totals (number of
  registries, total cars).
- New-field checks: legacy defaults verified across all 266 cars
  (status/transmission unknown, moderation approved, name display on,
  timestamps populated); a temporary car with `show_owner_name` off
  was confirmed to leak neither its owner name nor its city on its
  detail page, the list page, or via name search — and to show both
  once opted in — then deleted, leaving the count at 266.
- Login page and admin are wired; the admin login above works.

## Deliberately left for phase 2

- Public account registration and the claim-your-car flow
  (`claimed_by` + private email matching are in place, unused).
- Owner self-service editing of their own cars; moderator permissions
  enforcement (the `moderators` M2M exists but nothing checks it yet).
- Adding a second registry through the admin to prove out multi-model
  use in practice (the data model already supports it).
- Photo uploads through the web UI (admin uploads work now).
- Deployment and hosting (PythonAnywhere or similar), a real domain,
  HTTPS, and production settings (DEBUG off, secret key management,
  static file serving).
- Migrating SQLite to PostgreSQL/MySQL if traffic ever justifies it.
