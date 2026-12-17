"""v2.82 (A1): the transcription score against the edited, Reviewed lines. Made-up lines."""
import sqlite3

from app.transcript_eval import align, fixes_right, open_read_only, rate, score, words_of


def line(start, end, text, reviewed=True, sid="S1"):
    return {"start": start, "end": end, "text": text, "speaker_confirmed": reviewed, "speaker_id": sid}


def test_words_are_compared_without_case_punctuation_and_number_spelling():
    assert words_of("Twenty-three, OK?") == words_of("23 okay")
    assert words_of("I'm... um, SIXTEEN!") == ["im", "16"]
    assert words_of("twenty ten") == ["20", "10"]


def test_align_finds_the_fewest_changes():
    assert align(["a", "b", "c"], ["a", "x", "c", "d"]) == [(0, 0), (1, 1), (2, 2), (None, 3)]
    assert align([], ["a"]) == [(None, 0)] and align(["a"], []) == [(0, None)]


def test_wrong_missed_and_extra_words():
    final = [line(0, 2, "I cast ray of frost"), line(5, 6, "that is fifteen")]
    heard = [line(0, 2, "I cast row of frost"), line(5, 6, "that is uh fifty please")]
    r = score(final, heard, names=["Ray of Frost"])
    assert r["all"] == {"words": 8, "wrong": 2, "missed": 0, "extra": 1}
    assert r["kinds"]["numbers"] == {"words": 1, "wrong": 1, "missed": 0, "extra": 0}
    assert r["pairs"][("row", "ray")] == 1 and round(rate(r["all"]), 1) == 37.5
    assert r["lines"] == {"right": 0, "all": 2}


def test_only_reviewed_lines_count():
    final = [line(0, 1, "hello there"), line(3, 4, "not looked at yet", reviewed=False)]
    r = score(final, [line(0, 1, "hello there"), line(3, 4, "something else was written")])
    assert r["all"] == {"words": 2, "wrong": 0, "missed": 0, "extra": 0}


def test_split_and_retimed_lines_are_not_mistakes():
    heard = [line(0, 10, "who goes first I think it is me no it is not")]
    final = [line(0, 3, "Who goes first?"), line(3.5, 6, "I think it is me.", sid="S2"), line(6.2, 10, "No, it is not!")]
    r = score(final, heard, speaker=lambda s: s["speaker_id"])
    assert rate(r["all"]) == 0 and r["speakers"]["S2"]["words"] == 5


def test_a_long_session_is_cut_into_pieces_and_still_counts_every_word():
    final = [line(n * 5, n * 5 + 2, f"line number {n} is here") for n in range(400)]
    heard = [dict(s) for s in final]
    heard[200] = line(1000, 1002, "line number 200 is gone")
    r = score(final, heard)
    assert r["all"] == {"words": 2000, "wrong": 1, "missed": 0, "extra": 0}
    part = score(final, heard, start=0, end=500)
    assert part["all"]["words"] == 500 and part["all"]["wrong"] == 0


def test_reading_leaves_no_files_beside_the_database(tmp_path):
    db = tmp_path / "a b.sqlite3"
    c = sqlite3.connect(db); c.execute("pragma journal_mode=wal"); c.execute("create table t(x)"); c.commit(); c.close()
    conn = open_read_only(str(db))
    assert conn.execute("select count(*) from t").fetchone()[0] == 0
    conn.close()
    assert [p.name for p in tmp_path.iterdir()] == ["a b.sqlite3"]


def test_how_many_of_your_fixes_another_version_already_has():
    final = [line(0, 2, "cast ray of frost"), line(4, 5, "nat 20")]
    edited = score(final, [line(0, 2, "cast row of frost"), line(4, 5, "that 20")])
    other = score(final, [line(0, 2, "cast ray of frosty"), line(4, 5, "that 20")])
    assert edited["not_right"] == {(0, 1), (1, 0)}
    assert fixes_right(edited, other) == (1, 2)
