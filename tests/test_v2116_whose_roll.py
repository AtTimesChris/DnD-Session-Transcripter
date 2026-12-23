"""v2.116: a number is its speaker's unless something says it is read out for somebody else. Made-up names and lines."""
import pytest

from app.roll_finder import own_number, read_out, read_results
from test_v263_manual import DM, _dialog, seg
from test_v264_usability import app   # noqa: F401  (a fixture)


def of(text, k=0):
    return dict(read_results(text)[k], text=text, start=10.0)


@pytest.mark.parametrize("text, k, own", [("I got five.", 0, True), ("I rolled a 12.", 0, True), ("Tov rolled an 11 and I rolled a 10.", 0, False), ("Tov rolled an 11 and I rolled a 10.", 1, True),
                                          ("I got 7 plus 4.", 0, True), ("Fifteen.", 0, False), ("She rolled seven.", 0, False), ("I've got a nat 20!", 0, True)])
def test_said_of_themselves(text, k, own):
    assert own_number(of(text, k)) is own


def test_read_out_needs_a_sign():
    asker = lambda text, t: [{"start": float(t), "speaker_id": "s2", "text": text}]
    assert read_out(of("She got a 15."), "s2", []) and read_out(of("You got 15."), "s2", [])
    assert read_out(of("15."), "s2", asker("Fifteen, was it?", 4)) and read_out(of("15."), "s2", asker("15!", 14))
    assert not read_out(of("15."), "s2", asker("Fourteen.", 4)) and not read_out(of("15."), "s2", asker("15.", 60)) and not read_out(of("Oh, okay. That's a 15."), "s2", [])


def who(app, *lines):   # noqa: F811
    d = _dialog([seg(*x) for x in lines]); got = [(x["sid"], (x["result"] or {}).get("total")) for x in d.all_rows if x["type"] == "roll" and x["result"]]; d.close(); return got


def test_another_players_number_after_an_ask_is_their_own(app):   # noqa: F811
    assert (("s2", 15) in who(app, (0, "s1", "Can I make a perception check?"), (4, "s2", "Oh, okay. That's a 15.")))
    assert (("s1", 15) in who(app, (0, "s1", "Can I make a perception check?"), (4, "s2", "You got a 15.")))


def test_i_rolled_is_the_speakers_whoever_asked(app):   # noqa: F811
    assert ("s2", 12) in who(app, (0, "s1", "I'll do a strength check."), (4, "s2", "I rolled a 12."))
    assert (DM, 5) in who(app, (0, "s1", "I'll do a strength check."), (4, DM, "I got five."))


def test_the_dms_own_roll_asked_back_stays_the_dms(app):   # noqa: F811
    from test_v2113_whose_number import is_dm, row
    from app.roll_finder import repeat_rows
    a, b = row("a", 10, "Robin", 10, "I rolled a 10."), row("b", 15, "Mira", 10, "You rolled a 10?"); a["result"]["said"] = "rolled a 10"
    assert repeat_rows([a, b], is_dm)[1] == {"b"}


def test_a_save_a_player_asks_for_is_the_dms_creatures(app):   # noqa: F811
    assert (DM, 9) in who(app, (0, "s1", "So the two rabbits need to make a con save."), (4, DM, "It's a nine."))
    assert ("s1", 9) in who(app, (0, "s1", "Do I make a con save?"), (4, DM, "So that's a nine."))   # their own save, read out by the DM
