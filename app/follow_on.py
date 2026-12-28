"""v2.126: attacks that set off another attack, from the imported books and the character's sheet. Qt-free.

dice: two or more damage dice show the same number and the spell leaps to another target (Chromatic Orb, 2024), each time with a new attack roll and
new damage. hit: a hit lets you attack a second creature (the Cleave mastery). Nothing else sets one off: Extra Attack, the off-hand attack and each
ray or beam of a spell are attacks of their own."""
import re

_DICE = re.compile(r"same number on (?:two|2) or more of the d\d+s?\b", re.I)
_KNOWN = {"chromatic orb": {"name": "Chromatic Orb", "by": "dice", "dice": (3, 8), "level": 1}}   # only without a book that has the spell
WITHIN = 120.0   # seconds from the line that sets it off to the next attack


def leaps(body):
    """Whether a spell's own text says that matching damage dice make it go on to another target."""
    return bool(_DICE.search(body or "") and re.search(r"\bleaps?\b|\bjumps?\b", body, re.I))


def known(spells):
    """{name casefolded: rule} of the spells that go on by themselves."""
    out = {k: {"name": v["name"], "by": "dice", "dice": v.get("dice"), "level": v.get("level") or 1} for k, v in (spells or {}).items() if v.get("leaps")}
    for k, v in _KNOWN.items():
        if k not in (spells or {}):   # a book that has it and says nothing of leaping (2014) is believed
            out.setdefault(k, dict(v))
    return out


def _cleaving(sheet):
    return [{"name": w["name"], "by": "hit"} for w in (sheet or {}).get("weapons") or [] if "Cleave" in (w.get("properties") or [])]


def rules(used, sheet, spells, said=""):
    """[rule] for one attack: {"name", "by", "sure"}. used: what it was made with, as filled in; said: the words around it. With neither, what is on
    the sheet of whoever attacks (sure False). [] when nothing it can be sets off another."""
    of, low = known(spells), str(used or "").casefold()
    if low:
        return [dict(r, sure=True) for k, r in of.items() if k in low] + [dict(r, sure=True) for r in _cleaving(sheet) if r["name"].casefold() in low]
    said = str(said or "").casefold()
    named = [dict(r, sure=True) for k, r in of.items() if k in said]
    if named:
        return named
    own = {str(s).casefold() for s in (sheet or {}).get("spells") or []}
    return [dict(r, sure=False) for k, r in of.items() if k in own] + [dict(r, sure=False) for r in _cleaving(sheet)]


def slot_level(rule, dice):
    """The slot it was cast with, from the damage dice said ([(4, 8)] of a 3d8 spell is level 2), or None."""
    if not rule.get("dice"):
        return None
    count, sides = rule["dice"]
    more = [c - count for c, s in dice or () if s == sides and c >= count]
    return rule["level"] + more[0] if more else None


def most(rule, dice):
    """How often it can go on in one casting, or None when the slot is not known."""
    return 1 if rule["by"] == "hit" else slot_level(rule, dice)


def why(rule, dice=()):
    """In words, for the row's note."""
    if rule["by"] == "hit":
        return f"{rule['name']}: a hit lets you attack a second creature beside it, once per turn"
    level = slot_level(rule, dice)
    times = "" if level is None else f"; cast at level {level}, so " + ("once" if level == 1 else f"up to {level} times")
    return f"{rule['name']}: matching damage dice, so it goes on to another target with a new attack roll and new damage{times}"
