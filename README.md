# Switchboard

A phone agent for a dental group with two practices, and the console its front desk works from. It answers calls, books, moves
and cancels visits in the real calendar, answers questions from each practice's own text, and passes the call to a person when it
should. It also makes calls: reminders, overdue cleanings and new web leads. The model proposes what to say. Code decides what
may be booked, what may be said and who picks up.

**[Open the demo](https://sibrahimpa1.github.io/voice-receptionist/)**: made-up data, no sign-in. What you change stays in your
browser until you reload.

![A call being answered next to the day's calendar](docs/screenshots/today.png)

## What is worth a look

- **Call it yourself.** Test call lets you be the caller, typed or spoken, and shows the offered times and the booking in the day's
  calendar. Try it at 9 pm, from another phone, with "my face is swollen", or against call routing that isn't published yet. It runs on
  a copy of the calendar, so nothing is saved or sent.
- **Call routing you can test before it goes live.** A route is an ordered list of phones with ring times, ending in a callback. A
  draft is checked, replayed against last week's calls and published as a version. A flow that leaves an emergency without a phone
  staffed day and night can't be published.
- **Knowing who is calling.** A visit is heard, moved or cancelled only after the number and date of birth match. From another
  phone the caller also reads back a texted code. After three misses a person takes over and nothing is disclosed.
- **Filling cancelled times.** The waiting list is checked against the real gap and ranked with visible points. The time is
  offered by text to one person at a time and held, so the phone agent can't sell it meanwhile.
- **Rules around the model.** Only times the calendar offered in this call can be booked, after a read-back and a clear yes. A price,
  number or time that isn't in the practice's text is replaced by the text that is.
- **The callback queue.** Every promised callback has a priority and a due time set in code. Two people can't take the same one, and
  a late one alerts Slack once.

![A test call that ended in a booking](docs/screenshots/test-call.png)

| Call routing | A sample call | Filling a cancelled time |
|---|---|---|
| ![Who picks up for each kind of call](docs/screenshots/routing.png) | ![Sample call with audio](docs/screenshots/call.png) | ![Schedule and waiting list](docs/screenshots/schedule.png) |

## Run it

Python 3.9 or newer. The demo and the tests need no key and make no network calls.

```bash
python -m voicedesk demo                # sample calls, a simulated week and the prompt tests; builds site/
python -m voicedesk call C-113          # one call, turn by turn
python -m voicedesk evals               # prompt v1 against v2
pip install pytest "fastapi<0.130" "httpx<0.29" && python -m pytest -q
```

The API and the background worker:

```bash
pip install "fastapi<0.130" "uvicorn<0.40"
VOICE_SERVICE=1 uvicorn voicedesk.api:app --port 8001
python -m voicedesk worker
python -m voicedesk key rosa            # prints an API key once
curl "localhost:8001/api/callbacks?state=open" -H 'X-API-Key: vd_...'
curl -X POST localhost:8001/api/callbacks/CB-309/claim -H 'X-API-Key: vd_...' -H 'If-Match: 3'
```

`docker compose up` starts both. `VOICE_AUTH=demo` accepts an `X-User` header instead of a key, for local use only.

A live phone line needs an Anthropic API key and a Twilio number:

```bash
pip install fastapi uvicorn "anthropic>=1,<2"
export ANTHROPIC_API_KEY=... TWILIO_AUTH_TOKEN=... PUBLIC_URL=https://<your tunnel>
# optional; without these the requests after a call stay a dry run
export TWILIO_ACCOUNT_SID=... TWILIO_NUMBER=... GOOGLE_CALENDAR_TOKEN=... CALCOM_API_KEY=... HUBSPOT_TOKEN=...
VOICEDESK_LIVE=1 uvicorn voicedesk.live:app --port 8000
```

Run `python -m voicedesk worker` next to it, so failed requests are tried again. In Twilio, point "A call comes in" to `/voice` and "Call status changes" to `/status`, both POST. Point incoming texts to
`/api/providers/twilio/sms` on the API.

## How a call runs

```
Twilio speech or keypad ─► POST /turn
  ─► emergency words, English and Spanish ─► the emergency route
  ─► silence, noisy line, interruption, Spanish, "a person please", upset caller, the practice's own phrases ─► route or fixed reply
  ─► the model proposes {say, tool, args}
  ─► code: identity, offered times only, read-back, answers checked against the source text
  ─► speak and listen, transfer, or hang up
after the call ─► checked summary ─► calendar, HubSpot, text message
```

| File | |
|---|---|
| `agent.py`, `guard.py` | One call, turn by turn, and the rules that run before the model |
| `clinic.py` | Practices, slot rules, booking, opening hours |
| `flow.py`, `identity.py`, `openings.py` | Routing, caller identity, cancelled times |
| `rehearsal.py` | Test calls on a copy of the calendar |
| `service.py`, `api.py` | Stored calls, callbacks, campaigns, webhooks; the HTTP API |
| `integrations.py`, `delivery.py` | Requests after a call; sending each one once |
| `outbound.py`, `providers.py` | Calling rules, lead scoring; Twilio, Vapi and Retell |
| `watch.py` | Late callbacks, daily quality drift |
| `live.py` | The Twilio line and the Claude model |
| `platform/` | Store and migrations, jobs, roles, audit log, API keys, rate limits |
| `web/`, `site.py` | The console, and the build into one static page |

## Design choices

- **Safety runs before the model.** Emergency words are checked first on every turn, however noisy the line. Trouble breathing hears
  "call 911" before anything else. A transfer nobody answers moves to the next phone and ends in an urgent callback.
- **A model failure never ends a call.** One bad turn is asked again, the second goes to a person.
- **The calendar is the source of truth.** A failed text or CRM write is retried as a job and never undoes a booking.
- **Intent first, then the request.** What is about to be sent to a calendar, HubSpot or Twilio is saved before it goes out and closed with
  the id that comes back. After a crash or a timeout, the next attempt looks for it there first.
- **Repeats and crashes are safe.** A repeated webhook gets the same answer. A call is stored in one transaction with the callback it
  promised. A job whose worker died is taken over when its lease runs out.
- **Closed by default.** The phone line and every webhook refuse requests without a valid signature. Outgoing webhooks go to public
  https addresses only, checked again when sending. API keys are stored hashed, roles are checked on the server, and the audit log
  is a hash chain.
- **Outbound calls have rules.** Calling hours where the patient lives, a do-not-call list, consent for marketing calls, a limit on
  attempts, and no clinical detail on voicemail. A manager approves a campaign before the front desk can start it.
- **A prompt has to earn its place.** A new version goes live only if the prompt tests show it ends at least as many calls right, makes
  no more mistakes, and every mistake is caught by a rule.
- **The browser uses the same rules.** Routing, the waiting list and test calls are ported to JavaScript for the static demo, and tests
  compare both on the same cases, including several hundred random conversations.

## Limits

- A test call uses simple word rules in place of the model. It shows what the code around the model does, not how well a model
  understands people. Speaking uses the browser's own speech recognition, which may send the audio to the browser's maker.
- The demo model is a scripted stand-in that makes typical mistakes on purpose. Its scores show that the rules catch them, not how a real
  model performs. Timings in the demo are simulated.
- Not run against real services: the Claude model path, texted codes, HubSpot, Google Calendar, Cal.com, Vapi and Retell are built to
  their request formats and tested offline.
- The state of a live call and of a test call is in memory, so the phone line and the API each run as one process. SQLite is the only store.
- After a crash the other system is asked before anything is sent again. That is certain only for Google Calendar, which takes our event
  id. Twilio's message API, HubSpot and Cal.com document no idempotency key for these requests, so they are searched by the text, a
  reference in the note and the booking id. If a record shows up there more than a minute late, a repeat is still possible.
- Reminder and waiting-list texts, Slack alerts and outbound dialling go to stand-ins that record the request; only the requests
  after an inbound call, the texted code and, with `VOICE_SEND_WEBHOOKS=1`, outgoing webhooks are sent for real.
- Moving a visit to a different provider doesn't yet move the event between their two Google calendars.
- Users are a fixed table, and roles apply to both practices.
- It is not certified for health data. Review consent, recording and privacy rules before using it with real patients.

## Data

Practices, patients, phone numbers and calls are made up. The audio uses macOS system voices (`python recordings/make_audio.py`).

## License

MIT. The console ships Plus Jakarta Sans (SIL Open Font License) and Lucide icons (ISC); both licences are in `voicedesk/web/`.
