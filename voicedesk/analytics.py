"""Numbers a practice manager reads: volume, what the agent handled, after-hours calls, booked value,
call length, and how fast the agent answers at each stage of the voice pipeline."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime

HANDLED = ("booked", "rescheduled", "cancelled", "answered")


def _pct(xs: list, q: float):
    if not xs:
        return 0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def week(calls: list, clinics: dict) -> dict:
    days = sorted({c["at"][:10] for c in calls})
    by_day = []
    for d in days:
        cs = [c for c in calls if c["at"][:10] == d]
        oc = Counter(c["outcome"] for c in cs)
        by_day.append({"date": d, "label": datetime.strptime(d, "%Y-%m-%d").strftime("%a %d"), "calls": len(cs),
                       "outcomes": dict(oc), "handled": sum(oc[o] for o in HANDLED)})
    heat = defaultdict(int)
    for c in calls:
        heat[f"{c['at'][:10]} {int(c['at'][11:13])}"] += 1
    price = {loc: {k: v.get("price", 0) for k, v in d["services"].items()} for loc, d in clinics.items()}
    loc_key = {d["location"]: k for k, d in clinics.items()}
    booked = [c for c in calls if c["outcome"] == "booked" and c.get("booking")]
    value = sum(price[loc_key[c["location"]]][c["booking"]["service"]] for c in booked)
    after = [c for c in calls if c.get("after_hours")]
    turns = [e["latency"] for c in calls for e in c["events"] if e.get("latency")]
    total = lambda l: (l["stt"] or 0) + l["llm"] + l["tools"] + (l["tts"] or 0)
    model_turns = [total(l) for l in turns if l["llm"]]
    rule_turns = [total(l) for l in turns if not l["llm"]]
    hist = Counter(min(int(total(l) // 250), 11) for l in turns if l["llm"])
    hist_rule = Counter(min(int(total(l) // 250), 11) for l in turns if not l["llm"])
    rules = Counter(e["rule"] for c in calls for e in c["events"] if e["who"] == "rule")
    kinds = Counter(c.get("kind", "") for c in calls)
    by_loc = {}
    for loc in sorted({c["location"] for c in calls}):
        cs = [c for c in calls if c["location"] == loc]
        by_loc[loc] = {"calls": len(cs), "handled": sum(c["outcome"] in HANDLED for c in cs),
                       "booked": sum(c["outcome"] == "booked" for c in cs)}
    services = Counter(c["booking"]["service"] for c in booked)
    return {
        "calls": len(calls), "handled": sum(c["outcome"] in HANDLED for c in calls),
        "outcomes": dict(Counter(c["outcome"] for c in calls)), "by_day": by_day, "heat": dict(heat), "days": days,
        "after_hours": {"calls": len(after), "handled": sum(c["outcome"] in HANDLED for c in after),
                        "booked": sum(c["outcome"] == "booked" for c in after)},
        "booked": len(booked), "value": value, "value_by_service": {s: services[s] * price["downtown"][s] for s in services},
        "booked_by_service": dict(services),
        "avg_seconds": round(sum(c.get("seconds", 0) for c in calls) / max(len(calls), 1)),
        "kinds": dict(kinds), "rules": dict(rules), "by_location": by_loc,
        "handoff_reasons": dict(Counter(c["handoff"]["reason"] for c in calls if c.get("handoff"))),
        "latency": {
            "stages": {s: {"p50": _pct([l[s] for l in turns if l[s]], .5), "p95": _pct([l[s] for l in turns if l[s]], .95)}
                       for s in ("stt", "llm", "tools", "tts")},
            "model_p50": _pct(model_turns, .5), "model_p95": _pct(model_turns, .95),
            "rule_p50": _pct(rule_turns, .5), "rule_p95": _pct(rule_turns, .95),
            "hist": [hist.get(i, 0) for i in range(12)], "hist_rule": [hist_rule.get(i, 0) for i in range(12)], "turns": len(turns)},
        "voice": {"barge_in": rules.get("barge_in", 0), "silence": sum(1 for c in calls for e in c["events"] if e.get("silence")),
                  "keypad": rules.get("low_confidence", 0), "spanish": rules.get("spanish_caller", 0)},
    }
