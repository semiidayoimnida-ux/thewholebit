from __future__ import annotations

import json
import os
import stat
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from thewholebit.store import AccountStore
from thewholebit.vault import (
    Vault,
    VaultError,
    crypto_available,
    generate_password,
    password_strength,
)
from thewholebit.web import Backend, Handler, TheWholeBitServer


class PasswordGeneratorTests(unittest.TestCase):
    def test_default_password_uses_every_character_set(self):
        result = generate_password(24)
        self.assertEqual(len(result["password"]), 24)
        self.assertEqual(result["length"], 24)
        self.assertTrue(any(character.isupper() for character in result["password"]))
        self.assertTrue(any(character.islower() for character in result["password"]))
        self.assertTrue(any(character.isdigit() for character in result["password"]))
        self.assertIn(result["strength"]["label"], {"Very strong", "Strong"})

    def test_requested_sets_are_the_only_sets_used(self):
        result = generate_password(40, upper=False, symbols=False)
        password = result["password"]
        self.assertTrue(password.isalnum())
        self.assertTrue(password.islower() or password.isdigit())
        self.assertFalse(any(character.isupper() for character in password))

    def test_length_bounds_are_enforced(self):
        with self.assertRaises(VaultError):
            generate_password(7)
        with self.assertRaises(VaultError):
            generate_password(129)
        with self.assertRaises(VaultError):
            generate_password("nope")

    def test_at_least_one_character_set_is_required(self):
        with self.assertRaises(VaultError):
            generate_password(16, upper=False, lower=False, digits=False, symbols=False)

    def test_strength_labels(self):
        self.assertEqual(password_strength("")["score"], 0)
        self.assertEqual(password_strength("aaaaaaaa")["label"], "Weak")
        self.assertEqual(password_strength("A1!aB2@bC3#cD4$")["label"], "Very strong")


@unittest.skipUnless(crypto_available(), "cryptography is not installed")
class VaultStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "nested" / "vault.json"
        self.vault = Vault(self.path)

    def test_status_starts_empty(self):
        status = self.vault.status()
        self.assertFalse(status["initialized"])
        self.assertFalse(status["unlocked"])
        self.assertTrue(status["crypto"])
        self.assertFalse(status["recovery"])
        self.assertEqual(status["entries"], [])

    def test_create_unlock_and_add_round_trip(self):
        created = self.vault.create("correct horse battery")
        self.assertTrue(self.path.is_file())
        self.assertTrue(created["recovery"])
        self.assertEqual(len(created["recovery_code"].split("-")), 8)

        added = self.vault.add("github · alex", "S3cret!Passw0rd")
        self.assertEqual(len(added["entries"]), 1)
        entry = added["entries"][0]
        self.assertEqual(entry["username"], "github · alex")
        self.assertEqual(entry["password"], "S3cret!Passw0rd")
        self.assertEqual(entry["length"], 15)

        # The plaintext password must never reach the file.
        raw = self.path.read_text(encoding="utf-8")
        self.assertNotIn("S3cret!Passw0rd", raw)
        self.assertNotIn("github", raw)
        document = json.loads(raw)
        self.assertEqual(document["version"], 1)
        self.assertIn("verifier", document)
        self.assertIn("data", document)
        self.assertIn("recovery", document)

        self.vault.lock()
        self.assertFalse(self.vault.status()["unlocked"])
        self.assertTrue(self.vault.status()["recovery"])
        self.assertEqual(self.vault.status()["entries"], [])

        reopened = self.vault.unlock("correct horse battery")
        self.assertTrue(reopened["unlocked"])
        self.assertEqual(reopened["entries"][0]["password"], "S3cret!Passw0rd")

    def test_wrong_master_password_is_rejected(self):
        self.vault.create("correct horse battery")
        self.vault.add("mail", "pa55word!")
        self.vault.lock()
        with self.assertRaises(VaultError):
            self.vault.unlock("wrong password")

    def test_recovery_key_resets_the_master_password(self):
        created = self.vault.create("correct horse battery")
        code = created["recovery_code"]
        self.vault.add("mail", "pa55word!")
        self.vault.lock()

        recovered = self.vault.recover(code, "a new master password")
        self.assertTrue(recovered["unlocked"])
        self.assertTrue(recovered["recovery"])
        self.assertEqual(recovered["entries"][0]["password"], "pa55word!")
        self.assertNotEqual(recovered["recovery_code"], code)

        # The replacement master password now unlocks the vault.
        self.vault.lock()
        self.assertTrue(self.vault.unlock("a new master password")["unlocked"])

        # The old recovery key has been rotated out.
        self.vault.lock()
        with self.assertRaises(VaultError):
            self.vault.recover(code, "another master password")

        # The new recovery key works.
        recovered_again = self.vault.recover(
            recovered["recovery_code"], "a third master password"
        )
        self.assertTrue(recovered_again["unlocked"])

    def test_wrong_or_malformed_recovery_key_is_rejected(self):
        created = self.vault.create("correct horse battery")
        self.vault.lock()
        with self.assertRaises(VaultError):
            self.vault.recover("not-a-real-key", "a new master password")
        with self.assertRaises(VaultError):
            self.vault.recover("A" * 32, "a new master password")
        self.assertTrue(created["recovery"])

    def test_recovery_key_can_be_rotated_while_unlocked(self):
        created = self.vault.create("correct horse battery")
        rotated = self.vault.setup_recovery()
        self.assertTrue(rotated["recovery"])
        self.assertNotEqual(rotated["recovery_code"], created["recovery_code"])
        self.vault.lock()
        recovered = self.vault.recover(rotated["recovery_code"], "another master")
        self.assertTrue(recovered["unlocked"])

    def test_recovery_can_be_added_to_a_legacy_vault(self):
        created = self.vault.create("correct horse battery")
        self.vault.add("mail", "pa55word!")
        document = json.loads(self.path.read_text(encoding="utf-8"))
        document.pop("recovery")
        self.path.write_text(json.dumps(document), encoding="utf-8")

        self.vault.lock()
        self.assertFalse(self.vault.status()["recovery"])
        self.vault.unlock("correct horse battery")
        added = self.vault.setup_recovery()
        self.assertTrue(added["recovery"])
        self.assertTrue(created["recovery_code"])

        self.vault.lock()
        recovered = self.vault.recover(added["recovery_code"], "a new master")
        self.assertTrue(recovered["unlocked"])
        self.assertEqual(recovered["entries"][0]["password"], "pa55word!")

    def test_short_master_password_is_rejected(self):
        with self.assertRaises(VaultError):
            self.vault.create("short")

    def test_second_create_is_rejected(self):
        self.vault.create("correct horse battery")
        with self.assertRaises(VaultError):
            self.vault.create("another password")

    def test_add_requires_username_and_unlock(self):
        with self.assertRaises(VaultError):
            self.vault.add("name", "password")
        self.vault.create("correct horse battery")
        with self.assertRaises(VaultError):
            self.vault.add("   ", "password")
        with self.assertRaises(VaultError):
            self.vault.add("name", "")

    def test_delete_one_many_and_all(self):
        self.vault.create("correct horse battery")
        first = self.vault.add("one", "password-one")["entries"][0]["id"]
        second = self.vault.add("two", "password-two")["entries"][0]["id"]
        third = self.vault.add("three", "password-three")["entries"][0]["id"]

        result = self.vault.delete([second])
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(
            sorted(entry["username"] for entry in result["entries"]),
            ["one", "three"],
        )

        result = self.vault.delete([first, third])
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(result["entries"], [])

        self.vault.add("four", "password-four")
        self.vault.add("five", "password-five")
        result = self.vault.delete([entry["id"] for entry in self.vault.status()["entries"]])
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(result["entries"], [])

    def test_delete_unknown_or_empty_is_rejected(self):
        self.vault.create("correct horse battery")
        self.vault.add("one", "password-one")
        with self.assertRaises(VaultError):
            self.vault.delete([])
        with self.assertRaises(VaultError):
            self.vault.delete(["missing-id"])

    def test_vault_file_is_private(self):
        self.vault.create("correct horse battery")
        mode = stat.S_IMODE(os.stat(self.path).st_mode)
        self.assertEqual(mode, 0o600)

    def test_tampered_ciphertext_is_rejected(self):
        self.vault.create("correct horse battery")
        self.vault.add("one", "password-one")
        document = json.loads(self.path.read_text(encoding="utf-8"))
        document["data"] = document["data"][:-4] + "AAAA"
        self.path.write_text(json.dumps(document), encoding="utf-8")
        self.vault.lock()
        with self.assertRaises(VaultError):
            self.vault.unlock("correct horse battery")


@unittest.skipUnless(crypto_available(), "cryptography is not installed")
class VaultWebEndpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        store = AccountStore(Path(self.temp.name) / "accounts.json")
        self.server = TheWholeBitServer(("127.0.0.1", 0), Handler)
        self.server.backend = Backend(store)
        self.server.bind_host = "127.0.0.1"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self._original_log = Handler.log_message
        Handler.log_message = lambda *args, **kwargs: None
        self.addCleanup(setattr, Handler, "log_message", self._original_log)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()

    def request(self, path, payload=None, method="GET"):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.base + path, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.read()
            finally:
                exc.close()

    def json_request(self, path, payload=None, method="GET"):
        status, body = self.request(path, payload, method)
        return status, json.loads(body)

    def create_vault(self, master="correct horse battery"):
        status, data = self.json_request(
            "/api/vault/create", {"master_password": master}, "POST"
        )
        self.assertEqual(status, 201)
        return data

    def test_vault_endpoint_starts_locked(self):
        status, data = self.json_request("/api/vault")
        self.assertEqual(status, 200)
        self.assertFalse(data["initialized"])
        self.assertFalse(data["unlocked"])
        self.assertTrue(data["crypto"])
        self.assertFalse(data["recovery"])
        self.assertEqual(data["entries"], [])

    def test_create_add_generate_lock_unlock_and_delete(self):
        data = self.create_vault()
        self.assertTrue(data["unlocked"])
        self.assertTrue(data["recovery"])
        self.assertTrue(data["recovery_code"])

        status, data = self.json_request(
            "/api/vault/entries",
            {"username": "bank · jim", "password": "S3cret!Passw0rd"},
            "POST",
        )
        self.assertEqual(status, 201)
        self.assertEqual(len(data["entries"]), 1)
        entry_id = data["entries"][0]["id"]

        status, generated = self.json_request(
            "/api/vault/generate",
            {"length": 20, "symbols": False},
            "POST",
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(generated["password"]), 20)
        self.assertIn("strength", generated)

        status, data = self.json_request("/api/vault/lock", {}, "POST")
        self.assertEqual(status, 200)
        self.assertFalse(data["unlocked"])
        self.assertTrue(data["recovery"])
        self.assertEqual(data["entries"], [])

        status, error = self.json_request(
            "/api/vault/unlock", {"master_password": "wrong password"}, "POST"
        )
        self.assertEqual(status, 400)
        self.assertIn("Wrong master password", error["error"])

        status, data = self.json_request(
            "/api/vault/unlock", {"master_password": "correct horse battery"}, "POST"
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["unlocked"])

        status, data = self.json_request(
            "/api/vault/delete", {"ids": [entry_id]}, "POST"
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["deleted"], 1)
        self.assertEqual(data["entries"], [])

    def test_recovery_endpoint_resets_the_master_password(self):
        created = self.create_vault()
        code = created["recovery_code"]

        status, data = self.json_request(
            "/api/vault/entries",
            {"username": "bank · jim", "password": "S3cret!Passw0rd"},
            "POST",
        )
        self.assertEqual(status, 201)

        status, data = self.json_request("/api/vault/lock", {}, "POST")
        self.assertEqual(status, 200)
        self.assertFalse(data["unlocked"])

        status, error = self.json_request(
            "/api/vault/recover",
            {"recovery_code": "not-a-real-key", "new_master_password": "new master"},
            "POST",
        )
        self.assertEqual(status, 400)

        status, data = self.json_request(
            "/api/vault/recover",
            {"recovery_code": code, "new_master_password": "new master password"},
            "POST",
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["unlocked"])
        self.assertEqual(len(data["entries"]), 1)
        self.assertNotEqual(data["recovery_code"], code)

        status, data = self.json_request("/api/vault/lock", {}, "POST")
        self.assertEqual(status, 200)
        status, data = self.json_request(
            "/api/vault/unlock", {"master_password": "new master password"}, "POST"
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["unlocked"])

    def test_recovery_setup_rotates_the_recovery_key(self):
        created = self.create_vault()
        status, rotated = self.json_request("/api/vault/recovery/setup", {}, "POST")
        self.assertEqual(status, 200)
        self.assertTrue(rotated["recovery"])
        self.assertNotEqual(rotated["recovery_code"], created["recovery_code"])

        status, data = self.json_request("/api/vault/lock", {}, "POST")
        self.assertEqual(status, 200)
        status, error = self.json_request(
            "/api/vault/recover",
            {"recovery_code": created["recovery_code"],
             "new_master_password": "another master"},
            "POST",
        )
        self.assertEqual(status, 400)

        status, data = self.json_request(
            "/api/vault/recover",
            {"recovery_code": rotated["recovery_code"],
             "new_master_password": "another master"},
            "POST",
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["unlocked"])

    def test_create_requires_a_master_password(self):
        status, error = self.json_request(
            "/api/vault/create", {"master_password": "short"}, "POST"
        )
        self.assertEqual(status, 400)
        self.assertIn("master password", error["error"].lower())

    def test_generate_validates_settings(self):
        status, error = self.json_request(
            "/api/vault/generate", {"length": 4}, "POST"
        )
        self.assertEqual(status, 400)

        status, error = self.json_request(
            "/api/vault/generate",
            {"length": 16, "upper": False, "lower": False,
             "digits": False, "symbols": False},
            "POST",
        )
        self.assertEqual(status, 400)
        self.assertIn("character set", error["error"].lower())

    def test_entries_require_an_unlocked_vault(self):
        status, error = self.json_request(
            "/api/vault/entries",
            {"username": "name", "password": "password"},
            "POST",
        )
        self.assertEqual(status, 400)
        self.assertIn("unlock", error["error"].lower())


class VaultAssetTests(unittest.TestCase):
    def test_index_contains_vault_ui(self):
        html = (Path(__file__).resolve().parents[1] / "thewholebit/static/index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn('data-view="vault"', html)
        self.assertIn('id="view-vault"', html)
        self.assertNotIn('data-qr-pane="vault"', html)
        self.assertNotIn('id="qr-pane-vault"', html)
        self.assertIn('id="vault-master"', html)
        self.assertIn('id="vault-generate-btn"', html)
        self.assertIn('id="vault-entries"', html)
        self.assertIn('id="vault-recovery-form"', html)
        self.assertIn('id="recovery-dialog"', html)
        self.assertIn('id="vault-recovery-setup"', html)
        self.assertNotIn('id="vault-select-all"', html)
        self.assertNotIn('id="vault-delete-selected"', html)
        self.assertIn("Password Vault", html)
        self.assertIn("/static/icons/encryption.png", html)
        self.assertIn("/static/icons/password.png", html)
        self.assertIn('placeholder="type here"', html)
        self.assertIn("Password list", html)
        self.assertIn("vault-head-actions", html)
        self.assertNotIn("Recovery key set", html)

    def test_vault_icons_exist(self):
        for name in ("padlock.png", "encryption.png", "password.png"):
            path = (
                Path(__file__).resolve().parents[1]
                / "thewholebit/static/icons"
                / name
            )
            self.assertTrue(path.is_file(), name)
            self.assertTrue(path.read_bytes().startswith(b"\x89PNG"), name)


if __name__ == "__main__":
    unittest.main()
