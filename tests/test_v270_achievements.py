"""v2.70: achievements made from the ticked roll finder rows. Made-up names only."""
import pytest

from app.achievements import TITLES, achievements, as_text, coverage, title_for


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def roll(who, t, check="Attack roll", check_kind="attack", outcome="", nat=None, checked=True, **more):
    r = {"kind": "roll", "key": f"k{t}", "start": float(t), "check": check, "check_kind": check_kind, "character": who,
         "player": "", "role": "", "outcome": outcome, "nat": nat, "nat_dice": 1, "total": None, "damage": None,
         "vs": "", "effect": "", "checked": checked}
    r.update(more)
    return r


def damage(who, t, n, vs="", checked=True, effect=""):
    return roll(who, t, check="Damage", check_kind="damage", kind="damage", damage=n, vs=vs, checked=checked, effect=effect)


ROWS = [roll("Mira", 10, outcome="pass", nat=20), roll("Mira", 20, outcome="pass"), roll("Mira", 30, outcome="pass"),
        roll("Mira", 40, outcome="fail"), damage("Mira", 21, 9, "Grik"), damage("Mira", 31, 14, "Grik", effect="killed"),
        roll("Tov", 50, outcome="fail", nat=1), roll("Tov", 60, outcome="fail", nat=1), damage("Tov", 61, 31, checked=False),
        roll("Tov", 70, "Stealth check", "skill", "pass"), roll("Tov", 80, "Stealth check", "skill", "fail"),
        roll("Tov", 90, "Stealth check", "skill", "pass"),
        roll("Tov", 100, "DEX save", "save", "pass"), roll("Tov", 110, "CON save", "save", "pass"),
        roll("Tov", 120, kind="dm_attack", outcome="pass"), roll("Tov", 130, kind="dm_attack", outcome="pass", effect="down"),
        roll("Mira", 140, kind="dm_attack", outcome="fail"),
        roll("Mira", 150, kind="healing", check="Healing", check_kind="healing", total=7),
        roll("Tov", 160, outcome="pass", nat=20, kind="ignored")]


def test_awards_from_ticked_rows_only():
    got = {a["award"]: a for a in achievements(ROWS, seed="Session 1")}
    assert got["nat20"]["who"] == ["Mira"] and got["nat20"]["reason"] == "1 natural 20"      # the ignored one is not counted
    assert got["nat1"]["who"] == ["Tov"] and got["nat1"]["reason"] == "2 natural 1s"
    assert got["big_hit"]["who"] == ["Mira"] and "14 damage in one hit on Grik" == got["big_hit"]["reason"]   # 31 is not ticked
    assert got["big_hit"]["start"] == 31.0 and got["big_hit"]["keys"] == ["k31"]
    assert got["damage"]["reason"].startswith("23 ") and got["kills"]["reason"] == "1 killing blow"
    assert got["downs"]["who"] == ["Tov"] and got["healing"]["reason"] == "7 hit points healed"
    assert got["accuracy"]["who"] == ["Mira"] and "3 of 4 attacks hit (75%)" == got["accuracy"]["reason"]
    assert got["skill"]["reason"] == "3 Stealth checks, 2 passed" and got["saves"]["reason"] == "2 saves passed"
    assert got["target"]["who"] == ["Tov"] and got["dm_hits"]["who"] == ["DM"] and got["dm_hits"]["reason"] == "2 of 3 attacks hit"
    assert "deaths" not in got
    everything = {a["award"]: a for a in achievements(ROWS, checked_only=False)}
    assert everything["big_hit"]["reason"].startswith("31 ")
    assert coverage(ROWS) == (17, 18)


def test_nothing_ticked_gives_no_awards():
    assert achievements([dict(r, checked=False) for r in ROWS]) == []
    assert achievements([{k: v for k, v in r.items() if k != "checked"} for r in ROWS]) == []    # a log saved before v2.70


def test_ties_share_an_award_and_titles_are_stable():
    rows = [roll("Mira", 1, nat=20), roll("Tov", 2, nat=20)]
    a = achievements(rows, seed="Session 2")[0]
    assert a["who"] == ["Mira", "Tov"]
    assert title_for("nat20", "Session 2") == a["title"] and a["title"] in TITLES["nat20"][1]
    assert title_for("nat20", "x", {"nat20": "Lucky Duck"}) == "Lucky Duck"
    text = as_text(achievements(ROWS, seed="s"), "Pat (DM)", lambda t: f"0:{int(t):02d}")
    assert "(Biggest hit): Mira, 14 damage in one hit on Grik (0:31)" in text and "Pat (DM), 2 of 3 attacks hit" in text


def test_summary_window_lists_the_awards(app):
    from app.roll_finder import session_stats
    from app.roll_finder_dialog import SessionSummaryDialog
    d = SessionSummaryDialog(session_stats(ROWS), None, rows=ROWS, fmt_time=lambda s: f"00:00:{int(s):02d}")
    texts = [d.awards_list.item(i).text() for i in range(d.awards_list.count())]
    assert len(d.awards) == len(texts) >= 8 and any("Biggest hit" in t and "Mira" in t for t in texts)
    d.close()
    old = [{k: v for k, v in r.items() if k != "checked"} for r in ROWS]
    d = SessionSummaryDialog(session_stats(old), None, rows=old, fmt_time=lambda s: f"{s:.0f}")
    assert not hasattr(d, "awards_list")
    d.close()


def test_luck_from_the_faces_said():
    from app.luck import d20_faces, low_run, luck_table, line
    rows = [roll("Mira", t, die=f) for t, f in enumerate([18, 19, 20, 17, 16, 19, 18, 20])]
    rows += [roll("Tov", 100 + t, die=f) for t, f in enumerate([3, 2, 5, 11, 12])]
    rows += [roll("Tov", 200, die=20, adv="adv"), roll("Tov", 201, die=1, checked=False), roll("Tov", 202, die=None),
             roll("Pat", 300, die=15, role="DM"), roll("Sam", 400, die=9)]
    table = {e["who"]: e for e in luck_table(rows)}
    assert list(table) == ["Mira", "Sam", "Tov", "DM"]                # v2.161: the DM too, last
    assert table["Mira"]["rolls"] == 8 and table["Mira"]["verdict"] == "lucky" and table["Mira"]["nat20"] == 2
    assert table["Tov"]["rolls"] == 6 and table["Tov"]["verdict"] == "as expected"    # unticked and no face: left out; v2.161: advantage counts
    assert table["Tov"]["low_run"] == (100.0, [3, 2, 5]) and table["Mira"]["low_run"] is None
    assert table["Sam"]["verdict"] == "too few rolls"
    assert "8 d20 rolls, average 18.4 (+7.9 from 10.5" in line(table["Mira"])
    assert low_run([(0, 6, "a"), (1, 2, "b"), (2, 3, "c")]) is None and len(d20_faces(rows, checked_only=False)["Tov"]) == 7
