"""v2.148.3: Recover interrupted transcription, from the menu's own command to the version it makes. Made-up names and lines."""
import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from app.cleanup import finished_checkpoints
from tests.test_v2122_phone import app, window   # noqa: F401

MAP = {"S1": {"role": "Player", "player": "Pat", "character": "Mira"}}


def lines(*words): return [{"start": n * 10.0, "end": n * 10.0 + 4, "text": t, "words": [], "speaker_id": ""} for n, t in enumerate(words)]


@pytest.fixture
def pc(window, monkeypatch, tmp_path):   # noqa: F811
    """The main window with one recording chosen; the questions are kept in asked, the messages in told."""
    w, db = window; monkeypatch.setitem(w.config, "recordings_dir", str(tmp_path)); monkeypatch.setitem(w.config, "backups_dir", str(tmp_path / "b"))
    f = tmp_path / "Night 1.wav"; f.write_bytes(b"RIFF"); db.add_recording(w.current_campaign_id, str(f)); w.rid = db.recordings(w.current_campaign_id)[-1]["id"]
    w.asked, w.told, w.offered, w.answer = [], [], [], QMessageBox.Yes
    monkeypatch.setattr(w, "selected_recording_id", lambda: w.rid)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: w.asked.append(a[1]) or w.answer)
    for kind in ("information", "critical"): monkeypatch.setattr(QMessageBox, kind, lambda *a, **k: w.told.append((a[1], a[2])))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: (w.offered.append(list(a[3])) or a[3][0], True))
    return w


def reviewed(w):
    """An earlier version with one Reviewed line at 10 s."""
    segs = [dict(s, _edit_id=f"e{n}", speaker_id="S1", speaker_confirmed=n == 1) for n, s in enumerate(lines("old one", "My own words", "old three"))]
    run = w.db.save_transcript(w.rid, "en", "large", "x", json.dumps(segs)); w.db.update_transcript_run(run, "x", json.dumps(segs), json.dumps(MAP)); return run


def cut(w, state="RUNNING", words=("one", "two", "three"), **more):
    folder = Path(w.config["recordings_dir"]) / "Transcripts" / ".checkpoints"
    folder.mkdir(parents=True, exist_ok=True); p = folder / f"{w.rid}_large_1.checkpoint.json"
    p.write_text(json.dumps({"recording_id": w.rid, "state": state, "updated_at": "2026-12-30T12:00:00+00:00", "segments": lines(*words), "text": "\n".join(words),
                             "metadata": dict({"model_name": "large", "device": "cpu", "compute_type": "int8", "language": "en", "audio_duration_seconds": 100.0}, **more)}), encoding="utf-8")
    return p


def recover(w):
    """Press the menu's command. -> the new version, or None."""
    had = {r["id"] for r in w.db.transcript_runs(w.rid)}; w.recover_checkpoint_btn.setEnabled(True); w.recover_checkpoint_btn.click()
    new = [r for r in w.db.transcript_runs(w.rid) if r["id"] not in had]; return new[0] if new else None


def texts(run): return [s["text"] for s in json.loads(run["segments_json"])]
def about(run): return json.loads(run["metadata_json"])
def status(w): return w.db.get_recording(w.rid)["status"]


def test_yes_keeps_your_reviewed_line_and_its_speaker(pc):
    old = reviewed(pc); cut(pc); before = pc.db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (old,)).fetchone()[0]
    run = recover(pc); assert pc.asked == ["Keep your Reviewed lines?"]
    assert texts(run) == ["one", "My own words", "three"] and json.loads(run["segments_json"])[1]["speaker_confirmed"]
    assert json.loads(run["speaker_map_json"])["S1"]["player"] == "Pat"
    assert "My own words" in open(about(run)["text_export"], encoding="utf-8").read()
    assert pc.db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (old,)).fetchone()[0] == before


def test_no_gives_whispers_text_only_and_cancel_makes_nothing(pc):
    reviewed(pc); cut(pc); pc.answer = QMessageBox.Cancel; assert recover(pc) is None
    pc.answer = QMessageBox.No; assert texts(recover(pc)) == ["one", "two", "three"]


def test_a_cut_off_run_is_a_partial_version_and_offered_once(pc):
    cut(pc); run = recover(pc); assert not pc.asked and about(run)["completion_status"] == "PARTIAL_INTERRUPTED" and status(pc) == "Partially transcribed"
    assert recover(pc) is None and pc.told[-1][0] == "Nothing to recover"


def test_the_files_of_a_stopped_run_say_stopped(pc):
    cut(pc, "STOPPED"); assert about(recover(pc))["text_export"].endswith("PARTIAL_STOPPED.txt")


@pytest.mark.parametrize("stopped", (False, True))
def test_a_run_that_could_not_be_saved_can_be_recovered(pc, monkeypatch, stopped):
    more = {"completion_status": "PARTIAL_STOPPED" if stopped else "COMPLETE", "stopped_early": stopped, "transcribed_until_seconds": 24.0}
    p = cut(pc, "STOPPED" if stopped else "COMPLETE", checkpoint_file="", **more); meta = dict(json.loads(p.read_text(encoding="utf-8"))["metadata"], checkpoint_file=str(p))
    payload = json.dumps({"text": "x", "segments": lines("one", "two", "three")}) + "\n__METADATA__\n" + json.dumps(meta)
    def full(*a, **k): raise OSError("disk full")
    with monkeypatch.context() as m:
        m.setattr(pc.db, "save_transcript", full); pc.on_transcription_finished(pc.rid, "en", "large", "cpu", "int8", payload)
    assert pc.told[-1][0] == "Transcript save failed" and "Recover" in pc.told[-1][1] and not pc.db.transcript_runs(pc.rid)
    assert p not in [x[0] for x in finished_checkpoints(p.parent, older_than_days=-1)]   # Free disk space leaves it
    run = recover(pc); assert texts(run) == ["one", "two", "three"] and about(run)["completion_status"] == more["completion_status"]
    assert status(pc) == ("Partially transcribed" if stopped else "Transcribed")


def test_a_saved_run_is_not_offered(pc):
    p = cut(pc, "COMPLETE"); payload = json.dumps({"text": "x", "segments": lines("one")}) + "\n__METADATA__\n" + json.dumps({"completion_status": "COMPLETE", "checkpoint_file": str(p)})
    pc.on_transcription_finished(pc.rid, "en", "large", "cpu", "int8", payload); assert len(pc.db.transcript_runs(pc.rid)) == 1
    assert recover(pc) is None and not pc.offered


def test_a_version_saved_before_something_else_failed_is_not_offered_again(pc, monkeypatch):
    p = cut(pc, "COMPLETE"); payload = json.dumps({"text": "x", "segments": lines("one")}) + "\n__METADATA__\n" + json.dumps({"completion_status": "COMPLETE", "checkpoint_file": str(p)})
    def full(*a, **k): raise OSError("disk full")
    with monkeypatch.context() as m:
        m.setattr(pc, "_write_run_exports", full); pc.on_transcription_finished(pc.rid, "en", "large", "cpu", "int8", payload)
    assert "Recover" not in pc.told[-1][1] and len(pc.db.transcript_runs(pc.rid)) == 1 and recover(pc) is None


def test_recovering_leaves_the_answer_of_a_run_that_is_still_busy(pc):
    """v2.148.4: the same recording is being transcribed with Yes already answered; whatever is answered here, that Yes still counts."""
    old = reviewed(pc); cut(pc); pc._keep_reviewed = {pc.rid: old}
    pc.answer = QMessageBox.Cancel; assert recover(pc) is None and pc._keep_reviewed == {pc.rid: old}
    pc.answer = QMessageBox.Yes; assert texts(recover(pc))[1] == "My own words" and pc._keep_reviewed == {pc.rid: old}


def test_the_checkpoint_a_run_is_writing_now_is_not_offered(pc, monkeypatch):
    import types
    p = cut(pc); monkeypatch.setattr(pc, "transcription_worker", types.SimpleNamespace(checkpoint_path=p)); monkeypatch.setattr(pc, "_audio_worker_running", lambda: True)
    assert recover(pc) is None and not pc.offered


def test_an_unsaved_run_whose_last_lines_are_missing_is_partial(pc, monkeypatch):
    p = cut(pc, "RUNNING"); meta = {"completion_status": "COMPLETE", "checkpoint_file": str(p)}; payload = json.dumps({"text": "x", "segments": lines("one", "two", "three", "four")}) + "\n__METADATA__\n" + json.dumps(meta)
    def full(*a, **k): raise OSError("disk full")
    with monkeypatch.context() as m:
        m.setattr(pc.db, "save_transcript", full); pc.on_transcription_finished(pc.rid, "en", "large", "cpu", "int8", payload)
    assert "Recover" in pc.told[-1][1]; run = recover(pc)
    assert about(run)["completion_status"] == "PARTIAL_INTERRUPTED" and status(pc) == "Partially transcribed"
