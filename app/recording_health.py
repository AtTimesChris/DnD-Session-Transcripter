"""v2.83 (N157): is a recording fit to transcribe? Qt-free. FFmpeg measures a few short samples spread over the file; nothing
is written and the recording is never changed (repair() makes a new file beside it, only after a Yes). Only faults worth acting on are named: a file that cannot be read or stops
early, (almost) no sound, sound cut off at the top, one silent channel. Levelling already lifts merely quiet recordings."""
import re
import subprocess
import sys
from pathlib import Path

SAMPLES, SECONDS = 6, 20.0
SILENT, QUIET = -60.0, -45.0     # dB, the loudest sample's average
CLIPPED = 0.002                  # share of samples at the very top
AGAIN = "copy it again from the phone or recorder it was made on, and play it there first"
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
    length, why = duration(text), ""
    if not length:
        why = unreadable(path, text)
        if not why:   # there is sound, only its length is not written down (stopped before it was finished): try the start
            code, start = run([exe, "-hide_banner", "-nostats", "-t", f"{SECONDS:g}", "-i", str(path), "-vn", "-af", "astats", "-f", "null", "-"])
            heard = channels(start) if code == 0 else []
            return {"seconds": 0.0, "samples": [heard or None], "endless": bool(heard), "why": "" if heard else f"the sound in it is damaged; {AGAIN}"}
    elif "Audio:" not in text:
        return {"seconds": length, "samples": [], "endless": False, "why": "there is no sound track in it, only a picture: choose the file with the sound"}
    samples = []
    for i in range(SAMPLES if length > SAMPLES * SECONDS else (1 if length else 0)):
        at = length * (i + 0.5) / SAMPLES if length > SAMPLES * SECONDS else 0.0
        code, text = run([exe, "-hide_banner", "-nostats", "-ss", f"{at:.1f}", "-t", f"{SECONDS:g}", "-i", str(path), "-vn",
                          "-af", "astats", "-f", "null", "-"])
        samples.append(channels(text) if code == 0 and channels(text) else None)
    return {"seconds": length, "samples": samples, "endless": False, "why": why or f"the sound in it is damaged; {AGAIN}"}


def unreadable(path, text):
    """Why FFmpeg cannot open a file, in plain words with what to try; "" when it can. text: what FFmpeg wrote."""
    if "Input #0" in text:
        return "" if "Audio:" in text else "there is no sound track in it: choose the file with the sound"
    try:
        with open(path, "rb") as f:
            head = f.read(65536)
    except FileNotFoundError:
        return "the file is not there any more"
    except OSError as exc:
        return f"Windows does not let the program read it ({exc.strerror or exc}): is it open elsewhere, or still being copied or downloaded?"
    if not head:
        return f"the file is empty (0 bytes): the copy or download did not finish; {AGAIN}"
    if not any(head):
        return f"it starts with nothing but zeros: the copy did not finish or the disk or card it was on is damaged; {AGAIN}"
    if head[4:8] == b"ftyp" and "moov atom not found" in text:
        return ("the recording was cut off before it was finished: the index that is written at the very end (\u201cmoov\u201d) is missing, because the "
                f"recorder stopped suddenly or the copy did not finish. FFmpeg cannot repair that: {AGAIN}. If that one is broken too, a tool that "
                "rebuilds the index from a good recording of the same recorder (untrunc) may still save it")
    return f"it is not a recording, or its beginning is damaged; {AGAIN}"


def repairable(m):
    """Whether FFmpeg can make a better copy: part of it reads, or it reads but its length is missing."""
    good = [s for s in m["samples"] if s]
    return bool(good) and (bool(m.get("endless")) or len(good) < len(m["samples"]))


def repaired_name(path):
    """A name beside the file that is not taken yet."""
    p = Path(path)
    for n in range(1, 1000):
        out = p.with_name(f"{p.stem} (repaired{'' if n == 1 else ' ' + str(n)}){'.m4a' if p.suffix.lower() in _MP4 else p.suffix}")
        if not out.exists():
            return out
    raise RuntimeError("No free name for the repaired copy.")


_MP4 = (".mp4", ".m4a", ".mov")


def repair(path, exe, run=_run):
    """A NEW file beside the original with the sound that can still be read: first copied as it is, else written again (AAC).
    The original is only read. -> (new path, seconds), or (None, why not) and nothing is left behind."""
    was = measure(path, exe, run)
    if not repairable(was):
        return None, "FFmpeg cannot read enough of it"
    for codec, suffix in ((["-c:a", "copy"], None), (["-c:a", "aac", "-b:a", "128k"], ".m4a")):
        out = repaired_name(path if suffix is None else Path(path).with_suffix(suffix))
        try:
            run([exe, "-hide_banner", "-nostdin", "-n", "-err_detect", "ignore_err", "-fflags", "+genpts+discardcorrupt", "-i", str(path),
                 "-map", "0:a:0", "-vn", *codec, str(out)], 1800)
            now = measure(out, exe, run) if out.is_file() and out.stat().st_size else None
        except (OSError, subprocess.SubprocessError):
            now = None
        if now and now["seconds"] and now["samples"] and all(now["samples"]):
            return out, now["seconds"]
        if out.is_file():
            out.unlink()   # only the copy this call just made
    return None, "the copy FFmpeg made was no better"


def faults(m):
    """What is wrong, in plain words; [] when the recording is fit."""
    good = [s for s in m["samples"] if s]
    if not good or not (m["seconds"] or m.get("endless")):
        return ["it cannot be read: " + (m.get("why") or "the file is damaged or not a recording")]
    out = []
    if m.get("endless"):
        out.append("its length is not written in it: the recorder stopped before it was finished")
    if len(good) < len(m["samples"]):
        out.append(f"{len(m['samples']) - len(good)} of {len(m['samples'])} places in it cannot be read: part of the file is damaged or missing"
                   + (" (it stops early: the copy or the recording did not finish)" if m["samples"][-1] is None and None not in m["samples"][:len(good)] else ""))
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
