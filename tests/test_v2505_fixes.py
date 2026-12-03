"""v2.50.5: the roll finder's lines around a roll (no widget per line, the lines nearest the roll kept), summary
windows tall enough for their rows, two-line column titles."""
import pytest
from PySide6.QtWidgets import QApplication, QComboBox


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _segs(n, step=2.0):
    return [{"_edit_id": i, "start": i * step, "end": i * step + 1.5, "speaker_id": "s1", "text": f"line {i}"}
            for i in range(n)]


def test_context_lines_keep_the_roll_when_there_are_too_many():
    from app.roll_finder import context_lines
    segs = _segs(3000)
    roll = 4000.0                                  # line 2000
    lines, cut = context_lines(segs, roll, before=3600, end=roll + 30, cap=1000)
    assert cut and len(lines) == 1000
    ids = [s["_edit_id"] for s in lines]
    assert 2000 in ids                             # it kept the earliest 400, so the roll itself dropped off
    assert ids == sorted(ids) and ids[-1] == 2015  # every line after the roll up to the end, the rest before it
    lines, cut = context_lines(segs, roll, before=10, end=roll + 30)
    assert not cut and [s["_edit_id"] for s in lines] == list(range(1995, 2016))


def _dialog(played):
    from app.roll_finder import find_rolls
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    lines = [("s0", "Make a perception check.")] + [("s1", f"Some talk {i}.") for i in range(60)] + [("s1", "That's a 13.")]
    segments = [{"_edit_id": i, "start": 10.0 + i * 5, "end": 14.0 + i * 5, "speaker_id": s, "text": t}
                for i, (s, t) in enumerate(lines)]
    segments[-2]["start"], segments[-2]["end"] = segments[-1]["start"] - 3, segments[-1]["start"] - 1
    segments[0]["start"], segments[0]["end"] = segments[-1]["start"] - 5, segments[-1]["start"] - 4
    segments.sort(key=lambda s: s["start"])
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segments, dm={"s0"}), "segments": segments, "taken": []},
        who=lambda sid: {"s0": "Pat", "s1": "Robin"}.get(sid, sid), role=lambda sid: "DM" if sid == "s0" else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == "s0" else ("Mira", {}, ""),
        sheet_for=lambda c: ({}, ""), people=lambda: ["Mira"], speakers=lambda: [("s0", "Pat"), ("s1", "Robin")],
        overrides=lambda: {}, set_override=lambda *a: None, save_log=lambda rows: None, apply_texts=lambda *a, **k: 0,
        play=lambda a, b: played.append((a, b)), pause=None, go_to=None, edit_players=None)
    return RollFinderDialog(ctx, lambda s: f"00:{int(s) // 60:02d}:{int(s) % 60:02d}")


def test_lines_around_a_roll_have_no_widget_until_who_is_clicked(app):
    played = []
    d = _dialog(played)
    assert d.shown, "the roll was not found"
    d.table.setCurrentCell(0, 0); d._show_context(0)
    for _ in range(12):                            # "Earlier 30 s" pressed again and again
        d._extend_context(-30)
    t = d.ctx_table
    assert t.rowCount() > 40
    assert all(t.cellWidget(r, c) is None for r in range(t.rowCount()) for c in range(4))
    assert t.item(0, 1).text() in ("Pat", "Robin") and t.item(0, 3).text() == "▶"
    d._ctx_clicked(1, 1)
    combo = t.cellWidget(1, 1)
    assert isinstance(combo, QComboBox) and combo.currentData() == d.ctx_lines[1]["speaker_id"]
    combo.hidePopup()
    other = "s0" if combo.currentData() == "s1" else "s1"
    combo.setCurrentIndex(combo.findData(other))
    assert d._speaker_edits == {d.ctx_lines[1]["_edit_id"]: other} and d.apply_btn.isEnabled()
    assert t.item(1, 1).text() == {"s0": "Pat", "s1": "Robin"}[other]
    d._ctx_clicked(3, 1)                           # one list at a time
    t.cellWidget(3, 1).hidePopup()
    assert t.cellWidget(1, 1) is None and isinstance(t.cellWidget(3, 1), QComboBox)
    assert t.item(1, 1).text() == {"s0": "Pat", "s1": "Robin"}[other]   # the change is still shown
    d._ctx_clicked(2, 3)
    assert played == [(float(d.ctx_lines[2]["start"]), float(d.ctx_lines[2]["end"]))]
    d.close()


def test_summary_titles_on_two_lines_and_tall_enough(app):
    from app.roll_finder_dialog import SUMMARY_COLS, SessionSummaryDialog, summary_label
    labels = dict(SUMMARY_COLS)
    assert labels["damage_rolls_no_total"] == "Damage rolls\nwithout a total"
    assert summary_label(labels["damage_rolls_no_total"]) == "Damage rolls without a total"
    stats = {f"Hero {i}": {"rolls": i, "pass": 1} for i in range(8)}
    d = SessionSummaryDialog(stats, title="Session summary")
    d.show(); app.processEvents()
    t = d.table
    last = t.rowViewportPosition(t.rowCount() - 1) + t.rowHeight(t.rowCount() - 1)
    assert last <= t.viewport().height(), "not every row shows"
    d.close()
