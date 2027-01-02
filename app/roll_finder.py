"""Roll finder (v2.37, attacks / spells / damage in v2.38). Qt-free and unit-tested.

Finds where a roll was asked for or made in a transcript ("Roll me a dex check", "roll for attack",
"spell attack", "roll damage", "DC 13") and what people said in the next stretch ("17 plus 6",
"1d4 plus 4 plus 2d6 sneak attack", "That's a nat 20", "9 damage"). Each result is matched to the speaker's
character and compared with that character's D&D Beyond snapshot:
- checks, saves, initiative: the skill / save / ability bonus;
- attack rolls: the weapon named nearby ("my dagger"), else any equipped weapon, or the spell attack bonus;
- spell attacks and a "DC" a player says: spell attack bonus and spell save DC;
- damage: the weapon's dice and bonus, plus damage features such as Sneak Attack.

It only reads; nothing is changed. Speech-to-text and table talk are messy, so every row is something to
listen to, not a verdict.
"""
import re

from .initiative import is_talk
from .whose import by, whose

# v2.111: the last version that changed what is found or counted. Raise it with every such change: the Campaign summary then says that the figures
# saved before are out of date.
RESULTS_SINCE = "2.159"

SKILLS = {"acrobatics": "Acrobatics", "animal handling": "Animal Handling", "arcana": "Arcana", "athletics": "Athletics",
          "deception": "Deception", "history": "History", "insight": "Insight", "intimidation": "Intimidation",
          "intimidate": "Intimidation", "investigation": "Investigation", "investigate": "Investigation",
          "medicine": "Medicine", "nature": "Nature", "perception": "Perception", "performance": "Performance",
          "persuasion": "Persuasion", "persuade": "Persuasion", "religion": "Religion", "sleight of hand": "Sleight of Hand",
          "sleight": "Sleight of Hand", "stealth": "Stealth", "survival": "Survival"}
ABILITIES = {"strength": "STR", "str": "STR", "dexterity": "DEX", "dex": "DEX", "constitution": "CON", "con": "CON",
             "intelligence": "INT", "int": "INT", "wisdom": "WIS", "wis": "WIS", "charisma": "CHA", "cha": "CHA"}

_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
          "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30}
_NUM = r"(?:\d{1,2}|(?:twenty|thirty)[- ](?:one|two|three|four|five|six|seven|eight|nine)\b|" + "|".join(sorted(_WORDS, key=len, reverse=True)) + r")"

_SKILL_RX = "|".join(sorted((re.escape(k) for k in SKILLS), key=len, reverse=True))
_ABIL_RX = "|".join(sorted((re.escape(k) for k in ABILITIES), key=len, reverse=True))
_CHECK = re.compile(
    r"\b(?P<spell>spell attack)s?\b"
    r"|\b(?P<lock>lock ?pick(?:ing)?|pick(?:ing)? (?:the|that|this) lock|thieves'? tools)\b"   # v2.59: a DEX check
    rf"|\b(?P<skill>{_SKILL_RX})\b(?:\s+(?:check|roll|save))?"
    rf"|\b(?P<abil>{_ABIL_RX})\b\.?\s+(?P<kind>check|save|saving throw|saving)s?\b"
    r"|\b(?:your|a|the|that|what|my|his|her|their)\s+(?P<anysave>saving throw|save)s?\b"
    r"|\b(?P<init>initiative)\b"
    r"|\b(?P<death>death sav(?:e|ing throw))s?\b"
    r"|\b(?P<hit>to hit|attack roll|roll (?:to|for) (?:hit|attack))\b"
    r"|\b(?P<dmg>damage)\b", re.I)
_DAMAGE_TYPE_Q = re.compile(r"\b(?:what|which)\s+(?:kind|type|sort)s?\s+of\s+damage\b|\bdamage type\b|\btype of damage\b", re.I)
_ASK = re.compile(r"\b(roll|rolling|rolled|make|give me|do|does|did|deal|deals|check|save|saving|saving throw|fail|pass|initiative|attack roll|spell attack|how much)\b", re.I)
_DC = re.compile(rf"\bDC\s*(?:of\s*|is\s*|=\s*)?(?:a\s*)?(?P<n>{_NUM})\b", re.I)
_DC_SAID = re.compile(rf"\bDC(?:'?s)?\s*[-,=:]?\s*(?:(?:of|is|now|at|a)\s+)*(?P<n>{_NUM})\b", re.I)   # v2.84: "DC-12", "DC, 15", "DC's now 20" too

_NAT = re.compile(r"\bnat(?:ural)?\s*(?P<n>20|twenty|1|one)\b", re.I)
_PLUS = re.compile(rf"(?<![dD\w])(?P<die>{_NUM})\s*(?:plus|\+)\s*(?P<bonus>{_NUM})\b(?:\s*(?:=|is|equals|makes)\s*(?P<total>{_NUM}))?", re.I)
# v2.84: a hyphen is a minus between digits only ("14-1"): "Twenty-two." was read as 20 - 2 = 18, and "6-1-2-2" is a list
_MINUS = re.compile(rf"(?<![dD\w])(?P<die>{_NUM})\s*minus\s*(?P<bonus>{_NUM})\b|(?<![dD\w-])(?P<die2>\d{{1,2}})\s*-\s*(?P<bonus2>\d{{1,2}})\b(?!-\d)", re.I)
# v2.84 (N44): what follows "14 plus 4": more bonuses ("plus 1"), then the sum said aloud (", 18", "so that's 18")
_PLUS_MORE = re.compile(rf"\s*,?\s*(?:and\s+)?(?:plus|\+)\s*(?P<n>{_NUM})\b(?!\s*d\s?\d)", re.I)
_SUM_SAID = re.compile(rf"(?P<link>[\s,.?!=]*(?:(?:so|and|is|that|that'?s|that'?ll be|it'?s|equals|makes|which|for|a|an|total|of|oh|yeah|okay|then|i got)\b[\s,.]*)*)"
                       rf"(?P<n>{_NUM})\b(?!\s*(?:plus|\+|minus|damage|points?|d\s?\d|of|feet|foot|ft|more)\b)(?!\s*\+)", re.I)
_SAYS_SUM = re.compile(r"\b(?:so|is|that'?s|that'?ll be|it'?s|equals|makes)\b|=", re.I)
# v2.84 (N43): a number taken back in the same breath ("19, sorry, 16", "It's a 14. No, 12."): the last one is meant
_CORRECTED = re.compile(rf"(?<![\w+-])(?P<a>{_NUM})(?P<unit>\s+points?)?\W+(?:(?:oh|uh|um|no|sorry|wait|actually)\W+)*(?:no|sorry|wait|actually|i mean|make that)\W+"
                        rf"(?:(?:it'?s|that'?s|a|an|minus (?:one|two|three|[1-5]))\W+)*(?P<b>{_NUM})\b(?=\W*$|\s*[.,!?](?!\d)|\s+points?\b)", re.I)


def corrected(text):
    """-> (the text without the number that was taken back, that number) or (text, None)."""
    m = _CORRECTED.search(text or "")
    if not m or re.search(r"\b(?:plus|minus|not|level|dc|ac)\s+(?:a\s+|an\s+)?$", text[:m.start()], re.I):
        return text, None
    a, b = number(m.group("a")), number(m.group("b"))
    if a is None or b is None or a == b or "one" in (m.group("a").lower(), m.group("b").lower()):
        return text, None   # "that one, no, 12" is not a number taken back
    return text[:m.start("a")] + text[m.start("b"):], a


_MATCHING = re.compile(r"\b(?:two|three|four|five|2|3|4|5) (?:ones|twos|threes|fours|fives|sixes|sevens|eights)\b", re.I)
_DOUBLES = re.compile(r"\b(?:double|(?:a )?pair of|matching) (?:ones|twos|threes|fours|fives|sixes|sevens|eights|dice)\b|\b(?:got|rolled|that'?s) (?:a )?doubles?\b(?! (?:check|damage|nat))", re.I)


def matching_dice(text):
    """v2.125: dice that show the same number, as said: "two threes", "a pair of fours", "I rolled doubles". What makes a Chromatic Orb leap on."""
    return bool(_MATCHING.search(text or "") or _DOUBLES.search(text or ""))


def said_faces(text):
    """v2.84: "6-1-2-2" alone on a line: the faces of three dice or more. A count ("3-2-1", "1-2-3-4") is not."""
    if not re.fullmatch(r"\W*(?:1?\d\s*-\s*){2,}1?\d\W*", text or ""):
        return []
    n = [int(x) for x in re.findall(r"\d+", text)]
    return n if all(1 <= x <= 12 for x in n) and len({b - a for a, b in zip(n, n[1:])}) > 1 else []


def _one_number(out):
    """v2.84 (N44): one line, one roll: the die or the total said beside "15 plus 1" ("It's 15. It's 15 plus one.",
    "14 plus 4, that's 18") and the same sum said twice are one result. Two different numbers stay two."""
    full = [r for r in out if r.get("kind") == "d20" and r.get("die") is not None and r.get("bonus") is not None]
    if not full:
        return out
    seen, keep = [], []
    for r in out:
        if r.get("kind") == "d20" and not r.get("nat"):
            if r.get("bonus") is not None:
                mark = (r["die"], r["bonus"], r["total"])
                if mark in seen:
                    continue
                seen.append(mark)
            elif any(r.get("total") in (f["total"], f["die"]) for f in full):
                next(f for f in full if r["total"] in (f["total"], f["die"])).update({k: r[k] for k in ("to_hit", "hit_me") if r.get(k)})
                continue
        keep.append(r)
    return keep
_SAID = re.compile(rf"\b(?:rolled|got|that's|that is|it's|it is|total(?: of)?|makes|for|going to be|gonna be|(?:max(?:imum)? )?roll of)\s+(?:a |an )?(?P<n>{_NUM})\b(?![.,-]\d)(?!\s*(?:plus|\+|minus)\s*\w)(?!\s+or\s+{_NUM}\b)(?!\s*(?:feet|foot|ft|gold|damage|hit points|hp|d\d|ones|twos|times|of|in a row|more|left|people|turns?|rounds?|sides?|days?|hours?|minutes?|weeks?|months?|years?|miles?))", re.I)
# v2.55: "6 to hit", "19 plus to hit", "23 to hit me" (the DM's roll said back by the player attacked)
_TO_HIT = re.compile(rf"\b(?P<n>{_NUM})\s*(?:\+|plus)?\s*to hit\b(?P<me>\s+me\b)?", re.I)
# v2.55: "11, is that 16?", "12, so that's 17": the die and the total
_IS_THAT = re.compile(rf"(?<![\d.])\b(?P<die>{_NUM})\s*,?\s*(?:is that|isn'?t that|so that'?s|which is|which makes|makes)\s+(?P<total>{_NUM})\b", re.I)
_DICE = re.compile(r"\b\d*\s*d\s?\d{1,3}\b", re.I)   # d20, 1d4, d 100: dice names, never a d20 result
# damage: "1d4 plus 4 plus 2d6", "d12 plus seven", "2d6"
# v2.55: (?<![a-z]) so the "d" of "and 4" ("4 and 4", "rolled 4") is not read as a d4
_DIE_TERM = rf"(?<![a-z])(?:(?P<count>\d|a|one|two|three|four|five|six|eight|ten)\s*)?d\s?(?P<sides>4|6|8|10|12)\b"
_DMG_EXPR = re.compile(rf"(?:{_DIE_TERM})(?P<rest>(?:\s*(?:plus|\+)\s*(?:(?<![a-z])(?:\d|a|one|two|three|four|six|eight|ten)?\s*d\s?(?:4|6|8|10|12)\b|{_NUM}\b))*)", re.I)
_DMG_TOTAL = re.compile(rf"\b(?P<n>{_NUM})\s*(?:points? of\s*)?(?:\w+\s)?damage\b|\b(?:does|did|deal|deals|dealt|for)\s+(?P<m>{_NUM})\s*(?:(?:points? of\s*)?(?:\w+\s)?damage)?\b", re.I)


_ANY_NUMBER = re.compile(rf"\d|\b{_NUM}\b", re.I)


def number(text):
    t = str(text).strip().lower().replace("-", " ")
    if t.isdigit():
        return int(t)
    if t in ("a", "an"):
        return 1
    if t in _WORDS:
        return _WORDS[t]
    parts = t.split()
    if len(parts) == 2 and parts[0] in ("twenty", "thirty") and 1 <= _WORDS.get(parts[1], 0) <= 9:
        return _WORDS[parts[0]] + _WORDS[parts[1]]
    return None


# v2.56: skill names as Whisper writes them: "Slight. Of. Hand.", "slight of hand", "sleight-of-hand"
_SOUNDALIKE = re.compile(r"\b(?:sleight|slight|slite)\W{0,3}of\W{0,3}hand\b", re.I)
_SKILL_NAMED = re.compile(rf"\b(?P<skill>{_SKILL_RX})\b|\b(?P<abil>{_ABIL_RX})\b\.?\s+check\b", re.I)


def skill_text(text):
    """The text with sound-alike skill names written the usual way (v2.56)."""
    return _SOUNDALIKE.sub("sleight of hand", text or "")


def skill_named(text):
    """('skill', 'Sleight of Hand') / ('check', 'DEX') for a skill or ability check named in the text, else None
    (v2.56: used for the skill said straight after "beat his Perception with a…")."""
    m = _SKILL_NAMED.search(skill_text(text))
    if not m:
        return None
    if m.group("skill"):
        return ("skill", SKILLS[m.group("skill").lower()])
    return ("check", ABILITIES[m.group("abil").lower().rstrip(".")])


def detect_check(text):
    """('skill', 'Stealth') / ('check', 'DEX') / ('save', 'DEX') / ('initiative', None) / ('death', None) /
    ('attack', None) / ('spell_attack', None) / ('damage', None) / ('dc', None), or None."""
    text = skill_text(text)
    m = _CHECK.search(text)
    if m and m.group("dmg") and _TAKEN.search(text):
        later = _CHECK.search(text, m.end())   # v2.82: "you take five fire damage, give me an acrobatics": the ask comes after
        if later and not later.group("dmg"):
            m = later
    if m and m.group("dmg") and _DAMAGE_TYPE_Q.search(text):
        m = None   # v2.59: a question about the damage type ("which type of damage is it?") is not an ask for a roll
    if m and _ASK.search(text):
        if m.group("lock"):
            return ("check", "DEX")
        if m.group("spell"):
            return ("spell_attack", None)
        if m.group("skill"):
            return ("skill", SKILLS[m.group("skill").lower()])
        if m.group("anysave"):
            return ("save", None)
        if m.group("abil"):
            kind = m.group("kind").lower()
            return ("save" if kind.startswith("sav") else "check", ABILITIES[m.group("abil").lower().rstrip(".")])
        if m.group("init"):
            return ("initiative", None)
        if m.group("death"):
            return ("death", None)
        if m.group("hit"):
            return ("attack", None)
        if m.group("dmg"):
            return ("damage", None)
    m = _ABIL_ONLY.search(text)
    if m:   # v2.82: "Roll a Constitution." (the DM in Session 8; both answers were missed)
        return ("check", ABILITIES[m.group("abil").lower()])
    if _DC.search(text):
        return ("dc", None)
    return None


_ABIL_ONLY = re.compile(r"\b(?:roll|give me|make)\s+(?:me\s+)?(?:an?\s+)?(?P<abil>strength|dexterity|constitution|intelligence|wisdom"
                        r"|charisma|dex)\b(?!\s*(?:score|modifier|mod|is|of|bonus|saving|save|check))\W*(?:for me\W*|then\W*|please\W*)?$", re.I)


def read_damage(text):
    """Damage said: [{'kind':'damage','dice':[(count, sides)],'bonus':int,'total':int|None,'said'}]."""
    out = []
    for m in _DMG_EXPR.finditer(text or ""):
        count = number(m.group("count") or "1") or 1
        dice, bonus = [(count, int(m.group("sides")))], None   # None: no bonus said
        for term in re.split(r"\s*(?:plus|\+)\s*", m.group("rest") or "")[1:]:
            dm = re.fullmatch(r"(?:(\d|a|one|two|three|four|six|eight|ten)\s*)?d\s?(4|6|8|10|12)", term.strip(), re.I)
            if dm:
                dice.append((number(dm.group(1) or "1") or 1, int(dm.group(2))))
            elif number(term) is not None:
                bonus = (bonus or 0) + number(term)
        out.append({"kind": "damage", "dice": dice, "bonus": bonus, "total": None, "said": m.group(0).strip()})
    if len(out) >= 2 and all(len(r["dice"]) == 1 and r["bonus"] is None for r in out)             and len({r["dice"][0][1] for r in out}) == 1 and [r["dice"][0][0] for r in out] == list(range(1, len(out) + 1)):
        out = out[-1:]   # v2.61: "that's one D6, that's two D6, that's three D6": counting out the dice (3d6)
    clean = _COUNTED_DIE.sub(" ", text or "")
    for m in _SUM_DMG.finditer(clean):   # v2.46: "12 plus 15 damage" (weapon + smite) is 27
        a, b = number(m.group("a")), number(m.group("b"))
        if a is not None and b is not None and 1 <= a + b <= 150:
            out.append({"kind": "damage", "dice": [], "bonus": None, "total": a + b, "said": m.group(0).strip(),
                        "sum_of": (a, b)})
            clean = clean[:m.start()] + " " * (m.end() - m.start()) + clean[m.end():]
    for m in _DMG_TOTAL.finditer(clean):
        if re.search(r"\b(?:minus|less|take away|reduce[sd]?(?: it)? by|(?:less|more|fewer) than|average(?:\s+damage)?(?:\s+(?:is|was|of))?)\s+(?:like\s+|about\s+)?$", clean[:m.start()], re.I):
            continue   # v2.61: "minus like three damage" is a reduction (Uncanny Dodge, resistance), not damage dealt; v2.113: nor is "less than 3 damage"; v2.119: nor "average is fourteen damage"
        n = number(m.group("n") or m.group("m"))
        if n is not None and 1 <= n <= 99 and (m.group("n") or re.search(r"damage", m.group(0), re.I)):
            out.append({"kind": "damage", "dice": [], "bonus": None, "total": n, "said": m.group(0).strip()})
    for m in _DMG_IS.finditer(clean):   # v2.83: "my damage was seven", "damage is 7"
        n = number(m.group("n"))
        if n is not None and 1 <= n <= 99 and not any(r["total"] == n for r in out) and not re.search(r"\baverage\s+$", clean[:m.start()], re.I):
            out.append({"kind": "damage", "dice": [], "bonus": None, "total": n, "said": m.group(0).strip()})
    if not any(r["total"] is not None for r in out):
        # v2.78: damage said without the word "damage": "13 lightning", "12 points on the sniper"
        for m in _TYPED_DMG.finditer(clean):
            n = number(m.group("n") or m.group("n2"))
            if n is not None and 1 <= n <= 99:
                out.append({"kind": "damage", "dice": [], "bonus": None, "total": n, "said": m.group(0).strip(), "no_word": True})
                break
    kind = _DTYPE.search(text or "")
    for r in out:   # v2.78: the damage type said with it (shown in the note; evidence the line is about a fight)
        if kind and not re.search(r"\b(?:resist\w*|immun\w*|vulnerab\w*)\b", text or "", re.I):
            r["type"] = kind.group(1).lower()
    return out


_DMG_IS = re.compile(rf"\bdamage\s+(?:was|is|came to|comes to|totals?|totall?ed)\s+(?:a |an )?(?P<n>{_NUM})\b(?!\s*(?:d\s?\d|times|feet|ft))", re.I)   # v2.83
_DTYPE = re.compile(r"\b(acid|bludgeoning|cold|fire|force|lightning|necrotic|piercing|poison|psychic|radiant|slashing|thunder)\b", re.I)
_TYPED_DMG = re.compile(rf"\b(?P<n>{_NUM})\s+(?:points?\s+(?:of\s+)?)?(?:acid|bludgeoning|cold|fire|force|lightning|necrotic|"
                        rf"piercing|poison|psychic|radiant|slashing|thunder)\b(?!\s+(?:resistance|immunity|bolt|ball|arrow|feet|ft))"
                        rf"|\b(?P<n2>{_NUM})\s+points?\s+(?:on|to|into|onto)\s+(?:the|that|him|her|it|them)\b", re.I)


# v2.61: a die with its count in words or digits ("three D6", "2d8"): taken out whole, so "that's three D6" is no total of 3
_COUNTED_DIE = re.compile(rf"(?:\b(?:{_NUM}|a)\s*)?\bd\s?\d{{1,3}}\b|\b\d+\s*d\s?\d{{1,3}}\b", re.I)
_SUM_DMG = re.compile(rf"\b(?P<a>{_NUM})\s*(?:plus|\+|and)\s*(?P<b>{_NUM})\s*(?:points? of\s*)?(?:\w+\s)?damage\b", re.I)
_COUNT_NUM = re.compile(rf"\b(\d{{1,3}}|thirty|forty|fifty|sixty|{_NUM})\b", re.I)   # v2.82: "five, ten, fifteen" too
_TENS = {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}


_FACE = re.compile(rf"\b{_NUM}\b", re.I)
_FACE_FILLER = {"and", "plus", "a", "an", "then", "so", "um", "uh", "i", "got", "rolled", "on", "the", "dice", "die",
                "it", "s", "ok", "okay", "that", "is", "yeah", "oh"}   # v2.55: "4 and 4, it's ok"


def dice_faces(text, dice, bonus=None):
    """v2.54: the dice shown, read out after the dice were named: "3d6 plus 3" … "6, 4, and 1" -> [6, 4, 1].
    Only when the line is just those numbers (with "and", commas and the like), as many as the dice named (two or
    more), each one possible on its die. None otherwise."""
    count = sum(c for c, _s in dice or [])
    sides = max([s for _c, s in dice or []] or [0])
    if count < 2 or not sides:
        return None
    nums = [number(m.group(0)) for m in _FACE.finditer(text or "")]
    words = re.findall(r"[a-z]+", _FACE.sub(" ", text or "").lower())
    if bonus is not None and len(nums) == count + 1 and nums[-1] == bonus:
        nums = nums[:-1]   # v2.55: "5, 5, 3, 3" after "3d6 plus 3": the last number is the bonus
    if len(nums) != count or any(n is None or not 1 <= n <= sides for n in nums) or any(w not in _FACE_FILLER for w in words):
        return None
    return nums


_MISHEARD = [   # v2.78 (#14): words Whisper writes for roll words; flagged only, the text is never changed
    (re.compile(r"\bnot (?:a |an )?(?:20|twenty)\b", re.I), "“not 20” may be “nat 20”"),
    (re.compile(r"\bnot (?:a )?(?:1|one)\b(?!\s+(?:of|more|bit|thing|time))", re.I), "“not 1” may be “nat 1”"),
    (re.compile(r"\b(?:two|too|2) hit\b", re.I), "“two hit” may be “to hit”"),
    (re.compile(r"\b(?:(?:rolled|got|a|is|that's)\s+(?:a\s+)?|roll\s+a\s+)for\b(?!\s+(?:the|a|an|my|your|his|her|it|this|that|me|you|him|them|us))", re.I),
     "“for” may be “four”"),
    (re.compile(r"\b(?:rolled|got|a|an|is|that's)\s+ate\b", re.I), "“ate” may be “eight”"),
]


_SMALL = r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_TOKEN_LABEL_I = re.compile(   # v2.78 (#21): a creature or map token named by a number is a target, never a roll total
    r"\b(?:goblins?|kobolds?|bandits?|guards?|wolf|wolves|bunny|bunnies|rabbits?|skeletons?|zombies?|orcs?|bugbears?|spiders?|"
    r"rats?|cultists?|soldiers?|creatures?|enem(?:y|ies)|monsters?|tokens?|minis?|boars?|bats?|beetles?|crabs?|frogs?|"
    r"snakes?|imps?|sprites?|pixies?|knights?|thugs?|scouts?|sniper|archers?)\s+(?:number\s+|no\.?\s*|#\s*)?" + _SMALL + r"\b"
    r"|\b(?:the|that) (?:left|right|middle|front|back|first|second|third|last) one\b"
    r"|\bhit (?:the|number) " + _SMALL + r"\b", re.I)
_GRID = re.compile(r"(?<![\w+-])[A-CE-H]\d{1,2}\b")   # capitals only, no space: "H4" (never "d4" or "a 4")


def token_labels(text):
    """v2.78 (#21): the creature / map-token labels in a line ("goblin 1", "bunny three", "H4", "hit the five"), as
    [(start, end, label)]. Grid squares must be written with a capital letter and no space ("H4"), so dice ("d4") and
    "a 4" are never taken."""
    out = [(m.start(), m.end(), m.group(0)) for m in _TOKEN_LABEL_I.finditer(text or "")]
    out += [(m.start(), m.end(), m.group(0)) for m in _GRID.finditer(text or "")]
    return sorted(set(out))


def misheard_words(text):
    """v2.78 (#14): notes for roll words Whisper often mishears in this text ("not 20" for "nat 20"). Flag only."""
    return [note for rx, note in _MISHEARD if rx.search(text or "")]


def counting(text):
    """v2.46: a line counting out movement ("5, 10, 15, 20, 25": squares of 5 ft), not a roll: three or more numbers,
    all multiples of 5, never going down, reaching 15 or more."""
    nums = [n for n in (_TENS.get(w.lower()) or number(w) for w in _COUNT_NUM.findall(text or "")) if n is not None]
    if len(nums) < 3:
        return False
    return all(n % 5 == 0 for n in nums) and all(b >= a for a, b in zip(nums, nums[1:])) and nums[-1] >= 15


_STAT_BLOCK = re.compile(r"\b(?:an |the )?average of\s+\w+\s+(?:\w+\s)?damage\b|\b(?:does|deals|do|deal) an average\b", re.I)


# v2.82 (N39): what a feature or an item does, not a roll: "either a 1 or a nat 20", "my coin that flips to a natural 20",
# "if you roll a nat 1", "counts as a nat 20". Only wording that cannot be a result is listed: "it flipped to a nat 20" and
# "that makes it a nat 20" are still read. The phrase alone is left out, so a real number on the same line is kept.
_A_NAT = r"(?:an?\s+)?(?:nat(?:ural)?\s+|not\s+)?(?:20|twenty|1|one)"
_DESCRIBES = re.compile(
    rf"\b(?:either\s+{_A_NAT}\s+or\s+{_A_NAT}|an?\s+(?:nat(?:ural)?\s+)?(?:1|one)\s+or\s+an?\s+nat(?:ural)?\s+(?:20|twenty)"
    rf"|an?\s+nat(?:ural)?\s+(?:20|twenty)\s+or\s+an?\s+(?:nat(?:ural)?\s+)?(?:1|one)"
    rf"|(?:\w+\s+(?:that|which)|can|could|lets?\s+(?:me|you))\s+(?:flips?|turns?|changes?)\s+(?:(?:it|that|any|a|an|the|my|your|one)\s+)?(?:roll\s+|dice?\s+)?"
    rf"(?:in)?to\s+(?:be\s+)?an?\s+nat(?:ural)?\s+(?:20|twenty|1|one)"
    rf"|(?:if|when|whenever|every\s+time|any\s*time)\s+(?:you|i|we|he|she|they|someone|anyone)\s+(?:rolls?|gets?)\s+an?\s+nat(?:ural)?\s+(?:20|twenty|1|one)"
    rf"|(?:counts?|counted|treat(?:s|ed)?\s+(?:it|that|them)?)\s*as\s+an?\s+nat(?:ural)?\s+(?:20|twenty|1|one)"
    # v2.114: talk of one: "I didn't get a nat 20", "you need to roll me a nat 20", "nothing else for nat 20?", "nat 20 doesn't always mean", "I use my nat 20 too early"
    rf"|(?:did\s*n[o']?t|never|not|isn'?t|wasn'?t|no)\s+(?:(?:even|actually|get|got|roll(?:ed)?|have|an?)\s+){{0,3}}nat(?:ural)?\s+(?:20|twenty|1|one)"
    rf"|(?:need(?:s|ed)?|want(?:s|ed)?|wish|imagine|hop(?:e|ing))\s+(?:\w+\s+){{0,5}}?nat(?:ural)?\s+(?:20|twenty|1|one)"
    rf"|(?:nothing|anything|something)\s+(?:\w+\s+){{0,2}}for\s+(?:an?\s+|my\s+|that\s+)?nat(?:ural)?\s+(?:20|twenty|1|one)|us(?:e|ed|ing)\s+(?:up\s+)?(?:my|your|his|her)\s+nat(?:ural)?\s+(?:20|twenty)"
    rf"|(?:an?\s+)?nat(?:ural)?\s+(?:20|twenty|1|one)s?\s+(?:does\s*n[o']?t|do\s*n[o']?t|always|usually|means?))\b", re.I)


# v2.83: an amount of something, not a roll: "it is a 5%", "I got one person", "you got two more goes", "not 20 minutes"
_HOW_MANY = re.compile(rf"\b{_NUM}\s*(?:%|percent\b|(?:more\s+)?(?:person|people|dice|goes|go down|minutes?|hours?|feet|foot|ft|in my (?:\w+ )?speed)\b)", re.I)


# v2.120: the number to reach, not one that was rolled: "you need to get 16", "if you don't beat 16", "you have to roll a 15 or higher"
_PLAIN_N = r"(?:[5-9]|[12]\d|30|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty(?:[- ](?:one|two|three|four|five))?)"
_NEEDED = re.compile(rf"\b(?:needs?|needed|have|has|had|got)\s+to\s+(?:get|roll|beat|make|hit|be)\s+(?:(?!d\d)\w+\s+){{0,3}}?{_PLAIN_N}\b|\b(?:do\s*n[o']?t|does\s*n[o']?t|can'?t|cannot|to)\s+beat\s+(?:an?\s+|the\s+|my\s+|your\s+)?{_PLAIN_N}\b"
                     rf"|\b(?:an?\s+)?{_PLAIN_N}\s+or\s+(?:higher|more|above|better)\b", re.I)


def _nat_said(text):
    return _NAT.search(_HOW_MANY.sub(" … ", _DESCRIBES.sub(" … ", text or "")))


def read_results(text):
    """Numbers someone says about a d20 roll: [{'kind':'d20','die','bonus','total','nat','said'}] (missing parts None),
    a 'DC 13' a player states ({'kind':'dc','total':13}), and damage rolls (see read_damage)."""
    if not _ANY_NUMBER.search(text or ""):
        return []   # v2.41: every result needs a digit or a number word; most lines have neither
    if counting(text):
        return []   # v2.46: counting squares of movement, not a roll
    if _STAT_BLOCK.search(text):
        return []   # v2.74: a stat block read out ("an average of 6 damage a hit, two attacks, +5 to hit")
    text = _MATCHING.sub(" … ", text)   # v2.125: "we got two threes": two dice that both show 3, not a 2
    text = _HOW_MANY.sub(" … ", _DESCRIBES.sub(" … ", _NEEDED.sub(" … ", text or "")))   # v2.82, v2.83, v2.120
    text, taken_back = corrected(text)   # v2.84
    out, used = [], []
    for m in _DC.finditer(text or ""):
        out.append({"kind": "dc", "die": None, "bonus": None, "total": number(m.group("n")), "nat": None, "said": m.group(0)})
    damage = read_damage(text)
    clean = _COUNTED_DIE.sub(" ", text or "")   # v2.61: "three D6" whole (it was "three" left as a number)
    clean = _DC_SAID.sub(" ", clean)
    clean = re.sub(rf"\b{_NUM}\s*(?:points? of\s*)?(?:\w+\s)?damage\b", " ", clean, flags=re.I)
    clean = _DMG_IS.sub(" ", clean)   # v2.83
    if any(r.get("no_word") for r in damage):   # v2.78: "13 lightning" is damage, not a d20 total of 13
        clean = _TYPED_DMG.sub(lambda m: " " * len(m.group(0)), clean)
    for a, b, _label in reversed(token_labels(clean)):   # v2.78 (#21): "goblin 1", "H4": targets, never totals
        clean = clean[:a] + " " * (b - a) + clean[b:]

    def free(m):
        return all(m.end() <= a or m.start() >= b for a, b in used)
    for m in _NAT.finditer(clean):
        n = 20 if m.group("n").lower() in ("20", "twenty") else 1
        # v2.43: "double nat 20" (advantage or disadvantage) is one roll but two dice showing 20: both are counted
        two = bool(re.search(r"\b(?:double|two|both)\s+$", clean[:m.start()], re.I))
        out.append({"kind": "d20", "die": n, "bonus": None, "total": None, "nat": n, "nat_dice": 2 if two else 1,
                    "said": m.group(0)}); used.append(m.span())
    for m in _TO_HIT.finditer(clean):   # v2.55
        n = number(m.group("n"))
        if (re.search(r"(?:\b(?:need|needs|needed|needing|beat|over|plus|minus)\s+(?:a\s+|an\s+)?|[+-]\s*)$", clean[:m.start()], re.I)
                or re.search(r"\baverage\b", clean, re.I)):
            continue   # "you need 15 to hit", "+8 to hit" (a stat block read out): not a roll
        if m.group("n").lower() in ("one", "a", "an"):
            continue   # "bring out one to hit"
        if free(m) and n is not None and 1 <= n <= 45:
            out.append({"kind": "d20", "die": None, "bonus": None, "total": n, "nat": None, "said": m.group(0),
                        "to_hit": True, "hit_me": bool(m.group("me"))}); used.append(m.span())
    for rx, sign in ((_PLUS, 1), (_MINUS, -1)):
        for m in rx.finditer(clean):
            if not free(m):
                continue
            glued = sign < 0 and m.group("die2") is not None
            die, bonus = number(m.group("die2" if glued else "die")), number(m.group("bonus2" if glued else "bonus"))
            if die is None or bonus is None or bonus > 15 or glued and not (die <= 20 and bonus <= 5 and die > bonus):
                continue   # v2.84: "1-11", "6-6", "40-10": a range or a score, not a minus
            if sign > 0 and re.search(r"(?:\bplus|\+)\s*$", clean[:m.start()], re.I):
                continue   # v2.84: "1d8 plus 3 plus 2": bonuses of the dice, not a d20
            end, total, odd = m.end(), None, ""
            if sign > 0:
                if m.group("total"):
                    end = m.end("bonus")
                more = _PLUS_MORE.match(clean, end)
                while more and bonus + number(more.group("n")) <= 20:   # v2.84: "7 plus 4, plus 1"
                    bonus += number(more.group("n")); end = more.end()
                    more = _PLUS_MORE.match(clean, end)
                said = None if more else _SUM_SAID.match(clean, end)
                n = number(said.group("n")) if said else None
                if n is not None and n == die + bonus:
                    end = said.end()
                elif n is not None and _SAYS_SUM.search(said.group("link")):
                    # the sum said does not add up: a number was misheard. The total said, when a d20 can give it
                    end, odd = said.end(), f"{die} + {bonus} is {die + bonus}, but {n} was said"
                    total = n if n > die and 1 <= n - bonus <= 20 else None
            out.append({"kind": "d20", "die": die, "bonus": sign * bonus, "total": total if total is not None else die + sign * bonus,
                        "nat": None, "said": clean[m.start():end].strip()})
            if odd:
                out[-1]["sum_odd"] = odd
            used.append((m.start(), end))
    for m in _IS_THAT.finditer(clean):   # v2.55
        die, total = number(m.group("die")), number(m.group("total"))
        if free(m) and die is not None and total is not None and 1 <= die <= 20 and 0 < total - die <= 15:
            out.append({"kind": "d20", "die": die, "bonus": total - die, "total": total, "nat": None, "said": m.group(0)})
            used.append(m.span())
    for m in _SAID.finditer(clean):
        if not free(m):
            continue
        n = number(m.group("n"))
        if n is None or not 1 <= n <= 45:
            continue
        out.append({"kind": "d20", "die": None, "bonus": None, "total": n, "nat": None, "said": m.group(0)}); used.append(m.span())
    if not out and not damage:   # a line that is only a number ("Seventeen.", "12")
        words = re.findall(r"[a-z0-9]+", clean.lower())
        # v2.82: "Um, it's... 13.", "Six with advantage." (two skill checks missed in Sessions 6 and 8)
        kept = words
        while len(words) > 1 and words[0] in ("um", "umm", "uh", "so", "okay", "ok", "it", "s", "its"):
            words = words[1:]
        if words[:1] in (["a"], ["an"]) and words is not kept:
            words = kept   # "It's a …": not the number 1
        if len(words) == 3 and words[1] == "with" and words[2] in ("advantage", "disadvantage"):
            words = words[:1]
        if len(words) >= 2 and words[0] == "number" and (number(" ".join(words[1:])) or 0) >= 8:
            words = words[1:]   # v2.58: "Number twelve." (a low "number three" is more often a map token)
        if 1 <= len(words) <= 2:
            n = number(" ".join(words))
            if n is not None and 1 <= n <= 45:
                out.append({"kind": "d20", "die": None, "bonus": None, "total": n, "nat": None, "said": clean.strip()})
    if not out and not damage:   # v2.84: "Uh, yeah, twenty-three.", "we're like twenty-two": over 20 said alone is a total
        m = re.fullmatch(rf"\W*(?:(?:uh|um|oh|yeah|okay|so|like|we'?re|i'?m|it'?s)\W+)+(?P<n>{_NUM})\W*", clean, re.I)
        if m and 21 <= (number(m.group("n")) or 0) <= 30:
            out.append({"kind": "d20", "die": None, "bonus": None, "total": number(m.group("n")), "nat": None, "said": m.group("n")})
    faces = said_faces(text)
    if faces and not out and not damage:
        damage.append({"kind": "damage", "dice": [], "die": None, "bonus": None, "total": sum(faces), "nat": None, "said": text.strip()})
    out = _one_number(out)
    pair = _PAIR.search(clean)
    if pair and len(out) == 1 and out[0]["total"] == number(pair.group("a")) and out[0]["bonus"] is None and out[0]["total"] <= 20 and 1 <= number(pair.group("b")) <= 20:
        out[0]["pair"] = (out[0]["total"], number(pair.group("b")))
    if taken_back is not None:
        for r in out + damage:
            if r.get("kind") != "dc" and r.get("total") is not None:
                r["corrected_from"] = taken_back
                break
    return out + damage


# v2.83: only while a skill check, ability check or save still waits for its number
_STAT_TALK = re.compile(r"\b(?:stats?|scores?|modifiers?|passive|AC|armou?r class|DC)\b", re.I)
_ALONE = re.compile(rf"(?:(?:um+|uh+|er+|oh|ah|so|okay|ok|well|nah|no|yeah|yes|just|only|like|sorry|a|an|dirty|total(?: of)?|"
                    rf"it'?s|it is|that'?s|that is|that (?:one|was)(?: is| was|'?s)?|i(?:'?m| am) (?:on|at|going with)|we(?:'re| are)|high on|i (?:got|have))\s+)*"
                    rf"(?P<n>{_NUM})(?:\s+(?:that (?:was|is)|total|sorry|then|okay|yeah))?", re.I)


# v2.83: a question about a bonus or hit points; the number after it is the answer to that, not to the check
_SIDE_Q = re.compile(r"\bwhat(?:'?s| is| are) (?:your|my|his|her|the|their) (?:\w+ )?(?:plus(?:es)?|bonus|proficiency|modifier|mod)\b"
                     r"|\bhow (?:much|many) (?:health|hp|hit points?)\b", re.I)
_BARE_OR_HAVE = re.compile(rf"\W*(?:i(?:'ve| have)?(?: got)?\s+|it'?s\s+(?:a\s+)?|plus\s+)?{_NUM}\W*", re.I)
_NOT_ALONE = re.compile(r"\bplus\b|\bminus\b|\+|\bd\s?\d|\d\.\d|\b(?:what|was it|how)\b[^.!]*\?", re.I)
_OWN_ROLL = re.compile(r"\bI(?:'?m| am|'?ll| will)? (?:gonna |going to |just )*roll\b", re.I)   # the DM rolling for a creature


def alone_number(text):
    """The one number standing on its own between other words in a line: "Sorry, 22.", "11. No.", "Not very good. Seven.",
    "Well, that one is a 17." -> [d20 result] or []. Loose on purpose: find_rolls uses it only for a check that is
    still waiting for its number. Two different numbers, a measure, dice or "plus" on the line: nothing."""
    text = text or ""
    if (_MEASURE.search(text) or _WOULD_HAVE.search(text) or counting(text) or _NOT_ALONE.search(text)
            or len({number(w) for w in _COUNT_NUM.findall(text)} - {None, 1}) > 1):   # "One, two, three." ("that one is a 17" is fine)
        return []
    said = {}
    for part in re.split(r"[.,!?;:\u2026]+|\s-+\s", text):
        m = _ALONE.fullmatch(part.strip())
        n = number(m.group("n")) if m else None
        if n is not None and 1 <= n <= 40 and m.group("n").lower() not in ("one", "two"):   # "Yeah, one.": too often a count
            said.setdefault(n, part.strip())
    if len(said) != 1:
        return []
    n, words = next(iter(said.items()))
    return [{"kind": "d20", "die": None, "bonus": None, "total": n, "nat": None, "said": words, "alone": True}]


# ---------- rolls nobody asked for, the DM's attacks, names (v2.40) -------------------------------
_MEASURE = re.compile(r"\b(?:foot|feet|ft|tall|wide|long|high|deep|hours?|minutes?|seconds?|gold|gp|silver|copper|speed|"
                      r"years?|days?|miles?|weeks?|months?|o'?clock|percent|pounds?|lbs?|times?|people)\b", re.I)
_ROLLED = re.compile(rf"\brolled\s+(?:a |an )?{_NUM}\b(?!\s*(?:d\s?\d|times|ones|twos|in a row))", re.I)
# said by the DM: "does a 15 hit?", "what's your AC?", "this is going to hit you", "it bites you"
# v2.43: more of the ways the DM says it ("lunges at you", "has a go at you", "makes a grab for you",
# "The wolf is going to attack you", "What is your AC?", "the tail comes round to hit you")
_DM_ATTACK = re.compile(rf"\b(?:does|do|would|will|did)\s+(?:a |an )?{_NUM}\s+(?:hit|beat|get|meet)\b"
                        r"|\bwhat(?:'?s| is) your (?:AC|armou?r class)\b|\bwhat AC\b|\b(?:going to|gonna|is to|will) hit you\b"
                        r"|\b(?:get|gets|beat|beats|meet|meets|hit|hits) your (?:AC|armou?r class)\b|\bagainst your (?:AC|armou?r)\b"
                        r"|\b(?:attacks?|swings? at|lunges? at|bites?|claws? at|slash(?:es)? at|strikes? at|shoots? at|fires? at"
                        r"|stabs? at|lashes out at|(?:takes?|have|has) a swing at|(?:going to|gonna|will|'ll) attack"
                        r"|smash(?:es)?(?: down on)?) you\b"
                        r"|\b(?:in for a|takes? a) swing\b"
                        # v2.58: "tries to shoot you", "you're going to get shot", "he shoots you"
                        r"|\b(?:tries|trying|try|trys|goes|going) to (?:shoot|hit|stab|attack|bite|strike|slash|claw|grab|bash|smack|punch|kick|slam) (?:you|him|her)\b"
                        r"|\b(?:going to|gonna|about to) get (?:shot|hit|stabbed|bitten)\b|\bshoots you\b"
                        # v2.61: "they're all coming for you", "he goes for you"
                        r"|\b(?:coming|comes|come|going|goes|go|charging|charges|runs|running) (?:for|at) you\b", re.I)
# said by a player about the DM's roll: "does it get my AC?", "does that hit me?"
_HIT_ME = re.compile(r"\b(?:get|gets|beat|beats|meet|meets|hit|hits) my (?:AC|armou?r class)\b|\bdoes (?:it|that|he|she) hit me\b"
                     r"|\b(?:what|how much) (?:did|does) (?:it|he|she) (?:roll|get)\b", re.I)
# said by a player about their own attack: "does that hit?", "does a 19 hit?"
_DOES_HIT = re.compile(rf"\b(?:does|would|will|did)\s+(?:that|it|this|mine|a {_NUM}|an {_NUM}|{_NUM})\s+hit\b(?!\s+(?:me|you)\b)", re.I)
# damage said about someone else's roll: "you did 10 damage to the wolf?", "6 damage with that hit?"
_ABOUT_OTHER = re.compile(r"\byou(?:'re| are)?\s+(?:do|did|doing|deal|dealt|dealing)\b|\byour\b[^.!]*\?\s*$", re.I)
_AC_SAID = re.compile(rf"\b(?:my )?(?:AC|armou?r class)\s+(?:is |of |'?s )?(?:a |an )?(?P<n>{_NUM})\b", re.I)
_ATTACK_NUMBER = re.compile(rf"\b(?:does|do|would|will|did)\s+(?:a |an )?(?P<n>{_NUM})\s+(?:hit|beat|get|meet)\b", re.I)


# a request in the same line as a number ("roll me a 15 dex save?", "give me a d20") is still a request
_ASKED = re.compile(r"\b(?:roll|make|give me|can you|could you|go ahead)\b[^.!]*(?:\?|$)|\?\s*$", re.I)


def attack_number(text):
    """The total in "does a 17 hit?" as a d20 result, or None."""
    m = _ATTACK_NUMBER.search(text or "")
    n = number(m.group("n")) if m else None
    if n is None or not 1 <= n <= 45:
        return None
    return {"kind": "d20", "die": None, "bonus": None, "total": n, "nat": None, "said": m.group(0)}


def unasked_roll(text):
    """A line that is clearly a roll although nobody asked for one: "17 plus 6", "I rolled a one", "D12 plus seven",
    "1d4 plus 4 plus 2d6", "Ten damage to the wolf". -> ('unknown', None) / ('damage', None) / None.
    Measurements ("five foot tall", "four hours") are left out."""
    text = text or ""
    if _MEASURE.search(text) or _WOULD_HAVE.search(text):
        return None   # v2.58: "he woulda rolled a 20 and got up anyway" is talk about what might have happened
    rs = read_results(text)
    if any(r.get("to_hit") and not r.get("hit_me") for r in rs):
        return ("attack", None)   # v2.55: "6 to hit"
    if text.strip().endswith("?") and not re.search(r"\bdamage\b", text, re.I) and not _IS_THAT.search(text):
        return None
    if any(r["kind"] == "d20" and r["die"] is not None and r["bonus"] is not None for r in rs):
        return ("unknown", None)
    if _ROLLED.search(text) and any(r["kind"] == "d20" for r in rs):
        return ("unknown", None)
    damage = [r for r in rs if r["kind"] == "damage"]
    if damage and said_faces(text):
        return ("damage", None)
    if any(r["dice"] and (len(r["dice"]) > 1 or r["bonus"] is not None or r["dice"][0][0] > 1) for r in damage):
        return ("damage", None)
    if any(r["total"] is not None for r in damage) and re.search(r"\bdamage\b", text, re.I) and not _TAKEN.search(text):
        return ("damage", None)
    return None


def named(text, people):
    """The first person named in a line. people: {spoken name (any case): canonical name}. -> canonical or ''."""
    low = (text or "").casefold()
    best = None
    for spoken, canonical in (people or {}).items():
        k = str(spoken or "").casefold().strip()
        if len(k) < 3:
            continue
        m = re.search(rf"\b{re.escape(k)}\b", low)
        if m and (best is None or m.start() < best[0] or (m.start() == best[0] and len(k) > best[1])):
            best = (m.start(), len(k), canonical)
    return best[2] if best else ""


def dm_attack_check(text, speaker, dm):
    """('dm_attack', None) when the line is the DM attacking a player (said by the DM, or a player asking whether it
    gets their AC), ('attack', None) for a player asking whether their own roll hits, else None."""
    is_dm = speaker in dm
    if is_dm and (_DM_ATTACK.search(text or "") or _TO_HIT.search(text or "")):   # v2.55: "19 to hit"
        return ("dm_attack", None)
    m = _TO_HIT.search(text or "")
    if not is_dm and dm and m and m.group("me"):   # v2.55: "23 to hit me"
        return ("dm_attack", None)
    if not is_dm and dm and _HIT_ME.search(text or ""):
        return ("dm_attack", None)
    if not is_dm and _DOES_HIT.search(text or ""):
        return ("attack", None)
    return None


# ---------- v2.56: contests, a roll asked for long before its number, initiative said as a joke ----------------
# "beat his Perception with a Sleight of Hand", "against her passive Insight", "Stealth against their Perception"
_OPPOSED = re.compile(rf"\b(?:beat|beats|against|versus|vs\.?|contest(?:ed)?\s+(?:by|against|with))\s+"
                      rf"(?:(?:his|her|its|their|the\s+\w+'?s?|\w+'s)\s+)?(?:passive\s+)?(?P<opp>{_SKILL_RX})\b", re.I)
# "there might be initiative soon", "if they spot us, it'll be initiative": talk about what might happen
_HYPOTHETICAL = re.compile(r"\b(?:gonna be|going to be|there'?ll be|there will be|it'?ll be|will be|would be|might be|"
                           r"could be|if)\b[^.?!]{0,40}\binitiative\b", re.I)
# v2.57: the DM saying the other side rolls ("the first guard rolling against you", "aginst" as Whisper writes it)
_AGAINST_YOU = re.compile(r"\b(?:rolling|rolls?|rolled)\s+ag(?:a)?inst\s+(?:you|him|her|them)\b|\bag(?:a)?inst you\b", re.I)
# v2.57: the other side's advantage ("I'll give them disadvantage", "they have advantage")
_THEY_ADV = re.compile(r"\b(?:give|gives|giving|gave)\s+(?:them|him|her|it)\s+(?P<a>dis)?advantage\b|"
                       r"\b(?:they|he|she|it)\s+(?:have|has|get|gets|got)\s+(?P<b>dis)?advantage\b", re.I)
_LOWER = re.compile(r"\b(?:smaller|lower|lowest|smallest)\b", re.I)
_HIGHER = re.compile(r"\b(?:higher|highest|bigger|biggest)\b", re.I)
_ORDINAL = re.compile(r"\b(first|second|third|fourth|fifth|other|last)\s+(?:one|guard|guy|of them)\b", re.I)
# v2.57: the side that rolls against each skill (for the rows under a contest)
CONTEST = {"Stealth": "Perception", "Sleight of Hand": "Perception", "Deception": "Insight", "Persuasion": "Insight",
           "Intimidation": "Insight", "Athletics": "Athletics", "Acrobatics": "Athletics", "Performance": "Insight"}
AGAINST_SKILLS = {"Stealth": ("Perception", "Investigation"), "Sleight of Hand": ("Perception", "Investigation"),
                  "Deception": ("Insight", "Perception"), "Persuasion": ("Insight",), "Intimidation": ("Insight",),
                  "Athletics": ("Athletics", "Acrobatics"), "Acrobatics": ("Athletics",), "Performance": ("Insight",)}
_ONLY_SKILL = re.compile(rf"\W*(?:an?\s+)?(?P<s>{_SKILL_RX})(?:\s+(?:check|roll|please))?\W*", re.I)
ASK_LONG = 100.0       # a skill check, ability check or save still waiting for its number, up to this many seconds
CONTEST_AFTER = 20.0   # the other side's roll in a contest, said up to this many seconds after the roll


def opposed_check(text, following=()):
    """v2.56: a contest ("beat his Perception with a Sleight of Hand"). -> (the check rolled, or None when not heard,
    the other side's skill), or None when the text is not a contest. following: [(seconds after, text)] of the next
    lines, for a "with a…" that someone else finishes ("Sleight. Of. Hand.") within 15 s."""
    t = skill_text(text)
    m = _OPPOSED.search(t)
    if not m:
        return None
    opp = SKILLS[m.group("opp").lower()]
    own = skill_named(t[m.end():]) or skill_named(t[:m.start()])
    if own is None:
        for dt, nxt in following:
            if dt > 15:
                break
            own = skill_named(nxt)
            if own:
                break
    if own == ("skill", opp):
        own = None
    return own, opp


def _strong_results(found):
    """The numbers in a line that are surely a d20 roll (a die and bonus, a natural 20 / 1, "rolled 17", "that's a
    25"), not a bare number: taken for an ask that is still waiting after its usual window (v2.56)."""
    said = re.compile(r"^(?:rolled|got|total|that'?s|that is|it'?s|it is|makes|gonna be|going to be|(?:max(?:imum)? )?roll of)\b", re.I)
    return [r for r in found if r.get("kind") == "d20" and not r.get("to_hit") and (r.get("nat") or 1 <= (r.get("total") or 0) <= 30)
            and (r.get("bonus") is not None or r.get("nat") or said.search(str(r.get("said") or "")))]


def pick_against(found, text, adv=""):
    """v2.57: the other side's number in one line: with two numbers, the lower one for disadvantage ("smaller number",
    or the DM said they have disadvantage), the higher for advantage, else a natural 20 / 1, else the last.
    -> (result, the number not used or None)."""
    d20 = [r for r in found if r.get("kind") == "d20" and (r.get("total") is not None or r.get("nat"))]
    if not d20:
        return None, None
    if len(d20) > 1:
        val = lambda r: r.get("total") if r.get("total") is not None else r.get("nat")
        low = _LOWER.search(text or "") or (adv == "dis" and not _HIGHER.search(text or ""))
        high = _HIGHER.search(text or "") and not _LOWER.search(text or "") or (adv == "adv" and not low)
        if low or high:
            keep = (min if low else max)(d20, key=val)
            other = next(r for r in d20 if r is not keep)
            return keep, val(other)
        if len(d20) == 2 and not any(r.get("nat") for r in d20):
            # v2.61: two numbers, nothing said about which counts: the last is kept, the other kept aside so an Adv / Dis
            # you set on that roll can pick the higher or lower
            return d20[-1], val(d20[0])
    return next((r for r in d20 if r.get("nat")), d20[-1]), None


def against_with_adv(against, adv):
    """v2.60: the other side's rolls in a contest with the Adv / Dis you set on the contest: where two numbers were
    said on one line, the lower is kept for disadvantage and the higher for advantage. Returns a new list (the rolls
    found are not changed)."""
    out = []
    for a in against or []:
        a = dict(a)
        if adv in ("adv", "dis") and a.get("dropped") is not None and a.get("total") is not None:
            keep = (min if adv == "dis" else max)(a["total"], a["dropped"])
            if keep != a["total"]:
                a["total"], a["dropped"], a["nat"] = keep, a["total"], None
        out.append(a)
    return out


def against_each_adv(against, advs):
    """v2.61: the other side's rolls with an Adv / Dis for each one (two guards, only one at disadvantage). advs: one
    value per roll ('adv', 'dis', 'both' or ''). Returns a new list; each roll keeps 'adv'."""
    out = []
    for n, a in enumerate(against or []):
        adv = advs[n] if n < len(advs) else ""
        out.append(dict(against_with_adv([a], adv)[0], adv=adv))
    return out


def _long_open(cur, t):
    """v2.56: a skill check, ability check, save or contest with no number yet stays open for ASK_LONG seconds
    (the table talks for a minute, then "18 plus 7"); a contest also takes the other side's roll after it."""
    if cur is None or t - cur["start"] > ASK_LONG:
        return False
    if not (cur["check"][0] in ("skill", "check", "save") or cur.get("opposed")):
        return False
    d20 = [r for r in cur["results"] if r.get("kind") == "d20"]
    if not d20:
        return True
    return bool(cur.get("opposed")) and t - max(r["end"] for r in d20) <= CONTEST_AFTER


def _against_value(a):
    return a.get("total") if a.get("total") is not None else (1 if a.get("nat") == 1 else None)


def contest_outcome(event):
    """v2.56: a contest's pass / fail from the two sides: ('pass'|'fail', evidence) or (None, ''). v2.57: every roll
    against it (two guards) has to be beaten. v2.61.1: a tie goes to the roller (the table's rule: "if it meets, it
    beats"; the AC and DC comparisons already count a meet as a hit / pass)."""
    against = [a for a in (event.get("against") or []) if _against_value(a) is not None]
    own = next((r for r in reversed(event.get("results") or []) if r.get("kind") == "d20" and r.get("total") is not None), None)
    if not against or own is None:
        return None, ""
    best = max(against, key=_against_value)
    theirs = _against_value(best)
    what = (f"{own['total']} against {event.get('opposed')} " + ", ".join(str(_against_value(a)) for a in against)
            + (" (natural 1)" if len(against) == 1 and best.get("nat") == 1 else ""))
    if own["total"] == theirs:
        return "pass", what + ": a tie, and if it meets it beats (your table's rule)"
    return ("pass" if own["total"] > theirs else "fail"), what


_ASK_TAIL = re.compile(r"\W*(?:check|save|saving throw)\b", re.I)
# v2.84 (N45): "I rolled a two and a three": two dice, for advantage or disadvantage
_PAIR = re.compile(rf"\b(?:rolled|got)\s+(?:a |an )?(?P<a>{_NUM})\s+and\s+(?:then\s+)?(?:a |an )(?P<b>{_NUM})\b(?!\s*(?:d\s?\d|plus|\+|damage|of|on))", re.I)


def find_rolls(segments, window=45.0, lead=12.0, people=None, dm=(), late_total=30.0, wide_lead=30.0):
    """Roll requests and the results said after them.
    -> [{'start','end','edit_id','asked_by','check','ask_text','context','results':[...],'target','target_sid','ac_said'}]
    'context' is the text from a little before the ask to the end of the window (to spot the weapon or spell named).
    v2.40: a line that is clearly a roll starts a row even when nobody asked (unasked_roll); the DM's attacks are
    rows of their own (dm: the DM's speaker ids); people ({spoken name: canonical}) gives the person named in the
    request ('target') and in each result line ('named'); a plain number said within late_total seconds of damage
    dice without a total ("1d4 plus 4 plus 2d6" … "14") is that damage's total, for whoever rolled the dice."""
    ordered = sorted(segments, key=lambda s: float(s["start"]))
    dm = set(dm or ())
    events, current = [], None
    declared = None   # v2.46: (time, speaker, text) of "I attack the wolf"
    last_heal = None   # v2.58: (time, amount) of the last healing said
    turn = None   # v2.79: (time, speaker) of the player the DM just handed the turn to
    for i, seg in enumerate(ordered):
        text = str(seg.get("text") or "")
        speaker = seg.get("speaker_id", "")
        t = float(seg["start"])
        if speaker not in dm and (_DECLARE.search(text) or _COMBAT_WORDS.search(text)) and not read_results(text):
            declared = (t, speaker, text.strip())   # v2.79: "I use my bonus action…" counts as saying what you do
        if dm and speaker in dm and _TURN_GIVEN.search(text):
            nxt = next((s for s in ordered[i + 1:i + 4] if float(s["start"]) - t <= 10
                        and s.get("speaker_id", "") and s.get("speaker_id", "") not in dm), None)
            turn = (t, nxt.get("speaker_id", "")) if nxt else None
        pending = current and current.get("_pending")
        in_window = current is not None and (t - current["start"] <= window or bool(pending and t - pending["t"] <= late_total))
        if (in_window and turn and turn[0] > current["start"] and turn[1] == speaker and current["results"]
                and not pending and speaker != current.get("asked_by")):
            in_window = False   # v2.79: the DM gave someone the turn after this roll had its number: a new roll
        if (in_window and declared and declared[1] == speaker and t - declared[0] <= 15 and speaker not in dm
                and current["asked_by"] != speaker and not (pending and pending["speaker"] == speaker and pending["t"] > declared[0])
                and any(r["kind"] == "d20" and r["total"] is not None for r in read_results(text))):
            in_window = False   # v2.46: someone else's roll was still open, but this player just said what they attack
        if (in_window and dm and speaker in dm and current["check"][0] in ("damage", "unknown") and current["asked_by"] not in dm
                and not detect_check(text) and _hit_reply(ordered, i, t, dm)
                and any(r["kind"] == "d20" and r["total"] is not None and r["die"] is None for r in read_results(text))):
            in_window = False   # v2.61: "That's a 23." "Nah, shield.": the DM's next attack, not part of the damage talk
        long_only = False
        if (not in_window and _long_open(current, t) and not detect_check(text) and not dm_attack_check(text, speaker, dm)
                and not (declared and declared[1] == speaker and t - declared[0] <= 15)):
            # v2.56: a check still waiting for its number: a sure roll said now is its number (the other side's roll
            # in a contest, when the DM says it); other talk is passed over and the check stays open
            if _strong_results(read_results(text)) and (speaker not in dm or current.get("opposed")):
                in_window = long_only = True
            elif not unasked_roll(text) and not _nat_said(text) and _heal_line(ordered, i, t) is None:
                continue
        if (in_window and current["check"][0] == "dm_attack" and speaker in dm and (_DM_ATTACK.search(text) or (_TO_HIT.search(text) and _attack_on_other(ordered, i, t, dm)))
                and not _AC_ASKED_ONLY.search(text)
                and any(r["kind"] == "d20" and r.get("total") is not None and t - r["end"] > 5 for r in current["results"])
                and _dm_number_soon(ordered, i, t, dm)):
            in_window = False   # v2.61: "…and Bramwick tries to bash him" and a new number: the DM's next attack
        check = dm_attack_check(text, speaker, dm) if not in_window or (current and current["check"][0] != "dm_attack") else None
        if check and check[0] == "attack" and in_window:
            check = None                # "does that hit?" inside a roll already found belongs to it
        if not check:
            check = detect_check(text)
        if not check and i and speaker == ordered[i - 1].get("speaker_id", "") and t - float(ordered[i - 1]["start"]) <= 10 and _ASK_TAIL.match(text):
            # v2.84: an ask cut in two lines: "…you need a strength" "check."
            joined = detect_check(" ".join(str(ordered[i - 1].get("text") or "").split()[-4:]) + " " + " ".join(text.split()[:3]))
            check = joined if joined and joined[0] in ("skill", "check", "save") and joined[1] else None
        if not check and speaker in dm:
            m = _ONLY_SKILL.fullmatch(skill_text(text).strip())
            if m:   # v2.57: the DM saying only "Perception." is asking for it
                check = ("skill", SKILLS[m.group("s").lower()])
        unasked = False   # v2.43: a row nobody asked for shows "—" under Asked by
        heal_n = None
        if not check and not in_window and declared and declared[1] == speaker and t - declared[0] <= 15 and not counting(text):
            plain = [r for r in read_results(text) if r["kind"] == "d20" and r["total"] is not None and 5 <= r["total"] <= 45]
            if plain:   # v2.46: "I attack the wolf." … "So, that's a 13."
                check = ("attack", None); unasked = True
        turn_guess, dm_alone = False, []
        if (not check and not in_window and turn and turn[1] == speaker and 0 < t - turn[0] <= 90 and speaker not in dm
                and _BARE_NUMBER.fullmatch(text.strip()) and not counting(text)):
            plain = [r for r in read_results(text) if r["kind"] == "d20" and r["total"] is not None and 5 <= r["total"] <= 30]
            if plain:   # v2.79: "Robin, you're up." … "Seventeen.": a number on its own in your turn, likely an attack
                check = ("attack", None); unasked = True; turn_guess = True
        if not check and not in_window and speaker not in dm and _SELF_HIT.search(text) and not counting(text):
            plain = [r for r in read_results(text) if r["kind"] == "d20" and r["total"] is not None and 5 <= r["total"] <= 45]
            if plain:   # v2.58: "I don't think I hit, because that is a 16."
                check = ("attack", None); unasked = True
        if not check and not in_window and dm and speaker not in dm and _BARE_NUMBER.fullmatch(text.strip()) and not counting(text):
            plain = [r for r in read_results(text) if r["kind"] == "d20" and r["total"] is not None and 5 <= r["total"] <= 45]
            if len(plain) == 1 and _dm_confirms(ordered, i, t, dm, plain[0]["total"]):
                check = ("attack", None); unasked = True   # v2.83: "Ten." and the DM answers "Ten, still hit.": the player's attack
        if not check and not in_window and dm and speaker in dm and not counting(text):
            plain = [r for r in read_results(text) if r["kind"] == "d20" and r["total"] is not None and 5 <= r["total"] <= 40]
            missed = bool(plain) and _missed_after(ordered, i, t, dm)
            if plain and (missed or _hit_reply(ordered, i, t, dm) or _taken_after(ordered, i, t, dm)):
                check = ("dm_attack", None)   # v2.58: "Okay, that's a 17+." "It hits." (v2.61: or "You take six damage.")
            elif not plain and any(5 <= r["total"] <= 40 for r in alone_number(text)) and _hit_reply(ordered, i, t, dm):
                dm_alone = alone_number(text)
                check = ("dm_attack", None)   # v2.86: "That one is a... 15." "Yeah, it hits.": only with a player's answer
        if (not check and in_window and dm and speaker in dm and current["check"][0] in ("damage", "dm_attack") and current["results"]
                and t - current["results"][-1]["start"] > 8 and not counting(text) and _hit_reply(ordered, i, t, dm)):
            plain = [r for r in read_results(text) if r["kind"] == "d20" and r["total"] is not None and 5 <= r["total"] <= 40]
            alone = [] if plain else [r for r in alone_number(text) if 5 <= r["total"] <= 40]
            if plain or alone:   # v2.86: the damage of the first swing is known, and the DM's next number hits too: a new attack
                check = ("dm_attack", None); dm_alone = alone
        if not check:
            heal_n = _heal_line(ordered, i, t)
            if heal_n is not None and last_heal and last_heal[1] == heal_n and t - last_heal[0] <= 30:
                last_heal, heal_n = (t, heal_n), None   # "You got that five healing." "Yes, five healing": said again
                continue
            if heal_n is not None:
                last_heal = (t, heal_n)
                check = ("healing", None); unasked = True   # v2.58: "You get seven." after "Can anyone heal him?"
        if not check and not in_window:
            check = unasked_roll(text); unasked = bool(check)
            if check == ("damage", None) and speaker not in dm and dm and _echo_of_taken(ordered, i, t, text):
                check, unasked = None, False   # v2.61: "You deserve that two bludgeoning damage": the DM's damage said again
        elif not check and current["check"][0] in ("damage", "dc") and unasked_roll(text) == ("unknown", None):
            check = ("unknown", None); unasked = True   # "17 plus 6" just after someone talked about damage is a new d20 roll
        if not check and _nat_said(text) and not in_window and not _WOULD_HAVE.search(text):
            check = ("unknown", None); unasked = True   # a natural 20 / 1 said on its own is worth a row
        if check and check[0] != "dm_attack" and not unasked and read_results(text) and not _ASKED.search(text):
            unasked = True   # the line gives its own result ("Ten points of damage"): said, not asked for
        if check and check[0] == "damage" and in_window and current["check"][0] in ("attack", "spell_attack", "unknown", "dm_attack"):
            check = None                # "…and the damage" after an attack belongs to that attack
        if check and check[0] == "dc" and in_window:
            check = None
        if (check == ("initiative", None) and in_window and current["check"][0] != "initiative"
                and _HYPOTHETICAL.search(text)):
            check = None   # v2.56: "there might be initiative soon" while a roll is open: talk, not a new roll
        opposed = None
        if check and check[0] in ("skill", "check") and not (in_window and current.get("opposed")):
            oc = opposed_check(text, [(float(s["start"]) - t, str(s.get("text") or "")) for s in ordered[i + 1:i + 6]])
            if oc:   # v2.56: "beat his Perception with a…" "Sleight of hand.": a Sleight of Hand check against Perception
                check, opposed = (oc[0] or ("unknown", None)), oc[1]
        elif check and check[0] in ("skill", "check") and in_window and current.get("opposed") and current["check"][0] in ("unknown",) + (check[0],):
            check = None   # the skill named for the contest already open
        if check:
            same = current and current["check"] == check and t - current["start"] < 8
            if not same:
                before = " ".join(str(s.get("text") or "") for s in ordered[max(0, i - 6):i] if t - float(s["start"]) <= lead)
                if declared and declared[1] == speaker and t - declared[0] <= 15 and declared[2] not in before:
                    before = (declared[2] + " " + before).strip()
                if check[0] in ATTACKISH + ("damage",) and speaker not in dm:
                    # v2.61: the roller's own lines from 30 s before ("I'm going to booming blade for my short sword"): the
                    # weapon or spell used is often said a while before the number
                    own = [str(s.get("text") or "").strip() for s in ordered[max(0, i - 15):i]
                           if s.get("speaker_id", "") == speaker and t - float(s["start"]) <= wide_lead]
                    own = [x for x in own if x and x not in before]
                    if own:
                        before = (" ".join(own) + " " + before).strip()
                current = {"start": t, "end": float(seg["end"]), "edit_id": seg.get("_edit_id"), "asked_by": speaker,
                           "check": check, "ask_text": text.strip(), "context": (before + " " + text).strip(), "results": [],
                           "target": named(text, people), "target_sid": "", "ac_said": None, "_pending": None,
                           "unasked": unasked, "_asked_roll": None}
                if opposed:
                    current["opposed"] = opposed
                if turn_guess:
                    current["turn_guess"] = True
                if speaker in dm and check[0] in ("save", "skill", "check"):
                    npc = npc_roller(text)
                    if npc:   # v2.79: "The goblin makes a Dexterity save": the DM's roll for a creature
                        current["npc"] = npc
                if check[0] == "dm_attack":
                    if speaker not in dm:
                        current["target_sid"] = speaker      # "does it get my AC?"
                    else:                                     # the first player to answer
                        nxt = next((s for s in ordered[i + 1:] if float(s["start"]) - t <= 15
                                    and s.get("speaker_id", "") and s.get("speaker_id", "") not in dm), None)
                        current["target_sid"] = nxt.get("speaker_id", "") if nxt else ""
                        current["target_guess"] = bool(nxt)   # v2.58: nobody said who: the first player to answer
                        if not current["target"] and not _hit_reply(ordered, i, t, dm):
                            current["target"] = _gone_for(ordered, i, t, dm, people)   # v2.155: the one the DM said it goes for
                events.append(current)
                in_window = True
            elif text.strip() not in current["context"]:
                current["context"] += " " + text.strip()
        if in_window:
            if seg is not ordered[0] and text.strip() and text.strip() not in current["context"]:
                current["context"] += " " + text.strip()
            kind = current["check"][0]
            if (kind in ATTACKISH and dm and speaker in dm and _HIT_SAID.search(text) and not _NOT_HIT.search(text)
                    and any(x["kind"] == "d20" for x in current["results"])):
                current["hit_said"] = t   # v2.61: "16 will hit", "That'll hit": the numbers after it are the damage
            if kind == "dm_attack":
                m = _AC_SAID.search(text)
                if m and speaker not in dm and current["ac_said"] is None:
                    current["ac_said"] = number(m.group("n"))
                if _WHAT_ROLL.search(text):
                    current["_asked_roll"] = t   # v2.46: "What did it roll?": the bare number said next is the DM's
                if speaker not in dm and _SHIELD.search(text) and not current.get("shield"):
                    current["shield"] = {"t": t, "speaker": speaker, "text": text.strip()}
            pend0 = current.get("_pending")
            faces = (dice_faces(text, pend0.get("dice"), pend0.get("bonus")) if pend0 and pend0.get("speaker") == speaker
                     and t - pend0["t"] <= late_total and seg.get("_edit_id") != pend0["edit_id"] else None)
            plus = _PLUS_ONLY.fullmatch(text.strip())
            last20 = next((x for x in reversed(current["results"]) if x["kind"] == "d20"), None)
            opener = current["asked_by"] == speaker or any(x.get("speaker") == speaker and x["kind"] == "d20" for x in current["results"])
            if faces:   # v2.54: "6, 4, and 1" after "3d6 plus 3": the damage total is 6 + 4 + 1 + 3 = 14
                found = [{"kind": "damage", "dice": [], "bonus": None, "total": sum(faces) + (pend0.get("bonus") or 0),
                          "die": None, "nat": None, "said": text.strip(), "faces": faces}]
            elif kind == "healing":
                found = ([{"kind": "healing", "dice": [], "bonus": None, "total": heal_n, "die": None, "nat": None,
                           "said": text.strip()}] if heal_n is not None else [])
            elif (plus and kind in ("attack", "spell_attack", "dm_attack", "unknown") and last20 and last20.get("speaker") == speaker and last20["die"] is None and last20["bonus"] is None
                  and not any(x["kind"] == "damage" and x["start"] > last20["start"] for x in current["results"])
                  and not current.get("hit_said")
                  and last20["total"] is not None and not last20.get("nat") and t - last20["start"] <= 8
                  and number(plus.group("n")) is not None and number(plus.group("n")) <= 15):
                # v2.58: "Number twelve." … "Plus four.": one roll, 12 + 4 = 16
                b = number(plus.group("n"))
                last20.update(die=last20["total"], bonus=b, total=last20["total"] + b, said=f"{last20['said']} … {text.strip()}",
                              text=f"{last20['text']} … {text.strip()}", end=float(seg["end"]))
                current["end"] = max(current["end"], float(seg["end"]))
                found = []
            elif (kind in ("attack", "spell_attack", "unknown") and opener and _DIE_PLUS_OPEN.search(text)
                  and not any(r["kind"] == "damage" for r in read_results(text))
                  and any(x["kind"] == "d20" and ((x.get("total") or 0) >= 5 or x.get("nat") == 20) for x in current["results"])):
                # v2.58: "Um, five plus..." after the hit: the damage die said, the bonus left for the sheet
                n = number(_DIE_PLUS_OPEN.search(text).group("n"))
                found = ([{"kind": "damage", "dice": [], "bonus": None, "total": None, "die": None, "nat": None,
                           "said": text.strip(), "faces": [n], "open_bonus": True}] if n and 1 <= n <= 12 else [])
            else:
                found = read_results(text)
                waits = kind in ("skill", "check", "save")
                if waits and _STAT_TALK.search(text):
                    current["stat_talk"] = True
                if (waits and t - current.get("_side_q", -99) <= 8 and _BARE_OR_HAVE.fullmatch(text.strip())
                        and any(r.get("total") is not None for r in found)):
                    found = []; current["_side_q"] = -99   # v2.83: "What's your plus?" … "5.": the answer, not the roll
                if waits and not found and _SIDE_Q.search(text):
                    current["_side_q"] = t
                if (not found and waits and speaker not in dm and not current.get("stat_talk")
                        and not (current["asked_by"] in dm and _OWN_ROLL.search(current["ask_text"]))
                        and not any(x["kind"] == "d20" and not (x.get("alone") and x["speaker"] == speaker and t - x["start"] <= 8)
                                    for x in current["results"])):   # the second die of an advantage: "Eight, that was." "Nah, twenty."
                    found = alone_number(text)   # v2.83: "Sorry, 22.", "Not very good. Seven.": the number the check waits for
                found = found or dm_alone
            if long_only:
                found = _strong_results(found)
            if kind in ("skill", "check") and dm and speaker in dm:
                m = _THEY_ADV.search(text)
                if m:   # v2.57: "I'll give them disadvantage": the other side's roll
                    current["against_adv"] = "dis" if (m.group("a") or m.group("b")) else "adv"
                if not current.get("opposed") and _AGAINST_YOU.search(text):
                    # v2.57: "First guard rolling against you": a contest (Stealth against Perception)
                    current["opposed"] = CONTEST.get(current["check"][1], "the other side")
            if current.get("opposed") and dm and speaker in dm:
                # v2.56 / v2.57: the DM's numbers in a contest are the other side's rolls (before or after the roll),
                # one per line: "Max roll of a 9." "Second one… rolled a 19, take the smaller… max roll of 11."
                r, dropped = pick_against(found, text, current.get("against_adv", ""))
                if r is not None:
                    o = _ORDINAL.search(text)
                    current.setdefault("against", []).append(
                        {"total": r.get("total"), "nat": r.get("nat"), "text": text.strip(), "start": t, "end": float(seg["end"]),
                         "edit_id": seg.get("_edit_id"), "speaker": speaker, "dropped": dropped,
                         "label": (o.group(1).lower() + " one") if o else ""})
                    current["opponent_roll"] = current["against"][-1]
                    current["end"] = max(current["end"], float(seg["end"]))
                found = [r for r in found if r.get("kind") != "d20"]
            if kind in ("dm_attack", "attack") and not any(r["kind"] == "d20" for r in found) and attack_number(text):
                found.insert(0, attack_number(text))   # "does a 17 hit?"
            for r in found:
                if r["kind"] == "damage" and kind not in ("attack", "spell_attack", "damage", "unknown", "dm_attack"):
                    continue   # dice during a skill check or save are something else (a loot table, a d12 …)
                if kind == "death" and r["kind"] == "d20" and any(x["kind"] == "d20" for x in current["results"]):
                    continue   # v2.58: a death save is one roll; numbers in the DM's story after it ("two deep cuts") are not its result
                if (kind in ("attack", "spell_attack", "unknown") and current.get("unasked") and r.get("nat") and dm
                        and speaker not in dm and speaker != current["asked_by"]
                        and any(x.get("speaker") == current["asked_by"] and x["kind"] == "d20" for x in current["results"])):
                    continue   # v2.58: someone else joking "that's a nat 20" while the roller re-rolls
                if (kind == "dm_attack" and current.get("target_guess") and speaker in dm and r["kind"] == "d20"
                        and not any(x["kind"] == "d20" for x in current["results"])):
                    replier = _hit_reply(ordered, i, t, dm)
                    if replier:   # v2.58: the one who answers "It hits" to the DM's number is the one attacked
                        current["target_sid"] = replier
                asked = current.get("_asked_roll")
                if (kind == "dm_attack" and dm and speaker not in dm and asked is not None and t - asked <= 8 and r["kind"] == "d20"
                        and r["die"] is None and r["bonus"] is None and not any(x["kind"] == "d20" for x in current["results"])):
                    # v2.46: "What did it roll?" … "22." The answer is the DM's number even when the line is labelled
                    # as a player (the speaker labels often get a quick answer wrong)
                    r = {**r, "dm_answer": True}
                    current["_asked_roll"] = None
                elif (kind == "dm_attack" and dm and speaker not in dm and r.get("hit_me")
                      and not any(x["kind"] == "d20" for x in current["results"])):
                    r = {**r, "restated": True}   # v2.55: "23 to hit me": the DM's number said back by the one attacked
                    if not current.get("target_sid") and not current.get("target"):
                        current["target_sid"] = speaker
                elif kind == "dm_attack" and dm and speaker not in dm:
                    continue   # the DM's roll is the DM's number; players answering ("16?") are not it
                if kind == "dm_attack" and _AC_SAID.search(text) and r["kind"] == "d20" and r["die"] is None:
                    continue   # "AC 16" is not the roll
                if kind == "damage" and r["kind"] == "d20" and r["die"] is None and r["total"] is not None and not r.get("to_hit"):
                    r = {**r, "kind": "damage", "dice": [], "bonus": None}   # "Nine." after "roll damage"
                credit = None
                if (kind in ATTACKISH and dm and r["kind"] == "d20" and r["die"] is None and r["bonus"] is None and not r["nat"]
                        and r["total"] is not None and not r.get("to_hit")):
                    roller = _roller(current)
                    dmg_said = [x for x in current["results"] if x["kind"] == "damage" and x.get("total") is not None]
                    mine = [x for x in current["results"] if x.get("speaker") == roller]
                    near_roller = speaker == roller or (speaker not in dm and mine and t - max(x["end"] for x in mine) <= 6)
                    if dmg_said and dmg_said[-1]["total"] == r["total"] and t - dmg_said[-1]["end"] <= 30:
                        # v2.61: "That makes 15." / "15?" after the damage came to 15: the damage said again, not a d20
                        r = {**r, "kind": "damage", "dice": [], "bonus": None, "said_again": True}
                        credit = dmg_said[-1].get("speaker") or roller
                    elif (current.get("hit_said") and speaker not in dm and near_roller and t - current["hit_said"] <= 20
                          and r["total"] <= 60 and not re.search(r"\brolled\b", text, re.I)
                          and (speaker == roller or len(re.findall(r"[a-z0-9]+", text.lower())) <= 2)):
                        # v2.61: "16 will hit." … "6": after it hits, the roller's plain number is the damage
                        r = {**r, "kind": "damage", "dice": [], "bonus": None}
                        credit = roller
                    elif (speaker not in dm and speaker != roller and near_roller
                          and any(x.get("total") == r["total"] for x in current["results"])):
                        credit = roller   # v2.61: someone else saying the roller's number back
                if (r["kind"] == "damage" and r.get("total") is not None and not credit and dm and speaker in dm
                        and kind in ATTACKISH + ("damage",) and current["asked_by"] not in dm):
                    credit = _damage_owner(current, r["total"], text, t, dm)   # v2.83: "That's 23 points of damage" is the player's
                extra = {"speaker": speaker, "edit_id": seg.get("_edit_id"), "start": t, "end": float(seg["end"]),
                         "text": text.strip(), "named": named(text, people),
                         "about_other": bool(r["kind"] == "damage" and _ABOUT_OTHER.search(text))}
                pend = current["_pending"]
                plain = (r["kind"] == "d20" and r["die"] is None and r["bonus"] is None and not r["nat"] and r["total"] is not None
                         and not r.get("to_hit"))   # v2.55: "a 12 to hit" is never a damage total
                said_total = r["kind"] == "damage" and not r["dice"] and r["total"] is not None
                if pend and t - pend["t"] <= late_total and (plain or said_total) and seg.get("_edit_id") != pend["edit_id"]:
                    # the total of the damage dice said a moment ago, by the roller or read out by someone else
                    r = {**r, "kind": "damage", "dice": [], "bonus": None, "die": None}
                    if pend["speaker"] in dm and speaker not in dm and kind != "dm_attack" and _roller(current) not in dm:
                        extra.update(total_for=pend["said"])   # v2.104: the DM only said which die to roll; the number is the player's
                    else:
                        extra.update(speaker=pend["speaker"], said_by=speaker, total_for=pend["said"], named=pend["named"])
                    current["_pending"] = None
                elif r["kind"] == "damage" and r["dice"] and r["total"] is None:
                    current["_pending"] = {"t": t, "speaker": speaker, "edit_id": seg.get("_edit_id"), "said": r["said"],
                                           "named": extra["named"], "dice": r["dice"], "bonus": r.get("bonus")}
                elif r["kind"] == "damage" and r["total"] is not None:
                    current["_pending"] = None
                if credit and credit != speaker:
                    extra.update(speaker=credit, said_by=speaker)
                current["results"].append({**r, **extra})
                current["end"] = max(current["end"], float(seg["end"]))
            if kind == "healing":
                current = None   # v2.58: a healing amount is one line; the next numbers are something else
        elif current is not None:
            current = None
    starts = [float(x["start"]) for x in ordered]
    import bisect
    for e in events:
        e.pop("_pending", None)
        e.pop("_asked_roll", None)
        e.pop("_side_q", None)
        # v2.41: the lines from 30 s before the roll to its end, to spot the spell cast and a critical hit
        lo = bisect.bisect_left(starts, e["start"] - wide_lead)
        hi = bisect.bisect_right(starts, e["end"])
        e["wide_context"] = " ".join(str(x.get("text") or "").strip() for x in ordered[lo:hi])
        # what the roller, the asker and the DM said from 10 s before to 3 s after the first d20 number (for advantage).
        # v2.54: the d20 part only: advantage is said before or with the d20 roll; up to the last damage number it took in talk
        # about someone else ("the cleric should have had disadvantage" half a minute after the attack and its damage)
        who = {e["asked_by"]} | {r.get("speaker", "") for r in e["results"]} | dm
        d20_ends = [r["end"] for r in e["results"] if r.get("kind") == "d20"]
        last = (d20_ends[0] + 3) if d20_ends else max([r["end"] for r in e["results"]] or [e["end"] + 10])
        lo, hi = bisect.bisect_left(starts, e["start"] - 10), bisect.bisect_right(starts, last)
        e["adv_text"] = " ".join(str(x.get("text") or "").strip() for x in ordered[lo:hi] if x.get("speaker_id", "") in who)
        # v2.44: a roll nobody asked for with nothing about a roll in the 30 s before it: maybe a gap in the transcript
        if e.get("unasked"):
            lo = bisect.bisect_left(starts, e["start"] - 30)
            before = [str(x.get("text") or "") for x in ordered[lo:] if float(x["start"]) < e["start"]]
            e["no_lead"] = not any(detect_check(b) or _DM_ATTACK.search(b) or _CAST.search(b) or _LEAD.search(b) for b in before)
        if e["check"][0] == "dm_attack" and not e.get("shield"):
            last = max([r["end"] for r in e["results"]] or [e["end"]])
            lo = bisect.bisect_right(starts, e["start"])
            for x in ordered[lo:]:
                if float(x["start"]) - last > 15:
                    break
                if x.get("speaker_id", "") not in dm and _SHIELD.search(str(x.get("text") or "")):
                    e["shield"] = {"t": float(x["start"]), "speaker": x.get("speaker_id", ""), "text": str(x.get("text")).strip()}
                    break
        if e["check"][0] == "dm_attack" and e.get("shield") and not e.get("target") and (not e.get("target_sid") or e.get("target_guess")):
            e["target_sid"], e["target_guess"], e["target_shield"] = e["shield"]["speaker"], False, True   # v2.84: who casts Shield is attacked
        # v2.44: "What is your AC?" answered with a bare number ("16."): offered as the AC, never used on its own
        if e["check"][0] == "dm_attack" and e.get("ac_said") is None and _AC_ASKED.search(e["ask_text"]):
            lo = bisect.bisect_right(starts, e["start"])
            for x in ordered[lo:]:
                if float(x["start"]) - e["start"] > 10:
                    break
                m = _BARE_NUMBER.fullmatch(str(x.get("text") or "").strip())
                if m and x.get("speaker_id", "") not in dm and number(m.group("n")) and 5 <= number(m.group("n")) <= 30:
                    e["ac_answer"] = {"n": number(m.group("n")), "speaker": x.get("speaker_id", ""), "text": str(x.get("text")).strip()}
                    break
    for e in events:
        attack_by_hit(e, ordered, starts, dm)
        for n, r in enumerate(e["results"]):   # v2.120: "Nine." ... "Nine points of cold damage.": no d20 roll of nine
            if (r["kind"] == "d20" and r.get("total") is not None and r.get("die") is None and r.get("bonus") is None and not r.get("nat") and not r.get("to_hit")
                    and (n or e["check"][0] not in ATTACKISH)):
                k = next((i for i in range(bisect.bisect_left(starts, r["start"]), min(len(ordered), bisect.bisect_left(starts, r["start"]) + 6)) if ordered[i].get("_edit_id") == r.get("edit_id")), None)
                if k is not None and _said_as_damage(ordered, k, r["total"]):
                    r.update(kind="damage", dice=[], was_d20=True)
        if e["check"][0] == "attack" and e.get("unasked") and e["asked_by"] not in dm:
            lo = bisect.bisect_left(starts, e["start"] - 30)   # v2.83: a spell named by the roller just before: a spell attack
            own = " ".join(str(x.get("text") or "") for x in ordered[lo:] if float(x["start"]) < e["start"] and x.get("speaker_id", "") == e["asked_by"])
            if _ATTACK_SPELL.search(own) and not _WEAPON_WORD.search(own) and not weapon_cantrip_in(own):
                e["check"] = ("spell_attack", None)
        hit = _unsaid_hit(e, ordered, starts, dm)
        if hit:   # v2.58: "It does 1d8 plus 2." "That hits." "It drops.": the attack, no number said
            e["check"] = ("attack", None)
            e["results"].insert(0, hit)
    extra = initiative_countdown(ordered, dm, people, events)   # v2.55
    if extra:
        events = sorted(events + extra, key=lambda e: e["start"])
    # v2.128: "are we still in initiative?" is not an ask for a roll
    return [e for e in events if e["results"] or e["check"][0] != "initiative" or not is_talk(e.get("ask_text"))]


# v2.109: a number whose kind nobody said is an attack when a hit or a miss is said in its line or just after, or its roller then names a damage die
_HIT_TALK = re.compile(rf"\b(?:that|it|this|\d+|{_NUM})(?:'?ll| will| does| is going to|'?s going to|'?s)?\s+(?:definitely |just |also |not )?(?:hits?|hitting)\b|\bwell hit\b"
                       r"|^\W*(?:yeah,? |yep,? |okay,? |i'?ll )?(?:hits?|miss(?:es)?)\b(?: him| it| her)?\W*$|\b(?:he|she|it|that|you|doesn'?t|does not|won'?t) (?:hit|miss(?:es|ed)?)\W*$|\bto hit\b", re.I)
_DAMAGE_DIE = re.compile(r"\b(?:\d+|one|two|three|a|an)?\s?-?d\s?(?:4|6|8|10|12|four|six|eight|ten|twelve)\b|\bsneak attack\b|\bsneak damage\b|\broll (?:for |your )?damage\b", re.I)
_CHECK_TALK = re.compile(r"\b(?:(?:dex\w*|con\w*|str\w*|wis\w*|int\w*|cha\w*|death)[\s-]+sav(?:e|es|ing)|saving throw|check|initiative|dc)\b", re.I)
_TOLD_OTHER = re.compile(r"\bif\b|\byou(?:'ve| have| had)?\s+(?:just |only |actually |already )?(?:rolled|got)\b", re.I)   # "you rolled a one", "if you rolled a one": not the speaker's own number
KIND_WITHIN, DAMAGE_WITHIN = 8.0, 30.0


def _said_as_damage(ordered, i, total):
    """The total is called damage in its own line or in the next three lines within 8 s ("Five plus three." "Eight damage?")."""
    t1 = float(ordered[i]["end"])
    return any(d.get("total") == total for y in ordered[i:i + 4] if float(y["start"]) - t1 <= KIND_WITHIN for d in read_damage(str(y.get("text") or "")))


def attack_by_hit(e, ordered, starts, dm):
    """Gives an event nobody named its kind (attack) by what is said just after, and makes the roller's later numbers damage once the hit is said or the damage die named."""
    import bisect
    if e["check"][0] not in ("unknown", "attack", "spell_attack") or not e["results"] or e.get("opposed"):
        return
    ix = lambda r: next((k for k in range(bisect.bisect_left(starts, r["start"]), min(len(ordered), bisect.bisect_left(starts, r["start"]) + 6)) if ordered[k].get("_edit_id") == r.get("edit_id")), None)
    f = e["results"][0]; i = ix(f) if f["kind"] == "d20" else None
    if i is None or f.get("speaker") in dm or f.get("unsaid"):
        return
    me, n = f.get("speaker"), f.get("total") if f.get("total") is not None else f.get("die")
    t0, t1, text = float(ordered[i]["start"]), float(ordered[i]["end"]), str(ordered[i].get("text") or "")
    made = False
    if e["check"][0] == "unknown" and e.get("unasked"):
        before = [y for y in ordered[max(0, i - 6):i] if t0 - float(y["end"]) <= 12]
        mine = [y for y in before if y.get("speaker_id") == me and t0 - float(y["end"]) <= KIND_WITHIN][-2:]
        if (_DAMAGE_DIE.search(text) or _TOLD_OTHER.search(text) or _said_as_damage(ordered, i, n) or any(_DAMAGE_DIE.search(str(y.get("text") or "")) for y in mine)
                or any(skill_named(str(y.get("text") or "")) or _CHECK_TALK.search(str(y.get("text") or "")) for y in before[-2:])):
            return
        after = [y for y in ordered[i + 1:i + 7] if float(y["start"]) - t1 <= KIND_WITHIN]
        if not (_HIT_TALK.search(text) or any(_HIT_TALK.search(str(y.get("text") or "")) or y.get("speaker_id") == me and _DAMAGE_DIE.search(str(y.get("text") or "")) for y in after)):
            return
        e["check"] = ("attack", None); e["by_hit"] = made = True
    hit_at = next((float(y["start"]) for y in ordered[i:i + 7] if float(y["start"]) - t1 <= KIND_WITHIN and _HIT_TALK.search(str(y.get("text") or "")) and not _NOT_HIT.search(str(y.get("text") or ""))), None)
    die = None
    for r in e["results"][1:]:
        if r["kind"] == "damage":
            die = r if r.get("dice") else die
            continue
        k = ix(r); total = r.get("total")
        if r["kind"] != "d20" or r.get("nat") or r.get("to_hit") or total is None or k is None:
            continue
        again = r.get("bonus") is not None and r.get("bonus") == f.get("bonus") and total != 0 and not _said_as_damage(ordered, k, total)   # "17 plus 5" ... "18 plus 5": the next attack
        x = r["die"] if r.get("die") is not None else total
        fits = die is not None and float(r["start"]) - float(die["end"]) <= DAMAGE_WITHIN and x <= sum(c * d for c, d in die["dice"]) + (0 if r.get("die") is not None else die.get("bonus") or 0)
        if r.get("speaker") == me or (r.get("speaker") in dm and fits):
            said = _said_as_damage(ordered, k, total) and (total != n or r.get("bonus") not in (None, f.get("bonus")))
            short = r.get("bonus") is None and len(re.findall(r"[a-z0-9]+", str(r.get("text") or "").lower())) <= 2
            if not again and (said or fits or (made and hit_at is not None and hit_at <= float(r["start"]) <= hit_at + 20 and short)):
                r.update(kind="damage", dice=[], bonus=None, die=None, was_d20=True)
                if r.get("speaker") != me:
                    r.update(said_by=r["speaker"], speaker=me)
            elif made and not again:
                r["own_check"] = ("unknown", None)   # not known to be this attack: as before
        elif made:
            r["own_check"] = ("unknown", None)   # another player's number: not this attack


# v2.83: spells that are made with an attack roll (said by name), and weapons said by name
_ATTACK_SPELL = re.compile(r"\b(?:fire\s*bolt|guiding\s*bolt|eldritch\s*blast|ray\s+of\s+(?:frost|sickness|enfeeblement)|chromatic\s*orb|scorching\s*ray|"
                           r"shocking\s*grasp|chill\s*touch|inflict\s*wounds|witch\s*bolt|produce\s*flame|spell\s+attack|acid\s*arrow|thorn\s*whip)\b", re.I)
_WEAPON_WORD = re.compile(r"\b(?:sword|dagger|bow|axe|mace|hammer|spear|staff|rapier|scimitar|club|crossbow|sling|javelin|whip|knife)\b", re.I)
_LEAD = re.compile(r"\b(?:attack|attacks|hit|hits|roll|rolls|rolling|damage|swing|shoot|stab|slash|cast|spell|smit\w*|sneak|d\d{1,2}|dice)\b", re.I)
# v2.46: a player saying what they attack ("I attack the wolf"): the number they say next is that attack
_DECLARE = re.compile(r"\b(?:take a swing|swing at|swings? at|attack(?:ing)?|go(?:ing)? for (?:the|him|her|it|them)|shoot(?:ing)?|"
                      r"stab(?:bing)?|slash(?:ing)?|hit (?:it|him|her|them|one|that \w+|this \w+|the \w+) with|smit(?:e|ing))\b", re.I)
# v2.79: combat action words: evidence that a fight is on and that a number after them is an attack
_COMBAT_WORDS = re.compile(r"\b(?:bonus action|action surge|(?:I'?ll |I )?dash(?:ing)?|disengag(?:e|ing)|"
                           r"opportunity attack|attack of opportunity|sneak attack|hunter'?s mark|divine smite|extra attack|"
                           r"(?:use|using) my (?:action|reaction)|end (?:of )?my turn|my movement)\b", re.I)
# v2.79: the DM handing the turn on, names not needed: "you're up", "your turn", "what do you do?"
_TURN_GIVEN = re.compile(r"\b(?:you'?re up|you are up|(?:it'?s )?your (?:turn|go)|what do you (?:want to )?do\b\??)", re.I)
_NPC_ROLL = re.compile(
    r"\b(?:the\s+(?P<c>(?!party\b|group\b|dc\b)[a-z]+(?:\s+(?!makes?\b|rolls?\b|gets?\b|got\b|has\b|needs\b|is\b|fails?\b|"
    r"succeeds?\b|passe[sd]\b)[a-z]+)?)|(?P<p>it|its|it'?s))\s+(?:makes?|rolls?|gets?|got|has to make|needs to make|"
    r"is going to make|is making|fails?|failed|succeeds?|succeeded|passe[sd]|'?s going to make)\b[^.?!]{0,40}?"
    r"\b(?:sav(?:e|ing)|check|throw|perception|stealth|athletics|acrobatics|insight|investigation)", re.I)


def npc_roller(text):
    """v2.79: the creature the DM rolls a save or check for ("The goblin makes a Dexterity save" -> 'goblin'; "It
    fails its Wisdom save" -> 'it'), or ''. Only 'the <creature>' and 'it': "he" / "she" may be a character."""
    m = _NPC_ROLL.search(str(text or ""))
    if not m:
        return ""
    return (m.group("c") or "it").strip().lower() if m.group("c") else "it"


def fight_starts(events, segments=(), gap=300.0):
    """v2.79: when fights start: each initiative asked, and also (fights that start without initiative) the first
    attack, DM attack or damage - or a combat action word ("bonus action", "dash") - after `gap` seconds without any.
    -> sorted list of times."""
    inits = {float(e["start"]) for e in events if (e.get("check") or [None])[0] == "initiative"}
    hits = sorted([float(e["start"]) for e in events if (e.get("check") or [None])[0] in ("attack", "spell_attack", "dm_attack", "damage")]
                  + [float(s["start"]) for s in segments or () if _COMBAT_WORDS.search(str(s.get("text") or ""))])
    out, last = set(inits), None
    for h in hits:
        if (last is None or h - last > gap) and not any(0 <= h - i <= gap for i in inits):
            out.add(h)
        last = h
    return sorted(out)


# v2.58: a player saying their own number hits or misses: "I don't think I hit, because that is a 16."
_SELF_HIT = re.compile(r"\bI (?:don'?t think I |think I |probably |might |might not |didn'?t |don'?t )?(?:hit|miss)\b", re.I)
# v2.58: a player answering the DM's bare number: "It hits." "That meets…" "Does that hit me?"
_HIT_REPLY = re.compile(r"\b(?:it|that) (?:hits|meets|beats|gets)\b|\bthat meets\b|\bdoes (?:it|that) hit\b|\bit hits\b"
                        r"|\b(?:that|it) (?:misses|doesn'?t hit)\b", re.I)
# v2.58: "Plus four." on its own: the bonus for the bare number the same person said a moment ago
_PLUS_ONLY = re.compile(rf"\W*(?:plus|\+)\s*(?P<n>{_NUM})\W*", re.I)
# v2.58: "Um, five plus..." after a hit: the damage die said, the bonus left unsaid (worked out from the sheet)
_WOULD_HAVE = re.compile(r"\b(?:would(?:'ve| have)|woulda|could(?:'ve| have)|coulda|if I had|if I'd)\b", re.I)
_HEAL_WORD = re.compile(r"\bheal(?:s|ed|ing|er)?\b|\bcure wounds\b|\bpotion\b|\bhit points? back\b|\bregain|\blay on hands\b"
                        r"|\bgoodberr|\bspare the dying\b", re.I)
_HEAL_SAID = re.compile(rf"\b(?:heal(?:s|ed)?(?:\s+(?:you|him|her|them|yourself|myself|it))?\s+(?:for\s+)?|regain(?:s|ed)?\s+"
                        rf"|you get\s+|get\s+back\s+)(?:a |an )?(?P<n>{_NUM})\b(?!\s*(?:feet|foot|ft|gold|gp|damage|to hit|"
                        rf"minutes?|hours?|turns?|rounds?|times|more|of them|people|days?)\b)", re.I)
_HEAL_POINTS = re.compile(rf"\b(?P<n>{_NUM})\s*(?:hit points?|hp)\s*(?:back|of healing)\b|\b(?P<m>{_NUM})\s*(?:points? of\s*)?healing\b", re.I)


# v2.69: "I'm going to give you ten points of HP." (Lay on Hands): give / restore … N (points of) HP / hit points / health
_HEAL_GIVE = re.compile(rf"\b(?:giv(?:e|es|ing)|gave|restor(?:e|es|ed|ing))\s+(?:(?:you|him|her|them|it|myself|yourself|[A-Z]\w+)\s+)?"
                        rf"(?:back\s+)?(?P<n>{_NUM})\s*(?:points? of\s*)?(?:hit points?|hp|health)\b(?!\s*(?:left|remaining|total|max))", re.I)


def healing_said(text, before=""):
    """v2.58: a healing amount said, or None: "I heal you for 7", "regain 5", "8 hit points back", and "You get seven."
    when healing was talked about in the lines before (before: the text of the last 40 s)."""
    text = text or ""
    if re.search(rf"\b{_NUM}\s*(?:points? of\s*)?temp(?:orary)?\b", text, re.I):
        return None   # v2.84: temporary hit points are a kind of their own, never healing
    m = _HEAL_POINTS.search(text)
    give = None if m else _HEAL_GIVE.search(text)
    if m:
        n = number(m.group("n") or m.group("m"))
    elif give and not re.search(r"\btemp(?:orary)?\b", text, re.I):
        n = number(give.group("n"))      # temporary hit points are not healing
    else:
        m = _HEAL_SAID.search(text)
        if not m:
            return None
        n = number(m.group("n"))
        if m.group(0).lower().startswith("you get") and not (_HEAL_WORD.search(text) or _HEAL_WORD.search(before or "")):
            return None
    return n if n is not None and 1 <= n <= 80 else None


# v2.72: who was healed
_HEAL_SELF = re.compile(r"\b(?:heal(?:s|ed|ing)?\s+(?:myself|me|himself|herself|themself|themselves)|on\s+(?:myself|me)|(?:my|him|her)self\b)", re.I)
_HEALED_ME = re.compile(r"\b(?:heal(?:s|ed)?\s+me|i'?m\s+(?:back|up|awake|alive|conscious)|back\s+to\s+full|thank(?:s| you)|i\s+(?:get|got)\s+(?:up|back up))\b", re.I)
_BACK = re.compile(r"\b(?:you'?re\s+back|(?:is|are|you'?re)\s+back\s+up|gets?\s+back\s+up|wakes?\s+up|(?:is|are|was|goes?|went|you'?re)\s+(?:down|unconscious|dying))\b", re.I)


def _person_in(text, people):
    """The character whose name (or player's name) is said in the text, or "". people: {name in lower case: character}."""
    low = str(text or "").lower()
    for alias in sorted(people, key=len, reverse=True):
        if len(alias) >= 2 and re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", low):
            return people[alias]
    return ""


def healing_target(segments, t, healer="", people=None, character_of=None, window=45.0):
    """v2.72: a guess at who was healed by the healing said at time t: (character, why) or ("", "").
    people: {a character's or player's name in lower case: the character}; character_of: speaker id -> character.
    In order: the healer says "myself" / "heal me"; a name said on the line; someone else saying "you heal me",
    "I'm back", "thanks" within 15 s; a name the healer said with a healing word in the 30 s before; a name said with "you're back" / "is down" in the lines around it.
    A suggestion only: nothing is counted until it is chosen."""
    people = people or {}
    character_of = character_of or (lambda sid: "")
    ordered = sorted(segments, key=lambda s: float(s.get("start") or 0))
    here = [s for s in ordered if abs(float(s.get("start") or 0) - t) < 0.6]
    line = here[0] if here else None
    text = str((line or {}).get("text") or "")
    if _HEAL_SELF.search(text):
        return (healer, "said of themself") if healer else ("", "")
    name = _person_in(text, people)
    if name and name != healer:
        return name, "named on the line"
    sid = (line or {}).get("speaker_id")
    for s in ordered:
        gap = float(s.get("start") or 0) - t
        if -15 <= gap <= 15 and gap != 0 and s.get("speaker_id") != sid and _HEALED_ME.search(str(s.get("text") or "")):
            who = character_of(s.get("speaker_id"))
            if who and who != healer:
                return who, "answered after it"
    for s in reversed(ordered):   # the healer naming who it is for, in their own lines just before ("Robin gets … for healing")
        gap = float(s.get("start") or 0) - t
        if -30 <= gap < 0 and s.get("speaker_id") == sid and _HEAL_WORD.search(str(s.get("text") or "")):
            who = _person_in(s.get("text"), people)
            if who and who != healer:
                return who, "named by the healer just before"
    best = None
    for s in ordered:
        gap = float(s.get("start") or 0) - t
        if -window <= gap <= 20 and _BACK.search(str(s.get("text") or "")):
            who = _person_in(s.get("text"), people)
            if who and who != healer and (best is None or abs(gap) < best[0]):
                best = (abs(gap), who)
    return (best[1], "named as down or back up nearby") if best else ("", "")


def _heal_line(ordered, i, t):
    """v2.58: healing_said for line i, with the 40 s before it as the talk it follows."""
    text = str(ordered[i].get("text") or "")
    if not (_HEAL_SAID.search(text) or _HEAL_POINTS.search(text) or _HEAL_GIVE.search(text)):
        return None
    before = " ".join(str(s.get("text") or "") for s in ordered[max(0, i - 25):i] if t - float(s["start"]) <= 40)
    return healing_said(text, before)


_NO_NUMBER_HIT = re.compile(r"\b(?:that|it) hits\b|\bthat'?s a hit\b|\byou hit (?:it|him|her|them)\b", re.I)


def _unsaid_hit(e, ordered, starts, dm, within=15.0):
    """v2.58: a player's damage dice with no attack number, then "That hits" in the next few seconds (often when any
    number would have killed it): a d20 result with no total ('unsaid'), credited to the player, or None."""
    import bisect
    if (e["check"][0] != "damage" or not e.get("unasked") or not dm or e["asked_by"] in dm
            or any(r["kind"] == "d20" for r in e["results"])
            or not any(r["kind"] == "damage" and r.get("dice") and r.get("speaker") == e["asked_by"] for r in e["results"])):
        return None   # only the player's own damage dice ("1d6 plus 4"), not a total said about damage taken
    for x in ordered[bisect.bisect_right(starts, e["start"]):]:
        t = float(x["start"])
        if t - e["start"] > within:
            break
        text = str(x.get("text") or "")
        if detect_check(text) or any(r["kind"] == "d20" for r in read_results(text)):
            return None
        m = _NO_NUMBER_HIT.search(text)
        if m and not text.strip().endswith("?"):
            return {"kind": "d20", "die": None, "bonus": None, "total": None, "nat": None, "said": m.group(0), "unsaid": True,
                    "speaker": e["asked_by"], "said_by": x.get("speaker_id", ""), "edit_id": x.get("_edit_id"), "start": t,
                    "end": float(x["end"]), "text": text.strip(), "named": "", "about_other": False}
    return None


_CONFIRM = re.compile(r"\b(?:still\s+hits?|hits?|misses|miss|missed)\b", re.I)
_CONFIRM_NO = re.compile(r"\b(?:does(?:n'?t| not)|did(?:n'?t| not)|if|would|will|might|can|could|unless|how|what|which)\b", re.I)


def _said_totals(text):
    """v2.83: the numbers a line says as a total: each number said, and "17+5" / "17 plus 5" added up."""
    out = set()
    for m in re.finditer(rf"(?<![\w.])(?P<a>{_NUM})(?:\s*(?:\+|plus)\s*(?P<b>{_NUM}))?\b", text, re.I):
        a = number(m.group("a"))
        if a is None:
            continue
        b = number(m.group("b")) if m.group("b") else None
        out.add(a + b if b is not None else a)
    return out


_ATTACK_OTHER = re.compile(r"\b(?:attack|attacks|swings? at|shoots?|stabs?|bites?|slash(?:es)?|strikes?)\s+(?!you\b|me\b|us\b)(?:the\s+)?\w+", re.I)


def _attack_on_other(ordered, i, t, dm, within=15.0):
    """v2.83: the DM said a moment ago that a creature attacks someone else ("... is going to try and attack Brom"),
    and now gives its number ("19 to hit"): a new attack of the DM's, not part of the one before. -> bool."""
    for s in ordered[max(0, i - 4):i]:
        if t - float(s["start"]) <= within and s.get("speaker_id", "") in dm and _ATTACK_OTHER.search(str(s.get("text") or "")):
            return True
    return False


def _dm_confirms(ordered, i, t, dm, total, within=6.0):
    """v2.83: the DM says this player's lone number back with hit / hits / still hits / misses in the next few seconds
    ("Ten." ... "Ten, still hit."): the number is the player's attack roll. -> bool."""
    for s in ordered[i + 1:i + 5]:
        if float(s["start"]) - t > within:
            break
        if s.get("speaker_id", "") not in dm:
            continue
        text = str(s.get("text") or "")
        if _CONFIRM.search(text) and not _CONFIRM_NO.search(text) and total in _said_totals(text):
            return True
    return False


def _hit_reply(ordered, i, t, dm, within=6.0):
    """v2.58: the speaker id of a player who answers the DM's number with "It hits" / "That meets…" in the next few
    seconds, or ''."""
    for s in ordered[i + 1:i + 6]:
        if float(s["start"]) - t > within:
            break
        sid = s.get("speaker_id", "")
        if sid and sid not in dm and (_HIT_REPLY.search(str(s.get("text") or "")) or _SHIELD.search(str(s.get("text") or ""))):
            return sid   # v2.61: "Nah, shield." answers the DM's number too
    return ""


def _taken_after(ordered, i, t, dm, within=25.0):
    """v2.61: the DM says someone took damage within `within` seconds after the DM's own number (with no new roll asked
    for in between): that number was an attack that hit. -> bool."""
    for s in ordered[i + 1:i + 15]:
        if float(s["start"]) - t > within:
            break
        text = str(s.get("text") or "")
        if s.get("speaker_id", "") in dm and _TAKEN.search(text):
            return True
        if detect_check(text):
            return False
    return False


# v2.155: "That one misses you.", "It won't hit him.": the DM's number just before it was an attack that missed
_MISSED_YOU = re.compile(r"\b(?:doesn'?t|does not|didn'?t|did not|won'?t|not going to|not gonna)\s+(?:quite |even )?hit (?:you|him|her)\b|\b(?:miss(?:es|ed)?|missing) (?:you|him|her)\b", re.I)


def _missed_after(ordered, i, t, dm, within=15.0):
    """v2.155: the DM says within `within` seconds after a number of the DM's own that it does not hit the one spoken to, with no other number of the
    DM's and no roll asked for in between. -> bool."""
    for s in ordered[i:i + 12]:
        if float(s["start"]) - t > within:
            break
        text = str(s.get("text") or "")
        if s is not ordered[i] and detect_check(text):
            return False
        if s.get("speaker_id", "") in dm:
            if _MISSED_YOU.search(text):
                return True
            if s is not ordered[i] and any(r["kind"] == "d20" and r.get("total") is not None for r in read_results(text)):
                return False
    return False


# v2.155: "I'm going for Mira", "they are all coming after Tov": who the DM's next number is against
_GOING_FOR = re.compile(r"\b(?:going|goes|go|gonna go|coming|comes|heading|turns?|turning|back) (?:for|after|at|on|to)\s+(?:the\s+)?(?P<name>[A-Z][\w']+(?:\s+[A-Z][\w']+)?)")


def _gone_for(ordered, i, t, dm, people, within=60.0):
    """v2.155: the character the DM last said a creature goes for, up to `within` seconds before the DM's number; '' when the DM gave another number
    in between (that attack was the one). -> canonical name or ''."""
    for s in reversed(ordered[max(0, i - 40):i + 1]):
        if t - float(s["start"]) > within:
            break
        if s.get("speaker_id", "") not in dm:
            continue
        text = str(s.get("text") or "")
        for m in _GOING_FOR.finditer(text):
            who = named(m.group("name"), people)
            if who:
                return who
        if s is not ordered[i] and any(r["kind"] == "d20" and r.get("total") is not None for r in read_results(text)):
            return ""
    return ""


def _dm_number_soon(ordered, i, t, dm, within=20.0):
    """v2.61: the DM says a d20-like number (5 to 40) on this line or in the next `within` seconds: a new attack is
    being rolled (narration of the last one, "the claw comes down to smash you", has none). -> bool."""
    for s in ordered[i:i + 12]:
        if float(s["start"]) - t > within:
            break
        if s.get("speaker_id", "") in dm and any(r["kind"] == "d20" and r.get("total") is not None and 5 <= r["total"] <= 40
                                                 for r in read_results(str(s.get("text") or ""))):
            return True
    return False


def _echo_of_taken(ordered, i, t, text, within=10.0):
    """v2.61: a player repeating the damage the DM just said someone took ("You deserve that two bludgeoning damage"
    after "You took two bludgeoning damage"): not a damage roll of their own. -> bool."""
    said = {r["total"] for r in read_damage(text) if r.get("total") is not None}
    if not said:
        return False
    for s in reversed(ordered[max(0, i - 8):i]):
        if t - float(s["start"]) > within:
            break
        m = _TAKEN.search(str(s.get("text") or ""))
        if m and number(m.group("n") or m.groupdict().get("m") or "") in said:
            return True
    return False


_HIT_SAID = re.compile(r"\b(?:will|'ll|that'?ll|it'?ll|that|it|does|definitely|yeah,? that)\s+hits?\b|\bthat'?s a hit\b|\bstill\s+hits?\b|^\W*(?:it\s+)?hits\W*$", re.I)   # v2.83: "still hit"
_NOT_HIT = re.compile(r"\b(?:miss(?:es|ed)?|won'?t|doesn'?t|does not|didn'?t|not)\b", re.I)
ATTACKISH = ("attack", "spell_attack", "unknown")


_DM_ANNOUNCE = re.compile(r"\b(?:that'?s|that is|you (?:did|do|deal|dealt)|so that'?s|total of|comes to|makes)\b", re.I)


def _damage_owner(event, total, text, t, dm, within=45.0):
    """v2.83: the DM announces a damage total ("That's 23 points of damage", "you did 23 damage"): whose is it? The
    player whose numbers said in the last 45 s add up to it ("Nine plus three" 12 and "Eight plus three" 11), or the
    player whose attack the DM just said hits. '' when neither (the DM's own damage stays the DM's)."""
    if _TAKEN.search(text) or not _DM_ANNOUNCE.search(text):
        return ""
    by = {}
    for x in event["results"]:
        if (x["kind"] == "d20" and x.get("total") is not None and x.get("speaker") and x["speaker"] not in dm
                and t - x["end"] <= within):
            by.setdefault(x["speaker"], set()).add(x["total"])
    import itertools
    for sp, vals in by.items():
        for n in (2, 3):
            if any(sum(c) == total for c in itertools.combinations(sorted(vals), n)):
                return sp
    hit = event.get("hit_said")
    if hit is not None and t - hit <= within and not any(x["kind"] == "damage" and x.get("total") is not None
                                                          and x.get("speaker") not in dm for x in event["results"]):
        return _roller(event)
    return ""


def _roller(event):
    """v2.61: whose attack this is: the speaker of its first d20 number, else whoever started it."""
    first = next((r for r in event["results"] if r["kind"] == "d20" and r.get("speaker")), None)
    return first["speaker"] if first else event["asked_by"]


_DIE_PLUS_OPEN = re.compile(rf"^\W*(?:uh|um|so|okay|ok)?\W*(?P<n>{_NUM})\s*(?:plus|\+)\s*(?:\.\.\.|…|my \w+|\W*$)", re.I)
_WHAT_ROLL = re.compile(r"\b(?:what|how much) (?:did|does|do) (?:it|he|she|they|that|you) (?:roll|get)\b", re.I)
_SHIELD = re.compile(r"^\W*(?:nah|no|nope|oh|ha|uh)?\W*shield\W*$|\b(?:cast(?:ing|s)?|use|using|I'?ll|I) (?:the )?shield\b|\bshield spell\b", re.I)
_AC_ASKED = re.compile(r"\b(?:AC|armou?r class)\b", re.I)
_AC_ASKED_ONLY = re.compile(r"^\W*(?:\w+\W+){0,3}(?:what(?:'?s| is) your (?:AC|armou?r class)|what AC|(?:get|gets|beat|beats|meet|meets|hit|hits) your (?:AC|armou?r class))\W*$", re.I)
_BARE_NUMBER = re.compile(rf"\W*(?:it'?s |my AC is |AC )?(?P<n>{_NUM})\W*", re.I)


def link_damage(rows, window=90.0):
    """v2.44: damage said as a roll of its own ("Ten points of damage") belongs to the attack the same
    character made just before it (within window seconds), so it can take that attack's spell and critical hit.
    rows: the roll finder's rows (type 'roll', kind, character / player, start, event).
    -> {damage event start: attack event}."""
    attacks = [x for x in rows if x.get("type") == "roll" and x.get("kind") == "roll"
               and x["event"]["check"][0] in ("attack", "spell_attack", "unknown")]
    out = {}
    for x in rows:
        if x.get("type") != "roll" or x.get("kind") != "damage" or x["event"]["check"][0] in ("attack", "spell_attack", "unknown", "dm_attack"):
            continue
        e = x["event"]
        if e["start"] in out:
            continue
        who = x.get("character") or x.get("player")
        if not who:
            continue
        before = [a for a in attacks if (a.get("character") or a.get("player")) == who and a["event"]["start"] < e["start"]
                  and e["start"] - a["event"]["start"] <= window]
        if before:
            out[e["start"]] = before[-1]["event"]
    return out


def repeat_flags(rows, window=120.0):
    """v2.44: a roll that says again a damage total already counted for the same character within window seconds
    ("Ten points of damage" ... then "You did 10 damage, didn't you?" in a roll of its own). Only the last
    total of each roll is counted, so the flag goes on that row (the one that would be added twice). Only flagged
    for you to check, never left out by itself. -> {row key: (earlier start, total)}."""
    groups = {}
    for x in sorted((x for x in rows if x.get("type") == "roll" and x.get("kind") == "damage"
                     and x.get("outcome") != "ignore"), key=lambda x: x["start"]):
        total = damage_total(x["result"]) if x.get("result") else None
        who = x.get("character") or x.get("player")
        if total is not None and who:
            groups.setdefault((x["event"]["start"], who), []).append((x, total))
    out, counted = {}, []   # counted: (start, who, total, event start) of each roll's last total
    for (ev, who), items in sorted(groups.items(), key=lambda kv: kv[1][0][0]["start"]):
        last, last_total = items[-1]
        said = {tot for _x, tot in items}
        hit = next((c for c in reversed(counted) if c[1] == who and c[3] != ev and c[2] in said
                    and items[0][0]["start"] - c[0] <= window), None)
        if hit:
            out[last["key"]] = (hit[0], hit[2])
        counted.append((last["start"], who, last_total, ev))
    return out


# v2.63: roll types you added yourself (Add roll window), set by the roll finder from the campaign's list
EXTRA_TYPES = []


# v2.44: what "Asked for" can be set to (label, check)
def check_choices():
    out = [("Attack roll", ("attack", None)), ("Spell attack", ("spell_attack", None)), ("Damage", ("damage", None)),
           ("Initiative", ("initiative", None)), ("Death save", ("death", None)), ("Saving throw", ("save", None))]
    for code in ("STR", "DEX", "CON", "INT", "WIS", "CHA"):
        out.append((f"{code} save", ("save", code)))
    for code in ("STR", "DEX", "CON", "INT", "WIS", "CHA"):
        out.append((f"{code} check", ("check", code)))
    for name in sorted(set(SKILLS.values())):
        out.append((f"{name} check", ("skill", name)))
    out += [("Save DC said", ("dc", None)), ("Roll (check not said)", ("unknown", None)), ("Loot", ("loot", None))]
    out += [(f"Passive {s}", ("passive", s)) for s in ("Perception", "Insight", "Investigation")]   # v2.63.1: a score, no die
    out += [(name, ("other", name)) for name in EXTRA_TYPES if name and name not in {l for l, _c in out}]   # v2.63: your own types
    return out


# v2.121: what makes a found row the DM's: its number is then the DM's attack on Who, or the damage Who takes
DM_CHOICES = [("DM attack", ("dm_attack", None)), ("Damage taken", ("dm_attack", "damage"))]


def check_from_label(label):
    return next((c for l, c in check_choices() + DM_CHOICES if l == label), None)


# ---------- what the sheet says ----------------------------------------------------------------

def _mentioned_weapons(summary, context):
    text = (context or "").casefold()
    text = text + " " + re.sub(r"\b(short|long|great|hand|light|heavy|war|cross)[\s-]+(sword|bow|axe|hammer|crossbow|club|pick)\b", r"\1\2", text)   # v2.61: "short sword"
    found = []
    for w in summary.get("weapons") or []:
        words = {w["type"].casefold()} | {p for p in re.findall(r"[a-z']{4,}", w["name"].casefold())}
        if any(re.search(rf"\b{re.escape(x)}s?\b", text) for x in words if x not in ("dagger,",)):
            found.append(w)
    return found


_WEAPON_CANTRIP = re.compile(r"\b(booming\s+blade|green[\s-]+flame\s+blade)\b", re.I)


def weapon_cantrip_in(text):
    """v2.65: the weapon cantrip named in text ('Booming Blade', 'Green-Flame Blade') or ''. These are attacks made
    with a melee weapon: the attack roll and the damage are the weapon's, the cantrip adds its own effect."""
    m = _WEAPON_CANTRIP.search(text or "")
    if not m:
        return ""
    return "Booming Blade" if m.group(1).lower().startswith("booming") else "Green-Flame Blade"


def _ranged(w):
    props = {str(p).casefold() for p in w.get("properties") or []}
    name = f"{w.get('type', '')} {w.get('name', '')}".casefold()
    return "ammunition" in props or bool(re.search(r"\b(?:\w*bow|sling|dart|blowgun)\b", name))


def _spell_named(summary, context):
    text = (context or "").casefold()
    return any(s.casefold() in text for s in summary.get("spells") or []) or bool(re.search(r"\bspell|cantrip|bolt|blast|ray\b", text))


_LEVEL = re.compile(r"\b(?:at\s+|a\s+)?(?:level|lvl)\s*(?P<n>[1-9]|one|two|three|four|five|six|seven|eight|nine)\b"
                    r"|\b(?P<m>[1-9])(?:st|nd|rd|th)[- ]level\b", re.I)
_CRIT = re.compile(r"\bcrit(?:s|ted|ical)?\b|\bnat(?:ural)?\s*(?:20|twenty)\b", re.I)
_CAST = re.compile(r"\bcast(?:s|ing)?\b|\bspell\b|\bcantrip\b|\bupcast\b", re.I)
_SPELL_STOP = {"protection", "spirit", "summon", "greater", "lesser", "conjure", "create", "detect", "dispel", "remove",
               "healing", "minor", "major", "mass", "wall", "guardian", "magic", "shield", "light", "word"}


# v2.50.3: Bladesong lasts a fight, however long the fight takes to play (it counted for 10 minutes of recording only)
_BLADESONG = re.compile(r"\bblade\W{0,3}(?:song|sing(?:ing|er)?)\b", re.I)
_BLADESONG_OVER = re.compile(
    r"\bblade\W{0,3}(?:song|singing)\W+(?:\w+\W+)?(?:ends?|ended|drops?|dropped|is over|wears? off|wore off|stops?|stopped|runs? out)\b"
    r"|\b(?:drop|end|stop)(?:s|ped|ping|ed|ing)?\b\W+(?:\w+\W+)?blade\W{0,3}(?:song|singing)\b"
    r"|\b(?:combat|fight|battle|encounter)(?:'s| is| has)? (?:now )?(?:over|ended|done|finished)\b|\bend of (?:the )?(?:combat|fight|battle)\b"
    r"|\bout of (?:combat|initiative)\b|\b(?:take|takes|taking|have|having) a (?:long|short) rest\b", re.I)


def bladesong_said(segments, fights, initiatives, attack_start, attack_end, quiet=900.0, new_fight=300.0):
    """When Bladesong was said, if it still applies to this attack, else None. It applies until the fight ends:
    somebody says it is over (or a rest, or Bladesong dropping), initiative is called again after a quiet stretch,
    or nothing about fighting happens for `quiet` seconds. fights / initiatives: start times of the fight rolls
    (attacks, damage, initiative) and of the initiative calls."""
    said, over = None, []
    for s in segments:
        t, text = float(s["start"]), str(s.get("text") or "")
        if t > attack_end + 5:
            continue
        if _BLADESONG_OVER.search(text):
            over.append(t)
        elif _BLADESONG.search(text):
            said = t if said is None else max(said, t)
    if said is None or any(said < t <= attack_start for t in over):
        return None
    last = said
    for t in sorted(x for x in fights if said < x <= attack_start):
        if t - last > quiet or (t - last > new_fight and t in initiatives):
            return None
        last = t
    return None if attack_start - last > quiet else said


_MAGE_ARMOR = re.compile(r"\bmage\W{0,3}armou?r\b", re.I)


def mage_armor(summary, segments, before):
    """v2.77: Mage Armor on an unarmoured character whose sheet has the spell. -> {"ac": 13 + DEX, "said": time or
    None} or None. It lasts 8 hours, so once said in the session (before this roll) it holds for the rest of it;
    "said" None means only that it could apply (the AC is shown as "13, or 16 with Mage Armor")."""
    s = summary or {}
    dex = (s.get("modifiers") or {}).get("DEX")
    if dex is None or not any("mage armor" == str(x).casefold() or "mage armour" == str(x).casefold() for x in s.get("spells") or []):
        return None
    if not any(str(step).startswith("no armour") for step in s.get("ac_steps") or []):
        return None   # wearing armour: Mage Armor does nothing
    said = [float(x["start"]) for x in segments if float(x.get("start", 0)) <= before and _MAGE_ARMOR.search(str(x.get("text") or ""))]
    ac = 13 + int(dex)
    if ac <= int(s.get("ac_estimate") or 0):
        return None   # the sheet already counts it
    return {"ac": ac, "said": max(said) if said else None}


def critical_said(text, result=None):
    """A critical hit said around the roll ("nat 20", "crit", "critical")."""
    return bool((result or {}).get("nat") == 20 or _CRIT.search(text or ""))


def spell_cast(summary, text, near=None):
    """{'names', 'level', 'label'} when a spell on the sheet is named in text (the full name, or a distinctive word of
    it such as "chromatic", which also catches "chromatic award"), or "cast" / "spell" is said in near (the roll's own
    lines; defaults to text); else None. level: "at level 2", "2nd-level"."""
    low = (text or "").casefold()
    names = []
    for sp in (summary or {}).get("spells") or []:
        name = sp.casefold()
        words = [w for w in re.findall(r"[a-z']+", name) if len(w) >= 6 and w not in _SPELL_STOP]
        if name in low or any(re.search(rf"\b{re.escape(w)}\b", low) for w in words):
            names.append(sp)
    whole = [n for n in names if n.casefold() in low]
    names = whole or names   # v2.50.3: a spell named in full beats others sharing one word of it
    if not names and not _CAST.search(text if near is None else near):
        return None
    m = _LEVEL.search(text or "")
    level = number(m.group("n") or m.group("m")) if m else None
    inside = " / ".join(names[:3]) + ("?" if names else "")
    if level:
        inside = (inside + " " if inside else "") + f"cast at level {level}"
    return {"names": names, "level": level, "label": "spell damage" + (f" ({inside})" if inside else "")}


def detect_advantage(event):
    """('adv' | 'dis' | 'both' | '', evidence) from what is said around a d20 roll: "with advantage", "I have
    disadvantage", "2d20 take the lower"… Both said (or "straight roll") -> 'both'. A negation ("no advantage",
    "don't have disadvantage") does not count."""
    if "adv_text" in event:
        text = event["adv_text"]
    else:
        text = " ".join([event.get("context") or ""] + [r.get("text") or "" for r in event.get("results") or []])
    found = {}
    for m in re.finditer(r"\b(dis)?advantage\b", text, re.I):
        before = text[max(0, m.start() - 22):m.start()].casefold()
        if re.search(r"\b(?:no|not|no longer have|don'?t have|doesn'?t have|don'?t get|without|lose|lost|cancels?|cancelled)\s+(?:any\s+|the\s+|your\s+)?$", before):
            continue
        if re.search(r"\b(?:not|isn'?t|it'?s not|wasn'?t)\s+(?:\w+\s+){0,2}with\s+$", before):
            continue   # v2.65: "It's not Dex with advantage": said not to have it
        if re.search(r"\b(?:give|gives|giving|gave)\s+(?:them|him|her|it|the\s+\w+)\s+$|\b(?:they|they've|they'll)\s+(?:have|has|get|got)\s+$", before):
            continue   # v2.59: advantage given to "them" / "the ogre": the other side's roll, not this one
        end = re.search(r"[.!?]", text[m.end():])
        if end and end.group(0) == "?":
            continue   # asked about ("any advantage to Thunderwave?"), not had
        found.setdefault("dis" if m.group(1) else "adv", text[max(0, m.start() - 40):m.end() + 20].strip())
    if re.search(r"\bstraight roll\b", text, re.I) or len(found) == 2:
        return "both", next(iter(found.values()), "straight roll")
    if found:
        k = next(iter(found)); return k, found[k]
    m = re.search(r"\b(?:take the|took the|the) (higher|lower|highest|lowest)\b", text, re.I)
    if m and re.search(r"\b(?:2|two)\s*d\s?20s?\b|\brolled (?:twice|two)\b", text, re.I):
        return ("adv" if m.group(1).lower().startswith("high") else "dis"), m.group(0)
    return "", ""


def sheet(summary, check, context="", result=None, wide="", spells=None, crit=None):
    """What the snapshot says for this roll: {'options': {bonus: label}, 'label': str, 'damage': [...]}.
    options is empty when the sheet has nothing to compare with. wide (v2.41): the lines from 30 s before, used to
    spot a spell cast ('spell') and a critical hit ('crit') for damage."""
    if crit is None:   # v2.44: crit can come from the attack this damage belongs to
        crit = critical_said(context, result)   # the roll's own lines: a "nat 20" 30 s earlier may be someone else's
    if not summary:
        return {"options": {}, "label": "", "damage": [], "crit": crit}
    kind, what = check
    opts = {}
    try:
        if kind == "skill":
            opts[summary["skills"][what]["bonus"]] = what
        elif kind == "save":
            opts[summary["saves"][what]["bonus"]] = f"{what} save"
        elif kind == "check":
            opts[summary["modifiers"][what]] = what
        elif kind == "initiative":
            opts[summary["initiative"]] = "initiative"
        elif kind == "death":
            opts[0] = "death save"
    except (KeyError, TypeError):
        pass
    mentioned = _mentioned_weapons(summary, context)
    # v2.65: Booming Blade / Green-Flame Blade are made with a melee weapon: compared with the melee weapons (the one
    # named, else every equipped one), never with the spell attack bonus
    cantrip = weapon_cantrip_in(context) if kind in ("attack", "spell_attack", "unknown", "damage") else ""
    if cantrip:
        mentioned = [w for w in (mentioned or [w for w in summary.get("weapons") or [] if w.get("equipped")]) if not _ranged(w)]
        if kind == "spell_attack":
            kind = "attack"
    # v2.50: a spell named (or chosen in Used) and no weapon: not the equipped weapons. A roll whose kind was not said
    # with Used = Chromatic Orb showed the Scimitar.
    spellish = not mentioned and not cantrip and _spell_named(summary, context)
    weapons = mentioned or ([] if spellish and kind in ("attack", "unknown") and not (result and result.get("kind") == "damage")
                            else [w for w in summary.get("weapons") or [] if w.get("equipped")])
    if kind in ("attack", "unknown", "damage") or (result and result.get("kind") == "damage"):
        for w in weapons:
            opts.setdefault(w["attack"], w["name"])
            if opts[w["attack"]] != w["name"] and w["name"] not in opts[w["attack"]]:
                opts[w["attack"]] += f" / {w['name']}"
    if kind in ("spell_attack",) or (kind in ("attack", "unknown") and spellish):
        for s in summary.get("spellcasting") or []:
            opts.setdefault(s["attack"], "spell attack")
    if kind == "dc" or (result and result.get("kind") == "dc"):
        opts = {s["dc"]: "spell save DC" for s in summary.get("spellcasting") or []}
    damage = [{"name": w["name"], "dice": w["dice"], "bonus": w["damage_bonus"]} for w in weapons]
    label = " · ".join(f"{v} {('+' if k >= 0 else '')}{k}" if kind in ("attack", "spell_attack", "unknown", "damage", "dc")
                       else f"{'+' if k >= 0 else ''}{k}" for k, v in sorted(opts.items(), key=lambda kv: -kv[0]))
    if kind == "dc" or (result and result.get("kind") == "dc"):
        label = " · ".join(f"DC {k}" for k in opts)
    spell = None
    if result and result.get("kind") == "damage":
        label = " · ".join(f"{d['name']} {d['dice']}{('+' if d['bonus'] >= 0 else '')}{d['bonus'] if d['bonus'] else ''}".rstrip("+")
                           for d in damage)
        label += "".join(f" · {x['name']} +{x['dice']}" for x in summary.get("extra_damage") or [])
        spell = None if cantrip else spell_cast(summary, wide or context, near=context)
        if cantrip:
            label += f" · {cantrip}: the weapon's damage" + (" + 1d8" if (summary.get("level") or 0) >= 5 else "")
        if spell:
            label = spell["label"]
            # v2.42: the spell's dice from an imported book, for this slot level (and doubled on a critical)
            from .spell_book import expected_dice, dice_text
            book = next(((spells or {}).get(n.casefold()) for n in spell["names"] if (spells or {}).get(n.casefold())), None)
            if book and book.get("dice"):
                exp = expected_dice(book, spell["level"], summary.get("level"), crit)
                plain = expected_dice(book, spell["level"], summary.get("level"), False)
                spell.update(book=book, expected=exp, plain=plain)
                at = f" at level {spell['level']}" if spell["level"] and spell["level"] > book["level"] else ""
                label = (f"spell damage ({book['name']}{at}: {dice_text(exp)}" + (f" {book['type']}" if book["type"] else "")
                         + (", critical" if crit else "") + ")")
                spell["label"] = label
    extra = list(summary.get("extra_damage") or [])
    if cantrip and (summary.get("level") or 0) >= 5:
        extra.append({"name": cantrip, "dice": "1d8"})   # the cantrip's own dice on a hit from level 5
    if cantrip and kind == "attack":
        label = " · ".join(f"{v} with {cantrip} {('+' if k >= 0 else '')}{k}" for k, v in sorted(opts.items(), key=lambda kv: -kv[0]))
    return {"options": opts, "label": label, "damage": damage, "extra": extra,
            "spell": spell, "crit": crit, "cantrip": cantrip}


def _dice_text(dice):
    return " + ".join(f"{c}d{s}" for c, s in dice)


def _parse_dice(s):
    m = re.fullmatch(r"(\d+)d(\d+)", str(s or "").strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def assess(result, info):
    """A short note on one said result: '' when it fits, otherwise what looks odd (or what it included).
    info: from sheet(); for backwards use an int is taken as the single expected bonus."""
    if isinstance(info, int) or info is None:
        info = {"options": {} if info is None else {info: ""}, "damage": [], "extra": []}
    opts = info.get("options") or {}
    kind = result.get("kind", "d20")
    if kind == "dc":
        if opts and result.get("total") not in opts:
            return f"said DC {result['total']}, sheet DC {' / '.join(map(str, opts))}"
        return ""
    if kind == "damage":
        return _assess_damage(result, info)
    if result.get("nat") == 20:
        return "Natural 20"
    if result.get("nat") == 1:
        return "Natural 1"
    die, bonus, total = result.get("die"), result.get("bonus"), result.get("total")
    notes = []
    if die is not None and not 1 <= die <= 20:
        notes.append(f"{die} is not a d20 number")
    if bonus is not None and opts and bonus not in opts:
        notes.append(f"said {bonus:+d}, sheet " + " / ".join(f"{k:+d}" for k in sorted(opts, reverse=True)))
    if die is None and total is not None and opts:
        if not any(1 <= total - b <= 20 for b in opts):
            b = sorted(opts, reverse=True)[0]
            notes.append(f"{total} does not fit d20 {b:+d} (would need a {total - b})")
    return "; ".join(notes)


def _assess_damage(result, info):
    weapons, extras = info.get("damage") or [], info.get("extra") or []
    dice, bonus, total = result.get("dice") or [], result.get("bonus"), result.get("total")
    notes = []
    crit = info.get("crit")
    if info.get("spell"):
        sp = info["spell"]
        exp = sp.get("expected")
        if not exp:   # no imported book has this spell's text: nothing to compare with
            return "; ".join([sp["label"] + ": not compared with weapons"] + (["critical hit: damage dice doubled"] if crit else []))
        from .spell_book import dice_text
        said = sorted(dice)
        if said:
            if said == sorted(exp):
                return sp["label"] + ": fits"
            doubled = sorted((2 * c, s_) for c, s_ in sp.get("plain") or [])
            if not crit and said == doubled:
                return f"spell damage: {dice_text(dice)} is {sp['book']['name']} doubled: a critical hit?"
            return f"said {dice_text(dice)}, {sp['label'][len('spell damage ('):-1]}"
        if total is not None:
            lo, hi = sum(c for c, _s in exp), sum(c * s_ for c, s_ in exp)
            if not lo <= total <= hi:
                return f"{total} is outside {dice_text(exp)} ({lo}–{hi}) for {sp['book']['name']}"
            return sp["label"] + ": fits"
        return sp["label"]
    if crit:
        notes.append("critical hit: damage dice doubled")
        weapons = weapons + [{**w, "dice": f"{2 * _parse_dice(w['dice'])[0]}d{_parse_dice(w['dice'])[1]}"}
                             for w in weapons if _parse_dice(w["dice"])]
        extras = extras + [{**x, "dice": f"{2 * _parse_dice(x['dice'])[0]}d{_parse_dice(x['dice'])[1]}"}
                           for x in extras if _parse_dice(x["dice"])]
    if dice:
        extra_names = []
        rest = list(dice)
        for x in extras:
            xd = _parse_dice(x["dice"])
            if xd and xd in rest:
                rest.remove(xd); extra_names.append(f"{x['name']} {x['dice']}")
            elif xd and any(d[1] == xd[1] and d[0] > xd[0] for d in rest) and xd[1] != 20:
                # v2.65: more of the feature's die than the sheet says (Sneak Attack 3d6, sheet 2d6): a level up since?
                d = next(d for d in rest if d[1] == xd[1] and d[0] > xd[0])
                rest.remove(d); extra_names.append(f"{x['name']}? {d[0]}d{d[1]} (sheet {x['dice']}: levelled up since?)")
        fits = [w for w in weapons if _parse_dice(w["dice"]) in rest]
        if weapons and rest:
            if not fits:
                notes.append(f"{_dice_text(rest)} is not a weapon die here (" + ", ".join(f"{w['name']} {w['dice']}" for w in weapons) + "): spell or other dice?")
            elif bonus is not None and all(w["bonus"] != bonus for w in fits):
                notes.append(f"said +{bonus}, sheet " + " / ".join(f"{w['name']} {w['dice']}{w['bonus']:+d}" for w in fits))
        if extra_names:
            notes.append("includes " + ", ".join(extra_names))
    elif total is not None and weapons:
        lo = min(_parse_dice(w["dice"])[0] + w["bonus"] for w in weapons if _parse_dice(w["dice"]))
        hi = 0
        for w in weapons:
            d = _parse_dice(w["dice"])
            if d:
                extra_max = sum(_parse_dice(x["dice"])[0] * _parse_dice(x["dice"])[1] for x in extras if _parse_dice(x["dice"]))
                hi = max(hi, 2 * (d[0] * d[1] + extra_max) + w["bonus"])   # a critical with every damage feature
        if total < max(1, lo) or total > hi:
            notes.append(f"{total} is outside what the weapons here can do ({max(1, lo)}–{hi}, counting a critical and "
                         + (", ".join(x["name"] for x in extras) or "no extra dice") + ")")
    return "; ".join(notes)


def check_label(check):
    kind, what = check
    return {"skill": f"{what} check", "check": f"{what} check", "save": f"{what} save", "initiative": "Initiative",
            "death": "Death save", "attack": "Attack roll", "spell_attack": "Spell attack", "damage": "Damage",
            "dc": "Save DC said", "unknown": "Roll (check not said)", "dm_attack": "DM attack",
            "healing": "Healing", "loot": "Loot", "passive": f"Passive {what}"}.get(kind, what if kind == "other" and what else kind) \
        if not (kind == "save" and not what) else "Saving throw"


LINK_WITHIN = 1200.0   # v2.76: a number said up to 20 minutes after an ask can be linked to it


def later_numbers(rows, ask, taken=(), within=LINK_WITHIN):
    """v2.76 (N34): the numbers said after an ask that nothing answered, for you to link one to it ("did you roll a 1?"
    answered minutes later). rows: the roll finder's rows; ask: the open ask's row; taken: keys already linked to
    another ask. Best first: the same check (or a number with no check said), the same character, then the soonest.
    -> [row]."""
    start = float(ask.get("start") or 0)
    kind = (ask.get("check") or ("",))[0]
    who = str(ask.get("character") or "").casefold()
    out = []
    for y in rows:
        if y is ask or y.get("type") != "roll" or not y.get("result") or y.get("key") in taken:
            continue
        if y.get("dm_attack") or y.get("repeat") or y.get("outcome") in ("ignore", "none"):
            continue
        gap = float(y.get("start") or 0) - start
        if not 0 < gap <= within:
            continue
        y_kind = (y.get("check") or ("",))[0]
        out.append((0 if y_kind in (kind, "unknown", "") else 1,
                    0 if who and str(y.get("character") or "").casefold() == who else 1, gap, y))
    out.sort(key=lambda t: t[:3])
    return [t[3] for t in out]


def snapshot_for(snapshots, when_iso):
    """The snapshot first seen on or before the session date, else the earliest one (with a note).
    snapshots: newest first, as Database.character_snapshots returns them. -> (snapshot or None, note)."""
    if not snapshots:
        return None, "no D&D Beyond snapshot"
    before = [s for s in snapshots if when_iso and s["fetched_at"][:10] <= when_iso[:10]]
    if before:
        return before[0], f"sheet as of {before[0]['fetched_at'][:10]}"
    first = snapshots[-1]
    # v2.76: no warning: the party levelled last at the start of session 6, and between levels a sheet barely changes
    return first, f"sheet from {first['fetched_at'][:10]} (saved after this session)"


# ---------- pass / fail and damage taken (v2.39) -------------------------------------------------
# What the table says after a roll. Failure words are checked first ("doesn't hit" contains "hit").
_FAIL = re.compile(r"\b(miss(?:es|ed)?|whiff(?:s|ed)?|bounces? off|bounced off|deflect(?:s|ed)?|glances? off|glanced off|"
                   r"doesn'?t (?:quite )?(?:hit|do enough|work|beat|make it|get the job done)|didn'?t (?:hit|work|make it|beat|get the job done)|"
                   r"(?:ain'?t|isn'?t|is not|not) (?:going to |gonna )?hit(?:ting)?|"
                   r"you don'?t (?:see|find|notice|hit|manage)|(?:doesn'?t|don'?t|does not|do not) believe (?:you|him|her|them)|sees? (?:right )?through|not enough|fail(?:s|ed)?|no luck|"
                   r"(?:it |he |she |they )?(?:blocks?|blocked|parr(?:y|ies|ied)|resist(?:s|ed)?)|too low|nothing happens|you see nothing)\b", re.I)
_PASS = re.compile(r"(\b(?:it|that|you|he|she) hits?\b(?! for)|\bwell hit\b|\bthat'?s a hit\b|\bconnects?\b|\bthat'?ll do\b|\bthat works\b|"
                   r"\byou(?:'re| are) in(?=[,.!]|\s*$)|\bsucceed(?:s|ed)?\b|\bsuccess\b|\bpass(?:es|ed)?\b|\bmade it\b|"
                   r"\byou (?:see|notice|spot|find|manage|recall|remember)\b|\b(?:we|i|they|he|she|everyone) (?:all )?believes? (?:you|him|her|them)\b|\bpretty good\b|"
                   r"\b(?:great|good|nice) roll\b|\bbeats? (?:it|that|his|her|the)\b|\broll (?:for |me )?(?:your )?damage\b|"
                   r"\bthat kills\b|\byou kill\b|\bit dies\b)", re.I)
_TAKEN = re.compile(rf"\b(?:take|takes|took|taking|suffer|suffers)\s+(?:a\s+)?(?P<n>{_NUM})\s*(?:points? of\s*)?(?:\w+\s)?damage\b"
                    rf"|\b(?P<m>{_NUM})\s*(?:points? of\s*)?(?:\w+\s)?damage\s+(?:to you|as you|on you|to him|to her)\b", re.I)
_NOT_TAKEN = re.compile(r"\b(?:would(?:'ve| have)?|could(?:'ve| have)?|might(?:'ve| have)?|should(?:'ve| have)?|if (?:you|he|she|they|it|i|we) "
                         r"(?:had|hadn'?t|did|didn'?t|were|weren'?t))\b[^.?!]{0,40}$", re.I)


def detect_outcome(event, segments, window=20.0):
    """('pass'|'fail', evidence text, edit_id) or (None, '', None) from what is said after the roll.
    A natural 20 / 1 decides it; damage said after an attack means it hit."""
    kind = event["check"][0]
    won, why = contest_outcome(event)   # v2.56: a contest is decided by the two rolls
    if won:
        return won, why, (event.get("opponent_roll") or {}).get("edit_id")
    for r in event["results"]:
        if r.get("nat") == 20:
            return "pass", r["text"], r.get("edit_id")
        if r.get("nat") == 1:
            return "fail", r["text"], r.get("edit_id")
    if kind in ("attack", "spell_attack", "unknown", "dm_attack"):
        for r in event["results"]:
            if r.get("kind") == "damage":
                return "pass", r["text"], r.get("edit_id")
    if kind in ("damage", "dc"):
        return None, "", None
    start = max([event["start"]] + [r["start"] for r in event["results"]])
    result_ids = {r.get("edit_id") for r in event["results"]}
    for seg in sorted(segments, key=lambda s: float(s["start"])):
        t = float(seg["start"])
        if t <= start or seg.get("_edit_id") in result_ids:
            continue
        if t > start + window:
            break
        text = str(seg.get("text") or "")
        if detect_check(text) and t > start + 2:
            break   # the next roll has started
        if text.strip().endswith("?"):
            continue   # a question ("Can you see…?") is not an answer
        if _FAIL.search(text):
            return "fail", text.strip(), seg.get("_edit_id")
        if kind == "dm_attack" and _TAKEN.search(text):
            return "pass", text.strip(), seg.get("_edit_id")   # "you take 6 damage": the DM's attack hit
        if _PASS.search(text):
            return "pass", text.strip(), seg.get("_edit_id")
    return None, "", None


def worked_out_damage(result, info):
    """v2.58: "Um, five plus..." (the damage die said, the bonus not): the total from the sheet's damage bonus when every
    weapon in play has the same one. -> the result with 'total' and 'worked_out' ("5 + 2 Spear"), or unchanged."""
    weapons = (info or {}).get("damage") or []
    bonuses = {w.get("bonus") for w in weapons}
    if not result.get("faces") or len(bonuses) != 1 or None in bonuses:
        return result
    b = bonuses.pop()
    names = " / ".join(dict.fromkeys(w["name"] for w in weapons))
    faces = " + ".join(str(f) for f in result["faces"])
    return dict(result, total=sum(result["faces"]) + b, worked_out=f"{faces} {'+' if b >= 0 else '-'} {abs(b)} {names}")


# v2.58: a death save rolled behind the screen (number not said): what is said later decides it
_DEATH_PASS_LATER = re.compile(r"\bnat(?:ural)?\s*(?:20|twenty)\b|\b(?:I'?m|you'?re|he'?s|she'?s|they'?re) (?:back )?up\b"
                               r"|\b(?:get|gets|got|getting|come|comes|came|coming) (?:back )?up\b|\bstabili[sz](?:e|ed|es)\b"
                               r"|\b(?:you'?re|he'?s|she'?s|I'?m|they'?re) stable\b|\bthree (?:successes|passes)\b", re.I)
_UP_ONLY = re.compile(r"\b(?:I'?m|you'?re|he'?s|she'?s|they'?re) (?:back )?up\b|\b(?:get|gets|got|getting|come|comes|came|coming) (?:back )?up\b", re.I)


def death_save_later(event, segments, window=600.0):
    """('pass'|'fail', text, time) from talk up to `window` seconds after a death save whose number was not said, or
    None. A natural 20 / getting up / stable is a pass, dying is a fail. Getting up after healing says nothing about
    the save, so after healing only a natural 20 or "stable" counts; the next death save stops the search."""
    start = max([event["start"]] + [r["start"] for r in event.get("results") or []])
    healed = False
    ordered = sorted(segments, key=lambda s: float(s["start"]))
    for i, seg in enumerate(ordered):
        t = float(seg["start"])
        if t <= start + 1:
            continue
        if t > start + window:
            break
        text = str(seg.get("text") or "")
        if detect_check(text) == ("death", None):
            break
        if _HEAL_WORD.search(text) or _heal_line(ordered, i, t) is not None:
            healed = True
        if _DIED.search(text):
            return "fail", text.strip(), t
        m = _DEATH_PASS_LATER.search(text)
        if m and not (healed and _UP_ONLY.fullmatch(m.group(0))) and not text.strip().endswith("?"):
            return "pass", text.strip(), t
    return None


def find_damage_taken(segments, names=()):
    """Lines that say someone takes damage: [{'start','end','edit_id','speaker','amount','target','text'}].
    target is a name mentioned in the line (characters / players given in names), else '' (said as "you")."""
    out = []
    lowered = [(n, n.casefold()) for n in names if n]
    for seg in sorted(segments, key=lambda s: float(s["start"])):
        text = str(seg.get("text") or "")
        m = _TAKEN.search(text)
        if not m:
            continue
        n = number(m.group("n") or m.group("m"))
        if n is None or not 1 <= n <= 150:
            continue
        if _NOT_TAKEN.search(text[:m.start() + 6]):
            continue   # v2.74: "he would have taken 20 damage inside it": it did not happen
        low = text.casefold()
        target = next((n_ for n_, l in lowered if re.search(rf"\b{re.escape(l)}\b", low)), "")
        out.append({"start": float(seg["start"]), "end": float(seg["end"]), "edit_id": seg.get("_edit_id"),
                    "speaker": seg.get("speaker_id", ""), "amount": n, "target": target, "text": text.strip()})
    return out


# "you take", "I took", "you're taking", "take 4 damage": the person spoken to or speaking is hit; "it takes", "the one that fails taking" is somebody else
_TAKES_IT = re.compile(r"\b(?:you|i)(?:'?re|'?ve|'?ll|'?m| are| am| have| will)?(?: both| all| only| just| immediately| going to| gonna)*\s+(?:take|took|taken|taking)\b|(?:^|[.,!?]\s*)(?:(?:so|and|okay|ok|now|then|yeah|right|well|alright|sorry|no)[,.]?\s+)*take\b", re.I)
_ONE_MORE = re.compile(r"\b(?:another|second|other|also|too|as well|each|more)\b", re.I)
SAID_AGAIN = 30.0   # seconds


# v2.155: a number taken back in the next line ("Two damage." ... "No wait, that's wrong. It was four."): the last one is meant
_TAKE_BACK = re.compile(r"\b(?:that(?:'?s| is| was) (?:a lie|wrong|not right|not true)|i lied|i'?m lying|scratch that|scrap that|my (?:bad|mistake)|i mean|i meant|correction"
                        r"|no,? sorry|sorry,? no|no,? wait|wait,? no|sorry,? (?:it'?s|that'?s|you|he|she|they))\b", re.I)
TAKE_BACK_WITHIN = 12.0   # seconds
_ONE_MORE_HIT = re.compile(r"\b(?:as well|also|another|more)\b|\btoo\b(?=\W*$)", re.I)   # "I mean, he takes four as well": one more, not another number


def taken_back(rows):
    """v2.155: damage of the DM's that the same person took back within TAKE_BACK_WITHIN seconds with another number. rows: the roll finder's rows (rolls
    of kind damage, and damage taken). -> {key of the wrong one: key of the one that counts}. v2.159: only the newest number before it is taken back, and never
    that of somebody else: when the later line says who it is about, it is the newest of that one. Rows whose Who you set are left alone by the caller; a tick
    changes nothing here (a tick must never change a figure)."""
    about = lambda x: str(x.get("character") or "").casefold()
    def seen(x):
        r = x.get("taken") if x.get("type") == "taken" else x.get("result") if x.get("type") == "roll" and x.get("kind") == "damage" and x.get("dm_attack") else None
        if not r:
            return None
        n = r.get("amount") if x["type"] == "taken" else damage_total(r)
        return None if n is None else (x["type"], float(x["start"]), str(r.get("speaker") or ""), n, str(r.get("text") or ""))
    out, had = {}, []
    for x in sorted(rows, key=lambda x: float(x["start"])):
        now = seen(x)
        if now is None:
            continue
        kind, t, who, n, text = now
        if _TAKE_BACK.search(text) and not _ONE_MORE_HIT.search(text):
            sure = kind == "roll" or x.get("manual") or (x.get("taken") or {}).get("target")   # who "you" is, is only a guess
            for y, was in reversed(had):
                if t - was[1] > TAKE_BACK_WITHIN:
                    break
                if was[0] != kind or was[2] != who or t <= was[1] or y.get("outcome") in ("ignore", "none") or sure and about(x) and about(y) and about(x) != about(y):
                    continue
                if was[3] != n and y["key"] not in out:
                    out[y["key"]] = x["key"]
                break
        had.append((x, now))
    return out


def settle_damage(rows, dm_names=(), chosen=()):
    """v2.112: each hit once and on one side, in the rows of a roll log (changed in place). A row gets "twice" when the same person took the same
    amount up to SAID_AGAIN seconds before ("Nine damage." ... "Yeah, nine damage."), unless the words say it is one more; "no_one" when the damage
    of the DM's attack stands under the DM. A line read both as damage dealt and as damage taken is only taken when it says so to the one hit, and
    only dealt when a player says it of somebody else. chosen: keys of the rows whose Who you set, which stay as they are."""
    low = {str(n).casefold() for n in dm_names if n}
    for t in [r for r in rows if r["kind"] == "taken"]:
        text = str(t.get("text") or "")
        named = bool(t.get("target")) and str(t["target"]).split()[0].casefold() in text.casefold()
        to_them = bool(_TAKES_IT.search(text)) or named
        for r in rows:
            if r["kind"] != "damage" or r.get("damage") != t.get("amount") or abs(float(r["start"]) - float(t["start"])) >= 0.6:
                continue
            if to_them and r["key"] not in chosen:
                r["kind"], r["reason"] = "damage_repeat", "damage taken, not dealt"
        if not to_them and not t.get("by_dm") and t["key"] not in chosen:
            t["target"] = ""   # "it takes two damage", said by a player: what they hit takes it
    last = {}
    for r in sorted((r for r in rows if r["kind"] in ("taken", "dm_damage")), key=lambda r: (float(r["start"]), r["kind"] == "dm_damage")):
        name, n = whose(r), r.get("amount") if r["kind"] == "taken" else r.get("damage")
        if r["kind"] == "dm_damage" and name.casefold() in low:
            r["no_one"] = True
        if not name or n is None or r.get("no_one"):
            continue
        k = (name.casefold(), n)
        if k in last and float(r["start"]) - last[k] <= SAID_AGAIN and (float(r["start"]) - last[k] < 0.6 or not _ONE_MORE.search(str(r.get("text") or ""))):
            r["twice"] = True
        last[k] = float(r["start"])
    return rows


def damage_total(result):
    """A damage number that can be added up: a said total, or None (dice without a total)."""
    if result.get("kind") != "damage":
        return None
    return result.get("total")


def roll_key(event, result_index):
    """A stable-enough key for one row (to keep a pass/fail the user set). v2.110: an attack only known by the hit said after it keeps the key it
    had while its kind was not known, so choices saved before v2.109 still find their row."""
    kind, detail = ("unknown", "") if event.get("by_hit") else event["check"]
    return f"{event['start']:.1f}|{kind}|{detail or ''}|{result_index}"


def ac_outcome(total, ac):
    """The DM's attack total against a character's AC: 'pass' (it hits) / 'fail' (it misses) / None."""
    if total is None or ac is None:
        return None
    return "pass" if total >= ac else "fail"


def _roll_heard(r):
    """v2.115: a roll that happened as far as anybody can tell: a number was heard, you set its Pass / fail (or ticked a guessed one), or an attack whose
    hit or miss was said. The rest is somebody asking for a roll, or talking about one; a tick alone makes it no roll (v2.121)."""
    return (r.get("total") is not None or bool(r.get("nat")) or r.get("die") is not None
            or bool(r.get("outcome")) and (r.get("outcome_source") == "you" or bool(r.get("checked")) or r.get("check_kind") in ("attack", "spell_attack")))


def _rolled(who, r):
    """One roll made: what it came to, and whether it was with advantage or disadvantage."""
    out = [(who, "rolls", 1), (who, {"pass": "pass", "fail": "fail"}.get(r.get("outcome"), "unknown"), 1)]
    return out + [(who, k, 1) for a, k in (("adv", "advantage"), ("dis", "disadvantage")) if r.get("adv") == a]


def contributions(r):
    """v2.44: what one roll-log row adds to the summary: [(who, column, amount)]. session_stats adds these up;
    stat_rows lists the rows behind one number (double-click in the summary)."""
    if r.get("contest"):   # v2.84: a contest or game you marked: its rolls count, its attacks, damage, kills and falls do not
        return [c for c in contributions(dict(r, contest=False)) if c[1] not in COMBAT_KEYS]
    who = r.get("character") or r.get("player")
    kind = r.get("kind")
    effect = combat_contributions(r)
    if effect is not None:
        return effect + contributions(dict(r, effect=""))
    if kind == "dm_damage":   # v2.112: a hit of the DM is damage taken here too (it was only counted under Combat)
        return [(who, "damage_taken", int(r["damage"]))] if who and r.get("damage") is not None and not r.get("twice") and not r.get("no_one") else []
    if kind in ("ignored", "damage_repeat", "dm_attack_repeat"):
        return []
    if kind == "reroll":   # v2.56: dice re-rolled (Lucky, Halfling luck): not a roll of its own, but the natural 20 / 1 happened
        n = r.get("nat")
        who = DM_ROW if r.get("role") == "DM" else who
        return [(who or "(not set)", "nat20" if n == 20 else "nat1", int(r.get("nat_dice") or 1))] if n in (20, 1) else []
    if kind == "dm_attack":
        # v2.46: the DM's own row: attacks, hits, misses and natural 20s / 1s
        out = [(DM_ROW, "attacks", 1)]
        if _roll_heard(r):   # v2.161: the DM's attacks are rolls, as a player's are
            out += _rolled(DM_ROW, r)
        if r.get("outcome") == "pass":
            out.append((DM_ROW, "hits", 1))
        elif r.get("outcome") == "fail":
            out.append((DM_ROW, "misses", 1))
        if r.get("nat") in (20, 1):
            out.append((DM_ROW, "nat20" if r["nat"] == 20 else "nat1", int(r.get("nat_dice") or 1)))
        if not who:
            return out
        out.append((who, "attacked", 1))
        if r.get("outcome") == "pass":
            out.append((who, "hit_by_dm", 1))
        elif r.get("outcome") == "fail":
            out.append((who, "missed_by_dm", 1))
        return out
    if kind == "roll" and not _roll_heard(r):   # v2.115: "Do I need to do a wisdom save?" was a roll of whoever said it
        name = DM_ROW if r.get("role") == "DM" else who or "(not set)"
        return [(name, "no_number", 1)] if r.get("check_kind") != "damage" else []
    if r.get("role") == "DM":
        if kind != "roll":
            return []
        out = _rolled(DM_ROW, r)
        if r.get("nat") in (20, 1):
            out.append((DM_ROW, "nat20" if r["nat"] == 20 else "nat1", int(r.get("nat_dice") or 1)))
        return out
    if kind == "cancelled":
        return [(who, "no_roll", 1)] if who and r.get("check_kind") != "damage" else []
    if kind == "taken":
        return [(r["target"], "damage_taken", int(r.get("amount") or 0))] if r.get("target") and not r.get("twice") else []
    who = who or "(not set)"
    if kind == "healing":   # v2.58; v2.72: and who received it (Target / by on the healing row)
        if r.get("total") is None:
            return []
        if r.get("estimated"):   # v2.73: not said aloud: its own columns, so the said totals stay clean
            return [(who, "healing_est", int(r["total"]))] + ([(r["vs"], "healing_est_received", int(r["total"]))] if r.get("vs") else [])
        return [(who, "healing_done", int(r["total"]))] + ([(r["vs"], "healing_received", int(r["total"]))] if r.get("vs") else [])
    if kind == "damage":
        if r.get("damage") is not None:
            return [(who, "damage_dealt", int(r["damage"]))]
        return [(who, "damage_rolls_no_total", 1)]
    if kind != "roll":
        return []
    out = _rolled(who, r)
    if r.get("nat") == 20:
        out.append((who, "nat20", int(r.get("nat_dice") or 1)))   # v2.43: "double nat 20" counts both dice
    if r.get("nat") == 1:
        out.append((who, "nat1", int(r.get("nat_dice") or 1)))
    if r.get("check_kind") in ("attack", "spell_attack"):
        out.append((who, "attacks", 1))
        if r.get("outcome") == "pass":
            out.append((who, "hits", 1))
        elif r.get("outcome") == "fail":
            out.append((who, "misses", 1))
    return out


DM_ROW = "DM"   # v2.46
EFFECTS = ("killed", "down", "died", "hurt")   # what came of a roll; v2.155: hurt = damaged, still standing
COMBAT_KEYS = {"attacks", "hits", "misses", "damage_dealt", "damage_rolls_no_total", "damage_taken", "attacked", "hit_by_dm",
               "missed_by_dm", "kills", "downs", "deaths"}

STAT_KEYS = ("rolls", "pass", "fail", "unknown", "nat20", "nat1", "attacks", "hits", "misses", "damage_dealt",
             "damage_rolls_no_total", "damage_taken", "attacked", "hit_by_dm", "missed_by_dm", "no_roll", "no_number", "advantage", "disadvantage",
             "kills", "downs", "deaths", "healing_done", "healing_received", "healing_est", "healing_est_received")


# ---------- v2.53: combat: targets, kills, going down, dying -------------------------------------
_KILLED = re.compile(r"\b(?:that|this|it|which) (?:kills|killed)\b|\bkills? (?:it|him|her|them|the \w+)\b|\byou kill(?:ed)?\b"
                     r"|\b(?:it|he|she|they) dies\b|\b(?:it|he|she|they)(?:'s| is| are|'re) dead\b|\bdead on the floor\b"
                     r"|\bdrops? (?:dead|to the (?:ground|floor))\b|\bfalls? (?:dead|down dead)\b|\bhis head off\b"
                     r"|\b(?:describe|tell me) how you (?:kill|decapitate|finish|end|slay|behead|dispatch|take (?:it|him|her|them|this one|that one) (?:out|down))\b|\bhow do(?:es)? (?:you|\w+) want to do this\b", re.I)   # v2.126
_DOWN = re.compile(r"\byou(?:'re| are)? (?:go(?:ing)? )?down\b|\bunconscious\b|\b(?:zero|0) (?:hit points|hp)\b|\bdeath sav"
                   r"|\bknocked out\b|\bdropped to (?:zero|0)\b", re.I)
_DIED = re.compile(r"\byou die\b|\byou(?:'re| are) dead\b|\bthird (?:failed )?death save\b"
                   r"|\bfail(?:ed)? (?:three|3|your third) death saves?\b|\b(?:is|he's|she's) dead dead\b", re.I)


def combat_effect(text, side):
    """v2.53: what the words after a row suggest happened to its target. side 'player' (a player's attack or damage):
    'killed' or None; side 'dm' (a DM attack, its damage, or damage taken): 'died', 'down' or None. A suggestion
    only: nothing is counted until it is chosen."""
    text = text or ""
    if side == "player":
        return "killed" if _KILLED.search(text) else None
    if _DIED.search(text):
        return "died"
    return "down" if _DOWN.search(text) else None


def fight_span(events, t, quiet=900.0):
    """v2.53: (start, end) of the fight a row at time t is in: from the last initiative asked at or before t (else the
    first roll after a quiet stretch of `quiet` seconds) to the next initiative or the next quiet stretch.
    v2.79: a fight that started without initiative (first attack after 5 minutes without one) starts there too."""
    starts = sorted(float(e["start"]) for e in events)
    inits = fight_starts(events)
    before = [s for s in starts if s <= t]
    lo = max([s for s in inits if s <= t] or [before[0] if before else t])
    for a, b in zip(before, before[1:]):
        if b - a > quiet and b <= t:
            lo = max(lo, b)
    hi = t
    for s in starts:
        if s <= t:
            continue
        if s in inits and s > t or s - hi > quiet:
            break
        hi = s
    return lo, hi


def combat_contributions(r):
    """v2.53: the kills / downs / deaths a roll-log row adds, or None when it adds none. A kill goes to the player
    whose row it is (the killing blow); going down and dying go to the character the row is about."""
    effect = r.get("effect")
    if not effect or r.get("kind") in ("ignored", "cancelled"):
        return None
    who = whose(r)
    if not who:
        return None
    key = {"killed": "kills", "down": "downs", "died": "deaths"}.get(effect)   # "hurt" (Damaged): the damage itself is counted, nothing more
    return [(who, key, 1)] if key else None


def combat_log(rows):
    """v2.53: from the roll log rows: {'kills': [{start, session, killer, target}], 'falls': [{start, session, who,
    what ('down' / 'died'), cause}], 'damage_by_target': {(player, target): total}, 'damage_from': {(who, source): total}}.
    Damage is counted as in the stats (repeats and ignored numbers left out)."""
    out = {"kills": [], "falls": [], "damage_by_target": {}, "damage_from": {}, "keys": {}}   # keys: v2.60, the rows behind each
    for r in sorted(rows, key=lambda r: (str(r.get("session") or ""), float(r.get("start") or 0))):
        kind = r.get("kind")
        if kind in ("ignored", "cancelled") or r.get("contest"):
            continue
        base = {"start": float(r.get("start") or 0), "session": r.get("session", "")}
        who = whose(r)
        vs = r.get("vs") or ""
        if r.get("effect") == "killed":
            out["kills"].append(dict(base, killer=who or "(not set)", target=vs or "(target not set)"))
        elif r.get("effect") in ("down", "died"):
            out["falls"].append(dict(base, who=who or "(not set)", what=r["effect"], cause=vs or "(not set)"))
        if kind == "damage" and r.get("damage") is not None and r.get("role") != "DM":   # v2.117: as in Stats: not the DM's, and with nobody set too
            k = (who or "(not set)", vs or "(target not set)")
            out["damage_by_target"][k] = out["damage_by_target"].get(k, 0) + int(r["damage"])
            out["keys"].setdefault(("dealt",) + k, []).append(r.get("key"))
        if kind == "taken" and who and not r.get("twice"):
            k = (who, vs or "(not set)")
            out["damage_from"][k] = out["damage_from"].get(k, 0) + int(r.get("amount") or 0)
            out["keys"].setdefault(("taken",) + k, []).append(r.get("key"))
        if kind == "dm_damage" and who and r.get("damage") is not None and not r.get("twice") and not r.get("no_one"):
            k = (who, vs or "(not set)")
            out["damage_from"][k] = out["damage_from"].get(k, 0) + int(r["damage"])
            out["keys"].setdefault(("taken",) + k, []).append(r.get("key"))
    return out


def ticked_of(rows):
    """v2.97: {who: (rolls you ticked, all rolls)} behind each person's numbers, and None: the same for the whole table."""
    out, every = {}, [0, 0]
    for r in rows:
        who = {w for w, _key, _amount in contributions(r)}
        if not who:
            continue
        tick = 1 if r.get("checked") else 0
        every[0] += tick; every[1] += 1
        for w in who:
            a, b = out.get(w, (0, 0)); out[w] = (a + tick, b + 1)
    out[None] = tuple(every)
    return out


def session_stats(rows):
    """Per character (or player when no character is set) from the roll log rows:
    {who: {'rolls','pass','fail','unknown','nat20','nat1','attacks','hits','misses','damage_dealt','damage_rolls_no_total',
           'damage_taken','attacked','hit_by_dm','missed_by_dm','no_roll','advantage','disadvantage'}}.
    Rows are what the roll finder saves: kind 'roll' | 'damage' | 'damage_repeat' | 'taken' | 'dm_attack' | 'cancelled'
    | 'ignored' (v2.44). A cancelled roll ("No roll") is only counted under no_roll, one without a number
    (_roll_heard) only under no_number; the DM attacking a character counts
    under that character; an ignored number is not counted."""
    stats = {}
    for r in rows:
        for who, key, amount in contributions(r):
            stats.setdefault(who, {k: 0 for k in STAT_KEYS})[key] += amount
    return stats


_BOUNCE = re.compile(r"\b(?:leaps?|leapt|jumps?|bounces?|bounced|ricochets?|arcs?) (?:to|onto|over|off|at)\b", re.I)


def notable_moments(rows):
    """v2.46: the rare things in a session (or campaign) worth remembering, from the roll log:
    [{'start', 'who', 'what', 'session'}] in time order. Two natural 20s (or 1s) on one roll, natural 20s or 1s twice
    in a row for one character, a Shield that made the DM miss, a big hit (30+ damage said), a spell that leaped to
    another target (Chromatic Orb)."""
    out = []
    last_nat = {}
    for r in sorted(rows, key=lambda r: (str(r.get("session") or ""), float(r.get("start") or 0))):
        if r.get("kind") in ("ignored", "cancelled", "damage_repeat", "dm_attack_repeat"):
            continue
        who = "DM" if r.get("role") == "DM" else (r.get("character") or r.get("player") or ("DM" if r.get("kind") == "dm_attack" else ""))
        base = {"start": float(r.get("start") or 0), "session": r.get("session", ""), "who": who or "(not set)"}
        nat, dice = r.get("nat"), int(r.get("nat_dice") or 1)
        if nat in (20, 1) and dice >= 2:
            out.append(dict(base, what=f"two natural {nat}s on one roll ({r.get('check') or 'roll'})"))
        elif nat in (20, 1) and who:
            key = (r.get("session", ""), who)
            prev = last_nat.get(key)
            if prev and prev[0] == nat:
                out.append(dict(base, what=f"natural {nat} again (the last one was at {int(prev[1]) // 3600}:"
                                           f"{int(prev[1]) % 3600 // 60:02d}:{int(prev[1]) % 60:02d})"))
            last_nat[key] = (nat, base["start"])
        if r.get("kind") == "dm_attack" and r.get("shield") and r.get("outcome") == "fail":
            out.append(dict(base, who=r.get("character") or r.get("player") or "(not set)", what="Shield turned the DM's hit into a miss"))
        if r.get("kind") == "damage" and (r.get("damage") or 0) >= 30 and not r.get("contest"):
            out.append(dict(base, what=f"{r['damage']} damage in one go"))
        if _BOUNCE.search(" ".join(str(r.get(k) or "") for k in ("text", "note", "context"))) and re.search(
                r"chromatic orb|chain lightning|ricochet|bounce", " ".join(str(r.get(k) or "") for k in ("text", "note", "context")), re.I):
            out.append(dict(base, what="the spell leaped to another target"))
    seen, unique = set(), []
    for m in out:
        k = (m["session"], round(m["start"]), m["what"])
        if k not in seen:
            seen.add(k); unique.append(m)
    return unique


def stat_rows(rows, who, key):
    """v2.44: the roll-log rows behind one summary number."""
    return [r for r in rows if any(w == who and k == key for w, k, _a in contributions(r))]


def context_lines(segments, roll_start, before, end, cap=1000):
    """v2.50.5: the lines shown around a roll, from `before` seconds ahead of it to `end`. Over `cap` lines, the ones
    nearest the roll are kept (it kept the earliest, so going far back dropped the roll itself). Returns
    (lines, cut): cut is True when lines were left out."""
    inside = [s for s in segments if roll_start - before <= float(s["start"]) <= end]
    if len(inside) <= cap:
        return inside, False
    pre = [s for s in inside if float(s["start"]) < roll_start]
    post = [s for s in inside if float(s["start"]) >= roll_start]
    n_pre = min(len(pre), max(cap // 2, cap - len(post)))
    return pre[len(pre) - n_pre:] + post[:cap - n_pre], True



def line_key(event, results, i):
    """v2.52: a key for one row that stays with the transcript line the number was said on: "line:<edit_id>|<n>"
    (n: which number of this roll in that line), "line:<edit_id>|ask" for the row of a roll with no number said.
    A line keeps its id when its words, times or speaker are edited and when it is split (the first part), so a choice
    saved under this key survives the roll being found at a slightly different time or as another kind. None when
    the line has no id (the caller then keeps roll_key)."""
    r = results[i]
    if r is None:
        eid = event.get("edit_id")
        return f"line:{eid}|ask" if eid else None
    eid = r.get("edit_id") or event.get("edit_id")
    if not eid:
        return None
    n = sum(1 for x in results[:i] if x is not None and (x.get("edit_id") or event.get("edit_id")) == eid)
    return f"line:{eid}|{n}"


# ---------- v2.55: one roll = one row ---------------------------------------------------------------
REPEAT_SAME_TOTAL = 60.0   # the same total said again within this many seconds (as roll_eval.SAME_TOTAL)
REPEAT_DICE_BEFORE = 45.0  # dice named without a total, then the total, within this many (roll_eval.DICE_BEFORE)
REPEAT_OTHER_WHO = 20.0    # someone else saying the same total, or the same dice, within this many (roll_eval.DUPLICATE)
ASK_WINDOW = 60.0          # an ask with no number heard, then the number, within this many
ASK_WINDOW_INITIATIVE = 90.0


def _row_who(x):
    return str(by(x)).casefold()


def _row_total(x):
    r = x.get("result") or {}
    return r.get("total") if isinstance(r, dict) else None


def _number_of(x):
    """What a row says: its total, or 20 / 1 for a natural one without a total."""
    return _row_total(x) if _row_total(x) is not None else (x.get("result") or {}).get("nat")


def _row_family(x):
    return {"damage": "damage", "roll": "d20"}.get(x.get("kind"))


def _kinds_fit(a, b):
    ka, kb = (a.get("check") or (None,))[0], (b.get("check") or (None,))[0]
    if _row_family(a) == "damage" or _row_family(b) == "damage":
        return _row_family(a) == _row_family(b) or "damage" in (ka, kb)
    if ka == kb and ka in ("skill", "check", "save"):   # v2.57: a Perception ask is not answered by a Deception number
        ca, cb = (a.get("check") or (None, None))[1], (b.get("check") or (None, None))[1]
        return not (ca and cb and ca != cb)
    return ka == kb or "unknown" in (ka, kb)


# v2.113: "I got a 10", "mine was 12": the speaker's own roll, whoever said the same number before; "she rolled a 20", "you got a 15?" is a retelling
_MY_OWN = re.compile(r"\bI(?:'ve| have)?(?: just| only| also)? (?:got|get|rolled|roll)\b(?! to\b)|\bmine(?:'s| is| was)\b", re.I)
_OF_ANOTHER = re.compile(r"\b(?:he|she|they|you|it)(?:'ve|'s|'re| have| has| actually| just| only)* (?:got|gets?|rolled|rolls?|did|said)\b|\b(?:it|that)(?:'s| is| was)\b|\?", re.I)
_NO_NAME = re.compile(r"speaker[ _]\d+(?: \(.*\))?", re.I)
_EACH_THEIR_OWN = ("initiative", "save", "skill", "check")   # asked of several people at once


def own_number(r):
    """v2.116: the speaker says this number of themselves: "I got five", "Chris rolled an 11 and I rolled a 10" (the 10)."""
    text, said = str(r.get("text") or ""), str(r.get("said") or "").strip()
    if not said:
        return False
    verb = "" if re.match(r"(?:got|get|rolled|roll)\b", said, re.I) else r" (?:got|get|rolled|roll)(?: an?| the| about| like)?"   # "said" can have the verb in it
    m = re.search(rf"\bI(?:'ve| have)?(?: just| only| also)?{verb} {re.escape(said)}(?!\w)", text, re.I)
    return bool(m) and not text[m.end():].lstrip().startswith("?") and not re.search(r"\b(?:if|when|unless|did|didn'?t|should|could|would)\s+$", text[:m.start()], re.I)


_FOR_SOMEBODY = re.compile(r"\b(?:he|she|they|you)(?:'ve|'s|'re| have| has| actually| just| only)* (?:got|gets?|rolled|rolls?|said)\b|\b(?:his|her|their|your)\b", re.I)


def read_out(r, asker, segments, within=20.0):
    """v2.116: a player reads out the number of the one who made the check: the words say so ("she got 15"), or that one says the same number within
    20 seconds. Without a sign of it the number is the speaker's own; it was given to the asker before, wrongly in 4 of 7 cases."""
    n, t = r.get("total") if r.get("total") is not None else r.get("die"), float(r.get("start") or 0)
    if _FOR_SOMEBODY.search(str(r.get("text") or "")):
        return True
    said = lambda s: n in {number(w) for w in re.findall(r"[a-z0-9]+(?:-[a-z]+)?", str(s.get("text") or "").lower())}
    return n is not None and any(abs(float(s["start"]) - t) <= within and s.get("speaker_id") == asker and said(s) for s in segments)


_ME = re.compile(r"\b(?:I|I'?ll|I'?m|my|me|we)\b", re.I)


def _two_rolls(x, y, dm):
    """v2.113: the same d20 total said by two people is two rolls: when the later one says it of themselves, and when two players (not the DM) answer an
    ask that goes to everybody."""
    text = str((x.get("result") or {}).get("text") or "")
    if _MY_OWN.search(text):
        return True
    named = lambda r: _row_who(r) and not _NO_NAME.fullmatch(_row_who(r))
    return bool(named(x) and named(y) and not dm(x) and not dm(y) and all((r.get("check") or ("",))[0] in _EACH_THEIR_OWN for r in (x, y)) and not _OF_ANOTHER.search(text))


def repeat_rows(rows, dm=lambda row: False):
    """v2.55: one roll = one row. rows: the roll finder's rows (type, key, start, kind, check, result, character,
    player, dm_attack, manual, outcome). -> (fold, uncounted):
      fold      {row key: key of the earlier (or, for an ask, later) row of the same roll}: shown folded under it;
      uncounted {row keys} that the session stats leave out, as the same roll is counted on another row.
    Same person (or no one set on one of them), same family of roll:
      * the same total said again within 60 s ("23 damage" … "you did 23?", "17 plus 3" … "got 20" … "20?"): the later
        row folds and is not counted; for a d20 roll only when the later row is a bare total (no die and bonus said) or
        said by someone else, so two attacks that both came to 15 stay two rows. Credited to someone else, only a bare
        total within 20 s (the DM's "Nine damage." … a player's "Yeah, nine damage.");
      * the same dice named again with no total within 20 s ("2D4" … "2D4? Okay, 2D4"): the later folds, not counted;
      * damage dice with no total, then a damage total within 45 s: the total folds under the dice (where the attack
        is), and the dice row is not counted (the total is);
      * an ask with no number heard, then a number for the same kind of roll within 60 s (initiative 90 s): the ask
        folds under that row and is not counted. An ask you set Pass / fail or No roll on stays as it is.
    The DM's attacks are left out (their rows already fold by roll).
    dm(row): the row stands under the DM, and not because you set it so (v2.113). Of the DM and a player saying one number, the player's row is the
    one that counts: "That's 10 damage please." (the DM) ... "That's 10 damage." (the player)."""
    rolls = sorted((x for x in rows if x.get("type") == "roll" and not x.get("dm_attack")), key=lambda x: float(x["start"]))
    fold, uncounted, dice_used = {}, set(), set()
    for i, x in enumerate(rolls):
        r = x.get("result")
        if not r:
            continue
        t, tx, fam = float(x["start"]), _row_total(x), _row_family(x)
        if fam is None or tx is None:
            continue
        for y in reversed(rolls[:i]):
            dt = t - float(y["start"])
            if dt > REPEAT_SAME_TOTAL:
                break
            if not y.get("result") or _row_family(y) != fam or not _kinds_fit(x, y):
                continue
            ty = _row_total(y)
            bare = r.get("die") is None and r.get("bonus") is None and not r.get("nat") and not r.get("dice")
            if _row_who(x) and _row_who(y) and _row_who(x) != _row_who(y):
                # someone else saying the same total straight after ("Six. Nine damage." … "Yeah, nine damage.")
                if not (ty is not None and ty == tx and bare and dt <= REPEAT_OTHER_WHO) or fam == "d20" and _two_rolls(x, y, dm):
                    continue
            if ty is not None and ty == tx:
                other = (r.get("said_by") or r.get("speaker")) != ((y.get("result") or {}).get("said_by") or y["result"].get("speaker"))
                if fam == "damage" or bare or other:
                    fold[x["key"]] = y["key"]; uncounted.add(x["key"])
                    break
            elif (fam == "damage" and ty is None and (y.get("result") or {}).get("dice") and dt <= REPEAT_DICE_BEFORE
                  and y["key"] not in dice_used):
                fold[x["key"]] = y["key"]; uncounted.add(y["key"]); dice_used.add(y["key"])
                break
    for i, x in enumerate(rolls):   # v2.114: a natural 20 or 1 said again ("Nat twenty." … "Nat twenty? You pass."): one roll, one natural 20
        r = x.get("result") or {}
        if _row_family(x) != "d20" or not r.get("nat") or _row_total(x) is not None or x["key"] in fold or _ONE_MORE.search(str(r.get("text") or "")):
            continue
        for y in reversed(rolls[:i]):
            if float(x["start"]) - float(y["start"]) > REPEAT_OTHER_WHO:
                break
            ry = y.get("result") or {}
            if (not ry or y["key"] in fold or _row_family(y) != "d20" or not _kinds_fit(x, y) or (r.get("nat_dice") or 1) != (ry.get("nat_dice") or 1)
                    or not (ry.get("nat") == r["nat"] or not ry.get("nat") and ry.get("bonus") is None and _row_total(y) == r["nat"])):
                continue
            if _row_who(x) and _row_who(y) and _row_who(x) != _row_who(y) and _two_rolls(x, y, dm):
                continue
            a, b = (x, y) if ry.get("nat") else (y, x)   # "20." … "nat 20": the row that says natural is the one kept
            fold[a["key"]] = b["key"]; uncounted.add(a["key"])
            break
    for i, x in enumerate(rolls):   # v2.57: "19." … "19 plus 2": the bare number was the die of the same roll
        r = x.get("result") or {}
        if _row_family(x) != "d20" or r.get("die") is None or r.get("bonus") is None or x["key"] in fold:
            continue
        for y in reversed(rolls[:i]):
            if float(x["start"]) - float(y["start"]) > REPEAT_OTHER_WHO:
                break
            ry = y.get("result") or {}
            if (y["key"] not in fold and _row_family(y) == "d20" and ry.get("die") is None and ry.get("bonus") is None
                    and not ry.get("nat") and ry.get("total") == r["die"] and _kinds_fit(x, y)
                    and not (_row_who(x) and _row_who(y) and _row_who(x) != _row_who(y))):
                fold[y["key"]] = x["key"]; uncounted.add(y["key"])
                break
    for i, x in enumerate(rolls):   # the same dice named again with no total ("2D4" … "2D4? Okay, 2D4")
        dice = sorted((x.get("result") or {}).get("dice") or [])
        if not dice or _row_family(x) != "damage" or _row_total(x) is not None or x["key"] in fold:
            continue
        for y in reversed(rolls[:i]):
            if float(x["start"]) - float(y["start"]) > REPEAT_OTHER_WHO:
                break
            if (_row_family(y) == "damage" and _row_total(y) is None
                    and sorted((y.get("result") or {}).get("dice") or []) == dice):
                fold[x["key"]] = y["key"]; uncounted.add(x["key"])
                break
    for i, x in enumerate(rolls):
        if x.get("result") or x.get("manual") or x.get("outcome") in ("none", "ignore"):
            continue
        window = ASK_WINDOW_INITIATIVE if (x.get("check") or (None,))[0] == "initiative" else ASK_WINDOW
        for z in rolls[i + 1:]:
            if float(z["start"]) - float(x["start"]) > window:
                break
            if not z.get("result") or _row_total(z) is None and not (z.get("result") or {}).get("dice"):
                continue
            if not _kinds_fit(x, z) or (_row_who(x) and _row_who(z) and _row_who(x) != _row_who(z)):
                continue
            fold[x["key"]] = z["key"]; uncounted.add(x["key"])
            break
    by_key = {x["key"]: x for x in rolls}
    for k, under in list(fold.items()):   # v2.113: the player's own number counts, not the DM's echo of it or announcement before it
        x, y = by_key[k], by_key[under]
        if (k in uncounted and under not in uncounted and under not in fold and dm(y) and not dm(x) and not own_number(y["result"]) and _number_of(x) is not None and _number_of(x) == _number_of(y)
                and x.get("outcome") not in ("ignore", "none") and _row_who(x) and not _NO_NAME.fullmatch(_row_who(x))):
            del fold[k]; uncounted.discard(k)
            fold[under] = k; uncounted.add(under)
    return fold, uncounted


# v2.56: a roll made again: Lucky, Halfling luck ("he gets to re-roll"), "roll another one", "roll it again"
# ("roll again for the second attack" is a new roll, and "you got lucky" is not a re-roll)
_REROLL = re.compile(r"\bre-?\s?roll(?:s|ed|ing)?\b|\broll(?:s|ing)?\s+(?:it\s+|that\s+)?again\b(?!\s+for\s+(?:your|the|his|her)?\s*"
                     r"(?:second|other|next|third))|\broll another (?:one|d20)\b|\bhalfling luck\b|\b(?:use|using|used|my|his|her) lucky\b|"
                     r"\blucky (?:feat|points?)\b", re.I)
REROLL_WINDOW = 90.0


_NEXT_HIT = re.compile(r"\boff[\s-]?hand\b|\banother\b|\b(?:second|next|other|third) (?:attack|hit|dagger|shot|strike|arrow|swing|target|one)\b|\bbonus(?: action)? attack\b"
                       r"|\bthe (?:second|third|last|other) (?:one|two)\b|\bthe one (?:that|who)\b", re.I)


def damage_counted(rows, segments):
    """v2.119: which damage rows of one roll and one person count -> {keys}. rows: in time order, repeats left out. It was only the last: right when a
    number is corrected or added up ("14. 21." "24 ... 21 damage"), wrong when a second hit was announced in between ("off-hand dagger", "another 19",
    "the one that fails")."""
    keep = rows[:1]
    for x in rows[1:]:
        a, b = float(keep[-1]["start"]), float(x["start"])
        said = " ".join(str(s.get("text") or "") for s in segments if a < float(s["start"]) <= b) if b > a else ""
        keep = [*keep, x] if _NEXT_HIT.search(said) else [*keep[:-1], x]
    return {x["key"] for x in keep}


_ATTACK_SAID = re.compile(r"\bto hit\b|\bswing(?:s|ing)?\b|\battack(?:s|ing)?\b|\bhits? you\b|\bshot\b", re.I)


def dm_attacks_counted(rows, damages=(), mine=()):
    """v2.118: which rows of one DM attack count as attacks -> {keys}. rows: its number rows in time order; damages: [(start, total)] of the damage the
    DM said for it; mine: the times of DM attacks you added by hand. It was always one, the last number said.
    A row on the line of an attack you added is that attack. Rows whose Hit / Miss you set count; without those: every different number that is clearly
    an attack (a natural 20 / 1, die and bonus, or "to hit", "swings" on the line), and one said after damage ("a 23 ... 7 damage ... 21"). Of plain
    numbers in a row ("14? 15.") the last counts, and a number that is the damage said again ("Four damage." "Four.") does not."""
    rows = [x for x in rows if (x.get("event") or {}).get("added_key") or not any(abs(float(x["start"]) - t) <= 1.5 for t in mine)]
    set_by_you = [x for x in rows if x.get("manual")]
    if set_by_you:
        return {x["key"] for x in set_by_you}
    said = [x for x in rows if x.get("result") and _number_of(x) is not None]
    keep = []   # [(row, clear)]
    for x in said:
        r, n, t = x["result"], _number_of(x), float(x["start"])
        if not r.get("nat") and any(n == d and abs(a - t) <= 3 for a, d in damages):
            continue
        clear = bool(r.get("nat") or r.get("die") is not None and r.get("bonus") is not None or r.get("to_hit") or _ATTACK_SAID.search(str(r.get("said") or "")) or
                     r.get("bonus") is None and r.get("die") is None and len(said) > 1 and re.search(rf"\b{n}\s+to hit\b|\bwith an? {n}\b", str(r.get("text") or ""), re.I))
        if any(_number_of(y) == n for y, _c in keep):
            continue
        new = not keep or clear and keep[-1][1] or n >= 5 and any(float(keep[-1][0]["start"]) < a < t for a, _d in damages)
        if new:
            keep.append((x, clear))
        elif not keep[-1][1]:
            keep[-1] = (x, clear)
    return {x["key"] for x, _c in keep} or {x["key"] for x in rows[-1:]}


def reroll_rows(rows, segments):
    """v2.56: rolls made again. -> {row key: key of the roll that was kept (the last one)}.
    A d20 row is re-rolled when the same person's next roll of the same kind comes within 90 s and a re-roll is
    talked about from the first roll (3 s before it) up to the next one (or written in the note of a roll you added).
    Three natural 1s re-rolled with Halfling luck, then 18 plus 7: the three fold under the 18 plus 7."""
    import bisect
    texts = sorted((float(s["start"]), str(s.get("text") or "")) for s in segments)
    starts = [a for a, _t in texts]
    rolls = sorted((x for x in rows if x.get("type") == "roll" and not x.get("dm_attack") and x.get("kind") == "roll"
                    and (x.get("result") or {}).get("kind") == "d20"), key=lambda x: float(x["start"]))
    nxt = {}
    for i, x in enumerate(rolls):
        t = float(x["start"])
        for y in rolls[i + 1:]:
            if float(y["start"]) - t > REROLL_WINDOW:
                break
            if not _kinds_fit(x, y) or (_row_who(x) and _row_who(y) and _row_who(x) != _row_who(y)):
                continue
            cx, cy = tuple(x.get("check") or ()), tuple(y.get("check") or ())
            if cx != cy and "unknown" not in (cx[:1] + cy[:1]):
                continue   # Sleight of Hand, then Deception: two rolls
            others = {_row_who(z) for z in rolls[i + 1:] if float(z["start"]) < float(y["start"]) and _row_who(z)} - {_row_who(x), _row_who(y)}
            if len(others) >= 2:
                break   # v2.118: everybody rolled in between ("We're rolling again?"): a new round, not this roll made again
            lo, hi = bisect.bisect_left(starts, t - 3), bisect.bisect_right(starts, float(y["start"]))
            note = str((x.get("event") or {}).get("added_note") or "")
            if any(_REROLL.search(s) for _a, s in texts[lo:hi]) or _REROLL.search(note):
                nxt[x["key"]] = y["key"]
            break   # only their next roll of that kind
    fold = {}
    for k in nxt:
        top, seen = k, set()
        while top in nxt and top not in seen:
            seen.add(top)
            top = nxt[top]
        fold[k] = top
    return fold


# ---------- v2.55: the DM counting down initiative ------------------------------------------------------------
_CD_NUM = r"(?:\d{1,2}|twenty|thirty|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|one|two|three|four|five|six|seven|eight|nine|zero)"
_COUNTDOWN = re.compile(rf"\b(?P<lo>{_CD_NUM})(?:s|ies)?\s*(?:to|-|through|and)\s*(?P<hi>{_CD_NUM})(?:s|ies|'s)?\b"
                        rf"|\b(?:anyone|anybody|any|who'?s|who has|who got)\b[^.?!]{{0,20}}?\b(?:above|over|higher than|more than|beat|beats)\s+(?:a\s+)?(?P<above>{_CD_NUM})\b", re.I)
_INITIATIVE_WORD = re.compile(r"\binitiatives?\b", re.I)
_CD_ANSWER_WORDS = {"me", "on", "my", "it", "its", "s", "is", "i", "got", "rolled", "a", "an", "and", "um", "uh", "so", "the",
                    "that", "thats", "yeah", "oh", "okay", "ok", "for", "mine", "just", "did", "roll", "raven", "familiar",
                    "bat", "cat", "owl", "hawk", "dog", "pet", "too", "same", "here"}


def _cd_number(word):
    w = str(word).lower()
    n = number(w)
    if n is None and w.endswith("ies"):
        n = number(w[:-3] + "y")
    if n is None and w.endswith("s"):
        n = number(w[:-1])
    return n


def countdown_range(text):
    """(low, high) when the DM counts down initiative ("20 to 25", "15 to 20s", "ten to fifteens?", "anyone above
    15?"), else None."""
    m = _COUNTDOWN.search(text or "")
    if not m or _MEASURE.search(text or ""):
        return None
    if m.group("above"):
        n = _cd_number(m.group("above"))
        return (n + 1, 40) if n is not None and 1 <= n <= 30 else None
    lo, hi = _cd_number(m.group("lo")), _cd_number(m.group("hi"))
    if lo is None or hi is None or not (0 <= lo < hi <= 35) or hi - lo > 10:
        return None
    return lo, hi


def countdown_answer(text):
    """The numbers in a short answer to a count-down ("21.", "Me fifteen.", "Eight on me, and seven on my..."): one or two
    numbers from 1 to 35 and nothing but a few small words. [] otherwise."""
    words = re.findall(r"[a-z]+|\d+", (text or "").lower().replace("twenty-", "twenty "))
    if not words or len(words) > 10 or _DICE.search(text or "") or _MEASURE.search(text or ""):
        return []
    nums, i = [], 0
    while i < len(words):
        w = words[i]
        if w == "twenty" and i + 1 < len(words) and words[i + 1] in _WORDS and _WORDS[words[i + 1]] < 10:
            nums.append(20 + _WORDS[words[i + 1]]); i += 2; continue
        n = number(w)
        if n is not None and w not in ("a", "an"):
            nums.append(n)
        elif w not in _CD_ANSWER_WORDS:
            return []
        i += 1
    return nums if 1 <= len(nums) <= 2 and all(1 <= n <= 35 for n in nums) else []


def initiative_countdown(ordered, dm, people=None, events=(), lead=180.0, after=30.0, link=60.0):
    """v2.55: the DM counting down initiative and the players answering with a bare number. A count-down line is said
    by the DM within 180 s after "initiative" was said, or is a band of 5 ("20 to 25", "10 to 15s"; with no DM set in
    the transcript, a band said by anyone, whose own numbers are then not taken as answers); count-down lines less than 60 s apart are one count-down, which
    takes the players' answers until 30 s after its last line. Each answer is an initiative result for whoever said it
    (two numbers in one line, as "Eight on me, and seven on my bat", are two). A line already used by a roll found
    otherwise is left to it, and a number outside every range counted so far (with 1 to spare) is not an answer.
    A roll of unknown kind that nobody asked for, found during a count-down, is changed to initiative (in place).
    -> new events (one per count-down)."""
    dm = set(dm or ())
    used = {r.get("edit_id") for e in events for r in e.get("results") or [] if r.get("edit_id") is not None}
    said_initiative = [float(x["start"]) for x in ordered if _INITIATIVE_WORD.search(str(x.get("text") or ""))]
    out, cur = [], None
    for x in ordered:
        t, sid, text = float(x["start"]), x.get("speaker_id", ""), str(x.get("text") or "").strip()
        rng = countdown_range(text)
        band = rng is not None and rng[1] - rng[0] == 5 and rng[0] % 5 == 0   # "20 to 25", "10 to 15s": initiative bands
        # no DM set in this transcript: a band said by anyone counts, and its speaker is taken as the one counting
        counter = sid in dm or (not dm and band and (cur is None or sid == cur["asked_by"]))
        if cur is not None and t - cur["_last"] > after and not (counter and rng):
            cur = None
        if counter or (not dm and cur is not None and sid == cur["asked_by"]):
            if rng and (band or any(0 <= t - s <= lead for s in said_initiative)):
                if cur is not None and t - cur["_last"] <= link:
                    cur["_last"] = t; cur["ask_text"] += " … " + text; cur["context"] += " " + text
                    cur["_lo"], cur["_hi"] = min(cur["_lo"], rng[0]), max(cur["_hi"], rng[1])
                else:
                    cur = {"start": t, "end": float(x["end"]), "edit_id": x.get("_edit_id"), "asked_by": sid,
                           "check": ("initiative", None), "ask_text": text, "context": text, "results": [],
                           "target": "", "target_sid": "", "ac_said": None, "unasked": False, "wide_context": text,
                           "adv_text": "", "countdown": True, "_last": t, "_lo": rng[0], "_hi": rng[1]}
                    out.append(cur)
            continue
        if cur is None or not sid or x.get("_edit_id") in used:
            continue
        for n in countdown_answer(text):
            if not cur["_lo"] - 1 <= n <= cur["_hi"] + 1:
                continue   # outside every range counted so far: not an answer to it
            cur["results"].append({"kind": "d20", "die": None, "bonus": None, "total": n, "nat": None, "said": text,
                                   "speaker": sid, "edit_id": x.get("_edit_id"), "start": t, "end": float(x["end"]),
                                   "text": text, "named": named(text, people), "about_other": False, "countdown": True})
            cur["end"] = max(cur["end"], float(x["end"]))
        if cur["results"]:
            cur["context"] += " " + text
    spans = [(e["start"], e["_last"] + after) for e in out]
    for e in events:   # a roll of unknown kind said during a count-down is an initiative roll
        if e["check"] == ("unknown", None) and e.get("unasked") and any(a <= e["start"] <= b for a, b in spans):
            e["check"] = ("initiative", None); e["in_countdown"] = True
    for e in out:
        for k in ("_last", "_lo", "_hi"):
            e.pop(k, None)
    return [e for e in out if e["results"]]


# ---------- v2.55: each enemy's damage, and its AC learned from the table --------------------------------------
_ATTACK_KINDS = ("attack", "spell_attack")


def _r_total(r):
    if r.get("total") is not None or "result" not in r:
        return r.get("total")
    res = r.get("result") or {}
    return res.get("total") if isinstance(res, dict) else None


def _r_nat(r):
    if "result" in r:
        return (r.get("result") or {}).get("nat") if isinstance(r.get("result"), dict) else None
    return r.get("nat")


def _r_check(r):
    if r.get("check_kind"):
        return r["check_kind"]
    c = r.get("check")
    return c[0] if isinstance(c, (tuple, list)) and c else None


def enemy_tally(rows):
    """v2.55: per enemy (Target / by on players' damage and attacks; roll-log rows, so repeats and ignored numbers are
    already left out): [{target, session, damage, by: {who: damage}, hits, misses, first, last, killed_by, killed_at,
    last_hit}] in the order each enemy was first attacked. killed_by comes only from a Result "Killed it" you chose;
    last_hit is who dealt the last damage to it (shown when no kill is set)."""
    out, index = [], {}
    for r in sorted(rows, key=lambda r: (str(r.get("session") or ""), float(r.get("start") or 0))):
        kind, vs = r.get("kind"), (r.get("vs") or "").strip()
        if not vs or r.get("contest") or kind in ("ignored", "cancelled", "taken", "dm_attack", "dm_attack_repeat", "dm_damage"):
            continue
        if kind in ("damage_repeat", "roll_repeat") and r.get("effect") != "killed":   # v2.117: a kill chosen on a repeated number counts as the kill
            continue
        is_attack = kind == "roll" and _r_check(r) in _ATTACK_KINDS
        if kind != "damage" and not is_attack and r.get("effect") != "killed":
            continue
        k = (str(r.get("session") or ""), vs.casefold())
        e = index.get(k)
        t = float(r.get("start") or 0)
        if e is None:
            e = index[k] = {"target": vs, "session": r.get("session", ""), "damage": 0, "by": {}, "hits": 0, "misses": 0,
                            "first": t, "last": t, "killed_by": "", "killed_at": None, "last_hit": ""}
            out.append(e)
        e["last"] = max(e["last"], t)
        who = by(r) or "(not set)"
        if kind == "damage" and r.get("damage") is not None:
            e["damage"] += int(r["damage"]); e["by"][who] = e["by"].get(who, 0) + int(r["damage"]); e["last_hit"] = who
        if is_attack and r.get("outcome") == "pass":
            e["hits"] += 1
        elif is_attack and r.get("outcome") == "fail":
            e["misses"] += 1
        if r.get("effect") == "killed":
            e["killed_by"], e["killed_at"] = who, t
    return out


def creature_ac_bounds(rows):
    """v2.55: what the table's hits and misses say about each enemy's AC. rows: roll finder rows or roll-log rows with a
    target (vs), a total and Pass / fail. A hit with 17 means AC 17 or less; a miss with 14 means AC 15 or more.
    Natural 20s and 1s are left out (they hit or miss whatever the AC). -> {target casefold: {name, low, high,
    hits: [(total, start)], misses: [(total, start)], clash: [(hit total, hit start, miss total, miss start)]}};
    low / high are None when nothing bounds them. A clash is a hit lower than a miss on the same enemy: one of the
    two is wrong, or its AC changed (cover, Shield, a spell)."""
    out = {}
    for r in rows:
        vs = (r.get("vs") or "").strip()
        if not vs or r.get("kind") not in ("roll", None) or _r_check(r) not in _ATTACK_KINDS:
            continue
        total, outcome = _r_total(r), r.get("outcome")
        if total is None or outcome not in ("pass", "fail") or _r_nat(r) in (1, 20):
            continue
        e = out.setdefault(vs.casefold(), {"name": vs, "low": None, "high": None, "hits": [], "misses": [], "clash": []})
        (e["hits"] if outcome == "pass" else e["misses"]).append((int(total), float(r.get("start") or 0)))
    for e in out.values():
        e["high"] = min((t for t, _s in e["hits"]), default=None)
        e["low"] = (max((t for t, _s in e["misses"]), default=None) or 0) + 1 if e["misses"] else None
        for ht, hs in e["hits"]:
            for mt, ms in e["misses"]:
                if ht <= mt:
                    e["clash"].append((ht, hs, mt, ms))
    return out


def ac_guess(bounds, target, total):
    """v2.55: ('pass' | 'fail' | '', why) for an attack on target with this total, from creature_ac_bounds."""
    e = (bounds or {}).get((target or "").strip().casefold())
    if not e or total is None or e["clash"]:
        return "", ""
    span = (f"AC {e['low']}–{e['high']}" if e["low"] and e["high"] and e["low"] < e["high"] else
            f"AC {e['high']}" if e["low"] and e["high"] and e["low"] == e["high"] else
            f"AC {e['high']} or less" if e["high"] else f"AC {e['low']} or more")
    why = f"{e['name']}: {span} from {len(e['hits'])} hit(s) and {len(e['misses'])} miss(es) earlier"
    if e["high"] is not None and total >= e["high"]:
        return "pass", why
    if e["low"] is not None and total < e["low"]:
        return "fail", why
    return "", ""


# ---------- v2.57: one folder per check: what it was for, the other side, and what came of it -----------------
# what someone sets out to do ("I'm going to try to hide", "I meant to hand it over", "Can I swap…")
_INTENT = re.compile(r"\b(?:i(?:'m| am)?\s+(?:going to|gonna|want to|wanna|would like to|'d like to|try(?:ing)? to|try and|"
                     r"intend(?:ing)? to|meant to|plan to|about to)|i'?ll|can i|could i|i\s+(?:try|attempt|swap|grab|take|give|hand|tell|say)|"
                     r"my plan|intending|try and|here you go|here'?s)\b", re.I)
# a character choosing not to resist ("It's in my character, I believe people", "I automatically fail")
_CHOSE_TO_FAIL = re.compile(r"\bin (?:my|his|her) character\b|\b(?:i|he|she) (?:just |naturally )?believes? (?:people|him|her|you|them)\b|"
                            r"\bnaturally (?:gonna|going to) believe\b|\b(?:automatically|deliberately|intentionally|purposely) fail\b|"
                            r"\bfail (?:it )?on purpose\b|\bdon'?t (?:want to|need to) roll\b", re.I)


def intent_line(segments, sids, before, window=30.0):
    """v2.57: the line saying what a roll is for: the roller's last line in the 30 s before the roll was asked for
    that says what they set out to do (else their last line of 4 words or more). sids: the roller's speaker ids."""
    sids = {s for s in sids if s}
    if not sids:
        return None
    lines = [s for s in segments if s.get("speaker_id", "") in sids and before - window <= float(s["start"]) < before
             and len(re.findall(r"[a-z']+", str(s.get("text") or ""), re.I)) >= 2 and not read_results(str(s.get("text") or ""))]
    lines.sort(key=lambda s: float(s["start"]))
    said = [s for s in lines if _INTENT.search(str(s.get("text") or ""))]
    if said:
        return said[-1]
    long_ = [s for s in lines if len(str(s.get("text") or "").split()) >= 4 and not str(s.get("text") or "").strip().endswith("?")]
    return long_[-1] if long_ else None


def result_lines(segments, dm, after, window=20.0, upto=3, gap=3.0):
    """v2.57: what came of a roll, as the DM says it after the last roll of it: the first line within 20 s saying it
    worked or not ("you're in", "we all believe you"), else the first line of 4 words or more that is not a question
    or a number; with the DM's next lines while they keep talking (up to 3, less than 3 s apart).
    -> (pass / fail / None, [lines])."""
    return dm_says(segments, dm, after, lambda text: None if read_results(text) else "fail" if _FAIL.search(text) else "pass" if _PASS.search(text) else None,
                   4, window, upto, gap)


def dm_says(segments, dm, after, word_in, least, window=20.0, upto=3, gap=3.0):
    """The DM's answer after a number: the first line within `window` seconds, no question, in which word_in(text) finds a word; else the first of
    `least` words or more that is no question and no number; with the DM's next lines while they keep talking. -> (the word / None, [lines])."""
    dm = set(dm or ())
    cands = [s for s in sorted(segments, key=lambda s: float(s["start"])) if s.get("speaker_id", "") in dm
             and after < float(s["start"]) <= after + window] if dm else []
    said = [(s, str(s.get("text") or "").strip()) for s in cands]
    said = [(s, text) for s, text in said if not text.endswith("?")]
    first, outcome = next(((s, word) for s, text in said for word in [word_in(text)] if word), (None, None))
    if first is None:
        first = next((s for s, text in said if len(text.split()) >= least and not read_results(text)), None)
    if first is None:
        return None, []
    out = [first]
    for s in cands[cands.index(first) + 1:]:
        if len(out) >= upto or float(s["start"]) - float(out[-1]["end"]) > gap:
            break
        out.append(s)
    return outcome, out


def chose_to_fail(segments, start, end):
    """v2.57: a line between start and end saying the character chose not to resist (no roll), or None."""
    return next((s for s in sorted(segments, key=lambda s: float(s["start"])) if start <= float(s["start"]) <= end
                 and _CHOSE_TO_FAIL.search(str(s.get("text") or ""))), None)
