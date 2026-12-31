"""v2.122: what the phone page asks for, done in the program's own editor and roll finder.

There are no rules about rolls or lines here: folders, ticks, undo and saving are the windows' own. The server's threads call ask(); the work is
done one at a time on the window thread, because the database and the windows belong to it. Plan: docs/PHONE_PAGE_PLAN.md."""
import json
import threading
import time
import wave
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

from .activity_log import once, result
from .notices import hushed
from .phone_rules import stamp_of
from .phone_server import Refused
from .phone_sound import Sound
from .phone_waiting import Waiting
from .roll_finder import EFFECTS
from .roll_walk import in_order, span
from .whose import whose

ANSWER_IN = 60      # seconds a request waits for the window thread (opening a long session takes a few)
PAGE_OF_LINES = 60
NOTE_LONGEST = 20000   # v2.155: a note was cut at 300 letters without a word
READ_ONLY = {"sessions", "speakers", "rolls", "possible", "lines", "around", "form", "guess", "table", "stats", "twins", "listening", "missed", "ranges", "pack", "pack_rolls", "check", "pc_sound"}


class _Job:
    def __init__(self, name, args):
        self.name, self.args, self.done = name, args, threading.Event()
        self.answer, self.error, self.given_up = None, None, False


class PhoneDesk(Waiting, Sound, QObject):
    _asked = Signal(object)
    _phones = Signal(str)

    def __init__(self, window):
        super().__init__(window)
        self.w, self.db = window, window.db
        self._busy, self._finder, self._finder_run, self._choices = False, None, "", {}
        self._sent, self._has = {"n": 0, "run": "", "rows": {}, "order": [], "names": {}}, None   # the rolls as the phone has them (_all)
        self._cands = (None, [])
        self._opened, self._leaving, self._sounds = set(), set(), {}   # editors opened from the phone; run id -> prepared recording
        self._asked.connect(self._take, Qt.QueuedConnection)
        self._phones.connect(self._save_phones, Qt.QueuedConnection)

    # ---- from the server's threads ----
    def ask(self, name, args):
        if not hasattr(self, "do_" + name) or not name.isidentifier():
            raise Refused("This page is older than the program: load it again.", 404)
        job = _Job(name, args); self._heard_at = time.monotonic()
        self._asked.emit(job)
        if not job.done.wait(ANSWER_IN):
            job.given_up = True   # not done later behind your back, unless it has begun already
            raise Refused("The program on the PC is busy. Look at the list again before you repeat this.", 503)
        if job.error is not None:
            raise job.error
        return job.answer

    def sound(self, run_id):
        return self._sounds.get(run_id, "")

    def phones_changed(self, text):
        self._phones.emit(text)

    # ---- on the window thread ----
    def _save_phones(self, text):
        from .phone_rules import PHONES_KEY
        self.db.meta_set(PHONES_KEY, text)

    def _take(self, job):
        if job.given_up:
            return
        if self._busy:   # a window being opened lets other events through
            QTimer.singleShot(50, self, lambda: self._take(job)); return
        self._busy = True
        try:
            box = QApplication.activeModalWidget()
            if box is not None and not (job.name == "pc_sound" and job.args.get("do") in ("pause", "place")):
                raise Refused(f"The program on the PC has a window open that waits for you ({box.windowTitle() or 'a question'}). Close it there first.", 423)
            self._has = job.args.pop("has", None)
            with hushed():
                try:
                    job.answer = getattr(self, "do_" + job.name)(**job.args)
                finally:
                    for ed in self.w._open_editors:
                        ed.from_phone = False
            if job.name not in READ_ONLY:
                result("Phone page", job.name)
        except Refused as exc:
            job.error = exc
        except TypeError as exc:
            import logging
            logging.getLogger("localsessionkeeper").exception("Phone page: %s", job.name)
            job.error = Refused(f"That could not be read: {exc}" if "argument" in str(exc) else "That went wrong on the PC. The program's log says what.", 400)
        except Exception as exc:
            job.error = exc
        finally:
            self._busy = False
            job.done.set()

    # ---- the session's windows ----
    def _editor(self, run):
        """The editor of this version: the one open on the PC, or one opened minimised."""
        w = self.w
        ed = next((e for e in w._open_editors if e.run["id"] == run), None)
        if ed is None:
            row = self.db.run(str(run))
            if row is None:
                raise Refused("That version is no longer there.", 404)
            if w._diarizing_run_id == run:
                raise Refused("Identify speakers is still writing to this session. Try again when it is finished.")
            if getattr(w, "_opening_editor", False):
                raise Refused("The program is opening a session. Try again in a moment.")
            if (Path(w.config.get("backups_dir", "backups")) / "transcript_drafts" / f"{run}.json").exists():
                raise Refused("This session has edits that were not saved. Open it once on the PC first: it asks what to do with them.")
            self._let_go(keep=run)
            w._opening_editor = True
            try:
                ed = w._build_editor(row, row["recording_id"], minimised=True)
            finally:
                w._opening_editor = False
            self._opened.add(run)
        elif run in self._leaving:   # it was to be closed when it had stopped listening
            self._leaving.discard(run); self._opened.add(run)
        wav = Path(w.config.get("recordings_dir", "recordings")) / "processed_audio" / f"{ed.run['recording_id']}.wav"
        self._sounds[run] = str(wav) if wav.is_file() else ""
        ed.from_phone = True   # until this request is answered: nothing is asked on the PC
        return ed

    def _rolls(self, run):
        """The roll finder of this version: the one shown on the PC, else one of our own that is not shown. Never both at work."""
        from shiboken6 import isValid
        ed = self._editor(run)
        shown = getattr(ed, "_roll_finder", None)
        if shown is not None and isValid(shown) and shown.isVisible():
            self._drop_finder()
            d = shown
            if d.ctx.version() != getattr(d, "_seen_version", None):
                d._reload()
            return d
        mine = self._finder if self._finder is not None and isValid(self._finder) and self._finder_run == run else None
        if mine is None:
            self._drop_finder()
            mine = ed.roll_finder(quiet=True)
            if mine is None:
                raise Refused("No rolls were found in this session.", 404)
            self._finder, self._finder_run = mine, run
        elif mine.ctx.version() != getattr(mine, "_seen_version", None) or mine.ctx.overrides() != self._choices:
            mine._reload()   # lines or choices were changed on the PC meanwhile
        return mine

    def _keep(self, d):
        """What is saved now: another state at the next request was made on the PC."""
        if d is self._finder:
            self._choices = d.ctx.overrides()

    def hand_over(self, run):
        """v2.141: you take this session up on the PC: whether the phone had opened it. It no longer closes it."""
        mine = run in self._opened or run in self._leaving
        self._opened.discard(run); self._leaving.discard(run); return mine

    def _drop_finder(self):
        from shiboken6 import isValid
        d, self._finder = self._finder, None
        if d is not None and isValid(d):
            figures = getattr(d, "_progress_figures", None)
            if figures:
                d.ctx.save_progress(*figures)   # as its window does when it closes
            d.deleteLater()

    def _let_go(self, keep=""):
        """Closes the sessions the phone opened, saved, except those you took up on the PC."""
        if self._finder_run != keep:
            self._drop_finder()
        for ed in list(self.w._open_editors):
            run = ed.run["id"]
            if run in self._opened and run != keep:
                self._opened.discard(run)
                if ed._range_thread_on():   # v2.126: still listening: stopped, and closed when that is over
                    ed._range_worker.stop(); self._leaving.add(run); QTimer.singleShot(1000, self, lambda ed=ed, run=run: self._close_later(ed, run)); continue
                if ed.isMinimized():
                    ed.close()

    def _close_later(self, ed, run, tries=60):
        if ed not in self.w._open_editors or run not in self._leaving:
            self._leaving.discard(run); return   # closed already, or opened again from the phone
        if ed._range_thread_on():
            if tries:
                QTimer.singleShot(1000, self, lambda: self._close_later(ed, run, tries - 1))
        else:
            self._leaving.discard(run)
            if ed.isMinimized():
                ed.close()

    def finish(self):
        self.hush_pc(); self._drop_finder(); self._let_go()

    def _row(self, d, key):
        x = next((y for y in d.all_rows if y["key"] == key), None)
        if x is None:
            raise Refused("That row has changed since. The list was loaded again.", reload=True)
        return x

    @staticmethod
    def _main(d, x):
        """The roll a folder stands for, or the row itself."""
        return next((y for y in d.all_rows if y["key"] == x["main_key"]), x) if x.get("main_key") else x

    @staticmethod
    def _outcomes(x):
        from .roll_finder_dialog import DAMAGE_OUTCOMES, DM_OUTCOMES, OUTCOMES
        if x["type"] != "roll" or x["kind"] not in ("roll", "damage"):
            return []
        hits = {"pass": "Hit", "fail": "Miss"} if x["check"][0] in ("attack", "spell_attack") else {}   # v2.131
        return DAMAGE_OUTCOMES if x["kind"] == "damage" else DM_OUTCOMES if x["dm_attack"] else [(hits.get(v, t), v) for t, v in OUTCOMES]

    # ---- sessions ----
    def do_sessions(self, have=()):
        """have: the versions the phone keeps a copy of; each gets the stamp of its lines now."""
        from .session_list import ROLL_PROGRESS_KEY, format_day, parse_day, read_json, shown_title, sort_value
        runs = {}
        for r in self.db.all_runs():
            runs.setdefault(r["recording_id"], []).append(r)
        open_now = {e.run["id"] for e in self.w._open_editors}
        out = []
        for c in self.db.campaigns():
            rows = []
            for rec in self.db.recordings(c["id"]):
                mine = sorted(runs.get(rec["id"], []), key=lambda r: (r["id"] in open_now, r["reviewed_count"] or 0, r["created_at"] or ""), reverse=True)
                if not mine:
                    continue
                r = mine[0]; rolls = read_json(self.db.meta_get(ROLL_PROGRESS_KEY.format(r["id"])), None)
                rows.append({"run": r["id"], "title": shown_title(rec["display_title"], rec["filename"]), "lines": r["segment_count"] or 0, "reviewed": r["reviewed_count"] or 0,
                             "rolls": {"done": rolls.get("done"), "rows": rolls.get("rows")} if isinstance(rolls, dict) else None, "open": r["id"] in open_now, "versions": len(mine)})
                played = sort_value("played", rec) or ""   # v2.158: as the main window's Played column sorts
                rows[-1].update(played=played, day=format_day(played), guess=bool(played and not parse_day(rec["played_on"])), seconds=self._sound_seconds(rec["id"]))
                if r["id"] in list(have or ())[:50]:
                    rows[-1]["stamp"] = self._stamp(r["id"])
            if rows:
                out.append({"name": c["name"], "sessions": rows, "current": c["id"] == self.w.current_campaign_id})
        out.sort(key=lambda c: not c["current"])
        return {"campaigns": out}

    def _sound_seconds(self, recording):
        """How long the prepared sound of a session is; 0 when there is none."""
        try:
            with wave.open(str(Path(self.w.config.get("recordings_dir", "recordings")) / "processed_audio" / f"{recording}.wav")) as w:
                return round(w.getnframes() / w.getframerate())
        except (OSError, EOFError, wave.Error, ZeroDivisionError):
            return 0

    def _stamp(self, run):
        ed = next((e for e in self.w._open_editors if e.run["id"] == run), None)
        if ed is not None:
            rows = ed._rows_shared()
        else:
            row = self.db.run(run, "segments_json")
            rows = json.loads(row["segments_json"] or "[]")
        return stamp_of(((s.get("start") or 0, s.get("end") or 0, s.get("speaker_id"), s.get("text"), s.get("speaker_confirmed")) for s in rows), self.db.roll_overrides(run).items())

    def do_pack(self, run, head=False):
        """v2.146: all lines at once, for the phone to keep. head: only find its sound again (/small asks for it)."""
        ed = self._editor(run); path = self._sounds.get(run)
        if head:
            return {"sound": bool(path)}
        length, wav = 0.0, ""
        if path:
            try:
                with wave.open(path) as w:
                    length = w.getnframes() / w.getframerate()
                at = Path(path).stat(); wav = f"{at.st_size}-{int(at.st_mtime)}"
            except (OSError, EOFError, wave.Error):
                path = ""
        rows = [self._line(ed, s) for s in ed._rows_shared()]
        result("Phone page, taken along", f"{len(rows)} lines")
        return {"rows": rows, "speakers": self._speakers(ed), "sound": bool(path), "length": length, "wav": wav, "stamp": self._stamp(run), "matched": bool(ed._voice_found())}

    def do_leave(self):
        self.finish()
        return {}

    # ---- rolls ----
    def _show(self, d, x, depth, kids, below):
        from .roll_finder import check_label
        from .roll_finder_dialog import ADV, DM_EFFECTS, EFFECTS_LABEL, PLAYER_EFFECTS, ROLE_LABELS, _mix_up, read_as
        main = self._main(d, x)
        a, b = span(x, below)
        own = (main.get("event") or {}).get("added_key") or ""
        out = {"own": own, "turn": (d._initiative_of(x) or {}).get("key") or "", "key": x["key"], "main": main["key"], "type": x["type"], "depth": depth, "kids": len(kids), "time": d.fmt_time(min([x["start"]] + [k["start"] for k in below]))[:8], "at": float(x["start"]),
               "a": a, "b": b, "edit_id": x.get("edit_id"), "checked": bool(x.get("checked")), "reason": self._main(d, x).get("reason") or "", "number": bool(self._main(d, x).get("result")) or x["type"] == "taken", "left": sum(1 for k in below if k["type"] in ("roll", "taken") and not k.get("checked")),
               "note": x.get("odd") or "", "odd": bool(x["type"] == "roll" and _mix_up(x)), "flags": list(x.get("flags") or []), "added": bool((x.get("event") or {}).get("added_key"))}
        if x["type"] == "line":
            role = x.get("role")
            out.update(title=x["text"] if role == "check" else ROLE_LABELS.get(role, ""), said="" if role == "check" else x.get("text") or "", who=x.get("who") or "", read=x.get("read") or "")
        elif x["type"] == "taken":
            t = x["taken"]
            out.update(title="Damage taken", said=t["text"], who=x["target"] or "", read=f"takes {t['amount']}")
        else:
            r = x["result"]
            out.update(title="Damage taken" if x["dm_attack"] and x["kind"] == "damage" else "Damage" if x["kind"] == "damage" and not x["check_set"] and x["key"] != x["key0"] else check_label(x["check"]),
                       said=r["text"] if r else x["event"].get("ask_text") or "", who=x["character"] or x["player"] or "", read=read_as(r) if r else "no number said", sheet=x["info"].get("label") or "")
        if main["type"] in ("roll", "taken"):   # what can be set, on the roll the row stands for
            m, roll = main, main["type"] == "roll"
            kind = (out if m is x else {"title": "Damage taken" if roll and m["dm_attack"] and m["kind"] == "damage" else check_label(m["check"]) if roll else ""})["title"]
            can = {"who": whose(m)}
            if roll:
                can["kind"] = kind
                if self._outcomes(m):
                    can["outcome"] = {"now": m.get("outcome") or "", "guess": bool(m.get("outcome") and not m.get("manual")), "of": [[t, v] for t, v in self._outcomes(m)], "why": m.get("evidence") or ""}
                if m["kind"] == "roll" and not m["dm_attack"]:
                    can["adv"] = {"now": m.get("adv") or "", "of": [[t, v] for t, v in ADV]}
                if (m["kind"] in ("damage", "healing") or m["key"] == m["key0"] and m["check"][0] in ("attack", "spell_attack", "unknown", "damage")) and not m["dm_attack"]:
                    can["used"] = {"now": m.get("used") or "", "guess": "" if m.get("used") else m.get("used_suggest") or "", "of": self._used(d, m)}
            if m.get("side"):
                can["target"] = {"now": m.get("vs") or "", "guess": "" if m.get("vs") else m.get("vs_suggest") or ""}
                if m["side"] != "heal":
                    can["effect"] = {"now": m.get("effect") or "", "guess": "" if m.get("effect") else EFFECTS_LABEL.get(m.get("effect_suggest"), ""), "of": [[t or "Nothing", v] for t, v in (PLAYER_EFFECTS if m["side"] == "player" else DM_EFFECTS)]}
            if x.get("attack"):
                can["target"] = {"now": x.get("folder_vs") or "", "guess": "" if x.get("folder_vs") else x.get("folder_vs_suggest") or ""}
            out["can"] = can
            if m is not x and roll:
                out["read"] = out["read"] or read_as(m["result"] or {}) if m["result"] else "no number said"
        return out

    @staticmethod
    def _used(d, m):
        from . import roll_hints
        return ([n for n, _rx in roll_hints.HEAL_SOURCES] if m["kind"] == "healing" else []) + d._used_names([m])

    def _rows(self, d):
        """Every row in the order and folders of the roll finder's full list, whatever the list on the PC is filtered to."""
        ordered, parent, children = d._grouped(d.all_rows)
        rows = []
        for x in ordered:
            depth, p, seen = 0, parent.get(x["key"]), set()
            while p and p not in seen:
                seen.add(p); depth += 1; p = parent.get(p)
            rows.append(dict(self._show(d, x, depth, children.get(x["key"]) or [], d._descend(x, children)), parent=parent.get(x["key"], "")))
        self._keep(d)
        return rows

    def _all(self, d):
        """The rolls for the phone. When it says which answer it has (has), only what is different since: a tick is then 1 KB, not 300."""
        if self._quiet:
            self._keep(d); return {}
        rows, names = self._rows(d), self._names(d)
        pct, done, of = getattr(d, "_progress_figures", (0, 0, 0))
        was, run = self._sent, d.ctx.run_id
        now = {"n": was["n"] + 1, "run": run, "rows": {r["key"]: r for r in rows}, "order": [r["key"] for r in rows], "names": names}
        self._sent = now
        out = {"n": now["n"], "progress": {"pct": pct, "done": done, "of": of}}
        if self._has != was["n"] or was["run"] != run or not was["n"]:
            return dict(out, rows=rows, **names)
        out["changed"] = [r for r in rows if was["rows"].get(r["key"]) != r]
        if now["order"] != was["order"]:
            out["order"] = now["order"]
        return dict(out, **({} if names == was["names"] else names))

    def _names(self, d):
        """What the boxes of a roll can be set to."""
        from .roll_finder import DM_CHOICES, check_choices
        return {"people": d._who_names(), "kinds": in_order([label for label, _c in check_choices() + DM_CHOICES]), "targets": sorted(set(d._target_names) | {x["vs"] for x in d.all_rows if x.get("vs")}, key=str.casefold),
                "sound": bool(self._sounds.get(d.ctx.run_id))}

    def do_rolls(self, run):
        d = self._rolls(run)
        once("Phone page, rolls", f"run={run}")
        return self._all(d)

    def _tick(self, d, x, on, opened):
        """✓ as in the window: what is ticked with a folder is the window's own rule, for the folder as it stands on the phone."""
        kept = d._parent, d._children, d._expanded
        _o, d._parent, d._children = d._grouped(d.all_rows)
        d._expanded = {x["key"]} if opened else set()
        try:
            rows = d._with_rows_under(x)
        finally:
            d._parent, d._children, d._expanded = kept
        d._set_checked(rows, bool(on))

    def do_tick(self, run, key, on=True, opened=False):
        d = self._rolls(run)
        self._tick(d, self._row(d, key), on, opened)
        return self._all(d)

    def do_mark(self, run, key, value, reason="", opened=False):
        """No roll, Ignore, Pass…, and ticked: one step for undo (the keys N, I, P and F)."""
        d = self._rolls(run); x = self._row(d, key); m = self._main(d, x)
        self._allowed(m, value)
        with d._one_step("a roll marked on the phone"):
            d._set_outcome(m["key"], value, reason=str(reason)[:NOTE_LONGEST])
            self._tick(d, x, True, opened)
        return self._all(d)

    def _allowed(self, m, value):
        if value not in [v for _t, v in self._outcomes(m)]:
            raise Refused("That does not fit this row.")

    def do_set(self, run, key, field, value):
        """One box of a row: who, kind, outcome, adv, target, effect or used."""
        d = self._rolls(run); x = self._row(d, key); m = self._main(d, x); value = str(value or "").strip()[:200]; offer = None
        roll = m["type"] == "roll"
        if m["type"] not in ("roll", "taken"):
            raise Refused("There is nothing to set on this row.")
        if field == "who":
            offer = self._who(d, m, value)
        elif field == "kind" and roll:
            from .roll_finder import DM_CHOICES, check_choices
            if value not in [t for t, _c in check_choices() + DM_CHOICES]:
                raise Refused("That kind of roll is not on the list.")
            d._set_field(m["key"], "check", value)
        elif field == "outcome" and roll:
            self._allowed(m, value); d._set_outcome(m["key"], value, reason="")
        elif field == "adv" and roll and m["kind"] == "roll" and not m["dm_attack"] and value in ("", "adv", "dis", "both"):
            d._set_adv(m["key"], value)
        elif field == "used" and roll and not m["dm_attack"]:
            d._set_field(m["key"], "used", value)
        elif field == "target" and x.get("attack"):
            d._set_folder_target(x, value)
        elif field == "target" and m.get("side"):
            d._set_combat(m["key"], "target", value, m.get("vs", ""))
        elif field == "effect" and m.get("side") in ("player", "dm") and value in ("",) + EFFECTS:
            d._set_combat(m["key"], "effect", value, m.get("effect", ""))
        else:
            raise Refused("That does not fit this row.")
        if getattr(d, "_behind", False):
            d._rebuild()   # the phone shows no box of its own that could be right while the row is not
        return dict(self._all(d), offer=offer)

    def _who(self, d, m, name):
        """Who, and when the line itself has another speaker: that correction, offered (the window puts it in its lines panel to be applied)."""
        from .roll_walk import listed_name
        waiting = dict(d._speaker_edits)
        d._set_who(m["key"], listed_name(name, d._who_names()))
        new = {k: v for k, v in d._speaker_edits.items() if waiting.get(k) != v}
        if not new:
            return None
        d._speaker_edits = waiting; d.apply_btn.setEnabled(bool(d._edits or waiting))
        if not (d._edits or waiting):
            d._show_context(d.table.currentRow(), keep=True)   # its lines panel said "(Apply)"
        eid, sid = next(iter(new.items())); line = next(s for s in d.segments if s["_edit_id"] == eid)
        return {"id": eid, "text": line.get("text", ""), "was": line.get("speaker_id") or "", "speaker": sid, "from_name": d.ctx.who(line.get("speaker_id") or "") or "nobody", "to_name": d.ctx.who(sid), "reviewed": bool(line.get("speaker_confirmed"))}

    def do_folder(self, run, key, under=""):
        """A row taken out of its folder, or put in the folder of another roll. Only how they are shown."""
        d = self._rolls(run); x = self._row(d, key)
        if under:
            up, seen = under, set(); parent = d._grouped(d.all_rows)[1]
            while up and up not in seen:
                if up == key:
                    raise Refused("A row cannot be in its own folder.")
                seen.add(up); up = parent.get(up)
        d._bulk([self._row(d, under), x], "group") if under else d._bulk([x], "ungroup")
        return self._all(d)

    def do_twins(self, run, key):
        """The rolls that may be this one said again, and which of the two would be kept."""
        from .roll_finder import check_label
        from .roll_finder_dialog import read_as
        d = self._rolls(run); m = self._main(d, self._row(d, key))
        if m["type"] != "roll" or m.get("outcome") in ("ignore", "none"):
            return {"rows": [], "next": None}
        return {"next": self._next(d, m), "rows": [{"key": y["key"], "main": m["key"], "keep": d._fuller(m, y)[0]["key"], "time": d.fmt_time(y["start"])[:8], "here": d.fmt_time(m["start"])[:8], "a": float(y["start"]), "b": float(y["end"]),
                          "what": f"{check_label(y['check'])}, {read_as(y['result'] or {}) or 'no number'}, {y.get('character') or y.get('player') or 'nobody'}", "said": (y["result"] or {}).get("text") or ""} for y in d.twins(m) if y["type"] == "roll"]}

    def _next(self, d, m):
        """The attack this one set off (matching dice of an orb that leaps), when it is not in its folder yet."""
        from .roll_finder_dialog import read_as
        n = d.next_attack(m)
        if n is None:
            return None
        y, seg = n["row"], n["line"]
        out = {"rule": n["rule"], "said": n["leap"].get("text") or "", "time": d.fmt_time(n["leap"]["start"])[:8], "folder": n["head"]["key"], "at": float(n["leap"]["start"]), "row": None, "line": None}
        if y is not None:
            out["row"] = {"time": d.fmt_time(y["start"])[:8], "read": read_as(y["result"] or {}) or "no number", "target": y.get("vs") or y.get("vs_suggest") or "", "said": (y["result"] or {}).get("text") or "", "a": float(y["start"]), "b": float(y["end"])}
        elif seg is not None:
            out["line"] = {"id": seg["_edit_id"], "time": d.fmt_time(seg["start"])[:8], "said": seg.get("text") or ""}
        return out

    def do_take_next(self, run, key, yes=True):
        d = self._rolls(run); m = self._main(d, self._row(d, key))
        if not yes:
            d.no_next(m); self._keep(d)
            return dict(self._all(d), at=key)
        try:
            at = d.take_next(m)
        except ValueError as exc:
            raise Refused(str(exc), reload=True) from None
        return dict(self._all(d), at=at)

    def do_merge_rolls(self, run, key, other, keep=""):
        """One roll that was said twice. keep: the one that counts; without it the one with more in it."""
        d = self._rolls(run); a, b = (self._main(d, self._row(d, k)) for k in (key, other))
        first, again = (a, b) if keep == a["key"] else (b, a) if keep == b["key"] else d._fuller(a, b) if a["type"] == b["type"] == "roll" else (a, b)
        try:
            d.merge_rolls(first, again)
        except ValueError as exc:
            raise Refused(str(exc)) from None
        return dict(self._all(d), at=first["key"])

    def do_two_rolls(self, run, key, other):
        """They are two rolls: not asked about again."""
        d = self._rolls(run); d.not_same(self._main(d, self._row(d, key)), self._main(d, self._row(d, other))); self._keep(d)
        return {}

    def do_undo_roll(self, run):
        d = self._rolls(run)
        now = dict(d.ctx.overrides())
        if not any(v not in (None, "") for v in now.values()) and not d._steps.newest(now, d.ctx.override_times()):
            raise Refused("Nothing to undo.")
        d._undo_choice()
        return self._all(d)

    # ---- possible rolls, and a roll of your own ----
    def _possible(self, d):
        """The possible rolls, worked out once for the lines and choices as they are."""
        now = (d.ctx.run_id, d.ctx.version(), d.ctx.overrides())
        if self._cands[0] != now:
            self._cands = (now, d._possible_list())
        return self._cands[1]

    def _candidates(self, d):
        return sorted(self._possible(d), key=lambda c: (bool(c.get("less")), float(c["start"])))

    def do_possible(self, run):
        from .roll_finder_dialog import why_with_ask
        d = self._rolls(run); out = []
        for c in self._candidates(d):
            asked = c.get("trigger_start")
            out.append({"key": c["key"], "time": d.fmt_time(c["start"])[:8], "a": float(c["start"]), "b": float(c["end"]), "ask": min(float(asked), c["start"]) if asked is not None else max(0.0, c["start"] - 12),
                        "who": c.get("who") or (d.ctx.who(c["speaker_id"]) if c.get("speaker_id") else ""), "number": c.get("total") if c.get("second") else c.get("number"), "guessed": bool(c.get("unsaid")), "kind": c.get("probably") or "", "said": c.get("text") or "",
                        "why": why_with_ask(c, d.fmt_time), "less": bool(c.get("less")), "edit_id": c.get("edit_id")})
        self._keep(d)
        return dict(self._names(d), rows=out)

    def do_dismiss(self, run, key):
        d = self._rolls(run)
        c = next((c for c in self._possible(d) if c["key"] == key), None)
        if c is None:
            raise Refused("That one is no longer on the list.", reload=True)
        d._dismiss_possible(c); d.overrides = dict(d.ctx.overrides()); self._keep(d)
        if self._quiet:
            return {}
        return self.do_possible(run)

    # The Add / Edit roll window itself, filled in from the phone and never shown: what each kind of roll keeps, and how, is its own rule.
    TEXTS = ("check", "who", "note", "why", "adv", "outcome", "target", "used", "effect", "cause", "extra_from", "found", "damage_type", "after", "cover", "taken_as")
    NUMBERS = ("total", "damage", "ac", "dc", "extra_damage", "nat", "die", "dice", "other_die")
    SLOTS = ("ask", "intent", "roll", "leap", "target", "result")

    def _form(self, d, key, edit_id, candidate, fill=None, after=""):
        """The window for a row (edit), a possible roll or a line (add), as the PC opens it. after: the attack that set this one off."""
        by_id = {s.get("_edit_id"): s for s in d.segments}
        if key:
            x = self._row(d, key); main, _head = d._folder_main(x); own = d._own_key(main)
            if main["type"] != "roll":
                raise Refused("Damage taken that was found has no such window. Set its boxes here, or add a roll on its line.")
            seg = by_id.get(d._added.get(own, {}).get("edit_id") if own else main.get("edit_id")) or by_id.get(x.get("edit_id"))
            ways = {"key": own} if own else {"edit_row": x}
        elif candidate:
            c = next((c for c in self._possible(d) if c["key"] == candidate), None)
            if c is None:
                raise Refused("That one is no longer on the list.", reload=True)
            seg, guess = d._possible_guess(c); ways = {"guess": guess}
        else:
            seg, ways = by_id.get(edit_id), {}
            n = d.next_attack(self._main(d, self._row(d, after))) if after else None
            if n and n["line"] is not None and n["line"]["_edit_id"] == edit_id:
                ways = {"guess": d.next_guess(n)}
        if seg is None:
            raise Refused("That line is no longer in the transcript.", reload=True)
        f = d._roll_form(seg, fill=fill, **ways)
        f["dlg"].deleteLater()
        return dict(f, seg=seg, own=ways.get("key"), editing_found="edit_row" in ways)

    def do_form(self, run, key="", edit_id="", candidate="", after=""):
        """What the window opens with, and what each kind of roll has fields and lines for."""
        from .manual_roll import LABELS, family, manual_check, type_names
        d = self._rolls(run); f = self._form(d, key, edit_id, candidate, after=after); dlg = f["dlg"]
        a = dict(f["opened"] or f["existing"], note_auto=dlg.auto_note.isChecked()); editing = bool(f["own"] or f["editing_found"])
        if not editing and len(a.get("lines") or {}) < 2:
            a["lines"] = dict(d._guess_lines(f["seg"], a.get("check"), None, a.get("used") or "", a.get("who") or ""), **(a.get("lines") or {}))
        kinds = type_names(f["custom"])
        if a.get("check") and a["check"] not in kinds:
            kinds.insert(0, a["check"])
        families = {k: family(manual_check(k)) for k in kinds}
        self._keep(d)
        return dict(self._names(d), a=a, goes_on=self._goes_on(d, f["seg"]), kinds=kinds, families=families, labels={fam: {k: v for k, v in LABELS.get(fam, LABELS["check"]).items() if v} for fam in set(families.values())},
                    said=f["seg"].get("text") or "", at=float(f["seg"]["start"]), end=float(f["seg"]["end"]), edit_id=f["seg"]["_edit_id"], editing=editing, own=f["own"] or "", used=self._used_lines(d, f),
                    attacks=[[dlg.link.itemText(i), dlg.link.itemData(i)] for i in range(1, dlg.link.count())], less=self._less(set(families.values())), again=self._again(d, dlg, a), down=dlg._down(str(a.get("who") or "")))

    @staticmethod
    def _less(families):
        """What each kind of roll keeps under More, and its lists, so the phone shows what the window shows."""
        from .manual_roll import CONDITIONS, COVER, DAMAGE_TYPES, UNDER_MORE, added_ways, again_ways
        from .roll_hints import HEAL_SOURCES
        return {"more": {f: sorted(UNDER_MORE.get(f, ())) for f in families}, "again": {f: again_ways(f) for f in families}, "adds": {f: added_ways(f) for f in families}, "types": list(DAMAGE_TYPES),
                "after": list(CONDITIONS), "cover": [[f"{k} (+{v} AC)" if k else "None", k] for k, v in COVER.items()], "heals": [n for n, _rx in HEAL_SOURCES]}

    @staticmethod
    def _again(d, dlg, a):
        """“Oh, I have lucky” near the number: {"how", "line", "text"}, or None."""
        if a.get("rerolls") or a.get("again") or not getattr(dlg, "_hint", None):
            return None
        how, s = dlg._hint
        return {"how": how, "line": s.get("_edit_id"), "text": f"{d.fmt_time(float(s['start']))[:8]} “{str(s.get('text') or '').strip()[:80]}”"}

    @staticmethod
    def _goes_on(d, seg):
        """What can set off another attack, so the phone offers that line only then: every name, who has which, and what was said around the line."""
        from .follow_on import known
        by = {who: [r["name"] for r in d.follow_rules("", who)] for who in d.ctx.people()}
        return {"names": sorted({v["name"] for v in known(d.spells).values()} | {n for v in by.values() for n in v}), "by": {k: v for k, v in by.items() if v}, "said": [r["name"] for r in d.follow_rules("", "", seg)]}

    @staticmethod
    def _used_lines(d, f):
        """{line id: which other roll it is part of}, so a line is not given to two rolls by accident."""
        by_key = {x["key"]: x for x in d.all_rows}; _o, parent, _c = d._grouped(d.all_rows)
        mine = (f["found"] or {}).get("scene") if f["editing_found"] else None
        out = {}
        for x in d.all_rows:
            own = (x.get("event") or {}).get("added_key")
            if not x.get("edit_id") or x.get("outcome") in ("ignore", "none") or f["own"] and own == f["own"] or mine and mine in (x["key"], x.get("scene")) or f["editing_found"] and x is f["found"]:
                continue
            top, seen = x["key"], set()
            while parent.get(top) and top not in seen:
                seen.add(top); top = parent[top]
            h = by_key.get(top, x)
            if x.get("role") == "check":
                continue   # the folder itself, not a line of it
            from .roll_finder import check_label
            name = h["text"] if h.get("role") == "check" else "Damage taken" if h["type"] == "taken" else check_label(h["check"]) if h["type"] == "roll" else h.get("text") or ""
            out.setdefault(x["edit_id"], f"{d.fmt_time(h['start'])[:8]} {name}, {h.get('who') or h.get('character') or h.get('player') or h.get('target') or ''}".rstrip(", "))
        return out

    def do_guess(self, run, edit_id, kind, used="", who=""):
        """The parts the lines around this one seem to have, for this kind of roll."""
        d = self._rolls(run); seg = next((s for s in d.segments if s.get("_edit_id") == edit_id), None)
        if seg is None:
            raise Refused("That line is no longer in the transcript.", reload=True)
        return {"lines": d._guess_lines(seg, str(kind or "")[:60], None, str(used or "")[:100], str(who or "")[:100])}

    def _filled(self, d, before, a):
        """The fields from the phone over what the window opened with; a field left empty is cleared."""
        if not isinstance(a, dict):
            raise Refused("That could not be read.", 400)
        out = dict(before)
        for k in self.TEXTS:
            if k in a:
                out[k] = str(a[k] or "").strip()[:NOTE_LONGEST if k in ("note", "why", "found") else 300]
        for k in self.NUMBERS:
            if k in a:
                try:
                    out[k] = None if a[k] in (None, "") else int(a[k])
                except (TypeError, ValueError):
                    raise Refused("A number was expected.") from None
                if out[k] is not None and not -99 <= out[k] <= 999:
                    raise Refused("That number is too large.")
        for k in ("shield", "half", "estimated", "crit", "temp", "note_auto", "while_down"):
            if k in a:
                out[k] = bool(a[k])
        self._filled_parts(d, a, out)
        if "link_to" in a:
            out["link_to"] = None if a["link_to"] in (None, "") else float(a["link_to"])
        if isinstance(a.get("lines"), dict):
            here = {s.get("_edit_id") for s in d.segments}
            lines = {k: v for k, v in a["lines"].items() if k in self.SLOTS and v in here}
            damage = [v for v in a["lines"].get("damage") or [] if v in here][:2]
            out["lines"] = dict(lines, **({"damage": damage} if damage else {}))
        if out.get("adv") not in ("", None, "adv", "dis", "both") or out.get("outcome") not in ("", None, "pass", "fail") or out.get("nat") not in (None, 1, 20) or out.get("effect") not in ("", None) + EFFECTS or out.get("taken_as") not in ("", None, "half", "double", "none"):
            raise Refused("That could not be read.", 400)
        if not out.get("check"):
            raise Refused("Choose what kind of roll it was.")
        return {k: v for k, v in out.items() if v not in (None, "")}

    def _filled_parts(self, d, a, out):
        """v2.131: rolled again, what was added and the other side's rolls: small tables, checked box by box."""
        here = {s.get("_edit_id") for s in d.segments}
        def number(v):
            if v in (None, ""):
                return None
            if not str(v).strip().lstrip("-").isdigit() or not -99 <= int(v) <= 999:
                raise Refused("A number was expected.")
            return int(v)
        words, line = lambda v: str(v or "").strip()[:100], lambda v: v if v in here else ""
        try:
            if "rerolls" in a:
                out["rerolls"] = [{"total": number(x.get("total")), "nat": number(x.get("nat")), "was": x.get("was") if x.get("was") in ("bad", "good") else "", "line": line(x.get("line"))} for x in (a["rerolls"] or [])[:3]]
            if "again" in a:
                out["again"] = {"how": words((a["again"] or {}).get("how")), "line": line((a["again"] or {}).get("line"))}
            if "added_to" in a:
                out["added_to"] = {"what": words((a["added_to"] or {}).get("what")), "amount": number((a["added_to"] or {}).get("amount"))}
            if "against" in a:
                out["against"] = [{"total": number(x.get("total")), "adv": x.get("adv") if x.get("adv") in ("adv", "dis", "both") else "", "by": words(x.get("by")), "line": line(x.get("line"))} for x in (a["against"] or [])[:3]]
        except (AttributeError, TypeError, ValueError):
            raise Refused("That could not be read.", 400) from None
        for k in ("rerolls", "against"):
            if k in a:
                out[k] = [x for x in out[k] if any(v not in (None, "") for v in x.values())]
        for k in ("again", "added_to"):
            if k in a:
                out[k] = {n: v for n, v in out[k].items() if v not in (None, "")}

    def do_resists(self, run, name, kind=""):
        """What your books say of a creature and a type of damage, as the window on the PC shows it."""
        d = self._rolls(run); self._keep(d)
        from .roll_form import resists
        return {"said": resists(d._creature(str(name or "")[:100]), str(name or "")[:100], str(kind or "")[:40])}

    def do_say(self, run, a):
        """The note as it would be written from these boxes."""
        from .manual_roll import compose_note
        d = self._rolls(run); self._keep(d)
        return {"note": compose_note(self._filled(d, {}, dict(a if isinstance(a, dict) else {}, lines={})))}

    # ---- everybody's initiative (v2.131): the table of the PC ----
    def do_initiative(self, run, key="", edit_id=""):
        d = self._rolls(run); seg = next((s for s in d.segments if s.get("_edit_id") == edit_id), None)
        if not key and seg is None:
            raise Refused("That line is no longer in the transcript.", reload=True)
        t = d.initiative_table(self._row(d, key) if key else None, seg); self._keep(d)
        by = {s["_edit_id"]: s for s in t["lines"]}
        told = lambda s: {"id": s["_edit_id"], "time": d.fmt_time(float(s["start"]))[:8], "a": float(s["start"]), "b": float(s["end"]), "who": d.ctx.who(s.get("speaker_id", "")) if s.get("speaker_id") else "", "text": str(s.get("text") or "").strip()}
        return dict(self._names(d), dex={n: d._dex_of(n) for n in dict.fromkeys([r["name"] for r in t["rows"] if r["name"]])}, title=t["title"], ask=told(by[t["ask"]]) if t["ask"] in by else None, rows=[dict(r, said=told(by[r["line"]]) if r.get("line") in by else None) for r in t["rows"]],
                    heard=[dict(told(s), number=n, nat=nat) for s, n, nat in t["heard"]])

    def do_save_initiative(self, run, rows, key="", edit_id=""):
        """rows: [{key, name, total, nat, adv, line, npc}] as the table of the PC saves them."""
        d = self._rolls(run); seg = next((s for s in d.segments if s.get("_edit_id") == edit_id), None)
        if not key and seg is None or not isinstance(rows, list) or len(rows) > 40:
            raise Refused("That could not be read.", 400)
        t = d.initiative_table(self._row(d, key) if key else None, seg); known, here, out = {r.get("key") for r in t["rows"]} - {None}, {s.get("_edit_id") for s in d.segments}, []
        for r in rows:
            total = r.get("total") if isinstance(r, dict) else "?"
            if total not in (None, "") and not (str(total).lstrip("-").isdigit() and -9 <= int(total) <= 60):
                raise Refused("A number from -9 to 60 was expected.")
            out.append({"key": r.get("key") if r.get("key") in known else "", "name": str(r.get("name") or "").strip()[:100], "total": None if total in (None, "") else int(total), "nat": r.get("nat") if r.get("nat") in (1, 20) else None,
                        "adv": r.get("adv") if r.get("adv") in ("adv", "dis", "both") else "", "line": r.get("line") if r.get("line") in here else "", "npc": bool(r.get("npc"))})
        for r, given in zip(out, rows):
            r["first"], r["group"] = bool(given.get("first")), bool(given.get("group"))
            try:
                r["joined"] = float(given["joined"]) if given.get("joined") else None
            except (TypeError, ValueError):
                raise Refused("That could not be read.", 400) from None
            r["after"] = str(given["after"])[:100] if r["npc"] and given.get("after") is not None else None
        d.save_initiative(t, {"ask": t["ask"], "rows": out})
        return self._all(d)

    def do_save(self, run, a, key="", edit_id="", candidate="", how="", under=""):
        """Saves a roll as the window does. When there is a row on the line already, that is asked on the phone (how)."""
        from .manual_roll import unkept_fields
        from .roll_finder import check_label
        from .roll_finder_dialog import damage_total, read_as
        if how not in ("", "fill", "replace", "add"):
            raise Refused("That could not be read.", 400)
        d = self._rolls(run); first = self._form(d, key, edit_id, candidate); fill = self._filled(d, first["opened"] or first["existing"], a)
        v = self._form(d, key, edit_id, candidate, fill=fill)["dlg"].values(); found = first["found"]
        if found is not None and not first["own"] and not first["editing_found"] and not how:
            r = found.get("result") or {}
            same = v.get("total") in (None, r.get("total"), damage_total(r)) and not unkept_fields(v, first["opened"] or {})
            raise Refused(f"There is a row on this line already: {check_label(found['check'])}, {read_as(r) or 'no number'}, {found.get('character') or found.get('player') or 'no one'}.",
                          ask=([["Fill in that row", "fill"]] if same else []) + [["Replace it", "replace"], ["Add beside it", "add"]])
        had = set(d._added)
        d._save_roll(v, first["seg"], first["own"], first["existing"], found, first["custom"], editing_found=first["editing_found"], opened=first["opened"], how=how or None)
        new = first["own"] or next(iter(set(d._added) - had), "")
        find = lambda rows: next((r["key"] for r in rows if new and r["own"] == new), "") or (key if any(r["key"] == key for r in rows) else "")
        at = find(self._rows(d))
        if under and at and under != at:
            d._bulk([self._row(d, under), self._row(d, at)], "group")
        return dict(self._all(d), at=at)

    def do_remove(self, run, own):
        """A roll you added is taken away; Undo brings it back."""
        d = self._rolls(run)
        if own not in d._added:
            raise Refused("That roll is no longer there.", reload=True)
        d._drop_added(own)
        return self._all(d)

    # ---- the whole session at a glance ----
    def do_table(self, run):
        """Every roll in one table: what counts, what does not and why, and what may be the same roll twice."""
        from .roll_table import table
        d = self._rolls(run); why = {x["key"]: x.get("reason") for x in d.all_rows if x.get("reason")}
        rows = table([dict(r, reason=why.get(r["key"]) or r.get("reason")) for r in d.log_rows()]); self._keep(d)
        for r in rows:
            r["time"] = d.fmt_time(r["at"])[:8]
        return {"rows": rows}

    def do_stats(self, run):
        """The Stats tab of the Session summary, and what is behind each number."""
        from .roll_finder import DM_ROW, combat_log, session_stats, ticked_of
        from .roll_finder_dialog import STAT_VIEWS, SUMMARY_COLS, summary_label
        from .roll_table import behind
        d = self._rolls(run); rows = d.log_rows(); stats, ticks, fights = session_stats(rows), ticked_of(rows), combat_log(rows); self._keep(d)
        people = sorted(stats, key=lambda w: (w == DM_ROW, w.casefold())); titles = {k: summary_label(label) for k, label in SUMMARY_COLS}
        when = lambda x: d.fmt_time(x["start"])[:8]
        return {"people": [[w, d._dm_label() if w == DM_ROW else w, *ticks.get(w, (0, 0))] for w in people], "ticked": ticks[None],
                "views": [[name, [[k, titles[k]] for k in (keys or [])]] for name, keys in STAT_VIEWS if keys], "numbers": {w: {k: n for k, n in s.items() if n} for w, s in stats.items()}, "behind": behind(rows),
                "kills": [[when(x), f"{x['killer']} killed {x['target']}"] for x in fights["kills"]], "falls": [[when(x), f"{x['who']} {'died' if x['what'] == 'died' else 'went down'} ({x['cause']})"] for x in fights["falls"]],
                "dealt": sorted(([who, target, n] for (who, target), n in fights["damage_by_target"].items()), key=lambda x: -x[2])}

    # ---- the text ----
    LISTS = (("all", "All lines"), ("open", "Not Reviewed yet"), ("first", "Most doubtful, not Reviewed"), ("words", "Reviewed, words doubtful"), ("voices", "Unsure who speaks"))

    def _listed(self, ed, which):
        """The ids of the lines in one of the lists, None for all: the lists of the editor's own Show."""
        if which == "open":
            return {s["_edit_id"] for s in ed._rows_shared() if not s["speaker_confirmed"]}
        if which == "first":
            return ed._check_groups()["first"]
        if which == "words":
            return ed._words_to_check()
        if which == "voices":
            return ed._voice_key_rows()
        return None

    @staticmethod
    def _line(ed, s):
        from .transcript_editor import fmt_time
        return {"id": s["_edit_id"], "time": fmt_time(s["start"])[:8], "a": s["start"], "b": s["end"], "speaker": s["speaker_id"], "who": ed._who(s["speaker_id"]) if s["speaker_id"] else "", "text": s["text"], "reviewed": bool(s["speaker_confirmed"]),
                **({"guess": [[sid, who, round(100 * score)] for sid, who, score in guess]} if (guess := ed.voice_guesses_of(s)) else {})}

    def _speakers(self, ed):
        return [[sid, ed._who(sid)] for sid in ed._speaker_ids()]

    def do_lines(self, run, which="all", start=0, at=None, find="", who="", every=False):
        """A page of lines. at: the page from this second on; find: only lines with these words; who: one speaker's, "-" for lines with nobody.
        every: all of them at once, only what choosing them needs."""
        ed = self._editor(run)
        rows, wanted, find = ed._rows_shared(), self._listed(ed, which), str(find or "").strip().casefold()
        rows = [s for s in rows if (wanted is None or s["_edit_id"] in wanted) and (not find or find in s["text"].casefold())]
        counts = {}
        for s in rows:
            counts[s["speaker_id"] or "-"] = counts.get(s["speaker_id"] or "-", 0) + 1
        if who:
            rows = [s for s in rows if (s["speaker_id"] or "-") == who]
        if every:
            return {"rows": [{"id": s["_edit_id"], "speaker": s["speaker_id"] or "", "reviewed": bool(s["speaker_confirmed"])} for s in rows]}
        start = max(0, int(start))
        if at is not None:
            start = next((i for i, s in enumerate(rows) if s["end"] > float(at)), max(0, len(rows) - 1))
        return {"rows": [self._line(ed, s) for s in rows[start:start + PAGE_OF_LINES]], "start": start, "of": len(rows), "speakers": self._speakers(ed), "lists": [list(x) for x in self.LISTS], "sound": bool(self._sounds.get(run)), "counts": counts, "matched": bool(ed._voice_found())}

    def do_around(self, run, at, before=12, after=35):
        ed = self._editor(run); at = float(at); a, b = at - min(300.0, float(before)), at + min(300.0, float(after))
        return {"rows": [self._line(ed, s) for s in ed._rows_shared() if a <= s["start"] <= b][:150], "speakers": self._speakers(ed)}

    def _still(self, ed, id, before, was):
        """The line's row, when it is as the phone showed it. Otherwise nothing is changed and the phone shows how it is now."""
        row = ed._row_for_edit_id(id)
        if row < 0:
            raise Refused("That line is gone: it was split, merged or removed. The list was loaded again.", reload=True)
        now = ed._row_segment(row)
        if now["text"] != str(before).strip() or (now["speaker_id"] or "") != (was or ""):
            raise Refused("This line was changed on the PC meanwhile. Nothing was changed; it is shown as it is now.", line=self._line(ed, now))
        return row

    def _lines_after(self, ed, id):
        row = ed._row_for_edit_id(id)
        return {"line": self._line(ed, ed._row_segment(row)) if row >= 0 else None}

    def do_line(self, run, id, before, was="", text=None, speaker=None, reviewed=None, start=None, end=None):
        """Words, speaker and Reviewed of one line. before and was: the words and speaker the phone showed."""
        ed = self._editor(run); self._still(ed, id, before, was)
        text = None if text is None else " ".join(str(text).split())
        if text == "":
            raise Refused("A line needs words. Use Delete to take it out.")
        if speaker and speaker not in ed._speaker_ids():
            raise Refused("That speaker is not in this session.")
        words = {id: text} if text is not None and text != str(before).strip() else {}
        people = {id: speaker} if speaker is not None and speaker != (was or "") else {}
        try:
            n = ed.apply_line_changes(words, speakers=people, where="Phone", ask=False) if words or people else 0
        except ValueError as exc:
            raise Refused(str(exc)) from None
        if start is not None and end is not None and not words.get(id, "").count("|"):
            try:
                n += bool(ed.set_line_times(id, start, end))
            except (TypeError, ValueError) as exc:
                raise Refused(str(exc)) from None
        if reviewed is not None:
            ed.set_line_reviewed(id, bool(reviewed))
        return dict(self._lines_after(ed, id), changed=n, split=bool(words) and ("|" in text or "{" in text))

    def do_many(self, run, was, speaker=None, reviewed=None):
        """v2.148: a speaker and / or the Reviewed tick for the lines you chose, one undo step. was: {the speaker the phone showed: [lines]}; a line that has
        another speaker now, or is gone, is left and told."""
        ed = self._editor(run)
        if not isinstance(was, dict) or any(not isinstance(v, list) for v in was.values()) or speaker is None and reviewed is None:
            raise Refused("That could not be read.", 400)
        if speaker and speaker not in ed._speaker_ids():
            raise Refused("That speaker is not in this session.")
        now = {s["_edit_id"]: s["speaker_id"] or "" for s in ed._rows_shared()}
        chosen = [(str(i), sid) for sid, ids in was.items() for i in ids]; good = [i for i, sid in chosen if now.get(i) == sid]; left = [i for i, sid in chosen if now.get(i) != sid]
        nobody = sum(1 for i in good if not now[i]) if reviewed and speaker is None else 0
        try:
            n = ed.change_many(good, speaker, reviewed)
        except ValueError as exc:
            raise Refused(str(exc)) from None
        result("Phone page, several lines", f"{n} changed", f"{len(left)} left")
        return {"changed": n, "left": left, "nobody": nobody}

    ROLES = ("Unknown", "Player", "DM", "Guest", "Background")

    def do_speakers(self, run):
        """v2.148: who each speaker of this session is, with a few lines to hear, and the campaign's people."""
        ed = self._editor(run); lines, out = {}, []
        for s in ed._rows_shared():
            lines.setdefault(s["speaker_id"] or "", []).append(s)
        for sid in ed._speaker_ids():
            m, mine = ed.speaker_map.get(sid) or {}, lines.get(sid, [])
            hear = sorted(sorted((s for s in mine if s["end"] - s["start"] <= 15), key=lambda s: s["start"] - s["end"])[:4], key=lambda s: s["start"])
            out.append({"id": sid, "name": ed._who(sid), **{k: m.get(k) or "" for k in ("player", "player_nicknames", "character")}, "role": m.get("role") or "Unknown",
                        "lines": len(mine), "reviewed": sum(1 for s in mine if s["speaker_confirmed"]), "hear": [self._line(ed, s) for s in hear]})
        people = [{"player": p["player"], "role": p["role"], "player_nicknames": p["nicknames"], "character": p["character"] if p["role"] in ("Player", "Guest") else ""} for p in ed._people if not p["hidden"]]
        return {"rows": out, "nobody": len(lines.get("", ())), "people": people, "roles": list(self.ROLES)}

    def do_speaker(self, run, id="", values=None):
        """Who this speaker is; id "": somebody new. Every line of the speaker shows the name."""
        ed = self._editor(run)
        if not isinstance(values, dict) or not set(values) <= {"role", "player", "player_nicknames", "character"} or values.get("role", "Unknown") not in self.ROLES:
            raise Refused("That could not be read.", 400)
        values = {k: " ".join(str(v or "").split())[:80] for k, v in values.items()}
        if id and id not in ed._speaker_ids():
            raise Refused("That speaker is not in this session.")
        if not id:
            name = values.get("player", "")
            if not name:
                raise Refused("Type a name.")
            if any(((ed.speaker_map.get(x) or {}).get("player") or "").casefold() == name.casefold() for x in ed._speaker_ids()):
                raise Refused(f"{name} is a speaker here already.")
        try:
            sid = ed.set_speaker_person(id, values)
        except ValueError as exc:
            raise Refused(str(exc)) from None
        result("Phone page, speaker", "added" if not id else "changed")
        return dict(self.do_speakers(run), id=sid)

    def do_new_line(self, run, id, before, was="", where="after", text="", speaker="", at=None):
        """Words that were said and have no line yet."""
        ed = self._editor(run); self._still(ed, id, before, was)
        text = " ".join(str(text).split())
        if not text or "|" in text or "{" in text:
            raise Refused("Type the words of one person.")
        if speaker and speaker not in ed._speaker_ids():
            raise Refused("That speaker is not in this session.")
        if where not in ("before", "after", "at") or where == "at" and at is None:
            raise Refused("That could not be read.", 400)
        return self._lines_after(ed, ed.insert_line(id, where, text, speaker, at))

    def do_line_right(self, run, id, before, was=""):
        """The line is right as it is: Reviewed, or when it is Reviewed already, its words are right (it leaves the doubtful list)."""
        ed = self._editor(run); row = self._still(ed, id, before, was)
        if ed._row_reviewed(row):
            ed._say_words_ok(row)
        else:
            ed.set_line_reviewed(id, True)
        return self._lines_after(ed, id)

    def do_merge(self, run, id, before, was=""):
        ed = self._editor(run); row = self._still(ed, id, before, was)
        if row == 0:
            raise Refused("This is the first line.")
        above = ed._row_edit_id(row - 1)
        ed._undo_capture(); ed._merge_row(row, ask=False); ed._undo_capture()
        return self._lines_after(ed, above)

    def do_delete(self, run, id, before, was=""):
        ed = self._editor(run); row = self._still(ed, id, before, was)
        ed._undo_capture(); ed._remove_row(row); ed._undo_capture()
        return {"line": None}

    # ---- v2.126: words that are missing: Whisper listens again on the PC, and what it hears is offered ----
    def do_listen(self, run, what, start=0, end=0):
        """Starts it. what: "missed" (every stretch with speech and no line) or "again" (this stretch, several ways)."""
        ed = self._editor(run)
        if what not in ("missed", "again"):
            raise Refused("That could not be read.", 400)
        try:
            ed.listen_quietly(what, float(start), float(end))
        except ValueError as exc:
            raise Refused(str(exc)) from None
        return self.do_listening(run)

    def do_listening(self, run):
        """How far it is, and what was heard when it is done."""
        ed = self._editor(run); on = ed.listening
        if not on:
            return {"state": "none"}
        out = {k: on[k] for k in ("what", "start", "end", "state", "text")}
        if on["state"] == "done" and on["what"] == "again":
            from .transcript_editor import fmt_time
            ed_time = lambda t: fmt_time(t)[:8]
            by_id = {s["_edit_id"]: s for s in ed._rows_shared()}
            out.update(lines=[dict(self._line(ed, by_id[x["id"]]), now=x["now"]) for x in on["result"]["lines"] if x["id"] in by_id], new=[self._heard(ed, h) for h in on["result"]["new"] if not self._written(ed, h)], pieces=[dict(p, time=ed_time(p["start"])) for p in on["result"]["pieces"]])
        elif on["state"] == "done":
            out["heard"] = on["result"]
        return out

    def do_stop_listening(self, run):
        ed = self._editor(run)
        if (ed.listening or {}).get("state") == "on" and ed._range_worker is not None:
            ed._range_worker.stop()
        return self.do_listening(run)

    @staticmethod
    def _written(ed, h):
        from .missed_speech import repeats
        return repeats(h, [s for s in ed._rows_shared() if s["start"] < h["end"] and s["end"] > h["start"]])

    @staticmethod
    def _heard(ed, h):
        from .transcript_editor import fmt_time
        from .missed_speech import speaker_of
        who = speaker_of(h)
        return {"time": fmt_time(h["start"])[:8], "a": float(h["start"]), "b": float(h["end"]), "text": h["text"], "speaker": who if who in ed._speaker_ids() else "", "who": ed._who(who) if who in ed._speaker_ids() else "", "over": bool(h.get("over")), "little": bool(h.get("little")), "rough": bool(h.get("rough"))}

    def do_missed(self, run):
        """Missed speech: what was heard where there is no line, or how much there is to listen to."""
        from .missed_speech import SECONDS_PER_PIECE
        ed = self._editor(run); left = ed.missed_left(); found = None if left else ed.missed_stretches()
        return {"rows": [self._heard(ed, h) for h in left or []], "listened": left is not None, "stretches": None if found is None else len(found), "minutes": max(1, round(len(found or []) * SECONDS_PER_PIECE / 60)), "speakers": self._speakers(ed)}

    def _find_heard(self, ed, a, text):
        """The stretch as the program heard it, by its place and words."""
        lists = [ed.missed_left() or [], ((ed.listening or {}).get("result") or {}).get("new", []) if (ed.listening or {}).get("what") == "again" and (ed.listening or {}).get("state") == "done" else []]
        h = next((h for part in lists for h in part if abs(float(h["start"]) - float(a)) < 0.01 and h["text"] == text), None)
        if h is None:
            raise Refused("That one is no longer on the list.", reload=True)
        return h

    def do_add_heard(self, run, a, was, text, speaker=""):
        """Words that were heard, as a line at their place. Not ticked Reviewed."""
        ed = self._editor(run); h = self._find_heard(ed, a, was); text = " ".join(str(text or "").split())
        if not text or "|" in text or "{" in text:
            raise Refused("Type the words of one person.")
        if speaker and speaker not in ed._speaker_ids():
            raise Refused("That speaker is not in this session.")
        new = ed.add_heard(h, text, speaker)
        if new is None:
            raise Refused("The transcript has those words there already.", reload=True)
        ed.missed_judged(h, True)
        return self._lines_after(ed, new)

    def do_not_needed(self, run, a, was):
        ed = self._editor(run); h = self._find_heard(ed, a, was); ed.missed_judged(h, False)
        again = (ed.listening or {}).get("result")
        if isinstance(again, dict):
            again["new"] = [x for x in again["new"] if x is not h]
        return self.do_missed(run)

    def do_ranges(self, run):
        """Suggested ranges: gaps with sound, repeated text, low confidence, long lines with few words."""
        from .transcript_editor import fmt_time
        ed = self._editor(run)
        return {"rows": [{"a": r["start"], "b": r["end"], "time": fmt_time(r["start"])[:8], "why": ", ".join(r["reasons"]), "detail": "; ".join(r["details"]), "text": r["text"], "checked": r["checked"]} for r in ed.ranges_to_hear()]}

    def do_range_checked(self, run, a, b, on=True):
        ed = self._editor(run); ed.range_checked(float(a), float(b), bool(on))
        return self.do_ranges(run)

    def do_undo_text(self, run):
        ed = self._editor(run)
        if not (ed._undo_stack or getattr(ed, "_ok_said", None)):
            raise Refused("Nothing to undo in the text since this session was opened.")
        ed.undo()
        return {}
