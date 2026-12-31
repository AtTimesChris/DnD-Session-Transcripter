"""v2.159: eight faults found by a review of v2.154 to v2.158: damage taken back, cover said to somebody else, choices moved by Merge previous, a quote kept
again with other lines, half fetched sound on the phone, merged session notes, and Split at cursor in the log. Made-up names and lines."""
import json
import logging

import pytest

from app import choice_steps, obsidian, quotes, session_note
from app.context_clues import cover_said
from app.roll_finder import taken_back
from tests.test_v2122_phone import LINES, MAP, app, phone, window   # noqa: F401
from tests.test_v2155_phone_and_rolls import made, seg   # noqa: F401
from tests.test_v2158_phone_many import three   # noqa: F401


# ---- 1. damage taken back
def hit(key, t, n, text, target="", guess=""):
    return {"type": "taken", "key": key, "start": t, "taken": {"amount": n, "speaker": "DM", "text": text, "target": target}, "character": target or guess}


def test_damage_of_somebody_else_is_not_taken_back():
    five = hit("a", 10, 5, "Mira takes five.", "Mira")
    assert not taken_back([five, hit("b", 14, 4, "I mean, Tov takes four as well.", "Tov")])
    assert not taken_back([five, hit("b", 14, 4, "I mean, Tov takes four.", "Tov")])
    assert not taken_back([five, hit("b", 14, 4, "Sorry, she takes another four.")])                      # one more, not another number
    assert taken_back([five, hit("b", 14, 4, "I mean, Mira takes four.", "Mira")]) == {"a": "b"}
    assert taken_back([hit("a", 10, 5, "You take five.", guess="Mira"), hit("b", 14, 4, "No, sorry, you take four.", guess="Tov")]) == {"a": "b"}   # a guess is no proof of two people


def test_only_the_last_number_is_taken_back():
    five, six = hit("a", 10, 5, "Mira takes five.", "Mira"), hit("b", 13, 6, "Tov takes six.", "Tov")
    assert taken_back([five, six, hit("c", 16, 4, "Sorry, it's four damage.")]) == {"b": "c"}
    assert taken_back([five, six, hit("c", 16, 4, "I mean, Mira takes four.", "Mira")]) == {"a": "c"}
    assert taken_back([hit("a", 10, 2, "Two damage."), hit("b", 13, 3, "Sorry, it's three."), hit("c", 16, 4, "I mean four.")]) == {"a": "b", "b": "c"}


# ---- 2. cover
def cover(*lines, start=60.0):
    segments = [seg(i, sid, text, at) for i, (at, sid, text) in enumerate(lines)]
    return cover_said(segments, "P1", {"DM"}, start, start + 2, names={"P1": ["Mira"], "P2": ["Tov"]})[0]


def test_cover_is_for_the_one_it_was_said_to():
    assert cover((30, "DM", "Tov, you have half cover.")) == "" and cover((58, "DM", "You have half cover, Tov.")) == ""
    assert cover((30, "DM", "Mira, you have half cover.")) == "Half" and cover((30, "DM", "Mira, you have half cover behind Tov.")) == "Half"
    assert cover((27, "P2", "I duck behind the cart."), (30, "DM", "You have half cover.")) == ""         # the one who spoke last is the one spoken to
    assert cover((27, "P1", "I duck behind the cart."), (30, "DM", "You have half cover.")) == "Half"
    assert cover((20, "DM", "You have half cover.")) == ""                                              # nobody knows to whom, long before the attack
    assert cover((61, "DM", "You have half cover, so that misses.")) == "Half"


def test_cover_that_is_gone_counts_no_more():
    has = (40, "P1", "I'm in half cover behind the cart.")
    assert cover(has) == "Half" and cover(has, (50, "P1", "I'm out of cover now.")) == "" and cover(has, (50, "DM", "Mira, you have no cover any more.")) == ""
    assert cover(has, (50, "DM", "Tov, you have no cover any more.")) == "Half" and cover(has, (50, "DM", "Mira, do you have no cover?")) == "Half"


def test_the_roll_finder_knows_who_the_cover_was_for(app):   # noqa: F811
    from tests.test_v2155_phone_and_rolls import finder
    for name, there in (("Mira", True), ("Tov", False)):
        d = finder([("DM", f"{name}, you have half cover."), ("DM", "They are going for Mira."), ("DM", "That's a 16."), ("DM", "And he doesn't hit you.")])
        row, = (x for x in d.all_rows if x["type"] == "roll" and x["dm_attack"]); d.close(); assert ("cover" in str(row["odd"])) == there, name


# ---- 3 and 8. Merge previous
ASK = ("Give me a perception check.", "Now make a stealth check.")


def test_a_choice_on_one_of_two_asks_is_not_moved():
    go = lambda first, last: choice_steps.choices_after_merge({("line:b|ask", "outcome"): "pass"}, "b", "a", last, first, f"{first} {last}")
    assert go(*ASK) is None and go(ASK[1], ASK[1]) is None
    assert go("Right then.", ASK[1]) == [("line:b|ask", "line:a|ask", "outcome", "pass", "pass")]


def test_choices_that_point_to_the_line_go_along(made):   # noqa: F811
    db, session, editor = made; camp = db.create_campaign("One", "D&D 5e", "")
    _r, run = session(camp, 0, [seg(0, "P1", ASK[0]), seg(1, "P1", ASK[1]), seg(2, "P2", "That's a 15.")])
    added = {"check": "Loot", "who": "id1", "edit_id": "id1", "lines": {"roll": "id1", "result": "id2"}}
    mine = {("line:id2|0", "result_line"): "id1", ("line:id2|0", "target_line"): "id1", ("line:id2|0", "intent"): "id1", ("line:id2|0", "note"): "id1", ("added|1", "added"): json.dumps(added), ("line:id1|ask", "outcome"): "pass"}
    for (k, f), v in mine.items(): db.set_roll_override(run, k, f, v)
    ed = editor(run, camp); ed._merge_row(1); now = db.roll_overrides(run)
    assert [now["line:id2|0", f] for f in ("result_line", "target_line", "intent", "note")] == ["id0", "id0", "id0", "id1"]
    assert json.loads(now["added|1", "added"]) == {**added, "edit_id": "id0", "lines": {"roll": "id0", "result": "id2"}}
    assert now["line:id1|ask", "outcome"] == "pass" and "look at that roll again" in ed.told[-1]          # which ask it is of cannot be told: said, not moved
    ed.undo(); assert db.roll_overrides(run) == mine
    ed.redo(); assert db.roll_overrides(run) == now


# ---- 4. a quote kept again
def test_a_quote_kept_again_never_loses_a_line(made):   # noqa: F811
    db, session, _e = made; camp = db.create_campaign("One", "D&D 5e", ""); rec, run = session(camp, 0, [seg(0, "P1", "x")])
    keep = lambda text, a, b, who, sid="", note=None: db.add_quote(rec, run, "id1", a, b, sid, who, text, note)
    q = keep("Open the gate.", 13, 15, "Robin", "P1"); db.update_quote(q, "Sam: It is late.\nRobin: Open the gate.", 10, 15, "Sam, Robin")
    assert keep("Robin: Open the gate.\nAlex: It says no.", 13, 18, "Robin, Alex", note="at the gate") == q
    got, = db.quotes(rec); all3 = "Sam: It is late.\nRobin: Open the gate.\nAlex: It says no."
    assert (got["text"], got["start"], got["end"], got["speaker_name"], got["note"]) == (all3, 10, 18, "Sam, Robin, Alex", "at the gate")
    keep("Open the gate.", 13, 15, "Robin", "P1"); assert db.quotes(rec)[0]["text"] == all3
    keep(all3.replace("late", "very late"), 10, 18, "Sam, Robin, Alex"); assert db.quotes(rec)[0]["text"] == all3.replace("late", "very late")   # all its lines again: brought up to date


def test_the_editor_shows_the_quote_as_it_will_be(made, monkeypatch):   # noqa: F811
    from PySide6.QtCore import QItemSelectionModel
    from PySide6.QtWidgets import QInputDialog
    db, session, editor = made; camp = db.create_campaign("One", "D&D 5e", ""); lines = [seg(0, "P2", "It is late."), seg(1, "P1", "Open the gate."), seg(2, "P2", "It says no.")]
    rec, run = session(camp, 0, lines); q = db.add_quote(rec, run, "id1", 13, 15, "P1", "Robin", "Open the gate."); db.update_quote(q, "Sam: It is late.\nRobin: Open the gate.", 10, 15, "Sam, Robin")
    ed = editor(run, camp); shown = []; monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: (shown.append(a[2]), ("", True))[1]))
    ed.table.clearSelection()
    for r in (1, 2): ed.table.selectionModel().select(ed.table.model().index(r, 3), QItemSelectionModel.Select | QItemSelectionModel.Rows)
    ed.mark_quote(); text = db.quotes(rec)[0]["text"]; assert text == "Sam: It is late.\nRobin: Open the gate.\nSam: It says no." and text in shown[0]


# ---- 5. the sound that came in stays
def test_a_half_fetched_sound_stays_when_the_pc_has_none(three):   # noqa: F811
    from tests.test_v2158_phone_many import KEPT
    ph, b = three, three.b; run = ph.runs["Session 2"]; key = json.dumps(run)
    b.js("document.querySelector('[aria-label=\"Take Session 2 with me\"],[aria-label^=\"Take Session 2\"]').click()"); b.tap("Put it on this phone"); b.until("!busy&&S.screen==='sessions'")
    b.js(f"(async()=>{{const p=await kept('packs','readonly',s=>s.get({key}));p.parts.push({{a:310,b:600}});await kept('packs','readwrite',s=>s.put(p))}})()")   # as when it was stopped after the first of two pieces
    was = b.js(KEPT)["Session 2"]; assert not was["all"] and was["bytes"] > 0
    segs = json.loads(ph.db.run(run, "segments_json")["segments_json"]); segs[-1]["text"] = "We walk on to the new mill."; ph.db.update_transcript_run(run, "x", json.dumps(segs), json.dumps(MAP))
    for f in (ph.tmp / "rec" / "processed_audio").iterdir(): f.unlink()
    b.js("void act(sessions)"); b.until("!busy&&document.body.innerText.includes('Changed on the PC since')")
    b.js("[...document.querySelectorAll('[aria-label=\"Take it again\"]')][0].click()"); b.until("!busy&&S.screen==='sessions'&&!document.querySelector('[aria-label=\"Take it again\"]')")
    now = b.js(KEPT)["Session 2"]; assert now["lines"][-1] == "We walk on to the new mill." and now["sound"] and now["bytes"] == was["bytes"]
    assert b.js(f"kept('sound','readonly',s=>s.get([{key},0])).then(x=>x.size)") == was["bytes"]
    assert "The PC has the rest no more" in b.js("document.body.innerText") and len(now["lines"]) == len(LINES)


# ---- 6. merged session notes
def test_merged_words_stand_under_my_notes(tmp_path):
    folder = tmp_path; old, new = folder / "Night One.md", folder / "The Ferry.md"
    for p in (old, new): session_note.write_session_note(p, p.stem, "Camp", "2026-01-02", {"rolls": "one"})
    old.write_text(old.read_text(encoding="utf-8").replace("## Recap\n", "## Recap\n\nWe crossed.\n") + "I liked the ferry.\n\n## Loot\n\nA rope.\n", encoding="utf-8")
    new.write_text(new.read_text(encoding="utf-8") + "First words.\n\n## Plans\n\nGo north.\n", encoding="utf-8"); whole = new.read_text(encoding="utf-8")
    obsidian.move_session_note({"old": old, "new": new, "how": "merge"}, logging.getLogger("t")); text = new.read_text(encoding="utf-8")
    at = [text.index(w) for w in ("## My notes", "First words.", "We crossed.", "I liked the ferry.", "A rope.", "## Plans", "Go north.")]; assert at == sorted(at)
    heads = [l for l in text.splitlines() if l.startswith("## ")]; assert heads == [l for l in whole.splitlines() if l.startswith("## ")]   # no second My notes, Recap or Loot
    assert all(l in text for l in whole.splitlines()) and (folder / "Night One (merged).md").exists()


# ---- 7. Split at cursor
def test_split_at_the_cursor_is_compared_in_the_log(made, caplog):   # noqa: F811
    db, session, editor = made; camp = db.create_campaign("One", "D&D 5e", ""); _r, run = session(camp, 0, [seg(0, "P1", "Open the gate. It says no.", speaker_confirmed=True), seg(1, "P2", "Good.")]); ed = editor(run, camp)
    log = logging.getLogger("localsessionkeeper"); log.addHandler(caplog.handler); was = log.level; log.setLevel(logging.INFO)
    try:
        ed.table.setCurrentCell(0, 3); box = ed._cw(0, 3); c = box.textCursor(); c.setPosition(14); box.setTextCursor(c); ed.split_at_cursor()
    finally: log.removeHandler(caplog.handler); log.setLevel(was)
    said, = {r.getMessage() for r in caplog.records if "Came out | Line split at the cursor" in r.getMessage()}   # once, through two handlers
    assert "lines: should 3, is 3" in said and "words: should 7, is 7" in said and "reviewed: should 1, is 1" in said and "DIFF" not in said
