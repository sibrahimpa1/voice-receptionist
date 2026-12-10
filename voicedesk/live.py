"""Live phone line: a Twilio voice webhook (TwiML <Gather input="speech">) and Claude as the model.

    pip install fastapi uvicorn anthropic
    ANTHROPIC_API_KEY=... uvicorn voicedesk.live:app --port 8000
    point a Twilio number's "A call comes in" webhook at https://<your-tunnel>/voice

Every turn goes through the same Call class as the offline demo, so the guard rules, the calendar
checks and the read-back are identical; only the model and the transport change. No Twilio SDK is
needed: the webhook reads Twilio's form post and answers with plain TwiML.

Voice handling: <Gather input="speech dtmf"> takes speech or a keypad press; Twilio's Confidence feeds
the noisy-line rule; a Gather that times out comes back without speech and counts as silence; the
caller ID (From) pre-fills the phone number; Spanish replies use a Spanish voice. When a call ends,
its outbox (calendar, CRM, SMS) is delivered in the background, or kept as a dry run without keys.
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime
from urllib.parse import parse_qs
from xml.sax.saxutils import escape

from .agent import SYSTEM, Call
from .clinic import load

try:  # optional dependency: only the live webhook needs FastAPI
    from fastapi import Request
except ImportError:  # pragma: no cover
    Request = None

ACTION_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["say", "tool", "args", "fields"],
                 "properties": {"say": {"type": "string"}, "tool": {"type": ["string", "null"]},
                                "args": {"type": "object", "additionalProperties": True},
                                "fields": {"type": "object", "additionalProperties": True}}}


class ClaudeModel:
    def __init__(self, model: str | None = None, clinic=None):
        import anthropic

        self.clinic = clinic
        self.client = anthropic.Anthropic()
        self.model = model or os.environ.get("LLM_MODEL", "claude-opus-5-5")
        self.history: list = []
        self.name = f"anthropic:{self.model}"

    def _ask(self, content: str, schema: dict | None = None) -> str:
        self.history.append({"role": "user", "content": content})
        kwargs = {"output_config": {"effort": "low", **({"format": {"type": "json_schema", "schema": schema}} if schema else {})}}
        r = self.client.beta.messages.create(model=self.model, max_tokens=16000, system=SYSTEM, messages=self.history,
                                             betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        text = "" if r.stop_reason == "refusal" else next((b.text for b in r.content if b.type == "text"), "")
        self.history.append({"role": "assistant", "content": text or "{}"})
        return text

    def next(self, state: dict, caller: str, n: int) -> dict:
        ctx = {"caller_said": caller, "now": self.clinic.now.strftime("%A %Y-%m-%d %H:%M") if self.clinic else None,
               "known": {k: state[k] for k in ("name", "phone", "service", "mode")},
               "offered_slots": state["offered"], "awaiting_confirmation": state["awaiting_confirm"],
               "awaiting_cancel_confirmation": state.get("awaiting_cancel")}
        if n == 0 and self.clinic:
            ctx["knowledge_base"] = self.clinic.data["kb"]
        try:
            return json.loads(self._ask(json.dumps(ctx), ACTION_SCHEMA) or "{}")
        except json.JSONDecodeError:
            return {"say": "Sorry, could you say that again?", "tool": None, "args": {}, "fields": {}}

    def summary(self, call) -> str:
        return self._ask("Write a one-sentence summary of this call for the CRM. Plain text.")


def twiml(say: str, gather: bool = True, dial: str | None = None, hangup: bool = False, lang: str = "en") -> str:
    voice = 'voice="Polly.Lupe" language="es-US"' if lang == "es" else 'voice="Polly.Joanna"'
    parts = ['<?xml version="1.0" encoding="UTF-8"?><Response>']
    if gather:
        parts.append(f'<Gather input="speech dtmf" numDigits="1" action="/turn" method="POST" speechTimeout="auto" timeout="5" '
                     f'language="{"es-US" if lang == "es" else "en-US"}"><Say {voice}>{escape(say)}</Say></Gather>')
        parts.append('<Redirect method="POST">/turn</Redirect>')
    else:
        parts.append(f"<Say {voice}>{escape(say)}</Say>")
        if dial:
            parts.append(f"<Dial>{escape(dial)}</Dial>")
        if hangup:
            parts.append("<Hangup/>")
    parts.append("</Response>")
    return "".join(parts)


def make_app(model_factory=None, clinic=None, clock=None, deliver_outbox: bool = True, service=None):
    """service: a voicedesk.service.Service; when given, every finished call is stored there (calls list,
    callback queue, hand-off alerts, outgoing webhooks), the same way the demo stores its calls."""
    from fastapi import FastAPI
    from fastapi.responses import Response

    from .integrations import deliver, outbox
    from .summary import after_call

    app = FastAPI(title="Voice receptionist (Twilio webhook)")
    clinic = clinic or load()
    clock = clock or datetime.now
    sessions: dict = {}
    finished: dict = {}
    factory = model_factory or (lambda sid: ClaudeModel(clinic=clinic))

    async def form(request: Request) -> dict:
        body = (await request.body()).decode()
        return {k: v[0] for k, v in parse_qs(body).items()}

    def xml(s: str) -> Response:
        return Response(content=s, media_type="application/xml")

    def finish(call):
        result = after_call(call, call.model)
        result["outbox"] = outbox(result, clinic.data)
        finished[call.id] = result
        if service is not None:
            service.record_call(result, clinic.data["location"], "live")
            service.jobs.run_due()
        if deliver_outbox:
            threading.Thread(target=lambda: result.update(outbox=[deliver(e) for e in result["outbox"]]), daemon=True).start()

    @app.post("/voice")
    async def voice(request: Request):
        f = await form(request)
        sid = f.get("CallSid", "local")
        clinic.now = clock()
        sessions[sid] = Call(clinic, factory(sid), sid, caller_id=f.get("From"))
        return xml(twiml(f"Thanks for calling {clinic.data['name'].split(' (')[0]}. How can I help you today?"))

    @app.post("/turn")
    async def turn(request: Request):
        f = await form(request)
        sid = f.get("CallSid", "local")
        call = sessions.get(sid) or sessions.setdefault(sid, Call(clinic, factory(sid), sid, caller_id=f.get("From")))
        clinic.now = clock()
        speech, digits = f.get("SpeechResult", "").strip(), f.get("Digits", "").strip()
        meta = {}
        if digits:
            meta["digits"] = digits
        elif not speech:
            meta["silence"] = True
        elif f.get("Confidence"):
            meta["confidence"] = float(f["Confidence"])
        reply = call.turn(speech, meta)
        if call.done:
            finish(call)
        if call.handoff:
            return xml(twiml(reply, gather=False, dial=call.handoff["to"], lang=call.lang))
        if call.done:
            return xml(twiml(reply, gather=False, hangup=True, lang=call.lang))
        return xml(twiml(reply, lang=call.lang))

    @app.get("/calls/{sid}")
    def show(sid: str):
        if sid in finished:
            r = finished[sid]
            return {k: r[k] for k in ("outcome", "handoff", "booking", "callback", "events", "summary", "outbox")}
        c = sessions[sid]
        return {"outcome": c.outcome, "handoff": c.handoff, "booking": c.booking, "callback": c.callback, "events": c.events}

    return app


app = make_app() if os.environ.get("VOICEDESK_LIVE") == "1" else None
