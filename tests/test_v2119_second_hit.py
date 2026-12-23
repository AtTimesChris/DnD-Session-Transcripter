"""v2.119: a second hit in one roll counts beside the first; a corrected or added-up number replaces it. Made-up names and lines."""
import pytest

from app.roll_finder import damage_counted, read_damage

row = lambda key, t: {"key": key, "start": float(t)}
say = lambda *lines: [{"start": float(t), "text": text} for t, text in lines]


@pytest.mark.parametrize("words", ["Can I still do my off-hand dagger?", "Another 19.", "And the second attack hits too.", "The one that fails", "On the next target then"])
def test_a_second_hit_counts_too(words):
    assert damage_counted([row("a", 10), row("b", 20)], say((10, "Ten damage."), (15, words), (20, "Two."))) == {"a", "b"}


@pytest.mark.parametrize("words", ["Sorry, it's more.", "Plus three.", "Yeah, you only had to plus the first one.", "Whose turn is next?", "We're going to smite."])
def test_a_correction_or_a_sum_replaces_it(words):
    assert damage_counted([row("a", 10), row("b", 20)], say((10, "Ten damage. Another one!"), (15, words), (20, "21 damage."))) == {"b"}


def test_three_targets_and_a_correction_at_the_end():
    lines = say((10, "The first one's taken four damage."), (20, "The one that fails taking two."), (22, "And then the one that passes taking one."), (25, "Sorry, two."))
    assert damage_counted([row("a", 10), row("b", 20), row("c", 22), row("d", 25)], lines) == {"a", "b", "d"} and damage_counted([], lines) == set()


def test_an_average_is_no_damage():
    assert read_damage("Average is fourteen damage.") == [] and read_damage("The average damage is 14 damage") == [] and read_damage("Fourteen damage.")[0]["total"] == 14
