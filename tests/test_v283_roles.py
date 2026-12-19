"""v2.83: roles left Unknown are offered from the other sessions. Made-up people."""
import json

from app.database import Database
from test_v264_usability import app   # noqa: F401  (a fixture)


def _run(db, rec, mapping):
    segs = [{"start": 0.0, "end": 1.0, "text": "hi", "speaker_id": k, "speaker_confirmed": False, "words": []} for k in mapping]
    run = db.save_transcript(rec, "en", "t", "x", json.dumps(segs)); db.update_transcript_run(run, "x", json.dumps(segs), json.dumps(mapping)); return run


def test_filling_roles(app, tmp_path):   # noqa: F811
    from app.transcript_editor import TranscriptEditor
    db = Database(str(tmp_path / "t.sqlite3")); camp = db.create_campaign("One", "", ""); camp = camp if isinstance(camp, str) else db.campaigns()[0]["id"]
    recs = []
    for n in range(3):
        f = tmp_path / f"{n}.wav"; f.write_bytes(b"x"); db.add_recording(camp, str(f))
    recs = [r["id"] for r in db.recordings(camp)]
    role = lambda r, p: {"role": r, "player": p, "player_nicknames": "", "character": "", "include_in_notes": True}
    _run(db, recs[0], {"S0": role("DM", "Robin"), "S1": role("Player", "Sam")}); _run(db, recs[1], {"S0": role("DM", "robin"), "S1": role("Unknown", "Jo")})
    run = _run(db, recs[2], {"S0": role("Unknown", "Robin"), "S1": role("Guest", "Sam"), "S2": role("Unknown", "Jo"), "S3": role("Unknown", "")})
    assert db.roles_of_players(run) == {"robin": "DM", "sam": "Player"}
    row = db.conn.execute("SELECT * FROM transcript_runs WHERE id=?", (run,)).fetchone()
    ed = TranscriptEditor({k: row[k] for k in row.keys()}, backup_dir=str(tmp_path), name_db=db, campaign_id=camp)
    try:
        roles = lambda: {ed.mapping_table.item(r, 0).text(): ed.mapping_table.cellWidget(r, 1).currentText() for r in range(ed.mapping_table.rowCount())}
        import time
        before, end = roles(), time.time() + 5
        while ed.roles_btn.isHidden() and time.time() < end:
            app.processEvents()
        assert roles() == before and not ed.roles_btn.isHidden()   # only said
        ed.fill_roles()
        assert roles()["S0"] == "DM" and roles()["S1"] == "Guest" and roles()["S2"] == "Unknown" and ed.roles_btn.isHidden()   # a role you set stays
        assert ed._values_raw()[2]["S0"]["role"] == "DM"
    finally:
        ed._discard_unsaved = True; ed.reject(); db.close()
