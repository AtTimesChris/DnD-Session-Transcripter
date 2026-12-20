"""v2.83: how likely a line offered in Missed speech belongs in the transcript (Qt-free). It starts from what was measured on
two Reviewed sessions and moves towards what you add and take off. Only counts are kept, never words."""
KEY = "missed_choices"     # in app_metadata: {kind: [added, taken off]}
WEIGHT = 10                # the measured share counts as this many choices of yours
_MEASURED = {"over long sure": 0.55, "over long": 0.35, "over short sure": 0.4, "over short": 0.2, "whisper": 0.67, "whisper little": 0.2}


def kind(h):
    """What sort of line it is: who heard it, how long it is, how sure DiCoW was."""
    from .missed_speech import is_little
    if not h.get("over"):
        return "whisper little" if is_little(h.get("text")) else "whisper"
    return "over " + ("long" if len(str(h.get("text") or "").split()) >= 4 else "short") + (" sure" if (h.get("sure") or -9) >= -0.15 else "")


def chance(h, counts):
    k = kind(h)
    added, off = (counts or {}).get(k) or (0, 0)
    return (_MEASURED[k] * WEIGHT + added) / (WEIGHT + added + off)


def learn(counts, added, off):
    """The counts with these choices in them."""
    out = {k: list(v) for k, v in (counts or {}).items()}
    for n, lines in enumerate((added, off)):
        for h in lines:
            out.setdefault(kind(h), [0, 0])[n] += 1
    return out
