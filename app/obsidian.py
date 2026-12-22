from pathlib import Path
import hashlib
import re
from datetime import datetime

SUBFOLDERS = ("Sessions", "Characters", "NPCs", "Locations", "Items", "Quests", "Events", "Transcripts", "Attachments")


def safe_folder_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*]', "-", name).strip(" .")
    return name or "Untitled Campaign"


def yaml_quote(value: str) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def export_campaign_stub(campaign, vault_path: str, root_folder: str, logger):
    """Create a non-destructive campaign landing note; never overwrites an existing note."""
    folder = campaign_folder(vault_path, root_folder, campaign)
    note = folder / "Campaign.md"
    if note.exists():
        logger.info("Obsidian export skipped existing note: %s", note)
        return note, False
    created = campaign["created_at"]
    content = f"""---
type: campaign
campaign_id: {yaml_quote(campaign['id'])}
game_system: {yaml_quote(campaign['game_system'] or '')}
created: {yaml_quote(created)}
tags:
  - dnd/campaign
---

# {campaign['name']}

{campaign['description'] or 'Campaign notes will be generated here.'}

## Sessions

Sessions imported through Local SessionKeeper will appear here as they are processed.

## Campaign Wiki

- [[Characters/Characters Index]]
- [[NPCs/NPC Index]]
- [[Locations/Location Index]]
- [[Items/Item Index]]
- [[Quests/Quest Index]]

---
*Created by Local SessionKeeper. This note is managed conservatively; existing notes are never overwritten.*
"""
    note.write_text(content, encoding="utf-8")
    logger.info("Created Obsidian campaign folder: %s", folder)
    return note, True


def campaign_folder(vault_path, root_folder, campaign) -> Path:
    vault = Path(vault_path).expanduser()
    if not vault.exists() or not vault.is_dir():
        raise ValueError("The selected Obsidian vault folder does not exist.")
    folder = vault / root_folder / safe_folder_name(campaign["name"])
    folder.mkdir(parents=True, exist_ok=True)
    for sub in SUBFOLDERS:
        (folder / sub).mkdir(exist_ok=True)
    return folder


# ----------------------------------------------------------------- transcript notes
def _clock(seconds) -> str:
    s = int(max(0, float(seconds or 0)))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def speaker_display(sid, speaker_map) -> str:
    entry = (speaker_map or {}).get(sid) if sid else None
    if not sid:
        return "Unassigned"
    if isinstance(entry, dict):
        who = (entry.get("player") or "").strip()
        char = (entry.get("character") or "").strip()
        role = (entry.get("role") or "").strip()
        if role == "DM":
            return f"{who} (DM)" if who else "DM"
        if who and char:
            return f"{who} ({char})"
        if who or char:
            return who or char
        if role and role != "Unknown":
            return f"{sid} ({role})"
    return sid


def build_transcript_body(segments, speaker_map) -> str:
    """Readable transcript: one line per segment, with consecutive lines from one speaker kept
    as separate timestamped lines so the user can still jump by time."""
    lines = []
    for seg in sorted(segments, key=lambda s: (float(s.get("start", 0)), float(s.get("end", 0)))):
        text = str(seg.get("text", "")).strip()
        if not text:
            continue
        mark = "" if seg.get("speaker_confirmed") else " ?"  # '?' = speaker not ticked Reviewed
        lines.append(f"**{speaker_display(seg.get('speaker_id'), speaker_map)}{mark}** `{_clock(seg.get('start'))}`: {text}")
    return "\n\n".join(lines) + "\n"


def _body_hash(body: str) -> str:
    return hashlib.sha256(body.replace("\r\n", "\n").strip().encode("utf-8")).hexdigest()


def _split_note(text: str):
    """(frontmatter dict of simple key: value lines, body) for a note we wrote."""
    text = text.replace("\r\n", "\n")
    if text.startswith("---\n") and "\n---\n" in text[4:]:
        head, _, body = text[4:].partition("\n---\n")
        meta = {}
        for line in head.split("\n"):
            if ":" in line and not line.startswith((" ", "-")):
                k, _, v = line.partition(":")
                meta[k.strip()] = v.strip().strip('"')
        return meta, body
    return {}, text


def build_transcript_note(campaign, recording_name, run, segments, speaker_map) -> str:
    body_text = build_transcript_body(segments, speaker_map)
    people = sorted({speaker_display(s.get("speaker_id"), speaker_map) for s in segments if s.get("speaker_id")})
    reviewed = sum(1 for s in segments if s.get("speaker_confirmed"))
    title = Path(recording_name).stem
    body = (f"# {title} - transcript\n\n"
            f"Speakers: {', '.join(people) if people else 'not identified yet'}  \n"
            f"Segments: {len(segments)} ({reviewed} speaker-reviewed). A **?** after a name means that speaker was not ticked Reviewed in the editor.\n\n"
            f"{body_text}")
    front = ["---", "type: session-transcript", f"campaign: {yaml_quote(campaign['name'])}", f"campaign_id: {yaml_quote(campaign['id'])}",
             f"recording: {yaml_quote(recording_name)}", f"transcript_run: {yaml_quote(run['id'])}", f"model: {yaml_quote(run['model_name'] or '')}",
             f"segments: {len(segments)}", f"reviewed_segments: {reviewed}", f"exported: {yaml_quote(datetime.now().astimezone().isoformat(timespec='minutes'))}",
             f"sk_body_sha256: {yaml_quote(_body_hash(body))}", "tags:", "  - dnd/transcript", "---", ""]
    return "\n".join(front) + "\n" + body


def write_transcript_note(path: Path, content: str):
    """Write the note unless the user has edited the one already there.

    Returns (path_written, status) where status is 'created', 'updated' (file was still exactly what we
    wrote earlier) or 'kept-edited' (your edits were found; the new export went to '<name> (new export).md')."""
    path = Path(path)
    if not path.exists():
        path.write_text(content, encoding="utf-8")
        return path, "created"
    meta, body = _split_note(path.read_text(encoding="utf-8", errors="replace"))
    if meta.get("sk_body_sha256") and meta["sk_body_sha256"] == _body_hash(body):
        path.write_text(content, encoding="utf-8")
        return path, "updated"
    alt = path.with_name(path.stem + " (new export).md")
    alt.write_text(content, encoding="utf-8")
    return alt, "kept-edited"


# v2.81.1: the optional parts named in the log, so a test can see which ones a note got
NOTE_PARTS = ("Inspiration given and not yet used", "Inspiration:", "Levelling up", "Time in the game:", "Hit points said aloud:", "Talk:", "joking / off topic", "narration")


def export_session_notes(campaign, items, vault_path, root_folder, logger):
    """v2.72: a session note per recording in "Sessions" (session_note.py): who played, quotes, achievements, combat,
    rolls, luck and a link to the transcript note. items: iterable of dicts {recording_name, title, played_on,
    speaker_map, quotes, roll_rows}. Only the generated parts between their markers are replaced on a later export;
    what you write in the note stays. -> [(recording_name, path, status)]."""
    from .carry_over import carried_lines, next_state
    from .session_note import build_sections, character_of, clock, write_session_note
    from .session_points import left_off
    before = []
    state = {}   # v2.82 (N166): carried from each session to the next, in the list's order
    folder = campaign_folder(vault_path, root_folder, campaign) / "Sessions"
    results = []
    for it in items:
        title = it.get("title") or Path(it["recording_name"]).stem
        transcript = it.get("transcript_name") or (safe_folder_name(Path(it["recording_name"]).stem) + " - transcript")
        who = character_of(it.get("speaker_map"), it.get("characters"))
        dm = {sid for sid, m in (it.get("speaker_map") or {}).items() if isinstance(m, dict) and (m.get("role") or "") == "DM"}
        carried = carried_lines(state, it.get("segments") or (), who, clock)
        if before:   # v2.83: the last things that happened, from the points you kept
            carried = before + ([""] + carried if carried else [])
        before = left_off(it.get("points"), title)
        state = next_state(state, it.get("segments") or (), who, dm, title)
        sections = build_sections(title, it.get("speaker_map"), it.get("quotes") or (), it.get("roll_rows") or (), transcript, carried=carried, award_names=it.get("award_names"),
                                  characters=it.get("characters"), segments=it.get("segments"),
                                  talk_choices=it.get("talk_choices"), events=it.get("events"), quests=it.get("quests"),
                                  recording_id=it.get("recording_id", ""), titles=it.get("titles"), points=it.get("points"), recap=it.get("recap") or "")
        path, status = write_session_note(folder / (safe_folder_name(title) + ".md"), title, campaign["name"], it.get("played_on") or "", sections)
        logger.info("Obsidian session note %s: %s", status, path)
        text = str(sections)
        logger.info("Obsidian session note parts | %s", ", ".join(p for p in NOTE_PARTS if p in text) or "none of the optional ones")
        results.append((it["recording_name"], path, status))
    return results


def export_story_note(campaign, items, vault_path, root_folder, logger):
    """v2.83: "Story so far" in the campaign folder: every session's kept points in order. Only the part between its markers
    is replaced later. None when no session has a kept point yet (no empty note is made)."""
    from .name_index import write_marked_note
    from .session_points import story_markdown
    link = lambda t: f"[[{safe_folder_name(t)}|{t}]]" if safe_folder_name(t) != t else f"[[{t}]]"
    body = story_markdown([(link(it.get("title") or Path(it["recording_name"]).stem), it.get("played_on") or "", it.get("points")) for it in items])
    if not body:
        return None, "nothing kept"
    path = campaign_folder(vault_path, root_folder, campaign) / "Story so far.md"
    status = write_marked_note(path, f"# Story so far: {campaign['name']}", "story", body)
    logger.info("Obsidian story note %s: %s", status, path)
    return path, status


def export_names_note(campaign, entries, items, vault_path, root_folder, logger):
    """v2.82 (N172): "People and places" in the campaign folder, from Campaign names and the session notes' items."""
    from .name_index import mentions, names_markdown, points_by_name, write_names_note
    folder = campaign_folder(vault_path, root_folder, campaign)
    sessions = [(it.get("title") or Path(it["recording_name"]).stem, it.get("segments") or ()) for it in items]
    found = mentions(entries, sessions)
    body = names_markdown(entries, found, lambda t: f"[[{safe_folder_name(t)}|{t}]]" if safe_folder_name(t) != t else f"[[{t}]]",
                          points_by_name(entries, [(it.get("title") or Path(it["recording_name"]).stem, it.get("points")) for it in items]))
    path = folder / "People and places.md"
    status = write_names_note(path, campaign["name"], body)
    logger.info("Obsidian names note %s: %s | names=%d said=%d", status, path, len(entries), len(found))
    return path, status


def transcript_note_names(recording_name, title=""):
    """v2.73: (new name, old name) of a recording's transcript note: named after the session title from the main list
    when there is one ("Witchlight 7 - transcript.md"), and the old file-name-based name it had before."""
    old = safe_folder_name(Path(recording_name).stem) + " - transcript.md"
    new = (safe_folder_name(title) + " - transcript.md") if str(title or "").strip() else old
    return new, old


def pending_transcript_renames(campaign, items, vault_path, root_folder, titles=None):
    """v2.73: the transcript notes still under their old file-name-based name that would take the session title:
    [(old path, new path)]. Only where the old note exists and nothing is at the new name yet."""
    folder = campaign_folder(vault_path, root_folder, campaign) / "Transcripts"
    out = []
    for recording_name, *_rest in items:
        new, old = transcript_note_names(recording_name, (titles or {}).get(recording_name, ""))
        if new != old and (folder / old).exists() and not (folder / new).exists():
            out.append((folder / old, folder / new))
    return out


def export_session_transcripts(campaign, items, vault_path, root_folder, logger, titles=None, rename_old=False):
    """items: iterable of (recording_name, run_row, segments, speaker_map). Returns a list of
    (recording_name, path, status). v2.73: titles {recording_name: session title}: notes are named after the title.
    A note already exported under its old name is renamed only when rename_old is True (you said yes); otherwise it
    keeps its old name and is written there."""
    folder = campaign_folder(vault_path, root_folder, campaign) / "Transcripts"
    results = []
    for recording_name, run, segments, speaker_map in items:
        if not segments:
            results.append((recording_name, None, "no-transcript"))
            continue
        name, old = transcript_note_names(recording_name, (titles or {}).get(recording_name, ""))
        if name != old and (folder / old).exists() and not (folder / name).exists():
            if rename_old:
                (folder / old).rename(folder / name)
                logger.info("Obsidian transcript renamed to the session title: %s -> %s", old, name)
            else:
                name = old
        path, status = write_transcript_note(folder / name, build_transcript_note(campaign, recording_name, run, segments, speaker_map))
        logger.info("Obsidian transcript %s: %s", status, path)
        results.append((recording_name, path, status))
    return results
