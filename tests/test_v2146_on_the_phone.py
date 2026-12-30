"""v2.146: a session taken along on the phone: all its lines at once, small sound, the stamp that says whether the copy still agrees with the PC, the
page the phone keeps, and an end to open connections when the page goes off. Made-up lines. The page's own part was tried in a real browser."""
import http.client
import json
import wave
from types import SimpleNamespace

import pytest

from app import phone_rules as R
from tests.test_v2122_phone import LINES, MINE, app, line, phone, pump, window   # noqa: F401


def test_all_lines_at_once_and_the_editor_closed_again(phone, app):   # noqa: F811
    d = phone.call("pack"); lines = phone.call("lines")["rows"]
    assert d["rows"] == lines and len(lines) == len(LINES) and d["sound"] and abs(d["length"] - 310) < .1 and d["wav"] and d["speakers"]
    assert phone.call("pack", head=True) == {"sound": True}
    phone.call("leave"); app.processEvents(); assert phone.w._open_editors == [] and phone.page.desk.sound(phone.run)   # /small still finds the sound


def stamp(phone): return next(s for c in phone.call("sessions", have=[phone.run])["campaigns"] for s in c["sessions"] if s["run"] == phone.run).get("stamp")


def test_the_stamp_changes_with_the_lines_and_with_nothing_else(phone, app):   # noqa: F811
    closed = stamp(phone); taken = phone.call("pack")["stamp"]; assert closed == taken == stamp(phone)
    phone.call("leave"); app.processEvents(); assert stamp(phone) == taken   # opened and closed again on the PC
    a = line(phone, "e11"); phone.call("line", id="e11", before=a["text"], was="S1", text="We walk on to the new mill."); assert stamp(phone) != taken
    phone.call("undo_text"); assert stamp(phone) == taken
    a = line(phone, "e11"); phone.call("line_right", id="e11", before=a["text"], was="S1"); assert stamp(phone) != taken
    assert "stamp" not in next(s for c in phone.call("sessions")["campaigns"] for s in c["sessions"] if s["run"] == phone.run)   # only worked out when asked


def test_the_small_sound(phone):   # noqa: F811
    phone.call("pack", head=True); go = lambda a, b, **k: phone.ask("GET", f"/small?run={phone.run}&a={a}&b={b}", **k)
    status, h, body = go(10, 70); assert status == 200 and h["Content-Type"] == "audio/mp4" and body[4:8] == b"ftyp" and len(body) < 60 * 2000
    for a, b in ((400, 500), (20, 10), (0, "x")): assert go(a, b)[0] == 404
    phone.cookie = ""; assert go(10, 70)[0] == 401


def test_a_piece_that_cannot_be_made_is_said(tmp_path):
    p = tmp_path / "x.wav"
    with wave.open(str(p), "wb") as f: f.setnchannels(1); f.setsampwidth(2); f.setframerate(8000); f.writeframes(b"\0" * 16000 * 5)
    did = []
    def run(cmd, **k): did.append(cmd); return SimpleNamespace(returncode=1, stderr=b"no codec")
    with pytest.raises(ValueError, match="no codec"): R.small_sound(p, 1, 3, run)
    assert did[0][did[0].index("-ss") + 1] == "1.000" and did[0][did[0].index("-t") + 1] == "2.000"
    with pytest.raises(ValueError, match="nothing"): R.small_sound(p, 20, 30, run)   # after the end
    assert len(did) == 1


def test_the_page_can_be_kept_by_the_phone(phone):   # noqa: F811
    status, h, body = phone.ask("GET", "/"); assert status == 200 and h["X-Page"] == "sessions" and "worker-src 'self'" in h["Content-Security-Policy"] and "media-src 'self' blob:" in h["Content-Security-Policy"]
    status, h, body = phone.ask("GET", "/sw.js"); assert status == 200 and h["Content-Type"].startswith("text/javascript") and b'"X-Page")==="sessions"' in body   # never the watcher's page
    assert phone.ask("GET", "/sw.js", first="PROXY TCP4 100.64.0.9 100.64.0.1 5 8765\r\n")[0] == 403


def test_off_ends_a_connection_that_is_open(phone, app):   # noqa: F811
    phone.call("sessions"); page = phone.page; c = http.client.HTTPConnection("127.0.0.1", page.server.port, timeout=5); c.connect(); c.sock.sendall(f"PROXY TCP4 {MINE} 100.64.0.1 5 8765\r\n".encode())
    c.request("GET", "/", headers={"Host": "pc.example.ts.net"}); r = c.getresponse(); r.read(); assert r.status == 200 and not r.will_close
    page.off()
    with pytest.raises((OSError, http.client.HTTPException)):
        c.request("GET", "/", headers={"Host": "pc.example.ts.net"}); c.getresponse()
