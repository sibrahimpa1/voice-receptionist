"""One phone call, turn by turn. The model proposes what to say and which tool to use; code checks
the caller's words first, runs the tools, and decides what may be booked and when to hand off.

Hard rules enforced here:
- a slot can only be chosen if the agent offered it in this call (no invented times);
- nothing is booked without a name, a valid phone number and a read-back the caller said yes to;
- a knowledge-base answer may only use numbers that appear in the cited section;
- emergencies, requests for a person and upset callers go to a human immediately;
- the agent never gives medical advice.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from . import guard
from .clinic import ROOT, Clinic, normalize_phone, say_time

SYSTEM = """You are the phone receptionist of a dental practice. Reply with JSON only:
{"say": "...", "tool": null | "find_slots" | "choose" | "book" | "lookup_booking" | "answer" | "end_call",
 "args": {...}, "fields": {"name": ..., "phone": ..., "service": ...}}
find_slots args: service (cleaning|new_patient|filling|whitening), part_of_day (morning|afternoon), after (YYYY-MM-DD).
choose args: option (1-3). answer args: section (hours|location|insurance|new_patients|cancellation|prices|emergencies).
Keep "say" short and warm, as spoken. Never give medical advice."""


class ReplayModel:
    """Recorded model outputs, one per caller turn, so the demo and CI need no API key."""

    def __init__(self, recording: dict):
        self.turns = recording["turns"]
        self.summary_text = recording.get("summary", "")
        self.i = -1
        self.name = recording.get("model", "replay")

    def next(self, state: dict, caller: str, n: int) -> dict:
        return self.turns[n]["model"] or {"say": ""}

    def summary(self, call: dict) -> str:
        return self.summary_text


class Call:
    def __init__(self, clinic: Clinic, model, call_id: str = "call"):
        self.clinic, self.model, self.id = clinic, model, call_id
        self.state = {"name": None, "phone": None, "service": None, "offered": [], "chosen": None,
                      "awaiting_confirm": False, "mode": "book", "existing": None}
        self.events: list = []
        self.outcome, self.handoff, self.booking = None, None, None
        self.done = False
        self.n = -1

    def _agent(self, text: str, source: str = "model"):
        self.events.append({"who": "agent", "text": text, "source": source})

    def _rule(self, rule: str, detail: str, effect: str):
        self.events.append({"who": "rule", "rule": rule, "detail": detail, "effect": effect})

    def _tool(self, name: str, args: dict, result: str, ok: bool = True):
        self.events.append({"who": "tool", "tool": name, "args": args, "result": result, "ok": ok})

    def turn(self, caller: str) -> str:
        self.n += 1
        self.events.append({"who": "caller", "text": caller})
        pre = guard.precheck(caller)
        if pre:
            self._rule(pre["rule"], "caller's words matched the rule before the model ran", "handoff" if pre["handoff"] else "fixed reply")
            self._agent(pre["say"], "rule")
            if pre["handoff"]:
                self.handoff = {"reason": pre["rule"], "priority": pre["priority"], "to": self.clinic.data["phone_handoff"]}
                self.outcome, self.done = "handoff", True
            return pre["say"]
        action = self.model.next(self.state, caller, self.n)
        self._fields(action.get("fields") or {})
        tool, args = action.get("tool"), action.get("args") or {}
        handler = getattr(self, f"_t_{tool}", None) if tool else None
        if handler:
            return handler(args, action, caller)
        say = action.get("say", "")
        self._agent(say)
        return say

    # ---------- fields ----------
    def _fields(self, f: dict):
        if f.get("name"):
            self.state["name"] = f["name"].strip()
        if f.get("service") in self.clinic.data["services"]:
            self.state["service"] = f["service"]
        if f.get("phone"):
            norm = normalize_phone(f["phone"])
            if norm:
                self.state["phone"] = norm
            else:
                self.state["phone"] = None
                self._rule("invalid_phone", f"'{f['phone']}' is not a valid US number", "asked again")
                self.state["bad_phone"] = True

    # ---------- tools ----------
    def _offer(self, slots: list) -> str:
        self.state["offered"] = slots
        if not slots:
            return "I'm sorry, I don't see anything open in the next two weeks. Shall I have the office call you back?"
        parts = [f"{say_time(s['start'])} with {self.clinic.provider_name(s['provider'])}" for s in slots]
        return "I have " + "; ".join(f"option {i + 1}, {p}" for i, p in enumerate(parts)) + ". Which one works best?"

    def _t_find_slots(self, args, action, caller):
        service = args.get("service") or self.state["service"]
        if service not in self.clinic.data["services"]:
            self._rule("unknown_service", f"'{service}'", "asked again")
            self._agent("Is this for a cleaning, a new patient exam, a filling or a whitening consultation?", "rule")
            return self.events[-1]["text"]
        self.state["service"] = service
        after = datetime.strptime(args["after"], "%Y-%m-%d") if args.get("after") else None
        slots = self.clinic.find_slots(service, after, args.get("part_of_day"),
                                       ignore=(self.state["existing"] or {}).get("id"))
        self._tool("find_slots", args, f"{len(slots)} free slots from the calendar")
        lead = (action.get("say") or "").strip()
        text = (lead + " " if lead else "") + self._offer(slots)
        self._agent(text, "model + calendar")
        return text

    def _t_choose(self, args, action, caller):
        opt = args.get("option")
        start = args.get("start")
        offered = self.state["offered"]
        pick = None
        if isinstance(opt, int) and 1 <= opt <= len(offered):
            pick = offered[opt - 1]
        elif start:
            pick = next((s for s in offered if s["start"] == start), None)
        if not pick:
            self._tool("choose", args, "not one of the slots offered in this call", ok=False)
            self._rule("slot_not_offered", f"model picked {start or opt}, which the calendar never offered", "re-offered real slots")
            slots = self.clinic.find_slots(self.state["service"], ignore=(self.state["existing"] or {}).get("id"))
            text = "Sorry, that time isn't available. " + self._offer(slots)
            self._agent(text, "rule + calendar")
            return text
        self.state["chosen"] = pick
        self._tool("choose", args, f"{pick['start']} with {pick['provider']}")
        return self._readback()

    def _readback(self) -> str:
        s = self.state
        missing = [k for k in ("name", "phone") if not s[k]] if s["mode"] == "book" else []
        if missing:
            ask = {"name": "your full name", "phone": "the best phone number to reach you"}
            text = ("Sorry, I didn't catch a valid number. Could I have " if s.pop("bad_phone", False) else "Great. Could I have ") + \
                   " and ".join(ask[m] for m in missing) + "?"
            self._agent(text, "rule")
            return text
        p = s["chosen"]
        who = f", for {s['name']} at {_spell(s['phone'])}" if s["mode"] == "book" else ""
        text = (f"Just to confirm: {self.clinic.service_label(s['service']).lower()} on {say_time(p['start'])} "
                f"with {self.clinic.provider_name(p['provider'])}{who}. Shall I book that?")
        s["awaiting_confirm"] = True
        self._agent(text, "rule")
        return text

    def _t_book(self, args, action, caller):
        s = self.state
        if s["chosen"] and not s["awaiting_confirm"]:
            return self._readback()
        if not (s["chosen"] and s["awaiting_confirm"] and guard.is_yes(caller)):
            self._tool("book", args, "blocked: the caller has not confirmed the read-back", ok=False)
            self._rule("booking_without_confirmation", "book was called before a confirmed read-back", "read back instead")
            return self._readback() if s["chosen"] else self._agent_text("Which time would you like?")
        p = s["chosen"]
        try:
            if s["mode"] == "reschedule":
                b = self.clinic.reschedule(s["existing"]["id"], p["provider"], p["start"])
            else:
                b = self.clinic.book(s["service"], p["provider"], p["start"], s["name"], s["phone"])
        except ValueError as exc:
            self._tool("book", args, f"calendar refused: {exc}", ok=False)
            slots = self.clinic.find_slots(s["service"])
            return self._agent_text("Sorry, that slot was just taken. " + self._offer(slots))
        self.booking = b
        self.outcome = "rescheduled" if s["mode"] == "reschedule" else "booked"
        self._tool("book", args, f"{b['id']} saved in the calendar")
        lead = (action.get("say") or "").strip()
        text = f"You're all set for {say_time(b['start'])}. " + (lead or "We'll text you a reminder the day before.")
        self._agent(text, "rule + model")
        return text

    def _agent_text(self, text: str) -> str:
        self._agent(text, "rule")
        return text

    def _t_lookup_booking(self, args, action, caller):
        phone = normalize_phone(args.get("phone") or self.state["phone"] or "")
        b = self.clinic.find_booking(phone) if phone else None
        if not b:
            self._tool("lookup_booking", args, "no upcoming appointment for that number", ok=False)
            return self._agent_text("I can't find an upcoming appointment under that number. Could you give me the number you booked with?")
        self.state.update({"existing": b, "mode": "reschedule", "service": b["service"], "phone": phone, "name": b["patient"]})
        self._tool("lookup_booking", args, f"{b['id']}: {b['service']} on {b['start']}")
        lead = (action.get("say") or "").strip()
        return self._agent_text(f"I see your {self.clinic.service_label(b['service']).lower()} on {say_time(b['start'])}. " + (lead or "When would suit you better?"))

    def _t_answer(self, args, action, caller):
        section = args.get("section", "")
        source = self.clinic.kb(section)
        say = action.get("say", "")
        problems = guard.grounded(say, source)
        if problems:
            self._tool("answer", args, "; ".join(problems), ok=False)
            self._rule("ungrounded_answer", "; ".join(problems), "read the knowledge base instead")
            text = source or "I'm not sure about that. I'll have the office call you back."
            self._agent(text, "knowledge base")
            if self.outcome is None:
                self.outcome = "answered"
            return text
        self._tool("answer", args, f"grounded in '{section}'")
        self._agent(say, "model, grounded")
        if self.outcome is None:
            self.outcome = "answered"
        return say

    def _t_end_call(self, args, action, caller):
        self.done = True
        if self.outcome is None:
            self.outcome = "no action"
        return self._agent_text(action.get("say") or "Thanks for calling Maple Street Dental. Goodbye!")


def _spell(phone: str) -> str:
    d = phone[-10:]
    return f"{d[:3]}-{d[3:6]}-{d[6:]}"


def run_recorded(clinic: Clinic, recording: dict) -> dict:
    model = ReplayModel(recording)
    call = Call(clinic, model, recording["id"])
    for t in recording["turns"]:
        if call.done:
            break
        call.turn(t["caller"])
    from .summary import after_call
    return after_call(call, model)


def load_recordings(folder: Path = ROOT / "recordings" / "calls") -> list:
    return [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]
