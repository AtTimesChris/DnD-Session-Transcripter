"""v2.147: working on the phone without the PC: what a session taken along needs of its rolls, and the work that waited on the phone carried out
here, one by one, by the same do_... as a tap would. Part of PhoneDesk (phone_desk). Never decided on the phone alone: a row or line that was changed
on the PC since is not touched, and goes back to the phone as a question."""
import json
import logging
import re
import time

from . import phone_along as along
from .came_out import PhoneWork
from .phone_rules import mark_of, put_ids
from .phone_server import Refused

DONE_KEY = "phone_work_done"   # app_metadata: what was carried out, so that a list sent twice (the connection broke) is not done twice
KEPT = 3000
SECONDS = 6                    # one answer to the phone: it asks again for the rest, so the PC's window is not held up long
LINE_WORK = {"line", "new_line", "line_right", "merge", "delete", "add_heard", "not_needed", "range_checked", "many"}
ROLL_WORK = {"tick", "mark", "set", "save", "remove", "folder", "merge_rolls", "two_rolls", "save_initiative", "dismiss", "take_next"}
ON_LINE = {"line", "line_right", "merge", "delete", "new_line"}   # these say the words and speaker they were made on


class Waiting:
    _quiet = False   # several things are done in a row: the lists are not worked out after each

    # ---- taken along ----
    def do_pack_rolls(self, run):
        """The rolls with everything their screens need, for the phone to keep. Without the Add roll window itself: 0.25 s for each roll."""
        self._has = None
        ed = self._editor(run)
        out = {"listed": {k: sorted(self._listed(ed, k) or ()) for k in ("first", "words", "voices")}, "miss": dict(self.do_missed(run), speakers=None), "ranges": self.do_ranges(run)["rows"], "names": {}, "rolls": None}
        try:
            d = self._rolls(run)
        except Refused as exc:
            if exc.status != 404:
                raise
            out.update(along.names(None, ed))
            return dict(out, stamp=self._stamp(run))   # a session without rolls
        out["names"] = {sid: self._character(d, sid) for sid in ed._speaker_ids()}
        rolls = self._all(d); by = {x["key"]: x for x in d.all_rows}; self._sent = dict(self._sent, run="")   # the page asks for all of them next time
        for r in rolls["rows"]:
            x = by[r["key"]]
            r["mark"] = self._mark(d, x, r); r["ticks"] = [self._ticked_with(d, x, False), self._ticked_with(d, x, True)]
        out["rolls"] = {k: rolls[k] for k in ("rows", "progress", "people", "kinds", "targets")}
        out["forms"], out["form"] = self._forms(d, rolls["rows"], by)
        out["twins"] = {r["key"]: t for r in rolls["rows"] if r["type"] != "taken" and "who" in (r.get("can") or {}) for t in [self.do_twins(run, r["key"])["rows"]] if t}
        out["init"] = {}
        for key in dict.fromkeys(r["turn"] for r in rolls["rows"] if r["turn"]):
            t = self.do_initiative(run, key=key)
            out["init"][key] = dict({k: t[k] for k in ("dex", "title", "ask", "rows", "heard")}, mark=self._table_mark(t["rows"]))
        guesses = {c["key"]: d._possible_guess(c)[1] for c in self._candidates(d)}
        out["poss"] = [dict(p, guess={k: v for k, v in guesses.get(p["key"], {}).items() if k != "log_key"}) for p in self.do_possible(run)["rows"]]   # not "a": that is when it was said (the phone lost every one of them)
        out["table"], out["stats"] = self.do_table(run)["rows"], self.do_stats(run)
        out.update(along.names(d, ed), clues=along.clues(d), leaps=along.leaping(d), numbers=along.numbers(d), of_line=along.of_line(d, rolls["rows"], by), log=along.log(d))
        out["creatures"] = along.creatures(d, rolls["targets"]); out["dex"] = {n: d._dex_of(n) for n in dict.fromkeys(v for v in out["chars"].values() if v)}
        out["next"] = {}
        for r in rolls["rows"]:
            x = by[r["key"]]
            if x["type"] != "roll" or r["key"] != r["main"]:
                continue
            n = d.next_attack(x)
            if n is not None:
                guess = {k: v for k, v in d.next_guess(n).items()} if n["row"] is None and n["line"] is not None else {}
                out["next"][r["key"]] = dict(self._next(d, x), take=n["row"]["key"] if n["row"] is not None else "", a=guess)
        self._keep(d)
        return dict(out, stamp=self._stamp(run))

    @staticmethod
    def _character(d, sid):
        """Whose rolls this speaker's are: the character, else the name."""
        return (d.ctx.lookup(sid) or ("",))[0] or d.ctx.who(sid)

    def _ticked_with(self, d, x, opened):
        """The keys a tick on this row also ticks: the window's own rule."""
        kept = d._parent, d._children, d._expanded
        try:
            _o, d._parent, d._children = self._tree(d)
            d._expanded = {x["key"]} if opened else set()
            return [y["key"] for y in d._with_rows_under(x)]
        finally:
            d._parent, d._children, d._expanded = kept

    def _tree(self, d):
        now = (id(d.all_rows), len(d.all_rows), d.ctx.overrides())
        if getattr(self, "_tree_of", (None,))[0] != now:
            self._tree_of = (now, d._grouped(d.all_rows))
        return self._tree_of[1]

    def _forms(self, d, rows, by):
        """What Edit shows for each roll, and once what is the same for all."""
        from .manual_roll import LABELS, TRIES, chosen_line_ids, compose_note, family, lines_for_window, manual_check, said_again, type_names
        from .roll_form import AddRollDialog
        times = {s.get("_edit_id"): s for s in d.segments}; forms, all_used = {}, self._used_lines(d, {"own": "", "found": None, "editing_found": False})
        kinds = type_names(d._roll_types()); extra = []
        for r in rows:
            x = by[r["key"]]; main, head = d._folder_main(x)
            if main["type"] != "roll":
                continue
            own = d._own_key(main)
            if own:
                a, found = dict(d._with_row_choices(own, d._added.get(own) or {})), None
            else:
                a, found = d._edit_prefill(main, head), main
            seg = times.get(a.get("edit_id") if own else main.get("edit_id")) or times.get(x.get("edit_id"))
            if seg is None:
                continue
            a["lines"] = dict({"roll": seg["_edit_id"]}, **{k: v for k, v in (a.get("lines") or {}).items() if v})   # as the window: said on this line
            t = float(a.get("start", seg["start"])); note = a.get("note") or ""
            a = {k: v for k, v in a.items() if k not in ("start", "end", "text", "edit_id", "checked", "instead_of", "named", "log_key", "_editing") and v not in (None, "", [], {})}
            a["note_auto"] = not note or bool(a.get("note_auto")) or note == compose_note(a)
            if a["note_auto"]:
                a["note"] = compose_note(dict(a, note="")) if AddRollDialog._worth_a_note({k: v for k, v in a.items() if k != "note_auto"}) else ""
            if a.get("check") and a["check"] not in kinds and a["check"] not in extra:
                extra.append(a["check"])
            used = self._used_lines(d, {"own": own, "found": found, "editing_found": not own})
            hint = None if a.get("rerolls") or a.get("again") else said_again(lines_for_window(d.segments, t, chosen_line_ids(a, {})), float(seg["start"]))
            forms[r["key"]] = {"a": a, "own": own or "", "said": seg.get("text") or "", "at": float(seg["start"]), "end": float(seg["end"]), "edit_id": seg["_edit_id"], "free": [k for k, v in all_used.items() if used.get(k) != v],
                               "attacks": [list(v) for v in d._attacks_before(t)], "down": d._down_at(str(a.get("who") or ""), t, own), "leap": [n["name"] for n in d.follow_rules("", "", seg)],
                               "again": {"how": hint[0], "line": hint[1].get("_edit_id"), "text": f"{d.fmt_time(float(hint[1]['start']))[:8]} “{str(hint[1].get('text') or '').strip()[:80]}”"} if hint else None}
        kinds = extra + list(kinds); families = {k: family(manual_check(k)) for k in kinds}
        goes = self._goes_on(d, d.segments[0]) if d.segments else {"names": [], "by": {}, "said": []}
        return forms, {"kinds": kinds, "families": families, "labels": {f: {k: v for k, v in LABELS.get(f, LABELS["check"]).items() if v} for f in set(families.values())}, "less": self._less(set(families.values())),
                       "goes_on": dict(goes, said=[]), "used": all_used, "tries": TRIES, "checks": {k: manual_check(k)[0] for k in kinds}}

    # ---- was it changed on the PC meanwhile? ----
    def _mark(self, d, x, r):
        """The same while the row says the same. A tick is left out: ticked on the PC and answered on the phone do not contradict."""
        can, main = r.get("can") or {}, self._main(d, x)
        def now(k):
            v = can.get(k)
            return v if not isinstance(v, dict) else v.get("now") or (v.get("guess") if isinstance(v.get("guess"), str) else "") or ""
        own = d._own_key(main) if main["type"] == "roll" else ""
        added = {k: v for k, v in (d._added.get(own) or {}).items() if k != "checked"} if own else {}
        return mark_of([r["title"], r["said"], r["who"], r["read"], r["reason"], [now(k) for k in ("who", "kind", "outcome", "adv", "target", "effect", "used")], added, d.overrides.get((main.get("key0") or main["key"], "note")) or ""])

    @staticmethod
    def _table_mark(rows):
        return mark_of([[r.get("name"), r.get("total"), r.get("nat"), r.get("adv") or "", r.get("after")] for r in rows])

    def do_check(self, run, marks):
        """marks: [[row, its mark on the phone, "row" or "table"]] -> the rows that say something else now, as they are (None: no such row any more)."""
        if not isinstance(marks, list) or len(marks) > 5000 or any(not isinstance(m, list) or len(m) != 3 for m in marks):
            raise Refused("That could not be read.", 400)
        if not marks:
            return {"bad": {}}
        self._has = None
        d = self._rolls(run); rows = {r["key"]: r for r in self._rows(d)}; by, bad = {x["key"]: x for x in d.all_rows}, {}
        for key, mark, kind in marks:
            r = rows.get(key)
            if r is None:
                bad[key] = None
            elif (self._table_mark(self.do_initiative(run, key=key)["rows"]) if kind == "table" else self._mark(d, by[key], r)) != mark:
                bad[key] = {k: r.get(k) for k in ("time", "title", "who", "read", "reason", "can")}
        return {"bad": bad}

    # ---- carried out ----
    def do_send(self, run, ops, ids=None, first=False):
        """ops: [{"id", "name", "args", "new", "force"}] in their order; ids: what the phone's own names for new lines and rolls became. Does as many as fit in a few
        seconds. -> {"did": [{"id", "ok"} or {"id", "why", ...}], "ids"}. force: yours is to win over what the PC has now."""
        ids = {str(k): str(v) for k, v in ids.items()} if isinstance(ids, dict) else {}
        if not isinstance(ops, list) or len(ops) > 200 or any(not isinstance(o, dict) or not isinstance(o.get("args"), dict) or not o.get("id") or o.get("name") not in LINE_WORK | ROLL_WORK for o in ops):
            raise Refused("That could not be read.", 400)
        ed = self._editor(run); done = self._done(); did, began = [], time.monotonic(); work = PhoneWork()
        if first:
            ed.flush_autosave(); self.db.keep_history(run)   # the text as it was before: in the version's history
        self._quiet = True
        try:
            for o in ops:
                if did and time.monotonic() - began > SECONDS:
                    break
                was = done.get(str(o["id"]))
                if was is not None:
                    ids.update({k: v for k, v in was.items() if k != "|left"}); did.append({"id": o["id"], "ok": True, **({"left": was["|left"]} if was.get("|left") else {})}); continue
                try:
                    args = put_ids(o["args"], ids); new = self._carry_out(ed, run, o, args); done[str(o["id"])] = dict(new); left = new.pop("|left", None); ids.update(new)
                    work.done(o["name"], args, new.get(str(o.get("new") or ""), ""), left or ()); did.append({"id": o["id"], "ok": True, **({"left": left} if left else {})})
                except Refused as exc:
                    did.append(dict(exc.extra, id=o["id"], why=str(exc)))
                    # v2.155: only how many was in the log. What you typed is not written there, only which part and the kind of box
                    logging.getLogger("localsessionkeeper").warning("Phone page, not carried out | %s | %s | row=%s | %s", o["name"], o["args"].get("field") or o["args"].get("value") if o["name"] in ("set", "mark") else "",
                                                                    str(o["args"].get("key") or o["args"].get("id") or "")[:60], re.sub(r":.*", "", str(exc))[:120])
                except Exception:
                    logging.getLogger("localsessionkeeper").exception("Phone page, work sent: %s", o["name"])
                    did.append({"id": o["id"], "why": "That went wrong on the PC. The program's log says what."})
        finally:
            self._quiet = False
            ed.flush_autosave()   # saved first, then noted as done
            self.db.meta_set(DONE_KEY, json.dumps(dict(list(done.items())[-KEPT:])))
        from .activity_log import result
        result("Phone page, work sent", f"{sum(1 for x in did if x.get('ok'))} done, {sum(1 for x in did if not x.get('ok'))} to look at")
        work.say("Phone work saved", json.loads(self.db.run(run)["segments_json"] or "[]"))   # v2.156: read from the database, change by change
        return {"did": did, "ids": ids}

    def _done(self):
        try:
            done = json.loads(self.db.meta_get(DONE_KEY) or "{}")
        except ValueError:
            done = {}
        return done if isinstance(done, dict) else {}

    def _carry_out(self, ed, run, o, args):
        """-> what the phone's names for something new became, and a row that got another key."""
        name, new, args = o["name"], str(o.get("new") or ""), dict(args)
        args.pop("run", None); above = args.pop("above", None)
        if name in ON_LINE:
            row = ed._row_for_edit_id(args.get("id"))
            if row < 0:
                raise Refused("That line is gone on the PC: it was split, joined or removed.", gone=True)
            if o.get("force"):
                now = ed._row_segment(row); args.update(before=now["text"], was=now["speaker_id"] or "")
            if name == "merge" and above and not o.get("force") and (row == 0 or ed._row_edit_id(row - 1) != above):
                raise Refused("Another line is above this one on the PC now.", line=self._line(ed, ed._row_segment(row)))
        if name == "dismiss" and all(c["key"] != args.get("key") for c in self._possible(self._rolls(run))):
            return {}   # it is off the list already
        if name == "save" and args.get("candidate") and all(c["key"] != args["candidate"] for c in self._possible(self._rolls(run))):
            args.update(candidate="")   # no longer offered: the line it is on is known
        elif name == "save" and args.get("candidate"):
            args.update(edit_id="")
        if name == "many":
            if o.get("force"):
                now = {s["_edit_id"]: s["speaker_id"] or "" for s in ed._rows_shared()}; was = {}
                for i in [i for ids in args["was"].values() for i in ids]:
                    was.setdefault(now.get(i, ""), []).append(i)
                args.update(was=was)
            left = self.do_many(run, **args)["left"]; return {"|left": left} if left and not o.get("force") else {}
        lines = ed.table.rowCount()
        if name == "save_initiative" and new and not args.get("key") and not o.get("force"):
            d = self._rolls(run); seg = next((s for s in d.segments if s.get("_edit_id") == args.get("edit_id")), None)
            if seg is not None and d.initiative_table(None, seg)["group"]:
                raise Refused("This fight has a table of its own on the PC now.")
        out = getattr(self, "do_" + name)(run, **args)
        if name == "line" and new and out.get("split"):   # the phone's names for the parts after the first
            row = ed._row_for_edit_id(args["id"])
            return {f"{new}|{i}": ed._row_edit_id(row + i) for i in range(1, ed.table.rowCount() - lines + 1)}
        if name == "save_initiative" and new:
            now = {r["name"]: r["key"] for r in self.do_initiative(run, key=args.get("key") or "", edit_id=args.get("edit_id") or "")["rows"] if r.get("key")}
            return {f"{new}|{i}": now[r["name"]] for i, r in enumerate(args["rows"]) if r.get("name") in now}
        if name in ("new_line", "add_heard"):
            return {new: out["line"]["id"]} if new and out.get("line") else {}
        if name == "save" and out.get("at"):
            at, key = out["at"], args.get("key") or ""
            d = self._rolls(run); own = d._own_key(self._main(d, self._row(d, at))) or ""
            return dict({new: at, new + "|own": own} if new else {}, **({key: at} if key and key != at else {}))
        return {}
