/* The waiting-list ranking from voicedesk/openings.py. tests/test_openings.py runs both on the same cases.
   Times are the practice's local wall clock, kept as minutes since 1970 so no browser time zone gets in. */
const Openings = (() => {
  const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], GRID = 10;
  const T = s => Date.parse(s + ":00Z") / 6e4, S = m => new Date(m * 6e4).toISOString().slice(0, 16);
  const dow = s => (new Date(s.slice(0, 10) + "T00:00:00Z").getUTCDay() + 6) % 7;
  function gap(clinic, provider, start) { // clinic: {data, bookings, now}
    const d = clinic.data, day = DAYS[dow(start)], date = start.slice(0, 10), at = T(start);
    if (d.holidays.includes(date) || !d.hours[day] || !d.providers[provider].days.includes(day)) return null;
    let lo = T(date + "T" + d.hours[day][0]), hi = T(date + "T" + d.hours[day][1]);
    for (const b of clinic.bookings) {
      if (b.provider !== provider || b.cancelled || b.start.slice(0, 10) !== date) continue;
      const bs = T(b.start), be = bs + d.services[b.service].minutes;
      if (bs <= at && at < be) return null;
      if (be <= at) lo = Math.max(lo, be + d.buffer_minutes); else hi = Math.min(hi, bs - d.buffer_minutes);
    }
    return {from: S(lo), to: S(hi), minutes: hi - lo};
  }
  function fit(clinic, w, provider, g) {
    const d = clinic.data, svc = d.services[w.service];
    if (!svc || !svc.providers.includes(provider)) return [null, `${d.providers[provider].name} does not do this visit`];
    if (w.providers && w.providers.length && !w.providers.includes(provider)) return [null, "Asked for " + w.providers.filter(p => d.providers[p]).map(p => d.providers[p].name).join(" or ")];
    const lo = T(g.from), hi = T(g.to), dur = svc.minutes, date = g.from.slice(0, 10);
    if (lo + dur > hi) return [null, `Needs ${dur} minutes, ${g.minutes} are free`];
    if (!w.days.includes(DAYS[dow(g.from)])) return [null, `Can't do ${LONG[dow(g.from)]}s`];
    const a = T(date + "T" + w.from), z = T(date + "T" + w.to), soonest = T(clinic.now) + 60 * Math.max(w.notice_hours, d.min_lead_hours);
    let late = false, best = null;
    for (let t = lo; t + dur <= hi; t += GRID) {
      if (t < a || t + dur > z) continue;
      if (t < soonest) { late = true; continue }
      const left = Math.min(t - lo, hi - t - dur);
      if (!best || left < best[0]) best = [left, t];
    }
    return best ? [S(best[1]), null] : [null, late ? `Needs ${w.notice_hours} hours' notice` : `Only ${w.from} to ${w.to}`];
  }
  function rank(clinic, provider, g, waitlist, asked = []) {
    const fits = [], out = [];
    for (const w of waitlist) {
      const base = {id: w.id, name: w.name, service: w.service};
      if (asked.includes(w.id) || (w.state || "waiting") !== "waiting") continue;
      if (w.visit && clinic.bookings.some(b => b.id === w.visit && !b.cancelled && b.start <= g.from)) { out.push({...base, why: "Already has an earlier visit"}); continue }
      const [start, why] = fit(clinic, w, provider, g);
      if (why) { out.push({...base, why}); continue }
      const mins = clinic.data.services[w.service].minutes, days = Math.max(0, (T(clinic.now.slice(0, 10) + "T00:00") - T(w.since + "T00:00")) / 1440);
      const parts = w.soon ? [["Dentist asked to see them soon", 40]] : [];
      parts.push([`Uses ${mins} of ${g.minutes} minutes`, Math.floor((60 * mins + g.minutes) / (2 * g.minutes))]);
      parts.push([`Waiting ${days} day${days === 1 ? "" : "s"}`, Math.min(20, days)]);
      if (!w.visit) parts.push(["No visit booked yet", 10]);
      fits.push({...base, start, score: parts.reduce((s, p) => s + p[1], 0), parts, visit: w.visit || null});
    }
    fits.sort((x, y) => y.score - x.score || (x.id < y.id ? -1 : 1));
    return {fits, out};
  }
  return {T, S, dow, DAYS, LONG, gap, fit, rank};
})();
if (typeof module !== "undefined") module.exports = Openings;
