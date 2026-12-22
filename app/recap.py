"""v2.86: a short recap from the points you kept, written by the model on this PC (Qt-free).

Two steps, because a small model that shortens a whole list joins points that do not belong together (DESIGN_NOTES, "Recap"):
1. choose: it names the numbers of the points the group must remember, a third of the session at a time so the end counts too;
2. past: it puts each chosen point in the past tense, and nothing else. One point is one sentence, with that point's time.
What a sentence says that its point does not (a name, a number) is marked, never hidden."""
import re

from .points_text import _GAME_WORDS, _numbers, points_text

FEWEST = 3            # kept points: with less there is nothing to choose
MOST = 12             # sentences
CHARACTERS = 100000   # of the whole list: a third of it, about 8,000 tokens, goes in one question of at most 16,384
AT_ONCE = 4           # lines put in the past tense in one question: with twelve it left most of them as they were
_SMALL = set("""the a an they their he she it its his her then after before when while and but in on at to of with from as by for both all one two three
four five six seven eight nine ten later finally meanwhile during this that these those there some""".split())


def sentences_for(n):
    """How many sentences for n kept points."""
    return max(2, min(MOST, round(n * 0.6)))


def fit(points, characters=CHARACTERS):
    """The points that fit (a third of them in one question), and how many are left out: rolls and other small things first, then every so many."""
    out = sorted(points, key=lambda p: p["start"])
    for kinds in (("Roll",), ("Other",)):
        if len(points_text(out)) > characters:
            out = [p for p in out if p["kind"] not in kinds]
    size = len(points_text(out))
    if size > characters:
        keep = max(1, int(len(out) * characters / size))
        out = [out[int(i * len(out) / keep)] for i in range(keep)]
    return out, len(points) - len(out)


def parts(points):
    """[(name of the part, its points, how many to choose)]: asked in one go the model tells the beginning and forgets the end."""
    n = sentences_for(len(points))
    if n < 6:
        return [("", points, n)]
    k, m = len(points), n // 3
    return [("first", points[:k // 3], m), ("second", points[k // 3:2 * k // 3], m), ("last", points[2 * k // 3:], n - 2 * m)]


def choose_request(points, n, party=(), part=""):
    """What to ask to have n points chosen. party: the players' characters."""
    return ("Below are numbered points of what happened in " + (f"the {part} part of " if part else "") + "one Dungeons & Dragons session: number. kind | who | what.\n"
            + (f"The players' characters are {', '.join(party)}; together they are the party.\n" if party else "")
            + f"\nChoose the {n} points the group must remember before the next session.\n"
            "Choose first: a deal, promise, request or deadline; what somebody wants from the party; what they learned about their goal, an enemy or a danger; who joined, died, was freed, taken or "
            "betrayed; an important thing won, stolen or lost; a plan for what comes next; how a big fight ended; how they got to a new place.\n"
            "Do not choose: a single attack, spell or dice roll, damage, food and drink, scenery, jokes, small finds, a contest that changed nothing, what the DM says about running the game.\n"
            + ("The last one you choose tells where the party was when the session stopped.\n" if part in ("", "last") else "")
            + f"Answer with the {n} numbers only, separated by commas.\n\nPOINTS\n" + "\n".join(f"{i}. {p['kind']} | {p['who'] or '?'} | {_one(p)}" for i, p in enumerate(points, 1)))


def chosen(answer, points, n):
    """The points the answer names, in the order of the session, never more than n (then the first ones and the last). Fewer when it named fewer.
    "The 4 points are: 3, 6, 9" and "1. 3" on lines of their own are understood."""
    text = str(answer or "")
    rows = [re.match(r"\s*\d+\s*[.):]\s*(\d+)\b", l) for l in text.splitlines() if l.strip()]
    lists = re.findall(r"\d+(?:\s*(?:,|;|and|&)+\s*\d+)+", text)
    found = [m.group(1) for m in rows if m] if sum(bool(m) for m in rows) > 1 else re.findall(r"\d+", max(lists, key=len) if lists else text)
    numbers = list(dict.fromkeys(int(x) for x in found if 1 <= int(x) <= len(points)))
    if len(numbers) > n:
        numbers = numbers[:n - 1] + [max(numbers[n - 1:])]
    return [points[i - 1] for i in sorted(numbers)]


def past_request(points):
    return ("Put each numbered line below in the past tense. Change the verbs and nothing else: every name, number and other word stays, no line is joined with another, nothing is added.\n\n"
            "Only a line that says \"will\" is about later: \"will go\" becomes \"planned to go\", never \"went\".\n\n"
            "Example\n1 | Brom finds a key, says it is his and leaves; the guard, who wants gold, is angry.\n2 | The party will take the boat, and Lyra sets off for the tower.\n"
            "3 | The village lies by a swamp and shelters smugglers.\nbecomes\n1 | Brom found a key, said it was his and left; the guard, who wanted gold, was angry.\n"
            "2 | The party planned to take the boat, and Lyra set off for the tower.\n3 | The village lay by a swamp and sheltered smugglers.\n\n"
            "Answer with the changed lines only, each on a line of its own, starting with its number.\n\nLINES\n" + "\n".join(f"{i} | {_one(p)}" for i, p in enumerate(points, 1)))


def past(answer, points):
    """[{"start", "text", "id" of the point, "of": its own words}], one for each point: the model's line, or the point's own words where it gave none or something else."""
    got = {}
    for line in re.sub(r"[*`]+", "", str(answer or "")).splitlines():
        m = re.match(r"\s*(\d{1,2})\s*[|.):]\s*(?:\|\s*)?(.+)", line)
        if m and 1 <= int(m.group(1)) <= len(points):
            got.setdefault(int(m.group(1)), " ".join(m.group(2).split()).strip(" |"))
    out = []
    for i, p in enumerate(points, 1):
        text, own = got.get(i, ""), _one(p)
        if not 0.5 <= len(text.split()) / max(1, len(own.split())) <= 1.6:   # left half of it out, or added a story
            text = own
        out.append({"start": p["start"], "id": p.get("id"), "of": own, "text": text + ("" if text[-1:] in ".!?\"”" else ".")})
    return out


def _one(p):
    return " ".join(str(p["text"]).split())


def _names(text):
    """Capitalised words that are not only there because a sentence starts: {folded: as written}."""
    out = {}
    for m in re.finditer(r"[^\W\d_][\w'’]*", text):
        if not any(c.isupper() for c in m.group(0)):
            continue
        w = re.sub(r"['’]s?$", "", m.group(0)); start = not text[:m.start()].strip() or text[:m.start()].rstrip()[-1:] in ".!?"
        if len(w) > 2 and w.casefold() not in _GAME_WORDS and not (start and w.casefold() in _SMALL):
            out[w.casefold()] = w
    return out


def check(line, points):
    """What in a sentence cannot be traced to its point, or "": the time, a name, a number; or a name of the point that is gone."""
    at = [i for i, p in enumerate(points) if (p.get("id") == line["id"] if line.get("id") else abs(p["start"] - line["start"]) < 1.0)]
    if not at:
        return "Its point is no longer one you keep"
    if line.get("of") and line["of"] not in [_one(points[i]) for i in at]:
        return "Its point was changed after the recap was written"
    said = lambda ps: " ".join(f"{p['who']} {p['text']}" for p in ps)
    here, everywhere = said(points[i] for i in at), said(points)
    words = lambda t: {re.sub(r"['’]s?$", "", w).casefold() for w in re.findall(r"[^\W_][\w'’]*", t)}
    mine, all_words = words(here), words(everywhere)
    strange, moved = [], []
    for key, name in _names(line["text"]).items():
        if key in mine:
            continue
        first = line["text"].startswith(name)
        if key in all_words:
            if not first or any(key in {k for k in _names(p["text"] + " " + p["who"])} for p in points):
                moved.append(name)
        elif not first:   # the first word of a sentence is often just a word
            strange.append(name)
    numbers = [str(n) for n in sorted(_numbers(line["text"]) - _numbers(here)) if n > 1]
    gone = [n for k, n in _names(" ".join(points[i]["text"] for i in at)).items() if k not in words(line["text"])] if len(at) == 1 else []
    parts = []
    if gone:
        parts.append(", ".join(gone[:3]) + ": in the point, not in the sentence")
    if strange:
        parts.append(", ".join(strange[:3]) + ": in none of your points")
    if moved + numbers:
        parts.append(", ".join((moved + numbers)[:3]) + ": not in the point at this time")
    return "; ".join(parts)


def as_text(lines):
    """The sentences as running text, a new paragraph after five."""
    texts = [l["text"].strip() for l in lines if l["text"].strip()]
    return "\n\n".join(" ".join(texts[i:i + 5]) for i in range(0, len(texts), 5) if texts[i:i + 5])


def write(points, asker, party=(), tell=None):
    """asker(text) -> the model's answer; tell(i, n, what) before each question. -> {"lines": [{"start", "text", "doubt"}], "points", "left_out"}."""
    kept, left_out = fit(points)
    todo, some, at = parts(kept), [], 0
    steps = len(todo) + -(-sum(n for _name, _p, n in todo) // AT_ONCE)

    def step(what):
        nonlocal at
        if tell:
            tell(min(at, steps - 1), steps, what)
        at += 1
    for name, part, n in todo:
        step("choosing what matters")
        some += chosen(asker(choose_request(part, n, party, name)), part, n)
    if not some:
        raise ValueError("The model did not choose any of your points.")
    lines = []
    for i in range(0, len(some), AT_ONCE):
        step("writing")
        lines += past(asker(past_request(some[i:i + AT_ONCE])), some[i:i + AT_ONCE])
    for l in lines:
        l["doubt"] = check(l, kept)
    return {"lines": lines, "points": len(kept), "left_out": left_out}
