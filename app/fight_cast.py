"""v2.134 (Qt-free): who the enemies of a fight are, from everything in it and not only from the order called at its start: some are named only
when they are hit, some come later, some fall or run. Nothing here is certain: each has the line it was read from, and yours always win.

cast(segments, rows, start, until, ways, is_dm, party) -> [{"name", "group", "first", "line", "why", "sure", "left", "how"}] by the time first seen.
fight_end(rows, start): the last moment of the fighting that goes on from start without 5 quiet minutes."""
import re

# what is attacked but is nobody ("hit the boat"), or stands for somebody named elsewhere ("the big one")
_NOBODY = set("""one ones other others guy guys dude man men thing things two three four first last next same front back side left right middle top bottom end way time turn table boat tree door wall ground floor water rock stone head heart arm leg
face eye eyes hand hands chest neck body damage attack attacks roll rolls dice number action bonus initiative order spell sword axe bow arrow bolt shield weapon armour armor button screen phone light fire whole area rest world game map token point points
party group people person player players everyone somebody target enemy enemies creature creatures monster monsters room road river bridge ship cart wagon horse day night house moment minute second start edge corner space square spot bed window roof
idea joke story book page word words name line question answer reason problem truth lads boys girls girl boy kid baby lady woman mother father brother sister friend friends leader boss shit fuck hell bastard bastards fucker fuckers bitch cunt wee big small little
nearest closest furthest biggest smallest only very actual real dead living normal new old good bad main advantage disadvantage range distance feet foot morning evening air sky sound noise smell street town city village camp tent stage crowd line lines
with into from that then than down over away hash plank tongue motherfucker motherfuckers offhand hit hits miss itself himself herself back again there here them him her
snail cards card money gold chair box bag hat boots coat mist fog bushes bush grass leaves branch log barrel chest deck mast rope sail oar bank shore deep mud swamp marsh hole pit trap stairs step steps session campaign rules rule book sheet app mic""".split())
_AT = re.compile(r"\b(?:attack(?:s|ing|ed)?|hit(?:s|ting)?|shoot(?:s|ing)?(?: at)?|stab(?:s|bing|bed)?|kill(?:s|ed|ing)?|swing(?:s|ing)? (?:at|for)|target(?:s|ing)?|fuck|(?:damage|points|orb|smite|arrow|jump(?:s|ing)?) (?:on|to|at)|take|finish(?:es)?) (?:the|this|that|those|these) (?:\w+ )?(?P<n>[a-z]{4,}|[A-Z][a-z]{3,})\b")
_THERE = re.compile(r"\bthere(?:'s| is| are| was|'re)\b|\b(?:appears?|arrives?|joins?|bursts? in|jumps? out|comes? out|come in|shows? up)\b", re.I)
_GONE = re.compile(r"\b(?:runs?|running|ran) (?:away|off)\b|\bflee(?:s|ing)?\b|\bfled\b|\bescape[sd]?\b|\bretreat(?:s|ed|ing)?\b", re.I)
QUIET = 300.0


def one(word):
    """archers -> archer."""
    w = word.casefold()
    return w[:-3] + "y" if w.endswith("ies") and len(w) > 5 else w[:-2] if re.search(r"(?:ches|shes|xes|sses)$", w) else w[:-1] if w.endswith("s") and not w.endswith("ss") else w


def same(a, b):
    """Two names of one kind: "Haragon Sniper" and "Harengon Sniper 2" (the last word that is a name)."""
    last = lambda n: one(next((w for w in reversed(re.findall(r"[A-Za-z']+", re.sub(r"\(.*?\)", " ", n)))), ""))
    return a.casefold() == b.casefold() or bool(last(a)) and last(a) == last(b)


def fight_end(rows, start, quiet=QUIET):
    end = float(start)
    for t in sorted(float(x["start"]) for x in rows if x.get("type") == "taken" or x.get("side") in ("player", "dm")):
        if t < start:
            continue
        if t - end > quiet and end > start or t - end > 2 * quiet:
            break
        end = t
    return end


def cast(segments, rows, start, until, ways, is_dm=lambda sid: True, party=(), known=()):
    """sure: you set it on a roll, it is one of `known` (called in the order, this campaign's people, names you use), or the DM says it is there."""
    known = {str(k).casefold() for k in known}
    us, out = {w.casefold() for p in party for w in (p, *str(p).split())}, []

    def seen(name, t, line, why, sure, group=False):
        name = re.sub(r"\s*\(.*?\)", "", str(name)).strip()
        if len(name) < 3 or name.casefold() in us:
            return None
        x = next((x for x in out if same(x["name"], name)), None)
        if x is None:
            x = {"name": name, "group": group, "first": float(t), "line": line or "", "why": why, "sure": sure, "left": None, "how": "", "_n": 0}; out.append(x)
        else:
            if float(t) < x["first"]:
                x.update(first=float(t), line=line or "", why=why)
            if sure and not x["sure"] or len(name.split()) > len(x["name"].split()) and sure >= x["sure"]:
                x["name"] = name
            x["sure"], x["group"] = x["sure"] or sure, x["group"] or group
        x["_n"] += 1
        return x
    inside = [s for s in segments if start <= float(s["start"]) <= until + 30]
    for r in rows:   # who you said was hit, or did the hitting
        if start <= float(r["start"]) <= until + 30 and r.get("vs"):
            seen(r["vs"], r["start"], r.get("edit_id"), "you set it on a roll", True)
    words = sorted(ways, key=len, reverse=True)
    rx = re.compile(r"(?<![\w'])(" + "|".join(map(re.escape, words)) + r")(?!\w)", re.I) if words else None
    talk = {}
    for s in inside:
        text, t = str(s.get("text") or "").replace("\u2019", "'"), float(s["start"])
        low = text.casefold()
        for m in rx.finditer(text) if rx else ():
            w = m.group(1); name, several = ways[w.casefold()]
            if several and " " not in w and one(w) != one(name.split()[-1]):
                continue   # "three little rabbits" is not the Rabbit Brute: its kind is the last word
            led = re.search(r"\b(?:the|a|an|this|that|these|those|two|three|four|five|six|other|another)\s+(?:\w+\s+)?$", text[:m.start()], re.I)
            if is_dm(s.get("speaker_id")) and (several or " " in w or led or w[0].isupper() and m.start() > 0):
                seen(name, t, s.get("_edit_id"), "the DM names it" + (", as somebody who is there" if _THERE.search(text) else ""), name.casefold() in known and (several or " " in w or bool(_THERE.search(text))), several)
        for w in re.findall(r"[a-z']{4,}", low):
            talk.setdefault(one(w), []).append(t)
        for m in _AT.finditer(text):
            n = one(m.group("n"))
            if n not in _NOBODY and m.group("n").casefold() not in _NOBODY and n not in us and not n.endswith(("ing", "ly", "ed")):
                x = seen(n.capitalize(), t, s.get("_edit_id"), "somebody attacks it", False)
                if x is not None:
                    x["_n"] += 1
    keep = []
    for x in out:   # a word attacked once and never said again is nobody
        said = talk.get(one(x["name"].split()[-1])) or []
        if x["sure"] or x["_n"] >= 2 and len(said) >= 2:
            if said and not x["sure"]:   # the first time it is said at all in this fight
                x["first"] = min(x["first"], min(said))
            keep.append(x)
    for x in keep:
        dead = [float(r["start"]) for r in rows if start <= float(r["start"]) <= until + 60 and (r.get("effect") or "") == "killed" and r.get("vs") and same(r["vs"], x["name"])]
        maybe = [float(r["start"]) for r in rows if start <= float(r["start"]) <= until + 60 and not r.get("effect") and r.get("effect_suggest") == "killed" and r.get("vs") and same(r["vs"], x["name"])]
        gone = [float(s["start"]) for s in inside if is_dm(s.get("speaker_id")) and _GONE.search(str(s.get("text") or "")) and one(x["name"].split()[-1]) in one(str(s["text"]).casefold())]
        if dead or maybe:
            x["left"], x["how"] = max(dead or maybe), ("killed" if dead else "killed?") if not x["group"] else f"{len(dead or maybe)} killed" + ("" if dead else "?")
        elif gone:
            x["left"], x["how"] = gone[-1], "ran?"
        x.pop("_n")
    return sorted(keep, key=lambda x: x["first"])
