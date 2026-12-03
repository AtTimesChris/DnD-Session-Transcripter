import os
import json

from app.name_review import NameIndex, find_suggestions, lowercase_vocabulary, apply_to_text

DICT = [{"canonical_name": "Velmaris Morrow", "aliases": "Vel Maris, Velmarris"},
        {"canonical_name": "Coren", "aliases": "Corren"},
        {"canonical_name": "Burly", "aliases": ""}]
LOWER = lowercase_vocabulary(["we said that we would go and the rock is there and then dress up kale soup bull vel",
                              "is it right, do we go, then, so, the orb, a don"])


def run(texts, people=(), **kw):
    segs = [{"_edit_id": str(n), "start": 0.0, "text": t, "speaker_confirmed": False} for n, t in enumerate(texts)]
    sug, _ = find_suggestions(segs, NameIndex(DICT, people=people), LOWER, **kw)
    return [(s["kind"], s["heard"], s["options"][0]) for s in sug]


def test_player_name_is_never_corrected():
    assert run(["Corin rolls a nat 20"], threshold=0.65) == [("near", "Corin", "Coren")]  # without players
    assert run(["Corin rolls a nat 20"], people=["Corin"], threshold=0.65) == []


def test_misheard_player_name_is_suggested():
    assert run(["Nessah, your turn"], people=["Nessa"]) == [("near", "Nessah", "Nessa")]


def test_split_name_with_capital_first_word():
    assert run(["Then Vell Mares attacks"]) == [("split", "Vell Mares", "Velmaris")]


def test_split_name_all_lower_case_needs_very_close_match():
    assert run(["and vell maris attacks"]) == [("split", "vell maris", "Velmaris")]
    assert run(["we went that rock"]) == []  # two ordinary lower-case words: never offered


def test_word_already_close_to_a_name_is_left_to_the_single_word_check():
    # "Velmariss" alone is a near miss; "Velmariss is" must not become a split-name suggestion.
    assert run(["Velmariss is here"]) == [("near", "Velmariss", "Velmaris")]


def test_short_ordinary_word_next_to_a_long_one_is_not_joined():
    assert run(["The Orb is glowing"], threshold=0.65) == []


def test_two_short_words_kept_when_one_is_not_ordinary():
    segs = [{"_edit_id": "1", "start": 0.0, "text": "Then Ag Don runs", "speaker_confirmed": False}]
    sug, _ = find_suggestions(segs, NameIndex([{"canonical_name": "Agden", "aliases": ""}]), LOWER)
    assert [(s["kind"], s["heard"], s["options"][0]) for s in sug] == [("split", "Ag Don", "Agden")]


def test_campaign_people_reads_players_only(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "p.sqlite"))
    cid = db.create_campaign("C", "D&D", "")
    audio = tmp_path / "a.wav"; audio.write_bytes(b"RIFF")
    ok, rid = db.add_recording(cid, str(audio))
    run_id = db.save_transcript(rid, "en", "large-v3", "x", json.dumps([{"start": 0, "end": 1, "text": "hi"}]))
    mapping = {"SPEAKER_00": {"role": "DM", "player": "Lorne", "character": ""},
               "SPEAKER_01": {"role": "Player", "player": "Bram", "player_nicknames": "Brammy, Brams", "character": "Velmarys"},
               "SPEAKER_02": {"role": "Unknown", "player": "incorrect/background"},
               "_meta": {"player": "Nobody"}}
    db.update_transcript_run(run_id, "hi", json.dumps([{"start": 0, "end": 1, "text": "hi"}]), json.dumps(mapping))
    assert db.campaign_people(cid) == ["Bram", "Brammy", "Brams", "Lorne"]
    db.close()


def test_review_window_whole_line_edit(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QInputDialog
    from PySide6.QtCore import Qt
    app = QApplication.instance() or QApplication([])
    import app.name_review_dialog as nrd
    segs = [{"_edit_id": "a", "start": 1.0, "speaker_id": "", "text": "I cast Grinding Bull at Burley", "speaker_confirmed": False}]
    index = NameIndex([{"canonical_name": "Burly", "aliases": "Burley, Bull"}])
    dlg = nrd.NameReviewDialog(segs, index, set(), lambda s: s)
    assert len(dlg.suggestions) == 2  # Bull and Burley
    monkeypatch.setattr(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: ("I cast Guiding Bolt at Burly", True)))
    dlg._edit_line(0)
    assert dlg.table.item(0, nrd.C_USE).checkState() == Qt.Checked
    assert dlg.table.item(1, nrd.C_WHY).text() == "Line edited by you"
    dlg.table.item(1, nrd.C_USE).setCheckState(Qt.Checked)
    chosen = dlg.ticked()
    assert [c["kind"] for c in chosen] == ["line"]  # one whole-line change; word suggestions not used
    c = chosen[0]
    assert apply_to_text(segs[0]["text"], [(c["offset"], c["length"], c["heard"], c["replacement"])]) == ("I cast Guiding Bolt at Burly", 1)
    # Editing it back to the original cancels the edit.
    monkeypatch.setattr(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: (segs[0]["text"], True)))
    dlg._edit_line(0)
    assert dlg.line_edits == {} and dlg.table.item(1, nrd.C_WHY).text().startswith("Known")
    dlg.close()
