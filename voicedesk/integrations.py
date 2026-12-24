"""What happens in other systems after a call: the calendar, the CRM and a text to the patient.

Each finished call produces an outbox of requests in the exact shape the real APIs take:
- Google Calendar (Downtown) or Cal.com (Eastside): create, move or cancel the event;
- HubSpot: find the contact by phone or create it, attach the call note, open a task for callbacks;
- Twilio SMS: confirm, move or cancel by text.

Without credentials every request stays a dry run and is shown in the dashboard. With credentials in
the environment delivery.Courier sends it once. Booking first, then side effects: a failed text never undoes a
booking, it is retried from the outbox. {contact_id} and {booking_uid} are ids the other system gives, filled in when sending.
"""
from __future__ import annotations

import urllib.parse
from datetime import datetime, timedelta

from .delivery import HUB, e164, token

TZ = "America/New_York"


def _end(start: str, minutes: int) -> str:
    return (datetime.strptime(start, "%Y-%m-%dT%H:%M") + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:00")


def _utc(start: str) -> str:
    from .clinic import to_utc
    return to_utc(start, TZ).strftime("%Y-%m-%dT%H:%M:00Z")  # daylight saving included


def _changes(call: dict) -> list:
    """Every calendar change of the call as its own small call, whatever the call itself ended as: a caller who books and then asks
    for a person still has a visit."""
    rows = call.get("changes")
    if rows is None:
        rows = [{"outcome": call["outcome"], "booking": call["booking"]}] if call.get("booking") else []
    return [{**call, **c} for c in rows]


def _calendar(call: dict, clinic: dict) -> list:
    b, out = call.get("booking"), []
    if not b or call["outcome"] not in ("booked", "rescheduled", "cancelled"):
        return out
    svc = clinic["services"][b["service"]]
    if clinic.get("calendar") == "calcom":
        ours = {"booking": b["id"], "start": b["previous_start"] if call["outcome"] == "rescheduled" and b.get("previous_start") else b["start"]}  # how to find it at Cal.com
        if call["outcome"] == "booked":
            out.append({"system": "Cal.com", "action": "create booking", "method": "POST", "url": "https://api.cal.com/v2/bookings",
                        "body": {"start": _utc(b["start"]), "eventTypeId": clinic["calcom_event_types"][b["service"]],
                                 "attendee": {"name": b["patient"], "phoneNumber": e164(b["phone"]), "timeZone": TZ, "language": "en"},
                                 "metadata": {"booking_id": b["id"], "provider": b["provider"], "call_id": call["id"]}}, **ours})
        elif call["outcome"] == "rescheduled":
            out.append({"system": "Cal.com", "action": "reschedule booking", "method": "POST",
                        "url": "https://api.cal.com/v2/bookings/{booking_uid}/reschedule",
                        "body": {"start": _utc(b["start"]), "reschedulingReason": "Moved by phone with the receptionist agent"}, **ours})
        else:
            out.append({"system": "Cal.com", "action": "cancel booking", "method": "POST",
                        "url": "https://api.cal.com/v2/bookings/{booking_uid}/cancel", "body": {"cancellationReason": "Cancelled by phone"}, **ours})
        return out
    cal = urllib.parse.quote(clinic.get("google_calendars", {}).get(b["provider"], "primary"))
    base = f"https://www.googleapis.com/calendar/v3/calendars/{cal}/events"
    event_id = f"mapledt{b['id'].lower().replace('-', '')}"
    if call["outcome"] == "booked":
        out.append({"system": "Google Calendar", "action": "insert event", "method": "POST", "url": base,
                    "body": {"id": event_id, "summary": f"{svc['label']}: {b['patient']}",
                             "start": {"dateTime": b["start"] + ":00", "timeZone": TZ},
                             "end": {"dateTime": _end(b["start"], svc["minutes"]), "timeZone": TZ},
                             "description": f"Booked by phone ({call['id']}). Patient phone {b['phone']}.",
                             "extendedProperties": {"private": {"booking_id": b["id"], "call_id": call["id"]}}}})
    elif call["outcome"] == "rescheduled":
        out.append({"system": "Google Calendar", "action": "patch event", "method": "PATCH", "url": f"{base}/{event_id}",
                    "body": {"start": {"dateTime": b["start"] + ":00", "timeZone": TZ},
                             "end": {"dateTime": _end(b["start"], svc["minutes"]), "timeZone": TZ}}})
    else:
        out.append({"system": "Google Calendar", "action": "delete event", "method": "DELETE", "url": f"{base}/{event_id}", "body": None})
    for e in out:
        e["booking"] = b["id"]
    return out


def _sms(call: dict, clinic: dict) -> list:
    b = call.get("booking")
    if not b or call["outcome"] not in ("booked", "rescheduled", "cancelled"):
        return []
    from .clinic import say_time
    when = say_time(b["start"])
    text = {"booked": f"{clinic['name'].split(' (')[0]}: you're booked for {when}. Call us to change or cancel.",
            "rescheduled": f"{clinic['name'].split(' (')[0]}: your visit is moved to {when}.",
            "cancelled": f"{clinic['name'].split(' (')[0]}: your visit on {when} is cancelled. Call us to rebook."}[call["outcome"]]
    return [{"system": "Twilio SMS", "action": "send text", "method": "POST",
             "url": "https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Messages.json",
             "body": {"To": e164(b["phone"]), "From": "{TWILIO_NUMBER}", "Body": text}}]


def _crm(call: dict, clinic: dict) -> list:
    phone = call["crm"].get("phone") or call.get("caller_id")
    name = call["crm"].get("caller") or ""
    out, person = [], None
    if phone:
        first, _, last = name.partition(" ")
        person = {"phone": e164(phone), "firstname": first, "lastname": last, "preferred_location": clinic.get("location", "")}
        out.append({"system": "HubSpot", "action": "find or create contact", "method": "POST", "url": f"{HUB}/contacts",
                    "body": {"properties": person}, "contact": person})

    def link(kind):  # the contact's id is looked up when sending; without a number there is nobody to link to
        return {"associations": [{"to": {"id": "{contact_id}"}, "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": kind}]}]} if person else {}
    out.append({"system": "HubSpot", "action": "add call note", "method": "POST", "url": f"{HUB}/notes", "contact": person,
                "body": {"properties": {"hs_timestamp": _utc(call["at"]), "hs_note_body": f"[{call['outcome']}] {call['summary']}"}, **link(202)}})
    cb = call.get("callback")
    if cb:
        out.append({"system": "HubSpot", "action": "create callback task", "method": "POST", "url": f"{HUB}/tasks", "contact": person,
                    "body": {"properties": {"hs_timestamp": _utc(cb["due"]), "hs_task_subject": f"Call back {cb.get('phone') or 'caller'}",
                                            "hs_task_body": f"Reason: {cb['reason'].replace('_', ' ')}. {call['summary']}",
                                            "hs_task_priority": "HIGH" if cb["priority"] == "urgent" else "MEDIUM",
                                            "hs_task_type": "CALL", "hs_task_status": "NOT_STARTED"}, **link(204)}})
    return out


def outbox(call: dict, clinic: dict) -> list:
    done = _changes(call)
    entries = [e for c in done for e in _calendar(c, clinic)] + _crm(call, clinic) + [e for c in done for e in _sms(c, clinic)]
    for e in entries:
        e["status"] = "ready" if token(e["system"]) else "dry run"
        e["call_id"] = call["id"]
    return entries
