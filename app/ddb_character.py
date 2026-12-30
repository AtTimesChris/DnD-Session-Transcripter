"""A dated summary of a D&D Beyond character (v2.34, extended in v2.35). Qt-free and unit-tested.

D&D Beyond's character data holds the inputs, not the finished sheet numbers, so they are worked out here
the way the sheet does for ordinary cases: ability scores and modifiers, proficiency bonus, saving throws,
skills (proficiency, expertise, Jack of All Trades), passive Perception / Investigation / Insight,
initiative, speed, spell save DC and attack, hit points and Armour Class.

v2.35 fixes: modifiers from items only count when the item is equipped (and attuned if it needs it) —
D&D Beyond lists the modifiers of every carried item; and "set AC to N" is a minimum (the sheet keeps the
higher of N and the worked-out AC), which is how Pip's sheet shows 16, not 20.

Armour Class is still labelled an estimate and lists each step, because homebrew can do things this does
not know. Snapshots are stored per refresh, so session notes can use the sheet as it was then.
"""
import html
import re

from .ddb_spells_items import parse_character, GEAR

STATS = {1: "STR", 2: "DEX", 3: "CON", 4: "INT", 5: "WIS", 6: "CHA"}
STAT_NAMES = {1: "strength", 2: "dexterity", 3: "constitution", 4: "intelligence", 5: "wisdom", 6: "charisma"}
SKILLS = {"acrobatics": 2, "animal-handling": 5, "arcana": 4, "athletics": 1, "deception": 6, "history": 4,
          "insight": 5, "intimidation": 6, "investigation": 4, "medicine": 5, "nature": 4, "perception": 5,
          "performance": 6, "persuasion": 6, "religion": 4, "sleight-of-hand": 2, "stealth": 2, "survival": 5}
_ARMOUR_TYPES = {1: "light", 2: "medium", 3: "heavy"}


def _mod(score):
    return (int(score) - 10) // 2


def _val(m):
    return int(m.get("value") or m.get("fixedValue") or 0)


def _title(slug):
    return slug.replace("-", " ").title().replace("Of", "of")


def _items(data):
    return {(it.get("definition") or {}).get("id"): it for it in data.get("inventory") or []}


# ---- v2.50.2: the campaign's Party Inventory (items there can be equipped by a character) ----
_ITEM_NAME_VALUE = 8   # D&D Beyond's "renamed item" entry


def campaign_of(payload):
    data = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else payload
    return ((data or {}).get("campaign") or {}).get("id")


def attach_party(payload, party, also_called=()):
    """Put the party inventory beside the character's own data, so the sheet can be worked out with it.
    also_called: the names typed for this character in Campaign names, which a pouch may be named after."""
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    data["partyItems"] = party.get("partyItems") or []
    data["partyNames"] = {str(v.get("valueId")): str(v.get("value")) for v in party.get("partyValues") or []
                          if v.get("typeId") == _ITEM_NAME_VALUE and v.get("value")}
    data["partyOwnerNames"] = [str(n) for n in also_called if str(n or "").strip()]


def party_item_name(data, item):
    return (data.get("partyNames") or {}).get(str(item.get("id"))) or (item.get("definition") or {}).get("name") or "?"


def equipped_party_items(data):
    """Party inventory items this character has equipped."""
    me = data.get("id")
    return [it for it in data.get("partyItems") or [] if me and it.get("equipped") and it.get("equippedEntityId") == me]


def _carried(data):
    """The character's own inventory plus what they have equipped from the party inventory."""
    return list(data.get("inventory") or []) + equipped_party_items(data)


def party_summary(data):
    """{'equipped': [{'name','pouch'}], 'pouch': the pouch named after the character or '', 'contents': [{'name','equipped'}]}"""
    items = data.get("partyItems") or []
    by_id = {it.get("id"): it for it in items}
    mine = set()
    for who in [data.get("name")] + list(data.get("partyOwnerNames") or []):
        who = str(who or "").casefold().strip()
        if who:
            mine |= {who, who.split()[0]}
    equipped = []
    for it in equipped_party_items(data):
        box = by_id.get(it.get("containerEntityId"))
        equipped.append({"name": party_item_name(data, it), "pouch": party_item_name(data, box) if box else ""})
    pouch = next((it for it in items if (it.get("definition") or {}).get("isContainer")
                  and party_item_name(data, it).casefold().strip() in mine), None)
    contents = [{"name": party_item_name(data, it), "equipped": bool(it.get("equipped"))}
                for it in items if pouch is not None and it.get("containerEntityId") == pouch.get("id")]
    order = lambda x: x["name"].casefold()
    return {"equipped": sorted(equipped, key=order), "pouch": party_item_name(data, pouch) if pouch else "",
            "contents": sorted(contents, key=order)}


_DULL_FEATURES = re.compile(r"^(core .* traits|ability score improvements?|hit points|proficiencies|equipment)$", re.I)


def class_features(data):
    """v2.50.2: class and subclass features the character's level has reached (Bladesong is one)."""
    out = set()
    for c in data.get("classes") or []:
        level = int(c.get("level") or 0)
        for entry in c.get("classFeatures") or []:
            d = (entry or {}).get("definition") or entry or {}
            name = str(d.get("name") or "").strip()
            if name and int(d.get("requiredLevel") or 0) <= level and not _DULL_FEATURES.match(name):
                out.add(name)
    return sorted(out, key=str.casefold)


def active_modifiers(data):
    """Every modifier that applies now. Item modifiers only when that item is equipped, and attuned if the
    modifier needs attunement (D&D Beyond lists modifiers of every carried item)."""
    items = _items(data)
    out = []
    for source, mods in (data.get("modifiers") or {}).items():
        for m in mods or []:
            if not isinstance(m, dict):
                continue
            if source == "item":
                it = items.get(m.get("componentId"))
                if it is None or not it.get("equipped"):
                    continue
                if m.get("requiresAttunement") and not it.get("isAttuned"):
                    continue
            out.append({**m, "_source": source})
    for it in equipped_party_items(data):   # v2.50.2: D&D Beyond lists these apart from the character's modifiers
        for m in (it.get("definition") or {}).get("grantedModifiers") or []:
            if m.get("requiresAttunement") and not it.get("isAttuned"):
                continue
            out.append({**m, "_source": "party item", "_name": party_item_name(data, it)})
    return out


def _source_name(m, items):
    if m.get("_name"):
        return m["_name"]
    it = items.get(m.get("componentId"))
    return ((it or {}).get("definition") or {}).get("name") or m["_source"]


def ability_scores(data, mods=None):
    mods = mods if mods is not None else active_modifiers(data)
    base = {s["id"]: s.get("value") for s in data.get("stats") or [] if isinstance(s, dict)}
    bonus = {s["id"]: s.get("value") for s in data.get("bonusStats") or [] if isinstance(s, dict)}
    override = {s["id"]: s.get("value") for s in data.get("overrideStats") or [] if isinstance(s, dict)}
    scores = {}
    for sid, label in STATS.items():
        if override.get(sid):
            scores[label] = int(override[sid]); continue
        value = int(base.get(sid) or 10) + int(bonus.get(sid) or 0)
        sets = []
        for m in mods:
            if m.get("subType") == f"{STAT_NAMES[sid]}-score":
                if m.get("type") == "bonus":
                    value += _val(m)
                elif m.get("type") == "set":
                    sets.append(_val(m))
        scores[label] = max([value] + sets)
    return scores


# v2.149: what somebody set by hand on the sheet itself ("characterValues"): number of the setting -> what it is
_SKILL_IDS = {2: "athletics", 3: "acrobatics", 4: "sleight-of-hand", 5: "stealth", 6: "arcana", 7: "history", 8: "investigation", 9: "nature", 10: "religion",
              11: "animal-handling", 12: "insight", 13: "medicine", 14: "perception", 15: "survival", 16: "deception", 17: "intimidation", 18: "performance", 19: "persuasion"}
_BY_HAND = {1: "", 2: "half", 3: "proficient", 4: "expertise"}   # the four choices of a skill's or save's proficiency


def set_by_hand(data):
    """{"skill": {slug: (proficiency or None, bonus)}, "save": {ability id: (...)}}: changed on the character sheet by its player."""
    out = {"skill": {}, "save": {}}
    for v in data.get("characterValues") or []:
        kind, number = v.get("typeId"), v.get("value")
        if kind not in (24, 25, 26, 39, 40, 41) or isinstance(number, bool) or not isinstance(number, (int, float)):
            continue
        try:
            of = int(v.get("valueId"))
        except (TypeError, ValueError):
            continue
        group, key = ("skill", _SKILL_IDS.get(of)) if kind < 30 else ("save", of if of in STATS else None)
        if key is None:
            continue
        level, bonus = out[group].get(key, (None, 0))
        out[group][key] = (_BY_HAND.get(int(number), level), bonus) if kind in (26, 41) else (level, bonus + int(number))
    return out


def background_feats(data):
    """v2.149: the feats a CUSTOM background gives through the book background it borrows its features from (Criminal: Alert). D&D Beyond names them
    there only: not among the character's feats, and not in its own Initiative. [] for a book background: its feats are among the feats."""
    b = data.get("background") or {}
    own = b.get("customBackground") or {}
    if not b.get("hasCustomBackground"):
        return []
    book = own.get("featuresBackground") or {}
    names = [str(f.get("name") or "").strip() for f in book.get("grantedFeats") or [] if isinstance(f, dict)]
    if book.get("featureIsFeat"):
        names.append(str(book.get("featureName") or "").strip())
    plain = lambda n: re.sub(r"\s*\(.*?\)", "", n).casefold().strip()
    have = {plain(str((f.get("definition") or {}).get("name") or "")) for f in data.get("feats") or []}
    out = {}
    for n in names:
        if n and plain(n) not in have and not re.search(r"ability score", n, re.I):
            out.setdefault(plain(n), n)
    return list(out.values())


def with_background(summary, payload, own=False):
    """v2.149: a summary kept before the background's feats were read, as it would be now. own: `payload` is this summary's own whole sheet, so its skills
    and saves are read afresh too (a druid's Wisdom in Arcana and Nature was left out). Else it is the newest one of this character, and only the
    background's feat counts: what it wears now says nothing about then (v2.150)."""
    if not summary or "background_feats" in summary or not payload or "initiative" not in summary:
        return summary
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    if own:
        now = summarize(payload)
        return dict(summary, **{k: now[k] for k in ("skills", "saves", "passive", "initiative", "check_notes", "feats", "background_feats")})
    feats = background_feats(data)
    out = dict(summary, background_feats=feats)
    if any(f.casefold() == "alert" for f in feats) and "Alert" not in (summary.get("feats") or []):
        out["initiative"] = int(summary["initiative"]) + int(summary.get("proficiency_bonus") or proficiency_bonus(int(summary.get("level") or 1)))
    return out


def proficiency_bonus(level):
    return 2 + (max(1, level) - 1) // 4


def hit_points(data, scores, level, mods=None):
    mods = mods if mods is not None else active_modifiers(data)
    if data.get("overrideHitPoints"):
        hp_max = int(data["overrideHitPoints"])
    else:
        per_level = sum(_val(m) for m in mods if m.get("type") == "bonus" and m.get("subType") == "hit-points-per-level")
        hp_max = (int(data.get("baseHitPoints") or 0) + int(data.get("bonusHitPoints") or 0)
                  + (_mod(scores["CON"]) + per_level) * max(1, level))
    removed = int(data.get("removedHitPoints") or 0)
    return {"hp_max": hp_max, "hp_current": max(0, hp_max - removed), "hp_temp": int(data.get("temporaryHitPoints") or 0)}


def armour_class(data, scores, mods=None):
    """(estimate, [steps])."""
    mods = mods if mods is not None else active_modifiers(data)
    items = _items(data)
    dex = _mod(scores["DEX"])
    worn = [it for it in _carried(data) if it.get("equipped") and (it.get("definition") or {}).get("armorTypeId") in (1, 2, 3)]
    shield = [it for it in _carried(data) if it.get("equipped") and (it.get("definition") or {}).get("armorTypeId") == 4]
    steps = []
    if worn:
        d = worn[0]["definition"]; kind = d.get("armorTypeId"); base = int(d.get("armorClass") or 10)
        add = dex if kind == 1 else (min(dex, 2) if kind == 2 else 0)
        ac = base + add
        steps.append(f"{d.get('name')} ({_ARMOUR_TYPES[kind]}) {base}" + (f" + DEX {add}" if kind in (1, 2) else ""))
    else:
        ac = 10 + dex; steps.append(f"no armour: 10 + DEX {dex}")
        for m in mods:   # unarmoured defence (barbarian CON, monk WIS) and spell-style bases (Mage Armor 13 + DEX)
            if m.get("subType") == "unarmored-armor-class":
                if m.get("type") == "bonus" and m.get("statId") in STATS:
                    extra = _mod(scores[STATS[m["statId"]]]); ac += extra; steps.append(f"+ {STATS[m['statId']]} {extra} (unarmoured defence)")
                elif m.get("type") == "set" and _val(m):
                    new = _val(m) + dex
                    if new > ac:
                        ac = new; steps.append(f"base {_val(m)} + DEX {dex} ({_source_name(m, items)})")
    if shield:
        v = int(shield[0]["definition"].get("armorClass") or 2); ac += v; steps.append(f"+ {v} ({shield[0]['definition'].get('name')})")
    for m in mods:
        if m.get("subType") == "armor-class" and m.get("type") == "bonus" and _val(m):
            ac += _val(m); steps.append(f"+ {_val(m)} ({_source_name(m, items)})")
        elif m.get("subType") == "armor-class" and m.get("type") == "bonus" and m.get("statId") in STATS:
            # v2.50: "add your INT modifier to AC" (Bladesong, or a homebrew item or feat doing the same) was skipped
            extra = _mod(scores[STATS[m["statId"]]]); ac += extra
            steps.append(f"+ {STATS[m['statId']]} {extra} ({_source_name(m, items)})")
    for m in mods:   # "set AC to N" is a floor: the sheet keeps the higher value
        if m.get("subType") == "armor-class" and m.get("type") == "set" and _val(m):
            if _val(m) > ac:
                steps.append(f"raised to {_val(m)} by {_source_name(m, items)}"); ac = _val(m)
            else:
                steps.append(f"({_source_name(m, items)} sets at least {_val(m)}: already higher)")
    return ac, steps


def _restricted(m):
    r = str(m.get("restriction") or "").strip()
    return f" ({r})" if r else ""


def checks(data, scores, level, mods=None):
    """Saving throws, skills, passives, initiative, and the advantage notes, as the sheet adds them up."""
    mods = mods if mods is not None else active_modifiers(data)
    items = _items(data)
    pb = proficiency_bonus(level)
    has = lambda t, sub: any(m.get("type") == t and m.get("subType") == sub for m in mods)
    # v2.149: "add your INT modifier to initiative" names the ability and has no number of its own
    bonus = lambda sub: sum(_val(m) or (_mod(scores[STATS[m["statId"]]]) if m.get("statId") in STATS else 0)
                            for m in mods if m.get("type") == "bonus" and m.get("subType") == sub)
    hand = set_by_hand(data)
    half_checks = has("half-proficiency", "ability-checks")   # Jack of All Trades
    saves = {}
    for sid, label in STATS.items():
        level_, more = hand["save"].get(sid, (None, 0))
        if level_ is None:
            level_ = "proficient" if has("proficiency", f"{STAT_NAMES[sid]}-saving-throws") else ""
        prof = level_ in ("proficient", "expertise")
        saves[label] = {"bonus": _mod(scores[label]) + {"expertise": 2 * pb, "proficient": pb, "half": pb // 2, "": 0}[level_] + more + bonus(f"{STAT_NAMES[sid]}-saving-throws") + bonus("saving-throws"),
                        "proficient": prof}
    skills = {}
    for slug, sid in SKILLS.items():
        level_ = "expertise" if has("expertise", slug) else ("proficient" if has("proficiency", slug) else
                                                              ("half" if half_checks or has("half-proficiency", slug) else ""))
        by_hand, more = hand["skill"].get(slug, (None, 0))
        level_ = level_ if by_hand is None else by_hand
        add = {"expertise": 2 * pb, "proficient": pb, "half": pb // 2, "": 0}[level_]
        skills[_title(slug)] = {"bonus": _mod(scores[STATS[sid]]) + add + more + bonus(slug) + bonus("ability-checks") + bonus("skill-checks"),
                                "stat": STATS[sid], "level": level_}
    passive = {k: 10 + skills[k]["bonus"] + bonus(f"passive-{k.lower()}") for k in ("Perception", "Investigation", "Insight")}
    given = background_feats(data)
    alert = any(f.casefold() == "alert" for f in given)
    initiative = _mod(scores["DEX"]) + bonus("initiative") + (pb if alert or has("proficiency", "initiative") else 0)
    notes = []
    if alert:
        notes.append(f"Initiative has your proficiency bonus (+{pb}) from Alert, the feat of the custom background. D&D Beyond's own sheet leaves it out")
    for m in mods:
        if m.get("type") in ("advantage", "disadvantage"):
            notes.append(f"{m['type'].title()} on {_title(m.get('subType') or '')}{_restricted(m)} — {_source_name(m, items)}")
    for c in data.get("customProficiencies") or []:
        if c.get("name"):
            notes.append(f"Custom: {c['name']}" + (f" — {c.get('notes') or c.get('description')}" if (c.get("notes") or c.get("description")) else ""))
    return {"proficiency_bonus": pb, "saves": saves, "skills": skills, "passive": passive, "initiative": initiative,
            "check_notes": notes, "background_feats": given}


def proficiencies(mods):
    skills = set(SKILLS)
    saves = {f"{n}-saving-throws" for n in STAT_NAMES.values()}
    prof = sorted({_title(m["subType"]) for m in mods if m.get("type") == "proficiency" and m.get("subType")
                   and m["subType"] not in skills and m["subType"] not in saves and m["subType"] != "initiative"})
    languages = sorted({_title(m["subType"]) for m in mods if m.get("type") == "language" and m.get("subType")})
    return prof, languages


def speed(data, mods):
    race = data.get("race") if isinstance(data.get("race"), dict) else {}
    walk = int((((race.get("weightSpeeds") or {}).get("normal") or {}).get("walk")) or 30)
    sets = [_val(m) for m in mods if m.get("type") == "set" and m.get("subType") in ("speed", "innate-speed-walking")]
    walk = max([walk] + sets) + sum(_val(m) for m in mods if m.get("type") == "bonus" and m.get("subType") in ("speed", "speed-walking"))
    return walk


def spellcasting(data, scores, level):
    """[(class, ability, save DC, attack bonus)] for classes that cast spells."""
    pb = proficiency_bonus(level)
    out = []
    for c in data.get("classes") or []:
        d, sub = c.get("definition") or {}, c.get("subclassDefinition") or {}
        sid = d.get("spellCastingAbilityId") or sub.get("spellCastingAbilityId")
        if sid in STATS:
            m = _mod(scores[STATS[sid]])
            out.append({"class": d.get("name", ""), "ability": STATS[sid], "dc": 8 + pb + m, "attack": pb + m})
    return out


def weapons(data, scores, level, mods=None):
    """Attack bonus and damage per weapon carried (v2.38), the way the sheet adds them up for ordinary weapons:
    ability = DEX for ranged, the better of STR/DEX for Finesse, else STR; + proficiency bonus if proficient
    (simple / martial weapons, or that weapon by name); + magic bonus. Damage = dice + ability modifier + magic.
    -> [{'name','type','equipped','attack','dice','damage_bonus','damage_type','ability','proficient','magic','properties'}]"""
    mods = mods if mods is not None else active_modifiers(data)
    pb = proficiency_bonus(level)
    profs = {m.get("subType") for m in mods if m.get("type") == "proficiency"}
    out, seen = [], set()
    for it in _carried(data):
        d = it.get("definition") or {}
        dmg = d.get("damage") or {}
        if not dmg.get("diceString") or d.get("attackType") not in (1, 2):
            continue
        props = [p.get("name", "") for p in d.get("properties") or []]
        if d.get("attackType") == 2:
            ability = "DEX"
        elif "Finesse" in props:
            ability = "DEX" if _mod(scores["DEX"]) >= _mod(scores["STR"]) else "STR"
        else:
            ability = "STR"
        kind = str(d.get("type") or d.get("name") or "").lower().replace(" ", "-")
        proficient = ("simple-weapons" in profs and d.get("categoryId") == 1) or ("martial-weapons" in profs and d.get("categoryId") == 2) \
            or kind in profs or kind + "s" in profs
        magic = sum(int(m.get("value") or 0) for m in d.get("grantedModifiers") or [] if m.get("type") == "bonus" and m.get("subType") == "magic")
        mod = _mod(scores[ability])
        name = d.get("name", "")
        key = (name, it.get("equipped"))
        if key in seen:
            continue
        seen.add(key)
        out.append({"name": name, "type": d.get("type") or name, "equipped": bool(it.get("equipped")),
                    "attack": mod + (pb if proficient else 0) + magic, "dice": dmg.get("diceString"),
                    "damage_bonus": mod + magic, "damage_type": d.get("damageType") or "", "ability": ability,
                    "proficient": bool(proficient), "magic": magic, "properties": props})
    # one row per weapon name: an equipped copy wins
    best = {}
    for w in out:
        if w["name"] not in best or (w["equipped"] and not best[w["name"]]["equipped"]):
            best[w["name"]] = w
    return sorted(best.values(), key=lambda w: (not w["equipped"], w["name"].casefold()))


def extra_damage(data):
    """Features that add damage dice (Sneak Attack 2d6, Divine Smite …) as listed in the character's actions."""
    out = []
    for source, acts in (data.get("actions") or {}).items():
        for a in acts or []:
            dice = (a.get("dice") or {}).get("diceString")
            name = a.get("name") or ""
            if dice and name and not re.search(r"inspiration|healing|hit dice", name, re.I):
                out.append({"name": name, "dice": dice})
    return out


# ---- v2.81: everything else on the sheet, kept with each refresh (inventory, money, uses, slots, description) ----
CONDITIONS = {1: "Blinded", 2: "Charmed", 3: "Deafened", 4: "Exhaustion", 5: "Frightened", 6: "Grappled",
              7: "Incapacitated", 8: "Invisible", 9: "Paralyzed", 10: "Petrified", 11: "Poisoned", 12: "Prone",
              13: "Restrained", 14: "Stunned", 15: "Unconscious"}
RESETS = {1: "short rest", 2: "long rest", 3: "dawn", 4: "other"}
ALIGNMENTS = {1: "Lawful Good", 2: "Neutral Good", 3: "Chaotic Good", 4: "Lawful Neutral", 5: "Neutral",
              6: "Chaotic Neutral", 7: "Lawful Evil", 8: "Neutral Evil", 9: "Chaotic Evil"}
TRAITS = (("personalityTraits", "Personality traits"), ("ideals", "Ideals"), ("bonds", "Bonds"), ("flaws", "Flaws"),
          ("appearance", "Appearance"))
NOTES = (("backstory", "Backstory"), ("allies", "Allies"), ("enemies", "Enemies"), ("organizations", "Organisations"),
         ("personalPossessions", "Personal possessions"), ("otherHoldings", "Other holdings"), ("otherNotes", "Other notes"))
LOOKS = (("gender", "Gender"), ("age", "Age"), ("height", "Height"), ("weight", "Weight"), ("hair", "Hair"),
         ("eyes", "Eyes"), ("skin", "Skin"), ("faith", "Faith"))


def _text(v):
    return re.sub(r"\s+\n", "\n", str(v or "")).strip()


def _count(it):
    """v2.81.1: how many; 0 stays 0 (used up), only a missing count means one."""
    return 1 if it.get("quantity") is None else int(it["quantity"])


def _inventory(data):
    names = {it.get("id"): (it.get("definition") or {}).get("name") for it in data.get("inventory") or []}
    out = []
    for it in data.get("inventory") or []:
        d = it.get("definition") or {}
        holder = it.get("containerEntityId")
        out.append({"name": str(d.get("name") or "?"), "quantity": _count(it),
                    "equipped": bool(it.get("equipped")), "attuned": bool(it.get("isAttuned")),
                    "magic": bool(d.get("magic")), "rarity": str(d.get("rarity") or ""),
                    "in": str(names.get(holder) or "") if holder != data.get("id") else ""})
    for it in data.get("customItems") or []:
        out.append({"name": str(it.get("name") or "?"), "quantity": _count(it), "equipped": False,
                    "attuned": False, "magic": False, "rarity": "", "in": "", "custom": True})
    return sorted(out, key=lambda x: (x["in"], x["name"].casefold()))


def _plain(v):
    """D&D Beyond's formatted text as plain lines."""
    v = re.sub(r"<(?:br|/p|/li|/h\d)[^>]*>", "\n", str(v or ""))
    v = html.unescape(re.sub(r"<[^>]+>", "", v)).replace("\xa0", " ")
    return "\n".join(" ".join(line.split()) for line in v.split("\n") if line.strip())


def _most_uses(lu, data):
    """v2.81.2: how often it can be used. D&D Beyond sends a number, or a rule: add (1) or multiply by (2) the
    proficiency bonus and / or an ability modifier. 0 when neither is there."""
    most = int(lu.get("maxUses") or 0)
    stat = STATS.get(lu.get("statModifierUsesId"))
    if stat:
        mod = _mod(ability_scores(data, active_modifiers(data))[stat])
        most = max(1, most * mod if lu.get("operator") == 2 else most + mod)
    if lu.get("useProficiencyBonus"):
        bonus = proficiency_bonus(sum(int(c.get("level") or 0) for c in data.get("classes") or []))
        most = most * bonus if lu.get("proficiencyBonusOperator") == 2 else most + bonus
    return most


def _charges(data):
    """v2.81.2: items with charges (a wand, a chime), not one-use things such as potions."""
    out = []
    for it in data.get("inventory") or []:
        lu = it.get("limitedUse") or {}
        most, back = int(lu.get("maxUses") or 0), str(lu.get("resetType") or "")
        if most > 1 or (most and back and back != "Consumable"):
            out.append({"name": str((it.get("definition") or {}).get("name") or "?"), "used": int(lu.get("numberUsed") or 0),
                        "max": most, "reset": "" if back == "Consumable" else back.lower()})
    return sorted(out, key=lambda x: x["name"].casefold())


def _background(data):
    """v2.81.2: (name, text) of the background; a custom one keeps its name in another place."""
    b = data.get("background") or {}
    own, book = b.get("customBackground") or {}, b.get("definition") or {}
    d = own if b.get("hasCustomBackground") or not book.get("name") else book
    return str(d.get("name") or ""), _plain(d.get("shortDescription") or d.get("description"))


def _other_actions(data):
    """v2.81.2: the actions without a number of uses; the many "Circle Spell: …" ones as one entry."""
    names = {str(a.get("name")) for acts in (data.get("actions") or {}).values() for a in acts or []
             if a.get("name") and not a.get("limitedUse")}
    circle = {n for n in names if n.startswith("Circle Spell: ")}
    return sorted(names - circle | ({f"Circle Spell options ({len(circle)})"} if circle else set()), key=str.casefold)


def _feat_names(data):
    out = set()
    for f in data.get("feats") or []:
        d = f.get("definition") or {}
        if d.get("name") and not any(t.get("tagName") == "__INITIAL_ASI" for t in d.get("categories") or []):
            out.add(str(d["name"]))
    return sorted(out | {f"{n} (from the background)" for n in background_feats(data)}, key=str.casefold)


def _uses(data):
    out = []
    for group, acts in (data.get("actions") or {}).items():
        for a in acts or []:
            lu = a.get("limitedUse") or {}
            if not lu:
                continue
            out.append({"name": str(a.get("name") or "?"), "from": str(group), "used": int(lu.get("numberUsed") or 0),
                        "max": _most_uses(lu, data), "reset": RESETS.get(lu.get("resetType"), "")})
    return sorted(out, key=lambda x: x["name"].casefold())


def _spell_list(data):
    out = {}
    def take(sp, source):
        d = sp.get("definition") or {}
        if d.get("name"):
            out.setdefault(d["name"], {"name": d["name"], "level": int(d.get("level") or 0), "source": source,
                                       "prepared": bool(sp.get("prepared") or sp.get("alwaysPrepared"))})
    for c in data.get("classSpells") or []:
        cls = next(((k.get("definition") or {}).get("name", "") for k in data.get("classes") or []
                    if k.get("id") == c.get("characterClassId")), "class")
        for sp in c.get("spells") or []:
            take(sp, cls)
    for source, spells in (data.get("spells") or {}).items():
        for sp in spells or []:
            take(sp, str(source))
    return sorted(out.values(), key=lambda s: (s["level"], s["name"].casefold()))


def backup_parts(payload):
    """v2.81: the parts of the sheet the summary does not keep. Each part is read on its own, so one D&D Beyond
    change cannot stop the rest from being kept."""
    data = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else payload
    data = data or {}
    out = {}
    def part(key, fn):
        try: out[key] = fn()
        except Exception: pass
    part("inventory", lambda: _inventory(data))
    part("currency", lambda: {k: int((data.get("currencies") or {}).get(k) or 0) for k in ("pp", "gp", "ep", "sp", "cp")})
    part("uses", lambda: _uses(data))
    part("spell_list", lambda: _spell_list(data))
    part("slots", lambda: [{"level": int(s.get("level") or 0), "used": int(s.get("used") or 0),
                            "available": int(s.get("available") or 0)} for s in data.get("spellSlots") or []
                           if s.get("available") or s.get("used")]
                          + [{"level": int(s.get("level") or 0), "used": int(s.get("used") or 0),
                              "available": int(s.get("available") or 0), "pact": True} for s in data.get("pactMagic") or []
                             if s.get("available") or s.get("used")])
    part("death_saves", lambda: {"failed": int((data.get("deathSaves") or {}).get("failCount") or 0),
                                 "passed": int((data.get("deathSaves") or {}).get("successCount") or 0),
                                 "stable": bool((data.get("deathSaves") or {}).get("isStabilized"))})
    part("conditions", lambda: [CONDITIONS.get(c.get("id"), f"condition {c.get('id')}") + (f" {c['level']}" if c.get("level") else "")
                                for c in data.get("conditions") or []])
    part("inspiration", lambda: bool(data.get("inspiration")))
    part("racial_traits", lambda: sorted({str((t.get("definition") or {}).get("name")) for t in (data.get("race") or {}).get("racialTraits") or []
                                          if (t.get("definition") or {}).get("name")}))
    part("background", lambda: _background(data)[0])
    part("background_text", lambda: _background(data)[1])
    part("charges", lambda: _charges(data))
    part("class_features", lambda: class_features(data))
    part("feats", lambda: _feat_names(data))
    part("actions", lambda: _other_actions(data))
    part("alignment", lambda: ALIGNMENTS.get(data.get("alignmentId"), ""))
    part("looks", lambda: {label: _text(data.get(k)) for k, label in LOOKS if _text(data.get(k))})
    part("traits", lambda: {label: _text((data.get("traits") or {}).get(k)) for k, label in TRAITS if _text((data.get("traits") or {}).get(k))})
    part("notes", lambda: {label: _text((data.get("notes") or {}).get(k)) for k, label in NOTES if _text((data.get("notes") or {}).get(k))})
    return out


def backup_text(backup, section):
    """Readable text for one Character history tab. backup is None for refreshes made before v2.81."""
    if backup is None:
        return "Not recorded in this version: refresh the character in Campaign names to keep the full sheet."
    lines = []
    if section == "inventory":
        cur = backup.get("currency") or {}
        lines.append("Money: " + ("  ".join(f"{cur[k]} {k}" for k in ("pp", "gp", "ep", "sp", "cp") if cur.get(k)) or "none"))
        lines.append("")
        where = None
        for it in backup.get("inventory") or []:
            if it["in"] != where:
                where = it["in"]
                lines.append(f"In {where}:" if where else "Carried:")
            marks = [m for m, on in (("equipped", it["equipped"]), ("attuned", it["attuned"]),
                                     (it["rarity"].lower() or "magic", it["magic"]), ("custom", it.get("custom"))) if on]
            lines.append(f"  {it['quantity']} × {it['name']}" + (f"   ({', '.join(marks)})" if marks else ""))
    elif section == "features":
        lines.append("Background: " + (backup.get("background") or "—"))
        lines.append("Racial traits: " + (", ".join(backup.get("racial_traits") or []) or "—"))
        for key, label in (("class_features", "Class features"), ("feats", "Feats"), ("actions", "Other actions")):   # v2.81.2
            if key in backup:
                lines.append(f"{label}: " + (", ".join(backup[key]) or "—"))
        lines.append("")
        lines.append("Limited uses (used / most, when they come back):")
        for u in backup.get("uses") or []:
            most = str(u["max"]) if u["max"] else "?"
            lines.append(f"  {u['name']}: {u['used']} / {most}" + (f", back on a {u['reset']}" if u["reset"] else ""))
        if not backup.get("uses"):
            lines.append("  —")
        if backup.get("charges"):
            lines += ["", "Item charges (used / most, when they come back):"]
            lines += [f"  {u['name']}: {u['used']} / {u['max']}" + (f", back at {u['reset']}" if u["reset"] else "") for u in backup["charges"]]
        lines.append("")
        ds = backup.get("death_saves") or {}
        lines.append(f"Death saves: {ds.get('passed', 0)} passed, {ds.get('failed', 0)} failed" + (", stable" if ds.get("stable") else ""))
        lines.append("Conditions: " + (", ".join(backup.get("conditions") or []) or "none"))
        lines.append("Inspiration: " + ("yes" if backup.get("inspiration") else "no"))
    elif section == "spells":
        slots = backup.get("slots") or []
        lines.append("Spell slots used: " + ("  ".join(f"{'pact ' if s.get('pact') else ''}level {s['level']}: {s['used']}" + (f" of {s['available']}" if s['available'] else "")
                                                       for s in slots) or "—"))
        lines.append("")
        level = None
        for s in backup.get("spell_list") or []:
            if s["level"] != level:
                level = s["level"]
                lines.append("Cantrips:" if level == 0 else f"Level {level}:")
            lines.append(f"  {s['name']}  ({s['source']}{', prepared' if s['prepared'] and level else ''})")
    elif section == "description":
        top = [f"Alignment: {backup['alignment']}"] if backup.get("alignment") else []
        top += [f"{k}: {v}" for k, v in (backup.get("looks") or {}).items()]
        lines += top + ([""] if top else [])
        for group in ("traits", "notes"):
            for label, text in (backup.get(group) or {}).items():
                lines += [label, text, ""]
        if not lines:
            lines += ["Nothing written on the sheet (no appearance, personality, backstory or notes).", ""]
        if backup.get("background_text"):   # v2.81.2: the background's own text, as on the sheet
            lines += [f"Background: {backup.get('background')}", backup["background_text"]]
    return "\n".join(lines).rstrip()


def summarize(payload):
    """The parts of a character worth keeping per refresh."""
    data = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else payload
    mods = active_modifiers(data)
    classes = [(c.get("definition") or {}).get("name", "") + (f" ({(c.get('subclassDefinition') or {}).get('name')})" if c.get("subclassDefinition") else "")
               + f" {c.get('level', 0)}" for c in data.get("classes") or []]
    level = sum(int(c.get("level") or 0) for c in data.get("classes") or [])
    scores = ability_scores(data, mods)
    ac, steps = armour_class(data, scores, mods)
    who, rows = parse_character(payload)
    race = data.get("race") if isinstance(data.get("race"), dict) else {}
    prof, languages = proficiencies(mods)
    extra = {"party": party_summary(data)} if "partyItems" in data else {}   # absent = the party inventory was not read
    return {**extra, "features": class_features(data), "name": who or str(data.get("name") or ""), "level": level, "classes": " / ".join(classes),
            "race": race.get("fullName") or race.get("baseRaceName") or "",
            **hit_points(data, scores, level, mods), "ac_estimate": ac, "ac_steps": steps, "scores": scores,
            "modifiers": {k: _mod(v) for k, v in scores.items()},
            **checks(data, scores, level, mods), "speed": speed(data, mods), "spellcasting": spellcasting(data, scores, level),
            "proficiencies": prof, "languages": languages,
            "weapons": weapons(data, scores, level, mods), "extra_damage": extra_damage(data),
            "spells": sorted(r["name"] for r in rows if r["category"] == "Spell"),
            "items": sorted(r["name"] for r in rows if r["category"] in ("Item", GEAR)),
            "magic_items": sorted(r["name"] for r in rows if r["category"] == "Item"),
            "feats": sorted([r["name"] for r in rows if r["category"] == "Feat"] + background_feats(data)), "backup": backup_parts(payload)}


def _signed(n):
    return f"+{n}" if int(n) >= 0 else str(n)


def changes(old, new):
    """What changed between two summaries, as short lines (empty list when nothing did). Fields an older
    snapshot did not record yet are not compared."""
    if not old:
        return []
    out = []
    for key, label in (("level", "Level"), ("hp_max", "Max HP"), ("ac_estimate", "AC (estimate)"),
                       ("proficiency_bonus", "Proficiency bonus"), ("speed", "Speed"), ("initiative", "Initiative")):
        if key in old and old.get(key) != new.get(key):
            out.append(f"{label} {old.get(key)} → {new.get(key)}")
    for label in STATS.values():
        a, b = (old.get("scores") or {}).get(label), (new.get("scores") or {}).get(label)
        if a is not None and a != b:
            out.append(f"{label} {a} → {b}")
    for group, label in (("saves", "save"), ("skills", "")):
        if group not in old:
            continue
        for name, now in (new.get(group) or {}).items():
            was = (old.get(group) or {}).get(name)
            if was and was.get("bonus") != now.get("bonus"):
                out.append(f"{name}{' ' + label if label else ''} {_signed(was['bonus'])} → {_signed(now['bonus'])}")
    for key, label in (("spells", "spell"), ("magic_items", "magic item"), ("feats", "feat"), ("items", "item"),
                       ("proficiencies", "proficiency"), ("languages", "language"), ("features", "feature")):
        if key not in old:
            continue
        before, after = set(old.get(key) or []), set(new.get(key) or [])
        if key == "items":   # ordinary gear only, magic items are reported above
            before -= set(old.get("magic_items") or []); after -= set(new.get("magic_items") or [])
        gained, lost = sorted(after - before), sorted(before - after)
        if gained:
            out.append(f"New {label}(s): " + ", ".join(gained))
        if lost:
            out.append(f"No longer on the sheet ({label}): " + ", ".join(lost))
    if "party" in old and "party" in new:
        for key, label in (("equipped", "equipped from the party inventory"), ("contents", "in their party pouch")):
            before = {x["name"] for x in old["party"].get(key) or []}
            after = {x["name"] for x in new["party"].get(key) or []}
            if after - before:
                out.append(f"Now {label}: " + ", ".join(sorted(after - before)))
            if before - after:
                out.append(f"No longer {label}: " + ", ".join(sorted(before - after)))
    if "backup" in old and "backup" in new:   # v2.81: the rest of the sheet
        ob, nb = old["backup"], new["backup"]
        if ob.get("currency") != nb.get("currency") and "currency" in ob:
            cur = lambda c: "  ".join(f"{(c or {}).get(k, 0)} {k}" for k in ("pp", "gp", "ep", "sp", "cp") if (c or {}).get(k)) or "none"
            out.append(f"Money {cur(ob.get('currency'))} → {cur(nb.get('currency'))}")
        count = lambda b: {it["name"]: it["quantity"] for it in b.get("inventory") or []}
        if "inventory" in ob:
            before, after = count(ob), count(nb)
            for name in sorted(set(before) & set(after)):
                if before[name] != after[name]:
                    out.append(f"{name} {before[name]} → {after[name]}")
        for group in ("traits", "notes", "looks"):
            if group in ob:
                for label in sorted(set(ob.get(group) or {}) | set(nb.get(group) or {})):
                    if (ob.get(group) or {}).get(label) != (nb.get(group) or {}).get(label):
                        out.append(f"{label} changed on the sheet")
        if "racial_traits" in ob and ob.get("racial_traits") != nb.get("racial_traits"):
            out.append("Racial traits changed")
    return out


def one_line(summary):
    return (f"Level {summary['level']} {summary['classes']} · HP {summary['hp_current']}/{summary['hp_max']}"
            + (f" (+{summary['hp_temp']} temp)" if summary.get("hp_temp") else "")
            + f" · AC ≈ {summary['ac_estimate']}"
            + (f" · Passive Perception {summary['passive']['Perception']}" if summary.get("passive") else "")
            + f" · {len(summary['spells'])} spells · {len(summary['magic_items'])} magic items")


def sheet_text(summary):
    """The numbers in a readable block (Character history, and later session notes)."""
    if "skills" not in summary:
        return "(This version was saved before saves and skills were recorded. Refresh to record them.)"
    sc, md = summary.get("scores") or {}, summary.get("modifiers") or {}
    lines = ["Abilities: " + "  ".join(f"{k} {sc[k]} ({_signed(md.get(k, 0))})" for k in STATS.values() if k in sc),
             f"Proficiency bonus {_signed(summary['proficiency_bonus'])} · Initiative {_signed(summary['initiative'])} · Speed {summary.get('speed')} ft",
             "Saving throws: " + "  ".join(f"{k} {_signed(summary['saves'][k]['bonus'])}{'•' if summary['saves'][k]['proficient'] else ''}"
                                          for k in STATS.values() if k in summary["saves"]),
             "Skills: " + "  ".join(f"{k} {_signed(v['bonus'])}{ {'expertise': '••', 'proficient': '•', 'half': '½'}.get(v['level'], '') }"
                                   for k, v in sorted(summary["skills"].items())),
             "Passive: " + "  ".join(f"{k} {summary['passive'][k]}" for k in ("Perception", "Investigation", "Insight") if k in summary["passive"])]
    for s in summary.get("spellcasting") or []:
        lines.append(f"Spellcasting ({s['class']}, {s['ability']}): save DC {s['dc']} · spell attack {_signed(s['attack'])}")
    for w in summary.get("weapons") or []:
        lines.append(f"Attack: {w['name']}{'' if w['equipped'] else ' (not equipped)'} {_signed(w['attack'])} to hit, "
                     f"{w['dice']}{_signed(w['damage_bonus']) if w['damage_bonus'] else ''} {w['damage_type'].lower()}"
                     + ("" if w["proficient"] else " (not proficient)"))
    for x in summary.get("extra_damage") or []:
        lines.append(f"Extra damage: {x['name']} {x['dice']}")
    if summary.get("check_notes"):
        lines.append("Advantage / notes: " + "; ".join(summary["check_notes"]))
    if summary.get("proficiencies"):
        lines.append("Proficiencies: " + ", ".join(summary["proficiencies"]))
    if summary.get("languages"):
        lines.append("Languages: " + ", ".join(summary["languages"]))
    lines.append("(• proficient, •• expertise, ½ half proficiency e.g. Jack of All Trades)")
    return "\n".join(lines)
