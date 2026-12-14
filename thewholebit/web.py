"""Local web interface: a tiny HTTP server plus JSON endpoints."""

from __future__ import annotations

import base64
import binascii
import json
import mimetypes
import re
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import __version__, api, qrgen
from .store import AccountStore
from .vault import Vault, VaultError, generate_password

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY = 64 * 1024
MAX_QR_BODY = 6 * 1024 * 1024
QR_CONTENT_TYPES = {
    "png": "image/png",
    "jpeg": "image/jpeg",
    "svg": "image/svg+xml",
    "txt": "text/plain; charset=utf-8",
}
QR_EXTENSIONS = {"png": "png", "jpeg": "jpg", "svg": "svg", "txt": "txt"}
CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https: http:; frame-src 'self' about: data: blob:; "
    "connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'"
)


class ApiProblem(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _decode_image(value: Any, label: str = "Image") -> bytes | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ApiProblem(400, f"{label} must be a base64 image data URL.")
    if len(value) > 3_500_000:
        raise ApiProblem(413, f"{label} is too large (maximum 2 MB).")
    header, separator, encoded = value.partition(",")
    if (
        not separator
        or not header.startswith("data:image/")
        or ";base64" not in header
    ):
        raise ApiProblem(400, f"{label} must be a base64 PNG or JPEG data URL.")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise ApiProblem(400, f"{label} data is not valid base64.") from None
    if len(raw) > qrgen.MAX_LOGO_BYTES:
        raise ApiProblem(413, f"{label} must be 2 MB or smaller.")
    return raw


def _as_bool(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in {"", "0", "false", "no", "off"}
    return bool(value)


class Backend:
    """Thread-safe bridge between HTTP handlers and the mail client."""

    def __init__(self, store: AccountStore) -> None:
        self.store = store
        self._lock = threading.RLock()
        self._clients: dict[str, api.MailClient] = {}
        self.vault = Vault(store.path.parent / "vault.json")

    # ----------------------------------------------------------------- state

    def state(self) -> dict[str, Any]:
        return {
            "account": self.store.public_default(),
            "accounts": self.store.public_accounts(),
            "providers": api.provider_details(),
            "qr": {
                "available": qrgen.is_available(),
                "png": qrgen.png_available(),
                "jpeg": qrgen.png_available(),
                "logo": qrgen.png_available(),
                "module_drawers": list(qrgen.MODULE_DRAWERS),
                "color_masks": list(qrgen.COLOR_MASKS),
                "svg_drawers": list(qrgen.SVG_DRAWERS),
                "patterns": list(qrgen.PATTERNS),
                "shapes": list(qrgen.SHAPES),
                "eyes": list(qrgen.EYES),
                "frames": list(qrgen.FRAMES),
            },
        }

    def _client(self) -> tuple[dict[str, Any], api.MailClient]:
        account = self.store.get()
        if not account:
            raise ApiProblem(404, "No inbox yet. Create one first.")
        with self._lock:
            client = self._clients.get(account["address"])
            if client is None:
                client = api.client_for_account(account)
                self._clients[account["address"]] = client
        return account, client

    @staticmethod
    def _sync(store: AccountStore, account: dict[str, Any], client: api.MailClient) -> None:
        if client.token and client.token != account.get("token"):
            store.update(account["address"], token=client.token)
            account["token"] = client.token

    # --------------------------------------------------------------- actions

    def create_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        provider = str(payload.get("provider") or api.DEFAULT_PROVIDER)
        if provider not in api.PROVIDERS:
            raise ApiProblem(400, "Unknown provider.")
        name = payload.get("name")
        if name is not None:
            name = str(name).strip() or None
        account = api.create_inbox(provider, name=name)
        with self._lock:
            self.store.add(account)
            self._clients[account["address"]] = api.client_for_account(account)
        return self.state()

    def select_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        address = str(payload.get("address") or "")
        if not self.store.set_default(address):
            raise ApiProblem(404, "That inbox is not saved.")
        return self.state()

    def delete_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        address = str(payload.get("address") or "")
        account = self.store.get(address)
        if not account:
            raise ApiProblem(404, "That inbox is not saved.")
        if payload.get("remote", True):
            client = api.client_for_account(account)
            try:
                client.delete_account()
            except api.MailApiError as exc:
                if exc.status != 404:
                    raise
        with self._lock:
            self.store.remove(address)
            self._clients.pop(address, None)
        return self.state()

    def qr(self, payload: dict[str, Any]) -> tuple[bytes, str, str]:
        text = str(payload.get("text") or "")
        if not text.strip():
            account = self.store.public_default()
            if not account:
                raise ApiProblem(404, "No inbox yet. Create one first.")
            text = str(account["address"])

        fmt = str(payload.get("format") or "svg").lower()
        if fmt == "jpg":
            fmt = "jpeg"
        if fmt not in QR_CONTENT_TYPES:
            raise ApiProblem(400, "format must be png, jpeg, svg or txt.")

        def as_int(key: str, default: int, low: int, high: int) -> int:
            value = payload.get(key)
            if value in (None, ""):
                value = default
            try:
                number = int(value)
            except (TypeError, ValueError):
                raise ApiProblem(400, f"{key} must be a number.") from None
            return max(low, min(number, high))

        def as_float(key: str, default: float, low: float, high: float) -> float:
            value = payload.get(key)
            if value in (None, ""):
                value = default
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ApiProblem(400, f"{key} must be a number.") from None
            return max(low, min(number, high))

        error_correction = str(payload.get("error_correction") or "M").upper()
        if error_correction not in qrgen.ERROR_LEVELS:
            raise ApiProblem(400, "error_correction must be L, M, Q or H.")
        module_drawer = str(payload.get("module_drawer") or "square").lower()
        if module_drawer not in qrgen.MODULE_DRAWERS:
            raise ApiProblem(
                400,
                "module_drawer must be one of: " + ", ".join(qrgen.MODULE_DRAWERS),
            )
        color_mask = str(payload.get("color_mask") or "solid").lower()
        if color_mask not in qrgen.COLOR_MASKS:
            raise ApiProblem(
                400,
                "color_mask must be one of: " + ", ".join(qrgen.COLOR_MASKS),
            )
        svg_drawer = str(payload.get("svg_drawer") or "auto").lower()
        if svg_drawer not in qrgen.SVG_DRAWERS:
            raise ApiProblem(
                400,
                "svg_drawer must be one of: " + ", ".join(qrgen.SVG_DRAWERS),
            )
        pattern = str(payload.get("pattern") or "").lower()
        if pattern and pattern not in qrgen.PATTERNS:
            raise ApiProblem(
                400,
                "pattern must be one of: " + ", ".join(qrgen.PATTERNS),
            )
        shape = str(payload.get("shape") or "square").lower()
        if shape not in qrgen.SHAPES:
            raise ApiProblem(
                400,
                "shape must be one of: " + ", ".join(qrgen.SHAPES),
            )
        eyes = str(payload.get("eyes") or "square").lower()
        if eyes not in qrgen.EYES:
            raise ApiProblem(
                400,
                "eyes must be one of: " + ", ".join(qrgen.EYES),
            )
        frame = str(payload.get("frame") or "none").lower()
        if frame not in qrgen.FRAMES:
            raise ApiProblem(
                400,
                "frame must be one of: " + ", ".join(qrgen.FRAMES),
            )
        frame_label = str(payload.get("frame_label") or "SCAN ME")[:40]
        rounded = payload.get("rounded") in (True, 1, "1", "true", "on", "yes")
        logo = _decode_image(payload.get("logo"), "Logo")
        mask_image = _decode_image(payload.get("mask_image"), "Colour-mask image")
        if color_mask == "image" and mask_image is None:
            raise ApiProblem(400, "Choose a colour-mask image first.")

        try:
            raw = qrgen.render(
                text,
                fmt,
                box_size=as_int("box_size", 10, 1, 40),
                border=as_int("border", 2, 0, 20),
                error_correction=error_correction,
                fill_color=str(payload.get("fill_color") or "#000000"),
                back_color=str(payload.get("back_color") or "#ffffff"),
                module_drawer=module_drawer,
                size_ratio=as_float("size_ratio", 0.8, 0.1, 1.0),
                svg_drawer=svg_drawer,
                color_mask=color_mask,
                accent_color=str(payload.get("accent_color") or "#60a5fa"),
                mask_image=mask_image,
                rounded=rounded,
                logo=logo,
                pattern=pattern,
                shape=shape,
                eyes=eyes,
                frame=frame,
                frame_label=frame_label,
            )
        except qrgen.QRCodeError as exc:
            raise ApiProblem(400, str(exc)) from exc
        return raw, QR_CONTENT_TYPES[fmt], f"TWB-QR.{QR_EXTENSIONS[fmt]}"

    # ------------------------------------------------------------ password vault

    def vault_status(self) -> dict[str, Any]:
        return self.vault.status()

    def vault_create(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.vault.create(str(payload.get("master_password") or ""))

    def vault_unlock(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.vault.unlock(str(payload.get("master_password") or ""))

    def vault_lock(self) -> dict[str, Any]:
        return self.vault.lock()

    def vault_add(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.vault.add(
            str(payload.get("username") or ""),
            str(payload.get("password") or ""),
        )

    def vault_delete(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.vault.delete(payload.get("ids"))

    def vault_generate(self, payload: dict[str, Any]) -> dict[str, Any]:
        return generate_password(
            payload.get("length", 16),
            upper=_as_bool(payload.get("upper"), True),
            lower=_as_bool(payload.get("lower"), True),
            digits=_as_bool(payload.get("digits"), True),
            symbols=_as_bool(payload.get("symbols"), True),
        )

    def vault_setup_recovery(self) -> dict[str, Any]:
        return self.vault.setup_recovery()

    def vault_recover(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.vault.recover(
            str(payload.get("recovery_code") or ""),
            str(payload.get("new_master_password") or ""),
        )

    def messages(self, page: int) -> dict[str, Any]:
        account, client = self._client()
        data = client.list_messages(page)
        self._sync(self.store, account, client)
        return data

    def message(self, message_id: str) -> dict[str, Any]:
        account, client = self._client()
        data = client.get_message(message_id)
        if not data.get("seen"):
            try:
                client.mark_seen(message_id)
                data["seen"] = True
            except api.MailApiError:
                pass
        self._sync(self.store, account, client)
        return data

    def delete_message(self, message_id: str) -> None:
        account, client = self._client()
        client.delete_message(message_id)
        self._sync(self.store, account, client)

    def attachment(self, message_id: str, attachment_id: str) -> tuple[str, bytes, str]:
        account, client = self._client()
        filename = "attachment"
        try:
            detail = client.get_message(message_id)
            for item in detail.get("attachments", []):
                if item.get("id") == attachment_id:
                    filename = item.get("filename") or filename
                    break
        except api.MailApiError:
            pass
        content_type, raw = client.download_attachment(message_id, attachment_id)
        self._sync(self.store, account, client)
        return content_type, raw, filename


class Handler(BaseHTTPRequestHandler):
    server_version = f"TheWholeBit/{__version__}"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------ primitives

    @property
    def backend(self) -> Backend:
        return self.server.backend  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("[web] " + (fmt % args) + "\n")

    def _send(
        self,
        status: int,
        payload: Any = None,
        content_type: str = "application/json; charset=utf-8",
        headers: dict[str, str] | None = None,
    ) -> None:
        if payload is None:
            body = b""
        elif isinstance(payload, (dict, list)):
            body = json.dumps(payload).encode("utf-8")
            content_type = "application/json; charset=utf-8"
        elif isinstance(payload, str):
            body = payload.encode("utf-8")
        else:
            body = bytes(payload)

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        if self.command in {"POST", "PUT", "PATCH"}:
            # The request body may not have been read; do not reuse this socket.
            self.close_connection = True
        try:
            self._send(status, {"error": message})
        except (BrokenPipeError, ConnectionResetError):
            # The browser navigated away or cancelled before reading the reply.
            pass

    def _json_body(self, max_bytes: int = MAX_BODY) -> dict[str, Any]:
        ctype = self.headers.get("Content-Type", "").lower()
        if "application/json" not in ctype:
            raise ApiProblem(415, "Send JSON with Content-Type: application/json.")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiProblem(400, "Invalid Content-Length.") from None
        if length > max_bytes:
            raise ApiProblem(413, "Request body is too large.")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiProblem(400, "Request body is not valid JSON.") from None
        if not isinstance(data, dict):
            raise ApiProblem(400, "Request body must be a JSON object.")
        return data

    def _check_request(self, changing: bool) -> None:
        host = self.headers.get("Host", "")
        hostname = urllib.parse.urlsplit("//" + host).hostname or ""
        bind_host = getattr(self.server, "bind_host", "127.0.0.1")
        wildcard = bind_host in {"0.0.0.0", "::", ""}
        if not wildcard and hostname not in {"127.0.0.1", "localhost", "::1", bind_host}:
            raise ApiProblem(403, "Unexpected Host header.")
        if changing:
            origin = self.headers.get("Origin")
            if origin and urllib.parse.urlsplit(origin).netloc != host:
                raise ApiProblem(403, "Cross-origin requests are not allowed.")

    # ---------------------------------------------------------------- serving

    def _serve_static(self, name: str) -> None:
        root = STATIC_DIR
        target = (root / name).resolve()
        if not target.is_file() or not target.is_relative_to(root):
            self._error(404, "Not found.")
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix in {".html", ".css", ".js"}:
            content_type += "; charset=utf-8"
        try:
            data = target.read_bytes()
        except OSError:
            self._error(500, "Could not read a static file.")
            return
        self._send(200, data, content_type)

    def _route(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query)
        parts = [part for part in path.split("/") if part]
        method = "GET" if self.command == "HEAD" else self.command

        if method in {"POST", "DELETE", "PATCH"}:
            self._check_request(changing=True)
        else:
            self._check_request(changing=False)

        if method == "GET":
            if path in {"/", "/index.html"}:
                return self._serve_static("index.html")
            if path.startswith("/static/"):
                return self._serve_static(path[len("/static/"):])
            if path == "/api/health":
                return self._send(200, {"ok": True, "version": __version__})
            if path == "/api/qr":
                params = {
                    key: values[0] if values else ""
                    for key, values in query.items()
                }
                raw, content_type, filename = self.backend.qr(params)
                disposition = "attachment" if query.get("download") else "inline"
                return self._send(
                    200,
                    raw,
                    content_type,
                    {
                        "Content-Disposition": (
                            f'{disposition}; filename="{filename}"'
                        )
                    },
                )
            if path == "/api/state":
                return self._send(200, self.backend.state())
            if path == "/api/vault":
                return self._send(200, self.backend.vault_status())
            if path == "/api/messages":
                try:
                    page = max(1, int(query.get("page", ["1"])[0]))
                except ValueError:
                    raise ApiProblem(400, "page must be a number.") from None
                return self._send(200, self.backend.messages(page))
            if len(parts) == 3 and parts[0] == "api" and parts[1] == "messages":
                return self._send(200, self.backend.message(parts[2]))
            if (
                len(parts) == 5
                and parts[0] == "api"
                and parts[1] == "messages"
                and parts[3] == "attachment"
            ):
                content_type, raw, filename = self.backend.attachment(parts[2], parts[4])
                ascii_name = re.sub(r"[^\w.\- ]", "_", filename).strip() or "attachment"
                encoded = urllib.parse.quote(filename, safe="")
                disposition = (
                    f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded}'
                )
                return self._send(
                    200,
                    raw,
                    content_type,
                    {"Content-Disposition": disposition},
                )
            if path.startswith("/api/"):
                raise ApiProblem(404, "Unknown endpoint.")
            return self._error(404, "Not found.")

        if method == "POST":
            if path == "/api/qr":
                raw, content_type, filename = self.backend.qr(
                    self._json_body(max_bytes=MAX_QR_BODY)
                )
                return self._send(
                    200,
                    raw,
                    content_type,
                    {"Content-Disposition": f'inline; filename="{filename}"'},
                )
            if path == "/api/accounts":
                return self._send(201, self.backend.create_account(self._json_body()))
            if path == "/api/accounts/select":
                return self._send(200, self.backend.select_account(self._json_body()))
            if path == "/api/accounts/delete":
                return self._send(200, self.backend.delete_account(self._json_body()))
            if path == "/api/vault/create":
                return self._send(201, self.backend.vault_create(self._json_body()))
            if path == "/api/vault/unlock":
                return self._send(200, self.backend.vault_unlock(self._json_body()))
            if path == "/api/vault/lock":
                return self._send(200, self.backend.vault_lock())
            if path == "/api/vault/entries":
                return self._send(201, self.backend.vault_add(self._json_body()))
            if path == "/api/vault/delete":
                return self._send(200, self.backend.vault_delete(self._json_body()))
            if path == "/api/vault/generate":
                return self._send(200, self.backend.vault_generate(self._json_body()))
            if path == "/api/vault/recovery/setup":
                return self._send(200, self.backend.vault_setup_recovery())
            if path == "/api/vault/recover":
                return self._send(200, self.backend.vault_recover(self._json_body()))
            raise ApiProblem(404, "Unknown endpoint.")

        if method == "DELETE":
            if len(parts) == 3 and parts[0] == "api" and parts[1] == "messages":
                self.backend.delete_message(parts[2])
                return self._send(204, None)
            raise ApiProblem(404, "Unknown endpoint.")

        raise ApiProblem(405, "Method not allowed.")

    # -------------------------------------------------------------- dispatch

    def _dispatch(self) -> None:
        try:
            self._route()
        except ApiProblem as exc:
            self._error(exc.status, exc.message)
        except VaultError as exc:
            self._error(400, str(exc))
        except api.MailApiError as exc:
            status = exc.status if exc.status and 400 <= exc.status < 600 else 502
            self._error(status, str(exc))
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:  # pragma: no cover - defensive
            self.log_message("unhandled error: %r", exc)
            self._error(500, "Something went wrong in the local server.")

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch()

    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch()

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch()

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch()


class TheWholeBitServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def run_server(store: AccountStore, host: str = "127.0.0.1", port: int = 8765) -> None:
    try:
        server = TheWholeBitServer((host, port), Handler)
    except OSError as exc:
        raise SystemExit(f"Could not start the web UI on {host}:{port}: {exc}") from exc
    server.backend = Backend(store)  # type: ignore[attr-defined]
    server.bind_host = host  # type: ignore[attr-defined]
    shown_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    print(f"The Whole Bit is running at http://{shown_host}:{server.server_port}")
    if host in {"0.0.0.0", "::"}:
        print("Warning: this server is reachable from your network. Use only on trusted networks.")
    if not store.accounts:
        print("No inbox yet - create one from the page.")
    print("Press Ctrl-C to stop.")
    try:
        server.serve_forever()
    finally:
        server.server_close()
