"""v2.67: "Possible rolls": numbers the roll finder did not take as a roll, said soon after an ask for a roll, a declared
attack or a turn hand-off, ranked by how much they look like a roll. Qt-free; tested in tests/test_v267_possible_rolls.py.

Nothing is added by itself: the roll finder lists them (greyed) for you to accept into Add roll or dismiss."""
import re
from collections import defaultdict

from .roll_finder import _ANY_NUMBER, _DECLARE, _MEASURE, _NUM, check_label, detect_check, number

_HANDOFF = re.compile(r"\b(?:your turn|you'?re up|what do you (?:do|want to do)|what are you doing|over to you|"
                      r"(?:it'?s|that'?s) (?:you|your go)|you'?re next|next up)\b", re.I)
_NUMBER_WORD = re.compile(rf"(?<![\w.])(?P<n>\d{{1,2}}|{_NUM})(?!\w|\.\d)", re.I)
_NOT_A_ROLL = re.compile(r"\b(?:feet|foot|ft|gold|gp|silver|copper|hours?|minutes?|seconds?|days?|weeks?|years?|miles?|"
                         r"o'?clock|percent|people|times|pounds?|quid|dollars?|session|episode|level)\b", re.I)
WINDOW = 30.0     # seconds after the trigger
TOO_LONG = 14     # words: a long line with a number in it is usually talk


def _trigger(seg, dm):
    """Why this line can start a roll ('ask', 'attack', 'turn'), or None."""
    text = str(seg.get("text") or "")
    if not text.strip():
        return None
    if detect_check(text):
        return "ask"
    if _HANDOFF.search(text) and (not dm or seg.get("speaker_id") in dm):
        return "turn"
    if _DECLARE.search(text) and seg.get("speaker_id") not in dm:
        return "attack"
    return None


_ADV = re.compile(r"\b(?:dis)?advantage\b", re.I)
_DAMAGE_SAID = re.compile(r"\bdamage\b|\bpoints? on\b", re.I)
_HEAL_SAID = re.compile(r"\bheal|\bhit points?\b|\bhp\b", re.I)


def probably(why, trigger_text, text):
    """v2.73: the roll a possible roll is believed to be, as an Add roll type name ("Stealth check", "Attack roll",
    "Damage", "Healing", "Initiative"...), or "" when nothing says. why: 'ask' / 'attack' / 'turn'; trigger_text: the
    line that set it off; text: the line with the number."""
    d20 = bool(_ADV.search(text or ""))   # v2.74: "six with advantage" is a d20 roll, never damage or healing
    if _HEAL_SAID.search(text or "") and not d20:
        return "Healing"
    if _DAMAGE_SAID.search(text or "") and not d20:
        return "Damage"
    if why == "ask":
        check = None
        for part in reversed(re.split(r"(?<=[.?!,;])\s+", str(trigger_text or ""))):   # the last thing asked for in the line
            check = detect_check(part)
            if check and check[0] != "dc" and not (d20 and check[0] in ("damage", "healing")):
                break
            check = None
        if check is None:
            check = detect_check(trigger_text or "")
            if check and (check[0] == "dc" or (d20 and check[0] in ("damage", "healing"))):
                check = None
        return check_label(check) if check else ""
    if why == "attack":
        return "Attack roll"
    return ""


def _number_in(text):
    """The roll-like number said in a line (1-45), or None."""
    if _NOT_A_ROLL.search(text) or _MEASURE.search(text):
        return None
    best = None
    for m in _NUMBER_WORD.finditer(text):
        n = number(m.group("n"))
        if n is not None and 1 <= n <= 45:
            best = n
    return best


def said_back(segs, i, n, dm, within=6.0):
    """v2.83: the DM says a player's number back in the next few seconds ("21." ... "Okay, 21. Okay.")."""
    t = float(segs[i].get("end") or segs[i].get("start") or 0)
    for s in segs[i + 1:i + 6]:
        if float(s.get("start") or 0) - t > within:
            return False
        text = str(s.get("text") or "")
        if s.get("speaker_id") in dm and len(text.split()) <= 8 and _number_in(text) == n:
            return True
    return False


def in_points(points, t, n, near=75.0):
    """v2.83: the point of What happened (one you did not dismiss) that tells of this number as a roll near this time."""
    for p in points or ():
        text = str(p.get("text") or "")
        if p.get("state") != "dismissed" and p.get("source") != "transcript" and abs(float(p["start"]) - t) <= near and _ROLL_TOLD.search(text) \
                and n in {int(x) for x in re.findall(r"(?<!plus )(?<!\+)\b\d{1,2}\b", text)}:
            return text
    return ""


def who_in_points(points, t, numbers, me, party, near=75.0):
    """v2.83: (character, the point's words) when the points of What happened give a roll with one of these numbers near this
    time to someone of the party other than `me`; ("", "") when they agree, disagree among themselves, or also name `me`
    (a point can hold two people's rolls). numbers of 4 and up: smaller ones are said too often."""
    first = lambda name: str(name or "").casefold().split(" ")[0]
    names, numbers = {first(c): c for c in party if c}, {n for n in numbers if n and n >= 4}
    told = {}
    for p in points or ():
        text, who = str(p.get("text") or ""), first(p.get("who"))
        if p.get("state") == "dismissed" or p.get("source") == "transcript" or who not in names or abs(float(p["start"]) - t) > near:
            continue
        if _ROLL_TOLD.search(text) and numbers & {int(x) for x in re.findall(r"(?<!plus )(?<!\+)\b\d{1,2}\b", text)}:
            told[who] = text
            if first(me) and re.search(rf"\b{re.escape(first(me))}\b", text, re.I):
                return "", ""
    return (names[next(iter(told))], next(iter(told.values()))) if len(told) == 1 and first(me) not in told else ("", "")


def told_kind(told, n):
    """What roll a point tells of, as an Add roll type name: "14 damage" -> Damage, "18 on Persuasion" -> Persuasion check."""
    if re.search(rf"\b{n}\b(?:\s+(?:points? of\s+)?\w+)?\s+damage\b|\bdamage(?:\s+(?:of|is|was|for|totals?))*\s*:?\s*{n}\b", told, re.I):
        return "Damage"
    if re.search(rf"\bheal\w*\b.{{0,40}}\b{n}\b", told, re.I):
        return "Healing"
    if re.search(r"\binitiative\b", told, re.I):
        return "Initiative"
    at = re.search(rf"\b{n}\b", told)
    m = min(_SKILL.finditer(told), key=lambda x: abs(x.start() - (at.start() if at else 0)), default=None)   # the one beside the number
    if m:
        return f"{m.group(1)[:1].upper()}{m.group(1)[1:]} {'save' if re.search(r'saves?', told, re.I) and m.group(1).casefold() in _ABILITIES else 'check'}".replace("Sleight Of", "Sleight of")
    return "Attack roll" if re.search(r"\b(?:hit|hits|hitting|miss(?:es)?)\b", told, re.I) else ""


_ABILITIES = ("strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma")
_SKILL = re.compile(r"\b(acrobatics|animal handling|arcana|athletics|deception|history|insight|intimidation|investigation|medicine|nature|perception|performance|"
                    r"persuasion|religion|sleight of hand|stealth|survival|" + "|".join(_ABILITIES) + r")\b", re.I)


_ROLL_TOLD = re.compile(r"\b(?:rolls?|rolled|hits?|damage|saves?|checks?|miss(?:es)?|crit\w*|natural|heals?|gets)\b", re.I)


# v2.84 (N33): a number someone else asks back ("is it a 13?", "did you get a 20?", "you got 16?")
_ASKED_BACK = re.compile(rf"\b(?:(?:is|was) (?:it|that) (?:a |an )?|(?:did|do|didn'?t) you (?:\w+ )?(?:get|roll|have) (?:a |an )?|"
                         rf"(?:you|he|she|they) (?:got|rolled|get) (?:a |an )?|what,? (?:a |an )?)(?P<n>{_NUM})\b(?!\s*(?:d\s?\d|plus|or\b|of\b|to\b|more|left|damage))[^.!?]{{0,20}}\?", re.I)


def asked_back(text):
    """The number (5-30) of a question that asks a roller for their number, or None. Smaller ones are "did you get two?"."""
    m = _ASKED_BACK.search(text or "")
    n = number(m.group("n")) if m and not _NOT_A_ROLL.search(text) and not _MEASURE.search(text) else None
    return n if n and 5 <= n <= 30 else None


def possible_rolls(segments, taken_starts=(), dm=(), dismissed=(), window=WINDOW, points=()):
    """segments: the transcript lines (dicts with start, end, speaker_id, text, _edit_id, speaker_confirmed).
    taken_starts: start times of lines the roll finder already uses (rounded to 0.1 s; those are skipped).
    dismissed: keys (see key_of) you dismissed. -> [{key, start, end, edit_id, speaker_id, text, number, why, score,
    reviewed}], best first. points (v2.83): the session's points of What happened; a number they tell of as a roll is listed
    first, then one the DM said back; neither needs an ask before it."""
    dm = set(dm or ())
    taken = {round(float(t), 1) for t in taken_starts}
    gone = set(dismissed or ())
    segs = sorted((s for s in segments if str(s.get("text") or "").strip()), key=lambda s: float(s.get("start") or 0))
    out, seen = [], set()
    taken_near = defaultdict(list)   # v2.84: when each number was said in a line already used
    for s in segs:
        if round(float(s.get("start") or 0), 1) in taken:
            for m in _NUMBER_WORD.finditer(str(s.get("text") or "")):
                taken_near[number(m.group("n"))].append(float(s["start"]))
    triggers = []
    for s in segs:
        why = _trigger(s, dm)
        if why:
            triggers.append((float(s.get("start") or 0), why, str(s.get("text") or "")))
    ti = 0
    for i, s in enumerate(segs):
        t = float(s.get("start") or 0)
        if round(t, 1) in taken:
            continue
        text = str(s.get("text") or "")
        if not _ANY_NUMBER.search(text):
            continue
        asked = asked_back(text)
        if s.get("speaker_id") in dm and asked is None:
            continue
        if asked is not None and any(abs(a - t) <= 15 for a in taken_near[asked]):
            continue   # the number itself is a row already
        n = asked if asked is not None else _number_in(text)
        if n is None:
            continue
        while ti < len(triggers) and triggers[ti][0] < t - window:
            ti += 1
        near = [(t - a, why, said) for a, why, said in triggers[ti:] if 0 <= t - a <= window]
        told = in_points(points, t, n) if n >= 3 else ""
        back = n >= 5 and len(text.split()) <= 6 and said_back(segs, i, n, dm)
        if not near and not told and not back and asked is None:
            continue
        gap, why, said = min(near) if near else (window, "", "")
        key = key_of(s)
        if key in gone or key in seen:
            continue
        seen.add(key)
        words = len(text.split())
        if words > TOO_LONG:
            continue
        score = 3.0 - gap / window
        score -= 2.0 if asked is not None else 0.0   # v2.84: below a number the roller said
        score += {"ask": 1.5, "attack": 1.0, "turn": 0.5, "": 0.0}[why]
        score += (3.0 if told else 0.0) + (2.0 if back else 0.0)   # v2.83
        score += 1.0 if words <= 4 else (0.5 if words <= 8 else 0.0)
        score += 0.5 if s.get("speaker_confirmed") else 0.0
        score += 0.5 if n >= 5 else 0.0      # 1-4 are often "one of them", "two goblins"
        out.append({"key": key, "start": t, "end": float(s.get("end") or t), "edit_id": s.get("_edit_id"),
                    "speaker_id": s.get("speaker_id") or "", "text": text, "number": n, "score": round(score, 2),
                    "why": "; ".join(x for x in ("What happened: " + told if told else "", "the DM says it back" if back else "",
                                                 "asked back by someone else: set Who" if asked is not None else "",
                                                 {"ask": "after an ask for a roll", "attack": "after a declared attack",
                                                  "turn": "after a turn hand-off"}[why] + f" ({gap:.0f} s before)" if why else "") if x),
                    "reviewed": bool(s.get("speaker_confirmed")), "probably": (told_kind(told, n) if told else "") or probably(why, said, text),
                    "trigger_text": said, "trigger_start": t - gap, "told": bool(told), "back": back, "asked_back": asked is not None})
    out.sort(key=lambda c: (not c["told"], not c["back"], -c["score"], c["start"]))   # as the score only, a told one could come later
    return out


def key_of(seg):
    """The key a dismissal is remembered under: the line's start time (to 0.1 s)."""
    return f"possible|{float(seg.get('start') or 0):.1f}"
