"""What happens in other systems after a call: the calendar, the CRM and a text to the patient.

Each finished call produces an outbox of requests in the exact shape the real APIs take:
- Google Calendar (Downtown) or Cal.com (Eastside): create, move or cancel the event;
- HubSpot: upsert the contact by phone, attach the call note, open a task for callbacks;
- Twilio SMS: confirm, move or cancel by text.

Without credentials every request stays a dry run and is shown in the dashboard. With credentials in
the environment `deliver()` sends it. Booking first, then side effects: a failed text never undoes a
booking, it is retried from the outbox.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

TZ = "America/New_York"


def _end(start: str, minutes: int) -> str:
    return (datetime.strptime(start, "%Y-%m-%dT%H:%M") + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:00")


def _utc(start: str) -> str:
    from .clinic import to_utc
    return to_utc(start, TZ).strftime("%Y-%m-%dT%H:%M:00Z")  # daylight saving included


def _calendar(call: dict, clinic: dict) -> list:
    b, out = call.get("booking"), []
    if not b or call["outcome"] not in ("booked", "rescheduled", "cancelled"):
        return out
    svc = clinic["services"][b["service"]]
    if clinic.get("calendar") == "calcom":
        uid = f"calbk_{b['id'].lower()}"
        if call["outcome"] == "booked":
            out.append({"system": "Cal.com", "action": "create booking", "method": "POST", "url": "https://api.cal.com/v2/bookings",
                        "body": {"start": _utc(b["start"]), "eventTypeId": clinic["calcom_event_types"][b["service"]],
                                 "attendee": {"name": b["patient"], "phoneNumber": b["phone"], "timeZone": TZ, "language": "en"},
                                 "metadata": {"booking_id": b["id"], "provider": b["provider"], "call_id": call["id"]}}})
        elif call["outcome"] == "rescheduled":
            out.append({"system": "Cal.com", "action": "reschedule booking", "method": "POST",
                        "url": f"https://api.cal.com/v2/bookings/{uid}/reschedule",
                        "body": {"start": _utc(b["start"]), "reschedulingReason": "Moved by phone with the receptionist agent"}})
        else:
            out.append({"system": "Cal.com", "action": "cancel booking", "method": "POST",
                        "url": f"https://api.cal.com/v2/bookings/{uid}/cancel", "body": {"cancellationReason": "Cancelled by phone"}})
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
    return out


def _sms(call: dict, clinic: dict) -> list:
    b = call.get("booking")
    if not b or call["outcome"] not in ("booked", "rescheduled", "cancelled"):
        return []
    from .clinic import say_time
    when = say_time(b["start"])
    text = {"booked": f"{clinic['name'].split(' (')[0]}: you're booked for {when}. Reply C to cancel.",
            "rescheduled": f"{clinic['name'].split(' (')[0]}: your visit is moved to {when}.",
            "cancelled": f"{clinic['name'].split(' (')[0]}: your visit on {when} is cancelled. Call us to rebook."}[call["outcome"]]
    return [{"system": "Twilio SMS", "action": "send text", "method": "POST",
             "url": "https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Messages.json",
             "body": {"To": b["phone"], "From": "{TWILIO_NUMBER}", "Body": text}}]


def _crm(call: dict, clinic: dict) -> list:
    phone = call["crm"].get("phone") or call.get("caller_id")
    name = call["crm"].get("caller") or ""
    out = []
    if phone:
        first, _, last = name.partition(" ")
        out.append({"system": "HubSpot", "action": "upsert contact", "method": "POST",
                    "url": "https://api.hubapi.com/crm/v3/objects/contacts/batch/upsert",
                    "body": {"inputs": [{"idProperty": "phone", "id": phone,
                                         "properties": {"phone": phone, "firstname": first, "lastname": last,
                                                        "preferred_location": clinic.get("location", "")}}]}})
    out.append({"system": "HubSpot", "action": "add call note", "method": "POST", "url": "https://api.hubapi.com/crm/v3/objects/notes",
                "body": {"properties": {"hs_timestamp": _utc(call["at"]),
                                        "hs_note_body": f"[{call['outcome']}] {call['summary']}"},
                         "associations": [{"to": {"id": "{contact_id}"}, "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 202}]}]}})
    cb = call.get("callback")
    if cb:
        out.append({"system": "HubSpot", "action": "create callback task", "method": "POST", "url": "https://api.hubapi.com/crm/v3/objects/tasks",
                    "body": {"properties": {"hs_timestamp": _utc(cb["due"]), "hs_task_subject": f"Call back {cb.get('phone') or 'caller'}",
                                            "hs_task_body": f"Reason: {cb['reason'].replace('_', ' ')}. {call['summary']}",
                                            "hs_task_priority": "HIGH" if cb["priority"] == "urgent" else "MEDIUM",
                                            "hs_task_type": "CALL", "hs_task_status": "NOT_STARTED"}}})
    return out


def outbox(call: dict, clinic: dict) -> list:
    entries = _calendar(call, clinic) + _crm(call, clinic) + _sms(call, clinic)
    for e in entries:
        e["status"] = "ready" if _token(e["system"]) else "dry run"
        e["call_id"] = call["id"]
    return entries


def _token(system: str) -> str | None:
    return {"Google Calendar": os.environ.get("GOOGLE_CALENDAR_TOKEN"), "Cal.com": os.environ.get("CALCOM_API_KEY"),
            "HubSpot": os.environ.get("HUBSPOT_TOKEN"),
            "Twilio SMS": os.environ.get("TWILIO_AUTH_TOKEN") and os.environ.get("TWILIO_ACCOUNT_SID")}.get(system)


def deliver(entry: dict, timeout: float = 10.0) -> dict:
    """Send one outbox entry for real. Only called when the system's credentials are in the environment."""
    token = _token(entry["system"])
    if not token:
        return {**entry, "status": "dry run"}
    url, body, headers = entry["url"], entry["body"], {}
    if entry["system"] == "Twilio SMS":
        sid = os.environ["TWILIO_ACCOUNT_SID"]
        url = url.replace("{TWILIO_ACCOUNT_SID}", sid)
        body = {**body, "From": os.environ.get("TWILIO_NUMBER", body["From"])}
        import base64
        headers["Authorization"] = "Basic " + base64.b64encode(f"{sid}:{os.environ['TWILIO_AUTH_TOKEN']}".encode()).decode()
        data = urllib.parse.urlencode(body).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    else:
        headers["Authorization"] = f"Bearer {token}"
        if entry["system"] == "Cal.com":
            headers["cal-api-version"] = "2024-08-13"
        data = json.dumps(body).encode() if body is not None else None
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=entry["method"], headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return {**entry, "status": f"sent {r.status}"}
    except Exception as exc:  # keep the entry for a retry; never undo the booking
        return {**entry, "status": f"failed: {getattr(exc, 'code', None) or type(exc).__name__}"}
