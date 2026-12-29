"""v2.137: playing to the end of a sentence, Tidy times, and Player Assignment as the one place (made-up data)."""
import json
import os
import wave

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from app import line_times as lt
from app import people as pp
from tests.test_v2911_review import app, db   # noqa: F401 (fixtures)

RATE = 16000


def line(i, a, b, text="some words here", who="S0", done=False, **k):
    return {"_edit_id": i, "start": a, "end": b, "text": text, "speaker_id": who, "speaker_confirmed": done, **k}


def sound(seconds, voices):
    """A quiet hiss with a voice (noise) at the given stretches."""
    r = np.random.default_rng(1); x = r.normal(0, 0.0005, int(seconds * RATE)).astype(np.float32)
    for a, b in voices:
        x[int(a * RATE):int(b * RATE)] += r.normal(0, 0.2, int(b * RATE) - int(a * RATE)).astype(np.float32)
    return x


def test_windows_ask_about_every_line_once_and_stay_short():
    lines = [line(str(i), i * 3.0, i * 3.0 + 2.5) for i in range(40)] + [line("far", 500, 502), line("empty", 503, 504, " "), line("long", 600, 640)]
    got = lt.windows(lines); asked = [i for w in got for i in w[3]]
    assert sorted(asked) == sorted([str(i) for i in range(40)] + ["far"])
    assert all(b - a <= 30 for a, b, _l, _i in got) and got[-1][0] >= 497
    assert got[1][2][0]["_edit_id"] not in got[1][3]   # the line before is there for its words only


def test_the_edges_come_from_the_sound():
    on = lt.loud(sound(6, [(1.0, 3.0)]))
    assert lt.end_edge(on, 2.7) == pytest.approx(3.1, abs=0.08) and lt.end_edge(on, 2.7, stop=2.8) == 2.8
    assert lt.end_edge(on, 1.2) == pytest.approx(1.8, abs=0.08)   # never further than the limit
    assert lt.start_edge(on, 0.2, 1.3) == pytest.approx(0.95, abs=0.08)


def test_only_the_wrong_edge_moves_and_what_you_set_is_left():
    was = lambda s, **k: {s["_edit_id"]: {"start": s["start"], "end": s["end"], "p": 0.8, "over": False, "was": (s["start"], s["end"]), **k}}
    a, b, c = line("a", 10, 12), line("b", 20, 22, done=True), line("c", 30, 32, words=[{"start": 30.0, "end": 31.9, "word": "hi"}])
    found = {**was(a, start=9.7, end=13.0), **was(b, end=24.0), **was(c, end=32.6)}
    got = lt.rows([a, b, c], found)
    assert [(r["id"], r["new_start"], r["new_end"], r["moved"], r["clear"], r["reviewed"]) for r in got] == [("a", 10, 13.0, "end", True, False), ("b", 20, 24.0, "end", False, True)]
    assert [r["id"] for r in lt.rows([a, b], found, ({}, {12000}))] == ["b"]   # its end was set by hand
    assert [r["id"] for r in lt.rows([a, b], found, kept={lt.key(20, 22)})] == ["a"]
    assert lt.rows([{**a, "end": 12.4}], found) == []   # changed since
    assert lt.rows([a], was(a, end=13.0, over=True))[0]["clear"] is False and lt.rows([a], was(a, end=19.0)) == []
    assert lt.rows([a], json.loads(json.dumps(was(a, end=13.0))))   # as it is kept


def test_times_set_by_hand_and_a_save_that_moved_everything():
    e = lambda kind, a, b, when: {"event_type": kind, "before_value": str(a), "after_value": str(b), "edited_at": when}
    bulk = [e("Start time changed", i, i + 1, "t1") for i in range(100)]
    got = lt.hand_times([*bulk, e("End time changed", 5, 6.25, "t2"), e("End time changed", 7, 7.01, "t2"), e("Text corrected", "a", "b", "t2")])
    assert got == (set(), {6250})


def test_a_sentence_goes_on_in_the_next_line():
    x = [line("a", 0, 2, "I walk over to the"), line("b", 2.2, 4, "old door and knock."), line("c", 4.1, 5, "Who is there?", "S1")]
    assert lt.last_of_sentence(x, 0) == 1 and lt.last_of_sentence(x, 1) == 1
    assert lt.play_span(x, 0) == (0.0, 4.1)
    assert lt.last_of_sentence([x[0], {**x[1], "speaker_id": "S1"}], 0) == 0 and lt.last_of_sentence([x[0], {**x[1], "start": 9, "end": 10}], 0) == 0
    wav = sound(9, [(1.0, 3.6)]); read = lambda a, b: (wav[int(a * RATE):int(b * RATE)], a)
    a, b = lt.play_span([line("a", 1.3, 3.0, "Hello there.")], 0, read)
    assert a == pytest.approx(0.95, abs=0.12) and b == pytest.approx(3.7, abs=0.12)


# ---- the worker, the editor and the window
@pytest.fixture
def editor(app, db, tmp_path, monkeypatch):
    import app.config as cfg
    from app import transcript_editor as te
    segs = [line(f"e{i}", i * 5.0, i * 5.0 + 2, f"line number {i}", done=i == 1) for i in range(5)]
    with db.conn:
        db.conn.execute("UPDATE transcript_runs SET segments_json=? WHERE id='t0'", (json.dumps(segs),))
    run = dict(db.conn.execute("SELECT * FROM transcript_runs WHERE id='t0'").fetchone())
    monkeypatch.setattr(cfg, "load_config", lambda *a, **k: {"recordings_dir": str(tmp_path)})
    ed = te.TranscriptEditor(run, backup_dir=str(tmp_path), name_db=db, campaign_id="c"); ed.resize(1300, 850); ed.show(); app.processEvents()

    class Player:
        spans = []
        def setPosition(self, x): self.spans.append([x])
        def play(self): self.spans[-1].append(ed.segment_stop_ms)
        def position(self): return 0
        def pause(self): pass
        def __getattr__(self, name): return lambda *a, **k: 0
    ed.player = Player(); ed.player.spans = []
    yield ed
    ed._schedule_draft_save = lambda *a: None; ed.hide()


def test_the_worker_places_the_words(tmp_path, monkeypatch):
    import app.media as media
    from app.line_times_worker import LineTimesWorker
    path = tmp_path / "r.wav"
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(RATE); f.writeframes((sound(12, [(2.0, 6.0)]) * 30000).clip(-32000, 32000).astype("<i2").tobytes())
    monkeypatch.setattr(media, "normalise_audio", lambda *a: str(path))
    out, bad = [], []
    w = LineTimesWorker(str(tmp_path), "r", "", [line("a", 2, 4)], placer=lambda x, off, lines: {"a": [(1.5, 2.4, 0.9), (4.0, 5.8, 0.7)]})
    w.finished.connect(out.append); w.failed.connect(bad.append); w.run()
    f = out[0]["found"]["a"]; assert not bad and f["start"] == pytest.approx(1.95, abs=0.1) and f["end"] == pytest.approx(6.1, abs=0.1) and f["p"] == 0.8
    w.stop(); w.run(); assert bad == ["Stopped."]


def test_words_are_given_to_their_own_line():
    from app.line_times_worker import place
    class Tok:
        def encode(self, t): return list(range(len(t.split())))
    class Model:
        feature_extractor = staticmethod(lambda x: np.zeros((80, 200), np.float32))
        encode = staticmethod(lambda f: None)
        def find_alignment(self, tok, texts, enc, frames):
            assert len(texts[0]) == 3
            return [[dict(word=w, tokens=[0], start=i, end=i + 1, probability=0.5) for i, w in enumerate([" a", " b", " c"])] + [dict(word="", tokens=[], start=3, end=3, probability=0)]]
    got = place(Model(), Tok(), None, 10.0, [line("x", 0, 1, "a b"), line("y", 1, 2, "c")])
    assert {k: [w[0] for w in v] for k, v in got.items()} == {"x": [10.0, 11.0], "y": [12.0]}


def test_playing_a_whole_sentence_and_the_switch(editor):
    ed = editor; ed._set_row_text(0, "I walk over to the"); ed._set_row_text(1, "old door."); ed._cw(1, 0).setText("00:00:02.500")
    ed.table.setCurrentCell(0, 3); ed.play_selected_segment(); assert ed.player.spans[-1] == [0, 7250]
    ed.sentence_box.setChecked(False); ed.play_selected_segment(); assert ed.player.spans[-1] == [0, 2000] and ed.name_db.meta_get("editor/whole_sentence") == "0"


def test_the_keys_stay_on_the_line_that_was_played(editor):
    ed = editor; ed._set_row_text(0, "I walk over to the"); ed._set_row_text(1, "old door."); ed._cw(1, 0).setText("00:00:02.500"); ed._rebuild_playback_index()
    ed.ear_box.setChecked(True); ed.table.setCurrentCell(0, 3); ed.play_selected_segment()
    for ms in (100, 1500, 3500, 6900):
        ed._ear_moved(ms); assert ed._ear.row == 0
    ed._ear_moved(16000); assert ed._sentence is None and ed._ear.row != 0


def found(ed, **moves):
    return {s["_edit_id"]: {"start": s["start"], "end": moves.get(s["_edit_id"], s["end"]), "p": 0.9, "over": False, "was": [s["start"], s["end"]]} for s in ed._read_rows()}


def test_tidy_times_take_leave_and_take_all(editor, monkeypatch):
    ed = editor; ed._times_heard({"found": found(ed, e0=3.0, e1=8.5, e2=13.0, e3=18.0), "seconds": 1})
    w = ed._times_win; ends = lambda: [s["end"] for s in ed._read_rows()]
    assert [r["id"] for r in w.shown] == ["e0", "e2", "e3"] and w.all_btn.text() == "Take all clear ones (3)…"
    w.hear(); assert ed.player.spans[-1] == [0, 3000]
    w.hear(old=True); assert ed.player.spans[-1] == [0, 2000]
    w.take_one(); assert ends()[0] == 3.0 and [r["id"] for r in w.shown] == ["e2", "e3"] and ed.player.spans[-1] == [10000, 13000]
    w.leave_one(); assert ends()[2] == 12.0 and [r["id"] for r in w.shown] == ["e3"]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.No)); w.take_all(); assert ends()[3] == 17.0
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes)); w.take_all(); assert ends()[1] == 7.0 and ends()[3] == 18.0   # the Reviewed line stays
    w.group.setCurrentIndex(1); assert [r["id"] for r in w.shown] == ["e1"]; w.take_one()
    assert ends()[1] == 8.5 and ed._row_segment(1)["speaker_confirmed"] and w.row() is None
    ed.undo(); assert ends()[1] == 7.0
    w.close()


def test_what_was_found_is_kept_for_the_next_time(editor):
    ed = editor; ed._times_heard({"found": found(ed, e2=13.0), "seconds": 1}); ed._times_win.close(); QApplication.processEvents()
    ed._times_win = None; ed.tidy_times(); assert [r["id"] for r in ed._times_win.shown] == ["e2"]; ed._times_win.close()


# ---- Player Assignment
LINK = "https://www.dndbeyond.com/characters/77"


def window(db):
    from app.people_window import PLAYER, PeopleWindow
    w = PeopleWindow(db, "c"); w.show(); QApplication.processEvents()
    return w, {w.table.item(r, PLAYER).text(): r for r in range(w.table.rowCount())}


def test_the_link_is_set_in_player_assignment_only(app, db, monkeypatch):
    from app.campaign_dictionary import C_NAME, C_URL, CampaignDictionaryDialog
    from app.people_window import CHARACTER, EARLIER, LINK as COL
    from PySide6.QtCore import Qt
    w, at = window(db); r = at["Samuel"]; who = w.table.cellWidget(r, CHARACTER).currentText(); assert who and w.table.isColumnHidden(EARLIER)
    said = []; monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: said.append(a[2])))
    w.table.cellWidget(r, COL).box.setText("not a link"); w.save(); assert "not the link" in said[0] and w.isVisible()
    w.table.cellWidget(r, COL).box.setText(LINK); assert w.table.cellWidget(r, COL).go.isEnabled(); w.save()
    assert {e["canonical_name"]: e["source_url"] for e in db.campaign_dictionary_entries("c")}[who] == LINK
    w, at = window(db); assert w.table.cellWidget(at["Samuel"], COL).text() == LINK
    w.table.cellWidget(at["Samuel"], CHARACTER).setCurrentText("Somebody Else"); assert w.table.cellWidget(at["Samuel"], COL).text() == ""
    d = CampaignDictionaryDialog(db, "c"); row = next(r for r in range(d.table.rowCount()) if d._text(r, C_NAME) == who)
    assert not d.table.item(row, C_URL).flags() & Qt.ItemIsEditable


def test_transcripts_that_say_something_else_are_shown_and_brought_in_line(app, db):
    maps = lambda run: json.loads(db.conn.execute("SELECT speaker_map_json FROM transcript_runs WHERE id=?", (run,)).fetchone()[0])
    with db.conn:
        db.conn.execute("UPDATE transcript_runs SET speaker_map_json=? WHERE id='t0'", (json.dumps({"S0": {"player": "Samuel", "role": "Unknown", "player_nicknames": "Sam"}, "S1": {"player": "Rex", "role": "Player"}}),))
    w, _at = window(db); now = next(p["character"] for p in w.first if p["player"] == "Samuel"); mine = [d for d in w.found if d["run"] == "t0" and d["player"] == "Samuel"]
    assert mine[0]["role"] == ("Unknown", "Player") and mine[0]["character"] == ("", now) and w.differ_row.isVisibleTo(w)
    assert db.bring_in_line(w.found, {"t0"}) >= 0 and maps("t0")["S0"]["role"] == "Unknown"   # open in the editor: left
    w.apply_differences(); assert maps("t0")["S0"] == {"player": "Samuel", "role": "Player", "player_nicknames": "Sam", "character": now} and not w.differ_row.isVisibleTo(w)
    assert db.conn.execute("SELECT COUNT(*) FROM transcript_edit_events WHERE run_id='t0' AND event_type='Speaker mapping changed'").fetchone()[0] >= 1


def test_an_earlier_character_and_one_set_for_a_session_are_right(app, db):
    p = [dict(player="Samuel", role="Player", character="Thorn", other_characters="Brakk", hidden=False)]
    with db.conn:
        db.conn.execute("UPDATE transcript_runs SET speaker_map_json='{}'")
        db.conn.execute("UPDATE transcript_runs SET speaker_map_json=? WHERE id='t0'", (json.dumps({"S0": {"player": "Samuel", "role": "Player", "character": "Brakk"}}),))
    rec = db.conn.execute("SELECT recording_id FROM transcript_runs WHERE id='t0'").fetchone()[0]
    assert pp.differences(db, "c", p) == []
    db.save_session_cast({(rec, "Samuel"): (True, "Thorn")}); assert pp.differences(db, "c", p)[0]["character"] == ("Brakk", "Thorn")


def test_voice_learned_counts_reviewed_lines(app, db):
    from app.people_window import VOICE
    segs = [line(f"v{i}", i, i + 0.5, done=True) for i in range(12)]
    with db.conn:
        db.conn.execute("UPDATE transcript_runs SET segments_json=?, reviewed_count=12, speaker_map_json=? WHERE id='t0'", (json.dumps(segs), json.dumps({"S0": {"player": "Samuel", "role": "Player"}})))
    w, at = window(db); w._read_voices(); assert w.table.item(at["Samuel"], VOICE).text() == "12 lines, 1 session" and w.voice_from["samuel"][0][1] == 12
