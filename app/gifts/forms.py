import calendar

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from gifts.photos import read_photo

_MONTH_CHOICES = [(month, calendar.month_abbr[month]) for month in range(1, 13)]

_HTTPS_ONLY = URLValidator(schemes=["https"])
_URL_ERROR = "Use a link that starts with https://"


def clean_link(value: str) -> str:
    """HTTPS only: the link lands in an ``href`` the other person clicks.

    A bare ``example.com/coat`` gets ``https://`` in front. Any other
    scheme (``http:``, ``javascript:``, ``data:``) is rejected.
    """

    url = value.strip()
    if not url:
        return ""
    if "://" not in url:
        url = f"https://{url}"
    if len(url) > 500:
        raise ValidationError("Link is too long")
    try:
        _HTTPS_ONLY(url)
    except ValidationError:
        raise ValidationError(_URL_ERROR) from None
    return url


class KeepPersonForm(forms.Form):
    """Name of someone who will not sign in. Email is optional."""

    name = forms.CharField(
        max_length=100,
        label="Name",
        error_messages={"required": "Name is required"},
        widget=forms.TextInput(
            attrs={
                "id": "keep-name",
                "autocomplete": "off",
                "placeholder": "Their name",
            }
        ),
    )
    email = forms.EmailField(
        required=False,
        label="Email",
        widget=forms.EmailInput(
            attrs={"id": "keep-email", "autocomplete": "off", "placeholder": "optional"}
        ),
    )

    def clean_name(self) -> str:
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Name is required")
        return name

    def clean_email(self) -> str:
        return (self.cleaned_data.get("email") or "").strip()


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"autofocus": True, "autocomplete": "username"}
        )
        self.fields["password"].widget.attrs.update(
            {"autocomplete": "current-password"}
        )


class AddItemForm(forms.Form):
    """Add-item fields. List identity is the URL, not a picker on this form."""

    name = forms.CharField(
        max_length=200,
        label="Name",
        error_messages={"required": "Name is required"},
        widget=forms.TextInput(
            attrs={
                "autofocus": True,
                "autocomplete": "off",
                "placeholder": "What is it?",
            }
        ),
    )
    url = forms.CharField(
        max_length=500,
        required=False,
        label="Link",
        widget=forms.TextInput(attrs={"placeholder": "https://…"}),
    )
    price_text = forms.CharField(
        max_length=100,
        required=False,
        label="Price",
        help_text="US dollars",
        widget=forms.TextInput(
            attrs={"placeholder": "24.99", "autocomplete": "off"}
        ),
    )
    tag = forms.CharField(
        max_length=100,
        required=False,
        label="Tag",
        widget=forms.TextInput(attrs={"placeholder": "Birthday"}),
    )
    # Both are set by autofill.js. The picture was already shrunk in the browser.
    photo_data = forms.CharField(required=False, widget=forms.HiddenInput())
    remove_photo = forms.BooleanField(required=False, widget=forms.HiddenInput())
    giver_note = forms.CharField(
        required=False,
        label="Private note",
        help_text="Only you will see this.",
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "size, color, where to hide it"}),
    )

    def __init__(self, *args, show_giver_note: bool = False, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.show_giver_note = show_giver_note
        if not show_giver_note:
            self.fields.pop("giver_note")

    def clean_name(self) -> str:
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Name is required")
        return name

    def clean_url(self) -> str:
        return clean_link(self.cleaned_data.get("url") or "")

    def clean_photo_data(self) -> bytes | None:
        """The picture, or nothing. A bad picture never stops a gift being saved."""

        return read_photo(self.cleaned_data.get("photo_data") or "")

    def _optional(self, key: str) -> str | None:
        value = (self.cleaned_data.get(key) or "").strip()
        return value or None

    def item_kwargs(self) -> dict:
        kwargs = {
            "name": self.cleaned_data["name"],
            "url": self._optional("url"),
            "price_text": self._optional("price_text"),
            "tag": self._optional("tag"),
            "photo": self.cleaned_data["photo_data"],
        }
        if self.show_giver_note:
            kwargs["giver_note"] = self._optional("giver_note")
        return kwargs


class ImportantDateForm(forms.Form):
    """Label plus month/day. Year blank means the date repeats every year."""

    label = forms.CharField(
        max_length=100,
        label="Label",
        error_messages={"required": "Label is required"},
        widget=forms.TextInput(
            attrs={"autocomplete": "off", "placeholder": "Birthday"}
        ),
    )
    month = forms.TypedChoiceField(
        choices=_MONTH_CHOICES,
        coerce=int,
        label="Month",
        error_messages={
            "required": "Month must be 1–12",
            "invalid_choice": "Month must be 1–12",
        },
        widget=forms.Select(),
    )
    day = forms.IntegerField(
        min_value=1,
        max_value=31,
        label="Day",
        error_messages={
            "required": "Day must be 1–31",
            "invalid": "Day must be 1–31",
            "min_value": "Day must be 1–31",
            "max_value": "Day must be 1–31",
        },
        widget=forms.NumberInput(attrs={"min": 1, "max": 31, "inputmode": "numeric"}),
    )
    year = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=9999,
        label="Year",
        error_messages={
            "invalid": "Year is not valid",
            "min_value": "Year is not valid",
            "max_value": "Year is not valid",
        },
        widget=forms.NumberInput(
            attrs={
                "min": 1,
                "max": 9999,
                "inputmode": "numeric",
                "placeholder": "optional",
            }
        ),
    )

    def __init__(self, *args, field_prefix: str = "date", **kwargs) -> None:
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs["id"] = f"{field_prefix}-{name}"

    def clean_label(self) -> str:
        label = self.cleaned_data["label"].strip()
        if not label:
            raise forms.ValidationError("Label is required")
        return label

    def date_kwargs(self) -> dict:
        year = self.cleaned_data.get("year")
        return {
            "label": self.cleaned_data["label"],
            "month": self.cleaned_data["month"],
            "day": self.cleaned_data["day"],
            "year": year,
        }
