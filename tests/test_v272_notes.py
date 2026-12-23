"""v2.72: fixes and additions from the v2.68 - v2.71 screen tests: the summary in tabs and not blocking, more awards,
luck from the sheet, who was healed, quotes of several lines and by kind, rows that wrap, the session note for
Obsidian. Made-up names only."""
import json

import pytest

from app.achievements import achievements, spread
from app.luck import luck_table
from app.quotes import combine_lines, extend_text, neighbour, quotes_markdown, suggest_quotes
from app.roll_finder import healing_target, session_stats
from app.session_note import build_sections, merge_note, new_note, write_session_note


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def roll(who, t, check="Attack roll", check_kind="attack", outcome="", checked=True, **more):
    r = {"kind": "roll", "key": f"k{t}", "start": float(t), "check": check, "check_kind": check_kind, "character": who,
         "player": "", "role": "", "outcome": outcome, "nat": None, "nat_dice": 1, "total": None, "damage": None,
         "vs": "", "effect": "", "checked": checked}
    r.update(more)
    return r


ROWS = ([roll("Mira", t, outcome="pass", total=12 + t) for t in range(1, 5)] + [roll("Mira", 9, outcome="fail", adv="adv", total=5), roll("Mira", 10, adv="adv", total=9)]
        + [roll("Tov", 20 + i, c, "skill", "fail") for i, c in enumerate(["Stealth check", "Arcana check", "Insight check", "Athletics check"])]
        + [roll("Tov", 30, kind="damage", check="Damage", check_kind="damage", damage=6, vs="Grik"),
           roll("Mira", 31, kind="damage", check="Damage", check_kind="damage", damage=9),
           roll("Tov", 40, kind="dm_attack", outcome="fail"), roll("Tov", 41, kind="dm_attack", outcome="fail"),
           {"kind": "taken", "key": "t1", "start": 45.0, "amount": 11, "target": "Tov", "text": "", "vs": "", "effect": "", "checked": True},
           roll("Mira", 50, kind="healing", check="Healing", check_kind="healing", total=8, vs="Tov")])


def test_more_awards_and_who_has_them():
    got = {a["award"]: a for a in achievements(ROWS, seed="s")}
    assert got["first_blood"]["who"] == ["Tov"] and got["first_blood"]["reason"] == "6 damage on Grik" and got["first_blood"]["start"] == 30.0
    assert got["streak"]["who"] == ["Mira"] and got["streak"]["reason"] == "4 passes in a row"
    assert got["busy"]["who"] == ["Mira"] and got["adv"]["reason"] == "2 rolls with advantage"
    assert got["variety"]["who"] == ["Tov"] and got["fails"]["who"] == ["Tov"] and got["fails"]["reason"] == "4 rolls failed"
    assert got["tank"]["reason"] == "11 damage taken" and got["dodger"]["reason"] == "the DM missed 2 times"
    assert "high_roll" not in got                      # 16 is not worth an award
    assert dict(spread(list(got.values())))["Tov"] >= 4
    stats = session_stats(ROWS)
    assert stats["Mira"]["healing_done"] == 8 and stats["Tov"]["healing_received"] == 8


def test_luck_counts_a_total_when_the_sheet_has_one_bonus():
    from app.roll_finder_dialog import _sheet_face
    assert _sheet_face({"kind": "d20", "total": 19, "die": None, "nat": None}, {"options": {5: "Shortsword"}}) == 14
    assert _sheet_face({"kind": "d20", "total": 19, "die": None}, {"options": {5: "a", 7: "b"}}) is None      # two bonuses: not known
    assert _sheet_face({"kind": "d20", "total": 19, "die": 14}, {"options": {5: "a"}}) is None                 # the face was said
    assert _sheet_face({"kind": "d20", "total": 30}, {"options": {5: "a"}}) is None and _sheet_face(None, None) is None
    rows = [roll("Mira", t, die=None, die_sheet=f) for t, f in enumerate([4, 9, 15])] + [roll("Mira", 9, die=18)]
    e = luck_table(rows)[0]
    assert (e["rolls"], e["said"], e["worked_out"]) == (4, 1, 3)
    assert luck_table(rows, from_sheet=False)[0]["rolls"] == 1


def seg(t, sid, text, i, reviewed=True):
    return {"start": float(t), "end": float(t + 2), "speaker_id": sid, "text": text, "_edit_id": i, "speaker_confirmed": reviewed}


def test_who_was_healed_is_guessed_from_the_lines_around():
    people = {"mira": "Mira", "robin": "Mira", "tov": "Tov", "sam": "Tov", "brakk": "Brakk", "al": "Brakk"}
    char = lambda sid: {"s1": "Mira", "s2": "Tov", "s3": "Brakk"}.get(sid, "")
    down = [seg(10, "dm", "You're back, Sam.", "a"), seg(20, "s3", "I'm going to give you ten points of HP.", "b")]
    assert healing_target(down, 20.0, "Brakk", people, char) == ("Tov", "named as down or back up nearby")
    said = [seg(10, "s1", "Tov gets his hit dice plus four for healing.", "a"), seg(18, "s2", "You just heal me back to full.", "b"),
            seg(20, "s1", "So I heal for twelve.", "c")]
    assert healing_target(said, 20.0, "Mira", people, char)[0] == "Tov"
    assert healing_target([seg(5, "s1", "I heal myself for six.", "a")], 5.0, "Mira", people, char) == ("Mira", "said of themself")
    assert healing_target([seg(5, "s1", "I heal Brakk for six.", "a")], 5.0, "Mira", people, char) == ("Brakk", "named on the line")
    assert healing_target([seg(5, "s1", "I heal for six.", "a")], 5.0, "Mira", people, char) == ("", "")


LINES = [seg(10, "s1", "I want to lick the door of Castle Grimm.", "a"), seg(13, "s2", "Ha ha ha!", "b"),
         seg(40, "s2", "Did you get my text about pizza tonight?", "c"), seg(43, "s1", "Ha ha.", "d"),
         seg(60, "dm", "You see the tower of Castle Grimm rise before you.", "e"), seg(63, "s1", "Wow.", "f"),
         seg(80, "s1", "We should go around the back.", "g")]


def test_quote_suggestions_have_kinds_and_table_talk_goes_last():
    got = suggest_quotes(LINES, names=["Castle Grimm"], dm=["dm"])
    by = {q["edit_id"]: q for q in got}
    assert got[0]["edit_id"] == "a" and {"funny", "campaign", "character"} <= set(by["a"]["tags"])
    assert by["c"]["table_talk"] and got[-1]["edit_id"] == "c"               # about the game night: last
    assert "campaign" in by["e"]["tags"] and "names Castle Grimm" in by["e"]["why"]   # the DM in character, one reaction
    assert "g" not in by                                                     # nothing speaks for it
    plain = {q["edit_id"]: q for q in suggest_quotes(LINES, dm=["dm"])}              # without the campaign's names
    assert "campaign" not in plain["e"]["tags"] and plain["e"]["score"] < by["e"]["score"]


def test_several_lines_are_one_quote():
    who = lambda sid: {"s1": "Robin", "s2": "Sam"}.get(sid, "")
    q = combine_lines([LINES[1], LINES[0]], who)
    assert q["text"] == "Robin: I want to lick the door of Castle Grimm.\nSam: Ha ha ha!" and q["speaker_name"] == "Robin, Sam"
    assert (q["edit_id"], q["start"], q["end"], q["speaker_id"]) == ("a", 10.0, 15.0, "")
    one = combine_lines([LINES[0]], who)
    assert one["text"] == "I want to lick the door of Castle Grimm." and one["speaker_id"] == "s1" and one["speaker_name"] == "Robin"
    assert neighbour(LINES, 13.0, 15.0, before=True)["_edit_id"] == "a" and neighbour(LINES, 10.0, 12.0, before=False)["_edit_id"] == "b"
    assert neighbour(LINES, 10.0, 12.0, before=True) is None
    longer = extend_text(one["text"], "Robin", LINES[1], who, before=False)
    assert longer == "Robin: I want to lick the door of Castle Grimm.\nSam: Ha ha ha!"
    text = quotes_markdown([{"start": 10, "speaker_name": "Robin, Sam", "text": longer, "note": "at the gate"}])
    assert "> Robin: I want to lick the door of Castle Grimm.\n> Sam: Ha ha ha!\n> — 0:00:10 · at the gate" in text


def test_quotes_window_keeps_several_together_and_adds_a_line(app, tmp_path):
    from app.database import Database
    from app.quotes_window import QuotesDialog
    db = Database(str(tmp_path / "w.sqlite3"))
    who = lambda sid: {"s1": "Robin", "s2": "Sam", "dm": "Pat"}.get(sid, sid)
    win = QuotesDialog(db, "rec1", "run1", lambda: LINES, who, session="Session 1", names=["Castle Grimm"], dm=["dm"])
    assert win.sug.item(0, 2).text().startswith("I want to lick") and "shown of" in win.sug_box.title()
    win.order.setCurrentIndex(win.order.findData("time"))
    assert [s["edit_id"] for s in win.items] == sorted([s["edit_id"] for s in win.items], key="abcdefg".index)
    win.table_talk.setCurrentIndex(win.table_talk.findData("hide"))
    assert "c" not in [s["edit_id"] for s in win.items]
    win.kind.setCurrentIndex(win.kind.findData("campaign"))
    assert {s["edit_id"] for s in win.items} == {"a", "e"}
    win.sug.selectAll(); win.keep_current()
    kept = db.quotes("rec1")
    assert len(kept) == 1 and kept[0]["text"].count("\n") == 1 and kept[0]["speaker_name"] == "Robin, Pat"
    win.kind.setCurrentIndex(0)
    assert "e" not in [s["edit_id"] for s in win.items]          # part of that quote now
    win.kept.selectRow(0); win.extend_current(False)
    assert db.quotes("rec1")[0]["text"].endswith("Robin: Wow.") and db.quotes("rec1")[0]["end"] == 65.0
    win.copy_selected()
    from PySide6.QtWidgets import QApplication
    assert QApplication.clipboard().text().startswith("> Robin: I want to lick")
    win.restore_dismissed(); win.close()


def test_rows_of_buttons_wrap_when_narrow(app):
    from PySide6.QtWidgets import QPushButton, QSlider, QWidget
    from PySide6.QtCore import Qt
    from app.flow_layout import FlowLayout
    box = QWidget(); lay = FlowLayout(box, spacing=4)
    buttons = [QPushButton(f"Button {i}") for i in range(6)]
    for b in buttons:
        b.setFixedSize(100, 24); lay.addWidget(b)
    slider = QSlider(Qt.Horizontal); slider.setMinimumWidth(60); lay.addWidget(slider, 1)
    assert lay.minimumSize().width() == 100 and lay.sizeHint().width() > 600
    one, three = lay.heightForWidth(2000), lay.heightForWidth(320)
    assert one == 24 and three > 2 * 24
    box.resize(1000, 40); box.show(); app.processEvents()
    assert slider.geometry().right() >= 990 and buttons[5].y() == buttons[0].y()       # one line; the slider takes the rest
    box.resize(320, 200); app.processEvents()
    assert buttons[3].y() > buttons[0].y()
    extra = QPushButton("first"); lay.insertWidget(0, extra); lay.addSpacing(8); lay.addStretch()
    assert lay.itemAt(0).widget() is extra and lay.count() == 9
    box.close()


def test_summary_is_tabs_and_does_not_block(app):
    from app.roll_finder_dialog import SessionSummaryDialog
    d = SessionSummaryDialog(session_stats(ROWS), None, rows=ROWS, fmt_time=lambda s: f"00:00:{int(s):02d}")
    titles = [d.tabs.tabText(i) for i in range(d.tabs.count())]
    assert titles[0] == "Stats" and any(t.startswith("Achievements (") for t in titles) and any(t.startswith("Luck (") for t in titles)
    assert any(t.startswith("Combat (") for t in titles)
    n = len(d.awards)
    some = [dict(r, checked=False) if r["start"] < 20 else r for r in ROWS]
    d2 = SessionSummaryDialog(session_stats(some), None, rows=some, fmt_time=lambda s: f"{s:.0f}")
    d2.unticked.setChecked(False); few = len(d2.awards)
    d2.unticked.setChecked(True)
    assert len(d2.awards) == n > few and "every counted row" in d2.awards_head.text()
    d2.unticked.setChecked(False)

    class Owner:
        pass
    owner = Owner()
    assert d.open_beside(owner, "_summary_win") is d and owner._summary_win is d and not d.isModal() and d.isVisible()
    d.close(); d2.close()


def test_session_note_keeps_what_you_wrote(tmp_path):
    smap = {"S0": {"player": "Pat", "role": "DM"}, "S1": {"player": "Robin", "character": "Mira", "role": "Player"},
            "S2": {"player": "Sam", "character": "Tov", "role": "Guest"}}
    quotes = [{"start": 10, "speaker_name": "Robin", "text": "I lick the door.", "note": "at the gate"}]
    sections = build_sections("Session 1", smap, quotes, ROWS, "Session 1 - transcript")
    assert sections["party"].split("\n") == ["- DM: Pat", "- [[Mira]] (Robin)", "- [[Tov]] (Sam) (guest)"]
    assert "> “I lick the door.”" in sections["quotes"] and "Robin, 0:00:10 · at the gate" in sections["quotes"]
    assert "(First damage of the session): Tov, 6 damage on Grik (0:00:30)" in sections["achievements"]
    assert "| Mira |" in sections["rolls"] and "Healing received" in sections["rolls"]
    assert "Tov dealt 6 damage to Grik" in sections["combat"] and sections["links"] == "Full transcript: [[Session 1 - transcript]]"
    path, status = write_session_note(tmp_path / "Sessions" / "Session 1.md", "Session 1", "The Campaign", "2026-01-15", sections)
    text = path.read_text(encoding="utf-8")
    assert status == "created" and text.startswith("---\ntype: session-note") and "played_on: 2026-01-15" in text
    assert text.index("## Recap") < text.index("## Quotes") < text.index("## My notes")
    mine = text.replace("_Write what happened here. This part is never changed by an export._", "We reached the castle.") + "Buy rope.\n"
    mine = mine.replace("%% sk:begin luck %%", "").replace("%% sk:end luck %%", "My own luck notes.")   # that part is mine now
    path.write_text(mine, encoding="utf-8")
    again = build_sections("Session 1", smap, quotes + [{"start": 99, "speaker_name": "Sam", "text": "Not the rope!", "note": ""}], ROWS, "Session 1 - transcript")
    path, status = write_session_note(path, "Session 1", "The Campaign", "2026-01-15", again)
    text = path.read_text(encoding="utf-8")
    assert status == "updated" and "Not the rope!" in text and "We reached the castle." in text and text.rstrip().endswith("Buy rope.")
    assert "My own luck notes." in text and "sk:begin luck" not in text
    assert write_session_note(path, "Session 1", "The Campaign", "2026-01-15", again)[1] == "unchanged"
    merged, replaced, added = merge_note("# Old note\n\n## My notes\n\nMine.\n", {"quotes": "Q"})
    assert added == ["quotes"] and merged.index("## Quotes") < merged.index("## My notes") and merged.endswith("Mine.\n")
    empty = build_sections("S", {}, [], [])
    assert "No quotes kept yet" in empty["quotes"] and "roll finder once" in empty["achievements"]
    assert new_note("S", "C", "", empty).count("%% sk:begin") == 13   # v2.83: What happened; v2.75: "To remember"; v2.77: Characters, Events, Quests; v2.82: From last time
