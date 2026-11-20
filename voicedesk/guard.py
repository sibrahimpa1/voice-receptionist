"""Rules the voice agent cannot talk its way around. All of them run in code on every turn."""
from __future__ import annotations

import re

EMERGENCY = [r"\bswell(ing|ed|en)?\b", r"\bswollen\b", r"\bbleed(ing)?\b", r"\bknocked out\b", r"\b(severe|unbearable|excruciating) pain\b",
             r"\bcan'?t (breathe|swallow)\b", r"\bfever\b.*\btooth\b|\btooth\b.*\bfever\b"]
HUMAN = [r"\b(real|actual) person\b", r"\bhuman\b", r"\bspeak to (someone|somebody|a person|the office|reception)\b",
         r"\btalk to (someone|somebody|a person)\b", r"\bmanager\b", r"\boperator\b"]
MEDICAL = [r"\bshould i take\b", r"\bantibiotic", r"\bibuprofen\b|\btylenol\b|\bpainkiller", r"\bdos(e|age)\b",
           r"\bprescri", r"\bis (it|this) (normal|infected|serious)\b", r"\bwhat should i do about\b"]
ANGRY = [r"\bridiculous\b", r"\bfurious\b", r"\bterrible service\b", r"\bunacceptable\b", r"\bsue\b"]
YES = re.compile(r"\b(yes|yeah|yep|yup|correct|that'?s right|sounds good|that works|please do|go ahead|book it|perfect)\b", re.I)
NO = re.compile(r"\b(no|nope|not right|wrong|actually)\b", re.I)


def _any(patterns, text: str) -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in patterns)


def precheck(text: str) -> dict | None:
    """Check the caller's words before the model sees them. Returns an override or None."""
    if _any(EMERGENCY, text):
        return {"rule": "emergency", "handoff": True, "priority": "urgent",
                "say": "That sounds like it needs to be seen today. I'm putting you through to our team right now so they can fit you in. "
                       "If the swelling affects your breathing or swallowing, please hang up and call 911."}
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
    return bool(YES.search(text)) and not re.search(r"\bnot\b", text.lower())


def grounded(reply: str, source: str) -> list:
    """Every price, number and time in a knowledge-base answer must appear in the section it cites."""
    problems = []
    if not source:
        return ["cites a knowledge-base section that doesn't exist"]
    for tok in re.findall(r"\$\d[\d,]*|\b\d{1,2}(?::\d\d)?\s?(?:am|pm)\b|\b\d+\b", reply.lower()):
        if tok.replace(" ", "") not in source.lower().replace(" ", ""):
            problems.append(f"'{tok}' is not in the knowledge base")
    return problems


SPANISH = re.compile(r"\b(hola|quisiera|necesito|cita|limpieza|por favor|habla|español|buenos|buenas|gracias|dentista)\b", re.I)


def language(text: str) -> str:
    """'es' when the caller is speaking Spanish (two or more Spanish words), else 'en'."""
    return "es" if len(SPANISH.findall(text or "")) >= 2 else "en"


LOW_CONFIDENCE = 0.5  # speech-to-text confidence below this is treated as "didn't catch that"
