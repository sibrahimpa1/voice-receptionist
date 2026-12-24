"""python -m voicedesk demo     recorded calls + a simulated week + the regression suite; builds site/
python -m voicedesk call C-105  print one call turn by turn (C-1xx recorded, W-1xxx simulated)
python -m voicedesk evals      compare prompt v1 and v2 on the regression suite
python -m voicedesk worker     run the background jobs: callback SLA checks, daily quality check, Slack alerts,
                               outgoing webhooks, outbound calls (--once for one tick, as in CI)
python -m voicedesk key omar   print a new API key for a user (shown once); the first one has to be made here"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .evals import run_all


def _print_call(c: dict):
    for e in c["events"]:
        if e["who"] in ("caller", "agent"):
            print(f"{e['who']:>6}: {e['text']}")
        else:
            print(f"{'':>8}[{e['who']}] {e.get('rule') or e.get('tool')}: {e.get('detail') or e.get('result')}")
    print(f"\noutcome: {c['outcome']} · summary ({c['summary_source']}): {c['summary']}")


def worker(once: bool, every: float) -> int:
    """Each tick: queue the scheduled checks (idempotent per slot), then run whatever is due."""
    import logging
    import os
    import signal
    import sys
    import threading

    from .platform import logs
    from .platform.store import Store
    from .service import Service

    logs.setup(stream=sys.stdout)
    svc = Service(Store(os.environ.get("VOICE_DB", "var/voice.db")))
    stop = threading.Event()
    if not once:  # finish the job in hand, then leave
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
    while True:
        try:
            svc.schedule()
            ran = svc.jobs.run_due(limit=100, stop=stop.is_set)
            print(json.dumps({"tick": True, "ran": ran, "jobs": svc.jobs.counts()}, default=str), flush=True)
        except Exception:  # noqa: BLE001 - a locked or full database must not end the worker
            logging.getLogger("jobs").exception("tick failed")
            if once:
                raise
        if once or stop.wait(every):
            return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="voicedesk")
    ap.add_argument("cmd", choices=["demo", "call", "evals", "worker", "key"])
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--every", type=float, default=30.0)
    ap.add_argument("id", nargs="?")
    ap.add_argument("--site", default="site/index.html")
    args = ap.parse_args(argv)
    if args.cmd == "worker":
        return worker(args.once, args.every)
    if args.cmd == "key":
        import os

        from .platform.store import Store
        from .service import Service
        svc = Service(Store(os.environ.get("VOICE_DB", "var/voice.db")))
        k = svc.keys.create(args.id, "made on the command line", "command line")
        svc.audit.record("command line", "key.created", f"key:{k['id']}", {"user": args.id}, role="system")
        print(k["key"])
        return 0
    data = run_all()
    if args.cmd == "call":
        _print_call(next(x for x in data["day"]["calls"] + data["week"]["calls"] if x["id"] == args.id))
        return 0
    if args.cmd == "evals":
        for v, r in data["evals"].items():
            s = r["score"]
            print(f"prompt {v}: {s['right_outcome']}/{s['scenarios']} right outcome, model mistakes {s['model_mistakes']} "
                  f"(caught by rules {s['caught']}), avg turns {s['avg_turns']}, avg call {s['avg_seconds']}s")
        return 0
    s = data["day"]["score"]
    print("voice receptionist demo: recorded calls, real calendar and rules\n")
    for c in data["day"]["calls"]:
        rules = ", ".join(e["rule"] for e in c["events"] if e["who"] == "rule") or "-"
        print(f"  {c['id']}  {c['outcome']:<11} {'ok ' if c['ok_outcome'] else 'BAD'}  rules: {rules}")
    print(f"\nrecorded: {s['right_outcome']} of {s['calls']} ended as expected, calendar problems: {len(s['calendar_problems'])}")
    w = data["stats"]
    print(f"simulated week: {w['calls']} calls at {len(w['by_location'])} practices, {w['handled']} handled by the agent, "
          f"{w['after_hours']['calls']} after hours, {w['booked']} booked (${w['value']:,})")
    for v, r in data["evals"].items():
        print(f"regression suite, prompt {v}: {r['score']['right_outcome']}/{r['score']['scenarios']} right, "
              f"{r['score']['model_mistakes']} model mistakes, {r['score']['caught']} caught")
    Path("out").mkdir(exist_ok=True)
    Path("out/demo.json").write_text(json.dumps(data, indent=1, default=str))
    if args.site:
        from .site import build
        print("site:", build(data, Path(args.site)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
