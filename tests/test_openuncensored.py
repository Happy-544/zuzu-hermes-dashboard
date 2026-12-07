import json
import unittest
from unittest.mock import patch, MagicMock
import runtime
import workspace


class OpenUncensoredTests(unittest.TestCase):
    def test_openai_compatible_endpoint_and_secret_header(self):
        for endpoint in (None, "https://api.openuncensored.com/v1"):
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps({"choices": [{"message": {"content": "Hello"}}]}).encode()
            with patch.dict("os.environ", {"OPENUNCENSORED_API_KEY": "test-secret"}), \
                 patch.object(runtime.urllib.request, "urlopen", return_value=response) as request:
                result = list(runtime.run_provider("Hi", provider="openuncensored", model="test-model", api_base=endpoint))
            self.assertEqual(request.call_args.args[0].full_url, "https://api.openuncensored.com/v1/chat/completions")
            self.assertEqual(request.call_args.args[0].headers["Authorization"], "Bearer test-secret")
            self.assertEqual(result[-1]["t"], "complete")
            self.assertNotIn("test-secret", json.dumps(result))

    def test_registered_as_direct_provider(self):
        self.assertIn("openuncensored", workspace.MODELS)


if __name__ == "__main__":
    unittest.main()
