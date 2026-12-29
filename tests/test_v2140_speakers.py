"""v2.140: who says it and two people in one stretch in Missed speech; Tidy times shows that it listens, gives one answer for one piece of speech, and calls
nothing Clear that runs over somebody else (made-up data)."""
import pytest

from app import line_times as lt, listen_again as la, missed_speech as ms
from tests.test_v2911_review import app, db   # noqa: F401 (fixtures)
from tests.test_v2137_times import editor, line   # noqa: F401 (fixture)
from tests.test_v2138_around import A, B, tidy, was   # noqa: F401 (fixture)


def h(start, end, text, group="", **k):
    return dict(start=float(start), end=float(end), text=text, group=group, words=[], **k)


# ---- Tidy times
def test_never_clear_over_somebody_else():
    a, b = line("a", 10, 12, "He has my lantern."), line("b", 13, 15, "Yes, that is right.", B)
    turns = [(10, 12, A), (12, 12.9, B), (13, 15, B)]
    r, = lt.rows([a, b], was(a, end=12.95), turns=turns); assert r["into"] and not r["clear"]                # speech of another that no line has
    r, = lt.rows([a, b], was(a, end=13.5), turns=[(10, 13.5, A)]); assert r["into"] and not r["clear"]       # the next line
    r, = lt.rows([a, b], was(a, end=12.9), turns=[(10, 12.9, A)]); assert r["clear"] and not r["into"]
    r, = lt.rows([a, b], was(b, start=11), turns=[(10, 12, A), (13, 15, B)]); assert r["into"]               # earlier, over the line before


def test_one_answer_for_one_piece_of_speech():
    said = [{"_edit_id": "a", "start": 10, "end": 12, "text": "He has my lantern."}]
    piece = lambda a, b, t: {"copy_only": True, "segments": [{"start": a, "end": b, "text": t}]}
    short, long = piece(12.2, 14, "But not, like, the silence that I've heard, no?"), piece(11.7, 14, "he has my I'm not like the silence that I really know ah yes")
    for order in ((short, long), (long, short)):
        assert len(la.compare(order, said, 10, 14)["new"]) == 1
    more = piece(12.2, 19, "Take the rope with you and then go down the well slowly until you see the light")
    got = la.compare([piece(12.2, 13, "Take the rope with"), more], said, 10, 19)["new"]; assert [x["text"] for x in got] == [more["segments"][0]["text"]]   # nothing that was said is lost
    assert len(la.compare([piece(12.2, 13, "Take the rope with"), piece(13.2, 14, "Where is the ladder")], said, 10, 19)["new"]) == 2


def test_it_shows_that_it_listens_and_keeps_the_answer(tidy, monkeypatch):
    ed, w = tidy; monkeypatch.setattr(w.desk, "listen", lambda a, b: None); state = {"state": "on", "text": "Listening"}; monkeypatch.setattr(w.desk, "listening", lambda: state)
    w.listen(); b = w.around_btns["listen"]
    assert b.text().startswith("Listening…") and not b.isEnabled() and w.offers.isVisibleTo(w) and w.offers_box.count() == 1
    w.table.setCurrentCell(1, 0); w._listened(); assert w.poll.isActive() and b.text().startswith("Listening…")
    state = {"state": "done", "result": {"lines": [{"id": "e0", "now": ["one way", "another way"]}], "new": []}}
    w._listened(); assert "go back to it" in w.note.text() and b.text() == "Listen for missing words" and w.offers_box.count() == 0
    w.table.setCurrentCell(0, 0); assert w.offers.isVisibleTo(w) and w.offers_box.count() == 2                  # it is there when you come back
    w.table.setCurrentCell(1, 0); assert w.offers.isHidden(); w.close()


# ---- Missed speech, without a window
def test_who_and_under():
    x = h(1, 2, "over there", A); assert ms.speaker_of(x) == A and ms.speaker_of(dict(x, voice=[B, 0.7])) == B and ms.speaker_of(dict(x, voice=[B, 0.7], who="S2")) == "S2"
    assert ms.new_lines([dict(x, who=B)], {A, B})[0]["speaker_id"] == B and ms.new_lines([dict(x, who="gone")], {A})[0]["speaker_id"] == ""
    assert ms.under(x, [line("a", 0, 5, who=A), line("b", 1.8, 3, who=B)]) == [A]


def test_splitting_a_stretch():
    x = dict(h(10, 14, "Go north. No, that is south.", A), beside="x", words=[{"word": w, "start": 10 + n * .6, "end": 10.5 + n * .6} for n, w in enumerate("Go north. No, that is south.".split())])
    assert ms.halves(x["text"]) == ("Go north.", "No, that is south.") and ms.halves("one two three") == ("one two", "three")
    a, b = ms.split_parts(x, [("Go north.", A), ("No, that is south.", B)])
    assert (a["start"], a["end"], b["start"], b["end"]) == (10, 11.2, 11.2, 14) and (a["who"], b["who"]) == (A, B) and "beside" not in a
    a, b = ms.split_parts(x, [("Go north.", A), ("No, that is south.", B)], together=True); assert (a["start"], a["end"]) == (b["start"], b["end"]) == (10, 14)
    assert [y["text"] for y in ms.still_missing([a, b], [line("a", 10, 14, "Go north.")])] == ["No, that is south."]   # the other one stays on the list


# ---- the window and the editor
@pytest.fixture
def missed(editor):
    ed = editor; first = ed._speaker_ids()[0]; ed.speaker_map = {first: {"player": "Zorbo"}, "SPEAKER_77": {"player": "Quill"}}; ed._speaker_ids_cache = None
    d = ed._show_missed([h(0.2, 1.8, "over the hill", A), h(50, 52, "Go north. No, south.", A), h(60, 61, "a red door", "")]); yield ed, d; d.close()


def pick(d, r, sid):
    box = d.table.cellWidget(r, 1); box.setCurrentIndex(box.findData(sid)); box.activated.emit(box.currentIndex())


def test_the_speaker_of_a_line(missed):
    ed, d = missed; first = ed._read_rows()[0]; ids = ed._speaker_ids(); other = next(s for s in ids if s != first["speaker_id"]); box = d.table.cellWidget(0, 1)
    assert box.count() == len(ids) + 1 and d.table.cellWidget(2, 1).itemText(0) == "Who says it?"
    d.voices({d.voice_key(d.heard[0]): (first["speaker_id"], 0.72)}); box = d.table.cellWidget(0, 1); assert box.itemText(0).startswith("⚠ ") and "72% by voice" in box.itemText(0)
    pick(d, 0, other); assert not box.itemText(0).startswith("⚠") and ed._missed_kept()[0]["who"] == other     # kept when the window closes
    d.voices({d.voice_key(d.heard[0]): (first["speaker_id"], 0.99)}); assert d.table.cellWidget(0, 1).currentData() == other   # yours stays
    d.table.selectRow(0); d._add_selected(); assert next(s for s in ed._read_rows() if s["text"] == "over the hill")["speaker_id"] == other


def test_add_and_match_leaves_yours_alone(missed, monkeypatch):
    ed, d = missed; ids = ed._speaker_ids(); asked = []
    monkeypatch.setattr(ed, "_voices_busy", lambda: ""); monkeypatch.setattr(ed, "_voice_learning", lambda c: {"own": [], "others": [], "roles": {}})
    monkeypatch.setattr("app.line_voice.can_learn", lambda *a: True); monkeypatch.setattr(ed, "_start_voices", lambda t, lines, *a: asked.append(lines))
    pick(d, 0, ids[1]); d._add(d.add_match); rows = {s["text"]: s for s in ed._read_rows()}
    assert rows["over the hill"]["speaker_id"] == ids[1] and rows["over the hill"]["_edit_id"] not in asked[0] and len(asked[0]) == 2
    assert ed._matching_new["whole"] == 3 and rows["over the hill"]["speaker_confirmed"] is False


def test_all_chosen_needs_no_voices(missed, monkeypatch):
    ed, d = missed; monkeypatch.setattr(ed, "_start_voices", lambda *a: pytest.fail("not needed")); told = []; monkeypatch.setattr(ed, "_notify", lambda t, *a, **k: told.append(t))
    for r in range(3):
        pick(d, r, ed._speaker_ids()[0])
    d._add(d.add_match); assert "3 line(s) added" in told[-1] and "3 kept the speaker you chose" in told[-1]


def test_who_says_it_asks_only_for_the_rest(missed, monkeypatch):
    ed, d = missed; first = ed._read_rows()[0]["speaker_id"]; asked = []; before = ed._read_rows()
    monkeypatch.setattr(ed, "_voices_busy", lambda: ""); monkeypatch.setattr(ed, "_voice_learning", lambda c: {"own": [], "others": [], "roles": {}})
    monkeypatch.setattr("app.line_voice.can_learn", lambda *a: True); monkeypatch.setattr(ed, "_start_voices", lambda t, lines, *a: asked.append(lines))
    pick(d, 1, first); d._who_says(); assert len(asked[0]) == 2 and d.voice_key(d.heard[1]) not in asked[0]
    monkeypatch.setattr("app.line_voice.speaker_for", lambda who, *a: ({"zorbo": first}, {}))
    ed._who_says_finished({"new": {}, "found": {d.voice_key(d.heard[2]): ("Zorbo", 0.95)}, "seconds": 1})
    assert d.heard[2]["voice"] == [first, 0.95] and "95% by voice" in d.table.cellWidget(2, 1).itemText(0) and ed._read_rows() == before


def test_the_split_window(missed):
    from app.review_windows import SplitSpeakersDialog
    ed, d = missed; ids = ed._speaker_ids(); s = SplitSpeakersDialog(d.heard[1], d.people(), str, None, d)
    assert [w.text() for w in s.words] == ["Go north.", "No, south."] and s.who[0].currentData() == ids[0] and s.who[1].currentData() == ""
    assert s.parts()[1]["group"] == "" and s.parts()[0]["end"] == s.parts()[1]["start"]
    s.who[1].setCurrentIndex(2); s.together.setChecked(True); d.split_row(1, s.parts())
    assert d.table.rowCount() == 4 and [x["who"] for x in d.heard[1:3]] == [ids[0], ids[1]] and d.table.cellWidget(2, 1).currentData() == ids[1]
    s.words[1].clear(); assert not s.ok.isEnabled()


def test_the_marks_of_the_editor_work_here_too(missed, monkeypatch):
    ed, d = missed; ids = ed._speaker_ids(); told = []; monkeypatch.setattr(ed, "_notify", lambda t, *a, **k: told.append(t))
    d.table.item(1, 2).setText("{Zorbo} Go north. | {Quill} No, south."); d.table.selectRow(1); d._add_selected()
    rows = {s["text"]: s["speaker_id"] for s in ed._read_rows()}; assert rows["Go north."] == ids[0] and rows["No, south."] == ids[1] and d.table.rowCount() == 2
    d.table.item(1, 2).setText("{Nobody} a red door"); d.table.selectRow(1); d._add_selected(); assert d.table.rowCount() == 2 and "Nobody" in told[-1]   # it stays on the list


def test_no_words_are_drawn_under_the_speaker_list(missed):
    from PySide6.QtWidgets import QStyleOptionViewItem
    _ed, d = missed; at = d.table.model().index(0, 1); o = QStyleOptionViewItem(); d.table.itemDelegateForIndex(at).initStyleOption(o, at)
    assert d.table.item(0, 1).text() and o.text == ""   # they showed through the list in the dark theme
