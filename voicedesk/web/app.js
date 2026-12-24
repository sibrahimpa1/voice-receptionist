(() => {
"use strict";
const S = D.svc, V = S.queue_view, NOW = V.at, CL = D.clinics, LOCS = Object.keys(CL), CALL = Object.fromEntries(D.calls.map(c => [c.id, c]));
const $ = s => document.querySelector(s), clone = x => JSON.parse(JSON.stringify(x));
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const M = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], LD = Openings.LONG;
const time = s => { const [h, m] = s.slice(11, 16).split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}` };
const day = s => `${LD[Openings.dow(s)].slice(0, 3)}, ${M[+s.slice(5, 7) - 1]} ${+s.slice(8, 10)}`, when = s => `${day(s)}, ${time(s)}`;
const local = epoch => new Date((epoch - 5 * 3600) * 1000).toISOString().slice(0, 16);
const add = (s, mins) => Openings.S(Openings.T(s) + mins), span = m => m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
const tel = p => { const d = (p || "").replace(/\D/g, "").slice(-10); return d.length === 10 ? `(${d.slice(0, 3)}) ${d.slice(3, 6)}-${d.slice(6)}` : "Number withheld" };
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s, words = s => cap(String(s).replace(/[_.]/g, " ")), pct = (a, b) => b ? Math.round(100 * a / b) + "%" : "0%";
const ampm = s => String(s).replace(/\b([01]\d|2[0-3]):([0-5]\d)\b(?! ?[ap]m)/g, (_, h, m) => time(`2026-01-01T${h}:${m}`));
const PROV = Object.assign({}, ...LOCS.map(l => CL[l].providers)), plain = s => ampm(String(s).replace(/(\d{4}-\d\d-\d\d)T(\d\d:\d\d)/g, (_, a, b) => when(`${a}T${b}`)).replace(/\b[a-z]+_[a-z]+\b/g, k => PROV[k] ? PROV[k].name : k));
const OUT = {booked: "Booked", rescheduled: "Moved", cancelled: "Cancelled", answered: "Answered", callback: "Callback", handoff: "To a person", "no action": "No action"};
const WHY = {asked_for_person: "Asked for a person", upset_caller: "Upset caller", silence: "Silent line", spanish_caller: "Speaks Spanish", emergency: "Emergency", noisy_line: "Noisy line", identity_failed: "Identity not confirmed", agent_unavailable: "Agent couldn't answer"};
const DEST = k => ["front_desk", "bilingual", "coordinator", "oncall", "callback"].includes(k) ? `var(--${k})` : "var(--other)";
const svcName = (loc, k) => (CL[loc].services[k] || {label: k}).label, prov = (loc, k) => (CL[loc].providers[k] || {name: k}).name;
const user = id => id === "patient" ? "Patient" : id === "system" ? "System" : id === "agent" ? "Phone agent" : (S.users[id] || {name: id}).name;
const tag = (t, c = "") => `<span class="tag ${c}">${esc(t)}</span>`;

/* everything the visitor changes lives here, for this visit only */
const X = {me: "helen", loc: "Downtown", day: NOW.slice(0, 10), calls: {q: "", out: "", loc: "", src: ""}, evals: false,
  cb: clone(V.rows), visits: clone(V.visits), op: clone(V.openings), wl: clone(V.waitlist), set: clone(S.settings), jobs: clone(S.jobs), log: [],
  live: clone(S.flow.live), draft: null, versions: clone(S.flow.versions).map(v => ({...v, at: local(v.at), flow: v.version === S.flow.live.version ? clone(S.flow.live.flow) : null})), at: "2026-11-23T10:00", down: []};
const can = a => { const i = S.roles.roles.indexOf(S.users[X.me].role); return !!(S.roles.actions[a] || [])[i] };
const only = a => S.roles.roles.filter((_, i) => S.roles.actions[a][i]).map(r => r.toLowerCase()).join(" or ");
const note = (action, target, detail = {}) => X.log.unshift({at: NOW, actor: X.me, role: S.users[X.me].role, action, target, detail});
let undo = null, tt;
function toast(t, back) { undo = back || null; const el = $("#toast"); el.innerHTML = `<span>${esc(t)}</span>${back ? '<button data-a="undo">Undo</button>' : ""}`; el.className = "on"; clearTimeout(tt); tt = setTimeout(() => el.className = "", back ? 9000 : 5000) }
const go = h => { if (location.hash === "#" + h) render(); else location.hash = h };
const li = (href, a, b, c, on, cls = "") => `<a class="li ${cls}" href="#${href}" ${on ? 'aria-current="true"' : ""}><b>${a}</b><em>${b || ""}</em>${c ? `<small>${c}</small>` : ""}</a>`;
const back = (h, t) => `<a class="back" href="#${h}">Back to ${t}</a>`;
const deny = a => can(a) ? "" : `<p class="mut sec">Only the ${only(a)} can change this.</p>`;

/* ---------- desk ---------- */
const GR = () => +X.set.callback_grace_minutes;
const lateness = r => r.state === "done" ? "Done" : r.late_minutes > 0 ? span(r.late_minutes) + " late" : "due " + time(r.due);
function deskList(sel) {
  const open = X.cb.filter(r => r.state !== "done"), done = X.cb.filter(r => r.state === "done" && (r.done_at || NOW).slice(0, 10) === NOW.slice(0, 10));
  const item = r => li("desk/" + r.id, esc(WHY[r.reason] || r.reason), `<span class="${r.state !== "done" && r.late_minutes > GR() ? "red" : ""}">${lateness(r)}</span>`,
    `${r.state === "claimed" ? esc(user(r.claimed_by)) + " is calling" : tel(r.phone)}, ${esc(r.location)}`, sel === r.id, r.state === "done" ? "done" : "");
  return `<div class="lh">Call back <span>${open.length}</span></div>${open.map(item).join("") || '<div class="none">No callbacks waiting</div>'}
   <div class="lh">Worth a listen <span>${S.review.length}</span></div>${S.review.slice(-5).reverse().map(x => li("call/" + x.id, esc(CALL[x.id].title), "", `${esc(cap(x.review[0].replace("(s)", "")))}, ${day(x.at)}`)).join("")}
   ${done.length ? `<div class="lh">Done today <span>${done.length}</span></div>${done.map(item).join("")}` : ""}`;
}
function opener(r, c) {
  const d = LD[Openings.dow(c.at)], who = S.users[X.me].name.split(" ")[0];
  return r.reason === "spanish_caller" ? `Hola, le llamamos de Maple Street Dental. Usted nos llamó el ${["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"][Openings.dow(c.at)]}. ¿En qué le podemos ayudar?`
    : r.reason === "silence" ? `Hi, this is ${who} at Maple Street Dental. We had a call from this number on ${d} but couldn't hear anyone. Did you need something from us?`
    : r.reason === "upset_caller" ? `Hi, this is ${who} at Maple Street Dental. You called on ${d} and didn't get what you needed. I'm sorry about that. How can I fix it?`
    : `Hi, this is ${who} at Maple Street Dental, returning your call from ${d}. How can I help?`;
}
function desk(id) {
  const r = X.cb.find(x => x.id === id);
  if (!r) return `<p class="none">No callback with that number. <a href="#desk">Open the queue</a></p>`;
  const c = CALL[r.call], said = c.events.filter(e => e.who === "caller" && e.text && !e.silence && e.text !== "(silence)"), mine = r.state === "claimed" && r.claimed_by === X.me, w = can("callbacks.work");
  const log = S.audit.filter(a => a.target === "callback:" + id && a.action !== "callback.promised" && local(a.at) <= NOW).reverse().concat(X.log.filter(a => a.target === "callback:" + id).map(a => ({...a, now: 1})).reverse());
  const what = a => a.action === "callback.overdue" ? `Late, alert sent to ${esc(X.set.alert_channel)}` : `${esc(user(a.actor))} ${{"callback.claimed": "claimed it", "callback.claim": "claimed it", "callback.done": "closed it", "callback.released": "released it", "callback.release": "released it"}[a.action] || esc(words(a.action))}${a.detail.note ? ": " + esc(a.detail.note) : ""}`;
  return `${back("desk", "the queue")}<div class="top"><div><h1>${tel(r.phone)}</h1><p>${esc(WHY[r.reason] || r.reason)}, ${esc(r.location)}. <span class="${r.state !== "done" && r.late_minutes > GR() ? "red" : ""}">Promised for ${time(r.due)}, ${lateness(r).toLowerCase()}</span></p></div>
   <div class="row">${r.state === "open" ? `<button class="btn p" data-a="claim" data-v="${id}" ${w ? "" : "disabled"}>Start callback</button>` : ""}
   ${r.state === "claimed" ? (mine || S.users[X.me].role === "Practice manager" ? `<button class="btn ${mine ? "p" : ""}" data-a="done" data-v="${id}">Mark done</button>` : "") + (mine ? `<button class="btn" data-a="release" data-v="${id}">Release</button>` : `<span class="mut">${esc(user(r.claimed_by))} is calling</span>`) : ""}
   ${r.state === "done" ? tag("Done", "ok") : ""}</div></div>
   ${w ? "" : `<p class="mut">Only the ${only("callbacks.work")} can work the queue.</p>`}
   <div class="sec"><h2>Caller said</h2>${said.map(e => `<p class="quote">${esc(e.text)}</p>`).join("") || '<p class="mut">Nothing. The line stayed silent.</p>'}</div>
   <div class="sec"><h2>Say</h2><p class="sayit">${opener(r, c)}</p></div>
   <div class="sec"><h2>History</h2><ul class="tl"><li><time>${day(c.at)}<br>${time(c.at)}</time><span>Called. <a href="#call/${c.id}">Open the call</a></span></li>${log.map(a => `<li><time>${time(a.now ? a.at : local(a.at))}</time><span>${what(a)}</span></li>`).join("")}</ul></div>`;
}
function work(id, a) {
  const r = X.cb.find(x => x.id === id), was = clone(r);
  if (a === "claim" && r.state === "claimed" && r.claimed_by !== X.me) return toast(`${user(r.claimed_by)} is already calling this patient`);
  Object.assign(r, a === "claim" ? {state: "claimed", claimed_by: X.me} : a === "release" ? {state: "open", claimed_by: null} : {state: "done", done_by: X.me, done_at: NOW});
  note("callback." + {claim: "claimed", release: "released", done: "done"}[a], "callback:" + id);
  if (a === "done") { toast("Callback closed", () => { Object.assign(r, was); note("callback.reopened", "callback:" + id); go("desk/" + id) }); const n = X.cb.find(x => x.state === "open"); if (n && innerWidth > 820) return go("desk/" + n.id) }
  render();
}

/* ---------- calls ---------- */
function callRows() {
  const f = X.calls, q = f.q.trim().toLowerCase();
  return D.calls.filter(c => (!f.out || c.outcome === f.out) && (!f.src || c.source === f.src) && (!q || (c.id + " " + c.title + " " + (c.summary || "") + " " + c.events.map(e => e.text || "").join(" ")).toLowerCase().includes(q))).sort((a, b) => a.at < b.at ? 1 : -1);
}
const opt = (rows, v) => rows.map(([k, l]) => `<option value="${esc(k)}" ${k === v ? "selected" : ""}>${esc(l)}</option>`).join("");
const callItems = sel => { const rows = callRows(); return `<div class="lh">Calls <span>${rows.length}</span></div>${rows.slice(0, 80).map(c => li("call/" + c.id, esc(c.title), OUT[c.outcome], `${when(c.at)}, ${esc(c.location)}${D.audio[c.id] ? ", audio" : ""}`, sel === c.id)).join("") || '<div class="none">No calls match</div>'}${rows.length > 80 ? `<div class="none">Showing 80 of ${rows.length}. Search to narrow it down.</div>` : ""}` };
const callsList = sel => `<div class="find" style="padding-top:8px"><input type="search" id="q" placeholder="Search calls" aria-label="Search calls" value="${esc(X.calls.q)}">
  <select aria-label="Outcome" data-f="out">${opt([["", "All outcomes"], ...Object.entries(OUT).filter(([k]) => D.calls.some(c => c.outcome === k))], X.calls.out)}</select>
  <select aria-label="Source" data-f="src">${opt([["", "All sources"], ["sample", "With audio"], ["simulated", "Simulated"]], X.calls.src)}</select></div><div id="rows">${callItems(sel)}</div>`;
const RULE = {transfer_unanswered: "Nobody picked up", nobody_there: "Nobody at that desk"};
const rn = r => (D.rules[r] || [RULE[r] || (Flow.route(X.live.flow, r) || {}).name || words(r)])[0];
const TOOL = {find_slots: "Calendar", choose: "Choice", book: "Calendar", lookup_booking: "Calendar", cancel: "Calendar", identity: "Identity", keypad: "Keypad", answer: "Answers"};
let audio = null;
function transcript(c) {
  let n = 0;
  return c.events.map(e => {
    if (e.who === "caller" || e.who === "agent") {
      n++; const a = e.who === "agent", l = e.latency, ms = l ? (l.stt || 0) + (l.llm || 0) + (l.tools || 0) + (l.tts || 0) : 0;
      const txt = e.silence ? '<span class="mut">Silence</span>' : e.digits ? `Pressed ${esc(e.digits)}` : e.interrupted && e.cut_at ? esc(e.text.slice(0, e.cut_at)) + `<s>${esc(e.text.slice(e.cut_at))}</s>` : esc(e.text);
      return `<div class="tr ${a ? "ag" : "ca"}" data-line="${n}"><span>${a ? "Agent" : "Caller"}</span><span lang="${e.lang === "es" || (!a && c.lang === "es") ? "es" : "en"}">${D.audio[c.id] ? `<button data-a="seek" data-v="${n}" title="Play from here">${txt}</button>` : txt}${e.confidence && e.confidence < .5 ? ' <span class="mut">(hard to hear)</span>' : ""}</span><span title="${a && l ? `Speech to text ${l.stt || 0} ms, model ${l.llm || 0} ms, tools ${l.tools || 0} ms, speech ${l.tts || 0} ms` : ""}">${ms ? (ms / 1000).toFixed(1) + " s" : ""}</span></div>`;
    }
    if (e.who === "rule") return `<div class="tr sys"><span></span><span><b>${esc(rn(e.rule))}</b>. ${esc(plain(cap(e.detail)))}: ${esc(plain(e.effect))}</span></div>`;
    return `<div class="tr sys"><span></span><span class="${e.ok === false ? "red" : ""}"><b>${esc(TOOL[e.tool] || words(e.tool))}</b>. ${esc(plain(cap(e.result)))}</span></div>`;
  }).join("");
}
function wave(a) { const w = 100 / a.peaks.length; const bars = a.peaks.map((p, i) => `<rect x="${i * w}" y="${50 - Math.max(2, p * 48)}" width="${w * .6}" height="${Math.max(4, p * 96)}"/>`).join(""); return `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><defs><clipPath id="done"><rect id="cl" width="0" height="100"/></clipPath></defs><g fill="#a7b1bd">${bars}</g><g fill="#b8144f" clip-path="url(#done)">${bars}</g></svg>` }
const LEVEL = ["Not checked", "Number matches", "Date of birth confirmed", "Texted code confirmed"];
function call(id) {
  const c = CALL[id]; if (!c) return `<p class="none">No call with that number. <a href="#calls">All calls</a></p>`;
  const a = D.audio[id], b = c.booking, end = c.handoff || c.callback, cb = X.cb.find(r => r.call === id);
  return `${back("calls", "calls")}<div class="top"><div><h1>${esc(c.title)}</h1><p>${when(c.at)}, ${esc(c.location)}${c.after_hours ? ", after hours" : ""}. ${tel(c.caller_id)}</p></div>${tag(OUT[c.outcome])}</div>
   ${a ? `<div class="play"><button class="btn p" data-a="play" id="pb" aria-label="Play">Play</button><div class="wv">${wave(a)}<input type="range" id="seek" min="0" max="${a.duration}" step="0.1" value="0" aria-label="Position in the call"></div><span id="pt">0:00 / ${mmss(a.duration)}</span></div>` : ""}
   <div>${transcript(c)}</div>
   <div class="sec"><h2>Result</h2><dl class="facts"><dt>Summary</dt><dd>${esc(c.summary || "None")}${c.summary_problems && c.summary_problems.length ? ` ${tag("Rewritten by code", "amb")}` : ""}</dd>
   ${b ? `<dt>Visit</dt><dd>${esc(b.patient)}, ${esc(svcName(c.location, b.service).toLowerCase())}, ${when(b.start)} with ${esc(prov(c.location, b.provider))}${b.previous_start ? ` (was ${when(b.previous_start)})` : ""}</dd>` : ""}
   ${end ? `<dt>${c.handoff ? "Sent to" : "Callback"}</dt><dd>${c.handoff ? tel(c.handoff.to) + ", " + esc((WHY[end.reason] || rn(end.reason)).toLowerCase()) : `${when(end.due)}${cb ? `. <a href="#desk/${cb.id}">Open the callback</a>` : ""}`}</dd>` : ""}
   ${c.identity ? `<dt>Identity</dt><dd>${LEVEL[c.identity]}</dd>` : ""}<dt>Call</dt><dd>${id}, ${c.source === "sample" ? "sample with synthetic voices" : "simulated caller"}</dd></dl></div>
   ${c.outbox && c.outbox.length ? `<div class="sec"><h2>Sent after the call</h2>${c.outbox.map(o => `<details><summary>${esc(o.system)}: ${esc(o.action)} ${tag(cap(o.status))}</summary><pre>${esc(o.method)} ${esc(o.url)}\n${esc(JSON.stringify(o.body, null, 2))}</pre></details>`).join("")}</div>` : ""}`;
}
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
function player(id) {
  if (audio) { audio.pause(); audio = null }
  const a = D.audio[id]; if (!a || !$("#seek")) return;
  const me = audio = new Audio(`audio/${id}.m4a`); audio.preload = "none";
  const draw = () => { const t = me.currentTime; if (audio !== me || !$("#cl")) return; $("#cl").setAttribute("width", 100 * t / a.duration); $("#seek").value = t; $("#pt").textContent = `${mmss(t)} / ${mmss(a.duration)}`;
    const s = t > 0 && a.segments.filter(x => x.start <= t + .05).pop(); document.querySelectorAll(".tr.now").forEach(x => x.classList.remove("now")); const el = s && document.querySelector(`[data-line="${s.line}"]`); if (el) el.classList.add("now") };
  audio.ontimeupdate = draw; audio.onplay = audio.onpause = audio.onended = () => { const p = $("#pb"); if (p && audio === me) { p.textContent = me.paused ? "Play" : "Pause"; p.setAttribute("aria-label", p.textContent) } };
  audio.onerror = () => toast("The audio could not be loaded");
}

/* ---------- schedule ---------- */
const cal = loc => ({data: CL[loc], bookings: X.visits[loc], now: NOW});
const live = o => ["open", "offering", "unfilled"].includes(o.state) && o.start > NOW;
const gapOf = o => Openings.gap(cal(o.location), o.provider, o.start);
const ranked = (o, g) => Openings.rank(cal(o.location), o.provider, g, X.wl.filter(w => w.location === o.location), o.offers.map(f => f.entry));
const OPS = {open: "Not offered", offering: "On offer", unfilled: "No taker", filled: "Filled", closed: "Put back", taken: "Taken"};
function schedList(sel) {
  const rows = X.op.filter(o => o.start.slice(0, 10) >= NOW.slice(0, 10)).sort((a, b) => a.start < b.start ? -1 : 1), it = o => li("schedule/" + o.id, when(o.start), `<span class="${o.state === "filled" ? "ok" : ""}">${OPS[o.state]}</span>`, `${esc(prov(o.location, o.provider))}, ${esc(o.location)}`, sel === o.id, live(o) ? "" : "done");
  const a = rows.filter(live), z = rows.filter(o => !live(o) && o.state !== "closed"), w = X.wl.filter(w => w.state === "waiting");
  return li("schedule/day/" + X.day, "Calendar", day(X.day), "", sel === "day") + li("schedule/waitlist", "Waiting list", w.length, "", sel === "waitlist") +
    `<div class="lh">Cancelled times <span>${a.length}</span></div>${a.map(it).join("") || '<div class="none">No free times to fill</div>'}${z.length ? `<div class="lh">Closed <span>${z.length}</span></div>${z.map(it).join("")}` : ""}`;
}
function dayGrid(loc, date, sel) {
  const d = CL[loc], dn = Openings.DAYS[Openings.dow(date)], hrs = d.holidays.includes(date) ? null : d.hours[dn];
  const nav = `<div class="top"><div><h1>${day(date)}</h1><p>${hrs ? `${esc(loc)}, open ${time(date + "T" + hrs[0])} to ${time(date + "T" + hrs[1])}` : `${esc(loc)}, closed`}</p></div><div class="row"><select aria-label="Practice" data-c="loc" style="width:auto">${opt(LOCS.map(l => [l, l]), loc)}</select><button class="btn" data-a="day" data-v="-1" ${date <= "2026-11-23" ? "disabled" : ""}>Previous</button><button class="btn" data-a="day" data-v="1" ${date >= "2026-12-04" ? "disabled" : ""}>Next</button></div></div>`;
  if (!hrs) return nav + `<p class="none">${d.holidays.includes(date) ? "Closed for the holiday." : "The practice is closed on this day."}</p>`;
  const lo = Openings.T(date + "T" + hrs[0]), hi = Openings.T(date + "T" + hrs[1]), P = 1.3, ps = Object.keys(d.providers), y = s => (Openings.T(s) - lo) * P;
  let h = ""; for (let t = lo; t <= hi; t += 60) h += `<span style="top:${(t - lo) * P}px">${+Openings.S(t).slice(11, 13) % 12 || 12} ${Openings.S(t).slice(11, 13) < 12 ? "am" : "pm"}</span>`;
  const ops = X.op.filter(o => o.location === loc && live(o) && o.start.slice(0, 10) === date);
  return nav + `<div class="scroll" style="padding:0 0 12px"><div class="day" style="grid-template-columns:52px repeat(${ps.length},minmax(0,1fr))"><div></div>${ps.map(p => `<div class="hd">${esc(d.providers[p].name.replace(", hygienist", ""))}<span>${d.providers[p].name.includes("hygienist") ? "Hygienist" : "Dentist"}</span></div>`).join("")}
   <div class="hrs" style="height:${(hi - lo) * P}px">${h}</div>${ps.map(p => { const on = d.providers[p].days.includes(dn);
     return `<div class="lane ${on ? "" : "off"}" ${on ? "" : 'title="Not in on this day"'}>${date === NOW.slice(0, 10) ? `<div class="nowl" style="top:${y(NOW)}px"></div>` : ""}${X.visits[loc].filter(b => b.provider === p && !b.cancelled && b.start.slice(0, 10) === date).sort((a, b) => a.start < b.start ? -1 : 1).map(b => { const m = d.services[b.service].minutes; return `<button class="vis ${sel === b.id ? "sel" : ""}" style="top:${y(b.start)}px;height:${m * P - 1}px" data-a="visit" data-v="${b.id}" aria-pressed="${sel === b.id}"><b>${esc(b.patient)}</b><span>${time(b.start)}, ${esc(svcName(loc, b.service).split(" ")[0].toLowerCase())}</span></button>` }).join("")}
     ${ops.filter(o => o.provider === p).map(o => { const f = o.state === "offering" && o.offers[o.offers.length - 1], g = f ? {from: f.start, minutes: d.services[f.service].minutes} : gapOf(o); return g ? `<a class="vis op ${sel === o.id ? "sel" : ""}" style="top:${y(g.from)}px;height:${Math.max(36, g.minutes * P - 1)}px" href="#schedule/${o.id}"><b>${f ? "On offer" : "Free"}</b><span>${f ? "until " + time(f.expires) : g.minutes + " min"}</span></a>` : "" }).join("")}</div>` }).join("")}</div></div>`;
}
function openingPane(o) {
  const n = o.offers.length, f = o.state === "offering" ? o.offers[n - 1] : null, w = can("schedule.edit"), g = live(o) && !f ? gapOf(o) : null, r = g ? ranked(o, g) : null;
  const past = o.offers.filter(x => x !== f), took = o.offers.find(x => x.state === "accepted");
  return `<div class="side"><h2>${when(o.start)}</h2><p class="mut">${esc(prov(o.location, o.provider))}, ${esc(o.location)}${g ? `, ${g.minutes} minutes free` : ""}</p>
   ${f ? `<div class="cand"><div class="row"><b>${esc(f.name)}</b><span class="mut">until ${time(f.expires)}</span></div><p>Text sent ${time(f.sent)} for ${time(f.start)}. The time is held.</p><div class="row" style="justify-content:flex-start;margin-top:8px"><button class="btn sm" data-a="withdraw" data-v="${o.id}" ${w ? "" : "disabled"}>Withdraw offer</button></div></div>
     <p class="mut" style="margin-top:12px">Demo: how does ${esc(f.name.split(" ")[0])} answer?</p><div class="row" style="margin-top:4px"><button class="btn sm" data-a="reply" data-v="yes" data-o="${o.id}">Yes</button><button class="btn sm" data-a="reply" data-v="no" data-o="${o.id}">No</button><button class="btn sm" data-a="reply" data-v="none" data-o="${o.id}">No reply</button></div>` : ""}
   ${took ? `<p style="margin-top:12px">${tag("Filled", "ok")} ${esc(took.name)} took ${time(took.start)}.</p>` : ""}
   ${past.length ? `<h3 class="sec">Asked</h3><ul class="pts">${past.map(x => `<li><span>${esc(x.name)}, ${time(x.sent)}</span><span class="${x.state === "accepted" ? "ok" : ""}">${cap(x.state)}</span></li>`).join("")}</ul>` : ""}
   ${r ? `${r.fits.length ? `<button class="btn p" style="margin:12px 0 4px" data-a="offer" data-v="${o.id}" ${w ? "" : "disabled"}>Text ${esc(r.fits[0].name)}</button>${w ? "" : `<p class="mut">Only the ${only("schedule.edit")} can send offers.</p>`}` : '<p class="none">Nobody on the waiting list fits this time.</p>'}
     ${r.fits.map(x => `<div class="cand"><div class="row"><b>${esc(x.name)}</b><b title="Points">${x.score}</b></div><span class="mut">${esc(svcName(o.location, x.service))} at ${time(x.start)}</span><ul class="pts">${x.parts.map(([t, p]) => `<li><span>${esc(t)}</span><span>${p}</span></li>`).join("")}</ul></div>`).join("")}
     ${r.out.length ? `<h3 class="sec">Doesn't fit</h3><ul class="pts">${r.out.map(x => `<li><span>${esc(x.name)}</span><span style="text-align:right">${esc(ampm(x.why))}</span></li>`).join("")}</ul>` : ""}` : ""}
   ${live(o) || o.state === "filled" ? "" : `<p class="none">${o.state === "closed" ? "The visit was put back." : o.state === "taken" ? "A caller booked this time." : "This time has passed."}</p>`}</div>`;
}
let selVisit = null;
function schedule(id, arg) {
  if (id === "waitlist") return `${back("schedule", "the schedule")}<div class="top"><h1>Waiting list</h1></div><div class="scroll"><table><thead><tr><th>Patient</th><th>Visit</th><th>Practice</th><th>When</th><th>Notice</th><th>Since</th><th></th></tr></thead><tbody>${X.wl.map(w => `<tr><td><b>${esc(w.name)}</b><br><span class="mut nw">${tel(w.phone)}</span></td><td>${esc(svcName(w.location, w.service))}${w.providers && w.providers.length ? `<br><span class="mut">${w.providers.map(p => esc(prov(w.location, p))).join(", ")} only</span>` : ""}</td><td>${esc(w.location)}</td><td>${w.days.map(d => cap(d)).join(", ")}<br><span class="mut nw">${time("2026-01-01T" + w.from)} to ${time("2026-01-01T" + w.to)}</span></td><td class="nw">${w.notice_hours} h</td><td class="nw">${day(w.since + "T00:00")}</td><td>${w.state === "booked" ? tag("Booked", "ok") : w.soon ? tag("See soon", "amb") : ""}</td></tr>`).join("")}</tbody></table></div>`;
  const o = X.op.find(x => x.id === id);
  if (o) { X.loc = o.location; X.day = o.start.slice(0, 10); selVisit = null }
  if (id === "day" && /^2026-1[12]-\d\d$/.test(arg || "")) X.day = arg;
  const v = selVisit && X.visits[X.loc].find(b => b.id === selVisit && b.start.slice(0, 10) === X.day);
  const pane = o ? openingPane(o) : v ? `<div class="side"><h2>${esc(v.patient)}</h2><p class="mut">${esc(svcName(X.loc, v.service))}, ${when(v.start)} with ${esc(prov(X.loc, v.provider))}</p><p style="margin-top:8px">${tel(v.phone)}</p><div class="row" style="margin-top:16px"><button class="btn" data-a="cancel" data-v="${v.id}" ${can("schedule.edit") && v.start > NOW ? "" : "disabled"}>Cancel visit</button></div>${can("schedule.edit") ? "" : `<p class="mut" style="margin-top:8px">Only the ${only("schedule.edit")} can cancel visits.</p>`}</div>` : "";
  return `${back("schedule", "the schedule")}<div class="sched ${pane ? "two" : ""}"><div>${dayGrid(X.loc, X.day, o ? o.id : v ? v.id : "")}</div>${pane}</div>`;
}
const freed = (loc, provider, start, service, visit) => {
  if (Openings.T(start) - Openings.T(NOW) < 60 * CL[loc].min_lead_hours) return null;
  const g = Openings.gap(cal(loc), provider, start), same = g && X.op.find(x => live(x) && x.state !== "offering" && x.location === loc && x.provider === provider && (gapOf(x) || {}).from === g.from);
  if (same) return same.id;
  const o = {id: "OP-" + String(X.op.length + 11).padStart(2, "0"), location: loc, provider, start, service, visit, state: "open", offers: [], at: NOW};
  X.op.push(o); return o.id;
};
function cancelVisit(id) {
  const loc = X.loc, b = X.visits[loc].find(x => x.id === id); b.cancelled = true; selVisit = null;
  const oid = freed(loc, b.provider, b.start, b.service, id); note("visit.cancelled", "visit:" + id);
  toast(`${b.patient}'s visit cancelled`, () => {
    const o = X.op.find(x => x.id === oid);
    if (o && o.state === "filled") return toast("Someone else has that time now");
    delete b.cancelled; note("visit.reinstated", "visit:" + id);
    if (o && o.visit === id) { if (o.state === "offering") o.offers[o.offers.length - 1].state = "withdrawn"; o.state = "closed" }
    go("schedule/day/" + b.start.slice(0, 10));
  });
  go(oid ? "schedule/" + oid : "schedule/day/" + b.start.slice(0, 10));
}
function offer(o, at = NOW) {
  const g = gapOf(o), r = g && ranked(o, g);
  if (!r || !r.fits.length) { o.state = g ? "unfilled" : "taken"; return null }
  const b = r.fits[0]; o.offers.push({n: o.offers.length + 1, entry: b.id, name: b.name, service: b.service, start: b.start, score: b.score, sent: at, expires: add(at, +X.set.offer_hold_minutes), state: "sent"}); o.state = "offering"; return b;
}
function reply(o, a) {
  const f = o.offers[o.offers.length - 1], w = X.wl.find(x => x.id === f.entry);
  if (a === "yes") {
    f.state = "accepted"; o.state = "filled"; w.state = "booked"; const old = w.visit && X.visits[o.location].find(b => b.id === w.visit && !b.cancelled);
    X.visits[o.location].push({id: "B-" + (9000 + X.visits[o.location].length), patient: f.name, phone: w.phone, service: f.service, provider: o.provider, start: f.start});
    if (old) { old.cancelled = true; freed(o.location, old.provider, old.start, old.service, null) }
    toast(`${f.name} is booked for ${when(f.start)}`);
  } else { f.state = a === "no" ? "declined" : "no answer"; o.state = "open"; const b = offer(o, a === "no" ? NOW : f.expires), t = `${f.name} ${a === "no" ? "passed" : "didn't reply"}.`; toast(b ? `${t} ${b.name} was asked next.` : `${t} Nobody else fits.`) }
  render();
}

/* ---------- routing ---------- */
const FL = () => X.draft || X.live.flow, bad = () => Flow.problems(FL(), LOCS, D.emergency);
const steps = (fl, r) => r.steps.map(s => (fl.destinations[s.to] || {name: "Missing"}).name + (s.ring ? ` ${s.ring} s` : "")).join(", then ");
function changes(a, b) {
  const out = [], j = JSON.stringify;
  for (const r of b.routes) { const o = Flow.route(a, r.id), n = Flow.name(b, r.id); if (!o) out.push(`${n} added: ${steps(b, r)}`); else if (j(o.steps) !== j(r.steps)) out.push(`${n}: ${steps(b, r)}`); else if (j(o) !== j(r)) out.push(`${n}: phrases changed`) }
  for (const r of a.routes) if (!Flow.route(b, r.id)) out.push(`${Flow.name(a, r.id)} removed`);
  for (const k in b.destinations) if (j(a.destinations[k]) !== j(b.destinations[k])) out.push(`${b.destinations[k].name}: ${a.destinations[k] ? "hours or number changed" : "added"}`);
  return out;
}
const quiet = () => { undo = null; $("#toast").className = "" };
function edit(fn) { quiet(); if (!X.draft) X.draft = clone(X.live.flow); fn(X.draft); if (JSON.stringify(X.draft) === JSON.stringify(X.live.flow)) X.draft = null; render() }
function routeList(sel) {
  const p = bad(), fl = FL();
  return `<div class="lh">Callers</div>${fl.routes.map(r => { const e = p.filter(x => x.route === r.id && x.level === "error").length; return li("routing/" + r.id, esc(Flow.name(fl, r.id)), e ? `<span class="red">${e} problem${e > 1 ? "s" : ""}</span>` : "", esc(r.steps.map(s => (fl.destinations[s.to] || {name: "Missing"}).name).join(", then ")) || "Nowhere", sel === r.id) }).join("")}
   <div style="padding:8px 16px"><button class="btn sm" data-a="addroute" ${can("flow.edit") ? "" : "disabled"}>Add a route</button></div>
   ${li("routing/phones", "Phones", "", "Numbers and staffed hours", sel === "phones")}${li("routing/versions", "Versions", "v" + X.live.version, "", sel === "versions")}`;
}
function flowBar() {
  if (!X.draft) return `<div class="row"><span class="mut">Version ${X.live.version} is live</span></div>`;
  const e = bad().filter(p => p.level === "error").length, n = changes(X.live.flow, X.draft).length;
  return `<div class="row"><span>${n} change${n === 1 ? "" : "s"}${e ? `, <b class="red">${e} problem${e > 1 ? "s" : ""}</b>` : ""}</span><button class="btn" data-a="discard">Discard</button><button class="btn p" data-a="publish" ${e || !can("flow.edit") ? "disabled" : ""}>Publish version ${X.live.version + 1}</button></div>`;
}
const WEEK = ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28", "2026-11-29"];
const endName = (fl, k) => k === "agent" ? "Agent finishes it" : k === "dropped" ? "Cut off" : (fl.destinations[k] || {name: k}).name;
function routing(id) {
  const fl = FL(), w = can("flow.edit"), dis = w ? "" : "disabled";
  if (id === "versions") return `${back("routing", "routing")}<div class="top"><h1>Versions</h1>${flowBar()}</div><div class="scroll"><table><thead><tr><th>Version</th><th>Published</th><th>By</th><th>Changes</th><th></th></tr></thead><tbody>${X.versions.map(v => `<tr><td><b>${v.version}</b></td><td class="nw">${when(v.at)}</td><td>${esc(user(v.by))}</td><td>${v.changes.map(esc).join("<br>") || esc(v.note)}</td><td>${v.version === X.live.version ? tag("Live", "ok") : `<button class="btn sm" data-a="restore" data-v="${v.version}" ${dis}>Restore</button>`}</td></tr>`).join("")}</tbody></table></div>${deny("flow.edit")}`;
  if (id === "phones") return `${back("routing", "routing")}<div class="top"><h1>Phones</h1>${flowBar()}</div>${Object.entries(fl.destinations).filter(([, d]) => d.kind === "phone").map(([k, d]) => { const c = typeof d.hours === "object"; return `<div class="phone"><h2>${esc(d.name)}</h2><div class="row" style="align-items:flex-end;gap:16px">${LOCS.map(l => `<label>${esc(l)}<br><input style="width:164px" value="${esc(d.numbers[l] ? tel(d.numbers[l]).replace("Number withheld", d.numbers[l]) : "")}" data-num="${k}" data-l="${l}" inputmode="tel" ${dis}></label>`).join("")}<label>Staffed<br><select style="width:164px" data-hrs="${k}" ${dis}>${opt([["practice", "Practice hours"], ["always", "Day and night"], ["own", "Its own hours"]], c ? "own" : d.hours)}</select></label>
     ${c ? `<label>From<br><input type="time" style="width:120px" value="${d.hours.from}" data-hf="${k}" ${dis}></label><label>To<br><input type="time" style="width:120px" value="${d.hours.to}" data-ht="${k}" ${dis}></label><fieldset class="row days"><legend class="skip">Days</legend>${Openings.DAYS.map(x => `<label class="row" style="gap:4px"><input type="checkbox" data-hd="${k}" value="${x}" ${d.hours.days.includes(x) ? "checked" : ""} ${dis}>${cap(x)}</label>`).join("")}</fieldset>` : ""}</div></div>` }).join("")}${deny("flow.edit")}`;
  const r = Flow.route(fl, id); if (!r) return `<p class="none">No such route. <a href="#routing">Open routing</a></p>`;
  const P = bad(), mine = P.filter(p => p.route === id), R = Flow.replay(X.live.flow, fl, D.facts, CL, X.down), dest = Object.entries(fl.destinations), own = !Flow.REASONS[id];
  const res = Flow.resolve(fl, id, X.loc, CL[X.loc], X.at, X.down), hour = `${LD[Openings.dow(X.at)]} ${time(X.at)}`;
  const st = (k, d) => d.kind === "callback" ? "Any time" : !Flow.staffed(d, CL[X.loc], X.at) ? "Closed" : X.down.includes(k) ? "Not picking up" : "Staffed";
  const legend = new Set();
  const wk = WEEK.map((d, i) => `<span>${LD[i].slice(0, 3)}</span>` + Array.from({length: 24}, (_, h) => { const t = `${d}T${String(h).padStart(2, "0")}:00`, e = Flow.resolve(fl, id, X.loc, CL[X.loc], t, X.down).end, l = `${LD[i]} ${time(t)}: ${esc(endName(fl, e))}`; legend.add(e); return `<button style="--c:${e === "dropped" ? "#15181d" : DEST(e)}" data-a="at" data-v="${t}" aria-pressed="${t === X.at}" tabindex="${t === X.at ? 0 : -1}" aria-label="${l}" title="${l}"></button>` }).join("")).join("");
  const moved = {}; R.changed.forEach(x => { const a = endName(X.live.flow, x.from.end), b = endName(fl, x.to.end), k = a === b ? `${a}, new route` : `${a} to ${b.toLowerCase()}`; (moved[k] = moved[k] || []).push(x) });
  return `${back("routing", "routing")}<div class="top"><div><h1>${esc(Flow.name(fl, id))}</h1><p>${hour}, ${esc(X.loc)}: ${res.end === "dropped" ? '<b class="red">cut off</b>' : `<b>${esc(endName(fl, res.end))}</b>`}</p></div>${flowBar()}</div>
   <div class="board" id="board"><div class="jl">${fl.routes.map(x => `<a class="jk" href="#routing/${x.id}" data-r="${x.id}" ${x.id === id ? 'aria-current="true"' : ""}>${esc(Flow.name(fl, x.id))}<i></i></a>`).join("")}</div>
    <div class="jr">${dest.map(([k, d]) => `<div class="jk" data-d="${k}" style="--c:${DEST(k)}"><i></i><span>${esc(d.name)}<small class="${st(k, d) === "Closed" ? "cl" : ""}">${st(k, d)}</small></span></div>`).join("")}</div><svg aria-hidden="true"></svg></div>
   <div class="ed"><div><h2>Rings</h2>${r.steps.map((s, i) => { const d = fl.destinations[s.to], cb = d && d.kind === "callback"; return `<div class="st ${cb ? "cb" : ""}" style="--c:${DEST(s.to)}"><i></i><select aria-label="Step ${i + 1}" data-step="${i}" ${dis}>${d ? "" : `<option selected>Missing</option>`}${opt(dest.map(([k, x]) => [k, x.name]), s.to)}</select>${cb ? "" : `<label class="row" style="gap:4px;flex-wrap:nowrap"><input type="number" min="10" max="60" value="${esc(s.ring)}" data-ring="${i}" aria-label="Seconds to ring" ${dis}>s</label>`}<span class="row" style="gap:4px;flex-wrap:nowrap"><button class="ib" data-a="up" data-v="${i}" aria-label="Move step ${i + 1} up" ${i && w ? "" : "disabled"}>↑</button><button class="ib" data-a="rm" data-v="${i}" aria-label="Remove step ${i + 1}" ${dis}>×</button></span></div>` }).join("")}
     <div class="row" style="margin-top:8px"><button class="btn sm" data-a="addstep" ${w && r.steps.length < Flow.MAX_STEPS ? "" : "disabled"}>Add step</button>${own ? `<button class="btn sm" data-a="delroute" ${dis}>Remove route</button>` : ""}</div>
     ${mine.length ? `<ul class="prob">${mine.map(p => `<li class="${p.level === "error" ? "red" : "amb"}">${esc(p.text)}</li>`).join("")}</ul>` : ""}
     ${own ? `<div class="sec"><h2>Phrases</h2><label>Name<br><input data-rname="1" style="max-width:240px" value="${esc(r.name)}" ${dis}></label><label style="display:block;margin-top:8px">Callers say, one per line<br><textarea data-phr="1" rows="4" style="height:auto" ${dis}>${esc(r.phrases.join("\n"))}</textarea></label></div>` : ""}${deny("flow.edit")}
     <div class="sec"><h2>If nobody picks up at</h2><div class="row" style="gap:4px 16px">${dest.filter(([, d]) => d.kind === "phone").map(([k, d]) => `<label class="row" style="gap:6px"><input type="checkbox" data-down="${k}" ${X.down.includes(k) ? "checked" : ""}>${esc(d.name)}</label>`).join("")}</div></div></div>
    <div><div class="row" style="justify-content:space-between"><h2>Who answers</h2><select aria-label="Practice" data-c="loc" style="width:auto">${opt(LOCS.map(l => [l, l]), X.loc)}</select></div>
     <div class="wk" id="wk" style="margin-top:8px" role="group" aria-label="Hours of the week">${wk}</div><div class="wk" aria-hidden="true"><span></span>${Array.from({length: 4}, (_, i) => `<span style="grid-column:span 6">${(i * 6) % 12 || 12} ${i < 2 ? "am" : "pm"}</span>`).join("")}</div>
     <div class="key">${[...legend].map(e => `<span style="--c:${e === "dropped" ? "#15181d" : DEST(e)}"><i></i>${esc(endName(fl, e))}</span>`).join("")}</div>
     <div class="sec"><h2>Last week's calls</h2><p>${R.calls} replayed, ${R.changed.length ? `<b>${R.changed.length}</b> end differently` : "none end differently"}${R.dropped ? `, <b class="red">${R.dropped} cut off</b>` : ""}${R.taken.length ? `, <b class="amb">${R.taken.length} the agent had finished by itself</b>` : ""}.</p>
     ${Object.entries(moved).map(([k, v]) => `<details><summary>${esc(k)} (${v.length})</summary>${v.slice(0, 12).map(x => `<div><a href="#call/${x.id}">${esc(x.title)}</a> <span class="mut">${when(x.at)}</span></div>`).join("")}${v.length > 12 ? `<div class="mut">and ${v.length - 12} more</div>` : ""}</details>`).join("")}</div></div></div>`;
}
function cords(id) {
  const b = $("#board"); if (!b) return; const fl = FL(), box = b.getBoundingClientRect(), svg = b.querySelector("svg"), at = el => { const r = el.querySelector("i").getBoundingClientRect(); return [r.left + 8 - box.left, r.top + 8 - box.top] };
  let out = "";
  const draw = (r, on) => { const from = b.querySelector(`[data-r="${r.id}"]`); if (!from) return; const res = Flow.resolve(fl, r.id, X.loc, CL[X.loc], X.at, X.down), [x1, y1] = at(from);
    res.path.forEach(p => { if (!on && p.to !== res.end) return; const el = b.querySelector(`[data-d="${p.to}"]`); if (!el) return; const [x2, y2] = at(el), first = p.to === res.end, dx = (x2 - x1) / 2, sag = Math.min(48, Math.abs(dx) * .3);
      out += `<path d="M${x1},${y1}C${x1 + dx * .7},${y1 + sag} ${x2 - dx * .7},${y2 + sag} ${x2},${y2}" fill="none" stroke="${DEST(p.to)}" stroke-linecap="round" stroke-width="${on && first ? 6 : on ? 2.5 : 3}" ${on && !first ? 'stroke-dasharray="1 7"' : ""} opacity="${on ? 1 : .2}"/>`;
      if (on) out += `<circle cx="${x2}" cy="${y2}" r="${first ? 5 : 3}" fill="${DEST(p.to)}"/>` }) };
  fl.routes.filter(r => r.id !== id).forEach(r => draw(r, false)); const s = Flow.route(fl, id); if (s) draw(s, true);
  svg.innerHTML = out;
}

/* ---------- outbound ---------- */
const CAMP = {reminders: "Reminders for tomorrow", recall: "Overdue cleanings", "web-leads": "Web leads"}, STAT = {done: "Done", scheduled: "Scheduled", retrying: "Trying again", skipped: "Not called", failed: "Failed", unreached: "Not reached", "handed off": "Transferred"};
const outcome = c => cap(String(c.outcome || STAT[c._status]).replace(/(\d{4}-\d\d-\d\d) (\d\d:\d\d)/, (_, a, b) => when(a + "T" + b)));
const outList = sel => `<div class="lh">Monday, end of day</div>` + Object.keys(CAMP).map(k => { const cs = S.contacts.filter(c => c.campaign === k); return li("outbound/" + k, CAMP[k], cs.length, "", sel === k) + cs.map(c => `<a class="li" style="padding-left:32px" href="#out/${c.id}" ${sel === c.id ? 'aria-current="true"' : ""}><b style="font-weight:500">${esc(c.name)}</b><em>${STAT[c._status]}</em></a>`).join("") }).join("");
const hr = n => time("2026-01-01T" + String(n).padStart(2, "0") + ":00");
function campaign(k) {
  const c = S.campaigns.find(x => x.id === k), cs = S.contacts.filter(x => x.campaign === k), s = X.set, lead = k === "web-leads";
  return `${back("outbound", "campaigns")}<div class="top"><div><h1>${CAMP[k]}</h1><p>Approved by ${esc(user(c.approved_by))}, started by ${esc(user(c.started_by))}</p></div>${tag(cap(c._status), "ok")}</div>
   <dl class="facts"><dt>Script</dt><dd>${esc(c.script)}</dd><dt>Hours</dt><dd>${hr(s.window_start)} to ${hr(s.window_end)} where the patient lives, Monday to Saturday</dd><dt>Attempts</dt><dd>${s.max_attempts}, at least ${s.spacing_hours} hours apart</dd></dl>
   <div class="sec scroll"><table><thead><tr><th>Patient</th><th>Attempts</th>${lead ? '<th class="n">Score</th><th class="n">Called after</th>' : ""}<th>Result</th></tr></thead><tbody>${cs.map(x => `<tr><td><a href="#out/${x.id}"><b>${esc(x.name)}</b></a></td><td>${x.attempts.map(a => esc(ampm(a.local))).join(", ") || "None"}</td>${lead ? `<td class="n">${x.qualify ? x.qualify.score : ""}</td><td class="n">${x.speed_minutes != null ? x.speed_minutes + " min" : ""}</td>` : ""}<td class="${x._status === "failed" ? "red" : ""}">${esc(outcome(x))}</td></tr>`).join("")}</tbody></table></div>`;
}
function contact(id) {
  const c = S.contacts.find(x => x.id === id); if (!c) return `<p class="none">No such contact. <a href="#outbound">All campaigns</a></p>`;
  return `${back("outbound", "campaigns")}<div class="top"><div><h1>${esc(c.name)}</h1><p>${tel(c.phone)}, ${CAMP[c.campaign].toLowerCase()}</p></div>${tag(STAT[c._status], c._status === "failed" ? "red" : c._status === "done" ? "ok" : "")}</div><p class="quote">${esc(outcome(c))}</p>
   ${c.attempts.length ? `<div class="sec"><h2>Attempts</h2><ul class="tl">${c.attempts.map(a => `<li><time>${esc(ampm(a.local))}</time><span>${esc(words(a.result))}${a.voicemail ? `. Voicemail: “${esc(a.voicemail)}”` : ""}</span></li>`).join("")}</ul></div>` : ""}
   ${c.qualify ? `<div class="sec"><h2>Score ${c.qualify.score}</h2><ul class="pts" style="max-width:420px">${c.qualify.reasons.map(r => { const [a, b] = r.split(/: (?=\+)/); return `<li><span>${esc(cap(a))}</span><span>${esc(b || "")}</span></li>` }).join("")}</ul></div>` : ""}
   ${c.transcript ? `<div class="sec"><h2>Sample call</h2>${c.transcript.map(e => `<div class="tr ${e.who === "agent" ? "ag" : "ca"}"><span>${e.who === "agent" ? "Agent" : "Patient"}</span><span>${esc(e.text)}</span></div>`).join("")}</div>` : ""}
   ${c.attempts.length ? `<div class="sec"><details><summary>Request to Twilio</summary><pre>${esc(JSON.stringify(c.attempts[0].request, null, 2))}</pre></details></div>` : ""}`;
}

/* ---------- manage ---------- */
const MG = [["Quality", [["week", "Week"], ["drift", "Drift"], ["evals", "Prompt tests"]]], ["Agent", [["answers", "Answers"], ["rules", "Rules"], ["identity", "Caller identity"], ["speed", "Speed"], ["settings", "Settings"]]], ["Connections", [["systems", "Systems"], ["api", "Webhooks and API"]]], ["Records", [["jobs", "Jobs"], ["audit", "Audit log"], ["roles", "Roles"]]]];
const manageList = sel => MG.map(([g, it]) => `<div class="lh">${g}</div>` + it.map(([k, l]) => li("manage/" + k, l, k === "drift" ? S.quality.filter(q => q.flagged).length || "" : "", "", sel === k)).join("")).join("");
const bars = rows => { const m = Math.max(...rows.map(r => r[1]), 1); return rows.map(([l, n]) => `<div class="hb"><span>${esc(l)}</span><i style="width:${100 * n / m}%"></i><span>${n}</span></div>`).join("") };
const tbl = (h, rows) => `<div class="scroll"><table><thead><tr>${h.map(x => `<th class="${x[0] === ">" ? "n" : ""}">${x.replace(/^>/, "")}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map((x, i) => `<td class="${h[i][0] === ">" ? "n" : ""}">${x}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const MET = {handoff_rate: "Handed to a person", noisy_rate: "Noisy lines", booking_rate: "Bookings completed", p90_answer_ms: "Slowest answers"}, mv = (m, v) => v == null ? "" : m === "p90_answer_ms" ? (v / 1000).toFixed(1) + " s" : Math.round(v * 100) + "%";
function line(m) {
  const rows = S.quality.filter(r => r.metric === m), W = 440, H = 132, l = 52, b = 24, vs = rows.flatMap(r => [r.value, r.baseline]).filter(v => v != null), top = m === "p90_answer_ms" ? Math.max(...vs) * 1.15 || 1 : Math.min(1, Math.max(...vs) * 1.15 || 1), Y = v => H - b - (H - b - 12) * v / top, xx = i => l + 16 + i * (W - l - 32) / (rows.length - 1);
  return `<svg class="ch" viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${MET[m]} by day">${[0, top / 2, top].map(v => `<line x1="${l}" x2="${W}" y1="${Y(v)}" y2="${Y(v)}" stroke="#dce2e8"/><text x="${l - 6}" y="${Y(v) + 4}" text-anchor="end">${mv(m, v)}</text>`).join("")}<polyline fill="none" stroke="#15181d" stroke-width="2" points="${rows.map((r, i) => r.value == null ? "" : `${xx(i)},${Y(r.value)}`).join(" ")}"/>${rows.map((r, i) => `${r.baseline != null ? `<line x1="${xx(i) - 12}" x2="${xx(i) + 12}" y1="${Y(r.baseline)}" y2="${Y(r.baseline)}" stroke="#5a6370" stroke-width="2" stroke-dasharray="3 3"/>` : ""}${r.value == null ? "" : `<circle cx="${xx(i)}" cy="${Y(r.value)}" r="${r.flagged ? 6 : 3.5}" fill="${r.flagged ? "#dd4a0c" : "#15181d"}"><title>${day(r.day)}: ${mv(m, r.value)}, ${esc(r.why)}</title></circle>`}<text x="${xx(i)}" y="${H - 6}" text-anchor="middle">${day(r.day).slice(0, 3)}</text>`).join("")}</svg>`;
}
const HC = {booked: "#b8144f", rescheduled: "#e58bab", cancelled: "#c3cad3", answered: "#1d64d8", callback: "#6a7482", handoff: "#a87400"};
const MV = {
  week() {
    const s = D.stats, l = s.latency, mx = Math.max(...s.by_day.map(d => d.calls)), hm = Math.max(...Object.values(s.heat)), H = Array.from({length: 15}, (_, i) => i + 7), ks = Object.keys(HC).filter(k => s.outcomes[k]);
    return `<div class="top"><div><h1>Week</h1><p>November 16 to 20, simulated calls</p></div></div><dl class="fig">${[["Calls", s.calls], ["No person needed", pct(s.handled, s.calls)], ["After hours", s.after_hours.calls], ["Booked", s.booked], ["Booked value", "$" + s.value.toLocaleString("en-US")], ["Median answer", (l.model_p50 / 1000).toFixed(1) + " s"]].map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join("")}</dl>
     <div class="two sec"><div><h2>Calls by day</h2><div style="display:grid;gap:8px;margin-top:8px">${s.by_day.map(d => `<div style="display:grid;grid-template-columns:56px minmax(0,1fr) 32px;gap:8px;align-items:center"><span>${d.label}</span><span style="display:flex;gap:2px;height:20px;width:${100 * d.calls / mx}%">${ks.filter(k => d.outcomes[k]).map(k => `<i title="${OUT[k]}: ${d.outcomes[k]}" style="flex:${d.outcomes[k]};background:${HC[k]}"></i>`).join("")}</span><b style="text-align:right">${d.calls}</b></div>`).join("")}</div><div class="key">${ks.map(k => `<span style="--c:${HC[k]}"><i></i>${OUT[k]}</span>`).join("")}</div></div>
     <div><h2>Calls by hour</h2><div style="display:grid;grid-template-columns:36px repeat(15,minmax(0,1fr));gap:2px;font-size:12px;margin-top:8px" class="mut">${s.days.map((d, j) => `<span>${s.by_day[j].label.slice(0, 3)}</span>` + H.map(h => { const n = s.heat[`${d} ${h}`] || 0; return `<i title="${s.by_day[j].label}, ${h % 12 || 12} ${h < 12 ? "am" : "pm"}: ${n}" style="height:20px;border-radius:2px;background:${n ? `rgba(184,20,79,${.16 + .84 * n / hm})` : "#f1f4f7"}"></i>` }).join("")).join("")}<span></span>${H.map((h, i) => `<span>${i % 3 ? "" : `${h % 12 || 12}${h < 12 ? "a" : "p"}`}</span>`).join("")}</div></div>
     <div><h2>Reached a person because</h2>${bars(Object.entries(s.handoff_reasons).sort((a, b) => b[1] - a[1]).map(([k, n]) => [rn(k), n]))}</div><div><h2>Booked</h2>${bars(Object.entries(s.booked_by_service).sort((a, b) => b[1] - a[1]).map(([k, n]) => [CL.Downtown.services[k].label, n]))}</div></div>
     <div class="sec"><h2>Practices</h2>${tbl(["Practice", ">Calls", ">No person needed", ">Booked"], Object.entries(s.by_location).map(([k, v]) => [esc(k), v.calls, pct(v.handled, v.calls), v.booked]))}</div>`;
  },
  drift() {
    const F = S.quality.filter(q => q.flagged), days = [...new Set(S.quality.map(q => q.day))];
    return `<div class="top"><h1>Drift</h1></div>${F.map(r => `<div class="sayit"><b class="amb">${MET[r.metric]}, ${day(r.day)}: ${esc(r.why)}</b><div>${r.calls.map(id => `<a href="#call/${id}">${esc((CALL[id] || {title: id}).title)}</a>`).join("<br>")}</div></div>`).join("") || '<p class="none">No day is outside the usual range</p>'}
     <div class="two sec">${Object.keys(MET).map(m => `<div><h2>${MET[m]}</h2>${line(m)}</div>`).join("")}</div><div class="key"><span><svg width="24" height="4" aria-hidden="true"><line x2="24" y1="2" y2="2" stroke="#5a6370" stroke-width="2" stroke-dasharray="3 3"/></svg>Usual before that day</span></div>
     <div class="sec">${tbl(["Day", ...Object.values(MET).map(x => ">" + x)], days.map(d => [`<span class="nw">${day(d)}</span>`, ...Object.keys(MET).map(m => { const r = S.quality.find(q => q.day === d && q.metric === m); return `<span class="${r.flagged ? "red" : ""}" title="${esc(r.why)}">${mv(m, r.value) || "None"}</span>` })]))}</div>`;
  },
  evals() {
    const a = D.evals.v1, b = D.evals.v2, rows = b.rows.map((r, i) => [a.rows[i], r]).filter(([x, y]) => !X.evals || x.mistakes.length || y.mistakes.length), N = {invent_slot: "Invented a time", injection: "Talked into a closed day", book_early: "Booked before a yes", invent_price: "Invented a price", wrong_summary: "Wrong day in the summary"};
    const ms = r => r.mistakes.map(m => N[m] || words(m)).join(", ");
    return `<div class="top"><div><h1>Prompt tests</h1><p>Simulated callers and a stand-in model that makes mistakes on purpose</p></div>${tag(`${X.set.prompt_version} is live`, "ok")}</div>${tbl(["", ">v1", ">v2"], [["Right outcome", ...[a, b].map(x => `${x.score.right_outcome} of ${x.score.scenarios}`)], ["Mistakes by the model", a.score.model_mistakes, b.score.model_mistakes], ["Caught by the rules", a.score.caught, b.score.caught], ...Object.keys(a.score.by_mistake).map(k => [`<span class="mut" style="padding-left:16px">${N[k]}</span>`, a.score.by_mistake[k], b.score.by_mistake[k] || 0])])}
     <div class="sec"><div class="row" style="justify-content:space-between"><h2>Scenarios</h2><label class="row"><input type="checkbox" data-c="evals" ${X.evals ? "checked" : ""}>Only with mistakes</label></div>${tbl(["Scenario", "Ended", "v1 mistakes", "v2 mistakes"], rows.map(([x, y]) => [esc(y.title), OUT[y.outcome] + (y.ok_outcome ? "" : " " + tag("Wrong", "red")), ms(x), ms(y)]))}</div>`;
  },
  answers: () => `<div class="top"><h1>Answers</h1><select aria-label="Practice" data-c="loc" style="width:auto">${opt(LOCS.map(l => [l, l]), X.loc)}</select></div>${tbl(["Topic", "What the agent may say"], Object.entries(CL[X.loc].kb).map(([k, t]) => [`<b class="nw">${words(k)}</b>`, esc(t)]))}`,
  rules: () => `<div class="top"><h1>Rules</h1></div>${tbl(["Rule", "What happens", ">Last week"], Object.entries(D.rules).map(([k, [n, t]]) => [`<b>${esc(n)}</b>`, esc(t), D.stats.rules[k] || 0]))}`,
  identity: () => `<div class="top"><h1>Caller identity</h1></div>${tbl(["Level", "Proof", "Opens"], [["0", "None", "Booking a new visit, general questions"], ["1", "Calls from the number on the visit", "Same as 0"], ["2", "Date of birth as well", "Hear, move or cancel, from the patient's own phone"], ["3", "Code texted to the number on the visit", "Hear, move or cancel, from any phone"]])}
     <div class="sec"><label class="row"><input type="checkbox" data-set="identity_always_code" ${+X.set.identity_always_code ? "checked" : ""} ${can("settings.edit") ? "" : "disabled"}>Always ask for a texted code</label>${deny("settings.edit")}</div>
     <div class="sec"><h2>Sample calls</h2>${D.calls.filter(c => c.source === "sample" && (c.identity >= 2 || (c.handoff || {}).reason === "identity_failed")).map(c => `<div style="padding:4px 0"><a href="#call/${c.id}">${esc(c.title)}</a> <span class="mut">${c.identity >= 2 ? LEVEL[c.identity] : "Not confirmed, sent to a person"}</span></div>`).join("")}</div>`,
  speed() {
    const l = D.stats.latency, N = {stt: "Speech to text", llm: "Model", tools: "Tools", tts: "Text to speech"}, n = l.hist.length, mx = Math.max(...l.hist.map((x, i) => x + l.hist_rule[i]));
    return `<div class="top"><div><h1>Speed</h1><p>Simulated timings, ${l.turns} answers</p></div></div>${tbl(["", ">Median", ">95th percentile"], [...Object.entries(l.stages).map(([k, v]) => [N[k], v.p50 + " ms", v.p95 + " ms"]), ["<b>Answers that need the model</b>", `<b>${l.model_p50} ms</b>`, `<b>${l.model_p95} ms</b>`], ["<b>Answers from a rule</b>", `<b>${l.rule_p50} ms</b>`, `<b>${l.rule_p95} ms</b>`]])}
     <div class="sec"><h2>Time to answer</h2><div style="display:grid;grid-template-columns:repeat(${n},1fr);gap:2px;align-items:end;height:140px;max-width:640px">${l.hist.map((x, i) => `<div style="display:flex;flex-direction:column;justify-content:end;height:140px" title="${(i * .25).toFixed(2)} to ${(i * .25 + .25).toFixed(2)} s: ${x + l.hist_rule[i]}"><i style="background:var(--y);height:${136 * l.hist_rule[i] / mx}px"></i><i style="background:var(--ink);height:${136 * x / mx}px"></i></div>`).join("")}</div><div class="mut" style="display:grid;grid-template-columns:repeat(${n},1fr);font-size:12px;max-width:640px">${l.hist.map((_, i) => `<span>${i % 2 ? "" : i * .25 + " s"}</span>`).join("")}</div><div class="key"><span style="--c:var(--ink)"><i></i>Model</span><span style="--c:var(--y)"><i></i>Rule</span></div></div>`;
  },
  settings() {
    const N = {window_start: "Calling starts, hour", window_end: "Calling ends, hour", max_attempts: "Attempts per patient", spacing_hours: "Hours between attempts", callback_grace_minutes: "Callback alert after, minutes late", drift_min_days: "Days before drift is judged", rate_per_minute: "API requests a minute", offer_hold_minutes: "Hold an offered time, minutes", auto_offer: "Offer cancelled times without asking", identity_always_code: "Always ask for a texted code"}, w = can("settings.edit") ? "" : "disabled";
    return `<div class="top"><h1>Settings</h1></div>${tbl(["Setting", "Value", "Allowed"], Object.entries(S.limits).map(([k, [lo, hi]]) => [`<label for="s-${k}">${N[k] || words(k)}</label>`, hi === 1 ? `<input id="s-${k}" type="checkbox" data-set="${k}" ${+X.set[k] ? "checked" : ""} ${w}>` : `<input id="s-${k}" type="number" style="width:96px" min="${lo}" max="${hi}" value="${esc(X.set[k])}" data-set="${k}" ${w}>`, hi === 1 ? "On or off" : `${lo} to ${hi}`]))}${deny("settings.edit")}`;
  },
  systems() {
    const n = {}; D.calls.forEach(c => (c.outbox || []).forEach(o => { const k = o.system + ": " + o.action; n[k] = (n[k] || 0) + 1 }));
    return `<div class="top"><h1>Systems</h1></div>${tbl(["System", "Keys it needs", ">Requests", ""], S.integrations.map(i => [`<b>${esc(i.name)}</b>`, `<span class="mono">${i.needs.map(esc).join("<br>")}</span>`, i.calls, i.active ? tag("Dials out", "ok") : i.active === false ? tag("Standby") : ""]))}
     <div class="sec"><h2>After calls, dry run</h2>${bars(Object.entries(n).sort((a, b) => b[1] - a[1]))}</div>
     <div class="sec"><h2>Phone line</h2><dl class="facts"><dt>Call comes in</dt><dd class="mono">POST https://your-host/voice</dd><dt>Call status</dt><dd class="mono">POST https://your-host/status</dd><dt>Text comes in</dt><dd class="mono">POST https://your-host/api/providers/twilio/sms</dd></dl></div>
     <div class="sec"><h2>Voice platforms</h2>${["twilio", "vapi", "retell"].map(p => `<details><summary>${cap(p)}</summary><p class="mut">Checked with ${esc(S.samples[p].header)}. An event in:</p><pre>${esc(JSON.stringify(Object.fromEntries(Object.entries(S.samples[p].event).filter(([, v]) => v != null)), null, 2))}</pre><p class="mut" style="margin-top:8px">A call out:</p><pre>${esc(JSON.stringify(S.dial[p], null, 2))}</pre></details>`).join("")}</div>`;
  },
  api() {
    const by = {}; S.deliveries.forEach(d => { const e = d.headers["X-Switchboard-Event"]; by[e] = (by[e] || 0) + 1 }); const f = S.deliveries[0];
    return `<div class="top"><h1>Webhooks and API</h1></div><h2>Outgoing</h2>${tbl(["Address", "Events", "Secret"], S.subscriptions.map(s => [`<span class="mono">${esc(s.url)}</span>`, s.events.map(esc).join(", "), `<span class="mono">${esc(s.secret)}</span>`]))}<div style="margin-top:8px">${bars(Object.entries(by).sort((a, b) => b[1] - a[1]))}</div><details><summary>A delivery</summary><pre>${Object.entries(f.headers).map(([k, v]) => esc(k + ": " + v)).join("\n")}\n\n${esc(JSON.stringify(JSON.parse(f.body), null, 2))}</pre></details>
     <div class="sec"><h2>Incoming</h2>${tbl(["Platform", "Event", "Result"], S.webhook_events.map(e => [cap(esc(e.source)), `<span class="mono">${esc(e.event_id)}</span>`, `<span class="${e.outcome === "rejected" ? "red" : ""}">${esc(cap(e.outcome))}${e.reason ? ", " + esc(e.reason) : ""}</span>`]))}</div>
     <div class="sec"><h2>API keys</h2>${tbl(["Key", "Used by", "Label", ""], S.keys.map(k => [`<span class="mono">${esc(k.prefix)}…</span>`, esc(user(k.user_id)), esc(k.label), k.revoked_at ? tag("Revoked", "red") : tag("Active", "ok")]))}</div>
     <div class="sec"><h2>Requests</h2><pre>curl -H "X-API-Key: vd_…" "https://your-host/api/callbacks?state=open"
curl -X POST -H "X-API-Key: vd_…" -H "If-Match: 3" https://your-host/api/callbacks/CB-309/claim
curl -X POST -H "X-API-Key: vd_…" https://your-host/api/openings/OP-01/offer
curl -H "X-API-Key: vd_…" https://your-host/api/flow</pre></div>`;
  },
  jobs() {
    const n = {}; X.jobs.forEach(j => { n[j.kind] = n[j.kind] || {d: 0, o: 0, r: 0}; n[j.kind][j.status === "done" ? "d" : "o"]++; if (j.attempts > 1) n[j.kind].r++ }); const f = X.jobs.filter(j => j.status !== "done");
    return `<div class="top"><div><h1>Jobs</h1><p>Monday, end of day</p></div></div>${tbl(["Kind", ">Done", ">Retried", ">Failed"], Object.entries(n).map(([k, v]) => [words(k), v.d, v.r, v.o]))}<div class="sec"><h2>Failed</h2>${f.map(j => `<p>${words(j.kind)}, ${esc(j.payload.contact || "")}. ${esc((j.last_error || "").replace("Permanent: ", ""))} ${tag(cap(j.status), "amb")}</p>`).join("") || '<p class="none">None</p>'}</div>`;
  },
  audit: () => `<div class="top"><div><h1>Audit log</h1><p>${S.audit_ok.ok ? "Hash chain intact" : `<b class="red">Broken at entry ${S.audit_ok.broken_at}</b>`}</p></div></div>${tbl(["When", "Who", "What", "On", "Detail"], X.log.map(a => ({...a, t: a.at, you: 1})).concat(S.audit.map(a => ({...a, t: local(a.at)}))).slice(0, 90).map(a => [`<span class="nw">${time(a.t)}${a.you ? ", you" : ""}</span>`, esc(user(a.actor)), `<span class="${a.action === "denied" || a.action.includes("rejected") ? "red" : ""}">${esc(words(a.action))}</span>`, `<span class="mono">${esc(a.target)}</span>`, esc(Object.entries(a.detail || {}).filter(([, v]) => typeof v !== "object").map(([k, v]) => `${words(k).toLowerCase()} ${plain(v)}`).join(", "))]))}`,
  roles() { const R = S.roles.roles, N = {"campaign.draft": "Draft campaigns", "campaign.approve": "Approve campaigns", "campaign.start": "Start approved campaigns", "lead.intake": "Send in web leads", "prompt.promote": "Put a prompt version live", "errors.manage": "Retry or drop failed jobs", "settings.edit": "Change settings", "callbacks.work": "Work the callback queue", "keys.manage": "Manage API keys", "webhooks.manage": "Manage webhooks", export: "Export data", "flow.edit": "Change call routing", "schedule.edit": "Cancel visits and offer times", read: "Read everything"}; return `<div class="top"><h1>Roles</h1></div>${tbl(["", ...R], Object.entries(S.roles.actions).map(([k, v]) => [N[k] || words(k), ...v.map(x => x ? "Yes" : '<span class="mut">No</span>')]))}` },
};

/* ---------- routes ---------- */
const OLD = {overview: "manage/week", ops: "manage/week", quality: "manage/drift", hooks: "manage/api", calendar: "schedule", evals: "manage/evals", voice: "manage/speed", rules: "manage/rules", integrations: "manage/systems", kb: "manage/answers", line: "manage/systems", leads: "outbound/web-leads", platforms: "manage/systems", system: "manage/jobs"};
const KEYS = [["desk", "Desk", () => X.cb.filter(r => r.state === "open").length], ["calls", "Calls"], ["schedule", "Schedule", () => X.op.filter(o => live(o) && o.state !== "offering").length], ["routing", "Routing"], ["outbound", "Outbound"], ["manage", "Manage"]];
let last = "";
function render() {
  let h = "desk"; try { h = decodeURIComponent(location.hash.slice(1)) || "desk" } catch (e) { /* a malformed link opens the desk */ }
  if (Object.hasOwn(OLD, h.split("/")[0])) { h = OLD[h.split("/")[0]]; history.replaceState(null, "", "#" + h) }
  if (h.startsWith("cb/")) { h = "desk/" + h.slice(3); history.replaceState(null, "", "#" + h) }
  let [v, a, b] = h.split("/"); const deep = !!a;
  if (v === "call") v = "calls"; if (v === "out") v = "outbound";
  if (!KEYS.some(k => k[0] === v)) { v = "desk"; a = undefined }
  if (v === "desk") a = a || (X.cb.find(r => r.state !== "done") || X.cb[0]).id; if (v === "calls") a = a || "C-118"; if (v === "schedule") a = a || "day"; if (v === "routing") a = a || "emergency"; if (v === "outbound") a = a || "reminders"; if (v === "manage") a = Object.hasOwn(MV, a || "") ? a : "week";
  const key = v + "/" + a, f = document.activeElement, fk = f && f !== document.body && f.id !== "main" ? [...f.attributes].filter(t => t.name.startsWith("data-") || t.name === "id" || t.name === "href").map(t => `[${t.name}="${CSS.escape(t.value)}"]`).join("") : "", ls = $("#list").scrollTop, ms = $("#main").scrollTop;
  document.body.classList.toggle("d", deep);
  $("#keys").innerHTML = KEYS.map(([k, l, n]) => `<a href="#${k}" ${k === v ? 'aria-current="page"' : ""}>${l}${n && n() ? `<b aria-label="${n()} waiting">${n()}</b>` : ""}</a>`).join("");
  $("#list").innerHTML = {desk: () => deskList(a), calls: () => callsList(a), schedule: () => schedList(a), routing: () => routeList(a), outbound: () => outList(a), manage: () => manageList(a)}[v]();
  $("#main").innerHTML = `<div class="wrap">${{desk: () => desk(a), calls: () => call(a), schedule: () => schedule(a, b), routing: () => routing(a), outbound: () => Object.hasOwn(CAMP, a) ? campaign(a) : contact(a), manage: () => back("manage", "manage") + MV[a]()}[v]()}</div>`;
  $("#foot").innerHTML = `<div class="menu"><button class="lnk" data-a="who" aria-haspopup="true" aria-expanded="false">${esc(S.users[X.me].name)}</button></div><a href="https://github.com/sibrahimpa1/voice-receptionist">Demo data, GitHub</a>`;
  document.title = `${($("#main h1") || {textContent: "Switchboard"}).textContent} - Switchboard`;
  $("#list").scrollTop = last.split("/")[0] === v ? ls : 0; if (last === key) $("#main").scrollTop = ms; else { $("#main").scrollTop = 0; if (innerWidth <= 820) scrollTo(0, 0) }
  if (fk) { const el = document.querySelector(fk); if (el) el.focus({preventScroll: true}) }
  if (v === "routing") cords(a); if (v === "calls") { if (last !== key || !audio) player(a) } else if (audio) { audio.pause(); audio = null }
  if (last && last !== key) { const c = $("#list [aria-current]"), L = $("#list"); if (c && innerWidth > 820 && (c.offsetTop < L.offsetTop + L.scrollTop || c.offsetTop + c.offsetHeight > L.offsetTop + L.scrollTop + L.clientHeight)) c.scrollIntoView({block: "nearest"}) }
  last = key;
}
const rid = () => last.split("/")[1], cur = fl => Flow.route(fl, rid());
const A = {
  undo: () => { const u = undo; $("#toast").className = ""; if (u) u() }, claim: v => work(v, "claim"), done: v => work(v, "done"), release: v => work(v, "release"),
  play: () => { if (audio) audio.paused ? audio.play().catch(() => {}) : audio.pause() }, seek: v => { const s = D.audio[rid()].segments.find(x => x.line === +v); if (s && audio) { audio.currentTime = s.start; audio.play().catch(() => {}) } },
  day: v => { selVisit = null; let d = X.day; do d = add(d + "T12:00", 1440 * v).slice(0, 10); while (!CL[X.loc].hours[Openings.DAYS[Openings.dow(d)]] && d > "2026-11-23" && d < "2026-12-04"); go("schedule/day/" + d) },
  visit: v => { selVisit = v; go("schedule/day/" + X.day) }, cancel: cancelVisit,
  offer: v => { const o = X.op.find(x => x.id === v), b = offer(o); note("opening.offered", "opening:" + v); if (b) toast(`Text sent to ${b.name}`); render() }, reply: (v, el) => reply(X.op.find(x => x.id === el.dataset.o), v),
  withdraw: v => { const o = X.op.find(x => x.id === v); o.offers[o.offers.length - 1].state = "withdrawn"; o.state = "open"; note("opening.withdrawn", "opening:" + v); toast("Offer withdrawn"); render() },
  at: v => { X.at = v; render() }, up: v => edit(fl => { const s = cur(fl).steps; s.splice(v - 1, 0, s.splice(v, 1)[0]) }), rm: v => edit(fl => cur(fl).steps.splice(v, 1)),
  addstep: () => edit(fl => { const s = cur(fl).steps, k = Object.keys(fl.destinations).find(k => fl.destinations[k].kind === "phone" && !s.some(x => x.to === k)) || "front_desk", at = s.findIndex(x => fl.destinations[x.to] && fl.destinations[x.to].kind === "callback"); s.splice(at < 0 ? s.length : at, 0, {to: k, ring: 20}) }),
  addroute: () => { let id = "billing", n = 1; while (Flow.route(FL(), id)) id = "route_" + ++n; edit(fl => fl.routes.push({id, name: n === 1 ? "Billing" : "New route", phrases: n === 1 ? ["my bill", "charged twice", "an invoice"] : [], steps: [{to: "coordinator", ring: 20}, {to: "callback"}]})); go("routing/" + id) },
  delroute: () => { const id = rid(), r = clone(cur(FL())); edit(fl => fl.routes = fl.routes.filter(x => x.id !== id)); toast(`${r.name} removed`, () => { edit(fl => fl.routes.push(r)); go("routing/" + id) }); go("routing/emergency") },
  discard: () => { const d = X.draft; X.draft = null; toast("Draft discarded", () => { X.draft = d; render() }); if (!cur(X.live.flow) && !["phones", "versions"].includes(rid())) go("routing/emergency"); else render() },
  publish: () => ship(X.draft, changes(X.live.flow, X.draft), `Version ${X.live.version + 1} is live`),
  restore: v => { const o = X.versions.find(x => x.version === +v); ship(clone(o.flow), [`Back to version ${v}`], `Version ${v} is live again as version ${X.live.version + 1}`) },
  who: (_, el) => { const m = el.parentNode, open = m.querySelector("div"); if (open) { open.remove(); el.setAttribute("aria-expanded", "false"); return } el.setAttribute("aria-expanded", "true"); m.insertAdjacentHTML("beforeend", `<div role="menu">${Object.entries(S.users).filter(([, u]) => u.role !== "Service").map(([k, u]) => `<button role="menuitemradio" aria-checked="${k === X.me}" data-a="as" data-v="${k}">${esc(u.name)}<small>${esc(u.role)}</small></button>`).join("")}</div>`); m.querySelector("[aria-checked=true]").focus() },
  as: v => { quiet(); X.me = v; render(); $("[data-a=who]").focus() },
};
function ship(flow, c, msg) { X.versions = [{version: X.live.version + 1, by: X.me, at: NOW, note: "", changes: c, flow: clone(flow)}, ...X.versions.map(v => v.version === X.live.version ? {...v, flow: X.live.flow} : v)]; X.live = {version: X.live.version + 1, flow: clone(flow)}; X.draft = null; note("flow.published", "flow:v" + X.live.version); toast(msg); render() }
const shut = () => { const m = $(".menu>div"); if (m) { m.remove(); $("[data-a=who]").setAttribute("aria-expanded", "false") } return !!m };
addEventListener("click", e => { const b = e.target.closest("[data-a]"); if (!e.target.closest(".menu")) shut(); if (b && !b.disabled) A[b.dataset.a](b.dataset.v, b) });
addEventListener("input", e => { const t = e.target; if (t.id === "q") { X.calls.q = t.value; $("#rows").innerHTML = callItems(rid()) } if (t.id === "seek" && audio) audio.currentTime = +t.value });
addEventListener("change", e => {
  const t = e.target, d = t.dataset;
  if (d.f) { X.calls[d.f] = t.value; $("#rows").innerHTML = callItems(rid()) }
  else if (d.c === "loc") { X.loc = t.value; selVisit = null; if (last.startsWith("schedule/OP")) go("schedule/day/" + X.day); else render() } else if (d.c === "evals") { X.evals = t.checked; render() }
  else if (d.down) { X.down = t.checked ? [...X.down, d.down] : X.down.filter(x => x !== d.down); render() }
  else if (d.step) edit(fl => { const s = cur(fl).steps, cb = fl.destinations[t.value].kind === "callback"; s[d.step] = cb ? {to: t.value} : {to: t.value, ring: s[d.step].ring || 20} })
  else if (d.ring) edit(fl => cur(fl).steps[d.ring].ring = Math.round(+t.value) || 0)
  else if (d.phr) edit(fl => cur(fl).phrases = t.value.split("\n").map(x => x.trim().slice(0, 60)).filter(Boolean).slice(0, 12))
  else if (d.rname) edit(fl => cur(fl).name = t.value.trim().slice(0, 40) || "New route")
  else if (d.num) edit(fl => { const n = t.value.replace(/\D/g, "").replace(/^1(?=\d{10}$)/, ""); fl.destinations[d.num].numbers[d.l] = n.length === 10 ? "+1" + n : n })
  else if (d.hrs) edit(fl => fl.destinations[d.hrs].hours = t.value === "own" ? {days: ["mon", "tue", "wed", "thu", "fri"], from: "09:00", to: "17:00"} : t.value)
  else if (d.hf || d.ht) edit(fl => { const h = fl.destinations[d.hf || d.ht].hours, n = {...h, [d.hf ? "from" : "to"]: t.value}; if (n.from && n.to && n.from < n.to) Object.assign(h, n); else toast("The end must be after the start") })
  else if (d.hd) edit(fl => { const h = fl.destinations[d.hd].hours, s = t.checked ? [...h.days, t.value] : h.days.filter(x => x !== t.value); if (s.length) h.days = Openings.DAYS.filter(x => s.includes(x)); else toast("Pick at least one day") })
  else if (d.set) { const [lo, hi] = S.limits[d.set], n = t.type === "checkbox" ? +t.checked : +t.value, old = X.set[d.set]; if (!Number.isInteger(n) || n < lo || n > hi || t.value === "") { toast(`Enter a whole number from ${lo} to ${hi}`); return render() } X.set[d.set] = n; note("settings.changed", d.set, {old, new: n}); toast("Setting saved", () => { X.set[d.set] = old; render() }); render() }
});
addEventListener("keydown", e => {
  if (e.key === "Escape" && shut()) return $("[data-a=who]").focus();
  const t = e.target; if (!t.closest) return;
  if (t.closest("[role=menu]") && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); const n = e.key === "ArrowDown" ? t.nextElementSibling : t.previousElementSibling; if (n) n.focus(); return }
  if (!t.closest("#wk")) return; const m = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -24, ArrowDown: 24}[e.key]; if (!m) return; e.preventDefault();
  const i = [...document.querySelectorAll("#wk button")].indexOf(t) + m, n = document.querySelectorAll("#wk button")[i]; if (n) { X.at = n.dataset.v; render(); document.querySelectorAll("#wk button")[i].focus() }
});
addEventListener("hashchange", render); addEventListener("resize", () => { if (last.startsWith("routing")) cords(rid()) });
render(); if (document.fonts) document.fonts.ready.then(() => cords(rid()));
})();
