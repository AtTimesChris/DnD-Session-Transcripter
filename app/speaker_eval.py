"""How well does a rule give Reviewed lines the right speaker from diarization turns? (v2.51) Qt-free.

Used to test a change to speaker assignment before making it (DESIGN_NOTES.md): the Reviewed lines are the
answers. A diarization cluster gets a person from the *other* Reviewed lines (leave-one-out: a line never votes for
itself), with the same evidence rules as speaker_recheck (min_evidence_seconds, min_purity). Each rule then picks a
cluster for every Reviewed line, and the line counts as right, wrong, or no answer (the cluster has no person).
Nothing is changed in any transcript.
"""
from .alignment import TurnIndex
from .speaker_recheck import DEFAULTS

BANDS = (("under 1.5 s", 0.0, 1.5), ("1.5-4 s", 1.5, 4.0), ("4 s and over", 4.0, float("inf")))
WIDEN = 0.25


def _band(seconds):
    return next(name for name, lo, hi in BANDS if lo <= seconds < hi)


def rule_overlap(seg, index):
    """Today's rule (alignment.assign_speakers): the cluster with the most overlap."""
    totals = index.overlaps(float(seg["start"]), float(seg["end"]))
    return max(totals, key=totals.get) if totals else None


def rule_words(seg, index):
    """The cluster most of the line's words fall in (word midpoints); the overlap rule without word timings."""
    votes = {}
    for w in seg.get("words") or []:
        try:
            mid = (float(w["start"]) + float(w["end"])) / 2
        except (KeyError, TypeError, ValueError):
            continue
        hit = next((t["speaker_id"] for t in index.nearby(mid, mid) if t["start"] <= mid <= t["end"]), None)
        if hit is not None:
            votes[hit] = votes.get(hit, 0) + 1
    return max(votes, key=lambda k: (votes[k], k)) if votes else rule_overlap(seg, index)


def rule_widened(seg, index):
    """The overlap rule, with lines under 1.5 s widened by WIDEN seconds each side."""
    a, b = float(seg["start"]), float(seg["end"])
    if b - a < 1.5:
        a, b = a - WIDEN, b + WIDEN
    totals = index.overlaps(a, b)
    return max(totals, key=totals.get) if totals else None


RULES = {"overlap (today)": rule_overlap, "word vote": rule_words, "widened short lines": rule_widened}


def score(reviewed, turns, rules=None, settings=None):
    """reviewed: Reviewed segments (start, end, speaker_id = the right person, words). turns: diarization turns
    (start, end, speaker_id = cluster). -> {rule: {band: {"right", "wrong", "none"}}}."""
    cfg = dict(DEFAULTS, **(settings or {}))
    index = TurnIndex(turns)
    lines = [s for s in reviewed if s.get("speaker_id")]
    contrib = [index.overlaps(float(s["start"]), float(s["end"])) for s in lines]
    totals = {}
    for s, c in zip(lines, contrib):
        for cluster, sec in c.items():
            totals.setdefault(cluster, {}).setdefault(s["speaker_id"], 0.0)
            totals[cluster][s["speaker_id"]] += sec

    def person(cluster, own_person, own):
        votes = dict(totals.get(cluster, {}))
        if own_person in votes:
            votes[own_person] -= own.get(cluster, 0.0)   # leave this line out
        total = sum(v for v in votes.values() if v > 0)
        if total < cfg["min_evidence_seconds"]:
            return None
        best = max(votes, key=votes.get)
        return best if votes[best] / total >= cfg["min_purity"] else None

    out = {}
    for name, rule in (rules or RULES).items():
        table = {band: {"right": 0, "wrong": 0, "none": 0} for band, _lo, _hi in BANDS}
        for s, own in zip(lines, contrib):
            cluster = rule(s, index)
            who = person(cluster, s["speaker_id"], own) if cluster is not None else None
            cell = table[_band(float(s["end"]) - float(s["start"]))]
            cell["none" if who is None else ("right" if who == s["speaker_id"] else "wrong")] += 1
        out[name] = table
    return out


def format_table(result):
    rows = []
    for name, table in result.items():
        for band, c in table.items():
            n = sum(c.values())
            rows.append(f"{name:22s} {band:13s} {n:5d} lines  right {c['right']:5d} ({100 * c['right'] / max(1, n):5.1f}%)"
                        f"  wrong {c['wrong']:4d}  no answer {c['none']:4d}")
    return "\n".join(rows)
