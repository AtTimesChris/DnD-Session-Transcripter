"""v2.84.1: faults found in the run of 22 Dec 2026."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QApplication

from app import window_state


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def saved(tmp_path):
    window_state.configure(tmp_path / "window_state.ini")
    yield
    window_state._settings = None


def _settle(app, ms=0):
    from PySide6.QtTest import QTest
    for _ in range(4):
        app.processEvents()
    if ms:
        QTest.qWait(ms)


def _fitted(app, ed):
    """Until no row waits to be fitted (rows are built in batches while scrolling)."""
    for _ in range(60):
        _settle(app, 40)
        if not getattr(ed, "_fit_queue", None) and not ed._text_resize_timer.isActive():
            break
    _settle(app, 20)


def test_a_line_is_as_high_as_its_text_and_not_one_line_more(tmp_path, app, saved):
    """Rows are built before they are in sight, when their box is narrower than the column, and a one-line box shows a scroll bar:
    both made the text wrap more and left the row too tall."""
    from app.transcript_editor import TranscriptEditor, text_row_height
    segs = [{"start": 2.0 * n, "end": 2.0 * n + 1, "text": " ".join("abcdefgh"[: 2 + (i + n) % 7] for i in range(4 + n % 56)),
             "speaker_id": "SPEAKER_00"} for n in range(120)]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "metadata_json": "{}",
           "speaker_map_json": json.dumps({"SPEAKER_00": {"role": "DM", "player": "Pat"}}), "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path)); ed.show(); looked = 0
    try:
        for width in (1450, 1100, 1700):
            ed.resize(width, 900); _fitted(app, ed)
            for row in range(0, 120, 12):
                ed.table.scrollToItem(ed.table.item(row, 0) or ed.table.item(row, 1), ed.table.ScrollHint.PositionAtTop)
                ed.table.verticalScrollBar().setValue(row); _fitted(app, ed)
                last = ed.table.rowAt(ed.table.viewport().height() - 2)
                for r in range(ed.table.rowAt(1), (last if last >= 0 else ed.table.rowCount() - 1) + 1):   # the rows in sight
                    w = ed.table.cellWidget(r, 3)
                    assert w is not None, (width, r)
                    need = text_row_height(w.document().size().height(), w.fontMetrics().lineSpacing(), w.document().documentMargin(), w.frameWidth())
                    assert ed.table.rowHeight(r) == need + 6, (width, r)
                    looked += 1
        assert looked > 100
    finally:
        ed._discard_unsaved = True; ed.close()


def test_only_a_line_over_the_largest_height_has_a_scroll_bar(tmp_path, app, saved):
    from PySide6.QtCore import Qt
    from app.transcript_editor import TEXT_ROW_MAX, TranscriptEditor
    segs = [{"start": 0.0, "end": 1.0, "text": "short", "speaker_id": "SPEAKER_00"},
            {"start": 2.0, "end": 9.0, "text": "many words here " * 400, "speaker_id": "SPEAKER_00"}]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "metadata_json": "{}", "speaker_map_json": "{}",
           "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path)); ed.show(); ed.resize(1450, 900); _settle(app, 200)
    try:
        ed._ensure_row(0); ed._ensure_row(1); _settle(app, 200)
        short, long = ed.table.cellWidget(0, 3), ed.table.cellWidget(1, 3)
        assert short.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
        assert long.height() == TEXT_ROW_MAX and long.verticalScrollBarPolicy() == Qt.ScrollBarAsNeeded
        long.setPlainText("short now"); _settle(app, 200)
        assert long.height() < 60 and long.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
    finally:
        ed._discard_unsaved = True; ed.close()


def test_the_note_says_how_many_points_wait_to_be_kept():
    from app.session_note import build_sections
    p = {"id": "a", "start": 1.0, "end": 2.0, "kind": "story", "who": "", "text": "Something happened", "state": "suggested"}
    assert "2 suggestions to check" in build_sections("S", points=[p, dict(p, id="b")])["points"]
    assert "1 suggestion to check" in build_sections("S", points=[p])["points"]
    assert build_sections("S", points=[])["points"] == "_No points kept yet (editor: 📜 What happened)._"
    assert "Something happened" in build_sections("S", points=[dict(p, state="kept")])["points"]


def test_no_roll_and_its_reason_are_one_step_for_undo(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    from app import database
    from test_v263_manual import DM, _dialog, seg
    from test_v284_reviewing import SEGS, rolls, timed
    window_state.configure(str(tmp_path / "ws.ini"))
    choices = {}
    d = _dialog(SEGS + [seg(200, DM, "Tov, make an insight check.")], choices)
    _times, n = timed(d, choices)
    monkeypatch.setattr(database, "now_iso", lambda: f"{n[0]:04d}")
    ask = next(x for x in d.all_rows if x["edit_id"] == "e200" and x["type"] == "roll")
    d._never_rolled(ask)
    assert choices == {(ask["key"], "outcome"): "none", (ask["key"], "reason"): "never rolled"}
    d._undo_last_choice()
    assert choices == {}                                                  # was: No roll stayed, without its reason
    key = rolls(d)[0]["key"]
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("nobody called it", True))
    d._set_outcome(key, "none"); before = dict(choices)
    d._set_outcome(key, "pass")
    assert choices == {(key, "outcome"): "pass"}
    d._undo_last_choice()
    assert choices == before and choices[(key, "reason")] == "nobody called it"   # the reason you typed is back
    d.close()


# ---- the review of v2.84 ----

def _finder(app, tmp_path, monkeypatch, choices, segs=None):
    from app import database
    from test_v263_manual import _dialog
    from test_v284_reviewing import SEGS, timed
    window_state.configure(str(tmp_path / "ws.ini"))
    d = _dialog(segs or SEGS, choices)
    _times, n = timed(d, choices)
    monkeypatch.setattr(database, "now_iso", lambda: f"{n[0]:04d}")
    return d


def test_undo_takes_back_the_choice_just_made_not_an_older_one(app, tmp_path, monkeypatch):
    from test_v284_reviewing import rolls
    choices = {}
    d = _finder(app, tmp_path, monkeypatch, choices)
    a, b, _c = rolls(d)
    d._set_choice(a["key"], "who", "Tov"); d._rebuild()
    d._set_choice(b["key"], "adv", "adv")                                 # a row's own list saves it without building the rows again
    d._undo_last_choice()
    assert choices == {(a["key"], "who"): "Tov"}                          # was: the older Who was deleted and Adv stayed
    d.close()


def test_several_rows_leave_a_choice_made_a_moment_ago_alone(app, tmp_path, monkeypatch):
    from test_v284_reviewing import rolls
    choices = {("line:e60|ask", "who"): "Mira"}                           # an answer carried over from the ask counts too
    d = _finder(app, tmp_path, monkeypatch, choices)
    a, b, c = rolls(d)
    assert b["character"] == "Mira"
    d._set_choice(a["key"], "outcome", "pass")
    d._bulk([a, b, c], ("outcome", "fail", "Fail"))
    assert choices[(a["key"], "outcome")] == "pass" and choices[(c["key"], "outcome")] == "fail"
    assert dict(d._bulk_rows([a, b, c], "who")) == {a["key"]: False, b["key"]: True, c["key"]: False}
    d._set_adv(c["key"], "dis")                                           # also after a choice in another row's list
    assert dict(d._bulk_rows([a, b, c], "who"))[b["key"]] is True
    d.close()


def test_a_tick_on_an_ask_is_not_a_tick_on_the_number_found_later(app, tmp_path, monkeypatch):
    from test_v284_reviewing import rolls
    choices = {("line:e10|ask", "checked"): "1", ("line:e10|ask", "who"): "Tov", ("line:e10|ask", "outcome"): "pass"}
    d = _finder(app, tmp_path, monkeypatch, choices)
    x = rolls(d)[0]
    assert not x["checked"] and x["character"] == "Tov" and x["outcome"] == "pass"   # you never saw this number
    d._set_checked([x], True)                                             # ticking it keeps what it shows under its own key
    assert choices[(x["key"], "who")] == "Tov" and choices[(x["key"], "outcome")] == "pass" and choices[(x["key"], "checked")] == "1"
    d.close()


def test_a_ticked_ask_does_not_hide_the_advantage_said_with_the_number(app, tmp_path, monkeypatch):
    from test_v263_manual import DM, seg
    from test_v284_reviewing import rolls
    segs = [seg(10, DM, "Mira, roll a perception check."), seg(14, "s1", "With advantage that is a 17.")]
    d = _finder(app, tmp_path, monkeypatch, {}, segs); plain = rolls(d)[0]["adv"]; d.close()
    d = _finder(app, tmp_path, monkeypatch, {("line:e10|ask", "checked"): "1", ("line:e10|ask", "adv"): "-"}, segs)
    assert plain == "adv" and rolls(d)[0]["adv"] == "adv"                 # the tick had written down "none" for the empty row
    d.close()


def test_undo_of_adv_gives_back_the_one_before(app, tmp_path, monkeypatch):
    from test_v284_reviewing import rolls
    choices = {}
    d = _finder(app, tmp_path, monkeypatch, choices); key = rolls(d)[0]["key"]
    d._set_adv(key, "adv"); d._set_adv(key, "dis"); d._undo_last_choice()
    assert choices == {(key, "adv"): "adv"}
    d.close()


def test_windows_over_the_roll_finder_close_with_it(app, tmp_path, monkeypatch):
    choices = {}
    d = _finder(app, tmp_path, monkeypatch, choices)
    d.show()
    asks, _none, possible = d._open_asks(), d._summary(), d._possible_rolls()
    summary = d._summary_win
    assert asks.isVisible() and summary.isVisible() and possible.isVisible()
    shut = []
    asks.finished.connect(lambda *_: shut.append("asks")); summary.finished.connect(lambda *_: shut.append("summary"))
    possible.finished.connect(lambda *_: shut.append("possible"))
    d.done(0)                                                             # left open, they saved the old rows over the newer roll log
    assert sorted(shut) == ["asks", "possible", "summary"]


def test_not_a_fight_marks_only_that_fight():
    from app.fight_log import contest_spans
    from app.roll_finder_dialog import contest_value
    first, second = {"start": 10.2, "end": 50.4}, {"start": 50.45, "end": 90.0}
    (a, b, _key), = contest_spans({("fight|50", "contest"): contest_value(second)})
    assert not (a < first["end"] and b > first["start"]) and a < second["end"] and b > second["start"]
    assert contest_spans({("fight|95", "contest"): "95-140"}) == [(95.0, 140.0, "fight|95")]   # saved in whole seconds before


def test_read_back_looks_at_the_roll_not_at_the_re_rolled_die(app, tmp_path, monkeypatch):
    from app import notices
    from test_v284_reviewing import SEGS
    choices, said = {}, []
    d = _finder(app, tmp_path, monkeypatch, choices)
    monkeypatch.setattr(notices, "notify", lambda text, *_a, **_k: said.append(text))
    d._save_roll({"check": "Insight check", "total": 18, "who": "Tov", "lines": {"roll": "e120"}, "checked": True,
                  "rerolls": [{"total": 4, "nat": None, "line": "e120"}]}, SEGS[4], None, {}, None, [])
    assert said and "18" in said[-1] and "Not shown" not in said[-1], said
    d.close()


def test_a_campaign_counts_a_session_transcribed_twice_once(app, tmp_path, monkeypatch):
    from app import roll_finder_dialog as rfd
    from test_v284_reviewing import log
    choices, seen = {}, {}
    d = _finder(app, tmp_path, monkeypatch, choices)
    d.ctx.campaign_logs = lambda: [("r1", "One.m4a", [log("One.m4a", "Mira", 10)]), ("r2", "One.m4a", [log("One.m4a", "Mira", 10)])]

    class Seen:
        def __init__(self, stats, *_a, rows=(), **_k): seen.update(stats=stats, rows=rows)
        def open_beside(self, *_a): return self
    monkeypatch.setattr(rfd, "SessionSummaryDialog", Seen)
    d._campaign_summary()
    assert len(seen["rows"]) == 1 and seen["stats"]["Mira"]["rolls"] == 1
    d.close()


def test_a_fight_can_be_named_again_after_its_event_was_deleted(tmp_path, app, saved, monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QInputDialog
    from app.transcript_editor import TranscriptEditor
    events = {"e1": {"id": "e1", "start": 5.0, "end": 9.0, "title": "Old", "note": ""}}
    db = SimpleNamespace(session_events=lambda rid: list(events.values()),
                         update_session_event=lambda i, title=None: events[i].update(title=title) if i in events else None,
                         add_session_event=lambda rid, a, b, title: events.update(new={"id": "new", "start": a, "end": b, "title": title, "note": ""}) or "new")
    me = SimpleNamespace(run={"recording_id": "r"}, name_db=db, _notify=lambda *_a: None)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("The bridge", True))
    fight = {"start": 5.0, "end": 9.0, "event": dict(events["e1"])}
    assert TranscriptEditor._name_fight(me, None, fight)["title"] == "The bridge" and events["e1"]["title"] == "The bridge"
    events.clear()                                                        # deleted in the Events window meanwhile
    named = TranscriptEditor._name_fight(me, None, fight)
    assert [e["title"] for e in events.values()] == ["The bridge"] and named["id"] == "new"   # was: shown, but nowhere saved


def test_many_choices_are_one_save_and_all_or_none(tmp_path):
    from app.database import Database
    db = Database(tmp_path / "t.sqlite3"); saves = []
    db.conn.execute("PRAGMA foreign_keys = OFF")
    db.conn.set_trace_callback(lambda sql: saves.append(sql) if sql.strip().upper() == "COMMIT" else None)
    with db.one_save():
        for n in range(60):
            db.set_roll_override("r", f"k{n}", "outcome", "pass")
            with db.one_save():                                           # one inside another is still one save
                db.set_roll_override("r", f"k{n}", "checked", "1")
    assert len(saves) == 1 and len(db.roll_overrides("r")) == 120
    with pytest.raises(RuntimeError):
        with db.one_save():
            db.set_roll_override("r", "k0", "outcome", "")
            raise RuntimeError("the power went")
    assert db.roll_overrides("r")[("k0", "outcome")] == "pass"            # nothing half done
    db.set_roll_override("r", "k0", "outcome", "fail")                    # one by itself is saved at once, as before
    assert len(saves) == 2 and not db.conn.in_transaction
    db.conn.close()


def test_ticks_bulk_and_undo_use_the_one_save(app, tmp_path, monkeypatch):
    import contextlib
    from test_v284_reviewing import rolls
    choices, inside, open_now = {}, [], [False]
    d = _finder(app, tmp_path, monkeypatch, choices)

    @contextlib.contextmanager
    def together():
        open_now[0] = True
        yield
        open_now[0] = False
    put = d.ctx.set_override
    d.ctx.together = together
    d.ctx.set_override = lambda *a: (inside.append(open_now[0]), put(*a))[1]
    back = d.ctx.put_back
    d.ctx.put_back = lambda *a: (inside.append(open_now[0]), back(*a))[1]
    start = dict(choices)
    d._set_checked(rolls(d), True); d._bulk(rolls(d), ("adv", "adv", "Advantage")); d._undo_last_choice(); d._undo_last_choice()
    assert inside and all(inside) and choices == start
    d.close()


def test_a_row_selected_while_it_is_being_built(tmp_path, app, saved, monkeypatch):
    """On a real screen the keyboard focus can move to a row whose boxes are only half there; the voice guesses read it and failed."""
    from types import SimpleNamespace
    from app.transcript_editor import TranscriptEditor
    segs = [{"start": 2.0 * n, "end": 2.0 * n + 1, "text": f"line {n}", "speaker_id": "SPEAKER_00"} for n in range(400)]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "metadata_json": "{}", "speaker_map_json": "{}",
           "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path)); ed.show(); _settle(app, 100)
    try:
        row = next(r for r in range(390, 0, -1) if ed._staged_segment(r) is not None); seen, wrong = [], []
        ed.name_db = SimpleNamespace(meta_get=lambda key: None); monkeypatch.setattr(ed, "_voice_found", lambda: {"x": 1})
        real, guesses = ed._show_voice_guesses, ed._voice_guesses

        def show(*a):
            try:
                real(*a)
            except AttributeError as e:
                wrong.append(e)
        monkeypatch.setattr(ed, "_show_voice_guesses", show); monkeypatch.setattr(ed, "_voice_guesses", lambda: (seen.append(ed._selected_row()), guesses())[1])
        put = ed.table.setCellWidget

        def half(r, c, w):
            put(r, c, w)
            if r == row and c == 3:
                ed.table.setCurrentCell(row, 3)
        monkeypatch.setattr(ed.table, "setCellWidget", half)
        ed._ensure_row(row); _settle(app, 50)
        assert not wrong and row in seen                                  # read once, when the row was whole
    finally:
        ed.name_db = None; ed._discard_unsaved = True; ed.close()
