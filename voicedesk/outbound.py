"""Outbound calls: reminders, recall campaigns and speed-to-lead callbacks, with the calling rules in code.

Before any number is dialled, code checks it:
- the local time at the callee is inside the calling window (09:00 to 20:00 by default, Monday to
  Saturday, never on a practice holiday), otherwise the call waits for the next window;
- the number is not on the do-not-call list and is a real number;
- a marketing call (recall) needs the patient's consent on file; a reminder about an appointment the
  patient made does not, and a patient who asked for texts gets a text instead of a call;
- no more than three attempts, at least four hours apart; after the last one a text goes out.

Every call opens by saying it is the practice's automated assistant. A voicemail never names a
service, a time or anything clinical: only the practice, the first name and the number to call back.
Web leads are qualified with four questions, scored in code and booked, transferred or followed up.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from .clinic import ROOT, normalize_phone

DEFAULTS = {"window_start": 9, "window_end": 20, "max_attempts": 3, "spacing_hours": 4, "speed_to_lead_minutes": 5}
HOLIDAYS = {"2026-11-26", "2026-11-27", "2026-12-25"}
DISCLOSURE = "Hi, this is the automated assistant for Maple Street Dental."
PHI_WORDS = re.compile(r"\b(cleaning|filling|whitening|implant|exam|x-?ray|appointment at|tooth|teeth|pain|\d{1,2}(:\d\d)?\s?(am|pm))\b", re.I)
HIGH_VALUE = {"implants", "invisalign", "veneers", "crown", "whitening"}
IN_NETWORK = ("Delta Dental PPO", "Cigna Dental PPO", "MetLife PDP")


def load() -> dict:
    return json.loads((ROOT / "data" / "outbound.json").read_text())


def utc(s: str) -> datetime:
    return datetime.strptime(s.rstrip("Z"), "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)


def local(t: datetime, tz: int) -> datetime:
    return t.astimezone(timezone(timedelta(hours=tz)))


def in_window(t: datetime, tz: int, cfg: dict) -> bool:
    lt = local(t, tz)
    return lt.weekday() != 6 and lt.date().isoformat() not in HOLIDAYS and cfg["window_start"] <= lt.hour < cfg["window_end"]


def next_window(t: datetime, tz: int, cfg: dict) -> datetime:
    """The first minute at or after t that is inside the callee's calling window."""
    if in_window(t, tz, cfg):
        return t
    lt = local(t, tz)
    day = lt.replace(hour=cfg["window_start"], minute=0, second=0, microsecond=0)
    if lt.hour >= cfg["window_start"]:
        day += timedelta(days=1)
    while not in_window(day, tz, cfg):
        day += timedelta(days=1)
    return day.astimezone(timezone.utc)


def precheck(contact: dict, campaign: dict, dnc: set) -> str | None:
    """Why this contact must not be called at all, or None."""
    phone = normalize_phone(contact.get("phone", ""))
    if not phone or phone.endswith("0000"):
        return "not a valid phone number"
    if phone in dnc:
        return "on the do-not-call list"
    if campaign["purpose"] == "marketing" and not contact.get("consent"):
        return "no consent on file for marketing calls"
    if contact.get("prefers") == "sms":
        return "asked for texts, not calls: reminder sent by text"
    return None


def voicemail(contact: dict, callback: str) -> str:
    text = f"Hi, this is Maple Street Dental calling for {contact['name'].split()[0]}. Please call us back at {callback}. Thank you."
    assert not PHI_WORDS.search(text), text
    return text


def qualify(a: dict) -> dict:
    """Four answers to a route. Points and reasons are code, so the front desk sees why."""
    if not a:
        return {"score": 0, "route": "discard", "reasons": ["no answers"]}
    if a.get("pain") or a.get("need") in ("toothache", "broken tooth", "swelling"):
        return {"score": 100, "route": "front_desk_now", "reasons": ["pain or emergency: a person takes the call now"]}
    pts, why = 0, []
    if a.get("need") in HIGH_VALUE:
        pts += 40
        why.append(f"high-value treatment ({a['need']}): +40")
    elif a.get("need"):
        pts += 20
        why.append(f"routine care ({a['need']}): +20")
    ins = a.get("insurance") or "none"
    if ins in IN_NETWORK:
        pts += 20
        why.append(f"in network ({ins}): +20")
    elif ins == "none":
        pts += 10
        why.append("self-pay: +10")
    if a.get("new_patient"):
        pts += 15
        why.append("new patient: +15")
    if a.get("when") in ("today", "this week", "next week", "this month"):
        pts += 25
        why.append(f"wants to start {a['when']}: +25")
    route = "coordinator" if a.get("need") in HIGH_VALUE and pts >= 60 else "book" if pts >= 50 else "follow_up"
    return {"score": pts, "route": route, "reasons": why}


def transcript(contact: dict, campaign: dict, result: str, extra: dict) -> list:
    """What was said on an answered call (deterministic, for the console)."""
    first = contact["name"].split()[0]
    lines = [("agent", f"{DISCLOSURE} Am I speaking with {first}?"), ("caller", "Yes, speaking.")]
    if campaign["id"] == "reminders":
        lines.append(("agent", f"I'm calling to confirm your visit tomorrow, {extra.get('when_say')}. Will that still work?"))
        if result == "confirmed":
            lines += [("caller", "Yes, I'll be there."), ("agent", "Great, you're confirmed. We'll see you tomorrow. Goodbye!")]
        elif result == "reschedule":
            lines += [("caller", "Actually, could we move it to later in the week?"),
                      ("agent", f"Of course. I can offer {extra.get('offer_say')}. Shall I move it?"), ("caller", "The first one, please."),
                      ("agent", f"To confirm: your visit moves to {extra.get('new_say')}. Is that right?"), ("caller", "Yes."),
                      ("agent", "Done. You'll get a text with the new time. Goodbye!")]
    elif campaign["id"] == "recall":
        lines.append(("agent", "It's been a while since your last cleaning. Would you like to book one?"))
        if result == "booked":
            lines += [("caller", "Sure, mornings are best."), ("agent", f"I can offer {extra.get('offer_say')}."), ("caller", "The first one."),
                      ("agent", f"To confirm: a cleaning on {extra.get('new_say')}. Shall I book it?"), ("caller", "Yes please."),
                      ("agent", "Booked. You'll get a text confirmation. Goodbye!")]
        else:
            lines += [("caller", "Not right now, thanks."), ("agent", "No problem. We won't call about this again. Goodbye!")]
    else:
        a = contact.get("answers", {})
        lines += [("agent", "Thanks for reaching out on our website. What can we help you with?"), ("caller", f"I'm looking into {a.get('need')}."),
                  ("agent", "Do you have dental insurance?"), ("caller", a.get("insurance") or "No."),
                  ("agent", "Have you been to us before?"), ("caller", "No, I'm new." if a.get("new_patient") else "Yes, I'm a patient."),
                  ("agent", "When would you like to come in?"), ("caller", a.get("when", "Not sure."))]
        q = extra.get("qualify", {})
        if q.get("route") == "front_desk_now":
            lines.append(("agent", "That sounds painful. I'm connecting you to our front desk right now."))
        elif q.get("route") == "coordinator":
            lines.append(("agent", "Our treatment coordinator can walk you through options and costs. I'm transferring you now."))
        elif q.get("route") == "book":
            lines += [("agent", f"I can offer {extra.get('offer_say')}."), ("caller", "The first one works."),
                      ("agent", f"To confirm: a new patient exam on {extra.get('new_say')}. Shall I book it?"), ("caller", "Yes."),
                      ("agent", "You're booked. You'll get a text with the forms to fill in before your visit. Goodbye!")]
        else:
            lines.append(("agent", "I'll have someone follow up by email. Goodbye!"))
    return [{"who": w, "text": t} for w, t in lines]
