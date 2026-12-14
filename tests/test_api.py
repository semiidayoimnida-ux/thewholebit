from __future__ import annotations

import json
import unittest

from thewholebit import api
from thewholebit.api import MailApiError, MailClient, normalize_message, normalize_summary


def reply(payload=None, status: int = 200, headers: dict | None = None):
    if payload is None:
        raw = b""
    elif isinstance(payload, bytes):
        raw = payload
    else:
        raw = json.dumps(payload).encode("utf-8")
    return status, headers or {}, raw


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "body": body,
            }
        )
        if not self.responses:
            raise AssertionError(f"Unexpected request: {method} {url}")
        return self.responses.pop(0)


class CreateInboxTests(unittest.TestCase):
    def test_creates_account_on_first_public_domain(self):
        transport = FakeTransport(
            [
                reply(
                    {
                        "hydra:member": [
                            {"domain": "private.test", "isActive": True, "isPrivate": True},
                            {"domain": "off.test", "isActive": False, "isPrivate": False},
                            {"domain": "mail.tm", "isActive": True, "isPrivate": False},
                        ]
                    }
                ),
                reply(
                    {
                        "id": "account-1",
                        "address": "tester@mail.tm",
                        "createdAt": "2026-01-02T03:04:05+00:00",
                    },
                    status=201,
                ),
                reply({"id": "account-1", "token": "token-1"}),
            ]
        )

        account = api.create_inbox("mail.tm", name="Tester!", transport=transport)

        self.assertEqual(account["address"], "tester@mail.tm")
        self.assertEqual(account["provider"], "mail.tm")
        self.assertEqual(account["token"], "token-1")
        self.assertEqual(account["id"], "account-1")
        self.assertTrue(account["password"])
        self.assertTrue(account["createdAt"])

        urls = [call["url"] for call in transport.calls]
        self.assertEqual(
            urls,
            [
                "https://api.mail.tm/domains",
                "https://api.mail.tm/accounts",
                "https://api.mail.tm/token",
            ],
        )
        account_body = json.loads(transport.calls[1]["body"])
        self.assertEqual(account_body["address"], "tester@mail.tm")
        self.assertEqual(account_body["password"], account["password"])
        self.assertNotIn("Authorization", transport.calls[1]["headers"])

    def test_duplicate_name_gives_friendly_error(self):
        transport = FakeTransport(
            [
                reply({"hydra:member": [{"domain": "mail.tm", "isActive": True}]}),
                reply({"detail": "address already used"}, status=422),
            ]
        )
        with self.assertRaises(MailApiError) as caught:
            api.create_inbox("mail.tm", name="taken", transport=transport)
        self.assertEqual(caught.exception.status, 422)
        self.assertIn("already taken", str(caught.exception))

    def test_rejects_unknown_provider(self):
        with self.assertRaises(MailApiError):
            api.create_inbox("nope", name="x")


class CollectionShapeTests(unittest.TestCase):
    def test_domains_accept_plain_json_list(self):
        transport = FakeTransport(
            [
                reply(
                    [
                        {"domain": "one.test", "isActive": True},
                        {"domain": "two.test", "isActive": True},
                    ]
                )
            ]
        )
        client = MailClient("https://api.mail.tm", min_interval=0, transport=transport)
        domains = client.get_domains()
        self.assertEqual([domain["domain"] for domain in domains], ["one.test", "two.test"])

    def test_messages_accept_plain_json_list(self):
        transport = FakeTransport(
            [
                reply(
                    [
                        {"id": "m1", "subject": "Hi", "seen": True},
                        {"id": "m2", "subject": "There", "seen": False},
                    ]
                )
            ]
        )
        client = MailClient(
            "https://api.mail.tm",
            address="user@mail.tm",
            password="pw",
            token="token",
            min_interval=0,
            transport=transport,
        )
        data = client.list_messages(1)
        self.assertEqual(data["total"], 2)
        self.assertEqual([item["id"] for item in data["items"]], ["m1", "m2"])
        self.assertFalse(data["hasNext"])


class ClientTests(unittest.TestCase):
    def client(self, transport, **kwargs):
        return MailClient(
            "https://api.mail.tm",
            address="user@mail.tm",
            password="secret",
            min_interval=0,
            transport=transport,
            **kwargs,
        )

    def test_list_messages_normalizes_collection(self):
        transport = FakeTransport(
            [
                reply(
                    {
                        "hydra:member": [
                            {
                                "id": "m1",
                                "from": {"name": "Ada", "address": "ada@example.com"},
                                "to": [{"address": "user@mail.tm"}],
                                "subject": None,
                                "intro": "Hello",
                                "seen": False,
                                "hasAttachments": False,
                                "size": 120,
                                "createdAt": "2026-01-01T00:00:00+00:00",
                            }
                        ],
                        "hydra:totalItems": 31,
                    }
                )
            ]
        )
        client = self.client(transport, token="token-1")
        data = client.list_messages(1)

        self.assertEqual(data["total"], 31)
        self.assertTrue(data["hasNext"])
        self.assertEqual(data["items"][0]["subject"], "(no subject)")
        self.assertEqual(data["items"][0]["from"]["name"], "Ada")
        self.assertEqual(transport.calls[0]["headers"]["Authorization"], "Bearer token-1")

    def test_refreshes_token_after_401(self):
        transport = FakeTransport(
            [
                reply({"detail": "expired"}, status=401),
                reply({"id": "account-1", "token": "token-2"}),
                reply({"hydra:member": [], "hydra:totalItems": 0}),
            ]
        )
        client = self.client(transport, token="token-1")
        client.list_messages(1)

        self.assertEqual(len(transport.calls), 3)
        self.assertEqual(transport.calls[0]["headers"]["Authorization"], "Bearer token-1")
        self.assertEqual(transport.calls[1]["url"], "https://api.mail.tm/token")
        self.assertEqual(transport.calls[2]["headers"]["Authorization"], "Bearer token-2")
        self.assertEqual(client.token, "token-2")

    def test_retries_rate_limit(self):
        transport = FakeTransport(
            [
                reply({"detail": "slow down"}, status=429, headers={"Retry-After": "0"}),
                reply({"hydra:member": [], "hydra:totalItems": 0}),
            ]
        )
        client = self.client(transport, token="token-1")
        client.list_messages(1)
        self.assertEqual(len(transport.calls), 2)

    def test_attachment_download_keeps_content_type(self):
        transport = FakeTransport(
            [reply(b"\x00\x01binary", headers={"Content-Type": "application/pdf"})]
        )
        client = self.client(transport, token="token-1")
        content_type, raw = client.download_attachment("m1", "a1")
        self.assertEqual(content_type, "application/pdf")
        self.assertEqual(raw, b"\x00\x01binary")
        self.assertIn("/messages/m1/attachment/a1", transport.calls[0]["url"])

    def test_server_error_is_friendly(self):
        transport = FakeTransport([reply({"detail": "boom"}, status=500)])
        client = self.client(transport, token="token-1")
        with self.assertRaises(MailApiError) as caught:
            client.list_messages(1)
        self.assertEqual(caught.exception.status, 500)
        self.assertIn("problems", str(caught.exception))


class NormalizationTests(unittest.TestCase):
    def test_message_joins_html_parts_and_attachments(self):
        message = normalize_message(
            {
                "id": "m1",
                "from": {"name": "Ada", "address": "ada@example.com"},
                "to": [{"name": "", "address": "user@mail.tm"}],
                "subject": "Report",
                "html": ["<p>hello</p>", "<p>world</p>"],
                "text": None,
                "attachments": [
                    {
                        "id": "a1",
                        "filename": "report.pdf",
                        "contentType": "application/pdf",
                        "size": 42,
                    }
                ],
            }
        )
        self.assertEqual(message["html"], "<p>hello</p>\n<p>world</p>")
        self.assertEqual(message["text"], "")
        self.assertEqual(message["attachments"][0]["filename"], "report.pdf")

    def test_summary_handles_missing_sender(self):
        summary = normalize_summary({"id": "x"})
        self.assertEqual(summary["from"], {"name": "", "address": ""})
        self.assertEqual(summary["to"], [])


class HelperTests(unittest.TestCase):
    def test_random_local_part_shape(self):
        value = api.random_local_part()
        self.assertRegex(value, r"^[a-z]+-[a-z]+-\d{4}$")

    def test_sanitize_local_part(self):
        self.assertEqual(api.sanitize_local_part("  My.Name_1 "), "my.name_1")
        with self.assertRaises(MailApiError):
            api.sanitize_local_part("???")

    def test_pick_domain_requires_public_active_domain(self):
        with self.assertRaises(MailApiError):
            api.pick_domain([{"domain": "x.test", "isActive": False}])
        self.assertEqual(
            api.pick_domain([{"domain": "mail.tm", "isActive": True}]), "mail.tm"
        )


class ProviderListTests(unittest.TestCase):
    def test_working_provider_set(self):
        self.assertEqual(
            list(api.PROVIDERS),
            ["mail.tm", "catchmail", "grabmail", "guerrillamail"],
        )
        self.assertNotIn("mail.gw", api.PROVIDERS)
        self.assertEqual(
            [item["label"] for item in api.provider_details()],
            ["mail.tm", "Catchmail", "GrabMail", "Guerrilla Mail"],
        )


class CatchmailTests(unittest.TestCase):
    def test_create_inbox_needs_no_registration(self):
        account = api.create_inbox("catchmail", name="Tester!")
        self.assertEqual(account["address"], "tester@catchmail.io")
        self.assertEqual(account["provider"], "catchmail")
        self.assertEqual(account["password"], "")
        self.assertTrue(account["createdAt"])

    def test_mailbox_get_and_delete(self):
        transport = FakeTransport(
            [
                reply(
                    {
                        "address": "me@catchmail.io",
                        "page": 1,
                        "page_size": 30,
                        "count": 1,
                        "total": 1,
                        "messages": [
                            {
                                "id": "c1",
                                "from": "Ada <ada@example.com>",
                                "subject": "Hi &amp; welcome",
                                "date": "2026-01-01T00:00:00+00:00",
                                "size": 12,
                            }
                        ],
                    }
                ),
                reply(
                    {
                        "id": "c1",
                        "from": "Ada <ada@example.com>",
                        "to": ["me@catchmail.io"],
                        "subject": "Hi",
                        "date": "2026-01-01T00:00:00+00:00",
                        "body": {"text": "plain", "html": "<p>rich</p>"},
                        "attachments": [
                            {
                                "id": "0",
                                "filename": "a.txt",
                                "content_type": "text/plain",
                                "size": 4,
                            }
                        ],
                    }
                ),
                reply(None, status=204),
            ]
        )
        client = api.CatchmailClient("me@catchmail.io", min_interval=0, transport=transport)
        page = client.list_messages(1)
        self.assertEqual(page["total"], 1)
        self.assertEqual(page["items"][0]["from"], {"name": "Ada", "address": "ada@example.com"})
        self.assertEqual(page["items"][0]["subject"], "Hi & welcome")

        message = client.get_message("c1")
        self.assertEqual(message["text"], "plain")
        self.assertEqual(message["html"], "<p>rich</p>")
        self.assertEqual(message["attachments"][0]["filename"], "a.txt")

        client.delete_message("c1")
        self.assertIn("/api/v1/mailbox", transport.calls[0]["url"])
        self.assertIn("address=me%40catchmail.io", transport.calls[0]["url"])
        self.assertIn("/api/v1/message/c1", transport.calls[2]["url"])
        self.assertEqual(transport.calls[2]["method"], "DELETE")


class GrabmailTests(unittest.TestCase):
    def test_create_inbox_picks_a_public_domain(self):
        transport = FakeTransport(
            [reply({"public": ["grabmail.io", "mixozia.com", "linqmail.com"]})]
        )
        account = api.create_inbox("grabmail", name="Tester", transport=transport)
        self.assertEqual(account["address"], "tester@grabmail.io")
        self.assertEqual(account["provider"], "grabmail")
        self.assertEqual(transport.calls[0]["url"], "https://grabmail.io/api/v1/domains")

    def test_mailbox_get_and_delete(self):
        transport = FakeTransport(
            [
                reply(
                    {
                        "address": "me@grabmail.io",
                        "count": 1,
                        "next": None,
                        "messages": [
                            {
                                "id": "g1",
                                "from": "sender@example.com",
                                "subject": "Code",
                                "date": "2026-01-01T00:00:00Z",
                                "seen": False,
                                "attachments": 0,
                            }
                        ],
                    }
                ),
                reply(
                    {
                        "id": "g1",
                        "from": "sender@example.com",
                        "to": "me@grabmail.io",
                        "subject": "Code",
                        "date": "2026-01-01T00:00:00Z",
                        "text": "123456",
                        "html": None,
                        "attachments": [],
                    }
                ),
                reply({"deleted": True, "id": "g1"}),
            ]
        )
        client = api.GrabMailClient("me@grabmail.io", min_interval=0, transport=transport)
        page = client.list_messages(1)
        self.assertEqual(page["items"][0]["id"], "g1")
        self.assertEqual(page["items"][0]["from"]["address"], "sender@example.com")
        self.assertFalse(page["hasNext"])

        message = client.get_message("g1")
        self.assertEqual(message["text"], "123456")
        self.assertEqual(message["html"], "")

        client.delete_message("g1")
        self.assertIn("mailbox=me%40grabmail.io", transport.calls[1]["url"])
        self.assertEqual(transport.calls[2]["method"], "DELETE")


class GuerrillaMailTests(unittest.TestCase):
    def test_create_inbox_sets_requested_name(self):
        transport = FakeTransport(
            [
                reply(
                    {
                        "email_addr": "random@guerrillamailblock.com",
                        "email_timestamp": 1700000000,
                        "sid_token": "sid-1",
                    }
                ),
                reply(
                    {
                        "email_addr": "tester@guerrillamailblock.com",
                        "email_timestamp": 1700000000,
                        "sid_token": "sid-2",
                    }
                ),
            ]
        )
        account = api.create_inbox("guerrillamail", name="Tester", transport=transport)
        self.assertEqual(account["address"], "tester@guerrillamailblock.com")
        self.assertEqual(account["token"], "sid-2")
        self.assertEqual(account["provider"], "guerrillamail")
        self.assertIn("f=get_email_address", transport.calls[0]["url"])
        self.assertIn("f=set_email_user", transport.calls[1]["url"])
        self.assertIn("email_user=tester", transport.calls[1]["url"])

    def test_list_fetch_and_delete_use_session_token(self):
        transport = FakeTransport(
            [
                reply(
                    {
                        "list": [
                            {
                                "mail_id": "42",
                                "mail_from": "Ada <ada@example.com>",
                                "mail_subject": "Hello &amp; hi",
                                "mail_excerpt": "snippet",
                                "mail_timestamp": 1700000000,
                                "mail_read": "0",
                            }
                        ],
                        "count": "1",
                        "email_addr": "tester@guerrillamailblock.com",
                        "sid_token": "sid-2",
                    }
                ),
                reply(
                    {
                        "mail_id": "42",
                        "mail_from": "Ada <ada@example.com>",
                        "mail_recipient": "tester@guerrillamailblock.com",
                        "mail_subject": "Hello",
                        "mail_body": "<p>rich</p>",
                        "mail_body_plain": "plain",
                        "mail_timestamp": 1700000000,
                        "mail_read": "1",
                        "mail_attachments": [
                            {"name": "a.txt", "size": 4, "type": "text/plain"}
                        ],
                    }
                ),
                reply({"deleted": ["42"]}),
                reply({"success": True}),
            ]
        )
        client = api.GuerrillaMailClient(
            "tester@guerrillamailblock.com",
            token="sid-1",
            min_interval=0,
            transport=transport,
        )
        page = client.list_messages(1)
        self.assertEqual(page["items"][0]["subject"], "Hello & hi")
        self.assertEqual(page["items"][0]["createdAt"], "2023-11-14T22:13:20+00:00")
        self.assertIn("sid_token=sid-1", transport.calls[0]["url"])

        message = client.get_message("42")
        self.assertEqual(message["text"], "plain")
        self.assertEqual(message["html"], "<p>rich</p>")
        self.assertEqual(message["attachments"][0]["filename"], "a.txt")

        client.delete_message("42")
        self.assertIn("f=del_email", transport.calls[2]["url"])
        self.assertIn("email_ids%5B%5D=42", transport.calls[2]["url"])

        client.delete_account()
        self.assertIn("f=forget_me", transport.calls[3]["url"])

    def test_refreshes_expired_guerrilla_session(self):
        transport = FakeTransport(
            [
                reply(
                    {
                        "list": [],
                        "count": "0",
                        "email_addr": "someone-else@guerrillamailblock.com",
                        "sid_token": "fresh",
                    }
                ),
                reply(
                    {
                        "email_addr": "tester@guerrillamailblock.com",
                        "email_timestamp": 1700000000,
                        "sid_token": "fresh",
                    }
                ),
                reply(
                    {
                        "list": [],
                        "count": "0",
                        "email_addr": "tester@guerrillamailblock.com",
                        "sid_token": "fresh",
                    }
                ),
            ]
        )
        client = api.GuerrillaMailClient(
            "tester@guerrillamailblock.com",
            token="stale",
            min_interval=0,
            transport=transport,
        )
        client.list_messages(1)
        self.assertIn("f=set_email_user", transport.calls[1]["url"])
        self.assertEqual(transport.calls[2]["method"], "GET")


if __name__ == "__main__":
    unittest.main()
