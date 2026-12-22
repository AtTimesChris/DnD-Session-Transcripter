"""v2.87: the copies kept while editing are packed without losing a letter (made-up text)."""
import collections
import sqlite3

import pytest

from app import packed


def base(tmp_path, n=4):
    path = tmp_path / "db.sqlite3"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE transcript_edit_history (id TEXT PRIMARY KEY, run_id TEXT, text_content TEXT, segments_json TEXT NOT NULL, speaker_map_json TEXT, edited_at TEXT)")
    texts = {str(k): '[{"text": "Größe – “ok” %d"}]' % k * 2000 for k in range(n)}
    c.executemany("INSERT INTO transcript_edit_history VALUES(?,'r','t',?,'{}','now')", texts.items()); c.commit(); c.close()
    return path, texts


def read(path):
    c = sqlite3.connect(path)
    try:
        return dict(c.execute("SELECT id, segments_json FROM transcript_edit_history"))
    finally:
        c.close()


def test_there_and_back_and_plain_text_stays():
    text = "Ünïcode – \u201cquoted\u201d \n" * 50
    assert packed.unpack(packed.pack(text)) == text and packed.unpack(text) == text and len(packed.pack(text)) < len(text) / 5
    with pytest.raises(ValueError):
        packed.unpack(b"something else")


def test_every_copy_is_the_same_after_packing_and_a_backup_is_kept(tmp_path):
    path, texts = base(tmp_path)
    done = packed.pack_copies(path, tmp_path / "backups")
    now = read(path)
    assert done["copies"] == 4 and done["after"] < done["before"] and all(isinstance(v, bytes) for v in now.values())
    assert {k: packed.unpack(v) for k, v in now.items()} == texts == read(done["backup"])
    c = sqlite3.connect(path); assert packed.waiting(c) == (0, 0); c.close()


def test_nothing_changes_without_room_or_when_a_copy_comes_out_different(tmp_path, monkeypatch):
    path, texts = base(tmp_path)
    room = collections.namedtuple("u", "free")
    with pytest.raises(OSError):
        packed.pack_copies(path, tmp_path / "backups", usage=lambda _p: room(10))
    assert read(path) == texts
    good = packed.unpack; monkeypatch.setattr(packed, "unpack", lambda v: good(v) + "x")
    with pytest.raises(ValueError):
        packed.pack_copies(path, tmp_path / "backups")
    assert read(path) == texts
