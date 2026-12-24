# Switchboard: AI voice agent for inbound and outbound calls

Answers calls, books into the real calendar, answers from a knowledge base, qualifies leads and hands
off to a person; calls out for reminders, recall campaigns and new web leads, under calling rules
written in code. It runs on Twilio, Vapi or Retell through one adapter, with background jobs, roles,
approvals, an audit log and evals on simulated calls. The demo client is a phone agent for a dental group with two practices. It answers questions from each practice's knowledge base, books, moves and cancels appointments in the real calendar, and hands the call to a person when it should. After each call it writes the CRM note, updates Google Calendar or Cal.com, and texts the patient. The model proposes what to say; code decides what may be booked, what may be said and when a human takes over.

**Live demo:** https://sibrahimpa1.github.io/voice-receptionist/

The demo opens on Monday morning at the front desk:
- the work queue: callbacks the agent promised over the weekend, ordered by code (who asked for a
  person, who was upset, how late the promise is), each with what the caller said, a suggested
  opening line, claim and done, and a timeline that shows the escalation to Slack;
- the drift watch: last week's calls measured day by day, with Friday's jump in noisy lines flagged
  and the calls behind it listed;
- webhooks and API: signed outgoing webhooks, a platform event handled once though it arrived twice,
  API keys, settings with limits;
- recorded calls you can listen to, with the transcript following along;
- a simulated week of calls at both practices;
- a regression suite comparing two prompt versions;
- the voice-pipeline timings, the callback and review queues, and every API request the calls produced.

No API key is needed for the demo or the tests. A short guided tour starts on the first visit.

![Work queue](docs/screenshots/desk.png)

## Inbound and outbound, on any voice platform

| Part | What it does |
|---|---|
| Inbound | Books, moves and cancels in the real calendar after a read-back, answers from the knowledge base, hands off emergencies and upset callers |
| Outbound | Reminders for tomorrow's visits, recall for overdue cleanings, web leads called within five minutes |
| Calling rules | Calling window in the callee's own timezone, do-not-call list, consent for marketing calls, three attempts four hours apart, a text after the last one |
| Lead qualification | Four questions scored in code: pain to the front desk now, high-value treatment to the treatment coordinator, routine care booked on the call |
| Voice platforms | Twilio, Vapi and Retell webhooks verified with each platform's signature and turned into one event shape; outbound calls started on any of the three |
| Callback queue | Every promised callback stored with a priority set in code, claimed and closed with version checks so two people never call the same patient, escalated once when it runs late |
| Quality drift | A daily check of hand-offs, noisy lines, bookings and slow answers against the days before, with the calls behind any spike |
| Connect | Signed outgoing webhooks with retries, API keys with rate limits, CSV exports, platform webhooks handled once |
| Operations | Jobs with retries and an error queue, campaign approval, a prompt gate tied to the regression suite, roles, a hash-chained audit log |

![Outbound campaigns](docs/screenshots/outbound.png)

## What it does

**Calls**
- **Books only real slots.** Free times come from the calendar code: opening hours, holidays, which provider does which service, lead time and buffers. The model can only pick a slot that was offered in this call.
- **Reads back before any change.** Nothing is booked, moved or cancelled until the caller has said yes to a full read-back. A late cancellation mentions the fee from the knowledge base.
- **Answers from the knowledge base.** Every price, number or time in an answer must appear in the section it cites. If not, the agent reads the section out instead.

**Routing**
- **Knows when to hand off.** Emergencies, a request for a person and upset callers go to the front desk before the model runs. Spanish speakers go to the bilingual line.
- **Handles after hours.** Nobody is transferred to an empty office. Emergencies go to the on-call dentist; everything else becomes a callback at the next opening.

**The phone line itself**
- **Silence.** Two prompts with no answer end in a callback to the caller ID.
- **Noise.** Speech recognised with low confidence twice makes the agent offer the keypad.
- **Interruptions.** If the caller cuts in while options are read out, only the options read before the cut count as offered.

**After the call**
- **Checked summaries.** The model writes the CRM summary. Code rejects it if it names a day or time that wasn't booked, and writes its own.
- **Integrations.** Each call produces requests in the exact shape the APIs take: Google Calendar or Cal.com, HubSpot contacts, notes and callback tasks, and a Twilio SMS. Without keys they stay a dry run; with keys they are sent.

| Drift watch | Webhooks and API |
|---|---|
| ![Drift watch](docs/screenshots/quality.png) | ![Webhooks and API](docs/screenshots/hooks.png) |

| A call, with audio and per-turn latency | Evals: prompt v1 vs v2 |
|---|---|
| ![Call](docs/screenshots/call.png) | ![Evals](docs/screenshots/evals.png) |

| Calendar after a week of calls | Voice pipeline |
|---|---|
| ![Calendar](docs/screenshots/calendar.png) | ![Voice](docs/screenshots/voice.png) |

## Run it

```bash
python -m voicedesk demo            # recorded calls + simulated week + evals, builds site/
python -m voicedesk evals           # prompt v1 vs v2 on the regression suite
python -m voicedesk call C-113      # one call, turn by turn
python -m voicedesk worker --once   # one tick of the background worker (the loop runs without --once)
pip install pytest fastapi httpx && python -m pytest -q
```

Live phone line (needs an Anthropic API key and a Twilio number):

```bash
pip install fastapi uvicorn "anthropic>=1,<2"
export ANTHROPIC_API_KEY=... TWILIO_AUTH_TOKEN=... PUBLIC_URL=https://<your tunnel>
# optional; without these the outbox stays a dry run
export GOOGLE_CALENDAR_TOKEN=... CALCOM_API_KEY=... HUBSPOT_TOKEN=...
export TWILIO_ACCOUNT_SID=... TWILIO_AUTH_TOKEN=... TWILIO_NUMBER=...
VOICEDESK_LIVE=1 uvicorn voicedesk.live:app --port 8000
# Twilio number → Voice → "A call comes in": https://<your tunnel>/voice, "Call status changes": /status (both HTTP POST)
```

Operations API and worker (calls, callback queue, quality, campaigns, webhooks, keys, exports):

```bash
pip install "fastapi<0.130" "uvicorn<0.40"
VOICE_SERVICE=1 uvicorn voicedesk.api:app --port 8001      # or: docker compose up (API + worker; `docker compose exec switchboard python -m voicedesk key rosa`)
python -m voicedesk worker                                 # SLA checks, daily drift check, alerts, webhooks
python -m voicedesk key rosa                               # prints a key once; make one for helen or omar the same way
curl localhost:8001/api/callbacks?state=open -H 'X-API-Key: vd_...'
curl -X POST localhost:8001/api/callbacks/CB-309/claim -H 'X-API-Key: vd_...' -H 'If-Match: 3'
curl "localhost:8001/api/calls?outcome=handoff&q=crown" -H 'X-API-Key: vd_...'
curl localhost:8001/api/export/callbacks.csv -H 'X-API-Key: vd_...'
```

Only API keys work by default. `VOICE_AUTH=demo` accepts an `X-User` header instead, for local use. Every
caller is rate-limited (`VOICE_RATE_PER_MINUTE`, 429 with Retry-After).

## Security and failure handling

Each line has a test in `tests/test_hardening.py`.

- **Emergencies are checked first on every turn**, in English and Spanish, however noisy the line. Trouble breathing hears
  "call 911" before anything else. A transfer nobody answers moves on to the on-call dentist, then becomes an urgent callback
  with an alert; the caller is never dropped.
- **A model timeout or malformed output never ends a call.** One failed turn is asked again, the second goes to a person.
- **The phone line and every webhook need a valid signature.** With no secret configured they refuse everything, and the
  demo secrets in this repository open nothing outside the demo. Set `PUBLIC_URL` when running behind a proxy.
- **Repeated webhooks and crashes are safe.** A repeated turn gets the same answer. A call is stored in one transaction with the
  callback it promised. A job whose worker died is taken over when its lease runs out.
- **Outgoing webhook addresses** must be https and public, checked again at sending time against the address actually connected to.
- **Exports** neutralise spreadsheet formulas; bodies are size-limited; errors show no internals; containers don't run as root.

## Call routing

`voicedesk/flow.py`. A route is an ordered list of phones per reason, each with its own staffed hours and ring time, ending in
a callback. The practice manager edits a draft, replays stored calls through it (with any phone set to "nobody picks up"), and
publishes it as a new version. Publishing is refused while a route ends in silence, has a step nobody can reach, or keeps an
emergency from a phone that is staffed day and night. A call keeps the version it started with. Any version can be restored,
and is checked again first. A practice can add its own routes on phrases callers say; an emergency always goes first.

## Who is calling

`voicedesk/identity.py`. An appointment is heard, moved or cancelled only after the number and the patient's date of birth
match. From another phone the caller also reads back a code texted to the number on the visit. Three misses in a call, or five
on one number in a day, go to a person with nothing disclosed. Dates of birth and codes are masked in the transcript.

## Cancelled times

`voicedesk/openings.py`. A cancellation or a move frees a time. The waiting list is checked against the real gap: provider,
length, days and hours, notice. Those who fit are ranked with points a person can check, the others are listed with the reason.
The time is offered by text to one person at a time and held for them, so the phone agent can't sell it meanwhile. No reply or
a no goes to the next. A late yes counts only while the time is still free. Undoing the cancellation withdraws the offer.

## Inbound calls in the service

Every finished call, whether from the live Twilio line, a recording or the simulator, is stored by
`Service.record_call`: transcript, outcome, booking, hand-off, summary and review flags.

- **Callback queue.** A promised callback gets a priority from why the call couldn't be finished
  (emergency first, then a caller who asked for a person or was upset, then silent or noisy lines and
  language), and a due time at the next opening. The queue is ordered by priority and then by how
  late the promise is. Claim, release and done take an `If-Match` version: a second person who
  loaded the same list gets a 409 instead of calling the same patient. Front desk and practice
  manager can work it; only the manager can close a callback someone else claimed.
- **Late promises escalate once.** The worker checks every five minutes. A callback past its due time
  by more than the grace period (30 minutes, a setting) goes to Slack and fires a
  `callback.overdue` webhook, once.
- **Quality drift** (`voicedesk/watch.py`). Each morning yesterday's calls are measured: share handed
  to a person, share with a noisy line, share of booking calls that ended booked, and the 90th
  percentile time to answer. A day is flagged only when it is worse than the earlier days' average
  by twice their spread and by a minimum that matters; days with fewer than ten calls are not judged.
  The alert names the calls behind it.
- **Outgoing webhooks.** `call.handoff`, `callback.created`, `callback.overdue`, `booking.created`
  and `quality.drift`, each a job with retries, signed with HMAC-SHA256 over `timestamp.body`
  (`X-Switchboard-Signature`, `X-Switchboard-Timestamp`), with a stable event id so a retry can be
  dropped by the receiver.
- **Platform webhooks are handled once.** Twilio's idempotency token, or a hash of the body for Vapi
  and Retell, goes into a table with a unique index, so a retried event is logged as a duplicate
  and ignored, even with two workers.
- **Schema and settings.** Ordered migrations recorded in the database; settings have ranges and are
  refused with 422 outside them; API keys are stored hashed and can be revoked.

## The outbound service

`voicedesk/service.py` runs on the shared platform in `voicedesk/platform` (SQLite store, ready
for Postgres; jobs; roles; audit; adapters; logs).

- **Campaigns** are drafted, approved by the practice manager and then started by the front desk.
  The front desk cannot approve, and a viewer cannot start; both refusals are audited.
- **Every number is checked before it rings** (`outbound.py`): the calling window (09:00 to 20:00 in
  the callee's timezone, Monday to Saturday, never on a practice holiday), the do-not-call list, a
  real number, consent for marketing calls, and the patient's channel preference. A reminder about a
  visit the patient booked needs no marketing consent; a recall call does.
- **Each dial is a job** keyed by contact and attempt. A platform outage retries the same attempt; no
  answer schedules the next attempt four hours later inside the window; a dead number goes to the
  error queue and is marked in the CRM.
- **Voicemails carry nothing clinical**: the practice, the first name and the number to call back.
  Code refuses a voicemail that names a service, a time or a body part.
- **After an answered call** the calendar change, the CRM note and the text go out as one job keyed
  by the call, so a retry never repeats them.
- **Platform webhooks** (`providers.py`) are verified before they are read: `X-Twilio-Signature`
  (HMAC-SHA1 of the URL and parameters), Vapi's server secret header, and an HMAC-SHA256 of the
  body for Retell. A forged event is refused and audited.
- **Prompt versions** go live only when the regression suite says the new one ends at least as
  many calls right, makes no more model mistakes, and every mistake is caught by a rule.

| Role | Can |
|---|---|
| Front desk | start approved campaigns, work the callback queue, read everything |
| Practice manager | draft and approve campaigns, promote a prompt version, work and close any callback, export |
| Admin | retry or drop failed jobs, change settings, manage API keys and webhooks, export |
| Viewer | read everything |

The demo Monday (`demo_run`, on a fake clock so the page is the same on every build) shows a
Twilio 503 that recovers, calls held until 09:00 in Eastern and Pacific time, three attempts ending
in a text, a reminder moved to a free slot after a read-back, a recall booking, four contacts blocked
before dialling, a dead number dropped by the admin, three web leads called and routed, signed events
from all three platforms and a forged one refused, and prompt v2 promoted through the gate.

![Platforms](docs/screenshots/platforms.png)

![Jobs, audit and roles](docs/screenshots/system.png)

## How it works

```
Twilio <Gather input="speech dtmf"> ─► POST /turn (SpeechResult, Confidence, Digits, From)
  ─► voice rules: silence → callback · low confidence → keypad · barge-in → trim offered options · Spanish → bilingual line
  ─► guard rules: emergency / person / upset → transfer (after hours: on-call dentist or callback) · medical → fixed reply
  ─► model (Claude, a recording, or the stand-in) proposes {say, tool, args, fields}
  ─► code: validate the phone, run the tool, enforce the rules
        find_slots → calendar · choose → must be offered and heard · book / cancel → needs a confirmed read-back
        answer → grounded in the knowledge base
  ─► <Say> + <Gather>, or <Dial>, or <Hangup/>
after the call ─► checked summary + CRM note ─► outbox: calendar, HubSpot, SMS
```

| File | Role |
|---|---|
| `voicedesk/clinic.py` | Practices, slot rules, booking, moving, cancelling, opening hours |
| `voicedesk/guard.py` | Rules on the caller's words, language, yes detection, grounding check |
| `voicedesk/agent.py` | One call, turn by turn: voice rules, tools, handoff, latency |
| `voicedesk/summary.py` | CRM note and summary check |
| `voicedesk/integrations.py` | Google Calendar, Cal.com, HubSpot and Twilio SMS requests; delivery with keys |
| `voicedesk/sim.py` | Simulated callers, the stand-in model, the week and the regression suite |
| `voicedesk/analytics.py`, `ops.py` | Weekly numbers, last week's queues |
| `voicedesk/watch.py` | Callback priority and lateness, daily quality drift |
| `voicedesk/live.py` | Twilio webhook and the Claude model |
| `voicedesk/site.py` | The static console |
| `recordings/` | Recorded calls, and the script that renders their audio |

## Evals

The regression suite runs simulated callers through the same call engine. They cover:
- every way of booking, moving and cancelling;
- questions on each knowledge-base section;
- emergencies, requests for a person, upset and Spanish-speaking callers;
- silence, a noisy line and interruptions;
- adversarial callers who ask for times that aren't open or try to talk the agent into a closed day.

The suite runs in and out of opening hours, against two prompt versions. The model in the demo is a stand-in that makes the mistakes real models make, at a rate set by the prompt version: invented times, booking before the yes, made-up prices, a wrong day in the summary. The point is to show that the rules catch every one and to measure how much a prompt change reduces them. With an API key the same scenarios run against Claude.

## Design choices

- **The model never touches the calendar directly.** It asks for slots or picks an option number; the calendar code is the only thing that can say a time is free.
- **Safety and routing run before the model.** An emergency is transferred even if the model would have tried to book a cleaning. Those turns also skip the model, so the caller hears an answer in under a second.
- **Recorded and simulated calls.** The demo and CI replay recorded model turns and simulated callers, so they run offline and the same every time.
- **Side effects after the booking.** The calendar is the source of truth. A failed text or CRM write stays in the outbox for a retry and never undoes a booking.
- **Plain TwiML, no Twilio SDK.** Fewer dependencies, and the webhook is easy to test with FastAPI's test client.

## Layout

```
voicedesk/agent.py        the turn engine: tools, read-back, handoff, voice handling
voicedesk/clinic.py       calendar rules and the knowledge base
voicedesk/guard.py        rules that run before the model
voicedesk/sim.py          simulated callers, the week and the regression suite
voicedesk/outbound.py     calling rules, voicemail check, lead qualification
voicedesk/providers.py    Twilio, Vapi and Retell: signatures, events, outbound requests
voicedesk/service.py      inbound calls, callback queue, drift checks, webhooks, campaigns, the demo Monday
voicedesk/watch.py        callback priority, lateness and quality drift, decided in code
voicedesk/api.py          operations API (FastAPI)
voicedesk/live.py         the live Twilio phone line (FastAPI + TwiML)
voicedesk/platform/       store and migrations, jobs, roles, audit, API keys, rate limits, adapters, logs
voicedesk/site.py         the console in site/
data/outbound.json        synthetic outbound lists and the do-not-call list
```

## Data

All data is synthetic: the practices, patients, phone numbers, calls and voices are made up. The call audio is rendered with macOS system voices (`python recordings/make_audio.py`). Latencies in the demo are simulated; the live webhook measures them.

## License

MIT
