"""v2.71: notable quotes. A quote is a transcript line you chose to keep, with who said it, when, and a short note
on what was going on. Suggestions are a ranked list for you to tick: nothing is kept by itself, and no AI is used.
Qt-free; tested in tests/test_v271_quotes.py.

What makes a line a likely quote (each adds to its score, and is named in "why"):
- it is short enough to quote (4 to 22 words) and its speaker is ticked Reviewed, so the name on it can be trusted;
- the table reacts in the next few seconds: laughter, "that's a quote", "write that down", or two or more people
  exclaiming ("oh my god", "brilliant"). People merely talking afterwards is not a sign: a table talks over every line;
- it is said in the first person ("I", "my", "we") or straight at someone ("you");
- the same words come back later in the session (a running joke)."""
import re

MIN_WORDS, MAX_WORDS = 4, 22
REACT_SECONDS = 8.0

_LAUGH = re.compile(r"\b(?:ha(?:\s*ha)+|haha+|hehe+|lol|lmao)\b|\[\s*laugh\w*\s*\]|\(\s*laugh\w*\s*\)|\blaugh(?:s|ing|ter)?\b", re.I)
_CALLED = re.compile(r"\b(?:that'?s (?:a|the) quote|quote of the (?:night|session|day)|write that down|put that on a (?:shirt|t-?shirt|mug)|"
                     r"out of context|i'?m (?:writing|noting) that down|best line)\b", re.I)
_WOW = re.compile(r"\b(?:oh my god|oh no|what the|no way|brilliant|amazing|that'?s (?:so )?(?:good|great|funny|dark|awful|terrible)|"
                  r"i love (?:it|that)|jesus|bloody hell|wow)\b", re.I)
_FIRST = re.compile(r"\b(?:i|i'm|i'll|i've|i'd|my|me|we|we're|our)\b", re.I)
_AT_YOU = re.compile(r"\byou(?:'re|r)?\b", re.I)
_RULES = re.compile(r"\b(?:roll|rolled|d20|d\d+|plus \d|advantage|disadvantage|initiative|hit points?|hp|damage|saving throw|spell slot|"
                    r"armou?r class|\bac\b|modifier|bonus action|check)\b|\d", re.I)
_FILLER = re.compile(r"^(?:\W*(?:um+|uh+|er+|okay|ok|yeah|yes|no|right|so|well|like|and|but|oh|hmm+)\W*)+$", re.I)
_WORD = re.compile(r"[a-z']+", re.I)


def _words(text):
    return _WORD.findall(str(text or "").lower())


def _fingerprint(text):
    """The line's longer words in order, to spot it said again."""
    return " ".join(w for w in _words(text) if len(w) > 3)


def suggest_quotes(segments, kept=(), dismissed=(), limit=60):
    """segments: the transcript lines (dicts: start, end, speaker_id, text, _edit_id, speaker_confirmed).
    kept / dismissed: line ids already kept as quotes or dismissed (left out).
    -> [{"edit_id", "start", "end", "speaker_id", "text", "score", "why": [reasons], "reviewed"}], best first."""
    skip = set(kept or ()) | set(dismissed or ())
    segs = sorted((s for s in segments if str(s.get("text") or "").strip()), key=lambda s: float(s.get("start") or 0))
    again = {}
    for s in segs:
        fp = _fingerprint(s.get("text"))
        if len(fp.split()) >= 3:
            again.setdefault(fp, []).append(float(s.get("start") or 0))
    out = []
    for i, s in enumerate(segs):
        text = " ".join(str(s.get("text") or "").split())
        eid = s.get("_edit_id")
        n = len(_words(text))
        if eid in skip or not MIN_WORDS <= n <= MAX_WORDS or _FILLER.match(text):
            continue
        if _RULES.search(text) or _CALLED.search(text) or (_LAUGH.search(text) and n <= 6):
            continue   # table talk about rules and numbers, or the reaction itself, is not the quote
        t, end, sid = float(s.get("start") or 0), float(s.get("end") or 0), s.get("speaker_id") or ""
        score, why = 0.0, []
        after = [x for x in segs[i + 1:i + 9] if float(x.get("start") or 0) - end <= REACT_SECONDS]
        other = [x for x in after if (x.get("speaker_id") or "") != sid]
        if any(_CALLED.search(str(x.get("text") or "")) for x in after):
            score += 4.0; why.append("someone called it a quote")
        if any(_LAUGH.search(str(x.get("text") or "")) for x in other):
            score += 3.0; why.append("laughter after it")
        wowed = {x.get("speaker_id") for x in other if _WOW.search(str(x.get("text") or ""))}
        if len(wowed) >= 2:
            score += 2.5; why.append(f"{len(wowed)} people reacted")
        times = again.get(_fingerprint(text), [])
        if len([x for x in times if x - t > 60]) >= 1 and len(_fingerprint(text).split()) >= 4:
            score += 2.0; why.append("said again later")
        if len(wowed) == 1:
            score += 1.0; why.append("someone reacted")
        if not why:
            continue   # a sign is needed: a table talks over every line, so "people spoke after it" says nothing
        voices = {x.get("speaker_id") for x in other if x.get("speaker_id")}
        if len(voices) >= 3:
            score += 0.5
        if _FIRST.search(text):
            score += 0.5; why.append("first person")
        elif _AT_YOU.search(text):
            score += 0.25
        if s.get("speaker_confirmed"):
            score += 1.0
        score += 0.5 if 6 <= n <= 16 else 0.0
        out.append({"edit_id": eid, "start": t, "end": end, "speaker_id": sid, "text": text, "score": round(score, 2),
                    "why": why, "reviewed": bool(s.get("speaker_confirmed"))})
    out.sort(key=lambda q: (-q["score"], q["start"]))
    return out[:limit] if limit else out


def clock(seconds):
    s = int(float(seconds or 0))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def quotes_markdown(quotes, session=""):
    """The kept quotes in time order as an Obsidian-style section: a callout per quote with speaker, time and note."""
    lines = [f"## Quotes{': ' + session if session else ''}", ""]
    for q in sorted(quotes, key=lambda q: float(q.get("start") or 0)):
        who = q.get("speaker_name") or "Unknown"
        lines.append(f"> “{' '.join(str(q.get('text') or '').split())}”")
        lines.append(f"> — {who}, {clock(q.get('start'))}" + (f" · {q['note']}" if q.get("note") else ""))
        lines.append("")
    if len(lines) == 2:
        lines.append("No quotes kept yet.")
    return "\n".join(lines).rstrip() + "\n"
