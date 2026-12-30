"""v2.148.4: one place for how a time is written, for the speaker model and for the end of a window; a transcript saved once; "Nat 20" in the Fights tab."""
import sys
import types

import pytest

from app.clock import clock, long_clock


def test_times_are_written_the_same_everywhere():
    from app import backup_folder, compare_logic, events, name_review_dialog, obsidian, play_bar, points_text, quotes, search_window, transcript_compare
    for s, short, long in ((0, "0:00:00", "00:00:00"), (None, "0:00:00", "00:00:00"), (-3, "0:00:00", "00:00:00"), (59.9, "0:00:59", "00:00:59"), (3723.4, "1:02:03", "01:02:03"), (36000, "10:00:00", "10:00:00")):
        assert clock(s) == short and long_clock(s) == long
        for one in (backup_folder._clock, events.clock, name_review_dialog._clock, points_text.clock, quotes.clock, search_window.fmt_time):
            assert one(s) == short
        for one in (compare_logic._hms, obsidian._clock, transcript_compare._clock):
            assert one(s) == long
        assert play_bar.clock((s or 0) * 1000) == short


@pytest.mark.parametrize("wanted, card, there", [("cuda", True, True), ("cuda", False, False), ("cpu", True, False)])
def test_the_speaker_model_is_loaded_in_one_place(monkeypatch, wanted, card, there):
    from app import speaker_model
    seen = {}

    class Pipeline:
        @classmethod
        def from_pretrained(cls, name, token=None):
            seen.update(name=name, token=token); return cls()

        def to(self, device):
            seen["device"] = device

    torch = types.ModuleType("torch"); torch.cuda = types.SimpleNamespace(is_available=lambda: card); torch.device = lambda name: name
    audio = types.ModuleType("pyannote.audio"); audio.Pipeline = Pipeline; whole = types.ModuleType("pyannote"); whole.audio = audio
    for name, m in (("torch", torch), ("pyannote", whole), ("pyannote.audio", audio)):
        monkeypatch.setitem(sys.modules, name, m)
    monkeypatch.setattr(speaker_model, "register_nvidia_dll_dirs", lambda: seen.update(ready=True)); monkeypatch.setenv("PYANNOTE_METRICS_ENABLED", "1")
    said = []
    pipeline, cuda = speaker_model.load("", wanted, said.append)
    import os
    assert isinstance(pipeline, Pipeline) and cuda is there and seen["ready"] and os.environ["PYANNOTE_METRICS_ENABLED"] == "0"
    assert seen["name"] == speaker_model.MODEL and seen["token"] is None and seen["device"] == ("cuda" if there else "cpu") and len(said) == 1


def test_a_window_is_finished_in_one_call(monkeypatch):
    from app import notices, window_state
    done = []
    monkeypatch.setattr(window_state, "remember", lambda w, layout=None: done.append(("size", layout)))
    monkeypatch.setattr(window_state, "separate", lambda w: done.append("own")); monkeypatch.setattr(notices, "attach", lambda w: done.append("notes"))
    window_state.finish(object(), layout=283); window_state.finish(object(), own=False)
    assert done == [("size", 283), "own", "notes", ("size", None), "notes"]


def test_a_transcript_is_saved_once(tmp_path):
    from app.database import Database
    db = Database(tmp_path / "x.db"); cid = db.create_campaign("Made up", "2024") if hasattr(db, "create_campaign") else None
    stamp = "2026-12-30T10:00:00+00:00"; cols = {r[1]: r for r in db.conn.execute("PRAGMA table_info(recordings)")}
    row = {c: (stamp if c.endswith("_at") else 0 if "INT" in str(r[2]).upper() or "REAL" in str(r[2]).upper() else "x") for c, r in cols.items() if r[3] and r[4] is None or c == "id"}
    row.update(id="rec", campaign_id=cid if isinstance(cid, str) else (cid or {}).get("id") if isinstance(cid, dict) else db.conn.execute("SELECT id FROM campaigns").fetchone()[0])
    db.conn.execute(f"INSERT INTO recordings({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values())); db.conn.commit()
    old = lambda: db.conn.execute("SELECT COUNT(*) FROM transcripts").fetchone()[0]
    db.save_transcript("rec", "en", "large-v3", "one", '[{"start":0,"end":1,"text":"one"}]'); db.save_transcript("rec", "en", "large-v3", "two", '[{"start":0,"end":1,"text":"two"}]')
    assert old() == 0 and db.get_transcript("rec")["text_content"] == "two"
    first, last = [r["id"] for r in db.conn.execute("SELECT id FROM transcript_runs ORDER BY rowid")]
    db.update_transcript_run(last, "two, corrected", '[{"start":0,"end":1,"text":"two, corrected"}]')
    assert old() == 0 and db.get_transcript("rec")["text_content"] == "two, corrected"
    db.delete_transcript_run(last)
    assert db.get_transcript("rec")["text_content"] == "one"
    # one from the old days, without a version: still found, and made into a version at the next start
    db.conn.execute("DELETE FROM transcript_runs"); db.conn.execute("INSERT INTO transcripts(id,recording_id,language,model_name,text_content,segments_json,created_at) VALUES('t','rec','en','m','old','[]',?)", (stamp,)); db.conn.commit()
    assert db.get_transcript("rec")["text_content"] == "old"
    db.conn.close(); db = Database(tmp_path / "x.db")
    assert db.conn.execute("SELECT text_content FROM transcript_runs").fetchone()[0] == "old"
    db.conn.close()


def test_a_natural_20_without_a_total_is_in_the_fights_order():
    from app.fight_log import initiative
    row = lambda t, who, total=None, nat=None, place=None: {"kind": "roll", "check_kind": "initiative", "key": f"k{t}", "start": t, "total": total, "nat": nat, "character": who, "player": "", "role": "Player", "npc": "", "place": place}
    rows = [row(1, "Bo", 17, place=3), row(2, "Ann", nat=20, place=0), row(3, "Cy", 24, place=1), row(4, "Dee", 17, place=2), row(5, "Eve")]
    order, missing = initiative(rows, 0, 100, ["Ann", "Bo", "Cy", "Dee", "Eve"])
    assert order == [("Ann", 20), ("Cy", 24), ("Dee", 17), ("Bo", 17)] and missing == ["Eve"]
    # the total somebody said is not replaced by the die they name after it, and does replace the die named before it (v2.150: settled by the roll finder, for both)
    from app.initiative import settle
    said = lambda t, who, total=None, nat=None: {"start": t, "character": who, "result": {"total": total, "nat": nat, "text": ""}, "event": {}, "info": {}}
    counted, others, _asks = settle([said(1, "Bo", 17), said(2, "Bo", nat=12), said(3, "Ann", nat=20), said(4, "Ann", 23), said(5, "Cy", 24), said(6, "Cy", nat=20), said(7, "Dee", nat=20)])
    assert [(x["character"], x["result"]["total"]) for x in counted] == [("Bo", 17), ("Ann", 23), ("Cy", 24), ("Dee", None)] and len(others) == 3


def test_roll_for_something_is_no_misheard_four():
    from app.roll_finder import misheard_words
    assert misheard_words("Roll for stealth.") == misheard_words("Shh, roll for initiative.") == [] and misheard_words("I rolled a for") and misheard_words("I got for")
