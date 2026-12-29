"""v2.66: the main window's session list (titles, played-on dates, three progress bars), the Selected session panel,
the folding queue, Checked gaps in Suggested ranges, the roll finder's "% checked" kept when it closes, and voiceprints
not saved again when nothing changed. Real Qt signals; made-up names only."""
import copy
import json
import logging
import wave

import pytest

from app import notices, theme

DM = "s0"


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    from app.config import load_config
    from app.database import Database
    from app.main_window import MainWindow
    cfg = copy.deepcopy(load_config()); theme.configure(cfg)
    db = Database(str(tmp_path / "probe.sqlite3")); db.create_campaign("Probe")
    w = MainWindow(db, cfg, logging.getLogger("probe")); w.show(); app.processEvents()
    w.campaign_list.setCurrentRow(-1); w.campaign_list.setCurrentRow(0); app.processEvents()
    yield w, db, tmp_path
    w._queue_running = False; w.hide(); db.close()


def _wav(path):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b"\0\0" * 1600)
    return path


def _segments(reviewed):
    return [{"start": float(i), "end": float(i) + 0.9, "speaker_id": "S1" if i % 2 else "S2", "text": f"Line {i}",
             "speaker_confirmed": i < reviewed} for i in range(4)]


def _session(w, db, tmp, name="DnD Probe Night 3 - Trimmed copy.wav", reviewed=1):
    w._import_paths([str(_wav(tmp / name))])
    rid = db.recordings(w.current_campaign_id)[-1]["id"]
    run_id = db.save_transcript(rid, "en", "probe", "x", json.dumps(_segments(reviewed)))
    db.update_transcript_run(run_id, "x", json.dumps(_segments(reviewed)), json.dumps({"S1": {"player": "Pat"}}))
    w.refresh_recordings()
    return rid, run_id


def test_titles_dates_and_bars(window, app):
    from app.main_window import COL_TITLE, COL_PLAYED, COL_SPEAKERS, COL_GAPS, COL_ROLLS, RECORDING_COLUMNS
    from app.session_list import ROLL_PROGRESS_KEY, GAP_PROGRESS_KEY
    w, db, tmp = window
    rid, run_id = _session(w, db, tmp)
    t = w.recording_table
    assert [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())] == RECORDING_COLUMNS
    assert t.item(0, COL_TITLE).text() == "Probe Night 3"
    assert "DnD Probe Night 3 - Trimmed copy.wav" in t.item(0, COL_TITLE).toolTip()
    assert t.item(0, COL_PLAYED).text().endswith("?")                     # v2.67: the file's date, suggested in grey
    bars = {c: t.cellWidget(0, c).bar for c in (COL_SPEAKERS, COL_GAPS, COL_ROLLS)}
    assert bars[COL_SPEAKERS].value() == 25 and bars[COL_SPEAKERS].format() == "1/4"
    assert "Voice samples" in t.item(0, COL_SPEAKERS).toolTip()
    assert bars[COL_GAPS].format() == "not opened" and not bars[COL_GAPS].isEnabled()
    assert bars[COL_ROLLS].format() == "not opened"
    db.meta_set(ROLL_PROGRESS_KEY.format(run_id), json.dumps({"pct": 40, "done": 2, "rows": 5}))
    db.meta_set(GAP_PROGRESS_KEY.format(run_id), json.dumps({"checked": 3, "total": 4}))
    db.set_recording_title(rid, "The Probe Feast"); db.set_recording_played_on(rid, "2026-10-31")
    w.refresh_recordings(); app.processEvents()
    bars = {c: t.cellWidget(0, c).bar for c in (COL_GAPS, COL_ROLLS)}
    assert bars[COL_ROLLS].value() == 40 and bars[COL_ROLLS].format() == "40%" and bars[COL_ROLLS].text() == "40%"
    assert bars[COL_GAPS].value() == 75 and bars[COL_GAPS].format() == "3/4"
    assert t.item(0, COL_TITLE).text() == "The Probe Feast" and t.item(0, COL_PLAYED).text() == "31 Oct 2026"


def test_rename_and_played_on_from_the_menu(window, app, monkeypatch):
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QDialog, QInputDialog
    from app.main_window import COL_TITLE, COL_PLAYED
    w, db, tmp = window
    rid, _run = _session(w, db, tmp)
    w.recording_table.selectRow(0); app.processEvents()
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("  Moonlit   Probe ", True))
    act = next(a for a in w._recording_menu.actions() if a.text() == "Rename session…")
    act.trigger(); app.processEvents()
    assert db.get_recording(rid)["display_title"] == "Moonlit Probe"
    assert w.recording_table.item(0, COL_TITLE).text() == "Moonlit Probe"
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Probe Night 3", True))   # the default again: stored empty
    act.trigger(); assert db.get_recording(rid)["display_title"] == ""

    def pick(dlg):
        dlg._date_edit.setDate(QDate(2026, 11, 7)); return QDialog.Accepted
    monkeypatch.setattr(QDialog, "exec", pick)
    next(a for a in w._recording_menu.actions() if a.text() == "Set played-on date…").trigger(); app.processEvents()
    assert db.get_recording(rid)["played_on"] == "2026-11-07"
    assert w.recording_table.item(0, COL_PLAYED).text() == "7 Nov 2026"
    assert "7 Nov 2026" in w.session_played_label.text()


def test_selected_session_panel(window, app):
    w, db, tmp = window
    _session(w, db, tmp)
    w._clear_recording_selection(); app.processEvents()
    assert w.session_stack.currentWidget() is w.session_hint and w.session_hint.text() == "Pick a session in the list above"
    w.recording_table.selectRow(0); app.processEvents()          # itemSelectionChanged updates the panel
    assert w.session_stack.currentIndex() == 1
    assert w.session_title_label.text() == "Probe Night 3"
    assert w.played_accept_btn.isVisibleTo(w) and w.session_played_label.text().endswith("(the file's date)")
    w.played_accept_btn.click(); app.processEvents()                 # accept the suggestion
    rec = db.recordings(w.current_campaign_id)[0]
    assert rec["played_on"] and not w.played_accept_btn.isVisibleTo(w)
    assert "DnD Probe Night 3 - Trimmed copy.wav" in w.session_file_label.text()
    assert w.session_version_label.text().startswith("Version 1 of 1 (newest)")
    for b in (w.view_transcript_btn, w.roll_finder_btn, w.points_btn, w.summary_btn, w.panel_diarize_btn, w.panel_transcribe_btn):
        assert b.isEnabled(), b.text()
    assert not w.compare_versions_btn.isEnabled()                    # one version only
    opened = []
    ed = type("E", (), {"roll_finder": lambda s: opened.append("rf"), "points_window": lambda s: opened.append("wh"), "session_summary": lambda s: opened.append("ss")})()
    shown = db.transcript_runs(rec["id"])[0]["id"]

    def beside(run, rid, show):   # v2.141: opened without the editor on screen
        assert (run["id"], rid) == (shown, rec["id"]); show(ed)
    w._open_beside = beside
    w.roll_finder_btn.click(); w.points_btn.click(); w.summary_btn.click(); app.processEvents()
    assert opened == ["rf", "wh", "ss"]
    del w._open_beside


def test_queue_folds_and_opens(window, app):
    w, db, tmp = window
    rid, _run = _session(w, db, tmp)
    w.refresh_jobs(); app.processEvents()
    assert w._queue_folded and not w.jobs_table.isVisibleTo(w) and w.queue_toggle.text() == "▸"
    w.queue_toggle.click(); app.processEvents()                    # opened by hand while idle: stays open
    assert not w._queue_folded and w.jobs_table.isVisibleTo(w)
    w.refresh_jobs(); assert not w._queue_folded
    w.queue_toggle.click(); assert w._queue_folded
    db.add_processing_task(rid, "transcribe"); w.refresh_jobs(); app.processEvents()   # a task: opens by itself
    assert not w._queue_folded and w.jobs_table.isVisibleTo(w)
    db.clear_pending_processing_tasks(); w.refresh_jobs()          # nothing left: folds again
    assert w._queue_folded


def test_suggested_ranges_checked_column(app):
    from PySide6.QtCore import Qt
    from app.range_dialogs import SuggestedRangesDialog, S_DONE, S_TIME
    ranges = [{"start": 10.0, "end": 20.0, "reasons": ["Gap with sound"], "details": [], "text": "— nothing"},
              {"start": 30.0, "end": 40.0, "reasons": ["Gap with sound"], "details": [], "text": "— nothing"},
              {"start": 50.0, "end": 55.0, "reasons": ["Repeated text"], "details": [], "text": "again again"}]
    d = SuggestedRangesDialog(lambda loose: [dict(r) for r in ranges], lambda s: f"00:00:{int(s):02d}.000",
                              tried=[(30.0, 40.0)], checked=[(70.0, 80.0, True)])
    assert d.table.horizontalHeaderItem(S_DONE).text() == "Checked"
    assert d.gap_counts() == (2, 3)                                  # tried 30-40, and an old gap filled since
    row = next(i for i in range(d.table.rowCount()) if d.table.item(i, S_TIME).text().endswith("10"))
    d.table.item(row, S_DONE).setCheckState(Qt.Checked)             # itemChanged
    assert d.gap_counts() == (3, 3)
    assert [70.0, 80.0, True] in d.checked_entries() and [10.0, 20.0, True] in d.checked_entries()
    d.hide_tried.setChecked(True)
    assert d.table.rowCount() == 1                                   # only the unchecked repeated-text row is left
    d.close()


def test_roll_finder_saves_its_figure_when_it_closes(app):
    from app.roll_finder import find_rolls, find_damage_taken
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    segs = [{"start": 10.0, "end": 12.0, "speaker_id": DM, "text": "Make a stealth check.", "_edit_id": "a"},
            {"start": 14.0, "end": 16.0, "speaker_id": "s1", "text": "I got 18.", "_edit_id": "b"},
            {"start": 600.0, "end": 602.0, "speaker_id": DM, "text": "Okay, that's it.", "_edit_id": "c"}]
    saved, overrides = [], {}
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segs, dm={DM}), "segments": segs, "taken": find_damage_taken(segs, ["Mira"])},
        who=lambda sid: {"s0": "Pat", "s1": "Robin"}.get(sid, sid), role=lambda sid: "DM" if sid == DM else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == DM else ("Mira", {}, ""), sheet_for=lambda c: ({}, ""),
        people=lambda: ["Mira"], speakers=lambda: [("s0", "Pat"), ("s1", "Robin")], overrides=lambda: dict(overrides),
        set_override=lambda k, f, v: overrides.__setitem__((k, f), v), save_log=lambda rows: None,
        apply_texts=lambda *a, **k: 0, play=None, pause=None, go_to=None, edit_players=None,
        save_progress=lambda pct, done, rows: saved.append((pct, done, rows)))
    d = RollFinderDialog(ctx, lambda s: f"00:{int(s) // 60:02d}:{int(s) % 60:02d}")
    d.show(); app.processEvents(); d.reject(); app.processEvents()
    assert saved and saved[-1][2] >= 1 and 0 <= saved[-1][0] <= 100


def test_voiceprints_only_when_reviewed_lines_changed(window, app, monkeypatch):
    import app.speaker_recheck as sr
    w, db, tmp = window
    rid, run_id = _session(w, db, tmp)
    db.save_voice_basis(run_id, [{"start": 0, "end": 4, "speaker_id": "SPEAKER_00"}], {"SPEAKER_00": [0.1, 0.2]})
    calls = []
    monkeypatch.setattr(sr, "voiceprints_from_review", lambda *a, **k: calls.append(1) or [])
    from app.session_list import review_signature
    w._open_signatures = {run_id: review_signature(_segments(1), {"S1": {"player": "Pat"}})}
    assert w.update_voiceprints_from_review(run_id, quiet=True, only_if_changed=True) == 0
    assert calls == []                                               # nothing changed since the editor opened
    db.update_transcript_run(run_id, "x", json.dumps(_segments(3)), json.dumps({"S1": {"player": "Pat"}}))
    w._open_signatures = {run_id: review_signature(_segments(1), {"S1": {"player": "Pat"}})}
    w.update_voiceprints_from_review(run_id, quiet=True, only_if_changed=True)
    assert calls == [1]                                              # two more lines ticked Reviewed
    w.update_voiceprints_from_review(run_id, quiet=True, only_if_changed=True)
    assert calls == [1]                                              # unchanged since the last save
    w.update_voiceprints_from_review(run_id)                         # Save voiceprints now: always
    assert calls == [1, 1]
