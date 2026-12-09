"""v2.73: healing whose amount is never said aloud: someone eats or drinks a healing item and the die is rolled
silently ("I've got to eat one of my pasties. Is this the d6?"). The roll finder needs a number, so these were not
found at all. Here they are found as *possible* rolls with an estimate: the die's average, never more than the hit
points said to be missing nearby ("I am still down about five hit points"). Qt-free; tested in tests/test_v273_fixes.py.

Nothing is added by itself: Possible rolls lists them (greyed, "≈ 4"); accepting one opens Add roll with Healing,
the estimate, and "Estimated" ticked, so the summary keeps it apart from healing that was said."""
import re

from .roll_finder import _NUM, number

# an item is explained as healing: "This is a potion of healing that perishes within a day."
_IS_HEALING = re.compile(r"\bpotions? of healing\b|\b(?:heals?|restores?|regain(?:s)?)\s+(?:you\s+)?(?:for\s+)?(?:a |one |\d*\s*)d\s?\d", re.I)
_ITEM = re.compile(r"\b(?:has|have|gets?|got|buys?|bought|finds?|found|these|those|some|your|the|of)\s+"
                   r"(?P<item>(?:[a-z']+\s+)?[a-z]{3,}s)\b", re.I)
_NOT_ITEMS = {"potions", "points", "things", "guys", "hours", "days", "minutes", "seconds", "times", "others", "players",
              "dice", "rolls", "hits", "spells", "slots", "turns", "rounds", "years", "weeks", "lads", "this", "is",
              "perishes", "heals", "gives", "has", "was", "does", "goes", "its", "yes", "less", "unless"}
_BASE = {"potion": (2, 4, 2), "goodberr": (0, 1, 1)}   # stem: (dice, sides, bonus); a goodberry heals 1
_CONSUME = r"(?:eat|eats|eating|ate|drink|drinks|drinking|drank|chug|chugs|quaff|quaffs|neck|necks|scoff|scoffs)"
_TAKE_POTION = re.compile(r"\b(?:use|uses|using|used|take|takes|took|have|pop|pops)\s+(?:a|an|one|my|the|that|another)\s+"
                          r"(?:[a-z]+\s+){0,2}potion", re.I)
_MAYBE = re.compile(r"\b(?:if|should|could|would|might|maybe|can i|can you|do you|did you|want to|need|won'?t|don'?t|didn'?t|"
                    r"not going to|never|going to have to)\b", re.I)
_DIE = re.compile(r"(?<![a-z])(?P<c>\d{1,2})?\s*d\s?(?P<s>4|6|8|10|12|20)\b(?:\s*(?:\+|plus)\s*(?P<b>\d{1,2}))?", re.I)
_MISSING = re.compile(rf"\b(?:missing|down|lost|short)\s+(?:like\s+|about\s+|only\s+|maybe\s+)?(?P<n>\d{{1,3}}|{_NUM})\s*"
                      r"(?P<hp>hp|hit points?|health)?", re.I)


def learned_items(segments, dm=()):
    """Item names the DM explained as healing, as stems ("pasty pasties" -> "pastie"): {stem: line start}."""
    dm = set(dm or ())
    segs = [s for s in segments if str(s.get("text") or "").strip()]
    out = {}
    for i, s in enumerate(segs):
        if dm and s.get("speaker_id") not in dm:
            continue
        if not _IS_HEALING.search(str(s.get("text") or "")):
            continue
        t = float(s.get("start") or 0)
        near = [x for x in segs[max(0, i - 10):i + 1] if t - float(x.get("start") or 0) <= 20.0]
        for x in reversed(near):
            found = [m.group("item") for m in _ITEM.finditer(str(x.get("text") or ""))
                     if m.group("item").split()[-1].lower() not in _NOT_ITEMS]
            if found:
                stem = found[-1].split()[-1].lower()[:-1]
                out.setdefault(stem, t)
                break
    return out


def _sentences(text):
    return [p.strip() for p in re.split(r"(?<=[.?!])\s+", str(text or "")) if p.strip()]


def _die_near(segs, i, t, default):
    """The die named in the line or within 12 s of it: (count, sides, bonus)."""
    for x in [segs[i]] + [y for y in segs[max(0, i - 4):i + 6] if y is not segs[i] and abs(float(y.get("start") or 0) - t) <= 12.0]:
        m = _DIE.search(str(x.get("text") or ""))
        if m:
            return int(m.group("c") or 1), int(m.group("s")), int(m.group("b") or 0)
    return default


def _missing_near(segs, i, t, speaker):
    """Hit points the same person says they are missing, from 30 s before to 40 s after: (n, line start, text) or None."""
    for x in segs[max(0, i - 12):i + 16]:
        dt = float(x.get("start") or 0) - t
        if not -30.0 <= dt <= 40.0 or (speaker and x.get("speaker_id") != speaker):
            continue
        m = _MISSING.search(str(x.get("text") or ""))
        if m and (m.group("hp") or m.group(0).lower().startswith("missing")):
            n = number(m.group("n"))
            if n is not None and 1 <= n <= 300:
                return n, float(x.get("start") or 0), str(x.get("text") or "")
    return None


def estimate(count, sides, bonus=0, missing=None):
    """-> (estimate, low, high): the dice's average rounded half up, capped by the hit points said to be missing."""
    low, high = count + bonus, count * sides + bonus
    avg = count * (sides + 1) / 2.0 + bonus
    if missing is not None:
        high = min(high, int(missing)); low = min(low, high); avg = min(avg, float(missing))
    return int(avg + 0.5), low, high


def unsaid_healing(segments, dm=(), said_times=(), window=25.0):
    """segments: transcript lines. dm: the DM's speaker ids (their lines are not uses). said_times: start times of
    healing rows the roll finder already has (a use within `window` seconds of one is skipped: its amount was said).
    -> [{start, end, edit_id, speaker_id, text, item, dice, estimate, low, high, missing, missing_at, why}], in time order."""
    dm = set(dm or ())
    segs = sorted((s for s in segments if str(s.get("text") or "").strip()), key=lambda s: float(s.get("start") or 0))
    stems = dict.fromkeys(learned_items(segs, dm), None)
    stems.update({k: v for k, v in _BASE.items()})
    if not stems:
        return []
    names = "|".join(sorted((re.escape(k) for k in stems), key=len, reverse=True))
    use = re.compile(rf"\b{_CONSUME}\b[^.?!]*?\b(?P<item>{names})\w*", re.I)
    out, last = [], -1e9
    for i, s in enumerate(segs):
        if s.get("speaker_id") in dm:
            continue
        t = float(s.get("start") or 0)
        hit = None
        for part in _sentences(s.get("text")):
            m = use.search(part)
            if m is None and _TAKE_POTION.search(part):
                m = re.search(r"(?P<item>potion)", part, re.I)
            if m and not _MAYBE.search(part) and not part.endswith("?"):
                hit = m.group("item").lower()
                break
        if not hit or t - last < window or any(abs(t - float(x)) <= window for x in said_times):
            continue
        stem = next(k for k in sorted(stems, key=len, reverse=True) if hit.startswith(k))
        base = stems[stem]
        die = _die_near(segs, i, t, base)
        if die is None:
            continue   # nothing says what it heals
        count, sides, bonus = die
        miss = _missing_near(segs, i, t, s.get("speaker_id"))
        est, low, high = estimate(count, sides, bonus, miss[0] if miss else None)
        dice = ("1" if sides == 1 else f"{count}d{sides}") + (f" + {bonus}" if bonus and sides != 1 else "")
        why = f"{stem} used, {dice}, amount not said"
        if miss:
            why += f"; {miss[0]} HP said to be missing"
        out.append({"start": t, "end": float(s.get("end") or t), "edit_id": s.get("_edit_id"),
                    "speaker_id": s.get("speaker_id") or "", "text": str(s.get("text") or ""), "item": stem, "dice": dice,
                    "estimate": est, "low": low, "high": high, "die_low": count + bonus, "die_high": count * sides + bonus,
                    "missing": miss[0] if miss else None,
                    "missing_at": miss[1] if miss else None, "why": why, "reviewed": bool(s.get("speaker_confirmed"))})
        last = t
    return out


def note_for(c, clock=None):
    """The note Add roll opens with for an accepted estimate."""
    text = f"Estimated: the {c['item']}'s {c['dice']} was not said aloud ({c['low']} to {c['high']})"
    if c.get("missing") is not None:
        at = f" at {clock(c['missing_at'])}" if clock and c.get("missing_at") is not None else ""
        text += f"; {c['missing']} HP said to be missing{at}"
    if c.get("how"):
        text += f"; {c['how']}"
    return text + "."


def tracked_amount(c, rows, who):
    """v2.74: the amount worked out from the session's own numbers instead of the die's average: the damage `who`
    took before this (roll finder rows) minus healing received before it is what was missing before; what they say is
    still missing afterwards is c["missing"]; the difference is what was healed. Used only when it is a number the
    die can give. rows: roll log rows. -> (amount or None, explanation)."""
    if c.get("missing") is None or not who:
        return None, ""
    t = float(c["start"])
    name = str(who).casefold()
    taken = sum(int(r.get("amount") or 0) for r in rows
                if r.get("kind") == "taken" and str(r.get("target") or "").casefold() == name and float(r.get("start") or 0) < t)
    healed = sum(int(r.get("total") or 0) for r in rows
                 if r.get("kind") == "healing" and str(r.get("vs") or "").casefold() == name and float(r.get("start") or 0) < t)
    if taken <= 0:
        return None, "no damage to them is recorded before this, so the die's average is used"
    before = taken - healed
    amount = before - int(c["missing"])
    low, high = c.get("die_low", c["low"]), c.get("die_high", c["high"])
    said = f"{taken} damage taken before this" + (f", {healed} healed" if healed else "") + f", {c['missing']} still missing after"
    if low <= amount <= high:
        return amount, f"worked out: {said}"
    return None, f"{said} would make it {amount}, which the die cannot give, so the die's average is used (damage rows may be missing)"
