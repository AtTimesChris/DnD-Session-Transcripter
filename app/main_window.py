import os
from pathlib import Path
from PySide6.QtCore import Qt, QThread, QTimer, QProcess, QItemSelectionModel
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QListWidget, QSizePolicy,
    QListWidgetItem, QPushButton, QLabel, QTableWidget, QTableWidgetItem,
    QFileDialog, QMessageBox, QLineEdit, QGroupBox, QStatusBar,
    QHeaderView, QAbstractItemView, QDialog, QDialogButtonBox, QToolButton, QWidget, QInputDialog, QProgressBar, QGridLayout
)
from . import came_out
from .clock import length
from .config import APP_VERSION
from .dialogs import CampaignDialog
from .file_names import apart, clean as safe_name
from .obsidian import export_campaign_stub, export_session_transcripts
from .recap_window import for_note as recap_for_note, stale as recap_stale
from .vault_import import scan_vault
from .transcription import TranscriptionWorker, failure_reason
from .audio_settings import AudioSettingsDialog
from .transcript_editor import TranscriptEditor
from .diarization import DiarizationWorker
from .speaker_recheck import prune_speaker_map, summarise_report
from .run_import import import_reviewed, summarise_import, edited_clip_keys, describe_clips
from .corrections_dialog import LearnedCorrectionsDialog, TextReportDialog, ImportClipsDialog
from .transcript_compare import TranscriptComparisonDialog
from .reference_library import (source_record, DND_BOOK_CATEGORIES)
from .campaign_dictionary import CampaignDictionaryDialog
from .background import WorkBar, run_blocking_in_thread, saying, step
import json, re
from .theme import tone   # v2.46.1: shared colours
from PySide6.QtWidgets import QSizePolicy
from PySide6.QtGui import QColor


def QColorGrey():
    return QColor("#8b949e")
from datetime import datetime
from .session_list import (shown_title, default_title, format_day, parse_day, speakers_progress, gaps_progress, rolls_progress,
                           ROLL_PROGRESS_KEY, GAP_PROGRESS_KEY, VOICEPRINT_SIG_KEY, review_signature, share, check_progress, likely_day, played_too_late)
from .session_check import STATE_KEY

RECORDING_ID_ROLE = Qt.UserRole
# v2.66: the session list. Progress, Status, Speaker review and Voice samples became three progress bars.
RECORDING_COLUMNS = ["Session", "Played on", "Transcription", "Speakers reviewed", "Gaps checked", "Rolls checked", "Check session", "Size",
                     "Imported", "Error"]
COL_TITLE, COL_PLAYED, COL_VERSION, COL_SPEAKERS, COL_GAPS, COL_ROLLS, COL_CHECK, COL_SIZE, COL_IMPORTED, COL_ERROR = range(len(RECORDING_COLUMNS))
BAR_COLUMNS = (COL_SPEAKERS, COL_GAPS, COL_ROLLS, COL_CHECK)

class MainWindow(QMainWindow):
    def __init__(self, db, config, logger):
        super().__init__()
        self.db, self.config, self.logger = db, config, logger
        from PySide6.QtWidgets import QApplication
        from .tooltips import WrappedToolTips
        self._tooltip_filter = WrappedToolTips(self)
        guard = getattr(QApplication.instance(), "_wheel_guard", None)
        if guard is not None:
            guard.tooltips = self._tooltip_filter   # v2.149: one filter for the whole program (wheel_guard)
        else:
            QApplication.instance().installEventFilter(self._tooltip_filter)
        self.current_campaign_id = None
        self.transcription_thread = None
        self.transcription_worker = None
        self.active_recording_id = None
        self._last_saved_progress = -1
        self._last_logged_progress = -5
        self.diarization_thread = None
        self.diarization_worker = None
        self._diarizing_run_id = None
        self._diarization_last_error = False
        self._diarization_status_text = "Ready · Offline-first"
        self._queue_active_task_id = None
        self._queue_active_task_failed = False
        self._last_task_error = ""
        self._task_pace, self._task_timer = None, QTimer(self); self._task_timer.setInterval(1000); self._task_timer.timeout.connect(self._task_time)
        self._queue_running = False
        QTimer.singleShot(3000, self._check_database)   # v2.82 (N148), once the window is up
        QTimer.singleShot(60000, self._daily_backup)   # v2.88
        self._backup_timer = QTimer(self); self._backup_timer.setInterval(3600000)   # v2.153: a program left open for days made one on the first day only
        self._backup_timer.timeout.connect(self._daily_backup); self._backup_timer.start()
        from .run_checks import KeepAwake   # v2.82 (N155)
        self._awake = KeepAwake()
        self._awake_timer = QTimer(self); self._awake_timer.setInterval(20000)
        self._awake_timer.timeout.connect(self._keep_awake_while_busy)   # runs only while something is processing
        self._queue_paused = False
        self._open_editors = []
        self.setWindowTitle(f"Local SessionKeeper – v{APP_VERSION}")
        from .window_state import fit_screen; fit_screen(self, 1560, 940)   # v2.83: was 1180 x 760
        self.setMinimumSize(720, 560)
        self._build_ui()
        self._gpu_proc = QProcess(self)
        self._gpu_proc.finished.connect(self._gpu_probe_finished)
        self._gpu_proc.errorOccurred.connect(self._gpu_probe_failed)
        self.refresh_campaigns()
        self.refresh_jobs()
        self.refresh_gpu_memory()
        self._gpu_refresh_timer=QTimer(self); self._gpu_refresh_timer.setInterval(10000); self._gpu_refresh_timer.timeout.connect(self.refresh_gpu_memory); self._gpu_refresh_timer.start()
        self.statusBar().showMessage("Ready · Offline-first")
        from .window_state import finish; finish(self, layout=283, own=False)

    notice_name = "Main window"

    def _notify(self, text):
        """v2.47: a short note in the yellow bar at the bottom of every open window (12 seconds, or until clicked).
        Not the status bar: transcription progress rewrites that every few seconds."""
        from .notices import notify
        notify(text, self)

    # ---- v2.47: menus, right-click, one processing path, drag and drop, progress column ----
    def _build_menus(self):
        """Every command is in a menu, so the window only needs buttons for everyday work. A menu item for a command that
        also has a (possibly hidden) button is greyed out exactly when that button is."""
        bar = self.menuBar(); self._action_buttons = {}

        def add(menu, text, handler, button=None, tip=None, shortcut=None):
            act = menu.addAction(text); act.triggered.connect(lambda _=False: handler())
            if tip or (button is not None and button.toolTip()): act.setToolTip(tip or button.toolTip())
            if shortcut: act.setShortcut(shortcut)
            if button is not None: self._action_buttons[act] = button
            return act

        m = bar.addMenu("&File")
        add(m, "Import recordings…", self.import_recordings, self.import_btn, shortcut="Ctrl+O")
        add(m, "Audio settings…", self.audio_settings, self.audio_settings_btn)
        m.addSeparator()
        add(m, "Backup folder…", self.open_backup_folder,
            tip="Backups of the database, your settings and readable transcripts in a folder of your choice, for instance on a NAS: now, or once a day by itself.")
        add(m, "Work from your phone…", self.work_from_phone,
            tip="Mark rolls and correct lines in your phone's browser, through your own Tailscale network. Off until you switch it on.")
        m.addSeparator(); add(m, "Exit", self.close, shortcut="Ctrl+Q")

        m = bar.addMenu("&Campaign")
        add(m, "New campaign…", self.add_campaign, self.add_campaign_btn)
        add(m, "Edit campaign…", self.edit_campaign, self.edit_campaign_btn)
        add(m, "Delete campaign…", self.delete_campaign, self.delete_campaign_btn)
        m.addSeparator()
        add(m, "Player Assignment…", self.manage_people, self.people_btn)   # v2.89
        add(m, "Import character file…", self.import_character_file, self.people_btn,
            tip="Read back a .json file that Character history → Save full character file… wrote: the sheet is there again, without D&D Beyond.")   # v2.135
        add(m, "Campaign names && character sheets…", self.manage_campaign_dictionary, self.dictionary_btn)
        add(m, "Learn from my edits…", self.learn_from_edits, self.learn_edits_btn)
        m.addSeparator()
        add(m, "Import D&&D books…", self.import_reference_library, self.reference_btn)
        add(m, "D&&D books…", self.manage_books, self.books_btn)
        m.addSeparator()
        add(m, "Index existing Obsidian vault…", self.index_existing_vault, self.scan_vault_btn)
        add(m, "Export campaign to Obsidian…", self.export_campaign, self.export_btn)

        self._recording_menu = m = bar.addMenu("&Recording")
        self._fill_recording_menu(m, add)
        m = bar.addMenu("&Transcript")
        self._fill_transcript_menu(m, add)

        m = bar.addMenu("&Queue")
        add(m, "Start queue", self.start_processing_queue, self.start_queue_btn)
        add(m, "Pause / resume queue", self.pause_processing_queue, self.pause_queue_btn)
        add(m, "Stop after current task", self.stop_processing_queue, self.stop_queue_btn)
        add(m, "■ Stop now", self.stop_everything_now, self.stop_now_btn)
        m.addSeparator()
        add(m, "Clear pending tasks…", self.clear_pending_tasks, self.clear_pending_tasks_btn)
        add(m, "Clear completed…", self.clear_completed_jobs, self.clear_completed_jobs_btn)
        add(m, "Clear history…", self.clear_job_queue, self.clear_queue_btn)
        m.addSeparator()
        add(m, "Refresh GPU memory", self.refresh_gpu_memory, self.refresh_gpu_btn)
        add(m, "Release GPU memory", self.release_gpu_memory, self.release_gpu_btn)
        m.addSeparator()
        add(m, "Free disk space…", self.free_disk_space,
            tip="Listening copies (louder copies made for playback) and checkpoints of finished transcriptions: sizes shown, removed only if you say yes.")
        add(m, "Pack older copies…", self.pack_older_copies,
            tip="The copies of your transcripts kept while you edit take most of the database. Packed they take about a sixth; nothing is removed.")

        m = bar.addMenu("&View")
        add(m, "Colours…", self.choose_colours, tip="Light or dark theme, speaker colour scheme and speaker symbols.")
        add(m, "Reset window sizes", self.reset_window_sizes, tip="Every window opens at its default size again.")
        m.addSeparator()   # v2.80: text size for every window, kept between runs
        add(m, "Text bigger", lambda: self._text_size(1), shortcut="Ctrl+Shift+=",
            tip="Larger text in every window (kept for next time).")
        add(m, "Text smaller", lambda: self._text_size(-1), shortcut="Ctrl+Shift+-",
            tip="Smaller text in every window (kept for next time).")
        add(m, "Text size: Windows default", lambda: self._text_size(0), tip="Back to Windows' own text size.")
        from . import notices as _notices   # v2.74: notes in the yellow bar stay until clicked (or 12 seconds when off)
        stay_act = m.addAction("Notes stay until clicked"); stay_act.setCheckable(True); stay_act.setChecked(_notices.stay())
        stay_act.setToolTip("On: a note in the yellow bar stays until you click it or the next note replaces it. Off: it goes after 12 seconds.")
        stay_act.toggled.connect(_notices.set_stay)

        m = bar.addMenu("&Help")
        add(m, "Keyboard shortcuts", self.show_keyboard_shortcuts, shortcut="F1")
        add(m, "About", lambda: QMessageBox.about(self, "About", f"Local SessionKeeper v{APP_VERSION}\nOffline-first campaign manager."))

        for menu in bar.findChildren(type(m)):
            menu.setToolTipsVisible(True)
            menu.aboutToShow.connect(self._sync_action_states)

    def _fill_recording_menu(self, m, add):
        add(m, "Rename session…", self.rename_selected_session, tip="Give the selected session a title of its own (the file name "
            "stays as it is). Leave the title empty to make it from the file name again.")
        add(m, "Set played-on date…", self.set_selected_played_on, tip="The day the selected session was played at the table.")
        add(m, "Set level at the start…", self.set_selected_level, tip="The level the characters were when the selected session "
            "started. It holds for the sessions after it until you set another. The roll finder then uses the D&D Beyond sheet "
            "kept at that level, or says when the sheet is of another level.")
        m.addSeparator()
        add(m, "🎙 Transcribe", lambda: self.process_selected("transcribe"), self.queue_transcribe_btn)
        add(m, "🗣 Identify / re-check speakers (newest version)", lambda: self.process_selected("diarize"), self.queue_diarize_btn)
        add(m, "🎙 + 🗣 Both", lambda: self.process_selected("both"), self.queue_both_btn)
        m.addSeparator()
        add(m, "Identify speakers in a chosen version…", self.diarize_selected, self.diarize_btn)
        add(m, "Match voices in every session…", self.match_voices_everywhere, tip="Compares the lines you have not Reviewed with the voices of your Reviewed lines, in all "
            "sessions of this campaign at once. Shows how many lines would change and asks first.")
        add(m, "Recover interrupted transcription…", self.recover_transcription_checkpoint, self.recover_checkpoint_btn)
        m.addSeparator()
        add(m, "▲ Move up", lambda: self.move_selected_recordings(-1), self.move_up_btn)
        add(m, "▼ Move down", lambda: self.move_selected_recordings(1), self.move_down_btn)
        add(m, "Sort by name", self.sort_recordings_by_name, self.sort_name_btn)
        m.addSeparator()
        add(m, "Delete recording…", self.delete_selected_recording, self.delete_recording_btn)
        add(m, "Put back a deleted recording or version…", self.put_back_deleted, tip="Every deletion saves a copy first (backups, deleted_recordings). This reads one back.")

    def _fill_transcript_menu(self, m, add):
        add(m, "Edit transcript", self.view_selected_transcript, self.view_transcript_btn)
        add(m, "📜 What happened", self.open_points, tip="The selected session as points in order: opens the What happened window of its most Reviewed version.")   # v2.83
        add(m, "Load AI points for several sessions…", self.load_points_folder, tip="Choose a folder with a text file per session (named after the session): each file's "
            "points become suggestions in that session's What happened.")
        add(m, "Compare versions", self.compare_selected_versions, self.compare_versions_btn)
        add(m, "Delete version…", self.delete_selected_version, self.delete_version_btn)
        add(m, "🔊 Prepare other readings…", self.prepare_readings,   # v2.95
            tip="Whisper listens again to every line of the selected sessions, one by one, so that the editor's lists “Another reading fits better” are filled when you open them. "
                "About 20 minutes on the graphics card for a long session. Nothing in the transcripts changes.")
        add(m, "🔎 Search transcripts…\tCtrl+Shift+F", self.search_transcripts, self.search_transcripts_btn)
        m.addSeparator()
        add(m, "Import reviewed work…", self.import_reviewed_work, self.import_review_btn)
        add(m, "Last re-check report", self.show_last_recheck_report, self.last_recheck_btn)

    def _sync_action_states(self):
        self._update_recording_queue_controls()
        for act, button in getattr(self, "_action_buttons", {}).items():
            act.setEnabled(button.isEnabled())

    def _recording_context_menu(self, pos):
        """Right-click a recording: everything that works on it, in one menu."""
        from PySide6.QtWidgets import QMenu
        row = self.recording_table.rowAt(pos.y())
        if row >= 0 and not self.recording_table.selectionModel().isRowSelected(row, self.recording_table.rootIndex()):
            self.recording_table.selectRow(row)
        menu = QMenu(self); menu.setToolTipsVisible(True)
        made = {}

        def add(m, text, handler, button=None, tip=None, shortcut=None):
            act = m.addAction(text); act.triggered.connect(lambda _=False: handler())
            if button is not None:
                made[act] = button
                if button.toolTip(): act.setToolTip(button.toolTip())
            return act

        self._fill_transcript_menu(menu, add); menu.addSeparator(); self._fill_recording_menu(menu, add)
        self._update_recording_queue_controls()
        for act, button in made.items(): act.setEnabled(button.isEnabled())
        menu.exec(self.recording_table.viewport().mapToGlobal(pos))

    def process_selected(self, mode):
        """Transcribe / Identify speakers / Both: put the selected recordings in the queue and start it when nothing runs."""
        ids = self._selected_recording_ids()
        if not ids:
            self._notify("Select one or more recordings first."); return
        before = len(self.db.queued_processing_tasks(True))
        self.queue_selected(mode)
        if len(self.db.queued_processing_tasks(True)) == before: return   # queueing failed (already told)
        if self._queue_running:
            self._notify("Added to the processing queue. It runs after the tasks before it."); return
        if self._card_busy():
            self._start_queue_when_idle = True
            self._notify("Added to the processing queue. It starts by itself when the current task finishes.")
            self._start_queue_if_waiting(); return   # looks again until the card is free: an editor does not say when it is done
        self.start_processing_queue()

    def _start_queue_if_waiting(self):
        if not getattr(self, "_start_queue_when_idle", False) or self._queue_running or getattr(self, "_queue_held", False):
            return
        if self._card_busy():
            if getattr(self, "_idle_timer", None) is None:
                self._idle_timer = QTimer(self); self._idle_timer.setSingleShot(True); self._idle_timer.setInterval(2000)
                self._idle_timer.timeout.connect(self._start_queue_if_waiting)
            self._idle_timer.start(); return
        self._start_queue_when_idle = False
        QTimer.singleShot(500, self.start_processing_queue)

    def choose_colours(self):
        from .colours_dialog import ColoursDialog
        if ColoursDialog(self.config, self).exec():
            self._notify("Colours saved. Transcript editors that are open show the new speaker colours when opened again.")

    def _text_size(self, delta):
        """v2.80: View → Text bigger / smaller / Windows default, for every window."""
        from . import text_size
        size = text_size.step(delta)
        try:
            from .notices import notify
            notify(f"Text size: {size:g} pt" + (" (Windows default)" if delta == 0 else "") + ".", self)
        except Exception:
            pass

    def reset_window_sizes(self):
        from . import window_state
        window_state.reset()
        self._notify("Window sizes reset. Every window opens at its default size the next time it is opened.")

    def show_keyboard_shortcuts(self):
        rows = [("Main window", ""), ("Ctrl+O", "Import recordings"), ("Double-click a recording", "Edit its transcript"),
                ("Right-click a recording", "Everything that works on it"), ("Drop audio files on the window", "Import them"),
                ("Ctrl+Q", "Exit"), ("Transcript editor", ""), ("Ctrl+Space", "Play the selected line, or pause / resume"),
                ("Alt+← / Alt+→", "Select and play the line before / after"), ("Ctrl+Enter", "Tick Reviewed, go to the next unreviewed line"),
                ("Shift+> / Shift+<", "Faster / slower playback (0.25x a step)"), ("Ctrl+J / Ctrl+Shift+J", "Next / previous unreviewed"),
                ("Ctrl+F, F3", "Find, next match"), ("Ctrl+Z / Ctrl+Y", "Undo / redo"), ("F1", "Shortcut list")]
        html = "<table cellspacing='0' cellpadding='3'>" + "".join(
            f"<tr><td colspan='2'><br><b><u>{k}</u></b></td></tr>" if not v else f"<tr><td><b>{k}</b></td><td>{v}</td></tr>" for k, v in rows) + "</table>"
        box = QMessageBox(self); box.setWindowTitle("Keyboard shortcuts"); box.setTextFormat(Qt.RichText); box.setText(html)
        box.setWindowModality(Qt.NonModal); box.show()

    def _media_paths(self, urls):
        allowed = {x.lower() for x in self.config["allowed_extensions"]}
        return [u.toLocalFile() for u in urls if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in allowed]

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and self._media_paths(event.mimeData().urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = self._media_paths(event.mimeData().urls())
        if not paths: return
        event.acceptProposedAction()
        if not self.current_campaign_id:
            self._notify("Create or select a campaign first, then drop the files again."); return
        self._import_paths(paths)

    def _update_empty_hint(self):
        if not self.current_campaign_id:
            text = ("Start here: 1. Press ＋ New on the left to create a campaign. 2. Drop audio files on this window (or ＋ Import "
                    "recordings). 3. Select a recording and press 🎙 Transcribe.")
        elif self.recording_table.rowCount() == 0:
            text = ("No recordings yet. Drop audio or video files on this window, or press ＋ Import recordings. Then select one "
                    "and press 🎙 Transcribe (or 🎙 + 🗣 Both).")
        else:
            text = ""
        self.empty_hint.setText(text); self.empty_hint.setVisible(bool(text))

    @staticmethod
    def _progress_text(run):
        """One line for the Progress column: what is done and the next step."""
        if not run: return "Next: 🎙 Transcribe", "Not transcribed yet."
        total, reviewed = run["segments"], run["reviewed"]
        if not run.get("has_speakers"):
            return "✓ Transcribed → Next: 🗣 Identify speakers", "Transcribed; speakers not identified yet."
        if total and reviewed >= total:
            return "✓ Transcribed → ✓ Speakers → ✓ All reviewed", "Every line is ticked Reviewed."
        pct = f"{reviewed/total*100:.0f}%" if total else "0%"
        return f"✓ Transcribed → ✓ Speakers → {pct} reviewed", "Next: review the speakers in the editor (Ctrl+Enter ticks a line and moves on)."

    def _keep_awake_while_busy(self):
        """v2.82 (N155): looked at every 20 seconds; between two queued tasks the PC stays awake too."""
        busy = self._audio_worker_running() or (self._queue_running and not getattr(self, "_queue_paused", False)) or getattr(self, "phone_awake", False)   # v2.122
        if self._awake.update(busy):
            self.logger.info("Windows kept awake while processing or for the phone page" if self._awake.on else "Windows may sleep again")
        if not busy:
            self._awake_timer.stop()   # an idle window has no timer running (one ticking on every window crashed Python at exit)

    def _check_database(self):
        """v2.82 (N148): SQLite's quick check in the background at start; a note only when something is wrong."""
        path = getattr(self.db, "path", None)
        if not path or not Path(path).is_file():
            return
        import threading
        answer = []

        def check():   # a plain thread: nothing of Qt in it, so a window closed meanwhile cannot crash the program
            from .run_checks import quick_check
            try:
                answer.append(quick_check(path))
            except Exception as exc:
                answer.append(f"could not be checked: {exc}")
        threading.Thread(target=check, daemon=True, name="database check").start()
        poll = QTimer(self); poll.setInterval(500)

        def look():
            if answer:
                poll.stop(); poll.deleteLater(); self._database_checked(answer[0])
        poll.timeout.connect(look); poll.start()

    def _database_checked(self, answer):
        if answer == "ok":
            self.logger.info("Database quick check: ok")
            return
        self.logger.error("Database quick check: %s", answer)
        self._notify_main("The database check found a problem: " + answer[:300] + ". Keep a copy of the data folder before "
                          "changing anything, and see the log.")

    def _run_starting(self):
        """v2.82: a transcription, speaker identification or the queue starts: keep Windows awake, check the disk."""
        self._awake_timer.start(); QTimer.singleShot(0, self._keep_awake_while_busy)
        self._note_disk_space()
        self._copy_before_run()

    def _copy_before_run(self):
        """v2.82 (N146): a database copy in the background, at most one per 12 hours, the newest 3 kept."""
        path = getattr(self.db, "path", None)
        if not path or getattr(self, "_copying", False):
            return
        import threading
        logger, backups, answer = self.logger, self.config.get("backups_dir", "backups"), []

        def work():
            from .run_checks import copy_before_run
            try:
                out, removed = copy_before_run(path, backups)
                if out:
                    logger.info("Database copy before the run: %s (older ones removed: %d)", out, len(removed))
                answer.append("")
            except Exception as exc:
                logger.exception("Database copy before the run failed")
                answer.append(str(exc) or type(exc).__name__)
            finally:
                self._copying = False
        self._copying = True
        threading.Thread(target=work, daemon=True, name="database copy").start()
        poll = QTimer(self); poll.setInterval(500)

        def look():   # on the window's own thread
            if answer:
                poll.stop(); poll.deleteLater()
                if answer[0]:   # v2.152: it was only in the log
                    self._notify_main(f"No safety copy of the database was made before this run: {answer[0]}. The run goes on.")
        poll.timeout.connect(look); poll.start()

    def _note_disk_space(self):
        """v2.82 (N152): only a note; the run goes on."""
        from .run_checks import space_note
        note = space_note([self.config.get("recordings_dir", "recordings"), self.config.get("data_dir", "data")])
        if note:
            self.logger.warning(note); self._notify_main(note)

    def _audio_worker_running(self):
        return bool((self.transcription_thread and self.transcription_thread.isRunning()) or
                    (self.diarization_thread and self.diarization_thread.isRunning()))

    def _card_busy(self):
        """v2.149: whether the graphics card is taken: a run of this window, or one an editor started (listen again, voices, times...)."""
        from .local_model import card_in_use
        return self._audio_worker_running() or card_in_use()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        header = QHBoxLayout()
        title = QLabel("LOCAL SESSIONKEEPER")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        subtitle = QLabel("Offline-first campaign manager")
        tone(subtitle, "dim")
        header.addWidget(title)
        header.addSpacing(18)
        header.addWidget(subtitle)
        header.addStretch()
        self.offline_label = QLabel("● LOCAL MODE")
        tone(self.offline_label, "ok")
        header.addWidget(self.offline_label)
        root.addLayout(header)
        self._header_widgets = (title, subtitle, self.offline_label)   # v2.136: away while the window is small

        splitter = QSplitter(Qt.Horizontal)
        root.addWidget(splitter, 1)

        left = QSplitter(Qt.Vertical)
        campaigns_panel = QWidget()
        left_layout = QVBoxLayout(campaigns_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(QLabel("CAMPAIGNS"))
        self.campaign_list = QListWidget()
        self.campaign_list.currentItemChanged.connect(self.on_campaign_selected)
        left_layout.addWidget(self.campaign_list, 2)
        row = QHBoxLayout()
        self.add_campaign_btn = QPushButton("＋ New")
        self.edit_campaign_btn = QPushButton("Edit")
        self.delete_campaign_btn = QPushButton("Delete")
        self.add_campaign_btn.setToolTip("Create a new campaign.")
        self.edit_campaign_btn.setToolTip("Change the selected campaign's name, game system and description.")
        self.delete_campaign_btn.setToolTip("Remove the selected campaign and its recordings and transcripts from the program (asks first). Audio files are not deleted.")
        self.add_campaign_btn.clicked.connect(self.add_campaign)
        self.edit_campaign_btn.clicked.connect(self.edit_campaign)
        self.delete_campaign_btn.clicked.connect(self.delete_campaign)
        row.addWidget(self.add_campaign_btn)
        row.addWidget(self.edit_campaign_btn)
        row.addWidget(self.delete_campaign_btn)
        left_layout.addLayout(row)
        self.dictionary_btn = QPushButton("Campaign names && character sheets")
        self.dictionary_btn.setToolTip("Campaign names, aliases and categories (used for Whisper hints and Correct names), character sheet "
                                       "imports, and D&D Beyond spells and items.")
        self.dictionary_btn.clicked.connect(self.manage_campaign_dictionary)
        self.people_btn = QPushButton("Player Assignment")   # v2.89; called People until v2.92
        self.people_btn.setToolTip("Who plays whom in this campaign: nicknames, the character now and before, its D&D Beyond sheet, the voice learned. The editor offers these players for each speaker.")
        self.people_btn.clicked.connect(lambda: self.manage_people())
        # v2.135: the players of the selected campaign with their characters
        left_layout.addWidget(QLabel("PLAYERS AND CHARACTERS"))
        self.cast_list = QListWidget(); self.cast_list.setToolTip("Who plays whom in the selected campaign. Double-click to change it; right-click for more.")
        self.cast_list.itemActivated.connect(lambda item: self.manage_people(item.data(Qt.UserRole) or ""))
        self.cast_list.setContextMenuPolicy(Qt.CustomContextMenu); self.cast_list.customContextMenuRequested.connect(self._cast_menu)
        left_layout.addWidget(self.cast_list, 3)
        left_layout.addWidget(self.people_btn)
        left_layout.addWidget(self.dictionary_btn)
        left.addWidget(campaigns_panel)
        splitter.addWidget(left)

        right = QSplitter(Qt.Vertical)
        right_top = QWidget()
        right_layout = QVBoxLayout(right_top)
        right_layout.setContentsMargins(0, 0, 0, 0)
        self.campaign_heading = QLabel("Select or create a campaign")
        self.campaign_heading.setStyleSheet("font-size: 18px; font-weight: 600;")
        right_layout.addWidget(self.campaign_heading)

        def make_btn(text, handler, tip=None, enabled=True):
            btn = QPushButton(text)
            if tip: btn.setToolTip(tip)
            btn.setEnabled(enabled)
            btn.clicked.connect(handler)
            return btn

        self.import_btn = make_btn("＋ Import recordings", self.import_recordings,
            "Add audio or video files to the selected campaign. The files stay where they are; only their location is stored.")
        self.audio_settings_btn = make_btn("Audio settings", self.audio_settings,
            "Whisper model, device and accuracy options, audio levelling, and speaker identification settings.")
        self.recover_checkpoint_btn = make_btn("Recover checkpoint", self.recover_transcription_checkpoint,
            "Save a transcription that was cut off (a crash, a power cut) or could not be saved as a version of its own.")
        self.view_transcript_btn = make_btn("Edit transcript", self.view_selected_transcript,
            "Open the transcript version the ◀ ▶ arrows show for the selected recording in the editor. Hold Shift while clicking to choose from a list.")
        self.compare_versions_btn = make_btn("Compare versions", self.compare_selected_versions,
            "Show two to four transcript versions of the selected recording side by side. Greyed out when it has only one version.")
        self.delete_version_btn = make_btn("Delete version…", self.delete_selected_version,
            "Permanently delete one transcript version (asks to confirm; the last remaining version is protected; the recording itself is never deleted).")
        self.search_transcripts_btn = make_btn("🔎 Search transcripts", self.search_transcripts,
            "Find words in every transcript of the selected campaign and open the editor at a line (Ctrl+Shift+F).")
        self.diarize_btn = make_btn("Identify / re-check speakers", self.diarize_selected,
            "Run speaker identification on a transcript version of the selected recording. Reviewed clips are kept and used to recognise voices.")
        self.import_review_btn = make_btn("Import reviewed work…", self.import_reviewed_work,
            "Copy the clips you reviewed (speakers, and optionally your corrected text and timestamps) from one transcript version onto another version of the same recording.")
        self.last_recheck_btn = make_btn("Last re-check report", self.show_last_recheck_report,
            "Show the summary of the last speaker identification / re-check of the selected recording: what it changed and how sure it was.")
        self.learn_edits_btn = make_btn("Learn from my edits…", self.learn_from_edits,
            "Find words you keep correcting in the editor and add them to the campaign vocabulary.")
        # v2.46: "&&" shows one "&" (a single & on a button marks the Alt shortcut letter, so it showed "DD")
        self.reference_btn = make_btn("Import D&&D books…", self.import_reference_library,
            "Read D&D books or notes (PDF, Markdown, text) in one window: title, D&D Beyond match, category and the names each book uses.")
        self.books_btn = make_btn("D&&D books…", self.manage_books,
            "List the books in the reference library: re-link one to another file, re-read it, change its category, review its "
            "Whisper words or remove it. Flags missing files, changed files, newer copies and books imported twice.")
        self.scan_vault_btn = make_btn("Index existing Obsidian vault", self.index_existing_vault,
            "Read your Obsidian vault (read-only) to find campaign names and notes. Nothing in the vault is changed.")
        self.export_btn = make_btn("Export campaign to Obsidian", self.export_campaign,
            "Write the campaign and a transcript note per recording into an Obsidian folder. Notes you have edited are never overwritten.")

        def group(title, *rows):
            box = QGroupBox(title); lay = QVBoxLayout(box); lay.setContentsMargins(8, 6, 8, 8); lay.setSpacing(4)
            for row in rows:
                if isinstance(row, (tuple, list)):
                    h = QHBoxLayout(); h.setSpacing(4)
                    for w in row: h.addWidget(w)
                    lay.addLayout(h)
                else:
                    lay.addWidget(row)
            lay.addStretch()
            box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)   # v2.83: no taller than its buttons
            return box

        toolbar = QHBoxLayout(); toolbar.setSpacing(8)
        self.move_up_btn = make_btn("▲ Move up", lambda: self.move_selected_recordings(-1), "Move the selected recording(s) up the list")
        self.move_down_btn = make_btn("▼ Move down", lambda: self.move_selected_recordings(1), "Move the selected recording(s) down the list")
        self.sort_name_btn = make_btn("Sort by name", self.sort_recordings_by_name, "Put the recordings in name order (Session 2 before Session 10)")
        self.delete_recording_btn = make_btn("Delete recording…", self.delete_selected_recording,
            "Remove the selected recording from the program with all its transcript versions and edit history (asks first, and saves a backup "
            "of the transcripts in backups\\deleted_recordings). The audio file itself is never deleted.")
        # v2.47: one way to process a recording (the queue: it starts by itself when idle), and only the everyday buttons on
        # screen. Everything else is in the menus at the top and on the right-click menu of a recording.
        self.queue_transcribe_btn=QPushButton("🎙 Transcribe")
        self.queue_transcribe_btn.setToolTip("Transcribe the selected recording(s) with Whisper. They go into the processing queue, which starts "
                                             "at once when nothing else is running. Each run is saved as a new transcript version; earlier versions are kept.")
        self.queue_transcribe_btn.clicked.connect(lambda: self.process_selected("transcribe"))
        self.queue_diarize_btn=QPushButton("🗣 Identify / re-check speakers")
        self.queue_diarize_btn.setToolTip("Identify speakers in the newest transcript version of the selected recording(s), through the queue. "
                                          "Reviewed lines are kept and used to recognise voices. To choose another version: Recording menu → "
                                          "Identify speakers in a chosen version….")
        self.queue_diarize_btn.clicked.connect(lambda: self.process_selected("diarize"))
        self.queue_both_btn=QPushButton("🎙 + 🗣 Both")
        self.queue_both_btn.setToolTip("Transcribe, then identify speakers in that new transcript, through the queue.")
        self.queue_both_btn.clicked.connect(lambda: self.process_selected("both"))
        self.diarize_btn.setText("Identify / re-check speakers in a chosen version…")
        self._toolbar = toolbar; self._group = group
        toolbar.addWidget(group("Recordings", self.import_btn, self.audio_settings_btn))
        # the "Process selected" group is added once the queue buttons exist (below)
        # v2.66: Edit transcript and Compare versions are on the Selected session panel beside the list
        toolbar.addWidget(group("Campaign knowledge", (self.search_transcripts_btn, self.books_btn), self.export_btn))   # v2.83: two rows, as the boxes beside it
        toolbar.addStretch()
        right_layout.addLayout(toolbar)
        # Buttons that moved to the menus stay as (hidden) objects: their greyed-out state is still worked out the same
        # way and copied to the menu items.
        self._hidden_buttons = QWidget(self); self._hidden_buttons.hide()
        for b in (self.recover_checkpoint_btn,
                  self.delete_version_btn, self.diarize_btn, self.import_review_btn, self.last_recheck_btn, self.learn_edits_btn,
                  self.reference_btn, self.scan_vault_btn, self.move_up_btn, self.move_down_btn, self.sort_name_btn, self.delete_recording_btn):
            b.setParent(self._hidden_buttons)

        self.recording_table = QTableWidget(0, len(RECORDING_COLUMNS))
        self.recording_table.setHorizontalHeaderLabels(RECORDING_COLUMNS)
        self._setup_resizable_columns(self.recording_table, "recordings")
        for col, tip in ((COL_TITLE, "The session's title (right-click → Rename session…). The file name is in the tooltip."),
                         (COL_PLAYED, "The day the session was played (right-click → Set played-on date…)."),
                         (COL_VERSION, "Which transcript version the bars show: ◀ ▶ step through the versions."),
                         (COL_SPEAKERS, "Lines ticked Reviewed out of all lines, in the version shown. Voice samples are in the tooltip."),
                         (COL_GAPS, "Gaps with sound marked checked in Suggested ranges, out of all of them (as it was last closed)."),
                         (COL_ROLLS, "The roll finder's own “% checked” when it was last closed. “not opened” until then."),
                         (COL_CHECK, "Steps of Check session (in the editor) that are done or good enough, and about how many minutes are left, as last counted there. "
                                     "“+”: some steps were not started, so they are not in the minutes.")):
            self.recording_table.horizontalHeaderItem(col).setToolTip(tip)
        # v2.68: click a column title to sort by it (again: reversed; a third time: your own order). A view only.
        self._rec_sort = None
        self.recording_table.horizontalHeader().setSectionsClickable(True)
        self.recording_table.horizontalHeader().sectionClicked.connect(self._sort_recordings_by_column)
        self.recording_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.recording_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.recording_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.recording_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.recording_table.customContextMenuRequested.connect(self._recording_context_menu)
        self.recording_table.doubleClicked.connect(lambda *_: self.view_selected_transcript() if self.view_transcript_btn.isEnabled() else None)
        self.recording_table.viewport().installEventFilter(self); self.recording_table.installEventFilter(self)   # v2.50: click empty space / Esc clears the selection
        right_layout.addWidget(QLabel("SESSIONS"))
        # v2.47: what to do first, while there is nothing in the list
        self.empty_hint = tone(QLabel(""), "info"); self.empty_hint.setWordWrap(True)
        right_layout.addWidget(self.empty_hint)
        # v2.67: the list, then the selected session's details and buttons in a strip under it (a side panel cut the
        # list's columns off)
        right_layout.addWidget(self.recording_table, 1)
        right_layout.addWidget(self._build_session_panel())
        self.setAcceptDrops(True)   # v2.47: drop audio files on the window to import them

        self.queue_summary = QLabel("Processing queue: 0 queued · 0 running · 0 failed")
        self.queue_summary.setStyleSheet("font-weight: 600;")
        self.progress_label = QLabel("Ready · no active processing")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.jobs_table = QTableWidget(0, 5)
        self.jobs_table.setHorizontalHeaderLabels(["Campaign", "Recording", "Stage", "Last error", "Order"])
        self._setup_resizable_columns(self.jobs_table, "jobs")
        self.jobs_table.horizontalHeader().setStretchLastSection(False)
        self.jobs_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.jobs_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.jobs_table.setContextMenuPolicy(Qt.CustomContextMenu); self.jobs_table.customContextMenuRequested.connect(self._jobs_menu)   # v2.50
        self.clear_completed_jobs_btn = QPushButton("Clear completed")
        self.clear_completed_jobs_btn.setToolTip("Remove finished and partial entries from the queue list (asks first). Recordings and transcripts are not touched.")
        self.clear_completed_jobs_btn.clicked.connect(self.clear_completed_jobs)
        self.clear_queue_btn = QPushButton("Clear history")
        self.clear_queue_btn.setToolTip("Remove every queued, finished and failed entry from the queue list (asks first). A running task is kept; recordings and transcripts are not touched.")
        self.clear_queue_btn.clicked.connect(self.clear_job_queue)
        queue_header = QHBoxLayout()
        # v2.66: the queue folds to this one line while nothing is queued or running, and opens when a task starts
        self.queue_toggle = QToolButton(); self.queue_toggle.setAutoRaise(True); self.queue_toggle.setText("▾")
        self.queue_toggle.setToolTip("Show or hide the processing queue. It folds by itself while nothing is queued or running, "
                                     "and opens when a task starts.")
        self.queue_toggle.clicked.connect(self._toggle_queue_panel)
        queue_header.addWidget(self.queue_toggle)
        queue_header.addWidget(QLabel("PROCESSING QUEUE"))
        queue_header.addWidget(self.queue_summary, 1)
        queue_header.addWidget(self.clear_completed_jobs_btn)
        queue_header.addWidget(self.clear_queue_btn)

        # queue controls and GPU live under the campaigns, so the recordings keep the room
        self.start_queue_btn=QPushButton("Start")
        self.start_queue_btn.setToolTip("Start working through the processing queue, one task at a time.")
        self.start_queue_btn.clicked.connect(self.start_processing_queue)
        self.pause_queue_btn=QPushButton("Pause")
        self.pause_queue_btn.setToolTip("Pause the queue after the running task (press again to resume). With the queue stopped, pauses the transcription that is still running.")
        self.pause_queue_btn.clicked.connect(self.pause_processing_queue)
        self.stop_queue_btn=QPushButton("Stop after current")
        self.stop_queue_btn.setToolTip("Stop the queue after the running task finishes. Pending tasks are kept.")
        self.stop_queue_btn.clicked.connect(self.stop_processing_queue)
        self.stop_now_btn=QPushButton("■ Stop now")
        self.stop_now_btn.setToolTip("Stop the queue AND the running transcription now. What was transcribed so far is saved as a partial version.")
        self.stop_now_btn.clicked.connect(self.stop_everything_now)
        self.clear_pending_tasks_btn=QPushButton("Clear pending")
        self.clear_pending_tasks_btn.setToolTip("Remove queued and failed tasks (asks first). A running task and all recordings and transcripts are kept.")
        self.clear_pending_tasks_btn.clicked.connect(self.clear_pending_tasks)
        self.gpu_memory_label=QLabel("GPU memory: not checked")
        self.gpu_memory_label.setWordWrap(True)
        self.gpu_memory_label.setMinimumHeight(2 * self.gpu_memory_label.fontMetrics().lineSpacing() + 2)   # v2.83: room for its two lines
        self.refresh_gpu_btn=QPushButton("Refresh GPU")
        self.refresh_gpu_btn.setToolTip("Check the graphics card's memory use now (it is also checked every 10 seconds).")
        self.refresh_gpu_btn.clicked.connect(self.refresh_gpu_memory)
        self.release_gpu_btn=QPushButton("Release GPU")
        self.release_gpu_btn.setToolTip("Free graphics card memory this program is still holding after a transcription or speaker identification. Only when nothing is running.")
        self.release_gpu_btn.clicked.connect(self.release_gpu_memory)
        self.start_queue_btn.setText("Start queue")
        self.pause_queue_btn.setToolTip("Pause the queue after the running task (press again to resume).")
        # v2.47: Pause and Stop sit with Transcribe, so there is one set of controls for everything that runs
        self._toolbar.insertWidget(1, self._group("Process selected", (self.queue_transcribe_btn, self.queue_diarize_btn, self.queue_both_btn),
                                                  (self.pause_queue_btn, self.stop_queue_btn, self.stop_now_btn)))
        queue_box = QGroupBox("Queue && GPU")
        queue_grid = QGridLayout(queue_box)
        queue_grid.setSpacing(4)
        queue_grid.addWidget(self.start_queue_btn, 0, 0); queue_grid.addWidget(self.clear_pending_tasks_btn, 0, 1)
        queue_grid.addWidget(self.gpu_memory_label, 1, 0, 1, 2)
        queue_grid.addWidget(self.refresh_gpu_btn, 2, 0)
        queue_grid.addWidget(self.release_gpu_btn, 2, 1)
        queue_grid.setRowStretch(3, 1)
        left.addWidget(queue_box)
        left.setStretchFactor(0, 1); left.setStretchFactor(1, 0)
        left.setSizes([2000, 100])   # v2.83: the box only as tall as its buttons, the campaign list the rest

        self.jobs_table.itemSelectionChanged.connect(self._update_queue_selection_controls)
        self.recording_table.itemSelectionChanged.connect(self._update_recording_queue_controls)
        self._update_recording_queue_controls()

        right_bottom = QWidget()
        bottom_layout = QVBoxLayout(right_bottom)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.addLayout(queue_header)
        bottom_layout.addWidget(self.progress_label)
        bottom_layout.addWidget(self.progress_bar)
        bottom_layout.addWidget(self.jobs_table, 1)
        right.addWidget(right_top)
        right.addWidget(right_bottom)
        right.setStretchFactor(0, 3); right.setStretchFactor(1, 1)
        right.setSizes([560, 220])
        right.setChildrenCollapsible(False)
        right.setHandleWidth(10)
        right.setStyleSheet("QSplitter::handle:vertical { background: palette(mid); margin: 3px 80px; border-radius: 2px; }")
        # The hint belongs on the bar only: set on the whole panel, every button without its own
        # tooltip showed it (v2.31.3 fix).
        right.handle(1).setToolTip("Drag this bar to give Recordings or the processing queue more room.")
        right_top.setMinimumHeight(180); right_bottom.setMinimumHeight(130)
        self._right_split, self._queue_panel = right, right_bottom
        self._queue_body = (self.progress_label, self.progress_bar, self.jobs_table)
        self._queue_folded, self._queue_user_open, self._queue_open_sizes = False, False, [560, 220]
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0); splitter.setStretchFactor(1, 1)   # v2.83: a wider window goes to the sessions
        splitter.setSizes([290, 1270])

        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Ready")
        self._build_menus()
        from .small_window import SmallWindow
        self._small_watch = SmallWindow(self, self._set_small, tall=700)
        from PySide6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence("Ctrl+Shift+F"), self, activated=self.search_transcripts)   # v2.65

    def _set_small(self, on):
        """v2.136: no title line and a shorter button while the window is small: more room for the sessions."""
        for w in self._header_widgets:
            w.setVisible(not on)
        self.queue_diarize_btn.setText("🗣 Speakers" if on else "🗣 Identify / re-check speakers")

    def refresh_campaigns(self, select_id=None):
        self.campaign_list.blockSignals(True)
        self.campaign_list.clear()
        rows = self.db.campaigns()
        target = select_id or self.current_campaign_id or self.config.get("last_campaign_id")
        selected = None
        for row in rows:
            item = QListWidgetItem(f"{row['name']}  ({row['recording_count']})")
            item.setData(Qt.UserRole, row["id"])
            self.campaign_list.addItem(item)
            if row["id"] == target:
                selected = item
        self.campaign_list.blockSignals(False)
        if selected:
            self.campaign_list.setCurrentItem(selected)
        elif self.campaign_list.count():
            self.campaign_list.setCurrentRow(0)
        else:
            self.current_campaign_id = None
            self.refresh_cast(); self.refresh_recordings()

    def refresh_cast(self):
        """v2.135: the players of the selected campaign in the main window."""
        from .people import cast_lines
        self.cast_list.clear()
        lines = cast_lines(self.db, self.current_campaign_id) if self.current_campaign_id else []
        for player, line, tip in lines or [("", "Nobody yet: double-click to add the people at your table", "")]:
            item = QListWidgetItem(line); item.setData(Qt.UserRole, player); item.setToolTip(tip); self.cast_list.addItem(item)

    def _cast_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        if not self.current_campaign_id:
            return
        item = self.cast_list.itemAt(pos); player = (item.data(Qt.UserRole) or "") if item else ""
        menu = QMenu(self)
        for text, run in ((f"Change what {player} plays…" if player else "Player Assignment…", lambda: self.manage_people(player)), ("Character history…", self.character_history),
                          ("Import character file…", self.import_character_file)):
            menu.addAction(text).triggered.connect(lambda _=False, run=run: run())
        menu.exec(self.cast_list.viewport().mapToGlobal(pos))

    def character_history(self):
        from .character_history_dialog import CharacterHistoryDialog
        CharacterHistoryDialog(self.db, self.current_campaign_id, self).exec()

    def import_character_file(self):
        """v2.135: Campaign → Import character file…"""
        if not self.current_campaign_id:
            self._notify_main("Choose a campaign first."); return
        from .character_file_dialog import import_file
        got = import_file(self, self.db, self.current_campaign_id)
        if not got:
            return
        self.refresh_cast()
        plays = any(str(c).casefold() == got[0].casefold() for c in self.db.player_characters(self.current_campaign_id).values())
        self._notify_main(f"{got[0]}: " + ("the sheet is kept in Character history." if got[1] else "this sheet was kept already.") +
                          ("" if plays else " Nobody plays them yet: double-click a player to choose."))

    def on_campaign_selected(self, current, previous):
        if not current:
            return
        self.current_campaign_id = current.data(Qt.UserRole)
        if self.config.get("last_campaign_id") != self.current_campaign_id:   # v2.50.1: open on this one next time
            self.config["last_campaign_id"] = self.current_campaign_id
            from .config import save_config
            try:
                save_config(self.config)
            except OSError:
                self.logger.exception("Could not save the last campaign")
        campaign = self.db.get_campaign(self.current_campaign_id)
        self.campaign_heading.setText(f"{campaign['name']}  ·  {campaign['game_system'] or 'Game system not set'}")
        self.refresh_cast(); self.refresh_recordings()

    def add_campaign(self):
        dialog = CampaignDialog(self)
        if dialog.exec():
            name, system, description = dialog.values()
            cid = self.db.create_campaign(name, system, description)
            self.logger.info("Created campaign: %s", name)
            self.refresh_campaigns(cid)

    def edit_campaign(self):
        if not self.current_campaign_id:
            return
        cid = self.current_campaign_id   # v2.153: of this window, whatever is chosen when it closes
        dialog = CampaignDialog(self, self.db.get_campaign(cid))
        if dialog.exec():
            self.db.update_campaign(cid, *dialog.values())
            self.logger.info("Updated campaign: %s", dialog.values()[0])
            self.refresh_campaigns(self.current_campaign_id)

    def delete_campaign(self):
        if not self.current_campaign_id:
            return
        campaign = self.db.get_campaign(self.current_campaign_id)
        cid = self.current_campaign_id
        if self._card_busy() or self._queue_running:
            self._notify("Wait for the transcription or speaker identification to finish (or stop it) before deleting a campaign.")
            return
        mine = {r["id"] for r in self.db.recordings(cid)}
        if any(e.run["recording_id"] in mine for e in self._open_editors):
            QMessageBox.information(self, "Delete campaign", "A transcript of this campaign is open: close its editor, roll finder or other window first."); return
        # v2.149: it took every transcript along, Reviewed lines too, after one Yes that did not say so, and without a copy
        has = self.db.campaign_contents(cid)
        path = self.db.path.resolve()
        folder = Path(self.config.get("backups_dir", "backups")) / "deleted_campaigns"
        from .cleanup import size_text
        text = (f"Delete the campaign “{campaign['name']}”?\n\n"
                f"This deletes its {has['sessions']} session(s) with {has['versions']} transcript version(s)"
                + (f", {has['reviewed']:,} Reviewed line(s) among them" if has["reviewed"] else "")
                + ", the rolls, quotes, points and recaps, its campaign names, players and settings.\n\n"
                f"A copy of the whole database ({size_text(path.stat().st_size)}) is made first in:\n{folder}\n\n"
                "The audio files are NOT deleted. Obsidian notes already exported are not touched.")
        if QMessageBox.question(self, "Delete campaign", text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if has["versions"]:
            typed, ok = QInputDialog.getText(self, "Delete campaign", f"“{campaign['name']}” has {has['versions']} transcript version(s). Type DELETE to remove it "
                                             "(a copy is still made first).")
            if not ok or typed.strip() != "DELETE":
                self._notify("Nothing was deleted."); return
        try:
            import shutil
            from .run_checks import copy_db
            folder.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(folder).free < path.stat().st_size * 1.2:
                raise OSError("there is not enough room on the disk of that folder")
            safe = re.sub(r"[^A-Za-z0-9 ._-]+", "_", campaign["name"])[:60]
            target = folder / f"{safe}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite3"
            run_blocking_in_thread(copy_db, path, target, parent=self, label="Making a copy of the database first…")
        except Exception as exc:
            self.logger.exception("Copy before deleting campaign %s failed", cid)
            QMessageBox.critical(self, "Delete campaign", f"The copy could not be made, so nothing was deleted:\n{exc}"); return
        self.db.delete_campaign(cid)
        self.current_campaign_id = None
        self.logger.warning("Deleted campaign %s: %s; copy of the database: %s", campaign["name"], has, target)
        self.refresh_campaigns()
        self._notify(f"“{campaign['name']}” was deleted. The copy made first: {target}")

    def import_recordings(self):
        if not self.current_campaign_id:
            self._notify("Create or select a campaign first.")
            return
        extensions = " ".join("*" + x for x in self.config["allowed_extensions"])
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Import session recordings", "", f"Supported media ({extensions});;All files (*.*)"
        )
        if paths: self._import_paths(paths)

    def _import_paths(self, paths):
        added, duplicates, errors, new = 0, 0, [], []
        for path in paths:
            try:
                ok, _ = self.db.add_recording(self.current_campaign_id, path)
                if ok:
                    added += 1; new.append(path)
                    self.logger.info("Imported recording: %s", path)
                else:
                    duplicates += 1
            except Exception as exc:
                errors.append(f"{Path(path).name}: {exc}")
                self.logger.exception("Failed to import recording: %s", path)
        self.refresh_recordings()
        self.refresh_campaigns(self.current_campaign_id)
        self.refresh_jobs()
        if errors:
            QMessageBox.warning(self, "Import", f"Imported: {added}\nAlready imported: {duplicates}\n\nErrors:\n" + "\n".join(errors[:10]))
        else:
            self._notify(f"Imported {added} recording(s)." + (f" {duplicates} already imported." if duplicates else ""))
        if new:
            self._check_new_recordings(new)

    def _check_new_recordings(self, paths):
        """v2.83 (N157): a few seconds of listening to each new recording: damaged, silent, very quiet, cut off at the top or
        one-sided is said at once, not after an hour of transcribing. Nothing is refused or changed."""
        from .activity_log import result as log_result
        from .media import ffmpeg_executable
        from .recording_health import faults, measure, repairable
        exe = ffmpeg_executable()
        if not exe:
            return
        fixable = []
        def check():
            out = []
            for n, path in enumerate(paths, 1):
                step(f"{n} of {len(paths)}: {Path(path).name}")
                try:
                    m = measure(path, exe); out.append((Path(path).name, faults(m)))
                    if repairable(m):
                        fixable.append(path)
                except Exception as exc:   # a check that fails says nothing about the recording
                    out.append((Path(path).name, [])); self.logger.info("Recording check skipped | %s", exc)
            return out
        try:
            found = [(name, f) for name, f in run_blocking_in_thread(check, parent=self, label="Checking the recording…") if f]
        except Exception:
            self.logger.exception("Recording check failed"); return
        log_result("Recording check", f"{len(paths)} checked", f"{len(found)} with a fault")
        if found:
            log_result("Recording fault", *(f"{'; '.join(f)}" for _name, f in found))
            self._notify("⚠ Check before transcribing. " + " ".join(f"{name}: {'; '.join(f)}." for name, f in found))
        for path in fixable:
            self._offer_repair(path, exe, "; ".join(next((f for name, f in found if name == Path(path).name), [])))

    def _offer_repair(self, path, exe, fault):
        """v2.83: a recording FFmpeg can partly read: on Yes, a new file beside it with the sound that is left."""
        from .activity_log import result as log_result
        from .recording_health import repair, repaired_name
        name = Path(path).name
        if QMessageBox.question(self, "Repair recording", f"{name}: {fault}.\n\nFFmpeg can make a new file with all the sound that can still be read:\n"
                                f"{repaired_name(path).name}\nin the same folder, and add it to the list. Sound that is missing does not come back.\n\n"
                                "The original file is not changed. Make it?", QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
            return
        try:
            new, got = run_blocking_in_thread(repair, path, exe, parent=self, label="Making a repaired copy…")
        except Exception as exc:
            self.logger.exception("Repair failed"); new, got = None, str(exc)
        if new is None:
            log_result("Recording repair", "failed", got)
            self._notify(f"{name} could not be repaired: {got}. Nothing was changed. Copy it again from the phone or recorder it was made on."); return
        log_result("Recording repair", "made", f"{got:.0f} s")
        self.db.add_recording(self.current_campaign_id, str(new)); self.refresh_recordings(); self.refresh_jobs()
        self._notify(f"Repaired copy made and added: {new.name}, {int(got // 3600)}:{int(got % 3600 // 60):02d}:{int(got % 60):02d} long. "
                     f"The original is as it was; its session in the list can go (Delete recording…) once the copy sounds right.")

    # ---- columns start fitted to their text; dragging a header edge keeps that width from then on
    def _setup_resizable_columns(self, table, key):
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setStretchLastSection(True)
        header.setMinimumSectionSize(50)
        self._manual_columns = getattr(self, "_manual_columns", {})
        self._fitting = False
        self._manual_columns[key] = {}
        header.sectionResized.connect(lambda col, old, new, k=key: None if self._fitting else self._manual_columns[k].__setitem__(col, new))

    def _autofit_columns(self, table, key, max_width=420):
        manual = self._manual_columns.get(key, {})
        self._fitting = True
        try:
            table.resizeColumnsToContents()
            for col in range(table.columnCount()):
                if col in manual:
                    table.setColumnWidth(col, manual[col])
                elif table.columnWidth(col) > max_width:
                    table.setColumnWidth(col, max_width)
        finally:
            self._fitting = False

    @staticmethod
    def _hide_empty_column(table, column):
        table.setColumnHidden(column, not any(table.item(r, column) is not None and table.item(r, column).text().strip()
                                              for r in range(table.rowCount())))

    def _transcription_cell(self, rec_id, runs):
        """Gallery control for a recording's transcriptions: ◀ 2/3 ▶ steps the stats columns through them."""
        box = QWidget(); lay = QHBoxLayout(box); lay.setContentsMargins(2, 0, 2, 0); lay.setSpacing(2)
        prev_b, next_b = QToolButton(), QToolButton()
        prev_b.setText("◀"); next_b.setText("▶")
        label = QLabel("—"); label.setAlignment(Qt.AlignCenter)
        for b in (prev_b, next_b): b.setAutoRaise(True)
        prev_b.clicked.connect(lambda _=False, r=rec_id: self._step_stats(r, -1))
        next_b.clicked.connect(lambda _=False, r=rec_id: self._step_stats(r, 1))
        lay.addWidget(prev_b); lay.addWidget(label, 1); lay.addWidget(next_b)
        box.label, box.prev_b, box.next_b = label, prev_b, next_b
        prev_b.setEnabled(len(runs) > 1); next_b.setEnabled(len(runs) > 1)
        for w in (box, label):   # v2.58: a double-click on the ◀ 2/3 ▶ cell opens the editor like the rest of the row
            w.setProperty("rec_id", rec_id); w.installEventFilter(self)
        return box

    def _apply_stats_row(self, r, rec_id):
        """v2.66: the version picker and the three progress bars of one row, for the version the ◀ ▶ arrows show."""
        runs = self._run_stats.get(rec_id, [])
        pos = min(self._stats_pos.get(rec_id, 0), max(len(runs) - 1, 0))
        self._stats_pos[rec_id] = pos
        run = runs[pos] if runs else None
        cell, tip = "—", "No transcription yet"
        if run:
            cell = f"{pos+1}/{len(runs)}" + (" newest" if pos == 0 else "")
            tip = (f"Transcription {pos+1} of {len(runs)} · {run['model']} · {self._when(run['created_at'])}\n"
                   "Use the arrows to show the bars of another transcription.")
        widget = self.recording_table.cellWidget(r, COL_VERSION)
        if widget is not None:
            widget.label.setText(cell); widget.setToolTip(tip)
        pct, text, why = speakers_progress(run)
        if run and run["segments"]:   # v2.66: the voice samples figures moved here from their own column
            samples = run["samples"]
            why += f"\nVoice samples: {share(samples, run['segments'])}% ({samples}/{run['segments']} lines)."
            why += "\n" + self._progress_text(run)[1]
        meta = getattr(self, "_run_meta", {})
        gaps = gaps_progress(meta.get(GAP_PROGRESS_KEY.format(run["id"]))) if run else (None, "—", "Not transcribed yet.")
        rolls = rolls_progress(meta.get(ROLL_PROGRESS_KEY.format(run["id"]))) if run else (None, "—", "Not transcribed yet.")
        check = check_progress(meta.get(STATE_KEY.format(run["id"]))) if run else (None, "—", "Not transcribed yet.")   # v2.101
        for col, (p, t, w) in ((COL_SPEAKERS, (pct, text, why)), (COL_GAPS, gaps), (COL_ROLLS, rolls), (COL_CHECK, check)):
            self._set_bar(r, col, p, t, w)

    @staticmethod
    def _when(stamp):
        """v2.66: "2026-10-31T14:05:00" -> "31 Oct 2026 14:05"."""
        text = str(stamp or "")
        day = format_day(text)
        clock = text[11:16] if len(text) >= 16 and text[10] in "T " else ""
        return (day + (f" {clock}" if clock else "")) if day else text[:16]

    def _bar_cell(self):
        """v2.66: a progress bar in a cell. Clicks and the tooltip go to the table under it, so selecting a row and
        double-clicking to open the editor work on the bars as anywhere else in the row."""
        bar = QProgressBar(); bar.setRange(0, 100); bar.setTextVisible(True); bar.setAlignment(Qt.AlignCenter)
        bar.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        bar.setMaximumHeight(18); bar.setMinimumWidth(90)
        holder = QWidget(); lay = QHBoxLayout(holder); lay.setContentsMargins(3, 2, 3, 2); lay.addWidget(bar)
        holder.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        holder.bar = bar
        return holder

    def _set_bar(self, r, col, pct, text, tip):
        holder = self.recording_table.cellWidget(r, col)
        item = self.recording_table.item(r, col)
        if item is not None:
            item.setText(""); item.setToolTip(tip); item.setData(Qt.UserRole + 1, -1 if pct is None else pct)
        if holder is None:
            return
        bar = holder.bar
        bar.setValue(0 if pct is None else pct)
        bar.setFormat(text)   # no %p / %v / %m in these texts, so a "%" shows as it is
        bar.setEnabled(pct is not None)   # greyed: "not opened", not transcribed
        # half-clear fill so the figure stays readable on light and dark themes; green when all done
        fill = "rgba(35,134,54,150)" if pct == 100 else "rgba(88,166,255,110)"
        bar.setStyleSheet("QProgressBar { border: 1px solid #8b949e; border-radius: 3px; text-align: center; }"
                          f"QProgressBar::chunk {{ background: {fill}; border-radius: 2px; }}")

    def _step_stats(self, rec_id, direction):
        runs = self._run_stats.get(rec_id, [])
        if len(runs) < 2: return
        self._stats_pos[rec_id] = (self._stats_pos.get(rec_id, 0) + direction) % len(runs)
        for r in range(self.recording_table.rowCount()):
            item = self.recording_table.item(r, 0)
            if item is not None and item.data(RECORDING_ID_ROLE) == rec_id:
                self._apply_stats_row(r, rec_id); break
        self._update_session_panel()

    def refresh_recordings(self):
        # v2.31.2: the list is rebuilt from scratch, so remember which recordings were selected (by id,
        # not row number) and where the list was scrolled, and put both back afterwards.
        keep_ids = self._selected_recording_ids() if self.recording_table.rowCount() else []
        current_id = self.selected_recording_id() if self.recording_table.rowCount() else None
        scroll = self.recording_table.verticalScrollBar().value()
        self._rebuild_recordings()
        if keep_ids:
            self._select_recordings(keep_ids)
            for r in range(self.recording_table.rowCount()):
                item = self.recording_table.item(r, 0)
                if item is not None and item.data(RECORDING_ID_ROLE) == current_id:
                    model = self.recording_table.selectionModel()
                    model.setCurrentIndex(self.recording_table.model().index(r, 0), QItemSelectionModel.NoUpdate)
                    break
        self.recording_table.verticalScrollBar().setValue(scroll)
        self._update_recording_queue_controls()

    def _rebuild_recordings(self):
        self._run_stats = {}; self._stats_pos = getattr(self, "_stats_pos", {}); self._run_meta = {}
        self.recording_table.setRowCount(0)
        if not self.current_campaign_id:
            self._update_empty_hint()
            return
        recs = self.db.recordings(self.current_campaign_id)
        for row in recs:
            self._run_stats[row["id"]] = self.db.run_stats_list(row["id"])
        # v2.66: the gaps and rolls figures are saved when Suggested ranges / the roll finder close: read, not worked out
        run_ids = [run["id"] for runs in self._run_stats.values() for run in runs]
        if run_ids and hasattr(self.db, "meta_many"):
            self._run_meta = self.db.meta_many([ROLL_PROGRESS_KEY.format(i) for i in run_ids] + [GAP_PROGRESS_KEY.format(i) for i in run_ids]
                                              + [STATE_KEY.format(i) for i in run_ids])
        recs = self._sorted_recordings(recs)
        counted = any(k.startswith(STATE_KEY.format("")) for k in self._run_meta)   # v2.101: the column only once Check session was used
        self.recording_table.setColumnHidden(COL_CHECK, not counted)
        for row in recs:
            r = self.recording_table.rowCount()
            self.recording_table.insertRow(r)
            keys = row.keys()
            title = shown_title(row["display_title"] if "display_title" in keys else "", row["filename"])
            played = format_day(row["played_on"]) if "played_on" in keys else ""
            values = {COL_TITLE: title, COL_PLAYED: played or "—", COL_SIZE: f"{row['file_size'] / (1024 * 1024):.1f} MB",
                      COL_IMPORTED: format_day(row["imported_at"]) or str(row["imported_at"] or "")[:10],
                      COL_ERROR: row["last_error"] or ""}
            for c in range(len(RECORDING_COLUMNS)):
                self.recording_table.setItem(r, c, QTableWidgetItem(str(values.get(c, ""))))
            self.recording_table.item(r, COL_TITLE).setToolTip(f"{title}\nFile: {row['filename']}\n{row['original_path']}")
            self.recording_table.item(r, COL_PLAYED).setToolTip("Right-click → Set played-on date… to change it.")
            late = played_too_late(row["played_on"], row["file_modified"]) if played else None
            if late:   # v2.99: marked only, never changed by itself
                item = self.recording_table.item(r, COL_PLAYED)
                item.setText("⚠ " + played)
                item.setToolTip(f"This date cannot be right: the recording was already finished on {format_day(row['file_modified'])}, "
                                f"so it was probably played on {format_day(late)}. Select the session and press the ✓ button "
                                "under the list to take that date, or right-click → Set played-on date….")
            if not played and likely_day(row["file_modified"]):   # v2.67: the file's date, grey, as a suggestion
                item = self.recording_table.item(r, COL_PLAYED)
                item.setText(format_day(likely_day(row["file_modified"])) + "?"); item.setForeground(QColorGrey())
                item.setToolTip("Suggested from the file's date (not saved). Select the session and press ✓ Use this date, "
                                "or right-click → Set played-on date…. The file is never renamed.")
            self.recording_table.item(r, COL_IMPORTED).setToolTip(f"Imported {self._when(row['imported_at'])}")
            self.recording_table.setCellWidget(r, COL_VERSION, self._transcription_cell(row["id"], self._run_stats[row["id"]]))
            for col in BAR_COLUMNS:
                self.recording_table.setCellWidget(r, col, self._bar_cell())
            # The row's recording id travels with the row, so sorting or a refresh can never
            # make a selected row point at a different recording.
            self.recording_table.item(r, 0).setData(RECORDING_ID_ROLE, row["id"])
            self._apply_stats_row(r, row["id"])
        self._hide_empty_column(self.recording_table, COL_ERROR)   # v2.50.1: Error only when a recording has one
        self._autofit_columns(self.recording_table, "recordings")
        self.recording_table.setColumnWidth(COL_VERSION, max(self.recording_table.columnWidth(COL_VERSION), 130))
        for col in BAR_COLUMNS:
            self.recording_table.setColumnWidth(col, max(self.recording_table.columnWidth(col), 120))
        self._update_empty_hint()

    # ---- v2.66: the Selected session panel ----
    def _build_session_panel(self):
        """v2.67: a strip under the list: the session's title, played-on date, file and version on the left, its six
        buttons in a row on the right."""
        from PySide6.QtWidgets import QStackedWidget
        panel = QGroupBox("Selected session"); outer = QVBoxLayout(panel); outer.setContentsMargins(8, 4, 8, 6)
        self.session_stack = QStackedWidget(); outer.addWidget(self.session_stack)
        self.session_hint = tone(QLabel("Pick a session in the list above"), "dim")
        self.session_hint.setAlignment(Qt.AlignCenter)
        self.session_stack.addWidget(self.session_hint)
        page = QWidget(); row = QHBoxLayout(page); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(10)
        info = QVBoxLayout(); info.setSpacing(1)
        self.session_title_label = QLabel(); self.session_title_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        self.session_played_label = QLabel(); self.session_file_label = tone(QLabel(), "dim")
        self.session_version_label = tone(QLabel(), "dim")
        self.session_file_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.played_accept_btn = QToolButton(); self.played_accept_btn.setText("✓ Use this date")
        self.played_accept_btn.setToolTip("Save the file's date as the day this session was played (right-click → Set "
                                          "played-on date… to pick another day). The file itself is never renamed.")
        self.played_accept_btn.clicked.connect(self.accept_suggested_played_on)
        played_row = QHBoxLayout(); played_row.setSpacing(6)
        played_row.addWidget(self.session_played_label); played_row.addWidget(self.played_accept_btn); played_row.addStretch()
        info.addWidget(self.session_title_label); info.addLayout(played_row)
        detail = QHBoxLayout(); detail.setSpacing(14)
        detail.addWidget(self.session_file_label); detail.addWidget(self.session_version_label); detail.addStretch()
        info.addLayout(detail)
        self.session_next_label = QLabel(); self.session_next_label.setTextFormat(Qt.RichText)   # v2.83
        self.session_next_label.linkActivated.connect(self._do_next_step); info.addWidget(self.session_next_label)
        row.addLayout(info, 1)
        self.roll_finder_btn = QPushButton("🎲 Roll finder")
        self.roll_finder_btn.setToolTip("Open the roll finder of the transcript version shown. The editor stays off the screen: Show the editor in the roll finder brings it up.")
        self.roll_finder_btn.clicked.connect(self.open_roll_finder)
        self.points_btn = QPushButton("📜 What happened")   # v2.142: these two in the place of Suggested ranges, which is work on the transcript itself
        self.points_btn.setToolTip("The session as points in order, to keep, change or dismiss, without the editor. Made from the session's most Reviewed version.")
        self.points_btn.clicked.connect(self.open_points)
        self.summary_btn = QPushButton("📊 Session summary")
        self.summary_btn.setToolTip("The figures of the transcript version shown: stats, fights, damage, awards and luck, counted from its rolls. The rolls are found first, "
                                    "which takes a few seconds.")
        self.summary_btn.clicked.connect(self.open_session_summary)
        self.panel_diarize_btn = QPushButton("🗣 Identify speakers")
        self.panel_diarize_btn.setToolTip("Identify speakers in the newest transcript version of this session, through the queue. "
                                          "Reviewed lines are kept and used to recognise voices.")
        self.panel_diarize_btn.clicked.connect(lambda: self.process_selected("diarize"))
        self.panel_transcribe_btn = QPushButton("🎙 Transcribe")
        self.panel_transcribe_btn.setToolTip("Transcribe this session with Whisper, through the queue. Each run is saved as a new "
                                             "transcript version; earlier versions are kept.")
        self.panel_transcribe_btn.clicked.connect(lambda: self.process_selected("transcribe"))
        buttons = QGridLayout(); buttons.setSpacing(4)
        for n, b in enumerate((self.view_transcript_btn, self.roll_finder_btn, self.points_btn, self.summary_btn, self.panel_diarize_btn,
                               self.panel_transcribe_btn, self.compare_versions_btn)):
            buttons.addWidget(b, n // 4, n % 4)
            QTimer.singleShot(0, b, lambda b=b: b.setMinimumWidth(b.sizeHint().width()))   # never cut off: the words beside them give way
        for label in (self.session_file_label, self.session_version_label, self.session_next_label):
            label.setMinimumWidth(40)
        row.addLayout(buttons)
        self.session_stack.addWidget(page)
        panel.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        return panel

    def _update_session_panel(self):
        if not hasattr(self, "session_stack"):
            return
        ids = self._selected_recording_ids()
        rid = self.selected_recording_id() if ids else None
        if rid is None and ids:
            rid = ids[0]
        rec = self.db.get_recording(rid) if rid else None
        # v2.68: with no session picked the strip is one line (like the folded queue), so the list gets the room
        box = self.session_stack.parentWidget()
        if not rec:
            self.session_stack.setCurrentIndex(0)
            if box is not None: box.setVisible(False)   # v2.72: hidden with nothing picked (it was one line)
            return
        if box is not None: box.setVisible(True)
        self.session_stack.setCurrentIndex(1)
        keys = rec.keys()
        title = shown_title(rec["display_title"] if "display_title" in keys else "", rec["filename"])
        self.session_title_label.setText(title + (f"  (+{len(ids) - 1} more selected)" if len(ids) > 1 else ""))
        played = format_day(rec["played_on"]) if "played_on" in keys else ""
        late = played_too_late(rec["played_on"], rec["file_modified"]) if played else None   # v2.99
        suggested = format_day(late or "") if played else format_day(likely_day(rec["file_modified"]))
        if late:
            self.session_played_label.setText(f"⚠ Played on {played}?  The recording was already finished on "
                                              f"{format_day(rec['file_modified'])}.")
            self.session_played_label.setStyleSheet("")
        elif played:
            self.session_played_label.setText(f"Played on {played}"); self.session_played_label.setStyleSheet("")
        elif suggested:   # v2.67: the file's date as a grey suggestion you can accept
            self.session_played_label.setText(f"Played on {suggested}?  (the file's date)")
            tone(self.session_played_label, "dim")
        else:
            self.session_played_label.setText("Played on: not set"); tone(self.session_played_label, "dim")
        self.played_accept_btn.setVisible(bool(suggested))
        self.played_accept_btn.setText(f"✓ Use {suggested}" if late else "✓ Use this date")
        self._played_shown = rid
        from .session_level import levels_of   # v2.82
        level, set_on = levels_of(self.db, self.current_campaign_id).get(rid, (None, None))
        if level:
            self.session_played_label.setText(self.session_played_label.text() + f"  ·  level {level}" + ("" if set_on == rid else " (carried on)"))
        self.session_played_label.setToolTip("Right-click the session → Set played-on date… or Set level at the start… to change it."
                                             + ("\nCarried on: the level was set on an earlier session." if level and set_on != rid else ""))
        self.session_file_label.setText(f"File: {rec['filename']}"); self.session_file_label.setToolTip(rec["original_path"])
        runs = getattr(self, "_run_stats", {}).get(rid, [])
        if runs:
            pos = min(getattr(self, "_stats_pos", {}).get(rid, 0), len(runs) - 1)
            run = runs[pos]
            self.session_version_label.setText(f"Version {pos + 1} of {len(runs)}" + (" (newest)" if pos == 0 else "")
                                               + f" · {run['model']} · {self._when(run['created_at'])}")
        else:
            self.session_version_label.setText("Not transcribed yet: press 🎙 Transcribe.")
        for b in (self.roll_finder_btn, self.points_btn, self.summary_btn, self.panel_diarize_btn):
            b.setEnabled(bool(runs))
        self.panel_transcribe_btn.setEnabled(True)
        try:
            self._show_next_steps(rid, runs[min(getattr(self, "_stats_pos", {}).get(rid, 0), len(runs) - 1)] if runs else None)
        except Exception:
            self.session_next_label.setText(""); self.logger.debug("Next step not worked out", exc_info=True)

    def _show_next_steps(self, rid, run):
        """v2.83: "Next: …" under the session: the first thing left to do is a link, the others are listed on hover."""
        from html import escape
        from .session_list import ROLL_PROGRESS_KEY, next_steps
        from .theme import palette_link
        missed = rolls = None
        if run:
            try:
                missed = json.loads(self.db.meta_get(f"missed_speech|{run['id']}") or "null")
            except ValueError:
                pass
            rolls = self.db.meta_get(ROLL_PROGRESS_KEY.format(run["id"]))
        steps = next_steps(run, missed, self.db.session_points(rid), rolls)
        key, text, why = steps[0]
        self.session_next_label.setText(f'Next: <a href="{key}" style="color:{palette_link()}">{escape(text)}</a>'
                                        + (f"  ·  then {escape(steps[1][1])}" if len(steps) > 1 else ""))
        self.session_next_label.setToolTip("\n".join(f"{n}. {t[:1].upper()}{t[1:]}: {w}" for n, (_k, t, w) in enumerate(steps, 1)))

    def _do_next_step(self, key):
        from .activity_log import result as log_result
        log_result("Next step", key)
        if key == "transcribe":
            self.process_selected("transcribe"); return
        if key == "speakers":
            self.process_selected("diarize"); return
        if key == "export":
            self.export_campaign(); return
        if key in ("points", "rolls"):   # v2.141: without the editor
            self._open_beside(*self._run_for_selected(), lambda e: e.points_window() if key == "points" else e.roll_finder()); return
        editor = self._editor_for_selected()
        if editor is None:
            return
        def lines():
            editor.speaker_filter.setCurrentIndex(editor.speaker_filter.findData("check:first")); editor.apply_speaker_filter()
        QTimer.singleShot(0, editor, {"missed": editor.missed_speech}.get(key, lines))

    def accept_suggested_played_on(self):
        """v2.67: save the file's date as the played-on date of the selected session(s) that have none. v2.99: a date later
        than the file is replaced only for the session the strip names (the button says the new date)."""
        ids = self._selected_recording_ids()
        saved = 0
        shown = getattr(self, "_played_shown", None)
        rec = self.db.get_recording(shown) if shown in ids else None
        late = played_too_late(rec["played_on"], rec["file_modified"]) if rec else None
        if late:
            was = rec["played_on"]
            self.db.set_recording_played_on(shown, late)
            self.refresh_recordings()
            from .activity_log import result as log_result
            log_result("Played-on date", "later than the file, corrected")
            self._notify(f"Played on {format_day(late)} (it said {format_day(was)}). Right-click → Set played-on date… to change it.")
            return
        for rid in ids:
            rec = self.db.get_recording(rid)
            if rec and not (rec["played_on"] or "") and likely_day(rec["file_modified"]):
                self.db.set_recording_played_on(rid, likely_day(rec["file_modified"])); saved += 1
        if saved:
            self.refresh_recordings()
            self._notify(f"Played-on date saved from the file's date for {saved} session(s).")

    def _run_for_selected(self):
        """(the version the ◀ ▶ arrows show, its recording), or (None, …)."""
        rid, runs = self._runs_for_selected()
        if not runs:
            return None, rid
        stats = getattr(self, "_run_stats", {}).get(rid) or []
        pos = getattr(self, "_stats_pos", {}).get(rid, 0)
        shown = stats[pos]["id"] if 0 <= pos < len(stats) else None
        return next((r for r in runs if r["id"] == shown), runs[0]), rid

    def _open_beside(self, run, rid, window):
        """v2.141: window(editor) of a version without its editor on screen: an open editor stays where it is, else one is made that is not shown and closes
        with its last window (TranscriptEditor.keep_out_of_sight)."""
        if run is None:
            return
        editor = next((e for e in self._open_editors if e.run["id"] == run["id"]), None)
        phone = getattr(getattr(self, "_phone", None), "desk", None)
        if editor is not None and phone is not None and phone.hand_over(run["id"]):   # the phone opened it, and would close it when it goes on
            editor.hide(); editor.keep_out_of_sight()
        if editor is None:
            draft = self._unsaved_draft(run['id'])   # it asks what to do with edits not saved
            editor = self._show_editor(run, rid, hidden=not draft)
        if editor is not None:
            QTimer.singleShot(0, editor, lambda: window(editor))

    def _editor_for_selected(self):
        """The editor of the version the ◀ ▶ arrows show (opened, or the open one brought forward), or None."""
        run, rid = self._run_for_selected()
        if run is None:
            return None
        open_one = next((e for e in self._open_editors if e.run["id"] == run["id"]), None)
        if open_one is not None:
            open_one.showNormal() if open_one.isMinimized() else open_one.show()
            open_one.raise_(); open_one.activateWindow()
            return open_one
        return self._show_editor(run, rid)

    def open_roll_finder(self):
        self._open_beside(*self._run_for_selected(), lambda e: e.roll_finder())

    def open_session_summary(self):
        """v2.142: the Session summary by itself, of the version shown."""
        self._open_beside(*self._run_for_selected(), lambda e: e.session_summary())

    def rename_selected_session(self):
        rid = self.selected_recording_id()
        rec = self.db.get_recording(rid) if rid else None
        if not rec:
            self._notify("Select a session first."); return
        current = shown_title(rec["display_title"], rec["filename"])
        text, ok = QInputDialog.getText(self, "Rename session", f"Title for {rec['filename']}\n(leave it empty to make it from the "
                                        "file name again; the file itself is not renamed):", QLineEdit.Normal, current)
        if not ok:
            return
        text = " ".join(text.split())
        self.db.set_recording_title(rid, "" if text == default_title(rec["filename"]) else text)
        self.logger.info("Session renamed: %s -> %s", rec["filename"], text or "(from the file name)")
        self.refresh_recordings()
        self._notify(f"Session title: {shown_title(text, rec['filename'])}")

    def set_selected_played_on(self):
        rid = self.selected_recording_id()
        rec = self.db.get_recording(rid) if rid else None
        if not rec:
            self._notify("Select a session first."); return
        from PySide6.QtWidgets import QDateEdit
        from PySide6.QtCore import QDate
        dlg = QDialog(self); dlg.setWindowTitle("Played on")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(f"The day {shown_title(rec['display_title'], rec['filename'])} was played:"))
        edit = QDateEdit(); edit.setCalendarPopup(True); edit.setDisplayFormat("d MMM yyyy")
        start = parse_day(rec["played_on"]) or likely_day(rec["file_modified"]) or datetime.now().date().isoformat()
        edit.setDate(QDate.fromString(start, "yyyy-MM-dd"))
        lay.addWidget(edit)
        made = parse_day(rec["file_modified"])
        if made:   # v2.99: said at once when the day picked is later than the recording itself
            warn = QLabel(); warn.setWordWrap(True); lay.addWidget(warn)
            def check(_day=None):
                late = played_too_late(edit.date().toString("yyyy-MM-dd"), rec["file_modified"])
                warn.setText(f"⚠ The recording was already finished on {format_day(made)}: probably played on {format_day(late)}."
                             if late else f"The recording was finished on {format_day(made)}.")
            edit.dateChanged.connect(check); check(); dlg._date_note = warn
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        clear = buttons.addButton("No date", QDialogButtonBox.ResetRole)
        chosen = {"clear": False}
        clear.clicked.connect(lambda: (chosen.__setitem__("clear", True), dlg.accept()))
        buttons.accepted.connect(dlg.accept); buttons.rejected.connect(dlg.reject)
        lay.addWidget(buttons)
        dlg._date_edit = edit   # for tests
        if dlg.exec() != QDialog.Accepted:
            return
        day = "" if chosen["clear"] else edit.date().toString("yyyy-MM-dd")
        self.db.set_recording_played_on(rid, day)
        self.refresh_recordings()
        self._notify(f"Played on {format_day(day)}." if day else "Played-on date cleared.")

    def set_selected_level(self):
        """v2.82: the level at the start of the selected session(s), by hand: level-ups are not always said."""
        ids = self._selected_recording_ids() or [i for i in (self.selected_recording_id(),) if i]
        if not ids:
            self._notify("Select a session first."); return
        from .activity_log import result
        from .session_level import LEVEL_KEY, levels_of
        now = levels_of(self.db, self.current_campaign_id).get(ids[0], (None, None))[0]
        level, ok = QInputDialog.getInt(self, "Level at the start", "The characters' level when "
                                        + ("this session" if len(ids) == 1 else f"these {len(ids)} sessions") + " started.\n"
                                        "It holds for the sessions after it, until you set another.\n0 = not set here.", now or 0, 0, 20)
        if not ok:
            return
        for rid in ids:
            self.db.meta_set(LEVEL_KEY.format(rid), level or "")
        result("Session level", f"sessions={len(ids)}", f"level={level}" if level else "cleared")
        self.refresh_recordings()
        self._notify(f"Level at the start: {level}. It holds for the sessions after it until you set another." if level else "Level cleared.")

    # ---- v2.66: the processing queue folds to one line while nothing is queued or running ----
    def _set_queue_folded(self, folded):
        if not hasattr(self, "_queue_panel") or folded == self._queue_folded:
            return
        if folded:
            sizes = self._right_split.sizes()
            if len(sizes) == 2 and sizes[1] > 60:
                self._queue_open_sizes = sizes
        for w in self._queue_body:
            w.setVisible(not folded)
        self._queue_folded = folded
        self.queue_toggle.setText("▸" if folded else "▾")
        if folded:
            h = max(self.queue_summary.sizeHint().height(), self.clear_queue_btn.sizeHint().height()) + 6
            self._queue_panel.setMinimumHeight(h); self._queue_panel.setMaximumHeight(h)
        else:
            self._queue_panel.setMaximumHeight(16777215); self._queue_panel.setMinimumHeight(130)
            self._right_split.setSizes(self._queue_open_sizes)

    def _toggle_queue_panel(self):
        opening = self._queue_folded
        self._queue_user_open = opening
        self._set_queue_folded(not opening)

    def _queue_has_work(self, tasks):
        return any(t["stage"] in ("Queued", "Running") for t in tasks) or self._audio_worker_running()

    def _update_queue_selection_controls(self):
        # Reordering is available directly on each queued task row.
        return

    def _update_recording_queue_controls(self):
        if not hasattr(self,"queue_transcribe_btn"): return
        selected=bool(self.recording_table.selectionModel().selectedRows()) or self.recording_table.currentRow()>=0
        for button in (self.queue_transcribe_btn,self.queue_diarize_btn,self.queue_both_btn): button.setEnabled(selected)
        if hasattr(self,"compare_versions_btn"):
            rid=self.selected_recording_id() if selected else None
            versions=len(getattr(self,"_run_stats",{}).get(rid,[])) if rid else 0
            for button in (self.compare_versions_btn,self.delete_version_btn,self.import_review_btn): button.setEnabled(versions>1)
            # v2.46: every button that works on the selected recording is greyed out until one is selected (and, for the
            # ones that need a transcript, until it has one)
            for button in (self.delete_recording_btn,self.move_up_btn,self.move_down_btn): button.setEnabled(selected)
            for button in (self.view_transcript_btn,self.diarize_btn,self.last_recheck_btn): button.setEnabled(versions>=1)
            self.view_transcript_btn.setToolTip(("Open the transcript version the ◀ ▶ arrows show for the selected recording in the "
                                                 "editor. Hold Shift while clicking to choose from a list.") if versions else
                                                ("Select a recording first." if not rid else "This recording has no transcript yet: Transcribe it first."))
        self._update_session_panel()   # v2.66

    def refresh_jobs(self):
        tasks=self.db.queued_processing_tasks(True)
        count=lambda stage: sum(1 for task in tasks if task["stage"]==stage)
        self.queue_summary.setText(f"Processing queue: {count('Queued')} queued · {count('Running')} running · {count('Failed')} failed")
        self.jobs_table.setRowCount(0)
        for task in tasks:
            r=self.jobs_table.rowCount(); self.jobs_table.insertRow(r)
            label={"transcribe":"Whisper transcription","diarize":"Speaker identification"}.get(task["task_type"],task["task_type"])
            stage=task["stage"]
            if stage=="Running" and task["id"]==getattr(self,"_queue_active_task_id",None) and task["task_type"]=="transcribe" and self._last_saved_progress>=0:
                stage=f"Running {self._last_saved_progress}%"   # v2.50: the percentage, as the transcription goes
            values=[task["campaign_name"],task["filename"],f"Task · {label} · {stage}",task["last_error"] or ""]
            for c,value in enumerate(values): self.jobs_table.setItem(r,c,QTableWidgetItem(str(value)))
            self.jobs_table.item(r,0).setData(Qt.UserRole,task["id"])
            order_widget=QWidget(); order_layout=QHBoxLayout(order_widget); order_layout.setContentsMargins(2,0,2,0); order_layout.setSpacing(2)
            up_btn=QPushButton("↑"); up_btn.setFixedWidth(28); up_btn.setToolTip("Move this queued task earlier")
            down_btn=QPushButton("↓"); down_btn.setFixedWidth(28); down_btn.setToolTip("Move this queued task later")
            movable=task["stage"]=="Queued"
            up_btn.setEnabled(movable); down_btn.setEnabled(movable)
            up_btn.clicked.connect(lambda checked=False,tid=task["id"]: self._move_task_id(tid,-1))
            down_btn.clicked.connect(lambda checked=False,tid=task["id"]: self._move_task_id(tid,1))
            order_layout.addWidget(up_btn); order_layout.addWidget(down_btn)
            # v2.50: take one task out of the queue (queued or failed; a running one is stopped with ■ Stop now)
            rm_btn=QPushButton("✕"); rm_btn.setFixedWidth(28); rm_btn.setToolTip("Remove this task from the queue (the recording is not touched)")
            rm_btn.setEnabled(task["stage"] in ("Queued","Failed"))
            rm_btn.clicked.connect(lambda checked=False,tid=task["id"]: self._remove_task_id(tid))
            order_layout.addWidget(rm_btn)
            self.jobs_table.setCellWidget(r,4,order_widget)
        self._hide_empty_column(self.jobs_table, 3)   # v2.50.1: Last error only when there is one
        self._autofit_columns(self.jobs_table, "jobs")
        self._update_queue_selection_controls()
        # v2.66: open when a task starts; fold again when nothing is queued or running (unless you opened it yourself)
        if self._queue_has_work(tasks):
            self._queue_user_open = False
            self._set_queue_folded(False)
        elif not getattr(self, "_queue_user_open", False):
            self._set_queue_folded(True)

    def _remove_task_id(self,task_id):
        if self.db.remove_processing_task(task_id):
            self.logger.info("Removed queued task %s",task_id); self.refresh_jobs()

    def _jobs_menu(self,pos):
        """v2.50: right-click a queued task: move it or remove it."""
        row=self.jobs_table.rowAt(pos.y()); item=self.jobs_table.item(row,0) if row>=0 else None
        task_id=item.data(Qt.UserRole) if item else None
        if not task_id: return
        from PySide6.QtWidgets import QMenu
        menu=QMenu(self); up=menu.addAction("Move earlier"); down=menu.addAction("Move later"); menu.addSeparator()
        rm=menu.addAction("Remove from queue")
        chosen=menu.exec(self.jobs_table.viewport().mapToGlobal(pos))
        if chosen is rm: self._remove_task_id(task_id)
        elif chosen is up: self._move_task_id(task_id,-1)
        elif chosen is down: self._move_task_id(task_id,1)

    def eventFilter(self,obj,event):
        """v2.50: clicking empty space in the recordings list (or Esc) clears the selection."""
        try:
            from PySide6.QtCore import QEvent
            table=getattr(self,"recording_table",None)
            if table is not None and event.type()==QEvent.MouseButtonDblClick and obj is not table.viewport() and obj.property("rec_id"):
                # v2.58: the version cell is a widget of its own, so the table never saw this double-click
                rid=obj.property("rec_id")
                for r in range(table.rowCount()):
                    item=table.item(r,0)
                    if item is not None and item.data(RECORDING_ID_ROLE)==rid:
                        table.setCurrentCell(r,0); table.selectRow(r); break
                self._update_recording_queue_controls()
                if self.view_transcript_btn.isEnabled():
                    self.view_selected_transcript()
                return True
            if table is not None and obj is table.viewport() and event.type()==QEvent.MouseButtonPress:
                if not table.indexAt(event.position().toPoint()).isValid():
                    self._clear_recording_selection()
            elif table is not None and obj is table and event.type()==QEvent.KeyPress and event.key()==Qt.Key_Escape:
                self._clear_recording_selection(); return True
        except Exception:
            pass
        return super().eventFilter(obj,event)

    def _clear_recording_selection(self):
        self.recording_table.clearSelection()
        self.recording_table.setCurrentCell(-1,-1)
        self._update_recording_queue_controls()

    def _move_task_id(self,task_id,direction):
        if self.db.move_processing_task(task_id,direction): self.refresh_jobs()

    def pause_processing_queue(self):
        if not self._queue_running:
            if self.transcription_worker is not None:  # the queue was stopped, its transcription still runs
                self.toggle_transcription_pause(); return
            self._notify("Nothing is running to pause."); return
        self._queue_paused=not self._queue_paused
        self.pause_queue_btn.setText("Resume queue" if self._queue_paused else "Pause queue")
        self.statusBar().showMessage("Queue paused after current task" if self._queue_paused else "Queue resumed",8000)
        if not self._queue_paused and not self._queue_active_task_id: QTimer.singleShot(0,self._start_next_processing_task)

    def stop_everything_now(self):
        """Stop the queue and, if a transcription is running (queued or started by hand), stop it and save what is done."""
        diarizing = self.diarization_worker is not None
        if not self._queue_running and self.transcription_worker is None and not diarizing and not getattr(self, "_start_queue_when_idle", False):
            self._notify("Nothing is running.")
            return
        if self.transcription_worker is not None:
            self._queue_held = True   # while the question is open the next task does not begin
            try:
                stop = self.stop_transcription()
            finally:
                self._queue_held = False
            if not stop:   # v2.153: No stops nothing, the queue neither
                if self._queue_running and not self._queue_active_task_id:
                    QTimer.singleShot(0, self._start_next_processing_task)
                self._start_queue_if_waiting(); return
        self.stop_processing_queue()
        if self.diarization_worker is not None:   # v2.50.1: speaker identification can be stopped
            self.cancel_diarization()

    def cancel_diarization(self):
        if self.diarization_worker is None:
            return
        self.diarization_worker.cancel()
        step = getattr(self, "_follow_title", "")
        self._diarization_status_text = f"Stopping {step or 'speaker identification'}…"
        self.statusBar().showMessage(f"Stopping {step} at the next piece (what Identify speakers did is kept)…" if step else
                                     "Stopping speaker identification at the next step (nothing is saved)…")

    def _close_diarization_progress(self):
        dialog = getattr(self, "diarization_progress", None)
        if dialog is not None:
            dialog.end(not self._diarization_last_error)
            self.diarization_progress = None

    def on_diarization_cancelled(self, run_id):
        self._close_diarization_progress()
        self._diarization_cancelled = True
        self._diarization_status_text = "Speaker identification stopped · the transcript was not changed"
        self.logger.info("Speaker identification stopped by the user for run %s", run_id)
        self._notify(self._diarization_status_text)

    def stop_processing_queue(self):
        self._queue_running=False; self._queue_paused=False; self._start_queue_when_idle=False   # v2.153: nor does what waited start by itself
        self.pause_queue_btn.setText("Pause queue"); self.start_queue_btn.setEnabled(True)
        self.statusBar().showMessage("Queue stopped · current task, if any, will finish; pending tasks are retained",10000)

    def _selected_recording_ids(self):
        rows=sorted({index.row() for index in self.recording_table.selectionModel().selectedRows()})
        if not rows and self.recording_table.currentRow()>=0: rows=[self.recording_table.currentRow()]
        ids=[]
        for row in rows:
            item=self.recording_table.item(row,0)
            if item is not None and item.data(RECORDING_ID_ROLE): ids.append(item.data(RECORDING_ID_ROLE))
        return ids

    def queue_selected(self, mode):
        ids=self._selected_recording_ids()
        if not ids:
            self._notify("Select one or more recordings first."); return
        try:
            added=0; already=0; changed=0
            keep=self._ask_before_queueing(ids) if mode!="diarize" else {}
            if keep is None: return
            for rid in ids:
                for kind in (("transcribe",) if mode=="transcribe" else ("diarize",) if mode=="diarize" else ("transcribe","diarize")):
                    if self.db.add_processing_task(rid,kind,keep.get(rid) if kind=="transcribe" else None): added+=1
                    else:
                        already+=1   # v2.50: the same task is already queued or running
                        changed+=kind=="transcribe" and self.db.change_keep_reviewed(rid,keep.get(rid))
            self.logger.info("Queued %s processing task(s) for %s recording(s); %s already queued", added, len(ids), already)
            if already:
                self._notify(f"{already} task(s) were already queued or running, so they were not added again."+(f" Your answer about the Reviewed lines is changed for {changed} of them." if changed else ""))
            self.refresh_jobs()
        except Exception as exc: QMessageBox.critical(self,"Could not queue task",str(exc))

    def clear_pending_tasks(self):
        if QMessageBox.question(self,"Clear pending tasks","Remove queued and failed tasks? Running tasks and recordings/transcripts are not affected.",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        removed=self.db.clear_pending_processing_tasks(); self.logger.info("Cleared %s pending processing tasks",removed); self.refresh_jobs()

    def start_processing_queue(self):
        if self._queue_running:
            self._notify("The processing queue is already running."); return
        if self._card_busy():
            QMessageBox.information(self,"Busy","Wait for the run that is going on (here or in an editor) to finish before starting the queue."); return
        self._queue_active_task_id=None   # nothing runs: one that is left could not be written as done (a full disk), and the queue stood still
        self._queue_running=True; self._queue_paused=False; self._awake_timer.start(); self.pause_queue_btn.setText("Pause queue"); self.start_queue_btn.setEnabled(False); self._start_next_processing_task()

    def _start_next_processing_task(self):
        if not self._queue_running or self._queue_paused or self._queue_active_task_id or getattr(self,"_queue_held",False):return
        if self._card_busy():   # v2.149: an editor began to listen between two tasks: the next one waits for it
            self.statusBar().showMessage("The queue waits: an editor is using the graphics card")
            QTimer.singleShot(2000,self,self._start_next_processing_task); return
        task=self.db.next_processing_task()
        if not task:
            self._queue_running=False; self._queue_paused=False; self._queue_active_task_id=None; self.start_queue_btn.setEnabled(True); self.pause_queue_btn.setText("Pause queue"); self.statusBar().showMessage("Processing queue finished",10000); self.refresh_jobs(); return
        task_id=task["id"]; rid=task["recording_id"]
        rec=self.db.get_recording(rid)
        if not rec or not Path(rec["original_path"]).is_file():
            self.db.update_processing_task(task_id,"Failed","Recording file is missing"); self._skip_identify(task_id)
            QTimer.singleShot(0,self._start_next_processing_task); return
        self._queue_active_task_id=task_id; self._queue_active_task_failed=False; self._last_task_error=""   # v2.150: the reason of an earlier task was shown
        self.db.update_processing_task(task_id,"Running")
        self.refresh_jobs()
        self.logger.info("Starting queued task %s for %s",task["task_type"],rec["filename"])
        # v2.153: the task's own recording: the queue chose its campaign and row on the screen, under an open Edit campaign or Import
        if task["task_type"]=="transcribe": self.transcribe_selected(rid=rid,keep=task["keep_reviewed"] or "yes")
        else: self.diarize_selected(queued=True,rid=rid)
        # If worker did not start (e.g. cancelled credentials), advance queue safely.
        if not self._audio_worker_running():
            if self._queue_active_task_id:
                self.db.update_processing_task(self._queue_active_task_id,"Failed",f"Not started: {self._last_task_error}" if self._last_task_error else "Task did not start; check prerequisites or credentials")
                self._skip_identify(self._queue_active_task_id)
                self._queue_active_task_id=None; QTimer.singleShot(0,self._start_next_processing_task)

    def _skip_identify(self, task_id):
        """v2.149: "Both": without a new transcript, Identify speakers would work on the older version."""
        n=self.db.skip_identify_after(task_id,"Not run: the transcription before it did not finish")
        if n: self.logger.warning("Identify speakers set aside: the transcription before it did not finish (task %s)",task_id); self._notify("Identify speakers was not run: the transcription before it did not finish.")

    def _why_failed(self, step):
        """The line in the queue for the task that failed just now."""
        return f"{step} failed" + (f": {self._last_task_error}" if self._last_task_error else "")

    def _finish_queued_task(self, failed=False, error=""):
        task_id=self._queue_active_task_id
        if task_id:
            try:
                self.db.update_processing_task(task_id,"Failed" if failed else "Completed",error)
                if failed: self._skip_identify(task_id)
            finally: self._queue_active_task_id=None
            self.refresh_jobs()
            if self._queue_running and not self._queue_paused: QTimer.singleShot(350,self._start_next_processing_task)

    def refresh_gpu_memory(self):
        # nvidia-smi can take seconds on a busy GPU or a sleeping driver. Run it as an
        # asynchronous process so the window never waits for it.
        if self._gpu_proc.state()!=QProcess.NotRunning: return
        self._gpu_proc.start("nvidia-smi",["--query-gpu=memory.used,memory.total","--format=csv,noheader,nounits"])
        QTimer.singleShot(5000,self._gpu_probe_timeout)

    def _gpu_probe_timeout(self):
        if self._gpu_proc.state()!=QProcess.NotRunning: self._gpu_proc.kill()

    def _gpu_probe_finished(self, exit_code=0, exit_status=None):
        try:
            output=bytes(self._gpu_proc.readAllStandardOutput()).decode("utf-8",errors="replace")
            used,total=[int(x.strip()) for x in output.strip().splitlines()[0].split(",")[:2]]
            active=" · SessionKeeper processing active" if self._audio_worker_running() else " · no SessionKeeper audio worker active"
            self.gpu_memory_label.setText(f"GPU memory: {used/1024:.1f}/{total/1024:.1f} GB ({used/total*100:.0f}%)"+active)
        except Exception:
            self._gpu_probe_failed()

    def _gpu_probe_failed(self, *_):
        self.gpu_memory_label.setText("GPU memory: unavailable (nvidia-smi not found or GPU unsupported)")

    def release_gpu_memory(self):
        if self._audio_worker_running():
            QMessageBox.information(self,"GPU memory in use","Wait until transcription and speaker identification have finished before releasing cached GPU memory."); return
        try:
            import gc; gc.collect()
            import torch
            if torch.cuda.is_available():
                try: torch.cuda.synchronize()
                except Exception: pass
                torch.cuda.empty_cache()
                try: torch.cuda.ipc_collect()
                except Exception: pass
            self.logger.info("Requested release of cached PyTorch GPU memory")
            self.refresh_gpu_memory()
            QMessageBox.information(self,"GPU memory release requested","Python garbage collection and the PyTorch CUDA cache cleanup have been requested. CTranslate2 or other applications may still retain GPU allocations; this action cannot reclaim memory owned by another process.")
        except Exception as exc:
            QMessageBox.warning(self,"GPU memory release unavailable",f"Could not run the PyTorch CUDA cache cleanup.\n\n{exc}")

    def clear_completed_jobs(self):
        answer = QMessageBox.question(self, "Clear completed jobs", "Remove completed and partial jobs from the persistent queue? Recordings and transcripts will not be deleted.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes: return
        self.logger.info("Cleared %s finished queue rows", self.db.clear_processing_task_history())
        self.refresh_jobs(); self.refresh_recordings()

    def clear_job_queue(self):
        answer = QMessageBox.question(self, "Clear processing queue", "Remove all queued, completed, partial and failed job entries? A currently running job is protected. Recordings and transcripts will not be deleted.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes: return
        task_removed=self.db.clear_pending_processing_tasks()
        history_removed=self.db.clear_processing_task_history()
        self.logger.info("Cleared %s pending tasks and %s task-history rows", task_removed, history_removed)
        self.refresh_jobs(); self.refresh_recordings()

    def selected_recording_ids(self):
        ids = []
        for index in self.recording_table.selectionModel().selectedRows():
            item = self.recording_table.item(index.row(), 0)
            if item is not None:
                ids.append(item.data(RECORDING_ID_ROLE))
        return ids

    def _select_recordings(self, ids):
        wanted = set(ids)
        self.recording_table.clearSelection()
        mode = self.recording_table.selectionMode()
        self.recording_table.setSelectionMode(QAbstractItemView.MultiSelection)
        for r in range(self.recording_table.rowCount()):
            item = self.recording_table.item(r, 0)
            if item is not None and item.data(RECORDING_ID_ROLE) in wanted:
                self.recording_table.selectRow(r)
        self.recording_table.setSelectionMode(mode)

    def move_selected_recordings(self, delta):
        self._rec_sort = None   # v2.68: moving a session is in your own order, not a column's
        ids = self.selected_recording_ids()
        if not ids or not self.current_campaign_id:
            self._notify("Select one or more recordings to move."); return
        self.db.move_recordings(self.current_campaign_id, ids, delta)
        self.refresh_recordings(); self._select_recordings(ids)

    SORT_COLUMNS = {COL_TITLE: "title", COL_PLAYED: "played", COL_SPEAKERS: "speakers", COL_GAPS: "gaps", COL_ROLLS: "rolls", COL_CHECK: "check",
                    COL_SIZE: "size", COL_IMPORTED: "imported"}

    def _sorted_recordings(self, recs):
        """v2.68: the sessions in the order of the column title clicked (the saved order is not changed)."""
        header = self.recording_table.horizontalHeader()
        chosen = getattr(self, "_rec_sort", None)
        if not chosen:
            header.setSortIndicatorShown(False)
            return recs
        col, desc = chosen
        from .session_list import sort_sessions
        def run_of(rec):
            runs = self._run_stats.get(rec["id"], [])
            return runs[min(self._stats_pos.get(rec["id"], 0), len(runs) - 1)] if runs else None
        header.setSortIndicatorShown(True); header.setSortIndicator(col, Qt.DescendingOrder if desc else Qt.AscendingOrder)
        return sort_sessions(list(recs), self.SORT_COLUMNS[col], desc, run_of, getattr(self, "_run_meta", {}))

    def _sort_recordings_by_column(self, col):
        if col not in self.SORT_COLUMNS:
            return
        now = getattr(self, "_rec_sort", None)
        self._rec_sort = (col, False) if not now or now[0] != col else ((col, True) if not now[1] else None)
        self.refresh_recordings()
        name = RECORDING_COLUMNS[col]
        self._notify(f"Sorted by {name}" + (", highest first" if self._rec_sort[1] else "") + ". Click the title again to reverse, a third time for your own order."
                     if self._rec_sort else "Back to your own order.")

    def sort_recordings_by_name(self):
        if not self.current_campaign_id: return
        ids = self.selected_recording_ids()
        self.db.sort_recordings_by_name(self.current_campaign_id)
        self.refresh_recordings(); self._select_recordings(ids)

    def selected_recording_id(self):
        row = self.recording_table.currentRow()
        if row < 0:
            return None
        item = self.recording_table.item(row, 0)
        return item.data(RECORDING_ID_ROLE) if item is not None else None

    def index_existing_vault(self):
        if not self.current_campaign_id:
            self._notify("Select a campaign first.")
            return
        vault = QFileDialog.getExistingDirectory(self, "Select your existing Obsidian vault")
        if not vault:
            return
        try:
            rows, candidates = scan_vault(vault)
            self.db.save_vault_index(self.current_campaign_id, rows, candidates)
            self.config["obsidian_vault"] = vault
            from .config import save_config
            save_config(self.config)
            self.logger.info("Indexed %s markdown notes from vault %s", len(rows), vault)
            QMessageBox.information(
                self, "Vault indexed",
                f"Read-only index complete.\n\nMarkdown notes indexed: {len(rows)}"
                f"\nEntity candidates: {len(candidates)}\n\n"
                "No vault notes were changed. Character/player relationships are not assumed; "
                "they will be reviewed and mapped in a later phase."
            )
        except Exception as exc:
            self.logger.exception("Vault indexing failed")
            QMessageBox.critical(self, "Vault indexing failed", str(exc))

    def import_reference_library(self):
        """v2.46: one Import books window for all the chosen files (it was about six pop-ups per book)."""
        if not self.current_campaign_id:
            self._notify("Select a campaign first.")
            return
        start_dir = self.config.get("books_folder", "") if os.path.isdir(self.config.get("books_folder", "") or "") else ""
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Import D&D books", start_dir,
            "Reference files (*.pdf *.md *.markdown *.txt);;All files (*.*)"
        )
        if not paths:
            return
        from .book_import import BookImportDialog
        existing = [s["source_path"] for s in self.db.reference_source_list(self.current_campaign_id)]
        dlg = BookImportDialog(paths, DND_BOOK_CATEGORIES, self, existing=existing)
        if dlg.exec() != QDialog.Accepted:
            return
        imported, skipped = 0, []
        for book in dlg.chosen():
            try:
                source = source_record(book["path"], book["category"], book["text"])
                source["metadata"] = book["metadata"]
                self.db.save_reference_source(self.current_campaign_id, source, book["terms"], book["approved"])
                imported += 1
                self.logger.info("Imported reference source %s (%s terms; %s ticked; category=%s)", book["path"], len(book["terms"]),
                                 len(book["approved"]), book["category"])
            except Exception as exc:
                skipped.append(f"{Path(book['path']).name}: {exc}")
                self.logger.exception("Reference import failed: %s", book["path"])
        message = f"Books imported: {imported}\nBooks in this campaign's library: {self.db.reference_source_count(self.current_campaign_id)}"
        message += "\n\nUse D&D books… to see them all, re-link, combine parts of one book or remove duplicates."
        if skipped:
            message += "\n\nSkipped / issues:\n" + "\n".join(skipped[:12])
        message += "\n\nThe books are used as a names and rules reference only. Session summaries and campaign continuity come from your recorded sessions, not unrevealed book content."
        QMessageBox.information(self, "Import books", message)

    def manage_books(self):
        """v2.43: the D&D books window."""
        if not self.current_campaign_id:
            self._notify("Select a campaign first."); return
        from .book_manager import BookManagerDialog
        BookManagerDialog(self.db, self.current_campaign_id, self, self.logger, config=self.config).exec()

    def audio_settings(self):
        from .campaign_settings import own_settings, save_settings   # v2.82 (N170)
        cid = self.current_campaign_id
        campaign = self.db.get_campaign(cid) if cid else None
        dlg = AudioSettingsDialog(self.config, self, campaign["name"] if campaign else "", own_settings(self.db, cid))
        if dlg.exec():
            own = bool(campaign) and dlg.campaign_only.isChecked()
            save_settings(self.config, self.db, cid, dlg.values(), own)
            from .activity_log import result
            result("Audio settings saved", "for this campaign only" if own else "shared")
            from .config import save_config
            save_config(self.config)
            self.logger.info("Audio settings updated: %s / %s / %s", self.config['whisper_model'], self.config['whisper_device'], self.config['whisper_compute_type'])
            self.statusBar().showMessage(f"Whisper: {self.config['whisper_model']} · {self.config['whisper_device']} · {self.config['whisper_compute_type']}", 8000)

    def transcribe_selected(self, rid=None, keep=""):
        """rid, keep ("yes" / "no": your answer about the Reviewed lines): from the queue, which asks nothing."""
        rid = rid or self.selected_recording_id()
        if not rid:
            self._notify("Select a recording first.")
            return
        rec = self.db.get_recording(rid)
        if not rec:
            return
        if self._card_busy():
            QMessageBox.information(self, "Busy", "Another audio-processing stage is already running, here or in an editor. Whisper and speaker identification run separately to avoid competing for GPU memory.")
            return
        if not Path(rec["original_path"]).is_file():
            QMessageBox.warning(self, "File missing", "The original recording could not be found.")
            return
        model_size = self.config.get("whisper_model", "small")
        device = self.config.get("whisper_device", "cpu")
        compute = self.config.get("whisper_compute_type", "int8" if device == "cpu" else "float16")
        if device == "cuda":
            try:
                from .runtime import missing_cuda
                missing = missing_cuda()
                if missing:   # the box says what to do
                    raise RuntimeError("Missing or unloadable CUDA libraries: " + ", ".join(missing))
                import ctranslate2
                ctranslate2.get_supported_compute_types("cuda")
            except Exception as exc:
                QMessageBox.critical(self, "CUDA runtime unavailable",
                    f"GPU transcription cannot start.\n\n{exc}\n\nRun INSTALL.bat and install the CUDA runtime, or select CPU / int8 in Audio settings.")
                return
        if keep:
            self._answer_keep_reviewed(rid, keep)
        elif not self._ask_keep_reviewed(rid):
            return
        from .campaign_settings import settings_for
        cfg = settings_for(self.config, self.db, rec["campaign_id"])   # v2.82 (N170): the recording's campaign may have its own
        use_context = cfg.get("use_campaign_context", False)
        context = self.db.campaign_prompt_context(rec["campaign_id"]) if use_context else ""
        if not use_context and not getattr(self, "_context_reminded", False):   # v2.74: said once per start of the app
            try:
                if (self.db.campaign_prompt_context(rec["campaign_id"]) or "").strip():
                    self._context_reminded = True
                    self._notify_main("Campaign context is off: this campaign's names are not given to Whisper for this "
                                      "transcription (Audio settings → campaign context). Said once; the run goes on.")
            except Exception:
                pass
        hotwords = self.db.campaign_hotwords(rec["campaign_id"]) if (use_context and cfg.get("whisper_use_hotwords", False)) else ""
        self.active_recording_id = rid
        self._last_saved_progress = -1
        self._last_logged_progress = -5
        self.progress_bar.setValue(0)
        self.progress_label.setText("Preparing transcription…")
        self._run_starting()
        resume, sign = self._cut_off_run(rid, model_size, device, compute, context, hotwords, cfg)
        self.transcription_thread = QThread(self)
        self.transcription_worker = TranscriptionWorker(
            rid, rec["original_path"], model_size, device, compute, context,
            self.config.get("recordings_dir", "recordings"), hotwords,
            float(cfg.get("whisper_vad_threshold", 0.4) or 0.0),
            bool(cfg.get("whisper_style_hint", True)),
            cfg.get("whisper_language", "en"), resume=resume, signature=sign
        )
        self.transcription_worker.moveToThread(self.transcription_thread)
        self.transcription_thread.started.connect(self.transcription_worker.run)
        self.transcription_worker.progress.connect(self.statusBar().showMessage)
        self.transcription_worker.progress.connect(self._task_time)   # "Preparing audio with FFmpeg": no time left is known yet
        self.transcription_worker.progress_detail.connect(self.update_transcription_progress)
        self.transcription_worker.finished.connect(self.on_transcription_finished)
        self.transcription_worker.failed.connect(self.on_transcription_failed)
        self.transcription_worker.finished.connect(self.transcription_thread.quit)
        self.transcription_worker.failed.connect(self.transcription_thread.quit)
        self.transcription_worker.finished.connect(self.transcription_worker.deleteLater)
        self.transcription_worker.failed.connect(self.transcription_worker.deleteLater)
        self.transcription_thread.finished.connect(self.refresh_jobs)
        self.transcription_thread.finished.connect(self.refresh_recordings)
        self.transcription_thread.finished.connect(self.on_transcription_thread_finished)
        self.transcription_thread.finished.connect(self.transcription_thread.deleteLater)
        self.transcription_thread.start()
        context_label = (" · campaign context + hotwords enabled" if hotwords else " · campaign context enabled") if context else ""
        self.statusBar().showMessage(f"Starting {model_size} transcription on {device}…{context_label}")

    def toggle_transcription_pause(self):
        worker = self.transcription_worker
        if worker is None:
            return
        if worker.stopping:
            self._notify("The transcription is stopping: what is done so far is being saved."); return
        if not worker.paused:
            worker.pause(); self._task_pace = None; self._task_timer.stop()   # v2.150: its clock wrote over "Paused"; the time stood still is no working time
            self.progress_label.setText("Paused · waiting at the current segment boundary")
            self.statusBar().showMessage("Transcription paused")
        else:
            worker.resume()
            self.statusBar().showMessage("Transcription resumed")

    def _carry_choices(self, old_id, run_id, kept):
        """v2.153: the roll finder's choices, the rolls you added and Said as go along with the Reviewed lines (they stayed behind, unsaid)."""
        from .reviewed_carry import carried_choices, carried_talk
        rolls, left = carried_choices(self.db.roll_overrides(old_id), kept)
        times = self.db.roll_override_times(old_id)
        with self.db.one_save():
            for (key, field), value in rolls.items():
                self.db.set_roll_override(run_id, key, field, value, when=times.get((key, field), ""))
        now = self.db.roll_overrides(run_id)
        came_out.choices("Roll choices kept", rolls, now)
        said, unsaid = carried_talk(json.loads(self.db.meta_get(f"talk|{old_id}") or "{}"), kept)
        if said:
            self.db.meta_set(f"talk|{run_id}", json.dumps(said))
        self.logger.info("Brought along to run %s: %s roll choice(s) and %s Said as; left on run %s: %s and %s", run_id, len(rolls), len(said), old_id, left, unsaid)
        covered = sum(1 for key, _f in self.db.roll_overrides(old_id) if key.startswith("covered|"))
        if not (rolls or said or left or unsaid or covered):
            return ""
        return (f" Along with them came {len(rolls):,} choice(s) of the roll finder and {len(said):,} Said as" +
                (f"; {left + unsaid:,} belong to lines that are not in it and stay on the old version." if left + unsaid else ".") +
                (f" {covered:,} stretch(es) you marked as looked through do not come along: the words there are new." if covered else ""))

    def _ask_keep_reviewed(self, rid):
        """v2.77 (N7): asked each time a recording with Reviewed lines gets a new version, also a recovered one (v2.148.3): carry them into it?
        _carry_reviewed does what was answered. -> False when cancelled."""
        if not hasattr(self, "_keep_reviewed"):
            self._keep_reviewed = {}
        self._keep_reviewed.pop(rid, None)
        old_id = self._which_reviewed(rid)
        if old_id:
            self._keep_reviewed[rid] = old_id
        return old_id is not None

    def _answer_keep_reviewed(self, rid, answer):
        """v2.153: the answer given when the session was queued."""
        if not hasattr(self, "_keep_reviewed"):
            self._keep_reviewed = {}
        self._keep_reviewed.pop(rid, None)
        from .reviewed_carry import best_reviewed_run
        run, n = best_reviewed_run(self.db.transcript_runs(rid)) if answer == "yes" else (None, 0)
        if run is not None:
            self._keep_reviewed[rid] = run["id"]
            self.logger.info("The new version of %s will keep %s Reviewed line(s) of run %s", rid, n, run["id"])

    def _ask_before_queueing(self, ids):
        """v2.153: "Keep your Reviewed lines?" is asked when you queue the sessions; asked at its turn, one question held up the queue all night.
        -> {recording id: "yes" / "no"}, or None when cancelled."""
        from .reviewed_carry import best_reviewed_run
        found = [(rid, n) for rid in ids if self.db.task_stage(rid, "transcribe") != "Running" for _run, n in [best_reviewed_run(self.db.transcript_runs(rid))] if n]
        if not found:
            return {}
        if len(found) == 1:
            old = self._which_reviewed(found[0][0])
            return None if old is None else {found[0][0]: "yes" if old else "no"}
        names = "\n".join(f"{shown_title(r['display_title'], r['filename'])}: {n:,}" for rid, n in found[:12] for r in [self.db.get_recording(rid)])
        answer = QMessageBox.question(self, "Keep your Reviewed lines?", f"{len(found)} of these sessions have Reviewed lines:\n\n{names}" + ("\n…" if len(found) > 12 else "") +
                                      "\n\nYes: each new version keeps those lines exactly as you left them (text, speaker, times) and uses Whisper's new text only between "
                                      "them.\nNo: the new versions are all new text (the old versions stay as they are).",
                                      QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
        return None if answer == QMessageBox.Cancel else {rid: "yes" if answer == QMessageBox.Yes else "no" for rid, _n in found}

    def _which_reviewed(self, rid):
        """The question itself. -> the version whose Reviewed lines are kept, "" for none, None when cancelled. Nothing is remembered: a recovery
        asks while a transcription of the same recording may be running or waiting with an answer of its own."""
        try:
            from .reviewed_carry import best_reviewed_run
            old_run, n_reviewed = best_reviewed_run(self.db.transcript_runs(rid))
        except Exception:
            old_run, n_reviewed = None, 0
        if old_run is not None and n_reviewed:
            answer = QMessageBox.question(
                self, "Keep your Reviewed lines?",
                f"This recording has a version with {n_reviewed:,} Reviewed line(s) ({self._version_label(old_run)}).\n\n"
                "Yes: the new version keeps those lines exactly as you left them (text, speaker, times) and uses Whisper's "
                "new text only between them.\nNo: the new version is all new text (the old version stays as it is).",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
            if answer == QMessageBox.Cancel:
                return None
            if answer == QMessageBox.Yes:
                return old_run["id"]
        return ""

    def _carry_reviewed(self, rid, run_id, new_segments, old_id=None):
        """v2.77 (N7): when you said Yes at the start, put the old version's Reviewed lines into the new one (Whisper's own
        output stays as the version's raw text). -> (kept, dropped) or None."""
        if old_id is None:
            old_id = getattr(self, "_keep_reviewed", {}).pop(rid, None)
        if not old_id:
            return None
        try:
            from .reviewed_carry import carried_speakers, keep_reviewed
            old = next((r for r in self.db.transcript_runs(rid) if r["id"] == old_id), None)
            if old is None:
                return None
            old_segs = json.loads(old["segments_json"] or "[]")
            merged, kept, dropped = keep_reviewed(old_segs, new_segments)
            smap = carried_speakers([s for s in merged if s.get("speaker_confirmed")], json.loads(old["speaker_map_json"] or "{}"))
            text = "\n".join(str(s.get("text") or "") for s in merged)
            self.db.update_transcript_run(run_id, text, json.dumps(merged, ensure_ascii=False), json.dumps(smap, ensure_ascii=False))
            self.logger.info("Kept %s Reviewed line(s) from run %s in run %s; %s new line(s) inside them left out", kept, old_id, run_id, dropped)
            came_out.reviewed_kept("Reviewed lines kept", [s for s in old_segs if s.get("speaker_confirmed") and str(s.get("text") or "").strip()],
                                   json.loads(self.db.run(run_id)["segments_json"] or "[]"))   # v2.156: read back from the new version
            told = f"The new version kept your {kept:,} Reviewed line(s); {dropped:,} new line(s) that fell inside them were left out."
            try:
                told += self._carry_choices(old_id, run_id, [s for s in merged if s.get("speaker_confirmed")])
            except Exception:
                self.logger.exception("The roll choices and Said as could not be brought along")
                told += " Your roll choices and Said as could not be brought along (see the log); they are on the old version."
            self._notify_main(told)
            return kept, dropped
        except Exception:
            self.logger.exception("Could not keep the Reviewed lines in the new version")
            self._notify_main("The Reviewed lines could not be kept in the new version (see the log); it has Whisper's text only.")
            return None

    def stop_transcription(self):
        """-> True when it stops."""
        worker = self.transcription_worker
        if worker is None:
            return False
        answer = QMessageBox.question(
            self, "Stop transcription",
            "Stop after the current Whisper segment and save the transcript completed so far?\n\n"
            "The original recording and all previously saved transcript versions will be kept.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if answer == QMessageBox.Yes:
            if self.transcription_worker is worker:   # it may have ended while the question was open
                worker.stop()
                self.progress_label.setText("Stopping · saving completed segments…")
                self.statusBar().showMessage("Stopping transcription and saving partial result…")
        return answer == QMessageBox.Yes

    def on_transcription_finished(self, rid, language, model_name, device, compute_type, payload):
        try:
            data_part, _, meta_part = payload.partition("\n__METADATA__\n")
            data = json.loads(data_part)
            metadata = json.loads(meta_part or "{}")
            # save_transcript also marks the recording and its job Completed / Partial.
            run_id = self.db.save_transcript(
                rid, language, model_name, data["text"], json.dumps(data["segments"], ensure_ascii=False),
                device, compute_type, json.dumps(metadata, ensure_ascii=False)
            )
            self._carry_reviewed(rid, run_id, data["segments"])   # v2.77 (N7); v2.149: before the text files, which may fail
            rec = self.db.get_recording(rid)
            campaign = self.db.get_campaign(rec['campaign_id']) if rec else None
            base = Path(self.config.get("recordings_dir", "recordings")) / "Transcripts" / safe_name(campaign['name'] if campaign else 'Unknown Campaign') / safe_name(rec['filename'] if rec else rid)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            stem = f"{model_name}_{device}_{compute_type}_{stamp}_{run_id[:8]}_{metadata.get('completion_status', 'COMPLETE')}"
            txt_path = base / f"{stem}.txt"
            json_path = base / f"{stem}.json"
            no_files = ""
            try:
                base.mkdir(parents=True, exist_ok=True)
                txt_path.write_text(data['text'], encoding='utf-8')
                export_data = {"recording_id": rid, "run_id": run_id, "language": language,
                               "model": model_name, "device": device, "compute_type": compute_type,
                               "metadata": metadata, "segments": data['segments']}
                json_path.write_text(json.dumps(export_data, ensure_ascii=False), encoding='utf-8')
                metadata['text_export'] = str(txt_path)
                metadata['json_export'] = str(json_path)
                self.db.update_transcript_metadata(run_id, json.dumps(metadata, ensure_ascii=False))
                self._write_run_exports(run_id)
            except OSError as exc:   # v2.149: the transcript itself is saved: a full disk or a missing folder does not make it a failed run
                self.logger.exception("The text files of run %s could not be written", run_id)
                no_files = f"The transcript is saved in the program, but its text files could not be written: {exc}"
                self._notify_main(no_files)
            partial = bool(metadata.get("stopped_early"))
            if partial:
                self.logger.info("Transcription stopped by user; partial transcript saved: %s (%s) %s; exports: %s", rid, language, model_name, base)
            else:
                self.logger.info("Transcription completed: %s (%s) %s; exports: %s", rid, language, model_name, base)
            self.progress_bar.setValue(100 if not partial else self.progress_bar.value())
            self.progress_label.setText("Partial transcript saved · stopped by user" if partial else "Transcription complete · 100%")
            self.active_recording_id = None
            self.statusBar().showMessage(("Partial transcript saved" if partial else f"{model_name} transcription complete") + (" · no text files" if no_files else f" · exports saved to {base}"), 15000)
            first_start = min((float(seg.get("start", 0)) for seg in data.get("segments", [])), default=0.0)
            duration = float(metadata.get("audio_duration_seconds", 0) or 0)
            elapsed = float(metadata.get("elapsed_seconds", 0) or 0)
            timing_note = (f"\n\nNote: first detected speech starts at {length(first_start)}. Check the opening audio if you expected speech earlier."
                           if first_start >= 60 else "")
            if not self._queue_active_task_id:
                QMessageBox.information(self, "Partial transcript saved" if partial else "Transcription complete",
                    ("Saved the completed portion as a new, separate transcript run. Existing runs and the original recording were kept.\n\n" if partial else "Saved a new, separate transcript run. Existing runs were kept.\n\n") +
                    f"Model: {model_name}\nDevice: {device}\nCompute: {compute_type}\n"
                    f"Audio length: {length(duration)}\nProcessing time: {length(elapsed)}\n\n"
                    + (no_files or f"Text and timestamped JSON exports:\n{base}") + timing_note)
        except Exception as exc:
            if self._queue_active_task_id: self._queue_active_task_failed=True; self._last_task_error = f"the transcript could not be saved ({failure_reason(exc)})"
            self.logger.exception("Could not save transcript output")
            kept = self._keep_unsaved(rid, payload)
            self.progress_label.setText("Transcript save failed")
            self.progress_bar.setValue(0)
            self.active_recording_id = None
            self.refresh_jobs(); self.refresh_recordings()
            QMessageBox.critical(self, "Transcript save failed", str(exc) + (
                "\n\nThe transcribed text is not lost. When the cause is solved, select the recording and choose Recover interrupted transcription…" if kept else ""))

    def on_transcription_thread_finished(self):
        self.transcription_thread = None
        self.transcription_worker = None
        self._task_pace = None; self._task_timer.stop()
        if getattr(self, "_close_after_stop", False):
            QTimer.singleShot(300, self.close)
        self.refresh_jobs()
        self.refresh_recordings()
        self.refresh_gpu_memory()
        if self._queue_active_task_id:
            self._finish_queued_task(self._queue_active_task_failed, self._why_failed("Transcription") if self._queue_active_task_failed else "")
        self._start_queue_if_waiting()   # v2.47

    def update_transcription_progress(self, message, percent):
        value = max(0, min(100, int(percent)))
        self._task_time(message)
        self.progress_bar.setValue(value)
        self.statusBar().showMessage(message)
        if value >= self._last_logged_progress + 5:
            self.logger.info("Transcription progress %s: %s%% · %s", self.active_recording_id, value, message)
            self._last_logged_progress = value
        if self.active_recording_id and value != self._last_saved_progress:
            self._last_saved_progress = value
            if value % 2 == 0 or value >= 99:   # v2.50: the queue list showed "Running 0%" until the task ended
                self.refresh_jobs()

    def _task_time(self, message=None):
        """v2.150: the line over the bar: before the time left is known, how long this step has been going and usually takes."""
        if message is None:   # every second, for the steps that say nothing meanwhile
            if self.transcription_worker is None or self._task_pace is None:
                self._task_timer.stop(); return
        else:
            if getattr(self.transcription_worker, "paused", False):
                return
            if self._task_pace is None:
                from .busy import Pace
                self._task_pace = Pace()
            self._task_pace.say(message)
            if not self._task_timer.isActive():
                self._task_timer.start()
        text = self._task_pace.text
        self.progress_label.setText(text if "remaining" in text else f"{text} {self._task_pace.line()[1]}")

    def _write_run_exports(self, run_id):
        row = self.db.run(run_id)
        if not row:
            return
        metadata = json.loads(row['metadata_json'] or "{}")
        segments = json.loads(row['segments_json'] or "[]")
        text_content = row['text_content'] or ""
        txt_path = metadata.get('text_export')
        json_path = metadata.get('json_export')
        if txt_path:
            Path(txt_path).parent.mkdir(parents=True, exist_ok=True)
            Path(txt_path).write_text(text_content, encoding='utf-8')
        if json_path:
            Path(json_path).parent.mkdir(parents=True, exist_ok=True)
            payload = {"run_id":run_id,"recording_id":row['recording_id'],"language":row['language'],
                       "model":row['model_name'],"device":row['device'],"compute_type":row['compute_type'],
                       "metadata":metadata,"speaker_map":json.loads(row['speaker_map_json'] or "{}"),"segments":segments,
                       "raw_text":row['raw_text_content'] if 'raw_text_content' in row.keys() else text_content,
                       "raw_segments":json.loads(row['raw_segments_json'] or "[]") if 'raw_segments_json' in row.keys() else segments,
                       "edit_history_count":self.db.transcript_edit_history_count(run_id)}   # v2.80.2: counted, not loaded (was up to 1.6 GB)
            Path(json_path).write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')

    def pack_older_copies(self):
        """v2.87: pack the copies kept while editing (packed.py). A backup first; the transcripts themselves are not touched."""
        from .activity_log import result
        from .cleanup import size_text
        from .local_model import card_in_use
        from .packed import pack_copies, waiting
        title = "Pack older copies"
        if self._open_editors or card_in_use():
            self._notify_main("Close the transcript editors and let a transcription or speaker run finish first."); return
        n, size = waiting(self.db.conn)
        if not n:
            QMessageBox.information(self, title, "All kept copies are packed already."); return
        path = str(self.db.path.resolve())
        if QMessageBox.question(self, title, f"While you edit, a copy of the transcript is kept every few minutes. {n} of them are not packed yet: "
                                f"{size_text(size)}. Packed they take about a sixth.\n\nNothing is removed, and every transcript, also the versions with other "
                                "settings, stays as it is. A backup of the whole database is made first and every copy is compared after packing. "
                                "It takes a minute or two.\n\nPack them now?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            done = run_blocking_in_thread(lambda: pack_copies(path, self.config.get("backups_dir", "backups"), step=step), parent=self, label="Making a backup and packing the older copies…")
        except Exception as exc:
            self.logger.exception("Pack older copies failed")
            QMessageBox.warning(self, title, f"Not done: {exc}"); return
        result("Older copies packed", f"{done['copies']} copies", f"{size_text(done['before'])} to {size_text(done['after'])}")
        QMessageBox.information(self, title, f"{done['copies']} copies packed and compared. The database went from {size_text(done['before'])} to {size_text(done['after'])}.\n\n"
                                f"The backup from before: {done['backup']}\nWhen all is well you can move or delete it yourself.")

    def manage_people(self, player="", campaign_id=None, over=None):
        """v2.89: Campaign → Player Assignment… v2.150: also from a roll finder, for its own campaign and over its window. -> True when saved."""
        campaign_id = campaign_id or self.current_campaign_id
        if not campaign_id:
            self._notify_main("Choose a campaign first."); return
        from .people_window import PeopleWindow
        campaign = self.db.get_campaign(campaign_id) if hasattr(self.db, "get_campaign") else None
        saved = PeopleWindow(self.db, campaign_id, campaign["name"] if campaign else "", over or self, player=player).exec()
        self.refresh_cast()   # a file or a session changed inside counts without Save too
        if saved:
            open_ones = [e for e in self._open_editors if getattr(e, "campaign_id", None) == campaign_id]
            for editor in open_ones:
                editor.people_changed()
            self._notify_main("Player Assignment saved. The editor offers these players in a speaker's Player cell.")
        return bool(saved)

    def open_backup_folder(self):
        """v2.88: File → Backup folder…"""
        from .backup_window import BackupWindow
        from .config import app_root
        BackupWindow(self.config, self.db.path, app_root() / "config.json", self).exec()

    def work_from_phone(self):
        """v2.122: File → Work from your phone… The page belongs to this window: closing that one leaves it on."""
        from .phone_window import PhoneWindow
        self._phone_page()
        win = getattr(self, "_phone_win", None)
        try:
            if win is not None and win.isVisible():
                win.raise_(); win.activateWindow(); return
        except RuntimeError:
            pass   # closed before
        win = self._phone_win = PhoneWindow(self._phone, self); win.setAttribute(Qt.WA_DeleteOnClose, True)
        win.show()   # not modal: the phone is told to wait while a question is open here

    def _phone_page(self):
        from .phone_window import PhonePage
        if getattr(self, "_phone", None) is None:
            self._phone = PhonePage(self)
        return self._phone

    def phone_called(self):
        """v2.145: the phone's link was opened and the watcher (phone_door) asks for the page."""
        self._phone_page().called()

    def _daily_backup(self):
        """v2.88: once a day, a minute after the start, in a plain thread (a window closed meanwhile cannot crash it)."""
        folder, path = self.config.get("backup_folder"), getattr(self.db, "path", None)
        from .config import is_the_program
        if not is_the_program():   # v2.150: a test window on the real settings put three empty databases in the backup folder, and those days had no backup
            return
        self._told_of_the_watcher()
        if not folder or not self.config.get("backup_folder_daily", True) or not path or not Path(path).is_file():
            return
        import threading
        from .config import app_root
        answer, work = [], self.config.get("backups_dir", "backups")

        def run():
            from . import backup_folder as bf
            try:
                answer.append(bf.back_up(path, folder, work, app_root() / "config.json") if bf.due(folder, db_path=path) else None)
            except Exception as exc:
                answer.append(exc)
        threading.Thread(target=run, daemon=True, name="daily backup").start()
        poll = QTimer(self); poll.setInterval(1000)

        def look():
            if not answer:
                return
            poll.stop(); poll.deleteLater(); done = answer[0]
            from .backup_folder import Busy
            if isinstance(done, Busy):
                self.logger.info("Daily backup: the watcher is making one at this moment")
            elif isinstance(done, Exception):
                self.logger.warning("Daily backup not made: %s", done)
                if getattr(self, "_backup_failed_on", None) != datetime.now().date():   # it is tried again every hour; said once a day
                    self._backup_failed_on = datetime.now().date()
                    self._notify_main(f"The daily backup was not made: {done}. It is tried again every hour.")
            elif done:
                from .backup_window import told
                self.logger.info("Daily backup: %s", told(done))
        poll.timeout.connect(look); poll.start()

    def _told_of_the_watcher(self):
        """v2.150: what the watcher backed up while the program was closed goes in the log, once; what went wrong is said too."""
        from .activity_log import result
        from .watch_backup import report
        last = report(self.config["data_dir"])
        if last.get("at") and self.db.meta_get("watcher_backup_told") != last["at"]:
            self.db.meta_set("watcher_backup_told", str(last.get("at") or ""))
            result("Backup by the watcher", last.get("failed") or last.get("file") or "", last.get("at") or "")
            if last.get("failed"):
                self._notify_main(f"The backup while the program was closed was not made: {last['failed']}")

    def free_disk_space(self):
        """v2.73: show what the app left behind that can be made again, and remove it only on your yes."""
        from .cleanup import finished_checkpoints, listening_copies, old_logs, remove, size_text, listening_dir
        if self._audio_worker_running():
            self._notify_main("Wait until nothing is running (a transcription may be writing its checkpoint).")
            return
        listen = listening_copies()
        root = Path(self.config.get("recordings_dir", "recordings") or "recordings")
        checks = finished_checkpoints(root / "Transcripts" / ".checkpoints")
        logs = old_logs(self.config.get("logs_dir", "logs") or "logs")   # v2.74
        total = sum(s for _p, s, _t in listen) + sum(s for _p, s, _t in checks) + sum(s for _p, s, _t in logs)
        if not listen and not checks and not logs:
            QMessageBox.information(self, "Free disk space", "Nothing to free: no listening copies and no finished checkpoints older than a week.")
            return
        text = (f"Listening copies (louder copies of recordings made for playback, made again when needed): "
                f"{len(listen)}, {size_text(sum(s for _p, s, _t in listen))}\n  in {listening_dir()}\n\n"
                f"Checkpoints of finished transcriptions, older than a week (their transcripts are in the database; "
                f"checkpoints of interrupted runs are kept): {len(checks)}, {size_text(sum(s for _p, s, _t in checks))}\n\n"
                f"Old logs put aside when the log passed 5 MB (the log in use is kept): {len(logs)}, {size_text(sum(s for _p, s, _t in logs))}\n\n"
                f"Remove these {len(listen) + len(checks) + len(logs)} file(s) and free {size_text(total)}? They cannot be brought back; "
                "the listening copies and checkpoints can be made again, old logs cannot.")
        if QMessageBox.question(self, "Free disk space", text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        playing = []
        for ed in getattr(self, "_open_editors", []) or []:
            try:
                playing.append(ed.player.source().toLocalFile())
            except Exception:
                pass
        done, freed, failed = remove(listen + checks + logs, in_use=playing)
        self.logger.info("Free disk space: removed %s file(s), %s; %s kept (in use)", done, size_text(freed), len(failed))
        QMessageBox.information(self, "Free disk space", f"Removed {done} file(s), freed {size_text(freed)}."
                                + (f" {len(failed)} were in use and kept." if failed else ""))

    def _notify_main(self, text):
        try:
            from .notices import notify
            notify(text, self)
        except Exception:
            self.statusBar().showMessage(text, 8000)

    def on_transcription_failed(self, rid, error):
        if self._queue_active_task_id: self._queue_active_task_failed=True
        self.logger.error("Transcription failed for %s: %s", rid, error)
        # v2.73: say why, where you are looking (a queued task used to fail with only "Transcription failed")
        self._last_task_error = failure_reason(error)
        self.progress_label.setText(f"Transcription failed: {self._last_task_error}")
        self.progress_label.setToolTip(str(error))
        self.progress_bar.setValue(0)
        self.active_recording_id = None
        self.refresh_jobs(); self.refresh_recordings()
        if not self._queue_active_task_id: QMessageBox.critical(self, "Transcription failed", error)
        else:
            from .notices import notify
            notify(f"Transcription failed: {self._last_task_error} (full text in logs\\LocalSessionKeeper.log)", self)

    def _keep_unsaved(self, rid, payload):
        """v2.148.3: a run that was done but could not be saved: its checkpoint is marked, so Recover offers it. -> True when it will."""
        from .transcription_resume import mark_unsaved
        try:
            path = json.loads(payload.partition("\n__METADATA__\n")[2] or "{}").get("checkpoint_file")
            return bool(path) and Path(path).name not in self._used_checkpoints(rid) and mark_unsaved(path)
        except Exception:
            self.logger.exception("The checkpoint of the run that could not be saved was not marked"); return False

    def _used_checkpoints(self, rid):
        """The checkpoint files whose lines are in a saved version already."""
        used = set()
        for run in self.db.transcript_runs(rid):
            try:
                meta = json.loads(run["metadata_json"] or "{}")
            except ValueError:
                continue
            used |= {Path(str(meta[k])).name for k in ("checkpoint_file", "recovered_from_checkpoint", "resumed_from_checkpoint") if meta.get(k)}
        return used

    def _cut_off_run(self, rid, model, device, compute, context, hotwords, cfg):
        """v2.83 (N151): (the checkpoint of a run of this recording that was cut off, or "", the settings' signature)."""
        from .range_transcribe import run_language
        from .transcription_resume import find, load, signature
        try:
            from .media import _level_filter_wanted
            sign = signature(model, device, compute, run_language(cfg.get("whisper_language", "en")), cfg.get("whisper_vad_threshold", 0.4),
                             cfg.get("whisper_style_hint", True), context, hotwords, _level_filter_wanted())
            folder = Path(self.config.get("recordings_dir", "recordings")) / "Transcripts" / ".checkpoints"
            path = find(folder, rid, sign, self._used_checkpoints(rid),
                        after=max((r["created_at"] or "" for r in self.db.transcript_runs(rid)), default=""))
        except Exception:
            self.logger.exception("Looking for a cut-off transcription failed"); return "", ""
        if path:
            lines, at = load(path)
            self.logger.info("Transcription goes on from %.0f s (%d lines) | %s", at, len(lines), path.name)
            self._notify(f"The last transcription of this recording was cut off: going on from {int(at) // 3600}:{int(at) % 3600 // 60:02d}:{int(at) % 60:02d} "
                         f"({len(lines)} lines kept). To do it from the beginning instead: Stop, then Transcribe again.")
        return str(path or ""), sign

    def recover_transcription_checkpoint(self):
        rid=self.selected_recording_id()
        if not rid:
            self._notify("Select the recording whose interrupted transcription you want to recover."); return
        folder=Path(self.config.get("recordings_dir","recordings"))/"Transcripts"/".checkpoints"
        candidates=sorted(folder.glob(f"{rid}_*.checkpoint.json"),key=lambda x:x.stat().st_mtime,reverse=True) if folder.exists() else []
        # Stopping a transcription already saves a partial transcript version. A checkpoint is only
        # offered when no saved version came from it (crash, closed app, failed save).
        from .transcription_resume import UNSAVED
        saved=self._used_checkpoints(rid)
        live=getattr(self.transcription_worker,"checkpoint_path",None) if self._audio_worker_running() else None   # the one a run is writing now is not cut off
        if live: saved.add(Path(live).name)
        incomplete=[]
        for candidate in candidates:
            try:
                state=json.loads(candidate.read_text(encoding="utf-8")).get("state")
                if state in {"RUNNING","INTERRUPTED","STOPPED",UNSAVED} and candidate.name not in saved: incomplete.append(candidate)
            except Exception: continue
        candidates=incomplete
        if not candidates:
            partial=[r for r in self.db.transcript_runs(rid) if "PARTIAL" in (r["metadata_json"] or "") or '"stopped_early": true' in (r["metadata_json"] or "")]
            QMessageBox.information(self,"Nothing to recover",
                "There is no unsaved transcription for this recording.\n\nWhen you press Stop, the part transcribed so far is saved automatically as a transcript version marked PARTIAL / STOPPED"
                +(f" (this recording has {len(partial)}): open it with Edit transcript." if partial else ".")
                +"\nRecover checkpoint is only for runs that were cut off by a crash, a power loss or closing the app, or that could not be saved.")
            return
        path,ok=QInputDialog.getItem(self,"Recover transcription checkpoint","Choose a checkpoint:",[p.name for p in candidates],0,False)
        if not ok:return
        selected=next(p for p in candidates if p.name==path)
        try:
            for existing_run in self.db.transcript_runs(rid):
                try:
                    existing_meta=json.loads(existing_run["metadata_json"] or "{}")
                    if existing_meta.get("recovered_from_checkpoint")==str(selected):
                        QMessageBox.information(self,"Already recovered","This checkpoint has already been recovered as a transcript version.")
                        return
                except Exception: pass
            payload=json.loads(selected.read_text(encoding="utf-8"))
            if not payload.get("segments"):
                QMessageBox.information(self,"Empty checkpoint","This checkpoint does not contain any completed transcript segments."); return
            keep=self._which_reviewed(rid)
            if keep is None: return
            state=payload.get("state","RUNNING")
            metadata=payload.get("metadata",{})
            metadata.update({"recovered_from_checkpoint":str(selected),"checkpoint_state":state})
            if state!=UNSAVED:   # a run that was done and could not be saved says itself whether it is whole
                metadata.update({"completion_status":"PARTIAL_INTERRUPTED" if state in {"RUNNING","INTERRUPTED"} else "PARTIAL_STOPPED","stopped_early":True})
            data_segments=payload["segments"]; text_content=payload.get("text","\n".join(x.get("text","") for x in data_segments))
            rec=self.db.get_recording(rid); campaign=self.db.get_campaign(rec['campaign_id']) if rec else None
            base=Path(self.config.get("recordings_dir","recordings"))/"Transcripts"/safe_name(campaign['name'] if campaign else 'Unknown Campaign')/safe_name(rec['filename'] if rec else rid)
            base.mkdir(parents=True,exist_ok=True); stamp=datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            stem=f"{metadata.get('model_name','unknown')}_{metadata.get('device','cpu')}_{metadata.get('compute_type','int8')}_{stamp}_{metadata.get('completion_status','COMPLETE')}"
            txt_path=base/f"{stem}.txt"; json_path=base/f"{stem}.json"
            metadata.update({"text_export":str(txt_path),"json_export":str(json_path),"transcribed_until_seconds":data_segments[-1].get("end",0)})
            run_id=self.db.save_transcript(rid,metadata.get("language",""),metadata.get("model_name","unknown"),text_content,json.dumps(data_segments,ensure_ascii=False),
                metadata.get("device","cpu"),metadata.get("compute_type","int8"),json.dumps(metadata,ensure_ascii=False))
            self._carry_reviewed(rid,run_id,data_segments,keep)   # v2.148.3
            self._write_run_exports(run_id)
            self.logger.info("Recovered transcription checkpoint %s as run %s (state=%s)",selected,run_id,state)
            QMessageBox.information(self,"Checkpoint recovered",f"Recovered {len(data_segments)} completed segments as a new {'partial ' if metadata.get('stopped_early') else ''}transcript version.\n\nExports saved to:\n{base}\n\nOriginal checkpoint retained:\n{selected}")
            self.refresh_recordings()
        except Exception as exc:
            self.logger.exception("Checkpoint recovery failed")
            QMessageBox.critical(self,"Could not recover checkpoint",str(exc))

    def manage_campaign_dictionary(self):
        if not self.current_campaign_id:
            self._notify("Select a campaign first."); return
        dlg=CampaignDictionaryDialog(self.db,self.current_campaign_id,self)
        saved=dlg.exec(); self.refresh_cast()
        if saved:
            self.logger.info("Campaign dictionary updated for campaign %s",self.current_campaign_id)
            QMessageBox.information(self,"Campaign dictionary saved","Canonical names and aliases are saved locally. Approved canonical names and their legitimate aliases will be used as transcription context.")

    # ---- v2.31.2: Edit transcript, Compare versions and Delete version are separate buttons
    @staticmethod
    def _version_label(r):
        try: meta=json.loads(r["metadata_json"] or "{}")
        except Exception: meta={}
        status="PARTIAL / STOPPED" if meta.get("partial") or meta.get("stopped_early") else "Completed"
        return f"[{status}] {r['model_name']} · {r['device']} · {r['compute_type']} · {r['created_at']} · {r['id'][:8]}"

    def _runs_for_selected(self):
        """(recording id, its transcript versions newest first), with a message when there are none."""
        rid = self.selected_recording_id()
        if not rid:
            self._notify("Select a recording first."); return None, []
        runs = self.db.transcript_runs(rid)
        if not runs:
            transcript = self.db.get_transcript(rid)
            if not transcript:
                self._notify("This recording has not been transcribed yet."); return rid, []
            runs = [transcript]
        return rid, runs

    def _talk_choices_for(self, run_id):
        """v2.77 (N23/N99): the editor's Said as choices for a transcript version ({} when none)."""
        try:
            return dict(json.loads(self.db.meta_get(f"talk|{run_id}") or "{}"))
        except Exception:
            return {}

    def compare_selected_versions(self):
        rid, runs = self._runs_for_selected()
        if not runs: return
        if len(runs) < 2:
            self._notify("This recording has only one transcript version, so there is nothing to compare it with."); return
        names = []
        try:   # v2.77 (N8): the campaign's names, to count how often each version spells them right
            rec = self.db.get_recording(rid)
            if rec and rec["campaign_id"]:
                names = [x["canonical_name"] for x in self.db.campaign_dictionary_entries(rec["campaign_id"]) if x["canonical_name"]]
        except Exception:
            self.logger.exception("Could not read the campaign names for Compare versions")
        TranscriptComparisonDialog(runs, self, self.db, names).exec()

    def delete_selected_version(self):
        rid, runs = self._runs_for_selected()
        if not runs: return
        if len(runs) < 2:
            self._notify("This is the only transcript version of this recording, so it is protected."); return
        labels=[self._version_label(r) for r in runs]
        choice,ok=QInputDialog.getItem(self,"Delete transcript version","Choose the version to delete (the last remaining version is protected):",labels,0,False)
        if not ok:return
        selected=runs[labels.index(choice)]
        if any(editor.run["id"] == selected["id"] for editor in self._open_editors):
            QMessageBox.information(self, "Delete version", "That version is open: close its editor, roll finder or other window first."); return
        if getattr(self, "_readings_run", None) == selected["id"] and self._audio_worker_running():
            QMessageBox.information(self, "Delete version", "Other readings are being prepared for that version. Press Stop in their window first."); return
        if self._diarizing_run_id == selected["id"]:
            QMessageBox.information(self, "Delete version", "Speaker identification is writing to that version. Wait for it to finish."); return
        # v2.153: it took your Reviewed lines and roll choices along after one Yes that did not say so, and kept no copy
        reviewed=int(selected["reviewed_count"] or 0) if "reviewed_count" in selected.keys() else 0
        rolls=len(self.db.roll_overrides(selected["id"]))
        folder=Path(self.config.get("backups_dir","backups"))/"deleted_recordings"
        if QMessageBox.question(self,"Confirm transcript deletion",f"Delete this transcript version?\n\n{choice}\n\n"
                +(f"It has {reviewed:,} Reviewed line(s) and {rolls:,} choice(s) you made in the roll finder.\n\n" if reviewed or rolls else "")
                +f"A copy of it is saved first in:\n{folder}\n(Recording → Put back a deleted recording or version…)\n\nThis does not delete the original recording.",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        if reviewed or rolls:
            typed,ok=QInputDialog.getText(self,"Delete reviewed work",f"This version has {reviewed:,} Reviewed line(s) and {rolls:,} roll choice(s). Type DELETE to remove it (a copy is still saved).")
            if not ok or typed.strip()!="DELETE":
                self._notify("Nothing was deleted."); return
        try: target=self._keep_deleted(self.db.export_run(selected["id"]),"version")
        except Exception as exc:
            self.logger.exception("Copy before deleting run %s failed",selected["id"])
            QMessageBox.critical(self,"Delete version",f"The copy could not be written, so nothing was deleted:\n{exc}"); return
        try:
            self.db.delete_transcript_run(selected["id"])
            self.logger.warning("Deleted transcript run %s; copy %s",selected["id"],target)
            self.refresh_recordings(); self._notify(f"The version was deleted. The copy made first: {target}")
        except Exception as exc: QMessageBox.critical(self,"Could not delete transcript",str(exc))

    def _keep_deleted(self, data, what=""):
        """The copy written before a recording or version is deleted. -> its path; an error when it is not whole on the disk."""
        folder=Path(self.config.get("backups_dir","backups"))/"deleted_recordings"
        folder.mkdir(parents=True,exist_ok=True)
        name=re.sub(r'[^A-Za-z0-9 ._-]+','_',Path(data["recording"]["filename"]).stem)[:60]+(f" {what}" if what else "")
        target=folder/f"{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        text=json.dumps(data,ensure_ascii=False,indent=1,default=str)
        target.write_text(text,encoding="utf-8")
        back=target.read_text(encoding="utf-8")
        if json.loads(back)["recording"]["id"]!=data["recording"]["id"]: raise OSError("the copy could not be read back")
        came_out.say("Copy before deleting",versions=(len(data["transcript_runs"]),len(json.loads(back)["transcript_runs"])),same=(text,back))
        return target

    def put_back_deleted(self):
        """v2.153: a deleted recording or version from its copy."""
        folder=Path(self.config.get("backups_dir","backups"))/"deleted_recordings"
        path,_kind=QFileDialog.getOpenFileName(self,"Put back a deleted recording or version",str(folder),"Copies made when deleting (*.json)")
        if not path:return
        try:
            data=json.loads(Path(path).read_text(encoding="utf-8")); done=self.db.put_back(data,self.current_campaign_id)
        except (OSError,ValueError) as exc:
            QMessageBox.information(self,"Put back",f"Nothing was put back: {exc}."); return
        except Exception as exc:
            self.logger.exception("Putting back %s failed",path); QMessageBox.critical(self,"Put back",f"Nothing was put back:\n{exc}"); return
        self.logger.info("Put back from %s: %s",path,done)
        kept=[json.loads(r.get("segments_json") or "[]") for r in data["transcript_runs"]]; now=[json.loads((self.db.run(r["id"]) or {"segments_json":"[]"})["segments_json"] or "[]") for r in data["transcript_runs"]]
        came_out.lines("Put back",[s for x in kept for s in x],[s for x in now for s in x],versions=(len(kept),sum(self.db.run(r["id"]) is not None for r in data["transcript_runs"])))
        self.refresh_recordings(); self.refresh_campaigns(self.current_campaign_id)
        self._notify(f"Put back: {done['name']}, {done['versions']} transcript version(s), {done['reviewed']:,} Reviewed line(s). The copy stays where it is.")

    def delete_selected_recording(self):
        """v2.31.3: remove one recording and all its transcript versions from the program, after a backup.
        The audio file is never deleted. Reviewed work needs a second, typed confirmation."""
        rid = self.selected_recording_id()
        if not rid:
            self._notify("Select a recording first."); return
        rec = self.db.get_recording(rid)
        if not rec: return
        runs = self.db.transcript_runs(rid)
        if any(editor.run["recording_id"] == rid for editor in self._open_editors):
            QMessageBox.information(self, "Delete recording", "A transcript of this recording is open: close its editor, roll finder or other window first."); return
        if self._audio_worker_running() and (self.active_recording_id == rid or {self._diarizing_run_id, getattr(self, "_readings_run", None)} & {r["id"] for r in runs}):
            QMessageBox.information(self, "Delete recording", "This recording is being transcribed or identified. Wait for it to finish."); return
        if self.db.is_being_processed(rid):
            QMessageBox.information(self, "Delete recording", "The processing queue is working on this recording. Wait for it to finish."); return
        reviewed = sum(int(r["reviewed_count"] or 0) for r in runs)
        backup_dir = Path(self.config.get("backups_dir", "backups")) / "deleted_recordings"
        text = (f"Remove “{rec['filename']}” from Local SessionKeeper?\n\n"
                f"This deletes its {len(runs)} transcript version(s), their edit history, saved speaker turns and queue entries"
                + (f", including {reviewed} reviewed segment(s)" if reviewed else "") + ".\n\n"
                f"A backup of all of it is saved first to:\n{backup_dir}\n\n"
                "The audio file itself is NOT deleted, and learned voices are kept. Obsidian notes already exported are not touched.")
        if QMessageBox.question(self, "Delete recording", text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if reviewed:
            typed, ok = QInputDialog.getText(self, "Delete reviewed work",
                f"This recording has {reviewed} reviewed segment(s). Type DELETE to remove it (a backup is still saved).")
            if not ok or typed.strip() != "DELETE":
                self._notify("Nothing was deleted."); return
        try:
            target = self._keep_deleted(self.db.export_recording(rid))
        except Exception as exc:
            self.logger.exception("Backup before deleting recording %s failed", rid)
            QMessageBox.critical(self, "Delete recording", f"The backup could not be written, so nothing was deleted:\n{exc}"); return
        try:
            count = self.db.delete_recording(rid)
        except Exception as exc:
            self.logger.exception("Deleting recording %s failed", rid)
            QMessageBox.critical(self, "Delete recording", f"Could not delete the recording:\n{exc}"); return
        self.logger.warning("Deleted recording %s (%s) with %s transcript version(s); backup %s", rec["filename"], rid, count, target)
        self.refresh_recordings(); self.refresh_campaigns(self.current_campaign_id); self.refresh_jobs()
        self.statusBar().showMessage(f"Removed {rec['filename']} · backup saved to {target}", 15000)

    def view_selected_transcript(self):
        """Edit transcript: open a version in the editor (asks which one when there are several)."""
        rid, runs = self._runs_for_selected()
        if not runs: return
        run = runs[0]
        # v2.43: open the version the ◀ ▶ arrows in the recordings table show; hold Shift to choose from the list
        from PySide6.QtWidgets import QApplication
        stats = getattr(self, "_run_stats", {}).get(rid) or []
        pos = getattr(self, "_stats_pos", {}).get(rid, 0)
        shown = stats[pos]["id"] if 0 <= pos < len(stats) else None
        ask = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)
        if len(runs) > 1 and shown and not ask and any(r["id"] == shown for r in runs):
            run = next(r for r in runs if r["id"] == shown)
        elif len(runs) > 1:
            labels = [self._version_label(r) for r in runs]
            choice, ok = QInputDialog.getItem(self, "Edit transcript", "Choose a version to edit:", labels, 0, False)
            if not ok:
                return
            run = runs[labels.index(choice)]
        self._show_editor(run, rid)

    def open_points(self):
        """v2.83: What happened of the selected session, of its most Reviewed version (v2.141: without the editor on screen)."""
        rid = self.selected_recording_id()
        run = self.db.best_run(rid) if rid else None
        if run is None:
            self._notify("Select a session with a transcript first."); return
        self._open_beside(run, rid, lambda e: e.points_window())

    def load_points_folder(self):
        """v2.83: a folder of AI points, one text file per session named after its title or recording: suggestions for
        every session whose name matches (points you kept, changed or dismissed stay, as with one file)."""
        from .points_text import file_for_session, parse_points
        from .session_points import merge, settle_names
        start = "export/AI points" if Path("export/AI points").is_dir() else "export"
        folder = QFileDialog.getExistingDirectory(self, "Folder with a points file per session", start)
        if not folder or not self.current_campaign_id:
            return
        files = {p.stem: p for p in Path(folder).glob("*.txt")}
        party = sorted(c for c in self.db.player_characters(self.current_campaign_id).values() if c)
        found, refused = [], []
        for rec in self.db.recordings(self.current_campaign_id):
            names = [str(rec["display_title"] or ""), Path(rec["filename"]).stem]
            path = files.get(file_for_session(names, files))
            run = self.db.best_run(rec["id"]) if path else None
            if run is not None:
                length = max((float(s.get("end") or 0) for s in json.loads(run["segments_json"] or "[]")), default=0.0)
                points, bad = parse_points(path.read_text(encoding="utf-8-sig", errors="replace"), length, party)
                if bad:   # v2.152: it was not said
                    refused.append(f"{names[0] or names[1]}: {len(bad)}, such as \u201c{bad[0][:80]}\u201d")
                if points:
                    found.append((rec["id"], names[0] or names[1], settle_names(points, party)))
        left_out = ("\n\nLeft out (after the end of the session, or not to be read):\n" + "\n".join(refused)) if refused else ""
        if not found:
            QMessageBox.information(self, "Load AI points", "Nothing to add." + left_out if refused else
                                    "No file in that folder has the name of a session of this campaign (its title in the list, or the recording's file name)."); return
        listed = "\n".join(f"{name}: {len(points)} points" for _rid, name, points in found)
        if QMessageBox.question(self, "Load AI points", f"Add these as suggestions to check?\n\n{listed}\n\nThey take the place of suggestions you have not touched; points you kept, "
                                "changed or dismissed stay." + left_out, QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
            return
        total = 0
        for rid, _name, points in found:
            add, remove = merge(self.db.session_points(rid), points)
            self.db.change_session_points(rid, add=[dict(p, source="ai") for p in add], remove=remove); total += len(add)
        for editor in self._open_editors:
            editor._update_tool_counts()
            if getattr(editor, "_points_win", None) is not None:
                editor._points_win.refill()
        from .activity_log import result as log_result
        log_result("Load AI points", f"{len(found)} sessions", f"{total} points")
        self._notify(f"{total} point(s) to check in {len(found)} session(s): right-click a session → 📜 What happened.")

    def open_transcript_at(self, run_id, start):
        """v2.50.1: open (or bring forward) one transcript version at the line said at `start` seconds."""
        editor = next((e for e in self._open_editors if e.run["id"] == run_id), None)
        if editor is None:
            row = self.db.run_owner(run_id)
            run = next((r for r in self.db.transcript_runs(row["recording_id"]) if r["id"] == run_id), None) if row else None
            if run is None:
                self._notify("That transcript version no longer exists."); return False
            editor = self._show_editor(run, row["recording_id"])
        if editor is None:
            return False
        editor.show(); editor.raise_(); editor.activateWindow()
        QTimer.singleShot(50, lambda: editor.go_to_time(start))
        return True

    def work_out_rolls(self, run_ids, parent=None):
        """v2.111: find the rolls of these transcript versions again and save their figures, as opening and closing each roll finder would, without
        showing it. Transcripts and your choices are not changed. -> what changed, in a line ("" when stopped before the first)."""
        from PySide6.QtWidgets import QApplication
        from .activity_log import result as log_result
        from .notices import hushed
        from .roll_finder_dialog import news
        done, left, count = 0, [], {"new": 0, "changed": 0, "gone": 0}
        bar = WorkBar("Campaign summary", parent or self, "Finding the rolls again…"); bar.setWindowModality(Qt.ApplicationModal); bar.show()
        try:
            for n, run_id in enumerate(run_ids):
                row, owner = self.db.run(run_id), self.db.run_owner(run_id)
                if row is None or owner is None:
                    continue
                name = Path(owner["filename"]).stem; bar.say(f"Session {n + 1} of {len(run_ids)}: finding the rolls of {name} again…"); QApplication.processEvents()
                if bar.wasCanceled():
                    break
                if self._diarizing_run_id == run_id:
                    left.append(f"{name} (Identify speakers is writing to it)"); continue
                editor = next((e for e in self._open_editors if e.run["id"] == run_id), None); hidden = editor is None
                if hidden and self._unsaved_draft(run_id):
                    left.append(f"{name} (has edits that were not saved: open it once)"); continue
                before = self.db.roll_log(run_id)
                try:
                    with hushed():
                        if hidden:
                            rec = self.db.get_recording(row["recording_id"])
                            editor = TranscriptEditor(dict(row, recording_name=owner["filename"]), self, None, [], [], {}, self.config.get("backups_dir", "backups"), None, str(self.db.path), None,
                                                      name_db=self.db, campaign_id=rec["campaign_id"])
                        shown = getattr(editor, "_roll_finder", None); window = editor.roll_finder(quiet=True)
                        figures = getattr(window, "_progress_figures", None)
                        if figures and self.db.meta_get(ROLL_PROGRESS_KEY.format(run_id)):   # the main window's Rolls checked, where there was one
                            self.db.meta_set(ROLL_PROGRESS_KEY.format(run_id), json.dumps({"pct": int(figures[0]), "done": int(figures[1]), "rows": int(figures[2])}))
                        if window is not None and window is not shown:
                            window.deleteLater()
                    after = self.db.roll_log(run_id)
                    changed = news(before, after) or {"new": [] if before else after, "changed": after if before else {}, "gone": 0}   # None: nothing to compare with
                    count["new"] += len(changed["new"]); count["changed"] += len(changed["changed"]); count["gone"] += changed["gone"]; done += 1
                except Exception:
                    self.logger.exception("Rolls of %s could not be worked out again", name); left.append(f"{name} (see the log)")
                finally:
                    if hidden and editor is not None:
                        editor._discard_unsaved = True; editor.reject(); editor.deleteLater()
        finally:
            bar.end()
        log_result("Campaign figures worked out again", f"{done} sessions", f"{count['new']} new rows", f"{count['changed']} read differently", f"{count['gone']} gone")
        if not done and not left:
            return ""
        self.refresh_recordings()
        return (f"Worked out again: {done} session(s). {count['new']} rolls or damage rows new, {count['changed']} read differently, {count['gone']} gone." +
                (f" Left out: {'; '.join(left)}." if left else ""))

    def search_transcripts(self):
        """v2.65: Search transcripts: find words in every transcript of the selected campaign (one window per campaign)."""
        cid = self.current_campaign_id
        if not cid:
            self._notify("Select a campaign first: Search transcripts looks through its transcripts."); return
        open_one = getattr(self, "_search_windows", {}).get(cid)
        try:
            if open_one is not None and open_one.isVisible():
                open_one.reload(); open_one.showNormal() if open_one.isMinimized() else open_one.show()
                open_one.raise_(); open_one.activateWindow(); open_one.query.setFocus(); open_one.query.selectAll()
                return open_one
        except RuntimeError:
            pass
        from .search_window import TranscriptSearchDialog
        camp = self.db.get_campaign(cid)
        dlg = TranscriptSearchDialog(camp["name"] if camp else "campaign",
                                     lambda all_versions, c=cid: self._campaign_transcripts_live(c, all_versions),
                                     self.open_transcript_at, self)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        self._search_windows = getattr(self, "_search_windows", {}); self._search_windows[cid] = dlg
        dlg.destroyed.connect(lambda *_, c=cid: getattr(self, "_search_windows", {}).pop(c, None))
        dlg.show(); dlg.query.setFocus()
        return dlg

    def _campaign_transcripts_live(self, campaign_id, all_versions=False):
        """The campaign's transcripts, with the text in any open editor (edits not yet saved) in place of the saved copy."""
        runs = self.db.campaign_transcripts(campaign_id, all_versions)
        live = {}
        for editor in list(self._open_editors):
            try:
                live[editor.run["id"]] = ([editor._row_segment(r) for r in range(editor.table.rowCount())],
                                          dict(editor.speaker_map))
            except Exception:
                continue
        for run in runs:
            if run["run_id"] in live:
                run["segments"], run["speaker_map"] = live[run["run_id"]]
        return runs

    def _show_editor(self, run, rid, hidden=False):
        """The editor for one version, or None when it cannot be opened now. hidden: made, but not put on the screen (_open_beside)."""
        if self._diarizing_run_id == run["id"]:
            QMessageBox.information(self, "Speaker identification running", "Speaker identification is still writing to this transcript version. Open the editor after it finishes so your edits are not overwritten.")
            return
        open_one = next((editor for editor in self._open_editors if editor.run["id"] == run["id"]), None)
        if open_one is not None:
            # v2.58: bring the open editor forward (it may be behind this window) instead of a message box
            if not open_one.isVisible():   # v2.141: it ran for its roll finder
                open_one.come_up(); return
            open_one.showNormal() if open_one.isMinimized() else open_one.show()
            open_one.raise_(); open_one.activateWindow()
            self._notify("That transcript version is already open: brought its editor to the front.")
            return
        # v2.58: opening takes a few seconds; show that it is working (it looked as if the double-click did nothing)
        from PySide6.QtWidgets import QApplication
        if getattr(self, "_opening_editor", False):
            return None   # a second double-click while the first is still opening
        self._opening_editor = True
        self.statusBar().showMessage("Opening…" if hidden else "Opening the transcript editor…", 10000)
        try:
            with saying("Opening this transcript…" if hidden else "Opening the transcript editor…", self, key=f"open|{run['id']}"):
                return self._build_editor(run, rid, hidden=hidden)
        finally:
            self._opening_editor = False
            self.statusBar().clearMessage()

    def _build_editor(self, run, rid, minimised=False, hidden=False):
        """minimised (v2.122): opened from the phone page, so it does not come up over what is on the screen. hidden (v2.141): only for its other windows."""
        rec = self.db.get_recording(rid)
        run = dict(run)
        run["recording_name"] = rec["filename"] if rec else ""
        self.logger.info("Transcript editor opened | recording=%s | run=%s", run["recording_name"], run["id"])
        vocabulary = []
        alias_map = {}
        book_terms = []
        if rec:
            # v2.46: book names are passed apart (matched more strictly); they were mixed in with the campaign names
            # v2.47: with each book's level (books set to Off are left out)
            book_terms = [(t, level) for t, _book, level in self.db.book_names(rec["campaign_id"])]
            dictionary_rows=self.db.campaign_dictionary_entries(rec["campaign_id"])
            vocabulary.extend(x["canonical_name"] for x in dictionary_rows if x["approved_for_whisper"])
            vocabulary.extend(a.strip() for x in dictionary_rows for a in str(x["also_known_as"] or "").split(",") if a.strip())
            alias_map={x["heard_text"]:x["intended_text"] for x in self.db.campaign_mishearings(rec["campaign_id"])}
        edit_events = self.db.transcript_edit_events(run['id']) if hasattr(self.db, "transcript_edit_events") else []
        dlg = TranscriptEditor(run, self, rec["original_path"] if rec else None, vocabulary, edit_events,
            alias_map, self.config.get("backups_dir", "backups"), None,
            str(self.db.path), self.logger,
            name_db=self.db, campaign_id=rec["campaign_id"] if rec else None, book_terms=book_terms)
        dlg.setModal(False)
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        self._open_editors.append(dlg)
        try:   # v2.66: what Reviewed lines and the speaker mapping were when it opened (voiceprints are saved only on a change)
            self._open_signatures = getattr(self, "_open_signatures", {})
            self._open_signatures[run["id"]] = review_signature(json.loads(run.get("segments_json") or "[]"),
                                                                json.loads(run.get("speaker_map_json") or "{}"))
        except Exception:
            pass
        dlg.finished.connect(lambda result, editor=dlg, run_id=run["id"]: self._transcript_editor_finished(editor, run_id, result))
        dlg.keep_out_of_sight() if hidden else dlg.showMinimized() if minimised else dlg.show()
        # v2.65: open on the line you were on when you closed this transcript last (a line asked for, e.g. from the roll
        # finder's summary, is gone to after this and wins)
        from .window_state import get_value
        try:
            last = get_value(f"editor_line/{run['id']}", None)
            if last is not None:
                QTimer.singleShot(0, lambda t=float(last), e=dlg: e.go_to_time(t))
        except (TypeError, ValueError):
            pass
        return dlg

    # ------------------------------------------------ v2.20: import / report / learning
    @staticmethod
    def _run_choice_label(r):
        return f"{str(r['created_at'])[:16]} · {r['model_name']} · {r['reviewed_count']} reviewed of {r['segment_count']} segments · {r['id'][:8]}"

    def _unsaved_draft(self, run_id):
        """Edits the editor could not save in its version (the program stopped): it asks about them when it is opened."""
        return (Path(self.config.get("backups_dir", "backups")) / "transcript_drafts" / f"{run_id}.json").exists()

    def import_reviewed_work(self):
        rid = self.selected_recording_id()
        if not rid:
            self._notify("Select a recording first."); return
        runs = self.db.transcript_runs(rid)
        if len(runs) < 2:
            QMessageBox.information(self, "Need two versions", "This recording has only one transcript version. Transcribe it again (for example with the levelled audio), then import your reviewed work onto the new version."); return
        labels = [self._run_choice_label(r) for r in runs]
        best = max(range(len(runs)), key=lambda i: runs[i]["reviewed_count"])
        src_label, ok = QInputDialog.getItem(self, "Import reviewed work", "Copy the speaker work FROM this version:", labels, best, False)
        if not ok: return
        others = [l for l in labels if l != src_label]
        tgt_label, ok = QInputDialog.getItem(self, "Import reviewed work", "…onto this version (anything you already reviewed there is never changed):", others, 0, False)
        if not ok: return
        source, target = runs[labels.index(src_label)], runs[labels.index(tgt_label)]
        modes = ["Speakers + text and timestamps only where I edited the text (recommended)",
                 "Speakers + text and timestamps of ALL reviewed clips",
                 "Let me choose clip by clip…",
                 "Speakers only (keep the new transcript's text)"]
        mode, ok = QInputDialog.getItem(self, "Import reviewed work", "What should be carried over from the reviewed clips?", modes, 0, False)
        if not ok: return
        busy = {self._diarizing_run_id} | {e.run["id"] for e in self._open_editors}
        if source["id"] in busy or target["id"] in busy:
            QMessageBox.information(self, "Version in use", "Close the transcript editor (and wait for any speaker identification) for both versions first, so nothing is overwritten."); return
        if self._unsaved_draft(source["id"]) or self._unsaved_draft(target["id"]):   # v2.153: the question about it came afterwards, with Yes for the older lines
            QMessageBox.information(self, "Edits that were not saved", "One of the two versions has edits that were not saved. Open it once in the transcript editor and answer the question about them, then import."); return
        try:
            tgt_map = json.loads(target["speaker_map_json"] or "{}")
            src_segs = json.loads(source["segments_json"] or "[]")
            tgt_segs = json.loads(target["segments_json"] or "[]")
            edited = edited_clip_keys(src_segs, json.loads(source["raw_segments_json"] or "[]"))
            text_clips = set()
            if mode == modes[0]:
                text_clips = edited
            elif mode == modes[1]:
                text_clips = {row["key"] for row in describe_clips(src_segs, tgt_segs, edited)}
            elif mode == modes[2]:
                dialog = ImportClipsDialog(describe_clips(src_segs, tgt_segs, edited), self)
                if not dialog.exec(): return
                text_clips = dialog.chosen_keys()
            try:   # v2.64.2: lines removed as duplicates in the target version are not carried over again
                skip = json.loads(self.db.meta_get(f"removed_lines|{target['id']}") or "[]") if hasattr(self.db, "meta_get") else []
            except Exception:
                skip = []
            new_segs, new_map, report = import_reviewed(src_segs, json.loads(source["speaker_map_json"] or "{}"), tgt_segs, tgt_map,
                                                        text_clips=text_clips, skip_lines=skip)
            if not report["source_reviewed"]:
                QMessageBox.information(self, "Nothing to import", "The source version has no segments ticked Reviewed with a speaker."); return
            summary = summarise_import(report, new_map)
            if QMessageBox.question(self, "Import reviewed work", summary + "\n\nApply this to the selected version? A full copy of it is kept in its edit history.",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
                return
            text = "\n".join(sg.get("text", "") for sg in new_segs)
            self.db.update_transcript_run(target["id"], text, json.dumps(new_segs, ensure_ascii=False), json.dumps(new_map, ensure_ascii=False), force_snapshot=True)
            saved = json.loads(self.db.run(target["id"])["segments_json"] or "[]")
            came_out.lines("Reviewed work imported", new_segs, saved)
            came_out.reviewed_kept("Reviewed there already", [s for s in tgt_segs if s.get("speaker_confirmed")], saved)
            self._write_run_exports(target["id"])
            self.logger.info("Imported reviewed work %s -> %s | %s", source["id"], target["id"], {k: v for k, v in report.items() if k != "speaker_ids"})
            self.refresh_recordings()
            self.statusBar().showMessage("Reviewed work imported. Run Identify / re-check speakers to label the rest.", 15000)
        except Exception as exc:
            self.logger.exception("Import of reviewed work failed")
            QMessageBox.critical(self, "Import failed", str(exc))

    def show_last_recheck_report(self):
        rid = self.selected_recording_id()
        if not rid:
            self._notify("Select a recording first."); return
        for r in self.db.transcript_runs(rid):
            try: info = (json.loads(r["metadata_json"] or "{}")).get("last_recheck")
            except Exception: info = None
            if info:
                text = f"Run {r['id'][:8]} · {info.get('at', '')}\n\n{info.get('summary', '')}"
                if not info.get("has_embeddings"):
                    text += "\n\nNote: this check had no voice embeddings, so clusters were matched only from your reviewed segments."
                TextReportDialog("Last speaker re-check report", text, self).exec()
                return
        self._notify("No speaker re-check has been saved for this recording yet.")

    def learn_from_edits(self):
        if not self.current_campaign_id:
            self._notify("Select a campaign first."); return
        dlg = LearnedCorrectionsDialog(self.db, self.current_campaign_id, self)
        if dlg.exec() and getattr(dlg, "added", 0):
            self.logger.info("Learned %s correction(s) from edits for campaign %s", dlg.added, self.current_campaign_id)
            QMessageBox.information(self, "Vocabulary updated", f"{dlg.added} correction(s) added. They are used the next time you transcribe, and the editor will suggest them.")

    def _transcript_editor_finished(self, editor, run_id, result):
        try:   # v2.65: remember the line you were on
            from .window_state import set_value
            row = editor.table.currentRow()
            if row >= 0:
                set_value(f"editor_line/{run_id}", float(editor._row_segment(row)["start"]))
        except Exception:
            pass
        import time
        began=time.perf_counter()
        try:
            editor.flush_autosave()
            editor.mark_saved()
            self._write_run_exports(run_id)
            self.logger.info("Transcript editor closed for run %s (result=%s) | save_ms=%.0f",run_id,result,(time.perf_counter()-began)*1000)
        except Exception as exc:
            self.logger.exception("Could not finish transcript autosave/export for %s",run_id)
            QMessageBox.critical(self,"Transcript save issue",f"The editor closed, but the final save/export reported an error:\n{exc}")
        try: self._open_editors.remove(editor)
        except ValueError: pass
        try: self.update_voiceprints_from_review(run_id, quiet=True, only_if_changed=True)
        except Exception: self.logger.exception("Could not update voiceprints for run %s", run_id)
        self.refresh_recordings()

    def update_voiceprints_from_review(self, run_id, quiet=False, only_if_changed=False):
        """v2.65: voiceprints saved again from the lines marked Reviewed now (when the editor closes), using the voice
        groups the last speaker identification of this transcript saved: no new run. Transcripts identified before
        v2.65 have none saved: one more speaker identification run saves them. -> number of voiceprints saved.
        v2.66: only_if_changed (the editor closing): nothing is done when no Reviewed tick or speaker mapping changed
        since the editor opened or since voiceprints were last saved. The database is read here (connections are
        thread-bound); the voiceprints are worked out on a background thread so the window keeps painting."""
        from .speaker_recheck import voiceprints_from_review
        row = self.db.run(run_id)
        if not row:
            return 0
        try:
            segments = json.loads(row['segments_json'] or "[]")
            speaker_map = json.loads(row['speaker_map_json'] or "{}")
        except Exception:
            return 0
        signature = review_signature(segments, speaker_map)
        if only_if_changed:
            opened = getattr(self, "_open_signatures", {}).pop(run_id, None)
            saved = self.db.meta_get(VOICEPRINT_SIG_KEY.format(run_id)) if hasattr(self.db, "meta_get") else None
            if signature in (opened, saved):
                self.logger.info("Voiceprints not saved again for run %s: no Reviewed tick or speaker mapping changed", run_id)
                return 0
        turns, centroids = self.db.voice_basis(run_id)
        if not turns or not centroids:
            if not quiet:
                self._notify("This transcript has no saved voice groups yet: run Identify speakers on it once (v2.65 or later); "
                             "after that, closing the editor saves voiceprints from your Reviewed lines.")
            return 0
        rec = self.db.get_recording(row['recording_id'])
        if not rec:
            return 0
        prints = run_blocking_in_thread(voiceprints_from_review, segments, turns, centroids, speaker_map, parent=self,
                                        label="Saving voiceprints from your Reviewed lines…")
        if hasattr(self.db, "meta_set"):
            self.db.meta_set(VOICEPRINT_SIG_KEY.format(run_id), signature)
        if not prints:
            if self.db.has_voiceprints(run_id):   # v2.153: a voice learned under a name you corrected since stayed for ever
                self.db.save_voiceprints(rec['campaign_id'], run_id, [])
                self.logger.info("Voiceprints of run %s taken back: no voice group has enough Reviewed lines of one person now", run_id)
                self._notify("The voices learned from this transcript were taken back: its Reviewed lines no longer show one person clearly enough.")
            return 0
        self.db.save_voiceprints(rec['campaign_id'], run_id, prints)
        self.logger.info("Voiceprints saved from Reviewed lines for run %s: %s", run_id,
                         ", ".join(f"{p['name']} {p['seconds']:.0f}s" for p in prints))
        tip = self._sessions_to_recheck(rec['campaign_id'], exclude=row['recording_id'])
        self._notify(f"Voiceprints saved from your Reviewed lines: " + ", ".join(sorted({p['name'] for p in prints}))
                     + (f". Sessions that would gain most from Identify speakers: {tip}." if tip else "."))
        return len(prints)

    def _sessions_to_recheck(self, campaign_id, exclude=None, limit=3):
        """v2.65: the recordings of this campaign with the lowest share of Reviewed lines (their latest transcript), for
        the note after voiceprints are saved: those gain most from a speaker identification with the new voiceprints."""
        cands = [r for r in self.db.newest_runs(campaign_id) if r['recording_id'] != exclude and (r['segment_count'] or 0) > 0]
        cands.sort(key=lambda r: (r['reviewed_count'] or 0) / max(1, r['segment_count']))
        return ", ".join(f"{Path(r['filename']).stem} ({100 * (r['reviewed_count'] or 0) // max(1, r['segment_count'])}% reviewed)"
                         for r in cands[:limit])

    def diarize_selected(self, queued=False, rid=None):
        rid = rid or self.selected_recording_id()
        if not rid:
            self._notify("Select a recording first.")
            return
        runs = self.db.transcript_runs(rid)
        if not runs:
            if queued and self._queue_active_task_id:
                self._queue_active_task_failed=True; self._last_task_error="this recording has no transcript yet"
                self.logger.error("Queued speaker identification skipped: no transcript exists for recording %s",rid)
            else:
                QMessageBox.information(self, "Transcribe first", "Run a Whisper transcription before identifying speakers.")
            return
        if queued:
            run=runs[0]
        else:
            labels = [f"{r['model_name']} · {r['device']} · {r['compute_type']} · {r['created_at']} · {r['id'][:8]}" for r in runs]
            choice, ok = QInputDialog.getItem(self, "Choose transcript", "Identify speakers in which transcript version?", labels, 0, False)
            if not ok: return
            run = runs[labels.index(choice)]
        if self._card_busy():
            QMessageBox.information(self, "Busy", "Another audio-processing stage is already running, here or in an editor. Wait for it to finish before identifying speakers.")
            return
        # Speaker identification rewrites the run's segments. An open editor would later
        # autosave its older copy over the result (or vice versa), so require it to be closed.
        if any(editor.run["id"] == run["id"] for editor in self._open_editors):
            message = "Close the transcript editor for this version before identifying speakers. Both would write to the same transcript and one would overwrite the other."
            if queued and self._queue_active_task_id:
                self._queue_active_task_failed=True; self._last_task_error="its transcript editor was open"
                self.logger.error("Queued speaker identification skipped: transcript editor is open for run %s", run["id"])
            else:
                QMessageBox.information(self, "Transcript editor open", message)
            return
        if self._unsaved_draft(run["id"]):   # v2.153
            if queued and self._queue_active_task_id:
                self._queue_active_task_failed = True; self._last_task_error = "it has edits that were not saved: open it once in the editor"
                self.logger.error("Queued speaker identification skipped: a draft of run %s was not recovered", run["id"])
            else:
                QMessageBox.information(self, "Edits that were not saved", "This version has edits that were not saved. Open it once in the transcript editor and answer the question about them, then identify the speakers.")
            return
        token = ""
        try:
            from .credentials import get_huggingface_token
            token = get_huggingface_token()
        except Exception as exc:
            self.logger.warning("Windows Credential Manager unavailable: %s", exc)
        if not token:
            token, ok = QInputDialog.getText(self, "Hugging Face access token",
                "pyannote requires accepted model terms and a Hugging Face read token. Save it securely in Windows Credential Manager?", QLineEdit.Password)
            if not ok or not token.strip():
                return
            remember = QMessageBox.question(self, "Save token securely",
                "Store this token in Windows Credential Manager so you do not need to enter it again?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if remember == QMessageBox.Yes:
                try:
                    from .credentials import set_huggingface_token
                    set_huggingface_token(token.strip())
                except Exception as exc:
                    QMessageBox.warning(self, "Secure storage unavailable", f"Could not save token securely; it will only be used for this run.\n\n{exc}")
        rec = self.db.get_recording(rid)
        if not rec or not Path(rec['original_path']).is_file():
            QMessageBox.warning(self, "Recording unavailable", "The original recording could not be found.")
            return
        self._diarization_last_error = False
        self._diarization_status_text = "Speaker identification started…"
        self._diarizing_run_id = run['id']
        self._voice_follow = None
        self._follow_title = ""   # v2.104.1: Identify speakers itself, not a step after it
        self._run_starting()
        self.diarization_thread = QThread(self)
        # Diarization is a separate stage; the user-selected device is used only after transcription has finished.
        device = self.config.get('diarization_device', 'cpu')
        from .campaign_settings import settings_for
        cfg = settings_for(self.config, self.db, rec['campaign_id'])   # v2.82 (N170)
        self.diarization_worker = DiarizationWorker(
            run['id'], rid, rec['original_path'], run['segments_json'], token.strip(), device,
            self.config.get('recordings_dir','recordings'),
            min_speakers=int(cfg.get('diarization_min_speakers', 0) or 0),
            num_speakers=int(cfg.get('diarization_num_speakers', 0) or 0),
            max_speakers=int(cfg.get('diarization_max_speakers', 0) or 0),
            speaker_map_json=run['speaker_map_json'] or "{}",
            stored_prints_json=json.dumps(self.db.voiceprints(rec['campaign_id'], exclude_run_id=run['id'], share_across=bool(cfg.get('voiceprints_share_across_campaigns', True)))),
            match_threshold=float(cfg.get('diarization_match_threshold', 0.60) or 0.60),
            short_unknown_seconds=float(cfg.get('diarization_short_unknown_seconds', 0) or 0),   # v2.77 (N20)
            timing_path=str(Path(self.config.get('data_dir', 'data')) / "diarization_timing.json"))   # v2.57.1
        self.diarization_worker.moveToThread(self.diarization_thread)
        self.diarization_thread.started.connect(self.diarization_worker.run)
        self._diarization_cancelled = False
        self.diarization_progress = WorkBar("Identifying speakers", self, "Starting speaker identification…")
        self.diarization_progress.setWindowModality(Qt.NonModal)   # v2.50.3: the main window stays usable
        self.diarization_progress.canceled.connect(self.cancel_diarization)   # the Stop button, ✕ or Esc
        self.diarization_progress.show()
        self.diarization_worker.progress.connect(self.on_diarization_progress)
        self.diarization_worker.progress_detail.connect(self.on_diarization_progress_detail)   # v2.57.1
        self.diarization_worker.finished.connect(self.on_diarization_finished)
        self.diarization_worker.failed.connect(self.on_diarization_failed)
        self.diarization_worker.finished.connect(self.diarization_thread.quit)
        self.diarization_worker.failed.connect(self.diarization_thread.quit)
        self.diarization_worker.finished.connect(self.diarization_worker.deleteLater)
        self.diarization_worker.failed.connect(self.diarization_worker.deleteLater)
        self.diarization_worker.cancelled.connect(self.on_diarization_cancelled)
        self.diarization_worker.cancelled.connect(self.diarization_thread.quit)
        self.diarization_worker.cancelled.connect(self.diarization_worker.deleteLater)
        self.diarization_thread.finished.connect(self.on_diarization_thread_finished)
        self.diarization_thread.finished.connect(self.diarization_thread.deleteLater)
        self.diarization_thread.start()
        self.statusBar().showMessage("Speaker identification started…")

    def on_diarization_progress(self, message):
        self.statusBar().showMessage(message)
        if getattr(self, "diarization_progress", None):
            self.diarization_progress.say(message)
        self.logger.info("Speaker identification: %s", message)

    def on_diarization_progress_detail(self, message, percent):
        """v2.57.1: time left and a filling bar while pyannote reports its batches (the bar stays busy before that)."""
        self.statusBar().showMessage(message)
        dialog = getattr(self, "diarization_progress", None)
        if dialog is not None:
            dialog.say(message, percent)
        value = int(percent) // 10
        if value != getattr(self, "_diarization_logged_tenth", None):   # the log gets one line per 10%
            self._diarization_logged_tenth = value
            self.logger.info("Speaker identification: %s", message)

    def _match_voices_after(self, run_id):
        """v2.83: Match voices by itself after Identify speakers (Audio settings): the lines whose voice is at least 90% sure
        get that person. Reviewed lines are never changed. -> True when it has started; the queue goes on when it ends."""
        from . import line_voice as lv
        from .campaign_settings import settings_for
        from .voice_match_worker import VoiceMatchWorker
        try:
            row = self.db.run(run_id)
            rec = self.db.get_recording(row["recording_id"]) if row else None
            cfg = settings_for(self.config, self.db, rec["campaign_id"]) if rec else {}
            if not rec or not cfg.get("match_voices_after_identify", True) or any(editor.run["id"] == run_id for editor in self._open_editors):
                return False
            segments, mapping = json.loads(row["segments_json"] or "[]"), json.loads(row["speaker_map_json"] or "{}")
            fresh = lv.give_ids(segments, run_id)   # a transcript never opened in the editor
            own, others, roles, recs = lv.learning_lines(rec["id"], segments, mapping, self.db.reviewed_versions(
                rec["campaign_id"], run_id, bool(cfg.get("voiceprints_share_across_campaigns", True))))
            lines = {s["_edit_id"]: (rec["id"], lv.line_key(s)) for s in segments if not s.get("speaker_confirmed") and lv.has_sound(s)}
            if not lines or not lv.enough(own, others):
                self.logger.info("Match voices after Identify speakers: skipped for run %s (lines=%d, Reviewed lines to learn from=%d)", run_id, len(lines), len(own) + len(others))
                return False
            if fresh:
                self.db.save_line_ids(run_id, segments)
            token = ""
            try:
                from .credentials import get_huggingface_token
                token = get_huggingface_token()
            except Exception:
                pass
            known = {k: lv.unpack(v) for k, v in self.db.line_voices(recs).items()}
            worker = VoiceMatchWorker(self.config.get("recordings_dir", "recordings"), rec["id"], rec["original_path"], lines, own, others, known, token,
                                      self.config.get("diarization_device", "cpu"), overlaps=self.db.overlaps(rec["id"]))
        except Exception:
            self.logger.exception("Match voices after Identify speakers could not start"); self._step_not_done("Match voices")
            return False
        self._voice_follow_roles = roles
        self._start_follow(worker, run_id, "Match voices", "Comparing each line's voice…", self._voices_after_done)
        return True

    def _start_follow(self, worker, run_id, title, label, done, failed=None):
        """v2.83: a run that follows Identify speakers, in the same place: one audio run at a time, Stop, and the queue
        waits until on_diarization_thread_finished has no step left."""
        thread = QThread(self); worker.moveToThread(thread)
        self._diarizing_run_id, self._follow_title = run_id, title
        bar = WorkBar(title, self, label); bar.setWindowModality(Qt.NonModal)
        bar.canceled.connect(worker.stop, Qt.DirectConnection)   # at once: the worker's own thread is busy
        worker.progress.connect(bar.say)
        worker.finished.connect(done); worker.failed.connect(failed or self._follow_failed)
        for signal in (worker.finished, worker.failed):
            signal.connect(thread.quit); signal.connect(worker.deleteLater)
        thread.started.connect(worker.run)
        thread.finished.connect(self.on_diarization_thread_finished); thread.finished.connect(thread.deleteLater)
        self.diarization_thread, self.diarization_worker, self.diarization_progress = thread, worker, bar   # one audio run at a time, as before
        thread.start(); bar.show()

    def prepare_readings(self):
        """v2.95: Transcript → Prepare other readings…: for the selected sessions, each one's most Reviewed version, one after the other."""
        from . import other_readings as o
        from .campaign_settings import settings_for
        from .readings_panel import kept_for
        title = "Prepare other readings"
        ids = self.selected_recording_ids()
        if not ids:
            self._notify("Select one or more sessions first."); return
        if self._card_busy():
            self._notify("Wait until the run that is going on has finished."); return
        todo, lines = [], 0
        with saying(f"Looking which lines of {len(ids)} session(s) could be listened to again…", self):
            sessions = [(rid, self.db.get_recording(rid), self.db.best_run(rid)) for rid in ids]
            for rid, rec, run in sessions:
                if not rec or run is None:
                    continue
                cfg = settings_for(self.config, self.db, rec["campaign_id"])
                if cfg.get("whisper_device", "cpu") != "cuda":
                    self._notify("Other readings need Whisper on the graphics card (Audio settings)."); return
                jobs = o.session_jobs(self.db, rec["campaign_id"], run, kept_for(self.db, run["id"])) if Path(rec["original_path"]).is_file() else []
                if jobs:
                    todo.append((run["id"], rec["id"])); lines += len(jobs)
        if not todo:
            self._notify("Nothing to listen to: every line was listened to or corrected already, or the recording file is not there."); return
        minutes = max(1, round(lines * o.SECONDS_PER_LINE / 60))
        if QMessageBox.question(self, title, f"Whisper listens again to {lines} lines of {len(todo)} session(s), about {minutes} minutes on the graphics card. You can go on working; Stop keeps what "
                                "was heard so far.\n\nNothing in the transcripts changes. In the editor, Show → “Another reading fits better” then lists the lines to look at.\n\nStart?") != QMessageBox.Yes:
            return
        self._readings_left, self._readings_done, self._readings_missed, self._readings_stopped = todo, [], [], False
        self._diarization_last_error, self._diarization_cancelled, self._diarization_status_text = "", False, "Other readings are ready"
        self._run_starting(); self._readings_next(None)

    def _readings_next(self, _run_id):
        """The next session of Prepare other readings. -> True when it has started (on_diarization_thread_finished comes back here)."""
        from . import other_readings as o
        from .campaign_settings import settings_for
        from .readings_panel import ReadingsWorker, kept_for
        while getattr(self, "_readings_left", None):
            run_id, rid = self._readings_left.pop(0)
            try:
                run, rec = self.db.run(run_id), self.db.get_recording(rid)
                jobs = o.session_jobs(self.db, rec["campaign_id"], run, kept_for(self.db, run_id))   # as it is now: you may have corrected lines meanwhile
                if not jobs:
                    continue
                cfg = settings_for(self.config, self.db, rec["campaign_id"])
                reader = o.Reader(rid, rec["original_path"], self.config.get("recordings_dir", "recordings"), cfg.get("whisper_model", "large-v3"), "cuda", cfg.get("whisper_compute_type", "float16"))
                worker = ReadingsWorker(reader, jobs, Path(rec["filename"]).stem)
            except Exception:
                self.logger.exception("Other readings could not start"); self._readings_missed.append(Path(self.db.get_recording(rid)["filename"]).stem if self.db.get_recording(rid) else "a session"); continue
            self._readings_run = run_id
            worker.part.connect(self._readings_part)
            self._start_follow(worker, run_id, "Other readings", "Loading Whisper…", self._readings_over, self._readings_failed)
            self._voice_follow, self._diarizing_run_id = (run_id, ["_readings_next"]), None   # it does not write to the transcript: the editor may open meanwhile
            return True
        self._readings_run = None
        lines, missed = sum(self._readings_done), self._readings_missed
        self._diarization_status_text = f"Other readings: {lines} lines listened to"
        self._notify(f"Other readings: {lines} lines listened to" + (" before you stopped it" if self._readings_stopped else "") + "." +
                     (f" It did not work for {', '.join(missed)} (see the log); what was heard there before is kept." if missed else "") +
                     (" Editor → Show → “Another reading fits better, and it matters” is the place to start." if lines else ""))
        return False

    def _readings_after(self, run_id):
        """v2.102: the last step after Identify speakers, when the setting is on (off by default): Prepare other readings for that
        version, without a question. -> True when it has started."""
        from .campaign_settings import settings_for
        try:
            row = self.db.run_owner(run_id)
            rec = self.db.get_recording(row["recording_id"]) if row else None
            cfg = settings_for(self.config, self.db, rec["campaign_id"]) if rec else {}
            if not cfg.get("readings_after_identify", False) or not Path(rec["original_path"]).is_file():
                return False
            if cfg.get("whisper_device", "cpu") != "cuda":
                self._notify("Other readings were not prepared: they need Whisper on the graphics card (Audio settings)."); return False
            from . import other_readings as o
            from .readings_panel import kept_for
            run = self.db.run(run_id)
            if not o.session_jobs(self.db, rec["campaign_id"], run, kept_for(self.db, run_id)):
                return False   # all listened to or corrected already
        except Exception:
            self.logger.exception("Other readings after Identify speakers could not start"); self._step_not_done("Other readings")
            return False
        self._readings_left, self._readings_done, self._readings_missed, self._readings_stopped = [(run_id, rec["id"])], [], [], False
        return self._readings_next(run_id)

    def _readings_failed(self, message):
        self._close_diarization_progress()
        self.logger.error("Other readings failed: %s", message)
        rec = self.db.run_owner(self._readings_run)
        self._readings_missed.append(Path(rec["filename"]).stem if rec else "a session")
        worker = self.diarization_worker
        if worker is not None and worker.stopped():   # you pressed Stop while it was still loading
            self._readings_left, self._readings_stopped = [], True

    def _readings_part(self, payload):
        from .readings_panel import keep
        try:
            keep(self.db, self._readings_run, json.loads(payload))
            for editor in self._open_editors:
                if editor.run["id"] == self._readings_run:
                    editor.readings.look_again()
        except Exception:
            self.logger.exception("Other readings could not be saved"); self._step_not_done("Other readings")

    def _readings_over(self, payload):
        from .activity_log import result as log_result
        data = json.loads(payload)
        log_result("Other readings prepared", f"{data['lines']} lines", f"{data['seconds']} s", "stopped" if data["stopped"] else "")
        self._readings_done.append(data["lines"])
        if data["stopped"]:
            self._readings_left, self._readings_stopped = [], True

    def _missed_after(self, run_id):
        """v2.83: listen to the speech with no line (Missed speech) after Identify speakers; what is heard is kept for the
        editor's window and nothing is added. -> True when it has started."""
        from . import missed_speech as ms
        from .campaign_settings import settings_for
        from .range_transcribe import RangeTranscriptionWorker
        try:
            row = self.db.run(run_id)
            rec = self.db.get_recording(row["recording_id"]) if row else None
            cfg = settings_for(self.config, self.db, rec["campaign_id"]) if rec else {}
            if not rec or not cfg.get("missed_speech_after_identify", True):
                return False
            if self.db.meta_get(f"missed_speech|{run_id}"):
                return False   # listened to before: the stretches you took off that list must not come back (Listen again… does it by hand)
            segments = json.loads(row["segments_json"] or "[]")
            found = ms.not_heard_yet(ms.spans(self.db.diarization_turns(run_id), segments), segments)
            if not found:
                return False
            clips = ms.clips_for(found)
            worker = RangeTranscriptionWorker(rec["id"], rec["original_path"], self.config.get("recordings_dir", "recordings"), clips[0][0], clips[-1][1],
                                              cfg.get("whisper_model", "large-v3"), cfg.get("whisper_device", "cpu"), cfg.get("whisper_compute_type", "int8"),
                                              0, ms.LISTEN["beam_size"], False, clips=clips, language=cfg.get("whisper_language", "en"),
                                              options=ms.LISTEN, what="Listening to piece")
        except Exception:
            self.logger.exception("Missed speech after Identify speakers could not start"); self._step_not_done("Missed speech")
            return False
        self._missed_request = (found, segments)
        self._start_follow(worker, run_id, "Missed speech", "Listening to speech with no line…", self._missed_after_done)
        self._missed_run, self._diarizing_run_id = run_id, None   # it does not write to the transcript: the editor may open meanwhile
        return True

    def _missed_after_done(self, payload):
        from . import missed_speech as ms
        from .activity_log import result as log_result
        self._close_diarization_progress()
        try:
            data = json.loads(payload); found, segments = self._missed_request; self._missed_request = None
            heard = ms.heard_lines(found, data.get("clips") or [], segments)   # the second voices are added after this step
            self.db.meta_set(f"missed_speech|{self._missed_run}", json.dumps(heard))
            for editor in self._open_editors:
                if editor.run["id"] == self._missed_run:
                    editor._update_tool_counts()
            log_result("Missed speech after Identify speakers", f"{len(found)} stretches", f"{len(heard)} with words", f"{data.get('settings', {}).get('seconds')} s")
            if heard:
                self._notify(f"Missed speech: words heard in {len(heard)} stretch(es) the transcript has no line for. Nothing was added: editor → Missed speech…")
        except Exception:
            self.logger.exception("Missed speech after Identify speakers could not be saved"); self._step_not_done("Missed speech")

    def _second_voices_after(self, run_id):
        """v2.83: the last step: what someone said while another talked (DiCoW), for the Missed speech list. Only when its model
        is on this PC already; the same setting as Missed speech. -> True when it has started."""
        from . import dicow
        from .campaign_settings import settings_for
        from .talk_over_worker import TalkOverWorker
        try:
            row = self.db.run(run_id)
            rec = self.db.get_recording(row["recording_id"]) if row else None
            cfg = settings_for(self.config, self.db, rec["campaign_id"]) if rec else {}
            turns = self.db.recording_turns(rec["id"]) if rec else None
            if not turns or not cfg.get("missed_speech_after_identify", True) or dicow.folder() is None or self.db.meta_get(f"second_voices|{run_id}"):
                return False
            worker = TalkOverWorker(self.config.get("recordings_dir", "recordings"), rec["id"], rec["original_path"], json.loads(row["segments_json"] or "[]"),
                                    turns, device=self.config.get("diarization_device", "cpu"))
        except Exception:
            self.logger.exception("Second voices after Identify speakers could not start"); self._step_not_done("Second voices")
            return False
        self._start_follow(worker, run_id, "Second voices", "Hearing the second voice where people talk at once…", self._second_voices_after_done)
        self._missed_run, self._diarizing_run_id = run_id, None   # it does not write to the transcript: the editor may open meanwhile
        return True

    def _second_voices_after_done(self, data):
        from .activity_log import result as log_result
        self._close_diarization_progress()
        try:
            key = f"missed_speech|{self._missed_run}"
            from .missed_speech import without_repeats
            heard = [h for h in json.loads(self.db.meta_get(key) or "[]") if not h.get("over")]
            data["heard"] = without_repeats(data["heard"], heard)   # v2.83: not what Missed speech offers there already
            kept = heard + data["heard"]
            if data["heard"]:
                self.db.meta_set(key, json.dumps(sorted(kept, key=lambda h: h["start"])))
            self.db.meta_set(f"second_voices|{self._missed_run}", "1")   # by itself only once: what you take off the list stays off
            for editor in self._open_editors:
                if editor.run["id"] == self._missed_run:
                    editor._update_tool_counts()
            log_result("Second voices after Identify speakers", f"{data['pieces']} pieces", f"{len(data['heard'])} offered", f"{data['seconds']} s")
            if data["heard"]:
                self._notify(f"Second voices: {len(data['heard'])} possible line(s) said while someone else talked. Nothing was added: editor → Missed speech…")
        except Exception:
            self.logger.exception("Second voices after Identify speakers could not be saved"); self._step_not_done("Second voices")

    def _voices_after_done(self, data):
        from . import line_voice as lv
        from .activity_log import result as log_result
        run_id = self._diarizing_run_id
        self._close_diarization_progress()
        try:
            found = data["found"]
            if data["new"]:
                self.db.save_line_voices(data["new"])
            rec = self.db.run_owner(run_id)
            if rec:
                self.db.save_overlaps(rec["recording_id"], data.get("overlaps"))
            if any(editor.run["id"] == run_id for editor in self._open_editors):
                self._notify("Match voices: the transcript was opened meanwhile, so nothing was changed. Use Match voices in the editor."); return
            row = self.db.run(run_id)
            segments, mapping = json.loads(row["segments_json"] or "[]"), json.loads(row["speaker_map_json"] or "{}")
            changed, guessed, unsure = self._save_voices(run_id, segments, mapping, found, self._voice_follow_roles)
            log_result("Match voices after Identify speakers", f"{len(found)} lines", f"{changed} changed", f"{guessed} likeliest", f"{unsure} unsure", f"{data['seconds']} s")
            self._notify(f"Match voices: {changed} line(s) given the person their voice fits, {guessed} more the likeliest person. {unsure} line(s) fit nobody "
                         "well: in the editor, Show → “Voice fits nobody well”.")
            self.refresh_recordings()
        except Exception:
            self.logger.exception("Match voices after Identify speakers could not be saved"); self._step_not_done("Match voices")
            self._notify("Match voices could not be saved (see the log). The result of Identify speakers is kept.")

    def _save_voices(self, run_id, segments, mapping, found, roles):
        """Give the lines the voice is sure of their person, the others their likeliest (v2.105: they stay in "Voice fits nobody well"), and save the
        version (the one before stays in the edit history). Reviewed lines are never changed. -> (sure lines changed, likeliest ones changed,
        lines that fit nobody well)."""
        from . import line_voice as lv
        ids, new = lv.speaker_for({who for who, _p in found.values()}, segments, mapping, roles)
        given = self._voice_fill(run_id, segments, mapping, found, ids)
        changes = {c["edit_id"]: c["to"] for c in given}
        for s in segments:
            if s.get("_edit_id") in changes and not s.get("speaker_confirmed"):
                s["speaker_id"] = changes[s["_edit_id"]]
        mapping.update({sid: entry for sid, entry in new.items() if sid in set(changes.values())})
        if changes:
            self.db.update_transcript_run(run_id, "\n".join(s.get("text", "") for s in segments), json.dumps(segments, ensure_ascii=False),
                                          json.dumps(mapping, ensure_ascii=False), force_snapshot=True)
            self._write_run_exports(run_id)
        self.db.meta_set(f"voice_match|{run_id}", json.dumps(found))
        self.db.meta_set(f"voice_second|{run_id}", json.dumps(getattr(found, "second", {})))
        sure = sum(c["score"] >= lv.SURE for c in given)
        return sure, len(given) - sure, sum(1 for _who, p in found.values() if p < lv.SURE)

    def _voice_fill(self, run_id, segments, mapping, found, ids):
        """line_voice.fill() for a saved version, with its turns and its campaign's "Leave lines under 1 second Unknown"."""
        from . import line_voice as lv
        from .campaign_settings import settings_for
        row = self.db.run_owner(run_id)
        cfg = settings_for(self.config, self.db, row["campaign_id"] if row else None)
        return lv.fill(segments, found, ids, mapping, self.db.diarization_turns(run_id), blanks=not float(cfg.get("diarization_short_unknown_seconds", 0) or 0))

    def match_voices_everywhere(self):
        """v2.83: Match voices on every session of the campaign from the fingerprints kept on this PC (no listening, a moment
        per session): says how many lines would change in each, then does it on your yes. Each session's most Reviewed version;
        open ones and ones whose voices were never listened to are left out."""
        from . import line_voice as lv
        from .activity_log import result as log_result
        from .campaign_settings import settings_for
        camp = self.current_campaign_id
        if not camp:
            self._notify("Select a campaign first."); return
        if self._card_busy():
            self._notify("A transcription or speaker run is going on. Try again when it has finished."); return
        share = bool(settings_for(self.config, self.db, camp).get("voiceprints_share_across_campaigns", True))
        work, left = [], []
        for rec in self.db.recordings(camp):
            run = self.db.best_run(rec["id"]); title = shown_title(rec["display_title"], rec["filename"])
            if run is None:
                continue
            if any(e.run["id"] == run["id"] for e in self._open_editors):
                left.append(f"{title} (open in the editor)"); continue
            if self._unsaved_draft(run['id']):
                left.append(f"{title} (has edits that were not saved: open it once)"); continue
            as_read = run["segments_json"]
            segments, mapping = json.loads(run["segments_json"] or "[]"), json.loads(run["speaker_map_json"] or "{}")
            lv.give_ids(segments, run["id"])
            own, others, roles, recs = lv.learning_lines(rec["id"], segments, mapping, self.db.reviewed_versions(camp, run["id"], share))
            lines = {s["_edit_id"]: (rec["id"], lv.line_key(s)) for s in segments if not s.get("speaker_confirmed") and lv.has_sound(s)}
            known = {k: lv.unpack(v) for k, v in self.db.line_voices(recs).items()}
            have = sum(1 for k in lines.values() if k in known)
            if lines and (have < 0.8 * len(lines) or not lv.enough(own, others)):
                left.append(f"{title} (use Match voices in its editor once)"); continue
            if lines:
                work.append((title, run["id"], segments, mapping, roles, known, own, others, lines, as_read, rec["id"], self.db.overlaps(rec["id"])))
        unheard = [w[10] for w in work if w[11] is None]
        if unheard:   # once per recording: Match voices is more careful where people talk over each other
            from .voice_match_worker import talk_over_in
            token = ""
            try:
                from .credentials import get_huggingface_token
                token = get_huggingface_token()
            except Exception:
                pass
            heard = run_blocking_in_thread(lambda: talk_over_in(self.config.get("recordings_dir", "recordings"), unheard, token, self.config.get("diarization_device", "cpu"), step=step),
                                           parent=self, label=f"Listening once for people talking over each other ({len(unheard)} recording(s), about 10 s each)…")
            for rec_id, spans in heard.items():
                self.db.save_overlaps(rec_id, spans)
            work = [w[:11] + (heard.get(w[10], w[11]),) for w in work]
        def compare():
            out = []
            for n, w in enumerate(work, 1):
                step(f"{n} of {len(work)}: {w[0]}"); out.append(lv.recognise(w[5], w[6], w[7], w[8], w[11]))
            return out
        found = run_blocking_in_thread(compare, parent=self, label="Comparing the voices…") if work else []
        todo, counts = [], []
        for w, f in zip(work, found):
            ids, _new = lv.speaker_for({who for who, _p in f.values()}, w[2], w[3], w[4])
            given = self._voice_fill(w[1], w[2], w[3], f, ids); n = sum(c["score"] >= lv.SURE for c in given)
            if given:
                todo.append((w, f)); counts.append(f"{w[0]}: {n} sure, {len(given) - n} likeliest")
        note = ("\n\nLeft out: " + "; ".join(left) + ".") if left else ""
        if not todo:
            QMessageBox.information(self, "Match voices in every session", "No line would change." + note); return
        if QMessageBox.question(self, "Match voices in every session", "These lines sound like someone else than their speaker:\n\n" + "\n".join(counts)
                                + "\n\nSure: about 95 in 100 are right. Likeliest: about 6 in 10 are right, where 4 in 10 are now; they stay in Show → “Voice fits nobody well”.\n\n"
                                "Give them that person? Reviewed lines are never changed, the lines are not ticked Reviewed, and each transcript as it is now is kept in "
                                "its edit history. To look at the lines first, use Match voices in a session's editor." + note,
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        total, meanwhile = 0, 0
        for w, f in todo:   # the queue may have written to a version, or an editor been opened, while the question was there
            now = self.db.run(w[1], "segments_json")
            if now is None or now["segments_json"] != w[9] or self._diarizing_run_id == w[1] or any(e.run["id"] == w[1] for e in self._open_editors):
                meanwhile += 1; continue
            total += sum(self._save_voices(w[1], w[2], w[3], f, w[4])[:2])
        log_result("Match voices in every session", f"{len(todo) - meanwhile} sessions", f"{total} lines")
        self.refresh_recordings()
        self._notify(f"{total} line(s) in {len(todo) - meanwhile} session(s) given the person their voice fits."
                     + (f" {meanwhile} session(s) changed meanwhile and were left alone." if meanwhile else ""))

    def _follow_failed(self, message):
        self._close_diarization_progress()
        title = getattr(self, "_follow_title", "") or "Match voices"
        if "Stopped." in str(message):
            self._voice_follow = None   # Stop means the steps after it too
            self._notify(f"{title} stopped. The result of Identify speakers is kept."); return
        self.logger.error("%s after Identify speakers failed: %s", title, message)
        self._notify(f"{title} did not work this time (see the log). The result of Identify speakers is kept.")

    def _step_not_done(self, what):
        """v2.152: a step after Identify speakers that failed (it was only in the log); said once, when the steps are over."""
        failed = self.__dict__.setdefault("_steps_not_done", [])
        if what not in failed:
            failed.append(what)

    def _say_steps_not_done(self):
        failed, self._steps_not_done = getattr(self, "_steps_not_done", []), []
        if failed:
            self._notify(f"Not done after Identify speakers: {', '.join(failed)} (the reason is in the log). The speakers themselves are saved; "
                         "you can start each step from the editor.")

    def on_diarization_thread_finished(self):
        self._close_diarization_progress()
        self.diarization_thread = None
        self.diarization_worker = None
        follow, self._voice_follow = getattr(self, "_voice_follow", None), None   # (run, steps left to do)
        if follow and not self._diarization_last_error and not getattr(self, "_diarization_cancelled", False) and not getattr(self, "_close_after_diarize", False):
            run_id, steps = follow
            while steps:
                step, steps = steps[0], steps[1:]
                self._voice_follow = (run_id, steps)
                if getattr(self, step)(run_id):
                    return   # comes back here when that step is done
            self._voice_follow = None
        self._say_steps_not_done()
        self._diarizing_run_id = None
        self.refresh_gpu_memory()
        if self._queue_active_task_id:
            stopped = getattr(self, "_diarization_cancelled", False)
            self._finish_queued_task(self._diarization_last_error or stopped, "Stopped by you" if stopped else
                                     (self._why_failed("Speaker identification") if self._diarization_last_error else ""))
        self._start_queue_if_waiting()   # v2.47
        self.statusBar().showMessage(
            getattr(self, "_diarization_status_text", "Ready"),
            15000 if self._diarization_last_error else 10000
        )
        if getattr(self, "_close_after_diarize", False):
            self._close_after_diarize = False
            QTimer.singleShot(0, self.close)

    def on_diarization_finished(self, run_id, payload, device):
        self._close_diarization_progress()
        try:
            result = json.loads(payload)
            row = self.db.run(run_id)
            if not row:
                raise RuntimeError("The transcript run no longer exists.")
            text_content = "\n".join(s.get('text','') for s in result['segments'])
            # Merge in speakers created by the re-check without overwriting anything the user entered,
            # then drop empty auto-placeholders that no segment uses any more.
            speaker_map = json.loads(row['speaker_map_json'] or "{}")
            for sid, entry in (result.get('speaker_map_updates') or {}).items():
                speaker_map.setdefault(sid, entry)
            used_ids = {s.get('speaker_id') for s in result['segments'] if s.get('speaker_id')}
            speaker_map = prune_speaker_map(speaker_map, used_ids)
            # force_snapshot: keep a full copy of the transcript as it was before this re-check.
            self.db.update_transcript_run(run_id, text_content, json.dumps(result['segments'], ensure_ascii=False),
                                          json.dumps(speaker_map, ensure_ascii=False), force_snapshot=True)
            if result.get('labelled_turns'):
                try: self.db.save_diarization_turns(run_id, result['labelled_turns'])
                except Exception: self.logger.exception("Could not save speaker turns for run %s", run_id)
            if result.get('turns'):
                try: self.db.save_recording_turns(row['recording_id'], [(round(t['start'], 3), round(t['end'], 3), t['speaker_id']) for t in result['turns']])
                except Exception: self.logger.exception("Could not save who speaks when for run %s", run_id)
            if result.get('overlaps') is not None:   # v2.83: where two people talk at once
                from .crosstalk import tidy
                try: self.db.save_overlaps(row['recording_id'], tidy(result['overlaps']))
                except Exception: self.logger.exception("Could not save where people talk over each other for run %s", run_id)
            basis = result.get('voice_basis') or {}
            if basis.get('centroids'):
                try: self.db.save_voice_basis(run_id, basis.get('turns') or [], basis['centroids'])
                except Exception: self.logger.exception("Could not save voice groups for run %s", run_id)
            rec = self.db.get_recording(row['recording_id'])
            if rec and result.get('voiceprints'):
                self.db.save_voiceprints(rec['campaign_id'], run_id, result['voiceprints'])
            self._write_run_exports(run_id)
            report = result.get('report') or {}
            summary = summarise_report(report, speaker_map) if report else ""
            if report:
                # Keep the report with the run so it can be re-read later (button: Last re-check report).
                try: meta = json.loads(row['metadata_json'] or "{}")
                except Exception: meta = {}
                meta["last_recheck"] = {"at": datetime.now().isoformat(timespec="seconds"), "summary": summary,
                                        "has_embeddings": bool(result.get('has_embeddings'))}
                self.db.update_transcript_metadata(run_id, json.dumps(meta, ensure_ascii=False))
            self.logger.info("Speaker identification completed for run %s using %s; %s speakers; reviewed kept=%s; relabelled=%s; voiceprints saved=%s; embeddings=%s",
                             run_id, device, len(result['speaker_ids']), report.get('reviewed_segments'), report.get('changed'),
                             len(result.get('voiceprints') or []), result.get('has_embeddings'))
            if report:   # v2.50.4: also after the toolbar button, which runs through the queue
                if not result.get('has_embeddings'):
                    summary += "\n\nNote: this pyannote version supplied no voice embeddings, so clusters were matched only from your reviewed segments."
                self._show_recheck_result(rec["filename"] if rec else "",
                    f"Detected {len(result['speaker_ids'])} speakers.\n\n{summary}\n\n"
                    "Open Edit transcript to map speakers to players and tick Reviewed on more clips, then run Identify / re-check speakers again. "
                    "Your reviewed segments are never changed.")
            self._diarization_last_error = False
            self._voice_follow = (run_id, ("_match_voices_after", "_missed_after", "_second_voices_after", "_readings_after"))   # v2.83
            self._diarization_status_text = "Speaker identification complete · map speakers in transcript editor"
            self.statusBar().showMessage(self._diarization_status_text, 12000)
            self.refresh_recordings()
        except Exception as exc:
            self._diarization_last_error = True; self._last_task_error = f"the result could not be saved ({failure_reason(exc)})"
            self._diarization_status_text = "Speaker identification result could not be saved"
            self.logger.exception("Could not save diarization result")
            if not self._queue_active_task_id: QMessageBox.critical(self, "Diarization save failed", str(exc))

    def _show_recheck_result(self, name, text):
        """The re-check counts, in a window that does not stop the processing queue."""
        box = QMessageBox(QMessageBox.Information, "Speaker identification complete" + (f": {name}" if name else ""), text,
                          QMessageBox.Ok, self)
        box.setAttribute(Qt.WA_DeleteOnClose)
        box.setWindowModality(Qt.NonModal)
        box.show()
        return box

    def on_diarization_failed(self, run_id, error):
        self._close_diarization_progress()
        self._diarization_last_error = True; self._last_task_error = failure_reason(error)
        self._diarization_status_text = "Speaker identification failed · see error details"
        self.logger.error("Speaker diarization failed for %s: %s", run_id, error)
        if "hf_hub_download" in error and "use_auth_token" in error:
            guidance = (
                "This is a Hugging Face package-version mismatch, not a token or model-terms problem. "
                "Close SessionKeeper and run INSTALL_DIARIZATION.bat to install the compatible pinned version."
            )
        elif "401" in error or "403" in error or "gated" in error.casefold():
            guidance = (
                "Check that you entered a Hugging Face read token and accepted the access conditions for "
                "pyannote/speaker-diarization-community-1."
            )
        else:
            guidance = (
                "Check the error above. If this concerns missing or incompatible packages, close "
                "SessionKeeper and run INSTALL_DIARIZATION.bat. First use also requires a Hugging Face "
                "read token and acceptance of the Community-1 model access conditions."
            )
        self.statusBar().showMessage("Speaker identification failed · worker stopped", 15000)
        if not self._queue_active_task_id: QMessageBox.critical(self, "Speaker identification failed", error + "\n\n" + guidance)

    def _session_notes_moved(self, campaign, notes, vault):
        """v2.155: a session with a new title got a second note, and what you wrote stayed in the old one. Asked, No unless you say yes. -> what was done."""
        from .obsidian import move_session_note, moved_session_notes
        ids = [r["id"] for r in self.db.recordings(self.current_campaign_id)]; kept = lambda key: json.loads(self.db.meta_get(key) or "[]")
        refused = {(i, how, old) for i in ids for how, old in kept(f"session_note_no|{i}")}
        moves, said = moved_session_notes(campaign, notes, vault, self.config.get("obsidian_folder", "SessionKeeper"), {i: kept(f"session_note|{i}") for i in ids}, refused), ""
        for how, title, text in (("rename", "Rename the session notes?", "This session's title changed since its note was exported. Yes: the note you have takes the new title, with what "
                                  "you wrote in it (links to the old name in Obsidian need updating). No: a new note is made and the old one stays as it is."),
                                 ("merge", "Merge the session notes?", "There are two notes of these sessions, one under an earlier title. Yes: what you wrote in the old one is put under My notes "
                                  "of the new one, and the old note is kept, named “(merged)”. No: both stay as they are.")):
            mine = [m for m in moves if m["how"] == how]
            shown = "\n".join(f"{m['old'].stem}  →  {m['new'].stem}" for m in mine[:12]) + ("\n…" if len(mine) > 12 else "")
            if mine and QMessageBox.question(self, title, f"{text}\n\n{shown}", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                for m in mine:   # not asked again about this one
                    key = f"session_note_no|{m['id']}"; self.db.meta_set(key, json.dumps(kept(key) + [[how, m["old"].name]]))
            elif mine:
                for m in mine:
                    move_session_note(m, self.logger)
                said += f"\n\n{len(mine)} session note(s) " + ("renamed to the new title." if how == "rename" else "merged; the old ones are kept as “(merged)”.")
        return said

    def export_campaign(self):
        if not self.current_campaign_id:
            return
        start = self.config.get("obsidian_export_vault") or str(Path.home())
        vault = QFileDialog.getExistingDirectory(self, "Choose Obsidian export destination", start)
        if not vault:
            return
        source_vault = self.config.get("obsidian_vault")
        if source_vault:
            try:
                dest = Path(vault).resolve()
                source = Path(source_vault).resolve()
                if dest == source or source in dest.parents:
                    QMessageBox.warning(self, "Separate vault required",
                        "Choose an export destination outside the indexed source vault. The source vault is kept read-only and separate from generated exports.")
                    return
            except Exception:
                pass
        campaign = self.db.get_campaign(self.current_campaign_id)
        try:
            note, created = export_campaign_stub(
                campaign, vault, self.config.get("obsidian_folder", "SessionKeeper"), self.logger
            )
            self.config["obsidian_export_vault"] = vault
            from .config import save_config
            save_config(self.config)
            message = f"Created campaign note:\n{note}" if created else f"Campaign note already exists; left unchanged:\n{note}"
            items, notes, titles, damaged = [], [], {}, []
            by_id = {}   # v2.77: session titles by recording id, for the Quests part
            recs = sorted(self.db.recordings(self.current_campaign_id), key=lambda r: str(r["imported_at"] or ""))
            # v2.153: each note a name of its own: two sessions with the same title (or file name) wrote over each other's
            file_of = dict(zip([r["id"] for r in recs], apart([r["filename"] for r in recs], ending=True)))
            same = lambda name: safe_name(name, "-").casefold()
            title_of = dict(zip([r["id"] for r in recs], apart([shown_title(r["display_title"], file_of[r["id"]]) for r in recs], same=same)))
            for rec in self.db.recordings(self.current_campaign_id):
                best = self.db.best_run(rec["id"])
                if best is None:
                    continue
                file_name, title = file_of[rec["id"]], title_of[rec["id"]]
                try:
                    segments = json.loads(best["segments_json"] or "[]"); smap = json.loads(best["speaker_map_json"] or "{}")
                except ValueError:
                    self.logger.exception("Not exported, its lines cannot be read: %s", rec["filename"])
                    damaged.append(shown_title(rec["display_title"], rec["filename"])); continue
                items.append((file_name, best, segments, smap))
                # v2.72: the session note: quotes, and the roll log of that same transcript version
                keys = rec.keys()
                characters = self.db.player_characters(rec["campaign_id"], rec["id"])   # v2.153: of that session: old notes got today's character
                titles[file_name] = by_id[rec["id"]] = title
                notes.append({"recording_name": file_name, "title": title,
                              "played_on": (rec["played_on"] if "played_on" in keys else "") or "", "speaker_map": smap,
                              "quotes": self.db.quotes(rec["id"]) if hasattr(self.db, "quotes") else [],
                              "roll_rows": self.db.roll_log(best["id"]),
                              "award_names": {k[6:]: v for (k, f), v in self.db.roll_overrides(best["id"]).items() if f == "title" and k.startswith("award|") and v}, "characters": characters,
                              "segments": segments,   # v2.75: speaking time and "to remember" lines
                              "talk_choices": self._talk_choices_for(best["id"]),   # v2.77: Said as, for the talk split
                              "events": self.db.session_events(rec["id"]), "recording_id": rec["id"],   # v2.77
                              "points": self.db.session_points(rec["id"]),   # v2.83: what happened
                              "recap": recap_for_note(self.db, rec["id"]), "recap_stale": recap_stale(self.db, rec["id"]),   # v2.86: the recap you ticked for the note
                              "quests": self.db.quests(rec["campaign_id"]) if rec["campaign_id"] else [], "titles": by_id})
            if damaged:   # v2.152
                message += "\n\nNOT exported, because the saved lines cannot be read (put back a backup): " + ", ".join(damaged) + "."
            message += self._session_notes_moved(campaign, notes, vault)
            # v2.73: transcript notes take the session title; ones already exported are renamed only if you say so
            from .obsidian import pending_transcript_renames
            root = self.config.get("obsidian_folder", "SessionKeeper")
            renames = pending_transcript_renames(campaign, items, vault, root, titles)
            rename_old = False
            if renames:
                shown = "\n".join(f"{a.name}  →  {b.name}" for a, b in renames[:12]) + ("\n…" if len(renames) > 12 else "")
                rename_old = QMessageBox.question(
                    self, "Name transcript notes after the sessions?",
                    f"{len(renames)} transcript note(s) in the vault are named after the recording file. Rename them to the "
                    f"session titles from the main list?\n\n{shown}\n\nYes renames them (nothing is deleted; links inside "
                    "Obsidian to the old names will need updating). No keeps the old names.",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
            results = export_session_transcripts(campaign, items, vault, root, self.logger, titles=titles, rename_old=rename_old)
            used = {name: Path(path).stem.replace(" (new export)", "") for name, path, status in results if path}
            for n in notes:
                if n["recording_name"] in used:
                    n["transcript_name"] = used[n["recording_name"]]
            counts = {}
            for _name, _path, status in results:
                counts[status] = counts.get(status, 0) + 1
            if results:
                message += (f"\n\nSession transcripts: {counts.get('created', 0)} new, {counts.get('updated', 0)} refreshed, "
                            f"{counts.get('kept-edited', 0)} already edited by you (new version saved beside it as '(new export)').\n"
                            "Each recording uses its most speaker-reviewed transcription.")
            if notes:   # v2.72
                from .obsidian import export_session_notes
                done = export_session_notes(campaign, notes, vault, self.config.get("obsidian_folder", "SessionKeeper"), self.logger)
                tally = {}
                for n, (_name, _path, status) in zip(notes, done):
                    tally[status] = tally.get(status, 0) + 1
                    key, name = f"session_note|{n['recording_id']}", Path(_path).name   # v2.155: to know it again after its title changed
                    self.db.meta_set(key, json.dumps([x for x in json.loads(self.db.meta_get(key) or "[]") if x != name] + [name]))
                from .quotes import speaker_now
                from .obsidian import speaker_display
                others = [f"{n['title']} ({k})" for n in notes if (k := sum(bool(speaker_now(q, n["segments"], lambda sid, m=n["speaker_map"]: ((m.get(sid) or {}).get("player") or "").strip() or speaker_display(sid, m)))
                                                                           for q in n["quotes"]))]
                if others:   # v2.155
                    message += ("\n\nQuotes whose line has another speaker now than the quote says: " + ", ".join(others)
                                + ". Editor → Quotes shows them (“now …”); they were exported as they are kept.")
                message += (f"\n\nSession notes (folder Sessions): {tally.get('created', 0)} new, {tally.get('updated', 0)} brought up to date, "
                            f"{tally.get('unchanged', 0)} unchanged. Only the generated parts are replaced; what you wrote in a note stays.")
                old = [f"{n['title']} ({n['recap_stale']})" for n in notes if n.get("recap_stale")]
                if old:   # v2.86: a point was dismissed or changed after the recap was written
                    message += ("\n\nRecap to look at again (sentences whose point you changed or no longer keep): " + ", ".join(old)
                                + ". Open What happened → Recap from kept points.")
                try:   # v2.83: every session's kept points in one note
                    from .obsidian import export_story_note
                    _p, how = export_story_note(campaign, notes, vault, self.config.get("obsidian_folder", "SessionKeeper"), self.logger)
                    if _p:
                        message += ("\n\nStory so far: " + {"created": "new note", "updated": "brought up to date",
                                                             "kept": "left as it is (its markers were removed)"}.get(how, how) + ".")
                except Exception:
                    self.logger.exception("Story so far note not written")
                try:   # v2.82 (N172): one note of the campaign's people and places with the sessions each came up in
                    from .obsidian import export_names_note
                    _p, how = export_names_note(campaign, self.db.campaign_dictionary_entries(self.current_campaign_id), notes, vault,
                                                self.config.get("obsidian_folder", "SessionKeeper"), self.logger)
                    message += ("\n\nPeople and places: " + {"created": "new note", "updated": "brought up to date",
                                                              "kept": "left as it is (its markers were removed)"}.get(how, how) + ".")
                except Exception:
                    self.logger.exception("People and places note not written")
            QMessageBox.information(self, "Obsidian export", message)
        except Exception as exc:
            self.logger.exception("Obsidian export failed")
            QMessageBox.critical(self, "Export failed", str(exc))


    def closeEvent(self, event):
        if self.transcription_worker is not None and getattr(self, "_close_after_stop", False) is False:
            answer = QMessageBox.question(self, "Transcription is running",
                "A transcription is still running.\n\nStop it now, save what is done so far as a partial version, and close the program?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer == QMessageBox.Yes:
                self._close_after_stop = True
                self._queue_running = False
                self.transcription_worker.stop()
                self.progress_label.setText("Stopping · saving completed segments, then closing…")
            event.ignore()
            return
        if self.diarization_worker is not None:   # v2.50.1: offer to stop it and close
            step = getattr(self, "_follow_title", "")   # v2.104.1: the step after Identify speakers that is running
            if not getattr(self, "_close_after_diarize", False) and QMessageBox.question(
                    self, f"{step or 'Speaker identification'} is running",
                    f"Stop {step} and close the program?\n\nThe speakers already found are kept" + (", and so is what was heard so far." if step == "Other readings" else ".") if step else
                    "Stop speaker identification and close the program?\n\nThe transcript is not changed.",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
                self._close_after_diarize = True
                self._queue_running = False
                self.cancel_diarization()
            event.ignore()
            return
        if self._audio_worker_running():
            QMessageBox.warning(self, "Processing still running",
                "A transcription or speaker-identification task is still running. Wait for it to finish before closing Local SessionKeeper so the database and transcript are not interrupted.")
            event.ignore()
            return
        if getattr(self, "_phone", None) is not None:
            self._phone.off()   # v2.122: before the editors it works in
        for editor in list(getattr(self,"_open_editors",[])):
            try: editor.close()  # Editor close/finished handlers perform the final autosave and export.
            except Exception: self.logger.exception("Could not close open transcript editor during application shutdown")
        # An editor that could not save stays open; keep the application open with it.
        if any(editor.isVisible() for editor in getattr(self,"_open_editors",[])):
            self._close_after_stop = self._close_after_diarize = False   # v2.153: it closed itself after a later transcription
            event.ignore()
            return
        event.accept()
