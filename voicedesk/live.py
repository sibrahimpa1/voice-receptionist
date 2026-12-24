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
Point the number's status callback at /status, and set PUBLIC_URL to the address Twilio calls.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from .agent import SYSTEM, Call
from .clinic import load, local_time

log = logging.getLogger("voice.line")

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
        # Twilio gives up on a webhook after 15 seconds, so the model gets less; a miss is handled in Call._model_down
        self.client = anthropic.Anthropic(timeout=float(os.environ.get("LLM_TIMEOUT", "8")), max_retries=0)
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


def twiml(say: str, gather: bool = True, dial: str | None = None, hangup: bool = False, lang: str = "en", ring: int = 25, digits: int = 1) -> str:
    voice = 'voice="Polly.Lupe" language="es-US"' if lang == "es" else 'voice="Polly.Joanna"'
    parts = ['<?xml version="1.0" encoding="UTF-8"?><Response>']
    if gather:
        parts.append(f'<Gather input="speech dtmf" numDigits="{digits}" action="/turn" method="POST" speechTimeout="auto" timeout="5" '
                     f'language="{"es-US" if lang == "es" else "en-US"}"><Say {voice}>{escape(say)}</Say></Gather>')
        parts.append('<Redirect method="POST">/turn</Redirect>')
    else:
        parts.append(f"<Say {voice}>{escape(say)}</Say>")
        if dial:
            parts.append(f'<Dial action="/transfer" method="POST" timeout="{ring}">{escape(dial)}</Dial>')
        if hangup:
            parts.append("<Hangup/>")
    parts.append("</Response>")
    return "".join(parts)


class Session:
    """One call in progress. Its lock keeps two webhooks for the same call from running at once."""

    def __init__(self, call, at):
        self.call, self.at, self.lock = call, at, threading.Lock()
        self.last = (None, None)  # Twilio's token for the last request, and what we answered
        self.recorded = False


MAX_SESSIONS, SESSION_SECONDS = 500, 2 * 3600


def make_app(model_factory=None, clinic=None, clock=None, deliver_outbox: bool = True, service=None, auth_token=None, demo=None):
    """service: a voicedesk.service.Service; when given, every finished call is stored there (calls list,
    callback queue, hand-off alerts, outgoing webhooks), the same way the demo stores its calls.

    Every request must carry Twilio's signature (auth_token, or TWILIO_AUTH_TOKEN). Only with VOICE_AUTH=demo, and no
    token, does the line accept unsigned requests, for trying it out locally."""
    from fastapi import FastAPI, HTTPException
    from fastapi.concurrency import run_in_threadpool
    from fastapi.responses import Response

    from .delivery import Courier, e164, request, token as keys_for
    from .integrations import outbox
    from .platform.store import Store
    from .platform.shield import Shield
    from .providers import form as parse_form
    from .providers import public_url, verify
    from .summary import after_call

    demo = os.environ.get("VOICE_AUTH") == "demo" if demo is None else demo
    token = auth_token or os.environ.get("TWILIO_AUTH_TOKEN")
    app = FastAPI(title="Voice receptionist (Twilio webhook)", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(Shield, max_body=64 * 1024)
    clinic = clinic or (service.clinic if service else load())
    clock = clock or (lambda: local_time(datetime.now(timezone.utc), clinic.data["timezone"]))  # the practice's clock, not the server's
    sessions: dict = {}
    door = threading.Lock()
    finished: dict = {}
    factory = model_factory or (lambda sid: ClaudeModel(clinic=clinic))

    async def signed(request: Request) -> dict:
        body = await request.body()
        if token or not demo:
            url = public_url(str(request.url), os.environ.get("PUBLIC_URL"))
            if not verify("twilio", token or "", dict(request.headers), body, url):
                log.warning("unsigned request refused", extra={"ctx": {"path": request.url.path}})
                raise HTTPException(403, "Bad signature.")
        f = parse_form(body)
        if not f.get("CallSid") or len(f["CallSid"]) > 64:
            raise HTTPException(422, "CallSid is missing.")
        f["_token"] = request.headers.get("i-twilio-idempotency-token")
        return f

    def xml(s: str) -> Response:
        return Response(content=s, media_type="application/xml")

    def text_code(phone, code):
        """Straight out, not through the queue: the caller is waiting. False (no keys, or Twilio refused) hands the call to a person."""
        if not keys_for("Twilio SMS"):
            return False
        try:
            return request("Twilio SMS", "POST", "https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Messages.json", {
                "To": e164(phone), "From": "{TWILIO_NUMBER}", "Body": f"{code} is your code for {clinic.data['name'].split(' (')[0]}. Only read it out if you called us."}, 5)[0] < 300
        except OSError:
            return False

    def send_all(result):
        courier, out = Courier(Store()), []
        for i, e in enumerate(result["outbox"]):
            try:
                out.append(courier.send(e, f"outbox:{result['id']}:{i}", seq=i))
            except Exception as exc:  # noqa: BLE001 - one system being down doesn't stop the others
                out.append({**e, "status": f"failed: {exc}"})
        result["outbox"] = out

    def open_session(f: dict) -> Session:
        sid, now = f["CallSid"], time.monotonic()
        with door:
            for k in [k for k, s in sessions.items() if now - s.at > SESSION_SECONDS]:
                del sessions[k]
            if sid not in sessions:
                while len(sessions) >= MAX_SESSIONS:  # the oldest finished call goes first
                    del sessions[min(sessions, key=lambda k: (not sessions[k].recorded, sessions[k].at))]
                sessions[sid] = Session(Call(clinic, factory(sid), sid, caller_id=f.get("From"), send_code=text_code, gate=service,
                                             flow=service.flow() if service else None,
                                             always_code=bool(service and int(service.s.setting("identity_always_code")))), now)
            sessions[sid].at = now
            return sessions[sid]

    def finish(s: Session):
        if s.recorded:
            return
        call = s.call
        try:
            result = after_call(call, call.model)
        except Exception as exc:  # noqa: BLE001 - no summary from the model: the call is stored with the one code writes
            log.warning("summary failed", extra={"ctx": {"call": call.id, "error": type(exc).__name__}})
            result = after_call(call, None)
        result["outbox"] = outbox(result, clinic.data)
        s.recorded = True
        finished[call.id] = result
        while len(finished) > MAX_SESSIONS:
            del finished[next(iter(finished))]
        if service is not None:
            try:
                service.record_call(result, clinic.data["location"], "live")
                if deliver_outbox:
                    service.queue_outbox(result["outbox"])
            except Exception as exc:  # noqa: BLE001 - the caller still gets put through; the status callback stores the call again
                s.recorded = False
                log.error("call not stored", extra={"ctx": {"call": call.id, "error": type(exc).__name__}})
                return
            if deliver_outbox:  # several requests to other systems: the caller, still on the line, doesn't wait for them
                threading.Thread(target=service.jobs.run_due, daemon=True).start()
            else:
                service.jobs.run_due()
        elif deliver_outbox:  # no database: sent once, with no second try
            threading.Thread(target=send_all, args=(result,), daemon=True).start()

    def answer(call, reply: str) -> str:
        if call.handoff and call.outcome == "handoff":
            return twiml(reply, gather=False, dial=call.handoff["to"], lang=call.lang, ring=call.handoff.get("ring", 25))
        if call.done:
            return twiml(reply, gather=False, hangup=True, lang=call.lang)
        return twiml(reply, lang=call.lang, digits={"code": 6, "dob": 8}.get((call.verify or {}).get("step"), 1))

    def once(f: dict, work) -> str:
        """Twilio repeats a request it got no answer to. The repeat gets the same answer and the turn does not run twice."""
        s = open_session(f)
        with s.lock:
            clinic.now = clock()
            if f["_token"] and s.last[0] == f["_token"]:
                return s.last[1]
            out = work(s)
            s.last = (f["_token"], out)
            return out

    @app.post("/voice")
    async def voice(request: Request):
        f = await signed(request)
        hello = f"Thanks for calling {clinic.data['name'].split(' (')[0]}. This is the automated assistant. How can I help you today?"
        return xml(await run_in_threadpool(once, f, lambda s: twiml(hello)))

    @app.post("/turn")
    async def turn(request: Request):
        f = await signed(request)

        def work(s):
            call = s.call
            if call.done:  # a late request for a call that already ended changes nothing
                return twiml("Goodbye.", gather=False, hangup=True, lang=call.lang)
            speech, digits = f.get("SpeechResult", "").strip()[:2000], f.get("Digits", "").strip()[:8]
            meta = {}
            if digits:
                meta["digits"] = digits
            elif not speech:
                meta["silence"] = True
            else:
                try:
                    meta["confidence"] = float(f["Confidence"])
                except (KeyError, ValueError):
                    pass
            reply = call.turn(speech, meta)
            if call.done:
                finish(s)
            return answer(call, reply)
        return xml(await run_in_threadpool(once, f, work))

    @app.post("/transfer")
    async def transfer(request: Request):
        """Twilio reports how the transfer ended. If nobody picked up, the caller is not dropped."""
        f = await signed(request)

        def work(s):
            call = s.call
            if not call.handoff or call.outcome != "handoff" or f.get("DialCallStatus") in ("completed", "answered"):
                return twiml_end()
            again = call.next_transfer()
            text = call.events[-1]["text"]
            if again:
                return twiml(text, gather=False, dial=again["to"], lang=call.lang, ring=again.get("ring", 25))
            if service is not None:
                service.transfer_missed(call.id, call.callback, call.events)
                service.jobs.run_due()
            return twiml(text, gather=False, hangup=True, lang=call.lang)
        return xml(await run_in_threadpool(once, f, work))

    @app.post("/status")
    async def status(request: Request):
        """The number's status callback. A caller who hangs up halfway still leaves a record."""
        f = await signed(request)

        def work():
            s = sessions.get(f["CallSid"])
            if s and f.get("CallStatus") in ("completed", "busy", "no-answer", "failed", "canceled"):
                with s.lock:
                    s.call.done = True
                    s.call.outcome = s.call.outcome or "no action"
                    finish(s)
        await run_in_threadpool(work)
        return Response(status_code=204)

    @app.get("/healthz")
    def alive():
        return {"ok": True}

    if demo:  # transcripts are patient data: outside the demo they are read through the operations API, with a key
        @app.get("/calls/{sid}")
        def show(sid: str):
            if sid in finished:
                r = finished[sid]
                return {k: r[k] for k in ("outcome", "handoff", "booking", "callback", "events", "summary", "outbox")}
            if sid not in sessions:
                raise HTTPException(404, "Not found.")
            c = sessions[sid].call
            return {"outcome": c.outcome, "handoff": c.handoff, "booking": c.booking, "callback": c.callback, "events": c.events}

    return app


def twiml_end() -> str:
    return '<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>'


def _live():
    import sys

    from .platform import logs
    from .platform.store import Store
    from .service import Service
    logs.setup(stream=sys.stdout)
    return make_app(service=Service(Store(os.environ.get("VOICE_DB", "var/voice.db"))))


app = _live() if os.environ.get("VOICEDESK_LIVE") == "1" else None
