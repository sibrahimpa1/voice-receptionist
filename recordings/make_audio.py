"""Renders the sample calls to audio for the demo's call player (macOS: uses `say` and `afconvert`).

Each line is spoken by a synthetic voice, the agent's pause before answering is that turn's latency,
silence is silence, a keypad press is a real DTMF tone, a noisy line gets line noise, and a caller who
cuts in stops the agent mid-sentence. Output: recordings/audio/<id>.m4a plus index.json with the
waveform peaks and where each transcript line starts and ends, so the page can follow along.

    python recordings/make_audio.py
"""
from __future__ import annotations

import array
import json
import math
import random
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from voicedesk.evals import run_day  # noqa: E402

RATE = 16000
OUT = ROOT / "recordings" / "audio"
AGENT = {"en": "Samantha", "es": "Mónica"}
CALLERS = ["Reed (English (US))", "Shelley (English (US))", "Daniel", "Sandy (English (US))", "Karen", "Eddy (English (US))", "Moira"]
DTMF = {"1": (697, 1209), "2": (697, 1336), "0": (941, 1336)}


def speak(text: str, voice: str, tmp: Path) -> array.array:
    f = tmp / "line.wav"
    subprocess.run(["say", "-v", voice, "-o", str(f), "--file-format=WAVE", f"--data-format=LEI16@{RATE}", text], check=True)
    with wave.open(str(f)) as w:
        a = array.array("h", w.readframes(w.getnframes()))
    return a


def silence(sec: float) -> array.array:
    return array.array("h", [0] * int(sec * RATE))


def tone(digit: str, sec: float = 0.25) -> array.array:
    f1, f2 = DTMF[digit]
    return array.array("h", [int(6000 * (math.sin(2 * math.pi * f1 * i / RATE) + math.sin(2 * math.pi * f2 * i / RATE)))
                             for i in range(int(sec * RATE))])


def noisy(a: array.array, rng: random.Random) -> array.array:
    return array.array("h", [max(-32767, min(32767, int(x * 0.55 + rng.gauss(0, 2200)))) for x in a])


def render(call: dict, voice: str, tmp: Path) -> tuple:
    rng = random.Random(call["id"])
    audio, segs, line = array.array("h"), [], 0
    lines = [e for e in call["events"] if e["who"] in ("caller", "agent")]
    for k, e in enumerate(lines):
        line += 1
        if e["who"] == "agent":
            lat = e.get("latency") or {}
            audio.extend(silence(((lat.get("stt") or 0) + lat.get("llm", 0) + lat.get("tools", 0) + (lat.get("tts") or 0)) / 1000))
            seg = speak(e["text"], AGENT["es" if e.get("lang") == "es" else "en"], tmp)
            if e.get("interrupted"):
                cut = e.get("cut_at", int(len(e["text"]) * 0.6)) / max(len(e["text"]), 1)
                seg = seg[: int(len(seg) * min(cut + 0.04, 1))]
        else:
            audio.extend(silence(0.1 if e.get("barge_in") else 0.45))
            if e.get("silence"):
                seg = silence(3.5)
            elif e.get("hidden"):  # a date of birth or a code is masked in the audio, as it is in the transcript
                seg = array.array("h", [int(2600 * math.sin(2 * math.pi * 440 * i / RATE)) for i in range(int(1.4 * RATE))])
            elif e.get("digits"):
                seg = tone(str(e["digits"])) + silence(0.2)
            else:
                v = "Paulina" if call.get("lang") == "es" else voice
                seg = speak(e["text"].replace("...", ","), v, tmp)
                if (e.get("confidence") or 1) < 0.5:
                    seg = noisy(seg, rng)
        start = len(audio) / RATE
        audio.extend(seg)
        segs.append({"line": line, "start": round(start, 2), "end": round(len(audio) / RATE, 2)})
    audio.extend(silence(0.6))
    n = 220
    step = max(len(audio) // n, 1)
    peaks = [round(max((abs(x) for x in audio[i * step:(i + 1) * step]), default=0) / 32767, 3) for i in range(n)]
    return audio, {"duration": round(len(audio) / RATE, 2), "peaks": peaks, "segments": segs}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    index = {}
    day = run_day()
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        for i, call in enumerate(sorted(day["calls"], key=lambda c: c["id"])):
            audio, meta = render(call, CALLERS[i % len(CALLERS)], tmp)
            wav = tmp / "call.wav"
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(audio.tobytes())
            subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", "32000", str(wav), str(OUT / f"{call['id']}.m4a")], check=True)
            index[call["id"]] = meta
            print(call["id"], meta["duration"], "s")
    (OUT / "index.json").write_text(json.dumps(index))


if __name__ == "__main__":
    main()
