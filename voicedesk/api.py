"""The voice agent's operations API (FastAPI), next to the live call webhook in live.py.
Start it with VOICE_SERVICE=1 uvicorn voicedesk.api:app

Callers authenticate with X-API-Key (a key acts as one user) or, unless VOICE_AUTH=keys, X-User.
Every caller is rate-limited (429 with Retry-After). Role checks happen in the service, not the UI.

    GET  /api/calls?outcome=&location=&q=&review=1&day=&limit=&offset=     inbound calls, newest first
    GET  /api/calls/{id}                                                 one call with its transcript
    GET  /api/callbacks?state=open|claimed|done                          the queue, most important first
    POST /api/callbacks/{id}/{claim|release|done}   (If-Match: version)  work the queue
    GET  /api/quality, POST /api/quality/{day}/check                     daily drift against the baseline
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

try:
    from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request
    from fastapi.responses import PlainTextResponse
except ImportError:
    FastAPI = None

from .platform.auth import Forbidden
from .platform.store import Conflict
from .service import Service


def make_app(svc=None, evals=None):
    from .platform.logs import RECENT

    svc = svc or Service()
    app = FastAPI(title="Voice agent operations API", version="3.0")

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

    def read(who):
        guard(svc._need, who, "read", "api")

    @app.get("/api/health")
    def health():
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
        return guard(svc.work_callback, who, cbid, action, note=note, expect_version=int(if_match) if if_match else None)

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
            return svc.webhook(provider, dict(request.headers), await request.body(), str(request.url))
        except PermissionError:
            raise HTTPException(401, "Bad signature.")
        except KeyError:
            raise HTTPException(404, "Unknown provider.")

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
