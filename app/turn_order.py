"""v2.133 (Qt-free): where the DM's enemies stand in the initiative, from the order called after everybody's number ("it's pretty much
Grik, and then Robin ... Snipers"). Enemies of one kind usually take one place together; which of them is which (a number or a shape on
its token) is often only said later in the fight.

- ways(names): {word or name as said: (the creature's name, is it a word for several?)}.
- rundown(lines, start, people, enemies, is_dm): [{"name", "group", "enemy", "time", "line"}] in the order called.
- places(called, order): [{"name", "group", "after"}]: each enemy and who stands just before it ("" = first).
- woven(order, places): the whole order, enemies in it.
- members(segments, start, end, name): {"Sniper 2": time first said}.
"""
import re

SHAPES = "triangle|square|circle|star|diamond|hexagon|pentagon|moon|cross|heart"
_COUNT = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
# last words of creature names that mean something else at a table
_PLAIN = {"form", "swarm", "horror", "spawn", "lord", "light", "guard", "shadow", "archer", "young", "adult", "ancient", "elder", "warrior", "master", "king", "queen", "head", "eye", "will", "hand", "book", "door", "object",
          "beast", "animal", "commoner", "noble", "priest", "scout", "spy", "champion", "knight", "mage", "minion", "captain", "tree", "flower", "stool", "bush", "plant"}


def _plural(w):
    return w + ("es" if re.search(r"(?:s|x|ch|sh)$", w) else "s") if not re.search(r"[^aeiou]y$", w) else w[:-1] + "ies"


def ways(names):
    """names: the likeliest first (enemies you named, this campaign's people, the adventure's creatures, the monster book)."""
    out = {}
    for full in names:
        full = re.sub(r"\s*\(.*?\)", "", str(full or "")).strip()
        if len(full) < 3:
            continue
        words = full.split()
        for w, several in ((full, False), (_plural(full), True)):
            out.setdefault(w.casefold(), (full, several))
        for w in {words[0], words[-1]} if len(words) > 1 else ():
            if len(w) > 3 and w.casefold() not in _PLAIN and w[0].isupper():
                out.setdefault(w.casefold(), (full, False)); out.setdefault(_plural(w).casefold(), (full, True))
    return out


def rundown(lines, start, people, enemies, is_dm=lambda sid: True, within=100.0, gap=22.0):
    """lines: the transcript; start: when everybody had a number; people: {name: [ways it is said]}; enemies: ways(). A player's name counts whoever says
    it, an enemy's only when the DM does. It ends when no new name follows for 22 seconds. [] unless an enemy and one of the party are in it."""
    said = {w.casefold(): name for name, ws in people.items() for w in ws if len(w) > 1}
    words = sorted(list(said) + [w for w in enemies if w not in said], key=len, reverse=True)
    if not words:
        return []
    rx = re.compile(r"(?<![\w'])(" + "|".join(map(re.escape, words)) + r")(?![\w])", re.I)
    out, have, last = [], set(), float(start)
    for s in sorted(lines, key=lambda s: float(s["start"])):
        t = float(s["start"])
        if t < start - 0.6:
            continue
        if t - start > within or t - last > gap:
            break
        text = str(s.get("text") or "").replace("\u2019", "'")
        for m in rx.finditer(text):
            w = m.group(1); k = w.casefold()
            if k in said:
                name, several, enemy = said[k], False, False
            elif is_dm(s.get("speaker_id")) and (" " in w or w[0].isupper() or enemies[k][1] or text[:m.start()].casefold().endswith("the ")):
                (name, several), enemy = enemies[k], True
            else:
                continue
            if name.casefold() in have:
                continue
            have.add(name.casefold()); last = t
            out.append({"name": name, "group": several, "enemy": enemy, "time": t, "line": s.get("_edit_id") or ""})
    return out if any(x["enemy"] for x in out) and any(not x["enemy"] for x in out) else []


def places(called, order):
    """order: the names with a number, highest first. An enemy stands before the next of them that was called, else after the last."""
    names = [n for n in order]; low = [n.casefold() for n in names]; out = []
    before = {}
    for i, x in enumerate(called):
        if not x["enemy"] or x["name"].casefold() in low:
            continue
        nxt = next((low.index(y["name"].casefold()) for y in called[i + 1:] if y["name"].casefold() in low), None)
        at = nxt if nxt is not None else len(names)
        after = before.get(at, names[at - 1] if at else "")
        out.append({"name": x["name"], "group": x["group"], "after": after, "line": x["line"], "time": x["time"]}); before[at] = x["name"]
    return out


def woven(order, placed):
    """order: names, highest first; placed: places(). -> the names in the order they act."""
    out = list(order)
    for p in placed:
        low = [n.casefold() for n in out]; a = str(p.get("after") or "").casefold()
        out.insert(0 if not a else low.index(a) + 1 if a in low else len(out), p["name"])
    return out


def members(segments, start, end, name, targets=()):
    """The single ones of a group as they are told apart later: "Sniper 2", "Sniper triangle", or "H4" for a harengon. targets: names you set in this fight."""
    last = name.split()[-1]; low = re.escape(last); out = {}
    number = rf"(?:number |no\.? ?)?(?P<n>[1-9]|{'|'.join(_COUNT)})(?!\s*(?:damage|points?|feet|of|more|hit|to|spaces?))"
    rx = re.compile(rf"\b{low}\s+(?:{number}\b|(?P<s>{SHAPES})\b)|\b(?P<s2>{SHAPES})\s+{low}\b|\b(?P<c>[{''.join(sorted({name[0].upper(), last[0].upper()} - {'D'})) or '#'}])\s?(?P<d>[1-9])\b", re.I)
    for s in segments:
        if not start <= float(s["start"]) <= end:
            continue
        for m in rx.finditer(str(s.get("text") or "")):
            if m.group("c") and not m.group("c").isupper():
                continue
            n = m.group("n") or m.group("d")
            tag = str(_COUNT.get(n.lower(), n)) if n else (m.group("s") or m.group("s2")).lower()
            out.setdefault(f"{last} {tag}", float(s["start"]))
    for t in targets:
        if last.casefold() in str(t).casefold() and re.search(rf"\d|\b(?:{SHAPES})\b", str(t), re.I):   # "Sniper 2", not another spelling of the group
            out.setdefault(str(t), None)
    return out
