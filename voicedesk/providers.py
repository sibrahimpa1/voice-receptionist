"""One agent, three voice platforms. Twilio, Vapi and Retell each post call events in their own shape
and sign them their own way; this module checks the signature and turns every event into one
shape the agent understands, and builds the outbound-call request each platform expects.

Switching platform is a setting, not a rewrite: the turn engine, the rules and the evals never see
which platform carried the call.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import urllib.parse

KINDS = ("started", "speech", "keypad", "ended", "tool_call")


def event(provider, call_id, kind, **kw) -> dict:
    assert kind in KINDS, kind
    return {"provider": provider, "call_id": call_id, "kind": kind, "text": kw.get("text"), "confidence": kw.get("confidence"),
            "digits": kw.get("digits"), "status": kw.get("status"), "seconds": kw.get("seconds"), "tool": kw.get("tool"),
            "args": kw.get("args"), "frm": kw.get("frm"), "to": kw.get("to")}


# ---------- signatures ----------
def twilio_signature(token: str, url: str, params: dict) -> str:
    """X-Twilio-Signature: HMAC-SHA1 over the full URL plus every POST parameter sorted by name, base64."""
    s = url + "".join(k + params[k] for k in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), s.encode(), hashlib.sha1).digest()).decode()


def body_signature(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def form(body: bytes) -> dict:
    """Twilio's form post. Blank fields are kept: they are part of what Twilio signs."""
    return dict(urllib.parse.parse_qsl(body.decode("utf-8", "replace"), keep_blank_values=True))


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), (b or "").encode("utf-8", "replace"))  # bytes: a non-ASCII header is a mismatch, not a crash


def public_url(seen: str, base: str | None) -> str:
    """The URL the platform signed. Behind a proxy the app sees http://internal, so the public base is configured."""
    if not base:
        return seen
    u = urllib.parse.urlsplit(seen)
    return base.rstrip("/") + u.path + (f"?{u.query}" if u.query else "")


def verify(provider: str, secret: str, headers: dict, body: bytes, url: str = "") -> bool:
    if provider not in ("twilio", "vapi", "retell"):
        raise KeyError(provider)
    if not secret:  # no secret configured means nobody can sign
        return False
    h = {k.lower(): v for k, v in headers.items()}
    if provider == "twilio":
        return _same(twilio_signature(secret, url, form(body)), h.get("x-twilio-signature", ""))
    if provider == "vapi":
        return _same(secret, h.get("x-vapi-secret", ""))           # the server URL secret set on the assistant
    return _same(body_signature(secret, body), h.get("x-retell-signature", ""))


# ---------- inbound events ----------
def normalize(provider: str, body: bytes) -> list:
    if provider == "twilio":
        p = form(body)
        sid, st = p["CallSid"], p.get("CallStatus", "")
        if p.get("SpeechResult"):
            return [event("twilio", sid, "speech", text=p["SpeechResult"], confidence=float(p.get("Confidence") or 0))]
        if p.get("Digits"):
            return [event("twilio", sid, "keypad", digits=p["Digits"])]
        if st in ("completed", "busy", "no-answer", "failed", "canceled"):
            return [event("twilio", sid, "ended", status=st.replace("-", "_"), seconds=int(p.get("CallDuration") or 0))]
        return [event("twilio", sid, "started", frm=p.get("From"), to=p.get("To"), status=st)]
    d = json.loads(body)
    if provider == "vapi":
        m = d["message"]
        cid = m["call"]["id"]
        if m["type"] == "status-update" and m.get("status") == "in-progress":
            return [event("vapi", cid, "started", frm=m["call"].get("customer", {}).get("number"))]
        if m["type"] == "transcript" and m.get("role") == "user" and m.get("transcriptType") == "final":
            return [event("vapi", cid, "speech", text=m["transcript"], confidence=m.get("confidence"))]
        if m["type"] == "tool-calls":
            return [event("vapi", cid, "tool_call", tool=t["function"]["name"], args=json.loads(t["function"]["arguments"]))
                    for t in m["toolCallList"]]
        if m["type"] == "end-of-call-report":
            return [event("vapi", cid, "ended", status=m.get("endedReason"), seconds=round(m.get("durationSeconds", 0)))]
        return []
    if provider == "retell":
        c = d["call"]
        cid = c["call_id"]
        if d["event"] == "call_started":
            return [event("retell", cid, "started", frm=c.get("from_number"), to=c.get("to_number"))]
        if d["event"] == "call_ended":
            return [event("retell", cid, "ended", status=c.get("disconnection_reason"),
                          seconds=round((c.get("end_timestamp", 0) - c.get("start_timestamp", 0)) / 1000))]
        return []
    raise KeyError(provider)


# ---------- outbound calls ----------
def dial_request(provider: str, to: str, frm: str, agent: str, call_ref: str) -> dict:
    """The request each platform takes to start an outbound call. Answering machines are detected so
    the agent leaves the short voicemail instead of talking to a recording."""
    if provider == "twilio":
        return {"method": "POST", "url": "https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Calls.json",
                "body": {"To": to, "From": frm, "Url": f"https://<your host>/voice/outbound?ref={call_ref}", "MachineDetection": "DetectMessageEnd",
                         "StatusCallback": "https://<your host>/api/providers/twilio/events", "StatusCallbackEvent": "initiated ringing answered completed"}}
    if provider == "vapi":
        return {"method": "POST", "url": "https://api.vapi.ai/call",
                "body": {"assistantId": agent, "phoneNumberId": "{VAPI_PHONE_NUMBER_ID}", "customer": {"number": to}, "metadata": {"ref": call_ref}}}
    if provider == "retell":
        return {"method": "POST", "url": "https://api.retellai.com/v2/create-phone-call",
                "body": {"from_number": frm, "to_number": to, "override_agent_id": agent, "metadata": {"ref": call_ref}}}
    raise KeyError(provider)


def samples(call_id: str = "C-105") -> dict:
    """The same moment of one call (the caller asks for a cleaning) as each platform posts it."""
    tw = urllib.parse.urlencode({"CallSid": "CA" + call_id.replace("-", "").lower().ljust(32, "0"), "CallStatus": "in-progress",
                                 "SpeechResult": "I'd like to book a cleaning next week", "Confidence": "0.91"}).encode()
    va = json.dumps({"message": {"type": "transcript", "role": "user", "transcriptType": "final", "transcript": "I'd like to book a cleaning next week",
                                 "call": {"id": "vapi-" + call_id.lower()}}}).encode()
    re_ = json.dumps({"event": "call_ended", "call": {"call_id": "retell-" + call_id.lower(), "from_number": "+15555550123", "to_number": "+15555550100",
                                                     "start_timestamp": 1795694400000, "end_timestamp": 1795694552000, "disconnection_reason": "agent_hangup"}}).encode()
    vt = json.dumps({"message": {"type": "tool-calls", "call": {"id": "vapi-" + call_id.lower()},
                                 "toolCallList": [{"id": "t1", "function": {"name": "find_slots", "arguments": json.dumps({"service": "cleaning", "part_of_day": "morning"})}}]}}).encode()
    return {"twilio": tw, "vapi": va, "vapi_tool": vt, "retell": re_}
