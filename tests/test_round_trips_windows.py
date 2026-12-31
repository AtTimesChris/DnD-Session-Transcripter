"""v2.157: the windows that save something, opened, changed, closed and opened again: what you set is there, and nothing else changed. Player Assignment, Who was in
which session, quotes, quests, events and Missed speech. Beside test_round_trips.py (rolls). Made-up names and lines."""
import json

import pytest

from app import missed_speech as ms, people as pp
from tests.test_v2911_review import app, db   # noqa: F401 (fixtures)
from tests.test_v2137_times import editor   # noqa: F401 (fixture)

SESSIONS = ("Session 1", "Session 2", "Session 2", "Session 4")   # two with one title


@pytest.fixture()
def table(app, tmp_path):   # noqa: F811
    from app.database import Database
    d = Database(tmp_path / "people.sqlite3")
    with d.conn:
        d.conn.execute("INSERT INTO campaigns(id,name,created_at,updated_at) VALUES('c','Test','2026','2026')")
        need = {r[1]: "" for r in d.conn.execute("PRAGMA table_info(transcript_runs)") if r[3] and r[4] is None}
        for n, title in enumerate(SESSIONS, 1):
            d.conn.execute("INSERT INTO recordings(id,campaign_id,original_path,filename,display_title,played_on,imported_at) VALUES(?,'c',?,'a.m4a',?,?,'2026')", (f"r{n}", f"{n}.m4a", title, f"2026-0{n}-01"))
            row = {**need, "id": f"t{n}", "recording_id": f"r{n}", "segments_json": "[]", "text_content": "", "created_at": "2026",
                   "speaker_map_json": json.dumps({"S0": {"role": "DM", "player": "Dana"}, "S1": {"role": "Player", "player": "Sam", "character": "Thalia"}})}
            d.conn.execute(f"INSERT INTO transcript_runs({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
        for n, name in enumerate(("Thalia", "Brakk")):
            d.conn.execute("INSERT INTO campaign_dictionary(id,campaign_id,canonical_name,category,source,created_at) VALUES(?,'c',?,'Character','x','2026')", (f"n{n}", name))
    d.save_people("c", [dict(player="Dana", role="DM", nicknames="", character="", other_characters="", hidden=False),
                        dict(player="Sam", role="Player", nicknames="Sammy", character="Thalia", other_characters="", hidden=False)])
    yield d
    d.close()


def people_window(d):
    from app.people_window import PeopleWindow
    return PeopleWindow(d, "c")


def row_of(w, name):
    from app.people_window import PLAYER
    return next(r for r in range(w.table.rowCount()) if w.table.item(r, PLAYER).text() == name)


def characters(d):
    sessions, cells = pp.attendance(d, "c")
    return [cells[s["id"], "sam"]["character"] for s in sessions]


# ---- Player Assignment
def test_people_saved_again_without_a_change_are_the_same(table):
    before = pp.load(table, "c"); w = people_window(table); w.save(); assert pp.load(table, "c") == before


def test_every_box_of_a_person_is_there_again(table):
    from app import people_window as pw
    w = people_window(table); r = row_of(w, "Sam")
    w.table.item(r, pw.NICK).setText("Sams, Sammy"); w.table.item(r, pw.ALSO).setText("Thal"); w.table.item(r, pw.EARLIER).setText("Old Tom")
    w.table.cellWidget(r, pw.LINK).set("https://www.dndbeyond.com/characters/12345678"); w.table.cellWidget(r, pw.SHOWN).setChecked(False)
    set_here = w.values(), w.table.cellWidget(r, pw.LINK).text(); w.save(); w = people_window(table); r = row_of(w, "Sam")
    assert sorted(w.values(), key=lambda p: p["player"]) == sorted(set_here[0], key=lambda p: p["player"]) and w.table.cellWidget(r, pw.LINK).text() == set_here[1]; w.close()


@pytest.mark.parametrize("hidden", [False, True])
def test_another_character_from_the_next_session_on(table, monkeypatch, hidden):
    """Also for somebody who is not offered any more (Offer off)."""
    from app import people_window as pw
    if hidden:
        table.save_people("c", [dict(p, hidden=True) for p in pp.load(table, "c") if p["player"] == "Sam"])
    monkeypatch.setattr(pw.QInputDialog, "getItem", lambda *a, **k: (a[3][0], True))
    w = people_window(table); r = row_of(w, "Sam"); w.table.cellWidget(r, pw.CHARACTER).setCurrentText("Brakk"); w.table.cellWidget(r, pw.SHOWN).setChecked(True); w.save()
    assert w.result() == pw.QDialog.Accepted and table.player_characters("c")["Sam"] == "Brakk" and characters(table) == ["Thalia"] * 4


def test_two_sessions_with_one_title_are_told_apart(table, monkeypatch):
    from app import people_window as pw
    offered = []
    monkeypatch.setattr(pw.QInputDialog, "getItem", lambda *a, **k: (offered.extend(a[3]) or a[3][2], True))   # the third session: the second one called Session 2
    w = people_window(table); w.table.cellWidget(row_of(w, "Sam"), pw.CHARACTER).setCurrentText("Brakk"); w.save()
    assert len(set(offered)) == len(offered) == 5 and characters(table) == ["Thalia", "Thalia", "Brakk", "Brakk"]


# ---- Who was in which session
def test_who_was_there_is_there_again(table):
    from app.session_cast_window import SessionCastWindow
    people = pp.load(table, "c"); w = SessionCastWindow(table, "c", people, ["Brakk", "Thalia"]); col = [p["player"] for p in w.people].index("Sam")
    w._show(w.table.cellWidget(0, col), (False, "")); w._show(w.table.cellWidget(1, col), (True, "Brakk")); w.save()
    w = SessionCastWindow(table, "c", people, ["Brakk", "Thalia"]); at = [tuple(w.table.cellWidget(r, col).currentData()) for r in range(4)]
    assert at == [(False, ""), (True, "Brakk"), (True, "Thalia"), (True, "Thalia")]
    before = table.session_cast("c"); w.save(); assert table.session_cast("c") == before


# ---- quotes
LINES = [dict(_edit_id=i, start=float(t), end=t + 2.0, speaker_id=s, text=x, speaker_confirmed=True) for i, t, s, x in (
    ("a", 10, "s1", "I would like to lick the haunted door"), ("b", 13, "s2", "I will kiss the old statue then"), ("c", 16, "s3", "Oh my god haha"),
    ("d", 100, "s1", "I want to steal the wooden horse"), ("e", 103, "s3", "haha brilliant"))]


@pytest.fixture()
def quotes(table):
    from app.quotes_window import QuotesDialog
    names = {"s1": "Robin", "s2": "Sam", "s3": "Pat"}
    make = lambda: QuotesDialog(table, "r1", "t1", lambda: LINES, lambda s: names.get(s, s))
    w = make(); yield table, w, make; w.close()


def offered(w):
    return {s["edit_id"] for s in w.items}


def pick(w, *ids):
    from PySide6.QtCore import QItemSelectionModel as M
    w.sug.clearSelection()
    for r, s in enumerate(w.items):
        if s["edit_id"] in ids:
            w.sug.selectionModel().select(w.sug.model().index(r, 0), M.Select | M.Rows)


def test_a_kept_quote_is_the_same_when_opened_again(quotes):
    d, w, make = quotes; pick(w, "a"); w.keep_current(); w.kept.selectRow(0); w.kept.item(0, 4).setText("at the inn"); w.toggle_said_as(); shown = [w.kept.item(0, c).text() for c in range(5)]
    again = make(); assert [again.kept.item(0, c).text() for c in range(5)] == shown and shown[4] == "at the inn"; again.close()


def test_the_lines_of_a_removed_quote_are_offered_again(quotes):
    d, w, _m = quotes; before = offered(w); assert {"a", "b", "d"} <= before
    pick(w, "d"); w.dismiss_current(); pick(w, "a", "b"); w.keep_current(); assert offered(w) == before - {"a", "b", "d"}
    w.kept.selectRow(0); w.remove_current(); assert offered(w) == before - {"d"}   # the one you dismissed yourself stays away


def test_a_line_added_to_a_quote_is_not_offered_too(quotes):
    d, w, _m = quotes; before = offered(w); pick(w, "a"); w.keep_current(); w.kept.selectRow(0); w.extend_current(False)
    assert "kiss the old statue" in d.quotes("r1")[0]["text"] and offered(w) == before - {"a", "b"}
    w.kept.selectRow(0); w.remove_current(); assert offered(w) == before


# ---- quests and events
def test_a_quest_opened_again_is_not_finished(table):
    from app.events import quests_markdown
    from app.events_window import QuestsDialog
    q = table.add_quest("c", "Find the horse", "Robin", "r1", 5.0, "a note"); w = QuestsDialog(table, "c", "r2", lambda: [], (), ())
    untouched = table.quests("c"); w.table.cellWidget(0, 2).setCurrentText("Done"); w.table.cellWidget(0, 2).setCurrentText("Open")
    assert table.quests("c") == untouched and "Still open" in quests_markdown(table.quests("c"), "r2"); w.close()
    table.update_quest(q, finished_recording="r2")   # as older versions left it
    assert "Still open" in quests_markdown(table.quests("c"), "r2")


def test_a_quest_and_an_event_are_there_again(table):
    from app.events_window import EventsDialog, QuestsDialog
    table.add_quest("c", "Find the horse", "", "r1"); w = QuestsDialog(table, "c", "r1", lambda: [], (), ())
    for c, t in ((0, "Find the wooden horse"), (1, "Robin"), (4, "in the barn")):
        w.table.item(0, c).setText(t)
    w.table.cellWidget(0, 2).setCurrentText("Dropped"); w.close(); w = QuestsDialog(table, "c", "r1", lambda: [], (), ())
    assert [w.table.item(0, c).text() for c in (0, 1, 4)] == ["Find the wooden horse", "Robin", "in the barn"] and w.table.cellWidget(0, 2).currentText() == "Dropped"; w.close()
    table.add_session_event("r1", 10, 20, "The barn"); w = EventsDialog(table, "r1", None, []); w.table.item(0, 2).setText("The old barn"); w.table.item(0, 3).setText("it burned"); w.close()
    w = EventsDialog(table, "r1", None, []); assert [w.table.item(0, c).text() for c in (2, 3)] == ["The old barn", "it burned"]; w.close()


# ---- Missed speech
def heard(start, end, text, **k):
    return dict(start=float(start), end=float(end), text=text, group="", words=[], **k)


def test_missed_speech_keeps_your_words_and_ticks_when_closed(editor):   # noqa: F811
    from PySide6.QtCore import Qt
    ed = editor; kept = ms.with_ids([heard(50, 52, "go nord"), heard(60, 61, "a red door"), heard(70, 72, "a green door", beside="a green floor")])
    ed.name_db.meta_set(f"missed_speech|{ed.run['id']}", json.dumps(kept)); d = ed._show_missed(ed._missed_kept())
    d.table.item(0, 2).setText("go north"); d.table.item(1, 0).setCheckState(Qt.Unchecked); d.table.item(2, 0).setCheckState(Qt.Checked); d.close()
    d = ed._show_missed(ed._missed_kept())
    assert [(d.table.item(r, 2).text(), d.table.item(r, 0).checkState() == Qt.Checked) for r in range(3)] == [("go north", True), ("a red door", False), ("a green door", True)]; d.close()


# ---- on the list, not put right yet: shown here so that the fault is known (docs/TIDY_RULES.md)
@pytest.mark.xfail(strict=True, reason="T48: a link or other names typed for a player without a character are left out without a word")
def test_a_link_without_a_character_is_not_left_out_in_silence(table, monkeypatch):
    from app import people_window as pw
    told = []; monkeypatch.setattr(pw.QMessageBox, "information", lambda *a: told.append(a[2]))
    table.save_people("c", [dict(player="Robin", role="Player", nicknames="", character="", other_characters="", hidden=False)])
    w = people_window(table); w.table.cellWidget(row_of(w, "Robin"), pw.LINK).set("https://www.dndbeyond.com/characters/12345678"); w.save(); assert told
