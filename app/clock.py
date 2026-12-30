"""How a moment in a recording is written, for every window and file. (The editor's own HH:MM:SS.mmm is transcript_editor.fmt_time.)"""


def clock(seconds):
    """1:02:03; nothing or less than nothing is 0:00:00."""
    s = max(0, int(float(seconds or 0)))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def long_clock(seconds):
    """01:02:03"""
    return clock(seconds).zfill(8)
