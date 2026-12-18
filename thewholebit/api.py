"""Disposable inbox clients for mail.tm, Catchmail, GrabMail and Guerrilla Mail.

The mail.tm/Catchmail/GrabMail APIs are JSON over HTTPS. Guerrilla Mail uses a
single action endpoint with a session token. Every provider is adapted to the
same small interface so the CLI and web UI do not need provider-specific code.

No API key is required for any of the public providers. Requests are throttled
and rate-limit replies are retried where the service documents the behaviour.
"""

from __future__ import annotations

import html as html_module
import json
import random
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

USER_AGENT = "thewholebit/0.6 (stdlib)"
PROVIDERS = {
    "mail.tm": "https://api.mail.tm",
    "catchmail": "https://api.catchmail.io",
    "grabmail": "https://grabmail.io/api/v1",
    "guerrillamail": "https://api.guerrillamail.com/ajax.php",
}
PROVIDER_LABELS = {
    "mail.tm": "mail.tm",
    "catchmail": "Catchmail",
    "grabmail": "GrabMail",
    "guerrillamail": "Guerrilla Mail",
}
DEFAULT_PROVIDER = "mail.tm"
CATCHMAIL_DOMAIN = "catchmail.io"

Transport = Callable[
    [str, str, dict[str, str], bytes | None, float],
    tuple[int, dict[str, str], bytes],
]

_ADJECTIVES = (
    "amber", "brisk", "calm", "clever", "cosmic", "crimson", "dusky", "eager",
    "fuzzy", "gentle", "golden", "happy", "hidden", "ivory", "jolly", "lunar",
    "mellow", "misty", "nimble", "noble", "olive", "polar", "quiet", "rapid",
    "rustic", "silver", "sunny", "swift", "tidy", "velvet", "witty", "zesty",
)
_NOUNS = (
    "otter", "falcon", "maple", "comet", "harbor", "willow", "pixel", "cedar",
    "raven", "meadow", "ember", "cobalt", "finch", "glacier", "hazel", "iris",
    "jasper", "kite", "lotus", "mango", "nectar", "onyx", "pebble", "quartz",
    "river", "sparrow", "tiger", "umber", "violet", "walnut", "yarrow", "zephyr",
)
_SENDER_RE = re.compile(r"^(.*?)\s*<([^>]+)>\s*$")


class MailApiError(Exception):
    """A friendly error raised for API, network or authentication failures."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail


def _default_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout: float,
) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read()
        except OSError:
            raw = b""
        return exc.code, dict(exc.headers or {}), raw
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise MailApiError(f"Could not reach the mail service: {reason}") from exc


def _detail_from_body(raw: bytes) -> str | None:
    if not raw:
        return None
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, UnicodeDecodeError):
        text = raw.decode("utf-8", "replace").strip()
        return text[:500] or None
    if isinstance(data, dict):
        for key in ("detail", "message", "description", "hydra:description"):
            value = data.get(key)
            if isinstance(value, str) and value:
                return value
        error = data.get("error")
        if isinstance(error, dict):
            for key in ("message", "detail", "description"):
                value = error.get(key)
                if isinstance(value, str) and value:
                    return value
    return None


def _friendly_error(status: int, detail: str | None) -> str:
    if status == 400:
        return "The mail service rejected the request." + (f" {detail}" if detail else "")
    if status == 401:
        return "The inbox token was rejected. Try creating a new inbox."
    if status == 403:
        return "The mail service refused access to this inbox."
    if status == 404:
        return "That message or inbox no longer exists."
    if status == 422:
        return "That address is already taken or is not valid."
    if status == 429:
        return "The mail service is rate limiting requests. Wait a moment and retry."
    if status >= 500:
        return "The mail service is having problems right now. Retry shortly."
    return f"Mail service error (HTTP {status})." + (f" {detail}" if detail else "")


def _retry_after_seconds(value: str | None) -> float | None:
    try:
        return max(0.0, float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _collection(data: Any) -> list[dict[str, Any]]:
    """Return a list of resources from either JSON-LD or plain JSON responses."""
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("hydra:member", "member", "items", "messages", "list"):
            members = data.get(key)
            if isinstance(members, list):
                return [item for item in members if isinstance(item, dict)]
    return []


def _sender(value: Any) -> dict[str, str]:
    if isinstance(value, dict):
        return {
            "name": str(value.get("name") or ""),
            "address": str(value.get("address") or ""),
        }
    if isinstance(value, str):
        return _sender_from_text(value)
    return {"name": "", "address": ""}


def _sender_from_text(value: Any) -> dict[str, str]:
    text = str(value or "").strip()
    if not text:
        return {"name": "", "address": ""}
    match = _SENDER_RE.match(text)
    if match:
        return {
            "name": match.group(1).strip().strip('"'),
            "address": match.group(2).strip(),
        }
    return {"name": "", "address": text}


def _recipients(value: Any) -> list[dict[str, str]]:
    if isinstance(value, list):
        return [_sender(item) for item in value]
    if isinstance(value, str):
        return [_sender_from_text(item) for item in value.split(",") if item.strip()]
    return []


def _iso_from_timestamp(value: Any) -> str | None:
    try:
        moment = float(value)
    except (TypeError, ValueError):
        return None
    try:
        return datetime.fromtimestamp(moment, timezone.utc).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def _unescape(value: Any) -> str:
    return html_module.unescape(str(value or ""))


def normalize_summary(message: dict[str, Any]) -> dict[str, Any]:
    """Convert a mail.tm message summary into the shape used by this app."""
    return {
        "id": str(message.get("id") or ""),
        "from": _sender(message.get("from")),
        "to": _recipients(message.get("to")),
        "subject": str(message.get("subject") or "(no subject)"),
        "intro": str(message.get("intro") or ""),
        "seen": bool(message.get("seen")),
        "hasAttachments": bool(message.get("hasAttachments")),
        "size": int(message.get("size") or 0),
        "createdAt": message.get("createdAt"),
    }


def normalize_message(message: dict[str, Any]) -> dict[str, Any]:
    """Convert a mail.tm message resource, joining multipart HTML parts."""
    data = normalize_summary(message)
    html = message.get("html")
    if isinstance(html, list):
        html = "\n".join(str(part) for part in html if part)
    elif not isinstance(html, str):
        html = ""
    attachments = []
    for item in message.get("attachments") or []:
        if not isinstance(item, dict):
            continue
        attachments.append(
            {
                "id": str(item.get("id") or ""),
                "filename": str(item.get("filename") or "attachment"),
                "contentType": str(item.get("contentType") or "application/octet-stream"),
                "size": int(item.get("size") or 0),
            }
        )
    data.update(
        {
            "text": str(message.get("text") or ""),
            "html": html,
            "attachments": attachments,
            "cc": _recipients(message.get("cc")),
        }
    )
    return data


def _normalize_catchmail_summary(message: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(message.get("id") or ""),
        "from": _sender_from_text(message.get("from")),
        "to": _recipients(message.get("mailbox") or message.get("to")),
        "subject": _unescape(message.get("subject")) or "(no subject)",
        "intro": _unescape(message.get("intro") or ""),
        "seen": bool(message.get("seen") or message.get("read") or message.get("is_read")),
        "hasAttachments": bool(message.get("attachments")),
        "size": int(message.get("size") or 0),
        "createdAt": message.get("date") or message.get("createdAt"),
    }


def _normalize_grabmail_summary(message: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(message.get("id") or ""),
        "from": _sender_from_text(message.get("from")),
        "to": _recipients(message.get("to")),
        "subject": _unescape(message.get("subject")) or "(no subject)",
        "intro": _unescape(message.get("intro") or message.get("excerpt") or ""),
        "seen": bool(message.get("seen")),
        "hasAttachments": bool(message.get("attachments")),
        "size": int(message.get("size") or message.get("size_bytes") or 0),
        "createdAt": message.get("date") or message.get("createdAt"),
    }


def _normalize_guerrilla_summary(message: dict[str, Any]) -> dict[str, Any]:
    attachments = message.get("mail_attachments") or []
    return {
        "id": str(message.get("mail_id") or ""),
        "from": _sender_from_text(message.get("mail_from")),
        "to": _recipients(message.get("mail_recipient")),
        "subject": _unescape(message.get("mail_subject")) or "(no subject)",
        "intro": _unescape(message.get("mail_excerpt") or ""),
        "seen": bool(int(message.get("mail_read") or 0)),
        "hasAttachments": bool(attachments or message.get("attached")),
        "size": int(message.get("size") or message.get("size_bytes") or 0),
        "createdAt": _iso_from_timestamp(message.get("mail_timestamp")),
    }


def pick_domain(domains: list[dict[str, Any]]) -> str:
    for domain in domains:
        name = domain.get("domain")
        if name and domain.get("isActive", True) and not domain.get("isPrivate", False):
            return str(name)
    raise MailApiError("The mail service has no public domains available right now.")


def random_local_part() -> str:
    return (
        random.choice(_ADJECTIVES)
        + "-"
        + random.choice(_NOUNS)
        + "-"
        + str(random.randint(1000, 9999))
    )


def sanitize_local_part(name: str) -> str:
    cleaned = "".join(
        char for char in name.strip().lower() if char.isascii() and (char.isalnum() or char in "._-")
    )
    cleaned = cleaned.strip("._-")[:64]
    if not cleaned:
        raise MailApiError("Enter a name using letters, numbers, dots, dashes or underscores.")
    return cleaned


def provider_details() -> list[dict[str, str]]:
    """Provider list for the browser dialog, in display order."""
    return [
        {"id": provider, "label": PROVIDER_LABELS[provider]}
        for provider in PROVIDERS
    ]


class MailClient:
    """Small wrapper around the mail.tm REST API."""

    def __init__(
        self,
        base_url: str = PROVIDERS[DEFAULT_PROVIDER],
        *,
        address: str | None = None,
        password: str | None = None,
        token: str | None = None,
        account_id: str | None = None,
        min_interval: float = 0.16,
        timeout: float = 25.0,
        transport: Transport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.address = address
        self.password = password
        self.token = token
        self.account_id = account_id
        self.min_interval = min_interval
        self.timeout = timeout
        self._transport = transport or _default_transport
        self._last_request = 0.0

    # ------------------------------------------------------------------ HTTP

    def _throttle(self) -> None:
        if self.min_interval <= 0:
            return
        wait = self.min_interval - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        auth: bool = False,
        raw: bool = False,
        retry_auth: bool = True,
    ) -> Any:
        if auth and not self.token:
            if self.password:
                self.login()
            else:
                raise MailApiError("This inbox has no saved credentials.", status=401)

        url = path if path.startswith("http") else self.base_url + path
        headers = {
            "Accept": "application/ld+json, application/json;q=0.9",
            "User-Agent": USER_AGENT,
        }
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        attempt = 0
        while True:
            self._throttle()
            status, response_headers, raw_body = self._transport(
                method, url, headers, payload, self.timeout
            )
            normalized_headers = {
                str(key).lower(): value for key, value in (response_headers or {}).items()
            }

            if status == 429 and attempt < 3:
                attempt += 1
                delay = _retry_after_seconds(normalized_headers.get("retry-after"))
                if delay is None:
                    delay = min(2.0, 0.5 * (2 ** attempt))
                time.sleep(delay)
                continue

            if status == 401 and auth and retry_auth and self.password:
                self.login()
                headers["Authorization"] = f"Bearer {self.token}"
                retry_auth = False
                continue

            if status >= 400:
                detail = _detail_from_body(raw_body)
                raise MailApiError(
                    _friendly_error(status, detail), status=status, detail=detail
                )

            if raw:
                return status, normalized_headers, raw_body
            if not raw_body:
                return None
            try:
                return json.loads(raw_body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return None

    # ------------------------------------------------------------- endpoints

    def login(self) -> dict[str, Any]:
        if not self.address or not self.password:
            raise MailApiError("Address and password are required to log in.", status=401)
        data = self._request(
            "POST",
            "/token",
            body={"address": self.address, "password": self.password},
        ) or {}
        token = data.get("token")
        if not token:
            raise MailApiError("The mail service did not return an access token.", status=401)
        self.token = str(token)
        if data.get("id"):
            self.account_id = str(data["id"])
        return data

    def get_domains(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/domains") or []
        return _collection(data)

    def register(self, address: str, password: str) -> dict[str, Any]:
        account = self._request(
            "POST", "/accounts", body={"address": address, "password": password}
        ) or {}
        self.address = address
        self.password = password
        self.account_id = str(account.get("id") or "") or None
        self.login()
        return account

    def me(self) -> dict[str, Any]:
        return self._request("GET", "/me", auth=True) or {}

    def list_messages(self, page: int = 1) -> dict[str, Any]:
        page = max(1, int(page))
        data = self._request("GET", f"/messages?page={page}", auth=True) or {}
        items = _collection(data)
        total = len(items)
        if isinstance(data, dict):
            try:
                total = int(data.get("hydra:totalItems") or total)
            except (TypeError, ValueError):
                total = len(items)
        return {
            "items": [normalize_summary(item) for item in items],
            "total": total,
            "page": page,
            "hasNext": page * 30 < total,
        }

    def get_message(self, message_id: str) -> dict[str, Any]:
        data = self._request("GET", f"/messages/{message_id}", auth=True) or {}
        if not isinstance(data, dict):
            raise MailApiError("The mail service returned an unexpected message.", status=502)
        return normalize_message(data)

    def mark_seen(self, message_id: str, seen: bool = True) -> None:
        self._request(
            "PATCH", f"/messages/{message_id}", body={"seen": seen}, auth=True
        )

    def delete_message(self, message_id: str) -> None:
        self._request("DELETE", f"/messages/{message_id}", auth=True, raw=True)

    def delete_account(self) -> None:
        if not self.account_id:
            self.me()
        self._request("DELETE", f"/accounts/{self.account_id}", auth=True, raw=True)

    def get_source(self, message_id: str) -> dict[str, Any]:
        return self._request("GET", f"/sources/{message_id}", auth=True) or {}

    def download_attachment(
        self, message_id: str, attachment_id: str
    ) -> tuple[str, bytes]:
        _, headers, raw = self._request(
            "GET",
            f"/messages/{message_id}/attachment/{attachment_id}",
            auth=True,
            raw=True,
        )
        content_type = headers.get("content-type", "application/octet-stream")
        return content_type, raw


class JsonClient:
    """Shared JSON HTTP plumbing for the keyless public providers."""

    def __init__(
        self,
        base_url: str,
        *,
        min_interval: float = 1.0,
        timeout: float = 25.0,
        transport: Transport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.min_interval = min_interval
        self.timeout = timeout
        self._transport = transport or _default_transport
        self._last_request = 0.0
        self.cookies: dict[str, str] = {}

    def _throttle(self) -> None:
        if self.min_interval <= 0:
            return
        wait = self.min_interval - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _remember_cookies(self, response_headers: dict[str, Any]) -> None:
        raw = ""
        for key, value in (response_headers or {}).items():
            if str(key).lower() == "set-cookie":
                raw += " " + str(value)
        if not raw:
            return
        for name, value in re.findall(r"([A-Za-z0-9_]+)=([^;,\s]+)", raw):
            if name in {"PHPSESSID", "SUBSCR"}:
                self.cookies[name] = value

    def _request(
        self,
        method: str,
        path: str = "",
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        raw: bool = False,
    ) -> Any:
        url = path if path.startswith("http") else self.base_url + path
        if params:
            query = urllib.parse.urlencode(params, doseq=True)
            if query:
                url += ("&" if "?" in url else "?") + query
        headers = {
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        if self.cookies:
            headers["Cookie"] = "; ".join(
                f"{name}={value}" for name, value in self.cookies.items()
            )
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        attempt = 0
        while True:
            self._throttle()
            status, response_headers, raw_body = self._transport(
                method, url, headers, payload, self.timeout
            )
            normalized_headers = {
                str(key).lower(): value for key, value in (response_headers or {}).items()
            }
            self._remember_cookies(response_headers)

            if status == 429 and attempt < 3:
                attempt += 1
                delay = _retry_after_seconds(normalized_headers.get("retry-after"))
                if delay is None:
                    delay = min(2.0, 0.5 * (2 ** attempt))
                time.sleep(delay)
                continue

            if status >= 400:
                detail = _detail_from_body(raw_body)
                raise MailApiError(
                    _friendly_error(status, detail), status=status, detail=detail
                )

            if raw:
                return status, normalized_headers, raw_body
            if not raw_body:
                return None
            try:
                return json.loads(raw_body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return None


class CatchmailClient(JsonClient):
    """Catchmail mailbox API: no registration, any address at the domain works."""

    def __init__(
        self,
        address: str | None = None,
        *,
        min_interval: float = 1.0,
        timeout: float = 25.0,
        transport: Transport | None = None,
    ) -> None:
        super().__init__(
            PROVIDERS["catchmail"],
            min_interval=min_interval,
            timeout=timeout,
            transport=transport,
        )
        self.address = address
        self.password = ""
        self.token = None

    def login(self) -> dict[str, Any]:
        return {}

    def get_domains(self) -> list[dict[str, Any]]:
        return [{"domain": CATCHMAIL_DOMAIN, "isActive": True}]

    def register(self, address: str, password: str = "") -> dict[str, Any]:
        self.address = address
        return {"id": address, "address": address}

    def list_messages(self, page: int = 1) -> dict[str, Any]:
        if not self.address:
            raise MailApiError("This inbox has no address.", status=400)
        page = max(1, int(page))
        data = self._request(
            "GET",
            "/api/v1/mailbox",
            params={"address": self.address, "page": page, "page_size": 30},
        ) or {}
        items = _collection(data)
        try:
            total = int(data.get("total") or len(items))
        except (TypeError, ValueError):
            total = len(items)
        return {
            "items": [_normalize_catchmail_summary(item) for item in items],
            "total": total,
            "page": page,
            "hasNext": page * 30 < total,
        }

    def get_message(self, message_id: str) -> dict[str, Any]:
        if not self.address:
            raise MailApiError("This inbox has no address.", status=400)
        data = self._request(
            "GET",
            f"/api/v1/message/{urllib.parse.quote(message_id, safe='')}",
            params={"mailbox": self.address},
        ) or {}
        if not isinstance(data, dict):
            raise MailApiError("The mail service returned an unexpected message.", status=502)
        raw_body = data.get("body")
        body = raw_body if isinstance(raw_body, dict) else {}
        attachments = []
        for item in data.get("attachments") or []:
            if not isinstance(item, dict):
                continue
            attachments.append(
                {
                    "id": str(item.get("id") or ""),
                    "filename": str(item.get("filename") or "attachment"),
                    "contentType": str(item.get("content_type") or "application/octet-stream"),
                    "size": int(item.get("size") or 0),
                }
            )
        normalized = _normalize_catchmail_summary(data)
        normalized.update(
            {
                "text": str(body.get("text") or data.get("text") or ""),
                "html": str(body.get("html") or data.get("html") or ""),
                "attachments": attachments,
                "cc": _recipients(data.get("cc")),
            }
        )
        return normalized

    def mark_seen(self, message_id: str, seen: bool = True) -> None:
        return None

    def delete_message(self, message_id: str) -> None:
        if not self.address:
            raise MailApiError("This inbox has no address.", status=400)
        self._request(
            "DELETE",
            f"/api/v1/message/{urllib.parse.quote(message_id, safe='')}",
            params={"mailbox": self.address},
        )

    def delete_account(self) -> None:
        return None

    def get_source(self, message_id: str) -> dict[str, Any]:
        return self.get_message(message_id)

    def download_attachment(
        self, message_id: str, attachment_id: str
    ) -> tuple[str, bytes]:
        if not self.address:
            raise MailApiError("This inbox has no address.", status=400)
        _, headers, raw = self._request(
            "GET",
            f"/api/v1/attachment/{urllib.parse.quote(message_id, safe='')}/"
            f"{urllib.parse.quote(attachment_id, safe='')}",
            params={"mailbox": self.address},
            raw=True,
        )
        content_type = headers.get("content-type", "application/octet-stream")
        return content_type, raw


class GrabMailClient(JsonClient):
    """GrabMail mailbox API: keyless on its public domains."""

    def __init__(
        self,
        address: str | None = None,
        *,
        min_interval: float = 1.0,
        timeout: float = 25.0,
        transport: Transport | None = None,
    ) -> None:
        super().__init__(
            PROVIDERS["grabmail"],
            min_interval=min_interval,
            timeout=timeout,
            transport=transport,
        )
        self.address = address
        self.password = ""
        self.token = None

    def login(self) -> dict[str, Any]:
        return {}

    def get_domains(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/domains") or {}
        names = data.get("public") if isinstance(data, dict) else data
        if not isinstance(names, list):
            return []
        return [{"domain": str(name), "isActive": True} for name in names if name]

    def register(self, address: str, password: str = "") -> dict[str, Any]:
        self.address = address
        return {"id": address, "address": address}

    def list_messages(self, page: int = 1) -> dict[str, Any]:
        if not self.address:
            raise MailApiError("This inbox has no address.", status=400)
        page = max(1, int(page))
        params: dict[str, Any] = {"address": self.address, "limit": 30}
        data = self._request("GET", "/mailbox", params=params) or {}
        for _ in range(1, page):
            cursor = data.get("next") if isinstance(data, dict) else None
            if not cursor:
                break
            data = self._request(
                "GET", "/mailbox", params={"address": self.address, "limit": 30, "before": cursor}
            ) or {}
        items = _collection(data)
        return {
            "items": [_normalize_grabmail_summary(item) for item in items],
            "total": len(items),
            "page": page,
            "hasNext": bool(isinstance(data, dict) and data.get("next")),
        }

    def get_message(self, message_id: str) -> dict[str, Any]:
        if not self.address:
            raise MailApiError("This inbox has no address.", status=400)
        data = self._request(
            "GET",
            f"/message/{urllib.parse.quote(message_id, safe='')}",
            params={"mailbox": self.address},
        ) or {}
        if not isinstance(data, dict):
            raise MailApiError("The mail service returned an unexpected message.", status=502)
        attachments = []
        for item in data.get("attachments") or []:
            if not isinstance(item, dict):
                continue
            attachments.append(
                {
                    "id": str(item.get("id") or item.get("filename") or ""),
                    "filename": str(item.get("filename") or "attachment"),
                    "contentType": str(
                        item.get("content_type") or item.get("contentType")
                        or "application/octet-stream"
                    ),
                    "size": int(item.get("size") or 0),
                }
            )
        normalized = _normalize_grabmail_summary(data)
        html = data.get("html")
        normalized.update(
            {
                "text": str(data.get("text") or ""),
                "html": str(html) if isinstance(html, str) else "",
                "attachments": attachments,
                "cc": _recipients(data.get("cc")),
            }
        )
        return normalized

    def mark_seen(self, message_id: str, seen: bool = True) -> None:
        return None

    def delete_message(self, message_id: str) -> None:
        if not self.address:
            raise MailApiError("This inbox has no address.", status=400)
        self._request(
            "DELETE",
            f"/message/{urllib.parse.quote(message_id, safe='')}",
            params={"mailbox": self.address},
        )

    def delete_account(self) -> None:
        return None

    def get_source(self, message_id: str) -> dict[str, Any]:
        return self.get_message(message_id)

    def download_attachment(
        self, message_id: str, attachment_id: str
    ) -> tuple[str, bytes]:
        if not self.address:
            raise MailApiError("This inbox has no address.", status=400)
        _, headers, raw = self._request(
            "GET",
            f"/attachment/{urllib.parse.quote(attachment_id, safe='')}",
            params={"mailbox": self.address},
            raw=True,
        )
        content_type = headers.get("content-type", "application/octet-stream")
        return content_type, raw


class GuerrillaMailClient(JsonClient):
    """Guerrilla Mail's action endpoint with a persisted session token."""

    def __init__(
        self,
        address: str | None = None,
        *,
        token: str | None = None,
        min_interval: float = 0.5,
        timeout: float = 25.0,
        transport: Transport | None = None,
    ) -> None:
        super().__init__(
            PROVIDERS["guerrillamail"],
            min_interval=min_interval,
            timeout=timeout,
            transport=transport,
        )
        self.address = address
        self.password = ""
        self.token = token

    def _call(self, function: str, **params: Any) -> dict[str, Any]:
        query: dict[str, Any] = {
            "f": function,
            "ip": "127.0.0.1",
            "agent": USER_AGENT,
        }
        if self.token:
            query["sid_token"] = self.token
        query.update(params)
        data = self._request("GET", "", params=query) or {}
        if not isinstance(data, dict):
            return {}
        token = data.get("sid_token")
        if token:
            self.token = str(token)
        return data

    def _local_part(self) -> str:
        return (self.address or "").split("@", 1)[0]

    def get_email_address(self) -> dict[str, Any]:
        return self._call("get_email_address", lang="en")

    def set_email_user(self, name: str) -> dict[str, Any]:
        return self._call("set_email_user", email_user=name, lang="en")

    def login(self) -> dict[str, Any]:
        if not self.address:
            data = self.get_email_address()
            self.address = str(data.get("email_addr") or "") or None
            return data
        data = self.set_email_user(self._local_part())
        returned = str(data.get("email_addr") or "")
        if returned:
            self.address = returned
        return data

    def _refresh_session(self) -> None:
        if not self.token:
            self.login()

    def list_messages(self, page: int = 1) -> dict[str, Any]:
        self._refresh_session()
        page = max(1, int(page))
        offset = (page - 1) * 20
        params = {"seq": 0} if page == 1 else {"offset": offset}
        function = "check_email" if page == 1 else "get_email_list"
        data = self._call(function, **params)
        returned = str(data.get("email_addr") or "")
        if returned and self.address and returned.lower() != self.address.lower():
            # The old session expired; re-claim the saved address and retry.
            self.login()
            data = self._call(function, **params)
        items = _collection(data)
        try:
            total = int(data.get("count") or len(items))
        except (TypeError, ValueError):
            total = len(items)
        total = max(total, len(items))
        return {
            "items": [_normalize_guerrilla_summary(item) for item in items],
            "total": total,
            "page": page,
            "hasNext": page * 20 < total,
        }

    def get_message(self, message_id: str) -> dict[str, Any]:
        self._refresh_session()
        data = self._call("fetch_email", email_id=message_id)
        if not isinstance(data, dict) or not data.get("mail_id"):
            raise MailApiError("The mail service returned an unexpected message.", status=502)
        attachments = []
        for item in data.get("mail_attachments") or []:
            if not isinstance(item, dict):
                continue
            attachments.append(
                {
                    "id": str(item.get("name") or item.get("id") or ""),
                    "filename": str(item.get("name") or item.get("filename") or "attachment"),
                    "contentType": str(item.get("type") or "application/octet-stream"),
                    "size": int(item.get("size") or 0),
                }
            )
        body = str(data.get("mail_body") or "")
        content_type = str(data.get("content_type") or "")
        is_html = "html" in content_type.lower() or bool(re.search(r"<[a-z][\s\S]*>", body, re.I))
        normalized = _normalize_guerrilla_summary(data)
        normalized.update(
            {
                "text": str(data.get("mail_body_plain") or ("" if is_html else body)),
                "html": body if is_html else "",
                "attachments": attachments,
                "cc": [],
            }
        )
        return normalized

    def mark_seen(self, message_id: str, seen: bool = True) -> None:
        # fetch_email marks the message as read on Guerrilla Mail.
        return None

    def delete_message(self, message_id: str) -> None:
        self._refresh_session()
        self._call("del_email", **{"email_ids[]": [message_id]})

    def delete_account(self) -> None:
        self._refresh_session()
        self._call("forget_me", email_addr=self.address or "")

    def get_source(self, message_id: str) -> dict[str, Any]:
        return self.get_message(message_id)

    def download_attachment(
        self, message_id: str, attachment_id: str
    ) -> tuple[str, bytes]:
        self._refresh_session()
        _, headers, raw = self._request(
            "GET",
            "",
            params={
                "f": "fetch_attachment",
                "ip": "127.0.0.1",
                "agent": USER_AGENT,
                "sid_token": self.token,
                "email_id": message_id,
                "file_name": attachment_id,
            },
            raw=True,
        )
        content_type = headers.get("content-type", "application/octet-stream")
        return content_type, raw


def _create_mail_tm(name: str | None, transport: Transport | None) -> dict[str, Any]:
    client = MailClient(
        PROVIDERS["mail.tm"],
        min_interval=0.0 if transport else 0.16,
        transport=transport,
    )
    domains = client.get_domains()
    domain = pick_domain(domains)
    local_part = sanitize_local_part(name) if name else random_local_part()
    password = secrets.token_urlsafe(12)

    account: dict[str, Any] = {}
    for attempt in range(5):
        address = f"{local_part}@{domain}"
        try:
            account = client.register(address, password)
            break
        except MailApiError as exc:
            if exc.status == 422 and not name and attempt < 4:
                local_part = random_local_part()
                continue
            if exc.status == 422:
                raise MailApiError(
                    f"The address {address} is already taken. Try a different name.",
                    status=422,
                    detail=exc.detail,
                ) from exc
            raise

    if not account:
        raise MailApiError("Could not create an inbox. Try again.")

    return {
        "id": str(account.get("id") or client.account_id or ""),
        "address": client.address or f"{local_part}@{domain}",
        "password": password,
        "provider": "mail.tm",
        "token": client.token,
        "createdAt": account.get("createdAt")
        or datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def _create_catchmail(name: str | None, transport: Transport | None) -> dict[str, Any]:
    local_part = sanitize_local_part(name) if name else random_local_part()
    address = f"{local_part}@{CATCHMAIL_DOMAIN}"
    return {
        "id": address,
        "address": address,
        "password": "",
        "provider": "catchmail",
        "token": None,
        "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def _create_grabmail(name: str | None, transport: Transport | None) -> dict[str, Any]:
    client = GrabMailClient(
        min_interval=0.0 if transport else 1.0,
        transport=transport,
    )
    domains = client.get_domains()
    domain = pick_domain(domains)
    local_part = sanitize_local_part(name) if name else random_local_part()
    return {
        "id": f"{local_part}@{domain}",
        "address": f"{local_part}@{domain}",
        "password": "",
        "provider": "grabmail",
        "token": None,
        "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def _create_guerrillamail(name: str | None, transport: Transport | None) -> dict[str, Any]:
    client = GuerrillaMailClient(
        min_interval=0.0 if transport else 0.5,
        transport=transport,
    )
    data = client.get_email_address()
    if name:
        data = client.set_email_user(sanitize_local_part(name))
    address = str(data.get("email_addr") or client.address or "")
    if not address:
        raise MailApiError("Guerrilla Mail did not return an inbox address.", status=502)
    created = _iso_from_timestamp(data.get("email_timestamp")) or datetime.now(
        timezone.utc
    ).isoformat(timespec="seconds")
    return {
        "id": str(data.get("email_timestamp") or address),
        "address": address,
        "password": "",
        "provider": "guerrillamail",
        "token": client.token,
        "createdAt": created,
    }


def create_inbox(
    provider: str = DEFAULT_PROVIDER,
    *,
    name: str | None = None,
    transport: Transport | None = None,
) -> dict[str, Any]:
    """Create a disposable inbox and return a persistable account record."""
    if provider not in PROVIDERS:
        raise MailApiError(
            f"Unknown provider {provider!r}. Choose "
            + ", ".join(PROVIDER_LABELS.values())
            + "."
        )
    if provider == "mail.tm":
        return _create_mail_tm(name, transport)
    if provider == "catchmail":
        return _create_catchmail(name, transport)
    if provider == "grabmail":
        return _create_grabmail(name, transport)
    return _create_guerrillamail(name, transport)


def client_for_account(account: dict[str, Any]) -> Any:
    provider = str(account.get("provider") or DEFAULT_PROVIDER)
    address = account.get("address")
    if provider == "catchmail":
        return CatchmailClient(str(address or ""))
    if provider == "grabmail":
        return GrabMailClient(str(address or ""))
    if provider == "guerrillamail":
        return GuerrillaMailClient(
            str(address or ""),
            token=account.get("token"),
        )
    return MailClient(
        PROVIDERS.get(provider, PROVIDERS[DEFAULT_PROVIDER]),
        address=address,
        password=account.get("password"),
        token=account.get("token"),
        account_id=account.get("id"),
    )
