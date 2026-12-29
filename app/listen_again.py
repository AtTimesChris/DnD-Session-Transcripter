"""v2.126: a short stretch heard again by Whisper in several ways, set beside the transcript. Qt-free.

One answer for a line, for a gap and for the lines around a roll: other words for a line there is, and words said where there is no line. Nothing is
changed by it: each is offered."""
from difflib import SequenceMatcher

from . import missed_speech as ms
from .quality import looks_repetitive
from .range_transcribe import normalised

LONGEST = 60.0       # a stretch heard several ways at once
PAD = 2.0            # extra sound on each side, so the first and last word are heard whole


def stretch(start, end):
    """The stretch that is listened to: at most LONGEST seconds."""
    start = max(0.0, float(start)); end = float(end)
    if not end - start >= 0.3:
        raise ValueError("That is too short to listen to again.")
    return start, min(end, start + LONGEST)


def voice_at(turns, a, b):
    """The voice group that talks most between a and b, or ""."""
    share = {}
    for t in turns or ():
        x, y, who = ms._turn(t)
        both = min(y, b) - max(x, a)
        if both > 0:
            share[who] = share.get(who, 0) + both
    return max(share, key=share.get) if share else ""


def _share(text, near):
    """How much of these words the lines around them have already, 0 to 1."""
    mine = ms._words(text)
    line = [w for s in near for w in ms._words(s["text"])]
    return sum(m.size for m in SequenceMatcher(None, mine, line, autojunk=False).get_matching_blocks()) / len(mine) if mine else 1.0


def _placed(words, lines):
    """Which line each word heard belongs to: read against the lines in order, as time alone cuts words off at their edges. None: said between lines."""
    heard = ["".join(ms._words(w.get("word"))) for w in words]
    said = [(x, n) for n, s in enumerate(lines) for x in ms._words(s["text"])]
    mid = lambda w: (float(w["start"]) + float(w["end"])) / 2
    away = lambda w, n: max(0.0, float(lines[n]["start"]) - mid(w), mid(w) - float(lines[n]["end"]))
    out = [None] * len(words)
    for op, i, j, x, y in SequenceMatcher(None, [w for w, _n in said], heard, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(j - i):
                out[x + k] = said[i + k][1]
        elif op in ("replace", "insert"):
            beside = {said[k][1] for k in (i - 1, j) if 0 <= k < len(said)}
            its = {n for _w, n in said[i:j]} or (beside if len(beside) == 1 or y - x < 2 else set())
            for k in range(x, y):
                near = min(its, key=lambda n: away(words[k], n), default=None)
                out[k] = near if near is not None and (away(words[k], near) <= 0.4 or len(beside) == 1 and i == j) else None
            k = x   # a sentence stays whole: not its last word in the next line
            while k < y:
                stop = next((n + 1 for n in range(k, y) if str(words[n].get("word") or "").rstrip()[-1:] in ".?!"), y)
                if 2 * max(sum(out[n] == at for n in range(k, stop)) for at in {*out[k:stop], -1} - {None}) <= stop - k:   # no line has most of it: said between them
                    out[k:stop] = [None] * (stop - k)
                k = stop
    return out


def compare(versions, segments, start, end, turns=()):
    """{"lines": [{"id", "now": [other words for it]}], "new": [{"start", "end", "group", "text", "words"}], "pieces": [the overlapping short pieces]}
    new: words said between the lines; with "rough", heard in a short piece only, so its place is not exact."""
    lines = sorted((s for s in segments if str(s.get("text") or "").strip() and float(s["end"]) > start - PAD and float(s["start"]) < end + PAD), key=lambda s: float(s["start"]))
    other, new, pieces = {}, [], []

    def add(h):
        near = [s for s in lines if float(s["start"]) < h["end"] + 2 and float(s["end"]) > h["start"] - 2]
        had = [x for x in new if ms._over(h, x) > -0.5]
        if _share(h["text"], near) >= (0.4 if h.get("rough") else 0.6) or any(_share(h["text"], [x]) >= 0.5 for x in had) or looks_repetitive(h["text"]) or ms.is_little(h["text"]):
            return
        part = [x for x in had if _share(x["text"], [h]) >= 0.5]   # v2.140: the other way round too: one answer for one piece of speech
        if part and len(ms._words(h["text"])) <= 2 * sum(len(ms._words(x["text"])) for x in part):
            return
        for x in part:   # it says much more than what was heard before
            new.remove(x)
        new.append(dict(h, group=voice_at(turns, h["start"], h["end"])))
    for v in versions:
        words = [w for s in v.get("segments") or [] for w in s.get("words") or [] if ms._words(w.get("word"))]
        if v.get("copy_only") or not words:
            pieces += [{"start": float(s["start"]), "end": float(s["end"]), "text": str(s.get("text") or "").strip()} for s in v.get("segments") or []]
            continue
        place = _placed(words, lines)
        join = lambda some: " ".join("".join(str(w.get("word") or "") for w in some).split())
        for n, s in enumerate(lines):
            if float(s["start"]) < start - PAD + 0.3 or float(s["end"]) > end + PAD - 0.3:
                continue   # not heard whole
            text = join([w for w, at in zip(words, place) if at == n]); had = other.setdefault(s["_edit_id"], [])
            if len(ms._words(text)) >= 0.6 * len(ms._words(s["text"])) and normalised(text) not in {normalised(x) for x in (*had, s["text"])}:
                had.append(text)
        k = 0
        while k < len(words):
            run = k
            while run < len(words) and place[run] is None and (run == k or float(words[run]["start"]) - float(words[run - 1]["end"]) < 1.5):
                run += 1
            if run - k >= 2:
                add({"start": float(words[k]["start"]), "end": float(words[run - 1]["end"]), "text": join(words[k:run]), "words": words[k:run]})
            k = max(run, k + 1)
    for p in pieces:
        if len(ms._words(p["text"])) >= 3 and start <= p["start"] <= end:
            add(dict(p, words=[], rough=True))
    return {"lines": [{"id": k, "now": v} for k, v in other.items() if v], "new": sorted(new, key=lambda h: h["start"]), "pieces": pieces}
