"""v2.75: who spoke for how long, things said to remember, and bookmarks (Qt-free; tested in tests/test_v275_batch.py).

- by_speaker(segments): {speaker id: (seconds, lines)}.
- by_person(segments, speaker_map): [(name, role, seconds, lines)], longest first; two speaker ids of one player are
  added together.
- to_remember(segments, name): lines that say something is to be remembered ("don't forget", "next session").
- bookmarks: a list of {"t", "text"} kept per transcript version; toggle() adds or removes one by its start time.

Nothing here changes a transcript."""
import re


def _length(seg):
    try:
        return max(0.0, float(seg.get("end") or 0) - float(seg.get("start") or 0))
    except (TypeError, ValueError):
        return 0.0


def by_speaker(segments):
    out = {}
    for s in segments or ():
        sid = s.get("speaker_id") or ""
        secs, lines = out.get(sid, (0.0, 0))
        out[sid] = (secs + _length(s), lines + 1)
    return out


def by_person(segments, speaker_map):
    """[(name, role, seconds, lines)] longest first. name is the player (else the character, else the speaker id);
    lines with no speaker are under ''."""
    people = {}
    for sid, (secs, lines) in by_speaker(segments).items():
        m = (speaker_map or {}).get(sid)
        m = m if isinstance(m, dict) else {}
        name = (m.get("player") or "").strip() or (m.get("character") or "").strip() or sid
        role = (m.get("role") or "").strip()
        key = name.casefold()
        old = people.get(key)
        people[key] = (name, role or (old[1] if old else ""), secs + (old[2] if old else 0.0), lines + (old[3] if old else 0))
    return sorted(people.values(), key=lambda p: (-p[2], p[0].casefold()))


def minutes_text(seconds):
    """"1 h 12 min", "42 min", "under a minute"."""
    minutes = int(round(float(seconds or 0) / 60.0))
    if minutes < 1:
        return "under a minute"
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def share_text(seconds, total):
    return f"{round(100.0 * seconds / total)}%" if total else ""


_REMEMBER = re.compile(
    r"\b(?:don'?t (?:let me |you |we )?forget|do not forget|remember to|remember that|we (?:still )?need to remember"
    r"|remind me|note to self|make a note|write that down|next (?:session|time we play|week we)|for next time"
    r"|we still (?:need|have) to)\b", re.IGNORECASE)


def to_remember(segments, name=lambda sid: sid, limit=40):
    """[{"start", "who", "text"}] in time order: lines that say something is to be remembered. Only listed."""
    out = []
    for s in sorted(segments or (), key=lambda s: float(s.get("start") or 0)):
        text = " ".join(str(s.get("text") or "").split())
        if len(text.split()) >= 4 and _REMEMBER.search(text):
            out.append({"start": float(s.get("start") or 0), "who": name(s.get("speaker_id") or ""), "text": text})
            if len(out) >= limit:
                break
    return out


# ---- bookmarks ----
NEAR = 0.05   # seconds: a bookmark belongs to the line that starts at its time


def is_marked(marks, start):
    return any(abs(float(m.get("t", -1)) - float(start)) <= NEAR for m in marks or ())


def toggle(marks, start, text=""):
    """-> (new list in time order, True when added / False when removed)."""
    marks = [dict(m) for m in marks or ()]
    if is_marked(marks, start):
        return [m for m in marks if abs(float(m.get("t", -1)) - float(start)) > NEAR], False
    marks.append({"t": round(float(start), 3), "text": " ".join(str(text or "").split())[:80]})
    return sorted(marks, key=lambda m: float(m["t"])), True


# ---- lines repeated word for word ----
_WORDS = re.compile(r"[a-z0-9']+")


def repeated_lines(segments, within=20.0, min_words=4):
    """Indices of lines that say the same words as a line up to `within` seconds before them (Whisper sometimes writes
    a sentence again). A line of fewer than `min_words` words is never listed ("Yeah. Yeah." is real talk). The first
    time it is said is not listed: only the repeats. Flag only."""
    order = sorted(range(len(segments or ())), key=lambda k: float(segments[k].get("start") or 0))
    seen, out = [], set()
    for k in order:
        s = segments[k]
        words = _WORDS.findall(str(s.get("text") or "").casefold())
        start = float(s.get("start") or 0)
        seen = [(t, w) for t, w in seen if start - t <= within]
        if len(words) >= min_words:
            if any(w == words for _t, w in seen):
                out.add(k)
            seen.append((start, words))
    return out
