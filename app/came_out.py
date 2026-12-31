"""v2.156: what should have come out of something you did, and what did, side by side in the log, so that tools/check_testing.py can compare the two and
say pass or fail (a line that something ran only shows that it was used). One line each:
    Came out | Merge lines | lines: should 11, is 11 | words: should 80, is 80 | same: should 3fa1c2d4, is 3fa1c2d4
Only whole numbers and fingerprints (eight signs worked out from the text; anything that is no number is made into one here): never words or names.
"is" is read back from where it ended up (the list on screen, the database, the file), not from what was about to be written. Qt-free; never stops the program."""
import hashlib
import logging
from functools import lru_cache

MARK = "Came out"
NEAR = 0.02   # seconds: a time is shown to the thousandth and read back from that


def fingerprint(thing):
    return hashlib.blake2b(str(thing).encode("utf-8", "replace"), digest_size=4).hexdigest()


def _short(value):
    return str(int(value)) if isinstance(value, (int, bool)) else fingerprint(value)


def say(what, **pairs):
    """pairs: name=(what it should be, what it is). -> True when all are the same; None when it could not be worked out."""
    try:
        pairs = {k.replace("_", " "): (_short(a), _short(b)) for k, (a, b) in pairs.items()}
        same = all(a == b for a, b in pairs.values())
        logging.getLogger("localsessionkeeper").log(logging.INFO if same else logging.WARNING, "%s",
                                                    " | ".join([MARK, what] + [f"{k}: should {a}, is {b}" for k, (a, b) in pairs.items()]))
        return same
    except Exception:
        return None


# ---- lines of a transcript ----
@lru_cache(maxsize=30000)   # the same thousands of lines are compared again after every command
def _said(text):
    parts = text.split(); return " ".join(parts), len(parts)


def words(text):
    return _said(str(text or ""))[0]


def _of(lines):
    lines = list(lines)
    return {"lines": len(lines), "reviewed": sum(bool(s.get("speaker_confirmed")) for s in lines), "words": sum(_said(str(s.get("text") or ""))[1] for s in lines),
            "same": fingerprint(sorted((str(s.get("_edit_id") or ""), s.get("speaker_id") or "", words(s.get("text")), bool(s.get("speaker_confirmed")),
                                        bool(s.get("confirmed_voice_sample"))) for s in lines))}


def lines(what, should, now, **more):
    """The lines as they should be beside the lines as they are: how many, Reviewed, words, a fingerprint of who said what, and how many have other times."""
    try:
        should, now = list(should), list(now); a, b = _of(should), _of(now); at = {s.get("_edit_id"): s for s in now}
        times = sum(1 for s in should if (n := at.get(s.get("_edit_id"))) and any(abs(float(s.get(k) or 0) - float(n.get(k) or 0)) > NEAR for k in ("start", "end")))
        return say(what, **{k: (a[k], b[k]) for k in a}, other_times=(0, times), **more)
    except Exception:
        return None


def merged(before, keep, gone, text, end):
    """The lines after `gone` was joined to `keep`: everything else as it was."""
    return [dict(s, text=text, end=end) if s.get("_edit_id") == keep else s for s in before if s.get("_edit_id") != gone]


def split(what, before, plan, now):
    """plan: [(line, [(name, words)], [speaker or None])], as the editor splits. The other lines are untouched, and no word is lost."""
    try:
        parts = {e: (p, who) for e, p, who in plan}; others = [s for s in before if s.get("_edit_id") not in parts]; known = {s.get("_edit_id") for s in others}
        count = lambda text: len(words(text).split())
        reviewed = sum(bool(who is not None or i == 0 and s.get("speaker_confirmed")) for s in before if s.get("_edit_id") in parts for i, who in enumerate(parts[s["_edit_id"]][1]))
        a, b, there = _of(others), _of(now), _of([s for s in now if s.get("_edit_id") in known])
        return say(what, lines=(a["lines"] + sum(len(p) for p, _w in parts.values()), b["lines"]), words=(a["words"] + sum(count(t) for p, _w in parts.values() for _n, t in p), b["words"]),
                   reviewed=(a["reviewed"] + reviewed, b["reviewed"]), the_others=(a["same"], there["same"]))
    except Exception:
        return None


def reviewed_kept(what, reviewed, now, **more):
    """Every Reviewed line (its words, speaker and times) is in the saved lines, Reviewed. By what it says: a new version may give it another id."""
    try:
        key = lambda s: (s.get("speaker_id") or "", words(s.get("text")), round(float(s.get("start") or 0), 2), round(float(s.get("end") or 0), 2))
        want = [key(s) for s in reviewed]; have = [key(s) for s in now if s.get("speaker_confirmed")]; found = 0
        for k in want:
            if k in have:
                have.remove(k); found += 1
        return say(what, reviewed=(len(want), found), **more)
    except Exception:
        return None


# ---- choices in the roll finder ----
def choices(what, want, now, **more):
    """want: {(row, field): value, "" when it should be gone}; now: the choices as saved."""
    try:
        return say(what, choices=(len(want), sum(str(now.get(k) or "") == str(v or "") for k, v in want.items())), **more)
    except Exception:
        return None


# ---- work sent from the phone ----
class PhoneWork:
    """What the changes that were carried out should have left behind, change after change: the last one on a line counts."""

    def __init__(self):
        self.want, self.ticks = {}, {}

    def done(self, name, args, new_id="", left=()):
        try:
            i = str(args.get("id") or "")
            if name == "line":
                w = self.want.get(i) or {}; text = args.get("text")
                if text is not None and ("|" in str(text) or "{" in str(text)):   # split: what became of it is said there
                    self.want.pop(i, None); return
                w.update({k: v for k, v in (("text", words(text) if text is not None else None), ("speaker_id", args.get("speaker")), ("speaker_confirmed", args.get("reviewed"))) if v is not None})
                self.want[i] = w
            elif name == "line_right":   # approved: whatever was ticked before it counts no more
                (self.want.get(i) or {}).pop("speaker_confirmed", None)
            elif name in ("delete", "merge"):
                self.want[i] = None
                if name == "merge":   # the line above holds more now; which one that is, is not always sent along
                    self.want = {k: v for k, v in self.want.items() if v is None}
            elif name == "new_line" and new_id:
                self.want[new_id] = {"text": words(args.get("text")), **({"speaker_id": args["speaker"]} if args.get("speaker") else {})}
                if "|" in str(args.get("text")) or "{" in str(args.get("text")):
                    self.want.pop(new_id)
            elif name == "many":
                for i in (str(i) for ids in args.get("was", {}).values() for i in ids if i not in left):
                    w = self.want.get(i) or {}
                    w.update({k: v for k, v in (("speaker_id", args.get("speaker")), ("speaker_confirmed", args.get("reviewed"))) if v is not None}); self.want[i] = w
        except Exception:   # the work itself is done: only this change is left out of the comparison
            pass

    def say(self, what, saved, **more):
        """saved: the lines read from the database after it."""
        try:
            at = {str(s.get("_edit_id")): s for s in saved}

            def right(i, w):
                s = at.get(i)
                if w is None or s is None:
                    return w is None and s is None
                return all((words(s.get(k)) if k == "text" else bool(s.get(k)) if k == "speaker_confirmed" else s.get(k) or "") == v for k, v in w.items())
            return say(what, lines=(len(self.want), sum(right(i, w) for i, w in self.want.items())), **more)
        except Exception:
            return None
