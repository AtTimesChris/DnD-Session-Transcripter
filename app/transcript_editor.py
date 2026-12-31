import json, logging, uuid, copy, re, bisect, time, math, datetime, inspect, contextlib, threading
from difflib import SequenceMatcher
from pathlib import Path
from PySide6.QtCore import QEvent, Qt, QUrl, QTimer, QThread, Signal, QProcess
from PySide6.QtGui import QColor, QCursor, QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import QToolButton
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget,
    QTableWidgetItem, QPushButton, QHeaderView, QLineEdit, QMessageBox, QComboBox, QInputDialog, QCheckBox, QPlainTextEdit, QSplitter, QListWidget,
    QListWidgetItem, QAbstractItemView, QTabWidget, QGridLayout, QSlider, QWidget)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QMediaDevices
from . import came_out
from .background import WorkBar, asking, run_blocking_in_thread, saying, step
from .run_import import possible_duplicates
from .quality import looks_repetitive
from .compare_logic import split_sentence_candidates, split_context_indexes, heard_words_index, words_as_heard
from .media import LISTEN_OPTIONS, listening_cache_path, listening_command
from .name_review import NameIndex, lowercase_vocabulary, apply_to_text
from .people import dm_ids, plays, with_people
from .theme import tone   # v2.46.1: shared colours
from .elided_label import ElidedLabel, SoundNote
from .window_state import EnterStays

EDITOR_LAYOUT=284   # v2.83, v2.84: raised when the window is laid out anew; sizes saved under another number are not used

# v2.47: speaker colours come from the scheme chosen in Colours… (theme.py), and each speaker also has a symbol,
# so speakers are never told apart by colour alone.
from .theme import speaker_colour, speaker_symbol, contrast_text
from PySide6.QtWidgets import QProgressBar, QApplication
# v2.48: at most this many rows keep their six widgets; past it, rows far off screen give them back (down to KEEP).
# Qt checks every row that has widgets each time the view moves, so without a limit scrolling got slower the longer you
# worked (Witchlight 07: 49 ms a page with 300 built rows, 1.2 s with 2,100). v2.149: fewer (was 240 / 160), and a few given
# back at a time: building one is cheap now (see _quiet), and every built row is moved with each step of the wheel.
MAX_BUILT_ROWS = 125
KEEP_BUILT_ROWS = 105
from .show_list import SHORT_LINE_SECONDS   # v2.51: under this a line is short
REVIEWED_TINT = "QPlainTextEdit{background-color: rgba(88,166,255,0.13);}"   # v2.47: faint blue, readable on light and dark

def fmt_time(seconds):
    seconds=max(0.0,float(seconds)); whole=int(seconds); ms=int(round((seconds-whole)*1000))
    if ms >= 1000: whole += 1; ms = 0
    h, rem = divmod(whole,3600); m,s=divmod(rem,60)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"

def parse_time(value):
    value=value.strip()
    if not value: raise ValueError("Timestamp is empty.")
    if ":" not in value: result=float(value)
    else:
        parts=value.split(":")
        if len(parts)!=3: raise ValueError("Use HH:MM:SS.mmm or seconds.")
        result=int(parts[0])*3600+int(parts[1])*60+float(parts[2])
    # float() happily accepts "nan" and "inf"; either would corrupt the saved transcript.
    if not math.isfinite(result) or result<0: raise ValueError("Timestamp must be a finite, non-negative time.")
    return result

def clean_time(value):
    """v2.50.3: a time with a stray character ("01:33:45.200,") as it was probably meant, or None when that cannot be told."""
    s=str(value).strip().strip(" ,;.:'\"`|").replace(" ","").replace(";",":")
    s=s.replace(",","") if "." in s else s.replace(",",".")
    if s==str(value).strip(): return None
    try: parse_time(s)
    except (ValueError,TypeError): return None
    return s

class CellCheckBox(QCheckBox):
    """v2.50.3: a tick box that a click anywhere in its cell ticks, not only on the small square."""
    shift_click=False   # v2.83: True while `clicked` is sent for a Shift+click
    def hitButton(self,pos): return self.rect().contains(pos)
    def mouseReleaseEvent(self,event):
        self.shift_click=bool(event.modifiers() & Qt.ShiftModifier)
        try: super().mouseReleaseEvent(event)
        finally: self.shift_click=False

class SaidAsButton(QToolButton):
    """v2.83: keeps a right-click to itself. Passed on to the table it selected only this line, so the list that opens
    could not be used for several selected lines."""
    def mousePressEvent(self,event):
        if event.button()==Qt.RightButton: event.accept()
        else: super().mousePressEvent(event)
    def mouseReleaseEvent(self,event):
        if event.button()==Qt.RightButton: event.accept()
        else: super().mouseReleaseEvent(event)

def similar(a, b, threshold):
    """Cheap-to-expensive SequenceMatcher checks; returns the ratio or 0.0 if below threshold."""
    matcher=SequenceMatcher(None,a,b)
    if matcher.real_quick_ratio()<threshold or matcher.quick_ratio()<threshold: return 0.0
    ratio=matcher.ratio()
    return ratio if ratio>=threshold else 0.0


def _log_if_slow(limit_ms=120):
    """Log (to the log file) any editor step that blocks the window longer than limit_ms, so lag can be traced."""
    def wrap(fn):
        # Qt passes a signal's values (a filter index, a button's "checked" flag) to the slot.
        # Qt drops them for a plain method that takes none, but this wrapper takes *a, so Qt
        # sends them and the wrapped method crashed (v2.29r1 bug). Pass on only what fn accepts.
        params=list(inspect.signature(fn).parameters.values())[1:]
        if any(p.kind==p.VAR_POSITIONAL for p in params): max_args=None
        else: max_args=sum(1 for p in params if p.kind in (p.POSITIONAL_ONLY,p.POSITIONAL_OR_KEYWORD))
        def inner(self,*a,**k):
            if max_args is not None: a=a[:max_args]
            t=time.perf_counter()
            try: return fn(self,*a,**k)
            finally:
                ms=(time.perf_counter()-t)*1000
                lg=getattr(self,"logger",None)
                if ms>limit_ms and lg: lg.warning("Slow editor step | %s | %.0f ms",fn.__name__,ms)
        inner.__name__=fn.__name__
        return inner
    return wrap


class TranscriptSaveWorker(QThread):
    """Persist a captured editor snapshot using its own SQLite connection."""
    saved = Signal(object)
    failed = Signal(str)

    def __init__(self, db_path, run_id, draft_path, payload):
        super().__init__()
        self.db_path = str(db_path)
        self.run_id = str(run_id)
        self.draft_path = Path(draft_path)
        self.payload = payload
        self.error_message = ""
        self.at_the_end = False   # v2.156: the last save of the window: what came out is logged, also when it is right

    def run(self):
        db = None
        try:
            self.draft_path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.draft_path.with_suffix(".json.tmp")
            from .json_parts import draft_text, dumps_list
            segments_json = dumps_list(self.payload["segments"])   # v2.82: once, and in pieces (the window stays free)
            temp.write_text(draft_text(self.payload, segments_json), encoding="utf-8")
            temp.replace(self.draft_path)
            from .database import Database
            # startup=False: a worker connection must never run migrations or
            # crash-recovery (which would re-queue jobs that are really running).
            db = Database(self.db_path, startup=False)
            before_rowid = db.transcript_edit_event_cursor(self.run_id)
            db.update_transcript_run(
                self.run_id, self.payload["text"],
                segments_json,
                json.dumps(self.payload["speaker_map"], ensure_ascii=False)
            )
            events = [dict(x) for x in db.transcript_edit_events_since(self.run_id, before_rowid)]
            self._read_back(db, segments_json)
            self.saved.emit(events)
        except Exception as exc:
            self.error_message = str(exc)
            self.failed.emit(str(exc))
        finally:
            if db is not None:
                try: db.close()
                except Exception: pass

    def _read_back(self, db, segments_json):
        """v2.156: what the database holds now beside what was to be saved; every save is looked at, only the last or a wrong one is logged."""
        try:
            row, lines = db.run(self.run_id), self.payload["segments"]
            if self.at_the_end or row["segments_json"] != segments_json:
                came_out.say("Transcript saved", lines=(len(lines), row["segment_count"]), reviewed=(sum(bool(s.get("speaker_confirmed")) for s in lines), row["reviewed_count"]),
                             same=(segments_json, row["segments_json"]))
        except Exception:
            logging.getLogger("localsessionkeeper").exception("The saved transcript could not be read back")


TEXT_ROW_MAX=420   # v2.68: a line's text box grows to this height (was 170), then scrolls


def text_row_height(lines,line_spacing,margin=4,frame=1,most=TEXT_ROW_MAX):
    """v2.68: the height in pixels of a line's text box that shows `lines` lines of text whole."""
    px=int(max(1,round(float(lines or 1)))*line_spacing+2*margin+2*frame+2)
    return max(30,min(most,px))


class TranscriptEditor(EnterStays,QDialog):
    def __init__(self, run, parent=None, audio_path=None, vocabulary_terms=None, edit_events=None, vocabulary_aliases=None, backup_dir="backups", autosave_callback=None, database_path=None, logger=None, name_db=None, campaign_id=None, book_terms=None):
        build_started=time.perf_counter()
        super().__init__(parent)
        # Real window controls: maximise, minimise and Windows snap (drag to an edge) work like any other window.
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True); self.setWindowFlag(Qt.WindowMinimizeButtonHint, True); self.setSizeGripEnabled(True)
        self._ending=False; self._aside=None; self.run=run; self.audio_path=audio_path; self.backup_dir=Path(backup_dir); self.draft_path=self.backup_dir / "transcript_drafts" / f"{run['id']}.json"; self.vocabulary_terms=sorted(set(vocabulary_terms or []), key=str.casefold); self.vocabulary_aliases=dict(vocabulary_aliases or {}); self.edit_events=edit_events or []; self.autosave_callback=autosave_callback; self.database_path=database_path; self.logger=logger
        self.name_db=name_db; self.campaign_id=campaign_id
        self._save_worker=None; self._retired_workers=[]; self._pending_save_payload=None; self._save_error=""
        self._rows_version=0; self._shared_rows=(0,None)   # v2.82: see _rows_shared
        self._final_autosave_flushed=False; self._deferred_history_events=[]
        self._dirty=False; self._discard_unsaved=False
        self._requested_seek_ms=None; self._seek_requested_at=0.0; self._filtered_playback_queue=[]
        self._pending_mapping_sids=set(); self._pending_mapping_role_sids=set()
        self._speaker_combo_widgets={}; self._speaker_ids_cache=None
        self._vocabulary_by_length={}
        for term in self.vocabulary_terms:
            self._vocabulary_by_length.setdefault(len(term), []).append(term)
        # v2.46: book names (ticked in D&D books…) by first letter and length, matched at 80% (campaign names: 70%):
        # 30,000 book names would otherwise make the panel slow and noisy
        # v2.47: (name, level) pairs: Campaign book names at 75%, Rules 80%, Other 87% (Off books are not passed)
        from .rules_edition import LEVEL_THRESHOLD
        self._book_terms={}; self._book_need={}
        campaign={t.casefold() for t in self.vocabulary_terms}
        for item in set(book_terms or []):
            term,level=(item,"rules") if isinstance(item,str) else (item[0],item[-1])
            if len(term)>=4 and term.casefold() not in campaign:
                need=(LEVEL_THRESHOLD.get(level) or 0.85)-0.05
                if term not in self._book_need or need<self._book_need[term]:
                    if term not in self._book_need: self._book_terms.setdefault((term[0].casefold(),len(term)),[]).append(term)
                    self._book_need[term]=need
        self._aliases_by_length={}
        for alias, canonical in self.vocabulary_aliases.items():
            self._aliases_by_length.setdefault(len(alias), []).append((alias, canonical))
        self._audio_recovery_attempted=False
        self._speaker_merge_undo=None
        self._draft_recovered = False
        draft = self._read_draft()
        if draft is not None:
            try:
                older = self._draft_is_older(draft)   # v2.153: after Identify speakers or an import, Yes put the lines from before it back
                with asking():   # the note "Opening the transcript editor" waits
                    recover = QMessageBox.No if older is None else QMessageBox.question(self, "Recover transcript draft",
                        (f"An autosaved draft of this transcript exists, but it is OLDER than the saved version:\n\nDraft: {older[0]}\nSaved version last changed: {older[1]} "
                         "(for example by Identify speakers or an import)\n\nYes puts the older lines and speakers back in its place. No opens the saved version; the draft is "
                         "kept beside the others under another name.\n\nPut the older draft back?") if older else
                        "An autosaved draft exists for this transcript. Recover the draft instead of the last saved version?",
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No if older else QMessageBox.Yes)
                if older and recover != QMessageBox.Yes: self._put_draft_aside("older")
                if recover == QMessageBox.Yes:
                    run = dict(run); run["segments_json"] = json.dumps(draft.get("segments", []), ensure_ascii=False); run["speaker_map_json"] = json.dumps(draft.get("speaker_map", {}), ensure_ascii=False); self.run = run; self._draft_recovered = True; self._dirty = True
            except Exception:
                pass
        try: run_meta=json.loads(run["metadata_json"] or "{}")
        except Exception: run_meta={}
        status_label=" · PARTIAL / STOPPED" if run_meta.get("stopped_early") or str(run_meta.get("completion_status","")).startswith("PARTIAL") else ""
        recording_label=str(run.get("recording_name", "")).strip() if hasattr(run, "get") else ""
        if not recording_label:
            recording_label=str(run_meta.get("recording_name", "")).strip()
        title_prefix=f"{recording_label} · " if recording_label else ""
        self.setWindowTitle(f"{title_prefix}Transcript editor{status_label} · {run['model_name']} · {run['device']}")
        from .window_state import fit_screen; fit_screen(self,1800,1200)   # v2.83: was 1450 x 900
        self.original_segments=json.loads(run['segments_json'] or '[]')
        self.raw_segments=json.loads(run['raw_segments_json'] or '[]') if 'raw_segments_json' in run.keys() else self.original_segments
        self.speaker_map=json.loads(run['speaker_map_json'] or '{}') if 'speaker_map_json' in run.keys() else {}
        from .people import load as load_people   # v2.89: the campaign's people (main window: People...)
        self._people=load_people(name_db,campaign_id); self._from_person={}
        self.segments=[]
        from .other_readings import line_id
        for n,seg in enumerate(self.original_segments):   # v2.91.1: a transcript never edited has no ids saved: the same ones at every opening, so what is kept by id is found again
            item=copy.deepcopy(seg); item.setdefault('_edit_id',line_id(run['id'],n,seg)); item.setdefault('confirmed_voice_sample',False); self.segments.append(item)
        self._build()
        self._undo_timer=QTimer(self); self._undo_timer.setSingleShot(True); self._undo_timer.setInterval(700); self._undo_timer.timeout.connect(self._undo_capture)
        self._undo_reset()
        self._draft_timer = QTimer(self); self._draft_timer.setSingleShot(True); self._draft_timer.setInterval(1000); self._draft_timer.timeout.connect(self._write_draft)
        if self._draft_recovered: self.history.addItem("Recovered autosaved draft")
        if self.logger:
            self.logger.info("Transcript editor loaded | recording=%s | run=%s | segments=%s | speakers=%s | build_ms=%.1f",
                recording_label or "unknown", self.run["id"], len(self.segments), len(self._speaker_ids()), (time.perf_counter()-build_started)*1000)
        from .window_state import remember, separate; remember(self,layout=EDITOR_LAYOUT)   # v2.46.1: opens at the size and place you left it
        separate(self)   # v2.54: its own window, not always in front of the one it was opened from
        from .notices import attach; attach(self)   # v2.47: yellow note bar at the bottom
        QTimer.singleShot(400,self._note_old_lines)   # v2.63
        QTimer.singleShot(1200,self,self._note_missing_roles)   # v2.83
        QTimer.singleShot(600,self._restore_listening)   # v2.64: the listening choice you used last
        for keys,slot in (("Ctrl+Shift+A","ask"),("Ctrl+Shift+R","roll"),("Ctrl+Shift+D","damage"),("Ctrl+Shift+T","target"),("Ctrl+Shift+O","result")):
            QShortcut(QKeySequence(keys),self,activated=lambda slot=slot: self._on_heard_line(lambda: self._to_roll_slot(slot)))   # v2.64: line → the open Add roll window

    def _to_roll_slot(self,slot):
        """v2.64: Ctrl+Shift+A / R / D / T / O: the selected line goes to the open Add roll window's Asked / Roll /
        Damage / Target / Outcome (what came of it) list."""
        rf=getattr(self,"_roll_finder",None); dlg=getattr(rf,"_add_dlg",None) if rf is not None else None
        try: open_=dlg is not None and dlg.isVisible()
        except RuntimeError: open_=False
        if not open_:
            self._notify("Open the Add roll window first (roll finder or Mark roll at line…)."); return
        dlg.take_editor_line_for(slot)

    def _listen_key(self):
        return "listen_choice"

    def _restore_listening(self):
        if not self.audio_path: return
        if self.name_db is None or not hasattr(self.name_db,"meta_get"):
            i=self.boost_combo.findText("Levelled, as transcribed")
            if i>0: self.boost_combo.setCurrentIndex(i)
            return
        label=self.name_db.meta_get(self._listen_key()) or "Levelled, as transcribed"   # v2.64.1: Levelled unless you chose another
        i=self.boost_combo.findText(label) if label else -1
        if i>0 and self.boost_combo.currentIndex()!=i: self.boost_combo.setCurrentIndex(i)

    def remove_speaker(self):
        """v2.64: take a speaker out of the lists. With no lines: removed after asking. With lines: its lines go to another
        speaker or to no speaker (to check later); Reviewed lines are asked about. Ctrl+Z undoes it."""
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        ids=self._speaker_ids()
        if not ids: self._notify("There are no speakers to remove."); return
        counts={sid:sum(1 for x in current if x.get("speaker_id")==sid) for sid in ids}
        labels=[f"{self._speaker_label(sid)} · {counts[sid]} line(s)" for sid in ids]
        pick,ok=QInputDialog.getItem(self,"Remove speaker","Speaker to remove from the lists:",labels,0,False)
        if not ok: return
        sid=ids[labels.index(pick)]; n=counts[sid]
        if n==0:
            if QMessageBox.question(self,"Remove speaker",f"Remove {self._speaker_label(sid)} (no lines) from the speaker lists?",QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes: return
            self.speaker_map.pop(sid,None); self._speaker_ids_cache=None
            self._populate_speakers(); self._render_segments(); self.history.addItem(f"Removed speaker {sid} (no lines)")
            self._schedule_draft_save(); return
        others=[x for x in ids if x!=sid]
        options=["No speaker (check them later)"]+[f"Move them to {self._speaker_label(x)}" for x in others]
        dest,ok=QInputDialog.getItem(self,"Remove speaker",f"{self._speaker_label(sid)} has {n} line(s). Where should they go?",options,0,False)
        if not ok: return
        target="" if options.index(dest)==0 else others[options.index(dest)-1]
        reviewed=sum(1 for x in current if x.get("speaker_id")==sid and x.get("speaker_confirmed"))
        change_reviewed=True
        if reviewed:
            ans=QMessageBox.question(self,"Reviewed lines",f"{reviewed} of its lines are Reviewed. Change those too?\n\nNo: they keep {self._speaker_label(sid)}, so the speaker stays in the lists for them.",QMessageBox.Yes|QMessageBox.No|QMessageBox.Cancel)
            if ans==QMessageBox.Cancel: return
            change_reviewed=ans==QMessageBox.Yes
        moved=0
        self._undo_capture(); who=self._speakers_before([sid])
        for x in current:
            if x.get("speaker_id")!=sid or (x.get("speaker_confirmed") and not change_reviewed): continue
            x["speaker_id"]=target; moved+=1
            if not target: x["speaker_confirmed"]=False   # a line with no speaker is not Reviewed
        if not any(x.get("speaker_id")==sid for x in current): self.speaker_map.pop(sid,None)
        self.segments=current; self._speaker_ids_cache=None
        self._populate_speakers(); self._render_segments(); self._undo_capture()
        self._speakers_after(who)
        self.history.addItem(f"Removed speaker {sid}: {moved} line(s) → {self._speaker_label(target) if target else 'no speaker'}")
        self._schedule_draft_save()

    def review_duplicates(self,edit_id=None):
        """v2.64: possible duplicates side by side (DuplicateReviewDialog); remove or merge only the lines you choose. edit_id: the line to start at."""
        from .run_import import duplicate_pairs
        from .review_windows import DuplicateReviewDialog
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        pairs=duplicate_pairs(current)
        if not pairs: self._notify("No possible duplicates in this transcript."); return
        dlg=DuplicateReviewDialog(current,pairs,self._speaker_label,fmt_time,self._play_range if self.audio_path else None,self)
        # v2.64.1: not blocking: the editor and other windows stay usable; the choices are applied by line id to the
        # transcript as it is when you press Apply
        dlg.accepted.connect(lambda d=dlg: self._apply_duplicate_review(d.removals(),d.new_times(),d.merges(),d.kept_for()))
        dlg.setAttribute(Qt.WA_DeleteOnClose); dlg.setModal(False); dlg.show()
        if isinstance(edit_id,str): dlg.show_line(edit_id)   # a button passes its checked state
        return dlg

    def _removed_key(self):
        return f"removed_lines|{self.run.get('id','')}"

    def removed_lines(self):
        """v2.64.2: lines you removed as duplicates, remembered (words and time) so an import or a re-transcribe does not
        bring them back."""
        if self.name_db is None or not hasattr(self.name_db,"meta_get"): return []
        try: return json.loads(self.name_db.meta_get(self._removed_key()) or "[]")
        except Exception: return []

    def _remember_removed(self,segs):
        if self.name_db is None or not hasattr(self.name_db,"meta_set") or not segs: return
        from .dedupe import fingerprint
        raw=self.name_db.meta_get(self._removed_key())
        try: json.loads(raw or "[]")
        except ValueError:   # v2.152: kept beside the new list instead of written over
            self.name_db.meta_set(f"removed_lines_damaged|{self.run.get('id','')}",raw)
            self._notify("The list of lines you removed earlier from this transcript cannot be read: an import may bring some of them back. A new list is started; the old one is kept.")
        old=self.removed_lines(); old+= [fingerprint(x) for x in segs]
        try: self.name_db.meta_set(self._removed_key(),json.dumps(old[-2000:],ensure_ascii=False))
        except Exception: pass

    def _apply_duplicate_review(self,removals,stretches,merges=(),kept_for=None):
        gone=set(removals)
        if not gone and not stretches: return
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        from .dedupe import plan_times, still_said
        from .activity_log import result as log_result
        # v2.139: a pair whose words changed since it was listed is not merged: your later words would be lost
        now={x.get("_edit_id"):str(x.get("text") or "").strip() for x in current}
        stale=[m for m in merges if any(now.get(i)!=t for i,t in m["was"].items())]; merges=[m for m in merges if m not in stale]
        for m in stale: gone.discard(m["gone"]); stretches={k:v for k,v in stretches.items() if k!=m["keep"]}
        if stale: self._notify(f"{len(stale)} pair(s) not merged: their words changed meanwhile. Open Review duplicates again.")
        # v2.153: a line goes only while its words stand in a line that stays: the other one may have been removed or changed in the editor meanwhile
        merged={m["gone"] for m in merges}
        alone={i for i,(words,others) in (kept_for or {}).items() if i in gone and i not in merged
               and (now.get(i)!=words or not any(still_said(r,now,gone) for r in others))}
        if alone:
            gone-=alone; stretches={k:v for k,v in stretches.items() if not any(k in r for i in alone for r in kept_for[i][1])}
            self._notify(f"{len(alone)} line(s) not removed: the line it repeats is gone or changed meanwhile, or would go too. Open Review duplicates again.")
        if not gone and not stretches: return
        stretches,refused=plan_times(current,gone,stretches)   # v2.64.2: a time that would push a line over its neighbours is refused
        rev=sum(1 for x in current if x.get("_edit_id") in gone and x.get("speaker_confirmed"))
        stretched=sum(1 for x in current if x.get("_edit_id") in stretches)
        if QMessageBox.question(self,"Remove the chosen lines",f"Remove {len(gone)} line(s)"+(f" ({len(merges)} by merging it into the other)" if merges else "")+(f", {rev} of them Reviewed" if rev else "")
                                +(f", and give {stretched} kept line(s) new times" if stretched else "")
                                +(f". {len(refused)} time change(s) left out: they would overlap the line next to them" if refused else "")
                                +"? Ctrl+Z undoes it.",QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes: return
        self._remember_removed([x for x in current if x.get("_edit_id") in gone])
        self._undo_capture()
        for x in current:
            if x.get("_edit_id") in stretches: x["start"],x["end"]=stretches[x["_edit_id"]]
        for m in merges:
            x=next(x for x in current if x.get("_edit_id")==m["keep"])
            if x["text"]!=m["text"]: x["text"],x["words"]=m["text"],[]
            x["speaker_id"]=m["speaker_id"]
        self.segments=sorted([x for x in current if x.get("_edit_id") not in gone],key=lambda x:(float(x["start"]),float(x["end"])))
        self._render_segments(); self._highlighted_playback_row=-1; self._undo_capture()
        self.history.addItem(f"Removed {len(gone)} line(s) chosen in Review duplicates"+(f", {len(merges)} by merging" if merges else ""))
        self._schedule_draft_save(); log_result("Review duplicates",f"{len(gone)} removed",f"{len(merges)} merged")
        self._came_out("Duplicates removed",self.segments,left=(len(current)-len(gone),self.table.rowCount()))
        if getattr(self,"_times_win",None) is not None: self._times_win.refresh(self._times_win.table.currentRow())   # Tidy times lists them afresh

    def save_voiceprints_now(self):
        """v2.65: save the transcript now, then the main window saves voiceprints from its Reviewed lines (no new run)."""
        main=self.parent()
        if main is None or not hasattr(main,"update_voiceprints_from_review"):
            self._notify("Voiceprints are saved from the main window."); return
        try:
            self.flush_autosave()
        except Exception as exc:
            self._notify(f"Save the transcript first: {exc}"); return
        if not main.update_voiceprints_from_review(self.run["id"]):
            self._notify("No voiceprints saved: run Identify speakers on this transcript once (v2.65 or later), and give each "
                         "player at least 10 seconds of Reviewed lines.")

    def unknown_speakers(self):
        """v2.64: give the lines of speakers with no player set to the right speaker (UnknownSpeakersDialog)."""
        from .review_windows import UnknownSpeakersDialog
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        ids=self._speaker_ids()
        def unknown(sid):
            m=self.speaker_map.get(sid) or {}
            return isinstance(m,dict) and not (m.get("player") or "").strip() and (m.get("role") or "Unknown") in ("Unknown","")
        unk=[sid for sid in ids if unknown(sid) and any(x.get("speaker_id")==sid for x in current)]
        if not unk and not any(not (x.get("speaker_id") or "") for x in current):
            self._notify("Every speaker has a player set, and every line has a speaker."); return
        dlg=UnknownSpeakersDialog(current,ids,unk,self._speaker_label,fmt_time,self._play_range if self.audio_path else None,self)
        # v2.64.1: not blocking; applied by line id to the transcript as it is when you press Apply
        dlg.accepted.connect(lambda d=dlg: self._apply_unknown_speakers(d.changes(),d.tick_reviewed(),d.was))
        dlg.setAttribute(Qt.WA_DeleteOnClose); dlg.setModal(False); dlg.show()

    def _apply_unknown_speakers(self,changes,tick,was=None):
        """was: {edit id: (speaker, Reviewed)} as listed: a line you changed in the editor meanwhile is left (v2.153: a Reviewed line got the other speaker)."""
        if not changes: return
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        if was is not None:
            now={x.get("_edit_id"):(x.get("speaker_id") or "",bool(x.get("speaker_confirmed"))) for x in current}
            left=[i for i in changes if now.get(i)!=was.get(i)]; changes={i:s for i,s in changes.items() if i not in left}
            if left: self._notify(f"{len(left)} line(s) left as they are: you changed their speaker or Reviewed tick since the window was opened.")
            if not changes: return
        if QMessageBox.question(self,"Unknown speakers",f"Give {len(changes)} line(s) their new speaker? Ctrl+Z undoes it.",QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes: return
        self._undo_capture()
        for x in current:
            sid=changes.get(x.get("_edit_id"))
            if sid:
                x["speaker_id"]=sid
                if tick: x["speaker_confirmed"]=True
        self.segments=current; self._speaker_ids_cache=None
        self._populate_speakers(); self._render_segments(); self._undo_capture()
        self.history.addItem(f"Unknown speakers: {len(changes)} line(s) given a speaker")
        self._schedule_draft_save()

    def match_voices(self):
        """v2.82 (B1): name the speaker of each line from its own sound (line_voice, voice_match_worker), then show the lines
        that would change (VoiceMatchDialog)."""
        from . import line_voice as lv
        title="Match voices"
        busy=self._voices_busy()
        if busy: QMessageBox.information(self,title,busy[0].upper()+busy[1:]+"."); return
        if self.name_db is None or not hasattr(self.name_db,"line_voices"): return
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        learned=self._voice_learning(current); own,others=learned["own"],learned["others"]
        if len({who.casefold() for _k,who in own+others})<lv.LEAST_PEOPLE:
            self._notify("Match voices learns from Reviewed lines: set the players in the mapping and mark a few lines of at least two people Reviewed first."); return
        lines={s["_edit_id"]:(self.run["recording_id"],lv.line_key(s)) for s in current if not s.get("speaker_confirmed") and lv.has_sound(s)}
        if not lines: self._notify("Every line is Reviewed: there is nothing to match."); return
        self._voice_request={"roles":learned["roles"],"lines":len(lines),"own":len(own),"others":len(others)}
        self._start_voices(title,lines,learned,self._voices_finished,self._voices_failed)

    def _voices_busy(self):
        """Why voices cannot be compared now, or ""."""
        return self._listening_busy(", so its voices cannot be compared")

    def _listening_busy(self,so=""):
        """Why no model can listen to this recording now, or "". so: what that means, when it is the recording that is missing."""
        if not self.audio_path or not Path(self.audio_path).is_file(): return "the recording file is not available"+so
        if getattr(self,"_range_thread",None) is not None: return "another run is still going or stopping. Try again when it has finished"
        if self._card_busy():
            return "a transcription, speaker identification or other listening is going on in another window. Wait for it to finish: the graphics card holds one large model at a time"
        return ""

    def _card_busy(self):
        """v2.149: a run of the main window, or of any editor (local_model.card_in_use)."""
        from .local_model import card_in_use
        owner=self.parent()
        return card_in_use() or bool(owner is not None and hasattr(owner,"_audio_worker_running") and owner._audio_worker_running())

    def _voice_learning(self,current):
        """The Reviewed lines to learn the voices from (line_voice.learning_lines), and the settings of this campaign."""
        from . import line_voice as lv
        from .config import load_config
        from .campaign_settings import settings_for
        cfg=settings_for(load_config(),self.name_db,self.campaign_id)
        own,others,roles,recs=lv.learning_lines(self.run["recording_id"],current,self._values_raw(current)[2],
            self.name_db.reviewed_versions(self.campaign_id,self.run["id"],bool(cfg.get("voiceprints_share_across_campaigns",True))))
        return {"cfg":cfg,"own":own,"others":others,"roles":roles,"recs":recs}

    def _start_voices(self,title,lines,learned,finished,failed):
        """VoiceMatchWorker on its thread, with a Stop window. The database is read here, before it starts."""
        from . import line_voice as lv
        from .voice_match_worker import VoiceMatchWorker
        cfg,own,others,rec=learned["cfg"],learned["own"],learned["others"],self.run["recording_id"]
        known={k:lv.unpack(v) for k,v in self.name_db.line_voices(learned["recs"]).items()}
        token=""
        try:
            from .credentials import get_huggingface_token
            token=get_huggingface_token()
        except Exception: pass   # the model is on this PC after the first Identify speakers: no token needed then
        worker=VoiceMatchWorker(cfg.get("recordings_dir","recordings"),rec,self.audio_path,lines,own,others,known,token,cfg.get("diarization_device","cpu"),
                                overlaps=self.name_db.overlaps(rec))
        thread=QThread(self); worker.moveToThread(thread)
        progress=WorkBar(title,self)
        progress.canceled.connect(lambda w=worker: self._range_cancel(w))
        worker.progress.connect(progress.say)
        worker.finished.connect(finished); worker.failed.connect(failed)
        self._range_progress=progress
        thread.started.connect(worker.run); thread.finished.connect(self._range_thread_done)
        self._range_thread,self._range_worker=thread,worker
        if self.logger: self.logger.info("%s | run=%s | lines=%d reviewed here=%d elsewhere=%d kept=%d",title,self.run["id"],len(lines),len(own),len(others),len(known))
        thread.start(); progress.show()

    def _voices_failed(self,message):
        self._range_stop_ui()
        if "Stopped." in str(message): self._notify("Stopped. Nothing was changed."); return
        if self.logger: self.logger.error("Match voices failed | %s",message)
        QMessageBox.warning(self,"Match voices",f"The voices could not be compared: {message}\n\nNothing was changed. (It needs the speaker identification "
                            "parts: Identify speakers must work on this PC.)")

    def _voices_finished(self,data):
        from . import line_voice as lv
        from .activity_log import result as log_result
        from .review_windows import VoiceMatchDialog
        self._range_stop_ui()
        req=self._voice_request; found=data["found"]
        if data["new"]: self.name_db.save_line_voices(data["new"])
        if data.get("overlaps") is not None: self.name_db.save_overlaps(self.run["recording_id"],data["overlaps"])
        if not found:
            self._notify("There are too few Reviewed lines to learn the voices from: mark at least 5 lines of two or more people Reviewed."); return
        self.name_db.meta_set(f"voice_match|{self.run['id']}",json.dumps(found))
        self.name_db.meta_set(f"voice_second|{self.run['id']}",json.dumps(getattr(found,"second",{})))
        self._voice_cache=None
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        mapping=self._values_raw(current)[2]
        ids,new=lv.speaker_for({who for who,_p in found.values()},current,mapping,req["roles"])
        sure=sum(1 for _who,p in found.values() if p>=lv.SURE)
        log_result("Match voices",f"{len(found)} lines",f"{sure} sure",f"{len(lv.changes(current,found,ids))} would change",f"{data['seconds']} s")
        def choose(level):   # read afresh: lines change while the window is open (Apply and stay open)
            try:
                rows=self._read_rows()
                if level<=0:   # v2.105: every line its likeliest person, but not for a new voice or somebody who is not here
                    turns=self.name_db.diarization_turns(self.run["id"]) if hasattr(self.name_db,"diarization_turns") else ()
                    from .campaign_settings import settings_for
                    from .config import load_config
                    short=float(settings_for(load_config(),self.name_db,self.campaign_id).get("diarization_short_unknown_seconds",0) or 0)
                    return lv.fill(rows,found,ids,self._values_raw(rows)[2],turns,blanks=not short)
                return lv.changes(rows,found,ids,level)
            except Exception: return []
        people=[(lv.person({**mapping,**new},sid),sid) for sid in dict.fromkeys(ids.values())]
        dlg=VoiceMatchDialog(choose,
                             f"{len(found)} lines not yet Reviewed were compared with {req['own']} Reviewed lines here and {req['others']} in other "
                             f"sessions; the voice is at least 90% sure of {sure}.",self._speaker_label,fmt_time,self._play_range if self.audio_path else None,self,
                             people=sorted((p for p in people if p[0]),key=lambda p:p[0].casefold()))
        dlg.accepted.connect(lambda d=dlg: self._apply_voices(d.changes(),new))
        dlg.apply_now.connect(lambda c: self._apply_voices(c,new))
        dlg.setAttribute(Qt.WA_DeleteOnClose); dlg.setModal(False); self._voice_win=dlg
        dlg.finished.connect(lambda *_: setattr(self,"_voice_win",None)); dlg.show()

    def _apply_voices(self,changes,new):
        """changes: {edit_id: (speaker it had, speaker to give)}. A line you Reviewed or gave a speaker meanwhile is left."""
        from .activity_log import result as log_result
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        self._undo_capture(); n=0; used=set()
        for x in current:
            was,to=changes.get(x.get("_edit_id"),("",""))
            if to and not x.get("speaker_confirmed") and (x.get("speaker_id") or "")==was:
                x["speaker_id"]=to; used.add(to); n+=1
        if not n: self._notify("No lines were changed."); return
        from .people import filled
        self.speaker_map.update(self._values_raw(current)[2])   # what is typed in the mapping now
        for sid,entry in new.items():
            if sid in used: self.speaker_map[sid]=filled(entry,self._people)
        self.segments=current; self._speaker_ids_cache=None
        self._populate_speakers(); self._render_segments(); self._undo_capture()
        self.history.addItem(f"Match voices: {n} line(s) given a speaker"); self._schedule_draft_save()
        log_result("Match voices applied",f"{n} lines")
        self._notify(f"{n} line(s) given a speaker by voice (not ticked Reviewed). Ctrl+Z undoes it. Show → “Voice fits nobody well” lists the doubtful lines.")

    def _voice_found(self):
        """{edit_id: [person, score]} of the last Match voices on this version."""
        if getattr(self,"_voice_cache",None) is None:
            try: self._voice_cache=json.loads(self.name_db.meta_get(f"voice_match|{self.run['id']}") or "{}")
            except Exception: self._voice_cache={}
        return self._voice_cache

    def _voice_guesses(self):
        """v2.83: [(speaker id, person, score)] for the selected line, when its voice fits nobody well (line_voice.two_likeliest)."""
        row=self._key_row()
        return self.voice_guesses_of(self._row_segment(row)) if row>=0 else []

    def voice_guesses_of(self,seg):
        """The same for any line (the phone page shows them with each line)."""
        from . import line_voice as lv
        found=self._voice_found() if self.name_db is not None and hasattr(self.name_db,"meta_get") else {}
        if not found or not lv.is_unsure(seg,found): return []
        if getattr(self,"_voice_second_of",None) is not found:   # read with each new answer of Match voices
            try: self._voice_second=json.loads(self.name_db.meta_get(f"voice_second|{self.run['id']}") or "{}")
            except Exception: self._voice_second={}
            self._voice_second_of=found
        ids={}
        for sid in self._speaker_ids():
            who=lv.person(self.speaker_map,sid)
            if who: ids.setdefault(who.casefold(),sid)
        return lv.two_likeliest(seg,found,self._voice_second,ids)

    def _show_voice_guesses(self,again=True):
        row=self._key_row()
        if row>=0 and self._staged_segment(row) is None and any(self.table.cellWidget(row,c) is None for c in range(6)):
            if again: QTimer.singleShot(0,self,lambda: self._show_voice_guesses(False))   # v2.84.1: the row is just being built (the keyboard focus moved to it): in a moment
            return
        guesses=self._voice_guesses()
        for n,b in enumerate(self.voice_guess_btns):
            b.setVisible(n<len(guesses))
            if n<len(guesses): b.setText(f"{'Alt+Q' if n==0 else 'Alt+W'}: {guesses[n][1]} {guesses[n][2]:.0%}".replace("&","&&"))

    def take_voice_guess(self,n):
        """Alt+Q / Alt+W: the selected line is the likeliest / next likeliest person. v2.110: in the lists of doubtful voices the next line follows
        and plays, as after ✓ Right, next: one click a line, whether its speaker was right or not."""
        from .activity_log import result as log_result
        guesses=self._voice_guesses()
        if n>=len(guesses):
            self._notify("No guess here: these keys work on lines not yet Reviewed whose voice fits nobody well (Show → Voice fits nobody well), after Match voices…."); return
        self._set_speaker(guesses[n][0]); self._show_voice_guesses()
        log_result("Voice guess taken","first" if n==0 else "second")
        if self.speaker_filter.currentData() in ("voice_key","voice") and not (self._ear_on() and self._ear_playing()): self.next_to_check()   # while the sound follows, it goes on by itself

    def _note_old_lines(self):
        """v2.63: say (once, when the transcript opens) how many unreviewed lines repeat Reviewed lines they overlap: old
        lines left beside newer split lines, which also lock a re-transcribed stretch together. Nothing is changed."""
        try:
            from .range_merge import leftover_ids
            n=len(leftover_ids([s for s in self.segments if isinstance(s,dict)]))
        except Exception: return
        if n and not self._out_of_sight(): self._notify(f"{n} unreviewed line(s) repeat the Reviewed lines they overlap (old lines left beside newer ones). "
                           "Show → Possible duplicates lists them. Remove duplicates takes out those with no words of their own "
                           "(after asking); re-transcribing a stretch offers “Remove old line” for the rest.")

    def _build(self):
        root=QVBoxLayout(self)
        root.setSpacing(6)
        playback=QGridLayout()
        self.play_previous_btn=QPushButton("◀ Previous segment")
        self.play_previous_same_btn=QPushButton("◀ Previous same speaker")
        self.set_end_btn=QPushButton("▶ Play start / set end")
        self.play_segment_btn=QPushButton("▶ Play segment")
        self.right_next_btn=QPushButton("✓ Right, next ▶"); self.right_next_btn.clicked.connect(self.right_next)   # v2.106
        self.right_next_btn.setAutoDefault(False)   # Enter in another field must never tick a line
        self.right_next_btn.setFocusPolicy(Qt.NoFocus)   # v2.110: the click must not take you out of the line you type in: with Keys follow the sound another line was ticked
        self.right_next_btn.setToolTip("The selected line is right: tick it Reviewed, go to the next line of the list Show has chosen, and play it. One click instead of three. In a list of "
                                       "lines that are ticked already it says that the words are right, and the line leaves the list. Ctrl+Z takes back the tick.")
        self.play_from_btn=QPushButton("▶ Play from here")
        self.play_filtered_btn=QPushButton("▶ Play shown lines")
        self.play_filtered_btn.setToolTip("Play only the lines the Show filter shows, one after another, from the selected line to the last (from the first when none is selected there).")
        self.pause_btn=QPushButton("Ⅱ Pause")
        self.rewind_btn=QPushButton("↶ 1 second")
        self.stop_btn=QPushButton("■ Stop")
        self.playback_label=SoundNote("Audio ready" if self.audio_path else "Recording path unavailable")
        self.volume_slider=QSlider(Qt.Horizontal); self.volume_slider.setRange(0,100); self.volume_slider.setValue(100); self.volume_slider.setMinimumWidth(120)
        self.volume_label=QLabel("100%"); self.volume_label.setMinimumWidth(36)
        self.boost_combo=QComboBox()
        for label,_filter in LISTEN_OPTIONS: self.boost_combo.addItem(label)
        self.boost_combo.setToolTip("For quiet recordings: listen to a louder copy (above 100%) or the levelled audio Whisper hears. Only changes what you hear; the recording and transcript are untouched. The first time takes a short while to prepare.")
        self.seek_slider=QSlider(Qt.Horizontal); self.seek_slider.setRange(0,0); self.seek_slider.setMinimumWidth(160)
        self.seek_slider.setToolTip("Playback position. Drag or click to jump to any point in the recording.")
        self.seek_label=QLabel("00:00:00 / 00:00:00"); self.seek_label.setMinimumWidth(120)
        self._seek_dragging=False
        self.speed_slider=QSlider(Qt.Horizontal); self.speed_slider.setRange(2,10); self.speed_slider.setValue(4); self.speed_slider.setMinimumWidth(70); self.speed_slider.setMaximumWidth(110)
        self.speed_slider.setToolTip("Playback speed 0.5x to 2.5x (Shift+< slower, Shift+> faster, as on YouTube; Ctrl+[ and Ctrl+] work too). Always starts at 1x when the editor opens; pitch is kept where your Qt version supports it.")
        self.speed_label=QPushButton("1.00x"); self.speed_label.setFlat(True); self.speed_label.setMinimumWidth(48); self.speed_label.setToolTip("Click to reset to normal speed")
        self.speed_slider.valueChanged.connect(self._speed_changed); self.speed_label.clicked.connect(lambda: self.speed_slider.setValue(4))
        self.set_start_here_btn=QPushButton("⇤ Set start = playhead"); self.set_start_here_btn.setToolTip("Set the selected segment's start time to the current playback position.")
        self.set_end_here_btn=QPushButton("⇥ Set end = playhead"); self.set_end_here_btn.setToolTip("Set the selected segment's end time to the current playback position.")
        self.set_start_here_btn.clicked.connect(lambda: self.set_time_from_playhead(0)); self.set_end_here_btn.clicked.connect(lambda: self.set_time_from_playhead(1))
        self.volume_slider.setMinimumWidth(70); self.volume_slider.setMaximumWidth(110)
        # v2.67: one transport bar (it was four rows of buttons). Short labels, the details in the tooltips; the less used
        # commands are under ⋯ More (the buttons still exist, hidden, so keys and greyed-out states work as before).
        for b,text,tip in ((self.play_previous_btn,"◀ Prev",None),(self.play_segment_btn,"▶ Segment",None),
                           (self.play_from_btn,"▶▶ From here","Play from the selected segment on, without stopping."),
                           (self.rewind_btn,"↶ 1s","Jump back one second."),(self.stop_btn,"■","Stop playback.")):
            b.setText(text)
            if tip: b.setToolTip(tip)
        self._more_hidden=QWidget(self); self._more_hidden.hide()
        # v2.68: set start / end at the playhead are back on the bar (used all the time while fixing times)
        self.set_start_here_btn.setText("⇤ Start here"); self.set_end_here_btn.setText("⇥ End here")
        for b in (self.play_filtered_btn,self.play_previous_same_btn): b.setParent(self._more_hidden)
        from PySide6.QtWidgets import QToolButton, QMenu
        self.more_btn=QToolButton(); self.more_btn.setText("⋯ More"); self.more_btn.setPopupMode(QToolButton.InstantPopup)
        self.more_btn.setToolTip("Previous line of the same speaker, events, quests, underlined words.")
        more=QMenu(self.more_btn); more.setToolTipsVisible(True); self._more_actions=[]
        for b in (self.play_previous_same_btn,):   # v2.84: Play shown is a button beside the Show list, bookmarks are under Lines
            act=more.addAction(b.text()); act.setToolTip(b.toolTip()); act.triggered.connect(lambda _=False,btn=b: btn.click()); self._more_actions.append((act,b))
        more.addSeparator()
        # v2.77: events (stretches with a title) and quests, for the session note
        ev=more.addAction("Events… (titled stretches of the session)"); ev.triggered.connect(lambda _=False: self.events_window())
        qu=more.addAction("Quests…"); qu.triggered.connect(lambda _=False: self.quests_window())
        more.addSeparator()
        # v2.77 (N5): words Whisper was least sure of get a dotted underline (only shown; the text is not changed)
        self._underline_doubt=self._meta_flag("underline_doubt",True)
        doubt=more.addAction("Underline words Whisper was unsure of"); doubt.setCheckable(True); doubt.setChecked(self._underline_doubt)
        doubt.setToolTip("A dotted orange underline under words Whisper gave less than 40% confidence. Lines whose text you "
                         "edited have lost Whisper's word list, so they show none.")
        doubt.toggled.connect(self.set_underline_doubt)
        more.aboutToShow.connect(lambda: [ (a.setEnabled(b.isEnabled()), a.setText(b.text())) for a,b in self._more_actions])
        every=more.addAction("Show list: every choice"); every.setCheckable(True); every.setToolTip("The Show list opens with the choices of most use. On: all of them. The same as More choices… in the list.")
        every.toggled.connect(lambda on: self._show_every_choice(on)); self._every_action=every   # v2.136
        self.more_btn.setMenu(more)
        from .flow_layout import FlowLayout   # v2.72: these rows wrap when the window is narrow
        self.transport=FlowLayout(spacing=6)
        # v2.68: three groups with a gap between them: play, times, more
        from .button_group import tag, segment   # v2.89: every group of buttons has its title
        for b,wide in ((self.stop_btn,44),(self.rewind_btn,56),(self.speed_label,56)): b.setMaximumWidth(wide)
        self.sentence_box=QCheckBox("Whole sentence"); self.sentence_box.setFocusPolicy(Qt.NoFocus); self.sentence_box.setChecked(self._meta_flag("whole_sentence",True))   # v2.137
        self.sentence_box.setToolTip("On: a line you play goes on to the end of what is said, also when the sentence goes on in the next line. Off: exactly from its start to its end, "
                                     "to hear whether its times are right. No times are changed.")
        self.sentence_box.toggled.connect(self._sentence_switched); self._sentence=None
        for title,group in (("Play",(self.play_previous_btn,self.play_segment_btn,self.sentence_box,self.right_next_btn,self.play_from_btn,self.pause_btn,self.stop_btn,self.rewind_btn)),
                            ("Times",(self.set_end_btn,self.set_start_here_btn,self.set_end_here_btn)),("",(self.more_btn,))):
            if title: self.transport.addWidget(tag(title))
            for w in group: self.transport.addWidget(w)
            self.transport.addSpacing(6)
        self.transport.addWidget(self.seek_slider,1); self.transport.addWidget(self.seek_label)
        root.addLayout(self.transport)
        self.seek_slider.sliderPressed.connect(lambda: setattr(self,"_seek_dragging",True))
        self.seek_slider.sliderReleased.connect(self._seek_released)
        self.seek_slider.actionTriggered.connect(lambda _a: QTimer.singleShot(0,self._seek_to_slider))
        self.seek_slider.sliderMoved.connect(lambda v: self.seek_label.setText(f"{fmt_time(v/1000)} / {fmt_time(self.player.duration()/1000)}"))
        self.player=QMediaPlayer(self); self.audio_output=QAudioOutput(self); self.player.setAudioOutput(self.audio_output)
        self._play_path=self.audio_path; self._boost_process=None; self._boost_target=None
        try:
            if hasattr(self.player,"setPitchCompensation"): self.player.setPitchCompensation(True)  # keep voices at normal pitch when sped up / slowed
        except Exception: pass
        self.volume_slider.valueChanged.connect(self._volume_changed); self.boost_combo.currentIndexChanged.connect(self._listening_changed)
        if self.audio_path and Path(self.audio_path).is_file(): self.player.setSource(QUrl.fromLocalFile(str(Path(self.audio_path).resolve())))
        else:
            for b in (self.play_segment_btn,self.play_previous_btn,self.play_previous_same_btn,self.play_from_btn,self.play_filtered_btn,self.pause_btn,self.rewind_btn,self.set_end_btn,self.stop_btn,self.volume_slider,self.boost_combo,self.seek_slider,self.set_start_here_btn,self.set_end_here_btn): b.setEnabled(False)
        self.play_segment_btn.clicked.connect(self.play_selected_segment); self.play_previous_btn.clicked.connect(self.play_previous_segment); self.play_previous_same_btn.clicked.connect(self.play_previous_same_speaker); self.play_from_btn.clicked.connect(self.play_from_selected); self.play_filtered_btn.clicked.connect(self.play_filtered_segments); self.set_end_btn.clicked.connect(self.toggle_segment_end_capture)
        self.pause_btn.clicked.connect(self.toggle_pause); self.rewind_btn.clicked.connect(self.rewind_one_second); self.stop_btn.clicked.connect(self.stop_playback)
        self.player.durationChanged.connect(lambda d: self.seek_slider.setRange(0,max(0,int(d))))
        self.player.positionChanged.connect(self._playback_position); self.player.playbackStateChanged.connect(self._playback_state)
        self.player.errorOccurred.connect(self._audio_error)
        self.player.mediaStatusChanged.connect(self._audio_media_status_changed)
        self.media_devices=QMediaDevices(self); self.media_devices.audioOutputsChanged.connect(self._audio_devices_changed)
        self._last_default_output=self._default_output_id()
        self._audio_recovery_pending=False; self._audio_recovery_position=0; self._audio_recovery_resume=False; self._audio_stopping=False
        self._audio_recovery_scroll=None; self._hold_scroll_until=0.0
        self.segment_stop_ms=None
        self._end_capture_row=None
        self._highlighted_playback_row = -1
        from .review_by_ear import Ear
        self._ear=Ear(); self._ear_id=None; self._ear_sel=None; self._clip_done=False; self._key_mark=-1; self._ear_focus=False; self._cursor_in=None   # v2.83: the keys follow the sound
        self._playback_starts = []
        self._playback_intervals = []
        from .flow_layout import FlowLayout
        filter_row=FlowLayout(spacing=6); filter_row.addWidget(tag("Show"))
        self.speaker_filter=QComboBox(); self.speaker_filter.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); self.speaker_filter.setMinimumContentsLength(18)   # v2.72: not as wide as its longest entry
        from . import show_list   # v2.100: the choices, their tips and their headings
        self._filter_extra=[]   # v2.136: the rows that come with "More choices"
        for number,(heading,choices) in enumerate(show_list.GROUPS):
            first=self.speaker_filter.count()
            if number==show_list.SHORT: self._filter_heading(show_list.MORE); self._filter_more=first; first+=1
            if heading: self._filter_heading(heading)
            for key,label,tip in choices:
                self.speaker_filter.addItem(label,key)
                if tip: self.speaker_filter.setItemData(self.speaker_filter.count()-1,tip,Qt.ToolTipRole)
            if number>=show_list.SHORT: self._filter_extra+=range(first,self.speaker_filter.count())
        self._filter_heading(show_list.SPEAKERS)
        self._fixed_filters=self.speaker_filter.count(); self.speaker_filter.setMaxVisibleItems(40)   # all of them without scrolling
        self.speaker_filter.view().viewport().installEventFilter(self)   # a click on More choices opens the rest and keeps the list open
        from .window_state import get_value as _kept; self._show_every_choice(str(_kept("editor/show_every_choice","false")).lower()=="true",keep=False)
        self.speaker_filter.currentIndexChanged.connect(self.apply_speaker_filter)
        filter_row.addWidget(self.speaker_filter)
        self.play_shown_btn=QPushButton("▶ Play shown"); self.play_shown_btn.setToolTip(self.play_filtered_btn.toolTip()+" ■ stops it.")   # v2.83: was only under ⋯ More
        self.play_shown_btn.setEnabled(self.play_filtered_btn.isEnabled()); self.play_shown_btn.setVisible(False)
        self.play_shown_btn.clicked.connect(self.play_filtered_segments); filter_row.addWidget(self.play_shown_btn)
        self.undo_btn=QPushButton("↶ Undo"); self.redo_btn=QPushButton("↷ Redo"); self.find_toggle_btn=QPushButton("🔍 Find / replace"); self.next_unreviewed_btn=QPushButton("Next unreviewed ▶")
        self.undo_btn.setToolTip("Undo the last change to the segments (Ctrl+Z; in a line you typed in, it takes back the typing)"); self.redo_btn.setToolTip("Redo (Ctrl+Y)")
        self.find_toggle_btn.setToolTip("Ctrl+F"); self.find_toggle_btn.setCheckable(True); self.next_unreviewed_btn.setToolTip("Select the next segment you have not ticked Reviewed (Ctrl+J, Ctrl+Shift+J for previous)")
        self.undo_btn.setEnabled(False); self.redo_btn.setEnabled(False)
        self.undo_btn.clicked.connect(self.undo); self.redo_btn.clicked.connect(self.redo); self.find_toggle_btn.toggled.connect(self._toggle_find_bar); self.next_unreviewed_btn.clicked.connect(lambda: self.jump_unreviewed())
        filter_row.addWidget(self.next_unreviewed_btn); filter_row.addSpacing(6); filter_row.addWidget(tag("Edit"))
        for b in (self.undo_btn,self.redo_btn,self.find_toggle_btn): filter_row.addWidget(b)
        # v2.83: how it sounds, on this row: on the playback row they made it wrap onto a second one
        filter_row.addSpacing(6); filter_row.addWidget(tag("Speed")); filter_row.addWidget(self.speed_slider); filter_row.addWidget(self.speed_label)
        self.volume_sign=QLabel("🔊"); filter_row.addWidget(self.volume_sign); filter_row.addWidget(self.volume_slider); filter_row.addWidget(self.volume_label); filter_row.addWidget(self.boost_combo)
        self.small_tools_btn=QPushButton("▸ Tools"); self.small_tools_btn.setCheckable(True); self.small_tools_btn.setAutoDefault(False); self.small_tools_btn.hide()   # v2.136: only in a small window
        self.small_tools_btn.setToolTip("This window is small, so the tools (Check session, Roll finder, What happened …) and the volume are folded away to leave room for the lines. Press to show or hide them.")
        self.small_tools_btn.toggled.connect(self._small_tools); self.transport.insertWidget(self.transport.indexOf(self.more_btn)+1,self.small_tools_btn)
        self.filter_row=filter_row
        filter_row.addStretch(); root.addLayout(filter_row)
        # v2.67: the review tools with where you are in each, and the window toggles, on one line
        self.tools_row=FlowLayout(spacing=6)
        self.tool_rolls_btn=QPushButton("🎲 Roll finder"); self.tool_rolls_btn.clicked.connect(self.roll_finder)
        self.tool_rolls_btn.setToolTip("Open the roll finder. The figure is its own “% checked” as it was last closed.")
        self.tool_gaps_btn=QPushButton("Suggested ranges"); self.tool_gaps_btn.clicked.connect(self.suggest_ranges)
        self.tool_gaps_btn.setToolTip("Gaps with sound and other places Whisper may have missed. The figure counts the gaps you ticked Checked.")
        self.tool_dupes_btn=QPushButton("Review duplicates"); self.tool_dupes_btn.clicked.connect(self.review_duplicates)
        self.tool_dupes_btn.setToolTip("Possible duplicate lines side by side, to remove the ones you choose.")
        # v2.71: notable quotes: the Quotes window (kept quotes and suggestions); Ctrl+Shift+Q keeps the selected line
        self.tool_quotes_btn=QPushButton("❝ Quotes"); self.tool_quotes_btn.clicked.connect(self.quotes_window)
        self.tool_quotes_btn.setToolTip("The quotes you kept for this session and a list of suggestions (lines the table reacted to). "
                                        "Ctrl+Shift+Q keeps the selected line as a quote. Nothing is kept by itself.")
        QShortcut(QKeySequence("Ctrl+Shift+Q"),self,activated=lambda: self.mark_quote() if len(self.table.selectionModel().selectedRows())>1 else self._on_heard_line(self.mark_quote))
        self.tool_points_btn=QPushButton("📜 What happened"); self.tool_points_btn.clicked.connect(lambda _=False: self.points_window())   # v2.83
        self.tool_points_btn.setToolTip("The session as points in order: who did what, to keep, put right or dismiss. Kept points go in the Obsidian session note.")
        self.tool_missed_btn=QPushButton("Missed speech"); self.tool_missed_btn.clicked.connect(lambda _=False: self.missed_speech())   # v2.83: always here (it was also in the lower panel)
        self.tool_missed_btn.setToolTip("Stretches where someone talks and the transcript has no line, with what Whisper heard there: tick the ones to add.")
        # v2.89: in the order of the work: speech that is missing, doubles, words, rolls; then what goes in the notes
        self.suggestion_toggle=QPushButton("Hide suggestions")
        self.tools_row.addWidget(tag("Check"))
        self.check_btn=QPushButton("✔ Check session"); self.check_btn.setAutoDefault(False); self.check_btn.clicked.connect(self.check_session)   # v2.96
        self.check_btn.setToolTip("The way through this session in the order that saves most: who speaks, missed speech, the words that matter, names, rolls, points. "
                                  "It shows how much is left in each step and takes you there.")
        self.tools_row.addWidget(self.check_btn)
        self.readings_btn=QPushButton("🔊 Other readings"); self.readings_btn.setCheckable(True); self.readings_btn.setAutoDefault(False)   # v2.90
        self.readings_btn.setToolTip("While this is on, Whisper listens again to each line by itself, told your names, the speaker's character sheet and what was said just before "
                                     "as you corrected it, and shows up to three other readings of the selected line. Ctrl+1, 2 or 3 takes one. It works just ahead of you, then "
                                     "through the rest of the session, about a third of a second a line on the graphics card. Nothing is changed by itself.")
        self.readings_btn.toggled.connect(self._toggle_readings)
        for b in (self.tool_missed_btn,self.tool_gaps_btn,self.tool_dupes_btn,self.readings_btn,self.suggestion_toggle,self.tool_rolls_btn): self.tools_row.addWidget(b)
        self.tools_row.addSpacing(6); self.tools_row.addWidget(tag("Story"))
        for b in (self.tool_points_btn,self.tool_quotes_btn): self.tools_row.addWidget(b)
        self.voice_guess_btns=[]   # v2.83: who the voice of the selected line is most like, when it is unsure
        for n in range(2):
            b=QPushButton(); b.setAutoDefault(False); b.setFocusPolicy(Qt.NoFocus); b.setVisible(False); b.clicked.connect(lambda _=False,n=n: self._on_heard_line(lambda: self.take_voice_guess(n))); self.voice_guess_btns.append(b)
            b.setToolTip("Match voices is not sure who says the selected line. This gives it this person and ticks Reviewed: play it first. In the lists of doubtful voices "
                         "(Show) the next line then plays by itself. "
                         "On your Reviewed sessions the first was right 6 times in 10, one of the two 8 times in 10.")
        tone(self.playback_label,"dim")
        root.addLayout(self.tools_row)
        self._dupes_timer=QTimer(self); self._dupes_timer.setSingleShot(True); self._dupes_timer.setInterval(2500)
        self._dupes_timer.timeout.connect(self._update_tool_counts)
        self.find_bar=QWidget(); fb=QHBoxLayout(self.find_bar); fb.setContentsMargins(0,0,0,0)
        self.find_edit=QLineEdit(); self.find_edit.setPlaceholderText("Find in transcript text"); self.replace_edit=QLineEdit(); self.replace_edit.setPlaceholderText("Replace with")
        self.find_case=QCheckBox("Match case"); self.find_count=QLabel("")
        self.find_prev_btn=QPushButton("◀"); self.find_next_btn=QPushButton("▶"); self.replace_btn=QPushButton("Replace"); self.replace_all_btn=QPushButton("Replace all…")
        for b in (self.find_prev_btn,self.find_next_btn): b.setMaximumWidth(34)
        for w in (self.find_edit,self.find_prev_btn,self.find_next_btn,self.replace_edit,self.replace_btn,self.replace_all_btn,self.find_case,self.find_count): fb.addWidget(w)
        fb.setStretch(0,2); fb.setStretch(3,2)
        self.find_bar.setToolTip("Searches the segments currently shown (respects the Show filter). Reviewed segments are included, so check before Replace all.")
        self._find_timer=QTimer(self); self._find_timer.setSingleShot(True); self._find_timer.setInterval(300); self._find_timer.timeout.connect(self._update_find_count)
        self.find_edit.textChanged.connect(lambda *_: self._find_timer.start()); self.find_case.toggled.connect(lambda *_: self._find_timer.start())
        self.find_edit.returnPressed.connect(lambda: self.find_step(1))
        self.find_next_btn.clicked.connect(lambda: self.find_step(1)); self.find_prev_btn.clicked.connect(lambda: self.find_step(-1))
        self.replace_btn.clicked.connect(self.replace_current); self.replace_all_btn.clicked.connect(self.replace_all)
        self.find_bar.hide(); root.addWidget(self.find_bar)
        for keys,fn in (("Ctrl+Z",self.undo),("Ctrl+Y",self.redo),("Ctrl+Shift+Z",self.redo),("Ctrl+F",self._focus_find),("F3",lambda: self.find_step(1)),("Shift+F3",lambda: self.find_step(-1)),
                        ("Ctrl+J",lambda: self.jump_unreviewed()),("Ctrl+Shift+J",lambda: self.jump_unreviewed(True)),("Ctrl+]",lambda: self._nudge_speed(1)),("Ctrl+[",lambda: self._nudge_speed(-1)),
                        # v2.46.1: playback and reviewing from the keyboard, also while typing in a line
                        ("Ctrl+Space",self.toggle_play_segment),("Alt+Left",self.play_previous_segment),("Alt+Right",self.play_next_segment),
                        ("Ctrl+Return",lambda: self._on_heard_line(self.review_and_next)),("Ctrl+Enter",lambda: self._on_heard_line(self.review_and_next)),("F1",self.show_shortcuts),
                        # v2.85 (N71): the next line whose words are most likely wrong
                        ("Alt+J",self.next_to_check),("Alt+Return",self.review_and_check_next),("Alt+Enter",self.review_and_check_next),
                        *((f"Ctrl+{n}",lambda n=n: self.readings.apply(n-1)) for n in (1,2,3)),   # v2.90: another reading of the selected line, the one they are shown for (also with "Keys follow the sound")
                        # v2.47: like YouTube, Shift+> faster and Shift+< slower (in steps of 0.25x)
                        (">",lambda: self._nudge_speed(1)),("<",lambda: self._nudge_speed(-1)),
                        ("Ctrl+G",self.go_to_time_ask),   # v2.65: go to a time
                        ("Ctrl+B",lambda: self._on_heard_line(self.toggle_bookmark)),("Ctrl+Shift+B",self.show_bookmarks),   # v2.75
                        ("Ctrl+Shift+Return",lambda: self._on_heard_line(self.review_run)),("Ctrl+Shift+Enter",lambda: self._on_heard_line(self.review_run)))+tuple(
                        # v2.51: Alt+0 … Alt+9 set the selected line to Speaker 00 … 09 and tick Reviewed
                        (f"Alt+{n}",lambda n=n: self._on_heard_line(lambda: self.set_speaker_by_number(n))) for n in range(10))+(
                        ("Alt+Q",lambda: self._on_heard_line(lambda: self.take_voice_guess(0))),("Alt+W",lambda: self._on_heard_line(lambda: self.take_voice_guess(1)))):   # v2.83
            QShortcut(QKeySequence(keys),self,activated=fn)
        self.play_segment_btn.setToolTip("Play the selected segment (Ctrl+Space plays or pauses it)")
        self.play_previous_btn.setToolTip("Select and play the segment before (Alt+←; Alt+→ for the one after)")
        self.pause_btn.setToolTip("Pause or resume (Ctrl+Space)")
        self.coverage_label=ElidedLabel("")
        self._coverage_tip=("Segments ticked 'Reviewed' are locked: Identify / re-check speakers never changes them, and uses them to fix the rest. About a minute per person, in short clips from different parts of the session, is a good start.")
        # v2.47: how much of the transcript is ticked Reviewed, as a bar
        self.review_bar=QProgressBar(); self.review_bar.setRange(0,1); self.review_bar.setValue(0); self.review_bar.setFormat("Reviewed: %v / %m lines (%p%)")
        self.review_bar.setToolTip("Lines ticked Reviewed, out of all lines in this transcript (whatever the Show filter shows).")
        # v2.83: the bar, the reviewed speech per person and the voice guesses share one line (they took three); its height is
        # kept, so the list does not jump when the guesses come and go
        self.review_bar.setFixedWidth(330)
        self.review_row=review_row=QHBoxLayout(); review_row.setSpacing(12); review_row.addWidget(self.review_bar); review_row.addWidget(self.coverage_label,1)
        self.ear_box=QCheckBox("⌨ Keys follow the sound"); self.ear_box.setFocusPolicy(Qt.ClickFocus)   # v2.83
        self.ear_box.setToolTip("On: the review keys (Ctrl+Enter, Alt+0 … 9, Alt+Q / W, Ctrl+Shift+Enter, Ctrl+B, Ctrl+Shift+Q) act on the line you hear, "
                                "not on the line you clicked. That line has ⌨ on orange in front of it, and its number is shown here. A key pressed up to half a second after a "
                                "line ended still goes to that line. While it plays, Ctrl+Enter ticks and does not jump. Paused: the line you paused on, until "
                                "you choose another.\nWhile you type in a line (or clicked in its text) the keys stay with that line: click ▶▶ From here, or a line's number, to leave it.")
        review_row.addWidget(self.ear_box)
        for b in self.voice_guess_btns: review_row.addWidget(b)
        review_row.addStrut(self.tool_points_btn.sizeHint().height())
        root.addLayout(review_row)
        self._coverage_timer=QTimer(self); self._coverage_timer.setSingleShot(True); self._coverage_timer.setInterval(900)
        self._coverage_timer.timeout.connect(self._update_coverage)
        from .lines_table import LinesTable
        self.table=LinesTable(0,7); self.table.setHorizontalHeaderLabels(["Start","End","Speaker","Transcript text","Reviewed","Sample","Said as"])
        # v2.77 (N23): what the line is, guessed (grey) or set by you (click to change)
        self.table.horizontalHeaderItem(6).setToolTip("🎭 in character · 🗨 an NPC speaking (the DM in a role) · 🎲 about the game. "
                                                      "Grey = a guess from the words; click to set it (click again to move on; "
                                                      "after 😂 it goes back to the guess), or right-click to choose from a list. With several "
                                                      "lines selected, all of them get it. Only shown and counted: the line is not changed.")
        self.table.horizontalHeader().setSectionResizeMode(6,QHeaderView.ResizeToContents)
        # v2.47: short headers; the details are in each header's tooltip
        for col,tip in ((0,"Start time, HH:MM:SS.mmm"),(1,"End time, HH:MM:SS.mmm"),
                        (4,"Speaker confirmed: you listened and the speaker is right. Locked: Identify / re-check speakers never changes "
                           "the line and uses it to correct the others. Ctrl+Enter ticks it and moves to the next unreviewed line. Tick or untick one line, then Shift+click another: the shown "
                           "lines between get the same (when ticking, not the lines without a speaker). One Ctrl+Z undoes it."),
                        (5,"Use this line as a voice sample (clean, single-speaker speech, ideally 10-20 seconds).")):
            self.table.horizontalHeaderItem(col).setToolTip(tip)
        self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.Stretch)
        self._staged={}  # segments whose row widgets are not built yet (lazy rows)
        self._visible_timer=QTimer(self); self._visible_timer.setSingleShot(True); self._visible_timer.setInterval(30)
        self._visible_timer.timeout.connect(self._materialise_visible)
        self._prebuild_timer=QTimer(self); self._prebuild_timer.setSingleShot(True); self._prebuild_timer.setInterval(25)
        self._prebuild_timer.timeout.connect(self._prebuild_some)
        self.table.verticalScrollBar().valueChanged.connect(self._schedule_visible_rows)
        self.table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4,QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5,QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setMinimumSectionSize(60)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        # v2.42: on screen the speaker sits with the other controls, after the text (column numbers are unchanged)
        from .column_order import arrange
        arrange(self.table.horizontalHeader(),"editor_segments",[0,1,3,2,4,5])
        self.table.horizontalHeader().setTextElideMode(Qt.ElideNone)
        self.table.horizontalHeader().setMinimumHeight(30)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setColumnWidth(0, 100); self.table.setColumnWidth(1, 100); self.table.setColumnWidth(2, 190); self.table.setColumnWidth(4, 105); self.table.setColumnWidth(5, 100)
        self.table.setAlternatingRowColors(True); self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setWordWrap(True); self.table.verticalHeader().setDefaultSectionSize(36)   # v2.67: was 48
        left_split=QSplitter(Qt.Vertical); left_split.setChildrenCollapsible(False); left_split.setHandleWidth(8)
        left_split.addWidget(self.table)
        # v2.84: under the lines, in one row above the buttons: suggestions side by side (they were a column that took the lines'
        # width). A line without any takes no room; beside the speakers when those are shown.
        suggestion_box=QWidget()
        suggestion_box.setToolTip("Vocabulary suggestions for the selected line: campaign names (70% close or more) and names ticked in D&D books… (by the book's level: Campaign book 75%, Rules 80%, Other 87%; capitalised words only). Double-click one to apply it. Suggestions are never applied automatically.")
        suggestion_layout=QHBoxLayout(suggestion_box); suggestion_layout.setContentsMargins(0,0,0,0)
        self.suggestion_list=QListWidget(); self.suggestion_list.setFlow(QListWidget.LeftToRight); self.suggestion_list.setWrapping(True)
        self.suggestion_list.setResizeMode(QListWidget.Adjust); self.suggestion_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.suggestion_list.setMinimumSize(120,0); suggestion_layout.addWidget(self.suggestion_list,1)
        self.accept_suggestion_btn=QPushButton("Apply selected")
        self.reject_suggestion_btn=QPushButton("Dismiss")
        for b in (self.accept_suggestion_btn,self.reject_suggestion_btn): b.setAutoDefault(False); suggestion_layout.addWidget(b,0,Qt.AlignTop)
        self.accept_suggestion_btn.clicked.connect(self.apply_suggestion); self.reject_suggestion_btn.clicked.connect(self._dismiss_suggestion)
        self.suggestion_list.itemDoubleClicked.connect(lambda item: (self.suggestion_list.setCurrentItem(item),self.apply_suggestion()))
        self.suggestion_box = suggestion_box
        self._suggestion_timer=QTimer(self); self._suggestion_timer.setSingleShot(True); self._suggestion_timer.setInterval(250)
        self._suggestion_timer.timeout.connect(self.update_suggestions)
        self._text_resize_timer=QTimer(self); self._text_resize_timer.setSingleShot(True); self._text_resize_timer.setInterval(70)
        self._pending_resize_editor=None
        self._text_resize_timer.timeout.connect(self._apply_pending_text_resize)
        self.table.horizontalHeader().sectionResized.connect(lambda col,*_: self._refit_built_rows() if col==3 else None)
        self.suggestion_toggle.setCheckable(True)
        self.suggestion_toggle.toggled.connect(lambda on: self.toggle_suggestions(not on))   # v2.83: pressed in = shown (it was lit while hidden)
        # v2.67: the vocabulary suggestions only when you open them; the button shows how many the line has
        root.addWidget(left_split,1)
        self.history_tabs=QTabWidget()
        self.history=QListWidget(); self.history.setWordWrap(True); self.history.setAlternatingRowColors(True)
        self.history_tabs.addTab(self.history, "Audit history")
        # The history lives in its own resizable window so many lines are readable at once.
        self.history_window=QDialog(self); self.history_window.setWindowTitle("Audit history"); self.history_window.resize(760,520)
        self.history_window.setWindowFlag(Qt.WindowMaximizeButtonHint,True)
        hw=QVBoxLayout(self.history_window); hw.addWidget(self.history_tabs)
        from .window_state import remember; remember(self.history_window,"AuditHistory")   # v2.46.1
        self.history_window.finished.connect(lambda *_: self.history_toggle.setChecked(False))
        self.history_toggle=QPushButton("Show audit history",self._more_hidden)   # v2.84: under Transcript
        self.history_toggle.setCheckable(True)
        self.history_toggle.toggled.connect(self._toggle_history)
        self.table.currentCellChanged.connect(self._editor_selection_changed)
        TOOLTIPS={"Split at cursor":"Split the selected segment in two where the text cursor is","⇄ Second voices…":"Listen for what someone said while another person was talking (DiCoW). Adds nothing by itself: the lines it heard are offered in Missed speech…","＋ Add below":"Add an empty segment below the selected one (fills any gap before the next segment)","Remove":"Remove the selected segment","Merge previous":"Merge the selected segment into the one before it",
                  "Remove duplicates…":"Remove unreviewed segments that overlap a reviewed segment and only repeat its words","Add speaker":"Add a new speaker ID","Merge IDs…":"Merge two speaker IDs into one","Undo merge":"Undo the last speaker merge",
                  "Reset…":"Reset speaker assignments","Restore raw":"Restore the original Whisper transcript",
                  "Correct names…":"Find possible misspelled campaign names and fix the ones you tick (nothing changes until you apply; Reviewed segments are never changed)",
                  "Re-transcribe range…":"Run Whisper again on the selected rows' time range (or a range you type), then compare row by row and pick what to use. Reviewed segments are always kept.",
                  "Split at | …":"Split lines where people talk over each other. Type | where a new speaker starts and {name} for who said it, e.g. {Sam} Okay! | {Alex} Yay! | {Kit} Let's go. The name can be a player, nickname or character, or just an initial ({S} for Sam, {DM}); when an initial fits two people you are asked which. With more than one such line it shows what will change first; lines given a name are marked Reviewed. Ctrl+Z undoes it.",
                  "Alternatives…":"Re-transcribe the selected rows' stretch (up to 2 minutes) three ways: a more careful search (beam size 10), with your campaign names as a prompt, and looser (a little randomness, quieter speech kept). Shows the versions side by side; the one you pick opens in the compare window. Reviewed segments are always kept.",
                  "Roll finder…":"Find the checks asked for in this session and what people said they rolled, next to the bonus on their character's D&D Beyond snapshot. Read-only.",
                  "Mark roll at line…":"For the selected line: add a roll the roll finder missed (who, kind, number), or show this line's roll in the roll finder. Kept with your roll finder choices.",
                  "Review duplicates…":"v2.64: each possible duplicate pair side by side with ▶ for each line: choose Remove A, Remove B or Keep both. Nothing is removed until you apply and say yes; Ctrl+Z undoes it.",
                  "Remove speaker…":"v2.64: take a speaker out of the lists. One with no lines goes after asking; one with lines: you choose who gets them (or no speaker, to check later). Reviewed lines are asked about.",
                  "Match voices…":"Listens to every line on its own and compares it with the lines you marked Reviewed, here and in other sessions, then shows which lines would get another speaker. You choose what to apply; Reviewed lines are never changed. Works best after Identify speakers and setting the players.",
                  "Unknown speakers…":"v2.64: the lines of speakers with no player set (and lines with no speaker): listen and give them to the right speaker, one by one or all at once.",
                  "Save voiceprints":"v2.65: save the voices of the speakers you marked Reviewed now, for Identify speakers in other sessions (also done when the editor closes). Needs one speaker identification run on this transcript with v2.65 or later; it does not run one.",
                  "Suggested ranges…":"List places where Whisper may have missed or garbled speech (gaps with sound, repeated text, low confidence, very long segments), listen to them and re-transcribe the ones you choose. Nothing changes from the list itself."}
        # v2.84: the buttons that were in three boxes under the lines. The ones the log shows are used most stay buttons, always
        # there; the others are in three menus named after what they work on. Each command is in one place only.
        self.action_btns=[]
        for label,fn in (("＋ Add below",self.add_below),("Split at cursor",self.split_at_cursor),("Merge previous",self.merge_previous),
                         ("Remove",self.remove_selected),("Match voices…",self.match_voices),("Unknown speakers…",self.unknown_speakers),
                         ("Correct names…",self.correct_names),("Re-transcribe range…",self.retranscribe_range),("⇄ Second voices…",self.second_voices)):
            b=QPushButton(label); b.setAutoDefault(False); b.clicked.connect(lambda _=False,fn=fn: fn()); b.setToolTip(TOOLTIPS[label]); self.action_btns.append(b)
        def menu_button(name,tip,items):
            btn=QToolButton(); btn.setText(name); btn.setToolTip(tip); btn.setPopupMode(QToolButton.InstantPopup)
            menu=QMenu(btn); menu.setToolTipsVisible(True)
            for item in items:
                if item is None: menu.addSeparator(); continue
                label,fn,keys,item_tip=(tuple(item)+("",""))[:4]
                act=menu.addAction(label+(f"\t{keys}" if keys else ""))   # after the tab: shown as the shortcut (the key itself is set above)
                act.setToolTip(item_tip or TOOLTIPS[label]); act.triggered.connect(lambda _=False,fn=fn: fn())
            btn.setMenu(menu); return btn
        self.lines_btn=menu_button("Lines","More for the selected lines: split by speaker, bookmarks, tick several, add a roll, remove duplicates.",[
            ("Split at | …",self.split_markup,"Enter in a line with |"),None,
            ("Bookmark this line",self.toggle_bookmark,"Ctrl+B","Mark the selected line to come back to; press again to take the mark off. Show → ★ Bookmarked lines lists them."),
            ("Bookmarks…",self.show_bookmarks,"Ctrl+Shift+B","Choose a bookmarked line to go to."),None,
            ("Tick Reviewed to the next speaker change",self.review_run,"Ctrl+Shift+Enter","Ticks Reviewed on the selected line and on the lines straight after it by the same speaker that are showing, up to the next line by someone else. For a stretch you listened to in one go. One Ctrl+Z undoes it."),
            ("Next line to check",self.next_to_check,"Alt+J","Goes to the next line whose words are most likely wrong (① Check first, then ② Check next), plays it and puts the cursor before the word Whisper was least sure of. The other lines stay in sight. Alt+Enter ticks the line you are on Reviewed and does the same."),None,
            ("Mark roll at line…",self.mark_roll),None,("Remove duplicates…",self.remove_duplicates)])
        self.speakers_btn=menu_button("Speakers","More for the speakers: add, merge or remove one, voiceprints, remembered initials.",[
            ("Add speaker",self.add_speaker),("Merge IDs…",self.merge_speakers),
            ("Undo merge",self.undo_speaker_merge),("Remove speaker…",self.remove_speaker),None,("Save voiceprints",self.save_voiceprints_now),
            ("Forget remembered initials",self.forget_initials,"","When an initial in {…} fits two people you are asked once and the answer is remembered for the campaign. This forgets those answers."),
            None,("Reset…",self.reset_speaker_assignments)])
        self.transcript_btn=menu_button("Transcript","More for the transcript: a stretch three ways, audit history, Whisper's own transcript.",[
            ("Alternatives…",self.alternatives),
            ("Tidy times…",self.tidy_times,"","Finds the lines whose start or end is not where their words are heard, mostly lines whose text was corrected, split or typed in. You listen and take or leave each one."),None,
            ("Show audit history",self.history_toggle.click,"","Every change made to this transcript, in a window of its own."),("Restore raw",self.restore_raw_transcript)])
        self._history_action=next(a for a in self.transcript_btn.menu().actions() if a.text()=="Show audit history")
        self.players_box=QWidget()
        ml=QVBoxLayout(self.players_box); ml.setContentsMargins(0,0,0,0); ml.setSpacing(4); ml.addWidget(self._roles_button(),0,Qt.AlignLeft)
        self.players_box.setToolTip("Map the physical speaker to a player or DM. Character is optional; the DM remains one speaker regardless of NPC voices.")
        self.mapping_table=QTableWidget(0,6); self.mapping_table.setHorizontalHeaderLabels(["Speaker ID","Role","Player","Nicknames","Character","In notes"])
        for col,tip in ((2,"Player / person"),(3,"Other names this player goes by"),(4,"Optional"),(5,"Include this speaker in the notes")): self.mapping_table.horizontalHeaderItem(col).setToolTip(tip)
        # v2.84: every column as wide as what is in it; narrower than all of them, the table scrolls sideways by itself
        self.mapping_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.mapping_table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        ml.addWidget(self.mapping_table,1)
        if self._people:   # v2.89: a click on Player opens the list of the campaign's people (another name can still be typed)
            from .people_window import PersonDelegate
            self.mapping_table.setItemDelegateForColumn(2,PersonDelegate(self._people_to_offer,self.mapping_table))
            self.mapping_table.cellClicked.connect(lambda r,c: self.mapping_table.editItem(self.mapping_table.item(r,2)) if c==2 else None)
        # v2.84: the lower part: the speakers (shown or folded with one button), a divider to drag, and the suggestions beside them.
        # With the speakers folded only a line's suggestions are there, one row high.
        self._lower=QSplitter(Qt.Horizontal); self._lower.setHandleWidth(8); self._lower.setChildrenCollapsible(False)
        self._beside=QWidget()   # keeps the divider when the suggestions are switched off
        for w in (self.players_box,self.suggestion_box,self._beside): self._lower.addWidget(w)
        for i,stretch in enumerate((0,1,1)): self._lower.setStretchFactor(i,stretch)
        left_split.addWidget(self._lower); left_split.setStretchFactor(0,1); left_split.setStretchFactor(1,0)
        self._left_split=left_split
        self.panel_btn=QPushButton(); self.panel_btn.setCheckable(True); self.panel_btn.setAutoDefault(False)
        self.panel_btn.setToolTip("Show or hide the speakers under the lines: who each one is, their role and character. Remembered, with the height and width you drag them to.")
        self._panel_height=self._players_width=None
        left_split.splitterMoved.connect(self._panel_dragged); self._lower.splitterMoved.connect(self._players_dragged)
        self._populate_speakers()
        self._refresh_filter_speakers()
        self._mapping_refresh_timer=QTimer(self); self._mapping_refresh_timer.setSingleShot(True); self._mapping_refresh_timer.setInterval(350)
        self._mapping_refresh_timer.timeout.connect(self._flush_mapping_refresh)
        self.mapping_table.itemChanged.connect(self._mapping_item_changed)
        self.mapping_table.itemChanged.connect(self._schedule_draft_save)
        keys=tone(QLabel("F1: keys"),"dim"); keys.setToolTip("F1 lists the keyboard shortcuts. Edit words, times and speakers; the recording and Whisper's own output never change.")
        self.bottom_row=FlowLayout(spacing=6)   # wraps when the window is narrow, like the rows at the top
        # v2.89: three titled segments; the title is the menu with the rarer commands
        a=self.action_btns
        for title,widgets in ((self.lines_btn,a[0:4]),(self.speakers_btn,(self.panel_btn,*a[4:6])),(self.transcript_btn,a[6:9])):
            self.bottom_row.addWidget(segment(title,widgets))
        # v2.92: one button instead of Save & close and Close (every change is saved as you go, so both did the same), at the end of the row above the
        # lines; the row it needed under the lines is gone
        self.close_btn=QPushButton("Save && close"); self.close_btn.setAutoDefault(False); self.close_btn.clicked.connect(self.accept)
        self.close_btn.setToolTip("Closes this window. Every change is saved as you make it, so closing it any other way (the X, Esc) saves as well.")
        for w in (keys,self.close_btn): self.review_row.addWidget(w)
        self.bottom_row.addWidget(self.playback_label)   # only there while it has something to say
        from .readings_panel import ReadingsPanel   # v2.90
        self.readings=ReadingsPanel(self); root.addWidget(self.readings)
        root.addLayout(self.bottom_row)
        self._render_segments()
        self._load_history()
        self._update_coverage()
        # v2.136: a small window: the tools behind one button, the commands under the lines in their three menus
        from PySide6.QtGui import QAction
        from .small_window import Folded,SmallWindow
        self._small=False; self._lower_buttons=Folded([*self.action_btns,self.panel_btn]); self._small_actions=[]
        items=[self.tools_row.itemAt(i).widget() for i in range(self.tools_row.count())]
        self._tools_folded=Folded([w for w in items if w is not None]+[self.volume_sign,self.volume_slider,self.volume_label,self.boost_combo])
        for btn,buttons in ((self.lines_btn,self.action_btns[0:4]),(self.speakers_btn,(self.panel_btn,*self.action_btns[4:6])),(self.transcript_btn,self.action_btns[6:9])):
            menu=btn.menu(); before=menu.actions()[0]; line=menu.insertSeparator(before); line.setVisible(False); self._small_actions.append((line,None))
            for b in buttons:
                act=QAction(b.text(),menu); act.setToolTip(b.toolTip()); act.triggered.connect(lambda _=False,b=b: b.click()); act.setVisible(False); menu.insertAction(line,act); self._small_actions.append((act,b))
            menu.aboutToShow.connect(lambda: [(a.setText(b.text()),a.setEnabled(b.isEnabled())) for a,b in self._small_actions if b is not None])
        self._small_watch=SmallWindow(self,self._set_small)
        from .window_state import get_value
        try: self._panel_height=int(get_value("editor/speakers_height",0)) or None
        except (TypeError,ValueError): self._panel_height=None
        try: self._players_width=int(get_value("editor/players_width",0)) or None
        except (TypeError,ValueError): self._players_width=None
        self.ear_box.setChecked(str(get_value("editor/keys_follow_sound","false")).lower()=="true")   # v2.83
        if self.ear_box.isChecked(): self._ear_switched(True)
        self.ear_box.toggled.connect(self.toggle_ear)
        self.panel_btn.setChecked(str(get_value("editor/panel_open","false")).lower()=="true")
        self.panel_btn.toggled.connect(self.toggle_panel)
        self._update_panel_button()
        self.suggestion_toggle.setChecked(str(get_value("editor/suggestions_folded","true")).lower()!="true")   # v2.83: a new name, so it starts folded once
        self.toggle_suggestions(not self.suggestion_toggle.isChecked())
        QTimer.singleShot(0,self._fit_lower)
        QTimer.singleShot(0,self._update_tool_counts)

    # ---- undo / redo: snapshots of the segment list, taken after each pause in editing ----
    @staticmethod
    def _state_key(segs):
        return [(s['_edit_id'],round(float(s['start']),3),round(float(s['end']),3),s['speaker_id'],s['text'],bool(s['speaker_confirmed']),bool(s['confirmed_voice_sample'])) for s in segs]

    def _undo_reset(self):
        self._undo_stack=[]; self._redo_stack=[]
        try: self._undo_state=self._read_rows(); self._undo_key=self._state_key(self._undo_state)
        except Exception: self._undo_state=None; self._undo_key=None
        self._update_undo_buttons()

    @_log_if_slow()
    def _undo_capture(self):
        timer=getattr(self,"_undo_timer",None)
        if timer is not None: timer.stop()
        if getattr(self,"_undo_key",None) is None: self._undo_reset(); return
        try: cur=self._read_rows(); self._shared_rows=(self._rows_version,cur)   # always a fresh read; the others may use it
        except Exception: return  # half-typed timestamp: capture on the next pause
        key=self._state_key(cur)
        if key==self._undo_key: return
        self._undo_stack.append(self._undo_state); del self._undo_stack[:-100]
        self._redo_stack.clear(); self._undo_state=cur; self._undo_key=key
        self._update_undo_buttons()

    def _update_undo_buttons(self):
        if hasattr(self,"undo_btn"):
            self.undo_btn.setEnabled(bool(getattr(self,"_undo_stack",None) or getattr(self,"_ok_said",None))); self.redo_btn.setEnabled(bool(getattr(self,"_redo_stack",None)))

    @staticmethod
    def _who_is(m):
        """What an entry of the speaker map says, to compare two."""
        role=(m or {}).get("role") or "Unknown"
        if role=="Unknown" and not any(str((m or {}).get(f) or "").strip() for f in ("player","character","player_nicknames")): return None   # nobody yet
        return (role,*(str(m.get(f) or "").strip() for f in ("player","character","player_nicknames")),bool(m.get("include_in_notes",role in {"Player","DM"})))

    def _free_speaker_id(self):
        """The first number no speaker has, nor one that Undo merge or Ctrl+Z may bring back (v2.153: they became one person)."""
        taken=set(self._speaker_ids())|{sid for was,_now in getattr(self,"_speaker_steps",{}).values() for sid in was}|({self._speaker_merge_undo["source"]} if self._speaker_merge_undo else set()); n=1
        while f"SPEAKER_{n:02d}" in taken: n+=1
        return f"SPEAKER_{n:02d}"

    def _speakers_typed(self):
        """What is typed and ticked in the speaker list now, into speaker_map."""
        self.speaker_map.update({k:v for k,v in self._values_raw([])[2].items() if k in self.speaker_map and not str(k).startswith("_")})

    def _speakers_before(self,sids):
        """v2.153: who these speakers are before a command that changes speaker_map; give the answer to _speakers_after when it is done. Ctrl+Z of that
        command (and only of that one) then brings back who they are too: the lines came back, but their speakers were nobody."""
        self._speakers_typed(); return hash(tuple(self._undo_key or ())),{sid:copy.deepcopy(self.speaker_map.get(sid)) for sid in sids}

    def _speakers_after(self,before):
        at,was=before; now=hash(tuple(self._undo_key or ()))
        if at!=now: self.__dict__.setdefault("_speaker_steps",{})[at,now]=(was,{sid:copy.deepcopy(self.speaker_map.get(sid)) for sid in was})

    def _speakers_back(self,state,undoing):
        left,to=hash(tuple(self._undo_key or ())),hash(tuple(self._state_key(state))); steps=getattr(self,"_speaker_steps",{})
        step=steps.get((to,left) if undoing else (left,to))
        if not step: return
        put,there=step if undoing else step[::-1]
        self._speakers_typed()
        for sid,entry in put.items():
            if self._who_is(self.speaker_map.get(sid))!=self._who_is(there[sid]): continue   # you typed something else since
            if entry is None: self.speaker_map.pop(sid,None)
            else: self.speaker_map[sid]=copy.deepcopy(entry)
        self._populate_speakers()

    def _restore_state(self,state,label):
        from .activity_log import result
        result(label,f"lines={len(state)}")
        row=self.table.currentRow(); in_list=self.table.hasFocus()
        self.segments=[dict(s) for s in state]; self._speaker_ids_cache=None
        self._speakers_back(state,label=="Undo")
        left,to=hash(tuple(self._undo_key or ())),hash(tuple(self._state_key(state))); undoing=label=="Undo"   # v2.155: the roll choices that went along
        moved=getattr(self,"_choice_steps",{}).get((to,left) if undoing else (left,to))
        if moved: self._put_choices(moved,back=undoing)
        self._render_segments(); self._highlighted_playback_row=-1
        if self.table.rowCount(): self.table.setCurrentCell(min(max(row,0),self.table.rowCount()-1),3)
        if in_list: self._focus_to_list()   # v2.83: so the next Ctrl+Z undoes the step before, not typing in the text
        self._undo_state=[dict(s) for s in state]; self._undo_key=self._state_key(state)
        self._update_undo_buttons(); self.history.addItem(label); self._schedule_draft_save()
        self._came_out(f"{label} in the editor",state)

    def undo(self):
        self._undo_capture()
        if self._take_back_ok(): return
        if not self._undo_stack: return
        self._redo_stack.append(self._undo_state); state=self._undo_stack.pop()
        self._restore_state(state,"Undo")

    def redo(self):
        self._undo_capture()
        if not self._redo_stack: return
        self._undo_stack.append(self._undo_state); state=self._redo_stack.pop()
        self._restore_state(state,"Redo")

    # ---- jump to next unreviewed ----
    def _row_reviewed(self,row):
        staged=self._staged_segment(row)
        if staged is not None: return bool(staged.get('speaker_confirmed',False))
        w=self.table.cellWidget(row,4)
        return bool(w and w.isChecked())

    def go_to_time_ask(self):
        """v2.65 (Ctrl+G): type a time (1:22:14, 82:14 or seconds) and go to the line said then."""
        from .coverage import parse_time
        text,ok=QInputDialog.getText(self,"Go to time","Time (h:mm:ss, m:ss or seconds):")
        if not ok or not text.strip(): return
        t=parse_time(text)
        if t is None:
            self._notify(f"“{text}” is not a time: try 1:22:14."); return
        self.go_to_time(t)

    def go_to_time(self,start):
        """v2.50.1: go to the last line that starts at or before this time."""
        found=-1
        for row in range(self.table.rowCount()):
            if float(self._row_segment(row).get("start",0) or 0)<=float(start)+0.05: found=row
        if found>=0: self._go_to_row(found,focus=True)   # v2.54: and stays there when you click into the editor
        return found

    def _go_to_row(self,row,focus=False):
        """v2.54: the rows around the target are built before scrolling (building a row changes its height, which moved
        the target off centre), and focus=True also puts the keyboard focus in that line's text. The editor remembers
        which text box had the focus: without this, clicking back into the editor gave the focus back to the old
        line's box, and the table jumped back to that line."""
        n=self.table.rowCount()
        if not (0<=row<n): return
        for r in range(max(0,row-6),min(n,row+7)):
            if not self.table.isRowHidden(r): self._ensure_row(r)
        index=self.table.model().index(row,3)
        self.table.setCurrentCell(row,3)
        self.table.scrollTo(index,QAbstractItemView.PositionAtCenter)
        self._materialise_visible(margin=5)
        self.table.scrollTo(index,QAbstractItemView.PositionAtCenter)   # rows just built may have changed height
        if focus:
            w=self.table.cellWidget(row,3)
            if w is not None: w.setFocus()

    def jump_unreviewed(self,backwards=False):
        n=self.table.rowCount(); cur=self.table.currentRow()
        order=list(range(cur-1,-1,-1))+list(range(n-1,cur,-1)) if backwards else list(range(cur+1,n))+list(range(0,max(cur,0)+1 if cur>=0 else 0))
        from .show_list import TICKED
        ticked=self.speaker_filter.currentData() in TICKED   # v2.106: these lists hold ticked lines: the next one shown
        for r in order:
            if r<0 or r>=n or self.table.isRowHidden(r) or (self._row_reviewed(r) and not ticked): continue
            self._go_to_row(r); return True
        self._notify("There is no other line in this list." if ticked else "Every segment currently shown is ticked Reviewed.")
        return False

    def _check_groups(self):
        """{"first", "next", "rest"}: the ids of the lines not yet Reviewed, by how likely their words are wrong (doubt.check_order)."""
        from .doubt import check_order
        now={}
        for row in range(self.table.rowCount()):
            seg=self._row_segment(row); now[seg["_edit_id"]]=seg
        old={x.get("_edit_id"):x for x in self.segments}
        return check_order([dict(seg,words=old.get(eid,{}).get("words") if old.get(eid,{}).get("text","").strip()==seg["text"] else []) for eid,seg in now.items()])

    def next_to_check(self):
        """v2.85 (N71, Alt+J): the next shown line of ① Check first (when none is left, ② Check next), with every other line still there
        to read: it plays, and the cursor stands before the word Whisper was least sure of. Nothing is changed."""
        from .doubt import doubtful_words
        from .show_list import WALKED
        n=self.table.rowCount(); cur=self._selected_row()
        mode=self.speaker_filter.currentData(); ticked=mode in ("words","readings","readings_key")   # v2.87: the ticked lines whose words nobody checked; v2.90
        groups={"first":self._words_to_check() if mode=="words" else self.readings.key_rows(self._words_ok()) if mode=="readings_key" else self.readings.better_rows(self._words_ok()),"next":set()} if ticked else {} if mode in WALKED else self._check_groups()
        shown=[(r,self._row_edit_id(r)) for r in list(range(cur+1,n))+list(range(0,cur+1)) if not self.table.isRowHidden(r)]
        if mode in WALKED: groups={"first":{eid for r,eid in shown if not self._row_reviewed(r)},"next":set()}   # v2.106: a third of the voice list was passed over
        for name in ("first","next"):
            left=[r for r,eid in shown if eid in groups[name]]
            if not left: continue
            row=left[0]; self._go_to_row(row,focus=True)
            words=next((x.get("words") for x in self.segments if x.get("_edit_id")==self._row_edit_id(row)),None)
            marks=doubtful_words({"text":self._row_text(row),"words":words},1.01); box=self._cw(row,3)
            if marks and box is not None:
                at=box.textCursor(); at.setPosition(min(marks,key=lambda m: m[3])[0]); box.setTextCursor(at)
                if box.hasFocus(): self._cursor_in=self._cursor_of(box)   # put there by the program: the review keys go on working
            from .activity_log import once
            once("Next line to check",str(mode) if mode in WALKED else "Check first" if name=="first" else "Check next")
            self.play_selected_segment()
            self._notify(f"Line {row+1}: {len(left)} left with words to check. Alt+Enter: these words are right." if ticked else
                         f"Line {row+1}: {len(left)} left in this list. ✓ Right, next (Alt+Enter) when it is right as it is." if mode in WALKED else
                         f"Line {row+1}: {len(left)} left of {'① Check first' if name=='first' else '② Check next'} in the lines shown.")
            return
        self._notify("No line left in this list." if mode in WALKED else "No line left to check first or next in the lines shown.")

    # ---- v2.96: Check session (session_check, session_check_window)
    def check_session(self):
        from .session_check_window import SessionCheckWindow, read_good
        from .session_check import KEY
        if not hasattr(self.name_db,"meta_get"): return
        win=getattr(self,"_check_win",None)
        try:
            if win is not None and win.isVisible(): win.refresh(); win.raise_(); win.activateWindow(); return win
        except RuntimeError: pass
        rid=self.run["id"]
        win=SessionCheckWindow(self._check_counts,self._check_go,lambda: read_good(self.name_db,rid),lambda keys: self.name_db.meta_set(KEY.format(rid),json.dumps(keys)),
                               Path(str(self.run.get("recording_name") or "")).stem,self,counted=self._keep_check_state)
        win.setAttribute(Qt.WA_DeleteOnClose,True); self._check_win=win; win.show(); return win

    def _keep_check_state(self,steps):
        """v2.101: what Check session just counted, kept with this version for the main window's list (written only when it changed)."""
        from datetime import date
        from .session_check import STATE_KEY,state
        key=STATE_KEY.format(self.run["id"]); now=json.dumps(state(steps,date.today().isoformat()),ensure_ascii=False)
        if self.name_db.meta_get(key)!=now: self.name_db.meta_set(key,now)

    def _voice_key_rows(self):
        """v2.98: the ids of the unsure voices that matter: a sentence, a number, or a roll or point rests on the line."""
        from .line_voice import is_unsure
        from .other_readings import words_of
        found=self._voice_found(); rows=[s for s in (self._row_segment(r) for r in range(self.table.rowCount())) if is_unsure(s,found)]
        if not rows: return set()
        rests=self.readings.rests_on(); words={s["_edit_id"]:words_of(s["text"]) for s in rows}
        return {eid for eid,w in words.items() if len(w)>=6 or eid in rests or any(x.isdigit() for x in w)}

    def _check_counts(self):
        from . import missed_speech as ms
        from .compare_logic import heard_words_index,words_as_heard
        from .line_voice import SURE,has_sound,is_unsure,person
        from .other_readings import LONGEST,words_of
        from .session_list import ROLL_PROGRESS_KEY,read_json
        db,rid=self.name_db,self.run["id"]; rows=[self._row_segment(r) for r in range(self.table.rowCount())]
        voices=self._voice_found(); kept=self.readings.readings(); ok=self._words_ok(); heard=heard_words_index(self.raw_segments)
        missed=self._missed_kept(); rolls=read_json(db.meta_get(ROLL_PROGRESS_KEY.format(rid)),None)
        rolls=rolls if isinstance(rolls,dict) and rolls.get("rows") is not None else None
        rf=getattr(self,"_roll_finder",None)   # open: its figures as they are now (they are saved when it closes)
        try:
            now=getattr(rf,"_progress_figures",None) if rf is not None and rf.isVisible() else None
            if now and len(now)>2 and now[2] is not None: rolls={"done":now[1],"rows":now[2]}
        except RuntimeError: pass
        open_lines=[s for s in rows if not s["speaker_confirmed"]]
        who=lambda s: str(person(self.speaker_map,s["speaker_id"]) or "").casefold()
        points=[p for p in db.session_points(self.run["recording_id"])] if self.run.get("recording_id") else []
        reviewed=bool(rows) and all(s["speaker_confirmed"] for s in rows)
        return {"voices_known":bool(voices) or reviewed,"voices":len(self._voice_key_rows()),"voices_small":sum(is_unsure(s,voices) for s in rows),
                "voices_other":sum(s["_edit_id"] in voices and float(voices[s["_edit_id"]][1])>=SURE and str(voices[s["_edit_id"]][0]).casefold()!=who(s) for s in open_lines),
                "voices_new":sum(s["_edit_id"] not in voices and has_sound(s) for s in open_lines) if voices else 0,
                "missed_known":missed is not None,"missed":len(ms.still_missing(missed,rows)) if missed else 0,
                "listened":len(kept),"unread":sum(s["_edit_id"] not in kept and s["_edit_id"] not in ok and words_as_heard(s,heard) for s in rows if words_of(s["text"]) and 0.15<=float(s["end"])-float(s["start"])<=LONGEST),
                "words":len(self.readings.key_rows(ok)) if kept else 0,
                "rolls_known":rolls is not None,"rolls":max(0,int(rolls["rows"])-int(rolls.get("done") or 0)) if rolls else 0,"rolls_all":int(rolls["rows"]) if rolls else 0,
                "points_known":bool(points),"points":sum(p["state"]=="suggested" for p in points)}

    def _check_go(self,key,start):
        """Do a step of Check session: start what has to run first, or show what is left."""
        def show(mode):
            if self.speaker_filter.currentData()==mode: self.apply_speaker_filter()   # the same list again, as it is now
            else: self.speaker_filter.setCurrentIndex(self.speaker_filter.findData(mode))
            self.raise_(); self.activateWindow()
            if mode in ("readings_key","voice_key"): self.next_to_check()   # v2.106: the voices too
        if key=="voices": self.match_voices() if start else show("voice_key")
        elif key=="missed": self.missed_speech()
        elif key=="words": self.readings_btn.setChecked(True) if start else show("readings_key")
        elif key=="names": self.correct_names()
        elif key=="rolls": self.roll_finder()
        elif key=="points": self.points_window()

    def _toggle_readings(self,on):
        """v2.90: Other readings on or off (readings_panel)."""
        if not on: self.readings.stop(); return
        why=self.readings.start()
        if why:
            self.readings_btn.setChecked(False); self._notify(f"Other readings cannot start: {why}.")

    def _words_ok(self):
        """v2.87: the ids of Reviewed lines whose words you checked and left as they are (app_metadata, per version)."""
        try: return set(json.loads(self.name_db.meta_get(f"words_ok|{self.run['id']}") or "[]"))
        except Exception: return set()

    def _words_to_check(self):
        """v2.87: ids of Reviewed lines (often ticked for the speaker only) whose words are still Whisper's and are among the 30% it
        doubts most. A line leaves when its words are changed or marked right (Alt+Enter while this list is shown)."""
        from .doubt import check_order
        from .compare_logic import heard_words_index,words_as_heard
        old={x.get("_edit_id"):x for x in self.segments}; rows=[self._row_segment(r) for r in range(self.table.rowCount())]
        words=lambda s: old.get(s["_edit_id"],{}).get("words") if old.get(s["_edit_id"],{}).get("text","").strip()==s["text"] else []
        first=check_order([dict(s,speaker_confirmed=False,words=words(s)) for s in rows])["first"]-self._words_ok()
        heard=heard_words_index(self.raw_segments)
        return {s["_edit_id"] for s in rows if s["speaker_confirmed"] and s["_edit_id"] in first and words_as_heard(s,heard)}

    def review_and_check_next(self):
        """v2.85 (N71, Alt+Enter): tick the line the review keys act on Reviewed and go to the next line to check (one Ctrl+Z undoes the tick)."""
        row=self._key_row()
        if row<0: return
        if self.speaker_filter.currentData()=="heard": self.right_next(); return   # v2.110: the same as the button there
        if self.speaker_filter.currentData()=="words":   # v2.87: ticked already: this line's words are right as they are
            if self._row_reviewed(row): self._say_words_ok(row)
            self.next_to_check(); return
        if str(self.speaker_filter.currentData()).startswith("readings"): self._say_words_ok(row)   # v2.90: right as it is, so it leaves this list
        self._on_heard_line(self._tick_selected)
        if not self.table.isRowHidden(row): self.next_to_check()   # else the note says the line you hear is not in the list; apart from the tick: that takes the cursor out of the text

    def right_next(self):
        """v2.106 (✓ Right, next): the line is right: tick it, go to the next one of the list chosen under Show, and play it. With no line
        selected yet it starts with the first one. The user of this program works with the mouse, and this was three clicks."""
        from .activity_log import once
        from .show_list import WALKED
        mode=self.speaker_filter.currentData(); once("Right, next",str(mode) if not str(mode).startswith("SPEAKER") else "one speaker")
        row=self._key_row(); walk=mode in WALKED or mode in ("words","readings","readings_key") or str(mode).startswith("check:")
        if row<0 or self.table.isRowHidden(row):   # nothing chosen in this list yet: begin at its first line, without a tick
            if walk: self.next_to_check()
            elif self.jump_unreviewed(): self.play_selected_segment()
            return
        if walk: self.review_and_check_next(); return
        if mode=="heard":
            self._say_words_ok(row); after=row+1
            while after<self.table.rowCount() and self.table.isRowHidden(after): after+=1
            self.table.setRowHidden(row,True)   # it left the list; the others are as they were
            if after>=self.table.rowCount(): after=next((r for r in range(self.table.rowCount()) if not self.table.isRowHidden(r)),-1)
            if after<0: self._notify("No line left in this list."); return
            self._go_to_row(after); self.play_selected_segment(); return
        self._on_heard_line(self._tick_selected)
        if self.jump_unreviewed(): self.play_selected_segment()

    def _say_words_ok(self,row):
        """You looked at the words of this line and they are right as they are (kept per version, in app_metadata). Ctrl+Z takes it back (v2.110)."""
        if not hasattr(self.name_db,"meta_set"): return
        if self._undo_timer.isActive(): self._undo_capture()   # an edit just before is its own undo step
        eid=str(self._row_edit_id(row))
        if eid in self._words_ok(): return
        self.name_db.meta_set(f"words_ok|{self.run['id']}",json.dumps(sorted(self._words_ok()|{eid})))
        self._ok_said=[*getattr(self,"_ok_said",[])[-99:],(eid,self._undo_key)]; self._update_undo_buttons()

    def _take_back_ok(self):
        """Ctrl+Z when nothing was edited since you called a line's words right: it is in the list again. -> True when that was the last step."""
        said=getattr(self,"_ok_said",[])
        if not said or said[-1][1]!=self._undo_key: return False
        eid,_key=said.pop(); self.name_db.meta_set(f"words_ok|{self.run['id']}",json.dumps(sorted(self._words_ok()-{eid})))
        self.apply_speaker_filter(); row=self._row_for_edit_id(eid)
        if row is not None and row>=0: self._go_to_row(row)
        self._update_undo_buttons(); self._notify("Taken back: the words of this line are not called right any more."); return True

    def _tick_selected(self):
        box=self._cw(self._selected_row(),4)
        if box is not None and not box.isChecked():
            box.setChecked(True); self._undo_capture()   # its own undo step, even when pressed quickly in a row

    # ---- find / replace ----
    def _toggle_find_bar(self,visible):
        self.find_bar.setVisible(visible)
        if visible: self.find_edit.setFocus(); self.find_edit.selectAll(); self._update_find_count()

    def _focus_find(self):
        if not self.find_toggle_btn.isChecked(): self.find_toggle_btn.setChecked(True)
        else: self.find_edit.setFocus(); self.find_edit.selectAll()

    def _row_text(self,row):
        staged=self._staged_segment(row)
        if staged is not None: return str(staged.get('text',''))
        w=self.table.cellWidget(row,3)
        return w.toPlainText() if w is not None else ""

    def _find_rx(self):
        needle=self.find_edit.text()
        return re.compile(re.escape(needle),0 if self.find_case.isChecked() else re.IGNORECASE) if needle else None

    def _find_rows(self):
        rx=self._find_rx()
        if rx is None: return [],None
        return [r for r in range(self.table.rowCount()) if not self.table.isRowHidden(r) and rx.search(self._row_text(r))],rx

    def _update_find_count(self):
        rows,rx=self._find_rows()
        self.find_count.setText("" if rx is None else (f"{len(rows)} segment(s)" if rows else "no matches"))

    def find_step(self,direction=1):
        """v2.50: every match in turn (several in one line too), wrapping round at the end; the typing cursor stays in the
        Find box, so pressing Enter again finds the next one. Before, the cursor moved into the line with the match
        selected, and the next Enter replaced the selected words with a new line."""
        rows,rx=self._find_rows()
        if not rows: self.find_count.setText("no matches" if rx is not None else ""); return
        from_find=self.find_edit.hasFocus() or self.find_bar.isAncestorOf(QApplication.focusWidget() or self.find_edit)
        cur=self.table.currentRow()
        last=getattr(self,"_find_last",None)   # (row, start, end) of the match shown last
        spans=lambda r:[(m.start(),m.end()) for m in rx.finditer(self._row_text(r))]
        target=None
        if last and last[0]==cur and cur in rows:   # another match in the same line?
            inline=[s for s in spans(cur) if (s[0]>last[1] if direction>0 else s[0]<last[1])]
            if inline: target=(cur,inline[0] if direction>0 else inline[-1])
        if target is None:
            later=[r for r in rows if (r>cur if direction>0 else r<cur)]
            row=(later[0] if direction>0 else later[-1]) if later else (rows[0] if direction>0 else rows[-1])
            s=spans(row); target=(row,s[0] if direction>0 else s[-1])
        row,(a,b)=target
        self._go_to_row(row)
        ed=self._cw(row,3)
        if ed is not None:
            c=ed.textCursor(); c.setPosition(a); c.setPosition(b,QTextCursor.KeepAnchor); ed.setTextCursor(c)
        self._find_last=(row,a,b)
        self.find_count.setText(f"{rows.index(row)+1} of {len(rows)} segment(s)")
        if from_find:
            self.find_edit.setFocus()

    def _set_row_text(self,row,text):
        self._rows_version+=1
        staged=self._staged_segment(row)
        if staged is not None:
            staged['text']=text; item=self.table.item(row,3)
            if item is not None: item.setText(text)
        else: self.table.cellWidget(row,3).setPlainText(text)

    def replace_current(self):
        rx=self._find_rx(); row=self.table.currentRow()
        if rx is None or row<0 or self.table.isRowHidden(row): return
        text=self._row_text(row)
        if not rx.search(text): self.find_step(1); return
        repl=self.replace_edit.text(); last=getattr(self,"_find_last",None)
        # v2.153: the match you see selected, not the first one of the line
        m=next((m for m in rx.finditer(text) if last and last[0]==row and (m.start(),m.end())==tuple(last[1:])),None) or rx.search(text)
        self._set_row_text(row,text[:m.start()]+repl+text[m.end():])
        self.history.addItem(f"Replaced '{self.find_edit.text()}' with '{repl}' in one segment")
        after=m.start()+len(repl)-1; self._find_last=(row,after,after)   # the next match after the new words
        self._schedule_draft_save(); self.find_step(1)

    def replace_all(self):
        rows,rx=self._find_rows()
        if not rows: return
        repl=self.replace_edit.text(); total=sum(len(rx.findall(self._row_text(r))) for r in rows)
        if QMessageBox.question(self,"Replace all",f"Replace {total} occurrence(s) of \u201c{self.find_edit.text()}\u201d with \u201c{repl}\u201d in {len(rows)} segment(s) currently shown?\n\nReviewed segments are included. You can undo this.",QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes: return
        self._undo_capture()
        for r in rows: self._set_row_text(r,rx.sub(lambda m: repl,self._row_text(r)))
        self.history.addItem(f"Replaced '{self.find_edit.text()}' with '{repl}' ({total} in {len(rows)} segments)")
        self._schedule_draft_save(); self._undo_capture(); self._update_find_count()

    def _duplicate_sets(self):
        """Edit ids of unreviewed segments overlapping a reviewed one (flagged) and the subset whose
        words are already contained in that reviewed text (removable)."""
        segs=[]
        for r in range(self.table.rowCount()):
            try: segs.append(self._row_segment(r))
            except Exception: segs.append({"start":0,"end":0,"text":"","_edit_id":None})
        flagged,removable=possible_duplicates(segs)
        # v2.62: also lines that overlap and repeat each other when both are Reviewed or neither is (only listed:
        # Remove duplicates still removes only unreviewed lines that repeat a Reviewed one)
        from .run_import import overlapping_repeats
        for i,j in overlapping_repeats(segs):
            if bool(segs[i].get('speaker_confirmed'))==bool(segs[j].get('speaker_confirmed')): flagged|={i,j}
        return {segs[i]['_edit_id'] for i in flagged},{segs[i]['_edit_id'] for i in removable}

    def _split_sets(self):
        segs=[]
        for r in range(self.table.rowCount()):
            try: s=dict(self._row_segment(r))
            except Exception: s={"start":0,"end":0,"text":"","_edit_id":None}
            segs.append(s)
        flagged=split_sentence_candidates(segs)
        shown=flagged|split_context_indexes(flagged,len(segs))
        return {segs[i]['_edit_id'] for i in shown if segs[i].get('_edit_id') is not None}

    def remove_duplicates(self):
        flagged,removable=self._duplicate_sets()
        if not flagged:
            self._notify("No unreviewed segments overlap your reviewed segments."); return
        if not removable:
            QMessageBox.information(self,"Possible duplicates",f"{len(flagged)} unreviewed segment(s) overlap reviewed ones, but each has words that are not in the reviewed text, so none can be removed automatically. Use Show → Possible duplicates to check them."); return
        if QMessageBox.question(self,"Remove duplicates",f"{len(removable)} unreviewed segment(s) overlap a reviewed segment and only repeat words already in its text. Nothing is removed unless you press Yes, and you can undo it. Remove them? ({len(flagged)-len(removable)} other overlapping segment(s) stay for you to check.)",QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes: return
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        self._remember_removed([s for s in current if s['_edit_id'] in removable])   # v2.64.2
        self.segments=[s for s in current if s['_edit_id'] not in removable]
        self._render_segments(); self._highlighted_playback_row=-1
        self.history.addItem(f"Removed {len(removable)} duplicate segment(s) that repeated reviewed text")
        self._schedule_draft_save(); self._coverage_timer.start()

    def _dismiss_suggestion(self):
        if self.suggestion_list.currentRow()>=0: self.suggestion_list.takeItem(self.suggestion_list.currentRow()); self._update_suggestion_button(); self._show_lower()

    def _editor_selection_changed(self, *_):
        # Selecting a row is not an edit: it must not mark the transcript dirty
        # or trigger a database write. Real edits call _schedule_draft_save.
        self._suggestion_timer.start()   # v2.67: also while hidden, for the count on the button
        if hasattr(self,"readings"): self.readings.line_changed()   # v2.90
        if hasattr(self,"voice_guess_btns"): self._show_voice_guesses()
        if self._ear_on(): self._refresh_key_mark()
        rf=getattr(self,"_roll_finder",None)   # v2.84 (#35): the roll finder follows (not when it moved the editor itself)
        if rf is not None and not getattr(self,"_moved_by_rolls",False) and self.table.currentRow()>=0:
            rf.editor_line_changed(self._row_edit_id(self.table.currentRow()))

    def _rows_shared(self):
        """v2.82: every line as last read, when nothing was edited since: after a pause in typing the undo step, the
        autosave, the Reviewed count and the duplicates count each read every line again (the 0.2 s hitch). Read only:
        never change what it returns. Closing the editor and every tool still read the lines afresh."""
        version,rows=self._shared_rows
        if rows is None or version!=self._rows_version:
            rows=self._read_rows(); self._shared_rows=(self._rows_version,rows)
        return rows

    def _lines_now(self):
        """v2.156: the lines as the list shows them, or None while a time is half typed."""
        try: return self._rows_shared()
        except Exception: return None

    def _came_out(self,what,should,**more):
        """v2.156: the lines as they should be after a command beside the lines read back from the list, in the log."""
        now=self._lines_now()
        if should is not None and now is not None: came_out.lines(what,should,now,**more)

    def _schedule_draft_save(self, *_):
        self._dirty=True; self._rows_version+=1
        self._edit_version=getattr(self,"_edit_version",0)+1   # v2.45: the roll finder beside the editor looks again when this changes
        self._final_autosave_flushed=False
        if self._ear_on() and self._key_row()!=self._key_mark: self._refresh_key_mark()   # v2.83: typing began while paused
        timer = getattr(self, "_draft_timer", None)
        if timer is not None: timer.start()
        coverage = getattr(self, "_coverage_timer", None)
        if coverage is not None: coverage.start()
        undo_timer = getattr(self, "_undo_timer", None)
        if undo_timer is not None: undo_timer.start()

    def _update_coverage(self):
        """Reviewed (locked) speech per speaker: shows how much evidence a re-check has to work with."""
        totals={}; reviewed_lines=0
        try: rows=self._rows_shared()
        except Exception:   # a half-typed time: count the lines that can be read
            rows=[]
            for row in range(self.table.rowCount()):
                try: rows.append(self._row_segment(row))
                except Exception: continue
        for seg in rows:
            reviewed_lines+=bool(seg["speaker_confirmed"])
            sid=seg["speaker_id"]
            if not seg["speaker_confirmed"] or not sid: continue
            a,b=seg["start"],seg["end"]
            if b>a: totals[sid]=totals.get(sid,0.0)+(b-a)
        self.review_bar.setRange(0,max(1,self.table.rowCount())); self.review_bar.setValue(reviewed_lines)
        if hasattr(self,"_dupes_timer"): self._dupes_timer.start()   # v2.67: duplicates count, a little later
        ids=self._speaker_ids()
        if not ids:
            self.coverage_label.setText("Reviewed speech: no speakers identified yet. Run Identify / re-check speakers first.")
            self.coverage_label.setToolTip(self._coverage_tip)
            return
        def mmss(x): x=int(round(x)); return f"{x//60}:{x%60:02d}"
        parts=[f"{self._speaker_label(sid)} {mmss(totals.get(sid,0.0))}{' ✓' if totals.get(sid,0.0)>=60 else ''}" for sid in ids]
        # v2.83: one line: the symbol and the name only (the number while nobody is set); everything in the tooltip
        short=[]
        for sid,part in zip(ids,parts):
            symbol=speaker_symbol(sid,ids); name=(self.speaker_map.get(sid,{}).get("player") or "").strip() or sid.replace("SPEAKER_","Speaker ")
            short.append(f"{symbol+' ' if symbol else ''}{name} {mmss(totals.get(sid,0.0))}{' ✓' if totals.get(sid,0.0)>=60 else ''}")
        self.coverage_label.setText("Reviewed speech: "+"  ·  ".join(short))
        self.coverage_label.setToolTip("Reviewed speech, aim ~1:00 each, then close the editor and run Identify / re-check speakers:\n"
                                       +"\n".join(parts)+"\n\n"+self._coverage_tip)

    def _snapshot_payload(self, shared=False):
        text_content, segments, speaker_map = self._values_raw(self._rows_shared() if shared else None)
        return {"run_id": self.run["id"], "saved_at": datetime.datetime.now().astimezone().isoformat(),
                "text": text_content, "segments": segments, "speaker_map": speaker_map}

    @_log_if_slow()
    def _write_draft(self):
        try:
            snapshot_started=time.perf_counter()
            payload = self._snapshot_payload(shared=True)
            self._save_error=""   # the lines can be read (again): the next fault is said again
            if self.logger:
                self.logger.debug("Transcript autosave snapshot captured | run=%s | segments=%s | capture_ms=%.1f",
                    self.run["id"], len(payload["segments"]), (time.perf_counter()-snapshot_started)*1000)
            if self.database_path:
                if self._save_worker is not None and self._save_worker.isRunning():
                    self._pending_save_payload = payload
                    return
                self._start_background_save(payload)
            else:
                # Compatibility fallback for older integrations without a DB path.
                self.draft_path.parent.mkdir(parents=True, exist_ok=True)
                temp=self.draft_path.with_suffix(".json.tmp")
                temp.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf-8")
                temp.replace(self.draft_path)
                if self.autosave_callback:
                    events=self.autosave_callback(payload["text"],json.dumps(payload["segments"],ensure_ascii=False),json.dumps(payload["speaker_map"],ensure_ascii=False)) or []
                    self._show_save_events(events)
            if self.history.count()==0 or "Draft autosaved" not in self.history.item(self.history.count()-1).text():
                self.history.addItem("Autosave queued · persistence runs in the background")
        except ValueError as exc:
            # A half-typed timestamp is normal while editing; keep the last good save.
            if getattr(self,"_save_error",None)!=str(exc):   # v2.50.3: it was only in the tooltip and the log
                self._notify("Autosave is paused until a time is fixed: "+str(exc))
            self._save_error=str(exc)
            self.playback_label.setToolTip("Autosave paused until this is fixed: "+str(exc))
            if self.logger: self.logger.warning("Transcript autosave skipped: %s", exc)
        except Exception as exc:
            said, message = self._save_error, str(exc) or type(exc).__name__
            if self.logger: self.logger.exception("Could not capture transcript autosave snapshot")
            if said!=message: self._save_failed(message)   # v2.152: it was only in the log

    def _start_background_save(self, payload):
        worker=TranscriptSaveWorker(self.database_path,self.run["id"],self.draft_path,payload)
        worker.saved.connect(self._show_save_events)
        worker.failed.connect(self._save_failed)
        # Bound slot (not a lambda): Qt drops the connection if this dialog is destroyed first.
        worker.finished.connect(self._background_save_finished)
        self._save_worker=worker
        worker.start()

    def _show_save_events(self, events):
        events=list(events or [])
        if self.history_tabs.isVisible():
            for event in events:
                self._append_history_event(event)
        elif events:
            self._deferred_history_events.extend(events)
        if self.logger and events:
            # The full audit is in SQLite. Avoid one synchronous log-file write per edit.
            # v2.81.1: one line per autosave with the kinds of change, never the words.
            from collections import Counter
            kinds=Counter(str(e.get("event_type") or "Edit") for e in events)
            self.logger.info("Transcript autosaved | run=%s | %s", self.run["id"], ", ".join(f"{k}={n}" for k,n in sorted(kinds.items())))
        if not events and self.history.count() and "Draft autosaved" not in self.history.item(self.history.count()-1).text():
            self.history.addItem("Draft autosaved · no new audit events")

    def _append_history_event(self, event):
        before=event.get("before_value") or "∅"; after=event.get("after_value") or "∅"
        line=f'{event.get("edited_at", "")} · {event.get("event_type", "Edit")} · {before} → {after}'
        self.history.addItem(line)

    def _save_failed(self, message):
        self._save_error=message
        if self.logger: self.logger.error("Transcript background autosave failed for %s: %s",self.run["id"],message)
        self.playback_label.setToolTip("Transcript autosave error: "+message)
        self._notify("Your last changes could not be saved yet: "+message+". It is tried again with your next change, and when you close the editor.")   # v2.95.1: the label is often hidden

    def _background_save_finished(self):
        worker=self.sender()
        if worker is None: worker=self._save_worker
        # Keep the Python reference until the thread has fully stopped: dropping it here (the
        # `finished` signal fires from inside the thread) destroyed a still-running QThread and
        # crashed the app ("QThread: Destroyed while thread is still running").
        if self._save_worker is worker: self._save_worker=None
        if worker is not None: self._retired_workers.append(worker)
        self._retired_workers=[w for w in self._retired_workers if not w.isFinished()]
        if self._pending_save_payload is not None:
            payload=self._pending_save_payload; self._pending_save_payload=None
            self._start_background_save(payload)

    def _toggle_history(self, visible):
        if visible and self._deferred_history_events:
            for event in self._deferred_history_events:
                self._append_history_event(event)
            self._deferred_history_events.clear()
        if visible: self.history_window.show(); self.history_window.raise_(); self.history.scrollToBottom()
        else: self.history_window.hide()
        self.history_toggle.setText("Hide audit history window" if visible else "Show audit history"); self._history_action.setText(self.history_toggle.text())

    def flush_autosave(self):
        """Write the latest edits now. Raises if they cannot be saved (invalid timestamps, DB error)."""
        if self._final_autosave_flushed or self._discard_unsaved:
            return
        timer=getattr(self,"_draft_timer",None)
        if timer is not None: timer.stop()
        for worker in [self._save_worker]+list(self._retired_workers):
            if worker is not None and worker.isRunning(): worker.wait()
        self._save_worker=None; self._retired_workers=[]
        self._pending_save_payload=None
        if not self._dirty:
            self._final_autosave_flushed=True  # nothing was edited: do not touch the database
            return
        latest=self._snapshot_payload()  # raises ValueError for an invalid row: the caller must not close silently
        if self.database_path:
            final_worker=TranscriptSaveWorker(self.database_path,self.run["id"],self.draft_path,latest); final_worker.at_the_end=True
            final_worker.start(); final_worker.wait()
            if final_worker.error_message:
                raise RuntimeError("Final transcript autosave failed: "+final_worker.error_message)
            if self.logger: self.logger.info("Transcript final autosave flushed for run %s",self.run["id"])
        else:
            self.draft_path.parent.mkdir(parents=True,exist_ok=True)
            self.draft_path.write_text(json.dumps(latest,ensure_ascii=False),encoding="utf-8")
            if self.autosave_callback:
                self.autosave_callback(latest["text"],json.dumps(latest["segments"],ensure_ascii=False),json.dumps(latest["speaker_map"],ensure_ascii=False))
        self._final_autosave_flushed=True

    def _put_draft_aside(self,why):
        aside=self.draft_path.with_name(f"{self.draft_path.stem}.{why}_{datetime.datetime.now():%Y-%m-%d_%H%M%S}.txt")
        try: self.draft_path.replace(aside); return f"It is kept as {aside.name} in the folder {aside.parent}."
        except OSError: return "It could not be put aside: your next change writes over it."

    def _draft_is_older(self,draft):
        """v2.153: None: the draft holds what is saved. (its time, the time of the last change) when the saved version was changed after it; else ()."""
        def lines(segs): return [(round(float(s.get("start") or 0),2),round(float(s.get("end") or 0),2),s.get("speaker_id") or "",str(s.get("text") or "").strip(),bool(s.get("speaker_confirmed")),bool(s.get("confirmed_voice_sample"))) for s in segs]
        def who(m): return {k:self._who_is(v) for k,v in (m or {}).items()
                            if not str(k).startswith("_") and isinstance(v,dict) and (v.get("player") or v.get("character") or (v.get("role") or "Unknown")!="Unknown")}
        run=self.run; keys=run.keys()
        if lines(draft["segments"])==lines(json.loads(run["segments_json"] or "[]")) and who(draft.get("speaker_map"))==who(json.loads((run["speaker_map_json"] if "speaker_map_json" in keys else "") or "{}")): return None
        last=self.name_db.last_change(run["id"]) if hasattr(self.name_db,"last_change") else None
        try: made,changed=(datetime.datetime.fromisoformat(str(t)).astimezone() for t in (draft.get("saved_at"),last))
        except ValueError: return ()
        # a save writes its time a little after its own draft's: that is no later change
        return (f"{made:%d %b %Y %H:%M}",f"{changed:%d %b %Y %H:%M}") if (changed-made).total_seconds()>60 else ()

    def _read_draft(self):
        """The draft kept on the disk, or None. v2.152: one that cannot be read is kept under another name and said (it was passed over in silence, and
        the next edit wrote over it)."""
        if not self.draft_path.is_file(): return None
        try:
            draft=json.loads(self.draft_path.read_text(encoding="utf-8"))
            if isinstance(draft,dict) and isinstance(draft.get("segments"),list): return draft
            why="it holds no lines"
        except (OSError,ValueError) as exc: why=str(exc)
        kept=self._put_draft_aside("damaged")
        if self.logger: self.logger.warning("Autosaved draft of %s cannot be read (%s). %s",self.run["id"],why,kept)
        QTimer.singleShot(0,self,lambda: self._notify("The autosaved draft of this transcript is damaged and cannot be used; you see the last saved version. "+kept))
        return None

    def mark_saved(self):
        if self._discard_unsaved:
            return  # keep the draft file: it is the only copy of the unsaved edits
        try:
            if self.draft_path.exists(): self.draft_path.unlink()
        except Exception:
            pass

    def done(self, result):
        # Every way of closing (Save & close, Close, the window's X, Esc) ends here.
        # If the edits cannot be saved, keep the editor open instead of losing them.
        if getattr(self,"_range_thread",None) is not None:
            # A QThread destroyed while running crashes the app (v2.29 lesson): wait for the range run.
            if (self.listening or {}).get("state")=="on":   # v2.126: started from the phone: it has no window with Stop
                self._range_worker.stop()
                QMessageBox.information(self,"Listening again","The phone had asked to listen to a piece again. It is being stopped: close the editor again in a few seconds.")
                return
            QMessageBox.information(self,"Re-transcribe range","A range is still being re-transcribed. Press Stop in its progress window, "
                                    "wait for it to finish, then close the editor.")
            return
        for attr in ("_roll_finder","_name_review","_alternatives","_quotes_win","_suggest_dlg","_voice_win","_points_win","_missed_win","_check_win","_times_win"):
            w=getattr(self,attr,None)
            if w is not None:
                try:
                    w.close()   # v2.45/v2.46: the windows beside the editor close with it (the roll finder saves its log)
                    if w.isVisible(): return   # v2.149: it stays open (Cancel, or corrections it could not apply): so does the editor
                except Exception: pass
        if hasattr(self,"readings_btn") and self.readings_btn.isChecked():
            self.readings_btn.setChecked(False)   # v2.90: what it heard is kept; its thread ends by itself, the window does not wait for it (main.py does at the end)
        try:
            self.flush_autosave()
        except Exception as exc:
            if self.logger: self.logger.exception("Final transcript save failed")
            answer=QMessageBox.question(self,"Transcript could not be saved",
                f"Your latest edits could not be saved:\n\n{exc}\n\nKeep the editor open so you can fix this?\n(Choosing No closes the editor; the last autosaved draft file is kept.)",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)
            if answer==QMessageBox.Yes:
                return
            self._discard_unsaved=True
        try:
            if self._boost_process is not None: self._boost_process.kill()
        except Exception: pass
        try: self.player.stop()
        except Exception: pass
        self._ending=True
        super().done(result)

    def _speaker_ids(self):
        if self._speaker_ids_cache is None:
            ids={str(s.get('speaker_id') or '').strip() for s in self.segments if str(s.get('speaker_id') or '').strip()}
            ids.update(k for k in self.speaker_map.keys() if not str(k).startswith("_"))
            self._speaker_ids_cache=sorted(ids)
        return self._speaker_ids_cache

    def _filter_heading(self,text):
        """v2.100: a heading in the Show list: read, not chosen (the mouse, the arrow keys and typing pass over it)."""
        self.speaker_filter.addItem(text); item=self.speaker_filter.model().item(self.speaker_filter.count()-1)
        item.setFlags(Qt.NoItemFlags); font=item.font(); font.setBold(True); item.setFont(font)
        from .theme import palette_link; from PySide6.QtGui import QBrush,QColor; item.setForeground(QBrush(QColor(palette_link())))

    def _show_every_choice(self,on,keep=True):
        """v2.136: the Show list with every choice, or only the ones of most use. A choice made elsewhere (Check session) works either way."""
        from .show_list import FEWER,MORE
        self._every_choice=on; model,view=self.speaker_filter.model(),self.speaker_filter.view()
        for row in self._filter_extra:
            view.setRowHidden(row,not on)
            if self.speaker_filter.itemData(row) is not None: model.item(row).setFlags(Qt.ItemIsEnabled|Qt.ItemIsSelectable if on else Qt.NoItemFlags)   # the arrow keys pass over what is not in sight
        self.speaker_filter.setItemText(self._filter_more,FEWER if on else MORE)
        if hasattr(self,"_every_action"): self._every_action.blockSignals(True); self._every_action.setChecked(on); self._every_action.blockSignals(False)
        if keep:
            from .window_state import set_value
            set_value("editor/show_every_choice","true" if on else "false")

    def _refresh_filter_speakers(self):
        current=self.speaker_filter.currentData() if hasattr(self,"speaker_filter") else "all"
        self.speaker_filter.blockSignals(True)
        while self.speaker_filter.count()>self._fixed_filters:self.speaker_filter.removeItem(self._fixed_filters)
        for sid in self._speaker_ids(): self.speaker_filter.addItem(self._speaker_label(sid),sid)
        idx=self.speaker_filter.findData(current); self.speaker_filter.setCurrentIndex(max(0,idx))
        self.speaker_filter.blockSignals(False)

    def _populate_speakers(self):
        self._speaker_ids_cache=None
        ids=self._speaker_ids()
        for sid in ids:
            self.speaker_map.setdefault(sid,{"role":"Unknown","player":"","character":"","include_in_notes":False})
        # Rebuilding the table must not fire itemChanged: that would mark the
        # transcript dirty and queue an autosave for something the user never edited.
        self.mapping_table.blockSignals(True)
        try:
            self.mapping_table.setRowCount(0)
            from .people import by_name
            names=by_name(getattr(self,"_people",()))
            for sid in ids:
                m=self.speaker_map.get(sid,{}) ; r=self.mapping_table.rowCount(); self.mapping_table.insertRow(r)
                self._from_person[sid]=names.get(str(m.get('player') or '').strip().casefold())   # v2.91.1: who the nickname and character belong to
                it=QTableWidgetItem(sid); it.setFlags(it.flags() & ~Qt.ItemIsEditable); colour=speaker_colour(sid, ids); it.setBackground(QColor(colour)); it.setForeground(QColor(contrast_text(colour))); self.mapping_table.setItem(r,0,it)
                role=QComboBox(); role.addItems(["Unknown","Guest","Background","Player","DM"]); role.setCurrentText(m.get('role','Unknown'))
                role.currentTextChanged.connect(lambda _value, speaker_id=sid: self._schedule_mapping_refresh(speaker_id, role_changed=True))
                role.currentTextChanged.connect(self._schedule_draft_save); self.mapping_table.setCellWidget(r,1,role)
                self.mapping_table.setItem(r,2,QTableWidgetItem(m.get('player',''))); self.mapping_table.setItem(r,3,QTableWidgetItem(m.get('player_nicknames',''))); self.mapping_table.setItem(r,4,QTableWidgetItem(m.get('character','')))
                cb=QCheckBox(); cb.setChecked(bool(m.get('include_in_notes',m.get('role') in {'Player','DM'}))); cb.toggled.connect(self._schedule_draft_save); self.mapping_table.setCellWidget(r,5,cb)
        finally:
            self.mapping_table.blockSignals(False)
        if hasattr(self,"speaker_filter"): self._refresh_filter_speakers()
        if hasattr(self,"_lower") and self.panel_btn.isChecked(): QTimer.singleShot(0,self,self._fit_lower)   # v2.84: one row more or less

    def _make_row_widgets(self, row, seg):
        """Create and wire the six cell widgets for one segment (used by every code path that adds a row)."""
        ids=self._speaker_ids(); edit_id=seg['_edit_id']
        start=QLineEdit(fmt_time(seg.get('start',0))); end=QLineEdit(fmt_time(seg.get('end',0)))
        start.setPlaceholderText("HH:MM:SS.mmm"); end.setPlaceholderText("HH:MM:SS.mmm")
        speaker=QComboBox(); sid=seg.get('speaker_id') or ""
        speaker.addItem("Unassigned","")
        for option in ids: speaker.addItem(self._speaker_label(option),option)
        if sid and sid not in ids: speaker.addItem(sid,sid)
        speaker.setCurrentIndex(max(0,speaker.findData(sid)))
        self._style_speaker_combo(speaker,sid)
        self._register_speaker_combo(speaker)
        text=QPlainTextEdit(); text.setPlainText(seg.get('text','')); text.setMinimumHeight(30); text.setMaximumHeight(TEXT_ROW_MAX)
        text.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)   # see _resize_text_editor
        text.setToolTip("The text area grows with its contents. You can also resize the row.")
        text.setProperty("table_row",row)
        text.installEventFilter(self)   # v2.44: Enter on a line with | splits it
        confirmed=CellCheckBox(); confirmed.setChecked(bool(seg.get('speaker_confirmed',False))); confirmed.setToolTip("You listened and confirmed the speaker is correct. Locked: Identify / re-check speakers never changes this segment, and uses it to correct the others. Tick or untick one line, then Shift+click another: the shown lines between get the same.")
        sample=QCheckBox(); sample.setChecked(bool(seg.get('confirmed_voice_sample',False))); sample.setToolTip(self._voice_sample_tooltip(seg.get("start",0),seg.get("end",0)))
        speaker.setProperty("initial_speaker",sid)
        widgets=(start,end,speaker,text,confirmed,sample)
        for col,widget in enumerate(widgets):
            widget.setProperty("edit_id",edit_id); self.table.setCellWidget(row,col,widget)
        # Connect only after the initial values are set so building a row never counts as an edit.
        start.editingFinished.connect(self._rebuild_playback_index); end.editingFinished.connect(self._rebuild_playback_index)
        start.editingFinished.connect(self._schedule_draft_save); end.editingFinished.connect(self._schedule_draft_save)
        speaker.currentIndexChanged.connect(lambda _=None,w=speaker,c=confirmed: self._speaker_changed(w,c))
        speaker.currentIndexChanged.connect(self._schedule_draft_save)
        text.textChanged.connect(lambda w=text: self._schedule_text_resize(w))
        self._queue_fit(text)   # v2.68: a row is as tall as its text from the moment it is built
        text.textChanged.connect(self._schedule_draft_save)
        confirmed.clicked.connect(lambda _=False,b=confirmed: self._reviewed_clicked(b))   # v2.83: your own click only
        confirmed.toggled.connect(self._schedule_draft_save); sample.toggled.connect(self._schedule_draft_save)
        # v2.47: a Reviewed line gets a faint tint, so what is left to check stands out (set once per row, only when it changes)
        confirmed.toggled.connect(lambda on,w=text: w.setStyleSheet(REVIEWED_TINT if on else ""))
        if confirmed.isChecked(): text.setStyleSheet(REVIEWED_TINT)
        if getattr(self,"_underline_doubt",False): self._mark_doubt(text,seg)
        talk=SaidAsButton(); talk.setAutoRaise(True); talk.setProperty("edit_id",edit_id)
        self._show_talk(talk,seg); talk.clicked.connect(lambda _=False,b=talk: self._cycle_talk(b))
        talk.setContextMenuPolicy(Qt.CustomContextMenu)   # v2.83
        talk.customContextMenuRequested.connect(lambda pos,b=talk: self._talk_menu(b).popup(b.mapToGlobal(pos)))
        self.table.setCellWidget(row,6,talk)
        return widgets

    # ---- v2.77 (N23): Said as (in character / an NPC / about the game) ------------------------------------------
    def _talk_key(self):
        return f"talk|{(self.run or {}).get('id','')}"

    def _talk_choices(self):
        if getattr(self,"_talk_cache",None) is None:
            try: self._talk_cache=dict(json.loads(self.name_db.meta_get(self._talk_key()) or "{}")) if self.name_db is not None else dict(getattr(self,"_talk_mem",{}))
            except Exception: self._talk_cache={}
        return self._talk_cache

    def _dm_ids(self):
        return dm_ids(self.speaker_map)

    def _show_talk(self,button,seg):
        from .talk_kind import talk_of, ICON, LABEL
        kind,yours=talk_of(seg,self._talk_choices(),self._dm_ids())
        button.setText(ICON.get(kind,"·"))
        button.setStyleSheet("" if yours else "color:#8a8a8a;")
        button.setToolTip((("Set by you: " if yours else "Guess: ")+LABEL[kind]) if kind else
                          "Not guessed (too short, or narration). Click to set: 🎭 → 🗨 → 📜 → 🎲 → 😂 → back to the guess.")
        button.setToolTip(button.toolTip()+" Right-click: choose from a list.")

    def _talk_menu(self,button):
        """v2.83: right-click on Said as: the five kinds and back to the guess."""
        from PySide6.QtWidgets import QMenu
        from .talk_kind import KINDS, chosen
        menu=QMenu(self); menu.aboutToHide.connect(menu.deleteLater)
        row=self._row_for_edit_id(button.property("edit_id"))
        mine=chosen(self._talk_choices(),self._row_segment(row)["start"]) if row>=0 else ""
        for kind,label in [(k,f"{icon} {text}") for k,icon,text in KINDS]+[("","Back to the guess")]:
            if not kind: menu.addSeparator()
            act=menu.addAction(label); act.setCheckable(True); act.setChecked(kind==mine); act.setData(kind)
            act.triggered.connect(lambda _=False,k=kind,e=button.property("edit_id"): self._set_talk(e,k,listed=True))
        return menu

    def _cycle_talk(self,button):
        from .talk_kind import chosen, next_kind
        row=self._row_for_edit_id(button.property("edit_id"))
        if row>=0: self._set_talk(button.property("edit_id"),next_kind(chosen(self._talk_choices(),self._row_segment(row)["start"])))

    def _set_talk(self,edit_id,kind,listed=False):
        from .talk_kind import set_choice, LABEL
        row=self._row_for_edit_id(edit_id)
        if row<0: return
        # v2.79: clicked on one of several selected lines (Ctrl / Shift-click): every selected line gets the same choice
        picked=sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        rows=picked if row in picked and len(picked)>1 else [row]
        if listed: rows=[r for r in rows if r==row or not self.table.isRowHidden(r)]   # v2.83: not the lines a filter hides
        choices=self._talk_choices()
        for r in rows:
            choices=set_choice(choices,self._row_segment(r)["start"],kind)
        self._talk_cache=choices; self._talk_mem=dict(choices)
        try:
            if self.name_db is not None: self.name_db.meta_set(self._talk_key(),json.dumps(self._talk_cache))
        except Exception:
            if self.logger: self.logger.exception("Could not save Said as")
        for r in rows:
            b=self._cw(r,6)
            if b is not None and hasattr(b,"setText"): self._show_talk(b,self._row_segment(r))
        from .activity_log import result
        result("Said as",kind or "guess",f"lines={len(rows)}",*(["from the list"] if listed else []))
        n=f" ({len(rows)} lines)" if len(rows)>1 else ""
        self._notify((f"Said as: {LABEL[kind]}." if kind else "Said as: back to the guess.")+n)

    def _meta_flag(self,name,default):
        try:
            v=self.name_db.meta_get(f"editor/{name}") if self.name_db is not None else None
            return default if v in (None,"") else v=="1"
        except Exception:
            return default

    def _mark_doubt(self,text,seg):
        """v2.77 (N5): dotted underline under the words Whisper was least sure of (extra selections: the text is untouched)."""
        from PySide6.QtWidgets import QTextEdit
        from PySide6.QtGui import QTextCharFormat
        from .doubt import doubtful_words
        marks=[]
        for a,b,_w,p in doubtful_words(seg):
            sel=QTextEdit.ExtraSelection(); cur=QTextCursor(text.document())
            cur.setPosition(a); cur.setPosition(b,QTextCursor.KeepAnchor); sel.cursor=cur
            fmt=QTextCharFormat(); fmt.setUnderlineStyle(QTextCharFormat.DotLine); fmt.setUnderlineColor(QColor("#e08a00"))
            fmt.setToolTip(f"Whisper was {round(p*100)}% sure of this word"); sel.format=fmt; marks.append(sel)
        text.setExtraSelections(marks)

    def set_underline_doubt(self,on):
        self._underline_doubt=bool(on)
        try:
            if self.name_db is not None: self.name_db.meta_set("editor/underline_doubt","1" if on else "0")
        except Exception:
            pass
        for r in range(self.table.rowCount()):
            w=self.table.cellWidget(r,3)   # rows already built only (the rest are marked when they are built)
            if isinstance(w,QPlainTextEdit):
                if on:
                    seg=self._row_segment(r)
                    seg["words"]=next((x.get("words") or [] for x in self.segments if x.get("_edit_id")==seg["_edit_id"]),[])
                    self._mark_doubt(w,seg)
                else: w.setExtraSelections([])

    def _render_segments(self):
        self._rows_version+=1
        # Suppress repeated layout/paint work while rebuilding the widget-heavy table.
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setSortingEnabled(False)
            ordered_segments = sorted(self.segments,key=lambda x:(float(x.get('start',0)),float(x.get('end',0))))
            self.table.setRowCount(0)  # drops every old widget/item before restaging
            self.table.setRowCount(len(ordered_segments))
            self._speaker_combo_widgets={}; self._staged={}; self._built_since_trim=0
            for r, seg in enumerate(ordered_segments):
                self._stage_row(r, seg)
            for r in range(self.table.rowCount()):
                self.table.setVerticalHeaderItem(r, None)  # drop stale playhead markers
            self._highlighted_playback_row=-1
            self._reindex_text_editors()
            self.apply_speaker_filter()
            self._rebuild_playback_index()
        finally:
            self.table.setUpdatesEnabled(True)
        self._materialise_visible(margin=5)
        self._schedule_visible_rows()
        self.table.viewport().update()

    def _rebuild_playback_index(self):
        intervals=[]
        for row in range(self.table.rowCount()):
            try:
                seg=self._row_segment(row); intervals.append((seg["start"],seg["end"],row))
            except Exception: continue
        intervals.sort(key=lambda x:(x[0],x[1]))
        self._playback_intervals=intervals
        self._playback_starts=[x[0] for x in intervals]
        if self._ear_on():   # v2.83: the rows may have moved
            if self._ear_id is not None:
                self._ear.row=self._row_for_edit_id(self._ear_id)
                if self._ear.row<0: self._ear.forget(); self._ear_id=None
            self._refresh_key_mark()

    def _speaker_label(self, sid):
        mapping=self.speaker_map.get(sid,{})
        player=(mapping.get("player") or "").strip()
        role=(mapping.get("role") or "").strip()
        suffix=player or ("DM" if role=="DM" else "Unmapped")
        nicknames=(mapping.get("player_nicknames") or "").strip()
        if nicknames: suffix += f" ({nicknames})"
        symbol=speaker_symbol(sid,self._speaker_ids())
        return f"{symbol+' ' if symbol else ''}{sid.replace('SPEAKER_', 'Speaker ')} — {suffix}"

    def _style_speaker_combo(self, widget, sid):
        ids=self._speaker_ids(); colour=speaker_colour(sid,ids); foreground=contrast_text(colour)
        widget.setStyleSheet(f"QComboBox {{ background-color: {colour}; color: {foreground}; padding: 4px; border: 1px solid #555; }} QComboBox QAbstractItemView {{ background: #FFFFFF; color: #111111; selection-background-color: #D0D7DE; selection-color: #111111; }}")

    def _mapping_item_changed(self, item):
        if item is None or item.column() not in (2, 3):
            return
        sid_item=self.mapping_table.item(item.row(), 0)
        if sid_item:
            if item.column()==2: self._fill_from_people(item.row())
            self._schedule_mapping_refresh(sid_item.text())

    def people_changed(self):
        """v2.89: the People window was saved while this editor is open."""
        from .people import load
        self._people=load(self.name_db,self.campaign_id)

    def _people_to_offer(self,row):
        """v2.89: the People list for the Player cell of this row: those with no speaker here yet first."""
        t=self.mapping_table; here={t.item(r,2).text().strip().casefold() for r in range(t.rowCount()) if r!=row and t.item(r,2)}
        shown=[p for p in self._people if not p["hidden"]]
        return [p for p in shown if p["player"].casefold() not in here]+[p for p in shown if p["player"].casefold() in here]

    def _fill_from_people(self,row):
        """v2.89: you chose or typed someone of the People list: their role, nicknames and character come along, where nothing was
        set or where it came from the person who was there before. True when something was filled."""
        from .people import by_name, filled
        t=self.mapping_table; names=by_name(self._people); sid=t.item(row,0).text(); role,notes=t.cellWidget(row,1),t.cellWidget(row,5)
        text=lambda c: t.item(row,c).text().strip() if t.item(row,c) else ""
        person=names.get(text(2).casefold())
        if role is None: return False
        if person is not None and person["player"]!=text(2):   # a nickname, or other capitals: the name itself (this comes back here through itemChanged)
            t.item(row,2).setText(person["player"]); return True
        entry={"role":role.currentText(),"player":text(2),"player_nicknames":text(3),"character":text(4),"include_in_notes":notes.isChecked()}
        out=filled(entry,names,self._from_person.get(sid)); self._from_person[sid]=person
        if out==entry: return False
        role.setCurrentText(out["role"]); notes.setChecked(bool(out["include_in_notes"]))
        for c,field in ((3,"player_nicknames"),(4,"character")):
            if out[field]!=entry[field]: t.item(row,c).setText(out[field])
        return True

    def _schedule_mapping_refresh(self, sid, role_changed=False):
        if not sid:
            return
        self._pending_mapping_sids.add(str(sid))
        if role_changed:
            self._pending_mapping_role_sids.add(str(sid))
        timer=getattr(self, "_mapping_refresh_timer", None)
        if timer is not None:
            timer.start()

    def _flush_mapping_refresh(self):
        pending=set(self._pending_mapping_sids)
        role_changed=set(self._pending_mapping_role_sids)
        self._pending_mapping_sids.clear(); self._pending_mapping_role_sids.clear()
        if hasattr(self,"panel_btn"): self._update_panel_button(); self._fit_lower()   # v2.67; a longer name widens its column
        for sid in pending:
            row=next((r for r in range(self.mapping_table.rowCount())
                      if self.mapping_table.item(r, 0) and self.mapping_table.item(r, 0).text()==sid), -1)
            if row < 0:
                continue
            role=self.mapping_table.cellWidget(row, 1)
            include=self.mapping_table.cellWidget(row, 5)
            self.speaker_map[sid]={
                "role": role.currentText() if role else "Unknown",
                "player": self.mapping_table.item(row, 2).text().strip() if self.mapping_table.item(row, 2) else "",
                "player_nicknames": self.mapping_table.item(row, 3).text().strip() if self.mapping_table.item(row, 3) else "",
                "character": self.mapping_table.item(row, 4).text().strip() if self.mapping_table.item(row, 4) else "",
                "include_in_notes": bool(include.isChecked()) if include else False,
            }
        # Only relabel the dropdowns that contain the speaker being edited.
        # Do not rebuild every speaker dropdown or reapply the filter for a name edit.
        updated_combos=self._refresh_speaker_combo_labels(pending)
        for sid in pending:
            index=self.speaker_filter.findData(sid)
            if index >= 0:
                self.speaker_filter.setItemText(index, self._speaker_label(sid))
        if role_changed:
            self.apply_speaker_filter()
        if self.logger and pending:
            self.logger.info("Speaker mapping refresh | speakers=%s | affected_dropdowns=%s | role_filter_refresh=%s",
                len(pending), updated_combos, bool(role_changed))

    def _refresh_speaker_combo_labels(self, speaker_ids=None):
        ids=set(speaker_ids or self._speaker_ids())
        updated=0
        for sid in ids:
            live=[]
            for combo in self._speaker_combo_widgets.get(sid, []):
                try:
                    selected=combo.currentData()
                    combo.blockSignals(True)
                    try:
                        index=combo.findData(sid)
                        if index >= 0:
                            combo.setItemText(index, self._speaker_label(sid))
                        combo.setCurrentIndex(max(0, combo.findData(selected)))
                    finally:
                        combo.blockSignals(False)
                    live.append(combo)
                    updated += 1
                except RuntimeError:
                    # Qt has already deleted a widget after a row was removed.
                    continue
            self._speaker_combo_widgets[sid]=live
        return updated

    def _register_speaker_combo(self, combo):
        for index in range(combo.count()):
            sid=combo.itemData(index)
            if sid:
                self._speaker_combo_widgets.setdefault(str(sid), []).append(combo)

    def _unregister_speaker_combo(self, combo):
        if combo is None:
            return
        for sid, widgets in list(self._speaker_combo_widgets.items()):
            self._speaker_combo_widgets[sid]=[widget for widget in widgets if widget is not combo]

    def _reindex_text_editors(self, start_row=0):
        # Row positions are refreshed only after structural table edits, never per keystroke.
        for row in range(max(0, start_row), self.table.rowCount()):
            editor=self.table.cellWidget(row, 3)
            if editor is not None:
                editor.setProperty("table_row", row)

    def _find_widget_row(self, widget):
        try:
            row=int(widget.property("table_row"))
            if 0 <= row < self.table.rowCount() and self.table.cellWidget(row,3) is widget:
                return row
        except (TypeError, ValueError, RuntimeError):
            pass
        return -1

    def _schedule_text_resize(self, editor):
        self._pending_resize_editor=editor
        self._text_resize_timer.start()

    def _queue_fit(self, editor):
        """v2.68: fit this line's row to its text shortly (rows are built in batches as they scroll into view)."""
        queue=getattr(self,"_fit_queue",None)
        if queue is None: queue=self._fit_queue=[]
        queue.append(editor)
        timer=getattr(self,"_text_resize_timer",None)
        if timer is not None and not timer.isActive(): timer.start()   # not restarted: rows built while scrolling must not put it off

    def _refit_built_rows(self,*_):
        """v2.68: the text column changed width: the built rows are fitted again."""
        for row in range(self.table.rowCount()):
            w=self.table.cellWidget(row,3)
            if w is not None: self._queue_fit(w)

    def _apply_pending_text_resize(self):
        editor=self._pending_resize_editor
        self._pending_resize_editor=None
        queue=getattr(self,"_fit_queue",None) or []
        self._fit_queue=[]
        seen=set()
        for ed in ([editor] if editor is not None else [])+queue:
            if id(ed) in seen: continue
            seen.add(id(ed))
            try: row=self._find_widget_row(ed)
            except RuntimeError: continue
            self._resize_text_editor(ed,row)

    def _resize_text_editor(self, editor, row):
        try:
            if row < 0: return
            # v2.68: a QPlainTextEdit's document height is its number of lines (wrapped ones counted), not pixels: it
            # was used as pixels, so every row stayed at the smallest height and long lines had to be scrolled
            # v2.84.1: a new row is one line high, so its box showed a scroll bar, the text wrapped narrower and the row was
            # made for that: one line too tall once the bar was gone. Only a line over the largest height may have the bar.
            if editor.verticalScrollBarPolicy()!=Qt.ScrollBarAlwaysOff: editor.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            height=text_row_height(editor.document().size().height(),editor.fontMetrics().lineSpacing(),
                                   editor.document().documentMargin(),editor.frameWidth())
            if editor.height()!=height: editor.setFixedHeight(height)
            if height>=TEXT_ROW_MAX: editor.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            if row < self.table.rowCount() and self.table.rowHeight(row)!=height+6:
                self.table.setRowHeight(row,height+6)
        except (RuntimeError, AttributeError):
            pass

    def toggle_suggestions(self, hidden):
        self._show_lower()
        try:
            from .window_state import set_value
            set_value("editor/suggestions_folded","true" if hidden else "false")
        except Exception:
            pass
        self._suggestion_timer.start()   # v2.67: counted while hidden too (the button shows how many)
        self._update_suggestion_button()

    def _update_suggestion_button(self):
        n=self.suggestion_list.count() if hasattr(self,"suggestion_list") else 0
        hidden=not self.suggestion_toggle.isChecked()
        self.suggestion_toggle.setText((f"💡 Suggestions ({n})" if hidden else f"Hide suggestions ({n})"))
        self.suggestion_toggle.setToolTip("Vocabulary suggestions for the selected line (campaign and book names that look "
                                          "misheard). Never applied by themselves. Click to show or hide them under the lines.")

    def _mapping_complete(self):
        """v2.67: every speaker that has lines has a player / person, or a role other than Unknown."""
        if not self.mapping_table.rowCount(): return False
        used={str(s.get("speaker_id") or "") for s in (getattr(self,"segments",None) or [])}
        for r in range(self.mapping_table.rowCount()):
            sid=self.mapping_table.item(r,0).text() if self.mapping_table.item(r,0) else ""
            if used and sid not in used: continue
            role=self.mapping_table.cellWidget(r,1); player=self.mapping_table.item(r,2)
            if not ((player is not None and player.text().strip()) or (role is not None and role.currentText() not in ("","Unknown"))):
                return False
        return True

    def _update_panel_button(self):
        self.panel_btn.setText(("▾ Hide" if self.panel_btn.isChecked() else "▸ Show")+" speakers"
                               +("" if self._mapping_complete() else " · not all mapped"))

    def toggle_panel(self, on):
        """v2.83: the speakers under the lines, shown or folded away (remembered)."""
        from .window_state import set_value
        set_value("editor/panel_open","true" if on else "false")
        from .activity_log import result
        result("Speakers and tools panel","shown" if on else "folded")
        self._update_panel_button(); self._show_lower()

    def _show_lower(self):
        """v2.84: what is under the lines: the speakers (their button) with the suggestions beside them, or only the suggestions,
        one row high, while the selected line has any. The selected line stays in sight if it was."""
        if not hasattr(self,"_lower"): return
        players=self.panel_btn.isChecked(); on=self.suggestion_toggle.isChecked()
        offered=on and (players or self.suggestion_list.count()>0); beside=players and not on
        shown=(not self.players_box.isHidden(),not self.suggestion_box.isHidden(),not self._beside.isHidden(),not self._lower.isHidden())
        want=(players,offered,beside,players or offered)
        if shown!=want or not getattr(self,"_lower_ready",False):
            row=self.table.currentRow(); y=self.table.rowViewportPosition(row) if row>=0 else -1
            seen=row>=0 and 0<=y<self.table.viewport().height()
            for w,v in zip((self.players_box,self.suggestion_box,self._beside,self._lower),want): w.setVisible(v)
            self._lower_ready=True
            self._fit_lower()
            if seen: QTimer.singleShot(0,self,self._keep_line_in_sight)
            self._schedule_visible_rows()

    def _keep_line_in_sight(self):
        row=self.table.currentRow()
        if row>=0: self.table.scrollTo(self.table.model().index(row,3))

    def _set_small(self,on):
        """v2.136: the window became small (more room for the lines) or large again."""
        from .window_state import get_value
        self._small=on; self.small_tools_btn.setVisible(on)
        for act,_b in self._small_actions: act.setVisible(on)
        self._lower_buttons.fold(on)
        if on: self.small_tools_btn.setChecked(str(get_value("editor/small_tools","false")).lower()=="true")
        self._tools_folded.fold(on and not self.small_tools_btn.isChecked())
        self.small_tools_btn.setText("▾ Tools" if self.small_tools_btn.isChecked() else "▸ Tools")
        QTimer.singleShot(0,self._fit_lower)

    def _small_tools(self,on):
        from .window_state import set_value
        set_value("editor/small_tools","true" if on else "false"); self.small_tools_btn.setText("▾ Tools" if on else "▸ Tools")
        self._tools_folded.fold(self._small and not on)

    def _panel_dragged(self, *_):
        from .window_state import set_value
        if not self.players_box.isHidden():
            self._panel_height=self._left_split.sizes()[1]; set_value("editor/speakers_height",self._panel_height)

    def _players_dragged(self, *_):
        from .window_state import set_value
        self._players_width=self._lower.sizes()[0]; set_value("editor/players_width",self._players_width)

    def _players_widths(self):
        """(narrowest: Speaker ID, Role and Player; everything) in pixels, with the row numbers and the upright bar."""
        t=self.mapping_table; head=t.horizontalHeader()
        edge=t.verticalHeader().sizeHint().width()+2*t.frameWidth()+t.verticalScrollBar().sizeHint().width()+2
        return edge+sum(head.sectionSize(c) for c in range(3)),edge+head.length()

    def _fit_lower(self):
        """v2.84: the suggestions one row high; the speakers as high and wide as their table (at most about a third of the
        height), or as you dragged them."""
        try:
            if self._lower.isHidden(): return
            sizes=self._left_split.sizes(); total=sum(sizes)
            if not self.panel_btn.isChecked():
                row=max(self.suggestion_list.sizeHintForRow(0),self.fontMetrics().height()+8)+2*self.suggestion_list.frameWidth()+2
                row=max(row,self.accept_suggestion_btn.sizeHint().height())
                self._lower.setFixedHeight(row)
                if total>0: self._left_split.setSizes([total-row,row])
                return
            self._lower.setMinimumHeight(90); self._lower.setMaximumHeight(16777215)
            t=self.mapping_table; least,full=self._players_widths()
            self.players_box.setMinimumWidth(least)
            wide=sum(self._lower.sizes())
            if wide>0:
                left=max(least,self._players_width or full); left=min(left,max(least,wide-200))
                self._lower.setSizes([left,wide-left,wide-left])   # one of the two on the right is hidden
            if total<=0: return
            if self._panel_height: want=min(self._panel_height,int(total*0.7))
            else:
                want=t.horizontalHeader().sizeHint().height()+t.verticalHeader().length()+2*t.frameWidth()+4
                if left<full: want+=t.horizontalScrollBar().sizeHint().height()
                if not self.roles_btn.isHidden(): want+=self.roles_btn.sizeHint().height()+4
                want=max(90,min(want,int(total*0.34)))
            self._left_split.setSizes([total-want,want])
        except (RuntimeError, AttributeError):
            pass

    def _update_tool_counts(self):
        """v2.67: the tools strip: roll finder % checked, gaps checked, possible duplicates."""
        try:
            from .session_list import ROLL_PROGRESS_KEY, GAP_PROGRESS_KEY, rolls_progress, gaps_progress
            db=self.name_db if hasattr(self.name_db,"meta_get") else None
            rid=self.run.get("id","")
            rp=rolls_progress(db.meta_get(ROLL_PROGRESS_KEY.format(rid)) if db else None)
            gp=gaps_progress(db.meta_get(GAP_PROGRESS_KEY.format(rid)) if db else None)
            self.tool_rolls_btn.setText("🎲 Roll finder · "+(f"{rp[0]}% checked" if rp[0] is not None else "not opened"))
            self.tool_gaps_btn.setText("Suggested ranges · "+(f"{gp[1]} gaps checked" if gp[0] is not None and gp[1]!="no gaps"
                                                               else ("no gaps" if gp[1]=="no gaps" else "not opened")))
            from .run_import import duplicate_pairs
            n=len(duplicate_pairs(self._rows_shared()))
            self.tool_dupes_btn.setText(f"Review duplicates · {n}")
            if db and hasattr(db,"quotes") and self.run.get("recording_id"):
                self.tool_quotes_btn.setText(f"❝ Quotes · {len(db.quotes(self.run['recording_id']))}")
            heard=self._missed_kept() if db else None   # v2.83
            self.tool_missed_btn.setText("Missed speech"+(f" · {len(heard)}" if heard else ""))
            if db and hasattr(db,"session_points") and self.run.get("recording_id"):
                points=db.session_points(self.run["recording_id"]); kept=sum(p["state"]=="kept" for p in points); todo=sum(p["state"]=="suggested" for p in points)
                self.tool_points_btn.setText("📜 What happened"+(f" · {kept} kept"+(f", {todo} to check" if todo else "") if points else ""))
        except Exception:
            if self.logger: self.logger.debug("Tool counts not updated", exc_info=True)

    def toggle_pause(self):
        if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    @staticmethod
    def _voice_sample_tooltip(start,end):
        duration=max(0.0,float(end)-float(start))
        warning=" Not recommended: shorter than 5 seconds." if duration<5 else ""
        return f"Segment duration: {duration:.2f}s. Choose clean, single-speaker speech. Aim for at least 5 seconds; 10–20 seconds is better.{warning} This does not train a model yet."

    # ---- lazy rows (v2.20.1): a row only gets its six widgets when it is on screen or touched.
    # Until then the segment waits in self._staged and a cheap placeholder item shows its time/text.
    def _cw(self,row,col):
        self._ensure_row(row)
        return self.table.cellWidget(row,col)

    def _staged_segment(self,row):
        if row<0 or row>=self.table.rowCount() or self.table.cellWidget(row,0) is not None: return None
        item=self.table.item(row,0)
        return self._staged.get(item.data(Qt.UserRole)) if item is not None else None

    @contextlib.contextmanager
    def _quiet(self):
        """v2.149: a placeholder is put in or taken out without telling the table: each time it was told, it looked at every widget again
        (2 to 3 ms each: half of every step of the wheel). The row is drawn by its widgets, or off the screen."""
        model=self.table.model(); before=model.blockSignals(True)
        try: yield
        finally: model.blockSignals(before)

    def _ensure_row(self,row):
        seg=self._staged_segment(row)
        if seg is None: return
        self._staged.pop(seg['_edit_id'],None)
        with self._quiet(): self.table.takeItem(row,0); self.table.takeItem(row,3)
        self._make_row_widgets(row,seg)
        self._built_since_trim=getattr(self,"_built_since_trim",0)+1

    def _unbuild_row(self,row):
        """v2.48: give a built row's six widgets back and keep what it shows as a staged segment, exactly as when the
        editor opened. Nothing is edited: the values are read from the widgets and put back unchanged, the row keeps its
        height, and no draft save or undo step happens. Rows that cannot be read (a half-typed time), the selected row,
        the row being typed in and the row whose end is being set are never recycled. Returns True when recycled."""
        if row<0 or row>=self.table.rowCount() or self.table.cellWidget(row,0) is None: return False
        if row==self.table.currentRow() or row==self._end_capture_row: return False
        widgets=[self.table.cellWidget(row,c) for c in range(6)]
        focus=QApplication.focusWidget()
        if focus is not None and any(w is not None and (focus is w or w.isAncestorOf(focus)) for w in widgets): return False
        if self._pending_resize_editor is widgets[3]: return False
        self._fit_queue=[w for w in getattr(self,'_fit_queue',[]) if w is not widgets[3]]   # v2.68: a recycled row is not fitted
        try: seg=self._row_segment(row)
        except Exception: return False
        seg['text']=widgets[3].toPlainText()   # as typed (reading strips it; staging keeps it whole, like the widget)
        height=self.table.rowHeight(row)
        self._unregister_speaker_combo(widgets[2])
        for col in range(7): self.table.removeCellWidget(row,col)   # v2.77: column 6 is Said as
        self._stage_row(row,seg)
        self.table.setRowHeight(row,height)
        return True

    def _trim_built_rows(self,top,bottom,margin):
        """v2.48: when more than MAX_BUILT_ROWS rows have widgets, recycle the ones farthest from the screen."""
        if getattr(self,"_built_since_trim",0)<MAX_BUILT_ROWS-KEEP_BUILT_ROWS: return 0
        built=[r for r in range(self.table.rowCount()) if self.table.cellWidget(r,0) is not None]
        self._built_since_trim=max(0,len(built)-KEEP_BUILT_ROWS)
        if len(built)<=MAX_BUILT_ROWS: return 0
        centre=(top+bottom)/2.0
        far=sorted((r for r in built if r<top-margin or r>bottom+margin),key=lambda r:-abs(r-centre))
        recycled=0
        for r in far:
            if len(built)-recycled<=KEEP_BUILT_ROWS: break
            recycled+=self._unbuild_row(r)
        self._built_since_trim=max(0,len(built)-recycled-KEEP_BUILT_ROWS)
        return recycled

    def _stage_row(self,row,seg):
        self._staged[seg['_edit_id']]=seg
        marker=QTableWidgetItem(fmt_time(seg.get('start',0))); marker.setData(Qt.UserRole,seg['_edit_id'])
        marker.setFlags(Qt.ItemIsEnabled|Qt.ItemIsSelectable)
        preview=QTableWidgetItem(str(seg.get('text',''))); preview.setFlags(Qt.ItemIsEnabled|Qt.ItemIsSelectable)
        with self._quiet(): self.table.setItem(row,0,marker); self.table.setItem(row,3,preview)

    def _schedule_visible_rows(self,*_):
        timer=getattr(self,"_visible_timer",None)
        if timer is not None and self._staged: timer.start()
        # v2.72: which way the list is being scrolled, for building the next lines ahead of it
        try:
            now=self.table.verticalScrollBar().value()
            self._scroll_dir=-1 if now<getattr(self,"_scroll_last",0) else 1
            self._scroll_last=now
        except RuntimeError: pass

    PREBUILD_AHEAD=30    # lines built ahead of the screen while the editor is idle
    PREBUILD_BATCH=3     # at a time, so typing and scrolling are never held up

    def _prebuild_some(self):
        """v2.72: build a few lines just beyond the screen, in the direction of the last scroll, while nothing else is
        happening. Scrolling a screenful then finds its lines already built instead of building 40 at once (the short
        freeze on each page). Nothing is edited: these are the same lazy rows, built a little earlier."""
        try:
            n=self.table.rowCount()
            if not n or not self._staged or getattr(self,"_prebuild_left",0)<=0: return
            top=max(0,self.table.rowAt(0)); bottom=self.table.rowAt(max(0,self.table.viewport().height()-1))
            if bottom<0: bottom=min(n-1,top+40)
            step=getattr(self,"_scroll_dir",1)
            gap=self._spare_rows(bottom-top+1)+1
            r=(bottom+gap) if step>0 else (top-gap)
            built=0; looked=0
            while 0<=r<n and built<self.PREBUILD_BATCH and looked<self.PREBUILD_AHEAD:   # off the screen: nothing to draw again
                if self.table.cellWidget(r,0) is None and not self.table.isRowHidden(r):
                    self._ensure_row(r); built+=1
                r+=step; looked+=1
            self._prebuild_left-=max(built,1)
            if built and self._prebuild_left>0: self._prebuild_timer.start()
        except (RuntimeError, AttributeError):
            pass

    @staticmethod
    def _spare_rows(shown):
        """v2.83: lines built above and below the screen at once: 15 in a small window, fewer in a tall one, so a taller window
        does not open slower (the rest are built while idle)."""
        return max(4,min(15,(36-shown)//2))

    def _materialise_visible(self,margin=None):
        n=self.table.rowCount()
        if not n or not self._staged: return
        top=max(0,self.table.rowAt(0))
        bottom=self.table.rowAt(max(0,self.table.viewport().height()-1))
        if bottom<0: bottom=min(n-1,top+40)
        if margin is None: margin=self._spare_rows(bottom-top+1)
        todo=[r for r in range(max(0,top-margin),min(n-1,bottom+margin)+1) if self.table.cellWidget(r,0) is None and not self.table.isRowHidden(r)]
        if todo:   # v2.149: else the whole table was drawn again for nothing
            self.table.setUpdatesEnabled(False)
            try:
                for r in todo: self._ensure_row(r)
                self._trim_built_rows(top,bottom,margin)   # v2.48: keep the number of rows with widgets small
            finally:
                self.table.setUpdatesEnabled(True)
        timer=getattr(self,"_prebuild_timer",None)   # v2.72: then, when idle, the lines beyond the screen
        if timer is not None:
            self._prebuild_left=self.PREBUILD_AHEAD; timer.start()

    def showEvent(self,event):
        super().showEvent(event); self._schedule_visible_rows()

    def resizeEvent(self,event):
        super().resizeEvent(event); self._schedule_visible_rows()
        if event.size().height()!=event.oldSize().height() and hasattr(self,"panel_btn") and self.panel_btn.isChecked(): QTimer.singleShot(0,self,self._fit_lower)   # v2.84: a third of the new height

    def _row_speaker(self,row):
        staged=self._staged_segment(row)
        if staged is not None: return staged.get('speaker_id') or ""
        combo=self.table.cellWidget(row,2)
        return (combo.currentData() or "") if combo else ""

    def _row_segment(self,row):
        staged=self._staged_segment(row)
        if staged is not None:
            return {"_edit_id":staged['_edit_id'],"start":float(staged.get('start',0)),"end":float(staged.get('end',0)),
                    "speaker_id":staged.get('speaker_id') or "","text":str(staged.get('text','')).strip(),
                    "speaker_confirmed":bool(staged.get('speaker_confirmed',False)),"confirmed_voice_sample":bool(staged.get('confirmed_voice_sample',False))}
        get=lambda c:self.table.cellWidget(row,c)
        return {"_edit_id":get(0).property('edit_id'),"start":parse_time(get(0).text()),"end":parse_time(get(1).text()),
                "speaker_id":get(2).currentData() or "","text":get(3).toPlainText().strip(),
                "speaker_confirmed":get(4).isChecked(),"confirmed_voice_sample":get(5).isChecked()}

    def _row_edit_id(self,row):
        staged=self._staged_segment(row)
        if staged is not None: return staged['_edit_id']
        widget=self.table.cellWidget(row,0)
        return widget.property('edit_id') if widget is not None else None

    def _read_rows(self):
        result=[]
        previous_by_id={s.get('_edit_id'):s for s in self.segments if s.get('_edit_id')}
        built,item,staged,role=self.table.cellWidget,self.table.item,self._staged,Qt.UserRole
        for r in range(self.table.rowCount()):
            try:
                # v2.83: a row not built yet (nearly all of them) is read straight from its segment, as _row_segment does
                it=item(r,0) if built(r,0) is None else None; s=staged.get(it.data(role)) if it is not None else None
                seg=self._row_segment(r) if s is None else {"_edit_id":s['_edit_id'],"start":float(s.get('start',0)),"end":float(s.get('end',0)),
                    "speaker_id":s.get('speaker_id') or "","text":str(s.get('text','')).strip(),
                    "speaker_confirmed":bool(s.get('speaker_confirmed',False)),"confirmed_voice_sample":bool(s.get('confirmed_voice_sample',False))}
            except Exception as e:
                bad=[f"{'Start' if c==0 else 'End'} time \u201c{t}\u201d" for row,c,t,_ in self._bad_times() if row==r]
                raise ValueError(f"Segment row {r+1}: {', '.join(bad) or e}")
            if seg['start']<0 or seg['end']<seg['start']: raise ValueError(f"Segment row {r+1} has invalid start/end times.")
            old=previous_by_id.get(seg['_edit_id'], {})
            # Word timings are immutable editor metadata; reuse the existing list
            # instead of deep-copying every word on each autosave snapshot.
            seg['words']=old.get('words',[]) if old.get('text','').strip()==seg['text'] else []
            result.append(seg)
        return sorted(result,key=lambda x:(x['start'],x['end']))

    def _bad_times(self):
        """[(row, column, text, cleaned or None)] for the time boxes that cannot be read."""
        bad=[]
        for r in range(self.table.rowCount()):
            if self._staged_segment(r) is not None: continue   # rows not built yet still hold numbers
            for c in (0,1):
                widget=self.table.cellWidget(r,c)
                if widget is None: continue
                try: parse_time(widget.text())
                except (ValueError,TypeError): bad.append((r,c,widget.text(),clean_time(widget.text())))
        return bad

    def _timestamp_problem(self,error):
        """v2.50.3: say which line and which box, and offer the cleaned time. Nothing changes unless you press Yes."""
        bad=self._bad_times()
        if not bad:
            QMessageBox.warning(self,"Check timestamps",str(error)); return
        r,c,text,cleaned=bad[0]
        where=f"Line {r+1}, {'Start' if c==0 else 'End'} time reads \u201c{text}\u201d"
        self.table.selectRow(r); self.table.scrollTo(self.table.model().index(r,0))
        if cleaned is None:
            QMessageBox.warning(self,"Check timestamps",f"{where}, which is not a time. Type it as HH:MM:SS.mmm, then try again."); return
        if QMessageBox.question(self,"Check timestamps",f"{where}, which is not a time.\n\nChange it to \u201c{cleaned}\u201d?",
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)!=QMessageBox.Yes: return
        self.table.cellWidget(r,c).setText(cleaned)
        self._rebuild_playback_index(); self._schedule_draft_save()
        self._notify("Time corrected. Do that again.")

    def _selected_row(self): return self.table.currentRow()

    # ---- v2.83: the review keys follow the line being heard (review_by_ear) ----
    def _ear_on(self):
        box=getattr(self,"ear_box",None)
        return box is not None and box.isChecked()

    def _ear_playing(self): return self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState

    def _selected_id(self):
        row=self._selected_row()
        return self._row_edit_id(row) if row>=0 else None

    def _typing(self):
        """Whether you are typing in a box of this window. Selecting a line puts the cursor in its text by itself: that is
        not typing until you click there, type or move the cursor."""
        w=QApplication.focusWidget()
        if not isinstance(w,(QPlainTextEdit,QLineEdit)) or w.isReadOnly() or w.window() is not self: return False
        return w.property("edit_id") is None or self._cursor_in is None or self._cursor_in!=self._cursor_of(w)

    @staticmethod
    def _cursor_of(w):
        if isinstance(w,QLineEdit): return id(w),w.cursorPosition(),w.text()
        return id(w),w.textCursor().position(),w.document().revision()

    def _key_row(self):
        """The line the review keys act on: the selected one, or with "Keys follow the sound" the one being heard (or paused
        on, until another is selected). While you type it is the line you are in."""
        if not self._ear_on() or self._ear.row is None or self._typing(): return self._selected_row()
        if not self._ear_playing() and self._selected_id()!=self._ear_sel: return self._selected_row()
        return self._ear.row

    def _on_heard_line(self,fn):
        """A review key: fn on the line the keys act on. That line becomes the selected one, so every key works as it always did."""
        if not self._ear_on() or self._typing(): fn(); return
        row=self._key_row()
        if row>=0:
            if self.table.isRowHidden(row):
                self._notify("Nothing done: the line you hear is not in what Show lists now."); return
            if self._undo_timer.isActive(): self._undo_capture()   # an edit just before is its own undo step
            if row!=self._selected_row():
                self._ensure_row(row); self.table.setCurrentCell(row,3)
            self._ear_sel=self._selected_id()
            from .activity_log import once
            once("Review key on the line heard","playing" if self._ear_playing() else "paused")
            self._focus_to_list()
        fn(); self._focus_to_list(); self._refresh_key_mark()

    def toggle_ear(self,on):
        from .window_state import set_value
        from .activity_log import result
        set_value("editor/keys_follow_sound","true" if on else "false")
        result("Keys follow the sound","on" if on else "off")
        self._ear_switched(on)

    def _ear_switched(self,on):
        app=QApplication.instance()
        if self._ear_focus: app.focusChanged.disconnect(self._focus_moved)
        self._ear_focus=bool(on)
        self._ear.forget(); self._ear_id=None
        head=self.table.verticalHeader()
        head.setMinimumWidth(head.fontMetrics().horizontalAdvance("88888  ⌨")+14 if on else 0)   # as wide with the mark as without: the text does not move
        self._ear_min=self.ear_box.fontMetrics().horizontalAdvance("⌨ Keys follow the sound: line 88888")+32
        self.ear_box.setMinimumWidth(self._ear_min if on else 0)
        if on:
            app.focusChanged.connect(self._focus_moved)
            if self.player.playbackState()!=QMediaPlayer.PlaybackState.StoppedState: self._ear_moved(self.player.position())
        self._refresh_key_mark()

    def _focus_moved(self,_old,now):
        try:
            self._cursor_in=None
            if isinstance(now,(QPlainTextEdit,QLineEdit)) and not (QApplication.mouseButtons() and now.rect().contains(now.mapFromGlobal(QCursor.pos()))):
                self._cursor_in=self._cursor_of(now)   # put there by the program, not by a click on it
            self._refresh_key_mark()
        except RuntimeError: pass   # closing

    def _focus_to_list(self):
        """Out of the text the program put the cursor in: Ctrl+Z there would undo typing only."""
        w=QApplication.focusWidget()
        if w is not None and w.property("edit_id") is not None and w.window() is self: self.table.setFocus()

    def _ear_moved(self,pos):
        """The player is at pos (ms)."""
        if self._sentence:   # v2.137: played to the end of the sentence: the keys stay on the line that was played
            eid,a,b=self._sentence; row=self._row_for_edit_id(eid) if self._ear_id!=eid else self._ear.row
            if row is not None and row>=0 and a<=pos<=b:
                if self._ear_id!=eid or self._key_row()!=self._key_mark:
                    self._ear.row,self._ear_id=row,eid; self._refresh_key_mark()
                return
            self._sentence=None
        if not self._ear.moved(self._playback_intervals,self._playback_starts,pos/1000.0,time.monotonic(),self._speed(),self._ear_playing()):
            if self._key_row()!=self._key_mark: self._refresh_key_mark()   # typing began
            return
        self._ear_id=self._row_edit_id(self._ear.row) if self._ear.row is not None else None
        if not self._ear_playing(): self._ear_sel=self._selected_id()   # the playhead was put elsewhere while paused
        self._refresh_key_mark()

    def _ear_forget(self):
        """Another line is played on purpose, or playing stopped: what was heard before does not count."""
        self._ear.forget(); self._ear_id=None; self._sentence=None
        if self._ear_on(): self._refresh_key_mark()

    def _refresh_key_mark(self):
        """⌨ in front of the line the review keys act on, and its number on the switch."""
        row=self._key_row() if self._ear_on() else -1
        self.ear_box.setText("⌨ Keys follow the sound"+(f": line {row+1}" if row>=0 else ""))
        old=self._key_mark; self._key_mark=row
        for r in {old,row}:
            if 0<=r<self.table.rowCount(): self._set_playback_row_highlight(r,r==self._highlighted_playback_row)
        if old!=row: self._show_voice_guesses()

    def add_below(self):
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        row=max(0,self._selected_row())
        # _read_rows() is sorted by time, which may differ from table order, so find
        # the anchor by its edit id rather than by row number.
        anchor_id=self._row_edit_id(row) if row<self.table.rowCount() else None
        anchor=next((s for s in current if s['_edit_id']==anchor_id),None) or (current[-1] if current else {"start":0,"end":0,"speaker_id":""})
        start=float(anchor.get('end',anchor.get('start',0)))
        # If there is a gap before the next segment, the new segment fills exactly that gap.
        position=next((i for i,s in enumerate(current) if s['_edit_id']==anchor.get('_edit_id')),-1)
        following=current[position+1] if 0<=position<len(current)-1 else None
        end=start
        if following is not None and float(following.get('start',start))>start: end=float(following['start'])
        seg={"_edit_id":str(uuid.uuid4()),"start":start,"end":end,"speaker_id":anchor.get('speaker_id',''),"text":"","words":[],"speaker_confirmed":False,"confirmed_voice_sample":False}
        insert_at=min(row+1,self.table.rowCount())
        # Insert only one row. Rebuilding every widget in a multi-hour transcript
        # made this action unnecessarily expensive and could freeze the GUI.
        self.table.insertRow(insert_at)
        self._make_row_widgets(insert_at,seg)
        self._reindex_text_editors(insert_at)
        self.segments=current+[seg]
        self._rebuild_playback_index()
        self.table.selectRow(insert_at)
        self._cw(insert_at,3).setFocus()
        self.history.addItem("Added empty segment below selected segment"+(f" filling the gap {fmt_time(start)} to {fmt_time(end)}" if end>start else ""))
        self._schedule_draft_save()

    def insert_line(self,anchor_id,where,text,speaker="",at=None):
        """v2.123: a line with words that has no line yet: before or after the anchor's line, or at a second. Its length is guessed from its
        words, in the gap when there is one. Reviewed when you say who it was. One undo step. -> its id, None when the anchor is gone."""
        rows=self._read_rows(); i=next((n for n,s in enumerate(rows) if s['_edit_id']==anchor_id),-1)
        if i<0: return None
        a=rows[i]; long=max(0.5,min(6.0,0.35*len(text.split())))
        if where=="at" and at is not None: start=max(0.0,float(at)); end=start+long
        elif where=="before":
            end=float(a['start']); start=max(0.0,end-long)
            if i:
                last=rows[i-1]
                if start<last['end']<=end-0.3: start=float(last['end'])
                start=min(end,max(start,float(last['start'])+0.01))   # it stays below the line above it
        else:
            start=float(a['end']); end=start+long; following=rows[i+1] if i+1<len(rows) else None
            if following is not None and following['start']-start>=0.3: end=min(end,float(following['start']))
        seg={"_edit_id":str(uuid.uuid4()),"start":start,"end":end,"speaker_id":speaker or "","text":text,"words":[],"speaker_confirmed":bool(speaker),"confirmed_voice_sample":False}
        self._undo_capture()
        row=self._row_for_edit_id(anchor_id)+(where!="before") if where!="at" else next((r for r in range(self.table.rowCount()) if self._row_segment(r)['start']>start),self.table.rowCount())
        self.table.insertRow(row); self._make_row_widgets(row,seg); self._reindex_text_editors(row)
        self.segments=rows+[seg]; self._rebuild_playback_index()
        self.history.addItem("Added a line at "+fmt_time(start)); self._schedule_draft_save(); self._undo_capture()
        return seg["_edit_id"]

    def set_line_times(self,edit_id,start,end):
        """v2.125: where a line begins and ends, in seconds; it moves to its place in the list. One undo step. -> False when it is gone."""
        row=self._row_for_edit_id(edit_id)
        if row<0: return False
        start,end=round(max(0.0,float(start)),3),round(float(end),3)
        if end-start<0.05: raise ValueError("The end must be after the start. Nothing was changed.")
        self._undo_capture(); self._ensure_row(row)
        self._cw(row,0).setText(fmt_time(start)); self._cw(row,1).setText(fmt_time(end))
        near=[self._row_segment(r)['start'] for r in (row-1,row+1) if 0<=r<self.table.rowCount()]
        order=[self._row_segment(r)['start'] for r in range(max(0,row-1),min(self.table.rowCount(),row+2))]
        if near and order!=sorted(order):   # it belongs elsewhere now
            seg=next(s for s in self._read_rows() if s['_edit_id']==edit_id)
            self._unregister_speaker_combo(self._cw(row,2)); self.table.removeRow(row)
            to=next((r for r in range(self.table.rowCount()) if self._row_segment(r)['start']>start),self.table.rowCount())
            self.table.insertRow(to); self._make_row_widgets(to,seg); self._reindex_text_editors(min(row,to))
        self._rebuild_playback_index(); self.history.addItem("Line time set · "+fmt_time(start)); self._schedule_draft_save(); self._undo_capture()
        return True

    def split_at_cursor(self):
        row=self._selected_row()
        if row<0: return
        try: selected=self._row_segment(row)
        except Exception as e: self._timestamp_problem(e); return
        editor=self._cw(row,3); cursor=editor.textCursor(); pos=cursor.position(); text=selected['text']
        if pos<=0 or pos>=len(text):
            self._notify("Place the text cursor between two words in the transcript, then choose Split at text cursor."); return
        left=text[:pos].rstrip(); right=text[pos:].lstrip()
        if not left or not right: return
        # Use the selected row only. Rebuilding thousands of transcript rows here
        # was the main cause of the apparent GUI freeze on long sessions.
        old=next((x for x in self.segments if x.get('_edit_id')==selected['_edit_id']),{})
        ratio=len(left)/(len(left)+len(right))
        boundary=selected['start']+(selected['end']-selected['start'])*ratio
        playhead=self.player.position()/1000.0 if hasattr(self, "player") else -1
        use_playhead = float(selected["start"]) < playhead < float(selected["end"])
        words=old.get('words',[])
        if words and not use_playhead:
            target_chars=len(left)
            cumulative=0; best=None; best_distance=None
            for index,word in enumerate(words):
                token=str(word.get('word',''))
                cumulative += len(token)
                distance=abs(cumulative-target_chars)
                if best_distance is None or distance<best_distance:
                    best=(index,word); best_distance=distance
            if best:
                index,word=best
                left_end=float(word.get('end',boundary))
                right_start=float(words[index+1].get('start',left_end)) if index+1<len(words) else left_end
                boundary=(left_end+right_start)/2.0
        if use_playhead:
            boundary=playhead
        boundary=max(selected['start'],min(boundary,selected['end']))
        was=self._lines_now()   # v2.159: compared after it, as Split at | does
        right_id=str(uuid.uuid4()); self._split_since_merge(selected['_edit_id'],[right_id])
        # v2.153: the first part stays the same line (as when it is split with |): its choices in the roll finder and its quote hang on that id
        left_seg={**selected,'text':left,'end':boundary,'words':[]}
        right_seg={**selected,'text':right,'start':boundary,'_edit_id':right_id,'words':[],'speaker_confirmed':False,'confirmed_voice_sample':False}
        # Update the existing row in place.
        self._cw(row,0).setText(fmt_time(left_seg['start']))
        self._cw(row,1).setText(fmt_time(left_seg['end']))
        self._cw(row,3).setPlainText(left)
        # Insert only the new row; do not rebuild the complete table.
        self.table.insertRow(row+1)
        self._make_row_widgets(row+1,right_seg)
        self._reindex_text_editors(row+1)
        self.segments=[x for x in self.segments if x.get('_edit_id')!=selected['_edit_id']]+[left_seg,right_seg]
        self._rebuild_playback_index()
        self.table.selectRow(row+1); self._cw(row+1,3).setFocus()
        self.history.addItem("Split segment · boundary " + fmt_time(boundary))
        self._schedule_draft_save(); now=self._lines_now()
        if was is not None and now is not None: came_out.split("Line split at the cursor",was,[(selected['_edit_id'],[("",left),("",right)],[None,None])],now)

    # ---- v2.41: split / speaker markup ----
    def _speaker_lookup(self):
        """{name casefolded: speaker id} for {name} markup: player, nicknames, character (and its first word),
        the speaker label and id, and "DM" when there is one DM. A name shared by several speaker ids goes to the
        one with the most lines."""
        pc=self.name_db.player_characters(self.campaign_id,self.run['recording_id']) if (self.name_db is not None and self.campaign_id and hasattr(self.name_db,"player_characters")) else {}
        counts={}
        for x in self.segments: counts[x.get('speaker_id') or ""]=counts.get(x.get('speaker_id') or "",0)+1
        cands={}
        dms=[]
        for sid,m in with_people(self.speaker_map,self._people).items():
            if str(sid).startswith("_") or not isinstance(m,dict): continue
            player=(m.get("player") or "").strip()
            names=[sid,sid.replace("SPEAKER_","Speaker "),re.sub(r"^SPEAKER_0*(\d)",r"Speaker \1",sid),player]
            names+=[x.strip() for x in str(m.get("player_nicknames") or "").split(",")]
            for c in {(m.get("character") or "").strip(),pc.get(player,"") if player else ""}:
                if c: names+=[c,c.split()[0]]
            if (m.get("role") or "")=="DM": dms.append(sid)
            for n in names:
                n=str(n or "").strip()
                if n: cands.setdefault(n.casefold(),set()).add(sid)
        if len(dms)==1: cands.setdefault("dm",set()).add(dms[0])
        return {k:max(v,key=lambda sid:(counts.get(sid,0),sid)) for k,v in cands.items()}

    def _speaker_people(self):
        """v2.51: one entry per speaker id for initials in {name} markup (markup_split.initials_lookup)."""
        pc=self.name_db.player_characters(self.campaign_id,self.run['recording_id']) if (self.name_db is not None and self.campaign_id and hasattr(self.name_db,"player_characters")) else {}
        counts={}
        for x in self.segments: counts[x.get('speaker_id') or ""]=counts.get(x.get('speaker_id') or "",0)+1
        people=[]
        for sid,m in with_people(self.speaker_map,self._people).items():
            if str(sid).startswith("_") or not isinstance(m,dict): continue
            player=(m.get("player") or "").strip()
            people.append({"sid":sid,"player":player,"role":m.get("role") or "","lines":counts.get(sid,0),
                           "nicknames":[x.strip() for x in str(m.get("player_nicknames") or "").split(",") if x.strip()],
                           "character":(m.get("character") or "").strip() or (pc.get(player,"") if player else "")})
        return people

    def _initial_defaults(self):
        """v2.74: {initial: player name} you chose for this campaign when an initial fitted two people."""
        try:
            if self.name_db is None or not self.campaign_id: return dict(getattr(self,"_initials_mem",{}))
            return dict(json.loads(self.name_db.meta_get(f"initial_defaults/{self.campaign_id}") or "{}"))
        except Exception:
            return dict(getattr(self,"_initials_mem",{}))

    def _save_initial_defaults(self,mapping):
        self._initials_mem=dict(mapping)
        try:
            if self.name_db is not None and self.campaign_id:
                self.name_db.meta_set(f"initial_defaults/{self.campaign_id}",json.dumps(mapping,ensure_ascii=False))
        except Exception:
            if self.logger: self.logger.exception("Could not remember the initials")

    def forget_initials(self):
        had=self._initial_defaults()
        self._save_initial_defaults({})
        self._notify("Forgotten: "+", ".join(f"{{{c.upper()}}} = {n}" for c,n in sorted(had.items()))+". The list now opens on the player whose own name starts with the letter." if had
                     else "No initials were remembered.")

    def _open_input_list(self):
        """v2.76: drop the list of an open 'Who is it?' question down by itself (the selected person shows first)."""
        try:
            for w in QApplication.topLevelWidgets():
                if isinstance(w,QInputDialog) and w.isVisible():
                    box=w.findChild(QComboBox)
                    if box is not None: box.showPopup()
                    return
        except Exception:
            pass

    def _person_label(self,sid):
        m=self.speaker_map.get(sid,{}) if isinstance(self.speaker_map.get(sid),dict) else {}
        player=(m.get("player") or "").strip(); character=(m.get("character") or "").strip()
        if player and character: return f"{player} ({character})"
        return player or character or self._speaker_label(sid)

    def _markup_plan(self,items,ask=True):
        """items: [(edit_id, text)] -> ([(edit_id, parts, sids)], [unknown names]) for the lines that have markup.
        v2.51: initials work too ({S}, {DM}); one that fits several people is asked once (a short list). Returns
        (None, []) when that question is cancelled."""
        from .markup_split import parse_markup, resolve_with_codes, initials_lookup, own_initials, preferred_choice, AMBIGUOUS
        people=self._speaker_people()
        lookup=self._speaker_lookup(); codes=initials_lookup(people); plan=[]; unknown=[]; ambiguous={}
        # v2.76: an initial that fits two people is always asked, so a wrong guess cannot slip through; the list opens
        # by itself with the usual person selected (your last choice, else the player whose own name starts with it:
        # {A} = the player Alex, not someone else's character Ash), so Enter accepts it
        remembered=self._initial_defaults(); by_player={(p.get("player") or "").strip().casefold():p["sid"] for p in sorted(people,key=lambda p:p.get("lines",0)) if (p.get("player") or "").strip()}
        defaults={code:by_player[name.casefold()] for code,name in remembered.items() if name.casefold() in by_player}
        own=own_initials(people)
        for edit_id,text in items:
            parts=parse_markup(text)
            if not parts: continue
            sids,bad,amb=resolve_with_codes(parts,lookup,codes); unknown+=bad; ambiguous.update(amb)
            plan.append((edit_id,parts,sids))
        unknown=sorted(set(unknown),key=str.casefold)
        if ambiguous and not unknown and not ask:
            raise ValueError("{"+sorted(ambiguous)[0].upper()+"} could be more than one person: write the whole name. Nothing was changed.")
        if ambiguous and not unknown:
            chosen={}
            for code,choices in sorted(ambiguous.items()):
                labels=[self._person_label(sid) for sid in choices]
                pick=preferred_choice(code,choices,defaults,own)
                start=choices.index(pick) if pick in choices else 0
                QTimer.singleShot(0,self._open_input_list)
                label,ok=QInputDialog.getItem(self,"Split at |",f"{{{code.upper()}}} could be more than one person. Who is it?",labels,start,False)
                if not ok: return None,[]
                chosen[code]=choices[labels.index(label)]
                who=(self.speaker_map.get(chosen[code]) or {}).get("player") if isinstance(self.speaker_map.get(chosen[code]),dict) else ""
                if who:
                    remembered[code]=who; self._save_initial_defaults(remembered)
            plan=[(e,parts,[chosen[x[1]] if isinstance(x,tuple) and x[0]==AMBIGUOUS else x for x in sids]) for e,parts,sids in plan]
        return plan,unknown

    def _apply_markup_rows(self,plan):
        """Replace each planned line by its parts (the first keeps the line's id). Returns the number of lines added."""
        from .markup_split import split_by_parts
        by_row=sorted(((self._row_for_edit_id(e),e,parts,sids) for e,parts,sids in plan),reverse=True)
        old_by_id={x.get('_edit_id'):x for x in self.segments}
        added=0; first_row=self.table.rowCount()
        for row,edit_id,parts,sids in by_row:
            if row<0: continue
            self._ensure_row(row)
            seg=self._row_segment(row)
            seg['words']=list((old_by_id.get(edit_id) or {}).get('words') or [])
            # v2.42: an edited line has lost its word timings, so use Whisper's original words for the same stretch
            words=seg['words'] or [w for raw in self.raw_segments for w in (raw.get('words') or [])
                                   if seg['start']-0.3<=float(w.get('start',-1))<=seg['end']+0.3]
            pieces=split_by_parts(seg,[t for _n,t in parts],words=words)
            new=[]
            for i,(piece,sid) in enumerate(zip(pieces,sids)):
                piece={**piece,'_edit_id':edit_id if i==0 else str(uuid.uuid4())}
                if sid is not None:
                    piece['speaker_id']=sid; piece['speaker_confirmed']=True   # you said who it was
                elif i>0:
                    piece['speaker_confirmed']=False
                if i>0: piece['confirmed_voice_sample']=False
                new.append(piece)
            self._split_since_merge(edit_id,[x['_edit_id'] for x,sid in zip(new[1:],sids[1:]) if sid is None])
            if sids and sids[0] is not None and self._speaker_merge_undo: self._speaker_merge_undo["lines"].discard(edit_id)   # you said who it is
            self._unregister_speaker_combo(self._cw(row,2)); self.table.removeRow(row)
            for i,piece in enumerate(new):
                self.table.insertRow(row+i); self._make_row_widgets(row+i,piece)
            self.segments=[x for x in self.segments if x.get('_edit_id')!=edit_id]+new
            added+=len(new)-1; first_row=min(first_row,row)
        self._reindex_text_editors(first_row)
        self._rebuild_playback_index()
        return added

    _LOOKED_AT=frozenset((QEvent.MouseButtonPress,QEvent.MouseButtonRelease,QEvent.Resize,QEvent.ShortcutOverride,QEvent.KeyPress))

    def eventFilter(self,obj,event):
        """v2.44: Enter (without Shift) in a line that has | or {name} splits that line (v2.83: without asking). Elsewhere Enter
        works as before (a new line in the text)."""
        if event.type() not in self._LOOKED_AT: return False   # v2.149: every box on the list comes by here with every event
        try:
            if event.type() in (QEvent.MouseButtonPress,QEvent.MouseButtonRelease) and hasattr(self,"_filter_more") and obj is self.speaker_filter.view().viewport():   # v2.136
                if self.speaker_filter.view().indexAt(event.position().toPoint()).row()==self._filter_more:
                    if event.type()==QEvent.MouseButtonRelease:
                        self._show_every_choice(not self._every_choice); self.speaker_filter.hidePopup(); QTimer.singleShot(0,self.speaker_filter.showPopup)   # opened again: as tall as what is in it now
                    return True
                return False
            # v2.84.1: rows are built just before they come into sight, when their box does not have the column's width yet: the
            # text wraps more, the row is made for that and stayed too tall. Fitted again whenever the box changes width.
            if event.type()==QEvent.Resize and isinstance(obj,QPlainTextEdit) and event.size().width()!=event.oldSize().width():
                self._queue_fit(obj)
            # v2.85: a line's text box took Ctrl+Z and Ctrl+Y even with nothing typed in it, so the tick just made with Ctrl+Enter stayed
            if (event.type()==QEvent.ShortcutOverride and isinstance(obj,QPlainTextEdit) and obj.property("edit_id") is not None
                    and (event.matches(QKeySequence.Undo) or event.matches(QKeySequence.Redo))
                    and not obj.document().isUndoAvailable() and not obj.document().isRedoAvailable()):
                event.ignore(); return True   # the editor's own undo takes it
            # v2.47: > and < in a line change the speed (as on YouTube) instead of typing; speech never needs them
            if event.type()==QEvent.KeyPress and isinstance(obj,QPlainTextEdit) and event.text() in (">","<"):
                self._nudge_speed(1 if event.text()==">" else -1); return True
            # v2.74: Tab in a line's text goes to the next line's text (Shift+Tab: the one before); it used to type a tab
            if (event.type()==QEvent.KeyPress and isinstance(obj,QPlainTextEdit) and event.key() in (Qt.Key_Tab,Qt.Key_Backtab)
                    and not (event.modifiers() & (Qt.ControlModifier|Qt.AltModifier)) and obj.property("edit_id") is not None):
                if self._text_step(obj.property("edit_id"),-1 if event.key()==Qt.Key_Backtab else 1): return True
                return True
            if (event.type()==QEvent.KeyPress and isinstance(obj,QPlainTextEdit) and event.key() in (Qt.Key_Return,Qt.Key_Enter)
                    and not (event.modifiers() & Qt.ShiftModifier) and ('|' in obj.toPlainText() or re.search(r'\{[^{}]+\}',obj.toPlainText()))):
                edit_id=obj.property("edit_id")
                if edit_id is not None:
                    self.split_markup(only=[edit_id]); return True
        except Exception:
            if self.logger: self.logger.exception("Enter to split failed")
        return super().eventFilter(obj,event)

    def _text_step(self,edit_id,step):
        """v2.74: put the typing cursor in the text of the next (step 1) or previous (-1) line that is shown."""
        row=self._row_for_edit_id(edit_id)
        if row is None or row<0: return False
        n=self.table.rowCount(); row+=step
        while 0<=row<n and self.table.isRowHidden(row): row+=step
        if not 0<=row<n: return False
        self._ensure_row(row)
        self.table.setCurrentCell(row,3)
        w=self.table.cellWidget(row,3)
        if w is None: return False
        self.table.scrollTo(self.table.model().index(row,3))
        w.setFocus(Qt.TabFocusReason)
        cur=w.textCursor(); cur.movePosition(cur.MoveOperation.End); w.setTextCursor(cur)
        return True

    def split_markup(self,only=None):
        """v2.41: apply | and {name} typed into the lines (all lines that have them), after showing what will change.
        v2.83: one line is split without a question.
        v2.44: only = [edit_id]: just that line (Enter in a line with |)."""
        if not isinstance(only,(list,tuple,set)): only=None   # a button's clicked(bool)
        rows=range(self.table.rowCount()) if only is None else [r for r in (self._row_for_edit_id(e) for e in only) if r>=0]
        items=[(self._row_edit_id(r),self._row_text(r)) for r in rows]
        plan,unknown=self._markup_plan(items)
        if plan is None: return   # v2.51: who an initial is was not chosen; nothing changed
        if not plan:
            QMessageBox.information(self,"Split at |","No line has | or {name} in it.\n\nType | where a new speaker starts and {name} for who said it, "
                                    "for example:\n{Sam} Okay, oh my God! | {Alex} Yay! | {Kit} Let's go."); return
        if unknown:
            QMessageBox.warning(self,"Split at |","These names are not a player, nickname, character or speaker in this transcript:\n\n"
                                +", ".join(unknown)+"\n\nCorrect them (or add the nickname in the Speaker-to-player mapping), then try again. Nothing was changed."); return
        parts=sum(len(p) for _e,p,_s in plan); named=sum(1 for _e,_p,ss in plan for x in ss if x)
        if len(plan)>1 and QMessageBox.question(self,"Split at |",f"{len(plan)} line(s) will become {parts} line(s). {named} of them get the speaker you named "
                                "and are marked Reviewed. Split times come from Whisper's word timings where the line still has them, "
                                "otherwise from the length of each part: listen to the new lines.\n\nGo ahead? (Ctrl+Z undoes it.)",
                                QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes: return
        self._undo_capture(); was=self._lines_now()
        added=self._apply_markup_rows(plan)
        self.apply_speaker_filter()
        self.history.addItem(f"Split at | · {len(plan)} line(s) into {len(plan)+added}")
        self._schedule_draft_save(); self._undo_capture(); now=self._lines_now()
        if was is not None and now is not None: came_out.split("Lines split",was,plan,now)
        if len(plan)==1:
            row=self._row_for_edit_id(plan[0][0])
            if row>=0 and not self.table.isRowHidden(row):
                self.table.setCurrentCell(row,3); self.table.setFocus()   # not another line's text box: Ctrl+Z there undoes typing only
            from .activity_log import result
            result("Split at | without a question",f"1 line into {parts}")
            self._notify(f"Split into {parts} lines"+(f", {named} with the speaker you named (Reviewed)" if named else "")+". Listen to the new times. Ctrl+Z undoes it.")

    # ---- v2.30: name-correction pass ----
    def _row_for_edit_id(self,edit_id):
        for r in range(self.table.rowCount()):
            if self._row_edit_id(r)==edit_id: return r
        return -1

    def _play_edit_id(self,edit_id):
        """Play exactly that segment (also when the Show filter hides its row), from the Correct names window."""
        row=self._row_for_edit_id(edit_id)
        if row<0: return
        try: seg=self._row_segment(row)
        except Exception as e: QMessageBox.warning(self,"Invalid timestamp",str(e)); return
        self._filtered_playback_queue=[]; self._end_capture_row=None
        if not self.table.isRowHidden(row): self._go_to_row(row,focus=True)
        # Start a quarter of a second early so the first word is not clipped.
        self._ear_forget(); self.segment_stop_ms=int(seg['end']*1000)+250
        self.player.setPosition(max(0,int(seg['start']*1000)-250)); self.player.play()

    # ---- v2.141: the windows that also open without the editor on screen
    def play_bar(self):
        """A playback bar on this editor's player (play_bar), or None without sound."""
        if not self.audio_path or not hasattr(self.player,"positionChanged"): return None
        from .play_bar import PlayBar
        def speed(step):
            if step: self._nudge_speed(step)
            return self._speed()
        return PlayBar(self.player,self._bar_toggle,self._bar_seek,speed,self.come_up)

    def _bar_toggle(self):
        if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState: self.player.pause()
        else: self.player.play()

    def _bar_seek(self,ms):
        """To a place in the recording; past the end of the piece that was playing, it plays on."""
        self._filtered_playback_queue=[]; self._again=None
        if self.segment_stop_ms is not None and ms>=self.segment_stop_ms: self.segment_stop_ms=None
        self._ear_forget(); self.player.setPosition(int(ms))

    def come_up(self):
        """The editor on screen and in front, also when it was kept out of sight."""
        if self.isMinimized() or not self.isVisible(): self.showNormal()
        self.raise_(); self.activateWindow()

    def keep_out_of_sight(self):
        """The editor runs for one of its windows and is not on screen: it closes, saved, when none of its windows is open any more."""
        self._idle=0; self._aside=QTimer(self); self._aside.setInterval(700); self._aside.timeout.connect(self._aside_check); self._aside.start()

    def _out_of_sight(self): return self._aside is not None and not self.isVisible()

    def _aside_check(self):
        if self.isVisible(): self._aside.stop(); return   # you brought it up: it is yours to close
        def mine(w):
            while w is not None and w is not self: w=w.parentWidget()
            return w is self
        busy=(QApplication.activeModalWidget() is not None or self._range_thread_on()
              or any(w.isVisible() and mine(w) for w in QApplication.topLevelWidgets()))
        self._idle=0 if busy else self._idle+1
        if self._idle>1: self._aside.stop(); self.close()   # twice: one window can be making way for the next

    def closeEvent(self,event):
        """Qt closes a window that is not on screen without done(), which saves."""
        if self._aside is None or self.isVisible() or self._ending: super().closeEvent(event); return
        self.reject()
        if self._ending: event.accept()
        else: event.ignore(); self.come_up()   # it could not be saved, or something still runs: you can see why

    def _pause_or_resume_clip(self):
        """v2.31.2, for the Pause / resume buttons in the review windows: pause a playing clip, or carry on with
        a paused one. Returns False when no clip is playing or paused part-way (the window then plays its row)."""
        state=self.player.playbackState()
        if state==QMediaPlayer.PlaybackState.PlayingState: self.player.pause(); return True
        if state==QMediaPlayer.PlaybackState.PausedState and self.segment_stop_ms is not None: self.player.play(); return True
        return False

    def correct_names(self,only_ids=None):
        # only_ids (v2.31.2): review just these segments (the lines a range merge added).
        if not isinstance(only_ids,(set,list,tuple)): only_ids=None   # a button's clicked(bool)
        # Not timed as a whole: the review window stays open while the user ticks boxes, so a
        # 2-minute review was logged as a 163 s "slow step" (v2.30r1). Only the work is timed.
        if self.name_db is None or not self.campaign_id:
            QMessageBox.information(self,"Correct names","Open this transcript from the main window to correct names (the campaign's names list is needed)."); return
        open_nr=getattr(self,"_name_review",None)
        if open_nr is not None and open_nr.isVisible() and only_ids is None:
            open_nr.showNormal(); open_nr.raise_(); open_nr.activateWindow(); return
        from .name_review_dialog import NameReviewDialog
        # v2.60: a long transcript takes a few seconds to search: say so, with a busy pointer
        return self._open_name_review(only_ids)

    def _open_name_review(self,only_ids):
        from .name_review_dialog import NameReviewDialog
        rows,accepted,rejected,texts=self.name_db.name_review_data(self.campaign_id)
        if not rows and not accepted:
            QMessageBox.information(self,"Correct names","This campaign has no names yet. Add them in Campaign names and terminology first."); return
        run_skips=self.name_db.name_review_run_skips(self.run['id']) if hasattr(self.name_db,'name_review_run_skips') else []
        with saying("Correct names: reading the names of the campaign and its books…",self,key="names prepared"):
            segs,lower,index=self._prepare_name_review(rows,accepted,list(rejected)+run_skips,texts)
        if only_ids is not None:
            wanted=set(only_ids); segs=[x for x in segs if x.get('_edit_id') in wanted]
        record=lambda heard,intended,accept: self.name_db.record_name_review_decision(self.campaign_id,heard,intended,accept)
        skip=(lambda pairs: self.name_db.add_name_review_run_skips(self.run['id'],pairs)) if run_skips is not None and hasattr(self.name_db,'add_name_review_run_skips') else None
        import time as _time
        scan_start=_time.perf_counter()
        def reload():   # v2.46: Search again reads the lines as they are now
            out=[]
            for r in range(self.table.rowCount()):
                try: s=self._row_segment(r)
                except Exception: continue
                s['text']=self._row_text(r); out.append(s)
            return [x for x in out if x.get('_edit_id') in set(only_ids)] if only_ids is not None else out
        add_name=(lambda name,cat: self.name_db.add_campaign_name(self.campaign_id,name,cat)) if hasattr(self.name_db,'add_campaign_name') else None
        keep=(lambda words: self.name_db.add_name_review_kept(self.campaign_id,words)) if hasattr(self.name_db,'add_name_review_kept') else None
        dlg=NameReviewDialog(segs,index,lower,self._speaker_label,self._play_edit_id,record,self,skip=skip,pause=self._pause_or_resume_clip,
                             reload=reload,add_name=add_name,keep=keep)
        if self.logger: self.logger.info("Correct names | run=%s | %s suggestion(s) | scan %d ms",self.run["id"],len(dlg.suggestions),(_time.perf_counter()-scan_start)*1000)
        if only_ids is not None:
            dlg.setWindowTitle(dlg.windowTitle()+" (re-transcribed lines)")
            if not dlg.suggestions:
                self._notify("No possible name misspellings in the new lines."); return
        # v2.46: not modal, so you can play and edit other lines in the editor while it is open
        def applied():
            if dlg.chosen: QMessageBox.information(self,"Correct names",self._apply_name_corrections(dlg.chosen))
        dlg.accepted.connect(applied)
        self._name_review=dlg
        dlg.finished.connect(lambda *_: setattr(self,"_name_review",None))
        dlg.finished.connect(lambda *_: self._names_again())   # v2.77: the suggestions read your new choices
        dlg.setModal(False); dlg.show()

    @_log_if_slow()
    def _prepare_name_review(self,rows,accepted,rejected,texts):
        segs=[]
        for r in range(self.table.rowCount()):
            try: s=self._row_segment(r)
            except Exception: continue
            s['text']=self._row_text(r)  # exact text, so positions match when applying
            segs.append(s)
        lower=lowercase_vocabulary(texts+[s['text'] for s in segs])
        # Players' names (saved mappings in the campaign plus this editor's current, maybe unsaved, mapping).
        people=set(self.name_db.campaign_people(self.campaign_id)) if hasattr(self.name_db,'campaign_people') else set()
        for sid,m in self.speaker_map.items():
            if str(sid).startswith('_') or not isinstance(m,dict): continue
            for v in [m.get('player')]+str(m.get('player_nicknames') or '').split(','):
                v=str(v or '').strip()
                if v and v.casefold() not in {'dm','unknown','unmapped'} and '/' not in v: people.add(v)
        db=self.name_db
        books=db.book_names(self.campaign_id) if hasattr(db,'book_names') else []
        known=set()
        for fn in ('known_name_words','name_review_kept'):
            if hasattr(db,fn):
                try: known|=set(getattr(db,fn)(self.campaign_id))
                except Exception: pass
        index=NameIndex(rows,accepted,rejected,sorted(people,key=str.casefold),book_names=books,known_words=known)
        from .name_review import lower_counts   # v2.136: for the words that only sound like a name (sound_names)
        index.lower_counts=lower_counts(texts+[s['text'] for s in segs]); index.sheet_names=[]
        if hasattr(db,'character_snapshots'):
            from .other_readings import sheet_names
            newest={}
            for snap in db.character_snapshots(self.campaign_id): newest.setdefault(snap['ddb_id'],snap)
            index.sheet_names=sorted({n for snap in newest.values() for n in sheet_names(snap['summary']) if ' ' in n})   # one word ("Staff") is an ordinary word too often
        return segs,lower,index

    @_log_if_slow()
    def _apply_name_corrections(self,chosen):
        by_id={}
        for c in chosen: by_id.setdefault(c['edit_id'],[]).append(c)
        self._undo_capture()
        applied=0; changed=0; skipped=0
        for edit_id,items in by_id.items():
            row=self._row_for_edit_id(edit_id)
            if row<0 or (self._row_reviewed(row) and not all(c.get('reviewed') for c in items)):
                skipped+=len(items); continue  # reviewed segments are protected; v2.60: unless you ticked them on a Reviewed line yourself
            text=self._row_text(row)
            new_text,n=apply_to_text(text,[(c['offset'],c['length'],c['heard'],c['replacement']) for c in items])
            skipped+=len(items)-n
            if n:
                self._set_row_text(row,new_text); applied+=n; changed+=1
        if applied:
            pairs={}
            for c in chosen:
                key=('line edited','by you') if c.get('kind')=='line' else (c['heard'],c['replacement'])
                pairs[key]=pairs.get(key,0)+1
            summary=", ".join((f"{n} line(s) edited" if (h,r)==("line edited","by you") else f"{h} → {r} ×{n}") for (h,r),n in sorted(pairs.items(),key=lambda x:-x[1])[:8])
            self.history.addItem(f"Name corrected · {applied} item(s) in {changed} segment(s) · {summary}")
            if self.logger: self.logger.info("Name corrections applied | run=%s | words=%s | segments=%s",self.run["id"],applied,changed)
            self._schedule_draft_save(); self._undo_capture()
        lines=sum(1 for c in chosen if c.get('kind')=='line')
        msg=f"Changed {applied} item(s) in {changed} segment(s)"+(f", including {lines} edited line(s)." if lines else ".")
        if skipped: msg+=f" {skipped} not changed because the text had changed or the segment is Reviewed."
        return msg+" Ctrl+Z undoes this."

    # ---- re-transcribe a time range (v2.31) ----
    def _processed_wav(self):
        from .config import load_config
        return Path(load_config().get("recordings_dir","recordings"))/"processed_audio"/f"{self.run['recording_id']}.wav"

    def suggest_ranges(self):
        """v2.31.1: list likely problem spots; picking one opens Re-transcribe range on it, and the list
        comes back (recomputed from the current transcript) when that is finished or cancelled."""
        from .range_dialogs import SuggestedRangesDialog
        from .range_suggest import suggest_ranges
        self._suggest_return=False
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        wav=self._processed_wav(); checked=wav.is_file()
        duration=self.player.duration()/1000.0 if self.player.duration()>0 else None
        def compute(loose):
            try: return suggest_ranges(current,str(wav) if checked else None,duration,loose)
            except Exception as exc:
                if self.logger: self.logger.exception("Suggested ranges failed")
                QMessageBox.warning(self,"Suggested ranges",f"Could not check the transcript: {exc}"); return []
        tried=getattr(self,"_ranges_tried",set())
        from .session_list import GAPS_CHECKED_KEY, GAP_PROGRESS_KEY, gap_counts, marks_together, read_json
        db=self.name_db if hasattr(self.name_db,"meta_get") else None
        marked=read_json(db.meta_get(GAPS_CHECKED_KEY.format(self.run["id"])),[]) if db else []
        dlg=SuggestedRangesDialog(compute,fmt_time,self._play_range,self._pause_or_resume_clip,tried,checked,getattr(self,"_suggest_loose",False),self,
                                  checked=marked,bar=self.play_bar(),session=Path(str(self.run.get("recording_name") or "")).stem)
        # v2.68: not blocking: the editor can be used (and lines corrected) while the list is open
        open_one=getattr(self,"_suggest_dlg",None)
        try:
            if open_one is not None and open_one.isVisible(): open_one.close()
        except RuntimeError: pass
        def finished(result):
            self._suggest_dlg=None
            self._suggest_loose=dlg.loose.isChecked()
            if db:   # v2.66: the rows marked checked, and the gaps count for the main window's Gaps checked column
                try:
                    marks=marks_together(marked,dlg.checked_entries(),read_json(db.meta_get(GAPS_CHECKED_KEY.format(self.run["id"])),[]))   # v2.149: the phone's ticks stay
                    done,total=gap_counts(dlg.ranges,marks)
                    db.meta_set(GAPS_CHECKED_KEY.format(self.run["id"]),json.dumps(marks))
                    db.meta_set(GAP_PROGRESS_KEY.format(self.run["id"]),json.dumps({"checked":done,"total":total}))
                    self._main_window_refresh()
                except Exception:
                    if self.logger: self.logger.exception("Could not save the checked gaps")
            if result!=QDialog.Accepted or not dlg.chosen: return
            self._suggest_return=True
            self.retranscribe_range(preset=dlg.chosen)
        dlg.setModal(False); dlg.finished.connect(finished); self._suggest_dlg=dlg
        dlg.show(); dlg.raise_(); dlg.activateWindow()

    def _save_roll_progress(self,run_id,pct,done,rows):
        """v2.66: the roll finder's "% checked" when it closes, for the main window's Rolls checked column."""
        if not hasattr(self.name_db,"meta_set"): return
        from .session_list import ROLL_PROGRESS_KEY
        self.name_db.meta_set(ROLL_PROGRESS_KEY.format(run_id),json.dumps({"pct":int(pct),"done":int(done),"rows":int(rows)}))
        self._main_window_refresh()

    def _main_window_refresh(self):
        """v2.66: the main window's progress columns show what was just saved (it refreshes again when this editor closes)."""
        QTimer.singleShot(0,self._update_tool_counts)   # v2.67: and this window's tools strip
        owner=self.parent()
        if owner is not None and hasattr(owner,"refresh_recordings"):
            QTimer.singleShot(0,owner.refresh_recordings)

    def _back_to_suggestions(self):
        if getattr(self,"_suggest_return",False):
            self._suggest_return=False
            QTimer.singleShot(0,self.suggest_ranges)

    def retranscribe_range(self,preset=None):
        # preset: one (start, end) or, from Suggested ranges, a list of them (v2.31.3).
        # A button's clicked(bool) is not a range.
        if isinstance(preset,tuple): preset=[preset]
        elif not (isinstance(preset,list) and preset): preset=None
        if not self.audio_path or not Path(self.audio_path).is_file():
            QMessageBox.information(self,"Re-transcribe range","The recording file is not available, so Whisper cannot run on it."); return
        if getattr(self,"_range_thread",None) is not None:
            QMessageBox.information(self,"Re-transcribe range","A range is already being re-transcribed."); return
        owner=self.parent()
        if owner is not None and hasattr(owner,"_audio_worker_running") and owner._audio_worker_running():
            QMessageBox.information(self,"Re-transcribe range","A transcription or speaker identification is running in the main window. "
                                    "Wait for it to finish so they do not compete for the graphics card."); return
        from .config import load_config
        from .range_dialogs import RangeSetupDialog
        from .range_merge import selection_range
        from .campaign_settings import settings_for
        cfg=settings_for(load_config(),self.name_db,self.campaign_id)   # v2.82 (N170)
        rows=sorted({i.row() for i in self.table.selectionModel().selectedRows()}) or ([self.table.currentRow()] if self.table.currentRow()>=0 else [])
        segs=[]
        for r in rows:
            try: segs.append(self._row_segment(r))
            except Exception: pass
        start,end=(preset[0][0],preset[-1][1]) if preset else selection_range(segs)
        if end<=start: start,end=self.player.position()/1000.0,self.player.position()/1000.0+30.0
        if preset and len(preset)==1: start,end=preset[0]
        settings={"model":cfg.get("whisper_model","large-v3"),"device":cfg.get("whisper_device","cpu"),"compute":cfg.get("whisper_compute_type","int8"),
                  "vad_threshold":cfg.get("whisper_vad_threshold",0.4),"style_hint":cfg.get("whisper_style_hint",True)}
        setup=RangeSetupDialog(start,end,settings,fmt_time,parse_time,self,multi=preset if preset and len(preset)>1 else None)
        if setup.exec()!=QDialog.Accepted or not setup.values(): self._back_to_suggestions(); return
        v=setup.values(); self._range_request=v
        if preset: self._ranges_tried=getattr(self,"_ranges_tried",set())|set(preset)
        clips=[(max(0.0,a-v["padding"]),b+v["padding"]) for a,b in v["ranges"]]
        from .range_transcribe import RangeTranscriptionWorker
        worker=RangeTranscriptionWorker(self.run['recording_id'],self.audio_path,cfg.get("recordings_dir","recordings"),
                                        max(0.0,v["start"]-v["padding"]),v["end"]+v["padding"],settings["model"],settings["device"],
                                        settings["compute"],v["vad_threshold"],v["beam_size"],v["style_hint"],clips=clips,
                                        language=cfg.get("whisper_language","en"))   # v2.66: no German from a short clip
        thread=QThread(self); worker.moveToThread(thread)
        progress=WorkBar("Re-transcribe range",self)
        progress.canceled.connect(lambda w=worker: self._range_cancel(w))
        worker.progress.connect(progress.say)
        # Bound methods of this window (not lambdas) so the results are handled on the GUI thread.
        worker.finished.connect(self._range_finished)
        worker.failed.connect(self._range_failed)
        self._range_progress=progress
        thread.started.connect(worker.run)
        thread.finished.connect(self._range_thread_done)
        self._range_thread,self._range_worker=thread,worker
        if self.logger: self.logger.info("Re-transcribing range | run=%s | %s | vad=%s beam=%s style=%s",self.run["id"],
                                         ", ".join(f"{fmt_time(a)}-{fmt_time(b)}" for a,b in v["ranges"]),v["vad_threshold"],v["beam_size"],v["style_hint"])
        thread.start(); progress.show()

    def _may_listen(self,title):
        """Whether Whisper can run on this recording now; says why not."""
        why=self._listening_busy(", so Whisper cannot run on it")
        if why: QMessageBox.information(self,title,why[0].upper()+why[1:]+".")
        return not why

    def _listen_to(self,title,clips,options,finished,followup=None):
        """v2.83 (one way for Listen again for numbers and Missed speech): Whisper on many short clips, with a Stop window."""
        from .config import load_config
        from .campaign_settings import settings_for
        from .range_transcribe import RangeTranscriptionWorker
        cfg=settings_for(load_config(),self.name_db,self.campaign_id)
        worker=RangeTranscriptionWorker(self.run['recording_id'],self.audio_path,cfg.get("recordings_dir","recordings"),clips[0][0],clips[-1][1],
                                        cfg.get("whisper_model","large-v3"),cfg.get("whisper_device","cpu"),cfg.get("whisper_compute_type","int8"),
                                        0,options["beam_size"],False,clips=clips,language=cfg.get("whisper_language","en"),
                                        options=options,followup=followup,what="Listening to piece")
        thread=QThread(self); worker.moveToThread(thread)
        progress=WorkBar(title,self)
        progress.canceled.connect(lambda w=worker: self._range_cancel(w))
        worker.progress.connect(progress.say)
        worker.finished.connect(finished)
        worker.failed.connect(self._range_failed)
        self._range_progress=progress
        thread.started.connect(worker.run)
        thread.finished.connect(self._range_thread_done)
        self._range_thread,self._range_worker=thread,worker
        if self.logger: self.logger.info("%s | run=%s | pieces=%d",title,self.run["id"],len(clips))
        thread.start(); progress.show()

    def listen_for_numbers(self,done=None):
        """v2.82 (C1): listen again to the short stretches around roll talk for numbers Whisper never wrote. They are kept
        for this version (app_metadata) and offered in the roll finder's Possible rolls; no line is changed.
        done(): called on this window's thread when new results are in."""
        from . import number_check as nc
        title="Listen again for numbers"
        if not self._may_listen(title): return
        segments=[dict(s) for s in self._read_rows()]
        parts=nc.pieces(segments)
        if not parts:
            self._notify("No lines with roll talk are left to listen to (Reviewed stretches are left out)."); return
        minutes=max(1,round(len(parts)*nc.SECONDS_PER_PIECE/60))
        if QMessageBox.question(self,title,f"Whisper listens again to {len(parts)} short pieces around roll talk, for numbers it did not write the "
                                f"first time. About {minutes} minute(s) on the graphics card; Reviewed stretches are left out.\n\nNothing in the "
                                "transcript changes: the numbers are listed in Possible rolls. Start?")!=QMessageBox.Yes: return
        def second(per_clip):   # on the worker's thread: only its own copies
            return nc.again_clips(nc.new_numbers(parts,per_clip,segments)),nc.AGAIN
        self._numbers_request=(parts,segments,done)
        self._listen_to(title,nc.clips_for(parts),nc.LISTEN,self._numbers_finished,second)

    # ---- v2.83 (C5): speech with no line -------------------------------------------------------------------------------
    def _missed_kept(self):
        from .missed_speech import with_ids
        try:
            kept=json.loads(self.name_db.meta_get(f"missed_speech|{self.run['id']}") or "null")
            return None if kept is None else with_ids(kept)
        except Exception: return None

    def missed_speech(self,listen=False):
        """Stretches where Identify speakers heard someone and the transcript has no line: Whisper listens to each, and the
        window offers them as lines to add. What was heard is kept, so opening it again does not listen again."""
        from . import missed_speech as ms
        title="Missed speech"
        if self.name_db is None or not hasattr(self.name_db,"diarization_turns"): return
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        kept=self._missed_kept()
        if kept is not None and not listen:
            left=ms.still_missing(kept,current)
            if left: return self._show_missed(left)
        turns=self.name_db.diarization_turns(self.run["id"])
        if not turns:
            self._notify("Missed speech uses the voices found by Identify speakers: run Identify speakers on this version first."); return
        found=ms.not_heard_yet(ms.spans(turns,current),current)
        if not found:
            self._notify("No speech without a line was found (stretches between Reviewed lines are left out)."); return
        if not self._may_listen(title): return
        minutes=max(1,round(len(found)*ms.SECONDS_PER_PIECE/60))
        if QMessageBox.question(self,title,f"Someone is talking in {len(found)} short stretch(es) where the transcript has no line. Whisper can listen to each "
                                f"by itself: about {minutes} minute(s) on the graphics card. Stretches between Reviewed lines are left out.\n\nNothing is added by "
                                "itself: you choose from a list. Start?")!=QMessageBox.Yes: return
        self._missed_request=(found,current)
        self._listen_to(title,ms.clips_for(found),ms.LISTEN,self._missed_finished)

    def _missed_finished(self,payload):
        self._range_stop_ui()
        heard=self._missed_heard(payload)
        if heard: self._show_missed(heard)
        else: self._notify("Whisper heard no new words in those stretches.")

    def _missed_heard(self,payload):
        """What was heard in the stretches with no line, kept with this version. -> the list"""
        from . import missed_speech as ms
        from .activity_log import result as log_result
        data=json.loads(payload); found,current=self._missed_request; self._missed_request=None
        heard=ms.with_ids(ms.heard_lines(found,data.get("clips") or [],current)+[h for h in self._missed_kept() or [] if h.get("over")])
        self.name_db.meta_set(f"missed_speech|{self.run['id']}",json.dumps(heard))
        log_result("Missed speech",f"{len(found)} stretches",f"{len(heard)} with words",f"{data.get('settings',{}).get('seconds')} s")
        return heard

    listening=None

    # ---- v2.126: the same listening without its windows and questions, for the phone page. Nothing is changed by it: what is heard is offered ----
    def missed_stretches(self):
        """The stretches with speech and no line that Missed speech listens to. None: Identify speakers has not run on this version."""
        from . import missed_speech as ms
        turns=self.name_db.diarization_turns(self.run["id"]) if hasattr(self.name_db,"diarization_turns") else []
        if not turns: return None
        current=self._read_rows()
        return ms.not_heard_yet(ms.spans(turns,current),current)

    def missed_left(self):
        """What Missed speech heard before and still has no line. None: it has not listened yet."""
        from . import missed_speech as ms
        kept=self._missed_kept()
        return None if kept is None else ms.still_missing(kept,self._read_rows())

    def listen_quietly(self,what,start=0.0,end=0.0):
        """what: "missed" (every stretch with no line) or "again" (start to end, several ways). How it goes is in self.listening. ValueError: why not."""
        from . import missed_speech as ms, listen_again as la
        from .config import load_config
        from .campaign_settings import settings_for
        from .range_transcribe import RangeTranscriptionWorker,ALTERNATIVES
        why=self._listening_busy()
        if why: raise ValueError(why[0].upper()+why[1:]+".")
        cfg=settings_for(load_config(),self.name_db,self.campaign_id); more={}
        if what=="missed":
            found=self.missed_stretches()
            if found is None: raise ValueError("Missed words are looked for with the voices found by Identify speakers. Run that on the PC first.")
            if not found: raise ValueError("Every stretch with speech has a line (stretches between Reviewed lines are left out).")
            self._missed_request=(found,self._read_rows()); clips=ms.clips_for(found)
            more=dict(options=ms.LISTEN,what="Listening to piece")
        else:
            start,end=la.stretch(start,end); clips=[(max(0.0,start-la.PAD),end+la.PAD)]; names=""
            try: names=self.name_db.campaign_prompt_context(self.campaign_id)
            except Exception: pass
            more=dict(variants=ALTERNATIVES,names_prompt=names)
        worker=RangeTranscriptionWorker(self.run["recording_id"],self.audio_path,cfg.get("recordings_dir","recordings"),clips[0][0],clips[-1][1],
                                        cfg.get("whisper_model","large-v3"),cfg.get("whisper_device","cpu"),cfg.get("whisper_compute_type","int8"),
                                        0 if what=="missed" else cfg.get("whisper_vad_threshold",0.4),5,what!="missed" and cfg.get("whisper_style_hint",True),
                                        clips=clips,language=cfg.get("whisper_language","en"),**more)
        self.listening={"what":what,"start":start,"end":end,"state":"on","text":"Preparing…","result":None}
        thread=QThread(self); worker.moveToThread(thread)
        worker.progress.connect(self._quiet_progress); worker.finished.connect(self._quiet_done); worker.failed.connect(self._quiet_failed)
        thread.started.connect(worker.run); thread.finished.connect(self._range_thread_done)
        self._range_thread,self._range_worker=thread,worker
        if self.logger: self.logger.info("Phone: listening | run=%s | %s | pieces=%d",self.run["id"],what,len(clips))
        thread.start()

    def _range_thread_on(self): return getattr(self,"_range_thread",None) is not None

    def _quiet_progress(self,text):
        if self.listening: self.listening["text"]=text

    def _quiet_done(self,payload):
        from . import listen_again as la
        from .activity_log import result as log_result
        self._range_stop_ui(); on=self.listening
        try:
            if on["what"]=="missed": on["result"]=len(self._missed_heard(payload)); self._update_tool_counts()
            else:
                turns=self.name_db.diarization_turns(self.run["id"]) if hasattr(self.name_db,"diarization_turns") else []
                on["result"]=la.compare(json.loads(payload).get("versions") or [],self._read_rows(),on["start"],on["end"],turns)
                log_result("Listened again",f"{on['end']-on['start']:.0f} s",f"{len(on['result']['lines'])} lines heard otherwise",f"{len(on['result']['new'])} with no line")
            on["state"]="done"
        except Exception as exc:
            if self.logger: self.logger.exception("What was heard could not be read")
            on.update(state="failed",text=f"What was heard could not be read: {exc}")

    def _quiet_failed(self,message):
        self._range_stop_ui(); stopped="Stopped." in str(message)
        if self.logger and not stopped: self.logger.error("Listening for the phone failed | %s",message)
        self.listening.update(state="stopped" if stopped else "failed",text="Stopped." if stopped else f"Whisper could not listen: {message}")

    def add_heard(self,h,text,speaker):
        """One stretch that was heard, as a line. -> its id, or None when the transcript has those words there already."""
        text=" ".join(str(text or "").split())
        new,_there=self._add_missed([dict(h,text=text,group=speaker,who="",voice=None,words=h.get("words") if text==h["text"] else [])],note=False)
        return new[0]["_edit_id"] if new else None

    def missed_judged(self,h,added):
        """The stretch goes off the Missed speech list, and what sort of line you add is remembered (choice_memory), as in its window."""
        from . import choice_memory as cm
        kept=self._missed_kept() or []; left=[x for x in kept if not (abs(x["start"]-h["start"])<0.01 and x["text"]==h["text"])]
        if len(left)==len(kept): return
        self.name_db.meta_set(f"missed_speech|{self.run['id']}",json.dumps(left))
        try: counts=json.loads(self.name_db.meta_get(cm.KEY) or "{}")
        except Exception: counts={}
        self.name_db.meta_set(cm.KEY,json.dumps(cm.learn(counts,[h] if added else [],[] if added else [h]))); self._update_tool_counts()

    def ranges_to_hear(self):
        """Suggested ranges as its window lists them, each with "checked"."""
        from .range_suggest import suggest_ranges,GAP
        from .session_list import GAPS_CHECKED_KEY,read_json
        wav=self._processed_wav(); duration=self.player.duration()/1000.0 if self.player.duration()>0 else None
        done={(round(float(x[0]),1),round(float(x[1]),1)) for x in read_json(self.name_db.meta_get(GAPS_CHECKED_KEY.format(self.run["id"])),[])}
        return [dict(r,gap=GAP in r["reasons"],checked=(round(r["start"],1),round(r["end"],1)) in done)
                for r in suggest_ranges(self._read_rows(),str(wav) if wav.is_file() else None,duration)]

    def range_checked(self,start,end,on=True):
        """The Checked tick of Suggested ranges."""
        from .session_list import GAPS_CHECKED_KEY,GAP_PROGRESS_KEY,gap_counts,read_json
        key=GAPS_CHECKED_KEY.format(self.run["id"]); at=(round(start,1),round(end,1)); ranges=self.ranges_to_hear()
        rng=next((r for r in ranges if (round(r["start"],1),round(r["end"],1))==at),None)
        kept=[x for x in read_json(self.name_db.meta_get(key),[]) if (round(float(x[0]),1),round(float(x[1]),1))!=at]
        if on: kept.append([at[0],at[1],bool(rng and rng["gap"])])
        checked,total=gap_counts(ranges,kept)
        self.name_db.meta_set(key,json.dumps(kept)); self.name_db.meta_set(GAP_PROGRESS_KEY.format(self.run["id"]),json.dumps({"checked":checked,"total":total}))
        self._main_window_refresh()

    def _show_missed(self,heard):
        from .review_windows import MissedSpeechDialog
        from .activity_log import result as log_result
        log_result("Missed speech list",f"{len(heard)} offered, none in the transcript already")
        old=getattr(self,"_missed_win",None)
        if old is not None: old.close()
        from . import choice_memory as cm, missed_speech as ms
        heard=ms.with_ids(heard); base={h["id"] for h in self._missed_kept() or []}
        def keep(left):   # v2.149: with what the phone or a new listen changed while the list was open
            left=ms.with_ids(left)
            self.name_db.meta_set(f"missed_speech|{self.run['id']}",json.dumps(ms.together(base,left,self._missed_kept() or []))); base.update(h["id"] for h in left)
        try: current=self._read_rows(); heard=[dict(h,under=ms.under(h,current)) for h in heard]
        except Exception: pass   # a time half typed: no ⚠ then
        def counts():
            try: return json.loads(self.name_db.meta_get(cm.KEY) or "{}")
            except Exception: return {}
        dlg=MissedSpeechDialog(heard,self._speaker_label,fmt_time,self._play_range if self.audio_path else None,self,counts=counts(),people=lambda: [(sid,self._speaker_label(sid)) for sid in self._speaker_ids()],marks=self._missed_marks)
        dlg.who_says.connect(self._who_says_missed)
        dlg.judged.connect(lambda added,off: self.name_db.meta_set(cm.KEY,json.dumps(cm.learn(counts(),added,off))))
        dlg.add.connect(self._add_missed); dlg.add_match.connect(self._add_and_match)
        dlg.dropped.connect(keep)
        dlg.finished.connect(lambda *_: self._update_tool_counts())
        dlg.listen_again.connect(lambda: self.missed_speech(listen=True))
        dlg.second_voices.connect(self.second_voices)
        dlg.setAttribute(Qt.WA_DeleteOnClose); self._missed_win=dlg
        dlg.finished.connect(lambda *_,d=dlg: setattr(self,"_missed_win",None) if getattr(self,"_missed_win",None) is d else None)
        dlg.show(); return dlg

    def second_voices(self):
        """v2.83: what someone said while another person was talking (talk_over_worker, DiCoW), offered in the Missed speech list."""
        from . import dicow
        from .config import load_config
        from .campaign_settings import settings_for
        from .talk_over_worker import TalkOverWorker
        title="Second voices"
        if self.name_db is None or not hasattr(self.name_db,"recording_turns"): return
        if not self._may_listen(title): return
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        rec=self.run["recording_id"]; turns=self.name_db.recording_turns(rec); there=dicow.folder() is not None
        if QMessageBox.question(self,title,"Whisper writes down one voice at a time. A second model, DiCoW, can listen for what someone said while another person "
                                f"was talking: about {'3' if turns else '7'} minutes for a long session on the graphics card.\n\n"
                                +("" if there else f"The model is not on this PC yet: Yes downloads {dicow.SIZE} once from Hugging Face ({dicow.MODEL}).\n\n")
                                +"Nothing is added by itself: the lines go into the Missed speech list, not ticked. About 4 in 10 belong in the transcript. Start?")!=QMessageBox.Yes: return
        cfg=settings_for(load_config(),self.name_db,self.campaign_id); token=""
        try:
            from .credentials import get_huggingface_token
            token=get_huggingface_token()
        except Exception: pass
        worker=TalkOverWorker(cfg.get("recordings_dir","recordings"),rec,self.audio_path,[dict(s) for s in current],turns,token,cfg.get("diarization_device","cpu"),download=not there)
        thread=QThread(self); worker.moveToThread(thread)
        progress=WorkBar(title,self)
        progress.canceled.connect(lambda w=worker: self._range_cancel(w))
        worker.progress.connect(progress.say)
        worker.finished.connect(self._second_voices_done); worker.failed.connect(self._second_voices_failed)
        self._range_progress=progress; self._range_thread,self._range_worker=thread,worker
        thread.started.connect(worker.run); thread.finished.connect(self._range_thread_done)
        thread.start(); progress.show()

    def _second_voices_failed(self,message):
        self._range_stop_ui()
        if "Stopped." in str(message): self._notify("Stopped. Nothing was changed."); return
        QMessageBox.warning(self,"Second voices",f"The second voices could not be heard: {message}\n\nNothing was changed.")

    def _second_voices_done(self,data):
        from . import missed_speech as ms
        from .activity_log import result as log_result
        self._range_stop_ui()
        self.name_db.save_recording_turns(self.run["recording_id"],data.get("turns"))
        kept=ms.with_ids(sorted([h for h in self._missed_kept() or [] if not h.get("over")]+data["heard"],key=lambda h:h["start"]))
        if kept: self.name_db.meta_set(f"missed_speech|{self.run['id']}",json.dumps(kept))
        log_result("Second voices",f"{data['pieces']} pieces",f"{len(data['heard'])} offered",f"{data['seconds']} s")
        self._update_tool_counts()
        if not data["heard"]: self._notify("No second voice was heard that the transcript does not have."); return
        self._show_missed(ms.still_missing(kept,self._read_rows()))

    def _add_missed(self,chosen,note=True):
        """-> (the new lines, how many were left out)."""
        from . import missed_speech as ms
        from .activity_log import result as log_result
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return [],0
        # v2.83: words a line at that moment has by now (added from another list, or corrected meanwhile) are not added again
        there=[h for h in chosen if ms.repeats(h,current)]; chosen=[h for h in chosen if not ms.repeats(h,current)]
        if there: log_result("Missed speech not added",f"{len(there)} already in the transcript")
        if not chosen:
            self._notify("Nothing added: the transcript has those words at that moment already."); return [],len(there)
        self._undo_capture()
        new=ms.new_lines(chosen,set(self._speaker_ids()))
        self._missed_yours={s["_edit_id"] for s,h in zip(new,chosen) if h.get("who") and s["speaker_id"]}   # v2.140: the speaker you chose
        self.speaker_map.update(self._values_raw(current)[2])
        self.segments=sorted(current+new,key=lambda s:(s["start"],s["end"])); self._speaker_ids_cache=None
        self._populate_speakers(); self._render_segments(); self._undo_capture()
        self.history.addItem(f"Missed speech: {len(new)} line(s) added"); self._schedule_draft_save()
        log_result("Missed speech added",f"{len(new)} lines")
        if note: self._notify(f"{len(new)} line(s) added (not ticked Reviewed). Ctrl+Z takes them out. Match voices checks who says them."
                              +(f" {len(there)} left out: the transcript has those words there already." if there else ""))
        return new,len(there)

    def _add_and_match(self,chosen):
        """v2.83 (Add and match voices): the ticked lines go in, then Match voices listens to only those and gives each the
        person it sounds most like. One undo step. Without voices to compare with, the lines are only added."""
        from . import line_voice as lv
        new,left=self._add_missed(chosen,note=False)
        if not new: return
        left=f" {left} left out: the transcript has those words there already." if left else ""
        yours=self._missed_yours; whole=len(new); new=[s for s in new if s["_edit_id"] not in yours]
        if yours: left=f" {len(yours)} kept the speaker you chose."+left
        if not new: self._notify(f"{whole} line(s) added, not ticked Reviewed.{left} Ctrl+Z takes them out."); return
        why=self._voices_busy() or ("" if self.name_db is not None and hasattr(self.name_db,"line_voices") else "voices need the session's database")
        if not why:
            learned=self._voice_learning(self._read_rows())
            if not lv.can_learn(learned["own"],learned["others"]):
                why=f"there are no voices to compare with yet (at least {lv.LEAST_LINES} Reviewed lines each of two people with a player set)"
        lines={s["_edit_id"]:(self.run["recording_id"],lv.line_key(s)) for s in new if lv.has_sound(s)}
        if why or not lines:
            self._notify(f"{whole} line(s) added, not ticked Reviewed. Their speakers were not matched: {why or 'they are too short'}.{left} Ctrl+Z takes them out."); return
        self._matching_new={"whole":whole,"was":{s["_edit_id"]:s["speaker_id"] for s in new},"roles":learned["roles"],"left":left}
        self._start_voices("Add and match voices",lines,learned,self._new_voices_finished,self._new_voices_failed)

    def _missed_marks(self,text):
        """v2.140: | and {name} in a line of Missed speech, read as in a line of the editor. -> [(words, speaker id)], [] when it cannot be done."""
        plan,unknown=self._markup_plan([("",text)])
        if unknown: self._notify("Not a speaker of this session: "+", ".join("{"+x+"}" for x in unknown)+". That line stays on the list."); return []
        return [(words,sid or "") for (_name,words),sid in zip(plan[0][1],plan[0][2])] if plan else []

    def _who_says_missed(self,asked):
        """v2.140 (Who says it? in Missed speech): the voices of lines that are still only offered. Nothing in the transcript changes."""
        from . import line_voice as lv
        win=self._missed_win; tell=lambda t: self._notify(t)
        why=self._voices_busy() or ("" if self.name_db is not None and hasattr(self.name_db,"line_voices") else "voices need the session's database")
        if not why:
            try: current=self._read_rows()
            except Exception as e: self._timestamp_problem(e); return
            learned=self._voice_learning(current)
            if not lv.can_learn(learned["own"],learned["others"]): why=f"there are no voices to compare with yet (at least {lv.LEAST_LINES} Reviewed lines each of two people with a player set)"
        lines={win.voice_key(h):(self.run["recording_id"],lv.line_key(h)) for h in asked if lv.has_sound(h)}
        if why or not lines: tell(f"Who says it was not looked for: {why or 'the lines are too short'}."); return
        self._who_roles=learned["roles"]
        self._start_voices("Who says it?",lines,learned,self._who_says_finished,self._voices_failed)

    def _who_says_finished(self,data):
        from . import line_voice as lv
        from .activity_log import result as log_result
        self._range_stop_ui()
        if data["new"]: self.name_db.save_line_voices(data["new"])
        if data.get("overlaps") is not None: self.name_db.save_overlaps(self.run["recording_id"],data["overlaps"])
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        found=data["found"]; ids,_new=lv.speaker_for({who for who,_p in found.values()},current,self._values_raw(current)[2],self._who_roles)
        here=set(self._speaker_ids()); got={k:(sid,found[k][1]) for k,sid in lv.likeliest_ids(found,ids).items() if sid in here}
        sure=sum(p>=lv.SURE for _s,p in got.values()); log_result("Missed speech: who says it",f"{len(got)} lines",f"{sure} sure",f"{data['seconds']} s")
        win=getattr(self,"_missed_win",None)
        if win is not None: win.voices(got)
        self._notify(f"Voices compared for {len(got)} line(s): {sure} at least 90% sure, {len(got)-sure} less sure. Nothing is added yet: listen, and choose another speaker where it is wrong.")

    def _new_voices_failed(self,message):
        self._range_stop_ui(); n=self._matching_new["whole"]
        stopped="Stopped." in str(message)
        if self.logger and not stopped: self.logger.error("Add and match voices failed | %s",message)
        self._notify(f"{n} line(s) added, not ticked Reviewed. Their speakers were not matched: "+("you stopped it" if stopped else str(message))+". Ctrl+Z takes them out.")

    def _new_voices_finished(self,data):
        from . import line_voice as lv
        from .activity_log import result as log_result
        self._range_stop_ui()
        req=self._matching_new; found=data["found"]; was=req["was"]
        if data["new"]: self.name_db.save_line_voices(data["new"])
        if data.get("overlaps") is not None: self.name_db.save_overlaps(self.run["recording_id"],data["overlaps"])
        # beside what Match voices found for the other lines: "Voice fits nobody well" and Alt+Q / Alt+W know the new ones too
        for key,more in (("voice_match",dict(found)),("voice_second",getattr(found,"second",{}))):
            try: kept=json.loads(self.name_db.meta_get(f"{key}|{self.run['id']}") or "{}")
            except Exception: kept={}
            self.name_db.meta_set(f"{key}|{self.run['id']}",json.dumps({**kept,**more}))
        self._voice_cache=None
        self._undo_capture()   # what was edited meanwhile is a step of its own
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        mapping=self._values_raw(current)[2]
        ids,entries=lv.speaker_for({who for who,_p in found.values()},current,mapping,req["roles"])
        give=lv.likeliest_ids(found,ids)
        lines,got=lv.given(current,was,give)
        here=sum(s.get("_edit_id") in was for s in current)
        if got:
            from .people import filled
            self.speaker_map.update(mapping)
            used={give[e] for e in got}
            for sid,entry in entries.items():
                if sid in used: self.speaker_map[sid]=filled(entry,self._people)
            # one undo step: the lines are in every kept state as if they had come with this speaker
            self._undo_stack=[lv.given(s,was,give)[0] for s in self._undo_stack]; self._redo_stack=[lv.given(s,was,give)[0] for s in self._redo_stack]
            self._undo_state=lv.given(self._undo_state,was,give)[0]; self._undo_key=self._state_key(self._undo_state)
            row=self._selected_id()
            self.segments=lines; self._speaker_ids_cache=None
            self._populate_speakers(); self._render_segments()
            row=self._row_for_edit_id(row) if row is not None else -1
            if row>=0: self._go_to_row(row)
            self.history.addItem(f"Missed speech: {len(got)} added line(s) given a speaker by voice"); self._schedule_draft_save()
        unsure=sum(1 for e in got if found[e][1]<lv.SURE)
        log_result("Add and match voices",f"{len(was)} lines",f"{len(got)} given a speaker",f"{unsure} unsure",f"{data['seconds']} s")
        from .missed_speech import under
        same=[s for s in lines if s.get("_edit_id") in was and s.get("speaker_id") in under(s,[x for x in lines if x is not s])]   # the louder voice may have won
        if same: req["left"]=f" {len(same)} have the same speaker as the line they lie over, so check those: "+", ".join(fmt_time(s["start"])[:8] for s in same[:6])+(" and more." if len(same)>6 else ".")+req["left"]
        if not here: self._notify("The added lines are not in the transcript any more: nothing was changed."); return
        self._notify(f"{here+req['whole']-len(was)} line(s) added, not ticked Reviewed; {len(got)} have the speaker they sound most like"
                     +(f", {unsure} of them less than 90% sure (Show → “Voice fits nobody well”)" if unsure else "")+f".{req['left']} One Ctrl+Z takes them out.")

    def _numbers_finished(self,payload):
        from . import number_check as nc
        from .activity_log import result as log_result
        self._range_stop_ui()
        data=json.loads(payload); parts,segments,done=self._numbers_request; self._numbers_request=None
        found=nc.mark_again(nc.new_numbers(parts,data.get("clips") or [],segments),data.get("clips2") or [])
        self.name_db.meta_set(f"numbers_heard|{self.run['id']}",json.dumps(found))
        twice=sum(1 for f in found if f["again"]); log_result("Numbers without counting on noise",f"{len(found)} listed")
        log_result("Listen again for numbers",f"{len(found)} offered",f"{twice} heard twice",f"{data.get('settings',{}).get('seconds')} s")
        self._notify(f"Listened again: {len(found)} number(s) not in the transcript, {twice} of them heard twice. They are in the roll finder → Possible rolls."
                     if found else "Listened again: no numbers that are not in the transcript already.")
        if done is not None:
            try: done()
            except RuntimeError: pass   # the window that asked has been closed

    # ---- v2.88: the D&D Beyond game log beside the rolls (ddb_log) ----
    def _ddb_rolls(self):
        """The log's rolls from around the day of this session (its played-on date, or the file's date: either may be wrong)."""
        if not hasattr(self.name_db,"ddb_rolls"): return []
        rolls=self.name_db.ddb_rolls(self.campaign_id)
        if not rolls: return []
        from .session_list import parse_day
        rec=self.name_db.get_recording(self.run.get("recording_id")); keys=rec.keys() if rec else ()
        days=[parse_day(rec[k]) for k in ("played_on","file_modified") if k in keys and rec[k]]
        from datetime import datetime
        times=[datetime.fromisoformat(d).timestamp() for d in days if d]
        near=[r for r in rolls if any(-2*86400<=r["at"]-t<=3*86400 for t in times)]
        return near if times else rolls

    def _session_day(self):
        """The played-on date of this session ("2026-08-23"), or "" when none is set."""
        from .session_list import parse_day
        rec=self.name_db.get_recording(self.run.get("recording_id")) if hasattr(self.name_db,"get_recording") else None
        return (parse_day(rec["played_on"]) or "") if rec and "played_on" in rec.keys() and rec["played_on"] else ""

    def _ddb_who(self,roll):
        if not hasattr(self,"_ddb_people"): self._ddb_people=self.name_db.ddb_campaign(self.campaign_id)
        _number,names,dm=self._ddb_people or (None,{},"")
        return names.get(roll.get("character") or "") or roll.get("name") or ("DM" if dm and roll.get("user")==dm else "")

    def _fetch_ddb_log(self,parent):
        """Read the log on your click; new rolls are kept in the database. -> what to say, or None (already told why not)."""
        from . import ddb_auth, ddb_log
        title="D&D Beyond log"; self._ddb_people=found=self.name_db.ddb_campaign(self.campaign_id)
        if not ddb_auth.has_session():
            QMessageBox.information(parent,title,"No D&D Beyond account is connected. Main window → Campaign names → D&D Beyond account, then try again."); return None
        if not found:
            QMessageBox.information(parent,title,"The campaign's number on D&D Beyond is not known yet: refresh one character of this campaign in Campaign names, then try again."); return None
        whole=f"ddb_log_whole|{self.campaign_id}"   # once read to its end, a later reading stops at the first page that is known
        known={r["id"] for r in self.name_db.ddb_rolls(self.campaign_id)} if self.name_db.meta_get(whole) else set()
        try: got=run_blocking_in_thread(lambda: ddb_log.fetch(found[0],ddb_auth.account_token,known,step=step),parent=parent,label="Reading the game log of your campaign on D&D Beyond…")
        except Exception as exc:
            self.logger.warning("D&D Beyond log not read: %s",exc) if getattr(self,"logger",None) else None
            QMessageBox.warning(parent,title,f"The log could not be read: {exc}"); return None
        new=self.name_db.save_ddb_rolls(self.campaign_id,got["rolls"]); everything=self.name_db.ddb_rolls(self.campaign_id)
        if got["ended"]=="end": self.name_db.meta_set(whole,"1")
        from .activity_log import result
        result("D&D Beyond log read",f"{got['messages']} messages",f"{len(got['rolls'])} rolls",f"{new} new",f"{got['pages']} pages",got["ended"])
        if not everything: return "The log has no rolls."
        from datetime import datetime
        return (f"{new} new rolls read; {len(everything)} kept in all, the oldest from {datetime.fromtimestamp(everything[0]['at']):%d %b %Y}."
                +(" Older ones were not read (the most in one go)." if got["ended"]=="limit" else ""))

    def _heard_numbers(self):
        """The numbers kept by the last Listen again for numbers on this version."""
        try: return json.loads(self.name_db.meta_get(f"numbers_heard|{self.run['id']}") or "[]")
        except Exception: return []

    def alternatives(self,preset=None):
        """v2.45: the selected stretch re-transcribed three ways (range_transcribe.ALTERNATIVES), shown side by side."""
        if not self.audio_path or not Path(self.audio_path).is_file():
            QMessageBox.information(self,"Alternatives","The recording file is not available, so Whisper cannot run on it."); return
        if getattr(self,"_range_thread",None) is not None:
            QMessageBox.information(self,"Alternatives","The last run is still stopping or running (it finishes the piece it is on). Try again in a few seconds."); return
        owner=self.parent()
        if owner is not None and hasattr(owner,"_audio_worker_running") and owner._audio_worker_running():
            QMessageBox.information(self,"Alternatives","A transcription or speaker identification is running in the main window. "
                                    "Wait for it to finish so they do not compete for the graphics card."); return
        from .config import load_config
        from .range_merge import selection_range
        from .range_transcribe import RangeTranscriptionWorker,ALTERNATIVES
        from .campaign_settings import settings_for
        cfg=settings_for(load_config(),self.name_db,self.campaign_id)   # v2.82 (N170)
        if isinstance(preset,tuple): start,end=preset
        else:
            rows=sorted({i.row() for i in self.table.selectionModel().selectedRows()}) or ([self.table.currentRow()] if self.table.currentRow()>=0 else [])
            segs=[]
            for r in rows:
                try: segs.append(self._row_segment(r))
                except Exception: pass
            start,end=selection_range(segs)
        if end-start<0.5:
            self._notify("Select the line or lines to try again first."); return
        if end-start>120:
            QMessageBox.information(self,"Alternatives",f"That is {end-start:.0f} seconds. Choose 2 minutes or less: it is transcribed four "
                                    "ways. (Re-transcribe range… takes longer stretches.)"); return
        names=""
        if self.name_db is not None and self.campaign_id and hasattr(self.name_db,"campaign_prompt_context"):
            try: names=self.name_db.campaign_prompt_context(self.campaign_id)
            except Exception: names=""
        pad=2.0
        v={"start":start,"end":end,"ranges":[(start,end)],"padding":pad,"vad_threshold":cfg.get("whisper_vad_threshold",0.4),
           "beam_size":5,"style_hint":cfg.get("whisper_style_hint",True),"alternatives":True}
        self._range_request=v
        worker=RangeTranscriptionWorker(self.run['recording_id'],self.audio_path,cfg.get("recordings_dir","recordings"),
                                        max(0.0,start-pad),end+pad,cfg.get("whisper_model","large-v3"),cfg.get("whisper_device","cpu"),
                                        cfg.get("whisper_compute_type","int8"),v["vad_threshold"],5,v["style_hint"],
                                        clips=[(max(0.0,start-pad),end+pad)],variants=ALTERNATIVES,names_prompt=names,
                                        language=cfg.get("whisper_language","en"))
        thread=QThread(self); worker.moveToThread(thread)
        progress=WorkBar("Alternatives",self)
        progress.canceled.connect(lambda w=worker: self._range_cancel(w))
        worker.progress.connect(progress.say)
        worker.finished.connect(self._alternatives_finished)
        worker.failed.connect(self._range_failed)
        self._range_progress=progress
        thread.started.connect(worker.run)
        thread.finished.connect(self._range_thread_done)
        self._range_thread,self._range_worker=thread,worker
        if self.logger: self.logger.info("Alternatives | run=%s | %s-%s",self.run["id"],fmt_time(start),fmt_time(end))
        thread.start(); progress.show()

    def _alternatives_finished(self,payload):
        self._range_stop_ui()
        from .alternatives_dialog import AlternativesDialog
        data=json.loads(payload); v=self._range_request; s=data.get("settings",{})
        try: current=[x for x in self._read_rows() if v["start"]-0.5<=float(x["start"])<=v["end"]+0.5]
        except Exception as e: self._timestamp_problem(e); return
        versions=data.get("versions",[])
        if self.logger: self.logger.info("Alternatives done | %s s | %s",s.get("seconds"),
                                         [(x["label"],len(x["segments"]),x.get("same_as","")) for x in versions])
        old=getattr(self,"_alternatives",None)
        if old is not None:
            try: old.close()
            except Exception: pass
        dlg=AlternativesDialog(current,versions,v["start"],v["end"],fmt_time,self._play_range,self._pause_or_resume_clip,
                               f"Whisper {s.get('model_name')} · {s.get('seconds')} s for all {len(versions)}.",self,padding=v.get("padding",2.0))
        # v2.46: not modal, so the editor (its playback speed, lines and buttons) can be used while choosing
        dlg.accepted.connect(lambda d=dlg,vv=v,ss=s: self._alternative_chosen(d,vv,ss))
        self._alternatives=dlg
        dlg.finished.connect(lambda *_: setattr(self,"_alternatives",None))
        dlg.setModal(False); dlg.show()

    def _alternative_chosen(self,dlg,v,s):
        pick=dlg.chosen()
        if pick is None: return
        self._range_request=v   # the stretch this window was for (another may have run since)
        ps=pick.get("settings",{})
        merged={"segments":pick["segments"],"clips":[{"clip_start":s.get("clip_start",max(0.0,v["start"]-v["padding"])),"segments":pick["segments"]}],
                "settings":{"model_name":f"{s.get('model_name')} ({pick['label']})","vad_threshold":ps.get("vad_threshold"),
                            "beam_size":ps.get("beam_size"),"style_hint_used":ps.get("style_hint_used"),"seconds":s.get("seconds")}}
        self._range_result(json.dumps(merged,ensure_ascii=False))

    def _range_thread_done(self):
        self._range_thread=None; self._range_worker=None

    def _range_stop_ui(self):
        p=getattr(self,"_range_progress",None)
        if p is not None: p.end(); self._range_progress=None
        if getattr(self,"_range_thread",None) is not None: self._range_thread.quit()

    def _range_finished(self,payload):
        self._range_stop_ui()
        try: self._range_result(payload)
        finally: self._back_to_suggestions()

    def _range_failed(self,message):
        self._range_stop_ui()
        if "Stopped." in str(message):   # v2.50: you stopped it: say so quietly, and it can be started again straight away
            self._notify("Stopped. You can start it again.")
            return
        QMessageBox.warning(self,"Re-transcribe range",f"Whisper could not re-transcribe the range: {message}")
        self._back_to_suggestions()

    def _range_cancel(self,worker):
        """v2.50: Stop or closing the progress window stops the run; it finishes the piece of text it is on first."""
        worker.stop()
        self._notify("Stopping… (it finishes the piece it is working on first, at most a few seconds)")

    def _play_range(self,start,end,again=False):
        self._filtered_playback_queue=[]   # v2.83: Play shown does not go on after it
        self._ear_forget(); self.segment_stop_ms=int(end*1000)+250
        self._again=(max(0,int(start*1000)-250),self.segment_stop_ms) if again else None   # v2.84 (#36): over and over until paused
        self.player.setPosition(max(0,int(start*1000)-250)); self.player.play()

    # v2.148: what the phone page asks of this player (phone_sound)
    def play_from(self,start,end=None):
        """From this second, up to end or until paused."""
        self._filtered_playback_queue=[]; self._end_capture_row=None; self._ear_forget(); self._again=None
        self.segment_stop_ms=None if end is None else int(end*1000); ms=max(0,int(start*1000))
        if self._audio_recovery_pending or self.player.mediaStatus() in (QMediaPlayer.MediaStatus.NoMedia,QMediaPlayer.MediaStatus.LoadingMedia):
            self._audio_recovery_position=ms; self._audio_recovery_resume=True; self._audio_recovery_scroll=None   # the recording is still being loaded: it begins when that is done
            self._audio_recovery_pending=True; self._finish_if_already_loaded(); return
        self.player.setPosition(ms); self.player.play()

    def pause_playing(self):
        if self._audio_recovery_pending: self._audio_recovery_resume=False
        self._filtered_playback_queue=[]; self.player.pause()

    def can_play(self): return bool(self._play_path) and Path(self._play_path).is_file() and self.player.mediaStatus()!=QMediaPlayer.MediaStatus.InvalidMedia

    def is_playing(self): return self._ear_playing() or bool(self.player.mediaStatus()!=QMediaPlayer.MediaStatus.InvalidMedia and self._audio_recovery_pending and self._audio_recovery_resume)

    def playing_at(self): return (self._audio_recovery_position if self._audio_recovery_pending else self.player.position() or 0)/1000

    def _play_on_to(self,end):
        """v2.121: the sound goes on from where it is, now up to end (the roll finder's next row, close after this one)."""
        self._filtered_playback_queue=[]; self._ear_forget(); self._again=None
        self.segment_stop_ms=int(end*1000)+250; self.player.play()

    def _range_result(self,payload):
        from .range_dialogs import RangeMergeDialog
        from .range_merge import apply_choices
        data=json.loads(payload); v=self._range_request; s=data.get("settings",{})
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        text=(f"Whisper {s.get('model_name')} · speech threshold {s.get('vad_threshold')} · beam {s.get('beam_size')} · "
              f"punctuation hint {'on' if s.get('style_hint_used') else 'off'} · {s.get('seconds')} s")
        turns=[]
        if self.name_db is not None and hasattr(self.name_db,"diarization_turns"):
            try: turns=self.name_db.diarization_turns(self.run['id'])
            except Exception: turns=[]
        # Each range gets the text of its own clip, so padding shared by neighbouring ranges is not offered twice.
        clips=data.get("clips") or [{"clip_start":max(0.0,v["start"]-v.get("padding",0)),"segments":data.get("segments",[])}]
        from .dedupe import without_removed
        removed=self.removed_lines()
        ranges=[]
        for a,b in v.get("ranges",[(v["start"],v["end"])]):
            clip=next((c for c in clips if abs(float(c["clip_start"])-max(0.0,a-v.get("padding",0)))<0.01),None)
            if clip is not None: ranges.append((a,b,without_removed(clip["segments"],removed,current)))   # v2.153: they were offered again
        playing=lambda: self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState
        fresh=without_removed(data.get("segments",[]),removed,current)   # v2.64.2: lines you removed stay out
        if len(fresh)<len(data.get("segments",[])):
            self._notify(f"{len(data.get('segments',[]))-len(fresh)} new line(s) left out: the same words as lines you removed as duplicates.")
        data=dict(data,segments=fresh)
        dlg=RangeMergeDialog(current,data.get("segments",[]),v["start"],v["end"],self._speaker_label,fmt_time,self._play_range,text,self,
                             speaker_ids=self._speaker_ids(),turns=turns,pause=self._pause_or_resume_clip,ranges=ranges,is_playing=playing)
        if not dlg.slots:
            self._notify("Neither the transcript nor the new run has any speech in that range."); return
        if dlg.exec()!=QDialog.Accepted: return
        new_ids,picked_ids=self._apply_range_merge(current,dlg.slots,dlg.choices(),turns,text,v,dlg.speakers())
        if new_ids and dlg.check_names() and self.name_db is not None and self.campaign_id:
            self.correct_names(only_ids=new_ids)
        # v2.32.1: a speaker the user picked counts as reviewed. Done after the names check, because
        # Correct names never changes Reviewed segments.
        if picked_ids and dlg.review_picked():
            marked=0
            for edit_id in picked_ids:
                row=self._row_for_edit_id(edit_id)
                box=self._cw(row,4) if row>=0 else None
                if box is not None and not box.isChecked(): box.setChecked(True); marked+=1
            if marked:
                self.history.addItem(f"Marked {marked} re-transcribed line(s) Reviewed (speaker picked in the compare window)")
                self._schedule_draft_save(); self._undo_capture()
            if new_ids:
                row=self._row_for_edit_id(new_ids[0])
                if row>=0: self._go_to_row(row)

    @_log_if_slow()
    def _apply_range_merge(self,current,slots,choices,turns,settings_text,v,speakers=None):
        """Returns the edit ids of the added segments."""
        from .range_merge import apply_choices
        self._undo_capture()
        merged,summary=apply_choices(current,slots,choices,turns,speakers=speakers)
        if not summary["added"] and not summary["removed"]: return [],[]
        row=self.table.currentRow()
        self.segments=merged; self._speaker_ids_cache=None
        self._populate_speakers()
        if not self._replace_rows_in_place(current,merged): self._render_segments()
        self._highlighted_playback_row=-1
        # v2.31.3: rebuilding the list put it back at the top, so the new lines were hard to find.
        # Go to the first new line (or, if none was added, back to where the user was).
        target=self._row_for_edit_id(summary["new_ids"][0]) if summary["new_ids"] else -1
        if target>=0: self._hold_scroll_until=0; self._go_to_row(target)
        elif self.table.rowCount(): self._go_to_row(min(max(row,0),self.table.rowCount()-1))
        self._undo_capture()
        where=(f"{fmt_time(v['start'])[:8]}–{fmt_time(v['end'])[:8]}" if len(v.get("ranges",[]))<=1
               else f"{len(v['ranges'])} ranges from {fmt_time(v['start'])[:8]} to {fmt_time(v['end'])[:8]}")
        self.history.addItem(f"Re-transcribed {where} · {summary['rows_used']} row(s): "
                             f"{summary['removed']} segment(s) replaced by {summary['added']} ({summary['words_before']} → {summary['words_after']} words) · "
                             f"speakers from {summary['speakers_from']} · {settings_text}")
        if self.logger: self.logger.info("Range merged | run=%s | %s",self.run["id"],{k:x for k,x in summary.items() if k not in ("new_ids","picked_ids")})
        self._schedule_draft_save(); self._came_out("New text put in",merged,left=(len(current)-summary["removed"]+summary["added"],self.table.rowCount()))
        return summary["new_ids"],summary["picked_ids"]

    def _replace_rows_in_place(self,current,merged):
        """v2.41: after a merge, remove and insert only the rows that changed instead of rebuilding the whole table
        (about 200 ms on a 4,600-line session). Returns False, changing nothing, when the result would not be exactly
        what a full rebuild shows (a kept line changed, or the order differs); the caller then rebuilds as before."""
        key=lambda s:(float(s.get('start',0)),float(s.get('end',0)))
        desired=sorted(merged,key=key)
        merged_ids={s.get('_edit_id') for s in merged}
        table_ids=[self._row_edit_id(r) for r in range(self.table.rowCount())]
        if None in table_ids or len(set(table_ids))!=len(table_ids): return False
        old_by_id={s.get('_edit_id'):s for s in current}
        fields=('start','end','speaker_id','text','speaker_confirmed')
        for s in merged:
            old=old_by_id.get(s.get('_edit_id'))
            if old is not None and any(old.get(f)!=s.get(f) for f in fields): return False
        kept_table=[i for i in table_ids if i in merged_ids]
        kept_desired=[s.get('_edit_id') for s in desired if s.get('_edit_id') in old_by_id]
        if kept_table!=kept_desired or len(kept_table)!=len([s for s in merged if s.get('_edit_id') in old_by_id]): return False
        self.table.setUpdatesEnabled(False)
        try:
            first=self.table.rowCount()
            for r in range(len(table_ids)-1,-1,-1):
                if table_ids[r] not in merged_ids:
                    self._unregister_speaker_combo(self._cw(r,2)); self._staged.pop(table_ids[r],None)
                    self.table.removeRow(r); first=min(first,r)
            for i,s in enumerate(desired):
                if s.get('_edit_id') not in old_by_id:
                    self.table.insertRow(i); self._make_row_widgets(i,s); first=min(first,i)
            for r in range(self.table.rowCount()): self.table.setVerticalHeaderItem(r,None)
            self._reindex_text_editors(first)
            self.apply_speaker_filter()
            self._rebuild_playback_index()
        finally:
            self.table.setUpdatesEnabled(True)
        self.table.viewport().update()
        return True

    # ---- roll finder (v2.37) ----
    def _who(self,sid):
        m=self.speaker_map.get(sid,{}) or {}
        player=(m.get("player") or "").strip()
        return player or ("DM" if (m.get("role") or "")=="DM" else (sid.replace("SPEAKER_","Speaker ") if sid else "no speaker"))

    def _player_assignment(self):
        """v2.150: from the roll finder: Player Assignment, the one place for who plays whom, over the window it was asked from. True when saved."""
        show=getattr(self.parent(),"manage_people",None)
        if show is None:
            QMessageBox.information(self,"Player Assignment","Open this transcript from the main window to change who plays whom."); return False
        return bool(show(campaign_id=self.campaign_id,over=QApplication.activeWindow()))

    def _edit_line_from_roll_finder(self,edit_id):
        """v2.46: double-click "What was said" in the roll finder: rewrite that line here (one Ctrl+Z undoes it)."""
        row=self._row_for_edit_id(edit_id)
        if row<0: return False
        old=self._row_text(row)
        text,ok=QInputDialog.getMultiLineText(self,"Edit line",f"{fmt_time(float(self._row_segment(row)['start']))[:8]}  "
                                              f"{self._speaker_label(self._row_speaker(row))}\n\nCorrect the line as it was said "
                                              "({Sam} Okay! | {Alex} Yay! splits it):",old)
        if not ok or text.strip()==old.strip(): return False
        self._undo_capture(); self._set_row_text(row,text.strip())
        if ('|' in text or re.search(r'\{[^{}]+\}',text)) and self._row_edit_id(row) is not None:
            self.split_markup(only=[self._row_edit_id(row)])
        self.history.addItem("Roll finder · line edited"); self._schedule_draft_save(); self._undo_capture()
        return True

    # ---- v2.71: notable quotes ----
    def _quotes_db(self):
        db=self.name_db
        return db if (db is not None and hasattr(db,"add_quote") and self.run.get("recording_id")) else None

    def mark_quote(self):
        """Keep the selected line as a quote (Ctrl+Shift+Q), asking for a short note on what was going on. The line's
        speaker is the one shown on it; the transcript is not changed."""
        db=self._quotes_db()
        if db is None:
            self._notify("Quotes need the session's database (open the transcript from the main window)."); return
        # v2.72: several selected lines (Shift- or Ctrl-click) are kept together as one quote: a set-up and its pay-off
        rows=sorted({i.row() for i in self.table.selectionModel().selectedRows()}) or ([self.table.currentRow()] if self.table.currentRow()>=0 else [])
        if not rows:
            self._notify("Select a line first."); return
        if len(rows)>12:
            self._notify("A quote can be up to 12 lines: select fewer."); return
        try: segs=[dict(self._row_segment(r),_edit_id=self._row_edit_id(r)) for r in rows]
        except Exception as e: self._timestamp_problem(e); return
        from .quotes import combine_lines, joined
        q=combine_lines(segs,self._who)
        if q is None:
            self._notify("The selected lines have no words to quote."); return
        old=next((x for x in db.quotes(self.run["recording_id"]) if q["edit_id"] and x["edit_id"]==q["edit_id"]),None)   # v2.154: it was cut back to this line, and the note was lost
        whole=joined(old,q) if old else q; longer=whole["text"]!=q["text"]; added=bool(old) and longer and whole["text"]!=old["text"]   # v2.159: the lines of both
        shown=(f"This line is a quote already{', with more lines, which stay' if longer else ''}:\n\n" if old else "")+whole["text"][:400]
        note,ok=QInputDialog.getText(self,"Keep as a quote",f"{shown}\n\nNote: what was going on (optional)",text=old["note"] if old else "")
        if not ok: return
        db.add_quote(self.run["recording_id"],self.run.get("id",""),q["edit_id"],q["start"],q["end"],q["speaker_id"],q["speaker_name"],q["text"],note.strip())
        self._notify(("It was a quote already: its note is kept"+(" and the lines you chose are added to it" if added else "" if longer else " and its words are as the line is now") if old else "Kept as a quote" if len(rows)==1 else f"{len(rows)} lines kept as one quote")
                     +("" if q["reviewed"] else " (a speaker in it is not ticked Reviewed yet: check who said it)")+". ❝ Quotes lists them.")
        self._update_tool_counts()
        win=getattr(self,"_quotes_win",None)
        try:
            if win is not None and win.isVisible(): win.refill()
        except RuntimeError: pass

    def quotes_window(self):
        db=self._quotes_db()
        if db is None:
            self._notify("Quotes need the session's database (open the transcript from the main window)."); return None
        win=getattr(self,"_quotes_win",None)
        try:
            if win is not None and win.isVisible():
                win.refill(); win.raise_(); win.activateWindow(); return win
        except RuntimeError: pass
        from .quotes_window import QuotesDialog
        def lines():
            try: return self._read_rows()
            except Exception: return []
        dm=dm_ids(self.speaker_map)
        characters={}
        try:   # v2.73: to credit in-character quotes to the character
            rec=db.get_recording(self.run["recording_id"]) if hasattr(db,"get_recording") else None
            camp=(rec["campaign_id"] if rec is not None and "campaign_id" in rec.keys() else None)
            characters=db.player_characters(camp,self.run['recording_id']) if camp and hasattr(db,"player_characters") else {}
        except Exception:
            characters={}
        win=QuotesDialog(db,self.run["recording_id"],self.run.get("id",""),lines,self._who,names=list(self.vocabulary_terms or []),dm=dm,play=self._play_range,
                         characters=characters,
                         go_to=self._select_edit_id,session=str(self.run.get("recording_name") or ""),parent=self,
                         on_change=lambda: QTimer.singleShot(0,self._update_tool_counts))
        win.setAttribute(Qt.WA_DeleteOnClose,True)
        self._quotes_win=win; win.show()
        return win

    def _ask_answers_use(self):
        """v2.77 (N52): whether the rows you tick ✓ in this session's roll finder count as answers when the roll finder
        is scored (RUN_TESTS / roll_eval). Asked once per session."""
        return QMessageBox.question(self,"Ticked rows as answers?",
            "You ticked your first ✓ Checked row in this session.\n\nUse the rows you tick in this session as answers when the "
            "roll finder's accuracy is measured (the score after RUN_TESTS)? The more sessions, the fairer the score.\n\n"
            "Yes: they are used. No: they are kept but not used for the score.",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)==QMessageBox.Yes

    # ---- v2.77: Events and Quests windows ---------------------------------------------------------------------------
    def _selected_span(self):
        rows=sorted({i.row() for i in self.table.selectionModel().selectedRows()}) or ([self.table.currentRow()] if self.table.currentRow()>=0 else [])
        segs=[self._row_segment(r) for r in rows if 0<=r<self.table.rowCount()]
        return (min(s["start"] for s in segs),max(s["end"] for s in segs)) if segs else None

    def _name_fight(self,parent,fight):
        """v2.84: a title for a fight, asked for in the Fights tab and kept as an event of the session."""
        rid=self.run.get("recording_id")
        if self.name_db is None or not rid or not hasattr(self.name_db,"add_session_event"):
            self._notify("Naming a fight needs the session's database (open the transcript from the main window)."); return None
        old=fight.get("event")
        text,ok=QInputDialog.getText(parent,"Name this fight","Title:",text=(old or {}).get("title") or fight.get("suggest") or "")   # v2.143: the suggested name, to keep or change
        text=text.strip()
        if not ok or not text: return None
        if old and any(e["id"]==old["id"] for e in self.name_db.session_events(rid)):   # v2.84.1: deleted meanwhile: a new event
            self.name_db.update_session_event(old["id"],title=text); return dict(old,title=text)
        eid=self.name_db.add_session_event(rid,fight["start"],fight["end"],text)
        return {"id":eid,"start":fight["start"],"end":fight["end"],"title":text,"note":""}

    def events_window(self):
        db=self._quotes_db()
        if db is None or not hasattr(db,"session_events"):
            self._notify("Events need the session's database (open the transcript from the main window)."); return None
        from .events_window import EventsDialog
        rows=lambda: db.roll_log(self.run.get("id","")) if hasattr(db,"roll_log") else []
        win=EventsDialog(db,self.run["recording_id"],self._selected_span,rows,play=self._play_range,go_to_time=self.go_to_time,
                         session=str(self.run.get("recording_name") or ""),parent=self)
        win.setAttribute(Qt.WA_DeleteOnClose,True); self._events_win=win; win.show()
        return win

    def _roles_button(self):
        self.roles_btn=QPushButton("Fill roles from other sessions"); self.roles_btn.hide()   # v2.83: shown when there is something to fill
        self.roles_btn.setToolTip("Sets the role of players who are named here with the role Unknown, as they are in your other sessions. Without a DM the roll finder "
                                  "takes the DM's rolls for a player's, and What happened cannot tell the story from the talk.")
        self.roles_btn.clicked.connect(lambda _=False: self.fill_roles()); return self.roles_btn

    def _missing_roles(self):
        """{table row: role} of the speakers with a player but no role, whose role other sessions know."""
        if self.name_db is None or not hasattr(self.name_db,"roles_of_players"): return {}
        known=self.name_db.roles_of_players(self.run.get("id","")); out={}
        known.update({p["player"].casefold():p["role"] for p in self._people if p["kept"] and not p["hidden"]})   # v2.89
        for r in range(self.mapping_table.rowCount()):
            role=self.mapping_table.cellWidget(r,1); name=self.mapping_table.item(r,2)
            if role is not None and name is not None and role.currentText() in ("","Unknown") and known.get(name.text().strip().casefold()):
                out[r]=known[name.text().strip().casefold()]
        return out

    def _note_missing_roles(self):
        """v2.83: said once when the transcript opens; nothing is set by itself."""
        try: missing=self._missing_roles()
        except Exception:
            if self.logger: self.logger.debug("Missing roles not worked out",exc_info=True)
            return
        self.roles_btn.setVisible(bool(missing))
        if missing and not self._out_of_sight():
            said=", ".join(dict.fromkeys(f"{self.mapping_table.item(r,2).text().strip()}: {role}" for r,role in missing.items()))
            self._notify(f"Speaker mapping: {len(missing)} speaker(s) have a player but no role. In your other sessions they are {said}. "
                         "“Fill roles from other sessions” above the speakers (Show speakers) sets them.")

    def fill_roles(self):
        missing=self._missing_roles()
        for r,role in missing.items():
            self.mapping_table.cellWidget(r,1).setCurrentText(role); self._fill_from_people(r)
        self.roles_btn.hide()
        if missing:
            self.history.addItem(f"Roles filled from other sessions: {len(missing)}"); self._schedule_draft_save()
            self._notify(f"{len(missing)} role(s) set.")

    def _points_data(self):
        """v2.83: what the What happened window works from, read from the editor as it is now."""
        db,camp=self.name_db,self.campaign_id
        current=self._read_rows(); mapping=self._values_raw(current)[2]
        pc=db.player_characters(camp,self.run['recording_id']) if camp and hasattr(db,"player_characters") else {}
        def character(sid):
            m=mapping.get(sid) if isinstance(mapping.get(sid),dict) else {}
            if (m.get("role") or "") not in ("Player","Guest"): return ""
            return plays(m,pc) or (m.get("player") or "").strip()
        dm=dm_ids(mapping)
        name=lambda sid: "DM" if sid in dm else character(sid)
        people=sorted({f"{name(sid)} (player {m.get('player')})" for sid,m in mapping.items() if isinstance(m,dict) and m.get("player") and name(sid)})
        return {"segments":current,"who":character,"dm":dm,"people":people,"party":sorted({character(s) for s in mapping if character(s)},key=str.casefold),
                "entries":[dict(e) for e in db.campaign_dictionary_entries(camp)] if camp and hasattr(db,"campaign_dictionary_entries") else [],
                "rolls":db.roll_log(self.run.get("id","")) if hasattr(db,"roll_log") else [],
                "books":lambda: db.rules_texts(camp) if camp and hasattr(db,"rules_texts") else []}

    def points_window(self):
        """v2.83: the session as points in order (points_window). One window: opened again, it comes to the front."""
        db=self._quotes_db()
        if db is None or not hasattr(db,"session_points"):
            self._notify("What happened needs the session's database (open the transcript from the main window)."); return None
        win=getattr(self,"_points_win",None)
        if win is not None:
            win.show(); win.raise_(); win.activateWindow(); return win
        from .points_window import PointsDialog
        owner=self.parent()
        busy=lambda: bool(owner is not None and hasattr(owner,"_audio_worker_running") and owner._audio_worker_running()) or getattr(self,"_range_thread",None) is not None
        win=PointsDialog(db,self.run["recording_id"],self._points_data,play=self._play_range if self.audio_path else None,bar=self.play_bar(),
                         go_to_time=lambda t: (self.come_up(),self.go_to_time(t)),
                         session=str(self.run.get("recording_name") or ""),parent=self,busy=busy,campaign_id=self.campaign_id or "",
                         model_files=self._model_files,logs=(getattr(owner,"config",None) or {}).get("logs_dir"))
        win.lines_to.connect(self._give_lines_to)
        win.setAttribute(Qt.WA_DeleteOnClose,True); self._points_win=win
        win.finished.connect(lambda *_: (setattr(self,"_points_win",None),self._update_tool_counts())); win.show()
        return win

    def _model_files(self):
        """v2.86: the model on this PC that What happened may start for a recap."""
        from . import local_model
        return local_model.find(local_model.folder(getattr(self.parent(),"config",None)))

    def _give_lines_to(self,ids,character):
        """v2.83: the lines a point came from get the speaker who plays `character` (your choice in What happened). Reviewed
        lines stay; the changed ones are not ticked Reviewed."""
        try: data=self._points_data()
        except Exception as e: self._timestamp_problem(e); return 0
        current,who=data["segments"],data["who"]
        sids=[s for s in self._values_raw(current)[2] if who(s).casefold()==character.casefold()]
        if not sids and character=="DM": sids=sorted(data["dm"])
        if not sids: self._notify(f"Nobody in the speaker mapping plays {character}."); return 0
        self._undo_capture(); wanted=set(ids); n=kept=0
        for x in current:
            if x.get("_edit_id") not in wanted or (x.get("speaker_id") or "") in sids: continue
            if x.get("speaker_confirmed"): kept+=1; continue
            x["speaker_id"]=sids[0]; n+=1
        if n:
            self.speaker_map.update(self._values_raw(current)[2]); self.segments=current; self._speaker_ids_cache=None
            self._populate_speakers(); self._render_segments(); self._undo_capture()
            self.history.addItem(f"What happened: {n} line(s) given to {character}"); self._schedule_draft_save()
        self._notify(f"{n} line(s) given to {character}."+(f" {kept} Reviewed line(s) left as they are." if kept else "")+(" Ctrl+Z undoes it." if n else ""))
        return n

    def quests_window(self):
        db=self._quotes_db()
        camp=self.campaign_id
        if db is None or not camp or not hasattr(db,"quests"):
            self._notify("Quests need the campaign (open the transcript from the main window)."); return None
        from .events_window import QuestsDialog
        def lines():
            try: return self._read_rows()
            except Exception: return []
        win=QuestsDialog(db,camp,self.run["recording_id"],lines,self._dm_ids(),list(self.vocabulary_terms or []),
                         go_to_time=self.go_to_time,session=str(self.run.get("recording_name") or ""),parent=self)
        win.setAttribute(Qt.WA_DeleteOnClose,True); self._quests_win=win; win.show()
        return win

    def mark_roll(self):
        """v2.62: mark a roll from the editor: on the selected line, add a roll the roll finder missed, or show its roll in
        the roll finder (opened beside the editor if it is not open)."""
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QCursor
        row=self.table.currentRow()
        edit_id=self._row_edit_id(row) if row>=0 else None
        if edit_id is None:
            self._notify("Select a line first."); return
        menu=QMenu(self)
        add=menu.addAction("Add a roll at this line…")
        show=menu.addAction("Show this line in the roll finder")
        chosen=menu.exec(QCursor.pos())
        if chosen is None: return
        self.roll_finder()
        rf=getattr(self,"_roll_finder",None)
        if rf is None: return
        if hasattr(self,"_edit_version") and hasattr(rf,"_reload") and getattr(rf,"_seen_version",None)!=self._edit_version:
            try: rf._reload()
            except Exception: pass
        if chosen is add:
            # v2.63: several lines selected: in time order they fill the Asked / Roll / Damage / Result lists
            rows=sorted({i.row() for i in self.table.selectionModel().selectedRows()})
            ids=[self._row_edit_id(r) for r in rows if self._row_edit_id(r) is not None]
            rf.add_roll_at(edit_id,selected=ids if len(ids)>1 else None)
        else: rf.select_line(edit_id)

    def apply_line_changes(self,changes,speakers=None,where="Roll finder",ask=True):
        """{edit id: words}, {edit id: speaker} changed in the lines, | and {name} split as when typed here; one undo step. -> how many.
        v2.122: a method (it was inside roll_finder), used by the phone page too; ask=False: nothing is asked, ValueError instead."""
        plan,unknown=self._markup_plan(list(changes.items()),ask=ask)
        if plan is None:
            raise ValueError("No one was chosen for an initial in {…}. Nothing was changed.")
        if unknown:
            raise ValueError("These names are not a player, nickname, character or speaker in this transcript: "+", ".join(unknown)
                             +". Correct them (or add the nickname in the Speaker-to-player mapping). Nothing was changed.")
        marked={e for e,_p,_s in plan}
        self._undo_capture(); n=0; ns=0
        for edit_id,text in changes.items():
            if edit_id in marked: continue   # split below
            row=self._row_for_edit_id(edit_id)
            if row>=0 and self._row_text(row).strip()!=text.strip():
                self._set_row_text(row,text); n+=1
        for edit_id,sid in (speakers or {}).items():
            row=self._row_for_edit_id(edit_id)
            if row<0: continue
            self._ensure_row(row); combo=self._cw(row,2)
            if (combo.currentData() or "")==(sid or ""): continue
            if combo.findData(sid)<0: combo.addItem(self._speaker_label(sid) if sid else "Unassigned",sid)
            combo.setCurrentIndex(combo.findData(sid)); ns+=1   # marks the line Reviewed, as a change in the editor does
        if ns: n+=ns
        added=0
        if plan:
            added=self._apply_markup_rows(plan); self.apply_speaker_filter(); n+=len(plan)
        if n:
            nt=n-ns-len(plan)
            parts=([f"corrected {nt} line(s)"] if nt else [])+([f"changed {ns} speaker(s)"] if ns else [])
            parts+=([f"split {len(plan)} line(s) into {len(plan)+added}"] if plan else [])
            self.history.addItem(where+" · "+", ".join(parts))
            self._schedule_draft_save(); self._undo_capture()
        return n

    def session_summary(self):
        """v2.142: the Session summary without its roll finder on screen. The rolls are found as they would be there; going to a roll opens the roll finder."""
        shown=getattr(self,"_roll_finder",None)
        if shown is not None and shown.isVisible(): shown._summary(); return
        win=self._summary_alone()
        if win is not None: win.showNormal(); win.raise_(); win.activateWindow(); return
        from .notices import hushed
        try:
            with saying("Session summary: finding the rolls of this session…",self,key=f"summary|{self.run['id']}"),hushed(): finder=self.roll_finder(quiet=True)
        except Exception as e:
            if self.logger: self.logger.exception("Session summary could not be opened")
            self._notify(f"The Session summary could not be opened: {e}"); return
        if finder is None: self._notify("No checks or rolls were found in this transcript, so there are no figures yet."); return
        self._summary_finder=finder
        def in_finder(do):   # after the double-click is over: opening the roll finder closes this summary
            QTimer.singleShot(0,self,lambda: self._summary_to_finder(do))
        finder.in_finder=in_finder; finder._summary()
        finder._summary_win.finished.connect(lambda *_: self._drop_summary_finder(finder))

    def _summary_alone(self):
        """The summary that was opened by itself and is still open, or None."""
        try:
            win=getattr(getattr(self,"_summary_finder",None),"_summary_win",None)
            return win if win is not None and win.isVisible() else None
        except RuntimeError: return None   # closed

    def _drop_summary_finder(self,finder):
        if getattr(self,"_summary_finder",None) is finder: self._summary_finder=None
        finder.deleteLater()

    def _summary_to_finder(self,do):
        self.roll_finder(); finder=getattr(self,"_roll_finder",None)
        if finder is not None: do(finder)

    def roll_finder(self,quiet=False):
        """The window, or None (_roll_finder_window). v2.150: with a note while it is worked out."""
        there=getattr(self,"_roll_finder",None)
        with saying("Roll finder: finding the rolls of this session…",self,key=f"rolls|{self.run['id']}",quiet=quiet or there is not None and there.isVisible()):
            return self._roll_finder_window(quiet)

    def _roll_finder_window(self,quiet=False):
        """quiet (v2.111): the window is built and its rows saved, but it is not shown (main_window.work_out_rolls). -> the window, or None."""
        # v2.45: the roll finder stays open beside the editor; pressing the button again brings it to the front
        open_rf=getattr(self,"_roll_finder",None)
        if open_rf is not None and open_rf.isVisible():
            if quiet: open_rf._reload(); return open_rf
            open_rf.showNormal(); open_rf.raise_(); open_rf.activateWindow(); return
        """v2.37 / v2.39: rolls, pass / fail, damage; lines can be corrected from the window; results kept per version."""
        if self.name_db is None or not self.campaign_id:
            with asking(): QMessageBox.information(self,"Roll finder","Open this transcript from the main window to use the roll finder.")
            return
        from .roll_finder import find_rolls, snapshot_for, find_damage_taken
        from .spell_book import spells_from_books
        from .roll_finder_dialog import RollFinderDialog, RollContext
        from .ddb_import import character_id_from_url
        import time as _time
        opened=_time.perf_counter()
        try: self._read_rows()
        except Exception as e:
            if quiet: raise
            with asking(): self._timestamp_problem(e)
            return
        rec=self.name_db.get_recording(self.run['recording_id']) if hasattr(self.name_db,"get_recording") else None
        # v2.82: the day it was played, when you set it (the file's date can be a later copy); the level set by hand
        when=str((rec["played_on"] if "played_on" in rec.keys() else "") or rec["file_modified"] or rec["imported_at"] or "") if rec else ""
        from .session_level import levels_of, sheets_at, stale_note
        try: session_level=levels_of(self.name_db,self.campaign_id).get(self.run['recording_id'],(None,None))[0]
        except Exception: session_level=None
        entries=self.name_db.campaign_dictionary_entries(self.campaign_id)
        def ddb_id_for(character):
            key=character.casefold()
            for e in entries:
                names=[e["canonical_name"]]+[a.strip() for a in str(e["also_known_as"] or "").split(",") if a.strip()]
                if key in {n.casefold() for n in names} or key in {n.split()[0].casefold() for n in names if n}:
                    try: return character_id_from_url(e["source_url"])
                    except Exception: return None
            return None
        whole_sheets={}
        def sheet_for(character):
            did=ddb_id_for(character)
            if not did: return (None,"no D&D Beyond link for this character in Campaign names")
            every=snaps=self.name_db.character_snapshots(self.campaign_id,did)
            # prefer versions that recorded the most (party inventory from v2.50.2, weapons from v2.38, skills from v2.35)
            snaps=sheets_at(snaps,session_level)   # v2.82: a sheet of the level this session was played at, when one was kept
            snap,note=snapshot_for([x for x in snaps if "party" in x["summary"]] or [x for x in snaps if "weapons" in x["summary"]] or [x for x in snaps if "skills" in x["summary"]] or snaps,when)
            if snap and "skills" not in snap["summary"]:
                note="this snapshot was saved before skills and saves were recorded: refresh the character in Campaign names"
            elif snap and "weapons" not in snap["summary"]:
                note+="; weapons and damage not recorded yet: refresh the character in Campaign names"
            stale=stale_note(snap["summary"].get("level"),session_level) if snap else ""
            if stale: note+="; ⚠ "+stale
            summary=snap["summary"] if snap else None
            if summary and "background_feats" not in summary:   # v2.149: kept before a custom background's feat (Alert) was read
                from .ddb_character import with_background
                sheet=snap["id"] if snap.get("has_payload") else next((x["id"] for x in every if x.get("has_payload")),None)
                if sheet not in whole_sheets:
                    whole_sheets[sheet]=self.name_db.character_payload(sheet) if sheet and hasattr(self.name_db,"character_payload") else None
                summary=with_background(summary,whole_sheets[sheet],own=sheet==snap["id"])
            return (summary,note)
        def role(sid):
            return ((self.speaker_map.get(sid,{}) or {}).get("role") or "").strip()
        def character_of(sid):
            return plays(self.speaker_map.get(sid,{}) or {},self.name_db.player_characters(self.campaign_id,self.run['recording_id']))
        def lookup(sid):
            if role(sid)=="DM": return ("",None,"DM")
            character=character_of(sid)
            if not character: return ("",None,"")
            summary,note=sheet_for(character)
            return (character,summary,note)
        def people():
            # v2.43: only the people in THIS session's speaker map (any role but DM: a guest or someone in the
            # background can roll for someone too), shown as their character when one is set. It used to list
            # everyone ever saved under Player Assignment, so every saved player appeared in every session.
            pc=self.name_db.player_characters(self.campaign_id,self.run['recording_id'])
            names=[]
            for k,m in self.speaker_map.items():
                if not str(k).startswith("_") and isinstance(m,dict) and (m.get("player") or "").strip() and (m.get("role") or "")!="DM":
                    p=m["player"].strip()
                    names.append(pc.get(p) or (m.get("character") or "").strip() or p)
            return sorted(dict.fromkeys(names),key=str.casefold)
        def spoken_names():
            # v2.40: names said at the table -> the person a roll is credited to (character if set, else player)
            pc=self.name_db.player_characters(self.campaign_id,self.run['recording_id']); out={}
            for k,m in self.speaker_map.items():
                if str(k).startswith("_") or not isinstance(m,dict) or (m.get("role") or "")=="DM": continue
                p=(m.get("player") or "").strip()
                if not p: continue
                person=pc.get(p) or (m.get("character") or "").strip() or p
                for n in [p]+[x.strip() for x in str(m.get("player_nicknames") or "").split(",")]:
                    if n: out[n]=person
            for p,c in pc.items():
                if p: out.setdefault(p,c or p)
                if c:
                    out[c]=c; out.setdefault(c.split()[0],c)
            return out
        for_phone=quiet and getattr(self,"from_phone",False)
        dm_set=dm_ids(self.speaker_map)
        first_data=[]   # v2.41: the rolls found for the "none found?" check are reused when the window opens
        found={}   # v2.124: for the phone page: the rolls are only looked for again when the lines or the people changed (0.8 s for every roll saved)
        def data():
            if first_data: return first_data.pop()
            now=(getattr(self,"_edit_version",0),self._rows_version,json.dumps(self.speaker_map,sort_keys=True,default=str),sorted(self.name_db.player_characters(self.campaign_id,self.run['recording_id']).items()))
            if for_phone and found.get("as")==now: return dict(found["data"])
            d=find_all()
            if for_phone: found.update({"as":now,"data":d})
            return dict(d)
        def find_all():
            rows=self._read_rows()
            events=find_rolls(rows,people=spoken_names(),dm=dm_set)
            pc=self.name_db.player_characters(self.campaign_id,self.run['recording_id'])
            names=[c for c in pc.values() if c]+list(pc)
            taken=find_damage_taken(rows,names)
            for t in taken:
                guess=pc.get(t["target"]) or t["target"]   # a player's name said -> their character
                if not guess:   # "you take…": whoever rolled last (not the DM) in the minute before
                    before=[r for e in events for r in e["results"] if r["start"]<=t["start"] and t["start"]-r["start"]<=90 and role(r["speaker"])!="DM"]
                    if before: guess=character_of(before[-1]["speaker"]) or self._who(before[-1]["speaker"])
                t["target_guess"]=guess
            return {"events":events,"segments":rows,"taken":taken}
        apply_texts=self.apply_line_changes
        def go_to(edit_id):
            row=self._row_for_edit_id(edit_id)
            if row<0: return
            self._go_to_row(row,focus=True)
            self.come_up()   # v2.54: Go to line brings the editor to the front (it stayed behind the roll finder)
        def follow(edit_id):   # v2.84 (#35): the line selected here, with the roll finder still in front
            row=self._row_for_edit_id(edit_id)
            if row<0 or row==self.table.currentRow(): return
            self._moved_by_rolls=True
            try: self._go_to_row(row)
            finally: self._moved_by_rolls=False
        def speed(step):
            self._nudge_speed(step); return self._speed()
        def stat_blocks(names):   # v2.84 (N131): from the campaign's books that are not set to Off
            from .stat_blocks import find_blocks
            books=[s for s in self.name_db.reference_source_list(self.campaign_id) if (s.get("use_level") or "")!="off"]
            return find_blocks(((str(s["source_name"]).rsplit(".",1)[0].replace("_",":"),self.name_db.reference_content(s["id"])) for s in books),names)
        def creature_names():   # v2.133: this campaign's adventure and the newest monster book, for the enemies named in the initiative order
            from .stat_blocks import creature_names as names_in
            from .rules_edition import is_campaign_book
            books=[s for s in self.name_db.reference_source_list(self.campaign_id) if (s.get("use_level") or "")!="off"]
            name=(self.name_db.get_campaign(self.campaign_id) or {"name":""})["name"]
            own=[s for s in books if is_campaign_book(s["source_name"],name)]; monsters=[s for s in books if "monster manual" in str(s["source_name"]).casefold()]
            return names_in([(s["source_name"],self.name_db.reference_content(s["id"])) for s in own+sorted(monsters,key=lambda s: "2014" in str(s["source_name"]))[:1]])
        known_creatures={}
        books_read=[-1e9,[]]
        def creature(name):   # v2.132: its DEX and what it resists, from the same books; each looked up once
            from .stat_blocks import creature as look_up
            key=" ".join(str(name or "").split()).casefold()
            if key and key not in known_creatures:
                if time.monotonic()-books_read[0]>30:   # v2.148: read once for many names (0.3 s each time)
                    books_read[:]=[time.monotonic(),[(str(s["source_name"]).rsplit(".",1)[0].replace("_",":"),self.name_db.reference_content(s["id"])) for s in self.name_db.reference_source_list(self.campaign_id) if (s.get("use_level") or "")!="off"]]
                known_creatures[key]=look_up(books_read[1],name)
            return known_creatures.get(key)
        run_id=self.run["id"]
        def targets():   # v2.53: Target / by: the campaign's NPCs, creatures and groups (not spells, items or places)
            keep=("npc","monster","creature","group","character / campaign name")
            out=[]
            for e in entries:
                cat=str(e["category"] or "").casefold()
                if e["canonical_name"] and any(k in cat for k in keep):
                    out.append(e["canonical_name"])
                    out+=[a.strip() for a in str(e["also_known_as"] or "").split(",") if a.strip()]
            return out
        def save_answers(answers):
            # v2.54: rows ticked Checked in the roll finder, as answers for measuring it (local, never uploaded)
            if not self.database_path: return
            path=Path(self.database_path).parent/"roll_answers"/"checked"/f"{run_id}.json"
            if not (answers.get("rolls") or answers.get("not_rolls")) and not path.exists(): return
            if getattr(self,"from_phone",False) and not path.exists(): return   # v2.122: it would ask a question here with nobody at the PC; asked at the next tick here
            try: answers["name"]=Path(str(rec["original_path"])).stem if rec else ""
            except Exception: answers["name"]=""
            # v2.77 (N52): asked once per session, at the first tick: are this session's ticked rows answers for the score?
            # (files from before v2.77 have no answer and are used, as they were)
            try: answers["use"]=json.loads(path.read_text(encoding="utf-8")).get("use",True) if path.exists() else self._ask_answers_use()
            except Exception: answers["use"]=True
            path.parent.mkdir(parents=True,exist_ok=True)
            tmp=path.with_suffix(".tmp")
            tmp.write_text(json.dumps(answers,ensure_ascii=False,indent=1),encoding="utf-8"); tmp.replace(path)
        from .config import APP_VERSION
        from .roll_refresh import UNSEEN_KEY
        unseen=UNSEEN_KEY.format(run_id)
        def save_log(rows): self.name_db.save_roll_log(run_id,rows,version=APP_VERSION)
        def last_log():   # v2.111: the rows as you last saw them, also when they were worked out again since, without this window
            kept=self.name_db.meta_get(unseen) if hasattr(self.name_db,"meta_get") else None
            if quiet: return self.name_db.roll_log(run_id)
            if kept:
                self.name_db.meta_set(unseen,"")
                try: return json.loads(kept)
                except ValueError: pass
            return self.name_db.roll_log(run_id)
        def second_reading():   # v2.121: a list of this session's rolls made from the words, when there is one
            if not self.database_path: return None
            path=Path(self.database_path).parent/"roll_answers"/"second_reading"/f"{run_id}.json"
            try: return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
            except (OSError,ValueError): return None
        if quiet: save_answers=None   # it may ask a question; the answers file is written when you open the window
        ctx=RollContext(data=data,session_level=session_level,who=self._who,save_answers=save_answers,role=role,lookup=lookup,sheet_for=sheet_for,people=people,targets=targets,
                        speakers=lambda: [(sid,self._who(sid)) for sid in self._speaker_ids()],
                        spells=lambda: spells_from_books(self.name_db.reference_texts(self.campaign_id)) if hasattr(self.name_db,"reference_texts") else {},
                        overrides=lambda: self.name_db.roll_overrides(run_id),
                        set_override=lambda key,field,value: self.name_db.set_roll_override(run_id,key,field,value),
                        put_back=lambda key,field,value,when: self.name_db.set_roll_override(run_id,key,field,value,when=when),   # v2.84
                        together=getattr(self.name_db,"one_save",None),   # v2.84.1: many choices saved in one go
                        copy_override=(lambda old,new,field: self.name_db.copy_roll_override(run_id,old,new,field)) if hasattr(self.name_db,"copy_roll_override") else None,
                        override_times=lambda: self.name_db.roll_override_times(run_id) if hasattr(self.name_db,"roll_override_times") else {},
                        edit_line=self._edit_line_from_roll_finder,
                        editor_line=lambda: self._row_edit_id(self.table.currentRow()) if self.table.currentRow()>=0 else None,
                        roll_types=lambda: self.name_db.roll_types(self.campaign_id) if hasattr(self.name_db,"roll_types") else [],
                        set_roll_types=lambda names: self.name_db.set_roll_types(self.campaign_id,names) if hasattr(self.name_db,"set_roll_types") else None,
                        save_log=save_log,
                        logs_info=(lambda: self.name_db.roll_log_info(self.campaign_id)) if hasattr(self.name_db,"roll_log_info") else None,   # v2.111
                        work_out=getattr(self.parent(),"work_out_rolls",None),
                        save_progress=lambda pct,done,rows: self._save_roll_progress(run_id,pct,done,rows),
                        campaign_logs=lambda: self.name_db.campaign_roll_logs(self.campaign_id),
                        for_phone=for_phone,apply_texts=apply_texts,play=self._play_range,pause=self._pause_or_resume_clip,go_to=go_to,bar=self.play_bar,
                        row_map=lambda: {self._row_edit_id(r):r for r in range(self.table.rowCount())},
                        follow=follow,speed=speed,play_again=lambda a,b: self._play_range(a,b,again=True),
                        play_on=self._play_on_to,position=lambda: self.player.position()/1000,second_reading=second_reading,   # v2.121
                        last_log=last_log if hasattr(self.name_db,"roll_log") else None,
                        stat_blocks=stat_blocks if hasattr(self.name_db,"reference_source_list") else None,creature=creature if hasattr(self.name_db,"reference_source_list") else None,creature_names=creature_names if hasattr(self.name_db,"reference_source_list") else None,
                        version=lambda: getattr(self,"_edit_version",0),
                        edit_players=self._player_assignment,
                        listen_numbers=self.listen_for_numbers,heard_numbers=self._heard_numbers,   # v2.82 (C1)
                        ddb_rolls=self._ddb_rolls,ddb_who=self._ddb_who,fetch_ddb=self._fetch_ddb_log,session_day=self._session_day,   # v2.88, v2.93
                        events=lambda: self.name_db.session_events(self.run["recording_id"]) if hasattr(self.name_db,"session_events") and self.run.get("recording_id") else [],   # v2.84: named fights
                        name_fight=self._name_fight,
                        points=lambda: self.name_db.session_points(self.run["recording_id"]) if hasattr(self.name_db,"session_points") and self.run.get("recording_id") else [],
                        open_session=getattr(self.parent(),"open_transcript_at",None),run_id=run_id,
                        session_name=Path(str(self.run.get("recording_name") or "")).stem)
        d=data()
        if not d["events"]:
            if quiet: save_log([]); return None
            self._notify("No checks or rolls were found in this transcript."); return
        first_data.append(d)
        alone=None if quiet else self._summary_alone()
        if alone is not None: alone.close()   # v2.142: one window at a time saves the figures
        if quiet and hasattr(self.name_db,"meta_get") and not self.name_db.meta_get(unseen):
            before=self.name_db.roll_log(run_id)
            if before: self.name_db.meta_set(unseen,json.dumps(before,ensure_ascii=False))
        dlg=RollFinderDialog(ctx,fmt_time,self)
        if quiet: return dlg   # its rows are saved; it was never shown, and what you had open last stays as it was
        dlg.open_on_last_row()   # v2.65: on the row you were on when you closed it last
        if self.logger: self.logger.info("Roll finder | run=%s | rolls=%s | opened in %d ms",run_id,len(d["events"]),(_time.perf_counter()-opened)*1000)
        # v2.45: not modal, so the editor can be used at the same time (it was blocked while the roll finder was open)
        self._roll_finder=dlg
        dlg.finished.connect(lambda *_: (setattr(self,"_roll_finder",None),setattr(self,"_again",None)))
        dlg.setModal(False); dlg.show()

    def _select_edit_id(self,edit_id):
        for r in range(self.table.rowCount()):
            if self._row_edit_id(r)==edit_id:
                self.table.selectRow(r); self._cw(r,3).setFocus(); return

    def merge_previous(self):
        self._merge_row(self._selected_row())

    def _merge_row(self,row,ask=True):
        if row<=0: return
        try:
            a=self._row_segment(row-1); b=self._row_segment(row)
            if a['start']<0 or a['end']<a['start'] or b['start']<0 or b['end']<b['start']:
                raise ValueError("One of the selected segments has an invalid timestamp.")
        except Exception as e: self._timestamp_problem(e); return
        if ask and a['speaker_id']!=b['speaker_id'] and QMessageBox.question(self,"Different speakers","These segments have different speakers. Merge and keep the previous segment's speaker?",QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes: return
        merged_text=(a['text']+" "+b['text']).strip(); merged_end=max(a['end'],b['end'])
        self._undo_capture(); before=hash(tuple(self._undo_key or ())); was=self._lines_now()
        self._cw(row-1,1).setText(fmt_time(merged_end))
        self._cw(row-1,3).setPlainText(merged_text)
        self._unregister_speaker_combo(self._cw(row, 2))
        self.table.removeRow(row)
        self._reindex_text_editors(row)
        old_ids={a['_edit_id'],b['_edit_id']}
        merged={**a,'text':merged_text,'end':merged_end,'words':[]}
        self.segments=[x for x in self.segments if x.get('_edit_id') not in old_ids]+[merged]
        self._rebuild_playback_index()
        self.table.selectRow(row-1); self._cw(row-1,3).setFocus()
        self.history.addItem("Merged segment with previous")
        self._schedule_draft_save(); self._undo_capture()   # v2.156: the step is taken at once, and its lines are the ones read back here
        self._came_out("Lines merged",was and came_out.merged(was,a['_edit_id'],b['_edit_id'],merged_text,merged_end))
        if not hasattr(self.name_db,"roll_overrides"): return
        from .choice_steps import choices_after_merge, pointers_after_merge   # v2.155: its choices in the roll finder come along, when it is sure which roll they are of
        mine=self.name_db.roll_overrides(self.run["id"]); placed=choices_after_merge(mine,b['_edit_id'],a['_edit_id'],b['text'],a['text'],merged_text)
        moved=[*(placed or ()),*pointers_after_merge(mine,b['_edit_id'],a['_edit_id'])]   # v2.159: a Result line and the like always come along
        if placed is None: self._notify("The second line had choices of yours in the roll finder: look at that roll again, they stay with the line that is gone (Ctrl+Z brings it back).")
        if moved:
            self._put_choices(moved)
            now=self.name_db.roll_overrides(self.run["id"])
            came_out.choices("Roll choices of a merged line",{**{(k,f):"" for k,to,f,_w,_n in moved if k!=to},**{(to,f):new for _k,to,f,_w,new in moved}},now)
            self.__dict__.setdefault("_choice_steps",{})[before,hash(tuple(self._undo_key or ()))]=moved
            if placed is not None: self._notify("Merged. What you had set on the roll of the second line came along.")

    def _put_choices(self,changes,back=False):
        """v2.155: roll choices that go with a line to another one and back: [(key, new key, field, value, new value)]. A choice changed since goes along as it is now."""
        now=self.name_db.roll_overrides(self.run["id"])
        with self.name_db.one_save():
            for key,to,field,was,new in changes:
                if back: key,to,was,new=to,key,new,was
                value=now.get((key,field)); same=str(value or "")==str(was or "")
                if not value or (now.get((to,field)) if to!=key else not same): continue
                if to!=key: self.name_db.set_roll_override(self.run["id"],key,field,"")
                self.name_db.set_roll_override(self.run["id"],to,field,new if same else value)

    def remove_selected(self):
        row=self._selected_row()
        if row<0:return
        if QMessageBox.question(self,"Remove segment","Remove this segment from the edited transcript? The original Whisper transcript remains available.",QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes:return
        self._remove_row(row)

    def _remove_row(self,row):
        # Identify the segment by the edit id stored on its row. _read_rows() is sorted by
        # time, so indexing it with the table row could delete a different segment.
        target_id=self._row_edit_id(row)
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        self.segments=[s for s in current if s['_edit_id']!=target_id]
        self._unregister_speaker_combo(self._cw(row, 2))
        self.table.removeRow(row)
        self._reindex_text_editors(row)
        self._highlighted_playback_row=-1
        self._rebuild_playback_index()
        if self.table.rowCount(): self.table.selectRow(min(row,self.table.rowCount()-1))
        self.history.addItem("Removed segment")
        self._schedule_draft_save(); self._came_out("Line removed",[s for s in current if s['_edit_id']!=target_id])

    def merge_speakers(self):
        ids=self._speaker_ids()
        if len(ids)<2:
            self._notify("At least two identified speakers are required."); return
        labels=[self._speaker_label(sid) for sid in ids]
        source_label,ok=QInputDialog.getItem(self,"Merge speakers","Speaker to merge FROM (all its segments will be reassigned):",labels,1,False)
        if not ok:return
        source=ids[labels.index(source_label)]
        target_labels=[self._speaker_label(sid) for sid in ids if sid!=source]
        target_label,ok=QInputDialog.getItem(self,"Merge speakers","Speaker to KEEP:",target_labels,0,False)
        if not ok:return
        target=ids[[self._speaker_label(sid) for sid in ids if sid!=source].index(target_label)]
        try: current=self._read_rows()
        except Exception as exc: QMessageBox.warning(self,"Cannot merge speakers",str(exc)); return
        affected=sum(1 for seg in current if seg.get("speaker_id")==source)
        if not affected:
            self._notify(f"No transcript segments are currently assigned to {source}."); return
        source_map=copy.deepcopy(self.speaker_map.get(source,{})); target_map=copy.deepcopy(self.speaker_map.get(target,{}))
        if source_map and target_map and source_map!=target_map:
            choice=QMessageBox.question(self,"Speaker mappings differ",f"{source} and {target} have different player mappings. Keep the mapping for {target}?\n\nThe source mapping will be retained in the merge backup.",QMessageBox.Yes|QMessageBox.No|QMessageBox.Cancel,QMessageBox.Yes)
            if choice==QMessageBox.Cancel:return
            if choice==QMessageBox.No: target_map=source_map
        elif source_map and not target_map: target_map=source_map
        answer=QMessageBox.question(self,"Confirm speaker merge",f"Reassign {affected} segment(s) from {source} to {target}?\n\nText, timestamps, Reviewed flags and voice-sample flags will be preserved. A backup will be kept for undo.",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if answer!=QMessageBox.Yes:return
        self._undo_capture(); who=self._speakers_before([source,target])
        self._speaker_merge_undo={"lines":{x["_edit_id"] for x in current if x.get("speaker_id")==source},"parts":set(),"source":source,"target":target,
                                  "source_map":copy.deepcopy(self.speaker_map.get(source)),"target_map":copy.deepcopy(self.speaker_map.get(target)),"merged_map":copy.deepcopy(target_map)}
        try:
            self.backup_dir.mkdir(parents=True,exist_ok=True)
            backup_path=self.backup_dir/f"speaker_merge_{self.run['id']}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.json"
            backup_path.write_text(json.dumps({"run_id":self.run["id"],"source":source,"target":target,"segments":current,"speaker_map":self.speaker_map},ensure_ascii=False,indent=2),encoding="utf-8")
        except Exception as exc:
            QMessageBox.warning(self,"Merge backup unavailable",f"Could not write the merge backup. The in-editor undo will still be available.\n\n{exc}")
        for seg in current:
            if seg.get("speaker_id")==source: seg["speaker_id"]=target
        self.segments=current
        self.speaker_map.pop(source,None)
        if target_map:self.speaker_map[target]=target_map
        self._populate_speakers(); self._render_segments(); self._undo_capture(); self._speakers_after(who); self._schedule_draft_save()
        self.history.addItem(f"Merged {source} into {target} · {affected} segment(s)")
        QMessageBox.information(self,"Speakers merged",f"{affected} segment(s) reassigned to {target}. Use Undo speaker merge to reverse this operation before closing the editor.")

    def _split_since_merge(self,edit_id,new_ids):
        """The parts of a merged line go back to its speaker too when the merge is undone."""
        merge=self._speaker_merge_undo
        if merge and edit_id in merge["lines"]: merge["lines"].update(new_ids); merge["parts"].update(new_ids)

    def undo_speaker_merge(self):
        if not self._speaker_merge_undo:
            self._notify("There is no speaker merge to undo in this editing session."); return
        snapshot=self._speaker_merge_undo; source,target=snapshot["source"],snapshot["target"]
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        if not any(x.get("_edit_id") in snapshot["lines"] and x.get("speaker_id")==target for x in current):
            self._speaker_merge_undo=None; self._notify("That merge is undone already: none of its lines has that speaker any more."); return
        self._speakers_typed()
        if self._who_is(self.speaker_map.get(source)) not in (None,self._who_is(snapshot["source_map"])): source=self._free_speaker_id()   # somebody else has that number now
        # v2.153: only the merge is taken back; it put every line back to that moment, with all you had corrected since
        self._undo_capture(); who=self._speakers_before([source,target]); back=0
        for x in current:
            if x.get("_edit_id") in snapshot["lines"] and x.get("speaker_id")==target: x["speaker_id"]=source; back+=1
        there={x.get("_edit_id") for x in current}; left=len([i for i in snapshot["lines"] if i in there or i not in snapshot["parts"]])-back
        self.segments=current
        if snapshot["source_map"] is not None: self.speaker_map[source]=copy.deepcopy(snapshot["source_map"])
        same=lambda m: {f:str((m or {}).get(f) or "") for f in ("role","player","character","player_nicknames")}
        if snapshot["target_map"] is not None and same(self.speaker_map.get(target))==same(snapshot["merged_map"]): self.speaker_map[target]=copy.deepcopy(snapshot["target_map"])
        self._speaker_merge_undo=None
        self._populate_speakers(); self._render_segments(); self._undo_capture(); self._speakers_after(who); self._schedule_draft_save()
        self._notify(f"{back} line(s) have their speaker back. What you changed since the merge stays"+(f"; {left} line(s) you gave another speaker or removed since are left as they are." if left else "."))
        self.history.addItem(f"Undid merge of {snapshot['source']} into {snapshot['target']}")

    def rewind_one_second(self):
        # Position is read before anything else; a stale pending seek (older than
        # one second, e.g. the media backend never reported it) is ignored.
        try: current=int(self.player.position() or 0)
        except (TypeError,ValueError): current=0
        pending=self._requested_seek_ms if (self._requested_seek_ms is not None and time.monotonic()-self._seek_requested_at<1.0) else None
        base=int(pending) if pending is not None else current
        target=max(0,base-1000)
        self._requested_seek_ms=target; self._seek_requested_at=time.monotonic()
        self.player.setPosition(target)
        self.playback_label.setText(f"Seeking to {fmt_time(target/1000)}")

    def change_many(self,ids,speaker=None,reviewed=None,where="Phone"):
        """v2.148: a speaker and / or the Reviewed tick for several lines, as one undo step. speaker None: as it is; "": nobody (never Reviewed).
        A line without a speaker is not ticked. -> how many lines changed. Only for lines you chose yourself."""
        current=self._read_rows(); self._undo_capture(); n=0; ids=set(ids)
        for x in current:
            if x.get("_edit_id") not in ids: continue
            sid=(x.get("speaker_id") or "") if speaker is None else speaker
            tick=bool(sid) and (bool(x.get("speaker_confirmed")) if reviewed is None else bool(reviewed))
            if sid==(x.get("speaker_id") or "") and tick==bool(x.get("speaker_confirmed")): continue
            x["speaker_id"]=sid; x["speaker_confirmed"]=tick; n+=1
        if n:
            self.segments=current; self._speaker_ids_cache=None
            self._populate_speakers(); self._render_segments(); self._undo_capture()
            self.history.addItem(f"{where} · {n} line(s): "+", ".join(([f"speaker {self._speaker_label(speaker) if speaker else 'nobody'}"] if speaker is not None else [])+([] if reviewed is None else ["Reviewed" if reviewed else "not Reviewed"])))
            self._schedule_draft_save()
        return n

    def set_speaker_person(self,sid,values):
        """v2.148: who a speaker is, filled in as in the mapping under the lines. values: role, player, player_nicknames, character, only what was typed;
        the rest comes along from the campaign's people. sid "": a new speaker. -> its id."""
        if not sid:
            self.segments=self._read_rows(); self._speaker_ids_cache=None
            sid=self._free_speaker_id(); self.speaker_map[sid]={"role":"Unknown","player":"","character":"","include_in_notes":False}
            self._populate_speakers(); self._render_segments(); self.history.addItem(f"Added {sid}")
        t=self.mapping_table; row=next(r for r in range(t.rowCount()) if t.item(r,0).text()==sid)
        if "player" in values: t.item(row,2).setText(values["player"])   # first: the people list fills the others
        if "role" in values:
            t.cellWidget(row,1).setCurrentText(values["role"]); t.cellWidget(row,5).setChecked(values["role"] in ("Player","DM"))
        for col,field in ((3,"player_nicknames"),(4,"character")):
            if field in values: t.item(row,col).setText(values[field])
        self._schedule_mapping_refresh(sid,role_changed=True); self._mapping_refresh_timer.stop(); self._flush_mapping_refresh()
        self._schedule_draft_save(); return sid

    def add_speaker(self):
        try: self.segments=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        self._speaker_ids_cache=None; sid=self._free_speaker_id(); self.speaker_map[sid]={"role":"Unknown","player":"","character":"","include_in_notes":False}
        self._populate_speakers(); self._render_segments(); self.history.addItem(f"Added {sid}")
        if self._people:   # v2.89
            self.panel_btn.setChecked(True); row=self._speaker_ids().index(sid); self.mapping_table.scrollToItem(self.mapping_table.item(row,0))
            QTimer.singleShot(0,self,lambda: self.mapping_table.editItem(self.mapping_table.item(row,2)) if row<self.mapping_table.rowCount() else None)
        self._schedule_draft_save()

    def reset_speaker_assignments(self):
        ticks = sum(1 for r in range(self.table.rowCount()) if self._row_reviewed(r))
        if QMessageBox.question(self, "Reset speaker assignments", (f"This also takes off all {ticks:,} Reviewed tick(s).\n\n" if ticks else "") + "Back up the current speaker assignments and mapping, then clear all automatic speaker labels and mappings for this transcript? Transcript text and timestamps will be preserved.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            current_segments = self._read_rows()
            self._undo_capture(); who = self._speakers_before([k for k in self.speaker_map if not str(k).startswith("_")])
            backup = {"run_id": self.run["id"], "created_at": datetime.datetime.now().astimezone().isoformat(), "segments": current_segments, "speaker_map": self.speaker_map}
            path = self.backup_dir / f"speaker_assignments_{self.run['id']}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            path.write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")
            for segment in current_segments:
                segment["speaker_id"] = ""
                segment["speaker_confirmed"] = False
                segment["confirmed_voice_sample"] = False
            self.segments = current_segments
            self.speaker_map = {}
            self._populate_speakers(); self._render_segments(); self._undo_capture(); self._speakers_after(who)
            self.history.addItem(f"Speaker assignments reset · backup: {path.name}")
            self._schedule_draft_save()
            QMessageBox.information(self, "Speaker assignments reset", f"Assignments cleared. Backup saved to:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Could not reset speakers", str(exc))

    def restore_raw_transcript(self):
        if QMessageBox.question(self,"Restore original transcription","Replace the current transcript with original Whisper output? This will be recorded in edit history when saved.",QMessageBox.Yes|QMessageBox.No)!=QMessageBox.Yes:return
        self.segments=[]
        for s in self.raw_segments:
            item=copy.deepcopy(s); item['_edit_id']=str(uuid.uuid4()); item['confirmed_voice_sample']=False; self.segments.append(item)
        self._speaker_ids_cache=None
        self._populate_speakers(); self._render_segments(); self.history.addItem("Restored raw Whisper transcript")
        self._schedule_draft_save()

    def play_selected_segment(self):
        self._filtered_playback_queue=[]
        self._end_capture_row=None; self.set_end_btn.setText("▶ Play start / set end")
        row=self._selected_row()
        if row<0:return
        try: seg=self._row_segment(row)
        except Exception as e: QMessageBox.warning(self,"Invalid timestamp",str(e)); return
        self._ear_forget(); a,b=self._sentence_span(row,seg)
        self.segment_stop_ms=int(b*1000); self.player.setPosition(int(a*1000)); self.player.play()

    # ---- v2.137: a line is played to the end of its sentence, and Tidy times (line_times) ----
    def _sentence_switched(self,on):
        from .activity_log import result
        if self.name_db is not None and hasattr(self.name_db,"meta_set"): self.name_db.meta_set("editor/whole_sentence","1" if on else "0")
        result("Whole sentence","on" if on else "off")

    def _sentence_span(self,row,seg):
        """(from, to) to play for this line. The review keys stay on it while the sound runs on into the next (_ear_moved)."""
        a,b=float(seg["start"]),float(seg["end"])
        if not self.sentence_box.isChecked() or b<=a: return a,b
        from . import line_times as lt
        near=[]
        for r in range(max(0,row-6),min(self.table.rowCount(),row+7)):
            try: near.append((r,seg if r==row else self._row_segment(r)))
            except Exception: pass   # a time half typed
        at=next(n for n,(r,_s) in enumerate(near) if r==row)
        a,b=lt.play_span([x for _r,x in near],at,self._sound_near())
        self._sentence=(seg["_edit_id"],int(a*1000)-300,int(b*1000)+400)
        return a,b

    def _sound_near(self):
        """line_times' way to the sound: the prepared audio beside the recording, or None."""
        try: wav=self._processed_wav()
        except Exception: return None
        if not wav.is_file(): return None
        from .range_transcribe import read_clip
        return lambda a,b: read_clip(wav,a,b)

    def tidy_times(self,again=False):
        """Transcript → Tidy times…: what was found last time when some of it is left, or (again) a new listen."""
        from . import line_times as lt
        win=getattr(self,"_times_win",None)
        if win is not None and not again: win.raise_(); win.activateWindow(); return
        if self.name_db is None or not hasattr(self.name_db,"meta_get"): return
        if not again:
            try: self._times_found=json.loads(self.name_db.meta_get(f"line_times|{self.run['id']}") or "{}")
            except ValueError: self._times_found={}
            if self._times_found and self._times_rows(): self._times_window(); return
        why=self._voices_busy()
        if why:
            why=why.replace("so its voices cannot be compared","so it cannot be listened to"); QMessageBox.information(self,"Tidy times",why[0].upper()+why[1:]+"."); return
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return
        if not again and QMessageBox.question(self,"Tidy times","Whisper listens for the words of every line, to find the lines whose start or end is wrong. That takes a few minutes for a whole "
                                              "session, and you can go on working here meanwhile. Nothing is changed by it.\n\nStart?",QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)!=QMessageBox.Yes: return
        from .campaign_settings import settings_for
        from .config import load_config
        from .line_times_worker import LineTimesWorker
        cfg=settings_for(load_config(),self.name_db,self.campaign_id)
        worker=LineTimesWorker(cfg.get("recordings_dir","recordings"),self.run["recording_id"],self.audio_path,[dict(s,words=[]) for s in current],
                               cfg.get("whisper_model","large-v3"),cfg.get("whisper_device","cpu"),cfg.get("whisper_compute_type","int8"),cfg.get("whisper_language","en"))
        thread=QThread(self); worker.moveToThread(thread)
        progress=WorkBar("Tidy times",self)
        progress.canceled.connect(lambda w=worker: self._range_cancel(w)); worker.progress.connect(progress.say)
        worker.finished.connect(self._times_heard); worker.failed.connect(self._times_failed); self._range_progress=progress
        thread.started.connect(worker.run); thread.finished.connect(self._range_thread_done)
        self._range_thread,self._range_worker=thread,worker
        if self.logger: self.logger.info("Tidy times | run=%s | lines=%d",self.run["id"],len(current))
        thread.start(); progress.show()

    def _times_failed(self,message):
        self._range_stop_ui()
        if "Stopped." in str(message): self._notify("Stopped. Nothing was changed."); return
        if self.logger: self.logger.error("Tidy times failed | %s",message)
        QMessageBox.warning(self,"Tidy times",f"The recording could not be listened to: {message}\n\nNothing was changed.")

    def _times_heard(self,data):
        from .activity_log import result
        self._range_stop_ui(); self._times_found=data["found"]
        self.name_db.meta_set(f"line_times|{self.run['id']}",json.dumps(data["found"]))
        rows=self._times_rows()
        result("Tidy times",f"{len(data['found'])} lines placed",f"{len(rows)} listed",f"{sum(r['clear'] for r in rows)} clear",f"{sum(r['reviewed'] for r in rows)} Reviewed",f"{data['seconds']} s")
        if not rows: self._notify("Every line starts and ends where its words are heard."); return
        self._times_window()

    def _times_rows(self):
        from . import line_times as lt
        from .dedupe import doubled_ids
        try: current=self._read_rows()
        except Exception: return []
        events=self.name_db.transcript_edit_events(self.run["id"]) if hasattr(self.name_db,"transcript_edit_events") else []
        return lt.rows(current,self._times_found,lt.hand_times(events),self._times_kept(),self._times_turns(current),doubled_ids(current))

    def _times_turns(self,current):
        """Where Identify speakers heard someone talk, with the speakers of these lines; [] when it has not run."""
        from . import line_times as lt
        kept=getattr(self,"_times_turns_kept",None)
        if kept is None:
            turns=self.name_db.diarization_turns(self.run["id"]) if hasattr(self.name_db,"diarization_turns") else []
            if not turns and hasattr(self.name_db,"recording_turns"): turns=self.name_db.recording_turns(self.run["recording_id"]) or []
            turns=lt.as_turns(turns); names=lt.group_names(turns,current)
            kept=self._times_turns_kept=[(a,b,names.get(who,"")) for a,b,who in turns]
        return kept

    def _times_kept(self):
        try: return set(json.loads(self.name_db.meta_get(f"line_times_kept|{self.run['id']}") or "[]"))
        except ValueError: return set()

    def _times_keep(self,row):
        from .line_times import key
        self.name_db.meta_set(f"line_times_kept|{self.run['id']}",json.dumps(sorted(self._times_kept()|{key(row["start"],row["end"])})))

    def _times_window(self):
        from .line_times_window import TidyTimesWindow
        from .line_times_desk import TimesDesk
        win=getattr(self,"_times_win",None)
        if win is not None: win.refresh(first=True); win.raise_(); return
        win=TidyTimesWindow(self._times_rows,self._play_exactly,self._times_take,self._times_keep,self._times_by_hand,self._speaker_label,fmt_time,lambda: self.tidy_times(again=True),self,desk=TimesDesk(self))
        win.setAttribute(Qt.WA_DeleteOnClose); win.setModal(False); self._times_win=win
        win.finished.connect(lambda *_: setattr(self,"_times_win",None)); win.show()

    def _play_exactly(self,start,end):
        """From start to end and no further: to hear whether the times are right."""
        self._filtered_playback_queue=[]; self._end_capture_row=None; self._ear_forget(); self._again=None
        self.segment_stop_ms=int(end*1000); self.player.setPosition(int(start*1000)); self.player.play()

    def _times_by_hand(self,row):
        at=self._row_for_edit_id(row["id"])
        if at<0: return
        if self.table.isRowHidden(at): self._notify("That line is not in what Show lists now: choose All lines first."); return
        self._go_to_row(at,focus=True); self.raise_(); self.activateWindow()

    def _times_take(self,rows):
        """The new times, for lines that still have the times they were listed with. One undo step. -> how many."""
        try: current=self._read_rows()
        except Exception as e: self._timestamp_problem(e); return 0
        want={r["id"]:r for r in rows}; self._undo_capture(); n=0
        for x in current:
            r=want.get(x.get("_edit_id"))
            if r and (float(x["start"]),float(x["end"]))==(r["start"],r["end"]) and bool(x.get("speaker_confirmed"))==r["reviewed"]:
                x["start"],x["end"]=r["new_start"],r["new_end"]; n+=1
                if len(rows)==1:
                    at=self._row_for_edit_id(r["id"])
                    self._cw(at,0).setText(fmt_time(x["start"])); self._cw(at,1).setText(fmt_time(x["end"])); self._go_to_row(at)
        if not n: return 0
        if len(rows)>1:
            here=self._selected_id(); self.segments=sorted(current,key=lambda x:(float(x["start"]),float(x["end"]))); self._speaker_ids_cache=None
            self._render_segments(); at=self._row_for_edit_id(here) if here is not None else -1
            if at>=0: self._go_to_row(at)
        self.history.addItem(f"Tidy times: {n} line(s)"); self._rebuild_playback_index(); self._undo_capture(); self._schedule_draft_save()
        return n

    def play_previous_segment(self):
        row=self._key_row()   # v2.83: from the line heard, when the keys follow the sound
        if row<=0: return
        previous=row-1
        while previous>=0 and self.table.isRowHidden(previous): previous-=1
        if previous<0:return
        self.table.setCurrentCell(previous,0)
        self.play_selected_segment()

    notice_name="Editor"

    def _notify(self,text):
        """v2.47: a short note in the yellow bar at the bottom of every open window (12 seconds, or until clicked)."""
        from .notices import notify
        notify(text,self)

    def play_next_segment(self):
        """v2.46.1 (Alt+→): select the next shown segment and play it."""
        row=self._key_row(); n=self.table.rowCount()
        following=row+1
        while following<n and self.table.isRowHidden(following): following+=1
        if following>=n: return
        self._go_to_row(following)
        self.play_selected_segment()

    def toggle_play_segment(self):
        """v2.46.1 (Ctrl+Space): pause while playing; resume a segment paused part-way; otherwise play the selected segment."""
        state=self.player.playbackState()
        if state==QMediaPlayer.PlaybackState.PlayingState: self.player.pause(); return
        if state==QMediaPlayer.PlaybackState.PausedState and self.segment_stop_ms is not None: self.player.play(); return
        if (state==QMediaPlayer.PlaybackState.PausedState and self._ear_on() and not self._clip_done and self._ear.row is not None
                and self._selected_id()==self._ear_sel): self.player.play(); return   # v2.83: go on listening from where you paused
        self.play_selected_segment()

    def review_and_next(self):
        """v2.46.1 (Ctrl+Enter): tick the selected segment Reviewed and go to the next unreviewed one (one Ctrl+Z undoes the tick)."""
        row=self._selected_row()
        if row<0: return
        from .show_list import TICKED
        if self.speaker_filter.currentData() in TICKED: self.right_next(); return   # v2.106: ticked already, so it did nothing here
        self._tick_selected()
        if self._ear_on() and self._ear_playing() and not self._typing():   # v2.83: the sound goes on to the next line by itself
            self._notify(f"Line {row+1}: Reviewed"); return
        self.jump_unreviewed()

    # ---- v2.75: bookmarks, and Reviewed for a run of lines by one speaker ----
    def _bookmark_key(self):
        return f"bookmarks|{self.run.get('id','')}"

    def bookmarks(self):
        """[{"t", "text"}] kept for this transcript version (app_metadata), in time order."""
        if self.name_db is None or not hasattr(self.name_db,"meta_get"): return list(getattr(self,"_bookmarks_mem",[]))
        try: return json.loads(self.name_db.meta_get(self._bookmark_key()) or "[]")
        except Exception: return []

    def _save_bookmarks(self,marks):
        self._bookmarks_mem=list(marks)
        try:
            if self.name_db is not None and hasattr(self.name_db,"meta_set"):
                self.name_db.meta_set(self._bookmark_key(),json.dumps(marks,ensure_ascii=False))
        except Exception:
            if self.logger: self.logger.exception("Could not save the bookmarks")

    def toggle_bookmark(self):
        """Ctrl+B: bookmark the selected line, or take its bookmark off. Kept by the line's start time."""
        from .talk_time import toggle
        row=self._selected_row()
        if row<0: self._notify("Select a line first."); return
        seg=self._row_segment(row)
        marks,added=toggle(self.bookmarks(),seg.get("start",0),self._row_text(row))
        self._save_bookmarks(marks)
        self._notify(f"{'Bookmarked' if added else 'Bookmark removed'}: {fmt_time(float(seg.get('start',0)))[:8]}. {len(marks)} bookmark(s); Ctrl+Shift+B lists them.")
        if self.speaker_filter.currentData()=="marks": self.apply_speaker_filter()

    def show_bookmarks(self):
        """Ctrl+Shift+B: choose a bookmarked line to go to."""
        marks=self.bookmarks()
        if not marks: self._notify("No bookmarks yet: select a line and press Ctrl+B."); return
        names=[f"{fmt_time(float(m['t']))[:8]}  {m.get('text','')}" for m in marks]
        choice,ok=QInputDialog.getItem(self,"Bookmarks","Go to:",names,0,False)
        if ok and choice in names:
            if self.speaker_filter.currentData() not in ("all","marks"): self.speaker_filter.setCurrentIndex(self.speaker_filter.findData("all"))
            self.go_to_time(float(marks[names.index(choice)]["t"]))

    def _run_rows(self,row):
        """The selected row and the showing rows straight after it with the same speaker, up to the next showing row
        by someone else."""
        sid=self._row_speaker(row); rows=[]
        for r in range(row,self.table.rowCount()):
            if self.table.isRowHidden(r): continue
            if self._row_speaker(r)!=sid: break
            rows.append(r)
        return rows

    def review_run(self):
        """Ctrl+Shift+Enter: tick Reviewed on the selected line and the lines straight after it by the same speaker
        (a stretch you listened to in one go). Lines with no speaker are left. One Ctrl+Z undoes it."""
        row=self._selected_row()
        if row<0 or self.table.isRowHidden(row): self._notify("Select a line first."); return
        if not self._row_speaker(row): self._notify("This line has no speaker: set one first."); return
        self._undo_capture(); done=0; last=row
        for r in self._run_rows(row):
            box=self._cw(r,4); last=r
            if box is not None and not box.isChecked(): box.setChecked(True); done+=1
        self._undo_capture()
        self._notify(f"Reviewed ticked on {done} line(s) by {self._speaker_label(self._row_speaker(row))}, to {fmt_time(float(self._row_segment(last).get('start',0)))[:8]}. Ctrl+Z undoes it."
                     if done else "These lines were already Reviewed.")

    def set_line_reviewed(self,edit_id,on):
        """v2.122: Reviewed on one line, wherever it is in the list; its own undo step. -> False when the line is gone."""
        row=self._row_for_edit_id(edit_id)
        if row<0: return False
        if self._row_reviewed(row)==bool(on): return True
        self._undo_capture(); staged=self._staged_segment(row)
        if staged is not None: staged['speaker_confirmed']=bool(on)
        else: self._cw(row,4).setChecked(bool(on))
        self._schedule_draft_save(); self._undo_capture(); return True

    def _reviewed_clicked(self,box):
        """v2.83: a click on a Reviewed box. Shift+click gives the shown lines from the box clicked before to this one that
        box's tick, as one undo step; when ticking, lines without a speaker are left."""
        edit_id=box.property("edit_id"); last=getattr(self,"_reviewed_last",None); on=box.isChecked()
        self._reviewed_last=(edit_id,on)
        if not box.shift_click or last is None or last[0]==edit_id: return
        first,here=self._row_for_edit_id(last[0]),self._row_for_edit_id(edit_id)
        if first<0 or here<0 or self.table.isRowHidden(first) or self._row_reviewed(first)!=last[1]: return   # gone, filtered out or undone since: an ordinary click
        want=last[1]; self._reviewed_last=(edit_id,want)
        box.setChecked(not on); self._undo_capture()   # as it was before this click: the whole stretch is one step
        done=left=0
        self.table.setUpdatesEnabled(False)
        try:
            for r in range(min(first,here),max(first,here)+1):
                if self.table.isRowHidden(r) or self._row_reviewed(r)==want: continue
                if want and not self._row_speaker(r): left+=1; continue
                staged=self._staged_segment(r); done+=1   # a line not built yet: in its segment (building one takes 3 ms)
                if staged is not None: staged['speaker_confirmed']=want
                else: self._cw(r,4).setChecked(want)
        finally:
            self.table.setUpdatesEnabled(True)
        self._schedule_draft_save(); self._undo_capture(); self._schedule_visible_rows()
        from .activity_log import result
        result("Reviewed with Shift+click","ticked" if want else "unticked",f"lines={done}",f"no speaker={left}")
        self._notify(f"Reviewed {'ticked' if want else 'unticked'} on {done} line(s)."+(f" {left} without a speaker left as they are." if left else "")
                     +(" Ctrl+Z undoes it." if done else ""))

    def _repeated_rows(self):
        from .talk_time import repeated_lines
        segs=[]
        for r in range(self.table.rowCount()):
            try: segs.append(self._row_segment(r))
            except Exception: segs.append({"start":0,"end":0,"text":""})
        return repeated_lines(segs)

    def _numbered_speakers(self):
        """v2.51: [(n, speaker id)] for the speakers Alt+n sets: SPEAKER_00 … SPEAKER_09 that are in this transcript."""
        ids=set(self._speaker_ids())
        return [(n,f"SPEAKER_{n:02d}") for n in range(10) if f"SPEAKER_{n:02d}" in ids]

    def set_speaker_by_number(self,n):
        """v2.51 (Alt+0 … Alt+9): set the selected line to Speaker 0n and tick Reviewed; stay on the line."""
        row=self._selected_row()
        if row<0 or self.table.isRowHidden(row):
            self._notify("Select a line first."); return
        sid=f"SPEAKER_{int(n):02d}"
        if sid not in self._speaker_ids():
            self._notify(f"There is no Speaker {int(n):02d} in this transcript."); return
        self._set_speaker(sid)

    def _set_speaker(self,sid):
        """Give the selected line this speaker and tick Reviewed; one undo step."""
        row=self._selected_row()
        combo=self._cw(row,2); box=self._cw(row,4)
        if combo is None or box is None: return
        index=combo.findData(sid)
        if index<0: return
        if combo.currentIndex()!=index:
            combo.setCurrentIndex(index)   # _speaker_changed ticks Reviewed; the draft save records it (Ctrl+Z undoes)
        if not box.isChecked():
            box.setChecked(True)
        self._undo_capture()   # its own undo step, even when pressed quickly on several lines
        self._notify(f"{self._speaker_label(sid)}, Reviewed")

    def show_shortcuts(self):
        """v2.46.1 (F1): every keyboard shortcut of the editor in one small window."""
        numbered=self._numbered_speakers()
        keys=" · ".join(f"Alt+{n} = {self._speaker_label(sid)}" for n,sid in numbered) or "no Speaker 00 … 09 here"
        rows=[("Alt+0 … Alt+9",f"Set the selected line's speaker and tick Reviewed (stays on the line). Here: {keys}. "
                               "Speakers numbered 10 and above have no key."),
              ("Alt+Q / Alt+W","Voice unsure (after Match voices): give the line the likeliest / next likeliest person and tick Reviewed; in the lists of doubtful voices the next line then plays"),
              ("⌨ Keys follow the sound","When ticked (above the lines): the review keys act on the line you hear, marked ⌨, not on the line you clicked"),
              ("Ctrl+Space","Play the selected segment, or pause / resume"),("Alt+← / Alt+→","Select and play the segment before / after"),
              ("Ctrl+Enter","Tick Reviewed and go to the next unreviewed segment"),("Ctrl+J / Ctrl+Shift+J","Next / previous unreviewed segment"),
              ("Alt+J","Next line whose words are most likely wrong, or the next of the list you chose under Show: plays it, the cursor before the word Whisper was least sure of"),
              ("Alt+Enter","Tick Reviewed, then the same as Alt+J (✓ Right, next is the same for the mouse)"),
              ("Ctrl+1, 2, 3","Take another reading of the line (while 🔊 Other readings is on)"),   # v2.90
              ("Shift+> / Shift+<","Faster / slower playback, 0.25x a step (Ctrl+] / Ctrl+[ too)"),("Ctrl+F","Find / replace"),("F3 / Shift+F3","Next / previous match"),
              ("Ctrl+Z / Ctrl+Y","Undo / redo (in a line you typed in: the typing)"),("Enter in a line with |","Split that line there (Ctrl+Z undoes it)"),
              ("Ctrl+G","Go to a time (1:22:14, 82:14 or seconds)"),
              ("Ctrl+B / Ctrl+Shift+B","Bookmark the selected line (again: take it off) / list the bookmarks to go to one"),
              ("Ctrl+Shift+Enter","Tick Reviewed on the selected line and the lines after it by the same speaker, up to the next speaker"),
              ("Shift+click on Reviewed","After ticking or unticking one line: the shown lines from there to this one get the same tick"),
              ("Right-click on Said as","Choose from a list (all selected lines, when it is one of them)"),
              ("Ctrl+Shift+Q","Keep the selected line as a quote (❝ Quotes lists them)"),("Ctrl+Shift+A / R / D / T / O","With the roll finder's Add roll window open: the selected line goes to its Asked / Roll / Damage / Target / What came of it list"),("F1","This list")]
        html="<table cellspacing='0' cellpadding='4'>"+"".join(f"<tr><td><b>{k}</b></td><td>{v}</td></tr>" for k,v in rows)+"</table>"
        box=QMessageBox(self); box.setWindowTitle("Keyboard shortcuts"); box.setTextFormat(Qt.RichText); box.setText(html)
        box.setWindowModality(Qt.NonModal); box.show()

    def play_previous_same_speaker(self):
        row=self._selected_row()
        if row<=0:return
        try: current=self._row_segment(row); sid=current.get("speaker_id") or ""
        except Exception:return
        for previous in range(row-1,-1,-1):
            if self.table.isRowHidden(previous): continue
            try: candidate=self._row_segment(previous)
            except Exception: continue
            if (candidate.get("speaker_id") or "") == sid and sid:
                self.table.setCurrentCell(previous,0); self.play_selected_segment(); return

    def toggle_segment_end_capture(self):
        if self._end_capture_row is None: self._filtered_playback_queue=[]
        row=self._selected_row()
        if row<0:return
        if self._end_capture_row is None:
            try: start=parse_time(self._cw(row,0).text())
            except Exception as exc: QMessageBox.warning(self,"Invalid timestamp",str(exc)); return
            self._end_capture_row=row
            self.segment_stop_ms=None
            self.player.setPosition(int(start*1000)); self.player.play()
            self.set_end_btn.setText("⚑ Set end here")
            self.playback_label.setText("Playing selected segment from its start…")
            return
        capture_row=self._end_capture_row
        # Read the playhead first, then pause, both before any timestamp work or dialogs.
        position=self.player.position()/1000.0
        self.player.pause()
        try: start=parse_time(self._cw(capture_row,0).text())
        except Exception as exc:
            QMessageBox.warning(self,"Invalid timestamp",f"The segment's start time is not valid: {exc}"); return
        if position<=start:
            self._notify("The playhead must be after the segment start."); return
        self._cw(capture_row,1).setText(fmt_time(position))
        self.history.addItem("Set segment end from audio playhead · "+fmt_time(position))
        next_row=capture_row+1
        while next_row < self.table.rowCount() and self.table.isRowHidden(next_row): next_row+=1  # skip filtered-out rows
        if next_row < self.table.rowCount():
            try: next_start=parse_time(self._cw(next_row,0).text())
            except Exception: next_start=position
            answer=QMessageBox.question(self,"Adjust next segment start?",f"The next segment currently starts at {fmt_time(next_start)}.\n\nSet its start to the end of this segment ({fmt_time(position)})?",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
            if answer==QMessageBox.Yes:
                self._cw(next_row,0).setText(fmt_time(position))
                self.history.addItem("Moved next segment start to match previous end")
        self._rebuild_playback_index(); self._schedule_draft_save()
        self._end_capture_row=None
        self.set_end_btn.setText("▶ Play start / set end")

    def _speaker_changed(self, combo, reviewed_checkbox):
        new_sid=combo.currentData() or ""
        old_sid=combo.property("initial_speaker") or ""
        self._style_speaker_combo(combo,new_sid)
        if new_sid and new_sid != old_sid:
            reviewed_checkbox.setChecked(True)

    @_log_if_slow()
    def apply_speaker_filter(self):
        mode=self.speaker_filter.currentData(); shown=0
        self.play_shown_btn.setVisible(mode!="all")   # v2.83
        flagged=self._duplicate_sets()[0] if mode=="dupes" else set()
        if mode=="split": flagged=self._split_sets()
        if mode=="stacked":   # v2.80.3: lines lying on top of another line (a leftover original beside your corrected copy?)
            from .dedupe import stacked_ids
            flagged=stacked_ids([self._row_segment(r) for r in range(self.table.rowCount())])
        again=self._repeated_rows() if mode=="loops" else set()   # v2.75: a line said again word for word
        marks=self.bookmarks() if mode=="marks" else []
        words={x.get("_edit_id"):x.get("words") for x in self.segments} if mode=="doubt" else {}
        talk_choices,dm_ids=(self._talk_choices(),self._dm_ids()) if str(mode).startswith("talk:") else ({},set())
        voices=self._voice_found() if mode=="voice" else {}
        checks=set()
        over=None
        if mode=="over":   # v2.83 (N12)
            over=self.name_db.overlaps(self.run["recording_id"]) if hasattr(self.name_db,"overlaps") else None
            if over is None: self._notify("Where people talk over each other is not known for this recording yet: use Match voices… once. It listens for it first; you can close its window without changing a line.")
        if str(mode).startswith("check:"):   # v2.83: the words live in self.segments; the ticks are the editor's as they are now
            checks=self._check_groups()[mode[6:]]
        heard=heard_words_index(self.raw_segments) if mode=="heard" else None   # v2.51: built once, not per row
        words_ok=self._words_ok() if mode=="heard" else set()   # v2.106: the ones you called right leave this list too
        if mode=="voice_key": checks=self._voice_key_rows()   # v2.98
        if mode=="words": checks=self._words_to_check()   # v2.87
        if mode in ("readings","readings_key"):   # v2.90
            checks=self.readings.better_rows(self._words_ok()) if mode=="readings" else self.readings.key_rows(self._words_ok())
            if not checks: self._notify("No line in this list. 🔊 Other readings fills it: switch it on and let it listen to the session." if not self.readings.readings() else "No line left in this list. 🔊 Other readings adds more while it listens to the rest of the session.")
        for row in range(self.table.rowCount()):
            sid=self._row_speaker(row)
            mapping=self.speaker_map.get(sid,{})
            role=(mapping.get("role") or "Unknown")
            if mode=="all": visible=True
            elif mode=="speaker_ids": visible=bool(re.fullmatch(r"SPEAKER_\d+",sid))
            elif mode=="unassigned": visible=not sid
            elif mode=="role:Guest": visible=role=="Guest"
            elif mode=="role:Background": visible=role in {"Background","Guest"}
            elif mode=="role:Unknown": visible=role=="Unknown"
            elif mode=="dupes": visible=self._row_edit_id(row) in flagged
            elif mode=="loops": visible=row in again or looks_repetitive(self._row_text(row))
            elif mode=="marks":
                from .talk_time import is_marked
                visible=is_marked(marks,self._row_segment(row).get("start",0))
            elif mode in ("split","stacked"): visible=self._row_edit_id(row) in flagged
            elif str(mode).startswith("talk:"):   # v2.77 (N23): Said as, yours or guessed
                from .talk_kind import talk_of
                visible=talk_of(self._row_segment(row),talk_choices,dm_ids)[0]==mode[5:]
            elif mode=="doubt":   # v2.77 (N6)
                from .doubt import is_least_sure
                seg=self._row_segment(row)
                visible=not seg["speaker_confirmed"] and is_least_sure({"words":words.get(seg["_edit_id"]) or []})
            elif mode in ("words","readings","readings_key","voice_key") or str(mode).startswith("check:"):   # v2.83
                visible=self._row_edit_id(row) in checks
            elif mode=="voice":   # v2.82 (B1)
                from .line_voice import is_unsure
                visible=is_unsure(self._row_segment(row),voices)
            elif mode=="over":
                from .crosstalk import MOSTLY,share
                seg=self._row_segment(row)
                visible=not seg["speaker_confirmed"] and share(over,seg["start"],seg["end"])>MOSTLY
            elif mode=="short":
                seg=self._row_segment(row)
                visible=not seg["speaker_confirmed"] and seg["end"]-seg["start"]<SHORT_LINE_SECONDS
            elif mode=="heard":
                seg=self._row_segment(row)
                visible=seg["speaker_confirmed"] and words_as_heard(seg,heard) and seg["_edit_id"] not in words_ok
            else: visible=(sid==mode)
            self.table.setRowHidden(row,not visible); shown+=bool(visible)
        from .activity_log import once
        once("Editor filter",mode,f"shown={shown}")
        self._schedule_visible_rows()

    def play_filtered_segments(self):
        """The shown lines one after another, from the selected line to the last; v2.83: from the first shown line when none
        is selected, or no shown line is left from there on."""
        self._end_capture_row=None; self.set_end_btn.setText("▶ Play start / set end")
        shown=[]
        for row in range(self.table.rowCount()):
            if self.table.isRowHidden(row): continue
            try: seg=self._row_segment(row)
            except Exception: continue
            if seg["end"]>seg["start"]: shown.append((row,seg["_edit_id"]))
        if not shown:
            self._notify("No line is shown that can be played."); return
        at=self._selected_row()
        self._filtered_playback_queue=[e for r,e in shown if r>=at] or [e for _r,e in shown]
        from .activity_log import result
        result("Play shown",self.speaker_filter.currentData(),f"lines={len(self._filtered_playback_queue)}")
        self._play_next_filtered_segment()

    def _play_next_filtered_segment(self):
        """v2.83: by line id, read when its turn comes: a line removed or no longer shown meanwhile is skipped."""
        while self._filtered_playback_queue:
            row=self._row_for_edit_id(self._filtered_playback_queue.pop(0))
            if row<0 or self.table.isRowHidden(row): continue
            try: seg=self._row_segment(row)
            except Exception: continue
            self.segment_stop_ms=int(seg["end"]*1000)
            self.player.setPosition(int(seg["start"]*1000)); self.player.play()
            self.playback_label.setText(f"Playing shown line · row {row+1} · {len(self._filtered_playback_queue)} to go"); return

    def play_from_selected(self):
        self._filtered_playback_queue=[]
        self._end_capture_row=None; self.set_end_btn.setText("▶ Play start / set end")
        row=self._selected_row()
        if row<0:return
        try: seg=self._row_segment(row)
        except Exception as e: QMessageBox.warning(self,"Invalid timestamp",str(e)); return
        self._ear_forget(); self.segment_stop_ms=None; self.player.setPosition(int(seg['start']*1000)); self.player.play()

    def _seek_to_slider(self):
        if self._seek_dragging: return
        target=int(self.seek_slider.sliderPosition())
        self._requested_seek_ms=target; self._seek_requested_at=time.monotonic(); self.player.setPosition(target)

    @_log_if_slow()
    def _seek_released(self):
        self._seek_dragging=False
        target=int(self.seek_slider.value())
        self._requested_seek_ms=target; self._seek_requested_at=time.monotonic()
        self.player.setPosition(target)

    def set_time_from_playhead(self,col):
        row=self._selected_row()
        if row<0:
            self._notify("Select a segment first."); return
        position=self.player.position()/1000.0
        try:
            start=parse_time(self._cw(row,0).text()); end=parse_time(self._cw(row,1).text())
        except Exception as exc:
            QMessageBox.warning(self,"Invalid timestamp",str(exc)); return
        if col==0 and position>=end:
            self._notify("The playhead is after this segment's end. Move the end first."); return
        if col==1 and position<=start:
            self._notify("The playhead must be after this segment's start."); return
        self._cw(row,col).setText(fmt_time(position))
        self.history.addItem(("Set segment start" if col==0 else "Set segment end")+" from audio playhead · "+fmt_time(position))
        self._rebuild_playback_index(); self._schedule_draft_save()

    @_log_if_slow()
    def _playback_position(self,pos):
        if not self._seek_dragging:
            self.seek_slider.blockSignals(True); self.seek_slider.setValue(int(pos)); self.seek_slider.blockSignals(False)
        if self._requested_seek_ms is not None and abs(pos-self._requested_seek_ms) <= 180:
            self._requested_seek_ms=None
        if self._ear_on() and not self._audio_recovery_pending: self._ear_moved(pos)   # v2.83
        again=getattr(self,"_again",None)
        if again and self.segment_stop_ms==again[1] and pos>=again[1]: self.player.setPosition(again[0])   # v2.84
        elif self.segment_stop_ms is not None and pos>=self.segment_stop_ms:
            self._clip_done=True
            if self._filtered_playback_queue: self._ear.clip_ended(time.monotonic())
            self.player.pause(); self.segment_stop_ms=None
            if self._filtered_playback_queue:
                QTimer.singleShot(80,self._play_next_filtered_segment)
        self.seek_label.setText(f"{fmt_time(pos/1000)} / {fmt_time(self.player.duration()/1000)}")
        # While the recording reloads (audio device or Listen change) the player reports 0:00.
        # That is not a real playhead, so do not move the highlight or scroll to the first line.
        if self._audio_recovery_pending: return
        active=-1; seconds=pos/1000.0
        index=bisect.bisect_right(self._playback_starts,seconds)-1
        if index>=0:
            start,end,row=self._playback_intervals[index]
            if start<=seconds<end: active=row
        if active != self._highlighted_playback_row:
            old=self._highlighted_playback_row
            if 0<=old<self.table.rowCount():self._set_playback_row_highlight(old,False)
            self._highlighted_playback_row=active
            if active>=0 and not self.table.isRowHidden(active):
                self._set_playback_row_highlight(active,True)
                if time.monotonic()>=self._hold_scroll_until:  # just after a reload: keep the user's view
                    self._scroll_with_sound(active)

    LINES_BELOW=2   # v2.149: while it plays, this many lines stay in sight under the one being said

    def _scroll_with_sound(self,row):
        """The line being said is in sight, with the next two under it, so you can read ahead. In a window too low for that the line itself wins."""
        n=self.table.rowCount(); below=row; left=self.LINES_BELOW; r=row+1
        while left and r<n:
            if not self.table.isRowHidden(r): below=r; left-=1
            r+=1
        for r in dict.fromkeys((below,row)):
            self.table.scrollTo(self.table.model().index(r,0),QAbstractItemView.ScrollHint.EnsureVisible)

    @_log_if_slow()
    def _set_playback_row_highlight(self,row,enabled):
        # Use the vertical row header as a playhead marker. Do not restyle or
        # select the transcript editor widget: that keeps its cursor/focus intact.
        keys=self._ear_on() and row==self._key_mark   # v2.83: the review keys act on this line
        label = f"{row + 1}  ⌨" if keys else f"{row + 1}  ▶" if enabled else str(row + 1)
        marker=QTableWidgetItem(label)
        marker.setTextAlignment(Qt.AlignCenter)
        if enabled:
            marker.setBackground(QColor("#D9EAF7"))
            marker.setForeground(QColor("#005A9C"))
            marker.setToolTip("Audio playhead is in this segment")
        if keys:
            marker.setBackground(QColor("#F5A623")); marker.setForeground(QColor("#1A1A1A"))
            marker.setToolTip("The review keys act on this line (Keys follow the sound)")
        self.table.setVerticalHeaderItem(row,marker)

    # ---- volume (0-100%) and louder / levelled listening copies (v2.20.2) ----------------------
    def _speed(self): return self.speed_slider.value()*0.25

    def _speed_changed(self,*_):
        rate=self._speed(); self.speed_label.setText(f"{rate:.2f}x")
        try: self.player.setPlaybackRate(rate)
        except Exception: pass

    def _nudge_speed(self,step): self.speed_slider.setValue(self.speed_slider.value()+step)

    def _volume_changed(self,value):
        self.audio_output.setVolume(value/100.0); self.volume_label.setText(f"{value}%")

    def _listening_changed(self,index):
        if self.name_db is not None and hasattr(self.name_db,"meta_set"):   # v2.64: remembered for the next editor
            try: self.name_db.meta_set(self._listen_key(),LISTEN_OPTIONS[index][0])
            except Exception: pass
        if self._boost_process is not None:
            self._boost_process.kill(); self._boost_process=None
        audio_filter=LISTEN_OPTIONS[index][1]
        if audio_filter is None:
            self._switch_listening_source(self.audio_path); return
        try:
            target=listening_cache_path(self.audio_path,audio_filter)
            command=listening_command(self.audio_path,target,audio_filter)
        except Exception as exc:
            self.playback_label.setText(f"Could not prepare louder audio: {exc}"); self.boost_combo.setCurrentIndex(0); return
        if command is None:
            self.playback_label.setText("FFmpeg is unavailable, so louder audio cannot be prepared."); self.boost_combo.setCurrentIndex(0); return
        if target.is_file() and target.stat().st_size>44:
            self._switch_listening_source(str(target)); return
        target.parent.mkdir(parents=True,exist_ok=True)
        part=target.with_suffix(".part.wav"); command[-1]=str(part)
        self.playback_label.setText("Preparing louder audio… playback continues meanwhile")
        process=QProcess(self); self._boost_process=process; self._boost_target=(target,part)
        process.finished.connect(lambda code,status,pr=process: self._listening_ready(pr,code))
        process.start(command[0],command[1:])

    def _listening_ready(self,process,code):
        if process is not self._boost_process: return  # superseded by a newer choice
        self._boost_process=None
        target,part=self._boost_target
        if code!=0 or not part.is_file():
            self.playback_label.setText("Could not prepare louder audio (FFmpeg failed).")
            self.boost_combo.blockSignals(True); self.boost_combo.setCurrentIndex(0); self.boost_combo.blockSignals(False); return
        part.replace(target)
        self._switch_listening_source(str(target))

    def _switch_listening_source(self,path):
        """Swap the audio file without losing the play position or whether it was playing."""
        if not path or not Path(path).is_file() or path==self._play_path: return
        self._begin_audio_reload()
        self._play_path=path
        self.player.setSource(QUrl.fromLocalFile(str(Path(path).resolve())))
        self.playback_label.setText("Listening: "+self.boost_combo.currentText())
        self._finish_if_already_loaded()

    def _begin_audio_reload(self):
        """Remember where playback and the list were, then stop. Used before every source reload."""
        playing=self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState
        if playing or not self._audio_recovery_pending:   # v2.83: a second reload before the first was done (the sound device
            self._audio_recovery_resume=playing           # goes, another takes over) kept the place 0:00 and did not play on
            self._audio_recovery_position=int(self.player.position() or 0)
        self._audio_recovery_scroll=self.table.verticalScrollBar().value()
        self._audio_recovery_pending=True
        until=self.segment_stop_ms; self._audio_stopping=True   # v2.148: stopping reports the old recording as loaded: that took the place and Play for itself, and the new one stood at 0:00
        try: self.player.stop()
        finally: self._audio_stopping=False
        if self._audio_recovery_resume: self.segment_stop_ms=until   # a line that was playing still ends where it ends

    def _finish_if_already_loaded(self):
        # Qt may skip the "loaded" signal when the file was already loaded; restore anyway.
        if self._audio_recovery_pending and self.player.mediaStatus()==QMediaPlayer.MediaStatus.LoadedMedia:
            QTimer.singleShot(0,lambda: self._audio_media_status_changed(QMediaPlayer.MediaStatus.LoadedMedia))

    def _audio_error(self, error, error_string):
        self.playback_label.setText("Audio output unavailable · attempting recovery")
        self.playback_label.setToolTip(str(error_string or error))
        if self.logger: self.logger.warning("Transcript audio playback error: %s · %s",error,error_string)
        if not self._audio_recovery_attempted:
            self._audio_recovery_attempted=True
            QTimer.singleShot(350,self._recover_audio_output)

    @staticmethod
    def _default_output_id():
        try: return bytes(QMediaDevices.defaultAudioOutput().id())
        except Exception: return b""

    def _audio_devices_changed(self):
        # audioOutputsChanged also fires for unrelated devices (a USB headset being
        # plugged in elsewhere). Reload the recording only if the default output changed.
        current=self._default_output_id()
        if current==self._last_default_output: return
        self._last_default_output=current
        QTimer.singleShot(250,self._recover_audio_output)

    def _recover_audio_output(self):
        if not self._play_path or not Path(self._play_path).is_file(): return
        try:
            from .activity_log import result as log_result
            self._begin_audio_reload()
            at=fmt_time(self._audio_recovery_position/1000)[:8]
            if not self._default_output_id():   # v2.83: nothing to play on: wait for a device, and do not start by itself then
                self._audio_recovery_resume=False
                self.playback_label.setText("No sound output · check Windows sound settings")
                log_result("Sound output","none",at)
                self._notify(f"Windows has no sound output now, so playback stopped at {at}. When one is back, press Play."); return
            log_result("Sound output","changed",at,"plays on" if self._audio_recovery_resume else "was not playing")
            if self._audio_recovery_resume: self._notify(f"The sound output changed: playback goes on from {at} on the new one.")
            self.audio_output.setDevice(QMediaDevices.defaultAudioOutput())
            self.player.setSource(QUrl())  # same file again: clear first so Qt really reloads it
            self.player.setSource(QUrl.fromLocalFile(str(Path(self._play_path).resolve())))
            self.playback_label.setText("Audio output reset · reloading recording")
            self._finish_if_already_loaded()
        except Exception as exc:
            self._audio_recovery_pending=False
            self.playback_label.setText("Audio unavailable · check Windows sound output")
            if self.logger: self.logger.exception("Could not recover transcript audio output")

    def _audio_media_status_changed(self,status):
        if self._audio_stopping or not self._audio_recovery_pending or status!=QMediaPlayer.MediaStatus.LoadedMedia:
            return
        self._audio_recovery_pending=False
        self._audio_recovery_attempted=False
        try:
            # Keep the list where the user left it, even if the playhead line is elsewhere.
            self._hold_scroll_until=time.monotonic()+1.5
            if self._audio_recovery_scroll is not None:
                self.table.verticalScrollBar().setValue(self._audio_recovery_scroll); self._audio_recovery_scroll=None
            self.player.setPosition(self._audio_recovery_position)
            self.playback_label.setText(("Listening: "+self.boost_combo.currentText()+" · ready") if self._play_path!=self.audio_path else "Audio output reset · ready to play")
            if self._audio_recovery_resume: self.player.play()
        except Exception:
            if self.logger: self.logger.exception("Could not restore playback position after audio reset")

    def _playback_state(self,state):
        if state==QMediaPlayer.PlaybackState.PlayingState: self._clip_done=False; self._ear.resumed(time.monotonic())   # v2.83
        elif state==QMediaPlayer.PlaybackState.PausedState: self._ear_sel=self._selected_id()
        elif not self._audio_recovery_pending: self._ear_forget()
        if self._ear_on(): self._refresh_key_mark()
        if state==QMediaPlayer.PlaybackState.PlayingState:
            self.pause_btn.setText("Ⅱ Pause")
            if abs(self.player.playbackRate()-self._speed())>0.001: self.player.setPlaybackRate(self._speed())  # a source switch can reset it
        elif state==QMediaPlayer.PlaybackState.PausedState:
            self.pause_btn.setText("▶ Play")
        else:
            self.pause_btn.setText("▶ Play")
            self.segment_stop_ms=None

    def stop_playback(self): self.segment_stop_ms=None; self._filtered_playback_queue=[]; self._end_capture_row=None; self.set_end_btn.setText("▶ Play start / set end"); self.player.stop(); self.pause_btn.setText("▶ Play")

    def _load_history(self):
        if self.edit_events:
            for event in self.edit_events[-100:]:
                before=event["before_value"] or "∅"; after=event["after_value"] or "∅"
                self.history.addItem(f"{event['edited_at']} · {event['event_type']} · {before} → {after}")
        else:
            self.history.addItem("No previous detailed edit events. Changes made here will be audited when saved.")

    def update_suggestions(self):
        self.suggestion_list.clear()
        try: self._find_suggestions()
        finally:
            if hasattr(self,"readings"): self.readings.show_line()   # v2.90: also while you type in the line
            self._update_suggestion_button(); self._show_lower()   # once, when known: the strip does not blink while typing

    def _find_suggestions(self):
        row=self._selected_row()
        if row<0 or not (self.vocabulary_terms or self._book_terms):return
        text_widget=self._cw(row,3)
        if text_widget is None:return
        text=text_widget.toPlainText()
        words=list(set(re.findall(r"[A-Za-z][A-Za-z'-]{3,}",text)))[:300]
        candidates=[]
        # Phrase-level corrections are especially useful for misheard clauses;
        # they remain suggestions and are never applied automatically.
        for heard,canonical in self.vocabulary_aliases.items():
            if len(heard.split())>1 and re.search(r"(?<!\w)"+re.escape(heard)+r"(?!\w)",text,re.I):
                candidates.append((1.0,heard,canonical))
        for word in words:
            folded=word.casefold()
            for length in range(max(1,len(word)-3),len(word)+4):
                for alias,canonical in self._aliases_by_length.get(length, ()):
                    if folded==alias.casefold():
                        candidates.append((1.0,word,canonical)); break
                    ratio=similar(folded,alias.casefold(),0.82)
                    if ratio:
                        candidates.append((ratio,word,canonical))
            for length in range(max(1,len(word)-4),len(word)+5):
                for term in self._vocabulary_by_length.get(length, ()):
                    if term.casefold()==folded: continue
                    ratio=similar(folded,term.casefold(),0.70)
                    if ratio:
                        candidates.append((ratio,word,term))
            if word[0].isupper():   # v2.46: book names only for capitalised words, same first letter
                for length in range(max(1,len(word)-2),len(word)+3):
                    for term in self._book_terms.get((folded[0],length), ()):
                        if term.casefold()==folded: continue
                        ratio=similar(folded,term.casefold(),self._book_need.get(term,0.80))
                        if ratio:
                            candidates.append((ratio,word,term))
        seen=set()
        # v2.77: Correct names' findings for this line first (phrases of two or three words too: "row of frost"),
        # each with up to three names; double-click changes this line only
        for f in self._names_for_line(text,wait=False):
            for opt in f["options"][:3]:
                if (f["heard"].casefold(),opt) in seen: continue
                seen.add((f["heard"].casefold(),opt))
                item=QListWidgetItem(f"{f['heard']}  →  {opt}  (Correct names)")
                item.setData(Qt.UserRole,(f["heard"],opt)); self.suggestion_list.addItem(item)
        for ratio,word,term in sorted(candidates,reverse=True):
            if (word.casefold(),term) in seen: continue
            seen.add((word.casefold(),term))
            if len(seen)>60: break
            item=QListWidgetItem(f"{word}  →  {term}  ({ratio:.0%} match)")
            item.setData(Qt.UserRole,(word,term)); self.suggestion_list.addItem(item)

    def _names_for_line(self,text,wait=True):
        """v2.77: Correct names' findings for one line's text ([] when the campaign has no names or anything fails).
        The name index is built once per editor; closing Correct names builds it again (your choices there count).
        wait=False (v2.149): it is built beside the program ([] until then, and the suggestions come by themselves): the editor stood
        still for 1 to 2 seconds just after it opened."""
        if self.name_db is None or not self.campaign_id or not str(text).strip(): return []
        try:
            from .name_review import NameIndex, find_suggestions, lowercase_vocabulary
            if getattr(self,"_line_names",None) is None:
                if getattr(self,"_names_coming",None) is not None and not wait: return []
                rows,accepted,rejected,texts=self.name_db.name_review_data(self.campaign_id)
                if not rows and not accepted: self._line_names=False; return []
                people=set(self.name_db.campaign_people(self.campaign_id)) if hasattr(self.name_db,'campaign_people') else set()
                books=self.name_db.book_names(self.campaign_id) if hasattr(self.name_db,'book_names') else []
                words=list(texts)+[str(s.get("text") or "") for s in self.segments[:3000]]
                def build(): return NameIndex(rows,accepted,rejected,sorted(people,key=str.casefold),book_names=books),lowercase_vocabulary(words)
                if not wait:
                    self._names_come(build); return []
                self._line_names=build()
            if not self._line_names: return []
            index,lower=self._line_names
            found,_n=find_suggestions([{"_edit_id":"line","start":0.0,"text":text,"speaker_confirmed":False}],index,lower,use_books=True)
            return found
        except Exception:
            if self.logger: self.logger.exception("Correct names for one line failed")
            return []

    def _names_come(self,build):
        """build() on a thread of its own (it reads nothing of the window or the database); then the suggestions are looked for again."""
        box=[]; self._names_coming=box
        def work():
            try: box.append(build())
            except Exception as e: box.append(e)
        threading.Thread(target=work,daemon=True).start()
        timer=QTimer(self); timer.setInterval(60)
        def look():
            if self._names_coming is box and not box: return
            timer.stop(); timer.deleteLater()
            if self._names_coming is not box: return   # Correct names was closed meanwhile: built again with your choices
            self._names_coming=None; got=box[0]
            if isinstance(got,Exception):
                self._line_names=False
                if self.logger: self.logger.error("Correct names for one line failed",exc_info=got)
                return
            self._line_names=got; self._suggestion_timer.start()
        timer.timeout.connect(look); timer.start()

    def _names_again(self):
        self._line_names=None; self._names_coming=None

    def apply_suggestion(self):
        row=self._selected_row(); item=self.suggestion_list.currentItem()
        if row<0 or not item:return
        word,term=item.data(Qt.UserRole); editor=self._cw(row,3)
        pattern=r"(?<!\w)"+re.escape(word)+r"(?!\w)"
        # A function replacement keeps backslashes and group references in names literal.
        new_text,n=re.subn(pattern,lambda _m: term,editor.toPlainText(),count=1,flags=re.IGNORECASE)
        if n:
            from .activity_log import result
            result("Suggestion applied","under the lines")
            editor.setPlainText(new_text); self.history.addItem(f"Suggested vocabulary correction · {word} → {term}")
            self.update_suggestions()

    def values(self):
        text,segments,mapping=self._values_raw()
        return text,json.dumps(segments,ensure_ascii=False),json.dumps(mapping,ensure_ascii=False)

    def _values_raw(self, segments=None):
        """(text, segments, speaker map) as Python objects. The autosave uses these directly: turning them
        into JSON and straight back on the window's thread was wasted work on every autosave (v2.31.3);
        the background save does the JSON once."""
        segments=self._read_rows() if segments is None else segments; mapping={}
        for r in range(self.mapping_table.rowCount()):
            sid=self.mapping_table.item(r,0).text(); role=self.mapping_table.cellWidget(r,1); include=self.mapping_table.cellWidget(r,5)
            mapping[sid]={"role":role.currentText() if role else "Unknown","player":self.mapping_table.item(r,2).text().strip() if self.mapping_table.item(r,2) else "",
                          "player_nicknames":self.mapping_table.item(r,3).text().strip() if self.mapping_table.item(r,3) else "","character":self.mapping_table.item(r,4).text().strip() if self.mapping_table.item(r,4) else "","include_in_notes":bool(include.isChecked()) if include else False}
        # Keep profile samples separate from ordinary diarization labels.
        mapping["_confirmed_voice_sample_segment_ids"]=[s['_edit_id'] for s in segments if s.get('confirmed_voice_sample') and s.get('speaker_id')]
        text='\n'.join(s['text'] for s in segments)
        return text,segments,mapping
