from __future__ import annotations

import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "thewholebit" / "static"


class ThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (STATIC / "index.html").read_text(encoding="utf-8")
        cls.css = (STATIC / "style.css").read_text(encoding="utf-8")
        cls.js = (STATIC / "app.js").read_text(encoding="utf-8")

    def test_theme_is_applied_before_styles_load(self):
        bootstrap = self.html.index("twb-theme")
        stylesheet = self.html.index('href="/static/style.css"')
        self.assertLess(bootstrap, stylesheet)
        self.assertIn(
            '<meta name="color-scheme" content="dark light">', self.html
        )
        self.assertIn("document.documentElement.dataset.theme = theme;", self.html)
        self.assertIn("prefers-color-scheme: light", self.html)

    def test_theme_toggle_lives_in_the_rail_footer(self):
        self.assertIn('id="theme-toggle"', self.html)
        self.assertIn('class="rail-tab rail-theme"', self.html)
        self.assertIn('<div class="rail-footer">', self.html)
        self.assertIn('id="theme-glyph"', self.html)
        self.assertIn('id="theme-label"', self.html)
        self.assertIn("display: flex;\n  flex-direction: column;\n  margin-top: auto;\n  width: 100%;", self.css)
        self.assertIn(".rail-theme { width: 100%; }", self.css)

    def test_theme_logic_persists_and_reflects_the_current_mode(self):
        self.assertIn("const THEME_KEY = 'twb-theme';", self.js)
        self.assertIn("function applyTheme(theme)", self.js)
        self.assertIn("function initTheme()", self.js)
        self.assertIn("function toggleTheme()", self.js)
        self.assertIn("localStorage.setItem(THEME_KEY, next);", self.js)
        self.assertIn("$('theme-toggle').addEventListener('click', toggleTheme);", self.js)
        self.assertIn("initTheme();", self.js)
        self.assertIn("Switch to ${target} mode", self.js)

    def test_light_and_dark_palettes_are_defined(self):
        self.assertIn(':root[data-theme="light"] {', self.css)
        dark = self.css.split(':root[data-theme="light"]')[0]
        light = self.css.split(':root[data-theme="light"]')[1]

        for value in ("331b3f", "adefd1"):
            self.assertIn(value, dark.lower())
        for value in ("fefefe", "8aaae5"):
            self.assertIn(value, light.lower())
        self.assertIn("--bg: #331b3f;", dark.lower())
        self.assertIn("--accent: #adefd1;", dark.lower())
        self.assertIn("--on-accent: #1f1029;", dark.lower())
        self.assertIn("173, 239, 209", dark.lower())
        self.assertIn("--bg: #fefefe;", light.lower())
        self.assertIn("--accent: #8aaae5;", light.lower())
        self.assertIn("--accent-ink: #4a6daf;", light.lower())
        self.assertIn("--on-accent: #15171b;", light.lower())
        self.assertIn("138, 170, 229", light.lower())

    def test_theme_tokens_do_not_reference_themselves(self):
        self.assertIsNone(
            re.search(r"(--[a-z0-9-]+)\s*:\s*var\(\1\s*\)", self.css),
            "a custom property cannot be defined in terms of itself",
        )

    def test_page_background_uses_theme_glows(self):
        self.assertIn(
            "background: var(--glow-1), var(--glow-2), var(--bg);", self.css
        )


if __name__ == "__main__":
    unittest.main()
