"""Where a call goes when the agent can't finish it: a small call flow, edited by the practice, checked by code.

A flow has destinations (a phone with its own staffed hours, or a callback) and one route per reason. A route is an
ordered list of steps: ring this phone for so many seconds, then the next one. Reasons built into the agent
(emergency, asked for a person...) always have a route; a practice can add its own, caught by the caller's words.

`problems` says what is wrong with a flow before it can go live. Errors block publishing: a route that ends in
silence, a step nobody can reach, an emergency that could wait. The emergency rules here can't be switched off.
`replay` runs stored calls through two versions of a flow and says which callers would end up somewhere else.

web/flow.js is the same logic for the editor in the browser; tests/test_flow.py runs both on the same cases.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from . import guard
from .clinic import DAYS, normalize_phone

REASONS = {"emergency": "Emergency", "asked_for_person": "Asks for a person", "upset_caller": "Upset caller", "spanish_caller": "Speaks Spanish",
           "identity_failed": "Identity not confirmed", "agent_unavailable": "Agent can't answer", "silence": "Line goes silent"}
RING = (10, 60)
EMERGENCY_WAIT = 45     # seconds of ringing before a phone that is always staffed must be reached
MAX_STEPS, MAX_ROUTES, MAX_PHRASES = 5, 8, 12


def default(clinics: dict) -> dict:
    """The flow a practice starts with. clinics: {location: clinic data}."""
    num = lambda key: {loc: d[key] for loc, d in clinics.items()}  # noqa: E731
    desk = [{"to": "front_desk", "ring": 25}, {"to": "callback"}]
    return {
        "destinations": {
            "front_desk": {"name": "Front desk", "kind": "phone", "numbers": num("phone_handoff"), "hours": "practice"},
            "bilingual": {"name": "Bilingual line", "kind": "phone", "numbers": num("phone_handoff_es"), "hours": "practice"},
            "coordinator": {"name": "Treatment coordinator", "kind": "phone", "numbers": {loc: "+15555550112" for loc in clinics},
                            "hours": {"days": ["mon", "tue", "wed", "thu"], "from": "09:00", "to": "15:00"}},
            "oncall": {"name": "On-call dentist", "kind": "phone", "numbers": num("phone_oncall"), "hours": "always"},
            "callback": {"name": "Callback", "kind": "callback"},
        },
        "routes": [
            {"id": "emergency", "steps": [{"to": "front_desk", "ring": 20}, {"to": "oncall", "ring": 30}, {"to": "callback"}]},
            {"id": "spanish_caller", "steps": [{"to": "bilingual", "ring": 25}, {"to": "callback"}]},
            {"id": "asked_for_person", "steps": desk},
            {"id": "upset_caller", "steps": [dict(s) for s in desk]},
            {"id": "identity_failed", "steps": [dict(s) for s in desk]},
            {"id": "agent_unavailable", "steps": [dict(s) for s in desk]},
            {"id": "silence", "steps": [{"to": "callback"}]},
        ]}


def route(flow: dict, reason: str) -> dict | None:
    return next((r for r in flow["routes"] if r["id"] == reason), None)


def name(flow: dict, reason: str) -> str:
    return REASONS.get(reason) or (route(flow, reason) or {}).get("name") or reason


# ---------- the caller's words ----------
def words(text: str) -> str:
    return " " + " ".join(re.sub(r"[^a-z0-9áéíóúñü']+", " ", (text or "").lower().replace("\u2019", "'")).split()) + " "


def match(flow: dict, text: str) -> str | None:
    """The first of the practice's own routes whose phrase the caller said."""
    t = words(text)
    for r in flow["routes"]:
        for p in r.get("phrases") or []:
            if words(p).strip() and words(p) in t:
                return r["id"]
    return None


# ---------- who is there ----------
def staffed(dest: dict, clinic: dict, at: datetime) -> bool:
    """clinic: a practice's data (opening hours and holidays); at: that practice's local time."""
    if dest["kind"] != "phone":
        return True
    h = dest["hours"]
    if h == "always":
        return True
    if at.strftime("%Y-%m-%d") in clinic["holidays"]:
        return False
    day, now = DAYS[at.weekday()], at.strftime("%H:%M")
    if h == "practice":
        return day in clinic["hours"] and clinic["hours"][day][0] <= now < clinic["hours"][day][1]
    return day in h["days"] and h["from"] <= now < h["to"]


def resolve(flow: dict, reason: str, location: str, clinic: dict, at: datetime, down=()) -> dict:
    """What happens to this caller at this moment. down: destinations that ring but nobody picks up (a what-if)."""
    path, end = [], None
    for s in (route(flow, reason) or {"steps": []})["steps"]:
        d = flow["destinations"].get(s["to"])
        if d is None:
            continue
        if d["kind"] == "callback":
            path.append({"to": s["to"], "state": "callback"})
            end = end or "callback"  # the first phone that picks up wins
            break
        state = "closed" if not staffed(d, clinic, at) else "no_answer" if s["to"] in down else "rings"
        path.append({"to": s["to"], "state": state, "ring": s["ring"], "number": d["numbers"].get(location)})
        if state == "rings" and end is None:
            end = s["to"]
    return {"path": path, "end": end or "dropped"}


# ---------- checks ----------
def _hours_ok(h) -> bool:
    if h in ("practice", "always"):
        return True
    return (isinstance(h, dict) and isinstance(h.get("days"), list) and bool(h["days"]) and all(d in DAYS for d in h["days"])
            and all(isinstance(h.get(k), str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", h[k]) for k in ("from", "to")) and h["from"] < h["to"])


def clean(flow) -> dict:
    """A flow sent by a client, reduced to the fields we know. Raises ValueError when it isn't one."""
    def text(v, n, what):
        if not isinstance(v, str) or not v.strip() or len(v) > n:
            raise ValueError(f"{what} must be 1 to {n} characters")
        return v.strip()
    if not isinstance(flow, dict) or not isinstance(flow.get("destinations"), dict) or not isinstance(flow.get("routes"), list):
        raise ValueError("not a call flow")
    if len(flow["routes"]) > len(REASONS) + MAX_ROUTES or len(flow["destinations"]) > 20:
        raise ValueError("too many routes or destinations")
    dests, routes = {}, []
    for k, d in flow["destinations"].items():
        if not re.fullmatch(r"[a-z0-9_]{1,30}", k) or not isinstance(d, dict) or d.get("kind") not in ("phone", "callback"):
            raise ValueError("a destination is not valid")
        out = {"name": text(d.get("name"), 40, "a destination name"), "kind": d["kind"]}
        if d["kind"] == "phone":
            if not isinstance(d.get("numbers"), dict) or not _hours_ok(d.get("hours")):
                raise ValueError(f"{out['name']} needs a number and staffed hours")
            out |= {"numbers": {str(l)[:40]: str(n)[:20] for l, n in d["numbers"].items()}, "hours": d["hours"]}
        dests[k] = out
    seen = set()
    for r in flow["routes"]:
        if not isinstance(r, dict) or not re.fullmatch(r"[a-z0-9_]{1,30}", str(r.get("id"))) or r["id"] in seen or not isinstance(r.get("steps"), list):
            raise ValueError("a route is not valid")
        seen.add(r["id"])
        steps = []
        for s in r["steps"][:MAX_STEPS + 1]:
            if not isinstance(s, dict) or not isinstance(s.get("to"), str):
                raise ValueError("a step is not valid")
            step = {"to": s["to"][:30]}
            if dests.get(s["to"], {}).get("kind") != "callback":
                if not isinstance(s.get("ring"), int) or isinstance(s.get("ring"), bool):
                    raise ValueError("ring time must be a whole number of seconds")
                step["ring"] = s["ring"]
            steps.append(step)
        out = {"id": r["id"], "steps": steps}
        if r["id"] not in REASONS:
            ph = r.get("phrases")
            if not isinstance(ph, list) or len(ph) > MAX_PHRASES:
                raise ValueError(f"a route can have up to {MAX_PHRASES} phrases")
            out |= {"name": text(r.get("name"), 40, "a route name"), "phrases": [text(p, 60, "a phrase") for p in ph]}
        routes.append(out)
    return {"destinations": dests, "routes": routes}


def problems(flow: dict, locations) -> list:
    """Everything wrong with a flow: errors block publishing, warnings don't."""
    out = []
    add = lambda level, code, route_, text, step=None: out.append({"level": level, "code": code, "route": route_, "step": step, "text": text})  # noqa: E731
    D = flow["destinations"]
    for rid in REASONS:
        if not route(flow, rid):
            add("error", "missing_route", rid, f"{REASONS[rid]} has no route")
    for r in flow["routes"]:
        rid, steps, seen, ended = r["id"], r["steps"], set(), False
        if not steps:
            add("error", "dead_end", rid, "Nothing happens to these callers")
            continue
        if len(steps) > MAX_STEPS:
            add("error", "too_long", rid, f"More than {MAX_STEPS} steps")
        for i, s in enumerate(steps):
            d = D.get(s["to"])
            if d is None:
                add("error", "unknown_destination", rid, "Goes to a destination that no longer exists", i)
                continue
            if ended:
                add("error", "unreachable", rid, f"{d['name']} is never reached: the call ends before it", i)
                continue
            if s["to"] in seen:
                add("error", "repeated", rid, f"{d['name']} rings twice", i)
            seen.add(s["to"])
            if d["kind"] == "callback":
                ended = True
                continue
            if not RING[0] <= s["ring"] <= RING[1]:
                add("error", "ring", rid, f"{d['name']} must ring {RING[0]} to {RING[1]} seconds", i)
            for loc in locations:
                if not normalize_phone(d["numbers"].get(loc, "")):
                    add("error", "number", rid, f"{d['name']} has no valid number for {loc}", i)
        if not ended:
            add("error", "dead_end", rid, "If nobody picks up, the caller is cut off. End with a callback", len(steps) - 1)
        if rid == "emergency":
            waited, reached = 0, False
            for s in steps:
                d = D.get(s["to"])
                if d and d["kind"] == "phone":
                    if d["hours"] == "always":
                        reached = True
                        break
                    waited += s["ring"]
                elif d:
                    break
            if not reached:
                add("error", "emergency_unstaffed", rid, "An emergency must reach a phone that is staffed day and night")
            elif waited > EMERGENCY_WAIT:
                add("error", "emergency_wait", rid, f"An emergency waits {waited} seconds before the phone that is always staffed; the limit is {EMERGENCY_WAIT}")
        if rid not in REASONS:
            if not r["phrases"]:
                add("error", "no_phrases", rid, "No phrases, so no caller takes this route")
            earlier = {words(p) for q in flow["routes"][:flow["routes"].index(r)] for p in q.get("phrases") or []}
            for p in r["phrases"]:
                if len(words(p).strip()) < 3:
                    add("error", "short_phrase", rid, f"“{p}” is too short to match safely")
                elif words(p) in earlier:
                    add("warning", "shadowed", rid, f"“{p}” is already caught by an earlier route")
                elif guard.emergency(p):
                    add("warning", "emergency_first", rid, f"“{p}” is an emergency: those callers go to the emergency route")
    return out


def reach(flow: dict, reason: str, clinic: dict) -> int:
    """Hours in a normal week when a caller with this reason can reach a person."""
    monday = datetime(2026, 1, 5)
    plain = dict(clinic, holidays=[])
    n = 0
    for h in range(168 * 2):
        end = resolve(flow, reason, "", plain, monday + timedelta(minutes=30 * h))["end"]
        n += end not in ("callback", "dropped")
    return n // 2


# ---------- replay ----------
def facts(call: dict) -> dict:
    """What the router needs to know about a stored call: the reason the agent stopped, at which turn, and what was said."""
    said, reason, turn = [], None, None
    for e in call.get("events", []):
        if e["who"] == "caller":
            said.append(e.get("text") or "")
        elif e["who"] == "rule" and reason is None and e["rule"] in REASONS and e.get("effect") != "asked again":
            reason, turn = e["rule"], len(said) - 1
    end = call.get("handoff") or call.get("callback") or {}
    if end.get("reason") and end["reason"] != reason:
        reason, turn = end["reason"], len(said) - 1
    return {"id": call["id"], "at": call["at"], "location": call["location"], "outcome": call["outcome"], "title": call.get("title"),
            "reason": reason, "turn": turn, "said": said}


def reason_of(flow: dict, f: dict) -> str | None:
    """The reason this flow gives the call. A practice's own route wins when its phrase came first; an emergency or a
    Spanish speaker is decided before phrases are looked at."""
    built_in = f["reason"] if f["reason"] in REASONS else None
    last = f["turn"] if f["turn"] is not None else len(f["said"]) - 1
    for i, text in enumerate(f["said"][:last + 1]):
        if i == f["turn"] and built_in in ("emergency", "spanish_caller"):
            break
        m = match(flow, text)
        if m:
            return m
    return built_in


def replay(live: dict, draft: dict, calls: list, clinics: dict, down=()) -> dict:
    """calls: facts() rows. Compares where each caller ends up under the live flow and under the draft (with `down` not picking up)."""
    changed, before, after, taken = [], {}, {}, []
    routed = 0
    for f in calls:
        c, at = clinics[f["location"]], datetime.strptime(f["at"], "%Y-%m-%dT%H:%M")
        a, b = reason_of(live, f), reason_of(draft, f)
        ea = resolve(live, a, f["location"], c, at)["end"] if a else "agent"
        eb = resolve(draft, b, f["location"], c, at, down)["end"] if b else "agent"
        routed += b is not None
        before[ea], after[eb] = before.get(ea, 0) + 1, after.get(eb, 0) + 1
        if (a, ea) != (b, eb):
            changed.append({"id": f["id"], "at": f["at"], "location": f["location"], "title": f["title"], "from": {"reason": a, "end": ea}, "to": {"reason": b, "end": eb}})
            if a is None:
                taken.append(f["id"])
    return {"calls": len(calls), "routed": routed, "changed": changed, "before": before, "after": after, "taken": taken,
            "dropped": sum(1 for x in changed if x["to"]["end"] == "dropped")}


def diff(a: dict, b: dict) -> list:
    """What changed between two flows, one line per route, for the audit log and the version list."""
    out = []
    show = lambda fl, r: " > ".join(fl["destinations"].get(s["to"], {}).get("name", s["to"]) + (f" {s['ring']}s" if "ring" in s else "") for s in r["steps"]) or "nothing"  # noqa: E731
    for r in b["routes"]:
        old = route(a, r["id"])
        if old is None:
            out.append(f"{name(b, r['id'])} added: {show(b, r)}")
        elif show(a, old) != show(b, r):
            out.append(f"{name(b, r['id'])}: {show(a, old)} became {show(b, r)}")
        elif old.get("phrases") != r.get("phrases") or old.get("name") != r.get("name"):
            out.append(f"{name(b, r['id'])}: phrases changed")
    out += [f"{name(a, r['id'])} removed" for r in a["routes"] if not route(b, r["id"])]
    out += [f"{d['name']}: hours or number changed" for k, d in b["destinations"].items() if k in a["destinations"] and a["destinations"][k] != d]
    out += [f"{d['name']} added" for k, d in b["destinations"].items() if k not in a["destinations"]]
    return out
