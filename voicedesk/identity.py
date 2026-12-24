"""Who is on the phone, before anything about an appointment is said or changed.

Knowing a phone number proves nothing, and caller ID can be faked, so a number alone opens no appointment:

  level 0  nothing known
  level 1  the caller ID is the number on the appointment
  level 2  level 1, and the patient's date of birth matches
  level 3  the date of birth matches, and the caller read back a code texted to the number on the appointment

Hearing, moving or cancelling an appointment needs level 2 from the patient's own phone and level 3 from any other one.
From another phone, every wrong answer sounds the same, so the agent doesn't reveal whether a number is on file. Three misses in a call, or five
against one number in a day, and a person takes over. Dates of birth and codes are taken out of the stored transcript.
"""
from __future__ import annotations

import re
from datetime import date

TRIES, CODE_SECONDS = 3, 300
MONTHS = {m: i + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}
UNITS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = {w: 20 + 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fifth": 5, "eighth": 8, "ninth": 9, "twelfth": 12, "twentieth": 20, "thirtieth": 30}


def _numbers(text: str) -> str:
    """Spoken numbers to digits: 'march fourth nineteen eighty eight' -> 'march 4 19 88'."""
    out, prev_ten = [], False
    for w in re.findall(r"[a-z]+|\d+", re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text.lower())):
        n = UNITS.index(w) if w in UNITS else TENS.get(w) or ORDINALS.get(w)
        if n is None and w.endswith("th") and w[:-2] in UNITS:
            n = UNITS.index(w[:-2])
        if w == "oh":  # "twenty oh four"
            continue
        if n is None:
            out.append(w)
        elif prev_ten and 0 < n < 10:
            out[-1] = str(int(out[-1]) + n)
        else:
            out.append(str(n))
        prev_ten = w in TENS
    t = " ".join(out)
    return re.sub(r"\b2 thousand\b", "2000", re.sub(r"\b2 thousand (?:and )?(\d{1,2})\b", lambda m: str(2000 + int(m.group(1))), t))


def parse_dob(text: str, today: date) -> str | None:
    """'March 4th 1988', '3/4/88', 'march fourth nineteen eighty eight' or 03041988 on the keypad -> '1988-03-04'."""
    t = _numbers(text or "")
    m = re.search(rf"\b({'|'.join(MONTHS)}|{'|'.join(k[:3] for k in MONTHS)})\b (?:the )?(\d{{1,2}}) (?:of )?(\d{{4}}|\d{{2}} \d{{1,2}}|\d{{2}})\b", t)
    if m:
        mon = next(i for k, i in MONTHS.items() if k.startswith(m.group(1)))
        day, year = int(m.group(2)), m.group(3)
    else:
        m = re.search(r"\b(\d{1,2}) (?:of )?(" + "|".join(MONTHS) + r") (\d{4}|\d{2} \d{1,2}|\d{2})\b", t)
        if m:
            day, mon, year = int(m.group(1)), MONTHS[m.group(2)], m.group(3)
        else:
            m = re.search(r"\b(\d{1,2}) (\d{1,2}) (\d{4}|\d{2} \d{2}|\d{2})\b", t) or re.search(r"\b(\d{2})(\d{2})(\d{4})\b", t)
            if not m:
                return None
            mon, day, year = int(m.group(1)), int(m.group(2)), m.group(3)
    if " " in year:
        a, b = year.split()
        year = f"{a}{int(b):02d}" if a in ("19", "20") else ""
    if len(year) == 2:
        year = ("20" if int(year) <= today.year % 100 else "19") + year
    try:
        d = date(int(year), mon, day)
    except ValueError:
        return None
    return d.isoformat() if date(1900, 1, 1) <= d <= today else None


def parse_code(text: str) -> str | None:
    d = re.sub(r"\D", "", " ".join(str(UNITS.index(w)) if w in UNITS[:10] else "0" if w == "oh" else w
                                   for w in re.findall(r"[a-z]+|\d+", (text or "").lower())))
    return d if len(d) == 6 else None


def say_dob(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{list(MONTHS)[int(m) - 1].title()} {int(d)}, {y}"


def needed(caller_id: str | None, phone: str, on_file: str | None, always_code: bool = False) -> int:
    """The level this caller has to reach. No date of birth on file means only the code can prove anything."""
    return 2 if caller_id == phone and on_file and not always_code else 3
