import os
import io
import json
import urllib.error
import unittest
from unittest.mock import patch
import google_live_route as route
import voice


class GoogleRouteTests(unittest.TestCase):
    def setUp(self):
        route.CALLS.clear()
        self.env = patch.dict(os.environ, {
            "ZUZU_GOOGLE_FREE_KEY": "free-secret", "ZUZU_GOOGLE_FREE_MODEL": "free-live",
            "ZUZU_GOOGLE_PAID_KEY": "paid-secret", "ZUZU_GOOGLE_PAID_MODEL": "paid-live"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(route.CALLS.clear)

    def test_network_errors_do_not_spend_paid_and_quota_switches_once(self):
        first = route.resolve()
        self.assertEqual(first["tier"], "free")
        self.assertEqual(route.resolve(first["id"], "network timeout")["tier"], "free")
        paid = route.resolve(first["id"], "RESOURCE_EXHAUSTED quota")
        self.assertEqual((paid["tier"], paid["model"], paid["key"]), ("paid", "paid-live", "paid-secret"))
        self.assertEqual(route.resolve(first["id"])["tier"], "paid")
        self.assertEqual(route.resolve(first["id"], "quota")["tier"], "paid")
        self.assertEqual(route.resolve()["tier"], "free")
        self.assertNotIn("key", route.public(paid))

    def test_active_call_pins_pair_even_when_settings_change(self):
        first = route.resolve()
        with patch.dict(os.environ, {"ZUZU_GOOGLE_FREE_MODEL": "changed", "ZUZU_GOOGLE_PAID_MODEL": "changed-paid"}):
            self.assertEqual(route.resolve(first["id"])["model"], "free-live")
            self.assertEqual(route.resolve(first["id"], "429")["model"], "paid-live")
            self.assertEqual(voice.live_model(), "changed")

    def test_unknown_route_does_not_silently_open_another_account(self):
        with self.assertRaises(ValueError):
            route.resolve("expired")

    def test_token_quota_uses_paid_pair_and_returns_no_secret(self):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"name":"temporary-token"}'
        error = urllib.error.HTTPError("https://example.invalid", 429, "quota", {}, io.BytesIO(b'{}'))
        with patch.object(voice.urllib.request, "urlopen", side_effect=[error, response]) as request:
            result = voice.create_live_token()
        self.assertEqual(request.call_count, 2)
        self.assertEqual(result["model"], "paid-live")
        self.assertEqual(result["route"]["tier"], "paid")
        self.assertNotIn("secret", json.dumps(result))

    def test_invalid_key_does_not_use_paid(self):
        error = urllib.error.HTTPError("https://example.invalid", 403, "rejected", {}, io.BytesIO(b'{}'))
        with patch.object(voice.urllib.request, "urlopen", side_effect=error) as request:
            with self.assertRaises(RuntimeError):
                voice.create_live_token()
        self.assertEqual(request.call_count, 1)


if __name__ == "__main__":
    unittest.main()
