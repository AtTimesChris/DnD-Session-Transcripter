"""v2.90: other readings of a line. Whisper listens once more to one line at a time, told the campaign's names, what the speaker's character
has on their sheet and what was said just before, and gives its best few wordings. The sound then judges them: how much better a wording fits
the recording than the words in the transcript (the gain). Nothing is changed: the editor shows up to three for the selected line, and a list
of the lines where another reading clearly fits better. Measured on lines corrected by hand: DESIGN_NOTES "Other readings". Qt-free; Whisper
itself is only touched in listen()."""
import re

PAD, BEAM, KEPT, BATCH = 0.2, 8, 5, 8
HEAD, SAID, LINES_BEFORE = 110, 100, 5   # tokens of names and of the talk before that Whisper is told; lines looked back
BETTER = 4.0          # from this gain on the line is listed: another reading clearly fits the sound better
SHOWN, FLOOR = 3, -3.0
LONGEST = 28.0        # seconds; Whisper hears 30 at a time
SECONDS_PER_LINE = 0.35


def words_of(text):
    from .transcript_eval import words_of as w
    return w(text)


def _count_in(names, text):
    """The names said in this session first (the most said first), then the others in their order."""
    low = f" {' '.join(words_of(text))} "
    return sorted(dict.fromkeys(n for n in names if str(n or "").strip()), key=lambda n: -low.count(f" {' '.join(words_of(n))} "))


def head_text(names, sheet=()):
    return "Dungeons and Dragons. " + ", ".join([*names[:30], *list(sheet)[:20]]) + "."


def jobs(segments, names=(), sheet_of=lambda sid: (), wanted=None):
    """What to listen to: [{"id", "start", "end", "text", "said", "head"}] for the lines wanted (ids; None: every line)."""
    whole = " ".join(str(s.get("text") or "") for s in segments)
    names, heads, out = _count_in(names, whole), {}, []
    for i, s in enumerate(segments):
        eid, text = s.get("_edit_id"), str(s.get("text") or "").strip()
        a, b = float(s.get("start") or 0), float(s.get("end") or 0)
        if not eid or (wanted is not None and eid not in wanted) or not words_of(text) or not 0.15 <= b - a <= LONGEST:
            continue
        sid = s.get("speaker_id") or ""
        if sid not in heads:
            heads[sid] = head_text(names, _count_in(sheet_of(sid) or (), whole))
        out.append({"id": eid, "start": a, "end": b, "text": text, "head": heads[sid],
                    "said": " ".join(str(x.get("text") or "").strip() for x in segments[max(0, i - LINES_BEFORE):i])})
    return out


def _clean(text):
    return re.sub(r"<\|.*?\|>", "", str(text or "")).strip()


# what Whisper writes over noise and silence, from the videos it learned from: never a reading of a table talking
_INVENTED = re.compile(r"\b(?:thank(?:s| you)(?: (?:so|very) much)? for (?:watching|listening|joining)|(?:like and )?subscribe|subtitles? (?:by|created|provided)|"
                       r"see you (?:in the )?next (?:time|video|episode)|(?:www\.|https?:|\S+\.(?:com|org|net)\b)|amara\.org|transcri(?:bed|ption) by)", re.I)


def distinct(texts, heard):
    """The wordings that differ from the heard words and from each other in more than capitals and punctuation."""
    seen, out = {" ".join(words_of(heard))}, []
    for t in texts:
        t = _clean(t); w = " ".join(words_of(t))
        if w and w not in seen and not (_INVENTED.search(t) and not _INVENTED.search(str(heard))):
            seen.add(w); out.append(t)
    return out[:KEPT]


def listen(model, wav, todo, stop=None, progress=None, batch=BATCH):
    """{id: {"text": the words it was compared with, "r": [[gain, wording], ...] best first}}. Stopped halfway, what is done is returned."""
    import wave
    import numpy as np
    from faster_whisper.tokenizer import Tokenizer
    tok = Tokenizer(model.hf_tokenizer, model.model.is_multilingual, task="transcribe", language="en")
    sot, out, coded = list(tok.sot_sequence), {}, {}

    def code(text):
        if text not in coded:
            coded[text] = tok.encode(" " + text)[:HEAD]
        return coded[text]
    chance = lambda r: float(np.sum(np.log(np.maximum(np.array(r.text_token_probs), 1e-9))))
    with wave.open(str(wav)) as w:
        rate, last = w.getframerate(), w.getnframes()
        for at in range(0, len(todo), batch):
            if stop is not None and stop():
                break
            part, feats, frames, prompts = todo[at:at + batch], [], [], []
            if progress is not None:
                progress(f"Listening to line {at + 1} of {len(todo)}…")
            for j in part:
                a = max(0.0, j["start"] - PAD); w.setpos(min(last, int(a * rate)))
                x = np.frombuffer(w.readframes(int(min(29.5, j["end"] + PAD - a) * rate)), np.int16).astype(np.float32) / 32768
                f = model.feature_extractor(x)[:, :3000]
                frames.append(max(2, f.shape[-1])); feats.append(np.pad(f, ((0, 0), (0, 3000 - f.shape[-1]))))
                prompts.append((code(j["head"]), tok.encode(" " + j["said"])[-SAID:] if j["said"] else []))
            size = min(len(h) + len(s) for h, s in prompts)   # one batch needs prompts of one length: the end of the names goes first
            prompts = [(h[:max(0, size - len(s))], s[-size:] if size else []) for h, s in prompts]
            enc = model.encode(np.stack(feats))
            got = model.model.generate(enc, [[tok.sot_prev, *h, *s, *sot, tok.no_timestamps] for h, s in prompts],
                                       beam_size=BEAM, num_hypotheses=KEPT + 1, max_length=448, suppress_blank=True)
            other = [distinct([tok.decode(ids) for ids in g.sequences_ids], j["text"]) for g, j in zip(got, part)]
            start = [tok.sot_prev, *code(part[0]["head"].split(". ", 1)[0] + "."), *sot]
            base = model.model.align(enc, start, [tok.encode(" " + j["text"]) for j in part], frames, median_filter_width=1)
            gains = [[] for _ in part]
            for n in range(max(map(len, other), default=0)):
                texts = [o[n] if n < len(o) else j["text"] for o, j in zip(other, part)]
                for k, r in enumerate(model.model.align(enc, start, [tok.encode(" " + t) for t in texts], frames, median_filter_width=1)):
                    if n < len(other[k]):
                        gains[k].append([round(chance(r) - chance(base[k]), 1), texts[k]])
            for j, g in zip(part, gains):
                out[j["id"]] = {"text": j["text"], "r": sorted(g, key=lambda x: -x[0])}
    return out


# ---------- using them ---------------------------------------------------------------------------

def _real(kept):
    """The readings, without inventions (some may be kept from v2.90 to v2.94)."""
    return [r for r in (kept or {}).get("r") or [] if not _INVENTED.search(r[1])]


def for_line(kept, text):
    """Up to three readings to show for a line as it reads now, best first. None that says what the line says already; none at all once the
    line's words are one of the readings, or were changed to something of your own (then it has been put right)."""
    if not kept:
        return []
    now = " ".join(words_of(text)); heard = " ".join(words_of(kept.get("text")))
    if now != heard:
        return []
    return [t for gain, t in _real(kept) if gain >= FLOOR and " ".join(words_of(t)) != now][:SHOWN]


def better(kept, text):
    """True when another reading clearly fits the sound better than the line as it reads now."""
    r = _real(kept)
    return bool(r) and r[0][0] >= BETTER and " ".join(words_of(text)) == " ".join(words_of(kept.get("text")))


# v2.94: the words notes, rolls and stats are made of
GAME_WORDS = frozenset("""attack attacks damage hit hits miss misses crit critical initiative advantage disadvantage reaction bonus concentration stealth perception insight investigation persuasion
deception intimidation athletics acrobatics arcana religion survival medicine performance save saves saving throw check spell spells cantrip slot slots level rest rage smite sneak heal heals healing hp
dead dies died unconscious prone poisoned charmed frightened grappled restrained stunned paralyzed blinded invisible gold silver platinum copper potion nat natural dice d4 d6 d8 d10 d12 d20""".split())


def key_words(names, common):
    """The single words of these names that are not ordinary words here (common: name_review.lowercase_vocabulary), with the game words."""
    return GAME_WORDS | {w for n in names for w in words_of(n) if len(w) > 3 and not w.isdigit() and w not in common}


def matters(kept, text, words):
    """True when a reading that fits clearly better differs from the line in a number, a name or a game word."""
    now = set(words_of(text))
    return any(w.isdigit() or w in words for gain, t in _real(kept) if gain >= BETTER for w in now ^ set(words_of(t)))


def marked(old, new):
    """The new wording as HTML with the words that differ in bold."""
    import difflib
    import html
    a, b = [" ".join(words_of(x)) for x in str(old).split()], str(new).split()
    keys = [" ".join(words_of(x)) for x in b]
    same = {j for op, _a, _b, j1, j2 in difflib.SequenceMatcher(None, a, keys, autojunk=False).get_opcodes() if op == "equal" for j in range(j1, j2)}
    return " ".join(html.escape(x) if j in same else f"<b>{html.escape(x)}</b>" for j, x in enumerate(b))


NAMES_OF = ("Character", "NPC", "Location", "Group", "Monster / Creature")
SHEET_PARTS = ("spells", "feats", "features", "magic_items", "weapons", "items")


def sheet_names(summary):
    """The names on a character sheet (a character_snapshots summary) that may be said at the table."""
    out = []
    for part in SHEET_PARTS:
        for x in (summary or {}).get(part) or []:
            name = re.sub(r"\s*\(.*?\)|\s*[,:].*$", "", str(x.get("name") if isinstance(x, dict) else x or "")).strip()
            if name and name not in out:
                out.append(name)
    return out


def context_key(said):
    """Which talk before the line a reading was made with, so it is made again when you put that talk right."""
    import zlib
    return zlib.crc32(" ".join(words_of(said)).encode("utf-8"))


def line_id(run_id, n, seg):
    """The id of a line that has none saved (a transcript never edited): the same at every opening."""
    import uuid
    return str(seg.get("_edit_id") or uuid.uuid5(uuid.NAMESPACE_OID, f"{run_id}|{n}|{seg.get('start')}"))


def heads_for(db, campaign_id, rows, speaker_map):
    """{speaker id: what Whisper is told before each of their lines}: the campaign's names, the ones said here first, and their character's sheet."""
    whole = " ".join(str(s.get("text") or "") for s in rows)
    names = _count_in([str(e["canonical_name"]) for e in db.campaign_dictionary_entries(campaign_id) if str(e["category"] or "") in NAMES_OF], whole)
    plays = {str(k).casefold(): str(v or "").casefold() for k, v in db.player_characters(campaign_id).items()}
    sheets, heads = {}, {}
    from .ddb_import import character_id_from_url
    called = {}
    for e in db.campaign_dictionary_entries(campaign_id):   # a character may be called otherwise on D&D Beyond
        try:
            called[character_id_from_url(e["source_url"])] = str(e["canonical_name"]).casefold()
        except ValueError:
            pass
    for snap in db.character_snapshots(campaign_id):   # newest first
        for name in {str(snap["character_name"]).casefold(), called.get(str(snap["ddb_id"]), "")} - {""}:
            sheets.setdefault(name, snap["summary"])
    for sid, m in {**{s.get("speaker_id") or "": {} for s in rows}, **(speaker_map or {})}.items():
        m = m if isinstance(m, dict) else {}
        who = plays.get(str(m.get("player") or "").strip().casefold()) or str(m.get("character") or "").casefold()
        heads[sid] = head_text(names, _count_in(sheet_names(sheets.get(who)), whole))
    return heads


def line_job(rows, n, heads, heard):
    """What to listen to for line n, or None for a line whose words were changed already (or too long, or empty)."""
    from .compare_logic import words_as_heard
    s = rows[n]; text, a, b = str(s.get("text") or "").strip(), float(s["start"]), float(s["end"])
    if not words_of(text) or not 0.15 <= b - a <= LONGEST or not words_as_heard(s, heard):
        return None
    return {"id": s["_edit_id"], "start": a, "end": b, "text": text, "head": heads.get(s.get("speaker_id") or "", head_text([])),
            "said": " ".join(str(rows[r].get("text") or "").strip() for r in range(max(0, n - LINES_BEFORE), n))}


def session_jobs(db, campaign_id, run, kept=()):
    """Every line of a transcript version (a transcript_runs row) that was not listened to yet and still has Whisper's own words."""
    import json
    from .compare_logic import heard_words_index
    rows = [dict(s, _edit_id=line_id(run["id"], n, s)) for n, s in enumerate(json.loads(run["segments_json"] or "[]"))]
    rows.sort(key=lambda s: float(s["start"]))
    heads, heard = heads_for(db, campaign_id, rows, json.loads(run["speaker_map_json"] or "{}")), heard_words_index(json.loads(run["raw_segments_json"] or "[]"))
    return [j for n in range(len(rows)) if rows[n]["_edit_id"] not in kept for j in [line_job(rows, n, heads, heard)] if j]


class Reader:
    """Whisper on the graphics card in a plain thread (nothing of Qt in it), as long as it is on: the lines just ahead of you first, the rest
    of the session when those are done. It gives the card up by itself when a transcription, speaker or voice run or a recap starts (local_model)."""
    AHEAD_BATCH = 4
    reads_lines = True   # for local_model: not a recap

    def __init__(self, recording_id, audio_path, recordings_dir, model_size="large-v3", device="cuda", compute_type="float16", listen=listen, load=None):
        import queue
        import threading
        self.args = (recording_id, audio_path, recordings_dir, model_size, device, compute_type)
        self.out, self._listen, self._load = queue.Queue(), listen, load or self._whisper
        self._first, self._rest, self._lock = [], [], threading.Lock()
        self._wake, self._stop, self._ended, self.gave_way = threading.Event(), threading.Event(), threading.Event(), False
        self.thread = threading.Thread(target=self._run, daemon=True, name="other readings")

    def start(self):
        self.thread.start()

    @property
    def stopping(self):
        return self._stop.is_set()

    def ask(self, first=None, rest=None):
        """first: the lines ahead of you now (they replace the ones asked before). rest: everything else that is wanted."""
        with self._lock:
            if first is not None:
                self._first = list(first)
            if rest is not None:
                self._rest = list(rest)
        self._wake.set()

    def stop(self, wait=0):
        self._stop.set(); self._wake.set()
        if wait:
            self._ended.wait(wait)

    def _next(self):
        with self._lock:
            if self._first:
                part, self._first = self._first[:self.AHEAD_BATCH], self._first[self.AHEAD_BATCH:]
            else:
                part, self._rest = self._rest[:BATCH], self._rest[BATCH:]
                ids = {j["id"] for j in part}
                self._first = [j for j in self._first if j["id"] not in ids]
            return part

    def _whisper(self):
        from .runtime import cuda_runtime_status, register_nvidia_dll_dirs
        from .media import normalise_audio
        recording_id, audio_path, recordings_dir, size, device, compute = self.args
        register_nvidia_dll_dirs()
        missing = [name for name, ok in cuda_runtime_status().items() if not ok]
        if missing:
            raise RuntimeError("Missing or unloadable CUDA libraries: " + ", ".join(missing))
        from pathlib import Path
        from faster_whisper import WhisperModel
        wav = normalise_audio(audio_path, str(Path(recordings_dir) / "processed_audio" / f"{recording_id}.wav"), lambda _t: None)
        return WhisperModel(size, device=device, compute_type=compute), wav

    def _run(self):
        from . import local_model
        model = None
        try:
            while any(getattr(m, "reads_lines", False) for m in local_model._UP):   # switched off and on quickly: two would not fit on the card
                if self._stop.wait(0.1):
                    return
            if local_model.card_in_use() or local_model.running():
                raise RuntimeError("the graphics card is busy with another run")
            local_model._UP.append(self)
            model, wav = self._load()
            self.out.put(("on", None))
            while not self._stop.is_set():
                part = self._next()
                if not part:
                    self._wake.wait(1.0); self._wake.clear(); continue
                got = self._listen(model, wav, part, self._stop.is_set)
                for j in part:
                    if j["id"] in got:
                        got[j["id"]]["c"] = context_key(j["said"])
                self.out.put(("read", got))
        except Exception as exc:
            self.out.put(("failed", str(exc)))
        finally:
            del model
            import gc
            gc.collect()
            if self in local_model._UP:   # only now is the card free
                local_model._UP.remove(self)
            self.out.put(("off", self.gave_way)); self._ended.set()


def finish_all(wait=8.0):
    """The program closes: no Whisper may still be working when Python ends."""
    import time
    from . import local_model
    readers, until = [m for m in list(local_model._UP) if getattr(m, "reads_lines", False)], time.monotonic() + wait
    for r in readers:
        r.stop()
    for r in readers:
        r._ended.wait(max(0.0, until - time.monotonic()))
