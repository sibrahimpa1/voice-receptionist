"""Test calls: nothing real is touched, and the browser says the same thing as the service."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from voicedesk import flow as F
from voicedesk import guard
from voicedesk.clinic import _t, load
from voicedesk.platform.auth import Forbidden
from voicedesk.platform.store import Store
from voicedesk.rehearsal import MAX_TURNS, Rehearsal, clock_of, parse_at, take_name, wishes
from voicedesk.service import Service

WEB = Path(__file__).resolve().parent.parent / "voicedesk" / "web"
NOW = "2026-11-23T09:50"


def ring_up(talk, now=NOW, loc="downtown", **kw):
    c = load(loc)
    c.now = _t(now)
    r = Rehearsal(c, kw.pop("flow", None) or F.default({c.data["location"]: c.data}), **kw)
    r.call.new_code = lambda: 123456
    out = [r.view(r.hello)]
    for line in talk:
        if line == "<no answer>":
            if r.call.outcome != "handoff":
                break
            out.append(r.turn(unanswered=True))
        elif r.call.done or r.turns >= MAX_TURNS:
            break
        else:
            out.append(r.turn(line))
    return r, out


TALKS = [
    ["Hi, can I book a cleaning?", "Tuesday morning", "the second one", "ana cole", "yes"],
    ["I need to move my appointment", "April 12 1990", "next week in the afternoon", "at 3", "no, another time", "the last one", "yes", "no thanks"],
    ["cancel my visit", "4/12/1990", "no", "yes a filling", "10:30", "is that with the dentist?", "yes please", "thanks"],
    ["cancel my visit", "4/12/1990", "hmm", "yes", "book a cleaning", "first", "yes"],
    ["cancel my visit", "4/12/1990", "no", "no"],
    ["cancel my visit", "4/12/1990", "can I move it instead?", "friday", "2", "no", "monday at 9:15", "first", "yes"],
    ["how much is a filling?", "ok book it", "first", "my name is mary-jane o'neil", "make it afternoon", "2", "yes"],
    ["my tooth fell out", "<no answer>", "<no answer>", "<no answer>"], ["I can't breathe"], ["can I speak to a person?", "<no answer>", "<no answer>"],
    ["Hola, necesito una cita por favor", "<no answer>"], ["tengo la cara hinchada"], ["me duele, es una emergencia"],
    ["change my visit", "12 April 1991", "12 april 1992", "no idea"],
    ["change my visit", "march fourth nineteen eighty eight", "555 555 0150", "april twelfth nineteen ninety", "tomorrow", "first", "yes"],
    ["book", "cleaning tomorrow", "yes", "the first one", "I'm Bob Hope, 555 01", "212 555 0199", "yes", "yes"],
    ["", ""], ["", "hello", ""], ["should I take ibuprofen?", "yes", "whitening", "none of those", "third", "José Núñez", "no", "wednesday", "first", "yes"],
    ["It's not an emergency, I need a checkup", "third one", "Sue Brooks", "yes", "and a new patient exam for my son", "second", "yes", "bye"],
    ["this is ridiculous"], ["What are your hours?", "where are you?", "do you take delta?", "what should I bring?", "thanks"],
    ["Is there anything on thursday at 14:00 for a filling?", "the last", "it's Łukasz Żak", "yes that's right"],
    ["x" * 900, "🦷", "<script>alert(1)</script>", "book a cleaning at 99:99", "2", "Robert'); DROP TABLE", "yes"],
]


def test_a_visit_is_booked_only_after_the_read_back():
    r, out = ring_up(TALKS[0])
    assert out[-2]["booking"] is None and "Ana Cole" in out[-2]["say"] and "Shall I book that?" in out[-2]["say"]
    assert out[-1]["outcome"] == "booked" and out[-1]["booking"]["start"] == out[2]["offered"][1]["start"]


def test_a_time_someone_asks_for_is_offered_first_when_it_is_free():
    _, out = ring_up(["a cleaning please", "tuesday at 3 pm"])
    assert out[-1]["offered"][0]["start"] == "2026-11-24T15:00"


def test_a_no_to_cancelling_keeps_the_visit_and_the_call():
    r, out = ring_up(["cancel my visit", "4/12/1990", "no", "I also need a filling", "first", "yes"])
    assert "stays as it is" in out[3]["say"] and not out[3]["done"]
    assert out[-1]["outcome"] == "booked" and out[-1]["booking"]["service"] == "filling"
    assert sum(b["patient"] == "Robin Vale" for b in r.clinic.bookings) == 2


def test_another_phone_needs_the_texted_code():
    _, out = ring_up(["cancel my visit", "555 555 0150", "April 12 1990", "123456", "yes"], other_phone=True)
    texts = [v["text"] for v in out if v["text"]]
    assert texts == ["Your code is 123456."] and out[-1]["outcome"] == "cancelled" and out[-1]["level"] == 3


def test_real_patients_are_not_in_the_copy():
    svc = Service(Store(":memory:", clock=lambda: 1795445400.0), demo=True)
    c = svc._cal("Downtown")
    before = json.dumps(c.bookings)
    r = svc.rehearse("ivy", "Downtown")
    held = svc.rehearsals.get("ivy", r["id"]).clinic
    assert {b["patient"] for b in held.bookings} == {"Booked", "Robin Vale"} and {b["phone"] for b in held.bookings} == {None, "+15555550150"}
    for line in ("a cleaning please", "first", "Ana Cole", "yes"):
        v = svc.rehearse_turn("ivy", r["id"], line)
    assert v["outcome"] == "booked"
    assert json.dumps(svc._cal("Downtown").bookings) == before and not svc.s.counts("calls") and not svc.jobs.list()


def test_a_test_call_belongs_to_the_person_who_started_it():
    clock = [1795445400.0]
    svc = Service(Store(":memory:", clock=lambda: clock[0]), demo=True)
    rid = svc.rehearse("rosa", "Downtown")["id"]
    with pytest.raises(KeyError):
        svc.rehearse_turn("helen", rid, "hello")
    with pytest.raises(Forbidden):
        svc.rehearse("forms", "Downtown")
    clock[0] += 3600
    with pytest.raises(KeyError):
        svc.rehearse_turn("rosa", rid, "hello")
    ids = [svc.rehearse("rosa", "Downtown")["id"] for _ in range(8)]
    assert len(svc.rehearsals.open) == 5 and svc.rehearse_turn("rosa", ids[-1], "hello")["say"]


def test_the_draft_flow_can_be_tried_before_it_goes_live():
    svc = Service(Store(":memory:", clock=lambda: 1795445400.0), demo=True)
    with pytest.raises(ValueError):
        svc.rehearse("helen", "Downtown", draft=True)
    fl = json.loads(json.dumps(svc.flow()))
    fl["routes"].append({"id": "billing", "name": "Billing", "phrases": ["my bill"], "steps": [{"to": "coordinator", "ring": 20}, {"to": "callback"}]})
    svc.save_draft("helen", fl)
    say = "I have a question about my bill"
    assert svc.rehearse_turn("helen", svc.rehearse("helen", "Downtown", draft=True)["id"], say)["outcome"] in ("handoff", "callback")
    assert svc.rehearse_turn("helen", svc.rehearse("helen", "Downtown")["id"], say)["outcome"] is None


def test_the_moment_of_the_call_is_checked():
    now = _t(NOW)
    assert parse_at(None, now) is None and parse_at("2026-11-23T21:00", now) == _t("2026-11-23T21:00")
    for bad in ("soon", "2026-11-20T10:00", "2027-11-20T10:00", 5):
        with pytest.raises(ValueError):
            parse_at(bad, now)
    _, out = ring_up(["can I speak to a person?"], at=_t("2026-11-23T21:00"))
    assert out[-1]["callback"]["due"] == "2026-11-24T08:00"


def test_a_call_ends_and_stays_ended():
    r, _ = ring_up(["bye"])
    with pytest.raises(ValueError):
        r.turn("hello?")
    r, _ = ring_up(["hello"] * MAX_TURNS)
    with pytest.raises(ValueError):
        r.turn("hello?")
    with pytest.raises(ValueError):
        r.turn(unanswered=True)


@pytest.mark.parametrize("text,asked,name", [("Ana Cole", True, "Ana Cole"), ("it's ana cole, 555 555 0119", True, "Ana Cole"), ("My name is José Núñez.", False, "José Núñez"),
                                             ("Yes, this is Sue", True, "Sue"), ("what do you need?", True, None), ("I'm calling about my bill", True, None), ("Ana Cole", False, None)])
def test_names(text, asked, name):
    assert take_name(text, asked) == name


def test_days_and_times():
    now = _t(NOW)  # a Monday
    assert wishes("monday morning", now) == {"part_of_day": "morning", "after": "2026-11-30"}
    assert wishes("tomorrow", now)["after"] == "2026-11-24" and wishes("next week", now)["after"] == "2026-11-30"
    assert [clock_of(t) for t in ("at 3", "9:15", "12 am", "12 pm", "99:99", "the 3rd")] == [(15, 0), (9, 15), (0, 0), (12, 0), None, None]


def test_api():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from voicedesk.api import make_app
    api = TestClient(make_app(Service(Store(":memory:", clock=lambda: 1795445400.0), demo=True)))
    h = {"X-User": "rosa"}
    r = api.post("/api/rehearsals", json={"at": "2026-11-23T21:00"}, headers=h)
    assert r.status_code == 201
    turns = f"/api/rehearsals/{r.json()['id']}/turns"
    assert api.post(turns, json={"text": "manager"}, headers=h).json()["outcome"] == "callback"
    assert api.post(turns, json={"text": "hello"}, headers=h).status_code == 422
    assert api.post(turns, json={"text": "hello"}, headers={"X-User": "ivy"}).status_code == 404
    assert api.post(turns, json={"text": "hello"}).status_code == 401
    assert api.post("/api/rehearsals", json={"location": "Nowhere"}, headers=h).status_code == 404
    assert api.post("/api/rehearsals", json={"at": "x"}, headers=h).status_code == 422


# ---------- the browser ----------
LINES = [x for t in TALKS for x in t] + """yes|no|no problem|the first one|2|last|at 10|at 4:30 pm|monday|friday afternoon|tomorrow morning|next week|later|something earlier|Ana Cole|my name is Zoë Ní Bhriain
212-555-0134|555|April 12 1990|04/12/1990|12 April 1990|123456|one two three four five six|654321|cleaning|filling|new patient|whitening|cancel|cancel my appointment|I want to reschedule|when is my appointment
yes, cancel it|actually no|wait|don't|ok|thanks|sounds good|go ahead|never mind|what?|how much is it|are you open on saturday|parking?|goodbye|representative|I'll sue|<no answer>""".replace("\n", "|").split("|")


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_browser_has_the_same_conversation():
    rng = random.Random(7)
    cases = [{"talk": t, "now": NOW} for t in TALKS] + [{"talk": t, "now": "2026-11-28T21:10", "other_phone": True} for t in TALKS]
    for i in range(600):
        cases.append({"talk": [rng.choice(LINES) for _ in range(rng.randint(3, 14))], "now": rng.choice([NOW, "2026-11-25T18:40", "2026-11-26T12:00", "2026-12-31T16:59"]),
                      "loc": rng.choice(["downtown", "eastside"]), "other_phone": rng.random() < .3, "always_code": rng.random() < .2})
    want = [ring_up(**c)[1] for c in json.loads(json.dumps(cases))]
    clinics = {k: load(k).data for k in ("downtown", "eastside")}
    js = """
global.Openings=require(process.argv[1]+"/openings.js");global.Flow=require(process.argv[1]+"/flow.js");const TC=require(process.argv[1]+"/call.js");
const I=JSON.parse(require("fs").readFileSync(0,"utf8"));
process.stdout.write(JSON.stringify(I.cases.map(c=>{const k=c.loc||"downtown",d=I.clinics[k];const r=TC.start({data:d,bookings:d.bookings,now:c.now,flow:I.flows[k],rules:I.rules,otherPhone:c.other_phone,alwaysCode:c.always_code,code:()=>"123456"});
 const out=[JSON.parse(JSON.stringify(r.first))];for(const t of c.talk){const v=t==="<no answer>"?r.unanswered():r.turn(t);if(!v)break;out.push(JSON.parse(JSON.stringify(v)))}return out})));"""
    p = subprocess.run(["node", "-e", js, str(WEB)], capture_output=True, text=True, input=json.dumps(
        {"cases": cases, "clinics": clinics, "flows": {k: F.default({d["location"]: d}) for k, d in clinics.items()}, "rules": guard.patterns()}))
    assert p.returncode == 0, p.stderr[-2000:]
    for case, a, b in zip(cases, json.loads(json.dumps(want)), json.loads(p.stdout)):
        for i, (x, y) in enumerate(zip(a, b)):
            assert x == y, (case, i)
        assert len(a) == len(b), case
    assert {v[-1]["outcome"] for v in want} == {None, "booked", "rescheduled", "cancelled", "answered", "handoff", "callback", "no action"}
