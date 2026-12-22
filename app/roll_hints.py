"""v2.84: what the lines around a roll say about it: a die named before the number, a total the sheet cannot reach, a
temporary bonus, a DC said earlier, who did not answer "everyone roll", two dice for advantage. Qt-free; tested in
tests/test_v284_rolls_reading.py.

Notes, flags and guesses only: nothing here changes a choice of yours or a number that was said."""
import bisect
import re

from .roll_finder import _DC_SAID, _NUM, _WOULD_HAVE, check_label, detect_check, number

CHECKS = ("skill", "check", "save")
ATTACKS = ("attack", "spell_attack", "unknown")
_fmt = lambda n: f"{'+' if n >= 0 else '-'} {abs(n)}"


def _texts(segments):
    return sorted(((float(s["start"]), str(s.get("text") or ""), s.get("speaker_id") or "") for s in segments), key=lambda x: x[0])


class Lines:
    """The transcript lines by time, looked through once for all rows (opening the roll finder must not get slower)."""

    def __init__(self, segments, dm=()):
        self.all, self.dm = _texts(segments), set(dm or ())
        self.dice = [(t, d) for t, text, _s in self.all for d in [named_die(text)] if d]
        self.temp = [(t, b) for t, text, _s in self.all for b in temp_bonuses(text)]
        self.dcs = [(t, n) for t, text, s in self.all if s in self.dm for n in [dc_in(text)] if n]
        self.fights = [(t, 1) for t, text, s in self.all if s in self.dm and _FIGHT.search(text)] if self.dcs else []
        self.bare = {t for t, text, s in self.all if s in self.dm and len(text.split()) <= 6} if self.dcs else set()
        self.asks = [(t, c) for t, text, s in self.all if s in self.dm and self.dcs for c in [detect_check(text)] if c]

    @staticmethod
    def between(items, a, b):
        times = [x[0] for x in items]
        return items[bisect.bisect_left(times, a):bisect.bisect_right(times, b)]


# ---- N63: damage halved, resisted or not taken ------------------------------------------------------------------
_HALVED = re.compile(r"\bhal(?:f|ve|ved) (?:the |that |of (?:the|that) )?(?:\w+ )?(?:damage|hit)\b|\bdamage is halved\b|\btakes? half\b|\bso half\b"
                     r"|\b(?:is|are|you|he|she|it|they)(?:'re|'s)? resist(?:s|ant)?\b|\bha(?:s|ve) resistance\b", re.I)
_NONE = re.compile(r"\bno damage\b|\btakes? none\b|\b(?:don'?t|doesn'?t|do not) take (?:any|the) damage\b|\bimmune\b", re.I)
LESS_WITHIN = 8.0


def less_damage(text, nxt=()):
    """'half damage or resistance' | 'no damage' | '' said after a damage number: in its own line behind the number, or in
    the lines of the next 8 seconds. nxt: those lines."""
    own = str(text or "")
    m = re.search(rf"\b{_NUM}\b", own, re.I)
    for part in ([own[m.end():]] if m else []) + list(nxt):
        if "?" in part:
            continue   # asked, not told
        if _NONE.search(part):
            return "no damage"
        if _HALVED.search(part):
            return "half damage or resistance"
    return ""


def less_note(start, text, lines):
    """(what, time) of less_damage for a damage row, or None."""
    after = Lines.between(lines.all, start + 0.01, start + LESS_WITHIN)
    own = less_damage(text)
    if own:
        return own, start
    for t, said, _s in after:
        if said.strip() == str(text or "").strip():
            continue   # its own line
        what = less_damage("", [said])
        if what:
            return what, t
    return None


# ---- where healing came from (N65) ----------------------------------------------------------------------------------
HEAL_SOURCES = (("Lay on Hands", r"\blay(?:s|ing)?[- ]on[- ]hands\b"), ("Healing Word", r"\bhealing word\b"), ("Mass Healing Word", r"\bmass healing word\b"),
                ("Cure Wounds", r"\bcure wounds\b"), ("Prayer of Healing", r"\bprayer of healing\b"), ("Aura of Vitality", r"\baura of vitality\b"),
                ("Second Wind", r"\bsecond wind\b"), ("Goodberry", r"\bgoodberr(?:y|ies)\b"), ("Potion of Healing", r"\b(?:healing|health) potions?\b|\bpotions? of (?:greater |superior )?healing\b"),
                ("Hit dice", r"\bhit di(?:ce|e)\b"), ("Healer's Kit", r"\bhealer'?s kit\b"))
_HEAL_RX = [(name, re.compile(rx, re.I)) for name, rx in HEAL_SOURCES]


def heal_source(start, lines, before=45.0, after=6.0):
    """(source, time) of a healing amount: the spell, feature, hit dice or item named nearest to it, or None."""
    best = None
    for t, text, _s in Lines.between(lines.all, start - before, start + after):
        for name, r in _HEAL_RX:
            if r.search(text) and (best is None or abs(t - start) <= abs(best[1] - start)):
                best = (name, t)
    return best


# ---- N41: a die named before the number -------------------------------------------------------------------------
_DIE_ASKED = re.compile(r"\b(?:roll|rolls|rolling|give me|need|grab)\b[^.?!]{0,24}?\b(?:(?P<n>\d|a|an|one|two|three|four)\s*)?d\s?(?P<s>4|6|8|10|12|100)\b(?P<rest>[^.?!]*)", re.I)
DIE_WITHIN = 20.0


def named_die(text):
    """(count, sides) of a die someone is asked to roll ("roll me a d8", "I need to D8 twice"), or None. A line that
    tells of damage or of a d20 as well is left alone."""
    if re.search(r"\bdamage\b|\bd\s?20\b", text, re.I):
        return None
    m = _DIE_ASKED.search(text)
    if not m or re.match(r"\s*(?:plus|\+|to\b|on\b)", m.group("rest") or "", re.I):
        return None
    return number(m.group("n") or "1") or 1, int(m.group("s"))


def die_flag(row, lines):
    """A plain number within 20 s of "roll me a d8", put on a check or an unknown roll: likely that die, not a d20."""
    r = row.get("result") or {}
    if r.get("kind") != "d20" or r.get("bonus") is not None or r.get("nat") or r.get("total") is None or row["check"][0] not in CHECKS + ("unknown",):
        return ""
    t = float(row["start"])
    near = Lines.between(lines.dice, t - DIE_WITHIN, t - 0.01)
    if not near:
        return ""
    at, (count, sides) = near[-1]
    if any(at < a <= t for a, _c in lines.asks_after(at, t)):
        return ""   # a d20 check was asked for after the die
    die = f"{count if count > 1 else 1}d{sides}"
    if r["total"] > count * sides:
        return f"{r['total']} is more than the {die} asked for just before can give: misheard, or another roll?"
    what = "" if row["check"][0] == "unknown" else f", not the {check_label(row['check'])}"
    asked = f"{count}d{sides}" if count > 1 else f"a d{sides}"
    return f"{asked} was asked for {int(t - at)} s before: this is likely that die{what} (if so, choose Ignore this number)"


def _asks_after(self, a, b):
    """d20 asks said by anyone in (a, b] (looked up only where a die was named)."""
    out = []
    for t, text, _s in Lines.between(self.all, a + 0.01, b):
        c = detect_check(text)
        if c and c[0] in CHECKS + ("initiative", "attack", "spell_attack"):
            out.append((t, c))
    return out


Lines.asks_after = _asks_after


# ---- N42 and #17: a total out of reach, and temporary bonuses ------------------------------------------------------
_TEMP = [("Guidance", 4, re.compile(r"\bguidance\b", re.I)),
         ("Bless", 4, re.compile(r"\b(?:cast(?:s|ing)?|have|has|got|with|from|the|concentrating on|under)\s+(?:the\s+)?bless(?:ed)?\b(?!\s+(?:you|him|her|them|me|us|your|his)\b)|\bbless spell\b", re.I)),
         ("Bardic Inspiration", 12, re.compile(r"\bbardic\b|\binspiration (?:die|dice)\b", re.I)),
         ("Emboldening Bond", 4, re.compile(r"\bemboldening\b", re.I)),
         ("Flash of Genius", 5, re.compile(r"\bflash of genius\b", re.I)),
         ("Guided Strike", 10, re.compile(r"\bguided strike\b", re.I))]
_NOT_HAD = re.compile(r"\b(?:no|not|don'?t have|do not have|haven'?t|without|never)\b[^.?!]{0,16}$", re.I)
TEMP_BEFORE, TEMP_AFTER = 60.0, 10.0


def temp_bonuses(text):
    """[(name, the most it adds)] of the temporary bonuses talked of in a line."""
    out = []
    for name, most, rx in _TEMP:
        m = rx.search(text)
        if m and not _NOT_HAD.search(text[:m.start()]):
            out.append((name, most))
    return out


def temp_near(row, lines):
    """(name, most, time) of the temporary bonus talked of last around this roll, or None."""
    t = float(row["start"])
    near = Lines.between(lines.temp, t - TEMP_BEFORE, t + TEMP_AFTER)
    return (near[-1][1][0], near[-1][1][1], near[-1][0]) if near else None


def temp_note(row, near):
    """The Note when a temporary bonus explains what the sheet does not: "temporary bonus: Guidance …", or ""."""
    r, opts = row.get("result") or {}, list((row.get("info") or {}).get("options") or {})
    if not near or not opts or r.get("kind") != "d20" or r.get("nat") or row["check"][0] == "unknown":
        return ""
    name, most, _t = near
    if r.get("bonus") is not None:
        over = [r["bonus"] - b for b in opts]
        over = min((o for o in over if 1 <= o <= most), default=None)
        if r["bonus"] in opts or over is None:
            return ""
        return f"temporary bonus: said {r['bonus']:+d}, sheet {r['bonus'] - over:+d}; {name} (up to +{most}) can be the {over}"
    if r.get("total") is None or any(1 <= r["total"] - b <= 20 for b in opts):
        return ""
    over = r["total"] - 20 - max(opts)
    return f"temporary bonus: {r['total']} is {over} over 20 {_fmt(max(opts))}; {name} (up to +{most}) can be the rest" if 1 <= over <= most else ""


def best_bonus(row):
    """The highest bonus the sheet has for this kind of roll, or None when it has nothing to compare with."""
    opts, sheet = list((row.get("info") or {}).get("options") or {}), row.get("summary") or {}
    if row["check"][0] in ATTACKS and sheet:   # which weapon or spell is a guess: the best of all of them
        opts += [w["attack"] for w in sheet.get("weapons") or [] if isinstance(w.get("attack"), int)]
        opts += [s["attack"] for s in sheet.get("spellcasting") or [] if isinstance(s.get("attack"), int)]
    if row["check"][0] == "unknown" and sheet:
        for part in ("skills", "saves"):
            opts += [v["bonus"] for v in (sheet.get(part) or {}).values() if isinstance(v, dict) and isinstance(v.get("bonus"), int)]
    return max(opts) if opts else None


def reach_flag(row, near=None):
    """A d20 total above 20 + the best bonus on the sheet of the character in Who."""
    r = row.get("result") or {}
    if r.get("kind") != "d20" or r.get("nat") or r.get("total") is None or row.get("kind") != "roll":
        return ""
    best = best_bonus(row)
    if best is None or r["total"] <= 20 + best + (near[1] if near else 0):
        return ""
    who = str(row.get("character") or row.get("player") or "this character").split(" ")[0]
    what = "" if row["check"][0] == "unknown" else f" on {check_label(row['check'])}"
    return f"{r['total']} is out of reach for {who}{what} (20 {_fmt(best)} = {20 + best}): someone else's roll, another check, or misheard?"


# ---- N46: a DC said once, used for the tries after it ---------------------------------------------------------------
_DC_TALK = re.compile(r"\b(?:with a DC of|can|spell save|your DC|once per|target creature|whenever|while)\b", re.I)
_FIGHT = re.compile(r"\b(?:hits?|miss(?:es)?|turn order|initiative)\b", re.I)
DC_LASTS = 180.0


def dc_in(text):
    m = _DC_SAID.search(text)
    n = number(m.group("n")) if m else None
    return n if n and 5 <= n <= 30 and not _DC_TALK.search(text) else None


def dc_for(row, lines):
    """(DC, time) the DM said for this try, or None. The DC belongs to the check asked for beside it: a roll for another
    check, or after another check was asked for or the fight went on, does not take it. Attacks, the DM's own rolls and
    creatures' rolls never do."""
    r, kind = row.get("result") or {}, row["check"][0]
    if (kind not in CHECKS + ("unknown",) or r.get("kind") != "d20" or r.get("total") is None or row.get("npc") or row.get("dm_attack")
            or row.get("sid") in lines.dm):
        return None
    t = float(row["start"])
    said = Lines.between(lines.dcs, t - (DC_LASTS if kind != "unknown" else DC_LASTS / 2), t)
    if not said:
        return None
    at, dc = said[-1]
    checks = [(a, c) for a, c in Lines.between(lines.asks, at - 60, t) if c[0] in CHECKS and c[1]]
    before, after = [c for a, c in checks if a <= at], [(a, c) for a, c in checks if a > at]
    owner = before[-1] if before else after[0][1] if after and after[0][0] <= at + 20 else None
    if any(c != owner for _a, c in after) or Lines.between(lines.fights, at + 0.01, t):
        return None
    if owner is None:
        return (dc, at) if kind == "unknown" and at in lines.bare else None
    return (dc, at) if kind == "unknown" or tuple(row["check"]) == tuple(owner) else None


# ---- N47: "everyone roll" --------------------------------------------------------------------------------------------
_EVERYONE = re.compile(r"\b(?:every(?:one|body)|all of (?:you|yous)|(?:you|yous|you'?re|you guys)(?:\s+\w+){0,4}\s+all|all\s+(?:roll|make|give)|"
                       r"each of you|the whole party)\b", re.I)


def everyone_asked(text):
    """True for an ask to the whole table ("I need you all to make a wisdom save", "a con save from everyone")."""
    return bool(_EVERYONE.search(text or "")) and not re.search(r"\bdoes everyone\b", text or "", re.I)


def not_heard(present, heard):
    """The characters present whose answer was not heard, in the order given. Names match by first name."""
    first = lambda n: str(n or "").casefold().split(" ")[0]
    got = {first(h) for h in heard if h}
    return [p for p in present if first(p) not in got]


# ---- N45, N49, N51 ----------------------------------------------------------------------------------------------------
PAIR_WITHIN = 8.0


def second_dice(rows, lines):
    """{row key: key of the row that counts}: two plain numbers by one character for one roll with advantage or
    disadvantage, said within 8 s ("Eight, that was." "Nah, twenty."): one roll, the higher or the lower counts.
    Rows you set yourself, or that answer another die ("roll a d8 twice"), are left alone."""
    out, last = {}, {}
    for x in sorted((x for x in rows if x.get("type") == "roll" and not x.get("dm_attack")), key=lambda x: float(x["start"])):
        r = x.get("result") or {}
        if (r.get("kind") != "d20" or r.get("bonus") is not None or r.get("nat") or r.get("total") is None or x.get("manual") or x.get("checked")
                or x.get("repeat") or x.get("reroll") or x.get("adv") not in ("adv", "dis") or x["check"][0] in ("initiative", "damage", "death")):
            continue
        y, me = last.get(x["event"]["start"]), (x.get("character") or x.get("player") or "")
        if (y is not None and me and me == (y.get("character") or y.get("player")) and float(x["start"]) - float(y["start"]) <= PAIR_WITHIN
                and max(r["total"], y["result"]["total"]) <= 30 and abs(r["total"] - y["result"]["total"]) > 1 and not die_flag(x, lines)):
            a, b = (x, y) if (r["total"] > y["result"]["total"]) == (x["adv"] == "adv") else (y, x)
            out[b["key"]] = a["key"]
            last.pop(x["event"]["start"])
            continue
        last[x["event"]["start"]] = x
    return out


def pair_used(result, adv):
    """"I rolled a two and a three": the higher with advantage, the lower with disadvantage, else as said first."""
    pair = result.get("pair")
    if not pair:
        return result, ""
    if adv not in ("adv", "dis"):
        return result, f"two dice said: {pair[0]} and {pair[1]} (set Adv / Dis to use the higher or the lower)"
    total = (max if adv == "adv" else min)(pair)
    return dict(result, total=total), f"two dice said: {pair[0]} and {pair[1]}, the {'higher' if adv == 'adv' else 'lower'} counts"


def contest_winner(mine, theirs):
    """('pass' | 'fail', words) from both totals of a contest; a tie goes to the roller (as contest_outcome)."""
    theirs = [n for n in theirs if n is not None]
    if mine is None or not theirs:
        return "", ""
    best = max(theirs)
    return ("pass" if mine >= best else "fail"), f"{mine} against {best}" + (": a tie, and if it meets it beats" if mine == best else "")
