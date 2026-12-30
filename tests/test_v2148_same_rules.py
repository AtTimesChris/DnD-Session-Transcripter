"""v2.148: the phone's small copies of the program's rules (phone_same) give what the program gives, on many made-up rolls and lines."""
import json
import random

import pytest
from PySide6.QtQml import QJSEngine

from app import manual_roll as M
from app.markup_split import initials_lookup, parse_markup, resolve_with_codes
from app.phone_same import RULES
from app.roll_finder import combat_log, contributions, session_stats, ticked_of
from app.roll_form import resists
from app.roll_table import behind, table
from tests.test_v2122_phone import app   # noqa: F401

KINDS = [*M.type_names([]), "Passive Perception", "Something else"]
FORM = {"families": {k: M.family(M.manual_check(k)) for k in KINDS}, "checks": {k: M.manual_check(k)[0] for k in KINDS}, "tries": M.TRIES}


@pytest.fixture(scope="module")
def js(app):   # noqa: F811
    e = QJSEngine(); r = e.evaluate(RULES); assert not r.isError(), r.toString()

    def call(name, *args):
        r = e.evaluate(f"JSON.stringify({name}({','.join(json.dumps(a) for a in args)}))"); assert not r.isError(), r.toString()
        return json.loads(r.toString()) if r.isString() else None
    return call


def some(r, *of): return r.choice([None, None, *of])


def test_the_note_is_written_the_same(js):
    r = random.Random(7); seen = set()
    for n in range(900):
        a = {"check": KINDS[n % len(KINDS)], "who": some(r, "Mira", "Tov"), "target": some(r, "Grey wolf", "Grik"), "total": some(r, 3, 12, 25, 0), "nat": some(r, 1, 20), "damage": some(r, 7, 24, 0), "outcome": some(r, "pass", "fail"), "effect": some(r, "killed", "down", "died"),
             "crit": some(r, True), "adv": some(r, "adv", "dis", "both"), "other_die": some(r, 4), "used": some(r, "Rapier"), "damage_type": some(r, "Fire"), "taken_as": some(r, "half", "double", "none"), "extra_from": some(r, "Sneak Attack"), "extra_damage": some(r, 9), "ac": some(r, 15),
             "shield": some(r, True), "cover": some(r, "Half"), "while_down": some(r, True), "temp": some(r, True), "dice": some(r, 2), "die": some(r, 12), "found": some(r, "a gem"), "dc": some(r, 14), "cause": some(r, "Fireball"), "half": some(r, True), "after": some(r, "Prone"),
             "against": some(r, [{"total": 11, "by": "Guard", "adv": "dis"}], [{"total": 18}]), "added_to": some(r, {"what": "Bless", "amount": 3}, {"amount": -2}), "rerolls": some(r, [{"total": 2, "was": "bad"}], [{"nat": 1}, {"was": "good"}]), "again": some(r, {"how": "Lucky"}, {"how": "The DM asked for it again"}),
             "order": some(r, [{"name": "A", "total": 3}, {"name": "B", "total": 9}])}
        a = {k: v for k, v in a.items() if v is not None}; want = M.compose_note(a); seen.add(want)
        assert js("noteOf", FORM, {k: str(v) if type(v) is int else v for k, v in a.items()}) == want, a   # the page's boxes hold words
        assert js("outcomeOf", FORM, a) == M.outcome_from_numbers(a) and js("takenOf", FORM, a) == M.damage_taken(a), a
    assert len(seen) > 700


def rows(r, n):
    out = []
    for i in range(n):
        kind = r.choice(["roll"] * 6 + ["damage", "damage_repeat", "taken", "dm_attack", "dm_attack_repeat", "dm_damage", "cancelled", "ignored", "reroll", "healing", "roll_repeat", "against"])
        x = {"key": f"k{i}", "start": r.randrange(0, 900) / 2, "kind": kind, "check": r.choice(["Stealth check", "Initiative", "Attack roll"]), "check_kind": r.choice(["skill", "attack", "spell_attack", "damage"]), "role": some(r, "DM", "Player"), "character": some(r, "Mira", "Tov"), "player": some(r, "Pat"),
             "target": some(r, "Mira"), "vs": some(r, "Wolf", "Grik"), "outcome": some(r, "pass", "fail"), "outcome_source": some(r, "you", "guessed"), "nat": some(r, 1, 20, 7), "nat_dice": some(r, 1, 2), "total": some(r, 12, 5), "die": some(r, 9), "damage": some(r, 7, 12) if kind != "roll" else None, "amount": some(r, 7),
             "adv": some(r, "adv", "dis"), "effect": some(r, "killed", "down", "died"), "checked": some(r, True), "twice": some(r, True), "no_one": some(r, True), "contest": some(r, True), "estimated": some(r, True), "reason": some(r, "a joke"), "text": "Said."}
        out.append({k: v for k, v in x.items() if v is not None})
    return out


def test_the_table_and_the_stats_add_up_the_same(js):
    r = random.Random(3)
    for _ in range(25):
        log = rows(r, 60)
        for x in log: assert js("addsUp", x) == [list(c) for c in contributions(x)], x
        assert [{k: v for k, v in t.items() if k != "time"} for t in js("tableOf", log)] == table(log)
        got, fights, ticks = js("statsOf", log, {"people": [["DM", "The DM"]], "views": 1}), combat_log(log), ticked_of(log)
        assert got["numbers"] == {w: {k: n for k, n in s.items() if n} for w, s in session_stats(log).items()} and got["behind"] == behind(log) and got["ticked"] == list(ticks[None]) and got["views"] == 1
        assert {p[0]: tuple(p[2:]) for p in got["people"]} == {k: v for k, v in ticks.items() if k} and ["DM", "The DM"] in [p[:2] for p in got["people"]]
        assert [k[1] for k in got["kills"]] == [f"{x['killer']} killed {x['target']}" for x in fights["kills"]] and sorted(got["dealt"]) == sorted([a, b, n] for (a, b), n in fights["damage_by_target"].items())
        assert [k[1] for k in got["falls"]] == [f"{x['who']} {'died' if x['what'] == 'died' else 'went down'} ({x['cause']})" for x in fights["falls"]]


def test_names_and_bars_are_read_the_same(js):
    people = [{"sid": "S0", "player": "Robin", "role": "DM", "lines": 9}, {"sid": "S1", "player": "Pat", "nicknames": ["Patch"], "character": "Mira Dell", "lines": 5}, {"sid": "S2", "player": "Sam", "character": "Tov", "lines": 3}, {"sid": "S3", "player": "Sol", "character": "", "lines": 1}]
    lookup = {"pat": "S1", "mira": "S1", "tov": "S2", "dm": "S0"}; codes = initials_lookup(people); flat = {c: next(iter(set(f.values()))) if len(set(f.values())) == 1 else "" for c, f in codes.items()}
    for text in ("Nothing here.", "{Pat} Okay!", "{tov}  Okay , yes | {MIRA} Yay! |  and on", " | |", "a|b", "{DM} One | {S} two", "{P} x | {Nobody Known} y", "{} hm | {T} z", "He said {Pat} twice", "{ pat } go |{md} no"):
        parts = parse_markup(text); got = js("markupOf", text); assert (got is None) == (parts is None) and [[a or "", b] for a, b in parts or []] == (got or []), text
        if parts:
            sids, unknown, many = resolve_with_codes(parts, lookup, codes); w = js("whoIn", {"said_as": lookup, "codes": flat}, got)
            assert w["sids"] == [None if isinstance(s, tuple) else s for s in sids] and w["unknown"] == unknown and {m.casefold() for m in w["many"]} == set(many), text


def test_a_creature_is_told_the_same(js):
    c = {"resists": ["Cold", "Fire"], "vulnerable": [], "immune": ["Poison"], "book": "Beasts"}
    for name, kind in (("Grey Wolf", ""), ("Grey Wolf", "fire"), (" Grey Wolf ", "Poison"), ("Grey Wolf", "Acid"), ("Nobody", "")):
        assert js("resistsOf", {"grey wolf": c}, name, kind) == resists(c if "Wolf" in name else None, name, kind)
