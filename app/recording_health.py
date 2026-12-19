"""v2.83 (N157): is a recording fit to transcribe? Qt-free. FFmpeg measures a few short samples spread over the file; nothing
is written and the recording is never changed. Only faults worth acting on are named: a file that cannot be read or stops
early, (almost) no sound, sound cut off at the top, one silent channel. Levelling already lifts merely quiet recordings."""
import re
import subprocess
import sys

SAMPLES, SECONDS = 6, 20.0
SILENT, QUIET = -60.0, -45.0     # dB, the loudest sample's average
CLIPPED = 0.002                  # share of samples at the very top
_DURATION = re.compile(r"Duration:\s*(\d+):(\d\d):(\d\d(?:\.\d+)?)")


def _run(args, timeout=60):
    flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}   # no console window
    p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout, **flags)
    return p.returncode, p.stderr.decode("utf-8", "replace")


def duration(text):
    m = _DURATION.search(text or "")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def channels(text):
    """[{"rms", "peak", "clipped"}] per channel from FFmpeg's astats ("Overall" left out)."""
    out, m = [], re.search(r"Number of samples:\s*(\d+)", text or "")   # only said once, under "Overall"
    total = float(m.group(1)) if m else 0.0
    for block in re.split(r"Channel: \d+", text or "")[1:]:
        block = block.split("Overall")[0]
        def value(name):
            m = re.search(rf"{name}:\s*(-?inf|-?\d+(?:\.\d+)?)", block)
            return None if not m else (-120.0 if "inf" in m.group(1) else float(m.group(1)))
        rms, peak, at_top = value("RMS level dB"), value("Peak level dB"), value("Peak count") or 0.0
        if rms is not None:
            out.append({"rms": rms, "peak": peak if peak is not None else rms, "clipped": at_top / total if total and peak is not None and peak > -0.1 else 0.0})
    return out


def measure(path, exe, run=_run):
    """{"seconds", "samples": [[channel, ...] or None (could not be read)]}"""
    _code, text = run([exe, "-hide_banner", "-i", str(path)])
    length = duration(text)
    samples = []
    for i in range(SAMPLES if length > SAMPLES * SECONDS else (1 if length else 0)):
        at = length * (i + 0.5) / SAMPLES if length > SAMPLES * SECONDS else 0.0
        code, text = run([exe, "-hide_banner", "-nostats", "-ss", f"{at:.1f}", "-t", f"{SECONDS:g}", "-i", str(path), "-vn",
                          "-af", "astats", "-f", "null", "-"])
        samples.append(channels(text) if code == 0 and channels(text) else None)
    return {"seconds": length, "samples": samples}


def faults(m):
    """What is wrong, in plain words; [] when the recording is fit."""
    good = [s for s in m["samples"] if s]
    if not m["seconds"] or not good:
        return ["it cannot be read: the file is damaged or not a recording"]
    out = []
    if len(good) < len(m["samples"]):
        out.append(f"{len(m['samples']) - len(good)} of {len(m['samples'])} places in it cannot be read: part of the file may be damaged")
    loudest = max(max(c["rms"] for c in s) for s in good)
    if loudest <= SILENT:
        out.append("there is (almost) no sound in it: was the right microphone recorded?")
    elif loudest <= QUIET:
        out.append("it is very quiet: the microphone was far away or turned down, so expect more wrong words")
    if sum(1 for s in good if max(c["clipped"] for c in s) >= CLIPPED) >= max(2, len(good) // 2):
        out.append("the sound is cut off at the top (too loud for the microphone): turn the recording level down next time")
    if all(len(s) == 2 for s in good) and loudest > SILENT:
        for side, name in ((0, "left"), (1, "right")):
            if all(s[side]["rms"] <= SILENT and s[1 - side]["rms"] > SILENT for s in good):
                out.append(f"its {name} channel is silent: only one side was recorded (it can be transcribed)")
    return out
