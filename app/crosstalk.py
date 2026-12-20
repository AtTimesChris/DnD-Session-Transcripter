"""v2.83: people talking over each other (Qt-free). Speaker identification hears where two voices go at once; those stretches
are kept per recording, so lines in them can be shown (Show: Talked over) and Match voices can be more careful there."""
import re
from bisect import bisect_left
from collections import Counter

MOSTLY = 0.30        # a line is "talked over" when this much of it has a second voice; on Reviewed sessions its words are wrong
                     # about half as often again as elsewhere and its speaker nearly twice as often
TOGETHER = 0.3       # seconds two lines must share to be at the same moment
NOT_SAME = 0.85      # two lines at the same moment were of two people in 130 of 149 cases


def tidy(spans):
    """[(start, end)] in seconds, in order, the ones that touch made one."""
    out = []
    for a, b in sorted((float(x[0]), float(x[1])) for x in spans or ()):
        if b <= a:
            continue
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(round(a, 3), round(b, 3)) for a, b in out]


def from_frames(two, step, first=0.0):
    """[(start, end)] of the runs of True in `two`, one value every `step` seconds."""
    out, begin = [], None
    for i, v in enumerate(list(two) + [False]):
        if v and begin is None:
            begin = i
        elif not v and begin is not None:
            out.append((first + begin * step, first + i * step)); begin = None
    return tidy(out)


def share(spans, start, end):
    """How much of start to end has two voices at once, 0 to 1 (spans as tidy gives them)."""
    if not spans or end <= start:
        return 0.0
    i, both = max(0, bisect_left(spans, (start, start)) - 1), 0.0
    while i < len(spans) and spans[i][0] < end:
        both += max(0.0, min(end, spans[i][1]) - max(start, spans[i][0])); i += 1
    return both / (end - start)


def not_the_same(chances, places, known=()):
    """Two lines at the same moment are hardly ever one person. chances: rows of numbers (a column per person), places:
    their (start, end) in seconds; known: [((start, end), column)] of lines whose speaker is sure (Reviewed). What speaks
    for a person in one line then speaks against them in the line beside it. -> new rows, each adding up to 1."""
    import numpy as np
    chances = np.asarray(chances, dtype=float)
    out = chances.copy()
    every = [(a, b, i, None) for i, (a, b) in enumerate(places)] + [(a, b, None, col) for (a, b), col in known]
    every.sort(key=lambda x: (x[0], x[1]))
    going = []
    for a, b, i, col in every:
        going = [g for g in going if g[1] - a >= TOGETHER]
        for _a2, b2, j, col2 in going:
            if min(b, b2) - a < TOGETHER:
                continue
            for me, other, sure in ((i, j, col2), (j, i, col)):
                if me is None:
                    continue
                if sure is None:
                    out[me] *= 1 - NOT_SAME * chances[other]
                else:
                    out[me][sure] *= 1 - NOT_SAME
        going.append((a, b, i, col))
    return out / out.sum(axis=1, keepdims=True)


# ---- the second voice (dicow): what one person said while another talked ------------------------------------------------
PIECE = 25.0         # seconds DiCoW hears at a time
WORTH = 2.0          # seconds of talk-over a piece needs to be worth listening to
SURE = -0.35         # mean log chance a line needs to be offered
NEW = 0.34           # at most this share of its words may be in the transcript there already


def pieces(spans, length):
    """The starts of the pieces with enough talk-over."""
    return [k * PIECE for k in range(int(length // PIECE) + 1) if k * PIECE + 1 < length and share(spans, k * PIECE, (k + 1) * PIECE) * PIECE >= WORTH]


def both_at_once(turns):
    """Where two people talk at once, from speaker identification's turns [(start, end, speaker)]."""
    marks = sorted([(a, 1) for a, b, _w in turns if b > a] + [(b, -1) for a, b, _w in turns if b > a])
    out, n, since = [], 0, None
    for t, step in marks:
        n += step
        if n >= 2 and since is None:
            since = t
        elif n < 2 and since is not None:
            out.append((since, t)); since = None
    return tidy(out)


def plain(text):
    """Words for comparing: DiCoW writes "it is" and "do not" where the transcript has "it's" and "don't"."""
    from .transcript_eval import words_of
    t = " " + re.sub(r"[^a-z0-9' ]", " ", str(text or "").casefold().replace("\u2019", "'")).replace("'", "") + " "
    t = " ".join(t.split()).join("  ")
    for a, b in ((" can not ", " cannot "), (" cannot ", " cant "), (" will not ", " wont "), (" going to ", " gonna "), (" want to ", " wanna "),
                 (" got to ", " gotta "), (" because ", " cause "), (" okay ", " ok "), (" i am ", " im "), (" let us ", " lets ")):
        t = t.replace(a, b)
    for a, b in ((r" (do|does|did|is|are|was|were|would|could|should|have|has|had) not(?= )", r" \1nt"), (r" (it|that|what|he|she|there|who|where|how) is(?= )", r" \1s"),
                 (r" (you|we|they) are(?= )", r" \1re"), (r" (i|you|we|they|it|he|she|that) will(?= )", r" \1ll"), (r" (i|you|we|they) have(?= )", r" \1ve")):
        t = re.sub(a, b, t)
    return words_of(t)


def people(turns, segments):
    """Which speaker of the transcript each voice group is: the one whose lines most of its talk lies under, or ""."""
    lines = sorted((float(s["start"]), float(s["end"]), s.get("speaker_id") or "", 3 if s.get("speaker_confirmed") else 1) for s in segments if s.get("speaker_id"))
    starts = [x[0] for x in lines]
    seen = {}
    for a, b, group in turns:
        i = bisect_left(starts, a - 30)
        while i < len(lines) and lines[i][0] < b:
            x, y, who, weight = lines[i]; i += 1
            if min(b, y) > max(a, x):
                seen.setdefault(group, Counter())[who] += (min(b, y) - max(a, x)) * weight
    return {g: c.most_common(1)[0][0] if c.most_common(1)[0][1] >= 0.4 * sum(c.values()) else "" for g, c in seen.items()}


def second_voice(heard, segments, who):
    """The lines worth offering. heard: [(start, end, text, voice group, mean log chance)] in seconds of the recording;
    who: people(). Out go the unsure ones, the ones the transcript has already, and what another voice there said better.
    -> lines for the Missed speech list, marked "over" and not ticked."""
    words = sorted((float(s["start"]) + (float(s["end"]) - float(s["start"])) * (k + 0.5) / len(ws), w)
                   for s in segments for ws in [plain(s.get("text"))] for k, w in enumerate(ws))
    at = [w[0] for w in words]
    mine = [Counter(plain(h[2])) for h in heard]
    out = []
    for i, (a, b, text, group, p) in enumerate(heard):
        n = sum(mine[i].values())
        if p < SURE or n < 2 or b - a > 15:
            continue
        near = Counter(w for _t, w in words[bisect_left(at, a - 2):bisect_left(at, b + 2)])
        if sum((mine[i] & near).values()) > NEW * n:
            continue
        if any(o[0] < b and o[1] > a and o[3] != group and o[4] > p and sum((mine[i] & mine[j]).values()) >= 0.6 * n for j, o in enumerate(heard) if i != j):
            continue
        out.append({"start": round(a, 2), "end": round(max(b, a + 0.2), 2), "group": who.get(group, ""), "text": text[:1].upper() + text[1:],
                    "words": [], "little": True, "over": True, "sure": round(p, 2)})
    return sorted(out, key=lambda h: h["start"])
