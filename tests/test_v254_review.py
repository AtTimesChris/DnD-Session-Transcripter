"""v2.54: ✓ Checked rows and keyboard review in the roll finder, checked rows saved as answers, dice read out after
the dice ("3d6 plus 3" … "6, 4, and 1"), advantage only from the d20 part of a roll, separate windows, Go to line
keeping its place, and the speaker re-check report listing only voice groups that still have lines."""
import json

import pytest
from PySide6.QtWidgets import QApplication, QDialog

from app.roll_finder import dice_faces, find_rolls, detect_advantage
from app.roll_eval import answers_from_checked, stretches, score_stretches


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _segs(lines, step=3.0):
    return [{"_edit_id": i + 1, "start": 100.0 + i * step, "end": 102.0 + i * step, "speaker_id": s, "text": t}
            for i, (s, t) in enumerate(lines)]


# ---------- detection ----------
def test_dice_read_out_after_the_dice_give_the_damage_total():
    assert dice_faces("6, 4, and 1", [(3, 6)]) == [6, 4, 1]
    assert dice_faces("two and five", [(2, 8)]) == [2, 5]
    assert dice_faces("6, 4, and 7", [(3, 6)]) is None        # a 7 cannot be on a d6
    assert dice_faces("6 and 4", [(3, 6)]) is None            # three dice named, two numbers
    assert dice_faces("6, 4 and 1 goblins", [(3, 6)]) is None  # other words: not just the dice
    assert dice_faces("6 and 4", [(1, 6)]) is None            # one die: a plain number is handled elsewhere
    segs = _segs([("p", "Gonna slash."), ("p", "14."), ("d", "That hits."), ("p", "3d6 plus 3."), ("p", "6, 4, and 1")])
    ev = [e for e in find_rolls(segs, dm={"d"}) if e["check"][0] == "attack"]
    dmg = [r for r in ev[0]["results"] if r["kind"] == "damage" and r.get("total") is not None]
    assert dmg and dmg[0]["total"] == 14 and dmg[0]["faces"] == [6, 4, 1]


def test_advantage_said_after_the_roll_about_someone_else_is_not_this_rolls():
    segs = _segs([("p", "Gonna slash."), ("p", "14."), ("d", "That hits."), ("p", "2d6 plus 3."), ("p", "Eleven damage."),
                  ("p", "And then I move away."), ("d", "The cleric should have had disadvantage as well."),
                  ("p", "Oh really?")], step=4.0)
    ev = [e for e in find_rolls(segs, dm={"d"}) if e["check"][0] == "attack"][0]
    assert detect_advantage(ev) == ("", "")
    segs = _segs([("p", "I attack with disadvantage."), ("p", "14."), ("d", "That hits.")])
    ev = [e for e in find_rolls(segs, dm={"d"}) if e["check"][0] == "attack"][0]
    assert detect_advantage(ev)[0] == "dis"


# ---------- answers from checked rows (Qt-free) ----------
def _row(key, t, kind="roll", check=("attack", None), total=None, outcome="", checked=True, ev=None, who="Mira", text="x"):
    return {"type": "roll", "key": key, "start": t, "kind": kind, "check": check, "player": "", "character": who,
            "outcome": outcome, "checked": checked, "event": {"start": ev if ev is not None else t},
            "result": {"total": total, "text": text, "kind": "damage" if kind == "damage" else "d20"} if total is not None or kind == "damage" else None}


def test_checked_rows_become_one_answer_per_roll():
    rows = [_row("a", 10, total=17, outcome="pass", ev=10),
            _row("b", 14, kind="damage", ev=10),                      # "2d6 plus 3": dice, no total yet
            _row("c", 16, kind="damage", total=11, ev=10),            # "Eleven."
            _row("d", 30, kind="damage", total=11, ev=10),            # "You did 11?": the same total again
            _row("e", 40, total=9, outcome="ignore"),                 # not a roll
            _row("f", 50, total=12, checked=False),                   # not checked yet: ends the stretch
            _row("g", 60, check=("skill", "Stealth"), outcome="fail")]   # number not heard, but it failed
    a = answers_from_checked(rows, run_id="r1")
    kinds = [(x["kind"], x["total"], x["t"]) for x in a["rolls"]]
    assert kinds == [("attack", 17, 10.0), ("damage", 11, 30.0), ("skill", None, 60.0)]
    assert a["rolls"][1]["also"] == [14.0, 16.0]
    assert a["not_rolls"] == [{"t": 40.0, "said": "x", "why": "ignore"}]
    assert a["stretches"] == [[9.0, 41.0], [59.0, 61.0]] == stretches(rows)
    assert a["run"] == "r1" and a["checked"] is True
    # the answers score the roll finder's own rows: everything checked is found
    s = score_stretches(a, rows)
    assert s["counts"]["found"] == 3 and s["counts"]["missed"] == 0


# ---------- the roll finder window ----------
def _dialog(overrides, saved, stray=False):
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    lines = [("d", "Make an attack roll."), ("p", "That's a 13."), ("d", "That hits."),
             ("p", "2d6 plus 3."), ("p", "Eleven damage.")]
    if stray:
        lines.append(("q", "You rolled a 12, man."))   # someone else's number, folded under the attack
    lines += [("d", "Give me a Stealth check."), ("p", "I got 15."), ("d", "Roll a Dexterity save."), ("p", "Nine.")]
    segs = _segs(lines, step=8.0 if not stray else 6.0)
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segs, dm={"d"}), "segments": segs, "taken": []},
        who=lambda sid: {"d": "Pat", "p": "Robin"}.get(sid, sid), role=lambda sid: "DM" if sid == "d" else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == "d" else ("Mira", None, ""),
        sheet_for=lambda c: (None, ""), people=lambda: ["Mira"], speakers=lambda: [("d", "Pat"), ("p", "Robin")],
        overrides=lambda: dict(overrides),
        set_override=lambda k, f, v: overrides.__setitem__((k, f), v) if v else overrides.pop((k, f), None),
        save_log=lambda rows: None, save_answers=lambda a: saved.append(a), run_id="run1",
        apply_texts=lambda *a, **k: 0, play=None, pause=None, go_to=None, edit_players=None)
    return RollFinderDialog(ctx, lambda s: f"00:{int(s) // 60:02d}:{int(s) % 60:02d}")


def _top(d):
    return [x for x in d.shown if x["key"] not in d._parent]


def _main(d, head):
    """v2.61: an attack is a folder; its roll is the row the folder names."""
    return next(x for x in d.all_rows if x["key"] == head.get("main_key", head["key"]))


def test_ticking_checked_keeps_what_the_row_shows_and_ticks_the_closed_rows_under_it(app):
    overrides, saved = {}, []
    d = _dialog(overrides, saved)
    head = _top(d)[0]
    assert head.get("attack") and d._children.get(head["key"])   # v2.61: an attack's folder, its roll and damage in it
    assert "0 of" in d.progress.text()
    d.table.setCurrentCell(d.shown.index(head), 0)
    d._key_checked()
    head = next(x for x in d.all_rows if x["key"] == head["key"])
    assert head["checked"] and all(y["checked"] for y in d._children[head["key"]])
    attack = _main(d, head)
    assert attack["check"][0] == "attack"
    # the guesses became your choices: a later change to how rolls are found cannot change them
    assert overrides[(attack["key"], "outcome")] == "pass" and overrides[(attack["key"], "adv")] == "-"
    assert overrides[(attack["key"], "check")] == "Attack roll"
    assert attack["player"] == "Robin"   # Who kept as the speaker gives it: the player stays on the row
    assert "1 of" in d.progress.text()
    assert saved and saved[-1]["run"] == "run1" and [r["kind"] for r in saved[-1]["rolls"]] == ["attack", "damage"]
    assert saved[-1]["rolls"][1]["total"] == 11
    d.close()


def test_keys_set_pass_fail_tick_and_move_on(app):
    overrides, saved = {}, []
    d = _dialog(overrides, saved)
    top = _top(d)
    stealth = next(x for x in top if x["check"] == ("skill", "Stealth"))
    d.table.setCurrentCell(d.shown.index(stealth), 0)
    d._key_outcome("fail")
    # v2.57: a check is a folder; P / F on it sets the roll inside it, and the folder and its rows are ticked
    roll = stealth.get("main_key", stealth["key"])
    assert overrides[(roll, "outcome")] == "fail" and overrides[(stealth["key"], "checked")] == "1"
    assert overrides[(roll, "checked")] == "1"
    _i, now = d._current()
    assert now["start"] > stealth["start"]   # moved to the next row
    d._next_to_check()
    _i, nxt = d._current()
    assert not nxt["checked"]
    d.show_filter.setCurrentIndex(d.show_filter.findData("tocheck"))
    assert all(not x["checked"] for x in d.shown)
    assert not any(x["key"] == stealth["key"] for x in d.shown)
    d.close()


def test_unticking_keeps_your_choices_and_updates_the_answers(app):
    overrides, saved = {}, []
    d = _dialog(overrides, saved)
    head = _top(d)[0]
    d.table.setCurrentCell(d.shown.index(head), 0)
    d._key_checked()
    first = _main(d, head)
    d._set_checked([first], False)
    assert (first["key"], "checked") not in overrides and overrides[(first["key"], "outcome")] == "pass"
    assert [r["kind"] for r in saved[-1]["rolls"]] == ["damage"]   # the damage row under it is still ticked
    d.close()


# ---------- windows ----------
def test_a_window_opened_from_another_is_not_kept_in_front_of_it(app):
    from app.window_state import separate
    owner = QDialog(); owner.show()
    child = QDialog(owner)
    separate(child); child.show(); QApplication.processEvents()
    assert child.windowHandle().transientParent() is None
    assert child.parent() is owner   # still closes with it and can read it
    plain = QDialog(owner); plain.show(); QApplication.processEvents()
    assert plain.windowHandle().transientParent() is not None   # what it was before
    for w in (plain, child, owner):
        w.close()


def test_go_to_line_focuses_that_line_so_clicking_back_stays_there(app, tmp_path):
    import app.transcript_editor as te
    segs = [{"start": i * 2.0, "end": i * 2.0 + 1.5, "text": f"line {i}", "speaker_id": "SPEAKER_00"} for i in range(400)]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": "{}",
           "metadata_json": "{}", "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    ed = te.TranscriptEditor(run, backup_dir=str(tmp_path)); ed.resize(1200, 800); ed.show(); QApplication.processEvents()
    ed._go_to_row(5, focus=True); QApplication.processEvents()
    ed._go_to_row(300, focus=True); QApplication.processEvents()
    assert ed.table.currentRow() == 300
    assert ed.focusWidget() is ed.table.cellWidget(300, 3)   # the editor's remembered focus is the new line
    top, bottom = ed.table.rowAt(0), ed.table.rowAt(ed.table.viewport().height() - 1)
    assert top <= 300 <= bottom
    ed._discard_unsaved = True; ed.reject()


# ---------- speaker re-check report ----------
def test_recheck_report_lists_only_voice_groups_that_still_have_lines():
    from app.speaker_recheck import recheck_segments, summarise_report
    segs = [{"start": 0, "end": 10, "speaker_id": "SPEAKER_00", "speaker_confirmed": True, "text": "a"},
            {"start": 10, "end": 40, "speaker_id": "SPEAKER_01", "speaker_confirmed": True, "text": "b"},
            {"start": 40, "end": 70, "speaker_id": "", "speaker_confirmed": False, "text": "c"}]
    turns = [{"start": 0, "end": 10, "speaker_id": "A"},
             {"start": 10, "end": 40, "speaker_id": "B"},
             {"start": 40, "end": 70, "speaker_id": "C"},
             {"start": 70, "end": 95, "speaker_id": "D"}]   # heard, but no line there: no line will carry D's label
    smap = {"SPEAKER_00": {"role": "DM", "player": "Pat"}}
    _new, _upd, report = recheck_segments(segs, turns, smap)
    text = summarise_report(report, smap)
    still = text.split("Still unidentified")[1] if "Still unidentified" in text else ""
    c_label = next(c["speaker_id"] for c in report["clusters"] if c["cluster"] == "C")
    assert f"{c_label} · 0:30 of speech · 1 line(s) in the editor" in still
    d = next(c for c in report["clusters"] if c["cluster"] == "D")
    assert d["method"] == "new" and d["speaker_id"] not in still.split("other voice group")[0]
    assert f"1 other voice group(s) the speaker identification heard ({d['speaker_id']} 0:25) have no lines left" in text
    # a report saved before v2.54 (no line counts) is shown as before
    old = dict(report); old.pop("lines_by_speaker")
    assert "line(s) in the editor" not in summarise_report(old, smap)


def test_another_number_folded_under_an_attack_is_not_ticked_with_it_but_shown(app):
    overrides, saved = {}, []
    d = _dialog(overrides, saved, stray=True)
    attack = _top(d)[0]   # v2.61: the attack's folder
    kids = d._children.get(attack["key"]) or []
    stray = [y for y in kids if y["kind"] == "roll" and y["key"] != attack.get("main_key")]
    assert stray, [(y["kind"], (y["result"] or {}).get("text")) for y in kids]
    d.table.setCurrentCell(d.shown.index(attack), 0)
    d._key_checked()
    by_key = {x["key"]: x for x in d.all_rows}
    assert by_key[attack["key"]]["checked"]
    assert all(by_key[y["key"]]["checked"] for y in kids if y["kind"] == "damage")
    assert not by_key[stray[0]["key"]]["checked"]
    assert attack["key"] in d._expanded   # opened, so the row left to check shows
    i = d.shown.index(next(x for x in d.shown if x["key"] == stray[0]["key"]))
    assert not d.table.isRowHidden(i)
    assert [r["kind"] for r in saved[-1]["rolls"]] == ["attack", "damage"]
    d.close()


def test_real_key_presses_in_the_table_and_typing_in_a_list_is_not_a_key(app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    overrides, saved = {}, []
    d = _dialog(overrides, saved)
    d.show(); d.activateWindow(); d.table.setFocus(); QApplication.processEvents()
    d.table.setCurrentCell(0, 0); QApplication.processEvents()
    QTest.keyClick(d.table, Qt.Key_C); QApplication.processEvents()
    assert d.progress.text().startswith("✓ 1 of")
    QTest.keyClick(d.table, Qt.Key_F); QApplication.processEvents()
    assert "fail" in {v for (k, f), v in overrides.items() if f == "outcome"}
    d._expand_all(True)   # v2.61: attacks are folders too
    row = next(i for i, x in enumerate(d.shown) if x["type"] == "roll" and not d.table.isRowHidden(i))
    d.table.setCurrentCell(row, 0); QApplication.processEvents()
    who = d.table.cellWidget(row, 3)   # Who: an editable list (v2.57: a folder's own line has none)
    who.setFocus(); QApplication.processEvents()
    before = d.progress.text()
    QTest.keyClicks(who.lineEdit(), "cpf"); QApplication.processEvents()
    assert who.currentText().endswith("cpf") and d.progress.text() == before
    d.close()
