from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.db.models.functions import Lower
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_POST

from .forms import (
    MAX_PHOTOS_PER_CAR,
    CarEditForm,
    CarSubmissionForm,
    ClaimForm,
    FlagForm,
    PhotoUploadForm,
    SignupForm,
)
from .models import AccountProfile, Car, ClaimRequest, Flag, Photo, Registry
from .tokens import email_verification_token
from .vin_decoder import decode_x19_vin

APPROVED = Car.ModerationStatus.APPROVED
PENDING = Car.ModerationStatus.PENDING


# ---------------------------------------------------------------- helpers

def user_can_moderate(user, registry):
    """Superusers moderate everything; other users moderate the
    registries they are listed on. Nothing here ever looks at the
    private owner email."""
    return bool(
        user.is_authenticated
        and (
            user.is_superuser
            or registry.moderators.filter(pk=user.pk).exists()
        )
    )


def user_owns_car(user, car):
    """Ownership on the site: the user claimed the car, or submitted
    it. A user may own any number of cars — nothing anywhere assumes
    one car per user."""
    return bool(
        user.is_authenticated
        and (car.claimed_by_id == user.pk or car.submitted_by_id == user.pk)
    )


def email_is_verified(user):
    """True only if the account's current email address has been
    verified (the owner clicked the link mailed to it). Instant
    claims and auto-approved submissions are gated on this: an
    unverified account has not proved it controls the address, so an
    email 'match' from it proves nothing."""
    if not user.is_authenticated or not user.email:
        return False
    profile = getattr(user, "profile", None)
    return bool(
        profile
        and profile.email_verified
        and profile.verified_email == user.email
    )


def _send_verification_email(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    link = request.build_absolute_uri(
        reverse(
            "registry:verify_email",
            kwargs={"uidb64": uid, "token": token},
        )
    )
    send_mail(
        "Verify your email address — Garage Registry",
        "Welcome to Garage Registry.\n\n"
        "Please confirm that this email address belongs to your "
        "account by opening this link:\n\n"
        f"{link}\n\n"
        "Verifying your address lets you claim a car instantly when "
        "it matches the address the registry has on file, and lets "
        "your submissions go live right away in registries that "
        "allow it.\n",
        None,
        [user.email],
        fail_silently=True,
    )


def _notify_moderators(registry, subject, body, request=None):
    """Email a registry's moderators that something needs their eyes.

    Only queue events notify — claims that need review, pending
    submissions (when auto-approve is off), and issue flags. Instant
    claims and auto-approved cars never generate mail: moderation is
    exception-only. The body never includes any private owner email.

    When the caller passes its request, the moderation queue's URL
    is appended to the body — Mark asked for that on Dec 15, 2026,
    after a claim email arrived with no link to where the work is
    done. Every queue notification goes through here, so one
    append covers claims, cars and flags alike.
    """
    recipients = [u.email for u in registry.moderators.all() if u.email]
    if recipients:
        if request is not None:
            body += (
                "\n\nModeration queue: "
                + request.build_absolute_uri(
                    reverse("registry:moderation"))
            )
        send_mail(subject, body, None, recipients, fail_silently=True)


# ------------------------------------------------------------ public pages

def home(request):
    registries = Registry.objects.annotate(
        car_count=Count("cars", filter=Q(cars__moderation_status=APPROVED))
    ).order_by("name")
    # Recently added: the server sends up to six and the CSS shows
    # as many as the window width allows, 2-6 (Mark's rules,
    # Dec 16, 2026). A car is only eligible once it has a photo.
    recent_cars = (
        Car.objects.filter(moderation_status=APPROVED, photos__isnull=False)
        .select_related("registry")
        .prefetch_related("photos")
        .order_by("-created_at", "-id")
        .distinct()[:6]
    )
    return render(
        request,
        "registry/home.html",
        {
            "registries": registries,
            "total_registries": registries.count(),
            "total_cars": Car.objects.filter(moderation_status=APPROVED).count(),
            "recent_cars": recent_cars,
        },
    )


# Sortable list columns: URL key -> model field. Every sortable field
# is text, so sorting is case-insensitive (Lower) and blank values are
# pushed last in both directions; ties fall back to the model's
# default legacy ordering so the sort is stable.
LIST_SORTS = {
    "year": "year",
    "vin": "vin",
    "owner": "owner_name",
    "country": "country",
    "state": "state",
    "city": "city",
    "status": "status",
}
LIST_COLUMNS = (
    ("year", "Year"),
    ("vin", "VIN / chassis"),
    ("owner", "Owner"),
    ("city", "City"),
    ("state", "State"),
    ("country", "Country"),
    ("status", "Status"),
)
LIST_PER_PAGE_CHOICES = ("10", "50", "100", "all")
LIST_DEFAULT_PER_PAGE = "50"


# Summary-page filters: the summary breakdown rows link here, one
# GET parameter per breakdown dimension. "__blank__" selects the cars
# with nothing recorded for the field (the summary's "Not recorded"
# rows). Values match case-insensitively; the data cleanup keeps one
# canonical spelling per value, so a filtered list lines up with the
# summary count it was clicked from.
LIST_FILTERS = {
    "year": "year",
    "country": "country",
    "state": "state",
    "color": "curr_color_ext",
    "engine": "engine_size",
    "fuel": "fuel_delivery",
    "status": "status",
    "transmission": "transmission",
}
LIST_FILTER_LABELS = {
    "year": "Year",
    "country": "Country",
    "state": "State",
    "color": "Current color",
    "engine": "Engine size",
    "fuel": "Fuel delivery",
    "status": "Status",
    "transmission": "Transmission",
}
LIST_FILTER_BLANK = "__blank__"


def car_list(request, slug):
    registry = get_object_or_404(Registry, slug=slug)
    cars = registry.cars.filter(moderation_status=APPROVED)
    query = request.GET.get("q", "").strip()
    if query:
        cars = cars.filter(
            Q(vin__icontains=query)
            # Owners who opted out of public naming are not searchable
            # by name either — the name must not surface via results.
            | Q(owner_name__icontains=query, show_owner_name=True)
            | Q(country__icontains=query)
            | Q(year__icontains=query)
        )

    # Summary filters (see LIST_FILTERS): every recognised parameter
    # present is applied, so a summary link narrows the list to that
    # breakdown row's cars and filters compose with search and sort.
    active_filters = []
    filter_params = {}
    for param, field in LIST_FILTERS.items():
        raw = request.GET.get(param, "")
        if not raw:
            continue
        filter_params[param] = raw
        if raw == LIST_FILTER_BLANK:
            cars = cars.filter(**{field: ""})
            value_label = "Not recorded"
        else:
            cars = cars.filter(**{f"{field}__iexact": raw})
            value_label = raw
            if field == "status":
                value_label = dict(Car.Status.choices).get(raw, raw)
            elif field == "transmission":
                value_label = dict(Car.Transmission.choices).get(raw, raw)
        active_filters.append(
            {"label": LIST_FILTER_LABELS[param], "value_label": value_label}
        )
    filter_qs = ("&" + urlencode(filter_params)) if filter_params else ""

    # Sorting: unknown keys/directions fall back to the default
    # (legacy) ordering rather than erroring.
    sort = request.GET.get("sort", "")
    if sort not in LIST_SORTS:
        sort = ""
    direction = request.GET.get("dir", "asc")
    if direction not in ("asc", "desc"):
        direction = "asc"
    if sort:
        field = LIST_SORTS[sort]
        lowered = Lower(field)
        cars = cars.annotate(
            _sort_blank=Case(
                When(**{field: ""}, then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
        ).order_by(
            "_sort_blank",
            lowered.desc() if direction == "desc" else lowered.asc(),
            "legacy_id",
            "id",
        )

    # Page size: 10 / 50 / 100 / all, default 50; anything else falls
    # back to the default. "All" is one page holding the whole list.
    per_page = request.GET.get("per_page", LIST_DEFAULT_PER_PAGE)
    if per_page not in LIST_PER_PAGE_CHOICES:
        per_page = LIST_DEFAULT_PER_PAGE
    cars = cars.prefetch_related("photos")
    if per_page == "all":
        paginator = Paginator(cars, max(cars.count(), 1))
    else:
        paginator = Paginator(cars, int(per_page))
    page = paginator.get_page(request.GET.get("page"))

    # Column headers: each links to this same list sorted by that
    # column (clicking the active column flips its direction) and
    # carries the current search and page size along, so the three
    # controls never reset each other.
    columns = []
    for key, label in LIST_COLUMNS:
        params = {"sort": key, "per_page": per_page}
        params.update(filter_params)
        if query:
            params["q"] = query
        params["dir"] = (
            "desc" if sort == key and direction == "asc" else "asc"
        )
        columns.append(
            {
                "label": label,
                "url": "?" + urlencode(params),
                "active": sort == key,
                "indicator": "▲" if direction == "asc" else "▼",
            }
        )

    # Recently added strip (shared with the site home page): only on
    # the plain first page of the list — a search or filter result
    # page is about the cars it found, not the newest arrivals.
    recent_cars = []
    if not query and not active_filters and page.number == 1:
        recent_cars = (
            registry.cars.filter(moderation_status=APPROVED, photos__isnull=False)
            .prefetch_related("photos")
            .order_by("-created_at", "-id")
            .distinct()[:6]
        )

    return render(
        request,
        "registry/car_list.html",
        {
            "registry": registry,
            "page": page,
            "query": query,
            "sort": sort,
            "dir": direction,
            "per_page": per_page,
            "columns": columns,
            "active_filters": active_filters,
            "filter_params": filter_params,
            "filter_qs": filter_qs,
            "recent_cars": recent_cars,
        },
    )


def car_detail(request, slug, pk):
    registry = get_object_or_404(Registry, slug=slug)
    car = get_object_or_404(Car, registry=registry, pk=pk)
    # Unapproved cars are not public: only their owner/submitter and
    # the registry's moderators may view them.
    if car.moderation_status != APPROVED and not (
        user_owns_car(request.user, car)
        or user_can_moderate(request.user, registry)
    ):
        raise Http404("Car not found")
    has_pending_claim = bool(
        request.user.is_authenticated
        and car.claim_requests.filter(
            user=request.user, status=ClaimRequest.Status.PENDING
        ).exists()
    )
    return render(
        request,
        "registry/car_detail.html",
        {
            "registry": registry,
            "car": car,
            "is_owner": user_owns_car(request.user, car),
            "has_pending_claim": has_pending_claim,
        },
    )


def _breakdown(cars, field, total, order="count", filter_param=None):
    """Aggregate counts for one field, as display rows.

    Aggregates only: each row is a field value, how many cars have it,
    and its share of the registry total. Blank values are grouped as
    "Not recorded" so the shares add up to 100%. When filter_param is
    given, each row also carries the car-list filter that selects
    exactly that row's cars, so the template can link the row to the
    filtered list.
    """
    rows = cars.values(field).annotate(n=Count("id"))
    if order == "value":
        rows = rows.order_by(field)
    else:
        rows = rows.order_by("-n", field)
    out = []
    for row in rows:
        item = {
            "label": row[field] if row[field] else "Not recorded",
            "count": row["n"],
            "pct": (100.0 * row["n"] / total) if total else 0.0,
        }
        if filter_param:
            item["filter_param"] = filter_param
            item["filter_value"] = row[field] if row[field] else LIST_FILTER_BLANK
        out.append(item)
    return out


def _breakdown_choices(cars, field, choices, total, filter_param=None):
    """Like _breakdown, but for a choices field: rows show the choice
    labels, in the order the choices are declared. The filter value
    carried by each row is the stored choice key, not the label."""
    counts = dict(cars.values(field).annotate(n=Count("id")).values_list(field, "n"))
    labels = dict(choices)
    rows = []
    for value in labels:
        n = counts.pop(value, 0)
        if n:
            item = {
                "label": labels[value],
                "count": n,
                "pct": (100.0 * n / total) if total else 0.0,
            }
            if filter_param:
                item["filter_param"] = filter_param
                item["filter_value"] = value
            rows.append(item)
    # Any stored value not among the declared choices (shouldn't happen,
    # but stay honest): group the remainder rather than dropping it.
    # The remainder mixes values, so its row carries no single filter.
    remainder = sum(counts.values())
    if remainder:
        rows.append({
            "label": "Not recorded",
            "count": remainder,
            "pct": (100.0 * remainder / total) if total else 0.0,
        })
    return rows


# The legacy data spells the United States three ways.
US_COUNTRIES_Q = (
    Q(country__iexact="United States")
    | Q(country__iexact="USA")
    | Q(country__iexact="United States of America")
)


def registry_summary(request, slug):
    """Public aggregate statistics for one registry.

    Shows counts and breakdowns only — no owner names, emails, VINs or
    any other per-car information. Pending/rejected cars are excluded:
    the summary describes the public registry.
    """
    registry = get_object_or_404(Registry, slug=slug)
    cars = registry.cars.filter(moderation_status=APPROVED)
    total = cars.count()
    registered_yes = cars.filter(registered__iexact="yes").count()
    titled_yes = cars.filter(titled__iexact="yes").count()
    us_cars = cars.filter(US_COUNTRIES_Q)
    pct = (lambda n: (100.0 * n / total) if total else 0.0)
    return render(
        request,
        "registry/registry_summary.html",
        {
            "registry": registry,
            "total": total,
            "registered_yes": registered_yes,
            "registered_pct": pct(registered_yes),
            "titled_yes": titled_yes,
            "titled_pct": pct(titled_yes),
            "us_total": us_cars.count(),
            "by_year": _breakdown(cars, "year", total, order="value", filter_param="year"),
            "by_country": _breakdown(cars, "country", total, filter_param="country"),
            "by_state": _breakdown(us_cars, "state", total, filter_param="state"),
            "by_color": _breakdown(cars, "curr_color_ext", total, filter_param="color"),
            "by_engine": _breakdown(cars, "engine_size", total, filter_param="engine"),
            "by_fuel": _breakdown(cars, "fuel_delivery", total, filter_param="fuel"),
            "by_status": _breakdown_choices(
                cars, "status", Car.Status.choices, total, filter_param="status"
            ),
            "by_transmission": _breakdown_choices(
                cars, "transmission", Car.Transmission.choices, total,
                filter_param="transmission",
            ),
        },
    )


def registry_research(request, slug):
    """Public Research page for one registry: its external research
    links (market checks, shipping calculators, auction results),
    maintained per registry in the admin via ResearchLink. A registry
    with no links yet gets a short placeholder note, not an error.
    """
    registry = get_object_or_404(Registry, slug=slug)
    return render(
        request,
        "registry/research.html",
        {
            "registry": registry,
            "links": registry.research_links.all(),
        },
    )


def vin_decoder(request, slug):
    """Public X1/9 VIN decoder, linked from the Research page.
    X1/9 only — the formats decoded are that model's, so other
    registries 404. Decoding is advisory: it explains the number
    and flags what looks off, and when the number belongs to a car
    in this registry it links to that car's page."""
    registry = get_object_or_404(Registry, slug=slug)
    if registry.model.strip().upper() != "X1/9":
        raise Http404
    raw = request.GET.get("vin", "")
    result = match = None
    if raw.strip():
        result = decode_x19_vin(raw)
        cleaned = result["cleaned"]
        match = (
            registry.cars.filter(moderation_status=APPROVED)
            .filter(Q(vin__iexact=raw.strip()) | Q(vin__iexact=cleaned))
            .first()
        )
    return render(
        request,
        "registry/vin_decoder.html",
        {"registry": registry, "vin": raw, "result": result, "match": match},
    )


def x19_facts(request, slug):
    """Public X1/9 facts & history page, linked from the Research
    page. X1/9 only, like the VIN decoder. The historical content
    is curated in the template with its sources named; the one
    live part is the "in this registry" section, counted here
    from the registry's approved cars by recorded year."""
    registry = get_object_or_404(Registry, slug=slug)
    if registry.model.strip().upper() != "X1/9":
        raise Http404
    years = {}
    unknown = 0
    total = 0
    for text in registry.cars.filter(
        moderation_status=APPROVED
    ).values_list("year", flat=True):
        total += 1
        digits = "".join(c for c in (text or "") if c.isdigit())
        year = int(digits[:4]) if len(digits) >= 4 else None
        if year and 1960 <= year <= 2030:
            years[year] = years.get(year, 0) + 1
        else:
            unknown += 1
    return render(
        request,
        "registry/x19_facts.html",
        {
            "registry": registry,
            "total": total,
            "year_rows": sorted(years.items()),
            "unknown_years": unknown,
        },
    )


def x19_factory_data(request, slug):
    """Public X1/9 factory data page, linked from the Research page:
    paint codes and color charts by year, engine / gearbox / fuel
    offerings by year, the factory Data and Characteristics books,
    and the state of production numbers. X1/9 only, like the facts
    page. Content is curated in the template with sources named;
    the color chart scans are static files under
    registry/static/registry/factory/ (fetched onto the server at
    deploy time — they are not in git, see PROTOTYPE_NOTES)."""
    registry = get_object_or_404(Registry, slug=slug)
    if registry.model.strip().upper() != "X1/9":
        raise Http404
    return render(
        request,
        "registry/x19_factory_data.html",
        {"registry": registry},
    )


# ---------------------------------------------------------------- accounts

def signup(request):
    if request.user.is_authenticated:
        return redirect("registry:home")
    if request.method == "POST":
        form = SignupForm(request.POST)
        if form.is_valid():
            user = form.save()
            AccountProfile.objects.get_or_create(user=user)
            _send_verification_email(request, user)
            login(request, user)
            messages.success(
                request,
                "Welcome — your account is ready and you are signed "
                "in. We've sent a verification link to your email "
                "address; please open it to verify your address.",
            )
            return redirect("registry:home")
    else:
        form = SignupForm()
    return render(request, "registry/signup.html", {"form": form})


def verify_email(request, uidb64, token):
    User = get_user_model()
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (User.DoesNotExist, ValueError, TypeError):
        user = None
    if user is not None and email_verification_token.check_token(user, token):
        profile, _ = AccountProfile.objects.get_or_create(user=user)
        profile.email_verified = True
        profile.verified_email = user.email
        profile.save(update_fields=["email_verified", "verified_email"])
        messages.success(
            request,
            "Your email address is verified. If it's the address a "
            "registry has on file for your car, claiming is now "
            "instant.",
        )
    else:
        messages.error(
            request,
            "That verification link is invalid or has expired. "
            "Sign in and use the resend button on My cars.",
        )
    return redirect("registry:my_cars" if request.user.is_authenticated
                    else "registry:home")


@login_required
@require_POST
def resend_verification(request):
    if email_is_verified(request.user):
        messages.info(request, "Your email address is already verified.")
    elif not request.user.email:
        messages.error(request, "Your account has no email address.")
    else:
        _send_verification_email(request, request.user)
        messages.success(
            request, "Verification email sent — check your inbox."
        )
    return redirect("registry:my_cars")


# ---------------------------------------------------------------- claiming

@login_required
def claim_car(request, slug, pk):
    registry = get_object_or_404(Registry, slug=slug)
    car = get_object_or_404(Car, registry=registry, pk=pk)
    if car.moderation_status != APPROVED and not user_can_moderate(
        request.user, registry
    ):
        raise Http404("Car not found")
    detail_url = "registry:car_detail"
    if request.method == "POST":
        if car.claimed_by_id == request.user.pk:
            messages.info(request, "This car is already on your account.")
            return redirect(detail_url, slug=slug, pk=pk)
        if car.claimed_by_id is not None:
            messages.info(
                request, "This car has already been claimed by its owner."
            )
            return redirect(detail_url, slug=slug, pk=pk)
        # The one place the private email is ever read outside the
        # admin: compared against the signed-in account's email, and
        # the result is all that leaves this block. The claimant is
        # never told the address on file, nor whether one exists.
        # The match only counts from a VERIFIED account — anyone can
        # type someone else's address into a signup form, so an
        # unverified "match" must queue for a human like any other
        # unproven claim.
        account_email = (request.user.email or "").strip().lower()
        on_file_email = (car.owner_email_private or "").strip().lower()
        if (
            account_email
            and on_file_email
            and account_email == on_file_email
            and email_is_verified(request.user)
        ):
            car.claimed_by = request.user
            car.save(update_fields=["claimed_by"])
            # Any earlier queued claim by this same user for this car
            # is now moot — close it out so the queue stays clean.
            car.claim_requests.filter(
                user=request.user, status=ClaimRequest.Status.PENDING
            ).update(
                status=ClaimRequest.Status.APPROVED,
                decided_at=timezone.now(),
            )
            claim_message = (
                "This car is now on your account. You can update its "
                "record from My cars."
            )
            if car.status in (Car.Status.SOLD, Car.Status.SOLD_ABROAD):
                claim_message += (
                    " Note: its status still shows as sold — when "
                    "you're ready, update it from the car's edit page."
                )
            messages.success(request, claim_message)
            return redirect("registry:my_cars")
        form = ClaimForm(request.POST)
        note = form.cleaned_data["note"] if form.is_valid() else ""
        existing = car.claim_requests.filter(
            user=request.user, status=ClaimRequest.Status.PENDING
        ).first()
        if existing is not None:
            messages.info(
                request,
                "Your claim for this car is already with the moderators.",
            )
        else:
            ClaimRequest.objects.create(car=car, user=request.user, note=note)
            _notify_moderators(
                registry,
                f"[{registry.name}] A claim needs review",
                f"{request.user.username} has asked to claim the "
                f"{car.year} {registry.make} {registry.model} "
                f"(VIN {car.vin or 'not recorded'}).\n\n"
                "Review it in the moderation queue.",
                request=request,
            )
            messages.success(
                request,
                "Your claim has been submitted for moderator review. "
                "You'll see the outcome under My cars.",
            )
        return redirect(detail_url, slug=slug, pk=pk)
    return render(
        request,
        "registry/claim.html",
        {
            "registry": registry,
            "car": car,
            "form": ClaimForm(),
            "email_verified": email_is_verified(request.user),
        },
    )


# ------------------------------------------------------------- owner pages

@login_required
def my_cars(request):
    cars = (
        Car.objects.filter(
            Q(claimed_by=request.user) | Q(submitted_by=request.user)
        )
        .select_related("registry")
        .prefetch_related("photos")
        .distinct()
    )
    claims = (
        ClaimRequest.objects.filter(user=request.user)
        .select_related("car", "car__registry")
        .order_by("-created_at")
    )
    moderated = (
        Registry.objects.all()
        if request.user.is_superuser
        else request.user.moderated_registries.all()
    )
    return render(
        request,
        "registry/my_cars.html",
        {
            "cars": cars,
            "claims": claims,
            "moderated": moderated,
            "email_verified": email_is_verified(request.user),
        },
    )


# ------------------------------------------------------------- VIN checks
# Advisory only: these never block a submission. Legitimate oddballs
# exist (grey-market cars, partial numbers from old records), so the
# most a suspicious number earns is a note to the submitter and, for
# cars headed to the moderation queue, to the moderators.

_VIN_VALUES = {
    **{str(d): d for d in range(10)},
    "A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6, "G": 7, "H": 8,
    "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9, "S": 2,
    "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9,
}
_VIN_WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]


def _vin_check_digit_ok(vin):
    total = sum(_VIN_VALUES[c] * w for c, w in zip(vin, _VIN_WEIGHTS))
    remainder = total % 11
    return vin[8] == ("X" if remainder == 10 else str(remainder))


def x19_vin_warning(vin):
    """Sanity-check an X1/9 VIN/chassis number. Returns a short note
    when the number looks off, or None when it matches one of the
    known X1/9 formats."""
    v = (vin or "").strip().upper()
    if not v:
        return None
    if any(c in v for c in "IOQ"):
        return (
            "it contains a letter that never appears in a real VIN "
            "(I, O or Q) — a character may have been misread."
        )
    if v.startswith("128AS"):
        # Pre-1981 chassis number: prefix plus serial, and no
        # checksum exists to test it against.
        return None
    if len(v) == 17 and v.startswith(("ZFA128", "ZBB128")):
        # European-style format: position 9 is a fixed 0 rather than
        # a computed check digit, so there is nothing more to test.
        return None
    if len(v) == 17 and v.startswith(("ZFABS", "ZBBBS")):
        if all(c in _VIN_VALUES for c in v):
            if _vin_check_digit_ok(v):
                return None
            return (
                "its check digit doesn't compute — position 9 of a "
                "North American VIN is calculated from the other "
                "digits, so one of them may have a typo."
            )
    return (
        "it doesn't match a known X1/9 number format (128AS…, "
        "ZFA128AS…, ZFABS… or ZBBBS…)."
    )


@login_required
def car_add(request, slug):
    registry = get_object_or_404(Registry, slug=slug)
    if request.method == "POST":
        form = CarSubmissionForm(request.POST)
        if form.is_valid():
            vin = form.cleaned_data.get("vin", "").strip()
            # Duplicate guard: one record per VIN per registry. A
            # match almost always means the car is already here and
            # the submitter should claim that record instead.
            duplicate = (
                registry.cars.filter(vin__iexact=vin).first() if vin else None
            )
            if duplicate is not None:
                form.add_error(
                    "vin",
                    "A car with this VIN is already in this registry. "
                    "If it's your car, open its record and claim it "
                    "instead of adding a duplicate.",
                )
            else:
                car = form.save(commit=False)
                car.registry = registry
                car.submitted_by = request.user
                # Auto-approve is per-registry, and only counts for
                # verified accounts (same gate as instant claims).
                if registry.auto_approve_cars and email_is_verified(
                    request.user
                ):
                    car.moderation_status = APPROVED
                else:
                    car.moderation_status = PENDING
                car.save()
                # Soft VIN check (X1/9 registry only): warn, never
                # block — the submission stands either way.
                vin_note = (
                    x19_vin_warning(car.vin)
                    if registry.model.strip().upper() == "X1/9"
                    else None
                )
                if vin_note:
                    messages.warning(
                        request,
                        "Note on the VIN you entered: "
                        + vin_note
                        + " The submission still went through — if "
                        "the number needs correcting, you can fix "
                        "it from the car's edit page.",
                    )
                if car.moderation_status == APPROVED:
                    messages.success(
                        request,
                        "Your car has been added to the registry — "
                        "it's live now.",
                    )
                else:
                    messages.success(
                        request,
                        "Your car has been submitted. It will appear "
                        "in the registry once a moderator approves "
                        "it; meanwhile it's listed under My cars.",
                    )
                    review_body = (
                        f"{request.user.username} submitted a "
                        f"{car.year} {registry.make} {registry.model} "
                        f"(VIN {car.vin or 'not recorded'})."
                    )
                    if vin_note:
                        review_body += f"\n\nVIN note: {vin_note}"
                    review_body += (
                        "\n\nReview it in the moderation queue."
                    )
                    _notify_moderators(
                        registry,
                        f"[{registry.name}] A new car needs review",
                        review_body,
                        request=request,
                    )
                return redirect("registry:my_cars")
    else:
        form = CarSubmissionForm()
    return render(
        request,
        "registry/car_add.html",
        {"registry": registry, "form": form},
    )


@login_required
def car_edit(request, slug, pk):
    registry = get_object_or_404(Registry, slug=slug)
    car = get_object_or_404(Car, registry=registry, pk=pk)
    if not user_owns_car(request.user, car):
        raise PermissionDenied("You can only edit your own cars.")
    if request.method == "POST":
        form = CarEditForm(request.POST, instance=car)
        if form.is_valid():
            form.save()
            messages.success(request, "Your car's record has been updated.")
            return redirect("registry:my_cars")
    else:
        form = CarEditForm(instance=car)
    return render(
        request,
        "registry/car_edit.html",
        {
            "registry": registry,
            "car": car,
            "form": form,
            "photo_form": PhotoUploadForm(),
            "photo_limit": MAX_PHOTOS_PER_CAR,
            "photo_count": car.photos.count(),
        },
    )


@login_required
@require_POST
def photo_upload(request, slug, pk):
    registry = get_object_or_404(Registry, slug=slug)
    car = get_object_or_404(Car, registry=registry, pk=pk)
    if not user_owns_car(request.user, car):
        raise PermissionDenied("You can only add photos to your own cars.")
    if car.photos.count() >= MAX_PHOTOS_PER_CAR:
        messages.error(
            request,
            f"This car already has {MAX_PHOTOS_PER_CAR} photos, the "
            "most a car can have. Delete one to add another.",
        )
        return redirect("registry:car_edit", slug=slug, pk=pk)
    form = PhotoUploadForm(request.POST, request.FILES)
    if form.is_valid():
        files = form.cleaned_data["image"]
        caption = form.cleaned_data["caption"]
        room = MAX_PHOTOS_PER_CAR - car.photos.count()
        added = files[:room]
        order = (
            car.photos.order_by("-sort_order")
            .values_list("sort_order", flat=True)
            .first()
            or 0
        )
        for upload in added:
            order += 10
            Photo.objects.create(
                car=car, image=upload, caption=caption, sort_order=order
            )
        if len(added) == 1:
            messages.success(request, "Photo added.")
        elif added:
            messages.success(request, f"Added {len(added)} photos.")
        skipped = len(files) - len(added)
        if skipped:
            messages.error(
                request,
                f"{skipped} photo{'s' if skipped != 1 else ''} not "
                f"added — a car can have at most "
                f"{MAX_PHOTOS_PER_CAR}. Delete some to make room.",
            )
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect("registry:car_edit", slug=slug, pk=pk)


@login_required
@require_POST
def photo_delete(request, slug, pk, photo_pk):
    registry = get_object_or_404(Registry, slug=slug)
    car = get_object_or_404(Car, registry=registry, pk=pk)
    if not user_owns_car(request.user, car):
        raise PermissionDenied("You can only change your own cars' photos.")
    photo = get_object_or_404(Photo, car=car, pk=photo_pk)
    photo.image.delete(save=False)
    photo.delete()
    messages.success(request, "Photo deleted.")
    return redirect("registry:car_edit", slug=slug, pk=pk)


@login_required
@require_POST
def photo_move(request, slug, pk, photo_pk, direction):
    registry = get_object_or_404(Registry, slug=slug)
    car = get_object_or_404(Car, registry=registry, pk=pk)
    if not user_owns_car(request.user, car):
        raise PermissionDenied("You can only change your own cars' photos.")
    if direction not in ("earlier", "later"):
        raise Http404("Unknown direction")
    photo = get_object_or_404(Photo, car=car, pk=photo_pk)
    photos = list(car.photos.all())
    index = photos.index(photo)
    swap = index - 1 if direction == "earlier" else index + 1
    if 0 <= swap < len(photos):
        photos[index], photos[swap] = photos[swap], photos[index]
        # Renumber the whole car (10, 20, 30...) so the stored order
        # always matches the display order, legacy all-zero rows too.
        for i, item in enumerate(photos):
            new_order = (i + 1) * 10
            if item.sort_order != new_order:
                item.sort_order = new_order
                item.save(update_fields=["sort_order"])
    return redirect("registry:car_edit", slug=slug, pk=pk)


@login_required
@require_POST
def car_mark_sold(request, slug, pk):
    """Owner marks their car sold: the record stays in the registry
    (marked sold), and the claim is released so the next owner can
    claim it in their turn."""
    registry = get_object_or_404(Registry, slug=slug)
    car = get_object_or_404(Car, registry=registry, pk=pk)
    if not user_owns_car(request.user, car):
        raise PermissionDenied("You can only do this with your own cars.")
    car.status = Car.Status.SOLD
    car.claimed_by = None
    car.submitted_by = None
    car.save(update_fields=["status", "claimed_by", "submitted_by"])
    messages.success(
        request,
        "Marked as sold. The record stays in the registry, and its "
        "new owner can claim it when they find it.",
    )
    return redirect("registry:my_cars")


@login_required
@require_POST
def car_withdraw(request, slug, pk):
    """Submitter withdraws a car that is still waiting for approval.
    Approved cars are part of the public record and can't be deleted
    this way."""
    registry = get_object_or_404(Registry, slug=slug)
    car = get_object_or_404(Car, registry=registry, pk=pk)
    if car.submitted_by_id != request.user.pk or car.moderation_status != PENDING:
        raise PermissionDenied(
            "Only the submitter can withdraw a car, and only while "
            "it is still pending."
        )
    for photo in car.photos.all():
        photo.image.delete(save=False)
    car.delete()
    messages.success(request, "Submission withdrawn.")
    return redirect("registry:my_cars")


@login_required
def flag_car(request, slug, pk):
    registry = get_object_or_404(Registry, slug=slug)
    car = get_object_or_404(Car, registry=registry, pk=pk)
    if car.moderation_status != APPROVED:
        raise Http404("Car not found")
    if request.method == "POST":
        form = FlagForm(request.POST)
        if form.is_valid():
            Flag.objects.create(
                car=car,
                reporter=request.user,
                note=form.cleaned_data["note"],
            )
            _notify_moderators(
                registry,
                f"[{registry.name}] An issue was reported",
                f"{request.user.username} reported an issue with "
                f"the {car.year} {registry.make} {registry.model} "
                f"(VIN {car.vin or 'not recorded'}).\n\n"
                "See it in the moderation queue.",
                request=request,
            )
            messages.success(
                request,
                "Thanks — a moderator will take a look.",
            )
            return redirect("registry:car_detail", slug=slug, pk=pk)
    else:
        form = FlagForm()
    return render(
        request,
        "registry/flag.html",
        {"registry": registry, "car": car, "form": form},
    )


# -------------------------------------------------------------- moderation

@login_required
def moderation(request):
    if request.user.is_superuser:
        registries = Registry.objects.all()
    else:
        registries = request.user.moderated_registries.all()
    if not registries.exists():
        raise PermissionDenied("You don't moderate any registry.")

    if request.method == "POST":
        action = request.POST.get("action", "")
        if action in ("claim_approve", "claim_reject"):
            claim = get_object_or_404(
                ClaimRequest,
                pk=request.POST.get("claim_id"),
                status=ClaimRequest.Status.PENDING,
            )
            if not user_can_moderate(request.user, claim.car.registry):
                raise PermissionDenied
            claim.status = (
                ClaimRequest.Status.APPROVED
                if action == "claim_approve"
                else ClaimRequest.Status.REJECTED
            )
            claim.decided_at = timezone.now()
            claim.decided_by = request.user
            claim.save(update_fields=["status", "decided_at", "decided_by"])
            if action == "claim_approve":
                claim.car.claimed_by = claim.user
                claim.car.save(update_fields=["claimed_by"])
                messages.success(request, "Claim approved.")
            else:
                messages.success(request, "Claim rejected.")
        elif action in ("car_approve", "car_reject"):
            car = get_object_or_404(
                Car, pk=request.POST.get("car_id"), moderation_status=PENDING
            )
            if not user_can_moderate(request.user, car.registry):
                raise PermissionDenied
            car.moderation_status = (
                APPROVED if action == "car_approve"
                else Car.ModerationStatus.REJECTED
            )
            car.save(update_fields=["moderation_status"])
            messages.success(
                request,
                "Car approved." if action == "car_approve" else "Car rejected.",
            )
        elif action == "flag_close":
            flag = get_object_or_404(
                Flag, pk=request.POST.get("flag_id"), status=Flag.Status.OPEN
            )
            if not user_can_moderate(request.user, flag.car.registry):
                raise PermissionDenied
            flag.status = Flag.Status.CLOSED
            flag.closed_at = timezone.now()
            flag.closed_by = request.user
            flag.save(update_fields=["status", "closed_at", "closed_by"])
            messages.success(request, "Report closed.")
        elif action == "toggle_auto_approve":
            registry = get_object_or_404(
                Registry, pk=request.POST.get("registry_id")
            )
            if not user_can_moderate(request.user, registry):
                raise PermissionDenied
            registry.auto_approve_cars = not registry.auto_approve_cars
            registry.save(update_fields=["auto_approve_cars"])
            messages.success(
                request,
                f"Auto-approve for {registry.name} is now "
                f"{'on' if registry.auto_approve_cars else 'off'}.",
            )
        return redirect("registry:moderation")

    claims = (
        ClaimRequest.objects.filter(
            status=ClaimRequest.Status.PENDING, car__registry__in=registries
        )
        .select_related("car", "car__registry", "user")
        .order_by("created_at")
    )
    pending_cars = (
        Car.objects.filter(moderation_status=PENDING, registry__in=registries)
        .select_related("registry", "submitted_by")
        .order_by("created_at")
    )
    flags = (
        Flag.objects.filter(status=Flag.Status.OPEN, car__registry__in=registries)
        .select_related("car", "car__registry", "reporter")
        .order_by("created_at")
    )
    return render(
        request,
        "registry/moderation.html",
        {
            "registries": registries,
            "claims": claims,
            "pending_cars": pending_cars,
            "flags": flags,
        },
    )


def _send_moderator_welcome(request, registry, new_mod, added_by):
    """Welcome email for a newly appointed registry moderator.

    Mark asked for this (Dec 15, 2026) so a new moderator is told
    they are set up, what the job is, and how to do it — without
    anyone having to explain it by hand each time. Sent through the
    same send_mail path as every other site email; fail_silently so
    a mail hiccup never blocks the appointment itself.
    """
    queue_url = request.build_absolute_uri(reverse("registry:moderation"))
    registry_url = request.build_absolute_uri(
        reverse("registry:car_list", args=[registry.slug])
    )
    auto = "on" if registry.auto_approve_cars else "off"
    body = (
        f"Hi {new_mod.username},\n\n"
        f"{added_by.username} has made you a moderator of the "
        f"{registry.name} registry on Garage Registry. You are all "
        "set up — there is nothing to install and no extra password. "
        "Just sign in with your usual account and open the moderation "
        "queue:\n\n"
        f"{queue_url}\n\n"
        "WHAT A MODERATOR DOES\n"
        "Moderators look after the registry: they review the small "
        "number of things that cannot approve themselves, and they "
        "keep the records accurate and welcoming. In practice that "
        "means checking the moderation queue now and then and "
        "dealing with whatever is waiting there.\n\n"
        "WHAT LANDS IN THE QUEUE\n"
        "Only exceptions — most of the site runs itself:\n"
        "- Claim requests that could not be approved automatically. "
        "(A claim approves itself when the account's verified email "
        "matches the email the registry has on file for the car; "
        "the rest come to you.)\n"
        "- New car submissions, but only while auto-approve is off "
        f"for the registry. It is currently {auto} for "
        f"{registry.name}.\n"
        "- Issue reports: a visitor has flagged a car record as "
        "wrong or needing a look.\n\n"
        "HOW TO WORK THE QUEUE\n"
        "1. Sign in, then open the moderation queue (the link above, "
        "or Admin in the site menu).\n"
        "2. Claims: read the claimant's note, open the car to look "
        "it over, then press Approve claim or Reject. Approving "
        "hands the car over to the claimant so they can edit it and "
        "add photos.\n"
        "3. New cars: open the car, check it is a genuine car with a "
        "plausible VIN, then Approve car or Reject. Reject is for "
        "spam, duplicates and test entries.\n"
        "4. Issue reports: read the report, open the car and fix the "
        "record if it is wrong (the car's edit page), then press "
        "Close on the report.\n"
        "5. Auto-approve: the toggle at the top of the queue turns "
        "automatic publishing of new cars on or off for the "
        "registry. Leave it as you found it unless the registry "
        "owner asks you to change it.\n\n"
        "GOOD TO KNOW\n"
        "- You will get an email whenever something new lands in "
        "the queue. No email means nothing is waiting.\n"
        "- Owner email addresses the registry holds on file are "
        "private. They are never shown on the site; please do not "
        "try to look them up or pass them on.\n"
        "- If a claim or a car looks doubtful, just leave it in the "
        "queue and ask the registry owner. Leaving something waiting "
        "does no harm; a wrong approval is harder to undo.\n\n"
        f"The registry itself is here: {registry_url}\n\n"
        "Thanks for helping look after it.\n"
    )
    send_mail(
        f"You are now a moderator of the {registry.name} registry",
        body,
        None,
        [new_mod.email],
        fail_silently=True,
    )


@login_required
def registry_moderators(request, slug):
    """Manage a registry's moderator list from inside the site.

    Built Dec 15, 2026 at Mark's request so appointing a moderator
    no longer means a trip into the Django admin. Anyone who can
    already moderate the registry can manage its list, with two
    guardrails: you cannot remove yourself (ask another moderator
    or the site admin), and appointments only go to existing,
    active accounts. Appointing someone sends them the welcome
    email (_send_moderator_welcome) with their duties and how to
    work the queue.
    """
    registry = get_object_or_404(Registry, slug=slug)
    if not user_can_moderate(request.user, registry):
        raise PermissionDenied("You don't moderate this registry.")
    User = get_user_model()

    if request.method == "POST":
        action = request.POST.get("action", "")
        target = get_object_or_404(User, pk=request.POST.get("user_id"))
        if action == "mod_add":
            if not target.is_active:
                messages.error(
                    request, "That account is not active, so it "
                    "cannot be made a moderator."
                )
            elif registry.moderators.filter(pk=target.pk).exists():
                messages.warning(
                    request,
                    f"{target.username} is already a moderator of "
                    f"{registry.name}.",
                )
            else:
                registry.moderators.add(target)
                if target.email:
                    _send_moderator_welcome(
                        request, registry, target, request.user
                    )
                messages.success(
                    request,
                    f"{target.username} is now a moderator of "
                    f"{registry.name}"
                    + (" and has been emailed their duties and "
                       "instructions." if target.email else "."),
                )
        elif action == "mod_remove":
            if target.pk == request.user.pk:
                messages.error(
                    request,
                    "You cannot remove yourself — ask another "
                    "moderator or the site admin to do it.",
                )
            elif registry.moderators.filter(pk=target.pk).exists():
                registry.moderators.remove(target)
                messages.success(
                    request,
                    f"{target.username} is no longer a moderator of "
                    f"{registry.name}.",
                )
        return redirect("registry:registry_moderators", slug=slug)

    moderators = list(registry.moderators.order_by("username"))
    eligible = (
        User.objects.filter(is_active=True, is_staff=False,
                            is_superuser=False)
        .exclude(pk__in=[u.pk for u in moderators])
        .order_by("username")
    )
    return render(
        request,
        "registry/moderators.html",
        {
            "registry": registry,
            "moderators": moderators,
            "eligible": eligible,
        },
    )
