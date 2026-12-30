"""v2.148: what is taken along so the phone can do without the PC what it does with it: facts the program's own rules found (which line says a damage, who is
meant by {S}, what a book says of a creature), for the small copies of those rules on the phone (phone_same). Qt-free but for the windows it is handed."""
import re


def clues(d):
    """{line id: letters}: what each line is to the roll finder, for guessing the lines of a roll as _guess_lines does."""
    from . import initiative
    from .context_clues import _HIT, _KILL, _MISS
    from .manual_roll import damage_said
    from .roll_finder import _FAIL, _INTENT, _PASS, matching_dice, read_results
    out = {}
    for s in d.segments:
        text = str(s.get("text") or ""); t = text.strip()
        marks = "".join(c for c, yes in (
            ("a", re.search(r"\b(?:roll|make|give) (?:me |us )?(?:an? |your |for )", text, re.I)), ("d", re.search(r"\bdamage\b", text, re.I) and damage_said(text) is not None),
            ("n", read_results(text)), ("k", _KILL.search(t)), ("m", _MISS.search(t)), ("h", _HIT.search(t)), ("f", _FAIL.search(t)), ("p", _PASS.search(t)), ("i", _INTENT.search(text)),
            ("g", matching_dice(text)), ("c", initiative.is_call(text)), ("w", len(re.findall(r"[a-z']+", text, re.I)) >= 2)) if yes)
        if marks and marks != "w":
            out[s["_edit_id"]] = marks
        elif not marks:
            out[s["_edit_id"]] = "-"   # not even two words; a line that is not in the list is plain talk
    return out


def names(d, ed):
    """Who is meant by a name or an initial in {…}, and whose rolls a speaker's are."""
    from .markup_split import initials_lookup
    codes = {}
    for code, fits in initials_lookup(ed._speaker_people()).items():
        sids = set(fits.values()); codes[code] = next(iter(sids)) if len(sids) == 1 else ""   # "": more than one person
    out = {"said_as": ed._speaker_lookup(), "codes": codes}
    if d is not None:
        out.update(dm=sorted(d._dm_sids()), chars={sid: str((d.ctx.lookup(sid) or ("",))[0] or "") for sid, _l in d.ctx.speakers()})
    return out


def leaping(d):
    """What sets off another attack by matching dice: the spells, and who has which."""
    from .follow_on import known
    return {"names": {k: r["name"] for k, r in known(d.spells).items() if r["by"] == "dice"}, "by": {w: True for w in d.ctx.people() if any(r["by"] == "dice" for r in d.follow_rules("", w))}}


def creatures(d, targets):
    """{name: what the books say it takes less or more of}, only those they say something of."""
    out = {}
    for n in targets:
        c = d._creature(n)
        if c and any(c.get(k) for k in ("resists", "vulnerable", "immune")):
            out[n.casefold()] = {k: c[k] for k in ("resists", "vulnerable", "immune", "book")}
    return out


def numbers(d):
    """Every number somebody may have said as an initiative: [[line, number, natural]]."""
    from . import initiative
    return [[s["_edit_id"], n, nat] for s, n, nat in initiative.heard(d.segments, -1.0, 1e9)]


def of_line(d, rolls, by):
    """{row: the line its number is said on}, where setting Who may offer that line's speaker too (_offer_line_speaker)."""
    out = {}
    for r in rolls:
        x = by[r["key"]]; said = x.get("result") or {}
        if x["type"] == "roll" and not said.get("said_by") and not said.get("dm_answer"):
            out[r["key"]] = said.get("edit_id") or x.get("edit_id")
    return out


LOG = ("key", "start", "kind", "check", "check_kind", "role", "character", "player", "target", "vs", "outcome", "outcome_source", "nat", "nat_dice", "total", "die", "damage", "amount", "adv", "effect",
       "checked", "twice", "no_one", "contest", "estimated", "reason")


def log(d):
    """The roll log the table and the stats are made from. base: what a row is when it counts."""
    kind = {x["key"]: ("dm_attack" if x["kind"] == "roll" else "dm_damage") if x.get("dm_attack") else x.get("kind") for x in d.all_rows if x["type"] == "roll"}
    why = {x["key"]: x.get("reason") for x in d.all_rows if x.get("reason")}
    return [dict({k: r[k] for k in LOG if r.get(k) not in (None, "", False)}, reason=why.get(r["key"]) or r.get("reason") or "", text=str(r.get("text") or "")[:200], base=kind.get(r["key"], r["kind"])) for r in d.log_rows()]
