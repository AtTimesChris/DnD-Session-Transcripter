"""v2.52: measuring the roll finder against known rolls (roll_eval), and saved choices that stay with their roll when
it is found at another time or its line's words are corrected (line keys)."""
import pytest
from PySide6.QtWidgets import QApplication

from app.roll_eval import score
from app.roll_finder import line_key, roll_key


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


# ---- roll_eval ----
def _row(t, kind="roll", check="attack", total=None, said="x", player="", character="", outcome=""):
    return {"type": "roll", "start": t, "kind": kind, "check": [check, None], "player": player, "character": character,
            "outcome": outcome, "result": {"total": total, "said": said}}


def test_roll_eval_counts_each_kind_of_mistake():
    answers = [{"t": 10.0, "who": "Sam", "kind": "attack", "total": 17, "outcome": "pass"},
               {"t": 30.0, "who": "Sam", "kind": "damage", "total": 9},
               {"t": 60.0, "who": "Jo", "kind": "initiative", "total": 12},          # missed
               {"t": 80.0, "who": "Jem", "kind": "save", "total": 14, "outcome": "fail"},
               {"t": 95.0, "who": "DM", "kind": "npc", "total": 5}]                   # NPC: listed only
    rows = [_row(10.5, total=17, character="Ash Tallow", outcome="pass"),             # right (Sam plays Ash)
            _row(12.0, total=17, said="17"),                                          # the same roll said again
            _row(4.0, kind="damage", check="damage", said="2d6"),                     # dice before the total
            _row(31.0, kind="damage", check="damage", total=9, player="Sam"),
            _row(26.0, check="unknown", total=5, said="Five plus four"),              # a damage piece read as a d20 roll
            _row(80.2, check="save", total=14, player="Sam"),                         # wrong who, no pass / fail
            _row(120.0, check="skill", said=""),                                      # an ask with no number
            _row(140.0, check="unknown", total=8, said="8 damage on average"),        # not a roll
            _row(150.0, check="unknown", total=3, outcome="ignore"),                  # you rejected it
            _row(95.5, kind="damage", check="damage", total=5)]                       # the NPC's roll
    res = score(answers, rows, 0, 200, characters={"Sam": "Ash Tallow"})
    c = res["counts"]
    assert (c["answers"], c["found"], c["missed"]) == (4, 3, 1)
    assert c["duplicate"] == 2 and c["damage piece read as a d20 roll"] == 1 and c["ask, no number said"] == 1
    assert c["not a roll"] == 1 and c["not a roll (you rejected)"] == 1 and c["NPC roll"] == 1
    assert c["wrong who"] == 1 and c["pass/fail missing"] == 1 and c["pass/fail wrong"] == 0
    assert res["by_kind"]["initiative"] == {"found": 0, "missed": 1}


# ---- line keys ----
def test_line_key_follows_the_line():
    ev = {"start": 5.0, "check": ("attack", None), "edit_id": "ask-line"}
    results = [None, {"edit_id": "a"}, {"edit_id": "a"}, {"edit_id": "b"}]
    assert [line_key(ev, results, i) for i in range(4)] == ["line:ask-line|ask", "line:a|0", "line:a|1", "line:b|0"]
    assert line_key({"start": 1.0, "check": ("save", None)}, [{"text": "no id"}], 0) is None


def _dialog(overrides, shift=0.0, text="That's a 15."):
    from app.roll_finder import find_rolls
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    lines = [("s0", "Make a dexterity saving throw."), ("s1", text)]
    segments = [{"_edit_id": f"line{i}", "start": 10.0 + shift + i * 3, "end": 12.0 + shift + i * 3, "speaker_id": s,
                 "text": t} for i, (s, t) in enumerate(lines)]
    copy = lambda old, new, field: overrides.setdefault((new, field), overrides[(old, field)])
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segments, dm={"s0"}), "segments": segments, "taken": []},
        who=lambda sid: {"s0": "Pat", "s1": "Robin"}.get(sid, sid), role=lambda sid: "DM" if sid == "s0" else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == "s0" else ("Mira", {}, ""),
        sheet_for=lambda c: ({}, ""), people=lambda: ["Mira"], speakers=lambda: [("s0", "Pat"), ("s1", "Robin")],
        overrides=lambda: dict(overrides),
        set_override=lambda k, f, v: overrides.__setitem__((k, f), v) if v else overrides.pop((k, f), None),
        copy_override=copy, save_log=lambda rows: None, apply_texts=lambda *a, **k: 0, play=None, pause=None,
        go_to=None, edit_players=None)
    return RollFinderDialog(ctx, lambda s: f"00:00:{int(s):02d}")


def _save_row(d):
    return next(x for x in d.all_rows if x["type"] == "roll" and (x.get("result") or {}).get("total") == 15)


def test_a_choice_stays_on_its_row_when_the_roll_moves_or_its_words_change(app):
    overrides = {}
    d = _dialog(overrides)
    row = _save_row(d)
    assert row["key"] == "line:line1|0"
    d._set_outcome(row["key"], "fail"); d.close()
    for shift, text in ((2.5, "That's a 15."), (0.0, "That is a 15, sorry.")):   # found later; words corrected
        d = _dialog(overrides, shift=shift, text=text)
        assert _save_row(d)["outcome"] == "fail" and _save_row(d)["manual"]
        d.close()


def test_a_choice_saved_before_v252_is_copied_to_the_new_key_and_survives_a_move(app):
    d = _dialog({})
    old = _save_row(d)["key_old"]; d.close()
    overrides = {(old, "outcome"): "pass", (old, "who"): "Mira"}
    d = _dialog(overrides)
    assert _save_row(d)["outcome"] == "pass"
    assert overrides[("line:line1|0", "outcome")] == "pass" and (old, "outcome") in overrides   # copied, old kept
    d.close()
    d = _dialog(overrides, shift=4.0)                    # the old key no longer matches; the new one does
    assert _save_row(d)["outcome"] == "pass" and roll_key(d.events[0], 0) != old
    d.close()


def test_undo_clears_the_choice_under_both_keys(app):
    d = _dialog({})
    old = _save_row(d)["key_old"]; d.close()
    overrides = {(old, "outcome"): "pass"}
    d = _dialog(overrides)
    d._set_choice(_save_row(d)["key"], "outcome", "")
    assert overrides == {}
    d.close()


def test_copy_roll_override_is_additive(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.db"))
    db.set_roll_override("run", "old", "outcome", "pass")
    db.set_roll_override("run", "new2", "outcome", "fail")
    db.copy_roll_override("run", "old", "new", "outcome")
    db.copy_roll_override("run", "old", "new2", "outcome")     # never replaces a choice already there
    got = db.roll_overrides("run")
    assert got == {("old", "outcome"): "pass", ("new", "outcome"): "pass", ("new2", "outcome"): "fail"}
    times = db.roll_override_times("run")
    assert times[("new", "outcome")] == times[("old", "outcome")]
