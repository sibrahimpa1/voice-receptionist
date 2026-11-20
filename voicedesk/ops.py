"""The front desk's side: live transfers, the callback queue and calls flagged for review."""
from __future__ import annotations

import random
import zlib
from datetime import datetime

QA_REASONS = {"slot_not_offered": "model picked a time that wasn't offered", "booking_without_confirmation": "model tried to act before the caller confirmed",
              "ungrounded_answer": "model's answer wasn't in the knowledge base", "summary_check": "model summary rejected",
              "low_confidence": "noisy line", "barge_in": "caller cut in during the options"}


def _t(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M")


def queues(calls: list, now: str) -> dict:
    n = _t(now)
    transfers, callbacks, qa = [], [], []
    for c in calls:
        rng = random.Random(zlib.crc32(c["id"].encode()))
        if c.get("handoff"):
            h = c["handoff"]
            wait = rng.randint(4, 15) if h["priority"] == "urgent" else rng.randint(12, 75)
            transfers.append({"id": c["id"], "at": c["at"], "location": c["location"], "reason": h["reason"], "priority": h["priority"],
                              "to": h["to"], "after_hours": bool(h.get("after_hours")), "answered_in": wait, "summary": c["summary"]})
        if c.get("callback"):
            cb = c["callback"]
            due = _t(cb["due"])
            status = "done" if due < n and (n - due).total_seconds() > 3 * 3600 else ("due now" if due <= n else "scheduled")
            callbacks.append({"id": c["id"], "at": c["at"], "location": c["location"], "reason": cb["reason"], "priority": cb["priority"],
                              "due": cb["due"], "phone": cb.get("phone"), "status": status, "summary": c["summary"]})
        rules = [e["rule"] for e in c["events"] if e["who"] == "rule"] + (["summary_check"] if c.get("summary_problems") else [])
        flags = [QA_REASONS[r] for r in rules if r in QA_REASONS]
        if flags:
            qa.append({"id": c["id"], "at": c["at"], "location": c["location"], "flags": flags, "outcome": c["outcome"],
                       "status": "reviewed" if _t(c["at"]) < n.replace(hour=0) else "to review"})
    pri = {"urgent": 0, "normal": 1}
    transfers.sort(key=lambda x: x["at"], reverse=True)
    callbacks.sort(key=lambda x: ({"due now": 0, "scheduled": 1, "done": 2}[x["status"]], pri[x["priority"]], x["due"]))
    qa.sort(key=lambda x: (x["status"] != "to review", x["at"]), reverse=False)
    return {"transfers": transfers, "callbacks": callbacks, "qa": qa}
