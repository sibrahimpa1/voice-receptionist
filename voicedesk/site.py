"""Builds the console as a static page: web/ inlined into one HTML file with the demo data, plus the sample calls in audio/."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .clinic import ROOT

RULES = {
    "emergency": ("Emergency words", "Rings the team, then the on-call dentist. Trouble breathing or swallowing hears “call 911” first."),
    "after_hours": ("After hours", "Emergencies go to the on-call dentist, everything else becomes a callback at the next opening."),
    "asked_for_person": ("Asks for a person", "Put through at once, by voice or by pressing 0."),
    "upset_caller": ("Upset caller", "Put through to the front desk."),
    "spanish_caller": ("Speaks Spanish", "Goes to the bilingual line, with a Spanish voice."),
    "identity_failed": ("Identity not confirmed", "After three misses a person takes over. Nothing about the visit is said."),
    "medical_advice": ("Medical question", "A fixed answer and an offer to book."),
    "slot_not_offered": ("Time not offered", "Only times the calendar offered in this call can be booked."),
    "barge_in": ("Caller cut in", "Only the options read before the cut count as offered."),
    "booking_without_confirmation": ("Read-back", "Nothing is booked, moved or cancelled before a clear yes."),
    "invalid_phone": ("Phone number", "A booking needs a valid US number."),
    "ungrounded_answer": ("Unsupported answer", "A price, number or time that isn't in Answers is replaced by the text that is."),
    "silence": ("Silence", "After two prompts the call ends in a callback."),
    "low_confidence": ("Noisy line", "After two unclear turns the caller can use the keypad."),
    "agent_unavailable": ("Agent couldn't answer", "After two failed turns a person takes over."),
    "summary_check": ("Summary check", "A summary that names a day or time that wasn't booked is rewritten by code."),
}
WEB = Path(__file__).resolve().parent / "web"


def _slim(c: dict, source: str) -> dict:
    keep = ("id", "at", "location", "title", "outcome", "handoff", "booking", "callback", "events", "crm", "summary", "summary_source",
            "summary_problems", "expected", "ok_outcome", "outbox", "after_hours", "kind", "persona", "seconds", "lang", "caller_id", "identity")
    return {**{k: c.get(k) for k in keep}, "source": source}


def svc_payload(evals: dict, calls=None, seed=None) -> dict:
    """The operations service after the demo Monday (fake clock: the same on every build)."""
    from . import providers as PV
    from .service import demo_run

    svc = demo_run(evals=evals, calls=calls, seed=seed)
    snap = svc.snapshot()
    smp = PV.samples()
    snap["samples"] = {
        "twilio": {"raw": smp["twilio"].decode(), "header": "X-Twilio-Signature", "event": PV.normalize("twilio", smp["twilio"])[0]},
        "vapi": {"raw": smp["vapi_tool"].decode(), "header": "x-vapi-secret", "event": PV.normalize("vapi", smp["vapi_tool"])[0]},
        "retell": {"raw": smp["retell"].decode(), "header": "x-retell-signature", "event": PV.normalize("retell", smp["retell"])[0]}}
    snap["dial"] = {p: PV.dial_request(p, "+15555550131", "+15555550100", "reminder-v2", "R-1:1") for p in ("twilio", "vapi", "retell")}
    return snap


def build(data: dict, out: Path) -> Path:
    from . import flow, guard
    from .sim import weekend_calls

    day, week = data["day"], data["week"]
    audio_index = ROOT / "recordings" / "audio" / "index.json"
    audio = json.loads(audio_index.read_text()) if audio_index.exists() else {}
    raw = [(c, "sample") for c in day["calls"]] + [(c, "simulated") for c in week["calls"] + weekend_calls()]
    seed = {d["location"]: d for d in week["clinics"].values()}
    calls = [_slim(c, source) for c, source in raw]
    for c in calls:
        c["location"] = c["location"] or "Downtown"
        if c["booking"]:
            c["booking"] = {k: v for k, v in c["booking"].items() if k != "dob"}
    payload = {
        "calls": calls, "audio": audio, "rules": RULES, "stats": data["stats"], "evals": data["evals"], "svc": svc_payload(data["evals"], raw, seed),
        "clinics": {k: {x: v for x, v in d.items() if x != "bookings"} for k, d in seed.items()},
        "facts": [flow.facts(c) for c in calls], "emergency": guard.EMERGENCY, "words": guard.patterns(),
    }
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for mark, name in {"/*__CSS__*/": "app.css", "/*__ICONS__*/": "icons.js", "/*__FLOW__*/": "flow.js", "/*__OPENINGS__*/": "openings.js", "/*__CALL__*/": "call.js", "/*__APP__*/": "app.js"}.items():
        html = html.replace(mark, (WEB / name).read_text(encoding="utf-8"))
    html = html.replace("/*__DATA__*/null", json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    (out.parent / "font").mkdir(exist_ok=True)
    for f in (WEB / "font").iterdir():
        shutil.copy2(f, out.parent / "font" / f.name)
    if audio:
        (out.parent / "audio").mkdir(exist_ok=True)
        for f in (ROOT / "recordings" / "audio").glob("*.m4a"):
            shutil.copy2(f, out.parent / "audio" / f.name)
    return out
