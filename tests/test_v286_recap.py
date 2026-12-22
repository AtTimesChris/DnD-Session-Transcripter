"""v2.86: the recap from the points you kept, written by a model on this PC. Made-up people; the model is a stand-in."""
import json
import os
import subprocess
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from app import local_model as lm, recap as rc, recap_window as rw, session_note as sn, window_state

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def point(start, who, text, kind="Did", state="kept"):
    return {"id": f"p{start}", "start": float(start), "end": float(start), "kind": kind, "who": who, "text": text, "state": state}


POINTS = [point(65, "Party", "The party enters the old mill."), point(130, "Lyra Vale", "Lyra finds a silver key under the stone.", "Item"),
          point(300, "Old Marn", "Old Marn asks them to bring back his 12 goats.", "Plan"), point(400, "Brom", "Brom promises to help.", "Plan")]


# ---- the questions and the answers, without a window ----
def test_the_chosen_points_come_in_order_and_never_more_than_asked():
    assert [p["start"] for p in rc.chosen("I choose 3, 1 and 99, 3.", POINTS, 2)] == [65.0, 300.0]
    assert rc.chosen("1, 2, 3, 4", POINTS, 2) == [POINTS[0], POINTS[3]] and rc.chosen("none", POINTS, 2) == [] and rc.chosen(None, POINTS, 2) == []


def test_the_past_tense_lines_are_read_and_a_strange_one_is_not_taken():
    got = rc.past("Here you are:\n1 | The party entered the old mill.\n2. **Lyra** found a silver key under the stone\n3 | Yes.\n9 | More.", POINTS)
    assert [(l["start"], l["text"]) for l in got] == [(65.0, "The party entered the old mill."), (130.0, "Lyra found a silver key under the stone."),
                                                      (300.0, "Old Marn asks them to bring back his 12 goats."), (400.0, "Brom promises to help.")]   # its own words
    long = rc.past("4 | Brom promised to help, and then he told them all about his youth, his mother and the war.", POINTS)
    assert long[3]["text"] == "Brom promises to help."


def test_what_is_not_in_the_point_is_marked():
    say = lambda start, text: rc.check({"start": start, "text": text}, POINTS)
    assert say(130.0, "Lyra found a silver key under the stone.") == "" and say(300.0, "Old Marn asked them to bring back his twelve goats.") == ""
    assert "Brom: not in the point" in say(130.0, "Later Lyra and Brom found a silver key.")   # he is only in other points
    assert "in none of your points" in say(65.0, "The party met Captain Orrin in the mill.")
    assert "14" in say(300.0, "Old Marn asked for 14 goats.")
    assert "Lyra: in the point, not in the sentence" in say(130.0, "They found a silver key.")
    assert "no longer" in say(131.5, "Lyra found a key.")


class Model:
    """Chooses every point it is shown (whatever was asked) and turns "opens" into "opened"."""

    def __init__(self):
        self.asked = []

    def __call__(self, text):
        self.asked.append(text)
        lines = text.split("POINTS\n" if "POINTS\n" in text else "LINES\n")[1].splitlines()
        return ", ".join(l.split(".")[0] for l in lines) if "POINTS\n" in text else "\n".join(l.replace("opens", "opened") for l in lines)


def test_a_long_session_is_chosen_from_in_three_parts():
    many = [point(60 * i, "Lyra", f"Lyra opens door {i}.") for i in range(1, 41)]
    model, told = Model(), []
    got = rc.write(many, model, ["Lyra Vale", "Brom"], lambda i, n, what: told.append((i, n)))
    assert len(got["lines"]) == 12 and got["points"] == 40 and got["left_out"] == 0 and told == [(i, 6) for i in range(6)]
    assert [l["start"] / 60 for l in got["lines"]] == [1, 2, 3, 13, 14, 15, 16, 26, 27, 28, 29, 40]
    assert got["lines"][0] == {"start": 60.0, "id": "p60", "of": "Lyra opens door 1.", "text": "Lyra opened door 1.", "doubt": ""}
    assert "Lyra Vale, Brom; together they are the party" in model.asked[0] and "session stopped" not in model.asked[0] and "session stopped" in model.asked[2]
    assert "door 1." in model.asked[0] and "door 40." in model.asked[2] and "door 40." not in model.asked[0]
    assert len(rc.parts(POINTS)) == 1
    with pytest.raises(ValueError):
        rc.write(many, lambda _t: "Sorry.")


def test_a_list_that_is_too_long_loses_the_rolls_first():
    many = [point(i, "Lyra", "x" * 80, "Roll" if i % 2 else "Did") for i in range(100)]
    some, left = rc.fit(many, 6000)
    assert left == 50 and not any(p["kind"] == "Roll" for p in some)
    some, left = rc.fit(many, 2000)
    assert len(rc.points_text(some)) <= 2000 and left == 100 - len(some) and some[0]["start"] == 0


# ---- the model program ----
STUB = """
import json, os, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def out(self, code, data):
        b = json.dumps(data).encode(); self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self.out(200, {"status": "ok"})
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if self.headers.get("Authorization") != "Bearer " + os.environ["LLAMA_API_KEY"]: return self.out(401, {})
        if "slow" in sys.argv: time.sleep(30)
        self.out(200, {"choices": [{"message": {"content": "1 | They entered the mill."}}]})
    def log_message(self, *a): pass
if "broken" in sys.argv: print("no such model"); sys.exit(3)
HTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
"""


@pytest.fixture
def stub(tmp_path):
    path = tmp_path / "stub.py"; path.write_text(STUB)
    return lambda *extra: lm.LocalModel(None, None, log=str(tmp_path / "model.log"), command=[sys.executable, str(path), *extra])


def test_the_model_is_started_asked_with_its_key_and_closed(stub):
    from app.points_ai import ask
    with stub() as m:
        proc = m.proc
        assert "entered the mill" in m.ask("write") and m.url.startswith("http://127.0.0.1:")
        with pytest.raises(Exception):
            ask(m.url, "local", "write", timeout=5)       # another program on this PC does not have the key
    assert proc.poll() is not None


def test_a_model_that_does_not_start_says_why_and_stop_ends_a_slow_one(stub):
    with pytest.raises(RuntimeError, match="no such model"):
        with stub("broken"):
            pass
    import threading
    began = time.time()
    with stub("slow") as m:
        threading.Timer(0.5, m.stop).start()
        with pytest.raises(lm.Stopped):
            m.ask("write")
    assert time.time() - began < 15


@pytest.mark.skipif(os.name != "nt", reason="Windows ends the model program with the app")
def test_the_model_ends_when_the_app_crashes(tmp_path):
    path = tmp_path / "stub.py"; path.write_text(STUB)
    code = (f"import os, sys; sys.path.insert(0, {ROOT!r})\nfrom app.local_model import LocalModel\n"
            f"m = LocalModel(None, None, command=[sys.executable, {str(path)!r}]); m.__enter__(); print(m.url, flush=True); os._exit(1)")
    url = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60).stdout.strip()
    from app.points_ai import _call
    assert url.startswith("http://127.0.0.1:")
    time.sleep(0.5)
    with pytest.raises(Exception):
        _call(url.replace("/v1", "/health"), timeout=2)


def test_the_files_are_found(tmp_path):
    assert lm.find(tmp_path / "none") is None and lm.find(tmp_path) is None
    exe = tmp_path / "a" / "bin" / ("llama-server.exe" if os.name == "nt" else "llama-server"); exe.parent.mkdir(parents=True); exe.write_text("")
    assert lm.find(tmp_path) is None
    old, new, eye = tmp_path / "Old-7B-Q4_K_M.gguf", tmp_path / "b" / "New-9B-Q4_K_M.gguf", tmp_path / "mmproj-New.gguf"
    new.parent.mkdir()
    for n, f in enumerate((old, new, eye)):
        f.write_text(""); os.utime(f, (1000 + n, 1000 + n))
    assert lm.find(tmp_path) == (exe, new) and lm.model_name(new) == "New-9B"
    assert lm.folder({"local_model_folder": str(tmp_path)}) == tmp_path and lm.folder({}).name == "overnight-models"


# ---- the windows ----
class Fake:
    """Stands in for the model program: chooses points 1 and 2, and writes `lines`."""
    lines, runs, fails = "", 0, None

    def __enter__(self):
        Fake.runs += 1
        return self

    def __exit__(self, *_): pass
    def stop(self): pass

    def ask(self, text):
        if Fake.fails:
            raise Fake.fails
        return "1, 2" if "POINTS\n" in text else Fake.lines


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    from app.database import Database
    from app.points_window import PointsDialog
    window_state.configure(tmp_path / "w.ini")
    db = Database(str(tmp_path / "t.sqlite3")); Fake.runs, Fake.fails, Fake.lines = 0, None, "1 | The party entered the old mill.\n2 | Brom found a silver key under the stone."
    monkeypatch.setattr(lm, "LocalModel", lambda *a, **k: Fake())
    gather = lambda: {"segments": [], "who": lambda s: "", "dm": set(), "entries": [], "rolls": [], "party": ["Lyra Vale", "Brom"], "people": []}
    db.change_session_points("r1", add=[dict(p, source="ai") for p in POINTS] + [dict(point(500, "Brom", "Brom sings."), state="suggested", source="ai")])
    w = PointsDialog(db, "r1", gather, session="One", model_files=lambda: ("server", "Tiny-1B-Q4_K_M.gguf")); w.show()
    yield w
    w.close(); db.close(); window_state._settings = None


def _until(app, ok, seconds=10):
    end = time.time() + seconds
    while time.time() < end and not ok():
        app.processEvents(); time.sleep(0.01)
    assert ok()


def _written(app, w):
    w.recap(); _until(app, lambda: w._thread is None and w._recap_win is not None)
    return w._recap_win


def test_the_button_writes_shows_and_keeps_a_recap(window, app):
    before = window.db.session_points("r1")
    r = _written(app, window)
    assert [l["text"] for l in r.lines] == ["The party entered the old mill.", "Brom found a silver key under the stone."]
    assert r.lines[0]["doubt"] == "" and "Brom" in r.lines[1]["doubt"] and "⚑" in r.table.item(1, rw.FLAG).text()
    assert window.db.session_points("r1") == before                              # the points are not touched
    d = rw.saved(window.db, "r1")
    assert d["model"] == "Tiny-1B" and d["points"] == 4 and d["in_note"] is False
    r.close(); app.processEvents(); window.recap()
    assert Fake.runs == 1 and window._recap_win is not None                     # opened again: the same recap, no new question


def test_changes_are_kept_and_your_words_not_doubted(window, app):
    r = _written(app, window)
    r.table.item(1, rw.TEXT).setText("Lyra found the key, said Zed."); _until(app, lambda: r.lines[1].get("mine"))
    assert r.lines[1]["doubt"] == "" and rw.saved(window.db, "r1")["lines"][1]["text"] == "Lyra found the key, said Zed."
    r.copy(); assert QApplication.clipboard().text() == "The party entered the old mill. Lyra found the key, said Zed."
    r.table.selectRow(0); r.remove()
    assert [l["text"] for l in rw.saved(window.db, "r1")["lines"]] == ["Lyra found the key, said Zed."]


def test_writing_again_asks_first_when_you_changed_it(window, app, monkeypatch):
    r = _written(app, window); r.table.selectRow(0); r.remove()
    said = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: said.append(a[2]) or QMessageBox.No)
    r._again(); assert len(said) == 1 and Fake.runs == 1
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    r.note_box.setChecked(True); r._again(); _until(app, lambda: Fake.runs == 2 and window._thread is None)
    assert len(r.lines) == 2 and rw.saved(window.db, "r1")["in_note"] is True    # the tick stays


def test_too_few_points_a_busy_card_and_a_failure_change_nothing(window, app, monkeypatch):
    notes, boxes = [], []
    monkeypatch.setattr(window, "_note", notes.append); monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: boxes.append(a[2]))
    window.busy = lambda: True; window.recap(); assert "graphics card" in notes[-1]
    window.busy = None; Fake.fails = OSError("no answer"); window.recap(); _until(app, lambda: boxes)
    assert "no answer" in boxes[0] and rw.saved(window.db, "r1") is None and window._thread is None
    window.db.update_session_points({p["id"]: {"state": "dismissed"} for p in window.kept()[:2]}); window.recap()
    assert "at least 3" in notes[-1] and "there are 2" in notes[-1]


def test_no_model_says_what_to_do(window, monkeypatch):
    from app import points_ai
    said = []
    monkeypatch.setattr(points_ai, "find_local", lambda: []); monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    window.model_files = lambda: None; window.recap()
    assert "llama-server" in said[0] and window._thread is None


def test_closing_what_happened_while_the_model_writes(window, app, monkeypatch):
    import threading
    go = threading.Event(); monkeypatch.setattr(Fake, "ask", lambda self, _t: go.wait(5) and "1, 2")
    window.recap(); _until(app, lambda: window._thread is not None and window._thread.isRunning())
    window.close(); go.set()
    from app import points_window
    _until(app, lambda: not points_window._RUNNING)
    assert rw.saved(window.db, "r1") is None


# ---- the session note ----
def test_only_a_ticked_recap_goes_in_the_note_and_your_own_text_stays(window, app, tmp_path):
    r = _written(app, window)
    assert rw.for_note(window.db, "r1") == ""
    plain = tmp_path / "One.md"; sn.write_session_note(plain, "One", "Test", "", sn.build_sections("One", recap=rw.for_note(window.db, "r1")))
    assert "Recap from your points" not in plain.read_text(encoding="utf-8")
    plain.write_text(plain.read_text(encoding="utf-8").replace("_Write what happened here. This part is never changed by an export._", "My own recap."), encoding="utf-8")
    r.note_box.setChecked(True); text = rw.for_note(window.db, "r1")
    assert text.startswith("The party entered the old mill. Brom found a silver key under the stone.") and "Tiny-1B" in text and "0:01:05" not in text
    sn.write_session_note(plain, "One", "Test", "", sn.build_sections("One", recap=text)); got = plain.read_text(encoding="utf-8")
    assert "My own recap." in got and got.index("## Recap\n") < got.index("## Recap from your points") < got.index("The party entered the old mill.") < got.index("## Party")
    assert sn.write_session_note(plain, "One", "Test", "", sn.build_sections("One", recap=text))[1] == "unchanged"
    r.note_box.setChecked(False); sn.write_session_note(plain, "One", "Test", "", sn.build_sections("One", recap=rw.for_note(window.db, "r1")))
    got = plain.read_text(encoding="utf-8"); assert "The party entered" not in got and "My own recap." in got


def test_a_new_note_with_a_recap(tmp_path):
    p = tmp_path / "N.md"; sn.write_session_note(p, "N", "Test", "", sn.build_sections("N", recap="They won."))
    got = p.read_text(encoding="utf-8"); assert got.index("## Recap\n") < got.index("They won.") < got.index("## Party")


def test_the_old_recap_is_locked_while_a_new_one_is_written_and_says_what_is_wrong(window, app, monkeypatch):
    import threading
    r = _written(app, window); go = threading.Event(); said = []
    monkeypatch.setattr(r, "_note", said.append)
    window.busy = lambda: True; r._again(); assert "graphics card" in said[-1] and r.isEnabled()      # in the window in front
    window.busy = None; ask = Fake.ask
    monkeypatch.setattr(Fake, "ask", lambda self, t: go.wait(5) and ask(self, t))
    r._again(); _until(app, lambda: window._thread is not None); assert not r.isEnabled()
    go.set(); _until(app, lambda: window._thread is None); assert r.isEnabled() and len(r.lines) == 2
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None); Fake.fails = OSError("gone")
    r._again(); _until(app, lambda: window._thread is None and r.isEnabled()); assert len(r.lines) == 2   # the old one is still there


# ---- faults found by a review before the release ----
def test_closing_the_program_waits_for_a_model_that_cannot_be_stopped(tmp_path):
    """Before: "QThread: Destroyed while thread is still running", the program ended with an error."""
    code = f"""
import os, sys, time; os.environ["QT_QPA_PLATFORM"] = "offscreen"; sys.path[:0] = [{ROOT!r}, {os.path.join(ROOT, "tests")!r}]
from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
from app import window_state, local_model as lm, points_ai, points_window as pw
from app.database import Database
import test_v286_recap as t
window_state.configure({str(tmp_path / "w.ini")!r}); db = Database({str(tmp_path / "t.sqlite3")!r})
db.change_session_points("r1", add=[dict(p, source="ai") for p in t.POINTS])
points_ai.ask = lambda *a, **k: time.sleep(60)
points_ai.find_local = lambda: [("LM Studio", "http://localhost:1/v1", ["m"])]
gather = lambda: dict(segments=[], who=lambda s: "", dm=set(), entries=[], rolls=[], party=[], people=[])
w = pw.PointsDialog(db, "r1", gather, model_files=lambda: None); w.show(); w.recap()
end = time.time() + 1
while time.time() < end: app.processEvents(); time.sleep(.01)
assert w._thread is not None
w.close()
getattr(pw, "finish_running", lambda: None)()
print("closed", flush=True)
"""
    began = time.time(); r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert "closed" in r.stdout and r.returncode == 0, (r.returncode, r.stderr[-300:])
    assert time.time() - began < 25


def test_a_transcription_stops_a_recap(stub):
    m = stub("slow")
    with m:
        proc = m.proc; assert lm.running()

        class Work:
            @lm.goes_first
            def run(self):
                return proc.poll() is not None, lm.card_in_use()
        assert Work().run() == (True, True)                                      # the model was gone before the work began
        assert m.gave_way and not lm.card_in_use()
    assert not lm.running()
    from app import diarization, range_transcribe, talk_over_worker, transcription, voice_match_worker
    for cls in (diarization.DiarizationWorker, range_transcribe.RangeTranscriptionWorker, talk_over_worker.TalkOverWorker, transcription.TranscriptionWorker, voice_match_worker.VoiceMatchWorker):
        assert hasattr(cls.run, "__wrapped__"), cls


def test_a_recap_waits_for_a_transcription_and_for_another_recap(window, app, monkeypatch):
    notes = []; monkeypatch.setattr(window, "_note", notes.append)
    monkeypatch.setattr(lm, "_JOBS", ["a run"]); window.recap(); assert "graphics card" in notes[-1] and window._thread is None
    monkeypatch.setattr(lm, "_JOBS", []); monkeypatch.setattr(lm, "_UP", ["m"]); window.recap(); assert "another session" in notes[-1]


def test_a_recap_that_gave_way_says_so(window, app, monkeypatch):
    notes = []; monkeypatch.setattr(window, "_note", notes.append); fake = Fake(); fake.gave_way = True
    monkeypatch.setattr(lm, "LocalModel", lambda *a, **k: fake); Fake.fails = lm.Stopped()
    window.recap(); _until(app, lambda: notes)
    assert "needs the graphics card" in notes[-1] and rw.saved(window.db, "r1") is None


def test_the_model_finishing_while_the_window_closes(window, app, monkeypatch):
    from app import points_window
    window.recap(); thread, end = window._thread, time.time() + 5
    while thread.isRunning() and time.time() < end:                              # the window itself does nothing meanwhile
        time.sleep(0.02)
    assert not thread.isRunning()                                                # it ends by itself
    window.done(0); app.processEvents(); assert not points_window._RUNNING


def test_two_windows_on_one_recap_keep_each_others_changes(window, app):
    a = _written(app, window)
    b = rw.RecapDialog(window.db, "r1", window.kept, lambda: None)
    a.table.item(0, rw.TEXT).setText("My words."); _until(app, lambda: a.lines[0].get("mine"))
    b.note_box.setChecked(True)
    d = rw.saved(window.db, "r1"); assert d["lines"][0]["text"] == "My words." and d["in_note"]
    b.close(); b = rw.RecapDialog(window.db, "r1", window.kept, lambda: None); said = []; b._note = said.append
    a.table.selectRow(0); a.remove(); b.table.item(0, rw.TEXT).setText("Other words."); _until(app, lambda: len(b.lines) == 1)
    assert [l["text"] for l in rw.saved(window.db, "r1")["lines"]] == ["Brom found a silver key under the stone."] and "another window" in said[-1]
    b.close()


def test_a_point_changed_after_the_recap_is_named_at_the_export(window, app):
    r = _written(app, window); r.note_box.setChecked(True); assert rw.stale(window.db, "r1") == 0
    first, second = window.kept()[:2]
    window.db.update_session_points({first["id"]: {"state": "dismissed"}, second["id"]: {"text": "Lyra finds a golden key.", "touched": 1}})
    assert rw.stale(window.db, "r1") == 2
    window.db.update_session_points({second["id"]: {"text": second["text"], "start": second["start"] + 30, "end": second["end"] + 30}})
    assert rw.stale(window.db, "r1") == 1                                        # only its time was put right: the sentence still holds
    window.db.update_session_points({second["id"]: {"text": "Brom refuses to help.", "touched": 1}})
    r.refill(); assert "no longer one you keep" in r.lines[0]["doubt"] and "changed after" in r.lines[1]["doubt"]
    r.table.item(0, rw.TEXT).setText("My own sentence."); _until(app, lambda: r.lines[0].get("mine")); assert rw.stale(window.db, "r1") == 1
    r.note_box.setChecked(False); assert rw.stale(window.db, "r1") == 0


def test_numbers_around_the_choice_are_not_a_choice():
    many = [point(60 * i, "Lyra", f"Lyra opens door {i}.") for i in range(1, 14)]
    pick = lambda text: [int(p["start"] / 60) for p in rc.chosen(text, many, 4)]
    assert pick("The 4 points are: 3, 6, 9, 13") == pick("1. 3\n2. 6\n3. 9\n4. 13") == pick("3, 6, 9 and 13.") == pick("3\n6\n9\n13") == [3, 6, 9, 13]
    assert pick("3, 6, 9, 13 (4 points)") == [3, 6, 9, 13]
    assert pick("3, 6, 9, 11, 13") == [3, 6, 9, 13]                              # one too many: the end of the session stays


def test_names_with_accents_and_small_first_letters():
    ps = [point(10, "Élodie", "Élodie finds a key."), point(20, "al'Thor", "The guard warns al'Thor about the bridge.")]
    say = lambda start, text: rc.check({"start": float(start), "text": text}, ps)
    assert say(10, "Élodie found a key.") == "" and say(20, "The guard warned al'Thor about the bridge.") == ""
    assert "Élodie: in the point" in say(10, "Later Émile found a key.") and "Émile" in say(10, "Later Émile found a key.")
    quote = [point(5, "Lyra", "Lyra says 'Help me' to Brom.")]
    assert rc.check({"start": 5.0, "text": "Lyra said 'Help me' to Brom."}, quote) == ""


def test_deleting_a_recording_takes_its_recap_along_and_the_backup_has_it(app, tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "d.sqlite3"))
    camp = db.create_campaign("Test"); camp = camp if isinstance(camp, str) else db.conn.execute("SELECT id FROM campaigns").fetchone()[0]
    db.conn.execute("INSERT INTO recordings (id, campaign_id, filename, original_path, imported_at) VALUES ('r9', ?, 'a.wav', 'a.wav', 'now')", (camp,)); db.conn.commit()
    rw.keep_answer(db, "r9", {"lines": [{"start": 1.0, "text": "My words."}], "points": 3}, "m")
    assert "My words." in db.export_recording("r9")["recap"]
    db.delete_recording("r9"); assert rw.saved(db, "r9") is None
    db.close()


def test_a_left_over_marker_does_not_take_your_text(tmp_path):
    p = tmp_path / "S.md"; write = lambda recap: sn.write_session_note(p, "S", "Test", "", sn.build_sections("S", recap=recap))
    write("They won."); text = p.read_text(encoding="utf-8")
    text = text.replace("## Recap from your points", "## How it went").replace("They won.", "My own story.").replace("%% sk:end recap %%\n", "", 1)
    p.write_text(text, encoding="utf-8"); write("They won."); write("They won again.")
    got = p.read_text(encoding="utf-8"); assert "My own story." in got and "They won again." in got and got.count("## Recap from your points") == 1


def test_an_unticked_recap_takes_its_heading_along_but_not_your_words(tmp_path):
    p = tmp_path / "S.md"; write = lambda recap: sn.write_session_note(p, "S", "Test", "", sn.build_sections("S", recap=recap))
    write(""); before = p.read_text(encoding="utf-8"); write("They won."); write("")
    assert p.read_text(encoding="utf-8") == before
    write("They won."); p.write_text(p.read_text(encoding="utf-8").replace("## Recap from your points\n", "## Recap from your points\nMine.\n"), encoding="utf-8"); write("")
    got = p.read_text(encoding="utf-8"); assert "Mine." in got and "They won." not in got


def test_a_change_from_another_window_while_a_new_recap_is_written_is_asked_about(window, app, monkeypatch):
    import threading
    r = _written(app, window); go, ask, said = threading.Event(), Fake.ask, []
    other = rw.RecapDialog(window.db, "r1", window.kept, lambda: None)
    monkeypatch.setattr(Fake, "ask", lambda self, t: go.wait(5) and ask(self, t))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: said.append(a[1]) or QMessageBox.No)
    r._again(); _until(app, lambda: window._thread is not None)
    r.close(); app.processEvents(); notes = []; monkeypatch.setattr(window, "_note", notes.append)
    window.recap(); assert window._recap_win is None and "still working" in notes[-1]            # no way round the lock
    other.table.item(0, rw.TEXT).setText("My words."); _until(app, lambda: other.lines[0].get("mine"))
    go.set(); _until(app, lambda: window._thread is None and said)
    assert "changed meanwhile" in said[0] and rw.saved(window.db, "r1")["lines"][0]["text"] == "My words."
    other.close()
