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

import csv
import io
import json
import logging
import os
from datetime import datetime, timedelta

from . import outbound as OB
from . import providers as PV
from . import watch as W
from .clinic import Clinic, load as load_clinic, local_time, say_time
from .platform import netguard
from .platform.access import ApiKeys, RateLimit, WebhookLog, event_id, sign
from .platform.adapters import Mock
from .platform.audit import Audit
from .platform.auth import Forbidden, Roles
from .platform.jobs import Jobs, Permanent
from .platform.store import Conflict, Store

log = logging.getLogger("voice")

PERMISSIONS = {
    "campaign.draft": ["Practice manager", "Admin"],
    "campaign.approve": ["Practice manager"],
    "campaign.start": ["Front desk", "Practice manager"],
    "lead.intake": ["Service"],
    "prompt.promote": ["Practice manager"],
    "errors.manage": ["Admin"],
    "settings.edit": ["Admin"],
    "callbacks.work": ["Front desk", "Practice manager"],
    "keys.manage": ["Admin"],
    "webhooks.manage": ["Admin"],
    "export": ["Practice manager", "Admin"],
    "read": ["Front desk", "Practice manager", "Admin", "Viewer"],
}
WORDS = {"campaign.draft": "draft campaigns", "campaign.approve": "approve campaigns", "campaign.start": "start campaigns",
         "lead.intake": "submit web leads", "prompt.promote": "promote a prompt version", "errors.manage": "manage the error queue",
         "settings.edit": "change settings", "callbacks.work": "work the callback queue", "keys.manage": "manage API keys",
         "webhooks.manage": "manage webhooks", "export": "export data"}
USERS = {"rosa": {"name": "Rosa Mendes", "role": "Front desk"}, "helen": {"name": "Helen Okafor", "role": "Practice manager"},
         "omar": {"name": "Omar Haddad", "role": "Admin"}, "ivy": {"name": "Ivy Chen", "role": "Viewer"},
         "forms": {"name": "Website forms (service account)", "role": "Service"}}
DEFAULT_SETTINGS = {"provider": "twilio", "window_start": 9, "window_end": 20, "max_attempts": 3, "spacing_hours": 4,
                    "prompt_version": "v1", "caller_id": "+15555550100",
                    "twilio_auth_token": "demo-twilio-token", "vapi_secret": "demo-vapi-secret", "retell_api_key": "demo-retell-key",
                    "callback_grace_minutes": 30, "drift_min_days": 3, "rate_per_minute": 120, "alert_channel": "#front-desk"}
LIMITS = {"window_start": (0, 23), "window_end": (1, 24), "max_attempts": (1, 6), "spacing_hours": (1, 48),
          "callback_grace_minutes": (5, 240), "drift_min_days": (2, 14), "rate_per_minute": (10, 10000)}
EVENTS = ("call.handoff", "callback.created", "callback.overdue", "booking.created", "quality.drift")
SECRET = {"twilio": "twilio_auth_token", "vapi": "vapi_secret", "retell": "retell_api_key"}
SECRET_ENV = {"twilio": "TWILIO_AUTH_TOKEN", "vapi": "VAPI_SERVER_SECRET", "retell": "RETELL_API_KEY"}
ENV = {"twilio": ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN"], "vapi": ["VAPI_API_KEY", "VAPI_PHONE_NUMBER_ID"], "retell": ["RETELL_API_KEY"],
       "calendar": ["GOOGLE_CALENDAR_TOKEN or CALCOM_API_KEY"], "hubspot": ["HUBSPOT_TOKEN"], "sms": ["TWILIO_AUTH_TOKEN"],
       "slack": ["SLACK_BOT_TOKEN"], "webhooks": ["(per subscription)"]}


class Outbound(Mock):
    """Outgoing webhooks (POST to the practice's own URLs). Mock: records each delivery; a URL can be told to fail."""

    def __init__(self, name):
        super().__init__(name)
        self.failing = {}

    def call(self, op, **kw):
        url = kw.get("url", "")
        if os.environ.get("VOICE_SEND_WEBHOOKS") == "1":
            try:
                status = netguard.post(url, kw["body"].encode(), kw["headers"])
            except netguard.Blocked as e:
                raise Permanent(str(e))
            except OSError as e:
                raise ConnectionError(f"{type(e).__name__} talking to the webhook address")
            self.calls.append({"op": op, "url": url, "status": status})
            if status >= 500 or status in (408, 429):
                raise ConnectionError(f"the webhook address answered {status}")
            if status >= 300:
                raise Permanent(f"the webhook address answered {status}")
            return {"status": status}
        if self.failing.get(url):
            self.failing[url] -= 1
            super().call(op, **kw)
            raise ConnectionError(f"{url} answered 502")
        return super().call(op, **kw)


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
    def __init__(self, store=None, demo=None):
        """demo: allow the X-User header and the published demo webhook secrets. Off unless VOICE_AUTH=demo."""
        self.demo = os.environ.get("VOICE_AUTH") == "demo" if demo is None else demo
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
                         "calendar": Idem("Google Calendar", "EVT"), "hubspot": Idem("HubSpot CRM", "NOTE"), "sms": Idem("Twilio SMS", "SM"),
                         "slack": Idem("Slack", "MSG"), "webhooks": Outbound("Outgoing webhooks")}
        self.keys = ApiKeys(self.s, self.roles)
        self.hooks = WebhookLog(self.s)
        self.limits = RateLimit(self.s.clock, per_minute=int(os.environ.get("VOICE_RATE_PER_MINUTE") or 120))
        self.allow_user_header = self.demo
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

        @self.jobs.handler("slack.alert")
        def slack(p, job):
            r = self.adapters["slack"].call("chat.postMessage", key=p["key"], channel=p["channel"], text=p["text"])
            return {"ts": r["ref"]}

        @self.jobs.handler("webhook.deliver")
        def deliver(p, job):
            sub = self.s.x("SELECT * FROM subscriptions WHERE id=?", (p["sub"],)).fetchone()
            if sub is None or sub["disabled_at"]:
                raise Permanent("subscription removed")
            body = json.dumps({"id": p["id"], "event": p["event"], "data": p["data"]}, sort_keys=True).encode()
            ts = str(int(self.s.clock()))
            return self.adapters["webhooks"].call("post", url=sub["url"], body=body.decode(), headers={
                "X-Switchboard-Event": p["event"], "X-Switchboard-Timestamp": ts, "X-Switchboard-Signature": sign(sub["secret"], ts, body)})

        @self.jobs.handler("outbox.send")
        def send(p, job):
            from .integrations import deliver
            r = deliver(p["entry"])
            if r["status"].startswith("failed"):
                raise ConnectionError(f"{r['system']}: {r['status']}")
            return {"system": r["system"], "status": r["status"]}

        @self.jobs.handler("callbacks.sla")
        def sla(p, job):
            return self.check_callbacks()

        @self.jobs.handler("quality.daily")
        def quality(p, job):
            return self.check_quality(p["day"])

    # ---------- helpers ----------
    def _secret(self, provider):
        """The platform's webhook secret: the environment first, then the setting. The demo values are in this public
        repository, so outside the demo they count as no secret at all and every webhook is refused."""
        key = SECRET[provider]
        value = (None if self.demo else os.environ.get(SECRET_ENV[provider])) or self.s.setting(key)
        return value if self.demo or value != DEFAULT_SETTINGS[key] else ""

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
        from datetime import timezone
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
        self.clinic.now = local_time(now, self.clinic.data["timezone"])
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
        if provider not in SECRET:
            raise KeyError(provider)
        if not PV.verify(provider, self._secret(provider), headers, body, url):
            self.hooks.log(provider, event_id(provider, headers, body), "rejected", "bad signature")
            self.audit.record(provider, "webhook.rejected", f"provider:{provider}", {"why": "bad signature"}, role="Service")
            raise PermissionError("bad signature")
        eid = event_id(provider, headers, body)
        try:
            evs = PV.normalize(provider, body)
        except (KeyError, TypeError, ValueError, AttributeError):
            self.hooks.log(provider, eid, "rejected", "unreadable event")
            raise ValueError("the event could not be read")
        with self.s.tx():  # marked as handled only together with what it caused, so a crash in between is retried
            if not self.hooks.once(provider, eid):
                return {"duplicate": True, "event_id": eid}
            for e in evs:
                n = sum(self.s.counts("events").values()) + 1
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

    # ---------- inbound calls ----------
    def record_call(self, r, location, source="live"):
        """Store a finished inbound call (from the live webhook, a recording or the simulator) and start
        what it promised: a callback in the queue, a hand-off alert, webhooks for the practice's systems.
        One transaction: a call is never stored without the callback it promised."""
        with self.s.tx():
            return self._record_call(r, location, source)

    def _record_call(self, r, location, source):
        cid = r["id"]
        if self.s.get("calls", cid):
            return self.s.get("calls", cid)
        review = []
        if r.get("mistakes"):
            review.append(f"{len(r['mistakes'])} model mistake(s) caught by code")
        if r.get("summary_problems"):
            review.append("summary rewritten by code")
        if W._noisy(r):
            review.append("noisy line")
        if any(e.get("barge_in") for e in r.get("events", [])):
            review.append("caller cut in during the options")
        ms = W._answer_ms(r)
        rec = {"id": cid, "at": r["at"], "location": location, "source": source, "kind": r.get("kind"), "title": r.get("title"),
               "outcome": r["outcome"], "caller_id": r.get("caller_id"), "lang": r.get("lang", "en"), "after_hours": bool(r.get("after_hours")),
               "seconds": r.get("seconds"), "booking": r.get("booking"), "handoff": r.get("handoff"), "callback": r.get("callback"),
               "summary": r.get("summary"), "summary_source": r.get("summary_source"), "review": review,
               "answer_ms": {"median": sorted(ms)[len(ms) // 2] if ms else None, "max": max(ms) if ms else None},
               "events": r.get("events", [])}
        self.s.put("calls", cid, rec, status=r["outcome"])
        if r.get("callback"):
            self._promise(cid, location, r["callback"], r["at"])
        if r.get("handoff"):
            h = r["handoff"]
            self.emit("call.handoff", {"call": cid, "location": location, "reason": h["reason"], "priority": h["priority"], "to": h["to"]}, key=cid)
            if h["priority"] == "urgent":
                self.jobs.enqueue("slack.alert", {"key": f"handoff:{cid}", "channel": self.s.setting("alert_channel"),
                                                  "text": f"Urgent call {cid} at {location} ({h['reason'].replace('_', ' ')}) sent to {h['to']}"},
                                  key=f"slack:handoff:{cid}")
        if r.get("booking"):
            b = r["booking"]
            self.emit("booking.created", {"call": cid, "location": location, "booking": b.get("id"), "service": b.get("service"),
                                          "start": b.get("start")}, key=cid)
        return self.s.get("calls", cid)

    def queue_outbox(self, entries):
        """The calendar, CRM and text requests of a finished call, one job each: a failure is retried and never undoes a booking."""
        for i, e in enumerate(entries):
            self.jobs.enqueue("outbox.send", {"entry": e, "call": e["call_id"]}, key=f"outbox:{e['call_id']}:{i}:{e['action']}", max_attempts=6)

    def _promise(self, cid, location, cb, at):
        cbid = f"CB-{301 + sum(self.s.counts('callbacks').values())}"
        reason = cb.get("reason")
        row = {"id": cbid, "call": cid, "location": location, "phone": cb.get("phone"), "reason": reason, "priority": W.priority(reason),
               "due": cb["due"], "state": "open", "promised_at": at}
        self.s.put("callbacks", cbid, row, status="open")
        self.audit.record("agent", "callback.promised", f"callback:{cbid}", {"call": cid, "due": cb["due"], "priority": row["priority"]}, role="system")
        self.emit("callback.created", {k: row[k] for k in ("id", "call", "location", "reason", "priority", "due")}, key=cbid)
        return row

    def transfer_missed(self, cid, callback, events=None):
        """A recorded hand-off that nobody picked up: the call now ends in a callback. Repeats change nothing."""
        with self.s.tx():
            row = self.s.get("calls", cid)
            if row is None:
                raise KeyError(cid)
            if row.get("callback"):
                return row["callback"]
            cur = {k: v for k, v in row.items() if not k.startswith("_")} | {"callback": callback, "outcome": "callback"}
            if events is not None:
                cur["events"] = events
            self.s.put("calls", cid, cur, status="callback")
            cb = self._promise(cid, cur["location"], callback, cur["at"])
            self.jobs.enqueue("slack.alert", {"key": f"unanswered:{cid}", "channel": self.s.setting("alert_channel"),
                                              "text": f"Nobody picked up call {cid} at {cur['location']} ({(callback.get('reason') or '').replace('_', ' ')}): "
                                                      f"callback {cb['id']} is {cb['priority']}"}, key=f"slack:unanswered:{cid}")
            return callback

    def calls(self, who, outcome=None, location=None, q=None, review=False, day=None, limit=50, offset=0):
        self._need(who, "read", "calls")
        qq = (q or "").lower().strip()

        def keep(c):
            if location and c["location"].lower() != location.lower():
                return False
            if review and not c["review"]:
                return False
            if day and not c["at"].startswith(day):
                return False
            if qq:
                text = " ".join([c["id"], c.get("summary") or "", c.get("title") or ""] + [e.get("text") or "" for e in c["events"]]).lower()
                return all(w in text for w in qq.split())
            return True
        pg = self.s.page("calls", status=outcome, where=keep, limit=min(int(limit), 200), offset=int(offset))
        pg["items"] = sorted(({k: v for k, v in c.items() if k not in ("events", "_version")} | {"version": c["_version"]} for c in pg["items"]),
                             key=lambda c: c["at"], reverse=True)
        return pg

    def call(self, who, cid):
        self._need(who, "read", f"call:{cid}")
        c = self.s.get("calls", cid)
        if c is None:
            raise KeyError(cid)
        return c

    # ---------- callback queue ----------
    def _local_now(self):
        return local_time(self._now(), self.clinic.data["timezone"])

    def callbacks(self, who, state=None):
        self._need(who, "read", "callbacks")
        rows = [{k: v for k, v in c.items() if k != "_version"} | {"version": c["_version"]} for c in self.s.list("callbacks", limit=5000)]
        if state:
            rows = [c for c in rows if c["state"] == state]
        if state == "done":
            return rows
        return W.ordered(rows, self._local_now()) + ([c for c in rows if c["state"] == "done"] if not state else [])

    def work_callback(self, who, cbid, action, note="", expect_version=None, at=None):
        self._need(who, "callbacks.work", f"callback:{cbid}")
        if action not in ("claim", "done", "release"):
            raise KeyError(action)
        note = str(note or "").strip()[:1000]
        row = self.s.get("callbacks", cbid)
        if row is None:
            raise KeyError(cbid)
        if expect_version is not None and row["_version"] != expect_version:
            who_has = f" ({self.roles.user(row['claimed_by'])['name']} {row['state']} it)" if row.get("claimed_by") else ""
            raise Conflict(f"callback {cbid} changed since you loaded it{who_has}")
        cur = {k: v for k, v in row.items() if not k.startswith("_")}
        if action == "claim":
            if cur["state"] != "open":
                raise ValueError(f"callback is {cur['state']}" + (f" by {self.roles.user(cur['claimed_by'])['name']}" if cur.get("claimed_by") else ""))
            cur |= {"state": "claimed", "claimed_by": who}
        elif action == "done":
            if cur["state"] == "done":
                raise ValueError("callback is already done")
            if cur["state"] == "claimed" and cur.get("claimed_by") != who and self._role(who) != "Practice manager":
                self._deny(who, "callbacks.work", f"callback:{cbid}", f"{self.roles.user(cur['claimed_by'])['name']} is calling this person")
            cur |= {"state": "done", "done_by": who, "note": note, "done_at": at or self._local_now().strftime("%Y-%m-%dT%H:%M")}
        elif action == "release":
            if cur["state"] != "claimed":
                raise ValueError(f"callback is {cur['state']}")
            if cur.get("claimed_by") != who and self._role(who) != "Practice manager":
                self._deny(who, "callbacks.work", f"callback:{cbid}", f"{self.roles.user(cur['claimed_by'])['name']} is calling this person")
            cur |= {"state": "open", "claimed_by": None}
        # always against the version just read: two people clicking at once can't both win
        version = self.s.put("callbacks", cbid, cur, status=cur["state"], expect_version=row["_version"])
        self.audit.record(who, f"callback.{action}", f"callback:{cbid}", {"note": note} if note else {}, role=self._role(who))
        return cur | {"version": version}

    def check_callbacks(self):
        """Escalate every promised callback that is past due by more than the grace period, once."""
        now, grace = self._local_now(), int(self.s.setting("callback_grace_minutes"))
        rows = [{k: v for k, v in c.items() if not k.startswith("_")} for c in self.s.list("callbacks", limit=5000)]
        out = []
        for c in W.overdue(rows, now, grace):
            with self.s.tx():  # re-read: someone may have claimed or closed it since the list was loaded
                c = {k: v for k, v in self.s.get("callbacks", c["id"]).items() if not k.startswith("_")}
                if c["state"] == "done" or c.get("escalated"):
                    continue
                c["escalated"] = now.strftime("%Y-%m-%dT%H:%M")
                self.s.put("callbacks", c["id"], c, status=c["state"])
            late = round((now - datetime.strptime(c["due"], "%Y-%m-%dT%H:%M")).total_seconds() / 60)
            self.audit.record("system", "callback.overdue", f"callback:{c['id']}", {"late_minutes": late, "priority": c["priority"]}, role="system")
            self.jobs.enqueue("slack.alert", {"key": f"overdue:{c['id']}", "channel": self.s.setting("alert_channel"),
                                              "text": f"Callback {c['id']} ({c['priority']}, {c['location']}) promised for {c['due']} is {late} min late"},
                              key=f"slack:overdue:{c['id']}")
            self.emit("callback.overdue", {"id": c["id"], "call": c["call"], "priority": c["priority"], "late_minutes": late}, key=c["id"])
            out.append(c["id"])
        return {"escalated": out}

    # ---------- quality drift ----------
    def quality(self, who=None):
        if who:
            self._need(who, "read", "quality")
        by_day = {}
        for c in self.s.list("calls", limit=100000):
            by_day.setdefault(c["at"][:10], []).append(c)
        return W.drift(by_day, {"min_days": int(self.s.setting("drift_min_days"))})

    def check_quality(self, day):
        flagged = [r for r in self.quality() if r["day"] == day and r["flagged"]]
        for r in flagged:
            self.audit.record("system", "quality.drift", f"day:{day}", {"metric": r["metric"], "why": r["why"], "calls": r["calls"][:10]}, role="system")
            self.jobs.enqueue("slack.alert", {"key": f"drift:{day}:{r['metric']}", "channel": self.s.setting("alert_channel"),
                                              "text": f"{day}: {r['label']} {r['why']}. Calls: {', '.join(r['calls'][:6])}"},
                              key=f"slack:drift:{day}:{r['metric']}")
            self.emit("quality.drift", {"day": day, "metric": r["metric"], "value": r["value"], "baseline": r["baseline"], "calls": r["calls"]},
                      key=f"{day}:{r['metric']}")
        return {"day": day, "flagged": [r["metric"] for r in flagged]}

    def schedule(self):
        """What the worker runs on its tick: the callback SLA check every 5 minutes and yesterday's quality check once a day."""
        now = self._local_now()
        slot = now.strftime("%Y-%m-%dT%H:") + f"{now.minute // 5 * 5:02d}"
        self.jobs.enqueue("callbacks.sla", {}, key=f"sla:{slot}")
        day = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        self.jobs.enqueue("quality.daily", {"day": day}, key=f"quality:{day}")

    # ---------- outgoing webhooks ----------
    def subscribe(self, who, url, events):
        self._need(who, "webhooks.manage", "subscriptions")
        netguard.check_url(url)
        bad = [e for e in events if e not in EVENTS] if isinstance(events, list) and all(isinstance(e, str) for e in events) else ["?"]
        if bad or not events:
            raise ValueError(f"unknown events {bad}; choose from {list(EVENTS)}")
        secret = "whsec_" + self.keys.token(18)
        cur = self.s.x("INSERT INTO subscriptions (url, events, secret, created_by, created_at) VALUES (?,?,?,?,?)",
                       (url, json.dumps(sorted(events)), secret, who, self.s.clock()))
        self.audit.record(who, "webhook.subscribed", f"subscription:{cur.lastrowid}", {"url": url, "events": sorted(events)}, role=self._role(who))
        return {"id": cur.lastrowid, "url": url, "events": sorted(events), "secret": secret}

    def unsubscribe(self, who, sub_id):
        self._need(who, "webhooks.manage", f"subscription:{sub_id}")
        if self.s.x("UPDATE subscriptions SET disabled_at=? WHERE id=? AND disabled_at IS NULL", (self.s.clock(), sub_id)).rowcount != 1:
            raise KeyError(sub_id)
        self.audit.record(who, "webhook.unsubscribed", f"subscription:{sub_id}", {}, role=self._role(who))

    def subscriptions(self):
        return [dict(r, events=json.loads(r["events"]), secret=r["secret"][:9] + "…") for r in self.s.x("SELECT * FROM subscriptions ORDER BY id")]

    def emit(self, event, data, key):
        """Queue one signed delivery per active subscription; the key makes a repeat of the same event a no-op."""
        for sub in self.s.x("SELECT id, events FROM subscriptions WHERE disabled_at IS NULL").fetchall():
            if event in json.loads(sub["events"]):
                eid = f"{event}:{key}"
                self.jobs.enqueue("webhook.deliver", {"sub": sub["id"], "event": event, "id": eid, "data": data},
                                  key=f"wh:{sub['id']}:{eid}", max_attempts=5)

    # ---------- keys and exports ----------
    def create_key(self, who, user, label):
        self._need(who, "keys.manage", "keys")
        k = self.keys.create(user, label, who)
        self.audit.record(who, "key.created", f"key:{k['id']}", {"user": user, "label": label}, role=self._role(who))
        return k

    def revoke_key(self, who, key_id):
        self._need(who, "keys.manage", f"key:{key_id}")
        if not self.keys.revoke(key_id):
            raise KeyError(key_id)
        self.audit.record(who, "key.revoked", f"key:{key_id}", {}, role=self._role(who))

    def export_csv(self, who, what):
        self._need(who, "export", f"export:{what}")
        if what == "calls":
            rows = [{"id": c["id"], "at": c["at"], "location": c["location"], "outcome": c["outcome"], "caller_id": c.get("caller_id") or "",
                     "handoff": (c.get("handoff") or {}).get("reason", ""), "booking": (c.get("booking") or {}).get("start", ""),
                     "review": "; ".join(c["review"]), "summary": c.get("summary") or ""} for c in self.s.list("calls", limit=100000)]
        elif what == "callbacks":
            rows = [{k: c.get(k, "") or "" for k in ("id", "call", "location", "priority", "reason", "due", "state", "claimed_by", "done_by", "escalated", "note")}
                    for c in self.s.list("callbacks", limit=100000)]
        elif what == "audit":
            rows = [{k: e[k] for k in ("seq", "actor", "role", "action", "target")} for e in self.audit.entries(limit=100000)]
        else:
            raise KeyError(what)
        self.audit.record(who, "export", f"export:{what}", {"rows": len(rows)}, role=self._role(who))
        buf = io.StringIO()
        if rows:
            w = csv.DictWriter(buf, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows({k: csv_cell(v) for k, v in r.items()} for r in rows)
        return buf.getvalue()

    # ---------- operations ----------
    def error_action(self, who, job_id, what):
        self._need(who, "errors.manage", f"job:{job_id}")
        getattr(self.jobs, what)(job_id, who)
        return self.jobs.get(job_id)

    def update_setting(self, who, key, value):
        self._need(who, "settings.edit", key)
        if key not in DEFAULT_SETTINGS:
            raise KeyError(key)
        if key in LIMITS:
            lo, hi = LIMITS[key]
            try:
                value = int(value)
            except (TypeError, ValueError):
                raise ValueError(f"{key} must be a whole number")
            if not lo <= value <= hi:
                raise ValueError(f"{key} must be between {lo} and {hi}")
        if key == "provider" and value not in SECRET:
            raise ValueError(f"provider must be one of {sorted(SECRET)}")
        if key in ("caller_id", "alert_channel", "prompt_version", *SECRET.values()) and not (isinstance(value, str) and 0 < len(value) <= 200):
            raise ValueError(f"{key} must be text")
        if key == "prompt_version":
            raise ValueError("a prompt version goes live through the regression suite, not here")
        old = self.s.setting(key)
        self.s.set_setting(key, value)
        if key == "rate_per_minute":
            self.limits.per_minute = value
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
                "settings": {k: ("(set)" if k in SECRET.values() else self.s.setting(k)) for k in DEFAULT_SETTINGS},
                "review": [{"id": c["id"], "review": c["review"], "location": c["location"], "at": c["at"]} for c in self.s.list("calls", limit=100000) if c["review"]],
                "limits": {k: list(v) for k, v in LIMITS.items()}, "event_types": list(EVENTS),
                "queue_view": getattr(self, "queue_view", None), "schema_version": self.s.schema_version(), "keys": self.keys.list(), "subscriptions": self.subscriptions(),
                "webhook_events": self.hooks.recent(100), "callbacks": [{k: v for k, v in c.items() if k != "events"} for c in self.callbacks("omar")],
                "quality": self.quality(), "alerts": [dict(c) for c in self.adapters["slack"].calls],
                "deliveries": [dict(c) for c in self.adapters["webhooks"].calls]}


def csv_cell(v):
    """What a caller said must not run as a formula when the export is opened in a spreadsheet."""
    s = str(v)
    return "'" + s if s[:1] in "=+-@\t\r" and s and not s.lstrip("+-").replace(".", "", 1).isdigit() else v


def inbound_week(svc, calls, tick):
    """The week's inbound calls, as the live webhook would have stored them, and Monday morning's queue."""
    import base64
    import random
    rnd = random.Random(11)  # the recorded demo is rebuilt in CI and must come out the same
    svc.keys.token = lambda n: base64.urlsafe_b64encode(bytes(rnd.randrange(256) for _ in range(n))).rstrip(b"=").decode()
    svc.subscribe("omar", "https://hooks.maplestreet.example/switchboard", list(EVENTS))
    svc.adapters["webhooks"].failing["https://hooks.maplestreet.example/switchboard"] = 1
    svc.create_key("omar", "forms", "Website booking form")
    old = svc.create_key("omar", "ivy", "Reporting spreadsheet (replaced)")
    svc.revoke_key("omar", old["id"])
    for c, source in sorted(calls, key=lambda x: x[0]["at"]):
        svc.record_call(c, c.get("location") or "Downtown", source)
    # the front desk worked the week's callbacks; the ones promised for Friday evening onward are still open
    for cb in svc.callbacks("rosa", state="open"):
        if cb["due"] < "2026-11-20T17:00":
            svc.work_callback("rosa", cb["id"], "claim")
            back = (datetime.strptime(cb["due"], "%Y-%m-%dT%H:%M") + timedelta(minutes=12)).strftime("%Y-%m-%dT%H:%M")
            svc.work_callback("rosa", cb["id"], "done", note="called back, sorted on the phone", at=back)
    for day in sorted({c["at"][:10] for c, _ in calls}):
        svc.check_quality(day)
    svc.jobs.run_due()


def demo_run(path=":memory:", evals=None, calls=None):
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
    svc = Service(Store(path, clock=lambda: clock[0]), demo=True)
    tick = lambda s: clock.__setitem__(0, clock[0] + s)  # noqa: E731
    if calls is None:
        from .evals import run_all
        data = run_all()
        calls = [(c, "recorded") for c in data["day"]["calls"]] + [(c, "simulated") for c in data["week"]["calls"]]
    from .sim import weekend_calls
    calls = list(calls) + [(c, "simulated") for c in weekend_calls()]
    inbound_week(svc, calls, tick)
    # 08:00 Monday: one urgent callback taken at once; a second person's click on the same row is refused
    queue = svc.callbacks("rosa", state="open")
    if queue:
        first = queue[0]
        svc.work_callback("rosa", first["id"], "claim", expect_version=first["version"])
        try:
            svc.work_callback("helen", first["id"], "claim", expect_version=first["version"])
        except Conflict as e:
            log.info("claim refused", extra={"ctx": {"who": "helen", "why": str(e)}})
        svc.work_callback("rosa", first["id"], "done", note="called back: wanted to talk about the bill, sorted")
    if len(queue) > 1:
        svc.work_callback("helen", queue[1]["id"], "claim")
    svc.schedule()
    svc.jobs.run_due()
    smp0 = PV.samples()
    svc.webhook("vapi", {"x-vapi-secret": svc.s.setting("vapi_secret")}, smp0["vapi"])  # the same event twice: Vapi retried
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
        if clock[0] < 1795438800.0 + 3 * 3600:  # the morning's callback SLA checks
            svc.schedule()
        if clock[0] == 1795438800.0 + 90 * 60:  # 09:30: Rosa takes the silent line from Saturday evening
            silent = [c for c in svc.callbacks("rosa", state="open") if c["reason"] == "silence"]
            if silent:
                svc.work_callback("rosa", silent[0]["id"], "claim", expect_version=silent[0]["version"])
        if clock[0] == 1795438800.0 + 110 * 60:  # what the front desk's queue looks like at 09:50
            svc.queue_view = {"at": svc._local_now().strftime("%Y-%m-%dT%H:%M"), "rows": svc.callbacks("rosa")}
        if clock[0] == 1795438800.0 + 40 * 60 and len(queue) > 1:
            svc.work_callback("helen", queue[1]["id"], "done", note="left a voicemail and texted the booking link")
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
