from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "thewholebit" / "static"


class ZipItUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (STATIC / "index.html").read_text(encoding="utf-8")
        cls.css = (STATIC / "style.css").read_text(encoding="utf-8")
        cls.js = (STATIC / "app.js").read_text(encoding="utf-8")

    def test_zipit_is_a_top_level_rail_tab(self):
        self.assertIn('data-view="zip"', self.html)
        self.assertIn('id="tab-zip"', self.html)
        self.assertIn('id="view-zip"', self.html)
        self.assertIn('aria-label="ZipIt"', self.html)
        self.assertIn('<span class="rail-label">ZipIt</span>', self.html)
        self.assertIn(".rail-tab[data-view=\"zip\"] .rail-label", self.css)

    def test_create_and_open_workspaces_are_present(self):
        for marker in (
            'data-zip-pane="create"',
            'data-zip-pane="extract"',
            'id="zip-pane-create"',
            'id="zip-pane-extract"',
            'id="zip-drop"',
            'id="zip-file-input"',
            'id="zip-folder-input"',
            'id="zip-file-list"',
            'id="zip-create"',
            'id="zip-format"',
            'id="zip-level"',
            'id="zip-open-drop"',
            'id="zip-open-input"',
            'id="zip-archive-summary"',
            'id="zip-entry-list"',
            'id="zip-search"',
            'id="zip-extract-all"',
            'id="zip-preview-image"',
            'id="zip-preview-text"',
            'id="zip-preview-save"',
        ):
            self.assertIn(marker, self.html, marker)

    def test_zipit_supports_all_advertised_formats(self):
        for value, label in (
            ("zip", "ZIP"),
            ("tar", "TAR"),
            ("tar.gz", "TAR.GZ"),
            ("jar", "JAR"),
            ("war", "WAR"),
            ("7z", "7Z"),
        ):
            self.assertIn(f'<option value="{value}"', self.html)
            self.assertIn(f">{label}</option>", self.html)
        self.assertIn('accept=".zip,.tar,.tar.gz,.tgz,.gz,.jar,.war,.7z', self.html)
        self.assertIn("ZIP_EXTENSION_BY_FORMAT", self.js)
        self.assertIn("ZIP_ZIP_FORMATS", self.js)
        for marker in (
            "zipSync",
            "unzipSync",
            "gzipSync",
            "gunzipSync",
            "zipBuildTar",
            "zipParseTar",
            "zipEnsureSevenZip",
            "zipBuild7z",
            "zipRead7z",
            "7zz.umd.js",
            "0x37",
        ):
            self.assertIn(marker, self.js, marker)
        self.assertIn("is not a supported archive", self.js)

    def test_zipit_wasm_engine_is_allowed_by_csp(self):
        from thewholebit.web import CSP

        self.assertIn("'wasm-unsafe-eval'", CSP)

    def test_zipit_drop_and_empty_copy_stays_concise(self):
        self.assertIn("Everything stays on this device", self.html)
        self.assertIn("Open an archive to browse and extract its contents.", self.html)
        self.assertIn("Open an archive to browse and extract its contents.", self.js)
        self.assertNotIn("ZIP, TAR, TAR.GZ, TGZ, GZ, JAR, WAR or 7Z", self.html)
        self.assertNotIn("ZIP, TAR, TAR.GZ, JAR, WAR and 7Z", self.html)

    def test_zipit_is_wired_into_view_switching(self):
        self.assertIn("['home', 'mail', 'qr', 'zip', 'vault']", self.js)
        self.assertIn("$('view-zip').hidden = next !== 'zip';", self.js)
        self.assertIn("next === 'zip' ? 'ZipIt'", self.js)
        self.assertIn("'ZipIt · The Whole Bit'", self.js)
        self.assertIn("'/static/icons/zip.png'", self.js)
        self.assertIn("for (const button of document.querySelectorAll('[data-zip-pane]'))", self.js)
        self.assertIn("$('zip-create').addEventListener('click', zipCreateArchive);", self.js)
        self.assertIn("$('zip-extract-all').addEventListener('click', zipExtractAll);", self.js)

    def test_zipit_stays_local_and_guards_paths(self):
        self.assertIn("function zipSanitizePath(value)", self.js)
        self.assertIn("if (part === '..')", self.js)
        self.assertIn("This browser cannot write directly to a folder.", self.js)
        self.assertIn("zipDownloadBlob", self.js)
        self.assertNotIn("fetch('/api/zip", self.js)
        self.assertIn("Contents are unpacked locally.", self.html)
        self.assertIn("Password-protected ZIP and 7Z archives", self.html)

    def test_zipit_assets_and_vendor_engine_exist(self):
        for name in (
            "zip.png",
            "unzip.png",
            "compression.png",
            "drag-and-drop.png",
            "folder.png",
            "Zfolder.png",
        ):
            path = STATIC / "icons" / name
            self.assertTrue(path.is_file(), name)
            self.assertTrue(path.read_bytes().startswith(b"\x89PNG"), name)
        for name in (
            "fflate.min.js",
            "fflate.LICENSE",
            "7zz.umd.js",
            "7zz.wasm",
            "7z-wasm.LICENSE",
            "7z-wasm.unRarLicense.txt",
        ):
            self.assertTrue((STATIC / "vendor" / name).is_file(), name)
        self.assertIn('src="/static/vendor/fflate.min.js"', self.html)
        self.assertIn("/static/icons/zip.png", self.css)
        self.assertIn("/static/icons/compression.png", self.html)
        self.assertIn("/static/icons/drag-and-drop.png", self.html)
        self.assertIn("/static/icons/folder.png", self.html)
        self.assertIn("/static/icons/Zfolder.png", self.html)
        self.assertNotIn("/static/icons/zipit.png", self.html + self.css + self.js)
        self.assertIn(".icon-zip", self.css)
        self.assertIn(".icon-unzip", self.css)

    def test_zipit_styles_survive_both_themes(self):
        for marker in (
            ".zip-shell",
            ".zip-workspace",
            ".zip-create-workspace",
            ".zip-extract-workspace",
            ".zip-panel",
            ".zip-drop",
            ".zip-file-row",
            ".zip-summary",
            ".zip-entry.is-active",
            ".zip-preview-stage",
            ".zip-preview-save",
        ):
            self.assertIn(marker, self.css, marker)
        self.assertIn(".zip-preview-stage img", self.css)
        self.assertIn("filter: var(--img-filter)", self.css)


if __name__ == "__main__":
    unittest.main()
