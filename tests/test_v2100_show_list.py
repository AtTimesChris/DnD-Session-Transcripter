"""v2.100: the editor's Show list in groups: headings that cannot be chosen, every older choice still there."""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from app import show_list
from tests.test_v290_other_readings import ed   # noqa: F401 (fixture)

KEYS = {"all", "speaker_ids", "unassigned", "role:Guest", "role:Background", "role:Unknown", "dupes", "loops", "stacked", "check:first", "check:next", "check:rest",
        "doubt", "voice_key", "voice", "over", "talk:character", "talk:npc", "talk:narration", "talk:table", "talk:chat", "marks", "split", "short", "readings_key",
        "readings", "words", "heard"}


def test_every_choice_once_and_what_matters_first():
    keys = [k for _h, rows in show_list.GROUPS for k, _l, _t in rows]
    assert len(keys) == len(set(keys)) and set(keys) == KEYS
    assert keys[0] == "all" and keys[2:5] == ["voice_key", "readings_key", "check:first"]   # v2.136: those Reviewed for the speaker moved up, to the short list


def test_headings_are_read_not_chosen(ed):   # noqa: F811
    f = ed.speaker_filter; heads = [i for i in range(f.count()) if f.itemData(i) is None]
    names = [h for h, _r in show_list.GROUPS if h]; names.insert(show_list.SHORT - 1, show_list.MORE)
    assert [f.itemText(i) for i in heads] == names + [show_list.SPEAKERS]
    ed._show_every_choice(True)
    assert all(not f.model().item(i).flags() & (Qt.ItemIsEnabled | Qt.ItemIsSelectable) for i in heads)
    f.setCurrentIndex(0); f.setFocus(); seen = []
    for _ in range(f.count()):
        seen.append(f.currentData()); QTest.keyClick(f, Qt.Key_Down)
    assert None not in seen and KEYS <= set(seen)   # the arrow keys reach every choice and never stop on a heading


def test_speakers_stay_under_their_heading(ed):   # noqa: F811
    f = ed.speaker_filter
    for _ in range(2):
        ed._refresh_filter_speakers()
        assert f.itemText(ed._fixed_filters - 1) == show_list.SPEAKERS and [f.itemData(i) for i in range(ed._fixed_filters, f.count())] == ed._speaker_ids()
    f.setCurrentIndex(f.findData("heard")); ed._refresh_filter_speakers(); assert f.currentData() == "heard"
