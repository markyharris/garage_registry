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


class CarEditForm(forms.ModelForm):
    class Meta:
        model = Car
        fields = CAR_EDITABLE_FIELDS
        widgets = {"history": forms.Textarea(attrs={"rows": 6})}


class CarSubmissionForm(forms.ModelForm):
    """A logged-in user adding a car to a registry. Submissions start
    as moderation-pending in the view; the form only collects data."""

    class Meta:
        model = Car
        fields = ("vin",) + CAR_EDITABLE_FIELDS
        widgets = {"history": forms.Textarea(attrs={"rows": 6})}


class PhotoUploadForm(forms.ModelForm):
    class Meta:
        model = Photo
        fields = ("image", "caption")

    def clean_image(self):
        image = self.cleaned_data["image"]
        if image.size > MAX_PHOTO_BYTES:
            raise forms.ValidationError(
                f"That photo is {image.size / (1024 * 1024):.1f} MB; "
                f"the limit is {MAX_PHOTO_BYTES // (1024 * 1024)} MB. "
                "Please resize it and try again."
            )
        # Django's ImageField already rejects non-images; verify with
        # Pillow directly too, so a renamed non-image never reaches
        # storage even if field validation changes.
        try:
            image.seek(0)
            with Image.open(image) as probe:
                probe.verify()
        except Exception:
            raise forms.ValidationError(
                "That file is not a valid image. Please upload a "
                "JPEG, PNG, GIF or similar photo file."
            )
        image.seek(0)
        return image
