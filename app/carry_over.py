"""v2.82 (N166): what carries from one session to the next, from what was said aloud (Qt-free): the hit points a
character last said, and inspiration given and not yet used. Conditions and spell slots are not said reliably enough
at this table to follow; the D&D Beyond sheet holds them. Nothing here is guessed beyond the words."""
from .dnd_track import game_time, inspiration
from .hp_said import hp_readings


def next_state(state, segments, who, dm, title):
    """The state after one session. state: the one before it ({} for the first). who: speaker id -> character ('' to skip).
    Hit points carry into the next session only (older readings mislead); a long rest said after the last reading
    makes it "full after a long rest". Inspiration stays until it is used."""
    hp = {}
    rests = [t for t, what, _x in game_time(segments, dm) if what == "long rest"]
    held = {k: list(v) for k, v in (state or {}).get("inspiration", {}).items()}
    for name, rows in hp_readings(segments, who).items():
        t, value, _text = rows[-1]
        rest = next((r for r in rests if r > t), None)
        hp[name] = ("full after a long rest", title, rest) if rest is not None else (value, title, t)
    for _t, name, what, _text in inspiration(segments, who, dm):
        if not name:
            continue
        if what == "given":
            held.setdefault(name, []).append(title)
        elif held.get(name):
            held[name].pop(0)
    return {"hp": hp, "inspiration": {k: v for k, v in held.items() if v}}


def carried_lines(before, segments, who, clock):
    """Lines for the note: where each character stood when the last session ended, beside what was first said in
    this one, and inspiration still held."""
    lines = []
    first = {name: rows[0] for name, rows in hp_readings(segments or (), who).items()}
    for name in sorted((before or {}).get("hp", {}), key=str.casefold):   # only what carries over from before
        last = before["hp"][name]
        was = f"last said {last[0]} in {last[1]} ({clock(last[2])})"
        now = f"{first[name][1]} first said here at {clock(first[name][0])}" if name in first else "not said in this session"
        lines.append(f"- **{name}**: {was} → {now}")
    if lines:
        lines.insert(0, "Hit points from one session to the next:")
    held = (before or {}).get("inspiration", {})
    if held:
        lines += ["", "Inspiration given and not yet used:"] + [f"- **{n}** (given in {', '.join(t)})" for n, t in sorted(held.items())]
    return lines
