"""v2.96: Check session: the steps, what is left in each, and the way there (made-up session)."""
import json

from PySide6.QtWidgets import QPushButton

from app import session_check as sc
from tests.test_v290_other_readings import ed   # noqa: F401 (fixture)

FRESH = {"unread": 300}
BUSY = {"voices_known": True, "voices": 50, "missed_known": True, "missed": 0, "listened": 10, "unread": 5, "words": 3, "rolls_known": True, "rolls": 4, "rolls_all": 9, "points_known": True, "points": 6}


def test_a_new_session_says_what_to_start():
    s = {x["key"]: x for x in sc.steps(FRESH)}
    assert list(s) == ["voices", "missed", "words", "names", "rolls", "points"] and {x["state"] for x in s.values()} == {"start"}
    assert s["voices"]["button"] == "Match voices…" and "300 lines" in s["words"]["text"] and "6 of 6 steps left" in sc.summary(list(s.values()))


def test_what_is_left_and_about_how_long():
    s = {x["key"]: x for x in sc.steps(BUSY)}
    assert (s["voices"]["left"], s["voices"]["minutes"], s["voices"]["state"]) == (50, 5, "todo") and s["missed"]["state"] == "done"
    assert "3 lines" in s["words"]["text"] and "5 lines were not listened to again" in s["words"]["text"] and "4 of 9 rows" in s["rolls"]["text"]
    assert "5 of 6 steps left" in sc.summary(list(s.values()))


def test_good_enough_is_your_word():
    everything = {"voices": 50, "words": 3, "names": None, "rolls": 4, "points": 6}   # v2.97.1: with how much was left then
    assert sc.summary(sc.steps(dict(BUSY, good=everything))).startswith("This session is good enough") and "1 of 6" in sc.summary(sc.steps(dict(BUSY, good={k: v for k, v in everything.items() if k != "voices"})))
    done = sc.steps({"voices_known": True, "missed_known": True, "rolls_known": True, "rolls_all": 3, "points_known": True, "good": ["names"]})
    assert all(x["state"] == "done" for x in done) and sc.summary(done).startswith("This session is good enough")   # nothing to listen to: every line was corrected


def test_the_window_counts_goes_there_and_remembers(ed, monkeypatch):   # noqa: F811
    ids = [ed._row_edit_id(r) for r in range(40)]; db = ed.name_db
    ed.readings.kept = {ids[n]: {"text": f"Line {n} is wrong", "r": [[9.0, f"Line {n} is 17"]]} for n in (5, 10)}
    ed._voice_cache = {ids[20]: ["Pat", 0.4], ids[21]: ["Pat", 0.99], ids[0]: ["Pat", 0.1]}   # line 0 is Reviewed
    db.meta_set("missed_speech|probe", "[]")
    from app.session_list import ROLL_PROGRESS_KEY
    db.meta_set(ROLL_PROGRESS_KEY.format("probe"), json.dumps({"pct": 50, "done": 3, "rows": 8}))
    c = ed._check_counts(); assert (c["voices"], c["missed_known"], c["words"], c["unread"], c["rolls"], c["rolls_all"], c["points_known"]) == (1, True, 2, 38, 5, 8, False)
    went = []; monkeypatch.setattr(ed, "roll_finder", lambda: went.append("rolls")); monkeypatch.setattr(ed, "match_voices", lambda: went.append("match"))
    w = ed.check_session(); assert ed.check_session() is w and len(w.rows) == 6
    w.press("rolls"); assert went == ["rolls"]
    w.press("words"); assert ed.speaker_filter.currentData() == "readings_key" and [r for r in range(40) if not ed.table.isRowHidden(r)] == [5, 10]
    w.press("voices"); assert ed.speaker_filter.currentData() == "voice_key" and went == ["rolls"]
    w.rows["voices"][4].setChecked(True); w.refresh(); assert w.rows["voices"][0].text() == "✓" and json.loads(db.meta_get("session_check|probe")) == {"voices": 1}
    ed._voice_cache = {}; db.meta_set("session_check|probe", "[]"); w.refresh(); w.press("voices"); assert went[-1] == "match"
    ed.close_btn.click(); assert not w.isVisible()


def test_the_button_is_in_the_check_group(ed):   # noqa: F811
    ed.resize(1450, 900); __import__("PySide6.QtWidgets").QtWidgets.QApplication.processEvents()   # v2.136: in a small window it is behind Tools
    assert "✔ Check session" in [b.text() for b in ed.findChildren(QPushButton)] and ed.check_btn.isVisibleTo(ed)


def test_of_the_unsure_voices_the_ones_that_matter(ed):   # noqa: F811
    """v2.98: a sentence, a number, or a roll or a point rests on the line."""
    ids = [ed._row_edit_id(r) for r in range(40)]; db = ed.name_db; ed._voice_cache = {i: ["Pat", 0.5] for i in ids[10:16]}
    for r, t in ((10, "Yeah."), (11, "I think we should go over there now"), (12, "Okay 17"), (13, "Right then"), (14, "Yes"), (15, "Hm")): ed._set_row_text(r, t)
    db.save_roll_log("probe", [{"kind": "roll", "start": 39.0}])   # line 13
    db.change_session_points("r", add=[{"start": 42.0, "end": 44.0, "kind": "event", "who": "", "text": "x", "state": "kept", "source": "you", "lines": [ids[14]]}])
    assert ed._voice_key_rows() == {ids[11], ids[12], ids[13], ids[14]}
    c = ed._check_counts(); assert (c["voices"], c["voices_small"]) == (4, 6)
    s = sc.steps(c)[0]; assert "4 lines" in s["text"] and "The 2 other unsure lines" in s["text"]
    ed._check_go("voices", False); assert ed.speaker_filter.currentData() == "voice_key" and [r for r in range(40) if not ed.table.isRowHidden(r)] == [11, 12, 13, 14]
    assert sc.steps({"voices_known": True, "voices_small": 9})[0]["state"] == "done"
