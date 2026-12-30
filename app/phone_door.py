"""v2.145: the watcher: a small program of its own (Qt-free) that waits for the phone while Local SessionKeeper is closed or its page is off.

Tailscale leads the phone's link here. Is the program's page on, then the connection is handed through to it as it is. Is it off, then the phone
gets a small page that switches it on; is the program closed, that page has one button, Start. Nothing else can be asked of it: for the phone it does not
open the database, reads no session and runs one fixed command. Beside that, and out of the phone's reach, it makes the backup to your folder while the
program is closed (watch_backup, v2.150). Who may ask is decided as in phone_server: your Tailscale account, and the chosen device or a
paired phone. Off until switched on in File, Work from your phone; then Windows starts it.

What it knows is in data/phone_door.json, written by the program only: on, key, device, phones (fingerprints), pipe, root, logs."""
import hmac
import json
import logging
import os
import secrets
import select
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import phone_link
from .config import APP_VERSION
from .phone_rules import Pairing
from .phone_server import PORT, PhoneServer, Refused, _Handler

DOOR_PORT = 8764        # on this PC only; the phone's address has PORT, whoever answers
STARTS_IN = 120         # seconds the program gets to open before Start is offered again
CLOSED, OPENING, STARTING, SILENT = "closed", "opening", "starting", "silent"
SHORTCUT = "Local SessionKeeper phone link.lnk"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
log = logging.getLogger("localsessionkeeper")
_writing = threading.Lock()

PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="Sessions"><title>SessionKeeper</title>
<style nonce="NONCE">:root{color-scheme:light dark}body{font:18px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;min-height:90vh;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:24px}
button{font:inherit;font-weight:600;padding:14px 22px;border-radius:12px;border:0;background:#2b62c9;color:#fff;margin:8px}[hidden]{display:none}</style></head><body>
<h1>SessionKeeper</h1><p id="say" role="status">Looking for the program on the PC…</p><button id="go" type="button" hidden></button>
<script nonce="NONCE">
const say=document.getElementById("say"),go=document.getElementById("go"),since=Date.now();let began=since;
function offer(text,word,does){say.textContent=text;go.textContent=word;go.hidden=false;go.onclick=()=>{go.hidden=true;does()}}
const again=()=>{began=Date.now();step("door")};
async function step(name){let r,d;
 try{r=await fetch("/api/"+name,{method:"POST",headers:{"Content-Type":"application/json","X-SessionKeeper":"1"},body:"{}",credentials:"same-origin"})}
 catch{return offer("The PC cannot be reached. Is it on, and Tailscale connected here?","Try again",again)}
 try{d=await r.json()}catch{d={}}
 if(!d.door)return location.reload();
 if(d.door==="no")return offer(d.error,"Try again",again);
 if(d.door==="closed")return offer(d.error||"SessionKeeper is closed on the PC.","Start SessionKeeper",()=>{began=Date.now();say.textContent="Starting…";step("start")});
 if(Date.now()-began>150000)return offer("It is taking long. The program may be asking something on the PC.","Try again",again);
 say.textContent={starting:"Starting SessionKeeper on the PC…",opening:"Switching the page on…",silent:"The program is open but busy. Waiting…"}[d.door]||"Waiting…";
 setTimeout(()=>step("door"),2000)}
step("door");
</script></body></html>"""


# ---- what the program tells it ----
def settings_file(data_dir):
    return Path(data_dir).resolve() / "phone_door.json"


def read(path):
    for _ in range(5):
        try:
            got = json.loads(Path(path).read_text(encoding="utf-8"))
            return got if isinstance(got, dict) else {}
        except PermissionError:
            time.sleep(0.05)   # being replaced just now
        except (OSError, ValueError):
            return {}
    return {}


def write(path, **new):
    with _writing:
        path = Path(path); some = path.with_suffix(".new")
        some.write_text(json.dumps({**read(path), **new}, ensure_ascii=False), encoding="utf-8")
        for left in range(20, -1, -1):
            try:
                os.replace(some, path); return
            except PermissionError:
                if not left:
                    raise
                time.sleep(0.05)


def tell(path, **new):
    """Who may use the page has changed: only for a watcher that is there."""
    if Path(path).is_file():
        write(path, **new)


# ---- the program, seen from here ----
class Program:
    """call(word) -> CLOSED, SILENT or OPENING, by the same pipe a second start uses (one_copy). start(): the desktop shortcut's command."""

    def __init__(self, pipe, root, logs):
        self.pipe, self.root, self.logs, self._last = pipe, Path(root), Path(logs), None

    def call(self, word=b"phone", wait=4.0):
        if self._last is not None and self._last.is_alive():
            return SILENT   # still waiting for the last answer
        got = []

        def ask():
            try:
                with open("\\\\.\\pipe\\" + self.pipe, "r+b", buffering=0) as f:
                    f.write(word); got.append(OPENING if f.read(2) else SILENT)
            except FileNotFoundError:
                got.append(CLOSED)
            except OSError:
                got.append(SILENT)
        self._last = threading.Thread(target=ask, daemon=True); self._last.start(); self._last.join(wait)
        return got[0] if got else SILENT

    def command(self):
        venv = self.root / ".venv" / "Scripts"
        return [str(venv / "pythonw.exe"), str(Path("app") / "run_logged.py"), "--log", str(self.logs / "LocalSessionKeeper.log"), "--", str(venv / "python.exe"), "-m", "app.main"]

    def start(self):
        env = {k: v for k, v in os.environ.items() if k != "LSK_MIRRORED_LOG"}
        subprocess.Popen(self.command(), cwd=str(self.root), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=HIDDEN)


# ---- the watcher itself ----
class Door(PhoneServer):
    """The phone page's own server and checks, with another page, two things to ask, and connections handed through while the program's page is on."""

    def __init__(self, path, program=None, port=DOOR_PORT, page_port=PORT, clock=time.monotonic):
        self.path, self.page_port, self.ready = Path(path), page_port, False
        told = read(path)
        self.key = str(told.get("key") or "")
        self.program = program or Program(told.get("pipe") or "", told.get("root") or ".", told.get("logs") or "logs")
        self._clock, self._started, self._one = clock, None, threading.Lock()
        super().__init__(Pairing(), self.ask_door, lambda run: "", PAGE, port, _DoorHandler)
        self.kind = "door"
        self._who = lambda address: ("", "", "")   # until Tailscale has said whose this PC is, nobody gets in
        self.told()

    def told(self):
        """Read again for every request, so Forget phones and another device count at once."""
        d = read(self.path)
        self.device = d.get("device") if isinstance(d.get("device"), dict) else {}
        self.pairing = Pairing(d.get("phones") or "")
        return bool(d.get("on"))

    def ask_door(self, name, args):
        with self._one:
            if name == "start":
                return self._start()
            state = self.program.call()
            if state == CLOSED and self._started is not None:
                if self._clock() - self._started < STARTS_IN:
                    state = STARTING
                else:
                    self._started = None; log.warning("Phone link: the program did not open in time")
                    if name == "door":
                        return {"door": CLOSED, "error": "SessionKeeper did not open. Look at the PC, or start it again."}
            elif state == OPENING:
                self._started = None
        if name == "door":
            return {"door": state}
        raise Refused("SessionKeeper is closed on the PC. Load this page again to start it." if state == CLOSED else
                      "The page on the PC had switched itself off. It is being switched on: try again in a few seconds.", 503, door=state)

    def _start(self):
        if self._started is not None and self._clock() - self._started < STARTS_IN:
            return {"door": STARTING}
        state = self.program.call()
        if state != CLOSED:
            return {"door": state}
        try:
            self.program.start()
        except OSError as exc:
            log.warning("Phone link: the program could not be started: %s", exc)
            return {"door": CLOSED, "error": "The program could not be started on the PC."}
        self._started = self._clock(); log.info("Phone link: the program was started from the phone")
        return {"door": STARTING}

    def control(self, words):
        """From this PC only: a connection Tailscale passes on always begins with PROXY."""
        if len(words) != 3 or not self.key or not hmac.compare_digest(words[2].encode(), self.key.encode()):
            return ""
        if words[1] == "stop":
            threading.Thread(target=self._http.shutdown, daemon=True).start()
            return "bye"
        return f"{APP_VERSION} {'ready' if self.ready else 'waiting'}" if words[1] == "here" else ""

    def lead_here(self, link=phone_link, wait=time.sleep, again=15):
        """Tailscale may start after this does: asked until it answers."""
        said = ""
        while True:
            try:
                me = link.status()
                self.let_in([me["name"], me["name"].split(".")[0], *me["ips"]], me["login"], link.who)
                link.switch_on(PORT, to=self.port); self.ready = True
                log.info("Phone link: waiting for the phone"); return
            except Exception as exc:
                if str(exc) != said:
                    said = str(exc); log.warning("Phone link: %s", said)
            wait(again)


class _DoorHandler(_Handler):
    def handle(self):
        try:
            if self.rfile.peek(8)[:8] == b"LSKDOOR ":
                self.wfile.write(self.owner.control(self.rfile.readline(200).decode("ascii", "replace").split()).encode()); return
            if not self.owner.told():
                return
            page = self._page_of_the_program()
        except OSError:
            return
        if page is None:
            super().handle(); return
        self.owner._started = None   # it is open: closed after this is closed, not still starting
        with page:
            hand_through(self.connection, page, self.rfile.read(len(self.rfile.peek())))

    def _page_of_the_program(self):
        try:
            return socket.create_connection(("127.0.0.1", self.owner.page_port), timeout=0.4)
        except OSError:
            return None

    def _json(self, status, data, more=()):
        self.close_connection = True   # the next request may be for the program itself
        super()._json(status, data if "door" in data else {"door": "no", **data}, more)

    def _send(self, status, body=b"", kind="application/json; charset=utf-8", more=()):
        self.close_connection = True
        super()._send(status, body, kind, [*more, ("Connection", "close")])


def hand_through(phone, page, first=b"", quiet=600):
    """Every byte both ways, until one of them ends. Nothing is read or changed: the program checks who it is, as without this."""
    try:
        for s in (phone, page):
            s.settimeout(quiet)
        page.sendall(first); listen = [phone, page]
        while page in listen:
            ready, _, _ = select.select(listen, [], [], quiet)
            if not ready:
                return
            for s in ready:
                some = s.recv(65536); other = page if s is phone else phone
                if some:
                    other.sendall(some); continue
                listen.remove(s)
                if s is phone:
                    page.shutdown(socket.SHUT_WR)
    except OSError:
        pass   # one of them went away


# ---- switching it on and off, from the program ----
def ask(path, word, port=DOOR_PORT, seconds=2):
    """"" when no watcher of this folder is there."""
    key = str(read(path).get("key") or "")
    if not key:
        return ""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=seconds) as s:
            s.sendall(f"LSKDOOR {word} {key}\n".encode()); return s.recv(100).decode("ascii", "replace")
    except OSError:
        return ""


def startup_folder():
    return Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def make_shortcut(path, root, folder):
    """In your own Startup folder: Windows lists it under Settings, Apps, Startup."""
    env = {**os.environ, "LSK_LNK": str(Path(folder) / SHORTCUT), "LSK_EXE": str(Path(root) / ".venv" / "Scripts" / "pythonw.exe"), "LSK_ARGS": f'-m app.phone_door "{path}"', "LSK_ROOT": str(root)}
    say = ("$ErrorActionPreference='Stop'; $s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LSK_LNK); $s.TargetPath=$env:LSK_EXE; $s.Arguments=$env:LSK_ARGS; "
           "$s.WorkingDirectory=$env:LSK_ROOT; $s.Description='Waits for your phone to open Local SessionKeeper'; $s.Save()")
    p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", say], env=env, capture_output=True, text=True, errors="replace", timeout=40, creationflags=HIDDEN, stdin=subprocess.DEVNULL)
    if p.returncode or not (Path(folder) / SHORTCUT).is_file():
        raise ValueError("Windows could not be told to start it: " + (p.stderr or "no shortcut was made").strip()[:300])


def launch(path, root):
    env = {k: v for k, v in os.environ.items() if k != "LSK_MIRRORED_LOG"}
    subprocess.Popen([str(Path(root) / ".venv" / "Scripts" / "pythonw.exe"), "-m", "app.phone_door", str(path)], cwd=str(root), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=HIDDEN)


def _until(test, seconds):
    end = time.monotonic() + seconds
    while not test():
        if time.monotonic() > end:
            return False
        time.sleep(0.2)
    return True


def turn_on(path, root, pipe, logs, device, phones, folder=None, start=launch, shortcut=make_shortcut, port=DOOR_PORT):
    """-> "" or a note. ValueError when it does not run; then nothing is left behind."""
    write(path, on=True, key=secrets.token_urlsafe(24) if not read(path).get("key") else read(path)["key"], device=dict(device or {}), phones=phones, pipe=pipe, root=str(root), logs=str(logs))
    try:
        shortcut(path, root, folder or startup_folder())
        if not ask(path, "here", port):
            start(path, root)
            if not _until(lambda: ask(path, "here", port), 20):
                raise ValueError(f"The watcher did not start. Perhaps another program uses port {port}; logs\\phone_link.log may say more.")
    except Exception:
        turn_off(path, folder, port); raise
    return "" if _until(lambda: ask(path, "here", port).endswith("ready"), 15) else "The watcher runs, but Tailscale does not answer yet. It keeps trying."


def turn_off(path, folder=None, port=DOOR_PORT):
    if ask(path, "stop", port):
        _until(lambda: not ask(path, "here", port, 0.5), 8)
    try:
        ((folder or startup_folder()) / SHORTCUT).unlink(missing_ok=True)
    finally:
        tell(path, on=False)


def look_after(path, root, folder=None, start=launch, shortcut=make_shortcut, port=DOOR_PORT):
    """At the program's start: a watcher that is switched on but gone, of an older version or from another folder is started afresh."""
    d = read(path)
    if not d.get("on"):
        return ""
    moved = str(d.get("root")) != str(root)
    if moved:
        write(path, root=str(root)); shortcut(path, root, folder or startup_folder())
    said = ask(path, "here", port)
    if said.split(" ")[0] == APP_VERSION and not moved:
        return ""
    if said:
        ask(path, "stop", port); _until(lambda: not ask(path, "here", port, 0.5), 8)
    start(path, root)
    return "started afresh"


def main(argv):
    path = Path(argv[1]).resolve(); told = read(path)
    if not told.get("on"):
        return 0
    from logging.handlers import RotatingFileHandler
    logs = Path(told.get("logs") or "logs"); logs.mkdir(parents=True, exist_ok=True)
    h = RotatingFileHandler(logs / "phone_link.log", maxBytes=200_000, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")); log.addHandler(h); log.setLevel(logging.INFO)
    try:
        door = Door(path)
    except OSError as exc:
        log.warning("Phone link: not started, it may run already (%s)", exc); return 1
    threading.Thread(target=door.lead_here, daemon=True).start()
    from .watch_backup import Keeper
    threading.Thread(target=Keeper(told.get("root") or ".", told.get("pipe") or "").run, daemon=True, name="backup").start()
    try:
        door._http.serve_forever(poll_interval=1.0)   # a phone is answered at once; this is only how soon it stops
    finally:
        door._http.end_all(); door._http.server_close(); log.info("Phone link: stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
