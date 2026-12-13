"""v2.82: the pause after typing: lines are read once for undo, autosave, the Reviewed count and the duplicates count, and
the background save makes its JSON in pieces. Nothing typed may be missed by a save. Made-up lines only."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

import app.transcript_editor as te
from app.json_parts import draft_text, dumps_list, loads_list


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _editor(tmp_path, n=300):
    segs = [{"start": i * 2.0, "end": i * 2.0 + 1.5, "text": f"line {i}", "speaker_id": f"S{i % 3}",
             "speaker_confirmed": i % 5 == 0} for i in range(n)]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": "{}",
           "metadata_json": "{}", "model_name": "test", "device": "cpu"}
    ed = te.TranscriptEditor(run, backup_dir=str(tmp_path)); ed.resize(1200, 800); ed.show(); QApplication.processEvents()
    return ed


def _count_reads(ed):
    calls, real = [], ed._read_rows
    ed._read_rows = lambda: calls.append(1) or real()
    return calls


# ---------- JSON in pieces ----------
@pytest.mark.parametrize("n", [0, 1, 39, 40, 41, 203])
def test_json_in_pieces_is_the_same_text_and_reads_back(n):
    items = [{"text": 'a "quoted" line, é ✓ ], [', "start": i / 3, "words": [{"w": None, "ok": True}], "x": {}} for i in range(n)]
    text = dumps_list(items)
    assert text == json.dumps(items, ensure_ascii=False)
    assert loads_list(text) == items and loads_list(json.dumps(items, indent=2)) == items


def test_odd_json_is_read_as_before():
    assert loads_list("") == [] and loads_list(None) == [] and loads_list(' [ ] ') == []
    assert loads_list('{"a": 1}') == {"a": 1}
    for bad in ("[1, 2", "[1 2]", "[1,]", "[1] x", "["):
        with pytest.raises(ValueError):
            loads_list(bad)


def test_draft_holds_everything():
    payload = {"run_id": "r", "saved_at": "now", "text": "hé", "segments": [{"text": "hé"}], "speaker_map": {"S1": {"role": "DM"}}}
    assert json.loads(draft_text(payload, dumps_list(payload["segments"]))) == payload


# ---------- one read ----------
def test_one_read_serves_undo_autosave_and_counts(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed.table.cellWidget(0, 3).setPlainText("typed")
        for t in (ed._undo_timer, ed._draft_timer, ed._coverage_timer, ed._dupes_timer):
            t.stop()
        calls = _count_reads(ed)
        ed._undo_capture(); ed._update_coverage(); payload = ed._snapshot_payload(shared=True); ed._update_tool_counts()
        assert len(calls) == 1
        assert payload["segments"][0]["text"] == "typed" and ed.review_bar.value() == 60
    finally:
        ed._discard_unsaved = True; ed.close()


def test_an_edit_after_the_read_is_in_the_next_save(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed.table.cellWidget(0, 3).setPlainText("first"); ed._undo_capture()
        ed.table.cellWidget(0, 3).setPlainText("second")
        assert ed._snapshot_payload(shared=True)["segments"][0]["text"] == "second"
        last = ed.table.rowCount() - 1
        ed._set_row_text(last, "far line")   # a line with no boxes yet, changed by a tool
        assert ed._snapshot_payload(shared=True)["segments"][-1]["text"] == "far line"
        ed._undo_capture(); ed.undo()
        assert ed._snapshot_payload(shared=True)["segments"][-1]["text"] != "far line"
    finally:
        ed._discard_unsaved = True; ed.close()


def test_closing_reads_the_lines_afresh(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed._undo_capture(); ed._shared_rows = (ed._rows_version, [])   # a wrong shared read must not reach the last save
        ed._dirty = True; ed.flush_autosave()
        assert len(json.loads(ed.draft_path.read_text(encoding="utf-8"))["segments"]) == 300
    finally:
        ed._discard_unsaved = True; ed.close()


def test_a_half_typed_time_still_counts_the_other_lines(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed.table.cellWidget(0, 0).setText("00:0x"); ed._rows_version += 1
        ed._update_coverage()
        assert ed.review_bar.value() == 59   # line 1 is Reviewed but cannot be read
    finally:
        ed._discard_unsaved = True; ed.close()
