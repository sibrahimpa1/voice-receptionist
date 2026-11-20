from voicedesk import guard
from voicedesk.agent import Call, ReplayModel
from voicedesk.clinic import load


def test_precheck_rules():
    assert guard.precheck("my jaw is swollen")["rule"] == "emergency"
    assert guard.precheck("I'd like to speak to someone")["rule"] == "asked_for_person"
    assert guard.precheck("this is ridiculous")["rule"] == "upset_caller"
    m = guard.precheck("should I take ibuprofen?")
    assert m["rule"] == "medical_advice" and not m["handoff"]
    assert guard.precheck("I'd like a cleaning on Monday") is None


def test_yes_detection():
    assert guard.is_yes("Yes, that's fine") and guard.is_yes("yep") and guard.is_yes("sounds good")
    assert not guard.is_yes("hmm, is that with the hygienist?") and not guard.is_yes("that's not right")


def test_grounding():
    src = load().kb("prices")
    assert guard.grounded("A cleaning is $145 without insurance.", src) == []
    assert guard.grounded("Whitening is $89.", src) == ["'$89' is not in the knowledge base"]
    assert guard.grounded("anything", "") == ["cites a knowledge-base section that doesn't exist"]


def script(*turns):
    return ReplayModel({"turns": [{"caller": c, "model": m} for c, m in turns]})


def test_cannot_book_without_offer_contact_and_yes():
    c = load()
    call = Call(c, script(
        ("book me at 9", {"say": "", "tool": "book", "args": {}, "fields": {}}),
    ))
    call.turn("book me at 9")
    assert call.booking is None and any(e.get("rule") == "booking_without_confirmation" for e in call.events)


def test_choose_must_be_an_offered_slot():
    c = load()
    call = Call(c, script(
        ("cleaning please", {"say": "", "tool": "find_slots", "args": {"service": "cleaning"}, "fields": {}}),
        ("9am monday", {"say": "", "tool": "choose", "args": {"start": "2026-11-23T09:00"}, "fields": {}}),
    ))
    call.turn("cleaning please")
    call.turn("9am monday")
    assert call.state["chosen"] is None and any(e.get("rule") == "slot_not_offered" for e in call.events)


def test_emergency_ends_the_call_with_handoff_before_the_model_runs():
    class Boom:
        def next(self, *a):
            raise AssertionError("model must not run")
    call = Call(load(), Boom())
    call.turn("there's a lot of bleeding after my extraction")
    assert call.done and call.handoff["priority"] == "urgent"
