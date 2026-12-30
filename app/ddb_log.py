"""v2.88: the game log of a D&D Beyond campaign as a reference beside the rolls of a session. Qt-free.

The table mostly uses real dice and rolls in the app now and then, sometimes only to try something. So a roll of the log is never
counted by itself: it is offered in Possible rolls when its number was also said in the recording at that time, and otherwise only listed.

The log has clock times, a recording does not (the file's own times change when it is copied). place() finds where the session starts by
its numbers: at the right start many totals of the log are said within seconds of being rolled; at a wrong one only a few are, by chance.

D&D Beyond has no public interface for this: the address is the one its own site uses, read only on your click with your own
connection (ddb_auth), a page at a time, and it may stop working when they change their site."""
import base64
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from bisect import bisect_left, bisect_right
from collections import Counter

LOG_URL = "https://game-log-rest-live.dndbeyond.com/v1/getmessages?gameId={game}&userId={user}"
ROLLED = "dice/roll/fulfilled"
PAGES, PAUSE, RENEW = 300, 0.7, 200.0   # most pages in one go, seconds between them, seconds a token is used


# ---------- reading ---------------------------------------------------------------------------

def user_id_of(token):
    """The number of the account a token belongs to: it is in the token itself."""
    try:
        middle = str(token).split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(middle + "=" * (-len(middle) % 4)))
        value = next(v for k, v in claims.items() if str(k).lower().endswith("nameidentifier") or k == "sub")
        return str(int(str(value)))
    except Exception:
        raise RuntimeError("The answer of D&D Beyond does not say which account this is, so the log cannot be asked for.") from None


def _get(url, token):
    from .ddb_import import USER_AGENT
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json", "Authorization": f"Bearer {token}",
                                                   "Origin": "https://www.dndbeyond.com", "Referer": "https://www.dndbeyond.com/"})
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.loads(response.read(20_000_000).decode("utf-8", "replace"))


def _next_key(body):
    key = body.get("lastKey")
    if isinstance(key, dict):
        key = key.get("dateTime_eventType_userId")
    return str(key) if key else ""


def fetch(campaign_id, get_token, known=(), get=_get, wait=time.sleep, clock=time.monotonic, pages=PAGES, step=lambda text: None):
    """The log's rolls, newest first, until it ends or a whole page is known already (known: ids of rolls kept before).
    -> {"rolls", "messages", "pages", "ended": "end" / "known" / "limit"}"""
    known, seen, rolls, messages, last, ended = set(known), set(), [], 0, "", "limit"
    token, since = get_token(), clock()
    if not token:
        raise RuntimeError("No D&D Beyond account is connected.")
    base = LOG_URL.format(game=int(campaign_id), user=user_id_of(token))
    n = 0
    for n in range(1, pages + 1):
        step(f"page {n}, {len(rolls)} rolls so far")
        if clock() - since > RENEW:
            token, since = get_token(), clock()
        try:
            body = get(base + ("&lastEvaluatedKey=" + urllib.parse.quote(last, safe="") if last else ""), token)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise RuntimeError(f"D&D Beyond refused the game log (HTTP {exc.code}): the connection has expired, or this account is not in that campaign.") from exc
            raise RuntimeError(f"D&D Beyond answered HTTP {exc.code} for the game log.") from exc
        page = body.get("data") if isinstance(body, dict) else None
        if not isinstance(page, list):
            raise RuntimeError("D&D Beyond answered in a form this version does not know.")
        fresh = [m for m in page if isinstance(m, dict) and str(m.get("id")) not in seen]
        seen |= {str(m.get("id")) for m in fresh}; messages += len(fresh)
        got = [r for m in fresh for r in rolls_of(m)]
        rolls += got
        after = _next_key(body)
        if not fresh or not after or after == last:
            ended = "end"; break
        if got and all(r["id"] in known for r in got):
            ended = "known"; break
        last = after
        wait(PAUSE)
    return {"rolls": rolls, "messages": messages, "pages": n, "ended": ended}


def _epoch(value):
    """The log's time (milliseconds, seconds or ISO text; UTC) as seconds, or None."""
    text = str(value or "").strip()
    try:
        n = float(text)
        return n / 1000 if n > 1e11 else n
    except ValueError:
        from datetime import datetime, timezone
        try:
            t = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
        except ValueError:
            return None


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def rolls_of(message):
    """The rolls in one message: [{"id", "at", "user", "character", "name", "action", "type", "kind", "dice", "values", "natural", "modifier",
    "total"}]. A message that is no finished roll gives none."""
    if not isinstance(message, dict) or message.get("eventType") != ROLLED:
        return []
    data = message.get("data") if isinstance(message.get("data"), dict) else {}
    context = data.get("context") if isinstance(data.get("context"), dict) else {}
    at, out = _epoch(message.get("dateTime")), []
    for n, roll in enumerate(data.get("rolls") or []):
        if at is None or not isinstance(roll, dict):
            continue
        notation = roll.get("diceNotation") if isinstance(roll.get("diceNotation"), dict) else {}
        result = roll.get("result") if isinstance(roll.get("result"), dict) else {}
        total = _int(result.get("total"))
        if total is None:
            continue
        sets = [s for s in notation.get("set") or [] if isinstance(s, dict)]
        dice = "+".join(f"{s.get('count') or len(s.get('dice') or []) or 1}{s.get('dieType') or 'd?'}" for s in sets)
        modifier = _int(notation.get("constant", result.get("constant"))) or 0
        values = [v for v in map(_int, result.get("values") or []) if v is not None]
        natural = None
        if sets and all(s.get("dieType") == "d20" for s in sets):   # the die that counted: what is left without the modifier
            natural = total - modifier if total - modifier in values else (values[0] if len(values) == 1 else None)
        out.append({"id": f"{data.get('rollId') or message.get('id')}|{n}", "at": at, "user": str(message.get("userId") or ""),
                    "character": str(context.get("entityId") or message.get("entityId") or ""), "name": str(context.get("name") or "").strip(),
                    "action": str(data.get("action") or "").strip(), "type": str(roll.get("rollType") or "").strip().lower(),
                    "kind": str(roll.get("rollKind") or "").strip().lower(), "dice": dice + (f"{modifier:+d}" if modifier else ""), "values": values,
                    "natural": natural, "modifier": modifier, "total": total})
    return out


def label_of(roll, labels=()):
    """What the roll is in the program's own words, or "". labels: the types Add roll offers."""
    kind, action = roll.get("type") or "", (roll.get("action") or "").casefold()
    if kind in ("to hit", "to-hit", "tohit", "attack"):
        return "Attack roll"
    if kind in ("heal", "healing"):
        return "Healing"
    if action == "initiative":
        return "Initiative"
    if kind in ("save", "saving throw") or kind == "check":
        words = set(re.findall(r"[a-z]+", action))
        ability = {"strength": "str", "dexterity": "dex", "constitution": "con", "intelligence": "int", "wisdom": "wis", "charisma": "cha"}
        words |= {ability[w] for w in words if w in ability}
        if "death" in words:
            return "Death save"
        for label in labels:
            low = label.casefold(); have = set(re.findall(r"[a-z]+", low))
            have |= {ability[w] for w in have if w in ability}
            if ("sav" in low) == (kind != "check") and (have - {"save", "saving", "throw", "check"}) and (have - {"save", "saving", "throw", "check"} - set(ability)) <= words:
                return label
        return "Saving throw" if kind != "check" else ""
    if roll.get("natural") is None and kind and kind not in ("roll", "custom", "check"):   # "damage", or the kind of damage
        return "Damage"
    return ""


# ---------- where in the recording -----------------------------------------------------------------

BEFORE, AFTER = 6.0, 24.0    # a number is said from 6 s before to 24 s after the log's time (the phone's or PC's clock, typing, thinking)
BESIDE = 20.0                # with the start found, r["t"] is about when the number was said, give or take this
LEAST_ROLLS, LEAST_SCORE, PER_ROLL, LEAD = 4, 14.0, 0.15, 5.0   # measured with made-up logs on ten real sessions: DESIGN_NOTES


def spoken(segments):
    """[(time, number)] for every number in the transcript, the time worked out from its place in the line."""
    from .number_check import words_of
    out = []
    for s in segments:
        words = words_of(s.get("text")); a, b = float(s.get("start") or 0), float(s.get("end") or s.get("start") or 0)
        out += [(a + (b - a) * (i + 0.5) / len(words), int(w)) for i, w in enumerate(words) if w.isdigit() and len(w) < 4]
    return sorted(out)


def _numbers(roll):
    return {n for n in (roll.get("total"), roll.get("natural")) if n}


FAMILY = {"to hit": "attack", "to-hit": "attack", "tohit": "attack", "attack": "attack", "spell_attack": "attack", "dm_attack": "attack", "check": "check", "skill": "check", "save": "save",
          "saving throw": "save", "death": "save", "heal": "healing", "healing": "healing", "initiative": "initiative", "damage": "damage", "dm_damage": "damage"}
SURE_KIND, SURE_WHO, IN_LIST = 3.0, 3.0, 2.0   # what it adds that the roll is in your list, of the same kind, of the same person
PER_ROLL_SURE = 0.5   # the bar rises faster with a list: it has more to fit by chance


def family(roll):
    """Attack, check, save, initiative, healing or damage; "" when the log does not say (loose dice)."""
    if str(roll.get("action") or "").casefold() == "initiative":
        return "initiative"
    kind = str(roll.get("type") or "").casefold()
    if kind in FAMILY:
        return FAMILY[kind]
    return "damage" if kind and kind not in ("roll", "custom") and roll.get("natural") is None else ""


def _agrees(roll, row):
    """How much a roll in your list says that it is this roll of the log: None when its number, kind or person is another one."""
    if not (row.get("total") in _numbers(roll) or (row.get("die") and row["die"] == roll.get("natural"))):
        return None
    a, b, more = family(roll), FAMILY.get(str(row.get("kind") or "").casefold(), ""), IN_LIST
    if a and b:
        if a != b:
            return None
        more += SURE_KIND
    who, other = str(roll.get("who") or "").strip().casefold(), str(row.get("who") or "").strip().casefold()
    if who and other:
        if who != other:
            return None
        more += SURE_WHO
    return more


def place(rolls, said, duration, listed=()):
    """Where the recording starts on the log's clock: {"start", "matched", "sure", "of", "score"}, or None when no start stands out.
    Every pair (a roll, the same number said) votes for a start; a vote counts by how seldom that number is said, and each roll once.
    listed (v2.93): the rolls of your list, {"t", "total", "die", "kind", "who"}: the same number, kind and person (an initiative, say) counts much more,
    and two of those are enough where otherwise four numbers must fit.
    The file's own times are not used: most are from an export or a copy, and as a hint they only added wrong starts."""
    if not rolls or duration <= 0 or not (said or listed):
        return None
    count = Counter(n for _t, n in said)
    window = BEFORE + AFTER
    seldom = -math.log(1 - math.exp(-1 / duration * window))
    weight = {n: -math.log(1 - math.exp(-c / duration * window)) for n, c in count.items()}
    votes = [(r["at"] - t, i, weight[n], -1) for i, r in enumerate(rolls) for t, n in said if n in _numbers(r)]
    for i, r in enumerate(rolls):
        for k, row in enumerate(listed):
            more = _agrees(r, row)
            if more is not None:
                votes.append((r["at"] - row["t"], i, weight.get(row.get("total"), seldom) + more, k if more >= IN_LIST + SURE_KIND + SURE_WHO else -1))   # the row of your list, when it is surely this roll
    votes.sort()
    if not votes:
        return None
    starts, best_at = [v[0] for v in votes], []
    inside, a = {}, 0
    for b, (off, i, w, sure) in enumerate(votes):   # one window sliding over the votes
        inside.setdefault(i, []).append((w, sure))
        while votes[a][0] < off - window:
            _o, j, x, y = votes[a]; inside[j].remove((x, y))
            if not inside[j]:
                del inside[j]
            a += 1
        surely = min(sum(any(y >= 0 for _x, y in ws) for ws in inside.values()), len({y for ws in inside.values() for _x, y in ws if y >= 0}))   # one row stands for one roll
        if len(inside) >= LEAST_ROLLS or surely >= 2:
            total = sum(max(ws)[0] for ws in inside.values())
            best_at.append((total, len(inside), a, b, surely))
    if not best_at:
        return None
    best_at.sort(key=lambda x: (-x[0], x[2]))
    score, matched, a, b, surely = best_at[0]
    inside, half, run = sorted(votes[a:b + 1]), sum(v[2] for v in votes[a:b + 1]) / 2, 0.0
    for start, _i, w, _y in inside:   # the middle of the votes (by weight), not of the window's edges: one chance vote there moved it by 15 s
        run += w
        if run >= half:
            break
    second = next((x[0] for x in best_at if abs((starts[x[2]] + starts[x[3]]) / 2 - start) > 3 * window), 0.0)
    of = sum(1 for r in rolls if 0 <= r["at"] - start <= duration)
    if score < LEAST_SCORE + (PER_ROLL_SURE if listed else PER_ROLL) * of or score - second < LEAD:   # with more rolls, more fit by chance
        return None
    return {"start": start, "matched": matched, "sure": surely, "of": of, "score": round(score, 1)}


def in_session(rolls, start, duration):
    """The log's rolls made during the recording, each with "t": its place in it."""
    return [dict(r, t=r["at"] - start) for r in sorted(rolls, key=lambda r: r["at"]) if -30 <= r["at"] - start <= duration + 30]


def _maybe(roll, row):
    """The same number, and at most one of person and kind is another one: the program may have guessed it. Damage or healing is never a d20 roll."""
    if not (row.get("total") == roll["total"] or (row.get("die") and row["die"] == roll.get("natural"))):
        return False
    a, b = family(roll), FAMILY.get(str(row.get("kind") or "").casefold(), "")
    who, other = str(roll.get("who") or "").strip().casefold(), str(row.get("who") or "").strip().casefold()
    kind_differs, who_differs = bool(a and b and a != b), bool(who and other and who != other)
    return not (kind_differs and (who_differs or {a, b} & {"damage", "healing"}))


def compare(rolls, said, listed):
    """rolls (in_session) beside the transcript and the roll finder's list (as in place()). Each gets "state":
    "listed" (that number is a roll in the list then), "said" (the number is said then, but no roll in the list has it; "said_at"),
    or "not said" (perhaps only a try). A number said, or a roll listed, answers for one roll of the log."""
    out, times, taken, used = [dict(r, state="not said", said_at=None) for r in rolls], [t for t, _n in said], set(), set()

    def heard(r):   # the best place that number is said then and no other roll has yet
        want, a, b = _numbers(r), bisect_left(times, r["t"] - BESIDE), bisect_right(times, r["t"] + BESIDE)
        return min(((said[j][1] != r["total"], abs(said[j][0] - r["t"]), j) for j in range(a, b) if j not in used and said[j][1] in want), default=None)
    for r in out:   # first the rolls in the list, each with its number said, so that another roll does not get that place
        near = [(-more, abs(row["t"] - r["t"]), k) for k, row in enumerate(listed) if k not in taken and -20 <= row["t"] - r["t"] <= 60
                for more in [_agrees(r, row)] if more is not None]   # the same person and kind before the nearest
        if near:
            k = min(near)[2]; taken.add(k); r["state"], r["said_at"] = "listed", listed[k]["t"]
            place_said = heard(r)
            if place_said:
                used.add(place_said[2])
    for r in out:   # then one with only the number: the person or kind in your list may be a guess of the program
        at = heard(r); at = said[at[2]][0] if at else r["t"]   # nearest to where its number is said
        near = [(abs(row["t"] - at), k) for k, row in enumerate(listed) if r["state"] != "listed" and k not in taken and -20 <= row["t"] - r["t"] <= 60 and _maybe(r, row)]
        if near:
            k = min(near)[1]; taken.add(k); r["state"], r["said_at"] = "listed", listed[k]["t"]
            place_said = heard(r)
            if place_said:
                used.add(place_said[2])
    for r in out:
        place_said = heard(r) if r["state"] != "listed" else None
        if place_said:
            used.add(place_said[2]); r["state"], r["said_at"] = "said", said[place_said[2]][0]
    return out


def candidates(compared, segments, dismissed=(), who=lambda r: r.get("who") or "", labels=()):
    """The rolls said but not in the list, as Possible rolls rows (see possible_rolls.possible_rolls)."""
    out = []
    lines = [s for s in segments if str(s.get("text") or "").strip()]
    for r in compared:
        key = f"ddb|{r['id']}"
        if r["state"] != "said" or key in dismissed or not lines:
            continue
        t = r["said_at"]
        line = min(lines, key=lambda s: (max(float(s["start"]) - t, t - float(s.get("end") or s["start"]), 0.0), float(s.get("end") or s["start"]) - float(s["start"])))
        out.append({"key": key, "start": float(line["start"]), "end": float(line.get("end") or line["start"]), "edit_id": line.get("_edit_id"),
                    "speaker_id": line.get("speaker_id") or "", "text": str(line.get("text") or ""), "number": r["total"], "score": 9.5,
                    "why": "D&D Beyond log: " + told(r), "reviewed": bool(line.get("speaker_confirmed")), "probably": label_of(r, labels), "who": who(r), "ddb": True,
                    # v2.93: what Add roll is opened with
                    "used": r.get("action", "") if family(r) in ("attack", "damage", "healing") else "", "adv": {"advantage": "adv", "disadvantage": "dis"}.get(r.get("kind"), ""),
                    "nat": r["natural"] if r.get("natural") in (1, 20) else None})
    return out


def told(r):
    """One roll of the log in words: "Longsword (to hit), 2d20+5 = 19"."""
    what = r.get("action") or "roll"
    if r.get("type") and r["type"] != "roll" and r["type"].casefold() != what.casefold():
        what += f" ({r['type']})"
    kind = f", {r['kind']}" if r.get("kind") in ("advantage", "disadvantage") else ""
    return f"{r['name'] + ': ' if r.get('name') else ''}{what}{kind}, {r.get('dice') or 'dice'} = {r['total']}"
