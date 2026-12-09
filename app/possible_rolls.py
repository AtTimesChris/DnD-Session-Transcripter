"""v2.67: "Possible rolls": numbers the roll finder did not take as a roll, said soon after an ask for a roll, a declared
attack or a turn hand-off, ranked by how much they look like a roll. Qt-free; tested in tests/test_v267_possible_rolls.py.

Nothing is added by itself: the roll finder lists them (greyed) for you to accept into Add roll or dismiss."""
import re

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


def possible_rolls(segments, taken_starts=(), dm=(), dismissed=(), window=WINDOW):
    """segments: the transcript lines (dicts with start, end, speaker_id, text, _edit_id, speaker_confirmed).
    taken_starts: start times of lines the roll finder already uses (rounded to 0.1 s; those are skipped).
    dismissed: keys (see key_of) you dismissed. -> [{key, start, end, edit_id, speaker_id, text, number, why, score,
    reviewed}], best first."""
    dm = set(dm or ())
    taken = {round(float(t), 1) for t in taken_starts}
    gone = set(dismissed or ())
    segs = sorted((s for s in segments if str(s.get("text") or "").strip()), key=lambda s: float(s.get("start") or 0))
    out, seen = [], set()
    triggers = []
    for s in segs:
        why = _trigger(s, dm)
        if why:
            triggers.append((float(s.get("start") or 0), why, str(s.get("text") or "")))
    ti = 0
    for s in segs:
        t = float(s.get("start") or 0)
        if s.get("speaker_id") in dm or round(t, 1) in taken:
            continue
        text = str(s.get("text") or "")
        if not _ANY_NUMBER.search(text):
            continue
        n = _number_in(text)
        if n is None:
            continue
        while ti < len(triggers) and triggers[ti][0] < t - window:
            ti += 1
        near = [(t - a, why, said) for a, why, said in triggers[ti:] if 0 <= t - a <= window]
        if not near:
            continue
        gap, why, said = min(near)
        key = key_of(s)
        if key in gone or key in seen:
            continue
        seen.add(key)
        words = len(text.split())
        if words > TOO_LONG:
            continue
        score = 3.0 - gap / window
        score += {"ask": 1.5, "attack": 1.0, "turn": 0.5}[why]
        score += 1.0 if words <= 4 else (0.5 if words <= 8 else 0.0)
        score += 0.5 if s.get("speaker_confirmed") else 0.0
        score += 0.5 if n >= 5 else 0.0      # 1-4 are often "one of them", "two goblins"
        out.append({"key": key, "start": t, "end": float(s.get("end") or t), "edit_id": s.get("_edit_id"),
                    "speaker_id": s.get("speaker_id") or "", "text": text, "number": n, "score": round(score, 2),
                    "why": {"ask": "after an ask for a roll", "attack": "after a declared attack",
                            "turn": "after a turn hand-off"}[why] + f" ({gap:.0f} s before)",
                    "reviewed": bool(s.get("speaker_confirmed")), "probably": probably(why, said, text),
                    "trigger_text": said, "trigger_start": t - gap})
    out.sort(key=lambda c: (-c["score"], c["start"]))
    return out


def key_of(seg):
    """The key a dismissal is remembered under: the line's start time (to 0.1 s)."""
    return f"possible|{float(seg.get('start') or 0):.1f}"
