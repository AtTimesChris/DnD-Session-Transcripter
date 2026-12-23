"""v2.90: other readings of a line, prepared just ahead of you (made-up lines; Whisper is played by a small function)."""
import json
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QApplication

from app import local_model
from app import other_readings as o
from app import window_state


def line(n, text, sid="A"):
    return {"_edit_id": f"e{n}", "start": n * 3.0, "end": n * 3.0 + 2, "text": text, "speaker_id": sid}


def test_whisper_is_told_the_names_said_here_first_and_the_talk_before():
    segs = [line(0, "Hello."), line(1, "The Bramblewick inn."), line(2, "I cast fire bolt.", "B"), line(3, ""), dict(line(4, "Long"), end=90.0)]
    todo = o.jobs(segs, ["Odd Name", "Bramblewick"], lambda sid: ["Shield", "Fire Bolt"] if sid == "B" else ())
    assert [j["id"] for j in todo] == ["e0", "e1", "e2"] and todo[2]["said"] == "Hello. The Bramblewick inn."
    assert todo[0]["head"] == "Dungeons and Dragons. Bramblewick, Odd Name." and todo[2]["head"].endswith("Bramblewick, Odd Name, Fire Bolt, Shield.")
    assert [j["id"] for j in o.jobs(segs, wanted={"e1"})] == ["e1"]
    assert o.sheet_names({"spells": [{"name": "Fire Bolt (cantrip)"}, "Shield"], "items": ["Rope, 50 feet"], "gold": 3}) == ["Fire Bolt", "Shield", "Rope"]


def test_only_other_words_count_as_another_reading():
    assert o.distinct(["We met Bob!", "we met bob", "We met Rob.", "<|en|>We met Rob", ""], "We met Bob.") == ["We met Rob."]
    kept = {"text": "We met Bob.", "r": [[6.0, "We met Rob."], [1.0, "He met Bob."], [-2.0, "We bet Bob."], [-1.0, "Four"], [-9.0, "Far off"]]}
    assert o.for_line(kept, "We met Bob") == ["We met Rob.", "He met Bob.", "We bet Bob."] and o.better(kept, "We met Bob.")
    assert o.for_line(kept, "We met Rob.") == [] and not o.better(kept, "We met Rob.") and o.for_line(None, "x") == [] and not o.better({"text": "a", "r": [[3.9, "b"]]}, "a")
    assert o.marked("We met Bob <now>", "We met Rob <now>") == "We met <b>Rob</b> &lt;now&gt;"


def heard(model, wav, part, stop):
    return {j["id"]: {"text": j["text"], "r": [[9.0, j["text"].replace("wrong", "right")]] if "wrong" in j["text"] else []} for j in part}


def wait(until, app=None, seconds=5):
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        if app: app.processEvents()
        time.sleep(0.01)
    assert until()


def test_the_lines_ahead_go_first_and_a_transcription_gets_the_card():
    order = []
    r = o.Reader("r", "a", "b", listen=lambda m, w, part, stop: order.append([j["id"] for j in part]) or heard(m, w, part, stop), load=lambda: (None, None))
    job = lambda n: {"id": f"e{n}", "text": "wrong", "said": "x"}
    r.ask(first=[job(50)], rest=[job(n) for n in range(20)]); r.start(); wait(lambda: len(order) >= 4)
    assert order[0] == ["e50"] and [x for part in order[1:] for x in part] == [f"e{n}" for n in range(20)]
    assert r in local_model._UP and not local_model.running()   # not taken for a recap

    class Run:
        @local_model.goes_first
        def run(self): return r._ended.is_set()
    assert Run().run() and r not in local_model._UP and r.gave_way
    said = []
    while not r.out.empty(): said.append(r.out.get())
    assert said[0][0] == "on" and said[-1] == ("off", True) and said[1][1]["e50"]["c"] == o.context_key("x")


def test_a_failure_is_told_and_the_reader_ends():
    def load(): raise RuntimeError("no card")
    r = o.Reader("r", "a", "b", load=load); r.start(); assert r._ended.wait(5)
    assert r.out.get() == ("failed", "no card") and r.out.get() == ("off", False) and r not in local_model._UP


@pytest.fixture
def ed(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window_state.configure(tmp_path / "window_state.ini")
    from app import readings_panel
    from app.database import Database
    from app.transcript_editor import TranscriptEditor
    db = Database(tmp_path / "db.sqlite3")
    with db.conn:
        db.conn.execute("INSERT INTO campaigns(id,name,created_at,updated_at) VALUES('c','Test','2026','2026')")
        db.conn.execute("INSERT INTO recordings(id,campaign_id,original_path,filename,imported_at) VALUES('r','c','a.m4a','a.m4a','2026')")
    segs = [{"start": 3.0 * n, "end": 3.0 * n + 2, "text": f"Line {n} is wrong" if n % 5 == 0 else f"Line {n} is fine", "speaker_id": "SPEAKER_00", "speaker_confirmed": n < 10,
             "words": [{"start": 3.0 * n + k * .4, "end": 3.0 * n + k * .4 + .3, "word": w, "probability": .9} for k, w in enumerate((f"Line {n} is wrong" if n % 5 == 0 else f"Line {n} is fine").split())]} for n in range(40)]
    sound = tmp_path / "a.wav"; sound.write_bytes(b"")
    run = {"id": "probe", "recording_id": "r", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": '{"SPEAKER_00": {"role": "DM", "player": "Pat"}}',
           "metadata_json": "{}", "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    monkeypatch.setattr("app.config.load_config", lambda: {"whisper_device": "cuda"})
    made = []
    def make(*a): made.append(o.Reader(*a, listen=heard, load=lambda: (None, None))); return made[-1]
    monkeypatch.setattr(readings_panel.ReadingsPanel, "_make", staticmethod(make))
    e = TranscriptEditor(run, backup_dir=str(tmp_path), name_db=db, campaign_id="c"); e.show(); e.audio_path = str(sound); app.processEvents(); e.app, e.made = app, made
    yield e
    if e.isVisible():
        e._discard_unsaved = True; e.reject(); app.processEvents()
    db.close(); window_state._settings = None


def test_a_reading_is_taken_with_one_key_and_one_undo_takes_it_back(ed):
    ed.table.setCurrentCell(5, 3); ed.readings_btn.setChecked(True); panel = ed.readings
    wait(lambda: len(panel.kept) == 40, ed.app); wait(lambda: panel.now == ["Line 5 is right"], ed.app)
    assert panel.isVisible() and "<b>right</b>" in panel.lines[0].text() and ed._row_text(5) == "Line 5 is wrong"   # nothing by itself
    assert panel.apply(0) and ed._row_text(5) == "Line 5 is right" and panel.now == [] and not panel.apply(0)
    ed.undo(); assert ed._row_text(5) == "Line 5 is wrong"
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("readings")); ed.app.processEvents()
    shown = lambda: [r for r in range(40) if not ed.table.isRowHidden(r)]
    assert shown() == list(range(0, 40, 5))
    ed.table.setCurrentCell(0, 3); ed.review_and_check_next()   # Alt+Enter: line 0 is right as it is
    assert ed.table.currentRow() == 5 and 0 not in [r for r in range(40) if ed._row_edit_id(r) in panel.better_rows(ed._words_ok())]
    ed.readings_btn.setChecked(False); assert not panel.isVisible() and ed.made[0]._ended.wait(5)
    assert len(json.loads(ed.name_db.meta_get("readings|probe"))) == 40


def test_the_lines_after_a_correction_are_heard_again_with_the_corrected_talk(ed):
    ed.table.setCurrentCell(5, 3); ed.readings_btn.setChecked(True); panel = ed.readings; wait(lambda: len(panel.kept) == 40, ed.app)
    before = {r: panel.kept[ed._row_edit_id(r)]["c"] for r in (5, 6, 7, 20)}
    panel.apply(0); ed.table.setCurrentCell(6, 3)
    wait(lambda: panel.kept[ed._row_edit_id(6)]["c"] != before[6], ed.app)
    assert panel.kept[ed._row_edit_id(7)]["c"] != before[7] and panel.kept[ed._row_edit_id(20)]["c"] == before[20]
    ed._discard_unsaved = True; ed.reject(); assert ed.made[0]._ended.is_set() and panel.reader is None   # closing ends it


def test_it_says_why_it_cannot_start(ed):
    ed.audio_path = ""; ed.readings_btn.setChecked(True); assert not ed.readings_btn.isChecked() and ed.readings.reader is None


def test_first_the_lines_that_matter(ed):
    """v2.94: a number, a name or a game word differs, or a roll or a point rests on the line."""
    words = o.key_words(["Bramblewick Inn", "Fire Bolt"], {"fire", "bolt"})
    assert "bramblewick" in words and "fire" not in words and "initiative" in words
    k = lambda *r: {"text": "I got seven teen", "r": list(r)}
    assert o.matters(k([5.0, "I got 17"]), "I got seven teen", words) and not o.matters(k([5.0, "I had seven teen"]), "I got seven teen", words)
    assert not o.matters(k([1.0, "I got 17"]), "I got seven teen", words) and not o.matters(None, "x", words)
    ids = [ed._row_edit_id(r) for r in range(40)]; panel = ed.readings; db = ed.name_db
    panel.kept = {ids[n]: {"text": f"Line {n} is wrong", "r": [[9.0, t]]} for n, t in ((0, "Line 0 is right"), (5, "Line 5 initiative wrong"), (10, "Line 10 is long"), (15, "Line 15 is right"), (20, "Line 20 is right"))}
    db.save_roll_log("probe", [{"kind": "roll", "start": 30.0}, {"kind": "taken", "start": 60.0}])
    db.change_session_points("r", add=[{"start": 45.0, "end": 47.0, "kind": "event", "who": "", "text": "x", "state": "kept", "source": "you", "lines": [ids[15]]}])
    assert panel.key_rows() == {ids[5], ids[10], ids[15]} and panel.key_rows({ids[5]}) == {ids[10], ids[15]} and len(panel.better_rows()) == 5
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("readings_key")); ed.app.processEvents()
    assert [r for r in range(40) if not ed.table.isRowHidden(r)] == [5, 10, 15]
    ed.table.setCurrentCell(0, 3); ed.next_to_check(); assert ed.table.currentRow() == 5
