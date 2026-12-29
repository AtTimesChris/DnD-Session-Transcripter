"""v2.135: players and characters in the main window, who was in which session, a saved character file read back in (made-up data)."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from app import character_files as cf
from app import people as pp
from tests.test_v266_main_window import window   # noqa: F401 (fixture)
from tests.test_v2911_review import app, db   # noqa: F401 (fixtures)
from tests.test_v292_windows import played


def sheet(level=3, ddb_id=77, name="Thorn Ashby"):
    return {"success": True, "data": {"id": ddb_id, "name": name, "dateModified": "2026-02-03T10:00:00Z", "classes": [{"level": level, "definition": {"name": "Rogue"}}],
                                      "feats": [{"definition": {"name": "Lucky"}}]}}


def saved(tmp_path, name="Thorn 2026-03-04.json", **k):
    p = tmp_path / name; p.write_text(json.dumps(sheet(**k)), encoding="utf-8"); return p


def test_a_misspelt_or_missing_character_is_the_one_played_now():
    m = lambda char, role="Player": {"S": {"player": "Sam", "character": char, "role": role}}
    names = lambda *maps, **k: [(x["character"], len(x["sessions"])) for x in played(*maps, **k)]
    assert names(m("Thaila"), m(""), m("Thalia"), {}, m("", "Unknown"), now="Thalia Reed") == [("Thalia Reed", 5)]
    assert names(m("Brakk"), m("Thalia"), now="Thalia Reed") == [("Brakk", 1), ("Thalia Reed", 1)]
    assert names(m("Thalie"), m(""), now="Thalia", other="Thalie") == [("Thalie", 1), ("Thalia", 1)]   # an earlier character with a name alike


def test_players_and_the_dm_are_in_every_session_and_guests_where_named(db):
    people = [dict(player=n, role=r, character="", other_characters="", hidden=False) for n, r in (("Pat", "DM"), ("Samuel", "Player"), ("Kim", "Guest"))]
    sessions, cells = pp.attendance(db, "c", people)
    here = lambda who: [cells[s["id"], who]["here"] for s in sessions]
    assert here("pat") == here("samuel") == [True] * 3 and here("kim") == [False] * 3
    assert [cells[s["id"], "samuel"]["heard"] for s in sessions] == [False, False, True]


def test_a_player_whose_role_was_not_chosen_counts(db):
    with db.conn:
        db.conn.execute("UPDATE transcript_runs SET speaker_map_json=? WHERE id='t0'", (json.dumps({"S0": {"player": "Samuel", "role": "Unknown"}, "S1": {"player": "Rex", "role": "Unknown"}}),))
    got = {p["player"]: p["sessions"] for p in pp.load(db, "c")}
    assert got["Samuel"] == 2 and "Rex" not in got


def test_what_you_set_for_a_session_is_kept_and_reaches_the_roll_finder(db, app):
    from app.session_cast_window import SessionCastWindow
    people = pp.load(db, "c"); w = SessionCastWindow(db, "c", people, ["Thorn", "Brakk"])
    col = next(c for c, p in enumerate(w.people) if p["player"] == "Samuel")
    box = w.table.cellWidget(0, col); box.setCurrentIndex(box.findText("✓ Brakk")); away = w.table.cellWidget(1, col); away.setCurrentIndex(away.findText("Not there")); w.save()
    first, second, third = (s["id"] for s in w.sessions)
    assert db.session_cast("c") == {(first, "samuel"): (True, "Brakk"), (second, "samuel"): (False, "")}   # only what differs
    assert db.player_characters("c", first)["Samuel"] == "Brakk" and db.player_characters("c", third)["Samuel"] == "Thorn" == db.player_characters("c")["Samuel"]
    w = SessionCastWindow(db, "c", people, ["Thorn", "Brakk"]); assert w.table.cellWidget(0, col).currentText() == "✓ Brakk" and w.table.cellWidget(1, col).currentText() == "Not there"
    box = w.table.cellWidget(0, col); box.setCurrentIndex(box.findText("✓ Thorn")); w.save(); assert (first, "samuel") not in db.session_cast("c")
    db.delete_recording(second); assert db.session_cast("c") == {}


def test_a_new_character_leaves_the_sessions_before_alone(db, app, monkeypatch):
    from app.people_window import CHARACTER, PLAYER, PeopleWindow

    def change(to, answer):
        monkeypatch.setattr(QInputDialog, "getItem", lambda _p, _t, _q, options, *a: (options[answer], True) if answer is not None else ("", False))
        w = PeopleWindow(db, "c"); r = next(r for r in range(w.table.rowCount()) if w.table.item(r, PLAYER).text() == "Samuel")
        w.table.cellWidget(r, CHARACTER).setCurrentText(to); w.save()
    change("Brakk", None); assert db.player_characters("c")["Samuel"] == "Thorn"   # Cancel: nothing saved
    change("Brakk", 2)   # from the third session on
    ids = [s["id"] for s in db.sessions_played("c")]
    assert [db.player_characters("c", i)["Samuel"] for i in ids] == ["Thorn", "Thorn", "Brakk"]
    assert next(p for p in pp.load(db, "c") if p["player"] == "Samuel")["other_characters"] == "Thorn"


def test_a_saved_file_is_read_with_its_day(tmp_path):
    f = cf.read(saved(tmp_path)); assert (f["id"], f["name"], f["day"], f["summary"]["level"]) == ("77", "Thorn Ashby", "2026-03-04", 3)
    assert cf.read(saved(tmp_path, "x.json"))["day"] == "2026-02-03" and cf.read(saved(tmp_path, "x 2999-01-01.json"))["day"] == "2026-02-03"
    for text in ("not json", "[]", '{"data": {"name": "No id"}}', '{"name": "x", "id": 5}'):
        (tmp_path / "bad.json").write_text(text, encoding="utf-8")
        with pytest.raises(ValueError):
            cf.read(tmp_path / "bad.json")


def test_an_old_file_never_replaces_a_newer_sheet(db, tmp_path):
    new, old = cf.read(saved(tmp_path, level=5)), cf.read(saved(tmp_path, "Thorn 2026-01-02.json", level=2))
    assert cf.keep(db, "c", new, "Thorn") and cf.keep(db, "c", old, "Thorn") and not cf.keep(db, "c", old, "Thorn")
    assert [(s["summary"]["level"], s["fetched_at"][:10]) for s in db.character_snapshots("c")] == [(5, "2026-03-04"), (2, "2026-01-02")]
    assert pp.sheets(db, "c")["thorn"][0]["level"] == 5 and cf.whose(db, "c", old) == "Thorn"
    other = cf.read(saved(tmp_path, ddb_id=88)); assert cf.other_sheet(db, "c", other, "Thorn").endswith("/77") and not cf.other_sheet(db, "c", old, "Thorn")


def test_the_main_window_lists_the_players_and_takes_a_file(window, app, tmp_path, monkeypatch):
    from app.character_file_dialog import CharacterFileDialog
    w, db, _tmp = window; cid = w.current_campaign_id
    lines = lambda: [w.cast_list.item(i).text() for i in range(w.cast_list.count())]
    assert len(lines()) == 1 and lines()[0].startswith("Nobody yet")
    db.save_people(cid, [dict(player="Pat", role="DM", nicknames=""), dict(player="Sam", role="Player", nicknames="", character="Thorn")]); w.refresh_cast()
    assert lines() == ["Pat · DM", "Sam · Thorn"]
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(saved(tmp_path)), "")); monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)

    def run(dlg):
        assert dlg.who.currentText() == "Thorn Ashby"; dlg.who.setCurrentText("Thorn"); dlg.take(); return True
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: pytest.fail(a[-1]))
    monkeypatch.setattr(CharacterFileDialog, "exec", run); w.import_character_file()
    assert lines() == ["Pat · DM", "Sam · Thorn · level 3"]


def test_campaign_names_keeps_the_whole_sheet_of_such_a_file(db, app, tmp_path, monkeypatch):
    from app.campaign_dictionary import CampaignDictionaryDialog
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(saved(tmp_path)), "")); monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    d = CampaignDictionaryDialog(db, "c"); d.import_sheet(); d.save()
    assert pp.sheets(db, "c")["thorn ashby"][0]["level"] == 3
