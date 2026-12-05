"""v2.62: lines that repeat an overlapping line, whose turn it is, Who from the bonus said, Who to the line's speaker,
Next unsure, marking a roll from the editor. Made-up names only."""
import pytest

from app.context_clues import turn_at, turn_handoffs
from app.run_import import overlapping_repeats

DM = "s0"


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def seg(t, sid, text, end=None, i=None, reviewed=False):
    return {"start": float(t), "end": float(end if end is not None else t + 2.0), "speaker_id": sid, "text": text,
            "_edit_id": i or f"e{t}-{sid}", "speaker_confirmed": reviewed}


SHEETS = {"Mira": {"skills": {"Stealth": {"bonus": 7}}}, "Tov": {"skills": {"Stealth": {"bonus": 2}}}}


def _dialog(segs, overrides=None):
    from app.roll_finder import find_rolls, find_damage_taken
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    overrides = {} if overrides is None else overrides
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segs, dm={DM}), "segments": segs, "taken": find_damage_taken(segs, ["Mira"])},
        who=lambda sid: {"s0": "Pat", "s1": "Robin", "s2": "Sam", "s9": "Speaker 09"}.get(sid, sid),
        role=lambda sid: "DM" if sid == DM else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == DM else ({"s1": "Mira", "s2": "Tov"}.get(sid, ""), SHEETS.get({"s1": "Mira", "s2": "Tov"}.get(sid, "")), ""),
        sheet_for=lambda c: (SHEETS.get(c), ""), people=lambda: ["Mira", "Tov"], targets=lambda: ["Grik the Goblin"],
        speakers=lambda: [("s0", "Pat"), ("s1", "Robin"), ("s2", "Sam"), ("s9", "Speaker 09")],
        overrides=lambda: dict(overrides),
        set_override=lambda k, f, v: overrides.__setitem__((k, f), v) if v else overrides.pop((k, f), None),
        save_log=lambda rows: None, apply_texts=lambda *a, **k: 0, play=None, pause=None, go_to=None, edit_players=None)
    return RollFinderDialog(ctx, lambda s: f"00:{int(s) // 60:02d}:{int(s) % 60:02d}")


def test_overlapping_lines_that_repeat_each_other():
    segs = [seg(10, "s9", "Six.", end=10.6), seg(10.2, "s1", "6", end=11.0),
            seg(20, DM, "Back to the top of the order and the goblin swings. That's a miss.", end=40),
            seg(21, DM, "Back to the top of the order", end=24), seg(30, DM, "That's a miss.", end=32),
            seg(50, "s1", "Hello there", end=52), seg(51, "s2", "Something else entirely", end=53)]
    pairs = {(segs[i]["_edit_id"], segs[j]["_edit_id"]) for i, j in overlapping_repeats(segs)}
    assert (segs[0]["_edit_id"], segs[1]["_edit_id"]) in pairs          # "Six." and "6" (number words count as numbers)
    assert (segs[2]["_edit_id"], segs[3]["_edit_id"]) in pairs and (segs[2]["_edit_id"], segs[4]["_edit_id"]) in pairs
    assert not any(segs[5]["_edit_id"] in p for p in pairs)             # overlapping talk with other words is not a repeat


def test_a_number_on_a_repeated_line_is_counted_once(app):
    segs = [seg(10, DM, "Make a stealth check."), seg(14, "s1", "That's a 15.", end=16, reviewed=True),
            seg(14.1, "s9", "That's a 15.", end=15.8)]
    d = _dialog(segs)
    rows = [x for x in d.all_rows if x["type"] == "roll" and (x.get("result") or {}).get("total") == 15]
    assert len(rows) == 2 and sum(1 for x in rows if x.get("repeat")) == 1
    dup = next(x for x in rows if x.get("repeat"))
    assert dup["edit_id"] == segs[2]["_edit_id"] and "counted once" in dup["odd"]
    d.close()


def test_whose_turn_from_the_dms_hand_offs():
    segs = [seg(10, DM, "Okay Robin, you're up."), seg(50, DM, "Back round to Mira then."), seg(90, DM, "Sam, what do you do?"),
            seg(95, DM, "It goes back to normal.")]
    h = turn_handoffs(segs, {DM}, {"Robin": "Mira", "Mira": "Mira", "Sam": "Tov"})
    assert [(t, who) for t, who, _l in h] == [(10.0, "Mira"), (50.0, "Mira"), (90.0, "Tov")]
    assert turn_at(h, 100)[0] == "Tov" and turn_at(h, 400)[0] == ""   # too long after any hand-off: not known


def test_an_attack_on_someone_elses_turn_is_flagged(app):
    segs = [seg(10, DM, "Robin, you're up."), seg(14, "s2", "I attack the goblin."), seg(16, "s2", "That's 17 to hit.")]
    d = _dialog(segs)
    atk = next(x for x in d.all_rows if x["type"] == "roll" and x["kind"] == "roll")
    assert atk["character"] == "Tov" and any("Mira's turn" in f for f in atk["flags"])
    d.close()


def test_a_bonus_that_fits_only_another_sheet_is_flagged(app):
    segs = [seg(10, DM, "Make a stealth check."), seg(14, "s2", "12 plus 7.")]
    d = _dialog(segs)
    row = next(x for x in d.all_rows if x["type"] == "roll" and x["kind"] == "roll")
    assert row["character"] == "Tov" and any("+7 fits Mira's sheet" in f for f in row["flags"])
    d.close()


def test_who_set_offers_the_lines_speaker_for_apply(app):
    segs = [seg(10, DM, "Make a stealth check."), seg(14, "s2", "12 plus 7.")]
    d = _dialog(segs)
    row = next(x for x in d.all_rows if x["type"] == "roll" and x["kind"] == "roll")
    d._set_who(row["key"], "Mira")
    assert d._speaker_edits.get(segs[1]["_edit_id"]) == "s1" and d.apply_btn.isEnabled()   # waits for Apply
    d.close()


def test_next_unsure_goes_to_the_flagged_row(app):
    segs = [seg(10, DM, "Make a stealth check."), seg(14, "s1", "I got 18."), seg(40, DM, "Make a stealth check."),
            seg(44, "s2", "12 plus 7.")]
    d = _dialog(segs)
    d.table.setCurrentCell(0, 0)
    d._next_unsure()
    _i, x = d._current()
    assert x["type"] == "roll" and x.get("flags")
    d.close()


def test_mark_a_roll_at_a_line_from_the_editor(app, monkeypatch):
    from PySide6.QtWidgets import QDialog
    import app.roll_finder_dialog as rfd
    segs = [seg(10, DM, "Make a stealth check."), seg(14, "s1", "I got 18."), seg(60, "s2", "Off-mic it was a nine.")]
    ov = {}
    d = _dialog(segs, ov)

    class Fake:
        def __init__(self, *a, **k): pass
        def exec(self): return QDialog.Accepted
        def values(self): return {"check": "Perception check", "total": 9, "nat": None, "who": "Tov", "note": ""}
    monkeypatch.setattr(rfd, "AddRollDialog", Fake)
    d.add_roll_at(segs[2]["_edit_id"])
    assert any(f == "added" for (_k, f) in ov)
    _i, x = d._current()
    assert x["edit_id"] == segs[2]["_edit_id"]
    d.select_line(segs[1]["_edit_id"])
    _i, x = d._current()
    assert x["edit_id"] == segs[1]["_edit_id"]
    d.close()
