"""v2.154: five faults found by reading: a quote kept again, a new character from a session on, missed speech beside a written line,
Import reviewed work over a line that holds two Reviewed ones, and the kinds of names."""
import json

import pytest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

import app.transcript_editor as te
from app import missed_speech as ms, people as pp
from app.database import Database


def line(k, sid, text, start=None, end=None, **more):
    return {"start": k * 5.0 if start is None else start, "end": k * 5.0 + 4 if end is None else end, "text": text, "speaker_id": sid, "_edit_id": f"id{k}", "speaker_confirmed": False, **more}


@pytest.fixture
def made(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
    db = Database(str(tmp_path / "d.sqlite3")); camp = db.create_campaign("Test", "D&D 5e", ""); windows = []

    def session(n, people, lines):
        f = tmp_path / f"Session {n}.m4a"; f.write_bytes(b"x" * n); db.add_recording(camp, str(f))
        rec = next(r["id"] for r in db.recordings(camp) if r["filename"].endswith(f.name)); words = " ".join(x["text"] for x in lines)
        run = db.save_transcript(rec, "en", "large-v3", words, json.dumps(lines)); db.update_transcript_run(run, words, json.dumps(lines), json.dumps(people)); return rec, run

    def editor(run):
        ed = te.TranscriptEditor(dict(db.run(run)), None, None, [], [], {}, str(tmp_path / "b"), None, None, None, name_db=db, campaign_id=camp); ed.told = []; ed._notify = lambda t, *a, **k: ed.told.append(t)
        ed.show(); windows.append(ed); return ed
    yield db, camp, session, editor
    for w in windows:
        w._discard_unsaved = True; w.close()
    db.conn.close()


TWO = {"S1": {"role": "Player", "player": "Sam"}, "S2": {"role": "Player", "player": "Robin"}}


def test_a_quote_kept_again_stays_as_long_and_takes_the_note(made, monkeypatch):
    db, _camp, session, editor = made; rec, run = session(1, TWO, [line(0, "S1", "I ask the door to open."), line(1, "S2", "The door says no."), line(2, "S1", "Bah.")]); ed = editor(run); asked = []

    def say(words):
        monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: (asked.append((a, k)), (k.get("text", "") if words is None else words, True))[1]))
    say(""); ed.table.selectRow(0); ed.mark_quote(); q = ed.quotes_window(); q.kept.selectRow(0); q.extend_current(False); long = db.quotes(rec)[0]
    say("at the vault"); ed.table.clearSelection(); ed.table.selectRow(0); ed.mark_quote(); now = db.quotes(rec)
    assert len(now) == 1 and now[0]["text"] == long["text"] and "says no" in now[0]["text"] and now[0]["end"] == long["end"] and now[0]["note"] == "at the vault"
    assert "already" in ed.told[-1]
    say(None); ed.mark_quote(); assert db.quotes(rec)[0]["note"] == "at the vault" and "already" in asked[-1][0][2]   # the note there is, shown to go on with
    say(""); ed.mark_quote(); assert db.quotes(rec)[0]["note"] == ""   # emptied by you


def test_a_new_character_counts_from_the_session_you_named(made, monkeypatch):
    from app.people_window import CHARACTER, PLAYER, PeopleWindow
    from app.session_cast_window import SessionCastWindow
    db, camp, session, _editor = made; sam = {"S1": {"role": "Player", "player": "Sam", "character": "Thorn"}}
    recs = [session(n, sam, [line(0, "S1", "Hello there.")])[0] for n in (1, 2, 3)]; db.save_player_characters(camp, {"Sam": "Thorn"})
    w = PeopleWindow(db, camp); r = next(i for i in range(w.table.rowCount()) if w.table.item(i, PLAYER).text() == "Sam")
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda _p, _t, _q, options, *a: (options[2], True)))
    w.table.cellWidget(r, CHARACTER).setCurrentText("Brakk"); w.save(); want = ["Thorn", "Thorn", "Brakk"]
    sessions, cells = pp.attendance(db, camp); assert [cells[s["id"], "sam"]["character"] for s in sessions] == want
    SessionCastWindow(db, camp, pp.load(db, camp), ["Thorn", "Brakk"]).save()   # opened and saved, nothing touched
    assert [db.player_characters(camp, i)["Sam"] for i in recs] == want


def test_a_line_written_beside_a_missed_one_does_not_take_it_away():
    heard = [{"start": 10.0, "end": 12.8, "text": "Where is the lantern?"}, {"start": 13.2, "end": 14.0, "text": "Zorbo took it."}]
    assert [h["text"] for h in ms.still_missing(heard, [line(1, "S1", "Quite other words.", 10.0, 13.0)])] == ["Zorbo took it."]
    assert ms.still_missing(heard, [line(1, "S1", "Quite other words.", 10.0, 14.0)]) == [] and ms.still_missing(heard, []) == heard


def test_import_keeps_the_reviewed_line_that_shared_a_new_line():
    from app.run_import import clip_key, import_reviewed
    a, b, c = (line(0, "S1", "We climb the old mill stair.", 0.0, 6.0, speaker_confirmed=True), line(1, "S2", "Then I open the red door.", 6.0, 10.0, speaker_confirmed=True),
               line(2, "S1", "And wait.", 11.0, 13.0, speaker_confirmed=True))
    new = [line(7, "", "We climb the old mill stairs. Then I open the red door.", 0.0, 10.0), line(8, "", "And weight.", 11.0, 13.0)]
    got, _people, report = import_reviewed([a, b, c], TWO, new, {}, text_clips={clip_key(a)})
    assert [x["text"] for x in got] == [a["text"], b["text"], "And weight."] and report["source_clips_without_new_speech"] == 0   # the third keeps the new words, as you chose
    assert report["text_copied"] == 2 and report["came_along"] == 1


def test_the_kinds_of_names_are_one_list(made, monkeypatch):
    from app.name_index import KINDS, mentions
    from app.name_review_dialog import NameReviewDialog
    from app.people_window import PeopleWindow
    from app.session_points import name_table
    db, camp, session, _editor = made; offered = []
    for name, kind in (("Dunmarch", "Place"), ("Dunwolf", "Creature"), ("Duncourt", "Faction"), ("Dunna", "Character / campaign name")):
        db.add_campaign_name(camp, name, kind)   # as Correct names stored them until now
    entries = db.campaign_dictionary_entries(camp); assert {e["canonical_name"]: e["category"] for e in entries} == {"Dunmarch": "Location", "Dunwolf": "Monster / Creature", "Duncourt": "Faction / Organisation", "Dunna": "Character"}
    said = mentions(entries, [("Session 1", [line(0, "S1", "Dunmarch and its Duncourt fear the Dunwolf.")])]); assert {n for _rx, n, _c in name_table(entries)} == {"Dunmarch", "Duncourt", "Dunwolf", "Dunna"}; assert set(said) == {"Dunmarch", "Duncourt", "Dunwolf"}
    session(1, TWO, [line(0, "S1", "Hello.")]); assert "Dunna" in PeopleWindow(db, camp).characters
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Zed", True))); monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda _p, _t, _q, kinds, *a: (offered.extend(kinds), ("", False))[1]))

    class Stand:   # only what Add a name reads
        table = type("T", (), {"currentRow": lambda self: 0})(); suggestions = [{"heard": "zed"}]; add_name = staticmethod(lambda *a: True)
    NameReviewDialog._add_name(Stand()); assert offered[0] == "NPC" and sorted(offered) == sorted(KINDS)
    raw = {r["canonical_name"]: r["category"] for r in db.conn.execute("SELECT * FROM campaign_dictionary")}; assert raw["Dunmarch"] == "Place"   # what is stored is not changed by reading it
