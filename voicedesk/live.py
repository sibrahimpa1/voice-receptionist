"""Live phone line: a Twilio voice webhook (TwiML <Gather input="speech">) and Claude as the model.

    pip install fastapi uvicorn anthropic
    ANTHROPIC_API_KEY=... uvicorn voicedesk.live:app --port 8000
    point a Twilio number's "A call comes in" webhook at https://<your-tunnel>/voice

Every turn goes through the same Call class as the offline demo, so the guard rules, the calendar
checks and the read-back are identical; only the model and the transport change. No Twilio SDK is
needed: the webhook reads Twilio's form post and answers with plain TwiML.
"""
from __future__ import annotations

import json
import os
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
    def __init__(self, model: str | None = None):
        import anthropic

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
        ctx = {"caller_said": caller, "known": {k: state[k] for k in ("name", "phone", "service", "mode")},
               "offered_slots": state["offered"], "awaiting_confirmation": state["awaiting_confirm"]}
        try:
            return json.loads(self._ask(json.dumps(ctx), ACTION_SCHEMA) or "{}")
        except json.JSONDecodeError:
            return {"say": "Sorry, could you say that again?", "tool": None, "args": {}, "fields": {}}

    def summary(self, call) -> str:
        return self._ask("Write a one-sentence summary of this call for the CRM. Plain text.")


def twiml(say: str, gather: bool = True, dial: str | None = None, hangup: bool = False) -> str:
    voice = 'voice="Polly.Joanna"'
    parts = ['<?xml version="1.0" encoding="UTF-8"?><Response>']
    if gather:
        parts.append(f'<Gather input="speech" action="/turn" method="POST" speechTimeout="auto" language="en-US"><Say {voice}>{escape(say)}</Say></Gather>')
        parts.append(f'<Say {voice}>Are you still there?</Say><Redirect method="POST">/turn</Redirect>')
    else:
        parts.append(f"<Say {voice}>{escape(say)}</Say>")
        if dial:
            parts.append(f"<Dial>{escape(dial)}</Dial>")
        if hangup:
            parts.append("<Hangup/>")
    parts.append("</Response>")
    return "".join(parts)


def make_app(model_factory=None, clinic=None):
    from fastapi import FastAPI
    from fastapi.responses import Response

    app = FastAPI(title="Voice receptionist (Twilio webhook)")
    clinic = clinic or load()
    sessions: dict = {}
    factory = model_factory or (lambda sid: ClaudeModel())

    async def form(request: Request) -> dict:
        body = (await request.body()).decode()
        return {k: v[0] for k, v in parse_qs(body).items()}

    def xml(s: str) -> Response:
        return Response(content=s, media_type="application/xml")

    @app.post("/voice")
    async def voice(request: Request):
        f = await form(request)
        sessions[f.get("CallSid", "local")] = Call(clinic, factory(f.get("CallSid", "local")), f.get("CallSid", "local"))
        return xml(twiml("Thanks for calling Maple Street Dental. How can I help you today?"))

    @app.post("/turn")
    async def turn(request: Request):
        f = await form(request)
        sid = f.get("CallSid", "local")
        call = sessions.get(sid) or sessions.setdefault(sid, Call(clinic, factory(sid), sid))
        speech = f.get("SpeechResult", "").strip()
        if not speech:
            return xml(twiml("Sorry, I didn't hear anything. How can I help?"))
        reply = call.turn(speech)
        if call.handoff:
            return xml(twiml(reply, gather=False, dial=call.handoff["to"]))
        if call.done:
            return xml(twiml(reply, gather=False, hangup=True))
        return xml(twiml(reply))

    @app.get("/calls/{sid}")
    def show(sid: str):
        c = sessions[sid]
        return {"outcome": c.outcome, "handoff": c.handoff, "booking": c.booking, "events": c.events}

    return app


app = make_app() if os.environ.get("VOICEDESK_LIVE") == "1" else None
