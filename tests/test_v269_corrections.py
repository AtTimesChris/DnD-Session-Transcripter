"""v2.69: "What you corrected": the roll finder's corrections grouped by what the finder got wrong. Made-up names only."""
import json

import pytest

from app.corrections import by_kind, corrections, headline, report_text


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def row(key, t, who="Mira", check="Stealth check", **more):
    base = {"type": "roll", "key": key, "start": t, "check": check, "character": who, "outcome": "", "auto": "",
            "adv": "", "adv_auto": "", "event": {}, "result": {"said": f"said at {t}"}, "edit_id": f"e{t}",
            "who_auto": who, "check_auto": check}
    base.update(more)
    return base


def test_groups_by_what_was_wrong_biggest_first():
    rows = [row("a", 10, outcome="ignore", reason="table talk"),
            row("b", 20, who="Tov", who_auto="Mira"),
            row("c", 30, check_auto="Attack roll"),
            row("d", 40, auto="pass", outcome="fail", evidence="you make it"),
            row("e", 50, outcome="pass"),
            row("f", 60, adv="adv"),
            row("g", 70, event={"added_key": "added|1"}), row("g2", 71, event={"added_key": "added|1"}),
            row("h", 80, event={"added_key": "added|2"}),
            row("i", 90), {"type": "line", "key": "x", "start": 5}]
    overrides = {("a", "outcome"): "ignore", ("b", "who"): "Tov", ("c", "check"): "Stealth check", ("d", "outcome"): "fail",
                 ("e", "outcome"): "pass", ("f", "adv"): "adv", ("g", "outcome"): "pass", ("i", "who"): "Mira",
                 ("i", "checked"): "1", ("possible|12.0", "possible_dismissed"): "1"}
    added = {"added|1": {"check": "Loot", "note": "the chest"}, "added|2": {"check": "CON check"}}
    groups = corrections(rows, overrides, added, label=lambda c: str(c))
    got = {g["key"]: g["items"] for g in groups}
    assert groups[0]["key"] == "missed" and len(got["missed"]) == 2          # one per roll added, not per row of it
    assert [i["what"] for i in got["missed"]] == ["Loot", "CON check"]
    assert got["not_a_roll"][0]["note"] == "table talk"
    assert (got["who"][0]["was"], got["who"][0]["now"]) == ("Mira", "Tov") and len(got["who"]) == 1   # Who kept as guessed: not one
    assert (got["check"][0]["was"], got["check"][0]["now"]) == ("Attack roll", "Stealth check")
    assert (got["outcome_wrong"][0]["was"], got["outcome_wrong"][0]["now"]) == ("pass", "fail")
    assert got["outcome_missing"][0]["now"] == "pass" and got["adv"][0]["now"] == "advantage"
    assert got["dismissed"][0]["t"] == 12.0
    assert "9 correction(s)" in headline(groups) and "missed" in headline(groups)
    text = report_text(groups, lambda t: f"0:{int(t):02d}", "Session 1")
    assert text.startswith("# What you corrected: Session 1") and "Mira → Tov" in text and "Loot 1" in text
    assert by_kind(got["missed"]) == [("CON check", 1), ("Loot", 1)]


def test_nothing_corrected():
    assert corrections([row("a", 1)], {("a", "checked"): "1"}) == []
    assert headline([]).startswith("Nothing corrected")


def test_window_lists_the_groups(app):
    from tests.test_v263_manual import _dialog, seg, DM
    segs = [seg(10, DM, "Give me a stealth check."), seg(13, "s1", "I got a 14."), seg(16, DM, "You sneak past."),
            seg(40, DM, "They hand you the coin.", i="x")]
    added = json.dumps({"check": "Loot", "who": "Mira", "total": None, "start": 40.0, "end": 42.0, "edit_id": "x", "text": "coin",
                        "lines": {"roll": "x"}})
    d = _dialog(segs, {("added|1", "added"): added})
    first = next(x for x in d.all_rows if x["type"] == "roll" and not x["event"].get("added_key"))
    assert first["who_auto"] == "Mira" and first["check_auto"][0] in ("skill", "check")
    d._set_choice(first["key"], "who", "Tov"); d._reload()
    win = d._what_you_corrected(); app.processEvents()
    titles = [win.tree.topLevelItem(i).text(0) for i in range(win.tree.topLevelItemCount())]
    assert any(t.startswith("Rolls the finder missed") for t in titles) and any(t.startswith("Wrong Who") for t in titles)
    assert "2 correction(s)" in win.head.text()
    win.close(); d.close()


def test_healing_given_as_points_of_hp():
    from app.roll_finder import healing_said
    assert healing_said("I'm going to give you ten points of HP.") == 10          # Lay on Hands
    assert healing_said('I give him 5 hit points.') == 5 and healing_said('That restores 8 hit points') == 8
    assert healing_said('I will give Mira back 7 hp') == 7
    assert healing_said('I give myself six points of temporary HP') is None        # temporary hit points are not healing
    assert healing_said('Give me ten gold') is None and healing_said('He gave you 3 HP left') is None
