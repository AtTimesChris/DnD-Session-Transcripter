"""v2.122: Tailscale passes the phone page on to your own devices (Qt-free). The program itself listens on this PC only.

Used: `tailscale serve` (your own Tailscale network). Never `tailscale funnel` (the internet)."""
import ipaddress
import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find():
    """Where tailscale.exe is, or ""."""
    for path in (shutil.which("tailscale"), Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Tailscale" / "tailscale.exe"):
        if path and Path(path).is_file():
            return str(path)
    return ""


def run(args, exe=None, seconds=15):
    """-> (worked, what it said)."""
    exe = exe or find()
    if not exe:
        return False, "Tailscale was not found on this PC."
    try:
        p = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=seconds, creationflags=HIDDEN, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:   # it waits when something must be allowed first, and says where
        said = exc.stdout or b""
        return False, (said.decode("utf-8", "replace") if isinstance(said, bytes) else said).strip() or "Tailscale did not answer in time."
    except OSError as exc:
        return False, str(exc)
    return p.returncode == 0, (p.stdout if p.returncode == 0 else p.stderr or p.stdout).strip()


def read_status(text):
    """`tailscale status --json` -> {"name", "login", "ips"}; ValueError with the reason when it is not usable."""
    data = json.loads(text)
    if data.get("BackendState") != "Running":
        raise ValueError("Tailscale is not connected on this PC. Open Tailscale, connect, then try again.")
    me = data.get("Self") or {}
    user = (data.get("User") or {}).get(str(me.get("UserID"))) or {}
    name, login = str(me.get("DNSName") or "").rstrip("."), str(user.get("LoginName") or "")
    if not name or not login:
        raise ValueError("Tailscale did not say this PC's name or whose it is.")
    return {"name": name, "login": login, "ips": [str(i) for i in me.get("TailscaleIPs") or []]}


def status(call=run):
    ok, text = call(["status", "--json"])
    if not ok:
        raise ValueError(text or "Tailscale did not answer.")
    return read_status(text)


def taken(text, port):
    """Is this port passed on already, to something else than this page? text: `tailscale serve status --json`."""
    try:
        data = json.loads(text or "{}") or {}
    except ValueError:
        return False
    mine = (data.get("TCP") or {}).get(str(port))
    return mine is not None and mine.get("TCPForward") not in [f"{h}:{p}" for h in ("127.0.0.1", "localhost") for p in (port, port - 1)]   # port - 1: phone_door


def switch_on(port, call=run, to=None):
    """v2.145: https. Tailscale holds the certificate and passes on what was said, with the caller's address in front (PROXY protocol), so who() can
    say whose device it is. to: another port on this PC than the phone's (phone_door). A phone keeps a page for later only over https. Not `--http`: Tailscale 1.104.5 answered every request with a 404 of its own there (28 Dec 2026)."""
    ok, text = call(["serve", "status", "--json"])
    if ok and taken(text, port):
        raise ValueError(f"Tailscale already passes port {port} on to something else. That was left as it is.")
    ok, text = call(["serve", "--bg", f"--tls-terminated-tcp={port}", "--proxy-protocol=1", f"tcp://127.0.0.1:{to or port}"])
    if not ok:
        raise ValueError(text or "Tailscale could not pass the page on.")


def switch_off(port, call=run):
    """Only this page's own port: anything else you share with Tailscale stays."""
    return call(["serve", f"--tls-terminated-tcp={port}", "off"])[0]


def who(address, call=run):
    """(account, device id, device name) of this address in your network, ("", "", "") when Tailscale does not know it."""
    ok, text = call(["whois", "--json", str(ipaddress.ip_address(address))])
    try:
        data = json.loads(text) if ok else {}
        node = data.get("Node") or {}
        login = "" if node.get("Tags") else str((data.get("UserProfile") or {}).get("LoginName") or "")
        return login, str(node.get("StableID") or ""), str(node.get("ComputedName") or node.get("Name") or "").split(".")[0]
    except (ValueError, AttributeError):
        return "", "", ""


def read_devices(text):
    """`tailscale status --json` -> your own other devices [{"id", "name"}], phones and tablets first."""
    data = json.loads(text); me = (data.get("Self") or {}).get("UserID")
    mine = [p for p in (data.get("Peer") or {}).values() if p.get("UserID") == me and p.get("ID") and not p.get("Tags")]
    mine.sort(key=lambda p: (str(p.get("OS")).casefold() not in ("ios", "android"), str(p.get("DNSName")).casefold()))
    return [{"id": str(p["ID"]), "name": str(p.get("DNSName") or p.get("HostName") or "").split(".")[0]} for p in mine]


def devices(call=run):
    ok, text = call(["status", "--json"])
    return read_devices(text) if ok else []


def check(address, seconds=40):
    """Loads the page the way a phone does (the first time Tailscale fetches the certificate, which takes a while). ValueError when that does not work: better known here than on the phone."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(address, timeout=seconds) as r:
            if b"SessionKeeper" in r.read():
                return
            why = "something else answered"
    except OSError as exc:
        why = str(exc)
    raise ValueError(f"Tailscale is on, but the page cannot be reached at {address} ({why}).")
