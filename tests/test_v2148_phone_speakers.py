"""v2.148: lines given a speaker or a tick from the phone, one or many, who a speaker is, the voices' guesses, and Missed? on a session taken along.
Made-up lines; the page itself was tried in a real browser on a copy of real sessions."""
import json

from tests.test_v2122_phone import app, line, phone, saved, window   # noqa: F401
from tests.test_v2147_waiting_work import ok, op


def test_a_possible_roll_taken_along_says_when_it_was_said(phone):   # noqa: F811
    """The phone lost every one of them: its suggestion stood where the time was."""
    a = line(phone, "e11"); phone.call("line", id="e11", before=a["text"], was=a["speaker"], text="Roll for it. I got a 14 on the check.")
    live, kept = phone.call("possible")["rows"], phone.call("pack_rolls")["poss"]
    assert live and [{k: v for k, v in x.items() if k != "guess"} for x in kept] == live and all(isinstance(x["a"], float) and isinstance(x["guess"], dict) for x in kept)
    for x in kept: assert {k: v for k, v in x["guess"].items() if v not in (None, "", [], {}, False) and k in ("check", "who", "total")}.items() <= phone.call("form", candidate=x["key"])["a"].items()


def test_many_lines_get_a_speaker_or_a_tick_in_one_undo(phone):   # noqa: F811
    phone.call("lines"); was = {k: (v["speaker_id"], v["speaker_confirmed"]) for k, v in saved(phone).items()}; now = lambda: {k: (v["speaker_id"], v["speaker_confirmed"]) for k, v in saved(phone).items()}
    a, b = line(phone, "e9"), line(phone, "e11"); chosen = {a["speaker"]: ["e9"]}; chosen.setdefault(b["speaker"], []).append("e11")
    d = phone.call("many", was=chosen, speaker="S2", reviewed=None); assert not d["left"] and now()["e9"] == ("S2", was["e9"][1]) and now()["e11"][0] == "S2"
    phone.call("undo_text"); assert now() == was
    assert phone.call("many", was=chosen, reviewed=True)["changed"] == 2 and now()["e9"] == (was["e9"][0], True) and now()["e11"][1]
    assert phone.call("many", was={"nobody else": ["e9"], b["speaker"]: ["e11", "gone"]}, speaker="", reviewed=None) == {"changed": 1, "left": ["e9", "gone"], "nobody": 0} and now()["e11"] == ("", False)
    assert phone.call("many", was={"": ["e11"]}, reviewed=True) == {"changed": 0, "left": [], "nobody": 1} and not now()["e11"][1]   # nobody said it: not Reviewed
    phone.call("many", 409, was=chosen, speaker="S99"); phone.call("many", 400, was=chosen); phone.call("many", 400, was=[1], reviewed=True)


def test_many_waited_on_the_phone(phone):   # noqa: F811
    a = line(phone, "e9"); o = op("many", was={a["speaker"]: ["e9"], "S2": ["gone"]}, speaker="S2", reviewed=True); d = ok(phone.call("send", ops=[o]))
    assert d["did"][0]["left"] == ["gone"] and "|left" not in d["ids"] and saved(phone)["e9"]["speaker_id"] == "S2" and phone.call("send", ops=[o])["did"] == d["did"]   # sent twice: told again, done once
    force = ok(phone.call("send", ops=[op("many", force=True, was={"": ["e9"]}, speaker="S1", reviewed=None)])); assert "left" not in force["did"][0] and saved(phone)["e9"]["speaker_id"] == "S1"


def test_one_speakers_lines(phone):   # noqa: F811
    d = phone.call("lines"); mine = phone.call("lines", who="S1"); assert mine["of"] == d["counts"]["S1"] == len(mine["rows"]) and {r["speaker"] for r in mine["rows"]} == {"S1"} and mine["counts"] == d["counts"]
    every = phone.call("lines", who="S1", every=True)["rows"]; assert [r["id"] for r in every] == [r["id"] for r in mine["rows"]] and "text" not in every[0]
    phone.call("many", was={"S1": [every[0]["id"]]}, speaker=""); assert [r["id"] for r in phone.call("lines", who="-")["rows"]] == [every[0]["id"]]


def test_who_the_voice_sounds_like(phone):   # noqa: F811
    assert not phone.call("lines")["matched"] and not any("guess" in r for r in phone.call("lines")["rows"]); ed = phone.w._open_editors[0]; people = {r["id"]: r["name"] for r in phone.call("speakers")["rows"]}
    phone.db.meta_set(f"voice_match|{phone.run}", json.dumps({"e9": [people["S2"], .61], "e11": [people["S1"], .99]})); phone.db.meta_set(f"voice_second|{phone.run}", json.dumps({"e9": [people["S1"], .3]})); ed._voice_cache = None
    d = {r["id"]: r for r in phone.call("lines")["rows"]}; assert d["e9"]["guess"] == [["S2", people["S2"], 61], ["S1", people["S1"], 30]] and "guess" not in d["e11"] and phone.call("pack")["matched"]
    phone.call("line", id="e9", before=d["e9"]["text"], was=d["e9"]["speaker"], speaker="S2", reviewed=True); assert "guess" not in line(phone, "e9")


def test_who_a_speaker_is(phone):   # noqa: F811
    d = phone.call("speakers"); assert sum(r["lines"] for r in d["rows"]) + d["nobody"] == phone.call("lines")["of"] and all(r["hear"] for r in d["rows"] if r["lines"])
    new = phone.call("speaker", id="", values={"player": "Robin Hill", "role": "Guest"}); sid = new["id"]; assert next(r for r in new["rows"] if r["id"] == sid)["role"] == "Guest" and [sid, "Robin Hill"] in phone.call("lines")["speakers"]
    assert "already" in phone.call("speaker", 409, id="", values={"player": "robin hill"})["error"]; phone.call("speaker", 409, id="", values={}); phone.call("speaker", 400, id=sid, values={"role": "King"}); phone.call("speaker", 409, id="S99", values={})
    a = line(phone, "e9"); phone.call("line", id="e9", before=a["text"], was=a["speaker"], speaker=sid); assert line(phone, "e9")["who"] == "Robin Hill"
    phone.call("speaker", id="S1", values={"character": "Mirabel"}); assert phone.call("pack_rolls")["names"]["S1"] == "Mirabel" and next(r for r in phone.call("speakers")["rows"] if r["id"] == "S1")["character"] == "Mirabel"
    phone.w._open_editors[0].flush_autosave(); m = json.loads(phone.db.conn.execute("select speaker_map_json from transcript_runs where id=?", (phone.run,)).fetchone()[0]); assert m[sid]["player"] == "Robin Hill" and m["S1"]["character"] == "Mirabel"
