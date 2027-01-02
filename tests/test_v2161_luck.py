"""v2.161: every die a person rolled counts for luck (advantage, disadvantage, re-rolled, the DM's), awards about dice go by share of the rolls, and the phone
shows each session once, with its campaign. Made-up names only."""
import json

from app.achievements import achievements
from app.luck import FAIR, line, luck_table, no_face
from app.roll_finder import session_stats
from app.trends import rests_on, session_trends
from tests.test_v2122_phone import app, phone, window   # noqa: F401
from tests.test_v2158_phone_many import KEPT, NAMES, TITLES, three   # noqa: F401
from tests.test_v270_achievements import roll

HEADS = "[...document.querySelectorAll('main h2')].map(h=>h.textContent)"


def test_each_die_against_its_own_average():
    assert [round(FAIR[k][0], 3) for k in ("", "adv", "dis")] == [10.5, 13.825, 7.175] and abs(FAIR["adv"][2] - 0.0975) < 1e-9 and abs(FAIR["adv"][3] - 0.0025) < 1e-9
    adv, dis, both = (luck_table([roll("Mira", t, die=14, adv=a) for t in range(20)])[0] for a in ("adv", "dis", "both"))
    assert (adv["expected"], adv["verdict"]) == (13.8, "as expected") and (dis["expected"], dis["verdict"]) == (7.2, "lucky") and both["expected"] == 10.5
    assert adv["adv"] == (20, 14.0) and adv["dis"] is None and "20 with advantage, average 14.0 (chance 13.8)" in line(adv)


def test_three_ones_re_rolled_count():
    rows = [roll("Mira", t, nat=1, die=1, kind="reroll") for t in (1, 2, 3)] + [roll("Mira", 4, die=18), roll("Mira", 5, die=12)]
    e = luck_table(rows)[0]; assert (e["rolls"], e["nat1"], e["rerolled"], e["average"]) == (5, 3, 3, 6.6) and e["low_run"] == (1.0, [1, 1, 1])
    assert "natural 1s: 3 (chance gives 0.2)" in line(e) and "3 re-rolled" in line(e)
    assert luck_table([roll("Mira", 1, die=1, kind=k) for k in ("roll_repeat", "ignored", "cancelled", "against")]) == []


def test_rolls_with_no_face_known_count_for_the_chance_of_a_natural():
    e = luck_table([roll("Mira", t, total=15) for t in range(19)] + [roll("Mira", 30, nat=20, die=20)])[0]; assert (e["rolls"], e["nat20"], e["nat20_chance"]) == (1, 1, 1.0)


def test_the_dm_in_luck_and_stats():
    rows = [roll("Mira", 1, kind="dm_attack", check_kind="dm_attack", die=20, nat=20, outcome="pass"), roll("Pat", 2, role="DM", die=4, outcome="fail"), roll("Mira", 3, die=9),
            roll("Mira", 4, kind="dm_attack", check_kind="dm_attack")]   # the last one: nothing heard
    table = {e["who"]: e for e in luck_table(rows)}; assert (table["DM"]["rolls"], table["Mira"]["rolls"]) == (2, 1) and line(table["DM"], "Pat (DM)").startswith("Pat (DM): 2 d20")
    s = session_stats(rows); assert {k: s["DM"][k] for k in ("rolls", "pass", "fail", "attacks", "hits", "nat20")} == {"rolls": 2, "pass": 1, "fail": 1, "attacks": 2, "hits": 1, "nat20": 1} and s["Mira"]["rolls"] == 1
    assert session_trends(rows, "DM")[0]["average"] == "12.0 (2)" and session_trends(rows)[0]["average"] == "9.0 (1)" and rests_on(rows, "Luck").startswith("Rests on 3 d20 rolls")
    assert session_stats([roll("Pat", 1, role="DM", kind="reroll", nat=1)])["DM"]["nat1"] == 1


def test_awards_go_by_share_of_the_rolls():
    many = [roll("Tov", t, nat=20, die=20) for t in range(3)] + [roll("Tov", 10 + t, die=9) for t in range(57)]
    few = [roll("Mira", 100 + t, nat=20, die=20) for t in range(2)] + [roll("Mira", 110 + t, die=9) for t in range(18)]
    got = {a["award"]: a for a in achievements(many + few + [roll("Sam", 200, nat=20, die=20)])}
    assert got["nat20"]["who"] == ["Mira"] and got["nat20"]["reason"] == "2 natural 20s in 20 rolls (10%)"   # not Tov (3 in 60), and not Sam with one roll
    fails = [roll("Tov", t, outcome="fail" if t < 6 else "pass") for t in range(40)] + [roll("Pat", 50 + t, role="DM", outcome="fail" if t < 5 else "pass") for t in range(10)]
    got = {a["award"]: a for a in achievements(fails)}; assert got["fails"]["who"] == ["DM"] and got["fails"]["reason"] == "5 of 10 rolls failed (50%)"


def test_each_session_once_with_its_campaign_and_the_copy_apart(three):   # noqa: F811
    ph, b = three, three.b; heads = b.js(HEADS); assert len(heads) == 1
    b.tap("Take all 3"); b.tap("Lines and rolls only"); b.until("!busy&&S.screen==='sessions'&&document.querySelectorAll('[aria-label^=\"Open the copy\"]').length===3")
    assert b.js(NAMES) == list(TITLES) and b.js(HEADS) == heads and "lines Reviewed" in b.js("document.body.innerText")
    run = ph.runs["Session 2"]; segs = json.loads(ph.db.run(run, "segments_json")["segments_json"]); segs[0]["text"] = "Only on the PC."; ph.db.update_transcript_run(run, "x", json.dumps(segs), "{}")
    b.js("keep('tab','text')"); b.js("document.querySelector('[aria-label^=\"Open the copy of Session 2\"]').click()"); b.until("!busy&&S.screen==='list'&&S.local"); assert "Only on the PC." not in b.js("document.body.innerText")
    b.js("void act(sessions)"); b.until("!busy&&!S.local&&document.querySelectorAll('[aria-label^=\"Open the copy\"]').length===3")
    b.js("[...document.querySelectorAll('.item .open')].find(x=>x.textContent.includes('Session 2')).click()"); b.until("!busy&&S.screen==='list'&&!S.local&&document.body.innerText.includes('Only on the PC.')")
    b.js("(async()=>{S.run='';keptOnly(await packs(),'Not connected',true)})()"); b.until("document.body.innerText.includes('Not connected')")   # the same without the PC
    assert b.js(NAMES) == list(TITLES) and b.js(HEADS) == heads and not b.js("document.querySelector('[aria-label^=\"Open the copy\"]')")
    b.tap("Session 1"); b.until("!busy&&S.local&&S.screen==='list'")


def test_a_copy_the_pc_has_no_more_stays_with_its_campaign(three):   # noqa: F811
    ph, b = three, three.b; heads = b.js(HEADS); b.tap("Take all 3"); b.tap("Lines and rolls only"); b.until("!busy&&S.screen==='sessions'&&document.querySelectorAll('[aria-label^=\"Open the copy\"]').length===3")
    with ph.db.conn: ph.db.conn.execute("DELETE FROM transcript_runs WHERE id=?", (ph.runs["Session 2"],))
    b.js("void act(sessions)"); b.until("!busy&&document.querySelectorAll('[aria-label^=\"Open the copy\"]').length===2"); assert sorted(b.js(NAMES)) == sorted(TITLES) and b.js(HEADS) == heads and len(b.js(KEPT)) == 3


def test_highest_roll_is_for_characters():
    got = {a["award"]: a for a in achievements([roll("Pat", 1, role="DM", total=42), roll("Mira", 2, total=23)])}; assert got["high_roll"]["who"] == ["Mira"]


def test_who_is_missing_from_luck_is_said(app):   # noqa: F811
    from app.roll_finder_dialog import SessionSummaryDialog
    rows = [roll("Mira", 1, die=9), roll("Mira", 2, kind="dm_attack", check_kind="dm_attack", total=22, outcome="pass"), roll("Pat", 3, role="DM", total=14)]; assert no_face(rows) == [("DM", 2)]
    d = SessionSummaryDialog(session_stats(rows), None, rows=rows, dm_label="Pat (DM)"); said = [d.luck_list.item(i).text() for i in range(d.luck_list.count())]; d.close()
    assert len(said) == 2 and said[0].startswith("Mira: 1 d20 roll,") and said[1].startswith("Pat (DM): 2 d20 rolls heard, but never the die")
