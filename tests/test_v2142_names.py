"""v2.142: lists in cells, the Session summary by itself, the kind Said, and new names that belong to a name there is (made-up data)."""
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QTableWidget, QTableWidgetItem

from app import points_text as pt
from app import session_points as sp
from tests.test_v2122_phone import app, phone, pump, window   # noqa: F401 (fixtures)
from tests.test_v2141_without_editor import finder, main   # noqa: F401


def point(start, kind, text): return {"start": start, "end": start, "kind": kind, "who": "", "text": text, "state": "suggested"}


# ---- lists in cells
def test_the_words_of_a_cell_do_not_show_through_its_list(app):   # noqa: F811
    from app.people_window import PersonDelegate
    from app.points_window import _ListDelegate
    t = QTableWidget(1, 1); t.setItem(0, 0, QTableWidgetItem("Zorbo")); t.show()
    for d in (_ListDelegate(lambda: ["Quill"], False, t), _ListDelegate(lambda: ["Quill"], True, t), PersonDelegate(lambda r: [], t)):
        box = d.createEditor(t.viewport(), None, t.model().index(0, 0)); assert isinstance(box, QComboBox)
        assert box.autoFillBackground() and box.palette().color(box.backgroundRole()).alpha() == 255


# ---- Said, and kinds of names
def test_said_is_a_kind():
    points, bad = pt.parse_points("0:01:00 | Said | Zorbo | Zorbo swears to come back.\n0:02:00 | promise | Quill | Quill promises gold.\n0:03:00 | Learned | Quill | Quill hears of a mill.")
    assert not bad and [p["kind"] for p in points] == ["Said", "Said", "Learned"] and "Said is for" in pt.instructions()


def test_a_game_is_guessed():
    found = {n: k for n, _c, k, _p in sp.new_names([point(1, "Did", "A second game, Mad Tom, uses 2d6."), point(2, "Met", "The party meets Quillon at the bar.")], [])}
    assert found == {"Mad Tom": "Game", "Quillon": "NPC"}


# ---- Same as
def test_the_plan():
    rows = [("Zorbo", "NPC", "Zorbo Quickfoot", False), ("Mad Tom", "Game", "", False), ("Zorboo", "NPC", "Zorbo", True), ("Quil", "NPC", "Quillon", True)]
    add, link = sp.name_plan(rows, ["Quillon"])
    assert add == [("Zorbo Quickfoot", "NPC"), ("Mad Tom", "Game")]
    assert link == [("Zorbo", "Zorbo Quickfoot", False), ("Zorboo", "Zorbo Quickfoot", True), ("Quil", "Quillon", True)]
    assert sp.name_plan([("A", "NPC", "B", False), ("B", "Item", "A", False)]) == ([("A", "NPC"), ("B", "Item")], [])   # each other: both stay
    assert sp.name_plan([("Tom", "NPC", "Bram", False), ("Bram", "Item", "", False)])[0] == [("Bram", "Item")]          # its own row says what it is


def test_longer_forms_heard():
    segs = [{"text": "Zorbo Quickfoot is here. And Zorbo Then said"}, {"text": "it is Zorbo Quickfoot, Zorbo Player"}]
    assert sp.fuller_names("Zorbo", segs)[0] == "Zorbo Quickfoot" and "Zorbo Player" not in sp.fuller_names("Zorbo", segs)


def test_linked_in_campaign_names(main):   # noqa: F811
    db, camp = main.db, main.w.current_campaign_id; entry = lambda n: next(dict(e) for e in db.campaign_dictionary_entries(camp) if e["canonical_name"] == n)
    db.add_campaign_name(camp, "Quillon Marsh"); assert db.link_campaign_name(camp, "quillon marsh", "Quill") and db.link_campaign_name(camp, "Quill", "Kwil", True)
    e = entry("Quillon Marsh"); assert (e["also_known_as"], e["aliases"]) == ("Quill", "Kwil")
    assert not db.link_campaign_name(camp, "Quillon Marsh", "QUILL") and not db.link_campaign_name(camp, "Nobody", "X")
    assert not sp.new_names([point(1, "Met", "The party meets Kwil and Quill.")], [e])   # not offered again


def test_the_window(app):   # noqa: F811
    from app.points_window import NewNamesDialog as N
    d = N([("Zorbo", 1, "NPC", point(1, "Met", "x")), ("Mad Tom", 2, "Game", point(2, "Did", "y"))], None, ["Quillon"], {"Zorbo": ["Zorbo Quickfoot"]})
    same, how = d.table.cellWidget(0, N.SAME), d.table.cellWidget(0, N.HOW)
    assert [same.itemText(i) for i in range(same.count())] == ["", "Zorbo Quickfoot", "Mad Tom", "Quillon"] and not how.isEnabled()
    assert d.chosen() == [("Mad Tom", "Game", "", False)]
    same.setCurrentText("Zorbo Quickfoot"); assert how.isEnabled() and d.chosen()[0] == ("Zorbo", "NPC", "Zorbo Quickfoot", False)   # ticks itself
    how.setCurrentIndex(1); assert d.chosen()[0][3]; same.setEditText(""); same.lineEdit().clear(); QTest.keyClicks(same.lineEdit(), "Quil"); assert d.chosen()[0][2] == "Quil"
    from shiboken6 import delete
    del same, how; delete(d)   # with its suggestions, as the program does: the clean-up at the end takes that list by itself


def test_longer_forms_from_other_sessions(main):   # noqa: F811
    from app.points_window import PointsDialog
    main.db.update_transcript_run(main.run, "Pat: We saw Zorbo Quickfoot there.", "[]", "{}")
    stand_in = type("P", (), {"db": main.db, "campaign_id": main.w.current_campaign_id, "recording_id": "another"})()
    assert PointsDialog._fuller(stand_in, ["Zorbo"], [{"text": "Zorbo Longshanks"}]) == {"Zorbo": ["Zorbo Longshanks", "Zorbo Quickfoot"]}


def test_from_campaign_names(main, monkeypatch):   # noqa: F811
    from app.campaign_dictionary import C_AKA, C_NAME, CampaignDictionaryDialog
    from app.points_window import NewNamesDialog as N
    db, camp = main.db, main.w.current_campaign_id; db.add_campaign_name(camp, "Dunmarsh Keep", "Location")
    db.change_session_points(main.rec, add=[dict(point(1, "Met", "The party meets Vexley."), state="kept"), dict(point(2, "Met", "In the morning Vexley hides."), state="kept")])
    monkeypatch.setattr(N, "exec", lambda self: (self.table.cellWidget(0, N.SAME).setCurrentText("Dunmarsh Keep"), N.Accepted)[1])
    w = CampaignDictionaryDialog(db, camp); w.names_from_points(); r = next(r for r in range(w.table.rowCount()) if w._text(r, C_NAME) == "Dunmarsh Keep")
    assert w._text(r, C_AKA) == "Vexley" and "Vexley" not in [w._text(r, C_NAME) for r in range(w.table.rowCount())]; w.reject()


# ---- the Session summary by itself
def summary(ph):
    ph.open(lambda e: e.session_summary()); pump(lambda: ph.w._open_editors and ph.w._open_editors[0]._summary_alone()); ed = ph.w._open_editors[0]
    return ed, ed._summary_alone()


def test_the_summary_alone(main):   # noqa: F811
    ed, s = summary(main); assert s.isVisible() and not ed.isVisible() and getattr(ed, "_roll_finder", None) is None
    ed.session_summary(); assert ed._summary_alone() is s                         # once
    for _ in range(4): ed._aside_check()
    assert ed in main.w._open_editors; s.close(); pump(lambda: not main.w._open_editors)


def test_a_number_of_it_opens_the_roll_finder_there(main):   # noqa: F811
    ed, s = summary(main); at = float(s.rows[-1]["start"]); s.go(at, ""); pump(lambda: getattr(ed, "_roll_finder", None)); d = ed._roll_finder
    pump(lambda: d.table.currentRow() >= 0); assert d.isVisible() and not ed.isVisible() and ed._summary_alone() is None and d.in_finder is None
    ed.session_summary(); assert d._summary_win.isVisible(); d.close(); pump(lambda: not main.w._open_editors)   # with the finder open it is the finder's


def test_no_rolls_no_summary(main, monkeypatch):   # noqa: F811
    from app import transcript_editor as te
    told = []; monkeypatch.setattr(te.TranscriptEditor, "roll_finder", lambda self, quiet=False: None); monkeypatch.setattr(te.TranscriptEditor, "_notify", lambda self, t, *a: told.append(t))
    main.open(lambda e: e.session_summary()); pump(lambda: told); assert "No checks or rolls" in told[-1]; pump(lambda: not main.w._open_editors)
