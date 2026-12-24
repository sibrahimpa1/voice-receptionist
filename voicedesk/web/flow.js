/* The call-flow rules from voicedesk/flow.py, for the editor. tests/test_flow.py runs both on the same cases. */
const Flow = (() => {
  const REASONS = {emergency: "Emergency", asked_for_person: "Asks for a person", upset_caller: "Upset caller", spanish_caller: "Speaks Spanish",
    identity_failed: "Identity not confirmed", agent_unavailable: "Agent can't answer", silence: "Line goes silent"};
  const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], RING = [10, 60], WAIT = 45, MAX_STEPS = 5;
  const route = (fl, id) => fl.routes.find(r => r.id === id) || null;
  const name = (fl, id) => REASONS[id] || (route(fl, id) || {}).name || id;
  const words = t => " " + (t || "").toLowerCase().replace(/\u2019/g, "'").replace(/[^a-z0-9áéíóúñü']+/g, " ").trim() + " ";
  const phoneOk = p => { let d = (p || "").replace(/\D/g, ""); if (d.length === 11 && d[0] === "1") d = d.slice(1); return d.length === 10 && !"01".includes(d[0]) };
  function match(fl, text) {
    const t = words(text);
    for (const r of fl.routes) for (const p of r.phrases || []) if (words(p).trim() && t.includes(words(p))) return r.id;
    return null;
  }
  function staffed(d, clinic, at) { // at: "2026-11-23T09:50", the practice's local time
    if (d.kind !== "phone" || d.hours === "always") return true;
    if (clinic.holidays.includes(at.slice(0, 10))) return false;
    const day = DAYS[(new Date(at.slice(0, 10) + "T00:00:00Z").getUTCDay() + 6) % 7], now = at.slice(11, 16), h = d.hours;
    if (h === "practice") return !!clinic.hours[day] && clinic.hours[day][0] <= now && now < clinic.hours[day][1];
    return h.days.includes(day) && h.from <= now && now < h.to;
  }
  function resolve(fl, reason, location, clinic, at, down = []) {
    const path = []; let end = null;
    for (const s of (route(fl, reason) || {steps: []}).steps) {
      const d = fl.destinations[s.to];
      if (!d) continue;
      if (d.kind === "callback") { path.push({to: s.to, state: "callback"}); end = "callback"; break }
      const state = !staffed(d, clinic, at) ? "closed" : down.includes(s.to) ? "no_answer" : "rings";
      path.push({to: s.to, state, ring: s.ring, number: d.numbers[location] || null});
      if (state === "rings" && end === null) end = s.to;
    }
    // the first phone that picks up wins; a callback only counts when nobody did
    const first = path.find(p => p.state === "rings");
    return {path, end: first ? first.to : end || "dropped"};
  }
  function problems(fl, locations, emergency = []) {
    const out = [], D = fl.destinations, add = (level, code, route, text, step = null) => out.push({level, code, route, step, text});
    for (const id in REASONS) if (!route(fl, id)) add("error", "missing_route", id, `${REASONS[id]} has no route`);
    fl.routes.forEach((r, k) => {
      const seen = new Set(); let ended = false;
      if (!r.steps.length) { add("error", "dead_end", r.id, "Nothing happens to these callers"); return }
      if (r.steps.length > MAX_STEPS) add("error", "too_long", r.id, `More than ${MAX_STEPS} steps`);
      r.steps.forEach((s, i) => {
        const d = D[s.to];
        if (!d) { add("error", "unknown_destination", r.id, "Goes to a destination that no longer exists", i); return }
        if (ended) { add("error", "unreachable", r.id, `${d.name} is never reached: the call ends before it`, i); return }
        if (seen.has(s.to)) add("error", "repeated", r.id, `${d.name} rings twice`, i);
        seen.add(s.to);
        if (d.kind === "callback") { ended = true; return }
        if (!(s.ring >= RING[0] && s.ring <= RING[1])) add("error", "ring", r.id, `${d.name} must ring ${RING[0]} to ${RING[1]} seconds`, i);
        for (const loc of locations) if (!phoneOk(d.numbers[loc])) add("error", "number", r.id, `${d.name} has no valid number for ${loc}`, i);
      });
      if (!ended) add("error", "dead_end", r.id, "If nobody picks up, the caller is cut off. End with a callback", r.steps.length - 1);
      if (r.id === "emergency") {
        let waited = 0, reached = false;
        for (const s of r.steps) {
          const d = D[s.to];
          if (d && d.kind === "phone") { if (d.hours === "always") { reached = true; break } waited += s.ring } else if (d) break;
        }
        if (!reached) add("error", "emergency_unstaffed", r.id, "An emergency must reach a phone that is staffed day and night");
        else if (waited > WAIT) add("error", "emergency_wait", r.id, `An emergency waits ${waited} seconds before the phone that is always staffed; the limit is ${WAIT}`);
      }
      if (!REASONS[r.id]) {
        if (!r.phrases.length) add("error", "no_phrases", r.id, "No phrases, so no caller takes this route");
        const earlier = new Set(fl.routes.slice(0, k).flatMap(q => (q.phrases || []).map(words)));
        for (const p of r.phrases) {
          if (words(p).trim().length < 3) add("error", "short_phrase", r.id, `“${p}” is too short to match safely`);
          else if (earlier.has(words(p))) add("warning", "shadowed", r.id, `“${p}” is already caught by an earlier route`);
          else if (emergency.some(x => new RegExp(x).test(p.toLowerCase()))) add("warning", "emergency_first", r.id, `“${p}” is an emergency: those callers go to the emergency route`);
        }
      }
    });
    return out;
  }
  function reach(fl, reason, clinic) {
    const plain = Object.assign({}, clinic, {holidays: []}); let n = 0;
    for (let h = 0; h < 336; h++) {
      const at = new Date(Date.UTC(2026, 0, 5) + h * 18e5).toISOString().slice(0, 16);
      if (!["callback", "dropped"].includes(resolve(fl, reason, "", plain, at).end)) n++;
    }
    return Math.floor(n / 2);
  }
  function reasonOf(fl, f) {
    const own = REASONS[f.reason] ? f.reason : null, last = f.turn != null ? f.turn : f.said.length - 1;
    for (let i = 0; i <= last && i < f.said.length; i++) {
      if (i === f.turn && (own === "emergency" || own === "spanish_caller")) break;
      const m = match(fl, f.said[i]);
      if (m) return m;
    }
    return own;
  }
  function replay(live, draft, calls, clinics, down = []) {
    const changed = [], before = {}, after = {}, taken = []; let routed = 0;
    for (const f of calls) {
      const c = clinics[f.location], a = reasonOf(live, f), b = reasonOf(draft, f);
      const ea = a ? resolve(live, a, f.location, c, f.at).end : "agent", eb = b ? resolve(draft, b, f.location, c, f.at, down).end : "agent";
      if (b) routed++;
      before[ea] = (before[ea] || 0) + 1; after[eb] = (after[eb] || 0) + 1;
      if (a !== b || ea !== eb) {
        changed.push({id: f.id, at: f.at, location: f.location, title: f.title, from: {reason: a, end: ea}, to: {reason: b, end: eb}});
        if (!a) taken.push(f.id);
      }
    }
    return {calls: calls.length, routed, changed, before, after, taken, dropped: changed.filter(x => x.to.end === "dropped").length};
  }
  return {REASONS, DAYS, RING, MAX_STEPS, route, name, words, match, staffed, resolve, problems, reach, reasonOf, replay};
})();
if (typeof module !== "undefined") module.exports = Flow;
