"""v2.136: words that only sound like a name or a spell ("rare frost" for Ray of Frost, "brogadan" for Brogdan), for Correct names. Qt-free.

The other rules there compare spellings and capitals; Whisper often writes a name as ordinary words that sound the same. Here a word, or up to four
words in a row, is written down in rough English sounds and compared with the campaign's names and the character sheets. Measured on Reviewed lines
of six sessions about 4 in 10 were right, so these are only offered: listed last, never ticked, also not by "Tick all shown"."""
import re

SINGLE, SEVERAL = 0.20, 0.15   # how far apart the sounds may be (0 = the same) for one word, and for several
RARE = 3                       # one word: written in lower case at most this often in the campaign, or it is an ordinary word
OFTEN = 5                      # and a group of words said more often than this in one session is simply what they say
_WORD = re.compile(r"[A-Za-z][A-Za-z'’]*")
_STOP = set("a an the and or of to in on at for is it its i im you he she they we was so as that this with but if my your his her be do did just like oh yeah no not are were have has had "
            "get got up out off me them these those there here what which who when then than all one two some any can will would could too".split())
_RULES = [("tion", "Sn"), ("sion", "Zn"), ("tious", "Ss"), ("cious", "Ss"), ("cial", "Sl"), ("ture", "Cr"), ("dge", "J"), ("tch", "C"), ("sch", "sk"), ("igh", "Y"), ("eigh", "A"),
          ("ough", "O"), ("augh", "of"), ("wh", "w"), ("wr", "r"), ("kn", "n"), ("gn", "n"), ("mb$", "m"), ("ph", "f"), ("sh", "S"), ("ch", "C"), ("th", "T"), ("ck", "k"), ("qu", "kw"),
          ("ng", "N"), ("x", "ks"), ("ce", "s"), ("ci", "si"), ("cy", "sY"), ("ge$", "J"), ("gi", "Ji"), ("oo", "U"), ("ou", "W"), ("ow", "W"), ("oi", "O"), ("oy", "O"), ("ee", "E"),
          ("ea", "E"), ("ie", "E"), ("ei", "E"), ("ai", "A"), ("ay", "A"), ("au", "o"), ("aw", "o"), ("oa", "O"), ("oe", "O"), ("er", "R"), ("ir", "R"), ("ur", "R"), ("or", "oR"),
          ("ar", "aR"), ("gg", "g"), ("c", "k"), ("q", "k"), ("y$", "E"), ("^y", "y"), ("y", "i")]
_LETTERS = "aeiouAEIOUYWRbpdtgkfvTszSZCJmnNlrwyh"
_AT = {c: i for i, c in enumerate(_LETTERS)}
_VOWELS = set("aeiouAEIOUYW")
_ALIKE = [set(g) for g in ("bp", "dtT", "gk", "fvT", "szT", "SZCJs", "mnN", "lwr", "Rr")]
_LONG = 20


def _clean(word):
    return re.sub(r"[^a-z]", "", str(word).casefold())


def sounds(words):
    """The words written as they sound, in one string: "rare frost" and "ray of frost" come close."""
    out = ""
    for w in map(_clean, words):
        if len(w) > 3 and w.endswith("e") and w[-2] not in "aeiouc":
            w = w[:-1]
        if len(w) > 4 and w.endswith("ed") and w[-3] not in "td":
            w = w[:-2] + "d"
        i = 0
        while i < len(w):
            for a, b in _RULES:
                if a[0] == "^":
                    if i == 0 and w.startswith(a[1:]):
                        out += b; i += len(a) - 1; break
                elif a[-1] == "$":
                    if w[i:] == a[:-1]:
                        out += b; i = len(w); break
                elif w.startswith(a, i):
                    out += b; i += len(a); break
            else:
                out += w[i]; i += 1
    return re.sub(r"(.)\1+", r"\1", out)


def _tables():
    import numpy as np
    n = len(_LETTERS); cost = np.ones((n + 1, n + 1), np.float32)
    for a in _LETTERS:
        for b in _LETTERS:
            cost[_AT[a], _AT[b]] = (0 if a == b else .35 if a in _VOWELS and b in _VOWELS else .45 if (a in _VOWELS and b == "R") or (b in _VOWELS and a == "R")
                                    else .4 if any(a in g and b in g for g in _ALIKE) else 1)
    gap = np.array([.45 if a in _VOWELS else .35 if a in "hywR" else .8 for a in _LETTERS] + [0], np.float32)
    return np, cost, gap


def _coded(np, texts):
    out = np.full((len(texts), _LONG), len(_LETTERS), np.int64)
    for r, s in enumerate(texts):
        for c, ch in enumerate(s[:_LONG]):
            out[r, c] = _AT.get(ch, len(_LETTERS))
    return out, np.array([min(len(s), _LONG) for s in texts])


def _distances(np, cost, gap, heard, lengths, target):
    """How far each heard group is from one name, 0 (the same) to 1."""
    codes = [_AT[c] for c in target if c in _AT]
    before = np.concatenate([np.zeros((len(heard), 1), np.float32), np.cumsum(gap[heard], 1)], 1)
    for t in codes:
        now = np.empty_like(before); now[:, 0] = before[:, 0] + gap[t]
        best = np.minimum(before[:, :-1] + cost[heard, t], before[:, 1:] + gap[t])
        for j in range(1, heard.shape[1] + 1):
            now[:, j] = np.minimum(best[:, j - 1], now[:, j - 1] + gap[heard[:, j - 1]])
        before = now
    return before[np.arange(len(heard)), lengths] / np.maximum(np.maximum(lengths, len(codes)), 1)


def _same_word(heard, name):
    """Only written another way: "short sword", "misty steps", "identified"."""
    a, b = _clean(heard), _clean(name)
    return a.rstrip("s") == b.rstrip("s") or (a.startswith(b) and len(a) - len(b) <= 3) or (b.startswith(a) and len(b) - len(a) <= 2)


def find(segments, index, lower_counts, sheet=(), taken=(), step=lambda n, of: None):
    """segments, index: as name_review.find_suggestions. lower_counts: {word: how often the campaign's transcripts have it in lower case}. sheet: names on
    the character sheets. taken: the suggestions made already (nothing is offered twice for the same words). -> suggestions of kind "sound"; Reviewed
    lines are left alone."""
    try:
        np, cost, gap = _tables()
    except ImportError:
        return []
    names = {}
    for n in (*index.canonical, *sheet):
        n = str(n or "").strip(); parts = n.split()
        if n and not re.search(r"\d", n) and len(_clean(n)) >= 5 and len(parts) <= 5:
            names.setdefault(n.casefold(), (n, sounds(parts), len(parts)))
    right = {_clean(n) for n in names} | {_clean(w) for w in index.correct_words} | {_clean(w) for w in index.known_words}
    busy, places = {}, {}
    for t in taken:
        busy.setdefault(t["edit_id"], []).append((t["offset"], t["offset"] + t["length"]))
    rows = [s for s in segments if not s.get("speaker_confirmed")]
    for r, seg in enumerate(rows):
        if r % 100 == 0:
            step(r + 1, len(rows))
        text = str(seg.get("text") or ""); words = [(m.group(0), m.start(), m.end()) for m in _WORD.finditer(text)]
        for i in range(len(words)):
            for n in range(1, 5):
                run = words[i:i + n]
                if len(run) < n or (n > 1 and re.search(r"[^\s'’-]", text[run[-2][2]:run[-1][1]])):
                    break   # words with a full stop or comma between them are not one name
                key = tuple(_clean(w) for w, _a, _b in run)
                if n == 1:
                    ok = len(key[0]) >= 4 and key[0] not in _STOP and lower_counts.get(key[0], 0) <= RARE
                else:
                    ok = key[0] not in _STOP and key[-1] not in _STOP
                if ok and "".join(key) not in right:
                    places.setdefault(key, []).append((r, run[0][1], run[-1][2]))
    groups = [(k, s) for k, v in places.items() if (len(k) == 1 or len(v) <= OFTEN) and 3 <= len(s := sounds(k)) <= _LONG]
    if not groups or not names:
        return []
    heard, lengths = _coded(np, [s for _k, s in groups]); one = np.array([len(k) == 1 for k, _s in groups]); size = np.array([len(k) for k, _s in groups])
    close = {}
    for name, said, parts in names.values():
        could = np.where((lengths >= len(said) * .6) & (lengths <= len(said) * 1.5) & (one | (parts > 1)) & (size <= parts + 1))[0]
        if len(could) and len(said) >= 4:
            far = _distances(np, cost, gap, heard[could], lengths[could], said)
            for g, d in zip(could, far):
                if d <= (SINGLE if one[g] else SEVERAL) and not _same_word("".join(groups[g][0]), name) and _clean(name) not in "".join(groups[g][0]) and not index.is_rejected(" ".join(groups[g][0]), name):
                    close.setdefault(int(g), []).append((float(d), name))
    out = []
    for g, found in sorted(close.items(), key=lambda x: (min(x[1])[0], -len(groups[x[0]][0]))):   # the closest first; it keeps its words
        options = [n for _d, n in sorted(found)[:3]]
        for r, a, b in places[groups[g][0]]:
            seg = rows[r]; spans = busy.setdefault(seg.get("_edit_id"), [])
            if any(x < b and a < y for x, y in spans) or index.is_rejected(seg["text"][a:b], options[0]):
                continue
            spans.append((a, b))
            out.append({"edit_id": seg.get("_edit_id"), "start": float(seg.get("start", 0) or 0), "speaker_id": seg.get("speaker_id") or "", "text": seg["text"], "reviewed": False,
                        "heard": seg["text"][a:b], "offset": a, "length": b - a, "options": options, "kind": "sound", "score": round(1 - min(found)[0], 2)})
    return sorted(out, key=lambda s: (s["start"], s["offset"]))
