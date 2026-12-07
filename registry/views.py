from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render

from .models import Car, Registry


def home(request):
    registries = Registry.objects.annotate(car_count=Count("cars")).order_by("name")
    return render(
        request,
        "registry/home.html",
        {
            "registries": registries,
            "total_registries": registries.count(),
            "total_cars": Car.objects.count(),
        },
    )


def car_list(request, slug):
    registry = get_object_or_404(Registry, slug=slug)
    cars = registry.cars.all()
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
    paginator = Paginator(cars, 25)
    page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "registry/car_list.html",
        {"registry": registry, "page": page, "query": query},
    )


def car_detail(request, slug, pk):
    registry = get_object_or_404(Registry, slug=slug)
    car = get_object_or_404(Car, registry=registry, pk=pk)
    return render(
        request,
        "registry/car_detail.html",
        {"registry": registry, "car": car},
    )


def _breakdown(cars, field, total, order="count"):
    """Aggregate counts for one field, as display rows.

    Aggregates only: each row is a field value, how many cars have it,
    and its share of the registry total. Blank values are grouped as
    "Not recorded" so the shares add up to 100%.
    """
    rows = cars.values(field).annotate(n=Count("id"))
    if order == "value":
        rows = rows.order_by(field)
    else:
        rows = rows.order_by("-n", field)
    return [
        {
            "label": row[field] if row[field] else "Not recorded",
            "count": row["n"],
            "pct": (100.0 * row["n"] / total) if total else 0.0,
        }
        for row in rows
    ]


def _breakdown_choices(cars, field, choices, total):
    """Like _breakdown, but for a choices field: rows show the choice
    labels, in the order the choices are declared."""
    counts = dict(cars.values(field).annotate(n=Count("id")).values_list(field, "n"))
    labels = dict(choices)
    rows = []
    for value in labels:
        n = counts.pop(value, 0)
        if n:
            rows.append({
                "label": labels[value],
                "count": n,
                "pct": (100.0 * n / total) if total else 0.0,
            })
    # Any stored value not among the declared choices (shouldn't happen,
    # but stay honest): group the remainder rather than dropping it.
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
    any other per-car information.
    """
    registry = get_object_or_404(Registry, slug=slug)
    cars = registry.cars.all()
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
            "by_year": _breakdown(cars, "year", total, order="value"),
            "by_country": _breakdown(cars, "country", total),
            "by_state": _breakdown(us_cars, "state", total),
            "by_color": _breakdown(cars, "curr_color_ext", total),
            "by_engine": _breakdown(cars, "engine_size", total),
            "by_fuel": _breakdown(cars, "fuel_delivery", total),
            "by_status": _breakdown_choices(cars, "status", Car.Status.choices, total),
            "by_transmission": _breakdown_choices(
                cars, "transmission", Car.Transmission.choices, total
            ),
        },
    )
