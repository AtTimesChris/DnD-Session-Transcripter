"""v2.83: Possible rolls: numbers the DM says back, and rolls the points of What happened tell of. Made-up lines."""
from app.possible_rolls import possible_rolls, told_kind, who_in_points


def line(i, start, sid, text):
    return {"_edit_id": f"e{i}", "start": float(start), "end": float(start) + 1, "speaker_id": sid, "text": text, "speaker_confirmed": True}


def test_a_number_the_dm_says_back_needs_no_ask():
    lines = [line(1, 100, "P", "Nineteen."), line(2, 102, "D", "Okay, 19. Nice."), line(3, 200, "P", "Twelve."), line(4, 202, "D", "The barn is dark."),
             line(5, 300, "P", "Sixteen."), line(6, 302, "D", "16 feet, yes."), line(7, 400, "P", "Eleven."), line(8, 410, "D", "Eleven.")]
    got = possible_rolls(lines, (), {"D"})
    assert [(c["number"], c["why"]) for c in got] == [(19, "the DM says it back")]   # not a distance, not ten seconds later
    assert possible_rolls(lines, (100.0,), {"D"}) == []   # the roll finder has that line already


def test_a_roll_told_in_the_points_comes_first():
    point = lambda start, text, **kw: dict({"start": start, "text": text, "state": "suggested", "source": "ai"}, **kw)
    lines = [line(1, 90, "D", "Make a Stealth check."), line(2, 95, "P", "Fourteen."), line(3, 500, "P", "It is a 17, I think."), line(4, 700, "P", "Seven of us went.")]
    points = [point(520, "Lyra rolls 17 on Persuasion and the miller agrees."), point(710, "The seven walk home.")]
    got = possible_rolls(lines, (), {"D"}, points=points)
    assert [c["number"] for c in got] == [17, 14] and got[0]["probably"] == "Persuasion check" and got[0]["why"].startswith("What happened: Lyra")
    for gone in (point(520, points[0]["text"], state="dismissed"), point(520, points[0]["text"], source="transcript"), point(900, points[0]["text"])):
        assert [c["number"] for c in possible_rolls(lines, (), {"D"}, points=[gone])] == [14]


def test_what_kind_a_point_tells_of():
    assert told_kind("Brom hits the wolf with 18 for 9 damage.", 9) == "Damage" and told_kind("Brom hits the wolf with 18 for 9 damage.", 18) == "Attack roll"
    assert told_kind("Lyra rolls 14 on Sleight of Hand and 20 on Stealth.", 20) == "Stealth check" and told_kind("Lyra rolls 14 on Sleight of Hand.", 14) == "Sleight of Hand check"
    assert told_kind("Brom fails a Dexterity save with 6.", 6) == "Dexterity save" and told_kind("Lyra heals Brom for 11.", 11) == "Healing" and told_kind("A die shows 4.", 4) == ""
    assert told_kind("Brom deals 5 damage, 12 to hit.", 12) == "Attack roll" and told_kind("The damage is 12.", 12) == "Damage"


def test_a_roll_given_to_someone_else_in_the_points():
    point = lambda who, text, start=100, **kw: dict({"start": start, "who": who, "text": text, "state": "kept", "source": "ai"}, **kw)
    ask = lambda points, me="Brom", n=(17,): who_in_points(points, 110, n, me, ["Brom Oakhand", "Lyra"])[0]
    lyra = point("Lyra", "Lyra rolls 17 on Stealth.")
    assert ask([lyra]) == "Lyra" and ask([lyra], me="") == "Lyra"
    assert ask([lyra], me="Lyra") == "" and ask([lyra], n=(3, 16)) == "" and ask([dict(lyra, start=300)]) == "" and ask([dict(lyra, state="dismissed")]) == ""
    assert ask([lyra, point("Brom", "Brom hits with 17.")]) == ""                        # both have a 17
    assert ask([point("Lyra", "Lyra rolls 17 and Brom rolls 4 on Stealth.")]) == ""      # the row may be either
    assert ask([point("Old Marrow", "Old Marrow rolls 17.")]) == ""


def test_the_flag_in_the_roll_finder():
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from test_v264_usability import _dialog
    segs = [dict(line(1, 10, "s0", "Give me a Stealth check."), words=[]), dict(line(2, 14, "s1", "That's a 17."), words=[])]
    dlg = _dialog(segs)
    rows = [x for x in dlg.all_rows if x["type"] == "roll" and (x.get("result") or {}).get("total") == 17]
    assert rows and not any("What happened" in f for x in rows for f in x["flags"])
    me = rows[0].get("character") or ""
    other = next(c for c in [*(dlg.ctx.people() or []), "Nobody"] if c and c != me)
    dlg.ctx.points = lambda: [{"start": 12, "who": other, "text": f"{other} rolls 17 on Stealth.", "state": "kept", "source": "ai"}]
    dlg._point_flags(rows)
    assert any(other in f and "check Who" in f or "not set" in f for x in rows for f in x["flags"]) or other == "Nobody"
