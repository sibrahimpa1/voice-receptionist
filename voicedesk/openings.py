"""A visit was cancelled: who on the waiting list should get the time, and why.

`gap` finds how much of the provider's day is really free around the cancelled visit. `rank` checks every person waiting
against it: the provider does that service, it fits, it suits the days and hours they gave, and it leaves them the notice
they asked for. Those who fit are ordered by points a person can check:

  40  the dentist asked for them to be seen soon
  30  how much of the gap the visit uses (a 30-minute visit in a 60-minute gap gets half)
  20  one point a day for waiting, up to 20
  10  they have no visit yet (moving someone else only opens another gap)

web/openings.js is the same ranking for the browser; tests/test_openings.py runs both on the same cases.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .clinic import DAYS, _t

GRID = 10  # minutes between start times tried inside a gap
FMT = "%Y-%m-%dT%H:%M"


def gap(clinic, provider: str, start: str) -> dict | None:
    """The free stretch around `start` in this provider's day, already less the buffer to the visits on each side."""
    at, d = _t(start), clinic.data
    day = DAYS[at.weekday()]
    if at.strftime("%Y-%m-%d") in d["holidays"] or day not in d["hours"] or day not in d["providers"][provider]["days"]:
        return None
    lo, hi = (datetime.combine(at.date(), datetime.strptime(x, "%H:%M").time()) for x in d["hours"][day])
    buf = timedelta(minutes=d["buffer_minutes"])
    for b in clinic.bookings:
        if b["provider"] != provider or b.get("cancelled") or b["start"][:10] != start[:10]:
            continue
        bs = _t(b["start"])
        be = bs + timedelta(minutes=d["services"][b["service"]]["minutes"])
        if bs <= at < be:
            return None
        if be <= at:
            lo = max(lo, be + buf)
        else:
            hi = min(hi, bs - buf)
    return {"from": lo.strftime(FMT), "to": hi.strftime(FMT), "minutes": int((hi - lo).total_seconds() // 60)}


def fit(clinic, entry: dict, provider: str, g: dict) -> tuple:
    """(start, None) for the best start inside the gap, or (None, why not)."""
    d = clinic.data
    svc = d["services"].get(entry["service"])
    if not svc or provider not in svc["providers"]:
        return None, f"{d['providers'][provider]['name']} does not do this visit"
    if entry.get("providers") and provider not in entry["providers"]:
        return None, "Asked for " + " or ".join(d["providers"][p]["name"] for p in entry["providers"] if p in d["providers"])
    lo, hi, dur = _t(g["from"]), _t(g["to"]), timedelta(minutes=svc["minutes"])
    if lo + dur > hi:
        return None, f"Needs {svc['minutes']} minutes, {g['minutes']} are free"
    if DAYS[lo.weekday()] not in entry["days"]:
        return None, f"Can't do {lo.strftime('%A')}s"
    a = datetime.combine(lo.date(), datetime.strptime(entry["from"], "%H:%M").time())
    z = datetime.combine(lo.date(), datetime.strptime(entry["to"], "%H:%M").time())
    soonest = clinic.now + timedelta(hours=max(entry["notice_hours"], d["min_lead_hours"]))
    t, late, best = lo, False, None
    while t + dur <= hi:
        if a <= t and t + dur <= z:
            if t < soonest:
                late = True
            else:
                left = min((t - lo).total_seconds(), (hi - t - dur).total_seconds())  # against an edge is best: one free piece, not two
                if best is None or left < best[0]:
                    best = (left, t)
        t += timedelta(minutes=GRID)
    if best:
        return best[1].strftime(FMT), None
    return None, f"Needs {entry['notice_hours']} hours' notice" if late else f"Only {entry['from']} to {entry['to']}"


def rank(clinic, provider: str, g: dict, waitlist: list, asked=()) -> dict:
    """asked: ids already offered this opening. Returns {"fits": [...best first], "out": [...with the reason]}."""
    fits, out = [], []
    for w in waitlist:
        base = {"id": w["id"], "name": w["name"], "service": w["service"]}
        if w["id"] in asked:
            continue
        if w.get("state", "waiting") != "waiting":
            continue
        if w.get("visit") and any(b["id"] == w["visit"] and not b.get("cancelled") and b["start"] <= g["from"] for b in clinic.bookings):
            out.append(dict(base, why="Already has an earlier visit"))
            continue
        start, why = fit(clinic, w, provider, g)
        if why:
            out.append(dict(base, why=why))
            continue
        mins = clinic.data["services"][w["service"]]["minutes"]
        days = max(0, (clinic.now.date() - datetime.strptime(w["since"], "%Y-%m-%d").date()).days)
        parts = [["Dentist asked to see them soon", 40]] if w.get("soon") else []
        parts.append([f"Uses {mins} of {g['minutes']} minutes", (60 * mins + g["minutes"]) // (2 * g["minutes"])])
        parts.append([f"Waiting {days} day{'' if days == 1 else 's'}", min(20, days)])
        if not w.get("visit"):
            parts.append(["No visit booked yet", 10])
        fits.append(dict(base, start=start, score=sum(p for _, p in parts), parts=parts, visit=w.get("visit")))
    fits.sort(key=lambda x: (-x["score"], x["id"]))
    return {"fits": fits, "out": out}
