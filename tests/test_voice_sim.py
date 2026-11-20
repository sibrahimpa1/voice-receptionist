from datetime import datetime

from voicedesk.agent import Call, ReplayModel
from voicedesk.clinic import load
from voicedesk.integrations import outbox
from voicedesk.sim import run_evals, run_week


def _call(at="2026-11-20T10:00", turns=(), caller_id="+15555550190"):
    c = load()
    c.now = datetime.strptime(at, "%Y-%m-%dT%H:%M")
    return Call(c, ReplayModel({"turns": [{"caller": t, "model": m} for t, m in turns]}), "T", caller_id=caller_id)


def test_silence_twice_queues_a_callback():
    call = _call()
    call.turn("", {"silence": True})
    assert not call.done
    call.turn("", {"silence": True})
    assert call.outcome == "callback" and call.callback["phone"] == "+15555550190"


def test_noisy_line_falls_back_to_keypad():
    call = _call()
    call.turn("hi ... open", {"confidence": 0.3})
    call.turn("what ... open", {"confidence": 0.2})
    assert call.state["keypad"] and any(e.get("rule") == "low_confidence" for e in call.events)
    call.turn("", {"digits": "2"})
    assert call.outcome == "answered" and "Monday" in call.events[-1]["text"]


def test_barge_in_only_counts_heard_options():
    find = {"say": "", "tool": "find_slots", "args": {"service": "cleaning"}, "fields": {}}
    pick3 = {"say": "", "tool": "choose", "args": {"option": 3}, "fields": {}}
    call = _call("2026-11-20T12:00", [("cleaning", find), ("the last one", pick3)])
    call.turn("cleaning")
    call.turn("the last one", {"barge_in": True, "heard": 1})
    rules = [e["rule"] for e in call.events if e["who"] == "rule"]
    assert rules[:2] == ["barge_in", "slot_not_offered"] and call.state["chosen"] is None


def test_spanish_and_after_hours_routing():
    call = _call()
    call.turn("Hola, quisiera una cita, por favor")
    assert call.handoff["to"] == call.clinic.data["phone_handoff_es"] and call.lang == "es"
    night = _call("2026-11-20T22:00")
    night.turn("my face is swollen")
    assert night.handoff["to"] == night.clinic.data["phone_oncall"] and night.handoff["after_hours"]
    night2 = _call("2026-11-20T22:00")
    night2.turn("can I talk to a real person")
    assert night2.outcome == "callback" and night2.callback["due"] == "2026-11-23T08:00"


def test_simulated_week_ends_as_expected():
    w = run_week()
    assert len(w["calls"]) > 100 and all(c["ok_outcome"] for c in w["calls"])
    assert {c["location"] for c in w["calls"]} == {"Downtown", "Eastside"}


def test_every_model_mistake_is_caught_and_v2_makes_fewer():
    ev = run_evals()
    for v in ("v1", "v2"):
        s = ev[v]["score"]
        assert s["right_outcome"] == s["scenarios"] and s["caught"] == s["model_mistakes"]
    assert ev["v2"]["score"]["model_mistakes"] < ev["v1"]["score"]["model_mistakes"]


def test_outbox_shapes():
    w = run_week()
    loc = {d["location"]: d for d in w["clinics"].values()}
    down = next(c for c in w["calls"] if c["outcome"] == "booked" and c["location"] == "Downtown")
    east = next(c for c in w["calls"] if c["outcome"] == "booked" and c["location"] == "Eastside")
    g = outbox(down, loc["Downtown"])
    ev = next(e for e in g if e["system"] == "Google Calendar")["body"]
    assert ev["start"]["timeZone"] == "America/New_York" and ev["end"]["dateTime"] > ev["start"]["dateTime"]
    cal = next(e for e in outbox(east, loc["Eastside"]) if e["system"] == "Cal.com")["body"]
    assert cal["start"].endswith("Z") and cal["eventTypeId"] in loc["Eastside"]["calcom_event_types"].values()
    assert all(e["status"] == "dry run" for e in g)
