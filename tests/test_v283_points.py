"""v2.83: what happened, as points in order: finding, reading an AI's answer, keeping your changes, the notes and the window.
Made-up people, places and lines."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import points_ai, points_text as pt, session_points as sp
from test_v264_usability import app   # noqa: F401  (a fixture)

PLAYERS = {"S1": "Brom Oakhand", "S2": "Lyra"}
WHO = lambda sid: PLAYERS.get(sid, "")


def line(n, start, sid, text, reviewed=False):
    return {"_edit_id": f"e{n}", "start": float(start), "end": float(start) + 3, "speaker_id": sid, "speaker_confirmed": reviewed, "text": text}


def session():
    return [line(1, 400, "S0", "As you enter the ruined windmill you see Old Marrow sitting by the fire."),
            line(2, 420, "S1", "Okay, I'm going to pick the lock on the iron chest with my tools."),
            line(3, 450, "S2", "What does the rule book say about my spell slots?"),
            line(4, 500, "S2", "I cast Fire Bolt at the scarecrow before it gets to me."),
            line(5, 900, "S1", "I think we should go back to the village and warn the miller about this."),
            line(6, 1000, "S0", "I will help you if I can, said the old man.")]


ENTRIES = [{"canonical_name": "Old Marrow", "category": "NPC", "also_known_as": ""}, {"canonical_name": "Lyra", "category": "Character", "also_known_as": ""}]


def test_points_come_in_order_with_the_right_person():
    found = sp.suggest(session(), WHO, {"S0"}, ENTRIES, [], list(PLAYERS.values()))
    text = {p["text"] for p in found}
    assert [p["start"] for p in found] == sorted(p["start"] for p in found)
    assert "Brom Oakhand is going to pick the lock on the iron chest with their tools." in text
    assert any(p["who"] == "Lyra" and p["kind"] == "Magic" for p in found)
    assert any(p["kind"] == "Plan" and p["who"] == "Brom Oakhand" for p in found)
    assert any("Old Marrow" in t for t in text) and not any("spell slots" in t or "I will help" in t for t in text)
    assert next(p for p in found if p["start"] == 420)["lines"] == ["e2"]


def test_rolls_become_points_and_unset_names_do_not_show():
    rolls = [{"kind": "roll", "check_kind": "attack", "check": "Attack roll", "start": 600.0, "character": "Brom", "player": "Sam", "role": "Player", "outcome": "pass",
              "total": 22, "nat": None, "vs": "Scarecrow", "used": "", "damage": None},
             {"kind": "damage", "check_kind": "damage", "check": "Damage", "start": 610.0, "character": "Brom", "player": "Sam", "role": "Player", "damage": 14, "vs": "Scarecrow"},
             {"kind": "roll", "check_kind": "skill", "check": "Athletics check", "start": 800.0, "character": "Lyra", "player": "Jo", "role": "Player", "outcome": "fail", "total": 4, "nat": 1}]
    found = sp.suggest(session(), WHO, {"S0"}, ENTRIES, rolls, list(PLAYERS.values()))
    assert any(p["text"] == "Brom Oakhand hits Scarecrow for 14 damage." and p["who"] == "Brom Oakhand" for p in found)
    assert any(p["text"] == "Lyra rolls 4 on an Athletics check and fails (natural 1)." for p in found)
    assert not any("not set" in p["text"] for p in found)


def test_an_ai_answer_is_read_and_bad_lines_are_kept_apart():
    answer = """Here is the list:
- 0:06:40 | Place | party | The party enters the windmill.
[0:07:00] | action | brom oakhand | Brom Oakhand picks the lock.
8:20 | Spell | ? | Someone casts Fire Bolt.
9:59:59 | Did | Lyra | Too late to be true.
0:08:00 only half a line | x"""
    points, bad = pt.parse_points(answer, 1100, list(PLAYERS.values()) + ["Party"])
    assert [(p["start"], p["kind"], p["who"]) for p in points] == [(400.0, "Place", "Party"), (420.0, "Did", "Brom Oakhand"), (500.0, "Magic", "")]
    assert len(bad) == 2
    again, _ = pt.parse_points(pt.points_text(points), 1100)
    assert [p["text"] for p in again] == [p["text"] for p in points]


def test_doubts_name_what_was_not_said_nearby():
    rows = pt.packed([line(1, 100, "S1", "That is twelve plus three."), line(2, 900, "S2", "Forty!")], WHO)
    check = lambda text: pt.doubts({"start": 105, "text": text}, rows, ["Old Marrow"])
    assert check("Brom hits for 15.") == "" and check("Brom asks Marrow for 12 coins.") == ""
    assert check("Brom hits for 40.").startswith("40") and "Gregor" in check("Brom meets the smith Gregor.")


def test_chunks_cover_everything_once_apart_from_the_overlap():
    rows = [(float(i), "Brom", "word " * 20) for i in range(50)]
    pieces = pt.chunks(rows, 1000, overlap=2)
    assert len(pieces) > 3 and {r for p in pieces for r in p} == set(rows)
    assert all(b[:2] == a[-2:] for a, b in zip(pieces, pieces[1:]))


def test_which_file_belongs_to_a_session():
    files = ["Night 00", "Night 05", "Night 5"]
    assert pt.file_for_session(["night 05", ""], files) == "Night 05" and pt.file_for_session(["", "DnD Night 05 Full"], files) == "Night 05"
    assert pt.file_for_session(["Night 00.5", "DnD Night 0.5"], files) is None and pt.file_for_session(["Night 051"], files) is None
    assert pt.file_for_session(["Night 00 and Night 05"], files) is None and pt.file_for_session([None], files) is None


def test_changing_the_person_changes_the_words():
    assert sp.with_who("Brom picks the lock with Brom's tools.", "Brom Oakhand", "Lyra") == "Lyra picks the lock with Lyra's tools."
    assert sp.with_who("The lock opens.", "Brom Oakhand", "Lyra") == "The lock opens." and sp.with_who("Brom runs.", "Brom", "") == "Brom runs."


def test_nearly_the_same_name_is_one_of_the_party():
    point = lambda who, text: {"start": 1, "who": who, "text": text}
    got = sp.settle_names([point("Lirra", "Lirra runs to Lirra's horse."), point("Brom", "Brom sits."), point("Old Marrow", "Old Marrow waits."), point("", "It rains."),
                           point("Lyra, Brom", "Both run.")], ["Brom Oakhand", "Lyra"])
    assert [p["who"] for p in got] == ["Lirra", "Brom Oakhand", "Old Marrow", "", "Lyra, Brom"] and got[1]["text"] == "Brom sits."
    got = sp.settle_names([point("Marrowin", "Marrowin opens Marrowin's door.")], ["Marowin Vale"])
    assert (got[0]["who"], got[0]["text"]) == ("Marowin Vale", "Marowin opens Marowin's door.")


@pytest.fixture
def db(tmp_path):
    from app.database import Database
    d = Database(str(tmp_path / "t.sqlite3"))
    yield d
    d.close()


def test_your_points_survive_new_suggestions(db):
    new = lambda start, who, text: {"start": start, "end": start + 3, "kind": "Did", "who": who, "text": text}
    ids = db.change_session_points("r1", add=[new(10, "Lyra", "Lyra runs."), new(100, "Brom", "Brom sits."), new(200, "Lyra", "Lyra sings."), new(300, "Brom", "Brom digs.")])
    db.update_session_points({ids[0]: {"state": "kept"}, ids[1]: {"who": "Lyra", "text": "Lyra sits.", "touched": 1}, ids[2]: {"state": "dismissed"}})
    add, remove = sp.merge(db.session_points("r1"), [new(12, "Lyra", "Lyra runs off."), new(102, "Brom", "Lyra sits down."), new(205, "Lyra", "Lyra sings."), new(500, "Brom", "Brom leaves.")])
    assert [p["text"] for p in add] == ["Brom leaves."] and remove == [ids[3]]
    db.change_session_points("r1", add=add, remove=ids)   # even when asked, only the untouched suggestion goes
    assert [p["text"] for p in db.session_points("r1")] == ["Lyra runs.", "Lyra sits.", "Lyra sings.", "Brom leaves."]


def test_two_points_of_one_line_stand_apart():
    a = {"id": "a", "start": 10, "kind": "Place", "who": "Party", "text": "You enter the mill.", "lines": ["L1"], "state": "dismissed", "touched": False}
    b = {"id": "b", "start": 10, "kind": "Did", "who": "Lyra", "text": "Lyra waves at the owner.", "lines": ["L1"], "state": "suggested", "touched": False}
    add, remove = sp.merge([a, b], [dict(a, id=""), dict(b, id="")])
    assert remove == ["b"] and [p["text"] for p in add] == ["Lyra waves at the owner."]   # offered again, the dismissed one not


def test_the_list_stays_quick_with_many_ai_points(window, db):
    import time
    long = [(float(i), "Lyra", f"word{i} and another word{i + 1} " * 20) for i in range(4000)]
    window._data(); window._packed = long; window._words = pt.words_said(long)
    db.change_session_points("r1", add=[{"start": i * 20, "kind": "Did", "who": "Lyra", "text": f"Lyra counts to {i}.", "source": "ai"} for i in range(150)])
    window.refill(); began = time.time(); window.refill()
    assert time.time() - began < 1.0


def test_only_kept_points_go_in_the_notes(db, tmp_path):
    import logging
    from app.obsidian import export_story_note
    from app.session_note import build_sections
    db.change_session_points("r1", add=[{"start": 10, "kind": "Did", "who": "Lyra", "text": "Lyra runs.", "state": "kept"}, {"start": 90, "kind": "Fight", "who": "Party", "text": "A fight."},
                                        {"start": 200, "kind": "Rest", "who": "Party", "text": "They rest.", "state": "kept"}])
    points = db.session_points("r1")
    body = build_sections("One", {}, points=points, events=[{"id": "x", "start": 150, "end": 250, "title": "The camp", "note": ""}])["points"]
    assert "Lyra runs." in body and "A fight." not in body and "**The camp**" in body and "1 suggested point" in body
    assert "No points kept" in build_sections("One", {})["points"]
    item = {"recording_name": "one.m4a", "title": "One", "points": points}
    path, how = export_story_note({"name": "Test", "id": "c"}, [item], str(tmp_path), "SK", logging.getLogger("t"))
    assert how == "created" and "[[One]]" in path.read_text(encoding="utf-8")
    path.write_text(path.read_text(encoding="utf-8") + "mine", encoding="utf-8")
    assert export_story_note({"name": "Test", "id": "c"}, [item], str(tmp_path), "SK", logging.getLogger("t"))[1] == "unchanged"
    assert path.read_text(encoding="utf-8").endswith("mine")
    assert export_story_note({"name": "Empty", "id": "c"}, [dict(item, points=[])], str(tmp_path), "SK", logging.getLogger("t"))[0] is None


def test_the_recap_and_where_the_last_session_ended(tmp_path):
    import logging
    from app.obsidian import export_session_notes
    point = lambda start, kind, text, state="kept": {"id": str(start), "start": start, "end": start, "kind": kind, "who": "Lyra", "text": text, "state": state}
    points = [point(1, "Did", "Lyra runs."), point(2, "Did", "Lyra hides."), point(3, "Place", "Lyra finds a barn."), point(4, "Did", "Lyra guesses.", "suggested")]
    assert sp.recap_text(points) == "Lyra runs. Lyra hides.\n\nLyra finds a barn."
    items = [{"recording_name": "one.m4a", "title": "One", "points": points}, {"recording_name": "two.m4a", "title": "Two", "points": []}, {"recording_name": "three.m4a", "title": "Three"}]
    notes = [p.read_text(encoding="utf-8") for _n, p, _s in export_session_notes({"name": "Test", "id": "c"}, items, str(tmp_path), "SK", logging.getLogger("t"))]
    assert "How One ended:" in notes[1] and "- Lyra finds a barn." in notes[1] and "guesses" not in notes[1]
    assert "ended:" not in notes[0] and "ended:" not in notes[2]


# ---- a model on this PC -------------------------------------------------------------------------------------------------
class _Model(BaseHTTPRequestHandler):
    asked = []

    def _send(self, data, code=200):
        body = json.dumps(data).encode(); self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/away"):
            self.send_response(302); self.send_header("Location", "http://example.invalid/"); self.end_headers(); return
        self._send({"data": [{"id": "tiny-model"}, {"id": "text-embed"}]})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); _Model.asked.append(payload)
        self._send({"choices": [{"message": {"content": "<think>hm 0:00:01 | Did | x | y</think>0:00:05 | Did | Lyra | Lyra runs.\n0:59:00 | Did | Lyra | Made up."}}]})

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    s = HTTPServer(("127.0.0.1", 0), _Model); threading.Thread(target=s.serve_forever, daemon=True).start(); _Model.asked = []
    yield f"http://127.0.0.1:{s.server_port}/v1"
    s.shutdown(); s.server_close()


def test_only_this_pc_is_ever_asked(server):
    for url in ("http://example.com/v1", "https://localhost/v1", "http://localhost.example.com/v1", "http://192.168.1.5:1234/v1", "file:///c:/x", "http://localhost@example.com/v1"):
        assert not points_ai.is_local(url)
        with pytest.raises(ValueError):
            points_ai.ask(url, "m", "text")
    assert points_ai.models(server) == ["tiny-model"]
    with pytest.raises(Exception):   # an answer that sends us elsewhere is not followed
        points_ai._call(server.replace("/v1", "/away"))


def test_the_worker_reads_each_piece_and_drops_made_up_times(app, server):
    got = []
    book = "# Book\n\n#### Fire Bolt\n\n*Evocation Cantrip*\n\nYou hurl a mote of fire at a creature or an object within range, and it burns.\n"
    w = points_ai.PointsWorker(server, "tiny-model", [(5.0, "Lyra", "I cast fire bolt and run.")], people=["Lyra (player Jo)"], names=["Lyra"], books=[book], terms=["Fire Bolt"], rest=0)
    w.finished.connect(got.append); w.run()
    assert [p["text"] for p in got[0]["points"]] == ["Lyra runs."] and got[0]["bad"] == ["Made up."]
    prompt = _Model.asked[0]["messages"][0]["content"]
    assert "mote of fire" in prompt and "[0:00:05] Lyra: I cast fire bolt and run." in prompt


def test_the_worker_stops_and_reports_a_dead_model(app):
    def dead(*_a):
        raise OSError("no answer")
    rows = [(float(i), "Lyra", "word " * 50) for i in range(40)]
    said = []
    w = points_ai.PointsWorker("http://localhost:1/v1", "m", rows, rest=0, asker=dead, characters=600)
    w.failed.connect(said.append); w.run()
    assert said == ["no answer"]
    done, w = [], points_ai.PointsWorker("http://localhost:1/v1", "m", rows, rest=0, asker=lambda *a: w.stop() or "", characters=600)
    w.finished.connect(done.append); w.run()
    assert done[0]["stopped"] and done[0]["points"] == []


# ---- the window ---------------------------------------------------------------------------------------------------------
@pytest.fixture
def window(app, db):
    from app.points_window import PointsDialog
    gather = lambda: {"segments": session(), "who": WHO, "dm": {"S0"}, "entries": ENTRIES, "rolls": [], "party": list(PLAYERS.values()), "people": ["Lyra (player Jo)"], "books": lambda: []}
    w = PointsDialog(db, "r1", gather, session="One")
    yield w
    w.close()


def test_the_window_finds_keeps_and_changes(window, db, app):
    window.find_points()
    assert window.table.rowCount() == len(db.session_points("r1")) > 2
    row = next(r for r, p in enumerate(window.rows) if p["who"] == "Brom Oakhand" and p["kind"] == "Did")
    pid = window.rows[row]["id"]
    window.table.item(row, 2).setText("Lyra"); app.processEvents()
    p = next(p for p in db.session_points("r1") if p["id"] == pid)
    assert p["who"] == "Lyra" and p["text"].startswith("Lyra is going to pick") and p["touched"]
    window.table.selectRow(0); first = window.rows[0]["id"]; window.set_state("dismissed")
    assert first not in [p["id"] for p in window.rows] and window.table.currentRow() == 0
    window.find_points()   # nothing offered again, the changed one still there
    now = db.session_points("r1")
    assert sum(1 for p in now if p["start"] == 420) == 1 and next(p for p in now if p["id"] == first)["state"] == "dismissed"
    window.keep_shown(); assert all(p["state"] == "kept" for p in window.rows)
    window.table.selectAll(); n = len(window.rows); window.join()
    assert len(window.rows) == 1 and n > 1


def test_a_quest_and_an_event_from_points(window, db, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    window.campaign_id = "c1"; window.take_text("0:07:00 | Plan | Old Marrow | Old Marrow asks them to find his cat.\n0:08:20 | Did | Lyra | Lyra looks in the barn.")
    asked = iter([("Find the cat", True), ("The lost cat", True)])
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: next(asked))
    window.table.selectRow(0); window.make_quest(); window.table.selectAll(); window.make_event()
    quest, event = db.quests("c1")[0], db.session_events("r1")[0]
    assert (quest["name"], quest["giver"], quest["started_recording"]) == ("Find the cat", "Old Marrow", "r1")
    assert (event["title"], event["start"], event["end"]) == ("The lost cat", 420, 500)


def test_the_first_look_finds_points_by_itself(window, db, app):
    app.processEvents()
    assert db.session_points("r1") and window.rows
    for p in db.session_points("r1"):
        db.update_session_points({p["id"]: {"state": "dismissed"}})
    window._first_look(); assert all(p["state"] == "dismissed" for p in db.session_points("r1"))   # only when there is nothing at all


def test_an_ai_text_is_taken_with_flags(window, db, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    window.take_text("0:07:00 | Did | brom oakhand | Brom Oakhand picks the lock with 37 tries.\n0:08:20 | Magic | Lyra | Lyra casts Fire Bolt.")
    assert [bool(p["doubt"]) for p in window.rows] == [True, False] and window.rows[0]["who"] == "Brom Oakhand"
    window.show_box.setCurrentIndex(window.show_box.findData("doubt")); assert window.table.rowCount() == 1
    window.show_box.setCurrentIndex(0)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    window.find_points(); assert {p["source"] for p in db.session_points("r1")} == {"ai"}


def test_the_editor_gives_a_points_lines_to_another_person(app, db, tmp_path):
    from app.transcript_editor import TranscriptEditor
    camp = db.create_campaign("Test", "", "")
    segs = [dict(s, words=[]) for s in session()]
    segs[3]["speaker_confirmed"] = True
    run = {"id": "probe", "recording_id": "r1", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "metadata_json": "{}", "model_name": "t", "device": "cpu",
           "speaker_map_json": json.dumps({"S0": {"role": "DM", "player": "Robin"}, "S1": {"role": "Player", "player": "Sam", "character": "Brom Oakhand"},
                                           "S2": {"role": "Player", "player": "Jo", "character": "Lyra"}}), "recording_name": "Probe"}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path), name_db=db, campaign_id=camp if isinstance(camp, str) else camp["id"])
    try:
        win = ed.points_window()
        assert win is ed.points_window()   # one window
        win.find_points()
        row = next(r for r, p in enumerate(win.rows) if p["lines"] == ["e2"])
        win.table.item(row, 2).setText("Lyra"); app.processEvents()
        win.table.selectRow(row); win._give_lines()
        now = {s["_edit_id"]: s for s in ed._read_rows()}
        assert now["e2"]["speaker_id"] == "S2" and not now["e2"]["speaker_confirmed"]
        assert ed._give_lines_to(["e4"], "Brom Oakhand") == 0 and now["e4"]["speaker_id"] == "S2"   # Reviewed: left
        ed.undo()
        assert {s["_edit_id"]: s["speaker_id"] for s in ed._read_rows()}["e2"] == "S1"
    finally:
        ed._discard_unsaved = True; ed.reject()


def test_names_the_campaign_does_not_have(window, db, monkeypatch):
    from app.points_window import NewNamesDialog
    from PySide6.QtWidgets import QDialog
    points, _ = pt.parse_points("""0:01:00 | Met | Party | The party meets Grizzle, a goblin, and Baron Hask of Tallow.
0:02:00 | Did | Lyra | Lyra asks Grizzle about Old Marrow and casts Fire Bolt.
0:03:00 | Place | Party | The party reaches Tallow Mill by the river.
0:04:00 | Did | Brom | Suddenly Brom meets Old Marow again and rolls Sleight of Hand.""")
    found = {n: (c, k) for n, c, k, _p in sp.new_names(points, [dict(e) for e in ENTRIES], PLAYERS.values())}
    assert found == {"Grizzle": (2, "NPC"), "Baron Hask of Tallow": (1, "NPC"), "Tallow Mill": (1, "Location")}   # "Old Marow": a spelling of one you have
    camp = db.create_campaign("Test", "", ""); window.campaign_id = camp if isinstance(camp, str) else db.campaigns()[-1]["id"]
    db.change_session_points("r1", add=[dict(p, source="ai") for p in points]); window.refill()
    monkeypatch.setattr(NewNamesDialog, "exec", lambda self: (self.table.item(2, 0).setCheckState(Qt_Checked), self.table.item(2, 0).setText("Tallow Mills"), QDialog.Accepted)[-1])
    from PySide6.QtCore import Qt
    Qt_Checked = Qt.Checked
    window.find_names()
    assert {(e["canonical_name"], e["category"]) for e in db.campaign_dictionary_entries(window.campaign_id)} == {("Grizzle", "NPC"), ("Tallow Mills", "Location")}


def test_points_that_can_be_a_quest():
    from app.events import quest_points
    point = lambda start, kind, who, text, **kw: dict({"start": start, "kind": kind, "who": who, "text": text, "state": "kept", "source": "ai"}, **kw)
    points = [point(9, "Learned", "Old Marrow", "Old Marrow asks the party to find his cat."), point(3, "Plan", "Lyra", "Lyra wants to see the mill first."),
              point(5, "Did", "Brom", "Brom sits down."), point(6, "Plan", "Brom", "Brom: we should go", source="transcript"), point(7, "Plan", "Lyra", "Lyra plans a feast.", state="dismissed")]
    assert [(h["start"], h["name"]) for h in quest_points(points)] == [(9, "Old Marrow"), (3, "Lyra")]   # asked for, then plans
    assert [h["start"] for h in quest_points(points, ["0:00:09: Old Marrow asks the party to find his cat."])] == [3]


def test_the_keys_work_through_the_list(window, db, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QComboBox
    played = []
    window.play = lambda a, b: played.append(a)
    window.find_points(); window.show(); window.activateWindow(); app.processEvents()
    ids = [p["id"] for p in window.rows]; assert len(ids) >= 3
    window.table.setFocus(); window.table.setCurrentCell(0, 3); app.processEvents()
    QTest.keyClick(window.table, Qt.Key_Space); assert played == [window.rows[0]["start"]]
    QTest.keyClick(window.table, Qt.Key_K); assert window.table.currentRow() == 1
    QTest.keyClick(window.table, Qt.Key_D); QTest.keyClick(window.table, Qt.Key_K); app.processEvents()
    state = {p["id"]: p["state"] for p in db.session_points("r1")}
    assert [state[i] for i in ids[:3]] == ["kept", "dismissed", "kept"]
    # Who: a double-click opens a list; choosing a name sets it and the name in the words
    row = next(r for r, p in enumerate(window.rows) if p["who"] == "Brom Oakhand"); pid = window.rows[row]["id"]
    window.table.editItem(window.table.item(row, 2)); app.processEvents()
    box = window.table.findChild(QComboBox); assert box is not None and box.currentText() == "Brom Oakhand"
    box.setCurrentIndex(box.findText("Lyra")); box.activated.emit(box.currentIndex()); app.processEvents(); app.processEvents()
    p = next(p for p in db.session_points("r1") if p["id"] == pid)
    assert p["who"] == "Lyra" and "Brom" not in p["text"]
    # typing a name that is not in the list, then Enter
    row = next(r for r, p in enumerate(window.rows) if p["id"] == pid)
    window.table.editItem(window.table.item(row, 2)); app.processEvents()
    box = [b for b in window.table.findChildren(QComboBox) if b.isVisible()][-1]; box.setEditText("Old Marrow"); QTest.keyClick(box, Qt.Key_Return); app.processEvents(); app.processEvents()
    assert next(p for p in db.session_points("r1") if p["id"] == pid)["who"] == "Old Marrow"


def test_what_each_character_did_goes_under_their_card():
    from app.session_note import with_moments
    point = lambda start, kind, who, text, state="kept": {"start": start, "kind": kind, "who": who, "text": text, "state": state}
    points = [point(5, "Roll", "Lyra", "Lyra rolls 12."), point(1, "Item", "Lyra Vale", "Lyra finds a key."), point(2, "Did", "Brom", "Brom waits.", "suggested"), point(3, "Did", "Party", "All rest.")]
    cards = "> [!abstract] Lyra (Jo)\n> 3 rolls\n\n> [!abstract] Brom\n> 1 roll"
    assert with_moments(cards, points) == "> [!abstract] Lyra (Jo)\n> 3 rolls\n> - Lyra finds a key.\n> - Lyra rolls 12.\n\n> [!abstract] Brom\n> 1 roll"
    assert with_moments(cards, points, most=1).count("> - ") == 1 and "key" in with_moments(cards, points, most=1) and with_moments("", points) == ""
