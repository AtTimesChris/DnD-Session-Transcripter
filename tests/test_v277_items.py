"""v2.77: open items from docs/Implementations.md, built one by one. Made-up names only."""
import pytest

from app.speaker_recheck import recheck_segments, summarise_report


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _segs():
    return [{"start": 0.0, "end": 4.0, "speaker_id": "", "text": "We walk into the tavern and look around."},
            {"start": 4.0, "end": 4.6, "speaker_id": "", "text": "Yeah."},
            {"start": 4.6, "end": 5.2, "speaker_id": "SPEAKER_09", "text": "Okay.", "speaker_confirmed": True},
            {"start": 5.2, "end": 9.0, "speaker_id": "", "text": "The barkeep looks up at you."}]


TURNS = [{"start": 0.0, "end": 4.6, "speaker_id": "A"}, {"start": 4.6, "end": 9.0, "speaker_id": "B"}]


def test_short_lines_get_a_speaker_unless_the_option_is_on():
    segs, _u, report = recheck_segments(_segs(), TURNS)
    assert segs[1]["speaker_id"] and report["left_unknown"] == 0
    segs, _u, report = recheck_segments(_segs(), TURNS, settings={"short_unknown_seconds": 1.0})
    assert segs[1]["speaker_id"] == "" and report["left_unknown"] == 1
    assert segs[0]["speaker_id"] and segs[3]["speaker_id"]          # longer lines still get one
    assert segs[2]["speaker_id"] == "SPEAKER_09"                      # a Reviewed short line is never changed
    assert "left with no speaker" in summarise_report(report)


def test_audio_settings_saves_the_short_lines_option(app):
    from app.audio_settings import AudioSettingsDialog
    d = AudioSettingsDialog({"diarization_short_unknown_seconds": 1.0})
    assert d.short_unknown.isChecked() and d.values()["diarization_short_unknown_seconds"] == 1.0
    d.short_unknown.setChecked(False)
    assert d.values()["diarization_short_unknown_seconds"] == 0
    d.close()


def test_mage_armor_said_in_the_session_sets_thirteen_plus_dex():
    from app.roll_finder import mage_armor
    sheet = {"modifiers": {"DEX": 3}, "spells": ["Mage Armor", "Shield"], "ac_estimate": 13, "ac_steps": ["no armour: 10 + DEX 3"]}
    segs = [{"start": 100.0, "text": "I cast mage armour before we go in."}, {"start": 900.0, "text": "It swings at you."}]
    assert mage_armor(sheet, segs, 900.0) == {"ac": 16, "said": 100.0}
    assert mage_armor(sheet, segs, 50.0) == {"ac": 16, "said": None}          # not said yet: only shown as possible
    assert mage_armor(dict(sheet, ac_steps=["Leather (light) 11 + DEX 3"]), segs, 900.0) is None   # wearing armour
    assert mage_armor(dict(sheet, spells=["Shield"]), segs, 900.0) is None    # not on the sheet
    assert mage_armor(dict(sheet, ac_estimate=16), segs, 900.0) is None       # the sheet already counts it


def test_compare_counts_names_spelled_right_and_numbers():
    from app.compare_logic import better_on_names, describe_run, version_counts
    a = [{"text": "Brindle meets Kestrel at the Gilded Goose."}, {"text": "I rolled 14 and 3."}]
    b = [{"text": "Brindel meets Kestrel at the gilded goose."}, {"text": "I rolled fourteen and 3."}]
    names = ["Brindle", "Kestrel", "Gilded Goose", "Ox"]
    ca, cb = version_counts(a, names), version_counts(b, names)
    assert ca == {"names": 3, "numbers": 2} and cb == {"names": 1, "numbers": 1}
    assert better_on_names([ca, cb]) == 0 and better_on_names([cb, cb]) is None
    run = {"model_name": "large-v3", "device": "cuda", "compute_type": "float16", "created_at": "2026-12-01T10:00",
           "language": "en", "metadata_json": '{"beam_size": 5}', "segment_count": 2}
    assert "Language: en · Beam size: 5" in describe_run(run)


def _wseg(text, probs, **k):
    words = [{"word": " " + w, "probability": p} for w, p in zip(text.split(), probs)]
    return dict({"text": text, "words": words}, **k)


def test_doubtful_words_are_found_in_the_text_in_order():
    from app.doubt import doubtful_words, is_least_sure, line_doubt
    seg = _wseg("I go to the door, the door.", [0.9, 0.9, 0.9, 0.9, 0.95, 0.2, 0.3])
    marks = doubtful_words(seg)
    assert [(seg["text"][a:b], round(p, 1)) for a, b, _w, p in marks] == [("the", 0.2), ("door", 0.3)]
    assert marks[0][0] == seg["text"].rindex("the")          # the second "the", not the first
    assert round(line_doubt(seg), 2) == 0.72 and not is_least_sure(seg)
    assert is_least_sure(_wseg("Kel dress rolls", [0.3, 0.2, 0.9]))
    assert line_doubt({"text": "edited", "words": []}) is None and doubtful_words({"text": "x"}) == []


def test_least_sure_filter_and_underline_in_the_editor(app, tmp_path):
    import json
    from PySide6.QtWidgets import QPlainTextEdit
    from app.transcript_editor import TranscriptEditor
    segs = [dict(_wseg("We open the old door.", [0.9] * 5), start=0.0, end=2.0, speaker_id="S1"),
            dict(_wseg("Kel dress rolls high.", [0.3, 0.2, 0.9, 0.5]), start=3.0, end=5.0, speaker_id="S1"),
            dict(_wseg("Kel dress again here.", [0.3, 0.2, 0.4, 0.5]), start=6.0, end=8.0, speaker_id="S1", speaker_confirmed=True)]
    run = {"id": "run-77", "recording_id": "rec-1", "recording_name": "Game 1.m4a", "segments_json": json.dumps(segs),
           "speaker_map_json": "{}", "text_content": "", "metadata_json": "{}", "language": "en", "model_name": "large-v3",
           "created_at": "2026-12-09", "device": "cpu", "compute_type": "int8"}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path)); ed.resize(1300, 800); ed.show(); app.processEvents()
    try:
        ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("doubt")); ed.apply_speaker_filter()
        assert [r for r in range(3) if not ed.table.isRowHidden(r)] == [1]   # the Reviewed one is not listed
        w = ed._cw(1, 3)
        assert isinstance(w, QPlainTextEdit) and [s.cursor.selectedText() for s in w.extraSelections()] == ["Kel", "dress"]
        assert w.toPlainText() == "Kel dress rolls high."                      # the text itself is untouched
        ed.set_underline_doubt(False)
        assert w.extraSelections() == []
    finally:
        ed.close()


def test_sound_key_brings_sound_alikes_together():
    from app.name_review import sound_key
    assert sound_key("Caldras") == sound_key("Kaldress") == sound_key("Kaldras")
    assert sound_key("Philip") == sound_key("Fillip")
    assert sound_key("Brindle") != sound_key("Kestrel")


def test_correct_names_offers_up_to_three_and_finds_a_sound_alike():
    from app.name_review import NameIndex, find_suggestions, lowercase_vocabulary
    names = [{"canonical_name": n, "aliases": ""} for n in ("Morwen", "Morven", "Morwyn", "Morwena", "Caldras")]
    lower = lowercase_vocabulary(["we go to the door and then"])
    segs = [{"_edit_id": "1", "start": 0.0, "text": "Then Morwan said hello.", "speaker_confirmed": False},
            {"_edit_id": "2", "start": 5.0, "text": "And Kaldrus nods.", "speaker_confirmed": False}]
    sug, _ = find_suggestions(segs, NameIndex(names), lower)
    by = {s["heard"]: s["options"] for s in sug}
    assert len(by["Morwan"]) == 3 and set(by["Morwan"]) <= {"Morwen", "Morven", "Morwyn", "Morwena"}
    assert by["Kaldrus"][0] == "Caldras"


def test_said_as_guess_and_your_choice():
    from app.talk_kind import guess_talk, set_choice, chosen, next_kind, talk_of, minutes_by_kind
    assert guess_talk("I swing my axe at the goblin.") == "character"
    assert guess_talk("Can you pass the pizza over here?") == "table"
    assert guess_talk("I roll a 14 plus 3.") == "table"
    assert guess_talk("I will not let you pass, traveller.", is_dm=True) == "npc"
    assert guess_talk("You see a long corridor ahead.", is_dm=True) == "narration"   # v2.80.3
    assert guess_talk("Yeah okay.") == ""
    c = set_choice({}, 12.0, "npc")
    assert chosen(c, 12.03) == "npc" and chosen(c, 13.0) == ""
    assert set_choice(c, 12.0, "") == {}
    assert [next_kind(k) for k in ("", "character", "npc", "narration", "table", "chat")] == ["character", "npc", "narration", "table", "chat", ""]   # v2.79
    seg = {"start": 12.0, "end": 15.0, "text": "Can you pass the pizza?", "speaker_id": "S1"}
    assert talk_of(seg, c) == ("npc", True) and talk_of(seg, {}) == ("table", False)
    assert minutes_by_kind([seg], c)["npc"] == 3.0


def test_said_as_column_click_cycles_and_is_remembered(app, tmp_path):
    import json
    from app.transcript_editor import TranscriptEditor
    segs = [{"start": 0.0, "end": 2.0, "speaker_id": "S1", "text": "I swing my axe at the goblin."},
            {"start": 3.0, "end": 5.0, "speaker_id": "S1", "text": "Can you pass the pizza?"}]
    run = {"id": "run-77b", "recording_id": "rec-1", "recording_name": "Game 1.m4a", "segments_json": json.dumps(segs),
           "speaker_map_json": "{}", "text_content": "", "metadata_json": "{}", "language": "en", "model_name": "large-v3",
           "created_at": "2026-12-09", "device": "cpu", "compute_type": "int8"}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path)); ed.resize(1300, 800); ed.show(); app.processEvents()
    try:
        b = ed._cw(0, 6)
        assert b.text() == "🎭" and "Guess" in b.toolTip()
        b.click()
        assert b.text() == "🎭" and "Set by you" in b.toolTip()
        b.click()
        assert b.text() == "🗨"
        ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("talk:npc")); ed.apply_speaker_filter()
        assert [r for r in range(2) if not ed.table.isRowHidden(r)] == [0]
        ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("talk:table")); ed.apply_speaker_filter()
        assert [r for r in range(2) if not ed.table.isRowHidden(r)] == [1]
        assert ed._row_text(0) == "I swing my axe at the goblin."   # the line is not changed
    finally:
        ed.close()


def test_session_note_party_has_the_talk_split():
    from app.session_note import build_sections
    smap = {"S0": {"role": "DM", "player": "Quill"}, "S1": {"role": "Player", "player": "Robin"}}
    segs = [{"start": 0.0, "end": 600.0, "speaker_id": "S1", "text": "I swing my axe at the goblin."},
            {"start": 600.0, "end": 900.0, "speaker_id": "S0", "text": "I will not let you pass, traveller."},
            {"start": 900.0, "end": 1200.0, "speaker_id": "S1", "text": "Can you pass the pizza?"}]
    party = build_sections("S1", smap, segments=segs)["party"]
    assert "- Talk: 10 min in character · 5 min NPCs · 5 min about the game (guessed)" in party
    party = build_sections("S1", smap, segments=segs, talk_choices={"900.00": "character"})["party"]
    assert "15 min in character" in party and "1 line(s) set by you" in party


def test_more_stats_by_weapon_fights_checks_targets_and_advantage():
    from app.stats_more import advantage_effect, by_weapon, checks_by_character, dm_targets, fights, report
    P = dict(role="Player", character="Mira", player="Robin")
    rows = [dict(P, kind="roll", check_kind="initiative", check="Initiative", start=100.0, outcome=""),
            dict(P, kind="roll", check_kind="attack", check="Attack roll", used="Longsword", start=130.0, outcome="pass", adv="adv"),
            dict(P, kind="damage", check_kind="damage", used="Longsword", start=135.0, damage=9),
            dict(P, kind="roll", check_kind="attack", check="Attack roll", used="Longsword", start=200.0, outcome="fail"),
            dict(kind="dm_attack", role="", character="Mira", start=220.0, outcome="pass"),
            dict(kind="taken", target="Mira", amount=7, start=225.0),
            dict(kind="taken", target="Quill", amount=4, start=226.0),             # the DM named: not counted
            dict(P, kind="roll", check_kind="save", check="DEX save", start=3000.0, outcome="pass"),
            dict(P, kind="roll", check_kind="save", check="DEX save", start=3100.0, outcome="fail", adv="dis"),
            dict(P, kind="ignored", check_kind="attack", check="Attack roll", start=210.0, outcome="pass")]
    assert by_weapon(rows) == [("Mira", "Longsword", 2, 1, 1, 9, 9.0)]
    f = fights(rows)
    assert len(f) == 1 and f[0]["attacks"] == 2 and f[0]["damage_dealt"] == 9 and f[0]["damage_taken"] == 7
    assert checks_by_character(rows) == [("Mira", "DEX save", 2, 1, 1)]
    assert dm_targets(rows) == [("Mira", 1, 1, 7)]
    assert advantage_effect(rows) == {"adv": (1, 1), "dis": (1, 0), "": (2, 1)}
    text = report(rows, lambda t: f"{int(t)}s")
    assert "Mira · Longsword: 1 of 2 hit (50%) · 9 damage, 9.0 per hit" in text and "Quill" not in text


def test_quotes_learn_from_your_choices_and_your_table_words():
    from app.quotes import count_choice, learn_summary, learned_weights, suggest_quotes
    counts = {}
    for _ in range(30):
        counts = count_choice(counts, {"tags": ["character"], "table_talk": False}, True)
        counts = count_choice(counts, {"tags": ["called"], "table_talk": True}, False)
    w = learned_weights(counts)
    assert w["character"] == 3.0 and w["called"] == -3.0 and w["table"] == -3.0
    assert learned_weights(count_choice({}, {"tags": ["funny"]}, True)) == {}       # too few choices: no change
    assert "starts at 30" in learn_summary({}) and "in character 100% kept" in learn_summary(counts)
    segs = [{"_edit_id": "a", "start": 0.0, "end": 3.0, "speaker_id": "S1", "text": "I want to steal the moon from the sky."},
            {"_edit_id": "b", "start": 3.5, "end": 5.0, "speaker_id": "S2", "text": "Ha ha ha!"},
            {"_edit_id": "c", "start": 10.0, "end": 13.0, "speaker_id": "S1", "text": "Biscuit is chewing my left shoe again."},
            {"_edit_id": "d", "start": 13.5, "end": 15.0, "speaker_id": "S2", "text": "Ha ha ha!"}]
    base = {s["edit_id"]: s for s in suggest_quotes(segs, limit=0)}
    assert "c" not in base or not base["c"]["table_talk"]
    mine = {s["edit_id"]: s for s in suggest_quotes(segs, limit=0, table_words=["Biscuit"], weights=w)}
    assert mine["c"]["table_talk"]
    assert mine["a"]["score"] > base["a"]["score"] and any("your choices" in y for y in mine["a"]["why"])


def test_events_and_quests_in_the_database_and_the_session_note(tmp_path):
    from app.database import Database
    from app.events import fights_to_name, quest_hints
    from app.session_note import build_sections
    db = Database(str(tmp_path / "t.sqlite3"))
    eid = db.add_session_event("rec1", 100.0, 400.0, "The fight at the mill")
    db.update_session_event(eid, note="Goblins in the loft.")
    assert db.session_events("rec1") == [{"id": eid, "start": 100.0, "end": 400.0, "title": "The fight at the mill", "note": "Goblins in the loft."}]
    q1 = db.add_quest("camp", "Find the lost bell", "Old Hesk", "rec1", 50.0)
    db.add_quest("camp", "Map the marsh", "", "rec0")
    db.update_quest(q1, status="Done", finished_recording="rec1")
    rows = [dict(role="Player", character="Mira", kind="roll", check_kind="attack", start=150.0, outcome="pass", nat=20),
            dict(role="Player", character="Mira", kind="roll", check_kind="initiative", start=890.0, total=12),   # v2.84: a fight needs initiative or three numbers
            dict(role="Player", character="Mira", kind="roll", check_kind="attack", start=900.0, outcome="fail"),
            dict(kind="dm_attack", character="Mira", start=950.0, outcome="pass")]
    assert len(fights_to_name(rows, db.session_events("rec1"))) == 1        # the fight at 900 s is not named yet
    quotes = [{"start": 200.0, "text": "Not the bell!", "speaker_name": "Robin"}]
    parts = build_sections("S1", quotes=quotes, roll_rows=rows, events=db.session_events("rec1"), quests=db.quests("camp"),
                           recording_id="rec1", titles={"rec0": "Session 0"})
    assert parts["events"].startswith("### The fight at the mill (0:01:40–0:06:40)")
    assert "1 roll(s) · 1 natural 20" in parts["events"] and "> Not the bell! — Robin" in parts["events"]
    assert "**Find the lost bell** (from Old Hesk) · Done · started here" in parts["quests"]
    assert "Still open:" in parts["quests"] and "**Map the marsh** · Open · started Session 0" in parts["quests"]
    segs = [{"start": 10.0, "speaker_id": "DM", "text": "Old Hesk says: can you bring me back the bell from Marrowfen?"},
            {"start": 20.0, "speaker_id": "S1", "text": "Can you pass the bell to Marrowfen?"}]
    assert [h["name"] for h in quest_hints(segs, {"DM"}, ["Marrowfen", "Hesk"])] == ["Hesk"]   # the first name in the line
    assert quest_hints(segs, {"DM"}, ["Marrowfen"], taken=["Marrowfen"]) == []


def test_events_and_quests_windows_open_and_add(app, tmp_path, monkeypatch):
    from app.database import Database
    from app import events_window as ew
    db = Database(str(tmp_path / "t.sqlite3"))
    monkeypatch.setattr(ew.QInputDialog, "getText", lambda *a, **k: ("Ambush on the road", True))
    w = ew.EventsDialog(db, "rec1", lambda: (30.0, 90.0), lambda: [], session="S1")
    w.add_from_selection()
    assert [e["title"] for e in db.session_events("rec1")] == ["Ambush on the road"] and w.table.rowCount() == 1
    w.close()
    q = ew.QuestsDialog(db, "camp", "rec1", lambda: [{"start": 5.0, "speaker_id": "DM", "text": "Please find the bell in Marrowfen."}],
                        {"DM"}, ["Marrowfen"], session="S1")
    assert q.sug.rowCount() == 1
    q.sug.setCurrentCell(0, 0); q.add_from_suggestion()
    assert [x["name"] for x in db.quests("camp")] == ["Ambush on the road"]   # the typed name (the dialog was answered)
    q.table.cellWidget(0, 2).setCurrentText("Done")
    assert db.quests("camp")[0]["status"] == "Done" and db.quests("camp")[0]["finished_recording"] == "rec1"
    q.close()


def test_keep_reviewed_lines_when_transcribing_again():
    from app.reviewed_carry import best_reviewed_run, carried_speakers, keep_reviewed
    old = [{"start": 0.0, "end": 4.0, "text": "We go in.", "speaker_id": "S1", "speaker_confirmed": True},
           {"start": 4.0, "end": 8.0, "text": "Old unreviewed words.", "speaker_id": "S2"},
           {"start": 10.0, "end": 14.0, "text": "Kestrel nods.", "speaker_id": "S2", "speaker_confirmed": True}]
    new = [{"start": 0.2, "end": 3.9, "text": "We go in!"}, {"start": 4.1, "end": 7.9, "text": "New words here."},
           {"start": 9.0, "end": 10.5, "text": "Short overlap kept."}, {"start": 10.5, "end": 13.5, "text": "Kestral nods."}]
    merged, kept, dropped = keep_reviewed(old, new)
    assert [s["text"] for s in merged] == ["We go in.", "New words here.", "Short overlap kept.", "Kestrel nods."]
    assert (kept, dropped) == (2, 2) and all(s.get("speaker_confirmed") for s in merged if s["text"] in ("We go in.", "Kestrel nods."))
    assert carried_speakers(merged, {"S1": {"player": "Robin"}, "S2": {"player": "Sam"}, "S3": {"player": "Jo"}}) == \
        {"S1": {"player": "Robin"}, "S2": {"player": "Sam"}}
    import json
    runs = [{"id": "a", "segments_json": json.dumps(old)}, {"id": "b", "segments_json": json.dumps(old[:1])}]
    assert best_reviewed_run(runs)[0]["id"] == "a" and best_reviewed_run(runs)[1] == 2


def test_main_window_carries_reviewed_lines_into_the_new_version(tmp_path):
    import json, logging, types
    from app.database import Database
    from app.main_window import MainWindow
    db = Database(str(tmp_path / "t.sqlite3"))
    camp = db.add_campaign("Test campaign") if hasattr(db, "add_campaign") else None
    old = [{"start": 0.0, "end": 4.0, "text": "We go in.", "speaker_id": "S1", "speaker_confirmed": True}]
    rid = "rec-x"
    db.conn.execute("PRAGMA foreign_keys=OFF")
    old_id = db.save_transcript(rid, "en", "large-v3", "We go in.", json.dumps(old))
    db.update_transcript_run(old_id, "We go in.", json.dumps(old), json.dumps({"S1": {"player": "Robin"}}))
    new_segs = [{"start": 0.1, "end": 3.8, "text": "We go in!"}, {"start": 5.0, "end": 7.0, "text": "Then a door."}]
    new_id = db.save_transcript(rid, "en", "large-v3", "x", json.dumps(new_segs))
    notes = []
    fake = types.SimpleNamespace(db=db, logger=logging.getLogger("t"), _notify_main=notes.append, _keep_reviewed={rid: old_id})
    assert MainWindow._carry_reviewed(fake, rid, new_id, new_segs) == (1, 1)
    run = next(r for r in db.transcript_runs(rid) if r["id"] == new_id)
    assert [s["text"] for s in json.loads(run["segments_json"])] == ["We go in.", "Then a door."]
    assert json.loads(run["speaker_map_json"]) == {"S1": {"player": "Robin"}}
    assert json.loads(run["raw_segments_json"])[0]["text"] == "We go in!"          # Whisper's own output is kept as raw
    assert "kept your 1 Reviewed line" in notes[0]
    assert MainWindow._carry_reviewed(fake, rid, new_id, new_segs) is None         # only once, and only when you said Yes


def test_ticked_rows_as_answers_is_asked_and_a_no_is_skipped(app, tmp_path, monkeypatch):
    import json
    from app import transcript_editor as te
    segs = [{"start": 0.0, "end": 2.0, "speaker_id": "S1", "text": "I swing my axe."}]
    run = {"id": "run-77c", "recording_id": "rec-1", "recording_name": "Game 1.m4a", "segments_json": json.dumps(segs),
           "speaker_map_json": "{}", "text_content": "", "metadata_json": "{}", "language": "en", "model_name": "large-v3",
           "created_at": "2026-12-09", "device": "cpu", "compute_type": "int8"}
    ed = te.TranscriptEditor(run, backup_dir=str(tmp_path))
    try:
        monkeypatch.setattr(te.QMessageBox, "question", lambda *a, **k: te.QMessageBox.No)
        assert ed._ask_answers_use() is False
        monkeypatch.setattr(te.QMessageBox, "question", lambda *a, **k: te.QMessageBox.Yes)
        assert ed._ask_answers_use() is True
    finally:
        ed.close()
    src = open("app/roll_eval.py", encoding="utf-8").read()
    assert 'answers.get("use") is False' in src   # roll_eval leaves out a session you said No for


def test_character_cards_in_the_session_note():
    from app.session_note import build_sections, character_cards
    stats = {"Mira": {"rolls": 6, "pass": 4, "fail": 1, "nat20": 1, "hits": 2, "misses": 1, "damage_dealt": 17, "damage_taken": 5},
             "Tov": {"rolls": 0, "damage_taken": 0}}
    text = character_cards(stats, {"Robin": "Mira"})
    assert text.startswith("> [!abstract] Mira (Robin)")
    assert "> 6 rolls · 4 passed · 1 failed · 1 natural 20" in text and "> 2 of 3 attacks hit · 17 damage dealt · 5 taken" in text
    assert "Tov" not in text                                           # nothing to show for him
    assert "rolls" in build_sections("S", roll_rows=[])["cards"]       # no rows yet: a note instead
