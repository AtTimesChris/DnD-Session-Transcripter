"""v2.101: what Check session counted is kept with the version and shown in the main window's list (made-up session)."""
import json

from app import session_check as sc
from app.session_list import check_progress, sort_sessions
from tests.test_v266_main_window import _session, app, window   # noqa: F401 (fixtures)
from tests.test_v290_other_readings import ed   # noqa: F401 (fixture)
from tests.test_v296_check_session import BUSY, FRESH

GOOD = {"voices": 50, "words": 3, "names": None, "rolls": 4, "points": 6}


def test_the_state_and_its_words():
    s = sc.state(sc.steps(BUSY), "2026-03-07"); assert (s["done"], s["of"], s["waits"], s["day"]) == (1, 6, 1, "2026-03-07") and s["minutes"] > 0
    pct, text, tip = check_progress(json.dumps(s)); assert (pct, text) == (17, f"1/6 · {s['minutes']}+ min") and "7 Mar 2026" in tip and s["text"] in tip
    assert check_progress(sc.state(sc.steps(FRESH)))[:2] == (0, "0/6")   # nothing counted: no minutes made up
    assert check_progress(sc.state(sc.steps(dict(BUSY, good=GOOD))))[:2] == (100, "✓ good enough")


def test_what_cannot_be_read_is_not_counted():
    for bad in (None, "", "no json", "[]", "3", '{"of": "x"}', "{}"):
        assert check_progress(bad)[:2] == (None, "not counted")


def test_check_session_keeps_it_with_the_version(ed, monkeypatch):   # noqa: F811
    db, key = ed.name_db, sc.STATE_KEY.format("probe"); w = ed.check_session()
    kept = json.loads(db.meta_get(key)); assert kept["of"] == 6 and kept["text"] == w.head.text()
    saves = []; real = db.meta_set; monkeypatch.setattr(db, "meta_set", lambda k, v: (saves.append(k), real(k, v)))
    w.refresh(); assert key not in saves   # the same count is not written again
    w.rows["names"][4].setChecked(True); w.refresh(); assert key in saves and json.loads(db.meta_get(key))["done"] == kept["done"] + 1


def test_the_list_shows_it_once_there_is_one(window, app):   # noqa: F811
    from app.main_window import COL_CHECK
    w, db, tmp = window; t = w.recording_table
    a, run_a = _session(w, db, tmp); b, run_b = _session(w, db, tmp, "DnD Probe Night 4.wav"); w.refresh_recordings()
    assert t.isColumnHidden(COL_CHECK)
    db.meta_set(sc.STATE_KEY.format(run_b), json.dumps(sc.state(sc.steps(dict(BUSY, good=GOOD)), "2026-03-07"))); w.refresh_recordings(); app.processEvents()
    row = {t.item(r, 0).data(256): r for r in range(2)}; bar = lambda rid: t.cellWidget(row[rid], COL_CHECK).bar
    assert not t.isColumnHidden(COL_CHECK) and bar(b).format() == "✓ good enough" and bar(b).value() == 100 and bar(a).format() == "not counted" and not bar(a).isEnabled()
    assert "good enough" in t.item(row[b], COL_CHECK).toolTip()
    w._sort_recordings_by_column(COL_CHECK); assert t.item(0, 0).data(256) == b and [r["id"] for r in sort_sessions(db.recordings(w.current_campaign_id), "check")] == [a, b]
