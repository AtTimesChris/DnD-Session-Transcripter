"""v2.80: inspiration, experience / levels, time in the game, chance of success, text size. Made-up lines only."""
import pytest

from app.dnd_track import chance, experience, game_time, inspiration, tracking_lines

DM = "s0"
WHO = {"s1": "Mira", "s2": "Tov"}.get


def seg(t, sid, text):
    return {"start": float(t), "end": float(t) + 2, "speaker_id": sid, "text": text}


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_inspiration_given_goes_to_who_answers_and_used_is_the_speaker():
    segs = [seg(10, DM, "That was brilliant, have some inspiration."), seg(13, "s1", "Thank you!"),
            seg(60, "s2", "I'm going to use my inspiration on that."), seg(90, "s2", "I give you Bardic Inspiration."),
            seg(95, DM, "Should we give out inspiration more often?")]
    assert [(c, k) for _t, c, k, _x in inspiration(segs, lambda s: WHO(s) or "", {DM})] == [("Mira", "given"), ("Tov", "used")]


def test_experience_and_levels_only_when_it_happens():
    segs = [seg(1, DM, "You each get 300 experience points."), seg(2, DM, "Okay, you all level up."),
            seg(3, DM, "You are now level four."), seg(4, DM, "You learn it when you level up."),
            seg(5, DM, "These will probably level up next time.")]
    assert [(k, v) for _t, k, v, _x in experience(segs, {DM})] == [("xp", 300), ("level", None), ("level", 4)]


def test_time_in_the_game():
    segs = [seg(10, "s1", "Can we take a long rest here?"), seg(20, DM, "Okay, you take a long rest."),
            seg(30, DM, "The long rest is uneventful."), seg(100, DM, "Three days later you reach the coast."),
            seg(200, DM, "The next morning the fog lifts."), seg(300, "s1", "Ugh, a short rest takes an hour.")]
    assert [w for _t, w, _x in game_time(segs, {DM})] == ["long rest", "3 days later", "the next morning"]


def test_tracking_lines_for_the_note():
    segs = [seg(10, DM, "Have some inspiration."), seg(12, "s1", "Yes!"), seg(20, DM, "You each get 50 XP."),
            seg(30, DM, "Okay, you all level up."), seg(40, DM, "You are now level four.")]
    text = "\n".join(tracking_lines(segs, lambda s: WHO(s) or "", {DM}, lambda t: f"0:00:{int(t):02d}"))
    assert "- 0:00:10 given to Mira" in text and "XP" not in text   # milestone table: XP said aloud is left out
    assert "- 0:00:30 level 4" in text   # one level-up; the level taken from the DM's repeat
    assert tracking_lines([seg(1, "s1", "Hello.")], lambda s: "", {DM}, str) == []


def test_chance_of_success():
    assert chance(15, 5) == pytest.approx(0.55)
    assert chance(15, 5, "adv") == pytest.approx(1 - 0.45 ** 2)
    assert chance(15, 5, "dis") == pytest.approx(0.55 ** 2)
    assert chance(30, 0) == 0.0 and chance(2, 5) == 1.0 and chance("x", 1) is None


def test_odds_shown_for_a_save_with_a_dc_and_a_bonus(app):
    import os, sys
    sys.path.insert(0, os.path.dirname(__file__))
    from test_v261_folders import _dialog
    d = _dialog([(DM, "Robin, make a DC 14 Dexterity saving throw."), ("s1", "12 plus 3, so 15.")])
    x = next(y for y in d.all_rows if y["type"] == "roll" and y["kind"] == "roll")
    assert d._odds(x) == "about 50% (DC 14, +3)"
    d.close()


def test_text_size_bigger_smaller_default(app, tmp_path):
    from app import text_size, window_state
    window_state.configure(str(tmp_path / "ws.ini"))
    base = app.font().pointSizeF()
    big = text_size.step(1)
    assert big > 0 and text_size.current() == round(big)
    assert text_size.step(-1) == big - 1
    assert text_size.step(0) == text_size._system_pt(app) and text_size.current() == 0
    f = app.font(); f.setPointSizeF(base); app.setFont(f)


def test_rolls_after_a_level_up_get_a_sheet_note(app):
    import os, sys
    sys.path.insert(0, os.path.dirname(__file__))
    from test_v261_folders import _dialog
    d = _dialog([(DM, "Okay, you all level up."), (DM, "Robin, make a Dexterity saving throw."), ("s1", "12 plus 3, so 15.")])
    x = next(y for y in d.all_rows if y["type"] == "roll" and y["kind"] == "roll")
    has_sheet = bool((x.get("info") or {}).get("options"))
    assert any("levelled up" in f for f in x["flags"]) == has_sheet   # only rows the sheet is compared with
    d.close()


def test_d20_icon_is_written_with_every_size(app, tmp_path):
    from PIL import Image
    from app import icon
    path = icon.ensure_icon(str(tmp_path))
    assert path.endswith("d20.ico")
    assert {(16, 16), (32, 32), (256, 256)} <= set(Image.open(path).info["sizes"])
    assert icon.APP_ID == "LocalSessionKeeper.App"   # make_shortcut.ps1 stamps the same ID on the shortcut


def test_shortcut_script_uses_the_same_app_id():
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    text = open(os.path.join(root, "make_shortcut.ps1"), encoding="utf-8").read()
    assert "$AppId = 'LocalSessionKeeper.App'" in text


def test_history_is_counted_without_loading_and_indexed(tmp_path):
    import json
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite3"))
    names = {r[0] for r in db.conn.execute("select name from sqlite_master where type='index'")}
    assert {"idx_edit_history_run", "idx_edit_events_run"} <= names
    assert db.transcript_edit_history_count("nope") == 0
    db.close()


def test_stacked_lines_are_flagged_in_pairs():
    from app.dedupe import stacked_ids
    segs = [{"_edit_id": "a", "start": 10.0, "end": 12.0, "text": "That's how we see in the dark"},
            {"_edit_id": "b", "start": 10.0, "end": 12.1, "text": "No more fumbling in the dark"},
            {"_edit_id": "c", "start": 11.0, "end": 13.0, "text": "Real talk-over starts later"}]
    assert stacked_ids(segs) == {"a", "b"}


def test_dm_description_is_narration():
    from app.talk_kind import guess_talk
    assert guess_talk("The fog rolls in over the docks.", is_dm=True) == "narration"
    assert guess_talk("I will not let you pass, traveller.", is_dm=True) == "npc"
    assert guess_talk("Okay.", is_dm=True) == ""


def test_text_size_reaches_windows_already_open(app, tmp_path):
    # v2.82: with a style sheet in the window (as the main window's splitter has), the widgets kept the old size until
    # the next start
    from PySide6.QtWidgets import QPushButton, QSplitter, QVBoxLayout, QWidget
    from app import text_size, window_state
    window_state.configure(str(tmp_path / "ws.ini"))
    base = app.font().pointSizeF()
    w = QWidget(); lay = QVBoxLayout(w); split = QSplitter(); split.setStyleSheet("QSplitter::handle { background: palette(mid); }")
    button = QPushButton("Probe"); split.addWidget(button); lay.addWidget(split); w.show(); app.processEvents()
    try:
        size = text_size.step(2); app.processEvents()
        assert button.font().pointSizeF() == size != base
    finally:
        text_size.step(0); f = app.font(); f.setPointSizeF(base); app.setFont(f); w.close()
