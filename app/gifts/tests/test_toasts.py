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
        # Themes frame toasts through --toast-border; no theme rule targets
        # toasts, so none can override their status backgrounds.
        self.assertEqual(_rules_matching(css, "] .messages li"), [])
        base = _rules_matching(css, ".messages li")
        frame = [
            body
            for selector, body in base
            if selector == ".messages li" and "border" in body
        ]
        self.assertEqual(len(frame), 1)
        self.assertIn("border: var(--toast-border);", frame[0])
        for theme in ("keepsake", "swallowtail", "retro", "postmark", "forge", "christmas"):
            blocks = [
                body
                for selector, body in _rules_matching(
                    css, f'html[data-theme="{theme}"]'
                )
                if selector.endswith(f'html[data-theme="{theme}"]')
            ]
            with self.subTest(theme=theme):
                self.assertTrue(
                    any("--toast-border: var(--card-border);" in b for b in blocks)
                )
        for selector, body in base:
            if (
                "error" in selector
                or "warning" in selector
                or selector == ".messages li"
            ):
                continue
            with self.subTest(selector=selector):
                self.assertNotIn("background", body)
