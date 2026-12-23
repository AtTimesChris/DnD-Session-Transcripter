"""v2.111: the Campaign summary says which sessions' figures are out of date and works them out again. Made-up sessions."""
import json

import pytest
from PySide6.QtWidgets import QMessageBox

from app import notices, roll_refresh as rr
from app.config import APP_VERSION
from test_v266_main_window import app, window   # noqa: F401  (fixtures)

LINES = [(0, "S0", "Pat, roll me a stealth check."), (3, "S1", "12 plus 5, 17."), (20, "S0", "The goblin attacks you. Does a 19 hit?"), (23, "S1", "Yes."), (25, "S0", "That's 7 damage.")]
MAP = {"S0": {"role": "DM", "player": "Robin"}, "S1": {"role": "Player", "player": "Pat", "character": "Mira"}}


def session(w, db, tmp, name, lines=LINES, mapping=MAP):
    p = tmp / f"{name}.wav"; p.write_bytes(b"RIFF"); db.add_recording(w.current_campaign_id, str(p))
    rec = next(r["id"] for r in db.recordings(w.current_campaign_id) if r["filename"] == p.name)
    segs = [{"_edit_id": f"{name}{n}", "start": float(t), "end": t + 1.5, "speaker_id": who, "text": text, "speaker_confirmed": True} for n, (t, who, text) in enumerate(lines)]
    run = db.save_transcript(rec, "en", "probe", "x", json.dumps(segs)); db.update_transcript_run(run, "x", json.dumps(segs), json.dumps(mapping)); return rec, run


def info(**more):
    return {"run": "r", "name": "a", "saved": "2026-03-08T10:00:00+00:00", "version": "2.110", "edited": None, **more}


def test_what_is_out_of_date():
    why = lambda *a: [x["why"] for x in rr.out_of_date(a, "2.110")]
    assert why(info(), info(version="2.111"), info(version="2.110.1")) == []
    assert why(info(version=None), info(version="2.99"), info(version="2.109")) == ["found"] * 3          # as numbers: 2.99 is older than 2.110
    assert why(info(edited="2026-03-08T10:30:00+01:00"), info(edited="2026-03-08T10:30:00+00:00")) == ["edited"] and why(info(saved=None)) == ["never"]
    text = rr.in_words(rr.out_of_date([info(version=None), info(saved=None), info()], "2.110"), 3)
    assert text.startswith("The figures of 2 of 3 sessions") and "8 Mar 2026" in text and "1 never opened" in text and rr.in_words([], 3) == ""


def test_they_are_worked_out_without_a_window_and_nothing_of_yours_changes(window, app, monkeypatch):   # noqa: F811
    w, db, tmp = window; monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: pytest.fail("asked a question"))
    (_a, one), (_b, two) = session(w, db, tmp, "one"), session(w, db, tmp, "two"); db.save_roll_log(one, [])
    db.set_roll_override(two, "x", "checked", "1")
    state = lambda: ([tuple(r) for r in db.conn.execute("SELECT id,segments_json,speaker_map_json FROM transcript_runs ORDER BY id")], dict(db.roll_overrides(two)))
    before = state()
    old = {x["run"]: x["why"] for x in rr.out_of_date(db.roll_log_info(w.current_campaign_id), "2.110")}; assert old == {one: "found", two: "never"}
    seen = []; monkeypatch.setattr(notices, "notify", (lambda real: lambda *a, **k: (seen.append(a[0]) if not notices._hush else None, real(*a, **k))[1])(notices.notify))
    report = w.work_out_rolls([one, two]); app.processEvents()
    assert report.startswith("Worked out again: 2 session(s).") and w._open_editors == [] and seen == []
    kinds = [x["kind"] for x in db.roll_log(one)]; assert "roll" in kinds and db.roll_log(two) and rr.out_of_date(db.roll_log_info(w.current_campaign_id), "2.110") == []
    assert db.meta_get(rr.VERSION_KEY.format(one)) == APP_VERSION
    assert state() == before


def test_the_next_opening_still_says_what_is_new(window, app):   # noqa: F811
    w, db, tmp = window; rec, run = session(w, db, tmp, "one"); w.work_out_rolls([run]); rows = db.roll_log(run)
    db.save_roll_log(run, rows[:1]); w.work_out_rolls([run]); w.work_out_rolls([run])   # twice: what you saw last is kept, not what was worked out in between
    assert json.loads(db.meta_get(rr.UNSEEN_KEY.format(run))) == rows[:1]
    editor = w._show_editor(next(r for r in db.transcript_runs(rec) if r["id"] == run), rec); editor.roll_finder(); app.processEvents()
    assert "new row(s)" in editor._roll_finder._opened_news and not db.meta_get(rr.UNSEEN_KEY.format(run))
    editor._discard_unsaved = True; editor.reject(); app.processEvents()


def test_an_open_session_and_one_with_unsaved_edits(window, app):   # noqa: F811
    w, db, tmp = window; (rec, one), (_b, two) = session(w, db, tmp, "one"), session(w, db, tmp, "two")
    w.config["backups_dir"] = str(tmp / "bk"); draft = tmp / "bk" / "transcript_drafts" / f"{two}.json"; draft.parent.mkdir(parents=True); draft.write_text("{}")
    editor = w._show_editor(next(r for r in db.transcript_runs(rec) if r["id"] == one), rec); app.processEvents()
    report = w.work_out_rolls([one, two]); assert "1 session(s)" in report and "two (has edits that were not saved" in report and draft.exists()
    assert w._open_editors == [editor] and editor.isVisible() and db.roll_log(one) and not db.roll_log(two)
    editor._discard_unsaved = True; editor.reject(); app.processEvents()


def test_the_campaign_summary_offers_it(window, app):   # noqa: F811
    w, db, tmp = window; (rec, one), (_b, two) = session(w, db, tmp, "one"), session(w, db, tmp, "two"); db.save_roll_log(two, [{"kind": "roll", "start": 1.0, "character": "Mira"}])
    editor = w._show_editor(next(r for r in db.transcript_runs(rec) if r["id"] == one), rec); editor.roll_finder(); app.processEvents(); finder = editor._roll_finder
    finder._campaign_summary(); win = finder._campaign_win
    assert "1 of 2 sessions are out of date" in win.age_label.text() and not win.again_btn.autoDefault()
    win.again_btn.click(); app.processEvents(); new = finder._campaign_win
    assert new is not win and not hasattr(new, "again_btn") and len(db.roll_log(two)) > 1
    new.close(); editor._discard_unsaved = True; editor.reject(); app.processEvents()
