"""One phone call, turn by turn. The model proposes what to say and which tool to use; code checks
the caller's words first, runs the tools, and decides what may be booked and when to hand off.

Hard rules enforced here:
- a slot can only be chosen if the agent offered it in this call (no invented times);
- nothing is booked without a name, a valid phone number and a read-back the caller said yes to;
- a knowledge-base answer may only use numbers that appear in the cited section;
- emergencies, requests for a person and upset callers go to a human immediately;
- the agent never gives medical advice;
- after hours nobody is transferred to an empty office: emergencies go to the on-call dentist, the rest
  get a callback at the next opening;
- voice-specific: silence twice ends in a callback, a noisy line falls back to the keypad, a caller who
  cuts in while options are read only "heard" the options read before the cut, Spanish speakers go to
  the bilingual line.
"""
from __future__ import annotations

import json
import logging
import random
import re
import time
import zlib
from datetime import datetime, timedelta
from pathlib import Path

from . import guard
from .clinic import ROOT, Clinic, _t, normalize_phone, say_time

log = logging.getLogger("voice.call")
TOOLS = ("find_slots", "choose", "book", "lookup_booking", "cancel", "answer", "end_call")

SYSTEM = """You are the phone receptionist of a dental practice. Reply with JSON only:
{"say": "...", "tool": null | "find_slots" | "choose" | "book" | "lookup_booking" | "cancel" | "answer" | "end_call",
 "args": {...}, "fields": {"name": ..., "phone": ..., "service": ...}}
find_slots args: service (cleaning|new_patient|filling|whitening), part_of_day (morning|afternoon), after (YYYY-MM-DD).
choose args: option (1-3). lookup_booking args: phone, intent (reschedule|cancel). cancel args: none.
answer args: section (hours|location|insurance|new_patients|cancellation|prices|emergencies).
Keep "say" short and warm, as spoken. Never give medical advice."""


class ReplayModel:
    """Recorded model outputs, one per caller turn, so the demo and CI need no API key."""

    def __init__(self, recording: dict):
        self.turns = recording["turns"]
        self.summary_text = recording.get("summary", "")
        self.name = recording.get("model", "replay")
        self.simulated_latency = True

    def next(self, state: dict, caller: str, n: int) -> dict:
        return self.turns[n]["model"] or {"say": ""}

    def summary(self, call: dict) -> str:
        return self.summary_text


class Call:
    def __init__(self, clinic: Clinic, model, call_id: str = "call", caller_id: str | None = None):
        self.clinic, self.model, self.id = clinic, model, call_id
        self.caller_id = normalize_phone(caller_id or "")
        self.state = {"name": None, "phone": self.caller_id, "service": None, "offered": [], "chosen": None,
                      "awaiting_confirm": False, "awaiting_cancel": False, "mode": "book", "existing": None, "keypad": False}
        self.events: list = []
        self.outcome, self.handoff, self.booking, self.callback = None, None, None, None
        self.done = False
        self.n = -1
        self.silences = self.low_conf = self.model_failures = 0
        self.at = clinic.now.strftime("%Y-%m-%dT%H:%M")
        self.lang = "en"

    def _agent(self, text: str, source: str = "model", **extra):
        self.events.append({"who": "agent", "text": text, "source": source, **extra})

    def _rule(self, rule: str, detail: str, effect: str):
        self.events.append({"who": "rule", "rule": rule, "detail": detail, "effect": effect})

    def _tool(self, name: str, args: dict, result: str, ok: bool = True):
        self.events.append({"who": "tool", "tool": name, "args": args, "result": result, "ok": ok})

    # ---------- one turn ----------
    def turn(self, caller: str, meta: dict | None = None) -> str:
        meta = meta or {}
        self.n += 1
        start = len(self.events)
        ev = {"who": "caller", "text": caller if not meta.get("digits") else f"[pressed {meta['digits']}]"}
        ev.update({k: meta[k] for k in ("confidence", "barge_in", "silence", "digits") if k in meta})
        if meta.get("silence") or (not caller.strip() and not meta.get("digits")):
            ev.update({"text": "(silence)", "silence": True})
        self.events.append(ev)
        self._used_model = False
        self._llm_ms = None
        t0 = time.perf_counter()
        say = self._turn(caller, meta)
        tool_ms = (time.perf_counter() - t0) * 1000 - (self._llm_ms or 0)
        mine = [e for e in self.events[start:] if e["who"] == "agent"]
        if mine:
            mine[-1]["latency"] = self._latency(meta, any(e["who"] == "tool" for e in self.events[start:]), tool_ms)
        return say

    def _latency(self, meta: dict, used_tool: bool, tool_ms: float) -> dict:
        """Per-turn latency by stage. Replays use seeded, realistic timings; live calls measure the model and tools."""
        if getattr(self.model, "simulated_latency", False):
            r = random.Random(zlib.crc32(f"{self.id}:{self.n}".encode()))
            return {"stt": 0 if meta.get("digits") or meta.get("silence") else r.randint(160, 420),
                    "llm": r.randint(620, 1250) + (r.randint(80, 260) if used_tool else 0) if self._used_model else 0,
                    "tools": r.randint(25, 140) if used_tool else 0, "tts": r.randint(170, 330), "measured": False}
        return {"stt": None, "llm": round(self._llm_ms or 0), "tools": round(max(tool_ms, 0)) if used_tool else 0,
                "tts": None, "measured": True}

    def _turn(self, caller: str, meta: dict) -> str:
        if self.events[-1].get("silence"):
            return self._silence()
        if meta.get("digits"):
            return self._keypad(str(meta["digits"]))
        if meta.get("barge_in"):
            self._barge_in(meta.get("heard"))
        spanish = guard.language(caller) == "es"
        danger = guard.emergency(caller)
        if danger:  # before language, line quality and everything else: a noisy or Spanish emergency is still one
            self.lang = "es" if spanish or not guard.emergency_in_english(caller) else "en"
            self._rule("emergency", "caller's words matched the rule before the model ran", "handoff")
            return self._handoff("emergency", "urgent", self._emergency_words(danger))
        if spanish:
            self.lang = "es"
            self._rule("spanish_caller", "caller is speaking Spanish", "bilingual line")
            return self._handoff("spanish_caller", "normal",
                                 "Un momento, por favor. Le comunico con una persona de nuestro equipo que habla español.")
        conf = meta.get("confidence")
        if conf is not None and conf < guard.LOW_CONFIDENCE:
            return self._low_confidence(conf)
        pre = guard.precheck(caller)
        if pre:
            self._rule(pre["rule"], "caller's words matched the rule before the model ran", "handoff" if pre["handoff"] else "fixed reply")
            if pre["handoff"]:
                return self._handoff(pre["rule"], pre["priority"], pre["say"])
            self._agent(pre["say"], "rule")
            return pre["say"]
        t0 = time.perf_counter()
        try:
            action = self.model.next(self.state, caller, self.n)
            if not isinstance(action, dict):
                raise TypeError("the model did not return an action")
        except Exception as exc:  # noqa: BLE001 - a timeout or an outage must never drop the call
            log.warning("model failed", extra={"ctx": {"call": self.id, "turn": self.n, "error": type(exc).__name__}})
            return self._model_down("no answer from the model")
        finally:
            self._llm_ms = (time.perf_counter() - t0) * 1000
        self._used_model = True
        try:
            self._fields(action.get("fields") if isinstance(action.get("fields"), dict) else {})
            tool, args = action.get("tool"), action.get("args") if isinstance(action.get("args"), dict) else {}
            handler = getattr(self, f"_t_{tool}", None) if tool in TOOLS else None
            action["say"] = action["say"] if isinstance(action.get("say"), str) else ""
            if handler:
                said = handler(args, action, caller)
            else:
                said = action["say"]
                if not said.strip():
                    return self._model_down("the model returned nothing to say")
                self._agent(said)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            log.warning("model action refused", extra={"ctx": {"call": self.id, "turn": self.n, "error": type(exc).__name__}})
            return self._model_down("the model asked for something that makes no sense")
        self.model_failures = 0
        return said

    def _model_down(self, why: str) -> str:
        """One failed turn is asked again; the second in a row goes to a person, or becomes a callback."""
        self.model_failures += 1
        if self.model_failures == 1:
            return self._agent_text("Sorry, I missed that. Could you say it once more?")
        self._rule("agent_unavailable", f"{why}, twice in a row", "handoff")
        return self._handoff("agent_unavailable", "normal", "I'm having trouble on my side, so I'm putting you through to the front desk.")

    def _emergency_words(self, danger: str) -> str:
        es = self.lang == "es"
        if danger == "airway":
            return ("Si no puede respirar o tragar, cuelgue y llame al 911 ahora mismo. Si no, espere en la línea: le comunico con nuestro equipo." if es else
                    "If you can't breathe or swallow, hang up and call 911 right now. Otherwise stay on the line: I'm connecting you to our team.")
        if es:
            return ("Eso hay que verlo hoy. Le comunico ahora mismo con nuestro equipo. "
                    "Si la hinchazón le afecta la respiración o al tragar, cuelgue y llame al 911.")
        return guard.EMERGENCY_SAY

    # ---------- handoff, after hours, voice ----------
    def _handoff(self, reason: str, priority: str, say: str) -> str:
        d = self.clinic.data
        to = d["phone_handoff_es"] if reason == "spanish_caller" else d["phone_handoff"]
        if not self.clinic.is_open():
            if reason == "emergency":
                self._rule("after_hours", "the practice is closed", "urgent call sent to the on-call dentist")
                if say == guard.EMERGENCY_SAY:
                    say = ("That needs to be seen urgently. We're closed right now, so I'm connecting you to our on-call dentist. "
                           "If the swelling affects your breathing or swallowing, please hang up and call 911.")
                self.handoff = {"reason": reason, "priority": "urgent", "to": d["phone_oncall"], "after_hours": True}
                self.outcome, self.done = "handoff", True
                self._agent(say, "rule", lang=self.lang)
                return say
            due = self.clinic.next_open()
            self._rule("after_hours", "the practice is closed, nobody can take a transfer", "callback at the next opening")
            self.callback = {"reason": reason, "priority": priority, "due": due.strftime("%Y-%m-%dT%H:%M"),
                             "phone": self.state["phone"] or self.caller_id}
            say = (f"La oficina está cerrada ahora. Le llamaremos el {due.day} a las {due.strftime('%H:%M')}." if self.lang == "es" else
                   f"The office is closed right now, so I can't put you through. Someone will call you back when we open, "
                   f"{say_time(due.strftime('%Y-%m-%dT%H:%M'))}.")
            self.outcome, self.done = "callback", True
            self._agent(say, "rule", lang=self.lang)
            return say
        self.handoff = {"reason": reason, "priority": priority, "to": to}
        self.outcome, self.done = "handoff", True
        self._agent(say, "rule", lang=self.lang)
        return say

    def next_transfer(self) -> dict | None:
        """The transfer rang out or was busy. An emergency goes on to the on-call dentist; anyone else, or an emergency
        nobody answered, gets a callback that a person sees at once. Returns the next transfer, or None."""
        h, d = self.handoff, self.clinic.data
        tried = h.setdefault("unanswered", [])
        tried.append(h["to"])
        if h["reason"] == "emergency" and d["phone_oncall"] not in tried:
            h["to"] = d["phone_oncall"]
            self._rule("transfer_unanswered", f"{tried[-1]} did not pick up", "sent to the on-call dentist")
            self._agent_text("I'm trying our on-call dentist now. Please stay on the line." if self.lang == "en" else
                             "Voy a intentar con el dentista de guardia. No cuelgue, por favor.")
            return h
        urgent = h["reason"] == "emergency"
        due = self.clinic.now if urgent else self.clinic.now + timedelta(minutes=15) if self.clinic.is_open() else self.clinic.next_open()
        phone = self.state["phone"] or self.caller_id
        self._rule("transfer_unanswered", f"{tried[-1]} did not pick up", "callback")
        self.callback = {"reason": h["reason"], "priority": h["priority"], "due": due.strftime("%Y-%m-%dT%H:%M"), "phone": phone}
        self.outcome = "callback"
        if urgent:
            self._agent_text("I couldn't reach anyone. If this is getting worse, call 911 or go to the nearest emergency room. "
                             "Our team has been alerted and will call you back as soon as possible." if self.lang == "en" else
                             "No he podido localizar a nadie. Si empeora, llame al 911 o vaya a urgencias. Nuestro equipo ya está avisado y le llamará lo antes posible.")
        else:
            self._agent_text("Nobody could pick up just now, so someone will call you back. Goodbye." if self.lang == "en" else
                             "Ahora mismo nadie puede atenderle. Le devolveremos la llamada. Adiós.")
        return None

    def _silence(self) -> str:
        self.silences += 1
        if self.silences == 1:
            return self._agent_text("Are you still there? I can help with appointments, hours or insurance.")
        self._rule("silence", "no speech on two prompts in a row", "callback")
        phone = self.state["phone"] or self.caller_id
        if phone:
            due = self.clinic.now + timedelta(minutes=15) if self.clinic.is_open() else self.clinic.next_open()
            self.callback = {"reason": "silence", "priority": "normal", "due": due.strftime("%Y-%m-%dT%H:%M"), "phone": phone}
            self.outcome = "callback"
            text = "I can't hear anything, so I'll have someone from the office call you back. Goodbye."
        else:
            self.outcome = "no action"
            text = "I can't hear anything. Please call us back when you can. Goodbye."
        self.done = True
        return self._agent_text(text)

    def _low_confidence(self, conf: float) -> str:
        self.low_conf += 1
        if self.low_conf == 1:
            return self._agent_text("Sorry, the line is a bit noisy. Could you say that again?")
        self._rule("low_confidence", f"speech recognised at {conf:.0%} confidence twice", "offered the keypad")
        self.state["keypad"] = True
        return self._agent_text("The line is quite noisy. You can also use your keypad: press 1 to book an appointment, "
                                "2 for our hours and address, or 0 to speak to the front desk.")

    def _keypad(self, d: str) -> str:
        self._tool("keypad", {"digits": d}, {"1": "book", "2": "hours and address", "0": "front desk"}.get(d, "unknown key"), ok=d in "120")
        if d == "1":
            self.state["mode"] = "book"
            return self._agent_text("Sure. Is it for a cleaning, a new patient exam, a filling or a whitening consultation?")
        if d == "2":
            if self.outcome is None:
                self.outcome = "answered"
            text = self.clinic.kb("hours") + " " + self.clinic.kb("location")
            self._agent(text, "knowledge base")
            return text
        if d == "0":
            return self._handoff("asked_for_person", "normal", "Of course. I'm transferring you to the front desk now.")
        return self._agent_text("Press 1 to book, 2 for hours and address, or 0 for the front desk.")

    def _barge_in(self, heard):
        prev = next((e for e in reversed(self.events) if e["who"] == "agent"), None)
        if not prev:
            return
        prev["interrupted"] = True
        offered = self.state["offered"]
        if heard is not None and offered and heard < len(offered):
            m = re.search(rf"[;,.]?\s*option {heard + 1}\b", prev["text"])
            prev["cut_at"] = m.start() if m else len(prev["text"])
            self.state["offered"] = offered[:heard]
            self._rule("barge_in", f"caller cut in after option {heard}", f"options {heard + 1}-{len(offered)} were not heard, so they no longer count")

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
        try:
            after = datetime.strptime(args["after"], "%Y-%m-%d") if args.get("after") else None
        except (TypeError, ValueError):
            after = None  # not a date: search from today
        part = args.get("part_of_day") if args.get("part_of_day") in ("morning", "afternoon") else None
        slots = self.clinic.find_slots(service, after, part,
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
        if self.state["service"] is None:
            return self._t_find_slots({}, action, caller)
        if isinstance(opt, int) and not isinstance(opt, bool) and 1 <= opt <= len(offered):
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
                f"with {self.clinic.provider_name(p['provider'])}{who}. " + ("Shall I move it?" if s["mode"] == "reschedule" else "Shall I book that?"))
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
        cancel = args.get("intent") == "cancel"
        self.state.update({"existing": b, "mode": "cancel" if cancel else "reschedule", "service": b["service"], "phone": phone, "name": b["patient"]})
        self._tool("lookup_booking", args, f"{b['id']}: {b['service']} on {b['start']}")
        if cancel:
            return self._cancel_readback()
        lead = (action.get("say") or "").strip()
        return self._agent_text(f"I see your {self.clinic.service_label(b['service']).lower()} on {say_time(b['start'])}. " + (lead or "When would suit you better?"))

    def _cancel_readback(self) -> str:
        b = self.state["existing"]
        text = f"I see your {self.clinic.service_label(b['service']).lower()} on {say_time(b['start'])}. Shall I cancel it?"
        if self.clinic.hours_until(b) < 24:
            fee = re.search(r"\$\d+", self.clinic.kb("cancellation"))
            text += f" Because it's less than 24 hours away, a {fee.group(0) if fee else 'late'} late-cancellation fee may apply."
        self.state["awaiting_cancel"] = True
        return self._agent_text(text)

    def _t_cancel(self, args, action, caller):
        s = self.state
        if not s["existing"]:
            return self._agent_text("Sure. What's the phone number on the appointment?")
        if not (s["awaiting_cancel"] and guard.is_yes(caller)):
            self._tool("cancel", args, "blocked: the caller has not confirmed", ok=False)
            self._rule("booking_without_confirmation", "cancel was called before the caller confirmed", "asked to confirm instead")
            return self._cancel_readback()
        b = self.clinic.cancel(s["existing"]["id"])
        self.booking, self.outcome = b, "cancelled"
        self._tool("cancel", args, f"{b['id']} cancelled in the calendar")
        lead = (action.get("say") or "").strip()
        return self._agent_text(f"Done, your appointment on {say_time(b['start'])} is cancelled. " + (lead or "Call us any time to rebook."))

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
    saved = clinic.now
    if recording.get("at"):
        clinic.now = _t(recording["at"])
    call = Call(clinic, model, recording["id"], caller_id=recording.get("from"))
    for t in recording["turns"]:
        if call.done:
            break
        call.turn(t["caller"], t.get("meta"))
    from .summary import after_call
    out = after_call(call, model)
    clinic.now = saved
    return out


def load_recordings(folder: Path = ROOT / "recordings" / "calls") -> list:
    return [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]
