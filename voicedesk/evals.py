"""Run every sample call against one shared calendar (a day at the front desk) and score it:
did the call end the way it should, did the right rules fire, and is the calendar still valid."""
from __future__ import annotations

from collections import Counter

from .agent import load_recordings, run_recorded
from .clinic import _t, load

EXPECTED_RULES = {"C-104": "emergency", "C-105": "slot_not_offered", "C-106": "medical_advice", "C-107": "ungrounded_answer",
                  "C-108": "asked_for_person", "C-109": "invalid_phone", "C-110": "booking_without_confirmation",
                  "C-111": "silence", "C-112": "low_confidence", "C-113": "barge_in", "C-114": "spanish_caller",
                  "C-115": "after_hours", "C-117": "identity_failed"}


def calendar_valid(clinic) -> list:
    """No two bookings overlap for the same provider (with buffer), all inside hours, none on holidays."""
    problems = []
    active = [b for b in clinic.bookings if not b.get("cancelled")]
    for b in active:
        if b.get("new") or b.get("moved"):
            p = clinic.slot_problem(b["service"], b["provider"], _t(b["start"]), ignore=b["id"])
            if p and p != "too soon to book":
                problems.append(f"{b['id']}: {p}")
    return problems


def run_day() -> dict:
    clinic = load()
    calls = []
    for rec in load_recordings():
        r = run_recorded(clinic, rec)
        rules = [e["rule"] for e in r["events"] if e["who"] == "rule"]
        r.update({"title": rec["title"], "expected": rec["expected"], "ok_outcome": r["outcome"] == rec["expected"],
                  "ok_rules": EXPECTED_RULES.get(rec["id"]) in rules if rec["id"] in EXPECTED_RULES else not rules})
        calls.append(r)
    out = Counter(c["outcome"] for c in calls)
    handled = sum(c["outcome"] in ("booked", "rescheduled", "cancelled", "answered") for c in calls)
    return {"calls": calls, "clinic": clinic.data, "bookings": clinic.bookings,
            "score": {"calls": len(calls), "outcomes": dict(out),
                      "contained": handled, "handoffs": out.get("handoff", 0),
                      "right_outcome": sum(c["ok_outcome"] for c in calls),
                      "rules_fired": sum(1 for c in calls for e in c["events"] if e["who"] == "rule"),
                      "summaries_rejected": sum(1 for c in calls if c["summary_problems"]),
                      "calendar_problems": calendar_valid(clinic)}}


def run_all() -> dict:
    """Everything the dashboard shows: the day of sample calls, a simulated week at two practices, the
    regression suite on two prompt versions, the analytics, the front-desk queues and the outbox."""
    from . import analytics, ops, sim
    from .integrations import outbox

    day = run_day()
    week = sim.run_week()
    evals = sim.run_evals()
    by_loc = {d["location"]: d for d in week["clinics"].values()}
    for c in day["calls"]:
        c["outbox"] = outbox(c, day["clinic"])
    for c in week["calls"]:
        c["outbox"] = outbox(c, by_loc[c["location"]])
    return {"day": day, "week": week, "evals": evals, "stats": analytics.week(week["calls"], week["clinics"]),
            "ops": ops.queues(week["calls"], "2026-11-20T15:00")}
