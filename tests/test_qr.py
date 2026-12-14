from __future__ import annotations

import base64
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from thewholebit import qrgen
from thewholebit.store import AccountStore
from thewholebit.web import Backend, Handler, TheWholeBitServer


class WebUIAssetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        store = AccountStore(Path(cls.temp.name) / "accounts.json")
        cls.server = TheWholeBitServer(("127.0.0.1", 0), Handler)
        cls.server.backend = Backend(store)
        cls.server.bind_host = "127.0.0.1"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        cls._original_log = Handler.log_message
        Handler.log_message = lambda *args, **kwargs: None

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        Handler.log_message = cls._original_log

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=10) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.headers, exc.read()
            finally:
                exc.close()

    def test_index_has_tmail_scanner_and_home_button(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn("<title>TWB | (Multi-tool)</title>", html)
        self.assertIn('id="favicon"', html)
        self.assertIn('href="/static/icons/home.png"', html)
        self.assertIn("The Whole Bit", html)
        self.assertIn("A tool of many", html)
        self.assertIn("empty-inbox.png", html)
        self.assertIn("drop-qr-image-here.png", html)
        self.assertIn("your-qr-code-appears-here.png", html)
        self.assertIn('id="view-home"', html)
        self.assertNotIn('id="home-logo"', html)
        self.assertIn('title="Home"', html)
        self.assertIn('id="tab-home"', html)
        self.assertIn('data-view="home"', html)
        self.assertNotIn('<span class="rail-label">Home</span>', html)
        self.assertLess(html.index('id="tab-home"'), html.index('id="tab-mail"'))
        self.assertIn('data-view="mail"', html)
        self.assertIn("TMail", html)
        self.assertIn('data-qr-pane="scanner"', html)
        self.assertIn('data-view="vault"', html)
        self.assertIn('id="view-vault"', html)
        self.assertIn("/static/vendor/jsQR.min.js", html)
        self.assertNotIn('id="qr-btn"', html)
        self.assertNotIn("via mail.tm", html)
        self.assertIn("Create one to start", html)
        self.assertNotIn("Missing schemes get", html)
        self.assertNotIn(
            '<p class="hint">The scanner shows exactly this text. No link handling is added.</p>',
            html,
        )

    def test_empty_inbox_state_uses_the_new_artwork(self):
        script = (
            Path(__file__).resolve().parents[1]
            / "thewholebit"
            / "static"
            / "app.js"
        ).read_text(encoding="utf-8")
        self.assertIn("'/static/icons/empty-inbox.png'", script)
        self.assertIn("'/static/icons/waiting-for-mail.png'", script)
        self.assertIn("'Inbox is empty'", script)
        self.assertIn("'New messages appear here automatically.'", script)
        self.assertNotIn("New mail shows up automatically", script)

    def test_index_has_right_click_delete_and_status_pill(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn('id="message-menu"', html)
        self.assertIn('data-menu-action="delete"', html)
        self.assertIn('id="status-line"', html)
        self.assertNotIn("Powered by", html)
        self.assertNotIn("disposable mail expires automatically", html)

    def test_provider_picker_has_working_services(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn('value="catchmail"', html)
        self.assertIn('value="grabmail"', html)
        self.assertIn('value="guerrillamail"', html)
        self.assertNotIn('value="mail.gw"', html)

    def test_state_lists_working_providers(self):
        status, headers, body = self.get("/api/state")
        self.assertEqual(status, 200)
        data = json.loads(body)
        ids = [provider["id"] for provider in data["providers"]]
        self.assertEqual(ids, ["mail.tm", "catchmail", "grabmail", "guerrillamail"])
        self.assertNotIn("mail.gw", ids)
        self.assertEqual(data["providers"][2]["label"], "GrabMail")

    def test_nested_reference_assets_are_served(self):
        for name in (
            "home.png",
            "mail.png",
            "qr-code.png",
            "qr-scan.png",
            "empty-inbox.png",
            "waiting-for-mail.png",
            "drop-qr-image-here.png",
            "your-qr-code-appears-here.png",
            "padlock.png",
            "encryption.png",
            "password.png",
        ):
            status, headers, body = self.get(f"/static/icons/{name}")
            self.assertEqual(status, 200, name)
            self.assertTrue(body.startswith(b"\x89PNG"), name)

        status, headers, body = self.get("/static/vendor/jsQR.min.js")
        self.assertEqual(status, 200)
        self.assertTrue(body)
        self.assertIn(b"jsQR", body)

    def test_new_inbox_dialog_only_asks_for_provider(self):
        status, headers, body = self.get("/")
        html = body.decode("utf-8")
        self.assertNotIn('id="new-name"', html)
        self.assertNotIn("Pick a name", html)
        self.assertIn('id="new-provider"', html)
        self.assertIn("Choose a provider to create a random address.", html)

    def test_generator_uses_three_column_studio_layout(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn("qr-content-panel", html)
        self.assertIn("qr-design-panel", html)
        self.assertIn('class="qr-preview"', html)
        self.assertIn('<h2>Content</h2>', html)
        self.assertIn('<h2>Design</h2>', html)
        self.assertIn('<h2>Preview</h2>', html)

    def test_generator_has_content_tabs_and_more_modal(self):
        status, headers, body = self.get("/")
        html = body.decode("utf-8")
        for value in ("url", "text", "email", "wifi"):
            self.assertIn(f'data-qr-content="{value}"', html)
        self.assertIn('id="qr-more-btn"', html)
        dialog = html.split('id="qr-more-dialog"', 1)[1].split("</dialog>", 1)[0]
        for value in ("url", "text", "email", "phone", "wifi", "sms", "location", "event"):
            self.assertIn(f'data-qr-content="{value}"', dialog)
        self.assertNotIn('data-qr-content="vcard"', dialog)

    def test_generator_has_style_frame_logo_and_colour_tabs(self):
        status, headers, body = self.get("/")
        html = body.decode("utf-8")
        for tab in ("style", "frame", "logo", "colors"):
            self.assertIn(f'data-qr-design="{tab}"', html)
        self.assertNotIn('data-qr-shape=', html)
        self.assertNotIn('<h3>Shape</h3>', html)
        for pattern in qrgen.PATTERNS:
            self.assertIn(f'data-qr-pattern="{pattern}"', html)
        for removed in ("grouped-rounded", "stars", "diamonds"):
            self.assertNotIn(f'data-qr-pattern="{removed}"', html)
        for eye in ("square", "rounded", "circle"):
            self.assertIn(f'data-qr-eye="{eye}"', html)
        for frame in ("none", "simple", "label", "circle", "corners"):
            self.assertIn(f'data-qr-frame="{frame}"', html)
        self.assertNotIn('data-qr-frame="bubble"', html)
        for category in ("social", "messengers", "links", "utilities"):
            self.assertIn(f'data-logo-cat="{category}"', html)

    def test_design_selector_wiring_matches_data_attributes(self):
        # dataset camelCase must match each data-* attribute, or the clicked
        # style is stored as undefined and silently ignored by the renderer.
        script = (Path(__file__).resolve().parents[1] / "thewholebit" / "static" / "app.js").read_text(encoding="utf-8")
        for selector, attribute, key in (
            ("[data-qr-pattern]", "qrPattern", "qrPattern"),
            ("[data-qr-eye]", "qrEye", "qrEyes"),
            ("[data-qr-frame]", "qrFrame", "qrFrame"),
        ):
            self.assertIn(f"['{selector}', '{attribute}', '{key}']", script)

    def test_gradient_edge_defaults_to_black(self):
        status, headers, body = self.get("/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        self.assertIn('id="qr-accent" type="color" value="#000000"', html)
        self.assertIn('<span id="qr-accent-value">#000000</span>', html)

    def test_mail_actions_are_hidden_without_an_inbox(self):
        status, headers, body = self.get("/")
        html = body.decode("utf-8")
        self.assertIn('id="account-actions" hidden', html)
        self.assertIn('id="footer" aria-live="polite" hidden', html)
        self.assertIn("temporary email", html)
        script = (
            Path(__file__).resolve().parents[1]
            / "thewholebit"
            / "static"
            / "app.js"
        ).read_text(encoding="utf-8")
        self.assertIn("actions.hidden = true", script)
        self.assertIn("actions.hidden = false", script)
        self.assertIn("updateFooterVisibility", script)
        self.assertIn("state.view === 'home' || !state.account", script)
        self.assertIn("'temporary email'", script)
        self.assertNotIn("'temporary inbox'", script)

    def test_contrast_pill_only_shows_when_a_qr_exists(self):
        status, headers, body = self.get("/")
        html = body.decode("utf-8")
        self.assertIn('id="qr-contrast" hidden', html)
        script = (
            Path(__file__).resolve().parents[1]
            / "thewholebit"
            / "static"
            / "app.js"
        ).read_text(encoding="utf-8")
        self.assertIn("pill.hidden = !hasQr", script)
        self.assertIn("updateQrContrast();", script)

    def test_destructive_actions_use_branded_confirmation_dialog(self):
        status, headers, body = self.get("/")
        html = body.decode("utf-8")
        self.assertIn('id="confirm-dialog"', html)
        self.assertIn('id="confirm-title"', html)
        self.assertIn("TWB-TempMail", html)
        script = (
            Path(__file__).resolve().parents[1]
            / "thewholebit"
            / "static"
            / "app.js"
        ).read_text(encoding="utf-8")
        self.assertNotIn("window.confirm(", script)
        self.assertIn("await confirmAction(", script)

    def test_download_filename_is_twb_qr(self):
        script = (
            Path(__file__).resolve().parents[1]
            / "thewholebit"
            / "static"
            / "app.js"
        ).read_text(encoding="utf-8")
        self.assertIn("link.download = `TWB-QR.", script)
        self.assertNotIn("thewholebit-qr.${", script)

    def test_generator_logo_library_matches_the_approved_list(self):
        status, headers, body = self.get("/")
        html = body.decode("utf-8")
        for slug in (
            "instagram", "facebook", "x", "tiktok", "youtube", "twitch",
            "linkedin", "pinterest", "reddit", "spotify", "messenger",
            "whatsapp", "telegram", "discord", "github", "googleclassroom",
            "website", "email", "phone", "sms", "wifi", "location", "event",
        ):
            self.assertIn(f'data-logo="{slug}"', html)
        self.assertNotIn("snapchat", html.lower())
        self.assertNotIn('data-logo="google"', html)

    def test_generator_omits_koloqr_promos_and_old_controls(self):
        status, headers, body = self.get("/")
        html = body.decode("utf-8")
        for promo in (
            "No registration required",
            "Unlimited QR codes",
            "No watermark",
            "Free high-resolution downloads",
            "Track scans",
            "Free Download",
        ):
            self.assertNotIn(promo, html)
        self.assertNotIn("Use inbox address", html)
        self.assertIn(">Download</button>", html)
        self.assertIn('id="qr-download"', html)

    def test_built_in_logo_assets_are_served(self):
        for slug in (
            "instagram", "facebook", "x", "tiktok", "youtube", "spotify",
            "messenger", "whatsapp", "telegram", "discord", "github",
            "googleclassroom", "website", "email", "wifi", "event",
        ):
            status, headers, body = self.get(f"/static/logos/{slug}.png")
            self.assertEqual(status, 200, slug)
            self.assertTrue(body.startswith(b"\x89PNG"), slug)

    def test_built_in_logos_have_transparent_corners(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        from PIL import Image

        for slug in ("instagram", "whatsapp", "github", "website"):
            status, headers, body = self.get(f"/static/logos/{slug}.png")
            self.assertEqual(status, 200, slug)
            image = Image.open(io.BytesIO(body))
            self.assertEqual(image.mode, "RGBA", slug)
            self.assertEqual(image.getpixel((0, 0))[3], 0, slug)
            self.assertEqual(image.getpixel((255, 0))[3], 0, slug)
            self.assertGreater(image.getpixel((128, 128))[3], 200, slug)

    def test_generator_contrast_notifier_reads_image_masks(self):
        status, headers, body = self.get("/static/app.js")
        script = body.decode("utf-8")
        self.assertIn("qrMaskStats", script)
        self.assertIn("analyseQrMask", script)
        self.assertIn("Contrast · bad", script)
        self.assertNotIn(":1", script)
        status, headers, body = self.get("/static/style.css")
        css = body.decode("utf-8")
        self.assertIn("is-low-contrast", css)



@unittest.skipUnless(qrgen.is_available(), "python-qrcode is not installed")
class QRRenderTests(unittest.TestCase):
    def test_svg_contains_background_and_modules(self):
        payload = qrgen.svg_bytes("hello@example.com")
        self.assertIn(b"<svg", payload)
        self.assertIn(b'fill="#ffffff"', payload)
        self.assertIn(b"<path", payload)
        # Duplicate attributes make browsers reject the image.
        import xml.etree.ElementTree as ElementTree

        ElementTree.fromstring(payload)

    def test_styled_svg_is_well_formed(self):
        import xml.etree.ElementTree as ElementTree

        payload = qrgen.svg_bytes(
            "https://example.com",
            rounded=True,
            fill_color="#102030",
            back_color="#fafafa",
        )
        root = ElementTree.fromstring(payload)
        self.assertEqual(
            root.find(".//{http://www.w3.org/2000/svg}path").get("fill"),
            "#102030",
        )

    def test_png_signature(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        payload = qrgen.png_bytes("hello@example.com")
        self.assertTrue(payload.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_jpeg_signature(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        payload = qrgen.jpeg_bytes("https://example.com")
        self.assertTrue(payload.startswith(b"\xff\xd8\xff"))

    def test_svg_colours_and_rounded_modules(self):
        payload = qrgen.svg_bytes(
            "https://example.com",
            fill_color="#123456",
            back_color="#fefefe",
            rounded=True,
        )
        self.assertIn(b'fill="#123456"', payload)
        self.assertIn(b'fill="#fefefe"', payload)

    def test_logo_is_embedded_in_raster_and_svg(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        from PIL import Image

        logo = Image.new("RGB", (64, 64), (200, 40, 90))
        buffer = io.BytesIO()
        logo.save(buffer, "PNG")
        raw = buffer.getvalue()

        png = qrgen.png_bytes("https://example.com", logo=raw)
        self.assertTrue(png.startswith(b"\x89PNG"))
        jpeg = qrgen.jpeg_bytes("https://example.com", logo=raw)
        self.assertTrue(jpeg.startswith(b"\xff\xd8\xff"))
        svg = qrgen.svg_bytes("https://example.com", logo=raw)
        self.assertIn(b"<image", svg)
        self.assertIn(b"data:image/png;base64,", svg)
        # The logo must be painted after the modules so it is not covered by them.
        self.assertGreater(svg.index(b"<image"), svg.index(b"<path"))
        import xml.etree.ElementTree as ElementTree

        ElementTree.fromstring(svg)

        with self.assertRaises(qrgen.QRCodeError):
            qrgen.render("hello", "txt", logo=raw)

    def test_black_background_keeps_styled_modules_visible(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        from PIL import Image

        logo = Image.new("RGB", (64, 64), (30, 120, 220))
        buffer = io.BytesIO()
        logo.save(buffer, "PNG")

        # Regression: the colour-mask renderer skipped modules when the
        # background was pure black, leaving only the logo visible.
        payload = qrgen.png_bytes(
            "https://example.com",
            rounded=True,
            fill_color="#ff0000",
            back_color="#000000",
            logo=buffer.getvalue(),
        )
        image = Image.open(io.BytesIO(payload)).convert("RGB")
        colours = image.getcolors(maxcolors=1_000_000) or []
        red = sum(count for count, colour in colours if colour == (255, 0, 0))
        black = sum(count for count, colour in colours if colour == (0, 0, 0))
        self.assertGreater(red, 1000)
        self.assertGreater(black, 1000)

    def test_every_module_drawer_renders(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        for drawer in qrgen.MODULE_DRAWERS:
            payload = qrgen.png_bytes("https://example.com", module_drawer=drawer)
            self.assertTrue(payload.startswith(b"\x89PNG"), drawer)

    def test_every_gradient_mask_renders(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        for mask in ("radial", "square", "horizontal", "vertical"):
            payload = qrgen.png_bytes(
                "https://example.com",
                color_mask=mask,
                fill_color="#ff0000",
                accent_color="#0000ff",
                back_color="#000000",
            )
            self.assertTrue(payload.startswith(b"\x89PNG"), mask)

    def test_image_colour_mask_renders(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        from PIL import Image

        mask = Image.new("RGB", (32, 32), (0, 200, 80))
        buffer = io.BytesIO()
        mask.save(buffer, "PNG")
        payload = qrgen.png_bytes(
            "https://example.com",
            color_mask="image",
            mask_image=buffer.getvalue(),
            back_color="#000000",
        )
        self.assertTrue(payload.startswith(b"\x89PNG"))

    def test_every_svg_drawer_is_well_formed(self):
        import xml.etree.ElementTree as ElementTree

        for drawer in qrgen.SVG_DRAWERS:
            payload = qrgen.svg_bytes("https://example.com", svg_drawer=drawer)
            ElementTree.fromstring(payload)

    def test_svg_shape_elements_use_the_module_colour(self):
        # Rect/circle drawers emit one element per module instead of a <path>.
        for drawer in ("square", "circle"):
            payload = qrgen.svg_bytes(
                "https://example.com", svg_drawer=drawer, fill_color="#ff0000"
            )
            self.assertGreater(payload.count(b'fill="#ff0000"'), 5, drawer)

    def test_rejects_unknown_module_or_colour_style(self):
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("hello", module_drawer="stars")
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("hello", svg_drawer="stars")
        if qrgen.png_available():
            with self.assertRaises(qrgen.QRCodeError):
                qrgen.png_bytes("hello", color_mask="rainbow")

    def test_rejects_invalid_colour(self):
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("hello", fill_color="red")

    def test_every_studio_pattern_renders_png_and_svg(self):
        import xml.etree.ElementTree as ElementTree

        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        for pattern in qrgen.PATTERNS:
            png = qrgen.png_bytes("https://example.com", pattern=pattern, box_size=12)
            self.assertTrue(png.startswith(b"\x89PNG"), pattern)
            svg = qrgen.svg_bytes("https://example.com", pattern=pattern, box_size=12)
            ElementTree.fromstring(svg)

    def test_every_shape_and_eye_renders(self):
        import xml.etree.ElementTree as ElementTree

        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        for shape in qrgen.SHAPES:
            png = qrgen.png_bytes("https://example.com", shape=shape, pattern="dots", box_size=12)
            self.assertTrue(png.startswith(b"\x89PNG"), shape)
            svg = qrgen.svg_bytes("https://example.com", shape=shape, box_size=12)
            ElementTree.fromstring(svg)
        for eyes in qrgen.EYES:
            png = qrgen.png_bytes("https://example.com", eyes=eyes, box_size=12)
            self.assertTrue(png.startswith(b"\x89PNG"), eyes)
            svg = qrgen.svg_bytes("https://example.com", eyes=eyes, box_size=12)
            ElementTree.fromstring(svg)

    def test_every_frame_renders_and_svg_contains_the_label(self):
        import xml.etree.ElementTree as ElementTree

        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        for frame in qrgen.FRAMES:
            png = qrgen.png_bytes(
                "https://example.com", frame=frame, frame_label="SCAN ME", box_size=12
            )
            self.assertTrue(png.startswith(b"\x89PNG"), frame)
            svg = qrgen.svg_bytes(
                "https://example.com", frame=frame, frame_label="SCAN ME", box_size=12
            )
            ElementTree.fromstring(svg)
        labelled = qrgen.svg_bytes("https://example.com", frame="label", frame_label="HELLO")
        self.assertIn(b"HELLO", labelled)

    def test_transparent_logo_alpha_is_preserved(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGBA", (40, 40), (0, 0, 0, 0)).save(buffer, format="PNG")
        logo = qrgen._logo_image(buffer.getvalue())
        self.assertIsNotNone(logo)
        self.assertEqual(logo.mode, "RGBA")
        self.assertEqual(logo.getpixel((0, 0))[3], 0)

    def test_circle_frame_uses_two_concentric_rings(self):
        svg = qrgen.svg_bytes("https://example.com", frame="circle", box_size=12)
        import xml.etree.ElementTree as ElementTree

        root = ElementTree.fromstring(svg)
        circles = [node for node in root.iter() if node.tag.endswith("circle")]
        self.assertGreaterEqual(len(circles), 3)
        self.assertNotIn(b"polygon", svg)

    def test_circle_frame_backdrop_is_round(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        from PIL import Image

        png = qrgen.png_bytes("https://example.com", frame="circle", box_size=12)
        image = Image.open(io.BytesIO(png))
        self.assertEqual(image.mode, "RGBA")
        width, height = image.size
        for point in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
            self.assertEqual(image.getpixel(point)[3], 0, point)
        self.assertGreater(image.getpixel((width // 2, height // 2))[3], 200)

        jpeg = qrgen.jpeg_bytes("https://example.com", frame="circle", box_size=12)
        flat = Image.open(io.BytesIO(jpeg)).convert("RGB")
        self.assertGreater(flat.getpixel((0, 0))[0], 245)

    def test_dots_patterns_render_circular_modules(self):
        import xml.etree.ElementTree as ElementTree

        for pattern in ("dots", "two-size-dots"):
            root = ElementTree.fromstring(
                qrgen.svg_bytes("https://example.com", pattern=pattern, box_size=12)
            )
            circles = [node for node in root.iter() if node.tag.endswith("circle")]
            self.assertGreater(len(circles), 10, pattern)

        squares = ElementTree.fromstring(
            qrgen.svg_bytes("https://example.com", pattern="small-squares", box_size=12)
        )
        self.assertEqual(
            [node for node in squares.iter() if node.tag.endswith("circle")], []
        )

    def test_smooth_square_pattern_is_available(self):
        self.assertIn("smooth-square", qrgen.PATTERNS)
        for removed in ("grouped-rounded", "stars", "diamonds"):
            self.assertNotIn(removed, qrgen.PATTERNS)

    def test_custom_renderer_rejects_unknown_studio_styles(self):
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("hello", pattern="hearts")
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("hello", shape="blob")
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("hello", eyes="iris")
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("hello", frame="nope")

    def test_vertical_bar_patterns_run_vertically(self):
        # Regression: vertical runs were previously painted as horizontal bars.
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        from PIL import Image

        payload = qrgen.png_bytes(
            "https://example.com",
            pattern="vertical-bars",
            fill_color="#000000",
            back_color="#ffffff",
            box_size=12,
        )
        image = Image.open(io.BytesIO(payload)).convert("L")
        width, height = image.size
        pixels = image.load()
        # Sample the interior away from finder patterns and frames.
        dark_columns = 0
        for x in range(width // 3, width * 2 // 3):
            column = [pixels[x, y] < 128 for y in range(height // 3, height * 2 // 3)]
            if sum(column) > len(column) * 0.6:
                dark_columns += 1
        self.assertGreater(dark_columns, 3)


    def test_ascii_art(self):
        art = qrgen.ascii_art("hello", border=1)
        lines = art.splitlines()
        self.assertGreater(len(lines), 10)
        self.assertTrue(all(set(line) <= {"█", " "} for line in lines))

    def test_rejects_empty_text(self):
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("   ")

    def test_rejects_too_much_text(self):
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("x" * (qrgen.MAX_TEXT + 1))

    def test_rejects_oversized_text_for_high_correction(self):
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("x" * 1500, error_correction="H")

    def test_rejects_unknown_error_level(self):
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.svg_bytes("hello", error_correction="Z")

    def test_render_rejects_unknown_format(self):
        with self.assertRaises(qrgen.QRCodeError):
            qrgen.render("hello", "gif")

    def test_save_all_supported_formats(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "code"
            svg = qrgen.save("hello", base.with_suffix(".svg"))
            txt = qrgen.save("hello", base.with_suffix(".txt"))
            self.assertEqual(svg.read_text(encoding="utf-8")[:4], "<?xm")
            self.assertIn("█", txt.read_text(encoding="utf-8"))

            png_target = base.with_suffix(".png")
            if qrgen.png_available():
                png = qrgen.save("hello", png_target)
                self.assertTrue(png.read_bytes().startswith(b"\x89PNG"))

            # A missing extension defaults to PNG.
            if qrgen.png_available():
                self.assertEqual(qrgen.save("hello", base).suffix, ".png")


@unittest.skipUnless(qrgen.is_available(), "python-qrcode is not installed")
class QRWebEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        store = AccountStore(Path(cls.temp.name) / "accounts.json")
        cls.server = TheWholeBitServer(("127.0.0.1", 0), Handler)
        cls.server.backend = Backend(store)
        cls.server.bind_host = "127.0.0.1"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        cls._original_log = Handler.log_message
        Handler.log_message = lambda *args, **kwargs: None

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        Handler.log_message = cls._original_log

    def get(self, path):
        return self._request(urllib.request.Request(self.base + path))

    def post(self, path, payload):
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return self._request(request)

    @staticmethod
    def _request(request):
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.headers, exc.read()
            finally:
                exc.close()

    def test_qr_svg_endpoint(self):
        status, headers, body = self.get("/api/qr?text=hello%40example.com")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/svg+xml")
        self.assertIn('TWB-QR.svg', headers.get("Content-Disposition", ""))
        self.assertIn(b"<svg", body)

    def test_qr_png_endpoint(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        status, headers, body = self.get("/api/qr?text=hello&format=png")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/png")
        self.assertIn('TWB-QR.png', headers.get("Content-Disposition", ""))
        self.assertTrue(body.startswith(b"\x89PNG"))

    def test_qr_jpeg_endpoint(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        status, headers, body = self.get("/api/qr?text=hello&format=jpeg")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/jpeg")
        self.assertIn('TWB-QR.jpg', headers.get("Content-Disposition", ""))
        self.assertTrue(body.startswith(b"\xff\xd8\xff"))

    def test_get_options_are_applied(self):
        status, headers, body = self.get(
            "/api/qr?text=hello&format=svg&fill_color=%23123456&rounded=1"
        )
        self.assertEqual(status, 200)
        self.assertIn(b'fill="#123456"', body)

    def test_post_with_logo(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (64, 64), (30, 120, 220)).save(buffer, "PNG")
        data_url = "data:image/png;base64," + base64.b64encode(
            buffer.getvalue()
        ).decode("ascii")
        status, headers, body = self.post(
            "/api/qr",
            {"text": "https://example.com", "format": "png", "logo": data_url},
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/png")
        self.assertTrue(body.startswith(b"\x89PNG"))

    def test_post_with_styled_options(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        status, headers, body = self.post(
            "/api/qr",
            {
                "text": "https://example.com",
                "format": "png",
                "module_drawer": "circle",
                "size_ratio": 0.65,
                "color_mask": "radial",
                "fill_color": "#ff0000",
                "accent_color": "#0000ff",
                "back_color": "#000000",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/png")
        self.assertTrue(body.startswith(b"\x89PNG"))

    def test_post_with_colour_mask_image(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (32, 32), (0, 200, 80)).save(buffer, "PNG")
        data_url = "data:image/png;base64," + base64.b64encode(
            buffer.getvalue()
        ).decode("ascii")
        status, headers, body = self.post(
            "/api/qr",
            {
                "text": "hello",
                "format": "png",
                "color_mask": "image",
                "mask_image": data_url,
                "back_color": "#000000",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/png")

    def test_styled_get_options_are_applied(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        status, headers, body = self.get(
            "/api/qr?text=hello&format=png&module_drawer=rounded"
            "&color_mask=horizontal&fill_color=%23ff0000"
            "&accent_color=%230000ff&size_ratio=0.6&back_color=%23000000"
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/png")

    def test_unknown_styled_option_is_400(self):
        status, headers, body = self.get(
            "/api/qr?text=hello&format=png&module_drawer=stars"
        )
        self.assertEqual(status, 400)
        status, headers, body = self.get(
            "/api/qr?text=hello&format=png&color_mask=rainbow"
        )
        self.assertEqual(status, 400)

    def test_colour_mask_image_requires_an_image(self):
        status, headers, body = self.get(
            "/api/qr?text=hello&format=png&color_mask=image"
        )
        self.assertEqual(status, 400)
        self.assertEqual(headers.get_content_type(), "application/json")

    def test_invalid_logo_is_400(self):
        status, headers, body = self.post(
            "/api/qr", {"text": "hello", "logo": "not-an-image"}
        )
        self.assertEqual(status, 400)
        self.assertEqual(headers.get_content_type(), "application/json")

    def test_invalid_colour_mask_image_is_400(self):
        status, headers, body = self.post(
            "/api/qr",
            {"text": "hello", "color_mask": "image", "mask_image": "not-an-image"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(headers.get_content_type(), "application/json")

    def test_state_lists_studio_style_options(self):
        status, headers, body = self.get("/api/state")
        self.assertEqual(status, 200)
        settings = json.loads(body)["qr"]
        self.assertEqual(tuple(settings["patterns"]), qrgen.PATTERNS)
        self.assertEqual(tuple(settings["shapes"]), qrgen.SHAPES)
        self.assertEqual(tuple(settings["eyes"]), qrgen.EYES)
        self.assertEqual(tuple(settings["frames"]), qrgen.FRAMES)

    def test_post_with_studio_styles(self):
        if not qrgen.png_available():
            self.skipTest("Pillow is not installed")
        status, headers, body = self.post(
            "/api/qr",
            {
                "text": "https://example.com",
                "format": "png",
                "pattern": "dots",
                "shape": "circle",
                "eyes": "rounded",
                "frame": "label",
                "frame_label": "SCAN ME",
                "box_size": 12,
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/png")
        self.assertTrue(body.startswith(b"\x89PNG"))

    def test_get_with_studio_styles_as_svg(self):
        status, headers, body = self.get(
            "/api/qr?text=hello&format=svg&pattern=smooth-square&shape=hexagon"
            "&eyes=circle&frame=circle"
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "image/svg+xml")
        import xml.etree.ElementTree as ElementTree

        ElementTree.fromstring(body)

    def test_unknown_studio_style_is_400(self):
        for query in (
            "pattern=hearts",
            "shape=blob",
            "eyes=iris",
            "frame=nope",
        ):
            status, headers, body = self.get(f"/api/qr?text=hello&{query}")
            self.assertEqual(status, 400, query)
            self.assertEqual(headers.get_content_type(), "application/json")


    def test_bad_colour_is_400(self):
        status, headers, body = self.get("/api/qr?text=hello&fill_color=red")
        self.assertEqual(status, 400)

    def test_missing_inbox_and_text_is_404(self):
        status, headers, body = self.get("/api/qr")
        self.assertEqual(status, 404)
        self.assertEqual(headers.get_content_type(), "application/json")

    def test_bad_format_is_400(self):
        status, headers, body = self.get("/api/qr?text=hello&format=gif")
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
