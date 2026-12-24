"""Call routing: what may go live, where callers end up, and the same answers from the browser's copy of the rules."""
import json
import shutil
import subprocess
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from voicedesk import flow as F
from voicedesk.agent import Call
from voicedesk.clinic import load
from voicedesk.platform.auth import Forbidden
from voicedesk.platform.store import Conflict
from voicedesk.service import Service, demo_run

WEB = Path(__file__).resolve().parent.parent / "voicedesk" / "web"
CL = {"Downtown": load("downtown").data, "Eastside": load("eastside").data}
LOCS = list(CL)
OPEN, NIGHT = datetime(2026, 11, 19, 10, 0), datetime(2026, 11, 19, 22, 0)


def steps(fl, rid, *s):
    F.route(fl, rid)["steps"] = [dict(zip(("to", "ring"), x)) if isinstance(x, tuple) else {"to": x} for x in s]
    return fl


def codes(fl):
    return {(p["code"], p["route"]) for p in F.problems(fl, LOCS) if p["level"] == "error"}


def billing(fl):
    fl["routes"].append({"id": "billing", "name": "Billing", "phrases": ["my bill", "an invoice"], "steps": [{"to": "coordinator", "ring": 20}, {"to": "callback"}]})
    return fl


class Never:
    def turn(self, *a):
        raise AssertionError("the model must not run")


def test_the_starting_flow_has_no_problems():
    assert F.problems(F.default(CL), LOCS) == []


@pytest.mark.parametrize("change,want", [
    (lambda f: steps(f, "upset_caller", ("front_desk", 20)), ("dead_end", "upset_caller")),
    (lambda f: steps(f, "upset_caller"), ("dead_end", "upset_caller")),
    (lambda f: steps(f, "silence", "callback", ("front_desk", 20)), ("unreachable", "silence")),
    (lambda f: steps(f, "upset_caller", ("front_desk", 20), ("front_desk", 20), "callback"), ("repeated", "upset_caller")),
    (lambda f: steps(f, "upset_caller", ("nobody", 20), "callback"), ("unknown_destination", "upset_caller")),
    (lambda f: steps(f, "upset_caller", ("front_desk", 5), "callback"), ("ring", "upset_caller")),
    (lambda f: f["routes"].pop(0) and f, ("missing_route", "emergency")),
    (lambda f: f["destinations"]["front_desk"]["numbers"].pop("Eastside") and f, ("number", "asked_for_person")),
    # an emergency can never be made slower or weaker
    (lambda f: steps(f, "emergency", "callback"), ("emergency_unstaffed", "emergency")),
    (lambda f: steps(f, "emergency", ("front_desk", 20), "callback"), ("emergency_unstaffed", "emergency")),
    (lambda f: steps(f, "emergency", ("front_desk", 20), "callback", ("oncall", 30)), ("emergency_unstaffed", "emergency")),
    (lambda f: steps(f, "emergency", ("front_desk", 30), ("bilingual", 30), ("oncall", 30), "callback"), ("emergency_wait", "emergency")),
    (lambda f: f["destinations"]["oncall"].update(hours="practice") or f, ("emergency_unstaffed", "emergency")),
])
def test_a_broken_flow_is_named(change, want):
    assert want in codes(change(F.default(CL)))


def test_an_emergency_reaches_a_person_every_hour_of_the_week():
    fl = F.default(CL)
    assert all(F.reach(fl, "emergency", c) == 168 for c in CL.values())
    assert F.reach(fl, "asked_for_person", CL["Downtown"]) < 60


def test_a_practice_phrase_routes_the_call_but_never_an_emergency():
    fl = billing(F.default(CL))
    c = load("downtown")
    c.now = OPEN
    call = Call(c, Never(), "C", flow=fl)
    call.turn("Hi, I have a question about my bill.")
    assert call.outcome == "handoff" and call.handoff["reason"] == "billing" and call.handoff["to"] == "+15555550112"
    fl["routes"][-1]["phrases"] = ["bleeding"]
    call = Call(c, Never(), "C2", flow=fl)
    call.turn("My mouth won't stop bleeding.")
    assert call.handoff["reason"] == "emergency" and call.handoff["priority"] == "urgent"
    assert ("warning", "emergency_first") in {(p["level"], p["code"]) for p in F.problems(fl, LOCS)}


def test_transfers_follow_the_route_and_stop_at_a_callback():
    fl = steps(F.default(CL), "asked_for_person", ("front_desk", 15), ("bilingual", 20), "callback")
    c = load("downtown")
    c.now = OPEN
    call = Call(c, Never(), "C", caller_id="+15555550190", flow=fl)
    call.turn("Can I talk to a real person?")
    assert (call.handoff["to"], call.handoff["ring"]) == ("+15555550100", 15)
    again = call.next_transfer()
    assert (again["to"], again["ring"]) == ("+15555550111", 20)
    assert call.next_transfer() is None and call.callback


def test_an_emergency_rings_the_dentist_even_if_a_flow_without_one_got_through():
    fl = steps(F.default(CL), "emergency", "callback")
    c = load("downtown")
    c.now = NIGHT
    call = Call(c, Never(), "C", flow=fl)
    call.turn("My face is swollen and I have a fever.")
    assert call.handoff["to"] == c.data["phone_oncall"]


def test_publishing_checks_role_problems_and_races():
    svc = Service(demo=True)
    fl = billing(svc.flow())
    with pytest.raises(Forbidden):
        svc.save_draft("rosa", fl)
    v = svc.save_draft("helen", fl)["version"]
    with pytest.raises(Conflict):
        svc.save_draft("helen", fl)                      # a second window that never loaded the draft
    broken = steps(deepcopy(fl), "emergency", "callback")
    v = svc.save_draft("helen", broken, v)["version"]
    with pytest.raises(ValueError, match="problem"):
        svc.publish_flow("helen", v)
    assert svc.flow_state("rosa")["live"]["version"] == 1
    v = svc.save_draft("helen", fl, v)["version"]
    with pytest.raises(Conflict):
        svc.publish_flow("helen", v - 1)
    r = svc.publish_flow("helen", v, "Billing to the coordinator")
    assert r["version"] == 2 and r["changes"] == ["Billing added: Treatment coordinator 20s > Callback"]
    assert F.route(svc.flow(), "billing")
    with pytest.raises(ValueError):
        svc.publish_flow("helen")                        # nothing left to publish
    r = svc.restore_flow("helen", 1)
    assert r["version"] == 3 and not F.route(svc.flow(), "billing") and svc.audit.verify()
    assert [x["version"] for x in svc.flow_state("rosa")["versions"]] == [3, 2, 1]


def test_restoring_a_version_checks_it_again():
    svc = Service(demo=True)
    v = svc.save_draft("helen", billing(svc.flow()))["version"]
    svc.publish_flow("helen", v)
    old = svc.s.get("flow_versions", "v1")
    svc.s.put("flow_versions", "v1", {k: x for k, x in old.items() if k[0] != "_"} | {"flow": steps(old["flow"], "emergency", "callback")})
    with pytest.raises(ValueError, match="can't go live"):
        svc.restore_flow("helen", 1)


@pytest.mark.parametrize("bad", [{}, {"destinations": {}, "routes": "x"}, {"destinations": {"a b": {}}, "routes": []},
                                 {"destinations": {"a": {"name": "A", "kind": "phone", "numbers": {}, "hours": {"days": ["mon"], "from": "9", "to": "10"}}}, "routes": []},
                                 {"destinations": {}, "routes": [{"id": "x", "name": "X", "phrases": ["a"] * 13, "steps": []}]}])
def test_a_malformed_flow_is_refused(bad):
    with pytest.raises(ValueError):
        F.clean(bad)


@pytest.fixture(scope="module")
def week():
    svc = demo_run()
    return [F.facts(c) for c in svc.s.list("calls", limit=100000)]


def test_replay_matches_what_really_happened(week):
    fl = F.default(CL)
    r = F.replay(fl, fl, week, CL)
    assert r["changed"] == [] and r["calls"] == len(week)
    for f in week:
        end = F.resolve(fl, f["reason"], f["location"], CL[f["location"]], datetime.strptime(f["at"], "%Y-%m-%dT%H:%M"))["end"] if f["reason"] else "agent"
        assert {"handoff": end not in ("callback", "agent"), "callback": end == "callback"}.get(f["outcome"], end == "agent"), f


def test_replay_shows_who_would_end_up_somewhere_else(week):
    fl = F.default(CL)
    out = F.replay(fl, steps(deepcopy(fl), "asked_for_person", ("front_desk", 20)), week, CL, ["front_desk"])
    asked = [f["id"] for f in week if f["reason"] == "asked_for_person"]
    assert out["dropped"] and {x["id"] for x in out["changed"] if x["to"]["end"] == "dropped"} <= set(asked)
    grab = deepcopy(fl)
    grab["routes"].append({"id": "all", "name": "Cleanings", "phrases": ["cleaning"], "steps": [{"to": "callback"}]})
    r = F.replay(fl, grab, week, CL)
    assert r["taken"]       # calls the agent finished by itself, that this route would take away from it
    urgent = {f["id"] for f in week if f["reason"] == "emergency"}
    assert urgent and not urgent & {x["id"] for x in r["changed"]}


def test_over_http():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from voicedesk.api import make_app as make_api
    svc = Service(demo=True)
    c = TestClient(make_api(svc))
    h, r = {"X-User": "helen"}, {"X-User": "rosa"}
    fl = c.get("/api/flow", headers=r).json()["live"]["flow"]
    assert c.put("/api/flow/draft", json={"flow": billing(fl)}, headers=r).status_code == 403
    v = c.put("/api/flow/draft", json={"flow": fl}, headers=h).json()["version"]
    assert c.put("/api/flow/draft", json={"flow": fl}, headers=h).status_code == 409
    assert c.post("/api/flow/draft/replay", json={"down": ["front_desk"]}, headers=h).json()["calls"] == 0
    assert c.post("/api/flow/publish", json={"note": ""}, headers=dict(h, **{"If-Match": str(v)})).json()["version"] == 2
    assert c.post("/api/flow/versions/9/restore", headers=h).status_code == 404
    assert c.delete("/api/flow/draft", headers=h).status_code == 404


def test_a_live_call_keeps_the_flow_it_started_with():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from voicedesk.live import make_app
    svc = Service(demo=True)
    c = TestClient(make_app(model_factory=lambda sid: Never(), clock=lambda: OPEN, service=svc, demo=True))
    c.post("/voice", data={"CallSid": "CA1", "From": "+15555550190"})
    svc.publish_flow("helen", svc.save_draft("helen", billing(steps(svc.flow(), "asked_for_person", ("bilingual", 20), "callback")))["version"])
    c.post("/voice", data={"CallSid": "CA2", "From": "+15555550191"})
    old = c.post("/turn", data={"CallSid": "CA1", "SpeechResult": "A real person please", "Confidence": "0.9"}).text
    new = c.post("/turn", data={"CallSid": "CA2", "SpeechResult": "A real person please", "Confidence": "0.9"}).text
    assert svc.call("rosa", "CA1")["outcome"] == "handoff"  # stored, although a phone line has no speech timings
    assert "+15555550100</Dial>" in old and "+15555550111</Dial>" in new and 'timeout="20"' in new


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_browser_gives_the_same_answers(week):
    base = F.default(CL)
    flows = [base, billing(deepcopy(base)), steps(deepcopy(base), "emergency", "callback"), steps(deepcopy(base), "upset_caller"),
             steps(deepcopy(base), "asked_for_person", ("coordinator", 5), ("front_desk", 20), ("front_desk", 20)),
             steps(deepcopy(base), "silence", "callback", ("nobody", 20)), steps(deepcopy(base), "emergency", ("front_desk", 30), ("bilingual", 30), ("oncall", 30), "callback")]
    dup = billing(deepcopy(base))
    dup["routes"].append({"id": "two", "name": "Two", "phrases": ["My bill!", "x", "cleaning"], "steps": [{"to": "callback"}]})
    dup["destinations"]["front_desk"]["numbers"]["Eastside"] = "123"
    flows.append(dup)
    times = [(datetime(2026, 11, 23) + timedelta(minutes=97 * i)).strftime("%Y-%m-%dT%H:%M") for i in range(110)]
    job = {"flows": flows, "calls": week, "clinics": CL, "times": times, "down": ["front_desk"]}
    js = ("const F=require(process.argv[1]);const j=JSON.parse(require('fs').readFileSync(0));const L=Object.keys(j.clinics);"
          "console.log(JSON.stringify(j.flows.map(f=>({p:F.problems(f,L),r:F.replay(j.flows[0],f,j.calls,j.clinics,j.down),"
          "h:L.map(l=>f.routes.map(r=>F.reach(f,r.id,j.clinics[l]))),e:L.map(l=>j.times.map(t=>f.routes.map(r=>F.resolve(f,r.id,l,j.clinics[l],t,j.down))))}))))")
    got = json.loads(subprocess.run(["node", "-e", js, str(WEB / "flow.js")], input=json.dumps(job), capture_output=True, text=True, check=True).stdout)
    at = lambda t: datetime.strptime(t, "%Y-%m-%dT%H:%M")  # noqa: E731
    for f, g in zip(flows, got):
        assert g["p"] == F.problems(f, LOCS)
        assert g["r"] == F.replay(base, f, week, CL, ["front_desk"])
        assert g["h"] == [[F.reach(f, r["id"], CL[l]) for r in f["routes"]] for l in LOCS]
        assert g["e"] == json.loads(json.dumps([[[F.resolve(f, r["id"], l, CL[l], at(t), ["front_desk"]) for r in f["routes"]] for t in times] for l in LOCS]))
