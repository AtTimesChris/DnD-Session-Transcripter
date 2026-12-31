"""v2.77: events (a stretch of a session with a title you give it) and quests (per campaign). Qt-free.

Events: marked from the editor's selected lines, or made from a fight the roll log found ("Fights to name"). In the
session note each event is a heading with the quotes and rolls that fall inside it.
Quests: a list per campaign (name, giver, Open / Done / Dropped, the sessions it started and finished in). Lines
where the DM asks the party for something and names a Campaign name are offered as quests to add; nothing is
added by itself."""
import re

from .stats_more import fights
from .clock import clock

STATUSES = ("Open", "Done", "Dropped")


def overlaps(a0, a1, b0, b1):
    return float(a0) < float(b1) and float(b0) < float(a1)


def fights_to_name(roll_rows, events):
    """Fights found in the roll log that no event covers yet: [{start, end, title}] (title is a suggestion)."""
    out = []
    for f in fights(roll_rows):
        if any(overlaps(f["start"], f["end"], e["start"], e["end"]) for e in events or ()):
            continue
        out.append({"start": f["start"], "end": f["end"],
                    "title": f"Fight at {clock(f['start'])} ({f['minutes']:g} min, {f['attacks']} player attack(s))"})
    return out


def inside(items, event, key="start"):
    return [x for x in items or () if float(event["start"]) <= float(x.get(key) or 0) <= float(event["end"])]


def events_markdown(events, quotes=(), roll_rows=()):
    """The Events part of the session note: one '### Title (from–to)' per event with what happened inside it."""
    if not events:
        return ""
    from .stats_more import happened
    counted, struck = [r for r in roll_rows or () if r.get("kind") in ("roll", "damage", "dm_attack", "taken")], [r for r in happened(roll_rows or ()) if not r.get("contest")]
    out = []
    for e in sorted(events, key=lambda e: float(e["start"])):
        out.append(f"### {e['title']} ({clock(e['start'])}–{clock(e['end'])})")
        if e.get("note"):
            out.append(e["note"])
        rolls = inside(counted, e)
        if rolls:
            nat20 = sum(1 for r in rolls if r.get("nat") == 20)
            nat1 = sum(1 for r in rolls if r.get("nat") == 1)
            downs = sum(1 for r in inside(struck, e) if r.get("effect") in ("down", "died"))   # v2.150: also on the DM's damage and on a number said again
            kills = sum(1 for r in inside(struck, e) if r.get("effect") == "killed")
            bits = [f"{len(rolls)} roll(s)"] + [t for t, n in ((f"{nat20} natural 20", nat20), (f"{nat1} natural 1", nat1),
                                                               (f"{kills} kill(s)", kills), (f"{downs} down", downs)) if n]
            out.append("- " + " · ".join(bits))
        for q in inside(quotes, e):
            out.append(f"- > {' '.join(str(q.get('text') or '').split())} — {q.get('speaker_name') or 'Unknown'}")
        out.append("")
    return "\n".join(out).strip()


_ASK = re.compile(r"\b(?:can you|could you|will you|would you|i need you to|i want you to|we need you to|find (?:me|the|my|our)|"
                  r"bring (?:me|back|us)|deliver|rescue|retrieve|recover|track down|get rid of|kill the|clear out|in return)\b", re.I)


def quest_hints(segments, dm_ids, names, taken=()):
    """DM lines that ask the party for something and name a Campaign name: [{start, text, name}], in time order.
    taken: quest names already in the list (their lines are not offered again)."""
    usable = sorted({str(n).strip() for n in names or () if len(str(n).strip()) >= 4}, key=len, reverse=True)
    if not usable:
        return []
    named = re.compile(r"(?<!\w)(" + "|".join(re.escape(n) for n in usable[:1500]) + r")(?!\w)", re.I)
    have = {str(t).casefold() for t in taken or ()}
    out = []
    for s in sorted(segments, key=lambda s: float(s.get("start") or 0)):
        if (s.get("speaker_id") or "") not in set(dm_ids or ()):
            continue
        text = " ".join(str(s.get("text") or "").split())
        m = named.search(text)
        if m and _ASK.search(text) and not any(h in text.casefold() for h in have):
            out.append({"start": float(s.get("start") or 0), "text": text, "name": m.group(1)})
    return out


def quest_points(points, taken=()):
    """v2.83: the points of What happened that can be a quest: somebody (not the party) asks, or wants something done, or a
    plan is made (asked for first, the ones you kept before the others). [{start, text, name, point: True}] as quest_hints; left out:
    dismissed ones and ones already in a quest's notes."""
    from .quest_news import in_notes
    have = " ".join(str(t or "") for t in taken)
    return [{"start": p["start"], "text": p["text"], "name": p["who"] or "?", "point": True}
            for p in sorted(points or (), key=lambda p: (not _WANTED.search(p["text"]), p["state"] != "kept", p["start"]))
            if p["state"] != "dismissed" and not in_notes(p["text"], have)
            and (_WANTED.search(p["text"]) or (p["kind"] == "Plan" and p["source"] != "transcript"))]


_WANTED = re.compile(r"\b(?:asks? (?:the party|them|\w+) to|wants? (?:the party|them) to|promises? to|agrees? to (?:find|bring|help|return|free|kill|save)|"
                     r"offers? .{0,40} (?:for|if)|in (?:return|exchange) for|must (?:find|bring|return|free))\b", re.I)


def quests_markdown(quests, recording_id, titles=None):
    """The Quests part of a session note: quests started or finished in this session, and the ones still open.
    A quest started and finished in this session is shown only here. titles: {recording id: session title}."""
    titles = titles or {}
    ended = lambda q: q.get("finished_recording") if q.get("status") != "Open" else ""   # v2.157: opened again: not finished anywhere
    mine = [q for q in quests or () if recording_id in (q.get("started_recording"), ended(q))]
    still = [q for q in quests or () if q.get("status") == "Open" and q not in mine]
    if not mine and not still:
        return ""
    line = lambda q: (f"- **{q['name']}**" + (f" (from {q['giver']})" if q.get("giver") else "") + f" · {q.get('status') or 'Open'}"
                      + (f" · started {titles.get(q['started_recording'], 'here' if q['started_recording'] == recording_id else 'earlier')}"
                         if q.get("started_recording") else "") + (f" — {q['notes']}" if q.get("notes") else ""))
    out = [line(q) for q in mine]
    if still:
        out += ["", "Still open:"] + [line(q) for q in still]
    return "\n".join(out).strip()
