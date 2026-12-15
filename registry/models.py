from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from django.db import models
from django.utils import timezone


class Registry(models.Model):
    """A registry for one make/model of vehicle (e.g. the Fiat X1/9 registry).

    The platform is multi-model from the start: each Registry is an
    independent collection of cars with its own moderators.
    """

    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    make = models.CharField(max_length=100)
    model = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    moderators = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="moderated_registries",
        help_text="Users who can moderate entries in this registry.",
    )
    auto_approve_cars = models.BooleanField(
        default=False,
        help_text="When on, new car submissions to this registry are "
                  "approved (publicly visible) immediately, with no "
                  "moderator step. When off (the default), submissions "
                  "wait in the moderation queue. Does not affect the "
                  "claim-your-car flow.",
    )
    logo = models.ImageField(
        upload_to="registry_logos/",
        blank=True,
        help_text="The make's corporate logo, shown next to this "
                  "registry's title and used as its pages' tab icon. "
                  "Optional: if left blank, a bundled logo file named "
                  "after the registry slug is used when one exists "
                  "(registry/static/registry/logos/<slug>.png).",
    )

    class Meta:
        verbose_name_plural = "registries"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def logo_url(self):
        """URL of this registry's logo, or "" when it has none.

        Resolution order: (1) the uploaded `logo` field; (2) a bundled
        static file at registry/logos/<slug>.png in the registry app's
        static files; (3) no logo. Templates use this one property for
        both the header image and the favicon, so the rule lives here
        and nowhere else.
        """
        if self.logo:
            return self.logo.url
        bundled = f"registry/logos/{self.slug}.png"
        if finders.find(bundled):
            return staticfiles_storage.url(bundled)
        return ""

    def can_moderate(self, user):
        """True when `user` counts as a moderator of this registry:
        staff and superuser accounts always count, and so does any
        account in this registry's `moderators` list (a moderator of
        a different registry does not count here). Anonymous users
        never count.

        This is the one place the rule lives. Templates cannot call
        methods that take arguments, so they reach it through the
        `can_moderate` filter in registry_extras:
        `{% if registry|can_moderate:user %}`. It gates
        moderator-only page furniture such as the "All registries"
        back link on the car list.
        """
        if user is None or not user.is_authenticated:
            return False
        if user.is_staff or user.is_superuser:
            return True
        return self.moderators.filter(pk=user.pk).exists()


class ResearchLink(models.Model):
    """An external research link for one registry (market checks,
    shipping calculators, auction results, and the like).

    Links live in the database, not in code, so a registry's Research
    page is maintained from the Django admin: add, edit, reorder or
    remove links per registry without touching the site code. The
    registry's header menu links to its Research page, which lists
    these in sort order.
    """

    registry = models.ForeignKey(
        Registry, on_delete=models.CASCADE, related_name="research_links"
    )
    title = models.CharField(max_length=200)
    url = models.URLField(max_length=500)
    description = models.TextField(
        blank=True,
        help_text="Optional short note shown under the link.",
    )
    sort_order = models.PositiveIntegerField(
        default=0,
        help_text="Links list lowest first; ties fall back to title.",
    )

    class Meta:
        ordering = ["sort_order", "title"]

    def __str__(self):
        return f"{self.title} ({self.registry})"


class Car(models.Model):
    """One vehicle in a registry.

    Fields mirror the legacy DaDaBIK `xregistry` table. Messy legacy values
    (years, build dates) are kept as text on purpose.
    """

    class Status(models.TextChoices):
        DRIVING = "driving", "Driving / on the road"
        PROJECT = "project", "Project / restoration"
        PARTS = "parts", "Parts car"
        SCRAPPED = "scrapped", "Scrapped / destroyed"
        SOLD = "sold", "Sold"
        SOLD_ABROAD = "sold_abroad", "Sold / exported"
        UNKNOWN = "unknown", "Unknown"

    class Transmission(models.TextChoices):
        MANUAL = "manual", "Manual"
        AUTOMATIC = "automatic", "Automatic"
        UNKNOWN = "unknown", "Unknown"

    class ModerationStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    registry = models.ForeignKey(
        Registry, on_delete=models.CASCADE, related_name="cars"
    )
    legacy_id = models.IntegerField(
        null=True, blank=True, db_index=True,
        help_text="Row id in the legacy database, if imported.",
    )

    vin = models.CharField("VIN / chassis number", max_length=100, blank=True)
    year = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    title_designation = models.CharField(max_length=200, blank=True)
    owner_name = models.CharField(
        max_length=200, blank=True,
        help_text="Owner name as shown publicly in the registry.",
    )
    registered = models.CharField(max_length=20, blank=True)
    titled = models.CharField(max_length=20, blank=True)
    history = models.TextField(blank=True)
    url = models.CharField("Owner web page", max_length=500, blank=True)
    engine_size = models.CharField(max_length=50, blank=True)
    fuel_delivery = models.CharField(max_length=50, blank=True)
    build_date = models.CharField(max_length=50, blank=True)
    orig_color_int = models.CharField("Original interior color", max_length=100, blank=True)
    orig_color_ext = models.CharField("Original exterior color", max_length=100, blank=True)
    curr_color_int = models.CharField("Current interior color", max_length=100, blank=True)
    curr_color_ext = models.CharField("Current exterior color", max_length=100, blank=True)
    mileage = models.IntegerField(null=True, blank=True)
    date_entered = models.DateField(null=True, blank=True)
    date_changed = models.DateField(null=True, blank=True)

    # Fields added Dec 2026, beyond the legacy table. Legacy imports leave
    # them at these defaults (status/transmission unknown, moderation
    # approved — the importer sets that explicitly) until owners fill
    # them in.
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.UNKNOWN,
        help_text="What state the car is in today, as far as anyone knows.",
    )
    variant = models.CharField(
        "Market / trim variant", max_length=100, blank=True,
        help_text='e.g. "US-spec" or "Euro-spec" for the X1/9.',
    )
    transmission = models.CharField(
        max_length=20, choices=Transmission.choices, default=Transmission.UNKNOWN,
    )
    engine_number = models.CharField(max_length=100, blank=True)
    body_number = models.CharField(
        max_length=100, blank=True,
        help_text="Coachbuilder body number (the Bertone number on an X1/9).",
    )
    city = models.CharField(max_length=100, blank=True)

    # Owner display preferences for public pages.
    show_owner_name = models.BooleanField(
        default=True,
        help_text="Show the owner name on public pages. The legacy "
                  "registry displayed names, so imported cars keep this on.",
    )
    show_city = models.BooleanField(
        default=False,
        help_text="Show the city on public pages (state/country still show).",
    )
    allow_contact = models.BooleanField(
        default=False,
        help_text="Let visitors contact the owner through the site (phase 2).",
    )

    moderation_status = models.CharField(
        max_length=20, choices=ModerationStatus.choices,
        default=ModerationStatus.PENDING,
        help_text="New submissions start as pending; legacy imports are "
                  "approved by the importer.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Legacy bookkeeping, not shown publicly.
    legacy_user_id = models.CharField(max_length=100, blank=True)
    legacy_picture = models.CharField(
        "Legacy picture filename", max_length=255, blank=True,
        help_text="Filename recorded in the legacy database, if any.",
    )

    # NEVER render this in a public template. It exists only in the admin,
    # to support a future "claim your car" flow that matches owners by email.
    owner_email_private = models.EmailField(
        blank=True,
        help_text="Admin only. Never shown publicly.",
    )
    claimed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="claimed_cars",
        help_text="Site account that has claimed this car (phase 2).",
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="submitted_cars",
        help_text="Site account that submitted this car through the web "
                  "form (blank for legacy imports).",
    )

    class Meta:
        ordering = ["legacy_id", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["registry", "legacy_id"],
                name="unique_legacy_id_per_registry",
            )
        ]

    def __str__(self):
        label = self.vin or f"car #{self.pk}"
        return f"{self.year} {label}".strip()

    def save(self, *args, **kwargs):
        """Keep the legacy `date_changed` honest.

        The field arrived with the old registry's data and the car
        page shows it as "Last changed", but nothing in the new site
        ever updated it — Mark Freeman spotted that on Dec 15, 2026,
        after freshening his own entry and watching the old date
        survive his edit. From now on every save stamps it with
        today's date, and it is added to update_fields saves, which
        would otherwise skip it. A legacy value survives until the
        car's first save in the new system — which is the truth:
        that save is when the record last changed here.
        """
        self.date_changed = timezone.localdate()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"date_changed"}
        super().save(*args, **kwargs)


class Photo(models.Model):
    """A photo of a car. A car can have any number of photos."""

    car = models.ForeignKey(Car, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="cars/")
    caption = models.CharField(max_length=255, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"Photo of {self.car} ({self.image.name})"


class ClaimRequest(models.Model):
    """A user's request to claim a car as theirs, for moderator review.

    Created only when the claimant's account email does NOT match the
    car's private on-file email (a match claims instantly, with no
    request stored). The on-file email itself is never copied onto the
    request, so the moderation queue can render requests freely without
    exposing it.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    car = models.ForeignKey(
        Car, on_delete=models.CASCADE, related_name="claim_requests"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="claim_requests",
    )
    note = models.TextField(
        blank=True,
        help_text="Claimant's note for the moderators (e.g. how they "
                  "know this car).",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="decided_claim_requests",
    )

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Claim by {self.user} on {self.car} ({self.status})"


class AccountProfile(models.Model):
    """Per-account state that doesn't belong on the auth user.

    Email verification: `email_verified` records that the address in
    `verified_email` proved it could receive mail (clicked the link we
    sent). Verification counts only while the account's current email
    still equals `verified_email`, so changing the address un-verifies
    the account until the new one is confirmed. Instant claims and
    auto-approved submissions are gated on this — an unverified
    account proves nothing about who owns an email address.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    email_verified = models.BooleanField(default=False)
    verified_email = models.EmailField(blank=True)

    def __str__(self):
        state = "verified" if self.email_verified else "unverified"
        return f"Profile for {self.user} ({state})"


class Flag(models.Model):
    """A visitor's report of an issue with a car's public record.

    Part of the exception-only moderation model: records need no
    routine review, but anyone signed in can flag a problem (wrong
    data, a car that isn't theirs being shown, anything) and a
    moderator then looks at just that car.
    """

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    car = models.ForeignKey(Car, on_delete=models.CASCADE, related_name="flags")
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="flags_filed",
    )
    note = models.TextField(
        help_text="What looks wrong with this record.",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN
    )
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="flags_closed",
    )

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Flag on {self.car} by {self.reporter} ({self.status})"
