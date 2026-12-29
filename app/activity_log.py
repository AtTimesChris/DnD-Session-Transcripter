"""v2.81.1: what you do in the program, one dated line each in logs\\LocalSessionKeeper.log, so a finished test can be
found there (tools/check_testing.py) and a problem can be followed back.

Logged for every window without extra code there: windows opened and closed, buttons, tick boxes, menu items, shortcuts,
tabs, dropdown choices and message boxes (activity_watch.seen, called by wheel_guard's event filter: one filter only).
Results are logged where they happen: notices.notify ("Note"), the database's saves ("Saved") and result() calls.

Never logged: typing itself, so no edited transcript lines, passwords or D&D Beyond cookie. Short texts the program shows
(notes, messages, choices in lists, a roll's target) are, cut to 160 characters; they can hold names. It stays on this PC.
Logging must never stop the program, so every entry point swallows its own errors.
"""
import logging
import re

MAX = 160
_last = {}


def clean(text, most=MAX):
    """One short line: no formatting, no line breaks (they would look like separate log lines)."""
    text = re.sub(r"<[^<>]{1,80}>", " ", str(text or "")).replace("&&", "\0").replace("&", "").replace("\0", "&")
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 1] + "…"


def result(what, *details):
    """A finished action and what came of it: result("Text size", "11 pt")."""
    try:
        logging.getLogger("localsessionkeeper").info("%s", " | ".join([what] + [clean(d) for d in details]))
    except Exception:
        pass


def once(what, *details):
    """Like result(), but not again while nothing changed (for things worked out many times over)."""
    if _last.get(what) != details:
        _last[what] = details
        result(what, *details)


# ---- saves: one line per finished database write (no values that hold what you typed) ----
SAVES = {"create_campaign": "campaign created", "update_campaign": "campaign", "delete_campaign": "campaign deleted",
         "set_recording_order": "recording order", "delete_transcript_run": "transcript version deleted",
         "save_transcript": "new transcript version", "save_voiceprints": "voiceprints", "clear_voiceprints": "voiceprints cleared",
         "record_learned_correction": "learned correction", "record_name_review_decision": "name decision",
         "set_reference_level": "book level", "add_campaign_name": "campaign name added", "add_quote": "quote added",
         "update_quote": "quote", "set_quote_said_as": "quote Said as", "set_quote_note": "quote note", "remove_quote": "quote removed",
         "add_session_event": "event added", "update_session_event": "event", "delete_session_event": "event removed",
         "add_quest": "quest added", "update_quest": "quest", "delete_quest": "quest removed",
         "set_recording_title": "session title", "set_recording_played_on": "session date", "set_roll_types": "roll types",
         "save_player_characters": "player characters", "save_session_cast": "who was in which session", "save_campaign_dictionary": "campaign names",
         "save_reference_source": "book", "relink_reference_source": "book file", "set_reference_category": "book category",
         "delete_reference_source": "book removed", "save_campaign_fact": "fact added", "update_campaign_fact": "fact",
         "delete_campaign_fact": "fact removed", "save_vault_index": "vault index", "save_roll_log": "roll log"}


def log_saves(cls):
    """Class decorator for Database: the methods in SAVES log "Saved | <what>" once they finished without an error."""
    import functools

    def wrap(fn, label):
        @functools.wraps(fn)
        def inner(self, *args, **kwargs):
            out = fn(self, *args, **kwargs)
            result("Saved", label)
            return out
        return inner
    for name, label in SAVES.items():
        setattr(cls, name, wrap(getattr(cls, name), label))
    return cls
