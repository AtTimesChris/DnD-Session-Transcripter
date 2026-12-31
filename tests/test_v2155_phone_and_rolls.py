"""v2.155: an attack of the DM that missed, damage taken back in the next breath, cover that was said, Damaged as a result, and what was left of the
twelve faults found by reading (deleting, notes with a new title, quotes, merges, Compare and merge, the edit report). Made-up names and lines."""
import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

import app.transcript_editor as te
from app import choice_steps, compare_logic, manual_roll, obsidian, quotes, range_dialogs as rd, session_note
from app.context_clues import advantage_of_dm, cover_said
from app.database import Database
from app.death_saves import death_saves
from app.roll_finder import find_rolls
from app.roll_finder_dialog import RollContext, RollFinderDialog


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def seg(i, sid, text, at=None, **more):
    at = 10.0 + 3 * i if at is None else at
    return {"_edit_id": f"id{i}", "start": at, "end": at + 2.0, "speaker_id": sid, "text": text, "speaker_confirmed": False, **more}


WHO = {"DM": "", "P1": "Mira", "P2": "Tov"}


def finder(lines, choices=None):
    segments = [seg(i, s, t) for i, (s, t) in enumerate(lines)]; choices = {} if choices is None else choices
    ctx = RollContext(data=lambda: {"events": find_rolls(segments, dm={"DM"}, people={"Mira": "Mira", "Tov": "Tov"}), "segments": segments, "taken": []},
                      who=lambda sid: {"DM": "Pat", "P1": "Robin", "P2": "Sam"}.get(sid, sid), role=lambda sid: "DM" if sid == "DM" else "Player",
                      lookup=lambda sid: (WHO.get(sid, ""), None if sid == "DM" else {}, "DM" if sid == "DM" else ""), sheet_for=lambda c: ({}, ""), people=lambda: ["Mira", "Tov"],
                      speakers=lambda: [("DM", "Pat"), ("P1", "Robin"), ("P2", "Sam")], overrides=lambda: dict(choices),
                      set_override=lambda k, f, v: choices.__setitem__((k, f), v) if v else choices.pop((k, f), None),
                      copy_override=lambda old, new, f: choices.setdefault((new, f), choices[old, f]), save_log=lambda rows: None, apply_texts=lambda *a, **k: 0,
                      play=None, pause=None, go_to=None, edit_players=None)
    return RollFinderDialog(ctx, lambda s: f"00:00:{int(s):02d}")


# ---- what the DM says
MISSED = [("DM", "They are going for Mira."), ("DM", "That's a 16."), ("P1", "I am behind the well."), ("DM", "And he doesn't hit you.")]


def test_a_dm_number_that_does_not_hit_is_an_attack(app):
    d = finder(MISSED); rows = [x for x in d.all_rows if x["type"] == "roll" and x["dm_attack"]]
    assert len(rows) == 1 and (rows[0]["result"]["total"], rows[0]["character"], rows[0]["outcome"]) == (16, "Mira", "fail")
    d.close(); d = finder([MISSED[1], ("DM", "The rain stops."), ("DM", "The door is shut.")])
    assert not [x for x in d.all_rows if x["type"] == "roll" and x["dm_attack"]]; d.close()   # a number alone is no attack


def test_damage_taken_back_counts_once(app):
    from app.roll_finder import taken_back
    row = lambda k, t, n, text, sid="DM": {"type": "taken", "key": k, "start": t, "taken": {"amount": n, "speaker": sid, "text": text}}
    assert taken_back([row("a", 10, 2, "Two damage."), row("b", 13, 4, "Sorry, it's four damage.")]) == {"a": "b"}
    assert not taken_back([row("a", 10, 2, "Two damage."), row("b", 13, 4, "Four damage.")])                 # two hits
    assert not taken_back([row("a", 10, 2, "Two damage."), row("b", 40, 4, "Sorry, it's four damage.")])          # too long after
    assert not taken_back([row("a", 10, 2, "Two damage."), row("b", 13, 4, "Sorry, it's four damage.", "P1")])    # somebody else


@pytest.mark.parametrize("sid,text,want", [("P1", "I'm in half cover behind the cart.", "Half"), ("DM", "You have three-quarters cover there.", "Three-quarters"), ("P1", "Do I have half cover?", ""),
                                           ("DM", "If you go there you have half cover.", ""), ("DM", "You don't have half cover.", ""), ("P1", "I take cover.", ""), ("P2", "I'm in half cover.", "")])
def test_cover_only_when_it_was_said(sid, text, want):
    assert cover_said([seg(0, sid, text, 50.0)], "P1", {"DM"}, 60.0, 62.0)[0] == want


def test_advantage_of_the_creature_is_shown_as_evidence():
    assert advantage_of_dm([seg(0, "DM", "That's pack tactics.", 58.0)], {"DM"}, 60.0, 62.0) and not advantage_of_dm([seg(0, "P1", "That's pack tactics.", 58.0)], {"DM"}, 60.0, 62.0)


# ---- the form
def form(**a):
    from app.roll_form import AddRollDialog
    return AddRollDialog(["Mira", "Tov"], "x", "0:10", lines=[seg(0, "P1", "x")], targets=["Grik"], existing=a or None)


def test_what_you_did_not_type_is_not_saved_as_typed(app):
    a = {"who": "Mira", "check": manual_roll.CONCENTRATION, "total": 12, "damage": 30, "edit_id": "id0", "start": 10.0, "end": 12.0}
    d = form(**a); v = d.values(); d.close(); assert v.get("dc") in (None, "") and manual_roll.outcome_from_numbers({**v, "damage": 10}) == "pass"


def test_damaged_is_a_result_on_the_pc_and_the_phone(app):
    from app import phone_page, roll_finder_dialog as rfd
    from app.roll_form import AddRollDialog
    d = form(); assert any(c.findData("hurt") >= 0 for c in d.findChildren(__import__("PySide6.QtWidgets", fromlist=["QComboBox"]).QComboBox)); d.close()
    assert "hurt" in rfd.EFFECTS_LABEL and "hurt" in Path(phone_page.__file__).read_text(encoding="utf-8") and AddRollDialog


def test_died_or_stable_on_an_added_death_save_ends_the_fall(app):
    check = next(c for c in ("Death save", "Death saving throw") if manual_roll.family(manual_roll.manual_check(c)) == "death")
    for after, ended in (("Died", "died"), ("Stable", "stable")):
        added = {"who": "Mira", "check": check, "total": 8, "after": after, "edit_id": "id1", "start": 13.0, "end": 15.0, "text": "An eight."}
        d = finder([("DM", "The rain falls."), ("P1", "An eight.")], {("added|1", "added"): json.dumps(added)}); falls = death_saves(d.log_rows()); d.close()
        assert [f["ended"] for f in falls] == [ended], after


def test_a_long_note_from_the_phone_stays_whole():
    from app import phone_desk
    assert phone_desk.NOTE_LONGEST >= 5000


# ---- the editor and the database
@pytest.fixture
def made(tmp_path, app, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    db = Database(str(tmp_path / "d.sqlite3")); windows = []

    def session(camp, n, lines):
        f = tmp_path / f"{camp[:4]}{n}.m4a"; f.write_bytes(b"x" * (n + 1)); db.add_recording(camp, str(f))
        rec = next(r["id"] for r in db.recordings(camp) if r["filename"].endswith(f.name)); run = db.save_transcript(rec, "en", "m", "x", json.dumps(lines))
        db.update_transcript_run(run, "x", json.dumps(lines), json.dumps({"P1": {"role": "Player", "player": "Robin"}, "P2": {"role": "Player", "player": "Sam"}})); return rec, run

    def editor(run, camp):
        ed = te.TranscriptEditor(dict(db.run(run)), None, None, [], [], {}, str(tmp_path / "b"), None, None, None, name_db=db, campaign_id=camp); ed.told = []
        ed._notify = lambda t, *a, **k: ed.told.append(t); ed.show(); windows.append(ed); return ed
    yield db, session, editor
    for w in windows:
        w._discard_unsaved = True; w.close()
    db.conn.close()


def left_of(db, *ids):
    out = {}
    for (t,) in db.conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        for r in db.conn.execute(f'SELECT * FROM "{t}"').fetchall():
            if any(i in str(v) for v in tuple(r) for i in ids):
                out[t] = out.get(t, 0) + 1
    return out


@pytest.mark.parametrize("what", ["session", "campaign"])
def test_nothing_stays_behind_and_nothing_of_another_goes(made, what):
    db, session, _e = made; one, two = db.create_campaign("One", "D&D 5e", ""), db.create_campaign("Two", "D&D 5e", ""); got = []
    for camp in (one, two):
        rec, run = session(camp, 0, [seg(0, "P1", "That's a 15.")]); got.append((camp, rec, run))
        db.add_quote(rec, run, "id0", 10, 12, "P1", "Robin", "That's a 15."); db.set_roll_override(run, "line:id0|0", "outcome", "pass"); db.meta_set(f"missed_speech|{run}", "[]"); db.meta_set(f"recap|{rec}", "x")
        db.change_session_points(rec, add=[{"start": 1.0, "end": 2.0, "text": "They met.", "kind": "NPC", "who": "Party", "state": "kept", "source": "you"}])
    other = left_of(db, *got[1]); was = left_of(db, *got[0][1:]); copy = db.export_recording(got[0][1])
    db.delete_recording(got[0][1]) if what == "session" else db.delete_campaign(one)
    assert not left_of(db, *(got[0][1:] if what == "session" else got[0])) and left_of(db, *got[1]) == other
    if what == "session":   # all that goes is in the copy, and comes back
        db.put_back(json.loads(json.dumps(copy))); now = left_of(db, *got[0][1:]); assert {t: now.get(t, 0) for t in was} == was


def test_merge_previous_takes_the_roll_choices_along(made):
    db, session, editor = made; camp = db.create_campaign("One", "D&D 5e", "")
    _rec, run = session(camp, 0, [seg(0, "P1", "Right then."), seg(1, "P1", "That's a 15."), seg(2, "P2", "Good.")]); db.set_roll_override(run, "line:id1|0", "outcome", "pass"); ed = editor(run, camp)
    ed._merge_row(1); assert db.roll_overrides(run) == {("line:id0|0", "outcome"): "pass"} and "came along" in ed.told[-1]
    ed.undo(); assert db.roll_overrides(run) == {("line:id1|0", "outcome"): "pass"} and len(ed._read_rows()) == 3
    ed.redo(); assert db.roll_overrides(run) == {("line:id0|0", "outcome"): "pass"}
    db.set_roll_override(run, "line:id0|0", "outcome", "fail"); ed.undo(); assert db.roll_overrides(run) == {("line:id1|0", "outcome"): "fail"}   # changed since: it goes back with its line as it is now


def test_merge_leaves_choices_it_cannot_place():
    go = lambda first, mine: choice_steps.choices_after_merge({("line:b|0", "outcome"): "pass", **mine}, "b", "a", "That's a 15.", first, f"{first} That's a 15.")
    assert go("Ready.", {}) and go("That's a 12.", {}) is None and go("Ready.", {("line:a|0", "who"): "Mira"}) is None
    assert choice_steps.choices_after_merge({}, "b", "a", "x", "y", "y x") == []


def test_a_quote_follows_the_speaker_only_when_you_say_so(made):
    db, session, editor = made; camp = db.create_campaign("One", "D&D 5e", ""); lines = [seg(0, "P1", "I ask the door to open."), seg(1, "P2", "It says no.")]
    rec, run = session(camp, 0, lines); db.add_quote(rec, run, "id0", 10, 12, "P1", "Robin", lines[0]["text"]); ed = editor(run, camp); w = ed.quotes_window()
    assert "now" not in w.kept.item(0, 1).text()
    ed.segments[0]["speaker_id"] = "P2"; ed._render_segments(); w.refill(); assert "now Sam" in w.kept.item(0, 1).text() and db.quotes(rec)[0]["speaker_name"] == "Robin"
    w.kept.selectRow(0); w.take_speaker(); q = db.quotes(rec)[0]; assert (q["speaker_name"], q["speaker_id"]) == ("Sam", "P2") and "now" not in w.kept.item(0, 1).text()


def test_a_quote_of_more_lines_is_only_marked():
    who = {"P1": "Robin", "P2": "Sam"}.get; q = {"text": "Robin: Open.\nSam: No.", "speaker_name": "Robin, Sam", "speaker_id": "", "start": 10, "end": 15}
    assert quotes.speaker_now(q, [seg(0, "P1", "Open."), seg(1, "P2", "No.")], who) is None
    assert quotes.speaker_now({**q, "text": "Bob: Open.\nSam: No."}, [seg(0, "P1", "Open."), seg(1, "P2", "No.")], who) is None   # only renamed since
    assert quotes.speaker_now(q, [seg(0, "P1", "Open."), seg(1, "P1", "No."), seg(2, "P2", "Bah.")], who) == {"name": "Robin", "speaker_id": "P1", "longer": True}
    assert quotes.speaker_now({"text": "Open.", "edit_id": "id0", "speaker_name": "P1", "speaker_id": "P1"}, [seg(0, "P1", "Open.")], who) is None   # named later: the same person


# ---- a note whose session has a new title
def note_at(folder, title, mine="", played="2026-01-02"):
    p, _s = session_note.write_session_note(folder / f"{title}.md", title, "Camp", played, {"rolls": "one"})
    if mine:
        p.write_text(p.read_text(encoding="utf-8") + mine, encoding="utf-8")
    return p


def test_a_new_title_renames_or_merges_only_its_own_note(tmp_path):
    import logging
    camp = {"name": "Camp", "id": "c"}; folder = obsidian.campaign_folder(tmp_path, "SK", camp) / "Sessions"; folder.mkdir(parents=True, exist_ok=True); log = logging.getLogger("t")
    n = lambda i, title, day="2026-01-02": {"recording_id": i, "title": title, "played_on": day}; look = lambda notes, known, no=(): obsidian.moved_session_notes(camp, notes, tmp_path, "SK", known, no)
    old = note_at(folder, "Night One", "I liked the ferry."); move, = look([n("r1", "The Ferry")], {"r1": ["Night One.md"]}); assert move["how"] == "rename"
    assert look([n("r1", "The Ferry")], {})[0]["old"] == old                                                             # exported before names were remembered: known by its day
    assert not look([n("r1", "The Ferry"), n("r2", "Night One", "2026-01-09")], {"r1": ["Night One.md"]})                # another session has that name now
    assert not look([n("r1", "The Ferry")], {"r1": ["Night One.md"]}, {("r1", "rename", "Night One.md")})                # you said No
    new = note_at(folder, "The Ferry"); move, = look([n("r1", "The Ferry")], {"r1": ["Night One.md", "The Ferry.md"]}); assert move["how"] == "merge"
    obsidian.move_session_note(move, log); text = new.read_text(encoding="utf-8")
    assert "I liked the ferry." in text and text.count("sk:begin rolls") == 1 and (folder / "Night One (merged).md").exists() and not old.exists()
    assert not look([n("r1", "The Ferry")], {"r1": ["Night One.md", "The Ferry.md"]})
    obsidian.move_session_note({"old": new, "new": folder / "Boat.md", "how": "rename"}, log); assert "I liked the ferry." in (folder / "Boat.md").read_text(encoding="utf-8")


from test_v266_main_window import window   # noqa: E402,F401  (fixture)


@pytest.mark.parametrize("say", [QMessageBox.No, QMessageBox.Yes])
def test_the_export_asks_and_no_is_the_default(app, window, monkeypatch, say):   # noqa: F811
    w, db, tmp = window; vault = tmp / "vault"; vault.mkdir(); asked = []; f = tmp / "one.wav"; f.write_bytes(b"RIFF"); db.add_recording(w.current_campaign_id, str(f))
    rec = next(r["id"] for r in db.recordings(w.current_campaign_id)); db.save_transcript(rec, "en", "m", "x", json.dumps([seg(0, "P1", "Hello.")])); db.set_recording_title(rec, "Night One")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(vault))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: (asked.append((a[1], a[4])), say if "session notes" in a[1] else QMessageBox.No)[1])
    for box in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, box, lambda *a, **k: None)
    w.export_campaign(); note, = vault.rglob("Night One.md"); note.write_text(note.read_text(encoding="utf-8") + "Mine.", encoding="utf-8")
    db.set_recording_title(rec, "The Ferry"); w.export_campaign(); mine = [a for a in asked if "session notes" in a[0]]; assert mine == [("Rename the session notes?", QMessageBox.No)]
    new, = vault.rglob("The Ferry.md"); assert ("Mine." in new.read_text(encoding="utf-8")) == note.parent.joinpath("The Ferry.md").exists() == (say == QMessageBox.Yes) or say == QMessageBox.No
    assert note.exists() == (say == QMessageBox.No)
    w.export_campaign(); w.export_campaign(); kinds = [a[0] for a in asked if "session notes" in a[0]]
    assert kinds == (["Rename the session notes?", "Merge the session notes?"] if say == QMessageBox.No else ["Rename the session notes?"])   # each asked once


# ---- Compare and merge, the edit report, what the phone could not do
def test_split_keeps_use_new_replace_reviewed_too(app, monkeypatch):
    d = rd.RangeMergeDialog([seg(0, "P1", "The old gate is open.", 10.0, speaker_confirmed=True)], [seg(1, "", "The gold gate is broken now. Yes.", 10.0)], 0, 60, lambda s: s or "?", lambda t: f"{t:.1f}", speaker_ids=["P1", "P2"])
    c = d._combo(0); pick = next(i for i in range(c.count()) if c.itemData(i) not in (rd.NEW, None) and "replace" in c.itemText(i).lower()); c.setCurrentIndex(pick); was = c.currentData()

    class Split:
        def __init__(self, new, parent): self.result_split = (0, ({**new[0], "text": "The gold gate is broken now."}, {**new[0], "text": "Yes."}))
        def exec(self): return QDialog.Accepted
    monkeypatch.setattr(rd, "SplitLineDialog", Split); d.table.setCurrentCell(0, 0); d._split_selected()
    assert d._combo(0).currentData() == was and d._edited
    asked = []; monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: (asked.append(a[2]), QMessageBox.Yes)[1])); d.reject(); assert asked


def test_the_edit_report_leaves_the_neighbours_words_alone():
    words = lambda *w: [{"word": x, "start": a, "end": a + 0.4} for x, a in w]
    raw = [{"start": 10.0, "end": 14.0, "text": "open the gate now", "words": words(("open", 10.0), ("the", 10.5), ("gate", 11.0), ("now", 13.5))}]
    cur = [seg(0, "P1", "Open the gate", 10.0, speaker_confirmed=True), seg(1, "P2", "now", 13.0, speaker_confirmed=True)]; cur[0]["end"] = 12.0; cur[1]["end"] = 14.0
    run = {"id": "r", "segments_json": json.dumps(cur), "raw_segments_json": json.dumps(raw), "model_name": "m", "created_at": ""}
    _t, s = compare_logic.edit_report(run); assert (s["words_removed"], s["words_added"], s["words_replaced"]) == (0, 0, 0) and "not known" in _t
    turns = [{"start": 9.0, "end": 14.5, "speaker_id": "P1"}]; assert compare_logic.edit_report(run, turns=turns)[1]["speaker_changed"] == 1
