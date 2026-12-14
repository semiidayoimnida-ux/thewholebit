"""Local, private storage for disposable inbox credentials."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

APP_DIR = "thewholebit"
_FILE_NAME = "accounts.json"
_VERSION = 1


def data_dir() -> Path:
    """Return the per-user data directory for the current platform.

    ``THEWHOLEBIT_DATA_DIR`` always wins. Otherwise the native location is
    used: ``%LOCALAPPDATA%`` on Windows, ``~/Library/Application Support`` on
    macOS, and the XDG data directory on Linux/BSD.
    """
    override = os.environ.get("THEWHOLEBIT_DATA_DIR")
    if override:
        return Path(override).expanduser()

    base = os.environ.get("XDG_DATA_HOME")
    if base:
        return Path(base).expanduser() / APP_DIR

    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local).expanduser() / APP_DIR
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR

    return Path.home() / ".local" / "share" / APP_DIR


class AccountStore:
    """Tiny JSON store; writes atomically with owner-only permissions."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else data_dir() / _FILE_NAME
        self._lock = threading.RLock()
        self._data: dict[str, Any] = {"version": _VERSION, "default": None, "accounts": []}
        self.load()

    # --------------------------------------------------------------- helpers

    def load(self) -> None:
        with self._lock:
            try:
                raw = self.path.read_text(encoding="utf-8")
                try:
                    os.chmod(self.path, 0o600)
                except OSError:
                    pass
            except FileNotFoundError:
                self._data = {"version": _VERSION, "default": None, "accounts": []}
                return
            except OSError as exc:
                raise RuntimeError(f"Could not read {self.path}: {exc}") from exc
            try:
                data = json.loads(raw)
            except ValueError as exc:
                raise RuntimeError(
                    f"{self.path} is not valid JSON. Move it aside and try again."
                ) from exc
            if not isinstance(data, dict):
                data = {}
            accounts = [a for a in data.get("accounts", []) if isinstance(a, dict)]
            self._data = {
                "version": _VERSION,
                "default": data.get("default"),
                "accounts": accounts,
            }

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                os.chmod(self.path.parent, 0o700)
            except OSError:
                pass
            payload = json.dumps(self._data, indent=2, sort_keys=True) + "\n"
            fd, temp_name = tempfile.mkstemp(
                prefix=".accounts-", suffix=".tmp", dir=str(self.path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                os.chmod(temp_name, 0o600)
                os.replace(temp_name, self.path)
            except BaseException:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise

    # ------------------------------------------------------------- accounts

    @property
    def accounts(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(account) for account in self._data["accounts"]]

    @property
    def default_address(self) -> str | None:
        with self._lock:
            return self._data.get("default")

    def find(self, address: str) -> dict[str, Any] | None:
        with self._lock:
            for account in self._data["accounts"]:
                if str(account.get("address", "")).lower() == address.lower():
                    return dict(account)
        return None

    def get(self, address: str | None = None) -> dict[str, Any] | None:
        """Return an account by address, or the default account."""
        if address:
            return self.find(address)
        with self._lock:
            default = self._data.get("default")
            for account in self._data["accounts"]:
                if account.get("address") == default:
                    return dict(account)
            if self._data["accounts"]:
                return dict(self._data["accounts"][0])
        return None

    def add(self, account: dict[str, Any], *, make_default: bool = True) -> None:
        with self._lock:
            record = dict(account)
            address = str(record.get("address") or "")
            if not address:
                raise ValueError("Account needs an address")
            self._data["accounts"] = [
                item
                for item in self._data["accounts"]
                if str(item.get("address", "")).lower() != address.lower()
            ]
            self._data["accounts"].insert(0, record)
            if make_default or not self._data.get("default"):
                self._data["default"] = address
            self.save()

    def update(self, address: str, **fields: Any) -> dict[str, Any] | None:
        with self._lock:
            for account in self._data["accounts"]:
                if str(account.get("address", "")).lower() == address.lower():
                    account.update(fields)
                    self.save()
                    return dict(account)
        return None

    def set_default(self, address: str) -> dict[str, Any] | None:
        account = self.find(address)
        if account is None:
            return None
        with self._lock:
            self._data["default"] = account["address"]
            self.save()
        return account

    def remove(self, address: str) -> bool:
        with self._lock:
            before = len(self._data["accounts"])
            self._data["accounts"] = [
                item
                for item in self._data["accounts"]
                if str(item.get("address", "")).lower() != address.lower()
            ]
            if len(self._data["accounts"]) == before:
                return False
            if self._data.get("default") == address:
                self._data["default"] = (
                    self._data["accounts"][0]["address"] if self._data["accounts"] else None
                )
            self.save()
            return True

    def public_accounts(self) -> list[dict[str, Any]]:
        """Account list safe to send to a browser (no passwords or tokens)."""
        with self._lock:
            return [
                {
                    "id": account.get("id"),
                    "address": account.get("address"),
                    "provider": account.get("provider", "mail.tm"),
                    "createdAt": account.get("createdAt"),
                }
                for account in self._data["accounts"]
            ]

    def public_default(self) -> dict[str, Any] | None:
        account = self.get()
        if not account:
            return None
        return {
            "id": account.get("id"),
            "address": account.get("address"),
            "provider": account.get("provider", "mail.tm"),
            "createdAt": account.get("createdAt"),
        }
