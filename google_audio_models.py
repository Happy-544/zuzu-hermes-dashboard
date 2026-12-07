"""Guard separate Google transcription/synthesis against incompatible Live/TTS models."""
import re


def validate(model, role):
    model = str(model or "").strip().removeprefix("models/")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,150}", model):
        raise ValueError("Enter a valid Google model ID")
    if role == "stt" and (not model.startswith("gemini-") or re.search(r"tts|live|native.audio|image|embedding|robotics", model, re.I)):
        raise ValueError("Google STT needs an audio-input text model, e.g. gemini-3.1-flash-lite. TTS and Live models cannot transcribe through this endpoint.")
    if role == "tts" and ("tts" not in model.lower() or re.search(r"transcribe|live", model, re.I)):
        raise ValueError("Google TTS needs a speech synthesis model, e.g. gemini-2.5-flash-preview-tts. Transcribe/Live models cannot synthesize through this endpoint.")
    return model
