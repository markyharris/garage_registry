from django.contrib import admin

from .models import Car, ClaimRequest, Flag, Photo, Registry, ResearchLink


class PhotoInline(admin.TabularInline):
    model = Photo
    extra = 1


@admin.register(Registry)
class RegistryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "make", "model", "auto_approve_cars")
    prepopulated_fields = {"slug": ("name",)}
    filter_horizontal = ("moderators",)


@admin.register(Car)
class CarAdmin(admin.ModelAdmin):
    # owner_email_private is deliberately NOT in list_display; it is visible
    # only on the change form, to support a future claim-your-car flow.
    list_display = ("legacy_id", "vin", "year", "owner_name", "country", "registry")
    list_filter = ("registry", "status", "moderation_status", "country")
    search_fields = ("vin", "owner_name", "country", "year")
    readonly_fields = ("created_at", "updated_at")
    inlines = (PhotoInline,)
    fieldsets = (
        (None, {
            "fields": (
                "registry", "legacy_id", "vin", "year",
                "country", "state", "city", "title_designation", "owner_name",
            ),
        }),
        ("Details", {
            "fields": (
                "status", "variant", "transmission",
                "engine_size", "engine_number", "body_number",
                "fuel_delivery", "build_date", "mileage",
                "registered", "titled", "history", "url",
            ),
        }),
        ("Colors", {
            "fields": (
                "orig_color_int", "orig_color_ext",
                "curr_color_int", "curr_color_ext",
            ),
        }),
        ("Owner display preferences", {
            "fields": ("show_owner_name", "show_city", "allow_contact"),
        }),
        ("Moderation", {
            "fields": ("moderation_status", "submitted_by",
                       "created_at", "updated_at"),
        }),
        ("Dates", {"fields": ("date_entered", "date_changed")}),
        ("Admin only — never shown publicly", {
            "fields": ("owner_email_private", "claimed_by",
                       "legacy_user_id", "legacy_picture"),
        }),
    )


@admin.register(ResearchLink)
class ResearchLinkAdmin(admin.ModelAdmin):
    # Research links are maintained here, per registry — adding or
    # reordering a link needs no code change.
    list_display = ("title", "registry", "url", "sort_order")
    list_filter = ("registry",)
    search_fields = ("title", "url", "description")


@admin.register(Photo)
class PhotoAdmin(admin.ModelAdmin):
    list_display = ("id", "car", "image", "caption", "sort_order")
    list_filter = ("car__registry",)


@admin.register(ClaimRequest)
class ClaimRequestAdmin(admin.ModelAdmin):
    # The car's private owner email is deliberately not shown here:
    # moderators decide from the claimant's note, not from the
    # on-file address.
    list_display = ("id", "car", "user", "status", "created_at", "decided_by")
    list_filter = ("status", "car__registry")
    search_fields = ("car__vin", "user__username", "note")
    readonly_fields = ("created_at",)


@admin.register(Flag)
class FlagAdmin(admin.ModelAdmin):
    list_display = ("id", "car", "reporter", "status", "created_at", "closed_by")
    list_filter = ("status", "car__registry")
    search_fields = ("car__vin", "reporter__username", "note")
    readonly_fields = ("created_at",)
