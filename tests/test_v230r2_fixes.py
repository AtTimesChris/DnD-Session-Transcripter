from app.name_review import NameIndex, find_suggestions, lowercase_vocabulary

DICT = [{"canonical_name": "Velmaris Morrow", "aliases": "Vel Maris, Velmarris"}]


def test_name_written_in_lower_case_by_old_transcripts_is_still_a_name():
    # Older unpunctuated transcripts wrote names in lower case; capitalised mid-sentence uses outnumber them.
    texts = ["yeah velmariss would have stayed for a week",
             "Then everyone is going to attack Velmariss.\nIt's Velmariss, are you going to make that?",
             "Right, so Velmariss and the others"]
    lower = lowercase_vocabulary(texts)
    assert "velmariss" not in lower
    segs = [{"_edit_id": "1", "start": 0.0, "text": "So Velmari stayed above", "speaker_confirmed": False},
            {"_edit_id": "2", "start": 1.0, "text": "We attack Velmariss now.", "speaker_confirmed": False}]
    sug, _ = find_suggestions(segs, NameIndex(DICT), lower)
    assert [(s["heard"], s["options"][0]) for s in sug] == [("Velmari", "Velmaris"), ("Velmariss", "Velmaris")]


def test_ordinary_words_stay_ordinary_despite_sentence_start_capitals():
    texts = ["With that, we go.\nWith a sword. Which one? Right.", "we went with them which way right now"]
    lower = lowercase_vocabulary(texts)
    assert {"with", "which", "right"} <= lower


def test_word_capitalised_mid_sentence_more_often_is_not_ordinary():
    lower = lowercase_vocabulary(["we met Agdon there and Agdon ran", "agdon said"])
    assert "agdon" not in lower
    lower = lowercase_vocabulary(["we met Agdon there", "agdon said, agdon ran"])
    assert "agdon" in lower


def test_correct_names_review_window_is_not_timed_as_a_slow_step():
    # v2.30r1 logged the whole review (window open while the user ticks) as a 163 s slow step.
    from app.transcript_editor import TranscriptEditor
    import inspect
    src = inspect.getsource(TranscriptEditor.correct_names) + inspect.getsource(TranscriptEditor._open_name_review)   # v2.60: split
    # v2.46: the window is no longer modal (show(), not exec()), so the editor can be used while it is open
    assert "_apply_name_corrections" in src and ("exec()" in src or "dlg.show()" in src)
    assert TranscriptEditor.correct_names.__code__.co_name == "correct_names"   # not wrapped
    assert TranscriptEditor._apply_name_corrections.__code__.co_name == "inner"  # the work is timed
    assert "QMessageBox" not in inspect.getsource(TranscriptEditor._apply_name_corrections)
