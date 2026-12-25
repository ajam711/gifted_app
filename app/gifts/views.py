import json
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.staticfiles.finders import find
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from domain import (
    Conflict,
    ConflictReason,
    Forbidden,
    Invalid,
    NotFound,
    OwnerItemView,
    ShopperItemView,
    gift_recorded_from,
    recorded_name_is_unique,
)
from gifts import google
from gifts.account_views import connections_context
from gifts.app_icons import icon_key, manifest_icons
from gifts.auth import person_required
from gifts.forms import AddItemForm, ImportantDateForm, KeepPersonForm, clean_link
from gifts.link_lookup import LookupFailed, fetch_photo, look_up
from gifts.models import ImportantDate, Item, Person
from gifts.store import DjangoStore

_MONTH_ABBR = (
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def _names(person_ids) -> dict[int, str]:
    ids = {pk for pk in person_ids if pk}
    if not ids:
        return {}
    return dict(Person.objects.filter(pk__in=ids).values_list("id", "name"))


def _shop_location(
    store: DjangoStore, actor_id: int, owner_id: int, item_id: int | None = None
) -> str:
    """URL of a shoppable list. One connection keeps the old ``/their-list/`` path."""

    if store.partner_ids(actor_id) == [owner_id]:
        base = reverse("their_list")
    else:
        base = reverse("shop_list", args=[owner_id])
    if item_id is None:
        return base
    return f"{base}?item={item_id}"


def _resolve_shop_owner(
    store: DjangoStore, actor_id: int, owner_id: int | None
) -> int:
    """The list this screen was opened for. Missing or not shoppable is 404."""

    if owner_id is None:
        try:
            return store.partner_id(actor_id)
        except NotFound:
            raise Http404("Not found") from None
    try:
        allowed = store.can_shop(actor_id, owner_id)
    except NotFound:
        raise Http404("Not found") from None
    if not allowed:
        raise Http404("Not found")
    return owner_id


def _home_context(request, keep_form: KeepPersonForm) -> dict:
    store = DjangoStore()
    today = timezone.localdate()
    person = request.person
    # Badges come from the domain payload: a needs-reaction count and the
    # soonest date among people reached through Connection. Neither value
    # is derived from claim columns. Each door shows that person's date.
    doors = []
    for other_id in store.partner_ids(person.id):
        doors.append(
            {
                "person": Person.objects.get(pk=other_id),
                "upcoming": store.next_important_date(other_id, today),
                "url": _shop_location(store, person.id, other_id),
            }
        )
    return {
        "person": person,
        "badges": store.home_badges(person.id, today),
        "shop_doors": doors,
        "keep_form": keep_form,
        # Someone new has nobody to share with yet, so Home offers an invite.
        "offer_invite": google.enabled()
        and not any(door["person"].user_id for door in doors),
    }


def home(request):
    """Signed-in visitors see the app Home. Everyone else gets the public page."""

    if request.user.is_authenticated:
        return _signed_in_home(request)
    return render(
        request,
        "gifts/landing.html",
        {"can_join": google.enabled() and settings.SIGNUPS_OPEN},
    )


@person_required
def _signed_in_home(request):
    return render(
        request, "gifts/home.html", _home_context(request, KeepPersonForm())
    )


@person_required
def settings_page(request):
    """Signed-in settings: appearance, connections, sign-in and self-rename."""

    store = DjangoStore()
    return render(
        request,
        "gifts/settings.html",
        {
            "person": request.person,
            "can_rename_self": store.can_rename(request.person.id, request.person.id),
            **connections_context(request),
        },
    )


@person_required
@require_POST
def keep_person(request):
    """Start a private list for someone who will not sign in."""

    form = KeepPersonForm(request.POST)
    if not form.is_valid():
        return render(request, "gifts/home.html", _home_context(request, form))
    person = DjangoStore().keep_person(
        request.person.id,
        form.cleaned_data["name"],
        form.cleaned_data["email"],
    )
    messages.success(request, f"Keeping a list for {person.name}.")
    return redirect("shop_list", owner_id=person.id)


def _grouped_owner_items(
    items: list[OwnerItemView],
) -> tuple[
    list[OwnerItemView], list[OwnerItemView], list[OwnerItemView], list[OwnerItemView]
]:
    """Pending, liked, disliked, received — derived from the row, not a status column.

    Received comes first: once the owner has it, it leaves the other groups.
    """

    pending: list[OwnerItemView] = []
    liked: list[OwnerItemView] = []
    disliked: list[OwnerItemView] = []
    received: list[OwnerItemView] = []
    for item in items:
        if item.received_at is not None:
            received.append(item)
        elif item.reaction is None:
            pending.append(item)
        elif item.reaction == "liked":
            liked.append(item)
        else:
            disliked.append(item)
    received.sort(key=lambda item: item.received_at, reverse=True)
    return pending, liked, disliked, received


def _date_when(record) -> str:
    when = f"{record.day} {_MONTH_ABBR[record.month]}"
    if record.year is None:
        return f"{when} · every year"
    return f"{when} {record.year}"


def _date_rows(
    records,
    *,
    edit_date_id: int | None = None,
    edit_form: ImportantDateForm | None = None,
) -> list[dict]:
    rows = []
    for record in records:
        if edit_date_id == record.id and edit_form is not None:
            form = edit_form
        else:
            form = ImportantDateForm(
                field_prefix=f"edit-date-{record.id}",
                initial={
                    "label": record.label,
                    "month": record.month,
                    "day": record.day,
                    "year": record.year,
                },
            )
        rows.append({"date": record, "when": _date_when(record), "edit_form": form})
    return rows


def _dates_redirect(store: DjangoStore, actor_id: int, person_id: int):
    if person_id == actor_id:
        return redirect("my_list")
    return redirect(_shop_location(store, actor_id, person_id))


def _require_date_manager(store: DjangoStore, actor_id: int, person_id: int) -> None:
    try:
        allowed = store.can_manage_dates(actor_id, person_id)
    except NotFound:
        raise Http404("Not found") from None
    if not allowed:
        raise Forbidden()


def _my_list_context(
    request,
    store: DjangoStore,
    *,
    date_form: ImportantDateForm | None = None,
    edit_date_id: int | None = None,
    edit_form: ImportantDateForm | None = None,
) -> dict:
    items = store.owner_items(request.person.id)
    pending, liked, disliked, received = _grouped_owner_items(items)
    dates = store.important_dates(request.person.id, request.person.id)
    return {
        "person": request.person,
        "pending": pending,
        "liked": liked,
        "disliked": disliked,
        "received": received,
        "giver_names": _names(item.received_from_id for item in received),
        "person_names": _names(
            item.received_from_person_id for item in received
        ),
        "date_person_id": request.person.id,
        "important_dates": _date_rows(
            dates, edit_date_id=edit_date_id, edit_form=edit_form
        ),
        "date_form": date_form
        or ImportantDateForm(field_prefix="my-date"),
        "edit_date_id": edit_date_id,
        "edit_form": edit_form,
    }


@person_required
def my_list(request):
    return render(
        request, "gifts/my_list.html", _my_list_context(request, DjangoStore())
    )


@person_required
@require_POST
def react_item(request, item_id: int):
    """Owner likes or dislikes. Target is My list, not a shopper action."""

    reaction = (request.POST.get("reaction") or "").strip()
    store = DjangoStore()
    try:
        saved = store.react(request.person.id, item_id, reaction)
    except Invalid:
        messages.error(request, "Could not save that.")
        return redirect("my_list")
    except Forbidden:
        return HttpResponseForbidden("Not allowed")
    except NotFound:
        raise Http404("Not found") from None
    messages.success(request, f"Saved {saved.name}.")
    return redirect("my_list")


def _owner_action(request, action, done: str):
    """Receive / unreceive on My list. Same refusal shape as ``react_item``."""

    try:
        saved = action(DjangoStore())
    except Invalid:
        messages.error(request, "Could not save that.")
        return redirect("my_list")
    except Forbidden:
        return HttpResponseForbidden("Not allowed")
    except NotFound:
        raise Http404("Not found") from None
    messages.success(request, done.format(name=saved.name))
    return redirect("my_list")


@person_required
@require_POST
def receive_item(request, item_id: int):
    """Owner got it from someone else. The giver's name is optional."""

    received_from = request.POST.get("received_from") or None
    return _owner_action(
        request,
        lambda store: store.receive(request.person.id, item_id, received_from),
        "Moved {name} to Received.",
    )


@person_required
@require_POST
def unreceive_item(request, item_id: int):
    return _owner_action(
        request,
        lambda store: store.unreceive(request.person.id, item_id),
        "Moved {name} back to your list.",
    )


def _grouped_shopper_items(
    items: list[ShopperItemView], shopper_id: int
) -> dict[str, list[ShopperItemView]]:
    """Their list groups, derived from the row like ``domain.views`` predicates.

    Disliked items get their own group with no actions, so a suggestion
    the owner turned down does not just vanish from the shopper's view.
    """

    groups: dict[str, list[ShopperItemView]] = {
        "open": [],
        "yours": [],
        "others": [],
        "waiting": [],
        "given": [],
        "disliked": [],
        "elsewhere": [],
    }
    for item in items:
        if item.given_at is not None:
            groups["given"].append(item)
        elif item.received_at is not None:
            groups["elsewhere"].append(item)
        elif item.claimed_by_id == shopper_id:
            groups["yours"].append(item)
        elif item.claimed_by_id is not None:
            groups["others"].append(item)
        elif item.reaction == "liked" and item.claimed_by_id is None:
            groups["open"].append(item)
        elif item.reaction is None:
            groups["waiting"].append(item)
        elif item.reaction == "disliked":
            groups["disliked"].append(item)
    return groups


def _their_list_context(
    request,
    store: DjangoStore,
    owner_id: int,
    *,
    date_form: ImportantDateForm | None = None,
    edit_date_id: int | None = None,
    edit_form: ImportantDateForm | None = None,
) -> dict:
    partner = Person.objects.get(pk=owner_id)
    groups = _grouped_shopper_items(
        store.shopper_items(request.person.id, owner_id), request.person.id
    )
    kept_names = list(
        Person.objects.filter(
            id__in=store.partner_ids(request.person.id), user__isnull=True
        ).values_list("name", flat=True)
    )
    from_them = _gifts_from(store, request.person.id, partner, kept_names)
    # ``?item=<id>`` after a claim / unclaim / give: briefly highlight that card.
    highlight = request.GET.get("item", "")
    highlight_id = int(highlight) if highlight.isdigit() else None
    dates = store.important_dates(request.person.id, owner_id)
    return {
        "person": request.person,
        "partner": partner,
        "has_items": any(groups.values()),
        "highlight": highlight_id,
        "disliked_open": any(
            item.claim_released_at is not None or item.id == highlight_id
            for item in groups["disliked"]
        ),
        "elsewhere_open": any(
            item.claim_released_at is not None or item.id == highlight_id
            for item in groups["elsewhere"]
        ),
        "given_open": any(item.id == highlight_id for item in groups["given"]),
        "names": _names(
            item.claimed_by_id for group in groups.values() for item in group
        ),
        "from_them": from_them,
        "can_rename": store.can_rename(request.person.id, owner_id),
        "person_names": _names(
            item.received_from_person_id
            for item in (
                *from_them,
                *(item for group in groups.values() for item in group),
            )
        ),
        "add_url": reverse("add_shop_item", args=[owner_id]),
        "upcoming": store.next_important_date(owner_id, timezone.localdate()),
        "date_person_id": owner_id,
        "important_dates": _date_rows(
            dates, edit_date_id=edit_date_id, edit_form=edit_form
        ),
        "date_form": date_form
        or ImportantDateForm(field_prefix=f"their-date-{owner_id}"),
        "edit_date_id": edit_date_id,
        "edit_form": edit_form,
        **groups,
    }


@person_required
def their_list(request, owner_id: int | None = None):
    store = DjangoStore()
    owner_id = _resolve_shop_owner(store, request.person.id, owner_id)
    return render(
        request,
        "gifts/their_list.html",
        _their_list_context(request, store, owner_id),
    )


def _gifts_from(
    store: DjangoStore,
    actor_id: int,
    partner: Person,
    kept_names: list[str],
) -> list[OwnerItemView]:
    """Gifts the keeper got from this person.

    Linked gifts follow the person. Unlinked text matches only when it
    equals the current name and that name is not shared.
    """

    if partner.user_id is not None:
        return []
    unique = recorded_name_is_unique(kept_names, partner.name)
    gifts = [
        item
        for item in store.owner_items(actor_id)
        if gift_recorded_from(item, partner.id, partner.name, name_is_unique=unique)
    ]
    gifts.sort(key=lambda item: item.received_at, reverse=True)
    return gifts


# Shopper-only refusal messages. Only the partner can reach these (the
# domain checks the actor before the item's state), so they may talk
# about claims. ``{name}`` is the item, ``{partner}`` the list owner.
_CONFLICT_MESSAGES: dict[ConflictReason, str] = {
    "yours": "You already claimed {name}. It's under Yours.",
    "claimed": "{name} is already claimed.",
    "not_claimed": "You haven't claimed {name}.",
    "not_liked": "{partner} hasn't liked {name} yet.",
    "disliked": "{partner} no longer wants {name}. It's under Not for {partner}.",
    "given": "{name} was already marked given.",
    "received": "{partner} already got {name} from someone else.",
}


def _shopper_action(request, item_id: int, action: str, done: str):
    """Claim / unclaim / give. Shopper-only, so every result goes to Their list.

    ``done`` is the success message template, with ``{name}`` and
    ``{partner}``. A
    ``Conflict`` says why, and the item it was about is highlighted.
    ``Forbidden`` is only reachable by the owner typing a URL by hand;
    it gets one generic message whatever the item's state.
    """

    store = DjangoStore()
    try:
        saved = getattr(store, action)(request.person.id, item_id)
    except Conflict as refusal:
        try:
            item = store.shopper_item(request.person.id, item_id)
        except NotFound:
            raise Http404("Not found") from None
        owner = Item.objects.select_related("owner").get(pk=item_id).owner
        messages.warning(
            request,
            _CONFLICT_MESSAGES[refusal.reason].format(
                name=item.name, partner=owner.name
            ),
        )
        return redirect(_shop_location(store, request.person.id, owner.id, item_id))
    except (Forbidden, Invalid):
        messages.error(request, "Could not save that.")
        if len(store.partner_ids(request.person.id)) == 1:
            return redirect("their_list")
        return redirect("home")
    except NotFound:
        raise Http404("Not found") from None
    owner = Item.objects.select_related("owner").get(pk=saved.id).owner
    if action == "give" and owner.user_id is None:
        done = "Recorded {name} as given to {partner}."
    messages.success(request, done.format(name=saved.name, partner=owner.name))
    return redirect(_shop_location(store, request.person.id, owner.id, item_id))


@person_required
@require_POST
def claim_item(request, item_id: int):
    return _shopper_action(request, item_id, "claim", "Claimed {name}.")


@person_required
@require_POST
def unclaim_item(request, item_id: int):
    return _shopper_action(request, item_id, "unclaim", "Released {name}.")


@person_required
@require_POST
def give_item(request, item_id: int):
    return _shopper_action(
        request,
        item_id,
        "give",
        "Gave {name} to {partner}. It's in {partner}'s Received list now.",
    )


@person_required
@require_POST
def delete_item(request, item_id: int):
    """Keeper removes an item from a no-login person's list.

    A login owner can also delete their own unclaimed item. Missing,
    not allowed, and claimed-on-a-login-list all look the same.
    """

    store = DjangoStore()
    row = (
        Item.objects.filter(pk=item_id).only("id", "name", "owner_id").first()
    )
    if row is None:
        messages.error(request, "Could not delete that.")
        return redirect("home")
    owner_id = row.owner_id
    name = row.name
    try:
        store.delete(request.person.id, item_id)
    except Invalid:
        messages.error(request, "Could not delete that.")
        return redirect("home")
    messages.success(request, f"Deleted {name}.")
    if owner_id == request.person.id:
        return redirect("my_list")
    return redirect(_shop_location(store, request.person.id, owner_id))


@person_required
def add_item(request, list_key: str, owner_id: int | None = None):
    """List identity is the URL this screen was opened from, not a picker."""

    store = DjangoStore()
    person = request.person
    if list_key == "mine":
        owner_id = person.id
        heading = "Add to your list"
        show_giver_note = False
        success_url = reverse("my_list")
        cancel_url = reverse("my_list")
    else:
        owner_id = _resolve_shop_owner(store, person.id, owner_id)
        partner = Person.objects.get(pk=owner_id)
        heading = f"Add to {partner.name}'s list"
        show_giver_note = True
        success_url = _shop_location(store, person.id, owner_id)
        cancel_url = success_url

    form = AddItemForm(request.POST or None, show_giver_note=show_giver_note)
    if request.method == "POST" and form.is_valid():
        try:
            saved = store.add_item(person.id, owner_id, **form.item_kwargs())
        except Invalid as error:
            form.add_error("name", str(error))
        except Forbidden:
            return HttpResponseForbidden("Not allowed")
        except NotFound:
            raise Http404("Not found") from None
        else:
            messages.success(request, f"Saved {saved.name}.")
            return redirect(success_url)

    return render(
        request,
        "gifts/add_item.html",
        {
            "form": form,
            "heading": heading,
            "cancel_url": cancel_url,
            "show_giver_note": show_giver_note,
            "photo_url": "",
        },
    )


@person_required
def edit_item(request, item_id: int, list_key: str):
    """Edit an item this person added. List identity is the URL, as with add.

    The owner form has no private note and no claim fields. Someone else
    is denied, and that denial does not depend on whether the item is claimed.
    A shopped list — a partner, or someone who isn't on the app — comes
    back to the list this screen was opened from.
    """

    store = DjangoStore()
    person = request.person
    if list_key == "mine":
        try:
            current = store.owner_item(person.id, item_id)
        except NotFound:
            raise Http404("Not found") from None
        show_giver_note = False
        heading = "Edit on your list"
        back_url = reverse("my_list")
    else:
        try:
            current = store.shopper_item(person.id, item_id)
        except NotFound:
            raise Http404("Not found") from None
        owner = Item.objects.select_related("owner").get(pk=item_id).owner
        show_giver_note = True
        heading = f"Edit on {owner.name}'s list"
        back_url = _shop_location(store, person.id, owner.id)

    if current.added_by_id != person.id:
        return HttpResponseForbidden("Not allowed")

    initial = {
        "name": current.name,
        "url": current.url or "",
        "price_text": current.price_text or "",
        "tag": current.tag or "",
    }
    if show_giver_note:
        initial["giver_note"] = current.giver_note or ""

    form = AddItemForm(
        request.POST or None,
        show_giver_note=show_giver_note,
        initial=initial,
    )
    if request.method == "POST" and form.is_valid():
        try:
            saved = store.edit_item(
                person.id,
                item_id,
                update_giver_note=show_giver_note,
                remove_photo=form.cleaned_data["remove_photo"],
                **form.item_kwargs(),
            )
        except Invalid as error:
            form.add_error("name", str(error))
        except Forbidden:
            return HttpResponseForbidden("Not allowed")
        except NotFound:
            raise Http404("Not found") from None
        else:
            messages.success(request, f"Saved {saved.name}.")
            return redirect(back_url)

    return render(
        request,
        "gifts/add_item.html",
        {
            "form": form,
            "heading": heading,
            "cancel_url": back_url,
            "show_giver_note": show_giver_note,
            "photo_url": _photo_url(current),
        },
    )


def _photo_url(item: OwnerItemView | ShopperItemView) -> str:
    if not item.photo_key:
        return ""
    return reverse("item_photo", args=[item.id, item.photo_key])


@person_required
@require_GET
def item_photo(request, item_id: int, key: str):
    """An item's picture. Anyone who can't see the list gets a 404."""

    try:
        data = DjangoStore().item_photo(request.person.id, item_id, key)
    except NotFound:
        raise Http404("Not found") from None
    response = HttpResponse(data, content_type="image/jpeg")
    # The address changes with the picture, so a browser can keep it.
    response["Cache-Control"] = "private, max-age=604800, immutable"
    response["Content-Security-Policy"] = "default-src 'none'"
    return response


_LOOKUPS_A_MINUTE = 20
_PHOTO_SALT = "gifts.look_up_photo"
_PHOTO_SECONDS = 600


def _too_many_lookups(person_id: int) -> bool:
    """Counted per server process, which is enough to stop a runaway page."""

    key = f"link-lookups-{person_id}"
    cache.add(key, 0, timeout=60)
    try:
        return cache.incr(key) > _LOOKUPS_A_MINUTE
    except ValueError:
        return False


@person_required
@require_POST
def look_up_link(request):
    """What a shop's page says about a gift, for the form to fill in.

    It isn't told which list or item the form is for, and saves nothing. A
    lookup that finds nothing is an ordinary answer, never an error.
    """

    try:
        link = clean_link(request.POST.get("url") or "")
    except ValidationError:
        link = ""
    if not link:
        return JsonResponse({"problem": "link"})
    if _too_many_lookups(request.person.id):
        return JsonResponse({"problem": "busy"})
    try:
        found = look_up(link)
    except LookupFailed as failure:
        return JsonResponse({"problem": failure.reason})
    return JsonResponse(
        {
            "name": found.name,
            "price": found.price,
            "other_currency": found.other_currency,
            # Signed, so the next request can only ask for these pictures.
            "photo": signing.dumps(
                {"person": request.person.id, "images": found.images},
                salt=_PHOTO_SALT,
            )
            if found.images
            else "",
        }
    )


@person_required
@require_POST
def look_up_photo(request):
    """The picture ``look_up_link`` found, passed through for the browser to shrink."""

    try:
        found = signing.loads(
            request.POST.get("photo") or "", salt=_PHOTO_SALT, max_age=_PHOTO_SECONDS
        )
    except signing.BadSignature:
        raise Http404("Not found") from None
    if found["person"] != request.person.id:
        raise Http404("Not found")
    try:
        data, kind = fetch_photo(found["images"])
    except LookupFailed:
        return HttpResponse(status=204)
    response = HttpResponse(data, content_type=kind)
    response["Cache-Control"] = "no-store"
    response["Content-Security-Policy"] = "default-src 'none'"
    return response


@person_required
@require_POST
def record_gift_from(request, owner_id: int):
    """A gift the keeper got from someone who isn't on the app.

    It is an item on the keeper's own list, then the existing receive
    action with ``received_from`` set to that person's name.
    """

    store = DjangoStore()
    owner_id = _resolve_shop_owner(store, request.person.id, owner_id)
    person = Person.objects.get(pk=owner_id)
    if person.user_id is not None:
        raise Http404("Not found")
    back = _shop_location(store, request.person.id, owner_id)
    form = AddItemForm(request.POST, show_giver_note=False)
    if not form.is_valid():
        message = "Could not save that."
        if form.errors:
            message = next(iter(form.errors.values()))[0]
        messages.error(request, str(message))
        return redirect(back)
    try:
        with transaction.atomic():
            saved = store.add_item(
                request.person.id, request.person.id, **form.item_kwargs()
            )
            # Snapshot the name as written, and link this person so a
            # later rename can show both without guessing by text.
            store.receive(
                request.person.id, saved.id, person.name, person.id
            )
    except (Invalid, Forbidden):
        messages.error(request, "Could not save that.")
        return redirect(back)
    except NotFound:
        raise Http404("Not found") from None
    messages.success(request, f"Saved {saved.name} as a gift from {person.name}.")
    return redirect(back)


@person_required
@require_POST
def rename_person(request, person_id: int):
    """Rename someone the actor keeps a list for, or the actor themselves.

    A stranger cannot tell the person exists (404). Another shopper, who
    can open the list, is refused (403). Gift rows are not rewritten.
    """

    store = DjangoStore()
    actor_id = request.person.id
    try:
        target = Person.objects.get(pk=person_id)
    except Person.DoesNotExist:
        raise Http404("Not found") from None
    is_self = target.id == actor_id
    if not is_self and not store.can_shop(actor_id, target.id):
        raise Http404("Not found")
    try:
        saved = store.rename_person(actor_id, target.id, request.POST.get("name") or "")
    except Invalid as error:
        message = str(error)
        if message == "Invalid":
            message = "Could not save that."
        messages.error(request, message)
        return _rename_redirect(store, actor_id, target)
    except Forbidden:
        return HttpResponseForbidden("Not allowed")
    except NotFound:
        raise Http404("Not found") from None
    messages.success(request, f"Renamed to {saved.name}.")
    return _rename_redirect(store, actor_id, saved)


def _rename_redirect(store: DjangoStore, actor_id: int, person: Person):
    if person.id == actor_id:
        return redirect("settings")
    return redirect(_shop_location(store, actor_id, person.id))


def _render_dates_page(
    request,
    store: DjangoStore,
    person_id: int,
    *,
    date_form: ImportantDateForm | None = None,
    edit_date_id: int | None = None,
    edit_form: ImportantDateForm | None = None,
):
    if person_id == request.person.id:
        return render(
            request,
            "gifts/my_list.html",
            _my_list_context(
                request,
                store,
                date_form=date_form,
                edit_date_id=edit_date_id,
                edit_form=edit_form,
            ),
        )
    owner_id = _resolve_shop_owner(store, request.person.id, person_id)
    return render(
        request,
        "gifts/their_list.html",
        _their_list_context(
            request,
            store,
            owner_id,
            date_form=date_form,
            edit_date_id=edit_date_id,
            edit_form=edit_form,
        ),
    )


def _date_form_from_post(request, field_prefix: str) -> ImportantDateForm:
    return ImportantDateForm(request.POST, field_prefix=field_prefix)


def _apply_date_error(form: ImportantDateForm, error: Invalid) -> None:
    message = str(error)
    if message == "Invalid":
        message = "Could not save that."
    if "Label" in message:
        form.add_error("label", message)
    elif "Month" in message:
        form.add_error("month", message)
    elif "Day" in message:
        form.add_error("day", message)
    elif "Year" in message:
        form.add_error("year", message)
    elif "calendar" in message:
        form.add_error("day", message)
    else:
        form.add_error(None, message)


@person_required
@require_POST
def add_important_date(request, person_id: int):
    """Add a date for yourself or for someone you can shop."""

    store = DjangoStore()
    actor_id = request.person.id
    try:
        _require_date_manager(store, actor_id, person_id)
    except Forbidden:
        return HttpResponseForbidden("Not allowed")
    prefix = "my-date" if person_id == actor_id else f"their-date-{person_id}"
    form = _date_form_from_post(request, prefix)
    if form.is_valid():
        try:
            saved = store.add_important_date(
                actor_id, person_id, **form.date_kwargs()
            )
        except Invalid as error:
            _apply_date_error(form, error)
        except Forbidden:
            return HttpResponseForbidden("Not allowed")
        except NotFound:
            raise Http404("Not found") from None
        else:
            messages.success(request, f"Saved {saved.label}.")
            return _dates_redirect(store, actor_id, person_id)
    return _render_dates_page(request, store, person_id, date_form=form)


def _load_managed_date(store: DjangoStore, actor_id: int, date_id: int) -> ImportantDate:
    try:
        row = ImportantDate.objects.get(pk=date_id)
    except ImportantDate.DoesNotExist:
        raise Http404("Not found") from None
    _require_date_manager(store, actor_id, row.person_id)
    return row


@person_required
@require_POST
def edit_important_date(request, date_id: int):
    """Edit a date on your list or on a list you can shop."""

    store = DjangoStore()
    actor_id = request.person.id
    try:
        row = _load_managed_date(store, actor_id, date_id)
    except Forbidden:
        return HttpResponseForbidden("Not allowed")
    prefix = f"edit-date-{date_id}"
    form = _date_form_from_post(request, prefix)
    if form.is_valid():
        try:
            saved = store.edit_important_date(
                actor_id, date_id, **form.date_kwargs()
            )
        except Invalid as error:
            _apply_date_error(form, error)
        except Forbidden:
            return HttpResponseForbidden("Not allowed")
        except NotFound:
            raise Http404("Not found") from None
        else:
            messages.success(request, f"Saved {saved.label}.")
            return _dates_redirect(store, actor_id, saved.person_id)
    return _render_dates_page(
        request,
        store,
        row.person_id,
        edit_date_id=date_id,
        edit_form=form,
    )


@person_required
@require_POST
def delete_important_date(request, date_id: int):
    """Delete a date on your list or on a list you can shop."""

    store = DjangoStore()
    actor_id = request.person.id
    try:
        row = _load_managed_date(store, actor_id, date_id)
        label = row.label
        person_id = row.person_id
        store.delete_important_date(actor_id, date_id)
    except Forbidden:
        return HttpResponseForbidden("Not allowed")
    except NotFound:
        raise Http404("Not found") from None
    messages.success(request, f"Deleted {label}.")
    return _dates_redirect(store, actor_id, person_id)


def _static_bytes(relative: str) -> bytes:
    found = find(relative)
    if not found:
        raise Http404("Not found")
    return Path(found).read_bytes()


@require_GET
def web_manifest(request):
    """PWA manifest at the site root so install banners can find it.

    The icons follow the theme cookies, so a home screen icon saved from
    Android or desktop Chrome matches the theme in use.
    """

    manifest = json.loads(_static_bytes("gifts/manifest.webmanifest"))
    manifest["icons"] = manifest_icons(icon_key(request))
    response = HttpResponse(
        json.dumps(manifest), content_type="application/manifest+json"
    )
    response["Cache-Control"] = "no-cache"
    response["Vary"] = "Cookie"
    return response


@require_GET
def service_worker(request):
    """Root-scoped worker. HTML stays network-only; see gifts/static/gifts/sw.js."""

    response = HttpResponse(
        _static_bytes("gifts/sw.js"),
        content_type="application/javascript",
    )
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response
