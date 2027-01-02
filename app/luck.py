"""v2.70: luck from the d20 faces that were said ("17 plus 5": the 17) or that follow from the sheet. Only rows ticked ✓ Checked count, unless asked.
v2.161: every die a person rolled counts: with advantage or disadvantage too, each against its own average (the die kept of two is not a fair one), the dice
that were re-rolled, and the DM's. An average is per die, so rolling more makes nobody luckier; it only makes what chance gives (two standard errors)
smaller. Qt-free; tested in tests/test_v270_achievements.py and tests/test_v2161_luck.py."""
import math

from .roll_finder import DM_ROW, _roll_heard

MIN_ROLLS = 5                              # fewer than this: shown, but never called lucky or unlucky


def _fair(chances):
    """(average, variance, chance of a 20, chance of a 1) of a die whose faces 1 to 20 have these chances."""
    mean = sum(f * c for f, c in enumerate(chances, 1))
    return mean, sum((f - mean) ** 2 * c for f, c in enumerate(chances, 1)), chances[19], chances[0]


_HIGHER_OF_TWO = [(2 * f - 1) / 400 for f in range(1, 21)]
FAIR = {"": _fair([1 / 20] * 20), "adv": _fair(_HIGHER_OF_TWO), "dis": _fair(_HIGHER_OF_TWO[::-1])}   # averages 10.5, 13.8 and 7.2
MEAN = FAIR[""][0]


def fair(r):
    """What chance gives for this roll; advantage and disadvantage together are a plain roll."""
    return FAIR.get(r.get("adv") or "", FAIR[""])


def roller(r):
    """Who rolled the d20 of this row: a name, "DM", or "" when it is no d20 that somebody rolled. A DM's attack is kept under the character attacked."""
    if r.get("kind") not in ("roll", "reroll", "dm_attack"):
        return ""
    return DM_ROW if r.get("kind") == "dm_attack" or r.get("role") == "DM" else r.get("character") or r.get("player") or ""


def face_of(r, from_sheet=True):
    """The d20 face of a row, or None when it is not known."""
    face = r.get("die")
    if not isinstance(face, int) and from_sheet:
        face = r.get("die_sheet")    # v2.72: the total said minus the one bonus the sheet has for this roll
    return face if isinstance(face, int) and 1 <= face <= 20 else None


def d20_rows(rows, checked_only=True):
    """{who: [row]} in time order: every d20 somebody rolled and that was heard, its face known or not."""
    out, order = {}, {}
    for r in rows:   # v2.84: a campaign's sessions one after the other (their times overlap)
        order.setdefault(str(r.get("session") or ""), len(order))
    for r in sorted(rows, key=lambda r: (order[str(r.get("session") or "")], float(r.get("start") or 0))):
        who = roller(r)
        if who and (r.get("checked") or not checked_only) and (_roll_heard(r) or face_of(r) is not None):
            out.setdefault(who, []).append(r)
    return out


def d20_faces(rows, checked_only=True, from_sheet=True):
    """{who: [(start, face, key)]} in time order: the known d20 faces of each person's own rolls."""
    found = {who: [(float(r.get("start") or 0), face_of(r, from_sheet), r.get("key")) for r in rr if face_of(r, from_sheet) is not None]
             for who, rr in d20_rows(rows, checked_only).items()}
    return {who: faces for who, faces in found.items() if faces}


def luck_table(rows, checked_only=True, from_sheet=True):
    """[{"who", "rolls", "average", "expected" (what chance gives for these rolls), "diff", "margin" (two standard errors), "verdict", "nat20", "nat1",
    "nat20_chance", "nat1_chance" (how many chance gives), "adv", "dis": (rolls, average) or None, "rerolled", "low_run": (start, [faces]) or None}]
    by name, the DM last. verdict: "lucky" / "unlucky" when the average is outside the margin and there are MIN_ROLLS or more, "as expected" inside it,
    "too few rolls" under MIN_ROLLS."""
    table = []
    for who, heard in sorted(d20_rows(rows, checked_only).items(), key=lambda kv: (kv[0] == DM_ROW, kv[0].casefold())):
        known = [(r, face_of(r, from_sheet)) for r in heard if face_of(r, from_sheet) is not None]
        if not known:
            continue
        n, average = len(known), sum(f for _r, f in known) / len(known)
        expected = sum(fair(r)[0] for r, _f in known) / n
        margin = round(2 * math.sqrt(sum(fair(r)[1] for r, _f in known)) / n, 1)   # rounded as shown, so the verdict never says otherwise than the figures
        diff = round(average - expected, 1)
        verdict = "too few rolls" if n < MIN_ROLLS else ("lucky" if diff > margin else "unlucky" if diff < -margin else "as expected")
        said = sum(1 for r, _f in known if face_of(r, False) is not None)

        def part(adv):
            faces = [f for r, f in known if r.get("adv") == adv]
            return (len(faces), round(sum(faces) / len(faces), 1)) if faces else None
        # a natural 20 or 1 is always said, other faces often are not: so they are set against every roll heard, not only those whose face is known
        table.append({"who": who, "rolls": n, "average": round(average, 1), "expected": round(expected, 1), "diff": diff, "margin": margin,
                      "verdict": verdict, "nat20": sum(f == 20 for _r, f in known), "nat1": sum(f == 1 for _r, f in known),
                      "nat20_chance": round(sum(fair(r)[2] for r in heard), 1), "nat1_chance": round(sum(fair(r)[3] for r in heard), 1),
                      "adv": part("adv"), "dis": part("dis"), "rerolled": sum(r.get("kind") == "reroll" for r, _f in known),
                      "low_run": low_run([(float(r.get("start") or 0), f, r.get("key")) for r, f in known]), "said": said, "worked_out": n - said})
    return table


def no_face(rows, checked_only=True):
    """[(who, rolls heard)] of who is missing from the table because only totals were said (most of the DM's: no sheet tells the bonus), the DM last."""
    known = d20_faces(rows, checked_only)
    return sorted(((w, len(rr)) for w, rr in d20_rows(rows, checked_only).items() if w not in known), key=lambda p: (p[0] == DM_ROW, p[0].casefold()))


def low_run(faces, length=3, at_most=5):
    """The first run of `length` rolls in a row all `at_most` or lower: (start of the first, [faces]) or None."""
    for i in range(len(faces) - length + 1):
        part = faces[i:i + length]
        if all(f <= at_most for _t, f, _k in part):
            return part[0][0], [f for _t, f, _k in part]
    return None


def line(entry, name=None):
    """One row of the table as a sentence. name: what to call who rolled (the DM's label)."""
    sign = "+" if entry["diff"] > 0 else ""
    how = (f" ({entry['said']} said, {entry['worked_out']} worked out from the sheet)" if entry.get("worked_out") else "")
    parts = [f"{entry[k][0]} with {word}, average {entry[k][1]} (chance {FAIR[k][0]:.1f})" for k, word in (("adv", "advantage"), ("dis", "disadvantage")) if entry.get(k)]
    if entry.get("rerolled"):
        parts.append(f"{entry['rerolled']} re-rolled")
    return (f"{name or entry['who']}: {entry['rolls']} d20 roll{'' if entry['rolls'] == 1 else 's'}{how}, average {entry['average']} ({sign}{entry['diff']} from {entry['expected']}; chance alone "
            f"gives ±{entry['margin']}): {entry['verdict']}. Natural 20s: {entry['nat20']} (chance gives {entry['nat20_chance']}), natural 1s: {entry['nat1']} "
            f"(chance gives {entry['nat1_chance']})" + ("; of these rolls " + ", ".join(parts) if parts else ""))
