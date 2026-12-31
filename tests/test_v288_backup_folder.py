"""v2.88: backups in a folder of your choice, open lists as wide as their text, the same heard number offered once (made-up data)."""
import json
import sqlite3
import zipfile
from datetime import datetime, timedelta

import pytest

from app import backup_folder as bf
from app import number_check as nc


def base(tmp_path, text="Hello there"):
    path = tmp_path / "data" / "localsessionkeeper.sqlite3"; path.parent.mkdir(exist_ok=True); path.unlink(missing_ok=True)
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE campaigns (id, name)"); c.execute("CREATE TABLE recordings (id, campaign_id, filename)")
    c.execute("CREATE TABLE transcript_runs (recording_id, segments_json, speaker_map_json, created_at, reviewed_count DEFAULT 0)")
    c.execute("INSERT INTO campaigns VALUES('c','The Lost: Mine')"); c.execute("INSERT INTO recordings VALUES('r','c','Session 1.m4a')")
    old, new = [{"start": 1, "speaker_id": "A", "text": "old"}], [{"start": 3661, "speaker_id": "A", "text": text, "speaker_confirmed": True}]
    c.executemany("INSERT INTO transcript_runs VALUES('r',?,?,?,0)", [(json.dumps(old), "{}", "2026-01-01"), (json.dumps(new), '{"A": {"player": "Sam"}}', "2026-02-01")])
    c.commit(); c.close()
    return path


def test_a_backup_is_whole_and_readable(tmp_path):
    path, nas, work = base(tmp_path), tmp_path / "nas", tmp_path / "work"; nas.mkdir()
    cfg = tmp_path / "config.json"; cfg.write_text("{}")
    done = bf.back_up(path, nas, work, cfg, now=datetime(2026, 12, 22, 17, 45))
    assert done["file"].endswith("localsessionkeeper_2026-12-22_1745.zip") and done["texts"] == 1 and not list(work.iterdir())
    with zipfile.ZipFile(done["file"]) as z:
        z.extractall(tmp_path / "out")
    c = sqlite3.connect(tmp_path / "out" / "localsessionkeeper.sqlite3"); assert c.execute("SELECT COUNT(*) FROM transcript_runs").fetchone()[0] == 2; c.close()
    text = (nas / "Current Transcriptions" / "The Lost_ Mine" / "Session 1.txt").read_text(encoding="utf-8")
    assert "1:01:01 ✓ Sam: Hello there" in text and "old" not in text
    assert (nas / "Settings" / "config_2026-12-22_1745.json").exists()
    again = bf.back_up(path, nas, work, cfg, now=datetime(2026, 12, 23, 9, 0))   # nothing changed: no new texts or settings
    assert again["texts"] == 0 and again["kept"] == 2 and len(list((nas / "Settings").iterdir())) == 1
    assert not bf.due(nas, datetime(2026, 12, 23, 20, 0)) and bf.due(nas, datetime(2026, 12, 24, 1, 0))


def test_your_own_file_is_not_overwritten(tmp_path):
    path, nas = base(tmp_path), tmp_path / "nas"
    mine = nas / "Current Transcriptions" / "The Lost_ Mine" / "Session 1.txt"; mine.parent.mkdir(parents=True); mine.write_text("my notes")
    assert bf.back_up(path, nas, tmp_path / "work")["left"] == ["Session 1.txt"] and mine.read_text() == "my notes"


def test_the_rule_for_how_long_backups_stay(tmp_path):
    now = datetime(2026, 12, 22, 18, 0)
    days = [now - timedelta(days=d) for d in range(400)]
    keep = bf.to_keep(days, now)
    assert set(days[:7]) <= keep and 7 + 6 <= len(keep) <= 7 + 8 + 14
    assert {(t.year, t.month) for t in days} == {(t.year, t.month) for t in keep}   # every month keeps one, for good
    path, nas = base(tmp_path), tmp_path / "nas"; place = nas / "Backup"; place.mkdir(parents=True)
    for d in days[1:60]:
        (place / f"localsessionkeeper_{d:%Y-%m-%d_%H%M}.zip").write_bytes(b"x")
    for other in ("localsessionkeeper_before_v2.80.zip", "holiday.zip", "localsessionkeeper_2020.zip"):
        (place / other).write_bytes(b"x")
    done = bf.back_up(path, nas, tmp_path / "work", now=now)
    assert done["removed"] and len(bf.backups(nas)) == done["kept"] and (place / "holiday.zip").exists() and (place / "localsessionkeeper_before_v2.80.zip").exists()


def test_nothing_is_removed_when_the_backup_fails(tmp_path, monkeypatch):
    path, nas = base(tmp_path), tmp_path / "nas"; place = nas / "Backup"; place.mkdir(parents=True)
    now = datetime(2026, 12, 22, 18, 0)
    for d in range(1, 40):
        (place / f"localsessionkeeper_{now - timedelta(days=d):%Y-%m-%d_%H%M}.zip").write_bytes(b"x")
    seen = iter(["a", "b"]); monkeypatch.setattr(bf, "_digest", lambda f: next(seen))
    with pytest.raises(OSError):
        bf.back_up(path, nas, tmp_path / "work", now=now)
    assert len(list(place.iterdir())) == 39 and not list((tmp_path / "work").iterdir())
    with pytest.raises(OSError):
        bf.back_up(path, tmp_path / "not there", tmp_path / "work")


def test_a_copy_here_goes_to_the_bin_only_after_its_zip_is_right(tmp_path, monkeypatch):
    here = tmp_path / "localsessionkeeper_before_v2.80.sqlite3"; here.write_bytes(b"data" * 1000); binned = []
    target, gone = bf.move_there(here, tmp_path / "nas", lambda p: binned.append(p) or True)
    assert gone and binned == [here] and zipfile.ZipFile(target).read(here.name) == here.read_bytes() and bf.made_at(target) is None
    bf.move_there(here, tmp_path / "nas", lambda p: True)   # a second time: compared, not written again
    here.write_bytes(b"other"); import os; os.utime(here, (target.stat().st_mtime,) * 2)
    seen = iter(["a", "b"]); monkeypatch.setattr(bf, "_digest", lambda f: next(seen)); binned.clear()
    with pytest.raises(OSError):
        bf.move_there(here, tmp_path / "nas2", lambda p: binned.append(p) or True)
    assert not binned


def test_an_open_list_is_as_wide_as_its_longest_choice():
    from PySide6.QtWidgets import QApplication, QComboBox
    from app import wheel_guard
    app = QApplication.instance() or QApplication([])
    guard = wheel_guard.WheelGuard(app); app.installEventFilter(guard)
    try:
        combo = QComboBox(); combo.addItems(["All", "Reviewed for the speaker, words probably wrong, and some more words"]); combo.setFixedWidth(90); combo.show()
        combo.showPopup(); app.processEvents()
        view = combo.view()
        assert combo.width() == 90 and view.viewport().width() >= view.sizeHintForColumn(0)
        combo.hidePopup(); combo.close()
    finally:
        app.removeEventFilter(guard)


def test_the_same_number_is_offered_once():
    segs = [{"start": 100.0, "end": 104.0, "text": "Not plenty.", "_edit_id": "e1", "speaker_id": "s1"}]
    two = [{"t": 101.0, "n": 20, "again": False}, {"t": 107.0, "n": 20, "again": True}]
    assert [c["key"] for c in nc.candidates(two, segs)] == ["heard|107.0|20"]          # the one heard twice stays
    assert nc.candidates([{"t": 107.1, "n": 20}], segs, dismissed={"heard|107.0|20"}) == []   # a second listen
    assert nc.candidates(two, segs, rolls=[(103.0, 25), (103.0, 20)]) == []            # total 25, die 20
    assert len(nc.candidates([{"t": 101.0, "n": 20}, {"t": 130.0, "n": 20}], segs)) == 2
