"""
Text to speech.

ElevenLabs when a key is present, browser speechSynthesis otherwise.

The key stays here, server-side. The browser asks /api/speak for audio and gets
mp3 bytes back — it never sees the key, so nothing leaks into devtools, the
page source, or a screen recording.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import base64
import wave
import datetime
import importlib.util
import pathlib
import tempfile
import threading
from io import BytesIO

from runtime import gemini_api_key

# Rachel — calm, British-adjacent. Override with ELEVENLABS_VOICE_ID.
DEFAULT_VOICE = "21m00Tcm4TlvDq8ikWAM"
MODEL = os.environ.get("ELEVENLABS_MODEL", "eleven_turbo_v2_5")
GEMINI_TTS_MODEL = os.environ.get("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts")
GEMINI_TTS_VOICE = os.environ.get("GEMINI_TTS_VOICE", "Kore")
GEMINI_LIVE_MODEL = os.environ.get(
    "GEMINI_LIVE_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025"
).strip()


def live_model():
    import google_live_route
    if google_live_route.configured():
        return os.environ["ZUZU_GOOGLE_FREE_MODEL"]
    return os.environ.get("GEMINI_LIVE_MODEL", GEMINI_LIVE_MODEL)
LOCAL_STT_MODEL = os.environ.get("JARVIS_STT_MODEL", "base").strip() or "base"
_local_stt_model = None
_local_stt_lock = threading.Lock()


def available():
    return tts_available()


def tts_provider():
    selected = os.environ.get("ZUZU_TTS_PROVIDER", "auto").lower()
    if selected != "auto":
        if selected == "kokoro":
            folder = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Zuzu" / "Kokoro"
            if not importlib.util.find_spec("kokoro_onnx") or not (folder / "voices-v1.0.bin").is_file() or not (folder / "kokoro-v1.0.int8.onnx").is_file():
                return "browser"
        if selected == "gemini" and not gemini_api_key("speech"):
            return "browser"
        if selected == "elevenlabs" and not os.environ.get("ELEVENLABS_API_KEY"):
            return "browser"
        if selected == "deepgram" and not os.environ.get("DEEPGRAM_API_KEY"):
            return "browser"
        return selected if selected in {"gemini", "elevenlabs", "deepgram", "kokoro", "browser"} else "browser"
    if os.environ.get("JARVIS_VOICE_MODE", "auto").lower() == "local":
        return "elevenlabs" if os.environ.get("ELEVENLABS_API_KEY") else "browser"
    if gemini_api_key():
        return "gemini"
    if os.environ.get("ELEVENLABS_API_KEY"):
        return "elevenlabs"
    return "browser"


def tts_available():
    return tts_provider() != "browser"


def stt_available():
    return bool(os.environ.get("ELEVENLABS_API_KEY"))


def local_stt_available():
    return importlib.util.find_spec("faster_whisper") is not None


def stt_provider():
    selected = os.environ.get("ZUZU_STT_PROVIDER", "auto").lower()
    if selected != "auto":
        available = {"gemini": bool(gemini_api_key("speech")), "elevenlabs": stt_available(),
                     "deepgram": bool(os.environ.get("DEEPGRAM_API_KEY")),
                     "local": local_stt_available(), "browser": True}
        return selected if available.get(selected) else "browser"
    if stt_available():
        return "elevenlabs"
    return "local" if local_stt_available() else "browser"


def live_available():
    import google_live_route
    return os.environ.get("JARVIS_VOICE_MODE", "auto").lower() != "local" and bool((google_live_route.configured() or gemini_api_key("live")) and live_model())


def create_live_token(route_id="", failure=""):
    """Create a one-use, short-lived token for a browser Gemini Live session."""
    if not live_available():
        raise RuntimeError("Gemini Live voice is not configured")
    import google_live_route
    route = google_live_route.resolve(route_id, failure)
    now = datetime.datetime.now(datetime.timezone.utc)
    iso = lambda value: value.isoformat(timespec="seconds").replace("+00:00", "Z")
    payload = {
        "uses": 1,
        "expireTime": iso(now + datetime.timedelta(minutes=30)),
        "newSessionExpireTime": iso(now + datetime.timedelta(minutes=1)),
    }
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/auth_tokens",
        data=json.dumps(payload).encode(),
        method="POST",
        headers={
            "content-type": "application/json",
            "x-goog-api-key": route["key"] if route else gemini_api_key("live"),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            token = json.loads(response.read()).get("name", "")
    except urllib.error.HTTPError as exc:
        if exc.code == 429 and route and route["tier"] == "free":
            return create_live_token(route["id"], "429 quota")
        try:
            detail = json.loads(exc.read()).get("error", {}).get("message", "")
        except Exception:
            detail = ""
        raise RuntimeError(f"Gemini Live token rejected: {detail or f'HTTP {exc.code}'}") from None
    if not token:
        raise RuntimeError("Gemini did not return a Live session token")
    return {"token": token, "model": route["model"] if route else live_model(),
            "route": google_live_route.public(route) if route else None,
            "voice": os.environ.get("GEMINI_TTS_VOICE", GEMINI_TTS_VOICE)}


def voice_id():
    if tts_provider() == "kokoro":
        return os.environ.get("ZUZU_KOKORO_VOICE", "af_heart")
    if tts_provider() == "gemini":
        return os.environ.get("GEMINI_TTS_VOICE", GEMINI_TTS_VOICE)
    if tts_provider() == "deepgram":
        return os.environ.get("DEEPGRAM_SPEAK_MODEL", "flux-hannah-en")
    return os.environ.get("ELEVENLABS_VOICE_ID", DEFAULT_VOICE)


def content_type():
    return "audio/wav" if tts_provider() in {"gemini", "kokoro"} else "audio/mpeg"


def _gemini_speak(text):
    from google_audio_models import validate
    model = validate(os.environ.get("GEMINI_TTS_MODEL", GEMINI_TTS_MODEL), "tts")
    prompt = f"Say these words as Zuzu in a relaxed conversation with a friend. For Arabic use a natural Egyptian accent and conversational rhythm. Speak only the provided dialogue:\n{text[:2500]}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_id()}}},
        },
    }
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{model}:generateContent")
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"content-type": "application/json", "x-goog-api-key": gemini_api_key("speech")})
    with urllib.request.urlopen(req, timeout=60) as response:
        data = json.loads(response.read())
    parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
    inline = next((part.get("inlineData") or part.get("inline_data") for part in parts if part.get("inlineData") or part.get("inline_data")), None)
    if not inline or not inline.get("data"):
        raise RuntimeError("Gemini TTS returned no audio")
    pcm = base64.b64decode(inline["data"])
    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(pcm)
    return output.getvalue()


_kokoro = None
_kokoro_lock = threading.Lock()


def _kokoro_speak(text):
    global _kokoro
    from pathlib import Path
    from kokoro_onnx import Kokoro
    import soundfile
    with _kokoro_lock:
        if _kokoro is None:
            import onnxruntime as ort
            folder = Path(os.environ["LOCALAPPDATA"]) / "Zuzu" / "Kokoro"
            options = ort.SessionOptions()
            options.intra_op_num_threads = min(4, os.cpu_count() or 1)
            session = ort.InferenceSession(str(folder / "kokoro-v1.0.int8.onnx"), options, providers=["CPUExecutionProvider"])
            _kokoro = Kokoro.from_session(session, str(folder / "voices-v1.0.bin"))
        ending = text.rstrip().rstrip('"”’')
        speed = 1.07 if ending.endswith("!") else 0.97 if ending.endswith("?") else 1.0
        selected = voice_id()
        language = "en-gb" if selected.startswith(("bf_", "bm_")) else "en-us"
        samples, rate = _kokoro.create(text, selected, speed=speed, lang=language)
    output = BytesIO()
    soundfile.write(output, samples, rate, format="WAV", subtype="PCM_16")
    return output.getvalue()


def speak(text):
    """Returns mp3 bytes, or raises. Caller decides what to do on failure."""
    if not tts_available():
        raise RuntimeError("no text-to-speech provider configured")
    text = (text or "").strip()
    if not text:
        raise ValueError("empty text")

    if tts_provider() == "kokoro":
        return _kokoro_speak(text)
    if tts_provider() == "gemini":
        return _gemini_speak(text)
    if tts_provider() == "deepgram":
        model = voice_id()
        expressivity = max(-2, min(2, int(os.environ.get("DEEPGRAM_EXPRESSIVITY", "0"))))
        query = urllib.parse.urlencode({"model": model, "encoding": "mp3", "expressivity": expressivity})
        req = urllib.request.Request(
            "https://api.deepgram.com/v2/speak?" + query,
            data=json.dumps({"text": text[:2500]}).encode(),
            method="POST", headers={"Authorization": "Token " + os.environ["DEEPGRAM_API_KEY"],
                                    "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.read()

    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id()}",
        data=json.dumps({
            "text": text[:2500],
            "model_id": MODEL,
            "voice_settings": {
                "stability": 0.42,          # a little variation; 0.5+ goes flat
                "similarity_boost": 0.85,
                "style": 0.25,
                "use_speaker_boost": True,
            },
        }).encode(),
        method="POST",
        headers={
            "content-type": "application/json",
            "accept": "audio/mpeg",
            "xi-api-key": os.environ["ELEVENLABS_API_KEY"],
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def transcribe_deepgram(audio, mime):
    if not audio:
        raise ValueError("empty audio")
    key = os.environ.get("DEEPGRAM_API_KEY")
    if not key:
        raise RuntimeError("Deepgram speech recognition needs an API key")
    req = urllib.request.Request(
        "https://api.deepgram.com/v1/listen?model=nova-3&language=ar-EG&smart_format=true",
        data=audio, method="POST",
        headers={"Authorization": "Token " + key, "Content-Type": mime.split(";")[0]})
    with urllib.request.urlopen(req, timeout=45) as response:
        result = json.load(response)
    channels = result.get("results", {}).get("channels") or []
    alternatives = channels[0].get("alternatives") or [] if channels else []
    return str(alternatives[0].get("transcript") or "") if alternatives else ""


def transcribe_gemini(audio, mime):
    from google_audio_models import validate
    if not audio:
        raise ValueError("empty audio")
    key = gemini_api_key("speech")
    if not key:
        raise ValueError("Google transcription requires a Gemini API key")
    model = validate(os.environ.get("GEMINI_STT_MODEL", "gemini-3.1-flash-lite"), "stt")
    body = {"systemInstruction": {"parts": [{"text": "Transcribe speech verbatim. Expect Egyptian Arabic with English code-switching. Write Arabic words in Arabic script. Preserve English words. Never answer or translate. Return only the transcript, or empty text for silence."}]},
            "contents": [{"parts": [{"inlineData": {"mimeType": mime.split(";")[0].strip(),
                                                    "data": base64.b64encode(audio).decode("ascii")}}]}]}
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                 data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=45) as response:
        result = json.load(response)
    parts = result["candidates"][0].get("content", {}).get("parts", [])
    return "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()


def transcribe(audio, mime="audio/webm"):
    """Transcribe with ElevenLabs when configured, otherwise local Whisper."""
    if not audio:
        raise ValueError("empty audio")
    if stt_provider() == "local":
        return _transcribe_local(audio, mime)
    if not stt_available():
        if not local_stt_available():
            raise RuntimeError("no speech transcription provider configured")
        return _transcribe_local(audio, mime)

    ext = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4",
           "audio/mpeg": "mp3", "audio/wav": "wav"}.get(mime.split(";")[0], "webm")
    boundary = "----jarvis" + os.urandom(8).hex()
    b = boundary.encode()

    body = b"".join([
        b"--", b, b"\r\n",
        b'Content-Disposition: form-data; name="model_id"\r\n\r\nscribe_v1\r\n',
        b"--", b, b"\r\n",
        f'Content-Disposition: form-data; name="file"; filename="turn.{ext}"\r\n'.encode(),
        f"Content-Type: {mime}\r\n\r\n".encode(),
        audio, b"\r\n",
        b"--", b, b"--\r\n",
    ])

    req = urllib.request.Request(
        "https://api.elevenlabs.io/v1/speech-to-text",
        data=body, method="POST",
        headers={
            "content-type": f"multipart/form-data; boundary={boundary}",
            "xi-api-key": os.environ["ELEVENLABS_API_KEY"],
        },
    )
    with urllib.request.urlopen(req, timeout=45) as r:
        return (json.loads(r.read()).get("text") or "").strip()


def _transcribe_local(audio, mime):
    """Use a local multilingual Whisper model when the paid voice provider is unavailable."""
    global _local_stt_model
    from faster_whisper import WhisperModel

    ext = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".mp4",
           "audio/mpeg": ".mp3", "audio/wav": ".wav"}.get(mime.split(";")[0], ".webm")
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as recorded:
        recorded.write(audio)
        path = recorded.name
    try:
        with _local_stt_lock:
            if _local_stt_model is None:
                _local_stt_model = WhisperModel(LOCAL_STT_MODEL, device="cpu", compute_type="int8")
            segments, _ = _local_stt_model.transcribe(
                path, beam_size=1, vad_filter=False,
                no_speech_threshold=0.4, condition_on_previous_text=False,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()
    finally:
        os.unlink(path)


def voices():
    """List the account's voices, so you can find an id to put in .env."""
    if not stt_available():
        return []
    req = urllib.request.Request(
        "https://api.elevenlabs.io/v2/voices",
        headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = json.loads(r.read())
    except Exception:                                  # noqa: BLE001
        return []
    return [dict(id=v.get("voice_id"), name=v.get("name"),
                 labels=v.get("labels", {}))
            for v in body.get("voices", [])]
