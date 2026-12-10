# Round 2 audit: gaps against the serious-system bar

Audited 2026-12-10 against the README, the code, the tests, the offline demo and the live demo.

## What already holds
- The call engine (`agent.py`, `clinic.py`, `guard.py`, `summary.py`): read-back before changes, slots only from the calendar code, grounded answers, hand-off rules, after-hours callbacks, checked CRM summaries. Tested and covered by the prompt v1/v2 regression suite.
- Outbound campaigns in `service.py`: draft, approve, start, calling window per timezone, attempts as idempotent jobs, error queue, signed Twilio/Vapi/Retell webhooks, prompt promotion gated by the suite, hash-chained audit log.

## Gaps, biggest first
1. **Inbound calls are not in the service.** The product's main job (answering the phone) only exists in `sim.py` (a simulated week) and in `live.py` (an in-memory webhook). Nothing stores a call, its transcript, its booking or its callback, and the operations API has no call endpoints. The live demo's Calls, Calendar and callback screens are built from simulation output, not from the API.
2. **Callbacks have no workflow.** An after-hours or silent call promises a callback at a time, but nobody can claim it, close it or see that the promise was missed. No priority beyond a label, no escalation.
3. **No quality watch.** A new prompt is gated once by the regression suite, but nothing watches live calls afterwards: a jump in hand-offs, noisy lines or slow answers is only visible by reading charts.
4. **Auth is an `X-User` header** and there are no rate limits. No API keys for the website form or a CRM to call the API.
5. **Webhooks in are verified but not de-duplicated**: Twilio, Vapi and Retell retry, and a retried event is stored twice. No age check on signed bodies.
6. **No outgoing webhooks or notifications** for hand-offs, callbacks and bookings (a practice's own systems or a Slack channel).
7. **No lists or exports**: no paging, filters or search over calls, contacts, jobs or audit; no CSV.
8. **One schema list, no versioned migrations.** Settings can only be changed in code (`update_setting` has no endpoint) and have no range checks.
9. **No worker process** to run the job queue and scheduled checks outside the demo loop.
10. **Demo looks like a generic dashboard**: an overview of KPI cards and charts is the landing page. A front desk works a queue (who to call back, which call needs a look), not a chart, and there is no first-run guide.

Left out on purpose: multi-tenant workspaces (one dental group with two practices is the client here; the practice is already a field on every call).

## Tonight's plan
1. Persist inbound calls: a call record per call (transcript, outcome, booking, hand-off, latency, review flags), stored through the service from the recorded calls, the simulated week and the live webhook; call endpoints with paging, filters and search.
2. Callback queue: callbacks become records with a priority decided in code (emergency, upset caller, promised time), claim and close with version checks, and an SLA watch job that escalates a missed promise once.
3. Versioned migrations, API keys, rate limits, webhook de-duplication by event id (Twilio signs no timestamp, so there is no age check on incoming events; outgoing ones carry a signed timestamp), settings endpoint with range checks.
4. Outgoing webhooks (signed, retried as jobs) and a Slack alert adapter for hand-offs, missed callbacks and drift.
5. Quality drift watch: each day's hand-off rate, noisy-line rate, booking rate and p90 answer time against the trailing baseline, with the calls behind a spike; evals with planted drift.
6. CSV exports, a worker command, Docker Compose service; the demo's landing page becomes the front desk's work queue, with a first-run guide and the new parts visible.
