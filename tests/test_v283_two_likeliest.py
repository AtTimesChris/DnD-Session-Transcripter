"""v2.83: the two likeliest people on lines the voice is unsure of."""
import json

import numpy as np
from PySide6.QtWidgets import QApplication

from app import line_voice as lv
from app.database import Database
from app.transcript_editor import TranscriptEditor


def test_recognise_keeps_the_next_likeliest():
    rng = np.random.default_rng(3)
    base = {w: np.eye(24)[i] * 5 for i, w in enumerate(("Robin", "Sam", "Alex"))}
    vectors, own = {}, []
    for i in range(45):
        w = ("Robin", "Sam", "Alex")[i % 3]; k = ("r", (i * 1000, i * 1000 + 900)); own.append((k, w))
        vectors[k] = lv.fingerprint(base[w] + rng.normal(size=24) * 0.5, base[w] + rng.normal(size=24) * 0.5)
    k = ("r", (90000, 91000)); mix = base["Robin"] * 0.52 + base["Sam"] * 0.48; vectors[k] = lv.fingerprint(mix, mix)
    found = lv.recognise(vectors, own, [], {"x": k})
    assert {found["x"][0], found.second["x"][0]} == {"Robin", "Sam"} and found["x"][1] >= found.second["x"][1]


def test_only_for_unsure_lines():
    found, second, ids = {"a": ["Sam", 0.5], "b": ["Sam", 0.95]}, {"a": ["Robin", 0.4], "b": ["Robin", 0.04]}, {"sam": "S1", "robin": "S2"}
    assert lv.two_likeliest({"_edit_id": "a"}, found, second, ids) == [("S1", "Sam", 0.5), ("S2", "Robin", 0.4)]
    assert lv.two_likeliest({"_edit_id": "a"}, found, {}, ids) == [("S1", "Sam", 0.5)]      # an answer from before v2.83
    assert lv.two_likeliest({"_edit_id": "b"}, found, second, ids) == []                    # sure
    assert lv.two_likeliest({"_edit_id": "a", "speaker_confirmed": True}, found, second, ids) == []


def test_the_keys_in_the_editor(tmp_path):
    qt = QApplication.instance() or QApplication([])
    db = Database(str(tmp_path / "t.sqlite3"))
    people = {"SPEAKER_00": {"role": "Player", "player": "Robin"}, "SPEAKER_01": {"role": "Player", "player": "Sam"}}
    segs = [{"start": float(i), "end": i + 0.9, "text": t, "speaker_id": "SPEAKER_00", "_edit_id": t} for i, t in enumerate(("one", "two", "three"))]
    db.meta_set("voice_match|run", json.dumps({"one": ["Robin", 0.5], "two": ["Robin", 0.97], "three": ["Robin", 0.6]}))
    db.meta_set("voice_second|run", json.dumps({"one": ["Sam", 0.4], "two": ["Sam", 0.02], "three": ["Sam", 0.3]}))
    ed = TranscriptEditor({"id": "run", "recording_id": "r", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": json.dumps(people),
                           "model_name": "m", "device": "cpu", "metadata_json": "{}", "text_content": ""}, backup_dir=str(tmp_path), name_db=db)
    said = []
    ed._notify = lambda t, *a, **k: said.append(t)
    ed.table.setCurrentCell(0, 0); qt.processEvents()
    assert [b.text() for b in ed.voice_guess_btns] == ["Alt+Q: Robin 50%", "Alt+W: Sam 40%"] and not ed.voice_guess_btns[0].isHidden()
    ed.take_voice_guess(1)
    line = ed._read_rows()[0]
    assert line["speaker_id"] == "SPEAKER_01" and line["speaker_confirmed"]
    assert ed.voice_guess_btns[0].isHidden()                         # done: Reviewed
    ed.undo(); line = ed._read_rows()[0]
    assert line["speaker_id"] == "SPEAKER_00" and not line["speaker_confirmed"]
    ed.table.setCurrentCell(1, 0); qt.processEvents()
    assert ed.voice_guess_btns[0].isHidden()                         # the voice is sure of this one
    before = ed._read_rows(); ed.take_voice_guess(0)
    assert ed._read_rows() == before and "No guess here" in said[-1]
    ed._dirty = False; ed.close()
