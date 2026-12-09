"""v2.76: a number said later linked to its ask (N34), the initials list opening on the usual person, no stale-sheet
warning. Made-up names only."""
import pytest

from app.markup_split import preferred_choice
from app.roll_finder import later_numbers, snapshot_for

DM = "s0"
LATE = [(DM, "Robin, give me a Perception check."), ("s2", "I look around the room for the door."),
        (DM, "The rain keeps falling outside."), ("s1", "Sorry, I rolled a 14 for that Perception check.")]


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _row(key, start, kind="skill", total=14, who="Mira", **k):
    return dict({"type": "roll", "key": key, "start": start, "check": (kind, "Perception" if kind == "skill" else ""),
                 "result": {"total": total} if total is not None else None, "character": who}, **k)


def test_later_numbers_are_best_first_and_only_within_twenty_minutes():
    ask = _row("ask", 100.0, total=None)
    rows = [ask, _row("before", 50.0), _row("other_kind_soon", 130.0, kind="attack"),
            _row("same_kind_other_person", 140.0, who="Tov"), _row("same_kind_same_person", 400.0),
            _row("no_check_said", 200.0, kind="unknown"), _row("too_late", 100.0 + 1201),
            _row("ignored", 150.0, outcome="ignore"), _row("taken_already", 160.0)]
    keys = [y["key"] for y in later_numbers(rows, ask, taken={"taken_already"})]
    assert keys == ["no_check_said", "same_kind_same_person", "same_kind_other_person", "other_kind_soon"]


def test_link_a_later_number_answers_the_ask_and_unlink_takes_it_back(app, monkeypatch):
    import sys, os
    sys.path.insert(0, os.path.dirname(__file__))
    from test_v261_folders import _dialog
    from app import roll_finder_dialog as rfd
    ov = {}
    d = _dialog(LATE, overrides=ov, step=100.0)
    ask = next(x for x in d.all_rows if rfd.open_ask(x))
    asked = []
    def pick(_p, _t, text, labels, *_a):
        asked.append((text, labels))
        return labels[0], True
    monkeypatch.setattr(rfd.QInputDialog, "getItem", pick)
    d._link_later(ask)
    assert "asked at 00:00:10" in asked[0][0] and "14" in asked[0][1][0] and "+05:00" in asked[0][1][0]
    ask = next(x for x in d.all_rows if x["key"] == ask["key"])
    later = next(x for x in d.all_rows if x["key"] == ask["linked_to"])
    assert not rfd.open_ask(ask)
    assert "number said later, at 00:05:10" in ask["odd"] and "asked at 00:00:10" in later["odd"]
    assert ov[(later["key"], "group_under")]
    d._unlink_later(ask)
    assert rfd.open_ask(next(x for x in d.all_rows if x["key"] == ask["key"]))
    assert not any(f in ("linked", "group_under") for (_k, f) in ov)
    d.close()


def test_no_later_number_says_to_use_add_roll(app, monkeypatch):
    import sys, os
    sys.path.insert(0, os.path.dirname(__file__))
    from test_v261_folders import _dialog
    from app import roll_finder_dialog as rfd
    d = _dialog(LATE[:3], step=100.0)
    ask = next(x for x in d.all_rows if rfd.open_ask(x))
    monkeypatch.setattr(rfd.QInputDialog, "getItem", lambda *a: pytest.fail("nothing to choose from"))
    d._link_later(ask)
    d.close()


def test_initials_list_opens_on_the_last_choice_else_the_players_own_initial():
    own = {"a": {"s1"}, "j": {"s2", "s3"}}
    assert preferred_choice("a", ["s1", "s4"], {}, own) == "s1"            # the player Alex, not the character Ash
    assert preferred_choice("a", ["s1", "s4"], {"a": "s4"}, own) == "s4"   # your last choice comes first
    assert preferred_choice("j", ["s2", "s3"], {}, own) is None             # two players' own names: no guess
    assert preferred_choice("j", ["s2", "s3"], {"j": "s9"}, own) is None    # a choice of someone not in the list


def test_a_sheet_saved_after_the_session_has_no_warning():
    snap, note = snapshot_for([{"fetched_at": "2026-12-01T10:00", "summary": {}}], "2026-11-01T20:00")
    assert snap and note == "sheet from 2026-12-01 (saved after this session)" and "changed" not in note
