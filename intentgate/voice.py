"""Voice front end: microphone -> faster-whisper -> Assistant -> Piper -> speakers.

Runs in its own environment (the speech libraries need Python <= 3.12):
    uv venv -p 3.12 .venv-voice && uv pip install -p .venv-voice/bin/python faster-whisper piper-tts
    .venv-voice/bin/python -m intentgate.voice            # press Enter to talk
    .venv-voice/bin/python -m intentgate.voice --signal   # talk when sent SIGUSR1 (bind a key to:
                                                          #   pkill -USR1 -f intentgate.voice)
Audio goes through PipeWire's pw-record / pw-play. Nothing is recorded to disk.
After the assistant asks something ("For how long?") it listens again without a trigger.
"""
import argparse
import array
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import wave

from .assistant import Assistant, load_config

RATE = 16000
FRAME = 480  # 30 ms
VOICE_DIR = os.path.expanduser("~/.local/share/intentgate/voices")
# what Whisper tends to "hear" in silence or noise
HALLUCINATIONS = {"", "you", "thank you", "thanks for watching", "thank you for watching", "bye", "okay"}


def rms(frame):
    a = array.array("h", frame)
    return math.sqrt(sum(x * x for x in a) / max(len(a), 1)) if a else 0.0


class Mic:
    """Record one utterance: wait for speech, stop after a short silence."""

    def __init__(self, start_timeout=6.0, end_silence=0.8, max_len=12.0, min_level=300.0):
        self.start_timeout, self.end_silence, self.max_len, self.min_level = start_timeout, end_silence, max_len, min_level

    def record(self):
        p = subprocess.Popen(["pw-record", "--rate", str(RATE), "--channels", "1", "--format", "s16", "-"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            frames, noise = [], []
            # 0.3 s to measure the room's noise floor
            for _ in range(10):
                noise.append(rms(p.stdout.read(FRAME * 2)))
            floor = sorted(noise)[len(noise) // 2]
            thresh = max(self.min_level, floor * 3)
            started, quiet, t0 = False, 0.0, time.time()
            while True:
                f = p.stdout.read(FRAME * 2)
                if not f:
                    break
                loud = rms(f) > thresh
                if not started:
                    frames = (frames + [f])[-10:]  # keep 0.3 s before speech starts
                    if loud:
                        started = True
                    elif time.time() - t0 > self.start_timeout:
                        return None
                    continue
                frames.append(f)
                quiet = 0.0 if loud else quiet + FRAME / RATE
                if quiet >= self.end_silence or len(frames) * FRAME / RATE >= self.max_len:
                    break
            return b"".join(frames) if started else None
        finally:
            p.terminate()
            p.wait()


class Ears:
    def __init__(self, model="base.en"):
        from faster_whisper import WhisperModel
        self.m = WhisperModel(model, device="cpu", compute_type="int8")  # leaves the GPU to the LLM

    def text(self, pcm):
        import numpy as np
        audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
        segs, _ = self.m.transcribe(audio, language="en", beam_size=1, vad_filter=True)
        t = " ".join(s.text for s in segs).strip()
        return "" if t.lower().strip(" .!?,") in HALLUCINATIONS else t


class Mouth:
    def __init__(self, voice="en_US-lessac-medium"):
        from piper import PiperVoice
        self.v = PiperVoice.load(os.path.join(VOICE_DIR, voice + ".onnx"))

    def say(self, text):
        if not text:
            return
        with tempfile.NamedTemporaryFile(suffix=".wav", dir=os.environ.get("XDG_RUNTIME_DIR")) as f:
            with wave.open(f.name, "wb") as w:
                self.v.synthesize_wav(text, w)
            subprocess.run(["pw-play", f.name], stderr=subprocess.DEVNULL)


def beep(freq=880, ms=90):
    """Short tone so you know it's listening."""
    n = int(RATE * ms / 1000)
    a = array.array("h", (int(8000 * math.sin(2 * math.pi * freq * i / RATE)) for i in range(n)))
    with tempfile.NamedTemporaryFile(suffix=".wav", dir=os.environ.get("XDG_RUNTIME_DIR")) as f:
        with wave.open(f.name, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
            w.writeframes(a.tobytes())
        subprocess.run(["pw-play", f.name], stderr=subprocess.DEVNULL)


def spoken(r):
    """What to say out loud for a turn result."""
    d = r["decision"]
    if d["kind"] == "act" and not r["ran"]:
        return "I would run " + d["tool"].replace("_", " ") + "."
    say = r["say"].strip()
    if say.startswith("{") or say.startswith("["):  # raw JSON from a tool
        return "Done."
    first = say.split("\n")[0]
    return first[:220]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="intentgate.voice")
    ap.add_argument("--config")
    ap.add_argument("--model", help="Ollama model")
    ap.add_argument("--execute", action="store_true", help="really run tools (default: dry run)")
    ap.add_argument("--signal", action="store_true", help="listen on SIGUSR1 instead of Enter")
    ap.add_argument("--whisper", default="base.en")
    ap.add_argument("--voice", default="en_US-lessac-medium")
    ap.add_argument("--no-servers", action="store_true")
    ap.add_argument("--wav", nargs="+", help="test mode: use these 16 kHz mono WAV files instead of the mic, print instead of speaking")
    a = ap.parse_args(argv)

    cfg = dict(load_config(a.config))
    if a.model:
        cfg["model"] = a.model
    if a.no_servers:
        cfg["servers"] = {}
    log = (lambda *x: print(*x, file=sys.stderr, flush=True))
    log("[voice] loading speech models...")
    ears = Ears(a.whisper)
    mouth = None if a.wav else Mouth(a.voice)
    bot = Assistant(cfg, log=log)
    bot.warm()
    log(f"[voice] ready. {'EXECUTING tools' if a.execute else 'dry run'}.")

    def turn(pcm):
        t0 = time.time()
        text = ears.text(pcm)
        t1 = time.time()
        if not text:
            log("[voice] (heard nothing)")
            return None
        r = bot.handle(text, execute=a.execute)
        t2 = time.time()
        out = spoken(r)
        log(f"[voice] heard {text!r} ({t1 - t0:.1f}s) -> {r['decision']['kind']} ({t2 - t1:.1f}s): {out}")
        print(json.dumps({"heard": text, "say": out, "decision": r["decision"], "stt_s": round(t1 - t0, 2),
                          "think_s": round(t2 - t1, 2)}), flush=True)
        if mouth:
            mouth.say(out)
        return r

    try:
        if a.wav:
            for path in a.wav:
                with wave.open(path) as w:
                    turn(w.readframes(w.getnframes()))
            return
        mic = Mic()
        go = threading.Event()
        if a.signal:
            signal.signal(signal.SIGUSR1, lambda *_: go.set())
            log(f"[voice] waiting for SIGUSR1 (pid {os.getpid()})")
        while True:
            if a.signal:
                go.wait()
                go.clear()
            else:
                input("[voice] press Enter and speak... ")
            follow = True
            while follow:  # keep listening while the assistant is waiting for an answer
                beep()
                pcm = mic.record()
                if pcm is None:
                    log("[voice] (no speech)")
                    break
                r = turn(pcm)
                follow = bool(r and bot.pending)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        bot.close()


if __name__ == "__main__":
    main()
