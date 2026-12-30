"""v2.87: the older copies of a transcript (transcript_edit_history: one every few minutes while you edit, to go back to) are kept
packed. They were 1.2 of a 1.76 GB database; packed they take about a sixth. Nothing is left out: unpacked it is the same text to the
letter. The transcripts themselves, every version with its own settings, stay as they are. Qt-free."""
import hashlib
import shutil
import sqlite3
import time
import zlib
from pathlib import Path

MARK = b"zlib1:"


def pack(text):
    return MARK + zlib.compress(str(text).encode("utf-8", "surrogatepass"), 6)


def unpack(value):
    """The text of a kept copy, packed or not (copies from before v2.87 are plain text until they are packed)."""
    if isinstance(value, (bytes, bytearray, memoryview)):
        value = bytes(value)
        if not value.startswith(MARK):
            raise ValueError("This kept copy is packed in a way this version does not know.")
        return zlib.decompress(value[len(MARK):]).decode("utf-8", "surrogatepass")
    return value


def waiting(conn):
    """(how many copies are not packed yet, their size in bytes)."""
    n, size = conn.execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(segments_json)), 0) FROM transcript_edit_history "
                           "WHERE typeof(segments_json)='text'").fetchone()
    return int(n), int(size)


def _sum_of(text):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def _sound(conn):
    return conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"


def pack_copies(db_path, backups_dir, usage=shutil.disk_usage, step=lambda text: None):
    """Pack every copy that is not packed yet. First a whole copy of the database goes to the backups folder and is checked; then all
    copies are packed in one go (all or none), each unpacked again and compared; then the file is made smaller.
    -> {"copies", "before", "after" (bytes of the file), "backup"}. Raises, with the database as it was, when anything is not right."""
    db_path, backups_dir = Path(db_path), Path(backups_dir)
    backups_dir.mkdir(parents=True, exist_ok=True)
    before = db_path.stat().st_size
    for place, need in ((backups_dir, before * 2.2), (db_path.parent, before * 1.2)):
        if usage(place).free < need:
            raise OSError(f"Not enough room on the disk of {place}: about {need / 1e9:.1f} GB is needed for the backup and the work. Nothing was changed.")
    conn = sqlite3.connect(db_path, timeout=10, isolation_level=None)
    try:
        backup = backups_dir / f"{db_path.stem}_before_packing_{time.strftime('%Y-%m-%d_%H%M%S')}.sqlite3"
        copy = sqlite3.connect(backup)
        step("step 1 of 4: a backup of the database")
        try:
            conn.backup(copy)
            count = "SELECT COUNT(*) FROM transcript_edit_history"
            if not _sound(copy) or copy.execute(count).fetchone()[0] != conn.execute(count).fetchone()[0]:
                raise OSError("The backup copy is not right. Nothing was changed.")
        finally:
            copy.close()
        sums = {}
        conn.execute("BEGIN IMMEDIATE")
        try:
            ids = [r[0] for r in conn.execute("SELECT id FROM transcript_edit_history WHERE typeof(segments_json)='text' ORDER BY rowid")]
            for n, cid in enumerate(ids, 1):
                if n % 20 == 1:
                    step(f"step 2 of 4: packing copy {n} of {len(ids)}")
                text = conn.execute("SELECT segments_json FROM transcript_edit_history WHERE id=?", (cid,)).fetchone()[0]
                small = pack(text)
                if unpack(small) != text:
                    raise ValueError("A copy did not come out of the packing the same. Nothing was changed.")
                sums[cid] = _sum_of(text)
                conn.execute("UPDATE transcript_edit_history SET segments_json=? WHERE id=?", (small, cid))
            step("step 3 of 4: comparing the copies")
            for cid, was in sums.items():   # once more, now as they are in the database
                if _sum_of(unpack(conn.execute("SELECT segments_json FROM transcript_edit_history WHERE id=?", (cid,)).fetchone()[0])) != was:
                    raise ValueError("A copy in the database is not the same after packing. Nothing was changed.")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        step("step 4 of 4: making the file smaller")
        conn.execute("VACUUM")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if not _sound(conn):
            raise OSError(f"The database does not pass its check after packing. The copy from before is {backup}.")
    finally:
        conn.close()
    return {"copies": len(sums), "before": before, "after": db_path.stat().st_size, "backup": str(backup)}
