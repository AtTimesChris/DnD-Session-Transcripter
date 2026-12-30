"""v2.148.1: what v2.18, v2.30 and v2.46 promised, tested by what happens. The tests before looked for words in the program's own text: they broke when
code was rewritten and passed when it was wrong. Made-up lines."""
import json

import pytest
from PySide6.QtWidgets import QPlainTextEdit, QPushButton

from app import transcript_editor as te
from tests.test_v2122_phone import app, window   # noqa: F401


class Walked(list):
    """A list that counts how often somebody goes through all of it."""
    walks = 0
    def __iter__(self): self.walks += 1; return super().__iter__()


class Player:
    """The editor's player, without a sound."""
    def __init__(self, was): self.was, self.at, self.on = was, 0, False
    def setPosition(self, ms): self.at = ms
    def play(self): self.on = True
    def __getattr__(self, name): return getattr(self.was, name)


class Log:
    def __init__(self): self.slow = []
    def warning(self, text, *a): self.slow.append(text % a) if "Slow editor step" in text else None
    def __getattr__(self, _name): return lambda *a, **k: None


@pytest.fixture
def editor(app, tmp_path):   # noqa: F811
    made = []
    def make(n=4, **more):
        segs = [{"_edit_id": f"e{i}", "start": i * 2.0, "end": i * 2.0 + 1.5, "text": f"line {i}", "speaker_id": f"S{i % 2 + 1}", "speaker_confirmed": False,
                 "words": [{"word": f"w{i}", "start": i * 2.0, "end": i * 2.0 + 1}]} for i in range(n)]
        run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": json.dumps({"S9": {"role": "Player", "player": "Zed"}}),
               "metadata_json": "{}", "model_name": "test", "device": "cpu", "recording_name": "Probe"}
        ed = te.TranscriptEditor(run, backup_dir=str(tmp_path), **more); made.append(ed); return ed
    yield make
    for ed in made:
        ed._discard_unsaved = True; ed.close()


def test_reading_the_lines_does_not_search_all_lines_for_each(editor):
    walks = []
    for n in (4, 40):
        ed = editor(n); ed.segments = Walked(ed.segments); assert len(ed._read_rows()) == n; walks.append(ed.segments.walks)
    assert walks[0] == walks[1]


def test_word_times_stay_only_with_the_words_they_belong_to(editor):
    ed = editor(); ed._set_row_text(1, "something else"); rows = ed._read_rows()
    assert rows[1]["text"] == "something else" and rows[1]["words"] == [] and [r["words"][0]["word"] for r in rows if r["words"]] == ["w0", "w2", "w3"]


def test_a_box_knows_its_own_row_and_a_strange_one_has_none(editor):
    ed = editor(); ed._ensure_row(2); box = ed.table.cellWidget(2, 3); assert ed._find_widget_row(box) == 2
    other = QPlainTextEdit(); assert ed._find_widget_row(other) == -1
    other.setProperty("table_row", 2); assert ed._find_widget_row(other) == -1


def test_a_name_changes_its_labels_and_only_a_role_filters_again(editor, monkeypatch):
    ed = editor(); filtered = []; monkeypatch.setattr(ed, "apply_speaker_filter", lambda *a: filtered.append(1)); t = ed.mapping_table
    row = next(r for r in range(t.rowCount()) if t.item(r, 0).text() == "S1"); ed._mapping_refresh_timer.stop(); filtered.clear()
    t.item(row, 2).setText("Mira"); ed._mapping_refresh_timer.stop(); ed._flush_mapping_refresh()
    label = lambda sid: ed.speaker_filter.itemText(ed.speaker_filter.findData(sid))
    assert ed.speaker_map["S1"]["player"] == "Mira" and "Mira" in label("S1") and "Mira" not in label("S2") and not filtered
    t.cellWidget(row, 1).setCurrentText("Player"); ed._mapping_refresh_timer.stop(); ed._flush_mapping_refresh(); assert len(filtered) == 1


def test_playing_the_shown_lines_leaves_your_line_chosen(editor):
    ed = editor(); was = ed.player; ed.player = Player(was)
    try:
        ed.table.setCurrentCell(0, 3); ed.table.setRowHidden(1, True); ed._filtered_playback_queue = ["e1", "gone", "e2", "e3"]; ed._play_next_filtered_segment()
        assert ed.player.on and ed.player.at == 4000 and ed.segment_stop_ms == 5500 and ed._filtered_playback_queue == ["e3"] and ed.table.currentRow() == 0
    finally:
        ed.player = was


def test_the_speakers_are_found_once_and_a_new_one_is_there(editor):
    ed = editor(); assert ed._speaker_ids() == ["S1", "S2", "S9"]
    ed.segments = Walked(ed.segments); ed._speaker_ids(); assert ed.segments.walks == 0
    ed.add_speaker(); assert len(ed._speaker_ids()) == 4


def test_saving_tells_only_what_is_new(app, tmp_path):   # noqa: F811
    from app.database import Database
    path = str(tmp_path / "x.sqlite3"); db = Database(path); c = db.create_campaign("Probe"); wav = tmp_path / "a.wav"; wav.write_bytes(b"RIFF"); _new, rec = db.add_recording(c, str(wav))
    seg = lambda text: [{"_edit_id": "e1", "start": 0, "end": 1, "text": text, "speaker_id": ""}]; run = db.save_transcript(rec, "en", "probe", "one", json.dumps(seg("one"))); told = []
    for text in ("two", "three"):
        w = te.TranscriptSaveWorker(path, run, tmp_path / "drafts" / "d.json", {"segments": seg(text), "text": text, "speaker_map": {}}); w.saved.connect(told.append); w.run(); assert not w.error_message
    assert [len(x) for x in told] == [1, 1] and "three" in json.dumps(told[1]) and len(db.transcript_edit_events(run)) >= 2; db.close()


def test_only_the_work_of_correct_names_is_timed(editor, monkeypatch):
    """v2.30r1 logged the whole review, open for minutes while you tick, as a slow step."""
    ed = editor(); ed.logger = log = Log(); ed.name_db, ed.campaign_id = object(), "c"; now = [0.0]
    monkeypatch.setattr(te.time, "perf_counter", lambda: now.__setitem__(0, now[0] + 100) or now[0]); monkeypatch.setattr(ed, "_open_name_review", lambda _ids: None)
    ed.correct_names(); assert not [x for x in log.slow if "name" in x]
    ed._apply_name_corrections([]); assert [x for x in log.slow if "_apply_name_corrections" in x]
    ed.name_db = None


def test_an_and_sign_shows_on_the_buttons(window):   # noqa: F811
    texts = {b.text() for b in window[0].findChildren(QPushButton)}
    assert {"Import D&&D books…", "D&&D books…", "Campaign names && character sheets"} <= texts   # one & would be an underline
