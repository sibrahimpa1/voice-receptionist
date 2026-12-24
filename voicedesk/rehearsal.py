"""A test call: someone at the practice types as the caller and watches what the agent would do, before patients do.

The call runs through the same Call class, rules, call flow and calendar as a real one, on a copy: nothing is saved, texted or
dialled. Names and numbers of real patients are left out of the copy. One made-up patient with a visit is added, so moving and
cancelling can be tried too. The model is a small set of rules (Listener), not a language model: a test call shows what the
code around the model does, not how well a model understands people.

web/call.js is the same for the static demo; tests/test_rehearsal.py runs both on the same conversations.
"""
from __future__ import annotations

import re
import secrets
import threading
from datetime import datetime, timedelta

from . import guard
from .agent import Call
from .clinic import Clinic, _t

PATIENT = {"name": "Robin Vale", "phone": "+15555550150", "dob": "1990-04-12"}
OTHER_PHONE = "+15555550188"
MAX_TURNS, MAX_OPEN, KEEP_SECONDS, MAX_TEXT = 40, 5, 1800, 300

PHONE = re.compile(r"\+?\d[\d\s().-]{5,}\d")
CLOCK = re.compile(r"\b(\d{1,2})(?::(\d\d))?\s*(am|pm|a\.m|p\.m)\b|\b(\d{1,2}):(\d\d)\b|\bat (\d{1,2})\b")
SERVICES = (("whitening", r"whiten"), ("filling", r"\bfilling|\bcavity|\bcavities"), ("cleaning", r"\bclean|\bcheck-?\s?up|\bhygien"),
            ("new_patient", r"\bnew patient|\bfirst visit|\bnew here|\bi'?m new\b|\bx-?rays?\b|\bexam"))
SECTIONS = (("prices", r"\bhow much|\bcosts?\b|\bprices?\b"), ("cancellation", r"\bpolicy\b|\blate fee\b|\bcancellation"),
            ("hours", r"\bhours\b|\bwhat time (do|are)|\bare you open|\bopen on\b|\bwhen do you (open|close)"),
            ("location", r"\bwhere\b|\bparking\b|\baddress\b|\bdirections\b"), ("insurance", r"\binsurance\b|\bdelta\b|\bcigna\b|\baetna\b|\bmetlife\b|\bmedicaid\b"),
            ("new_patients", r"\bbring\b"))
BYE = re.compile(r"\b(bye|goodbye|that'?s all|that is all|that'?s it|nothing else|no,? thanks|no,? thank you|i'?m done)\b")
THANKS = re.compile(r"^\W*((ok|okay|great|perfect|thanks|thank you|cool|lovely|so much|very much|bye)\W*)+$")
OTHER = re.compile(r"\b(later|another|different|other|else|none|neither|instead|earlier|sooner)\b")
WHO = re.compile(r"\b(who|with|dentist|doctor|dr|hygienist)\b")
MOVE = re.compile(r"\b(move|reschedule|change|switch|push)\b|\bwhen is (my|our)\b")
PICKS = ((2, r"second|two|2"), (3, r"third|three|3"), (-1, r"last"), (1, r"first|one|1"))
NAME_LEAD = re.compile(r"\b(?:my name is|my name'?s|the name is|name is)\s+(.+)", re.I)
NAME_MAYBE = re.compile(r"^\W*(?:(?:yes|sure|ok|okay|hi),?\s+)?(?:this is|i'?m|i am|it'?s|it is)\s+(.+)", re.I)
NAME_SKIP = {"yes", "sure", "ok", "okay", "hi", "hello", "um", "uh", "please", "thanks", "name"}
NOT_NAME = {"calling", "looking", "new", "need", "want", "here", "book", "not", "sorry", "for", "a", "an", "the", "what", "how", "when", "where", "you",
            "my", "is", "do", "can", "could", "that", "this", "i", "it", "no", "one", "time", "to", "in", "on", "at", "with", "your", "number", "phone", "and", "or"}
WORD = re.compile(r"[^\W\d_]+(?:['-][^\W\d_]+)*")
LONG = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def take_name(caller: str, asked: bool) -> str | None:
    """A name when one was given: after "my name is", or as the answer when the agent just asked for it."""
    text = re.sub(r"[+\d][\d\s().-]*", " ", guard._plain(caller))
    m = NAME_LEAD.search(text) or (NAME_MAYBE.search(text) if asked else None)
    if not m and (not asked or "?" in text):
        return None
    first = re.split(r"[,.;!?]| and ", (m.group(1) if m else text).strip(" ,.;!"))
    words = next((w for w in ([x for x in WORD.findall(part) if x.lower() not in NAME_SKIP] for part in first) if w), [])
    if not 1 <= len(words) <= 4 or any(w.lower() in NOT_NAME for w in words):
        return None
    return " ".join(w[:1].upper() + w[1:] for w in words)


def wishes(t: str, now: datetime) -> dict:
    """The day and part of the day someone asked for."""
    part = "morning" if "morning" in t else "afternoon" if re.search(r"\b(afternoon|evening|after work)\b", t) else None
    after = None
    day = next((i for i, d in enumerate(LONG) if re.search(rf"\b{d}s?\b", t)), None)
    if day is not None:
        after = now.date() + timedelta(days=(day - now.weekday()) % 7 or 7)
    elif "tomorrow" in t:
        after = now.date() + timedelta(days=1)
    elif "next week" in t:
        after = now.date() + timedelta(days=7 - now.weekday())
    return {"part_of_day": part, "after": after.isoformat() if after else None}


def clock_of(t: str) -> tuple | None:
    """(hour, minute) of a time someone said. Without am or pm, one to six is the afternoon."""
    m = CLOCK.search(t)
    if not m:
        return None
    h, mn = int(m.group(1) or m.group(4) or m.group(6)), int(m.group(2) or m.group(5) or 0)
    if h > 23 or mn > 59:
        return None
    if m.group(3):
        h = h % 12 + (12 if m.group(3)[0] == "p" else 0)
    elif 1 <= h <= 6:
        h += 12
    return h, mn


class Listener:
    """Stands in for the model on a test call: turns the caller's words into the same proposals a model would make."""
    simulated_latency = True
    name = "rules standing in for the model"

    def __init__(self, clinic: Clinic):
        self.clinic, self.intent, self.kept = clinic, None, False

    def next(self, state: dict, caller: str, n: int) -> dict:
        t = guard._plain(caller).lower()
        ph = PHONE.search(t)
        bare = t.replace(ph.group(0), " ") if ph else t
        fields = {"phone": ph.group(0)} if ph else {}
        act = lambda tool=None, say="", **args: {"tool": tool, "say": say, "args": args, "fields": fields}  # noqa: E731
        booking = state["mode"] == "book"
        asked = booking and bool(state["chosen"]) and not state["name"]
        name = take_name(caller, asked) if booking else None
        if name:
            fields["name"] = name
        kept = state["mode"] == "cancel" and bool(state["existing"]) and not state["awaiting_cancel"]  # they said no to cancelling
        svc = next((k for k, p in SERVICES if re.search(p, t)), None) if booking or kept else None
        if svc:
            fields["service"] = svc
        want = wishes(bare, self.clinic.now)
        wants = bool(want["part_of_day"] or want["after"])
        yes, no = guard.is_yes(caller), guard.is_no(caller)

        if state["awaiting_cancel"]:
            if yes:
                return act("cancel")
            if not wants and not OTHER.search(t) and not MOVE.search(t):
                return act("cancel")  # not a yes: the engine asks again
        section = next((k for k, p in SECTIONS if re.search(p, t)), None)
        if section and not (state["awaiting_confirm"] and yes):
            if state["service"]:  # asking about another visit is not asking for it
                fields.pop("service", None)
            return act("answer", self.clinic.kb(section), section=section)
        if state["awaiting_confirm"] and not fields:
            if yes:
                return act("book")
            if not wants and not OTHER.search(t) and clock_of(bare) is None:
                if WHO.search(t):
                    return act(say=f"That's with {self.clinic.provider_name(state['chosen']['provider'])}. Shall I go ahead?")
                return act("book")  # not a yes: read back again
        if kept and no and not self.kept and not wants and not svc and not MOVE.search(t):
            self.kept = True
            return act(say="OK, your visit stays as it is. Is there anything else?")
        if BYE.search(t) or (not state["offered"] and not wants and not svc and n > 0 and (no or THANKS.search(t))):
            return act("end_call", "Thanks for calling. Goodbye!")
        if not state["offered"] and booking:
            if re.search(r"\bcancel\b", t):
                self.intent = "cancel"
            elif MOVE.search(t):
                self.intent = "reschedule"
            if self.intent:
                if fields.get("phone") or state["phone"]:
                    intent, self.intent = self.intent, None
                    return act("lookup_booking", phone=fields.get("phone") or state["phone"], intent=intent)
                return act(say="Sure. What's the phone number on the appointment?")
        if kept and svc:
            return act("find_slots", "Sure.", service=svc, **want)
        if kept and not wants and not MOVE.search(t) and not OTHER.search(t):
            return act(say="Would you like to move that visit, or book another one?")
        if state["existing"] and not state["offered"]:
            return act("find_slots", "Let me look.", **want)
        offered = state["offered"]
        if offered and not svc:
            at = clock_of(bare)
            days = {o["start"][:10] for o in offered}
            if at:
                hit = [i for i, o in enumerate(offered) if (_t(o["start"]).hour, _t(o["start"]).minute) == at and want["after"] in (None, o["start"][:10])]
                if hit:
                    return act("choose", option=hit[0] + 1)
                return act("find_slots", "Let me look.", **{**want, "after": want["after"] or offered[0]["start"][:10], "at": f"{at[0]:02d}:{at[1]:02d}"})
            pick = next((i for i, p in PICKS if re.search(rf"\b({p})\b" + (r" (one|option)\b" if asked else ""), bare)), None)
            if pick and not OTHER.search(t):
                return act("choose", option=len(offered) if pick == -1 else pick)
            if want["after"] in days and not want["part_of_day"] and not state["chosen"]:
                return act("choose", option=1 + next(i for i, o in enumerate(offered) if o["start"][:10] == want["after"]))
            if wants or (OTHER.search(t) and not name):
                later = (_t(offered[-1]["start"]).date() + timedelta(days=1)).isoformat()
                return act("find_slots", "Let me look.", **(want if wants else {"after": later}))
            if not state["chosen"]:
                if yes and len(offered) == 1:
                    return act("choose", option=1)
                return act(say="Which one would you like: " + ("the first" if len(offered) == 1 else "the first or the second" if len(offered) == 2 else "the first, the second or the third") + "?")
        if state["chosen"]:
            if no and not fields:
                return act(say="No problem. Which day or time would suit you better?")
            return act("book")
        if svc or (state["service"] and (wants or yes)):
            at = clock_of(bare)
            return act("find_slots", "Sure.", service=svc or state["service"], **want, **({"at": f"{at[0]:02d}:{at[1]:02d}"} if at else {}))
        if re.search(r"\b(appointment|book|visit|schedule|see (a|the) dentist)\b", t) or yes or wants:
            return act(say="Of course. Is it for a cleaning, a new patient exam, a filling or a whitening consultation?")
        return act(say="I can book, move or cancel a visit, or tell you about our hours, prices and insurance. What do you need?")


def copy_of(clinic: Clinic, at: datetime | None = None) -> tuple:
    """The calendar without anyone's name or number, plus the made-up patient's visit. Returns (copy, visit or None)."""
    c = Clinic({**clinic.data, "bookings": []})
    c.now = at or clinic.now
    c.bookings[:] = [{"id": b["id"], "provider": b["provider"], "service": b["service"], "start": b["start"], "patient": "Booked", "phone": None}
                     for b in clinic.bookings if not b.get("cancelled")]
    c.holds = [dict(h) for h in clinic.holds]
    free = c.find_slots("cleaning", datetime.combine(c.now.date() + timedelta(days=3), datetime.min.time()), n=1)
    if not free:
        return c, None
    b = c.book("cleaning", free[0]["provider"], free[0]["start"], PATIENT["name"], PATIENT["phone"])
    b.pop("new")
    b["dob"] = PATIENT["dob"]
    return c, b


class Rehearsal:
    def __init__(self, clinic: Clinic, flow: dict, at: datetime | None = None, other_phone: bool = False, always_code: bool = False):
        self.clinic, self.visit = copy_of(clinic, at)
        self.text = None
        self.call = Call(self.clinic, Listener(self.clinic), "test", caller_id=OTHER_PHONE if other_phone else PATIENT["phone"], flow=flow,
                         send_code=self._code, always_code=always_code)
        self.hello = f"Thanks for calling {self.clinic.data['name'].split(' (')[0]}. This is the automated assistant. How can I help you today?"
        self.turns, self.lock = 0, threading.Lock()

    def _code(self, phone, code):
        self.text = f"Your code is {code}."
        return True

    def view(self, say: str, since: int = 0) -> dict:
        c, s = self.call, self.call.state
        h = c.handoff if c.outcome == "handoff" else None
        ring = next((d["name"] for d in c.flow["destinations"].values() if d["kind"] == "phone" and h and h["to"] in d["numbers"].values()), None)
        return {"say": say, "done": c.done, "outcome": c.outcome, "level": c.level, "service": s["service"], "offered": s["offered"], "chosen": s["chosen"],
                "existing": {k: s["existing"][k] for k in ("id", "provider", "start", "service")} if s["existing"] else None,
                "booking": {k: c.booking[k] for k in ("id", "provider", "start", "service", "patient")} if c.booking else None,
                "ring": {"name": ring, "number": h["to"], "seconds": h["ring"], "reason": h["reason"], "tried": len(h.get("unanswered", []))} if h else None,
                "callback": c.callback if c.outcome == "callback" else None, "text": self.text,
                "events": [{k: v for k, v in e.items() if k in ("who", "rule", "effect", "tool", "result", "ok")} for e in c.events[since:] if e["who"] in ("rule", "tool")]}

    def turn(self, text: str = "", unanswered: bool = False) -> dict:
        with self.lock:
            since = len(self.call.events)
            if unanswered:
                if self.call.outcome != "handoff":
                    raise ValueError("nobody is being rung")
                self.call.next_transfer()
                return self.view(self.call.events[-1]["text"], since)
            if self.call.done:
                raise ValueError("the test call is over")
            if self.turns >= MAX_TURNS:
                raise ValueError(f"a test call has at most {MAX_TURNS} turns")
            self.turns += 1
            self.text = None
            say = self.call.turn(text.strip()[:MAX_TEXT], {} if text.strip() else {"silence": True})
            return self.view(say, since)


class Rehearsals:
    """Open test calls, in memory. Each belongs to the person who started it."""

    def __init__(self, clock):
        self.clock, self.open, self.lock = clock, {}, threading.Lock()

    def start(self, who: str, r: Rehearsal) -> dict:
        with self.lock:
            now = self.clock()
            self.open = {k: v for k, v in self.open.items() if now - v[2] < KEEP_SECONDS}
            mine = [k for k, v in self.open.items() if v[0] == who]
            for k in mine[:max(0, len(mine) - MAX_OPEN + 1)]:
                del self.open[k]
            rid = "RH-" + secrets.token_hex(6)
            self.open[rid] = (who, r, now)
        return {"id": rid, "patient": {**PATIENT, "visit": r.visit and {k: r.visit[k] for k in ("id", "provider", "start", "service")}}, **r.view(r.hello)}

    def get(self, who: str, rid: str) -> Rehearsal:
        row = self.open.get(rid)
        if row is None or row[0] != who or self.clock() - row[2] >= KEEP_SECONDS:
            raise KeyError(rid)
        return row[1]


def parse_at(text: str | None, now: datetime) -> datetime | None:
    """The moment the test call is made: empty for now, or a time within the next four weeks."""
    if not text:
        return None
    try:
        at = datetime.strptime(text, "%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        raise ValueError("at must look like 2026-11-23T21:00")
    if not now - timedelta(minutes=1) <= at <= now + timedelta(days=28):
        raise ValueError("at must be within the next four weeks")
    return at


