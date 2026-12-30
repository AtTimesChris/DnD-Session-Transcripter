"""v2.152: failures that were only in the log are said (T11, T12, T13, T15, T20), and more rules with one home (T14, T16 to T19).
Made-up words and names only."""
import importlib.util
import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

import app.transcript_editor as te

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _editor(tmp_path, n=10):
    segs = [{"start": i * 2.0, "end": i * 2.0 + 1.5, "text": f"line {i}", "speaker_id": "S0"} for i in range(n)]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": "{}",
           "metadata_json": "{}", "model_name": "test", "device": "cpu"}
    ed = te.TranscriptEditor(run, backup_dir=str(tmp_path)); ed.show(); QApplication.processEvents()
    return ed


# ---------- T11: an autosave that cannot read the lines says so, once ----------
def test_autosave_that_fails_says_so_once(app, tmp_path, monkeypatch):
    ed = _editor(tmp_path); said = []
    try:
        monkeypatch.setattr(ed, "_notify", said.append)

        def broken(*a, **k):
            raise RuntimeError("made up")
        monkeypatch.setattr(ed, "_snapshot_payload", broken)
        ed._write_draft(); ed._write_draft()
        assert len(said) == 1 and "could not be saved" in said[0] and "made up" in said[0]
        monkeypatch.undo(); ed._write_draft()   # a save that works: the next fault is said again
        monkeypatch.setattr(ed, "_notify", said.append); monkeypatch.setattr(ed, "_snapshot_payload", broken)
        ed._write_draft()
        assert len(said) == 2
    finally:
        monkeypatch.undo(); ed._discard_unsaved = True; ed.close()


# ---------- T12: a damaged draft is kept aside and said ----------
@pytest.mark.parametrize("held", ['{"segments": [{"te', '["not a draft"]', '{"speaker_map": {}}'])
def test_damaged_draft_is_kept_and_said(app, tmp_path, monkeypatch, held):
    folder = tmp_path / "transcript_drafts"; folder.mkdir(); (folder / "probe.json").write_text(held, encoding="utf-8")
    asked, said = [], []
    monkeypatch.setattr(te.QMessageBox, "question", lambda *a, **k: asked.append(a) or te.QMessageBox.Yes)
    monkeypatch.setattr(te.TranscriptEditor, "_notify", lambda self, text: said.append(text))
    ed = _editor(tmp_path)
    try:
        for _ in range(5):
            QApplication.processEvents()
        kept = [p for p in folder.iterdir() if "damaged" in p.name]
        assert not asked and len(kept) == 1 and kept[0].read_text(encoding="utf-8") == held
        assert said and kept[0].name in said[0]
        assert ed.table.rowCount() == 10   # the saved version is shown
    finally:
        ed._discard_unsaved = True; ed.close()


def test_a_good_draft_is_still_offered(app, tmp_path, monkeypatch):
    folder = tmp_path / "transcript_drafts"; folder.mkdir()
    (folder / "probe.json").write_text(json.dumps({"segments": [{"start": 0, "end": 1, "text": "from the draft"}], "speaker_map": {}}), encoding="utf-8")
    monkeypatch.setattr(te.QMessageBox, "question", lambda *a, **k: te.QMessageBox.Yes)
    ed = _editor(tmp_path)
    try:
        assert ed.table.rowCount() == 1 and ed._row_text(0) == "from the draft"
    finally:
        ed._discard_unsaved = True; ed.close()


# ---------- T14: words with either apostrophe ----------
def test_words_are_cut_the_same_with_either_apostrophe():
    from app import dedupe, missed_speech, quotes, range_suggest
    curly, straight = "I don\u2019t think it\u2019s Th\u00e9a", "I don't think it's Th\u00e9a"
    for cut in (dedupe._norm_words, range_suggest._words, missed_speech._words, quotes._words):
        assert cut(curly) == cut(straight) and "don't" in cut(curly)
    a = {"start": 1, "end": 3, "text": curly}
    assert dedupe.matches_removed(dict(a, text=straight), [dedupe.fingerprint(a)])
    assert dedupe.matches_removed(a, [{"t": 1.0, "text": "i don t think it s th a"}])   # kept by a version before this one
    assert not dedupe.matches_removed(a, [{"t": 1.0, "text": "i don't think it's thea"}])   # another word is another word
    old = {"t": 1.0, "text": "i don t think it s here"}   # kept by a version before this one
    assert dedupe.matches_removed(dict(a, text="I don\u2019t think it\u2019s here"), [old])


# ---------- T17: who the DM is ----------
def test_the_dm_of_a_transcript():
    from app.people import dm_ids
    assert dm_ids({"A": {"role": "DM"}, "B": {"role": "Player"}, "C": "DM", "_kept": {"role": "DM"}, "D": {}}) == {"A"}
    assert dm_ids(None) == set()


# ---------- T18: chains of unused code ----------
def test_find_unused_sees_a_chain():
    spec = importlib.util.spec_from_file_location("find_unused", ROOT / "tools" / "find_unused.py")
    if not (ROOT / "tools" / "find_unused.py").is_file():
        pytest.skip("tools are not in the uploaded copy")
    fu = importlib.util.module_from_spec(spec); spec.loader.exec_module(fu)
    files = {"a.py": "def used():\n    return 1\n\ndef top():\n    return middle()\n\ndef middle():\n    return used() + low()\n\ndef low():\n    return 2\n\nprint(used())\n"}
    assert fu.only_from_unused(files, {"top"}) == {"middle": "top", "low": "middle"}


# ---------- T19: file names ----------
def test_file_names_are_cleaned_as_before():
    from app.backup_folder import safe_name
    from app.file_names import clean
    from app.obsidian import safe_folder_name
    title = ' Night 3: "who?" <a/b>. '
    assert safe_name(title) == "Night 3_ _who__ _a_b_" and safe_folder_name(title) == "Night 3- -who-- -a-b-"
    assert safe_name("") == "Untitled" and safe_folder_name(" . ") == "Untitled Campaign"
    assert clean('a::b?', " ", together=True, empty="session") == "a b"


# ---------- T20: the list of removed lines ----------
def test_unreadable_list_of_removed_lines_is_kept(app, tmp_path, monkeypatch):
    class Kept:
        def __init__(self): self.d = {"removed_lines|probe": "{broken"}
        def meta_get(self, k): return self.d.get(k)
        def meta_set(self, k, v): self.d[k] = v
    ed = _editor(tmp_path); said = []
    try:
        ed.name_db = Kept(); monkeypatch.setattr(ed, "_notify", said.append)
        ed._remember_removed([{"start": 1.0, "end": 2.0, "text": "gone"}])
        assert json.loads(ed.name_db.d["removed_lines|probe"])[0]["text"] == "gone"
        assert ed.name_db.d["removed_lines_damaged|probe"] == "{broken" and said
    finally:
        ed.name_db = None; ed._discard_unsaved = True; ed.close()


# ---------- in the main window ----------
from test_v266_main_window import window   # noqa: E402,F401  (fixture)


def _session(w, db, tmp, name="one.wav", reviewed=0, lines=4, title=""):
    f = tmp / name; f.write_bytes(b"RIFF"); db.add_recording(w.current_campaign_id, str(f))
    rec = next(r for r in db.recordings(w.current_campaign_id) if r["filename"] == name)
    if title:
        db.set_recording_title(rec["id"], title)
    return rec["id"], _run(db, rec["id"], reviewed, lines)


def _run(db, rid, reviewed, lines, step=10.0):
    segs = [{"start": i * step, "end": i * step + 5, "text": f"line {i}", "speaker_id": "S0", "speaker_confirmed": i < reviewed} for i in range(lines)]
    run = db.save_transcript(rid, "en", "made-up", "x", json.dumps(segs)); db.update_transcript_run(run, "x", json.dumps(segs), "{}")
    return run


def test_the_version_that_stands_for_a_session(app, window):   # noqa: F811
    w, db, tmp = window
    rid, first = _session(w, db, tmp, reviewed=3); _run(db, rid, 0, 6)
    assert db.best_run(rid)["id"] == first   # most Reviewed, not the newest
    newer = _run(db, rid, 3, 6)
    assert db.best_run(rid)["id"] == newer   # as many Reviewed lines: the newest
    assert db.best_run("nothing") is None


def test_ai_points_past_the_end_are_said(app, window, monkeypatch):   # noqa: F811
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    w, db, tmp = window
    rid, _first = _session(w, db, tmp, reviewed=3, lines=100, title="Night One"); _run(db, rid, 0, 2)   # the newest one was stopped early
    folder = tmp / "points"; folder.mkdir()
    (folder / "Night One.txt").write_text("0:00:05 | Did | Party | They walk.\n0:15:00 | Did | Party | They rest.\n9:00:00 | Did | Party | Too late.", encoding="utf-8")
    asked = []
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(folder))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.Yes)
    w.load_points_folder()
    assert [p["text"] for p in db.session_points(rid)] == ["They walk.", "They rest."]   # 15:00 is in the Reviewed version
    assert "Left out" in asked[0] and "Too late" in asked[0]


def test_steps_that_failed_after_identify_are_said_once(app, window, monkeypatch):   # noqa: F811
    w, db, tmp = window
    _rid, run = _session(w, db, tmp); said = []
    monkeypatch.setattr(w, "_notify", said.append)

    def broken(*a, **k):
        raise RuntimeError("made up")
    monkeypatch.setattr(db, "run", broken); monkeypatch.setattr(db, "run_owner", broken)
    w._diarization_last_error = False; w._diarization_cancelled = False
    w._voice_follow = (run, ("_match_voices_after", "_missed_after", "_second_voices_after", "_readings_after"))
    w.on_diarization_thread_finished()
    mine = [s for s in said if s.startswith("Not done after Identify speakers")]
    assert len(mine) == 1 and all(x in mine[0] for x in ("Match voices", "Missed speech", "Second voices", "Other readings"))
    w.on_diarization_thread_finished()
    assert len([s for s in said if s.startswith("Not done after")]) == 1


def test_no_safety_copy_is_said(app, window, monkeypatch):   # noqa: F811
    import time
    from app import run_checks
    w, db, tmp = window; said = []
    monkeypatch.setattr(w, "_notify_main", said.append)

    def full(*a, **k):
        raise OSError("the disk with the backups folder is too full")
    monkeypatch.setattr(run_checks, "copy_before_run", full)
    w._copy_before_run(); end = time.time() + 5
    while not said and time.time() < end:
        app.processEvents(); time.sleep(.02)
    assert said and "No safety copy" in said[0] and "too full" in said[0]


def test_a_full_disk_is_not_passed_over(tmp_path):
    from types import SimpleNamespace
    from app.run_checks import copy_before_run
    db = tmp_path / "x.sqlite3"; db.write_bytes(b"x" * 100)
    with pytest.raises(OSError):
        copy_before_run(db, tmp_path / "b", usage=lambda p: SimpleNamespace(free=10))
    assert copy_before_run(tmp_path / "none.sqlite3", tmp_path / "b") == (None, [])


def test_a_session_that_cannot_be_exported_is_named(app, window, monkeypatch):   # noqa: F811
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    w, db, tmp = window
    _rid, bad = _session(w, db, tmp, title="Night One"); _session(w, db, tmp, name="two.wav", title="Night Two")
    db.conn.execute("UPDATE transcript_runs SET segments_json='[{broken' WHERE id=?", (bad,)); db.conn.commit()
    vault = tmp / "vault"; vault.mkdir(); shown = []
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(vault))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    for box in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, box, lambda *a, **k: shown.append(a[2]))
    w.export_campaign()
    assert any("NOT exported" in s and "Night One" in s and "Night Two" not in s.split("NOT exported")[1].split("\n")[0] for s in shown), shown
