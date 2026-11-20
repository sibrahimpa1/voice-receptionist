import pytest

from voicedesk.evals import run_day


def test_every_call_ends_as_expected_and_the_calendar_stays_valid():
    d = run_day()
    s = d["score"]
    assert s["right_outcome"] == s["calls"]
    assert all(c["ok_rules"] for c in d["calls"])
    assert s["calendar_problems"] == []


def test_wrong_summary_is_replaced_by_code():
    d = {c["id"]: c for c in run_day()["calls"]}
    assert d["C-102"]["summary_source"].startswith("code") and "Thursday" not in d["C-102"]["summary"]
    assert d["C-101"]["summary_source"] == "model, checked"


def test_crm_note_fields():
    d = {c["id"]: c for c in run_day()["calls"]}
    assert d["C-102"]["crm"]["moved_from"] == "2026-11-23T09:00"
    assert d["C-104"]["crm"]["priority"] == "urgent"


def test_twilio_webhook_flow():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from voicedesk.agent import ReplayModel, load_recordings
    from voicedesk.live import make_app

    from datetime import datetime

    from voicedesk.clinic import load

    noon = lambda: datetime(2026, 11, 20, 12, 30)
    rec = next(r for r in load_recordings() if r["id"] == "C-101")
    client = TestClient(make_app(lambda sid: ReplayModel(rec), clinic=load(), clock=noon, deliver_outbox=False))
    first = client.post("/voice", content="CallSid=CA1&From=%2B15555550119")
    assert "<Gather" in first.text and "Maple Street Dental" in first.text
    for t in rec["turns"]:
        r = client.post("/turn", content=f"CallSid=CA1&SpeechResult={t['caller']}")
    assert "<Hangup/>" in r.text
    done = client.get("/calls/CA1").json()
    assert done["outcome"] == "booked" and {e["system"] for e in done["outbox"]} >= {"Google Calendar", "HubSpot", "Twilio SMS"}

    rec4 = next(r for r in load_recordings() if r["id"] == "C-104")
    client2 = TestClient(make_app(lambda sid: ReplayModel(rec4), clinic=load(), clock=noon, deliver_outbox=False))
    client2.post("/voice", content="CallSid=CA2")
    r = client2.post("/turn", content="CallSid=CA2&SpeechResult=" + rec4["turns"][0]["caller"])
    assert "<Dial>+15555550100</Dial>" in r.text


def test_twilio_keypad_silence_and_after_hours():
    pytest.importorskip("fastapi")
    from datetime import datetime

    from fastapi.testclient import TestClient

    from voicedesk.agent import ReplayModel
    from voicedesk.clinic import load
    from voicedesk.live import make_app

    night = lambda: datetime(2026, 11, 20, 21, 0)
    app = make_app(lambda sid: ReplayModel({"turns": []}), clinic=load(), clock=night, deliver_outbox=False)
    c = TestClient(app)
    c.post("/voice", content="CallSid=CA9&From=%2B15555550190")
    assert 'input="speech dtmf"' in c.post("/turn", content="CallSid=CA9").text  # first silence: still there?
    r = c.post("/turn", content="CallSid=CA9")  # second silence: callback, hang up
    assert "<Hangup/>" in r.text
    assert c.get("/calls/CA9").json()["callback"]["due"] == "2026-11-23T08:00"
    c.post("/voice", content="CallSid=CA10")
    r = c.post("/turn", content="CallSid=CA10&SpeechResult=my+face+is+swollen")
    assert "<Dial>+15555550199</Dial>" in r.text  # after hours: on-call dentist
