"""The practice: services, providers, hours, bookings and the knowledge base. Scheduling rules
live here, in code, so the voice agent can only offer and book slots that are really free."""
from __future__ import annotations

import copy
import json
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
STEP = 30  # minutes between candidate start times


LOCATIONS = {"downtown": ROOT / "data" / "clinic.json", "eastside": ROOT / "data" / "eastside.json"}


def load(path: Path | str = LOCATIONS["downtown"]) -> "Clinic":
    path = LOCATIONS.get(path.lower(), path) if isinstance(path, str) else path
    return Clinic(json.loads(Path(path).read_text()))


def _t(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M")


class Clinic:
    def __init__(self, data: dict):
        self.data = copy.deepcopy(data)
        self.now = _t(data["now"])
        self.bookings = self.data["bookings"]
        self.holds: list = []  # times offered to someone on the waiting list: {"provider", "start", "minutes", "until", "id"}
        self.lock = threading.RLock()  # two calls at once must not both take the last slot

    def __deepcopy__(self, memo):
        c = Clinic(self.data)
        c.now = self.now
        return c

    # ---------- scheduling ----------
    def _busy(self, provider: str, start: datetime, minutes: int, ignore: str | None = None) -> bool:
        buf = timedelta(minutes=self.data["buffer_minutes"])
        end = start + timedelta(minutes=minutes)
        for b in self.bookings:
            if b["provider"] != provider or b["id"] == ignore or b.get("cancelled"):
                continue
            bs = _t(b["start"])
            be = bs + timedelta(minutes=self.data["services"][b["service"]]["minutes"])
            if start < be + buf and bs < end + buf:
                return True
        for h in self.holds:
            hs = _t(h["start"])
            if h["provider"] == provider and h["id"] != ignore and _t(h["until"]) > self.now and start < hs + timedelta(minutes=h["minutes"]) + buf and hs < end + buf:
                return True
        return False

    def slot_problem(self, service: str, provider: str, start: datetime, ignore: str | None = None) -> str | None:
        """Why a slot can't be booked, or None if it can."""
        svc = self.data["services"].get(service)
        if not svc:
            return f"unknown service '{service}'"
        if provider not in svc["providers"]:
            return f"{provider} does not do {service}"
        day = DAYS[start.weekday()]
        if start.date().isoformat() in self.data["holidays"]:
            return "the practice is closed that day"
        if day not in self.data["hours"] or day not in self.data["providers"][provider]["days"]:
            return f"{self.data['providers'][provider]['name']} does not work on {day}"
        open_, close = self.data["hours"][day]
        o = datetime.combine(start.date(), datetime.strptime(open_, "%H:%M").time())
        c = datetime.combine(start.date(), datetime.strptime(close, "%H:%M").time())
        if start < o or start + timedelta(minutes=svc["minutes"]) > c:
            return "outside opening hours"
        if start < self.now + timedelta(hours=self.data["min_lead_hours"]):
            return "too soon to book"
        if self._busy(provider, start, svc["minutes"], ignore):
            return "already booked"
        return None

    def find_slots(self, service: str, after: datetime | None = None, part_of_day: str | None = None,
                   provider: str | None = None, n: int = 3, ignore: str | None = None) -> list:
        svc = self.data["services"][service]
        provs = [provider] if provider else svc["providers"]
        t = max(after or self.now, self.now)
        t = t.replace(minute=0 if t.minute == 0 else 30, second=0, microsecond=0)
        out = []
        for _ in range(14 * 48):
            t += timedelta(minutes=STEP)
            if part_of_day == "morning" and t.hour >= 12 or part_of_day == "afternoon" and t.hour < 12:
                continue
            for p in provs:
                if not self.slot_problem(service, p, t, ignore):
                    out.append({"start": t.strftime("%Y-%m-%dT%H:%M"), "provider": p})
                    break
            if len(out) >= n:
                break
        return out

    def book(self, service: str, provider: str, start: str, patient: str, phone: str) -> dict:
        with self.lock:
            problem = self.slot_problem(service, provider, _t(start))
            if problem:
                raise ValueError(problem)
            n = max([int(x["id"].split("-")[1]) for x in self.bookings] or [7000]) + 1
            b = {"id": f"B-{n}", "patient": patient, "phone": phone, "service": service,
                 "provider": provider, "start": start, "new": True}
            self.bookings.append(b)
            return b

    def reschedule(self, booking_id: str, provider: str, start: str) -> dict:
        with self.lock:
            b = next(x for x in self.bookings if x["id"] == booking_id)
            if b.get("cancelled"):
                raise ValueError("the visit was cancelled")
            problem = self.slot_problem(b["service"], provider, _t(start), ignore=booking_id)
            if problem:
                raise ValueError(problem)
            b.update({"previous_start": b["start"], "previous_provider": b["provider"], "start": start, "provider": provider, "moved": True})
            return b

    def cancel(self, booking_id: str) -> dict:
        b = next(x for x in self.bookings if x["id"] == booking_id)
        b.update({"cancelled": True, "cancelled_at": self.now.strftime("%Y-%m-%dT%H:%M")})
        return b

    def reinstate(self, booking_id: str) -> dict:
        """Undo a cancellation, if the time is still free."""
        b = next(x for x in self.bookings if x["id"] == booking_id)
        if not b.get("cancelled"):
            raise ValueError("the visit is not cancelled")
        if self._busy(b["provider"], _t(b["start"]), self.data["services"][b["service"]]["minutes"], ignore=booking_id):
            raise ValueError("someone else has that time now")
        b.pop("cancelled")
        b.pop("cancelled_at", None)
        return b

    def hours_until(self, booking: dict) -> float:
        return (_t(booking["start"]) - self.now).total_seconds() / 3600

    # ---------- opening hours ----------
    def is_open(self, at: datetime | None = None) -> bool:
        at = at or self.now
        day = DAYS[at.weekday()]
        if at.date().isoformat() in self.data["holidays"] or day not in self.data["hours"]:
            return False
        o, c = (datetime.strptime(x, "%H:%M").time() for x in self.data["hours"][day])
        return o <= at.time() < c

    def next_open(self, at: datetime | None = None) -> datetime:
        """The next time the doors open after `at`."""
        at = at or self.now
        for i in range(60):
            day = at.date() + timedelta(days=i)
            hours = self.data["hours"].get(DAYS[day.weekday()])
            if hours and day.isoformat() not in self.data["holidays"]:
                t = datetime.combine(day, datetime.strptime(hours[0], "%H:%M").time())
                if t > at:
                    return t
        return at + timedelta(days=1)

    def find_booking(self, phone: str, dob: str | None = None) -> dict | None:
        """The next visit under a number. A family can share one, so a date of birth picks the person."""
        upcoming = [b for b in self.bookings if b["phone"] == phone and _t(b["start"]) > self.now and not b.get("cancelled")]
        if dob:
            upcoming = [b for b in upcoming if b.get("dob") == dob] or [b for b in upcoming if not b.get("dob")]
        return min(upcoming, key=lambda b: b["start"]) if upcoming else None

    # ---------- knowledge base ----------
    def kb(self, section: str) -> str:
        return self.data["kb"].get(section, "")

    def provider_name(self, p: str) -> str:
        return self.data["providers"][p]["name"]

    def service_label(self, s: str) -> str:
        return self.data["services"][s]["label"]


class StoredClinic(Clinic):
    """The same calendar kept in the service's database, so the phone line, the worker and the front desk see one calendar
    and a restart loses nothing. Every change reads the current calendar and writes inside one transaction."""

    def __init__(self, data: dict, store):
        super().__init__(data)
        self.store, self.name_ = store, data["location"]
        self.col = f"bookings:{self.name_}"
        with store.tx():
            if not store.counts(self.col):
                for b in self.bookings:
                    store.put(self.col, b["id"], b, status="booked")
        self.refresh()

    def refresh(self):
        rows = self.store.x("SELECT data FROM records WHERE collection=? ORDER BY rowid", (self.col,)).fetchall()
        self.bookings = self.data["bookings"] = [json.loads(r["data"]) for r in rows]
        self.holds = []
        for r in self.store.x("SELECT id, data FROM records WHERE collection='openings' AND status='offering'").fetchall():
            o = json.loads(r["data"])
            if o["location"] == self.name_:
                f = o["offers"][-1]
                self.holds.append({"id": r["id"], "provider": o["provider"], "start": f["start"], "until": f["expires"],
                                   "minutes": self.data["services"][f["service"]]["minutes"]})
        return self

    def _write(self, change, *args):
        with self.store.tx():
            self.refresh()
            b = change(*args)
            self.store.put(self.col, b["id"], b, status="cancelled" if b.get("cancelled") else "booked")
            return b

    def add(self, b: dict):
        self.store.put(self.col, b["id"], b, status="booked")
        self.refresh()

    def find_slots(self, *a, **k):
        return self.refresh() and super().find_slots(*a, **k)

    def find_booking(self, *a, **k):
        return self.refresh() and super().find_booking(*a, **k)

    def book(self, *a):
        return self._write(super().book, *a)

    def reschedule(self, *a):
        return self._write(super().reschedule, *a)

    def cancel(self, *a):
        return self._write(super().cancel, *a)

    def reinstate(self, *a):
        return self._write(super().reinstate, *a)


def local_time(at: datetime, tz: str) -> datetime:
    """The clock on the practice's wall for an aware moment, daylight saving included. Naive, like every time in the calendar."""
    return at.astimezone(ZoneInfo(tz)).replace(tzinfo=None, second=0, microsecond=0)


def to_utc(local: str, tz: str) -> datetime:
    return _t(local[:16]).replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)


def say_time(start: str) -> str:
    """'Monday, November 23 at 10:30 am' - the way a receptionist reads a slot out."""
    t = _t(start)
    h = t.strftime("%I:%M %p").lstrip("0").lower().replace(":00", "")
    return f"{t.strftime('%A, %B')} {t.day} at {h}"


def normalize_phone(raw: str) -> str | None:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] in "01":
        return None
    return "+1" + digits
