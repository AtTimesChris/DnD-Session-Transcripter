"""v2.89: the people of a campaign in one list, offered in the editor; titled groups of buttons (made-up people)."""
import json

import pytest

from app import people as pp


@pytest.fixture()
def db(tmp_path):
    from app.database import Database
    db = Database(tmp_path / "db.sqlite3")
    with db.conn:
        db.conn.execute("INSERT INTO campaigns(id,name,created_at,updated_at) VALUES('c','Test','2026','2026')")
        db.conn.execute("INSERT INTO recordings(id,campaign_id,original_path,filename,imported_at) VALUES('r','c','a.m4a','a.m4a','2026')")
        maps = {"S0": {"role": "DM", "player": "Dana"}, "S1": {"role": "Player", "player": "Sam", "player_nicknames": "Sammy", "character": "Thalia"},
                "S2": {"role": "Background", "player": "Radio"}, "S3": {"role": "Unknown", "player": ""}}
        cols = [r[1] for r in db.conn.execute("PRAGMA table_info(transcript_runs)")]
        values = {"id": "t", "recording_id": "r", "speaker_map_json": json.dumps(maps), "segments_json": "[]", "text_content": "", "created_at": "2026"}
        need = {r[1]: "" for r in db.conn.execute("PRAGMA table_info(transcript_runs)") if r[3] and r[4] is None}
        row = {**need, **values}; assert set(row) <= set(cols)
        db.conn.execute(f"INSERT INTO transcript_runs({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
    db.save_player_characters("c", {"Sam": "Thalia Reed"})
    yield db
    db.close()


def test_the_list_is_there_before_anybody_types(db):
    people = pp.load(db, "c")
    assert [(p["player"], p["role"], p["character"], p["nicknames"], p["kept"]) for p in people] == [("Dana", "DM", "", "", False), ("Sam", "Player", "Thalia Reed", "Sammy", False)]
    assert pp.load(None, "c") == [] and pp.load(object(), "c") == []


def test_what_is_saved_is_used_where_it_always_was(db):
    people = [dict(p, nicknames="Sammy, Sams") if p["player"] == "Sam" else p for p in pp.load(db, "c")]
    people.append(dict(player="Robin", role="Player", nicknames="", character="Brakk", other_characters="", also="", hidden=False))
    db.save_people("c", people)
    assert db.player_characters("c")["Sam"] == "Thalia Reed" and db.player_characters("c")["Robin"] == "Brakk"
    assert {"Robin", "Sams"} <= set(db.campaign_people("c"))
    again = {p["player"]: p for p in pp.load(db, "c")}
    assert again["Sam"]["nicknames"] == "Sammy, Sams" and again["Robin"]["kept"]
    db.save_people("c", [dict(again["Robin"], hidden=True), dict(again["Sam"], character="", clear=True)])   # not offered any more; no character now
    last = {p["player"]: p for p in pp.load(db, "c")}
    assert last["Robin"]["hidden"] and db.player_characters("c")["Robin"] == "Brakk" and last["Sam"]["character"] == ""
    assert json.loads(db.conn.execute("SELECT speaker_map_json FROM transcript_runs").fetchone()[0])["S1"]["character"] == "Thalia"   # transcripts stay as they are


SAM = {"player": "Sam", "role": "Player", "nicknames": "Sammy", "character": "Thalia", "hidden": False}
DANA = {"player": "Dana", "role": "DM", "nicknames": "Dee", "character": "", "hidden": False}


def test_a_name_brings_role_nicknames_and_character_but_never_over_yours():
    empty = {"role": "Unknown", "player": "sam", "player_nicknames": "", "character": "", "include_in_notes": False}
    assert pp.filled(empty, [SAM, DANA]) == {"role": "Player", "player": "sam", "player_nicknames": "Sammy", "character": "Thalia", "include_in_notes": True}
    yours = {"role": "Guest", "player": "Sam", "player_nicknames": "S", "character": "Old one", "include_in_notes": False}
    assert pp.filled(yours, [SAM, DANA]) == yours and pp.filled({"player": "Nobody"}, [SAM]) == {"player": "Nobody"}
    changed = dict(pp.filled(empty, [SAM, DANA]), player="Dana")   # the speaker was Sam by mistake
    out = pp.filled(changed, [SAM, DANA], SAM)
    assert (out["role"], out["player_nicknames"], out["character"]) == ("DM", "Dee", "")


def test_a_nickname_of_two_people_names_nobody():
    names = pp.by_name([SAM, dict(DANA, nicknames="Sammy, Sam"), dict(DANA, player="Gone", nicknames="G", hidden=True)])
    assert "sammy" not in names and names["sam"]["player"] == "Sam" and "gone" not in names
    m = pp.with_people({"S": {"player": "Sam", "player_nicknames": "S", "character": ""}, "_x": 1}, [SAM])
    assert m["S"]["player_nicknames"] == "S, Sammy" and m["S"]["character"] == "Thalia" and m["_x"] == 1
    assert len(pp.problems([SAM, SAM, dict(DANA, role="Player", character="thalia")])) == 3 and not pp.problems([SAM, DANA])


def test_the_window_saves_what_it_shows(db):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app.people_window import CHARACTER, NICK, PLAYER, PeopleWindow
    w = PeopleWindow(db, "c"); w.show()
    assert w.table.rowCount() == 2 and not w.table.cellWidget(0, CHARACTER).isEnabled()
    w.add_person(); w.table.item(2, PLAYER).setText("Robin"); w.table.cellWidget(2, CHARACTER).setCurrentText("Brakk"); w.table.item(1, NICK).setText("Sammy, S")
    w.save(); app.processEvents()
    assert db.player_characters("c")["Robin"] == "Brakk" and {p["player"]: p for p in pp.load(db, "c")}["Sam"]["nicknames"] == "Sammy, S"


def test_a_title_stays_with_its_first_button():
    from PySide6.QtWidgets import QApplication, QPushButton, QWidget
    QApplication.instance() or QApplication([])
    from app.button_group import segment, tag
    from app.flow_layout import FlowLayout
    host = QWidget(); row = FlowLayout(spacing=6); host.setLayout(row)
    a, t, b = QPushButton("A" * 20), tag("Title"), QPushButton("B" * 20)
    for w in (a, t, b):
        row.addWidget(w)
    host.resize(a.sizeHint().width() + t.sizeHint().width() + 40, 200); host.show(); QApplication.processEvents()
    assert t.y() > a.y() and abs(t.geometry().center().y() - b.geometry().center().y()) <= 3
    assert segment("Lines", [QPushButton("x")]).layout().count() == 2
    host.close()
