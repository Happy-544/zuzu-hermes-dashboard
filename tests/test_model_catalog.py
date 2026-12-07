import io
import json
import unittest
from unittest.mock import patch, MagicMock
import model_catalog


class ModelCatalogTests(unittest.TestCase):
    def test_import_post_route_is_reachable(self):
        import server
        handler = object.__new__(server.Handler)
        handler.path = '/api/models/import'
        handler.headers = {'Content-Type': 'application/json'}
        for name in ('_host_ok', '_origin_ok', '_token_ok', '_csrf_ok'):
            setattr(handler, name, MagicMock(return_value=True))
        handler._read = MagicMock(return_value=b'{"provider":"gemini","tier":"free","key":"test"}')
        handler._json = MagicMock(side_effect=lambda data, *a, **kw: data)
        with patch.object(model_catalog, 'fetch', return_value=[{'id':'selected-live'}]) as fetch, patch.object(server.workspace, 'load', return_value={}), patch.object(server.workspace, 'save'):
            result = handler.do_POST()
        self.assertEqual(result['models'][0]['id'], 'selected-live')
        fetch.assert_called_once()

    def test_each_provider_uses_its_catalogue(self):
        for provider in model_catalog.DEFAULTS:
            with self.subTest(provider=provider):
                payload = {"models": [{"name": "models/example" if provider == "gemini" else "example"}],
                           "data": [{"id": "example"}]}
                response = MagicMock()
                response.__enter__.return_value = io.StringIO(json.dumps(payload))
                with patch("urllib.request.urlopen", return_value=response) as request:
                    rows = model_catalog.fetch(provider, key="secret")
                self.assertEqual(rows[0]["id"], "example")
                self.assertNotIn("secret", request.call_args.args[0].full_url)
                self.assertNotIn("secret", json.dumps(rows))

    def test_google_paginates_and_uses_tier_key(self):
        responses = []
        for payload in ({"models": [{"name": "models/one"}], "nextPageToken": "next"},
                        {"models": [{"name": "models/two"}]}):
            response = MagicMock()
            response.__enter__.return_value = io.StringIO(json.dumps(payload))
            responses.append(response)
        with patch.dict("os.environ", {"ZUZU_GOOGLE_FREE_KEY": "private-key"}), \
             patch("urllib.request.urlopen", side_effect=responses) as request:
            rows = model_catalog.fetch("gemini", tier="free")
        self.assertEqual([row["id"] for row in rows], ["one", "two"])
        self.assertIn("pageToken=next", request.call_args.args[0].full_url)


if __name__ == "__main__":
    unittest.main()
