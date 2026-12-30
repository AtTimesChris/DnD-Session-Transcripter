"""v2.145: the watcher that waits for the phone's link: who may ask, what it can do, handing through to the program, and switching it on and off.
Real connections on this PC, on ports of their own; Tailscale, Windows' Startup folder and the program are made up. Nothing here is started for real."""
import http.client
import json
import socket
import threading
import time

import pytest

from app import phone_door as D
from app.phone_rules import Pairing, fingerprint
from app.phone_server import PhoneServer
from tests.test_v2122_phone import HOME, Link, app, pump, window   # noqa: F401

DEV = {"id": "dev1", "name": "my-phone"}
MINE, TABLET, OTHER = "100.64.0.2", "100.64.0.3", "100.64.0.9"


class Program:
    def __init__(self): self.state, self.words, self.starts = D.CLOSED, [], 0
    def call(self, word=b"phone", wait=4): self.words.append(word); return self.state
    def start(self): self.starts += 1


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


@pytest.fixture
def door(tmp_path):
    path = D.settings_file(tmp_path); D.write(path, on=True, key="k1", device=DEV, phones="[]"); clock = [1000.0]
    d = D.Door(path, Program(), 0, free(), lambda: clock[0]); d.now = clock
    d.let_in(["pc.example.ts.net"], HOME["login"], Link().who); d.start()
    yield d
    d.stop()


def ask(d, name="door", who=MINE, method="POST", path=None, port=None, **headers):
    c = http.client.HTTPConnection("127.0.0.1", port or d.port, timeout=10); c.connect()
    if who: c.sock.sendall(f"PROXY TCP4 {who} 100.64.0.1 50000 8765\r\n".encode())
    c.request(method, path or "/api/" + name, "{}" if method == "POST" else None, {"Host": "pc.example.ts.net:8765", "X-SessionKeeper": "1", **headers})
    r = c.getresponse(); body = r.read(); c.close()
    return r.status, json.loads(body) if "json" in r.getheader("Content-Type") else body


def test_an_open_program_is_asked_for_its_page(door):
    door.program.state = D.OPENING
    assert ask(door) == (200, {"door": "opening"}) and door.program.words == [b"phone"] and door.program.starts == 0


def test_a_closed_program_starts_only_on_the_button_and_once(door):
    assert ask(door) == (200, {"door": "closed"}) and door.program.starts == 0
    assert ask(door, "start") == (200, {"door": "starting"}) and ask(door, "start")[1]["door"] == "starting" and ask(door)[1]["door"] == "starting" and door.program.starts == 1
    door.now[0] += D.STARTS_IN + 1
    d = ask(door)[1]; assert d["door"] == "closed" and "Look at the PC" in d["error"]
    ask(door, "start"); assert door.program.starts == 2


def test_start_does_nothing_when_it_is_open(door):
    door.program.state = D.SILENT
    assert ask(door, "start")[1]["door"] == "silent" and door.program.starts == 0


def test_only_the_chosen_device_or_a_paired_phone(door):
    door.program.state = D.OPENING
    for who in (TABLET, OTHER, "100.64.0.77", ""):
        for name in ("door", "start"):
            status, d = ask(door, name, who); assert status == 403 and d["door"] == "no", who
    assert ask(door, Host="evil.example")[0] == 403 and ask(door, Origin="https://evil.example")[0] == 403 and ask(door, **{"X-SessionKeeper": "0"})[0] == 403
    assert door.program.words == [] and door.program.starts == 0
    D.tell(door.path, device={}); assert ask(door)[0] == 401   # nobody chosen: a phone must be paired
    D.tell(door.path, phones=json.dumps([{"hash": fingerprint("secret"), "name": "x", "seen": time.time()}]))
    assert ask(door, Cookie="lsk_phone=secret")[0] == 200 and ask(door, Cookie="lsk_phone=other")[0] == 401
    D.tell(door.path, phones="[]"); assert ask(door, Cookie="lsk_phone=secret")[0] == 401   # Forget phones counts at once


def test_nobody_gets_in_before_tailscale_has_answered(tmp_path):
    path = D.settings_file(tmp_path); D.write(path, on=True, key="k", device=DEV); link = Link(); link.wrong = "not connected"; waits = []
    d = D.Door(path, Program(), 0, free()).start()
    try:
        assert ask(d, Host="localhost")[0] == 403
        def wait(s): waits.append(s); link.wrong = ""
        d.lead_here(link, wait); assert waits == [15] and d.ready and link.did == [("on", 8765, d.port)] and ask(d)[0] == 200
    finally: d.stop()


def test_nothing_else_can_be_asked(door):
    for name in ("sessions", "line", "ask_door", "__init__"):
        status, d = ask(door, name); assert status == 503 and "closed on the PC" in d["error"] and d["door"] == "closed"
    door.program.state = D.OPENING; assert "try again in a few seconds" in ask(door, "sessions")[1]["error"]
    assert ask(door, method="GET", path="/clip?run=x&a=0&b=1")[0] == 404 and ask(door, method="GET", path="/data/phone_door.json")[0] == 404
    status, page = ask(door, method="GET", path="/"); assert status == 200 and b"Start SessionKeeper" in page and b"NONCE" not in page and door.program.starts == 0
    assert door._http.server_address[0] == "127.0.0.1"


def test_it_hands_through_to_the_programs_page(door):
    big = "x" * 300_000
    real = PhoneServer(Pairing(), lambda name, args: {"did": name, "args": args, "big": big}, lambda r: "", "the real page", door.page_port)
    real.device = DEV; got = []
    t = threading.Thread(target=lambda: got.append(ask(door, "sessions"))); t.start(); time.sleep(0.3)
    assert not got   # the program listens but does not know yet whose this PC is: the phone waits instead of being refused
    real.let_in(["pc.example.ts.net"], HOME["login"], Link().who); real.start(); t.join(10)
    try:
        assert got[0] == (200, {"did": "sessions", "args": {}, "big": big})
        assert ask(door, "sessions", TABLET)[0] == 403 and ask(door, method="GET", path="/")[1] == b"the real page"   # the program checks who it is itself
        assert door.program.words == []
    finally: real.stop()
    assert ask(door)[1]["door"] == "closed"   # and it answers itself again


def test_a_program_closed_after_it_was_open_is_closed_not_starting(door):
    ask(door, "start"); assert ask(door)[1]["door"] == "starting"
    real = PhoneServer(Pairing(), lambda name, args: {}, lambda r: "", "x", door.page_port); real.device = DEV; real.let_in(["pc.example.ts.net"], HOME["login"], Link().who); real.start()
    assert ask(door, "sessions") == (200, {}); real.stop(); assert ask(door)[1]["door"] == "closed"


def test_started_by_the_watcher_it_gets_no_window_of_its_own(tmp_path):
    """The real start command with another last step: has what runs there a console window?"""
    import sys
    from pathlib import Path
    root = Path(D.__file__).resolve().parent.parent; p = D.Program("x", root, tmp_path); full = p.command()
    base = Path(sys.executable).with_name("pythonw.exe")
    if not base.is_file(): pytest.skip("no pythonw here")
    p.command = lambda: [str(base), *full[1:5], sys.executable, "-c", "import ctypes; k = ctypes.windll.kernel32; k.GetConsoleWindow.restype = ctypes.c_void_p; print('window', k.GetConsoleWindow())"]
    p.start(); log = tmp_path / "LocalSessionKeeper.log"; end = time.time() + 20
    while time.time() < end and not (log.is_file() and "ENDED" in log.read_text()): time.sleep(0.1)
    assert "window None" in log.read_text() and "exit code 0" in log.read_text()


def test_the_phone_page_waits_and_goes_on_by_itself():
    from app.phone_page import PAGE
    assert "if(away(d)){await join();continue}" in PAGE and "Start SessionKeeper" in PAGE and "visibilitychange" in PAGE and PAGE.count("fetch(") == 1


def test_two_cannot_listen_on_one_port(door):
    with pytest.raises(OSError): D.Door(door.path, Program(), door.port, free())


def test_only_this_pc_with_the_key_can_stop_it(door):
    port = door.port; assert D.ask(door.path, "here", port) == f"{D.APP_VERSION} waiting"
    with socket.create_connection(("127.0.0.1", port)) as s: s.sendall(b"LSKDOOR stop wrong\n"); assert s.recv(50) == b""
    with socket.create_connection(("127.0.0.1", port)) as s: s.sendall(f"PROXY TCP4 {MINE} 100.64.0.1 5 8765\r\nLSKDOOR stop k1\r\n\r\n".encode()); assert b"bye" not in s.recv(500)
    assert D.ask(door.path, "here", port); assert D.ask(door.path, "stop", port) == "bye"; door._thread.join(5); assert not door._thread.is_alive()


def test_on_off_and_a_new_version(tmp_path, monkeypatch):
    path, folder, port, did, doors = D.settings_file(tmp_path), tmp_path / "Startup", free(), [], []; folder.mkdir()
    def shortcut(p, root, f): did.append("shortcut"); (f / D.SHORTCUT).write_text("x")
    def start(p, root):
        did.append("start"); d = D.Door(p, Program(), port, free()); d.ready = True; doors.append(d)
        def run(): d._http.serve_forever(0.05); d._http.server_close()
        threading.Thread(target=run, daemon=True).start()
    how = dict(folder=folder, start=start, shortcut=shortcut, port=port)
    D.tell(path, device=DEV); assert not path.exists()   # never switched on: nothing is written
    assert D.look_after(path, "R", **how) == "" and not did
    assert D.turn_on(path, "R", "pipe", tmp_path, DEV, "[]", **how) == "" and D.read(path)["on"] and did == ["shortcut", "start"]
    assert D.look_after(path, "R", **how) == "" and len(did) == 2
    monkeypatch.setattr(D, "APP_VERSION", "0.1"); real = D.ask; monkeypatch.setattr(D, "ask", lambda *a: (real(*a).replace("0.1", "0.0")))
    assert D.look_after(path, "R", **how) and did[2:] == ["start"]
    monkeypatch.setattr(D, "ask", real); assert D.look_after(path, "MOVED", **how) and did[3:] == ["shortcut", "start"]
    D.turn_off(path, folder, port); assert not D.read(path)["on"] and not (folder / D.SHORTCUT).exists() and real(path, "here", port) == ""
    def fails(p, root, f): raise ValueError("no")
    with pytest.raises(ValueError): D.turn_on(path, "R", "pipe", tmp_path, DEV, "[]", folder=folder, start=start, shortcut=fails, port=port)
    assert not D.read(path)["on"]


def test_the_shortcut_windows_starts(tmp_path):
    root = tmp_path / "A folder - mine"; exe = root / ".venv" / "Scripts"; exe.mkdir(parents=True); (exe / "pythonw.exe").write_bytes(b"")
    D.make_shortcut(root / "data" / "phone_door.json", root, tmp_path); assert (tmp_path / D.SHORTCUT).stat().st_size > 100
    assert D.Program("p", root, root / "logs").command()[-3:] == [str(exe / "python.exe"), "-m", "app.main"]


def test_the_open_program_hears_it(app, tmp_path):   # noqa: F811
    from app.one_copy import FREE, OneCopy, pipe_name
    def call(word=b"phone"):
        got = []; threading.Thread(target=lambda: got.append(D.Program(pipe_name(tmp_path), ".", ".").call(word)), daemon=True).start(); pump(lambda: got); return got[0]
    assert call() == D.CLOSED
    one, did = OneCopy(tmp_path), []; assert one.claim() == FREE
    try:
        assert call() == D.OPENING; one.on_show(lambda: did.append("show")); assert not did   # early, and not taken for a second start
        one.on_phone(lambda: did.append("phone")); assert did == ["phone"]
        assert call() == D.OPENING and did == ["phone"] * 2 and call(b"show") == D.OPENING and did[2:] == ["show"]
        t = D.Program(one.name, ".", "."); assert t.call(wait=0.3) == D.SILENT and t.call(wait=0.3) == D.SILENT   # its window does not answer now
    finally: one.release()


def test_the_page_switched_on_by_the_link(window, monkeypatch):   # noqa: F811
    from app import phone_window as W
    w, _db = window; page = W.PhonePage(w, Link()); D.write(page.door_file, on=True, key="k", device={}, phones="[]")
    try:
        monkeypatch.setattr(W, "PORT", 0); page.called(); first = page.server; page.called(); assert page.server is first; pump(lambda: page.address)
        assert page.link.did == [("on", first.port, D.DOOR_PORT), "checked"] and w.phone_awake and page._idle.isActive()
        page.only(DEV); assert D.read(page.door_file)["device"] == DEV
        page.pairing.pair(page.pairing.new_code(), "x"); assert "hash" in D.read(page.door_file)["phones"]; page.pairing.forget_all(); assert D.read(page.door_file)["phones"] == "[]"
        page._still_used(); assert page.server is first
        first.asked -= W.UNUSED_FOR + 1; page._still_used(); assert page.server is None and not w.phone_awake and page.link.did[2:] == []   # Tailscale still leads to the watcher
    finally:
        page.off(); page.only({}); page.door_file.unlink()


def test_off_while_it_is_still_switching_on(window, monkeypatch):   # noqa: F811
    from PySide6.QtCore import QTimer
    from app.phone_window import PhonePage
    w, _db = window; page = PhonePage(w, Link()); go = threading.Event(); monkeypatch.setattr(page.link, "status", lambda: (go.wait(5), HOME)[1])
    page.on(lambda why: pytest.fail("told"), port=0); page.off(); go.set()
    pump(lambda: not [t for t in page.desk.findChildren(QTimer) if t.isActive()]); assert page.link.did == [] and page.address == ""


def test_the_switch_in_the_window(window, monkeypatch):   # noqa: F811
    from app.phone_window import PhonePage, PhoneWindow
    w, _db = window; page = PhonePage(w, Link()); did = []
    monkeypatch.setattr(D, "turn_on", lambda path, *a: (did.append(a), D.write(path, on=True), "")[2]); monkeypatch.setattr(D, "turn_off", lambda path: D.write(path, on=False))
    win = PhoneWindow(page, w); win.show()
    try:
        assert not win.link.isChecked(); pump(lambda: win._home); win.link.click(); assert win.link.isChecked() and did and "https://pc.example.ts.net:8765" in win.told.text() and "Nobody" in win.told.text()
        page.only(DEV); win._show(); assert "Nobody" not in win.told.text() and win.copy.isEnabled()
        win.link.click(); assert not win.link.isChecked() and page.link.did == [("off", 8765)]
        monkeypatch.setattr(D, "turn_on", lambda *a: (_ for _ in ()).throw(ValueError("no luck"))); win.link.click(); assert "no luck" in win.told.text() and not win.link.isChecked()
    finally:
        page.only({}); win.close(); page.door_file.unlink(missing_ok=True)
