"""v2.122: File → Work from your phone…: the page on and off, the pairing code, forget phones. What it starts lives in the main window, so the
page stays on when this window is closed."""
import json
import logging
import threading
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from . import phone_door, phone_link
from .activity_log import result
from .phone_rules import DEVICE_KEY, PHONES_KEY, Pairing
from .phone_server import PORT
from .theme import tone

log = logging.getLogger("localsessionkeeper")
UNUSED_FOR = 30 * 60   # seconds without a tap or sound after which a page that the phone switched on goes off again


class PhonePage:
    """The running page. on() and off() on the window thread; Tailscale is asked in a thread of its own."""

    def __init__(self, window, link=phone_link, door=phone_door):
        from .phone_desk import PhoneDesk
        self.w, self.link = window, link
        self.desk = PhoneDesk(window)
        self.door, self.door_file = door, door.settings_file(window.config["data_dir"])
        self.pairing = Pairing(window.db.meta_get(PHONES_KEY) or "", self._phones_changed)
        try:
            self.device = dict(json.loads(window.db.meta_get(DEVICE_KEY) or "{}"))
        except (ValueError, TypeError):
            self.device = {}
        self.server, self.address, self._passed_on, self.keep_awake = None, "", False, True
        self._idle = QTimer(self.desk); self._idle.setInterval(60_000); self._idle.timeout.connect(self._still_used)

    @property
    def watched(self):
        """Is the watcher switched on, so that the phone's link works by itself?"""
        return bool(self.door.read(self.door_file).get("on"))

    def _phones_changed(self, text):
        self.desk.phones_changed(text); self._tell(phones=text)

    def _tell(self, **new):
        try:
            self.door.tell(self.door_file, **new)
        except OSError:   # a watcher that still lets in a phone you took away is worse than none
            log.exception("Phone link: who may use it could not be passed on, so the watcher is stopped")
            self.door.ask(self.door_file, "stop")

    def called(self):
        """The phone's link was opened (one_copy). The watcher asks more than once: switched on once."""
        if self.server is not None:
            return

        def told(why):
            if not why:
                self.awake(self.keep_awake); self._idle.start(); result("Phone page", "on, by the phone's link")
        self.on(told)

    def _still_used(self):
        if self.server is None:
            self._idle.stop()
        elif time.monotonic() - self.server.asked > UNUSED_FOR:
            result("Phone page", "not used for half an hour"); self.off()

    def watch(self, on):
        """The watcher on or off; in a thread, it asks Tailscale and Windows. -> a note. ValueError: why not."""
        from pathlib import Path
        from .config import app_root
        from .one_copy import pipe_name
        if on:
            return self.door.turn_on(self.door_file, app_root(), pipe_name(self.w.config["data_dir"]), Path(self.w.config["logs_dir"]).resolve(), self.device, json.dumps(self.pairing.phones))
        self.door.turn_off(self.door_file)
        if self.server is not None:
            self.link.switch_on(self.server.port)   # to the page itself again
        else:
            self.link.switch_off(PORT)
        return ""

    def only(self, device):
        """{"id", "name"}: this device alone, without a code; {}: any device of yours, paired with a code."""
        self.device = dict(device or {})
        self.w.db.meta_set(DEVICE_KEY, json.dumps(self.device)); self._tell(device=self.device)
        if self.server is not None:
            self.server.device = self.device
        result("Phone page", "one device, no code" if self.device else "any device, with a code")

    def on(self, told, port=None):
        """told(what went wrong or ""): called on the window thread when the page is on, or is not."""
        from .phone_page import PAGE
        from .phone_server import PhoneServer
        if self.server is not None:
            told(""); return
        try:
            self.server = PhoneServer(self.pairing, self.desk.ask, self.desk.sound, PAGE, PORT if port is None else port)   # started when it knows whose this PC is
        except OSError as exc:
            told(f"The page could not be started ({exc})."); return
        server, answer = self.server, []
        server.device = self.device
        try:
            from .icon import phone_icon
            server.icon = phone_icon()
        except Exception:
            log.exception("Phone page: its icon")

        def work():
            try:
                me = self.link.status(); address = f"https://{me['name']}:{server.port}"
                server.let_in([me["name"], me["name"].split(".")[0], *me["ips"]], me["login"], self.link.who)
                if self.server is not server:
                    answer.append(None); return   # switched off meanwhile
                server.start()
                if self.watched:
                    self.link.switch_on(server.port, to=self.door.DOOR_PORT)
                else:
                    self.link.switch_on(server.port)
                try:
                    self.link.check(address)
                except ValueError:
                    self._lead_away(server.port); raise
                answer.append(address)
            except Exception as exc:
                answer.append(exc)
        threading.Thread(target=work, daemon=True, name="phone page, Tailscale").start()
        poll = QTimer(self.desk); poll.setInterval(200)

        def look():
            if not answer:
                return
            poll.stop(); poll.deleteLater(); got = answer[0]
            if got is None:
                return
            if isinstance(got, Exception):
                if self.server is server:
                    self.off()
                log.warning("Phone page not started: %s", got); told(str(got)); return
            if self.server is not server:   # switched off meanwhile
                self._lead_away(server.port); return
            self._passed_on, self.address = True, got
            result("Phone page", "on"); told("")
        poll.timeout.connect(look); poll.start()

    def _lead_away(self, port):
        """The phone's address stays while the watcher is on: it answers then."""
        return True if self.watched else self.link.switch_off(port)

    def off(self):
        self._idle.stop()
        server, self.server = self.server, None
        if server is None:
            return
        server.stop()
        if self._passed_on:
            self._passed_on = False
            if not self._lead_away(server.port):
                log.warning("Tailscale did not confirm that port %s is no longer passed on", server.port)
        self.address = ""; self.awake(False); self.desk.finish()
        result("Phone page", "off")

    def awake(self, on):
        self.w.phone_awake = bool(on)
        self.w._keep_awake_while_busy()
        if on:
            self.w._awake_timer.start()


class PhoneWindow(QDialog):
    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self.setWindowTitle("Work from your phone"); self.resize(640, 520)
        lay = QVBoxLayout(self)
        intro = QLabel("Mark rolls and correct lines in your phone's browser, at home or away. The PC must be on and awake.\n\n"
                       "Only devices in your own Tailscale network, on your own account, can reach the page, and each phone is paired once with a code. Nothing is put on the internet.")
        intro.setWordWrap(True); lay.addWidget(intro)
        self.switch = QPushButton(); self.switch.clicked.connect(self._switch); lay.addWidget(self.switch)
        self.state = QLabel(); self.state.setWordWrap(True); self.state.setTextInteractionFlags(Qt.TextSelectableByMouse); lay.addWidget(self.state)
        self.link = QCheckBox("Let the phone's link switch this on by itself"); self.link.setChecked(page.watched); self.link.clicked.connect(self._watch); lay.addWidget(self.link)
        self.link.setToolTip("A small watcher starts with Windows and waits for your phone; it uses almost nothing meanwhile. Is this program open, then opening the link switches the page on. "
                             "Is it closed, then the phone shows a button that starts it.\nThe watcher can do only that, and only for the phones allowed here. A page switched on by the phone goes off after half an hour without use.\n"
                             "It cannot wake a PC that is asleep or off.")
        self.told = QLabel(); self.told.setWordWrap(True); self.told.setTextInteractionFlags(Qt.TextSelectableByMouse); tone(self.told, "dim"); lay.addWidget(self.told)
        self._home, self._note = "", ""
        row = QHBoxLayout(); row.addWidget(QLabel("Who may use it:")); self.who = QComboBox(); row.addWidget(self.who, 1); lay.addLayout(row)
        self.who.setToolTip("One device: only that one, and no code. It is known by its Tailscale key, not only by its name. Any device of yours: each is paired once with a code.")
        self.who.addItem("Any device of mine, paired with a code", {})
        if page.device:
            self.who.addItem(f"Only {page.device.get('name')}, no code", page.device); self.who.setCurrentIndex(1)
        self.who.activated.connect(lambda _i: (self.page.only(self.who.currentData()), self._show()))
        self._found = []; threading.Thread(target=self._look_for_devices, daemon=True, name="phone page, devices").start()
        self.code = QLabel(); self.code.setTextInteractionFlags(Qt.TextSelectableByMouse); f = self.code.font(); f.setPointSize(f.pointSize() + 10); f.setBold(True); self.code.setFont(f); lay.addWidget(self.code)
        self.steps = QLabel("On the phone: Tailscale connected, open the address (and type the code, when one is shown). To have it as an app on an iPhone: Safari, Share, Add to Home Screen. Since v2.145 the address begins with https: replace an older icon.")
        self.steps.setWordWrap(True); tone(self.steps, "dim"); lay.addWidget(self.steps)
        self.awake = QCheckBox("Keep this PC awake while the page is on"); self.awake.setChecked(page.keep_awake)
        self.awake.toggled.connect(self._awake); lay.addWidget(self.awake)
        lay.addStretch()
        row = QHBoxLayout()
        self.copy = QPushButton("Copy address"); self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.page.address or self._home))
        self.again = QPushButton("New code"); self.again.clicked.connect(self._new_code)
        self.forget = QPushButton("Forget phones…"); self.forget.clicked.connect(self._forget)
        close = QPushButton("Close"); close.clicked.connect(self.close)
        for b in (self.copy, self.again, self.forget):
            row.addWidget(b)
        row.addStretch(); row.addWidget(close); lay.addLayout(row)
        self._waiting, self._why = False, ""
        self._timer = QTimer(self); self._timer.setInterval(1000); self._timer.timeout.connect(self._show); self._timer.start()
        if page.server is not None and not page.pairing.phones:
            page.pairing.new_code()
        self._show()

    def _look_for_devices(self):
        try:
            found = self.page.link.devices()
        except Exception:
            found = []
        self._found.append(found)   # taken over by _show, on the window thread
        try:
            self._home = f"https://{self.page.link.status()['name']}:{PORT}"
        except Exception:
            pass   # shown when the page is on

    def _watch(self, on):
        from .background import run_blocking_in_thread
        try:
            self._note = run_blocking_in_thread(self.page.watch, on, parent=self, label="Starting the watcher…" if on else "Stopping the watcher…") or ""
            result("Phone link", "watcher on" if on else "watcher off")
        except Exception as exc:
            log.warning("Phone link: %s", exc); self._note = f"That did not work: {exc}"
        self.link.setChecked(self.page.watched); self._show()

    def _switch(self):
        self._why = ""
        if self.page.server is not None:
            self.page.off()
        else:
            self._waiting = True; self.page.on(self._told)
        self._show()

    def _told(self, why):
        self._waiting, self._why = False, why
        if not why:
            self.page.pairing.new_code(); self.page.awake(self.page.keep_awake)
        try:
            self._show()
        except RuntimeError:
            pass   # the window was closed meanwhile

    def _awake(self, on):
        self.page.keep_awake = on
        if self.page.address:
            self.page.awake(on)

    def _new_code(self):
        self.page.pairing.new_code(); self._show()

    def _forget(self):
        if QMessageBox.question(self, "Forget phones", f"Forget the {len(self.page.pairing.phones)} paired phone(s)? Each has to be paired again with a new code. Nothing else changes.") == QMessageBox.Yes:
            self.page.pairing.forget_all(); result("Phone page", "phones forgotten"); self._show()

    def _show(self):
        p, on = self.page, bool(self.page.address)
        while self._found:
            for d in self._found.pop():
                if d["id"] not in [(self.who.itemData(i) or {}).get("id") for i in range(self.who.count())]:
                    self.who.addItem(f"Only {d['name']}, no code", d)
        self.switch.setText("Switching on…" if self._waiting else "Switch off" if on else "Switch on"); self.switch.setEnabled(not self._waiting)
        n = len(p.pairing.phones); paired = f"Only {p.device.get('name')} can use it, without a code." if p.device else f"{n} phone(s) paired." if n else "No phone paired yet."
        self.state.setText(f"The page is on:\n{p.address}\n\n{paired}" if on else "Asking Tailscale…" if self._waiting else f"Not switched on: {self._why}" if self._why else f"The page is off. {paired}")
        import time
        valid = on and not p.device and p.pairing.code and time.time() < p.pairing.until
        self.code.setText(f"{p.pairing.code[:4]} {p.pairing.code[4:]}" if valid else ""); self.code.setVisible(bool(valid))
        watched = self.link.isChecked(); nobody = watched and not p.device and not n
        lines = [f"The phone's link works while the PC is on: {self._home}" if watched and self._home and not on else "",
                 "Nobody can use the link yet: choose your phone below, or switch the page on and pair it." if nobody else "", self._note]
        self.told.setText("\n".join(x for x in lines if x)); self.told.setVisible(any(lines))
        self.copy.setEnabled(on or watched and bool(self._home)); self.again.setEnabled(on and not p.device)
        self.forget.setEnabled(bool(n)); self.steps.setVisible(on)
