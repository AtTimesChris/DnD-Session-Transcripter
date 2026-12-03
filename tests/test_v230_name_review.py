from app.name_review import (NameIndex, find_suggestions, apply_to_text, lowercase_vocabulary,
                              context_snippet)

DICT = [
    {"canonical_name": "Zybilna", "aliases": "Sibylna, Zibilna"},
    {"canonical_name": "Torvak", "aliases": "Farrokh, Tor Vac"},
    {"canonical_name": "Wobbin Burrowfoot", "aliases": "Wobbin"},
    {"canonical_name": "Velmaris Morrow", "aliases": "Keldras"},
    {"canonical_name": "Agden Longscarf", "aliases": ""},
    {"canonical_name": "Red", "aliases": "Red"},
    {"canonical_name": "Star", "aliases": ""},
]
LOWER = lowercase_vocabulary(["the star was red and we went with them right now", "which way"])


def seg(text, reviewed=False, i="1"):
    return {"_edit_id": i, "start": 1.0, "speaker_id": "SPEAKER_00", "text": text, "speaker_confirmed": reviewed}


def run(texts, **kw):
    index = NameIndex(DICT, kw.get("accepted", ()), kw.get("rejected", ()))
    segs = [seg(t, i=str(n)) if isinstance(t, str) else t for n, t in enumerate(texts)]
    return find_suggestions(segs, index, LOWER)


def test_known_mishearing_found():
    sug, _ = run(["I think Sibylna is here"])
    assert [(s["heard"], s["options"][0], s["kind"]) for s in sug] == [("Sibylna", "Zybilna", "known")]


def test_multi_word_alias_found():
    sug, _ = run(["we meet Tor Vac tomorrow"])
    assert sug[0]["heard"] == "Tor Vac" and sug[0]["options"][0] == "Torvak"


def test_short_form_alias_is_not_corrected():
    sug, _ = run(["Wobbin says hello"])
    assert sug == []


def test_alias_equal_to_name_is_not_corrected():
    sug, _ = run(["Red is here"])
    assert sug == []


def test_near_miss_capitalised_proper_noun():
    sug, _ = run(["Agdon runs away"])
    assert sug[0]["kind"] == "near" and sug[0]["options"][0] == "Agden" and "Agden Longscarf" in sug[0]["options"]


def test_ordinary_words_are_never_near_misses():
    # "With"/"Right" look like names but appear in lower case elsewhere; "Star"/"Red" are ordinary-word names.
    sug, _ = run(["With that, Right, Which one? Stars everywhere."])
    assert sug == []


def test_lowercase_word_not_suggested():
    sug, _ = run(["agdon runs"])
    assert sug == []


def test_possessive_kept():
    sug, _ = run(["Agdon's hat"])
    s = sug[0]
    assert s["heard"] == "Agdon"
    new, n = apply_to_text(s["text"], [(s["offset"], s["length"], s["heard"], "Agden")])
    assert (new, n) == ("Agden's hat", 1)


def test_single_word_for_multi_word_name_offers_both():
    sug, _ = run(["Keldras attacks"])
    # "Keldras" is closer to the single word "Velmaris" than to the full name, so that comes first.
    assert sug[0]["options"] == ["Velmaris", "Velmaris Morrow"]


def test_reviewed_segments_never_suggested_only_counted():
    sug, skipped = run([seg("Sibylna again", reviewed=True), "Sibylna"])
    assert len(sug) == 1 and skipped == 1 and sug[0]["edit_id"] == "1"


def test_rejected_pair_not_offered():
    sug, _ = run(["Sibylna"], rejected=[("sibylna", "zybilna")])
    assert sug == []


def test_accepted_learned_mishearing_used():
    sug, _ = run(["Agdan smiles"], accepted=[("Agdan", "Agden Longscarf")])
    assert sug[0]["kind"] == "known" and sug[0]["options"][0] == "Agden"


def test_apply_only_where_text_still_matches():
    text = "Sibylna and Farrokh"
    new, n = apply_to_text(text, [(0, 7, "Sibylna", "Zybilna"), (12, 7, "Farrokh", "Torvak"), (0, 3, "XYZ", "no")])
    assert new == "Zybilna and Torvak" and n == 2


def test_case_insensitive_known_match_keeps_found_spelling():
    sug, _ = run(["sibylna said"])
    assert sug[0]["heard"] == "sibylna"


def test_context_snippet_marks_word():
    assert context_snippet("hello Agdon there", 6, 5, width=3) == "…lo ‹Agdon› th…"


def test_database_decisions_round_trip(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "names.sqlite"))
    cid = db.create_campaign("C", "D&D", "")
    db.save_campaign_dictionary(cid, [{"canonical_name": "Agden Longscarf", "aliases": "Agdan", "approved_for_whisper": True}])
    db.record_name_review_decision(cid, "Agdon", "Agden", True)
    db.record_name_review_decision(cid, "Jaden", "Agden", False)
    rows, accepted, rejected, texts = db.name_review_data(cid)
    assert rows == [{"canonical_name": "Agden Longscarf", "aliases": "Agdan", "also_known_as": "",
                     "category": "Character / campaign name"}]   # v2.43: category added
    assert ("Agdon", "Agden") in accepted and ("Jaden", "Agden") in rejected
    # The dictionary itself is never changed by a decision.
    assert db.campaign_dictionary_entries(cid)[0]["aliases"] == "Agdan"
    db.close()


def test_slow_step_wrapper_drops_extra_signal_values():
    # v2.30r1: Qt passes a signal's values (filter index, button "checked") to the slot; the
    # v2.29r1 slow-step wrapper forwarded them and crashed methods that take none.
    from app.transcript_editor import _log_if_slow

    class Ed:
        logger = None
        @_log_if_slow()
        def no_args(self):
            return "ok"
        @_log_if_slow()
        def one_arg(self, pos):
            return pos

    assert Ed().no_args(3) == "ok"          # currentIndexChanged(int)
    assert Ed().no_args(False) == "ok"      # clicked(bool)
    assert Ed().one_arg(7, "extra") == 7
