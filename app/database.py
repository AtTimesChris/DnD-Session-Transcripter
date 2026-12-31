import contextlib
import sqlite3
import json
import re
from pathlib import Path
from datetime import datetime, timezone
import uuid

from .activity_log import log_saves, result as log_result
from .file_names import apart
from .roll_refresh import VERSION_KEY

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS campaigns (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    game_system TEXT DEFAULT '',
    description TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    obsidian_relative_path TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS recordings (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    original_path TEXT NOT NULL,
    stored_path TEXT DEFAULT '',
    filename TEXT NOT NULL,
    file_size INTEGER NOT NULL DEFAULT 0,
    file_modified TEXT DEFAULT '',
    duration_seconds REAL,
    imported_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Imported',
    error TEXT DEFAULT '',
    UNIQUE(campaign_id, original_path)
);

-- the queue from before processing_tasks: since v2.151 nothing reads or writes it; rows that are there stay
CREATE TABLE IF NOT EXISTS processing_jobs (
    id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    stage TEXT NOT NULL DEFAULT 'Queued',
    progress REAL NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_error TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS processing_tasks (
    id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    task_type TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'Queued',
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_error TEXT NOT NULL DEFAULT ''
);


-- From before a recording could have several versions (transcript_runs). Since v2.148.4 nothing is written here any more: it was a second copy of the
-- newest version at every save. Old rows stay; get_transcript and the start read them only for a recording without a version.
CREATE TABLE IF NOT EXISTS transcripts (
    id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    language TEXT DEFAULT '',
    model_name TEXT DEFAULT '',
    text_content TEXT NOT NULL DEFAULT '',
    segments_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    UNIQUE(recording_id)
);

CREATE TABLE IF NOT EXISTS vault_notes (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    relative_path TEXT NOT NULL,
    title TEXT NOT NULL,
    note_type TEXT DEFAULT 'Other',
    content_hash TEXT NOT NULL,
    note_content TEXT NOT NULL DEFAULT '',
    indexed_at TEXT NOT NULL,
    UNIQUE(campaign_id, relative_path)
);

CREATE TABLE IF NOT EXISTS transcript_runs (
    id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    language TEXT DEFAULT '',
    model_name TEXT DEFAULT '',
    device TEXT DEFAULT 'cpu',
    compute_type TEXT DEFAULT 'int8',
    text_content TEXT NOT NULL DEFAULT '',
    segments_json TEXT NOT NULL DEFAULT '[]',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    speaker_map_json TEXT NOT NULL DEFAULT '{}',
    raw_text_content TEXT NOT NULL DEFAULT '',
    raw_segments_json TEXT NOT NULL DEFAULT '[]',
    segment_count INTEGER NOT NULL DEFAULT -1,
    reviewed_count INTEGER NOT NULL DEFAULT 0,
    sample_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transcript_edit_events (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES transcript_runs(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    segment_id TEXT DEFAULT '',
    before_value TEXT DEFAULT '',
    after_value TEXT DEFAULT '',
    edited_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transcript_edit_history (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES transcript_runs(id) ON DELETE CASCADE,
    text_content TEXT NOT NULL DEFAULT '',
    segments_json TEXT NOT NULL DEFAULT '[]',
    speaker_map_json TEXT NOT NULL DEFAULT '{}',
    edited_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entity_candidates (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    entity_name TEXT NOT NULL,
    entity_type TEXT NOT NULL DEFAULT 'Unknown',
    source_note TEXT DEFAULT '',
    confidence TEXT DEFAULT 'Needs review',
    canonical_name TEXT DEFAULT '',
    UNIQUE(campaign_id, entity_name, entity_type, source_note)
);

CREATE TABLE IF NOT EXISTS reference_sources (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    source_path TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_category TEXT NOT NULL DEFAULT 'General reference',
    content_text TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    indexed_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(campaign_id, source_path)
);

CREATE TABLE IF NOT EXISTS reference_terms (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES reference_sources(id) ON DELETE CASCADE,
    term TEXT NOT NULL,
    approved_for_whisper INTEGER NOT NULL DEFAULT 0,
    source_category TEXT NOT NULL DEFAULT 'General reference',
    UNIQUE(campaign_id, source_id, term)
);

CREATE TABLE IF NOT EXISTS campaign_facts (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    entity_name TEXT NOT NULL DEFAULT '',
    fact_text TEXT NOT NULL,
    discovery_status TEXT NOT NULL DEFAULT 'Unknown',
    approved_for_export INTEGER NOT NULL DEFAULT 0,
    source_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);


CREATE TABLE IF NOT EXISTS campaign_dictionary (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    canonical_name TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '',
    also_known_as TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'Character / campaign name',
    source TEXT NOT NULL DEFAULT 'Manual',
    approved_for_whisper INTEGER NOT NULL DEFAULT 1,
    source_url TEXT NOT NULL DEFAULT '',
    last_refreshed TEXT NOT NULL DEFAULT '',
    import_status TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(campaign_id, canonical_name)
);

CREATE TABLE IF NOT EXISTS campaign_mishearings (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    heard_text TEXT NOT NULL,
    intended_text TEXT NOT NULL,
    source_session TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Candidate',
    created_at TEXT NOT NULL,
    UNIQUE(campaign_id, heard_text, intended_text, source_session)
);

CREATE TABLE IF NOT EXISTS speaker_voiceprints (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    run_id TEXT NOT NULL DEFAULT '',
    person TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'Player',
    vector_json TEXT NOT NULL,
    seconds REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- v2.46: words you chose in Correct names (and names added from it): never offered as a misspelling again when
-- "Hide words that are already a name" is ticked
CREATE TABLE IF NOT EXISTS name_review_kept (
    campaign_id TEXT NOT NULL,
    word TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(campaign_id, word)
);

-- v2.30.2: "Skip in this transcript" decisions of the name-correction pass (this transcript only).
CREATE TABLE IF NOT EXISTS name_review_run_skips (
    run_id TEXT NOT NULL,
    heard_text TEXT NOT NULL,
    intended_text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(run_id, heard_text, intended_text)
);

-- v2.31: pyannote speaker turns of the latest speaker identification, so later fixes
-- (re-transcribed ranges) can be labelled from the same turns.
CREATE TABLE IF NOT EXISTS diarization_turns (
    run_id TEXT PRIMARY KEY,
    turns_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- v2.65: pyannote's own voice groups (turns in its cluster labels) and each group's voice embedding, so voiceprints can
-- be saved again from the lines you mark Reviewed without running speaker identification again.
CREATE TABLE IF NOT EXISTS diarization_voices (
    run_id TEXT PRIMARY KEY,
    turns_json TEXT NOT NULL,
    centroids_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- v2.82: the voice fingerprint of a line (line_voice), by its place in the recording in milliseconds, so it is made once and
-- serves every version of the transcript. Only sound is in it, never who it is.
CREATE TABLE IF NOT EXISTS line_voices (
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY(recording_id, start_ms, end_ms)
);

-- v2.83: where two people talk at once in a recording (crosstalk), from speaker identification: [[start, end], ...] in seconds
CREATE TABLE IF NOT EXISTS recording_overlaps (
    recording_id TEXT PRIMARY KEY REFERENCES recordings(id) ON DELETE CASCADE,
    spans_json TEXT NOT NULL
);

-- v2.83: who speaks when in a recording with the overlaps left in, from speaker identification: [[start, end, voice group], ...]
CREATE TABLE IF NOT EXISTS recording_turns (
    recording_id TEXT PRIMARY KEY REFERENCES recordings(id) ON DELETE CASCADE,
    turns_json TEXT NOT NULL
);

-- v2.34: a dated summary of a D&D Beyond character per refresh (level, HP, AC estimate, spells, items),
-- so session notes can use the sheet as it was and changes between refreshes can be shown.
CREATE TABLE IF NOT EXISTS character_snapshots (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    ddb_id TEXT NOT NULL,
    character_name TEXT NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL,
    last_checked TEXT NOT NULL DEFAULT '',
    summary_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_character_snapshots ON character_snapshots(campaign_id, ddb_id, fetched_at);

-- v2.37: which character each player plays in a campaign (for the roll finder).
CREATE TABLE IF NOT EXISTS player_characters (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    player TEXT NOT NULL,
    character_name TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(campaign_id, player)
);

-- v2.89: the people of a campaign (the People window): what had no place of its own. The character someone plays now stays in
-- player_characters, the character's other names and D&D Beyond link in campaign_dictionary.
CREATE TABLE IF NOT EXISTS people (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    player TEXT NOT NULL COLLATE NOCASE,
    role TEXT NOT NULL DEFAULT 'Player',
    nicknames TEXT NOT NULL DEFAULT '',
    other_characters TEXT NOT NULL DEFAULT '',
    hidden INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(campaign_id, player)
);

-- v2.135: who was in which session with which character, only where you set it by hand (people.attendance works out the rest).
CREATE TABLE IF NOT EXISTS session_cast (
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    player TEXT NOT NULL COLLATE NOCASE,
    here INTEGER NOT NULL DEFAULT 1,
    character_name TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(recording_id, player)
);

-- v2.39: the roll finder's results per transcript version (for session and campaign player stats), and the
-- corrections the user made in it (pass / fail, who took damage).
CREATE TABLE IF NOT EXISTS roll_log (
    run_id TEXT PRIMARY KEY,
    saved_at TEXT NOT NULL,
    rows_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS roll_overrides (
    run_id TEXT NOT NULL,
    row_key TEXT NOT NULL,
    field TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY(run_id, row_key, field)
);

-- v2.46: when each roll finder choice was made (for "Your changes…": spot a list changed by accident)
CREATE TABLE IF NOT EXISTS roll_override_times (
    run_id TEXT NOT NULL,
    row_key TEXT NOT NULL,
    field TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    PRIMARY KEY(run_id, row_key, field)
);

-- v2.71: notable quotes: a transcript line you chose to keep (its words as they were then), who said it, and a note
-- on what was going on. Tied to the recording, so a quote stays when the session is transcribed again.
CREATE TABLE IF NOT EXISTS quotes (
    id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL,
    run_id TEXT NOT NULL DEFAULT '',
    edit_id TEXT NOT NULL DEFAULT '',
    start_time REAL NOT NULL DEFAULT 0,
    end_time REAL NOT NULL DEFAULT 0,
    speaker_id TEXT NOT NULL DEFAULT '',
    speaker_name TEXT NOT NULL DEFAULT '',
    quote_text TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quotes_recording ON quotes(recording_id);

CREATE TABLE IF NOT EXISTS session_events (
    id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL,
    start_time REAL NOT NULL DEFAULT 0,
    end_time REAL NOT NULL DEFAULT 0,
    title TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_session_events_recording ON session_events(recording_id);

-- v2.83: what happened, as points in order. state: suggested / kept / dismissed; touched: you changed it, so a new
-- suggestion never replaces it. line_ids: JSON list of the transcript lines it came from
CREATE TABLE IF NOT EXISTS ddb_rolls (
    campaign_id TEXT NOT NULL,
    id TEXT NOT NULL,
    at REAL NOT NULL,
    roll_json TEXT NOT NULL,
    PRIMARY KEY (campaign_id, id)
);

CREATE TABLE IF NOT EXISTS session_points (
    id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL,
    start_time REAL NOT NULL DEFAULT 0,
    end_time REAL NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'Other',
    who TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'suggested',
    source TEXT NOT NULL DEFAULT 'transcript',
    touched INTEGER NOT NULL DEFAULT 0,
    line_ids TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_session_points_recording ON session_points(recording_id);

CREATE TABLE IF NOT EXISTS quests (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    name TEXT NOT NULL,
    giver TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Open',
    started_recording TEXT NOT NULL DEFAULT '',
    finished_recording TEXT NOT NULL DEFAULT '',
    started_at REAL NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quests_campaign ON quests(campaign_id);

CREATE TABLE IF NOT EXISTS app_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_recordings_campaign ON recordings(campaign_id);
CREATE INDEX IF NOT EXISTS idx_jobs_stage ON processing_jobs(stage);
-- v2.80.2: every autosave looks up the run's last snapshot and edit events; without these each lookup read the whole table
CREATE INDEX IF NOT EXISTS idx_edit_history_run ON transcript_edit_history(run_id);
CREATE INDEX IF NOT EXISTS idx_edit_events_run ON transcript_edit_events(run_id);
-- the word counts per book read every book name without it: about 1.6 s on each editor and roll finder opening
CREATE INDEX IF NOT EXISTS idx_reference_terms_source ON reference_terms(source_id, approved_for_whisper);
"""

# Campaign-specific review candidates come from real sessions, so they live in a local file
# (data/ is never uploaded). Without the file, nothing is seeded.
CANDIDATES_FILE = Path(__file__).resolve().parent.parent / "data" / "witchlight_candidates.json"


def _local_witchlight_candidates():
    try:
        rows = json.loads(CANDIDATES_FILE.read_text(encoding="utf-8"))
        return [(str(heard), str(intended), str(session)) for heard, intended, session in rows]
    except (OSError, ValueError, TypeError):
        return []

# Snapshots of the full transcript are only taken when the last one is older than this.
HISTORY_SNAPSHOT_INTERVAL_SECONDS = 120


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _unique_casefold(values):
    seen, result = set(), []
    for value in values:
        text = str(value or "").strip()
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


@log_saves
class Database:
    def __init__(self, db_path: str, startup: bool = True):
        """Open the database.

        startup=True (the application's main connection) creates/migrates the
        schema and runs crash recovery. Worker threads must pass startup=False:
        otherwise opening a second connection re-queues jobs that are genuinely
        running and repeats every migration.
        """
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, timeout=15)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA busy_timeout = 15000")
        if startup:
            try:
                # WAL lets the editor's background autosave write while the UI reads.
                self.conn.execute("PRAGMA journal_mode = WAL")
            except sqlite3.DatabaseError:
                pass
            self._create_and_migrate()
            self._recover_interrupted_work()

    # ------------------------------------------------------------------ startup
    def _create_and_migrate(self):
        self.conn.executescript(SCHEMA)
        # Additive migrations for databases created by earlier builds.
        rec_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(recordings)")}
        if "position" not in rec_cols:
            self.conn.execute("ALTER TABLE recordings ADD COLUMN position INTEGER")
            # Existing recordings keep a stable manual order, starting from the order they were imported.
            for (campaign_id,) in self.conn.execute("SELECT DISTINCT campaign_id FROM recordings").fetchall():
                ids = [r[0] for r in self.conn.execute("SELECT id FROM recordings WHERE campaign_id=? ORDER BY imported_at ASC, rowid ASC", (campaign_id,)).fetchall()]
                for n, rid in enumerate(ids, 1):
                    self.conn.execute("UPDATE recordings SET position=? WHERE id=?", (n, rid))
            self.conn.commit()
        for col in ("display_title", "played_on"):   # v2.66: session title and the day it was played ('' = not set)
            if col not in rec_cols:
                self.conn.execute(f"ALTER TABLE recordings ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(vault_notes)")}
        if "note_content" not in cols:
            self.conn.execute("ALTER TABLE vault_notes ADD COLUMN note_content TEXT NOT NULL DEFAULT ''")
        run_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(transcript_runs)")}
        for col, definition in (("raw_text_content", "TEXT NOT NULL DEFAULT ''"),
                                ("raw_segments_json", "TEXT NOT NULL DEFAULT '[]'"),
                                ("segment_count", "INTEGER NOT NULL DEFAULT -1"),
                                ("reviewed_count", "INTEGER NOT NULL DEFAULT 0"),
                                ("sample_count", "INTEGER NOT NULL DEFAULT 0")):
            if col not in run_cols:
                self.conn.execute(f"ALTER TABLE transcript_runs ADD COLUMN {col} {definition}")
        ref_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(reference_sources)")}
        if "metadata_json" not in ref_cols:
            self.conn.execute("ALTER TABLE reference_sources ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'")
        if "use_level" not in ref_cols:   # v2.47: Campaign book / Rules / Other / Off ('' = the default)
            self.conn.execute("ALTER TABLE reference_sources ADD COLUMN use_level TEXT NOT NULL DEFAULT ''")
        quote_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(quotes)")}
        if quote_cols and "said_as" not in quote_cols:   # v2.73: 'character' / 'table' ('' = not chosen: guessed)
            self.conn.execute("ALTER TABLE quotes ADD COLUMN said_as TEXT NOT NULL DEFAULT ''")
        if "keep_reviewed" not in {r[1] for r in self.conn.execute("PRAGMA table_info(processing_tasks)")}:   # v2.153: asked when it is queued
            self.conn.execute("ALTER TABLE processing_tasks ADD COLUMN keep_reviewed TEXT")
        dict_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(campaign_dictionary)")}
        # v2.36: also_known_as = other real names of the same entry (Creeping Lyn for Endelyn Moongrave). The old
        # aliases column keeps its data and meaning: wrong spellings that should become the canonical name.
        for col, definition in (("source_url", "TEXT NOT NULL DEFAULT ''"), ("last_refreshed", "TEXT NOT NULL DEFAULT ''"), ("import_status", "TEXT NOT NULL DEFAULT ''"),
                                ("also_known_as", "TEXT NOT NULL DEFAULT ''")):
            if col not in dict_cols:
                self.conn.execute(f"ALTER TABLE campaign_dictionary ADD COLUMN {col} {definition}")
        snap_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(character_snapshots)")}
        if snap_cols and "payload_z" not in snap_cols:   # v2.81: the whole D&D Beyond character data, compressed
            self.conn.execute("ALTER TABLE character_snapshots ADD COLUMN payload_z BLOB")
        self.conn.commit()
        # Preserve the original Phase 2 transcript as the first comparable run.
        old = self.conn.execute("SELECT t.* FROM transcripts t LEFT JOIN transcript_runs v ON v.recording_id=t.recording_id WHERE v.id IS NULL").fetchall()
        with self.conn:
            for row in old:
                self.conn.execute(
                    "INSERT INTO transcript_runs(id,recording_id,language,model_name,device,compute_type,text_content,segments_json,metadata_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (str(uuid.uuid4()), row['recording_id'], row['language'], row['model_name'], 'cpu', 'int8', row['text_content'], row['segments_json'], '{"legacy_phase2":true}', row['created_at'])
                )
            self.conn.execute("UPDATE transcript_runs SET raw_text_content=text_content WHERE raw_text_content=''")
            self.conn.execute("UPDATE transcript_runs SET raw_segments_json=segments_json WHERE raw_segments_json='[]'")

    def _recover_interrupted_work(self):
        stamp = now_iso()
        with self.conn:
            self.conn.execute(
                "UPDATE processing_tasks SET stage='Queued', updated_at=?, last_error='Re-queued after application restart' WHERE stage='Running'",
                (stamp,))
            self.conn.execute("UPDATE recordings SET status='Imported' WHERE status='Processing'")
            # Review candidates are retained for the user to approve, never applied automatically.
            for campaign in self.conn.execute("SELECT id FROM campaigns WHERE lower(name) LIKE '%witchlight%'").fetchall():
                self._seed_witchlight(campaign["id"], stamp)

    def _seed_witchlight(self, campaign_id, stamp):
        for heard, intended, source_session in _local_witchlight_candidates():
            self.conn.execute(
                "INSERT OR IGNORE INTO campaign_mishearings(id,campaign_id,heard_text,intended_text,source_session,status,created_at) VALUES(?,?,?,?,?,'Candidate',?)",
                (str(uuid.uuid4()), campaign_id, heard, intended, source_session, stamp))

    def close(self):
        self.conn.close()

    # ---------------------------------------------------------------- campaigns
    def campaigns(self):
        return self.conn.execute(
            "SELECT c.*, COUNT(DISTINCT r.id) AS recording_count "
            "FROM campaigns c LEFT JOIN recordings r ON r.campaign_id=c.id "
            "GROUP BY c.id ORDER BY c.name COLLATE NOCASE"
        ).fetchall()

    def create_campaign(self, name, game_system="", description=""):
        stamp = now_iso()
        cid = str(uuid.uuid4())
        with self.conn:
            self.conn.execute(
                "INSERT INTO campaigns(id,name,game_system,description,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?)",
                (cid, name.strip(), game_system.strip(), description.strip(), stamp, stamp)
            )
            if "witchlight" in name.casefold():
                self._seed_witchlight(cid, stamp)
        return cid

    def update_campaign(self, cid, name, game_system, description):
        with self.conn:
            self.conn.execute(
                "UPDATE campaigns SET name=?, game_system=?, description=?, updated_at=? WHERE id=?",
                (name.strip(), game_system.strip(), description.strip(), now_iso(), cid)
            )

    def campaign_contents(self, cid):
        """v2.149: what goes with a campaign: {"sessions", "versions", "reviewed"}."""
        runs = [r for rec in self.recordings(cid) for r in self.transcript_runs(rec["id"])]
        return {"sessions": len(self.recordings(cid)), "versions": len(runs), "reviewed": sum(int(r["reviewed_count"] or 0) for r in runs)}

    def delete_campaign(self, cid):
        with self.conn:   # v2.155: its sessions first: their roll choices, quotes and events stayed behind
            for rec in [r[0] for r in self.conn.execute("SELECT id FROM recordings WHERE campaign_id=?", (cid,)).fetchall()]:
                self._drop_recording(rec, [r[0] for r in self.conn.execute("SELECT id FROM transcript_runs WHERE recording_id=?", (rec,)).fetchall()])
            self._drop_rows("campaign_id", cid)
            self.conn.execute("DELETE FROM campaigns WHERE id=?", (cid,))

    def get_campaign(self, cid):
        return self.conn.execute("SELECT * FROM campaigns WHERE id=?", (cid,)).fetchone()

    def get_recording(self, recording_id):
        return self.conn.execute("SELECT * FROM recordings WHERE id=?", (recording_id,)).fetchone()

    # ---- one transcript version (v2.151: asked here, not in the windows)
    def run(self, run_id, *columns):
        """The row of a version (only these columns of it), or None."""
        return self.conn.execute(f"SELECT {', '.join(columns) or '*'} FROM transcript_runs WHERE id=?", (run_id,)).fetchone()

    def run_owner(self, run_id):
        """Whose version it is: recording_id, campaign_id, filename; or None."""
        return self.conn.execute("SELECT r.id AS recording_id, r.campaign_id, r.filename FROM transcript_runs t JOIN recordings r ON r.id=t.recording_id "
                                 "WHERE t.id=?", (run_id,)).fetchone()

    def all_runs(self):
        """Every version of every recording without its lines, newest first."""
        return self.conn.execute("SELECT id, recording_id, created_at, segment_count, reviewed_count FROM transcript_runs ORDER BY created_at DESC, rowid DESC").fetchall()

    def newest_runs(self, campaign_id):
        """The newest version of each recording of a campaign, without its lines, with the file's name."""
        best = {}
        for r in self.conn.execute("SELECT r.id AS recording_id, r.filename, t.id, t.segment_count, t.reviewed_count FROM recordings r JOIN transcript_runs t ON t.recording_id=r.id "
                                   "WHERE r.campaign_id=? ORDER BY t.created_at DESC, t.rowid DESC", (campaign_id,)):
            best.setdefault(r["recording_id"], r)
        return list(best.values())

    def best_run(self, recording_id):
        """The version that stands for a session: the one with most Reviewed lines, the newest of those; None without a transcript. (Identify speakers
        in the queue takes the newest on purpose: with "Both" that is the one just made. The phone puts an open one first.)"""
        best = max(self.run_stats_list(recording_id), key=lambda r: r["reviewed"], default=None)   # newest first, and max keeps the first
        return self.run(best["id"]) if best else None

    def save_line_ids(self, run_id, segments):
        """The same lines with the ids they were given (line_voice.give_ids): no text, time or speaker of a line is changed."""
        with self.conn:
            self.conn.execute("UPDATE transcript_runs SET segments_json=? WHERE id=?", (json.dumps(segments, ensure_ascii=False), run_id))

    def recordings(self, campaign_id):
        """last_error: why the last transcription of it failed ("" when it did not)."""
        return self.conn.execute(
            "SELECT r.*, (SELECT CASE WHEN t.stage='Failed' THEN t.last_error ELSE '' END FROM processing_tasks t "
            "WHERE t.recording_id=r.id AND t.task_type='transcribe' ORDER BY t.created_at DESC, t.rowid DESC LIMIT 1) AS last_error "
            "FROM recordings r WHERE r.campaign_id=? ORDER BY COALESCE(r.position, 1000000000), r.rowid",
            (campaign_id,)
        ).fetchall()

    def add_recording(self, campaign_id, path):
        p = Path(path)
        stat = p.stat()
        rid = str(uuid.uuid4())
        stamp = now_iso()
        modified = datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(timespec="seconds")
        try:
            with self.conn:
                position = (self.conn.execute("SELECT COALESCE(MAX(position),0) FROM recordings WHERE campaign_id=?", (campaign_id,)).fetchone()[0] or 0) + 1
                self.conn.execute(
                    "INSERT INTO recordings(id,campaign_id,original_path,filename,file_size,file_modified,imported_at,status,position) "
                    "VALUES(?,?,?,?,?,?,?,'Imported',?)",
                    (rid, campaign_id, str(p.resolve()), p.name, stat.st_size, modified, stamp, position)
                )
            return True, rid
        except sqlite3.IntegrityError:
            return False, None

    def set_recording_order(self, campaign_id, ordered_ids):
        with self.conn:
            for n, rid in enumerate(ordered_ids, 1):
                self.conn.execute("UPDATE recordings SET position=? WHERE id=? AND campaign_id=?", (n, rid, campaign_id))

    def move_recordings(self, campaign_id, ids, delta):
        """Move the given recordings up (delta<0) or down (delta>0) one place, keeping their relative order."""
        order = [r["id"] for r in self.recordings(campaign_id)]
        chosen = set(ids)
        seq = range(len(order)) if delta < 0 else range(len(order) - 1, -1, -1)
        for i in seq:
            j = i + (-1 if delta < 0 else 1)
            if order[i] in chosen and 0 <= j < len(order) and order[j] not in chosen:
                order[i], order[j] = order[j], order[i]
        self.set_recording_order(campaign_id, order)

    @staticmethod
    def _natural_key(name):
        return [int(t) if t.isdigit() else t.casefold() for t in re.split(r"(\d+)", name or "")]

    def sort_recordings_by_name(self, campaign_id):
        rows = sorted(self.recordings(campaign_id), key=lambda r: self._natural_key(r["filename"]))
        self.set_recording_order(campaign_id, [r["id"] for r in rows])

    def task_stage(self, recording_id, task_type):
        """'Running', 'Queued' or None."""
        row = self.conn.execute("SELECT stage FROM processing_tasks WHERE recording_id=? AND task_type=? AND stage IN ('Queued','Running') ORDER BY stage DESC LIMIT 1",
                                (recording_id, task_type)).fetchone()
        return row[0] if row else None

    def change_keep_reviewed(self, recording_id, answer):
        """v2.153: another answer for a transcription that is still waiting in the queue. -> True when it changed."""
        if answer is None:
            return False
        with self.conn:
            return self.conn.execute("UPDATE processing_tasks SET keep_reviewed=? WHERE recording_id=? AND task_type='transcribe' AND stage='Queued' AND COALESCE(keep_reviewed,'')<>?",
                                     (answer, recording_id, answer)).rowcount > 0

    def add_processing_task(self, recording_id, task_type, keep_reviewed=None):
        """Queue a task. v2.50: returns None (and adds nothing) when the same task for the same recording is already
        queued or running (pressing Transcribe twice queued a second transcription). keep_reviewed (v2.153): your answer to "Keep your Reviewed
        lines?", "yes" or "no"; None when there was nothing to ask."""
        if task_type not in {"transcribe", "diarize"}:
            raise ValueError("Unsupported processing task type.")
        if self.conn.execute("SELECT 1 FROM processing_tasks WHERE recording_id=? AND task_type=? AND stage IN ('Queued','Running')",
                             (recording_id, task_type)).fetchone():
            return None
        stamp=now_iso(); task_id=str(uuid.uuid4())
        with self.conn:
            position=self.conn.execute("SELECT COALESCE(MAX(position),0)+1 FROM processing_tasks WHERE stage='Queued'").fetchone()[0]
            self.conn.execute("INSERT INTO processing_tasks(id,recording_id,task_type,stage,position,created_at,updated_at,keep_reviewed) VALUES(?,?,?,'Queued',?,?,?,?)",(task_id,recording_id,task_type,position,stamp,stamp,keep_reviewed))
        return task_id

    def queued_processing_tasks(self, include_history=True):
        where="" if include_history else "WHERE t.stage IN ('Queued','Running','Failed')"
        return self.conn.execute("SELECT t.*,r.filename,c.name AS campaign_name FROM processing_tasks t JOIN recordings r ON r.id=t.recording_id JOIN campaigns c ON c.id=r.campaign_id "+where+" ORDER BY CASE t.stage WHEN 'Running' THEN 0 WHEN 'Queued' THEN 1 WHEN 'Failed' THEN 2 ELSE 3 END,t.position,t.created_at").fetchall()

    def is_being_processed(self, recording_id):
        return self.conn.execute("SELECT 1 FROM processing_tasks WHERE recording_id=? AND stage='Running'", (recording_id,)).fetchone() is not None

    def next_processing_task(self):
        return self.conn.execute("SELECT * FROM processing_tasks WHERE stage='Queued' ORDER BY position,created_at LIMIT 1").fetchone()

    def update_processing_task(self, task_id, stage, error=''):
        with self.conn:
            self.conn.execute("UPDATE processing_tasks SET stage=?,last_error=?,updated_at=? WHERE id=?",(stage,error,now_iso(),task_id))

    def skip_identify_after(self, task_id, why):
        """v2.149: "Both": the transcription did not finish, so the Identify speakers queued after it would run on the version before it. -> how many set aside."""
        t = self.conn.execute("SELECT * FROM processing_tasks WHERE id=?", (task_id,)).fetchone()
        if t is None or t["task_type"] != "transcribe":
            return 0
        with self.conn:
            return self.conn.execute("UPDATE processing_tasks SET stage='Failed',last_error=?,updated_at=? WHERE recording_id=? AND task_type='diarize' AND stage='Queued' "
                                     "AND (created_at>? OR created_at=? AND rowid>(SELECT rowid FROM processing_tasks WHERE id=?))",
                                     (why, now_iso(), t["recording_id"], t["created_at"], t["created_at"], task_id)).rowcount

    def move_processing_task(self, task_id, direction):
        if direction not in {-1, 1}: raise ValueError("Direction must be -1 or 1.")
        row=self.conn.execute("SELECT id,position FROM processing_tasks WHERE id=? AND stage='Queued'",(task_id,)).fetchone()
        if not row:return False
        peers=self.conn.execute("SELECT id,position FROM processing_tasks WHERE stage='Queued' ORDER BY position,created_at").fetchall()
        index=next((i for i,item in enumerate(peers) if item["id"]==task_id),-1)
        other_index=index+direction
        if index<0 or other_index<0 or other_index>=len(peers):return False
        a,b=peers[index],peers[other_index]
        with self.conn:
            self.conn.execute("UPDATE processing_tasks SET position=? WHERE id=?",(b["position"],a["id"]))
            self.conn.execute("UPDATE processing_tasks SET position=? WHERE id=?",(a["position"],b["id"]))
        return True

    def remove_processing_task(self, task_id):
        """v2.50: take one queued or failed task out of the queue (a running one is never removed)."""
        with self.conn:
            cur=self.conn.execute("DELETE FROM processing_tasks WHERE id=? AND stage IN ('Queued','Failed')",(task_id,))
        return cur.rowcount>0

    def clear_pending_processing_tasks(self):
        with self.conn:
            cur=self.conn.execute("DELETE FROM processing_tasks WHERE stage IN ('Queued','Failed')")
        return cur.rowcount

    def clear_processing_task_history(self):
        with self.conn:
            cur=self.conn.execute("DELETE FROM processing_tasks WHERE stage IN ('Completed','Partial')")
        return cur.rowcount

    # -------------------------------------------------------------- transcripts
    def save_transcript(self, recording_id, language, model_name, text_content, segments_json,
                        device="cpu", compute_type="int8", metadata_json="{}"):
        stamp = now_iso()
        run_id = str(uuid.uuid4())
        try:
            metadata = json.loads(metadata_json or "{}")
        except Exception:
            metadata = {}
        partial = str(metadata.get("completion_status", "")).startswith("PARTIAL") or bool(metadata.get("stopped_early"))
        with self.conn:
            self.conn.execute(
                "INSERT INTO transcript_runs(id,recording_id,language,model_name,device,compute_type,text_content,segments_json,metadata_json,raw_text_content,raw_segments_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, recording_id, language, model_name, device, compute_type,
                 text_content, segments_json, metadata_json, text_content, segments_json, stamp)
            )
            self.conn.execute("UPDATE recordings SET status=? WHERE id=?", ("Partially transcribed" if partial else "Transcribed", recording_id))
        return run_id

    def get_transcript(self, recording_id):
        row = self.conn.execute("SELECT * FROM transcript_runs WHERE recording_id=? ORDER BY created_at DESC, rowid DESC LIMIT 1", (recording_id,)).fetchone()
        if row:
            return row
        return self.conn.execute("SELECT * FROM transcripts WHERE recording_id=?", (recording_id,)).fetchone()

    def run_stats_list(self, recording_id):
        """Every transcription of a recording, newest first, as dicts with its review counts
        (segments, reviewed, samples). Counts stored before r1 are computed once and cached."""
        out = []
        for row in self.conn.execute(
                "SELECT id, model_name, created_at, segment_count, reviewed_count, sample_count, "
                "length(coalesce(speaker_map_json, '{}')) > 2 AS has_speakers FROM transcript_runs "   # v2.47: Progress column
                "WHERE recording_id=? ORDER BY created_at DESC, rowid DESC", (recording_id,)).fetchall():
            counts = (row["segment_count"], row["reviewed_count"], row["sample_count"])
            if row["segment_count"] < 0:
                raw = self.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (row["id"],)).fetchone()[0]
                try:
                    segments = json.loads(raw or "[]")
                except Exception:
                    segments = []
                counts = self._segment_counts(segments)
                with self.conn:
                    self.conn.execute("UPDATE transcript_runs SET segment_count=?,reviewed_count=?,sample_count=? WHERE id=?", (*counts, row["id"]))
            out.append({"id": row["id"], "model": row["model_name"] or "", "created_at": row["created_at"] or "",
                        "segments": counts[0], "reviewed": counts[1], "samples": counts[2], "has_speakers": bool(row["has_speakers"])})
        return out

    @staticmethod
    def _segment_counts(segments):
        return (len(segments),
                sum(1 for s in segments if s.get("speaker_confirmed")),
                sum(1 for s in segments if s.get("confirmed_voice_sample")))

    def campaign_transcripts(self, campaign_id, all_versions=False):
        """v2.65 (Search transcripts): each recording's newest transcript version (or every version), in the
        recordings' order, as dicts run_id, recording_id, session, created_at, segments, speaker_map."""
        out = []
        for rec in self.recordings(campaign_id):
            runs = self.transcript_runs(rec["id"])
            for n, run in enumerate(runs if all_versions else runs[:1]):
                try:
                    segments = json.loads(run["segments_json"] or "[]")
                    smap = json.loads(run["speaker_map_json"] or "{}")
                except Exception:
                    segments, smap = [], {}
                name = Path(rec["filename"] or "").stem
                if all_versions and len(runs) > 1:
                    name += " · newest" if n == 0 else f" · {str(run['created_at'])[:16]}"
                out.append({"run_id": run["id"], "recording_id": rec["id"], "session": name,
                            "created_at": run["created_at"], "segments": segments, "speaker_map": smap})
        return out

    def transcript_runs(self, recording_id):
        return self.conn.execute("SELECT * FROM transcript_runs WHERE recording_id=? ORDER BY created_at DESC, rowid DESC", (recording_id,)).fetchall()

    def export_recording(self, recording_id):
        """Everything stored for one recording (v2.31.3), for the backup written before it is deleted."""
        rec = self.get_recording(recording_id)
        if not rec:
            return None
        runs = [self._all_of_run(r) for r in
                self.conn.execute("SELECT * FROM transcript_runs WHERE recording_id=? ORDER BY created_at", (recording_id,)).fetchall()]
        more = self._rows_of("recording_id", recording_id, ("transcript_runs", "transcripts", "session_points"))
        return {"recording": dict(rec), **more, "settings": self._meta_of(recording_id), "transcript_runs": runs, "session_points": self.session_points(recording_id), "recap": self.meta_get(f"recap|{recording_id}"),
                "transcripts": [dict(x) for x in self.conn.execute("SELECT * FROM transcripts WHERE recording_id=?", (recording_id,))]}

    def _all_of_run(self, r):
        run = dict(r)
        run["edit_events"] = [dict(x) for x in self.conn.execute("SELECT * FROM transcript_edit_events WHERE run_id=?", (r["id"],))]
        run["edit_history"] = self._unpacked(self.conn.execute("SELECT * FROM transcript_edit_history WHERE run_id=?", (r["id"],)))
        run["diarization_turns"] = self.diarization_turns(r["id"])
        run["name_review_run_skips"] = self.name_review_run_skips(r["id"])
        run.update(self._rows_of("run_id", r["id"], ("transcript_edit_events", "transcript_edit_history", "diarization_turns", "name_review_run_skips")))
        run["settings"] = self._meta_of(r["id"])
        return run

    def export_run(self, run_id):
        """v2.153: everything of one transcript version, for the copy written before it is deleted (put_back reads it)."""
        r = self.run(run_id)
        return None if r is None else {"recording": dict(self.get_recording(r["recording_id"])), "only_versions": True, "transcript_runs": [self._all_of_run(r)]}

    def put_back(self, data, campaign_id=None):
        """v2.153: a recording or a version from the copy made when it was deleted (export_recording, export_run). Nothing that is there is changed.
        campaign_id: where it goes when its own campaign is gone. -> {"name", "versions", "reviewed"}; ValueError says why not."""
        import base64
        from .packed import pack
        rec, runs = (data or {}).get("recording") if isinstance(data, dict) else None, (data or {}).get("transcript_runs") if isinstance(data, dict) else None
        if not isinstance(rec, dict) or not rec.get("id") or not rec.get("filename") or not isinstance(runs, list):
            raise ValueError("this file is no copy of a deleted recording or transcript version")
        there, stamp = self.get_recording(rec["id"]), now_iso()
        if data.get("only_versions"):
            if there is None:
                raise ValueError("the recording this version belongs to is not in the program; put that recording back first")
            if any(self.run(r["id"]) for r in runs):
                raise ValueError("this version is in the program already")
        else:
            if there is not None:
                raise ValueError("this recording is in the program already")
            if self.get_campaign(rec.get("campaign_id")) is None:
                if not campaign_id:
                    raise ValueError("its campaign is gone: choose a campaign first")
                rec = {**rec, "campaign_id": campaign_id}
            if self.conn.execute("SELECT 1 FROM recordings WHERE campaign_id=? AND original_path=?", (rec["campaign_id"], rec.get("original_path"))).fetchone():
                raise ValueError("the same audio file has been imported again since; delete that new entry first")
        tables = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        # the queue is not brought back, and the learned voices were not deleted
        left = {"recordings", "transcript_runs", "session_points", "diarization_turns", "name_review_run_skips", "processing_tasks", "processing_jobs", "speaker_voiceprints"}

        def put(table, rows):
            known = [c[1] for c in self.conn.execute(f'PRAGMA table_info("{table}")')]
            for row in rows or ():
                row = {k: base64.b64decode(v["base64"]) if isinstance(v, dict) and set(v) == {"base64"} else v for k, v in row.items() if k in known}
                self.conn.execute(f'INSERT OR IGNORE INTO "{table}"({",".join(row)}) VALUES({",".join("?" * len(row))})', tuple(row.values()))

        def rest(of):
            for table in sorted((tables & set(of)) - left):
                if isinstance(of[table], list):
                    put(table, of[table])
            put("app_metadata", [{"key": k, "value": v} for k, v in (of.get("settings") or {}).items()])
        with self.conn:
            if not data.get("only_versions"):
                put("recordings", [rec])
                put("session_points", [{"id": p.get("id"), "recording_id": rec["id"], "start_time": p.get("start"), "end_time": p.get("end"), "kind": p.get("kind"),
                                        "who": p.get("who"), "text": p.get("text"), "state": p.get("state"), "source": p.get("source"), "touched": int(bool(p.get("touched"))),
                                        "line_ids": json.dumps(p.get("lines") or []), "created_at": stamp} for p in data.get("session_points") or ()])
                if data.get("recap"):
                    put("app_metadata", [{"key": f"recap|{rec['id']}", "value": data["recap"]}])
            for run in runs:
                put("transcript_runs", [{**run, "recording_id": rec["id"]}])
                put("transcript_edit_events", run.get("edit_events"))
                put("transcript_edit_history", [{**h, "segments_json": pack(h.get("segments_json") or "[]")} for h in run.get("edit_history") or ()])
                if run.get("diarization_turns"):
                    put("diarization_turns", [{"run_id": run["id"], "turns_json": json.dumps(run["diarization_turns"]), "created_at": stamp}])
                put("name_review_run_skips", [{"run_id": run["id"], "heard_text": a, "intended_text": b, "created_at": stamp} for a, b in run.get("name_review_run_skips") or ()])
                rest(run)
            if not data.get("only_versions"):
                rest(data)
        return {"name": rec["filename"], "versions": len(runs), "reviewed": sum(int(r.get("reviewed_count") or 0) for r in runs)}

    def _rows_of(self, column, value, but=()):
        """v2.149: {table: its rows} of every table with this column (roll_log, roll_overrides, session_cast, quotes, ...), so a table made later is in
        the backup too. Bytes are written as base64."""
        import base64
        plain = lambda v: {"base64": base64.b64encode(v).decode("ascii")} if isinstance(v, bytes) else v
        out = {}
        for (table,) in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall():
            if table in but or column not in {c[1] for c in self.conn.execute(f'PRAGMA table_info("{table}")')}:
                continue
            rows = [{k: plain(r[k]) for k in r.keys()} for r in self.conn.execute(f'SELECT * FROM "{table}" WHERE {column}=?', (value,))]
            if rows:
                out[table] = rows
        return out

    def _meta_of(self, id_):
        """What app_metadata keeps for one recording or version ("missed_speech|<id>", "gaps_checked|<id>", ...)."""
        return {r[0]: r[1] for r in self.conn.execute("SELECT key,value FROM app_metadata WHERE instr(key, ?) > 0", (id_,))}

    def delete_recording(self, recording_id):
        """Remove one recording and everything stored for it: transcript versions, edit history, jobs, tasks,
        saved speaker turns and per-transcript skips. The audio file and learned voices are not touched."""
        run_ids = [r[0] for r in self.conn.execute("SELECT id FROM transcript_runs WHERE recording_id=?", (recording_id,)).fetchall()]
        with self.conn:
            self._drop_recording(recording_id, run_ids)
        return len(run_ids)

    def _drop_recording(self, recording_id, run_ids):
        """v2.155: every row of a recording and its versions, by column, so a table made later goes too (quotes, events, missed speech and the times of
        choices stayed behind). The learned voices stay. All of it is in the copy made before (_rows_of, _meta_of)."""
        for rid in run_ids:
            self._drop_rows("run_id", rid, but=("speaker_voiceprints", "quotes"))
        self._drop_rows("recording_id", recording_id)
        for id_ in (recording_id, *run_ids):
            self.conn.execute("DELETE FROM app_metadata WHERE substr(key, -length(?)) = ?", (f"|{id_}", f"|{id_}"))
        self.conn.execute("DELETE FROM recordings WHERE id=?", (recording_id,))

    def _drop_rows(self, column, value, but=()):
        """The rows with this value in every table that has the column."""
        for (table,) in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            if table not in but and column in {c[1] for c in self.conn.execute(f'PRAGMA table_info("{table}")')}:
                self.conn.execute(f'DELETE FROM "{table}" WHERE {column}=?', (value,))

    def delete_transcript_run(self, run_id):
        row = self.conn.execute("SELECT recording_id FROM transcript_runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            return False
        recording_id = row["recording_id"]
        count = self.conn.execute("SELECT COUNT(*) FROM transcript_runs WHERE recording_id=?", (recording_id,)).fetchone()[0]
        if count <= 1:
            raise ValueError("The last transcript version cannot be deleted.")
        with self.conn:
            self.conn.execute("DELETE FROM transcript_runs WHERE id=?", (run_id,))
            self.conn.execute("DELETE FROM name_review_run_skips WHERE run_id=?", (run_id,))
            self.conn.execute("DELETE FROM diarization_turns WHERE run_id=?", (run_id,))
            self.conn.execute("DELETE FROM diarization_voices WHERE run_id=?", (run_id,))
            self.conn.execute("DELETE FROM roll_log WHERE run_id=?", (run_id,))
            self.conn.execute("DELETE FROM roll_overrides WHERE run_id=?", (run_id,))
            self.conn.execute("DELETE FROM roll_override_times WHERE run_id=?", (run_id,))
        return True

    def _history_snapshot_due(self, run_id):
        last = self.conn.execute("SELECT edited_at FROM transcript_edit_history WHERE run_id=? ORDER BY rowid DESC LIMIT 1", (run_id,)).fetchone()
        if not last:
            return True
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(last["edited_at"]).astimezone(timezone.utc)).total_seconds()
        except (ValueError, TypeError):
            return True
        return age >= HISTORY_SNAPSHOT_INTERVAL_SECONDS

    def keep_history(self, run_id):
        """v2.147: the version as it is now, kept in its history, whenever the last one was."""
        from .packed import pack
        with self.conn:
            row = self.run(run_id)
            if row is not None:
                self.conn.execute("INSERT INTO transcript_edit_history(id,run_id,text_content,segments_json,speaker_map_json,edited_at) VALUES(?,?,?,?,?,?)",
                                  (str(uuid.uuid4()), run_id, row["text_content"], pack(row["segments_json"]), row["speaker_map_json"] or "{}", now_iso()))

    def last_change(self, run_id):
        """v2.153: when a version was last changed, or None: is an autosaved draft older than it?"""
        return self.conn.execute("SELECT MAX(at) FROM (SELECT MAX(edited_at) AS at FROM transcript_edit_events WHERE run_id=? "
                                 "UNION ALL SELECT MAX(edited_at) FROM transcript_edit_history WHERE run_id=?)", (run_id, run_id)).fetchone()[0]

    def update_transcript_run(self, run_id, text_content, segments_json, speaker_map_json="{}", force_snapshot=False):
        row = self.run(run_id)
        if not row:
            raise ValueError("Transcript run not found.")
        stamp = now_iso()
        from .json_parts import loads_list   # v2.82: in pieces, so the editor's window is not held up by its own save
        from .packed import pack   # v2.87
        old_segments = loads_list(row["segments_json"])
        new_segments = loads_list(segments_json)
        old_map = json.loads(row["speaker_map_json"] or "{}")
        new_map = json.loads(speaker_map_json or "{}")
        with self.conn:
            if (row["text_content"] != text_content or row["segments_json"] != segments_json or
                    (row["speaker_map_json"] or "{}") != (speaker_map_json or "{}")):
                # The per-field audit events below are always recorded. The full-copy
                # snapshot is throttled: autosaving every second would otherwise store
                # a complete copy of a multi-hour transcript each time.
                if force_snapshot or self._history_snapshot_due(run_id):
                    self.conn.execute(
                        "INSERT INTO transcript_edit_history(id,run_id,text_content,segments_json,speaker_map_json,edited_at) VALUES(?,?,?,?,?,?)",
                        (str(uuid.uuid4()),run_id,row["text_content"],pack(row["segments_json"]),row["speaker_map_json"] or "{}",stamp)
                    )
                def log_event(kind, sid="", before="", after=""):
                    self.conn.execute("INSERT INTO transcript_edit_events(id,run_id,event_type,segment_id,before_value,after_value,edited_at) VALUES(?,?,?,?,?,?,?)",
                        (str(uuid.uuid4()),run_id,kind,str(sid or ""),str(before or ""),str(after or ""),stamp))
                flag_fields = {"speaker_confirmed", "confirmed_voice_sample"}
                labels = (("text","Text corrected"),("start","Start time changed"),("end","End time changed"),("speaker_id","Speaker reassigned"),("speaker_confirmed","Speaker assignment confirmed"),("confirmed_voice_sample","Voice sample confirmation changed"))
                def changed(before, after, field):
                    default = False if field in flag_fields else None
                    return before.get(field, default) != after.get(field, default)
                old_by_id = {str(x.get("_edit_id")): x for x in old_segments if x.get("_edit_id")}
                new_by_id = {str(x.get("_edit_id")): x for x in new_segments if x.get("_edit_id")}
                # Older runs have no edit IDs; compare their rows by position for the first editor save.
                if not old_by_id:
                    for i, (before, after) in enumerate(zip(old_segments, new_segments)):
                        sid = after.get("_edit_id", i)
                        for field, label in labels:
                            if changed(before, after, field):
                                log_event(label, sid, before.get(field), after.get(field))
                    if len(new_segments) > len(old_segments): log_event("Segment(s) added", "", len(old_segments), len(new_segments))
                    if len(new_segments) < len(old_segments): log_event("Segment(s) removed", "", len(old_segments), len(new_segments))
                else:
                    for sid in old_by_id.keys() - new_by_id.keys(): log_event("Segment removed", sid, old_by_id[sid].get("text", ""), "")
                    for sid in new_by_id.keys() - old_by_id.keys(): log_event("Segment added", sid, "", new_by_id[sid].get("text", ""))
                    for sid in old_by_id.keys() & new_by_id.keys():
                        before, after = old_by_id[sid], new_by_id[sid]
                        for field, label in labels:
                            if changed(before, after, field): log_event(label, sid, before.get(field), after.get(field))
                for sid in set(old_map) | set(new_map):
                    if old_map.get(sid) != new_map.get(sid): log_event("Speaker mapping changed", sid, json.dumps(old_map.get(sid,{}),ensure_ascii=False), json.dumps(new_map.get(sid,{}),ensure_ascii=False))
            total, reviewed, samples = self._segment_counts(new_segments)
            self.conn.execute("UPDATE transcript_runs SET text_content=?,segments_json=?,speaker_map_json=?,segment_count=?,reviewed_count=?,sample_count=? WHERE id=?",
                              (text_content, segments_json, speaker_map_json, total, reviewed, samples, run_id))

    def transcript_edit_events(self, run_id):
        return self.conn.execute("SELECT * FROM transcript_edit_events WHERE run_id=? ORDER BY edited_at, rowid", (run_id,)).fetchall()

    def transcript_edit_event_cursor(self, run_id):
        row = self.conn.execute("SELECT COALESCE(MAX(rowid), 0) AS last_rowid FROM transcript_edit_events WHERE run_id=?", (run_id,)).fetchone()
        return int(row["last_rowid"] or 0)

    def transcript_edit_events_since(self, run_id, after_rowid=0):
        return self.conn.execute("SELECT * FROM transcript_edit_events WHERE run_id=? AND rowid>? ORDER BY rowid", (run_id, int(after_rowid))).fetchall()

    def transcript_edit_history(self, run_id):
        return self._unpacked(self.conn.execute("SELECT * FROM transcript_edit_history WHERE run_id=? ORDER BY edited_at DESC, rowid DESC", (run_id,)))

    @staticmethod
    def _unpacked(rows):
        from .packed import unpack   # v2.87: the kept copies are packed in the database, plain text for everyone who asks
        return [{**dict(x), "segments_json": unpack(x["segments_json"])} for x in rows]

    def transcript_edit_history_count(self, run_id):
        """v2.80.2: how many full-copy snapshots a run has, without reading them (each is a whole transcript)."""
        return int(self.conn.execute("SELECT COUNT(*) FROM transcript_edit_history WHERE run_id=?", (run_id,)).fetchone()[0])

    # ------------------------------------------------------------- voiceprints
    # A voiceprint is the average voice embedding of a cluster the user's own review
    # identified as one person. Stored per campaign so later sessions can be matched.
    MAX_VOICEPRINTS_PER_PERSON = 8

    def save_voiceprints(self, campaign_id, run_id, prints):
        stamp = now_iso()
        with self.conn:
            # Re-checking the same run replaces its earlier prints instead of piling up.
            self.conn.execute("DELETE FROM speaker_voiceprints WHERE campaign_id=? AND run_id=?", (campaign_id, run_id))
            for item in prints:
                self.conn.execute(
                    "INSERT INTO speaker_voiceprints(id,campaign_id,run_id,person,role,vector_json,seconds,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (str(uuid.uuid4()), campaign_id, run_id, item["name"], item.get("role", "Player"),
                     json.dumps(item["vector"]), float(item.get("seconds", 0)), stamp))
            self.conn.execute(
                "DELETE FROM speaker_voiceprints WHERE campaign_id=? AND rowid NOT IN ("
                "SELECT rowid FROM (SELECT rowid, ROW_NUMBER() OVER (PARTITION BY person ORDER BY created_at DESC, rowid DESC) AS n "
                "FROM speaker_voiceprints WHERE campaign_id=?) WHERE n<=?)",
                (campaign_id, campaign_id, self.MAX_VOICEPRINTS_PER_PERSON))

    def has_voiceprints(self, run_id):
        return self.conn.execute("SELECT 1 FROM speaker_voiceprints WHERE run_id=?", (run_id,)).fetchone() is not None

    def voiceprints(self, campaign_id, exclude_run_id="", share_across=False):
        rows = self.conn.execute("SELECT person,role,vector_json,seconds FROM speaker_voiceprints WHERE campaign_id=? AND run_id<>? ORDER BY created_at DESC",
                                 (campaign_id, exclude_run_id)).fetchall()
        if share_across:
            # Reuse voices learned in other campaigns, but only for people who belong to this one
            # (same player name in this campaign's prints or speaker mappings).
            names = {str(r["person"]).strip().casefold() for r in rows}
            names.update(k for k, p in self.people_rows(campaign_id).items() if not p["hidden"])   # v2.89: also before the first session
            for run in self.conn.execute("SELECT t.speaker_map_json FROM transcript_runs t JOIN recordings r ON r.id=t.recording_id WHERE r.campaign_id=?", (campaign_id,)).fetchall():
                try:
                    for key, entry in json.loads(run[0] or "{}").items():
                        if not str(key).startswith("_") and isinstance(entry, dict) and (entry.get("player") or "").strip():
                            names.add(entry["player"].strip().casefold())
                except Exception:
                    continue
            others = self.conn.execute("SELECT person,role,vector_json,seconds FROM speaker_voiceprints WHERE campaign_id<>? ORDER BY created_at DESC", (campaign_id,)).fetchall()
            # v2.50: a new campaign has no names yet (its first session is identified before you name anyone), so then every
            # voice from your other campaigns is offered; matches are still listed in the report for you to check
            rows = list(rows) + [r for r in others if not names or str(r["person"]).strip().casefold() in names]
            kept, count = [], {}
            for r in rows:  # newest first within each group; at most MAX per person overall
                key = str(r["person"]).strip().casefold()
                count[key] = count.get(key, 0) + 1
                if count[key] <= self.MAX_VOICEPRINTS_PER_PERSON:
                    kept.append(r)
            rows = kept
        result = []
        for r in rows:
            try:
                result.append({"name": r["person"], "role": r["role"], "vector": json.loads(r["vector_json"]), "seconds": r["seconds"]})
            except Exception:
                continue
        return result

    def clear_voiceprints(self, campaign_id):
        with self.conn:
            self.conn.execute("DELETE FROM speaker_voiceprints WHERE campaign_id=?", (campaign_id,))

    def update_transcript_metadata(self, run_id, metadata_json):
        with self.conn:
            self.conn.execute("UPDATE transcript_runs SET metadata_json=? WHERE id=?", (metadata_json, run_id))

    # ----------------------------------------------------------- campaign terms
    def campaign_mishearings(self, campaign_id):
        return self.conn.execute("SELECT * FROM campaign_mishearings WHERE campaign_id=? AND status='Candidate' ORDER BY source_session,heard_text COLLATE NOCASE",(campaign_id,)).fetchall()

    # ------------------------------------------------- learning from the user's edits
    def campaign_text_correction_events(self, campaign_id):
        return self.conn.execute(
            "SELECT e.run_id,e.segment_id,e.event_type,e.before_value,e.after_value FROM transcript_edit_events e "
            "JOIN transcript_runs r ON r.id=e.run_id JOIN recordings rec ON rec.id=r.recording_id "
            "WHERE rec.campaign_id=? AND e.event_type='Text corrected' ORDER BY e.rowid", (campaign_id,)).fetchall()

    def known_correction_pairs(self, campaign_id):
        """Every heard->intended pair already decided on (accepted or rejected), so it is not offered again."""
        return [(r["heard_text"], r["intended_text"]) for r in self.conn.execute(
            "SELECT heard_text,intended_text FROM campaign_mishearings WHERE campaign_id=?", (campaign_id,)).fetchall()]

    def record_learned_correction(self, campaign_id, heard, intended, accept):
        """accept: the editor suggests it from now on and the intended spelling joins the Whisper vocabulary.
        reject: remembered so it is never offered again."""
        stamp = now_iso()
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO campaign_mishearings(id,campaign_id,heard_text,intended_text,source_session,status,created_at) VALUES(?,?,?,?,?,?,?)",
                (str(uuid.uuid4()), campaign_id, heard, intended, "learned from edits", "Candidate" if accept else "Rejected", stamp))
            if accept:
                have = {r[0].casefold() for r in self.conn.execute("SELECT canonical_name FROM campaign_dictionary WHERE campaign_id=?", (campaign_id,))}
                if intended.casefold() not in have:
                    self.conn.execute(
                        "INSERT INTO campaign_dictionary(id,campaign_id,canonical_name,aliases,category,source,approved_for_whisper,created_at) VALUES(?,?,?,?,?,?,?,?)",
                        (str(uuid.uuid4()), campaign_id, intended, "", "Character / campaign name", "Learned from edits", 1, stamp))

    # ------------------------------------------------- v2.30: name-correction pass
    def name_review_data(self, campaign_id):
        """Everything the name-correction pass reads: dictionary rows, accepted and rejected
        heard->intended pairs, and the text of every transcript version in the campaign (used only
        to learn which words are ordinary lower-case words). Read-only.
        campaign_mishearings.status: 'Candidate' = accepted (used for suggestions), 'Rejected' = never offer."""
        rows = [{"canonical_name": r["canonical_name"], "aliases": r["aliases"] or "", "also_known_as": r["also_known_as"] or "",
                 "category": r["category"] or ""}   # v2.43: spells / items / feats are matched as whole names
                for r in self.conn.execute("SELECT canonical_name, aliases, also_known_as, category FROM campaign_dictionary WHERE campaign_id=?", (campaign_id,))]
        accepted, rejected = [], []
        for r in self.conn.execute("SELECT heard_text, intended_text, status FROM campaign_mishearings WHERE campaign_id=?", (campaign_id,)):
            (rejected if r["status"] == "Rejected" else accepted).append((r["heard_text"], r["intended_text"]))
        texts = [r[0] for r in self.conn.execute(
            "SELECT r.text_content FROM transcript_runs r JOIN recordings rec ON rec.id=r.recording_id WHERE rec.campaign_id=?",
            (campaign_id,))]
        return rows, accepted, rejected, texts

    def campaign_people(self, campaign_id):
        """Players' names and nicknames from every speaker mapping in the campaign (v2.30.1).
        Read-only. Used so the name pass never 'corrects' a player's name and can suggest misheard ones."""
        names = set()
        for (raw,) in self.conn.execute(
                "SELECT r.speaker_map_json FROM transcript_runs r JOIN recordings rec ON rec.id=r.recording_id WHERE rec.campaign_id=?",
                (campaign_id,)):
            try:
                mapping = json.loads(raw or "{}")
            except Exception:
                continue
            for sid, entry in mapping.items() if isinstance(mapping, dict) else ():
                if str(sid).startswith("_") or not isinstance(entry, dict):
                    continue
                # Players' own names only: characters belong in the campaign names list, and the
                # character fields hold hand-typed variants ("Vaelth", "Liorra") that must not
                # become "correct" spellings.
                for value in (entry.get("player"), *str(entry.get("player_nicknames") or "").split(",")):
                    value = str(value or "").strip()
                    if value and value.casefold() not in {"dm", "unknown", "unmapped"} and not re.search(r"[/\\0-9]", value):
                        names.add(value)
        for p in self.people_rows(campaign_id).values():   # v2.89
            names.update(x.strip() for x in [p["player"], *p["nicknames"].split(",")] if x.strip() and not p["hidden"])
        return sorted(names, key=str.casefold)

    def name_review_run_skips(self, run_id):
        """(heard, intended) pairs the user skipped for this transcript only (v2.30.2)."""
        return [(r[0], r[1]) for r in self.conn.execute(
            "SELECT heard_text, intended_text FROM name_review_run_skips WHERE run_id=?", (run_id,))]

    def add_name_review_run_skips(self, run_id, pairs):
        stamp = now_iso()
        with self.conn:
            self.conn.executemany(
                "INSERT OR IGNORE INTO name_review_run_skips(run_id,heard_text,intended_text,created_at) VALUES(?,?,?,?)",
                [(run_id, h, i, stamp) for h, i in pairs])

    # ---- v2.46: names Correct names already knows are right ----
    def name_review_kept(self, campaign_id):
        """Words you chose or kept in Correct names (casefolded)."""
        return {r[0].casefold() for r in self.conn.execute("SELECT word FROM name_review_kept WHERE campaign_id=?", (campaign_id,))}

    def add_name_review_kept(self, campaign_id, words):
        stamp = now_iso()
        with self.conn:
            self.conn.executemany("INSERT OR IGNORE INTO name_review_kept(campaign_id,word,created_at) VALUES(?,?,?)",
                                  [(campaign_id, str(w).strip(), stamp) for w in words if str(w).strip()])

    def known_name_words(self, campaign_id):
        """Names from your Obsidian notes (casefolded), so a word spelled exactly like one is not offered as a misspelling."""
        out = set()
        for (n,) in self.conn.execute("SELECT DISTINCT COALESCE(NULLIF(canonical_name,''),entity_name) FROM entity_candidates WHERE campaign_id=?",
                                      (campaign_id,)):
            if n:
                out.add(str(n).casefold())
                out.update(p.casefold() for p in str(n).split() if len(p) >= 4)
        return out

    def campaign_rules(self, campaign_id):
        """(campaign name, rules edition from its Game system) (v2.47)."""
        from .rules_edition import campaign_edition
        c = self.get_campaign(campaign_id)
        return (c["name"] if c else ""), campaign_edition(c["game_system"] if c else "")

    def book_levels(self, campaign_id):
        """{source id: (level, set_by_you)} for every book of the campaign (v2.47)."""
        from .rules_edition import level_of
        name, edition = self.campaign_rules(campaign_id)
        return {s["id"]: level_of(s, name, edition) for s in self.reference_source_list(campaign_id)}

    def set_reference_level(self, source_id, level):
        """v2.47: '' puts the book back on its default level."""
        with self.conn:
            self.conn.execute("UPDATE reference_sources SET use_level=? WHERE id=?", (level or "", source_id))

    def book_names(self, campaign_id):
        """The ticked names of the books that are not Off: [(name, book file name, level)] (v2.46; level v2.47)."""
        levels = self.book_levels(campaign_id)
        return [(r[0], r[1], levels.get(r[2], ("other", False))[0]) for r in self.conn.execute(
            "SELECT rt.term, rs.source_name, rs.id FROM reference_terms rt JOIN reference_sources rs ON rs.id=rt.source_id "
            "WHERE rt.campaign_id=? AND rt.approved_for_whisper=1 ORDER BY rt.term COLLATE NOCASE", (campaign_id,))
            if levels.get(r[2], ("other", False))[0] != "off"]

    def add_campaign_name(self, campaign_id, name, category="NPC", also_known_as=""):
        """v2.46: add one name to Campaign names (from Correct names). An existing name is left as it is (False)."""
        name = str(name or "").strip()
        if not name:
            return False
        if self.conn.execute("SELECT 1 FROM campaign_dictionary WHERE campaign_id=? AND canonical_name=? COLLATE NOCASE",
                             (campaign_id, name)).fetchone():
            return False
        with self.conn:
            self.conn.execute("INSERT INTO campaign_dictionary(id,campaign_id,canonical_name,aliases,also_known_as,category,source,"
                              "approved_for_whisper,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                              (str(uuid.uuid4()), campaign_id, name, "", also_known_as, category, "Correct names", 1, now_iso()))
        return True

    def campaign_texts(self, campaign_id, first=""):
        """v2.142: [{"text"}] of every transcript version of the campaign, `first` (a recording) before the others: to look for names in (one version can have a name right that another has wrong)."""
        rows = self.conn.execute("SELECT t.recording_id, t.text_content FROM transcript_runs t JOIN recordings r ON r.id=t.recording_id WHERE r.campaign_id=?", (campaign_id,)).fetchall()
        return [{"text": r["text_content"] or ""} for r in sorted(rows, key=lambda r: r["recording_id"] != first)]

    def link_campaign_name(self, campaign_id, target, name, misspelt=False):
        """v2.142: `name` becomes another name of `target` (also known as), or a misspelling of it. target: a name of an entry, or one of its other
        names. False when there is no such entry, or it has the name already."""
        target, name = " ".join(str(target or "").split()), " ".join(str(name or "").replace(",", " ").split())
        split = lambda text: [a.strip() for a in str(text or "").split(",") if a.strip()]
        rows = self.conn.execute("SELECT id,canonical_name,also_known_as,aliases FROM campaign_dictionary WHERE campaign_id=?", (campaign_id,)).fetchall()
        row = next((r for r in rows if r["canonical_name"].casefold() == target.casefold()), None) or \
            next((r for r in rows if target.casefold() in {a.casefold() for a in split(r["also_known_as"])}), None)
        if row is None or not name or name.casefold() in {a.casefold() for a in (row["canonical_name"], *split(row["also_known_as"]), *split(row["aliases"]))}:
            return False
        column = "aliases" if misspelt else "also_known_as"
        with self.conn:
            self.conn.execute(f"UPDATE campaign_dictionary SET {column}=? WHERE id=?", (", ".join([*split(row[column]), name]), row["id"]))
        return True

    def term_approvals(self, source_id):
        """{term: ticked} of one book (v2.46: kept when its names are found again)."""
        return {r[0]: bool(r[1]) for r in self.conn.execute("SELECT term, approved_for_whisper FROM reference_terms WHERE source_id=?", (source_id,))}

    def roles_of_players(self, exclude_run_id=""):
        """v2.83: {player casefolded: role} from every speaker mapping: the role each player has most often (Unknown left out)."""
        counts = {}
        for r in self.conn.execute("SELECT speaker_map_json FROM transcript_runs WHERE id<>?", (exclude_run_id,)):
            try:
                mapping = json.loads(r[0] or "{}")
            except ValueError:
                continue
            for m in mapping.values():
                who, role = (str(m.get("player") or "").strip().casefold(), str(m.get("role") or "")) if isinstance(m, dict) else ("", "")
                if who and role not in ("", "Unknown"):
                    counts.setdefault(who, {}).setdefault(role, 0); counts[who][role] += 1
        return {who: max(sorted(c), key=c.get) for who, c in counts.items()}

    def line_voices(self, recording_ids):
        """v2.82: {(recording id, (start ms, end ms)): fingerprint bytes} kept for these recordings."""
        out = {}
        for rec in recording_ids:
            for r in self.conn.execute("SELECT start_ms, end_ms, vector FROM line_voices WHERE recording_id=?", (rec,)):
                out[(rec, (r[0], r[1]))] = r[2]
        return out

    def overlaps(self, recording_id):
        """v2.83: [(start, end)] where two people talk at once, or None when this recording was not listened to for it yet."""
        row = self.conn.execute("SELECT spans_json FROM recording_overlaps WHERE recording_id=?", (recording_id,)).fetchone()
        return [tuple(x) for x in json.loads(row[0])] if row else None

    def save_overlaps(self, recording_id, spans):
        if spans is not None:
            with self.conn:
                self.conn.execute("INSERT OR REPLACE INTO recording_overlaps(recording_id,spans_json) VALUES(?,?)",
                                  (recording_id, json.dumps([list(x) for x in spans])))

    def recording_turns(self, recording_id):
        """v2.83: [(start, end, voice group)] with the overlaps, or None when not known for this recording."""
        row = self.conn.execute("SELECT turns_json FROM recording_turns WHERE recording_id=?", (recording_id,)).fetchone()
        return [tuple(x) for x in json.loads(row[0])] if row else None

    def save_recording_turns(self, recording_id, turns):
        if turns:
            with self.conn:
                self.conn.execute("INSERT OR REPLACE INTO recording_turns(recording_id,turns_json) VALUES(?,?)", (recording_id, json.dumps([list(x) for x in turns])))

    def save_line_voices(self, voices):
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO line_voices(recording_id,start_ms,end_ms,vector) VALUES(?,?,?,?)",
                                  [(rec, a, b, blob) for (rec, (a, b)), blob in voices.items()])

    def reviewed_versions(self, campaign_id, exclude_run_id="", every_campaign=False):
        """v2.82: per recording the version with the most Reviewed lines (at least 5), other than exclude_run_id:
        [(recording id, segments, speaker map)]."""
        best = {}
        for r in self.conn.execute("SELECT t.id, t.recording_id, t.reviewed_count FROM transcript_runs t JOIN recordings x ON x.id=t.recording_id "
                                   "WHERE t.id<>? AND t.reviewed_count>=5 AND (x.campaign_id=? OR ?) ORDER BY t.reviewed_count",
                                   (exclude_run_id, campaign_id, 1 if every_campaign else 0)):
            best[r[1]] = r[0]
        out = []
        for rec, run_id in best.items():
            row = self.conn.execute("SELECT segments_json, speaker_map_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()
            try:
                out.append((rec, json.loads(row[0] or "[]"), json.loads(row[1] or "{}")))
            except ValueError:
                continue
        return out

    def save_diarization_turns(self, run_id, turns):
        """Keep the speaker turns of the latest speaker identification for this transcript (v2.31)."""
        clean = [{"start": round(float(t["start"]), 3), "end": round(float(t["end"]), 3), "speaker_id": str(t["speaker_id"])}
                 for t in turns if float(t.get("end", 0)) > float(t.get("start", 0))]
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO diarization_turns(run_id,turns_json,created_at) VALUES(?,?,?)",
                              (run_id, json.dumps(clean), now_iso()))

    def diarization_turns(self, run_id):
        row = self.conn.execute("SELECT turns_json FROM diarization_turns WHERE run_id=?", (run_id,)).fetchone()
        return json.loads(row[0]) if row else []

    def save_voice_basis(self, run_id, turns, centroids):
        """v2.65: pyannote's voice groups for this transcript (turns in cluster labels) and their embeddings."""
        clean = [{"start": round(float(t["start"]), 3), "end": round(float(t["end"]), 3), "speaker_id": str(t["speaker_id"])}
                 for t in turns or [] if float(t.get("end", 0)) > float(t.get("start", 0))]
        if not clean or not centroids:
            return
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO diarization_voices(run_id,turns_json,centroids_json,created_at) VALUES(?,?,?,?)",
                              (run_id, json.dumps(clean), json.dumps(centroids), now_iso()))

    def voice_basis(self, run_id):
        """-> (turns, centroids) saved by the last speaker identification of this transcript, or ([], {})."""
        row = self.conn.execute("SELECT turns_json, centroids_json FROM diarization_voices WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            return [], {}
        try:
            return json.loads(row[0]), json.loads(row[1])
        except Exception:
            return [], {}

    def record_name_review_decision(self, campaign_id, heard, intended, accept):
        """accept: remembered as a known mishearing (exact match next time; the editor suggests it too).
        reject: never suggested again. The campaign dictionary itself is not changed."""
        stamp = now_iso()
        with self.conn:
            if not accept:   # v2.153: the same pair accepted elsewhere (Learn from my edits) went on being suggested
                self.conn.execute("UPDATE campaign_mishearings SET status='Rejected' WHERE campaign_id=? AND heard_text=? COLLATE NOCASE AND intended_text=? COLLATE NOCASE",
                                  (campaign_id, heard, intended))
            self.conn.execute(
                "INSERT OR REPLACE INTO campaign_mishearings(id,campaign_id,heard_text,intended_text,source_session,status,created_at) VALUES(?,?,?,?,?,?,?)",
                (str(uuid.uuid4()), campaign_id, heard, intended, "name review", "Candidate" if accept else "Rejected", stamp))

    def save_character_snapshot(self, campaign_id, ddb_id, url, summary, payload=None, when=None):
        """Store one refresh. An identical summary to the latest one is not stored twice (returns False).
        payload (v2.81): the whole character data as D&D Beyond sent it, kept compressed beside the summary; on an
        unchanged refresh it replaces the latest row's copy, so the newest data is always kept.
        when (v2.135): the moment a saved file is from; a sheet kept already, at any time, is not stored again."""
        import zlib
        blob = zlib.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8"), 9) if payload is not None else None
        latest = self.character_snapshots(campaign_id, ddb_id, limit=1)
        body = json.dumps(summary, ensure_ascii=False, sort_keys=True)
        if latest and not when and json.dumps(latest[0]["summary"], ensure_ascii=False, sort_keys=True) == body:
            with self.conn:   # same sheet: keep when it was first seen, note when it was last checked
                self.conn.execute("UPDATE character_snapshots SET last_checked=? WHERE id=?", (now_iso(), latest[0]["id"]))
                if blob is not None:
                    self.conn.execute("UPDATE character_snapshots SET payload_z=? WHERE id=?", (blob, latest[0]["id"]))
            return False
        if when and any(json.dumps(s["summary"], ensure_ascii=False, sort_keys=True) == body or (s["has_payload"] and self.character_payload(s["id"]) == payload)
                        for s in self.character_snapshots(campaign_id, ddb_id)):   # the data too: a later version of the program reads more from the same sheet
            return False
        with self.conn:
            stamp = when or now_iso()
            self.conn.execute("INSERT INTO character_snapshots(id,campaign_id,ddb_id,character_name,url,fetched_at,last_checked,summary_json,payload_z) VALUES(?,?,?,?,?,?,?,?,?)",
                              (str(uuid.uuid4()), campaign_id, str(ddb_id), summary.get("name", ""), url or "", stamp, stamp, body, blob))
        return True

    def character_payload(self, snapshot_id):
        """v2.81: the whole character data kept with one refresh, or None (refreshes before v2.81)."""
        import zlib
        row = self.conn.execute("SELECT payload_z FROM character_snapshots WHERE id=?", (snapshot_id,)).fetchone()
        if not row or row[0] is None:
            return None
        return json.loads(zlib.decompress(row[0]).decode("utf-8"))

    def character_snapshots(self, campaign_id, ddb_id=None, limit=None):
        """Newest first: [{'id','ddb_id','character_name','url','fetched_at','summary'}]."""
        sql = "SELECT id,ddb_id,character_name,url,fetched_at,last_checked,summary_json,payload_z IS NOT NULL AS has_payload FROM character_snapshots WHERE campaign_id=?" + (" AND ddb_id=?" if ddb_id else "") + " ORDER BY fetched_at DESC, rowid DESC"
        args = (campaign_id, str(ddb_id)) if ddb_id else (campaign_id,)
        if limit: sql += f" LIMIT {int(limit)}"
        out = []
        for r in self.conn.execute(sql, args).fetchall():
            try: summary = json.loads(r["summary_json"])
            except Exception: summary = {}
            out.append({"id": r["id"], "ddb_id": r["ddb_id"], "character_name": r["character_name"], "url": r["url"],
                        "fetched_at": r["fetched_at"], "last_checked": r["last_checked"] or r["fetched_at"], "summary": summary,
                        "has_payload": bool(r["has_payload"])})
        return out

    def roll_overrides(self, run_id):
        """{(row_key, field): value} the user set in the roll finder (v2.39)."""
        return {(r["row_key"], r["field"]): r["value"] for r in
                self.conn.execute("SELECT row_key, field, value FROM roll_overrides WHERE run_id=?", (run_id,))}

    @contextlib.contextmanager
    def one_save(self):
        """v2.84.1: the roll choices set inside are saved in one go, all or none. Each used to be written to the disk by itself:
        60 rows ticked are about 170 saves."""
        if getattr(self, "_one_save", False):
            yield
            return
        self._one_save = True
        try:
            with self.conn:
                yield
        finally:
            self._one_save = False

    def set_roll_override(self, run_id, row_key, field, value, when=None):
        """when (v2.84): the time to keep with it, for a choice put back by Ctrl+Z ("" = it had none)."""
        with contextlib.nullcontext() if getattr(self, "_one_save", False) else self.conn:
            if value in (None, ""):
                self.conn.execute("DELETE FROM roll_overrides WHERE run_id=? AND row_key=? AND field=?", (run_id, row_key, field))
                self.conn.execute("DELETE FROM roll_override_times WHERE run_id=? AND row_key=? AND field=?", (run_id, row_key, field))
            else:
                self.conn.execute("INSERT OR REPLACE INTO roll_overrides(run_id,row_key,field,value) VALUES(?,?,?,?)",
                                  (run_id, row_key, field, str(value)))
                self.conn.execute("INSERT OR REPLACE INTO roll_override_times(run_id,row_key,field,changed_at) VALUES(?,?,?,?)",
                                  (run_id, row_key, field, now_iso() if when is None else when))
                if when == "":
                    self.conn.execute("DELETE FROM roll_override_times WHERE run_id=? AND row_key=? AND field=?", (run_id, row_key, field))
        log_result("Roll choice", row_key, field, "set" if field == "added" and value else value if value not in (None, "") else "cleared")

    def copy_roll_override(self, run_id, old_key, new_key, field):
        """v2.52: the same choice also under the row's new key, with the time it was first set. Additive: the old row is
        kept, and a choice already under the new key is never replaced."""
        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO roll_overrides(run_id,row_key,field,value) SELECT run_id,?,field,value "
                              "FROM roll_overrides WHERE run_id=? AND row_key=? AND field=?", (new_key, run_id, old_key, field))
            self.conn.execute("INSERT OR IGNORE INTO roll_override_times(run_id,row_key,field,changed_at) SELECT run_id,?,field,changed_at "
                              "FROM roll_override_times WHERE run_id=? AND row_key=? AND field=?", (new_key, run_id, old_key, field))

    # ---- v2.71: notable quotes ----
    def quotes(self, recording_id):
        """The quotes kept for a recording, in time order: [{id, run_id, edit_id, start, end, speaker_id, speaker_name,
        text, note, created_at}]."""
        return [{"id": r["id"], "run_id": r["run_id"], "edit_id": r["edit_id"], "start": r["start_time"], "end": r["end_time"],
                 "speaker_id": r["speaker_id"], "speaker_name": r["speaker_name"], "text": r["quote_text"], "note": r["note"],
                 "created_at": r["created_at"], "said_as": r["said_as"] if "said_as" in r.keys() else ""}
                for r in self.conn.execute("SELECT * FROM quotes WHERE recording_id=? ORDER BY start_time, created_at", (recording_id,))]

    def add_quote(self, recording_id, run_id, edit_id, start, end, speaker_id, speaker_name, text, note=None):
        """Keep a line as a quote; the same line of the same recording is kept once (its words and speaker are
        brought up to date; v2.154: a quote you made longer stays as it is; v2.159: kept with other lines it gets those too, quotes.joined). note: None leaves the one there is. -> the quote's id."""
        old = self.conn.execute("SELECT * FROM quotes WHERE recording_id=? AND edit_id=? AND edit_id<>''",
                                (recording_id, str(edit_id or ""))).fetchone()
        with self.conn:
            if old:
                if note is not None:
                    self.conn.execute("UPDATE quotes SET note=? WHERE id=?", (str(note), old["id"]))
                from .quotes import joined
                had = {"text": old["quote_text"], "start": old["start_time"], "end": old["end_time"], "speaker_id": old["speaker_id"], "speaker_name": old["speaker_name"]}
                q = joined(had, {"text": str(text), "start": start, "end": end, "speaker_id": speaker_id, "speaker_name": speaker_name})
                if q["text"] == had["text"] and q["text"] != str(text):
                    return old["id"]
                text, start, end, speaker_id, speaker_name = (q[k] for k in ("text", "start", "end", "speaker_id", "speaker_name"))
                self.conn.execute("UPDATE quotes SET quote_text=?, speaker_id=?, speaker_name=?, start_time=?, end_time=?, run_id=? WHERE id=?",
                                  (str(text), str(speaker_id or ""), str(speaker_name or ""), float(start or 0), float(end or 0),
                                   str(run_id or ""), old["id"]))
                return old["id"]
            qid = str(uuid.uuid4())
            self.conn.execute("INSERT INTO quotes(id,recording_id,run_id,edit_id,start_time,end_time,speaker_id,speaker_name,quote_text,note,created_at) "
                              "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                              (qid, recording_id, str(run_id or ""), str(edit_id or ""), float(start or 0), float(end or 0),
                               str(speaker_id or ""), str(speaker_name or ""), str(text), str(note or ""), now_iso()))
            return qid

    # ---- v2.77: events (a stretch of a session with a title) and quests (per campaign) ----------------------------
    def session_events(self, recording_id):
        """[{id, start, end, title, note}] in time order."""
        return [{"id": r["id"], "start": r["start_time"], "end": r["end_time"], "title": r["title"], "note": r["note"]}
                for r in self.conn.execute("SELECT * FROM session_events WHERE recording_id=? ORDER BY start_time, created_at", (recording_id,))]

    def add_session_event(self, recording_id, start, end, title, note=""):
        eid = str(uuid.uuid4())
        with self.conn:
            self.conn.execute("INSERT INTO session_events (id, recording_id, start_time, end_time, title, note, created_at) VALUES (?,?,?,?,?,?,?)",
                              (eid, recording_id, float(start or 0), float(end or 0), str(title), str(note or ""), now_iso()))
        return eid

    def update_session_event(self, event_id, title=None, start=None, end=None, note=None):
        row = self.conn.execute("SELECT * FROM session_events WHERE id=?", (event_id,)).fetchone()
        if not row:
            return
        with self.conn:
            self.conn.execute("UPDATE session_events SET title=?, start_time=?, end_time=?, note=? WHERE id=?",
                              (row["title"] if title is None else str(title), row["start_time"] if start is None else float(start),
                               row["end_time"] if end is None else float(end), row["note"] if note is None else str(note), event_id))

    def delete_session_event(self, event_id):
        with self.conn:
            self.conn.execute("DELETE FROM session_events WHERE id=?", (event_id,))

    # ---- v2.83: what happened, as points ---------------------------------------------------------------------------
    def session_points(self, recording_id):
        """Every point of a session in time order (dismissed ones too: look at "state")."""
        return [{"id": r["id"], "start": r["start_time"], "end": r["end_time"], "kind": r["kind"], "who": r["who"], "text": r["text"],
                 "state": r["state"], "source": r["source"], "touched": bool(r["touched"]), "lines": json.loads(r["line_ids"] or "[]")}
                for r in self.conn.execute("SELECT * FROM session_points WHERE recording_id=? ORDER BY start_time, created_at, rowid", (recording_id,))]

    def change_session_points(self, recording_id, add=(), remove=()):
        """Add points and take away suggestions you have not touched, in one step. remove: ids; anything you kept, changed
        or dismissed is left alone even when its id is given. -> the ids added."""
        ids = []
        with self.conn:
            for pid in remove:
                self.conn.execute("DELETE FROM session_points WHERE id=? AND recording_id=? AND state='suggested' AND touched=0", (pid, recording_id))
            for p in add:
                ids.append(str(uuid.uuid4()))
                self.conn.execute("INSERT INTO session_points (id, recording_id, start_time, end_time, kind, who, text, state, source, touched, line_ids, created_at) "
                                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                                  (ids[-1], recording_id, float(p.get("start") or 0), float(p.get("end") or p.get("start") or 0), str(p.get("kind") or "Other"),
                                   str(p.get("who") or ""), str(p["text"]), str(p.get("state") or "suggested"), str(p.get("source") or "transcript"),
                                   1 if p.get("touched") else 0, json.dumps(list(p.get("lines") or [])), now_iso()))
        return ids

    def update_session_points(self, changes):
        """changes: {point id: {start, kind, who, text, state, touched}}; only the fields given are changed."""
        names = {"start": "start_time", "end": "end_time", "kind": "kind", "who": "who", "text": "text", "state": "state", "touched": "touched"}
        with self.conn:
            for pid, fields in changes.items():
                sets = [(names[k], v) for k, v in fields.items() if k in names]
                if sets:
                    self.conn.execute(f"UPDATE session_points SET {', '.join(c + '=?' for c, _v in sets)} WHERE id=?", (*(v for _c, v in sets), pid))

    def quests(self, campaign_id):
        """[{id, name, giver, status, started_recording, finished_recording, started_at, notes}] oldest first."""
        return [{k: r[k] for k in ("id", "name", "giver", "status", "started_recording", "finished_recording", "started_at", "notes")}
                for r in self.conn.execute("SELECT * FROM quests WHERE campaign_id=? ORDER BY created_at", (campaign_id,))]

    def add_quest(self, campaign_id, name, giver="", started_recording="", started_at=0.0, notes=""):
        qid = str(uuid.uuid4())
        with self.conn:
            self.conn.execute("INSERT INTO quests (id, campaign_id, name, giver, status, started_recording, started_at, notes, created_at) "
                              "VALUES (?,?,?,?,?,?,?,?,?)", (qid, campaign_id, str(name), str(giver or ""), "Open",
                                                             str(started_recording or ""), float(started_at or 0), str(notes or ""), now_iso()))
        return qid

    def update_quest(self, quest_id, **fields):
        allowed = {"name", "giver", "status", "started_recording", "finished_recording", "notes"}
        sets = {k: str(v or "") for k, v in fields.items() if k in allowed}
        if not sets:
            return
        with self.conn:
            self.conn.execute(f"UPDATE quests SET {', '.join(f'{k}=?' for k in sets)} WHERE id=?", (*sets.values(), quest_id))

    def delete_quest(self, quest_id):
        with self.conn:
            self.conn.execute("DELETE FROM quests WHERE id=?", (quest_id,))

    def update_quote(self, quote_id, text, start, end, speaker_name, speaker_id=""):
        """v2.72: a quote made longer (a line added before or after it): its words, times and who is in it."""
        with self.conn:
            self.conn.execute("UPDATE quotes SET quote_text=?, start_time=?, end_time=?, speaker_name=?, speaker_id=? WHERE id=?",
                              (str(text), float(start or 0), float(end or 0), str(speaker_name or ""), str(speaker_id or ""), quote_id))

    def set_quote_said_as(self, quote_id, value):
        """v2.73: 'character' or 'table' ('' goes back to the guess)."""
        with self.conn:
            self.conn.execute("UPDATE quotes SET said_as=? WHERE id=?", (str(value or ""), quote_id))

    def set_quote_note(self, quote_id, note):
        with self.conn:
            self.conn.execute("UPDATE quotes SET note=? WHERE id=?", (str(note or ""), quote_id))

    def remove_quote(self, quote_id):
        """Take a quote off the list (only the quote: the transcript line is not touched)."""
        with self.conn:
            self.conn.execute("DELETE FROM quotes WHERE id=?", (quote_id,))

    def roll_override_times(self, run_id):
        """{(row_key, field): when it was set} (v2.46; choices made before v2.46 have no time)."""
        return {(r[0], r[1]): r[2] for r in self.conn.execute(
            "SELECT row_key, field, changed_at FROM roll_override_times WHERE run_id=?", (run_id,))}

    def save_roll_log(self, run_id, rows, version=None):
        """version (v2.111): the program version that worked them out (roll_refresh.out_of_date)."""
        with self.conn:
            if version:
                self.conn.execute("INSERT OR REPLACE INTO app_metadata(key,value) VALUES(?,?)", (VERSION_KEY.format(run_id), str(version)))
            self.conn.execute("INSERT OR REPLACE INTO roll_log(run_id,saved_at,rows_json) VALUES(?,?,?)",
                              (run_id, now_iso(), json.dumps(rows, ensure_ascii=False)))

    def roll_log(self, run_id):
        r = self.conn.execute("SELECT rows_json FROM roll_log WHERE run_id=?", (run_id,)).fetchone()
        return json.loads(r["rows_json"]) if r else []

    def save_ddb_rolls(self, campaign_id, rolls):
        """v2.88: rolls of the D&D Beyond game log (ddb_log), each once; kept ones are never changed or removed. -> how many are new"""
        with self.conn:
            before = self.conn.total_changes
            self.conn.executemany("INSERT OR IGNORE INTO ddb_rolls(campaign_id,id,at,roll_json) VALUES(?,?,?,?)",
                                  [(campaign_id, r["id"], float(r["at"]), json.dumps(r, ensure_ascii=False)) for r in rolls])
            return self.conn.total_changes - before

    def ddb_rolls(self, campaign_id):
        return [json.loads(r[0]) for r in self.conn.execute("SELECT roll_json FROM ddb_rolls WHERE campaign_id=? ORDER BY at", (campaign_id,))]

    def ddb_campaign(self, campaign_id):
        """(the campaign's number on D&D Beyond, {character number: name}, the DM's account number) from the character data kept, or None."""
        from .ddb_character import campaign_of
        for snap in self.character_snapshots(campaign_id):
            payload = self.character_payload(snap["id"]) if snap["has_payload"] else None
            number = campaign_of(payload) if payload else None
            if number:
                data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
                camp = data.get("campaign") or {}
                names = {str(c.get("characterId")): c.get("characterName") or "" for c in camp.get("characters") or [] if isinstance(c, dict)}
                for s in self.character_snapshots(campaign_id):   # the name used in this program comes first
                    names[str(s["ddb_id"])] = s["character_name"] or names.get(str(s["ddb_id"]), "")
                from .ddb_import import character_id_from_url
                for e in self.campaign_dictionary_entries(campaign_id):   # v2.93: and before that the name in Campaign names, which the roll list uses
                    try:
                        names[character_id_from_url(e["source_url"])] = e["canonical_name"]
                    except ValueError:
                        pass
                return number, names, str(camp.get("dmUserId") or "")
        return None

    def meta_get(self, key):
        """v2.64: a small saved setting (app_metadata), e.g. the listening choice."""
        r = self.conn.execute("SELECT value FROM app_metadata WHERE key=?", (str(key),)).fetchone()
        return r["value"] if r else None

    def meta_set(self, key, value):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO app_metadata(key,value) VALUES(?,?)", (str(key), str(value)))

    def meta_many(self, keys):
        """v2.66: several app_metadata values at once -> {key: value} (keys not saved are left out)."""
        keys = [str(k) for k in keys]
        out = {}
        for i in range(0, len(keys), 400):
            part = keys[i:i + 400]
            for r in self.conn.execute(f"SELECT key, value FROM app_metadata WHERE key IN ({','.join('?' * len(part))})", part):
                out[r["key"]] = r["value"]
        return out

    def set_recording_title(self, recording_id, title):
        """v2.66: the session's title in the main window ('' = made from the file name again)."""
        with self.conn:
            self.conn.execute("UPDATE recordings SET display_title=? WHERE id=?", (str(title or "").strip(), recording_id))

    def set_recording_played_on(self, recording_id, day):
        """v2.66: the day the session was played, "YYYY-MM-DD" ('' = not set)."""
        with self.conn:
            self.conn.execute("UPDATE recordings SET played_on=? WHERE id=?", (str(day or ""), recording_id))

    def roll_types(self, campaign_id):
        """v2.63: the roll types you added yourself in this campaign (Add roll window), kept in app_metadata."""
        r = self.conn.execute("SELECT value FROM app_metadata WHERE key=?", (f"roll_types|{campaign_id}",)).fetchone()
        try:
            return [str(x) for x in json.loads(r["value"])] if r else []
        except Exception:
            return []

    def set_roll_types(self, campaign_id, names):
        names = [str(n).strip() for n in names or [] if str(n).strip()]
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO app_metadata(key,value) VALUES(?,?)",
                              (f"roll_types|{campaign_id}", json.dumps(names, ensure_ascii=False)))

    def campaign_roll_logs(self, campaign_id):
        """[(run_id, recording filename, rows)] for every transcript version in the campaign that has a roll log."""
        rows = self.conn.execute("SELECT l.run_id, rec.id AS rec, rec.filename, l.rows_json FROM roll_log l JOIN transcript_runs t ON t.id=l.run_id "
                                 "JOIN recordings rec ON rec.id=t.recording_id WHERE rec.campaign_id=? ORDER BY rec.position", (campaign_id,)).fetchall()
        files = {r["rec"]: r["filename"] for r in rows}
        name = dict(zip(files, apart(files.values(), ending=True)))   # v2.153: two recordings with the same file name counted as one session
        return [(r["run_id"], name[r["rec"]], json.loads(r["rows_json"])) for r in rows]

    def roll_log_info(self, campaign_id):
        """v2.111: [{"run", "recording", "name", "saved", "version", "edited"}] of the version of each recording whose rolls count in the Campaign
        summary; a recording without any roll log has its most Reviewed version, with "saved" None (none when nobody there has a role)."""
        from .trends import one_version
        kept = {run for run, _name, _rows in one_version(self.campaign_roll_logs(campaign_id))}
        out = []
        for rec in self.recordings(campaign_id):
            runs = self.transcript_runs(rec["id"])
            run = next((r for r in runs if r["id"] in kept), None)
            if run is None:
                run = max((r for r in runs if '"DM"' in str(r["speaker_map_json"] or "")), key=lambda r: (int(r["reviewed_count"] or 0), str(r["created_at"])), default=None)
            if run is None:
                continue
            log = self.conn.execute("SELECT saved_at FROM roll_log WHERE run_id=?", (run["id"],)).fetchone()
            last = self.conn.execute("SELECT MAX(edited_at) FROM transcript_edit_events WHERE run_id=?", (run["id"],)).fetchone()
            out.append({"run": run["id"], "recording": rec["id"], "name": rec["filename"], "saved": log[0] if log else None,
                        "version": self.meta_get(VERSION_KEY.format(run['id'])), "edited": last[0] if last else None})
        return out

    def player_characters(self, campaign_id, recording_id=None):
        """{player: character name} for a campaign (v2.37); with recording_id (v2.135) as you set it for that session."""
        out = {r["player"]: r["character_name"] for r in
               self.conn.execute("SELECT player, character_name FROM player_characters WHERE campaign_id=?", (campaign_id,))}
        if recording_id:
            names = {p.casefold(): p for p in out}
            for who, character in self.conn.execute("SELECT player, character_name FROM session_cast WHERE recording_id=? AND here=1 AND character_name<>''", (recording_id,)):
                out[names.get(who.casefold(), who)] = character
        return out

    def session_cast(self, campaign_id):
        """v2.135: {(recording id, player casefolded): (was there, character)} as set by hand."""
        return {(r[0], r[1].casefold()): (bool(r[2]), r[3]) for r in self.conn.execute(
            "SELECT s.recording_id, s.player, s.here, s.character_name FROM session_cast s JOIN recordings r ON r.id=s.recording_id WHERE r.campaign_id=?", (campaign_id,))}

    def save_session_cast(self, rows):
        """rows: {(recording id, player): (was there, character), or None for what the program works out itself}."""
        with self.conn:
            for (rec, player), value in rows.items():
                self.conn.execute("DELETE FROM session_cast WHERE recording_id=? AND player=?", (rec, player))
                if value is not None:
                    self.conn.execute("INSERT INTO session_cast(recording_id,player,here,character_name) VALUES(?,?,?,?)", (rec, player, int(value[0]), value[1]))

    def link_character_sheet(self, campaign_id, character, url):
        """v2.135: this character's D&D Beyond sheet; a name that is not in Campaign names yet is added."""
        with self.conn:
            if not self.conn.execute("UPDATE campaign_dictionary SET source_url=? WHERE campaign_id=? AND canonical_name=? COLLATE NOCASE", (url, campaign_id, character)).rowcount:
                self.conn.execute("INSERT INTO campaign_dictionary(id,campaign_id,canonical_name,category,source,approved_for_whisper,source_url,created_at) VALUES(?,?,?,'Character','Character file',1,?,?)",
                                  (str(uuid.uuid4()), campaign_id, character, url, now_iso()))

    def save_player_characters(self, campaign_id, mapping):
        with self.conn:
            self.conn.execute("DELETE FROM player_characters WHERE campaign_id=?", (campaign_id,))
            for player, character in mapping.items():
                if str(player).strip():
                    self.conn.execute("INSERT INTO player_characters(campaign_id, player, character_name) VALUES(?,?,?)",
                                      (campaign_id, str(player).strip(), str(character or "").strip()))

    # ---- v2.89: the people of a campaign (people.py puts them together)
    def people_rows(self, campaign_id):
        """{player casefolded: {player, role, nicknames, other_characters, hidden}} as saved in the People window."""
        return {r["player"].casefold(): dict(r) for r in self.conn.execute(
            "SELECT player, role, nicknames, other_characters, hidden FROM people WHERE campaign_id=?", (campaign_id,))}

    def speaker_maps(self, campaign_id):
        """[(recording id, speaker map)] of every transcript version in the campaign."""
        out = []
        for rec, raw in self.conn.execute("SELECT t.recording_id, t.speaker_map_json FROM transcript_runs t JOIN recordings r ON r.id=t.recording_id "
                                          "WHERE r.campaign_id=?", (campaign_id,)):
            try:
                mapping = json.loads(raw or "{}")
            except ValueError:
                continue
            if isinstance(mapping, dict):
                out.append((rec, mapping))
        return out

    def run_speaker_maps(self, campaign_id):
        """v2.137: [(run id, recording id, speaker map)] of every transcript version in the campaign."""
        out = []
        for run, rec, raw in self.conn.execute("SELECT t.id, t.recording_id, t.speaker_map_json FROM transcript_runs t JOIN recordings r ON r.id=t.recording_id WHERE r.campaign_id=? "
                                               "ORDER BY t.created_at", (campaign_id,)):
            try:
                mapping = json.loads(raw or "{}")
            except ValueError:
                continue
            if isinstance(mapping, dict):
                out.append((run, rec, mapping))
        return out

    def bring_in_line(self, found, leave=()):
        """v2.137: people.differences put right: only the role and the character of those speakers, in the audit history as any change of a mapping. leave: runs open in an
        editor. No line and no Reviewed tick is touched. -> how many speakers."""
        n = 0
        with self.conn:
            for run in dict.fromkeys(d["run"] for d in found if d["run"] not in leave):
                row = self.conn.execute("SELECT speaker_map_json FROM transcript_runs WHERE id=?", (run,)).fetchone()
                mapping = json.loads(row[0] or "{}") if row else {}
                for d in (x for x in found if x["run"] == run and isinstance(mapping.get(x["sid"]), dict)):
                    before = json.dumps(mapping[d["sid"]], ensure_ascii=False); m = mapping[d["sid"]]
                    if str(m.get("player") or "").strip().casefold() != d["player"].casefold():
                        continue   # another player by now
                    if d["role"]:
                        m["role"] = d["role"][1]
                    if d["character"]:
                        m["character"] = d["character"][1]
                    n += 1
                    self.conn.execute("INSERT INTO transcript_edit_events(id,run_id,event_type,segment_id,before_value,after_value,edited_at) VALUES(?,?,?,?,?,?,?)",
                                      (str(uuid.uuid4()), run, "Speaker mapping changed", d["sid"], before, json.dumps(m, ensure_ascii=False), now_iso()))
                self.conn.execute("UPDATE transcript_runs SET speaker_map_json=? WHERE id=?", (json.dumps(mapping, ensure_ascii=False), run))
        return n

    def sheet_read(self, campaign_id, url, stamp):
        """v2.137: the Last refresh of a character whose sheet was read from Player Assignment."""
        with self.conn:
            self.conn.execute("UPDATE campaign_dictionary SET last_refreshed=? WHERE campaign_id=? AND source_url=?", (stamp, campaign_id, url))

    def sessions_played(self, campaign_id):
        """[{"id", "title", "day", "maps"}] of every session in the order played (v2.92); maps: the speaker maps of its transcripts, newest first."""
        from .session_list import parse_day, shown_title
        out = []
        for rec in self.recordings(campaign_id):
            maps = []
            for run in self.conn.execute("SELECT speaker_map_json FROM transcript_runs WHERE recording_id=? ORDER BY created_at DESC, rowid DESC", (rec["id"],)):
                try:
                    mapping = json.loads(run[0] or "{}")
                except ValueError:
                    continue
                if isinstance(mapping, dict):
                    maps.append(mapping)
            keys = rec.keys()
            title = shown_title(rec["display_title"] if "display_title" in keys else "", rec["filename"])
            day = parse_day((rec["played_on"] if "played_on" in keys else "") or "") or ""
            out.append({"id": rec["id"], "title": title, "day": str(day or ""), "maps": maps})
        return sorted(out, key=lambda x: (x["day"] or "9999", x["title"].casefold()))

    def voice_counts(self, campaign_id, every_campaign=True):
        """[(person, role, voice samples, seconds, transcripts)] of the voices learned (from every campaign: voices are shared by name)."""
        return [tuple(r) for r in self.conn.execute("SELECT person, role, COUNT(*), SUM(seconds), COUNT(DISTINCT run_id) FROM speaker_voiceprints WHERE campaign_id=? OR ? "
                                                    "GROUP BY person, role", (campaign_id, 1 if every_campaign else 0))]

    def save_people(self, campaign_id, people):
        """people: [{player, role, nicknames, character, other_characters, hidden, also}]. The character goes where it always was
        (player_characters, only for people who play: the roll finder credits rolls to everyone in it), the character's other
        names to its entry in Campaign names. Nobody who is not in the list is changed."""
        with self.conn:
            for p in people:
                name = str(p["player"]).strip()
                if not name:
                    continue
                self.conn.execute("INSERT INTO people(campaign_id,player,role,nicknames,other_characters,hidden) VALUES(?,?,?,?,?,?) "
                                  "ON CONFLICT(campaign_id,player) DO UPDATE SET role=excluded.role, nicknames=excluded.nicknames, "
                                  "other_characters=excluded.other_characters, hidden=excluded.hidden",
                                  (campaign_id, name, p["role"], p["nicknames"], p.get("other_characters", ""), int(bool(p.get("hidden")))))
                character = str(p.get("character") or "").strip()
                if p["role"] in ("Player", "Guest") and character:
                    if not self.conn.execute("UPDATE player_characters SET character_name=? WHERE campaign_id=? AND player=? COLLATE NOCASE",
                                             (character, campaign_id, name)).rowcount:
                        self.conn.execute("INSERT INTO player_characters(campaign_id,player,character_name) VALUES(?,?,?)", (campaign_id, name, character))
                    if "also" in p:
                        self.conn.execute("UPDATE campaign_dictionary SET also_known_as=? WHERE campaign_id=? AND canonical_name=? COLLATE NOCASE",
                                          (p["also"], campaign_id, character))
                elif p.get("clear"):   # v2.91.1: only when you took the character away or changed the role; a guest DM who plays elsewhere lost theirs
                    self.conn.execute("UPDATE player_characters SET character_name='' WHERE campaign_id=? AND player=? COLLATE NOCASE", (campaign_id, name))

    def campaign_dictionary_entries(self, campaign_id):
        """Campaign names, as dicts; the kinds in the words of name_index.KINDS (what is stored stays as it is)."""
        from .name_index import kind_of
        return [{**dict(r), "category": kind_of(r["category"], r["source"])} for r in
                self.conn.execute("SELECT * FROM campaign_dictionary WHERE campaign_id=? ORDER BY canonical_name COLLATE NOCASE", (campaign_id,))]

    def save_campaign_dictionary(self, campaign_id, entries):
        stamp=now_iso()
        # One transaction: if any insert fails, the old dictionary is kept intact.
        with self.conn:
            self.conn.execute("DELETE FROM campaign_dictionary WHERE campaign_id=?", (campaign_id,))
            seen=set()
            for entry in entries:
                name=str(entry.get("canonical_name", "")).strip()
                key=name.casefold()
                if not name or key in seen: continue
                seen.add(key)
                self.conn.execute("INSERT INTO campaign_dictionary(id,campaign_id,canonical_name,aliases,also_known_as,category,source,approved_for_whisper,source_url,last_refreshed,import_status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(uuid.uuid4()),campaign_id,name,str(entry.get("aliases", "")).strip(),str(entry.get("also_known_as", "")).strip(),str(entry.get("category", "Character / campaign name")),str(entry.get("source", "Manual")),1 if entry.get("approved_for_whisper", True) else 0,str(entry.get("source_url", "")),str(entry.get("last_refreshed", "")),str(entry.get("import_status", "")),stamp))

    def _vocabulary_groups(self, campaign_id):
        """Return (dictionary names, note names, reference terms), each a de-duplicated list."""
        names = self.conn.execute(
            "SELECT DISTINCT COALESCE(NULLIF(canonical_name,''),entity_name) AS n FROM entity_candidates WHERE campaign_id=? ORDER BY n COLLATE NOCASE",
            (campaign_id,)
        ).fetchall()
        # Adventure terminology is intentionally included: the active adventure
        # is often the most relevant spelling reference for this campaign. It is
        # still only a list of terms, never plot passages or identity revelations.
        approved_terms = self.conn.execute(
            "SELECT rt.term, MIN(CASE WHEN lower(rs.source_category) LIKE 'adventure%' THEN 0 "
            "WHEN lower(rs.source_category) LIKE 'campaign setting%' THEN 1 ELSE 2 END) AS priority "
            "FROM reference_terms rt JOIN reference_sources rs ON rs.id=rt.source_id "
            "WHERE rt.campaign_id=? AND rt.approved_for_whisper=1 "
            "GROUP BY rt.term ORDER BY priority, rt.term COLLATE NOCASE",
            (campaign_id,)
        ).fetchall()
        # Only the correct spelling goes to Whisper. Aliases are often mishearings or
        # ordinary words ("Glean", "Zoo", "Red"); sending them teaches Whisper to write
        # them. Aliases stay in the dictionary for the editor's correction suggestions.
        dictionary_rows = self.conn.execute("SELECT canonical_name, also_known_as, category FROM campaign_dictionary WHERE campaign_id=? AND approved_for_whisper=1 ORDER BY canonical_name COLLATE NOCASE", (campaign_id,)).fetchall()
        # v2.36: "also known as" names are real names people say (Creeping Lyn), so they are hinted too;
        # mistranscriptions (the aliases column) never are.
        dictionary_names, characters = [], set()
        for row in dictionary_rows[:500]:
            row_names = [row["canonical_name"]] + [a.strip() for a in str(row["also_known_as"] or "").split(",") if a.strip()]
            dictionary_names.extend(row_names)
            if str(row["category"] or "").casefold().startswith("character"):
                characters.update(n.casefold() for n in row_names)
        characters.update(str(c).casefold() for c in self.player_characters(campaign_id).values() if c)
        return (self._rank_names(campaign_id, _unique_casefold(dictionary_names), characters),
                _unique_casefold(r["n"] for r in names[:350]),
                _unique_casefold(r["term"] for r in approved_terms[:500]))

    def _rank_names(self, campaign_id, names, characters=()):
        """v2.43: most valuable first: the player characters, then the names said most in the campaign's three
        latest sessions, then the rest alphabetically. Only ~700 characters of names reach Whisper, and the list
        used to be alphabetical with the start cut off, so only names from P to Z were ever sent."""
        texts, seen = [], set()
        for r in self.conn.execute(
                "SELECT r.recording_id, r.text_content FROM transcript_runs r JOIN recordings rec ON rec.id=r.recording_id "
                "WHERE rec.campaign_id=? ORDER BY r.created_at DESC", (campaign_id,)):
            if r["recording_id"] not in seen:
                seen.add(r["recording_id"]); texts.append(str(r["text_content"] or "").casefold())
            if len(texts) >= 3:
                break
        recent = "\n".join(texts)

        counts = {n: 0 for n in names}
        if recent and names:   # one pass over the text for every name (longest first, so "Agdon Longscarf" wins over "Agdon")
            by_key = {n.casefold(): n for n in names}
            rx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(k) for k in sorted(by_key, key=len, reverse=True)) + r")(?!\w)")
            for m in rx.finditer(recent):
                counts[by_key[m.group(0)]] += 1
        return sorted(names, key=lambda n: (n.casefold() not in characters, -counts[n], n.casefold()))

    @staticmethod
    def _keep_tail(text, max_chars):
        """Keep the END of text (Whisper keeps the last ~223 prompt tokens), starting on a term boundary."""
        if len(text) <= max_chars:
            return text
        text = text[-max_chars:]
        cut = text.find(", ")
        return text[cut + 2:] if 0 <= cut < 200 else text

    def campaign_prompt_context(self, campaign_id, max_chars=700):
        # Recognition context is vocabulary-only. Full reference passages are kept
        # locally for later audio-grounded review and are never sent to Whisper.
        # Whisper discards the START of an over-long prompt, so the most valuable
        # terms (the campaign's own names) go last and survive truncation.
        dictionary_names, note_names, reference_terms = self._vocabulary_groups(campaign_id)
        parts = []
        if reference_terms:
            parts.append("Reference spellings: " + ", ".join(reference_terms))
        if note_names:
            parts.append("Campaign notes: " + ", ".join(note_names))
        if dictionary_names:   # most valuable last: Whisper keeps the end of the prompt (v2.43)
            parts.append("Campaign names: " + ", ".join(reversed(dictionary_names)))
        if not parts:
            return ""
        return self._keep_tail("D&D vocabulary (spell names this way only when spoken).\n" + "\n".join(parts), max_chars)

    def campaign_hotwords(self, campaign_id, max_chars=500):
        """Short, highest-value term list for faster-whisper's `hotwords` (applied to every window)."""
        dictionary_names, note_names, _ = self._vocabulary_groups(campaign_id)
        words, used = [], 0
        for term in _unique_casefold(dictionary_names + note_names):
            if used + len(term) + 2 > max_chars:
                break
            words.append(term)
            used += len(term) + 2
        return ", ".join(words)

    def save_reference_source(self, campaign_id, source, terms, approved_terms):
        stamp = now_iso()
        source_id = str(uuid.uuid4())
        metadata_json = json.dumps(source.get("metadata", {}), ensure_ascii=False)
        with self.conn:
            self.conn.execute(
                "INSERT INTO reference_sources(id,campaign_id,source_path,source_name,source_category,content_text,content_hash,indexed_at,metadata_json) "
                "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(campaign_id,source_path) DO UPDATE SET "
                "source_name=excluded.source_name,source_category=excluded.source_category,content_text=excluded.content_text,content_hash=excluded.content_hash,indexed_at=excluded.indexed_at,metadata_json=excluded.metadata_json",
                (source_id,campaign_id,source["path"],source["name"],source["category"],source["content"],source["hash"],stamp,metadata_json)
            )
            row = self.conn.execute("SELECT id FROM reference_sources WHERE campaign_id=? AND source_path=?", (campaign_id, source["path"])).fetchone()
            source_id = row["id"]
            self.conn.execute("DELETE FROM reference_terms WHERE source_id=?", (source_id,))
            approved = set(approved_terms)
            for term in terms:
                self.conn.execute(
                    "INSERT OR IGNORE INTO reference_terms(id,campaign_id,source_id,term,approved_for_whisper,source_category) VALUES(?,?,?,?,?,?)",
                    (str(uuid.uuid4()),campaign_id,source_id,term,1 if term in approved else 0,source["category"])
                )
        return source_id

    def reference_texts(self, campaign_id):
        """The text of the campaign's books for spell dice (v2.42), v2.47: in the order they are trusted (the Rules books of
        the campaign's edition first) and without the books set to Off. Local only."""
        from .rules_edition import spell_order
        name, edition = self.campaign_rules(campaign_id)
        order = spell_order(self.reference_source_list(campaign_id), name, edition)
        return [self.reference_content(s["id"]) for s in order]

    def rules_texts(self, campaign_id):
        """v2.83: as reference_texts, without the campaign's own adventure book: what it says is not known at the table yet."""
        from .rules_edition import level_of, spell_order
        name, edition = self.campaign_rules(campaign_id)
        return [self.reference_content(s["id"]) for s in spell_order(self.reference_source_list(campaign_id), name, edition)
                if level_of(s, name, edition)[0] != "campaign"]

    # ---- v2.43: D&D books window ----
    def reference_source_list(self, campaign_id):
        """Every book in the campaign's reference library, oldest import first, with its size and word counts."""
        return [dict(r) for r in self.conn.execute(
            "SELECT rs.id, rs.source_path, rs.source_name, rs.source_category, rs.content_hash, rs.indexed_at, rs.metadata_json, rs.use_level, "
            "length(rs.content_text) AS size, "
            "(SELECT COUNT(*) FROM reference_terms rt WHERE rt.source_id=rs.id) AS terms, "
            "(SELECT COUNT(*) FROM reference_terms rt WHERE rt.source_id=rs.id AND rt.approved_for_whisper=1) AS approved "
            "FROM reference_sources rs WHERE rs.campaign_id=? ORDER BY rs.indexed_at, rs.source_name COLLATE NOCASE", (campaign_id,))]

    def reference_content(self, source_id):
        row = self.conn.execute("SELECT content_text FROM reference_sources WHERE id=?", (source_id,)).fetchone()
        return (row[0] or "") if row else ""

    def relink_reference_source(self, source_id, path, name, content, content_hash):
        """Point a book at another file (or the same one, re-read) and store that file's text. Its category and
        Whisper word choices are kept."""
        with self.conn:
            self.conn.execute("UPDATE reference_sources SET source_path=?, source_name=?, content_text=?, content_hash=?, indexed_at=? "
                              "WHERE id=?", (path, name, content, content_hash, now_iso(), source_id))

    def set_reference_metadata(self, source_id, metadata, category=None):
        """v2.45: the book's details (from D&D Beyond) and, when given, its category."""
        with self.conn:
            self.conn.execute("UPDATE reference_sources SET metadata_json=? WHERE id=?", (json.dumps(metadata, ensure_ascii=False), source_id))
        if category:
            self.set_reference_category(source_id, category)

    def set_reference_category(self, source_id, category):
        with self.conn:
            self.conn.execute("UPDATE reference_sources SET source_category=? WHERE id=?", (category, source_id))
            self.conn.execute("UPDATE reference_terms SET source_category=? WHERE source_id=?", (category, source_id))

    def replace_reference_terms(self, source_id, terms, approved_terms):
        row = self.conn.execute("SELECT campaign_id, source_category FROM reference_sources WHERE id=?", (source_id,)).fetchone()
        if not row:
            return
        approved = set(approved_terms)
        with self.conn:
            self.conn.execute("DELETE FROM reference_terms WHERE source_id=?", (source_id,))
            for term in terms:
                self.conn.execute(
                    "INSERT OR IGNORE INTO reference_terms(id,campaign_id,source_id,term,approved_for_whisper,source_category) VALUES(?,?,?,?,?,?)",
                    (str(uuid.uuid4()), row["campaign_id"], source_id, term, 1 if term in approved else 0, row["source_category"]))

    def delete_reference_source(self, source_id):
        """Remove one book (its stored text and Whisper words) from the library. The file on disk is not touched."""
        with self.conn:
            self.conn.execute("DELETE FROM reference_terms WHERE source_id=?", (source_id,))
            self.conn.execute("DELETE FROM reference_sources WHERE id=?", (source_id,))

    def reference_source_count(self, campaign_id):
        return self.conn.execute("SELECT COUNT(*) FROM reference_sources WHERE campaign_id=?", (campaign_id,)).fetchone()[0]

    def save_campaign_fact(self, campaign_id, entity_name, fact_text, discovery_status, approved_for_export=False, source_note=""):
        stamp = now_iso()
        with self.conn:
            self.conn.execute(
                "INSERT INTO campaign_facts(id,campaign_id,entity_name,fact_text,discovery_status,approved_for_export,source_note,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (str(uuid.uuid4()),campaign_id,entity_name,fact_text,discovery_status,1 if approved_for_export else 0,source_note,stamp,stamp)
            )

    def campaign_facts(self, campaign_id):
        return self.conn.execute("SELECT * FROM campaign_facts WHERE campaign_id=? ORDER BY created_at", (campaign_id,)).fetchall()

    def approved_campaign_facts(self, campaign_id):
        return self.conn.execute(
            "SELECT * FROM campaign_facts WHERE campaign_id=? AND approved_for_export=1 AND discovery_status IN ('Revealed','DM override') ORDER BY entity_name,created_at",
            (campaign_id,)
        ).fetchall()

    def update_campaign_fact(self, fact_id, entity_name, fact_text, discovery_status, approved_for_export, source_note=""):
        with self.conn:
            self.conn.execute(
                "UPDATE campaign_facts SET entity_name=?,fact_text=?,discovery_status=?,approved_for_export=?,source_note=?,updated_at=? WHERE id=?",
                (entity_name,fact_text,discovery_status,1 if approved_for_export else 0,source_note,now_iso(),fact_id)
            )

    def delete_campaign_fact(self, fact_id):
        with self.conn:
            self.conn.execute("DELETE FROM campaign_facts WHERE id=?", (fact_id,))

    def save_vault_index(self, campaign_id, rows, candidates):
        stamp = now_iso()
        with self.conn:
            for row in rows:
                self.conn.execute(
                    "INSERT INTO vault_notes(id,campaign_id,relative_path,title,note_type,content_hash,note_content,indexed_at) "
                    "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(campaign_id,relative_path) DO UPDATE SET "
                    "title=excluded.title,note_type=excluded.note_type,content_hash=excluded.content_hash,note_content=excluded.note_content,indexed_at=excluded.indexed_at",
                    (str(uuid.uuid4()), campaign_id, row["path"], row["title"], row["type"], row["hash"], row.get("content", ""), stamp)
                )
            for item in candidates:
                self.conn.execute(
                    "INSERT OR IGNORE INTO entity_candidates(id,campaign_id,entity_name,entity_type,source_note,confidence) "
                    "VALUES(?,?,?,?,?,'Needs review')",
                    (str(uuid.uuid4()), campaign_id, item["name"], item["type"], item["source"])
                )

    def vault_note_count(self, campaign_id):
        return self.conn.execute("SELECT COUNT(*) FROM vault_notes WHERE campaign_id=?", (campaign_id,)).fetchone()[0]

    def entity_candidates(self, campaign_id):
        return self.conn.execute(
            "SELECT * FROM entity_candidates WHERE campaign_id=? ORDER BY entity_type,entity_name",
            (campaign_id,)
        ).fetchall()

    def update_entity_candidate(self, candidate_id, canonical_name, confidence):
        with self.conn:
            self.conn.execute("UPDATE entity_candidates SET canonical_name=?, confidence=? WHERE id=?",
                              (canonical_name.strip(), confidence, candidate_id))

    def checkpoint(self):
        self.conn.execute("PRAGMA wal_checkpoint(FULL)")
        self.conn.commit()
