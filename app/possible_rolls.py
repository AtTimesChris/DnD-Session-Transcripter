"""v2.67: "Possible rolls": numbers the roll finder did not take as a roll, said soon after an ask for a roll, a declared
attack or a turn hand-off, ranked by how much they look like a roll. Qt-free; tested in tests/test_v267_possible_rolls.py.

Nothing is added by itself: the roll finder lists them (greyed) for you to accept into Add roll or dismiss."""
import re
from bisect import bisect_left
from collections import defaultdict

from .roll_finder import _ANY_NUMBER, _DECLARE, _MEASURE, _NUM, check_label, detect_check, number

_HANDOFF = re.compile(r"\b(?:your turn|you'?re up|what do you (?:do|want to do)|what are you doing|over to you|"
                      r"(?:it'?s|that'?s) (?:you|your go)|you'?re next|next up)\b", re.I)
_NUMBER_WORD = re.compile(rf"(?<![\w.])(?P<n>\d{{1,2}}|{_NUM})(?!\w|\.\d)", re.I)
_NOT_A_ROLL = re.compile(r"\b(?:feet|foot|ft|gold|gp|silver|copper|hours?|minutes?|seconds?|days?|weeks?|years?|miles?|"
                         r"o'?clock|percent|people|times|pounds?|quid|dollars?|session|episode|level)\b", re.I)
WINDOW = 30.0     # seconds after the trigger
# v2.91: a short line that is nothing but a number, the way a roll is said ("That's a ten.", "That one is a... 15.", "Takes me to 25.",
# "I did 9."), with talk of rolls around it. A number alone ("Four.") is not enough: 6 of 7 of those were no rolls. Also the DM's own, which no ask comes before.
_SAID_AS_A_ROLL = re.compile(rf"""^\W*(?:(?:so|oh|and|yeah|yep|yes|okay|ok|well|um|uh|er|now|then|for|plus|with|just|only|actually|no)\b[\s,.…-]*)*
    (?:(?:that(?:'?s|\ is|\ was|\ one\ is|\ one'?s|\ one\ was|\ will\ be|'?ll\ be)|it'?s|it\ is|this\ is|this\ one\ is|i\ (?:did|do|got|get|rolled|have|make|made)(?:\ (?:that|it))?|
       (?:that\ )?(?:takes?|brings?|puts?)\ (?:me|us|it|him|her|that)\ (?:up\ )?to|(?:my|the|your|his|her)\ rol[le]\ is|(?:you|he|she|they)\ (?:get|gets|got|rolled|did|do|does|takes?))\s*
       (?:an?|only|just)?[\s.…,-]*)
    (?:natural\ |nat\ )?(?P<n>\d{{1,2}}|{_NUM})(?:\s+(?:to\ hit|damage|points?(?:\ of\ damage)?|total|in\ total|hp))?[\s.!?…]*$""", re.I | re.X)
_ROLL_TALK = re.compile(r"\b(?:roll(?:s|ed|ing)?|(?:dis)?advantage|to hit|hits?|miss(?:es|ed)?|damage|attack(?:s|ing)?|initiative|saves?|saving|check|swings?|d ?(?:4|6|8|10|12|20|100)|"
                        r"\d ?d ?\d+|nat(?:ural)?|plus (?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)|modifier|crit|dice|die)\b", re.I)
TALK_BEFORE, TALK_AFTER = 60.0, 15.0
# v2.103: a line that is only a number of 11 to 30 ("22."), at most ALONE_AFTER seconds after talk of rolls, anybody's. Smaller ones are mostly counting. Tried on
# Whisper's own text of the sessions with known rolls: about 5 more rows a session, some 3 in 4 of them rolls by the talk around them, and one known roll more.
_ALONE = re.compile(rf"^\W*(?:(?:so|oh|yeah|okay|ok|um|uh)\b\W*)?(?P<n>\d{{1,2}}|{_NUM})\W*$", re.I)
ALONE_AFTER, ALONE_FROM, ALONE_TO = 30.0, 11, 30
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
    said = [n for n in (number(m.group("n")) for m in _NUMBER_WORD.finditer(text)) if n is not None and 1 <= n <= 45]
    if said and said[-1] <= 4 and max(said) >= 5:   # v2.108: "That is 7 for the first one.": 7, not 1
        return [n for n in said if n >= 5][-1]
    return said[-1] if said else None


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
    ti, listed = 0, []
    talk = [float(s.get("start") or 0) for s in segs if _ROLL_TALK.search(str(s.get("text") or ""))]
    for i, s in enumerate(segs):
        t = float(s.get("start") or 0)
        if round(t, 1) in taken:
            continue
        text = str(s.get("text") or "")
        if not _ANY_NUMBER.search(text):
            continue
        asked = asked_back(text)
        plain = _SAID_AS_A_ROLL.match(text) if asked is None and not _NOT_A_ROLL.search(text) else None   # v2.91
        plain = number(plain.group("n")) if plain else None
        if plain is not None and not (3 <= plain <= 45 and any(abs(x - t) > 0.05 and -TALK_AFTER <= t - x <= TALK_BEFORE for x in talk[max(0, bisect_left(talk, t - TALK_BEFORE)):])
                                      and not any(abs(a - t) <= 10 for a in taken_near[plain])):
            plain = None
        alone = _ALONE.match(text) if asked is None and plain is None else None   # v2.103
        alone = number(alone.group("n")) if alone else None
        if alone is not None:
            at = bisect_left(talk, t + 0.01) - 1   # the last talk of rolls before it
            if not (ALONE_FROM <= alone <= ALONE_TO and at >= 0 and t - talk[at] <= ALONE_AFTER and not any(abs(a - t) <= 10 for a in taken_near[alone])):
                alone = None
        if s.get("speaker_id") in dm and asked is None and plain is None and alone is None:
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
        back = not (alone is not None and s.get("speaker_id") in dm) and n >= 5 and len(text.split()) <= 6 and said_back(segs, i, n, dm)
        if s.get("speaker_id") in dm and (plain is not None or alone is not None):
            near = []   # the DM's own number: what a player asked or declared before it does not say what it is
        if not near and not told and not back and asked is None and plain is None and alone is None:
            continue
        only_alone = alone is not None and not near and not told and not back
        if only_alone and any(n == b and t - a <= 5 for a, b in listed):
            continue   # "Fourteen." "Fourteen.": the first one is listed
        gap, why, said = min(near) if near else (window, "", "")
        key = key_of(s)
        if key in gone or key in seen:
            listed.append((t, n))   # v2.103.1: its repeat does not take its place
            continue
        seen.add(key)
        words = len(text.split())
        if words > TOO_LONG:
            continue
        listed.append((t, n))
        score = 3.0 - gap / window
        score -= 2.0 if asked is not None else 0.0   # v2.84: below a number the roller said
        said_so = plain is not None and not near and not told and not back
        score += 2.0 if plain is not None else 0.0   # v2.91: 3 of 3 of these were rolls where every roll is known, against 16 of 75 of the others
        score += {"ask": 1.5, "attack": 1.0, "turn": 0.5, "": 0.0}[why]
        score += (3.0 if told else 0.0) + (2.0 if back else 0.0)   # v2.83
        score += 1.0 if words <= 4 else (0.5 if words <= 8 else 0.0)
        score += 0.5 if s.get("speaker_confirmed") else 0.0
        score += 0.5 if n >= 5 else 0.0      # 1-4 are often "one of them", "two goblins"
        out.append({"key": key, "start": t, "end": float(s.get("end") or t), "edit_id": s.get("_edit_id"),
                    "speaker_id": s.get("speaker_id") or "", "text": text, "number": n, "score": round(score, 2),
                    "why": "; ".join(x for x in ("What happened: " + told if told else "", "the DM says it back" if back else "",
                                                 "asked back by someone else: set Who" if asked is not None else "",
                                                 "said the way a roll is said, with talk of rolls around it" if said_so else "",
                                                 "a number alone, soon after talk of rolls" if only_alone else "",
                                                 {"ask": "after an ask for a roll", "attack": "after a declared attack",
                                                  "turn": "after a turn hand-off"}[why] + f" ({gap:.0f} s before)" if why else "") if x),
                    "reviewed": bool(s.get("speaker_confirmed")), "probably": (told_kind(told, n) if told else "") or probably(why, said, text),
                    "trigger_text": said, "trigger_start": t - gap, "told": bool(told), "back": back, "asked_back": asked is not None})
    # as the score only, a told one could come later; v2.108: then the lines that are the number and little else
    out.sort(key=lambda c: (not c["told"], not c["back"], not said_plainly(c["text"]), -c["score"], c["start"]))
    return out


# v2.108: what makes a row unlikely: the number counts things ("one of them", "two scimitars", "5, 10, 15, 20"), is a modifier ("plus five"), or the
# same roll is in the list already. Every row of ten sessions was read: 498 rows with 149 real rolls; without these 269, with the same 149.
_LITTLE_ELSE = re.compile(rf"\W*(?:(?:so|oh|and|yeah|yep|yes|okay|ok|well|um|uh|er|now|then|no|sorry|not|net|nat|natural|another|an?|like)\b\W*)*(?:\d{{1,2}}|{_NUM})\W*"
                          r"(?:again|sorry|flat|straight)?\W*", re.I)
_THING_AFTER = re.compile(r"\s+(?!(?:to|on|damage|points?|plus|minus|total|flat|again|and|or|hit|in|for|with|then|is|was|as|that|so|if|but|because|wisdom|dexterity|strength|"
                          r"charisma|intelligence|constitution|initiative|stealth|perception|insight|wasn't|isn't|look|sorry|straight|there|here|now|though|anyway|yeah|okay)\b)[a-z]{2,}", re.I)
_MODIFIER = re.compile(r"(?:\b(?:plus|minus|negative)|[+-])\s*(?:an?\s+)?$", re.I)
_SMALL_BUT_ROLLED = re.compile(r"\b(?:is it|nat(?:ural)?|rolled|got) (?:an? )?$", re.I)
SAME_NUMBER = 12.0   # seconds


def said_plainly(text):
    """The line is the number and little else ("Fifteen.", "Not 20.", "It's a six", "I got 12")."""
    return bool(_LITTLE_ELSE.fullmatch(text) or _SAID_AS_A_ROLL.match(text))


def less_likely(c, rolls=()):
    """v2.108: why a row of possible_rolls is probably no roll of its own, or "". rolls: [(start, number, speaker id)] of the rolls in the list,
    their totals and their dice. A row is never dismissed for it: Possible rolls only shows it on request."""
    text, n = c["text"], c["number"]
    if not (c.get("told") or c.get("back") or said_plainly(text)):
        found = [m for m in _NUMBER_WORD.finditer(text) if number(m.group("n")) == n]
        if found:
            before, after = text[:found[-1].start()], text[found[-1].end():]
            said = [number(m.group("n")) for m in _NUMBER_WORD.finditer(text)]
            if n <= 4 and not _SMALL_BUT_ROLLED.search(before):
                return "a small number in a sentence"
            if _MODIFIER.search(before):
                return "a modifier"
            if _THING_AFTER.match(after) and not re.search(r"\bdamage\b", after, re.I):
                return "a number of something"
            if len(said) >= 3 and all(b - a == 5 for a, b in zip(said, said[1:])):
                return "counting feet"
    # two players can roll the same number: only one said before this line, or by the same person
    if any(n == x and abs(t - c["start"]) <= SAME_NUMBER and (t <= c["start"] or who == c["speaker_id"]) for t, x, who in rolls):
        return "that number is in the list already"
    return ""


def key_of(seg):
    """The key a dismissal is remembered under: the line's start time (to 0.1 s)."""
    return f"possible|{float(seg.get('start') or 0):.1f}"
