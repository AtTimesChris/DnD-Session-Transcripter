import ast
from pathlib import Path


def _method_source(name):
    source = (Path(__file__).parents[1] / "app" / "transcript_editor.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(source, node)
    raise AssertionError(f"Missing method: {name}")


def test_read_rows_uses_constant_time_segment_lookup():
    source = _method_source("_read_rows")
    assert "previous_by_id=" in source
    assert "previous_by_id.get(seg['_edit_id']" in source
    assert "next((s for s in self.segments" not in source


def test_text_editor_row_lookup_uses_cached_row_property():
    source = _method_source("_find_widget_row")
    assert 'widget.property("table_row")' in source
    assert "for row in range(self.table.rowCount())" not in source


def test_mapping_refresh_is_targeted_and_debounced():
    source = _method_source("_flush_mapping_refresh")
    assert "_refresh_speaker_combo_labels(pending)" in source
    assert "self.apply_speaker_filter()" in source
    assert "for row in range(self.table.rowCount())" not in source


def test_filtered_playback_does_not_change_current_row():
    source = _method_source("_play_next_filtered_segment")
    assert "self.table.selectRow" not in source



def test_speaker_ids_are_cached_for_widget_creation():
    source = _method_source("_speaker_ids")
    assert "self._speaker_ids_cache is None" in source
    assert "self._speaker_ids_cache=sorted(ids)" in source



def test_background_autosave_reads_only_new_audit_events():
    source = (Path(__file__).parents[1] / "app" / "transcript_editor.py").read_text(encoding="utf-8")
    assert "transcript_edit_event_cursor(self.run_id)" in source
    assert "transcript_edit_events_since(self.run_id, before_rowid)" in source
    assert "len(db.transcript_edit_events(self.run_id))" not in source



def test_database_can_fetch_only_audit_events_added_since_cursor(tmp_path):
    from app.database import Database
    import json

    db = Database(str(tmp_path / "audit_cursor.db"))
    campaign_id = db.create_campaign("Witchlight", "D&D", "")
    audio = tmp_path / "session.wav"
    audio.write_bytes(b"audio")
    _, recording_id = db.add_recording(campaign_id, audio)
    run_id = db.save_transcript(recording_id, "en", "large-v3", "before", json.dumps([
        {"_edit_id": "s1", "start": 0, "end": 1, "text": "before", "speaker_id": ""}
    ]))
    cursor = db.transcript_edit_event_cursor(run_id)
    db.update_transcript_run(run_id, "after", json.dumps([
        {"_edit_id": "s1", "start": 0, "end": 1, "text": "after", "speaker_id": ""}
    ]), "{}")
    events = db.transcript_edit_events_since(run_id, cursor)
    assert len(events) == 1
    assert events[0]["event_type"] == "Text corrected"
    db.close()

