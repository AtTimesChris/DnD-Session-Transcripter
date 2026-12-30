"""v2.83 (N151): a transcription cut off by a crash, a power cut or closing the app carries on where it stopped. Qt-free.

A running transcription keeps a checkpoint file every few seconds. When the same recording is transcribed again with the same
settings, the newest checkpoint that was cut off (not one you stopped, which is saved as a version of its own) gives the
lines up to the cut; Whisper only does the rest."""
import json
from datetime import datetime, timedelta
from pathlib import Path

LEAST = 120.0     # seconds transcribed: less is not worth joining on to
NEWEST_DAYS = 7
UNSAVED = "UNSAVED"   # a checkpoint's state: done, but the version could not be saved


def signature(model, device, compute, language, vad, style_hint, context, hotwords, levelling):
    """The settings that decide the words: a checkpoint made with others is not carried on."""
    import hashlib
    names = hashlib.sha1(f"{context}\n{hotwords}".encode("utf-8")).hexdigest()[:12]
    return f"{model}|{device}|{compute}|{language or 'detect'}|{float(vad or 0):g}|{bool(style_hint)}|{names}|{levelling or 'none'}"


def kept(segments):
    """(the lines to keep, the time to go on from): the last line may have been cut in the middle, so it is done again."""
    lines = list(segments or [])[:-1]
    return (lines, float(lines[-1]["end"])) if lines else ([], 0.0)


def find(folder, recording_id, wanted, used=(), now=None, after=""):
    """The newest checkpoint of this recording that was cut off, has the same settings and is not used yet, or None.
    used: file names already saved as a version. after: when the newest version was saved; a checkpoint from before it is
    old (the run was finished or done again since)."""
    now = now or datetime.now().astimezone()
    folder, best = Path(folder), None
    since = datetime.fromisoformat(after) if after else None
    for path in folder.glob(f"{recording_id}_*.checkpoint.json") if folder.is_dir() else ():
        if path.name in used:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            when = datetime.fromisoformat(data["updated_at"])
            if data.get("state") not in ("RUNNING", "INTERRUPTED") or data["metadata"].get("signature") != wanted or now - when > timedelta(days=NEWEST_DAYS):
                continue
            if since is not None and when <= since:
                continue
            if kept(data.get("segments"))[1] >= LEAST and (best is None or when > best[0]):
                best = (when, path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return best[1] if best else None


def load(path):
    """(lines kept, time to go on from) of a checkpoint; ([], 0.0) when it cannot be read: then everything is done again."""
    try:
        return kept(json.loads(Path(path).read_text(encoding="utf-8")).get("segments"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return [], 0.0

def mark_unsaved(path):
    """v2.148.3: this run was done, but its version could not be saved: Recover offers it, and Free disk space leaves it. -> True when marked."""
    from .transcription import replace_with_retry
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not data.get("segments"):
        return False
    if data.get("state") == "RUNNING":   # its last write failed too, so the end is missing: Recover offers it as it is, as a partial one
        return True
    temp = path.with_suffix(path.suffix + ".tmp"); temp.write_text(json.dumps(dict(data, state=UNSAVED), ensure_ascii=False), encoding="utf-8")
    replace_with_retry(temp, path); return True
