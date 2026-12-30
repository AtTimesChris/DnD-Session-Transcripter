"""v2.84 (N131 / #23): a creature's Armour Class and Hit Points from the campaign's own imported books, for the names you set
under Target / by. Book facts are always shown as the book's, apart from what the hits and misses at the table show: a
DM may change a creature. Offline, Qt-free; tested in tests/test_v284_reviewing.py."""
import re

_AC = re.compile(r"\bArmou?r Class\W{1,8}(\d{1,2})", re.I)
_HP = re.compile(r"\bHit Points\W{1,8}(\d{1,4})", re.I)
_SMALL = {"of", "the", "and", "in", "a", "an", "to", "with"}


def plain_name(name):
    """The creature's name as a book heads it: without a note in brackets or a number ("Bog Rat 2 (the big one)")."""
    name = re.sub(r"\(.*?\)|\[.*?\]", " ", str(name or ""))
    return " ".join(re.sub(r"[\s#]*\d+\s*$", "", " ".join(name.split())).split())


def _spellings(name):
    title = " ".join(w if i and w in _SMALL else w[:1].upper() + w[1:] for i, w in enumerate(name.lower().split()))
    return list(dict.fromkeys(n for n in (name, title) if n))


def _block(text, name):
    """(ac, hp) of the stat block headed exactly `name` in a book's text, or None."""
    for spelling in _spellings(name):
        at = text.find("# " + spelling)
        while at >= 0:
            end = text.find("\n", at)
            head = text[at + 2:end if end >= 0 else len(text)]
            if not head[len(spelling):].strip(" *#\r"):
                part = text[end:end + 600] if end >= 0 else ""
                nxt = re.search(r"^>?\s*#+ ", part[1:], re.M)
                part = part[:nxt.start() + 1] if nxt else part
                ac, hp = _AC.search(part), _HP.search(part)
                if ac and hp:
                    return int(ac.group(1)), int(hp.group(1))
            at = text.find("# " + spelling, at + 2)
    return None


_TYPES = ("Acid", "Bludgeoning", "Cold", "Fire", "Force", "Lightning", "Necrotic", "Piercing", "Poison", "Psychic", "Radiant", "Slashing", "Thunder")
_LINE = {"resists": re.compile(r"\*\*(?:Damage )?Resistances\*\*\s*([^\n]+)", re.I), "vulnerable": re.compile(r"\*\*(?:Damage )?Vulnerabilities\*\*\s*([^\n]+)", re.I),
         "immune": re.compile(r"\*\*(?:Damage )?Immunities\*\*\s*([^\n]+)", re.I)}
_ABILITIES = re.compile(r"\|\s*STR\s*\|\s*DEX\s*\|[^\n]*\n[^\n]*\n>?\s*\|[^|\n]*\|\s*\d+\s*\(([+\-\u2212]?\d+)\)", re.I)


def creature(books, name):
    """v2.132: {"dex", "resists", "vulnerable", "immune", "book"} of a creature from the first book that has its stat block, or None.
    Weapon damage it only resists from nonmagical attacks (2014) is left out: whether a weapon is magical is not known here."""
    plain = plain_name(name)
    if len(plain) < 3:
        return None
    for book, text in books:
        there = _headings(book, text or "")
        for spelling in _spellings(plain):
            if spelling not in there:
                continue   # v2.148: looking through a whole book for each name took 0.3 s
            for m in re.finditer(r"(?m)^>?\s*#+ " + re.escape(spelling) + r"[ *\r]*$", text or ""):
                part = text[m.end():m.end() + 2500]
                nxt = re.search(r"(?m)^>?\s*#+ ", part)
                part = part[:nxt.start()] if nxt else part
                if not _AC.search(part):
                    continue
                dex, out = _ABILITIES.search(part), {"book": book}
                out["dex"] = int(dex.group(1).replace("\u2212", "-")) if dex else None
                for k, rx in _LINE.items():
                    said = " ".join(x for m2 in rx.finditer(part) for x in m2.group(1).split(";") if "nonmagical" not in x.casefold())
                    out[k] = [t for t in _TYPES if re.search(rf"\b{t}\b", said, re.I)]
                return out
    return None


_KEPT = {}
_HEADS = {}


def _headings(book, text):
    """Every heading of a book, as creature() looks for them; found once."""
    key = (book, len(text), hash(text))
    if key not in _HEADS:
        _HEADS[key] = {m.group(1).rstrip(" *\r") for m in re.finditer(r"(?m)^>?\s*#+ (.+)$", text)}
    return _HEADS[key]


def creature_names(books):
    """v2.133: the names of every creature with a stat block, in the order of the books given ([(book, text)])."""
    out = []
    for book, text in books:
        key = (book, len(text or ""))
        if key not in _KEPT:
            _KEPT[key] = [m.group(1).strip(" *") for m in re.finditer(r"(?m)^>?\s*#+ ([A-Z][^\n#|]{2,48}?)[ *\r]*$(?=[\s\S]{0,260}?\*\*Armou?r Class\*\*)", text or "")]
        out += [n for n in _KEPT[key] if not re.search(r"\b(?:actions?|reactions?|traits?|features?|statistics|stat blocks?)$", n, re.I)]
    return list(dict.fromkeys(out))


def find_blocks(books, names):
    """books: [(book's name, text)] in the order they are trusted. -> {name as given: [(ac, hp, book)]}, one entry per
    different pair of figures."""
    out, wanted = {}, {n: plain_name(n) for n in names if len(plain_name(n)) > 2}
    for book, text in books:
        for name, plain in wanted.items():
            found = _block(text or "", plain)
            if found and not any(found == (a, h) for a, h, _b in out.get(name, ())):
                out.setdefault(name, []).append((*found, book))
    return out


def against_book(rows, target, ac):
    """Attacks on the target whose Hit / Miss cannot be right with the book's AC: [(time, total, outcome)]."""
    low, out = str(target).casefold(), []
    for r in rows:
        if (r.get("kind") == "roll" and r.get("check_kind") in ("attack", "spell_attack") and r.get("role") != "DM"
                and str(r.get("vs") or "").casefold() == low and isinstance(r.get("total"), int) and not r.get("nat")):
            if (r.get("outcome") == "pass" and r["total"] < ac) or (r.get("outcome") == "fail" and r["total"] >= ac):
                out.append((float(r.get("start") or 0), r["total"], r["outcome"]))
    return out


def book_text(blocks, entry, rows):
    """What the books say of an enemy line of the Combat table, and where the table disagrees with it."""
    if not blocks:
        return ""
    parts = ["book: " + " or ".join(f"AC {a}, {h} HP ({b})" for a, h, b in blocks)]
    if len(blocks) == 1:
        ac, hp, _b = blocks[0]
        odd = against_book(rows, entry["target"], ac)
        if odd:
            parts.append("does not fit that AC: " + ", ".join(f"{'hit' if o == 'pass' else 'miss'} with {n}" for _t, n, o in odd[:4]) + " ⚑")
        if entry.get("damage") and entry["damage"] > hp:
            parts.append(f"{entry['damage']} damage on {hp} HP" + ("" if entry.get("killed_by") else ": dead, or more than one of them ⚑"))
    return " · ".join(parts)
