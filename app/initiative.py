"""Initiative as one roll of the whole table (v2.128, Qt-free): which rows belong to one call for initiative, and which number is
whose. Somebody else's number, one said again and one the sheet cannot give are kept in sight and counted for nobody. Two different numbers
of one person both stay (their own and their raven's: Witchlight 7) unless you gave that person a number.

- is_talk(text): "are we still in initiative?": about initiative, not a call for it.
- about_another(text): "he's got a 20": somebody else's number, whoever says it.
- groups(rows): the initiative rows in stretches, one for each fight.
- settle(rows, ...): (the rows that count, the others, the asks with no number) of one stretch.
- order(rows): [(name, number)] highest first.
"""
import re

APART = 180.0   # this long after the last number or call, the next one is another fight's
_CALL = re.compile(r"\broll\w*\b[^.?!]{0,30}\binitiative|\binitiative\b[^.?!]{0,20}\b(?:rolls?|check|please|everyone|everybody|guys|time)\b|^\W*initiative\W*$"
                   r"|\b(?:what|give|got|get|need|have|was|is)\b[^.?!]{0,25}\b(?:your|you|an?|everyone'?s|their)\b[^.?!]{0,12}\binitiatives?\b", re.I)
_TALK = re.compile(r"\b(?:still|are we|we'?re|we are|not|be|out of|waste of|don'?t worry about|worry about|end of|top of|only ever do my|dis?advantage (?:of|on)(?: the| my)?|back (?:to|in|into))\b"
                   r"[^.?!]{0,20}\binitiative\b", re.I)
_OTHER = re.compile(r"\b(?:he|she|they)(?:'?s| has|'?ve| have| is)?\s+(?:got|gets|rolled|rolls|had|has|have)\b|\b(?:he|she)'?s (?:a |on )?\d|\bnot more than that\b|\bone way\b", re.I)


_NEVER = re.compile(r"\binitiative (?:order|count)\b|\bnext (?:time\b[^.?!]{0,40})?\binitiative\b|\bnext time\b[^.?!]{0,40}\binitiative\b|\bonly (?:ever )?rolls? (?:good|well|bad|badly)\b", re.I)


def is_talk(text):
    text = str(text or "")
    if _NEVER.search(text):   # v2.132: "I only roll good for initiative", "this happens on initiative order 20"
        return True
    return bool(re.search(r"\binitiative", text, re.I) and _TALK.search(text) and not _CALL.search(text))


def is_call(text):
    return bool(_CALL.search(str(text or ""))) and not is_talk(text)


def about_another(text):
    return bool(_OTHER.search(str(text or "").replace("’", "'")))


def _init(x):
    return x.get("type") == "roll" and (x.get("check") or ("",))[0] == "initiative" and not x.get("dm_attack")


def groups(rows, apart=APART):
    """The initiative rows, one list for each fight, in time order. A row stands at its own time and at its ask's."""
    out, last = [], None
    for x in sorted((x for x in rows if _init(x)), key=lambda x: min(float(x["start"]), float(x["event"]["start"]))):
        first = min(float(x["start"]), float(x["event"]["start"]))
        if last is None or first - last > apart:
            out.append([])
        out[-1].append(x)
        last = max(float(x["start"]), first, last if last is not None and out[-1][:-1] else 0.0)
    return out


def _who(x):
    return str(x.get("character") or x.get("player") or x.get("npc") or "").strip().casefold()


def number(x):
    r = x.get("result") or {}
    return r.get("total") if r.get("total") is not None else r.get("nat")


def _fits(x):
    """The number can be this character's: a d20 (1 to 20) plus the sheet's bonus."""
    r, options = x.get("result") or {}, list(((x.get("info") or {}).get("options") or {}))
    if r.get("total") is None or not options:
        return True
    return any(1 <= int(r["total"]) - int(b) <= 20 for b in options)


def settle(rows, yours=lambda x: False, is_dm=lambda x: False):
    """(counted, others, asks) of one fight's rows. A number you added or gave somebody is theirs, and what the finder has for them beside it is
    set aside; else each different number they say for themself that their sheet allows. The DM's creatures are left as they are; what you set is never undone."""
    counted, others, asks, by = [], [], [], {}
    for x in rows:
        if x.get("outcome") in ("ignore", "none") or x.get("replaced_by"):
            others.append(x); continue
        if number(x) is None:
            asks.append(x); continue
        if x.get("reroll") or x.get("repeat") or (x.get("result") or {}).get("rerolled"):
            others.append(x); continue
        added, given = bool(x["event"].get("added_key")), yours(x)
        if added or is_dm(x) and _who(x):
            counted.append(x)
            if added:
                by.setdefault(_who(x), []).append((3, float(x["start"]), x))
            continue
        if not _who(x) or not given and about_another((x.get("result") or {}).get("text")):
            others.append(x); continue
        by.setdefault(_who(x), []).append((2 if given else int(_fits(x)), float(x["start"]), x))
    for said in by.values():
        best, had = max(s[0] for s in said), set()
        whole = any((x.get("result") or {}).get("total") is not None for h, _t, x in said if h)
        for how, _t, x in sorted(said, key=lambda s: s[1]):
            if how == 3:
                continue   # yours: always
            n = number(x)
            if whole and how < 2 and (x.get("result") or {}).get("total") is None:   # v2.150: "17" ... "natural 12": the die they name beside their number is no second number
                x["said_again"] = True; others.append(x); continue
            if how < best or how < 2 and n in had:
                x["said_again"] = n in had or how == best
                others.append(x)
            else:
                counted.append(x); had.add(n)
    key = lambda x: float(x["start"])
    return sorted(counted, key=key), sorted(others, key=key), sorted(asks, key=key)


def name_of(x):
    return x.get("character") or x.get("player") or x.get("npc") or "?"


def in_order(rows, dex=lambda name: None, called=lambda name: None):
    """v2.132: [(row, why)] highest first; a natural 20 with no total stands first. Equal numbers: the one you put first, then the higher
    Dexterity modifier, then the one the DM named first when calling the order. why: what decided it, "" when it was no tie. (The 2024 rules
    leave a tie to the players and the DM; Dexterity is this table's way.)"""
    value = lambda x: number(x) + (100 if (x.get("result") or {}).get("total") is None and number(x) == 20 else 0)
    late, out = 1e9, []
    rows = [x for x in rows if number(x) is not None]
    for v in sorted({value(x) for x in rows}, reverse=True):
        tied = [x for x in rows if value(x) == v]
        facts = {id(x): (bool(x.get("goes_first")), dex(name_of(x)), called(name_of(x))) for x in tied}
        tied.sort(key=lambda x: (not facts[id(x)][0], -(facts[id(x)][1] if facts[id(x)][1] is not None else -99), facts[id(x)][2] if facts[id(x)][2] is not None else late, name_of(x).casefold()))
        firsts, mods, calls = ([facts[id(x)][k] for x in tied] for k in range(3))
        why = ""
        if len({name_of(x).casefold() for x in tied}) > 1:
            shown = ", ".join(f"{first_name(name_of(x))} {m:+d}" if m is not None else f"{first_name(name_of(x))} not known" for x, m in zip(tied, mods))
            why = "you put it first" if len(set(firsts)) > 1 else f"DEX {shown}" if len(set(mods)) > 1 else (f"DEX {shown}; " if mods[0] is not None else "") + (
                "the order called at the table" if len(set(calls)) > 1 else "not decided: Edit initiative… puts one first")
        out += [(x, why) for x in tied]
    return out


def order(rows, **how):
    """[(name, number)] highest first (in_order)."""
    return [(name_of(x), number(x)) for x, _why in in_order(rows, **how)]


def called_after(segments, start, names, within=90.0):
    """{name: time it is first said within a minute and a half after `start`}: the DM calling the order. names: {name: [ways to say it]}."""
    out = {}
    near = [s for s in sorted(segments, key=lambda s: float(s["start"])) if start < float(s["start"]) <= start + within]
    for name, ways in names.items():
        rx = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in ways if len(w) > 1) + r")\b", re.I) if any(len(w) > 1 for w in ways) else None
        for s in near if rx else ():
            m = rx.search(str(s.get("text") or ""))
            if m:
                out[name] = float(s["start"]) + m.start() / 1000; break
    return out


def first_name(name):
    return str(name or "").split()[0] if str(name or "").strip() else "?"


def heard(segments, t0, t1, taken=()):
    """[(line, number)] of the numbers said between t0 and t1 on lines not in `taken`, to give to somebody."""
    from .roll_finder import number as word, read_results
    out = []
    for s in sorted(segments, key=lambda s: float(s["start"])):
        if not t0 <= float(s["start"]) <= t1 or s.get("_edit_id") in taken or re.match(r"\W*(?:it'?s |my \w+ is |and |with )*plus\b", str(s.get("text") or ""), re.I):   # "Plus 5."
            continue
        for r in read_results(str(s.get("text") or "")):
            n = r.get("total") if r.get("total") is not None else r.get("nat")
            if n is not None and 1 <= n <= 40 and r.get("kind") == "d20":
                out.append((s, n, r.get("nat")))
        if out and out[-1][0] is s:
            continue
        words = re.findall(r"[A-Za-z\-]+|[0-9]+", str(s.get("text") or ""))
        if len(words) <= 6:   # "Twelve, nineteen sorry?": a short line of numbers
            out += [(s, n, None) for n in dict.fromkeys(word(w) for w in words if w.casefold() not in ("a", "an", "one", "to", "too", "for")) if n is not None and 1 <= n <= 40]
    return out


__all__ = ["is_talk", "is_call", "about_another", "groups", "settle", "order", "in_order", "called_after", "number", "first_name", "heard", "APART"]
