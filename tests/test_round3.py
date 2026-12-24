"""Things a caller or the front desk would have run into, one test each."""
from datetime import datetime, timedelta

import pytest

from voicedesk import evals, guard
from voicedesk.agent import Call
from voicedesk.clinic import _t, load
from voicedesk.integrations import outbox
from voicedesk.platform.store import Store
from voicedesk.service import Service, demo_run
from voicedesk.summary import after_call


class Script:
    """A model that proposes exactly these actions, one per turn it is asked for."""
    simulated_latency = True

    def __init__(self, *acts):
        self.acts = list(acts)

    def next(self, state, caller, n):
        return self.acts.pop(0)


def act(tool=None, say="", fields=None, **args):
    return {"say": say, "tool": tool, "args": args, "fields": fields or {}}


def call(*acts, at="2026-11-20T10:00", caller_id="+15555550119", clinic=None):
    c = clinic or load()
    c.now = _t(at)
    return Call(c, Script(*acts), "T-1", caller_id=caller_id)


# ---------- words ----------
@pytest.mark.parametrize("words", ["My name is Sue Miller.", "This is Sue.", "It's Sue Brooks, 555 555 0119."])
def test_a_caller_named_sue_is_not_an_upset_caller(words):
    assert guard.precheck(words) is None


@pytest.mark.parametrize("words", ["I'm going to sue you.", "I will sue this practice", "I'll sue"])
def test_a_threat_to_sue_still_reaches_a_person(words):
    assert guard.precheck(words)["rule"] == "upset_caller"


@pytest.mark.parametrize("words", ["It's not an emergency, I just need a cleaning.", "This isn't an emergency", "No emergency, I just want to book",
                                   "Do I need to bring an emergency contact?", "No es una emergencia, necesito una cita"])
def test_not_an_emergency_does_not_wake_the_on_call_dentist(words):
    assert guard.emergency(words) is None


@pytest.mark.parametrize("words", ["It's an emergency", "It's not an emergency but my face is swollen", "This is not a joke, it's an emergency",
                                   "I don't know if it's an emergency", "Not sure if this is an emergency, my tooth hurts", "Is it not an emergency when you can't breathe?",
                                   "It's not an emergency, wait, it is an emergency", "Es una emergencia"])
def test_a_possible_emergency_still_is_one(words):
    assert guard.emergency(words)


@pytest.mark.parametrize("words", ["Representative.", "Can I speak to a representative?", "Get me the receptionist", "I want to talk to a live agent",
                                   "Can I speak with someone?", "Let me talk with a person"])
def test_usual_ways_to_ask_for_a_person_are_understood(words):
    assert guard.precheck(words)["rule"] == "asked_for_person"


# ---------- one call ----------
def test_two_pauses_far_apart_do_not_hang_up_on_the_caller():
    c = call(act(say="Sure."), act(say="Yes."))
    c.turn("", {"silence": True})
    c.turn("Sorry, I'm here. I had a question.")
    c.turn("Do you see children?")
    c.turn("", {"silence": True})
    assert not c.done and c.callback is None
    c.turn("", {"silence": True})
    assert c.done


def test_two_unclear_turns_far_apart_do_not_switch_to_the_keypad():
    c = call(act(say="Sure."))
    c.turn("mumble", {"confidence": .3})
    c.turn("I had a question about parking", {"confidence": .9})
    c.turn("mumble", {"confidence": .3})
    assert not c.state["keypad"]


def booked_call(*more, **kw):
    c = call(act("find_slots", service="cleaning"), act("choose", option=1, fields={"name": "Ana Cole", "phone": "555 555 0119"}), act("book"), *more, **kw)
    c.turn("A cleaning please")
    c.turn("The first one. Ana Cole, 555 555 0119")
    c.turn("Yes, that's right")
    assert c.outcome == "booked"
    return c


def test_a_second_yes_after_booking_does_not_say_the_time_was_taken():
    c = booked_call(act("book"))
    said = c.turn("Yes, perfect")
    assert "taken" not in said and "all set" in said
    assert sum(b["patient"] == "Ana Cole" for b in c.clinic.bookings) == 1


def test_a_changed_name_is_read_back_before_it_is_booked():
    c = call(act("find_slots", service="cleaning"), act("choose", option=1, fields={"name": "Ana Cole", "phone": "555 555 0119"}),
             act("book", fields={"name": "Anna Kohl"}), act("book"))
    c.turn("A cleaning please")
    c.turn("The first one. Ana Cole")
    said = c.turn("Yes, it's Anna Kohl")
    assert c.booking is None and "Anna Kohl" in said and "Shall I book that?" in said
    c.turn("Yes")
    assert c.booking["patient"] == "Anna Kohl"


def test_a_bad_number_given_with_the_yes_is_asked_again_not_booked():
    c = call(act("find_slots", service="cleaning"), act("choose", option=1, fields={"name": "Ana Cole"}), act("book", fields={"phone": "555 01"}))
    c.turn("A cleaning please")
    c.turn("The first one. Ana Cole")
    said = c.turn("Yes, call me on 555 01")
    assert c.booking is None and "valid number" in said


def test_a_time_picked_for_one_visit_is_not_booked_for_another():
    c = call(act("find_slots", service="cleaning"), act("choose", option=1, fields={"name": "Ana Cole"}), act("book", fields={"service": "new_patient"}))
    c.turn("A cleaning please")
    c.turn("The first one. Ana Cole")
    said = c.turn("Yes, but make it a new patient exam")
    assert c.booking is None and "option 1" in said


def test_two_bookings_in_one_call_both_reach_the_calendar_and_the_patient():
    c = booked_call(act("find_slots", service="filling"), act("choose", option=1), act("book"))
    c.turn("And a filling too")
    c.turn("The first one")
    c.turn("Yes please")
    r = after_call(c, None)
    out = outbox(r, c.clinic.data)
    assert len({e["body"]["id"] for e in out if e["action"] == "insert event"}) == 2
    assert sum(e["system"] == "Twilio SMS" for e in out) == 2


def test_cancelling_and_booking_again_in_one_call_keeps_both_changes():
    clinic = load()
    clinic.now = _t("2026-11-20T10:00")
    old = clinic.book("cleaning", "hygienist_kim", "2026-12-01T10:00", "Ana Cole", "+15555550119")
    old["dob"] = "1990-05-06"
    c = call(act("lookup_booking", intent="cancel"), act("cancel"), act("find_slots", service="cleaning"), act("choose", option=1), act("book"), clinic=clinic)
    c.turn("I need to cancel my visit")
    c.turn("May 6th 1990")
    c.turn("Yes, cancel it")
    c.turn("Actually can you find me another cleaning")
    said = c.turn("The first one")
    assert "for Ana Cole at" in said and "Shall I book that?" in said
    c.turn("Yes")
    r = after_call(c, None)
    acts = [e["action"] for e in outbox(r, clinic.data)]
    assert "delete event" in acts and "insert event" in acts
    svc = Service(Store(":memory:", clock=lambda: 1795186800.0), demo=True)  # 2026-11-20 10:00 Eastern
    svc.record_call(r, "Downtown")
    assert [o["start"] for o in svc.openings("rosa") if o["provider"] == "hygienist_kim" and o["visit"] == old["id"]] == ["2026-12-01T10:00"]


def test_a_booking_survives_whatever_happens_next_in_the_call():
    c = booked_call()
    c.turn("Can I speak to someone about a bill?")
    assert c.outcome == "handoff"
    acts = [e["action"] for e in outbox(after_call(c, None), c.clinic.data)]
    assert "insert event" in acts and "send text" in acts


def test_asking_for_other_times_drops_the_time_read_back_before():
    c = call(act("find_slots", service="cleaning"), act("choose", option=1, fields={"name": "Ana Cole"}), act("find_slots", part_of_day="afternoon"), act("book"))
    c.turn("A cleaning please")
    c.turn("The first one. Ana Cole")
    c.turn("Could we do the afternoon?")
    c.turn("Yes, that's good")
    assert c.booking is None, "booked the earlier time the caller had moved on from"


def test_moving_a_visit_keeps_its_own_kind_of_visit():
    clinic = load()
    clinic.now = _t("2026-11-20T10:00")
    old = clinic.book("cleaning", "hygienist_kim", "2026-12-01T10:00", "Ana Cole", "+15555550119")
    old["dob"] = "1990-05-06"
    c = call(act("lookup_booking", intent="reschedule"), act("find_slots", service="filling", fields={"service": "filling"}), act("choose", option=1), clinic=clinic)
    c.turn("I need to move my visit")
    c.turn("May 6th 1990")
    c.turn("Next week, it might be a filling")
    assert "cleaning" in c.turn("The first one")


def test_a_no_to_cancelling_is_final_until_it_is_asked_again():
    clinic = load()
    clinic.now = _t("2026-11-20T10:00")
    old = clinic.book("cleaning", "hygienist_kim", "2026-12-01T10:00", "Ana Cole", "+15555550119")
    old["dob"] = "1990-05-06"
    c = call(act("lookup_booking", intent="cancel"), act(say="OK, it stays. Anything else?"), act("cancel"), clinic=clinic)
    c.turn("I need to cancel my visit")
    c.turn("May 6th 1990")
    c.turn("No, keep it")
    c.turn("Yes, what are your hours?")
    assert not old.get("cancelled")


def test_an_unknown_key_is_not_marked_as_understood():
    c = call()
    c.turn("", {"digits": "12"})
    assert [e["ok"] for e in c.events if e["who"] == "tool"] == [False]


# ---------- times ----------
@pytest.mark.parametrize("at,opens", [("2026-11-21T10:12", "2026-11-23T08:00"), ("2026-11-20T23:59", "2026-11-23T08:00"), ("2026-11-23T07:59", "2026-11-23T08:00")])
def test_a_callback_is_promised_for_the_opening_not_some_minutes_after(at, opens):
    c = load()
    assert c.next_open(_t(at)) == _t(opens)


def test_an_opening_that_waits_over_the_clock_change_is_still_offered():
    clock = [1793494800.0]  # Saturday 2026-10-31 21:00 Eastern; the clocks go back that night
    svc = Service(Store(":memory:", clock=lambda: clock[0]), demo=True)
    c = svc._cal("Downtown")
    b = c.book("cleaning", "hygienist_kim", "2026-11-04T10:00", "Ana Cole", "+15555550119")
    oid = svc.cancel_visit("rosa", "Downtown", b["id"])["opening"]
    svc.start_offers("rosa", oid)
    for _ in range(30):
        clock[0] += 3600
        svc.jobs.run_due()
    assert svc._opening(oid)["offers"], "nobody was ever asked"


def test_a_call_held_back_two_days_running_is_still_made():
    clock = [1795438800.0]  # Monday 08:00 Eastern
    svc = Service(Store(":memory:", clock=lambda: clock[0]), demo=True)
    svc.draft_campaigns("helen")
    svc.approve("helen", "recall")
    svc.start("rosa", "recall")
    waiting = [c["id"] for c in svc.s.list("contacts") if c["_status"] == "scheduled"]
    for hours in (15, 24, 11):  # the worker was down until late, twice; then Wednesday 10:00
        clock[0] += hours * 3600
        svc.jobs.run_due()
    assert waiting and all(svc.s.get("contacts", c)["attempts"] for c in waiting)


def test_a_visit_that_already_took_place_can_not_be_cancelled():
    clock = [1795186800.0]
    svc = Service(Store(":memory:", clock=lambda: clock[0]), demo=True)
    b = svc._cal("Downtown").book("cleaning", "hygienist_kim", "2026-11-23T15:00", "Ana Cole", "+15555550119")
    clock[0] += 5 * 86400
    with pytest.raises(ValueError):
        svc.cancel_visit("rosa", "Downtown", b["id"])


# ---------- the demo week ----------
@pytest.fixture(scope="module")
def monday():
    data = evals.run_all()
    seed = {d["location"]: d for d in data["week"]["clinics"].values()}
    calls = [(c, "sample") for c in data["day"]["calls"]] + [(c, "simulated") for c in data["week"]["calls"]]
    return data, demo_run(evals=data["evals"], calls=calls, seed=seed)


def test_visits_booked_in_last_weeks_calls_are_on_the_calendar(monday):
    data, svc = monday
    on = {(loc, b["patient"], b["start"]) for loc in svc.clinics for b in svc._cal(loc).bookings}
    late = [c for c in data["week"]["calls"] if c["outcome"] == "booked"]
    assert late and all((c["location"], c["booking"]["patient"], c["booking"]["start"]) in on for c in late)


def test_no_provider_has_two_visits_at_once(monday):
    _, svc = monday
    for loc in svc.clinics:
        c = svc._cal(loc)
        rows = sorted(((b["provider"], _t(b["start"]), b) for b in c.bookings if not b.get("cancelled")), key=lambda r: r[:2])
        for (p, s, b), (q, t, _) in zip(rows, rows[1:]):
            assert p != q or s + timedelta(minutes=c.data["services"][b["service"]]["minutes"]) <= t, b


def test_the_confirmation_text_promises_nothing_the_line_can_not_do():
    c = booked_call()
    text = next(e["body"]["Body"] for e in outbox(after_call(c, None), c.clinic.data) if e["system"] == "Twilio SMS")
    assert "Reply C" not in text
