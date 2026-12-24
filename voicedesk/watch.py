"""What the front desk should do next, decided in code.

- Callback priority: every promised callback gets a priority from why the caller couldn't be served
  (an emergency after hours outranks a silent line), and the queue is ordered by priority, then by how
  late the promise is. A promise that is past due by more than the grace period is escalated once.
- Quality drift: each day's calls are measured (hand-off rate, noisy-line rate, booking rate, slowest
  answers) and compared with the days before it. A day is flagged only when it is worse than the
  baseline by more than the noise in that baseline and by a minimum real-world amount, and the alert
  names the calls behind it, so a manager can listen instead of guessing.
"""
from __future__ import annotations

import statistics
from datetime import datetime, timedelta

PRIORITY = {"emergency": "urgent", "upset_caller": "high", "asked_for_person": "high", "spanish_caller": "normal",
            "silence": "normal", "noisy_line": "normal", "agent_unavailable": "high", "identity_failed": "high"}
RANK = {"urgent": 0, "high": 1, "normal": 2}
GRACE_MINUTES = 30

# metric: (label, worse when "up" or "down", minimum change that matters)
METRICS = {
    "handoff_rate": ("calls handed to a person", "up", 0.10),
    "noisy_rate": ("calls with a noisy line", "up", 0.05),
    "booking_rate": ("booking calls that ended booked", "down", 0.12),
    "p90_answer_ms": ("slowest answers (90th percentile, ms)", "up", 400),
}
SETTINGS = {"min_days": 3, "spread": 2.0, "min_calls": 10}


def priority(reason: str | None) -> str:
    return PRIORITY.get(reason or "", "normal")


def _t(s):
    return datetime.strptime(s[:16], "%Y-%m-%dT%H:%M")


def ordered(callbacks: list, now: datetime) -> list:
    """Open callbacks, most important first; each row says how late it is."""
    out = []
    for c in callbacks:
        if c.get("state") == "done":
            continue
        late = round((now - _t(c["due"])).total_seconds() / 60)
        out.append(dict(c, late_minutes=late, overdue=late > GRACE_MINUTES))
    return sorted(out, key=lambda c: (RANK[c["priority"]], -c["late_minutes"], c["id"]))


def overdue(callbacks: list, now: datetime, grace: int = GRACE_MINUTES) -> list:
    """Open callbacks past their promised time by more than the grace period that were not escalated yet."""
    return [c for c in callbacks if c.get("state") != "done" and not c.get("escalated")
            and now - _t(c["due"]) > timedelta(minutes=grace)]


# ---------- quality drift ----------
def _answer_ms(call):
    return [sum(v or 0 for k, v in e["latency"].items() if k in ("stt", "llm", "tools", "tts")) for e in call.get("events", [])
            if e.get("who") == "agent" and e.get("latency")]


def _noisy(call):
    return any(e.get("who") == "caller" and e.get("confidence") is not None and e["confidence"] < 0.6 for e in call.get("events", []))


def day_metrics(calls: list) -> dict:
    n = len(calls)
    wanted = [c for c in calls if c.get("kind") in ("book", "booking") or c.get("booking")]
    ms = sorted(x for c in calls for x in _answer_ms(c))
    p90 = ms[min(len(ms) - 1, int(round(0.9 * (len(ms) - 1))))] if ms else 0
    return {"calls": n,
            "handoff_rate": round(sum(1 for c in calls if c.get("handoff")) / n, 3) if n else 0,
            "noisy_rate": round(sum(1 for c in calls if _noisy(c)) / n, 3) if n else 0,
            "booking_rate": round(sum(1 for c in wanted if c.get("booking")) / len(wanted), 3) if wanted else None,
            "p90_answer_ms": round(p90)}


def evidence(metric: str, calls: list) -> list:
    if metric == "handoff_rate":
        return [c["id"] for c in calls if c.get("handoff")]
    if metric == "noisy_rate":
        return [c["id"] for c in calls if _noisy(c)]
    if metric == "booking_rate":
        return [c["id"] for c in calls if c.get("kind") in ("book", "booking") and not c.get("booking")]
    slow = sorted(((max(_answer_ms(c) or [0]), c["id"]) for c in calls), reverse=True)
    return [cid for _, cid in slow[:5]]


def drift(by_day: dict, settings: dict | None = None) -> list:
    """by_day: {"2026-11-16": [calls], ...}. One row per day and metric, flagged when worse than the baseline of the days before."""
    st = {**SETTINGS, **(settings or {})}
    days = sorted(by_day)
    metrics = {d: day_metrics(by_day[d]) for d in days}
    rows = []
    for i, d in enumerate(days):
        prev = [metrics[x] for x in days[:i]]
        for m, (label, worse, floor) in METRICS.items():
            v = metrics[d][m]
            base = [p[m] for p in prev if p[m] is not None]
            row = {"day": d, "metric": m, "label": label, "value": v, "baseline": None, "flagged": False, "why": "", "calls": []}
            if metrics[d]["calls"] < st["min_calls"]:
                row["why"] = f"only {metrics[d]['calls']} calls: too few to judge"
                rows.append(row)
                continue
            base = [p[m] for p in prev if p[m] is not None and p["calls"] >= st["min_calls"]]
            if v is None or len(base) < st["min_days"]:
                row["why"] = "not enough earlier days to compare" if v is not None else "no booking calls"
                rows.append(row)
                continue
            mean = statistics.mean(base)
            sd = statistics.pstdev(base)
            delta = (v - mean) if worse == "up" else (mean - v)
            need = max(st["spread"] * sd, floor)
            row["baseline"] = round(mean, 3)
            if delta > need:
                row["flagged"] = True
                row["why"] = f"{_fmt(m, v)} against a usual {_fmt(m, mean)}"
                row["calls"] = evidence(m, by_day[d])
            else:
                row["why"] = "within the usual range"
            rows.append(row)
    return rows


def _fmt(m, v):
    return f"{round(v)} ms" if m == "p90_answer_ms" else f"{round(v * 100)}%"
