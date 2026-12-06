"""How much of a session has been checked, and where things happen in it (v2.64, Qt-free).

- union(stretches): overlapping [start, end] stretches joined.
- covered_total(stretches): seconds covered.
- covered_stretch(t, covered, ticked_times, rows_between): the stretch "Checked, no rolls here" marks when you choose it
  at time t: from the last place already checked (a stretch you marked or a row you ticked) to t.
- fight_spans(times, gap): the fights, as stretches of attack / initiative times no more than `gap` seconds apart.
"""


def union(stretches):
    out = []
    for a, b in sorted((float(a), float(b)) for a, b in stretches or [] if b is not None and a is not None and b >= a):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def covered_total(stretches):
    return sum(b - a for a, b in union(stretches))


def covered_stretch(t, covered=(), ticked_times=(), session_start=0.0):
    """-> [start, t]: start is the latest end of a stretch you marked, or the latest ticked row, before t (else the start
    of the session)."""
    t = float(t)
    marks = [float(b) for _a, b in union(covered) if float(b) <= t] + [float(x) for x in ticked_times if float(x) <= t]
    return [max(marks) if marks else float(session_start), t]


def fight_spans(times, gap=120.0, pad=5.0):
    """times: when attacks, the DM's attacks and initiative were said -> [[start, end]] of each fight."""
    out = []
    for t in sorted(float(x) for x in times or []):
        if out and t - out[-1][1] <= gap:
            out[-1][1] = t
        else:
            out.append([t, t])
    return [[a - pad, b + pad] for a, b in out]


__all__ = ["union", "covered_total", "covered_stretch", "fight_spans"]


def parse_time(text):
    """v2.65 (Go to time, Ctrl+G): "1:22:14", "82:14", "1:22:14.5" or "4934" (seconds) -> seconds, else None."""
    parts = str(text or "").strip().split(":")
    try:
        nums = [float(p) for p in parts if p.strip() != ""]
    except ValueError:
        return None
    if not nums or len(nums) != len(parts) or len(nums) > 3 or any(n < 0 for n in nums):
        return None
    total = 0.0
    for n in nums:
        total = total * 60 + n
    return total
