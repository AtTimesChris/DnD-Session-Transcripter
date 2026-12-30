"""v2.66: what the main window's session list shows, without Qt (tested in tests/test_v266_session_list.py).

Session titles from file names, "played on" dates as "31 Oct 2026", the three progress shares (speakers reviewed, gaps
checked, rolls checked) and the fingerprint that says whether voiceprints need saving again when an editor closes."""
import hashlib
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

# app_metadata keys, one per transcript version
ROLL_PROGRESS_KEY = "roll_progress|{}"      # {"pct": 0-100, "done": n, "rows": n} saved when the roll finder closes
GAP_PROGRESS_KEY = "gap_progress|{}"        # {"checked": n, "total": n} saved when Suggested ranges closes
GAPS_CHECKED_KEY = "gaps_checked|{}"        # [[start, end, is_gap], ...] rows marked checked (rounded to 0.1 s)
VOICEPRINT_SIG_KEY = "voiceprint_sig|{}"    # review_signature() when voiceprints were last saved from Reviewed lines

# Words a file name carries that are not part of the session's name
_DROP_WORDS = re.compile(r"\b(trimmed\s+copy|trimmed|full|copy)\b", re.IGNORECASE)
_LEADING = re.compile(r"^\s*(dnd|d\s*&\s*d|d\s*and\s*d)\b[\s_\-:.]*", re.IGNORECASE)


def default_title(filename):
    """A friendly title from a file name: no extension, no leading "DnD ", no "Trimmed copy" / "Full" / "Copy".
    "DnD Moonfall 06 - Trimmed copy.m4a" -> "Moonfall 06". Falls back to the plain name when nothing is left."""
    stem = Path(str(filename or "")).stem
    text = stem.replace("_", " ")
    text = _LEADING.sub("", text)
    text = _DROP_WORDS.sub(" ", text)
    text = re.sub(r"\(\s*\)|\[\s*\]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -–_.,:;()[]")
    return text or stem or str(filename or "")


def shown_title(display_title, filename):
    """The title you set (Rename session…), or the one made from the file name."""
    title = str(display_title or "").strip()
    return title or default_title(filename)


_FORMATS = ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%b %d %Y", "%B %d %Y")


def parse_day(text):
    """A typed or stored date -> "YYYY-MM-DD", or None. Accepts ISO (also with a time), "31 Oct 2026", "31/10/2026"."""
    value = str(text or "").strip().replace(",", " ")
    if not value:
        return None
    value = re.sub(r"\s+", " ", value)
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[T ]", value)
    if m:
        value = m.group(1)
    for fmt in _FORMATS:
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def format_day(value):
    """"2026-10-31" (or an ISO date-time) -> "31 Oct 2026"; "" when there is no date or it cannot be read."""
    iso = parse_day(value)
    if not iso:
        return ""
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')} {d.year}"


NIGHT_ENDS = 6   # a file finished before 6 in the morning belongs to the evening before


def likely_day(file_modified):
    """The day a recording was probably played, from its file's date and time -> "YYYY-MM-DD" or None. A file finished
    after midnight (before NIGHT_ENDS) belongs to the evening before; a date without a time is taken as it is."""
    day = parse_day(file_modified)
    m = re.match(r"^\d{4}-\d{2}-\d{2}[T ](\d{2}):", str(file_modified or "").strip())
    if day and m and int(m.group(1)) < NIGHT_ENDS:
        return (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    return day


def played_too_late(played_on, file_modified):
    """The likely day when the played-on date is later than the file itself (a session cannot be played after its
    recording was finished), else None."""
    played, made = parse_day(played_on), parse_day(file_modified)
    return likely_day(file_modified) if played and made and played > made else None


def share(done, total):
    """Whole percent done of total, or None when there is nothing to count."""
    try:
        done, total = int(done or 0), int(total or 0)
    except (TypeError, ValueError):
        return None
    if total <= 0:
        return None
    return max(0, min(100, int(round(100 * done / total))))


def read_json(text, default=None):
    try:
        value = json.loads(text) if text else default
    except (TypeError, ValueError):
        value = default
    return value if value is not None else default


def speakers_progress(run):
    """(percent or None, bar text, tooltip) for the Speakers reviewed column. run: a run_stats_list entry or None."""
    if not run:
        return None, "not transcribed", "Not transcribed yet."
    total, reviewed = int(run.get("segments") or 0), int(run.get("reviewed") or 0)
    pct = share(reviewed, total)
    if pct is None:
        return None, "no lines", "This transcript has no lines."
    if not run.get("has_speakers"):
        return pct, f"{reviewed}/{total}", f"{reviewed} of {total} lines ticked Reviewed. Speakers not identified yet."
    return pct, f"{reviewed}/{total}", f"{reviewed} of {total} lines ticked Reviewed."


def gaps_progress(saved):
    """(percent or None, bar text, tooltip) for the Gaps checked column, from the saved GAP_PROGRESS_KEY value."""
    data = read_json(saved, None) if isinstance(saved, (str, bytes)) or saved is None else saved
    if not isinstance(data, dict):
        return None, "not opened", "Suggested ranges has not been opened for this transcript version yet."
    checked, total = int(data.get("checked") or 0), int(data.get("total") or 0)
    if total <= 0:
        return 100, "no gaps", "Suggested ranges found no gaps with sound when it was last opened."
    return share(checked, total), f"{checked}/{total}", (f"{checked} of {total} gaps with sound marked checked in "
                                                         "Suggested ranges (as it was last closed).")


def rolls_progress(saved):
    """(percent or None, bar text, tooltip) for the Rolls checked column, from the saved ROLL_PROGRESS_KEY value."""
    data = read_json(saved, None) if isinstance(saved, (str, bytes)) or saved is None else saved
    if not isinstance(data, dict) or data.get("pct") is None:
        return None, "not opened", "The roll finder has not been opened (and closed) for this transcript version yet."
    pct = max(0, min(100, int(data.get("pct") or 0)))
    done, rows = data.get("done"), data.get("rows")
    tip = f"The roll finder's own figure when it was last closed: {pct}% of the session checked"
    if done is not None and rows is not None:
        tip += f" · ✓ {done} of {rows} rows ticked"
    return pct, f"{pct}%", tip + "."


def check_progress(saved):
    """v2.101: (percent or None, bar text, tooltip) for the Check session column, from the saved session_check.STATE_KEY value."""
    data = read_json(saved, None) if isinstance(saved, (str, bytes)) or saved is None else saved
    try:
        done, of, minutes, waits = (int(data.get(k) or 0) for k in ("done", "of", "minutes", "waits"))
    except (AttributeError, TypeError, ValueError):
        of = 0
    if of <= 0:
        return None, "not counted", "Check session has not been opened for this transcript version yet (in the editor: ✔ Check session)."
    tip = str(data.get("text") or "") + f"\nAs Check session last counted it on {format_day(data.get('day')) or 'an earlier day'}; it counts again when you open it in the editor."
    if done >= of:
        return 100, "✓ good enough", tip
    return share(done, of), f"{done}/{of}" + (f" · {minutes}{'+' if waits else ''} min" if minutes else ""), tip


def next_steps(run, missed=None, points=(), rolls=None):
    """v2.83: what is left to do for a session, the most useful for its notes first: [(key, text, why)]. run: a
    run_stats_list entry or None; missed: the Missed speech list kept for this version (None: never listened); points: the
    session's points; rolls: the saved ROLL_PROGRESS_KEY value."""
    if not run:
        return [("transcribe", "transcribe it", "There is no transcript yet.")]
    if not run.get("has_speakers"):
        return [("speakers", "identify the speakers", "Who said what decides who did what. Match voices and Missed speech follow by themselves.")]
    out = []
    heard = [h for h in missed or () if not h.get("little")]
    if heard:
        out.append(("missed", f"look at {len(heard)} stretch(es) of missed speech", "Someone talks there and the transcript has no line; what Whisper heard is ready to tick."))
    todo = sum(1 for p in points if p["state"] == "suggested")
    if not points:
        out.append(("points", "see what happened", "The session as points in order, to keep or put right."))
    elif todo:
        out.append(("points", f"check {todo} point(s) of what happened", "Keep, put right or dismiss them: kept points go in the session note."))
    pct, _text, _tip = rolls_progress(rolls)
    if pct is None:
        out.append(("rolls", "open the roll finder", "It has not been opened for this version: the notes have no rolls or fights without it."))
    elif pct < 100:
        out.append(("rolls", f"go on in the roll finder ({pct}% checked)", "Ticked rolls count for the statistics and achievements."))
    if int(run.get("reviewed") or 0) < int(run.get("segments") or 0):
        out.append(("lines", "check the most doubtful lines", "Editor → Show → ① Check first: about half of the wrong lines are in this third."))
    return out or [("export", "export it to Obsidian", "Everything here is checked.")]


def gap_key(start, end):
    return (round(float(start), 1), round(float(end), 1))


def marks_together(before, mine, now):
    """v2.149: the Checked marks a closing list saves: what is stored now (the phone may have ticked some meanwhile), with what was ticked in the
    list added and what was unticked there taken off. Each: [start, end, is_gap]."""
    key = lambda k: gap_key(k[0], k[1])
    had, have = {key(k) for k in before}, {key(k): list(k) for k in mine}
    out = {key(k): list(k) for k in now if key(k) not in had or key(k) in have}
    for k, v in have.items():
        if k not in had:
            out[k] = v
    return [out[k] for k in sorted(out)]


def gap_counts(ranges, checked_keys, gap_reason="Gap with sound"):
    """(checked, total) gaps with sound. A gap you marked checked that is no longer listed (re-transcribed and filled,
    for example) still counts as checked, so the share never drops because a gap was dealt with."""
    gaps = {gap_key(r["start"], r["end"]) for r in ranges if gap_reason in (r.get("reasons") or [])}
    # entries are (start, end) or (start, end, is_gap); only gaps count here
    checked = {gap_key(k[0], k[1]) for k in checked_keys if len(k) < 3 or k[2]}
    listed_checked = gaps & checked
    gone_checked = checked - gaps
    total = len(gaps) + len(gone_checked)
    return len(listed_checked) + len(gone_checked), total


def review_signature(segments, speaker_map):
    """A fingerprint of what voiceprints from Reviewed lines depend on: each Reviewed line's time and speaker, and the
    speaker mapping. Equal fingerprints -> saving voiceprints again would give the same result."""
    reviewed = [(round(float(s.get("start", 0) or 0), 2), round(float(s.get("end", 0) or 0), 2), str(s.get("speaker_id") or ""))
                for s in (segments or []) if s.get("speaker_confirmed")]
    mapping = {str(k): v for k, v in (speaker_map or {}).items() if not str(k).startswith("_")}
    body = json.dumps([reviewed, mapping], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(body.encode("utf-8")).hexdigest()


# ---- v2.68: sorting the session list by a column (a view only: the saved order is not changed) ----
def natural_key(text):
    """"Session 2" before "Session 10"."""
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", str(text or ""))]


def sort_value(column, rec, run=None, meta=None):
    """What a session sorts by in this column, or None when it has nothing there (those go last either way).
    column: title / played / speakers / gaps / rolls / check / size / imported. rec: a recordings row (mapping); run: the
    run_stats_list entry shown; meta: {key: saved value} holding the roll and gap progress."""
    meta = meta or {}
    keys = rec.keys() if hasattr(rec, "keys") else rec
    get = lambda k: rec[k] if k in keys else None
    if column == "title":
        return natural_key(shown_title(get("display_title") or "", get("filename") or ""))
    if column == "played":
        return parse_day(get("played_on")) or likely_day(get("file_modified")) or None
    if column == "imported":
        return str(get("imported_at") or "") or None
    if column == "size":
        return float(get("file_size") or 0)
    if column == "speakers":
        return speakers_progress(run)[0]
    if column == "gaps":
        return gaps_progress(meta.get(GAP_PROGRESS_KEY.format(run["id"])))[0] if run else None
    if column == "check":
        from .session_check import STATE_KEY
        return check_progress(meta.get(STATE_KEY.format(run["id"])))[0] if run else None
    if column == "rolls":
        return rolls_progress(meta.get(ROLL_PROGRESS_KEY.format(run["id"])))[0] if run else None
    return None


def sort_sessions(recs, column, descending=False, run_of=None, meta=None):
    """recs in the order of this column; sessions with nothing in it stay last, in their saved order."""
    run_of = run_of or (lambda rec: None)
    have, none = [], []
    for rec in recs:
        v = sort_value(column, rec, run_of(rec), meta)
        (none if v is None else have).append((v, rec))
    have.sort(key=lambda p: p[0], reverse=bool(descending))
    return [r for _v, r in have] + [r for _v, r in none]
