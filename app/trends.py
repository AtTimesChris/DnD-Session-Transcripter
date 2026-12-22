"""v2.84 (#41, A4): the campaign's sessions side by side (hit rate, passes, damage per fight, falls, d20 average), who won
how many awards over them, and how many ticked rows a figure rests on. Qt-free; tested in
tests/test_v284_reviewing.py."""
from .achievements import achievements, coverage, spread
from .fight_log import damage_to
from .luck import luck_table
from .roll_finder import session_stats
from .stats_more import fights

COLUMNS = [("ticked", "Ticked ✓"), ("rolls", "Rolls"), ("passed", "Passed"), ("average", "d20 average"), ("nats", "Natural 20 / 1"),
           ("hits", "Attacks hit"), ("dealt", "Damage dealt"), ("taken", "Damage taken"), ("fights", "Fights"),
           ("per_fight", "Dealt per fight"), ("falls", "Down / died")]
FIGHT = ("damage", "taken", "dm_attack", "dm_damage")


def one_version(logs):
    """One roll log per recording: a session transcribed again was counted once for each version. The version with the
    most ticked rows is kept; with as many (or none), the last one. logs: [(run, recording, rows)]."""
    best = {}
    for run, name, rows in logs:
        n = sum(1 for r in rows if r.get("checked"))
        if name not in best or n >= best[name][0]:
            best[name] = (n, (run, name, rows))
    return [best[n][1] for n in dict.fromkeys(name for _run, name, _rows in logs)]


def _pct(a, n):
    return f"{a} of {n} ({round(100 * a / n)}%)" if n else "–"


def session_trends(rows, who=""):
    """[{"session", ticked, rolls, …}] in the order of the rows; who: one character, or "" for the whole party."""
    by = {}
    for r in rows:
        by.setdefault(str(r.get("session") or ""), []).append(r)
    out = []
    for session, rr in by.items():
        stats = {w: s for w, s in session_stats(rr).items() if w not in ("DM", "(not set)", "") and (not who or w == who)}
        add = lambda key: sum(int(s.get(key) or 0) for s in stats.values())
        ticked, total = coverage(rr)
        faces = [e for e in luck_table(rr, checked_only=False) if not who or e["who"] == who]
        n = sum(e["rolls"] for e in faces)
        found = fights(rr)
        party = [who] if who else sorted({r.get("character") for r in rr if r.get("character") and r.get("role") != "DM"})
        dealt = add("damage_dealt")
        out.append({"session": session, "ticked": _pct(ticked, total) if any("checked" in r for r in rr) else "not saved",
                    "rolls": add("rolls"), "passed": _pct(add("pass"), add("pass") + add("fail")),
                    "average": f"{sum(e['average'] * e['rolls'] for e in faces) / n:.1f} ({n})" if n else "–",
                    "nats": f"{add('nat20')} / {add('nat1')}", "hits": _pct(add("hits"), add("hits") + add("misses")), "dealt": dealt,
                    "taken": sum(a for _t, _w, a, _r in damage_to(rr, party)), "fights": len(found),
                    "per_fight": round(dealt / len(found)) if found else "–", "falls": f"{add('downs')} / {add('deaths')}"})
    return out


def awards_over(rows, checked_only=True):
    """[(who, awards won)] added up over the sessions, most first."""
    by, counts = {}, {}
    for r in rows:
        by.setdefault(str(r.get("session") or ""), []).append(r)
    for session, rr in by.items():
        for w, n in spread(achievements(rr, seed=session, checked_only=checked_only)):
            counts[w] = counts.get(w, 0) + n
    return sorted(counts.items(), key=lambda p: (-p[1], p[0]))


def rests_on(rows, tab="", checked_pct=None):
    """The grey line under a tab: how much of what it shows you have checked."""
    if not any("checked" in r for r in rows):
        return ""
    if tab.startswith(("Combat", "Fights")):
        rows = [r for r in rows if r.get("kind") in FIGHT or r.get("effect") or r.get("check_kind") in ("attack", "spell_attack")]
    elif tab.startswith("Luck"):
        rows = [r for r in rows if r.get("kind") == "roll" and r.get("role") != "DM" and (r.get("die") or r.get("die_sheet"))]
    ticked, total = coverage(rows)
    if not total:
        return ""
    what = {"C": "attack and damage rows", "F": "attack and damage rows", "L": "d20 rolls"}.get(tab[:1], "rows")
    return (f"Rests on {total} {what}, {ticked} of them ticked ✓ ({round(100 * ticked / total)}%)"
            + (f" · {checked_pct}% of the session checked" if checked_pct is not None else ""))
