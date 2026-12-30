"""v2.122: working from the phone: who may use the page, pieces of sound, and every tap done by the program's own roll finder and editor, asked over
real requests. Made-up names and lines."""
import copy
import http.client
import json
import logging
import threading
import time
import wave

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from app import phone_link as L
from app import phone_rules as R
from app.phone_window import PhonePage, PhoneWindow

LINES = [(0, "S0", "Pat, roll me a Stealth check."), (3, "S1", "12 plus 5, 17."), (20, "S0", "The goblin attacks you, Pat. Does a 19 hit?"), (23, "S1", "Yes."), (25, "S0", "That's 7 damage."),
         (60, "S2", "I attack the wolf. 12 plus 5 to hit."), (63, "S0", "That hits."), (66, "S2", "Seven damage."), (100, "S0", "Everyone, make a Dexterity save."), (103, "S1", "Eight."), (105, "S2", "Seventeen."),
         (300, "S1", "We walk on to the old mill.")]
MAP = {"S0": {"role": "DM", "player": "Robin"}, "S1": {"role": "Player", "player": "Pat", "character": "Mira"}, "S2": {"role": "Player", "player": "Sam", "character": "Tov"}}
SOUND = b"".join(i.to_bytes(2, "little") * 1000 for i in range(310))   # each second its own number
MINE = "100.64.0.2"
HOME = {"name": "pc.example.ts.net", "login": "me@example.com", "ips": ["100.64.0.1"]}


class Link:
    """Tailscale, made up."""
    def __init__(self): self.did, self.wrong = [], ""
    def status(self):
        if self.wrong: raise ValueError(self.wrong)
        return HOME
    def switch_on(self, port, to=None): self.did.append(("on", port, to) if to else ("on", port))
    def switch_off(self, port): self.did.append(("off", port)); return True
    def check(self, address): self.did.append("checked")
    def who(self, address): return {MINE: ("Me@example.com", "dev1", "my-phone"), "100.64.0.3": ("me@example.com", "dev2", "my-tablet"), "100.64.0.9": ("other@example.com", "dev9", "x")}.get(address, ("", "", ""))
    def devices(self): return [{"id": "dev1", "name": "my-phone"}, {"id": "dev2", "name": "my-tablet"}]


def pump(until, seconds=20):
    end = time.time() + seconds
    while not until() and time.time() < end:
        QApplication.processEvents(); time.sleep(0.002)
    assert until(), "no answer in time"


class Phone:
    def __init__(self, page): self.page, self.cookie, self.run = page, "", ""

    def ask(self, method, path, body=None, headers=None, first=f"PROXY TCP4 {MINE} 100.64.0.1 50000 8765\r\n"):
        got = []

        def work():
            c = http.client.HTTPConnection("127.0.0.1", self.page.server.port, timeout=20)
            h = {"Host": f"pc.example.ts.net:{self.page.server.port}", "Cookie": self.cookie, "X-SessionKeeper": "1", **(headers or {})}
            c.connect(); c.sock.sendall(first.encode())
            c.request(method, path, body, {k: v for k, v in h.items() if v is not None}); r = c.getresponse(); got.append((r.status, dict(r.getheaders()), r.read())); c.close()
        threading.Thread(target=work, daemon=True).start(); pump(lambda: got)
        return got[0]

    def call(self, name, want=200, headers=None, **args):
        if self.run and name not in ("sessions", "leave", "pair"): args.setdefault("run", self.run)
        status, h, body = self.ask("POST", "/api/" + name, json.dumps(args), headers)
        data = json.loads(body); assert status == want, (name, status, data)
        if h.get("Set-Cookie"): self.cookie = h["Set-Cookie"].split(";")[0]
        return data


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def window(app, tmp_path_factory):
    """One main window for all of these tests: each has a session of its own in it."""
    from app import theme
    from app.config import load_config
    from app.database import Database
    from app.main_window import MainWindow
    cfg = copy.deepcopy(load_config()); theme.configure(cfg); tmp = tmp_path_factory.mktemp("phone"); cfg["data_dir"] = str(tmp)   # phone_door.json is written there
    db = Database(str(tmp / "probe.sqlite3")); db.create_campaign("Probe")
    w = MainWindow(db, cfg, logging.getLogger("probe")); w.show(); app.processEvents()
    w.campaign_list.setCurrentRow(-1); w.campaign_list.setCurrentRow(0); app.processEvents()
    yield w, db
    w._queue_running = False; w.hide(); db.close()


@pytest.fixture
def phone(window, app, monkeypatch, tmp_path):
    w, db = window; tmp = tmp_path
    for ask in ("question", "warning", "information"):
        monkeypatch.setattr(QMessageBox, ask, lambda *a, **k: pytest.fail("a question on the PC"))
    w.config.update(backups_dir=str(tmp / "backups"), recordings_dir=str(tmp / "rec"))
    p = tmp / "Night 1.wav"; p.write_bytes(b"RIFF"); db.add_recording(w.current_campaign_id, str(p)); rec = db.recordings(w.current_campaign_id)[-1]["id"]
    segs = [{"_edit_id": f"e{n}", "start": float(t), "end": t + 1.5, "speaker_id": who, "text": text, "speaker_confirmed": n < 6} for n, (t, who, text) in enumerate(LINES)]
    run = db.save_transcript(rec, "en", "probe", "x", json.dumps(segs)); db.update_transcript_run(run, "x", json.dumps(segs), json.dumps(MAP))
    (tmp / "rec" / "processed_audio").mkdir(parents=True)
    with wave.open(str(tmp / "rec" / "processed_audio" / f"{rec}.wav"), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(1000); f.writeframes(SOUND)
    page = PhonePage(w, Link()); told = []; page.on(told.append, port=0); pump(lambda: told); assert told == [""]
    ph = Phone(page); ph.call("pair", code=page.pairing.new_code()); ph.w, ph.db, ph.tmp = w, db, tmp; ph.run = run
    yield ph
    page.off()
    for e in list(w._open_editors): e._discard_unsaved = True; e.reject(); e.deleteLater()
    app.processEvents()


def roll(d, test): return next(r for r in d["rows"] if test(r))
def saved(ph): ph.w._open_editors[0].flush_autosave(); return {s["_edit_id"]: s for s in json.loads(ph.db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (ph.run,)).fetchone()[0])}


# ---- who may use it ----
def test_a_code_works_once_for_a_while_and_not_by_guessing():
    now, kept = [1000.0], []
    p = R.Pairing("", kept.append, lambda: now[0])
    assert p.pair("12345678")[0] is None
    code = p.new_code(); key, _ = p.pair(code[:4] + " " + code[4:], "iPhone"); assert p.knows(key) and p.pair(code)[0] is None
    assert key not in kept[-1] and R.Pairing(kept[-1], clock=lambda: now[0]).knows(key)         # only its fingerprint is saved
    code = p.new_code(); now[0] += R.CODE_LASTS + 1; assert p.pair(code)[0] is None
    code = p.new_code(); wrong = "0" * 8 if code != "0" * 8 else "1" * 8
    for _ in range(R.TRIES): assert p.pair(wrong)[0] is None
    assert p.code != code and p.pair(p.code)[0] is None                                       # everybody waits a minute
    now[0] += R.WAIT + 1; assert p.pair(p.code)[0]
    now[0] += R.UNUSED + 1; assert not p.knows(key)
    p.forget_all(); assert p.phones == [] and kept[-1] == "[]" and R.Pairing("not json").phones == []


def test_only_you_from_this_page(phone):
    body, api = "{}", "/api/sessions"
    assert phone.ask("POST", api, body)[0] == 200
    for wrong in ({"Host": "evil.example"}, {"X-SessionKeeper": None}, {"Origin": "http://evil.example"}):
        assert phone.ask("POST", api, body, wrong)[0] == 403, wrong
    for first in ("PROXY TCP4 100.64.0.9 100.64.0.1 1 2\r\n", "PROXY TCP4 100.64.0.77 100.64.0.1 1 2\r\n", "PROXY UNKNOWN\r\n", ""):   # somebody else in the network, nobody known, no address
        assert phone.ask("POST", api, body, None, first)[0] == 403 and phone.ask("GET", "/", None, None, first)[0] == 403, first
    for cookie in ("", "lsk_phone=guess", "=;;"):
        assert phone.ask("POST", api, body, {"Cookie": cookie})[0] == 401 and phone.ask("GET", f"/clip?run={phone.run}&a=0&b=1", None, {"Cookie": cookie})[0] == 401
    assert phone.ask("POST", api, "[1]")[0] == 400 and phone.ask("GET", "/config.json")[0] == 404
    status, h, page = phone.ask("GET", "/", None, {"Cookie": ""}); rule = h["Content-Security-Policy"]
    assert status == 200 and "NONCE" not in page.decode() and "unsafe" not in rule and "default-src 'none'" in rule
    phone.page.pairing.forget_all(); phone.call("sessions", want=401)


def test_one_device_alone_and_without_a_code(phone):
    body, api, tablet = "{}", "/api/sessions", "PROXY TCP4 100.64.0.3 100.64.0.1 1 2\r\n"; phone.page.only({"id": "dev1", "name": "my-phone"}); none = {"Cookie": ""}
    try:
        assert phone.ask("POST", api, body, none)[0] == 200                                       # no code, no cookie
        status, _h, said = phone.ask("POST", api, body, None, tablet); assert status == 403 and b"my-phone only" in said   # your other device, though it has a paired phone's cookie
        assert phone.ask("GET", "/", None, none, tablet)[0] == 200 and phone.ask("GET", f"/clip?run={phone.run}&a=0&b=1", None, None, tablet)[0] == 403
        assert PhonePage(phone.w, Link()).device == {"id": "dev1", "name": "my-phone"}               # kept for the next start
    finally:
        phone.page.only({})
    assert phone.ask("POST", api, body, none)[0] == 401


def test_the_icon_is_the_programs(phone):
    status, h, png = phone.ask("GET", "/apple-touch-icon.png"); assert status == 200 and h["Content-Type"] == "image/png" and png[:4] == b"\x89PNG" and b"/apple-touch-icon.png" in phone.ask("GET", "/")[2]


def test_nothing_else_can_be_asked(phone):
    for name in ("finish", "_rolls", "deleteLater", "do_rolls", "rolls.x", ""):
        phone.call(name, want=404, headers={}) if name else None
    phone.call("rolls", want=400, surprise=1); phone.call("rolls", want=404, run="nothing")


def test_it_listens_on_this_pc_only(phone):
    assert phone.page.server._http.server_address[0] == "127.0.0.1"
    page = phone.page; port = page.server.port; page.off(); assert page.link.did == [("on", port), "checked", ("off", port)] and page.server is None and page.address == ""


def test_tailscale_is_asked_and_other_things_you_share_are_left():
    status = json.dumps({"BackendState": "Running", "Self": {"UserID": 7, "DNSName": "pc.example.ts.net.", "TailscaleIPs": ["100.64.0.1"]}, "User": {"7": {"LoginName": "me@example.com"}}})
    assert L.read_status(status) == HOME
    with pytest.raises(ValueError): L.read_status('{"BackendState": "Stopped"}')
    mine = json.dumps({"TCP": {"8765": {"TCPForward": "127.0.0.1:8765", "ProxyProtocol": 1}}})
    assert not L.taken("{}", 8765) and not L.taken(mine, 8765) and L.taken(mine.replace("127.0.0.1:8765", "127.0.0.1:3000"), 8765) and L.taken('{"TCP": {"8765": {"HTTP": true}}}', 8765)
    said = lambda text: (lambda args: (True, text)); person = {"UserProfile": {"LoginName": "me@example.com"}, "Node": {"StableID": "dev1", "ComputedName": "my-phone"}}
    assert L.who(MINE, said(json.dumps(person))) == ("me@example.com", "dev1", "my-phone") and L.who(MINE, said(json.dumps(dict(person, Node={"Tags": ["tag:x"]}))))[0] == "" and L.who(MINE, lambda a: (False, "peer not found")) == ("", "", "")
    peers = {"a": {"ID": "n1", "UserID": 7, "OS": "linux", "DNSName": "box.t.ts.net."}, "b": {"ID": "n2", "UserID": 7, "OS": "iOS", "DNSName": "my-phone.t.ts.net."}, "c": {"ID": "n3", "UserID": 8, "OS": "iOS", "DNSName": "theirs.t.ts.net."}}
    assert L.read_devices(json.dumps({"Self": {"UserID": 7}, "Peer": peers})) == [{"id": "n2", "name": "my-phone"}, {"id": "n1", "name": "box"}]
    with pytest.raises(ValueError): L.who("--help", said("{}"))
    with pytest.raises(ValueError): L.check("http://127.0.0.1:9/", 2)
    did = []
    def call(args): did.append(args); return True, "{}" if "status" in args else ""
    L.switch_on(8765, call); L.switch_off(8765, call)
    assert did[1:] == [["serve", "--bg", "--tls-terminated-tcp=8765", "--proxy-protocol=1", "tcp://127.0.0.1:8765"], ["serve", "--tls-terminated-tcp=8765", "off"]] and not any("funnel" in a for a in sum(did, []))
    with pytest.raises(ValueError): L.switch_on(8765, lambda a: (True, mine.replace("127.0.0.1:8765", "127.0.0.1:3000")))


# ---- sound ----
def test_sound_in_parts(phone):
    phone.call("rolls"); at = f"/clip?run={phone.run}&a=20&b=22"
    status, h, sound = phone.ask("GET", at); assert status == 200 and h["Accept-Ranges"] == "bytes"
    import io
    long = phone.ask("GET", f"/clip?run={phone.run}&a=20&b=9999")[2]; assert wave.open(io.BytesIO(long)).getnframes() == 290000 and phone.ask("GET", f"/clip?run={phone.run}&a=20&b=9999", None, {"Range": "bytes=100000-100003"})[2] == long[100000:100004]
    with wave.open(io.BytesIO(sound)) as f: assert f.getnframes() == 2000 and f.readframes(1) == (20).to_bytes(2, "little")
    status, h, some = phone.ask("GET", at, None, {"Range": "bytes=0-1"}); assert (status, some, h["Content-Range"]) == (206, sound[:2], f"bytes 0-1/{len(sound)}")
    assert phone.ask("GET", at, None, {"Range": f"bytes={len(sound)}-"})[0] == 416 and phone.ask("GET", f"/clip?run={phone.run}&a=999&b=1000")[0] == 404 and phone.ask("GET", "/clip?run=../x&a=0&b=1")[0] == 404
    assert R.part("bytes=-4", 10) == (6, 9) and R.part("bytes=2-", 10) == (2, 9) and R.part("", 10) is None and R.part("bytes=x-1", 10) is None


# ---- rolls ----
def test_rolls_as_in_the_window_folders_too(phone):
    d = phone.call("rolls"); ed = phone.w._open_editors[0]; mine = phone.page.desk._finder
    assert ed.isMinimized() and not mine.isVisible()
    ordered, parent, _c = mine._grouped(mine.all_rows)
    assert [r["key"] for r in d["rows"]] == [x["key"] for x in ordered] and {r["key"]: r["parent"] for r in d["rows"]} == {x["key"]: parent.get(x["key"], "") for x in ordered}
    assert max(r["depth"] for r in d["rows"]) >= 1 and d["people"] == ["Mira", "Tov", "Robin"] and d["sound"]


def test_a_tick_is_the_windows_tick(phone):
    d = phone.call("rolls"); head = roll(d, lambda r: r["kids"] and r["title"].startswith("Stealth"))
    mine = phone.page.desk._finder; x = next(y for y in mine.all_rows if y["key"] == head["key"])
    _o, mine._parent, mine._children = mine._grouped(mine.all_rows); mine._expanded = set(); want = {y["key"] for y in mine._with_rows_under(x)}
    d = phone.call("tick", key=head["key"]); assert {r["key"] for r in d["rows"] if r["checked"]} == want and roll(d, lambda r: r["key"] == head["key"])["left"] == 0
    assert {k for (k, f), _v in phone.db.roll_overrides(phone.run).items() if f == "checked"} == want and d["progress"]["done"] == 1
    d = phone.call("undo_roll"); assert not any(r["checked"] for r in d["rows"]) and phone.db.roll_overrides(phone.run) == {}


def test_every_box(phone):
    d = phone.call("rolls"); key = roll(d, lambda r: r["type"] == "roll" and r["title"].startswith("Stealth"))["key"]; now = lambda d: roll(d, lambda r: r["key"] == key)["can"]
    assert now(phone.call("set", key=key, field="outcome", value="fail"))["outcome"]["now"] == "fail"
    assert now(phone.call("set", key=key, field="adv", value="dis"))["adv"]["now"] == "dis"
    assert now(phone.call("set", key=key, field="kind", value="Perception check"))["kind"] == "Perception check"
    phone.call("set", want=409, key=key, field="kind", value="Juggling"); phone.call("set", want=409, key=key, field="outcome", value="won"); phone.call("set", want=409, key=key, field="checked", value="1")
    phone.call("set", want=409, key="gone", field="who", value="Tov")
    hit = roll(d, lambda r: r["type"] == "roll" and r["who"] == "Tov" and (r["can"].get("target") is not None))["key"]
    d = phone.call("set", key=hit, field="target", value="Old wolf"); assert roll(d, lambda r: r["key"] == hit)["can"]["target"]["now"] == "Old wolf" and "Old wolf" in d["targets"]


def test_who_offers_the_lines_speaker_and_changes_it_only_when_told(phone):
    d = phone.call("rolls"); key = roll(d, lambda r: r["type"] == "roll" and r["title"].startswith("Stealth"))["key"]
    d = phone.call("set", key=key, field="who", value="Tov"); o = d["offer"]
    assert roll(d, lambda r: r["key"] == key)["who"] == "Tov" and (o["id"], o["was"], o["speaker"]) == ("e1", "S1", "S2") and saved(phone)["e1"]["speaker_id"] == "S1"
    assert phone.page.desk._finder._speaker_edits == {} and not phone.page.desk._finder.apply_btn.isEnabled()
    phone.call("line", id="e1", before=o["text"], was=o["was"], speaker="S2"); assert saved(phone)["e1"]["speaker_id"] == "S2"


def test_no_roll_in_one_step_without_a_question(phone):
    d = phone.call("rolls"); key = roll(d, lambda r: r["type"] == "roll" and r["title"].startswith("Stealth"))["key"]
    r = roll(phone.call("mark", key=key, value="none", reason="a joke"), lambda r: r["key"] == key); assert r["checked"] and r["can"]["outcome"]["now"] == "none"
    assert phone.db.roll_overrides(phone.run)[(key, "reason")] == "a joke"
    phone.call("undo_roll"); assert phone.db.roll_overrides(phone.run) == {}
    r = roll(phone.call("mark", key=key, value="ignore", reason="a joke or talk, not a real roll"), lambda r: r["key"] == key); assert r["reason"].startswith("a joke") and r["checked"] and r["number"]
    r = roll(phone.call("set", key=key, field="outcome", value=""), lambda r: r["key"] == key); assert r["reason"] == ""


def test_folders_by_hand(phone):
    d = phone.call("rolls"); kid = roll(d, lambda r: r["parent"] and r["type"] == "roll"); other = roll(d, lambda r: not r["parent"] and r["kids"] and r["key"] != kid["parent"])
    d = phone.call("folder", key=kid["key"]); assert roll(d, lambda r: r["key"] == kid["key"])["parent"] == ""
    d = phone.call("folder", key=kid["key"], under=other["key"]); assert roll(d, lambda r: r["key"] == kid["key"])["parent"] == other["key"]


def test_a_roll_of_your_own_and_one_beside_a_found_row(phone):
    n = len(phone.call("rolls")["rows"]); f = phone.call("form", edit_id="e11"); assert not f["editing"] and f["families"]["Initiative"] == "initiative" and "damage" in f["labels"]["attack"] and "damage" not in f["labels"]["check"]
    d = phone.call("save", edit_id="e11", a={"check": "Perception check", "who": "Mira", "total": "14", "outcome": "pass"}); new = roll(d, lambda r: r["key"] == d["at"])
    assert new["who"] == "Mira" and new["added"] and "14" in new["read"] and new["checked"] and len(d["rows"]) > n
    a = {"check": "Stealth check", "who": "Mira", "total": 17}
    q = phone.call("save", want=409, edit_id="e1", a=a); assert ["Fill in that row", "fill"] in q["ask"] and "already" in q["error"]
    q = phone.call("save", want=409, edit_id="e1", a=dict(a, total=9)); assert [x[1] for x in q["ask"]] == ["replace", "add"]
    phone.call("save", edit_id="e1", a=dict(a, total=9), how="add")
    for wrong in (dict(a, total="nine"), dict(a, total=99999), {"check": ""}): phone.call("save", want=409, edit_id="e11", a=wrong)
    phone.call("save", want=400, edit_id="e11", a=dict(a, outcome="won")); phone.call("save", want=400, edit_id="e11", a=[1])
    assert not phone.page.desk._finder.isVisible() and not [w for w in QApplication.topLevelWidgets() if type(w).__name__ == "AddRollDialog" and w.isVisible()]


def test_lines_are_given_their_part_in_a_roll_and_it_can_be_edited_and_removed(phone):
    a = {"check": "Attack roll", "who": "Mira", "total": 21, "target": "Old troll", "outcome": "pass", "lines": {"roll": "e11", "damage": ["e4", "e7"], "result": "e10", "ask": "gone"}}
    d = phone.call("save", edit_id="e11", a=a); own = roll(d, lambda r: r["key"] == d["at"])["own"]; kept = json.loads(phone.db.roll_overrides(phone.run)[(own, "added")])
    assert kept["lines"] == {"roll": "e11", "result": "e10", "damage": ["e4", "e7"]} and kept["target"] == "Old troll"
    f = phone.call("form", key=d["at"]); assert f["editing"] and f["own"] == own and f["a"]["lines"]["damage"] == ["e4", "e7"] and f["a"]["total"] == 21
    d = phone.call("save", key=d["at"], a={"damage": 12, "target": "", "lines": {"roll": "e11", "damage": ["e4"]}}); kept = json.loads(phone.db.roll_overrides(phone.run)[(own, "added")])
    assert kept["damage"] == 12 and "target" not in kept and kept["lines"] == {"roll": "e11", "damage": ["e4"]} and kept["who"] == "Mira"
    phone.call("remove", own=own); assert (own, "added") not in phone.db.roll_overrides(phone.run); phone.call("undo_roll"); assert (own, "added") in phone.db.roll_overrides(phone.run)
    phone.call("remove", want=409, own="added|99")


def test_damage_you_give_a_roll_stays_in_its_folder_beside_a_row_that_was_found_there(phone):
    a = line(phone, "e11"); phone.call("line", id="e11", before=a["text"], was="S1", text="That's 4d8 damage on it.", speaker="S2")
    d = phone.call("save", edit_id="e10", a={"check": "Spell attack", "who": "Tov", "outcome": "pass", "damage": 17, "lines": {"roll": "e10", "damage": ["e11"]}}, how="add")
    top = roll(d, lambda r: r["key"] == d["at"]); assert not top["parent"] and "17" in top["read"]
    mine = roll(d, lambda r: r["own"] and r["type"] == "roll" and r["read"].startswith("damage 17")); assert mine["parent"] == top["key"]
    assert not [r for r in d["rows"] if r["edit_id"] == "e11" and r["type"] == "roll" and not r["parent"]]   # what was found there is in it too


def test_a_found_roll_is_edited_as_its_choices(phone):
    d = phone.call("rolls"); key = roll(d, lambda r: r["type"] == "roll" and r["title"].startswith("Stealth"))["key"]; f = phone.call("form", key=key)
    assert f["editing"] and not f["own"] and f["a"]["total"] == 17
    d = phone.call("save", key=key, a={"who": "Tov", "note": "with the cloak"}); assert not any(r["added"] for r in d["rows"]) and roll(d, lambda r: r["key"] == key)["who"] == "Tov" and phone.db.roll_overrides(phone.run)[(key, "note")] == "with the cloak"


def test_initiatives_are_put_together(phone):
    for eid, who, n in (("e9", "Mira", 8), ("e10", "Tov", 17), ("e11", "Tov", 3)): d = phone.call("save", edit_id=eid, a={"check": "Initiative", "who": who, "total": n}, how="add" if eid != "e11" else "")
    mine = [r for r in d["rows"] if r["turn"] and r["type"] == "roll" and r["added"]]; assert len(mine) == 3
    a, b, c = [r["parent"] for r in mine]; assert a == b != c and a.startswith("initiative|")   # v2.128: by itself; the last is minutes later


def test_possible_rolls(phone):
    ed_lines = phone.call("lines"); assert ed_lines["of"] == len(LINES)
    d = phone.call("possible"); assert "Attack roll" in d["kinds"] and d["people"] and d["sound"]
    for row in list(d["rows"]):
        d = phone.call("dismiss", key=row["key"]); assert row["key"] not in {r["key"] for r in d["rows"]}
    phone.call("dismiss", want=409, key="gone")


def test_the_window_on_the_pc_and_the_phone_work_on_one_list(phone, app):
    phone.call("rolls"); ed = phone.w._open_editors[0]; ed.roll_finder(); app.processEvents(); shown = ed._roll_finder; assert shown.isVisible()
    shown.show_filter.setCurrentIndex(shown.show_filter.findData("nat"))                        # a filter there hides nothing here
    d = phone.call("rolls"); assert phone.page.desk._finder is None and len(d["rows"]) == len(shown.all_rows)
    head = roll(d, lambda r: r["kids"]); d = phone.call("tick", key=head["key"]); assert next(x for x in shown.all_rows if x["key"] == head["key"])["checked"]
    kids = [r for r in d["rows"] if r["parent"] == head["key"] and r["type"] == "roll"]; assert any(k["checked"] for k in kids)
    ed._ask_answers_use = lambda: False   # what follows is done at the PC, where the first tick may ask
    shown.show_filter.setCurrentIndex(0); shown._set_choice(head["key"], "checked", ""); shown._rebuild(); shown.close(); app.processEvents()
    assert not roll(phone.call("rolls"), lambda r: r["key"] == head["key"])["checked"]


def test_a_choice_made_on_the_pc_between_two_taps_is_seen(phone):
    d = phone.call("rolls"); key = roll(d, lambda r: r["type"] == "roll" and r["title"].startswith("Stealth"))["key"]
    phone.db.set_roll_override(phone.run, key, "outcome", "fail"); assert roll(phone.call("rolls"), lambda r: r["key"] == key)["can"]["outcome"]["now"] == "fail"


def test_only_what_changed_is_sent(phone):
    d = phone.call("rolls"); have = {r["key"]: r for r in d["rows"]}; key = roll(d, lambda r: r["type"] == "roll" and r["title"].startswith("Stealth"))["key"]
    c = phone.call("set", key=key, field="outcome", value="fail", has=d["n"]); assert "rows" not in c and "order" not in c and key in {r["key"] for r in c["changed"]} and len(c["changed"]) < len(have)
    have.update({r["key"]: r for r in c["changed"]}); full = phone.call("rolls")["rows"]; assert [have[r["key"]] for r in full] == full
    assert "rows" in phone.call("rolls", has=d["n"])   # an answer that got lost: everything again


def test_a_whole_attack_inside_another_stays_a_folder(phone):
    one = phone.call("save", edit_id="e10", a={"check": "Spell attack", "who": "Tov", "outcome": "pass", "target": "Crow", "damage": 5}, how="add")["at"]
    d = phone.call("save", edit_id="e11", a={"check": "Spell attack", "who": "Tov", "total": 15, "outcome": "pass", "target": "Hare", "damage": 9}, under=one); two = d["at"]; by = {r["key"]: r for r in d["rows"]}
    assert by[two]["parent"] == one and by[two]["depth"] == 1 and [r for r in d["rows"] if r["parent"] == two and r["depth"] == 2] and "Hare" in by[two]["title"] and "Crow" in by[one]["title"]
    figures = phone.call("stats")["numbers"]["Tov"]; assert figures["damage_dealt"] >= 14
    phone.call("folder", want=409, key=one, under=two)                                          # not in itself
    d = phone.call("folder", key=two); assert {r["key"]: r for r in d["rows"]}[two]["parent"] == "" and phone.call("stats")["numbers"]["Tov"] == figures


def test_a_folder_inside_an_attack_is_ticked_by_itself(phone):
    d = phone.call("rolls"); goblin, wolf = (roll(d, lambda r, n=n: not r["parent"] and r["kids"] and n in r["title"])["key"] for n in ("DM attack", "Stealth"))
    d = phone.call("folder", key=wolf, under=goblin); by = {r["key"]: r for r in d["rows"]}; assert by[wolf]["parent"] == goblin and by[wolf]["kids"]
    by = {r["key"]: r for r in phone.call("tick", key=goblin)["rows"]}; assert by[goblin]["checked"] and not by[wolf]["checked"] and by[goblin]["left"]
    by = {r["key"]: r for r in phone.call("tick", key=wolf)["rows"]}; assert by[wolf]["checked"] and not by[goblin]["left"]


def test_the_lines_of_a_roll_are_guessed_and_other_rolls_lines_named(phone):
    f = phone.call("form", edit_id="e5"); assert not f["editing"]
    g = phone.call("guess", edit_id="e5", kind="Attack roll")["lines"]; assert g["roll"] == "e5" and g["damage"] == ["e7"]
    g = phone.call("guess", edit_id="e9", kind="Saving throw")["lines"]; assert g["ask"] == "e8" and "damage" not in g or g["ask"] == "e8"
    assert "Stealth" in f["used"]["e1"] and phone.db.roll_overrides(phone.run) == {}                 # only offered


def test_the_table_and_the_stats(phone):
    rows = phone.call("table")["rows"]; s = phone.call("stats"); assert [r["at"] for r in rows] == sorted(r["at"] for r in rows)
    from app.roll_finder import session_stats
    want = session_stats(phone.page.desk._finder.log_rows()); assert s["numbers"] == {w: {k: n for k, n in v.items() if n} for w, v in want.items()}
    keys = {r["key"] for r in rows}; assert all(set(v) <= keys for v in s["behind"].values()) and s["ticked"][1]
    k = next(r["key"] for r in rows if r["counts"] and r["check"].startswith("Stealth")); phone.call("mark", key=k, value="ignore", reason="a joke")
    r = next(r for r in phone.call("table")["rows"] if r["key"] == k); assert not r["counts"] and "a joke" in r["why"]


def test_one_roll_said_twice_is_merged(phone):
    for eid, more in (("e9", {}), ("e11", {"target": "Crow"})): d = phone.call("save", edit_id=eid, a={"check": "Initiative" if eid == "e11" else "Roll (check not said)", "who": "Mira", "total": 8, **more}, how="add" if eid == "e9" else "")
    rows = {r["key"]: r for r in d["rows"]}; late = rows[d["at"]]["main"]; first = roll(d, lambda r: r["own"] and r["type"] == "roll" and r["at"] < 200)["key"]
    had = phone.db.roll_overrides(phone.run); d = phone.call("merge_rolls", key=late, other=first, keep=late); by = {r["key"]: r for r in d["rows"]}
    assert d["at"] == late and not [r for r in phone.call("table")["rows"] if r["key"] == first and r["counts"]] and by[first]["reason"].startswith("the same roll as 00:05") and by[first]["checked"]
    up = by[first]; over = [up["main"]]
    while up["parent"]: up = by[up["parent"]]; over.append(up["main"])
    assert late in over[1:]                                                                    # in the folder of the one that counts
    phone.call("undo_roll"); assert phone.db.roll_overrides(phone.run) == had
    phone.call("merge_rolls", want=409, key=late, other=late)


def test_twins_are_asked_about_until_you_say(phone):
    b = line(phone, "e11"); phone.call("line", id="e11", before=b["text"], was="S1", start=165, end=167)
    d = phone.call("save", edit_id="e10", a={"check": "DEX save", "who": "Mira", "total": 29}, how="add"); phone.call("save", edit_id="e11", a={"check": "DEX save", "who": "Mira", "total": 29})
    key = d["at"]; t = phone.call("twins", key=key)["rows"]; assert len(t) == 1 and t[0]["keep"] in (t[0]["key"], t[0]["main"])
    phone.call("two_rolls", key=key, other=t[0]["key"]); assert phone.call("twins", key=key)["rows"] == [] == phone.call("twins", key=t[0]["key"])["rows"]


def test_merging_at_the_pc(phone, app):
    b = line(phone, "e11"); phone.call("line", id="e11", before=b["text"], was="S1", start=165, end=167)
    phone.call("save", edit_id="e10", a={"check": "DEX save", "who": "Mira", "total": 29}, how="add"); phone.call("save", edit_id="e11", a={"check": "DEX save", "who": "Mira", "total": 29, "outcome": "pass"})
    ed = phone.w._open_editors[0]; ed._ask_answers_use = lambda: False; ed.roll_finder(); app.processEvents(); d = ed._roll_finder; one, two = (x for x in d.all_rows if x["type"] == "roll" and (x["result"] or {}).get("total") == 29)
    assert d.twins(one) == [two] and d._fuller(one, two)[0] is two; d._merge_ask(one, two)
    rows = [x for x in d.all_rows if x["type"] == "roll" and (x["result"] or {}).get("total") == 29]; assert [x["outcome"] for x in rows] == ["ignore", "pass"]
    d._undo_choice(); assert "ignore" not in [x["outcome"] for x in d.all_rows]; d.close(); app.processEvents()


def test_matching_dice_set_off_another_attack(phone):
    from app.roll_finder import matching_dice, read_results
    assert read_results("We got two threes baby!") == [] and read_results("I got a two.")[0]["total"] == 2 and [r["total"] for r in read_results("two threes, so six damage")] == [6]
    assert all(matching_dice(s) for s in ("Two threes!", "a pair of fours", "I rolled doubles")) and not any(matching_dice(s) for s in ("double nat 20", "double check", "two or three", "double damage"))
    a = line(phone, "e7"); phone.call("line", id="e7", before=a["text"], was="S2", text="Two threes on the Chromatic Orb!")
    g = phone.call("guess", edit_id="e5", kind="Spell attack")["lines"]; assert g["leap"] == "e7"
    d = phone.call("save", edit_id="e5", a={"check": "Spell attack", "who": "Tov", "total": 17, "lines": {"roll": "e5", "leap": "e7"}}, how="replace"); own = roll(d, lambda r: r["key"] == d["at"])["own"]
    assert json.loads(phone.db.roll_overrides(phone.run)[(own, "added")])["lines"]["leap"] == "e7" and roll(d, lambda r: r["title"] == "Set off another")["said"].startswith("Two threes")


def test_an_orb_leap_is_shown_by_itself(phone):
    a = line(phone, "e3"); phone.call("line", id="e3", before=a["text"], was="S1", text="I cast Chromatic Orb at it.", speaker="S2", start=40, end=42)
    b = line(phone, "e7"); phone.call("line", id="e7", before=b["text"], was="S2", text="Two threes!")
    d = phone.call("save", edit_id="e5", a={"check": "Spell attack", "who": "Tov", "total": 17, "outcome": "pass"}, how="replace"); r = roll(d, lambda r: r["title"] == "Set off another"); assert "Two threes" in r["said"] and "guessed" in r["note"]


def test_only_what_can_goes_on_to_another_attack():
    from app.follow_on import most, rules, slot_level
    from app.spell_book import parse_spells
    head = "#### {}\n*Level {} Evocation*\n___\nMake a ranged spell attack. On a hit, the target takes {} damage. {}\n\n**Classes:** Mage\n\n"
    book = parse_spells(head.format("Skipping Star", 1, "3d8 Fire", "If you roll the same number on two or more of the d8s, the star leaps to a different target.") + head.format("Three Sparks", 2, "2d6 Fire", "Make a separate attack roll for each spark."))
    sheet = {"spells": ["Skipping Star", "Three Sparks"], "weapons": [{"name": "Halberd", "properties": ["Heavy", "Cleave"]}, {"name": "Dagger", "properties": ["Light", "Nick"]}]}
    names = lambda *a, **k: [(r["name"], r["sure"]) for r in rules(*a, **k)]
    assert names("Skipping Star at the bat", sheet, book) == [("Skipping Star", True)] and names("Dagger", sheet, book) == names("Three Sparks", sheet, book) == [] and names("Halberd", sheet, book) == [("Halberd", True)]
    assert names("", sheet, book) == [("Skipping Star", False), ("Halberd", False)] and names("", None, book) == [] and names("", None, book, "I cast skipping star") == [("Skipping Star", True)]
    r = rules("Skipping Star", sheet, book)[0]; assert (slot_level(r, [(4, 8)]), most(r, [(3, 8)]), most(r, [(2, 6)])) == (2, 1, None)
    assert names("Chromatic Orb", None, {}) == [("Chromatic Orb", True)] and names("Chromatic Orb", None, {"chromatic orb": {"name": "Chromatic Orb", "leaps": False}}) == []   # an older book says nothing of leaping


def orb(ph, used="Chromatic Orb"):
    """An attack at 60 with matching dice at 66, and the same person's next attack at 103."""
    b = line(ph, "e7"); ph.call("line", id="e7", before=b["text"], was="S2", text="Two threes!")
    first = ph.call("save", edit_id="e5", a={"check": "Spell attack", "who": "Tov", "total": 17, "outcome": "pass", "used": used}, how="replace")
    return ph.call("save", edit_id="e10", a={"check": "Spell attack", "who": "Tov", "total": 17}, how="replace"), roll(first, lambda r: r["key"] == first["at"])["own"]


def test_the_next_attack_is_offered_for_its_folder(phone):
    d, own = orb(phone); head = roll(d, lambda r: r["own"] == own and r["kids"])["key"]
    n = phone.call("twins", key=head)["next"]; assert n["rule"] == "Chromatic Orb" and n["said"] == "Two threes!" and n["row"]["said"] == "Seventeen."
    d = phone.call("take_next", key=head); inside = [r for r in d["rows"] if r["parent"] == head and r["at"] > 100 and r["kids"]]; assert d["at"] == head and [(r["title"], r["can"]["used"]["now"]) for r in inside] == [("Spell attack", "Chromatic Orb")]
    assert phone.call("twins", key=head)["next"] is None; phone.call("undo_roll"); assert phone.call("twins", key=head)["next"]
    phone.call("take_next", key=head, yes=False); assert phone.call("twins", key=head)["next"] is None


def test_an_attack_that_cannot_go_on_is_not_asked_about(phone):
    d, own = orb(phone, used="Dagger"); head = roll(d, lambda r: r["own"] == own and r["kids"])["key"]
    assert phone.call("twins", key=head)["next"] is None and not [r for r in d["rows"] if r["title"] == "Set off another"]
    f = phone.call("form", edit_id="e5"); assert f["goes_on"] == {"names": ["Chromatic Orb"], "by": {}, "said": []} and "leap" not in phone.call("guess", edit_id="e5", kind="Spell attack")["lines"]
    assert phone.call("guess", edit_id="e5", kind="Spell attack", used="Chromatic Orb")["lines"]["leap"] == "e7"


def test_a_next_attack_with_no_row_is_filled_in(phone):
    b = line(phone, "e7"); phone.call("line", id="e7", before=b["text"], was="S2", text="Two threes!")
    d = phone.call("save", edit_id="e5", a={"check": "Spell attack", "who": "Tov", "total": 17, "used": "Chromatic Orb"}, how="replace"); head = roll(d, lambda r: r["key"] == d["at"])["key"]
    a = line(phone, "e10"); phone.call("line", id="e10", before=a["text"], was="S2", text="And that is a 14 on the bat.", start=80, end=82)
    n = phone.call("twins", key=head)["next"]
    if n["line"] is None: pytest.skip("the finder made a row of it by itself")
    f = phone.call("form", edit_id=n["line"]["id"], after=head)["a"]; assert (f["check"], f["who"], f["used"], f["total"]) == ("Spell attack", "Tov", "Chromatic Orb", 14)


def test_the_headings_of_the_table_stay():
    from app.phone_page import PAGE
    assert "thead th{position:sticky;top:0" in PAGE and "main.fill .wide-table{flex:1" in PAGE


def test_what_may_be_one_roll_twice():
    from app.roll_table import table
    row = lambda key, t, who="Mira", n=12, kind="roll", **m: {"key": key, "start": t, "character": who, "kind": kind, "check": "Attack roll", "check_kind": "attack", "total": n, "outcome": "pass", **m}
    out = {x["key"]: x for x in table([row("a", 10), row("b", 40), row("c", 500), row("d", 45, "Tov"), row("e", 50, n=13), row("f", 60, kind="ignored")])}
    assert out["a"]["same"] == ["b"] and out["b"]["same"] == ["a"] and not any(out[k]["same"] for k in "cdef") and not out["f"]["counts"] and out["f"]["why"] == "ignored"


# ---- the text ----
def line(ph, id): return next(r for r in ph.call("lines")["rows"] if r["id"] == id)


def test_words_speaker_and_reviewed(phone):
    a = line(phone, "e11"); d = phone.call("line", id="e11", before=a["text"], was="S1", text=" We walk on\nto the old mine. ", speaker="S2", reviewed=True)
    assert (d["line"]["text"], d["line"]["speaker"], d["line"]["reviewed"]) == ("We walk on to the old mine.", "S2", True) and saved(phone)["e11"]["text"] == "We walk on to the old mine."
    phone.call("undo_text"); assert (line(phone, "e11")["text"], line(phone, "e11")["speaker"]) == (a["text"], "S1")
    phone.call("line", want=409, id="e11", before=line(phone, "e11")["text"], was=line(phone, "e11")["speaker"], text="  ")
    b = line(phone, "e10"); phone.call("line_right", id="e10", before=b["text"], was="S2"); assert line(phone, "e10")["reviewed"]
    phone.call("line", id="e10", before=b["text"], was="S2", reviewed=False); assert not line(phone, "e10")["reviewed"]


def test_a_line_changed_on_the_pc_meanwhile_is_never_overwritten(phone):
    a = line(phone, "e11"); ed = phone.w._open_editors[0]; ed._set_row_text(ed._row_for_edit_id("e11"), "Typed on the PC."); ed._schedule_draft_save()
    for name, more in (("line", {"text": "Typed on the phone."}), ("merge", {}), ("delete", {}), ("line_right", {})):
        d = phone.call(name, want=409, id="e11", before=a["text"], was="S1", **more); assert d["line"]["text"] == "Typed on the PC."
    assert saved(phone)["e11"]["text"] == "Typed on the PC."


def test_when_a_line_is_said(phone):
    a = line(phone, "e10"); phone.call("line", id="e10", before=a["text"], was="S2", start=104.2, end=105.9); b = line(phone, "e10"); assert (b["a"], b["b"], b["text"], b["speaker"]) == (104.2, 105.9, a["text"], "S2")
    phone.call("line", id="e10", before=a["text"], was="S2", start=61.0, end=62.0); assert [r["id"] for r in phone.call("lines")["rows"]][5:8] == ["e5", "e10", "e6"] and saved(phone)["e10"]["start"] == 61.0   # it moved to its place
    phone.call("line", want=409, id="e10", before=a["text"], was="S2", start=70, end=60)
    phone.call("undo_text"); assert line(phone, "e10")["a"] == 104.2; phone.call("undo_text"); assert line(phone, "e10")["a"] == a["a"]


def test_a_line_that_was_missing(phone):
    a = line(phone, "e10"); d = phone.call("new_line", id="e10", before=a["text"], was="S2", where="before", text="Did you say Dexterity?", speaker="S0")["line"]
    rows = phone.call("lines")["rows"]; i = next(n for n, r in enumerate(rows) if r["id"] == d["id"]); assert rows[i + 1]["id"] == "e10" and rows[i - 1]["id"] == "e9" and d["reviewed"] and d["b"] <= a["a"]
    e = phone.call("new_line", id="e11", before=LINES[11][2], was="S1", where="after", text="And in.")["line"]; assert phone.call("lines")["rows"][-1]["id"] == e["id"] and not e["reviewed"]
    f = phone.call("new_line", id="e11", before=LINES[11][2], was="S1", where="at", at=200.5, text="A crow.", speaker="S0")["line"]; assert f["a"] == 200.5 and [r["id"] for r in phone.call("lines")["rows"]][-3:-1] == [f["id"], "e11"]
    assert len(saved(phone)) == len(LINES) + 3; phone.call("undo_text"); assert phone.call("lines")["of"] == len(LINES) + 2
    for wrong in ({"text": " "}, {"text": "a | b"}, {"speaker": "S9", "text": "x"}): phone.call("new_line", want=409, id="e11", before=LINES[11][2], was="S1", **wrong)


def test_split_join_delete_and_undo(phone):
    a = line(phone, "e11"); assert phone.call("line", id="e11", before=a["text"], was="S1", text="{Pat} We walk on | {Sam} to the old mill.")["split"]
    rows = phone.call("lines")["rows"]; assert [(r["speaker"], r["text"]) for r in rows[-2:]] == [("S1", "We walk on"), ("S2", "to the old mill.")]
    phone.call("merge", id=rows[-1]["id"], before=rows[-1]["text"], was="S2"); assert phone.call("lines")["rows"][-1]["text"] == "We walk on to the old mill."
    last = phone.call("lines")["rows"][-1]; phone.call("delete", id=last["id"], before=last["text"], was=last["speaker"]); assert phone.call("lines")["of"] == len(LINES) - 1
    phone.call("undo_text"); assert phone.call("lines")["of"] == len(LINES)
    phone.call("line", want=409, id="e0", before=LINES[0][2], was="S0", text="{Nobody} Hello | there")


def test_new_words_change_the_rolls(phone):
    phone.call("rolls"); a = line(phone, "e1"); phone.call("line", id="e1", before=a["text"], was="S1", text="10 plus 5, 15.")
    assert any("15" in r["read"] for r in phone.call("rolls")["rows"] if r["type"] == "roll" and r["edit_id"] == "e1")


def test_lists_and_finding(phone):
    assert phone.call("lines", which="open")["of"] == 6 and phone.call("lines", find="OLD mill")["rows"][0]["id"] == "e11" and phone.call("lines", at=100)["rows"][0]["id"] == "e8"
    for which, _t in phone.call("lines")["lists"]: phone.call("lines", which=which)
    assert [r["id"] for r in phone.call("around", at=60)["rows"]] == ["e5", "e6", "e7"]


# ---- beside the PC ----
def test_it_waits_while_the_pc_asks_something(phone):
    box = QMessageBox(phone.w); box.setWindowTitle("A question"); box.setModal(True); box.show(); QApplication.processEvents()
    assert "A question" in phone.call("sessions", want=423)["error"]
    box.close(); QApplication.processEvents(); phone.call("sessions")


def test_edits_not_saved_are_asked_about_on_the_pc_first(phone):
    f = phone.tmp / "backups" / "transcript_drafts" / f"{phone.run}.json"; f.parent.mkdir(parents=True); f.write_text("{}"); assert "Open it once on the PC" in phone.call("rolls", want=409)["error"]
    assert phone.w._open_editors == []


def test_leaving_saves_and_closes_what_the_phone_opened(phone, app):
    a = line(phone, "e11"); phone.call("rolls"); phone.call("line", id="e11", before=a["text"], was="S1", text="Changed."); phone.call("leave"); app.processEvents()
    assert phone.w._open_editors == [] and "Changed." in phone.db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (phone.run,)).fetchone()[0]
    s = next(s for s in phone.call("sessions")["campaigns"][0]["sessions"] if s["run"] == phone.run); assert s["rolls"]["rows"] and not s["open"]
    phone.call("rolls"); ed = phone.w._open_editors[0]; ed.showNormal(); phone.call("leave"); assert phone.w._open_editors == [ed]   # taken up on the PC: it stays


def test_the_window_that_switches_it_on(window, app):
    w, _db = window; page = PhonePage(w, Link()); real = page.on; page.on = lambda told: real(told, port=0)
    win = PhoneWindow(page, w); win.show(); assert not win.isModal() and win.switch.text() == "Switch on"
    pump(lambda: win._found or win.who.count() > 1); win._show(); assert [win.who.itemText(i) for i in range(3)] == ["Any device of mine, paired with a code", "Only my-phone, no code", "Only my-tablet, no code"]
    page.link.wrong = "Tailscale is not connected on this PC."; win.switch.click(); pump(lambda: not win._waiting); assert "not connected" in win.state.text() and page.server is None
    page.link.wrong = ""; win.switch.click(); pump(lambda: not win._waiting)
    assert "https://pc.example.ts.net:" in win.state.text() and len(win.code.text()) == 9 and w.phone_awake
    win.who.setCurrentIndex(1); win.who.activated.emit(1); assert page.server.device["id"] == "dev1" and not win.code.text() and "Only my-phone" in win.state.text(); page.only({})
    win.close(); assert page.server is not None; page.off(); assert not w.phone_awake


# ---- v2.126: words that are missing ----
def say(*words):
    """Whisper's words, one each half second: ("text", start) pieces."""
    out = []
    for text, t in words: out += [{"word": " " + w, "start": t + .4 * n, "end": t + .4 * n + .3} for n, w in enumerate(text.split())]
    return {"label": "A", "segments": [{"start": out[0]["start"], "end": out[-1]["end"], "text": "", "words": out}]}


def test_heard_again_is_read_against_the_words_not_only_the_time():
    from app.listen_again import compare, stretch
    seg = [{"_edit_id": "a", "start": 1.0, "end": 3.0, "text": "We go down the well.", "speaker_id": "S1"}, {"_edit_id": "b", "start": 6.0, "end": 8.0, "text": "Mind the third step.", "speaker_id": "S2"}]
    out = compare([say(("We go down the wall.", 0.6), ("Did you bring the rope?", 3.4), ("Mind the third step.", 6.1)), {"label": "D", "copy_only": True, "segments": [{"start": 3, "end": 6, "text": "bring the rope", "words": []}, {"start": 9, "end": 12, "text": "Somebody whispers something else entirely", "words": []}]}], seg, 0, 20, [(3.0, 5.5, "S2")])
    assert out["lines"] == [{"id": "a", "now": ["We go down the wall."]}] and [(h["text"], h["group"], bool(h.get("rough"))) for h in out["new"]] == [("Did you bring the rope?", "S2", False), ("Somebody whispers something else entirely", "", True)]
    assert stretch(-3, 500) == (0.0, 60.0)
    with pytest.raises(ValueError): stretch(5, 5.1)


class Whisper:
    """The worker without Whisper: answers what it is told to, on its thread."""
    versions, clips, stopped = [], [], False


@pytest.fixture
def listening(phone, monkeypatch):
    from PySide6.QtCore import QObject, Signal
    import app.range_transcribe as rt

    class Worker(QObject):
        progress, finished, failed = Signal(str), Signal(str), Signal(str)
        def __init__(self, *a, clips=(), variants=None, **k): super().__init__(); self.clips, self.variants, self._stop = clips, variants, threading.Event()
        def stop(self): self._stop.set()
        def run(self):
            self.progress.emit("Listening to piece 1…")
            if Whisper.stopped: self._stop.wait(10); self.failed.emit("RuntimeError: Stopped."); return
            words = say(("Is anybody else hungry?", 200.0))["segments"][0]["words"]
            self.finished.emit(json.dumps({"versions": Whisper.versions, "settings": {}} if self.variants else {"clips": [{"clip_start": a, "clip_end": b, "segments": [{"words": words}]} for a, b in self.clips], "settings": {}}))
    monkeypatch.setattr(rt, "RangeTranscriptionWorker", Worker); Whisper.stopped = False
    phone.db.save_diarization_turns(phone.run, [{"start": 199.8, "end": 202.0, "speaker_id": "S2"}]) if hasattr(phone.db, "save_diarization_turns") else phone.db.conn.execute("INSERT OR REPLACE INTO diarization_turns(run_id, turns_json, created_at) VALUES(?,?,'')", (phone.run, json.dumps([{"start": 199.8, "end": 202.0, "speaker_id": "S2"}])))
    def wait(state="done"):
        end = time.time() + 10
        while (d := phone.call("listening"))["state"] != state and time.time() < end: pass
        ed = phone.w._open_editors[0]; pump(lambda: ed._range_thread is None); return d
    yield wait


def test_missed_words_are_listened_for_and_added(phone, listening):
    m = phone.call("missed"); assert (m["rows"], m["listened"], m["stretches"]) == ([], False, 1)
    assert phone.call("listen", what="missed")["state"] == "on"; assert listening()["heard"] == 1
    h = phone.call("missed")["rows"][0]; assert (h["text"], h["speaker"], h["time"]) == ("Is anybody else hungry?", "S2", "00:03:20")
    n = len(saved(phone)); new = phone.call("add_heard", a=h["a"], was=h["text"], text="Is anybody hungry?", speaker="S1")["line"]; assert (new["text"], new["speaker"], new["reviewed"]) == ("Is anybody hungry?", "S1", False)
    assert len(saved(phone)) == n + 1 and phone.call("missed")["rows"] == [] and phone.call("add_heard", want=409, a=h["a"], was=h["text"], text="x", speaker="")
    phone.call("undo_text"); assert len(saved(phone)) == n


def test_not_needed_leaves_the_list(phone, listening):
    phone.call("listen", what="missed"); listening(); h = phone.call("missed")["rows"][0]; before = saved(phone)
    assert phone.call("not_needed", a=h["a"], was=h["text"])["rows"] == [] and phone.call("missed")["rows"] == [] and saved(phone) == before


def test_a_stretch_is_heard_again_and_nothing_changes_by_itself(phone, listening):
    Whisper.versions = [say(("I attack the wolf twice. 12 plus 5 to hit.", 59.9), ("Watch out behind you, Sam.", 64.6))]; phone.call("lines"); before = saved(phone)
    phone.call("listen", what="again", start=58, end=70); d = listening(); assert saved(phone) == before
    assert [(x["id"], x["now"]) for x in d["lines"]] == [("e5", ["I attack the wolf twice. 12 plus 5 to hit."])] and [h["text"] for h in d["new"]] == ["Watch out behind you, Sam."]
    h = d["new"][0]; phone.call("add_heard", a=h["a"], was=h["text"], text=h["text"], speaker=""); assert phone.call("listening")["new"] == []


def test_it_listens_to_one_thing_at_a_time_and_can_be_stopped(phone, listening, app):
    Whisper.stopped = True; phone.call("listen", what="again", start=58, end=70)
    assert "still going" in phone.call("listen", want=409, what="missed")["error"]
    phone.call("stop_listening"); assert listening("stopped")["text"] == "Stopped."
    phone.call("listen", what="again", start=58, end=70); ed = phone.w._open_editors[0]; phone.call("leave")   # leaving stops it, and closes the session when it is over
    pump(lambda: ed not in phone.w._open_editors)


def test_gaps_and_doubtful_parts(phone):
    rows = phone.call("ranges")["rows"]; r = next(r for r in rows if r["a"] == 104.5 or r["b"] == 300); assert not r["checked"] and "no text" in r["text"]
    after = phone.call("range_checked", a=r["a"], b=r["b"])["rows"]; assert next(x for x in after if x["a"] == r["a"])["checked"]
    assert not next(x for x in phone.call("range_checked", a=r["a"], b=r["b"], on=False)["rows"] if x["a"] == r["a"])["checked"]


def test_how_you_finish_it_is_a_guess_of_killed():
    from app.roll_finder import combat_effect
    assert all(combat_effect(s, "player") == "killed" for s in ("Describe how you finish the troll.", "How do you want to do this?")) and combat_effect("Describe how you do it.", "player") is None
