(() => {
"use strict";
const S = D.svc, V = S.queue_view, NOW = V.at, CL = D.clinics, LOCS = Object.keys(CL), CALL = Object.fromEntries(D.calls.map(c => [c.id, c]));
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)], clone = x => JSON.parse(JSON.stringify(x));
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const M = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], LD = Openings.LONG;
const time = s => { const [h, m] = s.slice(11, 16).split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}` };
const day = s => `${LD[Openings.dow(s)].slice(0, 3)}, ${M[+s.slice(5, 7) - 1]} ${+s.slice(8, 10)}`, longDay = s => `${LD[Openings.dow(s)]}, ${M[+s.slice(5, 7) - 1]} ${+s.slice(8, 10)}`, when = s => `${day(s)}, ${time(s)}`;
const local = epoch => new Date((epoch - 5 * 3600) * 1000).toISOString().slice(0, 16);
const add = (s, mins) => Openings.S(Openings.T(s) + mins), span = m => m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
const tel = p => { const d = (p || "").replace(/\D/g, "").slice(-10); return d.length === 10 ? `(${d.slice(0, 3)}) ${d.slice(3, 6)}-${d.slice(6)}` : "Number withheld" };
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s, words = s => cap(String(s).replace(/[_.]/g, " ")), pct = (a, b) => b ? Math.round(100 * a / b) + "%" : "0%";
const ampm = s => String(s).replace(/\b([01]\d|2[0-3]):([0-5]\d)\b(?! ?[ap]m)/g, (_, h, m) => time(`2026-01-01T${h}:${m}`));
const PROV = Object.assign({}, ...LOCS.map(l => CL[l].providers)), plain = s => ampm(String(s).replace(/(\d{4}-\d\d-\d\d)T(\d\d:\d\d)/g, (_, a, b) => when(`${a}T${b}`)).replace(/\b[a-z]+_[a-z]+\b/g, k => PROV[k] ? PROV[k].name : k));
const OUT = {booked: "Booked", rescheduled: "Moved", cancelled: "Cancelled", answered: "Answered", callback: "Callback", handoff: "To a person", "no action": "No action"};
const OCLS = {booked: "accent", rescheduled: "accent", answered: "good", callback: "warn", handoff: "warn"};
const OCOL = {booked: "#be185d", rescheduled: "#ec6ba6", cancelled: "#d9c7d0", answered: "#8b5cf6", callback: "#94a3b8", handoff: "#f59e0b"};
const WHY = {asked_for_person: "Asked for a person", upset_caller: "Upset caller", silence: "Silent line", spanish_caller: "Speaks Spanish", emergency: "Emergency", noisy_line: "Noisy line", identity_failed: "Identity not confirmed", agent_unavailable: "Agent couldn't answer"};
const WIC = {asked_for_person: "user", upset_caller: "frown", silence: "mic-off", spanish_caller: "languages", emergency: "siren", identity_failed: "shield-alert", agent_unavailable: "bot"};
const DIC = {front_desk: "headset", bilingual: "languages", coordinator: "briefcase", oncall: "siren", callback: "phone-missed"};
const DEST = k => ["front_desk", "bilingual", "coordinator", "oncall", "callback", "dropped"].includes(k) ? `var(--${k})` : "var(--other)";
const svcName = (loc, k) => (CL[loc].services[k] || {label: k}).label, prov = (loc, k) => (CL[loc].providers[k] || {name: k}).name;
const user = id => id === "patient" ? "Patient" : id === "system" ? "System" : id === "agent" ? "Phone agent" : (S.users[id] || {name: id}).name;
const inits = n => String(n).split(/\s+/).map(w => w[0]).slice(0, 2).join("").toUpperCase();

/* building blocks */
const ic = n => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ""}</svg>`;
const badge = (t, c = "", i = "") => `<span class="badge ${c}">${i ? ic(i) : ""}${esc(t)}</span>`;
const chip = (i, t) => `<span class="chip"><span class="ico">${ic(i)}</span><h2>${esc(t)}</h2></span>`;
const tile = (i, c = "") => `<span class="tile ${c}">${ic(i)}</span>`;
const empty = (i, t, more = "") => `<div class="empty">${tile(i)}<p>${esc(t)}</p>${more}</div>`;
const whom = () => `<div class="who whom"><button data-a="who" aria-haspopup="true" aria-expanded="false" aria-label="${esc(S.users[X.me].name)}, change user"><span class="avatar">${inits(S.users[X.me].name)}</span></button></div>`;
const head = (t, sub = "", right = "", back = "") => `<div class="head">${back ? `<a class="back" href="#${back}" aria-label="Back">${ic("chevron-left")}</a>` : ""}<div class="grow"><h1>${esc(t)}</h1>${sub ? `<p>${sub}</p>` : ""}</div>${right}${whom()}</div>`;
const card = (i, t, body, right = "", cls = "") => `<section class="card ${cls}"><div class="card-head">${chip(i, t)}${right ? `<div class="end row">${right}</div>` : ""}</div>${body}</section>`;
const seg = (rows, cur, attr, label) => `<div class="seg" role="group" aria-label="${label}">${rows.map(([k, l, n]) => `<button ${attr}="${esc(k)}" aria-pressed="${k === cur}">${esc(l)}${n != null ? ` <i>${n}</i>` : ""}</button>`).join("")}</div>`;
const tbl = (h, rows) => `<div class="scroll"><table class="fold"><thead><tr>${h.map(x => `<th class="${x[0] === ">" ? "r" : ""}">${x.replace(/^>/, "")}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map((x, i) => `<td class="${h[i][0] === ">" ? "r" : ""}" data-l="${h[i].replace(/^>/, "")}">${x}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const opt = (rows, v) => rows.map(([k, l]) => `<option value="${esc(k)}" ${k === v ? "selected" : ""}>${esc(l)}</option>`).join("");
const two = (a, b) => `<b>${a}</b><span class="sub">${b}</span>`;
const locs = cur => seg(LOCS.map(l => [l, l]), cur, 'data-a="loc" data-v', "Practice");
const hbars = (rows, top = 1) => { const m = Math.max(...rows.map(r => r[1]), top); return `<div class="hb">${rows.map(([l, n]) => `<div><span>${esc(l)}</span><b>${n}</b><div class="bar"><i style="width:${100 * n / m}%"></i></div></div>`).join("")}</div>` };
function donut(rows, mid, sub) {
  const n = rows.reduce((s, r) => s + r[1], 0) || 1, C = 2 * Math.PI * 42; let at = 0;
  return `<svg class="donut" viewBox="0 0 112 112" role="img" aria-label="${esc(rows.map(r => `${r[0]} ${r[1]}`).join(", "))}"><circle cx="56" cy="56" r="42" fill="none" stroke="#f4e9ef" stroke-width="13"/>${rows.filter(r => r[1]).map(([l, v, c]) => { const w = C * v / n, o = at; at += w; return `<circle data-tip="${esc(l)}: ${v}" cx="56" cy="56" r="42" fill="none" stroke="${c}" stroke-width="13" stroke-dasharray="${Math.max(w - 2, 1)} ${C}" stroke-dashoffset="${-o}" transform="rotate(-90 56 56)"/>` }).join("")}<text x="56" y="${sub ? 57 : 62}" text-anchor="middle" font-size="20" font-weight="650" fill="#1d1219">${mid}</text>${sub ? `<text x="56" y="73" text-anchor="middle" font-size="12" fill="#6b5a64">${sub}</text>` : ""}</svg>`;
}

/* everything the visitor changes lives here, for this visit only */
const X = {me: "helen", loc: "Downtown", day: NOW.slice(0, 10), calls: {q: "", out: "", src: "", n: 25}, evals: true, sample: "C-101",
  cb: clone(V.rows), visits: clone(V.visits), op: clone(V.openings), wl: clone(V.waitlist), set: clone(S.settings), jobs: clone(S.jobs), log: [],
  live: clone(S.flow.live), draft: null, versions: clone(S.flow.versions).map(v => ({...v, at: local(v.at), flow: v.version === S.flow.live.version ? clone(S.flow.live.flow) : null})), at: "2026-11-23T10:00", down: []};
const can = a => { const i = S.roles.roles.indexOf(S.users[X.me].role); return !!(S.roles.actions[a] || [])[i] };
const only = a => S.roles.roles.filter((_, i) => S.roles.actions[a][i]).map(r => r.toLowerCase()).join(" or ");
const deny = (a, t = "change this") => can(a) ? "" : `<p class="muted small">Only the ${only(a)} can ${t}.</p>`;
const note = (action, target, detail = {}) => X.log.unshift({at: NOW, actor: X.me, role: S.users[X.me].role, action, target, detail});
let undo = null, tt;
const hush = () => { undo = null; $("#toast").innerHTML = "" };
function toast(t, back) { undo = back || null; clearTimeout(tt); $("#toast").innerHTML = `<div><span>${esc(t)}</span>${back ? '<button data-a="undo">Undo</button>' : ""}</div>`; tt = setTimeout(hush, back ? 9000 : 5000) }
const go = h => { if (location.hash === "#" + h) render(); else location.hash = h };

/* ---------- a call, second by second ---------- */
const P = {id: null, t: 0, on: false, sound: false, au: null, started: false}, still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const TOOL = {find_slots: "Calendar", choose: "Choice", book: "Calendar", lookup_booking: "Calendar", cancel: "Calendar", identity: "Identity", keypad: "Keypad", answer: "Answers"};
const TIC = {find_slots: "calendar-days", choose: "check", book: "calendar-check", lookup_booking: "calendar-days", cancel: "calendar-x", identity: "shield-check", keypad: "keyboard", answer: "book-open"};
const RULE = {transfer_unanswered: "Nobody picked up", nobody_there: "Nobody at that desk"};
const rn = r => (D.rules[r] || [RULE[r] || (Flow.route(X.live.flow, r) || {}).name || words(r)])[0];
const said = e => e.interrupted && e.cut_at != null ? e.text.slice(0, e.cut_at) : e.text;
const MON = "January February March April May June July August September October November December".split(" ");
function offeredIn(text, year, loc) { // the times an agent line offers, as calendar blocks
  const out = [], re = /option (\d), \w+, (\w+) (\d+) at (\d+)(?::(\d\d))? ([ap]m) with (.+?)(?=[;,.]? option|\. Which|$)/g; let m;
  while ((m = re.exec(text || ""))) { const h = +m[4] % 12 + (m[6] === "pm" ? 12 : 0), p = Object.keys(CL[loc].providers).find(k => CL[loc].providers[k].name === m[7].replace(/[;,.]$/, ""));
    out.push({n: +m[1], provider: p, start: `${year}-${String(MON.indexOf(m[2]) + 1).padStart(2, "0")}-${m[3].padStart(2, "0")}T${String(h).padStart(2, "0")}:${m[5] || "00"}`}) }
  return out;
}
function moment(c, t) { // what the call and the calendar look like t seconds in
  const segs = (D.audio[c.id] || {segments: []}).segments, st = {lines: [], offered: [], chosen: null, visit: null, state: ""}; let n = 0, wait = [];
  for (const e of c.events) {
    if (e.who !== "caller" && e.who !== "agent") { wait.push(e); continue }
    n++; const s = segs.find(x => x.line === n); if (s && s.start > t) break;
    for (const w of wait) {
      st.lines.push({sys: 1, ok: w.who === "tool" ? w.ok : false, icon: w.who === "tool" ? TIC[w.tool] : "shield-check", text: w.who === "rule" ? rn(w.rule) : {find_slots: "Checked the calendar", choose: w.ok ? "Time picked" : "Not a time we offered", book: w.ok ? "Saved in the calendar" : "Not confirmed yet", lookup_booking: "Visit opened", cancel: "Visit cancelled", identity: "Identity check", keypad: "Keypad", answer: w.ok ? "Checked against Answers" : "Not in Answers"}[w.tool] || words(w.tool)});
      const at = String(w.result || "").match(/(\d{4}-\d\d-\d\dT\d\d:\d\d)(?: with (\w+))?/);
      if (w.tool === "choose" && w.ok && at) Object.assign(st, {chosen: {start: at[1], provider: at[2]}, offered: [], state: "Reading it back"});
      if (w.tool === "lookup_booking" && at) st.visit = {start: at[1], provider: c.booking && (c.booking.previous_provider || c.booking.provider), state: "found"};
      if (w.tool === "cancel" && w.ok) { st.visit = {...st.visit, state: "gone"}; st.state = "Cancelled" }
      if (w.tool === "book" && w.ok && c.booking) Object.assign(st, {chosen: {start: c.booking.start, provider: c.booking.provider, done: 1}, visit: null, state: c.outcome === "rescheduled" ? "Moved" : "Booked"});
    }
    wait = [];
    st.lines.push({ag: e.who === "agent", es: e.lang === "es" || (e.who === "caller" && c.lang === "es"), text: e.silence ? "…" : e.digits ? `Pressed ${e.digits}` : said(e)});
    if (e.who === "agent" && /option 1,/.test(e.text)) { st.offered = offeredIn(said(e), c.at.slice(0, 4), c.location); st.chosen = null; st.state = `Offering ${st.offered.length} time${st.offered.length === 1 ? "" : "s"}` }
  }
  return st;
}
const dayOf = c => (c.booking ? c.booking.start : NOW).slice(0, 10), mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
function wave(a, on, off) { const w = 100 / a.peaks.length, bars = a.peaks.map((p, i) => i % 2 ? "" : `<rect x="${i * w}" y="${50 - Math.max(4, p * 48)}" width="${w * 1.1}" height="${Math.max(8, p * 96)}" rx="${w / 2}"/>`).join(""); return `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><defs><clipPath id="clip"><rect id="cl" width="0" height="100"/></clipPath></defs><g fill="${off}">${bars}</g><g fill="${on}" clip-path="url(#clip)">${bars}</g></svg>` }
const deck = (a, on, off, cls = "") => `<div class="deck"><button class="pb ${cls}" id="pb" data-a="play" aria-label="Play">${ic("play")}</button><div class="wave">${wave(a, on, off)}<input type="range" id="seek" min="0" max="${a.duration}" step="0.1" value="0" aria-label="Position in the call"></div><span class="num" id="pt"></span></div>`;
function playerStop() { P.on = false; clearInterval(P.timer); if (P.au) P.au.pause() }
function playerLoad(id, t = 0) { playerStop(); P.au = null; P.id = id; P.t = t; P.sound = false; P.seen = "" }
function playerGo(sound) {
  const a = D.audio[P.id]; if (P.t >= a.duration - .2) P.t = 0;
  P.sound = sound; P.on = true; clearInterval(P.timer);
  if (sound) {
    if (!P.au) { const au = P.au = new Audio(`audio/${P.id}.m4a`); au.onerror = () => { if (P.au === au) { toast("The audio could not be loaded"); playerStop(); paint() } }; au.onended = () => { if (P.au === au) { playerStop(); P.t = a.duration; paint() } } }
    P.au.currentTime = P.t; P.au.play().catch(() => { playerStop(); paint() });
  } else if (P.au) P.au.pause();
  let was = performance.now();
  P.timer = setInterval(() => { const now = performance.now(); if (P.sound) { if (P.au.readyState > 1 && !P.au.seeking) P.t = P.au.currentTime } else P.t += (now - was) / 1000; was = now; if (P.t >= a.duration) { playerStop(); P.t = a.duration } paint() }, 150);
  paint();
}
function seekTo(t) { P.t = t; if (P.au) P.au.currentTime = t; paint() }
function paint() {
  const a = D.audio[P.id], b = $("#pb"); if (!a || !b) return;
  $("#cl").setAttribute("width", 100 * P.t / a.duration); if (document.activeElement !== $("#seek")) $("#seek").value = P.t; $("#seek").setAttribute("aria-valuetext", mmss(P.t)); $("#pt").textContent = `${mmss(P.t)} / ${mmss(a.duration)}`;
  const l = P.on ? "Pause" : "Play"; if (b.getAttribute("aria-label") !== l) { b.setAttribute("aria-label", l); b.innerHTML = ic(P.on ? "pause" : "play") }
  const hero = $("#hero"), sc = $("#stcal");
  if (sc) {
    const c = CALL[P.id], m = moment(c, P.t || hero ? P.t : 1e9), k = c.id + m.lines.length;
    if (P.cal !== k || !sc.childElementCount) { P.cal = k; sc.innerHTML = stageDay(c, m); $("#stst").innerHTML = m.state ? badge(m.state, m.chosen && m.chosen.done ? "good" : "accent", m.chosen && m.chosen.done ? "check" : "") : "" }
  }
  if (hero) {
    hero.classList.toggle("on", P.on); const c = CALL[P.id], m = moment(c, P.t), k = P.id + m.lines.length;
    const s = $("#snd"); s.setAttribute("aria-pressed", P.on && P.sound); s.innerHTML = ic(P.on && P.sound ? "volume-2" : "ear") + (P.on && P.sound ? "Sound on" : "Listen");
    if (P.seen === k && $("#bub").childElementCount) return; P.seen = k;
    $("#bub").innerHTML = m.lines.slice(-7).map(x => x.sys ? `<div class="b sys">${ic(x.icon)}${esc(x.text)}</div>` : `<div class="b ${x.ag ? "ag" : "ca"}" ${x.es ? 'lang="es"' : ""}>${esc(x.text)}</div>`).join("");
  } else {
    const s = P.t > 0 && a.segments.filter(x => x.start <= P.t + .05).pop(); $$(".t.now").forEach(x => x.classList.remove("now")); const el = s && $(`[data-line="${s.line}"]`); if (el) el.classList.add("now");
  }
}
const lap = (a, am, b, bm) => a.slice(0, 10) === b.slice(0, 10) && Openings.T(a) < Openings.T(b) + bm && Openings.T(b) < Openings.T(a) + am;
function stageDay(c, m) {
  const loc = c.location, d = CL[loc], mins = c.booking ? d.services[c.booking.service].minutes : 30, all = c.events.filter(e => e.who === "agent").flatMap(e => offeredIn(e.text, c.at.slice(0, 4), loc)), date = dayOf(c), g = [];
  if (c.booking) all.push(c.booking);
  m.offered.forEach(o => g.push({...o, minutes: Math.min(mins, ...m.offered.filter(x => x.provider === o.provider && x.start > o.start && x.start.slice(0, 10) === o.start.slice(0, 10)).map(x => Openings.T(x.start) - Openings.T(o.start))), cls: "gh", a: `Option ${o.n}`, b: time(o.start)}));
  if (m.visit && m.visit.state === "found") g.push({...m.visit, minutes: mins, cls: "sel", a: "This visit", b: time(m.visit.start)});
  if (m.chosen) g.push({...m.chosen, minutes: mins, cls: m.chosen.done ? "ok" : "gh", a: m.chosen.done && c.booking ? c.booking.patient : "Reading back", b: time(m.chosen.start)});
  return dayGrid(loc, date, {P: 1, ghosts: g, hide: v => all.some(o => o.provider === v.provider && lap(o.start, mins, v.start, d.services[v.service].minutes))});
}

/* ---------- one day of a practice ---------- */
const AGENT = new Set(D.calls.filter(c => c.booking && c.outcome !== "cancelled").map(c => [c.location, c.booking.patient, c.booking.start].join("|")));
const byAgent = (loc, b) => AGENT.has([loc, b.patient, b.start].join("|")) || X.op.some(o => o.location === loc && o.offers.some(f => f.state === "accepted" && f.name === b.patient && f.start === b.start));
const HRS = (loc, date) => CL[loc].holidays.includes(date) ? null : CL[loc].hours[Openings.DAYS[Openings.dow(date)]];
function dayGrid(loc, date, o = {}) {
  const d = CL[loc], dn = Openings.DAYS[Openings.dow(date)], hrs = HRS(loc, date), PX = o.P || 1.3;
  if (!hrs) return empty("calendar-x", d.holidays.includes(date) ? "Closed for the holiday" : "The practice is closed on this day");
  const lo = Openings.T(date + "T" + hrs[0]), hi = Openings.T(date + "T" + hrs[1]), ps = Object.keys(d.providers), y = s => (Openings.T(s) - lo) * PX, H = (hi - lo) * PX;
  let h = ""; for (let t = lo; t <= hi; t += 60) h += `<span style="top:${(t - lo) * PX}px">${+Openings.S(t).slice(11, 13) % 12 || 12} ${Openings.S(t).slice(11, 13) < 12 ? "am" : "pm"}</span>`;
  const box = (tag, cls, start, mins, a, b, attrs = "") => { const hh = Math.max(mins * PX - 2, 24); return `<${tag} class="vis ${cls} ${hh < 40 ? "tiny" : ""}" style="top:${y(start) + 1}px;height:${hh}px" ${attrs}><b>${esc(a)}</b><span>${esc(b).replace(/(, [a-z]+)$/, "<i>$1</i>")}</span></${tag}>` };
  return `<div class="day" style="grid-template-columns:50px repeat(${ps.length},minmax(0,1fr));--hour:${60 * PX}px"><div></div>${ps.map(p => `<div class="hd">${esc(d.providers[p].name.replace(", hygienist", ""))}<span>${d.providers[p].name.includes("hygienist") ? "Hygienist" : "Dentist"}</span></div>`).join("")}
   <div class="hrs" style="height:${H}px">${h}</div>${ps.map((p, i) => { const on = d.providers[p].days.includes(dn);
     return `<div class="lane ${on ? "" : "off"}" ${on ? "" : 'title="Not in on this day"'}>${date === NOW.slice(0, 10) && y(NOW) >= 0 && y(NOW) <= H ? `<div class="nowl ${i ? "" : "first"}" style="top:${y(NOW)}px"></div>` : ""}${X.visits[loc].filter(b => b.provider === p && !b.cancelled && b.start.slice(0, 10) === date && !(o.hide && o.hide(b))).sort((a, b) => a.start < b.start ? -1 : 1).map(b => { const sub = `${time(b.start)}, ${svcName(loc, b.service).split(" ")[0].toLowerCase()}`; return box(o.links ? "button" : "div", `${byAgent(loc, b) ? "ph" : ""} ${o.sel === b.id ? "sel" : ""}`, b.start, d.services[b.service].minutes, b.patient, sub, o.links ? `data-a="visit" data-v="${b.id}" aria-pressed="${o.sel === b.id}"` : "") }).join("")}
     ${o.links ? X.op.filter(x => x.location === loc && live(x) && x.start.slice(0, 10) === date && x.provider === p).map(x => { const f = x.state === "offering" && x.offers[x.offers.length - 1], g = f ? {from: f.start, minutes: d.services[f.service].minutes} : gapOf(x); return g ? box("a", `op ${o.sel === x.id ? "sel" : ""}`, g.from, g.minutes, f ? "On offer" : "Free", f ? "until " + time(f.expires) : g.minutes + " min", `href="#schedule/${x.id}"`) : "" }).join("") : ""}
     ${(o.ghosts || []).filter(g => g.provider === p && g.start.slice(0, 10) === date).map(g => box("div", g.cls, g.start, g.minutes, g.a, g.b)).join("")}</div>` }).join("")}</div>`;
}

/* ---------- today ---------- */
const GR = () => +X.set.callback_grace_minutes, SAMPLES = D.calls.filter(c => D.audio[c.id]);
const isLate = r => r.state !== "done" && r.late_minutes > GR(), lateness = r => r.state === "done" ? "Done" : r.late_minutes > 0 ? span(r.late_minutes) + " late" : "Due " + time(r.due);
const cbBadge = r => r.state === "done" ? badge("Done", "good", "check") : r.state === "claimed" ? badge(user(r.claimed_by).split(" ")[0] + " is calling", "accent", "phone-call") : badge(lateness(r), isLate(r) ? "bad" : "");
const cbItem = r => `<a href="#desk/${r.id}">${tile(WIC[r.reason] || "phone-missed", isLate(r) ? "bad" : r.state === "done" ? "good" : "")}<span class="grow"><b class="cut">${esc(WHY[r.reason] || rn(r.reason))}</b><span class="sub">${tel(r.phone)}, ${esc(r.location)}</span></span>${cbBadge(r)}</a>`;
function today() {
  const open = X.cb.filter(r => r.state !== "done"), done = X.cb.filter(r => r.state === "done" && (r.done_at || NOW).slice(0, 10) === NOW.slice(0, 10)), late = open.filter(isLate).length, s = D.stats, c = CALL[X.sample], mx = Math.max(...s.by_day.map(d => d.calls));
  const free = X.op.filter(o => live(o) && o.state !== "offering");
  return head("Today", `${longDay(NOW)}, ${time(NOW)}`, `<a class="btn primary" href="#test">${ic("phone-incoming")}Test call</a>`) +
   `<div class="stage"><section class="card hero" id="hero" aria-label="Sample call"><div class="row between"><span class="badge"><span class="live"></span>Sample call</span><div class="row"><button class="gb" data-a="sample" data-v="-1" aria-label="Previous call">${ic("chevron-left")}</button><button class="gb" data-a="sample" data-v="1" aria-label="Next call">${ic("chevron-right")}</button></div></div>
     <h2>${esc(c.title)}</h2><div class="bub" id="bub"></div>${deck(D.audio[c.id], "#fff", "rgb(255 255 255/.34)")}<div class="row"><button class="btn" id="snd" data-a="sound"></button><a class="btn" href="#call/${c.id}">Open call${ic("arrow-right")}</a></div></section>
    <section class="card"><div class="card-head">${chip("calendar-days", longDay(dayOf(c)))}<span class="muted">${esc(c.location)}</span><div class="end" id="stst"></div></div><div id="stcal"></div></section></div>
   <section class="card strip" aria-label="Last week"><div class="kpi"><div class="label"><span class="dot"></span>Calls last week</div><div class="line"><span class="value">${s.calls}</span>${badge(s.after_hours.calls + " after hours")}</div></div>
    <div class="kpi"><div class="label"><span class="dot" style="--c:var(--good)"></span>No person needed</div><div class="line"><span class="value">${pct(s.handled, s.calls)}</span>${badge(`${s.handled} calls`, "good")}</div></div>
    <div class="kpi"><div class="label"><span class="dot" style="--c:var(--a2)"></span>Booked by phone</div><div class="line"><span class="value">${s.booked}</span>${badge("$" + s.value.toLocaleString("en-US"), "accent")}</div></div>
    <div class="kpi"><div class="label"><span class="dot" style="--c:var(--bad)"></span>Waiting for a callback</div><div class="line"><span class="value">${open.length}</span>${late ? badge(late + " late", "bad") : badge("On time", "good")}</div></div></section>
   <div class="grid g2 stretch">${card("phone-missed", "Call back", `<div class="list">${open.map(cbItem).join("") || empty("check", "No callbacks waiting")}${done.map(cbItem).join("")}</div>`, badge(open.length + " open"), "flush")}
    <div class="stack">${free.length ? `<section class="card row between">${tile("calendar-clock")}<div style="flex:1;min-width:160px"><h3>${free.length} cancelled time${free.length > 1 ? "s" : ""} to fill</h3><p class="muted">${X.wl.filter(w => w.state === "waiting").length} people on the waiting list</p></div><a class="btn sm" href="#schedule/${free.slice().sort((a, b) => a.start < b.start ? -1 : 1)[0].id}">Fill${ic("arrow-right")}</a></section>` : ""}
    ${card("chart-column", "Calls last week", `<div class="cols">${s.by_day.map(d => `<div><b>${d.calls}</b><div class="stk" style="height:${78 * d.calls / mx}%">${Object.keys(OCOL).filter(k => d.outcomes[k]).map(k => `<i data-tip="${d.label}, ${OUT[k].toLowerCase()}: ${d.outcomes[k]}" style="flex:${d.outcomes[k]};--c:${OCOL[k]}"></i>`).join("")}</div></div>`).join("")}</div><div class="colx">${s.by_day.map(d => `<span>${d.label}</span>`).join("")}</div><div class="key" style="margin-top:14px">${Object.keys(OCOL).filter(k => s.outcomes[k]).map(k => `<span style="--c:${OCOL[k]}"><i></i>${OUT[k]}</span>`).join("")}</div>`)}</div></div>`;
}
function opener(r, c) {
  const d = LD[Openings.dow(c.at)], who = S.users[X.me].name.split(" ")[0];
  return r.reason === "spanish_caller" ? `Hola, le llamamos de Maple Street Dental. Usted nos llamó el ${["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"][Openings.dow(c.at)]}. ¿En qué le podemos ayudar?`
    : r.reason === "silence" ? `Hi, this is ${who} at Maple Street Dental. We had a call from this number on ${d} but couldn't hear anyone. Did you need something from us?`
    : r.reason === "upset_caller" ? `Hi, this is ${who} at Maple Street Dental. You called on ${d} and didn't get what you needed. I'm sorry about that. How can I fix it?`
    : `Hi, this is ${who} at Maple Street Dental, returning your call from ${d}. How can I help?`;
}
const ptop = (i, t, sub, cls = "") => `<div class="ptop">${tile(i, cls)}<div class="grow"><h2 id="ptitle">${esc(t)}</h2><p class="muted">${sub}</p></div><button class="ib" data-a="close" aria-label="Close">${ic("x")}</button></div>`;
function callback(id) {
  const r = X.cb.find(x => x.id === id);
  if (!r) return `<div class="pbody">${ptop("circle-help", "Not found", "No callback with that number")}</div>`;
  const c = CALL[r.call], told = c.events.filter(e => e.who === "caller" && e.text && !e.silence && e.text !== "(silence)"), mine = r.state === "claimed" && r.claimed_by === X.me, w = can("callbacks.work");
  const log = S.audit.filter(a => a.target === "callback:" + id && a.action !== "callback.promised" && local(a.at) <= NOW).reverse().concat(X.log.filter(a => a.target === "callback:" + id).map(a => ({...a, now: 1})).reverse());
  const what = a => a.action === "callback.overdue" ? `Late, alert sent to ${esc(X.set.alert_channel)}` : `${esc(user(a.actor))} ${{"callback.claimed": "took it", "callback.claim": "took it", "callback.done": "closed it", "callback.released": "released it", "callback.release": "released it"}[a.action] || esc(words(a.action))}${a.detail.note ? ": " + esc(a.detail.note) : ""}`;
  const act = r.state === "open" ? `<button class="btn primary" data-a="claim" data-v="${id}" ${w ? "" : "disabled"}>${ic("phone-call")}Start callback</button>` : r.state === "claimed" ? (mine || S.users[X.me].role === "Practice manager" ? `<button class="btn ${mine ? "primary" : ""}" data-a="done" data-v="${id}">${ic("check")}Mark done</button>` : "") + (mine ? `<button class="btn" data-a="release" data-v="${id}">Release</button>` : "") : "";
  return `<div class="pbody">${ptop(WIC[r.reason] || "phone-missed", tel(r.phone), `${esc(WHY[r.reason] || rn(r.reason))}, ${esc(r.location)}`, isLate(r) ? "bad" : "")}
   <div class="row">${cbBadge(r)}${badge("Promised " + time(r.due), "", "clock")}${r.state === "claimed" && isLate(r) ? badge(lateness(r), "bad") : ""}</div>${act ? `<div class="row">${act}</div>` : ""}${deny("callbacks.work", "work the queue")}
   ${r.state === "done" ? "" : `<div class="sect"><h3>Say</h3><p class="sayit" ${r.reason === "spanish_caller" ? 'lang="es"' : ""}>${esc(opener(r, c))}</p></div>`}
   <div class="sect"><h3>The caller said</h3><div>${told.map(e => `<p class="quote">${esc(e.text)}</p>`).join("") || '<p class="muted">Nothing. The line stayed silent.</p>'}</div></div>
   <div class="sect"><h3>History</h3><ul class="tl"><li><span>Called. <a href="#call/${c.id}">Open the call</a></span><time>${when(c.at)}</time></li>${log.map(a => `<li><span>${what(a)}</span><time>${time(a.now ? a.at : local(a.at))}</time></li>`).join("")}</ul></div></div>`;
}
function work(id, a) {
  const r = X.cb.find(x => x.id === id), was = clone(r);
  if (a === "claim" && r.state === "claimed" && r.claimed_by !== X.me) return toast(`${user(r.claimed_by)} is already calling this patient`);
  Object.assign(r, a === "claim" ? {state: "claimed", claimed_by: X.me} : a === "release" ? {state: "open", claimed_by: null} : {state: "done", done_by: X.me, done_at: NOW});
  note("callback." + {claim: "claimed", release: "released", done: "done"}[a], "callback:" + id);
  if (a === "done") { toast("Callback closed", () => { Object.assign(r, was); note("callback.reopened", "callback:" + id); go("desk/" + id) }); return go("desk") }
  render();
}

/* ---------- test call ---------- */
const TW = [["", "Now"], ["2026-11-23T21:00", "Tonight, 9 pm"], ["2026-11-28T11:00", "Saturday, 11 am"]], SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const TRY = ["I'd like to book a cleaning", "I need to move my appointment", "How much is a filling?", "My face is swollen", "Can I speak to a person?"];
const Q = {loc: null, at: "", other: false, draft: false, call: null, view: null, lines: [], ear: null, loud: false};
function testStart() {
  const L = Q.loc = Q.loc || X.loc, f = o => o.offers[o.offers.length - 1]; Q.draft = Q.draft && !!X.draft; if (Q.ear) Q.ear.abort(); if (window.speechSynthesis) speechSynthesis.cancel();
  const holds = X.op.filter(o => o.location === L && o.state === "offering").map(o => ({id: o.id, provider: o.provider, start: f(o).start, until: f(o).expires, minutes: CL[L].services[f(o).service].minutes}));
  Q.call = TestCall.start({data: CL[L], bookings: X.visits[L], holds, now: Q.at || NOW, flow: clone(Q.draft ? X.draft : X.live.flow), rules: D.words, otherPhone: Q.other, alwaysCode: !!+X.set.identity_always_code});
  Q.view = Q.call.first; Q.lines = [{ag: 1, text: Q.view.say}];
}
function testTell(v, text) {
  if (!v) return; if (text != null) Q.lines.push({text: text || "…"});
  Q.view = v; for (const e of v.events) if (e.who === "rule" || !e.ok) Q.lines.push({sys: 1, icon: e.who === "rule" ? "shield-check" : TIC[e.tool] || "activity", text: e.who === "rule" ? rn(e.rule) : {identity: "Identity not confirmed", book: "Not confirmed yet", cancel: "Not confirmed yet"}[e.tool] || words(e.tool)});
  else Q.lines.push({sys: 1, icon: TIC[e.tool] || "activity", text: {find_slots: "Checked the calendar", choose: "Time picked", book: "Saved in the calendar", lookup_booking: "Visit opened", cancel: "Visit cancelled", identity: "Identity check", answer: "Checked against Answers"}[e.tool] || words(e.tool)});
  if (v.text) Q.lines.push({sms: 1, text: v.text}); Q.lines.push({ag: 1, text: v.say});
  if (Q.loud && window.speechSynthesis) { const u = new SpeechSynthesisUtterance(v.say); u.lang = /[áéíóúñ]/.test(v.say) ? "es-US" : "en-US"; speechSynthesis.cancel(); speechSynthesis.speak(u) }
  testPaint();
}
function testDay() {
  const v = Q.view, d = CL[Q.loc], own = Q.call.clinic.bookings.filter(b => b.patient !== "Booked"), at = v.chosen || v.offered[0] || (v.booking && !own.some(b => b.id === v.booking.id && b.cancelled) ? v.booking : null) || v.existing || Q.call.visit, date = (at ? at.start : NOW).slice(0, 10), g = [];
  own.filter(b => !b.cancelled).forEach(b => g.push({...b, minutes: d.services[b.service].minutes, cls: v.booking && b.id === v.booking.id ? "ok" : "ph", a: b.patient, b: time(b.start)}));
  const m = v.service ? d.services[v.service].minutes : 30, o = v.offered;
  if (v.chosen) g.push({...v.chosen, minutes: m, cls: "gh", a: "Reading back", b: time(v.chosen.start)});
  else o.forEach((s, i) => g.push({...s, minutes: Math.min(m, ...o.filter(x => x.provider === s.provider && x.start > s.start && x.start.slice(0, 10) === s.start.slice(0, 10)).map(x => Openings.T(x.start) - Openings.T(s.start))), cls: "gh", a: `Option ${i + 1}`, b: time(s.start)}));
  return [date, dayGrid(Q.loc, date, {P: 1, ghosts: g})];
}
function testPaint() {
  const box = $("#talk"); if (!box) return; const v = Q.view, [date, grid] = testDay(), over = v.done || Q.call.full(), r = v.ring;
  box.innerHTML = Q.lines.map(x => x.sys ? `<div class="b sys">${ic(x.icon)}${esc(x.text)}</div>` : x.sms ? `<div class="b sms">${ic("message-square")}<span><b>Text to (555) 555-0150</b>${esc(x.text)}</span></div>` : `<div class="b ${x.ag ? "ag" : "ca"}">${esc(x.text)}</div>`).join(""); box.scrollTop = box.scrollHeight;
  $("#tcal").innerHTML = grid; $("#tday").textContent = longDay(date);
  $("#tst").innerHTML = v.outcome ? badge(OUT[v.outcome], OCLS[v.outcome] || "", SIC[v.outcome]) : v.chosen ? badge("Reading it back", "accent") : v.offered.length ? badge(`Offering ${v.offered.length} time${v.offered.length === 1 ? "" : "s"}`, "accent") : "";
  const again = `<button class="btn" data-a="tnew">${ic("rotate-ccw")}New call</button>`, had = document.activeElement && document.activeElement.closest && document.activeElement.closest("#tact");
  $("#tact").innerHTML = over ? (r ? `<div class="ringing">${ic("phone-forwarded")}<span><b>${esc(r.name || "Phone")} is ringing</b>${tel(r.number)}, for ${r.seconds} seconds</span></div><div class="row"><button class="btn" data-a="tmiss">Nobody picks up</button>${again}</div>`
      : `<div class="ringing">${ic(v.callback ? "phone-missed" : v.done ? SIC[v.outcome] || "phone" : "hourglass")}<span><b>${v.callback ? "Callback promised" : v.done ? "Call ended" : "The call is too long"}</b>${v.callback ? when(v.callback.due) : v.done ? esc(OUT[v.outcome]) : "Start a new one"}</span></div><div class="row">${again}</div>`)
    : `${Q.lines.length < 2 ? `<div class="try">${TRY.map(t => `<button data-a="tsay" data-v="${esc(t)}">${esc(t)}</button>`).join("")}</div>` : ""}<form id="tform" autocomplete="off"><input id="tin" maxlength="300" enterkeyhint="send" placeholder="${Q.ear ? "Listening" : "Say something"}" aria-label="What the caller says">${SR ? `<button type="button" class="gb ${Q.ear ? "on" : ""}" data-a="tmic" aria-pressed="${!!Q.ear}" aria-label="Speak">${ic("mic")}</button>` : ""}<button class="gb send" aria-label="Send">${ic("arrow-up")}</button></form>`;
  if (had) { const el = $("#tin") || $("#tact .btn"); el.focus({preventScroll: true}) }
}
function testCall() {
  if (!Q.call || Q.draft && !X.draft) testStart();
  const v = Q.call.visit, L = LOCS.map(l => [l, l]);
  return head("Test call", "Nothing is saved or sent", "", "desk") + `<div class="row tset">${seg(L, Q.loc, 'data-a="tloc" data-v', "Practice")}<select class="field" data-t="at" aria-label="Time of the call">${opt(TW, Q.at)}</select><select class="field" data-t="other" aria-label="Phone">${opt([["", "Own phone"], ["1", "Another phone"]], Q.other ? "1" : "")}</select>${X.draft ? `<select class="field" data-t="draft" aria-label="Call routing">${opt([["", "Live routing"], ["1", "Draft routing"]], Q.draft ? "1" : "")}</select>` : ""}</div>
   <div class="stage"><section class="card hero" aria-label="Test call"><dl class="caller"><div><dt>Caller</dt><dd>${TestCall.PATIENT.name}</dd></div><div><dt>Born</dt><dd>April 12, 1990</dd></div>${v ? `<div><dt>Visit</dt><dd>${when(v.start)}</dd></div>` : ""}</dl><div class="bub tlog" id="talk" role="log" aria-label="Conversation" tabindex="0"></div><div id="tact"></div></section>
   <section class="card"><div class="card-head">${chip("calendar-days", "")}<span class="muted">${esc(Q.loc)}</span><div class="end" id="tst"></div></div><div id="tcal"></div></section></div>`.replace("<h2></h2>", '<h2 id="tday"></h2>');
}
function testMic() {
  if (Q.ear) return Q.ear.stop(); if (window.speechSynthesis) speechSynthesis.cancel();
  const r = Q.ear = new SR(), mine = Q.call; let heard = ""; r.lang = "en-US"; Q.loud = true;
  r.onresult = e => { heard = e.results[0][0].transcript }; r.onerror = e => { if (e.error !== "aborted" && e.error !== "no-speech") toast(e.error === "not-allowed" ? "The microphone is blocked for this page" : "Speech is not available here. Type instead") };
  r.onend = () => { Q.ear = null; if (heard && Q.call === mine) testTell(mine.turn(heard), heard); else testPaint() }; r.start(); testPaint();
}

/* ---------- calls ---------- */
function callRows(all) {
  const f = X.calls, q = f.q.trim().toLowerCase(), rev = new Set(S.review.map(r => r.id));
  return D.calls.filter(c => (all || !f.out || (f.out === "review" ? rev.has(c.id) : c.outcome === f.out)) && (!f.src || c.source === f.src) && (!q || (c.id + " " + c.title + " " + (c.summary || "") + " " + c.events.map(e => e.text || "").join(" ")).toLowerCase().includes(q))).sort((a, b) => a.at < b.at ? 1 : -1);
}
const SIC = {booked: "calendar-check", rescheduled: "calendar-clock", cancelled: "calendar-x", answered: "message-square", callback: "phone-missed", handoff: "phone-forwarded", "no action": "phone"};
const callTable = () => { const rows = callRows(), n = X.calls.n; return rows.length ? `<div class="scroll"><table><thead><tr><th>Call</th><th class="hide">Practice</th><th class="hide">When</th><th>Result</th></tr></thead><tbody>${rows.slice(0, n).map(c => `<tr><td><a href="#call/${c.id}" class="row" style="flex-wrap:nowrap;gap:14px">${tile(D.audio[c.id] ? "volume-2" : SIC[c.outcome] || "phone", D.audio[c.id] ? "" : "off")}<span>${two(esc(c.title), D.audio[c.id] ? "Sample with audio" : "Simulated")}</span></a></td><td class="hide">${esc(c.location)}</td><td class="nw hide">${two(day(c.at), time(c.at) + (c.after_hours ? ", closed" : ""))}</td><td>${badge(OUT[c.outcome], OCLS[c.outcome] || "")}</td></tr>`).join("")}</tbody></table></div>${rows.length > n ? `<div class="empty" style="padding:16px"><button class="btn sm" data-a="more">Show more</button></div>` : ""}` : empty("search", "No calls match", '<button class="btn sm" data-a="clear">Clear filters</button>') };
const callSeg = () => { const all = callRows(1), rev = new Set(S.review.map(r => r.id)), n = k => all.filter(c => k === "review" ? rev.has(c.id) : c.outcome === k).length; return seg([["", "All", all.length], ...Object.keys(OUT).filter(k => D.calls.some(c => c.outcome === k)).map(k => [k, OUT[k], n(k)]), ["review", "Worth a listen", n("review")]], X.calls.out, 'data-a="out" data-v', "Result") };
function calls() {
  const s = D.stats, hm = Math.max(...Object.values(s.heat)), H = Array.from({length: 15}, (_, i) => i + 7), n = {}; D.calls.forEach(c => n[c.outcome] = (n[c.outcome] || 0) + 1);
  return head("Calls", `${D.calls.length} calls at two practices`) + `<div class="grid g2 stretch"><section class="card row" style="gap:24px;flex-wrap:nowrap">${donut(Object.keys(OCOL).filter(k => n[k]).map(k => [OUT[k], n[k], OCOL[k]]), D.calls.length, "calls")}<div class="key" style="display:grid;grid-template-columns:1fr 1fr;flex:1;gap:8px 16px">${Object.keys(OCOL).filter(k => n[k]).map(k => `<span style="--c:${OCOL[k]}"><i></i>${OUT[k]}<b class="right" style="color:var(--ink)">${n[k]}</b></span>`).join("")}</div></section>
    <section class="card"><div class="heat" style="grid-template-columns:30px repeat(15,minmax(0,1fr))">${s.days.map((d, j) => `<span>${s.by_day[j].label.slice(0, 3)}</span>` + H.map(h => { const v = s.heat[`${d} ${h}`] || 0; return `<i data-tip="${s.by_day[j].label}, ${h % 12 || 12} ${h < 12 ? "am" : "pm"}: ${v} call${v === 1 ? "" : "s"}" style="height:18px;border-radius:5px;background:${v ? `rgba(190,24,93,${.14 + .86 * v / hm})` : "#f8f0f4"}"></i>` }).join("")).join("")}<span></span>${H.map((h, i) => `<span>${i % 3 ? "" : `${h % 12 || 12}${h < 12 ? "a" : "p"}`}</span>`).join("")}</div></section></div>
   <div id="cseg">${callSeg()}</div>
   <section class="card flush"><div class="card-head">${chip("phone", "Calls")}<div class="end row"><select class="field" style="width:auto" aria-label="Source" data-f="src">${opt([["", "All sources"], ["sample", "With audio"], ["simulated", "Simulated"]], X.calls.src)}</select><div class="search">${ic("search")}<input type="search" class="field" id="q" placeholder="Search calls" aria-label="Search calls" value="${esc(X.calls.q)}"></div></div></div><div id="rows">${callTable()}</div></section>`;
}
function transcript(c) {
  let n = 0;
  return c.events.map(e => {
    if (e.who === "caller" || e.who === "agent") {
      n++; const a = e.who === "agent", l = e.latency, ms = l ? (l.stt || 0) + (l.llm || 0) + (l.tools || 0) + (l.tts || 0) : 0, lang = e.lang === "es" || (!a && c.lang === "es") ? "es" : "en";
      const txt = e.silence ? '<span class="muted">Silence</span>' : e.digits ? `Pressed ${esc(e.digits)}` : e.interrupted && e.cut_at != null ? esc(e.text.slice(0, e.cut_at)) + `<s>${esc(e.text.slice(e.cut_at))}</s>` : esc(e.text), inner = `${txt}${e.confidence && e.confidence < .5 ? ' <span class="muted">(hard to hear)</span>' : ""}`;
      return `<div class="t ${a ? "ag" : "ca"}" data-line="${n}">${a ? `<span class="avatar" title="Agent">${ic("bot")}</span>` : ""}<span class="sr">${a ? "Agent" : "Caller"}</span>${D.audio[c.id] ? `<button class="say" lang="${lang}" data-a="seek" data-v="${n}" title="Play from here">${inner}</button>` : `<div class="say" lang="${lang}">${inner}</div>`}${ms ? `<span class="ms" title="Speech to text ${l.stt || 0} ms, model ${l.llm || 0} ms, tools ${l.tools || 0} ms, speech ${l.tts || 0} ms">${(ms / 1000).toFixed(1)} s</span>` : ""}</div>`;
    }
    const rule = e.who === "rule";
    return `<div class="t sys ${rule || e.ok === false ? "no" : ""}"><span class="ico">${ic(rule ? "shield-check" : TIC[e.tool] || "activity")}</span><span><b>${esc(rule ? rn(e.rule) : TOOL[e.tool] || words(e.tool))}</b> ${esc(plain(cap(rule ? e.detail : e.result)))}${rule ? `. ${esc(plain(cap(e.effect)))}` : ""}</span></div>`;
  }).join("");
}
const LEVEL = ["Not checked", "Number matches", "Date of birth confirmed", "Texted code confirmed"];
function call(id) {
  const c = CALL[id]; if (!c) return head("Not found", "", "", "calls") + `<section class="card">${empty("phone", "No call with that number", '<a class="btn sm" href="#calls">All calls</a>')}</section>`;
  const a = D.audio[id], b = c.booking, end = c.handoff || c.callback, cb = X.cb.find(r => r.call === id);
  return head(c.title, `${when(c.at)}, ${esc(c.location)}${c.after_hours ? ", after hours" : ""}`, badge(OUT[c.outcome], OCLS[c.outcome] || "", SIC[c.outcome]), "calls") +
   `<div class="grid g-main"><section class="card">${a ? `<div class="well" style="margin-bottom:22px;color:var(--a1)">${deck(a, "url(#wg)", "#e6cfda", "fill")}<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs><linearGradient id="wg" gradientUnits="userSpaceOnUse" x2="100"><stop stop-color="#be185d"/><stop offset="1" stop-color="#f472b6"/></linearGradient></defs></svg></div>` : ""}<div class="talk">${transcript(c)}</div></section>
   <div class="stack">${b ? card("calendar-days", longDay(b.start), `<div id="stcal">${stageDay(c, moment(c, 1e9))}</div>`, `<span id="stst"></span><a class="btn sm" href="#schedule/day/${b.start.slice(0, 10)}" data-a="toloc" data-v="${esc(c.location)}">Schedule</a>`) : ""}${card("list-checks", "Result", `<p style="font-size:15px;margin-bottom:18px">${esc(c.summary || "No summary")}</p><dl class="facts">
     ${b ? `<div><dt>Visit</dt><dd>${esc(b.patient)}<span class="sub">${esc(svcName(c.location, b.service))} with ${esc(prov(c.location, b.provider))}</span></dd></div><div><dt>Time</dt><dd>${when(b.start)}${b.previous_start ? `<span class="sub">Was ${when(b.previous_start)}</span>` : ""}</dd></div>` : ""}
     ${end ? `<div><dt>${c.handoff && !c.callback ? "Sent to" : "Callback"}</dt><dd>${c.callback ? `${when(c.callback.due)}${cb ? ` <a href="#desk/${cb.id}">Open</a>` : ""}` : tel(c.handoff.to)}<span class="sub">${esc(WHY[end.reason] || rn(end.reason))}</span></dd></div>` : ""}
     <div><dt>Phone</dt><dd>${tel(c.caller_id)}</dd></div>${c.identity ? `<div><dt>Identity</dt><dd>${LEVEL[c.identity]}</dd></div>` : ""}<div><dt>Call</dt><dd>${id}<span class="sub">${c.source === "sample" ? "Sample with synthetic voices" : "Simulated caller"}</span></dd></div></dl>`, c.summary_problems && c.summary_problems.length ? badge("Rewritten by code", "warn") : "")}
    ${c.outbox && c.outbox.length ? card("send", "Sent after the call", c.outbox.map(o => `<details><summary>${esc(o.system)}, ${esc(o.action)} ${badge(cap(o.status))}</summary><pre>${esc(o.method)} ${esc(o.url)}\n${esc(JSON.stringify(o.body, null, 2))}</pre></details>`).join("")) : ""}</div></div>`;
}

/* ---------- schedule ---------- */
const cal = loc => ({data: CL[loc], bookings: X.visits[loc], now: NOW});
const live = o => ["open", "offering", "unfilled"].includes(o.state) && o.start > NOW;
const gapOf = o => Openings.gap(cal(o.location), o.provider, o.start);
const ranked = (o, g) => Openings.rank(cal(o.location), o.provider, g, X.wl.filter(w => w.location === o.location), o.offers.map(f => f.entry));
const OPS = {open: ["Not offered", ""], offering: ["On offer", "accent"], unfilled: ["No taker", "warn"], filled: ["Filled", "good"], closed: ["Put back", ""], taken: ["Taken", ""]};
const FIRST = "2026-11-23", FINAL = "2026-12-04";
function openingList() {
  const rows = X.op.filter(o => o.start.slice(0, 10) >= NOW.slice(0, 10)).sort((a, b) => a.start < b.start ? -1 : 1), a = rows.filter(live), z = rows.filter(o => !live(o) && o.state !== "closed");
  const it = o => `<a href="#schedule/${o.id}">${tile(o.state === "filled" ? "calendar-check" : "calendar-clock", o.state === "filled" ? "good" : live(o) ? "" : "off")}<span class="grow"><b class="cut">${when(o.start)}</b><span class="sub">${esc(prov(o.location, o.provider).replace(", hygienist", ""))}, ${esc(o.location)}</span></span>${badge(...OPS[o.state])}</a>`;
  return card("calendar-clock", "Cancelled times", `<div class="list">${a.map(it).join("") || empty("check", "No free times to fill")}${z.map(it).join("")}</div>`, badge(a.filter(o => o.state !== "offering").length + " to fill", a.length ? "accent" : ""), "flush");
}
function openingPane(o) {
  const n = o.offers.length, f = o.state === "offering" ? o.offers[n - 1] : null, w = can("schedule.edit"), g = live(o) && !f ? gapOf(o) : null, r = g ? ranked(o, g) : null;
  const past = o.offers.filter(x => x !== f), took = o.offers.find(x => x.state === "accepted");
  return `<section class="card stack" style="gap:18px"><div class="ptop">${tile("calendar-clock")}<div class="grow"><h2 style="font-size:18px">${when(o.start)}</h2><p class="muted">${esc(prov(o.location, o.provider))}${g ? `, ${g.minutes} minutes free` : ""}</p></div><a class="ib" href="#schedule/day/${o.start.slice(0, 10)}" aria-label="Close">${ic("x")}</a></div>
   ${f ? `<div class="cand top"><div class="row between"><b>${esc(f.name)}</b>${badge("Until " + time(f.expires), "accent", "hourglass")}</div><p class="muted">Texted at ${time(f.sent)} about ${time(f.start)}. The time is held.</p><div><button class="btn sm" data-a="withdraw" data-v="${o.id}" ${w ? "" : "disabled"}>Withdraw offer</button></div></div>
     <div class="sect"><h3>Demo: ${esc(f.name.split(" ")[0])}'s answer</h3><div class="row"><button class="btn sm" data-a="reply" data-v="yes" data-o="${o.id}">Yes</button><button class="btn sm" data-a="reply" data-v="no" data-o="${o.id}">No</button><button class="btn sm" data-a="reply" data-v="none" data-o="${o.id}">No reply</button></div></div>` : ""}
   ${took ? `<div class="cand top"><div class="row between"><b>${esc(took.name)}</b>${badge("Filled", "good", "check")}</div><p class="muted">Took ${time(took.start)}</p></div>` : ""}
   ${r ? `${r.fits.length ? `<button class="btn primary wide" data-a="offer" data-v="${o.id}" ${w ? "" : "disabled"}>${ic("send")}Text ${esc(r.fits[0].name)}</button>${deny("schedule.edit", "send offers")}` : empty("users", "Nobody on the waiting list fits this time")}
     ${r.fits.map((x, i) => `<div class="cand ${i ? "" : "top"}"><div class="row between"><div><b>${esc(x.name)}</b><span class="sub">${esc(svcName(o.location, x.service))} at ${time(x.start)}</span></div><span class="score" title="Points">${x.score}</span></div><ul class="pts">${x.parts.map(([t, p]) => `<li><span>${esc(t)}</span><span>${p}</span></li>`).join("")}</ul></div>`).join("")}
     ${r.out.length ? `<details><summary>Doesn't fit<span class="badge">${r.out.length}</span></summary><ul class="pts">${r.out.map(x => `<li><span>${esc(x.name)}</span><span>${esc(ampm(x.why))}</span></li>`).join("")}</ul></details>` : ""}` : ""}
   ${past.length ? `<div class="sect"><h3>Asked</h3><ul class="pts">${past.map(x => `<li><span>${esc(x.name)}, ${time(x.sent)}</span><span>${cap(x.state)}</span></li>`).join("")}</ul></div>` : ""}
   ${live(o) || o.state === "filled" ? "" : `<p class="muted">${o.state === "closed" ? "The visit was put back." : o.state === "taken" ? "A caller booked this time." : "This time has passed."}</p>`}</section>`;
}
let selVisit = null;
const visitPane = v => `<section class="card stack" style="gap:18px"><div class="ptop"><span class="avatar" style="width:38px;height:38px">${inits(v.patient)}</span><div class="grow"><h2 style="font-size:18px">${esc(v.patient)}</h2><p class="muted">${tel(v.phone)}</p></div><button class="ib" data-a="visit" data-v="" aria-label="Close">${ic("x")}</button></div>
  <dl class="facts"><div><dt>Visit</dt><dd>${esc(svcName(X.loc, v.service))}</dd></div><div><dt>Time</dt><dd>${when(v.start)}</dd></div><div><dt>With</dt><dd>${esc(prov(X.loc, v.provider))}</dd></div></dl>
  <button class="btn wide" data-a="cancel" data-v="${v.id}" ${can("schedule.edit") && v.start > NOW ? "" : "disabled"}>${ic("calendar-x")}Cancel visit</button>${deny("schedule.edit", "cancel visits")}</section>`;
function schedule(id, arg) {
  const tabs = on => `<div class="seg"><a href="#schedule" ${on ? "" : 'aria-current="page"'}>Calendar</a><a href="#schedule/waitlist" ${on ? 'aria-current="page"' : ""}>Waiting list <i>${X.wl.filter(w => w.state === "waiting").length}</i></a></div>`;
  if (id === "waitlist") return head("Schedule", "", tabs(1)) + `<section class="card flush"><div class="card-head">${chip("users", "Waiting list")}</div>${tbl(["Patient", "Visit", "Practice", "Can come", ">Notice", ">Waiting since", ""], X.wl.map(w => [two(esc(w.name), `<span class="nw">${tel(w.phone)}</span>`), two(esc(svcName(w.location, w.service)), w.providers && w.providers.length ? w.providers.map(p => esc(prov(w.location, p))).join(", ") + " only" : "Any provider"), esc(w.location), two(w.days.map(cap).join(", "), `${time("2026-01-01T" + w.from)} to ${time("2026-01-01T" + w.to)}`), w.notice_hours + " h", `<span class="nw">${day(w.since + "T00:00")}</span>`, w.state === "booked" ? badge("Booked", "good") : w.soon ? badge("See soon", "warn") : ""]))}</section>`;
  const o = X.op.find(x => x.id === id);
  if (o) { X.loc = o.location; X.day = o.start.slice(0, 10); selVisit = null }
  if (id === "day" && /^2026-1[12]-\d\d$/.test(arg || "")) X.day = arg;
  const v = selVisit && X.visits[X.loc].find(b => b.id === selVisit && b.start.slice(0, 10) === X.day), hrs = HRS(X.loc, X.day);
  const week = []; for (let d = add(X.day + "T12:00", -1440 * Openings.dow(X.day)).slice(0, 10), i = 0; i < 5; i++, d = add(d + "T12:00", 1440).slice(0, 10)) week.push(d);
  return head("Schedule", "", tabs(0)) +
   `<div class="row between"><div class="row days"><button class="ib" data-a="day" data-v="-1" aria-label="Day before" ${X.day <= FIRST ? "disabled" : ""}>${ic("chevron-left")}</button><div class="seg" role="group" aria-label="Day">${week.map(d => `<a href="#schedule/day/${d}" ${d === X.day ? 'aria-current="date"' : ""}>${LD[Openings.dow(d)].slice(0, 3)} ${+d.slice(8)}</a>`).join("")}</div><button class="ib" data-a="day" data-v="1" aria-label="Day after" ${X.day >= FINAL ? "disabled" : ""}>${ic("chevron-right")}</button></div>${locs(X.loc)}</div>
   <div class="grid g-side ${o || v ? "picked" : ""}"><section class="card"><div class="card-head">${chip("calendar-days", longDay(X.day))}${hrs ? `<span class="muted">${time(X.day + "T" + hrs[0])} to ${time(X.day + "T" + hrs[1])}</span>` : ""}<div class="end key"><span style="--c:color-mix(in oklab,#be185d 30%,#fff)"><i></i>Booked by the agent</span><span style="--c:#e9dfe4"><i></i>Front desk</span></div></div>${dayGrid(X.loc, X.day, {links: 1, sel: o ? o.id : v ? v.id : ""})}</section>${o ? openingPane(o) : v ? visitPane(v) : openingList()}</div>`;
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
function edit(fn) { hush(); if (!X.draft) X.draft = clone(X.live.flow); fn(X.draft); if (JSON.stringify(X.draft) === JSON.stringify(X.live.flow)) X.draft = null; render() }
function flowBar() {
  if (!X.draft) return badge(`Version ${X.live.version} is live`, "good", "check");
  const e = bad().filter(p => p.level === "error").length, n = changes(X.live.flow, X.draft).length;
  return `<div class="row">${e ? badge(`${e} problem${e > 1 ? "s" : ""}`, "bad") : badge(`${n} change${n === 1 ? "" : "s"}`, "warn")}<button class="btn" data-a="discard">Discard</button><button class="btn primary" data-a="publish" ${e || !can("flow.edit") ? "disabled" : ""}>Publish version ${X.live.version + 1}</button></div>`;
}
const WEEK = ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28", "2026-11-29"];
const endName = (fl, k) => k === "agent" ? "Agent finishes it" : k === "dropped" ? "Cut off" : (fl.destinations[k] || {name: k}).name;
function routing(id) {
  const fl = FL(), w = can("flow.edit"), dis = w ? "" : "disabled", tab = id === "versions" || id === "phones" ? id : "", tabs = `<div class="seg">${[["emergency", "Routes"], ["phones", "Phones"], ["versions", "Versions"]].map(([k, l]) => `<a href="#routing/${k}" ${tab === (k === "emergency" ? "" : k) ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</div>`;
  const top = head("Routing", "", `<div class="row">${flowBar()}<a class="btn" href="#test" data-a="troute">${ic("phone-incoming")}Test call</a></div>`) + `<div class="row between">${tabs}${tab ? "" : locs(X.loc)}</div>`;
  if (id === "versions") return top + `<section class="card flush"><div class="card-head">${chip("history", "Versions")}</div>${tbl(["Version", "Changes", ""], X.versions.map(v => [two("Version " + v.version, `${esc(user(v.by))}, ${when(v.at)}`), v.changes.map(esc).join("<br>") || esc(v.note), `<div style="text-align:right">${v.version === X.live.version ? badge("Live", "good") : `<button class="btn sm" data-a="restore" data-v="${v.version}" ${dis}>Restore</button>`}</div>`]))}</section>${deny("flow.edit")}`;
  if (id === "phones") return top + `<div class="grid g2">${Object.entries(fl.destinations).filter(([, d]) => d.kind === "phone").map(([k, d]) => { const c = typeof d.hours === "object"; return `<section class="card stack" style="gap:16px"><div class="ptop" style="align-items:center"><span class="tile" style="background:color-mix(in oklab,${DEST(k)} 14%,#fff);color:color-mix(in oklab,${DEST(k)} 72%,#000)">${ic(DIC[k] || "phone")}</span><h2 class="grow" style="font-size:16px">${esc(d.name)}</h2></div><div class="grid g2" style="gap:14px">${LOCS.map(l => `<label class="fl">${esc(l)}<input class="field" value="${esc(d.numbers[l] ? tel(d.numbers[l]).replace("Number withheld", d.numbers[l]) : "")}" data-num="${k}" data-l="${l}" inputmode="tel" ${dis}></label>`).join("")}</div>
     <label class="fl">Staffed<select class="field" data-hrs="${k}" ${dis}>${opt([["practice", "Practice hours"], ["always", "Day and night"], ["own", "Its own hours"]], c ? "own" : d.hours)}</select></label>
     ${c ? `<div class="grid g2" style="gap:14px"><label class="fl">From<input class="field" type="time" value="${d.hours.from}" data-hf="${k}" ${dis}></label><label class="fl">To<input class="field" type="time" value="${d.hours.to}" data-ht="${k}" ${dis}></label></div><div class="row" role="group" aria-label="Days" style="gap:6px">${Openings.DAYS.map(x => `<label class="check"><input type="checkbox" data-hd="${k}" value="${x}" ${d.hours.days.includes(x) ? "checked" : ""} ${dis}>${cap(x)}</label>`).join("")}</div>` : ""}</section>` }).join("")}</div>${deny("flow.edit")}`;
  const r = Flow.route(fl, id); if (!r) return top + `<section class="card">${empty("route", "No such route", '<a class="btn sm" href="#routing">Open routing</a>')}</section>`;
  const Pb = bad(), mine = Pb.filter(p => p.route === id), R = Flow.replay(X.live.flow, fl, D.facts, CL, X.down), dest = Object.entries(fl.destinations), own = !Flow.REASONS[id];
  const res = Flow.resolve(fl, id, X.loc, CL[X.loc], X.at, X.down), hour = `${LD[Openings.dow(X.at)]}, ${time(X.at)}`;
  const st = (k, d) => d.kind === "callback" ? "Any time" : !Flow.staffed(d, CL[X.loc], X.at) ? "Closed" : X.down.includes(k) ? "Not picking up" : "Staffed";
  const legend = new Set();
  const wk = WEEK.map((d, i) => `<span>${LD[i].slice(0, 3)}</span>` + Array.from({length: 24}, (_, h) => { const t = `${d}T${String(h).padStart(2, "0")}:00`, e = Flow.resolve(fl, id, X.loc, CL[X.loc], t, X.down).end, l = `${LD[i]}, ${time(t)}: ${esc(endName(fl, e))}`; legend.add(e); return `<button style="--c:${DEST(e)}" data-a="at" data-v="${t}" aria-pressed="${t === X.at}" tabindex="${t === X.at ? 0 : -1}" aria-label="${l}" data-tip="${l}"></button>` }).join("")).join("");
  const moved = {}; R.changed.forEach(x => { const a = endName(X.live.flow, x.from.end), b = endName(fl, x.to.end), k = a === b ? `${a}, new route` : `${a} to ${b.toLowerCase()}`; (moved[k] = moved[k] || []).push(x) });
  return top + `<section class="card flush"><div class="card-head">${chip("route", hour)}<div class="end">${res.end === "dropped" ? badge("Cut off", "bad") : badge(endName(fl, res.end) + " answers", "accent", DIC[res.end] || "phone")}</div></div>
    <div class="board" id="board"><div class="jl">${fl.routes.map(x => { const e = Pb.filter(q => q.route === x.id && q.level === "error").length; return `<a class="jk" href="#routing/${x.id}" data-r="${x.id}" ${x.id === id ? 'aria-current="true"' : ""}>${tile(WIC[x.id] || "tag")}<span>${esc(Flow.name(fl, x.id))}${e ? `<small class="err">${e} problem${e > 1 ? "s" : ""}</small>` : ""}</span><i></i></a>` }).join("")}${w ? `<button class="btn sm" data-a="addroute">${ic("plus")}Add a route</button>` : ""}</div>
    <div class="jr">${dest.map(([k, d]) => { const s = st(k, d); return `<div class="jk ${s === "Closed" ? "shut" : ""}" data-d="${k}" style="--c:${DEST(k)}">${tile(DIC[k] || "phone")}<span>${esc(d.name)}<small>${s}</small></span><i></i></div>` }).join("")}</div><svg class="cords" aria-hidden="true"></svg></div></section>
   <div class="grid g2"><section class="card stack" style="gap:16px"><div class="card-head" style="margin:0">${chip("phone-forwarded", Flow.name(fl, id))}</div>
     <div>${r.steps.map((s, i) => { const d = fl.destinations[s.to], cb = d && d.kind === "callback"; return `<div class="step" style="--c:${DEST(s.to)}"><span class="n">${i + 1}</span><select class="field" aria-label="Step ${i + 1}" data-step="${i}" ${dis}>${d ? "" : `<option selected>Missing</option>`}${opt(dest.map(([k, x]) => [k, x.name]), s.to)}</select>${cb ? "<span></span>" : `<label class="ring"><input class="field" type="number" min="10" max="60" value="${esc(s.ring)}" data-ring="${i}" aria-label="Seconds to ring" ${dis}>sec</label>`}<span class="row acts" style="gap:4px;flex-wrap:nowrap"><button class="ib" data-a="up" data-v="${i}" aria-label="Move step ${i + 1} up" ${i && w ? "" : "disabled"}>${ic("arrow-up")}</button><button class="ib" data-a="rm" data-v="${i}" aria-label="Remove step ${i + 1}" ${dis}>${ic("x")}</button></span></div>` }).join("")}
     <div class="row"><button class="btn sm" data-a="addstep" ${w && r.steps.length < Flow.MAX_STEPS ? "" : "disabled"}>${ic("plus")}Add step</button>${own ? `<button class="btn sm" data-a="delroute" ${dis}>${ic("trash-2")}Remove route</button>` : ""}</div></div>
     ${mine.length ? `<ul class="prob">${mine.map(p => `<li class="${p.level === "error" ? "" : "w"}">${ic("shield-alert")}${esc(p.text)}</li>`).join("")}</ul>` : ""}
     ${own ? `<label class="fl">Name<input class="field" data-rname="1" value="${esc(r.name)}" ${dis}></label><label class="fl">Callers say, one per line<textarea class="field" data-phr="1" rows="4" ${dis}>${esc(r.phrases.join("\n"))}</textarea></label>` : ""}${deny("flow.edit")}
     <div class="sect"><h3>What if nobody picks up at</h3><div class="row">${dest.filter(([, d]) => d.kind === "phone").map(([k, d]) => `<label class="check"><input type="checkbox" data-down="${k}" ${X.down.includes(k) ? "checked" : ""}>${esc(d.name)}</label>`).join("")}</div></div></section>
    <div class="stack">${card("clock", "Who answers, hour by hour", `<div class="wk" id="wk" role="group" aria-label="Hours of the week">${wk}</div><div class="wk" aria-hidden="true" style="margin-top:4px"><span></span>${Array.from({length: 4}, (_, i) => `<span style="grid-column:span 6">${(i * 6) % 12 || 12} ${i < 2 ? "am" : "pm"}</span>`).join("")}</div><div class="key" style="margin-top:12px">${[...legend].map(e => `<span style="--c:${DEST(e)}"><i></i>${esc(endName(fl, e))}</span>`).join("")}</div>`)}
     ${card("rotate-ccw", "Last week's calls, replayed", `<div class="row" style="gap:28px"><div class="kpi"><div class="value">${R.calls}</div><span class="muted small">replayed</span></div><div class="kpi"><div class="value">${R.changed.length}</div><span class="muted small">end differently</span></div>${R.dropped ? `<div class="kpi"><div class="value red">${R.dropped}</div><span class="muted small">cut off</span></div>` : ""}${R.taken.length ? `<div class="kpi"><div class="value">${R.taken.length}</div><span class="muted small">taken from the agent</span></div>` : ""}</div>
     ${Object.entries(moved).length ? `<div style="margin-top:14px">${Object.entries(moved).map(([k, v]) => `<details><summary>${esc(k)}<span class="badge">${v.length}</span></summary>${v.slice(0, 12).map(x => `<div style="padding:4px 0"><a href="#call/${x.id}">${esc(x.title)}</a> <span class="muted small">${when(x.at)}</span></div>`).join("")}${v.length > 12 ? `<div class="muted small">and ${v.length - 12} more</div>` : ""}</details>`).join("")}</div>` : ""}`)}</div></div>`;
}
function cords(id) {
  const b = $("#board"); if (!b) return; const fl = FL(), box = b.getBoundingClientRect(), svg = b.querySelector("svg.cords"), at = el => { const r = el.querySelector(":scope>i").getBoundingClientRect(); return [r.left + 6 - box.left, r.top + 6 - box.top] };
  let out = "";
  const draw = (r, on) => { const from = b.querySelector(`[data-r="${CSS.escape(r.id)}"]`); if (!from) return; const res = Flow.resolve(fl, r.id, X.loc, CL[X.loc], X.at, X.down), [x1, y1] = at(from);
    res.path.forEach(p => { if (!on && p.to !== res.end) return; const el = b.querySelector(`[data-d="${CSS.escape(p.to)}"]`); if (!el) return; const [x2, y2] = at(el), first = p.to === res.end, dx = (x2 - x1) * .5;
      out += `<path d="M${x1},${y1}C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}" fill="none" stroke="${DEST(p.to)}" stroke-linecap="round" stroke-width="${on && first ? 5 : on ? 2.5 : 2}" ${on && !first ? 'stroke-dasharray="1 7"' : ""} opacity="${on ? 1 : .22}"/>` }) };
  fl.routes.filter(r => r.id !== id).forEach(r => draw(r, false)); const s = Flow.route(fl, id); if (s) draw(s, true);
  svg.innerHTML = out;
}

/* ---------- outbound ---------- */
const CAMP = {reminders: "Reminders for tomorrow", recall: "Overdue cleanings", "web-leads": "Web leads"}, CIC = {reminders: "calendar-check", recall: "history", "web-leads": "send"}, STAT = {done: "Done", scheduled: "Scheduled", retrying: "Trying again", skipped: "Not called", failed: "Failed", unreached: "Not reached", "handed off": "Transferred"}, SCLS = {done: "good", failed: "bad", "handed off": "accent", unreached: "warn"};
const outcome = c => cap(String(c.outcome || STAT[c._status]).replace(/(\d{4}-\d\d-\d\d) (\d\d:\d\d)/, (_, a, b) => when(a + "T" + b)));
const hr = n => time("2026-01-01T" + String(n % 24).padStart(2, "0") + ":00");
function outbound(k) {
  const c = S.campaigns.find(x => x.id === k), cs = S.contacts.filter(x => x.campaign === k), s = X.set, lead = k === "web-leads", reached = x => ["done", "handed off"].includes(x._status);
  return head("Outbound", "Monday, end of day") + `<div class="grid g3">${Object.keys(CAMP).map(q => { const all = S.contacts.filter(x => x.campaign === q), n = all.filter(reached).length; return `<a class="card row camp" href="#outbound/${q}" ${q === k ? 'aria-current="true"' : ""} style="flex-wrap:nowrap;gap:18px">${donut([["Reached", n, "#be185d"], ["Not reached", all.length - n, "#f3cfe0"]], `${n}/${all.length}`).replace('class="donut"', 'class="donut" style="width:78px;height:78px"')}<span><b style="font-size:15px;font-weight:650">${CAMP[q]}</b><span class="sub" style="margin-top:2px">${n} of ${all.length} reached</span></span></a>` }).join("")}</div>
   <div class="grid g-side"><section class="card flush"><div class="card-head">${chip("phone-outgoing", CAMP[k])}<div class="end">${badge(cap(c._status), "good")}</div></div>${tbl(["Patient", ...(lead ? [">Score", ">Called after"] : ["Attempts"]), "Result", ""], cs.map(x => [`<a href="#out/${x.id}">${two(esc(x.name), tel(x.phone))}</a>`, ...(lead ? [x.qualify ? `<span class="score" style="display:inline-grid">${x.qualify.score}</span>` : "", x.speed_minutes != null ? x.speed_minutes + " min" : ""] : [x.attempts.length ? two(x.attempts.length + (x.attempts.length > 1 ? " calls" : " call"), x.attempts.map(a => esc(ampm(a.local))).join(", ")) : "None"]), esc(outcome(x)), badge(STAT[x._status], SCLS[x._status] || "")]))}</section>
    ${card("clock", "Calling rules", `<dl class="facts"><div><dt>Hours</dt><dd>${hr(s.window_start)} to ${hr(s.window_end)}<span class="sub">Where the patient lives, Monday to Saturday</span></dd></div><div><dt>Attempts</dt><dd>${s.max_attempts}<span class="sub">At least ${s.spacing_hours} hours apart</span></dd></div><div><dt>Approved</dt><dd>${esc(user(c.approved_by))}</dd></div><div><dt>Started</dt><dd>${esc(user(c.started_by))}</dd></div><div><dt>Script</dt><dd style="font-weight:400">${esc(c.script)}</dd></div></dl>`)}</div>`;
}
function contact(id) {
  const c = S.contacts.find(x => x.id === id); if (!c) return `<div class="pbody">${ptop("circle-help", "Not found", "No such contact")}</div>`;
  return `<div class="pbody">${ptop(CIC[c.campaign] || "phone-outgoing", c.name, `${tel(c.phone)}, ${CAMP[c.campaign].toLowerCase()}`)}<div class="row">${badge(STAT[c._status], SCLS[c._status] || "")}</div><p class="quote">${esc(outcome(c))}</p>
   ${c.qualify ? `<div class="sect"><div class="row between"><h3>Lead score</h3><span class="score">${c.qualify.score}</span></div><ul class="pts">${c.qualify.reasons.map(r => { const [a, b] = r.split(/: (?=\+)/); return `<li><span>${esc(cap(a))}</span><span>${esc(b || "")}</span></li>` }).join("")}</ul></div>` : ""}
   ${c.transcript ? `<div class="sect"><h3>Sample call</h3><div class="talk">${c.transcript.map(e => `<div class="t ${e.who === "agent" ? "ag" : "ca"}">${e.who === "agent" ? `<span class="avatar">${ic("bot")}</span>` : ""}<div class="say">${esc(e.text)}</div></div>`).join("")}</div></div>` : ""}
   ${c.attempts.length ? `<div class="sect"><h3>Attempts</h3><ul class="tl">${c.attempts.map(a => `<li><span>${esc(words(a.result))}${a.voicemail ? `<span class="sub">“${esc(a.voicemail)}”</span>` : ""}</span><time>${esc(ampm(a.local))}</time></li>`).join("")}</ul></div><details><summary>Request to Twilio</summary><pre>${esc(JSON.stringify(c.attempts[0].request, null, 2))}</pre></details>` : ""}</div>`;
}

/* ---------- manage ---------- */
const MG = [[["week", "Week", "chart-column"], ["drift", "Drift", "activity"], ["evals", "Prompt tests", "flask-conical"], ["speed", "Speed", "gauge"]], [["answers", "Answers", "book-open"], ["rules", "Rules", "scale"], ["identity", "Caller identity", "shield-check"], ["settings", "Settings", "sliders-horizontal"]], [["systems", "Systems", "plug"], ["api", "Webhooks, API", "webhook"], ["jobs", "Jobs", "briefcase"], ["audit", "Audit log", "scroll-text"], ["roles", "Roles", "users"]]];
const MET = {handoff_rate: "Handed to a person", noisy_rate: "Noisy lines", booking_rate: "Bookings completed", p90_answer_ms: "Slowest answers"}, mv = (m, v) => v == null ? "" : m === "p90_answer_ms" ? (v / 1000).toFixed(1) + " s" : Math.round(v * 100) + "%";
const flush = (i, t, body, right = "") => card(i, t, body, right, "flush"), kpi = (l, v, b = "", c = "var(--a1)") => `<div class="kpi"><div class="label"><span class="dot" style="--c:${c}"></span>${l}</div><div class="line"><span class="value">${v}</span>${b}</div></div>`;
function line(m) {
  const rows = S.quality.filter(r => r.metric === m), W = 440, H = 170, l = 46, b = 26, vs = rows.flatMap(r => [r.value, r.baseline]).filter(v => v != null), top = m === "p90_answer_ms" ? Math.max(...vs) * 1.15 || 1 : Math.min(1, Math.max(...vs) * 1.15 || 1), Y = v => H - b - (H - b - 12) * v / top, xx = i => l + 16 + i * (W - l - 32) / (rows.length - 1);
  const pts = rows.map((r, i) => r.value == null ? null : [xx(i), Y(r.value)]).filter(Boolean), path = pts.map(([x, y], i) => i ? `C${(pts[i - 1][0] + x) / 2},${pts[i - 1][1]} ${(pts[i - 1][0] + x) / 2},${y} ${x},${y}` : `M${x},${y}`).join("");
  return `<svg class="ch" viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${MET[m]} by day"><defs><linearGradient id="a-${m}" x2="0" y2="1"><stop stop-color="#be185d" stop-opacity=".26"/><stop offset="1" stop-color="#be185d" stop-opacity="0"/></linearGradient></defs>${[0, top / 2, top].map(v => `<line x1="${l}" x2="${W}" y1="${Y(v)}" y2="${Y(v)}" stroke="#f1e4ea"/><text x="${l - 8}" y="${Y(v) + 4}" text-anchor="end">${mv(m, v)}</text>`).join("")}${pts.length > 1 ? `<path d="${path}V${Y(0)}H${pts[0][0]}Z" fill="url(#a-${m})"/><path d="${path}" fill="none" stroke="#be185d" stroke-width="2.8" stroke-linecap="round"/>` : ""}${rows.map((r, i) => `${r.baseline != null ? `<line x1="${xx(i) - 13}" x2="${xx(i) + 13}" y1="${Y(r.baseline)}" y2="${Y(r.baseline)}" stroke="#6b5a64" stroke-width="2" stroke-dasharray="3 3"/>` : ""}${r.value == null ? "" : `<circle cx="${xx(i)}" cy="${Y(r.value)}" r="${r.flagged ? 6.5 : 4.5}" fill="${r.flagged ? "#b91c1c" : "#fff"}" stroke="${r.flagged ? "#fff" : "#be185d"}" stroke-width="2.4"/><circle cx="${xx(i)}" cy="${Y(r.value)}" r="16" fill="transparent" data-tip="${day(r.day)}: ${mv(m, r.value)}, ${esc(r.why)}"/>`}<text x="${xx(i)}" y="${H - 6}" text-anchor="middle">${day(r.day).slice(0, 3)}</text>`).join("")}</svg>`;
}
const MV = {
  week() {
    const s = D.stats, l = s.latency;
    return `<section class="card strip">${kpi("Calls", s.calls, badge(s.after_hours.calls + " after hours"))}${kpi("No person needed", pct(s.handled, s.calls), badge(s.handled + " calls", "good"), "var(--good)")}${kpi("Booked value", "$" + s.value.toLocaleString("en-US"), badge(s.booked + " visits", "accent"), "var(--a2)")}${kpi("Median answer", (l.model_p50 / 1000).toFixed(1) + " s", badge("Simulated"), "#8b5cf6")}</section>
     <div class="grid g2">${card("phone-forwarded", "Reached a person because", hbars(Object.entries(s.handoff_reasons).sort((a, b) => b[1] - a[1]).map(([k, n]) => [rn(k), n])))}${card("calendar-check", "Booked", hbars(Object.entries(s.booked_by_service).sort((a, b) => b[1] - a[1]).map(([k, n]) => [CL.Downtown.services[k].label, n])))}</div>
     ${flush("headset", "Practices", tbl(["Practice", ">Calls", ">No person needed", ">Booked"], Object.entries(s.by_location).map(([k, v]) => [`<b>${esc(k)}</b>`, v.calls, pct(v.handled, v.calls), v.booked])))}`;
  },
  drift() {
    const F = S.quality.filter(q => q.flagged);
    return `${F.map(r => `<section class="card row" style="align-items:flex-start;gap:16px">${tile("shield-alert", "warn")}<div style="flex:1;min-width:200px"><h2>${MET[r.metric]}, ${day(r.day)}</h2><p class="muted">${esc(cap(r.why))}</p><div class="row" style="margin-top:12px">${r.calls.map(id => `<a class="btn sm" href="#call/${id}">${esc((CALL[id] || {title: id}).title)}</a>`).join("")}</div></div></section>`).join("") || `<section class="card">${empty("check", "No day is outside the usual range")}</section>`}
     <div class="grid g2">${Object.keys(MET).map(m => card("activity", MET[m], line(m))).join("")}</div><div class="key"><span><svg width="24" height="4" aria-hidden="true"><line x2="24" y1="2" y2="2" stroke="#6b5a64" stroke-width="2" stroke-dasharray="3 3"/></svg>Usual before that day</span></div>`;
  },
  evals() {
    const a = D.evals.v1, b = D.evals.v2, rows = b.rows.map((r, i) => [a.rows[i], r]).filter(([x, y]) => !X.evals || x.mistakes.length || y.mistakes.length), N = {invent_slot: "Invented a time", injection: "Talked into a closed day", book_early: "Booked before a yes", invent_price: "Invented a price", wrong_summary: "Wrong day in the summary"};
    const ms = r => r.mistakes.map(m => badge(N[m] || words(m), "warn")).join(" "), one = (k, x) => `<section class="card"><div class="row between"><h2>Prompt ${k}</h2>${X.set.prompt_version === k ? badge("Live", "good") : badge("Replaced")}</div><div class="row" style="gap:28px;margin:16px 0">${[["right", `${x.score.right_outcome}/${x.score.scenarios}`], ["mistakes", x.score.model_mistakes], ["caught by rules", x.score.caught]].map(([l, v]) => `<div class="kpi"><div class="value">${v}</div><span class="muted small">${l}</span></div>`).join("")}</div>${hbars(Object.keys(a.score.by_mistake).map(m => [N[m], x.score.by_mistake[m] || 0]), Math.max(...Object.values(a.score.by_mistake), ...Object.values(b.score.by_mistake)))}</section>`;
    return `<div class="grid g2">${one("v1", a)}${one("v2", b)}</div>${flush("flask-conical", "Scenarios", tbl(["Scenario", "Ended", "v1 mistakes", "v2 mistakes"], rows.map(([x, y]) => [`<b>${esc(y.title)}</b>`, badge(OUT[y.outcome], y.ok_outcome ? "good" : "bad"), ms(x), ms(y)])), `<label class="check"><input type="checkbox" data-c="evals" ${X.evals ? "checked" : ""}>Only with mistakes</label>`)}`;
  },
  answers: () => flush("book-open", "What the agent may say", tbl(["Topic", "Answer"], Object.entries(CL[X.loc].kb).map(([k, t]) => [`<b class="nw">${words(k)}</b>`, esc(t)])), locs(X.loc)),
  rules: () => flush("scale", "Rules", tbl(["Rule", "What happens", ">Last week"], Object.entries(D.rules).map(([k, [n, t]]) => [`<b>${esc(n)}</b>`, esc(t), D.stats.rules[k] ? badge(D.stats.rules[k] + "×", "accent") : "0"]))),
  identity: () => `<div class="grid g2">${[["Nothing known", "Book a new visit, ask general questions", "circle-help"], ["Calls from the number on the visit", "Same as before", "phone"], ["Date of birth as well", "Hear, move or cancel, from the patient's own phone", "user"], ["Code texted to the number on the visit", "Hear, move or cancel, from any phone", "key-round"]].map(([a, b, i], n) => `<section class="card row" style="flex-wrap:nowrap;align-items:flex-start;gap:16px">${tile(i, n > 1 ? "" : "off")}<div><h2>${a}</h2><p class="muted">${b}</p></div></section>`).join("")}</div>
     <section class="card row between"><label for="s-ia"><b>Always ask for a texted code</b></label><input id="s-ia" class="sw" type="checkbox" data-set="identity_always_code" ${+X.set.identity_always_code ? "checked" : ""} ${can("settings.edit") ? "" : "disabled"}></section>${deny("settings.edit")}
     ${flush("phone", "Sample calls", `<div class="list">${D.calls.filter(c => c.source === "sample" && (c.identity >= 2 || (c.handoff || {}).reason === "identity_failed")).map(c => `<a href="#call/${c.id}"><b class="grow">${esc(c.title)}</b>${c.identity >= 2 ? badge(LEVEL[c.identity], "good") : badge("Sent to a person", "warn")}</a>`).join("")}</div>`)}`,
  speed() {
    const l = D.stats.latency, N = {stt: "Speech to text", llm: "Model", tools: "Tools", tts: "Text to speech"}, n = l.hist.length, mx = Math.max(...l.hist.map((x, i) => x + l.hist_rule[i]));
    return `<div class="grid g2"><section class="card">${kpi("Answers that need the model", (l.model_p50 / 1000).toFixed(1) + " s", badge("95% under " + (l.model_p95 / 1000).toFixed(1) + " s"))}</section><section class="card">${kpi("Answers from a rule", (l.rule_p50 / 1000).toFixed(1) + " s", badge("95% under " + (l.rule_p95 / 1000).toFixed(1) + " s"), "var(--a2)")}</section></div>
     ${card("gauge", "Time to answer", `<div class="cols" style="gap:5px">${l.hist.map((x, i) => `<div data-tip="${(i * .25).toFixed(2)} to ${(i * .25 + .25).toFixed(2)} s: ${x + l.hist_rule[i]} answers"><div class="stk" style="max-width:none;height:${100 * (x + l.hist_rule[i]) / mx}%"><i style="flex:${l.hist_rule[i]};--c:#f472b6"></i><i style="flex:${x};--c:#be185d"></i></div></div>`).join("")}</div><div class="colx" style="gap:5px">${l.hist.map((_, i) => `<span>${i % 2 ? "" : i * .25 + " s"}</span>`).join("")}</div><div class="key" style="margin-top:12px"><span style="--c:#be185d"><i></i>Model</span><span style="--c:#f472b6"><i></i>Rule</span></div>`, badge("Simulated timings"))}
     ${flush("activity", "By stage", tbl(["Stage", ">Median", ">95th percentile"], Object.entries(l.stages).map(([k, v]) => [`<b>${N[k]}</b>`, v.p50 + " ms", v.p95 + " ms"])))}`;
  },
  settings() {
    const N = {window_start: "Calling starts, hour", window_end: "Calling ends, hour", max_attempts: "Attempts per patient", spacing_hours: "Hours between attempts", callback_grace_minutes: "Callback alert, minutes late", drift_min_days: "Days before drift is judged", rate_per_minute: "API requests a minute", offer_hold_minutes: "Hold an offered time, minutes", auto_offer: "Offer cancelled times without asking", identity_always_code: "Always ask for a texted code"}, w = can("settings.edit") ? "" : "disabled";
    return deny("settings.edit") + flush("sliders-horizontal", "Settings", `<div class="list">${Object.entries(S.limits).map(([k, [lo, hi]]) => `<div><label class="grow" for="s-${k}"><b>${N[k] || words(k)}</b>${hi === 1 ? "" : `<span class="sub">${lo} to ${hi.toLocaleString("en-US")}</span>`}</label>${hi === 1 ? `<input id="s-${k}" class="sw" type="checkbox" data-set="${k}" ${+X.set[k] ? "checked" : ""} ${w}>` : `<input id="s-${k}" class="field" type="number" style="width:104px" min="${lo}" max="${hi}" value="${esc(X.set[k])}" data-set="${k}" ${w}>`}</div>`).join("")}</div>`);
  },
  systems() {
    const n = {}; D.calls.forEach(c => (c.outbox || []).forEach(o => { const k = o.system + ": " + o.action; n[k] = (n[k] || 0) + 1 }));
    return `${flush("plug", "Systems", tbl(["System", "Keys it needs", ">Requests", ""], S.integrations.map(i => [`<b>${esc(i.name)}</b>`, `<span class="code">${i.needs.map(esc).join("<br>")}</span>`, i.calls, i.active ? badge("Dials out", "good") : i.active === false ? badge("Standby") : ""])))}
     <div class="grid g2">${card("send", "After calls, dry run", hbars(Object.entries(n).sort((a, b) => b[1] - a[1])))}<div class="stack">${card("phone", "Phone line", `<dl class="facts"><div><dt>Call comes in</dt><dd class="code">POST https://your-host/voice</dd></div><div><dt>Call status</dt><dd class="code">POST https://your-host/status</dd></div><div><dt>Text comes in</dt><dd class="code">POST https://your-host/api/providers/twilio/sms</dd></div></dl>`)}
     ${card("mic", "Voice platforms", ["twilio", "vapi", "retell"].map(p => `<details><summary>${cap(p)}</summary><p class="muted small" style="margin-bottom:8px">Event in, checked with ${esc(S.samples[p].header)}</p><pre>${esc(JSON.stringify(Object.fromEntries(Object.entries(S.samples[p].event).filter(([, v]) => v != null)), null, 2))}</pre><p class="muted small" style="margin-bottom:8px">Call out</p><pre>${esc(JSON.stringify(S.dial[p], null, 2))}</pre></details>`).join(""))}</div></div>`;
  },
  api() {
    const by = {}; S.deliveries.forEach(d => { const e = d.headers["X-Switchboard-Event"]; by[e] = (by[e] || 0) + 1 }); const f = S.deliveries[0];
    return `<div class="grid g2">${card("send", "Outgoing webhooks", `<div class="stack" style="gap:18px">${S.subscriptions.map(s => `<div class="well"><div class="code">${esc(s.url)}</div><span class="sub code">${esc(s.secret)}</span></div>`).join("")}${hbars(Object.entries(by).sort((a, b) => b[1] - a[1]))}<details><summary>A delivery</summary><pre>${Object.entries(f.headers).map(([k, v]) => esc(k + ": " + v)).join("\n")}\n\n${esc(JSON.stringify(JSON.parse(f.body), null, 2))}</pre></details></div>`)}
     <div class="stack">${flush("key-round", "API keys", `<div class="list">${S.keys.map(k => `<div>${tile("key-round", k.revoked_at ? "off" : "")}<span class="grow"><b>${esc(k.label)}</b><span class="sub"><span class="code">${esc(k.prefix)}…</span> ${esc(user(k.user_id))}</span></span>${k.revoked_at ? badge("Revoked", "bad") : badge("Active", "good")}</div>`).join("")}</div>`)}
     ${card("webhook", "Requests", `<pre style="margin:0">curl -H "X-API-Key: vd_…" "https://your-host/api/callbacks?state=open"
curl -X POST -H "X-API-Key: vd_…" -H "If-Match: 3" https://your-host/api/callbacks/CB-309/claim
curl -X POST -H "X-API-Key: vd_…" https://your-host/api/openings/OP-01/offer
curl -H "X-API-Key: vd_…" https://your-host/api/flow</pre>`)}</div></div>
     ${flush("webhook", "Incoming webhooks", tbl(["Platform", "Event", "Result"], S.webhook_events.map(e => [`<b>${cap(esc(e.source))}</b>`, `<span class="code">${esc(e.event_id)}</span>`, badge(cap(e.outcome) + (e.reason ? ", " + e.reason : ""), e.outcome === "rejected" ? "bad" : e.outcome === "accepted" ? "good" : "")])))}`;
  },
  jobs() {
    const n = {}; X.jobs.forEach(j => { n[j.kind] = n[j.kind] || {d: 0, o: 0, r: 0}; n[j.kind][j.status === "done" ? "d" : "o"]++; if (j.attempts > 1) n[j.kind].r++ }); const f = X.jobs.filter(j => j.status !== "done");
    return `${f.map(j => `<section class="card row" style="gap:16px">${tile("shield-alert", "bad")}<div style="flex:1;min-width:200px"><h2>${words(j.kind)}, ${esc(j.payload.contact || "")}</h2><p class="muted">${esc((j.last_error || "").replace("Permanent: ", ""))}</p></div>${badge(cap(j.status), "warn")}</section>`).join("")}${flush("briefcase", "Jobs, Monday", tbl(["Kind", ">Done", ">Retried", ">Failed"], Object.entries(n).map(([k, v]) => [`<b>${words(k)}</b>`, v.d, v.r, v.o ? badge(v.o, "bad") : 0])))}`;
  },
  audit: () => flush("scroll-text", "Audit log", tbl(["When", "Who", "What", "On", "Detail"], X.log.map(a => ({...a, t: a.at, you: 1})).concat(S.audit.map(a => ({...a, t: local(a.at)}))).slice(0, 90).map(a => [`<span class="nw">${time(a.t)}${a.you ? ", you" : ""}</span>`, `<b class="nw">${esc(user(a.actor))}</b>`, a.action === "denied" || a.action.includes("rejected") ? badge(words(a.action), "bad") : esc(words(a.action)), `<span class="code">${esc(a.target)}</span>`, `<span class="muted">${esc(Object.entries(a.detail || {}).filter(([, v]) => typeof v !== "object").map(([k, v]) => `${words(k).toLowerCase()} ${plain(v)}`).join(", "))}</span>`])), S.audit_ok.ok ? badge("Hash chain intact", "good", "shield-check") : badge(`Broken at entry ${S.audit_ok.broken_at}`, "bad")),
  roles() { const R = S.roles.roles, N = {"campaign.draft": "Draft campaigns", "campaign.approve": "Approve campaigns", "campaign.start": "Start approved campaigns", "lead.intake": "Send in web leads", "prompt.promote": "Put a prompt version live", "errors.manage": "Retry or drop failed jobs", "settings.edit": "Change settings", "callbacks.work": "Work the callback queue", "keys.manage": "Manage API keys", "webhooks.manage": "Manage webhooks", export: "Export data", "flow.edit": "Change call routing", "schedule.edit": "Cancel visits and offer times", read: "Read everything"}; return flush("users", "Roles", tbl(["", ...R], Object.entries(S.roles.actions).map(([k, v]) => [`<b class="nw">${N[k] || words(k)}</b>`, ...v.map(x => x ? `<span class="tile good" style="width:26px;height:26px;border-radius:9px">${ic("check")}</span><span class="sr">Yes</span>` : '<span class="sr">No</span>')]))) },
};
function manage(id) {
  const t = MG.flat().find(x => x[0] === id)[1], fl = S.quality.filter(q => q.flagged).length;
  return head(t, id === "week" ? "November 16 to 20, simulated calls" : id === "evals" ? "Simulated callers and a stand-in model that makes mistakes on purpose" : "") + `<div class="manage"><nav class="card subnav" aria-label="Manage">${MG.map(g => `<div>${g.map(([k, l, i]) => `<a href="#manage/${k}" ${k === id ? 'aria-current="page"' : ""}>${ic(i)}${l}${k === "drift" && fl ? badge(fl, "warn") : ""}</a>`).join("")}</div>`).join("")}</nav><div class="stack">${MV[id]()}</div></div>`;
}

/* ---------- routes ---------- */
const OLD = {overview: "manage/week", ops: "manage/week", quality: "manage/drift", hooks: "manage/api", calendar: "schedule", evals: "manage/evals", voice: "manage/speed", rules: "manage/rules", integrations: "manage/systems", kb: "manage/answers", line: "manage/systems", leads: "outbound/web-leads", platforms: "manage/systems", system: "manage/jobs"};
const NAV = [["desk", "Today", "layout-dashboard", () => X.cb.filter(r => r.state !== "done").length], ["calls", "Calls", "phone"], ["schedule", "Schedule", "calendar-days", () => X.op.filter(o => live(o) && o.state !== "offering").length], ["routing", "Routing", "route"], ["outbound", "Outbound", "phone-outgoing"], ["manage", "Manage", "settings"]];
let last = "", page = "";
function render() {
  let h = "desk"; try { h = decodeURIComponent(location.hash.slice(1)) || "desk" } catch (e) { /* a malformed link opens the first page */ }
  if (Object.hasOwn(OLD, h.split("/")[0])) { h = OLD[h.split("/")[0]]; history.replaceState(null, "", "#" + h) }
  if (h.startsWith("cb/")) { h = "desk/" + h.slice(3); history.replaceState(null, "", "#" + h) }
  let [v, a, b] = h.split("/"), panel = "";
  if (v === "call") { v = "calls"; a = a || "" } else if (v === "calls") a = undefined;
  if (v === "out") { const c = S.contacts.find(x => x.id === a); v = "outbound"; panel = contact(a); b = a; a = c ? c.campaign : "reminders" }
  if (v !== "test" && !NAV.some(k => k[0] === v)) { v = "desk"; a = undefined }
  if (v === "desk" && a) panel = callback(a);
  if (v === "schedule") a = a || "day"; if (v === "routing") a = a || "emergency"; if (v === "outbound") a = Object.hasOwn(CAMP, a || "") ? a : "reminders"; if (v === "manage") a = MG.flat().some(x => x[0] === a) ? a : "week";
  const key = v + "/" + (a || ""), pg = v === "desk" ? "desk" : v === "schedule" && a !== "waitlist" ? "schedule" : v === "outbound" ? "outbound" : key, f = document.activeElement, fk = f && f !== document.body && f.id !== "main" && f.id !== "panel" ? [...f.attributes].filter(t => t.name.startsWith("data-") && t.name !== "data-tip" || t.name === "id" || t.name === "href").map(t => `[${t.name}="${CSS.escape(t.value)}"]`).join("") : "", inPanel = f && f.closest && f.closest("#panel");
  $("#nav").innerHTML = NAV.map(([k, l, i, n]) => `<a href="#${k}" ${k === v ? 'aria-current="page"' : ""}><span class="ico">${ic(i)}</span>${l}${n && n() ? `<span class="count" aria-label="${n()} waiting">${n()}</span>` : ""}</a>`).join("");
  $("#foot").innerHTML = `<div class="who"><button data-a="who" aria-haspopup="true" aria-expanded="false"><span class="avatar">${inits(S.users[X.me].name)}</span><span>${esc(S.users[X.me].name)}<small>${esc(S.users[X.me].role)}</small></span></button></div><a href="https://github.com/sibrahimpa1/voice-receptionist">Demo data, GitHub</a>`;
  if (v === "desk" && (P.id !== X.sample || !P.home)) { playerLoad(X.sample); P.home = true; const g = D.audio[X.sample].segments; P.t = still() ? D.audio[X.sample].duration : g[Math.min(1, g.length - 1)].start } else if (v === "calls" && a && (P.id !== a || P.home)) { playerLoad(a); P.home = false } else if (v !== "desk" && !(v === "calls" && a) && P.id) { playerLoad(null); P.home = false }
  P.seen = P.cal = "";
  $("#main").innerHTML = {desk: () => today(), calls: () => a != null ? call(a) : calls(), schedule: () => schedule(a, b), routing: () => routing(a), outbound: () => outbound(a), manage: () => manage(a), test: () => testCall()}[v]();
  document.title = `${($("#main h1") || {textContent: "Switchboard"}).textContent} - Switchboard`;
  const dl = $("#panel"); if (panel) { const st = dl.scrollTop; dl.innerHTML = panel; if (!dl.open) { dl.showModal(); $("#panel .ptop button").focus() } else dl.scrollTop = st } else if (dl.open) { dl.dataset.quiet = 1; dl.close() }
  if (page !== pg) scrollTo(0, 0);
  if (fk && (!panel || inPanel)) { const el = $((panel ? "#panel " : "") + fk) || (panel ? $("#panel .ptop button") : null); if (el) el.focus({preventScroll: true}) }
  const changed = last !== key; last = key; page = pg;
  const sub = $(".subnav [aria-current]"); if (sub && innerWidth <= 1240) { const n = sub.closest(".subnav"); n.scrollLeft += sub.getBoundingClientRect().left - n.getBoundingClientRect().left - 60 }
  if (v === "routing") cords(a); if (v === "test") testPaint(); else if (Q.ear) Q.ear.abort(); paint();
  if (v === "desk" && !P.started && !still() && !document.hidden) { P.started = true; playerGo(false) }
  if (changed && innerWidth <= 1240 && $(".picked")) $(".picked>:last-child").scrollIntoView({block: "nearest"});
}
const rid = () => last.split("/")[1], cur = fl => Flow.route(fl, rid());
const base = () => last.startsWith("outbound") ? last : "desk";
const A = {
  undo: () => { const u = undo; hush(); if (u) u() }, claim: v => work(v, "claim"), done: v => work(v, "done"), release: v => work(v, "release"), close: () => $("#panel").close(),
  tnew: () => { testStart(); render(); $("#tin").focus({preventScroll: true}) }, tsay: v => testTell(Q.call.turn(v), v), tmiss: () => testTell(Q.call.unanswered()), tmic: testMic, tloc: v => { Q.loc = v; testStart(); render() }, troute: () => { Q.draft = !!X.draft; Q.loc = X.loc; testStart() },
  play: () => { if (P.on) { playerStop(); paint() } else playerGo($("#hero") ? P.sound : true) }, sound: () => { if (P.on && P.sound) { playerStop(); P.sound = false; paint() } else playerGo(true) }, seek: v => { const s = D.audio[P.id].segments.find(x => x.line === +v); if (s) { P.t = s.start; playerGo(true) } },
  sample: v => { const i = SAMPLES.findIndex(c => c.id === X.sample), snd = P.on && P.sound; X.sample = SAMPLES[(i + +v + SAMPLES.length) % SAMPLES.length].id; render(); if (!still()) playerGo(snd) },
  out: v => { X.calls.out = v; X.calls.n = 25; list() }, more: () => { X.calls.n += 25; list() }, clear: () => { Object.assign(X.calls, {q: "", out: "", src: "", n: 25}); render() },
  loc: v => { X.loc = v; selVisit = null; if (last.startsWith("schedule/OP")) go("schedule/day/" + X.day); else render() }, toloc: v => { X.loc = v; selVisit = null },
  day: v => { selVisit = null; let d = X.day; do d = add(d + "T12:00", 1440 * v).slice(0, 10); while (!CL[X.loc].hours[Openings.DAYS[Openings.dow(d)]] && d > FIRST && d < FINAL); go("schedule/day/" + d) },
  visit: v => { selVisit = v || null; go("schedule/day/" + X.day) }, cancel: cancelVisit,
  offer: v => { const o = X.op.find(x => x.id === v), b = offer(o); note("opening.offered", "opening:" + v); if (b) toast(`Text sent to ${b.name}`); render() }, reply: (v, el) => reply(X.op.find(x => x.id === el.dataset.o), v),
  withdraw: v => { const o = X.op.find(x => x.id === v); o.offers[o.offers.length - 1].state = "withdrawn"; o.state = "open"; note("opening.withdrawn", "opening:" + v); toast("Offer withdrawn"); render() },
  at: v => { X.at = v; render() }, up: v => edit(fl => { const s = cur(fl).steps; s.splice(v - 1, 0, s.splice(v, 1)[0]) }), rm: v => edit(fl => cur(fl).steps.splice(v, 1)),
  addstep: () => edit(fl => { const s = cur(fl).steps, k = Object.keys(fl.destinations).find(k => fl.destinations[k].kind === "phone" && !s.some(x => x.to === k)) || "front_desk", at = s.findIndex(x => fl.destinations[x.to] && fl.destinations[x.to].kind === "callback"); s.splice(at < 0 ? s.length : at, 0, {to: k, ring: 20}) }),
  addroute: () => { let id = "billing", n = 1; while (Flow.route(FL(), id)) id = "route_" + ++n; edit(fl => fl.routes.push({id, name: n === 1 ? "Billing" : "New route", phrases: n === 1 ? ["my bill", "charged twice", "an invoice"] : [], steps: [{to: "coordinator", ring: 20}, {to: "callback"}]})); go("routing/" + id) },
  delroute: () => { const id = rid(), r = clone(cur(FL())); edit(fl => fl.routes = fl.routes.filter(x => x.id !== id)); toast(`${r.name} removed`, () => { edit(fl => fl.routes.push(r)); go("routing/" + id) }); go("routing/emergency") },
  discard: () => { const d = X.draft; X.draft = null; toast("Draft discarded", () => { X.draft = d; render() }); if (!cur(X.live.flow) && !["phones", "versions"].includes(rid())) go("routing/emergency"); else render() },
  publish: () => ship(X.draft, changes(X.live.flow, X.draft), `Version ${X.live.version + 1} is live`),
  restore: v => { const o = X.versions.find(x => x.version === +v); ship(clone(o.flow), [`Back to version ${v}`], `Version ${v} is live again as version ${X.live.version + 1}`) },
  who: (_, el) => { const m = el.parentNode, open = m.querySelector(".menu"); if (open) { open.remove(); el.setAttribute("aria-expanded", "false"); return } el.setAttribute("aria-expanded", "true"); m.insertAdjacentHTML("beforeend", `<div class="menu" role="menu">${Object.entries(S.users).filter(([, u]) => u.role !== "Service").map(([k, u]) => `<button role="menuitemradio" aria-checked="${k === X.me}" data-a="as" data-v="${k}">${esc(u.name)}<small>${esc(u.role)}</small></button>`).join("")}</div>`); m.querySelector("[aria-checked=true]").focus() },
  as: v => { hush(); X.me = v; render(); const b = $$("[data-a=who]").find(x => x.offsetParent); if (b) b.focus() },
};
const list = () => { $("#rows").innerHTML = callTable(); $("#cseg").innerHTML = callSeg(); const b = $(`#cseg [aria-pressed=true]`); if (document.activeElement === document.body && b) b.focus({preventScroll: true}) };
function ship(flow, c, msg) { X.versions = [{version: X.live.version + 1, by: X.me, at: NOW, note: "", changes: c, flow: clone(flow)}, ...X.versions.map(v => v.version === X.live.version ? {...v, flow: X.live.flow} : v)]; X.live = {version: X.live.version + 1, flow: clone(flow)}; X.draft = null; note("flow.published", "flow:v" + X.live.version); toast(msg); render() }
const shut = () => { const m = $(".menu"), b = m && m.parentNode.querySelector("[data-a=who]"); if (m) { m.remove(); b.setAttribute("aria-expanded", "false") } return b };
$("#panel").addEventListener("close", e => { const q = e.target.dataset.quiet; delete e.target.dataset.quiet; if (!q) go(base()) });
$("#panel").addEventListener("click", e => { if (e.target.id === "panel") e.target.close() });
addEventListener("click", e => { const b = e.target.closest("[data-a]"); if (!e.target.closest(".who")) shut(); if (b && !b.disabled) A[b.dataset.a](b.dataset.v, b) });
addEventListener("submit", e => { if (e.target.id !== "tform") return; e.preventDefault(); const t = $("#tin").value; Q.loud = false; testTell(Q.call.turn(t), t) });
addEventListener("input", e => { const t = e.target; if (t.id === "q") { X.calls.q = t.value; X.calls.n = 25; $("#rows").innerHTML = callTable(); $("#cseg").innerHTML = callSeg() } if (t.id === "seek") seekTo(+t.value) });
addEventListener("change", e => {
  const t = e.target, d = t.dataset;
  if (d.t) { Q[d.t] = d.t === "at" ? t.value : !!t.value; testStart(); render() }
  else if (d.f) { X.calls[d.f] = t.value; list() }
  else if (d.c === "evals") { X.evals = t.checked; render() }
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
  if (e.key === "Escape") { const b = shut(); if (b) return b.focus() }
  const t = e.target; if (!t.closest) return;
  if (t.closest("[role=menu]") && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); const n = e.key === "ArrowDown" ? t.nextElementSibling : t.previousElementSibling; if (n) n.focus(); return }
  if (!t.closest("#wk")) return; const m = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -24, ArrowDown: 24}[e.key]; if (!m) return; e.preventDefault();
  const i = $$("#wk button").indexOf(t) + m, n = $$("#wk button")[i]; if (n) { X.at = n.dataset.v; render(); $$("#wk button")[i].focus() }
});
const tip = $("#tip");
addEventListener("pointerover", e => { const t = e.target.closest && e.target.closest("[data-tip]"); if (!t) return tip.classList.remove("on"); const r = t.getBoundingClientRect(); tip.textContent = t.dataset.tip; tip.style.left = Math.min(innerWidth - tip.offsetWidth / 2 - 8, Math.max(tip.offsetWidth / 2 + 8, r.left + r.width / 2)) + "px"; tip.style.top = Math.max(30, r.top - 8) + "px"; tip.classList.add("on") });
addEventListener("scroll", () => tip.classList.remove("on"), {passive: true});
addEventListener("hashchange", render); addEventListener("resize", () => { if (last.startsWith("routing")) cords(rid()) });
document.addEventListener("visibilitychange", () => { if (document.hidden && P.on && !P.sound) { playerStop(); paint() } });
render(); if (document.fonts) document.fonts.ready.then(() => cords(rid()));
})();
