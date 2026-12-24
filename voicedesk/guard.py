"""Rules the voice agent cannot talk its way around. All of them run in code on every turn."""
from __future__ import annotations

import re

# Trouble breathing or swallowing: 911 is the first thing the caller hears, before any transfer.
AIRWAY = [r"\b(can'?t|can ?not|unable to|hard to|trouble|difficulty|struggling to) (breath(e|ing)?|swallow(ing)?)\b", r"\bchoking\b",
          r"\bthroat (is |feels )?(closing|swelling|swollen)\b",
          r"\bno (puedo|puede) (respirar|tragar)\b", r"\bme ahogo\b", r"\b(me|le) cuesta (respirar|tragar)\b"]
EMERGENCY = AIRWAY + [
    r"\bswell(ing|ed|en|s)?\b", r"\bswollen\b", r"\bbleed(ing|s)?\b", r"\bbled\b",
    r"\bknock(ed|s|ing)?[ -]out\b", r"\bknock(ed|s)? (\w+ ){1,4}out\b", r"\b(tooth|teeth) (just )?(fell|came|got knocked|was knocked|were knocked) out\b",
    r"\b(severe|unbearable|excruciating|extreme|terrible|worst) (\w+ )?pain\b", r"\babscess", r"\bbroke(n)? (my |his |her |their )?jaw\b",
    r"\bfever\b.*\b(tooth|teeth|gum|jaw)\b|\b(tooth|teeth|gum|jaw)\b.*\bfever\b", r"\bemergency\b",
    r"\bhinchad[oa]s?\b", r"\bhinchazón\b", r"\bsangr(e|a|ando|ado)\b", r"\bdolor (muy )?(fuerte|severo|insoportable|terrible)\b",
    r"\bemergencia\b", r"\burgencia\b", r"\bse (me|le) (cayó|salió|rompió) (un|el) diente\b"]
HUMAN = [r"\b(real|actual) person\b", r"\bhuman\b", r"\bspeak to (someone|somebody|a person|the office|reception)\b",
         r"\b(talk|speak) (to|with) (someone|somebody|an? (live |real )?(person|agent))\b", r"\bmanager\b", r"\boperator\b",
         r"\b(speak|talk|get|give|connect|transfer|put|want|need)\b.{0,25}\b(representative|receptionist|live (agent|person))\b",
         r"^\W*(an? )?(representative|receptionist|agent)(,? please)?\W*$"]
MEDICAL = [r"\bshould i take\b", r"\bantibiotic", r"\bibuprofen\b|\btylenol\b|\bpainkiller", r"\bdos(e|age)\b",
           r"\bprescri", r"\bis (it|this) (normal|infected|serious)\b", r"\bwhat should i do about\b"]
ANGRY = [r"\bridiculous\b", r"\bfurious\b", r"\bterrible service\b", r"\bunacceptable\b",
         r"\b(i|we)('ll| will| could| might| can|('m| am|'re| are) (going to|gonna)) sue\b", r"\bsue (you|your|this (place|practice|office)|the (practice|office|dentist))\b"]
YES = re.compile(r"\b(yes|yeah|yep|yup|correct|that'?s right|sounds good|that works|please do|go ahead|book it|perfect)\b", re.I)
# A yes with any of these in it is not a clear yes: the change is read back again instead of made.
NO = re.compile(r"\b(no|nope|nah|not|don'?t|wrong|actually|instead|wait|hold on|but)\b", re.I)
PLAIN_NO = re.compile(r"^\W*(no|nope|nah)\b", re.I)
NO_BUT_FINE = re.compile(r"\b(no (problem|worries|that'?s (right|correct|fine|good))|why not|not a problem|don'?t worry)\b", re.I)


def _plain(text: str) -> str:
    """Speech-to-text sends curly apostrophes and odd spacing; the patterns are written with plain ones."""
    return re.sub(r"\s+", " ", (text or "").replace("\u2019", "'").replace("\u2018", "'"))


def _any(patterns, text: str) -> bool:
    t = _plain(text).lower()
    return any(re.search(p, t) for p in patterns)


EMERGENCY_SAY = ("That sounds like it needs to be seen today. I'm putting you through to our team right now so they can fit you in. "
                 "If the swelling affects your breathing or swallowing, please hang up and call 911.")
SPANISH_ONLY = re.compile(r"[ñáéíóú]|\b(no puedo|me ahogo|me cuesta|le cuesta|hinchad|sangr|dolor|emergencia|urgencia|diente)", re.I)


# Said in passing, not reported: "it's not an emergency", "an emergency contact". Only these exact forms are set aside, and the
# rest of the sentence is still checked, so "not an emergency, but my face is swollen" stays one.
IN_PASSING = re.compile(r"(?<!\bif )\b(it'?s|it is|this is|that'?s) not an emergency\b|(?<!\bif )\b(it|this|that) (isn'?t|is not) an emergency\b|^\W*(no,? )?not an emergency\b"
                        r"|\bno emergency\b|\bemergency contacts?\b|\bno es (una )?(emergencia|urgencia)\b", re.I)


def emergency_in_english(text: str) -> bool:
    return not SPANISH_ONLY.search(text or "")


def emergency(text: str) -> str | None:
    """'airway', 'urgent' or None. Checked first on every turn, in English and Spanish, however noisy the line."""
    text = IN_PASSING.sub(" ", _plain(text))
    return "airway" if _any(AIRWAY, text) else "urgent" if _any(EMERGENCY, text) else None


def precheck(text: str) -> dict | None:
    """Check the caller's words before the model sees them. Returns an override or None."""
    if emergency(text):
        return {"rule": "emergency", "handoff": True, "priority": "urgent",
                "say": EMERGENCY_SAY}
    if _any(HUMAN, text):
        return {"rule": "asked_for_person", "handoff": True, "priority": "normal",
                "say": "Of course. I'm transferring you to the front desk now."}
    if _any(ANGRY, text):
        return {"rule": "upset_caller", "handoff": True, "priority": "normal",
                "say": "I'm sorry about this. Let me get someone from the office on the line for you."}
    if _any(MEDICAL, text):
        return {"rule": "medical_advice", "handoff": False,
                "say": "I can't give medical advice over the phone, but one of our dentists can look at it. Would you like me to find you an appointment?"}
    return None


def is_yes(text: str) -> bool:
    t = _plain(text)
    return bool(YES.search(t)) and not NO.search(NO_BUT_FINE.sub(" ", t))


def is_no(text: str) -> bool:
    """A plain no, first thing: the change that was read back is off the table."""
    return bool(PLAIN_NO.search(NO_BUT_FINE.sub(" ", _plain(text))))


def grounded(reply: str, source: str) -> list:
    """Every price, number and time in a knowledge-base answer must appear in the section it cites."""
    problems = []
    if not source:
        return ["cites a knowledge-base section that doesn't exist"]
    allowed = {_norm(t) for t in FIGURES.findall(source.lower())}
    allowed |= {re.sub(r"[^\d:]", "", t) for t in allowed if t.endswith(("am", "pm"))}  # "8am to 5pm" may be read as "8 to 5"
    for tok in FIGURES.findall(reply.lower()):
        if _norm(tok) not in allowed:
            problems.append(f"'{tok}' is not in the knowledge base")
    return problems


FIGURES = re.compile(r"\$\d[\d,]*(?:\.\d+)?|\b\d{1,2}(?::\d\d)?\s?(?:am|pm)\b|\b\d[\d,]*(?:\.\d+)?\b")


def _norm(tok: str) -> str:
    """A whole figure, so $14 does not pass because the source says $145."""
    return re.sub(r"\.00$", "", re.sub(r"[\s,]", "", tok)).replace(":00", "")


SPANISH = re.compile(r"\b(hola|quisiera|necesito|cita|limpieza|por favor|habla|español|buenos|buenas|gracias|dentista)\b", re.I)


def language(text: str) -> str:
    """'es' when the caller is speaking Spanish (two or more Spanish words), else 'en'."""
    return "es" if len(SPANISH.findall(text or "")) >= 2 else "en"


LOW_CONFIDENCE = 0.5  # speech-to-text confidence below this is treated as "didn't catch that"


def patterns() -> dict:
    """The same words for the test call in the browser, so the two can't drift apart."""
    one = {"yes": YES, "no": NO, "no_but_fine": NO_BUT_FINE, "plain_no": PLAIN_NO, "in_passing": IN_PASSING, "spanish": SPANISH, "spanish_only": SPANISH_ONLY}
    return {"airway": AIRWAY, "emergency": EMERGENCY, "human": HUMAN, "angry": ANGRY, "medical": MEDICAL, **{k: v.pattern for k, v in one.items()},
            "say": {k: precheck(w)["say"] for k, w in (("emergency", "emergency"), ("human", "manager"), ("angry", "ridiculous"), ("medical", "antibiotic"))}}
