"""v2.82 (idea C1): listen again for roll numbers Whisper never wrote. Qt-free; the listening itself is done by
range_transcribe.RangeTranscriptionWorker.

Measured on Session 6 (fully Reviewed), 17 Dec 2026: of the numbers on lines rolls are read from, 5 of 123 that Whisper
wrote were wrong, but 21 of 145 were not written at all ("Nat 20." came out as "Not plenty."). So this looks for missing
numbers, it does not check the written ones. Short pieces around roll talk, with a hint full of numbers, brought back 8 of
the 21: 37 numbers were offered, 17 of them really said; of the 21 heard twice (again without the hint) 13 were.

Nothing is changed or added by itself: the numbers are offered in Possible rolls.
"""
import re

from .transcript_eval import words_of

HINT = "I rolled a 17, plus 5, so that's 22. Nat 20! That's 14 damage."   # sets the style: numbers as digits
CUE = re.compile(r"\b(roll\w*|check|saves?|saving|hits?|damage|initiative|nat\w*|advantage|disadvantage|dc|d\d+|plus|persuasion|"
                 r"perception|stealth|insight|investigation|athletics|acrobatics|arcana)\b", re.I)
BEFORE, AFTER = 3.0, 10.0   # seconds listened to around a line with roll talk
PIECE, EDGE = 7.0, 1.5      # length of one piece, and the extra sound given on each side of it
NEAR = 2.5                  # a number already written this close is the same number
SAME = 10.0   # v2.88: the same number this close (s) is offered once
LEAST, MOST = 3, 60         # 1 and 2 are nearly always "one of them"; over 60 is hardly ever one roll
SECONDS_PER_PIECE = 1.2     # on the RTX 3080 (for the estimate shown before starting)
LISTEN = {"vad_filter": False, "temperature": 0.0, "hotwords": HINT, "beam_size": 5}
AGAIN = {"vad_filter": False, "temperature": 0.0, "hotwords": None, "beam_size": 10}


def _span(seg):
    a = float(seg.get("start") or 0)
    return a, max(a, float(seg.get("end") or a))


def pieces(segments):
    """(start, end) of every short piece to listen to: around lines with roll talk, leaving out pieces where every line
    is Reviewed (you have heard those)."""
    spans = []
    for s in segments:
        a, b = _span(s)
        if CUE.search(str(s.get("text") or "")) and b - a < 30:
            spans.append((max(0.0, a - BEFORE), b + AFTER))
    joined = []
    for a, b in sorted(spans):
        if joined and a <= joined[-1][1] + 1:
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b])
    lines = sorted((*_span(s), bool(s.get("speaker_confirmed"))) for s in segments)
    out = []
    for a, b in joined:
        while a < b:
            end = min(b, a + PIECE)
            inside = [r for x, y, r in lines if x < end and y > a]
            if end - a >= 1.0 and not (inside and all(inside)):
                out.append((round(a, 2), round(end, 2)))
            a += PIECE
    return out


def clips_for(parts):
    return [(max(0.0, a - EDGE), b + EDGE) for a, b in parts]


def no_counting(items, key=lambda x: x, run=5, gap=3.0):
    """items without the ones Whisper counted up by itself on noise ("3, 4, 5, 6…" up to 46 was offered in one session, all on
    the same few lines). key(item) -> (time, number). A run: `run` or more numbers, each 1 or 2 up and at most `gap` s later."""
    items, out, going = sorted(items, key=key), [], []
    for x in items:
        if going and not (key(x)[0] - key(going[-1])[0] <= gap and 1 <= key(x)[1] - key(going[-1])[1] <= 2):
            out += going if len(going) < run else []
            going = []
        going.append(x)
    return out + (going if len(going) < run else [])


def _numbers(clip):
    """[(time, number)] in a clip's words, without counting."""
    out = []
    for seg in clip.get("segments") or []:
        for w in seg.get("words") or []:
            out += [((w["start"] + w["end"]) / 2, int(x)) for x in words_of(w.get("word")) if x.isdigit()]
    return no_counting(out)


def _written(segments):
    return [(*_span(s), int(x)) for s in segments for x in words_of(s.get("text")) if x.isdigit()]


def new_numbers(parts, clips, segments):
    """Numbers heard that the transcript does not have nearby: [{"t", "n", "again": False}], each once."""
    written, out = _written(segments), []
    by_start = {round(c["clip_start"], 2): c for c in clips}
    for a, b in parts:
        for t, n in _numbers(by_start.get(round(max(0.0, a - EDGE), 2)) or {}):
            if not (a <= t < b and LEAST <= n <= MOST):
                continue   # the edges belong to the pieces beside this one
            if any(x - NEAR <= t <= y + NEAR and n == m for x, y, m in written):
                continue
            if not any(o["n"] == n and abs(o["t"] - t) < 4 for o in out):
                out.append({"t": round(t, 1), "n": n, "again": False})
    return no_counting(out, _when)


def _when(f):
    return float(f["t"]), int(f["n"])


def again_clips(found):
    """Two clips per number (4 s and 2 s each side) for the second listen."""
    return [(max(0.0, f["t"] - pad), f["t"] + pad) for f in found for pad in (4.0, 2.0)]


def mark_again(found, clips):
    """found with "again" True where the second listen (no hint) heard the same number."""
    out = []
    for k, f in enumerate(found):
        want = {(round(a, 2), round(b, 2)) for a, b in again_clips([f])}
        heard = {n for c in clips if (round(c["clip_start"], 2), round(c["clip_end"], 2)) in want for _t, n in _numbers(c)}
        out.append(dict(f, again=f["n"] in heard))
    return out


def candidates(found, segments, dismissed=(), rolls=()):
    """The found numbers as Possible rolls rows (see possible_rolls.possible_rolls). Left out: dismissed ones, ones the
    transcript has by now, and ones a roll (rolls: [(start, total)]) already stands for."""
    written = _written(segments)
    done = [(float(t), int(n)) for t, n in rolls if n]   # v2.88: rolls (total and die), numbers offered from the text, and ones you dismissed
    done += [(float(k.split("|")[1]), int(k.split("|")[2])) for k in dismissed or () if str(k).startswith("heard|")]
    lines = [s for s in segments if str(s.get("text") or "").strip()]
    out = []
    for f in sorted(no_counting(found or [], _when), key=lambda f: not f.get("again")):   # heard twice first: that one stays
        t, n = float(f["t"]), int(f["n"])
        key = f"heard|{t:.1f}|{n}"
        if not lines or any(x - NEAR <= t <= y + NEAR and n == m for x, y, m in written):
            continue
        if any(m == n and abs(x - t) <= SAME for x, m in done):
            continue
        done.append((t, n))
        line = min(lines, key=lambda s: (max(_span(s)[0] - t, t - _span(s)[1], 0.0), _span(s)[1] - _span(s)[0]))
        out.append({"key": key, "start": max(0.0, t - 2), "end": t + 2, "edit_id": line.get("_edit_id"),
                    "speaker_id": line.get("speaker_id") or "", "text": str(line.get("text") or ""), "number": n,
                    "score": 8.0 if f.get("again") else 1.0, "why": "heard when listening again" + (", twice" if f.get("again") else ", once"),
                    "reviewed": bool(line.get("speaker_confirmed")), "probably": "", "heard": True})
    out.sort(key=lambda c: (-c["score"], c["start"]))
    return out
