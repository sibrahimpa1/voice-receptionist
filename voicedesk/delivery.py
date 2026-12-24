"""Sends the requests a call leaves behind, so that a crash can't repeat them.

Before a request goes out, a row with its key is saved as "sending". When the answer is in, the row becomes "done" and keeps the
id the other system gave. A row still "sending" on the next attempt means nobody knows whether the request arrived (the
process died, the line timed out, the server answered 5xx), so the other system is asked first and the request is sent
again only if it isn't there.

    Google Calendar   our own event id: a second insert is refused, move and delete can be repeated
    Cal.com           no key: looked up by the booking id kept in the booking's metadata
    HubSpot           no key: contacts looked up by phone, notes and tasks by a reference written in their text
    Twilio SMS        no key: looked up among the texts sent to that number

New records can take a moment to show up in a search, so "not there" is believed only SETTLE seconds after sending."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

from .platform.jobs import Permanent

SETTLE = 60.0
HUB, CAL = "https://api.hubapi.com/crm/v3/objects", "https://api.cal.com/v2/bookings"
REPEATABLE = {"patch event", "delete event"}  # doing these twice changes nothing


def token(system: str) -> str | None:
    return {"Google Calendar": os.environ.get("GOOGLE_CALENDAR_TOKEN"), "Cal.com": os.environ.get("CALCOM_API_KEY"),
            "HubSpot": os.environ.get("HUBSPOT_TOKEN"),
            "Twilio SMS": os.environ.get("TWILIO_AUTH_TOKEN") and os.environ.get("TWILIO_ACCOUNT_SID")}.get(system)


def e164(phone: str) -> str:
    """The one way every system is given a US number, so the same person is found again however the number was said."""
    digits = re.sub(r"\D", "", phone or "")
    return "+1" + digits if len(digits) == 10 else "+" + digits if digits else ""


def request(system: str, method: str, url: str, body=None, timeout: float = 10.0) -> tuple:
    """One request with the system's credentials: (status, answer). A network failure raises OSError."""
    headers, data = {}, None
    if system == "Twilio SMS":
        sid = os.environ["TWILIO_ACCOUNT_SID"]
        url = url.replace("{TWILIO_ACCOUNT_SID}", sid)
        headers["Authorization"] = "Basic " + base64.b64encode(f"{sid}:{os.environ['TWILIO_AUTH_TOKEN']}".encode()).decode()
        if body is not None:
            data = urllib.parse.urlencode({**body, "From": os.environ.get("TWILIO_NUMBER", body["From"])}).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
    else:
        headers["Authorization"] = f"Bearer {token(system)}"
        if system == "Cal.com":  # each endpoint names its own version
            headers["cal-api-version"] = "2026-05-01" if method == "GET" and url.startswith(CAL + "?") else "2026-02-25"
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=headers), timeout=timeout) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {}
    try:
        return status, json.loads(raw) if raw else {}
    except ValueError:
        return status, {}


class Courier:
    def __init__(self, store, http=None):
        self.s, self.http = store, http or request

    # ---------- the record of what was sent ----------
    def _open(self, key, subject=None, seq=0):
        """Save the intent. Returns the earlier row when there is one: done, or sent with an unknown end."""
        now = self.s.clock()
        with self.s.tx():
            row = self.s.x("SELECT * FROM sends WHERE key=?", (key,)).fetchone()
            if row is None:
                self.s.x("INSERT INTO sends (key, subject, seq, state, started_at, sent_at) VALUES (?,?,?,'sending',?,?)", (key, subject, seq, now, now))
            elif row["state"] == "refused":  # the other system said no, so nothing arrived
                self.s.x("UPDATE sends SET state='sending', sent_at=? WHERE key=?", (now, key))
                return None
            return row

    def _set(self, key, state, ref=None):
        self.s.x("UPDATE sends SET state=?, ref=COALESCE(?, ref) WHERE key=?", (state, ref, key))

    def _call(self, key, system, method, url, body, timeout, fine=()):
        """The request itself. An answer that proves nothing arrived marks the row refused; anything unclear leaves it "sending"."""
        self.s.x("UPDATE sends SET state='sending', sent_at=? WHERE key=?", (self.s.clock(), key))
        status, data = self._http(system, method, url, body, timeout)
        if status < 300 or status in fine:
            return status, data
        if status >= 500 or status == 408:
            raise ConnectionError(f"{system}: answered {status}")
        self._set(key, "refused")
        if status in (404, 409, 425, 429):  # may be fine a little later, for example once the event itself has been created
            raise ConnectionError(f"{system}: answered {status}")
        raise Permanent(f"{system}: refused with {status}")

    def _http(self, system, method, url, body=None, timeout=10.0):
        try:
            return self.http(system, method, url, body, timeout)
        except OSError as e:
            raise ConnectionError(f"{system}: {type(e).__name__}") from None

    def _ask(self, system, method, url, body=None, timeout=10.0, missing=()):
        """A question that changes nothing. Without a clear answer nothing is sent."""
        status, data = self._http(system, method, url, body, timeout)
        if status in missing:
            return None
        if status >= 300:
            raise ConnectionError(f"{system}: could not check, answered {status}")
        return data

    def _settled(self, row):
        if self.s.clock() - row["sent_at"] < SETTLE:
            raise ConnectionError("sent a moment ago with no answer; checking again shortly")
        if self.s.x("UPDATE sends SET sent_at=? WHERE key=? AND state='sending' AND sent_at=?", (self.s.clock(), row["key"], row["sent_at"])).rowcount != 1:
            raise ConnectionError("another worker is sending this")

    # ---------- one request ----------
    def send(self, entry: dict, key: str, seq: int = 0, timeout: float = 10.0) -> dict:
        system, action = entry["system"], entry["action"]
        if not token(system):
            return {**entry, "status": "dry run"}
        if action == "find or create contact":
            return {**entry, "status": "sent", "ref": self._contact(entry["contact"], timeout)}
        subject = f"{system}:{entry['booking']}" if entry.get("booking") else None
        row = self._open(key, subject, seq)
        if row and row["state"] == "done":
            return {**entry, "status": "already sent", "ref": row["ref"]}
        if subject and self.s.x("SELECT 1 FROM sends WHERE subject=? AND seq>? AND state='done'", (subject, seq)).fetchone():
            self._set(key, "done")  # a later change to the same visit is already there: this one would undo it
            return {**entry, "status": "superseded"}
        method, url, body = entry["method"], entry["url"], entry["body"]
        if system == "Cal.com" and "{booking_uid}" in url:
            url = url.replace("{booking_uid}", self._cal_uid(entry, subject, timeout))
        if system == "HubSpot":
            body = self._crm_body(entry, key, timeout)
        if row and action not in REPEATABLE:
            ref = self._find(entry, url, key, row, timeout)
            if ref:
                self._set(key, "done", ref)
                return {**entry, "status": "already sent", "ref": ref}
            self._settled(row)
        fine = {"insert event": (409,), "delete event": (404, 410)}.get(action, ())
        status, data = self._call(key, system, method, url, body, timeout, fine)
        data = data.get("data", data) if isinstance(data, dict) else {}
        ref = (body or {}).get("id") if system == "Google Calendar" else data.get("uid") or data.get("sid") or data.get("id")
        self._set(key, "done", ref and str(ref))
        return {**entry, "status": f"sent {status}", "ref": ref}

    def _find(self, entry, url, key, row, timeout):
        """The id of what an earlier attempt left in the other system, or None."""
        system, action = entry["system"], entry["action"]
        if system == "Google Calendar":
            return (self._ask(system, "GET", f"{url}/{entry['body']['id']}", timeout=timeout, missing=(404,)) or {}).get("id")
        if action == "create booking":
            return self._cal_search(entry, timeout)
        if system == "Cal.com":
            b = self._ask(system, "GET", url.rsplit("/", 1)[0], timeout=timeout)["data"]
            return b.get("rescheduledToUid") if action == "reschedule booking" else b["uid"] if b.get("status") == "cancelled" else None
        if system == "HubSpot":
            kind, prop = ("notes", "hs_note_body") if action == "add call note" else ("tasks", "hs_task_body")
            hits = self._ask(system, "POST", f"{HUB}/{kind}/search", {"limit": 1, "filterGroups": [{"filters": [
                {"propertyName": prop, "operator": "CONTAINS_TOKEN", "value": reference(key)}]}]}, timeout)["results"]
            return hits[0]["id"] if hits else None
        body = entry["body"]
        sent = self._ask(system, "GET", entry["url"] + "?" + urllib.parse.urlencode({"To": body["To"], "PageSize": 100}), timeout=timeout)["messages"]
        for m in reversed(sent):  # a trial account puts its own words before the text; an older text with the same words is not this one
            if (m["body"].endswith(body["Body"]) and m["direction"].startswith("outbound")
                    and parsedate_to_datetime(m["date_created"]).timestamp() >= row["started_at"] - 120
                    and not self.s.x("SELECT 1 FROM sends WHERE ref=?", (m["sid"],)).fetchone()):
                return m["sid"]
        return None

    # ---------- Cal.com gives a booking its own id ----------
    def _cal_uid(self, entry, subject, timeout):
        r = self.s.x("SELECT ref FROM sends WHERE subject=? AND state='done' AND ref IS NOT NULL ORDER BY seq DESC LIMIT 1", (subject,)).fetchone()
        uid = r["ref"] if r else self._cal_search(entry, timeout)
        if not uid:
            raise ConnectionError(f"Cal.com: no booking carries {entry['booking']} yet")
        return urllib.parse.quote(uid, safe="")

    def _cal_search(self, entry, timeout):
        at = datetime.strptime(entry["start"], "%Y-%m-%dT%H:%M")
        q = {"afterStart": (at - timedelta(days=1)).strftime("%Y-%m-%dT00:00:00Z"), "beforeEnd": (at + timedelta(days=2)).strftime("%Y-%m-%dT00:00:00Z"), "limit": 100}
        hits = []
        while True:
            r = self._ask("Cal.com", "GET", f"{CAL}?{urllib.parse.urlencode(q)}", timeout=timeout)
            hits += [b for b in r["data"] if (b.get("metadata") or {}).get("booking_id") == entry["booking"]]
            cursor = (r.get("pagination") or {}).get("nextCursor")
            if not cursor or cursor == q.get("cursor"):
                break
            q["cursor"] = cursor
        hits.sort(key=lambda b: b.get("status") == "cancelled")
        return hits[0]["uid"] if hits else None

    # ---------- HubSpot: the contact first, then what hangs on it ----------
    def _crm_body(self, entry, key, timeout):
        prop = "hs_note_body" if entry["action"] == "add call note" else "hs_task_body"
        body = {"properties": {**entry["body"]["properties"], prop: f"{entry['body']['properties'][prop]}\nRef {reference(key)}"}}
        if entry.get("contact"):  # a caller with a withheld number has no contact to hang it on
            cid = self._contact(entry["contact"], timeout)
            body["associations"] = [{**a, "to": {"id": cid}} for a in entry["body"]["associations"]]
        return body

    def _contact(self, person, timeout):
        """The contact's id: the one we already know, the one with this phone number, or a new one. One creation per number."""
        phone = person["phone"]
        key = f"hubspot:contact:{phone}"
        row = self._open(key)
        known = row["ref"] if row and row["state"] == "done" else None
        names = {k: v for k, v in person.items() if v and k in ("firstname", "lastname")}
        if known:
            found = self._ask("HubSpot", "GET", f"{HUB}/contacts/{known}?properties=firstname,lastname", timeout=timeout, missing=(404,))
            if found:
                return self._name(key, found, names, timeout)
        digits = re.sub(r"\D", "", phone)[-10:]  # HubSpot's search property leaves the country code out
        hits = self._ask("HubSpot", "POST", f"{HUB}/contacts/search", {
            "limit": 1, "properties": ["firstname", "lastname"], "sorts": [{"propertyName": "createdate", "direction": "ASCENDING"}],
            "filterGroups": [{"filters": [{"propertyName": "hs_searchable_calculated_phone_number", "operator": "EQ", "value": digits}]}]}, timeout)["results"]
        if hits:
            self._set(key, "done", hits[0]["id"])
            return self._name(key, hits[0], names, timeout)
        if row and not known:
            self._settled(row)
        _, made = self._call(key, "HubSpot", "POST", f"{HUB}/contacts", {"properties": {k: v for k, v in person.items() if v}}, timeout)
        self._set(key, "done", made["id"])
        return made["id"]

    def _name(self, key, contact, names, timeout):
        """Fill in a missing name. A name somebody typed in the CRM is never replaced by one heard on the phone."""
        if names and not any((contact.get("properties") or {}).get(k) for k in ("firstname", "lastname")):
            status, _ = self._http("HubSpot", "PATCH", f"{HUB}/contacts/{contact['id']}", {"properties": names}, timeout)
            if status >= 300:
                raise ConnectionError(f"HubSpot: could not add the name, answered {status}")
        return contact["id"]


def reference(key: str) -> str:
    return "vd" + hashlib.sha256(key.encode()).hexdigest()[:20]
