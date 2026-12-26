"""Gift-app domain layer: rules first, Django later.

Read in this order:

1. ``models.py`` — the four tables and what is *not* a table
2. ``views.py`` — owner vs shopper projections, and derived states
3. ``errors.py`` — refusals that must not leak claim/given data to the owner
4. ``store.py`` — mutations that enforce the rules
5. ``tests/`` — each file names the invariant it is guarding

Import from this package (``from domain import InMemoryStore``) rather than
reaching into submodules from application code later.
"""

from domain.errors import (
    Conflict,
    ConflictReason,
    DomainError,
    Forbidden,
    Invalid,
    NotFound,
)
from domain.models import Connection, ImportantDate, Item, Person, Reaction
from domain.store import (
    InMemoryStore,
    can_rename_person,
    can_shop_pair,
    prepare_claim,
    prepare_edit,
    prepare_give,
    prepare_important_date,
    prepare_new_item,
    prepare_reaction,
    prepare_receive,
    prepare_unclaim,
    prepare_unreceive,
    release_open_claim,
)
from domain.views import (
    HomeBadges,
    OwnerItemView,
    ShopperItemView,
    UpcomingDate,
    claimed,
    disliked,
    gift_recorded_from,
    given,
    liked_open,
    needs_reaction,
    received,
    received_from_label,
    recorded_name_is_unique,
    soonest_upcoming,
    to_owner_view,
    to_shopper_view,
)

# Names that `from domain import *` will export. Also a map of the public API.
__all__ = [
    "Conflict",
    "ConflictReason",
    "Connection",
    "DomainError",
    "Forbidden",
    "HomeBadges",
    "ImportantDate",
    "InMemoryStore",
    "Invalid",
    "Item",
    "NotFound",
    "OwnerItemView",
    "Person",
    "Reaction",
    "ShopperItemView",
    "UpcomingDate",
    "can_rename_person",
    "can_shop_pair",
    "claimed",
    "disliked",
    "gift_recorded_from",
    "given",
    "liked_open",
    "needs_reaction",
    "prepare_claim",
    "prepare_edit",
    "prepare_give",
    "prepare_important_date",
    "prepare_new_item",
    "prepare_reaction",
    "prepare_receive",
    "prepare_unclaim",
    "prepare_unreceive",
    "received",
    "received_from_label",
    "recorded_name_is_unique",
    "release_open_claim",
    "soonest_upcoming",
    "to_owner_view",
    "to_shopper_view",
]
