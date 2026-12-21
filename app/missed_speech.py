"""v2.83 (idea C5): speech nobody wrote down. Qt-free; the listening is done by range_transcribe.RangeTranscriptionWorker.

Identify speakers marks where someone is talking. A stretch of that with no transcript line over it is speech Whisper left
out, often a short answer while someone else talks. Measured on a fully Reviewed session: 192 such stretches, and 103 of
the 160 lines added there by hand lay in them.

Nothing is added by itself: what is heard is offered as lines to tick, and the added lines are not ticked Reviewed."""
import re
from difflib import SequenceMatcher

from .quality import looks_repetitive

LEAST = 0.6          # seconds of speech: shorter is a breath or "mm"
COVERED = 0.2        # a stretch with more than this share under lines is not missing
EDGE = 0.4           # extra sound given to Whisper on each side
SECONDS_PER_PIECE = 0.6   # on the RTX 3080 (for the estimate shown before starting)
LISTEN = {"vad_filter": False, "temperature": 0.0, "beam_size": 5, "hotwords": None}   # the hint sentence comes back as words in very short clips
# what Whisper writes when it hears next to nothing, and answers that add little: offered without a tick
_LITTLE = re.compile(r"^\W*(?:(?:thank you|thanks for watching|you|yeah|yep|yes|no|nah|oh|ooh|ah|uh|um|hm+|mm+|mhm|okay|ok|right|so|and|the|i|bye|huh|what|well|"
                     r"aw+|hey|sure|cool|nice|wow|ha+|he+h|heh|sh+|then|but)\W*)+$", re.I)
_WORD = re.compile(r"[a-z0-9']+")


def _words(text):
    return _WORD.findall(str(text or "").casefold().replace("’", "'"))


def _turn(t):
    return (float(t["start"]), float(t["end"]), str(t.get("speaker_id") or t.get("speaker") or "")) if isinstance(t, dict) else \
        (float(t[0]), float(t[1]), str(t[2]) if len(t) > 2 else "")


def spans(turns, segments, least=LEAST):
    """[(start, end, voice group)] of the stretches of speech with (almost) no line over them, in time order."""
    lines = sorted((float(s.get("start") or 0), float(s.get("end") or 0)) for s in segments if str(s.get("text") or "").strip())
    joined = []
    for a, b, who in sorted(_turn(t) for t in turns or ()):
        if joined and joined[-1][2] == who and a - joined[-1][1] <= 0.4:
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b, who])
    out, i = [], 0
    for a, b, who in joined:
        if b - a < least:
            continue
        while i < len(lines) and lines[i][0] < a - 60:   # lines are never longer than a minute
            i += 1
        under, at = 0.0, a
        for x, y in lines[i:]:
            if x >= b:
                break
            x = max(x, at)   # two lines over each other count once
            if min(y, b) > x:
                under += min(y, b) - x; at = max(at, min(y, b))
        if under < COVERED * (b - a):
            out.append((round(a, 2), round(b, 2), who))
    return out


def not_heard_yet(found, segments):
    """The stretches left when the ones between two Reviewed lines are taken out: you listened there already."""
    lines = sorted((float(s.get("start") or 0), float(s.get("end") or 0), bool(s.get("speaker_confirmed"))) for s in segments)
    out = []
    for a, b, who in found:
        before = [x for x in lines if x[0] <= a][-1:]
        after = [x for x in lines if x[0] > a][:1]
        if not (before and after and before[0][2] and after[0][2]):
            out.append((a, b, who))
    return out


def clips_for(found):
    return [(max(0.0, a - EDGE), b + EDGE) for a, b, _w in found]


def heard_lines(found, clips, segments):
    """What was heard in each stretch: [{"start", "end", "group", "text", "little", "words"}]. Words outside the stretch
    belong to the lines beside it; words the lines right there already have are left out."""
    by_start = {round(c["clip_start"], 2): c for c in clips}
    out = []
    for a, b, who in found:
        clip = by_start.get(round(max(0.0, a - EDGE), 2))
        words = [w for s in (clip or {}).get("segments") or [] for w in s.get("words") or [] if a - 0.25 <= (w["start"] + w["end"]) / 2 <= b + 0.25]
        text = " ".join("".join(str(w.get("word") or "") for w in words).split())
        mine = _words(text)
        if not mine:
            continue
        if looks_repetitive(text) or _counting(mine):
            continue   # Whisper going round in circles on noise
        near = [_words(s.get("text")) for s in segments if float(s.get("start") or 0) < b + 2 and float(s.get("end") or 0) > a - 2]
        if any(_inside(mine, n) for n in near):
            continue
        out.append({"start": max(a, round(words[0]["start"], 2)), "end": max(min(b, round(words[-1]["end"], 2)), max(a, round(words[0]["start"], 2)) + 0.2),
                    "group": who, "text": text, "words": words, "little": bool(_LITTLE.match(text))})
    return without_repeats(out, segments)


def _over(a, b):
    """Seconds two lines share."""
    return min(float(a["end"]), float(b["end"])) - max(float(a["start"]), float(b["start"]))


def repeats(h, segments):
    """Whether a line lying over this one has (nearly) all of its words already."""
    from .crosstalk import plain
    beside = [s for s in segments if _over(h, s) > 0]
    mine = plain(h.get("text")) if beside else []
    return bool(mine) and any(_inside(mine, plain(s.get("text"))) for s in beside)


def _trimmed(h, segments):
    """h without the words at its start or end that a whole line lying over it there has ("…as two. Two days." beside the line
    "Two days."); None when nothing is left."""
    text, words = str(h.get("text") or "").split(), list(h.get("words") or [])
    if len(words) != len(text):
        return h   # no times per word: left as it is
    norm = lambda w: "".join(_words(w))
    beside = [s for s in segments if _over(h, s) > 0]
    lines = [[x for x in map(norm, str(s.get("text") or "").split()) if x] for s in beside]
    changed = True
    while changed and words:
        changed = False
        said = [norm(w) for w in text]
        for line, s in zip(lines, beside):
            n = len(line)
            if not n or n > len(said):
                continue
            if said[-n:] == line and float(words[-n]["start"]) >= float(s["start"]) - 1.0:
                text, words, changed = text[:-n], words[:-n], True
            elif said[:n] == line and float(words[n - 1]["end"]) <= float(s["end"]) + 1.0:
                text, words, changed = text[n:], words[n:], True
            if changed:
                break
    if len(words) == len(h.get("words") or []):
        return h
    if not words:
        return None
    start = max(float(h["start"]), float(words[0]["start"]))
    return dict(h, text=" ".join(text), words=words, start=start, end=max(min(float(h["end"]), float(words[-1]["end"])), start + 0.2),
                little=bool(h.get("little")) or is_little(" ".join(text)))


def without_repeats(heard, segments):
    """v2.83: the lines worth offering: not what a line lying over them has already, whole or at either end, and not the same
    words twice in the list itself (both Whisper and the second voice heard them: Whisper's stay)."""
    from bisect import bisect_left
    out, lines = [], sorted(segments, key=lambda s: float(s["start"]))
    starts = [float(s["start"]) for s in lines]
    for h in sorted(heard, key=lambda h: bool(h.get("over"))):
        near = lines[bisect_left(starts, float(h["start"]) - 120):bisect_left(starts, float(h["end"]))]   # no line is that long
        h = None if repeats(h, near) else _trimmed(h, near)
        if h is not None and not repeats(h, out):
            out.append(h)
    return sorted(out, key=lambda h: h["start"])


def is_little(text):
    """A yes, an okay, a laugh: seldom worth a line."""
    return bool(_LITTLE.match(str(text or "")))


def still_missing(heard, segments):
    """Lines kept from an earlier listen that nothing has been written over since."""
    open_spans = spans([(h["start"], h["end"], "") for h in heard], segments, least=0.0)
    def written(h):   # v2.83: a second voice always has a line beside it: it is done when its words are there
        return any(_inside(_words(h["text"]), _words(s.get("text"))) for s in segments if float(s.get("start") or 0) < h["end"] + 2 and float(s.get("end") or 0) > h["start"] - 2)
    return without_repeats([h for h in heard if (not written(h) if h.get("over") else False)
                            or any(a <= h["start"] + 0.01 and h["end"] - 0.01 <= b for a, b, _w in open_spans)], segments)


def new_lines(chosen, speakers):
    """The ticked lines as transcript lines, not Reviewed. speakers: the ids of this transcript; a voice group that is not
    one of them gives no speaker."""
    import uuid
    return [{"_edit_id": str(uuid.uuid4()), "start": h["start"], "end": h["end"], "speaker_id": h["group"] if h["group"] in speakers else "",
             "text": h["text"], "words": h.get("words") or [], "speaker_confirmed": False, "confirmed_voice_sample": False} for h in chosen]


def _counting(words):
    """"One, two, three, four…": what Whisper makes of some noises."""
    n = [int(w) for w in words if w.isdigit()]
    return len(n) >= 8 and all(b == a + 1 for a, b in zip(n, n[1:]))


def _inside(mine, line):
    """Whether the words heard are (nearly) all in the line beside it already."""
    if not line:
        return False
    n = sum(m.size for m in SequenceMatcher(None, mine, line, autojunk=False).get_matching_blocks())
    return n / len(mine) >= 0.75
