"""Image and video creation with Google's Gemini API (the same key Zuzu's voice uses).

Images return in a few seconds. Videos are long-running: the job is started, polled in
the background, saved to uploads/ and announced when ready.
"""
import base64
import json
import os
import pathlib
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import personal
import runtime
import workspace

BASE = "https://generativelanguage.googleapis.com/v1beta/"
IMAGE_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image").strip()
VIDEO_MODEL = os.environ.get("GEMINI_VIDEO_MODEL", "veo-3.1-fast-generate-preview").strip()
VENICE_BASE = "https://api.venice.ai/api/v1/"
JOBS = {}
LOCK = threading.Lock()


def _key():
    if os.environ.get("ZUZU_GOOGLE_LIVE_ONLY") == "1":
        raise RuntimeError("Google image and video generation is disabled; Google is reserved for Gemini Live voice")
    key = runtime.gemini_api_key()
    if not key:
        raise RuntimeError("A Gemini API key is needed to create images and videos")
    return key


def _call(path, body=None, timeout=90):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET",
                                 headers={"content-type": "application/json", "x-goog-api-key": _key()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("error", {}).get("message", "")
        except Exception:  # noqa: BLE001
            detail = ""
        raise RuntimeError(f"Google rejected the request: {detail or f'HTTP {exc.code}'}") from None


def _slug(prompt):
    words = "".join(c if c.isalnum() else " " for c in prompt.lower()).split()[:5]
    return "_".join(words) or "creation"


def _venice(path, body, timeout=90, binary=False):
    key = os.environ.get("VENICE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Add your Venice API key in Models → Provider settings")
    req = urllib.request.Request(VENICE_BASE + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = response.read()
            if binary:
                return data, response.headers.get("Content-Type", "")
            parsed = json.loads(data)
            if path == "image/generate" and isinstance(parsed, dict):
                parsed["_venice_blurred"] = response.headers.get("x-venice-is-blurred", "false").lower() == "true"
                parsed["_venice_content_violation"] = response.headers.get("x-venice-is-content-violation", "false").lower() == "true"
            return parsed
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Venice HTTP {exc.code}: {exc.read(400).decode('utf-8', 'replace')}") from None


def _venice_get(path, timeout=30):
    key = os.environ.get("VENICE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Add your Venice API key in Models → Provider settings")
    req = urllib.request.Request(VENICE_BASE + path, method="GET", headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read())


_CAPS = {}


def _caps(model):
    """Allowed parameter set for a video model, from Venice's own model list."""
    if not _CAPS:
        try:
            for item in _venice_get("models?type=video").get("data", []):
                _CAPS[item.get("id")] = (item.get("model_spec") or {}).get("constraints") or {}
        except Exception:  # noqa: BLE001
            return None
    return _CAPS.get(model)


def _resolution(model, value):
    res = str(value or "480p").strip().lower()
    caps = _caps(model) or {}
    allowed = caps.get("resolutions") or []
    if allowed:
        wanted = [r for r in allowed if r.lower() == res]
        if wanted:
            return wanted[0]
        return allowed[len(allowed) // 2]
    # MiniMax's Venice enum uses an uppercase P even when model discovery is unavailable.
    return res.upper() if model.startswith("minimax-h3-max-turbo-") else res


def _duration(model, value):
    caps = _caps(model) or {}
    allowed = caps.get("durations") or []
    want = int(value or 5)
    if not 1 <= want <= 30:
        raise ValueError("Video duration must be 1–30 seconds")
    if not allowed:
        return f"{want}s"
    if f"{want}s" in allowed:
        return f"{want}s"
    best = min(allowed, key=lambda d: abs(int(d.strip("s")) - want))
    return best


def _video_body(model, options, prompt=None):
    """Build a queue/quote body using only the parameters this model accepts."""
    caps = _caps(model) or {}
    body = {"model": model, "duration": _duration(model, options.get("duration")),
            "resolution": _resolution(model, options.get("resolution"))}
    if prompt is not None:
        body["prompt"] = prompt
    if caps.get("audio") and caps.get("audio_configurable"):
        body["audio"] = bool(options.get("audio", True))
    ratios = caps.get("aspect_ratios") or []
    if ratios:
        want = str(options.get("aspectRatio") or ("adaptive" if "adaptive" in ratios else ratios[0]))
        body["aspect_ratio"] = want if want in ratios else ratios[0]
    return body


def quote_video(options):
    model = str(options.get("model") or "").strip()
    if not model or len(model) > 160:
        raise ValueError("Select a video model")
    duration = int(options.get("duration") or 5)
    if not 1 <= duration <= 30:
        raise ValueError("Video duration must be 1–30 seconds")
    data = _venice("video/quote", _video_body(model, options))
    return {"quote": float(data["quote"]), "currency": "USD", "model": model}


def create_image(prompt, options=None):
    prompt = str(prompt or "").strip()[:2000]
    if not prompt:
        raise ValueError("Describe the image you want")
    options = options or {}
    if options.get("provider", "gemini") not in {"venice", "gemini"}:
        raise ValueError("Image provider must be Venice or Gemini")
    model = str(options.get("model") or IMAGE_MODEL).strip()[:160]
    if not model:
        raise ValueError("Select an image model")
    if options.get("provider") == "venice":
        body = {"model": model, "prompt": prompt, "format": "png", "variants": 1,
                "safe_mode": False}
        if options.get("negativePrompt"):
            body["negative_prompt"] = str(options["negativePrompt"])[:1500]
        if options.get("aspectRatio"):
            body["aspect_ratio"] = str(options["aspectRatio"])
        result = _venice("image/generate", body)
        if result.get("_venice_blurred") or result.get("_venice_content_violation"):
            raise RuntimeError("Venice filtered this image; it cannot be repaired by enlarging it. Try a different image model or prompt.")
        images = result.get("images") or []
        if not images:
            raise RuntimeError("Venice returned no image")
        resolution = str(options.get("resolution") or "1K")
        image_data = base64.b64decode(images[0])
        if resolution in {"2K", "4K"}:
            scale = 2 if resolution == "2K" else 4
            image_data, mime = _venice("image/upscale", {"image": images[0], "scale": scale, "creativity": 0.01},
                                       timeout=180, binary=True)
            if "image/png" not in mime or not image_data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise RuntimeError("Venice upscale returned no PNG image")
        saved = workspace.store_upload(f"image_{_slug(prompt)}.png", image_data)
        return {**saved, "kind": "image", "prompt": prompt, "model": model, "resolution": resolution}
    config = {"responseModalities": ["IMAGE", "TEXT"]}
    if options.get("resolution") in {"1K", "2K", "4K"}:
        config["imageConfig"] = {"imageSize": options["resolution"]}
    data = _call(f"models/{urllib.parse.quote(model, safe='-.')}:generateContent", {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": config})
    parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
    image = next((p.get("inlineData") or p.get("inline_data") for p in parts if p.get("inlineData") or p.get("inline_data")), None)
    if not image:
        note = " ".join(p.get("text", "") for p in parts).strip()
        raise RuntimeError(note[:200] or "The model returned no image")
    ext = ".jpg" if "jpeg" in image.get("mimeType", "") else ".png"
    saved = workspace.store_upload(f"image_{_slug(prompt)}{ext}", base64.b64decode(image["data"]))
    return {**saved, "kind": "image", "prompt": prompt}


def create_video(prompt, options=None):
    prompt = str(prompt or "").strip()[:2000]
    if not prompt:
        raise ValueError("Describe the video you want")
    options = options or {}
    if options.get("provider", "gemini") not in {"venice", "gemini"}:
        raise ValueError("Video provider must be Venice or Gemini")
    model = str(options.get("model") or VIDEO_MODEL).strip()[:160]
    if options.get("provider") == "venice":
        quote = quote_video(options)
        body = _video_body(model, options, prompt)
        if "image-to-video" in model:
            start = str(options.get("startImage") or "")
            name = pathlib.PurePosixPath(start).name
            path = (workspace.UPLOADS / name).resolve()
            if not start.startswith("/uploads/") or path.parent != workspace.UPLOADS.resolve() or not path.is_file():
                raise ValueError("Upload a starting image for image-to-video")
            if path.stat().st_size > 8 * 1024 * 1024 or path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                raise ValueError("Starting image must be JPG, PNG or WebP under 8 MB")
            mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[path.suffix.lower()]
            body["image_url"] = f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"
        else:
            body.setdefault("aspect_ratio", str(options.get("aspectRatio") or "16:9"))
        op = _venice("video/queue", body)
        queue_id = op.get("queue_id")
        if not queue_id:
            raise RuntimeError("Venice did not queue the video")
        job = {"id": uuid.uuid4().hex[:8], "prompt": prompt, "status": "working", "model": model,
               "queue_id": queue_id, "download_url": op.get("download_url"), "quote": quote["quote"], "started": time.time()}
        with LOCK:
            JOBS[job["id"]] = job
        threading.Thread(target=_poll_venice_video, args=(job,), daemon=True).start()
        return {k: v for k, v in job.items() if k not in {"queue_id", "download_url"}}
    parameters = {"aspectRatio": str(options.get("aspectRatio") or "16:9")}
    if options.get("duration"):
        parameters["durationSeconds"] = int(options["duration"])
    if options.get("resolution"):
        parameters["resolution"] = str(options["resolution"])
    op = _call(f"models/{urllib.parse.quote(model, safe='-.')}:predictLongRunning",
               {"instances": [{"prompt": prompt}], "parameters": parameters})
    job = {"id": uuid.uuid4().hex[:8], "prompt": prompt, "status": "working", "operation": op.get("name"), "started": time.time()}
    if not job["operation"]:
        raise RuntimeError("Google did not start the video job")
    with LOCK:
        JOBS[job["id"]] = job
    threading.Thread(target=_poll_video, args=(job,), daemon=True).start()
    return {k: v for k, v in job.items() if k != "operation"}


def _poll_venice_video(job, interval=10, limit=900):
    deadline = time.time() + limit
    try:
        while time.time() < deadline:
            time.sleep(interval)
            data, content_type = _venice("video/retrieve", {"model": job["model"], "queue_id": job["queue_id"]},
                                         timeout=120, binary=True)
            if "video/" in content_type:
                video = data
            else:
                status = json.loads(data)
                if status.get("status") != "COMPLETED":
                    continue
                url = job.get("download_url") or status.get("download_url")
                if not url:
                    raise RuntimeError("Venice marked video complete but returned no download URL")
                with urllib.request.urlopen(url, timeout=180) as response:
                    video = response.read()
            saved = workspace.store_upload(f"video_{_slug(job['prompt'])}.mp4", video)
            job.update(status="done", url=saved["url"], name=saved["name"])
            personal.announce("media", "Your video is ready", {"url": saved["url"], "kind": "video"})
            return
        raise RuntimeError("Video took longer than 15 minutes")
    except Exception as exc:
        job.update(status="failed", error=str(exc)[:200])
        personal.announce("media", f"Video failed: {str(exc)[:120]}", {"kind": "error"})


def _poll_video(job, interval=10, limit=900):
    deadline = time.time() + limit
    try:
        while time.time() < deadline:
            time.sleep(interval)
            op = _call(job["operation"])
            if not op.get("done"):
                continue
            if op.get("error"):
                raise RuntimeError(op["error"].get("message", "video failed"))
            samples = (op.get("response", {}).get("generateVideoResponse", {}).get("generatedSamples") or [])
            uri = samples[0]["video"]["uri"] if samples else ""
            if not uri:
                raise RuntimeError("Google returned no video")
            req = urllib.request.Request(uri, headers={"x-goog-api-key": _key()})
            with urllib.request.urlopen(req, timeout=180) as response:
                saved = workspace.store_upload(f"video_{_slug(job['prompt'])}.mp4", response.read())
            job.update(status="done", url=saved["url"], name=saved["name"])
            personal.announce("media", f"Your video is ready: {job['prompt'][:80]}", {"url": saved["url"], "kind": "video"})
            return
        raise RuntimeError("video took longer than 15 minutes")
    except Exception as exc:  # noqa: BLE001
        job.update(status="failed", error=str(exc)[:200])
        personal.announce("media", f"The video could not be created: {str(exc)[:120]}", {"kind": "error"})


def jobs():
    with LOCK:
        active = [{k: v for k, v in j.items() if k != "operation"} for j in JOBS.values()]
    # Finished videos remain available after a server restart, when JOBS is empty.
    seen = {j.get("url") for j in active}
    saved = sorted(workspace.UPLOADS.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)[:20]
    for path in saved:
        url = f"/uploads/{urllib.parse.quote(path.name)}"
        if url not in seen:
            label = path.stem.split("_video_", 1)[-1].replace("_", " ")
            active.append({"id": f"saved:{path.name}", "prompt": label or "Saved video",
                           "status": "done", "url": url, "name": path.name,
                           "started": path.stat().st_mtime})
    return sorted(active, key=lambda j: j.get("started", 0))
