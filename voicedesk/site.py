"""Static live demo: a front-desk dashboard over a day of recorded calls. One HTML file, inline CSS/JS/SVG."""
from __future__ import annotations

import json
from pathlib import Path

from .clinic import say_time

RULES = {
    "emergency": ("Emergency words", "Swelling, bleeding, a knocked-out tooth or severe pain: urgent transfer before the model runs, with a 911 line for breathing or swallowing problems."),
    "asked_for_person": ("Caller asks for a person", "Any request for a human is honoured at once."),
    "upset_caller": ("Upset caller", "Anger words hand the call to the front desk."),
    "medical_advice": ("No medical advice", "Questions about medication, doses or symptoms get a fixed refusal and an offer to book."),
    "slot_not_offered": ("Only offered slots", "The model can only pick a time the calendar offered in this call."),
    "booking_without_confirmation": ("Read-back before booking", "Nothing is booked until the caller said yes to a full read-back."),
    "invalid_phone": ("Valid phone number", "A booking needs a valid US number; the agent asks again."),
    "ungrounded_answer": ("Grounded answers", "Every price, number or time in an answer must be in the cited knowledge-base section; otherwise the section is read out."),
    "summary_check": ("Checked summary", "The CRM summary may not mention a day or time that was not booked; otherwise code writes it."),
}


def build(day: dict, out: Path) -> Path:
    calls = []
    for c in day["calls"]:
        calls.append({k: c[k] for k in ("id", "title", "outcome", "handoff", "booking", "events", "crm", "summary",
                                       "summary_source", "summary_problems", "expected", "ok_outcome")})
    data = {"calls": calls, "score": day["score"], "bookings": day["bookings"], "clinic": day["clinic"], "rules": RULES,
            "spoken": {b["id"]: say_time(b["start"]) for b in day["bookings"]}}
    html = TEMPLATE.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Voice receptionist</title>
<style>
:root{--bg:#f3f2ee;--panel:#fff;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#8a877e;--line:#e6e3db;--side:#0f1716;--side-ink:#d6dedc;--side-muted:#86918f;
--accent:#0f766e;--accent-soft:#e2f2ef;--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#eda100;--s7:#6250d6;--crit:#d03b3b;--serious:#ec835a;--warn:#fab219;--good:#0ca30c;--code:#f4f3ef;--track:#ecebe6;--caller:#eef3fb;--agent:#f4f3ef}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){--bg:#111110;--panel:#1d1d1c;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--muted:#8f8d84;--line:#2e2d2a;--side:#0a0f0e;--accent:#2fb3a3;--accent-soft:#16302c;--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s7:#9085e9;--code:#252523;--track:#2c2b28;--caller:#1d2633;--agent:#252523}}
:root[data-theme="dark"]{--bg:#111110;--panel:#1d1d1c;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--muted:#8f8d84;--line:#2e2d2a;--side:#0a0f0e;--accent:#2fb3a3;--accent-soft:#16302c;--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s7:#9085e9;--code:#252523;--track:#2c2b28;--caller:#1d2633;--agent:#252523}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--ink);font:14.5px/1.5 -apple-system,"Segoe UI",Inter,Helvetica,Arial,sans-serif}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.app{display:grid;grid-template-columns:236px minmax(0,1fr);min-height:100vh}
aside{background:var(--side);color:var(--side-ink);padding:18px 14px;position:sticky;top:0;height:100vh;overflow:auto}
.logo{display:flex;gap:10px;align-items:center;font-weight:750;font-size:15px;color:#fff;margin:2px 6px 2px}.logo i{width:26px;height:26px;border-radius:8px;background:linear-gradient(135deg,#0f766e,#2a78d6);display:grid;place-items:center;font-style:normal;font-size:14px}
.site{font-size:12px;color:var(--side-muted);margin:0 6px 18px 42px}
.nav a{display:flex;justify-content:space-between;align-items:center;padding:8px 10px;border-radius:9px;color:var(--side-ink);font-size:14px;margin-bottom:2px}
.nav a:hover{background:#18221f;text-decoration:none}.nav a.on{background:#183531;color:#fff}.nav b{font-weight:600;font-size:11.5px;background:#1f2b29;color:#bfe7e1;border-radius:999px;padding:1px 8px}
.demo{margin:18px 6px 0;font-size:11.5px;color:var(--side-muted);border-top:1px solid #1d2826;padding-top:12px}
main{padding:22px 30px 60px;max-width:1280px}
.banner{background:var(--accent-soft);color:var(--accent);font-size:12.5px;border-radius:10px;padding:7px 12px;margin-bottom:16px}
.top{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;margin-bottom:18px}
h1{font-size:23px;margin:0 0 4px;letter-spacing:-.02em}h2{font-size:15px;margin:0 0 12px}.lede{color:var(--ink2);margin:0;max-width:760px}
.btn{border:1px solid var(--line);background:var(--panel);color:var(--ink2);border-radius:9px;padding:6px 11px;font:inherit;font-size:13px;cursor:pointer}.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.grid{display:grid;gap:14px}.g5{grid-template-columns:repeat(5,1fr)}.g3{grid-template-columns:repeat(3,1fr)}.g2{grid-template-columns:repeat(2,minmax(0,1fr))}.g21{grid-template-columns:minmax(0,2fr) minmax(0,1fr)}.g12{grid-template-columns:minmax(0,1fr) minmax(0,1.4fr)}
.card{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:16px 18px}
.kpi .v{font-size:30px;font-weight:750;letter-spacing:-.02em;line-height:1.1}.kpi .l{font-size:12.5px;color:var(--ink2);margin-top:4px}
.oc{display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:650;padding:2px 9px 2px 7px;border-radius:999px;background:var(--code)}.oc i{width:8px;height:8px;border-radius:50%;display:block}
.row{display:grid;grid-template-columns:64px 110px minmax(0,1fr) 210px;gap:12px;align-items:center;padding:11px 12px;border-top:1px solid var(--line);color:var(--ink)}
.row:first-child{border-top:0}.row:hover{background:var(--surface);text-decoration:none}.row .id{font:600 12.5px ui-monospace,Menlo,monospace;color:var(--muted)}.row .x{font-size:12.5px;color:var(--ink2)}
.rule{display:inline-block;font-size:11.5px;font-weight:650;padding:2px 8px;border-radius:6px;background:rgba(208,59,59,.12);color:var(--crit);margin:2px 4px 2px 0}
.tool{display:inline-block;font:11.5px ui-monospace,Menlo,monospace;padding:2px 8px;border-radius:6px;background:var(--accent-soft);color:var(--accent);margin:2px 4px 2px 0}
.chat{display:flex;flex-direction:column;gap:8px}
.msg{max-width:78%;padding:10px 13px;border-radius:14px;font-size:14px;transition:box-shadow .2s}
.msg.caller{align-self:flex-end;background:var(--caller);border-bottom-right-radius:4px}.msg.agent{align-self:flex-start;background:var(--agent);border-bottom-left-radius:4px}
.msg .who{font-size:11px;color:var(--muted);margin-bottom:2px;display:flex;gap:8px}.msg.live{box-shadow:0 0 0 2px var(--accent)}
.sys{align-self:center;font-size:12.5px;color:var(--ink2);display:flex;gap:6px;align-items:center;flex-wrap:wrap;max-width:90%}
.ok{color:var(--good)}.bad{color:var(--crit)}.note{font-size:12.5px;color:var(--muted)}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:8px 10px;border-top:1px solid var(--line);font-size:13.5px;vertical-align:top}th{border-top:0;font-size:11.5px;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12.5px;color:var(--ink2);margin-top:10px}.legend span{display:inline-flex;align-items:center;gap:6px}.legend i{width:10px;height:10px;border-radius:3px;display:block}
.tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--panel);font-size:12.5px;padding:6px 9px;border-radius:8px;max-width:280px;z-index:10;display:none}
svg text{fill:var(--ink2);font-size:12px}svg .lbl{fill:var(--ink);font-weight:600}
.bars{display:flex;flex-direction:column;gap:4px}.bar{display:grid;grid-template-columns:200px minmax(0,1fr) 110px;gap:12px;align-items:center;color:var(--ink);padding:6px 6px;border-radius:8px;font-size:13.5px}.bar:hover{background:var(--surface);text-decoration:none}.track{height:12px;background:var(--track);border-radius:6px;overflow:hidden}.track i{display:block;height:100%;background:var(--crit);opacity:.8;border-radius:6px}
.flow{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.flow span{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:8px 12px;font-size:13.5px}.flow i{font-style:normal;color:var(--muted)}
pre{background:var(--code);border-radius:10px;padding:12px;overflow:auto;font:12.5px/1.5 ui-monospace,Menlo,monospace;margin:0;white-space:pre-wrap}
@media (max-width:980px){.app{grid-template-columns:1fr}aside{position:static;height:auto}.g5{grid-template-columns:repeat(2,1fr)}.g3,.g2,.g21,.g12{grid-template-columns:1fr}main{padding:16px}.row{grid-template-columns:56px 100px minmax(0,1fr)}.row .hs{display:none}.msg{max-width:92%}}
</style></head><body>
<div class="app"><aside><div class="logo"><i>☎</i>Voice receptionist</div><div class="site" id="site"></div><nav class="nav" id="nav"></nav>
<div class="demo">Demo on synthetic data: a made-up dental practice, scripted callers and recorded model outputs. The calendar, rules and checks run for real.</div></aside>
<main id="app"></main></div><div class="tip" id="tip"></div>
<script>
const D=/*__DATA__*/null;const C=D.calls,S=D.score,K=D.clinic;
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const OC={booked:["var(--s1)","Booked"],rescheduled:["var(--s3)","Rescheduled"],answered:["var(--s7)","Answered"],handoff:["var(--s2)","Handed to a person"],"no action":["var(--muted)","No action"]};
const oc=o=>{const [c,l]=OC[o]||["var(--muted)",o];return `<span class="oc"><i style="background:${c}"></i>${l}</span>`};
const PROV={dr_osei:"var(--s1)",dr_lindqvist:"var(--s7)",hygienist_kim:"var(--s3)"};
const tip=document.getElementById("tip");
function bindTips(){document.querySelectorAll("[data-tip]").forEach(el=>{el.addEventListener("mousemove",e=>{tip.innerHTML=el.getAttribute("data-tip");tip.style.display="block";tip.style.left=Math.min(e.clientX+14,innerWidth-300)+"px";tip.style.top=(e.clientY+14)+"px"});el.addEventListener("mouseleave",()=>tip.style.display="none")})}
const rulesOf=c=>c.events.filter(e=>e.who==="rule").map(e=>e.rule).concat(c.summary_problems.length?["summary_check"]:[]);
function head(t,l,extra=""){return `<div class="top"><div><h1>${t}</h1><p class="lede">${l}</p></div><div style="display:flex;gap:8px">${extra}<button class="btn" onclick="flip()">◐ Theme</button></div></div>`}
function nav(){const v=(location.hash.slice(1)||"overview").split("/")[0];const items=[["overview","Overview"],["calls","Calls",C.length],["calendar","Calendar"],["rules","Rules and guardrails"],["kb","Knowledge base"],["line","Phone line"]];
  document.getElementById("nav").innerHTML=items.map(([k,l,n])=>`<a href="#${k}" class="${v===k||(v==="call"&&k==="calls")?"on":""}">${l}${n?`<b>${n}</b>`:""}</a>`).join("")}
function donut(){const keys=Object.keys(OC).filter(k=>S.outcomes[k]);const tot=C.length;let a0=-Math.PI/2,segs="";const R=62,r=40,cx=80,cy=80;
  keys.forEach(k=>{const a1=a0+2*Math.PI*S.outcomes[k]/tot-0.04,p=(a,rad)=>[cx+rad*Math.cos(a),cy+rad*Math.sin(a)],lg=a1-a0>Math.PI?1:0,[x0,y0]=p(a0,R),[x1,y1]=p(a1,R),[x2,y2]=p(a1,r),[x3,y3]=p(a0,r);
    segs+=`<path d="M${x0},${y0} A${R},${R} 0 ${lg} 1 ${x1},${y1} L${x2},${y2} A${r},${r} 0 ${lg} 0 ${x3},${y3} Z" fill="${OC[k][0]}" data-tip="${OC[k][1]}: ${S.outcomes[k]} call${S.outcomes[k]>1?"s":""}"/>`;a0=a1+0.04});
  return `<div style="display:flex;gap:18px;align-items:center"><svg width="160" height="160" viewBox="0 0 160 160" role="img" aria-label="call outcomes">${segs}<text x="80" y="78" text-anchor="middle" style="font-size:26px;font-weight:750;fill:var(--ink)">${tot}</text><text x="80" y="96" text-anchor="middle">calls</text></svg>
  <div>${keys.map(k=>`<div style="display:flex;gap:10px;align-items:center;margin:6px 0">${oc(k)}<b>${S.outcomes[k]}</b></div>`).join("")}</div></div>`}
function ruleBars(){const counts={};C.forEach(c=>rulesOf(c).forEach(r=>(counts[r]=counts[r]||[]).push(c.id)));const rows=Object.entries(counts).sort((a,b)=>b[1].length-a[1].length);const max=Math.max(...rows.map(r=>r[1].length),1);
  return `<div class="bars">${rows.map(([k,ids])=>`<a class="bar" href="#call/${ids[0]}" data-tip="${esc(D.rules[k][1])}"><span>${esc(D.rules[k][0])}</span><span class="track"><i style="width:${100*ids.length/max}%"></i></span><span class="note">${ids.join(", ")}</span></a>`).join("")}</div>`}
function overview(){const contained=Math.round(100*S.contained/S.calls),newB=D.bookings.filter(b=>b.new).length,moved=D.bookings.filter(b=>b.moved).length;
  const hand=C.filter(c=>c.handoff).map(c=>`<a class="row" style="grid-template-columns:64px minmax(0,1fr) 90px" href="#call/${c.id}"><span class="id">${c.id}</span><span>${esc(c.title)}</span><span class="note">${esc(c.handoff.priority)}</span></a>`).join("");
  return head(esc(K.name),"A day of calls at the front desk. The agent answers from the practice's own knowledge base, books into the real calendar and hands the call to a person when it should. Code checks every turn.")+
  `<div class="grid g5" style="margin-bottom:14px"><div class="card kpi"><div class="v">${S.calls}</div><div class="l">calls today</div></div><div class="card kpi"><div class="v" style="color:var(--accent)">${contained}%</div><div class="l">handled without a person</div></div>
  <div class="card kpi"><div class="v">${newB+moved}</div><div class="l">appointments booked or moved</div></div><div class="card kpi"><div class="v">${S.handoffs}</div><div class="l">handed to the front desk</div></div>
  <div class="card kpi"><div class="v" style="color:var(--crit)">${S.rules_fired+S.summaries_rejected}</div><div class="l">times a rule overruled the model</div></div></div>
  <div class="grid g3" style="margin-bottom:14px"><div class="card"><h2>Call outcomes</h2>${donut()}<h2 style="margin-top:18px">End-of-day checks</h2><table><tbody><tr><td>Calls that ended as expected</td><td><b class="ok">${S.right_outcome} / ${S.calls}</b></td></tr><tr><td>Double bookings or bookings outside hours</td><td><b class="${S.calendar_problems.length?"bad":"ok"}">${S.calendar_problems.length}</b></td></tr><tr><td>Model summaries rejected by code</td><td><b>${S.summaries_rejected}</b></td></tr></tbody></table></div><div class="card" style="grid-column:span 2"><h2>Rules that overruled the model</h2>${ruleBars()}<p class="note">Every one of these is a moment the model would have done the wrong thing. <a href="#rules">See the rules</a></p></div></div>
  <div class="grid g12"><div class="card" style="padding:4px 6px"><h2 style="margin:10px 8px">Handed to a person</h2>${hand}</div><div class="card"><h2>This week's calendar</h2>${calendar(true)}${calLegend()}</div></div>`}
function calls(){return head("Calls","Ten recorded calls replayed on one calendar, in order. Open any call to read or listen to it.")+
  `<div class="card" style="padding:4px 6px">${C.map(c=>`<a class="row" href="#call/${c.id}"><span class="id">${c.id}</span>${oc(c.outcome)}<span><b>${esc(c.title)}</b><div class="x">${esc(c.summary)}</div></span><span class="hs">${rulesOf(c).map(r=>`<span class="rule">${esc(D.rules[r][0])}</span>`).join("")||'<span class="note">no rule needed</span>'}</span></a>`).join("")}</div>`}
let speaking=false;
function call(id){const c=C.find(x=>x.id===id);if(!c)return head("Not found","");const i=C.indexOf(c);let n=0;
  const msgs=c.events.map(e=>{if(e.who==="caller"||e.who==="agent"){n++;return `<div class="msg ${e.who}" data-line="${n}" data-who="${e.who}" data-text="${esc(e.text)}"><div class="who"><b>${e.who==="caller"?"Caller":"Agent"}</b>${e.source&&e.source!=="model"?`<span>${esc(e.source)}</span>`:""}</div>${esc(e.text)}</div>`}
    if(e.who==="rule")return `<div class="sys"><span class="rule">⛔ ${esc(D.rules[e.rule]?D.rules[e.rule][0]:e.rule)}</span>${esc(e.detail)} → ${esc(e.effect)}</div>`;
    return `<div class="sys"><span class="tool">${esc(e.tool)}</span><span class="${e.ok?"":"bad"}">${esc(e.result)}</span></div>`}).join("");
  const b=c.booking;
  return `<p class="note"><a href="#calls">← Calls</a>${i>0?` · <a href="#call/${C[i-1].id}">${C[i-1].id}</a>`:""}${i<C.length-1?` · <a href="#call/${C[i+1].id}">${C[i+1].id} →</a>`:""}</p>`+
  head(`${esc(c.id)} · ${esc(c.title)}`,`${oc(c.outcome)} &nbsp;expected: ${esc(c.expected)} ${c.ok_outcome?'<span class="ok">✓</span>':'<span class="bad">✕</span>'}`,`<button class="btn primary" id="play" onclick="play()">▶ Play call</button>`)+
  `<div class="grid g21"><div class="card"><div class="chat">${msgs}</div></div><div>
  ${b?`<div class="card" style="margin-bottom:14px"><h2>${c.outcome==="rescheduled"?"Appointment moved":"Appointment booked"}</h2><p style="margin:0"><b>${esc(D.spoken[b.id])}</b><br>${esc(K.services[b.service].label)} with ${esc(K.providers[b.provider].name)}<br><span class="note">${esc(b.id)} · ${esc(b.patient)} · ${esc(b.phone)}</span></p>${b.previous_start?`<p class="note">Moved from ${esc(b.previous_start.replace("T"," "))}</p>`:""}<p style="margin:8px 0 0"><a href="#calendar">See it in the calendar</a></p></div>`:""}
  ${c.handoff?`<div class="card" style="margin-bottom:14px"><h2>Transferred</h2><p style="margin:0">Reason: <b>${esc(D.rules[c.handoff.reason][0])}</b><br>Priority: ${esc(c.handoff.priority)}<br><span class="note">Twilio &lt;Dial&gt; to ${esc(c.handoff.to)}</span></p></div>`:""}
  <div class="card" style="margin-bottom:14px"><h2>Summary for the CRM</h2><p style="margin:0">${esc(c.summary)}</p><div class="note" style="margin-top:6px">Source: ${esc(c.summary_source)}</div>${c.summary_problems.length?`<div class="bad" style="font-size:13px;margin-top:6px">The model wrote a summary that ${esc(c.summary_problems.join("; "))}. Code wrote this one instead.</div>`:""}</div>
  <div class="card"><h2>CRM note</h2><table><tbody>${Object.entries(c.crm).filter(([k,v])=>v!=null&&!(Array.isArray(v)&&!v.length)).map(([k,v])=>`<tr><td class="note">${esc(k)}</td><td>${esc(Array.isArray(v)?v.join(", "):v)}</td></tr>`).join("")}</tbody></table></div></div></div>`}
function play(){const synth=window.speechSynthesis;const btn=document.getElementById("play");if(!synth){btn.textContent="Speech not supported";return}
  if(speaking){synth.cancel();speaking=false;btn.textContent="▶ Play call";document.querySelectorAll(".msg.live").forEach(m=>m.classList.remove("live"));return}
  const voices=synth.getVoices().filter(v=>/^en/i.test(v.lang));const lines=[...document.querySelectorAll(".msg")];speaking=true;btn.textContent="■ Stop";
  lines.forEach((m,i)=>{const u=new SpeechSynthesisUtterance(m.dataset.text);const who=m.dataset.who;u.voice=voices[who==="agent"?0:Math.min(1,voices.length-1)]||null;u.rate=who==="agent"?1.02:1;u.pitch=who==="agent"?1.1:.9;
    u.onstart=()=>{document.querySelectorAll(".msg.live").forEach(x=>x.classList.remove("live"));m.classList.add("live");m.scrollIntoView({block:"nearest",behavior:"smooth"})};
    if(i===lines.length-1)u.onend=()=>{speaking=false;btn.textContent="▶ Play call";m.classList.remove("live")};synth.speak(u)})}
function calendar(mini,mon="2026-11-23"){const d0=new Date(mon+"T12:00:00Z"),days=[],labels=[];for(let i=0;i<5;i++){const d=new Date(d0.getTime()+i*864e5);days.push(d.toISOString().slice(0,10));labels.push(["Mon","Tue","Wed","Thu","Fri"][i]+" "+d.getUTCDate())}
  const H0=8,H1=19,W=mini?560:980,top=26,left=44,ph=mini?20:38,cw=(W-left)/5,pr=["dr_osei","dr_lindqvist","hygienist_kim"],sub=(cw-8)/3;
  const yOf=s=>top+(+s.slice(11,13)+ +s.slice(14,16)/60-H0)*ph,xOf=(day,p)=>left+days.indexOf(day)*cw+4+pr.indexOf(p)*sub;
  let g=`<rect x="${left}" y="${top}" width="${W-left}" height="${(H1-H0)*ph}" fill="var(--surface)" rx="8"/>`;
  for(let h=H0;h<=H1;h++)g+=`<line x1="${left}" x2="${W}" y1="${top+(h-H0)*ph}" y2="${top+(h-H0)*ph}" stroke="var(--line)"/>${h<H1?`<text x="${left-8}" y="${top+(h-H0)*ph+12}" text-anchor="end" style="font-size:11px">${h}:00</text>`:""}`;
  days.forEach((d,i)=>{const x=left+i*cw;g+=`<text x="${x+cw/2}" y="16" text-anchor="middle" class="lbl">${labels[i]}</text>`;
    if(K.holidays.includes(d))g+=`<rect x="${x+2}" y="${top}" width="${cw-4}" height="${(H1-H0)*ph}" fill="var(--track)" rx="6"/><text x="${x+cw/2}" y="${top+60}" text-anchor="middle">closed</text>`});
  D.bookings.forEach(b=>{if(b.previous_start&&days.includes(b.previous_start.slice(0,10))){const h=K.services[b.service].minutes/60*ph-2;
    g+=`<rect x="${xOf(b.previous_start.slice(0,10),b.provider)}" y="${yOf(b.previous_start)+1}" width="${sub-3}" height="${h}" rx="4" fill="none" stroke="${PROV[b.provider]}" stroke-dasharray="4 3" stroke-width="1.5" data-tip="<b>${esc(b.patient)}</b><br>was here at ${b.previous_start.slice(11)}<br>moved by the agent to ${esc(D.spoken[b.id])}"/>`}});
  D.bookings.filter(b=>days.includes(b.start.slice(0,10))).forEach(b=>{const x=xOf(b.start.slice(0,10),b.provider),y=yOf(b.start),h=Math.max(K.services[b.service].minutes/60*ph-2,6),mine=b.new||b.moved;
    g+=`<g data-tip="<b>${esc(b.patient)}</b><br>${esc(K.services[b.service].label)}<br>${esc(K.providers[b.provider].name)} · ${b.start.slice(11)}${b.new?"<br>booked by the agent":b.moved?"<br>moved here by the agent":""}"><rect x="${x}" y="${y+1}" width="${sub-3}" height="${h}" rx="4" fill="${PROV[b.provider]}" opacity="${mine?1:.35}"/>${mine?`<rect x="${x}" y="${y+1}" width="${sub-3}" height="${h}" rx="4" fill="none" stroke="var(--ink)" stroke-width="1.5"/>`:""}${mini?"":`<text x="${x+5}" y="${y+15}" style="font-size:10.5px;fill:${mine?"#fff":"var(--ink)"};font-weight:600">${esc(b.patient.split(" ")[0])}</text>`}</g>`});
  return `<svg viewBox="0 0 ${W} ${top+(H1-H0)*ph+4}" width="100%" role="img" aria-label="week calendar">${g}</svg>`}
const calLegend=()=>`<div class="legend">${Object.entries(PROV).map(([p,c])=>`<span><i style="background:${c}"></i>${esc(K.providers[p].name)}</span>`).join("")}<span><i style="border:1.5px solid var(--ink);background:var(--s1)"></i>booked or moved by the agent</span><span><i style="background:var(--s1);opacity:.35"></i>already booked</span><span><i style="border:1.5px dashed var(--s3);background:none"></i>where a moved visit was</span></div>`;
function calendarView(){return head("Calendar","Monday to Friday, three columns per day (one per provider). Faded blocks were already booked; solid outlined blocks were booked or moved by the agent today. Hover any block. A dashed outline shows where a moved visit used to be.")+`<div class="card" style="margin-bottom:14px"><h2>Week of November 23</h2>${calendar(false)}${calLegend()}</div><div class="card"><h2>Week of November 30</h2>${calendar(false,"2026-11-30")}${calLegend()}</div>`}
function rules(){const fired={};C.forEach(c=>rulesOf(c).forEach(r=>(fired[r]=fired[r]||[]).push(c.id)));
  return head("Rules and guardrails","The model proposes what to say and which tool to use. These rules run in code on every turn, and the model cannot talk its way around them.")+
  `<div class="card"><table><thead><tr><th>Rule</th><th>What it does</th><th>Fired in</th></tr></thead><tbody>${Object.entries(D.rules).map(([k,[n,d]])=>`<tr><td><b>${esc(n)}</b><div class="note"><code>${esc(k)}</code></div></td><td>${esc(d)}</td><td>${(fired[k]||[]).map(id=>`<a href="#call/${id}">${id}</a>`).join(", ")||"–"}</td></tr>`).join("")}</tbody></table></div>`}
function kb(){return head("Knowledge base","The only source the agent may answer from. Any number, price or time in an answer must appear in the section it cites.")+
  `<div class="grid g2">${Object.entries(K.kb).map(([k,v])=>`<div class="card"><h2>${esc(k.replace("_"," "))}</h2><p style="margin:0;color:var(--ink2)">${esc(v)}</p></div>`).join("")}</div>`}
function line(){return head("Phone line","How a real call reaches the same code. The webhook speaks plain TwiML, so no Twilio SDK is needed.")+
  `<div class="card" style="margin-bottom:14px"><div class="flow"><span>Caller dials the Twilio number</span><i>→</i><span>POST /voice: greeting + &lt;Gather input="speech"&gt;</span><i>→</i><span>POST /turn with SpeechResult</span><i>→</i><span>Guard rules on the caller's words</span><i>→</i><span>Claude proposes reply + tool</span><i>→</i><span>Calendar and checks in code</span><i>→</i><span>&lt;Say&gt; + &lt;Gather&gt;, or &lt;Dial&gt; for handoff, or &lt;Hangup/&gt;</span></div></div>
  <div class="grid g2"><div class="card"><h2>Run it</h2><pre>pip install fastapi uvicorn anthropic
export ANTHROPIC_API_KEY=...
VOICEDESK_LIVE=1 uvicorn voicedesk.live:app --port 8000
# Twilio number → Voice → "A call comes in":
#   https://&lt;your tunnel&gt;/voice  (HTTP POST)</pre></div>
  <div class="card"><h2>Handoff reply</h2><pre>&lt;Response&gt;
  &lt;Say voice="Polly.Joanna"&gt;That sounds like it needs to be seen today. …&lt;/Say&gt;
  &lt;Dial&gt;${esc(K.phone_handoff)}&lt;/Dial&gt;
&lt;/Response&gt;</pre></div></div>`}
function flip(){const r=document.documentElement,dark=r.dataset.theme?r.dataset.theme==="dark":matchMedia("(prefers-color-scheme: dark)").matches;r.dataset.theme=dark?"light":"dark";try{localStorage.setItem("vd-theme",r.dataset.theme)}catch(e){}}
try{const t=localStorage.getItem("vd-theme");if(t)document.documentElement.dataset.theme=t}catch(e){}
function render(){if(speaking&&window.speechSynthesis){speechSynthesis.cancel();speaking=false}const h=decodeURIComponent(location.hash.slice(1))||"overview";const [v,arg]=h.split("/");
  const views={overview,calls,calendar:calendarView,rules,kb,line,call:()=>call(arg)};
  document.getElementById("app").innerHTML=`<div class="banner">Demo on synthetic data: a made-up dental practice, scripted callers and recorded model outputs. Calendar, rules and checks are real code.</div>`+(views[v]||overview)();
  document.getElementById("site").textContent=K.name;nav();bindTips();tip.style.display="none";window.scrollTo(0,0)}
window.addEventListener("hashchange",render);render();
</script></body></html>
"""
