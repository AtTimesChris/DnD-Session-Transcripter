"""v2.111: which sessions' roll figures are out of date (Qt-free). The Campaign summary adds up the roll logs as they were saved when each session's
roll finder was last closed: found by the roll finder of that day, in the transcript of that day. main_window.work_out_rolls saves them again."""
from datetime import datetime

from .session_list import format_day

VERSION_KEY = "roll_log_version|{}"   # app_metadata, per transcript version: the program version that saved its roll log
UNSEEN_KEY = "roll_log_unseen|{}"     # the log as you last saw it, when it was worked out again without its window: "what is new" compares with it


def _number(version):
    return tuple(int(n) for n in str(version or "0").split(".") if n.isdigit())


def _time(text):
    try:
        t = datetime.fromisoformat(str(text))
        return t if t.tzinfo else t.astimezone()
    except ValueError:
        return None


def out_of_date(info, since):
    """info: [{"run", "name", "saved", "version", "edited"}] (Database.roll_log_info). -> those to work out again, each with "why": "found" (saved
    before version `since`, the last that changed what is found or counted), "edited" (the transcript changed after it was saved) or "never"."""
    out = []
    for x in info:
        saved, edited = _time(x.get("saved")), _time(x.get("edited"))
        why = "never" if saved is None else "found" if _number(x.get("version")) < _number(since) else "edited" if edited and edited > saved else ""
        if why:
            out.append(dict(x, why=why))
    return out


def in_words(old, of):
    """One line for the top of the Campaign summary, "" when every session is up to date. old: out_of_date(); of: how many sessions there are."""
    if not old:
        return ""
    count = {w: sum(x["why"] == w for x in old) for w in ("found", "edited", "never")}
    first = min((x["saved"] for x in old if x["why"] == "found"), default="")
    parts = [f"{count['found']} saved before the roll finder last got better (the oldest on {format_day(first)})" if count["found"] else "",
             f"{count['edited']} saved before you last changed the transcript" if count["edited"] else "", f"{count['never']} never opened in the roll finder" if count["never"] else ""]
    return f"The figures of {len(old)} of {of} sessions are out of date: " + ", ".join(p for p in parts if p) + "."
