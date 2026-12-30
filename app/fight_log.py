"""v2.84: each fight of a session in one place (the Fights tab of the Session summary): how long it lasted, the rounds,
the initiative order, damage, kills, falls and getting back up, hit points of the party and of enemies as said by the DM.
Qt-free; tested in tests/test_v284_fights.py.

Made from the saved roll rows and the transcript lines. Nothing here changes a row: what rests on a suggestion or an
estimate says so, and a fight is only left out of the combat stats as a contest or game when you mark it."""
import html
import re

from .death_saves import death_saves, ending, tally
from .dnd_track import game_time
from .hp_said import hp_readings
from .roll_finder import _NUM, number
from .stats_more import fights, happened

CONTEST_KEY = "fight|"      # a roll finder choice: fight|<start second> · contest → "<start>-<end>"

# ---- what the lines say -----------------------------------------------------------------------------------------
_OVER = re.compile(r"\b(?:the |this |that )?(?:combat|fight|battle)(?:'s| is| has)\s+(?:now\s+|all\s+)?(?:over|done|finished|ended)\b"
                   r"|\bend of (?:the )?(?:combat|fight|battle)\b|\bout of (?:combat|initiative)\b", re.I)
_NOT_YET = re.compile(r"\b(?:when|if|until|once|before|after|not|isn'?t|till)\b[^.?!]{0,30}$", re.I)
_ROUND = re.compile(r"\b(?:new|next|end of (?:the|that)|start of (?:the|a new)|top of the) round\b|\b(?:back (?:to|at) the )?top of the (?:order|initiative|round)\b"
                    r"|\bround (?:two|three|four|five|six|seven|eight|nine|ten|[2-9]|10)\b", re.I)
_CONTEST = re.compile(r"\b(?:contests?|competitions?|tournament|arm[- ]wrestl\w+|drinking game|dice game|card game|the race|races?|cook[- ]?off|"
                      r"minigame|mini-game|best of (?:three|five)|rules of the game)\b", re.I)
_LEFT = re.compile(rf"\b(?:it|he|she|they|that one|this one|the \w+)(?:'s| is| has| had| have| was|'d)?\s+(?:only\s+|just\s+|still\s+)?(?:got\s+|on\s+|at\s+|down to\s+)?"
                   rf"(?P<n>{_NUM})\s*(?:hp|hit points?|health)\b", re.I)
_CALLED = re.compile(r"\bcall(?:ing|ed)?\s+(?:it|him|her|them|that)\s+(?:dead|a kill)\b", re.I)


def fight_ends(segments, dm=()):
    """Times at which the DM said a fight was over."""
    dm, out = set(dm or ()), []
    for s in segments or ():
        if dm and (s.get("speaker_id") or "") not in dm:
            continue
        text = str(s.get("text") or "")
        m = _OVER.search(text)
        if m and "?" not in text[m.end():] and not _NOT_YET.search(text[:m.start()]):
            out.append(float(s.get("end") or s.get("start") or 0))
    return sorted(out)


_TEMP = re.compile(rf"\b(?P<n>{_NUM})\s*(?:points? of\s*)?temp(?:orary)?\s*(?:hp|hit points?|health)?\b"
                   rf"|\btemp(?:orary)?\s*(?:hp|hit points?|health)[^.?!]{{0,12}}?\b(?P<m>{_NUM})\b(?!\s*(?:minutes?|hours?|turns?|rounds?|feet)\b)", re.I)
_WISH = re.compile(r"\b(?:want|wanna|like,|need|wish|hoping|maybe)\b", re.I)


def temporary_hp(segments):
    """[(time, number)] of temporary hit points said aloud (a kind of their own: never added to healing)."""
    out = []
    for s in segments or ():
        m = _TEMP.search(str(s.get("text") or ""))
        n = number(m.group("n") or m.group("m")) if m else None
        t = float(s.get("start") or 0)
        if n and n <= 60 and not (out and out[-1][1] == n and t - out[-1][0] <= 30):
            out.append((t, n))
    return out


def round_marks(segments, dm=(), apart=20.0):
    """Times at which a new round was said by the DM, once per 20 seconds."""
    dm, out = set(dm or ()), []
    for s in sorted(segments or (), key=lambda s: float(s.get("start") or 0)):
        if dm and (s.get("speaker_id") or "") not in dm:
            continue
        if _ROUND.search(str(s.get("text") or "")) and (not out or float(s["start"]) - out[-1] > apart):
            out.append(float(s["start"]))
    return out


def enemy_words(segments, dm=()):
    """[(time, 'about 10 hit points left' | 'called dead')] said by the DM about an enemy."""
    dm, out = set(dm or ()), []
    for s in segments or ():
        if dm and (s.get("speaker_id") or "") not in dm:
            continue
        text, t = str(s.get("text") or ""), float(s.get("start") or 0)
        m = _LEFT.search(text)
        n = number(m.group("n")) if m else None
        what = f"{n} hit point{'' if n == 1 else 's'} left" if n is not None else ("called dead" if _CALLED.search(text) else "")
        if what and not (out and out[-1][1] == what and t - out[-1][0] <= 30):
            out.append((t, what))
    return out


# ---- contests and games -----------------------------------------------------------------------------------------
def contest_spans(overrides):
    """[(start, end, key)] of the stretches you marked as a contest or game."""
    out = []
    for (key, field), value in (overrides or {}).items():
        if field != "contest" or not str(key).startswith(CONTEST_KEY) or not value:
            continue
        try:
            a, b = (float(x) for x in str(value).split("-"))
        except ValueError:
            continue
        out.append((a, b, key))
    return sorted(out)


def mark_contests(rows, overrides):
    """The rows inside a marked stretch get "contest": True (the combat stats then leave them out)."""
    spans = contest_spans(overrides)
    for r in rows if spans else ():
        if any(a <= float(r.get("start") or 0) <= b for a, b, _k in spans):
            r["contest"] = True
    return rows


# ---- one fight ---------------------------------------------------------------------------------------------------
def _who(r):
    return r.get("target") if r.get("kind") == "taken" else (r.get("character") or r.get("player") or "")


def damage_to(rows, party):
    """[(time, character, amount, row)] of damage taken by the party, a number said again within 30 s once."""
    low, out = {p.casefold(): p for p in party}, []
    for r in rows:
        n = r.get("amount") if r.get("kind") == "taken" else r.get("damage") if r.get("kind") == "dm_damage" else None
        who = low.get(str(_who(r) or "").casefold())
        if who is None or n is None or r.get("twice") or r.get("no_one"):
            continue
        t = float(r["start"])
        if not any(w == who and a == int(n) and t - u <= 30 for u, w, a, _r in out):
            out.append((t, who, int(n), r))
    return out


def initiative(rows, start, end, party):
    """([(name, number)] in turn order, [party members with no number]) of the fight. Whose number counts and who goes first is worked out in
    one place, the roll finder (initiative.settle, in_order): its rows say which fight's order they are in ("order_of") and where ("place"). v2.150."""
    groups = {}
    for r in rows:
        if r.get("check_kind") == "initiative" and r.get("kind") == "roll" and (r.get("total") is not None or r.get("nat") is not None) and start - 180 <= float(r["start"]) <= end:
            groups.setdefault(r.get("order_of") or 0, []).append(r)
    mine = groups[max(groups, key=lambda g: (len(groups[g]), g))] if groups else []
    number = lambda r: int(r["total"] if r.get("total") is not None else r["nat"])
    order = [(r.get("npc") or (_who(r) if r.get("role") != "DM" else "") or "someone (name not set)", number(r))
             for r in sorted(mine, key=lambda r: (r["place"] if r.get("place") is not None else 99, -number(r)))]
    names = {n.casefold() for n, _x in order}
    # who came in later has a number of another group (two latecomers are one of their own): put where the number belongs. Said before the fight, it is another fight's
    for r in sorted((r for g in groups.values() if g is not mine for r in g if start <= float(r["start"])), key=lambda r: float(r["start"])):
        name = r.get("npc") or (_who(r) if r.get("role") != "DM" else "") or ""
        if name and name.casefold() not in names:
            names.add(name.casefold()); order.insert(next((i for i, (_n, x) in enumerate(order) if x < number(r)), len(order)), (name, number(r)))
    return order, ([p for p in party if p.casefold() not in names] if order else [])


def party_hp(rows, party, max_hp, said, rests, until, since=0.0):
    """{character: {"max", "left", "taken", "healed", "estimated", "from", "low_at"}} at the time `until`: counted from
    the last hit points the player said (else from the sheet's maximum), minus damage taken, plus healing received.
    low_at: when the count reached 0 between `since` and `until`."""
    hits = damage_to(rows, party)
    out = {}
    for who in party:
        top = max_hp.get(who)
        if not top:
            continue
        items = [(t, -1, "hit", n, False) for t, w, n, _r in hits if w == who]
        items += [(float(r["start"]), 1, "heal", int(r["total"]), bool(r.get("estimated"))) for r in rows
                  if r.get("kind") == "healing" and r.get("total") is not None and str(r.get("vs") or "").casefold() == who.casefold()]
        items += [(t, 2, "said", top if hp == "full" else int(hp), False) for t, hp, _x in said.get(who, ()) if hp == "full" or int(hp) <= top]
        items += [(t, 0, "rest", top, False) for t in rests]
        left, d = top, {"max": top, "taken": 0, "healed": 0, "estimated": 0, "from": "the sheet's maximum", "low_at": None}
        for t, _o, what, n, est in sorted(items):
            if t > until:
                break
            if what == "said":
                left, d["from"] = n, "what was said"
            elif what == "rest":
                left, d["from"] = top, "a long rest"
            elif what == "hit":
                left = max(0, left - n)
                if t >= since:
                    d["taken"] += n
                    if left == 0 and d["low_at"] is None:
                        d["low_at"] = t
            else:
                left = min(top, left + n)
                if t >= since:
                    d["healed"] += n; d["estimated"] += n if est else 0
        d["left"] = left
        out[who] = d
    return out


def fight_details(rows, segments=(), dm=(), who=None, max_hp=None, party=(), events=(), overrides=None):
    """[fight] in time order; each is the dict of stats_more.fights plus title, event, contest, maybe_contest, rounds,
    order, no_number, dealt, taken, kills, falls, enemies, hp and missed (a fall that may not be set). who: speaker id
    -> character ('' for the DM); max_hp: {character: the sheet's maximum}; events: the session's named events."""
    # v2.117: a kill or a fall you chose on a row that repeats another number ("9" ... "9") still happened: the row stays, its number does not count
    rows = [dict(r, contest=False) for r in happened(rows)]
    party = list(dict.fromkeys(p for p in party if p))
    max_hp, dm = max_hp or {}, set(dm or ())
    contests = contest_spans(overrides)
    marks, words = round_marks(segments, dm), enemy_words(segments, dm)
    said = hp_readings(segments, who) if who else {}
    rests = [t for t, what, x in game_time(segments, dm) if what == "long rest" and not _WISH.search(x)] if segments else []
    ends, temp = fight_ends(segments, dm), temporary_hp(segments)
    talk = [float(s.get("start") or 0) for s in segments or () if _CONTEST.search(str(s.get("text") or ""))]
    saves = death_saves(rows)
    out = []
    for f in fights(rows, ends=ends, apart=[(x, y) for x, y, _k in contests]):
        a = f["start"]
        b = f["end"] = next((t for t in ends if 0 <= t - f["end"] <= 300), f["end"])   # said to be over a little later
        f["minutes"] = round((b - a) / 60.0, 1)
        inside = [r for r in rows if a <= float(r["start"]) <= b]
        event = next((e for e in events or () if any(_same_stretch(float(e["start"]), float(e["end"]), x, y) for x, y in [(a, b), *f["parts"]])), None)   # v2.143: a title given to a part of it stays
        mark = next((k for x, y, k in contests if x < b and y > a), "")
        f = dict(f, event=event, title=(event or {}).get("title") or "", contest=mark,
                 maybe_contest=not mark and not f["attacks"] and any(a - 300 <= t <= b for t in talk)
                 and not any(r.get("check_kind") == "initiative" for r in inside))
        n = sum(a - 30 <= t <= b + 30 for t in marks)
        f["rounds"] = n + 1 if n else 0
        f["order"], f["no_number"] = initiative(rows, a, b, party)
        dealt = {}
        for r in inside:
            if r.get("kind") == "damage" and r.get("damage") is not None and r.get("role") != "DM":
                name = _who(r) or "(name not set)"
                dealt[name] = dealt.get(name, 0) + int(r["damage"])
        f["dealt"] = sorted(dealt.items(), key=lambda kv: (-kv[1], kv[0]))
        f["kills"] = [{"start": float(r["start"]), "who": _who(r) or "(name not set)", "target": r.get("vs") or "", "damage": r.get("damage"),
                       "sure": r.get("effect") == "killed"} for r in inside
                      if (r.get("effect") or r.get("effect_suggest")) == "killed" and r.get("role") != "DM"]
        f["falls"] = _falls(inside, saves, rows, a, b)
        f["enemies"] = [(t, w) for t, w in words if a - 30 <= t <= b + 60]
        f["temp"] = [(t, n) for t, n in temp if a - 30 <= t <= b + 30]
        f["hp"] = party_hp(rows, party, max_hp, said, rests, b, a) if not mark else {}
        f["hp_start"] = {p: d["left"] for p, d in party_hp(rows, party, max_hp, said, rests, a - 0.001).items()} if not mark else {}
        f["no_sign"] = [p for p in party if not any(str(_who(r) or "").casefold() == p.casefold() or str(r.get("vs") or "").casefold() == p.casefold() for r in inside)
                        and p.casefold() not in {n.casefold() for n, _x in f["order"]} and not any(a <= t <= b for t, _h, _x in said.get(p, ()))]   # v2.144
        f["missed"] = [(p, d["low_at"]) for p, d in f["hp"].items() if d["low_at"] is not None
                       and not any(x["who"].casefold() == p.casefold() for x in f["falls"])]
        out.append(f)
    return out


def _same_stretch(a, b, c, d):
    """A named event is about this fight when they share more than half of both (an evening at an inn is not the brawl in it)."""
    shared = min(b, d) - max(a, c)
    return shared > 0 and shared * 2 >= max(b - a, 1) and shared * 2 >= max(d - c, 1)


def _falls(inside, saves, rows, a, b):
    out = []
    for r in inside:
        effect = r.get("effect") or r.get("effect_suggest")
        if effect in ("down", "died") and _who(r):
            out.append({"start": float(r["start"]), "who": _who(r), "what": effect, "sure": bool(r.get("effect")), "saves": None})
    for s in saves:
        if not s["marked"] and not any(x["nat"] or x["total"] is not None for x in s["saves"]):
            continue   # "make a death save" with no number: whose it is is not known
        if not s["saves"] or not a <= s["start"] <= b:
            continue
        near = next((x for x in out if x["who"].casefold() == s["who"].casefold() and abs(x["start"] - s["start"]) <= 300), None)
        if near is None:
            near = {"start": s["start"], "who": s["who"], "what": "down", "sure": True, "saves": None}
            out.append(near)
        near["saves"] = s
    for x in out:   # back up: healed after the fall
        x["up"] = next(((float(r["start"]), r.get("character") or r.get("player") or "", r.get("total")) for r in rows
                        if r.get("kind") == "healing" and str(r.get("vs") or "").casefold() == x["who"].casefold()
                        and x["start"] < float(r["start"]) <= x["start"] + 1800), None) if x["what"] == "down" else None
    return sorted(out, key=lambda x: x["start"])


# ---- text ----------------------------------------------------------------------------------------------------------
def heading(f, i):
    """Your title, else "Fight 1: Grik Tallow and the snipers?" (v2.143: suggested), else "Fight 1"."""
    return f["title"] or f"Fight {i}" + (f": {f['suggest']}?" if f.get("suggest") else "")


def details_html(f, i, clock):
    """The selected fight as a page of rich text."""
    e = lambda x: html.escape(str(x))
    at = lambda t: clock(t)
    unsure = " <i>(suggested, not chosen yet)</i>"
    out = [f"<h3>{e(heading(f, i))}</h3>"]
    if not f["title"] and f.get("suggest"):
        out.append("<p><i>The name is a suggestion, from who was attacked and named in it. Name this fight… keeps it or changes it.</i></p>")
    if f["contest"]:
        out.append("<p>Marked as a contest or game: its attacks and damage are not in the combat stats.</p>")
    elif f["maybe_contest"]:
        out.append("<p>⚑ A contest, race or game is talked about here. If this was no fight, use “Not a fight”.</p>")
    out.append(f"<p>{e(at(f['start']))} to {e(at(f['end']))}, {f['minutes']:g} minutes"
               + (f", at least {f['rounds']} rounds (new rounds said by the DM)" if f["rounds"] else "") + ".</p>")
    if f["order"]:
        rows = "".join(f"<tr><td align='right'>{n}&nbsp;&nbsp;</td><td>{e(name)}</td></tr>" for name, n in f["order"])
        rows += "".join(f"<tr><td align='right'>?&nbsp;&nbsp;</td><td>{e(name)} (no number found)</td></tr>" for name in f["no_number"])
        out.append(f"<p><b>Initiative</b></p><table>{rows}</table>")
    if f["dealt"]:
        out.append("<p><b>Damage dealt</b> (totals said): " + ", ".join(f"{e(w)} {n}" for w, n in f["dealt"]) + "</p>")
    lines = [f"{e(at(k['start']))} {e(k['who'])} killed {e(k['target'] or 'an enemy')}"
             + (f" with {k['damage']} damage" if k["damage"] is not None else "") + ("" if k["sure"] else unsure) for k in f["kills"]]
    if lines:
        out.append("<p><b>Killing blows</b><br>" + "<br>".join(lines) + "</p>")
    lines = []
    for x in f["falls"]:
        text = f"{e(at(x['start']))} {e(x['who'])} {'died' if x['what'] == 'died' else 'went down'}" + ("" if x["sure"] else unsure)
        if x["saves"]:
            text += f"; death saves: {e(tally(x['saves']))}"
            how = ending(x["saves"], clock)
            text += f", {e(how)}" if how else ""
        elif x["up"]:
            t, by, n = x["up"]
            text += f"; healed" + (f" by {e(by)}" if by else "") + (f" for {n}" if n is not None else "") + f" at {e(at(t))}"
        lines.append(text)
    if lines:
        out.append("<p><b>Down and back up</b><br>" + "<br>".join(lines) + "</p>")
    if f.get("conditions"):
        from .conditions_said import condition_lines
        out.append("<p><b>Conditions said by the DM</b><br>" + "<br>".join(e(x) for x in condition_lines(f["conditions"], clock)) + "</p>")
    if f["enemies"]:
        out.append("<p><b>The DM on enemies</b><br>" + "<br>".join(f"{e(at(t))} {e(w)}" for t, w in f["enemies"]) + "</p>")
    # v2.144: everybody who was in it has a row ("Nothing said about: ..." read as if they were not in the fight)
    known = {w: d for w, d in f["hp"].items() if w not in f["no_sign"]}
    if known:
        rows = "<tr><td><b>Party hit points</b>&nbsp;&nbsp;</td><td>at the start&nbsp;&nbsp;</td><td>at the end&nbsp;&nbsp;</td><td>taken&nbsp;&nbsp;</td><td>healed&nbsp;&nbsp;</td><td>counted from</td></tr>"
        for who, d in known.items():
            est = f" ({d['estimated']} an estimate)" if d["estimated"] else ""
            source = d["from"] + ("" if d["taken"] or d["healed"] else "; no damage or healing heard")
            rows += (f"<tr><td>{e(who)}&nbsp;&nbsp;</td><td>about {f['hp_start'].get(who, d['max'])}&nbsp;&nbsp;</td><td>about {d['left']} of {d['max']}&nbsp;&nbsp;</td><td>{d['taken']}&nbsp;&nbsp;</td>"
                     f"<td>{d['healed']}{est}&nbsp;&nbsp;</td><td>{e(source)}</td></tr>")
        out.append(f"<table>{rows}</table><p>A guide only: damage and healing nobody said aloud are not in it.</p>")
    if f["no_sign"] and not f["contest"]:
        out.append(f"<p>No roll, damage or healing found in this fight for {e(', '.join(f['no_sign']))}: not in it, or not heard.</p>")
    if f["temp"]:
        out.append("<p><b>Temporary hit points</b> (not healing, not counted above): " + ", ".join(f"{n} at {e(at(t))}" for t, n in f["temp"]) + "</p>")
    for who, t in f["missed"]:
        out.append(f"<p>⚑ {e(who)} reaches 0 by this count at {e(at(t))}, and no fall is set there. Went down?</p>")
    return "".join(out)


__all__ = ["fight_details", "fight_ends", "round_marks", "enemy_words", "temporary_hp", "contest_spans", "mark_contests", "damage_to",
           "initiative", "party_hp", "details_html", "heading", "CONTEST_KEY"]
