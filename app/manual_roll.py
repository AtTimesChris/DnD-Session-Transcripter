"""Manual rolls (v2.63, Qt-free): a roll you add yourself with everything that goes with it.

A roll you add is kept as one choice ("added|n" -> JSON) and turned here into the same kind of event the roll finder
finds, so it becomes a folder like the finder's own: the line it was asked for on, what it was for, the roll, the
damage, the line naming the target, what came of it. What you set (Who, Adv / Dis, Pass / fail, Target, Result, the
weapon used) becomes the row's choices; anything you change later in the roll finder wins over them.

- manual_check(label): the check a type name stands for (the finder's own names, DM attack, Healing, Loot, or a type
  of your own: ("other", name)).
- family(check): which fields the window shows for it.
- assign_selected(ids): lines selected in the editor, in time order, given to Asked / Roll / Damage / Result.
- event_from_manual(a, key, segments): the event for the roll finder.
- presets(a): the choices it sets, for the roll's first row, its last row and the other side's rows.
"""
import re

from .roll_finder import check_choices, check_from_label

BASE_TYPES = ["Attack roll", "Spell attack", "DM attack", "Damage", "Healing", "Loot", "Initiative", "Saving throw",
              "Concentration save", "Death save"]
CONCENTRATION = "Concentration save"   # v2.65: a CON save whose DC comes from the damage taken
EXTRA_DAMAGE = ["Sneak Attack", "Divine Smite", "Hunter's Mark", "Hex", "Booming Blade", "Green-Flame Blade",
                "Great Weapon Master", "Colossus Slayer", "Favored Foe"]   # v2.65: offered in the Attack box
PASSIVE = ["Passive Perception", "Passive Insight", "Passive Investigation"]   # v2.63.1: a score, no die
DICE = [4, 6, 8, 10, 12, 20, 100]


def type_names(custom=()):
    """Every type offered in the window, the most used first, then the finder's checks, then your own types."""
    out = list(BASE_TYPES)
    for label, _c in check_choices():
        if label not in out:
            out.append(label)
    out += [p for p in PASSIVE if p not in out]
    for c in custom or ():
        c = str(c or "").strip()
        if c and c not in out:
            out.append(c)
    return out


def manual_check(label):
    label = str(label or "").strip()
    if label == "DM attack":
        return ("dm_attack", None)
    if label == "Healing":
        return ("healing", None)
    if label.casefold().startswith("passive "):
        return ("passive", label[8:].strip().title())
    if label == CONCENTRATION:
        return ("save", "CON")
    return check_from_label(label) or (("other", label) if label else ("unknown", None))


def family(check):
    """attack / dm_attack / damage / healing / loot / other / passive / save / death / initiative / check"""
    kind = (check or ("unknown", None))[0]
    if kind in ("attack", "spell_attack", "unknown"):
        return "attack"
    if kind in ("dm_attack", "damage", "healing", "loot", "other", "passive", "save", "death", "initiative"):
        return kind   # v2.65: save, death and initiative have fields of their own
    return "check"


def concentration_dc(damage):
    """v2.65: the DC of a concentration save: 10 or half the damage taken, whichever is higher (5.5e: at most 30)."""
    if damage is None:
        return None
    return min(30, max(10, int(damage) // 2))


_FOUND = re.compile(r"\b(?:you (?:also )?(?:find|found|get|got|see|discover|pull out|uncover)|there(?:'s| is| are| was| were)|"
                    r"inside (?:is|are|there's|you find)|it contains|contains|you're holding|you now have)\s+(?P<what>.+)", re.I)


def found_from_line(text):
    """v2.65: what was found, from the line that says it ("You find 30 gold and a silver ring." -> "30 gold and a silver
    ring"); the whole line when nothing like "you find" is said (you delete what is not the item)."""
    text = str(text or "").strip()
    m = _FOUND.search(text)
    if not m:
        return text
    what = re.split(r"(?<=[.!?])\s", m.group("what").strip())[0]
    return what.rstrip(".!? ").strip() or text


def initiative_order(entries):
    """v2.65: [{name, total}] -> the same, highest first (ties keep the order typed), blanks dropped."""
    rows = [dict(e) for e in entries or [] if str(e.get("name") or "").strip() and e.get("total") is not None]
    return sorted(rows, key=lambda e: -int(e["total"]))


def assign_selected(ids):
    """ids: the edit ids of the lines selected in the editor, in time order -> {slot: id}. One line is the roll; two are
    the ask and the roll; three add what came of it; four and more put the damage in between."""
    ids = [i for i in ids or [] if i]
    n = len(ids)
    if n == 0:
        return {}
    if n == 1:
        return {"roll": ids[0]}
    if n == 2:
        return {"ask": ids[0], "roll": ids[1]}
    if n == 3:
        return {"ask": ids[0], "roll": ids[1], "result": ids[2]}
    if n == 4:
        return {"ask": ids[0], "roll": ids[1], "damage": [ids[2]], "result": ids[3]}
    return {"ask": ids[0], "roll": ids[1], "damage": ids[2:-1][:2], "result": ids[-1]}


def lines_near(segments, t, before=180.0, after=180.0):
    """The lines from `before` seconds before t to `after` seconds after, in time order (for the window's line lists)."""
    return sorted([s for s in segments if t - before <= float(s.get("start") or 0) <= t + after],
                  key=lambda s: float(s.get("start") or 0))


def chosen_line_ids(a, preselect=None):
    """v2.74: every line id a saved roll (or a selection) points at: its lines, damage lines, against and re-rolled."""
    out = []
    for v in list((a or {}).get("lines", {}).values()) + list((preselect or {}).values()):
        out += [x for x in (v if isinstance(v, (list, tuple)) else [v]) if x]
    for group in ("against", "rerolls"):
        out += [x.get("line") for x in (a or {}).get(group) or [] if isinstance(x, dict) and x.get("line")]
    return list(dict.fromkeys(out))


def lines_for_window(segments, t, chosen=(), before=180.0, after=180.0):
    """v2.74: lines_near, plus the lines already chosen for the roll however far away they are. A line more than three
    minutes from the roll (a death save asked for at 0:51 and answered at 0:55) was not in the window's lists, so it
    showed as "—" and was lost at the next OK."""
    near = lines_near(segments, t, before, after)
    have = {s.get("_edit_id") for s in near}
    want = set(chosen or ()) - have
    far = [s for s in segments if s.get("_edit_id") in want]
    return sorted(near + far, key=lambda s: float(s.get("start") or 0))


def _seg(segments, eid):
    return next((s for s in segments if eid and s.get("_edit_id") == eid), None) if eid else None


def _result(kind, total, seg, a, nat=None, extra=None):
    st = float(seg["start"]) + 0.3
    r = {"kind": kind, "die": nat, "bonus": None, "total": total, "nat": nat, "nat_dice": 1, "said": "added by you",
         "speaker": "", "edit_id": seg.get("_edit_id"), "start": st, "end": max(float(seg["end"]), st),
         "text": str(seg.get("text") or ""), "named": "" if a.get("check") == "DM attack" else a.get("who", ""),
         "about_other": False}
    if kind == "damage":
        r["dice"] = []
    r.update(extra or {})
    return r


def event_from_manual(a, key, segments):
    """a: the saved JSON of a roll you added (v2.46 rolls have only check / total / nat / who / note and their line).
    -> the event the roll finder builds its rows from."""
    lines = dict(a.get("lines") or {})
    anchor = {"_edit_id": a.get("edit_id"), "start": float(a.get("start") or 0), "end": float(a.get("end") or a.get("start") or 0),
              "text": a.get("text", ""), "speaker_id": ""}
    roll = _seg(segments, lines.get("roll") or a.get("edit_id")) or anchor
    ask = _seg(segments, lines.get("ask"))
    dmg = [s for s in (_seg(segments, i) for i in (lines.get("damage") or [])) if s is not None]
    res_line = _seg(segments, lines.get("result"))
    tgt_line = _seg(segments, lines.get("target"))
    check = manual_check(a.get("check"))
    fam = family(check)
    total, nat = a.get("total"), a.get("nat")
    results = []
    if fam == "healing" and a.get("temp"):   # v2.129: temporary hit points are no healing: shown, not counted as it
        if total is not None:
            results.append(_result("other", total, roll, a, extra={"temporary": True}))
    elif fam == "healing":
        if total is not None:
            # v2.73: an estimate (the amount was not said aloud) is marked, and counted apart from said healing
            results.append(_result("healing", total, roll, a, extra={"estimated": True} if a.get("estimated") else None))
    elif fam == "damage":
        if total is not None:
            results.append(_result("damage", damage_taken(a), dmg[-1] if dmg else roll, a))
    elif fam == "passive":   # v2.63.1: the passive score itself, no die
        if total is not None:
            results.append(_result("passive", total, roll, a))
    elif fam in ("loot", "other"):
        die = int(a.get("die") or (100 if fam == "loot" else 20))
        count = int(a.get("dice") or 1)
        one_d20 = die == 20 and count == 1   # several dice (loot tables: 2d6, 3d4…) are not a d20 roll for the stats
        if total is not None or nat:
            results.append(_result("d20" if one_d20 else "other", total, roll, a, nat=nat if one_d20 else None,
                                   extra={"die_size": die, "dice_count": count}))
    else:
        if total is not None or nat:
            results.append(_result("d20", total, roll, a, nat=nat))
        if a.get("damage") is not None and fam in ("attack", "dm_attack"):
            where = dmg[-1] if dmg else (res_line or roll)
            r = _result("damage", damage_taken(a), where, a)
            if where is roll or (results and r["start"] <= results[-1]["start"]):
                r["start"] = r["end"] = max(r["start"], results[-1]["start"] if results else r["start"]) + 0.05
            results.append(r)
    for x in a.get("rerolls") or []:   # v2.63.1: numbers re-rolled (Lucky, Halfling luck): kept apart, only a nat counts
        if x.get("total") is None and not x.get("nat"):
            continue
        s = _seg(segments, x.get("line")) or roll
        rr = _result("d20", x.get("total"), s, a, nat=x.get("nat"), extra={"rerolled": True})
        if s is roll:
            rr["start"] = rr["end"] = rr["start"] - 0.05
        results.append(rr)
    first = ask or roll
    all_lines = [s for s in [ask, _seg(segments, lines.get("intent")), roll, *dmg, tgt_line, res_line] if s is not None]
    words = " ".join(str(s.get("text") or "").strip() for s in all_lines)
    st = float(first["start"]) + 0.3
    against = []
    for n, x in enumerate(a.get("against") or []):
        if x.get("total") is None:
            continue
        s = _seg(segments, x.get("line")) or roll
        against.append({"total": x["total"], "nat": None, "dropped": None, "adv": x.get("adv") or "", "label": "",
                        "start": float(s["start"]), "end": float(s["end"]), "edit_id": s.get("_edit_id"),
                        "text": str(s.get("text") or ""), "speaker": ""})
    e = {"start": st, "end": max([st] + [float(s["end"]) for s in all_lines]), "edit_id": first.get("_edit_id"),
         "asked_by": (ask or {}).get("speaker_id", "") if ask else "", "check": check,
         "ask_text": str(first.get("text") or ""), "context": words or str(roll.get("text") or ""),
         "wide_context": words or str(roll.get("text") or ""), "adv_text": "", "results": results,
         "target": a.get("who", "") if fam == "dm_attack" else "", "target_sid": "",
         "ac_said": a.get("ac") or None, "unasked": ask is None, "added_key": key, "added_note": _note(a),
         "manual": True, "who_named": "" if fam == "dm_attack" else a.get("who", "")}
    if a.get("while_down") and fam == "dm_attack" and results and outcome_from_numbers(dict(a, outcome="")) != "fail" and a.get("outcome") != "fail":
        results[-1]["while_down"] = True   # v2.132: two failed death saves (death_saves)
    if a.get("goes_first"):
        e["goes_first"] = True
    if a.get("npc") and a.get("who"):   # v2.128: a creature's number, rolled by the DM
        e["npc"] = a["who"]
    if a.get("shield"):
        e["shield"] = {"speaker": "", "text": "set by you"}
    if a.get("cover") and fam == "dm_attack":   # v2.155
        e["cover"] = a["cover"]
    if fam == "death" and a.get("after") == "Stable":
        e["stable"] = True
    if against:
        e["against"] = against
        e["opposed"] = ", ".join(x.get("by") for x in a.get("against") or [] if x.get("by")) or "the other side"
    if res_line is not None:
        e["result_eid"] = res_line.get("_edit_id")
    leap = _seg(segments, lines.get("leap"))
    if leap is not None:   # v2.125
        e["leap_eid"] = leap.get("_edit_id")
    if tgt_line is not None:
        e["target_eid"] = tgt_line.get("_edit_id")
    if a.get("link_to") is not None:
        e["link_to"] = float(a["link_to"])
    return e


def _note(a):
    parts = [a.get("note") or ""]
    if a.get("found"):
        parts.append(f"found: {a['found']}")
    if a.get("dc"):
        parts.append(f"DC {a['dc']}")
    if a.get("check") == "Healing" and a.get("target"):
        parts.append(f"healed {a['target']}")
    if a.get("cause"):
        parts.append(f"caused by {a['cause']}")
    if a.get("why"):
        parts.append(a["why"])
    if a.get("note_auto"):   # the sentence says the rest already
        return "; ".join(p for p in ([a.get("note") or ""] + ([a["why"]] if a.get("why") else [])) if p)
    if a.get("extra_from"):
        parts.append(f"extra damage: {a['extra_from']}" + (f" {a['extra_damage']}" if a.get("extra_damage") is not None else ""))
    if a.get("order"):
        parts.append("initiative order: " + ", ".join(f"{e['name']} {e['total']}" for e in initiative_order(a["order"])))
    return "; ".join(p for p in parts if p)


def outcome_from_numbers(a):
    """Pass / fail from the numbers when you did not set it: the total against a DC or the other side's best roll.
    Ties: "if it meets it beats" (your table's rule)."""
    total = a.get("total")
    if a.get("check") == "Death save":   # v2.65: 10 or more passes; a natural 1 is two failures, a natural 20 is up with 1 HP
        if a.get("nat") == 20:
            return "pass"
        if a.get("nat") == 1:
            return "fail"
        return "" if total is None else ("pass" if total >= 10 else "fail")
    if manual_check(a.get("check"))[0] in ("attack", "spell_attack", "dm_attack"):   # v2.129: a natural 20 always hits, a natural 1 never does
        if a.get("nat") in (1, 20):
            return "pass" if a["nat"] == 20 else "fail"
        if total is not None and a.get("ac"):
            return "pass" if total >= int(a["ac"]) + (5 if a.get("shield") else 0) + COVER.get(a.get("cover") or "", 0) else "fail"
        return ""
    if total is None:
        return ""
    if a.get("check") == CONCENTRATION and not a.get("dc") and a.get("damage") is not None:
        return "pass" if total >= concentration_dc(a["damage"]) else "fail"
    if a.get("dc"):
        return "pass" if total >= int(a["dc"]) else "fail"
    theirs = [x["total"] for x in a.get("against") or [] if x.get("total") is not None]
    if theirs:
        return "pass" if total >= max(theirs) else "fail"
    return ""


def presets(a):
    """-> {"first": {field: value}, "last": {field: value}, "against": [{field: value}]}: the choices a roll you added
    sets (the roll finder's own fields: outcome, adv, target, effect, used, intent, checked)."""
    first, last = {}, {}
    outcome = a.get("outcome") or outcome_from_numbers(a)
    if outcome:
        first["outcome"] = outcome
    if a.get("adv"):
        first["adv"] = a["adv"]
    if a.get("target"):
        first["target"] = a["target"]
    if a.get("used"):
        first["used"] = a["used"]
    intent = (a.get("lines") or {}).get("intent")
    if intent:
        first["intent"] = intent
    effect = a.get("effect") or ("died" if family(manual_check(a.get("check"))) == "death" and a.get("after") == "Died" else "")   # v2.155: it reached only the note
    if effect:
        last["effect"] = effect
    tick = bool(a.get("checked", True))   # v2.63.1: the whole folder is ticked (its row and every row in it)
    if tick:
        first["checked"] = "1"
        last["checked"] = "1"
    against = [{k: v for k, v in (("target", x.get("by")), ("adv", x.get("adv"))) if v}
               for x in a.get("against") or [] if x.get("total") is not None]
    return {"first": first, "last": last, "against": against, "tick_all": tick}


def _n(v):
    return "" if v is None else str(v)


TAKEN_AS = {"half": "halved by resistance", "double": "doubled by vulnerability", "none": "none of it taken: immune"}


def damage_taken(a):
    """v2.132: the damage that counts: the number said, or worked out from it when you say it was said before resistance, vulnerability or immunity."""
    n = a.get("damage") if family(manual_check(a.get("check"))) != "damage" else a.get("total")
    how = a.get("taken_as")
    return n if n is None or how not in TAKEN_AS else n // 2 if how == "half" else n * 2 if how == "double" else 0


def compose_note(a):
    """v2.63.1: the roll's details in one sentence for the Note ("Mira attacks Grik the Goblin with a Rapier: 19 to hit,
    hits, 7 damage; Grik the Goblin is killed")."""
    fam = family(manual_check(a.get("check")))
    who, tgt, tot = a.get("who") or "someone", a.get("target") or "", a.get("total")
    hit = {"pass": "hits", "fail": "misses"}.get(a.get("outcome") or outcome_from_numbers(a), "")
    eff = {"hurt": "is hurt", "killed": "is killed", "down": "goes down", "died": "dies"}.get(a.get("effect") or "", "")
    parts = []
    nat = {20: "a natural 20", 1: "a natural 1"}.get(a.get("nat"), "")
    if hit == "hits" and fam in ("attack", "dm_attack") and (a.get("crit") or a.get("nat") == 20):
        hit = "a critical hit"
    adv = {"adv": "with advantage", "dis": "with disadvantage", "both": "with advantage and disadvantage, so straight"}.get(a.get("adv") or "", "")
    if adv and a.get("other_die") is not None:
        adv += f" (the other die {a['other_die']})"
    dmg_type = f"{a['damage_type'].lower()} " if a.get("damage_type") else ""
    taken = f", {TAKEN_AS[a['taken_as']]}" + (f" to {damage_taken(a)}" if a["taken_as"] != "none" else "") if a.get("taken_as") in TAKEN_AS and damage_taken(a) is not None else ""
    after = str(a.get("after") or "").strip()
    extra = (f" (with {a['extra_from']}" + (f" {a['extra_damage']}" if a.get("extra_damage") is not None else "") + ")"
             if a.get("extra_from") else "")
    if fam == "attack":
        parts.append(f"{who} attacks" + (f" {tgt}" if tgt else "") + (f" with {a['used']}" if a.get("used") else "")
                     + (f" {adv}" if adv else ""))
        detail = ", ".join(p for p in ((f"{tot} to hit" if tot is not None else nat), hit,
                                       (f"{a['damage']} {dmg_type}damage{extra}{taken}" if a.get("damage") is not None else "")) if p)
        if detail:
            parts[-1] += ": " + detail
        if eff:
            parts.append(f"{tgt or 'the target'} {eff}")
    elif fam == "dm_attack":
        ac = f" vs AC {a['ac']}" + (" + Shield" if a.get("shield") else "") if a.get("ac") else (" vs Shield" if a.get("shield") else "")
        ac += f" + {a['cover'].lower()} cover" if a.get("cover") else ""
        parts.append((tgt or "the DM's creature") + f" attacks {who}" + (f" with {a['used']}" if a.get("used") else "") + (f" {adv}" if adv else ""))
        detail = ", ".join(p for p in ((f"{tot}{ac}" if tot is not None else ""), hit,
                                       (f"{a['damage']} {dmg_type}damage taken{taken}" if a.get("damage") is not None else "")) if p)
        if detail:
            parts[-1] += ": " + detail
        if eff:
            parts.append(f"{who} {eff}")
        if a.get("while_down") and hit != "misses":
            parts.append(f"{who} was at 0 hit points: two failed death saves")
    elif fam == "damage":
        parts.append(f"{who} deals {_n(tot) or 'some'} {dmg_type}damage" + (f" to {tgt}" if tgt else "") + taken + (f" with {a['used']}" if a.get("used") else ""))
    elif fam == "healing":
        parts.append((f"{who} gives {tgt or 'someone'} {_n(tot) or 'some'} temporary hit points" if a.get("temp") else
                      f"{who} heals {tgt or 'someone'}" + (f" for {tot}" if tot is not None else "")) + (f" with {a['used']}" if a.get("used") else ""))
    elif fam == "loot":
        dice = f"{a.get('dice') or 1}d{a.get('die') or 100}"
        parts.append(f"{who} rolls for loot" + (f": {tot} on {dice}" if tot is not None else ""))
        if a.get("found"):
            parts.append(f"found {a['found']}")
    elif fam == "death":   # v2.65
        res = outcome_from_numbers(a) if not a.get("outcome") else a["outcome"]
        what = ("is back up with 1 hit point" if a.get("nat") == 20 else "fails twice" if a.get("nat") == 1 else
                {"pass": "succeeds", "fail": "fails"}.get(res, ""))
        parts.append(f"{who} makes a death save" + (f": {tot}" if tot is not None else (f": {nat}" if nat else ""))
                     + (f", {what}" if what else ""))
    elif fam == "initiative":   # v2.65
        parts.append(f"{who} rolls initiative" + (f": {tot}" if tot is not None else ""))
        order = initiative_order(a.get("order"))
        if order:
            parts.append("order " + ", ".join(f"{e['name']} {e['total']}" for e in order))
    elif fam == "save":   # v2.65: a saving throw (or concentration)
        dc = a.get("dc") or (concentration_dc(a.get("damage")) if a.get("check") == CONCENTRATION else None)
        res = {"pass": "passes", "fail": "fails"}.get(a.get("outcome") or outcome_from_numbers(dict(a, dc=dc)), "")
        what = "a concentration save" if a.get("check") == CONCENTRATION else f"a {a.get('check') or 'saving throw'}".replace("a Saving throw", "a saving throw")
        parts.append(f"{who} makes {what}" + (f" {adv}" if adv else "") + ((" for " if a.get("check") == CONCENTRATION else " against ") + a["cause"] if a.get("cause") else "")
                     + (f": {tot}" if tot is not None else (f": {nat}" if nat else "")) + (f" vs DC {dc}" if dc else "")
                     + (f", {res}" if res else ""))
        if a.get("damage") is not None:
            parts.append((f"after {a['damage']} damage" if a.get("check") == CONCENTRATION else f"{a['damage']} damage taken")
                         + (" (halved on a pass)" if a.get("half") else ""))
    else:
        what = a.get("check") or "a roll"
        doing = TRIES.get(what) if tgt else None
        vs = [f"DC {a['dc']}"] if a.get("dc") else []
        vs += [f"{x.get('by') or 'them'} {x['total']}" + (f" ({x['adv']})" if x.get("adv") else "")
               for x in a.get("against") or [] if x.get("total") is not None]
        res = {"pass": "passes", "fail": "fails"}.get(a.get("outcome") or outcome_from_numbers(a), "")
        head = f"{who} {doing} {tgt}: {what}" if doing else f"{who}: {what}" + (f" against {tgt}" if tgt else "")
        parts.append(head + (f" {adv}" if adv else "") + (f" {tot}" if tot is not None else (f" {nat}" if nat else ""))
                     + (f" vs {', '.join(vs)}" if vs else "") + (f", {res}" if res else ""))
        if a.get("found"):
            parts.append(f"found {a['found']}")
    if after:
        parts.append(f"{tgt if fam == 'attack' and tgt else who}: {after}")
    more = a.get("added_to") or {}
    if more.get("what") or more.get("amount") is not None:
        parts.append("with " + " ".join(p for p in (more.get("what") or "an extra die", f"{more['amount']:+d}" if more.get("amount") is not None else "") if p) + " in it")
    first = [first_roll(x) for x in a.get("rerolls") or []]
    how = str((a.get("again") or {}).get("how") or "").strip()
    again = "rolled again" + (", as the DM asked" if how == "The DM asked for it again" else f" with {how}" if how else "")
    if first:
        parts.append(f"the first roll was {', then '.join(first)}: {again}")
    elif how:
        parts.append(again)
    return "; ".join(parts)


def first_roll(x):
    """The number of a roll that was made again, in words: "3", "a natural 1", "not heard, but bad"."""
    n = str(x["total"]) if x.get("total") is not None else f"a natural {x['nat']}" if x.get("nat") else "not heard"
    return n + {"bad": ", a bad one" if x.get("total") is not None or x.get("nat") else ", but bad", "good": ", a good one" if x.get("total") is not None or x.get("nat") else ", but good"}.get(x.get("was") or "", "")


# v2.129: from the 2024 rules (Player's Handbook, chapter 1 and the glossary); each kind of roll offers its own
TRIES = {"Deception check": "tries to deceive", "Persuasion check": "tries to persuade", "Intimidation check": "tries to intimidate", "Insight check": "tries to read",
         "Performance check": "performs for", "Animal Handling check": "tries to calm", "Sleight of Hand check": "tries it on"}
COVER = {"": 0, "Half": 2, "Three-quarters": 5}
DAMAGE_TYPES = ("Acid", "Bludgeoning", "Cold", "Fire", "Force", "Lightning", "Necrotic", "Piercing", "Poison", "Psychic", "Radiant", "Slashing", "Thunder")
CONDITIONS = ("Blinded", "Charmed", "Deafened", "Frightened", "Grappled", "Incapacitated", "Invisible", "Paralyzed", "Petrified", "Poisoned", "Prone", "Restrained", "Stunned", "Unconscious")
_AGAIN = {"save": ("Lucky", "Heroic Inspiration", "Halfling luck", "Indomitable", "Disciplined Survivor", "Countercharm"),
          "attack": ("Lucky", "Heroic Inspiration", "Halfling luck", "Seeking Spell")}
_ADDS = {"save": ("Bless", "Bardic Inspiration", "Aura of Protection", "Bane"), "attack": ("Bless", "Bardic Inspiration", "Bane"), "check": ("Guidance", "Bardic Inspiration", "Tactical Mind")}


def again_ways(fam):
    """What lets this kind of roll be made again, the likeliest first."""
    return list(_AGAIN.get("save" if fam in ("save", "death") else "attack" if fam in ("attack", "dm_attack") else "", ("Lucky", "Heroic Inspiration", "Halfling luck"))) + ["The DM asked for it again"]


def added_ways(fam):
    """What is rolled or added on top of the d20 of this kind of roll."""
    return list(_ADDS.get("save" if fam in ("save", "death") else "attack" if fam in ("attack", "dm_attack") else "check"))


_SAID_AGAIN = (("Lucky", re.compile(r"\b(?:i have|i'?ve got|use|using|used|got|getting|oh,?)\s+(?:my |a |the )?luck(?:y|\s+points?)\b|\bluck points?\b|^\W*lucky\W*$", re.I)),
               ("Heroic Inspiration", re.compile(r"\b(?:use|using|have|spend|my|heroic)\b[^.?!]{0,14}\binspiration\b", re.I)),
               ("Indomitable", re.compile(r"\bindomitable\b", re.I)),
               ("The DM asked for it again", re.compile(r"\b(?:re-?roll|roll (?:it |that )?again)\b", re.I)))


def said_again(lines, t, before=45.0, after=6.0):
    """(way, line) when something near a roll at t says it was made again ("Oh, I have lucky"), the nearest one; else None. "Bardic
    inspiration" is a die added, not a new roll."""
    out = None
    for s in lines or ():
        d = t - float(s.get("start") or 0)
        text = str(s.get("text") or "")
        if not -after <= d <= before or re.search(r"\bbardic\b", text, re.I):
            continue
        for way, rx in _SAID_AGAIN:
            if rx.search(text) and (out is None or way != out[0] and abs(d) <= out[2]):   # of one way, the line it was said on first
                out = (way, s, abs(d)); break
    return out[:2] if out else None


# v2.129: what each kind shows only under More (or once it is filled in)
UNDER_MORE = {
    "attack": {"nat", "adv", "extra", "crit", "damage_type", "after", "added", "ask", "intent", "damage2", "target_line"},
    "dm_attack": {"nat", "adv", "ac", "cover", "crit", "damage_type", "while_down", "after", "added", "damage2", "target_line"},
    "check": {"nat", "adv", "dc", "theirs", "added", "after"}, "other": {"nat", "adv", "dc", "theirs", "added", "after", "found"},
    "save": {"nat", "adv", "dc", "added", "intent", "damage_type", "half"}, "death": {"adv", "added"}, "damage": {"used", "damage_type", "crit"},
    "initiative": {"nat", "added"}, "healing": set(), "loot": set(), "passive": {"dc"}}


__all__ = ["BASE_TYPES", "DICE", "type_names", "manual_check", "family", "assign_selected", "lines_near",
           "event_from_manual", "presets", "outcome_from_numbers", "compose_note", "PASSIVE", "damage_said", "LABELS",
           "again_ways", "added_ways", "said_again", "first_roll", "UNDER_MORE", "COVER", "DAMAGE_TYPES", "CONCENTRATION", "EXTRA_DAMAGE", "concentration_dc", "found_from_line", "initiative_order"]


def damage_said(text):
    """v2.63.1: the damage number said on a line ("Nine damage", "that's 9"), for the window's guess, or None."""
    from .roll_finder import read_results, number
    import re
    for r in reversed(read_results(str(text or ""))):
        if r.get("total") is not None:
            return r["total"]
    for w in reversed(re.findall(r"[A-Za-z\-]+|\d+", str(text or ""))):
        n = number(w)
        if n is not None and w.casefold() not in ("a", "an", "one"):
            return n
    return None


# v2.63.1: the window's line names for each kind of roll (None: not shown for it)
LABELS = {
    "attack": {"ask": "Asked for on", "intent": "What they try (said on)", "roll": "To-hit said on", "damage": "Damage said on",
               "damage2": "More damage on", "target": "Target named on", "leap": "Set off another attack", "result": "What came of it"},
    "dm_attack": {"ask": "Attack said on", "intent": None, "roll": "Number said on", "damage": "Damage said on",
                  "damage2": "More damage on", "target": "Attacker named on", "leap": None, "result": "What came of it"},
    "damage": {"ask": None, "intent": None, "roll": "Damage said on", "damage": None, "damage2": None, "target": None,
               "leap": None, "result": "What came of it"},
    "healing": {"ask": "Asked for on", "intent": "Cast or used on", "roll": "Healing said on", "damage": None, "damage2": None,
                "target": None, "leap": None, "result": "What came of it"},
    "loot": {"ask": "Asked for on", "intent": None, "roll": "Roll said on", "damage": None, "damage2": None, "target": None,
             "leap": None, "result": "What was found (said on)"},
    "passive": {"ask": "Described / asked on", "intent": None, "roll": "Score said on", "damage": None, "damage2": None,
                "target": None, "leap": None, "result": "What came of it"},
    "check": {"ask": "Asked for on", "intent": "What it was for", "roll": "Roll said on", "damage": None, "damage2": None,
              "target": None, "leap": None, "result": "What came of it"},
}
LABELS["other"] = LABELS["check"]
# v2.65: saving throws (and concentration), death saves and initiative
LABELS["save"] = {"ask": "Asked for on", "intent": "What caused it (said on)", "roll": "Roll said on", "damage": "Damage said on",
                  "damage2": None, "target": None, "leap": None, "result": "What came of it"}
LABELS["death"] = {"ask": "Asked for on", "intent": None, "roll": "Roll said on", "damage": None, "damage2": None,
                   "target": None, "leap": None, "result": "What came of it"}
LABELS["initiative"] = {"ask": "Asked for on", "intent": None, "roll": "Roll said on", "damage": None, "damage2": None,
                        "target": None, "leap": None, "result": "Order said on"}


# v2.73: what Edit roll can put on a row the finder found (as that row's choices). Anything else the window holds
# (a natural 1 on a roll whose number was never said, a DC, re-rolls, another "Roll said on" line...) has no place on
# the finder's row; it used to be dropped without a word.
_PLAIN = {"nat": "Natural", "dc": "DC", "damage": "Damage", "rerolls": "Re-rolled", "against": "Against", "cause": "Cause",
          "half": "Half damage", "order": "Initiative order", "extra_from": "Extra damage from", "extra_damage": "Extra damage",
          "ac": "AC", "shield": "Shield", "link_to": "Belongs to", "die": "Die", "dice": "Dice", "found": "Found",
          "roll": "Roll said on", "damage_line": "Damage said on", "again": "What let it be rolled again", "added_to": "Added to it", "other_die": "The other die",
          "crit": "Critical hit", "cover": "Cover", "damage_type": "Damage type", "after": "Condition or effect", "temp": "Temporary hit points", "taken_as": "Resistance", "while_down": "At 0 hit points"}


def unkept_fields(a, before, editing=False):
    """a: what the window gives now; before: what it was opened with. -> the plain names of the things you set or
    changed that a finder-found row cannot hold, in a steady order ([] when everything fits)."""
    a, before = a or {}, before or {}
    out = []
    for k in _PLAIN:
        if k in ("roll", "damage_line"):
            continue
        v = a.get(k)
        if v in (None, "", [], {}, False) or v == before.get(k):
            continue
        if k == "dice" and v == 1:
            continue
        out.append(_PLAIN[k])
    lines, was = a.get("lines") or {}, before.get("lines") or {}
    if lines.get("roll") and was.get("roll") and lines["roll"] != was["roll"]:
        out.append(_PLAIN["roll"])
    if editing and lines.get("ask") and lines["ask"] != was.get("ask"):   # v2.127: another ask was dropped without a word
        out.append("Asked for on")
    if lines.get("damage") and list(lines["damage"]) != list(was.get("damage") or []):
        out.append(_PLAIN["damage_line"])
    return out


def read_back(a, row):
    """v2.84 (N75): (what the row shows now, [names of the things filled in that it does not show]). a: what was saved;
    row: the same fields as the row shows them (None: no row)."""
    names = {"check": "Asked for", "total": "Number", "who": "Who", "adv": "Adv / Dis", "outcome": "Pass / fail", "target": "Target / by",
             "effect": "Result", "used": "Used", "nat": "Natural"}
    if row is None:
        return "", [n for k, n in names.items() if a.get(k) not in (None, "")]
    same = lambda x, y: str(x).strip().casefold() == str(y if y is not None else "").strip().casefold()
    missing = []
    for k, name in names.items():
        want = damage_taken(a) if k == "total" and a.get("taken_as") else a.get(k)
        if want in (None, "") or same(want, row.get(k)) or (k == "adv" and want == "-"):
            continue
        if k == "effect" or (k == "check" and (manual_check(want) if want == CONCENTRATION else check_from_label(want)) == check_from_label(row.get(k) or "") is not None):
            continue   # Result is on the damage row under it; the same check under another name
        missing.append(name)
    return fields_text({k: row.get(k) for k in names}), missing


def fields_text(added):
    """v2.82 (N74): every field you filled in an added roll, for Your changes ("save · 14 (die 12) · Who: Mira · …").
    Times, line ids and the tick are left out: they are not choices about the roll."""
    a = added if isinstance(added, dict) else {}

    def short(v):
        if isinstance(v, dict):
            return ", ".join(f"{k} {short(x)}" for k, x in v.items() if x not in (None, "", [], {}))
        if isinstance(v, (list, tuple)):
            return ", ".join(short(x) for x in v if x not in (None, "", [], {}))
        return " ".join(str(v).split())
    parts = [str(a.get("check") or "roll")]
    if a.get("total") not in (None, ""):
        parts[0] += f" {a['total']}" + (f" (die {a['die']})" if a.get("die") not in (None, "") else "")
    elif a.get("die") not in (None, ""):
        parts[0] += f" die {a['die']}"
    for key, label in (("nat", "natural"), ("who", "Who:"), ("target", "Target:"), ("used", "Used:"), ("adv", "Adv / Dis:"),
                       ("outcome", "Pass / fail:"), ("damage", "Damage:"), ("shield", "Shield:"), ("found", "Found:"),
                       ("estimated", "estimated:"), ("note", "Note:")):
        v = a.get(key)
        if v not in (None, "", [], {}, False):
            parts.append(label.rstrip(":") if v is True else f"{label} {short(v)}"[:120])
    return " · ".join(parts)
