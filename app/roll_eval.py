"""How accurate is the roll finder? (v2.52) Qt-free.

Compares the roll finder's rows in a stretch of a session with a list of the rolls really made there (the
"answers": time, who, kind, total, pass / fail). The answers are kept locally (data\\roll_answers, never uploaded);
the rows are the roll finder's own rows with your choices applied (a row you marked Ignore or No roll is one you
rejected). Nothing is changed in any transcript or in the roll finder.

Every answer is found (matched), or missed. Every row is a match, a duplicate (another row already stands for the
same roll: one roll split into several rows), or not a roll. A matched row can still have the wrong person, kind,
total or pass / fail, or no pass / fail.
"""
D20_KINDS = {"initiative", "attack", "spell_attack", "skill", "save", "check", "death", "dm_attack", "unknown", "dc"}
DAMAGE_KINDS = {"damage", "dm_damage"}
NEAR = 5.0        # seconds between a row and the answer it stands for
DUPLICATE = 20.0  # a second row for the same roll within this many seconds is a duplicate
SAME_TOTAL = 60.0  # ... or with the same total within this many (a total said again: "You did 23 damage?")
DICE_BEFORE = 45.0  # ... or dice without a total said up to this long before the roll's total


def answer_family(kind):
    if kind == "healing":
        return "healing"   # v2.58
    if kind in DAMAGE_KINDS:
        return "damage"
    return "d20" if kind in D20_KINDS else "other"


def row_family(row):
    if row.get("kind") == "healing" or (row.get("check") or [None])[0] == "healing":
        return "healing"   # v2.58
    if row.get("kind") == "damage" or (row.get("check") or [None])[0] == "damage":
        return "damage"
    return "d20"


def row_total(row):
    r = row.get("result") or {}
    return r.get("total") if isinstance(r, dict) else None


def row_kind(row):
    """The kind the row shows, in the answers' words."""
    check = (row.get("check") or [None])[0]
    if check == "dm_attack":
        return "dm_damage" if row.get("kind") == "damage" else "dm_attack"
    if row_family(row) == "damage":
        return "damage"
    return check or "unknown"


FOLDED_KINDS = ("attack", "spell_attack", "unknown", "dm_attack", "damage")   # v2.53: as RollFinderDialog._grouped


def _event_start(row):
    ev = row.get("event") or {}
    return row.get("event_start", ev.get("start"))


def _event_kind(row):
    ev = row.get("event") or {}
    return (row.get("event_check") or ev.get("check") or [None])[0]


def folded(rows):
    """v2.53: ids of the rows the roll finder shows folded under their roll's first row ("▸ n more rows")."""
    first, out = {}, set()
    for r in rows:
        if r.get("type") != "roll":
            continue
        st = _event_start(r)
        if st not in first:
            first[st] = id(r)
        elif _event_kind(r) in FOLDED_KINDS:
            out.add(id(r))
    keys = {r.get("key") for r in rows if r.get("type") == "roll"}
    for r in rows:   # v2.55: folded as the same roll found again (RollFinderDialog: roll_finder.repeat_rows)
        if r.get("type") == "roll" and r.get("fold_under") and r["fold_under"] in keys:
            out.add(id(r))
    return out


def _tops(rows):
    """v2.55: {id(row): key of the shown row it is folded under (its own key when shown)} as the roll finder groups
    them: by roll (FOLDED_KINDS) and by fold_under (repeat_rows), one level."""
    by_key = {r.get("key"): r for r in rows if r.get("type") == "roll"}
    first = {}
    for r in rows:
        if r.get("type") == "roll":
            first.setdefault(_event_start(r), r)
    def up(r):
        if r.get("fold_under") and r["fold_under"] in by_key:
            return by_key[r["fold_under"]]
        f = first.get(_event_start(r))
        return f if f is not None and f is not r and _event_kind(r) in FOLDED_KINDS else None
    out = {}
    for r in rows:
        if r.get("type") != "roll":
            continue
        top, seen = r, set()
        while True:
            nxt = up(top)
            if nxt is None or id(nxt) in seen:
                break
            seen.add(id(top)); top = nxt
        out[id(r)] = top.get("key")
    return out


def rejected(row):
    return row.get("outcome") in ("ignore", "none")


def _times(answer):
    return [answer["t"]] + list(answer.get("also") or [])


def _distance(row, answer):
    return min(abs(float(row.get("start") or 0) - t) for t in _times(answer))


def _first(name):
    return str(name or "").casefold().split(" ")[0]


def _same_person(row, who, characters=None):
    """characters: {player: character}. None when the answer does not say who (not scored)."""
    if not who or who in ("?", "DM"):
        return None
    wanted = {_first(who), _first((characters or {}).get(who))} - {""}
    return bool(wanted & ({_first(row.get("player")), _first(row.get("character"))} - {""}))


def _twin(row, pool, used):
    """The matched row this one repeats (one roll split into several rows), or None."""
    t, total = float(row.get("start") or 0), row_total(row)
    for rj in used:
        other = pool[rj]
        if row_family(other) != row_family(row):
            continue
        dt = float(other.get("start") or 0) - t
        if (abs(dt) <= DUPLICATE or (total is not None and total == row_total(other) and abs(dt) <= SAME_TOTAL)
                or (total is None and row_family(row) == "damage" and 0 <= dt <= DICE_BEFORE)):
            return other
    return None


def score(answers, rows, start, end, characters=None):
    """answers: [{t, also, who, kind, total, outcome, nat, check}] (kind 'npc' is listed only). rows: the roll
    finder's rows ({type, start, kind, check, result{total}, player, character, outcome}).
    -> {"counts": {class: n}, "by_kind": {kind: {found, missed}}, "items": [(class, time, text)]}."""
    inside = [a for a in answers if start <= a["t"] <= end]
    real = [a for a in inside if a["kind"] != "npc"]
    npc = [a for a in inside if a["kind"] == "npc"]
    pool = [r for r in rows if r.get("type") == "roll" and start - 2 <= float(r.get("start") or 0) <= end + 2]
    used, matched = set(), {}
    # best pairs first: same family, then same total, then nearest
    pairs = []
    for ai, a in enumerate(real):
        for ri, r in enumerate(pool):
            if rejected(r) or answer_family(a["kind"]) != row_family(r):
                continue
            d = _distance(r, a)
            if d > NEAR:
                continue
            same_total = a.get("total") is not None and row_total(r) == a["total"]
            nat = a.get("nat") and (r.get("result") or {}).get("nat") == a["nat"]
            pairs.append((0 if (same_total or nat) else 1, d, ai, ri))
    for _pri, _d, ai, ri in sorted(pairs):
        if ai in matched or ri in used:
            continue
        matched[ai] = ri; used.add(ri)

    counts = {k: 0 for k in ("answers", "found", "missed", "rows", "rows shown", "folded under their roll", "shown for a roll found under it", "duplicate",
                             "NPC roll", "ask, no number said",
                             "damage piece read as a d20 roll", "not a roll", "not a roll (you rejected)",
                             "wrong who", "wrong kind", "kind not known", "wrong total", "pass/fail wrong",
                             "pass/fail missing", "target wrong", "target missing", "result wrong", "result missing")}
    by_kind, items = {}, []
    hidden = folded(pool)
    counts["answers"] = len(real); counts["rows"] = len(pool); counts["rows shown"] = len(pool) - len(hidden)
    for ai, a in enumerate(real):
        k = by_kind.setdefault(a["kind"], {"found": 0, "missed": 0})
        label = f"{a['who']} {a['kind']} {a.get('total') if a.get('total') is not None else ''}".strip()
        if ai not in matched:
            counts["missed"] += 1; k["missed"] += 1
            items.append(("missed", a["t"], label + (f" ({a['note']})" if a.get("note") else "")))
            continue
        counts["found"] += 1; k["found"] += 1
        r = pool[matched[ai]]
        if _same_person(r, a["who"], characters) is False:
            counts["wrong who"] += 1
            items.append(("wrong who", a["t"], f"{label}: row says {r.get('player') or r.get('character') or 'nobody'}"))
        if a["kind"] in D20_KINDS and row_kind(r) != a["kind"]:
            cls = "kind not known" if row_kind(r) in ("unknown", "dc") else "wrong kind"
            counts[cls] += 1
            items.append((cls, a["t"], f"{label}: row says {row_kind(r)}"))
        if a.get("total") is not None and row_total(r) is not None and row_total(r) != a["total"]:
            counts["wrong total"] += 1
            items.append(("wrong total", a["t"], f"{label}: row says {row_total(r)}"))
        for field, row_field, name in (("target", "vs", "target"), ("effect", "effect", "result")):
            want = a.get(field)
            if not want:
                continue
            got = r.get(row_field) or ""
            if not got:
                counts[f"{name} missing"] += 1
                items.append((f"{name} missing", a["t"], f"{label}: should be {want}"))
            elif _first(got) != _first(want):
                counts[f"{name} wrong"] += 1
                items.append((f"{name} wrong", a["t"], f"{label}: row says {got}, should be {want}"))
        if a.get("outcome") in ("pass", "fail"):
            if not r.get("outcome"):
                counts["pass/fail missing"] += 1
                items.append(("pass/fail missing", a["t"], f"{label}: should be {a['outcome']}"))
            elif r.get("outcome") != a["outcome"]:
                counts["pass/fail wrong"] += 1
                items.append(("pass/fail wrong", a["t"], f"{label}: row says {r.get('outcome')}, should be {a['outcome']}"))
    tops = _tops(pool)   # v2.55: a shown row whose own number is folded under it stands for that roll
    matched_tops = {tops.get(id(pool[ri])) for ri in used}
    for ri, r in enumerate(pool):
        if ri in used:
            continue
        t = float(r.get("start") or 0)
        if id(r) not in hidden and r.get("key") and r["key"] in matched_tops and not rejected(r):
            counts["shown for a roll found under it"] += 1
            continue
        text = f"{row_kind(r)} {row_total(r) if row_total(r) is not None else ''} said '{str((r.get('result') or {}).get('said') or '')[:30]}'"
        if id(r) in hidden and not rejected(r):
            counts["folded under their roll"] += 1
            items.append(("folded under their roll", t, text)); continue
        if rejected(r):
            counts["not a roll (you rejected)"] += 1
            items.append(("not a roll (you rejected)", t, text)); continue
        twin = _twin(r, pool, used)
        damage_answer = next((a for ai, a in enumerate(real) if ai in matched and answer_family(a["kind"]) == "damage"
                              and 0 <= a["t"] - t <= DICE_BEFORE), None)
        if any(_distance(r, a) <= NEAR for a in npc):
            counts["NPC roll"] += 1
            items.append(("NPC roll", t, text))
        elif not (r.get("result") or {}).get("said") and row_total(r) is None:
            counts["ask, no number said"] += 1
            items.append(("ask, no number said", t, text))
        elif (row_family(r) == "d20" and damage_answer is not None
              and (twin is None or row_total(twin) != row_total(r))):
            counts["damage piece read as a d20 roll"] += 1
            items.append(("damage piece read as a d20 roll", t, text + f" (part of the damage at {damage_answer['t']:.0f} s)"))
        elif twin is not None:
            counts["duplicate"] += 1
            items.append(("duplicate", t, text + f" (same roll as the row at {float(twin.get('start') or 0):.0f} s)"))
        else:
            counts["not a roll"] += 1
            items.append(("not a roll", t, text))
    items.sort(key=lambda x: x[1])
    return {"counts": counts, "by_kind": by_kind, "items": items}


def fmt(seconds):
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


# ---------- v2.54: rolls you ticked Checked in the roll finder become answers ----------------------------------------
def _answer_kind(row):
    """The answers' kind for a roll finder row (check is the row's (kind, what))."""
    check = tuple(row.get("check") or (None, None))
    if check[0] == "dm_attack":
        return "dm_damage" if row.get("kind") == "damage" else "dm_attack"
    if row.get("kind") == "damage" or check[0] == "damage":
        return "damage"
    return check[0] or "unknown"


def _who(row):
    return row.get("player") or row.get("character") or "?"


def stretches(rows):
    """[[start, end]] of the runs of rows you ticked Checked with no unticked row between them (rows in time order).
    Only inside these is every roll known, so only there can a row with no answer be counted as "not a roll"."""
    out, run = [], []
    for x in sorted(rows, key=lambda y: float(y.get("start") or 0)):
        if x.get("checked"):
            run.append(float(x.get("start") or 0))
        elif run:
            out.append([run[0] - 1.0, run[-1] + 1.0]); run = []
    if run:
        out.append([run[0] - 1.0, run[-1] + 1.0])
    return out


def answers_from_checked(rows, run_id="", name=""):
    """rows: the roll finder's rows ({type, key, start, kind, check, result, player, character, outcome, adv, vs,
    effect, event_start, checked}). The rows you ticked Checked, as an answers file for score(): one answer per roll
    (a damage roll's dice, its total and the total said again are one answer, with the last total, as the session
    stats count it), rows you marked No roll or Ignore listed apart as not rolls. A row with no number said counts
    only when you set its Pass / fail (the roll was made, the number not heard). Damage-taken lines are left out
    (score() compares roll rows only)."""
    done = [x for x in rows if x.get("checked") and x.get("type") == "roll"]
    rolls, not_rolls, damage = [], [], {}
    for x in sorted(done, key=lambda y: float(y.get("start") or 0)):
        r = x.get("result") or {}
        t = round(float(x.get("start") or 0), 1)
        if x.get("repeat") and not rejected(x):
            continue   # v2.55: the same roll, counted on another row
        if rejected(x):
            not_rolls.append({"t": t, "said": str(r.get("text") or r.get("said") or "")[:80], "why": x.get("outcome")})
            if x.get("reason"):
                not_rolls[-1]["reason"] = x["reason"]   # v2.56: why (right-click → Why is it not counted?)
            continue
        kind = _answer_kind(x)
        total = r.get("total") if isinstance(r, dict) else None
        if total is None and x.get("outcome") not in ("pass", "fail"):
            if answer_family(kind) != "damage":
                continue
        entry = {"t": t, "who": _who(x), "kind": kind, "total": total,
                 "outcome": x.get("outcome") if x.get("outcome") in ("pass", "fail") else None,
                 "nat": r.get("nat") if isinstance(r, dict) else None, "adv": x.get("adv") or "",
                 "note": "re-rolled" if x.get("reroll") else "", "check": True, "also": [], "target": x.get("vs") or "", "effect": x.get("effect") or ""}
        if answer_family(kind) == "damage":
            group = (x.get("event_start", (x.get("event") or {}).get("start")), _who(x))
            if group in damage:
                d = damage[group]
                if total is not None:   # the later total stands; the earlier line is another time it was said
                    d["also"].append(d["t"]); d.update(t=t, total=total)
                else:
                    d["also"].append(t)
                for f in ("target", "effect"):
                    d[f] = d[f] or entry[f]
                continue
            damage[group] = entry
        rolls.append(entry)
    for d in rolls:
        d["also"] = sorted(set(d["also"]) - {d["t"]})
    rolls = [d for d in rolls if not (answer_family(d["kind"]) == "damage" and d["total"] is None)]
    spans = stretches([x for x in rows if x.get("type") == "roll"])
    return {"run": run_id, "name": name, "drafted_by": "roll finder: rows ticked Checked (heard and checked by you)",
            "checked": True, "start": spans[0][0] if spans else None, "end": spans[-1][1] if spans else None,
            "stretches": spans, "rolls": rolls, "not_rolls": not_rolls}


def score_stretches(answers, rows, characters=None):
    """score() over each checked stretch of an answers file, added together (same shape as score())."""
    total = None
    for a, b in answers.get("stretches") or ([[answers["start"], answers["end"]]] if answers.get("start") is not None else []):
        part = score(answers.get("rolls") or [], rows, a, b, characters)
        if total is None:
            total = part; continue
        for k, v in part["counts"].items():
            total["counts"][k] = total["counts"].get(k, 0) + v
        for k, v in part["by_kind"].items():
            slot = total["by_kind"].setdefault(k, {"found": 0, "missed": 0})
            slot["found"] += v["found"]; slot["missed"] += v["missed"]
        total["items"] += part["items"]
    return total or {"counts": {}, "by_kind": {}, "items": []}
