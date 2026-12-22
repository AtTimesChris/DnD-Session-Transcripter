"""v2.70: luck from the d20 faces that were actually said ("17 plus 5": the 17). Only rows ticked ✓ Checked count, and
only rolls with no advantage or disadvantage (the die kept there is not a fair one). A fair d20 averages 10.5; with few
rolls the average wanders a lot, so each figure comes with the number of rolls and whether it is outside what chance
gives (about two standard errors). Qt-free; tested in tests/test_v270_achievements.py."""
import math

MEAN = 10.5
SPREAD = math.sqrt((20 * 20 - 1) / 12.0)   # the standard deviation of one fair d20: about 5.77
MIN_ROLLS = 5                              # fewer than this: shown, but never called lucky or unlucky


def d20_faces(rows, checked_only=True, from_sheet=True):
    """{who: [(start, face, key)]} in time order: the known d20 faces of each character's own rolls."""
    out, order = {}, {}
    for r in rows:   # v2.84: a campaign's sessions one after the other (their times overlap)
        order.setdefault(str(r.get("session") or ""), len(order))
    for r in sorted(rows, key=lambda r: (order[str(r.get("session") or "")], float(r.get("start") or 0))):
        if r.get("kind") != "roll" or r.get("role") == "DM" or (checked_only and not r.get("checked")):
            continue
        face, who = r.get("die"), r.get("character") or r.get("player")
        if not isinstance(face, int) and from_sheet:
            face = r.get("die_sheet")    # v2.72: the total said minus the one bonus the sheet has for this roll
        if not who or r.get("adv") or not isinstance(face, int) or not 1 <= face <= 20:
            continue
        out.setdefault(who, []).append((float(r.get("start") or 0), face, r.get("key")))
    return out


def luck_table(rows, checked_only=True, from_sheet=True):
    """[{"who", "rolls", "average", "diff" (from 10.5), "margin" (two standard errors), "verdict", "nat20", "nat1",
    "low_run": (start, [faces]) or None}] by name. verdict: "lucky" / "unlucky" when the average is outside the margin
    and there are MIN_ROLLS or more, "as expected" inside it, "too few rolls" under MIN_ROLLS."""
    table = []
    said = {w: len(f) for w, f in d20_faces(rows, checked_only, from_sheet=False).items()}
    for who, faces in sorted(d20_faces(rows, checked_only, from_sheet).items(), key=lambda kv: kv[0].casefold()):
        values = [f for _t, f, _k in faces]
        n = len(values)
        average = sum(values) / n
        margin = 2 * SPREAD / math.sqrt(n)
        diff = average - MEAN
        verdict = "too few rolls" if n < MIN_ROLLS else ("lucky" if diff > margin else "unlucky" if diff < -margin else "as expected")
        table.append({"who": who, "rolls": n, "average": round(average, 1), "diff": round(diff, 1), "margin": round(margin, 1),
                      "verdict": verdict, "nat20": values.count(20), "nat1": values.count(1), "low_run": low_run(faces),
                      "said": said.get(who, 0), "worked_out": n - said.get(who, 0)})
    return table


def low_run(faces, length=3, at_most=5):
    """The first run of `length` rolls in a row all `at_most` or lower: (start of the first, [faces]) or None."""
    for i in range(len(faces) - length + 1):
        part = faces[i:i + length]
        if all(f <= at_most for _t, f, _k in part):
            return part[0][0], [f for _t, f, _k in part]
    return None


def line(entry):
    """One row of the table as a sentence."""
    sign = "+" if entry["diff"] > 0 else ""
    how = (f" ({entry['said']} said, {entry['worked_out']} worked out from the sheet)" if entry.get("worked_out") else "")
    return (f"{entry['who']}: {entry['rolls']} d20 roll{'' if entry['rolls'] == 1 else 's'}{how}, average {entry['average']} ({sign}{entry['diff']} from 10.5; chance alone "
            f"gives ±{entry['margin']}): {entry['verdict']}")
