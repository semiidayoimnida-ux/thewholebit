#!/usr/bin/env python3
"""The Whole Bit - a guided demo of the local web app.

This script does three simple things:

1. Creates a folder of sample QR codes you can scan.
2. Starts the local web app.
3. Opens it in your browser and shows a short tour.

Run it from the project folder:

    python3 demo.py

On Windows use ``py demo.py`` or ``python demo.py``. Press Ctrl-C to stop.
"""

from __future__ import annotations

import argparse
import socket
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from thewholebit import qrgen  # noqa: E402
from thewholebit.store import AccountStore, data_dir  # noqa: E402

EVENT_PAYLOAD = "\r\n".join(
    [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//thewholebit//QR//EN",
        "BEGIN:VEVENT",
        "UID:thewholebit-demo@local",
        "SUMMARY:The Whole Bit demo",
        "DTSTART:20261224T180000Z",
        "DTEND:20261224T190000Z",
        "LOCATION:Your browser",
        "DESCRIPTION:Try the inbox and the QR studio.",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
)

SAMPLES = (
    {
        "name": "00-classic.png",
        "data": "The Whole Bit scanner works!",
        "options": {},
        "note": "A plain QR code. Good first scan.",
    },
    {
        "name": "01-welcome.png",
        "data": "Welcome to The Whole Bit - disposable inboxes and styled QR codes.",
        "options": {
            "pattern": "smooth-square",
            "eyes": "rounded",
            "frame": "label",
            "frame_label": "SCAN ME",
            "fill_color": "#0f172a",
            "box_size": 10,
        },
        "note": "Smooth squares with rounded eyes and a label frame.",
    },
    {
        "name": "02-website.png",
        "data": "https://example.com",
        "options": {
            "pattern": "dots",
            "eyes": "circle",
            "frame": "circle",
            "fill_color": "#111827",
            "accent_color": "#2563eb",
            "color_mask": "radial",
        },
        "note": "Dots, circular eyes, a circle frame and a gradient.",
    },
    {
        "name": "03-wifi.png",
        "data": "WIFI:T:WPA;S:TheWholeBit;P:demo1234;;",
        "options": {
            "pattern": "horizontal-pills",
            "eyes": "rounded",
            "frame": "rounded",
            "fill_color": "#1d4ed8",
        },
        "note": "A Wi-Fi network code (demo password: demo1234).",
    },
    {
        "name": "04-email.png",
        "data": "mailto:hello@example.com?subject=Hello%20from%20The%20Whole%20Bit",
        "options": {
            "pattern": "vertical-pills",
            "frame": "corners",
            "fill_color": "#0f766e",
        },
        "note": "An email code with the corners frame.",
    },
    {
        "name": "05-event.svg",
        "data": EVENT_PAYLOAD,
        "options": {
            "pattern": "smooth-square",
            "eyes": "rounded",
            "frame": "simple",
            "fill_color": "#7c3aed",
            "box_size": 12,
        },
        "note": "A calendar event saved as SVG.",
    },
    {
        "name": "06-logo.png",
        "data": "https://github.com",
        "options": {
            "pattern": "smooth-square",
            "eyes": "rounded",
            "fill_color": "#111827",
            "logo": ROOT / "thewholebit" / "static" / "logos" / "github.png",
        },
        "note": "A centre logo with a transparent background.",
    },
)


def _banner() -> None:
    print()
    print("=" * 64)
    print("  THE WHOLE BIT - GUIDED WEB DEMO")
    print("=" * 64)
    print()
    print("This demo will:")
    print("  1. create sample QR codes you can scan")
    print("  2. start the local web app")
    print("  3. open it in your browser")
    print()


def _make_samples(folder: Path) -> int:
    folder = folder.expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    print(f"Creating sample QR codes in:\n  {folder}\n")

    if not qrgen.is_available() or not qrgen.png_available():
        print("QR samples were skipped because qrcode/Pillow are not installed.")
        print("Install them with:")
        print("  python3 -m pip install --user -r requirements.txt")
        print("On Windows use:  py -m pip install -r requirements.txt")
        print()
        return 0

    made: list[tuple[str, str]] = []
    for sample in SAMPLES:
        options = dict(sample["options"])
        logo_path = options.get("logo")
        if logo_path is not None:
            try:
                options["logo"] = Path(logo_path).read_bytes()
            except OSError:
                options.pop("logo", None)
        target = folder / sample["name"]
        try:
            qrgen.save(sample["data"], target, **options)
        except (qrgen.QRCodeError, OSError) as exc:
            print(f"  skipped {sample['name']}: {exc}")
            continue
        made.append((sample["name"], sample["note"]))
        print(f"  created {sample['name']:<16} {sample['note']}")

    guide = folder / "README.txt"
    lines = [
        "The Whole Bit - demo QR samples",
        "================================",
        "",
        "Open the web app, go to QR -> QR scanner, and drop any image from",
        "this folder onto the scanner. The decoded text appears below it.",
        "",
        "Samples:",
    ]
    lines += [f"  {name:<16} {note}" for name, note in made]
    lines += [
        "",
        "You can also open these files with any phone camera or QR reader.",
        "",
    ]
    try:
        guide.write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass
    print()
    return len(made)


def _print_tour(url: str, samples: Path, have_samples: bool) -> None:
    print("-" * 64)
    print("  TRY THE WEB APP")
    print("-" * 64)
    if have_samples:
        print(f"  Sample QR codes: {samples}")
        print("  Drag one onto QR -> QR scanner to decode it.")
        print()
    print("  Inbox demo")
    print("    1. Open TMail and click New inbox.")
    print("    2. Pick a provider, then copy the address.")
    print("    3. Use that address on any signup form.")
    print("    4. Wait for mail, then click a message to read it.")
    print()
    print("  QR studio demo")
    print("    1. Open QR -> QR generator.")
    print("    2. Choose a content type: Link, Email, Wi-Fi, Event and more.")
    print("    3. Change Pattern, Eyes, Frame, Colours, Gradient or Logo.")
    print("    4. Click Download and pick PNG, JPEG or SVG.")
    print()
    print("  Scanner demo")
    print("    1. Open QR -> QR scanner.")
    print("    2. Drop, paste or upload a QR image.")
    print("    3. The result is saved in the local scan history.")
    print()
    print(f"  The app will open at: {url}")
    print("  Press Ctrl-C to stop the demo.")
    print("-" * 64)
    print()


def _pick_port(host: str, preferred: int) -> int:
    """Return a free port close to the preferred one."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    candidates = [0] if preferred <= 0 else [preferred + offset for offset in range(20)]
    for candidate in candidates:
        try:
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((host, candidate))
                return int(sock.getsockname()[1])
        except OSError:
            continue
    return preferred


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Start The Whole Bit web app with a short guided demo."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Port (default: 8765)")
    parser.add_argument(
        "--samples-dir",
        default=str(ROOT / "demo-output"),
        help="Where to write sample QR codes (default: demo-output next to demo.py)",
    )
    parser.add_argument(
        "--skip-samples", action="store_true", help="Do not create the sample QR codes"
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="Do not open a browser window"
    )
    args = parser.parse_args(argv)

    _banner()
    samples_dir = Path(args.samples_dir)
    made = 0
    if not args.skip_samples:
        made = _make_samples(samples_dir)

    host = args.host
    port = _pick_port(host, args.port)
    shown_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    url = f"http://{shown_host}:{port}"

    _print_tour(url, samples_dir.expanduser().resolve(), made > 0)

    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    from thewholebit.web import run_server

    try:
        run_server(AccountStore(), host=host, port=port)
    except KeyboardInterrupt:
        pass
    except SystemExit as exc:
        print(exc)
        print("Try a different port, for example: demo.py --port 8790")
        return 1

    print()
    print("Demo stopped.")
    print(f"Your saved inboxes are in: {data_dir()}")
    print("Run the demo again any time with: python3 demo.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
