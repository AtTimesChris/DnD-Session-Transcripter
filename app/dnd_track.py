"""v2.80: D&D things said at the table, found from the words (Qt-free; it only reads, nothing in the transcript
changes): inspiration given and spent, experience and levelling up, and time passing in the game world
(rests, "three days later", dawn). For the Obsidian session note and the Session summary."""
import re

from .roll_finder import _NUM, number

_INSP_GIVEN = re.compile(r"\b(?:(?:take|have|get|gets|got|give you|giving you|earn(?:ed|s)?|award(?:ed|ing)?)\s+(?:an?\s+|some\s+)?"
                         r"inspiration|inspiration\s+(?:for|to)\s+(?:you|that))\b", re.I)
_INSP_USED = re.compile(r"\b(?:use|using|spend|spending|burn|burning|cash(?:ing)? in)\s+(?:my\s+|the\s+|an?\s+)?inspiration\b", re.I)
_BARDIC = re.compile(r"\bbardic\b", re.I)
_XP = re.compile(rf"\b(?P<n>\d{{2,6}}|{_NUM}(?:\s+hundred)?)\s+(?:experience|xp|exp)\b(?:\s+points?)?", re.I)
_LEVEL = re.compile(r"\b(?:(?:you|we)\s+(?:all\s+|guys\s+|both\s+)?(?:can\s+|get\s+to\s+)?(?:level(?:led|ed)?\s+up|have\s+level(?:led|ed)\s+up)|you'?ve\s+(?:all\s+)?level(?:led|ed)\s+up|(?:you'?re|you\s+are|you'?re\s+all|you\s+are\s+all)\s+(?:now\s+)?level\s+(?P<n>\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)|reach(?:ed)?\s+level\s+(?P<m>\d{1,2}))\b", re.I)
_NOT_NOW = re.compile(r"\b(?:when|will|would|never|probably|if|once|until|before|after|might|could|should)\b[^.?!]{0,20}level", re.I)
_REST = re.compile(r"\b(?P<k>long|short)\s+rest\b", re.I)
_LATER = re.compile(rf"\b(?P<n>{_NUM}|a|an|a few|several|a couple of)\s+(?P<u>hours?|days?|weeks?|months?|years?)\s+"
                    r"(?:later|pass(?:es)?|go(?:es)? by|of travel(?:ling)?)\b", re.I)
_DAYPART = re.compile(r"\b(?:the next (?P<a>morning|day|evening|night)|(?:at|by) (?P<b>dawn|dusk|nightfall|sunrise|sunset|midnight|noon))\b", re.I)
_TALK_ABOUT = re.compile(r"\b(?:should|could|can|do|does|did|would|if|when|whether)\s+(?:we|I|you)\b[^.?!]{0,25}\?", re.I)


def _n(text):
    t = str(text or "").strip().lower()
    mult = 1
    if t.endswith(" hundred"):
        t, mult = t[:-8].strip(), 100
    v = int(t) if t.isdigit() else number(t)
    return v * mult if isinstance(v, int) else None


def inspiration(segments, who, dm=()):
    """[(start, character, 'given' | 'used', text)]. 'given': the DM gives it, to whoever answers next or is named
    in `who_named`; 'used': a player spending theirs (said by them). Bardic Inspiration is a class feature: left out."""
    dm = set(dm or ())
    segs = sorted(segments or (), key=lambda s: float(s.get("start") or 0))
    out = []
    for i, s in enumerate(segs):
        text = str(s.get("text") or "")
        if "inspiration" not in text.lower() or _BARDIC.search(text) or _TALK_ABOUT.search(text):
            continue
        sid = s.get("speaker_id") or ""
        if sid in dm and _INSP_GIVEN.search(text):
            nxt = next((x for x in segs[i + 1:i + 5] if float(x.get("start") or 0) - float(s["start"]) <= 15
                        and (x.get("speaker_id") or "") not in dm and who(x.get("speaker_id") or "")), None)
            out.append((float(s["start"]), who(nxt.get("speaker_id")) if nxt else "", "given", text.strip()))
        elif sid not in dm and _INSP_USED.search(text) and who(sid):
            out.append((float(s["start"]), who(sid), "used", text.strip()))
    return out


def experience(segments, dm=()):
    """[(start, 'xp' | 'level', amount or level or None, text)] from the DM's lines."""
    dm = set(dm or ())
    out = []
    for s in sorted(segments or (), key=lambda s: float(s.get("start") or 0)):
        if dm and (s.get("speaker_id") or "") not in dm:
            continue
        text = str(s.get("text") or "")
        if _TALK_ABOUT.search(text):
            continue
        m = _XP.search(text)
        if m and _n(m.group("n")):
            out.append((float(s["start"]), "xp", _n(m.group("n")), text.strip()))
        m = _LEVEL.search(text)
        if m and not _NOT_NOW.search(text):
            lv = m.group("n") or m.group("m")
            out.append((float(s["start"]), "level", _n(lv) if lv else None, text.strip()))
    return out


def level_ups(segments, dm=()):
    """v2.80: [(start, level or None, text)] the DM saying the party levels up (milestone). Repeats within 10 minutes
    count once. Used for the session note and the roll finder's "sheet may be from before" note."""
    out = []
    for t, k, v, x in experience(segments, dm):
        if k != "level":
            continue
        if out and t - out[-1][0] <= 600:
            if v and not out[-1][1]:
                out[-1] = (out[-1][0], v, out[-1][2])
            continue
        out.append((t, v, x))
    return out


def game_time(segments, dm=()):
    """[(start, what, text)] time passing in the game world: rests (anyone), "three days later" and dawn / the next
    morning (the DM). what: 'long rest', 'short rest', '3 days later', 'the next morning', 'dawn'…"""
    dm = set(dm or ())
    out = []
    for s in sorted(segments or (), key=lambda s: float(s.get("start") or 0)):
        text = str(s.get("text") or "")
        if _TALK_ABOUT.search(text):
            continue
        is_dm = not dm or (s.get("speaker_id") or "") in dm
        m = _REST.search(text)
        if m and (is_dm or re.search(r"\b(?:we|let'?s)\s+(?:take|have|do)\b", text, re.I)):
            what = f"{m.group('k').lower()} rest"
            if not out or out[-1][1] != what or float(s["start"]) - out[-1][0] > 900:
                out.append((float(s["start"]), what, text.strip()))
            continue
        if not is_dm:
            continue
        m = _LATER.search(text)
        if m:
            n = m.group("n").lower()
            n = {"a": "1", "an": "1"}.get(n, str(_n(n)) if _n(n) else n)
            out.append((float(s["start"]), f"{n} {m.group('u').lower()} later", text.strip()))
            continue
        m = _DAYPART.search(text)
        if m:
            out.append((float(s["start"]), f"the next {m.group('a').lower()}" if m.group("a") else m.group("b").lower(), text.strip()))
    return out


def tracking_lines(segments, who, dm, clock):
    """Markdown lines for the session note: inspiration, experience / levels, time in the game. [] when none."""
    lines = []
    insp = inspiration(segments, who, dm)
    if insp:
        lines += ["", "Inspiration:"] + [f"- {clock(t)} {'given to' if k == 'given' else 'used by'} "
                                         f"{c or '(who not clear)'}" for t, c, k, _x in insp]
    ups = level_ups(segments, dm)   # v2.80: milestone levelling; XP said aloud is left out (mostly jokes at this table)
    if ups:
        lines += ["", "Levelling up (refresh the D&D Beyond sheets after this):"]
        lines += [f"- {clock(t)} " + (f"level {v}" if v else "the party levels up") for t, v, _x in ups]
    gt = game_time(segments, dm)
    if gt:
        lines += ["", "Time in the game:"] + [f"- {clock(t)} {w}" for t, w, _x in gt]
    return lines


def chance(dc, bonus, adv=""):
    """v2.80: the chance (0-1) that d20 + bonus meets dc, with 'adv' / 'dis'. A natural 20 / 1 is not an
    automatic pass / fail for checks and saves (5e rules), so it is plain arithmetic."""
    try:
        need = int(dc) - int(bonus)
    except (TypeError, ValueError):
        return None
    p = min(1.0, max(0.0, (21 - need) / 20.0))
    if adv == "adv":
        return 1 - (1 - p) ** 2
    if adv == "dis":
        return p * p
    return p


__all__ = ["inspiration", "experience", "level_ups", "game_time", "tracking_lines", "chance"]
