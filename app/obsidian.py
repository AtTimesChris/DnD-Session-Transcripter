from pathlib import Path
import hashlib
import re
from collections import Counter
from datetime import datetime
from . import came_out
from .activity_log import result
from .clock import long_clock as _clock
from .file_names import clean, write_whole, yaml_quote
from .people import dm_ids

SUBFOLDERS = ("Sessions", "Characters", "NPCs", "Locations", "Items", "Quests", "Events", "Transcripts", "Attachments")


def safe_folder_name(name: str) -> str:
    return clean(name, "-", "Untitled Campaign")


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
        write_whole(path, content)
        return path, "updated"
    alt = path.with_name(path.stem + " (new export).md")
    write_whole(alt, content)
    return alt, "kept-edited"


# v2.81.1: the optional parts named in the log, so a test can see which ones a note got
NOTE_PARTS = ("Inspiration given and not yet used", "Inspiration:", "Levelling up", "Time in the game:", "Hit points said aloud:", "Talk:", "joking / off topic", "narration")


def _read(path):
    """v2.156: a note as it is now, only to compare: "" when there is none, None when it cannot be read (a NAS that went away does not stop the export)."""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""
    except OSError:
        return None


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
        dm = dm_ids(it.get("speaker_map"))
        carried = carried_lines(state, it.get("segments") or (), who, clock)
        if before:   # v2.83: the last things that happened, from the points you kept
            carried = before + ([""] + carried if carried else [])
        before = left_off(it.get("points"), title)
        state = next_state(state, it.get("segments") or (), who, dm, title)
        sections = build_sections(title, it.get("speaker_map"), it.get("quotes") or (), it.get("roll_rows") or (), transcript, carried=carried, award_names=it.get("award_names"),
                                  characters=it.get("characters"), segments=it.get("segments"),
                                  talk_choices=it.get("talk_choices"), events=it.get("events"), quests=it.get("quests"),
                                  recording_id=it.get("recording_id", ""), titles=it.get("titles"), points=it.get("points"), recap=it.get("recap") or "")
        note = folder / (safe_folder_name(title) + ".md"); had = _read(note)
        path, status = write_session_note(note, title, campaign["name"], it.get("played_on") or "", sections)
        logger.info("Obsidian session note %s: %s", status, path)
        now = _read(path); there = [k for k in sections if f"%% sk:begin {k} %%" in (now or "")]   # v2.156: a part whose markers you took out is yours
        if had is not None and now is not None:
            came_out.say("Session note exported", parts=(len(there), sum(f"%% sk:begin {k} %%\n{sections[k]}\n%% sk:end {k} %%" in now for k in there)), your_own_words=(own_words(had), own_words(now)))
        text = str(sections)
        logger.info("Obsidian session note parts | %s", ", ".join(p for p in NOTE_PARTS if p in text) or "none of the optional ones")
        results.append((it["recording_name"], path, status))
    came_out.say("Session notes, one each", notes=(len(results), len({str(p).casefold() for _n, p, _s in results if Path(p).is_file()})))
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
    if status != "kept" and (now := _read(path)) is not None:
        came_out.say("Story so far exported", lines=(len(body.splitlines()), len(body.splitlines()) if body in now else 0))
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
    if status != "kept" and (now := _read(path)) is not None:
        came_out.say("People and places exported", lines=(len(body.splitlines()), len(body.splitlines()) if body in now else 0))
    return path, status


def own_words(text):
    """v2.155: what you wrote in a session note: everything but the front matter, the title, the parts an export makes and the headings left empty."""
    _meta, body = _split_note(text)
    body = re.sub(r"%% sk:begin (\w+) %%\n.*?%% sk:end \1 %%", "", body, flags=re.S)
    body = re.sub(r"(?m)^# .*$", "", body, count=1).replace("_Write what happened here. This part is never changed by an export._", "")
    parts = re.split(r"(?m)^(?=#{1,6} )", body)
    return "\n\n".join(p.strip() for p in parts if p.strip() and not re.fullmatch(r"#{1,6} [^\n]*", p.strip())).strip()


def moved_session_notes(campaign, notes, vault_path, root_folder, known, refused=()):
    """v2.155: sessions whose title changed since the last export. notes: the items of export_session_notes; known: {recording id: [the file names its
    note had]}; for one that was never remembered, the note of the same played-on day that belongs to no session. refused: {(id, how, old name)} you said
    No to. -> [{"id", "old", "new", "how"}]: "rename" when there is no note of the new name yet, "merge" when there is one and words of yours are in the
    old one. Never onto a note of another session, and nothing is changed here."""
    folder = campaign_folder(vault_path, root_folder, campaign) / "Sessions"
    new_of = {n["recording_id"]: safe_folder_name(n["title"]) + ".md" for n in notes}
    days, loose = [n.get("played_on") or "" for n in notes], {}
    taken = {v.casefold() for v in new_of.values()} | {v.casefold() for names in known.values() for v in names}
    for p in sorted(folder.glob("*.md")) if folder.is_dir() else ():
        if p.name.casefold() not in taken and "(merged" not in p.stem:
            meta, _body = _split_note(p.read_text(encoding="utf-8", errors="replace"))
            if meta.get("type") == "session-note" and meta.get("played_on"):
                loose.setdefault(meta["played_on"], []).append(p.name)
    out = []
    for n in notes:
        id_, new, day = n["recording_id"], new_of[n["recording_id"]], n.get("played_on") or ""
        others = {v.casefold() for k, v in new_of.items() if k != id_} | {v.casefold() for k, names in known.items() if k != id_ for v in names}
        same_day = loose.get(day, []) if day and days.count(day) == 1 and len(loose.get(day, [])) == 1 else []
        for old in [*reversed(known.get(id_) or []), *same_day]:
            if Path(old).name != old or old.casefold() == new.casefold() or {old.casefold(), new.casefold()} & others or not (folder / old).is_file():
                continue
            how = "merge" if (folder / new).exists() else "rename"
            if (id_, how, old) in refused or how == "merge" and not own_words((folder / old).read_text(encoding="utf-8", errors="replace")):
                continue
            out.append({"id": id_, "old": folder / old, "new": folder / new, "how": how}); break
    return out


def move_session_note(move):
    """Carries out one of moved_session_notes after you said yes. rename: the note (and its transcript note) takes the new name. merge: your own words of
    the old note go under My notes of the new one; the old note stays, named "(merged)". Nothing is deleted."""
    old, new = move["old"], move["new"]
    if move["how"] == "rename":
        if new.exists():
            raise OSError(f"{new.name} is there already")
        had = _read(old); old.rename(new)
        was, now = (new.parent.parent / "Transcripts" / f"{p.stem} - transcript.md" for p in (old, new))
        along = was.is_file() and not now.exists()
        if along:
            was.rename(now)
        came_out.say("Session note renamed", note=(1, new.is_file() and not old.exists()), words=(had, _read(new)), transcript_note=(along, along and now.is_file()))   # v2.160
    else:
        words = own_words(old.read_text(encoding="utf-8", errors="replace")); text = new.read_text(encoding="utf-8")
        aside, n = old.with_name(f"{old.stem} (merged).md"), 1
        while aside.exists():
            n += 1; aside = old.with_name(f"{old.stem} (merged {n}).md")
        # v2.159: under My notes, before a heading of yours that comes after it; the old note's headings one step below "From", so none is there twice
        words = re.sub(r"(?m)^(#{1,6})(?= )", lambda m: "#" * min(6, len(m.group(1)) + 2), re.sub(r"(?m)^## My notes[ \t]*\n+", "", words))
        text = text if (at := re.search(r"(?m)^## My notes[ \t]*$", text)) else text.rstrip() + "\n\n## My notes\n"
        at = at or re.search(r"(?m)^## My notes[ \t]*$", text); after = re.compile(r"(?m)^#{1,2} |^%% sk:begin ").search(text, at.end()); cut = after.start() if after else len(text)
        write_whole(new, text[:cut].rstrip() + f"\n\n### From “{old.stem}”\n\n{words}\n" + ("\n" + text[cut:] if after else ""))
        had = _read(old); old.rename(aside); there = [l for l in (_read(new) or "").splitlines() if l.strip()]; put = [l for l in (text + "\n" + words).splitlines() if l.strip()]
        came_out.say("Session notes merged", lines=(len(put) + 1, len(there)), all_there=(len(put), sum(min(n, there.count(l)) for l, n in Counter(put).items())), old_note=(had, _read(aside)))
    result(f"Obsidian session note: {move['how']} done after the title changed")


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
    written = [Path(p) for _n, p, s in results if p]
    came_out.say("Transcript notes, one each", notes=(len(written), len({str(p).casefold() for p in written if p.is_file()})))   # v2.156
    return results
