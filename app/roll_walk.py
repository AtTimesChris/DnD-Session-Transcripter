"""v2.121: going through a session's rolls by keyboard and ear. Qt-free: which name a typed word means, and what to play for the next row."""

RUNS_ON = 120.0   # rows less than this apart are heard in one go: a roll nobody has a row for is said in between
ASK_BEFORE = 40.0   # the ask is played too when it was said at most this long before the number
AFTER = 3.0       # and what is said straight after

# what is corrected most, first
COMMON = ("Attack roll", "Spell attack", "Damage", "DM attack", "Damage taken", "Initiative", "Saving throw", "Perception check", "Stealth check")


def in_order(names):
    """The kinds corrected most first, then the others as they are."""
    return [n for n in COMMON if n in names] + [n for n in names if n not in COMMON]


def matches(names, typed):
    """The names whose words begin with the words typed ("dm", "perc", "wis sa"), those that begin with it first."""
    words = str(typed or "").casefold().split()
    if not words:
        return list(names)
    fits = [n for n in names if all(any(w.startswith(t) for w in n.casefold().replace("/", " ").split()) for t in words)]
    return sorted(fits, key=lambda n: not n.casefold().startswith(words[0]))


def listed_name(text, names):
    """The name as it is listed when only the capitals differ ("mira" was another person than "Mira" in the figures)."""
    text = str(text or "").strip()
    return next((n for n in names if n and n.casefold() == text.casefold()), text)


def span(row, kids=()):
    """(start, end) of what belongs to one row: with the rows folded under it, or with its ask."""
    a, b = float(row["start"]), float(row["end"])
    for k in kids:
        a, b = min(a, float(k["start"])), max(b, float(k["end"]))
    ask = (row.get("event") or {}).get("start")
    if row.get("type") == "roll" and ask is not None and 0 < a - float(ask) <= ASK_BEFORE:
        a = float(ask)
    return a, b


def next_span(a, b, at=None, own=None):
    """What to play for a row at a to b. own: where its number is (a when not given; the ask before it can have been heard already). at: where the sound of the row before is now (None: it was not played): less than RUNS_ON before a the sound
    runs on from there, so nothing said in between is left out. -> (start, end, runs on)."""
    if at is not None and at <= (a if own is None else own) and a - at < RUNS_ON:
        return at, b + AFTER, True
    return a, b + AFTER, False
