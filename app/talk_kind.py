"""v2.77 (N23, N24, N99): what a line is: said in character, an NPC speaking (the DM in a role), or talk about the
game. Qt-free.

A guess from the words, shown in the editor's "Said as" column, that you change with a click. Your choice is kept per
transcript version by the line's start time (app_metadata "talk|<run id>"), so nothing in the transcript changes."""
from .quotes import _ACTION, _AT_YOU, _FILLER, _FIRST, _RULES, _TABLE

KINDS = (("character", "🎭", "In character (a player as their character, talking to an NPC included)"),
         ("npc", "🗨", "The DM speaking as an NPC"),
         ("narration", "📜", "The DM describing: narration, the scene, what you see"),   # v2.80.3
         ("table", "🎲", "About the game (rules, numbers, the evening)"),
         ("chat", "😂", "Joking / off topic (neither in character nor about the game)"))   # v2.79
ICON = {k: i for k, i, _l in KINDS}
LABEL = {k: l for k, _i, l in KINDS}
ORDER = ["", "character", "npc", "narration", "table", "chat"]   # a click moves to the next; "" = back to the guess
NEAR = 0.05


def guess_talk(text, is_dm=False):
    """'character', 'npc', 'table' or '' (too short or plain to say). The DM speaking in the first person is taken
    as an NPC talking; v2.80.3: the DM describing ("you see…", five words or more) is 'narration'."""
    text = " ".join(str(text or "").split())
    if len(text.split()) < 3 or _FILLER.match(text):
        return ""
    if _TABLE.search(text) or _RULES.search(text):
        return "table"
    if is_dm:
        if _FIRST.search(text) and not _AT_YOU.search(text[:12]):
            return "npc"
        return "narration" if len(text.split()) >= 5 else ""   # v2.80.3: the DM describing
    if _ACTION.search(text) or _FIRST.search(text) or _AT_YOU.search(text):
        return "character"
    return ""


def chosen(choices, start):
    """Your choice for the line starting at `start`, or ''. choices: {start text: kind}."""
    for k, v in (choices or {}).items():
        try:
            if abs(float(k) - float(start)) <= NEAR:
                return v
        except (TypeError, ValueError):
            continue
    return ""


def set_choice(choices, start, kind):
    """A new dict with the line's choice set ('' removes it)."""
    out = {k: v for k, v in (choices or {}).items() if not _same(k, start)}
    if kind:
        out[f"{float(start):.2f}"] = kind
    return out


def _same(k, start):
    try:
        return abs(float(k) - float(start)) <= NEAR
    except (TypeError, ValueError):
        return False


def next_kind(current):
    """The kind a click moves to (after the last, back to the guess)."""
    i = ORDER.index(current) if current in ORDER else 0
    return ORDER[(i + 1) % len(ORDER)]


def talk_of(seg, choices, dm_ids=()):
    """(kind, yours): your choice, else the guess."""
    mine = chosen(choices, seg.get("start", 0))
    if mine:
        return mine, True
    return guess_talk(seg.get("text"), (seg.get("speaker_id") or "") in set(dm_ids or ())), False


def minutes_by_kind(segments, choices, dm_ids=()):
    """v2.77 (N99): seconds of speech per kind ('' = not said either way) for the session summary and notes."""
    out = {"character": 0.0, "npc": 0.0, "narration": 0.0, "table": 0.0, "chat": 0.0, "": 0.0}
    for s in segments:
        kind, _y = talk_of(s, choices, dm_ids)
        out[kind] = out.get(kind, 0.0) + max(0.0, float(s.get("end") or 0) - float(s.get("start") or 0))
    return out
