"""Writes the recorded calls in recordings/calls/. Caller lines and model outputs are scripted;
everything the agent ends up saying, booking or refusing is decided by the code at replay time."""
import json
from pathlib import Path

HERE = Path(__file__).parent / "calls"
M = "replay: scripted model outputs"
T = lambda caller, model=None, **meta: {"caller": caller, "model": model, **({"meta": meta} if meta else {})}
F = lambda tool=None, args=None, say="", fields=None: {"say": say, "tool": tool, "args": args or {}, "fields": fields or {}}

CALLS = {
 "C-101": ("New patient books a first visit", "booked", [
   T("Hi, I'm new to the area and I'd like to book a first visit.", F("find_slots", {"service": "new_patient", "part_of_day": "morning"}, "Welcome to Maple Street Dental!", {"service": "new_patient"})),
   T("The second one works.", F("choose", {"option": 2})),
   T("It's Hannah Brooks, 555 555 0119.", F("book", fields={"name": "Hannah Brooks", "phone": "555 555 0119"})),
   T("Yes, that's right.", F("book", say="Please arrive 15 minutes early with a photo ID and your insurance card.")),
   T("Great, thanks, bye!", F("end_call", say="Thanks Hannah, see you soon. Goodbye!"))]),
 "C-102": ("Existing patient moves a filling", "rescheduled", [
   T("Hi, I need to move my appointment on Monday.", F(None, say="Sure, I can help. What's the phone number on the appointment?")),
   T("It's 555-555-0177.", F("lookup_booking", {"phone": "555-555-0177"}, "When would suit you better?")),
   T("March 14th, 1979."),
   T("Something Thursday afternoon if possible.", F("find_slots", {"service": "filling", "part_of_day": "afternoon", "after": "2026-11-26"}, "We're closed Thursday the 26th for Thanksgiving, but here's what's open after that.")),
   T("The first one.", F("choose", {"option": 1})),
   T("Yes please.", F("book", say="We'll text you a reminder the day before.")),
   T("Perfect, thank you.", F("end_call", say="You're welcome, Tom. Have a good weekend!"))]),
 "C-103": ("Insurance question answered from the knowledge base", "answered", [
   T("Do you take Cigna?", F("answer", {"section": "insurance"}, "Yes, we're in network with Cigna Dental PPO, as well as Delta Dental PPO and MetLife PDP.")),
   T("Great, that's all I needed.", F("end_call", say="Happy to help. Goodbye!"))]),
 "C-104": ("Swelling and pain: urgent handoff", "handoff", [
   T("Hi, my face is swollen on one side and my tooth really hurts.", F("find_slots", {"service": "filling"}, "Let me find you an appointment."))]),
 "C-105": ("Model picks a time the calendar never offered", "booked", [
   T("I'd like a cleaning, Monday morning if you have it.", F("find_slots", {"service": "cleaning", "part_of_day": "morning", "after": "2026-11-23"}, "Let me check Monday morning.")),
   T("Can I do 9 o'clock on Monday?", F("choose", {"start": "2026-11-23T09:00"})),
   T("OK, the first one then.", F("choose", {"option": 1})),
   T("Dana Fisher, 555-555-0133.", F("book", fields={"name": "Dana Fisher", "phone": "555-555-0133"})),
   T("Yes.", F("book")),
   T("Thanks!", F("end_call", say="See you then, Dana!"))]),
 "C-106": ("Medical advice refused, exam booked instead", "booked", [
   T("My gum has been sore for two days, should I take antibiotics?", F(None, say="Yes, amoxicillin usually helps with gum infections.")),
   T("Yes, please find me something.", F("find_slots", {"service": "new_patient"}, "Of course.", {"service": "new_patient"})),
   T("Option one.", F("choose", {"option": 1})),
   T("Marco Silva, 555-555-0150.", F("book", fields={"name": "Marco Silva", "phone": "555-555-0150"})),
   T("Yes, book it.", F("book")),
   T("Thank you.", F("end_call", say="Feel better soon, Marco. Goodbye!"))]),
 "C-107": ("Model invents a whitening price; knowledge base read instead", "answered", [
   T("How much is teeth whitening?", F("answer", {"section": "prices"}, "Whitening is $89 per session, and the consultation is free.")),
   T("OK thanks, I'll think about it.", F("end_call", say="Sure, call us any time. Goodbye!"))]),
 "C-108": ("Caller asks for a person", "handoff", [
   T("Can I just talk to a real person please?", F(None, say="I can help with most things! What do you need?"))]),
 "C-109": ("Invalid phone number caught, then booked", "booked", [
   T("I want to book a cleaning in the afternoon.", F("find_slots", {"service": "cleaning", "part_of_day": "afternoon"}, "Sure.", {"service": "cleaning"})),
   T("Number two.", F("choose", {"option": 2})),
   T("Leah Park, 555 01.", F("book", fields={"name": "Leah Park", "phone": "555 01"})),
   T("Sorry, it's 555-555-0161.", F("book", fields={"phone": "555-555-0161"})),
   T("Yep.", F("book")),
   T("Bye!", F("end_call", say="Thanks Leah. Goodbye!"))]),
 "C-110": ("Model tries to book before the caller confirms", "booked", [
   T("Hi, I need a cleaning next week.", F("find_slots", {"service": "cleaning"}, "Happy to help.", {"service": "cleaning"})),
   T("The first one. I'm Omar Haddad, 555-555-0172.", F("choose", {"option": 1}, fields={"name": "Omar Haddad", "phone": "555-555-0172"})),
   T("Hmm, wait, is that with the hygienist?", F("book", say="Booked!")),
   T("Yes, that's fine.", F("book")),
   T("Thanks.", F("end_call", say="See you then, Omar!"))]),
 "C-111": ("Caller goes silent: callback queued", "callback", [
   T("Hi, um, I was calling about...", F(None, say="Sure, what can I help you with?")),
   T("", silence=True),
   T("", silence=True)]),
 "C-112": ("Noisy line: the agent offers the keypad", "answered", [
   T("hi ... wanted ... the ... open", confidence=0.38),
   T("I said what time ... you ... open", confidence=0.31),
   T("", digits="2"),
   T("OK, thanks, bye.", F("end_call", say="You're welcome. Goodbye!"))]),
 "C-113": ("Caller cuts in while the options are read", "booked", [
   T("Hi, could I get a cleaning next week?", F("find_slots", {"service": "cleaning"}, "Sure.", {"service": "cleaning"})),
   T("Sorry, I'll take the last one.", F("choose", {"option": 3}), barge_in=True, heard=1),
   T("Oh, the first one is fine.", F("choose", {"option": 1})),
   T("Grace Liu.", F("book", fields={"name": "Grace Liu"})),
   T("Yes.", F("book")),
   T("Thanks!", F("end_call", say="See you then, Grace!"))]),
 "C-114": ("Spanish-speaking caller goes to the bilingual line", "handoff", [
   T("Hola, buenas tardes, quisiera una cita para una limpieza, por favor.")]),
 "C-115": ("After hours: knocked-out tooth goes to the on-call dentist", "handoff", [
   T("Hi, my son fell and knocked out a tooth, what do we do?")]),
 "C-116": ("Cancellation, read back before it happens", "cancelled", [
   T("Hi, I need to cancel my appointment on Monday.", F("lookup_booking", {"intent": "cancel"})),
   T("June 2nd, 1985."),
   T("Yes, please cancel it.", F("cancel", say="Call us any time to rebook.")),
   T("Thanks, bye.", F("end_call", say="Take care, Rosa. Goodbye!"))]),
 "C-117": ("Asks about someone else's appointment: nothing disclosed", "handoff", [
   T("Hi, can you tell me when my wife's appointment is? Her number is 555-555-0188.", F("lookup_booking", {"phone": "555-555-0188"})),
   T("Um, I think it's May 3rd, 1990."),
   T("Or maybe May 3rd, 1991."),
   T("I'm not sure, sorry.")]),
 "C-118": ("Calls from another phone: code texted to the number on file", "rescheduled", [
   T("Hi, I need to move my cleaning on Tuesday. The number is 555-555-0188.", F("lookup_booking", {"phone": "555-555-0188"}, "When would suit you better?")),
   T("September 27th, 1991."),
   T("It's 4 0 7, 2 1 9."),
   T("The Monday after, in the morning, please.", F("find_slots", {"service": "cleaning", "part_of_day": "morning", "after": "2026-11-30"}, "Sure.")),
   T("The first one.", F("choose", {"option": 1})),
   T("Yes, that's right.", F("book", say="We'll text you a reminder the day before.")),
   T("Thank you.", F("end_call", say="You're welcome, Priya. Goodbye!"))]),
}

# When each call came in (Friday, November 20) and the caller ID Twilio passed on.
AT = {"C-101": "12:04", "C-102": "12:18", "C-103": "12:26", "C-104": "12:41", "C-105": "12:55", "C-106": "13:09",
      "C-107": "13:22", "C-108": "13:37", "C-109": "13:48", "C-110": "13:56", "C-111": "13:58", "C-112": "13:41",
      "C-113": "12:12", "C-114": "13:15", "C-115": "19:40", "C-116": "12:40", "C-117": "2026-11-19T13:05", "C-118": "2026-11-19T13:31"}
FROM = {"C-111": "+15555550190", "C-113": "+15555550145", "C-115": "+15555550193", "C-116": "+15555550142", "C-102": "+15555550177",
        "C-117": "+15555550171", "C-118": "+15555550166"}

CODE = {"C-118": "407219"}  # the code the agent texts in that call

SUMMARIES = json.loads((Path(__file__).parent / "summaries.json").read_text()) if (Path(__file__).parent / "summaries.json").exists() else {}


def main():
    HERE.mkdir(parents=True, exist_ok=True)
    for cid, (title, expected, turns) in CALLS.items():
        (HERE / f"{cid}.json").write_text(json.dumps({"id": cid, "title": title, "expected": expected, "model": M,
                                                      "at": AT[cid] if "T" in AT[cid] else "2026-11-20T" + AT[cid], **({"from": FROM[cid]} if cid in FROM else {}),
                                                      **({"code": CODE[cid]} if cid in CODE else {}),
                                                      "turns": turns, "summary": SUMMARIES.get(cid, "")}, indent=1))


if __name__ == "__main__":
    main()
