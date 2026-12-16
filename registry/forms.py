"""Forms for phase 2: signup, claims, owner editing, submissions, photos."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from PIL import Image

from .models import Car, Photo

# Uploaded photos are capped at 5 MB; the registry shows photos on web
# pages, so anything larger is waste. Enforced in the form so an
# oversized file gets a friendly error instead of a dropped request.
MAX_PHOTO_BYTES = 5 * 1024 * 1024

# A car can carry at most this many photos: enough to show a car
# properly without turning its page into an album, and a guard on
# the site's disk. Enforced in the upload view; owners can delete a
# photo to make room for another.
MAX_PHOTOS_PER_CAR = 10


class SignupForm(UserCreationForm):
    """Public account registration. Email is required: it is also the
    key the claim-your-car flow matches against the private on-file
    address, so an account without one could never claim instantly."""

    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "email")


class ClaimForm(forms.Form):
    note = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
        label="Note for the moderators (optional)",
        help_text="Anything that helps show this car is yours — "
                  "for example when and where you bought it.",
    )


class FlagForm(forms.Form):
    note = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4}),
        label="What's the issue?",
        help_text="Wrong details, a photo that isn't this car, "
                  "anything a moderator should look at.",
    )


# Fields an owner (or submitter) may edit on their own car. Deliberately
# excludes the VIN (the car's identity — moderators fix that in the
# admin), the registry, moderation state, the private email and claim
# bookkeeping.
CAR_EDITABLE_FIELDS = (
    "year", "country", "state", "city", "title_designation",
    "owner_name", "registered", "titled", "history", "url",
    "status", "variant", "transmission",
    "engine_size", "engine_number", "body_number", "fuel_delivery",
    "build_date", "mileage",
    "orig_color_int", "orig_color_ext", "curr_color_int", "curr_color_ext",
    "show_owner_name", "show_city", "allow_contact",
)


YES_NO_UNKNOWN_CHOICES = (
    ("", "Unknown"),
    ("Yes", "Yes"),
    ("No", "No"),
)


class YesNoDropdownMixin:
    """Present `registered` and `titled` as dropdowns in car forms.

    Both are free-text columns in the database (the legacy registry
    stored free text there), but in practice they are yes/no facts,
    so the forms offer Unknown / Yes / No and store those exact
    strings. If the car being edited already carries some other
    legacy value (the dump has "TBA" and "Not Applicable"), that
    value is appended as an extra option so it renders selected and
    saving the form never silently discards it.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("registered", "titled"):
            choices = list(YES_NO_UNKNOWN_CHOICES)
            current = self._stored_value(name)
            if current and current not in dict(choices):
                choices.append((current, current))
            self.fields[name] = forms.ChoiceField(
                choices=choices,
                required=False,
                label=name.capitalize(),
            )

    def _stored_value(self, name):
        # For an edit form the instance is the car being edited; for
        # a fresh submission form it is an unsaved Car with no values.
        instance = getattr(self, "instance", None)
        if instance is not None and instance.pk:
            return getattr(instance, name) or ""
        return self.initial.get(name, "") or ""


OTHER_CHOICE = "__other__"

# Standard values for the fields the legacy registry stored as free
# text and the summary page groups by. Anything outside the list is
# still possible through the paired "Other" type-in box (see the
# mixin below): engine swaps, two-tone paint, specific carb setups.
FUEL_DELIVERY_CHOICES = (
    "Carbureted",
    "Fuel Injected",
    "Programmable Engine Management",
)

ENGINE_SIZE_CHOICES = (
    "1300",
    "1500",
)

CURRENT_COLOR_CHOICES = (
    "Black", "Blue", "Blue Metallic", "Bronze", "Brown",
    "Champagne Silver", "Dark Green", "Dark Red", "Gold", "Green",
    "Light Blue Metallic", "Light Metallic Red", "Metallic Gold",
    "Orange", "Red", "Rosso", "Rosso Metallic", "Silver", "Tan",
    "Violet", "White", "Yellow",
)

COUNTRY_CHOICES = [
    "United States",
    "Argentina",
    "Australia",
    "Canada",
    "Denmark",
    "France",
    "Germany",
    "Greece",
    "Guatemala",
    "Ireland",
    "Italy",
    "Japan",
    "Netherlands",
    "New Zealand",
    "Norway",
    "Philippines",
    "Romania",
    "South Africa",
    "Sweden",
    "Switzerland",
    "Taiwan",
    "United Kingdom",
]

STATE_CHOICES = [
    "Alabama",
    "Alaska",
    "Arizona",
    "Arkansas",
    "California",
    "Colorado",
    "Connecticut",
    "Delaware",
    "Florida",
    "Georgia",
    "Hawaii",
    "Idaho",
    "Illinois",
    "Indiana",
    "Iowa",
    "Kansas",
    "Kentucky",
    "Louisiana",
    "Maine",
    "Maryland",
    "Massachusetts",
    "Michigan",
    "Minnesota",
    "Mississippi",
    "Missouri",
    "Montana",
    "Nebraska",
    "Nevada",
    "New Hampshire",
    "New Jersey",
    "New Mexico",
    "New York",
    "North Carolina",
    "North Dakota",
    "Ohio",
    "Oklahoma",
    "Oregon",
    "Pennsylvania",
    "Rhode Island",
    "South Carolina",
    "South Dakota",
    "Tennessee",
    "Texas",
    "Utah",
    "Vermont",
    "Virginia",
    "Washington",
    "West Virginia",
    "Wisconsin",
    "Wyoming",
    "Puerto Rico",
]

DROPDOWN_WITH_OTHER_FIELDS = {
    "fuel_delivery": FUEL_DELIVERY_CHOICES,
    "engine_size": ENGINE_SIZE_CHOICES,
    "curr_color_ext": CURRENT_COLOR_CHOICES,
    "country": COUNTRY_CHOICES,
    "state": STATE_CHOICES,
}


class DropdownWithOtherMixin:
    """Present fuel delivery, engine size and current exterior color
    as dropdowns of the standard values, each paired with an "Other"
    type-in box for the oddballs. The database columns stay free
    text; the form resolves the dropdown + type-in pair back into a
    single stored string. A car whose stored value sits outside the
    standard set opens with Other selected and the value filled in,
    so opening and saving the form never silently discards it."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, standard in DROPDOWN_WITH_OTHER_FIELDS.items():
            stored = self._stored_dropdown_value(name)
            if stored and stored not in standard:
                selected, other = OTHER_CHOICE, stored
            else:
                selected, other = stored, ""
            label = self.fields[name].label
            self.fields[name] = forms.ChoiceField(
                choices=[("", "Not recorded")]
                + [(value, value) for value in standard]
                + [(OTHER_CHOICE, "Other — type it in below")],
                required=False,
                label=label,
            )
            self.initial[name] = selected
            self.initial[f"{name}_other"] = other
            other_field = forms.CharField(
                required=False,
                label=f"{label} — other",
                help_text="Only used when the dropdown above "
                          "is set to Other.",
            )
            fields = {}
            for key, value in self.fields.items():
                fields[key] = value
                if key == name:
                    fields[f"{name}_other"] = other_field
            self.fields = fields

    def _stored_dropdown_value(self, name):
        # Same convention as YesNoDropdownMixin._stored_value.
        instance = getattr(self, "instance", None)
        if instance is not None and instance.pk:
            return getattr(instance, name) or ""
        return self.initial.get(name, "") or ""

    def clean(self):
        cleaned = super().clean()
        for name in DROPDOWN_WITH_OTHER_FIELDS:
            if cleaned.get(name) == OTHER_CHOICE:
                text = (cleaned.get(f"{name}_other") or "").strip()
                if text:
                    cleaned[name] = text
                else:
                    self.add_error(
                        f"{name}_other",
                        "Type the value here, or pick one of the "
                        "standard choices in the dropdown above.",
                    )
        return cleaned


class CarEditForm(YesNoDropdownMixin, DropdownWithOtherMixin,
                  forms.ModelForm):
    class Meta:
        model = Car
        fields = CAR_EDITABLE_FIELDS
        widgets = {"history": forms.Textarea(attrs={"rows": 6})}


class CarSubmissionForm(YesNoDropdownMixin, DropdownWithOtherMixin,
                        forms.ModelForm):
    """A logged-in user adding a car to a registry. Submissions start
    as moderation-pending in the view; the form only collects data."""

    class Meta:
        model = Car
        fields = ("vin",) + CAR_EDITABLE_FIELDS
        widgets = {"history": forms.Textarea(attrs={"rows": 6})}


def validate_photo_image(image):
    """The per-file upload rules (size cap, genuine image), shared by
    every upload path. Raises ValidationError with a friendly message
    naming the file; returns the file ready to save."""
    if image.size > MAX_PHOTO_BYTES:
        raise forms.ValidationError(
            f"{image.name} is {image.size / (1024 * 1024):.1f} MB; "
            f"the limit is {MAX_PHOTO_BYTES // (1024 * 1024)} MB. "
            "Please resize it and try again."
        )
    # An ImageField already rejects non-images; verify with Pillow
    # directly too, so a renamed non-image never reaches storage
    # even if field validation changes.
    try:
        image.seek(0)
        with Image.open(image) as probe:
            probe.verify()
    except Exception:
        raise forms.ValidationError(
            f"{image.name} is not a valid image. Please upload a "
            "JPEG, PNG, GIF or similar photo file."
        )
    image.seek(0)
    return image


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """A FileField that accepts several files at once (Django 5.2
    has no built-in one). Cleans to a list; every file must pass
    validate_photo_image, so one bad file refuses the whole batch
    and nothing is ever half-added."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_file_clean = super().clean
        if isinstance(data, (list, tuple)):
            files = [single_file_clean(item, initial) for item in data]
        else:
            files = [single_file_clean(data, initial)]
        for image in files:
            validate_photo_image(image)
        return files


class PhotoUploadForm(forms.Form):
    """Owner photo upload: one file or several at once. The caption,
    if given, applies to every photo in the batch."""

    image = MultipleFileField(
        label="Photos",
        help_text="You can select several photos at once.",
    )
    caption = forms.CharField(
        max_length=255,
        required=False,
        help_text="Optional — applied to every photo in this batch.",
    )
