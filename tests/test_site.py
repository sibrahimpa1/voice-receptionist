"""The built page: what goes into it, what must stay out, and that every script in it parses."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from voicedesk import evals, flow, guard, site

WEB = Path(site.__file__).parent / "web"


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "index.html"
    site.build(evals.run_all(), out)
    return out


def payload(page):
    html = page.read_text(encoding="utf-8")
    start = html.index("const D=") + len("const D=")
    return json.JSONDecoder().raw_decode(html[start:].replace("<\\/", "</"))[0]


def test_the_page_is_complete_and_loads_nothing_from_outside(page):
    html = page.read_text(encoding="utf-8")
    assert "/*__" not in html
    assert not re.search(r"<(script|link|img)[^>]+(src|href)=\"https?:", html)
    assert {f.name for f in (page.parent / "audio").glob("*.m4a")} >= {f"{c}.m4a" for c in payload(page)["audio"]}


def test_the_font_and_its_licence_travel_with_the_page(page):
    css = (WEB / "app.css").read_text(encoding="utf-8")
    for name in re.findall(r"url\([\"']?(font/[^\"')]+)", css):
        assert (page.parent / name).stat().st_size > 1000
    assert (page.parent / "font" / "LICENSE.txt").exists()
    assert not re.search(r"url\([\"']?https?:", css)


def test_every_icon_the_console_asks_for_exists():
    names = set(re.findall(r'^\s*"?([a-z0-9-]+)"?:\s*"<', (WEB / "icons.js").read_text(encoding="utf-8"), re.M))
    names |= set(re.findall(r'[{,]"?([a-z0-9-]+)"?:"<', (WEB / "icons.js").read_text(encoding="utf-8")))
    used = set(re.findall(r'\b(?:ic|chip|tile|empty|card|flush)\("([a-z0-9-]+)"', (WEB / "app.js").read_text(encoding="utf-8")))
    assert used and used <= names


def test_no_date_of_birth_or_code_reaches_the_page(page):
    d = payload(page)
    assert '"dob"' not in json.dumps(d)
    for c in d["calls"]:
        if c.get("identity", 0):
            said = " ".join(e.get("text") or "" for e in c["events"] if e["who"] == "caller")
            assert not re.search(r"\b(19|20)\d\d\b|\b\d{6}\b", said), c["id"]


def test_sample_calls_are_called_sample(page):
    assert {c["source"] for c in payload(page)["calls"]} == {"sample", "simulated"}


def test_links_to_the_earlier_pages_still_open():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    old = re.search(r"const OLD = \{(.*?)\};", js, re.S).group(1)
    for name in "overview ops quality hooks calendar evals voice rules integrations kb line leads platforms system".split():
        assert re.search(rf"\b{name}: \"", old), name


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_every_script_parses():
    for name in ("app.js", "icons.js", "flow.js", "openings.js"):
        subprocess.run(["node", "--check", str(WEB / name)], check=True, capture_output=True)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_page_flags_an_emergency_phrase_like_the_server(page):
    d = payload(page)
    assert d["emergency"] == guard.EMERGENCY
    fl = d["svc"]["flow"]["live"]["flow"]
    fl["routes"].append({"id": "x", "name": "X", "phrases": ["bleeding", "me duele mucho", "my bill"], "steps": [{"to": "coordinator", "ring": 20}, {"to": "callback"}]})
    js = "const F=(0,eval)(require('fs').readFileSync(process.argv[1],'utf8')+';Flow');const j=JSON.parse(require('fs').readFileSync(0));console.log(JSON.stringify(F.problems(j.fl,j.locs,j.em)))"
    got = json.loads(subprocess.run(["node", "-e", js, str(WEB / "flow.js")], input=json.dumps({"fl": fl, "locs": list(d["clinics"]), "em": d["emergency"]}), capture_output=True, text=True, check=True).stdout)
    want = flow.problems(fl, list(d["clinics"]))
    assert [(p["code"], p["route"], p["text"]) for p in got] == [(p["code"], p["route"], p["text"]) for p in want]
    assert "emergency_first" in {p["code"] for p in got}
