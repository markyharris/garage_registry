"""Prototype verification checks (run with: .venv/bin/python verify.py)."""
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.test import Client  # noqa: E402

from registry.models import Car, Photo, Registry, ResearchLink  # noqa: E402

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
    # Since Dec 16, 2026 the label cell wraps the value in a link to
    # the filtered car list; the row's label/count/share adjacency is
    # what this check pins, with or without the anchor.
    pattern = rf"<td>(?:<a[^>]*>)?{re.escape(value)}(?:</a>)?</td><td>{n}</td><td>{pct:.1f}%</td>"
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
    # The stored choice keys ride along in the summary rows' filter
    # links (?status=unknown) since Dec 16, 2026; a junk owner named
    # exactly a key ("unknown") is the same false positive as one
    # named exactly a label.
    | {value for value, _ in Car.Status.choices}
    | {value for value, _ in Car.Transmission.choices}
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
    re.search(rf"<td>(?:<a[^>]*>)?Unknown(?:</a>)?</td><td>{reg_total}</td><td>100\.0%</td>", shtml) is not None,
)
check("summary has by-transmission table", "Cars by transmission" in shtml)
check(
    "summary transmission row: Unknown = whole registry",
    len(re.findall(rf"<td>(?:<a[^>]*>)?Unknown(?:</a>)?</td><td>{reg_total}</td>", shtml)) >= 2,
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
    transmission="manual",
    variant="Test-spec",
    engine_number="ENG-ZZ-1",
    body_number="BODY-ZZ-1",
    show_owner_name=False,
    show_city=False,
    # Approved explicitly, like the legacy importer sets for live cars —
    # unapproved cars are not public (phase 2), and this check is about
    # display preferences on a public page.
    moderation_status="approved",
)
try:
    r = client.get(f"/r/fiat-x1-9/cars/{temp.pk}/")
    thtml = r.content.decode()
    check("temp car detail 200", r.status_code == 200)
    check("hidden owner name absent from detail page", "Zztest Hiddenowner" not in thtml)
    check("hidden city absent from detail page", "Zztestville" not in thtml)
    check("detail shows status label", "Driving / on the road" in thtml)
    check("detail shows transmission label", "<dd>Manual</dd>" in thtml)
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

# ------------------------------------------------------------- Phase 2
# Accounts, email verification, claims, moderation, owner editing,
# submissions, uploads, lifecycle, flags — and a privacy scan over
# every new page. Everything created here is removed again at the
# end, restoring the pristine 266-car / 84-photo database.
import io  # noqa: E402

from django.conf import settings as _dj_settings  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.core import mail  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.utils.encoding import force_bytes  # noqa: E402
from django.utils.http import urlsafe_base64_encode  # noqa: E402
from PIL import Image as PILImage  # noqa: E402

from registry.models import (  # noqa: E402
    AccountProfile,
    ClaimRequest,
    Flag,
)
from registry.tokens import email_verification_token  # noqa: E402
from django.utils import timezone  # noqa: E402

# Capture mail in-process so moderator notifications can be checked.
_dj_settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

User = get_user_model()
ZZ_PASSWORD = "Phase2-Test!pass9"
scan_bodies = {}  # label -> HTML, privacy-scanned at the end of phase 2
created_cars = []
uploaded_photos = []


def zz_signup(username, email):
    c = Client()
    resp = c.post("/accounts/signup/", {
        "username": username, "email": email,
        "password1": ZZ_PASSWORD, "password2": ZZ_PASSWORD,
    })
    return c, resp


def zz_verify_link(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    return f"/accounts/verify-email/{uid}/{token}/"


def zz_png():
    buf = io.BytesIO()
    PILImage.new("RGB", (12, 12), (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


def zz_car_form_data(car, **overrides):
    data = {}
    for field in (
        "year", "country", "state", "city", "title_designation",
        "owner_name", "registered", "titled", "history", "url",
        "status", "variant", "transmission", "engine_size",
        "engine_number", "body_number", "fuel_delivery", "build_date",
        "mileage", "orig_color_int", "orig_color_ext",
        "curr_color_int", "curr_color_ext",
    ):
        value = getattr(car, field)
        data[field] = "" if value is None else str(value)
    for field in ("show_owner_name", "show_city", "allow_contact"):
        if getattr(car, field):
            data[field] = "on"
    # The dropdown-with-other fields post the way a browser does:
    # a standard value as itself, anything else as Other + type-in.
    from registry.forms import DROPDOWN_WITH_OTHER_FIELDS, OTHER_CHOICE
    for field, standard in DROPDOWN_WITH_OTHER_FIELDS.items():
        value = data[field]
        if value and value not in standard:
            data[field] = OTHER_CHOICE
            data[f"{field}_other"] = value
    data.update(overrides)
    return data


# Four legacy cars with on-file emails to exercise the claim paths.
zz_cars = list(
    Car.objects.exclude(owner_email_private="").exclude(vin="")
    .order_by("pk")[:4]
)
car_a, car_b, car_c, car_d = zz_cars
car_a_orig = {
    "city": car_a.city, "status": car_a.status,
    "mileage": car_a.mileage, "show_city": car_a.show_city,
    "variant": car_a.variant,
}
car_b_orig = {
    "owner_email_private": car_b.owner_email_private,
    "status": car_b.status,
}

# Moderator account (created directly; moderation needs no signup).
mod_user = User.objects.create_user(
    username="zzmod", email="zzmod@example.test", password=ZZ_PASSWORD
)
reg.moderators.add(mod_user)
mod_client = Client()
mod_client.login(username="zzmod", password=ZZ_PASSWORD)

try:
    # --- Signup -----------------------------------------------------
    r = client.get("/accounts/signup/")
    check("signup page 200", r.status_code == 200)
    owner_client, r = zz_signup("zzowner", car_a.owner_email_private.upper())
    check("signup redirects (account created, signed in)",
          r.status_code == 302, f"(got {r.status_code})")
    owner_user = User.objects.get(username="zzowner")
    check("signup stored the email", owner_user.email.lower()
          == car_a.owner_email_private.lower())
    check("new account starts unverified",
          not AccountProfile.objects.get(user=owner_user).email_verified)
    r = owner_client.get("/my-cars/")
    check("my cars page 200 for new user", r.status_code == 200)
    scan_bodies["my cars (fresh account)"] = r.content.decode()

    # --- Unverified + matching email = queued, NOT instant ----------
    r = owner_client.get(f"/r/fiat-x1-9/cars/{car_a.pk}/claim/")
    check("claim page 200", r.status_code == 200)
    scan_bodies["claim page (car A, owner)"] = r.content.decode()
    owner_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/claim/",
        {"note": "My car, honestly."},
    )
    car_a.refresh_from_db()
    check("unverified matching claim is NOT instant",
          car_a.claimed_by_id is None)
    queued = ClaimRequest.objects.filter(
        car=car_a, user=owner_user, status="pending"
    )
    check("unverified matching claim queued for moderators",
          queued.count() == 1)

    # --- Email verification ------------------------------------------
    # The token recipe must not fold in last_login: the emailed link
    # is minted at signup, and the sign-in that usually follows must
    # not kill it. (Jim Decker's first link died this way, Dec 2026;
    # the resend, minted after his sign-in, worked.)
    probe_token = email_verification_token.make_token(owner_user)
    original_login = owner_user.last_login
    owner_user.last_login = timezone.now()
    owner_user.save(update_fields=["last_login"])
    check("verification token survives a sign-in before the click",
          email_verification_token.check_token(owner_user, probe_token))
    owner_user.last_login = original_login
    owner_user.save(update_fields=["last_login"])
    r = Client().get(f"/accounts/verify-email/{urlsafe_base64_encode(force_bytes(owner_user.pk))}/bogus-token/")
    check("bogus verification link rejected",
          not AccountProfile.objects.get(user=owner_user).email_verified)
    r = Client().get(zz_verify_link(owner_user))
    check("verification link redirects", r.status_code == 302)
    check("account verified after link",
          AccountProfile.objects.get(user=owner_user).email_verified)
    owner_user = User.objects.get(pk=owner_user.pk)
    check("verification token dies once the address is verified",
          not email_verification_token.check_token(owner_user, probe_token))

    # --- Instant claim once verified (case-insensitive match) --------
    owner_client.post(f"/r/fiat-x1-9/cars/{car_a.pk}/claim/", {"note": ""})
    car_a.refresh_from_db()
    check("verified matching claim is instant",
          car_a.claimed_by_id == owner_user.pk)
    check("earlier queued claim auto-closed by instant claim",
          ClaimRequest.objects.filter(
              car=car_a, user=owner_user, status="pending"
          ).count() == 0)

    # --- One owner, several cars --------------------------------------
    car_b.owner_email_private = owner_user.email
    car_b.save(update_fields=["owner_email_private"])
    owner_client.post(f"/r/fiat-x1-9/cars/{car_b.pk}/claim/", {"note": ""})
    car_b.refresh_from_db()
    check("same owner can claim a second car",
          car_b.claimed_by_id == owner_user.pk)
    r = owner_client.get("/my-cars/")
    body = r.content.decode()
    check("my cars lists both owned cars",
          car_a.vin in body and car_b.vin in body)
    scan_bodies["my cars (two cars)"] = body

    # --- Owner editing, both cars --------------------------------------
    r = owner_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/edit/",
        zz_car_form_data(car_a, city="Zz Owner City", show_city="on",
                         status="driving", mileage="424242"),
    )
    check("owner edit redirects", r.status_code == 302)
    car_a.refresh_from_db()
    check("owner edit persisted (city/status/mileage)",
          car_a.city == "Zz Owner City" and car_a.status == "driving"
          and car_a.mileage == 424242)
    body = client.get(f"/r/fiat-x1-9/cars/{car_a.pk}/").content.decode()
    check("edited city shows publicly (show_city on)",
          "Zz Owner City" in body)
    check("edited mileage shows publicly", "424242" in body)
    owner_client.post(
        f"/r/fiat-x1-9/cars/{car_b.pk}/edit/",
        zz_car_form_data(car_b, variant="Zz B Variant"),
    )
    car_b.refresh_from_db()
    check("owner can edit the second car too",
          car_b.variant == "Zz B Variant")

    # --- Non-owner edit/upload refusal ---------------------------------
    stranger_client, _ = zz_signup("zzstranger", "zzstranger@example.test")
    stranger = User.objects.get(username="zzstranger")
    Client().get(zz_verify_link(stranger))
    r = stranger_client.get(f"/r/fiat-x1-9/cars/{car_a.pk}/edit/")
    check("non-owner GET edit refused (403)", r.status_code == 403)
    r = stranger_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/edit/",
        zz_car_form_data(car_a, city="Zz Hijack City"),
    )
    check("non-owner POST edit refused (403)", r.status_code == 403)
    car_a.refresh_from_db()
    check("refused edit changed nothing", car_a.city == "Zz Owner City")
    r = client.get(f"/r/fiat-x1-9/cars/{car_a.pk}/edit/")
    check("anonymous edit redirects to login", r.status_code == 302)
    body = owner_client.get(
        f"/r/fiat-x1-9/cars/{car_a.pk}/edit/").content.decode()
    check("edit page spells out the two photo steps",
          "Step 1" in body and "Step 2" in body
          and "now press Upload photos" in body)

    # --- Photo uploads ---------------------------------------------------
    photos_before = Photo.objects.count()
    r = owner_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/photos/add/",
        {"image": SimpleUploadedFile("zz.png", zz_png(),
                                     content_type="image/png"),
         "caption": "Zz uploaded photo"},
    )
    check("owner photo upload redirects", r.status_code == 302)
    check("photo stored", Photo.objects.count() == photos_before + 1)
    new_photo = car_a.photos.order_by("-id").first()
    uploaded_photos.append(new_photo)
    body = client.get(f"/r/fiat-x1-9/cars/{car_a.pk}/").content.decode()
    check("uploaded photo shows on detail page",
          "Zz uploaded photo" in body)
    r = client.get(new_photo.image.url)
    check("uploaded photo serves 200", r.status_code == 200)
    r = owner_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/photos/add/",
        {"image": SimpleUploadedFile("zz.jpg", b"definitely not an image",
                                     content_type="image/jpeg"),
         "caption": "bad"},
    )
    check("non-image upload rejected",
          Photo.objects.count() == photos_before + 1)
    big = io.BytesIO()
    PILImage.new("RGB", (1600, 1200), (10, 20, 30)).save(big, "BMP")
    check("oversize fixture really is over 5 MB", len(big.getvalue()) > 5 * 1024 * 1024)
    owner_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/photos/add/",
        {"image": SimpleUploadedFile("zz.bmp", big.getvalue(),
                                     content_type="image/bmp"),
         "caption": "big"},
    )
    check("oversize upload rejected",
          Photo.objects.count() == photos_before + 1)
    r = stranger_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/photos/add/",
        {"image": SimpleUploadedFile("zz.png", zz_png(),
                                     content_type="image/png"),
         "caption": "not mine"},
    )
    check("non-owner upload refused (403)", r.status_code == 403)
    check("refused upload stored nothing",
          Photo.objects.count() == photos_before + 1)

    # --- Batch upload and reordering -------------------------------------
    r = owner_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/photos/add/",
        {"image": [SimpleUploadedFile("zz1.png", zz_png(),
                                      content_type="image/png"),
                   SimpleUploadedFile("zz2.png", zz_png(),
                                      content_type="image/png")],
         "caption": "Zz batch"},
    )
    check("batch upload redirects", r.status_code == 302)
    check("batch upload stored both",
          Photo.objects.count() == photos_before + 3)
    uploaded_photos.extend(
        Photo.objects.filter(car=car_a, caption="Zz batch"))
    first_photo = car_a.photos.first()
    r = owner_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/photos/{first_photo.pk}/move/later/")
    check("photo move redirects", r.status_code == 302)
    check("photo move changed which photo is first",
          car_a.photos.first().pk != first_photo.pk)
    r = stranger_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/photos/{first_photo.pk}/move/later/")
    check("non-owner photo move refused (403)", r.status_code == 403)

    # --- Sold: record stays, claim released ------------------------------
    owner_client.post(f"/r/fiat-x1-9/cars/{car_b.pk}/sold/", {})
    car_b.refresh_from_db()
    check("mark-sold sets status to sold", car_b.status == "sold")
    check("mark-sold releases the claim", car_b.claimed_by_id is None)
    body = owner_client.get("/my-cars/").content.decode()
    check("sold car leaves my cars", car_b.vin not in body)
    body = client.get(f"/r/fiat-x1-9/cars/{car_b.pk}/").content.decode()
    check("sold car still public, showing Sold", "Sold" in body)

    # --- Sold car claimed by the next owner: status note -----------------
    owner_client.post(f"/r/fiat-x1-9/cars/{car_b.pk}/claim/", {"note": ""})
    car_b.refresh_from_db()
    check("sold car can be claimed again",
          car_b.claimed_by_id == owner_user.pk)
    body = owner_client.get("/my-cars/").content.decode()
    check("instant claim of a sold car flags the stale status",
          "status still shows as sold" in body)
    check("my cars shows the new-owner status note", "New owner?" in body)
    car_b.status = "driving"
    car_b.save(update_fields=["status"])
    body = owner_client.get("/my-cars/").content.decode()
    check("status note clears once the status is updated",
          "New owner?" not in body)
    owner_client.post(f"/r/fiat-x1-9/cars/{car_b.pk}/sold/", {})
    car_b.refresh_from_db()
    check("car re-sold for the sections below",
          car_b.status == "sold" and car_b.claimed_by_id is None)

    # --- Queued claim: moderator approve / reject -------------------------
    outbox_before = len(mail.outbox)
    stranger_client.post(
        f"/r/fiat-x1-9/cars/{car_c.pk}/claim/",
        {"note": "Zz claim note C"},
    )
    car_c.refresh_from_db()
    check("mismatched claim is not instant", car_c.claimed_by_id is None)
    claim_c = ClaimRequest.objects.get(
        car=car_c, user=stranger, status="pending"
    )
    check("moderators notified by email of the queued claim",
          any("zzmod@example.test" in msg.to
              for msg in mail.outbox[outbox_before:]))
    check("claim notification email links the moderation queue",
          any("Moderation queue:" in msg.body
              and "/moderation/" in msg.body
              for msg in mail.outbox[outbox_before:]))
    r = mod_client.get("/moderation/")
    check("moderation queue 200 for moderator", r.status_code == 200)
    scan_bodies["moderation queue (claim pending)"] = r.content.decode()
    check("queue shows the pending claim", "Zz claim note C" in r.content.decode())
    r = owner_client.get("/moderation/")
    check("queue refused for non-moderator (403)", r.status_code == 403)
    mod_client.post("/moderation/", {
        "action": "claim_approve", "claim_id": str(claim_c.pk),
    })
    claim_c.refresh_from_db()
    car_c.refresh_from_db()
    check("moderator approve marks claim approved",
          claim_c.status == "approved" and claim_c.decided_by_id == mod_user.pk
          and claim_c.decided_at is not None)
    check("moderator approve assigns the car",
          car_c.claimed_by_id == stranger.pk)

    stranger_client.post(
        f"/r/fiat-x1-9/cars/{car_d.pk}/claim/",
        {"note": "Zz claim note D"},
    )
    claim_d = ClaimRequest.objects.get(
        car=car_d, user=stranger, status="pending"
    )
    mod_client.post("/moderation/", {
        "action": "claim_reject", "claim_id": str(claim_d.pk),
    })
    claim_d.refresh_from_db()
    car_d.refresh_from_db()
    check("moderator reject marks claim rejected",
          claim_d.status == "rejected")
    check("rejected claim leaves the car unclaimed",
          car_d.claimed_by_id is None)
    r = stranger_client.get(f"/r/fiat-x1-9/cars/{car_d.pk}/claim/")
    scan_bodies["claim page (car D, stranger)"] = r.content.decode()
    r = stranger_client.get(f"/r/fiat-x1-9/cars/{car_a.pk}/report/")
    scan_bodies["report page (car A)"] = r.content.decode()

    # --- Add a car: pending until approved (auto-approve off) ------------
    check("auto-approve defaults off", not reg.auto_approve_cars)
    r = stranger_client.post("/r/fiat-x1-9/add/", {
        "vin": "ZZSUBMIT001", "year": "1981",
        "owner_name": "Zz Submitter",
        "status": "unknown", "transmission": "unknown",
    })
    check("submission redirects", r.status_code == 302)
    submitted = Car.objects.get(vin="ZZSUBMIT001")
    created_cars.append(submitted)
    check("submission is pending and attributed",
          submitted.moderation_status == "pending"
          and submitted.submitted_by_id == stranger.pk)
    body = client.get("/r/fiat-x1-9/?q=ZZSUBMIT001").content.decode()
    # The search box echoes the query string itself, so the privacy
    # property is that the search surfaces no car — like phase 1's
    # hidden-name search check.
    check("pending car hidden from public list",
          "No cars match" in body
          and f"/cars/{submitted.pk}/" not in body)
    r = client.get(f"/r/fiat-x1-9/cars/{submitted.pk}/")
    check("pending car detail 404s publicly", r.status_code == 404)
    body = client.get("/r/fiat-x1-9/summary/").content.decode()
    check("pending car excluded from summary totals",
          "<td>266</td>" in body)
    body = stranger_client.get("/my-cars/").content.decode()
    check("submitter sees own pending car in my cars",
          "ZZSUBMIT001" in body and "Pending" in body)
    scan_bodies["my cars (submitter, pending car)"] = body
    r = mod_client.get("/moderation/")
    check("queue shows the pending car",
          "ZZSUBMIT001" in r.content.decode())
    scan_bodies["moderation queue (car pending)"] = r.content.decode()
    mod_client.post("/moderation/", {
        "action": "car_approve", "car_id": str(submitted.pk),
    })
    submitted.refresh_from_db()
    check("moderator approves the submitted car",
          submitted.moderation_status == "approved")
    r = client.get(f"/r/fiat-x1-9/cars/{submitted.pk}/")
    check("approved car becomes public", r.status_code == 200)

    # --- Soft VIN warning: advise, never block ------------------------------
    def submit_and_read(vin):
        outbox_before = len(mail.outbox)
        stranger_client.post("/r/fiat-x1-9/add/", {
            "vin": vin, "year": "1982", "owner_name": "Zz Vin",
            "status": "unknown", "transmission": "unknown",
        })
        car = Car.objects.get(vin=vin)
        created_cars.append(car)
        body = stranger_client.get("/my-cars/").content.decode()
        review_mail = next(
            (m for m in mail.outbox[outbox_before:] if vin in m.body), None
        )
        return car, body, review_mail

    # North American format with a flipped check digit (the known-good
    # ...A1C... example computes; ...A0C... cannot).
    car, body, review_mail = submit_and_read("ZFABS00A0C7146535")
    check("bad check digit still submits",
          car.moderation_status == "pending")
    check("bad check digit warns the submitter",
          "check digit doesn" in body)
    check("bad check digit noted to moderators",
          review_mail is not None and "VIN note" in review_mail.body)
    check("car review email links the moderation queue",
          review_mail is not None
          and "Moderation queue:" in review_mail.body
          and "/moderation/" in review_mail.body)
    # European format: position 9 is a fixed 0, no warning.
    car, body, review_mail = submit_and_read("ZFA128AS000137301")
    check("european-format VIN earns no warning",
          "Note on the VIN" not in body
          and review_mail is not None
          and "VIN note" not in review_mail.body)
    # Pre-1981 chassis number: prefix only, no warning.
    car, body, review_mail = submit_and_read("128AS0999999")
    check("128AS chassis number earns no warning",
          "Note on the VIN" not in body)
    # No known format at all: generic warning, still submitted.
    car, body, review_mail = submit_and_read("ZZXYZ12345")
    check("unknown format still submits",
          car.moderation_status == "pending")
    check("unknown format warns the submitter",
          "match a known X1/9 number format" in body)

    # --- VIN duplicate guard ------------------------------------------------
    count_before = Car.objects.count()
    r = stranger_client.post("/r/fiat-x1-9/add/", {
        "vin": car_a.vin.lower(), "year": "1979",
        "owner_name": "Zz Duplicate",
        "status": "unknown", "transmission": "unknown",
    })
    check("duplicate VIN submission re-renders the form",
          r.status_code == 200)
    check("duplicate VIN message points at claiming instead",
          "already in this registry" in r.content.decode())
    check("duplicate VIN created no car",
          Car.objects.count() == count_before)

    # --- Withdraw a pending submission ---------------------------------------
    stranger_client.post("/r/fiat-x1-9/add/", {
        "vin": "ZZWITHDRAW1", "year": "1982", "owner_name": "Zz W", "status": "unknown", "transmission": "unknown",
    })
    withdrawn = Car.objects.get(vin="ZZWITHDRAW1")
    created_cars.append(withdrawn)
    stranger_client.post(
        f"/r/fiat-x1-9/cars/{withdrawn.pk}/withdraw/", {}
    )
    check("submitter can withdraw a pending car",
          not Car.objects.filter(vin="ZZWITHDRAW1").exists())

    # --- Auto-approve toggle ---------------------------------------------------
    mod_client.post("/moderation/", {
        "action": "toggle_auto_approve", "registry_id": str(reg.pk),
    })
    reg.refresh_from_db()
    check("moderator can turn auto-approve on", reg.auto_approve_cars)
    stranger_client.post("/r/fiat-x1-9/add/", {
        "vin": "ZZAUTO001", "year": "1983", "owner_name": "Zz Auto", "status": "unknown", "transmission": "unknown",
    })
    auto_car = Car.objects.get(vin="ZZAUTO001")
    created_cars.append(auto_car)
    check("verified submission auto-approved when toggle on",
          auto_car.moderation_status == "approved")
    r = client.get(f"/r/fiat-x1-9/cars/{auto_car.pk}/")
    check("auto-approved car is immediately public",
          r.status_code == 200)
    newbie_client, _ = zz_signup("zznewbie", "zznewbie@example.test")
    newbie_client.post("/r/fiat-x1-9/add/", {
        "vin": "ZZAUTO002", "year": "1984", "owner_name": "Zz New", "status": "unknown", "transmission": "unknown",
    })
    gated_car = Car.objects.get(vin="ZZAUTO002")
    created_cars.append(gated_car)
    check("unverified submission stays pending even with toggle on",
          gated_car.moderation_status == "pending")
    mod_client.post("/moderation/", {
        "action": "toggle_auto_approve", "registry_id": str(reg.pk),
    })
    reg.refresh_from_db()
    check("moderator can turn auto-approve back off",
          not reg.auto_approve_cars)

    # --- Report an issue ---------------------------------------------------------
    r = client.get(f"/r/fiat-x1-9/cars/{car_a.pk}/report/")
    check("anonymous report redirects to login", r.status_code == 302)
    stranger_client.post(
        f"/r/fiat-x1-9/cars/{car_a.pk}/report/",
        {"note": "Zz flag note: mileage looks wrong"},
    )
    flag = Flag.objects.get(car=car_a, status="open")
    check("flag filed and open", flag.reporter_id == stranger.pk)
    r = mod_client.get("/moderation/")
    check("flag appears in the moderation queue",
          "Zz flag note" in r.content.decode())
    scan_bodies["moderation queue (flag open)"] = r.content.decode()
    mod_client.post("/moderation/", {
        "action": "flag_close", "flag_id": str(flag.pk),
    })
    flag.refresh_from_db()
    check("moderator can close a flag",
          flag.status == "closed" and flag.closed_by_id == mod_user.pk)

    # --- Password reset flow is wired ----------------------------------------------
    r = client.get("/accounts/password_reset/")
    check("password reset page 200", r.status_code == 200)
    scan_bodies["password reset page"] = r.content.decode()
    scan_bodies["signup page"] = client.get("/accounts/signup/").content.decode()
    r = owner_client.get(f"/r/fiat-x1-9/cars/{car_a.pk}/edit/")
    scan_bodies["edit page (car A, owner)"] = r.content.decode()
    r = stranger_client.get("/r/fiat-x1-9/add/")
    scan_bodies["add-a-car page"] = r.content.decode()

    # --- Opted-out owner name must not leak on phase 2 pages -------------------------
    ghost = Car.objects.create(
        registry=reg, vin="ZZGHOSTVIN999", year="1980",
        owner_name="Zz Ghost Owner", moderation_status="approved",
        show_owner_name=False,
    )
    created_cars.append(ghost)
    ghost_leaks = []
    for label, body in {
        "list": client.get("/r/fiat-x1-9/?q=ZZGHOSTVIN999").content.decode(),
        "detail": client.get(f"/r/fiat-x1-9/cars/{ghost.pk}/").content.decode(),
        "my cars (stranger)": stranger_client.get("/my-cars/").content.decode(),
    }.items():
        if "Zz Ghost Owner" in body:
            ghost_leaks.append(label)
    check("opted-out owner name leaks nowhere (phase 2 pages)",
          not ghost_leaks, f"(leaks: {ghost_leaks})")

    # --- Full privacy scan: every page, old and new ----------------------------------
    all_bodies = dict(scan_bodies)
    all_bodies["home"] = client.get("/").content.decode()
    all_bodies["list page 1"] = client.get("/r/fiat-x1-9/").content.decode()
    all_bodies["summary"] = client.get("/r/fiat-x1-9/summary/").content.decode()
    all_bodies["detail car A (anon)"] = client.get(
        f"/r/fiat-x1-9/cars/{car_a.pk}/").content.decode()
    email_leaks = []
    for label, body in all_bodies.items():
        for e in emails:
            if e in body:
                email_leaks.append((label, e))
    check("no private owner email on ANY page (old or new)",
          not email_leaks, f"(leaks: {email_leaks[:3]})")
finally:
    # Restore the pristine database: delete everything phase 2 made.
    for photo in uploaded_photos:
        photo.image.delete(save=False)
        photo.delete()
    for car in created_cars:
        for photo in list(car.photos.all()):
            photo.image.delete(save=False)
        car.delete()
    Car.objects.filter(pk=car_a.pk).update(
        city=car_a_orig["city"], status=car_a_orig["status"],
        mileage=car_a_orig["mileage"], show_city=car_a_orig["show_city"],
        variant=car_a_orig["variant"],
    )
    Car.objects.filter(pk=car_b.pk).update(
        owner_email_private=car_b_orig["owner_email_private"],
        status=car_b_orig["status"],
    )
    Registry.objects.filter(pk=reg.pk).update(auto_approve_cars=False)
    # Deleting the test users cascades their claim requests and flags
    # and nulls claimed_by / submitted_by on any car they touched.
    User.objects.filter(username__startswith="zz").delete()

check("phase 2 cleanup: car count back to 266",
      Car.objects.count() == 266, f"(got {Car.objects.count()})")
check("phase 2 cleanup: photo count back to 84",
      Photo.objects.count() == 84, f"(got {Photo.objects.count()})")
check("phase 2 cleanup: test users removed",
      User.objects.filter(username__startswith="zz").count() == 0)
check("phase 2 cleanup: no claim requests left",
      ClaimRequest.objects.count() == 0)
check("phase 2 cleanup: no flags left", Flag.objects.count() == 0)
check("phase 2 cleanup: no car left claimed",
      Car.objects.filter(claimed_by__isnull=False).count() == 0)
check("phase 2 cleanup: auto-approve off again",
      not Registry.objects.get(slug="fiat-x1-9").auto_approve_cars)
check("phase 2 cleanup: car B email restored",
      Car.objects.get(pk=car_b.pk).owner_email_private
      == car_b_orig["owner_email_private"])

# ------------------------------------------------------- List page controls
# Sortable columns, the page-size selector (10 / 50 / 100 / All) and
# photo thumbnails on the public car list. Runs against the pristine
# 266-car registry restored by the phase 2 cleanup above.
from html import unescape as html_unescape  # noqa: E402

from django.db.models import Q as LsQ  # noqa: E402


def ls_rows(page_html):
    tbody = page_html.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    return re.findall(r"<tr>(.*?)</tr>", tbody, re.S)


def ls_cells(row_html):
    # Cell order: thumb, year, VIN, owner, city, state, country,
    # status, details link.
    return [
        html_unescape(re.sub(r"<[^>]+>", "", cell)).strip()
        for cell in re.findall(r"<td[^>]*>(.*?)</td>", row_html, re.S)
    ]


def ls_row_for(page_html, car):
    for row in ls_rows(page_html):
        if f"/cars/{car.pk}/" in row:
            return row
    return ""


def ls_expected(values, descending=False):
    """The ordering the view must produce, computed independently in
    plain Python: case-insensitive, stable, blanks last either way."""
    vals = [v.strip() for v in values]
    nonblank = sorted(
        (v for v in vals if v), key=str.lower, reverse=descending
    )
    return nonblank + [v for v in vals if not v]


ls_approved = Car.objects.filter(
    registry=reg, moderation_status="approved"
).order_by("legacy_id", "id")

# Default page size is 50 now.
r = client.get("/r/fiat-x1-9/")
ls_default_html = r.content.decode()
check("list default page size is 50",
      len(ls_rows(ls_default_html)) == 50,
      f"(got {len(ls_rows(ls_default_html))})")

# Sort by year: the whole 266-car sequence, both directions.
ls_years = list(ls_approved.values_list("year", flat=True))
r = client.get("/r/fiat-x1-9/?sort=year&dir=asc&per_page=all")
ls_asc_html = r.content.decode()
ls_asc_years = [ls_cells(row)[1] for row in ls_rows(ls_asc_html)]
check("sort=year asc returns all 266 rows", len(ls_asc_years) == 266)
check("sort=year ascending order is correct",
      ls_asc_years == ls_expected(ls_years),
      f"(first rows: {ls_asc_years[:3]})")
check("sort=year asc shows the up indicator", "Year ▲" in ls_asc_html)
r = client.get("/r/fiat-x1-9/?sort=year&dir=desc&per_page=all")
ls_desc_html = r.content.decode()
ls_desc_years = [ls_cells(row)[1] for row in ls_rows(ls_desc_html)]
check("sort=year descending order is correct",
      ls_desc_years == ls_expected(ls_years, descending=True),
      f"(first rows: {ls_desc_years[:3]})")
check("sort=year desc shows the down indicator", "Year ▼" in ls_desc_html)

# Sort by owner name.
ls_owners = list(ls_approved.values_list("owner_name", flat=True))
r = client.get("/r/fiat-x1-9/?sort=owner&dir=asc&per_page=all")
ls_got_owners = [ls_cells(row)[3] for row in ls_rows(r.content.decode())]
check("sort=owner ascending order is correct",
      ls_got_owners == ls_expected(ls_owners),
      f"(first rows: {ls_got_owners[:3]})")

# Sort by status (all legacy cars are "unknown", so this is a smoke
# check that the column sorts without erroring).
r = client.get("/r/fiat-x1-9/?sort=status&dir=asc&per_page=all")
check("sort=status returns 200 with all rows",
      r.status_code == 200 and len(ls_rows(r.content.decode())) == 266)

# Page sizes.
r = client.get("/r/fiat-x1-9/?per_page=10")
ls_p10 = r.content.decode()
check("per_page=10 shows 10 rows", len(ls_rows(ls_p10)) == 10)
check("per_page=10 paginates to 27 pages", "Page 1 of 27" in ls_p10)
r = client.get("/r/fiat-x1-9/?per_page=100")
ls_p100 = r.content.decode()
check("per_page=100 shows 100 rows", len(ls_rows(ls_p100)) == 100)
check("per_page selector marks 100 selected",
      '<option value="100" selected>' in ls_p100)
r = client.get("/r/fiat-x1-9/?per_page=all")
ls_pall = r.content.decode()
check("per_page=all shows all 266 rows on one page",
      len(ls_rows(ls_pall)) == 266 and "Page 1 of 1" in ls_pall)
check("per_page selector marks All selected",
      '<option value="all" selected>' in ls_pall)

# Search + sort + page size compose, and each control's links/forms
# carry the other controls' state. The term is picked from the data:
# a year whose full search-match set (the view's own Q) is 11..100.
ls_term, ls_matches = None, None
for ls_year in (
    ls_approved.values("year").annotate(n=Count("id"))
    .order_by("-n").values_list("year", flat=True)
):
    ls_found = ls_approved.filter(
        LsQ(vin__icontains=ls_year)
        | LsQ(owner_name__icontains=ls_year, show_owner_name=True)
        | LsQ(country__icontains=ls_year)
        | LsQ(year__icontains=ls_year)
    )
    if 11 <= ls_found.count() <= 100:
        ls_term, ls_matches = ls_year, ls_found
        break
check("compose fixture: found a search term with 11..100 matches",
      ls_term is not None)
if ls_term is not None:
    r = client.get(
        f"/r/fiat-x1-9/?q={ls_term}&sort=year&dir=desc&per_page=10"
    )
    ls_comp = r.content.decode()
    check("search+sort+per_page returns 200", r.status_code == 200)
    check("search+sort+per_page count text matches the filtered total",
          f"{ls_matches.count()} cars found" in ls_comp,
          f"(ORM: {ls_matches.count()})")
    ls_comp_rows = ls_rows(ls_comp)
    check("search+sort+per_page shows 10 rows", len(ls_comp_rows) == 10)
    ls_comp_years = [ls_cells(row)[1] for row in ls_comp_rows]
    ls_exp_years = ls_expected(
        list(ls_matches.order_by("legacy_id", "id")
             .values_list("year", flat=True)),
        descending=True,
    )
    check("search+sort+per_page first page is the sorted top 10",
          ls_comp_years == ls_exp_years[:10],
          f"(got {ls_comp_years[:3]}, want {ls_exp_years[:3]})")
    ls_next = re.search(r'href="([^"]*page=2")', ls_comp)
    check("pagination Next link keeps q, sort, dir and per_page",
          ls_next is not None
          and f"q={ls_term}" in ls_next.group(1)
          and "sort=year" in ls_next.group(1)
          and "dir=desc" in ls_next.group(1)
          and "per_page=10" in ls_next.group(1),
          f"({ls_next.group(1) if ls_next else 'no Next link'})")
    ls_vin_link = re.search(r'href="([^"]*sort=vin[^"]*)"', ls_comp)
    check("sort header link keeps q and per_page",
          ls_vin_link is not None
          and f"q={ls_term}" in ls_vin_link.group(1)
          and "per_page=10" in ls_vin_link.group(1))
    check("search/view forms carry each other's state as hidden inputs",
          f'name="q" value="{ls_term}"' in ls_comp
          and 'name="sort" value="year"' in ls_comp
          and 'name="dir" value="desc"' in ls_comp
          and 'name="per_page" value="10"' in ls_comp)

# Garbage parameters fall back gracefully.
r = client.get("/r/fiat-x1-9/?sort=bogus&dir=sideways&per_page=banana")
ls_garbage = r.content.decode()
check("garbage sort/dir/per_page still returns 200", r.status_code == 200)
check("garbage per_page falls back to 50 rows",
      len(ls_rows(ls_garbage)) == 50)
check("garbage sort falls back to the default ordering",
      ls_cells(ls_rows(ls_garbage)[0])[2]
      == ls_cells(ls_rows(ls_default_html)[0])[2])
r = client.get("/r/fiat-x1-9/?per_page=7")
check("unoffered per_page=7 falls back to 50 rows",
      len(ls_rows(r.content.decode())) == 50)

# Photo thumbnails: car 106 has X19.jpg; car 179 has no photo.
r = client.get("/r/fiat-x1-9/?q=Melancon&per_page=all")
ls_row106 = ls_row_for(r.content.decode(), car106)
check("car 106 found in the list", bool(ls_row106))
check("car with a photo renders a thumbnail img", "<img" in ls_row106)
check("thumbnail points at the car's photo",
      "/media/cars/" in ls_row106 and "X19" in ls_row106)
check("thumbnail is lazy-loaded", 'loading="lazy"' in ls_row106)
check("thumbnail links to the car's detail page",
      f'href="/r/fiat-x1-9/cars/{car106.pk}/"' in ls_row106)
car179 = Car.objects.get(legacy_id=179)
r = client.get(f"/r/fiat-x1-9/?q={car179.vin}&per_page=all")
ls_row179 = ls_row_for(r.content.decode(), car179)
check("car 179 found in the list", bool(ls_row179))
check("photoless car renders no img in its row",
      "<img" not in ls_row179)

# ------------------------------------------------------- Registry logos
# The make's corporate logo appears next to the registry title and as
# the favicon on that registry's pages. Resolution: uploaded logo
# field, else a bundled static file named after the slug, else none.
fiat = Registry.objects.get(slug="fiat-x1-9")
logo_url = fiat.logo_url
check("fiat logo resolves to the bundled static file",
      logo_url == "/static/registry/logos/fiat-x1-9.png",
      f"(got {logo_url!r})")
for label, url in (
    ("list", "/r/fiat-x1-9/"),
    ("detail", f"/r/fiat-x1-9/cars/{car106.pk}/"),
    ("summary", "/r/fiat-x1-9/summary/"),
    ("research", "/r/fiat-x1-9/research/"),
):
    r = client.get(url)
    html = r.content.decode()
    check(f"logo: {label} page favicon points at the logo",
          f'<link rel="icon" href="{logo_url}">' in html)
    check(f"logo: {label} page shows the logo next to the title",
          f'<h1><img class="registry-logo" src="{logo_url}"' in html)
    h1 = html.split("<h1>", 1)[1].split("</h1>", 1)[0]
    check(f"logo: {label} page H1 renders its title text (no raw template braces)",
          "{" not in h1 and "Fiat" in h1, f"(h1: {h1[:80]!r})")
r = client.get(logo_url)
check("logo URL itself serves 200", r.status_code == 200,
      f"({logo_url} -> {r.status_code})")
check("logo URL serves a PNG", r.headers.get("Content-Type") == "image/png")
r = client.get("/")
check("logo: home page has no logo favicon", 'rel="icon"' not in r.content.decode())
check("logo: home page has no logo img",
      '<img class="registry-logo"' not in r.content.decode())

# A registry with no logo anywhere renders cleanly without one.
plain = Registry.objects.create(
    name="Logo Less Test Registry", slug="logo-less-test",
    make="Testmake", model="Testmodel",
)
try:
    check("logo-less registry resolves to no logo", plain.logo_url == "")
    r = client.get("/r/logo-less-test/")
    html = r.content.decode()
    check("logo-less list page 200", r.status_code == 200)
    check("logo-less page has no logo favicon", 'rel="icon"' not in html)
    check("logo-less page has no logo img",
          '<img class="registry-logo"' not in html)

    # An uploaded logo takes precedence over any bundled file.
    buf = io.BytesIO()
    PILImage.new("RGB", (8, 8), (200, 0, 0)).save(buf, "PNG")
    plain.logo = SimpleUploadedFile(
        "test-logo.png", buf.getvalue(), content_type="image/png")
    plain.save()
    check("uploaded logo wins the resolution order",
          plain.logo_url.startswith("/media/registry_logos/"),
          f"(got {plain.logo_url!r})")
    r = client.get("/r/logo-less-test/")
    check("uploaded logo appears as the page favicon",
          f'<link rel="icon" href="{plain.logo_url}">' in r.content.decode())
finally:
    if plain.logo:
        plain.logo.delete(save=False)
    plain.delete()
check("logo test registry cleaned up", Registry.objects.count() == 1)

# The admin change form offers the logo upload.
client.logout()
check("admin login for the logo-form check",
      client.login(username="admin", password="admin-prototype"))
r = client.get(f"/admin/registry/registry/{fiat.pk}/change/")
check("admin registry change form includes the logo field",
      r.status_code == 200 and 'name="logo"' in r.content.decode())
client.logout()

# ------------------------------------------------------- Header registry menu
# "Summary" and "Add a car" live in the site header on every page of a
# registry (moved out of the car list body); pages with no registry in
# context show neither.
def header_of(html):
    return html.split("<header>", 1)[1].split("</header>", 1)[0]


summary_href = "/r/fiat-x1-9/summary/"
add_href = "/r/fiat-x1-9/add/"
for label, url in (
    ("list", "/r/fiat-x1-9/"),
    ("detail", f"/r/fiat-x1-9/cars/{car106.pk}/"),
    ("summary", "/r/fiat-x1-9/summary/"),
):
    r = client.get(url)
    header = header_of(r.content.decode())
    check(f"menu: {label} page header has the Summary menu link",
          f'<a href="{summary_href}">Summary</a>' in header)
    check(f"menu: {label} page header has the Add a car menu link",
          f'<a href="{add_href}">Add a car</a>' in header)

r = client.get("/r/fiat-x1-9/")
html = r.content.decode()
check("menu: list body no longer has the Summary statistics paragraph",
      "Summary statistics" not in html)
check("menu: list body no longer has the Add a car to this registry link",
      "Add a car to this registry" not in html)

r = client.get("/")
header = header_of(r.content.decode())
check("menu: home page header has the Summary menu link",
      f'<a href="{summary_href}">Summary</a>' in header)
check("menu: home page header has the Add a car menu link",
      f'<a href="{add_href}">Add a car</a>' in header)
# One menu on every page: the home page carries the same strip,
# pointing at the (first) registry; "All registries" stays gated.
check("menu: home page header has the menu strip",
      "registry-menu" in header)
check("menu: home page menu hides All registries from anonymous",
      '<a href="/">All registries</a>' not in header)
check("menu: home page menu has the Home link to the Fiat car list",
      '<a href="/r/fiat-x1-9/">Home</a>' in header)

# The header's generic "header nav { float: right }" rule also matches
# the registry menu nav; the menu's own rule must override the float or
# the menu drops below the header bar and renders white-on-white.
import os as _os, re as _re
_base_css = open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                               "registry/templates/registry/base.html")).read()
_menu_rule = _re.search(r"header \.registry-menu \{([^}]*)\}", _base_css)
check("menu: registry-menu CSS overrides the header nav float",
      bool(_menu_rule) and "float: none" in _menu_rule.group(1))

# ------------------------------------------------- Raw template syntax
# Rendered pages must never leak template syntax: no comment tags,
# variable tags, or block tags may survive into the HTML. (A multi-line
# {# #} comment is not a Django comment and renders as text — this
# guard catches that whole family.)
for label, url in (
    ("home", "/"),
    ("list", "/r/fiat-x1-9/"),
    ("detail", f"/r/fiat-x1-9/cars/{car106.pk}/"),
    ("summary", "/r/fiat-x1-9/summary/"),
    ("research", "/r/fiat-x1-9/research/"),
):
    html = client.get(url).content.decode()
    check(f"raw syntax: {label} page renders no template leftovers",
          "{#" not in html and "{{" not in html and "{%" not in html)

# ------------------------------------------- "All registries" link gate
# The "← All registries" back link on the car list is an admin
# function: it renders only for staff/superusers and for moderators
# of *that* registry — not for anonymous visitors, not for plain
# signed-in accounts, and not for moderators of other registries.
fiat_reg = Registry.objects.get(slug="fiat-x1-9")
back_link = '">&larr; All registries</a>'
try:
    def gate_client(username, **flags):
        User.objects.create_user(
            username=username, email=f"{username}@example.test",
            password=ZZ_PASSWORD, **flags)
        c = Client()
        c.login(username=username, password=ZZ_PASSWORD)
        return c

    r = Client().get("/r/fiat-x1-9/")
    check("back link: anonymous visitor does not see All registries",
          back_link not in r.content.decode())

    plain_client = gate_client("zzgateplain")
    r = plain_client.get("/r/fiat-x1-9/")
    check("back link: signed-in non-moderator does not see All registries",
          back_link not in r.content.decode())

    fiat_mod_client = gate_client("zzgatefiatmod")
    fiat_reg.moderators.add(User.objects.get(username="zzgatefiatmod"))
    r = fiat_mod_client.get("/r/fiat-x1-9/")
    check("back link: moderator of this registry sees All registries",
          back_link in r.content.decode())

    other_reg = Registry.objects.create(
        name="Gate Test Registry", slug="zz-gate-test",
        make="Testmake", model="Testmodel")
    other_mod_client = gate_client("zzgateothermod")
    other_reg.moderators.add(User.objects.get(username="zzgateothermod"))
    r = other_mod_client.get("/r/fiat-x1-9/")
    check("back link: moderator of another registry does not see it here",
          back_link not in r.content.decode())

    staff_client = gate_client("zzgatestaff", is_staff=True)
    r = staff_client.get("/r/fiat-x1-9/")
    check("back link: staff account sees All registries",
          back_link in r.content.decode())

    admin_client = Client()
    admin_client.login(username="admin", password="admin-prototype")
    r = admin_client.get("/r/fiat-x1-9/")
    check("back link: superuser sees All registries",
          back_link in r.content.decode())
finally:
    User.objects.filter(username__startswith="zzgate").delete()
    Registry.objects.filter(slug="zz-gate-test").delete()
check("back link gate test data cleaned up",
      Registry.objects.count() == 1
      and User.objects.filter(username__startswith="zzgate").count() == 0)

# ------------------------------------------------------- Research page
# Each registry has a Research page (header menu, between Summary and
# Add a car) listing its ResearchLink rows — external links maintained
# in the admin. The Fiat registry's first three were seeded by data
# migration 0007 and a fourth (XWeb Forums) by 0009. Links open in a
# new tab.
research_href = "/r/fiat-x1-9/research/"
SEED_LINKS = (
    ("Shipping Calculator — The Daily Vroom",
     "https://thedailyvroom.com/shipping-calculator"),
    ("Market Check — Go Ask Sam",
     "https://goasksam.com/market-check"),
    ("Fiat X1/9 on Bring a Trailer",
     "https://bringatrailer.com/fiat/x19/"),
    ("X1/9 Owners Forum — XWeb Forums",
     "https://xwebforums.com/forum/index.php"),
)
fiat_links = list(fiat_reg.research_links.all())
check("research: fiat registry has the 4 seeded links",
      len(fiat_links) == 4, f"(got {len(fiat_links)})")
check("research: seeded links are in sort order with the exact URLs",
      [link.url for link in fiat_links] == [url for _, url in SEED_LINKS],
      f"(got {[link.url for link in fiat_links]})")

for label, url in (
    ("list", "/r/fiat-x1-9/"),
    ("detail", f"/r/fiat-x1-9/cars/{car106.pk}/"),
    ("summary", "/r/fiat-x1-9/summary/"),
):
    header = header_of(client.get(url).content.decode())
    check(f"research: {label} page header has the Research menu link",
          f'<a href="{research_href}">Research</a>' in header)

header = header_of(client.get("/r/fiat-x1-9/").content.decode())
check("research: menu order is Summary, Research, Add a car",
      header.index(">Summary</a>") < header.index(">Research</a>")
      < header.index(">Add a car</a>"))

r = client.get(research_href)
html = r.content.decode()
check("research: fiat research page 200", r.status_code == 200)
for title, url in SEED_LINKS:
    check(f"research: page lists '{title}' with new-tab attributes",
          f'<a href="{url}" target="_blank" rel="noopener noreferrer">'
          f"{title}</a>" in html)
positions = [html.index(url) for _, url in SEED_LINKS]
check("research: page lists the links in sort order",
      positions == sorted(positions))

# ResearchLink is maintainable in the Django admin.
client.logout()
check("admin login for the research-admin check",
      client.login(username="admin", password="admin-prototype"))
r = client.get("/admin/registry/researchlink/")
check("research: admin has a ResearchLink section",
      r.status_code == 200, f"(got {r.status_code})")
client.logout()

# A registry with no links: the page is a friendly placeholder, and
# its header menu still carries its own Research link.
empty_reg = Registry.objects.create(
    name="Research Empty Test Registry", slug="zz-research-empty",
    make="Testmake", model="Testmodel")
try:
    r = client.get("/r/zz-research-empty/research/")
    html = r.content.decode()
    check("research: link-less registry research page 200",
          r.status_code == 200)
    check("research: link-less registry shows the empty note",
          "No research links yet" in html)
    check("research: link-less registry header has its Research link",
          '<a href="/r/zz-research-empty/research/">Research</a>'
          in header_of(html))
finally:
    empty_reg.delete()
check("research test data cleaned up (pristine state restored)",
      Registry.objects.count() == 1
      and ResearchLink.objects.count() == 4
      and Car.objects.count() == 266
      and Photo.objects.count() == 84)

# ------------------------------------------- Header menu: Home and Admin
# "Home" leads the registry menu and points at *this* registry's car
# list (not the global site home). "Admin" closes the menu, links to
# the Django admin, and renders only for users who can moderate this
# registry (the same can_moderate rule as the "All registries" gate):
# anonymous visitors, plain accounts and other registries' moderators
# never see it.
def menu_of(html):
    return html.split('<nav class="registry-menu"', 1)[1].split("</nav>", 1)[0]


home_href = "/r/fiat-x1-9/"
admin_link = '<a href="/admin/" target="_blank" rel="noopener">Admin</a>'
for label, url in (
    ("list", "/r/fiat-x1-9/"),
    ("detail", f"/r/fiat-x1-9/cars/{car106.pk}/"),
    ("summary", "/r/fiat-x1-9/summary/"),
):
    menu = menu_of(client.get(url).content.decode())
    check(f"menu home: {label} page menu has the Home link",
          f'<a href="{home_href}">Home</a>' in menu)
    positions = [menu.index(f">{label_}</a>") for label_ in
                 ("Home", "Summary", "Research", "Add a car")]
    check(f"menu home: {label} page menu order is "
          "Home, Summary, Research, Add a car",
          positions == sorted(positions))
    check(f"menu admin: {label} page hides Admin from anonymous visitors",
          admin_link not in menu)
    check(f"menu my cars: {label} page hides My cars from anonymous",
          '<a href="/my-cars/">My cars</a>' not in menu)

try:
    def menu_client(username, **flags):
        User.objects.create_user(
            username=username, email=f"{username}@example.test",
            password=ZZ_PASSWORD, **flags)
        c = Client()
        c.login(username=username, password=ZZ_PASSWORD)
        return c

    plain_menu_client = menu_client("zzmenuplain")
    menu = menu_of(plain_menu_client.get("/r/fiat-x1-9/").content.decode())
    check("menu admin: signed-in non-moderator does not see Admin",
          admin_link not in menu)
    check("menu my cars: signed-in user sees My cars in the registry menu",
          '<a href="/my-cars/">My cars</a>' in menu)

    mod_menu_client = menu_client("zzmenufiatmod")
    fiat_reg.moderators.add(User.objects.get(username="zzmenufiatmod"))
    menu = menu_of(mod_menu_client.get("/r/fiat-x1-9/").content.decode())
    check("menu admin: moderator of this registry sees Admin",
          admin_link in menu)
    check("menu admin: Admin is the last menu item for a moderator",
          menu.index(admin_link) > menu.index(">Add a car</a>"))

    super_menu_client = Client()
    super_menu_client.login(username="admin", password="admin-prototype")
    menu = menu_of(super_menu_client.get("/r/fiat-x1-9/").content.decode())
    check("menu admin: superuser sees Admin", admin_link in menu)

    # One menu on every page: pages with no registry in the URL
    # (My cars, moderation, home) render the identical strip, and
    # "All registries" stays gated to staff/superusers/moderators.
    mycars_menu_client = menu_client("zzmenumycars")
    menu = menu_of(mycars_menu_client.get("/my-cars/").content.decode())
    check("menu site: My cars page header has the menu",
          '<a href="/r/fiat-x1-9/">Home</a>' in menu)
    check("menu site: plain user does not see All registries",
          '<a href="/">All registries</a>' not in menu)
    menu = menu_of(mod_menu_client.get("/moderation/").content.decode())
    check("menu site: moderation page header has the menu",
          '<a href="/r/fiat-x1-9/">Home</a>' in menu)
    check("menu site: moderator sees All registries",
          '<a href="/">All registries</a>' in menu)
    menu = menu_of(super_menu_client.get("/").content.decode())
    check("menu site: superuser sees All registries on the home page",
          '<a href="/">All registries</a>' in menu)
    super_menus = {
        menu_of(super_menu_client.get(url).content.decode())
        for url in ("/", "/r/fiat-x1-9/", "/my-cars/", "/moderation/")
    }
    check("menu site: superuser menu is identical on every page",
          len(super_menus) == 1)
    anon_menus = {
        menu_of(Client().get(url).content.decode())
        for url in ("/", "/r/fiat-x1-9/",
                    f"/r/fiat-x1-9/cars/{car106.pk}/")
    }
    check("menu site: anonymous menu is identical on every page",
          len(anon_menus) == 1)
finally:
    User.objects.filter(username__startswith="zzmenu").delete()
check("menu test data cleaned up",
      Registry.objects.count() == 1
      and User.objects.filter(username__startswith="zzmenu").count() == 0)

# --------------------------------------------------- Form dropdowns
# Fields whose answers are a known, limited set render as pull-down
# selectors. Transmission is a model choice field, simplified by
# migration 0008 to Manual / Automatic / Unknown. Registered and
# titled stay free-text columns (the legacy data is free text) but
# the submission and edit forms present them as Unknown / Yes / No
# dropdowns; a stored legacy value outside that set ("Not
# Applicable", "TBA") is added as an extra option on the edit form
# so opening and saving the car never silently wipes it.
import importlib as _importlib  # noqa: E402

from django.apps import apps as _global_apps  # noqa: E402


def select_options(html, name):
    """(value, label) pairs of the <select name="..."> in html."""
    m = re.search(
        rf'<select[^>]*name="{name}"[^>]*>(.*?)</select>', html, re.S)
    if not m:
        return None
    return re.findall(
        r'<option value="([^"]*)"[^>]*>([^<]*)</option>', m.group(1))


drop_client = Client()
drop_user = User.objects.create_user(
    username="zzdrop", email="zzdrop@example.test", password=ZZ_PASSWORD)
drop_client.login(username="zzdrop", password=ZZ_PASSWORD)
na_car = Car.objects.filter(registered="Not Applicable").first()
na_orig = {
    "registered": na_car.registered, "titled": na_car.titled,
    "claimed_by_id": na_car.claimed_by_id,
}
try:
    # Model display labels for the simplified choice set.
    check("transmission display: manual reads Manual",
          Car(transmission="manual").get_transmission_display() == "Manual")
    check("transmission display: automatic reads Automatic",
          Car(transmission="automatic").get_transmission_display()
          == "Automatic")

    # The add page renders the three fields as selects with exactly
    # the intended options.
    r = drop_client.get("/r/fiat-x1-9/add/")
    check("dropdowns: add page 200", r.status_code == 200)
    add_html = r.content.decode()
    check("dropdowns: add transmission is a select with "
          "Manual/Automatic/Unknown only",
          select_options(add_html, "transmission") == [
              ("manual", "Manual"), ("automatic", "Automatic"),
              ("unknown", "Unknown")],
          f"(got {select_options(add_html, 'transmission')})")
    for field in ("registered", "titled"):
        check(f"dropdowns: add {field} is a select with "
              "Unknown/Yes/No only",
              select_options(add_html, field) == [
                  ("", "Unknown"), ("Yes", "Yes"), ("No", "No")],
              f"(got {select_options(add_html, field)})")

    # A submission posted through the dropdowns saves the values.
    r = drop_client.post("/r/fiat-x1-9/add/", {
        "vin": "ZZDROP001", "year": "1980", "owner_name": "Zz Drop",
        "status": "unknown", "transmission": "manual",
        "registered": "Yes", "titled": "No",
    })
    check("dropdowns: submission redirects", r.status_code == 302)
    drop_car = Car.objects.get(vin="ZZDROP001")
    check("dropdowns: submission saved transmission=manual",
          drop_car.transmission == "manual")
    check("dropdowns: submission saved registered=Yes, titled=No",
          drop_car.registered == "Yes" and drop_car.titled == "No")
    drop_car.delete()

    # Migration 0008's data mapping collapses the old stored values.
    mig0008 = _importlib.import_module(
        "registry.migrations.0008_alter_car_transmission")
    scratch = {}
    for value in ("manual_4", "manual_5", "other", "automatic"):
        scratch[value] = Car.objects.create(
            registry=reg, vin=f"ZZMIG-{value}", transmission=value)
    mig0008.map_transmissions(_global_apps, None)
    for old, new in (("manual_4", "manual"), ("manual_5", "manual"),
                     ("other", "unknown"), ("automatic", "automatic")):
        scratch[old].refresh_from_db()
        check(f"dropdowns: migration maps {old} -> {new}",
              scratch[old].transmission == new,
              f"(got {scratch[old].transmission})")
    for car in scratch.values():
        car.delete()

    # Editing the legacy car whose registered value sits outside the
    # dropdown set: the value appears as a selected extra option, and
    # saving the form unchanged preserves it.
    na_car.claimed_by = drop_user
    na_car.save()
    r = drop_client.get(f"/r/fiat-x1-9/cars/{na_car.pk}/edit/")
    check("dropdowns: edit page 200 for the Not Applicable car",
          r.status_code == 200)
    edit_html = r.content.decode()
    check("dropdowns: edit registered select carries the legacy value",
          ("Not Applicable", "Not Applicable")
          in (select_options(edit_html, "registered") or []),
          f"(got {select_options(edit_html, 'registered')})")
    check("dropdowns: legacy value renders selected",
          '<option value="Not Applicable" selected>' in edit_html)
    r = drop_client.post(
        f"/r/fiat-x1-9/cars/{na_car.pk}/edit/",
        zz_car_form_data(na_car))
    check("dropdowns: edit save redirects", r.status_code == 302)
    na_car.refresh_from_db()
    check("dropdowns: edit save preserves registered=Not Applicable",
          na_car.registered == "Not Applicable",
          f"(got {na_car.registered!r})")
finally:
    Car.objects.filter(vin__startswith="ZZDROP").delete()
    Car.objects.filter(vin__startswith="ZZMIG-").delete()
    na_car.claimed_by_id = na_orig["claimed_by_id"]
    na_car.registered = na_orig["registered"]
    na_car.titled = na_orig["titled"]
    na_car.save()
    User.objects.filter(username="zzdrop").delete()
check("dropdowns test data cleaned up (pristine state restored)",
      Car.objects.count() == 266
      and Photo.objects.count() == 84
      and not User.objects.filter(username="zzdrop").exists()
      and Car.objects.get(pk=na_car.pk).registered == "Not Applicable")

# ------------------------------------------- Dropdowns with "Other"
# Fuel delivery, engine size and current exterior color render as
# dropdowns of standard values plus an "Other" type-in box, so the
# summary page stops growing duplicate rows from variant spellings
# (Carb / carbueted / Carbureted). The normalize_car_fields command
# folds the duplicates already in the data; genuine oddballs (2x
# DCNF, engine swaps, two-tone paint) stay exactly as entered.
import io as _io  # noqa: E402

from django.core.management import call_command as _call_command  # noqa: E402

other_client = Client()
_other_pw = "zzother" + "-pw-2026"
other_user = User.objects.create_user(
    username="zzother", email="zzother@example.test", password=_other_pw)
other_client.login(username="zzother", password=_other_pw)
dcnf_car = Car.objects.filter(fuel_delivery="2x DCNF").first()
dcnf_orig_claimed = dcnf_car.claimed_by_id
try:
    r = other_client.get("/r/fiat-x1-9/add/")
    check("other-dropdowns: add page 200", r.status_code == 200)
    add_html = r.content.decode()
    check("other-dropdowns: fuel select has the standard values + Other",
          select_options(add_html, "fuel_delivery") == [
              ("", "Not recorded"), ("Carbureted", "Carbureted"),
              ("Fuel Injected", "Fuel Injected"),
              ("Programmable Engine Management",
               "Programmable Engine Management"),
              ("__other__", "Other — type it in below")],
          f"(got {select_options(add_html, 'fuel_delivery')})")
    check("other-dropdowns: engine select has 1300/1500 + Other",
          select_options(add_html, "engine_size") == [
              ("", "Not recorded"), ("1300", "1300"), ("1500", "1500"),
              ("__other__", "Other — type it in below")],
          f"(got {select_options(add_html, 'engine_size')})")
    color_options = select_options(add_html, "curr_color_ext") or []
    check("other-dropdowns: color select has standards + Other",
          color_options[0] == ("", "Not recorded")
          and ("Red", "Red") in color_options
          and ("Rosso Metallic", "Rosso Metallic") in color_options
          and color_options[-1]
          == ("__other__", "Other — type it in below"),
          f"(got {color_options})")
    country_options = select_options(add_html, "country") or []
    check("other-dropdowns: country select has standards + Other",
          country_options[0] == ("", "Not recorded")
          and country_options[1] == ("United States", "United States")
          and ("Canada", "Canada") in country_options
          and country_options[-1]
          == ("__other__", "Other — type it in below"),
          f"(got {country_options})")
    state_options = select_options(add_html, "state") or []
    check("other-dropdowns: state select has standards + Other",
          state_options[0] == ("", "Not recorded")
          and ("California", "California") in state_options
          and ("Missouri", "Missouri") in state_options
          and state_options[-1]
          == ("__other__", "Other — type it in below"),
          f"(got {state_options})")

    # A submission using standard values saves them as-is.
    r = other_client.post("/r/fiat-x1-9/add/", {
        "vin": "ZZOTHER1", "year": "1980", "owner_name": "Zz Other",
        "status": "unknown", "transmission": "manual",
        "registered": "Yes", "titled": "No",
        "fuel_delivery": "Carbureted", "engine_size": "1500",
        "curr_color_ext": "Red",
    })
    check("other-dropdowns: standard submission redirects",
          r.status_code == 302)
    std_car = Car.objects.get(vin="ZZOTHER1")
    check("other-dropdowns: standard values saved",
          std_car.fuel_delivery == "Carbureted"
          and std_car.engine_size == "1500"
          and std_car.curr_color_ext == "Red")

    # A submission through Other saves the typed values.
    r = other_client.post("/r/fiat-x1-9/add/", {
        "vin": "ZZOTHER2", "year": "1979", "owner_name": "Zz Other",
        "status": "unknown", "transmission": "manual",
        "registered": "Yes", "titled": "No",
        "fuel_delivery": "__other__", "fuel_delivery_other": "2x DCNF",
        "engine_size": "__other__", "engine_size_other": "1779",
        "curr_color_ext": "__other__",
        "curr_color_ext_other": "Purple / Pink",
    })
    check("other-dropdowns: Other submission redirects",
          r.status_code == 302)
    odd_car = Car.objects.get(vin="ZZOTHER2")
    check("other-dropdowns: typed values saved",
          odd_car.fuel_delivery == "2x DCNF"
          and odd_car.engine_size == "1779"
          and odd_car.curr_color_ext == "Purple / Pink")

    # Other with an empty type-in is refused, nothing saved.
    r = other_client.post("/r/fiat-x1-9/add/", {
        "vin": "ZZOTHER3", "year": "1979", "owner_name": "Zz Other",
        "status": "unknown", "transmission": "manual",
        "registered": "Yes", "titled": "No",
        "fuel_delivery": "__other__", "fuel_delivery_other": "",
    })
    check("other-dropdowns: Other without a value redisplays the form",
          r.status_code == 200)
    check("other-dropdowns: refused submission saved nothing",
          not Car.objects.filter(vin="ZZOTHER3").exists())

    # Editing a car whose stored value is an oddball: Other opens
    # selected with the value filled in, and saving preserves it.
    dcnf_car.claimed_by = other_user
    dcnf_car.save()
    r = other_client.get(f"/r/fiat-x1-9/cars/{dcnf_car.pk}/edit/")
    check("other-dropdowns: edit page 200 for the DCNF car",
          r.status_code == 200)
    edit_html = r.content.decode()
    check("other-dropdowns: Other renders selected for the oddball",
          '<option value="__other__" selected>' in edit_html)
    check("other-dropdowns: oddball prefilled in the type-in box",
          'value="2x DCNF"' in edit_html)
    r = other_client.post(
        f"/r/fiat-x1-9/cars/{dcnf_car.pk}/edit/",
        zz_car_form_data(dcnf_car))
    check("other-dropdowns: edit save redirects", r.status_code == 302)
    dcnf_car.refresh_from_db()
    check("other-dropdowns: edit save preserves 2x DCNF",
          dcnf_car.fuel_delivery == "2x DCNF",
          f"(got {dcnf_car.fuel_delivery!r})")

    # The cleanup command folds the known duplicate spellings.
    scratch = Car.objects.create(
        registry=reg, vin="ZZNORM1", fuel_delivery="Carburettor",
        engine_size="1500 cc", curr_color_ext="rosso metalic",
        country="USA", state="CALIFORNIA")
    dcnf_before = Car.objects.filter(fuel_delivery="2x DCNF").count()
    _call_command("normalize_car_fields", "--apply",
                  stdout=_io.StringIO())
    scratch.refresh_from_db()
    check("other-dropdowns: normalize folds Carburettor -> Carbureted",
          scratch.fuel_delivery == "Carbureted",
          f"(got {scratch.fuel_delivery!r})")
    check("other-dropdowns: normalize folds 1500 cc -> 1500",
          scratch.engine_size == "1500",
          f"(got {scratch.engine_size!r})")
    check("other-dropdowns: normalize folds rosso metalic",
          scratch.curr_color_ext == "Rosso Metallic",
          f"(got {scratch.curr_color_ext!r})")
    check("other-dropdowns: normalize folds USA -> United States",
          scratch.country == "United States",
          f"(got {scratch.country!r})")
    check("other-dropdowns: normalize folds CALIFORNIA -> California",
          scratch.state == "California",
          f"(got {scratch.state!r})")
    check("other-dropdowns: normalize leaves the oddballs alone",
          Car.objects.filter(fuel_delivery="2x DCNF").count()
          == dcnf_before)
    scratch.delete()
finally:
    Car.objects.filter(vin__startswith="ZZOTHER").delete()
    Car.objects.filter(vin__startswith="ZZNORM").delete()
    dcnf_car.claimed_by_id = dcnf_orig_claimed
    dcnf_car.save()
    User.objects.filter(username="zzother").delete()
check("other-dropdowns test data cleaned up (pristine state restored)",
      Car.objects.count() == 266
      and Photo.objects.count() == 84
      and not User.objects.filter(username="zzother").exists()
      and Car.objects.get(pk=dcnf_car.pk).fuel_delivery == "2x DCNF")

# --------------------------------------------- VIN decoder (Research tool)
# Public page, X1/9 only: explains a VIN field by field, verifies the
# North American check digit, estimates a year from the serial for
# the formats that carry no year code, and links to the car's own
# page when the number is in the registry.
r = client.get("/r/fiat-x1-9/research/")
check("research page links the VIN decoder",
      "/r/fiat-x1-9/research/vin-decoder/" in r.content.decode())
r = client.get("/r/fiat-x1-9/research/vin-decoder/")
body = r.content.decode()
check("decoder page 200 with no input", r.status_code == 200)
check("decoder page explains the three formats",
      "The three X1/9 number formats" in body)

r = client.get("/r/fiat-x1-9/research/vin-decoder/",
               {"vin": "ZBBBS00A5H7161837"})
body = r.content.decode()
check("decoder: US VIN family named", "North American VIN" in body)
check("decoder: US VIN maker decoded", "Bertone" in body)
check("decoder: US VIN year decoded", "stands for 1987" in body)
check("decoder: US VIN check digit verified",
      "Check digit: correct" in body)
check("decoder: registry car is linked",
      "This car is in the registry" in body)

r = client.get("/r/fiat-x1-9/research/vin-decoder/",
               {"vin": "ZFABS00A0C7146535"})
check("decoder: bad check digit called out",
      "Check digit: does not compute" in r.content.decode())

r = client.get("/r/fiat-x1-9/research/vin-decoder/",
               {"vin": "ZFABS00APB8142113"})
check("decoder: letter at check position called out",
      "can never be a check digit" in r.content.decode())

r = client.get("/r/fiat-x1-9/research/vin-decoder/",
               {"vin": "ZFA128AS000131455"})
body = r.content.decode()
check("decoder: european family named", "European-format VIN" in body)
check("decoder: european fixed 0 explained",
      "no check" in body and "fixed 0" in body)
check("decoder: european year estimated from serial",
      "Year estimate" in body and "1980" in body)

r = client.get("/r/fiat-x1-9/research/vin-decoder/",
               {"vin": "128AS0144259"})
body = r.content.decode()
check("decoder: pre-1981 family named",
      "Pre-1981 chassis number" in body)
check("decoder: pre-1981 year estimated from serial",
      "Year estimate" in body and "1982" in body)

r = client.get("/r/fiat-x1-9/research/vin-decoder/", {"vin": "PENDING"})
check("decoder: junk number reported plainly",
      "Not a recognized X1/9 number format" in r.content.decode())

r = client.get("/r/fiat-x1-9/research/")
check("research page links the facts page",
      "/r/fiat-x1-9/research/x19-facts/" in r.content.decode())
check("research page links the factory data page",
      "/r/fiat-x1-9/research/factory-data/" in r.content.decode())
check("research page labels its two sections",
      "From this registry" in r.content.decode()
      and "Outside sites" in r.content.decode())
r = client.get("/r/fiat-x1-9/research/x19-facts/")
body = r.content.decode()
check("facts page 200", r.status_code == 200)
check("facts page names the designer", "Marcello Gandini" in body)
check("facts page names the factories",
      "Grugliasco" in body and "Lingotto" in body)
check("facts page gives the era production split",
      "140,500" in body and "19,500" in body)
check("facts page gives the engine production split",
      "102,599" in body and "53,860" in body)
check("facts page covers the racing cars",
      "Prototipo" in body and "Icsunonove" in body)
check("facts page cites its sources",
      "Sources" in body and "en.wikipedia.org/wiki/Fiat_X1/9" in body
      and "hemmings.com" in body)
check("facts page counts the registry by year",
      "In this registry" in body and "266" in body)

r = client.get("/r/fiat-x1-9/research/factory-data/")
body = r.content.decode()
check("factory data page 200", r.status_code == 200)
check("factory data page gives paint codes by year",
      "Rosso Arancio" in body and "Tramonto Arancio" in body)
check("factory data page gives the engine table",
      "L-Jetronic" in body and "1,498 cc" in body)
check("factory data page links the factory books",
      "fiat-x19-five-speed-data-and-characteristics" in body
      and "fiat-x19-speciale-data-and-characteristics" in body)
check("factory data page shows the color charts",
      "1979-fiat-sports-car-colors.webp" in body
      and "1988-ppg-bertone-chips.webp" in body)
check("factory data page is honest on production",
      "No factory year-by-year production table" in body)

zz_registry = Registry.objects.create(
    name="Zz Other", slug="zz-other", make="Zz", model="Other")
r = client.get("/r/zz-other/research/vin-decoder/")
check("decoder: non-X1/9 registry 404s", r.status_code == 404)
r = client.get("/r/zz-other/research/x19-facts/")
check("facts page: non-X1/9 registry 404s", r.status_code == 404)
r = client.get("/r/zz-other/research/factory-data/")
check("factory data page: non-X1/9 registry 404s", r.status_code == 404)
r = client.get("/r/zz-other/research/")
check("research page of another registry has no decoder link",
      "vin-decoder" not in r.content.decode())
check("research page of another registry has no facts link",
      "x19-facts" not in r.content.decode())
check("research page of another registry has no factory data link",
      "factory-data" not in r.content.decode())
check("research page of another registry labels outside sites only",
      "Outside sites" in r.content.decode()
      and "From this registry" not in r.content.decode())
zz_registry.delete()
check("decoder test data cleaned up",
      Car.objects.count() == 266 and Photo.objects.count() == 84)

# --------------------------------------------- Production email wiring
# config.production sends through Gmail SMTP only when a complete
# email_config.txt sits in the project root; otherwise it keeps the
# console backend. Exercised in subprocesses so the suite's own
# settings are untouched; any real email_config.txt is set aside and
# restored.
import subprocess as _sp, sys as _sys, os as _os2, json as _json
_app_dir = _os2.path.dirname(_os2.path.abspath(__file__))
_cfg_path = _os2.path.join(_app_dir, "email_config.txt")
_cfg_bak = _cfg_path + ".verify-bak"
_had_cfg = _os2.path.exists(_cfg_path)
if _had_cfg:
    _os2.replace(_cfg_path, _cfg_bak)

def _prod_email():
    code = (
        "import importlib, json;"
        "m = importlib.import_module('config.production');"
        "print(json.dumps({'backend': getattr(m, 'EMAIL_BACKEND', ''),"
        " 'user': getattr(m, 'EMAIL_HOST_USER', ''),"
        " 'pw': getattr(m, 'EMAIL_HOST_PASSWORD', '')}))"
    )
    out = _sp.run([_sys.executable, "-c", code], cwd=_app_dir,
                  capture_output=True, text=True)
    return _json.loads(out.stdout.strip().splitlines()[-1])

try:
    d = _prod_email()
    check("prod email: no config file keeps the console backend",
          d["backend"].endswith("console.EmailBackend"), f"({d['backend']})")
    with open(_cfg_path, "w") as fh:
        fh.write("EMAIL_HOST_USER=testsender@example.com\n")
        fh.write("EMAIL_HOST_PASSWORD=aaaa bbbb cccc dddd\n")
    d = _prod_email()
    check("prod email: complete config switches to Gmail SMTP",
          d["backend"].endswith("smtp.EmailBackend"), f"({d['backend']})")
    check("prod email: config user is picked up",
          d["user"] == "testsender@example.com")
    check("prod email: app password spaces are stripped",
          d["pw"] == "aaaabbbbccccdddd")
finally:
    if _os2.path.exists(_cfg_path):
        _os2.remove(_cfg_path)
    if _had_cfg:
        _os2.replace(_cfg_bak, _cfg_path)

# --- Moderator management page (Dec 15, 2026) -----------------------
# Appointing a moderator from inside the site (no Django admin),
# with a welcome email carrying the duties and the how-to. zzapp*
# accounts are throwaway, cleaned up at the end of the block.
from django.core import mail as _mail2  # noqa: E402

_pw = "zzapp" + "-pw-2026"
_fiat = Registry.objects.get(slug="fiat-x1-9")
_boss = User.objects.create_user(
    username="zzappboss", email="zzappboss@example.test",
    password=_pw)
_new = User.objects.create_user(
    username="zzappnew", email="zzappnew@example.test",
    password=_pw)
_stranger = User.objects.create_user(
    username="zzappstranger", email="zzappstranger@example.test",
    password=_pw)
_fiat.moderators.add(_boss)
_boss_client = Client()
_boss_client.login(username="zzappboss", password=_pw)
_new_client = Client()
_new_client.login(username="zzappnew", password=_pw)
_stranger_client = Client()
_stranger_client.login(username="zzappstranger", password=_pw)
_mod_url = "/r/fiat-x1-9/moderators/"
try:
    r = Client().get(_mod_url)
    check("moderators page: anonymous is sent to sign in",
          r.status_code == 302)
    r = _stranger_client.get(_mod_url)
    check("moderators page: non-moderator gets 403",
          r.status_code == 403)
    r = _boss_client.get(_mod_url)
    check("moderators page: moderator gets 200", r.status_code == 200)
    check("moderators page lists current moderators",
          "zzappboss" in r.content.decode())
    check("moderators page offers eligible accounts",
          "zzappnew" in r.content.decode())
    check("moderators page explains the duties",
          "What moderators do" in r.content.decode())
    r = _boss_client.get("/moderation/")
    check("moderation queue links the moderators page",
          _mod_url in r.content.decode())
    outbox_before = len(_mail2.outbox)
    r = _boss_client.post(_mod_url, {"action": "mod_add",
                                     "user_id": str(_new.pk)})
    check("moderator add redirects", r.status_code == 302)
    check("moderator add appoints the account",
          _fiat.moderators.filter(pk=_new.pk).exists())
    check("moderator add sends exactly one welcome email",
          len(_mail2.outbox) == outbox_before + 1)
    welcome = _mail2.outbox[-1]
    check("welcome email goes to the new moderator",
          welcome.to == ["zzappnew@example.test"])
    check("welcome email says they are set up",
          "now a moderator" in welcome.subject)
    check("welcome email carries duties and instructions",
          "WHAT A MODERATOR DOES" in welcome.body
          and "HOW TO WORK THE QUEUE" in welcome.body
          and "/moderation/" in welcome.body)
    r = _new_client.get(_mod_url)
    check("new moderator can open the moderators page",
          r.status_code == 200)
    outbox_before = len(_mail2.outbox)
    r = _boss_client.post(_mod_url, {"action": "mod_add",
                                     "user_id": str(_new.pk)})
    check("re-adding a moderator sends no second email",
          len(_mail2.outbox) == outbox_before)
    r = _boss_client.post(_mod_url, {"action": "mod_remove",
                                     "user_id": str(_boss.pk)},
                          follow=True)
    check("a moderator cannot remove themselves",
          _fiat.moderators.filter(pk=_boss.pk).exists()
          and "remove yourself" in r.content.decode())
    r = _boss_client.post(_mod_url, {"action": "mod_remove",
                                     "user_id": str(_new.pk)})
    check("moderator remove works",
          not _fiat.moderators.filter(pk=_new.pk).exists())
finally:
    _fiat.moderators.remove(_boss, _new)
    User.objects.filter(username__startswith="zzapp").delete()
check("moderator-management fixture cleaned up",
      User.objects.filter(username__startswith="zzapp").count() == 0)

# --- date_changed maintenance (Dec 15, 2026) -------------------------
# The legacy "Last changed" date is stamped on every Car save now
# (Mark Freeman reported it never moved after an edit). A throwaway
# car stands in for a legacy record; update() plants the old date
# because it bypasses save(), the way the import did.
from django.utils import timezone as _tz2  # noqa: E402

_dc = Car.objects.create(
    registry=_fiat, vin="ZZDATE000000001", year="1980",
    moderation_status=Car.ModerationStatus.APPROVED)
try:
    Car.objects.filter(pk=_dc.pk).update(date_changed="2001-01-01")
    _dc.refresh_from_db()
    check("legacy date_changed survives until the first new save",
          str(_dc.date_changed) == "2001-01-01")
    _dc.history = "zz date test"
    _dc.save(update_fields=["history"])
    _dc.refresh_from_db()
    check("an update_fields save stamps date_changed with today",
          _dc.date_changed == _tz2.localdate())
    r = Client().get(f"/r/fiat-x1-9/cars/{_dc.pk}/")
    check("car page shows the Last changed label",
          r.status_code == 200 and "Last changed" in r.content.decode())
finally:
    _dc.delete()
check("date-changed fixture cleaned up",
      not Car.objects.filter(vin="ZZDATE000000001").exists())

# --- Recently added strip on the home page (Dec 16, 2026) -----------
# The home page shows the newest approved cars across registries;
# pending cars must never appear there.
_ra = Car.objects.create(
    registry=_fiat, vin="ZZRECENT0000001", year="ZZRECENT",
    moderation_status=Car.ModerationStatus.APPROVED)
# A car is only eligible for Recently added once it has a photo;
# the fixture borrows an existing media file for its photo row.
Photo.objects.create(car=_ra, image="cars/X19.jpg")
_rb = Car.objects.create(
    registry=_fiat, vin="ZZNOPHOTO000001", year="ZZNOPHOTO",
    moderation_status=Car.ModerationStatus.APPROVED)
_rp = Car.objects.create(
    registry=_fiat, vin="ZZPENDING000001", year="ZZPENDING",
    moderation_status=Car.ModerationStatus.PENDING)
try:
    r = Client().get("/")
    _home = r.content.decode()
    check("home page shows the Recently added section",
          r.status_code == 200 and "Recently added" in _home)
    check("newest approved car with a photo appears in Recently added",
          "ZZRECENT" in _home)
    check("approved car without a photo stays out of Recently added",
          "ZZNOPHOTO" not in _home)
    check("home renders up to six Recently added cards",
          _home.count('class="recent-card"') == 6)
    check("strip count adapts to window width (responsive CSS)",
          ".recent-card:nth-child(n+5)" in _home
          and "@media (min-width: 1400px)" in _home
          and "@media (min-width: 1750px)" in _home
          and "@media (max-width: 900px)" in _home
          and "@media (max-width: 600px)" in _home)
    check("pending car stays out of Recently added",
          "ZZPENDING" not in _home)
finally:
    _ra.delete()
    _rb.delete()
    _rp.delete()
check("recently-added fixtures cleaned up",
      not Car.objects.filter(vin__startswith="ZZRECENT").exists()
      and not Car.objects.filter(vin__startswith="ZZNOPHOTO").exists()
      and not Car.objects.filter(vin__startswith="ZZPENDING").exists())

# --- Summary rows link to the filtered car list (Dec 16, 2026) ------
# Every breakdown row on the summary page links to the car list
# filtered to that row's cars (Mark's request: click 1978, see only
# the 1978 cars). Counts are asserted against direct ORM counts.
from collections import Counter as _Counter  # noqa: E402

_approved = Car.objects.filter(
    registry=_fiat, moderation_status=Car.ModerationStatus.APPROVED)
_year_counts = _Counter(
    y for y in _approved.values_list("year", flat=True) if y)
_top_year, _top_year_n = _year_counts.most_common(1)[0]
_other_year = next(y for y in _year_counts if y != _top_year)
_year_vin = _approved.filter(year=_top_year).first().vin
_other_vin = _approved.filter(year=_other_year).first().vin
r = Client().get("/r/fiat-x1-9/summary/")
_summary = r.content.decode()
check("summary year row links to the filtered list",
      f"/r/fiat-x1-9/?year={_top_year}" in _summary)
check("summary status row links with the stored choice key",
      "/r/fiat-x1-9/?status=unknown" in _summary)
check("summary blank row links with the blank sentinel",
      "/r/fiat-x1-9/?engine=__blank__" in _summary)
r = Client().get(f"/r/fiat-x1-9/?year={_top_year}&per_page=all")
_filtered = r.content.decode()
check("year filter shows exactly that year's cars",
      f"{_top_year_n} cars found" in _filtered
      and _year_vin in _filtered and _other_vin not in _filtered)
check("filtered list names the active filter",
      "Showing only" in _filtered and f"Year = {_top_year}" in _filtered)
_blank_n = _approved.filter(engine_size="").count()
r = Client().get("/r/fiat-x1-9/?engine=__blank__&per_page=all")
check("blank filter shows exactly the not-recorded cars",
      f"{_blank_n} cars found" in r.content.decode())
r = Client().get("/r/fiat-x1-9/?status=unknown&per_page=all")
check("status filter shows all cars carrying that status",
      f"{_approved.filter(status='unknown').count()} cars found"
      in r.content.decode())
r = Client().get(f"/r/fiat-x1-9/?year={_top_year}&per_page=10")
check("pagination links carry the filter",
      f"year={_top_year}" in r.content.decode())

# The registry's own list page carries the Recently added strip too
# (Mark found the home-page one and asked for it here as well), but
# only on the plain first page — never on a search or filtered view.
r = Client().get("/r/fiat-x1-9/")
_list = r.content.decode()
check("list page shows the Recently added strip",
      "Recently added" in _list)
check("list page no longer shows the registry description",
      "imported from the legacy registry database" not in _list)
check("Recently added strip sits above the car table",
      _list.index("Recently added") < _list.index("<table"))
r = Client().get(f"/r/fiat-x1-9/?year={_top_year}")
check("filtered list hides the Recently added strip",
      "Recently added" not in r.content.decode())
r = Client().get("/r/fiat-x1-9/?q=128AS")
check("search results hide the Recently added strip",
      "Recently added" not in r.content.decode())

# The claim prompt on a car page is for members only (Mark's call,
# Dec 16, 2026): logged-out visitors no longer see "Is this your
# car?" on every unclaimed car.
from django.contrib.auth import get_user_model

_viewer = get_user_model().objects.create_user(
    username="zzviewer", password="zz-viewer-pw")
_viewer_client = Client()
_viewer_client.force_login(_viewer)
_unclaimed = Car.objects.filter(
    registry=_fiat, moderation_status=Car.ModerationStatus.APPROVED,
    claimed_by__isnull=True).first()
r = Client().get(f"/r/fiat-x1-9/cars/{_unclaimed.pk}/")
check("logged-out visitors do not see the claim prompt",
      "Is this your car" not in r.content.decode())
r = _viewer_client.get(f"/r/fiat-x1-9/cars/{_unclaimed.pk}/")
check("logged-in users still see the claim prompt",
      "Is this your car" in r.content.decode())
_viewer.delete()
check("claim-prompt viewer fixture cleaned up",
      not get_user_model().objects.filter(username="zzviewer").exists())

# My cars shows the car's first photo when it has one (Mark's
# request, Dec 16, 2026); a car without a photo shows none.
_garage_user = get_user_model().objects.create_user(
    username="zzgarage", password="zz-garage-pw")
_garage_client = Client()
_garage_client.force_login(_garage_user)
_mc_photo = Car.objects.create(
    registry=_fiat, vin="ZZMYPHOTO000001", year="ZZMYPHOTO",
    submitted_by=_garage_user,
    moderation_status=Car.ModerationStatus.APPROVED)
Photo.objects.create(car=_mc_photo, image="cars/X19.jpg")
_mc_plain = Car.objects.create(
    registry=_fiat, vin="ZZMYNOPICT00001", year="ZZMYNOPICT",
    submitted_by=_garage_user,
    moderation_status=Car.ModerationStatus.APPROVED)
try:
    r = _garage_client.get("/my-cars/")
    _mine = r.content.decode()
    check("my cars page lists both fixture cars",
          r.status_code == 200 and "ZZMYPHOTO" in _mine
          and "ZZMYNOPICT" in _mine)
    check("my cars shows the photo for a car that has one",
          _mine.count("cars/X19.jpg") == 1)
finally:
    _mc_photo.delete()
    _mc_plain.delete()
    _garage_user.delete()
check("my-cars fixtures cleaned up",
      not Car.objects.filter(vin__startswith="ZZMY").exists()
      and not get_user_model().objects.filter(
          username="zzgarage").exists())

# Content column: 94% of the window, capped at 1800 px (Mark's
# request, Dec 16, 2026) instead of the old fixed 960 px.
r = Client().get("/")
check("content column uses the 94% / 1800px rule",
      r.status_code == 200
      and "width: 94%; max-width: 1800px" in r.content.decode())

print()
if failures:
    print("FAILURES:", failures)
    raise SystemExit(1)
print("ALL CHECKS PASSED")
