import json
import urllib.parse
from datetime import datetime, timezone

import pytest

from voicedesk import outbound as OB
from voicedesk import providers as PV
from voicedesk.platform.auth import Forbidden
from voicedesk.service import Service, demo_run

EVALS = {"v1": {"score": {"right_outcome": 60, "model_mistakes": 18, "caught": 18}},
         "v2": {"score": {"right_outcome": 60, "model_mistakes": 3, "caught": 3}},
         "v3": {"score": {"right_outcome": 58, "model_mistakes": 2, "caught": 2}}}


@pytest.fixture(scope="module")
def svc():
    return demo_run(evals=EVALS)


def st(svc, cid):
    return svc.s.get("contacts", cid)


def t(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)


def test_calling_window_uses_the_callee_timezone():
    cfg = OB.DEFAULTS
    assert not OB.in_window(t("2026-11-23 13:30"), -5, cfg)                     # 08:30 Eastern
    assert OB.next_window(t("2026-11-23 13:30"), -5, cfg) == t("2026-11-23 14:00")
    assert OB.next_window(t("2026-11-23 15:00"), -8, cfg) == t("2026-11-23 17:00")  # 09:00 Pacific
    assert OB.next_window(t("2026-11-26 02:00"), -5, cfg) == t("2026-11-28 14:00")  # Thanksgiving and the day after are skipped
    assert OB.next_window(t("2026-11-29 15:00"), -5, cfg) == t("2026-11-30 14:00")  # never on a Sunday


def test_prechecks_block_before_dialling(svc):
    assert "consent" in st(svc, "C-2")["outcome"]
    assert "do-not-call" in st(svc, "C-3")["outcome"]
    assert "valid phone" in st(svc, "L-4")["outcome"]
    assert "texts" in st(svc, "R-4")["outcome"]
    assert not any(e["detail"].get("why") is None for e in svc.audit.entries() if e["action"] == "call.blocked")


def test_reminder_without_consent_but_recall_needs_it():
    camp = {"purpose": "transactional"}
    assert OB.precheck({"phone": "+15555550131"}, camp, set()) is None
    assert OB.precheck({"phone": "+15555550131"}, {"purpose": "marketing"}, set()) == "no consent on file for marketing calls"


def test_attempts_spaced_and_capped(svc):
    r3 = st(svc, "R-3")
    assert [a["local"] for a in r3["attempts"]] == ["Mon 09:00", "Mon 13:00", "Mon 17:00"]
    assert r3["_status"] == "unreached"
    assert any(k.startswith("R-3:unreached") for k in svc.adapters["sms"].done)


def test_voicemail_carries_nothing_clinical(svc):
    vms = [a["voicemail"] for a in st(svc, "R-3")["attempts"] if a.get("voicemail")]
    assert vms and all(not OB.PHI_WORDS.search(v) for v in vms)
    assert OB.PHI_WORDS.search("Hi Grace, about your cleaning tomorrow at 9am")


def test_reschedule_and_bookings_respect_the_calendar(svc):
    assert st(svc, "R-2")["outcome"].startswith("moved to 2026-11-25")
    for b in svc.clinic.bookings:
        if b.get("moved") or b.get("new"):
            assert not b["start"].startswith(("2026-11-26", "2026-11-27"))
    assert st(svc, "C-1")["outcome"].startswith("booked")


def test_speed_to_lead_and_qualification(svc):
    assert st(svc, "L-3")["speed_minutes"] <= 5 and st(svc, "L-3")["_status"] == "handed off"
    assert st(svc, "L-1")["waited"] == "outside calling hours" and st(svc, "L-1")["outcome"].startswith("transferred to the treatment coordinator")
    assert st(svc, "L-2")["attempts"][0]["local"] == "Mon 09:00"                  # 09:00 Pacific
    assert OB.qualify({"need": "cleaning", "insurance": "Aetna", "when": "someday"})["route"] == "follow_up"


def test_every_call_opens_with_the_disclosure(svc):
    for c in svc.s.list("contacts"):
        if c.get("transcript"):
            assert c["transcript"][0]["text"].startswith(OB.DISCLOSURE)


def test_dial_retry_and_dead_number(svc):
    jobs = [j for j in svc.jobs.list() if j["kind"] == "outbound.dial"]
    assert any(j["attempts"] == 2 and j["status"] == "done" for j in jobs)        # Twilio 503 recovered
    dead = [j for j in jobs if "21217" in (j["last_error"] or "")]
    assert dead and dead[0]["status"] == "dropped"
    assert {a["actor"] for a in svc.audit.entries() if a["action"] == "denied"} >= {"rosa"}


def test_after_call_work_is_idempotent(svc):
    before = dict(svc.adapters["calendar"].done)
    svc._after("C-1:1")
    assert svc.adapters["calendar"].done == before


def test_campaign_needs_approval():
    s = Service()
    s.draft_campaigns("helen")
    with pytest.raises(Forbidden):
        s.start("rosa", "recall")
    with pytest.raises(Forbidden):
        s.approve("rosa", "recall")
    s.approve("helen", "recall")
    with pytest.raises(ValueError):
        s.approve("helen", "recall")


def test_provider_events_normalize_to_one_shape():
    smp = PV.samples()
    tw, = PV.normalize("twilio", smp["twilio"])
    va, = PV.normalize("vapi", smp["vapi"])
    assert (tw["kind"], tw["text"]) == (va["kind"], va["text"]) == ("speech", "I'd like to book a cleaning next week")
    tool, = PV.normalize("vapi", smp["vapi_tool"])
    assert tool["tool"] == "find_slots" and tool["args"]["service"] == "cleaning"
    end, = PV.normalize("retell", smp["retell"])
    assert end["kind"] == "ended" and end["seconds"] == 152
    for p in ("twilio", "vapi", "retell"):
        assert PV.dial_request(p, "+15555550131", "+15555550100", "agent", "R-1:1")["method"] == "POST"


def test_signatures(svc):
    smp = PV.samples()
    url = "https://desk.example/api/providers/twilio/events"
    params = dict(urllib.parse.parse_qsl(smp["twilio"].decode()))
    assert PV.verify("twilio", "tok", {"X-Twilio-Signature": PV.twilio_signature("tok", url, params)}, smp["twilio"], url)
    assert not PV.verify("twilio", "tok", {"X-Twilio-Signature": PV.twilio_signature("other", url, params)}, smp["twilio"], url)
    assert not PV.verify("retell", "k", {"x-retell-signature": "00"}, smp["retell"])
    assert any(a["action"] == "webhook.rejected" for a in svc.audit.entries())


def test_prompt_gate(svc):
    assert svc.s.setting("prompt_version") == "v2"
    with pytest.raises(ValueError):
        svc.promote("helen", "v3", EVALS)       # fewer mistakes but two scenarios end wrong
    assert svc.s.setting("prompt_version") == "v2"


def test_audit_chain_and_secrets(svc):
    assert svc.audit.verify()["ok"]
    snap = json.dumps(svc.snapshot())
    assert "demo-twilio-token" not in snap and "demo-vapi-secret" not in snap


def test_api_smoke():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from voicedesk.api import make_app

    c = TestClient(make_app(Service()))
    assert c.post("/api/campaigns/draft", headers={"X-User": "rosa"}).status_code == 403
    assert c.post("/api/campaigns/draft", headers={"X-User": "helen"}).status_code == 200
    assert c.post("/api/campaigns/recall/approve", headers={"X-User": "helen"}).status_code == 200
    assert c.post("/api/campaigns/recall/start", headers={"X-User": "ivy"}).status_code == 403
    smp = PV.samples()
    assert c.post("/api/providers/vapi/events", content=smp["vapi"], headers={"x-vapi-secret": "nope"}).status_code == 401
    assert c.post("/api/providers/vapi/events", content=smp["vapi"], headers={"x-vapi-secret": "demo-vapi-secret"}).json()[0]["kind"] == "speech"
    assert c.get("/api/health", headers={"X-User": "ivy"}).json()["audit"]["ok"]
