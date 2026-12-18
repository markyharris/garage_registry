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
    models.py             Registry, ResearchLink, Car, Photo,
                          ClaimRequest, Flag, AccountProfile
    views.py              Public pages (home, list, detail, summary)
                          plus phase 2: signup, email verification,
                          claims, My cars, owner editing, submissions,
                          photo uploads, moderation queue
    forms.py              Signup / claim / edit / submission / photo /
                          flag forms
    tokens.py             Email-verification token generator
    templates/registry/   base / home / car_list / car_detail /
                          registry_summary (+ _breakdown table include),
                          research, signup / claim / my_cars / car_add /
                          car_edit / moderation / flag
    management/commands/import_legacy.py   Legacy dump importer
  templates/registration/ Login + password-reset pages (Django auth
                          URLs are wired)
  media/cars/             Imported car photos (84 files)
  verify.py               End-to-end verification checks
  db.sqlite3              Local database with the imported data
```

## Data model

- **Registry** — name, slug, make, model, description, an optional
  `logo` image (see "Registry logos" below), a
  `moderators` many-to-many to users (per-registry moderation,
  enforced by the phase 2 moderation queue), and `auto_approve_cars`
  (phase 2, default **off**): when on, new car submissions from
  verified accounts are published immediately.
- **Car** — belongs to a Registry. Carries every field from the legacy
  table (VIN, year and build date kept as text because the legacy values
  are messy), plus:
  - `owner_email_private` — the legacy email, stored **admin-only** and
    never rendered in any public template. It exists to support the
    claim-your-car flow that matches owners by email (phase 2).
  - `claimed_by` — nullable FK to the user account that owns the car
    on the site; `submitted_by` — the account that submitted the car
    through the web form (blank for legacy imports).
  - `legacy_id` — the row id in the old database.
  - Fields added beyond the legacy table (Dec 2026, at Mark's request):
    - `status` — driving / project / parts / scrapped / sold /
      sold-abroad / unknown (default **unknown**; "sold" added in
      phase 2 for the mark-as-sold action).
    - `variant` — free-text market/trim variant (e.g. "US-spec"),
      blank by default; free text keeps it model-agnostic.
    - `transmission` — manual / automatic / unknown (default
      **unknown**). Originally a five-value set (4-speed manual /
      5-speed manual / automatic / other / unknown), simplified in
      the dropdown pass below; migration `0008` maps the old values
      onto the new set.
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
- **ResearchLink** — belongs to a Registry; an external research
  link (title, URL, optional description, sort order) shown on the
  registry's Research page and maintained in the admin (see
  "Research page" below).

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
.venv/bin/python verify.py        # 281 end-to-end checks
```

## Admin

- URL: http://127.0.0.1:8000/admin/
- Username: `admin`
- Password: `admin-prototype`  ← throwaway, local prototype only; change
  before any real deployment.

## Verification (all passing, Dec 6, 2026)

- Home page returns 200 and lists the Fiat X1/9 registry with 266 cars.
- Car list returns 200, paginates (50/page by default; see the
  list-controls section below), search works on VIN, owner, country
  and year.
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

- Login page and admin are wired; the admin login above works.
- Phase 2 adds 80 further checks (144 total, all passing): the full
  account/claim/moderation/submission/upload/lifecycle flows below,
  ending with a scan of every page — old and new, including My cars,
  claim, report and moderation-queue pages — proving none of the 205
  private emails and no opted-out owner name appears anywhere. The
  phase 2 checks clean up after themselves (test users, cars, photos,
  claims and flags are all removed, and the run ends by re-asserting
  the pristine 266-car / 84-photo state).

## Phase 2 — accounts, claims, and self-maintaining moderation

Built Dec 6, 2026, on top of the prototype above. Design direction
from Mark: **as self-maintaining as possible** — owners run their own
records end to end, and moderators only ever see exceptions.

### Accounts and email verification

- Public signup (`/accounts/signup/`: username, email, password,
  Django auth). Email is required — it is the claim key.
- Every account gets an `AccountProfile` holding email-verification
  state. Signup mails a verification link (Django's signed
  uid/token machinery, with the verification state folded into the
  token hash so links are single-use; the console email backend
  stands in for real mail locally). Verification counts only while
  the account's current email still equals the verified address.
- Password reset uses Django's built-in views and templates, also on
  the console backend for the prototype.

### Claim policy

- A signed-in user claims from the car's detail page. The claim is
  **instant** only when the account's email matches the car's
  private on-file email (case-insensitive) **and the account's email
  is verified**. Verification is what makes the match sound: anyone
  can type someone else's address into a signup form, but only its
  owner can click the link mailed to it.
- Everything else — no match, no email on file, unverified account —
  creates a `ClaimRequest` (car, user, note, status, timestamps,
  deciding moderator) for the moderation queue. The claimant is told
  only that the claim was submitted: never the address on file, and
  never whether one exists.
- One owner can claim and manage **any number of cars**; nothing in
  the flow assumes one car per account. If an instant claim lands
  while the same user has a queued claim on that car, the queued one
  is auto-closed as approved so the queue stays clean.

### Moderation queue (exception-only)

- `/moderation/` is a web page (not just the admin) for a registry's
  moderators and superusers. It lists, for their registries only:
  pending claim requests, pending cars, and open issue flags — with
  approve/reject and close actions. `ClaimRequest` and `Flag` are
  also registered in the Django admin.
- **Report an issue:** every public car page offers signed-in users
  a report action that files a `Flag` (car, reporter, note, status)
  into the queue. Routine records need no review at all; humans look
  only at what someone flagged, what didn't auto-match, and (below)
  what didn't auto-approve.
- When a claim, a pending car, or a flag enters a registry's queue,
  the registry's moderators are emailed (one `send_mail` per event,
  wired to work unchanged with a real SMTP backend at deploy time).
  Instant claims and auto-approved cars generate no mail.

### Owner self-service

- **My cars** lists everything the user claimed or submitted, with
  moderation state shown. Owners edit their cars through a web form
  (status, variant, transmission, colors, mileage, city, history,
  display preferences, and the rest of the record; the VIN is *not*
  owner-editable — moderators fix that via a flag/admin). Edits go
  live immediately; non-owners get a 403 on both the edit page and
  the photo endpoint.
- **Photo uploads** from the edit page: validated as real images
  with Pillow and capped at 5 MB; uploads appear on the car's
  public page.
- **Mark as sold** sets the car's status to the new `sold` value
  and releases the claim (and submission link), so the record stays
  in the registry and the next owner can claim it in turn.
- **Withdraw** deletes a submission that is still pending approval,
  at the submitter's request. Approved cars are public record and
  can't be withdrawn this way.

### Adding cars, duplicate guard, auto-approve

- Signed-in users can submit a car to any registry. A
  **VIN duplicate guard** checks the submitted VIN against every car
  already in that registry (case-insensitive) and blocks the
  submission with a message pointing the user to claim the existing
  record instead.
- Submissions start **pending** — invisible in public lists, detail
  pages (404) and summary totals — until a moderator approves them.
- **Per-registry auto-approve:** `Registry.auto_approve_cars`
  (default off) is editable in the Django admin and by the
  registry's moderators from the queue page. When on, submissions
  from *verified* accounts are approved and public immediately;
  unverified accounts' submissions still queue. The toggle covers
  new-car submissions only — claims always follow the claim policy
  above.

### Phase 2 limitations (known, deliberate)

- Email: locally the console backend (verification links, password
  resets and moderator notifications print to the server log). In
  production (config.production), if an `email_config.txt` file with
  EMAIL_HOST_USER / EMAIL_HOST_PASSWORD lines sits in the project
  root (server-only, never committed), mail sends through Gmail SMTP
  with that app password; without the file it stays on console.
- Moderator notifications go to the registry's listed moderators
  who have an email address; superusers are not emailed.
- A sold car keeps the *seller's* legacy on-file email, so the next
  owner's claim will normally go through the queue (a moderator can
  update the on-file email in the admin after a sale).
- Owners can't delete a photo they uploaded (admins can); no
  email-change flow yet, so changing an address means a new
  verification — handled by the verified-address comparison.
- Verification links expire with Django's password-reset timeout
  (3 days by default); My cars has a resend button.

## List page controls — sortable columns, page sizes, thumbnails

Added Dec 6, 2026, at Mark's request. All state lives in the query
string (`?q=…&sort=…&dir=…&per_page=…&page=…`), so list URLs stay
shareable, and each control carries the others' state: sorting keeps
the search and page size, changing page size keeps search and sort,
and pagination links keep all three.

- **Sortable columns:** Year, VIN, Owner, City, State, Country and
  Status are separate columns whose headers are links; clicking one
  sorts by it, clicking the active one flips direction (▲/▼ marks
  the active column). Sorting is case-insensitive, stable (ties keep
  the legacy order), and blanks sort last in both directions. The
  old combined Location cell was split into City / State / Country
  to make each sortable; display preferences still apply (city only
  when the owner opted in, name only when shown). Unknown sort keys
  or directions fall back to the default legacy ordering.
- **Page sizes:** a "View" selector offers exactly 10 / 50 / 100 /
  All, default 50. "All" renders the whole registry on one page.
  Unoffered values fall back to 50.
- **Thumbnails:** each row shows the car's first photo at 80×60
  (cropped to fit, `loading="lazy"`) linking to its detail page;
  cars without a photo get an empty cell.

33 further checks in verify.py (177 total, all passing) cover the
full sorted sequences for year (both directions) and owner against
an independent Python-side ordering, every page size, search +
sort + page-size composition including state carried in links and
forms, garbage-parameter fallbacks, and thumbnail presence/absence
per row.

## Registry logos

Added Dec 7, 2026, at Mark's request. Each registry can show its
make's corporate logo next to the registry title on its pages and
as those pages' browser tab icon (favicon). Site pages with no
single registry in context (home, login, the cross-registry
moderation queue) get no favicon change.

The logo for a registry resolves in one place — the `Registry`
model's `logo_url` property — in this order:

1. The registry's uploaded `logo` image (an `ImageField` storing
   under `media/registry_logos/`, editable in the Django admin).
   This is the no-code path for future registries.
2. A bundled static file at `registry/static/registry/logos/<slug>.png`
   in the registry app, when that file exists.
3. No logo: pages render with no logo image and no favicon link.

The Fiat X1/9 registry uses route 2: its logo is the red FIAT
wordmark from Wikimedia Commons (`File:Fiat logo.svg`, PNG
rendition, lightly padded), saved as
`registry/static/registry/logos/fiat-x1-9.png`. To give a new
registry a bundled logo instead of an admin upload, drop a PNG at
that path named after the registry's slug and it is picked up
automatically. Templates render the header image through the
`registry/_registry_logo.html` include (CSS class `registry-logo`,
40 px tall) and the base template emits the favicon link whenever
a registry with a resolved logo is in context. (Local dev serves
app static files through `staticfiles_urlpatterns()` in
`config/urls.py` under DEBUG; production serves `/static/` from
STATIC_ROOT as before.)

20 further checks in verify.py (197 total, all passing) cover the
resolution order (bundled file, uploaded field winning over it,
no-logo registry rendering cleanly), the favicon and title image
on the list, detail and summary pages, the logo URL serving 200
as a PNG, the home page staying logo-free, and the logo field's
presence on the admin change form.

## Header registry menu

Added Dec 7, 2026, at Mark's request. The registry actions that
used to sit as link paragraphs at the top of the car list body —
"Summary statistics" and "Add a car to this registry" — now live
in the dark blue site header as a per-registry menu, so they are
present on every page of the registry (list, detail, summary, add,
claim, edit, flag). Mark plans to add more items here over time.

The menu is a single `registry-menu` nav block in `base.html`,
rendered only when a registry is in the page context, styled as a
slim second row inside the header under a faint divider. Its items
— currently **Summary** (the registry's summary page) and **Add a
car** (its add-a-car page) — are plain links built from the current
registry's slug; future items are added as more links in that one
block. Pages with no single registry in context (home, login,
signup, My cars, the cross-registry moderation queue) show no menu.
The account links at the right of the header are unchanged, as are
the home page's own per-registry "Summary statistics" links and the
list page's "← All registries" back link.

11 further checks in verify.py (211 total, all passing) cover the
menu links' labels and hrefs in the header of the list, detail and
summary pages, the removal of both old link paragraphs from the
list body, and the home page header carrying no menu.

## "All registries" back link — moderator-only

Added Dec 7, 2026, at Mark's request. The "← All registries" back
link at the top of the car list page is treated as an admin
function: it renders only when the signed-in user counts as a
moderator of that registry, and is hidden from anonymous visitors
and ordinary accounts alike. (The "← Back to <registry>" link on
the car detail page is a different link and stays public; the home
page itself is unchanged.)

The rule lives in one place — `Registry.can_moderate(user)`:
staff and superuser accounts always count, as does any account in
that registry's `moderators` list; a moderator of a different
registry does not count. Templates cannot call methods that take
arguments, so they reach the rule through the `can_moderate`
filter in `registry/templatetags/registry_extras.py`
(`{% if registry|can_moderate:user %}`), loaded by the template
that needs it.

7 further checks in verify.py (223 total, all passing) cover the
six visibilities — anonymous, plain account, this registry's
moderator, another registry's moderator, staff, superuser — plus
cleanup of the test accounts and registry they create.

## Research page

Added Dec 7, 2026, at Mark's request. Each registry has a
**Research page** at `/r/<slug>/research/`, linked from the header
registry menu between Summary and Add a car. It lists the
registry's external research links — market checks, shipping
calculators, auction results — each opening in a new tab
(`target="_blank" rel="noopener noreferrer"`), with an optional
short description under the title. A registry with no links shows
a "No research links yet" note and still returns 200.

Links are data, not code: a `ResearchLink` model (registry FK,
title, URL, optional description, sort order; listed in that
order, ties by title) registered in the Django admin, so links
are added, edited and reordered per registry with no code
change. The Fiat X1/9 registry's first three links — The Daily
Vroom's shipping calculator, Go Ask Sam's market check, and
Bring a Trailer's Fiat X1/9 page — were seeded by data migration
`0007_seed_fiat_research_links`: idempotent (`get_or_create` on
registry + URL, so admin edits survive) and a silent no-op when
the fiat-x1-9 registry is absent, which is what makes the
production deploy work with just a `migrate`.

21 further checks in verify.py (244 total, all passing) cover
the seeded links' exact URLs and order, the Research menu link
(and its position between Summary and Add a car) in the header
of the list, detail and summary pages, the research page's
new-tab anchors, the admin section, the link-less registry's
placeholder page, and cleanup back to the pristine state (the
three seeded links are part of that state now).

## Header menu: Home and Admin items

Added Dec 7, 2026, at Mark's request. Two more items in the
header registry menu, which now reads **Home · Summary ·
Research · Add a car · Admin**:

- **Home** leads the menu and points at *this* registry's home —
  its car list at `/r/<slug>/` — not the global site home.
- **Admin** closes the menu and links to the Django admin
  (`/admin/`). It renders only when the signed-in user can
  moderate this registry, reusing the same rule as the
  "All registries" back link: `base.html` loads the
  `registry_extras` tags and wraps the item in
  `{% if registry|can_moderate:user %}`, so anonymous visitors,
  plain accounts and other registries' moderators never see it.

14 further checks in verify.py (258 total, all passing) cover
the Home link and the full item order on the list, detail and
summary pages, and the Admin item's visibility — hidden from
anonymous visitors and a signed-in non-moderator, shown (in
last position) to a moderator of the registry and to a
superuser — plus cleanup of the test accounts.

## Form dropdowns — transmission, registered, titled

Added Dec 7, 2026, at Mark's request (after he used the Add a car
page): any field whose options are known and limited is a pull-down
selector instead of a text box.

- **Transmission** — the model choices are simplified to exactly
  **Manual / Automatic / Unknown** (default Unknown). Migration
  `0008_alter_car_transmission` first maps stored values
  (manual_4 and manual_5 → manual, other → unknown; automatic and
  unknown unchanged) and then alters the field, so detail pages and
  the summary breakdown read "Manual" / "Automatic" through the
  usual `get_transmission_display` mechanism.
- **Registered / titled** — these stay free-text columns (no model
  change, no data migration: the legacy data is free text), but
  both the submission form and the owner edit form present them as
  dropdowns via a shared `YesNoDropdownMixin` in `forms.py`:
  Unknown (stored as blank) / Yes / No, storing those exact
  strings. When a car being edited carries a legacy value outside
  that set (the dump has "TBA" and "Not Applicable"), the mixin
  appends that value as an extra option, so it renders selected and
  saving the form never silently wipes it.
- Status was already a model-choice select and is unchanged;
  variant and the other color fields stay free text — the data
  shows genuinely open-ended values there (Weber setups, engine
  swaps). (Engine size, fuel delivery and current exterior color
  moved to dropdowns-with-Other on Dec 15, 2026 — see the next
  section.)

19 further checks in verify.py (281 total, all passing) cover the
display labels, the exact option sets rendered on the add page, a
submission posted with transmission=manual / registered=Yes /
titled=No saving those values, migration 0008's mapping function
run against scratch rows for every old value, and an edit of the
legacy "Not Applicable" car showing that value as a selected extra
option and preserving it through a save — ending back at the
pristine 266-car / 84-photo state. (The phase 1 display-preference
fixture now uses transmission "manual" and expects the "Manual"
label, following the new choice set.)

## Dropdowns with "Other" — fuel delivery, engine size, current color

Added Dec 15, 2026, at Mark's request: the summary page grouped the
free-text fields by exact string, so the same thing showed as
several rows ("Carb" / "carbueted" / "Carbureted", "white" /
"White", "1500 cc" / "1500").

- **Forms** — a `DropdownWithOtherMixin` in `forms.py` (shared by
  the submission and edit forms, alongside the Yes/No mixin)
  presents each of the three fields as a dropdown of standard
  values — fuel delivery: Carbureted / Fuel Injected /
  Programmable Engine Management; engine size: 1300 / 1500;
  current exterior color: the 22 standard colors — plus an
  "Other — type it in below" choice paired with a type-in box.
  The columns stay free text; the form resolves the pair back to
  one stored string. A car whose stored value is outside the
  standard set opens with Other selected and the value filled in,
  so saving never silently discards an oddball (2x DCNF, a 1779
  swap, two-tone paint). Other with an empty type-in is a form
  error.
- **Data cleanup** — the `normalize_car_fields` management command
  folds the known duplicates (dry run by default, `--apply` to
  write): Carb / carbueted / Gasoline → Carbureted, EFI → Fuel
  Injected; 1500 cc / "1500 (soon)" → 1500, 1301 → 1300, "None" →
  blank; color case/spelling variants folded (white → White,
  rosso metalic → Rosso Metallic, drark red → Dark Red, ...) and
  the non-colors ("unchanged from new", "In progress", two
  keyboard-garbage entries) blanked. It writes with queryset
  `update()`, bypassing `Car.save()`, so the janitorial pass does
  not stamp "Last changed" on the cars it touches. Genuine
  oddballs are deliberately unmapped.

20 further checks in verify.py cover the exact option sets on the
add page, standard and Other submissions saving the right strings,
the empty-Other refusal, an edit of a 2x DCNF car preserving its
value through a save, and the normalize command's mapping run
against scratch rows.

**Country and state joined the same treatment on Dec 16, 2026**
(Mark's follow-up approval): `country` and `state` are in the
mixin's field dict too — country offers the 22 countries present
in the cleaned data, state offers the 50 US states plus Puerto
Rico, and everything else (Canadian provinces, Australian states,
foreign regions) goes through Other, which preserves it. The
normalize maps fold USA / United States of America → United
States, CANADA → Canada, a Swiss town entered as the country
("Duebendorf / Zuerich") → Switzerland; state abbreviations and
case variants fold to full names (CA / CALIFORNIA / "San Jose,
CA" → California, MO → Missouri, AZ → Arizona, IL → Illinois,
NJ → New Jersey, NY → New York, OH → Ohio, NH → New Hampshire,
"Philadelphia, PA" → Pennsylvania, BC → British Columbia) and
"Not Applicable" blanks. Four more verify.py checks cover the two
new selects and the country/state folds.

## VIN decoder (Research page tool)

Added Dec 14, 2026, at Mark's request. Each X1/9 Research page
carries a card linking to a **VIN decoder** at
`/r/<slug>/research/vin-decoder/` (other registries get neither
the card nor the page — the view 404s when the registry's model
is not X1/9). A visitor types a VIN or chassis number and gets a
field-by-field breakdown: maker (ZFA Fiat / ZBB Bertone), model
code (BS on North American VINs, 128AS on European ones and the
pre-1981 chassis numbers), the check digit at position 9 of a
North American VIN (verified against the standard calculation,
with the expected value named when it fails), the model year
from position 10's letter, the plant code, and the serial.

The decoding lives in `registry/vin_decoder.py` — pure
functions, no database access; the view adds one database touch:
when the decoded number matches an approved car in the registry
(case-insensitive), the result links to that car's page.

Two honesty rules are built in. European-format numbers have
**no check digit and no year code** (position 9 is a fixed 0),
and the decoder says so rather than running a meaningless check.
And where a format carries no year (European and pre-1981), the
year is **estimated from the serial** using ranges derived from
the registry's own 192 cleanly-recorded cars (Dec 14, 2026;
adjacent years overlap, so an estimate can span two or three
years) — the page labels it an estimate from registry records,
not factory data. A North American car whose serial points away
from its year letter earns a caution note that one of the two
may have been recorded wrong.

19 further checks in verify.py cover the Research-page link,
each family's decode (including a bad check digit and a letter
sitting in the check position), the serial year estimates, the
registry-car link, junk input, and the non-X1/9 404.

## X1/9 facts & history page

Added Dec 14, 2026, at Mark's request, with his condition that
every fact cite its source. A second X1/9-only Research item at
`/r/<slug>/research/x19-facts/`: at-a-glance facts table (with a
Source column), the story as a year-by-year narrative, a
production-figures section that shows the published totals side
by side *and their disagreement* (~140,500 Fiat + ~19,500
Bertone per Phil Ward's collector's guide via Wikipedia;
102,599 1300s + 53,860 1500s per Hemmings; ~150,000 per Fiat
Heritage), racing cars and Bertone prototypes, and a Sources
section linking the five publications used. Content is curated
in the template; the only live data is an "In this registry"
table counted by the view from approved cars by recorded year.
No factory year-by-year production table exists in the sources
consulted — the page says that plainly instead of inventing one.

12 further checks in verify.py cover the Research link, the
page's key facts and source citations, the live registry count,
and the non-X1/9 404.

The Research page itself now labels its two sections, at Mark's
request (Dec 14, 2026): **From this registry** (the registry's
own pages and tools — currently the X1/9 facts page and VIN
decoder) and **Outside sites** (the admin-maintained
ResearchLinks). Registries with no tools of their own show only
the Outside sites section.

## Still deliberately left undone

- Deployment and hosting (PythonAnywhere or similar), a real domain,
  HTTPS, production settings (DEBUG off, secret key management,
  static file serving) and a real email backend.
- Adding a second registry through the admin to prove out multi-model
  use in practice (the data model and per-registry moderation already
  support it).
- A contact-the-owner relay behind the `allow_contact` preference.
- Migrating SQLite to PostgreSQL/MySQL if traffic ever justifies it.

## Moderator management page (Dec 15, 2026)

At Mark's request: moderators can now be appointed and removed
from inside the site — no Django admin trip. Page:
`/r/<slug>/moderators/` (view `registry_moderators`), linked as
"Manage moderators" from each registry's settings card on the
moderation queue page. Gate: `user_can_moderate` for that
registry (named moderators, staff, superusers). The page lists
current moderators with Remove buttons, and an Add form (Step 1:
pick the account, Step 2: press Add moderator) whose dropdown
holds active, non-staff accounts not already moderating — so
private emails are never displayed, only usernames. Guardrails:
you cannot remove yourself, inactive accounts cannot be
appointed, re-adding an existing moderator just warns and sends
nothing.

Appointing someone sends them a welcome email
(`_send_moderator_welcome`, same send_mail path as everything
else): it confirms they are set up, summarises the duties (work
the queue: unmatched claims, new cars while auto-approve is off,
issue reports), gives step-by-step queue instructions, and covers
the house rules — queue-event emails mean something is waiting,
owner emails on file are private and never shown, and doubtful
items are best left waiting for the owner. 17 checks in verify.py
cover the gates (anon redirect, non-moderator 403), the listing,
the queue-page link, the add + welcome-email contents, the
no-second-email rule, self-removal refusal, and removal.

## Queue notification emails link the queue (Dec 15, 2026)

Mark received a claim notification and asked that the emails link
to where the work is done. `_notify_moderators` now takes an
optional `request`; when passed, it appends "Moderation queue:
<absolute URL>" to the body before sending. All three call sites
(claim review, new-car review, issue flag) pass their request, so
every queue notification carries the link. Two checks in
verify.py pin it (claim email, new-car email).

## Summary rows link to the filtered car list (Dec 16, 2026)

Mark's idea: every row of every summary breakdown is a link to the
registry's car list filtered to exactly that row's cars — click
"1978" in the By year table and the list shows only the 1978 cars.

- **Filters** — the car list accepts one GET parameter per summary
  dimension (`LIST_FILTERS` in views.py): `year`, `country`,
  `state`, `color` (curr_color_ext), `engine` (engine_size), `fuel`
  (fuel_delivery), `status`, `transmission`. Values match
  case-insensitively (`__iexact`); the special value `__blank__`
  selects cars with nothing recorded (the summary's "Not recorded"
  rows). Every recognised parameter present is applied, so filters
  compose with each other, with the search box, and with sorting.
  Unknown parameters are ignored.
- **Links** — `_breakdown` / `_breakdown_choices` rows carry
  `filter_param` + `filter_value` (the stored choice key for
  status/transmission, never the display label); `_breakdown.html`
  renders the label as a link when both are present. The choices
  helpers' mixed "Not recorded" remainder row carries no filter
  and stays plain text.
- **List page** — an active filter shows a "Showing only: Year =
  1978 — Show all cars" banner above the results, and the filter
  is carried through the search form, the page-size form, the
  column-sort links and the pagination links, so no control drops
  it.
- One known wrinkle: the summary's By state table counts US cars
  only, while the state filter matches any car carrying that state
  value, so a state row's count can differ by a car or two when a
  non-US record happens to carry a US state name (two such cars
  exist in the live data).

Eight checks in verify.py pin the summary links (year, status key,
blank sentinel), the filtered counts against direct ORM counts,
the banner, and pagination carrying the filter.

## "Recently added" strip on the home page (Dec 16, 2026)

At Mark's request: the site home page now ends with a **Recently
added** section — the newest **approved** cars across all
registries, newest first (`-created_at`, `-id`), each a small card
with the car's first photo (when it has one), its year and the
registry's make/model, the registry name, and the date it was
added, linking to the car's page. Pending and rejected cars never
appear. No owner name or VIN is shown. The query lives in the
`home` view (`recent_cars`); the markup is in `home.html` and the
`.recent-*` styles in `base.html`. Three checks in verify.py pin
the section's presence, the newest approved car's appearance,
and a pending car's exclusion.

The same strip also appears on each registry's own car list page
(Mark asked for it there too, the same day): the `car_list` view
passes that registry's newest approved cars, but only for
the plain first page of the list — search results and filtered
views don't carry it. The strip markup lives in one shared
include, `registry/_recently_added.html`, used by both pages.
Three more checks pin its presence on the list page and its
absence from filtered and search views.

**List-page layout rearrangement (Dec 16, 2026, Mark's request):**
the registry description paragraph no longer shows on the car
list page (it still shows on the home page's registry card); the
search form and the per-page selector sit on one row (`.list-controls`
flex, search left, selector right); and the Recently added strip
moved from below the pagination to above the car table.

**One row, photos only (Dec 16, 2026, Mark's rule):** the strip
is a single row, and a car is eligible only once it has at least
one photo (`photos__isnull=False` in both the home and car-list
queries). Both places use the same rule, since they share the
include.

**Responsive card count (Dec 16, 2026, Mark's request):** the
server sends up to **six** cards and the CSS in `base.html`
shows as many as the window width allows, adding cards as the
window widens and removing them as it narrows: 2 under 600 px,
3 under 900 px, 4 at the in-between widths, 5 from 1400 px, and
6 from 1750 px (nth-child rules plus media queries; the row no
longer wraps). Checks pin the six rendered cards and the
presence of the responsive rules.

**Justified to the table's width (Dec 16, 2026, Mark's request):**
the strip's cards flex to fill the full content width
(`.recent-card { flex: 1 1 0 }`), so the row's right edge lands
exactly on the table's right edge; and the per-page form carries
`.per-page-form { text-align: right }` so the dropdown itself —
not just its form — sits flush with that same right edge (the
form measured ~10px wider than the select; text-align closes
the gap).

First live check of that change caught a second fault the local
mirror didn't have: on the live data the **table itself** was
wider than the page column — one car's long unbroken owner/city
string forced the auto-layout table past 960px, so the strip
and dropdown (correctly 960) looked short. Reproduced locally
with a stress fixture; the fix is `overflow-wrap: anywhere` on
`th, td`, which lets long strings wrap and keeps the table at
the column width. Any page with a data table benefits.

**Claim prompt is members-only (Dec 16, 2026, Mark's call):** the
"Is this your car? Claim it" card on a car page now shows only
to logged-in users. Logged-out visitors see no card at all on an
unclaimed car (the "claimed by its owner" note still shows to
everyone). Two checks pin both sides.

**My cars photos (Dec 16, 2026, Mark's request):** each card on
the My cars page now shows the car's first photo (120×90,
clicking it opens the car page) when the car has one; cars
without a photo show no image. The view prefetches photos; the
layout is a `.my-car` flex row. Checks pin that a photo car
renders its image exactly once and a photo-less car renders
none.

**Content column widened (Dec 16, 2026, Mark's request):** the
`main` column went from a fixed max-width of 960 px to
`width: 94%; max-width: 1800px` (border-box), so tables use
90–95% of the window on desktop — 1800 px on a 1920 screen —
while the cap keeps lines sane on ultrawide monitors. All
pages widen together, so the list page's strip/table/dropdown
alignment is untouched. A check pins the new rule's presence.

## "Last changed" date now maintained (Dec 15, 2026)

Mark Freeman freshened his entry and reported the Last Changed
date didn't move. He was right: `Car.date_changed` is a legacy
field carried over from the old registry, shown on the car page,
and nothing in the new site ever wrote it. `Car.save()` now
stamps it with the current date on every save (adding it to
`update_fields` saves, which would otherwise skip it), so edits,
claims, mark-sold and moderation actions all keep it honest.
Legacy values stand until a car's first save here. Photo-only
changes don't save the car, so they don't move the date. Four
checks in verify.py pin the behaviour.

## X1/9 factory data page (Dec 18, 2026)

New Research-section page at `/r/<slug>/research/factory-data/`
(view `x19_factory_data`, X1/9-only like the facts page):
factory paint codes by year, engine/gearbox/fuel offerings by
year, links to the factory Data and Characteristics books at
X1/9 Australia, and an honest production-numbers section (no
factory year-by-year table exists in published sources).
Research backing lives outside the repo at
`~/workspace/xregistry/factory-data/` (notes plus local copies
of both Data and Characteristics PDFs and the chart scans).

**The 20 color-chart scans are NOT in git.** They are webp
files under `registry/static/registry/factory/` locally, but
the snapshot push cannot carry binaries, so at deploy time
they are placed on the server by hand. Do NOT try to curl
them from a PythonAnywhere console: the free-tier proxy
whitelist blocks x19.com.au (403 from the squid proxy,
learned Dec 18, 2026). What worked: upload the 20 files via
the Files tab into
`~/garage_registry/registry/static/registry/factory/`, then
collectstatic. If the charts ever 404 after a fresh clone or
server move, re-upload them the same way — local copies live
in `~/workspace/xregistry/factory-data/paint/`. Also learned
Dec 18, 2026: after this deploy the web app kept serving the
old code through two Reload clicks and a WSGI touch, then
picked the new code up on its own a few minutes later —
verify live, and give a reload several minutes before
concluding it failed. The two Data and Characteristics
PDFs (45.8 MB and 60.9 MB) are deliberately not hosted; the
page links to their library pages instead.
