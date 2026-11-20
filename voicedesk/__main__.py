"""python -m voicedesk demo     replay a day of recorded calls on one calendar, print the scorecard, build site/
python -m voicedesk call C-105  print one call turn by turn"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .evals import run_day


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="voicedesk")
    ap.add_argument("cmd", choices=["demo", "call"])
    ap.add_argument("id", nargs="?")
    ap.add_argument("--site", default="site/index.html")
    args = ap.parse_args(argv)
    day = run_day()
    if args.cmd == "call":
        c = next(x for x in day["calls"] if x["id"] == args.id)
        for e in c["events"]:
            if e["who"] in ("caller", "agent"):
                print(f"{e['who']:>6}: {e['text']}")
            else:
                print(f"{'':>8}[{e['who']}] {e.get('rule') or e.get('tool')}: {e.get('detail') or e.get('result')}")
        print(f"\noutcome: {c['outcome']} · summary ({c['summary_source']}): {c['summary']}")
        return 0
    s = day["score"]
    print("voice receptionist demo: recorded model outputs, real calendar and rules\n")
    for c in day["calls"]:
        rules = ", ".join(e["rule"] for e in c["events"] if e["who"] == "rule") or "-"
        print(f"  {c['id']}  {c['outcome']:<11} {'ok ' if c['ok_outcome'] else 'BAD'}  rules: {rules}")
    print(f"\n{s['contained']} of {s['calls']} handled without a person, {s['handoffs']} handed off, "
          f"{s['right_outcome']} of {s['calls']} ended as expected, calendar problems: {len(s['calendar_problems'])}")
    Path("out").mkdir(exist_ok=True)
    Path("out/day.json").write_text(json.dumps(day, indent=1))
    if args.site:
        from .site import build
        print("site:", build(day, Path(args.site)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
