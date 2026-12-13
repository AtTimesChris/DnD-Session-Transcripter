"""v2.82: the level at the start of a session, set by hand: carried on to later sessions, the sheet of that level used,
and a note when the sheet is of another level. Made-up names only."""
import json

import pytest

from app.session_level import LEVEL_KEY, level_up_matters, levels_of, session_levels, sheets_at, stale_note
from test_v266_main_window import _session, app, window   # noqa: F401  (fixtures)


def _saved(**kw):
    return {LEVEL_KEY.format(k): v for k, v in kw.items()}


def test_a_level_holds_until_the_next_one():
    ids = ["a", "b", "c", "d"]
    assert session_levels(ids, {}) == {}
    assert session_levels(ids, _saved(b="2", d="3")) == {"b": (2, "b"), "c": (2, "b"), "d": (3, "d")}
    assert session_levels(ids, _saved(a="2", b="", c="x", d="40")) == {i: (2, "a") for i in ids}   # cleared or odd: ignored


def test_the_sheet_of_that_level_is_used():
    snaps = [{"fetched_at": "2026-12-10", "summary": {"level": 3}}, {"fetched_at": "2026-11-01", "summary": {"level": 2}}]
    assert sheets_at(snaps, 2) == [snaps[1]]
    assert sheets_at(snaps, 1) == snaps and sheets_at(snaps, None) == snaps
    assert sheets_at([{"summary": {}}], 2) == [{"summary": {}}]


def test_the_note_says_how_the_sheet_differs():
    assert stale_note(3, 3) == "" and stale_note(None, 3) == "" and stale_note(3, None) == ""
    assert "+3 on the sheet and was +2" in stale_note(5, 4)
    assert "the sheet is level 3, this session starts at level 2" in stale_note(3, 2) and "proficiency bonus is the same" in stale_note(3, 2)


def test_after_a_level_up_the_sheet_of_the_new_level_is_right():
    assert level_up_matters(2, 2) and level_up_matters(2, None) and level_up_matters(None, 2)
    assert not level_up_matters(3, 2) and not level_up_matters(4, None, said=4)
    assert level_up_matters(3, None)   # no level set: as before


def test_set_from_the_session_menu(window, app, monkeypatch):
    w, db, tmp = window
    a, _ = _session(w, db, tmp, "Night one.wav"); b, _ = _session(w, db, tmp, "Night two.wav")
    from app import main_window as mw
    monkeypatch.setattr(mw.QInputDialog, "getInt", lambda *a, **k: (2, True))
    monkeypatch.setattr(w, "_selected_recording_ids", lambda: [a]); w.set_selected_level()
    assert levels_of(db, w.current_campaign_id) == {a: (2, a), b: (2, a)}
    monkeypatch.setattr(w, "selected_recording_id", lambda: b); monkeypatch.setattr(w, "_selected_recording_ids", lambda: [b])
    w._update_session_panel()
    assert "level 2 (carried on)" in w.session_played_label.text()
    monkeypatch.setattr(mw.QInputDialog, "getInt", lambda *a, **k: (0, True))
    monkeypatch.setattr(w, "_selected_recording_ids", lambda: [a]); w.set_selected_level()
    assert levels_of(db, w.current_campaign_id) == {}


def test_the_roll_finder_gets_the_sheet_of_the_sessions_level(window, app, monkeypatch, tmp_path):
    import app.roll_finder_dialog as rfd
    import app.transcript_editor as te
    w, db, tmp = window
    rid, run_id = _session(w, db, tmp, "Night one.wav")
    lines = [{"start": 1.0, "end": 2.0, "speaker_id": "S2", "text": "Make a Stealth check."}, {"start": 3.0, "end": 4.0, "speaker_id": "S1", "text": "That's a 14."}]
    db.update_transcript_run(run_id, "x", json.dumps(lines), json.dumps({"S1": {"player": "Pat", "role": "Player"}, "S2": {"role": "DM"}}))
    entry = {"canonical_name": "Brakka", "also_known_as": "", "source_url": "https://www.dndbeyond.com/characters/123"}
    monkeypatch.setattr(type(db), "campaign_dictionary_entries", lambda self, c: [entry])
    for level in (2, 3):
        db.save_character_snapshot(w.current_campaign_id, "123", entry["source_url"],
                                   {"level": level, "skills": {}, "weapons": [], "party": [], "name": "Brakka"})
    seen = []

    class Stop(Exception):
        pass

    def fake(*a, **k):
        seen.extend(x for x in list(a) + list(k.values()) if isinstance(x, rfd.RollContext)); raise Stop
    monkeypatch.setattr(rfd, "RollFinderDialog", fake)

    def sheet():
        seen.clear()
        ed = te.TranscriptEditor(dict(db.transcript_runs(rid)[0]), backup_dir=str(tmp_path), name_db=db, campaign_id=w.current_campaign_id)
        try:
            with pytest.raises(Stop):
                ed.roll_finder()
        finally:
            ed._discard_unsaved = True; ed.close()
        return seen[0].sheet_for("Brakka")
    assert sheet()[0]["level"] == 3 and "⚠" not in sheet()[1]   # no level set: as before (the newest on that day)
    db.meta_set(LEVEL_KEY.format(rid), 2)
    assert sheet()[0]["level"] == 2 and "⚠" not in sheet()[1]
    db.meta_set(LEVEL_KEY.format(rid), 5)
    assert "this session starts at level 5" in sheet()[1]
