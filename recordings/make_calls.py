"""Writes the recorded calls in recordings/calls/. Caller lines and model outputs are scripted;
everything the agent ends up saying, booking or refusing is decided by the code at replay time."""
import json
from pathlib import Path

HERE = Path(__file__).parent / "calls"
M = "replay: scripted model outputs"
T = lambda caller, model=None: {"caller": caller, "model": model}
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
}

SUMMARIES = json.loads((Path(__file__).parent / "summaries.json").read_text()) if (Path(__file__).parent / "summaries.json").exists() else {}


def main():
    HERE.mkdir(parents=True, exist_ok=True)
    for cid, (title, expected, turns) in CALLS.items():
        (HERE / f"{cid}.json").write_text(json.dumps({"id": cid, "title": title, "expected": expected, "model": M,
                                                      "turns": turns, "summary": SUMMARIES.get(cid, "")}, indent=1))


if __name__ == "__main__":
    main()
