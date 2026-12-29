"""v2.72: the session note for Obsidian (the local version of a recap page): who played, quotes, achievements, luck,
combat and roll stats, with a link to the transcript note. Qt-free; tested in tests/test_v272_notes.py.

The note is yours to write in. Each generated part sits between two marker lines:

    %% sk:begin quotes %%
    ...
    %% sk:end quotes %%

(Obsidian hides %% comments in reading view.) A new export replaces only what is between a part's markers. Everything
else in the note, and the Recap and My notes headings it starts with, is never touched: so the generated parts stay up
to date while your own writing stays. Delete a part's two marker lines to keep that part as it is for good."""
import re
from pathlib import Path

from .achievements import achievements, as_text, coverage
from .luck import luck_table, line as luck_line
from .quotes import clock, quotes_markdown
from .roll_finder import combat_log, session_stats
from .death_saves import death_saves, line as death_line
from .talk_time import by_person, minutes_text, share_text, to_remember

SECTIONS = [("recap", "Recap from your points"), ("party", "Party"), ("carried", "From last time"), ("points", "What happened"), ("cards", "Characters"), ("events", "Events"), ("quests", "Quests"), ("quotes", "Quotes"), ("remember", "To remember"),
            ("achievements", "Achievements"), ("combat", "Combat"), ("rolls", "Rolls"), ("luck", "Luck"), ("links", "Transcript")]
_BLOCK = "%% sk:begin {key} %%\n{body}\n%% sk:end {key} %%"
_STAT_COLS = [("rolls", "Rolls"), ("pass", "Passed"), ("fail", "Failed"), ("nat20", "Nat 20"), ("nat1", "Nat 1"),
              ("hits", "Hits"), ("misses", "Misses"), ("damage_dealt", "Damage dealt"), ("damage_taken", "Damage taken"),
              ("kills", "Kills"), ("downs", "Went down"), ("healing_done", "Healing done"), ("healing_received", "Healing received"),
              ("healing_est", "Healing (estimated)")]


def _link(name, alias=""):
    return f"[[{name}|{alias}]]" if alias and alias != name else f"[[{name}]]"


def party_lines(speaker_map, talk=None):
    """Who played, from the speaker mapping: "- Character (Player)" lines; the DM first.
    talk (v2.75): {player name folded: "42 min talking, 31%"} added to that person's line."""
    rows = []
    talk = talk or {}
    said = lambda player: (f" · {talk[player.casefold()]}" if player and player.casefold() in talk else "")
    for sid, m in sorted((speaker_map or {}).items()):
        if not isinstance(m, dict):
            continue
        player, character, role = (m.get("player") or "").strip(), (m.get("character") or "").strip(), (m.get("role") or "").strip()
        if not player and not character:
            continue
        if role == "DM":
            rows.append((0, f"- DM: {player or 'DM'}" + said(player)))
        elif role in ("", "Player", "Guest"):
            who = f"{_link(character)} ({player})" if character and player else (_link(character) if character else player)
            rows.append((1 if role != "Guest" else 2, f"- {who}" + (" (guest)" if role == "Guest" else "") + said(player)))
    seen, out = set(), []
    for _order, text in sorted(rows):
        if text not in seen:
            seen.add(text); out.append(text)
    return out


def talk_shares(segments, speaker_map):
    """v2.75: {player folded: "42 min talking, 31%"} for the people in the speaker mapping, from the lines' lengths."""
    people = [p for p in by_person(segments, speaker_map) if p[0] and p[2] > 0]
    total = sum(p[2] for p in people)
    return {name.casefold(): f"{minutes_text(secs)} talking, {share_text(secs, total)}" for name, _role, secs, _n in people}


def character_cards(stats, characters=None):
    """v2.77 (your answer: cards in the Obsidian note): one callout card per character with the evening at a glance.
    stats: session_stats() without the unset row; characters: {player: character}, to name the player too."""
    players = {str(c).strip().casefold(): p for p, c in (characters or {}).items() if c}
    cards = []
    for who, s in sorted((stats or {}).items(), key=lambda kv: kv[0].casefold()):
        if who == "DM" or not s.get("rolls") and not s.get("damage_taken") and not s.get("attacked"):
            continue
        player = players.get(who.casefold())
        lines = [f"> [!abstract] {who}" + (f" ({player})" if player and player.casefold() != who.casefold() else "")]
        rolls = [f"{s.get('rolls', 0)} rolls", f"{s.get('pass', 0)} passed", f"{s.get('fail', 0)} failed"]
        rolls += [t for t, n in ((f"{s.get('nat20', 0)} natural 20", s.get("nat20")), (f"{s.get('nat1', 0)} natural 1", s.get("nat1"))) if n]
        lines.append("> " + " · ".join(rolls))
        fight = []
        if s.get("attacks") or s.get("hits") or s.get("misses"):
            fight.append(f"{s.get('hits', 0)} of {s.get('hits', 0) + s.get('misses', 0)} attacks hit")
        fight += [t for t, n in ((f"{s.get('damage_dealt', 0)} damage dealt", s.get("damage_dealt")),
                                 (f"{s.get('damage_taken', 0)} taken", s.get("damage_taken")),
                                 (f"{s.get('kills', 0)} kill(s)", s.get("kills")), (f"went down {s.get('downs', 0)}×", s.get("downs")),
                                 (f"{s.get('healing_done', 0)} healing done", s.get("healing_done"))) if n]
        if fight:
            lines.append("> " + " · ".join(fight))
        cards.append("\n".join(lines))
    return "\n\n".join(cards)


def talk_split_line(segments, talk_choices, speaker_map):
    """v2.77 (N99): '- Talk: 1 h 2 min in character · 20 min NPCs · 35 min about the game (guessed, N set by you)'."""
    from .talk_kind import chosen, minutes_by_kind
    dm = {sid for sid, m in (speaker_map or {}).items() if isinstance(m, dict) and (m.get("role") or "") == "DM"}
    by = minutes_by_kind(segments, talk_choices or {}, dm)
    if not any(by[k] for k in ("character", "npc", "narration", "table", "chat")):
        return ""
    mine = sum(1 for s in segments if chosen(talk_choices or {}, s.get("start", 0)))
    chat = f" · {minutes_text(by['chat'])} joking / off topic" if by["chat"] else ""   # v2.79: only set by you
    narr = f"{minutes_text(by['narration'])} narration · " if by["narration"] else ""   # v2.80.3: the DM describing
    return (f"- Talk: {minutes_text(by['character'])} in character · {minutes_text(by['npc'])} NPCs · {narr}"
            f"{minutes_text(by['table'])} about the game{chat} "
            f"({'guessed' if not mine else f'guessed, {mine} line(s) set by you'})")


def fights_line(roll_rows, ends=()):
    """'- Fights: 2, 24 min in all (0:41:00–0:55:10, 2:10:00–2:20:00)' from the roll finder's rows; '' when none."""
    from .stats_more import fights
    found = fights(list(roll_rows or ()), ends=ends)
    if not found:
        return ""
    total = sum(f["end"] - f["start"] for f in found)
    spans = ", ".join(f"{clock(f['start'])[:7]}–{clock(f['end'])[:7]}" for f in found)
    return f"- Fights: {len(found)}, {minutes_text(total)} in all ({spans})"


def character_of(speaker_map, characters=None):
    """speaker id -> the character name used in notes ('' for the DM)."""
    chars = {str(p).casefold(): c for p, c in (characters or {}).items() if c}

    def who(sid):
        m = (speaker_map or {}).get(sid)
        m = m if isinstance(m, dict) else {}
        if (m.get("role") or "") == "DM":
            return ""
        player = (m.get("player") or "").strip()
        return (m.get("character") or "").strip() or chars.get(player.casefold(), "") or player
    return who


def stats_names(rows):
    return sorted({r["character"] for r in rows or () if r.get("character") and r.get("role") != "DM"})


def fight_bars(rows, ends=(), blocks=10):
    """v2.84 (N136): per fight, what each character dealt and took, as bars in a table (the longest bar in the session is
    `blocks` long). [] when no fight has a figure."""
    from .fight_log import damage_to
    from .stats_more import fights
    rows = [r for r in rows or () if not r.get("contest")]
    party = sorted({r["character"] for r in rows if r.get("character") and r.get("role") != "DM"})
    found = []
    for f in fights(rows, ends=ends):
        inside = [r for r in rows if f["start"] <= float(r.get("start") or 0) <= f["end"]]
        dealt, taken = {}, {}
        for r in inside:
            if r.get("kind") == "damage" and r.get("damage") is not None and r.get("character") in party and r.get("role") != "DM":
                dealt[r["character"]] = dealt.get(r["character"], 0) + int(r["damage"])
        for _t, who, n, _r in damage_to(inside, party):
            taken[who] = taken.get(who, 0) + n
        if dealt or taken:
            found.append((f, dealt, taken))
    top = max((n for _f, d, t in found for n in list(d.values()) + list(t.values())), default=0)
    if not top:
        return []
    bar = lambda n: f"{'█' * max(1, round(blocks * n / top))} {n}" if n else ""
    out = ["Damage per fight (totals said):", "", "| Fight | Character | Dealt | Taken |", "|---|---|:---|:---|"]
    for i, (f, dealt, taken) in enumerate(found, 1):
        for k, who in enumerate(sorted(set(dealt) | set(taken), key=lambda w: (-dealt.get(w, 0), w))):
            out.append(f"| {str(i) + ' at ' + clock(f['start']) if not k else ''} | {who} | {bar(dealt.get(who, 0))} | {bar(taken.get(who, 0))} |")
    return out


def build_sections(title, speaker_map=None, quotes=(), roll_rows=(), transcript_note="", checked_only=True, characters=None,
                   segments=None, talk_choices=None, events=None, quests=None, recording_id="", titles=None, carried=None, points=None,
                   award_names=None, recap=""):
    """-> {key: markdown body} for every part of SECTIONS (a part with nothing to say gets a one-line note)."""
    from .events import events_markdown, quests_markdown
    rows = list(roll_rows or ())
    out = {"recap": recap or ""}   # v2.86: only when you ticked it in the recap's window; the one part that may be empty
    # v2.77: events (stretches you titled) and quests
    out["events"] = events_markdown(list(events or ()), list(quotes or ()), rows) or \
        "_No events marked yet (editor: select lines → ⋯ More → Events…)._"
    from .session_points import points_markdown   # v2.83
    waiting = sum(1 for p in points or () if p.get("state") == "suggested")   # v2.84.1: only kept points are exported: say what waits
    out["points"] = points_markdown(points, events) or ("_No points kept yet" + (f": {waiting} suggestion{'s' * (waiting != 1)} to check" if waiting else "")
                                                        + " (editor: 📜 What happened)._")
    out["quests"] = quests_markdown(list(quests or ()), recording_id, titles) or "_No quests yet (editor: ⋯ More → Quests…)._"
    party = party_lines(speaker_map, talk_shares(segments, speaker_map) if segments else None)
    if segments and party:
        length = max((float(s.get("end") or 0) for s in segments), default=0.0)
        party.append(f"- Recording: {minutes_text(length)}")
        from .fight_log import fight_ends
        fight_line = fights_line(roll_rows, fight_ends(segments, [k for k, m in (speaker_map or {}).items() if isinstance(m, dict) and (m.get("role") or "") == "DM"]))   # v2.82 (N99): minutes in fights
        if fight_line:
            party.append(fight_line)
        split = talk_split_line(segments, talk_choices, speaker_map)   # v2.77 (N99)
        if split:
            party.append(split)
    out["party"] = "\n".join(party) if party else "_Map the speakers to players in the transcript editor to list who played._"
    # v2.82 (N166): from the sessions before (worked out by the export, which goes through them in order)
    out["carried"] = ("\n".join(carried) + "\n\n_From what was said aloud; check against the D&D Beyond sheets._" if carried else
                      "_Nothing said aloud about hit points or inspiration carries over to this session._")
    out["quotes"] = "\n".join(quotes_markdown(list(quotes or ()), characters=characters).split("\n")[2:]).strip() or "_No quotes kept yet._"
    def _name(sid):
        m = (speaker_map or {}).get(sid)
        m = m if isinstance(m, dict) else {}
        return (m.get("player") or "").strip() or (m.get("character") or "").strip() or "Someone"
    notes = to_remember(segments, _name) if segments else []
    out["remember"] = ("\n".join(f"- {clock(n['start'])} **{n['who']}**: {n['text']}" for n in notes)
                       + "\n\n_Lines that say something is to be remembered. Listed only: check them against the recording._"
                       if notes else "_Nothing said to remember was found._")
    has_ticks = any("checked" in r for r in rows)
    awards = achievements(rows, seed=title, names=award_names, checked_only=checked_only) if has_ticks else []
    ticked, total = coverage(rows) if has_ticks else (0, 0)
    if awards:
        out["achievements"] = as_text(awards, "DM", clock) + f"\n\n_From the {ticked} of {total} roll finder rows ticked ✓._"
    else:
        out["achievements"] = ("_None yet: tick ✓ the rows you have checked in the roll finder._" if rows else
                               "_Open this session's roll finder once to work these out._")
    log = combat_log(rows)
    combat = []
    for m in log["kills"]:
        combat.append(f"- {clock(m['start'])} **{m['killer']}** killed {m['target']}")
    for m in log["falls"]:
        combat.append(f"- {clock(m['start'])} **{m['who']}** {'died' if m['what'] == 'died' else 'went down'} ({m['cause']})")
    for f in death_saves(rows):
        if f["saves"]:   # a fall with no save rolled is already in the falls above
            combat.append(f"- {clock(f['start'])} {death_line(f, clock)}")
    if segments:   # v2.78 (N56): hit points said aloud, one line per character
        from .hp_said import hp_lines, hp_readings
        _who = character_of(speaker_map, characters)
        said = hp_lines(hp_readings(segments, _who), clock)
        if said:
            combat += ["", "Hit points said aloud:"] + said
        from .dnd_track import tracking_lines   # v2.80: inspiration, experience / levels, time in the game
        dm_ids = {sid for sid, m in (speaker_map or {}).items() if isinstance(m, dict) and (m.get("role") or "") == "DM"}
        combat += tracking_lines(segments, _who, dm_ids, clock)
    if log["damage_by_target"] and combat:   # v2.81.2: a heading, or these read as part of the list before them
        combat += ["", "Damage dealt (totals said):"]
    for (who, target), n in sorted(log["damage_by_target"].items(), key=lambda kv: (-kv[1], kv[0])):
        combat.append(f"- {who} dealt {n} damage to {'a target not set' if target == '(target not set)' else target}")
    ends = ()
    if segments:   # v2.84: conditions said by the DM; each fight's damage as bars
        from .conditions_said import condition_lines, conditions_said
        from .fight_log import fight_ends
        dms = {sid for sid, m in (speaker_map or {}).items() if isinstance(m, dict) and (m.get("role") or "") == "DM"}
        ends = fight_ends(segments, dms)
        said = condition_lines(conditions_said(segments, dms, stats_names(rows)), clock)
        if said:
            combat += ["", "Conditions said by the DM:"] + [f"- {x}" for x in said]
    bars = fight_bars(rows, ends)
    if bars:
        combat += [""] + bars
    out["combat"] = "\n".join(combat) if combat else "_No kills, falls or damage totals recorded._"
    stats = {w: s for w, s in session_stats(rows).items() if w and w != "(not set)"}
    if stats:
        cols = [(k, label) for k, label in _STAT_COLS if any(s.get(k) for s in stats.values())]
        head = "| Character | " + " | ".join(label for _k, label in cols) + " |"
        rule = "|---|" + "|".join("---:" for _c in cols) + "|"
        body = [f"| {who} | " + " | ".join(str(s.get(k, 0)) for k, _l in cols) + " |" for who, s in sorted(stats.items(), key=lambda kv: kv[0].casefold())]
        out["rolls"] = "\n".join([head, rule] + body) + "\n\n_Every row the roll finder counts (your Pass / fail and Who corrections included)._"
    else:
        out["rolls"] = "_No rolls saved yet: open this session's roll finder once._"
    out["cards"] = with_moments(character_cards(stats, characters), points) or "_No rolls saved yet: open this session's roll finder once._"
    luck = luck_table(rows, checked_only=checked_only) if has_ticks else []
    out["luck"] = "\n".join(f"- {luck_line(e)}" for e in luck) if luck else "_No d20 faces on ticked rows yet._"
    out["links"] = f"Full transcript: {_link(transcript_note)}" if transcript_note else "_The transcript note is exported beside this one._"
    return out


def with_moments(cards, points, most=6):
    """v2.83: under each character's card what they did, from the kept points (the most telling kinds first, shown in time
    order). cards: character_cards() text."""
    first = lambda name: str(name or "").casefold().split(" ")[0]
    rank = {"Down": 0, "Met": 1, "Item": 1, "Learned": 1, "Said": 1, "Plan": 2, "Magic": 2, "Did": 2, "Fight": 3, "Roll": 4}
    did = {}
    for p in points or ():
        if p["state"] == "kept" and p["who"] and p["who"] not in ("Party", "DM") and "," not in p["who"]:
            did.setdefault(first(p["who"]), []).append(p)
    out = []
    for card in (cards.split("\n\n") if cards else []):
        head = re.match(r"> \[!abstract\] (.+)", card)
        best = sorted(sorted(did.get(first(head.group(1)), []) if head else [], key=lambda p: (rank.get(p["kind"], 3), p["start"]))[:most], key=lambda p: p["start"])
        out.append(card + "".join(f"\n> - {p['text']}" for p in best))
    return "\n\n".join(out)


def new_note(title, campaign_name, played_on, sections):
    """A new session note: front matter, a Recap for you to write, each generated part, then My notes."""
    front = ["---", "type: session-note", f'campaign: "{campaign_name}"', f'session: "{title}"']
    if played_on:
        front.append(f"played_on: {played_on}")
    front += ["tags:", "  - dnd/session", "---", ""]
    parts = [f"# {title}", "", "## Recap", "", "_Write what happened here. This part is never changed by an export._", ""]
    for key, heading in SECTIONS:
        if key == "recap" and not sections.get(key):
            continue
        parts += [f"## {heading}", "", _BLOCK.format(key=key, body=sections.get(key, "")), ""]
    parts += ["## My notes", "", ""]
    return "\n".join(front) + "\n".join(parts)


def merge_note(existing, sections):
    """An exported note brought up to date: each part between its markers is replaced; a part whose markers are gone
    is left as it is (you chose to keep it); a part the note never had is added before "## My notes" (or at the end).
    -> (text, [keys replaced], [keys added])."""
    text, replaced, added = existing, [], []
    for key, heading in SECTIONS:
        if key not in sections:
            continue
        # never past another begin line (v2.86): a begin line whose end line you deleted would take your text with it
        part = r"%% sk:begin " + re.escape(key) + r" %%\n(?:(?!%% sk:begin ).)*?\n?%% sk:end " + re.escape(key) + r" %%"
        pattern = re.compile(part, re.S)
        if key == "recap" and not sections[key]:   # not wanted (any more): its heading goes too, when it is as it was made
            text, n = re.subn(r"(?m:^)## " + re.escape(heading) + r"\n\n" + part + r"\n\n?", "", text, count=1, flags=re.S)
            if n:
                replaced.append(key); continue
        block = _BLOCK.format(key=key, body=sections[key])
        if pattern.search(text):
            text = pattern.sub(lambda _m: block, text, count=1)
            replaced.append(key)
        elif re.search(r"^## " + re.escape(heading) + r"\s*$", text, re.M):
            continue   # the heading is there without markers: yours now
        elif key == "recap" and not sections[key]:
            continue
        else:
            piece = f"## {heading}\n\n{block}\n\n"
            at = (re.search(r"^## Party\s*$", text, re.M) if key == "recap" else None) or re.search(r"^## My notes\s*$", text, re.M)
            text = text[:at.start()] + piece + text[at.start():] if at else text.rstrip("\n") + "\n\n" + piece
            added.append(key)
    return text, replaced, added


def write_session_note(path, title, campaign_name, played_on, sections):
    """Create the note, or bring its generated parts up to date. -> (path, 'created' | 'updated' | 'unchanged')."""
    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(new_note(title, campaign_name, played_on, sections), encoding="utf-8")
        return path, "created"
    old = path.read_text(encoding="utf-8", errors="replace")
    new, _replaced, _added = merge_note(old, sections)
    if new == old:
        return path, "unchanged"
    path.write_text(new, encoding="utf-8")
    return path, "updated"
