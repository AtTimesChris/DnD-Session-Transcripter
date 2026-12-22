"""v2.84 (N127): conditions the DM says out loud (prone, frightened, poisoned…): when one starts and when it is said to be
over. Listed only: it changes no roll. Only the DM's own statements count ("you're frightened", "she is blinded"), not
a player's remark or a question. Qt-free; tested in tests/test_v284_reviewing.py."""
import re

CONDITIONS = ("prone", "poisoned", "frightened", "restrained", "grappled", "stunned", "paralysed", "paralyzed", "blinded",
              "deafened", "charmed", "incapacitated", "petrified", "unconscious")
_C = "(?P<c>" + "|".join(CONDITIONS) + ")"
_FILL = r"(?:(?:now|all|also|effectively|both|just|then|currently)\s+)*"
_ON = re.compile(r"\b(?P<who>[A-Za-z][\w'’-]*?)(?:['’]re|['’]s| are| is| becomes?| gets?| falls?)\s+" + _FILL + _C + r"\b", re.I)
_OFF = re.compile(r"\b(?:not|no longer|isn['’]t|aren['’]t)\s+(?:\w+\s+)?" + _C + r"\b|\b" + _C.replace("?P<c>", "?P<d>")
                  + r"\s+(?:condition\s+)?(?:any ?more|ends|is over)\b", re.I)
_NOT_SAID = re.compile(r"\b(?:if|when|unless|would|could|might|otherwise|or else|can['’]t be|cannot be)\b[^.!?]*$", re.I)
_PRONOUN = {"you", "he", "she", "it", "they", "that", "this", "who", "so", "and", "there", "what", "everyone", "guys", "two"}


def conditions_said(segments, dm=(), names=(), apart=120.0):
    """[{"start", "condition", "on": True / False, "who": a name said or "", "text"}] in time order. The same condition
    said again within `apart` seconds is one entry. names: the party's names, so another word before "is" is not one."""
    known = {str(n).split()[0].casefold(): n for n in names if str(n or "").strip()}
    out = []
    for s in segments or ():
        text = str(s.get("text") or "")
        if s.get("speaker_id") not in dm or not text:
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            m = _OFF.search(sentence)
            on = m is None
            m = m or _ON.search(sentence)
            if not m or sentence.rstrip().endswith("?") or _NOT_SAID.search(sentence[:m.start()]):
                continue
            g = m.groupdict()
            what = (g.get("c") or g.get("d")).lower().replace("paralyzed", "paralysed")
            said = str(g.get("who") or "").casefold()
            who = known.get(said, "")
            if on and not who and said not in _PRONOUN:
                continue
            t = float(s.get("start") or 0)
            if any(x["condition"] == what and x["on"] == on and x["who"] == who and t - x["last"] <= apart for x in out):
                next(x for x in reversed(out) if x["condition"] == what and x["on"] == on and x["who"] == who)["last"] = t
                continue
            out.append({"start": t, "last": t, "condition": what, "on": on, "who": who, "text": text})
    return out


def condition_lines(found, clock):
    """One line each, for the Fights page and the session note."""
    return [f"{clock(x['start'])} {x['who'] + ' ' if x['who'] else ''}{x['condition']}{'' if x['on'] else ': over'}"
            + f" (“{' '.join(x['text'].split())[:90]}”)" for x in found]
