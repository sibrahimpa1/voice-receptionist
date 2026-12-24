"""A cancelled time goes to the right person on the waiting list, once."""
import json
import random
import shutil
import subprocess
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from voicedesk import openings as OPN
from voicedesk import providers as PV
from voicedesk.clinic import Clinic, StoredClinic, _t, load
from voicedesk.platform.auth import Forbidden
from voicedesk.platform.store import Store
from voicedesk.service import Service

WEB = Path(__file__).resolve().parent.parent / "voicedesk" / "web"
MONDAY = 1795438800.0   # 2026-11-23 08:00 in New York
WAIT = json.loads((WEB.parent.parent / "data" / "waitlist.json").read_text())["entries"]


@pytest.fixture()
def desk():
    t = [MONDAY]
    svc = Service(Store(clock=lambda: t[0]), demo=True)

    def later(minutes):
        t[0] += minutes * 60
        svc.jobs.run_due()
    c = svc._cal("Downtown")
    # Wednesday, hygienist: three visits back to back, the middle one will be cancelled
    for at in ("2026-11-25T10:00", "2026-11-25T11:00", "2026-11-25T12:00"):
        c.book("cleaning", "hygienist_kim", at, "Test Patient", "+15555550300")
    mid = next(b for b in c.bookings if b["start"] == "2026-11-25T11:00")
    return svc, mid, later


def opened(desk):
    svc, mid, later = desk
    return svc, svc.cancel_visit("rosa", "Downtown", mid["id"])["opening"], later


def texts(svc, to):
    return [c.get("text", "") for c in svc.adapters["sms"].calls if c.get("to") == to]


def test_the_gap_is_what_is_really_free(desk):
    svc, mid, _ = desk
    c = svc._cal("Downtown")
    assert OPN.gap(c, "hygienist_kim", "2026-11-25T11:00") is None
    c.cancel(mid["id"])
    assert OPN.gap(c, "hygienist_kim", "2026-11-25T11:00") == {"from": "2026-11-25T11:00", "to": "2026-11-25T11:50", "minutes": 50}
    assert OPN.gap(c, "hygienist_kim", "2026-11-26T11:00") is None          # Thanksgiving
    assert OPN.gap(c, "dr_osei", "2026-11-25T11:00") is None                # not in on Wednesdays


def test_everyone_is_ranked_or_told_why_not(desk):
    svc, oid, _ = opened(desk)
    o = next(x for x in svc.openings("rosa") if x["id"] == oid)
    assert [f["id"] for f in o["fits"]] == ["WL-02", "WL-03"]
    assert all(f["score"] == sum(p for _, p in f["parts"]) for f in o["fits"])
    why = {x["id"]: x["why"] for x in o["out"]}
    assert why["WL-06"] == "Only 12:00 to 19:00" and "does not do this visit" in why["WL-01"]
    assert len(o["fits"]) + len(o["out"]) == len(svc.waitlist("Downtown"))


def test_a_yes_books_the_time_and_closes_the_offer(desk):
    svc, oid, _ = opened(desk)
    o = svc.start_offers("rosa", oid)
    f = o["offers"][0]
    svc.jobs.run_due()
    assert o["state"] == "offering" and f["entry"] == "WL-02" and "Reply YES within 15 minutes" in texts(svc, f["phone"])[0]
    assert "cleaning" not in texts(svc, f["phone"])[0].lower()                # nothing clinical in a text
    assert svc.text_reply(f["phone"], " yes, please!", "SM1").startswith("You're booked")
    o = svc._opening(oid)
    b = next(b for b in svc._cal("Downtown").bookings if b["id"] == o["booking"])
    assert o["state"] == "filled" and b["patient"] == "George Amsel" and b["start"] == f["start"]
    assert "WL-02" not in [w["id"] for w in svc.waitlist("Downtown") if w["state"] == "waiting"]
    assert svc.text_reply(f["phone"], "yes", "SM1") is None                   # the same text delivered twice
    assert sum(b["phone"] == f["phone"] for b in svc._cal("Downtown").bookings) == 1


def test_no_reply_and_no_go_to_the_next_person(desk):
    svc, oid, later = opened(desk)
    svc.start_offers("rosa", oid)
    later(14)
    assert svc._opening(oid)["offers"][-1]["entry"] == "WL-02"
    later(2)
    o = svc._opening(oid)
    assert [(f["entry"], f["state"]) for f in o["offers"]] == [("WL-02", "no answer"), ("WL-03", "sent")]
    svc.text_reply(o["offers"][1]["phone"], "No", "SM2")
    assert svc._opening(oid)["state"] == "unfilled"


def test_a_late_yes_never_takes_a_time_from_someone_else(desk):
    svc, oid, later = opened(desk)
    svc.start_offers("rosa", oid)
    later(16)
    first, second = svc._opening(oid)["offers"]
    assert "just taken" in svc.text_reply(first["phone"], "YES", "SM1")       # it is on hold for the second person
    assert svc.text_reply(second["phone"], "YES", "SM2").startswith("You're booked")
    assert "just taken" in svc.text_reply(first["phone"], "YES", "SM3")
    assert sum(b["start"] == "2026-11-25T11:00" and not b.get("cancelled") for b in svc._cal("Downtown").bookings) == 1


def test_a_late_yes_counts_while_the_time_is_still_free(desk):
    svc, oid, later = opened(desk)
    svc.start_offers("rosa", oid)
    later(16)
    later(16)
    assert svc._opening(oid)["state"] == "unfilled"
    assert svc.text_reply(svc._opening(oid)["offers"][0]["phone"], "Yes", "SM1").startswith("You're booked")


def test_the_phone_agent_can_not_sell_a_time_on_offer(desk):
    svc, oid, later = opened(desk)
    svc.start_offers("rosa", oid)
    c = svc._cal("Downtown")
    at = _t("2026-11-25T11:00")
    assert c.slot_problem("cleaning", "hygienist_kim", at)
    with pytest.raises(ValueError):
        c.book("cleaning", "hygienist_kim", "2026-11-25T11:00", "Caller", "+15555550400")
    svc.withdraw("rosa", oid)
    assert not svc._cal("Downtown").slot_problem("cleaning", "hygienist_kim", at)
    svc.jobs.run_due()
    assert "no longer available" in texts(svc, "+15555550212")[-1]


def test_undo_puts_the_visit_back_and_takes_the_offer_back(desk):
    svc, oid, _ = opened(desk)
    mid = desk[1]
    f = svc.start_offers("rosa", oid)["offers"][0]
    svc.undo_cancel("rosa", "Downtown", mid["id"])
    assert not next(b for b in svc._cal("Downtown").bookings if b["id"] == mid["id"]).get("cancelled")
    assert "just taken" in svc.text_reply(f["phone"], "YES", "SM1") or "help you" in svc.text_reply(f["phone"], "YES", "SM9")
    with pytest.raises(ValueError):
        svc.undo_cancel("rosa", "Downtown", mid["id"])


def test_a_filled_time_can_not_be_undone(desk):
    svc, oid, _ = opened(desk)
    f = svc.start_offers("rosa", oid)["offers"][0]
    svc.text_reply(f["phone"], "YES", "SM1")
    with pytest.raises(ValueError, match="someone else"):
        svc.undo_cancel("rosa", "Downtown", desk[1]["id"])


def test_moving_someone_earlier_opens_their_old_time(desk):
    svc, oid, _ = opened(desk)
    later_visit = svc._cal("Downtown").book("cleaning", "hygienist_kim", "2026-12-03T09:00", "George Amsel", "+15555550212")
    w = svc.s.get("waitlist", "WL-02")
    svc.s.put("waitlist", "WL-02", {k: v for k, v in w.items() if k[0] != "_"} | {"visit": later_visit["id"]}, status="waiting")
    svc.start_offers("rosa", oid)
    n = next(f["n"] for f in svc._opening(oid)["offers"] if f["entry"] in ("WL-02", "WL-03"))
    while svc._opening(oid)["offers"][-1]["entry"] != "WL-02":
        svc.answer_offer(oid, n, False, who="rosa")
        n += 1
    r = svc.answer_offer(oid, n, True, who="rosa")
    new = next(o for o in svc.openings("rosa") if o["id"] == r["next_opening"])
    assert new["start"] == "2026-12-03T09:00" and new["state"] == "open"


def test_offers_wait_for_the_morning():
    t = [MONDAY + 13 * 3600]          # 21:00
    svc = Service(Store(clock=lambda: t[0]), demo=True)
    c = svc._cal("Downtown")
    b = c.book("cleaning", "hygienist_kim", "2026-11-25T11:00", "Test Patient", "+15555550300")
    oid = svc.cancel_visit("rosa", "Downtown", b["id"])["opening"]
    o = svc.start_offers("rosa", oid)
    assert o["offers"] == [] and o["waits_until"] == "2026-11-24T08:00"
    t[0] += 11 * 3600
    svc.jobs.run_due()
    assert svc._opening(oid)["state"] == "offering"


def test_stop_leaves_the_list_and_other_words_do_nothing(desk):
    svc, oid, _ = opened(desk)
    f = svc.start_offers("rosa", oid)["offers"][0]
    assert "reply YES" in svc.text_reply(f["phone"], "cancel all appointments", "SM1")
    assert svc._opening(oid)["state"] == "offering"
    assert svc.text_reply(f["phone"], "STOP", "SM2") is None
    assert svc._opening(oid)["offers"][0]["state"] == "declined" and svc.s.get("waitlist", "WL-02")["state"] == "left"
    assert "call us" in svc.text_reply("+15555559999", "yes", "SM3")


def test_a_cancelled_call_opens_the_time(desk):
    svc, mid, _ = desk
    b = svc._cal("Downtown").cancel(mid["id"])
    svc.record_call({"id": "CA9", "at": "2026-11-23T08:00", "outcome": "cancelled", "booking": b, "events": []}, "Downtown", "live")
    assert [(o["provider"], o["start"]) for o in svc.openings("rosa")] == [("hygienist_kim", "2026-11-25T11:00")]


def test_a_reminder_is_not_dialled_for_a_cancelled_visit():
    t = [MONDAY]
    svc = Service(Store(clock=lambda: t[0]), demo=True)
    svc.draft_campaigns("helen")
    svc.approve("helen", "reminders")
    svc.start("rosa", "reminders")
    svc.cancel_visit("rosa", "Downtown", svc.appt["R-1"])
    t[0] += 2 * 3600
    svc.jobs.run_due()
    assert svc.s.get("contacts", "R-1")["outcome"] == "not called: the visit was cancelled"
    assert not [c for c in svc.adapters["twilio"].calls if c.get("to") == "+15555550131"]


def test_the_calendar_survives_a_restart_and_is_shared(tmp_path):
    db = str(tmp_path / "v.db")
    a = Service(Store(db, clock=lambda: MONDAY), demo=True)
    b = Service(Store(db, clock=lambda: MONDAY), demo=True)
    a._cal("Eastside").book("cleaning", "hygienist_shah", "2026-11-24T10:00", "One", "+15555550301")
    with pytest.raises(ValueError):
        b._cal("Eastside").book("cleaning", "hygienist_shah", "2026-11-24T10:00", "Two", "+15555550302")
    assert any(x["patient"] == "One" for x in Service(Store(db, clock=lambda: MONDAY), demo=True)._cal("Eastside").bookings)


def test_roles_and_input():
    svc = Service(Store(clock=lambda: MONDAY), demo=True)
    b = next(b for b in svc._cal("Downtown").bookings)
    with pytest.raises(Forbidden):
        svc.cancel_visit("omar", "Downtown", b["id"])
    good = {"location": "Eastside", "name": "Ada Lind", "phone": "555-555-0321", "service": "cleaning"}
    assert svc.add_waiting("rosa", good)["phone"] == "+15555550321"
    for bad in ({"phone": "12"}, {"service": "surgery"}, {"days": ["funday"]}, {"notice_hours": -1}, {"name": ""}, {"providers": ["nobody"]}, {"from": "18:00", "to": "09:00"}):
        with pytest.raises(ValueError):
            svc.add_waiting("rosa", dict(good, **bad))


def test_over_http(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from voicedesk.api import make_app
    monkeypatch.delenv("PUBLIC_URL", raising=False)
    svc = Service(Store(clock=lambda: MONDAY), demo=True)
    vid = svc._cal("Downtown").book("cleaning", "hygienist_kim", "2026-11-25T11:00", "Test Patient", "+15555550300")["id"]
    c, h = TestClient(make_app(svc)), {"X-User": "rosa"}
    day = c.get("/api/schedule/Downtown/2026-11-25", headers=h).json()
    assert vid in [v["id"] for v in day["visits"]] and "dob" not in day["visits"][0]
    assert c.get("/api/schedule/Nowhere/2026-11-25", headers=h).status_code == 404
    assert c.get("/api/schedule/Downtown/tomorrow", headers=h).status_code == 422
    assert c.post(f"/api/schedule/Downtown/visits/{vid}/cancel", headers={"X-User": "omar"}).status_code == 403
    oid = c.post(f"/api/schedule/Downtown/visits/{vid}/cancel", headers=h).json()["opening"]
    f = c.post(f"/api/openings/{oid}/offer", headers=h).json()["offers"][0]
    form = {"From": f["phone"], "Body": "YES", "MessageSid": "SM1"}
    url = "http://testserver/api/providers/twilio/sms"
    assert c.post("/api/providers/twilio/sms", data=form).status_code == 401
    r = c.post("/api/providers/twilio/sms", data=form, headers={"X-Twilio-Signature": PV.twilio_signature(svc._secret("twilio"), url, form)})
    assert r.status_code == 200 and "booked" in r.text
    assert c.get("/api/openings", headers=h).json()[0]["state"] == "filled"
    assert c.get("/api/waitlist/Downtown").status_code == 401
    assert c.post("/api/waitlist", json={"entry": {"location": "Downtown"}}, headers=h).status_code == 422


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_browser_gives_the_same_ranking():
    from voicedesk.sim import desk_visits
    rng, cases, want = random.Random(4), [], []
    for loc in ("downtown", "eastside"):
        c = load(loc)
        desk_visits(c, datetime(2026, 11, 23), 12)
        c.now = datetime(2026, 11, 23, 9, 50)
        for _ in range(60):
            b = rng.choice([b for b in c.bookings if b["start"] >= "2026-11-23T12:00"])
            k = Clinic(deepcopy(c.data))
            k.bookings, k.now = [dict(x) for x in c.bookings if x["id"] != b["id"] and (x["start"] != b["start"] or rng.random() < 0.5)], c.now
            wl = deepcopy(WAIT)
            for w in wl:
                w["notice_hours"] = rng.choice([1, 4, 24, 60])
                w["soon"] = rng.random() < 0.3
                if rng.random() < 0.3:
                    w["visit"] = rng.choice(k.bookings)["id"]
            g = OPN.gap(k, b["provider"], b["start"])
            asked = [rng.choice(wl)["id"]]
            data = {x: k.data[x] for x in ("holidays", "hours", "providers", "services", "buffer_minutes", "min_lead_hours")}
            cases.append({"clinic": {"data": data, "bookings": k.bookings, "now": c.now.strftime("%Y-%m-%dT%H:%M")}, "p": b["provider"], "s": b["start"], "w": wl, "a": asked})
            want.append([g, OPN.rank(k, b["provider"], g, wl, asked) if g else None])
    js = ("const O=require(process.argv[1]);const j=JSON.parse(require('fs').readFileSync(0));"
          "console.log(JSON.stringify(j.map(c=>{const g=O.gap(c.clinic,c.p,c.s);return [g,g?O.rank(c.clinic,c.p,g,c.w,c.a):null]})))")
    got = json.loads(subprocess.run(["node", "-e", js, str(WEB / "openings.js")], input=json.dumps(cases), capture_output=True, text=True, check=True).stdout)
    assert any(w[1] and w[1]["fits"] for w in want)
    assert got == json.loads(json.dumps(want))


def test_the_stored_calendar_is_a_calendar():
    s = StoredClinic(load("downtown").data, Store())
    s.now = datetime(2026, 11, 23, 8, 0)
    before = s.find_slots("cleaning")
    b = s.book("cleaning", before[0]["provider"], before[0]["start"], "A", "+15555550303")
    assert s.find_slots("cleaning")[0]["start"] != before[0]["start"]
    s.reschedule(b["id"], before[-1]["provider"], before[-1]["start"])
    s.cancel(b["id"])
    assert s.reinstate(b["id"])["start"] == before[-1]["start"]
    assert _t(before[0]["start"]) > s.now + timedelta(hours=1)
