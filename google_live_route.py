"""Pin each Live call to one server-side key/model pair; fail over once on quota."""
import os
import time
import uuid
import threading

LOCK = threading.RLock()
CALLS = {}


def configured():
    return all(os.environ.get(f"ZUZU_GOOGLE_{tier}_{field}", "").strip()
               for tier in ("FREE", "PAID") for field in ("KEY", "MODEL"))


def is_quota(reason):
    text = str(reason).lower()
    return any(word in text for word in ("quota", "resource_exhausted", "resource exhausted",
                                         "credits are depleted", "insufficient credits", "429"))


def resolve(call_id="", failure=""):
    with LOCK:
        now = time.monotonic()
        for key in list(CALLS):
            if now - CALLS[key]["at"] > 7200:
                del CALLS[key]
        if call_id:
            if call_id not in CALLS:
                raise ValueError("Voice route expired. Start a new call.")
            route = CALLS[call_id]
            if failure and route["tier"] == "free" and is_quota(failure):
                route.update(tier="paid", key=route["paid_key"], model=route["paid_model"], reason="Free account quota exhausted")
            route["at"] = now
        else:
            if not configured():
                return None
            call_id = uuid.uuid4().hex
            route = {"tier": "free", "key": os.environ["ZUZU_GOOGLE_FREE_KEY"],
                     "model": os.environ["ZUZU_GOOGLE_FREE_MODEL"],
                     "paid_key": os.environ["ZUZU_GOOGLE_PAID_KEY"],
                     "paid_model": os.environ["ZUZU_GOOGLE_PAID_MODEL"], "at": now, "reason": ""}
            CALLS[call_id] = route
        return {**route, "id": call_id}


def public(route):
    return {key: route[key] for key in ("id", "tier", "model", "reason")}
