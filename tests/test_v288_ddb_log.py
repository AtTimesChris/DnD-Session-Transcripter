"""v2.88: the D&D Beyond game log as a reference (made-up messages; nothing is ever asked of D&D Beyond here)."""
import base64
import json
import random
import urllib.error

import pytest

from app import ddb_log as d

TOKEN = "x." + base64.urlsafe_b64encode(json.dumps({"http://schemas/claims/nameidentifier": "77"}).encode()).decode().rstrip("=") + ".y"


def message(n, at=1_784_681_529_261, total=19, values=(14, 6), kind="to hit", action="Longsword", die="d20", constant=5):
    return {"id": f"m{n}", "dateTime": str(at), "userId": "5", "entityId": "111", "eventType": "dice/roll/fulfilled",
            "data": {"action": action, "rollId": f"r{n}", "context": {"entityId": "111", "name": "Example Hero"},
                     "rolls": [{"rollType": kind, "rollKind": "advantage", "diceNotation": {"constant": constant, "set": [{"count": len(values), "dieType": die}]},
                                "result": {"constant": constant, "values": list(values), "total": total}}]}}


def test_a_message_becomes_a_roll():
    r = d.rolls_of(message(1))[0]
    assert (r["total"], r["natural"], r["dice"], r["character"], round(r["at"])) == (19, 14, "2d20+5", "111", 1784681529)
    assert d.told(r) == "Example Hero: Longsword (to hit), advantage, 2d20+5 = 19" and d.label_of(r) == "Attack roll"
    assert d.rolls_of({"eventType": "dice/roll/pending", "data": {}}) == [] and d.rolls_of(None) == [] and d.rolls_of({"eventType": d.ROLLED, "data": {"rolls": [None, {}]}}) == []
    from app.manual_roll import type_names
    labels = type_names()
    assert d.label_of({"type": "check", "action": "Perception"}, labels) == "Perception check"
    assert "save" in d.label_of({"type": "save", "action": "Dexterity"}, labels).lower() and d.label_of({"type": "fire", "natural": None}) == "Damage"


def test_the_log_is_read_page_by_page_and_stops_at_what_is_known():
    asked = []

    def get(url, token):
        asked.append(url); n = len(asked)
        return {"data": [message(n * 10 + k) for k in range(2)], "lastKey": {"dateTime_eventType_userId": f"key {n}"} if n < 3 else None}
    got = d.fetch(9, lambda: TOKEN, get=get, wait=lambda s: None)
    assert len(got["rolls"]) == 6 and got["ended"] == "end" and "gameId=9&userId=77" in asked[0] and asked[1].endswith("lastEvaluatedKey=key%201")
    asked.clear()
    assert d.fetch(9, lambda: TOKEN, known={"r10|0", "r11|0"}, get=get, wait=lambda s: None)["ended"] == "known" and len(asked) == 1

    def refused(url, token):
        raise urllib.error.HTTPError(url, 403, "no", {}, None)
    for bad in (refused, lambda u, t: {"what": 1}):
        with pytest.raises(RuntimeError):
            d.fetch(9, lambda: TOKEN, get=bad, wait=lambda s: None)
    with pytest.raises(RuntimeError):
        d.fetch(9, lambda: "not a token", get=get)


def session():
    rnd = random.Random(3)
    lines = [{"_edit_id": f"e{k}", "start": k * 20.0, "end": k * 20.0 + 4, "speaker_id": "A", "text": f"I got {rnd.randint(1, 30)} there."} for k in range(500)]
    return lines, d.spoken(lines)


def test_the_place_in_the_session_is_found_and_only_said_rolls_are_offered():
    lines, said = session(); start = 1.7e9
    real = [dict(d.rolls_of(message(k))[0], id=f"x{k}", at=start + said[k * 30][0] - 5, total=said[k * 30][1], natural=None) for k in range(14)]
    tries = [dict(real[0], id=f"t{k}", at=start + 300 + k * 700, total=77) for k in range(8)]
    where = d.place(real + tries, said, 10_000)
    assert where and abs(where["start"] - start) < 25 and where["matched"] >= 12
    inside = d.in_session(real + tries + [dict(real[0], id="other day", at=start + 90_000)], where["start"], 10_000)
    t, n = said[0]
    done = d.compare(inside, said, [{"t": t, "total": n}])
    states = {r["id"]: r["state"] for r in done}
    assert states["x0"] == "listed" and all(states[f"t{k}"] == "not said" for k in range(8)) and "other day" not in states
    offered = d.candidates(done, lines, who=lambda r: "Hero")
    assert {c["key"] for c in offered} == {f"ddb|x{k}" for k in range(1, 14)} and offered[0]["who"] == "Hero" and offered[0]["probably"] == "Attack roll"
    assert not d.candidates(done, lines, dismissed={c["key"] for c in offered})
    assert d.place(tries, said, 10_000) is None and d.place(real[:3], said, 10_000) is None and d.place([], said, 10_000) is None


def test_kept_rolls_are_stored_once(tmp_path):
    from app.database import Database
    db = Database(tmp_path / "db.sqlite3"); r = d.rolls_of(message(1))
    assert db.save_ddb_rolls("c", r) == 1 and db.save_ddb_rolls("c", r) == 0 and db.ddb_rolls("c") == r and db.ddb_rolls("other") == []
    assert db.ddb_campaign("c") is None
    db.close()
