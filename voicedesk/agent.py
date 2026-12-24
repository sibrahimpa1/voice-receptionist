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
- an appointment is only heard, moved or cancelled by someone who proved who they are (identity.py);
- voice-specific: silence twice ends in a callback, a noisy line falls back to the keypad, a caller who
  cuts in while options are read only "heard" the options read before the cut, Spanish speakers go to
  the bilingual line.
"""
from __future__ import annotations

import hmac
import json
import logging
import secrets
import random
import re
import time
import zlib
from datetime import datetime, timedelta
from pathlib import Path

from . import flow as F
from . import guard
from . import identity as ID
from .clinic import ROOT, Clinic, _t, normalize_phone, say_time

log = logging.getLogger("voice.call")
TOOLS = ("find_slots", "choose", "book", "lookup_booking", "cancel", "answer", "end_call")

SYSTEM = """You are the phone receptionist of a dental practice. Reply with JSON only:
{"say": "...", "tool": null | "find_slots" | "choose" | "book" | "lookup_booking" | "cancel" | "answer" | "end_call",
 "args": {...}, "fields": {"name": ..., "phone": ..., "service": ...}}
find_slots args: service (cleaning|new_patient|filling|whitening), part_of_day (morning|afternoon), after (YYYY-MM-DD), at (HH:MM).
choose args: option (1-3). lookup_booking args: phone, intent (reschedule|cancel). cancel args: none.
answer args: section (hours|location|insurance|new_patients|cancellation|prices|emergencies).
Keep "say" short and warm, as spoken. Never give medical advice."""


class ReplayModel:
    """Scripted model outputs, one per caller turn, so the demo and CI need no API key."""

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
    def __init__(self, clinic: Clinic, model, call_id: str = "call", caller_id: str | None = None, flow: dict | None = None,
                 send_code=None, gate=None, always_code: bool = False):
        """flow: the published call flow, fixed for the whole call. send_code(phone, code) texts a code and returns True when it
        went out. gate: remembers failed identity checks across calls (Service)."""
        self.flow = flow or F.default({clinic.data["location"]: clinic.data})
        self.send_code, self.gate, self.always_code = send_code, gate, always_code
        self.verify, self.level, self.path = None, 0, []
        self.clinic, self.model, self.id = clinic, model, call_id
        self.caller_id = normalize_phone(caller_id or "")
        self.state = {"name": None, "phone": self.caller_id, "service": None, "offered": [], "chosen": None,
                      "awaiting_confirm": False, "awaiting_cancel": False, "mode": "book", "existing": None, "keypad": False}
        self.events: list = []
        self.outcome, self.handoff, self.booking, self.callback = None, None, None, None
        self.changes = []  # every change made to the calendar in this call, in order: {"outcome", "booking"}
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
        self.silences = 0  # only pauses in a row count
        if meta.get("digits"):
            d = str(meta["digits"])
            return self._identity(d) if self.verify and len(d) > 1 else self._keypad(d)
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
        self.low_conf = 0
        own = F.match(self.flow, caller)
        if own:
            self._rule(own, f"caller's words matched the route “{F.name(self.flow, own)}”", "handoff")
            return self._handoff(own, "normal", "I'll put you through to the right person for that.")
        pre = guard.precheck(caller)
        if pre:
            self._rule(pre["rule"], "caller's words matched the rule before the model ran", "handoff" if pre["handoff"] else "fixed reply")
            if pre["handoff"]:
                return self._handoff(pre["rule"], pre["priority"], pre["say"])
            self._agent(pre["say"], "rule")
            return pre["say"]
        if self.verify:
            return self._identity(caller)
        if guard.is_no(caller):  # a later yes is about something else
            self.state.update({"awaiting_confirm": False, "awaiting_cancel": False})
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
        route = F.resolve(self.flow, reason, d["location"], d, self.clinic.now)["path"]
        self.path = [s for s in route if s["state"] == "rings"]
        first = self.path.pop(0) if self.path else None
        if reason == "emergency" and first is None:  # a published flow can't get here; if one ever does, the on-call dentist still rings
            first = {"to": "oncall", "number": d["phone_oncall"], "ring": 30}
        opened = self.clinic.is_open()
        if not opened or first is None:
            if reason == "emergency":
                self._rule("after_hours", "the practice is closed", "urgent call sent to the on-call dentist")
                if say == guard.EMERGENCY_SAY:
                    say = ("That needs to be seen urgently. We're closed right now, so I'm connecting you to our on-call dentist. "
                           "If the swelling affects your breathing or swallowing, please hang up and call 911.")
                return self._transfer(first, reason, "urgent", say, after_hours=True)
            if first:
                return self._transfer(first, reason, priority, say, after_hours=True)
            due = self.clinic.now + timedelta(minutes=15) if opened else self.clinic.next_open()
            if opened:
                self._rule("nobody_there", "nobody is at that desk right now", "callback in 15 minutes")
            else:
                self._rule("after_hours", "the practice is closed, nobody can take a transfer", "callback at the next opening")
            self.callback = {"reason": reason, "priority": priority, "due": due.strftime("%Y-%m-%dT%H:%M"),
                             "phone": self.state["phone"] or self.caller_id}
            say = ("Nobody can take that right now, so someone will call you back shortly." if opened and self.lang != "es" else
                   "Ahora mismo no hay nadie disponible. Le llamaremos enseguida." if opened else
                   f"La oficina está cerrada ahora. Le llamaremos el {due.day} a las {due.strftime('%H:%M')}." if self.lang == "es" else
                   f"The office is closed right now, so I can't put you through. Someone will call you back when we open, "
                   f"{say_time(due.strftime('%Y-%m-%dT%H:%M'))}.")
            self.outcome, self.done = "callback", True
            self._agent(say, "rule", lang=self.lang)
            return say
        return self._transfer(first, reason, priority, say)

    def _transfer(self, step: dict, reason: str, priority: str, say: str, **extra) -> str:
        self.handoff = {"reason": reason, "priority": priority, "to": step["number"], "ring": step["ring"], **extra}
        self.outcome, self.done = "handoff", True
        self._agent(say, "rule", lang=self.lang)
        return say

    def next_transfer(self) -> dict | None:
        """The transfer rang out or was busy: on to the next staffed phone on this caller's route. When there is none left,
        a callback that a person sees at once. Returns the next transfer, or None."""
        h = self.handoff
        tried = h.setdefault("unanswered", [])
        tried.append(h["to"])
        self.path = [s for s in self.path if s["number"] not in tried]
        if self.path:
            s = self.path.pop(0)
            h.update({"to": s["number"], "ring": s["ring"]})
            who = self.flow["destinations"].get(s["to"], {}).get("name", s["to"])
            self._rule("transfer_unanswered", f"{tried[-1]} did not pick up", f"sent on to: {who}")
            self._agent_text("Nobody picked up there, so I'm trying someone else. Please stay on the line." if self.lang == "en" else
                             "No contestan. Voy a intentar con otra persona. No cuelgue, por favor.")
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
        if any(s["state"] == "rings" for s in F.resolve(self.flow, "silence", self.clinic.data["location"], self.clinic.data, self.clinic.now)["path"]):
            return self._handoff("silence", "normal", "I can't hear anything, so I'm putting you through to the office.")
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
        self._tool("keypad", {"digits": d}, {"1": "book", "2": "hours and address", "0": "front desk"}.get(d, "unknown key"), ok=d in ("1", "2", "0"))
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
        s = self.state
        if s["mode"] != "book":  # moving or cancelling: name, number and visit come from the visit itself
            return
        before = {k: s[k] for k in ("name", "phone", "service")}
        self._take(f)
        if s["service"] != before["service"]:
            s.update({"offered": [], "chosen": None, "awaiting_confirm": False})  # those times were for another visit
        elif (s["name"], s["phone"]) != (before["name"], before["phone"]):
            s["awaiting_confirm"] = False  # read back again with what they just said

    def _take(self, f: dict):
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
        self.state.update({"offered": slots, "chosen": None, "awaiting_confirm": False})
        if not slots:
            return "I'm sorry, I don't see anything open in the next two weeks. Shall I have the office call you back?"
        parts = [f"{say_time(s['start'])} with {self.clinic.provider_name(s['provider'])}" for s in slots]
        return "I have " + "; ".join(f"option {i + 1}, {p}" for i, p in enumerate(parts)) + ". Which one works best?"

    def _t_find_slots(self, args, action, caller):
        s = self.state
        if s["mode"] == "cancel" and s["existing"]:
            if args.get("service") in self.clinic.data["services"] and args["service"] != s["existing"]["service"]:  # it stays, and they want another visit
                s.update({"mode": "book", "existing": None, "awaiting_cancel": False})
            else:  # they asked for other times instead of cancelling
                s.update({"mode": "reschedule", "awaiting_cancel": False})
        service = s["existing"]["service"] if s["existing"] else args.get("service") or s["service"]
        if service not in self.clinic.data["services"]:
            self._rule("unknown_service", f"'{service}'", "asked again")
            self._agent("Is this for a cleaning, a new patient exam, a filling or a whitening consultation?", "rule")
            return self.events[-1]["text"]
        self.state["service"] = service
        try:
            after = datetime.strptime(args["after"], "%Y-%m-%d") if args.get("after") else None
        except (TypeError, ValueError):
            after = None  # not a date: search from today
        try:  # a time of day someone asked for: search from there on, so it comes first when it is free
            hm = datetime.strptime(args["at"], "%H:%M").time() if args.get("at") else None
            after = datetime.combine((after or self.clinic.now).date(), hm) - timedelta(minutes=30) if hm else after
        except (TypeError, ValueError):
            pass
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
        if self.state["service"] is None or not offered:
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
        if not s["chosen"] and not s["offered"]:
            if s["service"] and not self.changes:
                return self._t_find_slots({}, {}, caller)
            if self.changes and self.changes[-1]["outcome"] != "cancelled":  # a second yes to a visit that is already booked
                return self._agent_text(f"You're all set for {say_time(self.booking['start'])}. Is there anything else?")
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
            slots = self.clinic.find_slots(s["service"], ignore=(s["existing"] or {}).get("id"))
            return self._agent_text("Sorry, that slot was just taken. " + self._offer(slots))
        self._changed("rescheduled" if s["mode"] == "reschedule" else "booked", b)
        self._tool("book", args, f"{b['id']} saved in the calendar")
        lead = (action.get("say") or "").strip()
        text = f"You're all set for {say_time(b['start'])}. " + (lead or "We'll text you a reminder the day before.")
        self._agent(text, "rule + model")
        return text

    def _changed(self, outcome: str, b: dict):
        """The calendar was changed. The call goes on from a clean slate, so another request can't act on this visit's details."""
        self.booking, self.outcome = b, outcome
        self.changes.append({"outcome": outcome, "booking": dict(b)})
        self.state.update({"offered": [], "chosen": None, "awaiting_confirm": False, "awaiting_cancel": False, "existing": None, "mode": "book"})

    def _agent_text(self, text: str) -> str:
        self._agent(text, "rule")
        return text

    def _t_lookup_booking(self, args, action, caller):
        """Nothing is looked up out loud here: first the caller has to prove who they are."""
        phone = normalize_phone(str(args.get("phone") or self.state["phone"] or ""))
        if not phone:
            return self._agent_text("Sure. What's the phone number on the appointment?")
        self.verify = {"phone": phone, "intent": args.get("intent"), "lead": (action.get("say") or "").strip(), "tries": 0, "step": "dob"}
        self.level = 1 if phone == self.caller_id else 0
        if self.gate and self.gate.identity_blocked(phone):
            return self._identity_failed("too many failed checks on this number today")
        self._tool("identity", {"level": self.level}, "asked for the date of birth")
        return self._agent_text("Before I open the appointment, what's the patient's date of birth?")

    # ---------- identity ----------
    def _hide(self, what: str):
        """The answer itself is not kept: the stored transcript says only that it was given."""
        ev = next(e for e in reversed(self.events) if e["who"] == "caller")
        ev.update({"text": f"[{what}]", "hidden": True})
        ev.pop("digits", None)

    def _identity(self, caller: str) -> str:
        v = self.verify
        if v["step"] == "code":
            return self._identity_code(caller)
        dob = ID.parse_dob(caller, self.clinic.now.date())
        phone = normalize_phone(m.group(0)) if (m := re.search(r"\+?\d[\d\s().-]{8,}\d", caller)) and not dob else None
        if phone:  # they corrected the number instead
            v["phone"], self.level = phone, 1 if phone == self.caller_id else 0
            return self._agent_text("Thanks. And the patient's date of birth?")
        if not dob:
            return self._identity_miss("no date of birth heard", "I need the date of birth to open the appointment. You can say it like March 4th, 1988.", count=False)
        self._hide("date of birth")
        b = self.clinic.find_booking(v["phone"], dob)
        need = ID.needed(self.caller_id, v["phone"], (b or {}).get("dob"), self.always_code)
        if b is None or (not b.get("dob") and self.caller_id != v["phone"]):  # no date on file: don't tell a stranger there is a visit
            return self._identity_miss("number and date of birth don't match a visit",
                                       "I can't match that number and date of birth to a visit. Could you say the date of birth again, or the number you booked with?")
        self.level = max(self.level, 2) if b.get("dob") else self.level
        v["booking"] = b["id"]
        if need == 2:
            return self._identity_passed("number and date of birth match")
        v["code"], v["sent"] = f"{self.new_code():06d}", self.clinic.now
        if not (self.send_code and self.send_code(v["phone"], v["code"])):
            return self._identity_failed("a code was needed and could not be texted")
        v["step"] = "code"
        if self.caller_id == v["phone"]:
            self._tool("identity", {"level": self.level}, "date of birth alone isn't enough here: code texted to the number on the visit")
            return self._agent_text("Thanks. I've just texted a six-digit code to this phone. Please read it to me, or type it in.")
        self._tool("identity", {"level": self.level}, "calling from another phone: code texted to the number on the visit")
        return self._agent_text("You're calling from a different phone, so I've texted a six-digit code to the number on the appointment. Please read it to me, or type it in.")

    @staticmethod
    def new_code() -> int:
        return secrets.randbelow(1_000_000)

    def _identity_code(self, caller: str) -> str:
        v = self.verify
        code = ID.parse_code(caller)
        if not code:
            return self._identity_miss("no code heard", "I need the six digits from the text message. You can also type them in.", count=False)
        self._hide("code")
        if (self.clinic.now - v["sent"]).total_seconds() > ID.CODE_SECONDS:
            return self._identity_failed("the code had expired")
        if not hmac.compare_digest(code, v["code"]):
            return self._identity_miss("wrong code", "That's not the code I sent. Please try once more.")
        self.level = 3
        return self._identity_passed("texted code confirmed")

    def _identity_miss(self, why: str, say: str, count: bool = True) -> str:
        v = self.verify
        v["tries"] += 1
        self._tool("identity", {"level": self.level}, why, ok=False)
        if count and self.gate:
            self.gate.identity_missed(v["phone"], self.id)
        if v["tries"] >= ID.TRIES:
            return self._identity_failed(f"{ID.TRIES} tries without a match")
        return self._agent_text(say)

    def _identity_failed(self, why: str) -> str:
        self.verify = None
        self._rule("identity_failed", why, "nothing disclosed, handoff")
        return self._handoff("identity_failed", "normal", "I can't open that appointment myself, so I'm putting you through to someone who can check.")

    def _identity_passed(self, how: str) -> str:
        v, self.verify = self.verify, None
        self._tool("identity", {"level": self.level}, how)
        b = next(x for x in self.clinic.bookings if x["id"] == v["booking"])
        return self._open_visit(b, v["phone"], v["intent"] == "cancel", v["lead"])

    def _open_visit(self, b: dict, phone: str, cancel: bool, lead: str) -> str:
        args = {"phone": phone}
        self.state.update({"existing": b, "mode": "cancel" if cancel else "reschedule", "service": b["service"], "phone": phone, "name": b["patient"]})
        self._tool("lookup_booking", args, f"{b['id']}: {b['service']} on {b['start']}")
        if cancel:
            return self._cancel_readback()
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
        if not s["existing"] and self.changes and self.changes[-1]["outcome"] == "cancelled":
            return self._agent_text(f"Your appointment on {say_time(self.booking['start'])} is cancelled. Is there anything else?")
        if not s["existing"]:
            return self._agent_text("Sure. What's the phone number on the appointment?")
        if not (s["awaiting_cancel"] and guard.is_yes(caller)):
            self._tool("cancel", args, "blocked: the caller has not confirmed", ok=False)
            self._rule("booking_without_confirmation", "cancel was called before the caller confirmed", "asked to confirm instead")
            return self._cancel_readback()
        b = self.clinic.cancel(s["existing"]["id"])
        self._changed("cancelled", b)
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
    call = Call(clinic, model, recording["id"], caller_id=recording.get("from"), send_code=lambda phone, code: True)
    if recording.get("code"):
        call.new_code = lambda: int(recording["code"])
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
