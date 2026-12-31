"""v2.75: death saves per fall, from the roll log rows (Qt-free; tested in tests/test_v275_batch.py).

A fall starts when a row's Result is "went down" for a character, or at that character's first death save when no
fall was marked. Each death save after it is counted: a pass is one success, a fail one failure, a natural 1 two
failures, a natural 20 puts the character back up. The fall ends at three successes (stable), three failures (died),
a natural 20, a Result of "died", or healing whose Target / by is that character (the healer is named).

v2.84: damage taken while down is two failures (this table's rule; standard 5e: one, two on a critical hit). It counts
only when a later death save or "died" shows that the character was still down: a healing nobody set would otherwise make
a false death. Hits that do not fit with what came after (a save or healing after a third failure they made) are not counted.

Nothing is changed: this only reads the rows the roll finder saves."""

from .stats_more import SKIP
from .whose import by, whose

HIT_WHILE_DOWN = 2   # failed death saves for damage taken while down
_AFTERWARDS = 1800.0  # a save or healing this soon after a death made by hits: they had not died, the hits are left out
_SAME_HIT = 30.0     # the hit that felled them, or one said again: the same number within this many seconds


def death_saves(rows):
    """-> [{"who", "session", "start", "marked" (a went-down row started it), "cause", "saves": [{"start", "what",
    "nat", "total"}], "successes", "failures", "unknown", "ended" ('' | 'stable' | 'died' | 'nat20' | 'healed'),
    "ended_at", "by" (the healer), "hits": times of the damage counted while down}] in time order. what: 'success' | 'failure' | 'two failures' | 'back up' | 'not set'."""
    falls, open_fall = [], {}

    def start(who, r, marked):
        f = {"who": who, "session": r.get("session", ""), "start": float(r.get("start") or 0), "marked": marked,
             "cause": (r.get("vs") or "") if marked else "", "saves": [], "successes": 0, "failures": 0, "unknown": 0,
             "ended": "", "ended_at": None, "by": "", "hits": []}
        f["_waiting"], f["_last_hit"] = [], (r.get("amount"), f["start"]) if marked else (None, 0.0)
        falls.append(f)
        open_fall[(f["session"], who.casefold())] = f
        return f

    def still_down(f, died=False):
        """The hits since the last save were taken while down: count them, unless they do not fit with a save made after."""
        for t in f["_waiting"]:
            if died or f["failures"] + HIT_WHILE_DOWN < 3:
                f["failures"] += HIT_WHILE_DOWN; f["hits"].append(t)
        f["_waiting"] = []

    def not_dead(who, t):
        """A save or healing after a death that only the hits made: the fall is open again, without those hits."""
        f = open_fall.get(who)
        if f is not None and f["ended"] == "died":
            if t - f["ended_at"] <= _AFTERWARDS:
                f["failures"] -= HIT_WHILE_DOWN * len(f["hits"])
                f["hits"], f["ended"], f["ended_at"] = [], "", None
            else:
                open_fall.pop(who)

    def end(f, what, t, by=""):
        f["ended"], f["ended_at"], f["by"] = what, float(t), by
        open_fall.pop((f["session"], f["who"].casefold()), None)

    for r in sorted(rows, key=lambda r: (str(r.get("session") or ""), float(r.get("start") or 0))):
        kind = r.get("kind")
        if kind in SKIP and not (r.get("effect") in ("down", "died") and str(kind).endswith("_repeat")):   # v2.150: a fall set on a number said again is one
            continue
        session, t = r.get("session", ""), float(r.get("start") or 0)
        who = whose(r)
        effect = r.get("effect") or ""
        if effect == "down" and who:
            f = open_fall.get((session, who.casefold()))
            if f is None or f["saves"] or f["ended"]:   # went down again before any save: still the same fall
                start(who, r, True)
            continue
        save = kind == "roll" and r.get("check_kind") == "death"   # v2.155: Died or Stable said on a death save: the save itself counts too
        if effect == "died" and who and not save:
            f = open_fall.get((session, who.casefold()))
            if f is not None:
                still_down(f, died=True)
                end(f, "died", t)
            continue
        if r.get("while_down") and who and effect not in ("down", "died"):   # v2.132: you said so on the roll: no later save has to show it
            f = open_fall.get((session, who.casefold())) or start(who, r, False)
            if not f["ended"]:
                f["_waiting"] = [w for w in f["_waiting"] if t - w > _SAME_HIT]
                f["failures"] += HIT_WHILE_DOWN; f["hits"].append(t); f["_last_hit"] = (r.get("amount") if kind == "taken" else r.get("damage"), t)
                if f["failures"] >= 3:
                    f["ended"], f["ended_at"] = "died", t
            continue
        if kind in ("taken", "dm_damage"):
            f = open_fall.get((session, who.casefold())) if who else None
            n = r.get("amount") if kind == "taken" else r.get("damage")
            if f is not None and not f["ended"] and n and not r.get("twice"):
                if (n, True) != (f["_last_hit"][0], t - f["_last_hit"][1] <= _SAME_HIT):
                    f["_waiting"].append(t)
                f["_last_hit"] = (n, t)
            continue
        if kind == "healing" and r.get("vs"):
            if r.get("total") is not None:
                not_dead((session, str(r["vs"]).casefold()), t)
            f = open_fall.get((session, str(r["vs"]).casefold()))
            if f is not None and r.get("total") is not None:
                end(f, "healed", t, by=by(r))
            continue
        if kind != "roll" or r.get("check_kind") != "death" or not who or r.get("role") == "DM":
            continue
        not_dead((session, who.casefold()), t)
        f = open_fall.get((session, who.casefold())) or start(who, r, False)
        still_down(f)
        nat, outcome = r.get("nat"), r.get("outcome")
        made = {"start": t, "nat": nat, "total": r.get("total"), "what": "not set"}
        f["saves"].append(made)
        if nat == 20:
            made["what"] = "back up"
            end(f, "nat20", t)
            continue
        if nat == 1:
            made["what"] = "two failures"; f["failures"] += 2
        elif outcome == "pass":
            made["what"] = "success"; f["successes"] += 1
        elif outcome == "fail":
            made["what"] = "failure"; f["failures"] += 1
        else:
            f["unknown"] += 1
        if effect == "died" or r.get("stable"):   # v2.155: you said so on the roll
            end(f, "died" if effect == "died" else "stable", t)
        elif f["failures"] >= 3 and f["failures"] - HIT_WHILE_DOWN * len(f["hits"]) < 3:
            f["ended"], f["ended_at"] = "died", t   # only with the hits: open until nothing after it says otherwise
        elif f["failures"] >= 3:
            end(f, "died", t)
        elif f["successes"] >= 3:
            end(f, "stable", t)
    for f in falls:
        del f["_waiting"], f["_last_hit"]
    return falls


def tally(f):
    """"2 passed, 1 failed" (and "1 not set" when a save has no Pass / fail; how many failures are damage while down)."""
    hit = len(f.get("hits") or ()) * HIT_WHILE_DOWN
    parts = [f"{f['successes']} passed", f"{f['failures']} failed" + (f" ({hit} from damage while down)" if hit else "")]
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
