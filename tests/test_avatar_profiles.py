import pathlib
import tempfile
import unittest
from unittest import mock

import server
import workspace


class AvatarProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patch = mock.patch.object(workspace, "FILE", pathlib.Path(temp.name) / "workspace.json")
        patch.start()
        self.addCleanup(patch.stop)

    def test_switching_avatar_preserves_zuzu_persona_and_voice_map(self):
        state = workspace.load()
        state["settings"].update(provider="venice", model="deepseek-v4-1-flash-uncensored",
            persona="Existing Zuzu personality", avatar="mira", voice="Zephyr",
            avatarPersonas={"mira": "Mira's own personality"},
            avatarVoices={"zuzu": {"gemini": "Aoede", "kokoro": "af_sarah", "deepgram": "flux-hannah-en"}})
        with mock.patch.object(workspace, "load", return_value=state), \
             mock.patch.object(workspace, "_env_update"), \
             mock.patch.object(workspace.hermes_api, "model_options", return_value={"providers": []}):
            saved = workspace.action({"action": "save_settings", "settings": state["settings"]})
        settings = saved["settings"]
        self.assertEqual(settings["avatar"], "mira")
        self.assertEqual(settings["persona"], "Existing Zuzu personality")
        self.assertEqual(settings["avatarPersonas"]["mira"], "Mira's own personality")
        self.assertEqual(settings["avatarVoices"]["zuzu"]["gemini"], "Aoede")

    def test_private_voice_uses_selected_name_and_own_persona(self):
        state = workspace.load()
        state["settings"].update(avatar="adam", persona="ZUZU_SECRET_PERSONA",
            avatarPersonas={"adam": "Brief and calm."}, avatarNames={"adam": "Omar"})
        with mock.patch.object(workspace, "load", return_value=state):
            prompt = server.private_voice_persona()
        self.assertIn("You are Omar", prompt)
        self.assertIn("Brief and calm", prompt)
        self.assertNotIn("ZUZU_SECRET_PERSONA", prompt)


if __name__ == "__main__":
    unittest.main()
