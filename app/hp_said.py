"""v2.78 (N56): hit points said aloud ("I'm on 12 HP", "down to 3 hit points", "I'm at full"), one line per
character. Qt-free. Only read and listed: nothing is changed, and healing estimates are not adjusted yet."""
import re

from .roll_finder import number

_NUMW = r"(\d{1,3}|[a-z]+(?:[- ][a-z]+)?)"
_HP = r"(?:hp|h\.p\.|hit points?|health)"
_READ = [
    re.compile(r"\b(?:i'?m|i am|i'm now|i'm still|we're|you're|he's|she's)\s+(?:on|at|down to|up to|back (?:up )?to)\s+" + _NUMW + r"\s*" + _HP + r"?\b", re.I),
    re.compile(r"\b(?:i(?:'ve| have) got|i(?:'ve| have)|i got)\s+" + _NUMW + r"\s+" + _HP + r"\b", re.I),
    re.compile(r"\b(?:down to|up to|back to|left with|on)\s+" + _NUMW + r"\s+" + _HP + r"\b", re.I),
    re.compile(r"\b" + _NUMW + r"\s+" + _HP + r"\s+(?:left|remaining)\b", re.I),
]
_FULL = re.compile(r"\b(?:i'?m|i am|back)\s+(?:at|on|to)\s+full(?:\s+" + _HP + r")?\b|\bfull health\b", re.I)


def hp_in(text):
    """The hit points said in a line: a number, "full", or None. Only with an HP word, or "I'm on/at N"."""
    text = str(text or "")
    if re.search(r"\b(?:it|they|that|the \w+)\s+(?:had|has|is on|was on)\b", text, re.I):
        return None   # an enemy's hit points ("It had 10 health left"): not a character's
    if re.search(r"\bheal(?:s|ed|ing)?\s+(?:me|you|him|her|them)\b", text, re.I):
        return None   # asking for healing, not saying where they are
    if re.search(r"\b(?:had|was|were)\s+(?:(?:at|on)\s+)?full\b", text, re.I):
        return None   # v2.81.2: "I had full health, but now I don't": not where they are now
    if _FULL.search(text):
        return "full"
    was = re.search(r"\b(?:i|you|we) had\b", text, re.I)   # v2.83: "I had two HP left, so I'm on nine": nine
    for i, rx in enumerate(_READ[:1] if was else _READ):
        m = rx.search(text)
        if not m:
            continue
        if i == 0 and not re.search(_HP, text if was else text[m.start():m.end() + 12], re.I):
            continue   # "I'm on 12" alone is too often something else
        n = number(m.group(1))
        if n is not None and 0 <= n <= 300:
            return n
    return None


def hp_readings(segments, who):
    """{character: [(start, hp, text)]} in time order. who: speaker id -> character name ('' to skip the line,
    e.g. the DM)."""
    out = {}
    for s in sorted(segments or (), key=lambda s: float(s.get("start") or 0)):
        hp = hp_in(s.get("text"))
        name = who(s.get("speaker_id") or "") if hp is not None else ""
        if hp is not None and name:
            out.setdefault(name, []).append((float(s.get("start") or 0), hp, " ".join(str(s.get("text") or "").split())))
    return out


def hp_lines(readings, clock):
    """One line per character: '- **Mira**: 24 at 0:41:00 → 9 at 0:55:10 → full at 1:30:02'."""
    return [f"- **{who}**: " + " → ".join(f"{hp} at {clock(t)}" for t, hp, _x in rows)
            for who, rows in sorted(readings.items(), key=lambda kv: kv[0].casefold())]
