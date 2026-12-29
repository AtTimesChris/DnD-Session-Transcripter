"""v2.137: Tidy times: where a line really starts and ends, from its words and from the sound. Qt-free (the worker is line_times_worker).

Why times are wrong: a line whose text was corrected, split or typed in has lost Whisper's word times and keeps its old start and end. On two
Reviewed sessions 25 to 30% of those lines had their times moved by hand, against 3 to 4% of the lines with their words. Whisper also stops at
the last word, a little before the voice does. Loudness alone is no guide: it questions nearly half of the lines that were left alone.
So Whisper is given the words as they are now and says where each is heard (place), then the sound gives the exact edge (sharpen).

Nothing is changed here. rows() only lists; an edge set by hand (hand_times) or judged before (kept) is not listed again."""
import re
from bisect import bisect_right

# How far an edge must be off to be listed (seconds later, seconds earlier). Measured on Sessions 6 and 8: with these a line without its word times that is
# listed to end later was moved by hand twice as often as not; smaller moves of a start, or of a line with Whisper's own times, were nearly always left alone.
END_MOVE, START_MOVE = (0.4, 1.0), (1.0, 1.0)
END_WORDS, START_WORDS = (1.0, 2.0), (2.0, 2.0)   # a line that still has Whisper's own word times
CLEAR_P, CLEAR_MOVE = 0.5, 3.0       # "clear": Whisper hears the words well and the edge moves no further than this
FAR = 6.0                            # further than this the words were found somewhere else
WINDOW, WORDS = 27.0, 110            # one listen: Whisper hears 30 s at a time
FRAME = 0.02
UNWRITTEN = 0.4                      # seconds of speech without a line that count as words missing
BULK = 60                            # more time changes than this in one save were not made by hand


def timed(s):
    return float(s.get("start") or 0), float(s.get("end") or 0)


def windows(segments):
    """[(from, to, [lines], {ids of the lines asked about})]: stretches of at most WINDOW seconds. A line at the edge of one is only there so that its
    words are not taken for the neighbour's; it is asked about in the next."""
    lines = sorted((s for s in segments if str(s.get("text") or "").strip() and 0 < timed(s)[1] - timed(s)[0] < WINDOW - 5), key=timed)
    out, i, lead = [], 0, 0
    while i < len(lines):
        first = max(0, i - lead); a = timed(lines[first])[0]; j = i; reach = max(timed(x)[1] for x in lines[first:i + 1])
        n = sum(len(x["text"].split()) for x in lines[first:i + 1])
        while j + 1 < len(lines):
            s, e = timed(lines[j + 1]); w = len(lines[j + 1]["text"].split())
            if s - reach > 4 or max(e, reach) + 1.5 - a > WINDOW or n + w > WORDS:
                break
            j += 1; reach = max(reach, e); n += w
        more = j + 1 < len(lines) and timed(lines[j + 1])[0] - reach <= 4
        ask = lines[i:j] if more and j > i else lines[i:j + 1]
        before = timed(lines[first - 1])[1] if first else 0.0
        after = timed(lines[j + 1])[0] if j + 1 < len(lines) else reach + 9
        out.append((max(0.0, a - 2.5, min(a - 0.3, before)), max(reach + 0.3, min(reach + 2.5, after)), lines[first:j + 1], {x["_edit_id"] for x in ask}))
        i = i + len(ask); lead = 1 if more else 0
    return out


def loud(samples, rate=16000):
    """[bool per FRAME]: is there a voice (louder than about halfway between the quiet and the loud of this stretch)?"""
    import numpy as np
    n = int(rate * FRAME); x = samples[:len(samples) // n * n].reshape(-1, n)
    if len(x) < 3:
        return np.zeros(len(x), bool)
    e = 20 * np.log10(np.sqrt((x ** 2).mean(1)) + 3e-5); e = np.convolve(e, np.ones(3) / 3, "same")
    return e > np.percentile(e, 10) * 0.55 + np.percentile(e, 85) * 0.45


def end_edge(on, at, limit=0.5, need=5, tail=0.1, stop=None):
    """Seconds: from `at` on to the first quiet moment (need frames), at most `limit` further, and a little tail; never past `stop` (the next line)."""
    i = first = max(0, int(at / FRAME)); last = min(len(on) - need, first + int(limit / FRAME))
    while i < last and on[i:i + need].any():
        i += 1
    out = max(at, i * FRAME) + tail
    return max(at, min(out, stop)) if stop is not None else out


def start_edge(on, a, b, lead=0.05):
    """Whisper gives a line's first word the silence before it as well: the voice starts after the last quiet moment inside that word."""
    i, j = max(0, int(a / FRAME)), int(b / FRAME)
    quiet = [k for k in range(i, j - 3) if not on[k:k + 4].any()]
    if quiet:
        a = (quiet[-1] + 4) * FRAME
    elif b - a > 0.7:
        a = b - 0.6
    return max(0.0, a - lead)


def sharpen(lines, heard, on, offset):
    """{edit id: {"start", "end", "p", "over", "was"}} from heard {edit id: [(start, end, probability)] in recording time}."""
    out = {}
    for n, s in enumerate(lines):
        w = heard.get(s["_edit_id"])
        if not w:
            continue
        a, b = timed(s)
        later = [heard[x["_edit_id"]][0][0] for x in lines[n + 1:] if heard.get(x["_edit_id"])]
        stop = min((t for t in later if t >= w[-1][1] - 0.1), default=None)
        end = offset + end_edge(on, w[-1][1] - offset, stop=None if stop is None else stop - offset)
        start = offset + start_edge(on, w[0][0] - offset, w[0][1] - offset)
        over = sum(max(0.0, min(b, timed(x)[1]) - max(a, timed(x)[0])) for x in lines if x is not s)
        out[s["_edit_id"]] = {"start": round(start, 3), "end": round(end, 3), "p": round(sum(x[2] for x in w) / len(w), 3), "over": over > 0.1, "was": (a, b)}
    return out


def hand_times(events):
    """({starts}, {ends}) set by hand, in milliseconds, from the transcript's audit history (rows with event_type, before_value, after_value, edited_at).
    By the time itself and not by line: a line can get a new id. A save that moved a great many at once (an import, a restored version) is no hand."""
    seen = []
    count = {}
    for e in events:
        kind = {"Start time changed": 0, "End time changed": 1}.get(e["event_type"])
        if kind is None:
            continue
        try:
            a, b = float(e["before_value"] or 0), float(e["after_value"] or 0)
        except ValueError:
            continue
        if abs(a - b) >= 0.05:
            seen.append((kind, b, e["edited_at"])); count[e["edited_at"]] = count.get(e["edited_at"], 0) + 1
    out = (set(), set())
    for kind, b, when in seen:
        if count[when] <= BULK:
            out[kind].add(round(b * 1000))
    return out


def has_words(s):
    """Whether this line still stands where Whisper timed its words."""
    w = [x for x in s.get("words") or () if x.get("start") is not None]
    a, b = timed(s)
    return bool(w) and abs(w[0]["start"] - a) < 0.3 and abs(w[-1]["end"] - b) < 0.3


def _off(new, old, limits):
    return FAR >= abs(new - old) >= limits[0 if new > old else 1]


def gaps(turns, lines, a, b, least=0.0):
    """[(from, to, voice group)] between a and b where someone talks (turns: Identify speakers) and none of lines [(from, to)] is there."""
    out = []
    for x, y, who in turns:
        x, y = max(x, a), min(y, b)
        if y <= x:
            continue
        free = [(x, y)]
        for p, q in lines:
            if p < y and q > x:
                free = [z for m, n in free for z in ((m, min(n, p)), (max(m, q), n)) if z[1] - z[0] > 0.05]
        out += [(m, n, who) for m, n in free]
    joined = []
    for m, n, who in sorted(out):
        if joined and m - joined[-1][1] <= 0.1:
            joined[-1][1] = max(joined[-1][1], n)
        else:
            joined.append([m, n, who])
    return [tuple(x) for x in joined if x[1] - x[0] >= least]


def as_turns(turns):
    from .missed_speech import _turn
    return sorted(_turn(t) for t in turns or ())


def group_names(turns, segments):
    """{voice group: speaker of the lines it mostly lies under}: Identify speakers' groups and the speakers of the lines can have other numbers. Left out: under half."""
    lines = sorted(((*timed(s), str(s.get("speaker_id") or "")) for s in segments if str(s.get("text") or "").strip()), key=lambda x: x[0])
    starts, share = [x[0] for x in lines], {}
    for x, y, who in turns:
        for p, q, sid in lines[max(0, bisect_right(starts, x) - 6):bisect_right(starts, y)]:
            both = min(y, q) - max(x, p)
            if both > 0:
                here = share.setdefault(who, {}); here[sid] = here.get(sid, 0) + both
    best = {who: max(here, key=here.get) for who, here in share.items()}
    return {who: sid for who, sid in best.items() if sid and share[who][sid] >= 0.5 * sum(share[who].values())}


def _unwritten(turns, others, a, b, na, nb):
    """v2.138: speech that a shorter line would cut off and no other line has: words are missing in its text (a pause made Whisper write only a part).
    -> (it is so, start, end): the line then keeps its times, or runs on to where the voice that is cut in two really starts or stops."""
    cut = lambda x, y: sum(n - m for m, n, _w in gaps(turns, others, x, y))
    head, tail = na > a and cut(a, na) >= UNWRITTEN, nb < b and cut(nb, b) >= UNWRITTEN
    if head:
        first = min((x for x, y, _w in turns if x < a + 0.1 and y > a), default=a)
        na = max(min(a, first), a - 1.5, *(q for p, q in others if q <= a + 0.05)) if a - first >= 0.3 else a
        na = min(a, na)
    if tail:
        last = b
        for x, y, _w in turns:   # one voice after the other without a pause
            if x <= last + 0.15 and y > last and y - b <= 1.5:
                last = y
        nb = max(b, min([last, *(p for p, q in others if p >= b - 0.05)])) if last - b >= 0.3 else b
    return head or tail, round(na, 3), round(nb, 3)


def around(segments, turns, row, pad=5.0):
    """What is said just before, during and after a listed line: [{"start", "end", "speaker_id", "text", "id", "me"}] in time order. id None: someone talks and
    no line has it."""
    a, b = min(row["start"], row["new_start"]) - pad, max(row["end"], row["new_end"]) + pad
    near = [s for s in segments if timed(s)[1] > a and timed(s)[0] < b and (str(s.get("text") or "").strip() or s.get("_edit_id") == row["id"])]
    out = [{"start": timed(s)[0], "end": timed(s)[1], "speaker_id": s.get("speaker_id") or "", "text": " ".join(str(s.get("text") or "").split()), "id": s["_edit_id"],
            "me": s["_edit_id"] == row["id"]} for s in near]
    # a line with words missing has only the part where its words were heard
    lines = [row["heard"] if row["missing"] and x["me"] else (x["start"], x["end"]) for x in out]
    out += [{"start": round(m, 2), "end": round(n, 2), "speaker_id": who, "text": "", "id": None, "me": False} for m, n, who in gaps(turns, lines, max(0.0, a), b, UNWRITTEN)]
    return sorted(out, key=lambda x: (x["start"], x["end"]))


def _into(turns, others, speaker, a, b, na, nb):
    """v2.140: whether the time a line gains (na before a, nb after b) lies on another line, or on speech of somebody else that no line has."""
    for x, y in ((na, a), (b, nb)):
        if y > x and (any(min(y, q) - max(x, p) > 0.1 for p, q in others) or any(w != speaker for _m, _n, w in gaps(turns, others, x, y, 0.3))):
            return True
    return False


def rows(segments, found, hand=((), ()), kept=(), turns=(), doubled=()):
    """[{"id", "start", "end" (as they are), "new_start", "new_end", "moved" ("start" / "end" / "both"), "clear", "reviewed", "over", "p", "text", "missing", "short", "heard"}] in time order.
    Only the edge that is wrong moves. turns: as_turns of Identify speakers; missing: a shorter line would cut off speech that is written nowhere, so it is not made shorter
    (short: the times it would have had). doubled: ids of lines that repeat another (dedupe.doubled_ids): "double", and no new times. kept: "start|end" in milliseconds, of lines you left as they are."""
    out = []; lines = sorted(segments, key=timed)
    for s in lines:
        f = found.get(s.get("_edit_id"))
        a, b = timed(s)
        if not f or tuple(f["was"]) != (a, b) or key(a, b) in kept:
            continue
        own = has_words(s)
        na = f["start"] if _off(f["start"], a, START_WORDS if own else START_MOVE) and round(a * 1000) not in hand[0] else a
        nb = f["end"] if _off(f["end"], b, END_WORDS if own else END_MOVE) and round(b * 1000) not in hand[1] else b
        if (na, nb) == (a, b) or nb < na + 0.1:
            continue
        shorter = na > a or nb < b; missing = False; short = (na, nb)
        if shorter and turns:
            others = [timed(x) for x in lines if x is not s and timed(x)[1] > a - 2 and timed(x)[0] < b + 2 and str(x.get("text") or "").strip()]
            missing, na, nb = _unwritten([t for t in turns if t[1] > a - 2 and t[0] < b + 2], others, a, b, na, nb)
            if not missing:
                na, nb = short
        near = [timed(x) for x in lines if x is not s and timed(x)[1] > na - 1 and timed(x)[0] < nb + 1 and str(x.get("text") or "").strip()]
        into = _into([t for t in turns if t[1] > na - 1 and t[0] < nb + 1], near, s.get("speaker_id") or "", a, b, na, nb)
        double = s["_edit_id"] in doubled
        if double:   # v2.139: one of the two lines is too many: that comes first
            missing, short, (na, nb), into = False, (na, nb), (a, b), False
        done = bool(s.get("speaker_confirmed"))
        out.append({"id": s["_edit_id"], "start": a, "end": b, "new_start": na, "new_end": nb, "text": s.get("text") or "", "speaker_id": s.get("speaker_id") or "", "reviewed": done,
                    "moved": "both" if na != a and nb != b else "start" if na != a else "end" if nb != b else "", "missing": missing, "double": double, "into": into, "short": short, "heard": (f["start"], f["end"]), "over": f["over"], "p": f["p"],
                    "clear": not done and not f["over"] and not missing and not double and not into and (bool(turns) or not shorter) and f["p"] >= CLEAR_P and max(abs(na - a), abs(nb - b)) <= CLEAR_MOVE})
    return out


def key(start, end):
    return f"{round(float(start) * 1000)}|{round(float(end) * 1000)}"


# ---- playing a line to the end of its sentence (no time is changed)
_ENDS = re.compile(r"[.?!…]['\"”’)]*\s*$")


def goes_on(line, following):
    """Whether the sentence of this line goes on in the next: same speaker, close behind, no full stop, and no new sentence there."""
    here, there = str(line.get("text") or "").strip(), str(following.get("text") or "").strip()
    return bool(here and there and (line.get("speaker_id") or "") == (following.get("speaker_id") or "") and timed(following)[0] - timed(line)[1] < 1.0
                and not _ENDS.search(here) and (there[0].islower() or here[-1] in ",-–—"))


def last_of_sentence(lines, at, most=3):
    """The place in `lines` of the last line that belongs to the sentence of lines[at]."""
    i = at
    while i + 1 < len(lines) and i - at < most and goes_on(lines[i], lines[i + 1]):
        i += 1
    return i


def play_span(lines, at, read=None):
    """(from, to) seconds to play lines[at] with its whole sentence. read(a, b) -> (samples, offset): the sound near the edges, None without."""
    last = last_of_sentence(lines, at); a, b = timed(lines[at])[0], max(timed(x)[1] for x in lines[at:last + 1])
    starts = [timed(x)[0] for x in lines]
    k = bisect_right(starts, b - 0.05); stop = max(b, starts[k]) if k < len(starts) else b + 1.0
    if read is None:
        return max(0.0, a - 0.1), min(b + 0.25, stop) if stop > b else b + 0.1
    try:
        x, off = read(max(0.0, b - 4), b + 1.6); to = off + end_edge(loud(x), b - off, limit=0.9, need=6)
        to = min(to, max(stop, b + 0.1))
        before = max((timed(x)[1] for x in lines[max(0, at - 6):at]), default=0.0); room = max(0.05, min(0.5, a - before))
        x, off = read(max(0.0, a - 2), a + 3); on = loud(x); i = int((a - off) / FRAME); low = max(0, i - int(room / FRAME))
        while i > low and on[max(0, i - 4):i].any():
            i -= 1
        return max(0.0, min(a, off + i * FRAME) - 0.05), to
    except Exception:
        return max(0.0, a - 0.1), b + 0.25
