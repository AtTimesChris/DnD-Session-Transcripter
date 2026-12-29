"""v2.143: the busy window keeps other clicks away, a quiet spell does not cut a fight in two, and a fight gets a name suggested. Made-up names."""
import time

from app import fight_cast, fight_log as fl
from app.stats_more import fights
from test_v263_manual import DM, seg
from test_v264_usability import app   # noqa: F401  (a fixture)
from test_v284_fights import FIGHT, dmg, hit, row


def ini(t, who, n):
    return row(t, character=who, total=n, check_kind="initiative")


def later(t):
    """The same fight's kind of rows, from t on."""
    return [dict(r, start=r["start"] - 100 + t) for r in FIGHT]


# ---- whole fights ----
def test_a_quiet_spell_does_not_cut_a_fight_in_two():
    one = fights(FIGHT + later(620))     # 7 to 8 quiet minutes
    assert len(one) == 1 and one[0]["start"] == 95 and one[0]["damage_dealt"] == 20 and len(one[0]["parts"]) == 2


def test_a_long_break_is_another_fight():
    assert len(fights(FIGHT + later(900))) == 2


def test_new_initiative_is_another_fight_but_one_who_joins_is_not():
    assert len(fights(FIGHT + [ini(600, "Mira", 12), ini(610, "Tov", 9)] + later(620))) == 2
    assert len(fights(FIGHT + [ini(600, "Mira", 12)] + later(620))) == 1


def test_over_is_over_also_in_a_quiet_spell():
    assert len(fights(FIGHT + later(620), ends=[400])) == 2


def test_damage_of_an_unknown_roll_carries_the_fight_on():
    tail = dmg(400, 8); tail["check_kind"] = "unknown"
    assert fights(FIGHT + [tail])[0]["end"] == 405 and fights(FIGHT + [tail])[0]["damage_dealt"] == 18
    assert fights(FIGHT + [dict(tail, start=900.0)])[0]["end"] == 155     # too late: not this fight
    assert fights([tail]) == []                                            # and on its own no fight


def test_a_part_you_marked_as_a_game_stays_apart():
    rows = FIGHT + later(620)
    marks = {("fight|95", "contest"): "95.000-155.000"}
    found = fl.fight_details(rows, [], {DM}, party=["Mira", "Tov"], overrides=marks)
    assert [bool(f["contest"]) for f in found] == [True, False]


def test_a_title_given_to_a_part_stays():
    event = {"id": "e", "start": 95.0, "end": 155.0, "title": "At the mill", "note": ""}
    found = fl.fight_details(FIGHT + later(620), [], {DM}, party=["Mira", "Tov"], events=[event])
    assert [f["title"] for f in found] == ["At the mill"] and fl.heading(found[0], 1) == "At the mill"


# ---- the name suggested ----
WAYS = {"mimic": ("Mimic", False), "mimics": ("Mimic", True), "blood": ("Blood Hawk", False), "young black dragon": ("Young Black Dragon", False), "dragon": ("Young Black Dragon", False)}
PEOPLE = {"Grik": "Grik Tallow", "Grik Tallow": "Grik Tallow", "Pip": "Pip"}


def named(lines, rows=()):
    return fight_cast.title([seg(10 + 5 * i, DM, t) for i, t in enumerate(lines)], rows, 0, 500, PEOPLE, WAYS, ["Mira", "Tov"])


def test_who_is_fought_gives_the_name():
    assert named(["Grik runs.", "I stab Grik.", "I hit the dragon!", "The dragon attacks you.", "Grik is dead.", "Damage to the dragon.", "Grik falls."]) == "Grik Tallow and the dragon"


def test_a_friend_and_a_plain_word_are_no_enemy():
    assert named(["Pip helps.", "Pip attacks him.", "Pip hits it for you.", "Pip is glad."]) == ""
    assert named(["I hit him, blood everywhere.", "I hit the blood.", "Kill him, blood on it.", "More blood."]) == ""


def test_who_you_set_on_a_roll_counts_and_the_party_does_not():
    rows = [hit(20, vs="Kobold Sniper 2"), hit(30, vs="Mira"), hit(40, vs="Mira's Owl")]
    assert named(["Nothing."], rows[:2]) == "Kobold Sniper"
    assert fight_cast.title([], rows, 0, 500, {}, {}, ["Mira", "Tov"]) == "Kobold Sniper"


def test_the_suggestion_is_shown_as_one():
    f = {"title": "", "suggest": "The mimics"}
    assert fl.heading(f, 2) == "Fight 2: The mimics?" and fl.heading({"title": "", "suggest": ""}, 2) == "Fight 2"
    assert fl.heading({"title": "Mine", "suggest": "The mimics"}, 2) == "Mine"


# ---- the busy window ----
def test_the_busy_window_comes_quickly_and_stops_other_clicks(app):   # noqa: F811
    from PySide6.QtCore import QPoint, Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QProgressDialog, QPushButton
    from app.background import run_blocking_in_thread
    clicked, seen, t0 = [], [], time.time()
    b = QPushButton("Another window"); b.clicked.connect(lambda: clicked.append(1)); b.show()

    def look():
        seen.append([time.time() - t0 for w in QApplication.topLevelWidgets() if isinstance(w, QProgressDialog) and w.isVisible() and w.isModal()])
        QTest.mouseClick(b.windowHandle(), Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
    QTimer.singleShot(700, look)
    assert run_blocking_in_thread(lambda: (time.sleep(1.2), 7)[1], parent=b) == 7
    assert seen and seen[0] and not clicked
    QTest.mouseClick(b, Qt.LeftButton)
    assert clicked == [1]   # and the button works again afterwards
    b.close()


def test_quick_work_shows_no_busy_window(app):   # noqa: F811
    from app.background import run_blocking_in_thread
    t0 = time.time()
    assert run_blocking_in_thread(lambda: 3) == 3 and time.time() - t0 < 0.3
