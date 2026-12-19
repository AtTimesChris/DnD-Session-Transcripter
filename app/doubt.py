"""v2.77 (N5, N6): Whisper's own doubt about the words it wrote. Qt-free.

Each line keeps Whisper's words with a probability (0 to 1). A word under DOUBT_WORD is underlined in the editor; a
line whose average is under DOUBT_LINE is listed by the "Least sure lines" filter. Only shown: nothing is changed.
A line whose text was edited after transcription has lost its word list, so it shows no doubt."""
import math
import re

DOUBT_WORD = 0.40   # measured on Sessions 6 and 8: about 1 word in 15 is under this
DOUBT_LINE = 0.60   # ... and about 1 line in 10 averages under this


def _norm(w):
    return re.sub(r"[^\w']", "", str(w or "")).casefold()


def doubtful_words(seg, threshold=DOUBT_WORD):
    """[(start char, end char, word, probability)] of the words in the line's text that Whisper was least sure of.
    The words are found in the text in order, so a word Whisper wrote twice is matched at the right place."""
    text = str(seg.get("text") or "")
    out, pos = [], 0
    for w in seg.get("words") or []:
        word = str(w.get("word") or "").strip()
        key = _norm(word)
        if not key:
            continue
        m = None
        for cand in re.finditer(r"[\w']+", text[pos:]):
            if _norm(cand.group(0)) == key:
                m = cand
                break
            if cand.start() > 40:   # not found close by: the text was changed here
                break
        if m is None:
            continue
        a, b = pos + m.start(), pos + m.end()
        pos = b
        p = w.get("probability")
        if p is not None and float(p) < threshold:
            out.append((a, b, text[a:b], float(p)))
    return out


def line_doubt(seg):
    """The average word probability of a line, or None when it has no word list (edited, or older transcripts)."""
    ps = [float(w["probability"]) for w in seg.get("words") or [] if w.get("probability") is not None and _norm(w.get("word"))]
    return sum(ps) / len(ps) if ps else None


# v2.83: the chance that a line's words are wrong, learnt from 6,042 Reviewed lines of five sessions (what Whisper wrote
# against what you made of it) and tried on each session with the other four: checking the third it doubts most finds
# about half of the wrong lines, and half of the lines about three quarters. The numbers are weights, nothing from a session.
_WEIGHTS = {"least": -2.394, "mean": -2.661, "under_half": -1.170, "words": 0.021, "per_second": 0.071, "first": 0.878}
_START = 1.227
FIRST_SHARE, NEXT_SHARE = 0.30, 0.50


def chance_wrong(seg):
    """0 to 1, or None when the line has no word list (edited, or an older transcript)."""
    ps = [float(w["probability"]) for w in seg.get("words") or [] if w.get("probability") is not None and _norm(w.get("word"))]
    if not ps:
        return None
    length = max(0.0, float(seg.get("end") or 0) - float(seg.get("start") or 0))
    has = {"least": min(ps), "mean": sum(ps) / len(ps), "under_half": sum(p < 0.5 for p in ps) / len(ps), "words": len(ps),
           "per_second": len(ps) / (length + 0.3), "first": ps[0]}
    return 1 / (1 + math.exp(-(_START + sum(_WEIGHTS[k] * v for k, v in has.items()))))


def check_order(segments):
    """The lines not yet Reviewed by how likely their words are wrong: {"first": ids (the worst 30%), "next": ids (the
    next 20%), "rest": ids (probably right)}. Lines without a word list are in none of them. The shares are of every line
    with a word list, Reviewed ones included, so the groups do not shift while you work through them."""
    ranked = sorted(((chance_wrong(s), i) for i, s in enumerate(segments) if s.get("words")), key=lambda x: (-(x[0] or 0), x[1]))
    ranked = [(p, segments[i]) for p, i in ranked if p is not None]
    out = {"first": set(), "next": set(), "rest": set()}
    for n, (_p, s) in enumerate(ranked):
        if not s.get("speaker_confirmed"):
            out["first" if n < FIRST_SHARE * len(ranked) else "next" if n < NEXT_SHARE * len(ranked) else "rest"].add(s.get("_edit_id"))
    return out


def is_least_sure(seg, threshold=DOUBT_LINE):
    d = line_doubt(seg)
    return d is not None and d < threshold
