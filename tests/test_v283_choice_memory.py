"""v2.83: the Missed speech list learns from what is added and taken off."""
from PySide6.QtWidgets import QApplication

from app import choice_memory as cm
from app.review_windows import MissedSpeechDialog


def line(start, text, sure=None):
    h = {"start": start, "end": start + 1, "text": text, "group": "", "words": [], "little": True}
    return dict(h, over=True, sure=sure) if sure is not None else h


def test_it_moves_from_the_measured_share_to_yours():
    h = line(1, "I open the red door", -0.1)
    assert cm.kind(h) == "over long sure" and cm.chance(h, {}) == 0.55
    counts = cm.learn(cm.learn({}, [], [h] * 30), [h], [])
    assert counts == {"over long sure": [1, 30]} and cm.chance(h, counts) < 0.2
    assert cm.chance(line(1, "I open the red door"), counts) == 0.67      # another kind: as before
    assert cm.kind(line(1, "red door", -0.3)) == "over short"


def test_the_window_orders_and_tells():
    qt = QApplication.instance() or QApplication([])
    d = MissedSpeechDialog([line(1, "red door", -0.3), line(2, "I open the red door", -0.1), line(3, "We go up the stairs")], str, str)
    told, left = [], []
    d.judged.connect(lambda a, o: told.append((len(a), len(o)))); d.dropped.connect(lambda x: left.append([h["start"] for h in x]))
    assert [d.table.item(r, 3).text() for r in range(3)] == ["20%", "55%", "67%"]
    d.likely.setChecked(True)
    assert [h["start"] for h in d.heard] == [3, 2, 1]
    d.table.selectRow(0); d._drop()
    assert told == [(0, 1)] and left == [[1, 2]] and d.counts == {"whisper": [0, 1]}   # kept in time order
    d.likely.setChecked(False)
    assert [h["start"] for h in d.heard] == [1, 2] and qt
    d.close()
