"""v2.65: fixes from the screen tests (tooltip crash, weapon cantrips, damage rows' Asked for, folder Pass / fail, "not
... with advantage"), the Add roll window's new types (saving throw, concentration, death save, initiative, extra
damage, Found from the line), grouping rows, voiceprints from Reviewed lines, and the view / keyboard helps.
Made-up names only."""
import pytest

from app.coverage import parse_time
from app.manual_roll import (compose_note, concentration_dc, family, found_from_line, initiative_order, manual_check,
                             outcome_from_numbers)
from app.roll_finder import detect_advantage, sheet, weapon_cantrip_in, assess
from app.context_clues import explain_damage
from app.speaker_recheck import voiceprints_from_review


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


SUMMARY = {"level": 5, "spells": ["Booming Blade", "Mage Hand"],
           "weapons": [{"name": "Shortsword", "type": "Shortsword", "equipped": True, "attack": 5, "dice": "1d6",
                        "damage_bonus": 3, "properties": ["Finesse", "Light"]},
                       {"name": "Shortbow", "type": "Shortbow", "equipped": True, "attack": 5, "dice": "1d6",
                        "damage_bonus": 3, "properties": ["Ammunition"]}],
           "spellcasting": [{"attack": 4, "dc": 12}], "extra_damage": [{"name": "Sneak Attack", "dice": "2d6"}]}


# ---- weapon cantrips --------------------------------------------------------------------------------------------------

def test_weapon_cantrip_is_a_melee_weapon_attack():
    assert weapon_cantrip_in("I'm going to booming blade him") == "Booming Blade"
    assert weapon_cantrip_in("green flame blade") == "Green-Flame Blade" and weapon_cantrip_in("a fireball") == ""
    info = sheet(SUMMARY, ("attack", None), "Booming Blade")
    assert info["options"] == {5: "Shortsword"}            # not the spell attack +4, not the bow
    assert "with Booming Blade" in info["label"]
    assert assess({"kind": "d20", "die": 17, "bonus": 5, "total": 22}, info) == ""
    dmg = sheet(SUMMARY, ("attack", None), "Shortsword + Booming Blade", {"kind": "damage", "dice": [(1, 6)], "total": 6})
    assert [w["name"] for w in dmg["damage"]] == ["Shortsword"] and dmg["spell"] is None
    assert {"name": "Booming Blade", "dice": "1d8"} in dmg["extra"]


def test_more_sneak_attack_dice_than_the_sheet_is_not_a_spell():
    info = sheet(SUMMARY, ("attack", None), "Shortsword", {"kind": "damage", "dice": [(1, 6), (3, 6)], "total": 15})
    note = assess({"kind": "damage", "dice": [(1, 6), (3, 6)], "bonus": None, "total": 15}, info)
    assert "Sneak Attack? 3d6 (sheet 2d6" in note and "not a weapon die" not in note


def test_damage_explained_on_lines_and_only_the_weapon_used():
    info = {"damage": [{"name": "Shortbow", "dice": "1d6", "bonus": 3}, {"name": "Shortsword", "dice": "1d6", "bonus": 3}],
            "extra": [], "used_weapons": ["Shortsword"]}
    text, _flags = explain_damage([{"dice": [(1, 6)], "faces": [4], "bonus": 3, "total": 7}], info, "stab")
    lines = text.split("\n")
    assert lines[0].startswith("dice 1d6 Shortsword ") and "total said 7" in lines[0]
    assert lines[-1] == "sheet: Shortsword 1d6+3"


def test_not_with_advantage_said():
    assert detect_advantage({"adv_text": "It's not Dex with advantage"})[0] == ""
    assert detect_advantage({"adv_text": "I roll with advantage"})[0] == "adv"


# ---- Add roll window: the new types (Qt-free parts) -------------------------------------------------------------------

def test_new_families_and_rules():
    assert family(manual_check("Concentration save")) == "save" and family(manual_check("WIS save")) == "save"
    assert family(manual_check("Death save")) == "death" and family(manual_check("Initiative")) == "initiative"
    assert concentration_dc(9) == 10 and concentration_dc(25) == 12 and concentration_dc(90) == 30
    assert outcome_from_numbers({"check": "Death save", "total": 10}) == "pass"
    assert outcome_from_numbers({"check": "Death save", "total": 15, "nat": 1}) == "fail"
    assert outcome_from_numbers({"check": "Concentration save", "total": 11, "damage": 24}) == "fail"
    assert initiative_order([{"name": "Mira", "total": 9}, {"name": "", "total": 3}, {"name": "Goblin", "total": 14}]) == \
        [{"name": "Goblin", "total": 14}, {"name": "Mira", "total": 9}]


def test_found_from_the_line():
    assert found_from_line("Okay so you find 30 gold and a silver ring. Anything else?") == "30 gold and a silver ring"
    assert found_from_line("Inside is a small brass key.") == "a small brass key"
    assert found_from_line("A cloak, dark green") == "A cloak, dark green"


def test_notes_for_every_type():
    assert compose_note({"check": "Death save", "who": "Robin", "nat": 20}) == "Robin makes a death save: a natural 20, is back up with 1 hit point"
    assert compose_note({"check": "Concentration save", "who": "Robin", "total": 14, "damage": 22}).startswith(
        "Robin makes a concentration save: 14 vs DC 11, passes")
    assert "order Sam 18, Goblin 12" in compose_note({"check": "Initiative", "who": "Sam", "total": 18,
                                                       "order": [{"name": "Goblin", "total": 12}, {"name": "Sam", "total": 18}]})
    assert "(with Sneak Attack 7)" in compose_note({"check": "Attack roll", "who": "Sam", "total": 19, "damage": 12,
                                                    "extra_from": "Sneak Attack", "extra_damage": 7})
    assert "with advantage" in compose_note({"check": "Stealth check", "who": "Sam", "total": 19, "adv": "adv"})


def test_add_roll_window_new_boxes(app):
    from app.roll_finder_dialog import AddRollDialog
    segs = [{"_edit_id": "a", "start": 10.0, "end": 12.0, "text": "You find a jade figurine.", "speaker_id": "S0"}]
    d = AddRollDialog(["Robin", "Sam"], "x", "0:10", lines=segs, targets=["Goblin"])
    d.kind.setCurrentText("Loot"); d._show_fields()
    d.slot["result"].setCurrentIndex(d.slot["result"].findData("a"))
    assert d.found.text() == "a jade figurine"
    d.kind.setCurrentText("Concentration save"); d._show_fields()
    d.number.setText("12"); d.save_damage.setText("30")
    v = d.values()
    assert "dc" not in v and "15 from the damage" in (d._update_preview() or d.dc.placeholderText()) and v["damage"] == 30 and not d.save_box.isHidden()
    d.kind.setCurrentText("Initiative"); d._show_fields()
    assert "order" not in d.values() and d.init_box.isHidden()   # v2.128: a table of its own (test_v2128_initiative)
    d._update_preview()
    assert d.preview.text().startswith("Will save:")
    d.resize(500, 600); d.show(); app.processEvents()
    from PySide6.QtWidgets import QFormLayout
    assert d.form.rowWrapPolicy() == QFormLayout.WrapAllRows
    d.close()


# ---- voiceprints from Reviewed lines ----------------------------------------------------------------------------------

def test_voiceprints_from_review():
    turns = [{"start": 0.0, "end": 20.0, "speaker_id": "C1"}, {"start": 20.0, "end": 40.0, "speaker_id": "C2"}]
    centroids = {"C1": [1.0, 0.0], "C2": [0.0, 1.0]}
    segs = [{"start": 0.0, "end": 12.0, "speaker_id": "S01", "speaker_confirmed": True},
            {"start": 20.0, "end": 25.0, "speaker_id": "S02", "speaker_confirmed": True},   # under 10 s: not kept
            {"start": 25.0, "end": 39.0, "speaker_id": "S02", "speaker_confirmed": False}]
    smap = {"S01": {"player": "Robin", "role": "Player"}, "S02": {"player": "Sam", "role": "Player"}}
    prints = voiceprints_from_review(segs, turns, centroids, smap)
    assert [(p["name"], p["vector"]) for p in prints] == [("Robin", [1.0, 0.0])]
    assert voiceprints_from_review(segs, [], {}, smap) == []


def test_voice_basis_saved_and_read(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite3"))
    db.save_voice_basis("run1", [{"start": 0, "end": 2, "speaker_id": "C1"}], {"C1": [0.5, 0.5]})
    turns, cents = db.voice_basis("run1")
    assert turns[0]["speaker_id"] == "C1" and cents == {"C1": [0.5, 0.5]}
    assert db.voice_basis("none") == ([], {})


# ---- view and keyboard helps ------------------------------------------------------------------------------------------

def test_parse_time():
    assert parse_time("1:22:14") == parse_time("82:14") == parse_time("4934") == 4934.0
    assert parse_time("abc") is None and parse_time("") is None


def test_timeline_describes_the_time(app):
    from app.review_windows import SessionTimeline
    tl = SessionTimeline(); tl.resize(1000, 18)
    tl.set_data(3600, [[100, 200]], [[300, 400]], [(150.0, "ticked")])
    assert tl.describe(150).startswith("0:02:30 · in a fight · roll at 0:02:30 (ticked")
    assert "checked, no rolls" in tl.describe(350)


def test_tooltip_after_widget_deleted(app):
    """The v2.64 crash: a tooltip waiting on a widget that was deleted (Use the hints rebuilt the table)."""
    import shiboken6
    from PySide6.QtWidgets import QLabel
    from app.tooltips import WrappedToolTips
    filt = WrappedToolTips()
    w = QLabel("x"); filt._pending = (w, None, "tip")
    shiboken6.delete(w)
    filt._show_pending()   # must not raise


def test_duplicate_window_counts(app):
    from app.review_windows import DuplicateReviewDialog
    segs = [{"start": 10.0, "end": 20.0, "speaker_id": "S0", "text": "a b c d", "_edit_id": "A"},
            {"start": 10.5, "end": 14.0, "speaker_id": "S0", "text": "a b", "_edit_id": "B"}]
    d = DuplicateReviewDialog(segs, [(0, 1, "A only repeats B")], lambda s: s, lambda t: f"{t:.0f}")
    assert d.count_label.text().startswith("0 of 1")
    d._use_hints()
    assert d.count_label.text().startswith("1 of 1")
    d.close()


def test_unknown_speakers_counts_given_lines(app):
    from app.review_windows import UnknownSpeakersDialog
    segs = [{"start": 1.0, "end": 2.0, "speaker_id": "S07", "text": "hi", "_edit_id": "x1"},
            {"start": 3.0, "end": 4.0, "speaker_id": "S07", "text": "yo", "_edit_id": "x2"}]
    d = UnknownSpeakersDialog(segs, ["S01", "S07"], ["S07"], lambda s: s, lambda t: f"{t:.0f}")
    d.bulk_to.setCurrentIndex(0); d._give_all()
    assert d.who.item(0).text() == "S07 · 2 line(s) · under a minute · 2 given"   # v2.75: speaking time shown
    d.close()


# ---- Search transcripts -----------------------------------------------------------------------------------------------

def _runs():
    smap = {"S01": {"player": "Robin", "role": "Player"}, "S00": {"player": "", "role": "DM"}}
    return [{"run_id": "r1", "session": "Session 1", "speaker_map": smap, "segments": [
                {"start": 5.0, "end": 7.0, "speaker_id": "S00", "text": "You see an old mill by the river."},
                {"start": 8.0, "end": 9.0, "speaker_id": "S01", "text": "I check the shelf for a silver key.", "speaker_confirmed": True},
                {"start": 10.0, "end": 11.0, "speaker_id": "S01", "text": "The elf waves. Café closed."}]},
            {"run_id": "r2", "session": "Session 2", "speaker_map": smap, "segments": [
                {"start": 65.0, "end": 66.0, "speaker_id": "S00", "text": "The mill is old now."}]}]


def test_search_words_phrases_accents_and_whole_words():
    from app.transcript_search import search_runs, parse_query
    assert parse_query('silver "old mill"') == ["silver", "old mill"]
    hits, more = search_runs(_runs(), "mill old")
    assert [(h["run_id"], h["start"]) for h in hits] == [("r1", 5.0), ("r2", 65.0)] and not more
    hits, _ = search_runs(_runs(), '"old mill"')
    assert [h["run_id"] for h in hits] == ["r1"] and hits[0]["speaker"] == "DM"
    assert hits[0]["text"][hits[0]["spans"][0][0]:hits[0]["spans"][0][1]] == "old mill"
    assert len(search_runs(_runs(), "elf")[0]) == 2 and len(search_runs(_runs(), "elf", whole_words=True)[0]) == 1
    hit = search_runs(_runs(), "cafe")[0][0]
    assert hit["before"].startswith("I check") and hit["after"] == ""
    assert [h["speaker"] for h in search_runs(_runs(), "the", speaker="Robin")[0]] == ["Robin", "Robin"]
    assert search_runs(_runs(), "   ") == ([], False)
    assert search_runs(_runs(), "the", limit=2) [1] is True


def test_campaign_transcripts_newest_or_all(tmp_path):
    import json
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite3"))
    with db.conn:
        db.conn.execute("INSERT INTO campaigns(id,name,created_at,updated_at) VALUES('c','Test','x','x')")
        db.conn.execute("INSERT INTO recordings(id,campaign_id,original_path,filename,imported_at,status,position) "
                        "VALUES('rec','c','p','Session 3.mp3','x','Imported',1)")
        for rid, when in (("old", "2026-01-01"), ("new", "2026-02-01")):
            db.conn.execute("INSERT INTO transcript_runs(id,recording_id,segments_json,created_at) VALUES(?,?,?,?)",
                            (rid, "rec", json.dumps([{"start": 1, "text": rid}]), when))
    assert [r["run_id"] for r in db.campaign_transcripts("c")] == ["new"]
    both = db.campaign_transcripts("c", all_versions=True)
    assert [r["run_id"] for r in both] == ["new", "old"] and both[0]["session"] == "Session 3 · newest"


def test_search_window_opens_a_line(app):
    from app.search_window import TranscriptSearchDialog
    opened = []
    d = TranscriptSearchDialog("Test", lambda all_versions: _runs(), lambda rid, t: opened.append((rid, t)))
    d.query.setText("mill"); d.run_search()
    assert d.table.rowCount() == 2 and d.count.text().startswith("2 line(s) in 2 session(s)")
    assert "<b" in d.context.toHtml() or "mill" in d.context.toPlainText()
    d.who.setCurrentIndex(d.who.findData("Robin")); d.query.setText("key"); d.run_search()
    assert d.table.rowCount() == 1
    d._enter()   # the search shown already: Enter opens it
    assert opened == [("r1", 8.0)]
    d.close()
