"""The voice agent's operations API (FastAPI), next to the live call webhook in live.py.
Start it with VOICE_SERVICE=1 uvicorn voicedesk.api:app

Callers authenticate with X-API-Key (a key acts as one user). X-User works only with VOICE_AUTH=demo.
Every caller is rate-limited (429 with Retry-After). Role checks happen in the service, not the UI.
/healthz says the process is up and /readyz that it can reach its database; both are public and say nothing else.

    GET  /api/calls?outcome=&location=&q=&review=1&day=&limit=&offset=     inbound calls, newest first
    GET  /api/calls/{id}                                                 one call with its transcript
    GET  /api/callbacks?state=open|claimed|done                          the queue, most important first
    POST /api/callbacks/{id}/{claim|release|done}   (If-Match: version)  work the queue
    GET  /api/quality, POST /api/quality/{day}/check                     daily drift against the baseline
    GET  /api/flow, PUT/DELETE /api/flow/draft (If-Match), POST /api/flow/draft/replay, /api/flow/publish, /api/flow/versions/{n}/restore
    POST /api/rehearsals, /api/rehearsals/{id}/turns                     a test call on a copy of the calendar; nothing is saved or sent
    GET  /api/schedule/{location}/{day}, POST /api/schedule/{location}/visits/{id}/{cancel|reinstate}
    GET  /api/openings, POST /api/openings/{id}/{offer|withdraw}, /api/openings/{id}/offers/{n}/{yes|no}
    GET  /api/waitlist/{location}, POST /api/waitlist
    POST /api/providers/twilio/sms                                       signed; YES, NO or STOP from the waiting list
    POST /api/campaigns/draft, /api/campaigns/{id}/approve, /api/campaigns/{id}/start
    POST /api/leads/{id}                                                 a web form arrived (service account)
    POST /api/providers/{twilio|vapi|retell}/events                      signed platform webhooks, handled once
    POST /api/prompt/{version}/promote                                   only if the regression suite passes
    GET/POST/DELETE /api/subscriptions, /api/keys                        outgoing webhooks, API keys (admins)
    GET  /api/export/{calls|callbacks|audit}.csv
    GET  /api/settings, PUT /api/settings/{key}
    GET  /api/errors, POST /api/errors/{job}/retry|drop, GET /api/audit, /api/jobs, /api/logs, /api/health
"""
import os
from xml.sax.saxutils import escape

try:
    from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request
    from fastapi.concurrency import run_in_threadpool
    from fastapi.responses import PlainTextResponse, Response
except ImportError:
    FastAPI = None

from .platform.auth import Forbidden
from .platform.shield import Shield
from .platform.store import Conflict
from .providers import form, public_url, verify
from .service import Service


def make_app(svc=None, evals=None):
    from .platform.logs import RECENT

    svc = svc or Service()
    app = FastAPI(title="Voice agent operations API", version="4.0", docs_url="/docs" if svc.demo else None, redoc_url=None,
                  openapi_url="/openapi.json" if svc.demo else None)
    app.add_middleware(Shield)

    def identity(x_api_key: str = Header(None), x_user: str = Header(None)):
        who = svc.keys.verify(x_api_key) if x_api_key else (x_user if svc.allow_user_header else None)
        if not who or who not in svc.roles.users:
            raise HTTPException(401, "Send X-API-Key (or X-User in demo mode).")
        wait = svc.limits.take(who)
        if wait:
            raise HTTPException(429, "Too many requests.", headers={"Retry-After": str(max(1, int(wait + 0.99)))})
        return who

    def guard(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except Forbidden as e:
            raise HTTPException(403, str(e))
        except Conflict as e:
            raise HTTPException(409, str(e))
        except (KeyError, StopIteration):
            raise HTTPException(404, "Not found.")
        except ValueError as e:
            raise HTTPException(422, str(e))

    def version(if_match):
        if if_match is None:
            return None
        v = if_match.strip().replace("W/", "", 1).strip('"')
        if not v.isdigit():
            raise HTTPException(400, "If-Match must be a version number.")
        return int(v)

    def read(who):
        guard(svc._need, who, "read", "api")

    @app.get("/healthz")
    def alive():
        return {"ok": True}

    @app.get("/readyz")
    def ready():
        try:
            svc.s.x("SELECT 1 FROM settings LIMIT 1").fetchone()
        except Exception:  # noqa: BLE001 - any database failure means not ready
            raise HTTPException(503, "Not ready.")
        return {"ok": True}

    @app.get("/api/health")
    def health(who: str = Depends(identity)):
        read(who)
        return {"ok": True, "jobs": svc.jobs.counts(), "audit": svc.audit.verify(), "provider": svc.s.setting("provider"),
                "schema_version": svc.s.schema_version()}

    # ---------- inbound calls ----------
    @app.get("/api/calls")
    def calls(who: str = Depends(identity), outcome: str = None, location: str = None, q: str = None, review: bool = False,
              day: str = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
        return guard(svc.calls, who, outcome=outcome, location=location, q=q, review=review, day=day, limit=limit, offset=offset)

    @app.get("/api/calls/{cid}")
    def one_call(cid: str, who: str = Depends(identity)):
        c = guard(svc.call, who, cid)
        return {k: v for k, v in c.items() if k != "_version"} | {"version": c["_version"]}

    @app.get("/api/callbacks")
    def callbacks(who: str = Depends(identity), state: str = None):
        return guard(svc.callbacks, who, state)

    @app.post("/api/callbacks/{cbid}/{action}")
    def work(cbid: str, action: str, who: str = Depends(identity), if_match: str = Header(None), note: str = Body("", embed=True)):
        if action not in ("claim", "release", "done"):
            raise HTTPException(404, "claim, release or done")
        return guard(svc.work_callback, who, cbid, action, note=note, expect_version=version(if_match))

    @app.get("/api/quality")
    def quality(who: str = Depends(identity), flagged: bool = False):
        rows = guard(svc.quality, who)
        return [r for r in rows if r["flagged"]] if flagged else rows

    @app.post("/api/quality/{day}/check")
    def check(day: str, who: str = Depends(identity)):
        guard(svc._need, who, "settings.edit", f"day:{day}")
        r = svc.check_quality(day)
        svc.jobs.run_due()
        return r

    # ---------- call flow ----------
    @app.get("/api/flow")
    def flow(who: str = Depends(identity)):
        return guard(svc.flow_state, who)

    @app.put("/api/flow/draft")
    def flow_draft(who: str = Depends(identity), if_match: str = Header(None), flow: dict = Body(..., embed=True)):
        return guard(svc.save_draft, who, flow, version(if_match))

    @app.delete("/api/flow/draft")
    def flow_discard(who: str = Depends(identity)):
        guard(svc.discard_draft, who)
        return {"ok": True}

    @app.post("/api/flow/draft/replay")
    def flow_replay(who: str = Depends(identity), down: list = Body([], embed=True)):
        return guard(svc.replay_draft, who, [str(d) for d in down[:20]])

    @app.post("/api/flow/publish")
    def flow_publish(who: str = Depends(identity), if_match: str = Header(None), note: str = Body("", embed=True)):
        return guard(svc.publish_flow, who, version(if_match), note)

    @app.post("/api/flow/versions/{n}/restore")
    def flow_restore(n: int, who: str = Depends(identity)):
        return guard(svc.restore_flow, who, n)

    @app.post("/api/rehearsals", status_code=201)
    def rehearse(who: str = Depends(identity), location: str = Body("Downtown", embed=True), at: str = Body(None, embed=True),
                 draft: bool = Body(False, embed=True), other_phone: bool = Body(False, embed=True)):
        return guard(svc.rehearse, who, location, at, draft, other_phone)

    @app.post("/api/rehearsals/{rid}/turns")
    def rehearse_turn(rid: str, who: str = Depends(identity), text: str = Body("", embed=True), unanswered: bool = Body(False, embed=True)):
        return guard(svc.rehearse_turn, who, rid, text, unanswered)

    # ---------- schedule, openings, waiting list ----------
    @app.get("/api/schedule/{location}/{day}")
    def schedule(location: str, day: str, who: str = Depends(identity)):
        return guard(svc.schedule_day, who, location, day)

    @app.post("/api/schedule/{location}/visits/{booking}/{action}")
    def visit(location: str, booking: str, action: str, who: str = Depends(identity)):
        if action not in ("cancel", "reinstate"):
            raise HTTPException(404, "cancel or reinstate")
        return guard(svc.cancel_visit if action == "cancel" else svc.undo_cancel, who, location, booking)

    @app.get("/api/openings")
    def openings(who: str = Depends(identity), location: str = None):
        return guard(svc.openings, who, location)

    @app.post("/api/openings/{oid}/{action}")
    def opening(oid: str, action: str, who: str = Depends(identity)):
        if action not in ("offer", "withdraw"):
            raise HTTPException(404, "offer or withdraw")
        r = guard(svc.start_offers if action == "offer" else svc.withdraw, who, oid)
        svc.jobs.run_due()
        return r

    @app.post("/api/openings/{oid}/offers/{n}/{reply}")
    def offer_reply(oid: str, n: int, reply: str, who: str = Depends(identity)):
        """The patient answered by phone instead of by text."""
        if reply not in ("yes", "no"):
            raise HTTPException(404, "yes or no")
        r = guard(svc.answer_offer, oid, n, reply == "yes", who=who)
        svc.jobs.run_due()
        return r

    @app.get("/api/waitlist/{location}")
    def waiting(location: str, who: str = Depends(identity)):
        read(who)
        return svc.waitlist(location)

    @app.post("/api/waitlist", status_code=201)
    def wait_for(who: str = Depends(identity), entry: dict = Body(..., embed=True)):
        return guard(svc.add_waiting, who, entry)

    @app.post("/api/providers/twilio/sms")
    async def sms(request: Request):
        body = await request.body()
        url = public_url(str(request.url), os.environ.get("PUBLIC_URL"))
        if not verify("twilio", svc._secret("twilio"), dict(request.headers), body, url):
            raise HTTPException(401, "Bad signature.")
        f = form(body)
        if not f.get("MessageSid"):
            raise HTTPException(422, "MessageSid is missing.")

        def work():
            text = svc.text_reply(f.get("From"), f.get("Body"), f["MessageSid"])
            svc.jobs.run_due()
            return text
        text = await run_in_threadpool(work)
        return Response('<?xml version="1.0" encoding="UTF-8"?><Response>' + (f"<Message>{escape(text)}</Message>" if text else "") + "</Response>",
                        media_type="application/xml")

    # ---------- outbound ----------
    @app.post("/api/campaigns/draft")
    def draft(who: str = Depends(identity)):
        guard(svc.draft_campaigns, who)
        return svc.snapshot()["campaigns"]

    @app.post("/api/campaigns/{cid}/approve")
    def approve(cid: str, who: str = Depends(identity)):
        guard(svc.approve, who, cid)
        return {"ok": True}

    @app.post("/api/campaigns/{cid}/start")
    def start(cid: str, who: str = Depends(identity)):
        r = guard(svc.start, who, cid)
        svc.jobs.run_due()
        return r

    @app.post("/api/leads/{contact_id}")
    def lead(contact_id: str, who: str = Depends(identity)):
        r = guard(svc.lead_in, who, contact_id)
        svc.jobs.run_due()
        return r

    @app.get("/api/contacts")
    def contacts(who: str = Depends(identity)):
        read(who)
        return svc.snapshot()["contacts"]

    # ---------- platforms ----------
    @app.post("/api/providers/{provider}/events")
    async def events(provider: str, request: Request):
        try:
            body = await request.body()
            url = public_url(str(request.url), os.environ.get("PUBLIC_URL"))
            return await run_in_threadpool(svc.webhook, provider, dict(request.headers), body, url)
        except PermissionError:
            raise HTTPException(401, "Bad signature.")
        except KeyError:
            raise HTTPException(404, "Unknown provider.")
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.post("/api/prompt/{version}/promote")
    def promote(version: str, who: str = Depends(identity)):
        from .sim import run_evals
        return guard(svc.promote, who, version, evals or run_evals())

    # ---------- webhooks out, keys ----------
    @app.get("/api/subscriptions")
    def subs(who: str = Depends(identity)):
        guard(svc._need, who, "webhooks.manage", "subscriptions")
        return svc.subscriptions()

    @app.post("/api/subscriptions", status_code=201)
    def subscribe(who: str = Depends(identity), url: str = Body(..., embed=True), events: list = Body(..., embed=True)):
        return guard(svc.subscribe, who, url, events)

    @app.delete("/api/subscriptions/{sub_id}")
    def unsubscribe(sub_id: int, who: str = Depends(identity)):
        guard(svc.unsubscribe, who, sub_id)
        return {"ok": True}

    @app.get("/api/webhooks/events")
    def hook_log(who: str = Depends(identity)):
        guard(svc._need, who, "webhooks.manage", "webhooks")
        return svc.hooks.recent(200)

    @app.get("/api/keys")
    def keys(who: str = Depends(identity)):
        guard(svc._need, who, "keys.manage", "keys")
        return svc.keys.list()

    @app.post("/api/keys", status_code=201)
    def new_key(who: str = Depends(identity), user: str = Body(..., embed=True), label: str = Body("", embed=True)):
        return guard(svc.create_key, who, user, label)

    @app.delete("/api/keys/{key_id}")
    def revoke(key_id: int, who: str = Depends(identity)):
        guard(svc.revoke_key, who, key_id)
        return {"ok": True}

    # ---------- admin ----------
    @app.get("/api/export/{what}.csv")
    def export(what: str, who: str = Depends(identity)):
        return PlainTextResponse(guard(svc.export_csv, who, what), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{what}.csv"'})

    @app.get("/api/settings")
    def settings(who: str = Depends(identity)):
        read(who)
        return svc.snapshot()["settings"]

    @app.put("/api/settings/{key}")
    def set_setting(key: str, who: str = Depends(identity), value=Body(..., embed=True)):
        guard(svc.update_setting, who, key, value)
        return {"key": key, "value": "(set)" if key.endswith(("token", "secret", "key")) else svc.s.setting(key)}

    @app.get("/api/errors")
    def errors(who: str = Depends(identity)):
        read(who)
        return svc.jobs.list("dead")

    @app.post("/api/errors/{job_id}/{what}")
    def error_action(job_id: int, what: str, who: str = Depends(identity)):
        if what not in ("retry", "drop"):
            raise HTTPException(404, "retry or drop")
        return guard(svc.error_action, who, job_id, what)

    @app.get("/api/jobs")
    def jobs(who: str = Depends(identity), status: str = None, limit: int = Query(100, ge=1, le=500)):
        read(who)
        return {"counts": svc.jobs.counts(), "items": svc.jobs.list(status, limit=limit)}

    @app.get("/api/audit")
    def audit(who: str = Depends(identity), limit: int = Query(200, ge=1, le=2000)):
        read(who)
        return {"verify": svc.audit.verify(), "entries": svc.audit.entries(limit=limit)}

    @app.get("/api/logs")
    def logs(who: str = Depends(identity)):
        guard(svc.roles.require, who, "errors.manage")
        return list(RECENT)[-200:]

    app.state.service = svc
    return app


def _service():
    import sys

    from .platform import logs
    from .platform.store import Store

    logs.setup(stream=sys.stdout)
    svc = Service(Store(os.environ.get("VOICE_DB", "var/voice.db")))
    svc.schedule()
    return make_app(svc)


app = _service() if FastAPI and os.environ.get("VOICE_SERVICE") == "1" else None
