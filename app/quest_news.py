"""v2.83: what the points you kept in What happened say about the campaign's quests (Qt-free). A kept point that speaks of
an open quest is offered as news of it: moved on, done, or dropped. The Quests window lists them; nothing is written until
you accept one, and one you accepted (its words are in the quest's notes) or refused is not offered again."""
import re

from .points_text import clock

_COMMON = set("""the and for with from into onto that this then than them they their there his her him she its our you your who whom whose what when where which
while will would could should must have has had been being are was were not but out off over under after before again about against around back down near all any
both each every some more most other another one two three first second last next new old also only just very once still while party group quest task mission help
helps ask asks asked want wants wanted find finds found bring brings brought get gets got give gives gave given take takes took taken make makes made made tell tells
told say says said see sees saw seen come comes came goes went going look looks looking keep keeps kept agree agrees agreed promise promises promised offer offers
offered return returns returned free frees freed rescue rescues rescued kill kills killed save saves saved deliver delivers delivered reward rewards pay pays paid
exchange must need needs needed way thing things something someone people place day night time wants roll rolls rolled plus hit hits damage points""".split())
_WORD = re.compile(r"[^\W\d_][\w'’-]*")
_TO_COME = r"(?<!\bto )(?<!\bwill )(?<!\bmust )(?<!\bcan )(?<!\bcould )(?<!\bshould )(?<!\bwould )(?<!\bmay )(?<!\bnot )(?<!\bnever )(?<!\bcannot )(?<!\bto be )(?<!\bcan be )(?<!\bmust be )"
_DROPPED = re.compile(r"\b(?:gives? up on|gave up on|abandon(?:s|ed)?|calls? (?:it )?off|refuses? to|turn(?:s|ed)? down|too late to|decides? not to|leaves? the (?:quest|task))\b", re.I)
_DONE = re.compile(_TO_COME + r"\b(?:completes?|completed|finish(?:es|ed)|fulfil(?:s|ls|led)|succeeds?|succeeded|freed|frees|rescues|rescued|returns|returned|"
                   r"delivers|delivered|hands? (?:over|back)|handed (?:over|back)|brings? back|brought back|gives? .{1,40} back|rewards|rewarded|pays|paid|"
                   r"is (?:safe|saved|cured|home|dead)|are (?:safe|saved|cured|home|dead)|kills|killed|defeats|defeated|destroys|destroyed|proves|proved)\b", re.I)
_NOT_YET = re.compile(r"\b(?:asks?|wants?|promises?|agrees?|plans?|hopes?|offers?|suggests?|in (?:return|exchange) for|has(?:n't| not)|have(?:n't| not)|if)\b", re.I)


def _stem(word):
    w = re.sub(r"['’]s?$", "", word.casefold())
    for end in ("ing", "ed", "es", "s"):
        if w.endswith(end) and len(w) - len(end) >= 4:
            return w[:-len(end)]
    return w


def _words(text, skip):
    """({stems of the telling words}, {stems of the names among them}); a name is a word with a capital inside a sentence."""
    words, names = set(), set()
    for m in _WORD.finditer(str(text or "")):
        w = m.group(0)
        s = _stem(w)
        if len(s) < 4 or w.casefold() in _COMMON or s in _COMMON or s in skip:
            continue
        words.add(s)
        before = str(text)[:m.start()].rstrip()
        if w[0].isupper() and before and before[-1] not in ".!?:":
            names.add(s)
    return words, names


def looks_like(point):
    """'Done', 'Dropped' or 'Open' (it moved on): what the point's words say. A plan or a promise is never the end of a quest."""
    text = str(point.get("text") or "")
    if _DROPPED.search(text):
        return "Dropped"
    if point.get("kind") != "Plan" and _DONE.search(text) and not _NOT_YET.search(text):
        return "Done"
    return "Open"


def in_notes(text, notes):
    """The point's words are in the notes already (notes made by an earlier version hold the first 200 characters)."""
    text = " ".join(str(text or "").split()).casefold()
    return bool(text) and text[:200].strip() in " ".join(str(notes or "").split()).casefold()


def refusal(quest_id, text):
    return f"{quest_id}|{' '.join(str(text or '').split()).casefold()}"


OFTEN = 6   # a name in more points of the campaign than this says little by itself ("the Feywild")


def quest_news(points, quests, recording_id, party=(), order=(), refused=(), everything=()):
    """[{quest_id, quest, start, text, looks}] in time order: the kept points of one session that speak of an open quest. They must
    share a name with the quest's own name, or two telling words with its name and notes; the party's names and the giver alone do not
    count. everything: all points of the campaign (their words): a name that is everywhere needs a second word beside it. order: the campaign's recording ids in session order (a quest that starts later has no news here). refused: refusal() keys."""
    skip = {_stem(w) for n in party for w in _WORD.findall(str(n or ""))}
    place, refused, open_ = {r: i for i, r in enumerate(order or ())}, set(refused or ()), []
    for q in quests or ():
        began = q.get("started_recording") or ""
        if (q.get("status") or "Open") != "Open" or (began in place and recording_id in place and place[began] > place[recording_id]):
            continue
        giver = {_stem(w) for w in _WORD.findall(str(q.get("giver") or ""))}
        words, _n = _words(f"{q['name']}. {q.get('notes') or ''}", skip | giver)
        in_name, names = _words(f"- {q['name']}", skip | giver)   # "- ": its first word can be a name too
        first = _stem((_WORD.findall(q["name"]) or [""])[0])
        open_.append((q, words, (names - {first}) or (names if len(in_name) == 1 else set())))
    often = {}
    for text in everything or [p["text"] for p in points or ()]:
        for w in _words(text, skip)[0]:
            often[w] = often.get(w, 0) + 1
    out = []
    for p in sorted((p for p in points or () if p["state"] == "kept"), key=lambda p: p["start"]):
        said, _names = _words(p["text"], skip)
        for q, words, names in open_:
            if in_notes(p["text"], q.get("notes")) or refusal(q["id"], p["text"]) in refused:
                continue
            if q.get("started_recording") == recording_id and p["start"] <= float(q.get("started_at") or 0):
                continue
            if any(often.get(w, 0) <= OFTEN for w in said & names) or len(said & words) >= 2:
                out.append({"quest_id": q["id"], "quest": q["name"], "start": p["start"], "text": p["text"], "looks": looks_like(p)})
    return out


def note_with(notes, start, text, session=""):
    """The quest's notes with one more dated line at the end; unchanged when it is there already."""
    notes = str(notes or "").strip()
    if in_notes(text, notes):
        return notes
    line = f"{session + ', ' if session else ''}{clock(start)}: {text}"
    return f"{notes} · {line}" if notes else line
