"""v2.89: the people of a campaign in one list (Campaign → People…): who plays, their nicknames, the character they play now. Qt-free.

Everything the program knows already is put together here: the People window's own table (role, nicknames, earlier characters), the
character each player plays (player_characters, which the roll finder and the stats read), the character's other names (Campaign names),
the speakers set in the transcripts, and the voices learned. So the list is there before anybody types in it, and what is set in it is
used where it always was."""

PLAYS = ("Player", "Guest")
NOBODY = {"", "unknown", "unmapped", "?", "dm", "background", "npc", "everyone", "several"}


def _parts(text):
    out = []
    for x in str(text or "").split(","):
        x = x.strip()
        if x and x.casefold() not in {y.casefold() for y in out}:
            out.append(x)
    return out


def load(db, campaign_id):
    """[{"player", "role", "nicknames", "character", "other_characters", "also", "hidden", "kept", "voices", "seconds", "sessions"}],
    the DM first, then by how many sessions they are in. kept: saved in the People window."""
    if db is None or not campaign_id or not hasattr(db, "people_rows"):
        return []
    people = {}

    def person(name):
        return people.setdefault(name.casefold(), {"player": name, "role": "", "nicknames": "", "character": "", "other_characters": "", "also": "", "hidden": False,
                                                   "kept": False, "voices": 0, "seconds": 0.0, "sessions": 0, "_roles": {}, "_nick": [], "_chars": [], "_recs": set()})
    for rec, mapping in db.speaker_maps(campaign_id):
        for sid, m in mapping.items():
            if str(sid).startswith("_") or not isinstance(m, dict):
                continue
            name, role = str(m.get("player") or "").strip(), str(m.get("role") or "")
            if name.casefold() in NOBODY or role not in (*PLAYS, "DM"):
                continue
            p = person(name); p["_roles"][role] = p["_roles"].get(role, 0) + 1; p["_recs"].add(rec)
            p["_nick"] += _parts(m.get("player_nicknames"))
            if str(m.get("character") or "").strip():
                p["_chars"].append(str(m["character"]).strip())
    plays = {str(k).casefold(): (k, v) for k, v in (db.player_characters(campaign_id) or {}).items()}
    for key, (name, _c) in plays.items():
        if key not in NOBODY:
            person(name)
    saved = db.people_rows(campaign_id)
    for row in saved.values():
        person(row["player"])
    also = {str(e["canonical_name"]).casefold(): str(e["also_known_as"] or "") for e in db.campaign_dictionary_entries(campaign_id)}
    voices = {}
    for who, _role, n, seconds, runs in db.voice_counts(campaign_id):
        k = str(who or "").strip().casefold(); a, b, c = voices.get(k, (0, 0.0, 0)); voices[k] = (a + int(n or 0), b + float(seconds or 0), c + int(runs or 0))
    for key, p in people.items():
        roles, nick, chars, recs = p.pop("_roles"), p.pop("_nick"), p.pop("_chars"), p.pop("_recs")
        p["role"] = max(roles, key=roles.get) if roles else "Player"
        p["nicknames"] = ", ".join(_parts(",".join(nick)))
        p["character"] = (plays.get(key) or ("", ""))[1] or ""
        if not p["character"] and chars and p["role"] in PLAYS:
            p["character"] = max(chars, key=chars.count)
        p["sessions"] = len(recs); p["voices"], p["seconds"], p["voice_runs"] = voices.get(key, (0, 0.0, 0))
        if key in saved:
            row = saved[key]
            p.update(player=row["player"], role=row["role"], nicknames=row["nicknames"], other_characters=row["other_characters"], hidden=bool(row["hidden"]), kept=True)
            p["character"] = (plays.get(key) or ("", ""))[1] or ""   # an emptied character stays empty
        p["also"] = also.get(p["character"].casefold(), "") if p["character"] else ""
    return sorted(people.values(), key=lambda p: (p["hidden"], p["role"] != "DM", -p["sessions"], p["player"].casefold()))


def by_name(people):
    """{name or nickname, casefolded: person}. A nickname two people have, or that is somebody's name, names nobody by itself."""
    if isinstance(people, dict):
        return people
    shown = [p for p in people or () if not p.get("hidden")]
    out, count = {}, {}
    for p in shown:
        for n in {x.casefold() for x in _parts(p.get("nicknames"))}:
            count[n] = count.get(n, 0) + 1; out[n] = p
    out = {n: p for n, p in out.items() if count[n] == 1}
    out.update({p["player"].casefold(): p for p in shown})
    return out


def filled(entry, people, before=None):
    """A speaker's mapping with what the list knows about that player: role, nicknames and character, only where nothing was set, or where it belongs to
    the person who was there before (before)."""
    p = by_name(people).get(str(entry.get("player") or "").strip().casefold())
    out, before = dict(entry), before or {}
    was = lambda field: str(entry.get(field) or "").strip()
    another = bool(before) and str(entry.get("player") or "").strip().casefold() != before["player"].casefold()
    if p is None:
        if another:   # somebody not in the list, or nobody: the nickname and character were the other person's
            out["player_nicknames"], out["character"] = "", ""
        return out
    if p["role"] and (was("role") in ("", "Unknown", "Unmapped") or (before and was("role") == before.get("role"))) and was("role") != p["role"]:
        out["role"], out["include_in_notes"] = p["role"], p["role"] in ("Player", "DM")
    if not was("player_nicknames") or another:
        out["player_nicknames"] = p.get("nicknames") or ""
    character = p.get("character") or "" if p["role"] in PLAYS else ""
    if not was("character") or another:
        out["character"] = character
    return out


def with_people(speaker_map, people):
    """The mapping with every nickname and character the list knows for its players (for finding out who a name means)."""
    names, out = by_name(people), {}
    for sid, m in (speaker_map or {}).items():
        p = names.get(str(m.get("player") or "").strip().casefold()) if isinstance(m, dict) else None
        if p:
            m = dict(m, player_nicknames=", ".join(_parts(f"{m.get('player_nicknames') or ''},{p.get('nicknames') or ''}")),
                     character=m.get("character") or p.get("character") or "")
        out[sid] = m
    return out


def problems(people):
    """What to put right before saving: two rows with one name, or a player's character that two people play."""
    out, seen, chars = [], set(), {}
    for p in people:
        k = p["player"].casefold()
        if k in seen:
            out.append(f"{p['player']} is there twice.")
        seen.add(k)
        c = (p.get("character") or "").casefold()
        if c and not p.get("hidden") and p["role"] in PLAYS:
            if c in chars:
                out.append(f"{p['character']} is played by both {chars[c]} and {p['player']}.")
            chars[c] = p["player"]
    return out


def _one_name(a, b):
    """"Thal" and "Thalia Reed" are one character; Marcus and Marcella are two, and "The Baron" and "The Fox"."""
    x, y = ([w for w in str(n).casefold().split() if w not in ("the", "sir", "lady", "lord", "captain", "dr", "dr.")] for n in (a, b))
    if not x or not y:
        return str(a).strip().casefold() == str(b).strip().casefold()
    return x[0] == y[0] or (min(len(x[0]), len(y[0])) >= 3 and (x[0].startswith(y[0]) or y[0].startswith(x[0])))


def played(sessions, player):
    """Which character this player had in which sessions: [{"character", "sessions": [(title, day)]}] in the order they were first played.
    sessions: database.sessions_played. A character written two ways in one line ("Thal", "Thalia Reed") counts as one when one begins like the other."""
    out = []
    for title, day, mapping in sessions:
        names = [str(m.get("character") or "").strip() for sid, m in mapping.items() if not str(sid).startswith("_") and isinstance(m, dict) and str(m.get("role") or "") in (*PLAYS, "DM")
                 and str(m.get("player") or "").strip().casefold() == str(player).strip().casefold()]
        if not names:
            continue
        name = next((n for n in names if n), "")
        same = next((x for x in out if _one_name(x["character"], name)), None)
        if same is None:
            out.append({"character": name, "sessions": [(title, day)]})
        else:
            same["character"] = max(same["character"], name, key=len); same["sessions"].append((title, day))
    return out


def sheet_line(summary):
    """A character sheet in one line: "Rogue 3, Halfling · 22 hit points · AC about 16 · passive Perception 13"."""
    s = summary or {}
    what = ", ".join(str(x) for x in (s.get("classes"), s.get("race")) if x)
    passive = s.get("passive") if isinstance(s.get("passive"), dict) else {}
    seen = next((v for k, v in passive.items() if "perc" in str(k).casefold()), None)
    parts = [what, f"{s['hp_max']} hit points" if s.get("hp_max") else "", f"AC about {s['ac_estimate']}" if s.get("ac_estimate") else "",
             f"passive Perception {seen}" if seen else "", f"{len(s['spells'])} spells" if s.get("spells") else ""]
    return " · ".join(p for p in parts if p)
