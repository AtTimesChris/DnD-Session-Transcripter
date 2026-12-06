"""v2.65: search every transcript of a campaign for words (Qt-free).

A query is words that must all be on the line, in any order; "words in quotes" must be together in that order. Matching
ignores case and accents. "Whole words" stops "elf" matching "shelf". Each hit is one line, with the spans to highlight.
"""
import re
import unicodedata

__all__ = ["parse_query", "search_runs", "speaker_name", "highlight_html"]


def _fold(text):
    """Lower case, accents taken off, the same length as the text (so spans found in it fit the original)."""
    text = str(text or "")
    if text.isascii():
        return text.lower()
    out = []
    for ch in text:
        base = unicodedata.normalize("NFD", ch)
        base = "".join(c for c in base if not unicodedata.combining(c)) or ch
        out.append(base.casefold()[:1] or ch)
    return "".join(out)


def parse_query(query):
    """The query's terms: phrases in quotes stay together; the rest is split on spaces. Folded."""
    terms = []
    for phrase, word in re.findall(r'"([^"]+)"|(\S+)', str(query or "")):
        term = _fold((phrase or word).strip())
        if term and term not in terms:
            terms.append(term)
    return terms


def _pattern(term, whole_words):
    body = r"\s+".join(re.escape(part) for part in term.split())
    return re.compile(rf"(?<!\w){body}(?!\w)" if whole_words else body)


def speaker_name(sid, speaker_map):
    """Who said the line: the mapped player, "DM", or the speaker id."""
    m = (speaker_map or {}).get(sid) or {}
    if isinstance(m, dict):
        player = (m.get("player") or "").strip()
        if player:
            return player
        if (m.get("role") or "") == "DM":
            return "DM"
    return str(sid or "").replace("SPEAKER_", "Speaker ") or "?"


def search_runs(runs, query, whole_words=False, speaker="", limit=2000):
    """Search transcripts. `runs` is a list of dicts: run_id, session, segments, speaker_map (and optionally order).
    Returns (hits, more): hits are dicts run_id, session, start, end, speaker, text, spans, before, after, reviewed;
    `more` is True when the limit cut the list short. `speaker` (a name from speaker_name) keeps only that person."""
    terms = parse_query(query)
    if not terms:
        return [], False
    patterns = [_pattern(t, whole_words) for t in terms]
    hits = []
    for run in runs:
        segs = [s for s in (run.get("segments") or []) if isinstance(s, dict)]
        smap = run.get("speaker_map") or {}
        for i, seg in enumerate(segs):
            text = str(seg.get("text") or "").strip()
            if not text:
                continue
            who = speaker_name(seg.get("speaker_id"), smap)
            if speaker and who != speaker:
                continue
            folded = _fold(text)
            spans = []
            for pat in patterns:
                found = [(m.start(), m.end()) for m in pat.finditer(folded)]
                if not found:
                    spans = None
                    break
                spans.extend(found)
            if not spans:
                continue
            hits.append({"run_id": run.get("run_id"), "session": run.get("session", ""),
                         "start": float(seg.get("start") or 0), "end": float(seg.get("end") or 0),
                         "speaker": who, "text": text, "spans": _merge(spans),
                         "reviewed": bool(seg.get("speaker_confirmed")),
                         "before": str(segs[i - 1].get("text") or "").strip() if i > 0 else "",
                         "after": str(segs[i + 1].get("text") or "").strip() if i + 1 < len(segs) else ""})
            if len(hits) >= limit:
                return hits, True
    return hits, False


def _merge(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def highlight_html(text, spans, mark="<b style='background:#FFE58A;color:#111'>", end="</b>"):
    """The text as HTML with the spans marked."""
    import html
    out, pos = [], 0
    for a, b in spans:
        out.append(html.escape(text[pos:a])); out.append(mark + html.escape(text[a:b]) + end); pos = b
    out.append(html.escape(text[pos:]))
    return "".join(out)
