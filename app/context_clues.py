"""Context clues for the roll finder (v2.61, Qt-free): what the words around a roll say about it.

Every clue here is a suggestion with its reason, shown grey or as a note; nothing is set or counted by itself.
- target_from_context: the creature an attack was aimed at (or, for the DM's attack, the creature attacking), from the
  roller's own "I attack…" line and the DM's description in the 40 s before the number ("…and get over to Bramwik").
- explain_damage: the damage of one attack in plain words: the dice said, the faces shown, the bonus, the totals said,
  which of the character's weapons, features (Sneak Attack) or spells fit the dice, and a flag when the numbers do
  not add up.
"""
import difflib
import re

from .roll_finder import named, number, read_results

WINDOW = 40.0   # seconds before the first number in which a target is looked for
# weapon cantrips: an attack with the weapon, plus extra dice from level 5 (2014 and 2024 rules agree on these)
WEAPON_CANTRIPS = {"booming blade": "Booming Blade", "green-flame blade": "Green-Flame Blade", "green flame blade": "Green-Flame Blade"}


def _fuzzy(text, names, cutoff=0.8):
    """names: {spoken: canonical}. A word of 5+ letters in text close to a one-word spoken name ("Bramwik" for "Bramwick"),
    as Whisper often writes an unusual name slightly differently. -> canonical or ''."""
    keys = {k.casefold(): v for k, v in (names or {}).items() if k and " " not in k.strip() and len(k) >= 5}
    if not keys:
        return ""
    for m0 in re.finditer(r"[A-Za-z']{5,}", text or ""):
        w = m0.group(0)
        if not w[0].isupper() or not re.search(r"[a-z,]\s+$", (text or "")[:m0.start()]):
            continue   # only a capitalised word inside a sentence (Whisper writes names that way; "which" is not "Wetch")
        m = difflib.get_close_matches(w.casefold(), list(keys), n=1, cutoff=cutoff)
        if m and m[0][0] == w[0].casefold():
            return keys[m[0]]
    return ""


def name_in(text, names):
    """The creature named in text: an exact name first, else a close spelling. A one-word name only counts written with
    a capital ("Order" for "Order Twelve" is not the "order" of "turn order"). -> canonical or ''."""
    text = text or ""
    best = None
    for spoken, canonical in (names or {}).items():
        k = str(spoken or "").strip()
        if len(k) < 3:
            continue
        for m in re.finditer(rf"\b{re.escape(k)}\b", text, re.I):
            if " " not in k and not text[m.start()].isupper() and not (
                    len(k) >= 4 and re.search(r"\b(?:the|that|this)\s+$", text[:m.start()], re.I)):
                continue   # ("the sniper" is still the Kobold Sniper, "the ogre" the Ogre)
            if best is None or m.start() < best[0] or (m.start() == best[0] and len(k) > best[1]):
                best = (m.start(), len(k), canonical)
            break
    return best[2] if best else _fuzzy(text, names)


def target_from_context(segments, before, names, roller_sids=(), dm=(), window=WINDOW):
    """The last creature named before `before` (the first number of the roll) in the roller's lines or the DM's lines
    within `window` seconds. names: {spoken: canonical} (the campaign's creatures and names typed as targets, not the
    party). -> (canonical, segment) or ('', None)."""
    who = set(roller_sids or ()) | set(dm or ())
    best = ("", None)
    for s in segments:
        t = float(s.get("start") or 0)
        if not (before - window <= t < before) or (who and s.get("speaker_id", "") not in who):
            continue
        n = name_in(str(s.get("text") or ""), names)
        if n and (best[1] is None or t >= float(best[1]["start"])):
            best = (n, s)
    return best


def _dice_text(dice):
    return " + ".join(f"{c}d{s}" for c, s in dice)


def _parse(d):
    m = re.fullmatch(r"\s*(\d+)d(\d+)\s*", str(d or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def weapon_cantrip(text):
    """The weapon cantrip named in text (Booming Blade, Green-Flame Blade), or ''."""
    low = (text or "").casefold()
    return next((v for k, v in WEAPON_CANTRIPS.items() if k in low), "")


def explain_damage(results, info=None, context=""):
    """results: the damage results of one attack in the order said ({dice, bonus, total, faces, said_again}).
    info: sheet() for the attack (weapons 'damage', features 'extra', 'spell'). context: the attack's words (for a
    weapon cantrip). -> (text, flags): text is one line for the Sheet column, flags are things to check by listening."""
    info = info or {}
    dice, faces, bonus, totals = [], [], None, []
    for r in results:
        for d in r.get("dice") or []:
            if d not in dice:
                dice.append(d)
        if r.get("faces"):
            faces = list(r["faces"])
        if r.get("bonus") is not None and r.get("dice"):
            bonus = r["bonus"]
        if r.get("total") is not None:
            totals.append(r["total"])
    parts, flags = [], []
    sources = []
    for c, s in dice:
        what = ""
        for x in info.get("extra") or []:
            if _parse(x.get("dice")) == (c, s):
                what = x["name"]
        if not what:   # several weapons with this die: all of them
            fit = [w["name"] for w in info.get("damage") or [] if _parse(w.get("dice")) == (c, s)]
            chosen = [n for n in fit if n in set(info.get("used_weapons") or ())]
            fit = chosen or fit   # v2.65: the weapon used, when known, not every weapon with this die
            what = " / ".join(fit[:3])
        sp = info.get("spell") or {}
        if not what and (c, s) in (sp.get("expected") or []):
            what = (sp.get("book") or {}).get("name") or "the spell"
        if not what and weapon_cantrip(context) and s == 8:
            what = weapon_cantrip(context) + "?"
        if not what:   # a feature with this die but another count (Sneak Attack 3d6, the sheet says 2d6: a level up?)
            near = [x for x in info.get("extra") or [] if (_parse(x.get("dice")) or (0, 0))[1] == s]
            if near:
                what = f"{near[0]['name']}? (sheet {near[0]['dice']})"
        sources.append(f"{c}d{s}" + (f" {what}" if what else " ?"))
    if sources:
        parts.append("dice " + ", ".join(sources) + (f" {'+' if bonus >= 0 else '-'} {abs(bonus)}" if bonus is not None else ""))
    if faces:
        shown = sum(faces)
        parts.append("shown " + " + ".join(map(str, faces)) + f" = {shown}")
        final = totals[-1] if totals else None
        fits = {shown} | ({shown + bonus} if bonus is not None else set())
        weapon_bonus = {w.get("bonus") for w in info.get("damage") or [] if w.get("bonus")}
        if final is not None and final not in fits:
            near = sorted(shown + b for b in weapon_bonus if shown + b == final)
            if not near:
                flags.append(f"the dice shown add up to {shown}" + (f" (+ {bonus} = {shown + bonus})" if bonus is not None else "")
                             + f" but {final} was said: listen to check the total")
        elif final is not None and bonus is not None and final == shown and bonus:
            flags.append(f"{final} said = the dice shown ({shown}) without the + {bonus}: was the bonus added?")
    if totals:
        said = []
        for t in totals:
            if not said or said[-1] != t:
                said.append(t)
        parts.append("total said " + " → ".join(map(str, said)) + (" (the last counts)" if len(said) > 1 else ""))
    # v2.65: the sheet part on lines of its own (after the total said), and only the weapon used when one is known
    lines = [" · ".join(parts)] if parts else []
    cantrip = weapon_cantrip(context)
    if cantrip:
        lines.append(f"{cantrip}: the weapon's damage, plus its own dice from level 5")
    used = [w for w in info.get("damage") or [] if w.get("dice") and w.get("name") in set(info.get("used_weapons") or ())]
    weapons = [f"{w['name']} {w['dice']}{('+' if w['bonus'] >= 0 else '')}{w['bonus'] if w['bonus'] else ''}".rstrip("+")
               for w in (used or info.get("damage") or []) if w.get("dice")]
    extras = [f"{x['name']} {x['dice']}" for x in info.get("extra") or [] if x.get("dice")]
    if weapons or extras:
        lines.append("sheet: " + ", ".join(weapons + extras))
    return "\n".join(lines), flags


_KILL = re.compile(r"\b(?:(?:he|she|it|they)(?:'s| is| are|'re)\s+(?:down|dead|out)|drops?|dropped|dies|died|is dead|killed?|"
                   r"falls? (?:down|over|unconscious)|goes down|went down|crumples?|collapses?|decapitate|how do you want to do this)\b", re.I)
_HIT = re.compile(r"\b(?:that'?ll|that will|it'?ll|will|that|it|does|definitely)\s+hits?\b|\bthat'?s a hit\b|\bhits\b", re.I)
_MISS = re.compile(r"\bmiss(?:es|ed)?\b|\b(?:doesn'?t|does not|won'?t|didn'?t) hit\b|\bblock(?:s|ed)?\b|\bdeflect", re.I)


def attack_result_lines(segments, dm, after, window=20.0, upto=3, gap=3.0):
    """What came of an attack, as the DM says it after its last number: the first DM line within `window` seconds that
    says it hit, missed or dropped / killed something, else the first DM line of 3 words or more that is not a question
    or a number, with the DM's next lines while they keep talking. -> (word, [lines]); word: 'down', 'hit', 'miss'
    or ''."""
    dm = set(dm or ())
    if not dm:
        return "", []
    cands = [s for s in sorted(segments, key=lambda s: float(s["start"])) if s.get("speaker_id", "") in dm
             and after < float(s["start"]) <= after + window]
    first, word = None, ""
    for s in cands:
        text = str(s.get("text") or "").strip()
        if text.endswith("?"):
            continue
        for w, rx in (("down", _KILL), ("miss", _MISS), ("hit", _HIT)):
            if rx.search(text):
                first, word = s, w
                break
        if first is not None:
            break
    if first is None:
        first = next((s for s in cands if len(str(s.get("text") or "").split()) >= 3
                      and not str(s.get("text") or "").strip().endswith("?") and not read_results(str(s.get("text") or ""))), None)
    if first is None:
        return "", []
    out = [first]
    for s in cands[cands.index(first) + 1:]:
        if len(out) >= upto or float(s["start"]) - float(out[-1]["end"]) > gap:
            break
        out.append(s)
    return word, out


# ---- v2.62: whose turn it is (evidence for Who) ----------------------------------------------------------------------
_NAME = r"(?P<n>[A-Z][a-zA-Z'\-]{1,20}(?:\s+[A-Z][a-zA-Z'\-]{1,20})?)"
_TURN = [re.compile(p) for p in (
    _NAME + r"\s*,?\s+(?i:you'?re|you are)\s+(?i:up)\b",
    _NAME + r"\s*,?\s+(?i:(?:it'?s\s+)?your\s+(?:turn|go))\b",
    r"(?i:\b(?:it'?s|its))\s+" + _NAME + r"(?i:'s\s+(?:turn|go))\b",
    r"(?i:\b(?:over|back|round|back round|back over|on|onto|on)\s+to)\s+" + _NAME + r"\b",
    r"(?i:\bnext\s+(?:up\s+)?(?:is|we have|it'?s))\s+" + _NAME + r"\b",
    r"(?i:\b(?:up next|next up)\s*(?:is|,)?)\s+" + _NAME + r"\b",
    _NAME + r"\s*,\s*(?i:what\s+(?:do|are|would)\s+you\s+(?:do|doing|want|like))\b",
)]


def turn_handoffs(segments, dm, names):
    """The DM handing the turn to someone: "Robin, you're up", "it's Mira's turn", "back round to Robin", "Mira, what do
    you do?". names: {spoken name (player or character, any case): character}. -> [(time, character, line)] in time order."""
    low = {str(k).casefold(): v for k, v in (names or {}).items() if k}
    out = []
    for s in sorted(segments, key=lambda x: float(x.get("start") or 0)):
        if s.get("speaker_id", "") not in dm:
            continue
        text = str(s.get("text") or "")
        for rx in _TURN:
            m = rx.search(text)
            if not m:
                continue
            who = m.group("n")
            parts = who.split()
            hit = next((low[k.casefold()] for k in [who] + parts[::-1] if k.casefold() in low), "")
            if hit:
                out.append((float(s["start"]), hit, s))
                break
    return out


def turn_at(handoffs, t, max_age=120.0):
    """Whose turn it is at time t: (character, line) of the last hand-off up to `max_age` seconds before (turns often pass unannounced), or ('', None)."""
    best = ("", None)
    for when, who, line in handoffs:
        if when > t:
            break
        if t - when <= max_age:
            best = (who, line)
    return best


__all__ = ["turn_handoffs", "turn_at", "target_from_context", "explain_damage", "attack_result_lines", "name_in", "weapon_cantrip", "number"]
