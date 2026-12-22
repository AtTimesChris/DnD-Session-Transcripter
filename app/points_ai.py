"""v2.83: a small language model on this PC writes the session's points (optional, off until you start one yourself).

It talks to a model program already running here (LM Studio http://localhost:1234/v1, Ollama http://localhost:11434/v1).
Only an address on this PC is accepted: the transcript never leaves it. The session goes in pieces, one at a time with a
rest between them, and each answer is read by points_text and checked against the transcript (doubts). The rule books you
imported give the meaning of spells and creatures named in a piece; the campaign's own adventure book is left out, so the
model cannot write what the party has not found out yet."""
import json
import re
import threading
import time
import urllib.request
from urllib.parse import urlparse

from PySide6.QtCore import QObject, Signal

from .points_text import chunks, instructions, parse_points, transcript_text

ADDRESSES = (("LM Studio", "http://localhost:1234/v1"), ("Ollama", "http://localhost:11434/v1"))
REST = 2.0   # seconds between pieces: the graphics card is not kept at full load without a break


def is_local(url):
    try:
        u = urlparse(str(url))
        return u.scheme == "http" and (u.hostname or "").casefold() in ("localhost", "127.0.0.1", "::1")
    except ValueError:
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _call(url, payload=None, timeout=10.0, key=""):
    if not is_local(url):
        raise ValueError("Only a model on this PC can be used (an address that starts with http://localhost).")
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())   # never through a proxy or on to another address
    with opener.open(request, timeout=timeout) as answer:
        return json.loads(answer.read().decode("utf-8", "replace"))


def models(url, timeout=3.0):
    """The names of the models the program offers; [] when nothing answers there."""
    try:
        return [str(m.get("id")) for m in _call(url.rstrip("/") + "/models", timeout=timeout).get("data") or []
                if m.get("id") and "embed" not in str(m["id"]).casefold()]
    except Exception:
        return []


def find_local():
    """[(program, address, [models])] of the model programs running on this PC."""
    return [(name, url, found) for name, url in ADDRESSES for found in [models(url)] if found]


def ask(url, model, text, timeout=300.0, most=1500, key=""):
    answer = _call(url.rstrip("/") + "/chat/completions", {"model": model, "temperature": 0.1, "max_tokens": most, "stream": False,
                                                          "messages": [{"role": "user", "content": text}]}, timeout, key)
    body = str(((answer.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    return re.sub(r"<think>.*?(?:</think>|$)", "", body, flags=re.S)   # a thinking model's own notes


def book_entries(books):
    """{name folded: (name, its first words)} from the headings of the books (Markdown), the first book winning."""
    out = {}
    for book in books:
        for m in re.finditer(r"(?m)^#{2,6}[ \t]+([^\n#]{3,50}?)[ \t]*$", book or ""):
            name = m.group(1).strip(" *")
            if name.casefold() in out:
                continue
            body = " ".join(re.sub(r"[*_|#>\[\]]+", " ", book[m.end():m.end() + 900]).split())
            if len(body) >= 40:
                out[name.casefold()] = (name, body)
    return out


def glossary(entries, text, names=(), most=8, letters=260):
    """"- Name: the first words of its entry" for what the rule books have and `text` names: campaign names (spells, items)
    and capitalised phrases of two words or more. A single capitalised word is only looked up when it is a campaign name:
    "Light" or "Command" at the start of a sentence is rarely the spell."""
    wanted = [" ".join(p.split()) for p in re.findall(r"\b[A-Z][a-z']+(?:\s+(?:(?:of|the|and|with|without)\s+)?[A-Z][a-z']+){1,3}", text)]
    wanted = [n for n in names if re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", text, re.I)] + wanted
    out = {}
    for phrase in wanted:
        hit = entries.get(phrase.casefold())
        if hit and phrase.casefold() not in out:
            out[phrase.casefold()] = f"- {hit[0]}: {(hit[1][:letters] + ' ').rsplit(' ', 1)[0]}"
        if len(out) >= most:
            break
    return "\n".join(out.values())


class PointsWorker(QObject):
    """Asks for the points piece by piece. finished: {"points": [...], "bad": [...], "pieces", "failed", "seconds", "stopped"}."""
    progress = Signal(int, int, str)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, url, model, rows, people=(), names=(), books=(), terms=(), rest=REST, asker=ask, characters=9000):
        """rows: points_text.packed(); names: campaign names to spell right; terms: spells and items to explain from `books`."""
        super().__init__()
        self.url, self.model, self.rows, self.people, self.names = url, model, list(rows), list(people), list(names)
        self.books, self.terms = list(books), list(terms)
        self.rest, self.asker, self.characters = rest, asker, characters
        self._stop, self._drop = threading.Event(), threading.Event()

    def stop(self):
        """Ends after the part it is on."""
        self._stop.set()

    def abandon(self):
        """Ends now: nobody wants the answer any more."""
        self._stop.set(); self._drop.set()

    def run(self):
        began, points, bad, failures = time.time(), [], [], []
        try:
            pieces = chunks(self.rows, self.characters, overlap=3)
            people = [p.split(" (")[0] for p in self.people]
            entries = book_entries(self.books)
            done = -1.0
            from .local_model import unless
            for i, piece in enumerate(pieces):
                if self._stop.is_set():
                    break
                self.progress.emit(i, len(pieces), f"Reading part {i + 1} of {len(pieces)}… {len(points)} points so far")
                text = transcript_text(piece)
                names = [n for n in self.names if re.search(r"(?<!\w)" + re.escape(n.split(" ")[0]) + r"(?!\w)", text, re.I)]
                prompt = instructions(self.people, names[:40], knowledge=glossary(entries, text, self.terms)) + "\n\nTRANSCRIPT\n" + text
                try:
                    found, unread = parse_points(unless(self._drop, lambda: self.asker(self.url, self.model, prompt)), people=people)
                except Exception as e:
                    failures.append(str(e))
                    if len(failures) >= 2 and not points:
                        raise
                    continue
                first, last = piece[0][0] - 2, piece[-1][0] + 15
                for p in found:   # a time from outside the piece is made up; one from the overlap was already done
                    if not first <= p["start"] <= last:
                        bad.append(p["text"])
                    elif p["start"] > done:
                        points.append(p)
                bad += unread
                done = piece[-1][0]
                if i + 1 < len(pieces):
                    self._stop.wait(self.rest)
            self.finished.emit({"points": points, "bad": bad, "pieces": len(pieces), "failed": failures, "stopped": self._stop.is_set(),
                                "seconds": round(time.time() - began)})
        except Exception as e:
            self.failed.emit(str(e))
