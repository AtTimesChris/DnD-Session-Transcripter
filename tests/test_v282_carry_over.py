"""v2.82 (N166): hit points and inspiration carried from one session to the next in the session notes. Made-up names."""
import logging

from app.carry_over import carried_lines, next_state
from app.quotes import clock

SMAP = {"d": {"role": "DM", "player": "Dee"}, "a": {"player": "Ash", "character": "Mira"}, "b": {"player": "Bo", "character": "Tok"}}


def _who(sid):
    return {"a": "Mira", "b": "Tok"}.get(sid, "")


def _segs(lines):
    return [{"start": 10.0 * i, "end": 10.0 * i + 5, "speaker_id": s, "text": t} for i, (s, t) in enumerate(lines)]


ONE = _segs([("a", "I'm on 12 hit points."), ("d", "Take inspiration for that."), ("a", "Thanks!"), ("a", "I'm down to 9 hit points.")])
TWO = _segs([("a", "I have full health now."), ("a", "I'll use my inspiration.")])


def test_state_goes_on_from_session_to_session():
    s1 = next_state({}, ONE, _who, {"d"}, "Session 1")
    assert s1["hp"]["Mira"][:2] == (9, "Session 1") and s1["inspiration"] == {"Mira": ["Session 1"]}
    s2 = next_state(s1, TWO, _who, {"d"}, "Session 2")
    assert s2["hp"]["Mira"][:2] == ("full", "Session 2") and s2["inspiration"] == {}
    assert next_state(s2, [], _who, {"d"}, "Session 3") == {"hp": {}, "inspiration": {}}   # hit points: one session only
    s1b = next_state({}, ONE + _segs([("d", "")] * 5 + [("d", "You all take a long rest.")]), _who, {"d"}, "Session 1")
    assert s1b["hp"]["Mira"][0] == "full after a long rest"


def test_lines_show_before_and_now():
    s1 = next_state({}, ONE, _who, {"d"}, "Session 1")
    lines = carried_lines(s1, TWO, _who, clock)
    assert lines[0] == "Hit points from one session to the next:"
    assert "**Mira**: last said 9 in Session 1 (0:00:30) → full first said here at 0:00:00" in lines[1]
    assert lines[-1] == "- **Mira** (given in Session 1)"
    assert carried_lines({}, [], _who, clock) == []


def test_the_export_carries_it_into_the_next_note(tmp_path):
    from app.obsidian import export_session_notes
    items = [{"recording_name": f"s{n}.wav", "title": f"Session {n}", "speaker_map": SMAP, "segments": segs}
             for n, segs in ((1, ONE), (2, TWO))]
    done = export_session_notes({"name": "Probe"}, items, str(tmp_path), "SK", logging.getLogger("probe"))
    first, second = (open(p, encoding="utf-8").read() for _n, p, _s in done)
    assert "## From last time" in second and "last said 9 in Session 1" in second and "(given in Session 1)" in second
    assert "Nothing said aloud" in first


def test_fights_in_the_party_part():
    from app.session_note import build_sections, fights_line
    rows = [{"kind": "roll", "check_kind": "attack", "start": s, "role": "Player", "character": "Mira", "total": 15} for s in (2460, 2600, 2700, 7800, 7900, 8000)]   # v2.84: three numbers make a fight
    line = fights_line(rows)
    assert line.startswith("- Fights: 2, ") and "0:40:55–0:45:05" in line
    assert fights_line([]) == ""
    party = build_sections("S", SMAP, roll_rows=rows, segments=ONE)["party"]
    assert "- Fights: 2" in party
