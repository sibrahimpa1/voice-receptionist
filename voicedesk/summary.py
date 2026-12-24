"""After the call: a CRM note built by code, and a short summary written by the model and checked
against what actually happened (a summary may not mention a day or time that wasn't booked)."""
from __future__ import annotations

import re

from .clinic import say_time

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def crm_note(call) -> dict:
    s, b = call.state, call.booking
    note = {"call_id": call.id, "outcome": call.outcome, "caller": s.get("name"), "phone": s.get("phone"),
            "service": s.get("service")}
    if b:
        note.update({"booking_id": b["id"], "start": b["start"], "provider": b["provider"]})
        if b.get("previous_start"):
            note["moved_from"] = b["previous_start"]
    if call.handoff:
        note.update({"handoff_reason": call.handoff["reason"], "priority": call.handoff["priority"], "transferred_to": call.handoff["to"]})
    if call.callback:
        note.update({"callback_due": call.callback["due"], "callback_reason": call.callback["reason"]})
    if b and b.get("cancelled"):
        note["cancelled"] = True
    note["rules_fired"] = [e["rule"] for e in call.events if e["who"] == "rule"]
    return note


def check_summary(text: str, call) -> list:
    problems = []
    if not text:
        return ["no summary"]
    allowed_days = set()
    allowed_times = set()
    for start in [call.booking["start"]] + ([call.booking["previous_start"]] if call.booking and call.booking.get("previous_start") else []) if call.booking else []:
        spoken = say_time(start).lower()
        allowed_days.add(spoken.split(",")[0])
        allowed_times.add(spoken.split(" at ")[1])
    low = text.lower()
    for d in DAYS:
        if re.search(rf"\b{d}\b", low) and d not in allowed_days:
            problems.append(f"mentions {d.title()}, which is not the booked day")
    for t in re.findall(r"\b\d{1,2}(?::\d\d)?\s?(?:am|pm)\b", low):
        if t.replace(" ", "") not in {x.replace(" ", "") for x in allowed_times}:
            problems.append(f"mentions {t}, which is not the booked time")
    if call.outcome == "handoff" and "transfer" not in low and "hand" not in low and "connect" not in low:
        problems.append("does not say the call was handed to a person")
    return problems


def code_summary(call) -> str:
    s, b = call.state, call.booking
    s = {**s, "service": (b or {}).get("service") or s["service"] or "visit", "name": (b or {}).get("patient") or s["name"]}
    if call.outcome in ("booked", "rescheduled") and b:
        verb = "Moved" if call.outcome == "rescheduled" else "Booked"
        return f"{verb} {s['service'].replace('_', ' ')} for {s['name']} on {say_time(b['start'])}."
    if call.outcome == "cancelled" and b:
        return f"Cancelled {s['service'].replace('_', ' ')} for {s['name']} on {say_time(b['start'])}."
    if call.outcome == "handoff":
        return f"Transferred to {call.handoff['to']} ({call.handoff['reason'].replace('_', ' ')}, {call.handoff['priority']} priority)."
    if call.outcome == "callback":
        return f"Callback queued for {say_time(call.callback['due'])} ({call.callback['reason'].replace('_', ' ')})."
    asked = [e["args"].get("section") for e in call.events if e["who"] == "tool" and e["tool"] == "answer"]
    if call.outcome == "answered" and asked:
        return "Caller asked about " + ", ".join(a.replace("_", " ") for a in asked if a) + "; answered from the knowledge base."
    return f"Call ended with outcome: {call.outcome}."


def after_call(call, model) -> dict:
    text = (model.summary(call) if hasattr(model, "summary") else "") or ""
    problems = check_summary(text, call)
    return {"id": call.id, "at": call.at, "identity": call.level, "location": call.clinic.data.get("location", ""), "caller_id": call.caller_id,
            "after_hours": not call.clinic.is_open(),
            "lang": call.lang, "outcome": call.outcome, "handoff": call.handoff, "booking": call.booking, "changes": call.changes, "callback": call.callback,
            "events": call.events, "crm": crm_note(call),
            "summary": text if not problems else code_summary(call),
            "summary_source": "model, checked" if not problems else "code (model summary rejected)",
            "summary_problems": problems if text else []}
