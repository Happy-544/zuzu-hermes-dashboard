import os
import unittest
from unittest.mock import patch
from google_audio_models import validate
import voice


class GoogleAudioModelTests(unittest.TestCase):
    def test_screenshot_swapped_models_are_rejected_before_api_calls(self):
        with patch.dict(os.environ, {"GEMINI_TTS_MODEL": "gemini-3.5-transcribe-live",
                                     "GEMINI_STT_MODEL": "gemini-2.5-flash-preview-tts"}), \
             patch.object(voice, "gemini_api_key", return_value="test"), \
             patch.object(voice.urllib.request, "urlopen") as upstream:
            with self.assertRaisesRegex(ValueError, "TTS needs"):
                voice._gemini_speak("Hello")
            with self.assertRaisesRegex(ValueError, "STT needs"):
                voice.transcribe_gemini(b"wav", "audio/wav")
            upstream.assert_not_called()

    def test_separate_models_are_valid(self):
        self.assertEqual(validate("gemini-3.1-flash-lite", "stt"), "gemini-3.1-flash-lite")
        self.assertEqual(validate("gemini-2.5-flash-preview-tts", "tts"), "gemini-2.5-flash-preview-tts")


if __name__ == "__main__":
    unittest.main()
