"""v2.73: checkpoint saving that never stops a transcription, Edit roll keeping every field, Possible rolls' Probably
column, healing whose amount was not said (estimated), the summary's Stats views, quotes credited in or out of
character, transcript notes named after the session, and freeing disk space. Made-up names and lines only."""
import json
import os
import time
from pathlib import Path

import pytest

from tests.test_v263_manual import DM, _dialog, seg


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ---- transcription: checkpoints and reasons ----------------------------------------------------------------------

def test_a_refused_replace_is_tried_again():
    from app.transcription import replace_with_retry
    calls = []

    def flaky(a, b):
        calls.append((a, b))
        if len(calls) < 3:
            raise PermissionError("[WinError 5] Access is denied")
    assert replace_with_retry("a", "b", replace=flaky, sleep=lambda s: None) == 3

    def never(a, b):
        raise PermissionError("[WinError 5] Access is denied")
    with pytest.raises(PermissionError):
        replace_with_retry("a", "b", tries=3, replace=never, sleep=lambda s: None)


def test_a_checkpoint_that_cannot_be_written_does_not_stop_the_run(tmp_path, monkeypatch):
    import app.transcription as tr

    class Fake:
        checkpoint_path = tmp_path / "run.checkpoint.json"

    def refuse(a, b, **k):
        raise PermissionError("[WinError 5] Access is denied")
    monkeypatch.setattr(tr, "replace_with_retry", refuse)
    f = Fake()
    tr.TranscriptionWorker._write_checkpoint(f, "rec", [], [], {}, "RUNNING")   # no exception
    assert f.checkpoint_skips == 1 and "Access is denied" in f.checkpoint_error
    monkeypatch.setattr(tr, "replace_with_retry", lambda a, b, **k: os.replace(a, b))
    tr.TranscriptionWorker._write_checkpoint(f, "rec", [], [], {}, "RUNNING")
    assert f.checkpoint_skips == 0 and json.loads(Fake.checkpoint_path.read_text(encoding="utf-8"))["state"] == "RUNNING"


def test_a_failure_says_why_in_plain_words():
    from app.transcription import failure_reason
    assert failure_reason("PermissionError: [WinError 5] Access is denied: 'x.tmp' -> 'x'").startswith("Windows would not let")
    assert "memory" in failure_reason("RuntimeError: CUDA failed with error out of memory")
    assert failure_reason("ValueError: something odd") == "ValueError: something odd"
    assert failure_reason("") == "no reason was given"


# ---- Edit roll keeps every field ----------------------------------------------------------------------------------

def test_unkept_fields_lists_what_a_found_row_cannot_hold():
    from app.manual_roll import unkept_fields
    opened = {"check": "Death save", "who": "Mira", "lines": {"ask": "e10", "roll": "e10"}}
    assert unkept_fields(dict(opened), opened) == []
    assert unkept_fields(dict(opened, nat=1, outcome="fail", note="x"), opened) == ["Natural"]
    assert unkept_fields(dict(opened, lines={"ask": "e10", "roll": "e40"}), opened) == ["Roll said on"]
    assert unkept_fields(dict(opened, dc=10, dice=1), opened) == ["DC"]


def test_edit_roll_on_a_roll_with_no_number_keeps_the_natural_one(app, monkeypatch):
    """The fault from 2026-12-07: a death save whose number was never said, edited to a natural 1 with a later line:
    only the note was kept. Now the roll is saved as yours (with everything) and the finder's row set to Ignore."""
    from PySide6.QtWidgets import QDialog
    import app.roll_finder_dialog as rfd
    segs = [seg(10, DM, "Mira, make a death save."), seg(13, "s1", "Okay, here goes."), seg(40, DM, "Was it a 1? Yes, a 1.")]
    ov = {}
    d = _dialog(segs, ov)
    row = next(x for x in d.all_rows if x["type"] == "roll" and not x.get("result") and x["check"][0] == "death")
    calls = {"n": 0}

    class Fake:
        def __init__(self, *a, existing=None, **k): self.existing = existing or {}
        def exec(self): return QDialog.Accepted
        def values(self):
            calls["n"] += 1
            base = {"check": "Death save", "who": "Mira", "lines": dict(self.existing.get("lines") or {})}
            if calls["n"] == 1:
                return base   # as the window opened
            base["lines"]["roll"] = "e40"
            return dict(base, nat=1, note="a natural 1, found out later")
    monkeypatch.setattr(rfd, "AddRollDialog", Fake)
    d._add_roll(next(s for s in segs if s["_edit_id"] == row["edit_id"]), edit_row=row)
    added = [json.loads(v) for (k, f), v in ov.items() if f == "added"]
    assert len(added) == 1 and added[0]["nat"] == 1 and added[0]["note"] == "a natural 1, found out later"
    assert ov[(row["key"], "outcome")] == "ignore"
    d.close()


def test_edit_roll_that_fits_still_fills_the_finders_row(app, monkeypatch):
    from PySide6.QtWidgets import QDialog
    import app.roll_finder_dialog as rfd
    segs = [seg(10, DM, "Make a stealth check."), seg(14, "s1", "I got 18.")]
    ov = {}
    d = _dialog(segs, ov)
    row = next(x for x in d.all_rows if x["type"] == "roll" and x.get("result"))

    class Fake:
        def __init__(self, *a, existing=None, **k): pass
        def exec(self): return QDialog.Accepted
        def values(self): return {"check": "Stealth check", "total": 18, "who": "Mira", "adv": "adv", "lines": {}}
    monkeypatch.setattr(rfd, "AddRollDialog", Fake)
    d._add_roll(next(s for s in segs if s["_edit_id"] == row["edit_id"]), edit_row=row)
    assert not any(f == "added" for (_k, f) in ov) and ov[(row["key"], "adv")] == "adv"
    d.close()


# ---- Possible rolls: Probably ------------------------------------------------------------------------------------

def test_possible_rolls_say_what_the_roll_probably_is():
    from app.possible_rolls import possible_rolls, probably
    assert probably("ask", "Give me a stealth check.", "Fourteen") == "Stealth check"
    assert probably("attack", "I swing at him.", "Fifteen") == "Attack roll"
    assert probably("turn", "You're up.", "that's 9 damage") == "Damage"
    assert probably("ask", "Roll for it.", "I heal you for 6") == "Healing"
    assert probably("turn", "You're up.", "Twelve") == ""
    segs = [seg(10, DM, "Give me a perception check."), seg(14, "s1", "Fourteen.")]
    c = possible_rolls(segs, dm={DM})
    assert c and c[0]["probably"] == "Perception check" and c[0]["trigger_start"] == 10.0


def test_the_possible_rolls_window_has_a_probably_column(app):
    import app.roll_finder_dialog as rfd
    segs = [seg(10, DM, "Give me a perception check."), seg(14, "s1", "Fourteen."), seg(30, "s2", "I chat about my sword.")]
    d = _dialog(segs, {})
    d._possible_list = lambda: [{"key": "possible|14.0", "start": 14.0, "end": 16.0, "edit_id": "e14", "speaker_id": "s1",
                                 "text": "Fourteen.", "number": 14, "why": "after an ask for a roll (4 s before)", "score": 4,
                                 "reviewed": False, "probably": "Perception check", "trigger_text": "Give me a perception check.",
                                 "trigger_start": 10.0}]
    win = rfd.PossibleRollsDialog(d)
    assert win.table.horizontalHeaderItem(3).text() == "Probably" and win.table.item(0, 3).text() == "Perception check"
    win.close(); d.close()


# ---- healing not said aloud --------------------------------------------------------------------------------------

def _pasty_lines():
    return [seg(100, DM, "Mags has honey pasties to go."), seg(102, "s1", "Oh, lovely."), seg(105, DM, "This is a potion of healing that goes off in a day."),
            seg(900, DM, "Eat your pasties."), seg(902, "s2", "Yeah, I'll eat one of my pasties. Is this the d6?"),
            seg(905, "s1", "Do you need my pasties?"), seg(910, "s2", "I'm fine. I've been missing like five HP.")]


def test_an_item_explained_as_healing_is_learned():
    from app.unsaid_healing import learned_items
    assert list(learned_items(_pasty_lines(), dm={DM})) == ["pastie"]


def test_an_item_eaten_with_its_die_named_gives_an_estimate():
    from app.unsaid_healing import unsaid_healing, note_for
    got = unsaid_healing(_pasty_lines(), dm={DM})
    assert len(got) == 1                                   # not the DM's "eat your pasties", not the question
    c = got[0]
    assert (c["start"], c["dice"], c["estimate"], c["low"], c["high"], c["missing"]) == (902.0, "1d6", 4, 1, 5, 5)
    assert "1 to 5" in note_for(c) and "5 HP said to be missing" in note_for(c)
    assert unsaid_healing(_pasty_lines(), dm={DM}, said_times=[915.0]) == []   # its amount was said: a row exists


def test_a_potion_drunk_uses_the_potion_dice():
    from app.unsaid_healing import unsaid_healing, estimate
    got = unsaid_healing([seg(10, "s1", "I drink a potion.")], dm={DM})
    assert got and got[0]["dice"] == "2d4 + 2" and got[0]["estimate"] == 7
    assert estimate(1, 6, 0, missing=2) == (2, 1, 2)
    assert unsaid_healing([seg(10, "s1", "If I drink a potion I'll be fine.")], dm={DM}) == []


def test_estimated_healing_is_counted_apart():
    from app.manual_roll import event_from_manual
    from app.roll_finder import contributions
    segs = [seg(10, "s1", "I eat it.")]
    a = {"check": "Healing", "total": 4, "who": "Tov", "target": "Tov", "estimated": True, "lines": {"roll": "e10"},
         "start": 10.0, "end": 12.0, "edit_id": "e10", "text": "I eat it."}
    e = event_from_manual(a, "added|1", segs)
    assert e["results"][0]["estimated"] is True
    keys = {k for _w, k, _n in contributions({"kind": "healing", "total": 4, "character": "Tov", "estimated": True, "vs": "Tov"})}
    assert keys == {"healing_est", "healing_est_received"}
    keys = {k for _w, k, _n in contributions({"kind": "healing", "total": 4, "character": "Tov", "vs": "Mira"})}
    assert keys == {"healing_done", "healing_received"}


def test_add_roll_has_an_estimated_tick_for_healing(app):
    from app.roll_finder_dialog import AddRollDialog
    lines = [seg(10, "s1", "I eat one.")]
    dlg = AddRollDialog(["Mira", "Tov"], "I eat one.", "00:00:10", None, lines=lines, anchor_id="e10",
                        existing={"check": "Healing", "total": 4, "who": "Tov", "target": "Tov", "estimated": True})
    assert dlg.estimated.isChecked() and dlg.values()["estimated"] is True
    dlg.estimated.setChecked(False)
    assert "estimated" not in dlg.values()
    dlg.close()


# ---- summary: Stats views and wrapping lists ---------------------------------------------------------------------

def test_stat_columns_by_view_and_without_zeros():
    from app.roll_finder_dialog import stat_columns
    stats = {"Mira": {"rolls": 3, "healing_done": 5}, "Tov": {"rolls": 1}}
    assert [k for k, _l in stat_columns(stats, "Healing")] == ["healing_done", "healing_received", "healing_est", "healing_est_received"]
    assert [k for k, _l in stat_columns(stats, "Healing", hide_zero=True)] == ["healing_done"]
    assert [k for k, _l in stat_columns(stats, "Everything", hide_zero=True)] == ["rolls", "healing_done"]


def test_the_stats_table_can_put_characters_across_the_top(app):
    from app.roll_finder_dialog import SessionSummaryDialog
    stats = {"Mira": {"rolls": 3, "pass": 2}, "Tov": {"rolls": 1}}
    d = SessionSummaryDialog(stats, title="Session summary")
    d.stat_view.setCurrentText("Everything"); d.stat_zero.setChecked(True)
    d.stat_across.setChecked(False)
    assert d.table.horizontalHeaderItem(1).text() == "Rolls" and d.table.rowCount() == 2
    d.stat_across.setChecked(True)
    assert d.table.horizontalHeaderItem(1).text() == "Mira" and d.table.item(0, 0).text() == "Rolls" and d.table.item(1, 1).text() == "2"
    d.stat_across.setChecked(False)
    d.close()


# ---- quotes: in character or at the table -------------------------------------------------------------------------

def test_quotes_are_credited_by_how_they_were_said():
    from app.quotes import guess_said_as, quotes_markdown, shown_name, shown_text
    assert guess_said_as("I want to kiss the frog.") == "character"
    assert guess_said_as("Pass me the pizza, my phone's dying.") == "table"
    chars = {"Robin": "Mira"}
    q = {"speaker_name": "Robin", "text": "I want to kiss the frog.", "start": 5, "note": ""}
    assert shown_name(q, chars) == "Mira (Robin)"
    assert shown_name(dict(q, said_as="table"), chars) == "Robin"
    many = {"speaker_name": "Robin, Sam", "text": "Robin: I want to kiss the frog.\nSam: Please do not.", "start": 5, "said_as": "character"}
    assert shown_text(many, chars).startswith("Mira (Robin): I want")
    assert "— Mira (Robin), 0:00:05" in quotes_markdown([q], characters=chars)


def test_said_as_is_stored_on_a_quote(tmp_path):
    from app.database import Database
    db = Database(tmp_path / "t.sqlite3")
    qid = db.add_quote("rec", "run", "e1", 1.0, 2.0, "s1", "Robin", "I want to kiss the frog.")
    assert db.quotes("rec")[0]["said_as"] == ""
    db.set_quote_said_as(qid, "table")
    assert db.quotes("rec")[0]["said_as"] == "table"


# ---- transcript notes named after the session ---------------------------------------------------------------------

class _Log:
    def info(self, *a): pass


def test_transcript_notes_take_the_session_title_and_old_ones_are_renamed_only_when_asked(tmp_path):
    from app.obsidian import campaign_folder, export_session_transcripts, pending_transcript_renames, transcript_note_names
    assert transcript_note_names("Game 07 copy.m4a", "Game 7") == ("Game 7 - transcript.md", "Game 07 copy - transcript.md")
    campaign = {"name": "Test Campaign", "id": "c1"}
    folder = campaign_folder(tmp_path, "SK", campaign) / "Transcripts"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "Game 07 copy - transcript.md").write_text("old", encoding="utf-8")
    run = {"id": "r1", "model_name": "large-v3", "language": "en", "created_at": "2026-12-08", "metadata_json": "{}"}
    segs = [{"start": 0.0, "end": 1.0, "speaker_id": "s1", "text": "Hello there."}]
    items = [("Game 07 copy.m4a", run, segs, {})]
    titles = {"Game 07 copy.m4a": "Game 7"}
    assert [(a.name, b.name) for a, b in pending_transcript_renames(campaign, items, tmp_path, "SK", titles)] == \
        [("Game 07 copy - transcript.md", "Game 7 - transcript.md")]
    res = export_session_transcripts(campaign, items, tmp_path, "SK", _Log(), titles=titles, rename_old=False)
    assert Path(res[0][1]).name.startswith("Game 07 copy") and not (folder / "Game 7 - transcript.md").exists()
    res = export_session_transcripts(campaign, items, tmp_path, "SK", _Log(), titles=titles, rename_old=True)
    assert (folder / "Game 7 - transcript.md").exists() and not (folder / "Game 07 copy - transcript.md").exists()


# ---- freeing disk space ------------------------------------------------------------------------------------------

def test_only_finished_old_checkpoints_and_listening_copies_are_offered(tmp_path):
    from app.cleanup import finished_checkpoints, listening_copies, remove, size_text
    cp = tmp_path / "cp"; cp.mkdir()
    old = time.time() - 30 * 86400
    for name, state in (("a", "COMPLETE"), ("b", "INTERRUPTED"), ("c", "STOPPED")):
        p = cp / f"{name}.checkpoint.json"
        p.write_text(json.dumps({"recording_id": "r", "state": state, "segments": []}), encoding="utf-8")
        os.utime(p, (old, old))
    (cp / "d.checkpoint.json").write_text(json.dumps({"recording_id": "r", "state": "COMPLETE"}), encoding="utf-8")   # new
    assert [p.name for p, _s, _t in finished_checkpoints(cp)] == ["a.checkpoint.json"]
    ls = tmp_path / "ls"; ls.mkdir()
    (ls / "listen_1.wav").write_bytes(b"x" * 10); (ls / "listen_2.wav").write_bytes(b"x" * 20); (ls / "other.wav").write_bytes(b"x")
    found = listening_copies(ls)
    assert sorted(p.name for p, _s, _t in found) == ["listen_1.wav", "listen_2.wav"]
    done, freed, failed = remove(found, in_use=[str(ls / "listen_2.wav")])
    assert (done, freed, [Path(p).name for p in failed]) == (1, 10, ["listen_2.wav"]) and (ls / "other.wav").exists()
    assert size_text(1536) == "2 KB" and size_text(5 * 1024 ** 3) == "5.0 GB"


# ---- roll finder lines list ---------------------------------------------------------------------------------------

def test_scrolling_to_the_end_of_the_lines_brings_in_more(app):
    segs = [seg(10 * i, "s1" if i % 2 else DM, ("Make a stealth check." if i == 30 else
                                                 "I got 18." if i == 31 else f"Line number {i} of the evening."))
            for i in range(1, 80)]
    d = _dialog(segs, {})
    d.resize(1200, 700); d.show()
    i = next(n for n, x in enumerate(d.shown) if x["type"] == "roll")
    d.table.selectRow(i); d._show_context(i)
    before = len(d.ctx_lines)
    d.ctx_table.setFixedHeight(80)
    bar = d.ctx_table.verticalScrollBar()
    assert bar.maximum() > 0
    if True:
        bar.setValue(bar.maximum())
        assert len(d.ctx_lines) > before
        n = len(d.ctx_lines)
        bar.setValue(bar.minimum())
        assert len(d.ctx_lines) > n
    d.close()
