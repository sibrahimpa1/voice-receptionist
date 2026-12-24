"""Requests to outside systems: the CRM note hangs on a real contact, and a crash at any point never repeats a send."""
import json
import os
import subprocess
import sys
import textwrap
from email.utils import formatdate
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from voicedesk.delivery import Courier, reference
from voicedesk.integrations import outbox
from voicedesk.platform.jobs import Permanent
from voicedesk.platform.store import Store
from voicedesk.service import Service

KEYS = {"HUBSPOT_TOKEN": "x", "GOOGLE_CALENDAR_TOKEN": "x", "CALCOM_API_KEY": "x", "TWILIO_AUTH_TOKEN": "x", "TWILIO_ACCOUNT_SID": "AC1"}


class Crash(BaseException):
    """The process is gone: nothing after this line runs."""


class World:
    """The four systems, with only what their documentation promises: no idempotency keys except Google's own event ids."""

    def __init__(self, now):
        self.now, self.log, self.trouble = now, [], {}
        self.contacts, self.notes, self.tasks, self.events, self.bookings, self.texts = {}, {}, {}, {}, {}, []
        self.hidden = False  # HubSpot's search lags behind new records

    def __call__(self, system, method, url, body=None, timeout=10.0):
        path, q = urlsplit(url).path, {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.log.append((method, path))
        read = method == "GET" or path.endswith("/search")
        trouble = None if read else self.trouble.pop(system, None)
        if trouble == "before":
            raise Crash
        if isinstance(trouble, int) and trouble < 500:
            return trouble, {}
        out = {"HubSpot": self.hubspot, "Google Calendar": self.google, "Cal.com": self.calcom, "Twilio SMS": self.twilio}[system](method, path, q, body)
        if trouble == "after":
            raise Crash
        if trouble == "timeout":
            raise TimeoutError
        return (trouble, {}) if trouble else out

    def writes(self, part):
        return sum(1 for m, p in self.log if m != "GET" and part in p and not p.endswith("/search"))

    def hubspot(self, method, path, q, body):
        parts = path.split("/objects/")[1].split("/")
        box = getattr(self, parts[0])
        if parts[-1] == "search":
            f = body["filterGroups"][0]["filters"][0]
            if self.hidden:
                return 200, {"results": []}
            if f["propertyName"] == "hs_searchable_calculated_phone_number":
                hit = [c for c in box.values() if c["properties"]["phone"][-10:] == f["value"]]
            else:
                hit = [c for c in box.values() if f["value"] in c["properties"][f["propertyName"]].split()]
            return 200, {"results": hit[:1]}
        if method == "POST":
            for a in body.get("associations", []):
                if a["to"]["id"] not in self.contacts:
                    return 400, {}
            nid = str(500 + len(self.contacts) + len(self.notes) + len(self.tasks))
            box[nid] = {"id": nid, **body}
            return 201, box[nid]
        if parts[1] not in box:
            return 404, {}
        if method == "PATCH":
            box[parts[1]]["properties"].update(body["properties"])
        return 200, box[parts[1]]

    def google(self, method, path, q, body):
        eid = path.split("/events")[1].strip("/")
        if method == "POST":
            if body["id"] in self.events:
                return 409, {}
            self.events[body["id"]] = dict(body)
            return 200, body
        if eid not in self.events:
            return 404, {}
        if method == "PATCH":
            self.events[eid].update(body)
        if method == "DELETE":
            del self.events[eid]
            return 204, {}
        return 200, self.events[eid]

    def twilio(self, method, path, q, body):
        if method == "GET":
            return 200, {"messages": [m for m in reversed(self.texts) if m["to"] == q["To"]]}
        self.texts.append({"sid": f"SM{len(self.texts)}", "to": body["To"], "body": body["Body"], "direction": "outbound-api",
                           "date_created": formatdate(self.now[0], usegmt=True)})
        return 201, self.texts[-1]

    def calcom(self, method, path, q, body):
        rest = unquote(path.split("/v2/bookings")[1]).strip("/").split("/")
        if method == "GET" and not rest[0]:
            rows = [b for b in self.bookings.values() if q["afterStart"] <= b["start"] <= q["beforeEnd"]]
            i = int(q.get("cursor", 0))  # one booking a page, so paging is exercised
            return 200, {"data": rows[i:i + 1], "pagination": {"nextCursor": str(i + 1) if i + 1 < len(rows) else None}}
        if not rest[0]:
            uid = f"uid{len(self.bookings)}"
            self.bookings[uid] = {"uid": uid, "status": "accepted", "start": body["start"], "metadata": body["metadata"]}
            return 201, {"data": self.bookings[uid]}
        if rest[0] not in self.bookings:
            return 404, {}
        b = self.bookings[rest[0]]
        if method == "GET":
            return 200, {"data": b}
        if b["status"] == "cancelled":
            return 400, {}
        b["status"] = "cancelled"
        if rest[1] == "reschedule":
            uid = b["rescheduledToUid"] = f"uid{len(self.bookings)}"
            self.bookings[uid] = {"uid": uid, "status": "accepted", "start": body["start"], "metadata": {}}  # not promised to carry over
            return 201, {"data": self.bookings[uid]}
        return 200, {"data": b}


BOOKING = {"id": "B-7003", "patient": "Priya Nair", "phone": "(555) 555-0188", "service": "cleaning", "provider": "p1", "start": "2026-11-24T09:00"}


def finished(outcome="booked", phone="+15555550188", **kw):
    return {"id": "CA1", "at": "2026-11-20T10:00", "outcome": outcome, "summary": "Priya booked a cleaning.", "caller_id": phone,
            "crm": {"phone": phone, "caller": "Priya Nair"}, "booking": dict(BOOKING, **kw.pop("booking", {})), **kw}


def practice(calendar="google"):
    return {"name": "Maple Street Dental", "location": "Downtown", "calendar": calendar, "services": {"cleaning": {"label": "Cleaning", "minutes": 50}},
            "calcom_event_types": {"cleaning": 11}}


@pytest.fixture
def rig(monkeypatch, tmp_path):
    for k, v in KEYS.items():
        monkeypatch.setenv(k, v)
    now = [1795438800.0]
    world = World(now)

    class Rig:
        def start(self):
            """A new process on the same database."""
            self.svc = Service(Store(str(tmp_path / "v.db"), clock=lambda: now[0]), demo=True)
            self.svc.courier.http = world
            return self.svc

        def drain(self, hours=6):
            for _ in range(hours * 60):
                try:
                    self.svc.jobs.run_due()
                except Crash:
                    self.start()
                now[0] += 60
            return {j["payload"]["entry"]["action"]: j for j in self.svc.jobs.list() if j["kind"] == "outbox.send"}

    r = Rig()
    r.world, r.now = world, now
    r.start()
    return r


def test_the_note_and_the_task_hang_on_the_contact_that_was_created(rig):
    rig.svc.queue_outbox(outbox(finished("callback", booking={}, callback={"due": "2026-11-23T08:00", "reason": "silence", "priority": "normal", "phone": "+15555550188"}), practice()))
    jobs = rig.drain(1)
    (cid, contact), = rig.world.contacts.items()
    assert contact["properties"]["phone"] == "+15555550188" and contact["properties"]["firstname"] == "Priya"
    (note,), (task,) = rig.world.notes.values(), rig.world.tasks.values()
    assert note["associations"][0]["to"]["id"] == task["associations"][0]["to"]["id"] == cid
    assert note["associations"][0]["types"][0]["associationTypeId"] == 202 and task["associations"][0]["types"][0]["associationTypeId"] == 204
    assert "contact_id" not in json.dumps([note, task])
    assert {j["status"] for j in jobs.values()} == {"done"}


def test_an_existing_contact_is_used_and_keeps_its_name(rig):
    rig.world.contacts["77"] = {"id": "77", "properties": {"phone": "5555550188", "firstname": "P.", "lastname": "Nair-Shah"}}
    rig.svc.queue_outbox(outbox(finished(), practice()))
    rig.drain(1)
    assert list(rig.world.contacts) == ["77"] and rig.world.contacts["77"]["properties"]["lastname"] == "Nair-Shah"
    assert next(iter(rig.world.notes.values()))["associations"][0]["to"]["id"] == "77"


def test_a_contact_deleted_in_the_crm_is_made_again(rig):
    c = Courier(rig.svc.s, rig.world)
    first = c._contact({"phone": "+15555550188"}, 5)
    del rig.world.contacts[first]
    second = c._contact({"phone": "+15555550188"}, 5)
    assert second in rig.world.contacts


def test_a_withheld_number_leaves_a_note_without_a_contact(rig):
    call = finished("answered", phone=None)
    call["booking"] = None
    rig.svc.queue_outbox(outbox(call, practice()))
    rig.drain(1)
    (note,) = rig.world.notes.values()
    assert "associations" not in note and not rig.world.contacts


@pytest.mark.parametrize("trouble", ["before", "after", "timeout", 503, 429])
@pytest.mark.parametrize("system", ["HubSpot", "Google Calendar", "Cal.com", "Twilio SMS"])
def test_one_interrupted_send_still_leaves_exactly_one_of_each(rig, system, trouble):
    calendar = "calcom" if system == "Cal.com" else "google"
    rig.world.trouble[system] = trouble
    rig.svc.queue_outbox(outbox(finished(), practice(calendar)))
    jobs = rig.drain()
    w = rig.world
    assert not w.trouble  # it did happen
    assert (len(w.contacts), len(w.notes), len(w.texts), len(w.events) + len(w.bookings)) == (1, 1, 1, 1)
    assert {j["status"] for j in jobs.values()} == {"done"}


@pytest.mark.parametrize("trouble", ["before", "after"])
def test_a_crash_on_the_note_itself_leaves_one_note(rig, trouble):
    rig.world.contacts["77"] = {"id": "77", "properties": {"phone": "5555550188", "firstname": "Priya"}}
    rig.world.trouble["HubSpot"] = trouble
    rig.svc.queue_outbox(outbox(finished(), practice()))
    rig.drain()
    (note,) = rig.world.notes.values()
    assert reference("outbox:CA1:2:add call note") in note["properties"]["hs_note_body"]


@pytest.mark.parametrize("trouble", ["before", "after", "timeout"])
@pytest.mark.parametrize("calendar", ["google", "calcom"])
def test_a_move_and_a_cancellation_happen_once(rig, calendar, trouble):
    system = {"google": "Google Calendar", "calcom": "Cal.com"}[calendar]
    rig.svc.queue_outbox(outbox(finished(), practice(calendar)))
    rig.drain(1)
    moved = {"start": "2026-11-30T08:00", "previous_start": BOOKING["start"]}
    rig.world.trouble[system] = trouble
    rig.svc.queue_outbox(outbox(dict(finished("rescheduled", booking=moved), id="CA2"), practice(calendar)))
    rig.drain()
    live = [e["start"]["dateTime"][:16] for e in rig.world.events.values()] + [b["start"][:16] for b in rig.world.bookings.values() if b["status"] == "accepted"]
    assert live == [{"google": "2026-11-30T08:00", "calcom": "2026-11-30T13:00"}[calendar]]
    rig.world.trouble[system] = trouble
    rig.svc.queue_outbox(outbox(dict(finished("cancelled", booking=moved), id="CA3"), practice(calendar)))
    rig.drain()
    assert not rig.world.events and all(b["status"] == "cancelled" for b in rig.world.bookings.values())
    assert {j["status"] for j in rig.svc.jobs.list() if j["kind"] == "outbox.send"} == {"done"} and len(rig.world.texts) == 3


def test_a_booking_made_outside_the_agent_is_found_at_calcom_by_its_id(rig):
    rig.world.bookings = {f"u{i}": {"uid": f"u{i}", "status": "accepted", "start": "2026-11-24T14:00:00Z", "metadata": {"booking_id": f"B-{i}"}} for i in (1, 7003, 2)}
    rig.svc.queue_outbox(outbox(finished("cancelled"), practice("calcom")))
    rig.drain(1)
    assert [u for u, b in rig.world.bookings.items() if b["status"] == "cancelled"] == ["u7003"]


def test_a_late_insert_does_not_bring_back_a_cancelled_visit(rig):
    c, made, gone = Courier(rig.svc.s, rig.world), outbox(finished(), practice())[0], outbox(finished("cancelled"), practice())[0]
    rig.world.trouble["Google Calendar"] = 503
    rig.world.google = lambda *a: (200, {})  # the insert was lost behind the error
    with pytest.raises(ConnectionError):
        c.send(made, "k1", seq=1)
    del rig.world.google
    assert c.send(gone, "k2", seq=2)["status"] == "sent 404"
    assert c.send(made, "k1", seq=1)["status"] == "superseded" and not rig.world.events


def test_nothing_is_sent_while_the_check_has_no_answer(rig):
    c, text = Courier(rig.svc.s, rig.world), outbox(finished(), practice())[-1]
    rig.world.trouble["Twilio SMS"] = "timeout"
    with pytest.raises(ConnectionError):
        c.send(text, "k", seq=1)
    rig.now[0] += 3600
    c.http = lambda *a: (503, {})
    with pytest.raises(ConnectionError):
        c.send(text, "k", seq=1)
    assert len(rig.world.texts) == 1


def test_a_slow_search_is_given_time(rig):
    """A record just created may be missing from HubSpot's search. Right after sending, "not there" is not believed."""
    c, note = Courier(rig.svc.s, rig.world), outbox(finished(), practice())[2]
    c._contact(note["contact"], 5)
    rig.world.trouble["HubSpot"] = "timeout"
    with pytest.raises(ConnectionError):
        c.send(note, "k", seq=1)
    rig.world.hidden = True
    rig.now[0] += 30
    with pytest.raises(ConnectionError):
        c.send(note, "k", seq=1)
    rig.world.hidden = False
    rig.now[0] += 60
    assert c.send(note, "k", seq=1)["status"] == "already sent" and len(rig.world.notes) == 1


def test_the_same_words_sent_earlier_are_not_taken_for_this_text(rig):
    c, text = Courier(rig.svc.s, rig.world), outbox(finished(), practice())[-1]
    c.send(text, "first", seq=1)
    rig.world.trouble["Twilio SMS"] = "before"
    with pytest.raises(Crash):
        c.send(text, "second", seq=2)
    rig.now[0] += 301
    assert c.send(text, "second", seq=2)["status"] == "sent 201" and len(rig.world.texts) == 2


def test_a_refused_request_goes_to_a_person_not_round_and_round(rig):
    c, text = Courier(rig.svc.s, rig.world), outbox(finished(), practice())[-1]
    rig.world.trouble["Twilio SMS"] = 400
    with pytest.raises(Permanent):
        c.send(text, "k", seq=1)


def test_a_worker_killed_after_sending_does_not_text_twice(tmp_path):
    """A real process, really gone: it exits between Twilio's answer and saving it."""
    code = textwrap.dedent("""
        import json, os, sys, time
        from email.utils import formatdate
        from voicedesk.platform.store import Store
        from voicedesk.service import Service
        db, sent, die, ahead = sys.argv[1], sys.argv[2], sys.argv[3] == "die", float(sys.argv[4])
        svc = Service(Store(db, clock=lambda: time.time() + ahead), demo=True)
        def http(system, method, url, body=None, timeout=10):
            rows = [json.loads(x) for x in open(sent)] if os.path.exists(sent) else []
            if method == "GET":
                return 200, {"messages": rows[::-1]}
            with open(sent, "a") as f:
                f.write(json.dumps({"sid": f"SM{len(rows)}", "body": body["Body"], "direction": "outbound-api", "date_created": formatdate(time.time() + ahead, usegmt=True)}) + "\\n")
            if die:
                os._exit(9)
            return 201, {"sid": "SM"}
        svc.courier.http = http
        svc.queue_outbox([{"system": "Twilio SMS", "action": "send text", "method": "POST", "url": "https://api.twilio.com/x", "body": {"To": "+15555550188", "From": "x", "Body": "hi"}, "call_id": "CA1"}])
        svc.jobs.run_due()
        print(svc.jobs.list()[0]["status"])
    """)
    env = {**os.environ, **KEYS}
    root = Path(__file__).resolve().parent.parent

    def run(mode, ahead):
        return subprocess.run([sys.executable, "-c", code, str(tmp_path / "v.db"), str(tmp_path / "sent"), mode, str(ahead)], env=env, cwd=root, capture_output=True, text=True)
    assert run("die", 0).returncode == 9
    r = run("live", 400)
    assert r.stdout.strip() == "done", r.stderr
    assert len((tmp_path / "sent").read_text().splitlines()) == 1
