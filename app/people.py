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


def plays(entry, characters):
    """The character of a speaker, "" when none is known. entry: the speaker in the transcript; characters: {player: character} of that session
    (Database.player_characters). Player Assignment goes first (v2.137: the one place for it), then what the transcript says."""
    player = str(entry.get("player") or "").strip().casefold()
    return next((c for p, c in (characters or {}).items() if c and player and str(p).casefold() == player), "") or str(entry.get("character") or "").strip()


def dm_ids(speaker_map):
    """{the speaker ids of the DM} in a transcript's speaker map (names that start with "_" are notes, not speakers)."""
    return {sid for sid, m in (speaker_map or {}).items() if not str(sid).startswith("_") and isinstance(m, dict) and (m.get("role") or "") == "DM"}


def load(db, campaign_id):
    """[{"player", "role", "nicknames", "character", "other_characters", "also", "hidden", "kept", "voices", "seconds", "sessions"}],
    the DM first, then by how many sessions they are in. kept: saved in the People window."""
    if db is None or not campaign_id or not hasattr(db, "people_rows"):
        return []
    people, unsaid = {}, {}

    def person(name):
        return people.setdefault(name.casefold(), {"player": name, "role": "", "nicknames": "", "character": "", "other_characters": "", "also": "", "hidden": False,
                                                   "kept": False, "voices": 0, "seconds": 0.0, "sessions": 0, "_roles": {}, "_nick": [], "_chars": [], "_recs": set()})
    for rec, mapping in db.speaker_maps(campaign_id):
        for sid, m in mapping.items():
            if str(sid).startswith("_") or not isinstance(m, dict):
                continue
            name, role = str(m.get("player") or "").strip(), str(m.get("role") or "")
            if name.casefold() in NOBODY or role not in (*PLAYS, "DM"):
                if role in ("", "Unknown") and name.casefold() not in NOBODY:   # v2.135: named, only the role was not chosen
                    unsaid.setdefault(name.casefold(), set()).add(rec)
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
        if p["role"] in ("Player", "DM"):
            recs |= unsaid.get(key, set())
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


def _spelled_alike(a, b):
    """Two spellings of one name, as typed in a hurry ("Thaila" for "Thalia Reed")."""
    from difflib import SequenceMatcher
    if _one_name(a, b):
        return True
    x, y = (str(n).casefold().split() for n in (a, b))
    return bool(x and y) and min(len(x[0]), len(y[0])) >= 4 and SequenceMatcher(None, x[0], y[0]).ratio() >= 0.8


def attendance(db, campaign_id, people=None):
    """v2.135: (sessions, {(session id, player casefolded): {"here", "character", "heard", "auto"}}) for everybody not hidden.
    By itself (auto): the players and the DM are in every session, a guest where a transcript names them; the character is the one played now, unless
    another one was written in that session's transcript. What was set by hand goes before that. heard: a transcript of the session names them."""
    people = [p for p in (load(db, campaign_id) if people is None else people) if not p.get("hidden")]
    sessions, chosen, cells = db.sessions_played(campaign_id), db.session_cast(campaign_id), {}
    for s in sessions:
        for p in people:
            key = p["player"].strip().casefold(); regular = p["role"] in ("Player", "DM")
            named = [m for mapping in s["maps"] for sid, m in mapping.items() if not str(sid).startswith("_") and isinstance(m, dict)
                     and str(m.get("player") or "").strip().casefold() == key and (m.get("role") in (*PLAYS, "DM") or (regular and m.get("role") != "Background"))]
            role = next((m["role"] for m in named if m.get("role") in (*PLAYS, "DM")), p["role"])
            now, character = str(p.get("character") or "") if p["role"] in PLAYS else "", ""
            if role in PLAYS:
                character = next((c for m in named if (c := str(m.get("character") or "").strip())), "") or now
                earlier = {c.casefold() for c in _parts(p.get("other_characters"))}
                if now and character.casefold() not in earlier and _spelled_alike(character, now):
                    character = now
            auto = (regular or bool(named), character)
            here, name = chosen.get((s["id"], key), auto)
            cells[s["id"], key] = {"here": here, "character": (name or character) if here else "", "heard": bool(named), "auto": auto}
    return sessions, cells


def told_apart(sessions):
    """v2.157: the titles of attendance()'s sessions to choose from; the day beside one that two sessions have, and its place in the list when that is not enough."""
    titles = [s["title"] for s in sessions]; out = [t if titles.count(t) == 1 else f"{t} · {s['day']}" if s["day"] else t for t, s in zip(titles, sessions)]
    return [t if out.count(t) == 1 else f"{t} · number {n} in the list" for n, t in enumerate(out, 1)]


def voice_lines(db, campaign_id):
    """v2.137: {player casefolded: [(session title, Reviewed lines, seconds)]}: what Match voices learns each voice from. Of each session the version with the most
    Reviewed lines. (Identify speakers compares whole voice groups, which count only when they are nearly all one person: db.voice_counts.)"""
    from .line_voice import reviewed_lines
    titles, out = {s["id"]: s["title"] for s in db.sessions_played(campaign_id)}, {}
    for rec, segments, mapping in db.reviewed_versions(campaign_id):
        here = {}
        for (a, b), who in reviewed_lines(segments, mapping):
            n, sec = here.get(who.casefold(), (0, 0.0)); here[who.casefold()] = (n + 1, sec + (b - a) / 1000)
        for who, (n, sec) in here.items():
            out.setdefault(who, []).append((titles.get(rec, ""), n, sec))
    order = {t: i for i, t in enumerate(titles.values())}
    return {who: sorted(x, key=lambda t: order.get(t[0], 0)) for who, x in out.items()}


def differences(db, campaign_id, people):
    """v2.137: where a transcript says something else about a player than Player Assignment: [{"run", "recording", "title", "sid", "player", "role", "character"}], role and
    character being (as it is, as it should be) or None. An earlier character is right where it is, and so is what you set in Who was in which session."""
    known = {p["player"].strip().casefold(): p for p in people if not p.get("hidden")}
    chosen, titles, out = db.session_cast(campaign_id), {s["id"]: s["title"] for s in db.sessions_played(campaign_id)}, []
    for run, rec, mapping in db.run_speaker_maps(campaign_id):
        for sid, m in mapping.items():
            if str(sid).startswith("_") or not isinstance(m, dict):
                continue
            who = str(m.get("player") or "").strip().casefold(); p = known.get(who)
            if not p or m.get("role") == "Background":
                continue
            was_role, was = str(m.get("role") or "Unknown"), str(m.get("character") or "").strip()
            role = (was_role, p["role"]) if was_role != p["role"] and (was_role == "Unknown" or p["role"] in ("Player", "DM")) else None
            should = (chosen.get((rec, who)) or (True, ""))[1] or str(p.get("character") or "")
            earlier = {c.casefold() for c in _parts(p.get("other_characters"))}
            character = (was, should) if p["role"] in PLAYS and should and was != should and (was.casefold() not in earlier or (rec, who) in chosen) else None
            if role or character:
                out.append({"run": run, "recording": rec, "title": titles.get(rec, ""), "sid": sid, "player": p["player"], "role": role, "character": character})
    return out


def difference_lines(found):
    """One line for each session and player: "Session 5 · Sam: no character (should be Thorn), role not chosen (should be Player)"."""
    out = {}
    for d in found:
        parts = []
        if d["character"]:
            parts.append((f"plays {d['character'][0]}" if d["character"][0] else "no character") + f" (should be {d['character'][1]})")
        if d["role"]:
            parts.append(("role not chosen" if d["role"][0] == "Unknown" else f"is {d['role'][0]}") + f" (should be {d['role'][1]})")
        line = f"{d['title']} · {d['player']}: {', '.join(parts)}"; out[line] = out.get(line, 0) + 1
    return [k + (f", in {n} versions" if n > 1 else "") for k, n in out.items()]


def played(sessions, cells, player):
    """Which character this player had in which sessions: [{"character", "sessions": [(title, day)]}] in the order they were first played.
    A character written two ways ("Thal", "Thalia Reed") counts as one when one begins like the other."""
    out = []
    for s in sessions:
        cell = cells.get((s["id"], str(player).strip().casefold()))
        if not cell or not cell["here"]:
            continue
        name = cell["character"]
        same = next((x for x in out if _one_name(x["character"], name)), None)
        if same is None:
            out.append({"character": name, "sessions": [(s["title"], s["day"])]})
        else:
            same["character"] = max(same["character"], name, key=len); same["sessions"].append((s["title"], s["day"]))
    return out


def sheets(db, campaign_id):
    """{character, casefolded: (the summary of the newest version kept, when it was checked, its link)}"""
    from .ddb_import import character_id_from_url
    newest, out = {}, {}
    for snap in db.character_snapshots(campaign_id):   # newest first
        newest.setdefault(str(snap["ddb_id"]), snap)
    for e in db.campaign_dictionary_entries(campaign_id):
        if not e["source_url"]:
            continue
        try:
            snap = newest.get(character_id_from_url(e["source_url"]))
        except ValueError:
            snap = None
        out[str(e["canonical_name"]).casefold()] = (snap["summary"] if snap else {}, str(snap["last_checked"] if snap else "")[:10], e["source_url"])
    return out


def cast_lines(db, campaign_id):
    """The main window's list: [(player, line, tooltip)] of the DM, the players, and the guests who have a character."""
    people = [p for p in load(db, campaign_id) if not p["hidden"] and (p["role"] in ("Player", "DM") or p["character"])]
    if not people:
        return []
    (sessions, cells), known, out = attendance(db, campaign_id, people), sheets(db, campaign_id), []
    for p in people:
        n = sum(cells[s["id"], p["player"].casefold()]["here"] for s in sessions)
        summary = (known.get(p["character"].casefold()) or ({},))[0] if p["role"] in PLAYS else {}
        what = "DM" if p["role"] == "DM" else (p["character"] or "no character yet") + (f" · level {summary['level']}" if summary.get("level") else "")
        out.append((p["player"], f"{p['player']} · {what}", "\n".join(x for x in (sheet_line(summary), f"In {n} of {len(sessions)} session(s).", "Double-click to change who plays whom.") if x)))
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
