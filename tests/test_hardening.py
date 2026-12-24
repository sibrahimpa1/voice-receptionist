"""Security and reliability: each test is a problem that was found in the code and fixed."""
import csv
import io
import multiprocessing
from datetime import datetime

import pytest

from voicedesk import guard
from voicedesk import providers as PV
from voicedesk.agent import Call, ReplayModel
from voicedesk.clinic import load, local_time
from voicedesk.platform import netguard
from voicedesk.platform.audit import Audit
from voicedesk.platform.auth import Forbidden
from voicedesk.platform.jobs import Jobs, Permanent
from voicedesk.platform.store import Store
from voicedesk.service import Service, csv_cell

OPEN, NIGHT = "2026-11-20T10:00", "2026-11-20T22:00"


def a_call(at=OPEN, model=None, caller_id="+15555550190"):
    c = load()
    c.now = datetime.strptime(at, "%Y-%m-%dT%H:%M")
    return Call(c, model or ReplayModel({"turns": []}), "T", caller_id=caller_id)


# ---------- emergencies ----------
@pytest.mark.parametrize("text", [
    "my face is swollen", "his tooth got knocked out", "she knocked her front tooth out", "a knocked-out tooth", "I can\u2019t breathe",
    "I have trouble swallowing", "it bled all night", "this is an emergency", "I'm in terrible pain", "I have an abscess",
    "tengo la cara hinchada", "no puedo respirar", "me sale mucha sangre", "tengo un dolor muy fuerte", "es una emergencia"])
def test_emergency_words(text):
    assert guard.precheck(text)["rule"] == "emergency"


@pytest.mark.parametrize("at", [OPEN, NIGHT])
@pytest.mark.parametrize("text", ["my face is swollen", "Hola, por favor, tengo la cara hinchada, necesito una cita"])
def test_a_noisy_or_spanish_emergency_is_still_an_emergency(at, text):
    call = a_call(at)
    call.turn(text, {"confidence": 0.2})
    assert call.done and call.outcome == "handoff" and call.handoff["priority"] == "urgent"
    assert call.handoff["to"] == call.clinic.data["phone_handoff" if at == OPEN else "phone_oncall"]


def test_breathing_trouble_hears_911_first_even_at_night():
    call = a_call(NIGHT)
    said = call.turn("my throat is swelling and I can't breathe")
    assert said.index("911") < said.index("connecting")


def test_an_unanswered_emergency_goes_on_and_then_alerts():
    call = a_call()
    call.turn("my jaw is swollen")
    assert call.next_transfer()["to"] == call.clinic.data["phone_oncall"]
    assert call.next_transfer() is None
    assert call.outcome == "callback" and call.callback["priority"] == "urgent" and call.callback["due"] == OPEN
    assert "911" in call.events[-1]["text"]


# ---------- the model ----------
class Broken:
    def __init__(self, *out):
        self.out = list(out)

    def next(self, *a):
        r = self.out.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_a_model_outage_never_drops_the_call():
    call = a_call(model=Broken(TimeoutError(), TimeoutError()))
    assert "once more" in call.turn("I'd like a cleaning")
    call.turn("a cleaning")
    assert call.outcome == "handoff" and call.handoff["reason"] == "agent_unavailable"
    night = a_call(NIGHT, Broken(TimeoutError(), TimeoutError()))
    night.turn("a cleaning")
    night.turn("a cleaning")
    assert night.outcome == "callback"


@pytest.mark.parametrize("action", [None, [], {"tool": "choose", "args": {"option": True}}, {"tool": "_t_book"}, {"tool": "turn", "args": {}}, {"say": 5},
                                    {"tool": "find_slots", "args": {"service": "cleaning", "after": "next tuesday", "part_of_day": 3}},
                                    {"tool": "lookup_booking", "args": {"phone": 12}}, {"fields": "x", "say": "hi"}, {"fields": {"name": 4}, "say": "hi"}])
def test_malformed_model_output_is_survived(action):
    call = a_call(model=Broken(action))
    assert call.turn("hello there")
    assert call.booking is None


@pytest.mark.parametrize("text", ["no, that's wrong, book it for friday", "yes but not that one", "actually go ahead with the other", "wait, yes?", "don't book it"])
def test_an_unclear_yes_is_not_a_yes(text):
    assert not guard.is_yes(text)


def test_clear_yes_and_whole_figures():
    assert guard.is_yes("yes, no problem") and guard.is_yes("yes that\u2019s right")
    src = load().kb("prices")
    assert guard.grounded("A cleaning is $14.", src) and guard.grounded("A cleaning is $145.00.", src) == []
    assert guard.grounded("We're open 8 to 5 on Monday.", load().kb("hours")) == []


# ---------- webhooks in ----------
def test_public_demo_secrets_open_nothing_outside_the_demo(monkeypatch):
    monkeypatch.delenv("VAPI_SERVER_SECRET", raising=False)
    svc, body = Service(demo=False), PV.samples()["vapi"]
    with pytest.raises(PermissionError):
        svc.webhook("vapi", {"x-vapi-secret": "demo-vapi-secret"}, body)
    with pytest.raises(PermissionError):
        svc.webhook("vapi", {"x-vapi-secret": ""}, body)
    monkeypatch.setenv("VAPI_SERVER_SECRET", "s3cret")
    assert svc.webhook("vapi", {"x-vapi-secret": "s3cret"}, body)[0]["kind"] == "speech"


def test_twilio_signature_covers_blank_fields_and_the_public_url():
    body = b"CallSid=CA1&CallerName=&CallStatus=ringing"
    sig = PV.twilio_signature("tok", "https://desk.example/voice", {"CallSid": "CA1", "CallerName": "", "CallStatus": "ringing"})
    assert PV.verify("twilio", "tok", {"X-Twilio-Signature": sig}, body, PV.public_url("http://10.0.0.4:8000/voice", "https://desk.example/"))
    assert not PV.verify("twilio", "tok", {"X-Twilio-Signature": "caf\u00e9"}, body, "https://desk.example/voice")


def test_an_event_is_only_marked_handled_with_its_effects(monkeypatch):
    svc, body = Service(demo=True), PV.samples()["vapi"]
    h = {"x-vapi-secret": "demo-vapi-secret"}
    record = svc.audit.record
    monkeypatch.setattr(svc.audit, "record", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("crash")))
    with pytest.raises(RuntimeError):
        svc.webhook("vapi", h, body)
    monkeypatch.setattr(svc.audit, "record", record)
    assert isinstance(svc.webhook("vapi", h, body), list)  # the platform's retry is processed, not dropped as a duplicate


# ---------- webhooks out ----------
@pytest.mark.parametrize("url", ["http://hooks.example/x", "https://127.0.0.1/x", "https://169.254.169.254/latest", "https://[::1]/", "https://10.1.2.3/",
                                 "https://[::ffff:10.0.0.1]/", "https://localhost/x", "https://db.internal/", "https://user:pw@hooks.example/", "https://hooks.example:22/",
                                 "https://2130706433/", "https://hooks.example/a b", "", None])
def test_webhook_addresses_that_are_refused(url):
    with pytest.raises(netguard.Blocked):
        netguard.check_url(url)


def test_a_name_that_resolves_inside_is_refused_before_connecting():
    def connect(*a):
        raise AssertionError("must not connect")
    for ips in (["10.0.0.5"], ["93.184.215.14", "127.0.0.1"]):
        with pytest.raises(netguard.Blocked):
            netguard.post("https://hooks.example/x", b"{}", {}, lookup=lambda *a, **k: [(0, 0, 0, "", (i, 443)) for i in ips], connect=connect)


# ---------- data out ----------
def test_exports_do_not_carry_formulas():
    svc = Service(demo=True)
    svc.record_call({"id": "C-1", "at": OPEN, "outcome": "answered", "events": [], "summary": '=HYPERLINK("http://x","y")', "caller_id": "+15555550190"}, "Downtown")
    row = next(csv.DictReader(io.StringIO(svc.export_csv("helen", "calls"))))
    assert row["summary"].startswith("'=") and row["caller_id"] == "+15555550190"
    assert [csv_cell(v) for v in ("@x", "-2+3", "-5", "")] == ["'@x", "'-2+3", "-5", ""]


# ---------- jobs, store, two processes ----------
def test_a_job_whose_worker_died_is_taken_over_once_and_not_overwritten():
    t = [0.0]
    s = Store(clock=lambda: t[0])
    j, ran = Jobs(s, Audit(s), lease=60), []

    @j.handler("x")
    def x(p, job):
        ran.append(job["attempts"])
        if job["attempts"] == 1:
            t[0] += 61                 # this worker hangs past its lease and another one takes the job
            j.run_due()
            return "stale"
        return "fresh"
    jid = j.enqueue("x", {}, max_attempts=2)["id"]
    j.run_due()
    assert ran == [1, 2] and j.get(jid)["result"] == "fresh"


def test_a_job_that_kills_every_worker_is_parked():
    t = [0.0]
    s = Store(clock=lambda: t[0])
    j = Jobs(s, Audit(s), lease=60)

    @j.handler("x")
    def x(p, job):
        raise KeyboardInterrupt
    jid = j.enqueue("x", {}, max_attempts=2)["id"]
    for _ in range(2):
        with pytest.raises(KeyboardInterrupt):
            j.run_due()
        assert j.run_due() == []       # still leased
        t[0] += 61
    j.run_due()
    assert j.get(jid)["status"] == "dead"


def _hammer(path, name):
    s = Store(path)
    a, j = Audit(s), Jobs(s)
    for i in range(40):
        a.record(name, "tick", str(i))
        j.enqueue("t", {}, key=f"k{i}")


def test_two_processes_share_one_file_without_breaking_the_audit_chain(tmp_path):
    db = str(tmp_path / "v.db")
    Store(db)
    ctx = multiprocessing.get_context("spawn")
    ps = [ctx.Process(target=_hammer, args=(db, n)) for n in ("api", "worker")]
    [p.start() for p in ps]
    [p.join(60) for p in ps]
    s = Store(db)
    assert [p.exitcode for p in ps] == [0, 0]
    assert Audit(s).verify()["ok"] and len(Audit(s).entries(limit=500)) == 80 and Jobs(s).counts() == {"queued": 40}


def test_a_call_is_never_stored_without_its_callback(monkeypatch):
    svc = Service(demo=True)
    r = {"id": "C-1", "at": OPEN, "outcome": "callback", "events": [], "callback": {"reason": "silence", "due": OPEN, "phone": "+15555550190"}}
    real = svc._promise
    monkeypatch.setattr(svc, "_promise", lambda *a: (_ for _ in ()).throw(RuntimeError("crash")))
    with pytest.raises(RuntimeError):
        svc.record_call(r, "Downtown")
    monkeypatch.setattr(svc, "_promise", real)
    svc.record_call(r, "Downtown")
    assert len(svc.callbacks("rosa", state="open")) == 1


def test_nobody_else_can_release_a_claimed_callback():
    svc = Service(demo=True)
    svc.roles.users = dict(svc.roles.users, sam={"name": "Sam Lee", "role": "Front desk"})
    svc.record_call({"id": "C-1", "at": OPEN, "outcome": "callback", "events": [], "callback": {"reason": "silence", "due": OPEN, "phone": None}}, "Downtown")
    svc.work_callback("rosa", "CB-301", "claim")
    with pytest.raises(Forbidden):
        svc.work_callback("sam", "CB-301", "release")


def test_the_practice_clock_follows_daylight_saving():
    from datetime import timezone
    assert local_time(datetime(2026, 7, 1, 16, 0, tzinfo=timezone.utc), "America/New_York").hour == 12
    assert local_time(datetime(2026, 12, 1, 16, 0, tzinfo=timezone.utc), "America/New_York").hour == 11


# ---------- over HTTP ----------
def _api(svc):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from voicedesk.api import make_app
    return TestClient(make_app(svc), raise_server_exceptions=False)


def test_a_header_is_not_a_login_outside_the_demo():
    svc = Service(demo=False)
    c = _api(svc)
    assert c.get("/api/calls", headers={"X-User": "omar"}).status_code == 401
    k = svc.keys.create("omar", "first", "command line")["key"]
    assert c.get("/api/calls", headers={"X-API-Key": k}).status_code == 200
    assert c.get("/openapi.json").status_code == 404 and c.get("/api/health").status_code == 401
    assert c.get("/healthz").json() == {"ok": True} == c.get("/readyz").json()


def test_every_api_route_needs_a_caller():
    c = _api(Service(demo=False))
    for r in c.app.routes:
        if r.path.startswith("/api/") and "/providers/" not in r.path:
            url = r.path.replace("{", "").replace("}", "")
            for m in r.methods - {"HEAD"}:
                assert c.request(m, url).status_code == 401, (m, url)


def test_limits_headers_and_quiet_errors(monkeypatch):
    svc = Service(demo=True)
    c = _api(svc)
    big = c.post("/api/providers/vapi/events", content=b"x" * 300_000)
    assert big.status_code == 413
    r = c.get("/healthz")
    assert r.headers["x-content-type-options"] == "nosniff" and "default-src 'none'" in r.headers["content-security-policy"]
    monkeypatch.setattr(svc, "calls", lambda *a, **k: 1 / 0)
    boom = c.get("/api/calls", headers={"X-User": "omar"})
    assert boom.status_code == 500 and "division" not in boom.text
    assert c.post("/api/callbacks/CB-1/claim", headers={"X-User": "rosa", "If-Match": "abc"}).status_code == 400
    assert c.post("/api/providers/skype/events").status_code == 404
    assert c.post("/api/providers/vapi/events", content=b"nonsense", headers={"x-vapi-secret": "demo-vapi-secret"}).status_code == 422


# ---------- the live line ----------
def _line(model=None, at=datetime(2026, 11, 20, 12, 30), **kw):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from voicedesk.live import make_app
    return TestClient(make_app(lambda sid: model or ReplayModel({"turns": []}), clinic=load(), clock=lambda: at, deliver_outbox=False, **kw))


def test_the_line_refuses_unsigned_requests(monkeypatch):
    monkeypatch.delenv("PUBLIC_URL", raising=False)
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    c = _line(demo=False, auth_token="tok")
    p = {"CallSid": "CA1", "From": "+15555550190"}
    assert c.post("/voice", data=p).status_code == 403
    sig = PV.twilio_signature("tok", "http://testserver/voice", p)
    assert c.post("/voice", data=p, headers={"X-Twilio-Signature": sig}).status_code == 200
    assert c.get("/calls/CA1").status_code == 404                      # transcripts are not on the public line
    assert _line(demo=False).post("/voice", data=p).status_code == 403  # no token configured: closed, not open


def test_a_repeated_webhook_does_not_run_the_turn_twice():
    c = _line(demo=True)
    c.post("/voice", data={"CallSid": "CA1", "From": "+15555550190"})
    h = {"I-Twilio-Idempotency-Token": "t1"}
    a, b = c.post("/turn", data={"CallSid": "CA1"}, headers=h), c.post("/turn", data={"CallSid": "CA1"}, headers=h)
    assert a.text == b.text and "<Gather" in b.text                    # one silence, not two


def test_nobody_picks_up_then_the_caller_gets_a_callback():
    svc = Service(demo=True)
    c = _line(demo=True, service=svc)
    c.post("/voice", data={"CallSid": "CA1", "From": "+15555550190"})
    assert ">+15555550100</Dial>" in c.post("/turn", data={"CallSid": "CA1", "SpeechResult": "my face is swollen"}).text
    assert ">+15555550199</Dial>" in c.post("/transfer", data={"CallSid": "CA1", "DialCallStatus": "no-answer"}).text
    end = c.post("/transfer", data={"CallSid": "CA1", "DialCallStatus": "busy"}).text
    assert "911" in end and "<Hangup/>" in end
    q = svc.callbacks("rosa", state="open")
    assert [(x["priority"], x["reason"]) for x in q] == [("urgent", "emergency")]
    c.post("/transfer", data={"CallSid": "CA1", "DialCallStatus": "busy"})
    assert len(svc.callbacks("rosa")) == 1 and svc.call("rosa", "CA1")["outcome"] == "callback"


def test_a_caller_who_hangs_up_still_leaves_a_record():
    svc = Service(demo=True)
    c = _line(demo=True, service=svc)
    c.post("/voice", data={"CallSid": "CA2", "From": "+15555550190"})
    c.post("/turn", data={"CallSid": "CA2"})
    for _ in range(2):
        assert c.post("/status", data={"CallSid": "CA2", "CallStatus": "completed"}).status_code == 204
    assert svc.call("rosa", "CA2")["outcome"] == "no action" and svc.calls("rosa")["total"] == 1


def test_a_failed_calendar_or_crm_request_is_retried(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "x")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC1")
    t = [1795438800.0]
    svc = Service(Store(clock=lambda: t[0]), demo=True)
    out = iter([(503, {}), (200, {"messages": []}), (200, {"sid": "SM1"})])  # refused, looked up, sent
    svc.courier.http = lambda *a: next(out)
    svc.queue_outbox([{"system": "Twilio SMS", "action": "send text", "method": "POST", "url": "https://api.twilio.com/x",
                       "body": {"To": "+15555550188", "From": "x", "Body": "hi"}, "call_id": "C-1"}])
    svc.jobs.run_due()
    t[0] += 120
    svc.jobs.run_due()
    assert svc.jobs.list()[0]["result"]["status"] == "sent 200"


def test_permanent_is_still_permanent():
    s = Store()
    j = Jobs(s)

    @j.handler("x")
    def x(p, job):
        raise Permanent("no")
    j.enqueue("x", {})
    assert j.run_due()[0]["status"] == "dead"
