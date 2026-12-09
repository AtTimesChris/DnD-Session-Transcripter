"""v2.77 (N7): keep your Reviewed lines when a session is transcribed again. Qt-free.

Asked each time a transcription starts on a recording that already has Reviewed lines. The new version gets those
lines exactly as you left them (text, speaker, times, Reviewed), and Whisper's new text only between them: a new line
that sits mostly inside a Reviewed line's time is dropped."""
import copy


def best_reviewed_run(runs):
    """The transcript version with the most Reviewed lines: (run, count), or (None, 0). runs: rows with segments_json."""
    import json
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


def carried_speakers(kept_segments, speaker_map):
    """The old speaker mapping entries the kept lines use, so their speakers keep their names in the new version."""
    used = {s.get("speaker_id") for s in kept_segments if s.get("speaker_id")}
    return {sid: copy.deepcopy(m) for sid, m in (speaker_map or {}).items() if sid in used}
