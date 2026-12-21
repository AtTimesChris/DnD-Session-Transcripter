"""tools/test_marks.py: the user's marks written into the documents. Only tagged checkbox lines change, words and notes stay."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import test_marks as t

DOC = ("# T\r\n- [ ] Open it %%t 1%%\r\n- [ ] Two ids %%t 1 2%%\r\n    - my own note\r\n- [x] - ❌ was broken %%t 3%%\r\n"
       "- [ ] auto only %%t 4%%\r\n- [~] ~**N5** old style %%t 4%%\r\n- [ ] nothing yet %%t 5%%\r\n- [ ] no tag\r\n")
YOURS = {"1": {"result": "pass", "note": "fits"}, "2": {"result": "fail", "note": "crashed on save"}, "3": {"result": "pass", "note": ""}}
CLAUDE = {"4": {"result": "partly", "note": "no test for the empty list"}}


def test_marks_are_written_and_notes_kept():
    out = t.mark_text(DOC, YOURS, CLAUDE).split("\r\n")
    assert out[1] == "- [x] Open it %%t 1%%"
    assert out[2:5] == ["- [x] - ❌ Two ids %%t 1 2%%", "    - my own note", "    - crashed on save"]
    assert out[5] == "- [x] was broken %%t 3%%"
    assert out[6:8] == ["- [~] 🤖 ~ auto only %%t 4%%", "    - 🤖 no test for the empty list"]
    assert out[8] == "- [~] 🤖 ~ **N5** old style %%t 4%%"
    assert out[10:12] == ["- [ ] nothing yet %%t 5%%", "- [ ] no tag"]


def test_running_twice_changes_nothing_more():
    once = t.mark_text(DOC, YOURS, CLAUDE)
    assert t.mark_text(once, YOURS, CLAUDE) == once


def test_yours_win_and_a_missing_one_makes_it_partly():
    out = t.mark_text(DOC, {"1": {"result": "note", "note": "bigger font"}}, {"1": {"result": "ok"}, "2": {"result": "ok"}}).split("\r\n")
    assert out[1:3] == ["- [x] ✍️ Open it %%t 1%%", "    - bigger font"]
    assert out[3] == "- [~] ~ Two ids %%t 1 2%%"


def test_claude_only():
    out = t.mark_text("- [ ] A %%t 1 2%%\n", {}, {"1": {"result": "ok"}, "2": {"result": "idea", "note": "could sort"}})
    assert out == "- [~] 🤖 ✍️ A %%t 1 2%%\n    - 🤖 could sort\n"
    assert t.mark_text("- [ ] A %%t 1 2%%\n", {}, {"1": {"result": "ok"}}).startswith("- [~] 🤖 ~ A")
    assert t.mark_text("- [ ] A %%t 1%%\n", {"1": {"result": "skip"}}, {"1": {"result": "ok"}}) == "- [ ] A %%t 1%%\n"
    assert t.mark_text("12. [x] (0.17.0) B %%t 1%%\n", {}, {"1": {"result": "ok"}}) == "12. [~] 🤖 ✅ (0.17.0) B %%t 1%%\n"


def test_a_mark_typed_by_hand_is_never_replaced_by_claudes():
    for line in ("- [x] by hand %%t 4%%", "- [x] - ❌ by hand %%t 4%%", "- [x] ✍️ by hand %%t 4%%", "- [~] ~ by hand %%t 4%%"):
        assert t.mark_text(line + "\n", {}, CLAUDE) == line + "\n"

def test_a_placeholder_in_a_note_is_wrapped_in_backticks():
    """Obsidian hides a bare <word> as an HTML tag: a note's <device> becomes `<device>`; code and a second run stay as they are."""
    auto = {"1": {"result": "ok", "note": "Log said <device> and `<keep>`"}}
    out = t.mark_text("- [ ] A %%t 1%%\n", {}, auto)
    assert "Log said `<device>` and `<keep>`" in out
    assert t.mark_text(out, {}, auto) == out
