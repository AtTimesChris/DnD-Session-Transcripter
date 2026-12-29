"""v2.131: the phone's roll form and initiative table are those of the PC. Made-up names only."""
from test_v2122_phone import app, phone, roll, window   # noqa: F401  (fixtures)


def test_a_roll_made_again_is_kept_whole(phone):   # noqa: F811
    d = phone.call("rolls"); key = roll(d, lambda r: r["type"] == "roll" and r["title"].startswith("Stealth"))["key"]; f = phone.call("form", key=key)
    assert f["a"]["note_auto"]   # ticked until a note of your own is there
    fam = f["families"]["Stealth check"]; assert "dc" in f["less"]["more"][fam] and f["less"]["again"][fam][0] == "Lucky" and "Guidance" in f["less"]["adds"][fam]
    a = dict(f["a"], target="the guard", rerolls=[{"total": "", "nat": "", "was": "bad", "line": "e2"}, {}], again={"how": "Lucky", "line": ""}, added_to={"what": "Guidance", "amount": "3"}, why="late, but allowed", note_auto=True, again_on=True)
    said = phone.call("say", a=a)["note"]; assert "the first roll was not heard, but bad: rolled again with Lucky" in said and "Guidance +3" in said
    d = phone.call("save", key=key, a=a); at = roll(d, lambda r: r["key"] == d["at"]); assert at["own"]
    b = phone.call("form", key=at["key"])["a"]
    assert b["rerolls"] == [{"total": None, "nat": None, "line": "e2", "was": "bad"}] and b["again"] == {"how": "Lucky"} and b["added_to"] == {"what": "Guidance", "amount": 3} and b["target"] == "the guard" and b["note"].startswith(said) and b["why"] == "late, but allowed"
    d = phone.call("save", key=at["key"], a=dict(b, rerolls=[], again={}, note="mine", note_auto=False)); b = phone.call("form", key=d["at"])["a"]
    assert "rerolls" not in b and b["note"] == "mine" and not b["note_auto"]
    phone.call("save", want=400, key=at["key"], a={"rerolls": "x"}); phone.call("save", want=409, key=at["key"], a={"rerolls": [{"total": "many"}]})


def test_the_initiative_table(phone):   # noqa: F811
    t = phone.call("initiative", edit_id="e9"); assert [r["name"] for r in t["rows"]] == ["Mira", "Tov"] and t["heard"]
    h = t["heard"][0]; rows = [dict(t["rows"][0], total=h["number"], line=h["id"]), dict(t["rows"][1], total="17"), {"name": "Crow", "total": 12, "npc": True, "line": ""}]
    had = phone.db.roll_overrides(phone.run); d = phone.call("save_initiative", edit_id="e9", rows=rows)
    head = roll(d, lambda r: r["title"] == "Initiative" and r["kids"]); assert all(n in head["who"] for n in (f"Mira {h['number']}", "Tov 17", "Crow 12")) and head["turn"] == head["key"]
    t = phone.call("initiative", key=head["key"]); assert {(r["name"], r["total"], r["npc"]) for r in t["rows"]} == {("Mira", h["number"], False), ("Tov", 17, False), ("Crow", 12, True)}
    phone.call("undo_roll"); assert phone.db.roll_overrides(phone.run) == had
    phone.call("save_initiative", want=409, edit_id="e9", rows=[{"name": "Mira", "total": "99"}]); phone.call("initiative", want=409, edit_id="gone")
