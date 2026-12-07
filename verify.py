"""Prototype verification checks (run with: .venv/bin/python verify.py)."""
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.test import Client  # noqa: E402

from registry.models import Car, Photo, Registry  # noqa: E402

failures = []


def check(label, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label} {detail}")
    if not condition:
        failures.append(label)


client = Client()

# Counts
check("registry exists", Registry.objects.filter(slug="fiat-x1-9").exists())
check("car count", Car.objects.count() == 266, f"(got {Car.objects.count()})")
check("photo count", Photo.objects.count() == 84, f"(got {Photo.objects.count()})")

# Home page
r = client.get("/")
check("home 200", r.status_code == 200)
check("home shows registry", b"Fiat X1/9" in r.content)
check("home shows count 266", b"266" in r.content)

# List page
r = client.get("/r/fiat-x1-9/")
check("list 200", r.status_code == 200)
check("list shows a car", b"Melancon" in r.content or b"Rowley" in r.content)
r2 = client.get("/r/fiat-x1-9/?page=11")
check("list last page 200", r2.status_code == 200)

# Car 106 detail + photo
car106 = Car.objects.get(legacy_id=106)
check("car 106 has a photo", car106.photos.count() == 1)
check(
    "car 106 photo is X19.jpg",
    car106.photos.first() is not None
    and "X19" in car106.photos.first().image.name,
    f"({car106.photos.first().image.name if car106.photos.exists() else 'none'})",
)
r = client.get(f"/r/fiat-x1-9/cars/{car106.pk}/")
html = r.content.decode()
check("detail 106 200", r.status_code == 200)
check("detail 106 shows photo <img>", "/media/cars/" in html and "X19" in html)
check("detail 106 shows history", "QE2" in html)

# Photo actually serves over HTTP
photo_url = car106.photos.first().image.url
r = client.get(photo_url)
check("photo file serves 200", r.status_code == 200, f"({photo_url})")

# Cars that must have NO photo
for legacy_id in (96, 179, 228):
    car = Car.objects.get(legacy_id=legacy_id)
    check(f"car {legacy_id} has no photo", car.photos.count() == 0)

# Car 134's leading-space filename linked
car134 = Car.objects.get(legacy_id=134)
check("car 134 has a photo", car134.photos.count() == 1)

# Search
r = client.get("/r/fiat-x1-9/?q=Melancon")
check("search owner 200", r.status_code == 200)
check("search owner finds car", b"128AS" in r.content and b"Melancon" in r.content)
r = client.get("/r/fiat-x1-9/?q=Argentina")
check("search country finds car 96", b"ZBBBS00A3D7150992" in r.content)
r = client.get("/r/fiat-x1-9/?q=1983")
check("search year works", b"ZBBBS00A3D7150992" in r.content)
r = client.get("/r/fiat-x1-9/?q=zzz-no-such-thing")
check("search no-match is graceful", r.status_code == 200 and b"No cars match" in r.content)

# Email privacy: no imported email may appear on any public page
emails = [e for e in Car.objects.values_list("owner_email_private", flat=True) if e]
check("emails were imported privately", len(emails) > 100, f"({len(emails)} emails)")
spot = "bmelancon@fmbadvertising.com"
check("spot-check email exists in DB (admin-only field)", spot in emails)
pages = ["/", "/r/fiat-x1-9/", f"/r/fiat-x1-9/cars/{car106.pk}/"]
leaked = []
for url in pages:
    body = client.get(url).content.decode()
    for e in emails:
        if e in body:
            leaked.append((url, e))
check("no owner email on home/list/detail pages", not leaked, f"(leaks: {leaked[:3]})")
# Also scan every car detail page for its own email
own_leaks = 0
for car in Car.objects.exclude(owner_email_private=""):
    body = client.get(f"/r/fiat-x1-9/cars/{car.pk}/").content.decode()
    if car.owner_email_private in body:
        own_leaks += 1
check("no car detail page leaks its owner's email", own_leaks == 0, f"({own_leaks} leaks)")

# Summary page: aggregates only — numbers match the ORM, nothing private leaks
import re  # noqa: E402

from django.db.models import Count  # noqa: E402

reg = Registry.objects.get(slug="fiat-x1-9")
reg_total = reg.cars.count()
r = client.get("/r/fiat-x1-9/summary/")
check("summary 200", r.status_code == 200)
shtml = r.content.decode()
check("summary shows registry total", f"<td>{reg_total}</td>" in shtml)
reg_yes = reg.cars.filter(registered__iexact="yes").count()
tit_yes = reg.cars.filter(titled__iexact="yes").count()
check("summary registered-yes count matches ORM", f"<td>{reg_yes}</td>" in shtml, f"(ORM: {reg_yes})")
check("summary titled-yes count matches ORM", f"<td>{tit_yes}</td>" in shtml, f"(ORM: {tit_yes})")


def summary_row_present(field, value):
    n = reg.cars.filter(**{field: value}).count()
    pct = 100.0 * n / reg_total
    pattern = rf"<td>{re.escape(value)}</td><td>{n}</td><td>{pct:.1f}%</td>"
    return re.search(pattern, shtml) is not None


top_country = (
    reg.cars.values("country").annotate(n=Count("id")).order_by("-n", "country").first()
)
check(
    "summary country breakdown matches ORM",
    summary_row_present("country", top_country["country"]),
    f"({top_country['country']}: {top_country['n']} cars)",
)
check(
    "summary year breakdown matches ORM",
    summary_row_present("year", "1979"),
    f"(1979: {reg.cars.filter(year='1979').count()} cars)",
)
check("home links to summary", b"/r/fiat-x1-9/summary/" in client.get("/").content)
check("list links to summary", b"/r/fiat-x1-9/summary/" in client.get("/r/fiat-x1-9/").content)
summary_email_leaks = [e for e in emails if e in shtml]
check("no owner email on summary page", not summary_email_leaks, f"(leaks: {summary_email_leaks[:3]})")
owner_names = [n for n in Car.objects.values_list("owner_name", flat=True) if n]
# Word-boundary match: a name counts as leaked only if it appears as a
# name, not as a substring of an ordinary word. (One legacy row's "owner"
# is literally the junk value "Car", which substring-matching flags
# against headings like "Cars by year" — a false positive.)
# Names that are exactly one of the aggregate labels the page renders on
# purpose (status / transmission breakdowns) are excluded for the same
# reason: another junk legacy owner is literally "Unknown", and the word
# on the page is the breakdown label, not that owner's name.
aggregate_labels = (
    {label for _, label in Car.Status.choices}
    | {label for _, label in Car.Transmission.choices}
    | {"Not recorded"}
)
summary_name_leaks = [
    n for n in owner_names
    if n not in aggregate_labels and re.search(rf"\b{re.escape(n)}\b", shtml)
]
check("no owner name on summary page", not summary_name_leaks, f"(leaks: {summary_name_leaks[:3]})")
long_vins = [v for v in Car.objects.values_list("vin", flat=True) if len(v) >= 10]
summary_vin_leaks = [v for v in long_vins if v in shtml]
check("no VIN on summary page", not summary_vin_leaks, f"(leaks: {summary_vin_leaks[:3]})")

# New fields (Dec 2026): defaults on the legacy fleet
total_cars = Car.objects.count()
check("all cars status unknown (legacy default)",
      Car.objects.filter(status="unknown").count() == total_cars)
check("all cars transmission unknown (legacy default)",
      Car.objects.filter(transmission="unknown").count() == total_cars)
check("all cars moderation approved (legacy import)",
      Car.objects.filter(moderation_status="approved").count() == total_cars)
check("all cars show_owner_name on (legacy behavior)",
      Car.objects.filter(show_owner_name=True).count() == total_cars)
check("no cars show_city / allow_contact yet",
      Car.objects.filter(show_city=True).count() == 0
      and Car.objects.filter(allow_contact=True).count() == 0)
check("timestamps populated on all cars",
      Car.objects.filter(created_at__isnull=False, updated_at__isnull=False).count() == total_cars)

# Summary page: new by-status and by-transmission tables
check("summary has by-status table", "Cars by status" in shtml)
check(
    "summary status row: Unknown = whole registry",
    re.search(rf"<td>Unknown</td><td>{reg_total}</td><td>100\.0%</td>", shtml) is not None,
)
check("summary has by-transmission table", "Cars by transmission" in shtml)
check(
    "summary transmission row: Unknown = whole registry",
    shtml.count(f"<td>Unknown</td><td>{reg_total}</td>") >= 2,
)

# Display preferences: a temporary car with show_owner_name=False must not
# leak its owner name (or its city, while show_city=False) anywhere public.
# The temp car is deleted again before the run ends.
temp = Car.objects.create(
    registry=reg,
    vin="ZZTESTVIN12345",
    year="1980",
    owner_name="Zztest Hiddenowner",
    city="Zztestville",
    state="Arizona",
    country="United States",
    status="driving",
    transmission="manual_5",
    variant="Test-spec",
    engine_number="ENG-ZZ-1",
    body_number="BODY-ZZ-1",
    show_owner_name=False,
    show_city=False,
)
try:
    r = client.get(f"/r/fiat-x1-9/cars/{temp.pk}/")
    thtml = r.content.decode()
    check("temp car detail 200", r.status_code == 200)
    check("hidden owner name absent from detail page", "Zztest Hiddenowner" not in thtml)
    check("hidden city absent from detail page", "Zztestville" not in thtml)
    check("detail shows status label", "Driving / on the road" in thtml)
    check("detail shows transmission label", "5-speed manual" in thtml)
    check("detail shows variant", "Test-spec" in thtml)
    check("detail shows engine number", "ENG-ZZ-1" in thtml)
    check("detail shows body number", "BODY-ZZ-1" in thtml)
    r = client.get("/r/fiat-x1-9/?q=Zztest%20Hiddenowner")
    sbody = r.content.decode()
    # The search box echoes whatever was typed, so the typed string
    # itself proves nothing; the privacy property is that the name
    # search does not surface the hidden owner's car at all.
    check("name search does not surface the hidden owner's car",
          "ZZTESTVIN12345" not in sbody and "No cars match" in sbody)
    r = client.get("/r/fiat-x1-9/")
    check("hidden owner name absent from list page",
          "Zztest Hiddenowner" not in r.content.decode())
    temp.show_owner_name = True
    temp.show_city = True
    temp.save()
    thtml = client.get(f"/r/fiat-x1-9/cars/{temp.pk}/").content.decode()
    check("opted-in owner name appears on detail page", "Zztest Hiddenowner" in thtml)
    check("opted-in city appears on detail page", "Zztestville" in thtml)
finally:
    temp.delete()
check("temp car cleaned up", Car.objects.count() == 266,
      f"(got {Car.objects.count()})")

# Auth + admin wiring
r = client.get("/accounts/login/")
check("login page 200", r.status_code == 200)
r = client.get("/admin/")
check("admin redirects to login", r.status_code == 302)

print()
if failures:
    print("FAILURES:", failures)
    raise SystemExit(1)
print("ALL CHECKS PASSED")
