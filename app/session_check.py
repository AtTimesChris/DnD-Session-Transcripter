"""v2.96: "Check this session": the way through a session in the order that saves most, with how much is left in each step. Qt-free.

Not every line has to be read. After Match voices a quarter of the lines holds most of the wrong speakers; of the lines where another reading fits
better only some change a name, a number or a game word; and notes and stats rest on the rolls and points, not on every "yeah". So each step only
counts what is worth your time, and you may call a step good enough yourself."""

SECONDS = {"voices": 6, "missed": 8, "words": 12, "names": 0, "rolls": 12, "possible": 10, "points": 10}   # about, a piece; lines and text: 300 an hour measured
KEY = "session_check|{}"


def steps(c):
    """c: what the editor counted (None: not known yet): voices_known, voices, missed_known, missed, unread, listened, words, rolls_known, rolls, rolls_all,
    points_known, points, good (step keys you called good enough), reading (Other readings is on now).
    -> [{"key", "title", "text", "left", "button", "state": "done" / "todo" / "start", "minutes", "good"}]"""
    good, out = set(c.get("good") or ()), []

    def step(key, title, known, left, nothing, some, start, button, first):
        state = "start" if not known else "todo" if left else "done"
        text = start if not known else (some.format(n=left) if left else nothing)
        out.append({"key": key, "title": title, "text": text, "left": left if known else None, "button": first if not known else button, "state": state,
                    "minutes": round((left or 0) * SECONDS[key] / 60) if known else 0, "good": key in good})
    step("voices", "1  Who speaks", c.get("voices_known"), c.get("voices") or 0, "Every line has a voice that fits, or is Reviewed.",
         "{n} lines whose voice fits nobody well. Most wrong speakers are among them.", "The voices were not compared yet. It takes about a minute.", "Show them", "Match voices…")
    step("missed", "2  Speech without a line", c.get("missed_known"), c.get("missed") or 0, "Nothing left that was heard and has no line.",
         "{n} short stretches where Whisper heard words and there is no line.", "Not listened for yet. It takes about two minutes.", "Look at them", "Listen…")
    unread, listened = c.get("unread") or 0, c.get("listened") or 0
    rest = f" {unread} lines were not listened to again yet: leave 🔊 Other readings on, or use Transcript → Prepare other readings… in the main window." if unread else ""
    step("words", "3  Words that matter", bool(listened), c.get("words") or 0, "No line left where another reading changes a name, a number or a game word." + rest,
         "{n} lines where another reading fits better and changes a name, a number, a game word, or a line a roll or point rests on." + rest,
         f"Whisper has not listened again yet: {unread} lines, about {max(1, round(unread * 0.35 / 60))} minutes, while you do something else." if unread else
         "Every line's words were corrected already, or there is nothing to listen to.", "Show them", "🔊 Start")
    if not listened and not unread:
        out[-1].update(state="done", button="Show them", left=0)
    out.append({"key": "names", "title": "4  Names", "text": "Misheard names, put right in every line at once.", "left": None, "button": "Correct names…", "state": "done" if "names" in good else "start",
                "minutes": 0, "good": "names" in good})
    step("rolls", "5  Rolls", c.get("rolls_known"), c.get("rolls") or 0, f"All {c.get('rolls_all') or 0} rows of the roll finder are ticked. Look at Possible rolls there too.",
         "{n} of " + str(c.get("rolls_all") or 0) + " rows of the roll finder are not ticked yet. Possible rolls there lists the ones it did not take.",
         "The roll finder was not opened for this version yet.", "Open", "Open")
    step("points", "6  What happened", c.get("points_known"), c.get("points") or 0, "Every point is kept or dismissed.", "{n} suggested points to keep or dismiss.",
         "No points yet: they become your notes.", "Open", "Open")
    return out


def summary(found):
    """One line for the whole session: what is left and about how long, or that it is good enough."""
    left = [s for s in found if s["state"] != "done" and not s["good"]]
    if not left:
        return "This session is good enough: its notes and stats rest on what you checked."
    minutes = sum(s["minutes"] for s in left)
    waits = sum(s["state"] == "start" for s in left)
    text = f"{len(left)} of {len(found)} steps left"
    if minutes:
        text += f", about {minutes} minutes" if minutes < 90 else f", about {minutes / 60:.1f} hours"
        text += " of your time" + (" for what is counted so far" if waits else "")
    return text + ". You need not read every line."
