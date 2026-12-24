"""Toast notification positioning and theme tint preservation."""

import re
from pathlib import Path

from django.test import SimpleTestCase

_CSS = Path(__file__).resolve().parents[1] / "static" / "gifts" / "app.css"


def _rules_matching(css: str, selector_fragment: str) -> list[tuple[str, str]]:
    """Return ``(selector, body)`` pairs for top-level rules containing a selector."""

    cleaned = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    matches = []
    for match in re.finditer(r"([^{}@]+)\{([^{}]+)\}", cleaned):
        selector = " ".join(match.group(1).split())
        if selector_fragment in selector:
            matches.append((selector, match.group(2)))
    return matches


class ToastCssTests(SimpleTestCase):
    def test_toasts_sit_just_below_topbar(self) -> None:
        css = _CSS.read_text()
        self.assertIn("top: calc(4.75rem + env(safe-area-inset-top));", css)
        self.assertIn(
            'html[data-theme="postmark"] .messages {\n'
            "  top: calc(5.25rem + env(safe-area-inset-top));\n}",
            css,
        )
        self.assertNotIn("top: calc(7.4rem + env(safe-area-inset-top));", css)

    def test_theme_rules_do_not_override_toast_status_backgrounds(self) -> None:
        css = _CSS.read_text()
        for theme in ("tactile", "retro", "postmark", "forge"):
            rules = _rules_matching(css, f'html[data-theme="{theme}"] .messages li')
            with self.subTest(theme=theme):
                self.assertTrue(rules, f"expected themed frame rule for {theme} toasts")
                for _selector, body in rules:
                    self.assertNotIn("background", body)
