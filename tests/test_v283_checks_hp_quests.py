"""v2.83: the number a skill check waits for, hit points said, and quests, people and places from the kept points.
Made-up people, places and lines."""
import pytest
from PySide6.QtWidgets import QDialog, QInputDialog

from app import name_index as ni, quest_news as qn
from app.database import Database
from app.events import quest_points
from app.hp_said import hp_in
from app.roll_finder import alone_number, find_rolls, read_results
from test_v264_usability import app   # noqa: F401  (a fixture)


# ---- skill checks ---------------------------------------------------------------------------------------------------
def said(*lines):
    """The d20 totals of the first event. lines: (seconds, speaker, text); DM is "D"."""
    segs = [{"start": float(t), "end": float(t) + 1, "speaker_id": s, "text": x, "_edit_id": f"e{i}"} for i, (t, s, x) in enumerate(lines)]
    ev = [e for e in find_rolls(segs, dm={"D"}) if e["check"][0] in ("skill", "check", "save")]
    return [r.get("total") or r.get("nat") for r in ev[0]["results"] if r["kind"] == "d20"] if ev else None


@pytest.mark.parametrize("text, total", [
    ("Sorry, 22.", 22), ("Not very good. Seven.", 7), ("Well, wait. Fourteen?", 14), ("11. No.", 11), ("Well, that one is a 17.", 17),
    ("I'm on a 19.", 19), ("Oh, that's a good one, 21.", 21), ("Eight, that was.", 8)])
def test_a_check_that_waits_takes_the_number_standing_alone(text, total):
    assert not read_results(text), "read before: this test is about lines that were not"
    assert said((10, "D", "Give me a perception check."), (15, "A", text)) == [total]


def test_the_number_in_the_line_that_asks():
    assert said((10, "A", "Can I do a religion check? Yeah. It is, nah, 12, sorry.")) == [12]


def test_both_dice_of_an_advantage():
    assert said((10, "D", "Roll me a stealth check."), (15, "A", "Eight, that was."), (18, "A", "Nah, twenty.")) == [8, 20]


@pytest.mark.parametrize("text", ["One, two, three.", "5.5.", "What was that one, 11?", "Yeah, one.", "20 feet, sorry.", "Okay, plus 5.", "Three of them, four at most.",
                                  "Okay, 2d6."])
def test_other_numbers_are_not_the_check(text):
    assert alone_number(text) == []


def test_the_loose_reading_is_only_for_an_open_check_of_a_player():
    assert said((10, "D", "Give me a perception check."), (15, "D", "Sorry, 22.")) == []            # the DM's own number
    assert said((10, "D", "I'm gonna roll her stealth check."), (15, "A", "Five, okay.")) == []       # the DM rolls
    assert said((10, "D", "Give me a perception check."), (13, "A", "Nine."), (15, "A", "Sorry, 22.")) == [9]   # it has its number
    assert not find_rolls([{"start": 1.0, "end": 2.0, "speaker_id": "A", "text": "Sorry, 22.", "_edit_id": "a"}], dm={"D"})


def test_the_answer_to_another_question_is_not_the_roll():
    assert said((10, "D", "Give me a survival check."), (14, "A", "17."), (16, "A", "What is my proficiency?"), (18, "D", "2.")) == [17]
    assert said((10, "D", "Dex saving throw."), (12, "D", "How much health have you got?"), (15, "A", "I have got 10.")) == []
    assert said((10, "D", "Give me a survival check."), (12, "A", "What's my plus?"), (30, "A", "17.")) == [17]   # long after: the roll


@pytest.mark.parametrize("text", ["It is a 5%.", "I got one person anyway.", "You got one go down.", "That's 20 in my swimming speed."])
def test_an_amount_is_not_a_roll(text):
    assert read_results(text) == []


# ---- hit points said ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, hp", [("I've got two HP.", 2), ("I had two HP left, so I'm on nine.", 9), ("I'm on 12 HP.", 12), ("I have seventeen HP.", 17),
                                      ("I had nine HP at level one.", None), ("I'm on 12.", None), ("It had 10 health left.", None)])
def test_hit_points_in_words_and_now_not_then(text, hp):
    assert hp_in(text) == hp


# ---- quests ---------------------------------------------------------------------------------------------------------
def point(start, text, kind="Did", who="Party", state="kept", source="ai"):
    return {"start": float(start), "end": float(start) + 5, "kind": kind, "who": who, "text": text, "state": state, "source": source}


PARTY = ["Brom Oakhand", "Lyra"]
QUEST = {"id": "q1", "name": "Return the silver bell of Harrowmere", "giver": "Old Marrow", "status": "Open", "started_recording": "r1",
         "started_at": 100.0, "notes": "0:01:40: Old Marrow asks the party to return the silver bell of Harrowmere."}


def news(points, quest=QUEST, rec="r2", **kw):
    return [(n["looks"], n["start"]) for n in qn.quest_news(points, [quest], rec, PARTY, ["r1", "r2", "r3"], **kw)]


def test_kept_points_tell_that_a_quest_moved_on_or_ended():
    assert news([point(10, "Lyra hears that Harrowmere lies beyond the marsh.")]) == [("Open", 10)]
    assert news([point(20, "Brom returned the silver bell to its tower.")]) == [("Done", 20)]
    assert news([point(30, "The party gives up on the silver bell.")]) == [("Dropped", 30)]


def test_a_plan_a_promise_or_a_not_yet_is_not_the_end():
    for text in ("Lyra wants the silver bell returned.", "The party has not returned the silver bell.", "Brom goes to return the silver bell."):
        assert news([point(10, text)]) == [("Open", 10)], text
    assert news([point(10, "The silver bell is returned tomorrow.", kind="Plan")]) == [("Open", 10)]


def test_what_is_no_news():
    assert news([point(10, "Brom returned the silver bell.", state="suggested")]) == []              # not kept
    assert news([point(10, "Old Marrow gives Brom a pie."), point(12, "Brom and Lyra ring a bell.")]) == []   # the giver or one plain word
    assert news([point(10, "The silver bell rings.")], dict(QUEST, status="Done")) == []
    assert news([point(50, "The silver bell rings.")], rec="r1") == []                                # before it was given
    assert news([point(10, "The silver bell rings.")], dict(QUEST, started_recording="r3")) == []      # a later session's quest
    text = "Lyra hears that Harrowmere lies beyond the marsh."
    assert news([point(10, text)], everything=[text] * 9) == []                                        # a name that is everywhere


def test_accepted_or_refused_news_is_not_offered_again():
    p = point(20, "Brom returned the silver bell to its tower.")
    notes = qn.note_with(QUEST["notes"], p["start"], p["text"], "Session 2")
    assert notes == QUEST["notes"] + " · Session 2, 0:00:20: Brom returned the silver bell to its tower."
    assert qn.note_with(notes, p["start"], p["text"], "Session 2") == notes
    assert news([p], dict(QUEST, notes=notes)) == []
    assert news([p], refused=[qn.refusal("q1", p["text"])]) == []


def test_a_long_point_made_a_quest_earlier_is_not_offered_again():
    long = point(5, "Old Marrow asks the party to find the bell. " + "The road is long and wet. " * 12, who="Old Marrow")
    assert quest_points([long]) and not quest_points([long], [f"0:00:05: {long['text'][:200]}"])


@pytest.fixture
def campaign(app, tmp_path):   # noqa: F811
    db = Database(str(tmp_path / "d.sqlite3"))
    camp = db.create_campaign("Made up")
    camp = camp if isinstance(camp, str) else db.conn.execute("SELECT id FROM campaigns").fetchone()[0]
    recs = []
    for n in (1, 2):
        f = tmp_path / f"s{n}.wav"; f.write_bytes(b"x" * n)
        db.add_recording(camp, str(f)); recs.append(db.recordings(camp)[-1]["id"])
    db.save_player_characters(camp, {"Sam": "Brom Oakhand"})
    yield db, camp, recs
    db.conn.close()


def quests_window(db, camp, rec):
    from app.events_window import QuestsDialog
    return QuestsDialog(db, camp, rec, lambda: [], {"S0"}, [], session="Session 2")


def test_the_quests_window_offers_and_writes_only_when_you_accept(campaign, monkeypatch):
    db, camp, (r1, r2) = campaign
    ask = point(100, "Old Marrow asks the party to return the silver bell of Harrowmere.", "Plan", "Old Marrow")
    db.change_session_points(r1, add=[ask])
    w = quests_window(db, camp, r1)
    names = []
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (names.append(k["text"]) or k["text"], True))
    assert w.news_box.isHidden() and [h["text"] for h in w.hints] == [ask["text"]]
    w.sug.setCurrentCell(0, 0); w.add_from_suggestion()
    q = db.quests(camp)[0]
    assert (q["giver"], names) == ("Old Marrow", [ask["text"].rstrip(".")]) and w.hints == [] and w.news == []
    w.close()
    db.change_session_points(r2, add=[point(20, "Brom returned the silver bell to its tower."), point(30, "The silver bell of Harrowmere is cracked.")])
    w = quests_window(db, camp, r2)
    assert not w.news_box.isHidden() and [n["looks"] for n in w.news] == ["Done", "Open"]
    assert db.quests(camp)[0] == q                                   # offered, nothing written
    w.news_table.selectRow(1); w.refuse_news()
    assert len(w.news) == 1 and db.quests(camp)[0] == q
    w.news_table.selectRow(0); w.accept_news(True)
    now = db.quests(camp)[0]
    assert (now["status"], now["finished_recording"]) == ("Done", r2) and now["notes"].endswith("Session 2, 0:00:20: Brom returned the silver bell to its tower.")
    assert w.news == [] and w.news_box.isHidden()
    w.close()
    db.update_quest(q["id"], status="Open")                           # open again: neither point comes back
    w = quests_window(db, camp, r2)
    assert w.news == []
    w.close()


def test_two_points_of_one_quest_accepted_together_are_both_in_its_notes(campaign):
    db, camp, (r1, r2) = campaign
    qid = db.add_quest(camp, QUEST["name"], started_recording=r1)
    db.change_session_points(r2, add=[point(20, "Harrowmere has a silver bell tower."), point(40, "The silver bell of Harrowmere rings.")])
    w = quests_window(db, camp, r2)
    w.news_table.selectAll(); w.accept_news(False)
    q = db.quests(camp)[0]
    assert q["id"] == qid and q["status"] == "Open" and "0:00:20" in q["notes"] and "0:00:40" in q["notes"]
    w.close()


# ---- people and places ----------------------------------------------------------------------------------------------
def test_campaign_names_takes_names_from_kept_points_of_all_sessions(campaign, monkeypatch):
    from app.campaign_dictionary import C_NAME, CampaignDictionaryDialog
    from app.points_window import NewNamesDialog
    db, camp, (r1, r2) = campaign
    db.change_session_points(r1, add=[point(1, "The party meets Quillon at the mill.", "Met"), point(2, "In the morning Quillon leads them on.", "Met")])
    db.change_session_points(r2, add=[point(1, "They reach Dunmarsh at dusk.", "Place"), point(3, "The gate of Dunmarsh is shut.", "Place"),
                                      point(4, "The party hears of Vexley today.", state="suggested"), point(5, "Then Vexley hides.", state="suggested")])
    monkeypatch.setattr(NewNamesDialog, "exec", lambda self: QDialog.Accepted)
    w = CampaignDictionaryDialog(db, camp)
    listed = lambda: sorted(w._text(r, C_NAME) for r in range(w.table.rowCount()))
    w.names_from_points()
    assert listed() == ["Dunmarsh", "Quillon"] and not db.campaign_dictionary_entries(camp)   # in the list, saved only by Save
    w.names_from_points()
    assert listed() == ["Dunmarsh", "Quillon"]
    w.reject()


def test_the_people_note_has_kept_points_in_session_order_once():
    entries = [{"canonical_name": "Quillon", "category": "NPC", "also_known_as": "Quill"}]
    sessions = [("One", [point(50, "Quillon and Quill are the same man."), point(10, "Quillon waves.")]), ("Two", [point(5, "Quill sleeps."), point(6, "Quill eats.", state="suggested")])]
    told = ni.points_by_name(entries, sessions)
    assert [(s, t) for s, t, _x in told["Quillon"]] == [("One", 10), ("One", 50), ("Two", 5)]
