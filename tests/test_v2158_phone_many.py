"""v2.158: the phone's lists sorted by name or played-on day, Take all and Update all: the real page in a headless Edge or Chrome, asked of the real program.
Left out on a PC without either browser. Made-up sessions."""
import json
import subprocess
import time
import urllib.request
import wave
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl

from tests.test_v2122_phone import LINES, MAP, SOUND, app, line, phone, pump, window   # noqa: F401

BROWSER = next((p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                            r"C:\Program Files\Google\Chrome\Application\chrome.exe") if Path(p).is_file()), None)
TITLES = {"Session 10": "2026-10-01", "Session 2": "2026-11-05", "Session 1": ""}   # the last one: only the day of its file


def written(port):
    """Both lines of the browser's port file are there (it cannot be read for a moment while the browser writes it)."""
    try: return len(port.read_text().splitlines()) > 1
    except OSError: return False


class Browser:
    """A page in a headless browser, by its own debugging connection (nothing to install)."""
    def __init__(self, folder):
        from PySide6.QtWebSockets import QWebSocket
        self.p = subprocess.Popen([BROWSER, "--headless=new", "--remote-debugging-port=0", "--remote-allow-origins=*", f"--user-data-dir={folder}", "--no-first-run", "--disable-gpu", "about:blank"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            port = folder / "DevToolsActivePort"; pump(lambda: written(port), 40)
            with urllib.request.urlopen(f"http://127.0.0.1:{port.read_text().splitlines()[0]}/json/list", timeout=10) as r:
                at = next(t["webSocketDebuggerUrl"] for t in json.load(r) if t["type"] == "page")
            self.got, self.n, on = {}, 0, []
            self.ws = QWebSocket(); self.ws.connected.connect(lambda: on.append(1)); self.ws.textMessageReceived.connect(lambda t: self.got.update({json.loads(t).get("id"): json.loads(t)})); self.ws.open(QUrl(at)); pump(lambda: on)
        except BaseException:
            self.p.kill(); raise

    def send(self, method, **params):
        self.n += 1; n = self.n; self.ws.sendTextMessage(json.dumps({"id": n, "method": method, "params": params})); pump(lambda: n in self.got, 40)
        return self.got.pop(n).get("result", {})

    def js(self, code):
        r = self.send("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True); assert "exceptionDetails" not in r, r["exceptionDetails"]
        return r["result"].get("value")

    def until(self, code, seconds=40):
        end = time.time() + seconds
        while time.time() < end:
            if self.js(f"!!({code})"): return
        raise AssertionError(f"never: {code}\non the page: {self.js('document.body.innerText')[:1500]}")

    def tap(self, words):
        self.until(f"!busy&&[...document.querySelectorAll('button')].some(b=>b.offsetParent&&!b.disabled&&b.textContent.includes({json.dumps(words)}))")
        self.js(f"[...document.querySelectorAll('button')].find(b=>b.offsetParent&&b.textContent.includes({json.dumps(words)})).click()")

    def close(self):
        self.ws.close(); self.p.kill(); self.p.wait(10)


@pytest.fixture
def three(phone, tmp_path):   # noqa: F811
    """Three sessions with sound, and the page open and paired in a browser."""
    if BROWSER is None: pytest.skip("no Edge or Chrome on this PC")
    ph = phone; w, db = ph.w, ph.db; camp = w.current_campaign_id; ph.runs = {}
    with db.conn: db.conn.execute("DELETE FROM recordings WHERE id NOT IN (SELECT recording_id FROM transcript_runs WHERE id=?)", (ph.run,))   # those of other tests
    for n, (title, day) in enumerate(TITLES.items()):
        if n:
            p = tmp_path / f"{n}.wav"; p.write_bytes(b"RIFF"); db.add_recording(camp, str(p))
        rec = db.recordings(camp)[-1]["id"]
        if n:
            segs = [{"_edit_id": f"{n}e{i}", "start": float(t), "end": t + 1.5, "speaker_id": who, "text": text, "speaker_confirmed": False} for i, (t, who, text) in enumerate(LINES)]
            run = db.save_transcript(rec, "en", "probe", "x", json.dumps(segs)); db.update_transcript_run(run, "x", json.dumps(segs), json.dumps(MAP))
            with wave.open(str(tmp_path / "rec" / "processed_audio" / f"{rec}.wav"), "wb") as f:
                f.setnchannels(1); f.setsampwidth(2); f.setframerate(1000); f.writeframes(SOUND)
        else: run = ph.run
        with db.conn: db.conn.execute("UPDATE recordings SET display_title=?, played_on=?, file_modified='2026-10-20 23:00:00' WHERE id=?", (title, day, rec))
        ph.runs[title] = run
    server = ph.page.server; server._who = None; server.device = {}   # this PC itself, with a code
    b = Browser(tmp_path / "browser"); ph.b = b
    b.send("Page.navigate", url=f"http://localhost:{server.port}/"); b.until("document.getElementById('code')")
    b.js(f"document.getElementById('code').value={json.dumps(ph.page.pairing.new_code())}"); b.tap("Pair"); b.until("document.getElementById('order')")
    yield ph
    b.close()


NAMES = "[...document.querySelectorAll('.item .open b')].map(b=>b.textContent)"
KEPT = "packs().then(ps=>Object.fromEntries(ps.map(p=>[p.title,{lines:p.rows.map(r=>r.text),sound:p.sound,all:p.have===p.parts.length,bytes:p.bytes,rolls:!!p.rolls,ops:p.w.ops.length}])))"


def test_what_the_pc_tells_of_the_day_and_the_sound(phone):   # noqa: F811
    with phone.db.conn: phone.db.conn.execute("UPDATE recordings SET played_on='2026-10-01'")
    s = next(s for c in phone.call("sessions")["campaigns"] for s in c["sessions"] if s["run"] == phone.run); assert (s["played"], s["day"], s["guess"], s["seconds"]) == ("2026-10-01", "1 Oct 2026", False, 310)
    with phone.db.conn: phone.db.conn.execute("UPDATE recordings SET played_on='', file_modified='2026-10-20 02:00:00'")
    for f in (phone.tmp / "rec" / "processed_audio").iterdir(): f.unlink()
    s = next(s for c in phone.call("sessions")["campaigns"] for s in c["sessions"] if s["run"] == phone.run); assert (s["day"], s["guess"], s["seconds"]) == ("19 Oct 2026", True, 0)   # after midnight: the evening before


def test_sort_take_all_and_update_all(three):
    ph, b = three, three.b
    pick = lambda v: b.js(f"(()=>{{const s=document.getElementById('order');s.value='{v}';s.onchange();return {NAMES}}})()")
    assert b.js(NAMES) == list(TITLES)                                                          # as on the PC
    assert pick("name") == ["Session 1", "Session 2", "Session 10"] and pick("new") == ["Session 2", "Session 1", "Session 10"] and pick("old") == ["Session 10", "Session 1", "Session 2"]
    text = b.js("document.body.innerText"); assert "played 5 Nov 2026" in text and "probably played 20 Oct 2026" in text
    # Take all: first stopped at once, then the rest with the sound
    b.tap("Take all 3"); b.until("document.getElementById('box').open"); assert "With the sound: about 4 MB" in b.js("document.getElementById('box').innerText")
    b.tap("With the sound"); b.until("S.screen==='taking'"); b.js("[...document.querySelectorAll('#foot button')].find(x=>x.textContent==='Stop').click()"); b.until("!busy&&S.screen==='sessions'&&document.body.innerText.includes('Stopped.')")
    done = b.js(KEPT); assert len(done) < 3 or not all(x["all"] for x in done.values())
    for _ in range(6):                                                                          # what the stop left, whichever way the page offers it
        words = b.js("[...document.querySelectorAll('button')].map(x=>x.textContent).join()")
        if "⤓ Update all" in words: b.tap("⤓ Update all")
        elif "Take all" in words: b.tap("Take all"); b.tap("With the sound")
        elif len(b.js(KEPT)) < 3: b.js("document.querySelector('[aria-label^=\"Take Session\"]').click()"); b.tap("Put it on this phone")
        else: break
        b.until("!busy&&S.screen==='sessions'")
    kept = b.js(KEPT); assert set(kept) == set(TITLES) and all(x["all"] and x["sound"] and x["bytes"] > 5000 and x["rolls"] and len(x["lines"]) == len(LINES) for x in kept.values())
    assert b.js("S.screen==='sessions'&&" + NAMES + ".slice(0,3).join()") == "Session 10,Session 1,Session 2" and "Update all" not in b.js("document.body.innerText") and not ph.w._open_editors   # each closed again on the PC
    # two change on the PC; in one of them something of yours waits on the phone: only the other is taken again
    for title in ("Session 2", "Session 10"):
        run = ph.runs[title]; segs = json.loads(ph.db.run(run, "segments_json")["segments_json"]); segs[-1]["text"] = "We walk on to the new mill."; ph.db.update_transcript_run(run, "x", json.dumps(segs), json.dumps(MAP))
    b.js(f"kept('work','readwrite',s=>s.put(Object.assign(empty({json.dumps(ph.runs['Session 10'])}),{{ops:[{{id:'x',name:'line',args:{{id:'e0'}},what:'a change'}}]}})))")
    b.js("void act(sessions)"); b.until("!busy&&document.body.innerText.includes('Update all: 1 changed')"); assert "1 session is not in Update all" in b.js("document.body.innerText")
    for f in (ph.tmp / "rec" / "processed_audio").iterdir(): f.unlink()                          # and the PC has no sound any more: what is on the phone stays
    b.tap("Update all"); b.until("!busy&&S.screen==='sessions'&&!document.body.innerText.includes('⤓ Update all')"); after = b.js(KEPT)
    assert after["Session 2"]["lines"][-1] == "We walk on to the new mill." and after["Session 10"] == dict(kept["Session 10"], ops=1) and after["Session 1"] == kept["Session 1"]
    assert after["Session 2"]["bytes"] == kept["Session 2"]["bytes"] and after["Session 2"]["all"]
    # without the PC: the same order and days
    b.js("(async()=>keptOnly(await packs(),'Not connected',true))()"); b.until("document.body.innerText.includes('Not connected')")
    assert pick("new")[:3] == ["Session 2", "Session 1", "Session 10"] and "played 5 Nov 2026" in b.js("document.body.innerText")


def test_one_that_fails_does_not_stop_the_others(three, monkeypatch):
    from app.phone_server import Refused
    ph, b = three, three.b; desk = ph.page.desk; real = desk.do_pack

    def pack(run, head=False):
        if run == ph.runs["Session 2"]: raise Refused("This one cannot be read.")
        return real(run, head)
    monkeypatch.setattr(desk, "do_pack", pack)
    b.tap("Take all 3"); b.tap("Lines and rolls only"); b.until("!busy&&S.screen==='sessions'&&document.body.innerText.includes('Session 2: This one cannot be read.')")
    kept = b.js(KEPT); assert set(kept) == {"Session 10", "Session 1"} and not any(x["sound"] for x in kept.values())
