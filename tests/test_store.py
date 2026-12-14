from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from thewholebit.store import AccountStore, data_dir


def make_account(address: str, **extra) -> dict:
    record = {
        "id": "id-" + address,
        "address": address,
        "password": "pw-" + address,
        "provider": "mail.tm",
        "token": "token-" + address,
        "createdAt": "2026-01-01T00:00:00+00:00",
    }
    record.update(extra)
    return record


class AccountStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "nested" / "accounts.json"
        self.store = AccountStore(self.path)

    def test_starts_empty(self):
        self.assertEqual(self.store.accounts, [])
        self.assertIsNone(self.store.get())
        self.assertIsNone(self.store.default_address)

    def test_add_persists_and_sets_default(self):
        self.store.add(make_account("a@mail.tm"))
        self.assertEqual(self.store.default_address, "a@mail.tm")

        reloaded = AccountStore(self.path)
        self.assertEqual(len(reloaded.accounts), 1)
        self.assertEqual(reloaded.get()["address"], "a@mail.tm")

    def test_default_switch_and_remove(self):
        self.store.add(make_account("a@mail.tm"))
        self.store.add(make_account("b@mail.tm"), make_default=False)
        self.assertEqual(self.store.default_address, "a@mail.tm")

        self.store.set_default("b@mail.tm")
        self.assertEqual(self.store.default_address, "b@mail.tm")

        self.assertTrue(self.store.remove("b@mail.tm"))
        self.assertEqual(self.store.default_address, "a@mail.tm")
        self.assertFalse(self.store.remove("missing@mail.tm"))

    def test_adding_same_address_replaces_record(self):
        self.store.add(make_account("a@mail.tm"))
        self.store.add(make_account("a@mail.tm", token="new-token"))
        self.assertEqual(len(self.store.accounts), 1)
        self.assertEqual(self.store.get()["token"], "new-token")

    def test_update_token(self):
        self.store.add(make_account("a@mail.tm"))
        updated = self.store.update("A@MAIL.TM", token="fresh")
        self.assertEqual(updated["token"], "fresh")
        self.assertEqual(AccountStore(self.path).get()["token"], "fresh")

    def test_public_view_hides_secrets(self):
        self.store.add(make_account("a@mail.tm"))
        public = self.store.public_default()
        self.assertEqual(public["address"], "a@mail.tm")
        self.assertNotIn("password", public)
        self.assertNotIn("token", public)
        self.assertNotIn("password", self.store.public_accounts()[0])

    def test_files_are_private(self):
        self.store.add(make_account("a@mail.tm"))
        file_mode = stat.S_IMODE(self.path.stat().st_mode)
        dir_mode = stat.S_IMODE(self.path.parent.stat().st_mode)
        self.assertEqual(file_mode, 0o600)
        self.assertEqual(dir_mode, 0o700)

    def test_corrupt_file_raises_clear_error(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(RuntimeError) as caught:
            AccountStore(self.path)
        self.assertIn("not valid JSON", str(caught.exception))

    def test_saved_file_shape(self):
        self.store.add(make_account("a@mail.tm"))
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["default"], "a@mail.tm")
        self.assertEqual(data["accounts"][0]["address"], "a@mail.tm")


class DataDirTests(unittest.TestCase):
    def test_explicit_override_wins(self):
        with mock.patch.dict(
            os.environ, {"THEWHOLEBIT_DATA_DIR": "~/custom-data"}, clear=True
        ):
            self.assertEqual(data_dir(), Path("~/custom-data").expanduser())

    def test_xdg_data_home_is_respected(self):
        env = {"XDG_DATA_HOME": "/tmp/xdg-data"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(data_dir(), Path("/tmp/xdg-data/thewholebit"))

    def test_windows_uses_local_app_data(self):
        env = {"LOCALAPPDATA": r"C:\Users\demo\AppData\Local"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch(
            "thewholebit.store.sys.platform", "win32"
        ):
            self.assertEqual(
                data_dir(),
                Path(r"C:\Users\demo\AppData\Local") / "thewholebit",
            )

    def test_macos_uses_application_support(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch(
            "thewholebit.store.sys.platform", "darwin"
        ), mock.patch(
            "thewholebit.store.Path.home", return_value=Path("/Users/demo")
        ):
            self.assertEqual(
                data_dir(),
                Path("/Users/demo/Library/Application Support/thewholebit"),
            )

    def test_linux_uses_local_share(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch(
            "thewholebit.store.sys.platform", "linux"
        ), mock.patch(
            "thewholebit.store.Path.home", return_value=Path("/home/demo")
        ):
            self.assertEqual(
                data_dir(), Path("/home/demo/.local/share/thewholebit")
            )


if __name__ == "__main__":
    unittest.main()