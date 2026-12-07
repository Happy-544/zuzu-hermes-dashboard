import io
import json
import pathlib
import unittest
import tempfile
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

import auth
import runtime
import server
import voice
import workspace


class ConversationModeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        patch = mock.patch.object(workspace, "FILE", pathlib.Path(self.temp.name) / "workspace.json")
        patch.start()
        self.addCleanup(patch.stop)
    def test_provider_catalogue_has_current_direct_model_ids(self):
        self.assertIn("gemini-2.5-flash", workspace.MODELS["gemini"])
        self.assertIn("gpt-6-astra", workspace.MODELS["openai"])
        self.assertIn("claude-opus-4-6", workspace.MODELS["anthropic"])
        self.assertIn("venice-uncensored-1-2", workspace.MODELS["venice"])
        self.assertIn("e2ee-gemma-4-26b-a4b-uncensored-p", workspace.MODELS["venice"])
        self.assertIn("qwen/qwen3.8-omni-flash-20260918", workspace.MODELS["openrouter"])

    def test_venice_uses_its_openai_compatible_api(self):
        with mock.patch.object(runtime, "PROVIDER", "venice"), \
             mock.patch.object(runtime, "MODEL", "venice-uncensored-1-2"), \
             mock.patch.dict("os.environ", {"VENICE_API_KEY": "private", "JARVIS_API_BASE": ""}, clear=False), \
             mock.patch("urllib.request.urlopen") as request:
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
            request.return_value = response
            events = list(runtime.run_provider("hello"))
        called = request.call_args.args[0]
        self.assertEqual(called.full_url, "https://api.venice.ai/api/v1/chat/completions")
        self.assertEqual(called.headers["Authorization"], "Bearer private")
        self.assertEqual(events[-1]["t"], "complete")

    def test_settings_persist_a_valid_mode_and_reject_direct_hermes(self):
        state = workspace.load()
        settings = {**state["settings"], "conversationMode": "hermes"}
        with mock.patch.object(workspace, "load", return_value=state), \
             mock.patch.object(workspace, "save") as save, \
             mock.patch.object(workspace, "_env_update"):
            workspace.action({"action": "save_settings", "settings": settings})
            self.assertEqual(save.call_args.args[0]["settings"]["conversationMode"], "hermes")

        settings.update(conversationMode="direct", provider="hermes")
        with mock.patch.object(workspace, "load", return_value=state):
            with self.assertRaisesRegex(ValueError, "configured model provider"):
                workspace.action({"action": "save_settings", "settings": settings})

    def test_hermes_gateway_catalogue_exposes_and_saves_dynamic_provider_models(self):
        live_catalogue = {
            "providers": [{
                "slug": "openai-codex", "name": "ChatGPT or Codex Subscription",
                "authenticated": True, "models": ["gpt-5.6-terra-900k"],
            }]
        }
        state = workspace.load()
        settings = {**state["settings"], "conversationMode": "hermes",
                    "provider": "openai-codex", "model": "gpt-5.6-terra-900k"}
        with mock.patch.object(workspace.hermes_api, "model_options", return_value=live_catalogue), \
             mock.patch.object(workspace, "_env_update"):
            saved = workspace.action({"action": "save_settings", "settings": settings})
        self.assertEqual(saved["settings"]["provider"], "openai-codex")
        self.assertEqual(saved["models"]["openai-codex"], ["gpt-5.6-terra-900k"])
        self.assertEqual(saved["providers"]["openai-codex"]["label"], "ChatGPT or Codex Subscription")

    def test_project_override_and_fallback_route_are_ordered(self):
        state = {
            "settings": {"provider": "gemini", "model": "gemini-2.5-flash",
                         "fallbacks": [{"provider": "openrouter", "model": "openrouter/auto"}],
                         "providerSettings": {"venice": {"endpoint": "https://api.venice.ai/api"}}},
            "selectedProject": "p1",
            "projects": [{"id": "p1", "modelOverride": {"provider": "venice", "model": "venice-uncensored-1-2"}}],
        }
        route = workspace.model_route(state)
        self.assertEqual(route[0], {"provider": "venice", "model": "venice-uncensored-1-2", "apiBase": "https://api.venice.ai/api"})
        self.assertEqual(route[1]["provider"], "openrouter")

    def test_model_console_contains_voice_fallback_project_and_provider_controls(self):
        html = pathlib.Path(server.UI / "index.html").read_text(encoding="utf-8")
        for control in ("voiceEngine", "fallbackChain", "projectProvider", "providerSettings"):
            self.assertIn(f'id="{control}"', html)

    def test_model_console_uses_gateway_provider_metadata_and_limits_direct_mode(self):
        js = pathlib.Path(server.UI / "app.js").read_text(encoding="utf-8")
        self.assertIn("providers", js)
        self.assertIn("WS.directProviders", js)

    def test_direct_mode_calls_selected_model_without_hermes_or_commands(self):
        handler = object.__new__(server.Handler)
        handler.wfile = io.BytesIO()
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        state = workspace.load()
        state["settings"]["conversationMode"] = "direct"
        events = iter(({"t": "delta", "text": "direct answer"}, {"t": "complete", "ms": 1}))
        with mock.patch.object(workspace, "load", return_value=state), \
             mock.patch.object(runtime, "run_provider", return_value=events) as direct, \
             mock.patch.object(server.hermes_api, "run_hermes") as hermes, \
             mock.patch.object(server.commands, "handle") as commands:
            handler._stream_run(json.dumps({"message": "hello"}).encode())
        direct.assert_called_once()
        hermes.assert_not_called()
        commands.assert_not_called()
        output = handler.wfile.getvalue().decode()
        self.assertIn("direct answer", output)

    def test_private_chat_skips_saved_history_memory_and_hermes(self):
        handler = object.__new__(server.Handler)
        handler.wfile = io.BytesIO()
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        candidate = {"provider": "venice", "model": "private-test-model", "apiBase": None}
        events = iter(({"t": "status", "detail": "ready"},
                       {"t": "delta", "text": "أهلاً"}, {"t": "complete", "ms": 1}))
        with mock.patch.object(workspace, "effective_model_settings", return_value=candidate), \
             mock.patch.object(runtime, "run_provider", return_value=events) as direct, \
             mock.patch.object(workspace, "agent_context") as memory, \
             mock.patch.object(server.conversations, "resolve") as resolve, \
             mock.patch.object(server.conversations, "add") as add, \
             mock.patch.object(server.hermes_api, "run_hermes") as hermes:
            handler._stream_run(json.dumps({"private": True, "message": "مرحبا",
                "private_history": [{"role": "user", "content": "سؤال سابق"}]}).encode())
        direct.assert_called_once()
        self.assertEqual(direct.call_args.kwargs["history"], [{"role": "user", "content": "سؤال سابق"}])
        memory.assert_not_called()
        resolve.assert_not_called()
        add.assert_not_called()
        hermes.assert_not_called()
        output = handler.wfile.getvalue().decode()
        self.assertIn("أهلاً", json.loads(output.splitlines()[1])["text"])
        self.assertIn('"tools": 0', output)

    def test_private_live_token_has_no_saved_context_or_tools(self):
        handler = object.__new__(server.Handler)
        handler.path = "/api/live-token"
        handler.headers = {"Content-Type": "application/json"}
        handler._host_ok = mock.Mock(return_value=True)
        handler._origin_ok = mock.Mock(return_value=True)
        handler._token_ok = mock.Mock(return_value=True)
        handler._csrf_ok = mock.Mock(return_value=True)
        handler._read = mock.Mock(return_value=b'{"private":true}')
        handler._json = mock.Mock(side_effect=lambda data, *args, **kwargs: data)
        state = workspace.load()
        state["settings"].update(conversationMode="hybrid", voiceEngine="gemini-live")
        state["memory"] = [{"content": "PRIVATE_MEMORY_MARKER"}]
        with mock.patch.object(workspace, "load", return_value=state), \
             mock.patch.object(voice, "create_live_token", return_value={"token": "mock-token", "model": "mock-live"}), \
             mock.patch.object(workspace, "agent_context") as memory, \
             mock.patch.object(server.conversations, "resolve") as resolve, \
             mock.patch.object(server.conversations, "context") as context:
            result = handler.do_POST()
        self.assertEqual(result["tools"], [])
        self.assertNotIn("PRIVATE_MEMORY_MARKER", result["system"])
        memory.assert_not_called()
        resolve.assert_not_called()
        context.assert_not_called()

    def test_private_controls_and_voice_variants_are_in_ui(self):
        html = pathlib.Path(server.UI / "index.html").read_text(encoding="utf-8")
        js = pathlib.Path(server.UI / "app.js").read_text(encoding="utf-8")
        for control in ("privateConversation", "privateConversationTop", "endPrivateSession",
                        "geminiVoiceChoice", "kokoroVoice", "deepgramVoice", "browserVoice"):
            self.assertIn(f'id="{control}"', html)
        self.assertIn("if(privateMode)return transmitPrivate(message,options)", js)
        self.assertIn("if(privateMode)return;", js)

    def test_hermes_voice_uses_server_tts_and_google_transcription(self):
        state = workspace.load()
        state["settings"]["conversationMode"] = "hermes"
        workspace.save(state)
        with mock.patch.object(auth, "FILE", pathlib.Path(self.temp.name) / "auth.json"), \
             mock.patch.object(voice, "gemini_api_key", return_value="test-key"), \
             mock.patch.object(voice, "tts_provider", return_value="kokoro"), \
             mock.patch.object(voice, "transcribe_gemini", return_value="افتح الملف") as transcribe, \
             mock.patch.object(server.hermes_api, "health", return_value={"connected": True, "pending": False, "detail": "ready"}), \
             mock.patch.object(server.hermes_api, "toolsets", return_value=[]):
            auth.SESSIONS.clear(); auth.ATTEMPTS.clear()
            http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            old_port, server.PORT = server.PORT, http.server_address[1]
            threading.Thread(target=http.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.PORT}"
            try:
                enroll = urllib.request.Request(base + "/api/enroll", data=json.dumps({"password": "long owner password"}).encode(),
                    headers={"Origin": base, "Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(enroll) as response:
                    cookie = response.headers["Set-Cookie"].split(";", 1)[0]
                    csrf = json.load(response)["csrf"]
                with urllib.request.urlopen(urllib.request.Request(base + "/api/status", headers={"Cookie": cookie})) as response:
                    status = json.load(response)
                listen = urllib.request.Request(base + "/api/listen", data=b"sample wav", method="POST",
                    headers={"Origin": base, "Cookie": cookie, "X-Zuzu-CSRF": csrf, "Content-Type": "audio/wav"})
                with urllib.request.urlopen(listen) as response:
                    transcript = json.load(response)
            finally:
                http.shutdown(); http.server_close(); server.PORT = old_port
        self.assertEqual(status["stt"], "gemini")
        self.assertEqual(status["tts"], "kokoro")
        self.assertFalse(status["live_voice"])
        self.assertEqual(transcript["text"], "افتح الملف")
        transcribe.assert_called_once_with(b"sample wav", "audio/wav")


if __name__ == "__main__":
    unittest.main()
