"""The service around the voice agent: outbound campaigns, after-call work and platform webhooks as
background jobs, with roles, approvals and a hash-chained audit log.

- A campaign is drafted, approved by the practice manager, then started by the front desk. Each
  dial is a job keyed by contact and attempt, so a retry never rings a patient twice for the same
  attempt; the next attempt is scheduled inside the callee's calling window.
- After every answered call, the calendar change, the CRM note and the text go out as one job keyed
  by the call, through adapters that are idempotent on (call, step).
- Webhooks from Twilio, Vapi and Retell are verified with each platform's own signature before they
  are read; a forged one is refused and audited.
- A new prompt version goes live only when the regression suite says it is no worse.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from . import outbound as OB
from . import providers as PV
from .clinic import Clinic, load as load_clinic, say_time
from .platform.adapters import Mock
from .platform.audit import Audit
from .platform.auth import Forbidden, Roles
from .platform.jobs import Jobs, Permanent
from .platform.store import Store

log = logging.getLogger("voice")

PERMISSIONS = {
    "campaign.draft": ["Practice manager", "Admin"],
    "campaign.approve": ["Practice manager"],
    "campaign.start": ["Front desk", "Practice manager"],
    "lead.intake": ["Service"],
    "prompt.promote": ["Practice manager"],
    "errors.manage": ["Admin"],
    "settings.edit": ["Admin"],
    "read": ["Front desk", "Practice manager", "Admin", "Viewer"],
}
WORDS = {"campaign.draft": "draft campaigns", "campaign.approve": "approve campaigns", "campaign.start": "start campaigns",
         "lead.intake": "submit web leads", "prompt.promote": "promote a prompt version", "errors.manage": "manage the error queue",
         "settings.edit": "change settings"}
USERS = {"rosa": {"name": "Rosa Mendes", "role": "Front desk"}, "helen": {"name": "Helen Okafor", "role": "Practice manager"},
         "omar": {"name": "Omar Haddad", "role": "Admin"}, "ivy": {"name": "Ivy Chen", "role": "Viewer"},
         "forms": {"name": "Website forms (service account)", "role": "Service"}}
DEFAULT_SETTINGS = {"provider": "twilio", "window_start": 9, "window_end": 20, "max_attempts": 3, "spacing_hours": 4,
                    "prompt_version": "v1", "caller_id": "+15555550100",
                    "twilio_auth_token": "demo-twilio-token", "vapi_secret": "demo-vapi-secret", "retell_api_key": "demo-retell-key"}
SECRET = {"twilio": "twilio_auth_token", "vapi": "vapi_secret", "retell": "retell_api_key"}
ENV = {"twilio": ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN"], "vapi": ["VAPI_API_KEY", "VAPI_PHONE_NUMBER_ID"], "retell": ["RETELL_API_KEY"],
       "calendar": ["GOOGLE_CALENDAR_TOKEN or CALCOM_API_KEY"], "hubspot": ["HUBSPOT_TOKEN"], "sms": ["TWILIO_AUTH_TOKEN"]}


class Idem(Mock):
    """An outside system that does a thing once per key, like an outbox row with a unique key."""

    def __init__(self, name, prefix):
        super().__init__(name)
        self.prefix, self.done = prefix, {}

    def call(self, op, **kw):
        super().call(op, **kw)
        k = kw.get("key")
        if k not in self.done:
            self.done[k] = f"{self.prefix}-{100 + len(self.done) + 1}"
        return {"ref": self.done[k]}


class Service:
    def __init__(self, store=None):
        self.s = store or Store()
        self.audit = Audit(self.s)
        self.jobs = Jobs(self.s, self.audit, base_delay=60)
        self.roles = Roles(USERS, PERMISSIONS)
        self.data = OB.load()
        self.dnc = set(self.data["dnc"])
        self.clinic = Clinic(load_clinic().data)
        self.appt = {}
        for camp in self.data["campaigns"]:
            for c in camp["contacts"]:
                if c.get("appt"):
                    b = {"id": f"B-{8100 + len(self.appt)}", "patient": c["name"], "phone": c["phone"], **c["appt"]}
                    self.clinic.bookings.append(b)
                    self.appt[c["id"]] = b["id"]
        self.adapters = {"twilio": Mock("Twilio Voice"), "vapi": Mock("Vapi"), "retell": Mock("Retell AI"),
                         "calendar": Idem("Google Calendar", "EVT"), "hubspot": Idem("HubSpot CRM", "NOTE"), "sms": Idem("Twilio SMS", "SM")}
        for k, v in DEFAULT_SETTINGS.items():
            if self.s.setting(k) is None:
                self.s.set_setting(k, v)

        @self.jobs.handler("outbound.dial")
        def dial(p, job):
            return self._dial(p["campaign"], p["contact"], p["attempt"])

        @self.jobs.handler("call.after")
        def after(p, job):
            return self._after(p["call"])

        @self.jobs.handler("sms.send")
        def sms(p, job):
            r = self.adapters["sms"].call("messages.create", key=p["key"], to=p["to"])
            return {"sid": r["ref"]}

    # ---------- helpers ----------
    def _role(self, who):
        return self.roles.user(who)["role"]

    def _deny(self, who, action, target, why):
        self.audit.record(who, "denied", target, {"action": action, "why": why}, role=self._role(who))
        raise Forbidden(why)

    def _need(self, who, perm, target):
        if not self.roles.can(who, perm):
            self._deny(who, perm, target, f"{self._role(who)} cannot {WORDS.get(perm, perm)}")

    def _cfg(self):
        return {**OB.DEFAULTS, **{k: int(self.s.setting(k)) for k in ("window_start", "window_end", "max_attempts", "spacing_hours")}}

    def _now(self):
        from datetime import datetime, timezone
        return datetime.fromtimestamp(self.s.clock(), tz=timezone.utc)

    def _camp(self, cid):
        return next(c for c in self.data["campaigns"] if c["id"] == cid)

    def _contact(self, camp, cid):
        return next(c for c in self._camp(camp)["contacts"] if c["id"] == cid)

    def _state(self, contact_id):
        r = self.s.get("contacts", contact_id)
        return {k: v for k, v in r.items() if not k.startswith("_")} if r else None

    def _save(self, st, status):
        self.s.put("contacts", st["id"], st, status=status)

    # ---------- campaigns ----------
    def draft_campaigns(self, who):
        self._need(who, "campaign.draft", "campaigns")
        for camp in self.data["campaigns"]:
            if not self.s.get("campaigns", camp["id"]):
                self.s.put("campaigns", camp["id"], {k: camp[k] for k in ("id", "name", "purpose", "agent", "script")} | {"size": len(camp["contacts"])},
                           status="draft")
                self.audit.record(who, "campaign.drafted", f"campaign:{camp['id']}", {"contacts": len(camp["contacts"]), "purpose": camp["purpose"]},
                                  role=self._role(who))

    def approve(self, who, cid):
        self._need(who, "campaign.approve", f"campaign:{cid}")
        row = self.s.get("campaigns", cid)
        if row["_status"] != "draft":
            raise ValueError(f"campaign is {row['_status']}")
        self.s.put("campaigns", cid, {k: v for k, v in row.items() if not k.startswith("_")} | {"approved_by": who}, status="approved")
        self.audit.record(who, "campaign.approved", f"campaign:{cid}", {"script": self._camp(cid)["script"]}, role=self._role(who))

    def start(self, who, cid):
        self._need(who, "campaign.start", f"campaign:{cid}")
        row = self.s.get("campaigns", cid)
        if row["_status"] != "approved":
            self._deny(who, "campaign.start", f"campaign:{cid}", f"campaign is {row['_status']}; the practice manager approves it first")
        self.s.put("campaigns", cid, {k: v for k, v in row.items() if not k.startswith("_")} | {"started_by": who}, status="running")
        self.audit.record(who, "campaign.started", f"campaign:{cid}", {}, role=self._role(who))
        out = []
        for c in self._camp(cid)["contacts"]:
            if "submitted" not in c:
                out.append(self._queue_first(cid, c))
        return out

    def lead_in(self, who, contact_id):
        """A web form arrived: call within minutes, inside the calling window."""
        self._need(who, "lead.intake", f"contact:{contact_id}")
        if self.s.get("campaigns", "web-leads")["_status"] != "running":
            raise ValueError("the web-leads campaign is not running")
        return self._queue_first("web-leads", self._contact("web-leads", contact_id))

    def _queue_first(self, cid, c):
        camp, now = self._camp(cid), self._now()
        st = {"id": c["id"], "campaign": cid, "name": c["name"], "phone": c["phone"], "tz": c["tz"], "attempts": [], "outcome": None}
        why = OB.precheck(c, camp, self.dnc)
        if why:
            st["outcome"] = f"not called: {why}"
            self._save(st, "skipped")
            self.audit.record("system", "call.blocked", f"contact:{c['id']}", {"why": why, "campaign": cid}, role="system")
            if c.get("prefers") == "sms":
                self.jobs.enqueue("sms.send", {"key": f"{c['id']}:reminder", "to": c["phone"]}, key=f"sms:{c['id']}:reminder")
            return st
        at = OB.next_window(now, c["tz"], self._cfg())
        st["first_at"] = at.strftime("%Y-%m-%dT%H:%MZ")
        if c.get("submitted"):
            st["submitted"] = c["submitted"]
            if at > now:
                st["waited"] = "outside calling hours"
        self._save(st, "scheduled")
        self.jobs.enqueue("outbound.dial", {"campaign": cid, "contact": c["id"], "attempt": 1}, key=f"dial:{c['id']}:1",
                          delay=(at - now).total_seconds())
        return st

    def _dial(self, cid, contact_id, n):
        camp, c, now, cfg = self._camp(cid), self._contact(cid, contact_id), self._now(), self._cfg()
        st = self._state(contact_id)
        if not OB.in_window(now, c["tz"], cfg):  # the window closed while the job waited: move it
            at = OB.next_window(now, c["tz"], cfg)
            self.jobs.enqueue("outbound.dial", {"campaign": cid, "contact": contact_id, "attempt": n}, key=f"dial:{contact_id}:{n}:moved",
                              delay=(at - now).total_seconds())
            return {"moved_to": at.strftime("%Y-%m-%dT%H:%MZ")}
        provider = self.s.setting("provider")
        req = PV.dial_request(provider, c["phone"], self.s.setting("caller_id"), camp["agent"], f"{contact_id}:{n}")
        self.adapters[provider].call("calls.create", to=c["phone"], ref=f"{contact_id}:{n}")
        result = c["script"][n - 1] if n <= len(c["script"]) else "no_answer"
        lt = OB.local(now, c["tz"]).strftime("%a %H:%M")
        att = {"n": n, "at": now.strftime("%Y-%m-%dT%H:%MZ"), "local": lt, "provider": provider, "result": result.split(":")[0], "request": req}
        if st.get("submitted") and n == 1:
            st["speed_minutes"] = round((now - OB.utc(st["submitted"])).total_seconds() / 60)
        if result == "invalid_number":
            att["result"] = "number not in service"
            st["attempts"].append(att)
            st["outcome"] = "failed: number not in service"
            self._save(st, "failed")
            self.adapters["hubspot"].call("contact.update", key=f"{contact_id}:bad-number")
            raise Permanent(f"{provider}: 21217 {c['phone']} is not a valid, reachable number")
        if not result.startswith("answered"):
            if result == "voicemail":
                att["voicemail"] = OB.voicemail(c, self.s.setting("caller_id"))
            st["attempts"].append(att)
            if n < cfg["max_attempts"]:
                at = OB.next_window(now + timedelta(hours=cfg["spacing_hours"]), c["tz"], cfg)
                self.jobs.enqueue("outbound.dial", {"campaign": cid, "contact": contact_id, "attempt": n + 1}, key=f"dial:{contact_id}:{n + 1}",
                                  delay=(at - now).total_seconds())
                st["next_at"] = at.strftime("%Y-%m-%dT%H:%MZ")
                self._save(st, "retrying")
            else:
                st["outcome"], st["next_at"] = "not reached: text sent after the last attempt", None
                self.jobs.enqueue("sms.send", {"key": f"{contact_id}:unreached", "to": c["phone"]}, key=f"sms:{contact_id}:unreached")
                self._save(st, "unreached")
            return {"result": att["result"]}
        att["result"] = "answered"
        st["attempts"].append(att)
        st["next_at"] = None
        outcome, status = self._conversation(camp, c, st, result.split(":")[1], now)
        st["outcome"] = outcome
        self._save(st, status)
        self.jobs.enqueue("call.after", {"call": f"{contact_id}:{n}"}, key=f"after:{contact_id}:{n}")
        return {"result": "answered", "outcome": outcome}

    def _conversation(self, camp, c, st, result, now):
        from datetime import datetime
        self.clinic.now = datetime.strptime(OB.local(now, -5).strftime("%Y-%m-%dT%H:%M"), "%Y-%m-%dT%H:%M")
        extra = {}
        outcome, status, actions = result, "done", []
        if camp["id"] == "reminders":
            b = next(x for x in self.clinic.bookings if x["id"] == self.appt[c["id"]])
            extra["when_say"] = say_time(b["start"]).split(" at ")[1]
            if result == "confirmed":
                outcome, actions = "confirmed", ["calendar.confirm", "crm.note"]
            else:
                slots = self.clinic.find_slots(b["service"], after=self.clinic.now + timedelta(days=2), part_of_day="afternoon", n=2, ignore=b["id"])
                self.clinic.reschedule(b["id"], slots[0]["provider"], slots[0]["start"])
                extra |= {"offer_say": " or ".join(say_time(s["start"]) for s in slots), "new_say": say_time(slots[0]["start"])}
                outcome, actions = f"moved to {slots[0]['start'].replace('T', ' ')}", ["calendar.move", "sms.confirm", "crm.note"]
        elif camp["id"] == "recall":
            if result == "booked":
                slots = self.clinic.find_slots("cleaning", after=self.clinic.now + timedelta(days=1), part_of_day="morning", n=2)
                b = self.clinic.book("cleaning", slots[0]["provider"], slots[0]["start"], c["name"], c["phone"])
                extra |= {"offer_say": " or ".join(say_time(s["start"]) for s in slots), "new_say": say_time(slots[0]["start"])}
                outcome, actions = f"booked {b['start'].replace('T', ' ')}", ["calendar.create", "sms.confirm", "crm.note"]
            else:
                outcome, actions = "not now: no more recall calls", ["crm.note"]
        else:
            q = OB.qualify(c.get("answers", {}))
            st["qualify"] = q
            extra["qualify"] = q
            if q["route"] == "book":
                slots = self.clinic.find_slots("new_patient", after=self.clinic.now + timedelta(days=2), n=2)
                b = self.clinic.book("new_patient", slots[0]["provider"], slots[0]["start"], c["name"], c["phone"])
                extra |= {"offer_say": " or ".join(say_time(s["start"]) for s in slots), "new_say": say_time(slots[0]["start"])}
                outcome, actions = f"booked new patient exam {b['start'].replace('T', ' ')}", ["calendar.create", "sms.forms", "crm.deal"]
            elif q["route"] == "coordinator":
                outcome, status, actions = "transferred to the treatment coordinator", "handed off", ["transfer", "crm.deal"]
            elif q["route"] == "front_desk_now":
                outcome, status, actions = "pain: transferred to the front desk now", "handed off", ["transfer", "crm.note"]
            else:
                outcome, actions = "follow up by email", ["crm.task"]
        st["transcript"] = OB.transcript(c, camp, result, extra)
        st["actions"] = actions
        return outcome, status

    def _after(self, call):
        contact_id = call.split(":")[0]
        st = self._state(contact_id)
        refs = {}
        for a in st.get("actions", []):
            sys_ = {"calendar": "calendar", "crm": "hubspot", "sms": "sms"}.get(a.split(".")[0])
            if sys_:
                refs[a] = self.adapters[sys_].call(a, key=f"{call}:{a}")["ref"]
        st["refs"] = refs
        self.s.put("contacts", contact_id, st, status=self.s.get("contacts", contact_id)["_status"])
        return refs

    # ---------- platform webhooks ----------
    def webhook(self, provider, headers, body, url=""):
        if not PV.verify(provider, self.s.setting(SECRET[provider]), headers, body, url):
            self.audit.record(provider, "webhook.rejected", f"provider:{provider}", {"why": "bad signature"}, role="Service")
            raise PermissionError("bad signature")
        evs = PV.normalize(provider, body)
        for e in evs:
            n = len(self.s.list("events", limit=10000)) + 1
            self.s.put("events", f"E-{n:03d}", {"id": f"E-{n:03d}", **e}, status=e["kind"])
        self.audit.record(provider, "webhook.accepted", f"provider:{provider}", {"events": [e["kind"] for e in evs]}, role="Service")
        return evs

    # ---------- prompt versions ----------
    def promote(self, who, version, evals):
        self._need(who, "prompt.promote", f"prompt:{version}")
        cur = self.s.setting("prompt_version")
        a, b = evals[cur]["score"], evals[version]["score"]
        gate = {"right_outcome": b["right_outcome"] >= a["right_outcome"], "fewer_model_mistakes": b["model_mistakes"] <= a["model_mistakes"],
                "every_mistake_caught": b["caught"] == b["model_mistakes"]}
        if not all(gate.values()):
            self.audit.record(who, "prompt.refused", f"prompt:{version}", gate, role=self._role(who))
            raise ValueError(f"the regression suite blocks {version}: {gate}")
        self.s.set_setting("prompt_version", version)
        self.audit.record(who, "prompt.promoted", f"prompt:{version}", {"from": cur, **gate}, role=self._role(who))
        return gate

    # ---------- operations ----------
    def error_action(self, who, job_id, what):
        self._need(who, "errors.manage", f"job:{job_id}")
        getattr(self.jobs, what)(job_id, who)
        return self.jobs.get(job_id)

    def update_setting(self, who, key, value):
        self._need(who, "settings.edit", key)
        if key not in DEFAULT_SETTINGS:
            raise KeyError(key)
        old = self.s.setting(key)
        self.s.set_setting(key, value)
        hide = key in SECRET.values()
        self.audit.record(who, "settings.changed", key, {"old": "(hidden)" if hide else old, "new": "(hidden)" if hide else value}, role=self._role(who))

    def integrations(self):
        active = self.s.setting("provider")
        return [dict(a.status(), key=k, needs=ENV[k], active=(k == active) if k in SECRET else None) for k, a in self.adapters.items()]

    def snapshot(self):
        clean = lambda r: {k: v for k, v in r.items() if k != "_version"}  # noqa: E731
        return {"campaigns": [clean(r) for r in self.s.list("campaigns")], "contacts": [clean(r) for r in self.s.list("contacts")],
                "events": [clean(r) for r in self.s.list("events")], "jobs": self.jobs.list(limit=300), "job_counts": self.jobs.counts(),
                "audit": self.audit.entries(limit=300), "audit_ok": self.audit.verify(), "integrations": self.integrations(),
                "roles": self.roles.matrix(), "users": self.roles.users,
                "settings": {k: ("(set)" if k in SECRET.values() else self.s.setting(k)) for k in DEFAULT_SETTINGS}}


def demo_run(path=":memory:", evals=None):
    """Monday at the Downtown practice: three campaigns drafted and approved (and one approval refused),
    calls held until each callee's calling window opens, a Twilio outage that recovers, voicemails
    with nothing clinical in them, a dead number parked in the error queue, web leads called within
    minutes and qualified, signed webhooks from three platforms (and a forged one refused), and the
    new prompt version promoted only after the regression suite passes."""
    import json as _json

    from .platform import logs
    logs.setup()
    if evals is None:
        from .sim import run_evals
        evals = run_evals()
    clock = [1795438800.0]  # 2026-11-23 08:00 Eastern (13:00 UTC), a Monday
    svc = Service(Store(path, clock=lambda: clock[0]))
    tick = lambda s: clock.__setitem__(0, clock[0] + s)  # noqa: E731
    svc.draft_campaigns("helen")
    try:
        svc.approve("rosa", "recall")
    except Forbidden as e:
        log.info("approval refused", extra={"ctx": {"who": "rosa", "why": str(e)}})
    try:
        svc.start("rosa", "recall")
    except Forbidden as e:
        log.info("start refused", extra={"ctx": {"who": "rosa", "why": str(e)}})
    for cid in ("reminders", "recall", "web-leads"):
        svc.approve("helen", cid)
        svc.start("rosa", cid)
    svc.adapters["twilio"].fail_next(1, ConnectionError("Twilio 503: service unavailable"))
    leads = [c for c in svc._camp("web-leads")["contacts"]]
    for _ in range(12 * 15):          # 08:00 to 23:00 Eastern in five-minute steps
        for c in leads:
            if not svc.s.get("contacts", c["id"]) and OB.utc(c["submitted"]) <= svc._now():
                svc.lead_in("forms", c["id"])
        svc.jobs.run_due()
        tick(300)
    for j in svc.jobs.list("dead"):
        try:
            svc.error_action("rosa", j["id"], "retry")
        except Forbidden as e:
            log.info("retry refused", extra={"ctx": {"who": "rosa", "why": str(e)}})
        svc.error_action("omar", j["id"], "drop")

    smp = PV.samples()
    svc.webhook("vapi", {"x-vapi-secret": svc.s.setting("vapi_secret")}, smp["vapi"])
    svc.webhook("vapi", {"x-vapi-secret": svc.s.setting("vapi_secret")}, smp["vapi_tool"])
    svc.webhook("retell", {"x-retell-signature": PV.body_signature(svc.s.setting("retell_api_key"), smp["retell"])}, smp["retell"])
    url = "https://desk.example/api/providers/twilio/events"
    import urllib.parse as up
    sig = PV.twilio_signature(svc.s.setting("twilio_auth_token"), url, dict(up.parse_qsl(smp["twilio"].decode())))
    svc.webhook("twilio", {"X-Twilio-Signature": sig}, smp["twilio"], url)
    try:
        svc.webhook("twilio", {"X-Twilio-Signature": "forged"}, smp["twilio"], url)
    except PermissionError as e:
        log.info("webhook refused", extra={"ctx": {"provider": "twilio", "why": str(e)}})
    try:
        svc.promote("rosa", "v2", evals)
    except Forbidden as e:
        log.info("promotion refused", extra={"ctx": {"who": "rosa", "why": str(e)}})
    svc.promote("helen", "v2", evals)
    svc.update_setting("omar", "window_end", 19)
    _json.dumps(svc.snapshot())
    return svc
