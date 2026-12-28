"""v2.121: a second reading of a session: a list of its rolls made from the words alone, kept on this PC (data/roll_answers/second_reading/<version>.json).
Only its rolls that no row stands for are offered, in Possible rolls; nothing of it is counted or ticked by itself. Qt-free.

The file: {"run", "made_by", "rolls": [{"t", "edit_id", "who", "kind", "skill", "total", "nat", "adv", "outcome", "sure", "why"}]}."""
from .roll_eval import answer_family, row_family, row_total

FOLDER = "second_reading"
SAME_NUMBER = 20.0   # seconds: the same number of the same family
NEAR = 6.0           # ... or any number of the same family
LEFT_OUT = ("npc", "other")   # no figure uses them
KINDS = {"attack": "Attack roll", "spell_attack": "Spell attack", "damage": "Damage", "dm_attack": "DM attack", "dm_damage": "DM attack",
         "initiative": "Initiative", "death": "Death save", "healing": "Healing"}


def label(roll):
    """The kind in the words of the Add roll window."""
    kind, what = roll.get("kind"), str(roll.get("skill") or "").strip()
    short = {"strength": "STR", "dexterity": "DEX", "constitution": "CON", "intelligence": "INT", "wisdom": "WIS", "charisma": "CHA"}.get(what.casefold(), what)
    if kind == "save":
        return f"{short} save" if len(short) == 3 else "Saving throw"
    if kind == "check":
        return f"{short} check" if short else ""
    if kind == "skill":
        return f"{what} check" if what else ""
    return KINDS.get(kind, "")


def _family(row):
    if row.get("type") == "taken":
        return "damage"
    return row_family(row)


def _number(row):
    if row.get("type") == "taken":
        return (row.get("taken") or {}).get("amount")
    return row_total(row)


def without_a_row(rolls, rows):
    """The rolls no row stands for. Each row stands for one roll (best pairs first), so two rolls beside one row leave one over. A row stands for a roll of
    another family only with the same number on (nearly) the same line: the number was found, and is read as something else."""
    rows = [x for x in rows if x.get("type") in ("roll", "taken")]
    rolls = [r for r in rolls if r.get("kind") not in LEFT_OUT]
    pairs = []
    for i, r in enumerate(rolls):
        for j, x in enumerate(rows):
            apart, n = abs(float(x["start"]) - float(r["t"])), _number(x)
            nat = (x.get("result") or {}).get("nat")
            same = r.get("total") is not None and n == r["total"] or bool(r.get("nat")) and nat == r["nat"]
            family = answer_family(r["kind"]) == _family(x)
            empty = n is None and not nat and (r.get("total") is not None or bool(r.get("nat")))   # an ask whose number was not found: the roll is still missing
            if empty:
                continue
            if same and apart <= (SAME_NUMBER if family else 3.0) or family and apart <= NEAR:
                pairs.append((not same, not family, apart, i, j))
    done, used = set(), set()
    for _s, _f, _apart, i, j in sorted(pairs):
        if i not in done and j not in used:
            done.add(i); used.add(j)
    return [r for i, r in enumerate(rolls) if i not in done]


def candidates(reading, rows, segments, dismissed=(), used_lines=()):
    """The rows for Possible rolls, in time order. used_lines: lines a roll you added is on."""
    from .possible_rolls import key_of
    by_id, out = {s.get("_edit_id"): s for s in segments}, []
    for r in without_a_row((reading or {}).get("rolls") or [], rows):
        s = by_id.get(r.get("edit_id")) or min((s for s in segments if abs(float(s["start"]) - float(r["t"])) < 1.0),
                                               key=lambda s: abs(float(s["start"]) - float(r["t"])), default=None)
        if s is None or s.get("_edit_id") in used_lines:
            continue
        key = "second|" + key_of(s).split("|", 1)[1] + f"|{r['kind']}"
        if key in dismissed:
            continue
        t = float(s["start"])
        out.append({"key": key, "start": t, "end": float(s.get("end") or t), "edit_id": s.get("_edit_id"), "speaker_id": s.get("speaker_id") or "",
                    "text": str(s.get("text") or ""), "number": r.get("total") if r.get("total") is not None else r.get("nat"), "score": 8.0 if r.get("sure") else 4.0,
                    "why": "second reading" + ("" if r.get("sure") else ", not sure") + (f": {r['why']}" if r.get("why") else ""), "reviewed": bool(s.get("speaker_confirmed")),
                    "probably": label(r), "trigger_text": "", "trigger_start": max(0.0, t - 12.0), "told": False, "back": False, "asked_back": False, "second": True,
                    "who": "" if r.get("who") in (None, "?") else r["who"], "total": r.get("total"), "nat": r.get("nat"), "adv": r.get("adv") or "",
                    "outcome": r.get("outcome") or "", "hurt": r["kind"] == "dm_damage"})
    return sorted(out, key=lambda c: c["start"])
