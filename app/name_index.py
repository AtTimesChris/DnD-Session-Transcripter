"""v2.82 (N172): the campaign's people and places, each with the sessions it was said in (Qt-free). Written as one note
in the Obsidian export; only the part between its markers is replaced on a later export, so your own writing stays."""
import re
from pathlib import Path

from .file_names import write_whole

KINDS = ("Character", "NPC", "Location", "Item", "Spell", "Monster / Creature", "Group", "Faction / Organisation", "Deity", "Region / Plane", "Quest", "Event", "Game", "Other")   # the kinds of Campaign names: the one list
CATEGORIES = ("NPC", "Location", "Group", "Faction / Organisation", "Monster / Creature", "Character", "Item", "Deity", "Event", "Game")   # spells and feats are rules, not people or places
_BLOCK = "%% sk:begin names %%\n{body}\n%% sk:end names %%"
_PATTERN = re.compile(r"%% sk:begin names %%\n.*?\n?%% sk:end names %%", re.S)


def kind_of(kind, source=""):
    """v2.154: a kind as the program knows it: until then Add a name in Correct names had words of its own, which nothing else understood.
    "Character / campaign name" also stands for "not known" (names learned from your edits): a character only where you chose it."""
    if kind == "Character / campaign name" and source == "Correct names":
        return "Character"
    return {"Place": "Location", "Creature": "Monster / Creature", "Faction": "Faction / Organisation"}.get(kind, kind)


def _names(entry):
    out = [str(entry["canonical_name"] or "").strip()] + [a.strip() for a in str(entry["also_known_as"] or "").split(",")]
    return [n for n in dict.fromkeys(out) if len(n) >= 3]


def mentions(entries, sessions):
    """{canonical name: [(session title, times said)]} in session order; sessions: [(title, segments)]."""
    wanted = [e for e in entries if (e["category"] or "") in CATEGORIES and _names(e)]
    if not wanted:
        return {}
    owner = {}
    for e in wanted:
        for n in _names(e):
            owner.setdefault(n.casefold(), e["canonical_name"])
    rx = re.compile(r"(?<![\w'])(" + "|".join(re.escape(n) for n in sorted(owner, key=len, reverse=True)) + r")(?![\w])", re.I)   # "Zorbo's" counts
    out = {}
    for title, segments in sessions:
        counts = {}
        for s in segments or ():
            for m in rx.finditer(str(s.get("text") or "")):
                name = owner[m.group(1).casefold()]
                counts[name] = counts.get(name, 0) + 1
        for name, n in counts.items():
            out.setdefault(name, []).append((title, n))
    return out


def points_by_name(entries, sessions, most=12):
    """v2.83: {canonical name: [(session title, time, words)]} of the kept points that name each person or place; the last
    `most` of each. sessions: [(title, points)] in session order."""
    from .session_points import name_table
    out = {}
    for rx, name, _cat in name_table([{k: e[k] for k in ("canonical_name", "category", "also_known_as")} for e in entries]):
        for title, points in sessions:
            for p in sorted((p for p in points or () if p["state"] == "kept"), key=lambda p: p["start"]):
                if rx.search(p["text"]) or rx.search(p.get("who") or ""):
                    out.setdefault(name, []).append((title, p["start"], p["text"]))
    return {name: rows[-most:] for name, rows in out.items()}


def names_markdown(entries, found, link, told=None):
    """The generated part: a heading per kind, a line per name. link(title) -> the session note's link. told: points_by_name()."""
    from .points_text import clock
    told, parts = told or {}, []
    for cat in CATEGORIES:
        rows = [e for e in entries if (e["category"] or "") == cat]
        if not rows:
            continue
        parts.append(f"### {cat}")
        for e in sorted(rows, key=lambda e: str(e["canonical_name"]).casefold()):
            also = [n for n in _names(e)[1:]]
            where = found.get(e["canonical_name"]) or []
            said = ", ".join(f"{link(t)} ({n})" for t, n in where) if where else "not said in any session"
            parts.append(f"- **{e['canonical_name']}**" + (f" (also {', '.join(also)})" if also else "") + f": {said}")
            parts += [f"    - {link(t)} {clock(start)}: {text}" for t, start, text in told.get(e["canonical_name"]) or []]   # v2.83
        parts.append("")
    body = "\n".join(parts).strip() or "_No people or places in Campaign names yet._"
    return body + "\n\n_Sessions where each name (or its other names) is said in the transcript, with how often. Updated by every export._"


def write_marked_note(path, heading, key, body):
    """v2.83: a note with one generated part between its markers -> 'created', 'updated', 'unchanged', or 'kept' when you
    removed the markers (the note is then yours and left alone)."""
    path, block = Path(path), f"%% sk:begin {key} %%\n{body}\n%% sk:end {key} %%"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{heading}\n\n{block}\n\n## My notes\n\n", encoding="utf-8")
        return "created"
    text = path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(rf"%% sk:begin {key} %%\n.*?\n?%% sk:end {key} %%", re.S)
    if not pattern.search(text):
        return "kept"
    new = pattern.sub(lambda _m: block, text, count=1)
    if new == text:
        return "unchanged"
    write_whole(path, new)
    return "updated"


def write_names_note(path, campaign_name, body):
    """-> 'created', 'updated', or 'kept' when you removed the markers (the note is then yours and left alone)."""
    path = Path(path)
    if not path.exists():
        path.write_text(f"# People and places: {campaign_name}\n\n{_BLOCK.format(body=body)}\n\n## My notes\n\n", encoding="utf-8")
        return "created"
    text = path.read_text(encoding="utf-8", errors="replace")
    if not _PATTERN.search(text):
        return "kept"
    write_whole(path, _PATTERN.sub(lambda _m: _BLOCK.format(body=body), text, count=1))
    return "updated"
