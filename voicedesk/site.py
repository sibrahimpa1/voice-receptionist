"""Static live demo: the front-desk console for a voice receptionist. One HTML file with inline CSS, JS
and SVG, plus the call recordings in audio/."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .clinic import ROOT

RULES = {
    "emergency": ("Emergency words", "Swelling, bleeding, a knocked-out tooth or severe pain: urgent transfer before the model runs, with a 911 line for breathing or swallowing problems."),
    "after_hours": ("After-hours routing", "When the practice is closed nobody is transferred to an empty office: emergencies go to the on-call dentist, everything else becomes a callback at the next opening."),
    "asked_for_person": ("Caller asks for a person", "Any request for a human, by voice or by pressing 0, is honoured at once."),
    "upset_caller": ("Upset caller", "Anger words hand the call to the front desk."),
    "spanish_caller": ("Spanish speaker", "A caller speaking Spanish goes to the bilingual line, with the reply in a Spanish voice."),
    "medical_advice": ("No medical advice", "Questions about medication, doses or symptoms get a fixed refusal and an offer to book."),
    "slot_not_offered": ("Only offered slots", "The model can only pick a time the calendar offered in this call. Invented times, and talking the agent into a closed day, are refused."),
    "barge_in": ("Only what the caller heard", "If the caller cuts in while options are read out, only the options read before the cut count as offered."),
    "booking_without_confirmation": ("Read-back before any change", "Nothing is booked, moved or cancelled until the caller said yes to a full read-back."),
    "invalid_phone": ("Valid phone number", "A booking needs a valid US number; the agent asks again."),
    "ungrounded_answer": ("Grounded answers", "Every price, number or time in an answer must be in the cited knowledge-base section; otherwise the section is read out."),
    "silence": ("Silence", "No speech on two prompts in a row: the call ends with a callback to the caller ID."),
    "low_confidence": ("Noisy line", "Speech recognised with low confidence twice: the agent offers the keypad."),
    "summary_check": ("Checked summary", "The CRM summary may not mention a day or time that was not booked; otherwise code writes it."),
}


def _slim(c: dict, source: str) -> dict:
    keep = ("id", "at", "location", "title", "outcome", "handoff", "booking", "callback", "events", "crm", "summary", "summary_source",
            "summary_problems", "expected", "ok_outcome", "outbox", "after_hours", "kind", "persona", "seconds", "lang", "caller_id")
    return {**{k: c.get(k) for k in keep}, "source": source}


def svc_payload(evals: dict, calls=None, seed=None) -> dict:
    """The operations service after the demo Monday (fake clock: the same on every build)."""
    from . import providers as PV
    from .platform.logs import RECENT
    from .service import demo_run

    RECENT.clear()
    svc = demo_run(evals=evals, calls=calls, seed=seed)
    snap = svc.snapshot()
    snap["logs"] = [{k: v for k, v in line.items() if k != "ts"} for line in list(RECENT)[-80:]]
    smp = PV.samples()
    snap["samples"] = {
        "twilio": {"raw": smp["twilio"].decode(), "header": "X-Twilio-Signature", "event": PV.normalize("twilio", smp["twilio"])[0]},
        "vapi": {"raw": smp["vapi_tool"].decode(), "header": "x-vapi-secret", "event": PV.normalize("vapi", smp["vapi_tool"])[0]},
        "retell": {"raw": smp["retell"].decode(), "header": "x-retell-signature", "event": PV.normalize("retell", smp["retell"])[0]}}
    snap["dial"] = {p: PV.dial_request(p, "+15555550131", "+15555550100", "reminder-v2", "R-1:1") for p in ("twilio", "vapi", "retell")}
    snap["campaign_defs"] = {c["id"]: {"script": c["script"], "purpose": c["purpose"]} for c in __import__("voicedesk.outbound", fromlist=["load"]).load()["campaigns"]}
    return snap


def build(data: dict, out: Path) -> Path:
    day, week = data["day"], data["week"]
    audio_index = ROOT / "recordings" / "audio" / "index.json"
    audio = json.loads(audio_index.read_text()) if audio_index.exists() else {}
    calls = [_slim(c, "recorded") for c in day["calls"]] + [_slim(c, "simulated") for c in week["calls"]]
    for c in calls:
        for e in c["events"]:
            e.pop("args", None) if e["who"] == "tool" and e.get("tool") == "keypad" else None
    payload = {
        "calls": calls, "audio": audio, "rules": RULES, "stats": data["stats"], "ops": data["ops"],
        "evals": data["evals"], "clinics": {d["location"]: d for d in week["clinics"].values()},
        "calendars": {"recorded": {"Downtown": day["bookings"]}, "simulated": {week["clinics"][k]["location"]: v for k, v in week["bookings"].items()}},
    }
    from .sim import weekend_calls
    weekend = weekend_calls()
    payload["calls"] += [_slim(c, "simulated") for c in weekend]
    payload["svc"] = svc_payload(data["evals"], [(c, "recorded") for c in day["calls"]] + [(c, "simulated") for c in week["calls"] + weekend],
                                 {d["location"]: d for d in week["clinics"].values()})
    for d in payload["clinics"].values():
        d.pop("bookings", None)
    html = TEMPLATE.replace("/*__DATA__*/null", json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    if audio:
        (out.parent / "audio").mkdir(exist_ok=True)
        for f in (ROOT / "recordings" / "audio").glob("*.m4a"):
            shutil.copy2(f, out.parent / "audio" / f.name)
    return out


TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Switchboard: AI voice agent for inbound and outbound calls</title>
<style>
:root{--bg:#f3f2ee;--panel:#fff;--surface:#fafaf8;--ink:#0b0b0b;--ink2:#52514e;--muted:#8a877e;--line:#e6e3db;--side:#0f1716;--side-ink:#d6dedc;--side-muted:#86918f;
--accent:#0f766e;--accent-soft:#e2f2ef;--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#eda100;--s5:#c2459c;--s7:#6250d6;--crit:#d03b3b;--good:#0ca30c;--code:#f4f3ef;--track:#ecebe6;--caller:#eef3fb;--agent:#f4f3ef;--heat:15,118,110}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){--bg:#111110;--panel:#1d1d1c;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--muted:#8f8d84;--line:#2e2d2a;--side:#0a0f0e;--accent:#2fb3a3;--accent-soft:#16302c;--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d36bb4;--s7:#9085e9;--code:#252523;--track:#2c2b28;--caller:#1d2633;--agent:#252523;--heat:47,179,163}}
:root[data-theme="dark"]{--bg:#111110;--panel:#1d1d1c;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--muted:#8f8d84;--line:#2e2d2a;--side:#0a0f0e;--accent:#2fb3a3;--accent-soft:#16302c;--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d36bb4;--s7:#9085e9;--code:#252523;--track:#2c2b28;--caller:#1d2633;--agent:#252523;--heat:47,179,163}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--ink);font:14.5px/1.5 -apple-system,"Segoe UI",Inter,Helvetica,Arial,sans-serif}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.app{display:grid;grid-template-columns:240px minmax(0,1fr);min-height:100vh}
aside{background:var(--side);color:var(--side-ink);padding:18px 14px;position:sticky;top:0;height:100vh;overflow:auto}
.logo{display:flex;gap:10px;align-items:center;font-weight:750;font-size:15px;color:#fff;margin:2px 6px}.logo i{width:26px;height:26px;border-radius:8px;background:linear-gradient(135deg,#0f766e,#2a78d6);display:grid;place-items:center;font-style:normal;font-size:14px}
.site{font-size:12px;color:var(--side-muted);margin:0 6px 14px 42px}
.grp{font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--side-muted);margin:14px 10px 4px}
.nav a{display:flex;justify-content:space-between;align-items:center;padding:7px 10px;border-radius:9px;color:var(--side-ink);font-size:14px;margin-bottom:1px}
.nav a:hover{background:#18221f;text-decoration:none}.nav a.on{background:#183531;color:#fff}.nav b{font-weight:600;font-size:11.5px;background:#1f2b29;color:#bfe7e1;border-radius:999px;padding:1px 8px}
.demo{margin:16px 6px 0;font-size:11.5px;color:var(--side-muted);border-top:1px solid #1d2826;padding-top:12px}
main{padding:22px 30px 60px;max-width:1320px}
.banner{background:var(--accent-soft);color:var(--accent);font-size:12.5px;border-radius:10px;padding:7px 12px;margin-bottom:16px}
.top{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;margin-bottom:18px}
h1{font-size:23px;margin:0 0 4px;letter-spacing:-.02em}h2{font-size:15px;margin:0 0 12px}h3{font-size:13px;margin:14px 0 8px;color:var(--ink2)}.lede{color:var(--ink2);margin:0;max-width:820px}
.btn{border:1px solid var(--line);background:var(--panel);color:var(--ink2);border-radius:9px;padding:6px 11px;font:inherit;font-size:13px;cursor:pointer;white-space:nowrap}.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}.btn.on{background:var(--ink);color:var(--panel);border-color:var(--ink)}
.seg{display:inline-flex;gap:4px;flex-wrap:wrap}
.grid{display:grid;gap:14px}.g6{grid-template-columns:repeat(6,1fr)}.g4{grid-template-columns:repeat(4,1fr)}.g3{grid-template-columns:repeat(3,minmax(0,1fr))}.g2{grid-template-columns:repeat(2,minmax(0,1fr))}.g21{grid-template-columns:minmax(0,2fr) minmax(0,1fr)}.g12{grid-template-columns:minmax(0,1fr) minmax(0,2fr)}
.mb{margin-bottom:14px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:16px 18px;min-width:0}
.kpi .v{font-size:28px;font-weight:750;letter-spacing:-.02em;line-height:1.1}.kpi .l{font-size:12.5px;color:var(--ink2);margin-top:4px}.kpi .s{font-size:12px;color:var(--muted);margin-top:2px}
.oc{display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:650;padding:2px 9px 2px 7px;border-radius:999px;background:var(--code);white-space:nowrap}.oc i{width:8px;height:8px;border-radius:50%;display:block}
.chip{display:inline-block;font-size:11.5px;font-weight:600;padding:1px 8px;border-radius:6px;background:var(--code);color:var(--ink2);margin:2px 4px 2px 0;white-space:nowrap}
.rule{display:inline-block;font-size:11.5px;font-weight:650;padding:2px 8px;border-radius:6px;background:rgba(208,59,59,.12);color:var(--crit);margin:2px 4px 2px 0;white-space:nowrap}
.tool{display:inline-block;font:11.5px ui-monospace,Menlo,monospace;padding:2px 8px;border-radius:6px;background:var(--accent-soft);color:var(--accent);margin:2px 4px 2px 0}
.chat{display:flex;flex-direction:column;gap:8px}
.msg{max-width:80%;padding:10px 13px;border-radius:14px;font-size:14px;transition:box-shadow .2s;cursor:pointer}
.msg.caller{align-self:flex-end;background:var(--caller);border-bottom-right-radius:4px}.msg.agent{align-self:flex-start;background:var(--agent);border-bottom-left-radius:4px}
.msg .who{font-size:11px;color:var(--muted);margin-bottom:2px;display:flex;gap:8px;flex-wrap:wrap}.msg.live{box-shadow:0 0 0 2px var(--accent)}
.msg .cut{opacity:.45;text-decoration:line-through}
.sys{align-self:center;font-size:12.5px;color:var(--ink2);display:flex;gap:6px;align-items:center;flex-wrap:wrap;max-width:92%;justify-content:center;text-align:center}
.ok{color:var(--good)}.bad{color:var(--crit)}.note{font-size:12.5px;color:var(--muted)}.mono{font:12.5px ui-monospace,Menlo,monospace}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:8px 10px;border-top:1px solid var(--line);font-size:13.5px;vertical-align:top}th{border-top:0;font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.05em;font-weight:650}
tr.click{cursor:pointer}tr.click:hover td{background:var(--surface)}
.num{text-align:right;font-variant-numeric:tabular-nums}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12.5px;color:var(--ink2);margin-top:10px}.legend span{display:inline-flex;align-items:center;gap:6px}.legend i{width:10px;height:10px;border-radius:3px;display:block}
.tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--panel);font-size:12.5px;padding:6px 9px;border-radius:8px;max-width:300px;z-index:10;display:none}
svg text{fill:var(--ink2);font-size:11.5px}svg .lbl{fill:var(--ink);font-weight:600}
.flow{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.flow span{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:8px 12px;font-size:13.5px}.flow span b{display:block;font-size:11.5px;color:var(--muted);font-weight:600}.flow i{font-style:normal;color:var(--muted)}
pre{background:var(--code);border-radius:10px;padding:12px;overflow:auto;font:12px/1.5 ui-monospace,Menlo,monospace;margin:0;white-space:pre-wrap;word-break:break-word}
.bars{display:flex;flex-direction:column;gap:3px}.bar{display:grid;grid-template-columns:190px minmax(0,1fr) 40px;gap:12px;align-items:center;color:var(--ink);padding:5px 6px;border-radius:8px;font-size:13.5px}a.bar:hover{background:var(--surface);text-decoration:none}
.track{height:12px;background:var(--track);border-radius:6px;overflow:hidden;display:flex}.track i{display:block;height:100%}
.player{display:flex;gap:12px;align-items:center;margin-bottom:12px}.player .wave{flex:1;min-width:0;cursor:pointer}.player .t{font:12.5px ui-monospace,Menlo,monospace;color:var(--muted);white-space:nowrap}
.filters{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:12px}
input[type=search],select{border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:9px;padding:6px 10px;font:inherit;font-size:13px}
.status{font-size:11.5px;font-weight:650;padding:2px 8px;border-radius:999px;white-space:nowrap}.st-due{background:rgba(208,59,59,.13);color:var(--crit)}.st-sch{background:rgba(237,161,0,.16);color:#a06c00}.st-done{background:var(--code);color:var(--muted)}.st-rev{background:var(--accent-soft);color:var(--accent)}
.split{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:14px}
.clockbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;font-size:12.5px;color:var(--ink2);margin-bottom:14px}.clockbar b{color:var(--ink);font-variant-numeric:tabular-nums}.clockbar .pulse{width:8px;height:8px;border-radius:50%;background:var(--good);box-shadow:0 0 0 3px rgba(12,163,12,.15)}
.desk{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.25fr);gap:14px;align-items:start}
.q{display:flex;flex-direction:column;gap:8px}
.qi{display:grid;grid-template-columns:6px minmax(0,1fr) auto;gap:12px;background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:12px 14px 12px 0;cursor:pointer;color:var(--ink);text-align:left;font:inherit;width:100%}
.qi:hover{border-color:var(--muted)}.qi.sel{border-color:var(--accent);box-shadow:0 0 0 2px var(--accent-soft)}.qi .rail{border-radius:0 4px 4px 0}
.qi>span:last-child{align-self:start}.qi .t{font-weight:650}
.sla b{position:absolute;top:-2px;bottom:-2px;width:2px;background:var(--ink);opacity:.5}.qi .m{font-size:12.5px;color:var(--ink2)}
.late{font:600 12px ui-monospace,Menlo,monospace;padding:2px 7px;border-radius:6px;white-space:nowrap}.late.over{background:rgba(208,59,59,.13);color:var(--crit)}.late.soon{background:rgba(237,161,0,.16);color:#a06c00}.late.fine{background:var(--code);color:var(--muted)}
.pri{font-size:10.5px;font-weight:750;letter-spacing:.06em;text-transform:uppercase}
.sla{height:6px;border-radius:3px;background:var(--track);position:relative;margin-top:8px;overflow:hidden}.sla i{position:absolute;top:0;bottom:0;left:0;border-radius:3px}
.tl{position:relative;margin:4px 0 0 6px;padding-left:16px;border-left:2px solid var(--line)}.tl>div{position:relative;margin:0 0 10px;font-size:13px}.tl>div:before{content:"";position:absolute;left:-22px;top:5px;width:10px;height:10px;border-radius:50%;background:var(--panel);border:2px solid var(--muted)}.tl>div.hot:before{border-color:var(--crit);background:var(--crit)}.tl>div.ok:before{border-color:var(--good);background:var(--good)}
.say{background:var(--accent-soft);color:var(--ink);border-radius:12px;padding:10px 12px;font-size:14px}
.toast{position:fixed;left:50%;bottom:22px;transform:translateX(-50%);background:var(--ink);color:var(--panel);padding:9px 14px;border-radius:10px;font-size:13px;z-index:30;max-width:92vw}
.coach{position:fixed;right:20px;bottom:20px;width:340px;max-width:calc(100vw - 40px);background:var(--panel);border:1px solid var(--line);border-radius:16px;box-shadow:0 12px 40px rgba(0,0,0,.18);padding:16px 18px;z-index:20}
.coach .n{font-size:11px;color:var(--muted);letter-spacing:.06em;text-transform:uppercase}.coach h2{margin:4px 0 6px}.coach p{margin:0 0 12px;font-size:13.5px;color:var(--ink2)}.coach .dots{display:flex;gap:5px}.coach .dots i{width:7px;height:7px;border-radius:50%;background:var(--track)}.coach .dots i.on{background:var(--accent)}
.hl{outline:3px solid var(--accent);outline-offset:3px;border-radius:14px}
.sm{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
@media (max-width:1100px){.g6{grid-template-columns:repeat(3,1fr)}.desk{grid-template-columns:1fr}}
@media (max-width:900px){.app{grid-template-columns:1fr}aside{position:static;height:auto}.g6,.g4{grid-template-columns:repeat(2,1fr)}.g3,.g2,.g21,.g12,.split{grid-template-columns:1fr}main{padding:16px}.msg{max-width:94%}.hide-s{display:none}.sm{grid-template-columns:1fr}aside{padding:12px 10px}.site,.grp,.demo{display:none}.nav{display:flex;gap:4px;overflow-x:auto;margin-top:10px;scrollbar-width:none}.nav a{flex:none;margin:0}.top{flex-direction:column}.top>div:last-child{justify-content:flex-start!important}.desk>div:last-child{position:static!important}.coach{right:10px;left:10px;bottom:10px;width:auto}.bar{grid-template-columns:120px minmax(0,1fr) 32px}}
</style></head><body>
<div class="app"><aside><div class="logo"><i>☎</i>Switchboard</div><div class="site">Maple Street Dental · 2 practices</div><nav class="nav" id="nav"></nav>
<div class="demo">Demo on synthetic data. A made-up practice with two locations, recorded calls with synthetic voices, and a week of simulated callers. The calendar, rules, checks and API payloads are real code.</div></aside>
<main id="app"></main></div><div class="tip" id="tip"></div>
<script>
const D=/*__DATA__*/null;const C=D.calls,ST=D.stats,CL=D.clinics;
const byId=Object.fromEntries(C.map(c=>[c.id,c]));
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const OC={booked:["var(--s1)","Booked"],rescheduled:["var(--s3)","Moved"],cancelled:["var(--s4)","Cancelled"],answered:["var(--s7)","Answered"],callback:["var(--s5)","Callback queued"],handoff:["var(--s2)","Handed to a person"],"no action":["var(--muted)","No action"]};
const oc=o=>{const [c,l]=OC[o]||["var(--muted)",o];return `<span class="oc"><i style="background:${c}"></i>${l}</span>`};
const RN=r=>D.rules[r]?D.rules[r][0]:r;
const fmtT=s=>{const d=new Date(s+":00");return d.toLocaleDateString("en-US",{weekday:"short",month:"short",day:"numeric"})+" "+d.toLocaleTimeString("en-US",{hour:"numeric",minute:"2-digit"})};
const sayT=s=>{const d=new Date(s+":00");return d.toLocaleDateString("en-US",{weekday:"long",month:"long",day:"numeric"})+" at "+d.toLocaleTimeString("en-US",{hour:"numeric",minute:"2-digit"}).replace(":00","").toLowerCase()};
const money=n=>"$"+n.toLocaleString("en-US");
const rulesOf=c=>c.events.filter(e=>e.who==="rule").map(e=>e.rule).concat(c.summary_problems&&c.summary_problems.length?["summary_check"]:[]);
const tip=document.getElementById("tip");
function bindTips(){document.querySelectorAll("[data-tip]").forEach(el=>{el.addEventListener("mousemove",e=>{tip.innerHTML=el.getAttribute("data-tip");tip.style.display="block";tip.style.left=Math.min(e.clientX+14,innerWidth-310)+"px";tip.style.top=(e.clientY+14)+"px"});el.addEventListener("mouseleave",()=>tip.style.display="none")})}
function head(t,l,extra=""){return `<div class="top"><div><h1>${t}</h1><p class="lede">${l}</p></div><div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end">${extra}<button class="btn" onclick="flip()">◐ Theme</button></div></div>`}
const QV=D.svc.queue_view,OPEN=QV.rows.filter(r=>r.state!=="done");
const DRIFT=D.svc.quality.filter(r=>r.flagged);
const NAV=[["Today",[["desk","Work queue",OPEN.length+D.svc.review.length],["calls","Calls",C.length],["calendar","Calendar"]]],
 ["Quality",[["quality","Drift watch",DRIFT.length||""],["evals","Evals: prompt v1 vs v2"],["rules","Rules and guardrails"],["voice","Voice pipeline"]]],
 ["Outbound",[["outbound","Campaigns"],["leads","Web leads"]]],
 ["Reports",[["overview","Week in numbers"],["ops","Last week's queues"]]],
 ["Connect",[["hooks","Webhooks and API"],["integrations","After-call systems"],["platforms","Twilio, Vapi, Retell"],["kb","Knowledge base"],["line","Phone line"]]],
 ["Admin",[["system","Jobs, audit, roles",D.svc.job_counts.dead||""]]]];
function nav(v){document.getElementById("nav").innerHTML=NAV.map(([g,items])=>`<div class="grp">${g}</div>`+items.map(([k,l,n])=>`<a href="#${k}" class="${v===k||(v==="call"&&k==="calls")||(v==="out"&&k==="outbound")||(v==="cb"&&k==="desk")?"on":""}">${l}${n?`<b>${n}</b>`:""}</a>`).join("")).join("")}

/* ---------- charts ---------- */
function donut(counts,size=150){const keys=Object.keys(OC).filter(k=>counts[k]);const tot=keys.reduce((a,k)=>a+counts[k],0);let a0=-Math.PI/2,segs="";const R=size*.42,r=size*.27,cx=size/2,cy=size/2;
  keys.forEach(k=>{const a1=a0+2*Math.PI*counts[k]/tot-0.03,p=(a,rad)=>[cx+rad*Math.cos(a),cy+rad*Math.sin(a)],lg=a1-a0>Math.PI?1:0,[x0,y0]=p(a0,R),[x1,y1]=p(a1,R),[x2,y2]=p(a1,r),[x3,y3]=p(a0,r);
    segs+=`<path d="M${x0},${y0} A${R},${R} 0 ${lg} 1 ${x1},${y1} L${x2},${y2} A${r},${r} 0 ${lg} 0 ${x3},${y3} Z" fill="${OC[k][0]}" data-tip="${OC[k][1]}: ${counts[k]} (${Math.round(100*counts[k]/tot)}%)"/>`;a0=a1+0.03});
  return `<div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap"><svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="outcomes">${segs}<text x="${cx}" y="${cy+2}" text-anchor="middle" style="font-size:24px;font-weight:750;fill:var(--ink)">${tot}</text><text x="${cx}" y="${cy+18}" text-anchor="middle">calls</text></svg>
  <div>${keys.map(k=>`<div style="display:flex;gap:10px;align-items:center;margin:4px 0">${oc(k)}<b>${counts[k]}</b></div>`).join("")}</div></div>`}
function dayBars(){const days=ST.by_day,keys=["booked","rescheduled","cancelled","answered","callback","handoff","no action"];const W=520,H=220,l=30,b=24,t=26,max=Math.max(...days.map(d=>d.calls)),bw=(W-l)/days.length;
  let g="";for(let y=0;y<=max;y+=10){const yy=H-b-(H-b-t)*y/max;g+=`<line x1="${l}" x2="${W}" y1="${yy}" y2="${yy}" stroke="var(--line)"/><text x="${l-6}" y="${yy+4}" text-anchor="end">${y}</text>`}
  days.forEach((d,i)=>{let y=H-b;const x=l+i*bw+bw*.2;keys.forEach(k=>{const n=d.outcomes[k]||0;if(!n)return;const h=(H-b-t)*n/max;y-=h;g+=`<rect x="${x}" y="${y}" width="${bw*.6}" height="${h-1}" rx="2" fill="${OC[k][0]}" data-tip="${d.label}: ${n} ${OC[k][1].toLowerCase()}"/>`});
    g+=`<text x="${x+bw*.3}" y="${H-6}" text-anchor="middle" class="lbl">${d.label}</text><text x="${x+bw*.3}" y="${y-5}" text-anchor="middle">${Math.round(100*d.handled/d.calls)}%</text>`});
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="calls per day">${g}</svg><div class="note">Bar labels: share of calls the agent handled without a person.</div>`}
function heatmap(){const hours=[];for(let h=7;h<=21;h++)hours.push(h);const days=ST.days,W=560,cw=(W-52)/hours.length,ch=24;const max=Math.max(...Object.values(ST.heat));
  let g="";hours.forEach((h,i)=>{if(i%2===0)g+=`<text x="${52+i*cw+cw/2}" y="12" text-anchor="middle">${h>12?h-12:h}${h>=12?"p":"a"}</text>`});
  days.forEach((d,j)=>{g+=`<text x="44" y="${30+j*(ch+3)+15}" text-anchor="end" class="lbl">${ST.by_day[j].label}</text>`;hours.forEach((h,i)=>{const n=ST.heat[`${d} ${h}`]||0;
    g+=`<rect x="${52+i*cw+1}" y="${22+j*(ch+3)}" width="${cw-2}" height="${ch}" rx="4" fill="${n?`rgba(var(--heat),${.12+.88*n/max})`:"var(--track)"}" data-tip="${ST.by_day[j].label}, ${h}:00–${h+1}:00: ${n} call${n===1?"":"s"}"/>`})});
  return `<svg viewBox="0 0 ${W} ${24+days.length*(ch+3)}" width="100%" role="img" aria-label="calls by hour">${g}</svg>`}
function hbars(rows,color,href){const max=Math.max(...rows.map(r=>r[1]),1);return `<div class="bars">${rows.map(([lab,n,link,t])=>`<${link?`a href="${link}"`:"div"} class="bar" ${t?`data-tip="${esc(t)}"`:""}><span>${esc(lab)}</span><span class="track"><i style="width:${100*n/max}%;background:${color}"></i></span><span class="num">${n}</span></${link?"a":"div"}>`).join("")}</div>`}
function stackRow(parts,max){return `<span class="track">${parts.map(([v,c,t])=>`<i style="width:${100*v/max}%;background:${c}" data-tip="${esc(t)}"></i>`).join("")}</span>`}

/* ---------- views ---------- */
/* ---------- the front desk's work queue (landing) ---------- */
const PRI={urgent:["var(--crit)","Urgent"],high:["var(--s2)","High"],normal:["var(--s1)","Normal"]};
const NOW=QV.at,GRACE=+D.svc.settings.callback_grace_minutes;
const hm=s=>new Date(s+":00").toLocaleTimeString("en-US",{hour:"numeric",minute:"2-digit"});
const mins=m=>m>=60?`${Math.floor(m/60)}h ${m%60}m`:`${m}m`;
const REASON={asked_for_person:"Asked for a person",upset_caller:"Upset caller",silence:"Silent line",spanish_caller:"Spanish speaker",emergency:"Emergency",noisy_line:"Noisy line"};
const WHY={urgent:"Emergency words: the code puts these first, whatever the time.",high:"The caller asked for a person or was upset. A person promised, so a person calls back first.",normal:"The agent couldn't finish the call (silent or noisy line, or language). Worth a call, not ahead of people who asked."};
let SEL=null,LOCAL={};
function cbState(r){return Object.assign({},r,LOCAL[r.id]||{})}
function lateTag(r){const m=r.late_minutes;if(r.state==="done")return `<span class="late fine">done</span>`;return m>GRACE?`<span class="late over" data-tip="Promised for ${hm(r.due)}; the grace period is ${GRACE} min">${mins(m)} late</span>`:m>0?`<span class="late soon">${mins(m)} late</span>`:`<span class="late fine">due in ${mins(-m)}</span>`}
function qItem(r,kind){r=cbState(r);const c=byId[r.call]||{},[col,pl]=PRI[r.priority];const SC=180,pct=Math.max(3,Math.min(100,100*r.late_minutes/SC));
  return `<button class="qi ${SEL===r.id?"sel":""}" onclick="pick('${r.id}')" data-q="${r.id}"><span class="rail" style="background:${col}"></span><span><span class="pri" style="color:${col}">${pl}</span> <span class="note">· ${esc(REASON[r.reason]||r.reason)} · ${esc(r.location)}</span>
   <div class="t">${esc(c.title||r.call)}</div><div class="m">Called ${fmtT(c.at||r.promised_at)} · promised for ${hm(r.due)}${r.state==="claimed"?` · <b>${esc(U(r.claimed_by))} is calling</b>`:""}</div>
   <div class="sla" data-tip="How late against the promise (scale: 3 hours). The mark is the ${GRACE}-minute grace period."><b style="left:${100*GRACE/SC}%"></b><i style="width:${pct}%;background:${r.late_minutes>GRACE?"var(--crit)":r.late_minutes>0?"var(--s4)":"var(--s3)"}"></i></div></span><span>${lateTag(r)}</span></button>`}
function reviewItem(x){const c=byId[x.id]||{};return `<a class="qi" href="#call/${x.id}" style="text-decoration:none"><span class="rail" style="background:var(--s7)"></span><span><span class="pri" style="color:var(--s7)">Listen</span> <span class="note">· ${esc(x.location)} · ${fmtT(x.at)}</span><div class="t">${esc(c.title||x.id)}</div><div class="m">${x.review.map(esc).join(" · ")}</div></span><span class="late fine">${x.id}</span></a>`}
function opener(r,c){const d=new Date(c.at+":00").toLocaleDateString("en-US",{weekday:"long"});
  if(r.reason==="spanish_caller")return `"Hola, le llamamos de Maple Street Dental. Usted nos llamó el ${d}; ¿en qué le podemos ayudar?" <span class="note">(bilingual line)</span>`;
  if(r.reason==="silence")return `"Hi, this is Maple Street Dental. We had a call from this number on ${d} but couldn't hear anyone. Did you need something from us?"`;
  if(r.reason==="upset_caller")return `"Hi, this is Helen at Maple Street Dental. You called on ${d} and our phone assistant didn't get you what you needed. I'm sorry about that. How can I fix it?"`;
  return `"Hi, this is Maple Street Dental returning your call from ${d}. You asked to speak with someone; how can I help?"`}
function detail(id){const r0=QV.rows.find(x=>x.id===id)||D.svc.callbacks.find(x=>x.id===id);if(!r0)return "";const r=cbState(r0),c=byId[r.call]||{events:[]};
  const said=c.events.filter(e=>e.who==="caller"&&e.text).map(e=>e.text).slice(0,3);
  const aud=D.svc.audit.filter(a=>a.target==="callback:"+id).slice().reverse();
  const tl=[[`Call ${r.call} at ${fmtT(c.at||r.promised_at)}`,"The office was closed, so the agent promised a callback at the next opening.",""],[`Promised for ${hm(r.due)}`,`Priority ${r.priority}, set by code from the reason: ${esc(REASON[r.reason]||r.reason)}.`,""]]
   .concat(aud.filter(a=>a.action!=="callback.promised").map(a=>a.action==="callback.overdue"?[`${mins(a.detail.late_minutes)} late: escalated`,`Slack alert to ${esc(D.svc.settings.alert_channel)} and a <span class="mono">callback.overdue</span> webhook. Once only.`,"hot"]:[`${esc(U(a.actor))}: ${esc(a.action.replace("callback.",""))}`,esc(a.detail.note||""),a.action==="callback.done"?"ok":""]));
  if(LOCAL[id])tl.push([`You: ${LOCAL[id].state==="done"?"done":"claimed"}`,"In the demo this stays in your browser. Against the API it is POST /api/callbacks/"+id+"/"+(LOCAL[id].state==="done"?"done":"claim")+" with If-Match: "+r0.version,LOCAL[id].state==="done"?"ok":""]);
  const mine=r.state==="claimed"&&r.claimed_by==="you",other=r.state==="claimed"&&r.claimed_by!=="you";
  return `<div class="card" data-g="detail"><div style="display:flex;justify-content:space-between;gap:10px;align-items:flex-start"><div><span class="pri" style="color:${PRI[r.priority][0]}">${PRI[r.priority][1]} · ${esc(REASON[r.reason]||r.reason)}</span><h2 style="margin:4px 0 2px;font-size:17px">${esc(c.title||r.call)}</h2><div class="note">${esc(r.location)} · <span class="mono">${esc(r.phone||"number withheld")}</span> · <a href="#call/${r.call}">open call ${r.call}</a></div></div>${lateTag(r)}</div>
   <h3>Why it's here</h3><p style="margin:0" class="note">${WHY[r.priority]}</p>
   ${said.length?`<h3>What the caller said</h3>${said.map(t=>`<div class="msg caller" style="max-width:100%;cursor:default;margin-bottom:6px">${esc(t)}</div>`).join("")}`:""}
   ${c.summary?`<h3>Summary written to the CRM</h3><p style="margin:0">${esc(c.summary)}</p>`:""}
   <h3>Suggested opening line</h3><div class="say">${opener(r,c)}</div>
   <div style="display:flex;gap:8px;margin:14px 0 4px;flex-wrap:wrap" data-g="actions">${r.state==="open"?`<button class="btn primary" onclick="act('${id}','claim')">I'm calling them</button>`:""}${mine?`<button class="btn primary" onclick="act('${id}','done')">Mark done</button><button class="btn" onclick="act('${id}','release')">Release</button>`:""}${other?`<button class="btn" onclick="act('${id}','claim')">I'm calling them</button>`:""}${r.state==="done"?'<span class="ok">Done</span>':""}</div>
   <h3>Timeline</h3><div class="tl">${tl.map(([t,d,k])=>`<div class="${k}"><b>${t}</b><div class="note">${d}</div></div>`).join("")}</div></div>`}
function pick(id){SEL=id;try{history.replaceState(null,"","#desk/"+id)}catch(e){}render(true);if(innerWidth<1100){const d=document.querySelector('[data-g="detail"]');d&&d.scrollIntoView({behavior:"smooth"})}}
function toast(t){let el=document.getElementById("toast");if(!el){el=document.createElement("div");el.id="toast";el.className="toast";document.body.appendChild(el)}el.innerHTML=t;el.style.display="block";clearTimeout(window._tt);window._tt=setTimeout(()=>el.style.display="none",4200)}
function act(id,a){const r=cbState(QV.rows.find(x=>x.id===id));
  if(a==="claim"&&r.state==="claimed"&&r.claimed_by!=="you"){toast(`409 Conflict: ${esc(U(r.claimed_by))} claimed this at 09:30. The queue checks the version you loaded, so two people never call the same patient.`);return}
  LOCAL[id]=a==="release"?{state:"open",claimed_by:null}:{state:a==="claim"?"claimed":"done",claimed_by:"you"};
  toast(a==="claim"?"Claimed. Nobody else at the desk can take it now.":a==="done"?"Done. It leaves the queue and the audit log records who closed it.":"Released back to the queue.");render(true)}
function desk(arg){const rows=QV.rows.map(cbState),open=rows.filter(r=>r.state!=="done");if(arg)SEL=arg;if(!SEL||!rows.find(r=>r.id===SEL))SEL=(open[0]||rows[0]||{}).id;
  const done=D.svc.callbacks.filter(r=>r.state==="done"&&r.done_at&&r.done_at.startsWith(NOW.slice(0,10)));
  const over=open.filter(r=>r.late_minutes>GRACE).length,urgent=D.svc.alerts.filter(a=>/^Urgent/.test(a.text)).slice(-1)[0];
  return `<div class="top"><div><h1>Good morning, Rosa</h1><p class="lede">The phone agent covered the weekend. Before you open the line, here is what it promised callers and couldn't finish, in the order to work it. The order comes from code: who is waiting, why, and how late the promise is.</p></div><div style="display:flex;gap:8px"><button class="btn" onclick="guide(0)">? Show me around</button><button class="btn" onclick="flip()">◐ Theme</button></div></div>
  <div class="grid g4 mb"><div class="card kpi"><div class="v">${open.length}</div><div class="l">callbacks to make</div><div class="s">${open.filter(r=>r.state==="claimed").length} being called now</div></div>
   <div class="card kpi"><div class="v" style="color:${over?"var(--crit)":"inherit"}">${over}</div><div class="l">past the ${GRACE}-minute grace</div><div class="s">each escalated once to Slack</div></div>
   <div class="card kpi"><div class="v">${D.svc.review.length}</div><div class="l">calls worth a listen</div><div class="s">flagged by the checks, not by chance</div></div>
   <div class="card kpi"><div class="v">${done.length}</div><div class="l">closed this morning</div><div class="s">${done.map(r=>esc(U(r.done_by))).join(", ")||"none yet"}</div></div></div>
  ${DRIFT.length?`<a href="#quality" class="card mb" style="display:flex;gap:12px;align-items:center;text-decoration:none;color:var(--ink);border-color:var(--s4)"><span class="late soon">drift</span><span><b>${esc(DRIFT[0].label[0].toUpperCase()+DRIFT[0].label.slice(1))} on ${new Date(DRIFT[0].day+"T12:00").toLocaleDateString("en-US",{weekday:"long"})}: ${esc(DRIFT[0].why)}.</b> <span class="note">Calls ${DRIFT[0].calls.slice(0,4).join(", ")}. Open the drift watch →</span></span></a>`:""}
  <div class="desk"><div><div class="q" data-g="queue">${open.map(r=>qItem(r)).join("")||'<div class="card note">Nothing waiting. The agent will add callbacks here as it promises them.</div>'}</div>
   <h3 style="margin-top:18px">Worth a listen</h3><div class="q">${D.svc.review.slice(-6).reverse().map(reviewItem).join("")}</div>
   ${urgent?`<h3 style="margin-top:18px">Sent to the on-call dentist overnight</h3><div class="card note">${esc(urgent.text)}. Hand-offs never wait in this queue: they go to a person during the call.</div>`:""}</div>
   <div style="position:sticky;top:16px">${detail(SEL)}</div></div>`}

/* ---------- quality drift ---------- */
const MET={handoff_rate:["Calls handed to a person","up"],noisy_rate:["Calls with a noisy line","up"],booking_rate:["Booking calls that ended booked","down"],p90_answer_ms:["Slowest answers, 90th percentile","up"]};
function spark(metric){const rows=D.svc.quality.filter(r=>r.metric===metric),W=460,H=150,l=44,b=26,t=14;const vals=rows.map(r=>r.value).filter(v=>v!=null);if(!vals.length)return "";
  const ms=metric==="p90_answer_ms",max=ms?Math.ceil(Math.max(...vals)/500)*500+250:metric==="booking_rate"?1:Math.max(.2,...vals)*1.25,min=ms?Math.max(0,Math.floor(Math.min(...vals)/500)*500-250):metric==="booking_rate"?.5:0,X=i=>l+i*(W-l-10)/Math.max(1,rows.length-1),Y=v=>H-b-(H-b-t)*(v-min)/(max-min);
  const fmt=v=>ms?(v/1000).toFixed(1)+" s":Math.round(v*100)+"%";let g="";
  [min,(min+max)/2,max].forEach(v=>{g+=`<line x1="${l}" x2="${W}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${l-6}" y="${Y(v)+4}" text-anchor="end">${fmt(v)}</text>`});
  rows.forEach((r,i)=>{if(r.baseline!=null)g+=`<line x1="${X(i)-12}" x2="${X(i)+12}" y1="${Y(r.baseline)}" y2="${Y(r.baseline)}" stroke="var(--muted)" stroke-dasharray="3 3" data-tip="usual before this day: ${fmt(r.baseline)}"/>`});
  g+=`<polyline fill="none" stroke="var(--accent)" stroke-width="2" points="${rows.map((r,i)=>r.value==null?"":`${X(i)},${Y(r.value)}`).join(" ")}"/>`;
  rows.forEach((r,i)=>{if(r.value==null)return;const d=new Date(r.day+"T12:00");g+=`<circle cx="${X(i)}" cy="${Y(r.value)}" r="${r.flagged?6:3.5}" fill="${r.flagged?"var(--crit)":"var(--accent)"}" data-tip="${d.toLocaleDateString("en-US",{weekday:"short",month:"short",day:"numeric"})}: ${fmt(r.value)} · ${esc(r.why)}"/><text x="${X(i)}" y="${H-8}" text-anchor="middle">${d.toLocaleDateString("en-US",{weekday:"short"})}</text>`});
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(MET[metric][0])} by day">${g}</svg>`}
function quality(){const Q=D.svc.quality,days=[...new Set(Q.map(r=>r.day))];
  return head("Drift watch","Every morning the worker measures yesterday's calls against the days before it. A day is flagged only when it is worse than the usual by more than the day-to-day noise and by an amount that matters, and the alert lists the calls behind it so a manager can listen instead of guess.")+
  (DRIFT.length?DRIFT.map(r=>`<div class="card mb" style="border-color:var(--s4)" data-g="drift"><div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><span class="late soon">flagged</span><b>${esc(MET[r.metric][0])}, ${new Date(r.day+"T12:00").toLocaleDateString("en-US",{weekday:"long",month:"long",day:"numeric"})}</b><span class="note">${esc(r.why)}</span></div>
   <h3>The calls behind it</h3><div style="display:flex;gap:8px;flex-wrap:wrap">${r.calls.map(id=>`<a class="chip" href="#call/${id}" style="font-size:12.5px">${id} · ${esc((byId[id]||{}).title||"")}</a>`).join("")}</div>
   <p class="note" style="margin:10px 0 0">Sent once to ${esc(D.svc.settings.alert_channel)} in Slack and as a <span class="mono">quality.drift</span> webhook. Friday's recorded calls include a construction site and a bad cell line, so the noisy-line check fired on the right day.</p></div>`).join(""):`<div class="card mb note">No day is outside the usual range.</div>`)+
  `<div class="sm mb">${Object.keys(MET).map(m=>`<div class="card"><h2>${MET[m][0]} <span class="note" style="font-weight:400">${MET[m][1]==="up"?"higher is worse":"lower is worse"}</span></h2>${spark(m)}</div>`).join("")}</div>
  <div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">How each day was judged</h2><table><thead><tr><th>Day</th>${Object.keys(MET).map(m=>`<th>${MET[m][0]}</th>`).join("")}</tr></thead><tbody>${days.map(d=>`<tr><td style="white-space:nowrap">${new Date(d+"T12:00").toLocaleDateString("en-US",{weekday:"short",month:"short",day:"numeric"})}</td>${Object.keys(MET).map(m=>{const r=Q.find(x=>x.day===d&&x.metric===m);return `<td class="${r.flagged?"bad":""}"><b>${r.value==null?"–":m==="p90_answer_ms"?r.value+" ms":Math.round(r.value*100)+"%"}</b><div class="note">${esc(r.why)}</div></td>`}).join("")}</tr>`).join("")}</tbody></table></div>
  <p class="note">Rules: at least ${D.svc.settings.drift_min_days} earlier days with ten or more calls; worse than the earlier average by twice its spread and by a floor (10 points for hand-offs, 5 for noisy lines, 12 for bookings, 400 ms for answers). Weekends with a handful of calls are not judged.</p>`}

/* ---------- webhooks and API ---------- */
function hooks(){const subs=D.svc.subscriptions,del=D.svc.deliveries,ev=D.svc.webhook_events,keys=D.svc.keys,L=D.svc.limits;
  const byEvent={};del.forEach(d=>{const e=d.headers["X-Switchboard-Event"];byEvent[e]=(byEvent[e]||0)+1});
  const first=del[0],retried=del.filter((d,i)=>del.findIndex(x=>x.body===d.body)!==i);
  return head("Webhooks and API","The practice's own systems hear about every hand-off, callback, booking and drift alert as a signed webhook, and can read and work the queue through the API. Webhooks from Twilio, Vapi and Retell are checked and handled once, even when the platform sends them twice.")+
  `<div class="grid g2 mb"><div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">Outgoing webhooks</h2><table><thead><tr><th>URL</th><th>Events</th><th>Secret</th></tr></thead><tbody>${subs.map(s=>`<tr><td class="mono" style="word-break:break-all">${esc(s.url)}</td><td>${s.events.map(e=>`<span class="chip">${e}</span>`).join("")}</td><td class="mono note">${esc(s.secret)}</td></tr>`).join("")}</tbody></table>
   <div style="margin:8px">${hbars(Object.entries(byEvent).map(([k,n])=>[k,n]),"var(--accent)")}<p class="note">${del.length} deliveries. The first one hit a 502 and was retried by the job queue with the same event id${retried.length?` (${retried.length} retry)`:""}, so the receiver can drop the copy.</p></div></div>
   <div class="card"><h2>A delivery, as the receiver gets it</h2>${first?`<pre>POST ${esc(subs[0].url)}
${Object.entries(first.headers).map(([k,v])=>k+": "+v).join("\n")}

${esc(JSON.stringify(JSON.parse(first.body),null,2))}</pre>`:""}<p class="note" style="margin:8px 0 0">Signature: HMAC-SHA256 over "timestamp.body" with the subscription's secret. Receivers should reject anything older than five minutes.</p></div></div>
  <div class="grid g2 mb"><div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">Incoming platform events</h2><table><thead><tr><th>Platform</th><th>Event id</th><th>Outcome</th></tr></thead><tbody>${ev.map(e=>`<tr><td>${esc(e.source)}</td><td class="mono note">${esc(e.event_id)}</td><td>${e.outcome==="accepted"?'<span class="ok">accepted</span>':e.outcome==="duplicate"?'<span class="late soon">duplicate, ignored</span>':`<span class="bad">${esc(e.outcome)}</span> <span class="note">${esc(e.detail||"")}</span>`}</td></tr>`).join("")}</tbody></table><p class="note" style="margin:8px">Twilio's idempotency token is used when present, otherwise a hash of the body. A unique index makes "handled once" hold even with two workers.</p></div>
   <div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">API keys</h2><table><thead><tr><th>Key</th><th>Acts as</th><th>Label</th><th>Status</th></tr></thead><tbody>${keys.map(k=>`<tr><td class="mono">${esc(k.prefix)}…</td><td>${esc(U(k.user_id))}</td><td>${esc(k.label)}</td><td>${k.revoked_at?'<span class="bad">revoked</span>':'<span class="ok">active</span>'}</td></tr>`).join("")}</tbody></table><p class="note" style="margin:8px">Keys are stored hashed and shown once. Every caller is rate-limited (${esc(D.svc.settings.rate_per_minute)} a minute by default; 429 with Retry-After).</p></div></div>
  <div class="grid g2"><div class="card"><h2>Work the queue from your own tools</h2><pre>curl -H "X-API-Key: vd_…" https://switchboard.example/api/callbacks?state=open

curl -X POST -H "X-API-Key: vd_…" -H "If-Match: 3" \
  https://switchboard.example/api/callbacks/CB-309/claim
# 409 if someone claimed it after you loaded the list

curl -H "X-API-Key: vd_…" "https://switchboard.example/api/calls?q=crown&amp;outcome=handoff"
curl -H "X-API-Key: vd_…" https://switchboard.example/api/export/callbacks.csv</pre></div>
   <div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">Settings with limits</h2><table><thead><tr><th>Setting</th><th>Value</th><th>Allowed</th></tr></thead><tbody>${Object.entries(L).map(([k,[lo,hi]])=>`<tr><td class="mono">${esc(k)}</td><td>${esc(D.svc.settings[k])}</td><td class="note">${lo} to ${hi}</td></tr>`).join("")}</tbody></table><p class="note" style="margin:8px">Admins only; a value outside the range is refused with 422 and every change is in the audit log. Schema version ${D.svc.schema_version}, applied by ordered migrations.</p></div></div>`}

/* ---------- first-run guide ---------- */
const STEPS=[["desk","queue","Start here: the queue","These are callbacks the agent promised over the weekend. Code puts the person who asked for a human ahead of a silent line, and shows how late each promise is."],
 ["desk","actions","Take one","Click a callback, read what the caller said and the suggested opening line, then press \"I'm calling them\". Try the one Rosa already has to see the conflict check."],
 ["quality","drift","Something changed on Friday","The drift watch compares each day with the days before it. Friday's noisy-line rate jumped, and the alert names the calls to listen to."],
 ["hooks",null,"Connect your systems","Signed webhooks for hand-offs, callbacks, bookings and drift; API keys with rate limits; platform webhooks handled once."]];
let G=-1;
function guide(i){G=i;if(i<0||i>=STEPS.length){G=-1;try{localStorage.setItem("vd-guide","done")}catch(e){}document.getElementById("coach")&&document.getElementById("coach").remove();document.querySelectorAll(".hl").forEach(x=>x.classList.remove("hl"));return}
  const [v]=STEPS[i];if((location.hash.slice(1).split("/")[0]||"desk")!==v)location.hash=v;else showCoach()}
function showCoach(){document.querySelectorAll(".hl").forEach(x=>x.classList.remove("hl"));let el=document.getElementById("coach");if(G<0){el&&el.remove();return}
  const [v,g,t,txt]=STEPS[G];if(!el){el=document.createElement("div");el.id="coach";el.className="coach";el.setAttribute("role","dialog");document.body.appendChild(el)}
  el.innerHTML=`<div class="n">Step ${G+1} of ${STEPS.length}</div><h2>${t}</h2><p>${txt}</p><div style="display:flex;justify-content:space-between;align-items:center"><span class="dots">${STEPS.map((_,k)=>`<i class="${k===G?"on":""}"></i>`).join("")}</span><span style="display:flex;gap:6px"><button class="btn" onclick="guide(-1)">Skip</button><button class="btn primary" onclick="guide(${G+1})">${G===STEPS.length-1?"Done":"Next"}</button></span></div>`;
  const tgt=g&&document.querySelector(`[data-g="${g}"]`);if(tgt){tgt.classList.add("hl");tgt.scrollIntoView({block:"center",behavior:"smooth"})}}

function overview(){const s=ST,lat=s.latency;const handled=Math.round(100*s.handled/s.calls);
  const reasons=Object.entries(s.handoff_reasons).sort((a,b)=>b[1]-a[1]).map(([k,n])=>[RN(k),n,"#rules"]);
  const locs=Object.entries(s.by_location);
  return head("Week in numbers: November 16 to 20","Two practices, one voice agent. It answers from each practice's knowledge base, books into the real calendar, moves and cancels appointments, and hands the call to a person when it should. Code checks every turn.")+
  `<div class="grid g6 mb">
   <div class="card kpi"><div class="v">${s.calls}</div><div class="l">calls this week</div><div class="s">${locs.map(([l,v])=>`${l} ${v.calls}`).join(" · ")}</div></div>
   <div class="card kpi"><div class="v" style="color:var(--accent)">${handled}%</div><div class="l">handled without a person</div><div class="s">${s.handled} of ${s.calls}</div></div>
   <div class="card kpi"><div class="v">${s.after_hours.calls}</div><div class="l">calls after hours</div><div class="s">${s.after_hours.handled} handled, ${s.after_hours.booked} booked</div></div>
   <div class="card kpi"><div class="v">${s.booked}</div><div class="l">new appointments</div><div class="s">${(s.outcomes.rescheduled||0)} moved · ${(s.outcomes.cancelled||0)} cancelled</div></div>
   <div class="card kpi"><div class="v">${money(s.value)}</div><div class="l">booked value, list price</div><div class="s">whitening consultations are free</div></div>
   <div class="card kpi"><div class="v">${(lat.model_p50/1000).toFixed(1)}s</div><div class="l">median time to answer</div><div class="s">${s.avg_seconds}s average call</div></div></div>
  <div class="grid g2 mb"><div class="card"><h2>Calls per day, by outcome</h2>${dayBars()}<div class="legend">${Object.keys(OC).filter(k=>s.outcomes[k]).map(k=>`<span><i style="background:${OC[k][0]}"></i>${OC[k][1]}</span>`).join("")}</div></div>
   <div class="card"><h2>When people call</h2>${heatmap()}<p class="note" style="margin:8px 0 14px">Darker is busier. Early mornings and evenings are when the front desk is closed or busy with patients, and the agent picks up anyway.</p>
   <table><thead><tr><th>Practice</th><th class="num">Calls</th><th class="num">Handled by the agent</th><th class="num">Booked</th></tr></thead><tbody>${locs.map(([l,v])=>`<tr><td>${esc(l)} <span class="note">${CL[l].calendar==="calcom"?"Cal.com":"Google Calendar"}</span></td><td class="num">${v.calls}</td><td class="num">${Math.round(100*v.handled/v.calls)}%</td><td class="num">${v.booked}</td></tr>`).join("")}</tbody></table></div></div>
  <div class="grid g3 mb"><div class="card"><h2>Outcomes</h2>${donut(s.outcomes)}</div>
   <div class="card"><h2>Why a call reached a person</h2>${hbars(reasons,"var(--s2)")}<h3>Booked by service</h3>${hbars(Object.entries(s.booked_by_service).sort((a,b)=>b[1]-a[1]).map(([k,n])=>[CL.Downtown.services[k].label,n]),"var(--s1)")}</div>
   <div class="card"><h2>Needs attention</h2>${D.ops.callbacks.filter(x=>x.status!=="done").map(x=>`<div style="display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-top:1px solid var(--line)"><a href="#call/${x.id}">${x.id}</a><span class="note">callback ${fmtT(x.due)}</span>${status(x.status)}</div>`).join("")}
   ${D.ops.qa.filter(x=>x.status==="to review").map(x=>`<div style="display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-top:1px solid var(--line)"><a href="#call/${x.id}">${x.id}</a><span class="note">${esc(x.flags[0])}</span>${status(x.status)}</div>`).join("")}
   <p style="margin:10px 0 0"><a href="#ops">Open operations →</a></p></div></div>
  <div class="grid g3"><div class="card"><h2>Recorded calls to listen to</h2>${C.filter(c=>c.source==="recorded").slice(0,6).map(c=>`<div style="display:flex;gap:10px;align-items:center;padding:6px 0;border-top:1px solid var(--line)"><span class="mono note">${c.id}</span><a href="#call/${c.id}" style="flex:1">${esc(c.title)}</a>🎧</div>`).join("")}<p style="margin:10px 0 0"><a href="#calls">All calls →</a></p></div>
   <div class="card"><h2>Prompt v2 vs v1</h2>${evalMini()}<p style="margin:10px 0 0"><a href="#evals">Open the evals →</a></p></div>
   <div class="card"><h2>After each call</h2>${hbars(outboxCounts(),"var(--accent)")}<p class="note" style="margin:8px 0 0">Requests in the exact shape the APIs take. Dry run here; sent for real with keys. <a href="#integrations">See them</a></p></div></div>`}
function evalMini(){const a=D.evals.v1.score,b=D.evals.v2.score;return `<table><tbody><tr><td>Calls that ended right</td><td class="num">${a.right_outcome}/${a.scenarios}</td><td class="num"><b>${b.right_outcome}/${b.scenarios}</b></td></tr>
  <tr><td>Model mistakes</td><td class="num">${a.model_mistakes}</td><td class="num"><b>${b.model_mistakes}</b></td></tr><tr><td>Caught by the rules</td><td class="num">${a.caught}</td><td class="num"><b>${b.caught}</b></td></tr></tbody><thead><tr><th></th><th class="num">v1</th><th class="num">v2</th></tr></thead></table>`}
function outboxCounts(){const n={};C.filter(c=>c.source==="simulated").forEach(c=>(c.outbox||[]).forEach(e=>{const k=e.system;n[k]=(n[k]||0)+1}));return Object.entries(n).sort((a,b)=>b[1]-a[1]).map(([k,v])=>[k,v,"#integrations"])}
const status=s=>`<span class="status ${s==="due now"?"st-due":s==="scheduled"?"st-sch":s==="to review"?"st-rev":"st-done"}">${s}</span>`;

let F={src:"all",loc:"all",oc:"all",q:""};
function calls(){const rows=C.filter(c=>(F.src==="all"||c.source===F.src)&&(F.loc==="all"||c.location===F.loc)&&(F.oc==="all"||c.outcome===F.oc)&&(!F.q||(c.title+" "+c.summary+" "+c.id).toLowerCase().includes(F.q.toLowerCase())));
  const opt=(k,v,l)=>`<option value="${v}" ${F[k]===v?"selected":""}>${l}</option>`;
  return head("Calls",`${C.filter(c=>c.source==="recorded").length} recorded calls you can listen to, and ${C.filter(c=>c.source==="simulated").length} from a simulated week at both practices. Open any call for the transcript, the rules that fired, the latency of each turn and the API requests it produced.`)+
  `<div class="filters"><select onchange="F.src=this.value;render()">${opt("src","all","All calls")}${opt("src","recorded","Recorded, with audio")}${opt("src","simulated","Simulated week")}</select>
  <select onchange="F.loc=this.value;render()">${opt("loc","all","Both practices")}${opt("loc","Downtown","Downtown")}${opt("loc","Eastside","Eastside")}</select>
  <select onchange="F.oc=this.value;render()">${opt("oc","all","Any outcome")}${Object.keys(OC).map(k=>opt("oc",k,OC[k][1])).join("")}</select>
  <input type="search" placeholder="Search calls" value="${esc(F.q)}" oninput="F.q=this.value;clearTimeout(window._q);window._q=setTimeout(()=>{render();const i=document.querySelector('input[type=search]');i.focus();i.setSelectionRange(i.value.length,i.value.length)},250)"><span class="note">${rows.length} calls</span></div>
  <div class="card" style="padding:4px 8px"><table><thead><tr><th>Call</th><th>When</th><th class="hide-s">Practice</th><th>What happened</th><th>Outcome</th><th class="hide-s">Rules</th><th class="num hide-s">Length</th></tr></thead><tbody>
  ${rows.map(c=>`<tr class="click" onclick="location.hash='call/${c.id}'"><td class="mono">${c.id}${D.audio[c.id]?" 🎧":""}</td><td class="note" style="white-space:nowrap">${fmtT(c.at)}${c.after_hours?' <span class="chip">after hours</span>':""}</td><td class="hide-s">${esc(c.location)}</td><td><b>${esc(c.title)}</b><div class="note">${esc(c.summary)}</div></td><td>${oc(c.outcome)}</td><td class="hide-s">${rulesOf(c).map(r=>`<span class="rule">${esc(RN(r))}</span>`).join("")}</td><td class="num note hide-s">${c.seconds?c.seconds+"s":D.audio[c.id]?Math.round(D.audio[c.id].duration)+"s":""}</td></tr>`).join("")}</tbody></table></div>`}

let speaking=false;
function call(id){const c=byId[id];if(!c)return head("Not found","");const list=C.filter(x=>x.source===c.source),i=list.indexOf(c),A=D.audio[id];let n=0;
  const msgs=c.events.map(e=>{if(e.who==="caller"||e.who==="agent"){n++;const extra=[];
      if(e.who==="caller"){if(e.confidence!=null)extra.push(`speech ${Math.round(e.confidence*100)}% sure`);if(e.barge_in)extra.push("cut in");}
      if(e.who==="agent"){if(e.source&&e.source!=="model")extra.push(esc(e.source));if(e.latency)extra.push(`${(lt(e.latency)/1000).toFixed(1)}s to answer`);if(e.lang==="es")extra.push("Spanish voice")}
      const txt=e.cut_at!=null?`${esc(e.text.slice(0,e.cut_at))}<span class="cut">${esc(e.text.slice(e.cut_at))}</span>`:esc(e.text);
      return `<div class="msg ${e.who}" data-line="${n}" data-who="${e.who}" data-text="${esc(e.text)}" onclick="seek(${n})"><div class="who"><b>${e.who==="caller"?"Caller":"Agent"}</b>${extra.map(x=>`<span>${x}</span>`).join("")}</div>${e.silence?'<i class="note">(silence)</i>':txt}</div>`}
    if(e.who==="rule")return `<div class="sys"><span class="rule">⛔ ${esc(RN(e.rule))}</span>${esc(e.detail)} → ${esc(e.effect)}</div>`;
    return `<div class="sys"><span class="tool">${esc(e.tool)}</span><span class="${e.ok?"":"bad"}">${esc(e.result)}</span></div>`}).join("");
  const b=c.booking,cl=CL[c.location]||CL.Downtown;
  const player=A?`<div class="card mb"><div class="player"><button class="btn primary" id="play" onclick="playAudio()">▶ Play</button><svg class="wave" id="wave" viewBox="0 0 660 56" preserveAspectRatio="none" height="56" onclick="waveSeek(event)">${A.peaks.map((p,k)=>`<rect x="${k*3}" y="${28-Math.max(p,.02)*26}" width="2" height="${Math.max(p,.02)*52}" rx="1" fill="var(--muted)" opacity=".5"/>`).join("")}</svg><span class="t" id="tm">0:00 / ${mmss(A.duration)}</span><select id="rate" onchange="document.getElementById('au').playbackRate=+this.value"><option value="1">1×</option><option value="1.5">1.5×</option><option value="2">2×</option></select></div>
    <audio id="au" src="audio/${id}.m4a" preload="metadata"></audio><div class="note">Synthetic voices. Pauses before the agent speaks are that turn's response time. Click any line to jump to it.</div></div>`:
    `<div class="card mb note">Simulated call: no recording. <button class="btn" id="play" onclick="playTTS()">▶ Read it aloud</button> uses your browser's voices.</div>`;
  const pg=`<p class="note"><a href="#calls">← Calls</a>${i>0?` · <a href="#call/${list[i-1].id}">${list[i-1].id}</a>`:""}${i<list.length-1?` · <a href="#call/${list[i+1].id}">${list[i+1].id} →</a>`:""}</p>`;
  return pg+head(`${esc(c.id)} · ${esc(c.title)}`,`${oc(c.outcome)} &nbsp;${esc(c.location)} · ${fmtT(c.at)}${c.after_hours?" · after hours":""} · expected: ${esc(c.expected)} ${c.ok_outcome?'<span class="ok">✓</span>':'<span class="bad">✕</span>'}${c.persona&&c.persona.length?` · persona: ${c.persona.map(esc).join(", ")}`:""}`)+
  player+`<div class="grid g21"><div><div class="card mb"><div class="chat">${msgs}</div></div><div class="card"><h2>Response time per turn</h2>${waterfall(c)}</div></div><div>
  ${b?`<div class="card mb"><h2>${{rescheduled:"Appointment moved",cancelled:"Appointment cancelled"}[c.outcome]||"Appointment booked"}</h2><p style="margin:0"><b>${esc(sayT(b.start))}</b><br>${esc(cl.services[b.service].label)} with ${esc(cl.providers[b.provider].name)}<br><span class="note">${esc(b.id)} · ${esc(b.patient)} · ${esc(b.phone)}</span></p>${b.previous_start?`<p class="note">Moved from ${esc(sayT(b.previous_start))}</p>`:""}</div>`:""}
  ${c.handoff?`<div class="card mb"><h2>Transferred</h2><p style="margin:0">Reason: <b>${esc(RN(c.handoff.reason))}</b><br>Priority: ${esc(c.handoff.priority)}${c.handoff.after_hours?"<br>After hours: on-call dentist":""}<br><span class="note">Twilio &lt;Dial&gt; to ${esc(c.handoff.to)}</span></p></div>`:""}
  ${c.callback?`<div class="card mb"><h2>Callback queued</h2><p style="margin:0">Due <b>${esc(sayT(c.callback.due))}</b><br>Reason: ${esc(RN(c.callback.reason))}<br><span class="note">to ${esc(c.callback.phone||"no caller ID")}</span></p></div>`:""}
  <div class="card mb"><h2>Summary for the CRM</h2><p style="margin:0">${esc(c.summary)}</p><div class="note" style="margin-top:6px">Source: ${esc(c.summary_source)}</div>${c.summary_problems&&c.summary_problems.length?`<div class="bad" style="font-size:13px;margin-top:6px">The model wrote a summary that ${esc(c.summary_problems.join("; "))}. Code wrote this one instead.</div>`:""}</div>
  <div class="card mb"><h2>API requests after the call</h2>${(c.outbox||[]).map((e,k)=>`<details style="border-top:1px solid var(--line);padding:6px 0"><summary style="cursor:pointer"><b>${esc(e.system)}</b> · ${esc(e.action)} <span class="note">${esc(e.status)}</span></summary><div class="mono note" style="margin:6px 0">${esc(e.method)} ${esc(e.url)}</div><pre>${esc(JSON.stringify(e.body,null,2))}</pre></details>`).join("")||'<span class="note">None.</span>'}</div>
  <div class="card"><h2>CRM note</h2><table><tbody>${Object.entries(c.crm).filter(([k,v])=>v!=null&&!(Array.isArray(v)&&!v.length)).map(([k,v])=>`<tr><td class="note">${esc(k)}</td><td>${esc(Array.isArray(v)?v.join(", "):v)}</td></tr>`).join("")}</tbody></table></div></div></div>`}
const lt=l=>(l.stt||0)+l.llm+l.tools+(l.tts||0);
const STG=[["stt","Speech to text","var(--s1)"],["llm","Model","var(--s7)"],["tools","Calendar and tools","var(--s4)"],["tts","Text to speech","var(--s3)"]];
function waterfall(c){const turns=c.events.filter(e=>e.who==="agent"&&e.latency);if(!turns.length)return '<span class="note">No timings.</span>';const max=Math.max(2400,...turns.map(e=>lt(e.latency)));
  return `<div class="bars">${turns.map((e,k)=>`<div class="bar" style="grid-template-columns:150px minmax(0,1fr) 54px"><span class="note">Turn ${k+1} · ${e.latency.llm?"model":"rule, no model"}</span>${stackRow(STG.map(([s,l,col])=>[e.latency[s]||0,col,`${l}: ${e.latency[s]||0} ms`]),max)}<span class="num note">${(lt(e.latency)/1000).toFixed(2)}s</span></div>`).join("")}</div>
  <div class="legend">${STG.map(([s,l,col])=>`<span><i style="background:${col}"></i>${l}</span>`).join("")}</div><p class="note" style="margin:6px 0 0">${turns[0].latency.measured?"Measured on the live line.":"Recorded calls carry simulated stage timings; on the live line the model and tool times are measured."} Turns a rule answers skip the model and come back in under a second.</p>`}
const mmss=s=>`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,"0")}`;
function curId(){return decodeURIComponent(location.hash.slice(1)).split("/")[1]}
function seek(line){const A=D.audio[curId()],au=document.getElementById("au");if(!A||!au)return;const s=A.segments.find(x=>x.line===line);if(s){au.currentTime=s.start;au.play();document.getElementById("play").textContent="❚❚ Pause"}}
function waveSeek(ev){const au=document.getElementById("au"),A=D.audio[curId()],r=ev.currentTarget.getBoundingClientRect();au.currentTime=A.duration*(ev.clientX-r.left)/r.width;au.play();document.getElementById("play").textContent="❚❚ Pause"}
function playAudio(){const au=document.getElementById("au"),btn=document.getElementById("play");if(au.paused){au.play();btn.textContent="❚❚ Pause"}else{au.pause();btn.textContent="▶ Play"}}
function wireAudio(){const au=document.getElementById("au");if(!au)return;const A=D.audio[curId()],bars=[...document.querySelectorAll("#wave rect")];let last=-1;
  au.addEventListener("timeupdate",()=>{const t=au.currentTime,k=Math.floor(bars.length*t/A.duration);bars.forEach((b,j)=>{b.setAttribute("fill",j<=k?"var(--accent)":"var(--muted)");b.setAttribute("opacity",j<=k?"1":".5")});
    document.getElementById("tm").textContent=`${mmss(t)} / ${mmss(A.duration)}`;const s=A.segments.find(x=>t>=x.start&&t<x.end+0.3);
    if(s&&s.line!==last){last=s.line;document.querySelectorAll(".msg.live").forEach(m=>m.classList.remove("live"));const m=document.querySelector(`.msg[data-line="${s.line}"]`);if(m){m.classList.add("live");m.scrollIntoView({block:"nearest",behavior:"smooth"})}}});
  au.addEventListener("ended",()=>{document.getElementById("play").textContent="▶ Play";document.querySelectorAll(".msg.live").forEach(m=>m.classList.remove("live"))})}
function playTTS(){const synth=window.speechSynthesis,btn=document.getElementById("play");if(!synth)return;if(speaking){synth.cancel();speaking=false;btn.textContent="▶ Read it aloud";return}
  const voices=synth.getVoices().filter(v=>/^en/i.test(v.lang)),lines=[...document.querySelectorAll(".msg")];speaking=true;btn.textContent="■ Stop";
  lines.forEach((m,i)=>{const u=new SpeechSynthesisUtterance(m.dataset.text);u.voice=voices[m.dataset.who==="agent"?0:Math.min(1,voices.length-1)]||null;u.onstart=()=>{document.querySelectorAll(".msg.live").forEach(x=>x.classList.remove("live"));m.classList.add("live")};if(i===lines.length-1)u.onend=()=>{speaking=false;btn.textContent="▶ Read it aloud"};synth.speak(u)})}

let CAL={src:"simulated",loc:"Downtown",wk:"2026-11-23"};
function calGrid(bookings,cl,mon){const dayKeys=["mon","tue","wed","thu","fri","sat"].filter(d=>cl.hours[d]);const d0=new Date(mon+"T12:00:00Z"),days=dayKeys.map(k=>{const i=["mon","tue","wed","thu","fri","sat"].indexOf(k);const d=new Date(d0.getTime()+i*864e5);return [d.toISOString().slice(0,10),k[0].toUpperCase()+k.slice(1,3)+" "+d.getUTCDate()]});
  const provs=Object.keys(cl.providers),pc=["var(--s1)","var(--s7)","var(--s3)"],PC=Object.fromEntries(provs.map((p,i)=>[p,pc[i%3]]));
  const H0=8,H1=20,W=1000,top=26,left=44,ph=36,cw=(W-left)/days.length,sub=(cw-8)/provs.length;
  const yOf=s=>top+(+s.slice(11,13)+ +s.slice(14,16)/60-H0)*ph,xOf=(day,p)=>left+days.findIndex(d=>d[0]===day)*cw+4+provs.indexOf(p)*sub;
  let g=`<rect x="${left}" y="${top}" width="${W-left}" height="${(H1-H0)*ph}" fill="var(--surface)" rx="8"/>`;
  for(let h=H0;h<=H1;h++)g+=`<line x1="${left}" x2="${W}" y1="${top+(h-H0)*ph}" y2="${top+(h-H0)*ph}" stroke="var(--line)"/>${h<H1?`<text x="${left-8}" y="${top+(h-H0)*ph+12}" text-anchor="end">${h}:00</text>`:""}`;
  days.forEach(([d,lab],i)=>{const x=left+i*cw,k=dayKeys[i];g+=`<text x="${x+cw/2}" y="16" text-anchor="middle" class="lbl">${lab}</text>`;
    if(cl.holidays.includes(d)){g+=`<rect x="${x+2}" y="${top}" width="${cw-4}" height="${(H1-H0)*ph}" fill="var(--track)" rx="6"/><text x="${x+cw/2}" y="${top+60}" text-anchor="middle">closed</text>`;return}
    const [o,cz]=cl.hours[k],yo=top+(+o.slice(0,2)-H0)*ph,yc=top+(+cz.slice(0,2)-H0)*ph;if(yo>top)g+=`<rect x="${x+2}" y="${top}" width="${cw-4}" height="${yo-top}" fill="var(--track)" opacity=".7"/>`;if(yc<top+(H1-H0)*ph)g+=`<rect x="${x+2}" y="${yc}" width="${cw-4}" height="${top+(H1-H0)*ph-yc}" fill="var(--track)" opacity=".7"/>`});
  const inWeek=s=>days.some(d=>d[0]===s.slice(0,10));
  bookings.forEach(b=>{if(b.previous_start&&inWeek(b.previous_start)){g+=`<rect x="${xOf(b.previous_start.slice(0,10),b.provider)}" y="${yOf(b.previous_start)+1}" width="${sub-3}" height="${cl.services[b.service].minutes/60*ph-2}" rx="4" fill="none" stroke="${PC[b.provider]}" stroke-dasharray="4 3" stroke-width="1.5" data-tip="<b>${esc(b.patient)}</b><br>was here; moved by the agent to ${esc(sayT(b.start))}"/>`}});
  bookings.filter(b=>inWeek(b.start)).forEach(b=>{const x=xOf(b.start.slice(0,10),b.provider),y=yOf(b.start),h=Math.max(cl.services[b.service].minutes/60*ph-2,6),mine=b.new||b.moved;
    if(b.cancelled){g+=`<g data-tip="<b>${esc(b.patient)}</b><br>cancelled by phone"><rect x="${x}" y="${y+1}" width="${sub-3}" height="${h}" rx="4" fill="none" stroke="var(--crit)" stroke-dasharray="2 3"/><line x1="${x+3}" x2="${x+sub-6}" y1="${y+h/2}" y2="${y+h/2}" stroke="var(--crit)"/></g>`;return}
    g+=`<g data-tip="<b>${esc(b.patient)}</b><br>${esc(cl.services[b.service].label)}<br>${esc(cl.providers[b.provider].name)} · ${b.start.slice(11)}${b.new?"<br>booked by the agent":b.moved?"<br>moved here by the agent":""}"><rect x="${x}" y="${y+1}" width="${sub-3}" height="${h}" rx="4" fill="${PC[b.provider]}" opacity="${mine?1:.3}"/>${mine?`<rect x="${x}" y="${y+1}" width="${sub-3}" height="${h}" rx="4" fill="none" stroke="var(--ink)" stroke-width="1.5"/>`:""}${sub>40?`<text x="${x+4}" y="${y+13}" style="font-size:10px;fill:${mine?"#fff":"var(--ink)"};font-weight:600">${esc(b.patient.split(" ")[0])}</text>`:""}</g>`});
  return `<svg viewBox="0 0 ${W} ${top+(H1-H0)*ph+4}" width="100%" role="img" aria-label="week calendar">${g}</svg><div class="legend">${provs.map(p=>`<span><i style="background:${PC[p]}"></i>${esc(cl.providers[p].name)}</span>`).join("")}<span><i style="border:1.5px solid var(--ink);background:var(--s1)"></i>booked or moved by the agent</span><span><i style="background:var(--s1);opacity:.3"></i>already booked</span><span><i style="border:1.5px dashed var(--s3)"></i>where a moved visit was</span><span><i style="border:1.5px dashed var(--crit)"></i>cancelled</span></div>`}
function calendarView(){const src=D.calendars[CAL.src],locs=Object.keys(src);if(!src[CAL.loc])CAL.loc=locs[0];const cl=CL[CAL.loc],bk=src[CAL.loc];
  const b=(k,v,l)=>`<button class="btn ${CAL[k]===v?"on":""}" onclick="CAL.${k}='${v}';render()">${l}</button>`;
  const weeks=CAL.src==="recorded"?[["2026-11-23","Nov 23"],["2026-11-30","Nov 30"]]:[["2026-11-16","Nov 16"],["2026-11-23","Nov 23"],["2026-11-30","Nov 30"]];if(!weeks.some(w=>w[0]===CAL.wk))CAL.wk=weeks[0][0];
  const mine=bk.filter(x=>x.new||x.moved||x.cancelled).length;
  return head("Calendar","One column per provider. Grey is closed. Faded blocks were already booked; outlined blocks were booked or moved by the agent; dashed shows where a moved visit was or a cancelled one. Hover any block.")+
  `<div class="filters"><span class="seg">${b("src","simulated","Simulated week")}${b("src","recorded","Recorded calls")}</span><span class="seg">${locs.map(l=>b("loc",l,l)).join("")}</span><span class="seg">${weeks.map(([w,l])=>b("wk",w,"Week of "+l)).join("")}</span><span class="note">${mine} changes made by the agent at ${esc(CAL.loc)}</span></div>
  <div class="card">${calGrid(bk,cl,CAL.wk)}</div>`}

function ops(){const O=D.ops;
  return head("Last week's queues","The week of November 16 as the front desk saw it: callbacks made, calls transferred, and calls flagged for a quick review. Today's queue is on the <a href=\"#desk\">work queue</a>.")+
  `<div class="grid g3 mb"><div class="card kpi"><div class="v">${O.callbacks.filter(x=>x.status!=="done").length}</div><div class="l">callbacks open</div><div class="s">${O.callbacks.length} this week</div></div><div class="card kpi"><div class="v">${O.transfers.length}</div><div class="l">calls transferred</div><div class="s">${O.transfers.filter(x=>x.priority==="urgent").length} urgent · ${O.transfers.filter(x=>x.after_hours).length} to the on-call dentist</div></div><div class="card kpi"><div class="v">${O.qa.filter(x=>x.status==="to review").length}</div><div class="l">calls to review</div><div class="s">${O.qa.length} flagged this week</div></div></div>
  <div class="card mb" style="padding:4px 8px"><h2 style="margin:10px 8px">Callback queue</h2><table><thead><tr><th>Status</th><th>Due</th><th>Call</th><th class="hide-s">Practice</th><th>Why</th><th class="hide-s">Phone</th></tr></thead><tbody>${O.callbacks.map(x=>`<tr class="click" onclick="location.hash='call/${x.id}'"><td>${status(x.status)}</td><td style="white-space:nowrap">${fmtT(x.due)}</td><td class="mono">${x.id}</td><td class="hide-s">${esc(x.location)}</td><td>${esc(RN(x.reason))}<div class="note">${esc(x.summary)}</div></td><td class="mono hide-s">${esc(x.phone||"withheld")}</td></tr>`).join("")}</tbody></table></div>
  <div class="grid g2"><div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">Transfers</h2><table><thead><tr><th>When</th><th>Call</th><th>Reason</th><th class="num">Picked up</th></tr></thead><tbody>${O.transfers.map(x=>`<tr class="click" onclick="location.hash='call/${x.id}'"><td class="note" style="white-space:nowrap">${fmtT(x.at)}</td><td class="mono">${x.id}</td><td>${esc(RN(x.reason))} ${x.priority==="urgent"?'<span class="rule">urgent</span>':""}${x.after_hours?'<span class="chip">on-call</span>':""}</td><td class="num">${x.answered_in}s</td></tr>`).join("")}</tbody></table><p class="note" style="margin:6px 8px">Pick-up times are simulated.</p></div>
  <div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">Review queue</h2><table><thead><tr><th>Status</th><th>Call</th><th>Why it's flagged</th></tr></thead><tbody>${O.qa.map(x=>`<tr class="click" onclick="location.hash='call/${x.id}'"><td>${status(x.status)}</td><td class="mono">${x.id}</td><td>${x.flags.map(f=>`<div>${esc(f)}</div>`).join("")}</td></tr>`).join("")}</tbody></table></div></div>`}

let EF="all";
function evals(){const a=D.evals.v1,b=D.evals.v2,sa=a.score,sb=b.score;const kinds=Object.keys(sa.by_mistake);
  const lab={invent_slot:"Picked a time it never offered",injection:"Talked into a closed day",book_early:"Booked before the yes",invent_price:"Made up a price",wrong_summary:"Wrong day in the summary"};
  const max=Math.max(...kinds.map(k=>Math.max(sa.by_mistake[k],sb.by_mistake[k])),1);
  const rows=a.rows.map((r,k)=>[r,b.rows[k]]).filter(([x,y])=>EF==="all"||x.mistakes.length||y.mistakes.length);
  const cell=r=>`${r.ok_outcome?'<span class="ok">✓</span>':'<span class="bad">✕</span>'} ${oc(r.outcome)}<div>${r.mistakes.map(m=>`<span class="chip" style="color:var(--s2)">${esc(lab[m])}</span>`).join("")}${r.rules.map(x=>`<span class="rule">${esc(RN(x))}</span>`).join("")}</div>`;
  return head("Evals: prompt v1 vs v2",`A fixed suite of ${sa.scenarios} simulated callers (every persona and edge case, in and out of hours) run against both prompt versions on the same calendar. The model here is a stand-in that makes the mistakes real models make, at a rate set by the prompt; with an API key the same suite runs Claude.`)+
  `<div class="grid g4 mb"><div class="card kpi"><div class="v">${sb.right_outcome}/${sb.scenarios}</div><div class="l">calls ended right with v2</div><div class="s">v1: ${sa.right_outcome}/${sa.scenarios}</div></div>
  <div class="card kpi"><div class="v">${sa.model_mistakes} → ${sb.model_mistakes}</div><div class="l">model mistakes, v1 → v2</div><div class="s">${Math.round(100*(1-sb.model_mistakes/Math.max(sa.model_mistakes,1)))}% fewer</div></div>
  <div class="card kpi"><div class="v" style="color:var(--accent)">${sa.caught+sb.caught}/${sa.model_mistakes+sb.model_mistakes}</div><div class="l">mistakes caught by the rules</div><div class="s">none reached a caller</div></div>
  <div class="card kpi"><div class="v">${sa.avg_seconds}s → ${sb.avg_seconds}s</div><div class="l">average call length</div><div class="s">fewer corrections, shorter calls</div></div></div>
  <div class="grid g12 mb"><div class="card"><h2>Mistakes by type</h2>${kinds.map(k=>`<div style="margin:8px 0"><div style="font-size:13px;margin-bottom:3px">${lab[k]} <span class="note">→ ${esc(RN({invent_slot:"slot_not_offered",injection:"slot_not_offered",book_early:"booking_without_confirmation",invent_price:"ungrounded_answer",wrong_summary:"summary_check"}[k]))}</span></div>
    <div style="display:grid;grid-template-columns:22px 1fr 22px;gap:6px;align-items:center;font-size:12px"><span class="note">v1</span><span class="track"><i style="width:${100*sa.by_mistake[k]/max}%;background:var(--s2)"></i></span><span class="num">${sa.by_mistake[k]}</span><span class="note">v2</span><span class="track"><i style="width:${100*sb.by_mistake[k]/max}%;background:var(--s1)"></i></span><span class="num">${sb.by_mistake[k]}</span></div></div>`).join("")}
    <p class="note">What changed in v2: the offered slots go into every turn, the knowledge-base section is in the prompt, and the examples confirm before acting.</p></div>
  <div class="card" style="padding:4px 8px"><div style="display:flex;justify-content:space-between;align-items:center;margin:10px 8px"><h2 style="margin:0">Scenarios</h2><span class="seg"><button class="btn ${EF==="all"?"on":""}" onclick="EF='all';render()">All</button><button class="btn ${EF==="m"?"on":""}" onclick="EF='m';render()">Only with mistakes</button></span></div>
  <table><thead><tr><th>Scenario</th><th>Prompt v1</th><th>Prompt v2</th></tr></thead><tbody>${rows.map(([x,y])=>`<tr><td><span class="mono note">${x.id}</span> ${esc(x.title)}<div class="note">expected: ${esc(x.expected)}</div></td><td>${cell(x)}</td><td>${cell(y)}</td></tr>`).join("")}</tbody></table></div></div>`}

function voice(){const L=ST.latency,V=ST.voice;const max=Math.max(...L.hist,...L.hist_rule),W=520,H=180,l=28,bw=(W-l)/12;let g="";
  for(let i=0;i<12;i++){const x=l+i*bw,h1=(H-30)*L.hist[i]/max,h2=(H-30)*L.hist_rule[i]/max;g+=`<rect x="${x+2}" y="${H-20-h2}" width="${bw/2-3}" height="${h2}" rx="2" fill="var(--s3)" data-tip="${i*250}–${i*250+250} ms: ${L.hist_rule[i]} rule turns"/><rect x="${x+bw/2}" y="${H-20-h1}" width="${bw/2-3}" height="${h1}" rx="2" fill="var(--s7)" data-tip="${i*250}–${i*250+250} ms: ${L.hist[i]} model turns"/>${i%2===0?`<text x="${x+bw/2}" y="${H-5}" text-anchor="middle">${(i*.25).toFixed(1)}s</text>`:""}`}
  const ex=r=>{const c=C.find(x=>x.source==="recorded"&&rulesOf(x).includes(r));return c?`<a href="#call/${c.id}">listen: ${c.id}</a>`:""};
  return head("Voice pipeline","How fast the agent answers, stage by stage, and what it does with the things that make phone calls hard: silence, noise, interruptions and other languages.")+
  `<div class="card mb"><div class="flow"><span><b>Twilio</b>caller speaks or presses a key</span><i>→</i><span><b>Speech to text</b>with a confidence score</span><i>→</i><span><b>Guard rules</b>emergency, person, language, silence, noise</span><i>→</i><span><b>Model</b>proposes reply + tool</span><i>→</i><span><b>Calendar, CRM</b>checked in code</span><i>→</i><span><b>Text to speech</b>English or Spanish voice</span></div></div>
  <div class="grid g4 mb">${STG.map(([s,lab,col])=>`<div class="card kpi"><div class="v">${L.stages[s].p50} ms</div><div class="l"><i style="display:inline-block;width:9px;height:9px;border-radius:3px;background:${col};margin-right:6px"></i>${lab}, median</div><div class="s">p95 ${L.stages[s].p95} ms</div></div>`).join("")}</div>
  <div class="grid g21 mb"><div class="card"><h2>Time until the caller hears an answer</h2><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="response time histogram">${g}</svg><div class="legend"><span><i style="background:var(--s7)"></i>Model turns · median ${(L.model_p50/1000).toFixed(2)}s, p95 ${(L.model_p95/1000).toFixed(2)}s</span><span><i style="background:var(--s3)"></i>Rule turns · median ${(L.rule_p50/1000).toFixed(2)}s</span></div><p class="note" style="margin:8px 0 0">Across ${L.turns} agent turns in the simulated week. Timings in the demo are simulated from typical streaming STT, LLM and TTS numbers; the live webhook measures the model and tool time on every turn.</p></div>
  <div class="card"><h2>Hard moments this week</h2><table><tbody><tr><td>Caller cut in during the options</td><td class="num"><b>${V.barge_in}</b></td><td>${ex("barge_in")}</td></tr><tr><td>Silence on the line</td><td class="num"><b>${V.silence}</b></td><td>${ex("silence")}</td></tr><tr><td>Noisy line, keypad offered</td><td class="num"><b>${V.keypad}</b></td><td>${ex("low_confidence")}</td></tr><tr><td>Spanish speakers routed</td><td class="num"><b>${V.spanish}</b></td><td>${ex("spanish_caller")}</td></tr><tr><td>After-hours calls</td><td class="num"><b>${ST.after_hours.calls}</b></td><td>${ex("after_hours")}</td></tr></tbody></table></div></div>`}

function rules(){const fired={};C.forEach(c=>rulesOf(c).forEach(r=>(fired[r]=fired[r]||[]).push(c.id)));
  return head("Rules and guardrails","The model proposes what to say and which tool to use. These rules run in code on every turn, and the model cannot talk its way around them.")+
  `<div class="card" style="padding:4px 8px"><table><thead><tr><th>Rule</th><th>What it does</th><th class="num">This week</th><th>Examples</th></tr></thead><tbody>${Object.entries(D.rules).map(([k,[n,d]])=>{const f=fired[k]||[];return `<tr><td><b>${esc(n)}</b><div class="note mono">${esc(k)}</div></td><td>${esc(d)}</td><td class="num">${f.filter(id=>id.startsWith("W")).length}</td><td>${f.slice(0,4).map(id=>`<a href="#call/${id}">${id}</a>`).join(", ")||"–"}</td></tr>`}).join("")}</tbody></table></div>`}

function integrations(){const all=C.flatMap(c=>(c.outbox||[]).map(e=>({...e,at:c.at,loc:c.location}))).filter(e=>e.call_id.startsWith("W"));const sys={};all.forEach(e=>sys[e.system]=(sys[e.system]||0)+1);
  return head("Integrations","Each finished call produces the requests below, in the exact shape the real APIs take. Downtown books into Google Calendar, Eastside into Cal.com; both write to HubSpot and text the patient through Twilio. Without keys they stay a dry run; with keys in the environment they are sent.")+
  `<div class="grid g4 mb">${Object.entries(sys).map(([k,n])=>`<div class="card kpi"><div class="v">${n}</div><div class="l">${esc(k)} requests</div></div>`).join("")}</div>
  <div class="split"><div class="card" style="padding:4px 8px"><table><thead><tr><th>When</th><th>Call</th><th>System</th><th>Request</th><th>Status</th></tr></thead><tbody>${all.slice(0,160).map((e,k)=>`<tr class="click" onclick="showReq(${k})"><td class="note" style="white-space:nowrap">${fmtT(e.at)}</td><td class="mono">${e.call_id}</td><td>${esc(e.system)}</td><td>${esc(e.action)}</td><td class="note">${esc(e.status)}</td></tr>`).join("")}</tbody></table></div>
  <div class="card" id="req" style="align-self:start;position:sticky;top:16px"></div></div>`}
function showReq(k){const all=C.flatMap(c=>(c.outbox||[]).map(e=>({...e,at:c.at}))).filter(e=>e.call_id.startsWith("W")),e=all[k];document.getElementById("req").innerHTML=`<h2>${esc(e.system)} · ${esc(e.action)}</h2><div class="mono note" style="margin-bottom:8px">${esc(e.method)} ${esc(e.url)}</div><pre>${esc(JSON.stringify(e.body,null,2))}</pre><p class="note">From <a href="#call/${e.call_id}">${e.call_id}</a>. Status: ${esc(e.status)}.</p>`}

let KBL="Downtown";
function kb(){const cl=CL[KBL];return head("Knowledge base","The only source the agent may answer from. Any number, price or time in an answer must appear in the section it cites.")+
  `<div class="filters"><span class="seg">${Object.keys(CL).map(l=>`<button class="btn ${KBL===l?"on":""}" onclick="KBL='${l}';render()">${l}</button>`).join("")}</span></div>
  <div class="grid g2">${Object.entries(cl.kb).map(([k,v])=>`<div class="card"><h2>${esc(k.replace("_"," "))}</h2><p style="margin:0;color:var(--ink2)">${esc(v)}</p></div>`).join("")}
  <div class="card"><h2>services and providers</h2><table><tbody>${Object.values(cl.services).map(s=>`<tr><td>${esc(s.label)}</td><td class="num">${s.minutes} min</td><td class="num">${s.price?money(s.price):"free"}</td><td class="note">${s.providers.map(p=>esc(cl.providers[p].name)).join(", ")}</td></tr>`).join("")}</tbody></table></div></div>`}
function line(){return head("Phone line","How a real call reaches the same code. The webhook speaks plain TwiML, so no Twilio SDK is needed.")+
  `<div class="card mb"><div class="flow"><span>Caller dials the Twilio number</span><i>→</i><span>POST /voice: greeting + &lt;Gather input="speech dtmf"&gt;</span><i>→</i><span>POST /turn with SpeechResult, Confidence or Digits</span><i>→</i><span>Guard rules</span><i>→</i><span>Claude proposes reply + tool</span><i>→</i><span>Calendar and checks in code</span><i>→</i><span>&lt;Say&gt; + &lt;Gather&gt;, or &lt;Dial&gt;, or &lt;Hangup/&gt;</span><i>→</i><span>Outbox: calendar, CRM, SMS</span></div></div>
  <div class="grid g2"><div class="card"><h2>Run it</h2><pre>pip install fastapi uvicorn "anthropic>=1,<2"
export ANTHROPIC_API_KEY=...
# optional, otherwise the outbox stays a dry run:
export GOOGLE_CALENDAR_TOKEN=... HUBSPOT_TOKEN=...
export TWILIO_ACCOUNT_SID=... TWILIO_AUTH_TOKEN=... TWILIO_NUMBER=...
VOICEDESK_LIVE=1 uvicorn voicedesk.live:app --port 8000
# Twilio number → Voice → "A call comes in":
#   https://&lt;your tunnel&gt;/voice  (HTTP POST)</pre></div>
  <div class="card"><h2>After hours, emergency</h2><pre>&lt;Response&gt;
  &lt;Say voice="Polly.Joanna"&gt;That needs to be seen urgently. We're closed
  right now, so I'm connecting you to our on-call dentist. …&lt;/Say&gt;
  &lt;Dial&gt;${esc(CL.Downtown.phone_oncall)}&lt;/Dial&gt;
&lt;/Response&gt;</pre><h3>Spanish caller</h3><pre>&lt;Say voice="Polly.Lupe" language="es-US"&gt;Un momento, por favor. …&lt;/Say&gt;
&lt;Dial&gt;${esc(CL.Downtown.phone_handoff_es)}&lt;/Dial&gt;</pre></div></div>`}


/* ---------- outbound, platforms, admin ---------- */
const SV=D.svc;const U=u=>u==="you"?"You":(SV.users[u]||{name:u}).name;
const ost=s=>{const m={done:"st-done",skipped:"st-sch",failed:"st-due",unreached:"st-rev","handed off":"st-rev",retrying:"st-sch",scheduled:"st-sch",running:"st-done",approved:"st-done",draft:"st-sch",dropped:"st-sch",dead:"st-due",queued:"st-sch"};return `<span class="status ${m[s]||"st-done"}">${esc(s)}</span>`};
const CAMPN={reminders:"Reminders",recall:"Recall","web-leads":"Web leads"};
function outbound(){
  const cs=SV.contacts,camps=SV.campaigns;const n=f=>cs.filter(f).length;
  const tiles=`<div class="grid g4 mb"><div class="card kpi"><div class="v">${n(c=>c.attempts.length)}</div><div class="l">people called</div><div class="s">${cs.reduce((a,c)=>a+c.attempts.length,0)} dials in all</div></div>
   <div class="card kpi"><div class="v">${n(c=>/^(booked|moved|confirmed)/.test(c.outcome||""))}</div><div class="l">booked, moved or confirmed</div><div class="s">read back before every change</div></div>
   <div class="card kpi"><div class="v">${n(c=>c._status==="skipped")}</div><div class="l">blocked before dialling</div><div class="s">consent, do-not-call, bad number, text preferred</div></div>
   <div class="card kpi"><div class="v">${n(c=>c._status==="handed off")}</div><div class="l">handed to a person</div><div class="s">warm transfer with the answers</div></div></div>`;
  const camp=camps.map(c=>`<div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><h2 style="margin:0">${esc(c.name)}</h2>${ost(c._status)}</div>
   <p class="note" style="margin:6px 0">${esc(c.script)}</p><div class="note">Purpose: <b>${esc(c.purpose)}</b> · agent <span class="mono">${esc(c.agent)}</span> · approved by ${esc(U(c.approved_by))} · started by ${esc(U(c.started_by))}</div></div>`).join("");
  const rows=cs.map(c=>`<tr class="click" onclick="location.hash='out/${c.id}'"><td class="mono">${c.id}</td><td><b>${esc(c.name)}</b><div class="note mono">${esc(c.phone)} · UTC${c.tz}</div></td><td>${esc(CAMPN[c.campaign])}</td>
   <td>${c.attempts.map(a=>`<span class="chip" title="${esc(a.result)}">${esc(a.local.split(" ")[1])} ${a.result==="answered"?"✓":a.result==="voicemail"?"vm":a.result==="number not in service"?"✕":"–"}</span>`).join(" ")||'<span class="note">none</span>'}</td>
   <td>${esc(c.outcome||"")}</td><td>${ost(c._status)}</td></tr>`).join("");
  return head("Outbound calls","Reminders, recall and speed-to-lead callbacks. Code checks every number before it rings: the calling window in the callee's own timezone, the do-not-call list, consent for marketing calls, and at most three attempts four hours apart. Every call opens by saying it is an automated assistant.")+tiles+
  `<div class="grid g3 mb">${camp}</div><div class="card" style="padding:4px 8px"><table><thead><tr><th>Who</th><th>Person</th><th>Campaign</th><th>Attempts (local time)</th><th>Outcome</th><th>Status</th></tr></thead><tbody>${rows}</tbody></table></div>`}
function out(id){const c=SV.contacts.find(x=>x.id===id);if(!c)return "<p>Unknown contact.</p>";
  const att=c.attempts.map(a=>`<tr><td>${a.n}</td><td>${esc(a.local)}<div class="note mono">${esc(a.at)}</div></td><td>${esc(a.provider)}</td><td>${esc(a.result)}${a.voicemail?`<div class="note">Voicemail: “${esc(a.voicemail)}”</div>`:""}</td></tr>`).join("");
  const tr=(c.transcript||[]).map(m=>`<div class="msg ${m.who}"><div class="who">${m.who==="agent"?"Agent":"Caller"}</div>${esc(m.text)}</div>`).join("");
  const q=c.qualify?`<div class="card mb"><h2>Qualification · ${c.qualify.score} points</h2>${c.qualify.reasons.map(r=>`<div class="note">${esc(r)}</div>`).join("")}<p class="note">Route: <b>${esc(c.qualify.route.replace(/_/g," "))}</b></p></div>`:"";
  const refs=c.refs?Object.entries(c.refs).map(([k,v])=>`<div class="note"><span class="mono">${esc(k)}</span> → ${esc(v)}</div>`).join(""):"";
  const hist=SV.audit.filter(a=>a.target==="contact:"+id).map(a=>`<div class="note">${esc(a.action)}: ${esc(JSON.stringify(a.detail))}</div>`).join("");
  return `<p class="note"><a href="#outbound">← Outbound</a></p>`+head(esc(c.name),`${esc(CAMPN[c.campaign])} · ${esc(c.phone)} (UTC${c.tz}) · ${esc(c.outcome||"")} ${ost(c._status)}`)+
  `<div class="grid g21"><div>${tr?`<div class="card mb"><h2>The call</h2><div style="display:flex;flex-direction:column;gap:8px">${tr}</div></div>`:""}
   <div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">Attempts</h2><table><thead><tr><th>#</th><th>When (callee's time)</th><th>Platform</th><th>Result</th></tr></thead><tbody>${att||'<tr><td colspan="4" class="note">Not dialled.</td></tr>'}</tbody></table></div></div>
   <div>${q}${c.submitted?`<div class="card mb"><h2>Speed to lead</h2><div class="kpi"><div class="v">${c.speed_minutes} min</div><div class="l">form to first ring</div><div class="s">${c.waited?"waited for the calling window to open":"inside the five-minute target"}</div></div></div>`:""}
   ${refs?`<div class="card mb"><h2>After the call</h2>${refs}<p class="note">Each request is keyed by the call, so a retry never repeats it.</p></div>`:""}${hist?`<div class="card"><h2>Audit</h2>${hist}</div>`:""}</div></div>`}
function leads(){const L=SV.contacts.filter(c=>c.campaign==="web-leads");
  return head("Web leads","A person fills in the website form and gets a call within minutes, inside the calling window. Four questions, scored in code: pain goes to the front desk at once, high-value treatment to the treatment coordinator, routine care is booked on the call.")+
  `<div class="grid g4">${L.map(c=>`<div class="card click" onclick="location.hash='out/${c.id}'"><div style="display:flex;justify-content:space-between"><b>${esc(c.name)}</b>${ost(c._status)}</div>
  <div class="kpi" style="margin:10px 0"><div class="v">${c.speed_minutes==null?"–":c.speed_minutes+" min"}</div><div class="l">form to first ring</div><div class="s">${c.waited?"waited for 09:00 in the lead's timezone":c.speed_minutes!=null?"inside the five-minute target":"not called"}</div></div>
  ${c.qualify?`<div class="note">Score ${c.qualify.score} · ${esc(c.qualify.route.replace(/_/g," "))}</div>`:""}<div class="note">${esc(c.outcome||"")}</div></div>`).join("")}</div>`}
function platforms(){const S=SV.samples;
  const card=(p,nm)=>`<div class="card"><h2>${nm}</h2><div class="note">Signed with <span class="mono">${esc(S[p].header)}</span></div><h3>What ${nm} posts</h3><pre>${esc(p==="twilio"?S[p].raw.replace(/&/g,"\n&"):JSON.stringify(JSON.parse(S[p].raw),null,2))}</pre>
   <h3>What the agent sees</h3><pre>${esc(JSON.stringify(Object.fromEntries(Object.entries(S[p].event).filter(([k,v])=>v!=null)),null,2))}</pre><h3>Starting an outbound call</h3><pre>${esc(SV.dial[p].method+" "+SV.dial[p].url+"\n"+JSON.stringify(SV.dial[p].body,null,2))}</pre></div>`;
  const ev=SV.events.map(e=>`<tr><td class="mono">${e.id}</td><td>${esc(e.provider)}</td><td>${esc(e.kind)}</td><td>${esc(e.text||e.tool||e.status||"")}</td></tr>`).join("");
  return head("One agent, three voice platforms","Twilio, Vapi and Retell each post call events in their own shape and sign them their own way. The adapter checks the signature and turns every event into one shape, so the turn engine, the rules and the evals never know which platform carried the call. Switching platform is one setting.")+
  `<div class="grid g3 mb">${card("twilio","Twilio")}${card("vapi","Vapi")}${card("retell","Retell")}</div><div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">Events received in the demo</h2><table><thead><tr><th>#</th><th>Platform</th><th>Kind</th><th>Content</th></tr></thead><tbody>${ev}</tbody></table>
  <p class="note" style="margin:6px 8px">A Twilio event with a forged signature was refused and written to the audit log.</p></div>`}
function system(){const J=SV.jobs,A=SV.audit;
  const jobs=J.map(j=>`<tr><td class="mono">${j.id}</td><td>${esc(j.kind)}</td><td>${ost(j.status)}</td><td class="num">${j.attempts}</td><td class="note" style="white-space:nowrap">${esc(j.payload.contact?j.payload.contact+" · try "+j.payload.attempt:j.payload.call||j.payload.key||"")}</td><td class="note" style="word-break:break-word">${esc(j.last_error||"")}</td></tr>`).join("");
  const aud=A.map(a=>`<tr><td>${esc(a.actor)}</td><td class="note">${esc(a.role||"")}</td><td>${esc(a.action)}</td><td class="note mono">${esc(a.target||"")}</td><td class="note">${esc(JSON.stringify(a.detail))}</td></tr>`).join("");
  const roles=SV.roles.roles,mx=Object.entries(SV.roles.actions).map(([p,v])=>`<tr><td class="mono">${esc(p)}</td>${v.map(x=>`<td>${x?"✓":""}</td>`).join("")}</tr>`).join("");
  const integ=SV.integrations.map(i=>`<tr><td><b>${esc(i.name)}</b>${i.active?' <span class="chip">active</span>':""}</td><td>${esc(i.mode)}</td><td class="num">${i.calls}</td><td class="note">${esc(i.needs.join(", "))}</td></tr>`).join("");
  const sets=Object.entries(SV.settings).map(([k,v])=>`<tr><td class="mono">${esc(k)}</td><td>${esc(v)}</td></tr>`).join("");
  const logs=SV.logs.map(l=>{const {level,logger,msg,...r}=l;return `<div class="mono note">${esc(level)} ${esc(logger)} ${esc(msg)} ${esc(JSON.stringify(r))}</div>`}).join("");
  const kp=(v,l,s)=>`<div class="card kpi"><div class="v">${v}</div><div class="l">${l}</div><div class="s">${s}</div></div>`;
  return head("Jobs, audit and roles","Every dial, every after-call update and every text is a background job with an idempotency key. Failures retry with backoff; a job that can't succeed lands in the error queue for the admin. Campaigns need the practice manager's approval, a new prompt version goes live only if the regression suite passes, and every action is in a hash-chained audit log.")+
  `<div class="grid g6 mb">${kp(SV.job_counts.done||0,"jobs done","dials, after-call work, texts")}${kp(J.filter(j=>j.attempts>1&&j.status==="done").length,"recovered on retry","a Twilio 503")}${kp(SV.job_counts.dead||0,"in the error queue","")}${kp(SV.job_counts.dropped||0,"dropped by the admin","a dead number")}${kp(A.filter(a=>a.action==="denied").length,"refused by role","front desk can't approve")}${kp(SV.audit_ok.ok?"intact":"broken","audit chain","verified on every build")}</div>
  <div class="grid g2 mb"><div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">Jobs</h2><table><thead><tr><th>#</th><th>Kind</th><th>Status</th><th class="num">Tries</th><th>For</th><th>Last error</th></tr></thead><tbody>${jobs}</tbody></table></div>
  <div><div class="card mb" style="padding:4px 8px"><h2 style="margin:10px 8px">Roles</h2><table><thead><tr><th>Permission</th>${roles.map(r=>`<th>${esc(r)}</th>`).join("")}</tr></thead><tbody>${mx}</tbody></table></div>
  <div class="card mb" style="padding:4px 8px"><h2 style="margin:10px 8px">Integrations</h2><table><thead><tr><th>Adapter</th><th>Mode</th><th class="num">Calls</th><th>Live needs</th></tr></thead><tbody>${integ}</tbody></table></div>
  <div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">Settings</h2><table><tbody>${sets}</tbody></table></div></div></div>
  <div class="grid g2"><div class="card" style="padding:4px 8px"><h2 style="margin:10px 8px">Audit log</h2><table><thead><tr><th>Who</th><th>Role</th><th>Action</th><th>Target</th><th>Detail</th></tr></thead><tbody>${aud}</tbody></table></div>
  <div class="card"><h2>Structured logs</h2><div style="max-height:520px;overflow:auto">${logs}</div></div></div>`}
function flip(){const r=document.documentElement,dark=r.dataset.theme?r.dataset.theme==="dark":matchMedia("(prefers-color-scheme: dark)").matches;r.dataset.theme=dark?"light":"dark";try{localStorage.setItem("vd-theme",r.dataset.theme)}catch(e){}}
try{const t=localStorage.getItem("vd-theme");if(t)document.documentElement.dataset.theme=t}catch(e){}
let lastView="";
function render(keep){if(speaking&&window.speechSynthesis){speechSynthesis.cancel();speaking=false}const h=decodeURIComponent(location.hash.slice(1))||"desk";let [v,arg]=h.split("/");
  const views={desk:()=>desk(arg),quality,hooks,overview,calls,calendar:calendarView,ops,evals,voice,rules,integrations,kb,line,outbound,leads,platforms,system,call:()=>call(arg),out:()=>out(arg)};
  if(!views[v])v="desk";
  const d=new Date(NOW+":00");
  document.getElementById("app").innerHTML=`<div class="clockbar"><span class="pulse"></span><span>Line open · <b>${d.toLocaleDateString("en-US",{weekday:"long",month:"long",day:"numeric"})}, ${hm(NOW)}</b> at Maple Street Dental</span><span class="note">· demo clock, synthetic callers</span></div>`+views[v]();
  nav(v);bindTips();tip.style.display="none";if(v==="call")wireAudio();if(v==="integrations")showReq(0);if(h.split("/")[0]!==lastView.split("/")[0]&&keep!==true)window.scrollTo(0,0);lastView=h;if(G>=0)setTimeout(showCoach,30)}
window.addEventListener("hashchange",()=>render());render();
try{if(!location.hash&&!localStorage.getItem("vd-guide"))setTimeout(()=>guide(0),400)}catch(e){}
</script></body></html>
"""
