"""v2.84: the editor's lower part: the everyday buttons on the bottom row and the rest in three menus, suggestions in one row
above it only when a line has any, and a speakers table that fits its contents and can be dragged. Made-up names only."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from app import window_state


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def make(app, tmp_path):
    window_state.configure(tmp_path / "window_state.ini")
    made = []

    def build(width=1450, player="Robin"):
        from app.transcript_editor import TranscriptEditor
        segs = [{"start": 2.0 * n, "end": 2.0 * n + 1, "text": "We met Brambelwick today" if n == 3 else "Yes",
                 "speaker_id": f"SPEAKER_0{n % 2}", "speaker_confirmed": False} for n in range(60)]
        smap = {"SPEAKER_00": {"role": "DM", "player": "Pat"}, "SPEAKER_01": {"role": "Player", "player": player}}
        run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": json.dumps(smap),
               "metadata_json": "{}", "model_name": "test", "device": "cpu", "recording_name": "Probe"}
        ed = TranscriptEditor(run, backup_dir=str(tmp_path), vocabulary_terms=["Bramblewick"])
        ed.show(); ed.resize(width, 900); settle(app); made.append(ed)
        return ed
    yield build
    for ed in made:
        close(ed, app)
    window_state._settings = None


def settle(app):
    for _ in range(6):
        app.processEvents()


def close(ed, app):
    if ed.isVisible():
        ed._discard_unsaved = True; ed.reject(); settle(app)


def select(ed, row, app):
    ed.table.setCurrentCell(row, 3); settle(app); ed._suggestion_timer.stop(); ed.update_suggestions(); settle(app)


MENUS = {
    "lines_btn": ["Split at | …", "Bookmark this line", "Bookmarks…", "Tick Reviewed to the next speaker change", "Next line to check", "Mark roll at line…", "Remove duplicates…"],
    "speakers_btn": ["Add speaker", "Merge IDs…", "Undo merge", "Remove speaker…", "Save voiceprints", "Forget remembered initials", "Reset…"],
    "transcript_btn": ["Alternatives…", "Tidy times…", "Show audit history", "Restore raw"],
    "more_btn": ["◀ Previous same speaker", "Events… (titled stretches of the session)", "Quests…", "Underline words Whisper was unsure of", "Show list: every choice"]}


def items(ed, name):
    return [a for a in getattr(ed, name).menu().actions() if not a.isSeparator() and (a.isVisible() or name == "more_btn")]   # v2.136: some are only there in a small window


def test_every_command_is_there_once_with_its_tooltip(make, app):
    ed = make()
    buttons = [b.text() for b in ed.findChildren(QPushButton) if b.isVisibleTo(ed)]
    for label in ("＋ Add below", "Split at cursor", "Merge previous", "Remove", "Match voices…", "Unknown speakers…", "Correct names…", "Re-transcribe range…", "⇄ Second voices…"):   # v2.89: the last four were in the menus
        assert buttons.count(label) == 1
    found = {name: [a.text().split("\t")[0] for a in items(ed, name)] for name in MENUS}
    assert found == MENUS
    everything = [t for texts in found.values() for t in texts]
    assert len(everything) == len(set(everything)) and not set(everything) & set(buttons)
    for name in ("lines_btn", "speakers_btn", "transcript_btn"):
        assert getattr(ed, name).isVisibleTo(ed)   # also with the speakers folded
        for a in items(ed, name):
            assert len(a.toolTip()) > 15, a.text()
    shown = {a.text().split("\t")[0]: a.text().split("\t")[1] for a in items(ed, "lines_btn") if "\t" in a.text()}
    assert shown["Bookmark this line"] == "Ctrl+B" and shown["Bookmarks…"] == "Ctrl+Shift+B"
    assert shown["Tick Reviewed to the next speaker change"] == "Ctrl+Shift+Enter"


def test_menu_items_and_buttons_do_their_command(make, app):
    ed = make()
    select(ed, 0, app)
    next(b for b in ed.action_btns if b.text() == "＋ Add below").click(); settle(app)
    assert ed.table.rowCount() == 61
    select(ed, 0, app)
    next(a for a in items(ed, "lines_btn") if a.text().startswith("Tick Reviewed")).trigger(); settle(app)
    assert ed._row_segment(0)["speaker_confirmed"]
    audit = next(a for a in items(ed, "transcript_btn") if a.text() == "Show audit history")
    audit.trigger(); settle(app)
    assert ed.history_window.isVisible() and audit.text().startswith("Hide")
    audit.trigger(); settle(app)
    assert not ed.history_window.isVisible() and audit.text().startswith("Show")


def test_suggestions_are_one_row_and_only_when_there_are_any(make, app):
    ed = make()
    select(ed, 3, app)
    assert ed._lower.isHidden() and ed.suggestion_toggle.text() == "💡 Suggestions (1)"   # switched off: only counted
    width = ed.table.width()
    ed.suggestion_toggle.click(); select(ed, 3, app)
    assert ed.suggestion_box.isVisibleTo(ed) and ed._lower.height() <= 60 and ed.table.width() == width
    assert ed._lower.mapTo(ed, ed._lower.rect().bottomLeft()).y() < ed.panel_btn.mapTo(ed, ed.panel_btn.rect().topLeft()).y()
    select(ed, 4, app)
    assert ed._lower.isHidden()                                                             # none: no room taken
    select(ed, 3, app)
    ed.suggestion_list.itemDoubleClicked.emit(ed.suggestion_list.item(0)); settle(app)
    assert ed._row_text(3) == "We met Bramblewick today" and ed._row_text(4) == "Yes" and ed._lower.isHidden()
    close(ed, app)
    ed = make()
    assert ed.suggestion_toggle.isChecked()                                                 # remembered
    select(ed, 3, app); ed.suggestion_list.setCurrentRow(0); ed.reject_suggestion_btn.click(); settle(app)
    assert ed._lower.isHidden() and ed._row_text(3) == "We met Brambelwick today" and "(0)" in ed.suggestion_toggle.text()


def test_the_selected_line_stays_in_sight_when_the_row_comes(make, app):
    ed = make(); ed.suggestion_toggle.click()
    ed.table.setRowHeight(0, ed.table.viewport().height() - 3 * 36 - 4)   # line 3 is the last one that fits
    select(ed, 3, app)
    y = ed.table.rowViewportPosition(3)
    assert y >= 0 and y + ed.table.rowHeight(3) <= ed.table.viewport().height()


def test_speakers_beside_suggestions(make, app):
    ed = make(); ed.panel_btn.click(); settle(app)
    assert ed.players_box.isVisibleTo(ed) and not ed.suggestion_box.isVisibleTo(ed)
    ed.suggestion_toggle.click(); select(ed, 4, app)
    assert ed.suggestion_box.isVisibleTo(ed)   # beside the speakers it takes no height, so it stays
    assert ed.suggestion_box.mapTo(ed, ed.suggestion_box.rect().topLeft()).x() >= ed.players_box.mapTo(ed, ed.players_box.rect().topRight()).x()


def test_speaker_columns_fit_their_contents(make, app):
    long_name = "Bartholomew Featherstonehaugh-Longbottom"
    ed = make(1800, long_name); ed.panel_btn.click(); settle(app)
    t = ed.mapping_table
    assert t.columnWidth(2) >= t.fontMetrics().horizontalAdvance(long_name)
    assert t.columnWidth(3) < t.columnWidth(2) / 2 and not t.horizontalScrollBar().isVisible()
    before = t.columnWidth(3)
    t.item(0, 3).setText("The one with all the maps and dice"); settle(app)
    assert t.columnWidth(3) > before


def test_speakers_can_be_dragged_narrower_and_the_width_is_kept(make, app):
    ed = make(); ed.panel_btn.click(); settle(app)
    least, full = ed._players_widths()
    assert ed._lower.sizes()[0] >= full - 2
    ed._lower.setSizes([10, 900, 900]); ed._players_dragged(); settle(app)   # as if dragged as far as it goes
    width = ed.players_box.width()
    assert abs(width - least) <= 2 and ed.mapping_table.horizontalScrollBar().maximum() > 0
    close(ed, app)
    ed = make(); settle(app)
    assert ed.panel_btn.isChecked() and abs(ed.players_box.width() - width) <= 2


def test_a_smaller_window_gives_the_speakers_less_height(make, app):
    ed = make(); ed.panel_btn.click(); ed.resize(1450, 1200)
    for n in range(2, 12):
        ed.speaker_map[f"SPEAKER_{n:02d}"] = {"role": "Guest", "player": f"Guest {n}"}
    ed._populate_speakers(); settle(app); tall = ed._lower.height()
    ed.resize(1450, 700); settle(app)
    assert ed._lower.height() < tall and ed._lower.height() <= sum(ed._left_split.sizes()) * 0.4
