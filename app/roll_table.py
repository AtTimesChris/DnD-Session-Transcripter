"""v2.124: every roll of a session in one table, with what counts and what does not, and which may be the same roll twice. Qt-free.

rows: the roll finder's log rows (RollFinderDialog.log_rows). Whether a row counts is contributions(), as in the stats: nothing is decided here."""
from .roll_finder import contributions, damage_total  # noqa: F401  (damage_total: for callers)

OVERLAP = 3.0         # the same number by anybody this close together: read out by one, repeated by another
SAME_WITHIN = 120.0   # seconds between two rows with the same person and number that may be one roll
WHY = {"ignored": "ignored", "damage_repeat": "said again, or an earlier figure: counted on another row", "roll_repeat": "said again: counted on another row", "reroll": "re-rolled: another number was kept",
       "against": "the other side of a contest", "dm_attack_repeat": "said again: counted on another row", "cancelled": "no roll"}
QUIET = {"no_number", "no_roll", "damage_rolls_no_total"}   # columns that only say something is missing


def who_of(r):
    if r.get("kind") == "taken":
        return r.get("target") or ""
    return "DM" if r.get("role") == "DM" else r.get("character") or r.get("player") or ""


def number_of(r):
    if r.get("kind") == "taken":
        return r.get("amount")
    return r["damage"] if r.get("damage") is not None else r.get("total") if r.get("total") is not None else r.get("nat")


def _damage(r):
    return r.get("kind") in ("taken", "dm_damage", "damage", "damage_repeat") or r.get("damage") is not None


def table(rows):
    """-> [{"key", "at", "who", "check", "number", "nat", "outcome", "target", "effect", "text", "checked", "counts", "why", "same"}] in time order.
    same: the keys of other counted rows that may be this roll again."""
    out = []
    for r in sorted(rows, key=lambda r: float(r.get("start") or 0)):
        adds = {k for _w, k, _n in contributions(r)}
        counts = bool(adds - QUIET)
        why = "" if counts else WHY.get(r.get("kind")) or ("the same hit is counted on another row" if r.get("twice") else "no number heard")
        if r.get("reason"):
            why += f": {r['reason']}"
        check = "Damage taken" if r.get("kind") in ("taken", "dm_damage") else "Damage" if _damage(r) else r.get("check") or ""
        out.append({"key": r["key"], "at": float(r.get("start") or 0), "who": who_of(r), "check": check, "number": number_of(r), "nat": r.get("nat") if r.get("nat") in (1, 20) else None, "outcome": r.get("outcome") or "",
                    "target": r.get("vs") or "", "effect": r.get("effect") or "", "text": r.get("text") or "", "checked": bool(r.get("checked")), "counts": counts, "why": why, "same": []})
    seen = [x for x in out if x["counts"] and x["number"] is not None and x["who"]]
    for i, x in enumerate(seen):
        for y in seen[i + 1:]:
            if y["at"] - x["at"] > SAME_WITHIN:
                break
            alike = (x["number"], x["check"].startswith("Damage")) == (y["number"], y["check"].startswith("Damage"))
            if alike and (x["who"] == y["who"] or y["at"] - x["at"] <= OVERLAP and "Initiative" not in (x["check"], y["check"])):
                x["same"].append(y["key"]); y["same"].append(x["key"])
    return out


def behind(rows):
    """{"who|column": [row keys]}: the rows each number of the stats is added up from."""
    out = {}
    for r in rows:
        for who, column, _n in contributions(r):
            keys = out.setdefault(f"{who}|{column}", [])
            if r["key"] not in keys:
                keys.append(r["key"])
    return out
