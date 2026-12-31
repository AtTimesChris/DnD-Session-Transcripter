"""v2.71: notable quotes. A quote is one or more transcript lines you chose to keep, with who said them, when, and a
short note on what was going on. Suggestions are a ranked list for you to tick: nothing is kept by itself, and no AI
is used. Qt-free; tested in tests/test_v271_quotes.py and tests/test_v272_notes.py.

What makes a line a likely quote (each adds to its score, and is named in "why"):
- it is short enough to quote (4 to 22 words) and its speaker is ticked Reviewed, so the name on it can be trusted;
- the table reacts in the next few seconds: laughter, "that's a quote", "write that down", or people exclaiming
  ("oh my god", "brilliant"). People merely talking afterwards is not a sign: a table talks over every line;
- the same words come back later in the session (a running joke);
- v2.72: it names something from the campaign (an NPC, a place, an item: Campaign names), or is said in character
  (first person, or the DM speaking to "you"), and is not table talk (phones, breaks, rules, sheets, food).

v2.72: each suggestion has tags (funny, campaign, in character, said again, called a quote) to filter the list by;
table talk is marked and sorted last, and a quote can be several lines (a set-up and its pay-off)."""
import re
from .clock import clock

MIN_WORDS, MAX_WORDS = 4, 22
REACT_SECONDS = 8.0
TAGS = [("funny", "Funny (laughter or reactions)"), ("campaign", "Names the campaign"), ("character", "In character"),
        ("again", "Said again later"), ("called", "Called a quote")]

_LAUGH = re.compile(r"\b(?:ha(?:\s*ha)+|haha+|hehe+|lol|lmao)\b|\[\s*laugh\w*\s*\]|\(\s*laugh\w*\s*\)|\blaugh(?:s|ing|ter)?\b", re.I)
_CALLED = re.compile(r"\b(?:that'?s (?:a|the) quote|quote of the (?:night|session|day)|write that down|put that on a (?:shirt|t-?shirt|mug)|"
                     r"out of context|i'?m (?:writing|noting) that down|best line)\b", re.I)
_WOW = re.compile(r"\b(?:oh my god|oh no|what the|no way|brilliant|amazing|that'?s (?:so )?(?:good|great|funny|dark|awful|terrible)|"
                  r"i love (?:it|that)|jesus|bloody hell|wow)\b", re.I)
_FIRST = re.compile(r"\b(?:i|i'm|i'll|i've|i'd|my|me|we|we're|our)\b", re.I)
_AT_YOU = re.compile(r"\byou(?:'re|r)?\b", re.I)
_RULES = re.compile(r"\b(?:roll|rolled|d20|d\d+|plus \d|advantage|disadvantage|initiative|hit points?|hp|damage|saving throw|spell slot|"
                    r"armou?r class|\bac\b|modifier|bonus action|check)\b|\d", re.I)
# v2.72: talk about the game night itself, not the story
_TABLE = re.compile(r"\b(?:phone|text(?:ed|ing)?|toilet|bathroom|loo|break|pizza|snack|crisps|chocolate|tea|coffee|beer|drink of|tomorrow|"
                    r"tonight|last (?:week|session|time)|next (?:week|session|time)|session|campaign|character sheet|sheet|d&d|dnd|beyond|"
                    r"level(?:led|ing)? up|level \w+|spell(?:s)? list|subclass|multiclass|homebrew|rule(?:s|book)?|handbook|dm screen|"
                    r"screen|dice|recording|microphone|mic|discord|work|shift|car|drive home|what time|page|pdf|app|website|laptop)\b", re.I)
_ACTION = re.compile(r"\b(?:i (?:want to|would like to|am going to|'m going to|'m gonna|will|'ll|try to|attack|cast|grab|run|say|tell|ask|"
                     r"look|walk|sneak|kill|stab|punch|kiss|lick|eat|drink|steal|open|throw|jump|climb|hide)|we (?:should|could|need to|must))\b", re.I)
_FILLER = re.compile(r"^(?:\W*(?:um+|uh+|er+|okay|ok|yeah|yes|no|right|so|well|like|and|but|oh|hmm+)\W*)+$", re.I)
_WORD = re.compile(r"[a-z']+", re.I)


def _words(text):
    return _WORD.findall(str(text or "").lower().replace("\u2019", "'"))


def _fingerprint(text):
    """The line's longer words in order, to spot it said again."""
    return " ".join(w for w in _words(text) if len(w) > 3)


def _name_pattern(names):
    """One pattern for the campaign's names of 4 letters or more (whole words), or None."""
    usable = sorted({str(n).strip() for n in (names or ()) if len(str(n).strip()) >= 4}, key=len, reverse=True)
    if not usable:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(n) for n in usable[:1500]) + r")(?!\w)", re.I)


LEARN_MIN = 30   # v2.77: kept and dismissed suggestions needed (each) before your choices change the order


def table_words_pattern(words):
    """v2.77 (A): your own Table talk words as one pattern (whole words, any case), or None."""
    ws = sorted({str(w).strip() for w in words or () if str(w).strip()}, key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in ws) + r")(?!\w)", re.I) if ws else None


def count_choice(counts, suggestion, kept):
    """v2.77 (B): add one suggestion you kept (or dismissed) to the tallies {"kept": {tag: n, "_n": n}, "dismissed": …}.
    Table talk counts as the tag "table". Returns a new dict."""
    out = {k: dict(v) for k, v in (counts or {}).items()}
    side = out.setdefault("kept" if kept else "dismissed", {})
    side["_n"] = side.get("_n", 0) + 1
    for t in set(suggestion.get("tags") or []) | ({"table"} if suggestion.get("table_talk") else set()):
        side[t] = side.get(t, 0) + 1
    return out


def learned_weights(counts, need=LEARN_MIN):
    """v2.77 (B): {tag: score change} from your choices, once you kept and dismissed at least `need` each; else {}.
    A kind three times commoner in what you keep than in what you dismiss gains, the reverse loses (at most ±3)."""
    k, d = (counts or {}).get("kept") or {}, (counts or {}).get("dismissed") or {}
    nk, nd = k.get("_n", 0), d.get("_n", 0)
    if nk < need or nd < need:
        return {}
    tags = (set(k) | set(d)) - {"_n"}
    return {t: round(3.0 * (k.get(t, 0) / nk - d.get(t, 0) / nd), 2) for t in tags}


def learn_summary(counts, need=LEARN_MIN):
    """v2.77: one line on what the list has learnt from you (or how many more choices it needs)."""
    k, d = (counts or {}).get("kept") or {}, (counts or {}).get("dismissed") or {}
    nk, nd = k.get("_n", 0), d.get("_n", 0)
    if nk < need or nd < need:
        return f"Learning from your choices: {nk} kept and {nd} dismissed so far; it starts at {need} of each."
    share = lambda side, n, t: f"{round(100 * side.get(t, 0) / n)}%"
    parts = [f"{TAG_LABEL.get(t, t)} {share(k, nk, t)} kept / {share(d, nd, t)} dismissed" for t in ("character", "funny", "campaign", "table")]
    return "Learnt from your choices: " + " · ".join(parts)


TAG_LABEL = {"character": "in character", "funny": "funny", "campaign": "names the campaign", "table": "table talk",
             "again": "said again", "called": "called a quote"}


def suggest_quotes(segments, kept=(), dismissed=(), limit=60, names=(), dm=(), table_words=(), weights=None):
    """segments: the transcript lines (dicts: start, end, speaker_id, text, _edit_id, speaker_confirmed).
    kept / dismissed: line ids already kept as quotes or dismissed (left out). names: Campaign names (NPCs, places,
    items). dm: the DM's speaker ids.
    -> [{"edit_id", "start", "end", "speaker_id", "text", "score", "why": [reasons], "tags": [tag], "table_talk",
    "reviewed"}], best first."""
    skip = set(kept or ()) | set(dismissed or ())
    dm = set(dm or ())
    named = _name_pattern(names)
    own_table = table_words_pattern(table_words)   # v2.77 (A)
    weights = weights or {}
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
        score, why, tags = 0.0, [], []
        after = [x for x in segs[i + 1:i + 9] if float(x.get("start") or 0) - end <= REACT_SECONDS]
        other = [x for x in after if (x.get("speaker_id") or "") != sid]
        if any(_CALLED.search(str(x.get("text") or "")) for x in after):
            score += 4.0; why.append("someone called it a quote"); tags.append("called")
        if any(_LAUGH.search(str(x.get("text") or "")) for x in other):
            score += 3.0; why.append("laughter after it"); tags.append("funny")
        wowed = {x.get("speaker_id") for x in other if _WOW.search(str(x.get("text") or ""))}
        if len(wowed) >= 2:
            score += 2.5; why.append(f"{len(wowed)} people reacted")
            if "funny" not in tags:
                tags.append("funny")
        times = again.get(_fingerprint(text), [])
        if len([x for x in times if x - t > 60]) >= 1 and len(_fingerprint(text).split()) >= 4:
            score += 2.0; why.append("said again later"); tags.append("again")
        if len(wowed) == 1:
            score += 1.0; why.append("someone reacted")
        hit = named.search(text) if named else None
        table_talk = bool(_TABLE.search(text)) or bool(own_table and own_table.search(text))
        in_character = (not table_talk) and bool(_ACTION.search(text) or (sid in dm and _AT_YOU.search(text)) or
                                                 (hit and _FIRST.search(text)))
        if hit and not table_talk:
            # v2.72: a line about the campaign's own people and places is worth offering with one weaker sign
            score += 1.5; why.append(f"names {hit.group(0)}"); tags.append("campaign")
        if not why or (tags == ["campaign"] and not (in_character or len(wowed))):
            continue   # a sign is needed: a table talks over every line, so "people spoke after it" says nothing
        if in_character:
            score += 1.0; why.append("in character"); tags.append("character")
        elif _FIRST.search(text):
            score += 0.25
        voices = {x.get("speaker_id") for x in other if x.get("speaker_id")}
        if len(voices) >= 3:
            score += 0.5
        if table_talk:
            score -= 2.0; why.append("looks like table talk")
        if s.get("speaker_confirmed"):
            score += 1.0
        score += 0.5 if 6 <= n <= 16 else 0.0
        if weights:   # v2.77 (B): what you keep and dismiss moves the kinds up or down
            change = sum(weights.get(t, 0.0) for t in set(tags)) + (weights.get("table", 0.0) if table_talk else 0.0)
            if change:
                score += change; why.append(f"your choices {'+' if change > 0 else ''}{change:g}")
        out.append({"edit_id": eid, "start": t, "end": end, "speaker_id": sid, "text": text, "score": round(score, 2),
                    "why": why, "tags": tags, "table_talk": table_talk, "reviewed": bool(s.get("speaker_confirmed"))})
    out.sort(key=lambda q: (q["table_talk"], -q["score"], q["start"]))
    return out[:limit] if limit else out


def combine_lines(lines, who):
    """Several lines kept as one quote (a set-up and its pay-off). lines: transcript lines in any order; who: a
    speaker id -> name. -> {"edit_id" (the first line's), "start", "end", "speaker_id", "speaker_name", "text"}.
    One line keeps its words as they are; several are written as "Name: words", one per line."""
    lines = sorted((l for l in lines if " ".join(str(l.get("text") or "").split())), key=lambda l: float(l.get("start") or 0))
    if not lines:
        return None
    names = []
    for l in lines:
        name = (who(l.get("speaker_id")) if l.get("speaker_id") else "") or "Unknown"
        if name not in names:
            names.append(name)
    clean = lambda l: " ".join(str(l.get("text") or "").split())
    if len(lines) == 1:
        text = clean(lines[0])
    else:
        text = "\n".join(f"{(who(l.get('speaker_id')) if l.get('speaker_id') else '') or 'Unknown'}: {clean(l)}" for l in lines)
    return {"edit_id": lines[0].get("_edit_id") or "", "start": float(lines[0].get("start") or 0),
            "end": max(float(l.get("end") or 0) for l in lines), "speaker_id": lines[0].get("speaker_id") or "" if len(names) == 1 else "",
            "speaker_name": ", ".join(names), "text": text, "reviewed": all(l.get("speaker_confirmed") for l in lines)}


def neighbour(lines, start, end, before=True):
    """The transcript line just before `start` (or just after `end`), to add to a quote; None at either end."""
    ordered = sorted((l for l in lines if str(l.get("text") or "").strip()), key=lambda l: float(l.get("start") or 0))
    if before:
        earlier = [l for l in ordered if float(l.get("start") or 0) < float(start) - 0.01]
        return earlier[-1] if earlier else None
    later = [l for l in ordered if float(l.get("start") or 0) > float(start) + 0.01 and float(l.get("start") or 0) >= float(end) - 0.5]
    return later[0] if later else None


def extend_text(quote_text, speaker_name, line, who, before=True):
    """A kept quote's words with one more line put before or after it, as "Name: words" lines."""
    name = (who(line.get("speaker_id")) if line.get("speaker_id") else "") or "Unknown"
    extra = f"{name}: {' '.join(str(line.get('text') or '').split())}"
    body = quote_text if "\n" in quote_text else f"{speaker_name or 'Unknown'}: {quote_text}"   # one line had no name on it
    return f"{extra}\n{body}" if before else f"{body}\n{extra}"


def joined(old, new):
    """v2.159: a quote there is and the lines now kept on its first line, as one quote: no line of either is lost, and the words of a line in both are as
    they are now. old, new: {"text", "start", "end", "speaker_id", "speaker_name"}. -> such a dict: new itself when it has every line of old."""
    import difflib
    said = lambda p: " ".join(_words(p.partition(": ")[2]))
    had, now = (str(q.get("text") or "").split("\n") for q in (old, new))
    if len(had) < 2:
        return new
    if len(now) < 2:
        return old
    out, at, both = [], 0, 0
    for p in had:
        j = next((j for j in range(at, len(now)) if said(now[j]) == said(p) or difflib.SequenceMatcher(None, said(now[j]), said(p)).ratio() >= 0.8), None)
        if j is None:
            out.append(p)
        else:
            out += now[at:j + 1]; at = j + 1; both += 1
    out += now[at:]
    if both == len(had):
        return new
    if both == len(now):
        return old
    names = list(dict.fromkeys(p.partition(": ")[0] for p in out))
    return {**new, "text": "\n".join(out), "start": min(float(q.get("start") or 0) for q in (old, new)), "end": max(float(q.get("end") or 0) for q in (old, new)),
            "speaker_name": ", ".join(names), "speaker_id": new.get("speaker_id") or "" if len(names) == 1 else ""}


def lines_in(q, lines):
    """v2.157: {the ids of the transcript lines whose words a quote of several lines holds}: they come back as suggestions when the quote goes."""
    clean = lambda t: " ".join(str(t or "").split()); said = {clean(p.partition(": ")[2]) for p in str(q.get("text") or "").split("\n")} - {""}
    return {l.get("_edit_id") for l in lines if l.get("_edit_id") and clean(l.get("text")) in said
            and float(q.get("start") or 0) - 1 <= float(l.get("start") or 0) <= float(q.get("end") or 0) + 1}


def guess_said_as(text):
    """v2.73: 'character' when a quote reads as said in character (an action, or speaking to someone, with no talk
    about the game night), 'table' when it is about the game night, rules or numbers, else 'character' for a first-
    person line and 'table' otherwise. A guess you can change on each quote."""
    text = " ".join(str(text or "").split())
    if _TABLE.search(text) or _RULES.search(text):
        return "table"
    if _ACTION.search(text) or _FIRST.search(text) or _AT_YOU.search(text):
        return "character"
    return "table"


def said_as(q):
    """The quote's 'character' / 'table': your choice if made, else the guess."""
    v = str(q.get("said_as") or "")
    return v if v in ("character", "table") else guess_said_as(q.get("text"))


def _as_character(name, characters):
    """A player's name as their character's ("Pat" -> "Mira (Pat)"); a name that is already a character, or a
    player with no character, stays as it is."""
    name = str(name or "").strip()
    chars = {str(k).strip().casefold(): str(v).strip() for k, v in (characters or {}).items() if v}
    if name.casefold() in chars:
        return f"{chars[name.casefold()]} ({name})"
    return name


def speaker_now(q, lines, who):
    """v2.155: a kept quote whose line has another speaker by now (you corrected it after). lines: the transcript's lines; who: speaker id -> name.
    -> {"name", "speaker_id", "longer"} or None. longer: a quote of several lines, where the names stand in the words: only said, not changed."""
    text = str(q.get("text") or "")
    clean = lambda t: " ".join(str(t or "").split())
    if "\n" not in text:
        line = next((s for s in lines if q.get("edit_id") and s.get("_edit_id") == q["edit_id"]), None)
        sid = (line or {}).get("speaker_id") or ""
        name = (who(sid) or "") if sid else ""
        if not name or name == q.get("speaker_name") or sid == q.get("speaker_id") or name == who(q.get("speaker_id") or ""):   # the same speaker by another name (a player named later) is no other person
            return None
        return {"name": name, "speaker_id": sid, "longer": False}
    people = {who(sid) for sid in {s.get("speaker_id") or "" for s in lines} if sid}
    near = {clean(s.get("text")): s.get("speaker_id") or "" for s in lines
            if float(q.get("start") or 0) - 1 <= float(s.get("start") or 0) <= float(q.get("end") or 0) + 1}
    for part in text.split("\n"):
        name, sep, said = part.partition(": ")
        sid = near.get(clean(said)) if sep else ""
        now = (who(sid) or "") if sid else ""
        if now and now != name and name in people:   # a name nobody has any more: that speaker was renamed, not the line given to another
            return {"name": now, "speaker_id": sid, "longer": True}
    return None


def shown_name(q, characters=None):
    """v2.73: who a quote is credited to: the character for a quote said in character, the player for one said at
    the table. characters: {player: character}."""
    names = [n.strip() for n in str(q.get("speaker_name") or "").split(",") if n.strip()] or ["Unknown"]
    if said_as(q) == "character" and characters:
        names = [_as_character(n, characters) for n in names]
    return ", ".join(names)


def shown_text(q, characters=None):
    """A several-line quote's "Name: words" lines with the names credited as shown_name does."""
    text = str(q.get("text") or "")
    if "\n" not in text or said_as(q) != "character" or not characters:
        return text
    out = []
    for part in text.split("\n"):
        name, sep, rest = part.partition(": ")
        out.append(f"{_as_character(name, characters)}{sep}{rest}" if sep and len(name) <= 40 else part)
    return "\n".join(out)


def quotes_markdown(quotes, session="", characters=None):
    """The kept quotes in time order as an Obsidian-style section: a callout per quote with speaker, time and note.
    v2.73: characters ({player: character}): quotes said in character are credited to the character."""
    lines = [f"## Quotes{': ' + session if session else ''}", ""]
    for q in sorted(quotes, key=lambda q: float(q.get("start") or 0)):
        who = shown_name(q, characters)
        parts = [" ".join(p.split()) for p in shown_text(q, characters).split("\n") if p.strip()]
        if len(parts) > 1:
            lines.extend(f"> {p}" for p in parts)
            lines.append(f"> — {clock(q.get('start'))}" + (f" · {q['note']}" if q.get("note") else ""))
        else:
            lines.append(f"> “{parts[0] if parts else ''}”")
            lines.append(f"> — {who}, {clock(q.get('start'))}" + (f" · {q['note']}" if q.get("note") else ""))
        lines.append("")
    if len(lines) == 2:
        lines.append("No quotes kept yet.")
    return "\n".join(lines).rstrip() + "\n"
