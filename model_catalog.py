"""Read model catalogues without generation requests or exposing credentials."""
import json
import os
import urllib.parse
import urllib.request
import urllib.error

DEFAULTS = {"openuncensored": "https://api.openuncensored.com/v1","gemini": "https://generativelanguage.googleapis.com/v1beta",
            "openai": "https://api.openai.com/v1", "anthropic": "https://api.anthropic.com/v1",
            "openrouter": "https://openrouter.ai/api/v1", "venice": "https://api.venice.ai/api/v1",
            "ollama": "http://127.0.0.1:11434"}


def fetch(provider, *, key="", endpoint="", tier=""):
    if provider not in DEFAULTS:
        raise ValueError("This provider's models are supplied by Hermes; refresh its catalogue instead.")
    if tier and (provider != "gemini" or tier not in {"free", "paid"}):
        raise ValueError("Invalid Google account")
    key = key.strip() or os.environ.get(
        f"ZUZU_GOOGLE_{tier.upper()}_KEY" if tier else f"{provider.upper()}_API_KEY", "")
    if not key and provider not in {"openrouter", "ollama", "openuncensored"}:
        raise ValueError("Enter an API key or save one first.")
    base = (endpoint.strip() or DEFAULTS[provider]).rstrip("/")
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme not in {"https", "http"} or parsed.username or parsed.password:
        raise ValueError("Invalid endpoint")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Remote endpoints require HTTPS")
    if provider == "gemini" and parsed.hostname != "generativelanguage.googleapis.com":
        raise ValueError("Google imports require the official Google endpoint")
    if provider not in {"gemini", "ollama"} and not base.endswith("/v1"):
        base += "/v1"
    headers = {"Accept": "application/json"}
    if provider == "gemini":
        headers["x-goog-api-key"] = key
    elif provider == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    elif key:
        headers["Authorization"] = "Bearer " + key
    rows, cursor = [], ""
    for _ in range(20):
        suffix = "/api/tags" if provider == "ollama" else "/models"
        params = {}
        if provider == "gemini":
            params = {"pageSize": 1000, **({"pageToken": cursor} if cursor else {})}
        elif provider == "anthropic":
            params = {"limit": 1000, **({"after_id": cursor} if cursor else {})}
        url = base + suffix + (("?" + urllib.parse.urlencode(params)) if params else "")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as exc:
            raise ValueError(f"Model import rejected (HTTP {exc.code}). Check the key and endpoint.") from None
        except (OSError, ValueError):
            raise ValueError("Could not read the provider's model catalogue. Try again.") from None
        items = payload.get("models", []) if provider in {"gemini", "ollama"} else payload.get("data", [])
        for item in items:
            if not isinstance(item, dict):
                continue
            model_id = str(item.get("name" if provider in {"gemini", "ollama"} else "id") or "")
            if provider == "gemini":
                model_id = model_id.removeprefix("models/")
            if model_id:
                rows.append({"id": model_id, "label": str(item.get("displayName") or item.get("display_name") or item.get("name") or model_id),
                             "methods": item.get("supportedGenerationMethods", [])})
        cursor = payload.get("nextPageToken", "") if provider == "gemini" else (
            payload.get("last_id", "") if provider == "anthropic" and payload.get("has_more") else "")
        if not cursor:
            break
    return sorted({row["id"]: row for row in rows}.values(), key=lambda row: row["id"])
