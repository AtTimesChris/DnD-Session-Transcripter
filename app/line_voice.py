"""v2.82 (idea B1): who says each line, from the line's own sound. Qt-free.

Identify speakers puts the recording in voice groups and gives a line the person of the group it lies in; short lines often
lie in mixed groups. Here every line gets a voice fingerprint of its own (made by voice_match_worker) and is compared with
the lines you marked Reviewed, in this session and in the others. Measured 17 Dec 2026 on five sessions with nothing of the
session itself Reviewed: 81 to 88% of lines right (v2.83: 84 to 91%), against 43 to 61% for the groups with a tenth Reviewed; of the lines it is
90% sure of (about two thirds) 94 to 98% (DESIGN_NOTES "Accuracy trials").

Nothing is changed here: the editor shows the lines that would change, and you apply them. Reviewed lines are never changed.
A voice it has never heard (a new guest) is taken for someone it knows, usually with a low score: mark a few of the guest's
lines Reviewed first.
"""
import numpy as np

SURE = 0.90          # offered from this score up, unless you choose another
LEAST_LINES = 5      # Reviewed lines a person needs before anyone can be recognised as them
LEAST_PEOPLE = 2
OWN_WEIGHT = 3.0     # a Reviewed line of this session counts as three from another one (same room, same microphone)
SOFTEN = 2.0         # see recognise()
SOFTEN_OVER = 3.0    # where people talk over each other: "90%" was right 90 times in 100 there, with this 96
GUEST_LINES, GUEST_SURE = 100, 0.5   # v2.105: a group without a name this big, and sounding like somebody known this seldom, is somebody new
SHORTEST = 0.05      # seconds: shorter lines have no sound to speak of


def line_key(seg):
    """A line's place in its recording in milliseconds: its fingerprint is kept under this, for every version."""
    return int(round(float(seg.get("start") or 0) * 1000)), int(round(float(seg.get("end") or 0) * 1000))


def has_sound(seg):
    a, b = line_key(seg)
    return b - a > SHORTEST * 1000


def person(speaker_map, sid):
    """The player's name behind a speaker id ("" when none is set)."""
    entry = (speaker_map or {}).get(sid)
    return str(entry.get("player") or "").strip() if isinstance(entry, dict) and not str(sid).startswith("_") else ""


def reviewed_lines(segments, speaker_map):
    """[(key, person)] of the Reviewed lines whose speaker has a player set."""
    out = []
    for s in segments:
        who = person(speaker_map, s.get("speaker_id")) if s.get("speaker_confirmed") and s.get("speaker_id") else ""
        if who and has_sound(s):
            out.append((line_key(s), who))
    return out


def give_ids(segments, run_id):
    """Lines of a transcript never opened in the editor have no id yet: give them the one the editor gives (other_readings.line_id), so that what is kept
    by id, such as prepared readings, is found again. -> how many."""
    from .other_readings import line_id
    n = 0
    for k, s in enumerate(segments):
        if not s.get("_edit_id"):
            s["_edit_id"] = line_id(run_id, k, s); n += 1
    return n


def learning_lines(recording, segments, speaker_map, versions):
    """What to learn the voices from: (own, others, roles, recordings). versions: [(recording, segments, speaker map)] of
    other Reviewed versions (Database.reviewed_versions). Someone from another session is only looked for when they are in
    this mapping, or are a player or the DM there."""
    own = [((recording, k), who) for k, who in reviewed_lines(segments, speaker_map)]
    others, roles, recordings = [], {}, {recording}
    for other, segs, smap in versions:
        others += [((other, k), who) for k, who in reviewed_lines(segs, smap)]
        recordings.add(other)
        for sid, m in smap.items():
            if person(smap, sid):
                roles.setdefault(person(smap, sid).casefold(), m.get("role") or "Player")
    here = {person(speaker_map, k).casefold() for k in speaker_map}
    others = [x for x in others if x[1].casefold() in here or roles.get(x[1].casefold()) in ("Player", "DM")]
    return own, others, roles, recordings


def enough(own, others):
    return len({who.casefold() for _k, who in list(own) + list(others)}) >= LEAST_PEOPLE


def can_learn(own, others):
    """v2.83: whether two people or more have enough Reviewed lines to be recognised (recognise() needs them too)."""
    count = {}
    for _k, who in list(own) + list(others):
        count[who.casefold()] = count.get(who.casefold(), 0) + 1
    return sum(n >= LEAST_LINES for n in count.values()) >= LEAST_PEOPLE


def likeliest_ids(found, ids):
    """{edit_id: speaker id} of the person each line sounds most like, however sure."""
    return {e: ids[str(who).casefold()] for e, (who, _p) in found.items() if str(who).casefold() in ids}


def given(segments, was, give):
    """The lines with the speaker in give for those that still have the one in was ({edit_id: speaker id}) and are not
    Reviewed. -> (new list, ids of the lines that now have the speaker they were given). segments is left as it is."""
    out, got = [], []
    for s in segments:
        e = s.get("_edit_id")
        if e in was and give.get(e) and not s.get("speaker_confirmed") and (s.get("speaker_id") or "") == was[e]:
            s = dict(s, speaker_id=give[e]); got.append(e)
        out.append(s)
    return out, got


def fingerprint(exact, wide):
    """One vector from a line's two fingerprints (its own sound, and with a quarter second more each side)."""
    parts = []
    for v in (exact, wide):
        v = np.asarray(v, dtype=np.float32)
        n = float(np.linalg.norm(v))
        if not np.isfinite(n) or n == 0:
            return None
        parts.append(v / n)
    return np.concatenate(parts) / np.sqrt(2.0)


def pack(vector):
    return np.asarray(vector, dtype="<f2").tobytes()


def unpack(blob):
    return np.frombuffer(blob, dtype="<f2").astype(np.float32)


class Found(dict):
    """{edit_id: (person, score)} and, in `second`, the next likeliest person of each line: {edit_id: (person, score)}."""

    def __init__(self, *args):
        super().__init__(*args)
        self.second = {}
        self.people = set()   # v2.105: everybody it could have named, casefolded


def recognise(vectors, own, others, lines, overlaps=None):
    """vectors: {(recording, key): vector}. own / others: [((recording, key), person)], the Reviewed lines of this session
    and of other versions. lines: {edit_id: (recording, key)} to name; overlaps: where two people talk at once in this
    recording (crosstalk.tidy), when that is known. -> {edit_id: (person, score 0 to 1)}, {} when there
    is not enough to learn from."""
    rows = [(vectors[k], who.casefold(), w) for group, w in ((own, OWN_WEIGHT), (others, 1.0)) for k, who in group if k in vectors]
    count, spelled = {}, {}
    for _k, who in list(others) + list(own):   # this session's spelling of a name wins
        spelled[who.casefold()] = who
    for _v, who, _w in rows:
        count[who] = count.get(who, 0) + 1
    rows = [r for r in rows if count[r[1]] >= LEAST_LINES]
    todo = [(eid, vectors[k]) for eid, k in lines.items() if k in vectors]
    if len({r[1] for r in rows}) < LEAST_PEOPLE or not todo:
        return {}
    # v2.83: linear discriminant analysis in place of logistic regression: on the five Reviewed sessions 87.4% of lines right
    # instead of 84.6 (short ones 82.7 for 79.0), in a tenth of the time. It is too sure of itself: SOFTEN brings "90%" back
    # to about 95 in 100 right. It takes no weights, so a line that counts three times is given three times.
    from sklearn.discriminant_analysis import LinearDiscriminantAnalysis   # comes with pyannote
    rows = [r for r in rows for _n in range(max(1, round(r[2])))]
    model = LinearDiscriminantAnalysis(solver="lsqr", shrinkage=0.3)
    model.fit(np.array([r[0] for r in rows]), [r[1] for r in rows])
    from . import crosstalk
    places = [(lines[e][1][0] / 1000, lines[e][1][1] / 1000) for e, _v in todo]
    soft = np.array([SOFTEN_OVER if crosstalk.share(overlaps, a, b) > crosstalk.MOSTLY else SOFTEN for a, b in places])[:, None]
    p = np.log(model.predict_proba(np.array([v for _e, v in todo])) + 1e-12) / soft
    p = np.exp(p - p.max(axis=1, keepdims=True))
    p /= p.sum(axis=1, keepdims=True)
    column = {str(who): i for i, who in enumerate(model.classes_)}
    here = {lines[e][0] for e, _v in todo}
    p = crosstalk.not_the_same(p, places, [((k[1][0] / 1000, k[1][1] / 1000), column[who.casefold()]) for k, who in own
                                          if k[0] in here and who.casefold() in column])
    best = p.argmax(axis=1)
    known = {str(w) for w in model.classes_}
    out = Found({eid: (spelled[str(model.classes_[b])], float(row[b])) for (eid, _v), b, row in zip(todo, best, p)})
    for (eid, _v), b, row in zip(todo, best, p):
        n = max((i for i in range(len(row)) if i != b), key=lambda i: row[i])
        out.second[eid] = (spelled[str(model.classes_[n])], float(row[n]))
    out.people = known
    return out


def two_likeliest(seg, found, second, ids):
    """For a line the voice is unsure of: [(speaker id, person, score)], the likeliest first, at most two. On the Reviewed
    sessions the first was right for 6 in 10 of these lines, one of the two for 8 in 10."""
    if not is_unsure(seg, found):
        return []
    hits = [found[seg["_edit_id"]], (second or {}).get(seg["_edit_id"])]
    return [(ids[str(h[0]).casefold()], h[0], float(h[1])) for h in hits if h and str(h[0]).casefold() in ids]


def speaker_for(people, segments, speaker_map, roles=None):
    """The speaker id each person has in this transcript: {person casefolded: id}, and new entries for people with none
    ({id: speaker map entry}). Someone in the mapping twice: the id with Reviewed lines, then the one with more lines."""
    weight = {}
    for s in segments:
        sid = s.get("speaker_id") or ""
        a, b = weight.get(sid, (0, 0))
        weight[sid] = (a + bool(s.get("speaker_confirmed")), b + 1)
    ids, new = {}, {}
    for sid in sorted((k for k in speaker_map if person(speaker_map, k)), key=lambda k: weight.get(k, (0, 0)), reverse=True):
        ids.setdefault(person(speaker_map, sid).casefold(), sid)
    taken, n = set(speaker_map) | set(weight), 0
    for who in sorted(people, key=str.casefold):
        if who.casefold() in ids:
            continue
        while f"SPEAKER_{n:02d}" in taken:
            n += 1
        sid = f"SPEAKER_{n:02d}"
        taken.add(sid)
        role = (roles or {}).get(who.casefold(), "Player")
        new[sid] = {"role": role, "player": who, "player_nicknames": "", "character": "", "include_in_notes": role in ("Player", "DM")}
        ids[who.casefold()] = sid
    return ids, new


def changes(segments, found, ids, sure=SURE):
    """The lines not Reviewed whose voice says someone else, at least `sure`: [{"edit_id", "was", "to", "person", "score",
    "start", "end", "text"}] in time order."""
    out = []
    for s in segments:
        who, score = found.get(s.get("_edit_id"), ("", 0.0))
        sid = ids.get(str(who).casefold())
        if s.get("speaker_confirmed") or not sid or score < sure or sid == (s.get("speaker_id") or ""):
            continue
        out.append({"edit_id": s["_edit_id"], "was": s.get("speaker_id") or "", "to": sid, "person": who, "score": score,
                    "start": float(s["start"]), "end": float(s["end"]), "text": str(s.get("text") or "")})
    return sorted(out, key=lambda c: c["start"])


def _groups(segments, turns):
    """{line id: speaker id Identify speakers heard in it} from its turns (the one that covers most of the line); without turns, or where none
    lies on the line, the speaker the line has now."""
    turns = sorted(((float(t["start"]), float(t["end"]), str(t.get("speaker_id") or "")) for t in turns or ()), key=lambda t: t[0])
    starts, longest = [t[0] for t in turns], max((t[1] - t[0] for t in turns), default=0.0)
    from bisect import bisect_left, bisect_right
    out = {}
    for s in segments:
        a, b, cover = float(s.get("start") or 0), float(s.get("end") or 0), {}
        for x, y, sid in turns[bisect_left(starts, a - longest):bisect_right(starts, b)]:
            if min(b, y) > max(a, x):
                cover[sid] = cover.get(sid, 0.0) + min(b, y) - max(a, x)
        out[s.get("_edit_id")] = max(cover, key=cover.get) if cover else s.get("speaker_id") or ""
    return out


def unknown_voices(segments, found, speaker_map, turns=()):
    """v2.105: the speaker ids whose lines must not be given to the likeliest person, because the voices never learned who it is: someone you
    named who has no Reviewed lines anywhere, and a big group without a name that sounds like nobody (a new guest: GUEST_LINES lines or more, the
    voice sure of fewer than GUEST_SURE of them). Their lines stay together, so they can be named in one go."""
    known = set(getattr(found, "people", ())) or {str(h[0]).casefold() for h in [*found.values(), *getattr(found, "second", {}).values()]}
    hold = {sid for sid in speaker_map if person(speaker_map, sid) and person(speaker_map, sid).casefold() not in known}
    count = {}
    group = _groups(segments, turns)
    for s in segments:
        hit, sid = found.get(s.get("_edit_id")), group.get(s.get("_edit_id"))
        if hit and sid and not person(speaker_map, sid):
            n, sure = count.get(sid, (0, 0)); count[sid] = (n + 1, sure + (float(hit[1]) >= SURE))
    return hold | {sid for sid, (n, sure) in count.items() if n >= GUEST_LINES and sure < GUEST_SURE * n}


def fill(segments, found, ids, speaker_map, turns=(), blanks=True):
    """v2.105: changes() for every line: the sure ones as before, and the unsure ones their likeliest person, which stays a guess (is_unsure). On the
    five Reviewed sessions, voices learned from the others only, wrong speakers went from 20 to 14 in 100 lines. Left as they are: lines of
    unknown_voices(), a guess at somebody who is not here (not in the mapping with a line, and sure of fewer than LEAST_LINES lines), and, with
    blanks off, lines without a speaker."""
    hold = unknown_voices(segments, found, speaker_map, turns)
    here = {person(speaker_map, s.get("speaker_id")).casefold() for s in segments if s.get("speaker_id")}
    sure = {}
    for who, score in found.values():
        if float(score) >= SURE:
            sure[str(who).casefold()] = sure.get(str(who).casefold(), 0) + 1
    return [c for c in changes(segments, found, ids, 0.0) if c["score"] >= SURE or (
        c["was"] not in hold and (blanks or c["was"]) and (c["person"].casefold() in here or sure.get(c["person"].casefold(), 0) >= LEAST_LINES))]


def is_unsure(seg, found, sure=SURE):
    """A line not Reviewed whose voice was listened to and fits nobody well."""
    hit = found.get(seg.get("_edit_id"))
    return bool(hit and not seg.get("speaker_confirmed") and float(hit[1]) < sure)
