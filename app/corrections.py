"""v2.69: "What you corrected": the choices made in a session's roll finder, grouped by what the finder got wrong
(a roll it missed, a number that was not a roll, the wrong Who, the wrong Asked for, the wrong or no Pass / fail, the
wrong Adv / Dis). The biggest group is where the next detection rule should go. Qt-free; tested in
tests/test_v269_corrections.py.

Nothing is changed: it reads the rows the roll finder shows and the choices saved for them."""

GROUPS = [
    ("missed", "Rolls the finder missed (you added them)",
     "A rule that finds these would save the most work: look at what was said on and before each line."),
    ("not_a_roll", "Numbers that were not a roll (you set Ignore)",
     "The reasons you gave say which talk to stop reading as a roll."),
    ("who", "Wrong Who (you changed it)",
     "Usually the speaker of the number line was wrong or the roll was credited by a name said."),
    ("check", "Wrong Asked for (you changed it)",
     "The ask was not heard, or the number was tied to the wrong ask."),
    ("outcome_wrong", "Wrong Pass / fail (the finder had the other one)",
     "The result line was misread: check the evidence line shown for each."),
    ("outcome_missing", "Pass / fail not found (you filled it in)",
     "The result was said in a way the finder does not know, or was never said."),
    ("adv", "Wrong Adv / Dis (you changed it)",
     "Advantage or disadvantage was said away from the roll, or not said."),
    ("dismissed", "Possible rolls you dismissed",
     "Numbers near an ask that were not rolls: what the Possible rolls list should stop offering."),
]
_TITLES = {k: t for k, t, _h in GROUPS}
_HINTS = {k: h for k, _t, h in GROUPS}


def _said(row):
    r = row.get("result") or {}
    return " ".join(str(r.get("said") or row.get("text") or "").split())


def _who(row):
    return row.get("character") or row.get("player") or ""


def corrections(rows, overrides, added=None, label=lambda check: str(check)):
    """rows: the roll finder's rows (type roll; each with key, start, check, outcome, auto, adv, adv_auto, event).
    overrides: {(row_key, field): value} as saved. added: {"added|n": the saved roll} for rolls added by hand.
    label: a check -> its name ("Stealth check").
    -> [{"key", "title", "hint", "items": [{"t", "who", "what", "was", "now", "said", "note", "edit_id"}]}], the
    groups with something in them, biggest first."""
    out = {k: [] for k, _t, _h in GROUPS}
    seen_added = set()
    for x in rows:
        if x.get("type") != "roll":
            continue
        key = x.get("key")
        base = {"t": float(x.get("start") or 0), "who": _who(x), "what": label(x.get("check")), "said": _said(x),
                "edit_id": x.get("edit_id"), "was": "", "now": "", "note": ""}
        added_key = (x.get("event") or {}).get("added_key")
        if added_key:
            if added_key not in seen_added:
                seen_added.add(added_key)
                a = (added or {}).get(added_key) or {}
                out["missed"].append(dict(base, what=a.get("check") or base["what"], said=" ".join(str(a.get("text") or "").split()),
                                          note=str(a.get("note") or "")))
            continue   # its other choices were made in the Add roll window, not corrections of a guess
        if x.get("replaced_by"):
            continue   # v2.130: your own roll in its place is listed already
        if x.get("outcome") == "ignore" and (key, "outcome") in overrides:
            out["not_a_roll"].append(dict(base, note=str(x.get("reason") or "")))
            continue
        who_set = overrides.get((key, "who"))
        if who_set and who_set.casefold() != str(x.get("who_auto") or "").casefold():
            out["who"].append(dict(base, was=x.get("who_auto") or "", now=who_set))
        check_set = overrides.get((key, "check"))
        if check_set:
            was = label(x["check_auto"]) if x.get("check_auto") else ""
            if was != check_set:
                out["check"].append(dict(base, was=was, now=check_set))
        chosen = overrides.get((key, "outcome"))
        if chosen in ("pass", "fail"):
            auto = x.get("auto") or ""
            if auto in ("pass", "fail") and auto != chosen:
                out["outcome_wrong"].append(dict(base, was=auto, now=chosen, note=str(x.get("evidence") or "")))
            elif auto not in ("pass", "fail"):
                out["outcome_missing"].append(dict(base, now=chosen))
        if (key, "adv") in overrides:
            now, was = (overrides[(key, "adv")] or "").strip("-"), (x.get("adv_auto") or "")
            if now != was:
                names = {"adv": "advantage", "dis": "disadvantage", "": "normal"}
                out["adv"].append(dict(base, was=names.get(was, was), now=names.get(now, now)))
    for (key, field), value in overrides.items():
        if field == "possible_dismissed" and value:
            try:
                t = float(str(key).split("|")[1])
            except (IndexError, ValueError):
                t = 0.0
            out["dismissed"].append({"t": t, "who": "", "what": "", "said": "", "edit_id": None, "was": "", "now": "", "note": ""})
    groups = [{"key": k, "title": _TITLES[k], "hint": _HINTS[k], "items": sorted(v, key=lambda i: i["t"])}
              for k, v in out.items() if v]
    order = [k for k, _t, _h in GROUPS]
    groups.sort(key=lambda g: (-len(g["items"]), order.index(g["key"])))
    return groups


def by_kind(items, field="what"):
    """How many items of each kind: [("Attack roll", 4), ("Stealth check", 2)], most first."""
    counts = {}
    for it in items:
        name = it.get(field) or "?"
        counts[name] = counts.get(name, 0) + 1
    return sorted(counts.items(), key=lambda p: (-p[1], p[0]))


def headline(groups):
    """One sentence: how many corrections and which group is the biggest."""
    total = sum(len(g["items"]) for g in groups)
    if not total:
        return "Nothing corrected in this session's roll finder yet."
    top = groups[0]
    return (f"{total} correction(s) in this session. The biggest group: {top['title'].split(' (')[0].lower()} "
            f"({len(top['items'])}).")


def report_text(groups, fmt_time=lambda t: f"{t:.0f}s", session=""):
    """The report as plain text (Markdown), to copy into notes."""
    lines = [f"# What you corrected{': ' + session if session else ''}", "", headline(groups), ""]
    for g in groups:
        lines.append(f"## {g['title']}: {len(g['items'])}")
        kinds = by_kind(g["items"], "now" if g["key"] == "check" else "what")
        if g["key"] != "dismissed" and kinds:
            lines.append("By kind: " + ", ".join(f"{name} {n}" for name, n in kinds))
        lines.append("")
        for it in g["items"]:
            bits = [fmt_time(it["t"])]
            if it["who"]:
                bits.append(it["who"])
            if it["what"] and g["key"] != "check":
                bits.append(it["what"])
            if it["was"] or it["now"]:
                bits.append(f"{it['was'] or '—'} → {it['now'] or '—'}")
            if it["said"]:
                bits.append(f"“{it['said'][:90]}”")
            if it["note"]:
                bits.append(f"({it['note'][:120]})")
            lines.append("- " + " · ".join(bits))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def report_all(code_dir=".", db_path="data/localsessionkeeper.sqlite3", out_path=None, out=print):
    """Every transcript version that has roll finder choices, opened in the real roll finder off-screen on a COPY of
    the database (the real one is never written), as one report. -> the text. `python -m app.corrections [file]`."""
    import os, shutil, sys, tempfile
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if code_dir not in sys.path:
        sys.path.insert(0, code_dir)
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app.database import Database
    from app.roll_finder import check_label
    import app.transcript_editor as te
    tmp = tempfile.mkdtemp(prefix="lsk_corrections_")
    copy = os.path.join(tmp, "db.sqlite3")
    shutil.copy(db_path, copy)
    db = Database(copy)
    runs = db.conn.execute("select t.*, rec.campaign_id cid, rec.filename fname from transcript_runs t join recordings rec on "
                           "rec.id=t.recording_id where t.id in (select distinct run_id from roll_overrides) order by rec.filename").fetchall()
    parts, totals = [], {}
    for row in runs:
        run = dict(row)
        ed = te.TranscriptEditor(run, None, None, [], [], {}, os.path.join(tmp, "b"), None, None, None, name_db=db, campaign_id=run["cid"])
        ed.roll_finder()
        d = getattr(ed, "_roll_finder", None)
        if d is not None:
            groups = corrections(d.all_rows, dict(d.overrides), getattr(d, "_added", {}), check_label)
            for g in groups:
                totals[g["title"]] = totals.get(g["title"], 0) + len(g["items"])
            parts.append(report_text(groups, fmt_time=lambda t: f"{int(t) // 3600}:{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}",
                                     session=os.path.splitext(run["fname"])[0]))
            d.close()
        ed._discard_unsaved = True; ed.reject()
    head = ["# What you corrected: every session", ""] + [f"- {title}: {n}" for title, n in sorted(totals.items(), key=lambda p: -p[1])] + [""]
    text = "\n".join(head) + "\n" + "\n".join(parts)
    shutil.rmtree(tmp, ignore_errors=True)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
        out(f"Written to {out_path}")
    return text


if __name__ == "__main__":
    import sys as _sys
    _text = report_all(out_path=_sys.argv[1] if len(_sys.argv) > 1 else None)
    if len(_sys.argv) <= 1:
        _sys.stdout.buffer.write(_text.encode("utf-8"))
