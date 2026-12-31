"""v2.84: several choices made in one go in the roll finder (a change to the selected rows, a tick, a roll edited) are one
step for Ctrl+Z, and rows you already answered are left out of a change to several rows. Qt-free; tested in
tests/test_v284_reviewing.py.

A step is the difference between your choices before and after: {(row key, field): (before, after)}. Undoing puts back
the earlier value (which may be an earlier choice of yours, not only the finder's own guess), and only where the choice
is still what the step made it, so a later change is never lost."""

import json

from .whose import whose

LINE_FIELDS = ("result_line", "target_line", "intent", "leap_line")   # their value is the id of a line


def choices_after_merge(overrides, gone, kept, gone_text, kept_text, joined):
    """v2.155: Merge previous: the choices of the line that goes, for the line it is joined to. overrides: {(row key, field): value}; gone, kept: the
    line ids. -> [(key, its new key, field, value, its new value)], or None when it cannot be told which roll is which: the line kept has a number or choices
    of its own, the numbers read otherwise in the joined words, or (v2.159) it is a choice on an ask without a number and the line kept asks for a roll too."""
    from .roll_finder import detect_check, read_results
    said = lambda text: [(r.get("kind"), r.get("die"), r.get("bonus"), r.get("total"), r.get("nat")) for r in read_results(text or "")]
    old, new = f"line:{gone}|", f"line:{kept}|"
    if not any(old in k or old in str(v) for (k, _f), v in overrides.items()):
        return []
    if any(new in k for k, _f in overrides) or said(kept_text) or said(joined) != said(gone_text):
        return None
    if any(f"{old}ask" in k for k, _f in overrides) and (detect_check(kept_text or "") or detect_check(joined or "") != detect_check(gone_text or "")):
        return None
    out = []
    for (key, field), value in overrides.items():
        if old in key:
            out.append((key, key.replace(old, new), field, value, str(value).replace(old, new)))
        elif old in str(value) and field != "added":
            out.append((key, key, field, value, str(value).replace(old, new)))
    return out


def pointers_after_merge(overrides, gone, kept):
    """v2.159: Merge previous: the choices that name the line that goes (Result line, Target line, What for, the line that set off another attack, the lines
    of a roll you added): the words are in the line it is joined to now. Always sure. -> as choices_after_merge."""
    out = []
    for (key, field), value in overrides.items():
        new = value
        if field in LINE_FIELDS and value == gone:
            new = kept
        elif field == "added" and gone in str(value):
            try:
                a = json.loads(value)
                a.update({"edit_id": kept} if a.get("edit_id") == gone else {}, **({"lines": {k: kept if v == gone else v for k, v in a["lines"].items()}} if a.get("lines") else {}))
                new = json.dumps(a) if a != json.loads(value) else value
            except (ValueError, AttributeError, TypeError):
                continue
        if new != value:
            out.append((key, key, field, value, new))
    return out


class ChoiceSteps:
    def __init__(self):
        self.steps = []   # [(label, when, {(key, field): (value before, value after, its time before)})], oldest first

    def add(self, label, before, after, when, times_before=None, times_after=None):
        """Keep what changed between two copies of the choices. when: the time of the step, written as the database
        writes times (they are compared as text). A choice written again with the same value is kept too, for its time.
        -> the number of choices whose value changed."""
        t0, t1 = times_before or {}, times_after or {}
        changed = {k: (before.get(k) or "", after.get(k) or "", t0.get(k) or "") for k in set(before) | set(after)
                   if (before.get(k) or "") != (after.get(k) or "") or t0.get(k) != t1.get(k)}
        n = sum(1 for was, made, _t in changed.values() if was != made)
        if n:
            self.steps.append((label, str(when or ""), changed))
        return n

    def newest(self, now, times):
        """(label, [(key, field, value to put back, its time)], how many values change) when the last thing you did was a
        step, else None (a single choice made after it is undone first). now: the choices; times: when each was made."""
        while self.steps:
            label, when, changed = self.steps[-1]
            back = [(k, f, was, t) for (k, f), (was, made, t) in changed.items() if (now.get((k, f)) or "") == made]
            n = sum(1 for k, f, was, _t in back if was != (now.get((k, f)) or ""))
            if not n:
                self.steps.pop(); continue
            if any(str(t or "") > when for k, t in (times or {}).items() if now.get(k) not in (None, "")):
                return None
            return label, back, n
        return None

    def drop(self):
        if self.steps:
            self.steps.pop()


def leave_answered(items):
    """items: [(anything, answered)]. A row you ticked or already gave this choice is left as it is, unless every row
    selected is one of those: then they were selected on purpose. -> (to change, how many left alone)."""
    items = list(items)
    fresh = [x for x, answered in items if not answered]
    return (fresh, len(items) - len(fresh)) if fresh else ([x for x, _a in items], 0)


def certain_new_place(results, event_line, events_on_line):
    """The line whose "ask with no number" row this roll was, when that is certain: the ask now has exactly one number and
    it is the only ask on its line. Your choices on the ask (who, what for, pass or fail) are then this number's. Anything
    less certain (another count of numbers, a line that is no roll now) is left for you in Your changes. -> line or None"""
    if len(results) != 1 or not results[0] or not event_line or events_on_line.get(event_line) != 1:
        return None
    return event_line


def news(before, after):
    """What is new in the saved rows since the last search: {"new": [keys], "changed": {key: what it was}, "gone": n}.
    None when they cannot be compared (no rows then, or saved under other keys)."""
    old, now = {r.get("key"): r for r in before or ()}, {r.get("key"): r for r in after or ()}
    if not old or len(set(old) & set(now)) * 2 < len(old):
        return None

    def number(r):
        return next((r[k] for k in ("damage", "amount", "total") if r.get(k) is not None), None)

    changed = {}
    for k, r in now.items():
        if k not in old:
            continue
        o, was = old[k], []
        if number(o) != number(r):
            was.append(f"number {number(o) if number(o) is not None else 'none'}")
        if whose(o) != whose(r):
            was.append(f"Who {whose(o) or 'not set'}")
        if (o.get("check") or "") != (r.get("check") or ""):
            was.append(f"Asked for {o.get('check') or 'not known'}")
        if (o.get("outcome") or "") != (r.get("outcome") or ""):
            was.append("Pass / fail " + ({"pass": "pass", "fail": "fail"}.get(o.get("outcome"), o.get("outcome")) or "not known"))
        if was:
            changed[k] = ", ".join(was)
    return {"new": [k for k in now if k not in old], "changed": changed, "gone": sum(1 for k in old if k not in now)}
