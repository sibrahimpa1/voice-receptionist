"""The voice agent's operations API (FastAPI), next to the live call webhook in live.py.
Start it with VOICE_SERVICE=1 uvicorn voicedesk.api:app

    POST /api/campaigns/draft, /api/campaigns/{id}/approve, /api/campaigns/{id}/start
    POST /api/leads/{id}                   a web form arrived (service account)
    POST /api/providers/{twilio|vapi|retell}/events   signed platform webhooks
    POST /api/prompt/{version}/promote     only if the regression suite passes
    GET  /api/errors, POST /api/errors/{job}/retry|drop, GET /api/audit, /api/logs, /api/health
"""
import os

try:
    from fastapi import FastAPI, Header, HTTPException, Request
except ImportError:
    FastAPI = None

from .platform.auth import Forbidden
from .service import Service


def make_app(svc=None, evals=None):
    from .platform.logs import RECENT

    svc = svc or Service()
    app = FastAPI(title="Voice agent operations API", version="2.0")

    def guard(fn, *a):
        try:
            return fn(*a)
        except Forbidden as e:
            raise HTTPException(403, str(e))
        except (KeyError, StopIteration):
            raise HTTPException(404, "Not found.")
        except ValueError as e:
            raise HTTPException(409, str(e))

    def read(who):
        guard(svc.roles.require, who, "read")

    @app.get("/api/health")
    def health():
        return {"ok": True, "jobs": svc.jobs.counts(), "audit": svc.audit.verify(), "provider": svc.s.setting("provider")}

    @app.post("/api/campaigns/draft")
    def draft(x_user: str = Header(...)):
        guard(svc.draft_campaigns, x_user)
        return svc.snapshot()["campaigns"]

    @app.post("/api/campaigns/{cid}/approve")
    def approve(cid: str, x_user: str = Header(...)):
        guard(svc.approve, x_user, cid)
        return {"ok": True}

    @app.post("/api/campaigns/{cid}/start")
    def start(cid: str, x_user: str = Header(...)):
        r = guard(svc.start, x_user, cid)
        svc.jobs.run_due()
        return r

    @app.post("/api/leads/{contact_id}")
    def lead(contact_id: str, x_user: str = Header(...)):
        r = guard(svc.lead_in, x_user, contact_id)
        svc.jobs.run_due()
        return r

    @app.get("/api/contacts")
    def contacts(x_user: str = Header(...)):
        read(x_user)
        return svc.snapshot()["contacts"]

    @app.post("/api/providers/{provider}/events")
    async def events(provider: str, request: Request):
        try:
            return svc.webhook(provider, dict(request.headers), await request.body(), str(request.url))
        except PermissionError:
            raise HTTPException(401, "Bad signature.")
        except KeyError:
            raise HTTPException(404, "Unknown provider.")

    @app.post("/api/prompt/{version}/promote")
    def promote(version: str, x_user: str = Header(...)):
        from .sim import run_evals
        return guard(svc.promote, x_user, version, evals or run_evals())

    @app.get("/api/errors")
    def errors(x_user: str = Header(...)):
        read(x_user)
        return svc.jobs.list("dead")

    @app.post("/api/errors/{job_id}/{what}")
    def error_action(job_id: int, what: str, x_user: str = Header(...)):
        if what not in ("retry", "drop"):
            raise HTTPException(404, "retry or drop")
        return guard(svc.error_action, x_user, job_id, what)

    @app.get("/api/audit")
    def audit(x_user: str = Header(...)):
        read(x_user)
        return {"verify": svc.audit.verify(), "entries": svc.audit.entries()}

    @app.get("/api/logs")
    def logs(x_user: str = Header(...)):
        guard(svc.roles.require, x_user, "errors.manage")
        return list(RECENT)[-200:]

    app.state.service = svc
    return app


def _service():
    import sys

    from .platform import logs
    from .platform.store import Store

    logs.setup(stream=sys.stdout)
    return make_app(Service(Store(os.environ.get("VOICE_DB", "var/voice.db"))))


app = _service() if FastAPI and os.environ.get("VOICE_SERVICE") == "1" else None
