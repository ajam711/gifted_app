from django import template
from django.urls import reverse

from domain.views import received_from_label as _received_from_label
from gifts.app_icons import DEFAULT_ICON, ICON_SETS, icon_key, page_icons
from gifts.models import Person
from gifts.store import DjangoStore

register = template.Library()


def _section_for(path: str) -> str:
    if path.startswith("/my-list"):
        return "mine"
    if path.startswith(("/their-list", "/lists/")):
        return "theirs"
    if path in {"/", ""}:
        return "home"
    if path.startswith("/settings"):
        return "settings"
    return ""


@register.simple_tag(takes_context=True)
def app_icons(context):
    """Tab and home screen icons for the page head.

    Signed-in pages also carry every theme's icons, so app.js can swap them
    when the theme changes. Logged-out pages always use the default theme.
    """

    request = context.get("request")
    if request is None or not getattr(request.user, "is_authenticated", False):
        return {"current": page_icons(DEFAULT_ICON)}
    return {
        "current": page_icons(icon_key(request)),
        "by_theme": {key: page_icons(key) for key in ICON_SETS},
    }


@register.simple_tag(takes_context=True)
def shell_nav(context):
    """Bottom-nav and sidebar targets. Partner lookup goes through Connection."""

    request = context.get("request")
    empty = {
        "authenticated": False,
        "their_list_url": reverse("home"),
        "section": "",
    }
    if request is None or not getattr(request.user, "is_authenticated", False):
        return empty
    try:
        person = request.user.person
    except Person.DoesNotExist:
        return empty
    store = DjangoStore()
    partners = store.partner_ids(person.id)
    if len(partners) == 1:
        their_url = reverse("their_list")
    elif len(partners) > 1:
        app_partners = list(
            Person.objects.filter(
                pk__in=partners, user__isnull=False
            ).values_list("id", flat=True)
        )
        if len(app_partners) == 1:
            their_url = reverse("shop_list", args=[app_partners[0]])
        else:
            their_url = reverse("home")
    else:
        their_url = reverse("home")
    return {
        "authenticated": True,
        "their_list_url": their_url,
        "section": _section_for(request.path),
        "person": person,
    }


@register.filter
def person_name(names, person_id):
    """Display name for an id, from a ``{id: name}`` dict passed by the view."""

    if not names or not person_id:
        return ""
    return names.get(person_id, "")


@register.filter
def received_from_label(item, names):
    """Recorded giver, with the linked person's current name beside it.

    Unlinked text is shown as stored. A missing names dict does not
    guess a person from the text.
    """

    recorded = getattr(item, "received_from", None)
    person_id = getattr(item, "received_from_person_id", None)
    current = None
    if isinstance(names, dict) and person_id:
        current = names.get(person_id) or None
    return _received_from_label(recorded, current)
