"""v2.75: death saves per fall, from the roll log rows (Qt-free; tested in tests/test_v275_batch.py).

A fall starts when a row's Result is "went down" for a character, or at that character's first death save when no
fall was marked. Each death save after it is counted: a pass is one success, a fail one failure, a natural 1 two
failures, a natural 20 puts the character back up. The fall ends at three successes (stable), three failures (died),
a natural 20, a Result of "died", or healing whose Target / by is that character (the healer is named).

Nothing is changed: this only reads the rows the roll finder saves."""

_SKIP = ("ignored", "cancelled", "roll_repeat", "damage_repeat", "dm_attack_repeat", "against", "reroll")


def _person(r):
    return (r.get("target") if r.get("kind") == "taken" else (r.get("character") or r.get("player"))) or ""


def death_saves(rows):
    """-> [{"who", "session", "start", "marked" (a went-down row started it), "cause", "saves": [{"start", "what",
    "nat", "total"}], "successes", "failures", "unknown", "ended" ('' | 'stable' | 'died' | 'nat20' | 'healed'),
    "ended_at", "by" (the healer)}] in time order. what: 'success' | 'failure' | 'two failures' | 'back up' | 'not set'."""
    falls, open_fall = [], {}

    def start(who, r, marked):
        f = {"who": who, "session": r.get("session", ""), "start": float(r.get("start") or 0), "marked": marked,
             "cause": (r.get("vs") or "") if marked else "", "saves": [], "successes": 0, "failures": 0, "unknown": 0,
             "ended": "", "ended_at": None, "by": ""}
        falls.append(f)
        open_fall[(f["session"], who.casefold())] = f
        return f

    def end(f, what, t, by=""):
        f["ended"], f["ended_at"], f["by"] = what, float(t), by
        open_fall.pop((f["session"], f["who"].casefold()), None)

    for r in sorted(rows, key=lambda r: (str(r.get("session") or ""), float(r.get("start") or 0))):
        kind = r.get("kind")
        if kind in _SKIP:
            continue
        session, t = r.get("session", ""), float(r.get("start") or 0)
        who = _person(r)
        effect = r.get("effect") or ""
        if effect == "down" and who:
            f = open_fall.get((session, who.casefold()))
            if f is None or f["saves"]:   # went down again before any save: still the same fall
                start(who, r, True)
            continue
        if effect == "died" and who:
            f = open_fall.get((session, who.casefold()))
            if f is not None:
                end(f, "died", t)
            continue
        if kind == "healing" and r.get("vs"):
            f = open_fall.get((session, str(r["vs"]).casefold()))
            if f is not None and r.get("total") is not None:
                end(f, "healed", t, by=r.get("character") or r.get("player") or "")
            continue
        if kind != "roll" or r.get("check_kind") != "death" or not who or r.get("role") == "DM":
            continue
        f = open_fall.get((session, who.casefold())) or start(who, r, False)
        nat, outcome = r.get("nat"), r.get("outcome")
        save = {"start": t, "nat": nat, "total": r.get("total"), "what": "not set"}
        f["saves"].append(save)
        if nat == 20:
            save["what"] = "back up"
            end(f, "nat20", t)
            continue
        if nat == 1:
            save["what"] = "two failures"; f["failures"] += 2
        elif outcome == "pass":
            save["what"] = "success"; f["successes"] += 1
        elif outcome == "fail":
            save["what"] = "failure"; f["failures"] += 1
        else:
            f["unknown"] += 1
        if f["failures"] >= 3:
            end(f, "died", t)
        elif f["successes"] >= 3:
            end(f, "stable", t)
    return falls


def tally(f):
    """"2 passed, 1 failed" (and "1 not set" when a save has no Pass / fail)."""
    parts = [f"{f['successes']} passed", f"{f['failures']} failed"]
    if f["unknown"]:
        parts.append(f"{f['unknown']} not set")
    return ", ".join(parts)


def ending(f, clock=str):
    """How the fall ended, in words; '' when the rows do not say."""
    at = f" at {clock(f['ended_at'])}" if f.get("ended_at") is not None else ""
    return {"stable": "stable after three successes" + at, "died": "died" + at,
            "nat20": "back up on a natural 20" + at,
            "healed": "healed" + (f" by {f['by']}" if f.get("by") else "") + at}.get(f.get("ended") or "", "")


def line(f, clock=str):
    """One fall as a line of text: "Robin: 3 death saves (2 passed, 1 failed), healed by Sam at 0:44:02"."""
    n = len(f["saves"])
    text = f"{f['who']}: {n} death save{'' if n == 1 else 's'}" + (f" ({tally(f)})" if n else "")
    how = ending(f, clock)
    return text + (f", {how}" if how else ", ending not in the rows")
