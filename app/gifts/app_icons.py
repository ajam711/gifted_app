"""Which app icon goes with each theme.

Each set is a folder in static/gifts/icons/ holding the same files:

- mark.svg: drawn beside the Gifted title (app.css names it in --mark).
  Swallowtail's sets have none, because _brand_mark.html draws the Ribbon G
  in the color people pick.
- favicon.svg: the browser tab
- apple-touch-icon.png: the iPhone and iPad home screen
- icon-192.png and icon-512.png: the web manifest, for Android and desktop

The PNGs fill the whole square with no transparency, because the phone
rounds the corners itself.

The theme lives in the browser, so the server reads it from the cookies that
app.js writes beside localStorage. Swallowtail has one set per color, so its
keys here are "swallowtail-<color>".
"""

from django.templatetags.static import static

THEME_COOKIE = "gifted-theme"
COLOR_COOKIE = "gifted-color"
DEFAULT_THEME = "postmark"
DEFAULT_COLOR = "cream"  # Swallowtail's own default
DEFAULT_ICON = DEFAULT_THEME
ICON_SETS = {
    "swallowtail-cream": "ribbon-cream",
    "swallowtail-sky": "ribbon-sky",
    "swallowtail-teal": "ribbon-teal",
    "keepsake": "secret-note",
    "dark": "peek",
    "retro": "pixel-gift",
    "postmark": "airmail",
    "forge": "sealed",
    "christmas": "wreath",
}


def icon_key(request) -> str:
    """The key in ICON_SETS for the theme (and color) in the cookies."""

    theme = request.COOKIES.get(THEME_COOKIE, DEFAULT_THEME)
    if theme == "swallowtail":
        color = request.COOKIES.get(COLOR_COOKIE)
        theme = f"swallowtail-{color}"
        if theme not in ICON_SETS:
            theme = f"swallowtail-{DEFAULT_COLOR}"
    return theme if theme in ICON_SETS else DEFAULT_ICON


def page_icons(key: str) -> dict[str, str]:
    """The two icons a page links to in its head."""

    folder = f"gifts/icons/{ICON_SETS[key]}"
    return {
        "favicon": static(f"{folder}/favicon.svg"),
        "touch": static(f"{folder}/apple-touch-icon.png"),
    }


def manifest_icons(key: str) -> list[dict[str, str]]:
    folder = f"gifts/icons/{ICON_SETS[key]}"
    return [
        {
            "src": static(f"{folder}/icon-{size}.png"),
            "sizes": f"{size}x{size}",
            "type": "image/png",
            "purpose": purpose,
        }
        for size, purpose in ((192, "any"), (512, "any"), (512, "maskable"))
    ]
