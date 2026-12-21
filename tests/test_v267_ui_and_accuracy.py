"""v2.67: English for every Whisper run, the editor's transport bar / folding panels / tools strip, the roll finder's two
panes and Possible rolls, Correct names leaving ordinary words alone, Campaign names menus and near-duplicates.
Made-up names only."""
import json

import pytest

from app.name_review import COMMON_CAPITALISED, NameIndex, find_suggestions, near_duplicate_names
from app.possible_rolls import key_of, possible_rolls
from app.range_transcribe import run_language, whisper_options

DM = "s0"


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ---- Qt-free ----------------------------------------------------------------------------------------------------------

def test_language_english_unless_detect():
    assert run_language("en") == "en" and run_language(None) == "en"
    assert run_language("detect") is None and run_language("auto") is None
    assert whisper_options(0.4, 5, True, True, "en")["language"] == "en"
    assert "language" not in whisper_options(0.4, 5, True, True, "detect")
    from app.config import default_config
    assert default_config()["whisper_language"] == "en"
    from app.transcription import TranscriptionWorker
    assert TranscriptionWorker("rec", "x.wav").language == "en"
    assert TranscriptionWorker("rec", "x.wav", language="detect").language is None


def _line(t, sid, text, i, reviewed=False):
    return {"start": float(t), "end": float(t) + 1.5, "speaker_id": sid, "text": text, "_edit_id": i, "speaker_confirmed": reviewed}


SEGS = [_line(0, DM, "Make a stealth check.", "a"), _line(4, "s1", "Eighteen.", "b", True),
        _line(8, "s2", "We walk 30 feet.", "c"), _line(100, "s1", "I have four apples.", "d"),
        _line(200, DM, "Okay Robin, your turn.", "e"), _line(203, "s2", "I attack the goblin.", "f"),
        _line(206, "s2", "That's a 15.", "g"), _line(208, DM, "A 15 hits.", "h")]


def test_possible_rolls_ranked_and_filtered():
    got = possible_rolls(SEGS, dm={DM})
    assert [c["edit_id"] for c in got] == ["g", "b"]            # v2.83: the DM says 15 back: first; 30 feet is a distance; "four apples" follows no ask;
    assert got[1]["number"] == 18 and got[1]["reviewed"]         # the DM's own line is never a candidate
    assert "ask for a roll" in got[1]["why"] and "declared attack" in got[0]["why"] and "says it back" in got[0]["why"]
    assert [c["edit_id"] for c in possible_rolls(SEGS, taken_starts=[4.0], dm={DM})] == ["g"]      # already a roll
    assert [c["edit_id"] for c in possible_rolls(SEGS, dm={DM}, dismissed={key_of(SEGS[1])})] == ["g"]


def test_correct_names_leaves_ordinary_words_and_finds_near_duplicates():
    index = NameIndex([{"canonical_name": "Maid", "aliases": ""}], people=["Chris"])
    segs = [{"_edit_id": "1", "start": 0, "speaker_id": "S", "text": "Oh Christ, the Aids were late and Chriss agreed.",
             "speaker_confirmed": False}]
    heard = {s["heard"] for s in find_suggestions(segs, index, set())[0]}
    assert "Christ" not in heard and "Aids" not in heard and "christ" in COMMON_CAPITALISED
    assert "Chriss" in heard                                      # a real near miss is still offered
    pairs = near_duplicate_names(["Zorbo", "Zorbo the Bold", "Mira", "The Gilded Probe", "Gilded Probe", "Of"])
    assert ("Zorbo", "Zorbo the Bold") in pairs and ("Gilded Probe", "The Gilded Probe") in pairs
    assert not any("Mira" in p or "Of" in p for p in pairs)


# ---- windows ----------------------------------------------------------------------------------------------------------

def test_audio_settings_language_option(app):
    from app.audio_settings import AudioSettingsDialog
    from app.config import default_config
    d = AudioSettingsDialog(default_config())
    assert d.values()["whisper_language"] == "en"
    d.language.setCurrentIndex(1)
    assert d.values()["whisper_language"] == "detect"
    d.device.setCurrentText("cuda"); d.compute.setCurrentText("int8_float16")
    assert "int8_float16" in d.current_note.text()                # the note says what is set now


def _editor(tmp_path, segs, speaker_map=None):
    from app.transcript_editor import TranscriptEditor
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs),
           "speaker_map_json": json.dumps(speaker_map or {}), "metadata_json": "{}", "model_name": "test", "device": "cpu",
           "recording_name": "Probe"}
    return TranscriptEditor(run, backup_dir=str(tmp_path))


def test_editor_transport_folds_and_tools(app, tmp_path):
    segs = [{"start": 0.0, "end": 1.0, "text": "Hello there", "speaker_id": "SPEAKER_00", "speaker_confirmed": True},
            {"start": 2.0, "end": 3.0, "text": "General", "speaker_id": "SPEAKER_01", "speaker_confirmed": False}]
    smap = {"SPEAKER_00": {"role": "DM", "player": "Pat"}, "SPEAKER_01": {"role": "Player", "player": "Robin"}}
    ed = _editor(tmp_path, segs, smap)
    try:
        ed.show(); app.processEvents()
        bar = [ed.transport.itemAt(i).widget() for i in range(ed.transport.count()) if ed.transport.itemAt(i).widget()]
        for w in (ed.play_segment_btn, ed.pause_btn, ed.stop_btn, ed.seek_slider, ed.more_btn):
            assert w in bar                                       # one row
        sound = [ed.filter_row.itemAt(i).widget() for i in range(ed.filter_row.count())]   # v2.83: beside the Show list
        assert all(w in sound for w in (ed.speed_slider, ed.volume_slider, ed.boost_combo))
        assert not ed.play_filtered_btn.isVisibleTo(ed)           # under ⋯ More
        assert [a.text() for a, _b in ed._more_actions][0] == ed.play_filtered_btn.text()
        assert ed.tool_rolls_btn.text().endswith("not opened") and ed.tool_gaps_btn.text().endswith("not opened")
        assert ed.tool_dupes_btn.text().startswith("Review duplicates · ")
        assert not ed.suggestion_box.isVisibleTo(ed) and ed.suggestion_toggle.text().startswith("💡 Suggestions (")
        ed.suggestion_toggle.click(); app.processEvents()         # real click opens the column
        assert ed.suggestion_box.isVisibleTo(ed)
        assert ed._mapping_complete() and not ed.mapping_fold.is_open() and "all mapped" in ed.mapping_fold.header.text()
        ed.panel_btn.click(); app.processEvents()                 # v2.83: the lower panel starts folded away
        ed.mapping_fold.header.click(); app.processEvents()
        assert ed.mapping_fold.is_open() and ed.mapping_table.isVisibleTo(ed)
        segments_fold = next(f for f in ed._folds if f.title == "Segments")
        segments_fold.header.click(); assert not segments_fold.content.isVisibleTo(ed)
        assert ed.table.verticalHeader().defaultSectionSize() == 36
    finally:
        ed._discard_unsaved = True; ed.reject()


def test_editor_mapping_stays_open_until_mapped(app, tmp_path):
    segs = [{"start": 0.0, "end": 1.0, "text": "Hello", "speaker_id": "SPEAKER_00", "speaker_confirmed": False}]
    ed = _editor(tmp_path, segs, {"SPEAKER_00": {"role": "Unknown"}})
    try:
        assert not ed._mapping_complete() and ed.mapping_fold.is_open()
    finally:
        ed._discard_unsaved = True; ed.reject()


def _finder(segs, overrides):
    from app.roll_finder import find_rolls, find_damage_taken
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segs, dm={DM}), "segments": segs, "taken": find_damage_taken(segs, ["Mira"])},
        who=lambda sid: {"s0": "Pat", "s1": "Robin", "s2": "Sam"}.get(sid, sid), role=lambda sid: "DM" if sid == DM else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == DM else ({"s1": "Mira", "s2": "Zorbo"}.get(sid, ""), {}, ""),
        sheet_for=lambda c: ({}, ""), people=lambda: ["Mira", "Zorbo"], speakers=lambda: [("s0", "Pat"), ("s1", "Robin")],
        overrides=lambda: dict(overrides),
        set_override=lambda k, f, v: overrides.__setitem__((k, f), v) if v else overrides.pop((k, f), None),
        save_log=lambda rows: None, apply_texts=lambda *a, **k: 0, play=None, pause=None, go_to=None, edit_players=None)
    return RollFinderDialog(ctx, lambda s: f"00:{int(s) // 60:02d}:{int(s) % 60:02d}")


def test_roll_finder_two_panes_and_possible_rolls(app):
    from app.roll_finder_dialog import C_CHECK, C_NOTE, C_OUT, C_TARGET, C_TIME, C_WHO
    segs = [_line(10, DM, "Make a stealth check.", "a"), _line(14, "s1", "I got 18.", "b"),
            _line(300, DM, "Okay Sam, your turn.", "c"), _line(303, "s2", "Twelve, maybe.", "d", True),
            _line(900, DM, "That is it for tonight.", "e")]
    ov = {}
    d = _finder(segs, ov)
    d.show(); app.processEvents()
    for c in (C_TIME, C_CHECK, C_WHO, C_OUT):
        assert not d.table.isColumnHidden(c)
    assert d.table.isColumnHidden(C_NOTE) and d.table.isColumnHidden(C_TARGET)      # on the right instead
    d.table.setCurrentCell(0, C_TIME); app.processEvents()
    assert "Asked for" in d.details.text() and "Stealth" in d.details.text()
    d.all_cols_btn.click(); assert not d.table.isColumnHidden(C_TARGET)
    d.all_cols_btn.click(); assert d.table.isColumnHidden(C_TARGET)
    assert not d._help_widgets[0].isVisibleTo(d)                                     # the explanation is behind ⓘ Help / F1
    assert d.timeline.maximumHeight() >= 30
    win = d._possible_rolls(); app.processEvents()
    assert [c["edit_id"] for c in win.items] == ["d"] and win.table.item(0, 2).text() == "12"
    added = []
    d._add_roll = lambda seg, **k: added.append(seg["_edit_id"])
    win.add_btn.click(); assert added == ["d"]                                       # A / Add roll…: Add roll on that line
    win.dismiss_btn.click(); app.processEvents()
    assert ov.get(("possible|303.0", "possible_dismissed")) == "1" and win.items == []
    win.close(); d.reject()


def test_campaign_names_menus_dates_and_near_duplicates(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog
    from app.campaign_dictionary import CampaignDictionaryDialog, C_AKA, C_NAME, C_REF
    from app.database import Database
    db = Database(str(tmp_path / "names.sqlite3")); cid = db.create_campaign("Probe")
    d = CampaignDictionaryDialog(db, cid)
    assert list(d.menu_buttons) == ["Names ▾", "Characters ▾", "D&&D Beyond ▾"]
    assert "Merge near-duplicates…" in [a.text() for a in d.menu_buttons["Names ▾"].menu().actions()]
    d._append("Zorbo"); d._append("Zorbo the Bold", refreshed="2026-10-31T14:05+00:00"); d._append("Mira")
    row = next(r for r in range(d.table.rowCount()) if d._text(r, C_NAME) == "Zorbo the Bold")
    assert d.table.item(row, C_REF).text() == "31 Oct 2026 14:05" and d._text(row, C_REF) == "2026-10-31T14:05+00:00"

    def tick_all(dlg):
        for i in range(dlg._list.count()):
            dlg._list.item(i).setCheckState(Qt.Checked)
        return QDialog.Accepted
    monkeypatch.setattr(QDialog, "exec", tick_all)
    next(a for a in d.menu_buttons["Names ▾"].menu().actions() if a.text() == "Merge near-duplicates…").trigger()
    names = [d._text(r, C_NAME) for r in range(d.table.rowCount())]
    assert "Zorbo" not in names and "Zorbo the Bold" in names
    row = names.index("Zorbo the Bold")
    assert d._text(row, C_AKA) == "Zorbo"
    d.reject(); db.close()
