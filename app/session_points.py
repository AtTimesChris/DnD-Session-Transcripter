"""v2.83: what happened in a session, as bullet points in order (Qt-free; no AI in this module).

suggest() reads the transcript, the roll finder's rows and the Campaign names and offers points: fights and who fell,
attacks and checks with their result, what a player says their character does, what the DM describes, rests, and people,
places and items as they first come up. They are suggestions: you keep, change (who, kind, words, time) or dismiss them,
and merge() never changes one you have touched. An AI's points (points_text) go through the same list.

The words of a suggestion are the table's own, tidied up: "I'm going to pick the lock" by Brom's player is "Brom is going
to pick the lock". Nothing is summarised, so a point can be plain or a little odd, but never invented."""
import re
from difflib import SequenceMatcher

from .points_text import clock
from .quotes import _FILLER, _TABLE
from .fight_log import damage_to
from .stats_more import fights, happened

PER_HOUR = 30            # a person writes about 23; a third more finds more of them (Sessions 6 and 8: 81 of 133 instead of 72)
NEAR = 20.0              # seconds: two points of one person closer than this are one
PARTY = "Party"

# what a player says their character does. "I'm going to", "I'll", "I want to", "I would like to", "can I", "I <verb>"
_DOING = re.compile(r"\b(?:i'?m (?:going to|gonna|gunna)|i am going to|i'?ll|i will|i want to|i would like to|i'?d like to|i'?m|i)\s+(?:just |also |then |now |quickly |"
                    r"actually |try(?:ing)? to |going to )*(?P<verb>[a-z]+)", re.I)
_DEEDS = set("""attack stab shoot hit strike swing slash throw cast use heal grab take pick open close lock unlock search loot hide sneak climb jump leap
swim run walk move go enter leave follow chase drink eat give hand offer buy sell pay steal cut break burn light push pull drag carry lift bury dig tie untie
free kill fight charge dash dodge disengage help wake ask tell show put place draw drop summon transform disguise investigate examine inspect look check listen
pour feed pet ride fly teleport step read write sing play dance bow kneel knock touch identify equip wear remove cover block shield bless curse smite rage
misty pickpocket persuade threaten intimidate lie deceive convince approach wave whistle shout signal send turn""".split())
_WEAK = set("look check ask tell use take go put give turn play show step move walk".split())
# the DM describing something that happens (present tense, "you" or a creature)
_SCENE = re.compile(r"\b(?:you (?:all |both |manage|see|hear|find|arrive|enter|reach|notice|feel|come|get|step|walk|make|are|take|wake|emerge|approach|spot|"
                    r"smell|follow|head|travel|continue|look|begin|start|watch|open|discover)|(?:he|she|it|they)(?:'s|'re)? (?:will |is |are |starts? |begins? |"
                    r"turns?|looks?|runs?|jumps?|leaps?|pulls?|grabs?|attacks?|hits?|brands?|falls?|collapses?|dies|disappears?|vanish\w*|appears?|hands?|opens?|"
                    r"drops?|screams?|steals?|shoots?|swings?|flees?|escapes?))\b", re.I)
_BIG = re.compile(r"\b(?:arrive|enter|emerge|approach|discover|escape|disappear|vanish|appear|collapse|dies?|dead|killed|falls?|unconscious|steals?|stolen|"
                  r"breaks?|explode|wakes?|transform|teleport|shadow|door|cave|bridge|house|tree|river|boat|statue|treasure|chest|letter|map|key|"
                  r"suddenly|behind you|ahead of you|in front of you|before you|inside|finally)\b", re.I)
_ARRIVE = re.compile(r"\b(?:arrive|enter|reach|come (?:to|across|upon|into)|get (?:to|into) the|walk into|emerge|approach|head (?:to|towards?|into)|make your way|"
                     r"find yourself)\b", re.I)
_GET = re.compile(r"\b(?:you (?:find|get|receive|gain|now have|discover|pick up)|there(?:'s| is| are)|(?:he|she|they) (?:hands?|gives?) you|it'?s a|inside (?:is|are))\b", re.I)
_NPC_TALK = re.compile(r"\b(?:i|i'm|i'll|i've|i'd|my|me|we|we're|our|us)\b", re.I)
_PLAN = re.compile(r"\b(?:we should|we need to|let'?s|what if we|the plan is|shall we|we could|we'?re going to|we have to|our goal|i think we)\b", re.I)
_RULES_TALK = re.compile(r"\b(?:bonus action|my turn|spell slots?|modifier|proficien\w*|armou?r class|\bac\b|how (?:many|much|far)|what'?s (?:the|my|your)|do i (?:get|have|need)|"
                         r"can i|does (?:that|it|he|she)|is (?:that|it|he|she)|feet|foot|dc|d\d+|roll(?:ed|ing)?|reaction|next turn|per turn|level|"
                         r"concentration|advantage|disadvantage)\b", re.I)
_IDLE = re.compile(r"\b(?:i'?ll (?:be|just say|have to|let|get you|see|need|check my)|i (?:think|thought|know|mean|guess|don'?t|didn'?t|can'?t|was|had|have|am|like|love|hate|feel|"
                   r"wish|hope|forgot|remember|need|got|said|just (?:said|realis\w+|realiz\w+)))\b", re.I)
_NOISE = re.compile(r"\b(?:fuck\w*|shit\w*|bitch\w*|like|you know|basically|literally|actually|obviously|honestly|just|um+|uh+|er+)\b,?\s*", re.I)


def _clean(text):
    return " ".join(str(text or "").split())


def _tidy(text):
    """The words without fillers and repeated starts ("I'm going to- I'm going to run" -> "I'm going to run")."""
    t = _clean(text)
    t = re.sub(r"\b(\w+(?:\s+\w+){0,3})[-–,.\s]+\1\b", r"\1", t, flags=re.I)
    t = _NOISE.sub("", t)
    t = re.sub(r"^(?:\W*(?:okay|ok|so|yeah|yep|well|and|then|right|alright|no|oh|but|now|cool|sure|fine)\b[\s,.…-]*)+", "", t, flags=re.I)
    return _clean(t).strip(" ,-–…")


def as_deed(text, who):
    """'I'm going to pick the lock with my tools' said as Brom -> 'Brom is going to pick the lock with their tools'.
    "" when the line does not say what the character does."""
    for sentence in re.split(r"(?<=[.!?])\s+", _tidy(text)):
        m = _DOING.search(sentence)
        if not m or sentence.endswith("?") or _IDLE.match(sentence[m.start():]) or m.group("verb").casefold() not in _DEEDS:
            continue
        body = sentence[m.start():].rstrip(" .!,")
        if len(body.split()) < 4:
            continue
        body = re.sub(r"^(?:i'?m (?:going to|gonna|gunna)|i am going to)\b", f"{who} is going to", body, flags=re.I)
        body = re.sub(r"^(?:i'?ll|i will)\b", f"{who} will", body, flags=re.I)
        body = re.sub(r"^(?:i want to|i would like to|i'?d like to)\b", f"{who} wants to", body, flags=re.I)
        body = re.sub(r"^i'?m\b", f"{who} is", body, flags=re.I)
        body = re.sub(r"^i (?=\w)", f"{who}: I ", body, flags=re.I) if re.match(r"^i\s", body, re.I) else body
        if not body.startswith(f"{who}: "):
            for a, b in ((r"\bmy\b", "their"), (r"\bmyself\b", "themself"), (r"\bmine\b", "theirs"), (r"\bme\b", "them"), (r"\bi'?m\b", "they're"),
                         (r"\bi'?ll\b", "they'll"), (r"\bi'?ve\b", "they've"), (r"\bi'?d\b", "they'd"), (r"\bi\b", "they")):
                body = re.sub(a, b, body, flags=re.I)
        return body
    return ""


def name_table(entries, players=()):
    """[(pattern, name, category)] for the people, places and items of the campaign; `players` (the party) are left out."""
    party = {p.casefold() for p in players if p}
    out = []
    for e in entries or ():
        name, cat = _clean(e.get("canonical_name")), str(e.get("category") or "")
        if cat not in ("NPC", "Location", "Item", "Group", "Monster / Creature", "Character", "Deity", "Event", "Game") or len(name) < 3:
            continue
        if name.casefold() in party or any(name.casefold().startswith(p + " ") or p.startswith(name.casefold() + " ") for p in party):
            continue
        said = [name] + [a.strip() for a in str(e.get("also_known_as") or "").split(",") if len(a.strip()) >= 4]
        if cat in ("NPC", "Monster / Creature") and " " in name and not re.match(r"(?:mr|mrs|sir|the|granny)\b", name, re.I) and len(name.split()[0]) >= 4:
            said.append(name.split()[0])   # the first name alone
        flags = 0 if any(len(s) <= 5 and s.isalpha() for s in said) else re.I   # a name that is also an ordinary word: only with its capital
        out.append((re.compile(r"(?<![\w'])(?:" + "|".join(re.escape(s) for s in sorted(said, key=len, reverse=True)) + r")(?!\w)", flags), name, cat))
    return out


def _names_in(text, table):
    return [(name, cat) for rx, name, cat in table if rx.search(text)]


def _point(start, end, kind, who, text, score, ids=()):
    return {"start": float(start), "end": float(end), "kind": kind, "who": who, "text": text, "score": float(score), "lines": [i for i in ids if i]}


def _party_name(name, players):
    """The party's own short name for "Brom Oakhand" / "Brom", so one character is not two people in the list."""
    first = _clean(name).casefold().split(" ")[0]
    return next((p for p in players if first and p.casefold().split(" ")[0] == first), _clean(name))


def _joined(spans, gap=600.0):
    """Fights with less than ten minutes of talk between them are one fight to a reader."""
    out = []
    for f in spans:
        if out and f["start"] - out[-1]["end"] < gap:
            out[-1] = dict(out[-1], end=max(out[-1]["end"], f["end"]))
        else:
            out.append(dict(f))
    return out


_UNSET = ("", "(not set)", "(target not set)", "a target not set")


def _from_rolls(rows, length, players=()):
    """Fights, who fell, attacks and checks with their result, from the roll finder's rows."""
    from .roll_finder import combat_log
    rows = [dict(r, character=_party_name(r.get("character") or r.get("player"), players), vs=_party_name(r.get("vs"), players), target=_party_name(r.get("target"), players))
            for r in happened(rows or ())]
    out, party = [], {p.casefold() for p in players}
    who = lambda r: r.get("character") or ""
    for f in _joined(fights(rows)):
        foes = {}
        for r in rows:
            if f["start"] <= r["start"] <= f["end"] and r.get("vs") and r.get("role") != "DM" and r["vs"].casefold() not in party:
                foes[r["vs"]] = foes.get(r["vs"], 0) + 1
        against = ", ".join(sorted(foes, key=foes.get, reverse=True)[:3])
        out.append(_point(f["start"], f["start"] + 5, "Fight", PARTY, "A fight begins" + (f" against {against}" if against else "") + f" ({max(1, round((f['end'] - f['start']) / 60))} minutes).", 9))
    log = combat_log(rows)
    for k in log["kills"]:
        if k["killer"] in _UNSET:
            continue
        out.append(_point(k["start"], k["start"] + 3, "Down", k["killer"], f"{k['killer']} kills {'an enemy' if k['target'] in _UNSET else k['target']}.", 8))
    for k in log["falls"]:
        out.append(_point(k["start"], k["start"] + 3, "Down", k["who"], f"{k['who']} {'dies' if k['what'] == 'died' else 'goes down'}" + (f" ({k['cause']})" if (k.get("cause") or "") not in _UNSET else "") + ".", 9))
    damage = [r for r in rows if r.get("kind") == "damage" and r.get("damage")]
    for r in rows:
        if r.get("kind") == "roll" and who(r) and r.get("role") != "DM":
            kind, total, res = r.get("check_kind"), r.get("total"), r.get("outcome")
            crit = " (natural 20)" if r.get("nat") == 20 else (" (natural 1)" if r.get("nat") == 1 else "")
            if kind in ("attack", "spell_attack") and res in ("pass", "fail"):
                hit = next((d for d in damage if who(d) == who(r) and 0 <= d["start"] - r["start"] <= 60), None) if res == "pass" else None
                if not (r.get("vs") or hit or crit):
                    continue   # "Brom hits." says nothing
                text = (f"{who(r)} {'hits' if res == 'pass' else 'misses'}" + (f" {r['vs']}" if r.get("vs") else "") + (f" with {r['used']}" if r.get("used") else "")
                        + (f" for {hit['damage']} damage" if hit else "") + crit + ".")
                out.append(_point(r["start"], r["start"] + 3, "Fight", who(r), text, 3.0 + (2.5 if crit else 0) + (1.0 if r.get("vs") else 0) + min(2.0, (hit or {}).get("damage", 0) / 12)))
            elif kind in ("skill", "save", "check") and total and total > 0:
                out.append(_point(r["start"], r["start"] + 3, "Roll", who(r), f"{who(r)} rolls {total} on {_a(r.get('check'))}"
                                  + {"pass": " and passes", "fail": " and fails"}.get(res, "") + crit + ".", 2.5 + (2.5 if crit else 0) + (0.8 if res in ("pass", "fail") else 0)))
        elif r.get("kind") == "healing" and who(r) and (r.get("damage") or r.get("total")):
            out.append(_point(r["start"], r["start"] + 3, "Did", who(r), f"{who(r)} heals" + (f" {r['vs']}" if r.get("vs") else "") + f" for {r.get('damage') or r.get('total')}.", 4.5))
    for t, name, n, r in damage_to(rows, players):   # v2.150: also said by the DM; it read fields these rows do not have, so no hit on the party was ever listed
        by = r.get("vs") or r.get("npc")
        out.append(_point(t, t + 3, "Fight", name, f"{name} takes {n} damage" + (f" from {by}" if by else "") + ".", 2.5 + min(2.5, n / 8)))
    return [p for p in out if not length or p["start"] <= length]


def _a(check):
    check = str(check or "a check")
    return check if check.startswith("a ") else ("an " if check[:1] in "AEIO" else "a ") + check


def suggest(segments, who, dm_ids=(), entries=(), roll_rows=(), players=(), per_hour=PER_HOUR):
    """The session's points in time order: [{start, end, kind, who, text, score, lines: [edit ids]}].
    who(speaker id) -> the character ('' for the DM or someone not playing); players: the party's names."""
    from .dnd_track import game_time, level_ups
    segs = sorted((s for s in segments or () if _clean(s.get("text"))), key=lambda s: float(s.get("start") or 0))
    if not segs:
        return []
    dm, table = set(dm_ids or ()), name_table(entries, players)
    length = max(float(s.get("end") or 0) for s in segs)
    found = _from_rolls(roll_rows, length, players)
    recap_end = recap(segs, dm)
    if recap_end:
        found.append(_point(float(segs[0]["start"]), recap_end, "Other", "DM", "The DM recaps the last session.", 9))
    for start, what, text in game_time(segs, dm):
        found.append(_point(start, start + 3, "Rest", PARTY, (f"The party takes a {what}." if "rest" in what else f"Time passes: {what}."), 7))
    for start, level, _text in level_ups(segs, dm):
        found.append(_point(start, start + 3, "Other", PARTY, "The party levels up" + (f" to level {level}" if level else "") + ".", 8))
    seen, last_actor, last_at = set(), "", -99.0
    for i, s in enumerate(segs):
        sid, start, end = s.get("speaker_id") or "", float(s["start"]), float(s.get("end") or s["start"])
        text, me, ids = _clean(s["text"]), who(sid), [s.get("_edit_id")]
        is_dm = sid in dm
        if start < recap_end:   # told again, not happening now; a name in it is still new when it turns up
            continue
        if not (me or is_dm) or _FILLER.match(text):
            continue
        # a line said on over a pause ("So you manage to" / "get over to Agdon") is read together
        j = i + 1
        while j < len(segs) and len(ids) < 4 and segs[j].get("speaker_id") == sid and float(segs[j]["start"]) - end < 1.5 and not text.endswith((".", "!", "?")):
            text += " " + _clean(segs[j]["text"]); end = float(segs[j].get("end") or end); ids.append(segs[j].get("_edit_id")); j += 1
        names = _names_in(text, table)
        fresh = [(n, c) for n, c in names if n not in seen]
        seen.update(n for n, _c in names)
        chat = bool(_TABLE.search(text))
        rules = bool(_RULES_TALK.search(text))
        if is_dm:
            words = len(text.split())
            m = _SCENE.search(text)
            if chat or text.endswith("?") or words < 6 or (_NPC_TALK.search(text) and not re.match(r"\W*(?:\w+\W+){0,4}you see\b", text, re.I)):
                continue   # an NPC talking ("I will help you if I can"), not the scene
            for n, c in fresh[:1]:
                kind = {"Location": "Place", "Item": "Item", "Event": "Other", "Game": "Did", "Deity": "Learned"}.get(c, "Met")
                found.append(_point(start, end, kind, PARTY if c in ("Location", "Game") else (n if c not in ("Item", "Event") else ""), _sentence(_tidy(text)), 4.0 + min(1.5, words / 15) - (2 if rules else 0), ids))
            if m:
                score = 1.0 + min(2.0, words / 10) + 1.2 * min(2, len(_BIG.findall(text))) + (0.8 if names else 0) - (2.0 if rules else 0)
                place = bool(_ARRIVE.search(text))
                to_you = m.group(0).casefold().startswith("you")
                actor = (last_actor if not place and start - last_at < 25 and not re.search(r"\byou (?:all|both|guys|see)\b|\byou's\b", text, re.I) else PARTY) if to_you else \
                        next((n for n, c in names if c in ("NPC", "Monster / Creature", "Character")), "")
                kind = "Place" if place else ("Item" if _GET.search(text) and any(c == "Item" for _n, c in names) else ("Did" if to_you or actor else "Other"))
                found.append(_point(start, end, kind, actor, _sentence(_tidy(text)), score + (0.8 if place else 0), ids))
        else:
            deed = as_deed(text, me)
            if deed:
                verb = _DOING.search(_tidy(text))
                verb = verb.group("verb").casefold() if verb else ""
                last_actor, last_at = me, start
                score = 2.0 + min(1.5, len(deed.split()) / 10) + (1.0 if names else 0) - (0.8 if verb in _WEAK else 0) - (1.0 if rules else 0) - (2.0 if chat else 0)
                found.append(_point(start, end, "Magic" if verb in ("cast", "misty", "summon", "teleport") else "Did", me, _sentence(deed), score, ids))
            elif _PLAN.search(text) and not chat and len(text.split()) >= 7 and not text.endswith("?"):
                found.append(_point(start, end, "Plan", me, f"{me}: {_sentence(_tidy(text))}", 1.5 + min(1.2, len(text.split()) / 14) + (1.0 if names else 0) - (1 if rules else 0), ids))
    return choose(found, length, per_hour)


def recap(segs, dm, within=300.0):
    """The time the DM's recap at the start ends (0.0 when there is none): the DM talking alone in the past tense."""
    end, words, past = 0.0, 0, 0
    other = 0
    for s in segs:
        if float(s["start"]) > within + 300:
            break
        text = _clean(s["text"])
        if s.get("speaker_id") in dm:
            words += len(text.split())
            past += len(re.findall(r"\b(?:was|were|had|went|found|did|told|gave|took|came|met|made|then|managed|decided|\w{3,}ed)\b", text, re.I))
            end, other = float(s.get("end") or s["start"]), 0
        else:
            other += len(text.split())
            if other > 40 and words > 60:   # the table is talking again
                break
            if words <= 60 and other > 40:
                words = past = 0
    return end if words >= 120 and past / words >= 0.06 else 0.0


def _sentence(text):
    t = _clean(text)
    t = t[:1].upper() + t[1:]
    if len(t) > 220:
        t = t[:217].rsplit(" ", 1)[0] + "…"
    return t if t.endswith((".", "!", "?", "…")) else t + "."


def choose(found, length, per_hour=PER_HOUR):
    """The best points, spread over the session: near repeats go, then every stretch of ten minutes gets its share and the
    best of the rest fill the list."""
    total = max(5, round(per_hour * max(length, 60.0) / 3600.0))
    kept = []

    def clashes(p):
        for k in kept:
            near = abs(k["start"] - p["start"])
            if near <= NEAR and (k["who"] == p["who"] or (k["kind"] == p["kind"] and PARTY not in (k["who"], p["who"]))) and not ({k["kind"], p["kind"]} & {"Down"} and k["kind"] != p["kind"]):
                return True
            if near <= 240 and SequenceMatcher(None, k["text"].casefold(), p["text"].casefold()).ratio() > 0.8:
                return True
        return False
    ranked = sorted(found, key=lambda p: (-p["score"], p["start"]))
    stretch = 600.0
    share = max(1, round(0.6 * total * stretch / max(length, stretch)))
    counts = {}
    for p in ranked:   # first each stretch's best
        b = int(p["start"] // stretch)
        if counts.get(b, 0) < share and p["score"] >= 1.5 and not clashes(p):
            kept.append(p); counts[b] = counts.get(b, 0) + 1
    for p in ranked:
        if len(kept) >= total:
            break
        if not any(p is k for k in kept) and p["score"] >= 2.0 and not clashes(p):
            kept.append(p)
    return sorted(kept, key=lambda p: p["start"])


# ---- the list you edit ------------------------------------------------------------------------------------------------
def same_point(a, b, seconds=30.0):
    """Whether two points tell the same thing: the same lines and kind (one line can give a Place and a Did), or close in
    time with the same person or nearly the same words."""
    if a.get("kind") == b.get("kind") and set(a.get("lines") or ()) & set(b.get("lines") or ()):
        return True
    if abs(float(a["start"]) - float(b["start"])) > seconds:
        return False
    return (a.get("kind") == b.get("kind") and (a.get("who") or "").casefold() == (b.get("who") or "").casefold()) or \
        SequenceMatcher(None, a["text"].casefold(), b["text"].casefold()).ratio() > 0.6


def settle_names(points, party):
    """An AI copies the spellings of the transcript ("Keldras"): a person who is nearly one of the party gets that name, and
    the words get its first name. Anyone else stays as written."""
    out = []
    for p in points:
        first = _clean(p.get("who")).split(" ")[0]
        best = max(((SequenceMatcher(None, first.casefold(), n.split(" ")[0].casefold()).ratio(), n) for n in party), default=(0, ""))
        if len(first) >= 4 and best[0] >= 0.8 and "," not in p["who"]:
            right = best[1].split(" ")[0]
            p = dict(p, who=best[1], text=re.sub(r"(?<![\w'])" + re.escape(first) + r"(?!\w)", right, p["text"]) if first != right else p["text"])
        out.append(p)
    return out


def merge(existing, new):
    """New suggestions into the list: (points to add, ids of old suggestions to take away). Points you kept, changed, wrote
    or dismissed stay, and nothing that tells the same as one of those is offered again."""
    yours = [p for p in existing if p["state"] != "suggested" or p["touched"]]
    remove = [p["id"] for p in existing if p["state"] == "suggested" and not p["touched"]]
    return [p for p in new if not any(same_point(p, y) for y in yours)], remove


def with_who(text, old, new):
    """The point's words after its person is changed: the old name (or its first name) becomes the new one. The words stay
    as they are when the old name is not in them."""
    old, new = _clean(old), _clean(new)
    if not old or not new or old.casefold() == new.casefold():
        return text
    for name in (old, old.split(" ")[0]):
        rx = re.compile(r"(?<![\w'])" + re.escape(name) + r"(?!\w)", re.I)
        if len(name) >= 3 and rx.search(text):
            return rx.sub(lambda _m: new, text)
    return text


def points_markdown(points, events=(), icons=None):
    """The "What happened" part of the session note: your kept points in order, under the titles of your events."""
    from .points_text import ICON
    icons = ICON if icons is None else icons
    kept = [p for p in points or () if p["state"] == "kept"]
    left = sum(1 for p in points or () if p["state"] == "suggested")
    if not kept:
        return ""
    out, current = [], None
    for p in sorted(kept, key=lambda p: p["start"]):
        event = next((e for e in events or () if float(e["start"]) <= p["start"] <= float(e["end"])), None)
        if (event or {}).get("id") != (current or {}).get("id"):
            out += ([""] if out else []) + [f"**{event['title']}**" if event else "**Afterwards**", ""]
            current = event
        out.append(f"- {clock(p['start'])} {icons.get(p['kind'], '•')} {p['text']}")
    if left:
        out += ["", f"_{left} suggested point(s) not checked yet (editor: 📜 What happened)._"]
    return "\n".join(out)


def recap_text(points):
    """The kept points as running text to read out: a new paragraph where the party arrives somewhere or rests, or after
    six points."""
    out, n = [], 0
    for p in sorted((p for p in points or () if p["state"] == "kept"), key=lambda p: p["start"]):
        if out and n and (n >= 6 or p["kind"] in ("Place", "Rest")):
            out.append("\n\n"); n = 0
        out.append((" " if n else "") + p["text"].strip()); n += 1
    return "".join(out)


def left_off(points, title, most=5):
    """The last kept points of the session before, for "From last time" in the next session's note: markdown lines."""
    kept = sorted((p for p in points or () if p["state"] == "kept"), key=lambda p: p["start"])[-most:]
    return [f"How {title} ended:", ""] + [f"- {p['text']}" for p in kept] if kept else []


def story_markdown(sessions):
    """The campaign's story so far: [(link or title, played on, points)] in order -> one heading and its kept points each."""
    parts = []
    for title, played_on, points in sessions:
        kept = [p for p in points or () if p["state"] == "kept"]
        if kept:
            parts.append(f"### {title}" + (f" ({played_on})" if played_on else "") + "\n\n" + "\n".join(f"- {p['text']}" for p in sorted(kept, key=lambda p: p["start"])))
    return "\n\n".join(parts)


# ---- names the campaign does not have yet -------------------------------------------------------------------------------
_PHRASE = re.compile(r"(?<![\w'])(?:(?:Sir|Lady|Lord|King|Queen|Baron|Captain|Mr|Mrs|Old|Granny|Prince|Princess|Duke)\.? )?[A-Z][a-z']{2,}(?:(?: of(?: the)?| the)? [A-Z][a-z']{2,}){0,3}")
_TITLES = {"sir", "lady", "lord", "king", "queen", "baron", "captain", "mr", "mrs", "old", "granny", "prince", "princess", "duke"}


def new_names(points, entries, party=()):
    """[(name, times, category guess, first point)] of the names in an AI's points that Campaign names does not have, most
    used first. A word that starts a sentence only counts when it is also written inside one; spells, skills and the
    game's own words are left out, and so is a name nearly the same as one you have (a spelling to correct, not a new name)."""
    from .points_text import _GAME_WORDS
    known = set()
    for e in entries or ():
        for n in (e["canonical_name"], *str(e["also_known_as"] or "").split(","), *(str(e["aliases"] or "").split(",") if "aliases" in e.keys() else ())):   # v2.142: a misspelling you linked is known too
            known.update(w.casefold().strip("'.") for w in str(n or "").split())
    known |= {w.casefold() for n in party for w in n.split()} | _GAME_WORDS | _GAME_NAMES
    near = [w for w in known if len(w) >= 5]
    seen, inside = {}, set()
    for p in points:
        text = _clean(p["text"])
        for m in _PHRASE.finditer(text):
            words = m.group(0).split()
            starts = m.start() == 0 or text[:m.start()].rstrip()[-1:] in ".!?:\""
            while words and words[0].casefold() in ("the", "a", "an", "dm"):
                words = words[1:]; starts = False
            words = [re.sub(r"'s?$", "", w) for w in words]
            core = [w for w in words if w.casefold() not in ("of", "the") and w.casefold().strip(".") not in _TITLES]
            if not core or all(w.casefold() in known for w in core) or (starts and len(core) > 1 and all(w.casefold() in known for w in core[1:])):
                continue   # "Suddenly Brom": an ordinary word that starts the sentence, then someone you have
            if any(SequenceMatcher(None, w.casefold(), k).ratio() >= 0.8 for w in core for k in near if abs(len(k) - len(w)) <= 3):
                continue
            name = " ".join(words)
            row = seen.setdefault(name.casefold(), [name, 0, {}, p])
            row[1] += 1; row[2][p["kind"]] = row[2].get(p["kind"], 0) + 1
            if not starts or len(core) > 1:
                inside.add(name.casefold())
    # v2.142: "a second game, Mad Tom", "a game of Mad Tom", "the Mad Tom game"
    game = lambda name, p: re.search(r"\bgames?(?:,| of| called| named)? (?:the )?" + re.escape(name) + r"\b|\b" + re.escape(name) + r" game\b", p["text"], re.I)
    guess = lambda kinds, name, p: "Game" if game(name, p) else "Location" if kinds.get("Place", 0) > kinds.get("Met", 0) else "Item" if kinds.get("Item", 0) > kinds.get("Met", 0) + kinds.get("Learned", 0) else "NPC"
    return sorted(((n, c, guess(k, n, p), p) for key, (n, c, k, p) in seen.items() if key in inside or c > 1), key=lambda x: (-x[1], x[0].casefold()))


def name_plan(chosen, have=()):
    """v2.142: what to do with the ticked new names. chosen: [(name, kind, same as or "", misspelt)]; have: names there already.
    -> ([(name, kind)] to add, [(name, the name it belongs to, misspelt)] to link after that)."""
    rows, have = {}, {h.casefold() for h in have}
    for row in chosen:
        rows.setdefault(row[0].casefold(), row)
    add, link = {}, []
    for key, (name, kind, same, wrong) in rows.items():
        target, seen = same, {key}
        while target and target.casefold() in rows and rows[target.casefold()][2] and target.casefold() not in seen:   # A is B, and B is C: A is C
            seen.add(target.casefold()); target = rows[target.casefold()][2]
        if not target or target.casefold() in seen:   # a new name (or two names that point at each other: both stay)
            add.setdefault(key, (name, kind)); continue
        t = target.casefold()
        if t not in have:
            add.setdefault(t, rows[t][:2] if t in rows else (target, kind))
        link.append((name, target, wrong))
    return list(add.values()), link


def fuller_names(name, segments, most=3):
    """v2.142: longer forms of a name said in the transcript ("Zorbo" -> "Zorbo Quickfoot"), most said first."""
    from .points_text import _GAME_WORDS
    rx, found = re.compile(r"(?<![\w'])" + re.escape(name) + r"((?: [A-Z][a-z]{3,}){1,2})(?!\w)"), {}
    for s in segments or ():
        for m in rx.finditer(str(s.get("text") or "")):
            if not any(w.casefold() in _GAME_WORDS | _GAME_NAMES for w in m.group(1).split()):
                found[m.group(0)] = found.get(m.group(0), 0) + 1
    return sorted(found, key=lambda n: (-found[n], n))[:most]


_GAME_NAMES = set("""party player players perception feywild sylvan common elvish dwarvish draconic infernal giant undercommon fey elf dwarf orc human halfling gnome
tiefling dragonborn goliath barbarian bard cleric druid fighter monk paladin ranger rogue sorcerer warlock wizard lucky nat crit critical bonus action reaction
lay bolt ball shield spell spells cantrip slot short long rest level hit points monday tuesday wednesday thursday friday saturday sunday christmas halloween
material plane familiar find mask many faces second wind rage hex hunter mark speak animals cure wounds thorn whip goodberry entangle fog cloud sleep fireball counterspell invisibility
fly haste web charm person light mending prestidigitation thaumaturgy message friends detect absorb elements feather fall silvery barbs shatter hold suggestion
mirror image tasha hideous laughter fire guiding eldritch blast ray frost chromatic orb thunderwave misty step spike growth burning fairy polymorph
channel divinity bark skin""".split())
