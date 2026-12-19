"""v2.83: the next thing to do for a session, in the list's strip. Made-up data."""
import json

from app.session_list import next_steps
from test_v266_main_window import app, window, _session   # noqa: F401  (fixtures)

RUN = {"id": "r", "segments": 10, "reviewed": 4, "has_speakers": True}
point = lambda state: {"state": state}


def keys(*a, **k):
    return [key for key, _t, _w in next_steps(*a, **k)]


def test_the_order():
    assert keys(None) == ["transcribe"] and keys(dict(RUN, has_speakers=False)) == ["speakers"]
    assert keys(RUN, [{"little": False}, {"little": True}], [], None) == ["missed", "points", "rolls", "lines"]
    assert keys(RUN, [], [point("kept")], json.dumps({"pct": 100})) == ["lines"]
    assert keys(RUN, None, [point("kept"), point("suggested")], json.dumps({"pct": 30})) == ["points", "rolls", "lines"]
    assert keys(dict(RUN, reviewed=10), [{"little": True}], [point("dismissed")], json.dumps({"pct": 100})) == ["export"]
    assert "1 point" in next_steps(RUN, None, [point("kept"), point("suggested")])[0][1]


def test_the_strip_names_it_and_the_link_does_it(window, app, monkeypatch):   # noqa: F811
    w, db, tmp = window
    rid, run_id = _session(w, db, tmp)
    w.recording_table.selectRow(0); app.processEvents()
    assert "Next:" in w.session_next_label.text() and "href" in w.session_next_label.text()
    db.change_session_points(rid, add=[{"start": 1, "kind": "Did", "who": "Pat", "text": "Pat runs."}])
    w._update_session_panel()
    assert "check 1 point(s)" in w.session_next_label.text() + w.session_next_label.toolTip()
    asked = []
    monkeypatch.setattr(w, "process_selected", asked.append)
    w._do_next_step("speakers"); w._do_next_step("transcribe")
    assert asked == ["diarize", "transcribe"]
