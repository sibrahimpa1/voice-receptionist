# Voice receptionist

A phone agent for a small practice. It answers questions from the practice's own knowledge base, finds free slots and books them into the real calendar, moves existing appointments, and hands the call to a person when it should. The model proposes what to say; code decides what may be booked, what may be said and when a human takes over.

**Live demo:** https://sibrahimpa1.github.io/voice-receptionist/

The demo replays a day of ten recorded calls at a made-up dental practice on one shared calendar. Open any call to read it or press **Play call** to hear it in the browser. No API key is needed for the demo or the tests.

![Overview](docs/screenshots/overview.png)

## What it does

- **Books only real slots.** Free times come from the calendar code (opening hours, holidays, which provider does which service, lead time, buffers). The model can only pick a slot that was offered in this call.
- **Reads back before booking.** Nothing is booked until the caller has a name, a valid phone number and has said yes to a full read-back.
- **Answers from the knowledge base.** Every price, number or time in an answer must appear in the section it cites. If not, the agent reads the section out instead.
- **Knows when to hand off.** Emergency words (swelling, bleeding, a knocked-out tooth), a request for a person or an upset caller go straight to the front desk, before the model runs. Medical questions get a fixed refusal and an offer to book.
- **Writes a checked CRM note.** After the call the model writes a one-line summary; code rejects it if it names a day or time that was not booked, and writes its own.
- **Runs on a real phone line.** A small FastAPI webhook speaks Twilio's TwiML (`<Gather input="speech">`, `<Dial>` for handoff), using the same call logic as the demo.

| A handoff | The calendar after the day |
|---|---|
| ![Emergency call](docs/screenshots/call-emergency.png) | ![Calendar](docs/screenshots/calendar.png) |

## Run it

```bash
python -m voicedesk demo            # scorecard + site/index.html
python -m voicedesk call C-105      # one call, turn by turn
pip install pytest fastapi httpx && python -m pytest -q
```

Live phone line (needs an Anthropic API key and a Twilio number):

```bash
pip install fastapi uvicorn "anthropic>=1,<2"
export ANTHROPIC_API_KEY=...
VOICEDESK_LIVE=1 uvicorn voicedesk.live:app --port 8000
# Twilio number → Voice → "A call comes in": https://<your tunnel>/voice (HTTP POST)
```

## How it works

```
caller's words ─► guard.precheck ─► emergency / person / upset → <Dial> front desk
                                 └► medical question → fixed reply
               ─► model (Claude, or a recording) proposes {say, tool, args, fields}
               ─► code: validate phone, run the tool, enforce the rules
                     find_slots → calendar      choose → must be an offered slot
                     book → needs a confirmed read-back      answer → grounded in the KB
               ─► reply spoken back (TwiML <Say> + <Gather>)
after the call ─► CRM note + model summary, checked against the booking
```

| File | Role |
|---|---|
| `voicedesk/clinic.py` | Practice data, slot rules, booking and rescheduling |
| `voicedesk/guard.py` | Rules on the caller's words, yes detection, grounding check |
| `voicedesk/agent.py` | One call, turn by turn: tools and the rules around them |
| `voicedesk/summary.py` | CRM note and summary check |
| `voicedesk/evals.py` | Replays the day and scores it |
| `voicedesk/live.py` | Twilio webhook and the Claude model |
| `voicedesk/site.py` | The static dashboard |

## Design choices

- **The model never touches the calendar directly.** It asks for slots or picks an option number; the calendar code is the only thing that can say a time is free.
- **Safety rules run before the model.** An emergency is transferred even if the model would have tried to book a cleaning.
- **Recorded model outputs.** The demo and CI replay real model turns, so they run offline and the same every time. Several recordings contain deliberate model mistakes (an invented time, a booking without confirmation, a made-up price, a wrong day in the summary) to show each rule catching them.
- **Plain TwiML, no Twilio SDK.** Fewer dependencies, and the webhook is easy to test with FastAPI's test client.

## Data

All data is synthetic: the practice, patients, phone numbers and calls are made up.

## License

MIT
