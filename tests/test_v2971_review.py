"""v2.97.1: what a reviewer found in v2.96 and v2.97, one test each: Check session never says "good enough" too early (made-up session)."""
import json

from app import ddb_log as d
from app import session_check as sc
from tests.test_v290_other_readings import ed   # noqa: F401 (fixture)
from tests.test_v296_check_session import BUSY

REST = {"voices_known": True, "missed_known": True, "rolls_known": True, "rolls_all": 3, "points_known": True, "good": {"names": None}}
step = lambda c, key: next(x for x in sc.steps(c) if x["key"] == key)


def test_a_few_lines_listened_to_are_not_the_whole_session():
    c = dict(REST, listened=245, unread=3500, words=0); s = step(c, "words")
    assert s["state"] == "start" and "245 lines" in s["text"] and "3500 are still to do" in s["text"] and s["button"] == "🔊 Start" and "1 of 6 steps left" in sc.summary(sc.steps(c))
    assert step(dict(c, words=6), "words")["state"] == "todo"
    assert step(dict(c, listened=3500, unread=15), "words")["state"] == "done"   # a few that cannot be told do not keep it open


def test_lines_with_another_voice_or_never_compared_keep_who_speaks_open():
    s = step(dict(REST, voices_other=12, voices_new=3), "voices")
    assert s["state"] == "start" and "12 lines have the voice of somebody else" in s["text"] and "3 lines were never compared" in s["text"] and s["button"] == "Match voices…"
    s = step(dict(REST, voices=5, voices_new=3), "voices"); assert s["state"] == "todo" and s["left"] == 5 and "3 lines were never compared" in s["text"]


def test_good_enough_holds_for_what_was_there():
    c = lambda left, good: step(dict(BUSY, voices=left, good=good), "voices")
    assert c(50, {"voices": 50})["good"] and c(54, {"voices": 50})["good"] and not c(90, {"voices": 50})["good"] and "good enough at 50" in c(90, {"voices": 50})["text"]
    assert step(dict(FRESH := {"unread": 9}, good={"voices": None}), "voices")["good"] and not c(50, {"voices": None})["good"] and c(0, {"voices": None})["state"] == "done"
    assert step(dict(BUSY, good=["names"]), "names")["good"]   # as v2.96 kept it


def test_the_editor_counts_them_and_the_list_is_made_again(ed):   # noqa: F811
    ids = [ed._row_edit_id(r) for r in range(40)]; ed._voice_cache = {i: ["Pat", 0.95] for i in ids[:30]}; ed._voice_cache[ids[12]] = ["Robin", 0.97]; ed._voice_cache[ids[13]] = ["Robin", 0.5]; ed._set_row_text(13, "Line 13 is fine"); ed._set_row_text(20, "Line 20 is wrong")
    c = ed._check_counts(); assert (c["voices"], c["voices_other"], c["voices_new"]) == (1, 1, 10)
    ed._check_go("voices", False); shown = lambda: [r for r in range(40) if not ed.table.isRowHidden(r)]; assert shown() == [13]
    ed._voice_cache[ids[20]] = ["Robin", 0.4]; ed._check_go("voices", False); assert shown() == [13, 20]   # the same list chosen again


def test_an_open_roll_finder_gives_its_own_figures(ed):   # noqa: F811
    from app.session_list import ROLL_PROGRESS_KEY
    ed.name_db.meta_set(ROLL_PROGRESS_KEY.format("probe"), json.dumps({"pct": 50, "done": 3, "rows": 8}))
    class Finder:
        _progress_figures = (70, 6, 9)
        def isVisible(self): return True
        def close(self): pass
        def editor_line_changed(self, *_): pass
    ed._roll_finder = Finder(); c = ed._check_counts(); assert (c["rolls"], c["rolls_all"]) == (3, 9)
    ed._roll_finder = None; c = ed._check_counts(); assert (c["rolls"], c["rolls_all"]) == (5, 8)


def test_a_half_typed_time_is_told(ed, monkeypatch):   # noqa: F811
    w = ed.check_session(); monkeypatch.setattr(w, "count", lambda: float("0:0")); w.refresh(); assert "time that cannot be read" in w.head.text()


def test_another_roll_with_the_same_number_does_not_hide_one_that_is_missing():
    r = {"id": "a", "t": 100.0, "at": 100.0, "total": 8, "natural": 5, "who": "Mira", "type": "check", "action": "Stealth", "name": "Mira", "kind": "", "dice": ""}
    state = lambda **row: d.compare([r], [(102.0, 8)], [dict({"t": 150.0, "total": 8}, **row)])[0]["state"]
    assert state(kind="damage", who="Borin") == "said" and state(kind="damage", who="Mira") == "said" and state(kind="save", who="Borin") == "said"
    assert state(kind="save", who="Mira") == "listed" and state(kind="check", who="Borin") == "listed" and state(kind="", who="") == "listed"
