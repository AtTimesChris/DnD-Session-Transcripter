"""v2.147: working on the phone without the PC: what is taken along of the rolls, and the work that waited carried out as if tapped now. A row or line that
was changed on the PC since is left alone and comes back as a question; a list sent twice is done once. Made-up lines. The page's own part was tried in a
real browser."""
import json

from app.phone_rules import put_ids, stamp_of
from tests.test_v2122_phone import LINES, app, line, phone, roll, saved, window   # noqa: F401

n = [0]


def op(name, new="", force=False, **args): n[0] += 1; return {"id": f"op{n[0]}", "name": name, "args": args, "new": new, "force": force}
def words(phone, id, text, **k): a = line(phone, id); return op("line", id=id, before=a["text"], was=a["speaker"], text=text, **k)
def ok(d): assert all(x.get("ok") for x in d["did"]), d; return d


def test_the_copy_has_what_the_edit_window_shows(phone):   # noqa: F811
    p = phone.call("pack_rolls"); live = phone.call("rolls"); strip = lambda r: {k: v for k, v in r.items() if k not in ("mark", "ticks")}
    assert [strip(r) for r in p["rolls"]["rows"]] == live["rows"] and p["rolls"]["progress"] == live["progress"] and p["table"] == phone.call("table")["rows"] and p["stats"] == phone.call("stats")
    full = lambda a: {k: v for k, v in a.items() if v not in (None, "", [], {}, False)}; seen = 0
    for r in p["rolls"]["rows"]:
        if r["key"] not in p["forms"]: continue
        mine, real, all_ = p["forms"][r["key"]], phone.call("form", key=r["key"]), p["form"]; seen += 1
        assert full(mine["a"]) == {k: v for k, v in full(real["a"]).items() if k != "checked"}, r
        assert {k: v for k, v in all_["used"].items() if k not in mine["free"]} == real["used"] and mine["said"] == real["said"] and mine["edit_id"] == real["edit_id"] and mine["again"] == real["again"] and mine["attacks"] == real["attacks"]
        assert set(all_["kinds"]) >= set(real["kinds"]) and all(all_["labels"][f] == v for f, v in real["labels"].items())
    assert seen >= 4 and {x["key"] for x in p["poss"]} == {x["key"] for x in phone.call("possible")["rows"]}
    assert set(p["listed"]["first"]) <= {f"e{i}" for i in range(len(LINES))} and p["names"]["S1"] == "Mira" and p["stamp"] == phone.call("pack")["stamp"]


def test_lines_and_rolls_are_carried_out_and_only_once(phone):   # noqa: F811
    p = phone.call("pack_rolls"); r = roll(p["rolls"], lambda x: x["type"] == "roll" and "12 plus 5, 17" in x["said"]); a = line(phone, "e11")
    ops = [op("line", id="e11", before=a["text"], was="S1", text="We walk on to the new mill.", speaker="S2", reviewed=True), op("new_line", new="new-1", id="e11", before="We walk on to the new mill.", was="S2", where="after", text="It is empty", speaker="S1"),
           op("line", id="new-1", before="It is empty", was="S1", text="It is empty, 14."), op("tick", key=r["key"], on=True, opened=False),
           op("save", new="new-2", a={"check": "Perception", "who": "Mira", "total": 14, "lines": {"roll": "new-1"}, "note_auto": True}, edit_id="new-1"), op("mark", key="new-2", value="pass", reason="", opened=False)]
    before = phone.db.transcript_edit_history_count(phone.run); d = ok(phone.call("send", ops=ops, first=True)); assert len(d["did"]) == len(ops) and phone.db.transcript_edit_history_count(phone.run) > before
    s = saved(phone); new = d["ids"]["new-1"]; assert s["e11"]["text"] == "We walk on to the new mill." and s["e11"]["speaker_id"] == "S2" and s["e11"]["speaker_confirmed"] and s[new]["text"] == "It is empty, 14."
    now = phone.call("rolls"); mine = roll(now, lambda x: x["key"] == d["ids"]["new-2"]); assert mine["who"] == "Mira" and mine["checked"] and mine["can"]["outcome"]["now"] == "pass" and roll(now, lambda x: x["key"] == r["key"])["checked"]
    again = ok(phone.call("send", ops=ops)); assert len(again["did"]) == len(ops) and again["ids"] == d["ids"] and len(saved(phone)) == len(s) and len(phone.call("rolls")["rows"]) == len(now["rows"])   # the connection broke, sent again


def test_a_line_changed_on_the_pc_is_left_until_you_choose(phone):   # noqa: F811
    old = words(phone, "e11", "Mine."); a = line(phone, "e11"); phone.call("line", id="e11", before=a["text"], was="S1", text="The PC's."); other = words(phone, "e9", "Eight, I think.")
    d = phone.call("send", ops=[old, other]); assert "changed on the PC" in d["did"][0]["why"] and d["did"][0]["line"]["text"] == "The PC's." and d["did"][1]["ok"]
    s = saved(phone); assert s["e11"]["text"] == "The PC's." and s["e9"]["text"] == "Eight, I think."
    ok(phone.call("send", ops=[dict(old, force=True)])); assert saved(phone)["e11"]["text"] == "Mine."
    a = line(phone, "e10"); phone.call("delete", id="e10", before=a["text"], was=a["speaker"]); gone = phone.call("send", ops=[op("line", id="e10", before=a["text"], was=a["speaker"], text="x")])["did"][0]; assert gone["gone"] and "gone" in gone["why"]


def test_a_roll_changed_on_the_pc_is_told(phone):   # noqa: F811
    p = phone.call("pack_rolls"); rows = [r for r in p["rolls"]["rows"] if r["type"] == "roll" and r["can"].get("who")]; r, q = rows[0], next(x for x in rows if x["main"] != rows[0]["main"])
    marks = [[x["key"], x["mark"], "row"] for x in p["rolls"]["rows"]]; assert phone.call("check", marks=marks)["bad"] == {}
    phone.call("tick", key=q["key"]); bad = phone.call("check", marks=marks)["bad"]; assert q["key"] not in bad, bad   # a tick there contradicts nothing here
    phone.call("set", key=r["key"], field="who", value="Tov" if r["who"] != "Tov" else "Mira"); bad = phone.call("check", marks=[*marks, ["no|such|row", "x", "row"]])["bad"]
    assert bad["no|such|row"] is None and bad[r["key"]]["who"] != r["who"] and q["key"] not in bad


def test_an_edited_roll_keeps_what_was_not_changed(phone):   # noqa: F811
    p = phone.call("pack_rolls"); r = roll(p["rolls"], lambda x: x["type"] == "roll" and x["edit_id"] == "e10"); was = phone.call("form", key=r["key"])["a"]
    d = ok(phone.call("send", ops=[op("save", key=r["key"], edit_id="", candidate="", how="", under="", a={"cause": "Fireball", "total": 18, "note_auto": True}), op("set", key=r["key"], field="who", value="Mira")]))
    now = phone.call("form", key=d["ids"].get(r["key"], r["key"]))["a"]; assert now["cause"] == "Fireball" and now["total"] == 18 and now["who"] == "Mira" and now["check"] == was["check"] and now.get("damage") == was.get("damage") and "Fireball" in now["note"]


def test_what_cannot_be_done_does_not_stop_the_rest(phone):   # noqa: F811
    a = line(phone, "e9"); ops = [op("tick", key="no|such|row", on=True), op("set", key="", field="who", value="x"), op("dismiss", key="gone already"), words(phone, "e9", "Eight."), op("line", id="e9", before=a["text"], was=a["speaker"], text="{Nobody Known} Hm | Ha"), words(phone, "e8", "Everyone, a save.")]
    did = phone.call("send", ops=ops)["did"]; assert [bool(x.get("ok")) for x in did] == [False, False, True, True, False, True], did
    for wrong in ([{"id": "1", "name": "rolls", "args": {}}], [{"id": "", "name": "tick", "args": {}}], "x"): phone.call("send", 400, ops=wrong)


def test_the_stamp_follows_the_rolls_too(phone):   # noqa: F811
    p = phone.call("pack_rolls"); r = next(x for x in p["rolls"]["rows"] if x["type"] == "roll"); phone.call("tick", key=r["key"]); assert phone.call("pack")["stamp"] != p["stamp"]
    assert stamp_of([(0, 1, "a", "b", 1)]) == stamp_of([(0, 1, "a", "b", 1)], ()) != stamp_of([(0, 1, "a", "b", 1)], [(("k", "f"), "v")])


def test_the_phones_own_names_become_the_real_ones():
    ids = {"new-1": "abc", "k": "k2", "k2": "k3", "x": "y", "y": "x"}
    assert put_ids({"a": ["new-1", {"b": "new-1 b"}], "key": "k", "n": 3}, ids) == {"a": ["abc", {"b": "new-1 b"}], "key": "k3", "n": 3} and put_ids("x", ids) in ("x", "y")
