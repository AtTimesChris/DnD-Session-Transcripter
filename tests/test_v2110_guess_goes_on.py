"""v2.110: in the lists of doubtful voices a click on one of the voice's guesses goes on to the next line and plays it. Made-up people."""
import json

import pytest

from tests.test_v2106_right_next import e, show   # noqa: F401 (fixture)
from tests.test_v290_other_readings import ed   # noqa: F401 (fixture)


@pytest.fixture
def two(e):   # noqa: F811
    e.speaker_map["SPEAKER_01"] = {"role": "Player", "player": "Kim"}; e._speaker_ids_cache = None; e._populate_speakers()
    ids = [e._row_edit_id(r) for r in range(40)]; hits = {i: ["Pat", 0.5] for i in ids[20:24]}
    e.name_db.meta_set("voice_match|probe", json.dumps(hits)); e.name_db.meta_set("voice_second|probe", json.dumps({i: ["Kim", 0.4] for i in hits})); e._voice_cache = None
    e._render_segments(); return e


def test_the_second_guess_gives_ticks_goes_on_and_plays(two):
    assert show(two, "voice") == [20, 21, 22, 23]
    two.table.setCurrentCell(20, 3); two._ensure_row(20); two.app.processEvents(); assert len(two._voice_guesses()) == 2
    two.take_voice_guess(1); assert two._row_speaker(20) == "SPEAKER_01" and two._row_reviewed(20) and two.table.currentRow() == 21 and two.played == [21]
    two.take_voice_guess(0); assert two._row_speaker(21) == "SPEAKER_00" and two._row_reviewed(21) and two.table.currentRow() == 22
    two.undo(); assert not two._row_reviewed(21) and two._row_reviewed(20)   # one step back


def test_in_other_lists_it_stays_on_the_line(two):
    show(two, "all"); two.table.setCurrentCell(20, 3); two._ensure_row(20); two.app.processEvents()
    two.take_voice_guess(1); assert two._row_speaker(20) == "SPEAKER_01" and two.table.currentRow() == 20 and two.played == []


def test_enter_never_takes_a_guess(two):
    assert not any(b.autoDefault() for b in two.voice_guess_btns)
