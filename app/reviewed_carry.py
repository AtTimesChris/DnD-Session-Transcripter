"""v2.77 (N7): keep your Reviewed lines when a session is transcribed again. Qt-free.

Asked each time a transcription starts on a recording that already has Reviewed lines. The new version gets those
lines exactly as you left them (text, speaker, times, Reviewed), and Whisper's new text only between them: a new line
that sits mostly inside a Reviewed line's time is dropped."""
import copy
import json
import re


def best_reviewed_run(runs):
    """The transcript version with the most Reviewed lines: (run, count), or (None, 0). runs: rows with segments_json."""
    best, n = None, 0
    for r in runs or ():
        try:
            segs = json.loads(r["segments_json"] or "[]")
        except Exception:
            continue
        k = sum(1 for s in segs if s.get("speaker_confirmed") and str(s.get("text") or "").strip())
        if k > n:
            best, n = r, k
    return best, n


def _overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def keep_reviewed(old_segments, new_segments, share=0.5):
    """-> (segments, kept, dropped): the Reviewed lines of the old version, plus the new lines that are not mostly
    (`share` of their length) inside one of them, in time order. Nothing of the old version is changed."""
    kept = [copy.deepcopy(s) for s in old_segments or () if s.get("speaker_confirmed") and str(s.get("text") or "").strip()]
    spans = sorted((float(s.get("start") or 0), float(s.get("end") or 0)) for s in kept)
    out, dropped = list(kept), 0
    for s in new_segments or ():
        a, b = float(s.get("start") or 0), float(s.get("end") or 0)
        length = max(b - a, 0.01)
        inside = sum(_overlap(a, b, x, y) for x, y in spans if x < b and a < y)
        if inside / length >= share:
            dropped += 1
            continue
        out.append(dict(s))
    out.sort(key=lambda s: (float(s.get("start") or 0), float(s.get("end") or 0)))
    return out, len(kept), dropped


_LINE, _TIME = re.compile(r"line:([^|]+)"), re.compile(r"(?:^|[|])([0-9]+[.][0-9]+)(?=[|]|$)")


def carried_choices(overrides, kept_segments):
    """v2.153: the roll finder's choices that still have their line in the new version. overrides: {(row key, field): value}.
    -> ({(row key, field): value}, how many stay behind). A key names its line by id, or (older ones) by the time the line starts; a roll you
    added, a name you gave, an AC and a stretch that was no fight come along always; "looked through" (covered|) never, and is not counted."""
    ids = {str(s.get("_edit_id")) for s in kept_segments or () if s.get("_edit_id")}
    spans = [(float(s.get("start") or 0), float(s.get("end") or 0)) for s in kept_segments or ()]

    def there(key, value):
        if "added|" in key and '"instead_of"' in str(value or ""):   # your own roll for one that was found: without that line it would stand beside the wrong one
            try:
                first = json.loads(value).get("instead_of")
            except ValueError:
                first = ""
            if first:
                return there(str(first), "")
        if "added|" in key or key.startswith(("award|", "ac|", "fight|")):   # of the whole session
            return True
        named = _LINE.findall(key) + _LINE.findall(str(value or ""))
        if named:
            return all(i in ids for i in named)
        t = _TIME.search(key)
        return bool(t) and any(a - 0.35 <= float(t[1]) <= b + 0.35 for a, b in spans)
    mine = {(k, f): v for (k, f), v in (overrides or {}).items() if not str(k).startswith("covered|")}   # "no more rolls here" was said of the old words
    out = {(k, f): v for (k, f), v in mine.items() if there(str(k), v)}
    return out, len(mine) - len(out)


def carried_talk(choices, kept_segments):
    """v2.153: your Said as choices ({start: kind}) of the lines that were kept. -> (choices, how many stay behind)."""
    from .talk_kind import chosen, set_choice
    out = {}
    for s in kept_segments or ():
        kind = chosen(choices, s.get("start") or 0)
        if kind:
            out = set_choice(out, s.get("start") or 0, kind)
    return out, max(0, len(choices or {}) - len(out))


def carried_speakers(kept_segments, speaker_map):
    """The old speaker mapping entries the kept lines use, so their speakers keep their names in the new version."""
    used = {s.get("speaker_id") for s in kept_segments if s.get("speaker_id")}
    return {sid: copy.deepcopy(m) for sid, m in (speaker_map or {}).items() if sid in used}
