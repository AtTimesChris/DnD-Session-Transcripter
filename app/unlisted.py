"""v2.134 (Qt-free): what sounds like a roll and is in no list. The finder takes numbers it can tie to an ask or an attack, Possible rolls those
near one; the rest was shown nowhere, so nobody could know it was missed ("Next hit's a 20.", "Four and a six."). Here the other way round: every
line with a number, a die or an outcome is kept unless something says it is no roll (feet, levels, counting squares, an echo of a listed roll).

unlisted(segments, covered, rows, dismissed) -> candidates as Possible rolls has them, in time order, with "unlisted": True. Nothing is left out
without a trace: a line with a number that is taken as no roll is there too, with "other": why ("feet, levels, time…", "said just before")."""
import re

from .roll_finder import number, read_results

_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*|\d+")
_NOT_NUMBERS = {"a", "an", "one", "to", "too", "for", "won", "ate"}
_MEASURE = re.compile(r"\b(?:feet|foot|ft|movement|squares?|miles?|inch(?:es)?|levels?|hours?|minutes?|seconds?|days?|weeks?|months?|years?|gallons?|pounds?|per ?cent|quid|gold|silver|copper|gp|sp|hp|hit points|spell slots?|"
                      r"passive|strength modifier|ac|armou?r class|turns?|rounds?|o'?clock|times|people|guys|of us|of you|of them)\b|%|\b\d+ ?ft\b|£", re.I)
_ROLL = re.compile(r"\b(?:hits?|miss(?:es|ed)?|beats?|nat(?:ural)?|crit(?:s|ical)?|d ?(?:4|6|8|10|12|20|100)|rolls?|rolled|re-?roll|sav(?:e|es|ing)|dc|check|damage|magic number|"
                   r"acrobatics|athletics|perception|stealth|insight|persuasion|deception|intimidation|investigation|arcana|history|nature|religion|medicine|survival|performance|sleight of hand|animal handling|initiative)\b", re.I)
_DICE = re.compile(r"\b(?:roll|rolls|need|give|do|make|get|grab|to)\b[^.?!]{0,24}?\b(?:\d+ ?|a |an )?d ?(?:4|6|8|10|12|20|100)\b|\bd ?(?:4|6|8|10|12|20) twice\b", re.I)
_CAME = re.compile(r"\b(?:that|it|this|he|she|they)(?:'ll| will|'s going to)? (?:just |definitely |also )?(?:hits?|miss(?:es)?)\b|\b(?:that|it)(?:'s| is) a (?:hit|miss|crit|pass|fail)\b|\b(?:doesn't|does not|don't) hit\b|\bdescribe how\b"
                   r"|\b(?:he|she|it|that one)(?:'s| is) (?:dead|down)\b|\bsaves? (?:passed|failed)\b", re.I)
_FILLER = {"and", "plus", "so", "ok", "okay", "yeah", "yes", "uh", "um", "erm", "eh", "oh", "like", "right", "it's", "its", "is", "that's", "a", "an", "the", "i", "got", "get", "no", "nope", "well", "just", "then", "sorry", "what", "was", "with", "minus", "total", "of", "my", "not", "s"}
_NEXT = re.compile(r"\b(?:next|another|second|other|again|not|nope|doesn't|and then)\b|,.*,", re.I)   # another roll with the same number
_ECHO, _NEAR, _TOGETHER = 20.0, 20.0, 5.0


def _numbers(text):
    return [n for n in (number(w) for w in _WORD.findall(text) if w.casefold() not in _NOT_NUMBERS) if n is not None and n <= 100]


def why(text):
    """(why it may be a roll, its number or None), or ("", None)."""
    text = str(text or "").replace("\u2019", "'").strip()
    nums = _numbers(text)
    if len(nums) >= 3 and all(n % 5 == 0 for n in nums):
        return "", None   # "5, 10, 15, 20": counting squares
    if re.fullmatch(r"\W*(?:it'?s |my \w+ is |and |so,? |with |oh,? )*plus \w+\W*", text, re.I):
        return "", None   # only a bonus
    if re.search(r"\bwhat would\b|\bcould (?:just )?\w+\b|\bif (?:you|he|she|they|i)\b|\bsee if\b", text, re.I) and not nums:
        return "", None   # only talked about
    dice = _DICE.search(text)
    if nums and not _MEASURE.search(re.sub(r"\bd ?\d+\b", "", text)):
        rest = [w for w in _WORD.findall(text) if number(w) is None and w.casefold() not in _FILLER]
        said = [r.get("total") if r.get("total") is not None else r.get("nat") for r in read_results(text)]
        n = next((v for v in reversed(said) if v is not None), None)
        plain = [v for v in _numbers(re.sub(r"\b\d* ?d ?\d+\b", "", text, flags=re.I))]
        if not rest and plain:
            return "a number said alone", n if n is not None else plain[-1]
        if _ROLL.search(text) and plain:
            return "a number with words of a roll", n if n is not None else plain[-1]
    if dice:
        return "dice asked for", None
    if _CAME.search(text) and "?" not in text:
        return "what came of a roll", None
    return "", None


def unlisted(segments, covered, rows=(), dismissed=()):
    """covered: ids of lines in a list already. rows: [(time, number or None)] of what is listed."""
    from .possible_rolls import key_of
    rows = sorted(((float(t), n) for t, n in rows), key=lambda r: r[0]); times = [t for t, _n in rows]
    out, aside = [], []
    for s in sorted(segments, key=lambda s: float(s["start"])):
        t = float(s["start"])
        if s.get("_edit_id") in covered:
            continue
        what, n = why(s.get("text"))
        base = {"start": t, "end": float(s.get("end") or t), "edit_id": s.get("_edit_id"), "speaker_id": s.get("speaker_id") or "", "text": str(s.get("text") or "").strip(), "score": 1.0,
                "key": "unlisted|" + key_of(s).split("|", 1)[1], "reviewed": bool(s.get("speaker_confirmed")), "probably": "", "trigger_text": "", "trigger_start": max(0.0, t - 12.0),
                "told": False, "back": False, "asked_back": False, "unlisted": True}
        if not what:
            nums = _numbers(base["text"])
            if nums:
                aside.append(dict(base, number=nums[-1], what="", other="feet, levels, time or a count"))
            continue
        again = next((r for r, v in rows if n is not None and v == n and -8.0 <= t - r <= _ECHO), None)
        if again is not None and not _NEXT.search(base["text"]):
            aside.append(dict(base, number=n, what=what, other=f"{n} is in the list already, {abs(t - again):.0f} s away"))
            continue
        if what == "what came of a roll" and any(-8.0 <= t - r <= _NEAR for r in times):
            continue   # of the roll beside it
        if what == "dice asked for" and any(-3.0 <= r - t <= 12.0 for r in times):
            continue   # answered
        prev = out[-1] if out else None
        if prev is not None and t - prev["end"] <= _TOGETHER:   # "Four and a six." "Plus three.": one question
            prev["text"] += " / " + str(s.get("text") or "").strip(); prev["end"] = float(s.get("end") or t)
            if n is not None:
                prev["number"] = n
                if prev["what"] == "dice asked for":
                    prev.update(speaker_id=s.get("speaker_id") or "", edit_id=s.get("_edit_id"), start=t)
            continue
        out.append(dict(base, number=n, what=what))
    for c in out:
        c["why"] = f"in no list yet: {c['what']}"
    for c in aside:
        c["why"] = "taken as no roll: " + c["other"]
    return [c for c in out + aside if c["key"] not in dismissed]
