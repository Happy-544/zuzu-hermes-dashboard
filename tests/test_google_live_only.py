import os
import unittest
from unittest import mock

import media
import memory_auto
import runtime
import voice
import workspace


class GoogleLiveOnlyTests(unittest.TestCase):
    def test_only_live_can_read_google_key(self):
        with mock.patch.dict(os.environ, {"ZUZU_GOOGLE_LIVE_ONLY": "1", "GEMINI_API_KEY": "test-only-key",
                                       "ZUZU_GOOGLE_FREE_KEY": "", "ZUZU_GOOGLE_PAID_KEY": "", "GEMINI_LIVE_MODEL": "gemini-3.8-live", "ZUZU_TTS_PROVIDER": "auto"}):
            self.assertEqual(runtime.gemini_api_key(), "")
            self.assertEqual(runtime.gemini_api_key("live"), "test-only-key")
            self.assertFalse(runtime.gemini_available())
            self.assertEqual(voice.live_model(), "gemini-3.8-live")
            self.assertEqual(runtime.gemini_api_key("speech"), "test-only-key")
            self.assertTrue(voice.live_available())
            self.assertNotEqual(voice.tts_provider(), "gemini")
            with mock.patch.object(memory_auto.urllib.request, "urlopen") as request:
                self.assertIsNone(memory_auto._gemini("Remember this"))
                request.assert_not_called()
            with self.assertRaises(RuntimeError):
                media._key()

    def test_settings_cannot_route_other_google_models(self):
        with mock.patch.dict(os.environ, {"ZUZU_GOOGLE_LIVE_ONLY": "1"}):
            with self.assertRaisesRegex(ValueError, "reserved"):
                workspace.action({"action": "save_settings", "settings": {"provider": "gemini"}})
            with self.assertRaisesRegex(ValueError, "reserved"):
                workspace.action({"action": "set_project_model", "provider": "gemini"})

    def test_memory_uses_selected_venice_model_without_google(self):
        selected = {"provider": "venice", "model": "selected-model", "apiBase": ""}
        events = iter([{"t": "delta", "text": '{"ops": []}'}, {"t": "complete"}])
        with mock.patch.dict(os.environ, {"ZUZU_GOOGLE_LIVE_ONLY": "1", "VENICE_API_KEY": "test-only-key"}), \
             mock.patch.object(workspace, "effective_model_settings", return_value=selected), \
             mock.patch.object(runtime, "run_provider", return_value=events) as call, \
             mock.patch.object(memory_auto, "_gemini") as google:
            self.assertEqual(memory_auto.ai_ops("I like coffee", "Okay", []), [])
            self.assertEqual(call.call_args.args[2:4], ("venice", "selected-model"))
            google.assert_not_called()


if __name__ == "__main__":
    unittest.main()
