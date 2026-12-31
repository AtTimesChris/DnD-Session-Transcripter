"""v2.156: what should have come out and what did, in the log, and tools/check_testing.py that compares the two: a good end passes, a wrong result fails, a line
that something ran is only "used". Made-up names, lines and log lines."""
import json
import logging
import re
import re._parser as parser
import sys
from pathlib import Path

import pytest

import app.transcript_editor as te
from app import backup_folder, came_out, obsidian, session_note
from app.database import Database
from tests.test_v2122_phone import line, phone, window   # noqa: F401
from tests.test_v2155_phone_and_rolls import app, finder, made, seg   # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
CHECKS = ROOT / "docs" / "testing_checks.json"
sys.path.insert(0, str(ROOT / "tools"))
ct = pytest.importorskip("check_testing", reason="the tools are not on GitHub")


@pytest.fixture
def said():
    got, logger = [], logging.getLogger("localsessionkeeper")

    class Keep(logging.Handler):
        def emit(self, record):
            if record.getMessage().startswith(came_out.MARK):
                got.append((record.levelname, record.getMessage()))
    keep, level = Keep(), logger.level; logger.addHandler(keep); logger.setLevel(logging.INFO)
    yield got
    logger.removeHandler(keep); logger.setLevel(level)


def of(said, name):
    """The last comparison of this name: True when it was right."""
    lines = [x for x in said if ct.compared("INFO | " + x[1], name)]; assert lines, (name, said)
    level, text = lines[-1]; right = not ct.compared("INFO | " + text, name)[1]; assert right == (level == "INFO"); return right


# ---- the checker, on made-up log lines
SETUP = {"error_line": r"^(ERROR|CRITICAL) \||^Traceback", "action_line": r"^INFO \| (?!Qt:)"}
row = lambda text, at=1, v="99.0": [f"2030-01-01 10:00:{at:02d}", v, text]


def like(pattern):
    """A log line this pattern finds, made from the pattern itself."""
    def text(parts):
        out = ""
        for op, a in parts:
            op = str(op)
            if op == "LITERAL": out += chr(a)
            elif op == "NOT_LITERAL": out += "x" if a != ord("x") else "y"
            elif op == "ANY": out += "x"
            elif op == "IN":
                kind, v = a[0]; out += {"LITERAL": lambda: chr(v), "RANGE": lambda: chr(v[1]), "CATEGORY": lambda: "7", "NEGATE": lambda: "x"}[str(kind)]()
            elif op in ("MAX_REPEAT", "MIN_REPEAT"): out += text(a[2]) * max(a[0], 1)
            elif op == "SUBPATTERN": out += text(a[3])
            elif op == "BRANCH": out += text(a[1][0])
        return out
    s = text(parser.parse(pattern)); assert re.search(pattern, s), (pattern, s); return s


def listed():
    return [c for c in json.loads(CHECKS.read_text(encoding="utf-8"))["checks"] if c.get("see") or c.get("compare")] if CHECKS.is_file() else []


@pytest.mark.parametrize("check", listed(), ids=lambda c: c["id"])
def test_every_log_check_good_wrong_and_only_used(check):
    see = check.get("see") or []; see = [see] if isinstance(see, str) else see; used = [row(like(p), n + 1) for n, p in enumerate(see)]
    names = check.get("compare") or []; names = [names] if isinstance(names, str) else names
    line_ = lambda n, a, b, at: row(f"INFO | Came out | {n} | lines: should {a}, is {b} | same: should 3fa1c2d4, is 3fa1c2d4", at)
    if see:
        assert ct.judge(used, check, SETUP)[0] == ("pass" if check.get("proves") else "used")
        assert ct.judge(used + [row("ERROR | it broke", 9)], check, SETUP)[0] == "fail"
        if len(used) > 1 and len({r[2] for r in used}) > 1 and not all(re.search(p, used[0][2]) for p in see):
            assert ct.judge(used[:1], check, SETUP)[0] is None   # only begun
    if check.get("fail"):
        assert ct.judge(used + [row(like(check["fail"]), 9)], check, SETUP)[0] == "fail"
    if names:
        good = [line_(n, 9, 9, 10 + i) for i, n in enumerate(names)]
        assert ct.judge(used + good, check, SETUP)[0] == "pass"
        for i in range(len(names)):
            bad = good[:i] + [line_(names[i], 9, 8, 10 + i)] + good[i + 1:]; result, _when, why = ct.judge(used + bad, check, SETUP)
            assert result == "fail" and "should be 9, is 8" in why
            assert ct.judge(bad + good, check, SETUP)[0] == "fail" and ct.judge([[r[0], "98.0", r[2]] for r in bad] + good, check, SETUP)[0] == "pass"   # put right in a later version
        assert ct.judge(used + good[1:], {**check, "proves": False}, SETUP)[0] != "pass"
        assert ct.judge([row(f"INFO | Came out | {n} | lines: should 0, is 0") for n in names], {k: v for k, v in check.items() if k != "see"}, SETUP)[0] is None   # nothing in it proves nothing


def test_the_patterns_no_longer_take_a_no_or_another_window():
    by = {c["id"]: c for c in listed()}
    if not by:
        pytest.skip("the list of tests is not on GitHub")
    for i, text in (("83-10", "INFO | Message answered | Load AI points | No"), ("83-6", "INFO | Message answered | Missed speech | closed"),
                    ("83-1", "INFO | Possible rolls list | 47 rows | 7 from What happened | 1 said back"), ("92-1", "INFO | Backup folder put right | 0 files moved up")):
        assert ct.judge([row(text)], by[i], SETUP)[0] is None, i


@pytest.fixture
def project(tmp_path):
    (tmp_path / "docs").mkdir(); (tmp_path / "logs").mkdir()
    checks = [{"id": "1-1", "where": "PC", "say": "Save it", "see": r"Saving \|", "then": "Is it saved?", "compare": "Saved"}, {"id": "1-2", "where": "PC", "say": "Look", "see": r"Looked \|", "then": "Is it nice?"},
              {"id": "1-3", "where": "PC", "say": "Copy", "see": r"Copied: ok", "proves": True}, {"id": "1-4", "where": "PC", "say": "Join", "ask": "Joined?", "compare": "Joined"}]
    setup = {"logs": {"PC": {"files": "logs/a.log", "line": r"^(?P<when>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \| (?P<text>.*)$", "date": "%Y-%m-%d %H:%M:%S"}}, "version_line": r"Starting v([\d.]+)", "mark_docs": ["docs/T.md"], "checks": checks, **SETUP}
    (tmp_path / "docs" / "testing_checks.json").write_text(json.dumps(setup), encoding="utf-8"); (tmp_path / "docs" / "T.md").write_text("- [x] a %%t 1-1%%\n- [x] b %%t 1-2%%\n- [x] c %%t 1-3%%\n- [x] by hand %%t 9-9%%\n- [x] both %%t 1-1 1-3%%\n", encoding="utf-8")

    def run(*args, log=(), results=None):
        (tmp_path / "logs" / "a.log").write_text("\n".join(["2030-01-01 09:00:00 | INFO | Starting v2.0", *log]), encoding="utf-8"); file = tmp_path / "docs" / "TEST_RESULTS.json"
        if results is not None:
            file.write_text(json.dumps(results), encoding="utf-8")
        old, sys.argv, was = sys.argv, ["x", "--root", str(tmp_path), *args], sys.stdout
        sys.stdout = type("Out", (list,), {"write": lambda s, t: s.append(t), "flush": lambda s: None, "reconfigure": lambda s, **k: None})()
        try:
            ct.main(); out = "".join(sys.stdout)
        finally:
            sys.argv, sys.stdout = old, was
        return out, json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}, (tmp_path / "docs" / "T.md").read_text(encoding="utf-8")
    return run


USED = ["2030-01-01 10:00:00 | INFO | Saving | x", "2030-01-01 10:00:01 | INFO | Looked | x", "2030-01-01 10:00:02 | INFO | Copied: ok"]


def test_used_is_never_shown_as_passed(project):
    out, results, _doc = project(log=USED)
    assert {i: results[i]["result"] for i in ("1-1", "1-2", "1-3")} == {"1-1": "used", "1-2": "used", "1-3": "pass"} and "Passed 1 of 4" in out and "Used, result not checked (no pass): 2" in out
    assert "Is it nice?  (used 2030-01-01)" in out and "Joined?" not in out and "1-4 Join" in out   # not done yet: the program will tell
    out, results, _doc = project(log=USED + ["2030-01-01 10:01:00 | INFO | Came out | Saved | lines: should 3, is 3", "2030-01-01 10:01:01 | WARNING | Came out | Joined | lines: should 3, is 2"])
    assert results["1-1"]["result"] == "pass" and results["1-4"]["result"] == "fail" and "lines should be 3, is 2" in out and "Came out wrong: Joined" in out


def test_your_own_answers_stay(project):
    mine = {"1-1": {"result": "fail", "by": "user", "when": "2029-01-01 00:00:00", "note": "gone"}, "1-2": {"result": "partly", "by": "user", "when": "2029-01-01 00:00:00", "note": "half"}, "1-4": {"result": "pass", "by": "user", "when": "2029-01-01 00:00:00", "note": ""}}
    out, results, _doc = project(log=USED + ["2030-01-01 10:01:00 | INFO | Came out | Saved | lines: should 3, is 3"], results=mine)
    assert {i: results[i] for i in mine} == mine and "try it again" in out


def test_recheck_shows_first_and_takes_back_only_what_the_log_gave(project):
    log = {"result": "pass", "by": "log", "when": "2030-01-01 10:00:00", "note": ""}; was = {"1-1": log, "1-2": log, "1-3": log}
    out, results, doc = project("--recheck", log=USED, results=was); assert "2 passes" in out and results == was and doc.count("[x]") == 5
    _out, results, doc = project("--recheck", "yes", log=USED); assert {i: results[i]["result"] for i in was} == {"1-1": "used", "1-2": "used", "1-3": "pass"}
    assert doc == "- [ ] a %%t 1-1%%\n- [ ] b %%t 1-2%%\n- [x] c %%t 1-3%%\n- [x] by hand %%t 9-9%%\n- [~] ~ both %%t 1-1 1-3%%\n"
    mine = {**was, "1-2": {**log, "by": "user"}}; _out, results, _doc = project("--recheck", "yes", log=USED, results=mine); assert results["1-2"] == mine["1-2"]


# ---- what the program writes: right, and proved able to be wrong
def test_only_numbers_and_fingerprints(said):
    came_out.say("Made up", lines=(3, 3), text=("Mira opens the door", "Mira opens the door"), who=("Robin", "Sam"), there=(True, None))
    level, text = said[-1]; assert level == "WARNING" and re.fullmatch(r"Came out \| Made up( \| [a-z ]+: should ([0-9]+|[0-9a-f]{8}), is ([0-9]+|[0-9a-f]{8}))+", text) and not re.search("Mira|Robin|Sam|door", text)


LINES = [seg(0, "P1", "Right then."), seg(1, "P1", "That's a 15.", speaker_confirmed=True), seg(2, "P2", "Good."), seg(3, "P2", "On we go.")]


@pytest.fixture
def ed(made):
    db, session, editor = made; camp = db.create_campaign("One", "D&D 5e", ""); _rec, run = session(camp, 0, LINES); db.set_roll_override(run, "line:id1|0", "outcome", "pass"); return editor(run, camp)


def lose_a_line(ed, monkeypatch):
    """The list loses its last line with the next change."""
    real = ed._rebuild_playback_index
    monkeypatch.setattr(ed, "_rebuild_playback_index", lambda *a, **k: (real(*a, **k), ed.table.removeRow(ed.table.rowCount() - 1) if ed.table.rowCount() > 1 else None)[0])


@pytest.mark.parametrize("broken", [False, True])
def test_merge_undo_split_and_remove(ed, said, monkeypatch, broken):
    if broken:
        lose_a_line(ed, monkeypatch)
    ed._merge_row(1); assert of(said, "Lines merged") is not broken
    if not broken:
        assert of(said, "Roll choices of a merged line")
        ed.undo(); assert of(said, "Undo in the editor"); ed.redo(); assert of(said, "Redo in the editor"); ed.undo()
        r = ed._row_for_edit_id("id3"); ed._ensure_row(r); ed._cw(r, 3).setPlainText("On we | go."); ed.split_markup(["id3"]); assert of(said, "Lines split") and len(ed._read_rows()) == 5
        ed._remove_row(ed._row_for_edit_id("id0")); assert of(said, "Line removed") and len(ed._read_rows()) == 4


@pytest.mark.parametrize("what,do", [("Undo in the editor", lambda ed: ed.undo()), ("Line removed", lambda ed: ed._remove_row(0)),
                                     ("Lines split", lambda ed: (ed._ensure_row(0), ed._cw(0, 3).setPlainText("Right | then."), ed.split_markup(["id0"])))])
def test_a_lost_line_is_seen(ed, said, monkeypatch, what, do):
    ed._remove_row(ed._row_for_edit_id("id2")); ed._undo_capture(); lose_a_line(ed, monkeypatch); do(ed); assert not of(said, what)


def test_a_choice_that_stayed_behind_is_seen(ed, said, monkeypatch):
    monkeypatch.setattr(ed, "_put_choices", lambda *a, **k: None); ed._merge_row(1); assert not of(said, "Roll choices of a merged line")


@pytest.mark.parametrize("broken", [False, True])
def test_the_saved_transcript_is_read_back(ed, said, monkeypatch, broken):
    ed.database_path = str(ed.name_db.path) if hasattr(ed.name_db, "path") else ed.name_db.conn.execute("PRAGMA database_list").fetchone()[2]
    if broken:
        real = Database.update_transcript_run
        monkeypatch.setattr(Database, "update_transcript_run", lambda self, run, text, segs, *a, **k: real(self, run, text, json.dumps(json.loads(segs)[:-1]), *a, **k))
    ed._remove_row(0); ed.flush_autosave(); assert of(said, "Transcript saved") is not broken


@pytest.mark.parametrize("broken", [False, True])
def test_an_exported_note_keeps_its_parts_and_your_words(tmp_path, said, monkeypatch, broken):
    items = [{"recording_name": f"s{i}.m4a", "title": f"Session {i}", "speaker_map": {}, "segments": []} for i in (1, 2)]; go = lambda: obsidian.export_session_notes({"name": "One"}, items, str(tmp_path), "SK", logging.getLogger("x"))
    path = go()[0][1]; assert of(said, "Session note exported") and of(said, "Session notes, one each"); path.write_text(path.read_text(encoding="utf-8") + "\nThe door was red.\n", encoding="utf-8")
    if broken:
        monkeypatch.setattr(session_note, "write_session_note", lambda p, *a: (p.write_text(session_note.new_note(*a), encoding="utf-8"), (p, "updated"))[1])
    said.clear(); go(); first = [x for x in said if "Session note exported" in x[1]][0]; assert (first[0] == "WARNING") is broken and "door" not in str(said)


@pytest.mark.parametrize("broken", [False, True])
def test_the_backup_holds_what_the_program_holds(made, tmp_path, said, monkeypatch, broken):
    db, session, _e = made; camp = db.create_campaign("One", "D&D 5e", ""); _rec, run = session(camp, 0, LINES); db.set_roll_override(run, "line:id1|0", "outcome", "pass"); (tmp_path / "nas").mkdir()
    if broken:
        real = backup_folder.copy_db

        def short(src, out):
            import sqlite3
            real(src, out); c = sqlite3.connect(out); c.execute("DELETE FROM roll_overrides"); c.commit(); c.close()
        monkeypatch.setattr(backup_folder, "copy_db", short)
    backup_folder.back_up(str(tmp_path / "d.sqlite3"), str(tmp_path / "nas"), str(tmp_path / "work")); assert of(said, "Backup") is not broken


@pytest.mark.parametrize("broken", [False, True])
def test_undo_in_the_roll_finder(app, said, broken):   # noqa: F811
    choices = {}; d = finder([("DM", "Mira, a Perception check."), ("P1", "That's a 15.")], choices); x = next(y for y in d.all_rows if y["type"] == "roll"); d._set_field(x["key"], "outcome", "pass"); d._reload()
    with d._one_step("two"):
        d._set_choice(x["key"], "outcome", "fail"); d._set_choice(x["key"], "adv", "adv")
    if broken:
        d.ctx.put_back = lambda *a: None
    d._undo_choice(); assert of(said, "Undo in the roll finder") is not broken; d.close()


def test_work_from_the_phone_is_read_back(phone, said, monkeypatch):   # noqa: F811
    a = line(phone, "e11"); op = lambda i, name, **k: {"id": i, "name": name, "args": k, "new": "", "force": False}
    ops = [op("a1", "line", id="e11", before=a["text"], was=a["speaker"], text="We walk on.", reviewed=True), op("a2", "delete", id="e10", before=line(phone, "e10")["text"], was=line(phone, "e10")["speaker"])]
    assert all(x.get("ok") for x in phone.call("send", ops=ops)["did"]) and of(said, "Phone work saved") and "lines: should 2, is 2" in said[-1][1]
    from app import phone_desk
    monkeypatch.setattr(phone_desk.PhoneDesk if hasattr(phone_desk, "PhoneDesk") else type(phone.desk), "do_line", lambda self, run, **k: {"split": False})
    a = line(phone, "e9"); phone.call("send", ops=[op("a3", "line", id="e9", before=a["text"], was=a["speaker"], text="Nothing of it.")]); assert not of(said, "Phone work saved")


def test_a_line_approved_after_it_was_unticked(said):
    w = came_out.PhoneWork(); w.done("line", {"id": "a", "reviewed": False, "text": "Hm."}); w.done("line_right", {"id": "a"}); w.say("Phone work saved", [seg(0, "P1", "Hm.", _edit_id="a") | {"speaker_confirmed": True}]); assert of(said, "Phone work saved")


def test_a_note_that_cannot_be_read_does_not_stop_the_export(tmp_path, said, monkeypatch):
    monkeypatch.setattr(obsidian, "_read", lambda p: None); items = [{"recording_name": "s.m4a", "title": "One", "speaker_map": {}, "segments": []}]
    assert obsidian.export_session_notes({"name": "C"}, items, str(tmp_path), "SK", logging.getLogger("x"))[0][2] == "created" and not [x for x in said if "Session note exported" in x[1]]


def test_a_concentration_save_is_shown_as_you_filled_it_in():
    from app.manual_roll import CONCENTRATION, read_back
    a = {"check": CONCENTRATION, "who": "Mira", "total": 14}; row_ = {"check": "CON save", "who": "Mira", "total": 14}   # the row's own name for it
    assert read_back(a, row_)[1] == [] and read_back(a, {**row_, "check": "WIS save"})[1] == ["Asked for"]


def test_reviewed_lines_in_a_new_version(said):
    old = [s for s in LINES if s["speaker_confirmed"]]; new = [dict(s, _edit_id="z" + s["_edit_id"]) for s in LINES]
    came_out.reviewed_kept("Reviewed lines kept", old, new); assert of(said, "Reviewed lines kept")
    came_out.reviewed_kept("Reviewed lines kept", old, [dict(s, text="Other.") for s in new]); assert not of(said, "Reviewed lines kept")
