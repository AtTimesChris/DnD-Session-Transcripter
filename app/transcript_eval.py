"""How close is a transcription to the text you ended up with? (v2.82, idea A1) Qt-free.

Your Reviewed lines, after your edits, are the right answer. Whisper's own first text (raw_segments, never changed by an
edit) is what it heard. The two are lined up word by word and each of your words is right, wrong (another word heard) or
missed; words Whisper wrote that you took out are extra. The score is the word error rate:
(wrong + missed + extra) / your words. Lower is better.

Any other transcription of the same recording is scored against the same answer: an older version in the database, or a
trial of other settings or another model on a fixed stretch. trial() makes one; it has no command or button yet (idea N9 in
docs/Implementations.md) and the program itself never uses it. Nothing is changed in any transcript.

Read with care: the answer was made by editing ONE version, so small faults you let pass in that version count for it and
against every other. Compare trials with each other (all start equal), not with the version that was edited. The fairest
number for another version is "your fixes right": of the words you had to correct or add, how many it already had right.
"""
import re

import numpy as np

_UNITS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                     "fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: n for n, w in zip(range(20, 100, 10), "twenty thirty forty fifty sixty seventy eighty ninety".split())}
_SAME = {"ok": "okay", "yep": "yeah", "alright": "all right", "gonna": "going to", "wanna": "want to", "gotta": "got to"}
FILLERS = {"um", "uh", "er", "erm", "mm", "hmm", "mhm", "ah", "eh"}   # not counted either way
_TOKEN = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)


def words_of(text):
    """Words for comparing: lower case, no punctuation, numbers as digits ("Twenty-three." -> "23"), no fillers."""
    raw = []
    for tok in _TOKEN.findall(str(text or "").casefold()):
        tok = tok.replace("'", "").replace("’", "")
        raw.extend(_SAME.get(tok, tok).split())
    out, i = [], 0
    while i < len(raw):
        tok = raw[i]
        if tok in _TENS:
            n = _TENS[tok]
            if i + 1 < len(raw) and 1 <= _UNITS.get(raw[i + 1], 0) <= 9:
                n += _UNITS[raw[i + 1]]
                i += 1
            out.append(str(n))
        elif tok in _UNITS:
            out.append(str(_UNITS[tok]))
        elif tok not in FILLERS:
            out.append(tok)
        i += 1
    return out


def timed_words(segments):
    """[(time, word, line number)] in time order. The words of a line are spread over its length (the word timings are
    lost when a line is edited, so both sides are timed the same way)."""
    out = []
    for n, seg in enumerate(segments):
        ws = words_of(seg.get("text"))
        a = float(seg.get("start") or 0)
        b = max(a, float(seg.get("end") or a))
        out.extend((a + (b - a) * (k + 0.5) / len(ws), n, k, w) for k, w in enumerate(ws))
    out.sort(key=lambda x: (float(segments[x[1]].get("start") or 0), x[1], x[2]))   # whole lines, in start order
    return [(t, w, n) for t, n, _k, w in out]


def align(ref, hyp):
    """Fewest-changes alignment of two word lists: [(ref index or None, hyp index or None)] in order."""
    n, m = len(ref), len(hyp)
    ids = {}
    r = np.array([ids.setdefault(w, len(ids)) for w in ref], dtype=np.int64)
    h = np.array([ids.setdefault(w, len(ids)) for w in hyp], dtype=np.int64)
    # a step costs 20; one number heard as another costs 19, so "15" is paired with "50" and not with the word beside it
    r_num, h_num = [w.isdigit() for w in ref], np.array([w.isdigit() for w in hyp], dtype=bool)
    cols = np.arange(m + 1) * 20
    prev = cols.copy()
    move = np.zeros((n + 1, m + 1), dtype=np.uint8)   # 0 both, 1 ref word missed, 2 extra word
    move[0, 1:] = 2
    for i in range(1, n + 1):
        both = prev[:-1] + (h != r[i - 1]) * np.where(h_num & r_num[i - 1], 19, 20)
        best = prev + 20
        best[1:] = np.minimum(best[1:], both)
        cur = np.minimum.accumulate(best - cols) + cols
        move[i] = 2
        move[i][cur == prev + 20] = 1
        move[i, 1:][cur[1:] == both] = 0
        prev = cur
    out, i, j = [], n, m
    while i or j:
        step = move[i, j] if i and j else (1 if i else 2)
        if step == 0:
            i, j = i - 1, j - 1
            out.append((i, j))
        elif step == 1:
            i -= 1
            out.append((i, None))
        else:
            j -= 1
            out.append((None, j))
    return out[::-1]


def blocks(ref, hyp, gap=1.0, least=250):
    """Cut both word lists at moments where neither has a word for `gap` seconds, so a long session is lined up in short
    pieces: [(ref from, ref to, hyp from, hyp to)]."""
    both = sorted([t for t, _w, _n in ref] + [t for t, _w, _n in hyp])
    cuts, count = [], 0
    for a, b in zip(both, both[1:]):
        count += 1
        if b - a >= gap and count >= least:
            cuts.append((a + b) / 2)
            count = 0
    rt, ht = np.array([x[0] for x in ref]), np.array([x[0] for x in hyp])
    out, r0, h0 = [], 0, 0
    for c in cuts + [float("inf")]:
        # lines overlap in time, so the lists are only nearly in time order: cut after the last word before the moment
        r1 = len(ref) if c == float("inf") else int(np.searchsorted(np.maximum.accumulate(rt), c)) if len(rt) else 0
        h1 = len(hyp) if c == float("inf") else int(np.searchsorted(np.maximum.accumulate(ht), c)) if len(ht) else 0
        out.append((r0, max(r0, r1), h0, max(h0, h1)))
        r0, h0 = max(r0, r1), max(h0, h1)
    return out


def name_words(names):
    """The separate words of the campaign's names that are not ordinary short words ("Mister Witch" -> mister, witch)."""
    return {w for name in names for w in words_of(name) if len(w) > 3 and not w.isdigit()}


def kind_of(word, names):
    return "numbers" if word.isdigit() else "names" if word in names else "other words"


def _cell():
    return {"words": 0, "wrong": 0, "missed": 0, "extra": 0}


def score(final, heard, names=(), start=None, end=None, speaker=None):
    """final: the edited lines (speaker_confirmed = Reviewed: only those count). heard: the segments of any transcription
    of the same recording. start / end: only this stretch. speaker: function line -> name, for the per-person part.
    -> {"all", "kinds", "speakers", "lines": {"right", "all"}, "pairs": {(heard, yours): times}, "right": the words of
    yours it has right and "not_right": the others, both as {(line number, which word of the line)}}"""
    lo, hi = float("-inf") if start is None else start, float("inf") if end is None else end
    ref = [x for x in timed_words(final) if lo <= x[0] < hi]
    hyp = [x for x in timed_words(heard) if lo <= x[0] < hi]
    names = name_words(names)
    total, kinds, speakers, pairs = _cell(), {}, {}, {}
    bad, seen = set(), set()
    right, not_right = set(), set()
    nth, count = [], {}
    for _t, _w, n in timed_words(final):   # which word of its line each one is (counted before any start / end cut)
        nth.append((n, count.get(n, 0)))
        count[n] = count.get(n, 0) + 1
    nth = [k for k, x in zip(nth, timed_words(final)) if lo <= x[0] < hi]
    reviewed = [bool(s.get("speaker_confirmed")) for s in final]
    who = [speaker(s) if speaker else "" for s in final]

    def add(line, kind, what):
        for cell in (total, kinds.setdefault(kind, _cell()), speakers.setdefault(who[line], _cell())):
            cell[what] += 1

    for r0, r1, h0, h1 in blocks(ref, hyp):
        last = ref[r0][2] if r1 > r0 else None
        for i, j in align([x[1] for x in ref[r0:r1]], [x[1] for x in hyp[h0:h1]]):
            if i is None:
                if last is not None and reviewed[last]:
                    add(last, kind_of(hyp[h0 + j][1], names), "extra")
                    bad.add(last)
                continue
            _t, word, last = ref[r0 + i]
            if not reviewed[last]:
                continue
            seen.add(last)
            kind = kind_of(word, names)
            add(last, kind, "words")
            (right if j is not None and hyp[h0 + j][1] == word else not_right).add(nth[r0 + i])
            if j is None:
                add(last, kind, "missed")
                bad.add(last)
            elif hyp[h0 + j][1] != word:
                add(last, kind, "wrong")
                bad.add(last)
                pair = (hyp[h0 + j][1], word)
                pairs[pair] = pairs.get(pair, 0) + 1
    return {"all": total, "kinds": kinds, "speakers": speakers if speaker else {},
            "lines": {"right": len(seen - bad), "all": len(seen)}, "pairs": pairs, "right": right, "not_right": not_right}


def fixes_right(edited, other):
    """(words you had to fix that `other` has right, words you had to fix), from two score() results on the same final
    text: `edited` is the version you worked on, `other` any other transcription."""
    return len(edited["not_right"] & other["right"]), len(edited["not_right"])


def rate(cell):
    """Word error rate in percent (None without words)."""
    return 100.0 * (cell["wrong"] + cell["missed"] + cell["extra"]) / cell["words"] if cell["words"] else None


def line_for(label, res):
    c, r = res["all"], rate(res["all"])
    if r is None:
        return f"{label[:44]:44} no Reviewed words"
    part = lambda k: f"{rate(res['kinds'][k]):5.1f}%" if rate(res["kinds"].get(k) or _cell()) is not None else "    - "
    return (f"{label[:44]:44} {r:5.1f}% | wrong {c['wrong']:4} missed {c['missed']:4} extra {c['extra']:4} of {c['words']:5}"
            f" | numbers {part('numbers')} names {part('names')} | lines right {100 * res['lines']['right'] / max(1, res['lines']['all']):3.0f}%")


# ---- the database side: read only ---------------------------------------------------------------------------------
def open_read_only(path):
    """Read only, also while the app is open. A database in WAL mode without its -wal file is opened as immutable, so
    nothing (-wal / -shm) is left beside it; otherwise the normal locks keep the app's saves and this reading apart."""
    import os
    import sqlite3
    with open(path, "rb") as f:
        wal_mode = f.read(20)[18:19] == b"\x02"
    extra = "&immutable=1" if wal_mode and not os.path.exists(path + "-wal") else ""
    conn = sqlite3.connect(f"file:{os.path.abspath(path).replace(os.sep, '/')}?mode=ro{extra}", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def settings_text(row):
    """What tells one version from another: "16 Nov int8_float16 · names prompt · hotwords"."""
    import json
    try:
        m = json.loads(row["metadata_json"] or "{}")
    except ValueError:
        m = {}
    bits = [f"{row['created_at'][:16].replace('T', ' ')} {row['model_name']} {row['compute_type']}"]
    bits += [label for key, label in (("initial_prompt_used", "names"), ("hotwords_used", "hotwords"), ("style_hint_used", "hint"),
                                      ("audio_levelling", "levelled")) if m.get(key)]
    return " ".join(bits)


def campaign_names(conn, campaign_id):
    return [r[0] for r in conn.execute("select canonical_name from campaign_dictionary where campaign_id=?", (campaign_id,))]


def answers(conn, least=200):
    """Per recording the version with the most Reviewed lines (at least `least`): the answer."""
    best = {}
    for r in conn.execute("select t.id, t.recording_id, t.reviewed_count, x.campaign_id, coalesce(nullif(x.display_title,''), x.filename) "
                          "title from transcript_runs t join recordings x on x.id=t.recording_id where t.reviewed_count>=? "
                          "order by x.filename", (least,)):
        if r["recording_id"] not in best or r["reviewed_count"] > best[r["recording_id"]]["reviewed_count"]:
            best[r["recording_id"]] = r
    return list(best.values())


def score_sessions(conn, out=print, least=200, common=0, everyone=False):
    """Every transcription of every recording with enough Reviewed lines, against your final text. -> {label: result}"""
    import json
    results = {}
    for ans in answers(conn, least):
        row = conn.execute("select segments_json, speaker_map_json from transcript_runs where id=?", (ans["id"],)).fetchone()
        final, smap = json.loads(row[0]), json.loads(row[1] or "{}")
        names = campaign_names(conn, ans["campaign_id"])
        person = lambda s: ((smap.get(s.get("speaker_id")) or {}).get("player") or "no name")
        out(f"\n{ans['title']}: {ans['reviewed_count']} Reviewed lines")
        own = conn.execute("select raw_segments_json from transcript_runs where id=?", (ans["id"],)).fetchone()[0]
        edited = score(final, json.loads(own or "[]"), names)
        for r in conn.execute("select id, created_at, model_name, compute_type, metadata_json, raw_segments_json from transcript_runs "
                              "where recording_id=? order by created_at", (ans["recording_id"],)):
            heard = json.loads(r["raw_segments_json"] or "[]")
            if not heard:
                continue
            mine = r["id"] == ans["id"]
            res = score(final, heard, names, speaker=person)
            results[f"{ans['title']} | {r['created_at'][:16]}"] = res
            got, of = fixes_right(edited, res)
            out(line_for(("* " if mine else "  ") + settings_text(r), res)
                + ("" if mine or not of else f" | your fixes right {100 * got / of:3.0f}%"))
            if mine and everyone:
                for who, cell in sorted(res["speakers"].items(), key=lambda kv: -(kv[1]["words"])):
                    if cell["words"] >= 50:
                        out(f"      {who:14} {rate(cell):5.1f}% of {cell['words']} words")
            if mine and common:
                for (a, b), n in sorted(res["pairs"].items(), key=lambda kv: -kv[1])[:common]:
                    out(f"      {n:3} x heard \"{a}\", you wrote \"{b}\"")
    out("\n* = the version you edited: small faults you let pass count in its favour. Compare the others with each other.")
    return results


# ---- trials: other settings or another model on a fixed stretch ----------------------------------------------------
def trial(conn, recording_id, start, end, model="large-v3", compute="float16", beam=5, vad=0.4, hint=True, prompt="", audio=None,
          recordings="recordings", loaded=None, **extra):
    """Transcribe one stretch with the app's own options (changed as asked) -> segments in recording time. Saves nothing.
    The model must be on this PC already: nothing is downloaded."""
    import os
    from .range_transcribe import read_clip, shift_segments, whisper_options
    from .runtime import cuda_runtime_status, register_nvidia_dll_dirs
    if loaded is None:
        register_nvidia_dll_dirs()
        cuda_runtime_status()   # loads cublas / cudnn the way a full transcription does
        from faster_whisper import WhisperModel
        loaded = WhisperModel(model, device="cuda", compute_type=compute, local_files_only=True)
    samples, offset = read_clip(os.path.join(recordings, "processed_audio", f"{recording_id}.wav"), start, end)
    if audio is not None:
        samples = audio(samples)
    options = whisper_options(vad, beam, hint)
    if prompt:
        options["initial_prompt"] = prompt[-1500:]
    options.update(extra)
    segs, _info = loaded.transcribe(samples, **options)
    return shift_segments([{"start": s.start, "end": s.end, "text": s.text,
                            "words": [{"start": w.start, "end": w.end, "word": w.word, "probability": w.probability} for w in s.words or []]}
                           for s in segs], offset)


def _main(argv=None):
    import argparse
    import json
    import os
    p = argparse.ArgumentParser(prog="python -m app.transcript_eval",
                                description="Word error rate of each transcription against your Reviewed lines (read only).")
    p.add_argument("--least", type=int, default=200, help="only recordings with at least this many Reviewed lines (200)")
    p.add_argument("--common", type=int, default=0, metavar="N", help="also list the N commonest wrong words of the version you edited")
    p.add_argument("--people", action="store_true", help="also the score per person")
    p.add_argument("--save", metavar="NAME", help="keep the counts in data/transcript_scores/NAME.json")
    p.add_argument("--db", default="data/localsessionkeeper.sqlite3")
    a = p.parse_args(argv)
    conn = open_read_only(a.db)
    res = score_sessions(conn, least=a.least, common=a.common, everyone=a.people)
    conn.close()
    if a.save:
        folder = os.path.join("data", "transcript_scores")
        os.makedirs(folder, exist_ok=True)
        keep = {k: {"all": v["all"], "kinds": v["kinds"], "lines": v["lines"]} for k, v in res.items()}
        with open(os.path.join(folder, a.save + ".json"), "w", encoding="utf-8") as f:
            json.dump(keep, f, indent=1)
        print(f"Saved as '{a.save}' ({folder}).")


if __name__ == "__main__":
    _main()
