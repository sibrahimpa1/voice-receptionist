# Switchboard: AI voice agent for inbound and outbound calls

Answers calls, books into the real calendar, answers from a knowledge base, qualifies leads and hands
off to a person; calls out for reminders, recall campaigns and new web leads, under calling rules
written in code. It runs on Twilio, Vapi or Retell through one adapter, with background jobs, roles,
approvals, an audit log and evals on simulated calls. The demo client is a phone agent for a dental group with two practices. It answers questions from each practice's knowledge base, books, moves and cancels appointments in the real calendar, and hands the call to a person when it should. After each call it writes the CRM note, updates Google Calendar or Cal.com, and texts the patient. The model proposes what to say; code decides what may be booked, what may be said and when a human takes over.

**Live demo:** https://sibrahimpa1.github.io/voice-receptionist/

The demo is the front-desk console:
- recorded calls you can listen to, with the transcript following along;
- a simulated week of calls at both practices;
- a regression suite comparing two prompt versions;
- the voice-pipeline timings, the callback and review queues, and every API request the calls produced.

No API key is needed for the demo or the tests.

![Overview](docs/screenshots/overview.png)

## Inbound and outbound, on any voice platform

| Part | What it does |
|---|---|
| Inbound | Books, moves and cancels in the real calendar after a read-back, answers from the knowledge base, hands off emergencies and upset callers |
| Outbound | Reminders for tomorrow's visits, recall for overdue cleanings, web leads called within five minutes |
| Calling rules | Calling window in the callee's own timezone, do-not-call list, consent for marketing calls, three attempts four hours apart, a text after the last one |
| Lead qualification | Four questions scored in code: pain to the front desk now, high-value treatment to the treatment coordinator, routine care booked on the call |
| Voice platforms | Twilio, Vapi and Retell webhooks verified with each platform's signature and turned into one event shape; outbound calls started on any of the three |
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
pip install pytest fastapi httpx && python -m pytest -q
```

Live phone line (needs an Anthropic API key and a Twilio number):

```bash
pip install fastapi uvicorn "anthropic>=1,<2"
export ANTHROPIC_API_KEY=...
# optional; without these the outbox stays a dry run
export GOOGLE_CALENDAR_TOKEN=... CALCOM_API_KEY=... HUBSPOT_TOKEN=...
export TWILIO_ACCOUNT_SID=... TWILIO_AUTH_TOKEN=... TWILIO_NUMBER=...
VOICEDESK_LIVE=1 uvicorn voicedesk.live:app --port 8000
# Twilio number → Voice → "A call comes in": https://<your tunnel>/voice (HTTP POST)
```

Operations API (campaigns, leads, platform webhooks, error queue, audit):

```bash
pip install "fastapi<0.130" "uvicorn<0.40"
VOICE_SERVICE=1 uvicorn voicedesk.api:app --port 8001      # or: docker compose up
curl -X POST localhost:8001/api/campaigns/draft -H 'X-User: helen'
curl -X POST localhost:8001/api/campaigns/reminders/approve -H 'X-User: helen'
curl -X POST localhost:8001/api/campaigns/reminders/start -H 'X-User: rosa'
```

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
| Front desk | start approved campaigns, read everything |
| Practice manager | draft and approve campaigns, promote a prompt version |
| Admin | retry or drop failed jobs, change settings (platform, calling window, attempts) |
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
| `voicedesk/analytics.py`, `ops.py` | Weekly numbers, callback and review queues |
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
voicedesk/service.py      campaigns, jobs, roles, audit, prompt gate, the demo Monday
voicedesk/api.py          operations API (FastAPI)
voicedesk/live.py         the live Twilio phone line (FastAPI + TwiML)
voicedesk/platform/       store, jobs, roles, audit, adapters, logs
voicedesk/site.py         the console in site/
data/outbound.json        synthetic outbound lists and the do-not-call list
```

## Data

All data is synthetic: the practices, patients, phone numbers, calls and voices are made up. The call audio is rendered with macOS system voices (`python recordings/make_audio.py`). Latencies in the demo are simulated; the live webhook measures them.

## License

MIT
