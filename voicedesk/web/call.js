/* A test call in the browser: voicedesk/agent.py, identity.py and rehearsal.py for typed calls. tests/test_rehearsal.py runs both on
   the same conversations. The words that trigger a rule come from guard.py (RULES), so there is one list. */
const TestCall = (() => {
  const {T, S, DAYS, LONG} = Openings, MON = "january february march april may june july august september october november december".split(" ");
  // Python's \b and \w know accented letters, JavaScript's don't
  const W = "[\\p{L}\\p{N}_]", tr = p => p.replace(/\\b/g, `(?:(?<=${W})(?!${W})|(?<!${W})(?=${W}))`).replace(/\\W/g, "[^\\p{L}\\p{N}_]").replace(/\\w/g, W);
  const cache = {}, R = (p, f = "u") => cache[f + p] || (cache[f + p] = new RegExp(tr(p), f)), has = (p, t) => R(p).test(t);
  const plain = t => (t || "").replace(/[\u2019\u2018]/g, "'").replace(/\s+/g, " "), cap = w => w[0].toUpperCase() + w.slice(1), pad = n => String(n).padStart(2, "0");
  const date = m => S(m).slice(0, 10), dow = m => (new Date(m * 6e4).getUTCDay() + 6) % 7, midnight = m => T(date(m) + "T00:00"), hhmm = s => T("1970-01-01T" + s);
  const normPhone = raw => { let d = (raw || "").replace(/\D/g, ""); if (d.length === 11 && d[0] === "1") d = d.slice(1); return d.length !== 10 || "01".includes(d[0]) ? null : "+1" + d };
  const spell = p => { const d = p.slice(-10); return `${d.slice(0, 3)}-${d.slice(3, 6)}-${d.slice(6)}` };
  const sayTime = s => { const [h, m] = s.slice(11).split(":").map(Number); return `${LONG[dow(T(s))]}, ${cap(MON[+s.slice(5, 7) - 1])} ${+s.slice(8, 10)} at ${h % 12 || 12}${m ? ":" + pad(m) : ""} ${h < 12 ? "am" : "pm"}` };

  /* ---------- the calendar ---------- */
  class Clinic {
    constructor(data, bookings, now, holds = []) { this.data = data; this.bookings = bookings; this.now = T(now); this.holds = holds }
    busy(provider, start, minutes, ignore) {
      const buf = this.data.buffer_minutes, end = start + minutes;
      return this.bookings.some(b => { if (b.provider !== provider || b.id === ignore || b.cancelled) return false; const s = T(b.start), e = s + this.data.services[b.service].minutes; return start < e + buf && s < end + buf })
        || this.holds.some(h => { const s = T(h.start); return h.provider === provider && h.id !== ignore && T(h.until) > this.now && start < s + h.minutes + buf && s < end + buf });
    }
    free(service, provider, start, ignore) {
      const d = this.data, svc = d.services[service], day = DAYS[dow(start)], h = d.hours[day], at = start - midnight(start);
      return !d.holidays.includes(date(start)) && !!h && d.providers[provider].days.includes(day) && at >= hhmm(h[0]) && at + svc.minutes <= hhmm(h[1])
        && start >= this.now + d.min_lead_hours * 60 && !this.busy(provider, start, svc.minutes, ignore);
    }
    slots(service, after = null, part = null, ignore = null, n = 3) {
      let t = Math.max(after == null ? this.now : after, this.now); t = t % 60 ? t - t % 60 + 30 : t;
      const out = [];
      for (let i = 0; i < 14 * 48 && out.length < n; i++) {
        t += 30; const h = Math.floor((t - midnight(t)) / 60);
        if (part === "morning" && h >= 12 || part === "afternoon" && h < 12) continue;
        const p = this.data.services[service].providers.find(p => this.free(service, p, t, ignore));
        if (p) out.push({start: S(t), provider: p});
      }
      return out;
    }
    book(service, provider, start, patient, phone) {
      if (!this.free(service, provider, T(start))) return null;
      const b = {id: "B-" + (Math.max(7000, ...this.bookings.map(x => +x.id.split("-")[1])) + 1), patient, phone, service, provider, start};
      this.bookings.push(b); return b;
    }
    move(b, provider, start) { if (!this.free(b.service, provider, T(start), b.id)) return null; b.provider = provider; b.start = start; return b }
    open() { const h = this.data.hours[DAYS[dow(this.now)]], t = this.now - midnight(this.now); return !this.data.holidays.includes(date(this.now)) && !!h && hhmm(h[0]) <= t && t < hhmm(h[1]) }
    nextOpen() {
      for (let i = 0; i < 60; i++) { const d = midnight(this.now) + i * 1440, h = this.data.hours[DAYS[dow(d)]]; if (h && !this.data.holidays.includes(date(d)) && d + hhmm(h[0]) > this.now) return d + hhmm(h[0]) }
      return this.now + 1440;
    }
    find(phone, dob) {
      const up = this.bookings.filter(b => b.phone === phone && T(b.start) > this.now && !b.cancelled), exact = up.filter(b => b.dob === dob);
      return (exact.length ? exact : up.filter(b => !b.dob)).sort((a, b) => a.start < b.start ? -1 : 1)[0] || null;
    }
    kb(s) { return this.data.kb[s] || "" }
    who(p) { return this.data.providers[p].name }
    label(s) { return this.data.services[s].label }
  }

  /* ---------- dates of birth and codes ---------- */
  const UNITS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(" ");
  const TENS = Object.fromEntries("twenty thirty forty fifty sixty seventy eighty ninety".split(" ").map((w, i) => [w, 20 + 10 * i]));
  const ORD = {first: 1, second: 2, third: 3, fifth: 5, eighth: 8, ninth: 9, twelfth: 12, twentieth: 20, thirtieth: 30};
  function numbers(text) {
    const out = []; let ten = false;
    for (const w of text.toLowerCase().replace(R("(\\d)(st|nd|rd|th)\\b", "gu"), "$1").match(/[a-z]+|\d+/g) || []) {
      let n = UNITS.includes(w) ? UNITS.indexOf(w) : Object.hasOwn(TENS, w) ? TENS[w] : Object.hasOwn(ORD, w) ? ORD[w] : null;
      if (n === null && w.endsWith("th") && UNITS.includes(w.slice(0, -2))) n = UNITS.indexOf(w.slice(0, -2));
      if (w === "oh") continue;
      if (n === null) out.push(w); else if (ten && n > 0 && n < 10) out.push(String(+out.pop() + n)); else out.push(String(n));
      ten = Object.hasOwn(TENS, w);
    }
    return out.join(" ").replace(/\b2 thousand (?:and )?(\d{1,2})\b/g, (_, y) => String(2000 + +y)).replace(/\b2 thousand\b/g, "2000");
  }
  function parseDob(text, now) {
    const t = numbers(text || ""), Y = "(\\d{4}|\\d{2} \\d{1,2}|\\d{2})\\b"; let m, day, mon, year;
    if ((m = t.match(new RegExp(`\\b(${MON.join("|")}|${MON.map(x => x.slice(0, 3)).join("|")})\\b (?:the )?(\\d{1,2}) (?:of )?${Y}`)))) { mon = MON.findIndex(k => k.startsWith(m[1])) + 1; day = +m[2]; year = m[3] }
    else if ((m = t.match(new RegExp(`\\b(\\d{1,2}) (?:of )?(${MON.join("|")}) ${Y}`)))) { day = +m[1]; mon = MON.indexOf(m[2]) + 1; year = m[3] }
    else if ((m = t.match(/\b(\d{1,2}) (\d{1,2}) (\d{4}|\d{2} \d{2}|\d{2})\b/) || t.match(/\b(\d{2})(\d{2})(\d{4})\b/))) { mon = +m[1]; day = +m[2]; year = m[3] }
    else return null;
    if (year.includes(" ")) { const [a, b] = year.split(" "); year = a === "19" || a === "20" ? a + pad(+b) : "" }
    if (year.length === 2) year = (+year <= +date(now).slice(2, 4) ? "20" : "19") + year;
    if (year.length !== 4 || mon < 1 || mon > 12 || day < 1 || day > new Date(Date.UTC(+year, mon, 0)).getUTCDate()) return null;
    const d = `${year}-${pad(mon)}-${pad(day)}`; return d >= "1900-01-01" && d <= date(now) ? d : null;
  }
  const parseCode = text => { const d = ((text || "").toLowerCase().match(/[a-z]+|\d+/g) || []).map(w => UNITS.indexOf(w) >= 0 && UNITS.indexOf(w) < 10 ? UNITS.indexOf(w) : w === "oh" ? 0 : w).join("").replace(/\D/g, ""); return d.length === 6 ? d : null };

  /* ---------- the model's stand-in ---------- */
  const PHONE = /\+?\d[\d\s().-]{5,}\d/, CLOCK = "\\b(\\d{1,2})(?::(\\d\\d))?\\s*(am|pm|a\\.m|p\\.m)\\b|\\b(\\d{1,2}):(\\d\\d)\\b|\\bat (\\d{1,2})\\b";
  const SERVICES = [["whitening", "whiten"], ["filling", "\\bfilling|\\bcavity|\\bcavities"], ["cleaning", "\\bclean|\\bcheck-?\\s?up|\\bhygien"], ["new_patient", "\\bnew patient|\\bfirst visit|\\bnew here|\\bi'?m new\\b|\\bx-?rays?\\b|\\bexam"]];
  const SECTIONS = [["prices", "\\bhow much|\\bcosts?\\b|\\bprices?\\b"], ["cancellation", "\\bpolicy\\b|\\blate fee\\b|\\bcancellation"], ["hours", "\\bhours\\b|\\bwhat time (do|are)|\\bare you open|\\bopen on\\b|\\bwhen do you (open|close)"],
    ["location", "\\bwhere\\b|\\bparking\\b|\\baddress\\b|\\bdirections\\b"], ["insurance", "\\binsurance\\b|\\bdelta\\b|\\bcigna\\b|\\baetna\\b|\\bmetlife\\b|\\bmedicaid\\b"], ["new_patients", "\\bbring\\b"]];
  const BYE = "\\b(bye|goodbye|that'?s all|that is all|that'?s it|nothing else|no,? thanks|no,? thank you|i'?m done)\\b", THANKS = "^\\W*((ok|okay|great|perfect|thanks|thank you|cool|lovely|so much|very much|bye)\\W*)+$";
  const OTHER = "\\b(later|another|different|other|else|none|neither|instead|earlier|sooner)\\b", MOVE = "\\b(move|reschedule|change|switch|push)\\b|\\bwhen is (my|our)\\b";
  const PICKS = [[2, "second|two|2"], [3, "third|three|3"], [-1, "last"], [1, "first|one|1"]];
  const LEAD = "\\b(?:my name is|my name'?s|the name is|name is)\\s+(.+)", MAYBE = "^\\W*(?:(?:yes|sure|ok|okay|hi),?\\s+)?(?:this is|i'?m|i am|it'?s|it is)\\s+(.+)";
  const SKIP = new Set("yes sure ok okay hi hello um uh please thanks name".split(" "));
  const NOT = new Set("calling looking new need want here book not sorry for a an the what how when where you my is do can could that this i it no one time to in on at with your number phone and or".split(" "));
  const isYes = t => has(RULES.yes, plain(t).toLowerCase()) && !has(RULES.no, plain(t).toLowerCase().replace(R(RULES.no_but_fine, "gu"), " ")), isNo = t => has(RULES.plain_no, plain(t).toLowerCase().replace(R(RULES.no_but_fine, "gu"), " "));
  function takeName(caller, asked) {
    const text = plain(caller).replace(/[+\d][\d\s().-]*/g, " "), m = text.match(R(LEAD, "iu")) || (asked ? text.match(R(MAYBE, "iu")) : null);
    if (!m && (!asked || text.includes("?"))) return null;
    const parts = (m ? m[1] : text).replace(/^[ ,.;!]+|[ ,.;!]+$/g, "").split(/[,.;!?]| and /).map(p => (p.match(/\p{L}+(?:['-]\p{L}+)*/gu) || []).filter(x => !SKIP.has(x.toLowerCase()))), words = parts.find(w => w.length) || [];
    return words.length < 1 || words.length > 4 || words.some(w => NOT.has(w.toLowerCase())) ? null : words.map(cap).join(" ");
  }
  function wishes(t, now) {
    const part = t.includes("morning") ? "morning" : has("\\b(afternoon|evening|after work)\\b", t) ? "afternoon" : null, today = midnight(now), wd = dow(now), i = LONG.findIndex(d => has(`\\b${d.toLowerCase()}s?\\b`, t));
    const after = i >= 0 ? today + (((i - wd) % 7 + 7) % 7 || 7) * 1440 : t.includes("tomorrow") ? today + 1440 : t.includes("next week") ? today + (7 - wd) * 1440 : null;
    return {part_of_day: part, after: after == null ? null : date(after)};
  }
  function clockOf(t) {
    const m = t.match(R(CLOCK)); if (!m) return null;
    let h = +(m[1] || m[4] || m[6]); const mn = +(m[2] || m[5] || 0); if (h > 23 || mn > 59) return null;
    if (m[3]) h = h % 12 + (m[3][0] === "p" ? 12 : 0); else if (h >= 1 && h <= 6) h += 12;
    return pad(h) + ":" + pad(mn);
  }
  class Listener {
    constructor(clinic) { this.clinic = clinic; this.intent = null; this.kept = false }
    next(st, caller, n) {
      const t = plain(caller).toLowerCase(), ph = t.match(PHONE), bare = ph ? t.replaceAll(ph[0], " ") : t, fields = ph ? {phone: ph[0]} : {};
      const act = (tool = null, say = "", args = {}) => ({tool, say, args, fields}), any = o => Object.keys(o).length > 0;
      const booking = st.mode === "book", asked = booking && !!st.chosen && !st.name, name = booking ? takeName(caller, asked) : null; if (name) fields.name = name;
      const kept = st.mode === "cancel" && !!st.existing && !st.awaiting_cancel, svc = booking || kept ? (SERVICES.find(([, p]) => has(p, t)) || [null])[0] : null; if (svc) fields.service = svc;
      const want = wishes(bare, this.clinic.now), wants = !!(want.part_of_day || want.after), yes = isYes(caller), no = isNo(caller), other = has(OTHER, t), move = has(MOVE, t);
      if (st.awaiting_cancel && (yes || !wants && !other && !move)) return act("cancel");
      const section = (SECTIONS.find(([, p]) => has(p, t)) || [null])[0];
      if (section && !(st.awaiting_confirm && yes)) { if (st.service) delete fields.service; return act("answer", this.clinic.kb(section), {section}) }
      if (st.awaiting_confirm && !any(fields)) {
        if (yes) return act("book");
        if (!wants && !other && clockOf(bare) === null) return has("\\b(who|with|dentist|doctor|dr|hygienist)\\b", t) ? act(null, `That's with ${this.clinic.who(st.chosen.provider)}. Shall I go ahead?`) : act("book");
      }
      if (kept && no && !this.kept && !wants && !svc && !move) { this.kept = true; return act(null, "OK, your visit stays as it is. Is there anything else?") }
      if (has(BYE, t) || !st.offered.length && !wants && !svc && n > 0 && (no || has(THANKS, t))) return act("end_call", "Thanks for calling. Goodbye!");
      if (!st.offered.length && booking) {
        if (has("\\bcancel\\b", t)) this.intent = "cancel"; else if (move) this.intent = "reschedule";
        if (this.intent) {
          if (fields.phone || st.phone) { const intent = this.intent; this.intent = null; return act("lookup_booking", "", {phone: fields.phone || st.phone, intent}) }
          return act(null, "Sure. What's the phone number on the appointment?");
        }
      }
      if (kept && svc) return act("find_slots", "Sure.", {service: svc, ...want});
      if (kept && !wants && !move && !other) return act(null, "Would you like to move that visit, or book another one?");
      if (st.existing && !st.offered.length) return act("find_slots", "Let me look.", want);
      const off = st.offered, at = clockOf(bare);
      if (off.length && !svc) {
        if (at) {
          const hit = off.findIndex(o => o.start.slice(11) === at && (!want.after || want.after === o.start.slice(0, 10)));
          return hit >= 0 ? act("choose", "", {option: hit + 1}) : act("find_slots", "Let me look.", {...want, after: want.after || off[0].start.slice(0, 10), at});
        }
        const pick = (PICKS.find(([, p]) => has(`\\b(${p})\\b` + (asked ? " (one|option)\\b" : ""), bare)) || [0])[0];
        if (pick && !other) return act("choose", "", {option: pick === -1 ? off.length : pick});
        const day = off.findIndex(o => o.start.slice(0, 10) === want.after);
        if (day >= 0 && !want.part_of_day && !st.chosen) return act("choose", "", {option: day + 1});
        if (wants || other && !name) return act("find_slots", "Let me look.", wants ? want : {after: date(T(off[off.length - 1].start) + 1440)});
        if (!st.chosen) return yes && off.length === 1 ? act("choose", "", {option: 1}) : act(null, `Which one would you like: ${["the first", "the first or the second"][off.length - 1] || "the first, the second or the third"}?`);
      }
      if (st.chosen) return no && !any(fields) ? act(null, "No problem. Which day or time would suit you better?") : act("book");
      if (svc || st.service && (wants || yes)) return act("find_slots", "Sure.", {service: svc || st.service, ...want, ...(at ? {at} : {})});
      if (has("\\b(appointment|book|visit|schedule|see (a|the) dentist)\\b", t) || yes || wants) return act(null, "Of course. Is it for a cleaning, a new patient exam, a filling or a whitening consultation?");
      return act(null, "I can book, move or cancel a visit, or tell you about our hours, prices and insurance. What do you need?");
    }
  }

  /* ---------- one call ---------- */
  let RULES = null;
  const FIG = "\\$\\d[\\d,]*(?:\\.\\d+)?|\\b\\d{1,2}(?::\\d\\d)?\\s?(?:am|pm)\\b|\\b\\d[\\d,]*(?:\\.\\d+)?\\b";
  const any = (list, t) => list.some(p => has(p, t));
  const danger = text => { const t = plain(text).replace(R(RULES.in_passing, "giu"), " ").toLowerCase(); return any(RULES.airway, t) ? "airway" : any(RULES.emergency, t) ? "urgent" : null };
  class Call {
    constructor(clinic, model, {callerId, flow, code, alwaysCode}) {
      Object.assign(this, {clinic, model, callerId: normPhone(callerId), flow, code, alwaysCode, events: [], outcome: null, handoff: null, booking: null, callback: null, changes: [], done: false, n: -1, silences: 0, level: 0, verify: null, path: [], lang: "en", text: null});
      this.state = {name: null, phone: this.callerId, service: null, offered: [], chosen: null, awaiting_confirm: false, awaiting_cancel: false, mode: "book", existing: null};
    }
    say(text) { this.events.push({who: "agent", text}); return text }
    rule(rule, effect) { this.events.push({who: "rule", rule, effect}) }
    tool(tool, result, ok = true) { this.events.push({who: "tool", tool, result, ok}) }
    route(reason) { return Flow.resolve(this.flow, reason, this.clinic.data.location, this.clinic.data, S(this.clinic.now)).path.filter(s => s.state === "rings") }
    turn(text) {
      this.n++; if (!text.trim()) return this.silence();
      this.silences = 0; const s = this.state, spanish = (text.match(R(RULES.spanish, "giu")) || []).length >= 2, d = danger(text);
      if (d) {
        this.lang = spanish || R(RULES.spanish_only, "iu").test(text) ? "es" : "en"; this.rule("emergency", "handoff"); const es = this.lang === "es";
        return this.hand("emergency", "urgent", d === "airway" ? es ? "Si no puede respirar o tragar, cuelgue y llame al 911 ahora mismo. Si no, espere en la línea: le comunico con nuestro equipo." : "If you can't breathe or swallow, hang up and call 911 right now. Otherwise stay on the line: I'm connecting you to our team."
          : es ? "Eso hay que verlo hoy. Le comunico ahora mismo con nuestro equipo. Si la hinchazón le afecta la respiración o al tragar, cuelgue y llame al 911." : RULES.say.emergency);
      }
      if (spanish) { this.lang = "es"; this.rule("spanish_caller", "bilingual line"); return this.hand("spanish_caller", "normal", "Un momento, por favor. Le comunico con una persona de nuestro equipo que habla español.") }
      const own = Flow.match(this.flow, text); if (own) { this.rule(own, "handoff"); return this.hand(own, "normal", "I'll put you through to the right person for that.") }
      const t = plain(text).toLowerCase();
      for (const [k, r] of [["human", "asked_for_person"], ["angry", "upset_caller"]]) if (any(RULES[k], t)) { this.rule(r, "handoff"); return this.hand(r, "normal", RULES.say[k]) }
      if (any(RULES.medical, t)) { this.rule("medical_advice", "fixed reply"); return this.say(RULES.say.medical) }
      if (this.verify) return this.identity(text);
      if (isNo(text)) s.awaiting_confirm = s.awaiting_cancel = false;
      const a = this.model.next(s, text, this.n); this.fields(a.fields);
      return a.tool ? this[a.tool](a.args, a.say, text) : this.say(a.say);
    }
    hand(reason, priority, say) {
      this.path = this.route(reason); const d = this.clinic.data, open = this.clinic.open(), es = this.lang === "es"; let first = this.path.shift();
      if (reason === "emergency" && !first) first = {to: "oncall", number: d.phone_oncall, ring: 30};
      if (!open || !first) {
        if (reason === "emergency") {
          this.rule("after_hours", "urgent call sent to the on-call dentist");
          if (say === RULES.say.emergency) say = "That needs to be seen urgently. We're closed right now, so I'm connecting you to our on-call dentist. If the swelling affects your breathing or swallowing, please hang up and call 911.";
        } else if (!first) {
          const due = S(open ? this.clinic.now + 15 : this.clinic.nextOpen());
          this.rule(open ? "nobody_there" : "after_hours", open ? "callback in 15 minutes" : "callback at the next opening");
          this.callback = {reason, priority, due, phone: this.state.phone || this.callerId}; this.outcome = "callback"; this.done = true;
          return this.say(open ? es ? "Ahora mismo no hay nadie disponible. Le llamaremos enseguida." : "Nobody can take that right now, so someone will call you back shortly."
            : es ? `La oficina está cerrada ahora. Le llamaremos el ${+due.slice(8, 10)} a las ${due.slice(11)}.` : `The office is closed right now, so I can't put you through. Someone will call you back when we open, ${sayTime(due)}.`);
        }
      }
      this.handoff = {reason, priority, to: first.number, ring: first.ring}; this.outcome = "handoff"; this.done = true; return this.say(say);
    }
    next_transfer() {
      const h = this.handoff, en = this.lang === "en"; (h.unanswered = h.unanswered || []).push(h.to); this.path = this.path.filter(s => !h.unanswered.includes(s.number));
      if (this.path.length) {
        const s = this.path.shift(); h.to = s.number; h.ring = s.ring; this.rule("transfer_unanswered", `sent on to: ${(this.flow.destinations[s.to] || {name: s.to}).name}`);
        return this.say(en ? "Nobody picked up there, so I'm trying someone else. Please stay on the line." : "No contestan. Voy a intentar con otra persona. No cuelgue, por favor.");
      }
      const urgent = h.reason === "emergency", c = this.clinic; this.rule("transfer_unanswered", "callback"); this.outcome = "callback";
      this.callback = {reason: h.reason, priority: h.priority, due: S(urgent ? c.now : c.open() ? c.now + 15 : c.nextOpen()), phone: this.state.phone || this.callerId};
      return this.say(urgent ? en ? "I couldn't reach anyone. If this is getting worse, call 911 or go to the nearest emergency room. Our team has been alerted and will call you back as soon as possible." : "No he podido localizar a nadie. Si empeora, llame al 911 o vaya a urgencias. Nuestro equipo ya está avisado y le llamará lo antes posible."
        : en ? "Nobody could pick up just now, so someone will call you back. Goodbye." : "Ahora mismo nadie puede atenderle. Le devolveremos la llamada. Adiós.");
    }
    silence() {
      if (++this.silences === 1) return this.say("Are you still there? I can help with appointments, hours or insurance.");
      this.rule("silence", "callback"); if (this.route("silence").length) return this.hand("silence", "normal", "I can't hear anything, so I'm putting you through to the office.");
      this.done = true; const c = this.clinic, phone = this.state.phone || this.callerId;
      if (!phone) { this.outcome = "no action"; return this.say("I can't hear anything. Please call us back when you can. Goodbye.") }
      this.callback = {reason: "silence", priority: "normal", due: S(c.open() ? c.now + 15 : c.nextOpen()), phone}; this.outcome = "callback";
      return this.say("I can't hear anything, so I'll have someone from the office call you back. Goodbye.");
    }
    fields(f) {
      const s = this.state; if (s.mode !== "book") return; const {name, phone, service} = s;
      if (f.name) s.name = f.name; if (f.service && this.clinic.data.services[f.service]) s.service = f.service;
      if (f.phone) { s.phone = normPhone(f.phone); if (!s.phone) { this.rule("invalid_phone", "asked again"); s.bad_phone = true } }
      if (s.service !== service) Object.assign(s, {offered: [], chosen: null, awaiting_confirm: false}); else if (s.name !== name || s.phone !== phone) s.awaiting_confirm = false;
    }
    offer(slots) {
      Object.assign(this.state, {offered: slots, chosen: null, awaiting_confirm: false});
      return slots.length ? `I have ${slots.map((s, i) => `option ${i + 1}, ${sayTime(s.start)} with ${this.clinic.who(s.provider)}`).join("; ")}. Which one works best?` : "I'm sorry, I don't see anything open in the next two weeks. Shall I have the office call you back?";
    }
    find_slots(a, say) {
      const s = this.state, svcs = this.clinic.data.services;
      if (s.mode === "cancel" && s.existing) Object.assign(s, svcs[a.service] && a.service !== s.existing.service ? {mode: "book", existing: null, awaiting_cancel: false} : {mode: "reschedule", awaiting_cancel: false});
      const service = s.existing ? s.existing.service : a.service || s.service;
      if (!svcs[service]) { this.rule("unknown_service", "asked again"); return this.say("Is this for a cleaning, a new patient exam, a filling or a whitening consultation?") }
      s.service = service; let after = a.after ? T(a.after + "T00:00") : null; if (a.at) after = midnight(after == null ? this.clinic.now : after) + hhmm(a.at) - 30;
      const slots = this.clinic.slots(service, after, a.part_of_day || null, (s.existing || {}).id);
      this.tool("find_slots", `${slots.length} free slots from the calendar`); return this.say((say ? say + " " : "") + this.offer(slots));
    }
    choose(a, say) {
      const s = this.state, p = s.offered[a.option - 1]; if (!s.service || !p) return this.find_slots({}, say);
      s.chosen = p; this.tool("choose", `${p.start} with ${p.provider}`); return this.readback();
    }
    readback() {
      const s = this.state, c = this.clinic, book = s.mode === "book", miss = book ? [["name", "your full name"], ["phone", "the best phone number to reach you"]].filter(([k]) => !s[k]) : [];
      if (miss.length) { const bad = s.bad_phone; delete s.bad_phone; return this.say((bad ? "Sorry, I didn't catch a valid number. Could I have " : "Great. Could I have ") + miss.map(m => m[1]).join(" and ") + "?") }
      s.awaiting_confirm = true;
      return this.say(`Just to confirm: ${c.label(s.service).toLowerCase()} on ${sayTime(s.chosen.start)} with ${c.who(s.chosen.provider)}${book ? `, for ${s.name} at ${spell(s.phone)}` : ""}. ${s.mode === "reschedule" ? "Shall I move it?" : "Shall I book that?"}`);
    }
    book(a, say, caller) {
      const s = this.state, last = this.changes[this.changes.length - 1];
      if (!s.chosen && !s.offered.length) { if (s.service && !last) return this.find_slots({}, ""); if (last && last !== "cancelled") return this.say(`You're all set for ${sayTime(this.booking.start)}. Is there anything else?`) }
      if (s.chosen && !s.awaiting_confirm) return this.readback();
      if (!(s.chosen && isYes(caller))) { this.tool("book", "blocked: the caller has not confirmed the read-back", false); this.rule("booking_without_confirmation", "read back instead"); return s.chosen ? this.readback() : this.say("Which time would you like?") }
      const p = s.chosen, b = s.mode === "reschedule" ? this.clinic.move(s.existing, p.provider, p.start) : this.clinic.book(s.service, p.provider, p.start, s.name, s.phone);
      if (!b) { this.tool("book", "calendar refused: already booked", false); return this.say("Sorry, that slot was just taken. " + this.offer(this.clinic.slots(s.service, null, null, (s.existing || {}).id))) }
      this.changed(s.mode === "reschedule" ? "rescheduled" : "booked", b); this.tool("book", `${b.id} saved in the calendar`);
      return this.say(`You're all set for ${sayTime(b.start)}. We'll text you a reminder the day before.`);
    }
    changed(outcome, b) { this.booking = b; this.outcome = outcome; this.changes.push(outcome); Object.assign(this.state, {offered: [], chosen: null, awaiting_confirm: false, awaiting_cancel: false, existing: null, mode: "book"}) }
    lookup_booking(a) {
      const phone = normPhone(a.phone || this.state.phone); if (!phone) return this.say("Sure. What's the phone number on the appointment?");
      this.verify = {phone, intent: a.intent, tries: 0, step: "dob"}; this.level = phone === this.callerId ? 1 : 0;
      this.tool("identity", "asked for the date of birth"); return this.say("Before I open the appointment, what's the patient's date of birth?");
    }
    miss(why, say) { this.tool("identity", why, false); return ++this.verify.tries >= 3 ? this.failed() : this.say(say) }
    failed() { this.verify = null; this.rule("identity_failed", "nothing disclosed, handoff"); return this.hand("identity_failed", "normal", "I can't open that appointment myself, so I'm putting you through to someone who can check.") }
    identity(text) {
      const v = this.verify, own = this.callerId === v.phone;
      if (v.step === "code") {
        const code = parseCode(text); if (!code) return this.miss("no code heard", "I need the six digits from the text message. You can also type them in.");
        if (code !== v.code) return this.miss("wrong code", "That's not the code I sent. Please try once more.");
        this.level = 3; return this.passed("texted code confirmed");
      }
      const dob = parseDob(text, this.clinic.now), m = !dob && text.match(/\+?\d[\d\s().-]{8,}\d/), phone = m ? normPhone(m[0]) : null;
      if (phone) { v.phone = phone; this.level = phone === this.callerId ? 1 : 0; return this.say("Thanks. And the patient's date of birth?") }
      if (!dob) return this.miss("no date of birth heard", "I need the date of birth to open the appointment. You can say it like March 4th, 1988.");
      const b = this.clinic.find(v.phone, dob); if (!b || !b.dob && !own) return this.miss("number and date of birth don't match a visit", "I can't match that number and date of birth to a visit. Could you say the date of birth again, or the number you booked with?");
      if (b.dob) this.level = Math.max(this.level, 2); v.booking = b;
      if (own && b.dob && !this.alwaysCode) return this.passed("number and date of birth match");
      v.code = this.code(); v.step = "code"; this.text = `Your code is ${v.code}.`;
      this.tool("identity", own ? "date of birth alone isn't enough here: code texted to the number on the visit" : "calling from another phone: code texted to the number on the visit");
      return this.say(own ? "Thanks. I've just texted a six-digit code to this phone. Please read it to me, or type it in." : "You're calling from a different phone, so I've texted a six-digit code to the number on the appointment. Please read it to me, or type it in.");
    }
    passed(how) {
      const {booking: b, phone, intent} = this.verify; this.verify = null; this.tool("identity", how);
      Object.assign(this.state, {existing: b, mode: intent === "cancel" ? "cancel" : "reschedule", service: b.service, phone, name: b.patient}); this.tool("lookup_booking", `${b.id}: ${b.service} on ${b.start}`);
      return intent === "cancel" ? this.cancelBack() : this.say(`I see your ${this.clinic.label(b.service).toLowerCase()} on ${sayTime(b.start)}. When would suit you better?`);
    }
    cancelBack() {
      const b = this.state.existing, c = this.clinic; let t = `I see your ${c.label(b.service).toLowerCase()} on ${sayTime(b.start)}. Shall I cancel it?`;
      if (T(b.start) - c.now < 1440) t += ` Because it's less than 24 hours away, a ${(c.kb("cancellation").match(/\$\d+/) || ["late"])[0]} late-cancellation fee may apply.`;
      this.state.awaiting_cancel = true; return this.say(t);
    }
    cancel(a, say, caller) {
      const s = this.state, b = s.existing;
      if (!(s.awaiting_cancel && isYes(caller))) { this.tool("cancel", "blocked: the caller has not confirmed", false); this.rule("booking_without_confirmation", "asked to confirm instead"); return this.cancelBack() }
      b.cancelled = true; this.changed("cancelled", b); this.tool("cancel", `${b.id} cancelled in the calendar`);
      return this.say(`Done, your appointment on ${sayTime(b.start)} is cancelled. Call us any time to rebook.`);
    }
    answer(a, say) { this.tool("answer", `grounded in '${a.section}'`); this.outcome = this.outcome || "answered"; return this.say(say) }
    end_call(a, say) { this.done = true; this.outcome = this.outcome || "no action"; return this.say(say) }
  }

  /* ---------- the test call ---------- */
  const PATIENT = {name: "Robin Vale", phone: "+15555550150", dob: "1990-04-12"}, OTHER_PHONE = "+15555550188", MAX_TURNS = 40, MAX_TEXT = 300;
  const pick = (o, ks) => o ? Object.fromEntries(ks.map(k => [k, o[k]])) : null, VISIT = ["id", "provider", "start", "service"];
  /* {data, bookings, holds, now, flow, rules, otherPhone, alwaysCode, code} -> {view, visit, bookings, turn(text), unanswered()} */
  function start(o) {
    RULES = o.rules;
    const c = new Clinic(o.data, o.bookings.filter(b => !b.cancelled).map(b => ({...pick(b, VISIT), patient: "Booked", phone: null})), o.now, o.holds || []);
    const free = c.slots("cleaning", midnight(c.now) + 3 * 1440, null, null, 1)[0], own = free ? Object.assign(c.book("cleaning", free.provider, free.start, PATIENT.name, PATIENT.phone), {dob: PATIENT.dob}) : null;
    const visit = pick(own, VISIT), call = new Call(c, new Listener(c), {callerId: o.otherPhone ? OTHER_PHONE : PATIENT.phone, flow: o.flow, alwaysCode: !!o.alwaysCode, code: o.code || (() => String(crypto.getRandomValues(new Uint32Array(1))[0] % 1e6).padStart(6, "0"))});
    let turns = 0;
    const view = (say, since = 0) => {
      const s = call.state, h = call.outcome === "handoff" ? call.handoff : null, d = h && Object.values(call.flow.destinations).find(d => d.kind === "phone" && Object.values(d.numbers).includes(h.to));
      return {say, done: call.done, outcome: call.outcome, level: call.level, service: s.service, offered: s.offered, chosen: s.chosen, existing: pick(s.existing, VISIT), booking: pick(call.booking, [...VISIT, "patient"]),
        ring: h ? {name: d ? d.name : null, number: h.to, seconds: h.ring, reason: h.reason, tried: (h.unanswered || []).length} : null, callback: call.outcome === "callback" ? call.callback : null, text: call.text, events: call.events.slice(since).filter(e => e.who !== "agent")};
    };
    return {
      visit, patient: PATIENT, clinic: c, full: () => turns >= MAX_TURNS, first: view(`Thanks for calling ${o.data.name.split(" (")[0]}. This is the automated assistant. How can I help you today?`),
      turn(text) { if (call.done || turns >= MAX_TURNS) return null; turns++; call.text = null; const n = call.events.length; return view(call.turn(text.trim().slice(0, MAX_TEXT)), n) },
      unanswered() { if (call.outcome !== "handoff") return null; const n = call.events.length; return view(call.next_transfer(), n) },
    };
  }
  return {start, PATIENT};
})();
if (typeof module !== "undefined") module.exports = TestCall;
