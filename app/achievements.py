"""v2.70: achievements made automatically from the roll finder's rows (no AI). Only rows ticked ✓ Checked count, so an
award is only ever given for something you confirmed. Each award names who earned it, why (with the number) and,
where it is one roll, the time to go to. Fun titles come from a built-in list per award, picked by the session's name
so they vary between sessions but stay the same each time a session is opened. Qt-free; tested in
tests/test_v270_achievements.py.

rows: the roll log rows the roll finder saves (see roll_finder.session_stats), each with "checked" since v2.70."""
import zlib

from .luck import d20_rows, roller
from .roll_finder import session_stats

DM = "DM"

# award -> (plain name, title templates). The first title is the plain one.
TITLES = {
    "nat20": ("Most natural 20s for the rolls made", ["Fortune's Favourite", "The Dice Whisperer", "Twenty Again", "Lady Luck's Chosen"]),
    "nat1": ("Most natural 1s for the rolls made", ["Cursed Dice", "Friend of the Floor", "One of Those Nights", "The Fumbler"]),
    "big_hit": ("Biggest hit", ["Heavy Hitter", "That Left a Mark", "One Big Swing", "The Haymaker"]),
    "damage": ("Most damage dealt", ["The Wrecking Ball", "Damage Dealer", "Leading the Charge", "Unstoppable"]),
    "kills": ("Most killing blows", ["The Finisher", "Last Word", "Closing Time", "Reaper's Apprentice"]),
    "downs": ("Went down most", ["Floor Inspector", "Down but Not Out", "Gravity's Friend", "Taking a Nap"]),
    "deaths": ("Died", ["Gone Too Soon", "A Hero's End", "See You on the Other Side"]),
    "healing": ("Most healing done", ["The Lifeline", "Patch-Up Artist", "Keeper of the Party", "Field Medic"]),
    "accuracy": ("Best aim", ["Sharpshooter", "Never Misses", "Dead Eye", "On Target"]),
    "skill": ("Most checks of one skill", ["Specialist", "One-Trick Wonder", "Practice Makes Perfect", "The Expert"]),
    "saves": ("Most saves passed", ["Unshakeable", "Iron Will", "Not Today", "Tough as Nails"]),
    "target": ("Most attacked by the DM", ["The Lightning Rod", "Everyone's Favourite Target", "Punching Bag", "Front Line"]),
    "dm_hits": ("DM: most attacks that hit", ["The Dungeon Master Strikes", "No Mercy", "Behind the Screen", "Rolling Hot"]),
    # v2.72: more awards, so more of the table gets one
    "first_blood": ("First damage of the session", ["First Blood", "Opening Shot", "Starting Trouble"]),
    "high_roll": ("Highest roll", ["Sky High", "Off the Chart", "Top of the Dice", "Show-Off"]),
    "streak": ("Longest run of passes", ["On a Roll", "Can't Miss", "Hot Streak", "In the Zone"]),
    "busy": ("Most rolls made", ["Busiest Dice", "Always Rolling", "Centre Stage", "Hands On"]),
    "variety": ("Most kinds of check", ["Jack of All Trades", "A Bit of Everything", "The All-Rounder"]),
    "adv": ("Most rolls with advantage", ["Stacked Deck", "Friends in High Places", "The Odds Are Good"]),
    "fails": ("Failed the largest share of rolls", ["Rough Night", "It Was Worth a Try", "Better Luck Next Time", "Bold Attempts"]),
    "tank": ("Most damage taken", ["Damage Sponge", "Still Standing", "The Meat Shield", "Took One for the Team"]),
    "dodger": ("Most DM attacks that missed", ["Untouchable", "Can't Touch This", "The Slippery One", "Dancing Shoes"]),
}
ORDER = list(TITLES)
MIN_ATTACKS = 4      # attacks needed before Best aim is given
MIN_ROLLS = 10       # rolls needed before a share of them counts, so one lucky roll cannot win (v2.161)
MIN_SKILL = 3        # checks of one skill before Specialist is given


def _counted(rows, checked_only=True):
    return [r for r in rows if (r.get("checked") or not checked_only)]


def title_for(award, seed="", names=None):
    """The fun title of an award: yours when you renamed it (names: {award: title}), else one from the list, picked by
    the seed (the session's name)."""
    if names and names.get(award):
        return names[award]
    options = TITLES[award][1]
    return options[zlib.crc32(f"{seed}|{award}".encode("utf-8")) % len(options)]


def _best(stats, key, least=1, skip=()):
    """([who], value) of the highest stats[who][key] (ties share it), or None under `least`."""
    top = max((s.get(key, 0) for w, s in stats.items() if w not in skip), default=0)
    if top < least:
        return None
    return sorted(w for w, s in stats.items() if w not in skip and s.get(key, 0) == top), top


def _most_often(counts, of, least):
    """([who], times) for the largest share, counts[who] of of[who] rolls: whoever rolls most is not ahead by that. Only from MIN_ROLLS rolls; when nobody
    with that many has one, the plain count decides. None under `least` times."""
    able = [w for w, n in counts.items() if n >= least]
    share = {w: counts[w] / of[w] for w in able if of.get(w, 0) >= MIN_ROLLS}
    if share:
        top = max(share.values())
        return sorted(w for w, v in share.items() if v == top), None
    top = max((counts[w] for w in able), default=0)
    return (sorted(w for w in able if counts[w] == top), top) if able else None


def achievements(rows, seed="", names=None, checked_only=True):
    """-> [{"award", "name", "title", "who": [names], "reason", "start": time or None, "keys": [row keys]}] in a fixed
    order. Only ticked rows count (checked_only). An award nobody earned is left out."""
    used = _counted(rows, checked_only)
    order = {}   # the sessions of a campaign's rows, in the order they come
    for r in used:
        order.setdefault(str(r.get("session") or ""), len(order))
    many = len(order) > 1
    stats = session_stats(used)
    players = {w: s for w, s in stats.items() if w not in (DM, "(not set)", "")}
    rolling = {w: s for w, s in stats.items() if w not in ("(not set)", "")}   # v2.161: the DM takes part in the awards about dice
    dice = {w: sum(int(r.get("nat_dice") or 1) for r in rr) for w, rr in d20_rows(used, checked_only=False).items()}   # every d20 heard, re-rolled ones too
    out = []

    def add(award, who, reason, start=None, keys=()):
        session = next((r.get("session") for r in used if start is not None and r.get("key") in keys and float(r.get("start") or 0) == start), "") or ""
        out.append({"award": award, "session": session, "name": TITLES[award][0], "title": title_for(award, seed, names), "who": list(who),
                    "reason": reason, "start": start, "keys": [k for k in keys if k]})

    def plural(n, one, many=None):
        return f"{n} {one if n == 1 else (many or one + 's')}"

    def often(award, column, of, least, plain, share):
        best = _most_often({w: s.get(column, 0) for w, s in rolling.items()}, of, least)
        if best:
            who, times = best
            add(award, who, plain(times) if times is not None else " · ".join(
                (f"{w}: " if len(who) > 1 else "") + f"{share(rolling[w][column], of[w])} ({100 * rolling[w][column] / of[w]:.0f}%)" for w in who))

    often("nat20", "nat20", dice, 1, lambda n: plural(n, "natural 20"), lambda n, of: f"{plural(n, 'natural 20')} in {of} rolls")
    often("nat1", "nat1", dice, 1, lambda n: plural(n, "natural 1"), lambda n, of: f"{plural(n, 'natural 1')} in {of} rolls")
    hits = [r for r in used if r.get("kind") == "damage" and r.get("damage") is not None and r.get("role") != "DM" and not r.get("contest")   # v2.153: "Not a fight"
            and (r.get("character") or r.get("player"))]
    if hits:
        top = max(hits, key=lambda r: (int(r["damage"]), -float(r.get("start") or 0)))
        target = f" on {top['vs']}" if top.get("vs") else ""
        add("big_hit", [top.get("character") or top.get("player")], f"{int(top['damage'])} damage in one hit{target}",
            float(top.get("start") or 0), [top.get("key")])
    for award, key, least, text in (("damage", "damage_dealt", 1, "{} damage dealt (totals said)"),
                                    ("kills", "kills", 1, None), ("downs", "downs", 1, None), ("deaths", "deaths", 1, None),
                                    ("healing", "healing_done", 1, "{} hit points healed")):
        best = _best(players, key, least)
        if not best:
            continue
        n = best[1]
        reason = text.format(n) if text else {"kills": plural(n, "killing blow"), "downs": f"went down {plural(n, 'time')}",
                                              "deaths": f"died {plural(n, 'time')}"}[key]
        add(award, best[0], reason)
    aim = {w: s["hits"] / s["attacks"] for w, s in players.items() if s.get("attacks", 0) >= MIN_ATTACKS and s.get("hits", 0)}
    if aim:
        top = max(aim.values())
        who = sorted(w for w, v in aim.items() if v == top)
        s = players[who[0]]
        add("accuracy", who, f"{s['hits']} of {s['attacks']} attacks hit ({round(100 * top)}%)")
    skills, saves = {}, {}
    for r in used:
        who = r.get("character") or r.get("player")
        if not who or r.get("kind") != "roll" or r.get("role") == "DM":
            continue
        if r.get("check_kind") in ("skill", "check") and r.get("check"):
            skills.setdefault((who, r["check"]), []).append(r)
        if r.get("check_kind") in ("save", "death") and r.get("outcome") == "pass":
            saves.setdefault(who, []).append(r)
    if skills:
        (who, check), found = max(skills.items(), key=lambda kv: (len(kv[1]), kv[0]))
        if len(found) >= MIN_SKILL:
            passed = sum(1 for r in found if r.get("outcome") == "pass")
            add("skill", [who], f"{len(found)} {check}s" + (f", {passed} passed" if passed else ""), None, [r.get("key") for r in found])
    if saves:
        top = max(len(v) for v in saves.values())
        if top >= 2:
            add("saves", sorted(w for w, v in saves.items() if len(v) == top), plural(top, "save") + " passed")
    best = _best(players, "attacked", 2)
    if best:
        who = best[0]
        add("target", who, f"attacked {plural(best[1], 'time')} by the DM" + (f", hit {players[who[0]].get('hit_by_dm', 0)}" if len(who) == 1 else ""))
    dm_hits = sum(s.get("hit_by_dm", 0) for s in players.values())
    dm_tries = sum(s.get("attacked", 0) for s in players.values())
    if dm_hits >= 2:
        add("dm_hits", [DM], f"{dm_hits} of {dm_tries} attacks hit")
    # ---- v2.72 ----
    first = [r for r in sorted(used, key=lambda r: float(r.get("start") or 0)) if r.get("kind") == "damage" and r.get("damage") is not None
             and r.get("role") != "DM" and not r.get("contest") and (r.get("character") or r.get("player"))]
    if first and not many:   # v2.84: over a whole campaign it is not "of the session"
        r = first[0]
        add("first_blood", [r.get("character") or r.get("player")], f"{int(r['damage'])} damage" + (f" on {r['vs']}" if r.get("vs") else ""),
            float(r.get("start") or 0), [r.get("key")])
    own = [r for r in used if r.get("kind") in ("roll", "dm_attack") and roller(r)]
    totals = [r for r in own if isinstance(r.get("total"), int) and roller(r) != DM]   # a creature's bonuses are no match for a character's
    if totals:
        r = max(totals, key=lambda r: (r["total"], -float(r.get("start") or 0)))
        if r["total"] >= 20:
            add("high_roll", [roller(r)], f"{r['total']} on a {r.get('check') or 'roll'}",
                float(r.get("start") or 0), [r.get("key")])
    runs = {}
    for r in sorted(own, key=lambda r: (order[str(r.get("session") or "")], float(r.get("start") or 0))):   # v2.84: one session after the other
        who = roller(r)
        cur, best_run = runs.get(who, (0, 0))
        cur = cur + 1 if r.get("outcome") == "pass" else (0 if r.get("outcome") == "fail" else cur)
        runs[who] = (cur, max(best_run, cur))
    if runs:
        top = max(b for _c, b in runs.values())
        if top >= 3:
            add("streak", sorted(w for w, (_c, b) in runs.items() if b == top), f"{top} passes in a row")
    best = _best(rolling, "rolls", 5)
    if best:
        add("busy", best[0], plural(best[1], "roll"))
    kinds = {}
    for r in own:
        if r.get("check"):
            kinds.setdefault(roller(r), set()).add(r["check"])
    if kinds:
        top = max(len(v) for v in kinds.values())
        if top >= 4:
            add("variety", sorted(w for w, v in kinds.items() if len(v) == top), f"{top} different kinds of roll")
    often("fails", "fail", {w: s.get("pass", 0) + s.get("fail", 0) for w, s in rolling.items()}, 3, lambda n: f"{n} rolls failed", lambda n, of: f"{n} of {of} rolls failed")
    for award, key, least, text in (("adv", "advantage", 2, "{} rolls with advantage"), ("tank", "damage_taken", 1, "{} damage taken"), ("dodger", "missed_by_dm", 2, "the DM missed {} times")):
        best = _best(rolling if award == "adv" else players, key, least)
        if best:
            add(award, best[0], text.format(best[1]))
    out.sort(key=lambda a: ORDER.index(a["award"]))
    return out


def spread(awards):
    """{who: number of awards} most first: to see at a glance whether one character took them all."""
    counts = {}
    for a in awards:
        for w in a["who"]:
            counts[w] = counts.get(w, 0) + 1
    return sorted(counts.items(), key=lambda p: (-p[1], p[0]))


def coverage(rows):
    """(ticked, all) rows that could count: how much of the session the awards are worked out from."""
    real = [r for r in rows if r.get("kind") not in ("ignored", "cancelled")]
    return sum(1 for r in real if r.get("checked")), len(real)


def as_text(awards, dm_label="DM", fmt_time=None):
    """The awards as Markdown lines, for a session note."""
    lines = []
    for a in awards:
        who = ", ".join(dm_label if w == DM else w for w in a["who"])
        when = f" ({fmt_time(a['start'])})" if fmt_time and a.get("start") is not None else ""
        lines.append(f"- **{a['title']}** ({a['name']}): {who}, {a['reason']}{when}")
    return "\n".join(lines)
