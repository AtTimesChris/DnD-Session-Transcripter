"""v2.83: the session as plain text for an AI to read, and the points it writes read back (Qt-free).

One format is used by every route (a local model, an AI of your choice through a file, or points typed by hand):

    1:03:05 | Did | Brom | Brom crosses the walkways and stabs the captain.

Nothing read back is trusted: a time outside the session, an unknown kind or a person who is not in the session is put
right or marked, and every point arrives as a suggestion to keep, change or dismiss (session_points)."""
import re

KINDS = (("Fight", "⚔"), ("Down", "☠"), ("Did", "✋"), ("Said", "💬"), ("Roll", "🎲"), ("Place", "🧭"), ("Met", "👤"), ("Learned", "💡"),
         ("Plan", "📌"), ("Item", "🎒"), ("Magic", "✨"), ("Rest", "🌙"), ("Other", "•"))
ICON = dict(KINDS)
KIND_NAMES = tuple(k for k, _i in KINDS)
# words an AI may use for a kind instead of ours
_ALIAS = {"combat": "Fight", "battle": "Fight", "kill": "Down", "killed": "Down", "death": "Down", "died": "Down", "action": "Did", "event": "Other",
          "travel": "Place", "location": "Place", "arrived": "Place", "npc": "Met", "character": "Met", "info": "Learned", "lore": "Learned",
          "information": "Learned", "reveal": "Learned", "decision": "Plan", "quest": "Plan", "goal": "Plan", "loot": "Item", "spell": "Magic",
          "check": "Roll", "time": "Rest", "dialogue": "Said", "talk": "Said", "quote": "Said", "promise": "Said", "threat": "Said", "lie": "Said", "game": "Did"}
_TIME = r"(\d{1,2}:\d{2}:\d{2}|\d{1,3}:\d{2})"
_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)])?\s*\[?" + _TIME + r"\]?(?:\s*[-–]\s*\[?" + _TIME + r"\]?)?\s*\|\s*(.+)$")


def clock(seconds):
    s = int(float(seconds or 0))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def seconds_of(text):
    """'1:03:05' or '63:05' -> seconds."""
    parts = [int(p) for p in str(text).split(":")]
    return float(parts[0] * 3600 + parts[1] * 60 + parts[2]) if len(parts) == 3 else float(parts[0] * 60 + parts[1])


def packed(segments, name_of, gap=12.0, longest=420):
    """[(start, name, text)]: lines of one speaker after each other joined, so the text is short to read."""
    out = []
    for s in sorted(segments or (), key=lambda s: float(s.get("start") or 0)):
        text = " ".join(str(s.get("text") or "").split())
        if not text:
            continue
        who, start = name_of(s.get("speaker_id") or "") or "?", float(s.get("start") or 0)
        if out and out[-1][1] == who and start - out[-1][3] <= gap and len(out[-1][2]) + len(text) < longest:
            out[-1][2] += " " + text
            out[-1][3] = float(s.get("end") or start)
        else:
            out.append([start, who, text, float(s.get("end") or start)])
    return [(a, w, t) for a, w, t, _e in out]


def transcript_text(rows):
    return "\n".join(f"[{clock(start)}] {who}: {text}" for start, who, text in rows)


def chunks(rows, characters=9000, overlap=4):
    """The rows in pieces of about `characters` letters for a small model, each starting a few rows back."""
    out, piece, size = [], [], 0
    for r in rows:
        n = len(r[1]) + len(r[2]) + 14
        if piece and size + n > characters:
            out.append(piece)
            piece = piece[-overlap:] if overlap else []
            size = sum(len(x[1]) + len(x[2]) + 14 for x in piece)
        piece.append(r); size += n
    if piece:
        out.append(piece)
    return out


def instructions(people=(), names=(), per_hour=20, knowledge=""):
    """What to ask for. people: ["Brom (player Sam)"]; names: campaign names to spell right."""
    parts = [
        "You write the list of what happened in a Dungeons & Dragons session, from its transcript.",
        "The transcript was made by a speech recogniser: words can be wrong, a line can have the wrong speaker, and the players "
        "joke and talk about rules a lot. Leave jokes, rules talk and chat out.",
        "",
        "Write one line per point, in the order things happened, exactly in this form (four parts with | between them):",
        "H:MM:SS | KIND | WHO | TEXT",
        "- H:MM:SS: the time in the transcript where it happens.",
        "- KIND: one of " + ", ".join(KIND_NAMES) + ". Said is for words that matter in themselves (a promise, a threat, a lie, a line to remember); "
        "a fact the party finds out is Learned, also when somebody tells it.",
        "- WHO: the character who did it (an NPC may be named; the DM speaks for every NPC and creature). "
        "Use Party when all of them did it together.",
        "- TEXT: one plain sentence in the present tense, at most 25 words, that starts with who did it and says the result.",
        "Only write what the transcript says. When you are not sure who did something, write ? as WHO. Do not write anything "
        f"before or after the list. About {per_hour} points for each hour; big moments first when you must choose.",
    ]
    if people:
        parts += ["", "The people at the table: " + "; ".join(people) + "."]
    if names:
        parts += ["", "Names in this campaign (spell them like this): " + ", ".join(names) + "."]
    if knowledge:
        parts += ["", "From the rule books, only to understand the words (never write it as something that happened):", knowledge]
    return "\n".join(parts)


def request_text(rows, **kw):
    return instructions(**kw) + "\n\nTRANSCRIPT\n" + transcript_text(rows)


def parse_points(text, length=0.0, people=()):
    """The points in an answer: ([{start, kind, who, text}], [lines that could not be read]). Times outside the session
    are refused; a person is matched to the session's names without regard to capitals."""
    known = {p.casefold(): p for p in people}
    points, bad = [], []
    for raw in str(text or "").splitlines():
        line = raw.strip().strip("`")
        if not line or "|" not in line:
            continue
        m = _LINE.match(line)
        cells = [c.strip(" *_") for c in m.group(3).split("|")] if m else []
        if not m or len(cells) < 3:
            if re.search(r"\d:\d\d", line):
                bad.append(raw.strip())
            continue
        start = seconds_of(m.group(1))
        if length and start > length + 5:
            bad.append(raw.strip()); continue
        kind = next((k for k in KIND_NAMES if k.casefold() == cells[0].casefold()), None) or _ALIAS.get(cells[0].casefold(), "Other")
        who = "" if cells[1] in ("?", "-", "") else known.get(cells[1].casefold(), cells[1])
        body = " ".join(" | ".join(cells[2:]).split()).strip("| ")
        if body:
            points.append({"start": start, "end": seconds_of(m.group(2)) if m.group(2) else start, "kind": kind, "who": who, "text": body})
    points.sort(key=lambda p: p["start"])
    return points, bad


def file_for_session(names, files):
    """Which points file belongs to a session: the one with its title or recording name, else the only one whose name is in
    it as whole words ("Night 05" for "DnD Night 05 Full", not for "Night 05.5"). files: file names without ".txt"."""
    names = [" ".join(str(n or "").split()).casefold() for n in names if str(n or "").strip()]
    for f in files:
        if f.casefold().strip() in names:
            return f
    inside = [f for f in files if f.strip() and any(re.search(r"(?<![\w.])" + re.escape(f.casefold().strip()) + r"(?![\w]|\.\d)", n) for n in names)]
    return inside[0] if len(inside) == 1 else None


def points_text(points):
    return "\n".join(f"{clock(p['start'])} | {p['kind']} | {p['who'] or '?'} | {p['text']}" for p in points)


_WORD_NUMBERS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
                                            "eighteen nineteen twenty".split())}


# an AI writes the game's own words in full where the table said "dex" or the transcript has "slight of hand"
_GAME_WORDS = set("""strength dexterity constitution intelligence wisdom charisma acrobatics animal handling arcana athletics deception history insight
intimidation investigation medicine nature perception performance persuasion religion sleight hand stealth survival initiative advantage disadvantage armour armor
class dungeon master wild magic arcane recovery bardic inspiration sneak attack divine smite hands""".split())


def _numbers(text):
    t = str(text or "").casefold()
    return {int(n) for n in re.findall(r"\d+", t)} | {v for w, v in _WORD_NUMBERS.items() if re.search(rf"\b{w}\b", t)}


def words_said(rows, names=()):
    """Every word of the session and of its names, for doubts(): made once for all points."""
    return {w for _s, who, t in rows for w in re.findall(r"[a-z']+", (who + " " + t).casefold())} \
        | {w.casefold().strip("'") for n in names for w in n.split()} | {"party"} | _GAME_WORDS


def doubts(point, rows, names=(), around=150.0, words=None):
    """What in an AI's point was not said near its time: "14, Gary not heard", or "". The sum of two numbers that were
    said counts as said. rows: packed(); names: campaign names and characters (an AI spells them right where the transcript
    has them wrong, so a known name is never doubted). A name said anywhere in the session counts."""
    near = " ".join(w + " " + t for s, w, t in rows if abs(s - float(point["start"])) <= around)
    said, text = _numbers(near), str(point.get("text") or "")
    missing = [str(n) for n in sorted(_numbers(re.sub(r"\bone\b", "", text, flags=re.I))) if n > 1 and n not in said and not any(n - a in said for a in said)]
    words = words_said(rows, names) if words is None else words
    for m in re.finditer(r"(?<=[a-z,;] )[A-Z][a-z]{3,}", text):
        w = m.group(0).casefold()
        if w not in words and w.rstrip("s") not in words and m.group(0) not in missing:
            missing.append(m.group(0))
    return ", ".join(missing[:3]) + " not heard" if missing else ""
