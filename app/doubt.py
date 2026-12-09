"""v2.77 (N5, N6): Whisper's own doubt about the words it wrote. Qt-free.

Each line keeps Whisper's words with a probability (0 to 1). A word under DOUBT_WORD is underlined in the editor; a
line whose average is under DOUBT_LINE is listed by the "Least sure lines" filter. Only shown: nothing is changed.
A line whose text was edited after transcription has lost its word list, so it shows no doubt."""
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


def is_least_sure(seg, threshold=DOUBT_LINE):
    d = line_doubt(seg)
    return d is not None and d < threshold
