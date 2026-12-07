import io
import json
import unittest
from unittest.mock import MagicMock, patch
import server


class TaskIndependenceTests(unittest.TestCase):
    def test_task_survives_browser_disconnect_and_uses_native_hermes(self):
        handler = object.__new__(server.Handler)
        handler.wfile = MagicMock()
        handler.wfile.write.side_effect = BrokenPipeError("voice page closed")
        handler.send_response = MagicMock()
        handler.send_header = MagicMock()
        handler.end_headers = MagicMock()
        state = {"settings": {"conversationMode": "direct", "provider": "gemini"}, "projects": []}
        conversations = MagicMock()
        conversations.resolve.return_value = ("home", "chat", None)
        conversations.context.return_value = "context"
        conversations.start.return_value = True
        events = [{"t": "delta", "text": "working"}, {"t": "complete", "ms": 1}]
        with patch.object(server, "conversations", conversations), \
             patch.object(server.workspace, "load", return_value=state), \
             patch.object(server.workspace, "effective_model_settings", return_value={"provider": "gemini", "model": "not-for-tasks"}), \
             patch.object(server, "persona", return_value="persona"), \
             patch.object(server.commands, "handle", return_value=None), \
             patch.object(server.hermes_api, "configured", return_value=True), \
             patch.object(server.hermes_api, "run_hermes", return_value=iter(events)) as hermes, \
             patch.object(server.runtime, "run_provider") as direct, \
             patch.object(server.runtime, "run_gemini") as google:
            handler._stream_run(json.dumps({"message": "Run my task", "hermes_task": True}).encode())
        self.assertEqual(hermes.call_args.kwargs["provider"], None)
        self.assertEqual(hermes.call_args.kwargs["model"], None)
        self.assertEqual(conversations.event.call_args_list[-1].args[1]["t"], "complete")
        direct.assert_not_called()
        google.assert_not_called()


if __name__ == "__main__":
    unittest.main()
