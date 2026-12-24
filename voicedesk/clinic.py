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
            b = {"id": f"B-{7001 + len(self.bookings)}", "patient": patient, "phone": phone, "service": service,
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
        t = (at or self.now).replace(second=0, microsecond=0)
        for _ in range(14 * 96):
            t += timedelta(minutes=15)
            if self.is_open(t):
                return t
        return t

    def find_booking(self, phone: str) -> dict | None:
        upcoming = [b for b in self.bookings if b["phone"] == phone and _t(b["start"]) > self.now and not b.get("cancelled")]
        return min(upcoming, key=lambda b: b["start"]) if upcoming else None

    # ---------- knowledge base ----------
    def kb(self, section: str) -> str:
        return self.data["kb"].get(section, "")

    def provider_name(self, p: str) -> str:
        return self.data["providers"][p]["name"]

    def service_label(self, s: str) -> str:
        return self.data["services"][s]["label"]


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
