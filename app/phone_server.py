"""v2.122: the small web server behind the phone page (Qt-free). It listens on this PC only; phone_link passes it on.

Every request is checked: the address it was sent to (no other web site can reach it through your browser), the Tailscale account, the phone's key.
What a request does is not here: ask(name, args) answers it in the program's own windows (phone_desk)."""
import gzip
import json
import logging
import secrets
import socket
import subprocess
import sys
import threading
import time
import wave
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .phone_page import WORKER
from .phone_rules import Sound, part, small_sound

COOKIE, PORT, BIGGEST = "lsk_phone", 8765, 256 * 1024
log = logging.getLogger("localsessionkeeper")


class Refused(Exception):
    """What was asked cannot be done now; the text is shown on the phone. extra: more for the page (a question, the line as it is now)."""

    def __init__(self, text, status=409, **extra):
        super().__init__(text); self.status, self.extra = status, extra


class _Http(ThreadingHTTPServer):
    def __init__(self, *a):
        self._live, self._ended, self._lock = set(), False, threading.Lock()
        super().__init__(*a)

    def process_request_thread(self, request, client_address):
        with self._lock:
            self._live.add(request)
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._lock:
                self._live.discard(request)

    def end_all(self):
        """v2.146: also the connections a phone has open: they were answered on after the page was switched off."""
        with self._lock:
            self._ended = True
            for s in self._live:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass   # it went by itself

    def verify_request(self, request, client_address):
        return not self._ended

    allow_reuse_address = sys.platform != "win32"   # v2.145: on Windows that would let a second program listen on the same port
    daemon_threads = True

    def handle_error(self, request, client_address):
        log.warning("Phone page: a connection ended early", exc_info=True)


class PhoneServer:
    """ask(name, args) -> dict, called from the server's threads. sound(run id) -> path of its prepared recording."""

    def __init__(self, pairing, ask, sound, page, port=PORT, handler=None):
        self.pairing, self.ask, self.sound, self.page = pairing, ask, sound, page
        self.hosts, self.login, self._who, self._known = {"127.0.0.1", "localhost"}, "", None, {}
        self.device, self.icon = {}, b""   # {"id", "name"}: only this device, and without a code
        self.kind, self._making = "sessions", threading.Lock()   # what the page is, for the phone's own copy of it; one piece of small sound at a time
        self.asked = time.monotonic()   # when somebody who may use it last asked something
        outer = self

        class Handler(handler or _Handler):
            owner = outer
        self._http = _Http(("127.0.0.1", port), Handler)
        self.port = self._http.server_address[1]
        self._thread = threading.Thread(target=self._http.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True, name="phone page")

    def let_in(self, names, login, who):
        """The names this PC has in your Tailscale network, your account there, and who(address) -> (account, device id, name). From now on a
        connection that does not say where it comes from is refused."""
        self.hosts |= {str(n).casefold() for n in names if n}; self.login, self._who = str(login or ""), who

    def is_yours(self, address):
        """Does this address belong to a device of your account?"""
        return self._who is None or bool(self.login) and self._whose(address)[0].casefold() == self.login.casefold()   # None: not passed on, this PC only

    def is_the_device(self, address):
        return bool(self.device.get("id")) and self.is_yours(address) and self._whose(address)[1] == self.device["id"]

    def _whose(self, address):
        """Remembered for a minute."""
        if not address or self._who is None:
            return "", "", ""
        found, until = self._known.get(address, (("", "", ""), 0.0))
        if time.monotonic() > until:
            try:
                found = self._who(address)
            except Exception:
                log.exception("Phone page: whose device is it"); found = ("", "", "")
            if len(self._known) > 200:
                self._known.clear()
            self._known[address] = (found, time.monotonic() + (60 if found[0] else 5))
        return found

    def start(self):
        self._thread.start(); return self

    def stop(self):
        if self._thread.is_alive():
            self._http.shutdown()
        self._http.end_all(); self._http.server_close()


class _Handler(BaseHTTPRequestHandler):
    owner, protocol_version, timeout, caller = None, "HTTP/1.1", 40, ""
    _read = True   # is the body of this request read?
    server_version, sys_version = "SessionKeeper", ""

    def handle(self):
        """Tailscale writes one line before the request: PROXY TCP4 <the device> <this PC> <port> <port>."""
        try:
            if self.rfile.peek(6)[:6] == b"PROXY ":
                words = self.rfile.readline(108).decode("ascii", "replace").split()
                self.caller = words[2] if len(words) == 6 and words[1] in ("TCP4", "TCP6") else ""
            super().handle()
        except OSError:
            pass   # the phone went away

    def log_message(self, *_):
        pass   # the address holds times only, but the log is for what the program did

    def _send(self, status, body=b"", kind="application/json; charset=utf-8", more=()):
        if len(body) > 1000 and not kind.startswith("audio") and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            body = gzip.compress(body, 5); more = [*more, ("Content-Encoding", "gzip")]
        self.send_response(status)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"), *more):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, data, more=()):
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), more=more)

    def _stop(self, status, text):
        self.close_connection = True   # a body that was not read must not be taken for the next request
        size = str(self.headers.get("Content-Length") or "0")
        if not self._read and size.isdigit() and int(size) <= BIGGEST:
            self._read = True; self.rfile.read(int(size))   # v2.126: closed with it unread, Windows drops the answer too and the phone only sees "cannot be reached"
        self._json(status, {"error": text})

    def _welcome(self):
        """Is this request for this page and from you? Answers it when not."""
        host = (self.headers.get("Host") or "").casefold()
        name = host[1:].split("]")[0] if host.startswith("[") else host.split(":")[0]
        if name.rstrip(".") not in self.owner.hosts:
            self._stop(403, "Not for this address."); return False
        if not self.owner.is_yours(self.caller):
            self._stop(403, "This page is only for the owner of this PC's Tailscale account."); return False
        return True

    def _may(self):
        """The chosen device, or when none is chosen a paired one. Answers the request when it is neither."""
        device = self.owner.device
        if device.get("id"):
            if self.owner.is_the_device(self.caller):
                self.owner.asked = time.monotonic(); return True
            self._stop(403, f"This page is set to work on {device.get('name') or 'another device'} only. On the PC: File, Work from your phone."); return False
        if self._paired():
            self.owner.asked = time.monotonic(); return True
        self._stop(401, "Pair this phone first."); return False

    def _paired(self):
        try:
            jar = SimpleCookie(self.headers.get("Cookie") or "")
        except CookieError:
            return False
        return COOKIE in jar and self.owner.pairing.knows(jar[COOKIE].value)

    def do_GET(self):
        if not self._welcome():
            return
        url = urlsplit(self.path)
        if url.path == "/":
            nonce = secrets.token_urlsafe(16)
            rules = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; img-src 'self'; media-src 'self' blob:; connect-src 'self'; worker-src 'self'; "
                     "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            self._send(200, self.owner.page.replace("NONCE", nonce).encode("utf-8"), "text/html; charset=utf-8", [("Content-Security-Policy", rules), ("X-Page", self.owner.kind)]); return
        if url.path == "/sw.js":
            self._send(200, WORKER.encode("utf-8"), "text/javascript; charset=utf-8"); return
        if url.path in ("/icon.png", "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png") and self.owner.icon:
            self._send(200, self.owner.icon, "image/png"); return
        if url.path not in ("/clip", "/small"):
            self._stop(404, "There is nothing here."); return
        if not self._may():
            return
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            path = self.owner.sound(q.get("run", ""))
            if not path:
                self._stop(404, "The sound of this session is not prepared on the PC."); return
            if url.path == "/small":   # v2.146: to keep on the phone
                self.connection.settimeout(600)
                with self.owner._making:
                    data = small_sound(path, float(q["a"]), float(q["b"]))
                self.owner.asked = time.monotonic(); self._send(200, data, "audio/mp4"); return
            sound = Sound(path, float(q["a"]), float(q["b"]))
        except (KeyError, ValueError, OSError, EOFError, wave.Error, subprocess.SubprocessError) as exc:
            self._stop(404, f"No sound there: {exc}"); return
        try:
            try:
                asked = part(self.headers.get("Range"), sound.size)
            except ValueError:
                self._send(416, b"", "audio/wav", [("Content-Range", f"bytes */{sound.size}")]); return
            a, b = asked or (0, sound.size - 1)
            self.connection.settimeout(600)   # a phone that has enough for now stops reading for a while
            self.close_connection = True
            self.send_response(200 if asked is None else 206)
            for k, v in (("Content-Type", "audio/wav"), ("Content-Length", str(b + 1 - a)), ("Accept-Ranges", "bytes"), ("Cache-Control", "no-store"), ("Connection", "close"),
                         *([("Content-Range", f"bytes {a}-{b}/{sound.size}")] if asked else [])):
                self.send_header(k, v)
            self.end_headers()
            for some in sound.parts(a, b):
                self.wfile.write(some)
        finally:
            sound.close()

    def do_POST(self):
        self._read = False
        if not self._welcome():
            return
        origin = self.headers.get("Origin")
        if self.headers.get("X-SessionKeeper") != "1" or (origin and urlsplit(origin).netloc.casefold() != (self.headers.get("Host") or "").casefold()):
            self._stop(403, "Not from this page."); return
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 <= size <= BIGGEST:
                raise ValueError
            self._read = True; args = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            self._stop(400, "That could not be read."); return
        name = urlsplit(self.path).path.removeprefix("/api/")
        if name == "pair":
            key, why = self.owner.pairing.pair(args.get("code"), args.get("name"))
            if key is None:
                self._json(403, {"error": why}); return
            self._json(200, {"ok": True}, [("Set-Cookie", f"{COOKIE}={key}; Path=/; Max-Age=31536000; HttpOnly; Secure; SameSite=Strict")]); return
        if not self._may():
            return
        try:
            self._json(200, self.owner.ask(name, args))
        except Refused as exc:
            self._json(exc.status, {"error": str(exc), **exc.extra})
        except Exception:
            log.exception("Phone page: %s", name)
            self._json(500, {"error": "That went wrong on the PC. The program's log says what."})
