"""Possible duplicates, worked out (v2.64.2, Qt-free).

- group_pairs(segments, pairs): one group per line that repeats several others (an old long line beside the split,
  reviewed lines), else one group per pair: {"main": i, "partners": [j, ...], "hint": str}.
- line_up_by_words(main, partners): each partner keeps its text and takes the earlier start / later end of the main
  line's matching words (from Whisper's word times), never reaching over the next partner.
- span_times(kept, gone, option): the kept line's times: "own", "start" (the earlier start), "end" (the later end),
  "both".
- plan_times(segments, removals, times): the new times checked against the lines around them: a change that would make
  a line overlap a line it did not overlap before is refused.
- fingerprint / matches_removed: lines you removed, remembered by their words and time, so an import or a re-transcribe
  does not bring them back.
"""
import difflib
import re

from .words import cut as _norm_words

OWN, START, END, BOTH, WORDS = "own", "start", "end", "both", "words"


def group_pairs(segments, pairs):
    """pairs: [(i, j, hint)] as run_import.duplicate_pairs gives them -> [{"main", "partners", "hint"}] in time order.
    A line in two or more pairs becomes one group with all its partners (the longest line is the main one)."""
    count = {}
    for i, j, _h in pairs:
        count[i] = count.get(i, 0) + 1
        count[j] = count.get(j, 0) + 1
    used, groups = set(), []
    dur = lambda k: float(segments[k].get("end", 0)) - float(segments[k].get("start", 0))
    for i, j, hint in pairs:
        if (i, j) in used:
            continue
        main = i if (count[i], dur(i)) >= (count[j], dur(j)) else j
        if count[main] > 1:
            partners = []
            for a, b, _h in pairs:
                if main in (a, b) and (a, b) not in used:
                    partners.append(b if a == main else a); used.add((a, b))
            partners.sort(key=lambda k: float(segments[k].get("start", 0)))
            groups.append({"main": main, "partners": partners, "hint": "one line repeating several: Remove A keeps the split lines"})
        else:
            used.add((i, j))
            groups.append({"main": i, "partners": [j], "hint": hint})
    groups.sort(key=lambda g: float(segments[g["main"]].get("start", 0)))
    return groups


def line_up_by_words(main, partners):
    """-> {partner edit id: (start, end)} for the partners whose words match the main line's timed words. Partners keep
    their own text; their times grow to cover the matching words, never past the next partner's start."""
    words = [w for w in (main.get("words") or []) if w.get("start") is not None and w.get("end") is not None]
    if not words:
        return {}
    mw = [(_norm_words(w.get("word"))[:1] or [""])[0] for w in words]
    ordered = sorted(partners, key=lambda s: float(s.get("start", 0)))
    seq, owner = [], []
    for k, p in enumerate(ordered):
        for w in _norm_words(p.get("text")):
            seq.append(w); owner.append(k)
    sm = difflib.SequenceMatcher(None, mw, seq, autojunk=False)
    spans = {}
    for blk in sm.get_matching_blocks():
        for n in range(blk.size):
            k = owner[blk.b + n]
            w = words[blk.a + n]
            a, b = spans.get(k, (float(w["start"]), float(w["end"])))
            spans[k] = (min(a, float(w["start"])), max(b, float(w["end"])))
    out, new = {}, {}
    for k, p in enumerate(ordered):
        start, end = float(p["start"]), float(p["end"])
        if k in spans:
            start, end = min(start, spans[k][0]), max(end, spans[k][1])
        if k + 1 < len(ordered):   # never past the next partner's own start
            end = min(end, max(float(ordered[k + 1]["start"]), float(p["end"])))
        if k > 0:   # never before the previous partner's (new) end
            start = max(start, min(new[k - 1][1], float(p["start"])))
        new[k] = (start, end)
        if (start, end) != (float(p["start"]), float(p["end"])):
            out[p.get("_edit_id")] = (round(start, 3), round(end, 3))
    return out


def span_times(kept, gone, option):
    a, b = float(kept["start"]), float(kept["end"])
    if option in (START, BOTH):
        a = min(a, min(float(g["start"]) for g in gone))
    if option in (END, BOTH):
        b = max(b, max(float(g["end"]) for g in gone))
    return a, b


def merged_text(a, b):
    """v2.139: the words of two doubled lines as one, to be corrected by you: every word of both, the shared ones once. Where they differ the Reviewed line's
    words are used, else those of the line with more words."""
    ta, tb = str(a.get("text") or "").split(), str(b.get("text") or "").split()
    norm = lambda t: ["".join(_norm_words(w)) for w in t]
    na, nb = norm(ta), norm(tb)
    ra, rb = bool(a.get("speaker_confirmed")), bool(b.get("speaker_confirmed"))
    first = ra if ra != rb else len(na) >= len(nb)
    m = difflib.SequenceMatcher(None, na, nb, autojunk=False)
    same = sum(x.size for x in m.get_matching_blocks())
    if same == len(na) or same == len(nb):   # one has all the words of the other
        return " ".join(ta if len(na) > len(nb) or len(na) == len(nb) and first else tb)
    if same < 0.5 * min(len(na), len(nb)):   # not the same words at all: nothing is left out
        return " ".join(ta + tb if float(a.get("start") or 0) <= float(b.get("start") or 0) else tb + ta)
    out = []
    for op, i, j, x, y in m.get_opcodes():
        out += ta[i:j] if op in ("equal", "delete") or op == "replace" and first else tb[x:y]
    return " ".join(out)


def kept_of(a, b):
    """The line that stays when two are merged: the Reviewed one, else the one with more words, else the first (its rolls and bookmarks stay with it)."""
    ra, rb = bool(a.get("speaker_confirmed")), bool(b.get("speaker_confirmed"))
    if ra != rb:
        return a if ra else b
    return a if len(_norm_words(a.get("text"))) >= len(_norm_words(b.get("text"))) else b


def doubled_ids(segments):
    """v2.139: ids of the lines that overlap another and have most of its words: one of them is probably too many. (Review duplicates also lists lines that
    only overlap a Reviewed one: people talking at once.)"""
    from .run_import import duplicate_pairs
    out = set()
    for i, j, _hint in duplicate_pairs(segments):
        x, y = set(_norm_words(segments[i].get("text"))), set(_norm_words(segments[j].get("text")))
        if x and y and len(x & y) >= 0.6 * min(len(x), len(y)):
            out |= {segments[i].get("_edit_id"), segments[j].get("_edit_id")}
    return out


def plan_times(segments, removals, times):
    """-> (accepted {edit id: (start, end)}, refused [edit id]). A new time is refused when the line would overlap a
    remaining line it did not overlap before."""
    gone = set(removals)
    rest = [s for s in segments if s.get("_edit_id") not in gone]
    ok, refused = {}, []
    for eid, (a, b) in times.items():
        me = next((s for s in rest if s.get("_edit_id") == eid), None)
        if me is None:
            continue
        a0, b0 = float(me["start"]), float(me["end"])
        clash = False
        for s in rest:
            if s is me:
                continue
            sa, sb = float(s["start"]), float(s["end"])
            if s.get("_edit_id") in times:
                sa, sb = times[s["_edit_id"]]
            before = min(b0, sb) - max(a0, sa) > 0.05
            after = min(b, sb) - max(a, sa) > 0.05
            if after and not before:
                clash = True; break
        if clash:
            refused.append(eid)
        else:
            ok[eid] = (a, b)
    return ok, refused


def fingerprint(seg):
    return {"t": round(float(seg.get("start", 0)), 1), "text": " ".join(_norm_words(seg.get("text")))}


def _mostly_same(a, b):
    """Overlapping in time, and most words of the shorter one are in the other."""
    x, y = set(_norm_words(a.get("text"))), set(_norm_words(b.get("text")))
    over = min(float(a.get("end") or a["start"]), float(b.get("end") or b["start"])) - max(float(a["start"]), float(b["start"]))
    return bool(x and y) and over > 0 and len(x & y) >= 0.6 * min(len(x), len(y))


def without_removed(new, removed, current):
    """v2.153: the new lines without those you removed as duplicates. The copy you KEPT has the same words at the same time: heard again it is offered,
    once, or "Use new" would take it away with nothing in its place."""
    kept, out = list(current), []
    for x in new:
        if matches_removed(x, removed):
            mine = next((n for n, c in enumerate(kept) if matches_removed(x, [fingerprint(c)])), None)
            if mine is None:   # you kept your corrected or longer line: at the same time, with most of the words
                mine = next((n for n, c in enumerate(kept) if _mostly_same(x, c)), None)
            if mine is None:
                continue
            kept.pop(mine)
        out.append(x)
    return out


def still_said(partners, now, gone):
    """v2.153: do the lines a line repeats still say it? partners: {id: words as listed}; now: {id: words}; gone: the ids that go. One that is gone or
    changed is no loss when its words stand in another that stays."""
    words = lambda t: " " + " ".join(_norm_words(t)) + " "
    stay = [words(t) for i, t in partners.items() if now.get(i) == t and i not in gone]
    return bool(stay) and all(now.get(i) == t and i not in gone or any(words(t) in s for s in stay) for i, t in partners.items())


def matches_removed(seg, removed, tolerance=2.0):
    """True when seg has the same words as a line you removed, within `tolerance` seconds of it."""
    if not removed:
        return False
    fp = fingerprint(seg)
    bare = lambda words: str(words or "").replace("'", "").replace(" ", "")
    mine = {bare(fp["text"]), re.sub(r"[^a-z0-9]", "", str(seg.get("text") or "").casefold())}   # the second: as kept before v2.152 ("don t", "th a")
    return bool(fp["text"]) and any(bare(r.get("text")) in mine and abs(float(r.get("t", 0)) - fp["t"]) <= tolerance
                                    for r in removed)


__all__ = ["group_pairs", "line_up_by_words", "span_times", "merged_text", "kept_of", "doubled_ids", "plan_times", "fingerprint", "matches_removed",
           "OWN", "START", "END", "BOTH", "WORDS"]


def stacked_ids(segments, start_gap=0.3, end_gap=0.6):
    """v2.80.3: edit ids of lines lying on top of another line (start within start_gap s and end within end_gap s),
    in pairs. Often a line added or split for talk-over while the line it came from stayed (the Whisper original
    beside your corrected one). Flag only: you decide which to keep. -> set of edit ids."""
    segs = sorted((s for s in segments if s.get("_edit_id")), key=lambda s: float(s.get("start") or 0))
    out = set()
    for i, a in enumerate(segs):
        a0, a1 = float(a.get("start") or 0), float(a.get("end") or 0)
        for b in segs[i + 1:]:
            b0 = float(b.get("start") or 0)
            if b0 - a0 > start_gap:
                break
            if abs(float(b.get("end") or 0) - a1) <= end_gap:
                out.update((a["_edit_id"], b["_edit_id"]))
    return out
