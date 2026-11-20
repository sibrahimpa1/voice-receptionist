from datetime import datetime

import pytest

from voicedesk.clinic import load, normalize_phone, say_time


def test_slots_respect_bookings_hours_holidays_and_lead_time():
    c = load()
    for svc in c.data["services"]:
        for s in c.find_slots(svc, n=10):
            assert c.slot_problem(svc, s["provider"], datetime.strptime(s["start"], "%Y-%m-%dT%H:%M")) is None
    assert c.slot_problem("cleaning", "hygienist_kim", datetime(2026, 11, 23, 9, 0)) == "already booked"
    assert c.slot_problem("cleaning", "hygienist_kim", datetime(2026, 11, 26, 10, 0)) == "the practice is closed that day"
    assert c.slot_problem("cleaning", "hygienist_kim", datetime(2026, 11, 23, 16, 30)) == "outside opening hours"
    assert c.slot_problem("whitening", "dr_lindqvist", datetime(2026, 11, 23, 10, 0)).endswith("does not work on mon")
    c.now = datetime(2026, 11, 23, 8, 30)
    assert c.slot_problem("cleaning", "hygienist_kim", datetime(2026, 11, 23, 10, 0)) == "too soon to book"
    assert c.slot_problem("filling", "hygienist_kim", datetime(2026, 11, 23, 10, 0)) == "hygienist_kim does not do filling"


def test_buffer_between_appointments():
    c = load()
    # Kim has 9:00-9:50 booked; 10 minute buffer means 10:00 is fine but 9:50 isn't
    assert c.slot_problem("cleaning", "hygienist_kim", datetime(2026, 11, 23, 10, 0)) is None
    assert c.slot_problem("cleaning", "hygienist_kim", datetime(2026, 11, 23, 9, 50)) == "already booked"


def test_book_and_double_book():
    c = load()
    b = c.book("cleaning", "hygienist_kim", "2026-11-23T10:00", "A", "+15555550101")
    assert b["id"].startswith("B-")
    with pytest.raises(ValueError, match="already booked"):
        c.book("cleaning", "hygienist_kim", "2026-11-23T10:30", "B", "+15555550102")


def test_reschedule_frees_the_old_slot():
    c = load()
    b = c.reschedule("B-7002", "dr_osei", "2026-11-30T12:00")
    assert b["previous_start"] == "2026-11-23T09:00"
    assert c.slot_problem("filling", "dr_osei", datetime(2026, 11, 23, 9, 0)) is None


def test_phone_and_spoken_time():
    assert normalize_phone("555 555 0119") == "+15555550119"
    assert normalize_phone("1 (555) 555-0119") == "+15555550119"
    assert normalize_phone("555 01") is None and normalize_phone("055 555 0119") is None
    assert say_time("2026-11-23T10:30") == "Monday, November 23 at 10:30 am"
    assert say_time("2026-11-30T12:00") == "Monday, November 30 at 12 pm"
