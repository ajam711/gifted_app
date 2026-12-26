from django.urls import path

from gifts import account_views, views

urlpatterns = [
    path("manifest.webmanifest", views.web_manifest, name="web_manifest"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("", views.home, name="home"),
    path("lists/keep/", views.keep_person, name="keep_person"),
    path(
        "people/<int:person_id>/rename/",
        views.rename_person,
        name="rename_person",
    ),
    path(
        "people/<int:person_id>/dates/add/",
        views.add_important_date,
        name="add_important_date",
    ),
    path(
        "dates/<int:date_id>/edit/",
        views.edit_important_date,
        name="edit_important_date",
    ),
    path(
        "dates/<int:date_id>/delete/",
        views.delete_important_date,
        name="delete_important_date",
    ),
    path("lists/<int:owner_id>/", views.their_list, name="shop_list"),
    path(
        "lists/<int:owner_id>/add/",
        views.add_item,
        {"list_key": "theirs"},
        name="add_shop_item",
    ),
    path(
        "lists/<int:owner_id>/from-them/",
        views.record_gift_from,
        name="record_gift_from",
    ),
    path("my-list/", views.my_list, name="my_list"),
    path("my-list/add/", views.add_item, {"list_key": "mine"}, name="add_my_item"),
    path(
        "my-list/<int:item_id>/edit/",
        views.edit_item,
        {"list_key": "mine"},
        name="edit_my_item",
    ),
    path("my-list/<int:item_id>/react/", views.react_item, name="react_item"),
    path("my-list/<int:item_id>/receive/", views.receive_item, name="receive_item"),
    path(
        "my-list/<int:item_id>/unreceive/",
        views.unreceive_item,
        name="unreceive_item",
    ),
    path("their-list/", views.their_list, name="their_list"),
    path(
        "their-list/add/",
        views.add_item,
        {"list_key": "theirs"},
        name="add_their_item",
    ),
    path(
        "their-list/<int:item_id>/edit/",
        views.edit_item,
        {"list_key": "theirs"},
        name="edit_their_item",
    ),
    path("their-list/<int:item_id>/claim/", views.claim_item, name="claim_item"),
    path(
        "their-list/<int:item_id>/unclaim/", views.unclaim_item, name="unclaim_item"
    ),
    path("their-list/<int:item_id>/give/", views.give_item, name="give_item"),
    path("their-list/<int:item_id>/delete/", views.delete_item, name="delete_item"),
    path("items/look-up/", views.look_up_link, name="look_up_link"),
    path("items/look-up/photo/", views.look_up_photo, name="look_up_photo"),
    path(
        "items/<int:item_id>/photo/<slug:key>.jpg",
        views.item_photo,
        name="item_photo",
    ),
    path("settings/", views.settings_page, name="settings"),
    path("settings/google/", account_views.google_connect, name="google_connect"),
    path("invites/new/", account_views.create_invite, name="create_invite"),
    path(
        "invites/<int:invite_id>/cancel/",
        account_views.cancel_invite,
        name="cancel_invite",
    ),
    path("invite/<str:token>/", account_views.invite_page, name="invite"),
    path(
        "invite/<str:token>/accept/", account_views.accept_invite, name="accept_invite"
    ),
    path(
        "people/<int:person_id>/disconnect/",
        account_views.disconnect_person,
        name="disconnect_person",
    ),
    path("privacy/", account_views.privacy, name="privacy"),
]
