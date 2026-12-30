"""v2.122: the phone page's pairing codes and pieces of sound (Qt-free).

A phone is paired once with a code shown on the PC and then has a long random key, kept in a cookie. Only the key's fingerprint is kept here."""
import hashlib
import hmac
import json
import secrets
import struct
import threading
import time
import wave

PHONES_KEY = "phone_page|phones"   # app_metadata: [{"hash", "name", "added", "seen"}]
CODE_LASTS = 600        # seconds a code can be used
TRIES, WAIT = 5, 60     # wrong codes before there is a new one, and the seconds nobody can pair then
UNUSED = 90 * 86400     # a phone not seen for this long has to be paired again
LONGEST = 1800.0        # seconds of sound in one piece
DEVICE_KEY = "phone_page|device"   # app_metadata: {"id", "name"}, the one device that may use the page, without a code


def fingerprint(key):
    return hashlib.sha256(str(key).encode("utf-8")).hexdigest()


class Pairing:
    """Which phones may use the page. changed(json text): called when the list has to be saved (from any thread)."""

    def __init__(self, saved="", changed=None, clock=time.time):
        self._lock, self._clock, self._changed = threading.Lock(), clock, changed
        try:
            phones = json.loads(saved or "[]")
            self.phones = [p for p in phones if isinstance(p, dict) and p.get("hash")]
        except (ValueError, TypeError):
            self.phones = []
        self.code, self.until, self._wrong, self._closed_until = "", 0.0, 0, 0.0

    def new_code(self):
        with self._lock:
            return self._new_code()

    def _new_code(self):
        self.code, self.until, self._wrong = f"{secrets.randbelow(10 ** 8):08d}", self._clock() + CODE_LASTS, 0
        return self.code

    def pair(self, typed, name=""):
        """-> (key or None, why not)."""
        with self._lock:
            now = self._clock()
            if now < self._closed_until:
                return None, "Too many wrong codes. Wait a minute, then use the new code on the PC."
            if not self.code or now > self.until:
                return None, "That code is no longer valid. On the PC: File, Work from your phone, New code."
            digits = "".join(c for c in str(typed or "") if c in "0123456789")
            if not hmac.compare_digest(digits, self.code):
                self._wrong += 1
                if self._wrong >= TRIES:
                    self._new_code(); self._closed_until = now + WAIT
                    return None, "Too many wrong codes. Wait a minute, then use the new code on the PC."
                return None, "That is not the code shown on the PC."
            key = secrets.token_urlsafe(32)
            self.phones.append({"hash": fingerprint(key), "name": str(name or "Phone")[:60], "added": now, "seen": now})
            self.code = ""   # a code works once
            text = json.dumps(self.phones)
        self._save(text)
        return key, ""

    def knows(self, key):
        if not key:
            return False
        mark, text = fingerprint(key), None
        with self._lock:
            now = self._clock()
            found = next((p for p in self.phones if hmac.compare_digest(p["hash"], mark)), None)
            if found is None or now - float(found.get("seen") or 0) > UNUSED:
                return False
            if now - float(found.get("seen") or 0) > 3600:
                found["seen"] = now; text = json.dumps(self.phones)
        if text:
            self._save(text)
        return True

    def forget_all(self):
        with self._lock:
            self.phones = []
        self._save("[]")

    def _save(self, text):
        if self._changed:
            self._changed(text)


class Sound:
    """A stretch of a prepared recording as one WAV file, read from the disk as it is asked for. ValueError when there is nothing there."""

    def __init__(self, path, start, end):
        self._file = open(path, "rb")
        try:
            with wave.open(self._file) as w:
                rate, self._frame = w.getframerate(), w.getnchannels() * w.getsampwidth()
                first, last = int(max(0.0, float(start)) * rate), min(int(float(end) * rate), w.getnframes())
                last = min(last, first + int(LONGEST * rate))
                if last <= first:
                    raise ValueError("nothing to play there")
                w.readframes(1); self._from = self._file.tell() - self._frame + first * self._frame   # where the sound begins in the file
                data = (last - first) * self._frame
                self.head = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + data, b"WAVE", b"fmt ", 16, 1, w.getnchannels(), rate, rate * self._frame, self._frame, w.getsampwidth() * 8, b"data", data)
            self.size = len(self.head) + data
        except BaseException:
            self.close(); raise

    def parts(self, first, last, block=65536):
        """The bytes from first to last, in blocks."""
        if first < len(self.head):
            yield self.head[first:last + 1]
            first = len(self.head)
        self._file.seek(self._from + first - len(self.head)); left = last + 1 - first
        while left > 0:
            some = self._file.read(min(block, left))
            if not some:
                return
            left -= len(some); yield some

    def close(self):
        self._file.close()


def small_sound(path, start, end, run=None):
    """A stretch of a prepared recording made small for the phone (AAC, about 15 MB an hour). ValueError: nothing there, or it could not be made."""
    import subprocess
    import tempfile
    from pathlib import Path
    from .media import ffmpeg_executable
    with wave.open(str(path)) as w:
        length = w.getnframes() / w.getframerate()
    start, end = max(0.0, float(start)), min(float(end), length)
    if not 0 < end - start <= LONGEST + 1:
        raise ValueError("nothing to play there")
    exe = ffmpeg_executable()
    if not exe:
        raise ValueError("FFmpeg was not found on the PC")
    with tempfile.TemporaryDirectory(prefix="lsk_phone_") as folder:
        out = Path(folder) / "piece.m4a"
        p = (run or subprocess.run)([exe, "-v", "error", "-nostdin", "-y", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(path), "-ac", "1", "-c:a", "aac", "-b:a", "32k",
                                     "-movflags", "+faststart", str(out)], capture_output=True, timeout=110, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if p.returncode or not out.is_file():
            raise ValueError("FFmpeg could not make it smaller: " + (p.stderr or b"").decode("utf-8", "replace").strip()[:200])
        return out.read_bytes()


def mark_of(what):
    """A short sign that is the same for the same content."""
    return hashlib.sha256(json.dumps(what, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def put_ids(what, ids):
    """The phone's own names for new lines and rolls, changed for the real ones wherever they stand (only whole values)."""
    if isinstance(what, dict):
        return {k: put_ids(v, ids) for k, v in what.items()}
    if isinstance(what, list):
        return [put_ids(v, ids) for v in what]
    seen = set()
    while isinstance(what, str) and what in ids and what not in seen:   # a row can get another key more than once
        seen.add(what); what = ids[what]
    return what


def stamp_of(rows, choices=()):
    """The same for the same lines: does the copy on the phone still say what the PC says? rows: (start, end, speaker, text, Reviewed)."""
    mark = hashlib.sha256()
    for a, b, who, text, seen in rows:
        mark.update(f"{float(a):.2f}|{float(b):.2f}|{who or ''}|{' '.join(str(text or '').split())}|{int(bool(seen))}\n".encode("utf-8"))
    for part in sorted(map(str, choices)):   # v2.147: and the same choices on the rolls
        mark.update(part.encode("utf-8"))
    return mark.hexdigest()[:20]


def part(header, size):
    """(first, last) byte asked for by a Range header, None for all of it. iPhones ask for sound in parts. ValueError: outside it."""
    text = str(header or "").strip()
    if not text.startswith("bytes=") or "," in text:
        return None
    a, dash, b = text[6:].partition("-")
    if not dash or not (a or b) or not (a + b).isdigit():
        return None
    first, last = (int(a), min(int(b), size - 1) if b else size - 1) if a else (max(0, size - int(b)), size - 1)
    if first > last or first >= size:
        raise ValueError("outside the file")
    return first, last
