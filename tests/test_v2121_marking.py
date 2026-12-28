"""v2.121: marking every roll of a session: a tick only ticks, keys go where they are meant, a row can be the DM's, rows are heard in one go, a second reading
offers what has no row. Made-up names and lines."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox

from app import roll_walk as W
from app import second_reading as S
from app.pick_dialog import PickDialog
from app.roll_eval import stretches
from app.roll_finder import DM_CHOICES, check_choices, check_from_label, contributions, find_damage_taken, find_rolls
from app.roll_finder_dialog import C_CHECK, C_DONE, C_OUT, C_TIME, C_WHO, RollContext, RollFinderDialog

PEOPLE = {"d": ("Dana", "DM", ""), "r": ("Robin", "Player", "Mira"), "s": ("Sam", "Player", "Tov"), "k": ("Kim", "Player", "Vex")}
LINES = [(10, "d", "Robin, give me a Perception check."), (22, "r", "Fourteen."), (60, "d", "Mira, you take 13 points of fire damage."), (90, "d", "Everyone, make a Dexterity save."),
         (94, "r", "Eight."), (96, "s", "Seventeen."), (130, "d", "Sam, roll me a Stealth check."), (133, "s", "15 plus 3."), (134, "s", "And it's a 21."), (400, "k", "I attack the wolf. 12 plus 5 to hit."),
         (403, "d", "That hits."), (406, "k", "Seven damage."), (430, "d", "Kim, are we still rolling a Medicine check?"), (900, "d", "Roll initiative."), (903, "r", "Sixteen.")]


@pytest.fixture
def make(monkeypatch):
    app = QApplication.instance() or QApplication([])
    from app import roll_finder_dialog as R
    monkeypatch.setattr(R.QMessageBox, "question", staticmethod(lambda *a, **k: R.QMessageBox.Yes))
    made = []

    def build(lines=LINES, reading=None, choices=None):
        segs = [{"_edit_id": f"e{n}", "start": float(t), "end": t + 1.5, "speaker_id": who, "text": text, "speaker_confirmed": True} for n, (t, who, text) in enumerate(lines)]
        saved, played, at = dict(choices or {}), [], [None]
        who, role = (lambda s: PEOPLE.get(s, ("",))[0]), (lambda s: PEOPLE.get(s, ("", ""))[1])

        def put(key, field, value):
            saved.pop((key, field), None) if value == "" else saved.__setitem__((key, field), value)

        def play(a, b):
            played.append(("play", a, b)); at[0] = b

        def data():
            taken = find_damage_taken(segs, ["Mira", "Tov", "Vex"])
            for t in taken:
                t["target_guess"] = t["target"]
            return {"events": find_rolls(segs, people={"Robin": "Mira", "Sam": "Tov", "Kim": "Vex", "Mira": "Mira"}, dm={"d"}), "segments": segs, "taken": taken}
        ctx = RollContext(data=data, who=who, role=role, lookup=lambda s: (PEOPLE.get(s, ("", "", ""))[2], None, "DM" if role(s) == "DM" else ""), sheet_for=lambda c: (None, ""),
                          people=lambda: ["Mira", "Tov", "Vex"], speakers=lambda: [(s, p[0]) for s, p in PEOPLE.items()], overrides=lambda: dict(saved), set_override=put, save_log=lambda rows: None,
                          play=play, pause=lambda: False, go_to=None, position=lambda: at[0], play_on=lambda b: (played.append(("on", b)), at.__setitem__(0, b)), second_reading=lambda: reading)
        d = RollFinderDialog(ctx, lambda t: f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}.000")
        d.saved, d.played = saved, played; d.show(); d.activateWindow(); app.processEvents(); made.append(d)
        return d
    yield build
    for d in made:
        d.close(); d.deleteLater()
    app.processEvents()


def figures(d):
    out = {}
    for r in d.log_rows():
        for w, k, n in contributions(r):
            out[(w, k)] = out.get((w, k), 0) + n
    return out


def go(d, test):
    i = next(i for i, x in enumerate(d.shown) if not d.table.isRowHidden(i) and test(x)); d.table.setFocus(); d.table.setCurrentCell(i, C_TIME); QApplication.processEvents(); return i


def key(k):
    QTest.keyClick(QApplication.focusWidget(), k); QApplication.processEvents()


def test_ticking_everything_as_shown_changes_no_figure(make):
    d = make(); before = figures(d); go(d, lambda x: True)
    for _ in range(40):
        key(Qt.Key_C)
    rolls = [x for x in d.all_rows if x["type"] in ("roll", "taken")]
    assert rolls and all(x["checked"] for x in rolls)            # folders in folders too
    assert figures(d) == before
    d._rebuild(); assert figures(d) == before and " 0 of" not in d.progress.text()
    rows = [x for x in d.all_rows if x["type"] in ("roll", "taken")]; d._set_checked(rows, False); assert figures(d) == before


def test_progress_counts_what_is_inside_a_folder(make):
    d = make(); top = [x for x in d.all_rows if x["key"] not in d._parent and d._left_in(x)]
    assert top; d._set_checked([top[0]], True)
    done = int(d.progress.text().split("✓ ")[1].split(" of")[0]); assert done == 0


def test_the_list_keeps_the_place_and_the_keys_after_a_choice_in_the_pane(make):
    d = make(); i = go(d, lambda x: x["type"] == "roll" and x["kind"] == "roll" and x["start"] > 300 or x.get("main_key") and x["start"] > 300); at = d.shown[i]["key"]
    box = next(b for b in d._detail_edit.findChildren(QComboBox) if b.findText("Fail") >= 0 or b.findText("Miss") >= 0)
    box.setFocus(); QApplication.processEvents(); n = box.findText("Fail"); box.setCurrentIndex(n); box.activated.emit(n); QTest.qWait(20)
    assert d._current()[1]["key"] == at and not isinstance(QApplication.focusWidget(), QComboBox)
    names = {v for (_k, f), v in d.saved.items() if f == "who"}; key(Qt.Key_J); assert {v for (_k, f), v in d.saved.items() if f == "who"} == names


def test_a_letter_in_the_who_box_is_not_kept_and_capitals_are_put_right(make):
    d = make(); i = go(d, lambda x: x["type"] == "roll" or x.get("main_key")); x = d.shown[i]; x = next((y for y in d.all_rows if y["key"] == x.get("main_key")), x)
    d._expand_all(True); i = next(i for i, y in enumerate(d.shown) if y["key"] == x["key"]); box = d.table.cellWidget(i, C_WHO)
    box.lineEdit().setText("Tov"[:1]); assert (x["key"], "who") not in d.saved        # only typed, not finished
    box.setEditText("tov"); box.lineEdit().editingFinished.emit(); assert d.saved[(x["key"], "who")] == "Tov"
    saved = dict(d.saved); box.lineEdit().editingFinished.emit(); assert d.saved == saved


def test_who_and_what_kind_by_key(make, monkeypatch):
    d = make(); go(d, lambda x: x["start"] > 890 and x["type"] == "roll" or x["start"] > 890 and x.get("main_key"))
    row = lambda: next(y for y in d.all_rows if y["type"] == "roll" and y["start"] > 895 and y.get("result"))
    key(Qt.Key_2); assert row()["character"] == "Tov" and "4 Dana" in d.details.text()
    import app.pick_dialog as P
    monkeypatch.setattr(P, "pick", lambda title, names, now, parent: next(iter(W.matches(names, "perc"))))
    key(Qt.Key_W); assert row()["check"] == ("skill", "Perception")
    n = len(d.saved); key(Qt.Key_9); assert len(d.saved) == n                    # nobody there


def test_a_review_key_never_writes_over_a_line(make):
    d = make(); go(d, lambda x: x["start"] < 100); t = d.ctx_table; at = t.model().index(0, 2); words = t.item(0, 2).text()
    QTest.mouseClick(t.viewport(), Qt.LeftButton, Qt.NoModifier, t.visualRect(at).center()); key(Qt.Key_C)
    assert not d._edits and d.ctx_table.item(0, 2) is not None and words != "c" and any(f == "checked" for _k, f in d.saved)


def test_a_row_made_the_dms_and_back(make):
    lines = [(10, "d", "Robin, give me an Acrobatics check."), (13, "r", "Twelve."), (30, "d", "I swing at you, 17 plus 7."), (60, "d", "Sam, roll to attack."), (62, "s", "9 plus 4 to hit."), (66, "s", "Four damage.")]
    d = make(lines); x = next(y for y in d.all_rows if y["type"] == "roll" and y.get("result") and (y["result"].get("total") == 24)); k = x["key"]
    d._set_field(k, "check", "DM attack"); d._set_who(k, "Tov"); d._set_choice(k, "outcome", "pass"); d._rebuild(); r = next(r for r in d.log_rows() if r["key"] == k)
    assert r["kind"] == "dm_attack" and ("Tov", "hit_by_dm", 1) in contributions(r)
    dmg = next(y for y in d.all_rows if y["type"] == "roll" and y["kind"] == "damage"); d._set_field(dmg["key"], "check", "Damage taken"); d._set_who(dmg["key"], "Mira"); d._rebuild()
    r = next(r for r in d.log_rows() if r["key"] == dmg["key"]); assert contributions(r) == [("Mira", "damage_taken", 4)]
    d._set_field(k, "check", "Attack roll"); r = next(r for r in d.log_rows() if r["key"] == k); assert r["kind"] == "roll" and r["check_kind"] == "attack"
    assert {l for l, _c in DM_CHOICES}.isdisjoint(l for l, _c in check_choices()) and check_from_label("DM attack") == ("dm_attack", None)


def test_initiative_has_no_pass_and_a_tick_makes_no_roll(make):
    d = make(); assert all(not x["outcome"] for x in d.all_rows if x["type"] == "roll" and x["check"][0] == "initiative")
    ask = {"kind": "roll", "character": "Mira", "check_kind": "skill", "checked": True, "outcome": "", "total": None}
    assert contributions(ask) == [("Mira", "no_number", 1)] and ("Mira", "rolls", 1) in contributions(dict(ask, outcome="pass", outcome_source="you"))


def test_rows_play_by_themselves_and_run_on(make):
    d = make(); d.along.setChecked(True); d.played.clear(); go(d, lambda x: True); assert not d.played                      # a click plays nothing
    key(Qt.Key_J); assert d.played[-1][0] == "play"; key(Qt.Key_J); assert d.played[-1][0] == "on"
    while d._current()[1]["start"] < 300:
        key(Qt.Key_J)
    assert d.played[-1][0] == "play"                                                                                       # more than two minutes on: starts at its own ask
    d.along.setChecked(False); n = len(d.played); key(Qt.Key_K); assert len(d.played) == n


def test_what_is_played():
    row = {"type": "roll", "start": 30.0, "end": 31.0, "event": {"start": 12.0}}
    assert W.span(row) == (12.0, 31.0) and W.span(dict(row, event={"start": -60.0})) == (30.0, 31.0) and W.span(row, [{"start": 5, "end": 50}]) == (5.0, 50.0)
    assert W.next_span(40, 50) == (40, 53, False) and W.next_span(40, 50, 20) == (20, 53, True) and W.next_span(300, 310, 20) == (300, 313, False)
    assert W.next_span(12, 31, 25, 30) == (25, 34, True) and W.next_span(12, 31, 33, 30) == (12, 34, False)     # its ask was heard already; its number was not


def test_typing_finds_a_name():
    names = W.in_order(["Acrobatics check", "Attack roll", "WIS save", "DM attack", "Perception check", "Passive Perception"])
    assert names[:2] == ["Attack roll", "DM attack"] and W.matches(names, "dm") == ["DM attack"] and W.matches(names, "perc")[0] == "Perception check" and W.matches(names, "wis s") == ["WIS save"]
    QApplication.instance() or QApplication([]); p = PickDialog("Kind", names); p.box.setText("wis"); QTest.keyClick(p.box, Qt.Key_Return); assert p.picked == "WIS save"


def test_nothing_is_known_between_rows_far_apart():
    rows = [{"start": t, "checked": True} for t in (10, 60, 400, 410)]; assert stretches(rows) == [[9.0, 61.0], [399.0, 411.0]]


def roll(t, kind="attack", total=None, **more):
    return dict({"t": t, "edit_id": "", "who": "Vex", "kind": kind, "total": total, "sure": True}, **more)


def row(t, total=None, kind="roll", check=("attack", None)):
    return {"type": "roll", "start": t, "kind": kind, "check": check, "result": {"total": total}}


def test_a_second_reading_offers_only_what_has_no_row():
    assert [r["total"] for r in S.without_a_row([roll(10, total=15), roll(11, total=9)], [row(10, 15)])] == [9]             # one row stands for one roll
    assert S.without_a_row([roll(10, total=15)], [row(25, 15)]) == [] and S.without_a_row([roll(10, "dm_damage", 6)], [{"type": "taken", "start": 11, "taken": {"amount": 6}}]) == []
    assert S.without_a_row([roll(10, "healing", 11)], [row(10.5, 11)]) == [] and S.without_a_row([roll(10, "npc", 11), roll(20, "other", 3)], []) == []
    assert S.label(roll(1, "save", skill="Wisdom")) == "WIS save" and S.label(roll(1, "skill", skill="Stealth")) == "Stealth check" and S.label(roll(1, "dm_attack")) == "DM attack"


def test_the_second_reading_in_possible_rolls(make):
    reading = {"rolls": [roll(134.0, "skill", 21, skill="Stealth", who="Tov"), roll(430.0, "dm_attack", 19, who="?", why="swings"), roll(400.0, total=17)]}
    d = make(reading=reading); got = [c for c in d._possible_list() if c.get("second")]; assert 430.0 in [c["start"] for c in got] and 400.0 not in [c["start"] for c in got]
    c = next(c for c in got if c["start"] == 430.0); assert c["probably"] == "DM attack" and c["who"] == "" and c["edit_id"] == "e12"
    seen = []; d._add_roll = lambda seg, guess=None, **k: seen.append(guess); d._accept_possible(c); assert seen[0]["total"] == 19 and "who" not in seen[0]
    win = d._possible_rolls(); starts = [x["start"] for x in win.items]; assert starts == sorted(starts); win.close()
    d._dismiss_possible(c); assert c["key"] not in [x["key"] for x in d._possible_list()]
