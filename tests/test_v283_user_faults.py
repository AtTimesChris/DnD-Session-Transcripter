"""v2.83: the faults found on the user's own screen on 20 Dec 2026. Made-up lines, names and sound."""
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app import missed_speech as ms
from app import number_check as nc
from app import recording_health as rh
from app.media import ffmpeg_executable
from test_v263_manual import DM, _dialog, seg
from test_v264_usability import _editor, app   # noqa: F401  (app is a fixture)
from test_v266_main_window import window   # noqa: F401  (a fixture)

EXE = ffmpeg_executable()
needs_ffmpeg = pytest.mark.skipif(not EXE, reason="FFmpeg is not there")


def line(i, a, b, text, sid="S1"):
    return {"_edit_id": f"e{i}", "start": a, "end": b, "speaker_id": sid, "text": text, "speaker_confirmed": False, "words": []}


def heard(a, b, text, over=False, words=True):
    said = text.split(); step = (b - a) / len(said)
    return {"start": a, "end": b, "group": "S1", "text": text, "little": over, "over": over,
            "words": [{"word": " " + w, "start": a + k * step, "end": a + (k + 1) * step} for k, w in enumerate(said)] if words else []}


# ---- 1. Listen again for numbers, and Missed speech ----
def test_counting_on_noise_is_not_offered_as_rolls():
    counted = [{"t": 100 + n * .1, "n": n, "again": n < 20} for n in range(3, 47) if n != 17]
    real = [{"t": 40.0, "n": 14, "again": True}, {"t": 103.0, "n": 9, "again": False}, {"t": 300.0, "n": 21, "again": False}]
    rows = nc.candidates(counted + real[:1] + real[2:], [line(1, 39, 41, "So."), line(2, 99, 105, "So it's going to be")])
    assert sorted(c["number"] for c in rows) == [14, 21]            # also from a list kept by an earlier listen
    clip = {"clip_start": 95.5, "clip_end": 105.5, "segments": [{"words": [{"word": f" {n}", "start": 97 + n * .1, "end": 97.05 + n * .1} for n in range(3, 20)]}]}
    assert nc.new_numbers([(97.0, 104.0)], [clip], []) == []
    assert len(nc.no_counting([(1, 12), (2, 13), (3, 14)])) == 3    # three rolls going up are rolls


def test_missed_speech_leaves_out_what_the_transcript_has():
    lines = [line(1, 10, 12, "I will."), line(2, 20.8, 21.4, "Two days."), line(3, 30, 33, "It's a long way to the mill."), line(4, 50, 52, "Left.")]
    offered = ms.without_repeats([heard(10, 12, "I will I will"), heard(19, 21.4, "They count that as two. Two days."),
                                  heard(30.5, 32, "it is a long way", over=True, words=False), heard(60, 61, "Left.")], lines)
    assert [h["text"] for h in offered] == ["They count that as two.", "Left."] and offered[0]["end"] < 20.8


def test_the_same_words_twice_in_the_list_are_offered_once():
    a = heard(5, 8, "I'm going to give you time to decide")
    b = heard(4.8, 8, "i am going to give you time to decide", over=True, words=False)
    assert ms.without_repeats([b, a], []) == [a]


def test_adding_does_not_repeat_a_line(app, tmp_path, monkeypatch):   # noqa: F811
    ed = _editor(tmp_path, [line(1, 0, 4, "We walk to the mill."), line(2, 10, 12, "Is anybody in here?")]); notes = []
    monkeypatch.setattr(ed, "_notify", notes.append)
    try:
        ed._add_missed([heard(1, 3, "walk to the mill"), heard(6, 7, "Left door.")])
        assert [s["text"] for s in ed._read_rows()] == ["We walk to the mill.", "Left door.", "Is anybody in here?"] and "1 left out" in notes[-1]
        ed._add_missed([heard(6, 7, "Left door.")])
        assert len(ed._read_rows()) == 3 and "Nothing added" in notes[-1]
    finally:
        ed._discard_unsaved = True; ed.reject()


# ---- 2. The sound device goes away ----
class _Player:
    def __init__(self, real):
        self.PlaybackState, self.state, self.at, self.played = type(real).PlaybackState, type(real).PlaybackState.PlayingState, 83000, 0
    def playbackState(self): return self.state
    def position(self): return self.at
    def stop(self): self.state, self.at = self.PlaybackState.StoppedState, 0
    def play(self): self.state = self.PlaybackState.PlayingState; self.played += 1
    def setPosition(self, p): self.at = p
    def setSource(self, _u): pass
    def mediaStatus(self): return None


def test_playback_comes_back_where_it_was_after_two_device_changes(app, tmp_path, monkeypatch):   # noqa: F811
    from PySide6.QtMultimedia import QMediaPlayer
    ed = _editor(tmp_path, [line(1, 0, 4, "Hello.")]); notes, real = [], ed.player
    try:
        audio = tmp_path / "a.wav"; audio.write_bytes(b"x"); ed._play_path = str(audio)
        ed.player = p = _Player(real); monkeypatch.setattr(ed, "_notify", notes.append)
        monkeypatch.setattr(ed, "_default_output_id", lambda: b"speaker")
        ed._recover_audio_output(); ed._recover_audio_output()      # the second before the first had loaded
        ed._audio_media_status_changed(QMediaPlayer.MediaStatus.LoadedMedia)
        assert p.at == 83000 and p.played == 1 and "00:01:23" in notes[0]
        monkeypatch.setattr(ed, "_default_output_id", lambda: b"")
        ed._recover_audio_output()                                    # nothing to play on
        assert "no sound output" in notes[-1] and p.played == 1
        monkeypatch.setattr(ed, "_default_output_id", lambda: b"speaker")
        ed._recover_audio_output(); ed._audio_media_status_changed(QMediaPlayer.MediaStatus.LoadedMedia)
        assert p.at == 83000 and p.played == 1                        # the place is kept; it does not start by itself
    finally:
        ed.player = real; ed._discard_unsaved = True; ed.reject()


# ---- 3. One copy per data folder ----
_SECOND = "import sys; from PySide6.QtCore import QCoreApplication; a=QCoreApplication([]); from app.one_copy import OneCopy; o=OneCopy(sys.argv[1]); print(o.claim(int(sys.argv[2])))"


def _start(folder, wait=8000, code=_SECOND):
    root = str(Path(__file__).resolve().parent.parent)
    return subprocess.Popen([sys.executable, "-c", code, str(folder), str(wait)], cwd=root, stdout=subprocess.PIPE, text=True,
                            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))


def test_a_second_start_shows_the_open_window(app, tmp_path):   # noqa: F811
    import time
    from app.one_copy import FREE, OneCopy
    first, shown = OneCopy(tmp_path), []
    assert first.claim() == FREE
    p = _start(tmp_path)
    end = time.monotonic() + 20
    while p.poll() is None and time.monotonic() < end:
        app.processEvents(); time.sleep(.01)
    assert p.communicate(timeout=5)[0].strip() == "shown"
    first.on_show(lambda: shown.append(1)); assert shown == [1]       # it came while the first was still opening
    silent = _start(tmp_path, 300); assert silent.communicate(timeout=20)[0].strip() == "silent"   # nobody answers: asked about
    first.release()
    assert OneCopy(tmp_path / "..").claim() == FREE                   # another data folder is its own
    assert _start(tmp_path).communicate(timeout=20)[0].strip() == "free"


def test_a_crash_does_not_lock_you_out(app, tmp_path):   # noqa: F811
    from app.one_copy import FREE, OneCopy
    p = _start(tmp_path, code=_SECOND + "; sys.stdout.flush(); import os; os._exit(9)")
    assert p.communicate(timeout=20)[0].strip() == "free" and (tmp_path / "app.lock").exists()
    only = OneCopy(tmp_path); assert only.claim() == FREE; only.release()


# ---- 4 and 5. Roll finder ----
def test_all_of_a_long_flag_can_be_read(app):   # noqa: F811
    d = _dialog([seg(10, DM, "Give me a perception check."), seg(14, "s1", "Fourteen.")])
    d.resize(1100, 700); d.show(); app.processEvents()
    long = "What happened gives this roll to somebody else " * 6
    d.shown[0]["flags"] = [long, "a second flag"]; d._show_details(0); app.processEvents()
    assert " ".join(long.split()) in d.details.text() and d.details.text().index("Flags") < d.details.text().index("What was said")
    assert d.details.height() >= d.details.heightForWidth(d.details.width())   # nothing cut off: the rest scrolls
    d.close()


def test_possible_rolls_share_the_width_and_told_ones_come_first(app):   # noqa: F811
    import app.roll_finder_dialog as rfd
    segs = [seg(0, DM, "Give me a persuasion check."), seg(1, "s1", "Fourteen."),   # a high score, but nobody tells of it
            seg(500, "s1", "It was 12, and I tell them a dull tale about the mill"), seg(900, "s2", "19.")]
    d = _dialog(segs); told = "Sam rolls Persuasion with disadvantage, gets 12, and argues at length that the mill is not for sale"
    d.ctx.points = lambda: [{"text": told, "start": 501, "who": "Tov", "state": ""}]
    d.all_rows, d.events = [], []
    win = rfd.PossibleRollsDialog(d); win.resize(1700, 500); win.show(); app.processEvents()
    try:
        assert win.items[0]["told"] and win.table.item(0, 5).text().startswith("What happened: ") and win.table.item(0, 5).font().bold()
        assert not any(c.get("told") for c in win.items[1:]) and "from What happened" in win.count.text()
        assert abs(win.table.columnWidth(4) - win.table.columnWidth(5)) <= 2 and win.table.columnWidth(4) > 150
        win._row_timer.timeout.emit(); wide = win.table.rowHeight(0)
        win.resize(900, 500); app.processEvents(); assert win._row_timer.isActive() or win.table.rowHeight(0) > wide   # on a busy PC its 60 ms are over already
        win._row_timer.timeout.emit(); assert win.table.rowHeight(0) > wide
    finally:
        win.close(); d.close()


# ---- 6. Damaged recordings ----
def _ff(*args):
    subprocess.run([EXE, "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True, stdin=subprocess.DEVNULL)


def _cut(src, dst, share):
    data = Path(src).read_bytes(); Path(dst).write_bytes(data[:int(len(data) * share)]); return Path(dst)


@pytest.fixture(scope="module")
def tone(tmp_path_factory):
    out = tmp_path_factory.mktemp("tone") / "tone.m4a"
    _ff("-f", "lavfi", "-i", "sine=300:d=200", "-ar", "16000", "-c:a", "aac", "-movflags", "+faststart", out); return out


@needs_ffmpeg
def test_what_is_wrong_in_plain_words(tmp_path, tone):
    def says(path):
        m = rh.measure(path, EXE); return " ".join(rh.faults(m)), rh.repairable(m)
    late = tmp_path / "late.m4a"; _ff("-i", tone, "-c", "copy", late)
    for name, data, words in (("empty.m4a", b"", "empty (0 bytes)"), ("zeros.m4a", bytes(9000), "nothing but zeros"), ("text.m4a", b"not a recording", "not a recording")):
        (tmp_path / name).write_bytes(data); text, fix = says(tmp_path / name); assert words in text and "copy it again" in text and not fix
    text, fix = says(_cut(late, tmp_path / "cut.m4a", .6)); assert "cut off before it was finished" in text and "cannot repair" in text and not fix
    picture = tmp_path / "picture.mp4"; _ff("-f", "lavfi", "-i", "color=s=64x64:d=2", picture)
    assert "no sound track" in says(picture)[0] and says(tone) == ("", False)


@needs_ffmpeg
def test_a_repair_makes_a_new_file_only_after_a_yes(window, app, tmp_path, tone, monkeypatch):   # noqa: F811
    from PySide6.QtWidgets import QMessageBox
    w, db, _tmp = window; bad = _cut(tone, tmp_path / "night.m4a", .5); was = hashlib.md5(bad.read_bytes()).hexdigest()
    asked, answer, notes = [], [QMessageBox.No], []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or answer[0]); monkeypatch.setattr(w, "_notify", notes.append)
    w._import_paths([str(bad)])
    assert "night (repaired).m4a" in asked[0] and "stops early" in notes[-1] and sorted(p.name for p in tmp_path.glob("night*")) == ["night.m4a"]
    answer[0] = QMessageBox.Yes; w._check_new_recordings([str(bad)])
    new = tmp_path / "night (repaired).m4a"; m = rh.measure(new, EXE)
    assert 90 < m["seconds"] < 105 and rh.faults(m) == [] and hashlib.md5(bad.read_bytes()).hexdigest() == was
    assert [r["filename"] for r in db.recordings(w.current_campaign_id)] == ["night.m4a", new.name]
    assert rh.repaired_name(bad).name == "night (repaired 2).m4a"   # never over a file that is there


# ---- 7. One undo capture ----
def test_reading_the_lines_straight_gives_the_same_as_row_by_row(app, tmp_path):   # noqa: F811
    segs = [line(i, i * 2.0, i * 2.0 + 1.5, f" line {i} ", f"S{i % 3}") for i in range(300)]
    ed = _editor(tmp_path, segs); ed.show(); app.processEvents()
    try:
        ed._ensure_row(150); ed._set_row_text(150, "typed in a built row"); ed._set_row_text(280, "typed in a row not built yet")
        assert ed._staged_segment(280) is not None and ed._staged_segment(150) is None
        slow = [ed._row_segment(r) for r in range(300)]; now = ed._read_rows()
        assert [{k: v for k, v in s.items() if k != "words"} for s in now] == slow
        assert now[150]["text"] == "typed in a built row" and now[280]["text"] == "typed in a row not built yet"
        ed._undo_capture(); ed.undo(); assert ed._read_rows()[280]["text"] == "line 280"
        ed.redo(); assert ed._read_rows()[280]["text"] == "typed in a row not built yet"
    finally:
        ed._discard_unsaved = True; ed.reject()


def test_the_launcher_survives_odd_signs_and_logs_the_end(tmp_path):
    log = tmp_path / "a.log"; root = Path(__file__).resolve().parent.parent
    code = "import sys; sys.stdout.reconfigure(encoding='utf-8'); print('\\u2192 \\u2691'); print('after'); sys.exit(3)"
    p = subprocess.run([sys.executable, str(root / "app" / "run_logged.py"), "--log", str(log), "--", sys.executable, "-c", code],
                       stdout=subprocess.DEVNULL, env=dict(os.environ, PYTHONIOENCODING="cp1252"), timeout=30)
    text = log.read_text(encoding="utf-8")
    assert p.returncode == 3 and "\u2192 \u2691" in text and "after" in text and "exit code 3" in text
