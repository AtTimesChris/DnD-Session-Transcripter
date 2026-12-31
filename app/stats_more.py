"""v2.77: more stats from the roll log rows already saved (no new detection). Qt-free.

Your order of 2026-12-09: hit rate by weapon or spell, damage and length per fight, saves and skills per character,
who the DM targets and what advantage did. Rows not counted elsewhere (ignored, repeats, re-rolls, the other side
of a contest, No roll) are left out here too."""
from .coverage import fight_spans
from .whose import by

SKIP = {"ignored", "cancelled", "roll_repeat", "damage_repeat", "dm_attack_repeat", "against", "reroll"}
FIGHT_KINDS = {"attack", "spell_attack", "dm_attack", "damage", "initiative"}


def _who(r):
    return by(r) or "(not set)"


def _rows(rows):
    return [r for r in rows if r.get("kind") not in SKIP and not r.get("contest")]   # v2.84: nor a contest or game you marked


def happened(rows):
    """v2.150: the rows that count, and those that say a number once more when you set a kill or a fall on them: the number does not count
    again (their kind stays a repeat), what happened does. For everything that lists kills and falls."""
    return [r for r in rows if r.get("kind") not in SKIP or r.get("effect") and str(r.get("kind")).endswith("_repeat")]


def _party(rows):
    """The players and their characters (casefolded), from rows rolled by a player."""
    return {str(r.get(k) or "").casefold() for r in rows if r.get("role") == "Player" for k in ("character", "player")} - {""}


def pct(a, n):
    return f"{round(100 * a / n)}%" if n else "—"


def by_weapon(rows):
    """[(who, weapon or spell, attacks, hits, misses, damage total, average per hit)], most attacks first. The weapon
    is Used (set in the roll finder) or the check when Used is not set ("Attack roll", "Spell attack")."""
    out = {}
    for r in _rows(rows):
        if r.get("role") == "DM" or r.get("kind") not in ("roll", "damage"):
            continue
        what = r.get("used") or ""
        if r.get("kind") == "roll" and r.get("check_kind") in ("attack", "spell_attack"):
            k = (_who(r), what or r.get("check") or "Attack")
            d = out.setdefault(k, [0, 0, 0, 0, 0])
            d[0] += 1
            d[1] += r.get("outcome") == "pass"
            d[2] += r.get("outcome") == "fail"
        elif r.get("kind") == "damage" and r.get("damage") is not None and what:
            d = out.setdefault((_who(r), what), [0, 0, 0, 0, 0])
            d[3] += int(r["damage"]); d[4] += 1
    res = []
    for (who, what), (n, hits, misses, dmg, dn) in out.items():
        if n == 0:
            continue
        said = min(hits, dn)   # v2.153: only over the hits whose damage was said (two damage types on one hit are one hit)
        res.append((who, what, n, hits, misses, dmg, round(dmg / said, 1) if said and dmg else None))
    return sorted(res, key=lambda x: (-x[2], x[0].casefold(), x[1].casefold()))


def fights(rows, gap=300.0, ends=(), apart=()):
    """[{start, end, minutes, attacks, hits, damage_dealt, damage_taken, downs, session}] for each fight: rolls of the
    fight kinds no more than `gap` seconds apart (5 minutes: 2 minutes split one combat into several on Session 6).
    v2.84: initiative is asked or at least three numbers are said in it (one blow or a joke is no fight), and it stops where the DM said
    the fight was over (ends: those times).
    v2.143: a quiet spell no longer cuts a fight in two (see _whole). apart: (start, end) of stretches you marked, which stay fights of their own.
    parts: the stretches a fight was put together from."""
    out = []
    by_session = {}
    for r in _rows(rows):   # a campaign summary has several sessions: their times overlap, so each is apart
        by_session.setdefault(str(r.get("session") or ""), []).append(r)
    party = _party(rows)
    for session, rr in sorted(by_session.items()):
        fell = [float(r["start"]) for r in happened(rows) if r.get("effect") in ("down", "died") and not r.get("contest") and str(r.get("session") or "") == session]
        for f in _fights_in(rr, gap, party, ends, apart):
            out.append(dict(f, session=session, downs=sum(1 for t in fell if f["start"] <= t <= f["end"])))
    return out


QUIET_SPELL = 600.0     # one long turn, or a talk about a rule: What happened has counted this as one fight since v2.84
NEW_ORDER = 180.0       # initiative numbers of two people within this time of a stretch's start: a new fight


def _whole(spans, good, rr, gap, cuts):
    """v2.143: [(start, end, [parts])]: each fight with what still belongs to it. Damage said with a number carries a fight on when it follows within
    `gap`, also where its roll is not known as an attack. A next stretch of fighting belongs to it within QUIET_SPELL
    unless initiative is rolled for it. Never past a time in cuts (over, or a stretch you marked)."""
    named = [(float(r["start"]), str(_who(r)).casefold()) for r in rr if r.get("check_kind") == "initiative" and r.get("total") is not None]
    order = lambda a, b: len({w for t, w in named if a <= t <= b}) >= 2
    hurt = sorted(float(r["start"]) for r in rr if r.get("kind") in ("damage", "dm_damage", "taken") and (r.get("damage") or r.get("amount") or 0) > 0)
    out, used = [], set()
    for i, (a, b) in enumerate(spans):
        if i in used or not good[i]:
            continue
        end, parts = b, [(a, b)]
        following = [(t, None) for t in hurt if t > b] + [(x, j) for j, (x, _y) in enumerate(spans) if x >= b]
        for t, j in sorted(following, key=lambda x: (x[0], x[1] is None)):
            if t <= end:
                continue
            if t - end > (QUIET_SPELL if j is not None else gap) or any(end - 5 <= c <= t for c in cuts):
                break
            if j is None:
                end = t + 5
                continue
            x, y = spans[j]
            if order(x, x + NEW_ORDER):
                break
            used.add(j); end = y
            if good[j]:
                parts.append((x, y))
        out.append((a, end, parts))
    return out


def _fights_in(rr, gap, party=frozenset(), ends=(), apart=()):
    ours = lambda name: not party or str(name or "").casefold() in party
    out = []
    times = [float(r["start"]) for r in rr if r.get("check_kind") in FIGHT_KINDS or r.get("kind") in ("taken", "dm_attack", "dm_damage")]
    spans = []
    for a, b in fight_spans(times, gap=gap):
        for t in sorted([*(ends or ()), *(x for s in apart or () for x in s)]):
            if a < t < b - 5:
                spans.append((a, t)); a = t + 0.01
        spans.append((a, b))

    def is_fight(a, b):
        inside = [r for r in rr if a <= float(r.get("start") or 0) <= b]
        if not any(r.get("role") != "DM" and r.get("kind") == "roll" and r.get("check_kind") in ("attack", "spell_attack") or r.get("kind") == "dm_attack" for r in inside):
            return False   # an initiative or a damage figure on its own is not a fight
        # v2.84: nor is one blow, or words without numbers
        return any(r.get("check_kind") == "initiative" for r in inside) or len({r["start"] for r in inside if (r.get("check_kind") in FIGHT_KINDS or r.get("kind") in ("taken", "dm_attack", "dm_damage"))
            and any(r.get(k) is not None for k in ("total", "damage", "amount", "nat"))}) >= 3
    cuts = sorted([*(ends or ()), *(x for s in apart or () for x in s)])
    for a, b, parts in _whole(spans, [is_fight(a, b) for a, b in spans], rr, gap, cuts):
        inside = [r for r in rr if a <= float(r.get("start") or 0) <= b]
        players = [r for r in inside if r.get("role") != "DM" and r.get("kind") in ("roll", "damage")]
        attacks = [r for r in players if r.get("kind") == "roll" and r.get("check_kind") in ("attack", "spell_attack")]
        dealt = sum(int(r["damage"]) for r in players if r.get("kind") == "damage" and r.get("damage") is not None)
        taken = sum(int(r.get("amount") or 0) for r in inside if r.get("kind") == "taken" and not r.get("twice") and ours(r.get("target"))) + \
            sum(int(r["damage"]) for r in inside if r.get("kind") == "dm_damage" and r.get("damage") is not None and not r.get("twice") and not r.get("no_one") and ours(_who(r)))
        out.append({"start": a, "end": b, "minutes": round((b - a) / 60.0, 1), "attacks": len(attacks),
                    "hits": sum(1 for r in attacks if r.get("outcome") == "pass"), "damage_dealt": dealt,
                    "damage_taken": taken, "parts": parts})
    return out


def checks_by_character(rows):
    """[(who, check, rolls, passed, failed)] for saves and skill checks, most rolled first."""
    out = {}
    for r in _rows(rows):
        if r.get("kind") != "roll" or r.get("role") == "DM" or r.get("check_kind") not in ("save", "skill", "check"):
            continue
        d = out.setdefault((_who(r), r.get("check") or "Check"), [0, 0, 0])
        d[0] += 1; d[1] += r.get("outcome") == "pass"; d[2] += r.get("outcome") == "fail"
    return sorted(((w, c, *v) for (w, c), v in out.items()), key=lambda x: (-x[2], x[0].casefold(), x[1]))


def healing_by_source(rows):
    """v2.84: [(source, times, total, how much of it is an estimate)], most healing first. All of it is counted: a row
    with no source is "Not known"."""
    out = {}
    for r in _rows(rows):
        if r.get("kind") != "healing" or r.get("total") is None:
            continue
        what = r.get("used") or (f"{r['used_suggest']}?" if r.get("used_suggest") else "Not known")
        d = out.setdefault(what, [0, 0, 0])
        d[0] += 1; d[1] += int(r["total"]); d[2] += int(r["total"]) if r.get("estimated") else 0
    return sorted(((w, *v) for w, v in out.items()), key=lambda x: (-x[2], x[0].casefold()))


def dm_targets(rows):
    """[(character, DM attacks on them, hits, damage taken)], most attacked first. Damage taken is from "damage taken"
    rows (Target) and the DM's damage rows (Who)."""
    out = {}
    party = _party(rows)
    for r in _rows(rows):
        if r.get("kind") == "taken" and party and str(r.get("target") or "").casefold() not in party:
            continue   # damage taken by someone who is not a player's character (the DM named by mistake, an NPC)
        if r.get("kind") == "dm_damage" and party and _who(r).casefold() not in party:
            continue   # the DM's damage with no target set (it shows the DM's own name)
        if r.get("kind") == "dm_attack":
            d = out.setdefault(_who(r), [0, 0, 0]); d[0] += 1; d[1] += r.get("outcome") == "pass"
        elif r.get("kind") == "taken" and r.get("target") and not r.get("twice"):
            out.setdefault(r["target"], [0, 0, 0])[2] += int(r.get("amount") or 0)
        elif r.get("kind") == "dm_damage" and r.get("damage") is not None and not r.get("twice") and not r.get("no_one"):
            out.setdefault(_who(r), [0, 0, 0])[2] += int(r["damage"])
    return sorted(((w, *v) for w, v in out.items()), key=lambda x: (-x[1], -x[3], x[0].casefold()))


def advantage_effect(rows):
    """{'adv'|'dis'|'': (rolls, passed)} for player d20 rolls with a Pass / fail, so the pass rate with advantage,
    disadvantage and neither can be compared."""
    out = {"adv": [0, 0], "dis": [0, 0], "": [0, 0]}
    for r in _rows(rows):
        if r.get("kind") != "roll" or r.get("role") == "DM" or r.get("outcome") not in ("pass", "fail"):
            continue
        a = str(r.get("adv") or "").strip("-")
        a = a if a in ("adv", "dis") else ""
        out[a][0] += 1; out[a][1] += r.get("outcome") == "pass"
    return {k: tuple(v) for k, v in out.items()}


def report(rows, clock, found=None):
    """The More stats tab as plain text (one block per stat). clock: seconds -> 'h:mm:ss'. found: the fights of the Fights tab,
    so that both tabs say the same start and end (v2.144)."""
    lines = ["Hit rate by weapon or spell (Used; set Used on attacks to split them)"]
    for who, what, n, hits, misses, dmg, avg in by_weapon(rows):
        lines.append(f"  {who} · {what}: {hits} of {n} hit ({pct(hits, n)})" + (f" · {dmg} damage, {avg} per hit" if avg else ""))
    if len(lines) == 1:
        lines.append("  No attacks with a Pass / fail yet.")
    lines += ["", "Fights"]
    fs = fights(rows) if found is None else found
    for i, f in enumerate(fs, 1):
        if f.get("contest"):
            continue   # the same numbers as in the Fights tab
        lines.append(f"  Fight {i} at {(f['session'] + ' · ') if f.get('session') else ''}{clock(f['start'])} to {clock(f['end'])}: {f['minutes']} min · "
                     + (f"{f['hits']} of {f['attacks']} player attacks hit · " if f["attacks"] else "no player attack rolls · ")
                     + f"{f['damage_dealt']} damage dealt · {f['damage_taken']} taken" + (f" · {f['downs']} down" if f["downs"] else ""))
    if not fs:
        lines.append("  No fights found.")
    lines += ["", "Saves and skill checks per character"]
    cs = checks_by_character(rows)
    for who, check, n, ok, bad in cs:
        lines.append(f"  {who} · {check}: {n} rolled, {ok} passed, {bad} failed" + (f" ({pct(ok, ok + bad)} passed)" if ok + bad else ""))
    if not cs:
        lines.append("  None yet.")
    hs = healing_by_source(rows)
    if hs:
        lines += ["", "Healing by source (Used on a healing row; ? is a guess from the lines around it)"]
        for what, n, total, est in hs:
            lines.append(f"  {what}: {total} in {n} time(s)" + (f", {est} of it an estimate" if est else ""))
    lines += ["", "Who the DM attacks"]
    ts = dm_targets(rows)
    for who, n, hits, dmg in ts:
        lines.append(f"  {who}: attacked {n} time(s), hit {hits} ({pct(hits, n)}) · {dmg} damage taken")
    if not ts:
        lines.append("  No DM attacks yet.")
    adv = advantage_effect(rows)
    lines += ["", "Advantage and disadvantage (player rolls with a Pass / fail)"]
    for k, label in (("adv", "With advantage"), ("dis", "With disadvantage"), ("", "Neither")):
        n, ok = adv[k]
        lines.append(f"  {label}: {n} roll(s), {pct(ok, n)} passed")
    lines += ["", "Closest calls (passed or failed by 1) need the DC said on each roll; not counted yet."]
    return "\n".join(lines)
