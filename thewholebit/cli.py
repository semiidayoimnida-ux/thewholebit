"""Command line interface for the disposable email client."""

from __future__ import annotations

import argparse
import html as html_module
import json
import os
import re
import sys
import tempfile
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from . import api, qrgen
from .store import AccountStore

PROVIDER_CHOICES = tuple(api.PROVIDERS)


# --------------------------------------------------------------------- utils


def _format_date(value: Any) -> str:
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return moment.astimezone().strftime("%b %d %H:%M")
    except (ValueError, OSError):
        return str(value)[:16]


def _truncate(value: Any, width: int) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= width:
        return text
    return text[: max(0, width - 1)] + "…"


def _print_qr_art(art: str) -> None:
    """Print block-art QR codes on consoles with a legacy code page."""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass
    try:
        print(art)
    except UnicodeEncodeError:
        print(art.replace("█", "#"))


def _print_table(headers: Sequence[str], rows: Sequence[Sequence[Any]], caps: Sequence[int]) -> None:
    if not rows:
        return
    cells = [
        [_truncate(cell, caps[index]) for index, cell in enumerate(row)] for row in rows
    ]
    widths = [
        min(max(len(headers[index]), *(len(row[index]) for row in cells)), caps[index])
        for index in range(len(headers))
    ]
    header_line = "  ".join(
        headers[index].ljust(widths[index]) for index in range(len(headers))
    )
    print(header_line.rstrip())
    print("  ".join("-" * width for width in widths))
    for row in cells:
        print("  ".join(row[index].ljust(widths[index]) for index in range(len(headers))).rstrip())


def _strip_html(markup: str) -> str:
    text = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", "", markup)
    text = re.sub(r"(?s)<br\s*/?>", "\n", text)
    text = re.sub(r"(?s)</p\s*>", "\n\n", text)
    text = re.sub(r"(?s)<[^>]+>", "", text)
    text = html_module.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _safe_html_document(message: dict[str, Any]) -> str:
    """Strip active content before opening provider HTML outside the sandbox."""
    markup = message.get("html") or ""
    if not markup:
        body = html_module.escape(message.get("text") or "This message has no content.")
        markup = f"<pre>{body}</pre>"
    markup = re.sub(
        r"(?is)<\s*(script|iframe|object|embed|link|meta|base|form)\b[^>]*>", "", markup
    )
    markup = re.sub(r"(?is)</\s*(script|iframe|object|embed|form)\s*>", "", markup)
    markup = re.sub(
        r"(?i)\son[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)", "", markup
    )
    markup = re.sub(
        r"(?i)(href|src)\s*=\s*([\"']?)\s*javascript:[^\"'>\s]*\2", r'\1="#"', markup
    )
    subject = html_module.escape(message.get("subject") or "Message")
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{subject}</title><style>body{{font-family:system-ui,sans-serif;"
        "max-width:820px;margin:2rem auto;padding:0 1rem;line-height:1.5;"
        "color:#1a1a1a}}img{max-width:100%;height:auto}</style></head><body>"
        f"{markup}</body></html>"
    )


def _open_html(message: dict[str, Any]) -> Path:
    handle = tempfile.NamedTemporaryFile(
        "w", suffix=".html", prefix="thewholebit-", delete=False, encoding="utf-8"
    )
    with handle:
        handle.write(_safe_html_document(message))
    path = Path(handle.name)
    webbrowser.open(path.as_uri())
    return path


def _sync_token(store: AccountStore, account: dict[str, Any], client: api.MailClient) -> None:
    if client.token and client.token != account.get("token"):
        store.update(account["address"], token=client.token)
        account["token"] = client.token


def _require_account(store: AccountStore, address: str | None = None) -> dict[str, Any]:
    account = store.get(address)
    if not account:
        if address:
            raise SystemExit(f"No saved inbox called {address}. Run 'thewholebit accounts'.")
        raise SystemExit("No inbox yet. Create one with: thewholebit new")
    return account


def _client(store: AccountStore, address: str | None = None) -> tuple[dict[str, Any], api.MailClient]:
    account = _require_account(store, address)
    return account, api.client_for_account(account)


def _resolve_message(client: api.MailClient, reference: str) -> str:
    reference = reference.strip()
    if reference.isdigit():
        index = int(reference)
        page = client.list_messages(1)
        items = page["items"]
        if not 1 <= index <= len(items):
            raise SystemExit(f"There is no message number {index} on page 1.")
        return items[index - 1]["id"]
    return reference


# ------------------------------------------------------------------ commands


def cmd_new(args: argparse.Namespace, store: AccountStore) -> int:
    account = api.create_inbox(args.provider, name=args.name)
    store.add(account)
    print("Created a disposable inbox.\n")
    print(f"  Address   {account['address']}")
    print(f"  Password  {account['password']}")
    print(f"  Provider  {account['provider']}")
    print("\nIt is now the default inbox. Check it with: thewholebit list")
    return 0


def cmd_accounts(args: argparse.Namespace, store: AccountStore) -> int:
    accounts = store.accounts
    if not accounts:
        print("No saved inboxes yet. Create one with: thewholebit new")
        return 0
    default = store.default_address
    rows = []
    for account in accounts:
        rows.append(
            (
                "*" if account.get("address") == default else "",
                account.get("address", ""),
                account.get("provider", "mail.tm"),
                _format_date(account.get("createdAt")),
            )
        )
    _print_table(("", "ADDRESS", "PROVIDER", "CREATED"), rows, (1, 48, 12, 16))
    print("\n* = default inbox. Switch with: thewholebit use <address>")
    return 0


def cmd_use(args: argparse.Namespace, store: AccountStore) -> int:
    account = store.set_default(args.address)
    if not account:
        raise SystemExit(f"No saved inbox called {args.address}.")
    print(f"Default inbox is now {account['address']}")
    return 0


def cmd_list(args: argparse.Namespace, store: AccountStore) -> int:
    account, client = _client(store, args.address)
    page = client.list_messages(args.page)
    _sync_token(store, account, client)
    items = page["items"]
    print(f"{account['address']}  (page {page['page']})")
    if not items:
        print("\nInbox is empty. New mail usually arrives within seconds.")
        return 0
    rows = []
    for index, message in enumerate(items, start=1):
        sender = message["from"].get("name") or message["from"].get("address") or "unknown"
        rows.append(
            (
                index,
                " " if message["seen"] else "●",
                sender,
                message["subject"],
                _format_date(message.get("createdAt")),
            )
        )
    print()
    _print_table(("#", " ", "FROM", "SUBJECT", "RECEIVED"), rows, (3, 1, 26, 52, 14))
    unread = sum(1 for message in items if not message["seen"])
    print(f"\n{page['total']} message(s), {unread} unread on this page.")
    print("Read one with: thewholebit read <number>   Watch live: thewholebit watch")
    if page["hasNext"]:
        print(f"Next page: thewholebit list --page {page['page'] + 1}")
    return 0


def cmd_read(args: argparse.Namespace, store: AccountStore) -> int:
    account, client = _client(store, args.address)
    message_id = _resolve_message(client, args.message)
    message = client.get_message(message_id)
    try:
        if not message["seen"]:
            client.mark_seen(message_id)
            message["seen"] = True
    finally:
        _sync_token(store, account, client)

    if args.json:
        print(json.dumps(message, indent=2))
        return 0

    sender = message["from"]
    sender_text = (
        f"{sender.get('name')} <{sender.get('address')}>"
        if sender.get("name")
        else sender.get("address", "unknown")
    )
    recipients = ", ".join(
        item.get("address", "") for item in message.get("to", []) if item.get("address")
    )
    print(f"From:    {sender_text}")
    print(f"To:      {recipients}")
    print(f"Subject: {message['subject']}")
    print(f"Date:    {_format_date(message.get('createdAt'))}")
    if message.get("attachments"):
        names = ", ".join(item["filename"] for item in message["attachments"])
        print(f"Files:   {names}")
    print("\n" + "-" * 72 + "\n")

    if args.open:
        path = _open_html(message)
        print(f"Opened sanitized HTML in your browser.\nFile: {path}")
        return 0

    body = message.get("text") or _strip_html(message.get("html") or "")
    print(body or "(This message has no readable text.)")
    print("\n" + "-" * 72)
    if message.get("html"):
        print("HTML version available: thewholebit read " + args.message + " --open")
    return 0


def cmd_watch(args: argparse.Namespace, store: AccountStore) -> int:
    account, client = _client(store, args.address)
    seen_ids = set()
    first = True
    print(f"Watching {account['address']} every {args.interval:g}s. Ctrl-C to stop.")
    try:
        while True:
            page = client.list_messages(1)
            _sync_token(store, account, client)
            new_messages = [
                item for item in page["items"] if item["id"] and item["id"] not in seen_ids
            ]
            if first:
                for item in page["items"]:
                    seen_ids.add(item["id"])
                first = False
                print(f"{page['total']} message(s) in the inbox.")
            else:
                for item in reversed(new_messages):
                    sender = item["from"].get("address") or "unknown"
                    print(
                        f"\n● New mail from {sender}\n  {item['subject']}\n"
                        f"  Read: thewholebit read {item['id']}"
                    )
                    seen_ids.add(item["id"])
            time.sleep(max(1.0, args.interval))
    except KeyboardInterrupt:
        print("\nStopped watching.")
        return 0


def cmd_delete(args: argparse.Namespace, store: AccountStore) -> int:
    account, client = _client(store, args.address)
    message_id = _resolve_message(client, args.message)
    client.delete_message(message_id)
    _sync_token(store, account, client)
    print("Message deleted.")
    return 0


def cmd_delete_account(args: argparse.Namespace, store: AccountStore) -> int:
    account = _require_account(store, args.address)
    if not args.yes:
        answer = input(f"Delete {account['address']} and all its mail? [y/N] ")
        if answer.strip().lower() not in {"y", "yes"}:
            print("Cancelled.")
            return 0
    if not args.keep_remote:
        client = api.client_for_account(account)
        try:
            client.delete_account()
        except api.MailApiError as exc:
            if not args.force:
                raise SystemExit(
                    f"Could not delete the inbox on the server: {exc}\n"
                    "Use --force to remove the local record anyway."
                ) from exc
    store.remove(account["address"])
    print(f"Removed {account['address']}.")
    return 0


def cmd_qr(args: argparse.Namespace, store: AccountStore) -> int:
    text = args.text or args.text_option
    if args.text and args.text_option:
        raise SystemExit("Use either a text argument or --text, not both.")
    if text and args.address:
        raise SystemExit("Use either a text argument or --address, not both.")
    if args.address:
        account = _require_account(store, args.address)
        data = account["address"]
    elif text:
        data = text
    else:
        account = _require_account(store)
        data = account["address"]

    logo = None
    if args.logo:
        if not args.output:
            raise SystemExit("--logo needs --output (.png, .jpg or .svg).")
        try:
            logo = Path(args.logo).expanduser().read_bytes()
        except OSError as exc:
            raise SystemExit(f"Could not read logo: {exc}") from exc

    mask_image = None
    if args.mask_image:
        if args.color_mask != "image":
            raise SystemExit("--mask-image needs --color-mask image.")
        if not args.output:
            raise SystemExit("--mask-image needs --output (.png or .jpg).")
        try:
            mask_image = Path(args.mask_image).expanduser().read_bytes()
        except OSError as exc:
            raise SystemExit(f"Could not read mask image: {exc}") from exc
    if args.color_mask == "image" and not mask_image:
        raise SystemExit("--color-mask image needs --mask-image FILE.")
    if args.color_mask != "solid":
        if not args.output:
            raise SystemExit("Gradient and image colours need --output (.png or .jpg).")
        if Path(args.output).suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            raise SystemExit(
                "Gradient and image colours only work with .png, .jpg or .jpeg output."
            )

    try:
        if args.output:
            target = qrgen.save(
                data,
                args.output,
                box_size=args.box_size,
                border=args.border,
                error_correction=args.error_correction,
                fill_color=args.fill,
                back_color=args.back,
                module_drawer=args.module_drawer,
                size_ratio=args.size_ratio,
                svg_drawer=args.svg_drawer,
                color_mask=args.color_mask,
                accent_color=args.accent,
                mask_image=mask_image,
                rounded=args.rounded,
                logo=logo,
            )
            print(f"QR code for {data} written to {target}")
            return 0
        _print_qr_art(
            qrgen.ascii_art(
                data,
                border=args.border,
                error_correction=args.error_correction,
                ansi=sys.stdout.isatty(),
            )
        )
        print(f"\n{data}")
    except qrgen.QRCodeError as exc:
        raise SystemExit(f"Error: {exc}") from exc
    return 0


def cmd_ui(args: argparse.Namespace, store: AccountStore) -> int:
    from .web import run_server

    try:
        run_server(store, host=args.host, port=args.port)
    except KeyboardInterrupt:
        print("\nServer stopped.")
    return 0


# -------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="thewholebit",
        description="Create disposable inboxes and read them from the terminal or a browser.",
    )
    parser.add_argument(
        "--data-dir",
        help="Store accounts in this directory instead of the default per-user folder",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    new = sub.add_parser("new", help="Create a disposable inbox")
    new.add_argument("--name", help="Optional local part, e.g. 'signup' -> signup@domain")
    new.add_argument(
        "--provider", choices=PROVIDER_CHOICES, default=api.DEFAULT_PROVIDER,
        help="Provider: mail.tm, catchmail, grabmail or guerrillamail (default: mail.tm)",
    )
    new.set_defaults(func=cmd_new)

    accounts = sub.add_parser("accounts", help="List saved inboxes")
    accounts.set_defaults(func=cmd_accounts)

    use = sub.add_parser("use", help="Choose the default inbox")
    use.add_argument("address")
    use.set_defaults(func=cmd_use)

    listing = sub.add_parser("list", help="List messages in the inbox")
    listing.add_argument("--page", type=int, default=1)
    listing.add_argument("--address", help="Use a specific saved inbox")
    listing.set_defaults(func=cmd_list)

    read = sub.add_parser("read", help="Read a message by number or id")
    read.add_argument("message", help="Message number from 'list', or a message id")
    read.add_argument("--address", help="Use a specific saved inbox")
    read.add_argument("--open", action="store_true", help="Open sanitized HTML in a browser")
    read.add_argument("--json", action="store_true", help="Print the normalized message as JSON")
    read.set_defaults(func=cmd_read)

    watch = sub.add_parser("watch", help="Poll for new mail and print it")
    watch.add_argument("--interval", type=float, default=5.0, help="Seconds between checks")
    watch.add_argument("--address", help="Use a specific saved inbox")
    watch.set_defaults(func=cmd_watch)

    delete = sub.add_parser("delete", help="Delete one message")
    delete.add_argument("message", help="Message number from 'list', or a message id")
    delete.add_argument("--address", help="Use a specific saved inbox")
    delete.set_defaults(func=cmd_delete)

    delete_account = sub.add_parser("delete-account", help="Delete an inbox and its messages")
    delete_account.add_argument("--address", help="Inbox to delete (default: the default inbox)")
    delete_account.add_argument("--yes", action="store_true", help="Do not ask for confirmation")
    delete_account.add_argument("--keep-remote", action="store_true", help="Only forget it locally")
    delete_account.add_argument("--force", action="store_true", help="Forget local record if remote deletion fails")
    delete_account.set_defaults(func=cmd_delete_account)

    qr = sub.add_parser("qr", help="Generate a QR code for an address or any text")
    qr.add_argument("text", nargs="?", help="Text to encode (default: the default inbox address)")
    qr.add_argument("--text", dest="text_option", help="Text to encode (alternative to the positional argument)")
    qr.add_argument("--address", help="Encode a saved inbox address")
    qr.add_argument("-o", "--output", help="Save as .svg, .png, .jpg or .txt instead of printing")
    qr.add_argument(
        "--error-correction", choices=qrgen.ERROR_LEVELS, default="M",
        help="QR error correction level (default: M)",
    )
    qr.add_argument("--box-size", type=int, default=10, help="Pixels per module for SVG/PNG (default: 10)")
    qr.add_argument("--border", type=int, default=2, help="Quiet-zone border in modules (default: 2)")
    qr.add_argument("--fill", default="#000000", help="Module colour as #rrggbb (default: #000000)")
    qr.add_argument("--back", default="#ffffff", help="Background colour as #rrggbb (default: #ffffff)")
    qr.add_argument(
        "--module", dest="module_drawer", choices=qrgen.MODULE_DRAWERS, default="square",
        help="Module shape: square, gapped-square, circle, rounded, vertical-bars, horizontal-bars",
    )
    qr.add_argument(
        "--gap", dest="size_ratio", type=float, default=0.8,
        help="Gap/size ratio for gapped or bar modules, 0.1-1 (default: 0.8)",
    )
    qr.add_argument(
        "--svg-drawer", choices=qrgen.SVG_DRAWERS, default="auto",
        help="SVG module shape: auto, path-square, path-circle, square or circle",
    )
    qr.add_argument(
        "--color-mask", choices=qrgen.COLOR_MASKS, default="solid",
        help="Colour style: solid, radial, square, horizontal, vertical or image",
    )
    qr.add_argument("--accent", default="#60a5fa", help="Gradient edge colour as #rrggbb")
    qr.add_argument("--mask-image", help="PNG or JPEG used by --color-mask image")
    qr.add_argument("--rounded", action="store_true", help="Use rounded modules (PNG, JPEG and SVG)")
    qr.add_argument("--logo", help="Embed a PNG or JPEG logo in the centre (PNG/JPEG/SVG)")
    qr.set_defaults(func=cmd_qr)

    ui = sub.add_parser("ui", help="Start the local browser interface")
    ui.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    ui.add_argument("--port", type=int, default=8765, help="Port (default: 8765)")
    ui.set_defaults(func=cmd_ui)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.data_dir:
        os.environ["THEWHOLEBIT_DATA_DIR"] = args.data_dir
    try:
        store = AccountStore()
        return int(args.func(args, store) or 0)
    except api.MailApiError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
