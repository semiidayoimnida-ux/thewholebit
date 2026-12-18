"""Encrypted local password vault.

Passwords are encrypted with AES-256-GCM. The key is derived from a master
password with scrypt and only kept in memory while the vault is unlocked. The
master password itself is never written to disk. A one-time recovery key wraps
the same encryption key under a separate scrypt-derived key, so a forgotten
master password can be replaced without losing the vault.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import math
import os
import secrets
import string
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:  # pragma: no cover - exercised by the environment, not unit tests
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:  # pragma: no cover
    AESGCM = None  # type: ignore[assignment]

FILE_NAME = "vault.json"
VERSION = 1

KDF_N = 2 ** 15
KDF_R = 8
KDF_P = 1
KEY_BYTES = 32
SALT_BYTES = 16
NONCE_BYTES = 12
VERIFIER = b"thewholebit-vault-v1"
RECOVERY_AAD = b"recovery"
RECOVERY_BYTES = 20
RECOVERY_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"

MIN_MASTER_LENGTH = 8
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
DEFAULT_PASSWORD_LENGTH = 16
MAX_USERNAME = 200
MAX_PASSWORD = 512

UPPER = string.ascii_uppercase
LOWER = string.ascii_lowercase
DIGITS = string.digits
SYMBOLS = "!@#$%^&*()-_=+[]{};:,.?/~"

INSTALL_HINT = (
    "Password encryption needs the cryptography package. Install it with:\n"
    "  python3 -m pip install -r requirements.txt"
)


class VaultError(Exception):
    """A friendly error raised for vault, crypto or validation problems."""


def crypto_available() -> bool:
    return AESGCM is not None


def _require_crypto() -> None:
    if AESGCM is None:
        raise VaultError(INSTALL_HINT)


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _unb64(value: Any, label: str) -> bytes:
    try:
        return base64.b64decode(str(value), validate=True)
    except (binascii.Error, ValueError):
        raise VaultError(f"The vault file has invalid {label} data.") from None


def _encrypt(key: bytes, plaintext: bytes, aad: bytes) -> str:
    _require_crypto()
    assert AESGCM is not None
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
    return _b64(nonce + ciphertext)


def _decrypt(
    key: bytes,
    encoded: Any,
    aad: bytes,
    error: str = "Wrong master password, or the vault file is damaged.",
) -> bytes:
    _require_crypto()
    assert AESGCM is not None
    raw = _unb64(encoded, "encrypted")
    if len(raw) <= NONCE_BYTES:
        raise VaultError("The vault file is damaged.")
    nonce, ciphertext = raw[:NONCE_BYTES], raw[NONCE_BYTES:]
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, aad)
    except Exception:
        raise VaultError(error) from None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _derive(password: str, salt: bytes, kdf: dict[str, Any]) -> bytes:
    try:
        n = int(kdf.get("n", KDF_N))
        r = int(kdf.get("r", KDF_R))
        p = int(kdf.get("p", KDF_P))
        dklen = int(kdf.get("dklen", KEY_BYTES))
    except (TypeError, ValueError):
        raise VaultError("The vault file has invalid KDF settings.") from None
    if not (2 ** 12 <= n <= 2 ** 16) or not (1 <= r <= 32) or not (1 <= p <= 16):
        raise VaultError("The vault file has invalid KDF settings.")
    if not 16 <= dklen <= 64:
        raise VaultError("The vault file has invalid KDF settings.")
    try:
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=dklen,
            maxmem=128 * 1024 * 1024,
        )
    except (ValueError, MemoryError) as exc:
        raise VaultError(f"Could not derive the encryption key: {exc}") from None


def _format_recovery_code(raw: bytes) -> str:
    encoded = base64.b32encode(raw).decode("ascii").rstrip("=")
    return "-".join(encoded[index:index + 4] for index in range(0, len(encoded), 4))


def _normalise_recovery_code(value: Any) -> str:
    text = "".join(
        character
        for character in str(value or "").upper()
        if character.isalnum()
    )
    # Common look-alikes: the base32 alphabet has no 0, 1 or 8.
    text = text.translate(str.maketrans({"0": "O", "1": "I", "8": "B"}))
    if len(text) != 32 or any(character not in RECOVERY_ALPHABET for character in text):
        raise VaultError(
            "That recovery key is not valid. Use the 8 groups of 4 characters."
        )
    try:
        raw = base64.b32decode(text, casefold=True)
    except (binascii.Error, ValueError):
        raise VaultError("That recovery key is not valid.") from None
    if len(raw) != RECOVERY_BYTES:
        raise VaultError("That recovery key is not valid.")
    return text


def _wrap_key(kek: bytes, key: bytes) -> str:
    return _encrypt(kek, key, RECOVERY_AAD)


def _unwrap_key(kek: bytes, encoded: Any) -> bytes:
    key = _decrypt(
        kek,
        encoded,
        RECOVERY_AAD,
        "Wrong recovery key, or the vault file is damaged.",
    )
    if len(key) != KEY_BYTES:
        raise VaultError("The vault file is damaged.")
    return key


def _new_recovery(master_key: bytes) -> tuple[dict[str, Any], str]:
    raw = secrets.token_bytes(RECOVERY_BYTES)
    code = _format_recovery_code(raw)
    normalised = _normalise_recovery_code(code)
    salt = secrets.token_bytes(SALT_BYTES)
    kdf = {
        "name": "scrypt",
        "salt": _b64(salt),
        "n": KDF_N,
        "r": KDF_R,
        "p": KDF_P,
        "dklen": KEY_BYTES,
    }
    recovery_key = _derive(normalised, salt, kdf)
    block = {
        "kdf": kdf,
        "wrappedKey": _wrap_key(recovery_key, master_key),
        "createdAt": _now(),
    }
    return block, code


def password_strength(password: str) -> dict[str, Any]:
    """Return a label, score and estimated entropy for a password."""
    if not password:
        return {"label": "Weak", "score": 0, "entropy": 0.0}
    pool = 0
    if any(character.islower() for character in password):
        pool += 26
    if any(character.isupper() for character in password):
        pool += 26
    if any(character.isdigit() for character in password):
        pool += 10
    if any(character in SYMBOLS for character in password):
        pool += len(set(SYMBOLS))
    if pool == 0:
        pool = 32
    entropy = len(password) * math.log2(pool)
    if entropy >= 90:
        label, score = "Very strong", 4
    elif entropy >= 70:
        label, score = "Strong", 3
    elif entropy >= 50:
        label, score = "Medium", 2
    else:
        label, score = "Weak", 1
    return {"label": label, "score": score, "entropy": round(entropy, 1)}


def generate_password(
    length: int | str = DEFAULT_PASSWORD_LENGTH,
    *,
    upper: bool = True,
    lower: bool = True,
    digits: bool = True,
    symbols: bool = True,
) -> dict[str, Any]:
    """Generate a password with at least one character from each chosen set."""
    try:
        size = int(length)
    except (TypeError, ValueError):
        raise VaultError("Password length must be a number.") from None
    if not MIN_PASSWORD_LENGTH <= size <= MAX_PASSWORD_LENGTH:
        raise VaultError(
            f"Password length must be between {MIN_PASSWORD_LENGTH} and "
            f"{MAX_PASSWORD_LENGTH}."
        )

    groups = []
    if upper:
        groups.append(UPPER)
    if lower:
        groups.append(LOWER)
    if digits:
        groups.append(DIGITS)
    if symbols:
        groups.append(SYMBOLS)
    if not groups:
        raise VaultError("Choose at least one character set.")

    pool = "".join(groups)
    characters = [secrets.choice(group) for group in groups]
    while len(characters) < size:
        characters.append(secrets.choice(pool))
    secrets.SystemRandom().shuffle(characters)
    value = "".join(characters)
    return {
        "password": value,
        "length": size,
        "pool": len(pool),
        "strength": password_strength(value),
    }


class Vault:
    """A JSON file whose entries are encrypted as one authenticated blob."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else Path.cwd() / FILE_NAME
        self._lock = threading.RLock()
        self._key: bytes | None = None
        self._entries: list[dict[str, str]] = []
        self._header: dict[str, Any] | None = None

    # ------------------------------------------------------------------ state

    def status(self) -> dict[str, Any]:
        with self._lock:
            unlocked = self._key is not None
            entries = [self._public_entry(entry) for entry in self._entries] if unlocked else []
            if unlocked:
                recovery = bool(self._header and self._header.get("recovery"))
            else:
                recovery = self._has_recovery()
            return {
                "initialized": self.path.is_file(),
                "unlocked": unlocked,
                "crypto": crypto_available(),
                "recovery": recovery,
                "entries": entries,
            }

    def _has_recovery(self) -> bool:
        try:
            header = self._read_file()
        except VaultError:
            return False
        return isinstance(header.get("recovery"), dict)

    def lock(self) -> dict[str, Any]:
        with self._lock:
            self._key = None
            self._entries = []
            self._header = None
            return self.status()

    # ------------------------------------------------------------- lifecycle

    def create(self, master_password: str) -> dict[str, Any]:
        with self._lock:
            _require_crypto()
            if self.path.exists():
                raise VaultError("A vault already exists. Unlock it instead.")
            password = self._validate_master(master_password)
            salt = secrets.token_bytes(SALT_BYTES)
            kdf = {
                "name": "scrypt",
                "salt": _b64(salt),
                "n": KDF_N,
                "r": KDF_R,
                "p": KDF_P,
                "dklen": KEY_BYTES,
            }
            key = _derive(password, salt, kdf)
            recovery, recovery_code = _new_recovery(key)
            header = {
                "version": VERSION,
                "kdf": kdf,
                "verifier": _encrypt(key, VERIFIER, b"verifier"),
                "recovery": recovery,
                "createdAt": _now(),
            }
            self._key = key
            self._entries = []
            self._header = header
            self._save()
            result = self.status()
            result["recovery_code"] = recovery_code
            return result

    def unlock(self, master_password: str) -> dict[str, Any]:
        with self._lock:
            _require_crypto()
            header = self._read_file()
            kdf = header.get("kdf")
            if not isinstance(kdf, dict):
                raise VaultError("The vault file has no KDF settings.")
            salt = _unb64(kdf.get("salt"), "salt")
            key = _derive(str(master_password or ""), salt, kdf)
            marker = _decrypt(key, header.get("verifier"), b"verifier")
            if not hmac.compare_digest(marker, VERIFIER):
                raise VaultError("Wrong master password.")
            raw_entries = _decrypt(key, header.get("data"), b"entries")
            try:
                parsed = json.loads(raw_entries.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise VaultError("The vault contents are damaged.") from None
            if not isinstance(parsed, list):
                raise VaultError("The vault contents are damaged.")
            self._key = key
            self._entries = [self._normalise_entry(entry) for entry in parsed]
            self._header = header
            return self.status()

    def setup_recovery(self) -> dict[str, Any]:
        """Add or replace the recovery key for an unlocked vault."""
        with self._lock:
            self._require_unlocked()
            assert self._key is not None and self._header is not None
            recovery, recovery_code = _new_recovery(self._key)
            self._header["recovery"] = recovery
            self._save()
            result = self.status()
            result["recovery_code"] = recovery_code
            return result

    def recover(self, recovery_code: str, new_master_password: str) -> dict[str, Any]:
        """Unlock with a recovery key and replace the master password."""
        with self._lock:
            _require_crypto()
            header = self._read_file()
            recovery = header.get("recovery")
            if not isinstance(recovery, dict):
                raise VaultError("This vault has no recovery key set up.")
            kdf = recovery.get("kdf")
            if not isinstance(kdf, dict):
                raise VaultError("The vault file has invalid recovery settings.")
            normalised = _normalise_recovery_code(recovery_code)
            salt = _unb64(kdf.get("salt"), "recovery salt")
            recovery_key = _derive(normalised, salt, kdf)
            old_key = _unwrap_key(recovery_key, recovery.get("wrappedKey"))
            marker = _decrypt(
                old_key,
                header.get("verifier"),
                b"verifier",
                "The recovery key does not match this vault.",
            )
            if not hmac.compare_digest(marker, VERIFIER):
                raise VaultError("The recovery key does not match this vault.")
            raw_entries = _decrypt(old_key, header.get("data"), b"entries")
            try:
                parsed = json.loads(raw_entries.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise VaultError("The vault contents are damaged.") from None
            if not isinstance(parsed, list):
                raise VaultError("The vault contents are damaged.")

            password = self._validate_master(new_master_password)
            new_salt = secrets.token_bytes(SALT_BYTES)
            new_kdf = {
                "name": "scrypt",
                "salt": _b64(new_salt),
                "n": KDF_N,
                "r": KDF_R,
                "p": KDF_P,
                "dklen": KEY_BYTES,
            }
            new_key = _derive(password, new_salt, new_kdf)
            new_recovery, new_code = _new_recovery(new_key)
            self._key = new_key
            self._entries = [self._normalise_entry(entry) for entry in parsed]
            self._header = {
                **header,
                "kdf": new_kdf,
                "verifier": _encrypt(new_key, VERIFIER, b"verifier"),
                "recovery": new_recovery,
                "updatedAt": _now(),
            }
            self._save()
            result = self.status()
            result["recovery_code"] = new_code
            return result

    # --------------------------------------------------------------- entries

    def add(self, username: str, password: str) -> dict[str, Any]:
        with self._lock:
            self._require_unlocked()
            name = str(username or "").strip()
            secret = str(password or "")
            if not name:
                raise VaultError("Add a username or label for this password.")
            if len(name) > MAX_USERNAME:
                raise VaultError(f"Usernames must be {MAX_USERNAME} characters or fewer.")
            if not secret:
                raise VaultError("The password is empty.")
            if len(secret) > MAX_PASSWORD:
                raise VaultError(f"Passwords must be {MAX_PASSWORD} characters or fewer.")
            entry = {
                "id": secrets.token_hex(8),
                "username": name,
                "password": secret,
                "createdAt": _now(),
            }
            self._entries.insert(0, entry)
            self._save()
            return self.status()

    def delete(self, ids: Any) -> dict[str, Any]:
        with self._lock:
            self._require_unlocked()
            if not isinstance(ids, list) or not ids:
                raise VaultError("Choose at least one saved password to delete.")
            wanted = {str(value) for value in ids if str(value or "").strip()}
            if not wanted:
                raise VaultError("Choose at least one saved password to delete.")
            before = len(self._entries)
            self._entries = [entry for entry in self._entries if entry["id"] not in wanted]
            removed = before - len(self._entries)
            if not removed:
                raise VaultError("Those saved passwords were not found.")
            self._save()
            result = self.status()
            result["deleted"] = removed
            return result

    # --------------------------------------------------------------- helpers

    def _validate_master(self, master_password: str) -> str:
        password = str(master_password or "")
        if len(password) < MIN_MASTER_LENGTH:
            raise VaultError(
                f"Use a master password with at least {MIN_MASTER_LENGTH} characters."
            )
        if len(password) > 1024:
            raise VaultError("The master password is too long.")
        return password

    def _require_unlocked(self) -> None:
        if self._key is None or self._header is None:
            raise VaultError("Unlock the vault first.")

    def _read_file(self) -> dict[str, Any]:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise VaultError("No vault yet. Create one first.") from None
        except (OSError, UnicodeDecodeError) as exc:
            raise VaultError(f"Could not read the vault: {exc}") from None
        try:
            data = json.loads(raw)
        except ValueError:
            raise VaultError("The vault file is not valid JSON.") from None
        if not isinstance(data, dict) or data.get("version") != VERSION:
            raise VaultError("The vault file has an unsupported format.")
        return data

    def _normalise_entry(self, entry: Any) -> dict[str, str]:
        if not isinstance(entry, dict):
            raise VaultError("The vault contents are damaged.")
        entry_id = str(entry.get("id") or "").strip()
        username = str(entry.get("username") or "").strip()
        password = str(entry.get("password") or "")
        created = str(entry.get("createdAt") or _now())
        if not entry_id or not username or not password:
            raise VaultError("The vault contents are damaged.")
        return {
            "id": entry_id,
            "username": username,
            "password": password,
            "createdAt": created,
        }

    def _public_entry(self, entry: dict[str, str]) -> dict[str, Any]:
        return {
            "id": entry["id"],
            "username": entry["username"],
            "password": entry["password"],
            "createdAt": entry["createdAt"],
            "length": len(entry["password"]),
            "strength": password_strength(entry["password"]),
        }

    def _save(self) -> None:
        self._require_unlocked()
        assert self._key is not None and self._header is not None
        payload = json.dumps(
            self._entries, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        document = {
            **self._header,
            "version": VERSION,
            "data": _encrypt(self._key, payload, b"entries"),
            "updatedAt": _now(),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.path.parent, 0o700)
        except OSError:
            pass
        body = json.dumps(document, indent=2, sort_keys=True) + "\n"
        fd, temp_name = tempfile.mkstemp(
            prefix=".vault-", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(body)
            os.chmod(temp_name, 0o600)
            os.replace(temp_name, self.path)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
