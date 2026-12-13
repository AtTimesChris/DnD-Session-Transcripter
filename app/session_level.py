"""v2.82: the level the party was at the start of a session, set by hand (Qt-free). Level-ups are not always said on the
recording, so nothing here is guessed from the words: a level you set holds for the sessions after it, until you set
another. Kept in app_metadata (no new database column)."""

LEVEL_KEY = "session_level|{}"      # per recording: 1-20, or not there


def _number(value):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 20 else None


def session_levels(recording_ids, saved):
    """{recording id: (level, the id it was set on)} for the sessions in order; saved: {LEVEL_KEY: value}."""
    out, now = {}, None
    for rid in recording_ids:
        n = _number((saved or {}).get(LEVEL_KEY.format(rid)))
        if n:
            now = (n, rid)
        if now:
            out[rid] = now
    return out


def levels_of(db, campaign_id):
    ids = [r["id"] for r in db.recordings(campaign_id)]
    return session_levels(ids, db.meta_many([LEVEL_KEY.format(i) for i in ids]))


def sheets_at(snaps, level):
    """The kept sheet versions of that level, or all of them when there is none (or no level is set)."""
    return [s for s in snaps if level and _number((s.get("summary") or {}).get("level")) == level] or list(snaps)


def stale_note(sheet_level, level):
    """What to say when the sheet used is of another level than the session; '' when it fits or is not known."""
    from .ddb_character import proficiency_bonus
    sheet_level, level = _number(sheet_level), _number(level)
    if not sheet_level or not level or sheet_level == level:
        return ""
    a, b = proficiency_bonus(sheet_level), proficiency_bonus(level)
    return (f"the sheet is level {sheet_level}, this session starts at level {level}: "
            + (f"proficiency is +{a} on the sheet and was +{b}" if a != b else "the proficiency bonus is the same, but ability scores, "
               "hit points and spells may differ"))


def level_up_matters(sheet_level, level, said=None):
    """Whether a roll after a level-up said in the session may be off the sheet. said: the level the DM named, if any.
    Not when the sheet is already of the new level."""
    new = _number(said) or (_number(level) + 1 if _number(level) else None)
    return not (new and _number(sheet_level) == new)
