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


class CarEditForm(YesNoDropdownMixin, forms.ModelForm):
    class Meta:
        model = Car
        fields = CAR_EDITABLE_FIELDS
        widgets = {"history": forms.Textarea(attrs={"rows": 6})}


class CarSubmissionForm(YesNoDropdownMixin, forms.ModelForm):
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
