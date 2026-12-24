"""Round 2: inbound calls in the service, the callback queue, quality drift, keys, limits, webhooks, exports, migrations."""
import json

import pytest

from voicedesk import watch as W
from voicedesk.platform.auth import Forbidden
from voicedesk.platform.store import MIGRATIONS, Conflict, Store
from voicedesk.service import Service


def clocked(path=":memory:", start=1795438800.0):
    clock = [start]
    return Service(Store(path, clock=lambda: clock[0])), clock


def call(cid, at, outcome="answered", **kw):
    return {"id": cid, "at": at, "outcome": outcome, "events": kw.pop("events", []), **kw}


def test_migrations_are_versioned_and_run_once(tmp_path):
    db = str(tmp_path / "v.db")
    s = Store(db)
    assert s.schema_version() == MIGRATIONS[-1][0]
    assert Store(db).migrate() == []


def test_a_call_is_stored_once_and_survives_restart(tmp_path):
    db = str(tmp_path / "v.db")
    svc, _ = clocked(db)
    svc.record_call(call("C-1", "2026-11-20T10:00", "booked", booking={"id": "B-1", "start": "2026-11-24T09:00", "service": "cleaning"}), "Downtown")
    svc.record_call(call("C-1", "2026-11-20T10:00", "booked"), "Downtown")
    again, _ = clocked(db)
    page = again.calls("rosa")
    assert page["total"] == 1 and page["items"][0]["booking"]["id"] == "B-1"


def test_call_list_filters_and_search():
    svc, _ = clocked()
    svc.record_call(call("C-1", "2026-11-19T10:00", events=[{"who": "caller", "text": "Do you do whitening?"}]), "Downtown")
    svc.record_call(call("C-2", "2026-11-20T10:00", "handoff", handoff={"reason": "emergency", "priority": "urgent", "to": "+1"}), "Eastside")
    assert [c["id"] for c in svc.calls("ivy", q="whitening")["items"]] == ["C-1"]
    assert [c["id"] for c in svc.calls("ivy", outcome="handoff")["items"]] == ["C-2"]
    assert [c["id"] for c in svc.calls("ivy", location="eastside")["items"]] == ["C-2"]
    assert svc.calls("ivy", limit=1, offset=1)["items"][0]["id"] == "C-1"


def test_callback_priority_comes_from_the_reason():
    assert W.priority("emergency") == "urgent" and W.priority("upset_caller") == "high" and W.priority("silence") == "normal"
    from datetime import datetime
    rows = [{"id": "a", "priority": "normal", "due": "2026-11-23T08:00", "state": "open"},
            {"id": "b", "priority": "high", "due": "2026-11-23T09:00", "state": "open"},
            {"id": "c", "priority": "high", "due": "2026-11-23T08:30", "state": "open"}]
    assert [r["id"] for r in W.ordered(rows, datetime(2026, 11, 23, 9, 10))] == ["c", "b", "a"]


def _with_callback(svc, reason="upset_caller", due="2026-11-23T08:00"):
    svc.record_call(call("C-9", "2026-11-21T15:00", "callback", callback={"reason": reason, "priority": "high", "due": due, "phone": "+15555550199"}), "Eastside")
    return svc.callbacks("rosa", state="open")[0]


def test_claim_and_close_with_version_checks():
    svc, _ = clocked()
    cb = _with_callback(svc)
    assert cb["priority"] == "high"
    svc.work_callback("rosa", cb["id"], "claim", expect_version=cb["version"])
    with pytest.raises(Conflict):
        svc.work_callback("helen", cb["id"], "claim", expect_version=cb["version"])
    with pytest.raises(Forbidden):
        svc.work_callback("ivy", cb["id"], "done")
    with pytest.raises(Forbidden):  # another front-desk person can't close a call Rosa is making
        svc.roles.users["sam"] = {"name": "Sam Lee", "role": "Front desk"}
        svc.work_callback("sam", cb["id"], "done")
    done = svc.work_callback("rosa", cb["id"], "done", note="booked")
    assert done["state"] == "done"
    with pytest.raises(ValueError):
        svc.work_callback("rosa", cb["id"], "done")


def test_overdue_callback_escalates_once():
    svc, clock = clocked()  # 08:00 Eastern
    cb = _with_callback(svc, due="2026-11-23T08:00")
    assert svc.check_callbacks()["escalated"] == []
    clock[0] += 31 * 60
    assert svc.check_callbacks()["escalated"] == [cb["id"]]
    assert svc.check_callbacks()["escalated"] == []
    svc.jobs.run_due()
    assert any("late" in c["text"] for c in svc.adapters["slack"].calls)


def test_schedule_is_idempotent_per_slot_and_day():
    svc, clock = clocked()
    svc.schedule()
    svc.schedule()
    kinds = [j["kind"] for j in svc.jobs.list()]
    assert kinds.count("callbacks.sla") == 1 and kinds.count("quality.daily") == 1


def _day(d, n, handoffs=0, noisy=0):
    out = []
    for i in range(n):
        ev = [{"who": "caller", "text": "hi", "confidence": 0.4 if i < noisy else 0.95},
              {"who": "agent", "text": "ok", "latency": {"stt": 200, "llm": 1100, "tools": 50, "tts": 300}}]
        out.append(call(f"{d}-{i}", f"{d}T10:00", handoff={"reason": "asked_for_person", "priority": "normal", "to": "+1"} if i < handoffs else None, events=ev))
    return out


def test_drift_flags_a_real_jump_with_the_calls_behind_it():
    by = {"2026-11-16": _day("2026-11-16", 20, 2), "2026-11-17": _day("2026-11-17", 20, 3), "2026-11-18": _day("2026-11-18", 20, 2),
          "2026-11-19": _day("2026-11-19", 20, 8)}
    rows = [r for r in W.drift(by) if r["flagged"]]
    assert [(r["day"], r["metric"]) for r in rows] == [("2026-11-19", "handoff_rate")]
    assert len(rows[0]["calls"]) == 8


def test_drift_ignores_noise_and_small_days():
    by = {"2026-11-16": _day("2026-11-16", 20, 2), "2026-11-17": _day("2026-11-17", 20, 3), "2026-11-18": _day("2026-11-18", 20, 2),
          "2026-11-19": _day("2026-11-19", 20, 3), "2026-11-20": _day("2026-11-20", 4, 3)}
    assert not [r for r in W.drift(by) if r["flagged"]]


def test_quality_alert_goes_out_once():
    svc, _ = clocked()
    for d, h in (("2026-11-16", 2), ("2026-11-17", 2), ("2026-11-18", 3), ("2026-11-19", 9)):
        for c in _day(d, 20, h):
            svc.record_call(c, "Downtown", "simulated")
    assert svc.check_quality("2026-11-19")["flagged"] == ["handoff_rate"]
    svc.check_quality("2026-11-19")
    svc.jobs.run_due()
    assert sum("handed to a person" in c["text"] for c in svc.adapters["slack"].calls) == 1


def test_outgoing_webhooks_are_signed_and_retried():
    from voicedesk.platform.access import sign
    svc, _ = clocked()
    sub = svc.subscribe("omar", "https://hooks.example/sw", ["call.handoff"])
    with pytest.raises(ValueError):
        svc.subscribe("omar", "http://hooks.example/sw", ["call.handoff"])
    with pytest.raises(Forbidden):
        svc.subscribe("rosa", "https://hooks.example/sw", ["call.handoff"])
    svc.adapters["webhooks"].failing["https://hooks.example/sw"] = 1
    svc.record_call(call("C-5", "2026-11-20T10:00", "handoff", handoff={"reason": "emergency", "priority": "urgent", "to": "+1"}), "Downtown")
    svc.jobs.run_due()
    svc.s.clock = (lambda t: (lambda: t))(svc.s.clock() + 600)
    svc.jobs.run_due()
    sent = svc.adapters["webhooks"].calls
    assert len(sent) == 2 and json.loads(sent[0]["body"])["id"] == json.loads(sent[1]["body"])["id"]
    h = sent[1]["headers"]
    assert h["X-Switchboard-Signature"] == sign(sub["secret"], h["X-Switchboard-Timestamp"], sent[1]["body"].encode())


def test_provider_webhook_retry_is_handled_once():
    from voicedesk import providers as PV
    svc, _ = clocked()
    smp = PV.samples()
    h = {"x-vapi-secret": svc.s.setting("vapi_secret")}
    first = svc.webhook("vapi", h, smp["vapi"])
    assert isinstance(first, list)
    assert svc.webhook("vapi", h, smp["vapi"])["duplicate"] is True
    assert [e["outcome"] for e in svc.hooks.recent()] == ["duplicate", "accepted"]


def test_settings_have_ranges():
    svc, _ = clocked()
    with pytest.raises(ValueError):
        svc.update_setting("omar", "callback_grace_minutes", 0)
    with pytest.raises(ValueError):
        svc.update_setting("omar", "provider", "skype")
    svc.update_setting("omar", "callback_grace_minutes", "45")
    assert svc.s.setting("callback_grace_minutes") == 45


def test_exports_need_the_right_role():
    svc, _ = clocked()
    svc.record_call(call("C-1", "2026-11-20T10:00", "booked"), "Downtown")
    assert svc.export_csv("helen", "calls").splitlines()[0].startswith("id,at,location,outcome")
    with pytest.raises(Forbidden):
        svc.export_csv("rosa", "calls")


def test_demo_run_shows_the_new_parts():
    from voicedesk.service import demo_run
    svc = demo_run()
    snap = svc.snapshot()
    assert snap["audit_ok"]["ok"]
    assert any(r["flagged"] for r in snap["quality"])
    assert snap["queue_view"]["rows"] and any(r.get("escalated") for r in snap["queue_view"]["rows"])
    assert any(e["outcome"] == "duplicate" for e in snap["webhook_events"])
    assert any(k["revoked_at"] for k in snap["keys"])


fastapi = pytest.importorskip("fastapi")


def _client(svc):
    from fastapi.testclient import TestClient

    from voicedesk.api import make_app
    return TestClient(make_app(svc))


def test_api_calls_callbacks_and_if_match():
    svc, _ = clocked()
    svc.record_call(call("C-1", "2026-11-20T10:00", "booked"), "Downtown")
    cb = _with_callback(svc)
    c = _client(svc)
    assert c.get("/api/calls").status_code == 401
    r = c.get("/api/calls?outcome=booked", headers={"X-User": "ivy"}).json()
    assert r["total"] == 1 and "events" not in r["items"][0]
    assert c.get("/api/calls/C-1", headers={"X-User": "ivy"}).json()["events"] == []
    assert c.get("/api/calls/C-404", headers={"X-User": "ivy"}).status_code == 404
    q = c.get("/api/callbacks?state=open", headers={"X-User": "rosa"}).json()
    assert q[0]["id"] == cb["id"]
    ok = c.post(f"/api/callbacks/{cb['id']}/claim", headers={"X-User": "rosa", "If-Match": str(cb["version"])})
    assert ok.status_code == 200
    late = c.post(f"/api/callbacks/{cb['id']}/claim", headers={"X-User": "helen", "If-Match": str(cb["version"])})
    assert late.status_code == 409
    assert c.post(f"/api/callbacks/{cb['id']}/done", headers={"X-User": "ivy"}, json={"note": "x"}).status_code == 403
    assert c.post(f"/api/callbacks/{cb['id']}/done", headers={"X-User": "rosa"}, json={"note": "booked"}).json()["state"] == "done"


def test_api_keys_limits_settings_and_exports():
    svc, _ = clocked()
    c = _client(svc)
    k = c.post("/api/keys", headers={"X-User": "omar"}, json={"user": "forms", "label": "Website form"}).json()
    assert c.get("/api/health", headers={"X-User": "ivy"}).json()["schema_version"] == MIGRATIONS[-1][0]
    assert c.post("/api/keys", headers={"X-User": "rosa"}, json={"user": "forms"}).status_code == 403
    assert c.get("/api/calls", headers={"X-API-Key": k["key"]}).status_code == 403  # the form's account can only submit leads
    c.delete(f"/api/keys/{k['id']}", headers={"X-User": "omar"})
    assert c.get("/api/calls", headers={"X-API-Key": k["key"]}).status_code == 401
    assert c.put("/api/settings/callback_grace_minutes", headers={"X-User": "omar"}, json={"value": 999}).status_code == 422
    assert c.put("/api/settings/callback_grace_minutes", headers={"X-User": "omar"}, json={"value": 20}).json()["value"] == 20
    assert c.get("/api/export/calls.csv", headers={"X-User": "rosa"}).status_code == 403
    assert c.get("/api/export/callbacks.csv", headers={"X-User": "helen"}).headers["content-type"].startswith("text/csv")
    svc.limits.per_minute = 2
    svc.limits.buckets.clear()
    codes = [c.get("/api/callbacks", headers={"X-User": "ivy"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_live_webhook_hands_finished_calls_to_the_service():
    from fastapi.testclient import TestClient

    from voicedesk.agent import ReplayModel, load_recordings
    from voicedesk.clinic import load
    from voicedesk.live import make_app as live_app
    rec = next(r for r in load_recordings() if r["id"] == "C-104")
    svc, _ = clocked()
    clinic = load()
    from datetime import datetime
    app = live_app(model_factory=lambda sid: ReplayModel(rec), clinic=clinic, clock=lambda: datetime(2026, 11, 20, 12, 41),
                   deliver_outbox=False, service=svc)
    c = TestClient(app)
    c.post("/voice", data={"CallSid": "CA1", "From": "+15555550142"})
    for t in rec["turns"]:
        c.post("/turn", data={"CallSid": "CA1", "SpeechResult": t["caller"], "Confidence": "0.95"})
        if svc.s.get("calls", "CA1"):
            break
    stored = svc.call("ivy", "CA1")
    assert stored["source"] == "live" and stored["outcome"] == "handoff"
