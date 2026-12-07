import unittest
from unittest.mock import patch

import voice


class VoiceSelectionTests(unittest.TestCase):
    def test_kokoro_voice_is_selected_from_settings(self):
        with patch.dict("os.environ", {"ZUZU_KOKORO_VOICE": "bf_emma"}), patch.object(voice, "tts_provider", return_value="kokoro"):
            self.assertEqual(voice.voice_id(), "bf_emma")

    def test_deepgram_requires_key(self):
        with patch.dict("os.environ", {"ZUZU_STT_PROVIDER": "deepgram", "ZUZU_TTS_PROVIDER": "deepgram",
                                     "DEEPGRAM_API_KEY": ""}):
            self.assertEqual(voice.stt_provider(), "browser")
            self.assertEqual(voice.tts_provider(), "browser")

    def test_deepgram_uses_selected_voice_when_configured(self):
        with patch.dict("os.environ", {"ZUZU_TTS_PROVIDER": "deepgram", "DEEPGRAM_API_KEY": "test",
                                     "DEEPGRAM_SPEAK_MODEL": "flux-brooke-en"}):
            self.assertEqual(voice.tts_provider(), "deepgram")
            self.assertEqual(voice.voice_id(), "flux-brooke-en")


if __name__ == "__main__":
    unittest.main()
