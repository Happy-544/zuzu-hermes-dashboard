"""Zuzu's local, authenticated Hermes gateway transport."""
import json
import os
import queue
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


_ACTIVE_STREAMS = set()
_ACTIVE_LOCK = threading.Lock()


def cancel_active():
    """Close every open Hermes chat stream; returns True if one was running."""
    with _ACTIVE_LOCK:
        streams = list(_ACTIVE_STREAMS)
        _ACTIVE_STREAMS.clear()
    for stream in streams:
        stream.zuzu_cancelled = True
        # urllib reads are not reliably interruptible on Windows. Close in a
        # daemon thread so the request handler can return immediately while
        # the transport teardown continues in the background.
        threading.Thread(target=_close_stream, args=(stream,), daemon=True).start()
    return bool(streams)


def _close_stream(stream):
    try:
        stream.close()
    except Exception:  # noqa: BLE001
        pass


def configured():
    return bool(os.environ.get("HERMES_API_KEY", ""))


def _base():
    base = (os.environ.get("HERMES_API_BASE") or "http://127.0.0.1:8642").rstrip("/")
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"}:
        raise RuntimeError("Hermes API must bind to this computer's loopback address")
    return base


def _request(path, body=None, *, timeout=10):
    headers = {"Authorization": "Bearer " + os.environ["HERMES_API_KEY"],
               "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(_base() + path, data=data, headers=headers,
                                 method="POST" if body is not None else "GET")
    return urllib.request.urlopen(req, timeout=timeout)


def health():
    if not configured():
        return {"connected": False, "pending": False, "detail": "Hermes API key is not configured"}
    try:
        with _request("/v1/models", timeout=3) as response:
            content_type = response.headers.get("Content-Type", "").lower()
            if "json" not in content_type:
                raise RuntimeError("Hermes API endpoint returned a web page; check HERMES_API_BASE")
            result = json.load(response)
        return {"connected": bool(result.get("data")), "pending": False, "detail": "Hermes API ready"}
    except urllib.error.HTTPError as exc:
        return {"connected": False, "pending": False, "detail": f"Hermes API HTTP {exc.code}"}
    except RuntimeError as exc:
        return {"connected": False, "pending": False, "detail": str(exc)}
    except (OSError, ValueError) as exc:
        return {"connected": False, "pending": False, "detail": f"Hermes API unavailable: {type(exc).__name__}"}


def model_options():
    """Return the authenticated model catalogue exposed by Hermes.

    The dashboard uses this as an optional live catalogue.  Older Hermes
    gateways only expose ``/v1/models`` (rather than a provider catalogue), so
    normalize that response instead of letting the settings page fail when the
    endpoint is absent or temporarily unavailable.
    """
    try:
        with _request("/v1/models", timeout=4) as response:
            payload = json.load(response)
        models = payload.get("data", []) if isinstance(payload, dict) else []
        grouped = {}
        for item in models if isinstance(models, list) else []:
            if not isinstance(item, dict):
                continue
            model_id = str(item.get("id") or "").strip()
            if not model_id:
                continue
            slug = str(item.get("provider") or item.get("owned_by") or "hermes").strip().lower()
            entry = grouped.setdefault(slug, {"slug": slug, "name": slug.replace("-", " ").title(),
                                               "models": [], "authenticated": True, "source": "hermes"})
            if model_id not in entry["models"]:
                entry["models"].append(model_id)
        return {"providers": list(grouped.values())}
    except (OSError, ValueError, RuntimeError, KeyError):
        return {"providers": []}


def toolsets():
    try:
        with _request("/v1/toolsets", timeout=4) as response:
            items = json.load(response).get("data", [])
        return [f"{'✓ enabled' if item.get('enabled') else '○ disabled'} {item.get('name', 'tool')} {item.get('label', '')}"
                for item in items if item.get("configured") or item.get("enabled")]
    except (OSError, ValueError, RuntimeError):
        return []


def messages(session_id):
    if not session_id:
        return []
    result, offset = [], 0
    while True:
        path = ("/api/sessions/" + urllib.parse.quote(session_id, safe="")
                + f"/messages?limit=500&order=oldest&offset={offset}")
        with _request(path, timeout=6) as response:
            data = json.load(response).get("data", [])
        result.extend({"role": item.get("role"), "content": item.get("content", ""),
                       "timestamp": item.get("timestamp")}
                      for item in data if item.get("role") in {"user", "assistant"})
        if len(data) < 500:
            return result
        offset += len(data)


def create_session(title, system):
    # Hermes requires globally unique titles, while UI chat names such as
    # "General" are intentionally reusable. A disconnected first turn can
    # also leave a valid Hermes session before Zuzu has persisted its ID.
    base = (str(title or "Zuzu chat").strip() or "Zuzu chat")[:80]
    internal_title = f"{base} · {int(time.time())}-{secrets.token_hex(3)}"
    with _request("/api/sessions", {"title": internal_title, "source": "api_server",
                                    "system_prompt": system}, timeout=10) as response:
        item = json.load(response)
    session = item.get("session") or item
    sid = session.get("id")
    if not sid:
        raise RuntimeError("Hermes did not return a session ID")
    return sid


def run_hermes(message, session_id=None, system=None, *, title="Zuzu chat", provider=None, model=None):
    """Yield dashboard NDJSON events from Hermes' native session SSE."""
    started = time.monotonic()
    sid = session_id or create_session(title, system or "")
    body = {"message": message, "system_message": system or ""}
    if provider and model:
        body.update(provider=provider, model=model, require_model_lock=True)
    yield {"t": "status", "runtime": "hermes-api", "model": model or "Hermes profile default",
           "session_id": sid, "tools": 0, "profile": os.environ.get("HERMES_PROFILE", "default")}
    path = "/api/sessions/" + urllib.parse.quote(sid, safe="") + "/chat/stream"
    saw_delta = False
    final_text = ""
    terminal = None
    failure = ""
    response = None
    try:
        response = _request(path, body, timeout=180)
        with _ACTIVE_LOCK:
            _ACTIVE_STREAMS.add(response)
        incoming = queue.Queue()

        def read_stream():
            try:
                for item in response:
                    incoming.put(("line", item))
            except BaseException as exc:  # noqa: BLE001
                incoming.put(("error", exc))
            finally:
                incoming.put(("done", None))

        threading.Thread(target=read_stream, daemon=True).start()
        event_name = ""
        last_heartbeat = time.monotonic()
        while True:
            if time.monotonic() - started > 900:
                raise RuntimeError("Hermes response exceeded 15 minutes; check the action before retrying")
            if getattr(response, "zuzu_cancelled", False):
                raise OSError("cancelled by user")
            try:
                item_type, raw = incoming.get(timeout=0.1)
            except queue.Empty:
                if time.monotonic() - last_heartbeat >= 5:
                    last_heartbeat = time.monotonic()
                    yield {"t": "heartbeat", "ms": int((last_heartbeat - started) * 1000)}
                continue
            if item_type == "done":
                break
            if item_type == "error":
                raise raw
            if item_type == "line":
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.startswith("event:"):
                    event_name = line[6:].strip()
                elif line.startswith("data:"):
                    try:
                        event = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    kind = event_name or event.get("type", "")
                    if kind == "assistant.delta":
                        delta = event.get("delta", "")
                        if delta:
                            if not saw_delta:
                                yield {"t": "latency", "ms": int((time.monotonic() - started) * 1000)}
                                saw_delta = True
                            yield {"t": "delta", "text": delta}
                    elif kind in {"tool.started", "tool.completed", "tool.failed"}:
                        yield {"t": "tool", "phase": "use" if kind == "tool.started" else "done",
                               "name": event.get("tool_name", "tool"), "input": str(event.get("preview") or "")[:160],
                               "ok": kind != "tool.failed"}
                    elif kind == "assistant.completed":
                        final_text = event.get("content") or ""
                    elif kind in {"run.completed", "run.failed", "run.cancelled"}:
                        terminal = kind
                        if kind != "run.completed":
                            failure = str(event.get("error") or event.get("reason") or final_text or kind)[:300]
                        if event.get("usage"):
                            yield {"t": "usage", **event["usage"]}
                    elif kind == "error":
                        terminal = "run.failed"
                        failure = str(event.get("message") or "Hermes run failed")[:300]
                    if terminal:
                        break
                elif not line:
                    event_name = ""
        if terminal == "run.completed":
            if not saw_delta and final_text:
                yield {"t": "delta", "text": final_text}
            yield {"t": "complete", "session_id": sid, "ms": int((time.monotonic() - started) * 1000)}
        elif provider and model and not saw_delta and terminal == "run.failed" and ("404" in failure or "not found" in failure.lower() or "model" in failure.lower()):
            yield from run_hermes(message, sid, system, title=title, provider=None, model=None)
        else:
            yield {"t": "error", "message": failure if terminal in {"run.failed", "run.cancelled"} else "Hermes ended without completing the turn"}
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            payload = json.loads(exc.read())
            detail = str((payload.get("error") or {}).get("message") or "")[:180]
        except (ValueError, OSError, AttributeError):
            pass
        yield {"t": "error", "message": detail or f"Hermes API HTTP {exc.code}"}
    except (OSError, ValueError, RuntimeError, AttributeError) as exc:
        if getattr(response, "zuzu_cancelled", False):
            yield {"t": "error", "message": "Stopped by user."}
        else:
            yield {"t": "error", "message": f"Hermes API disconnected: {type(exc).__name__}"}
    finally:
        with _ACTIVE_LOCK:
            _ACTIVE_STREAMS.discard(response)
        if response is not None:
            threading.Thread(target=_close_stream, args=(response,), daemon=True).start()
