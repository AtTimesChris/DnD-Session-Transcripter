"""v2.93: rolls in your list with the same person, kind and total show where the D&D Beyond log belongs (made-up rolls)."""
import json

from app import ddb_log as d
from tests.test_v2911_review import app, db   # noqa: F401 (fixtures)


def roll(i, at, total, kind="check", who="Ann", action="", natural=None, adv=""):
    return {"id": i, "at": at, "total": total, "natural": natural, "type": kind, "kind": adv, "who": who, "action": action, "name": who, "dice": "1d20"}


LIST = [{"t": 1000.0, "total": 17, "die": None, "kind": "initiative", "who": "Ann"}, {"t": 1004.0, "total": 9, "die": None, "kind": "initiative", "who": "Bo"},
        {"t": 5000.0, "total": 17, "die": None, "kind": "damage", "who": "Bo"}]
SAID = sorted([(1000.0, 17), (1004.0, 9), (2500.0, 14), (5000.0, 17)] + [(100.0 * k, 5) for k in range(1, 90)])   # in time order, as spoken() gives them


def test_two_initiatives_are_enough():
    start = 1.7e9; log = [roll("a", start + 996, 17, action="Initiative"), roll("b", start + 1001, 9, who="Bo", action="Initiative"), roll("c", start + 2496, 14)]
    assert d.place(log, SAID, 9000) is None                       # three numbers alone say too little
    where = d.place(log, SAID, 9000, LIST)
    assert where and abs(where["start"] - start) < 10 and where["sure"] == 2
    states = {r["id"]: r["state"] for r in d.compare(d.in_session(log, where["start"], 9000), SAID, LIST)}
    assert states == {"a": "listed", "b": "listed", "c": "said"}


def test_another_person_or_kind_is_no_anchor():
    start = 1.7e9
    assert d.place([roll("a", start + 996, 17, who="Bo", action="Initiative"), roll("b", start + 1001, 9, who="Ann", action="Initiative")], SAID, 9000, LIST) is None
    assert d.place([roll("a", start + 996, 17, "damage"), roll("b", start + 1001, 9, "damage", "Bo")], SAID, 9000, LIST) is None
    one = d.compare([dict(roll("x", 0, 17, "damage", "Bo"), t=5001.0)], [], [{"t": 5000.0, "total": 17, "kind": "attack", "who": "Bo"}, {"t": 5030.0, "total": 17, "kind": "damage", "who": "Bo"}])
    assert one[0]["state"] == "listed" and one[0]["said_at"] == 5030.0   # the damage, though the attack is nearer


def test_add_roll_gets_the_weapon_and_advantage():
    lines = [{"_edit_id": "e", "start": 10.0, "end": 12.0, "text": "That's 25.", "speaker_id": "S"}]
    r = dict(roll("x", 0, 25, "to hit", "Ann", "Longsword", 20, "advantage"), t=11.0)
    c = d.candidates(d.compare([r], [(11.0, 25)], []), lines)[0]
    assert (c["who"], c["used"], c["adv"], c["nat"], c["probably"]) == ("Ann", "Longsword", "adv", 20, "Attack roll")
    c = d.candidates(d.compare([dict(r, type="check", action="Perception", natural=22, kind="")], [(11.0, 25)], []), lines)[0]
    assert (c["used"], c["adv"], c["nat"]) == ("", "", None)


def test_the_name_from_campaign_names_is_the_one_used(db):
    payload = {"data": {"campaign": {"id": 9, "dmUserId": 5, "characters": [{"characterId": 111, "characterName": "Paladin Joe"}]}}}
    db.save_character_snapshot("c", "111", "https://www.dndbeyond.com/characters/111", {"name": "Paladin Joe"}, payload)
    assert db.ddb_campaign("c")[:2] == (9, {"111": "Paladin Joe"})
    need = {r[1]: "" for r in db.conn.execute("PRAGMA table_info(campaign_dictionary)") if r[3] and r[4] is None}
    row = {**need, "id": "n", "campaign_id": "c", "canonical_name": "Thorn", "category": "Character", "source_url": "https://www.dndbeyond.com/characters/111"}
    with db.conn:
        db.conn.execute(f"INSERT INTO campaign_dictionary({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
    assert db.ddb_campaign("c") == (9, {"111": "Thorn"}, "5")
