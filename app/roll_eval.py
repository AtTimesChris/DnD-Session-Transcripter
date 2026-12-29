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
    if row.get("kind") == "other" or (row.get("check") or [None])[0] in ("loot", "other", "passive"):
        return "other"   # v2.63: loot, a type of your own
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


def score(answers, rows, start, end, characters=None, heard=()):
    """answers: [{t, also, who, kind, total, outcome, nat, check}] (kind 'npc' is listed only). rows: the roll
    finder's rows ({type, start, kind, check, result{total}, player, character, outcome}).
    heard (v2.136): stretches [[start, end]] that count nothing here; answers and rows there are still matched, so their neighbours are judged as before.
    -> {"counts": {class: n}, "by_kind": {kind: {found, missed}}, "items": [(class, time, text)]}."""
    skip = lambda t: any(a - 2 <= t <= b + 2 for a, b in heard)
    inside = [a for a in answers if start <= a["t"] <= end]
    real = [a for a in inside if a["kind"] != "npc"]
    npc = [a for a in inside if a["kind"] == "npc"]
    pool = [r for r in rows if r.get("type") == "roll" and start - NEAR <= float(r.get("start") or 0) <= end + NEAR]
    inside_it = lambda r: start - 2 <= float(r.get("start") or 0) <= end + 2 and not skip(float(r.get("start") or 0))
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
    # v2.86: a checked stretch can be 2 seconds long and a row starts at its ask, 3 seconds before: such a row can be the answer's,
    # but outside the stretch nothing was checked, so it never counts as "not a roll"
    away = {matched[ai] for ai, a in enumerate(real) if ai in matched and skip(a["t"])}
    counted = [r for ri, r in enumerate(pool) if (ri in used and ri not in away) or inside_it(r)]
    counts["answers"] = sum(not skip(a["t"]) for a in real); counts["rows"] = len(counted); counts["rows shown"] = sum(id(r) not in hidden for r in counted)
    for ai, a in enumerate(real):
        if skip(a["t"]):
            continue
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
        if ri in used or not inside_it(r):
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


HEARD_ON = 120.0   # v2.121: as roll_walk.RUNS_ON: between rows further apart nobody listened, so nothing is known there


def stretches(rows):
    """[[start, end]] of the runs of rows you ticked Checked with no unticked row between them (rows in time order), and not more than HEARD_ON apart.
    Only inside these is every roll known, so only there can a row with no answer be counted as "not a roll"."""
    out, run = [], []
    for x in sorted(rows, key=lambda y: float(y.get("start") or 0)):
        if x.get("checked"):
            if run and float(x.get("start") or 0) - run[-1] > HEARD_ON:
                out.append([run[0] - 1.0, run[-1] + 1.0]); run = []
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
        part = score(answers.get("rolls") or [], rows, a, b, characters, answers.get("heard") or ())
        if total is None:
            total = part; continue
        for k, v in part["counts"].items():
            total["counts"][k] = total["counts"].get(k, 0) + v
        for k, v in part["by_kind"].items():
            slot = total["by_kind"].setdefault(k, {"found": 0, "missed": 0})
            slot["found"] += v["found"]; slot["missed"] += v["missed"]
        total["items"] += part["items"]
    return total or {"counts": {}, "by_kind": {}, "items": []}


def not_heard_yet(answers, checked):
    """v2.136: a list made from the transcript text alone ("checked": false) counts only where you have not listened: the stretches you ticked Checked in the
    same transcript (checked: that answers file) are taken out of it. -> the answers with those stretches as "heard" (see score), or None when nothing is left."""
    if answers.get("checked") or answers.get("start") is None or not checked or checked.get("use") is False:
        return answers
    start, end = float(answers["start"]), float(answers["end"]); left, heard = [[start, end]], []
    for a, b in checked.get("stretches") or []:
        if b > start and a < end:
            heard.append([a, b])
        left = [part for x, y in left for part in ([[x, y]] if b <= x or a >= y else [[x, a], [b, y]]) if part[1] - part[0] > 2 * NEAR]
    return dict(answers, heard=heard) if left else None


def finder_rows(rows):
    """v2.63: the rows the roll finder found itself: a roll you added (Add roll window) is left out, as it is one of
    the answers, not something found."""
    return [x for x in rows if x.get("type") in ("roll", "taken") and not (x.get("event") or {}).get("added_key")]


# ---- v2.62: one command to score every answers file (#44) ---------------------------------------------------------
def score_all(code_dir=".", db_path="data/localsessionkeeper.sqlite3", answers_dir="data/roll_answers", items=False, out=print):
    """Score the roll finder against every answers file (and the checked ones). Opens each transcript version in the
    real roll finder, off-screen, on a COPY of the database (the real one is never written). -> {file: counts}."""
    import glob, os, shutil, sys, tempfile, json
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if code_dir not in sys.path:
        sys.path.insert(0, code_dir)
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app.database import Database
    import app.transcript_editor as te
    tmp = tempfile.mkdtemp(prefix="lsk_score_")
    copy = os.path.join(tmp, "db.sqlite3")
    shutil.copy(db_path, copy)
    db = Database(copy)
    files = sorted(glob.glob(os.path.join(answers_dir, "*.json"))) + sorted(glob.glob(os.path.join(answers_dir, "checked", "*.json")))
    results, total, kinds = {}, {}, {}
    for f in files:
        try:
            answers = json.load(open(f, encoding="utf-8"))
        except Exception as exc:
            out(f"{os.path.basename(f)}: not read ({exc})"); continue
        if answers.get("use") is False:   # v2.77 (N52): you said No to scoring this session's ticked rows
            out(f"{answers.get('name') or os.path.basename(f)}: ticked rows not used for the score (your choice)"); continue
        if not answers.get("checked"):
            yours = os.path.join(answers_dir, "checked", f"{answers.get('run')}.json")
            try:
                answers = not_heard_yet(answers, json.load(open(yours, encoding="utf-8")) if os.path.exists(yours) else None)
            except (ValueError, OSError):
                pass   # your ticks cannot be read: the list counts whole, as before
            if answers is None:
                out(f"{os.path.basename(f)}: you have checked all of it, so only your own ticks count"); continue
        row = db.conn.execute("select t.*, rec.campaign_id cid from transcript_runs t join recordings rec on rec.id=t.recording_id "
                              "where t.id=?", (answers.get("run"),)).fetchone()
        if not row:
            out(f"{os.path.basename(f)}: its transcript version is not in the database"); continue
        run = dict(row)
        # v2.121: the finder alone: with your choices on its rows, every row you corrected was right (only in this copy)
        db.conn.execute("delete from roll_overrides where run_id=?", (run["id"],)); db.conn.commit()
        ed = te.TranscriptEditor(run, None, None, [], [], {}, os.path.join(tmp, "b"), None, None, None, name_db=db, campaign_id=run["cid"])
        ed.roll_finder()
        d = getattr(ed, "_roll_finder", None)
        if d is None:
            out(f"{os.path.basename(f)}: no rolls found"); ed._discard_unsaved = True; ed.reject(); continue
        # the answers name players ("Robin"); rows name characters: Players and characters, then the speaker map, link them
        characters = {p: c for p, c in (db.player_characters(run["cid"], run["recording_id"]) or {}).items() if p and c}
        for k, m in (getattr(ed, "speaker_map", {}) or {}).items():
            if isinstance(m, dict) and (m.get("player") or "").strip() and (m.get("character") or "").strip():
                characters.setdefault(m["player"].strip(), m["character"].strip())
        # v2.63: rolls you added are answers (ticked ✓), never something the finder found
        res = score_stretches(answers, finder_rows(d.all_rows), characters)
        c = res["counts"]
        results[os.path.basename(f)] = c
        for k, v in res.get("by_kind", {}).items():   # v2.75.1: found and missed per kind of roll
            slot = kinds.setdefault(k, {"found": 0, "missed": 0})
            slot["found"] += v["found"]; slot["missed"] += v["missed"]
        for k, v in c.items():
            total[k] = total.get(k, 0) + v
        name = answers.get("name") or os.path.basename(f)
        out(f"{name[:30]:30} found {c.get('found', 0)}/{c.get('answers', 0)} | missed {c.get('missed', 0)} | not a roll {c.get('not a roll', 0)}"
            f" | wrong who {c.get('wrong who', 0)} | wrong kind {c.get('wrong kind', 0)} | wrong total {c.get('wrong total', 0)}"
            f" | pass/fail wrong {c.get('pass/fail wrong', 0)}")
        if items:
            for it in res["items"]:
                if it[0] != "match":
                    out(f"    {it[0]} | {fmt(it[1])} | {it[2]}")
        d.close(); ed._discard_unsaved = True; ed.reject()
    out(f"{'TOTAL':30} found {total.get('found', 0)}/{total.get('answers', 0)} | missed {total.get('missed', 0)} | not a roll "
        f"{total.get('not a roll', 0)} | wrong who {total.get('wrong who', 0)} | wrong kind {total.get('wrong kind', 0)} | wrong total "
        f"{total.get('wrong total', 0)} | pass/fail wrong {total.get('pass/fail wrong', 0)}")
    for line in kind_lines(kinds):
        out(line)
    results["TOTAL"] = total
    shutil.rmtree(tmp, ignore_errors=True)
    return results


def kind_lines(kinds):
    """v2.75.1: ["By kind (found/answers, lowest share first):", "  save          3/6  50%", ...]."""
    rows = [(k, v["found"], v["found"] + v["missed"]) for k, v in (kinds or {}).items() if v["found"] + v["missed"]]
    if not rows:
        return []
    rows.sort(key=lambda r: (r[1] / r[2], r[0]))
    return ["By kind (found/answers, lowest share first):"] + [f"  {k:14} {f}/{n}  {round(100 * f / n)}%" for k, f, n in rows]


def worse_than(saved, now):
    """v2.74: True when a smaller share of the rolls is found than in the saved counts (the check RUN_TESTS.bat makes)."""
    a, b = ((r.get("TOTAL") or {}) for r in (saved, now))
    if a.get("answers") and b.get("answers"):   # v2.136: the share, as there are more or fewer answers when you tick rolls
        return b.get("found", 0) * a["answers"] < a.get("found", 0) * b["answers"]
    return int(b.get("found", 0)) < int(a.get("found", 0))


def history(folder):
    """v2.82 (N125): the saved counts side by side, oldest first (by file time): [(name, answers, found, not a roll, wrong who,
    wrong kind)]. Reads only."""
    import glob, json, os
    out = []
    for path in sorted(glob.glob(os.path.join(folder, "*.json")), key=os.path.getmtime):
        try:
            t = (json.load(open(path, encoding="utf-8")) or {}).get("TOTAL") or {}
        except (OSError, ValueError):
            continue
        out.append((os.path.splitext(os.path.basename(path))[0], int(t.get("answers", 0)), int(t.get("found", 0)),
                    int(t.get("not a roll", 0)), int(t.get("wrong who", 0)), int(t.get("wrong kind", 0))))
    return out


def history_text(rows):
    if not rows:
        return "No saved counts yet: run with --save NAME."
    lines = [f"{'saved as':14} {'found':>9} {'not a roll':>11} {'wrong who':>10} {'wrong kind':>11}"]
    for name, answers, found, notroll, who, kind in rows:
        share = f"{found}/{answers}"
        lines.append(f"{name[:14]:14} {share:>9} {notroll:>11} {who:>10} {kind:>11}")
    return "\n".join(lines)


def _main(argv=None):
    """python -m app.roll_eval [--items] [--save NAME] [--compare NAME] [--db PATH] [--answers DIR]
    --save keeps the counts in data/roll_answers/scores/NAME.json; --compare shows what changed since a saved NAME."""
    import argparse, json, os
    p = argparse.ArgumentParser(prog="python -m app.roll_eval", description="Score the roll finder against the answer files.")
    p.add_argument("--items", action="store_true", help="list every answer missed and every row that is wrong")
    p.add_argument("--save", help="save the counts under this name")
    p.add_argument("--history", action="store_true", help="the saved counts side by side, oldest first (no scoring)")
    p.add_argument("--compare", help="compare with counts saved under this name")
    p.add_argument("--check", help="like --compare, and exit with 1 when fewer rolls are found than in the saved counts (RUN_TESTS.bat)")
    p.add_argument("--db", default="data/localsessionkeeper.sqlite3")
    p.add_argument("--answers", default="data/roll_answers")
    a = p.parse_args(argv)
    if a.history:   # v2.82 (N125)
        print(history_text(history(os.path.join(a.answers, "scores"))))
        return
    res = score_all(".", a.db, a.answers, items=a.items)
    folder = os.path.join(a.answers, "scores")
    worse = False
    if a.check:   # v2.74
        a.compare = a.check
        try:
            saved = json.load(open(os.path.join(folder, a.check + ".json"), encoding="utf-8"))
            worse = worse_than(saved, res)
        except OSError:
            print(f"\nNo saved counts called '{a.check}' yet: run with --save {a.check} once.")
            a.compare = None
    if a.compare:
        old = json.load(open(os.path.join(folder, a.compare + ".json"), encoding="utf-8"))
        print(f"\nChanges since '{a.compare}':")
        same = True
        for f in sorted(set(old) | set(res)):
            for k in sorted(set(old.get(f, {})) | set(res.get(f, {}))):
                o, n = old.get(f, {}).get(k, 0), res.get(f, {}).get(k, 0)
                if o != n:
                    same = False
                    print(f"  {f[:30]:30} {k}: {o} -> {n}")
        if same:
            print("  no change")
    if a.save:
        os.makedirs(folder, exist_ok=True)
        json.dump(res, open(os.path.join(folder, a.save + ".json"), "w", encoding="utf-8"), indent=1)
        print(f"\nSaved as '{a.save}' ({folder}).")
    if a.check and a.compare:
        print("\nRoll finder score: " + ("WORSE than the saved counts (fewer rolls found)." if worse else "not worse than the saved counts."))
    if worse:
        raise SystemExit(1)


if __name__ == "__main__":
    _main()
