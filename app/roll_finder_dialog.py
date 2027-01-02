"""Roll finder window (v2.37; context, editing, pass / fail, damage taken and the session summary in v2.39;
rolls nobody asked for, the DM's attacks, credit from names, "No roll" and speaker changes in v2.40).

Checks, attacks, damage and save DCs in a session, what was said straight after, the bonus on that character's
D&D Beyond snapshot, and whether it passed or failed. Lines can be listened to and corrected here; the
results (with your corrections) are kept per transcript version for session and campaign stats."""
import contextlib
import re

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QTableWidget, QTableWidgetItem,
                               QHeaderView, QAbstractItemView, QPushButton, QDialogButtonBox, QGridLayout, QSplitter,
                               QWidget, QGroupBox, QMessageBox, QInputDialog, QCheckBox, QSizePolicy, QScrollArea, QFrame, QMenu, QToolButton)
from PySide6.QtGui import QColor

from .range_dialogs import _RowPlayback
from .column_order import arrange
from .roll_finder import (matching_dice, read_results, bladesong_said, mage_armor, misheard_words, assess, check_label, sheet, detect_outcome, roll_key, damage_total, settle_damage, taken_back, own_number, read_out, _ME, dm_attacks_counted, damage_counted, session_stats, ac_outcome,
                          detect_advantage, link_damage, repeat_flags, check_choices, DM_CHOICES, check_from_label, stat_rows,
                          critical_said, notable_moments, context_lines, line_key, combat_effect, fight_span, combat_log, DM_ROW, healing_target,
                          repeat_rows, enemy_tally, creature_ac_bounds, ac_guess, reroll_rows, AGAINST_SKILLS,
                          intent_line, result_lines, chose_to_fail, worked_out_damage, death_save_later,
                          against_each_adv)
from . import came_out, fight_cast, initiative, turn_order, roll_hints   # v2.84 (initiative: v2.128)
from .choice_steps import ChoiceSteps, certain_new_place, leave_answered, news   # v2.84
from .roll_walk import in_order, listed_name, next_span, span   # v2.121
from .whose import whose
from .manual_roll import COVER
from .theme import tone   # v2.46.1: shared colours
from .roll_eval import answers_from_checked   # v2.54: rows ticked ✓ Checked saved as answers

# v2.44: Used (the weapon or spell, which you can set) and Line (the line's number in the editor) added at the end
COLS = ["Time", "Asked for", "Asked by", "Who", "What was said", "Read as", "Sheet", "Note", "Adv / Dis", "Pass / fail", "Listen",
        "Used", "Line", "Target / by", "Result", "✓"]
C_TIME, C_CHECK, C_ASKER, C_WHO, C_SAID, C_READ, C_SHEET, C_NOTE, C_ADV, C_OUT, C_PLAY, C_USED, C_LINE, C_TARGET, C_EFFECT, C_DONE = range(len(COLS))
WIDGET_COLS = (C_CHECK, C_WHO, C_ADV, C_OUT, C_PLAY, C_USED, C_TARGET, C_EFFECT)
# v2.54: keyboard review (the table must have the focus; typing in a list or a line is never taken as a key)
KEYS_HELP = ("Keys: 1 to 9 who (the names are under Selected roll) · W what kind of roll (type a few letters, Enter) · J / K next / previous row · P pass · F fail · N no roll · I ignore this number · E edit the roll · C or Enter checked as "
             "shown · U next row to check · Shift+U next unsure · Space play / pause · R play over and over · > < faster / slower · Ctrl+F search · Ctrl+G go to a time · Ctrl+Z undo your last change (several rows changed in one go are one) · Ctrl+= / Ctrl+- text size")
ROLE_LABELS = {"initiative": "Initiative", "place": "In the order", "others": "Other numbers", "askgroup": "Same ask", "person": "One person","intent": "What for","ask": "Asked", "against": "Against", "result": "Result", "target": "Target", "leap": "Set off another", "missing": "Not heard"}   # v2.57 (v2.61: Target)
DONE_TIP = ("✓ Checked: you listened and this row is right. Ticking it keeps what the row shows now as your choices "
            "(Pass / fail, Asked for, Adv / Dis, Who), so a later change to how rolls are found cannot change it. Ticking a "
            "closed attack ticks its damage rows too; any other number folded under it is shown for you to check. The rows you tick are saved as answers (data\\roll_answers\\checked), "
            "used to measure how well rolls are found. Keys: C or Enter.")
# v2.53: what Target / by means on each kind of row, and the Result choices
TARGET_TIP = ("Target / by:\n• a player's attack or damage: what they hit\n• a DM attack and its damage: which creature attacked "
              "(Who is the character attacked)\n• Damage taken: what it came from\nGrey = suggested from a name said: pick it from "
              "the list to keep it. Set on the first row of a roll, it applies to the rows under it.")
PLAYER_EFFECTS = [("", ""), ("Damaged", "hurt"), ("Killed it", "killed")]   # v2.155: Damaged, still standing
DM_EFFECTS = [("", ""), ("Damaged", "hurt"), ("Went down", "down"), ("Died", "died")]
ADV = [("Normal", ""), ("Advantage", "adv"), ("Disadvantage", "dis"), ("Both (straight)", "both")]   # v2.44: "Normal" when nothing was said
DAMAGE_OUTCOMES = [("Count", ""), ("Ignore this number", "ignore")]
FLAG = "⚑ "   # v2.44: something for you to check; never acted on by itself
INFO_NOTES = ("temporary bonus", "against DC", "two dice", "re-rolled: first", "said again", "Natural", "includes", "spell damage", "critical hit", "✎")
# (a spell note that does not fit starts "said …" or "… is outside …" and is shown as a possible mix-up)   # shown in yellow: information, not a mix-up
# v2.56: why a number is not counted (right-click a row set to Ignore this number or No roll)
IGNORE_REASONS = ["a joke or talk, not a real roll", "not a roll (another number)", "said again (counted on another row)",
                  "re-rolled (Lucky, Halfling luck)", "wrong kind: the real roll is another row", "someone else's roll"]
OUTCOMES = [("?", ""), ("Pass", "pass"), ("Fail", "fail"), ("Re-rolled", "reroll"), ("No roll", "none"), ("Ignore this number", "ignore")]
# v2.59: Re-rolled = this die was rolled again (Halfling luck, Lucky): it counts only as a natural 20 / 1, the roll kept decides
DM_OUTCOMES = [("?", ""), ("Hit", "pass"), ("Miss", "fail"), ("No roll", "none"), ("Ignore this number", "ignore")]
_READER_KINDS = ("skill", "check", "save", "death")   # attacks: whoever says the number is usually the one attacking


def _set_widget(table, r, c, w):
    """setCellWidget that hides the widget it replaces at once. Qt only deletes a replaced widget when control
    returns to the event loop it was replaced in; the first fill happens before the window's own loop starts,
    so the old lists stayed drawn (at the top-left) until the window closed: the "ghost box"."""
    old = table.cellWidget(r, c)
    if old is not None and old is not w:
        old.hide()
        table.removeCellWidget(r, c)
    if w is not None:
        table.setCellWidget(r, c, w)


def _signed(n):
    return "" if n is None else (f"+{n}" if n >= 0 else str(n))


def read_as(r):
    if r.get("kind") == "healing":
        return f"healing {r['total']}"   # v2.58
    if r.get("kind") == "damage" and r.get("worked_out"):
        return f"damage {r['total']} (worked out: {r['worked_out']})"   # v2.58
    if r.get("kind") == "damage":
        if r.get("dice"):
            dice = " + ".join(f"{c}d{s}" for c, s in r["dice"])
            return f"damage {dice}" + (f" {_signed(r['bonus'])}" if r.get("bonus") is not None else "")
        return f"damage {r['total']}"
    if r.get("kind") == "dc":
        return f"save DC {r['total']}"
    if r.get("kind") == "passive":   # v2.63.1
        return f"passive {r.get('total')}"
    if r.get("kind") == "other":   # v2.63: a d100 for loot, a die of your own type
        return f"{r.get('dice_count') or 1}d{r.get('die_size') or '?'} {r['total'] if r.get('total') is not None else '?'}"
    if r.get("unsaid"):
        return "hit, number not said"   # v2.58
    if r.get("nat"):
        return f"natural {r['nat']}"
    if r.get("die") is not None and r.get("bonus") is not None:
        return f"d20 {r['die']} {_signed(r['bonus'])} = {r['total']}"
    if r.get("total") is not None:
        return f"{r['total']} (die or total?)"
    return ""


def _short_flag(f):
    """v2.60: a flag's first part ("said again 00:03 after the natural 1 at 00:39:58"); the rest is on hover."""
    cuts = [p for p in (f.find(": "), f.find("; "), f.find(" (")) if p >= 25]
    return f[:min(cuts)] + " …" if cuts else f


def _side(r):
    """v2.59: one side of a contest, short: "12 + 4 = 16", "16", "natural 1" (or "" when nothing was said)."""
    if not r:
        return ""
    if r.get("die") is not None and r.get("bonus") is not None and r.get("total") is not None:
        return f"{r['die']} {'+' if r['bonus'] >= 0 else '-'} {abs(r['bonus'])} = {r['total']}"
    if r.get("total") is not None:
        return str(r["total"])
    if r.get("nat"):
        return f"natural {r['nat']}"
    return ""


REPLACED = "replaced by a roll you added"   # why the finder's row is not counted then


class RollContext:
    """What the window needs from the editor (all callables).
    data() -> {'events', 'segments', 'taken'}; who(sid); role(sid); lookup(sid) -> (character, summary, note);
    sheet_for(character) -> (summary, note); people() -> [names for the Who lists];
    overrides() -> {(key, field): value}; set_override(key, field, value); save_log(rows);
    targets() (optional, v2.53: names offered under Target / by: the campaign's names);
    copy_override(old_key, new_key, field) (optional, v2.52: keep a choice under its row's new key as well);
    apply_texts({edit_id: text}, speakers={edit_id: sid}) -> int; speakers() -> [(sid, label)];
    play(start, end); pause() -> bool; go_to(edit_id); edit_players() -> bool;
    save_answers(answers) (optional, v2.54: the rows ticked ✓ Checked as an answers file; run_id names the version);
    save_progress(pct, done, rows) (optional, v2.66: the "% checked" figure, kept for the main window when it closes);
    session_level (optional, v2.82: the level set by hand for the start of this session);
    listen_numbers(done), heard_numbers() (optional, v2.82: listen again for numbers Whisper did not write, and what the
    last listen found);
    points() (optional, v2.83: the session's points of What happened: a roll told there is looked for in Possible rolls);
    together() (optional, v2.84.1: a with block whose choices are saved in one go)."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


def _cell_text(table, row, col):
    """v2.68: what a cell shows: its item, its list or box, or (a cell built of several widgets) each part's text."""
    w = table.cellWidget(row, col)
    if w is None:
        it = table.item(row, col)
        return it.text() if it is not None else ""
    for name in ("currentText", "text", "toPlainText"):
        if hasattr(w, name):
            try:
                return str(getattr(w, name)() or "")
            except Exception:
                return ""
    from PySide6.QtWidgets import QLineEdit as _LE, QLabel as _LB
    out = []
    for child in w.findChildren(QComboBox) + w.findChildren(_LE) + w.findChildren(_LB):
        if isinstance(child.parent(), QComboBox):
            continue   # an editable list's own line edit
        t = child.currentText() if hasattr(child, "currentText") else child.text()
        if t and t not in out:
            out.append(t)
    return " · ".join(out)


def _sheet_face(result, info):
    """v2.72: the d20 face behind a bare total ("I got 19"), when the sheet has exactly one bonus for that roll: the
    total minus that bonus. None when the face was said, the sheet offers several bonuses, or the answer is not 1-20."""
    r = result or {}
    if r.get("kind") != "d20" or r.get("die") is not None or r.get("nat") is not None or not isinstance(r.get("total"), int):
        return None
    options = list(((info or {}).get("options") or {}).keys())
    if len(options) != 1:
        return None
    try:
        face = r["total"] - int(options[0])
    except (TypeError, ValueError):
        return None
    return face if 1 <= face <= 20 else None


class RollFinderDialog(QDialog, _RowPlayback):
    def __init__(self, ctx, fmt_time, parent=None):
        super().__init__(parent)
        from PySide6.QtGui import QKeySequence, QShortcut
        self.ctx, self.fmt_time = ctx, fmt_time
        self._not_kept = set()   # v2.150: what could not be saved, said once
        self.for_phone = bool(getattr(ctx, "for_phone", False))   # v2.124: never shown: its table is not filled (half a second for every choice)
        self._remember_sheets()
        self.play = ctx.play
        self._init_playback(ctx.pause)
        self.setWindowTitle("Roll finder")
        from .window_state import fit_screen; fit_screen(self, 1800, 1150)   # v2.83: was 1400 x 820
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        layout = QVBoxLayout(self)
        intro = QLabel("Checks, attacks, spell attacks, damage and save DCs in this session, what was said straight after, the "
                       "character's D&D Beyond numbers, and whether it passed or failed (from what was said next: “that hits”, "
                       "“I failed”, “bounces off”…). Select a row to see and hear the lines around it, and correct any that were "
                       "misheard. Set Pass / fail or Who yourself where it guessed wrong: your choices are kept. The results are "
                       "saved with this transcript for session and campaign stats.")
        intro.setWordWrap(True); layout.addWidget(intro)
        from .flow_layout import FlowLayout   # v2.72: the two rows of buttons wrap, so the window can be narrow
        top = FlowLayout(spacing=6)
        self.show_filter = QComboBox(); self.show_filter.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); self.show_filter.setMinimumContentsLength(16)   # v2.45: was self.show, which hid QDialog.show() (needed now the window is not modal)
        for label, key in (("All rows", "all"), ("To check (not ticked ✓)", "tocheck"), ("Only rows with a number", "numbers"), ("Possible mix-ups", "odd"),
                           ("Natural 20s and 1s", "nat"), ("Damage rolls", "damage"), ("Damage taken", "taken"),
                           ("Pass / fail not known", "unknown"), ("Advantage / disadvantage", "adv"),
                           ("Flags to check ⚑", "flags"), ("Rolls with nothing said before them", "nolead"),
                           ("Asks with no number found", "noanswer"),   # v2.75: open asks, to fill in or set No roll
                           ("Ignored numbers", "ignored"),
                           ("New or changed since the last search", "changed")):   # v2.84 (N74)
            self.show_filter.addItem(label, key)
        self.show_filter.setItemData(self.show_filter.findData("noanswer"),
            "Rolls that were asked for where no number was found after the ask. Edit the row to give its number, or set "
            "Pass / fail to No roll when it was never rolled.", Qt.ToolTipRole)
        self.show_filter.currentIndexChanged.connect(self._fill)
        # v2.44: an attack with its hit / miss, damage and damage taken under it (All rows, Any kind only)
        self.group = QCheckBox("Group under attacks"); self.group.setChecked(True); self.group.toggled.connect(self._fill)
        self.group.setToolTip("Show each attack as one row with ▸: click the time to open it and see its damage and the damage "
                              "taken under it. Damage said as a roll of its own is put under the same character's attack "
                              "just before it (within 90 s). Only with All rows and Any kind.")
        self._expanded = set()
        self.kind = QComboBox(); self.kind.currentIndexChanged.connect(self._fill)
        players = QPushButton("Player Assignment…"); players.clicked.connect(self._players)
        players.setToolTip("Who plays which character, in the campaign and in this session, so their rolls can be compared with the right sheet. The same window as in the main window.")
        summary = QPushButton("Session summary…"); summary.clicked.connect(self._summary)
        summary.setToolTip("Per character: rolls passed and failed, natural 20s and 1s, attacks hit and missed, damage dealt and taken.")
        campaign = QPushButton("Campaign summary…"); campaign.clicked.connect(self._campaign_summary)
        campaign.setToolTip("The same counts over every session of this campaign whose roll finder has been opened (each one's "
                            "results are saved when the roll finder is used).")
        campaign.setEnabled(hasattr(ctx, "campaign_logs"))
        open_all = QPushButton("Open all"); open_all.clicked.connect(lambda: self._expand_all(True))
        close_all = QPushButton("Close all"); close_all.clicked.connect(lambda: self._expand_all(False))
        open_all.setToolTip("Open every attack to show its damage and damage taken."); close_all.setToolTip("Close every attack.")
        changes = QPushButton("Your changes…"); changes.clicked.connect(self._your_changes)
        changes.setToolTip("Every choice you made in this window (Pass / fail, Who, Asked for, Used, Adv / Dis, rolls you added), "
                           "newest first, with Undo: to find one changed by accident.")
        corrected = QPushButton("What you corrected…"); corrected.clicked.connect(self._what_you_corrected)
        corrected.setToolTip("v2.69: your choices in this session grouped by what the finder got wrong (missed rolls, not a "
                             "roll, wrong Who, wrong Asked for, Pass / fail, Adv / Dis), biggest group first. Nothing changes.")
        again = QPushButton("↻ Look again"); again.clicked.connect(self._look_again)
        again.setToolTip("Find the rolls again from the transcript as it is now in the editor (done by itself when you come "
                         "back to this window after editing, unless you have unapplied changes in the lines panel).")
        # v2.65: search the rows (Ctrl+F): words said, Who, Target / by, the note
        from PySide6.QtWidgets import QLineEdit
        self.search = QLineEdit(); self.search.setPlaceholderText("🔍 Search rows (Ctrl+F)"); self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(220); self.search.setMinimumWidth(140)   # v2.67: it was squeezed to a few letters
        self.search.setToolTip("Show only the rows whose words, Who, Target / by, kind or note contain this (folders are shown "
                               "open while you search). Esc or the × clears it.")
        self._search_timer = QTimer(self); self._search_timer.setSingleShot(True); self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(self._fill)
        self.search.textChanged.connect(self._search_timer.start)
        self.help_btn = QPushButton("ⓘ Help"); self.help_btn.setCheckable(True)
        self.help_btn.setToolTip("Show or hide the explanation and the keys (hidden gives the table more room; remembered).")
        # v2.67: numbers the finder did not take, said soon after an ask, a declared attack or a turn hand-off
        self.walk_btn = QPushButton("Go through the rolls ▶"); self.walk_btn.clicked.connect(self.go_through)   # v2.133
        self.walk_btn.setToolTip("One roll at a time, in the order of the session: it plays, says in a sentence what was understood, and you press Right, Fix or Not a roll. "
                                 "Rolls that may be missing come in between.")
        self.possible_btn = QPushButton("Possible rolls…"); self.possible_btn.clicked.connect(self._possible_rolls)
        self.possible_btn.setToolTip("Lines with a number said soon after an ask for a roll, a declared attack or “your turn” that "
                                     "the finder did not take as a roll, best guesses first. A adds one in Add roll (Who = the "
                                     "line's speaker), D dismisses it (remembered).")
        # v2.54: keyboard review and the Checked tick
        from .window_state import get_value, set_value
        review = FlowLayout(spacing=6)
        self.next_btn = QPushButton("Next to check ▶ (U)"); self.next_btn.clicked.connect(self._next_to_check)
        self.next_btn.setToolTip("Go to the next row you have not ticked ✓ Checked (the rows under a closed attack are "
                                 "checked with it).")
        self.progress = QLabel(); tone(self.progress, "dim")
        self.progress.setWordWrap(True); self.progress.setMinimumWidth(180)   # v2.72: it wraps (it set the window's smallest width)
        keys = QLabel(KEYS_HELP); keys.setWordWrap(True); tone(keys, "dim")
        self.unsure_btn = QPushButton("Next unsure ▶ (Shift+U)"); self.unsure_btn.clicked.connect(self._next_unsure)
        self.unsure_btn.setToolTip("Go to the unticked row most likely to be wrong: a ⚑ flag or possible mix-up first, then no Who "
                                   "or Who a guess, Pass / fail not known or a guess, kind not known, no target. The yellow bar "
                                   "says why.")
        self.cover_btn = QPushButton("✓ No rolls up to here")   # v2.64
        self.cover_btn.setToolTip("You went through the session up to the selected row and there were no other rolls: the "
                                  "stretch from the last row you ticked (or stretch you marked) to just before this row counts "
                                  "as checked. Every row in it must be ticked or set to Ignore first. Your changes… undoes it.")
        self.cover_btn.clicked.connect(self._cover_to_current)
        from PySide6.QtWidgets import QProgressBar
        self.progress_bar = QProgressBar(); self.progress_bar.setRange(0, 100); self.progress_bar.setMaximumWidth(160)
        self.progress_bar.setFormat("%p% checked"); self.progress_bar.setToolTip("How much of the session you have checked "
                                                                                 "(ticked rows and stretches with no rolls).")
        self.along = QCheckBox("Play rows by themselves"); self.along.setChecked(str(get_value("roll_finder/play_along", "true")).lower() == "true")
        self.along.setToolTip("Going to a row with a key (C, P, F, N, I, J, K, U) plays it, from the ask to just after it. Rows less than two minutes apart are "
                              "heard in one go, so you also hear a roll that has no row. Space pauses; a click on a row plays nothing.")
        self.along.toggled.connect(lambda on: set_value("roll_finder/play_along", "true" if on else "false"))
        self._heard = None
        # v2.130: what is used while going through the rolls in sight, the rest in one menu
        self.more_btn = QToolButton(); self.more_btn.setText("More "); self.more_btn.setPopupMode(QToolButton.InstantPopup); self.more_btn.setToolTip("Everything else this window can do.")
        self.more_menu = QMenu(self.more_btn); self.more_menu.setToolTipsVisible(True); self.more_btn.setMenu(self.more_menu)
        for w in (self.cover_btn, None, changes, corrected, again, players, None, campaign, None, open_all, close_all, self.group, self.along, None, self.help_btn):
            if w is None:
                self.more_menu.addSeparator(); continue
            if w is self.along and not ctx.play:
                continue
            act = self.more_menu.addAction(w.text()); act.setToolTip(w.toolTip()); w.setParent(self); w.hide()
            if w.isCheckable():   # the box itself stays what is asked and remembered
                act.setCheckable(True); act.setChecked(w.isChecked()); act.triggered.connect(lambda on, w=w: w.setChecked(on)); w.toggled.connect(act.setChecked)
            else:
                act.triggered.connect(lambda _=False, w=w: w.click())
        for w in (QLabel("Show"), self.show_filter, self.kind, self.search, self.walk_btn, self.next_btn, self.unsure_btn, self.possible_btn, summary, self.more_btn, self.progress_bar, self.progress):
            top.addWidget(w)
        top.addStretch(); layout.addLayout(top)
        review.addWidget(keys, 1); layout.addLayout(review)
        # v2.65: the explanation and the keys fold away behind ⓘ Help (remembered)
        self._help_widgets = (intro, keys)
        show_help = str(get_value("roll_finder/help_v267", "false")).lower() == "true"   # v2.67: folded by default (F1 shows the keys)
        self.help_btn.setChecked(show_help)
        for w in self._help_widgets:
            w.setVisible(show_help)
        self.help_btn.toggled.connect(self._toggle_help)
        # v2.46: said where you will see it (it was only in the status line at the bottom)
        self.banner = QLabel(); self.banner.setWordWrap(True); self.banner.hide()
        tone(self.banner, "notice")
        layout.addWidget(self.banner)
        from .review_windows import SessionTimeline
        self.timeline = SessionTimeline(self)   # v2.64: the whole session at a glance; click to go there
        self.timeline.clicked.connect(self._jump_to_time)
        self.timeline.fmt = lambda t: self.fmt_time(t)[:8]
        layout.addWidget(self.timeline)

        # v2.67: two panes: the short list of rolls on the left; the selected roll's details and the lines around it on
        # the right (the list keeps its folders per roll; ⇆ All columns shows every column in the list for editing)
        split = QSplitter(Qt.Horizontal); split.setChildrenCollapsible(False)
        self.table = QTableWidget(0, len(COLS)); self.table.setHorizontalHeaderLabels(COLS)
        h = self.table.horizontalHeader()
        for c in (C_TIME, C_ASKER):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        # v2.43: the other columns have set widths (Asked for / Read as / Sheet fitted and capped in _fit_columns), so a
        # long sheet note or a wide list no longer takes the width from "What was said" (which made rows very tall).
        # Drag a header edge to change one.
        for c in (C_CHECK, C_READ, C_SHEET, C_NOTE, C_WHO, C_ADV, C_OUT, C_PLAY, C_USED, C_TARGET, C_EFFECT):
            h.setSectionResizeMode(c, QHeaderView.Interactive)
        h.setSectionResizeMode(C_LINE, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(C_DONE, QHeaderView.ResizeToContents)
        for c, w in ((C_NOTE, 260), (C_WHO, 150), (C_ADV, 120), (C_OUT, 90), (C_PLAY, 50), (C_USED, 150), (C_CHECK, 140),
                     (C_TARGET, 150), (C_EFFECT, 110)):
            self.table.setColumnWidth(c, w)
        h.setSectionResizeMode(C_SAID, QHeaderView.Stretch)
        # v2.42: the controls together on the right (only the on-screen order; drag headers to change it)
        arrange(h, "roll_finder_v254", [C_TIME, C_DONE, C_LINE, C_CHECK, C_ASKER, C_SAID, C_READ, C_USED, C_SHEET, C_NOTE, C_WHO,
                                        C_TARGET, C_ADV, C_OUT, C_EFFECT, C_PLAY])
        self.table.horizontalHeaderItem(C_DONE).setToolTip(DONE_TIP)
        self.table.horizontalHeaderItem(C_TARGET).setToolTip(TARGET_TIP)
        self.table.horizontalHeaderItem(C_EFFECT).setToolTip("Result: Killed it (a player's killing blow on the target), or Went down / "
                                                              "Died (the character in Who, on a DM attack or damage taken). Counted in "
                                                              "the summaries only when you choose it.")
        self.table.setWordWrap(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)   # v2.61: Ctrl / Shift-click several rows
        self.table.cellDoubleClicked.connect(self._double_clicked)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)   # v2.50: right-click in the main table too
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.cellClicked.connect(self._cell_clicked)
        self._following = callable(getattr(ctx, "follow", None)) and str(get_value("roll_finder/follow_editor", "false")).lower() == "true"   # v2.84 (#35)
        self._from_editor, self._editor_eid = False, None
        self._follow_timer, self._editor_timer = QTimer(self), QTimer(self)
        for timer, fn in ((self._follow_timer, self._follow_row), (self._editor_timer, self._follow_line)):
            timer.setSingleShot(True); timer.setInterval(150); timer.timeout.connect(fn)
        self.table.currentCellChanged.connect(lambda r, _c, was, _d: (r == was and (self._edits or self._speaker_edits) or self._show_context(r), self._following and not self._from_editor
                                                             and self._follow_timer.start()))
        self.table.itemChanged.connect(self._done_changed)   # v2.54: the ✓ Checked tick
        split.addWidget(self.table)
        right = QSplitter(Qt.Vertical); right.setChildrenCollapsible(False)
        self.details_box = QGroupBox("Selected roll"); dl = QVBoxLayout(self.details_box); dl.setContentsMargins(8, 4, 8, 6)
        self.details = QLabel("Select a row."); self.details.setWordWrap(True); self.details.setTextFormat(Qt.RichText)
        self.details.setAlignment(Qt.AlignTop | Qt.AlignLeft); self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        # v2.83: in a scrolling box: with a long flag the wrapped text was taller than its place, and its end was cut off
        self.details_scroll = QScrollArea(); self.details_scroll.setWidgetResizable(True); self.details_scroll.setFrameShape(QFrame.NoFrame)
        self.details_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.details_scroll.setWidget(self.details)
        self.details_scroll.setMinimumHeight(110); dl.addWidget(self.details_scroll, 1)
        self._detail_holder = QVBoxLayout(); self._detail_edit = None   # v2.79: Used / Target / Adv / Result set here too
        dl.addLayout(self._detail_holder)
        self.all_cols_btn = QPushButton("⇆ All columns"); self.all_cols_btn.setCheckable(True)
        self.all_cols_btn.setToolTip("Show every column in the list, to change Used, Target / by, Adv / Dis, Result or the note "
                                     "there (the keys P, F, N, I, C, J, K work in the list either way). Press again for the short list.")
        self.all_cols_btn.toggled.connect(self._all_columns)
        drow = QHBoxLayout(); drow.addWidget(tone(QLabel("Set them above, in the list (⇆ All columns), or right-click a row."), "dim"), 1)
        drow.addWidget(self.all_cols_btn); dl.addLayout(drow)
        right.addWidget(self.details_box)

        box = QGroupBox("Lines around the selected row (correct the text or speaker, then Apply)")   # v2.67: short title
        box.setToolTip("To split a line where people talk over each other: {Sam} Okay! | {Alex} Yay! | {Kit} Let's go.")
        bl = QVBoxLayout(box)
        self.ctx_table = QTableWidget(0, 4); self.ctx_table.setHorizontalHeaderLabels(["Time", "Who", "Text", "Listen"])
        ch = self.ctx_table.horizontalHeader()
        ch.setSectionResizeMode(0, QHeaderView.ResizeToContents); ch.setSectionResizeMode(1, QHeaderView.Interactive)
        ch.setSectionResizeMode(2, QHeaderView.Stretch); ch.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.ctx_table.setColumnWidth(1, 160)   # v2.43: room for the speaker list (it was sized to the name under it)
        self.ctx_table.setWordWrap(True)
        arrange(ch, "roll_finder_lines", [0, 2, 1, 3])   # Time · Text · Who · ▶
        # v2.121: not on any key: C (checked) after a click on a line put "c" in place of its words
        self.ctx_table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.ctx_table.itemChanged.connect(self._ctx_edited)
        self.ctx_table.setContextMenuPolicy(Qt.CustomContextMenu)   # v2.46: right-click a line: Add roll here…
        self.ctx_table.customContextMenuRequested.connect(self._ctx_menu)
        self.ctx_table.setToolTip("Click Who to change the speaker, ▶ to listen. Right-click a line to add a roll the finder "
                                  "missed (Add roll here…).")
        self.ctx_table.cellClicked.connect(self._ctx_clicked)
        self.ctx_table.cellPressed.connect(lambda *_: setattr(self, "_go_from", "ctx"))   # v2.57: Go to line uses it
        self.table.cellPressed.connect(lambda *_: setattr(self, "_go_from", "table"))   # v2.50.5: one speaker list at a time, made on click
        bl.addWidget(self.ctx_table, 1)
        # v2.73: scrolling to the top or bottom of the lines brings in the next minute, so the list no longer stops
        self.ctx_table.verticalScrollBar().valueChanged.connect(self._ctx_scrolled)
        crow = QGridLayout(); crow.setHorizontalSpacing(4); crow.setVerticalSpacing(4)   # v2.68: two rows of three, so the right side can be narrow
        earlier = QPushButton("◀ Earlier 30 s"); earlier.clicked.connect(lambda: self._extend_context(-30))
        earlier.setToolTip("Show 30 more seconds before the roll (press again for more): to find the spell cast or what led to it. "
                           "Scrolling to the top of the lines also brings in a minute more.")
        later = QPushButton("Later 30 s ▶"); later.clicked.connect(lambda: self._extend_context(30))
        later.setToolTip("Show 30 more seconds after the roll (press again for more): to find the result or the response.")
        self.play_on = QPushButton("▶ Play from here (30 s)"); self.play_on.clicked.connect(self._play_on)
        self.play_on.setToolTip("Plays 30 seconds from the line you clicked last: a line in the lines below, or the start of the "
                                "selected row, to hear what was said next.")
        self.apply_btn = QPushButton("Apply changes"); self.apply_btn.clicked.connect(self._apply_texts); self.apply_btn.setEnabled(False)
        self.apply_btn.setToolTip("Writes your corrected lines and speakers into the transcript (one Ctrl+Z in the editor undoes "
                                  "them) and looks for rolls again. A line whose speaker you change is marked Reviewed, as in the editor.")
        go = QPushButton("Go to line in editor"); go.clicked.connect(lambda: self._go(self.table.currentRow()))
        go.setToolTip("Goes to the line you clicked last: a line in the lines below, or the selected roll.")
        pause_btn = QPushButton("⏯ Pause / resume"); pause_btn.clicked.connect(self._toggle_current)
        for n, w in enumerate((earlier, later, self.play_on, pause_btn, self.apply_btn, go)):
            w.setMinimumWidth(0); w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            crow.addWidget(w, n // 3, n % 3)
        bl.addLayout(crow)
        right.addWidget(box); right.setStretchFactor(0, 0); right.setStretchFactor(1, 1); right.setSizes([340, 560]); right.setMinimumWidth(240)
        split.addWidget(right)
        split.setStretchFactor(0, 3); split.setStretchFactor(1, 2); split.setSizes([1215, 565])
        layout.addWidget(split, 1)
        QShortcut(QKeySequence("F1"), self, activated=self._show_keys)   # v2.67: the keys, in a window of their own
        QShortcut(QKeySequence("?"), self.table, activated=self._show_keys)
        QShortcut(QKeySequence(Qt.Key_Space), self.table, activated=self._toggle_current)
        # v2.54: keyboard review. Only while the table (or a list in it) has the focus; a list or line being typed in
        # takes its own letters first.
        for key, act in (("J", lambda: self._step(1)), ("K", lambda: self._step(-1)), ("P", lambda: self._key_outcome("pass")),
                         ("F", lambda: self._key_outcome("fail")), ("N", lambda: self._key_outcome("none")),
                         ("I", lambda: self._key_outcome("ignore")), ("C", self._key_checked), ("Return", self._key_checked), ("E", self._key_edit),
                         ("Enter", self._key_checked), ("U", self._next_to_check), ("Shift+U", self._next_unsure),
                         ("R", lambda: self._play_over(self.table.currentRow())), (">", lambda: self._speed(1)), ("<", lambda: self._speed(-1))):
            sc = QShortcut(QKeySequence(key), self.table, activated=act)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
        # v2.121: who and what kind, and all of these also with a line of the lines panel selected
        review = [("W", self._key_kind)] + [(str(n), lambda n=n: self._key_who(n)) for n in range(1, 10)]
        for key, act in review:
            QShortcut(QKeySequence(key), self.table, activated=act).setContext(Qt.WidgetWithChildrenShortcut)
        for key, act in review + [("J", lambda: self._step(1)), ("K", lambda: self._step(-1)), ("P", lambda: self._key_outcome("pass")), ("F", lambda: self._key_outcome("fail")),
                                  ("N", lambda: self._key_outcome("none")), ("I", lambda: self._key_outcome("ignore")), ("C", self._key_checked), ("U", self._next_to_check),
                                  ("Shift+U", self._next_unsure), ("Space", self._toggle_current)]:
            QShortcut(QKeySequence(key), self.ctx_table, activated=act).setContext(Qt.WidgetWithChildrenShortcut)
        # v2.65: Ctrl+F search, Ctrl+G go to a time, Ctrl+Z undo your last choice, Ctrl+= / Ctrl+- / Ctrl+0 text size
        for key, act in (("Ctrl+F", lambda: (self.search.setFocus(), self.search.selectAll())), ("Ctrl+G", self._go_to_time_ask),
                         ("Ctrl+Z", self._undo_last_choice), ("Ctrl+=", lambda: self._text_size(1)), ("Ctrl++", lambda: self._text_size(1)),
                         ("Ctrl+-", lambda: self._text_size(-1)), ("Ctrl+0", lambda: self._text_size(0))):
            QShortcut(QKeySequence(key), self, activated=act)
        QShortcut(QKeySequence(Qt.Key_Escape), self.search, activated=self.search.clear).setContext(Qt.WidgetShortcut)
        # v2.65: right-click a column header to hide or show columns (remembered)
        h.setContextMenuPolicy(Qt.CustomContextMenu)
        h.customContextMenuRequested.connect(self._header_menu)
        h.setToolTip("Right-click to hide or show columns. Drag a header to move it, its edge to resize it.")
        self._restore_view_prefs()
        self.status = QLabel(); self.status.setWordWrap(True); self.status.setMinimumWidth(200)   # v2.72: wraps (it set the smallest width)
        # v2.67: one warning chip instead of a grey paragraph; the full text in its tooltip, or click it
        self.sheets = QPushButton(""); self.sheets.setFlat(True); tone(self.sheets, "warn"); self.sheets.hide()
        self.sheets.clicked.connect(self._sheets_note)
        buttons = QDialogButtonBox(QDialogButtonBox.Close); buttons.rejected.connect(self.reject)
        buttons.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        self.in_finder = None   # v2.142: set when only its Session summary is on screen (TranscriptEditor.session_summary)
        self.bar = ctx.bar() if callable(getattr(ctx, "bar", None)) and not self.for_phone else None   # v2.141: play_bar.PlayBar
        if self.bar is not None:
            layout.addWidget(self.bar)
        srow = QHBoxLayout(); srow.setSpacing(12); srow.addWidget(self.status, 1); srow.addWidget(self.sheets); srow.addWidget(buttons)
        layout.addLayout(srow)   # v2.83: one line (it was three)
        # v2.136: a small window: shorter buttons, and the progress in words in the bar's tooltip
        from .small_window import SmallWindow
        self._small, self._small_texts = False, [(self.play_on, self.play_on.text(), "▶ Play 30 s"), (pause_btn, pause_btn.text(), "⏯ Pause"), (go, go.text(), "Go to line"),
                                                 (self.next_btn, self.next_btn.text(), "To check ▶ (U)"), (self.unsure_btn, self.unsure_btn.text(), "Unsure ▶ (⇧U)")]
        if self.bar is not None:
            self._small_texts.append((self.bar.editor, self.bar.editor.text(), "Editor"))
        self._small_watch = SmallWindow(self, self._set_small)
        self._edits = {}; self._speaker_edits = {}
        self.status.setTextFormat(Qt.RichText); self.status.linkActivated.connect(self._count_clicked)   # v2.84
        self.status.setToolTip("Click a count to show only those rows. Show → All rows shows everything again.")
        self._steps, self._was = ChoiceSteps(), {}
        last = getattr(ctx, "last_log", None)
        self._log_now = last() if callable(last) else []
        self._reload()
        from .window_state import finish; finish(self, layout=283)
        self.table.setFocus()   # v2.121: the keys work at once (the Show list had the focus)
        if self._opened_news:   # v2.84 (N74)
            from .notices import notify
            notify(self._opened_news, self)

    def _take_news(self, before):
        """v2.84 (N74): the rows that are new or read differently than in `before` (saved rows). -> a sentence, or ""."""
        found = news(before, self._log_now)
        if not found or not (found["new"] or found["changed"] or found["gone"]):
            return ""
        self._was = found["changed"]
        self._new_keys = set(found["new"]) | set(found["changed"])
        return (f"{len(found['new'])} new row(s), {len(found['changed'])} read differently, {found['gone']} gone. "
                + ("Show → New or changed lists them (hover the yellow time for what it was). " if self._new_keys else "")
                + "Your choices are not touched.")

    def _count_clicked(self, which):
        """v2.84: a count in the line at the bottom shows only its rows."""
        filters = {"all": "all", "unknown": "unknown", "odd": "odd", "flags": "flags", "taken": "taken"}
        if which in filters:
            self.show_filter.setCurrentIndex(self.show_filter.findData(filters[which]))
        else:
            self._show_only([x["key"] for x in self._counted_rolls() if x["outcome"] == which],
                            {"pass": "passed", "fail": "failed"}[which], hint="")

    def _counted_rolls(self):
        return [x for x in self.all_rows if x["type"] == "roll" and x["kind"] == "roll" and x["outcome"] not in ("none", "ignore", "reroll")]

    # ---- data ----
    def _reload(self, *_):
        self._sheets_kept.clear()   # v2.121
        self._party_cache = None   # v2.72: names may have changed (Player Assignment)
        self._seen_version = self.ctx.version() if hasattr(self.ctx, "version") else 0
        if hasattr(self, "banner"):
            self.banner.hide()
        d = self.ctx.data()
        self._raw_overrides = dict(self.ctx.overrides())   # as saved (v2.52: rows read them through _alias)
        self.overrides = dict(self._raw_overrides)
        self._old_of, self._aliased = {}, set()
        self.events, self.segments, self.taken = d["events"], d["segments"], d["taken"]
        # v2.67: a transcript Reviewed (nearly) throughout: its Reviewed speakers are trusted for Who
        segs = [x for x in self.segments if str(x.get("text") or "").strip()]
        self._reviewed_starts = {round(float(x.get("start") or 0), 2) for x in segs if x.get("speaker_confirmed")}
        self._mostly_reviewed = bool(segs) and len(self._reviewed_starts) >= 0.95 * len(segs)
        from . import roll_finder as rf_mod
        rf_mod.EXTRA_TYPES[:] = self._roll_types()   # v2.63: your own roll types, offered in Asked for too
        self.events = sorted(list(self.events) + self._added_events(), key=lambda e: e["start"])
        current = self.kind.currentData()
        self.kind.blockSignals(True); self.kind.clear(); self.kind.addItem("Any kind", "")
        # v2.59: the common kinds are always listed (a kind with no rows shows an empty list: none were found)
        common = {"Attack roll", "Spell attack", "Damage", "DM attack", "Damage taken", "Death save", "Healing", "Initiative",
                  "Saving throw", "Roll (check not said)"}
        for label in sorted({check_label(e["check"]) for e in self.events} | common):
            self.kind.addItem(label, label)
        if current and self.kind.findData(current) >= 0:
            self.kind.setCurrentIndex(self.kind.findData(current))
        self.kind.blockSignals(False)
        self.all_rows = self._build_rows()
        self._keep_under_new_keys()
        if not hasattr(self, "_opened_news"):   # v2.84: what changed since this window was last open
            before, self._log_now = self._log_now, self.log_rows() if self._log_now else []
            text = self._take_news(before)
            self._opened_news = "Since this window was last open (the transcript edited, or rolls found better): " + text if text else ""
        self._fill()
        self._save_log()

    def _remember_sheets(self):
        """v2.121: a character's sheet is looked up once, not 400 times for every choice; forgotten when the rolls are found again."""
        self._sheets_kept = {}

        def kept(name):
            ask = getattr(self.ctx, name)

            def answer(key):
                if (name, key) not in self._sheets_kept:
                    self._sheets_kept[(name, key)] = ask(key)
                return self._sheets_kept[(name, key)]
            return answer
        for name in ("sheet_for", "lookup"):
            if callable(getattr(self.ctx, name, None)):
                setattr(self.ctx, name, kept(name))

    def _look_again(self):
        """v2.60: Look again, then say what changed (it is the same search as when the window opens, on the transcript
        as it is now; your choices are not touched, so there is nothing to undo)."""
        before = self.log_rows()
        self._new_keys, self._was = set(), {}
        self._reload()
        self._log_now = self.log_rows()
        text = self._take_news(before)
        self._fill()
        from .notices import notify
        notify("Looked again: " + (text or "no change (same search as when the window opened; your choices are not touched)."), self)

    def _rebuild(self):
        """v2.59: after a choice: the rows worked out again from the rolls already found (no new search of the
        transcript, which made every Target / Result / ✓ change stutter)."""
        self._behind = False
        self._raw_overrides = dict(self.ctx.overrides())
        self.overrides = dict(self._raw_overrides)
        self._old_of, self._aliased = {}, set()
        self.all_rows = self._build_rows()
        self._keep_under_new_keys()
        key, texts, speakers = (self._current()[1] or {}).get("key"), dict(getattr(self, "_edits", {})), dict(getattr(self, "_speaker_edits", {}))
        around = getattr(self, "_ctx_before", 10), getattr(self, "_ctx_after", 30)
        self._fill()
        self._save_log()
        self._show_details(self.table.currentRow())   # v2.79: the details pane's boxes follow the rebuilt row
        if (texts or speakers) and key and (self._current()[1] or {}).get("key") == key:
            if (self._ctx_before, self._ctx_after) != around:   # v2.150: a corrected line further away, brought in with Earlier or Later
                self._ctx_before, self._ctx_after = around; self._show_context(self._ctx_row, keep=True)
            self._still_waiting(texts, speakers)
        elif texts:
            from .notices import notify
            notify("Not applied, because its row is no longer in the list: " + " / ".join(f"“{t}”" for t in texts.values()), self)

    def _still_waiting(self, texts, speakers):
        """v2.148.5: corrections in the lines panel that wait for Apply, put back after the rows were worked out again (they were lost without a word)."""
        shown = {s.get("_edit_id"): r for r, s in enumerate(self.ctx_lines)}
        now = {s.get("_edit_id"): s for s in self.ctx_lines}   # what the line says already is not waiting any more
        self._edits = {k: v for k, v in texts.items() if k in now and v != str(now[k].get("text", "")).strip()}
        self._speaker_edits = {k: v for k, v in speakers.items() if k in now and v != (now[k].get("speaker_id", "") or "")}
        self.ctx_table.blockSignals(True)
        for eid, text in self._edits.items():
            self.ctx_table.item(shown[eid], 2).setText(text)
        for eid, sid in self._speaker_edits.items():
            self.ctx_table.item(shown[eid], 1).setText(self._ctx_who_label(sid) + " (Apply)")
        self.ctx_table.blockSignals(False)
        self.apply_btn.setEnabled(bool(self._edits or self._speaker_edits))

    def _alias(self, new, old, by_old):
        """v2.52: the key a row uses. Choices saved under the old key are copied in memory to the new one (nothing is
        written), unless the new key has its own. Returns old when the line has no id."""
        if not new:
            return old
        raw = getattr(self, "_raw_overrides", self.overrides)
        if not hasattr(self, "_old_of"):
            self._old_of, self._aliased = {}, set()
        self._old_of[new] = old
        for field, value in by_old.get(old, ()):
            if (new, field) not in raw:
                self.overrides[(new, field)] = value
                self._aliased.add((new, field))
        return new

    @staticmethod
    def _from_ask(choices):
        """v2.84.1: the choices made on an ask that go with its number when that is found later: not the ✓ (you never saw the
        number), nor the "no advantage" the tick wrote down for the empty row."""
        d = dict(choices)
        return {f: v for f, v in d.items() if f != "checked" and not (d.get("checked") and f == "adv" and v == "-")}

    def _combat_names(self):
        """v2.53: the names offered under Target / by (the party, the campaign's names, names typed in this window) and
        the ones a target is suggested from (not the party)."""
        party = list(self.ctx.people())
        try:
            listed = list(self.ctx.targets()) if hasattr(self.ctx, "targets") else []
        except Exception:
            listed = []
        typed = sorted({v for (k, f), v in self.overrides.items() if f == "target" and v})
        names, seen = [], set()
        for n in party + listed + typed:
            if n and n.casefold() not in seen:
                seen.add(n.casefold()); names.append(n)
        self._target_names = names
        low_party = {n.casefold() for n in party} | {n.split()[0].casefold() for n in party if n.split()}
        enemies = {}
        for n in listed + typed:
            if not n or n.casefold() in low_party:
                continue
            enemies.setdefault(n, n)
            first = n.split()[0]
            if len(first) >= 4 and first.casefold() not in low_party:
                enemies.setdefault(first, n)   # "Bramwick" said for "Bramwick Tallcoat"
            last = n.split()[-1]
            if (len(n.split()) > 1 and len(last) >= 6 and last.casefold() not in low_party
                    and first.rstrip(".").casefold() not in ("mr", "mrs", "ms", "miss", "dr", "sir", "lady", "lord", "madam")):
                enemies.setdefault(last, n)   # v2.61: "the sniper" said for "Kobold Sniper"
        self._enemy_names = enemies
        self._seg_starts = [float(x["start"]) for x in self.segments]

    def _after_text(self, t, seconds=15.0):
        import bisect
        lo, hi = bisect.bisect_left(self._seg_starts, t), bisect.bisect_right(self._seg_starts, t + seconds)
        return " ".join(str(x.get("text") or "") for x in self.segments[lo:hi])

    def _combat_fields(self, key, key0, e, r, side, who=""):
        """v2.53: (target, suggested target, result, suggested result) for a row. Yours come first; Target / by set on the
        roll's first row applies to its other rows."""
        vs = self.overrides.get((key, "target")) or (self.overrides.get((key0, "target")) if key != key0 else "") or ""
        effect = self.overrides.get((key, "effect"), "")   # v2.155: also on a death save (After it: Died), which has no side
        if not side and effect != "died":
            effect = ""
        vs_suggest = ""
        if side == "heal":   # v2.72: who was healed, guessed from the lines around it (never an enemy, no Result)
            if not vs:
                try:
                    vs_suggest = healing_target(self.segments, float((r or {}).get("start") or e.get("start") or 0), who or "",
                                                self._heal_names(), lambda sid: (self.ctx.lookup(sid)[0] if sid else "") or "")[0]
                except Exception:
                    vs_suggest = ""
            return vs, vs_suggest, "", ""
        if not vs and side:
            words = " ".join(str(x or "") for x in ((r or {}).get("text"), e.get("ask_text")))   # the row's own lines only
            from .context_clues import name_in
            vs_suggest = name_in(words, getattr(self, "_enemy_names", {}))   # v2.61: a one-word name only with a capital
        effect_suggest = ""
        if side and not effect:
            end = float((r or {}).get("end") or e.get("end") or 0)
            effect_suggest = combat_effect(((r or {}).get("text") or "") + " " + self._after_text(end), side) or ""
        return vs, vs_suggest, effect, effect_suggest

    def _heal_names(self):
        """v2.72: {a character's or player's name (and a character's first name) in lower case: the character}."""
        cached = getattr(self, "_party_cache", None)
        if cached is not None:
            return cached
        out = {}
        try:
            for sid, label in (self.ctx.speakers() if hasattr(self.ctx, "speakers") else []):
                if self.ctx.role(sid) == "DM":
                    continue
                character = (self.ctx.lookup(sid)[0] or "").strip()
                if not character:
                    continue
                for alias in (character, character.split()[0], self.ctx.who(sid) or ""):
                    if len(alias.strip()) >= 2:
                        out.setdefault(alias.strip().lower(), character)
        except Exception:
            pass
        self._party_cache = out
        return out

    @staticmethod
    def _one_suggestion_per_roll(rows, window=30.0):
        """v2.53: the same Result suggested on an attack and on its damage (or a damage total said twice) is one kill or
        one fall: only the last of those rows keeps the suggestion, and none does once you set a Result there."""
        for i, y in enumerate(rows):
            if not y.get("effect_suggest"):
                continue
            near = [z for z in rows[i + 1:] if z.get("side") == y.get("side") and whose(z) == whose(y)
                    and float(z["start"]) - float(y["start"]) <= window]
            before = [z for z in rows[:i] if z.get("side") == y.get("side") and whose(z) == whose(y)
                      and float(y["start"]) - float(z["start"]) <= window and z.get("effect")]
            if before or any(z.get("effect") or z.get("effect_suggest") == y["effect_suggest"] for z in near):   # also Damaged: you said what came of it
                y["effect_suggest"] = ""

    def _set_combat(self, key, field, value, current):
        """v2.53: Target / by or Result you chose: kept, and the rows worked out again (a target on a roll's first row
        applies to its other rows)."""
        saved = self.overrides.get((key, field))
        if (value or "") == (current or "") or (saved is not None and (value or "") == (saved or "")):
            return   # v2.59: also when it was just saved (Enter, then the box losing focus, sent it twice)
        with self._one_step(FIELD_NAMES.get(field, field.replace("_", " "))):
            self._set_choice(key, field, value)
        self._rebuild()

    def _use_fight_suggestions(self, x):
        """v2.53: every suggested Target / by and Result in the fight this row is in, kept as your choices."""
        lo, hi = fight_span(self.events, float(x["start"]))
        n = 0
        with self._one_step("the suggestions of a fight"):
            for y in self.all_rows:
                if not (lo - 1 <= float(y["start"]) <= hi + 60) or not y.get("side"):
                    continue
                if y.get("vs_suggest") and not y.get("vs"):
                    self._set_choice(y["key"], "target", y["vs_suggest"]); n += 1
                if y.get("effect_suggest") and not y.get("effect"):
                    self._set_choice(y["key"], "effect", y["effect_suggest"]); n += 1
        self._reload()
        from .notices import notify
        notify(f"{n} suggestion(s) kept in the fight from {self.fmt_time(lo)[:8]} to {self.fmt_time(hi)[:8]}." if n else
               "No suggestions in this fight.", self)

    def _keep_under_new_keys(self):
        """v2.52: a choice found under a row's old key is copied to the row's new key (the old one is kept), so it stays
        with the row when the roll is later found at another time or as another kind."""
        copy = getattr(self.ctx, "copy_override", None)
        if copy is None:
            return
        for new, field in sorted(getattr(self, "_aliased", ())):
            if field != "added":
                copy(self._old_of[new], new, field)
        self._raw_overrides.update({k: self.overrides[k] for k in self._aliased})
        self._aliased = set()

    @contextlib.contextmanager
    def _one_step(self, label):
        """v2.84: the choices made inside are one step for Ctrl+Z (a tick keeps five choices, a change to several rows many)."""
        if getattr(self, "_in_step", False):
            yield
            return
        times = self.ctx.override_times if hasattr(self.ctx, "override_times") else dict
        self._in_step, before, was = True, dict(self.ctx.overrides()), dict(times())
        try:
            yield
        finally:
            self._in_step = False
            from .database import now_iso
            after, put = dict(self.ctx.overrides()), getattr(self.ctx, "put_back", None)
            if after == before and put:   # v2.153: the same choice once more is no change: it keeps its time, or Ctrl+Z took it away instead of the one before
                for (key, field), when in times().items():
                    if was.get((key, field)) not in (None, when) and (key, field) in after:
                        put(key, field, after[key, field], was[key, field])
            self._steps.add(label, before, after, now_iso(), was, dict(times()))

    def _together(self):
        """v2.84.1: the choices set inside are written to the database once (only around loops that ask nothing)."""
        return (getattr(self.ctx, "together", None) or contextlib.nullcontext)()

    def _set_choice(self, key, field, value):
        """v2.52: save a choice under the row's key. Clearing it also clears the same choice under the row's older key,
        or the old one would show again. Nothing else is changed."""
        self.ctx.set_override(key, field, value)
        old = getattr(self, "_old_of", {}).get(key)
        if not value and old and (old, field) in getattr(self, "_raw_overrides", {}):
            self.ctx.set_override(old, field, "")
        ask = getattr(self, "_carried", {}).get(key)   # v2.84 (#47)
        if not value and ask and (ask, field) in getattr(self, "_raw_overrides", {}):
            self.ctx.set_override(ask, field, "")

    def _added_events(self):
        """v2.46: rolls you added with Add roll here… (kept as choices under the key "added|n"). v2.63: with their lines
        (asked, what for, roll, damage, target, result) and the choices made in the window (manual_roll)."""
        import json
        from .manual_roll import event_from_manual, presets
        out = []
        self._added = {}
        for (key, field), value in self.overrides.items():
            if field != "added" or not value:
                continue
            try:
                a = json.loads(value)
            except Exception:
                continue
            e = event_from_manual(a, key, self.segments)
            e["preset"], e["old_names"] = presets(a), not a.get("named")
            self._added[key] = a
            out.append(e)
        return out

    _NAMED_AFTER = ("scene", "ask", "intent", "result", "target", "leap", "against", "missing")

    @classmethod
    def _new_name(cls, k, names):
        """The key k with an older row name in it given its new one (names: {old: new}); k itself when there is none."""
        if k in names:
            return names[k]
        head, _, rest = str(k).partition("|")
        if head in cls._NAMED_AFTER:
            if rest in names:
                return f"{head}|{names[rest]}"
            first, _, last = rest.rpartition("|")
            if first in names:
                return f"{head}|{names[first]}|{last}"
        return k

    def _read_old_names(self, names):
        """v2.127: the choices kept under the older names of a roll you added, read under its new ones (in memory only)."""
        self._older_names = dict(getattr(self, "_older_names", {}), **names)
        raw = getattr(self, "_raw_overrides", self.overrides)
        for (k, f), v in raw.items():
            if f == "added":
                continue
            k2, v2 = self._new_name(k, names), self._new_name(v, names)
            if k2 != k and (k2, f) not in raw:
                self.overrides[(k2, f)] = v2
                self._old_of[k2] = k
            elif v2 != v:
                self.overrides[(k, f)] = v2

    def _keep_new_names(self, key):
        """v2.127: before a roll you added is saved under its new name, its older choices are put there for good."""
        names = {o: n for o, n in getattr(self, "_older_names", {}).items() if n.startswith(key + "|")}
        for (k, f), v in dict(self.ctx.overrides()).items():
            k2, v2 = self._new_name(k, names), self._new_name(v, names)
            if f == "added" or (k2, v2) == (k, v):
                continue
            if k2 != k:
                self.ctx.set_override(k, f, "")
            if k2 == k or (k2, f) not in self._raw_overrides:
                self.ctx.set_override(k2, f, v2)

    # what the Edit window holds: these choices are part of the roll itself once it is saved there
    IN_WINDOW = ("check", "who", "adv", "outcome", "target", "used", "effect", "intent", "note")

    def _own_rows(self, key):
        """The rows of a roll you added, the one its number is on first."""
        rows = [x for x in getattr(self, "all_rows", []) if x["type"] == "roll" and x["event"].get("added_key") == key]
        return sorted(rows, key=lambda x: (bool((x.get("result") or {}).get("rerolled")), rows.index(x)))

    def _row_choices(self, key):
        """v2.127: [(row key, field, value)] of the choices made in the list on a roll you added that its window holds too."""
        rows = self._own_rows(key)
        if not rows:
            return []
        saved, names = dict(self.ctx.overrides()), getattr(self, "_older_names", {})
        saved = {**{(self._new_name(k, names), f): v for (k, f), v in saved.items()}, **{kf: v for kf, v in saved.items()}}
        at = list(dict.fromkeys([rows[0]["key"], rows[0]["key0"]] + [x["key"] for x in rows if not (x.get("result") or {}).get("rerolled")]))
        out = []
        for f in self.IN_WINDOW:
            for k in (reversed(at) if f == "effect" else at):
                v = saved.get((k, f))
                if v and not (f == "outcome" and v not in ("pass", "fail")):
                    out.append((k, f, v))
        return out

    def _with_row_choices(self, key, a):
        """v2.127: a roll you added as it is now: as saved, with what you set on its row in the list since. The Edit window opened
        with only what was saved, so a change made in the list did not show there."""
        a, seen = dict(a, lines=dict(a.get("lines") or {})), set()
        for _k, f, v in self._row_choices(key):
            if f in seen:
                continue
            seen.add(f)
            if f == "intent":
                a["lines"].pop("intent", None) if v == "-" else a["lines"].__setitem__("intent", v)
            else:
                a[f] = "" if f == "adv" and v == "-" else v
        return a

    def _replacement_of(self, x):
        """v2.127: the roll of yours ("added|n") that took the place of this row the finder found, or ""."""
        if x["type"] != "roll" or x["event"].get("added_key") or x.get("outcome") != "ignore":
            return ""
        near = ""
        for key, a in getattr(self, "_added", {}).items():
            if a.get("instead_of") == x["key"]:   # v2.132: also when it was merged since, with another reason
                return key
            if x.get("reason") != REPLACED:
                continue
            lines = a.get("lines") or {}
            if x.get("edit_id") and x["edit_id"] in (a.get("edit_id"), lines.get("roll"), lines.get("ask")):
                near = key
        return near

    def _own_key(self, x):
        """The roll of yours a row belongs to or was replaced by ("added|n"), or ""."""
        return (x.get("event") or {}).get("added_key") or x.get("replaced_by") or ""

    def _apply_presets(self, e0, keys):
        """v2.63: the choices made in the Add roll window, as the rows' choices (yours made later in this window win)."""
        p = e0.get("preset")
        if not p or not keys:
            return
        res = list(e0.get("results") or [])
        own = [k for i, k in enumerate(keys) if not (i < len(res) and (res[i] or {}).get("rerolled"))] or keys
        for f, v in p["first"].items():
            self.overrides.setdefault((own[0], f), v)
        for f, v in p["last"].items():
            self.overrides.setdefault((own[-1], f), v)
        if p.get("tick_all"):   # v2.63.1: the folder row and every row in it
            for k in keys + [f"scene|{keys[0]}"]:
                self.overrides.setdefault((k, "checked"), "1")
        for n, d in enumerate(p.get("against") or []):
            for f, v in d.items():
                self.overrides.setdefault((f"against|{keys[0]}|{n}", f), v)

    def _dm_names(self):
        """v2.50: the DM's names in this session (their player name and "DM"), so a roll credited by the name said counts for the DM."""
        names = {"DM"}
        try:
            for sid, label in (self.ctx.speakers() if hasattr(self.ctx, "speakers") else []):
                if self.ctx.role(sid) == "DM":
                    names.update({label, self.ctx.who(sid)})
        except Exception:
            pass
        return names

    def _ac_set(self, character):
        """v2.50: the AC you set for this character in this session (right-click a row → Set AC…), or None."""
        try:
            v = self.overrides.get((f"ac|{character}", "ac")) if character else None
            return int(v) if v else None
        except (TypeError, ValueError):
            return None

    def _bladesong(self, e, summary):
        """(INT modifier, when said) when Bladesong / bladesinging was said earlier in the same fight (v2.50.3)."""
        intmod = ((summary or {}).get("modifiers") or {}).get("INT")
        if intmod is None or "bladesong" not in str(summary).casefold():
            return None   # v2.59: only a character whose sheet has Bladesong (it was added to anyone attacked)
        events = getattr(self, "events", [])
        kinds = ("attack", "spell_attack", "dm_attack", "damage", "initiative")
        fights = [x["start"] for x in events if x["check"][0] in kinds] + [t["start"] for t in getattr(self, "taken", [])]
        starts = {x["start"] for x in events if x["check"][0] == "initiative"}
        said = bladesong_said(self.segments, fights, starts, e["start"], e["end"])
        return (int(intmod), said) if said is not None else None

    def _person(self, sid):
        return (self.ctx.lookup(sid)[0] or self.ctx.who(sid)) if sid else ""

    def _credit(self, e, r):
        """Whose row this is -> (sid, name, note). A name said ("Mia got 15", "Robin, give me…") wins; then a
        number the DM reads out after a player's check, or another player reads out for the one who made the check,
        counts for that player; otherwise whoever said it. name, when given, is used instead of sid's character."""
        role, who = self.ctx.role, self.ctx.who
        kind = e["check"][0]
        asker_is_player = bool(e["asked_by"]) and role(e["asked_by"]) != "DM"
        if kind == "dm_attack":   # the row belongs to the character attacked
            if e.get("target"):
                return "", e["target"], ""
            sid = e.get("target_sid") or ""
            if sid and e.get("target_shield"):
                return sid, "", f"{self.ctx.who(sid)} cast Shield, so they are taken as the one attacked"   # v2.84
            if sid and e.get("target_guess") and not (r and r.get("kind") == "damage"):
                # v2.58: nobody said who; the player who answered (first, or with "It hits") was taken
                # v2.59: worded so it is not read as being about the line before it in the Note
                return sid, "", (f"Who is a guess: nobody said who was attacked; {self.ctx.who(sid)} answered the DM, "
                                 f"so it is put on their character. Check Who")
            return sid, "", ("" if sid else "who was attacked is not known: set Who")
        if not r and e.get("added_key") and e.get("who_named"):
            return "", e["who_named"], ""   # v2.63: a roll you added with no number keeps the Who you chose
        if not r:
            if e.get("target"):
                return "", e["target"], ""
            return (e["asked_by"] if asker_is_player else ""), "", ""
        reader = r.get("speaker", "")
        said_by = r.get("said_by")
        note = (f"“{r['said']}” said by {who(said_by)}" if r.get("unsaid") else f"total read out by {who(said_by)}") if said_by and said_by != reader else ""
        reader_is_player = bool(reader) and role(reader) != "DM"
        if r.get("about_other") and reader_is_player and not r.get("named"):
            return "", "", f"{who(reader)} said this about someone else's damage: set Who"
        # v2.67: on a transcript you have Reviewed (nearly) throughout, a player's own number line is theirs: the
        # Reviewed speaker wins over the guesses below (a target said, another player reading out for the one asked)
        if (reader_is_player and not r.get("named") and r.get("kind") != "damage" and getattr(self, "_mostly_reviewed", False)
                and round(float(r.get("start") or -1), 2) in getattr(self, "_reviewed_starts", set())):
            return reader, "", note
        if r.get("kind") == "d20" and reader and own_number(r):   # v2.116: "I got five" is the speaker's, whoever asked or was named
            return reader, "", note
        if r.get("named"):
            if reader_is_player and self._person(reader) != r["named"]:
                note = note or f"said by {who(reader)}"
            return "", r["named"], note
        if e.get("target") and kind != "initiative" and self._person(reader) != e["target"]:
            if reader_is_player:
                note = note or f"said by {who(reader)}; asked of {e['target']}"
            return "", e["target"], note
        if not reader_is_player and reader and asker_is_player and kind == "save" and not _ME.search(str(e.get("ask_text") or "")):
            return reader, "", note   # v2.116: "the rabbits need to make a con save", asked by a player: the DM's creatures roll it
        if not reader_is_player and asker_is_player and r.get("kind") != "damage":
            return e["asked_by"], "", note   # the DM reading out the player's roll
        if (reader_is_player and asker_is_player and reader != e["asked_by"] and kind in _READER_KINDS
                and r.get("kind") in ("d20", "dc") and r.get("bonus") is None   # v2.57: "17 plus 7" is the roller's own
                and read_out(r, e["asked_by"], getattr(self, "segments", []))):   # v2.116
            return e["asked_by"], "", note or f"said by {who(reader)}; {who(e['asked_by'])} made the check"
        return reader, "", note

    def _sid_of(self, character):
        """The speaker who plays this character here, or ''."""
        rows = self.ctx.speakers() if character and hasattr(self.ctx, "speakers") else []
        return next((sid for sid, _l in rows if str(self.ctx.lookup(sid)[0] or "").casefold() == str(character).casefold()), "")

    def _names_of_speakers(self):
        """v2.159: {speaker id: the names that player is called by here: the character, its first word, the player}, without the DM."""
        out, dms = {}, self._dm_sids()
        for sid, _label in (self.ctx.speakers() if hasattr(self.ctx, "speakers") else ()):
            if sid not in dms:
                c = str(self.ctx.lookup(sid)[0] or "").strip(); out[sid] = [n for n in dict.fromkeys((c, c.split(" ")[0], str(self.ctx.who(sid) or "").strip())) if n]
        return out

    def _yours(self, x):
        """v2.121: Who is your own choice: one was kept and it is another than the finder's. A tick keeps the finder's own Who too; read as chosen, it
        changed what counts (damage "you take" ticked as shown became damage dealt)."""
        who = self.overrides.get((x["key"], "who"))
        return who is not None and str(who).strip().casefold() != str(x.get("who_auto") or "").strip().casefold()

    def _build_rows(self):
        if not hasattr(self, "spells"):
            try:
                self.spells = self.ctx.spells() if hasattr(self.ctx, "spells") else {}
            except Exception:
                self.spells = {}
        out, self._older_names = [], {}
        self._combat_names()
        by_old = {}
        for (k, f), v in getattr(self, "_raw_overrides", self.overrides).items():
            by_old.setdefault(k, []).append((f, v))
        added_used = set()
        # v2.84 (#47): choices made on an ask with no number, whose number is found now
        self._carried, asks_on = {}, {}
        for e0 in self.events:
            asks_on[e0.get("edit_id")] = asks_on.get(e0.get("edit_id"), 0) + 1
        raw = getattr(self, "_raw_overrides", self.overrides)
        for e0 in self.events:
            results = list(e0["results"])
            if e0["check"][0] == "dm_attack" and not any(r.get("kind") == "d20" for r in results):
                results = [None] + results   # the attack itself, even when no number was said
            results = results or [None]
            # v2.52: each row's key is tied to the line its number was said on (line_key); a choice saved under the
            # older key (roll_key: the roll's time and kind) is still read when the new key has none
            # a roll you added (Add roll here) keeps its own key: it is already tied to its "added|n" choice
            keys = [self._alias(None if e0.get("added_key") else line_key(e0, results, i), roll_key(e0, i), by_old)
                    for i in range(len(results))]
            old_keys = []
            if e0.get("added_key"):
                # v2.68: two rolls you added on the same ask (two players, one check, no number said) had the same key,
                # so they shared one set of choices and the second showed the first one's Pass / fail. The later one
                # gets its own key; the first keeps the old key and the choices saved under it
                if any(k in added_used for k in keys):
                    keys = [f"{k}|{e0['added_key']}" for k in keys]
                added_used.update(keys)
                # v2.127: those keys changed with the roll's time and kind, so an edit of either left its choices behind. Its rows
                # are now called after the roll itself; what was saved under the older names is still read
                old_keys, keys = keys, [f"{e0['added_key']}|{i}" for i in range(len(results))]
                if e0.get("old_names"):
                    self._read_old_names(dict(zip(old_keys, keys)))
            key0 = keys[0]
            ask = None if e0.get("added_key") else certain_new_place(e0["results"], e0.get("edit_id"), asks_on)
            mine = self._from_ask(by_old.get(f"line:{ask}|ask", ())) if ask else {}
            if mine and mine.get("outcome") not in ("none", "ignore"):   # "never rolled" is not about this number
                self._carried[key0] = f"line:{ask}|ask"
                for f, v in mine.items():
                    if (key0, f) not in raw:
                        self.overrides[(key0, f)] = v   # only in memory: nothing is written
            self._apply_presets(e0, keys)   # v2.63: a roll you added: the choices made in its window
            # v2.44: "Asked for" you set (kept under the roll's first key), used for the sheet and the stats
            set_check = self.overrides.get((key0, "check"))
            first_label = set_check or ""
            new_check = check_from_label(set_check) if set_check else None
            if new_check and new_check[0] == "dm_attack":
                new_check = ("dm_attack", None)
            e = dict(e0, check=new_check, check_set=True) if new_check else e0
            if e.get("against"):
                # v2.60: the other side's Adv / Dis on the contest (else what the DM said). v2.61: each of the DM's rolls
                # can have its own (two guards, only one at disadvantage); the contest's is used where a roll has none
                set_adv = self.overrides.get((key0, "against_adv"))
                adv = ("" if set_adv == "-" else set_adv) if set_adv is not None else e.get("against_adv", "")
                advs, own = [], []
                for n in range(len(e["against"])):
                    mine = self.overrides.get((f"against|{key0}|{n}", "adv"))
                    advs.append(("" if mine == "-" else mine) if mine is not None else adv)
                    own.append(mine is not None)
                e = dict(e, against=[dict(a, adv_set=own[n] or set_adv is not None) for n, a in enumerate(against_each_adv(e["against"], advs))],
                         against_adv=adv, against_adv_set=set_adv is not None)
            if e["check"][0] in ("skill", "check", "other") and self.overrides.get((key0, "target")):
                e = dict(e, versus=self.overrides[(key0, "target")])   # v2.129: who a check was tried on
            used = self.overrides.get((key0, "used"), "")
            auto, evidence, _eid = detect_outcome(e, self.segments)
            adv_auto, adv_evidence = detect_advantage(e)
            dm_roll = e["check"][0] == "dm_attack"
            for i, r in enumerate(results):
                key, pair_note, dm_attack = keys[i], "", dm_roll
                if r and r.get("pair") and e["check"][0] != "damage":   # v2.84 (N45): "a two and a three": the higher or the lower, by Adv / Dis
                    r, pair_note = roll_hints.pair_used(r, str(self.overrides.get((key, "adv"), adv_auto) or "").strip("-"))
                # v2.50.1: Asked for / Used set on a row under the first one change that row only (they changed the whole
                # roll). On the first row they still apply to the whole roll.
                label_set = (self.overrides.get((key, "check"), "") if i else "") or first_label
                own = check_from_label(self.overrides.get((key, "check"), "")) if i else None
                if own:   # v2.121: a row can be made the DM's, or a player's, on its own
                    dm_attack = own[0] == "dm_attack"
                    own = ("dm_attack", None) if dm_attack else own
                crossed = dm_attack != (e0["check"][0] == "dm_attack")
                if r and dm_attack and crossed and (i == 0 or own):
                    want = "damage" if label_set == "Damage taken" else "d20"
                    if (r.get("kind") == "damage") != (want == "damage"):
                        r = dict(r, kind=want, **({"dice": []} if want == "damage" else {}), die=None, bonus=None, nat=None if want == "damage" else r.get("nat"))
                row_e = dict(e, check=own, check_set=True) if own else dict(e, check=r["own_check"]) if r and r.get("own_check") and not new_check else e
                row_used = (self.overrides.get((key, "used"), "") if i else "") or used
                if own and r and not dm_attack:
                    if own[0] == "damage" and r.get("kind") != "damage":
                        r = dict(r, kind="damage", dice=[], die=None, bonus=None, nat=None)
                    elif own[0] != "damage" and r.get("kind") == "damage":
                        r = dict(r, kind="d20", die=None, bonus=None, nat=None)
                if crossed and dm_attack:   # who was attacked: whoever the number was put on, but never the DM
                    sid, name, credit_note = self._credit(e0, r)
                    if sid and self.ctx.role(sid) == "DM" or name in self._dm_names() or not (sid or name):
                        sid, name, credit_note = "", "", "who was attacked is not known: set Who"
                else:
                    sid, name, credit_note = self._credit(row_e, r)
                who_override = self.overrides.get((key, "who"))
                # v2.69: the finder's own Who, kept for "What you corrected"
                who_auto = name or ((self.ctx.lookup(sid)[0] or self.ctx.who(sid) or "") if sid else "")
                if who_override and not name and sid and who_override.casefold() in {
                        str(self.ctx.lookup(sid)[0] or "").casefold(), str(self.ctx.who(sid) or "").casefold()}:
                    who_override = ""   # v2.54: Who kept as the speaker already gives it (✓ Checked): the player is kept too
                if who_override or name:
                    character = who_override or name; summary, note = self.ctx.sheet_for(character); player = ""
                else:
                    character, summary, note = self.ctx.lookup(sid) if sid else ("", None, "")
                    player = self.ctx.who(sid) if sid else ""
                row_auto, row_evidence = (auto, evidence) if not (crossed and own) else ("", "")
                if row_e["check"][0] == "initiative":
                    row_auto, row_evidence = "", ""   # v2.121: initiative is not passed or failed
                if dm_attack and not (r and r.get("kind") == "damage"):
                    ac_mine = self._ac_set(character)
                    ac = ac_mine or e.get("ac_said") or (summary or {}).get("ac_estimate")
                    total = (r or {}).get("total")
                    shield = e.get("shield")
                    blade = None if (ac_mine or e.get("ac_said")) else self._bladesong(e, summary)
                    # v2.77: Mage Armor (13 + DEX) once said in the session; else the AC shows both ("13, or 16 with Mage Armor")
                    mage = None if (ac_mine or e.get("ac_said")) else mage_armor(summary, self.segments, e["start"])
                    if mage and mage["said"] is not None:
                        ac = mage["ac"]
                    if blade and ac:
                        ac += blade[0]   # v2.50: Bladesong said before the attack: + INT modifier
                    # v2.155: cover adds to the AC only when it was said for this attack, or set by you on a roll you added; an AC said aloud or set by you has it in it
                    from .context_clues import advantage_of_dm, cover_said
                    cover, cover_line = e.get("cover") or "", None
                    if not cover and not e.get("added_key") and not (ac_mine or e.get("ac_said")):
                        cover, cover_line = cover_said(self.segments, sid or self._sid_of(character), self._dm_sids(), e["start"], float((r or {}).get("end") or e["end"]) + 15, names=self._names_of_speakers())
                    under = COVER.get(cover, 0)
                    ac_now = (ac + (5 if shield else 0) + under) if ac else ac   # v2.46: Shield adds 5 to AC (until the start of their next turn)
                    how = [p for p in (f"Mage Armor said at {self.fmt_time(mage['said'])[:8]}" if mage and mage["said"] is not None else "",
                                       f"Bladesong {blade[0]}" if blade else "") if p]
                    label = (f"AC {ac}" + (" (set by you)" if ac_mine else " (said)" if e.get("ac_said") else
                                           f" (sheet + {' + '.join(how)})" if how else
                                           f", or {mage['ac']} with Mage Armor (not said)" if mage else "")) if ac else ""
                    if shield:
                        label = (label + f" + 5 Shield" + ("" if under else f" = {ac_now}")) if ac else "Shield: AC + 5"
                    if under:
                        label = (label + f" + {under} {cover.lower()} cover = {ac_now}") if ac else (label + ", " if label else "") + f"{cover} cover: AC + {under}"
                    info = {"options": {}, "label": label}
                    # v2.50.3: one short thing per line (it was one long red sentence); red only with something to check
                    check_me = False
                    odd = f"{total} against AC {ac_now}" if (total is not None and ac_now) else ""
                    if shield:
                        on_sheet = any("shield" == str(s).casefold() for s in (summary or {}).get("spells") or [])
                        odd = "\n".join(p for p in (odd, f"Shield +5: {self.ctx.who(shield['speaker'])} said “{shield['text']}”"
                                                    + (" (on their sheet)" if on_sheet else "")) if p)
                    if under:
                        odd = "\n".join(p for p in (odd, f"{cover} cover +{under}: " + (f"{self.ctx.who(cover_line.get('speaker_id', ''))} said “{str(cover_line.get('text') or '').strip()}”"
                                                    if cover_line else "set by you")) if p)
                    better = "" if e.get("added_key") else advantage_of_dm(self.segments, self._dm_sids(), e["start"], float((r or {}).get("end") or e["end"]))
                    if better:
                        odd = "\n".join(p for p in (odd, f"With advantage: “{better}”") if p)
                    if blade:
                        odd = "\n".join(p for p in (odd, f"Bladesong +{blade[0]}: said at {self.fmt_time(blade[1])[:8]}") if p)
                    if r and r.get("dm_answer"):
                        check_me = True
                        odd = "\n".join(p for p in (odd, f"Check speaker: “{r['text']}” answered “What did it roll?” but is labelled "
                                                    f"{self.ctx.who(r.get('speaker', ''))} (counted as the DM's)") if p)
                    if not row_auto and ac_outcome(total, ac_now):
                        row_auto, row_evidence = ac_outcome(total, ac_now), odd
                    elif row_auto and ac_outcome(total, ac_now) and ac_outcome(total, ac_now) != row_auto:
                        # v2.46: what was said wins; say why the numbers disagree
                        check_me = True
                        odd += ("\nSaid to miss, so the AC was higher (a spell or cover?)"
                                if row_auto == "fail" else "\nSaid to hit, so the AC was lower than this")
                    kind = "roll"
                elif r and r.get("kind") == "healing":
                    info, odd, kind = {"options": {}, "label": ""}, "", "healing"   # v2.58: healing done
                elif (r and r.get("kind") in ("other", "passive")) or row_e["check"][0] in ("loot", "other", "passive"):
                    # v2.63: loot, a type of your own: not a d20 stat (a type of your own rolled on a d20 still is)
                    d20_own = row_e["check"][0] == "other" and bool(r) and r.get("kind") == "d20"
                    info, odd, kind = {"options": {}, "label": ""}, "", ("roll" if d20_own else "other")
                else:
                    info = (self._sheet_info(summary, row_e, r, row_used) if (r and not dm_attack) else {"options": {}, "label": ""})
                    if r and r.get("open_bonus") and r.get("total") is None:
                        r = worked_out_damage(r, info)   # v2.58: "five plus..." with the bonus from the sheet
                    odd = assess(r, info) if (r and not dm_attack) else ""
                    if r and r.get("unsaid"):
                        odd = "; ".join(p for p in ("number not said: it hit (met the AC)", odd) if p)
                    if r and r.get("worked_out"):
                        odd = "; ".join(p for p in (f"total not said: {r['worked_out']} from the sheet", odd) if p)
                    elif r and r.get("open_bonus"):
                        odd = "; ".join(p for p in (f"die {r['faces'][0]} said, bonus not said and not on the sheet: set the total", odd) if p)
                    kind = "damage" if r and r.get("kind") == "damage" else ("dc" if r and r.get("kind") == "dc" else "roll")
                if kind == "roll" and row_e["check"][0] == "death" and not r and not row_auto:
                    later = death_save_later(e, self.segments)   # v2.58: rolled behind the screen: decided by what is said later
                    if later:
                        row_auto, row_evidence = later[0], later[1]
                        odd = "; ".join(p for p in (f"number not said: {'passed' if later[0] == 'pass' else 'failed'} from later talk "
                                                    f"({self.fmt_time(later[2])[:8]}: “{later[1][:60]}”): check", odd) if p)
                info_only = kind == "roll" and dm_attack and not (r and r.get("kind") == "damage") and not check_me and not credit_note
                if credit_note:
                    odd = f"{odd}; {credit_note}" if odd else credit_note
                said_odd = [pair_note, (r or {}).get("sum_odd") or "",
                            f"said {r['corrected_from']} first, then corrected" if (r or {}).get("corrected_from") is not None else ""]
                if any(said_odd):   # v2.84 (N43, N44, N45)
                    odd = "; ".join(p for p in [odd] + said_odd if p)
                if e.get("added_key"):
                    odd = "; ".join(p for p in ("added by you" + (f": {e['added_note']}" if e.get("added_note") else ""), odd) if p)
                mine = self.overrides.get((key, "note")) or (self.overrides.get((key0, "note")) if i == 0 else "")
                if mine:   # v2.63.1: a note you wrote (or had written from the details) on a row the finder found
                    odd = "; ".join(p for p in (f"✎ {mine}", odd) if p)
                if e.get("opposed") and i == 0 and not e.get("against"):   # v2.56: a contest (v2.57: their rolls are rows of it)
                    odd = "; ".join(p for p in (f"contest against {e['opposed']}: their roll not heard", odd) if p)
                outcome = self.overrides.get((key, "outcome"), row_auto if kind == "roll" else "")
                side = "dm" if dm_attack else ("player" if (kind == "damage" or row_e["check"][0] in ("attack", "spell_attack", "unknown"))
                                               and kind != "dc" else "")
                if kind == "healing":
                    side = "heal"   # v2.72: a healing row has a Target / by too: who was healed
                vs, vs_suggest, effect, effect_suggest = self._combat_fields(key, key0, e, r, side, character)
                out.append({"type": "roll", "key": key, "key0": key0, "key_old": old_keys[i] if old_keys else roll_key(e0, i), "event": e, "result": r, "summary": summary,
                            "check": row_e["check"], "check_set": bool(own) if i else bool(row_e.get("check_set")),   # v2.68: "set by you" is per row: the first row's choice marked every row, which hid Damage on an attack's damage rows
                            "used": row_used, "flags": [], "sid": sid if not (who_override or name) else "",
                            "player": player, "character": character, "info": info, "odd": odd, "info_only": info_only, "sheet_note": note, "kind": kind,
                            "dm_attack": dm_attack, "outcome": outcome or "", "auto": row_auto or "", "evidence": row_evidence,
                            "reason": self.overrides.get((key, "reason"), ""),
                            "adv": self.overrides.get((key, "adv"), adv_auto if kind == "roll" and not dm_attack else "").strip("-"),
                            "adv_auto": adv_auto, "adv_evidence": adv_evidence, "adv_manual": (key, "adv") in self.overrides,
                            "manual": (key, "outcome") in self.overrides, "start": r["start"] if r else e["start"],
                            "end": r["end"] if r else e["end"], "edit_id": (r or {}).get("edit_id") or e["edit_id"],
                            "side": side, "vs": vs, "vs_suggest": vs_suggest, "effect": effect, "effect_suggest": effect_suggest,
                            "checked": bool(self.overrides.get((key, "checked"))),
                            "who_auto": who_auto, "check_auto": e0["check"], "made_dm": bool(dm_attack and own and not dm_roll)})
                if dm_attack and character and character in self._dm_names():
                    out[-1]["flags"].append("Who is the DM: on an attack of the DM and its damage, Who is the character attacked or hurt")
        for t in self.taken:
            key = f"taken|{t['start']:.1f}"
            who_auto = t.get("target_guess") or t.get("target") or ""
            target = self.overrides.get((key, "who"), who_auto)
            vs, vs_suggest, effect, effect_suggest = self._combat_fields(key, key, {"context": t.get("text", "")},
                                                                         {"text": t.get("text", ""), "end": t["end"]}, "dm")
            out.append({"type": "taken", "key": key, "taken": t, "target": target, "start": t["start"], "end": t["end"],
                        "edit_id": t["edit_id"], "kind": "taken", "character": target, "who_auto": who_auto, "outcome": "", "odd": "",
                        "manual": (key, "who") in self.overrides, "side": "dm", "vs": vs, "vs_suggest": vs_suggest,
                        "effect": effect, "effect_suggest": effect_suggest, "checked": bool(self.overrides.get((key, "checked")))})
        out.sort(key=lambda x: x["start"])
        self._one_suggestion_per_roll(out)
        self._link_and_flag(out)
        self._later_links(out)
        names = self._dm_names()
        dms = lambda x: not x.get("npc") and not self._yours(x) and ((x.get("character") or x.get("player") or "") in names or bool(x.get("sid")) and self.ctx.role(x["sid"]) == "DM")
        for x in out:   # v2.127: what the finder heard goes in the folder of the roll that took its place
            x["replaced_by"] = self._replacement_of(x)
        # v2.127: a number you said was re-rolled is no roll of its own: with the same number twice, the one kept was taken for a repeat
        aside = lambda x: x.get("replaced_by") or (x.get("event") or {}).get("added_key") and (x.get("result") or {}).get("rerolled")
        fold, uncounted = repeat_rows([x for x in out if not aside(x)], dms)   # v2.55: one roll = one row
        by_key = {y["key"]: y for y in out}
        for k, under in list(fold.items()):   # v2.63: the same number as a roll you added: yours is the one counted
            xr, yr = by_key.get(k), by_key.get(under)
            if (xr is not None and yr is not None and k in uncounted and xr["event"].get("added_key")
                    and not yr["event"].get("added_key") and under not in fold):
                fold.pop(k); uncounted.discard(k)
                fold[under] = k; uncounted.add(under)
            elif (xr is not None and yr is not None and xr["event"].get("added_key") and not yr["event"].get("added_key") and under not in fold):
                fold.pop(k); fold[under] = k   # v2.123: which of them counts stays as it is, but yours stays in the folder of its roll ("4d8", then your 17)
        for k, right in taken_back(out).items():   # v2.155: "No wait, it was four": the first number does not count
            if not self._yours(by_key[k]):
                fold[k] = right; uncounted.add(k); by_key[k]["odd"] = "\n".join(p for p in (by_key[k].get("odd"), "Taken back in the line after it: the later number counts") if p)
        for x in out:
            x["fold_under"], x["repeat"] = fold.get(x["key"], ""), x["key"] in uncounted
        self._count_duplicate_lines_once(out)   # v2.62: a number on a line that repeats an overlapping line
        kept = reroll_rows(out, self.segments)   # v2.56: Lucky / Halfling luck: the re-rolled dice fold under the roll kept
        for x in out:   # v2.63.1: re-rolls you added fold under the roll kept
            if x["type"] == "roll" and (x.get("result") or {}).get("rerolled"):
                main = next((y for y in out if y["type"] == "roll" and y["event"].get("added_key") == x["event"].get("added_key") and y.get("result")
                             and not y["result"].get("rerolled") and y["kind"] == "roll"), None)
                if main is not None:
                    kept[x["key"]] = main["key"]
        own = {}
        for y in out:
            if y["type"] == "roll" and y["event"].get("added_key") and not (y.get("result") or {}).get("rerolled"):
                own.setdefault(y["event"]["added_key"], y)
        for x in out:
            if x.get("replaced_by") in own:
                x["fold_under"] = own[x["replaced_by"]]["key"]; x["scene"] = f"scene|{own[x['replaced_by']]['key0']}"
                x["odd"] = "; ".join(p for p in ("what the finder heard: your own roll counts in its place", x["odd"]) if p)
        self._settle_initiative(out)   # v2.128: one number for each person in a fight
        times = {y["key"]: y["start"] for y in out}
        for x in out:
            if x["key"] in kept and x["key"] not in fold:
                x["reroll"] = x["fold_under"] = kept[x["key"]]
                if not x["manual"]:
                    x["outcome"] = x["auto"] = "reroll"   # a re-rolled die has no Pass / fail of its own (v2.59: shown as Re-rolled)
                x["odd"] = "; ".join(p for p in (f"re-rolled: the roll at {self.fmt_time(times[kept[x['key']]])[:8]} is the one kept "
                                                 "(this one counts only as a natural 20 / 1)", x["odd"]) if p)
        self._hint_rows(out)   # v2.84: what the lines around a roll say about it
        self._ac_from_table(out)
        self._turn_flags(out)   # v2.62: whose turn it is, as evidence for Who
        self._bonus_flags(out)   # v2.62: the bonus said fits another character's sheet
        self._point_flags(out)   # v2.83: What happened gives the roll to someone else
        out.extend(self._attack_scenes(out))   # v2.61: one folder per attack (before the flags are counted)
        for x in out:   # v2.60: a flag on a row you ticked ✓ (or set Re-rolled / Ignore / No roll on) is dealt with
            if x.get("flags") and (x.get("checked") or (x.get("manual") and x.get("outcome") in ("reroll", "ignore", "none"))):
                x["flags_done"], x["flags"] = x["flags"], []
        out.extend(self._scenes(out))   # v2.57: one folder per check
        out.extend(self._initiative_folders(out))   # v2.128
        out.extend(self._ask_groups(out))   # v2.78: two people rolling for one ask: their folders in one folder
        out.sort(key=lambda x: x["start"])
        return out

    def _settle_initiative(self, out):
        """v2.128: the initiative rows of each fight: whose number counts, and the numbers that are nobody's ("He's got a 20" said by a
        player was counted as that player's own). Those stay in sight in the fight's folder; nothing you set is changed."""
        self._initiatives, self._ways_kept = [], None
        dm = self._dm_sids()
        is_dm = lambda x: bool(x.get("npc") or (x["event"] or {}).get("npc")) or x.get("sid") in dm and bool(x.get("sid"))
        for rows in self._late_joiners(initiative.groups(out), out):
            counted, others, asks = initiative.settle(rows, self._yours, is_dm)
            for x in counted:
                x["fold_under"] = ""
            for x in counted:   # two numbers of one person, neither set by you
                who = x.get("character") or x.get("player")
                if who and not x.get("npc") and not x["event"].get("added_key") and not x.get("checked") and sum(who == (y.get("character") or y.get("player")) for y in counted) > 1:
                    x["flags"].append(f"two numbers for {who}: is one a familiar's or somebody else's? Edit initiative… puts it right")
            for x in asks:
                x["fold_under"] = ""
                x["repeat"] = x["repeat"] or bool(counted)   # answered: not an ask with no number
            for x in others:
                if x.get("replaced_by") or x.get("outcome") in ("ignore", "none") or x.get("reroll"):
                    continue
                x["fold_under"], x["flags"] = "", []
                if x["repeat"] or x.get("said_again"):   # the same number said once more: theirs, counted once
                    x["repeat"] = True
                    continue
                x["repeat"] = x["initiative_other"] = True
                said = x.get("player") or x.get("character") or ""
                x["who_auto"] = x["character"] = x["player"] = x["sid"] = ""
                x["odd"] = "; ".join(p for p in (f"said by {said}: given to nobody and not counted. Edit initiative… gives it to someone" if said else
                                                 "given to nobody and not counted", x["odd"]) if p)
            names = {initiative.name_of(x) for x in counted if initiative.number(x) is not None}
            called = initiative.called_after(self.segments, max([float(x["start"]) for x in counted], default=0.0), {n: self._said_as(n) for n in names}) if counted else {}
            how = {"dex": self._dex_of, "called": called.get}
            for x in counted:
                x["goes_first"] = bool(x["event"].get("goes_first"))
            placed = initiative.in_order(counted, **how)   # v2.132: ties
            for n, (x, why) in enumerate(placed):
                x["place"], x["tie"], x["order_of"] = n, why, len(self._initiatives) + 1
            self._initiatives.append({"how": how, "ties": list(dict.fromkeys(f"{initiative.number(x)}: {why}" for x, why in placed if why)), "rows": rows, "counted": counted, "others": others, "asks": asks})

    @staticmethod
    def _late_joiners(groups, out):
        """v2.134: initiative rolled while a fight goes on, by one at most, is somebody joining it: no fight of its own."""
        whole = []
        for rows in groups:
            t = min(float(x["start"]) for x in rows); who = {initiative.name_of(x).casefold() for x in rows if initiative.number(x) is not None and not initiative.about_another((x["result"] or {}).get("text"))} - {"?"}
            before = min(float(x["start"]) for x in whole[-1]) if whole else None
            if whole and len(who) <= 1 and t <= fight_cast.fight_end(out, before):
                for x in rows:
                    x["joined"] = True
                whole[-1] = whole[-1] + rows
            else:
                whole.append(rows)
        return whole

    def _dex_of(self, name):
        """v2.132: the Dexterity modifier of a character (its sheet) or a creature (your books), or None."""
        if not name:
            return None
        try:
            summary = self.ctx.sheet_for(name)[0] if name in self.ctx.people() else None
        except Exception:
            summary = None
        if summary:
            return (summary.get("modifiers") or {}).get("DEX")
        return (self._creature(name) or {}).get("dex")

    def _places(self, key, g, order, start, until):
        """v2.133: ([{"name", "group", "after", "members"}], are they yours) the enemies' places in this fight's initiative: as you set them, else read
        from the order the DM called once everybody had a number."""
        import json
        names, mine = [w for w, _v in order], self.overrides.get((key, "places"))
        if mine:
            try:
                out = [p for p in json.loads(mine) if p.get("name")]
            except ValueError:
                out = []
        elif not names:
            return [], False
        else:
            first = {}
            for x in sorted(g["rows"], key=lambda x: float(x["start"])):
                if initiative.number(x) is not None and (x.get("character") or x.get("player")):
                    first.setdefault(x.get("character") or x.get("player"), float(x["start"]))
            began, dm = max(first.values(), default=start), self._dm_sids()
            people = {p: self._said_as(p) for p in dict.fromkeys([*self._present(start), *(n for n in names if n not in self._dm_names())])}
            heard = [float(s["start"]) for s, _n, _nat in initiative.heard(self.segments, start, began + 90)]   # somebody's number may not have been taken as a roll
            out = []
            for t in (began, max(heard, default=began)) if dm else ():
                out = out or turn_order.places(turn_order.rundown(self.segments, t, people, self._enemy_ways(), lambda sid: sid in dm), names)
        set_here = [v for (k, f), v in self.overrides.items() if f == "target" and v]
        g["cast"] = self._cast(start, until, [p["name"] for p in out])
        if not mine:   # v2.134: who is in the fight for certain and was not in the order: there from later on
            out += [{"name": c["name"], "group": c["group"], "after": "?", "joined": c["first"], "line": c["line"], "time": c["first"], "why": c["why"]}
                    for c in g["cast"] if c["sure"] and not any(fight_cast.same(c["name"], p["name"]) for p in out) and c["name"] not in names]
        for p in out:
            c = next((c for c in g["cast"] if fight_cast.same(c["name"], p["name"])), None)
            if c and c["left"]:
                p.update(left=c["left"], how=c["how"])
            p["members"] = turn_order.members(self.segments, start, until + 600, p["name"], set_here) if p.get("group") else {}
        for n in [m for p in out for m in [p["name"], *p["members"]]]:   # offered under Target / by
            if n not in self._target_names:
                self._target_names.append(n)
        return out, bool(mine)

    def _cast(self, start, until, called):
        dm = self._dm_sids(); party = [w for p in self._present_all() for w in self._said_as(p)]
        people = getattr(self, "_enemy_names", {}); known = [*called, *(people.values() if isinstance(people, dict) else people)]
        return fight_cast.cast(self.segments, self._rows_now, start, until, self._enemy_ways(), lambda sid: sid in dm, party, known)

    def _others_in(self, g):
        """Who may be in the fight too: named, but not certain, or not in the list you made."""
        have = [p["name"] for p in g["places"]] + [initiative.name_of(x) for x in g["counted"]]
        return [c for c in g.get("cast") or [] if not any(fight_cast.same(c["name"], n) for n in have)]

    def _enemy_ways(self):
        """What the DM can call an enemy: names you set, the campaign's people, the adventure's and the monster book's creatures."""
        if not hasattr(self, "_creatures"):
            try:
                self._creatures = list(self.ctx.creature_names()) if callable(getattr(self.ctx, "creature_names", None)) else []
            except Exception:
                self._creatures = []
        kept = getattr(self, "_ways_kept", None)
        if kept is not None:
            return kept
        everybody, known = {p.casefold() for p in self._present_all()}, {c.casefold() for c in self._creatures}
        set_ = list(dict.fromkeys(v for (_k, f), v in self.overrides.items() if f == "target" and v and v.casefold() not in everybody and "(" not in v and len(v.split()) <= 3))
        party = {w.casefold() for p in self._present_all() for w in self._said_as(p)}
        people = getattr(self, "_enemy_names", {}); people = list(people.values() if isinstance(people, dict) else people)
        self._ways_kept = {w: v for w, v in turn_order.ways([*(t for t in set_ if t.casefold() in known), *(str(p) for p in people), *self._creatures, *set_]).items() if w not in party}
        return self._ways_kept

    def _present_all(self):
        return [str(p) for p in self.ctx.people() if p]

    def _creature(self, name):
        look = getattr(self.ctx, "creature", None)
        try:
            return look(name) if callable(look) and name else None
        except Exception:
            return None

    def _said_as(self, name):
        """The ways a name is said when the order is called: the character, its first name, the player."""
        ways = [str(name), initiative.first_name(name)]
        try:
            for sid, _l in self.ctx.speakers():
                if str(self.ctx.lookup(sid)[0] or "").casefold() == str(name).casefold():
                    ways.append(str(self.ctx.who(sid) or ""))
        except Exception:
            pass
        return list(dict.fromkeys(ways))

    def _initiative_folders(self, out):
        """v2.128: one folder for each fight's initiative: who asked, everybody's number, and the other numbers heard. Only how they are shown."""
        heads, self._rows_now = [], out
        for n, g in enumerate(self._initiatives, 1):
            rows = [x for x in g["rows"] if x in g["counted"] or x in g["asks"]] or g["rows"]
            call = next((x["event"] for x in g["rows"] if not x["event"].get("unasked") and x["event"].get("asked_by") and initiative.is_call(x["event"].get("ask_text"))), None)
            if call is None:   # yours alone, with the ask chosen in their window or not
                call = next((x["event"] for x in g["rows"] if not x["event"].get("unasked") and x["event"].get("asked_by")), None)
            src = call or g["rows"][0]["event"]   # its lines, but not whose roll it is: the folder is nobody's own
            ev = {k: src.get(k) for k in ("start", "end", "edit_id", "check", "ask_text", "asked_by")}
            anchor = src.get("edit_id") or f"{g['rows'][0]['start']:.0f}"
            key = f"initiative|{anchor}"
            start = min([float(x["start"]) for x in g["rows"]] + ([float(call["start"])] if call else [])); end = max(float(x["end"]) for x in g["rows"])
            have = {str(x.get("character") or x.get("player") or "").casefold() for x in g["counted"]}
            party = self._present(start); missing = [p for p in party if p.casefold() not in have]
            order = initiative.order(g["counted"], **g["how"])
            until = min(fight_cast.fight_end(out, start), self._initiatives[n]["rows"][0]["start"] - 5 if n < len(self._initiatives) else 1e9)
            g["places"], mine = self._places(key, g, order, start, until)
            g["perhaps"] = self._others_in(g)
            for x in g["counted"]:
                if x.get("joined"):
                    x["odd"] = "; ".join(p for p in (f"joined the fight at {self.fmt_time(x['start'])[:8]}", x["odd"]) if p)
            numbers = {}
            for w, v in order:
                numbers.setdefault(w, []).append(v)
            short = lambda w: next((p["name"] + (" (group)" if p.get("group") else "") for p in g["places"] if p["name"] == w), None) or f"{initiative.first_name(w)} {numbers[w].pop(0)}"
            who = "  ·  ".join(short(w) for w in turn_order.woven([w for w, _v in order], [p for p in g["places"] if p["after"] != "?"]))
            late = [p for p in g["places"] if p["after"] == "?"]
            who += ("  ·  " if who and late else "") + ", ".join(f"{p['name']} (joined{' ' + self.fmt_time(p['joined'])[:8] if p.get('joined') else ''})" for p in late)
            head = self._line_row(key, "initiative", "", start, end, ev["edit_id"], who, "", ev,
                                  note="; ".join((["no number yet: " + ", ".join(missing)] if missing else []) + [f"tie at {t}" for t in g["ties"]] + (["perhaps also: " + ", ".join(f"{p['name']} ({self.fmt_time(p['first'])[:8]})" for p in g["perhaps"][:6]) + ": Edit initiative… adds one"] if g["perhaps"] else [])), read=f"{len(party) - len(missing)} of {len(party)} players" if party else "")
            head.update(fight=n, group=g)
            heads.append(head)
            if call is not None and not any(x["event"] is call for x in g["asks"]):
                heads.append(dict(self._line_row(f"ask|{key}", "ask", "", call["start"], call["start"] + 1, call.get("edit_id"), self.ctx.who(call["asked_by"]), call["ask_text"], ev), ask_group=key))
            names = [w for w, _v in order]
            for i, p in enumerate(g["places"]):   # v2.133: the DM's enemies, called with no number
                known = p.get("members") or {}
                text = ("joined later, its place not said" if p["after"] == "?" else "first" if not p["after"] else f"after {initiative.first_name(p['after']) if p['after'] in names else p['after']}") + (", as a group" if p.get("group") else "") + (f"; {p['how']} at {self.fmt_time(p['left'])[:8]}" if p.get("left") else "")
                heads.append(dict(self._line_row(f"place|{key}|{i}", "place", "", p.get("time") or end, (p.get("time") or end) + 2, p.get("line") or ev["edit_id"], p["name"], text, ev,
                                                 note="; ".join(q for q in (("set by you" if mine else (f"{p['why']} at {self.fmt_time(p['joined'])[:8]}: right? Edit initiative… changes it" if p.get("why") else "from the order the DM called: right? Edit initiative… changes it")),
                                                                            "told apart as " + ", ".join(m + (f" ({self.fmt_time(t)[:8]})" if t else "") for m, t in known.items()) if known else "") if q)), ask_group=key))
            for x in rows:
                x["ask_group"] = key
            again = [x for x in g["others"] if not x.get("initiative_other")]
            for x in again:
                x["ask_group"] = key
            rest = [x for x in g["others"] if x not in rows and x not in again]
            if rest:
                nums = ", ".join(str(initiative.number(x)) for x in rest if initiative.number(x) is not None)
                heads.append(dict(self._line_row(f"others|{key}", "others", "", min(x["start"] for x in rest), max(x["end"] for x in rest), rest[0]["edit_id"], "given to nobody", "", ev, read=nums), ask_group=key))
                for x in rest:
                    x["group_parent"] = f"others|{key}"
        return heads

    def _hint_rows(self, out):
        """v2.84: notes, flags and guesses from the lines around each roll (app/roll_hints): the first number of a re-roll
        (N51), two dice for advantage (N45), a die named before the number (N41), a total out of reach (N42), temporary
        bonuses (#17) and a DC said earlier (N46). Your own choices are never changed."""
        dm = self._dm_sids()
        if getattr(self, "_hint_lines_for", None) is not self.segments:
            self._hint_lines, self._hint_lines_for = roll_hints.Lines(self.segments, dm), self.segments
        lines, by_key = self._hint_lines, {x["key"]: x for x in out}
        note = lambda x, text: x.update(odd="; ".join(p for p in (x["odd"], text) if p))
        for main in {x["reroll"] for x in out if x.get("reroll")}:
            if main in by_key:
                first = [x for x in out if x.get("reroll") == main and not x.get("repeat")]
                faces = [str(read_as(x["result"]) or "?").replace(" (die or total?)", "") for x in sorted(first, key=lambda x: x["start"])]
                if faces:
                    note(by_key[main], f"re-rolled: first {', then '.join(faces)}")
        for low, high in roll_hints.second_dice(out, lines).items():
            x, y = by_key[low], by_key[high]
            x["other_die"] = x["fold_under"] = high
            x["repeat"] = True   # one roll: only the die that counts is counted
            how = "advantage" if y["adv"] == "adv" else "disadvantage"
            note(x, f"the other die of a roll with {how}: {y['result']['total']} counts")
            note(y, f"two dice with {how}: {x['result']['total']} and {y['result']['total']}")
        for x in out:   # v2.84: damage said to be halved or none, and where healing came from
            if x["type"] == "taken" or (x["type"] == "roll" and x["kind"] == "damage" and x.get("result") and not x["event"].get("added_key")):
                text = x["taken"]["text"] if x["type"] == "taken" else x["result"].get("text")
                less = roll_hints.less_note(float(x["start"]), text, lines)
                if less:
                    note(x, f"{less[0]} said at {self.fmt_time(less[1])[:8]}: " + ("was this taken at all?" if less[0] == "no damage" else "is this number already halved?"))
            elif x["type"] == "roll" and x["kind"] == "healing" and x.get("result") and not x["used"]:
                source = roll_hints.heal_source(float(x["start"]), lines)
                if source:
                    x["used_suggest"] = source[0]
                    note(x, f"healing from {source[0]}? (said at {self.fmt_time(source[1])[:8]})")
        for x in out:
            if x["type"] != "roll" or x["dm_attack"] or x["kind"] != "roll" or not x.get("result") or x["event"].get("added_key"):
                continue
            die = roll_hints.die_flag(x, lines)
            if die:
                x["flags"].append(die)
                continue
            near = roll_hints.temp_near(x, lines)
            temp = roll_hints.temp_note(x, near)
            if temp:   # instead of "said +7, sheet +3"
                said = assess(x["result"], x["info"])
                x["odd"] = "; ".join(p for p in (f"{temp} (said at {self.fmt_time(near[2])[:8]})", x["odd"].replace(said, "").strip("; ") if said else x["odd"]) if p)
            far = roll_hints.reach_flag(x, near)
            if far:
                x["flags"].append(far)
            dc = roll_hints.dc_for(x, lines)
            fits = dc and x["outcome"] in ("", "pass" if x["result"]["total"] >= dc[0] else "fail")   # not against what was said
            if fits and not x.get("reroll") and not x.get("repeat"):
                text = f"against DC {dc[0]} (the DM at {self.fmt_time(dc[1])[:8]})"
                note(x, text)
                if not x["outcome"] and not x["manual"] and not x["event"].get("opposed"):
                    x["outcome"] = x["auto"] = "pass" if x["result"]["total"] >= dc[0] else "fail"
                    x["evidence"] = text

    def _present(self, t, within=900.0):
        """The players' characters with a line within 15 minutes of this time (who can have rolled)."""
        dm, names = self._dm_sids(), []
        for sid in {s.get("speaker_id") for s in self.segments if s.get("speaker_id") and abs(float(s["start"]) - t) <= within}:
            who = "" if sid in dm else str(self.ctx.lookup(sid)[0] or "")
            if who and who not in names:
                names.append(who)
        return sorted(names, key=str.casefold)

    def _ask_groups(self, out):
        """v2.78 (your choice: folder in a folder): check folders of two or more people answering the same ask line go
        in one parent folder "CON save (2 people)". Only how they are shown: each person's roll counts as before."""
        by = {}
        for h in out:
            if h["type"] == "line" and h["role"] == "check" and str(h["key"]).startswith("scene|"):
                e = h["event"]
                if e.get("edit_id") and not e.get("unasked"):
                    by.setdefault((e["edit_id"], tuple(e["check"])), []).append(h)
        groups = []
        for (ask, check), heads in by.items():
            people = sorted({h["who"] for h in heads if h["who"]}, key=str.casefold)
            if len(heads) < 2 or len(people) < 2:
                continue
            key = f"askgroup|{ask}|{check[0]}|{check[1] or ''}"
            groups.append(self._line_row(key, "askgroup", "", min(h["start"] for h in heads), max(h["end"] for h in heads), ask,
                                         ", ".join(people), f"{check_label(check)} ({len(people)} people)", heads[0]["event"]))
            for h in heads:
                h["ask_group"] = key
        # one folder whose numbers were said by two or more people (one ask, both rolled): a folder per person inside it
        for h in [x for x in out if x["type"] == "line" and x["role"] == "check" and str(x["key"]).startswith("scene|")]:
            rolls = [y for y in out if y.get("scene") == h["key"] and y["type"] == "roll" and y.get("result")
                     and not y.get("repeat") and y.get("outcome") not in ("ignore", "none", "reroll")]
            people = []
            for y in rolls:
                p = y.get("character") or y.get("player") or ""
                if p and p not in people:
                    people.append(p)
            if len(people) < 2:
                continue
            h["text"] = f"{check_label(h['check'])} ({len(people)} people)"
            for p in people:
                mine = [y for y in rolls if (y.get("character") or y.get("player") or "") == p]
                sub = self._line_row(f"person|{h['key']}|{p}", "person", "", min(y["start"] for y in mine), max(y["end"] for y in mine),
                                     mine[0]["edit_id"], p, f"{p}: {check_label(h['check'])}", h["event"],
                                     read=" · ".join(str((y.get("result") or {}).get("total")) for y in mine))
                sub["ask_group"] = h["key"]
                groups.append(sub)
                for y in mine:
                    y["group_parent"] = sub["key"]
        return groups

    def _hidden(self, key):
        """v2.78: a row is hidden while any folder above it is closed (folders can now be inside a folder)."""
        p, seen = self._parent.get(key), set()
        while p and p not in seen:
            if p not in self._expanded:
                return True
            seen.add(p); p = self._parent.get(p)
        return False

    def _depth(self, key):
        p, n, seen = getattr(self, "_parent", {}).get(key), 0, set()
        while p and p not in seen:
            n += 1; seen.add(p); p = self._parent.get(p)
        return n

    # ---- v2.62: Who from whose turn it is and from the bonus said -----------------------------------------------
    def _party_names(self):
        """{spoken name: character}: every player's name and nickname-free first name and every character (and its first
        name), from the speaker list."""
        names = {}
        try:
            for sid, _l in (self.ctx.speakers() if hasattr(self.ctx, "speakers") else []):
                char = str(self.ctx.lookup(sid)[0] or "")
                if not char or self.ctx.role(sid) == "DM":
                    continue
                for n in (char, char.split()[0], str(self.ctx.who(sid) or "")):
                    if n and not re.match(r"(?i)speaker[ _]?\d", n):
                        names.setdefault(n, char)
        except Exception:
            pass
        for c in self.ctx.people() or []:
            if c:
                names.setdefault(c, c); names.setdefault(c.split()[0], c)
        return names

    def _turn_flags(self, out):
        """v2.62: an attack or its damage credited to someone other than the character whose turn the DM gave ("Robin,
        you're up") within the last 2 minutes: a ⚑ to check Who. Never changes Who."""
        from .context_clues import turn_handoffs, turn_at
        dm = self._dm_sids()
        if not dm:
            return
        if getattr(self, "_turns_for", None) is not self.segments:
            self._turns, self._turns_for = turn_handoffs(self.segments, dm, self._party_names()), self.segments
        if not self._turns:
            return
        for x in out:
            if (x["type"] != "roll" or x["dm_attack"] or x["kind"] not in ("roll", "damage") or not x.get("result")
                    or x["check"][0] not in ("attack", "spell_attack", "unknown", "damage") or (x["key"], "who") in self.overrides):
                continue
            who, line = turn_at(self._turns, float(x["start"]))
            me = x.get("character") or ""
            if who and me and who.casefold() != me.casefold():
                x["flags"].append(f"{who}'s turn ({self.fmt_time(float(line['start']))[:8]}: “{str(line.get('text') or '').strip()[:60]}”) "
                                  f"but Who is {me}: check Who (a reaction or someone else's roll is fine)")

    def _bonus_flags(self, out):
        """v2.62: a die and bonus said ("17 plus 5") that do not fit the sheet of the character in Who but fit exactly one
        other character's sheet for this kind of roll: a ⚑ to check Who. Never changes Who."""
        try:
            party = [c for c in (self.ctx.people() or []) if c]
            sheets = {c: self.ctx.sheet_for(c)[0] for c in party}
        except Exception:
            return
        for x in out:
            r = x.get("result") or {}
            if (x["type"] != "roll" or x["dm_attack"] or x["kind"] != "roll" or r.get("bonus") is None or r.get("die") is None
                    or (x["key"], "who") in self.overrides or not x.get("character") or not sheets.get(x["character"])):
                continue
            e = dict(x["event"], check=x["check"])
            fits = lambda c: r["bonus"] in (self._sheet_info(sheets.get(c), e, r, "") or {}).get("options", {})
            if fits(x["character"]):
                continue
            others = [c for c in party if c != x["character"] and sheets.get(c) and fits(c)]
            if len(others) == 1:
                x["flags"].append(f"{'+' if r['bonus'] >= 0 else ''}{r['bonus']} fits {others[0]}'s sheet for "
                                  f"{check_label(x['check'])}, not {x['character']}'s: check Who")

    def _point_flags(self, out):
        """v2.83: an AI's point (or your own) tells of this roll as another character's: a ⚑ to check Who. Never changes Who."""
        from .possible_rolls import who_in_points
        points = self.ctx.points() if callable(getattr(self.ctx, "points", None)) else ()
        if not points:
            return
        party = [c for c in (self.ctx.people() or []) if c]
        for x in out:
            r = x.get("result") or {}
            if x["type"] != "roll" or x["dm_attack"] or x["kind"] not in ("roll", "damage") or not r or (x["key"], "who") in self.overrides:
                continue
            me = x.get("character") or ""
            who, text = who_in_points(points, float(x["start"]), (r.get("total"), r.get("nat"), r.get("die")), me, party)
            if who:
                x["flags"].append(f"What happened gives this roll to {who}: “{text[:110]}”, " + (f"but Who is {me}: check Who" if me else "and Who is not set"))

    # ---- v2.62: lines that overlap and repeat each other (transcript integrity) ----------------------------------
    def _which_repeats(self, a, b):
        """Of two overlapping lines with the same words, the one that repeats the other: not the Reviewed one, then not
        the one with a known speaker (a "Speaker 10" duplicate), then the longer (an old merged line), then the later."""
        ra, rb = bool(a.get("speaker_confirmed")), bool(b.get("speaker_confirmed"))
        if ra != rb:
            return b if ra else a
        def known(s):
            name = str(self.ctx.who(s.get("speaker_id", "")) or "") if s.get("speaker_id") else ""
            return bool(name) and not re.match(r"(?i)speaker[ _]?\d", name)
        if known(a) != known(b):
            return b if known(a) else a
        da, db = float(a["end"]) - float(a["start"]), float(b["end"]) - float(b["start"])
        if abs(da - db) > 0.5:
            return a if da > db else b
        return b

    def _duplicate_lines(self):
        """{edit id of a line that repeats an overlapping line: [the lines it repeats]} (cached per transcript load)."""
        if getattr(self, "_dup_for", None) is self.segments:
            return self._dup_lines
        from .run_import import overlapping_repeats
        dup = {}
        try:
            for i, j in overlapping_repeats(self.segments):
                a, b = self.segments[i], self.segments[j]
                drop = self._which_repeats(a, b)
                dup.setdefault(drop.get("_edit_id"), []).append(b if drop is a else a)
        except Exception:
            dup = {}
        self._dup_lines, self._dup_for = dup, self.segments
        return dup

    def _count_duplicate_lines_once(self, out):
        """v2.62: a number on a line that repeats an overlapping line (the same words twice in the transcript) is folded
        under the row of the line it repeats and not counted. Flag-and-fold only: the transcript is not changed."""
        dup = self._duplicate_lines()
        if not dup:
            return
        from .roll_finder import number as _num
        for x in out:
            if x["type"] != "roll" or not x.get("result") or x["edit_id"] not in dup:
                continue
            tot = x["result"].get("total") if x["result"].get("total") is not None else x["result"].get("nat")
            if tot is None:
                continue
            partners = dup[x["edit_id"]]
            said = [p for p in partners if tot in {_num(w) for w in re.findall(r"[a-z0-9]+", str(p.get("text") or "").lower())}]
            if not said and len(partners) >= 3:
                said = partners[:1]   # an old merged line repeating three or more lines: none of its numbers are counted
            if not said:
                continue
            ids = {p.get("_edit_id") for p in said}
            twin = next((y for y in out if y is not x and y["type"] == "roll" and y["edit_id"] in ids and y.get("result")
                         and (y["result"].get("total") if y["result"].get("total") is not None else y["result"].get("nat")) == tot), None)
            x["repeat"] = True
            if twin is not None:
                x["fold_under"] = twin["key"]
            x["odd"] = "; ".join(p for p in (f"the same words as the overlapping line at {self.fmt_time(float(said[0]['start']))[:8]}: "
                                             "counted once (editor: Show → Possible duplicates)", x["odd"]) if p)

    # ---- v2.57: one folder per check -------------------------------------------------------------------------
    def _dm_sids(self):
        try:
            sids = [sid for sid, _l in (self.ctx.speakers() if hasattr(self.ctx, "speakers") else [])]
            if not sids:   # v2.61: no speaker list: the speakers of the lines
                sids = sorted({s.get("speaker_id", "") for s in getattr(self, "segments", []) if s.get("speaker_id")})
            return {sid for sid in sids if self.ctx.role(sid) == "DM"}
        except Exception:
            return set()

    def _sids_of(self, x):
        """The speaker ids of whoever made this roll (for the line saying what it was for)."""
        sids = {x.get("sid") or "", (x.get("result") or {}).get("speaker") or ""}
        name = str(x.get("character") or "").casefold()
        try:
            for sid, _l in (self.ctx.speakers() if hasattr(self.ctx, "speakers") else []):
                if name and str(self.ctx.lookup(sid)[0] or "").casefold() == name:
                    sids.add(sid)
        except Exception:
            pass
        dm = self._dm_sids()
        return {s for s in sids if s and s not in dm}

    def _line_row(self, key, role, scene, start, end, edit_id, who, text, e, note="", read=""):
        return {"type": "line", "role": role, "scene": scene, "key": key, "key0": key, "start": float(start), "end": float(end),
                "edit_id": edit_id, "who": who, "text": text, "event": e, "kind": role, "check": e["check"], "check_set": False,
                "odd": note, "flags": [], "outcome": "", "manual": False, "auto": "", "result": None, "summary": None,
                "info": {"label": ""}, "dm_attack": False, "side": "", "character": "", "player": "", "sid": "",
                "read": read, "info_only": True, "checked": bool(self.overrides.get((key, "checked")))}

    def _scenes(self, out):
        """v2.57: a skill check, ability check or save becomes one folder: what it was for (the roller's line just before
        it was asked for; you can choose another line), who asked, the roll (re-rolls under it), the other side (the DM's
        rolls in a contest, or a Perception / Insight asked of someone else just before or after it) and what came of it
        (the DM's next words). Only the roll counts in the stats; the other side's rows are kept apart ("against")."""
        dm = self._dm_sids()
        groups = {}
        for x in out:
            if x["type"] == "roll" and not x["dm_attack"] and not x.get("replaced_by"):
                groups.setdefault(x["key0"], []).append(x)
        mains = []
        for k0, rows in groups.items():
            e = rows[0]["event"]
            if rows[0]["check"][0] == "initiative":
                continue   # v2.128: one folder for the whole table (_initiative_folders)
            added = (bool(e.get("added_key")) and e["check"][0] not in ("attack", "spell_attack", "dm_attack", "damage")
                     and not any(x["kind"] == "damage" for x in rows))   # v2.63: a roll you added (loot, healing…) is a folder too
            if e["check"][0] not in ("skill", "check", "save") and not added:
                continue
            rolls = [x for x in rows if (x["kind"] == "roll" and (x["result"] or {}).get("kind") == "d20" or added and x["result"])
                     and not x.get("repeat") and not x.get("reroll") and x["outcome"] not in ("ignore", "none", "reroll")]
            if rolls or e.get("against") or added:
                mains.append((e["check"][1] not in AGAINST_SKILLS, e["start"], k0, rows, rolls))
        mains.sort(key=lambda m: (m[0], m[1]))
        used, extra, asked_all = set(), [], set()
        for _later, _st, k0, rows, rolls in mains:
            if k0 in used:
                continue
            used.add(k0)
            e = rows[0]["event"]
            main = rolls[-1] if rolls else rows[0]
            hk = f"scene|{k0}"
            members = list(rows)
            # the other side asked of someone else near it ("Perception." … "Do you need an insight?")
            against_rows, opp_name = [], e.get("versus") or e.get("opposed") or ""
            for k1, rows1 in groups.items():
                e1 = rows1[0]["event"]
                if (k1 in used or e1["check"][0] != "skill" or e1["check"][1] not in AGAINST_SKILLS.get(e["check"][1], ())
                        or not (e["start"] - 30 <= e1["start"] <= e["end"] + 30)):
                    continue
                if any(y["result"] and (y.get("character") or y.get("player")) == (main.get("character") or main.get("player"))
                       for y in rows1):
                    continue   # the roller's own numbers: a roll of its own
                used.add(k1)
                opp_name = opp_name or e1["check"][1]
                chose = chose_to_fail(self.segments, e1["start"] - 15, e1["end"] + 15)
                for y in rows1:
                    y["against_of"] = True
                    if not y.get("manual"):
                        y["outcome"] = y["auto"] = ""   # its Pass / fail is the roll's, not a guess of its own
                    note = f"the other side of the {check_label(e['check'])}"
                    if not y["result"] and chose is not None:
                        note = f"no roll: chose not to resist (“{str(chose.get('text') or '').strip()[:80]}”); " + note
                    y["odd"] = "; ".join(p for p in (note, y["odd"]) if p)
                against_rows += rows1
            # the DM's rolls for the other side
            for n, a in enumerate(e.get("against") or []):
                val = a["total"] if a.get("total") is not None else a.get("nat")
                read = (f"natural {a['nat']}" if a.get("nat") and a.get("total") is None else str(val)) + (
                    f" (the {a['dropped']} not used)" if a.get("dropped") is not None else "")
                row = self._line_row(f"against|{k0}|{n}", "against", hk, a["start"], a["end"], a.get("edit_id"),
                                     self.ctx.who(a.get("speaker", "")) if a.get("speaker") else "DM", a["text"], e,
                                     note=f"{e.get('opposed') or 'the other side'}" + (f", {a['label']}" if a.get("label") else ""),
                                     read=read)
                # v2.61: each of the DM's rolls has its own Adv / Dis and the creature that rolled it (Target / by)
                row.update(against_row=True, adv=a.get("adv") or "", adv_set=bool(a.get("adv_set")),
                           vs=self.overrides.get((f"against|{k0}|{n}", "target"), ""))
                extra.append(row)
            theirs = [(y.get("result") or {}).get("total") for y in against_rows]
            won, words = roll_hints.contest_winner((main.get("result") or {}).get("total"), theirs)
            if won and not main.get("manual") and not main.get("auto") and main["kind"] == "roll":   # v2.84 (N49)
                main["outcome"] = main["auto"] = won
                main["evidence"] = words
            if roll_hints.everyone_asked(e["ask_text"]) and e.get("asked_by") in dm and e.get("edit_id") not in asked_all:
                asked_all.add(e.get("edit_id"))   # v2.84 (N47): a row for each player present with no answer heard
                heard = [y.get("character") for y in out if y["type"] == "roll" and not y["dm_attack"] and y.get("result")
                         and 0 <= y["start"] - e["start"] <= 90 and y["check"][0] in (e["check"][0], "unknown")]
                nameless = len([h for h in heard if not h])
                hint = f"; {nameless} number(s) by a speaker without a name can be theirs" if nameless else ""
                for n, name in enumerate(roll_hints.not_heard(self._present(e["start"]), heard)):
                    extra.append(self._line_row(f"missing|{k0}|{name}", "missing", hk, max([e["end"]] + [y["end"] for y in rows]) + 0.01 * n, e["end"],
                                                e.get("edit_id"), name, f"{name}: no number heard", e,
                                                note="everyone was asked: listen, and use Add roll here… if it was said" + hint))
            # what it was for
            chosen = self.overrides.get((k0, "intent"))
            first_t = min([e["start"]] + [y["event"]["start"] for y in against_rows])
            if chosen == "-":
                seg = None
            elif chosen:
                seg = next((s for s in self.segments if s.get("_edit_id") == chosen), None)
            else:
                seg = intent_line(self.segments, self._sids_of(main), first_t)
            if seg is not None:
                extra.append(self._line_row(f"intent|{k0}", "intent", hk, seg["start"], seg["end"], seg.get("_edit_id"),
                                            self.ctx.who(seg.get("speaker_id", "")), str(seg.get("text") or "").strip(), e,
                                            note="chosen by you" if chosen else "guessed: right-click a line below → "
                                                                                 "This line is what the roll is for"))
            # who asked
            if not e.get("unasked") and e.get("asked_by"):
                extra.append(self._line_row(f"ask|{k0}", "ask", hk, e["start"], e["start"] + 1, e.get("edit_id"),
                                            self.ctx.who(e["asked_by"]), e["ask_text"], e))
            # what came of it
            last = max([y["end"] for y in members] + [a["end"] for a in e.get("against") or []]
                       + [y["start"] for y in against_rows] + [e["start"]])
            outcome, lines = result_lines(self.segments, dm, last)
            rid = e.get("result_eid") or self.overrides.get((k0, "result_line"))   # v2.63 / v2.63.1: the line you chose
            if rid:
                lines = [s for s in self.segments if s.get("_edit_id") == rid][:1]
                outcome = ""
            if lines:
                extra.append(self._line_row(f"result|{k0}", "result", hk, lines[0]["start"], lines[-1]["end"], lines[0].get("_edit_id"),
                                            self.ctx.who(lines[0].get("speaker_id", "")), " ".join(str(s.get("text") or "").strip() for s in lines),
                                            e, read={"pass": "worked", "fail": "did not work"}.get(outcome, "")))
                if outcome and not main.get("manual") and not main.get("auto") and main["kind"] == "roll":
                    main["outcome"] = main["auto"] = outcome
                    main["evidence"] = " ".join(str(s.get("text") or "").strip() for s in lines)
            for y in members + against_rows:
                y["scene"] = hk
            kids = members + against_rows + [r for r in extra if r.get("scene") == hk]
            r = main.get("result") or {}
            label = check_label(e["check"]) + (f" against {opp_name}" if opp_name else "")
            head = self._line_row(hk, "check", hk, min(y["start"] for y in kids), max(y["end"] for y in kids), main["edit_id"],
                                  main.get("character") or main.get("player") or "", label, e,
                                  note=main["odd"] if main.get("odd") and not main["odd"].startswith("added by you") else "",
                                  read=read_as(r) if r else "")
            # v2.59: both sides in Read as. v2.60: on two lines, "1d20 12 + 4 = 16" then "v 9 & 15 (dis)"
            sides = [_side(a) for a in e.get("against") or []] + [_side(y["result"]) for y in against_rows if y.get("result")]
            sides = [x for x in sides if x]
            if sides and r:   # v2.61: their numbers under the roll, centred (each one's Adv / Dis is on its own row)
                head["read"] = f"1d20 {_side(r) or read_as(r)}\n" + " & ".join(sides)
                head["centre_read"] = True
            head.update(main_key=main["key"], outcome_text={"pass": "Pass", "fail": "Fail", "none": "No roll",
                                                             "ignore": "Ignored"}.get(main.get("outcome"), "?"),
                        guessed=bool(main.get("outcome") and not main.get("manual")))
            extra.append(head)
        return extra

    # ---- v2.61: one folder per attack -------------------------------------------------------------------------
    def _attack_scenes(self, out):
        """v2.61: every attack (a player's attack or spell attack, the DM's attack) is one folder, as a check is: what it
        was for, the line naming the target, the attack roll, its damage (also damage said as a roll of its own), the
        damage taken from the DM's attack, and what the DM said came of it. Only the rolls count in the stats; the
        folder row shows the roll and the damage together, with the damage explained from the sheet."""
        from .context_clues import attack_result_lines, explain_damage, target_from_context
        dm = self._dm_sids()
        links = getattr(self, "links", {})
        events = {}
        for x in out:
            if x["type"] == "roll" and not x.get("scene"):
                events.setdefault(x["event"]["start"], []).append(x)
        linked, linked_starts = {}, set()
        for st, rows in events.items():
            atk = links.get(st)
            if atk is not None and atk["start"] != st and atk["start"] in events:
                linked.setdefault(atk["start"], []).extend(rows)
                linked_starts.add(st)
        taken = [x for x in out if x["type"] == "taken" and not x.get("scene")]
        used_taken, extra = set(), []
        for st in sorted(events):
            if st in linked_starts:
                continue
            rows = events[st]
            e = rows[0]["event"]
            kind = e["check"][0]
            d20 = [x for x in rows if x["kind"] == "roll" and not x.get("repeat") and not x.get("reroll")
                   and x["outcome"] not in ("ignore", "none", "reroll")]
            dmg_rows = [x for x in rows if x["kind"] == "damage"] + linked.get(st, [])
            if kind not in ("attack", "spell_attack", "dm_attack") and not (kind == "unknown" and d20 and dmg_rows):
                continue
            if kind != "dm_attack" and d20:   # a player's attack: the roller's own numbers (not someone else's said in it)
                who0 = ((d20[0].get("result") or {}).get("speaker"), d20[0].get("character") or d20[0].get("player"))
                d20 = [x for x in d20 if ((x.get("result") or {}).get("speaker"), x.get("character") or x.get("player")) == who0] or d20
            main = (next((x for x in d20 if x.get("manual")), None) or next((x for x in reversed(d20) if x["result"]), None)
                    or (d20[-1] if d20 else rows[0]))
            k0 = rows[0]["key0"]
            hk = f"scene|{k0}"
            members = list(rows) + linked.get(st, [])
            dm_attack = kind == "dm_attack"
            if dm_attack:   # damage taken just after the DM's attack, on that character (or said as "you")
                person = main.get("character") or main.get("player") or ""
                end = max([y["end"] for y in rows] + [e["end"]])
                for t in taken:
                    if t["key"] not in used_taken and e["start"] <= t["start"] <= end + 30 and (not t["target"] or t["target"] == person):
                        used_taken.add(t["key"]); members.append(t)
            nums = [y for y in members if y["type"] == "roll" and y.get("result")]
            first_t = min([y["start"] for y in nums] or [e["start"]])
            # what it was for
            chosen = self.overrides.get((k0, "intent"))
            seg = None
            if chosen and chosen != "-":
                seg = next((s for s in self.segments if s.get("_edit_id") == chosen), None)
            elif not chosen:
                if dm_attack:
                    if e.get("edit_id") and e["edit_id"] not in {(y.get("result") or {}).get("edit_id") for y in members}:
                        seg = next((s for s in self.segments if s.get("_edit_id") == e["edit_id"]), None)
                else:
                    seg = intent_line(self.segments, self._sids_of(main), first_t)
            if seg is not None:
                extra.append(self._line_row(f"intent|{k0}", "intent", hk, seg["start"], seg["end"], seg.get("_edit_id"),
                                            self.ctx.who(seg.get("speaker_id", "")), str(seg.get("text") or "").strip(), e,
                                            note="chosen by you" if chosen else "guessed: right-click a line below → "
                                                                                 "This line is what the roll is for"))
            if not dm_attack and not e.get("unasked") and e.get("asked_by") in dm:
                extra.append(self._line_row(f"ask|{k0}", "ask", hk, e["start"], e["start"] + 1, e.get("edit_id"),
                                            self.ctx.who(e["asked_by"]), e["ask_text"], e))
            # the target named before the number (v2.61: Target guessed from context)
            vs = main.get("vs") or ""
            guess = main.get("vs_suggest") or ""
            if not vs and not guess and dm:
                name, tseg = target_from_context(self.segments, first_t, getattr(self, "_enemy_names", {}),
                                                 () if dm_attack else self._sids_of(main), dm)
                if name:
                    guess = name
                    for y in members:
                        if y.get("side") in ("player", "dm") and not y.get("vs") and not y.get("vs_suggest"):
                            y["vs_suggest"] = name
                    if tseg is not None and tseg is not seg:
                        extra.append(self._line_row(f"target|{k0}", "target", hk, tseg["start"], tseg["end"], tseg.get("_edit_id"),
                                                    self.ctx.who(tseg.get("speaker_id", "")), str(tseg.get("text") or "").strip(), e,
                                                    note=f"{'attacker' if dm_attack else 'target'} guessed from this line: "
                                                         "pick it in Target / by to keep it", read=f"{'by' if dm_attack else '→'} {name}?"))
            # what came of it
            last = max([y["end"] for y in members] + [e["end"]])
            nxt = min([s1 for s1 in events if s1 > st and s1 not in linked_starts] + [last + 20.0])
            word, lines = attack_result_lines(self.segments, dm, last, window=max(0.0, min(20.0, nxt - last - 0.5)))
            rid = e.get("result_eid") or self.overrides.get((k0, "result_line"))   # v2.63 / v2.63.1: the line you chose
            if rid:
                lines = [s for s in self.segments if s.get("_edit_id") == rid][:1]
                word = ""
            tid = e.get("target_eid") or self.overrides.get((k0, "target_line"))
            tl = next((s for s in self.segments if tid and s.get("_edit_id") == tid), None)
            if tl is not None:
                extra[:] = [r for r in extra if r["key"] != f"target|{k0}"]   # the guessed line gives way to yours
                extra.append(self._line_row(f"target|{k0}", "target", hk, tl["start"], tl["end"], tl.get("_edit_id"),
                                            self.ctx.who(tl.get("speaker_id", "")), str(tl.get("text") or "").strip(), e,
                                            note="the line naming the target (chosen by you)", read=f"→ {vs}" if vs else ""))
            if lines:
                extra.append(self._line_row(f"result|{k0}", "result", hk, lines[0]["start"], lines[-1]["end"], lines[0].get("_edit_id"),
                                            self.ctx.who(lines[0].get("speaker_id", "")),
                                            " ".join(str(z.get("text") or "").strip() for z in lines), e,
                                            read={"down": "down / killed?", "hit": "hit", "miss": "missed"}.get(word, "")))
                # v2.126: killed, by the words of that line ("describe how you finish the troll"): a guess on its damage, as the finder makes for nearer lines
                hurt = [y for y in members if y["type"] == "roll" and y["kind"] == "damage" and y.get("side") == "player" and y.get("outcome") != "ignore"]
                if hurt and main.get("outcome") != "fail" and not any(y.get("effect") or y.get("effect_suggest") for y in members) and combat_effect(" ".join(str(z.get("text") or "") for z in lines), "player"):
                    hurt[-1]["effect_suggest"] = "killed"
            # v2.126: the line that sets off another attack: the one you chose, else matching damage dice of an attack that can do that (follow_on)
            leap, note = (None, "") if dm_attack else self._leap_of(e, main, k0, hk, members, first_t, last)
            if leap is not None:
                extra.append(self._line_row(f"leap|{k0}", "leap", hk, leap["start"], leap["end"], leap.get("_edit_id"), self.ctx.who(leap.get("speaker_id", "")), str(leap.get("text") or "").strip(), e, note=note))
            for y in members:
                y["scene"] = hk
            members.sort(key=lambda y: y["start"])
            # the damage, explained (v2.61: Damage dice explained)
            counted = [y for y in members if y["type"] == "roll" and y["kind"] == "damage" and y["outcome"] != "ignore"
                       and damage_total(y["result"]) is not None]
            dmg_text, sheet_text = "", ""
            if counted:
                dmg_text = f"damage {damage_total(counted[-1]['result'])}"
            elif dm_attack and any(y["type"] == "taken" for y in members):
                dmg_text = "damage taken " + str([y for y in members if y["type"] == "taken"][-1]["taken"]["amount"])
            dres = [y["result"] for y in members if y["type"] == "roll" and y["kind"] == "damage" and y.get("result")
                    and y["outcome"] != "ignore"]
            if dres and not dm_attack:
                info = dict(next((y["info"] for y in members if y["type"] == "roll" and y["kind"] == "damage" and y.get("info")), {}))
                chosen = (main.get("used") or "").casefold()
                if chosen:   # v2.65: only the weapon you chose in Used is listed
                    info["used_weapons"] = [w["name"] for w in info.get("damage") or [] if w.get("name") and w["name"].casefold() in chosen]
                sheet_text, dflags = explain_damage(dres, info, (main.get("used") or "") + " " + (e.get("wide_context") or e.get("context") or ""))
                if dflags and counted:
                    counted[-1]["flags"].extend(dflags)
            kids = members + [r for r in extra if r.get("scene") == hk]
            r = main.get("result") or {}
            label = check_label(e["check"]) + ((f" by {vs or guess + '?'}" if dm_attack else f" → {vs or guess + '?'}") if (vs or guess) else "")
            first_line = "no number said" if main["kind"] == "damage" else (f"1d20 {_side(r)}" if r.get("kind") == "d20" and _side(r) else (read_as(r) if r else "no number said"))
            head = self._line_row(hk, "check", hk, min(y["start"] for y in kids), max(y["end"] for y in kids), main["edit_id"],
                                  main.get("character") or main.get("player") or "", label, e,
                                  note=main["odd"] if main.get("odd") and not main["odd"].startswith("added by you") else "",
                                  read="\n".join(p for p in (first_line, dmg_text) if p))
            names = ({"pass": "Hit", "fail": "Miss"} if dm_attack else {"pass": "Pass", "fail": "Fail"})
            head.update(main_key=main["key"], attack=True, sheet_text=sheet_text, folder_vs=vs, folder_vs_suggest=guess,
                        member_keys=[y["key"] for y in members if y.get("side")],
                        outcome_text={**names, "none": "No roll", "ignore": "Ignored"}.get(main.get("outcome"), "?"),
                        guessed=bool(main.get("outcome") and not main.get("manual")))
            extra.append(head)
        return extra

    def _set_folder_target(self, head, text):
        """v2.61: Target / by typed on an attack's folder row: kept on every row of the attack that has none of its own
        (or had the folder's old one), then the rows are worked out again."""
        text = (text or "").strip()
        if text == (head.get("folder_vs") or ""):
            return
        by_key = {x["key"]: x for x in self.all_rows}
        with self._one_step("Target / by of an attack"), self._together():
            for k in head.get("member_keys") or []:
                y = by_key.get(k)
                if y is None or (y.get("vs") and y["vs"] != head.get("folder_vs")):
                    continue
                if y["type"] == "taken" or y["key"] == y.get("key0") or not y.get("vs"):
                    self._set_choice(k, "target", text)
        self._rebuild()

    def _ac_from_table(self, out):
        """v2.55: an enemy's AC learned from the hits and misses on it (Target / by you set): a player's attack on it
        with no Pass / fail yet gets a guess from that AC (in italics, like the other guesses), and a hit lower than a
        miss on the same enemy is flagged."""
        attacks = [x for x in out if x["type"] == "roll" and not x["dm_attack"] and x["kind"] == "roll"
                   and x["check"][0] in ("attack", "spell_attack") and not x.get("repeat")]
        bounds = creature_ac_bounds(attacks)
        for x in attacks:
            total = (x.get("result") or {}).get("total")
            if x.get("outcome") or x.get("manual") or not x.get("vs") or total is None:
                continue
            guess, why = ac_guess(bounds, x["vs"], total)
            if guess:
                x["outcome"], x["auto"], x["evidence"] = guess, guess, why
        by_start = {}
        for x in attacks:
            by_start.setdefault(round(float(x["start"]), 1), x)
        for e in bounds.values():
            for ht, hs, mt, ms in e["clash"]:
                later = by_start.get(round(max(hs, ms), 1))
                if later is not None:
                    later["flags"].append(f"{ht} hit {e['name']} but {mt} missed it ({self.fmt_time(hs)[:8]} and "
                                          f"{self.fmt_time(ms)[:8]}): one Pass / fail is wrong, or its AC changed "
                                          "(cover, Shield, a spell)")

    def _sheet_info(self, summary, e, r, used="", crit=None, wide_extra=""):
        """What the sheet says for one result. used: the weapon or spell you chose (then only that name is looked for);
        crit / wide_extra: from the attack a damage roll belongs to (v2.44)."""
        context, wide = e.get("context", ""), (wide_extra + " " + e.get("wide_context", "")).strip()
        if crit is None:
            crit = critical_said(context, r)
        if used:
            context = wide = used
        return sheet(summary, e["check"], context, r, wide=wide, spells=self.spells, crit=crit)

    def _link_and_flag(self, out):
        """v2.44: damage said as its own roll takes the spell and critical hit of the same character's attack just
        before it; and the flags for you to check (never acted on by themselves)."""
        self.links = link_damage(out)
        by_start = {ev["start"]: ev for ev in getattr(self, "events", [])}
        for x in out:   # v2.63: damage you added and linked to an earlier attack (Booming Blade going off later)
            lt = x["type"] == "roll" and x["event"].get("link_to")
            if lt:
                atk = by_start.get(lt) or next((ev for st0, ev in by_start.items() if abs(st0 - lt) < 0.05), None)
                if atk is not None:
                    self.links[x["event"]["start"]] = atk
        try:   # v2.80: level-ups said this session (milestone), for the sheet note below
            from .dnd_track import level_ups
            segs = getattr(self, "segments", []) or []
            dm_ids = {s.get("speaker_id") for s in segs if s.get("speaker_id") and self.ctx.role(s["speaker_id"]) == "DM"}
            ups = [(t, v) for t, v, _x in level_ups(segs, dm_ids)] if dm_ids else []
        except Exception:
            ups = []
        for x in out:
            if x["type"] != "roll":
                continue
            e = x["event"]
            atk = self.links.get(e["start"])
            if atk is not None and x["kind"] == "damage" and x["result"]:
                crit = any(r.get("nat") == 20 for r in atk["results"]) or critical_said(atk.get("context", ""))
                x["info"] = self._sheet_info(x["summary"], dict(e, check=x["check"]), x["result"], x["used"], crit=crit or None,
                                             wide_extra=atk.get("wide_context", ""))
                odd = assess(x["result"], x["info"])
                x["odd"] = "; ".join(p for p in (odd, f"part of the attack at {self.fmt_time(atk['start'])[:8]}") if p)
            heard = misheard_words(" ".join(str(t or "") for t in ((x["result"] or {}).get("text"), e.get("ask_text"))))
            res = x["result"] or {}
            if res.get("type") or res.get("no_word"):   # v2.78: "13 lightning", "12 points on the sniper"
                bits = [f"{res['type']} damage" if res.get("type") else "", "said without the word “damage”" if res.get("no_word") else ""]
                x["odd"] = "; ".join(p for p in bits + [x["odd"]] if p)
            up, said = next(((t, v) for t, v in reversed(ups) if t < float(x["start"])), (None, None)) if ups else (None, None)
            from .session_level import level_up_matters   # v2.82: not when the sheet is of the new level already
            if (up is not None and x["key"] == x["key0"] and (x.get("info") or {}).get("options")
                    and level_up_matters((x.get("summary") or {}).get("level"), getattr(self.ctx, "session_level", None), said)):   # v2.80
                x["flags"].append(f"the party levelled up at {self.fmt_time(up)[:8]}: if the sheet is from before, this "
                                  "roll's bonus may be one level out (refresh the sheet on D&D Beyond)")
            if e.get("turn_guess") and x["key"] == x["key0"]:   # v2.79
                x["flags"].append("a number said on its own just after the DM gave this player the turn: taken as an "
                                  "attack (set Asked for if it was something else)")
            if e.get("npc") and x["kind"] == "roll":   # v2.79: a creature's save or check, rolled by the DM
                x["npc"] = e["npc"]
                x["odd"] = "; ".join(p for p in (f"the DM's roll for {'the ' + e['npc'] if e['npc'] != 'it' else 'a creature'}"
                                                 " (not a player's)", x["odd"]) if p)
                if x.get("side") and not x.get("vs") and e["npc"] != "it":
                    x["vs_suggest"] = e["npc"].title()
            if heard:   # v2.78 (#14): flag only; the line's text is never changed
                x["flags"].append("check the words: " + "; ".join(heard) + " (Whisper often mishears these)")
            if e.get("no_lead") and x["key"] == x["key0"]:
                x["flags"].append("nothing about a roll was said in the 30 s before: a gap in the transcript? "
                                  "(Alternatives… in the editor can re-transcribe that stretch)")
            if e.get("ac_answer") and x["key"] == x["key0"]:
                a = e["ac_answer"]
                x["flags"].append(f"{self.ctx.who(a['speaker'])} said “{a['text']}” after the AC question: their AC? "
                                  "(not used: set Pass / fail yourself)")
        for key, (earlier, total) in repeat_flags(out).items():
            x = next(y for y in out if y["key"] == key)
            x["flags"].append(f"this roll also says {total}, already counted at {self.fmt_time(earlier)[:8]}; this row adds "
                              f"{damage_total(x['result'])}: if it is the same damage, choose Ignore this number")
        # v2.46: "A double nat 20, imagine that!" 15 minutes after the double nat 20 is talk about that one
        nats = [x for x in out if x["type"] == "roll" and x["result"] and x["result"].get("nat")]
        for x in nats:
            if not x["event"].get("unasked"):
                continue
            n, two = x["result"]["nat"], (x["result"].get("nat_dice") or 1) > 1
            before = [y for y in nats if y is not x and y["start"] < x["start"] and x["start"] - y["start"] <= 1200
                      and y["result"]["nat"] == n and ((y["result"].get("nat_dice") or 1) > 1) == two]
            if before:
                x["flags"].append(f"said again {self.fmt_time(x['start'] - before[-1]['start'])[3:8]} after the "
                                  f"{'double ' if two else ''}natural {n} at {self.fmt_time(before[-1]['start'])[:8]}: talk about "
                                  "that one? If so, choose Ignore this number")

    def _later_links(self, out):
        """v2.76 (N34): an ask you linked to a number said later ("linked" choice on the ask's row = the number's row
        key): both rows show both times, and the ask is no longer an open ask."""
        by_key = {y["key"]: y for y in out}
        for x in out:
            later = by_key.get(self.overrides.get((x["key"], "linked")) or "")
            if later is None or x["type"] != "roll":
                continue
            x["linked_to"], later["asked_at"] = later["key"], x["start"]
            x["odd"] = "; ".join(p for p in (f"number said later, at {self.fmt_time(later['start'])[:8]} (linked by you)", x["odd"]) if p)
            later["odd"] = "; ".join(p for p in (f"asked at {self.fmt_time(x['start'])[:8]} (linked by you)", later["odd"]) if p)

    def _link_later(self, x):
        """v2.76 (N34): link an open ask to a number said later: the number takes the ask's check and goes in the ask's
        folder; three choices you can undo in Your changes… (or with Unlink)."""
        from .notices import notify
        from .roll_finder import later_numbers
        taken = {v for (k, f), v in self.overrides.items() if f == "linked" and v and k != x["key"]}
        cands = later_numbers(getattr(self, "all_rows", []) or [], x, taken)
        if not cands:
            notify("No number was found in the 20 minutes after this ask. If it was said, use Add roll here… on that line.", self)
            return
        text = {s.get("_edit_id"): s.get("text", "") for s in self.segments}
        labels = [f"{self.fmt_time(c['start'])[:8]} (+{self.fmt_time(c['start'] - x['start'])[3:8]}) · {c.get('character') or '?'} · "
                  f"{check_label(c['check'])} · {(c.get('result') or {}).get('total', '?')} · “{str(text.get(c['edit_id'], ''))[:70]}”"
                  for c in cands]
        label, ok = QInputDialog.getItem(self, "Link a number said later",
                                         f"{check_label(x['check'])} asked at {self.fmt_time(x['start'])[:8]}"
                                         f"{' for ' + x['character'] if x.get('character') else ''}. Which number answers it?",
                                         labels, 0, False)
        if not ok or label not in labels:
            return
        y = cands[labels.index(label)]
        self._set_choice(x["key"], "linked", y["key"])
        if x["check"][0] not in ("unknown", "") and y["check"] != x["check"]:
            self._set_choice(y["key"], "check", check_label(x["check"]))
        head = x.get("scene") if x.get("scene") and x.get("scene") != x["key"] else x["key"]
        self._set_choice(y["key"], "group_under", head)
        self._rebuild()
        notify(f"Linked: the {check_label(x['check'])} asked at {self.fmt_time(x['start'])[:8]} is the number at "
               f"{self.fmt_time(y['start'])[:8]}. Right-click the ask → Unlink to undo.", self)

    def _unlink_later(self, x):
        from .notices import notify
        later = self.overrides.get((x["key"], "linked")) or ""
        self._set_choice(x["key"], "linked", "")
        if later:
            self._set_choice(later, "group_under", "")
            if self.overrides.get((later, "check")) == check_label(x["check"]):   # only the check the link set
                self._set_choice(later, "check", "")
        self._rebuild()
        notify("Unlinked: the ask is open again and the later number is as the finder found it.", self)

    def _cancelled(self):
        """{event start: reason} for rolls you marked "No roll" (every row of that roll is left out of the stats)."""
        return {x["event"]["start"]: x.get("reason", "") for x in self.all_rows if x["type"] == "roll" and x["outcome"] == "none"}

    def log_rows(self):
        """The rows as saved in the roll log (plain values only). Damage totals repeated while a roll is talked over
        ("23… 21… 21 damage?") count once: only the last total said for that roll and character is added up, and each hit when
        a second one was announced (roll_finder.damage_counted)."""
        said_damage = {}
        for x in self.all_rows:
            if (x["type"] == "roll" and x["kind"] == "damage" and damage_total(x["result"]) is not None
                    and x["outcome"] != "ignore" and not x.get("repeat")):   # v2.110: a repeat was taken as the last one, and then nothing was counted
                said_damage.setdefault((x["event"]["start"], x["character"] or x["player"]), []).append(x)
        counts = set().union(*(damage_counted(xs, getattr(self, "segments", [])) for xs in said_damage.values())) if said_damage else set()
        cancelled = self._cancelled()
        dm_events, dm_hurt, mine = {}, {}, []   # v2.118: the DM attacks counted (roll_finder.dm_attacks_counted)
        for x in self.all_rows:
            if x["type"] != "roll" or not x["dm_attack"] or x.get("repeat") or x.get("made_dm"):   # v2.62: not a repeated line
                continue
            if x["kind"] == "roll":
                dm_events.setdefault(x["event"]["start"], []).append(x)
                if x["event"].get("added_key"):
                    mine.append(float(x["start"]))
            elif damage_total(x["result"] or {}) is not None:
                dm_hurt.setdefault(x["event"]["start"], []).append((float(x["start"]), damage_total(x["result"])))
        dm_counted = set().union(*(dm_attacks_counted(xs, dm_hurt.get(st, ()), mine) for st, xs in dm_events.items())) if dm_events else set()
        dm_counted |= {x["key"] for x in self.all_rows if x.get("made_dm")}   # v2.121: a row you made the DM's attack is one
        rows = []
        for x in self.all_rows:
            if x["type"] == "line":
                continue   # v2.57: a folder's own lines (what for, asked, against, result) are not rolls
            if x["type"] == "taken":
                rows.append({"kind": "taken", "key": x["key"], "start": x["start"], "amount": x["taken"]["amount"], "target": x["target"],
                             "text": x["taken"]["text"], "vs": x.get("vs", ""), "effect": x.get("effect", ""),
                             "twice": bool(x.get("repeat")), "by_dm": self.ctx.role(x["taken"].get("speaker") or "") == "DM",   # v2.112
                             "checked": bool(x.get("checked"))})   # v2.70: achievements count ticked rows only
                continue
            e, r = x["event"], x["result"]
            if not r and not x["character"] and not x["player"] and not x["dm_attack"] and x["outcome"] != "none":
                continue
            rows.append({"kind": x["kind"], "key": x["key"], "start": x["start"], "check": check_label(x["check"]), "check_kind": x["check"][0],
                         "player": x["player"], "character": x["character"],
                         "role": ("DM" if x.get("npc") else "") or (self.ctx.role(x["sid"]) if x["sid"] else "") or
                                 ("DM" if (x["character"] or x["player"]) in self._dm_names() else ""),
                         "npc": x.get("npc", ""),   # v2.79: the creature the DM rolled for
                         "outcome": x["outcome"] if x["kind"] == "roll" else "", "outcome_source": "you" if x["manual"] else "guessed",
                         "nat": (r or {}).get("nat"), "nat_dice": (r or {}).get("nat_dice") or 1, "total": (r or {}).get("total"), "adv": x.get("adv", ""),
                         "damage": damage_total(r) if r else None, "note": x["odd"], "text": (r or {}).get("text") or e["ask_text"],
                         "shield": bool(e.get("shield")), "context": (e.get("context") or "")[:300],
                         "vs": x.get("vs", ""), "effect": x.get("effect", ""),
                         "effect_suggest": "" if x.get("effect") else x.get("effect_suggest", ""),   # v2.59: counted in the summary title
                         "checked": bool(x.get("checked")), "place": x.get("place"), "order_of": x.get("order_of"), "while_down": bool((r or {}).get("while_down")), "stable": bool(e.get("stable")),   # v2.132
                         # v2.70: the d20 face said ("17 plus 5": 17), for the luck figures
                         "die": ((r or {}).get("die") or (r or {}).get("nat")) if (r or {}).get("kind") == "d20" else None,
                         "die_sheet": _sheet_face(r, x.get("info")),   # v2.72
                         "estimated": bool((r or {}).get("estimated")),   # v2.73: healing not said aloud
                         "used": x.get("used", "") or "",   # v2.77: the weapon or spell (Used), for hit rate by weapon
                         "used_suggest": x.get("used_suggest", "")})   # v2.84: the source of healing, guessed
            if x["kind"] == "damage" and rows[-1]["damage"] is not None and x["key"] not in counts:
                rows[-1]["kind"] = "damage_repeat"   # an earlier figure for the same roll: shown, not added up
            if x.get("repeat") and not x["dm_attack"]:   # v2.55: the same roll is counted on another row
                rows[-1]["kind"] = "damage_repeat" if x["kind"] == "damage" else "roll_repeat"
            if (x.get("reroll") or x["outcome"] == "reroll") and x["kind"] == "roll":   # v2.56: re-rolled dice: only a natural 20 / 1 counts (v2.59: or set by you)
                rows[-1]["kind"] = "reroll"
            if x.get("against_of"):   # v2.57: the other side of a contest (Perception asked of someone): not counted
                rows[-1]["kind"] = "against"
            if x["dm_attack"]:
                rows[-1]["role"] = ""
                rows[-1]["kind"] = ("dm_attack" if x["key"] in dm_counted else "dm_attack_repeat") if x["kind"] == "roll" else "dm_damage"
                rows[-1]["outcome"] = x["outcome"] if x["kind"] == "roll" else ""
            if e["start"] in cancelled:
                rows[-1]["kind"] = "cancelled"
                rows[-1]["reason"] = cancelled[e["start"]]
            if x["outcome"] == "ignore":
                rows[-1]["kind"] = "ignored"   # v2.44: Ignore this number: shown, never counted
        # v2.84: one line read as the DM's damage and as damage taken is one hit (v2.112: and a hit said again); a stretch you marked as a contest or game
        settle_damage(rows, self._dm_names(), {x["key"] for x in self.all_rows if x["type"] != "line" and self._yours(x)})
        from .fight_log import mark_contests
        return mark_contests(rows, self.overrides)

    def _save_log(self):
        self._kept("The rolls of this session", lambda: self.ctx.save_log(self.log_rows()))
        self._save_answers()

    def _kept(self, what, save):
        """v2.150: a save that fails is in the log and said once while this window is open (nobody was told that the figures were old)."""
        try:
            save(); self._not_kept.discard(what)
        except Exception as exc:
            import logging
            logging.getLogger("localsessionkeeper").exception("Roll finder: %s could not be saved", what)
            if what not in self._not_kept:
                self._not_kept.add(what)
                from .notices import notify
                notify(f"⚠ {what} could not be saved ({exc}). Your choices are kept; the summaries show older figures until it works. See the log.", self)

    def _save_answers(self):
        """v2.54: the rows you ticked ✓ Checked, saved as answers (data/roll_answers/checked/<version>.json) for
        measuring the roll finder. The editor writes the file only once something is ticked (and keeps it up to date
        after that, also when every tick is taken off)."""
        save = getattr(self.ctx, "save_answers", None)
        if save is None:
            return
        def work():
            answers = answers_from_checked(getattr(self, "all_rows", []), run_id=str(getattr(self.ctx, "run_id", "") or ""))
            if self._covered():   # v2.64: stretches you marked with no rolls are checked too
                from .coverage import union
                answers["stretches"] = union((answers.get("stretches") or []) + self._covered())
                answers["start"], answers["end"] = answers["stretches"][0][0], answers["stretches"][-1][1]
            save(answers)
        self._kept("The list of the rows you ticked", work)

    # ---- table ----
    def _fill(self, *_):
        from PySide6.QtCore import QStringListModel
        names = list(getattr(self, "_target_names", []))
        low = {n.casefold() for n in names}
        for x in getattr(self, "all_rows", []):   # v2.59: targets set or suggested anywhere in this session too
            for n in (x.get("vs"), x.get("vs_suggest")):
                if n and n.casefold() not in low:
                    low.add(n.casefold()); names.append(n)
        if not hasattr(self, "_target_model"):
            self._target_model = QStringListModel(self)
        if self._target_model.stringList() != [""] + names:   # setting it empties every box that uses it: they are all made again then
            self._target_model.setStringList([""] + names); self._box_of = {}
        want, kind = self.show_filter.currentData(), self.kind.currentData()
        query = self.search.text().strip().casefold() if hasattr(self, "search") else ""
        rows = []
        for x in self.all_rows:
            label = "Damage taken" if x["type"] == "taken" else check_label(x["check"])
            if query:   # v2.65: search (words said, Who, Target / by, kind, note)
                r0 = x.get("result") or {}
                hay = " ".join(str(v or "") for v in (x.get("text"), r0.get("text"), (x.get("event") or {}).get("ask_text"),
                                                      x.get("character"), x.get("player"), x.get("who"), x.get("target"),
                                                      x.get("vs"), x.get("odd"), label, (x.get("taken") or {}).get("text")))
                if query not in hay.casefold():
                    continue
            if x["type"] == "line" and (want != "all" or kind):
                continue   # v2.57: a folder's own lines show only in the full list
            if kind and label != kind:
                continue
            r = x.get("result")
            if want == "noanswer" and not open_ask(x):
                continue
            if want == "numbers" and x["type"] == "roll" and not r:
                continue
            if want == "damage" and not (r and r.get("kind") == "damage"):
                continue
            if want == "taken" and x["type"] != "taken":
                continue
            if want == "odd" and not _mix_up(x):
                continue
            if want == "nat" and not (r and r.get("nat")):
                continue
            if want == "unknown" and not (x["type"] == "roll" and x["kind"] == "roll" and not x["outcome"]):
                continue
            if want == "adv" and not (x["type"] == "roll" and x.get("adv")):
                continue
            if want == "flags" and not x.get("flags"):
                continue
            if want == "only" and x["key"] not in getattr(self, "_only_keys", ()):
                continue   # v2.60: the rows behind a line of the summary's Combat table
            if want == "nolead" and not (x["type"] == "roll" and x["event"].get("no_lead")):
                continue
            if want == "changed" and x["key"] not in getattr(self, "_new_keys", ()):
                continue
            if want == "ignored" and x.get("outcome") != "ignore":
                continue
            if want == "tocheck" and x.get("checked"):
                continue
            rows.append(x)
        # v2.44: attacks with their damage and damage taken under them
        self._parent, self._children = {}, {}
        if self.group.isChecked() and want == "all" and not kind and not query:
            rows, self._parent, self._children = self._grouped(rows)
        prev = self.shown[self.table.currentRow()] if 0 <= self.table.currentRow() < len(getattr(self, "shown", [])) else None
        keep_scroll = self.table.verticalScrollBar().value()   # v2.72: where the list was scrolled to
        playing = self.shown[self._playing_row]["key"] if 0 <= self._playing_row < len(getattr(self, "shown", [])) else None
        self.shown = rows
        if self.for_phone:
            self._fill_people, self._fill_choices, self._built = self._who_names(), [label for label, _c in check_choices() + DM_CHOICES], set(range(len(rows)))
            self._show_progress()
            return
        self._playing_row = next((i for i, x in enumerate(rows) if x["key"] == playing), -1)   # v2.121: Space pauses it still after a choice
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        people = self._who_names()
        cancelled = self._cancelled()
        choices = [label for label, _c in check_choices() + DM_CHOICES]
        before = (getattr(self, "_fill_people", None), getattr(self, "_fill_choices", None))
        self._fill_people, self._fill_choices, self._built = people, choices, set()
        self._box_of = {} if before != (people, choices) else {i: v for i, v in getattr(self, "_box_of", {}).items() if i < len(rows)}
        rmap = self.ctx.row_map() if hasattr(self.ctx, "row_map") else {}   # edit id -> editor row
        for i, x in enumerate(rows):
            flags = x.get("flags") or []
            if x["type"] == "taken":
                t = x["taken"]
                values = [self.fmt_time(x["start"])[:8], "Damage taken", self.ctx.who(t["speaker"]), "", t["text"],
                          f"takes {t['amount']}", "", ""]
            elif x["type"] == "line":   # v2.57
                label = x["text"] if x["role"] == "check" else ROLE_LABELS[x["role"]]
                values = [self.fmt_time(x["start"])[:8], label, "", "", "" if x["role"] == "check" else x["text"],
                          x.get("read", ""), x.get("sheet_text", ""), x["odd"]]
            else:
                e, r = x["event"], x["result"]
                note = x["odd"]
                if e["start"] in cancelled:
                    note = "No roll" + (f": {cancelled[e['start']]}" if cancelled[e["start"]] else "")
                elif x.get("outcome") == "ignore":
                    note = ("Ignored" + (f" ({x['reason']})" if x.get("reason") else "") + ": not counted"
                            + (f"; {note}" if note else ""))
                # v2.60: flags short in the cell (the whole text on hover, or double-click the Note)
                short = [FLAG + _short_flag(f) for f in flags] + (["✓⚑ dealt with"] if x.get("flags_done") else [])
                note = "; ".join([p for p in [note] + short if p])
                asker = "—" if e.get("unasked") else self.ctx.who(e["asked_by"])   # v2.43: nobody asked for it
                values = [self.fmt_time(x["start"])[:8], check_label(x["check"]) + (" ✎" if x["check_set"] else ""), asker, "",
                          (r["text"] if r else e["ask_text"]),
                          # v2.63: the DM's attack number is the total ("That's a 23."), not a die or total to guess
                          (f"1d20 {_side(r)}" if x["dm_attack"] and x["kind"] == "roll" and r.get("kind") == "d20" and _side(r)
                           else read_as(r)) if r else "no number said",
                          x["info"].get("label") or ("" if not r else "—"), note]
            values[C_TIME] = self._time_text(x, values[C_TIME]) + self._added_mark(x)
            line = rmap.get(x["edit_id"], -1)
            values += ["", "", "", "", str(line + 1) if line is not None and line >= 0 else "", "", "", ""]   # Adv, Pass/fail, Listen, Used, Line, Target / by, Result, ✓
            for c, v in enumerate(values):
                if c == C_DONE:   # v2.54
                    done = QTableWidgetItem("")
                    done.setFlags((done.flags() | Qt.ItemIsUserCheckable) & ~Qt.ItemIsEditable)
                    done.setCheckState(Qt.Checked if x.get("checked") else Qt.Unchecked)
                    done.setToolTip(DONE_TIP)
                    self.table.setItem(i, c, done)
                    continue
                if c in (C_ADV, C_OUT, C_PLAY, C_USED, C_TARGET, C_EFFECT):
                    self.table.setItem(i, c, QTableWidgetItem(""))
                    continue
                item = QTableWidgetItem(str(v))
                if c == C_NOTE and (x["odd"] or flags):
                    color = Qt.red if _mix_up(x) else (Qt.darkYellow if x["odd"] else QColor("#3d8bfd"))
                    item.setForeground(color)
                if c == C_NOTE and (flags or x.get("flags_done")):
                    item.setToolTip(self._note_text(x))
                if c == C_SHEET and x.get("sheet_note"):
                    item.setToolTip(x["sheet_note"])
                if c == C_TIME and "✚" in str(v):
                    item.setToolTip("✚ A roll you added yourself (right-click: Edit roll…).")
                if c == C_TIME and x["key"] in getattr(self, "_new_keys", ()):   # v2.60: new or changed at Look again
                    item.setBackground(QColor("#fff3b0")); item.setForeground(QColor("#000000"))
                    was = self._was.get(x["key"])
                    item.setToolTip(("Read differently now. It was: " + was if was else "New") + " since the last search (until the window is closed).")
                if c == C_LINE:
                    item.setToolTip("This line's number in the editor (it follows added and split lines). Double-click a row to go there.")
                if x["type"] == "roll" and not x["result"] and c in (C_SAID, C_READ):
                    item.setForeground(Qt.gray)
                if x.get("outcome") == "ignore" and c in (C_SAID, C_READ):
                    f = item.font(); f.setStrikeOut(True); item.setFont(f)
                if x["type"] == "line" and x["role"] == "check" and c == C_CHECK:
                    f = item.font(); f.setBold(True); item.setFont(f)
                if x["type"] == "line" and x["role"] in ("intent", "result") and c == C_SAID:
                    f = item.font(); f.setItalic(True); item.setFont(f)
                if c == C_READ and x.get("centre_read"):   # v2.61: a contest: their numbers centred under the roll
                    item.setTextAlignment(Qt.AlignCenter)
                if c == C_TIME and x["key"] in self._children:   # v2.46: an attack with rows under it stands out
                    f = item.font(); f.setBold(True); item.setFont(f)
                    item.setToolTip("Click the time to open or close the rows under this attack (its damage and damage taken).")
                self.table.setItem(i, c, item)
            if self._hidden(x["key"]):
                for c in WIDGET_COLS:   # v2.59: made when the row is opened (_apply_groups)
                    if self.table.cellWidget(i, c) is not None:
                        self.table.removeCellWidget(i, c)
                self._box_of.pop(i, None)
                continue
            if x["type"] != "line" and self._box_of.get(i) == self._boxes_show(x) and self.table.cellWidget(i, C_WHO) is not None:
                self._built.add(i)   # v2.148.5: its boxes show this already (making all of them again took 4 of the 5 seconds)
                if x["type"] == "roll":
                    self.table.item(i, C_CHECK).setText("")
                continue
            self._row_widgets(i, x)
        self._fit_columns()
        # v2.43: stay on the row you were working on (or the nearest one in time) when the filter changes,
        # and fill the lines panel once (it was filled twice, once by the selection signal and once here)
        target, same = 0, None
        if prev is not None and rows:
            same = next((i for i, x in enumerate(rows) if x["key"] == prev["key"]), None)
            target = same if same is not None else min(range(len(rows)), key=lambda i: abs(rows[i]["start"] - prev["start"]))
            p = self._parent.get(rows[target]["key"])   # v2.44: open the group the row is in (v2.78: and the one above it)
            while p and p not in self._expanded:
                self._expanded.add(p); p = self._parent.get(p)
        self._apply_groups()
        if rows:
            self.table.setCurrentCell(target, C_TIME)
        self.table.blockSignals(False)
        self._fit_rows()
        if rows:
            # v2.72: the same row is still there (a tick, a choice): the list stays where it was scrolled instead of
            # jumping that row to the middle. Only a row found again elsewhere (a filter change) is centred.
            if same is not None:
                self.table.verticalScrollBar().setValue(keep_scroll)
                self.table.scrollToItem(self.table.item(target, C_TIME), QAbstractItemView.EnsureVisible)
            else:
                self.table.scrollToItem(self.table.item(target, C_TIME), QAbstractItemView.PositionAtCenter)
            self._show_context(target)
        else:
            self._show_context(-1)
        self._show_progress()
        self._show_status()

    def _show_status(self):
        """The line of counts at the bottom, and the note about the character sheets."""
        rolls = self._counted_rolls()
        n_odd = sum(1 for x in self.all_rows if _mix_up(x))   # v2.84: as the filter counts them
        n_flags = sum(1 for x in self.all_rows if x.get("flags"))
        link = lambda which, text: f'<a href="{which}">{text}</a>'   # v2.84: click a count to see its rows
        self.status.setText(" · ".join([
            f"{len(self.shown)} shown", link("all", f"{len(self.events)} rolls asked or made"),
            link("pass", f"{sum(1 for x in rolls if x['outcome'] == 'pass')} passed"),
            link("fail", f"{sum(1 for x in rolls if x['outcome'] == 'fail')} failed"),
            link("unknown", f"{sum(1 for x in rolls if not x['outcome'])} not known"), link("odd", f"{n_odd} possible mix-up(s)"),
            link("flags", f"{n_flags} flag(s) to check"), link("taken", f"{len(self.taken)} damage-taken line(s)")]))
        notes = sorted({f"{x['character']}: {x['sheet_note']}" for x in self.all_rows
                        if x["type"] == "roll" and x["character"] and x.get("sheet_note")})
        missing = sorted({x["player"] for x in self.all_rows if x["type"] == "roll" and x["result"] and not x["character"]
                          and x["player"] and x.get("sheet_note") != "DM"})
        text = " · ".join(notes)
        if missing:
            text += ("\n" if text else "") + "No character set for: " + ", ".join(missing) + " (Player Assignment…)."
        n_notes = len(notes) + (1 if missing else 0)
        self.sheets.setText(f"⚠ Character sheets: {n_notes} note(s) to check" if n_notes else "")
        self.sheets.setToolTip(text); self.sheets.setVisible(bool(n_notes))

    @staticmethod
    def _boxes_show(x):
        """v2.148.5: all that the boxes of a roll's or damage row are made from: when it is the same, they need not be made again. Every plain
        value of the row counts, so a new one is not forgotten; of the sheet only the lists they offer."""
        s = x.get("summary") or {}
        return (tuple((k, v) for k, v in x.items() if v is None or isinstance(v, (str, int, float, bool))), str(x.get("check")),
                str([s.get(k) for k in ("weapons", "spells", "items")]) if x["type"] == "roll" else "")

    def _row_widgets(self, i, x):
        """The lists and buttons of one row (v2.59: made only when the row is shown; a row folded under its roll
        gets them when you open it, so a change no longer rebuilds hundreds of hidden lists)."""
        self._built.add(i)
        people, choices = self._fill_people, self._fill_choices
        if x["type"] == "line":   # v2.57: a folder's own lines: who said it, nothing to set
            self._line_widgets(i, x)
            return
        # Who: a list, so a wrong guess (or a line given to the wrong speaker) can be fixed
        who = QComboBox(); who.setEditable(True)
        current = whose(x)
        who.addItem(current)
        for p in people:
            if p != current:
                who.addItem(p)
        who.setToolTip("Who rolled (or who took the damage). Change it if the guess or the speaker is wrong; it is kept.")
        # v2.121: kept when chosen or finished (each letter typed was kept, also a key meant for the list)
        send = lambda *_, key=x["key"], cb=who: self._who_box(key, cb)
        who.activated.connect(send); who.lineEdit().editingFinished.connect(send)
        _set_widget(self.table, i, C_WHO, who)
        first = x["type"] == "roll" and x["key"] == x["key0"]
        # v2.44: Asked for can be set, including which ability a save was. v2.50: on every row of the roll. v2.50.1: on
        # the first row it is the whole roll, on a row under it only that row
        if x["type"] == "roll":   # v2.121: an attack of the DM too: it can be a player's roll after all
            ask = QComboBox()
            label = "Damage taken" if x["dm_attack"] and x["kind"] == "damage" else check_label(x["check"])
            if x["kind"] == "damage" and not x["check_set"] and not first and not x["dm_attack"]:
                label = "Damage"   # v2.65: a damage row of an attack read "Attack roll" (the attack's kind)
            if label not in choices:
                ask.addItem(label)
            ask.addItems(choices)
            ask.setCurrentText(label)
            ask.setToolTip("What was rolled. Set it if the guess is wrong (for example a Charisma saving throw); it is kept, "
                           "and the sheet and the stats use it." + ("\nOn this first row it applies to the whole roll." if first else
                           "\nOn this row it changes this row only.") + ("\nSet by you." if x["check_set"] else ""))
            if x["check_set"]:
                ask.setStyleSheet("QComboBox{font-weight:bold;}")
            ask.currentTextChanged.connect(lambda text, key=x["key"]: self._set_field(key, "check", text))
            _set_widget(self.table, i, C_CHECK, ask)
            self.table.item(i, C_CHECK).setText("")   # the list shows it (the text under it showed twice)
        else:
            _set_widget(self.table, i, C_CHECK, None)
        # v2.44: Used: the weapon or spell, instead of the guess from what was said
        summary = x.get("summary") or {}
        if x["type"] == "roll" and x["kind"] == "healing":   # v2.84: where the healing came from
            used = QComboBox()
            used.addItem(f"({x['used_suggest']}?)" if x.get("used_suggest") else "(source)", "")
            own = [i for i in summary.get("items") or [] if re.search(r"heal|goodberr", str(i), re.I)]
            for name in [x.get("used_suggest")] + [n for n, _rx in roll_hints.HEAL_SOURCES] + own + [x["used"]]:
                if name and used.findData(name) < 0:
                    used.addItem(name, name)
            used.setCurrentIndex(max(0, used.findData(x["used"])))
            used.setToolTip("Where this healing came from: a spell, a class feature, hit dice or an item. In brackets: a guess from the lines "
                            "around it. Healing counts in the totals either way; More stats lists it by source.")
            used.currentIndexChanged.connect(lambda _i, key=x["key"], cb=used: self._set_field(key, "used", cb.currentData() or ""))
            _set_widget(self.table, i, C_USED, used)
        elif (x["type"] == "roll" and not x["dm_attack"] and summary and (x["kind"] == "damage" or
                (first and x["check"][0] in ("attack", "spell_attack", "unknown", "damage")))):
            used = QComboBox()
            used.addItem(f"({x['used_suggest']}?)" if x.get("used_suggest") else "(guess)", "")
            from .roll_finder import weapon_cantrip_in, _ranged
            cantrips = [c for c in dict.fromkeys(weapon_cantrip_in(s) for s in summary.get("spells") or []) if c]
            combos = [f"{w['name']} + {c}" for c in cantrips for w in summary.get("weapons") or [] if not _ranged(w)]
            # v2.65: "Shortsword + Booming Blade": the attack and damage are the weapon's, the cantrip adds to them
            for name in [w["name"] for w in summary.get("weapons") or []] + combos + list(summary.get("spells") or []):
                if used.findData(name) < 0:
                    used.addItem(name, name)
            if x["used"] and used.findData(x["used"]) < 0:
                used.addItem(x["used"], x["used"])
            used.setCurrentIndex(max(0, used.findData(x["used"])))
            used.setToolTip("The weapon or spell used. (guess) = worked out from what was said. A choice is kept and "
                            "the Sheet and Note use only that weapon or spell.")
            used.currentIndexChanged.connect(lambda _i, key=x["key"], cb=used: self._set_field(key, "used", cb.currentData() or ""))
            _set_widget(self.table, i, C_USED, used)
        else:
            _set_widget(self.table, i, C_USED, None)
        if x["type"] == "roll" and x["kind"] in ("roll", "damage"):
            combo = QComboBox()
            for label, value in (DM_OUTCOMES if x["dm_attack"] and x["kind"] == "roll" else
                                 (OUTCOMES if x["kind"] == "roll" else DAMAGE_OUTCOMES)):
                combo.addItem(label, value)
            combo.setCurrentIndex(max(0, combo.findData(x["outcome"])))
            if x["kind"] == "roll":
                tip = (f"Guessed from: “{x['evidence']}”" if x["auto"] and not x["manual"] else
                       ("Set by you" if x["manual"] else "Nothing said that shows it: set it yourself if you know"))
                tip += ("\nHit / Miss: whether the DM's attack hit this character." if x["dm_attack"] else "")
                tip += "\nNo roll: the roll was asked for or expected but never made (it is left out of the stats; you can give a reason)."
            else:
                tip = "Count: this damage is added to the stats."
            tip += ("\nIgnore this number: shown, but never counted (for example the same total said again)."
                    "\nRight-click the row to say why (a joke, not a roll, a re-roll…).")
            combo.setToolTip(tip)
            if x["auto"] and not x["manual"] if x["kind"] == "roll" else False:
                combo.setStyleSheet("QComboBox{font-style:italic;}")
            combo.currentIndexChanged.connect(lambda _i, key=x["key"], cb=combo: self._set_outcome(key, cb.currentData()))
            _set_widget(self.table, i, C_OUT, combo)
        else:
            _set_widget(self.table, i, C_OUT, None)
        if x["type"] == "roll" and x["kind"] == "roll" and not x.get("dm_attack"):
            adv = QComboBox()
            for label, value in ADV:
                adv.addItem(label, value)
            adv.setCurrentIndex(max(0, adv.findData(x.get("adv", ""))))
            guessed = x.get("adv_auto") and not x.get("adv_manual")
            adv.setToolTip((f"Guessed from: “{x['adv_evidence']}”" if guessed else ("Set by you" if x.get("adv_manual") else
                            "Nothing said about advantage, so a normal (straight) roll: set it yourself if you know")) +
                           "\nAdvantage / disadvantage for the stats; kept when you change it.")
            if guessed:
                adv.setStyleSheet("QComboBox{font-style:italic;}")
            adv.currentIndexChanged.connect(lambda _i, key=x["key"], cb=adv: self._set_adv(key, cb.currentData()))
            _set_widget(self.table, i, C_ADV, adv)
        else:
            _set_widget(self.table, i, C_ADV, None)
        _set_widget(self.table, i, C_PLAY, self._listen_button(i))
        self._combat_widgets(i, x)
        self._box_of[i] = self._boxes_show(x)
        for c in (C_WHO, C_CHECK, C_USED, C_TARGET, C_ADV, C_OUT, C_EFFECT):
            self._then_the_list(self.table.cellWidget(i, c), i)

    def _then_the_list(self, box, row=None):
        """v2.121: after a choice the list has the focus again, so the next key is a key and not a letter in the box."""
        for b in [box] if isinstance(box, QComboBox) else box.findChildren(QComboBox) if box is not None else []:
            touched = lambda *_, i=row: self._box_of.pop(i, None)   # v2.148.5: a box you used is made again: it shows what was kept, not what was typed
            b.currentIndexChanged.connect(touched); b.activated.connect(touched); b.editTextChanged.connect(touched)
            b.activated.connect(lambda *_: QTimer.singleShot(0, self.table.setFocus))

    def _who_names(self):
        """The people for Who, the DM last (a creature's save is the DM's roll)."""
        names = [n for n in self.ctx.people() if n]
        dm = next((self.ctx.who(sid) for sid, _l in (self.ctx.speakers() if hasattr(self.ctx, "speakers") else []) if self.ctx.role(sid) == "DM"), "")
        return names + ([dm] if dm and dm not in names else [])

    def _who_box(self, key, box):
        """What was chosen or typed in a Who box, kept only when it is another than the row shows."""
        x = next((y for y in self.all_rows if y["key"] == key), None)
        try:
            text = listed_name(box.currentText(), self._fill_people)
        except RuntimeError:   # the row was made again meanwhile
            return
        if x is not None and text != whose(x):
            self._set_who(key, text)

    def _line_widgets(self, i, x):
        for c in (C_CHECK, C_USED, C_OUT, C_ADV, C_TARGET, C_EFFECT, C_WHO):
            _set_widget(self.table, i, c, None)
        self.table.setItem(i, C_WHO, QTableWidgetItem(x.get("who") or ""))
        if x["role"] == "check":
            out = QTableWidgetItem(x.get("outcome_text", ""))
            if x.get("guessed"):
                f = out.font(); f.setItalic(True); out.setFont(f)
            out.setToolTip("The roll's Pass / fail (set it on the roll's row, or press P / F here).")
            self.table.setItem(i, C_OUT, out)
            main = next((y for y in self.all_rows if y["key"] == x.get("main_key") and y["type"] == "roll"), None)
            if main is not None and main["kind"] == "roll":
                # v2.65: Pass / fail set on the folder row itself (it was text only: "pass not editable")
                combo = QComboBox()
                for label, value in (DM_OUTCOMES if main["dm_attack"] else OUTCOMES):
                    combo.addItem(label, value)
                combo.setCurrentIndex(max(0, combo.findData(main.get("outcome") or "")))
                if main.get("outcome") and not main.get("manual"):
                    combo.setStyleSheet("QComboBox{font-style:italic;}")
                combo.setToolTip("The Pass / fail of this folder's roll (the same as on the roll's row; P / F work here too)."
                                 + ("\nItalic: worked out or guessed, not set by you." if main.get("outcome") and not main.get("manual") else ""))
                combo.currentIndexChanged.connect(lambda _i, key=main["key"], cb=combo: self._set_outcome(key, cb.currentData()))
                out.setText("")
                _set_widget(self.table, i, C_OUT, combo)
            self.table.item(i, C_CHECK).setToolTip(
                "One attack: what it was for, the target, the roll, its damage and what came of it. Click the time to open or "
                "close it. Set Target / by here for the whole attack." if x.get("attack") else
                "One check: what it was for, who asked, the roll, the other side and what came of it. Click the time to open or close it.")
            if x.get("attack"):   # v2.61: Target / by for the whole attack
                tgt = QComboBox(); tgt.setEditable(True); tgt.setInsertPolicy(QComboBox.NoInsert)
                tgt.setModel(self._target_model)
                tgt.setCurrentIndex(-1)
                tgt.setEditText(x.get("folder_vs") or "")
                if x.get("folder_vs_suggest") and not x.get("folder_vs"):
                    tgt.lineEdit().setPlaceholderText(x["folder_vs_suggest"])
                tgt.setToolTip(TARGET_TIP + "\nOn the folder row it is kept on every row of this attack."
                               + (f"\nSuggested: {x['folder_vs_suggest']}" if x.get("folder_vs_suggest") and not x.get("folder_vs") else ""))
                save = lambda _=None, head=x, cb=tgt: self._set_folder_target(head, cb.currentText())
                tgt.activated.connect(save)
                tgt.lineEdit().editingFinished.connect(save)
                _set_widget(self.table, i, C_TARGET, tgt)
        if x.get("against_row"):
            # v2.61: one of the DM's rolls for the other side: its own Adv / Dis, and which creature rolled it
            adv = QComboBox()
            for label, value in ADV:
                adv.addItem(label, value)
            adv.setCurrentIndex(max(0, adv.findData(x.get("adv") or "")))
            adv.setToolTip("Advantage / disadvantage of this roll of the other side. Where the DM said two numbers on the "
                           "line, the lower is used for disadvantage and the higher for advantage; with one number it is "
                           "kept as said." + ("\nSet by you." if x.get("adv_set") else ""))
            if x.get("adv_set"):
                adv.setStyleSheet("QComboBox{font-weight:bold;}")
            adv.currentIndexChanged.connect(lambda _i, key=x["key"], cb=adv: self._set_against_adv(key, cb.currentData()))
            _set_widget(self.table, i, C_ADV, adv)
            tgt = QComboBox(); tgt.setEditable(True); tgt.setInsertPolicy(QComboBox.NoInsert)
            tgt.setModel(self._target_model)
            tgt.setCurrentIndex(-1)
            tgt.setEditText(x.get("vs") or "")
            tgt.lineEdit().setPlaceholderText("which creature?")
            tgt.setToolTip("Which creature made this roll (Guard 1, the bandit captain…). Kept as your choice.")
            save = lambda _=None, key=x["key"], cb=tgt, cur=x.get("vs", ""): self._set_combat(key, "target", cb.currentText().strip(), cur)
            tgt.activated.connect(save)
            tgt.lineEdit().editingFinished.connect(save)
            _set_widget(self.table, i, C_TARGET, tgt)
        _set_widget(self.table, i, C_PLAY, self._listen_button(i))
        for c in (C_OUT, C_TARGET, C_ADV):
            self._then_the_list(self.table.cellWidget(i, c))

    def _combat_widgets(self, i, x):
        """v2.53: the Target / by list and the Result list of one row."""
        if not x.get("side"):
            _set_widget(self.table, i, C_TARGET, None); _set_widget(self.table, i, C_EFFECT, None)
            return
        # v2.59: one list shared by every row (the campaign's names, then every target set or suggested in this
        # session, e.g. a creature you typed). Filling each row's own list made every change stutter.
        tgt = QComboBox(); tgt.setEditable(True); tgt.setInsertPolicy(QComboBox.NoInsert)
        tgt.setModel(self._target_model)
        tgt.setCurrentIndex(-1)
        tgt.setEditText(x.get("vs") or "")
        if x.get("vs_suggest") and not x.get("vs"):
            tgt.lineEdit().setPlaceholderText(x["vs_suggest"])
        tgt.setToolTip(TARGET_TIP + (f"\nSuggested: {x['vs_suggest']}" if x.get("vs_suggest") and not x.get("vs") else ""))
        save = lambda _=None, key=x["key"], cb=tgt, cur=x.get("vs", ""): self._set_combat(key, "target", cb.currentText().strip(), cur)
        tgt.activated.connect(save)
        tgt.lineEdit().editingFinished.connect(save)
        _set_widget(self.table, i, C_TARGET, tgt)
        if x["side"] == "heal":   # v2.72: who was healed; a healing row has no Result
            tgt.setToolTip("Who was healed. Type or pick the character; it is counted as Healing received."
                           + (f"\nSuggested: {x['vs_suggest']} (not counted until you choose it)" if x.get("vs_suggest") and not x.get("vs") else ""))
            _set_widget(self.table, i, C_EFFECT, None)
            return
        res = QComboBox()
        for label, value in (PLAYER_EFFECTS if x["side"] == "player" else DM_EFFECTS):
            res.addItem(label, value)
        suggested = x.get("effect_suggest") and not x.get("effect")
        if suggested:
            res.setItemText(0, EFFECTS_LABEL.get(x["effect_suggest"], "") + "?")
            res.setStyleSheet("QComboBox{font-style:italic; color:gray;}")
        res.setCurrentIndex(max(0, res.findData(x.get("effect") or "")))
        res.setToolTip(("Killed it: this player's killing blow on the target." if x["side"] == "player" else
                        "Went down (0 hit points) or Died: the character in Who; Target / by is what did it.")
                       + ("\nSuggested from what was said next (not counted until you choose it)." if suggested else "")
                       + "\nRight-click a row: Use the suggestions in this fight.")
        res.currentIndexChanged.connect(lambda _i, key=x["key"], cb=res, cur=x.get("effect", ""):
                                        self._set_combat(key, "effect", cb.currentData() or "", cur))
        _set_widget(self.table, i, C_EFFECT, res)

    # ---- v2.44: grouping ----
    def _grouped(self, rows):
        """-> (rows with each attack followed by its rows, {child key: parent key}, {parent key: [children]})."""
        first = {}
        for x in rows:
            if x["type"] == "roll":
                first.setdefault(x["event"]["start"], x)
        parent = {}
        dm_firsts = [x for x in first.values() if x["dm_attack"]]
        shown0 = {x["key"] for x in rows}
        for x in rows:   # v2.57: a check's rows and lines under its folder
            if x.get("scene") and x["scene"] != x["key"] and x["scene"] in shown0:
                parent[x["key"]] = x["scene"]
        for x in rows:
            if x["key"] in parent:
                continue
            if x["type"] == "roll":
                e = x["event"]
                # v2.53: a damage roll's later rows (the total after the dice, the total said again) fold under it too
                if e["check"][0] in ("attack", "spell_attack", "unknown", "dm_attack", "damage") and first[e["start"]] is not x:
                    parent[x["key"]] = first[e["start"]]["key"]
                elif e["start"] in getattr(self, "links", {}):
                    p = first.get(self.links[e["start"]]["start"])
                    if p is not None:
                        parent[x["key"]] = p["key"]
            elif x["type"] == "taken":   # damage taken just after a DM attack on that character
                cands = [d for d in dm_firsts if d["event"]["start"] <= x["start"] <= d["event"]["end"] + 30
                         and (not x["target"] or x["target"] == (d["character"] or d["player"]))]
                if cands:
                    parent[x["key"]] = cands[-1]["key"]
        # v2.55: the same roll found again (a total said again, dice then their total, an ask then its number)
        shown = {x["key"] for x in rows}
        for x in rows:
            under = x.get("fold_under")
            if under and under in shown and (x["key"] not in parent or parent[x["key"]] == x.get("scene")) and under != x["key"] and not getattr(self, "overrides", {}).get((x.get("scene"), "group_under")):   # v2.126: not out of a folder you placed (two attacks with the same number)
                parent[x["key"]] = under
        # v2.65: rows you grouped (or took out of a folder) yourself. v2.124: a whole folder put in another one stays a folder in it (the second
        # target of a spell that leaps on)
        nested, heads = set(), {x["key"] for x in rows if x.get("role") == "check"}
        for x in rows:
            mine = getattr(self, "overrides", {}).get((x["key"], "group_under"))
            if mine == "-":
                parent.pop(x["key"], None)
            elif mine and mine in shown and mine != x["key"]:
                parent[x["key"]] = mine
                if x["key"] in heads:
                    nested.add(x["key"])
        for k in [k for k, p in parent.items() if parent.get(p) == k]:   # never two rows under each other
            parent.pop(k, None)
        for k in list(parent):   # nor three in a ring: they would all be gone from the list
            seen, p = {k}, parent.get(k)
            while p in parent and p not in seen:
                seen.add(p); p = parent[p]
            if p == k:
                parent.pop(k)
        # v2.53: one level only: a row under a damage roll that is itself under an attack goes under the attack
        for k in list(parent):
            seen = {k}
            while parent[k] in parent and parent[k] not in seen and parent[k] not in nested:
                seen.add(parent[k]); parent[k] = parent[parent[k]]
        # v2.78: a check folder of a shared ask goes inside that ask's folder (the one place a folder is in a folder)
        for x in rows:
            g = x.get("ask_group")
            if (g and g in shown and x["key"] not in parent
                    and getattr(self, "overrides", {}).get((x["key"], "group_under")) != "-"):
                parent[x["key"]] = g
        for x in rows:   # each person's numbers inside their own folder (a row you grouped yourself stays yours)
            gp = x.get("group_parent")
            if gp and gp in shown and (x["key"], "group_under") not in getattr(self, "overrides", {}):
                parent[x["key"]] = gp
        children = {}
        for x in rows:
            if x["key"] in parent:
                children.setdefault(parent[x["key"]], []).append(x)
        ordered, placed = [], set()

        def add(x):
            if x["key"] in placed:
                return
            placed.add(x["key"]); ordered.append(x)
            for c in sorted(children.get(x["key"], []), key=lambda y: y["start"]):
                add(c)
        for x in rows:
            if x["key"] not in parent:
                add(x)
        return ordered, parent, children

    @staticmethod
    def _added_mark(x):
        """v2.65: " ✚" on a roll you added yourself (its folder row or first row)."""
        return " ✚" if (x.get("event") or {}).get("added_key") and (x["type"] != "roll" or x["key"] == x.get("key0")) else ""

    def _time_text(self, x, time):
        if x["key"] in getattr(self, "_children", {}):
            n = len(self._children[x["key"]])
            kids = self._children[x["key"]]
            ev_end = (x.get("event") or {}).get("end") if x["type"] == "roll" else None
            end = max([c["end"] for c in kids] + [x.get("end") or x["start"]] + ([ev_end] if ev_end else []))
            # v2.56: from the first row under it (the ask, a re-rolled die) to the last line of the roll (a contest's other roll)
            first = min([c["start"] for c in kids] + [x["start"]])
            if first < x["start"]:
                time = self.fmt_time(first)[:8]
            return ("    " * self._depth(x["key"]) + ("▾ " if x["key"] in self._expanded else "▸ ") + time + f" - {self.fmt_time(end)[:8]}"   # v2.50: when the attack's rows end
                    + f"\n     {n} more row{'s' if n != 1 else ''}")   # v2.83: two lines, not three
        if x["key"] in getattr(self, "_parent", {}):
            return "    " * self._depth(x["key"]) + "    ↳ " + time   # v2.78: deeper inside a folder in a folder
        return time

    def _apply_groups(self):
        for i, x in enumerate(self.shown):
            hide = self._hidden(x["key"])
            self.table.setRowHidden(i, hide)
            if not hide and i not in getattr(self, "_built", {i}):
                self._row_widgets(i, x)   # v2.59: opened: its lists are made now
            if x["key"] in self._children and self.table.item(i, C_TIME) is not None:
                self.table.item(i, C_TIME).setText(self._time_text(x, self.fmt_time(x["start"])[:8]) + self._added_mark(x))

    def _cell_clicked(self, r, c):
        if c != C_TIME or not (0 <= r < len(self.shown)) or self.shown[r]["key"] not in self._children:
            return
        key = self.shown[r]["key"]
        self._expanded.symmetric_difference_update({key})
        self._apply_groups()
        self._fit_rows()

    def _expand_all(self, on):
        self._expanded = set(self._children) if on else set()
        self._apply_groups()

    def _set_field(self, key, field, value):
        """v2.44: Asked for / Used you set: kept, then the rows are worked out again."""
        with self._one_step(FIELD_NAMES.get(field, field.replace("_", " "))):   # v2.153: Ctrl+Z gives back the choice it replaced
            self._set_choice(key, field, value)
        self._rebuild()

    def _fit_columns(self):
        """Fit Asked for / Read as / Sheet to their text, at most 150-180 px each (drag a header edge to widen one)."""
        for c, cap in ((C_CHECK, 150), (C_READ, 160), (C_SHEET, 180)):
            self.table.resizeColumnToContents(c)
            if self.table.columnWidth(c) > cap:
                self.table.setColumnWidth(c, cap)

    # v2.43: row heights were worked out before the window had its real size (with "What was said" still narrow,
    # so the text wrapped word by word and rows were very tall); they are redone once shown and after a resize
    def _refit_rows(self):
        from PySide6.QtCore import QTimer
        if not hasattr(self, "_row_timer"):
            self._row_timer = QTimer(self); self._row_timer.setSingleShot(True); self._row_timer.setInterval(120)
            self._row_timer.timeout.connect(lambda: (self._fit_rows(), self.ctx_table.resizeRowsToContents()))
        self._row_timer.start()

    def _fit_rows(self):
        """v2.67: rows sized to their text, but never taller than about four lines (a narrow window made rows very tall)."""
        self.table.resizeRowsToContents()
        cap = max(48, 4 * self.table.fontMetrics().lineSpacing() + 10)
        for r in range(self.table.rowCount()):
            if self.table.rowHeight(r) > cap:
                self.table.setRowHeight(r, cap)

    def _all_columns(self, on):
        """v2.67: every column in the list (to edit the detail columns there), or the short list."""
        from .window_state import set_value
        for c in range(self.table.columnCount()):
            self.table.setColumnHidden(c, False if on else c in self._compact_hidden)
        set_value("roll_finder/all_columns", "true" if on else "false")
        self._fit_rows()

    def _show_details(self, i):
        """v2.67: the selected roll's details on the right, read from its row in the list."""
        if not hasattr(self, "details"):
            return
        if not (0 <= i < self.table.rowCount()):
            self.details.setText("Select a row."); return
        import html as _html
        parts = []
        # v2.68: every column of the row, the empty ones too (—), then its flags and mix-up notes: nothing is left out
        # of the short list's details
        for c in (C_SAID, C_CHECK, C_WHO, C_READ, C_OUT, C_USED, C_SHEET, C_NOTE, C_TARGET, C_ADV, C_EFFECT, C_ASKER, C_LINE):
            text = " ".join(_cell_text(self.table, i, c).split())
            shown = _html.escape(text) if text and text not in ("?", "—") else "<span style='color:#8b949e'>—</span>"
            parts.append(f"<b>{_html.escape(summary_label(COLS[c]))}:</b> {shown}")
        x = self.shown[i] if 0 <= i < len(getattr(self, "shown", [])) else {}
        odds = self._odds(x)   # v2.80
        from .activity_log import once
        if odds:
            once("Chance of success shown", x.get("key", ""), odds)
        if odds:
            parts.append(f"<b>Chance of success:</b> {_html.escape(odds)}")
        flags = [" ".join(str(f).split()) for f in x.get("flags") or []]
        if flags:   # v2.83: at the top, one under the other, so all of them can be read (and fit a screenshot)
            parts.insert(0, "<b>Flags:</b>" + (" " if len(flags) == 1 else "<br>⚑ ") + "<br>⚑ ".join(_html.escape(f) for f in flags))
            once("Flags shown in full", x.get("key", ""), len(flags))
        for label, value in (("Check this", x.get("odd") or ""),
                             ("Why not counted", x.get("reason") or "")):
            if value:
                parts.append(f"<b>{label}:</b> {_html.escape(' '.join(str(value).split()))}")
        if x.get("type") in ("roll", "taken") or x.get("main_key"):   # v2.121
            parts.append("<span style='color:#8b949e'>Keys: " + " · ".join(f"{n} {_html.escape(p)}" for n, p in enumerate(getattr(self, "_fill_people", [])[:9], 1)) +
                         " · W what kind · C right</span>")
        when = self.table.item(i, C_TIME).text() if self.table.item(i, C_TIME) else ""
        try:
            if hasattr(self, "timeline") and 0 <= i < len(getattr(self, "shown", [])):
                self.timeline.current = float(self.shown[i]["start"]); self.timeline.update()
        except (TypeError, ValueError, KeyError):
            pass
        self.details.setText(f"<b>{_html.escape(when.strip())}</b><br>" + "<br>".join(parts))
        self._detail_editors(i)

    def _odds(self, x):
        """v2.80: 'about 65% (DC 15, +5, advantage)' for a save or check whose DC was said ("DC 15") and whose bonus is
        known (said, "12 plus 5", or the only one the sheet gives); '' otherwise. Shows a lucky pass or a sure one."""
        import re as _re
        from .dnd_track import chance
        if not x or x.get("type") != "roll" or x.get("kind") != "roll" or (x.get("check") or [""])[0] not in ("save", "skill", "check"):
            return ""
        e, r = x.get("event") or {}, x.get("result") or {}
        m = _re.search(r"\bDC\s*(?:of\s*|is\s*)?(\d{1,2})\b", " ".join(str(e.get(k) or "") for k in ("ask_text", "context")), _re.I)
        if not m:
            return ""
        bonus = r.get("bonus")
        if bonus is None:
            opts = list(((x.get("info") or {}).get("options") or {}).keys())
            bonus = opts[0] if len(opts) == 1 else None
        if bonus is None:
            return ""
        adv = x.get("adv") or ""
        p = chance(int(m.group(1)), int(bonus), adv)
        if p is None:
            return ""
        how = {"adv": ", advantage", "dis": ", disadvantage"}.get(adv, "")
        return f"about {round(p * 100)}% (DC {m.group(1)}, {_signed(int(bonus))}{how})"

    def _detail_editors(self, i):
        """v2.79: the selected row's Used, Target / by, Adv / Dis, Pass / fail and Result set in the details pane. Each
        box copies the row's own list in the table and hands your choice to it, so it is kept exactly as a choice made
        in the list (nothing is saved twice or differently)."""
        if not hasattr(self, "_detail_holder"):
            return
        old = self._detail_edit
        if old is not None:   # deleteLater: the box that sent a choice may still be inside its own signal
            from PySide6.QtWidgets import QApplication
            focus = QApplication.focusWidget()
            if focus is not None and old.isAncestorOf(focus):   # v2.121: Qt gave the focus to the first Who box: the list jumped there, and the next key was typed in it
                self.table.setFocus()
            old.hide(); self._detail_holder.removeWidget(old); old.deleteLater()
        self._detail_edit = None
        if not (0 <= i < len(getattr(self, "shown", []))) or self.table.isRowHidden(i):
            return
        if i not in getattr(self, "_built", set()):
            self._row_widgets(i, self.shown[i])
        # v2.84: Who and Asked for too; two beside each other when there is room, so the pane is not taller than before
        from PySide6.QtWidgets import QWidget
        holder = QWidget(); form = QGridLayout(holder); form.setContentsMargins(0, 4, 0, 0); form.setHorizontalSpacing(6); form.setVerticalSpacing(4)
        across, n = (2 if self.details_box.width() >= 440 else 1), 0
        for c in (C_WHO, C_CHECK, C_USED, C_TARGET, C_ADV, C_OUT, C_EFFECT):
            src = self.table.cellWidget(i, c)
            if src is not None and not isinstance(src, QComboBox):
                kids = src.findChildren(QComboBox)
                src = kids[0] if kids else None
            if isinstance(src, QComboBox):
                box = self._proxy_combo(src)
                box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); box.setMinimumContentsLength(6)
                form.addWidget(QLabel(summary_label(COLS[c]) + ":"), n // across, 2 * (n % across))
                form.addWidget(box, n // across, 2 * (n % across) + 1)
                n += 1
        for k in range(across):
            form.setColumnStretch(2 * k + 1, 1)
        if n:
            self._detail_edit = holder
            self._detail_holder.addWidget(holder)
        else:
            holder.deleteLater()

    def _proxy_combo(self, src):
        """v2.79: a copy of one of the table's lists that passes a choice on to it."""
        box = QComboBox()
        if src.isEditable():
            box.setEditable(True); box.setInsertPolicy(QComboBox.NoInsert); box.setModel(src.model())
            box.setCurrentIndex(-1); box.setEditText(src.currentText())
            if src.lineEdit() is not None and src.lineEdit().placeholderText():
                box.lineEdit().setPlaceholderText(src.lineEdit().placeholderText())

            def send(_=None, b=box, s=src):
                try:
                    if b.currentText() == s.currentText() and not b.currentText():
                        return
                    s.setEditText(b.currentText())
                    s.lineEdit().editingFinished.emit()   # the table's own save (repeats are ignored there)
                except RuntimeError:   # the row was rebuilt meanwhile
                    pass
            box.activated.connect(send)
            box.lineEdit().editingFinished.connect(send)
        else:
            for k in range(src.count()):
                box.addItem(src.itemText(k), src.itemData(k))
            box.setCurrentIndex(src.currentIndex())

            def pick(k, s=src):
                try:
                    if s.currentIndex() != k:
                        s.setCurrentIndex(k)
                except RuntimeError:
                    pass
            box.currentIndexChanged.connect(pick)
        box.setToolTip(src.toolTip()); box.setStyleSheet(src.styleSheet())
        self._then_the_list(box)
        return box

    # ---- v2.67: Possible rolls ----
    def _possible_list(self):
        """The rows of Possible rolls, best first. v2.108: the ones with "less" (why it is probably no roll) come last."""
        from .possible_rolls import less_likely, possible_rolls
        taken = [float(x["start"]) for x in getattr(self, "all_rows", [])]
        for e in getattr(self, "events", []):
            taken += [float(r["start"]) for r in e.get("results", []) if r.get("start") is not None]
            if e.get("start") is not None:
                taken.append(float(e["start"]))
        dm = {s.get("speaker_id") for s in getattr(self, "segments", []) if s.get("speaker_id") and self.ctx.role(s["speaker_id"]) == "DM"}
        dismissed = {k for (k, f), v in self.ctx.overrides().items() if f == "possible_dismissed" and v}
        # v2.74: also by line. A roll you added starts 0.3 s into its line, so its line was still offered after adding it.
        used_ids = {x.get("edit_id") for x in getattr(self, "all_rows", []) if x.get("edit_id")}
        for e in getattr(self, "events", []):
            used_ids |= {r.get("edit_id") for r in e.get("results", []) if r.get("edit_id")}
        by_id = {s.get("_edit_id"): s for s in getattr(self, "segments", [])}
        taken += [float(by_id[i]["start"]) for i in used_ids if i in by_id]
        points = self.ctx.points() if callable(getattr(self.ctx, "points", None)) else ()   # v2.83: What happened tells of rolls too
        out = possible_rolls(getattr(self, "segments", []), taken, dm, dismissed, points=points)
        mine = [(float(x["start"]), (x.get("result") or {}).get(k), (x.get("result") or {}).get("speaker")) for x in getattr(self, "all_rows", [])
                if x["type"] == "roll" for k in ("total", "die")]
        for c in out:
            c["less"] = less_likely(c, mine)
        # v2.73: healing whose amount was never said (an item eaten, its die rolled silently), with an estimate
        from .possible_rolls import key_of
        from .unsaid_healing import unsaid_healing
        said = [float(x["start"]) for x in getattr(self, "all_rows", []) if x["type"] == "roll" and x["kind"] == "healing"]
        used = {round(float(t), 1) for t in taken}
        extra = []
        for c in unsaid_healing(getattr(self, "segments", []), dm, said):
            key = key_of(c)
            if key in dismissed or round(c["start"], 1) in used:
                continue
            c = dict(c, key=key, number=c["estimate"], probably="Healing", unsaid=True, score=9.0)
            try:   # v2.74: worked out from the damage they took before it, when the rows give a number the die can give
                from .unsaid_healing import tracked_amount
                who = (self.ctx.lookup(c["speaker_id"]) or ("",))[0] if c.get("speaker_id") else ""
                amount, how = tracked_amount(c, self.log_rows(), who)
                c["how"] = how
                if amount is not None:
                    c["number"] = c["estimate"] = amount
                    c["why"] += "; worked out from damage taken"
            except Exception:
                pass
            extra.append(c)
        rest = [c for c in out if c["key"] not in {e["key"] for e in extra}]
        # v2.82 (C1): numbers heard by Listen again for numbers: the ones heard twice first, the others at the end
        heard = []
        if callable(getattr(self.ctx, "heard_numbers", None)):
            from .number_check import candidates
            rolls = [(x["start"], (x.get("result") or {}).get(k)) for x in getattr(self, "all_rows", []) if x["type"] == "roll" for k in ("total", "die")]
            rolls += [(c["start"], c["number"]) for c in out]   # v2.88: already offered from the text
            heard = candidates(self.ctx.heard_numbers(), getattr(self, "segments", []), dismissed, rolls)
        logged = self._from_the_log(dismissed)
        # v2.121: rolls of a second reading of the words that no row stands for
        second = []
        if callable(getattr(self.ctx, "second_reading", None)):
            from .second_reading import candidates as from_reading
            second = from_reading(self.ctx.second_reading(), getattr(self, "all_rows", []), getattr(self, "segments", []), dismissed, {c["edit_id"] for c in logged})
        gone = {c["edit_id"] for c in logged + second}   # one row per line: the log says most
        rest, heard = [c for c in rest if c.get("edit_id") not in gone], [c for c in heard if c.get("edit_id") not in gone]
        first = [c for c in rest if c.get("told") or c.get("back")]   # v2.83: What happened tells of it, or the DM says it back
        rest = [c for c in rest if not (c.get("told") or c.get("back"))]
        all_of_it = logged + second + first + extra + [c for c in heard if c["score"] > 5] + rest + [c for c in heard if c["score"] <= 5]
        # v2.134: and what sounds like a roll and is in none of these lists
        from .unlisted import unlisted
        listed = [(x["start"], (x.get("result") or {}).get("total") if (x.get("result") or {}).get("total") is not None else (x.get("result") or {}).get("nat")) for x in getattr(self, "all_rows", []) if x["type"] == "roll"]
        listed += [(x["start"], x["taken"]["amount"]) for x in getattr(self, "all_rows", []) if x["type"] == "taken"] + [(c["start"], c.get("number")) for c in all_of_it if not c.get("less")]
        more = unlisted(getattr(self, "segments", []), used_ids | {c.get("edit_id") for c in all_of_it}, listed, dismissed)
        self.other_numbers = [c for c in more if c.get("other")]
        return [c for c in all_of_it if not c.get("less")] + [c for c in more if not c.get("other")] + [c for c in all_of_it if c.get("less")]

    def _log_beside(self):
        """v2.88: the rolls of the D&D Beyond log made during this session, each with its state (ddb_log.compare); [] without a log."""
        if not callable(getattr(self.ctx, "ddb_rolls", None)):
            return []
        from . import ddb_log
        rolls, segs = self.ctx.ddb_rolls(), getattr(self, "segments", [])
        if not rolls or not segs:
            return []
        said, listed = ddb_log.spoken(segs), self._listed_for_the_log()
        rolls = [dict(r, who=self.ctx.ddb_who(r)) for r in rolls]
        seen = (len(rolls), hash(tuple(said)), hash(repr(listed)))
        if getattr(self, "_log_place", (None,))[0] != seen:   # v2.93: your list, with who and what kind, shows the place much surer than numbers alone
            length = max(float(s.get("end") or 0) for s in segs)
            self._log_place = (seen, ddb_log.place(rolls, said, length, listed), length)
        _seen, where, length = self._log_place
        if where is None:
            return []
        return ddb_log.compare(ddb_log.in_session(rolls, where["start"], length), said, listed)

    def _listed_for_the_log(self):
        """The rolls of the list as ddb_log.place wants them. The DM's have nobody here: an attack has its target as the
        person, and the log calls the DM otherwise than the list."""
        out = []
        for x in self.log_rows():
            total = x.get("damage") if x.get("kind") == "damage" else x.get("total")
            if x.get("kind") not in ("roll", "damage", "healing") or (total is None and not x.get("die")):
                continue
            kind = x["kind"] if x["kind"] != "roll" else x.get("check_kind") or ""
            out.append({"t": float(x["start"]), "total": total, "die": x.get("die"), "kind": kind, "who": "" if x.get("check_kind") == "dm_attack" or x.get("role") == "DM" else x.get("character") or x.get("player") or ""})
        return out

    def _from_the_log(self, dismissed):
        from . import ddb_log
        from .manual_roll import type_names
        try:
            beside = self._log_beside()
            return ddb_log.candidates(beside, getattr(self, "segments", []), dismissed, labels=type_names()) if beside else []
        except Exception:
            import logging
            logging.getLogger("localsessionkeeper").exception("D&D Beyond log beside the rolls")
            return []

    def _possible_rolls(self):
        open_one = getattr(self, "_possible_win", None)
        try:
            if open_one is not None and open_one.isVisible():
                open_one.refill(); open_one.raise_(); open_one.activateWindow(); return open_one
        except RuntimeError:
            pass
        win = PossibleRollsDialog(self); win.setAttribute(Qt.WA_DeleteOnClose, True)
        self._possible_win = win; win.show()
        return win

    def _open_asks(self):
        """v2.84 (N36): the asks with no answer in one list (Possible rolls → Asks with no answer…)."""
        open_one = getattr(self, "_asks_win", None)
        try:
            if open_one is not None and open_one.isVisible():
                open_one.refill(); open_one.raise_(); open_one.activateWindow(); return open_one
        except RuntimeError:
            pass
        win = OpenAsksDialog(self); win.setAttribute(Qt.WA_DeleteOnClose, True)
        self._asks_win = win; win.show()
        return win

    def _never_rolled(self, x):
        """v2.84 (N36): No roll with the reason "never rolled", without asking for the reason."""
        with self._one_step("Never rolled"):   # v2.84.1: Ctrl+Z took back the reason and left No roll
            self._set_choice(x["key"], "outcome", "none")
            self._set_choice(x["key"], "reason", "never rolled")
        self.overrides = self.ctx.overrides()
        for y in self.all_rows:
            if y["key"] == x["key"]:
                y["outcome"], y["manual"], y["reason"] = "none", True, "never rolled"
        self._fill(); self._save_log()
        from .activity_log import result
        result("Ask set to never rolled")

    def _accept_possible(self, cand):
        seg, guess = self._possible_guess(cand)
        if seg is None:
            from .notices import notify
            notify("That line is no longer in the transcript.", self); return
        self._add_roll(seg, guess=guess)

    def _possible_guess(self, cand):
        """-> (its line or None, what Add roll opens with)."""
        seg = next((s for s in getattr(self, "segments", []) if s.get("_edit_id") == cand.get("edit_id")), None)
        if seg is None:
            return None, {}
        # v2.73: Add roll opens with what the roll is believed to be, its number and the line's speaker
        who = ""
        if cand.get("speaker_id") and not cand.get("asked_back"):   # v2.84: asked by someone else: Who is left for you
            try:   # the speaker's character when they have one (stats are per character), else their name
                who = (self.ctx.lookup(cand["speaker_id"]) or ("",))[0] or ""
            except Exception:
                who = ""
            who = who or self.ctx.who(cand["speaker_id"])
        who = cand.get("who") or who   # v2.88: the D&D Beyond log knows whose roll it was
        guess = {k: v for k, v in (("check", cand.get("probably")), ("total", cand.get("number")), ("who", who)) if v}
        if cand.get("ddb"):
            guess.update({k: cand[k] for k in ("used", "adv", "nat") if cand.get(k)})   # v2.93: the weapon or spell, advantage, a natural 20 or 1
            guess["log_key"] = cand["key"]   # v2.91.1: once saved, that roll of the log is not offered again (_save_roll)
        if cand.get("second"):   # v2.121
            guess.pop("total", None)
            guess.update({k: cand[k] for k in ("adv", "nat", "outcome") if cand.get(k)})
            if cand.get("total") is not None:
                guess["damage" if cand.get("hurt") else "total"] = cand["total"]
            if cand.get("probably") == "DM attack" and not cand.get("who"):
                guess.pop("who", None)   # the line's speaker is the DM, not the one attacked
        if cand.get("unsaid"):
            from .unsaid_healing import note_for
            guess.update(estimated=True, target=guess.get("who", ""), used=cand.get("item", ""),
                         note=note_for(cand, lambda t: self.fmt_time(float(t))[:8]))
        if not guess.get("lines"):   # v2.124
            asked = next((s for s in self.segments if cand.get("trigger_text") and s.get("text") == cand["trigger_text"] and abs(float(s["start"]) - float(cand.get("trigger_start") or 0)) < 0.2), None)
            guess["lines"] = self._guess_lines(seg, guess.get("check"), asked, guess.get("used", ""), guess.get("who", ""))
        return seg, guess

    def _guess_lines(self, seg, kind, asked=None, used="", who=""):
        """v2.124: {part: line id} for a roll said on this line, read from the lines around it as the finder reads them for its own rolls: who asked, what it
        was for, the damage and what came of it. Shown to be checked in Add roll, never saved by itself."""
        from .context_clues import attack_result_lines
        from .manual_roll import LABELS, damage_said, family, manual_check
        fam = family(manual_check(kind)) if kind else "check"
        parts, dm, said = LABELS.get(fam, LABELS["check"]), self._dm_sids(), seg.get("speaker_id", "")
        out, a, b = {"roll": seg["_edit_id"]}, float(seg["start"]), float(seg["end"])
        near = [s for s in self.segments if a - 30 <= float(s["start"]) <= b + 30 and s is not seg]
        if parts.get("ask"):
            if asked is None:
                asked = next((s for s in reversed(near) if s.get("speaker_id") in dm and float(s["start"]) < a and re.search(r"\b(?:roll|make|give) (?:me |us )?(?:an? |your |for )", str(s.get("text") or ""), re.I)), None)
            if asked is not None and asked.get("speaker_id") in dm and asked is not seg:
                out["ask"] = asked["_edit_id"]
        if parts.get("intent") and said and said not in dm:
            line = intent_line(self.segments, [said], float(asked["start"]) if "ask" in out else a)
            if line is not None:
                out["intent"] = line["_edit_id"]
        last = b
        if parts.get("damage") and fam in ("attack", "dm_attack"):
            hurt = next((s for s in near if float(s["start"]) >= b - 0.05 and s.get("speaker_id") == said and re.search(r"\bdamage\b", str(s.get("text") or ""), re.I) and damage_said(s.get("text")) is not None), None)
            if hurt is not None:
                out["damage"] = [hurt["_edit_id"]]; last = float(hurt["end"])
        if parts.get("leap"):
            on = next((s for s in near if float(s["start"]) >= a and s.get("speaker_id") == said and matching_dice(s.get("text"))), None)
            if on is not None and any(r["by"] == "dice" for r in self.follow_rules(used, who or (self.ctx.lookup(said) or ("",))[0], seg, str(on.get("text") or ""))):   # v2.126: only what can
                out["leap"] = on["_edit_id"]
        if parts.get("result") and fam != "initiative":
            _word, lines = (attack_result_lines if fam in ("attack", "dm_attack", "damage") else result_lines)(self.segments, dm, last)
            if lines:
                out["result"] = lines[0]["_edit_id"]
        used = set()
        for k in ("roll", "damage", "leap", "ask", "result", "intent"):   # one line, one part
            v = out.get(k)
            if v is not None and (v[0] if isinstance(v, list) else v) in used:
                out.pop(k)
            elif v is not None:
                used.add(v[0] if isinstance(v, list) else v)
        return out

    def _dismiss_possible(self, cand):
        self._set_choice(cand["key"], "possible_dismissed", "1")

    def _sheets_note(self):
        from .notices import notify
        if self.sheets.toolTip():
            notify(self.sheets.toolTip(), self)

    def _show_keys(self):
        """v2.67: the explanation and the keys in a window of their own (F1 or ?)."""
        box = QMessageBox(self); box.setWindowTitle("Roll finder: keys and help")
        box.setText(KEYS_HELP + "\n\nSpace plays or pauses · Ctrl+F search rows · Ctrl+G go to a time · Ctrl+Z undo your last "
                    "choice · Ctrl+= / Ctrl+- text size · F1 or ? this window.\n\nSelect a row to see its details and the lines "
                    "around it on the right; correct a misheard line there and press Apply changes.")
        box.setWindowModality(Qt.NonModal); box.show()
        self._keys_box = box

    def changeEvent(self, event):
        """v2.45: coming back to this window after editing the transcript finds the rolls again (keeping your place)."""
        super().changeEvent(event)
        from PySide6.QtCore import QEvent
        if event.type() != QEvent.ActivationChange or not hasattr(self.ctx, "version"):
            return
        if not self.isActiveWindow():
            # v2.46: a line still being typed in the lines panel is kept as a change when you click away (it was lost
            # when the rolls were found again, without a word)
            editor = self.focusWidget()
            if self.ctx_table.state() == QAbstractItemView.EditingState and editor is not None and self.ctx_table.isAncestorOf(editor):
                from PySide6.QtWidgets import QAbstractItemDelegate
                self.ctx_table.commitData(editor)
                self.ctx_table.closeEditor(editor, QAbstractItemDelegate.NoHint)
            return
        if self.ctx.version() == getattr(self, "_seen_version", 0):
            return
        if self._edits or self._speaker_edits:
            msg = ("The transcript changed in the editor, and you have changes in the lines panel below that are not applied yet. "
                   "Press Apply changes (or select another row to drop them), then ↻ Look again.")
            self.status.setText(msg); self.banner.setText("⚠ " + msg); self.banner.show()
            return
        try:
            self._reload()
        except Exception:
            pass

    def showEvent(self, event):
        super().showEvent(event)
        self._refit_rows()

    def _set_small(self, on):
        self._small = on; self.progress.setVisible(not on); self.details_scroll.setMinimumHeight(44 if on else 110)
        for b, long, short in self._small_texts:
            b.setText(short if on else long)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._refit_rows()

    def _note_text(self, x):
        """v2.60: the whole Note of a row, flags in full (for hover and double-click)."""
        parts = [x["odd"]] if x.get("odd") else []
        parts += [FLAG + f for f in x.get("flags") or []]
        parts += ["Dealt with (you ticked ✓ or chose Re-rolled / Ignore / No roll): " + f for f in x.get("flags_done") or []]
        return "\n".join(parts + ["⚑ = something to check by listening. Nothing is changed or left out because of it. "
                                   "Tick ✓ when you have checked it and the flag stops counting."])

    def _double_clicked(self, r, c):
        """v2.46: double-click What was said to correct that line (in the editor, one Ctrl+Z undoes it); elsewhere go to it.
        v2.60: double-click a Note with a flag: the whole note in the yellow bar."""
        if c == C_NOTE and 0 <= r < len(self.shown) and (self.shown[r].get("flags") or self.shown[r].get("flags_done")):
            from .notices import notify
            notify(self._note_text(self.shown[r]).replace("\n", " · "), self)
            return
        if c == C_SAID and 0 <= r < len(self.shown) and getattr(self.ctx, "edit_line", None):
            if self._edits or self._speaker_edits:
                QMessageBox.information(self, "Edit line", "Apply or drop your changes in the lines panel first."); return
            if self.ctx.edit_line(self.shown[r]["edit_id"]):
                self._reload()
            return
        self._go(r)

    def _ctx_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        r = self.ctx_table.rowAt(pos.y())
        if not (0 <= r < len(getattr(self, "ctx_lines", []))):
            return
        seg = self.ctx_lines[r]
        menu = QMenu(self)
        add = menu.addAction("Add roll here…")
        play = menu.addAction("▶ Play this line")
        go = menu.addAction("Go to this line in editor")   # v2.57
        cur = self.shown[self.table.currentRow()] if 0 <= self.table.currentRow() < len(getattr(self, "shown", [])) else None
        scene = (cur.get("scene") or "") if cur else ""
        intent = menu.addAction("This line is what the roll is for") if scene.startswith("scene|") else None
        chosen = menu.exec(self.ctx_table.viewport().mapToGlobal(pos))
        if chosen is go and self.ctx.go_to:
            self.ctx.go_to(seg.get("_edit_id"))
        elif intent is not None and chosen is intent:
            self._set_field(scene.split("|", 1)[1], "intent", seg.get("_edit_id") or "")
        elif chosen is add:
            self._add_roll(seg)
        elif chosen is play and self.play:
            self.play(float(seg["start"]), float(seg["end"]))

    def _table_menu(self, pos):
        """v2.50: right-click a row: add a roll at its line, set the character's AC for this session, play, go to the line."""
        from PySide6.QtWidgets import QMenu
        r = self.table.rowAt(pos.y())
        if not (0 <= r < len(getattr(self, "shown", []))):
            return
        x = self.shown[r]
        seg = next((s for s in self.segments if s.get("_edit_id") == x["edit_id"]), None)
        who = (x.get("character") or x.get("target") or "") if x["type"] != "line" else ""
        menu = QMenu(self)
        many = self._selected_rows()
        bulk = {}
        if len(many) > 1:   # v2.61: several rows at once
            sub = menu.addMenu(f"The {len(many)} selected rows")
            bulk[sub.addAction("Set Target / by…")] = "target"
            bulk[sub.addAction("Set Who…")] = "who"
            bulk[sub.addAction("Set Asked for…")] = "check"   # v2.84
            bulk[sub.addAction("Set Used…")] = "used"
            for title, field, values in (("Pass / fail", "outcome", OUTCOMES), ("Adv / Dis", "adv", ADV)):
                more = sub.addMenu(title)
                for label, v in values:
                    if v != "ignore" and (v or field == "adv"):
                        bulk[more.addAction(label)] = (field, v or "-", label)
            bulk[sub.addAction("Ignore these numbers (not counted)")] = "ignore"
            bulk[sub.addAction("Tick ✓ Checked")] = "checked"
            bulk[sub.addAction("Take the ✓ off")] = "unchecked"
            two = [next((y for y in self.all_rows if y["key"] == z.get("main_key")), z) for z in many] if len(many) == 2 else []
            if len(two) == 2 and all(y["type"] == "roll" for y in two):   # v2.125
                bulk[sub.addAction("Merge: one roll, said twice")] = ("merge", two)
            sub.addSeparator()   # v2.65: group / ungroup (how the rows are shown; what counts does not change)
            bulk[sub.addAction("Group under the first selected row")] = "group"
            bulk[sub.addAction("Take out of their folders")] = "ungroup"
            menu.addSeparator()
        elif x["key"] in getattr(self, "_parent", {}) or (x["key"], "group_under") in self.overrides:
            if self.overrides.get((x["key"], "group_under")) == "-":   # v2.132
                bulk[menu.addAction("Put this row back in its folder")] = "back"
            else:
                bulk[menu.addAction("Take this row out of its folder")] = "ungroup"
            many = [x]
        if len(many) < 2 or many == [x]:
            this = next((y for y in self.all_rows if y["key"] == x.get("main_key")), x)
            for y in self.twins(this) if this["type"] == "roll" else ():   # v2.125
                if y["type"] == "roll":
                    at = f"{self.fmt_time(y['start'])[:8]}, {check_label(y['check'])} {read_as(y['result'] or {})}"
                    bulk[menu.addAction(f"Said again at {at}: merge the two")] = ("merge", [this, y])
                    bulk[menu.addAction(f"Not the same roll as {self.fmt_time(y['start'])[:8]}")] = ("not_same", [this, y])
            on = self.next_attack(x) if x["type"] != "taken" else None   # v2.126
            if on and on["row"]:
                at = f"{self.fmt_time(on['row']['start'])[:8]}, {read_as(on['row']['result'] or {}) or 'no number'}"
                bulk[menu.addAction(f"It set off the attack at {at}: put that in this folder")] = ("next", x)
                bulk[menu.addAction(f"It did not set off the attack at {self.fmt_time(on['row']['start'])[:8]}")] = ("no_next", x)
            elif on and on["line"]:
                bulk[menu.addAction(f"It set off another attack: add it at {self.fmt_time(on['line']['start'])[:8]}…")] = ("add_next", on)
        rare = QMenu("More", menu)   # v2.130: the ones used now and then
        no_intent = rare.addAction("This roll has no “What for” line") if x.get("role") == "intent" else None
        add = menu.addAction("Add roll here…") if seg else None
        added_key = self._own_key(x)   # v2.63: a roll you added (its folder row too). v2.127: also the row it replaced
        turn = self._initiative_of(x)   # v2.128
        edit_all = menu.addAction("Edit initiative…") if turn is not None else None
        edit_added = menu.addAction("Edit roll…") if added_key and turn is None else None
        drop_added = menu.addAction("Remove the roll you added…") if added_key else None
        # v2.63.1: any roll or folder the finder found can be edited in the same window; the note written from the details
        edit_found = (menu.addAction("Edit roll…") if not added_key and turn is None and (x["type"] == "roll" or x.get("main_key"))
                      and x["type"] != "taken" else None)
        write_note = rare.addAction("Write the note from the details") if (x["type"] == "roll" or x.get("main_key")) else None
        # v2.76 (N34): an ask with no number found: link the number said later
        link = menu.addAction("Link a number said later…") if open_ask(x) else None
        unlink = menu.addAction("Unlink the number said later") if x.get("linked_to") else None
        ac = rare.addAction(f"Set {who}'s AC for this session…") if who else None
        mine = self._ac_set(who) if who else None
        reset = rare.addAction(f"Remove the AC {mine} you set (use the sheet)") if mine else None
        fight = rare.addAction("Use the suggestions in this fight (Target / by, Result)") if x.get("side") else None
        why = {}
        if x["type"] == "roll" and x.get("outcome") in ("ignore", "none"):   # v2.56: why it is not counted
            sub = menu.addMenu("Why is it not counted?")
            for text in IGNORE_REASONS:
                a = sub.addAction(text)
                a.setCheckable(True)
                a.setChecked(x.get("reason") == text)
                why[a] = text
            sub.addSeparator()
            why[sub.addAction("Type a reason…")] = None
            if x.get("reason"):
                why[sub.addAction("No reason")] = ""
        menu.addSeparator()
        play = menu.addAction("▶ Play this row")
        again = rare.addAction("Play this row over and over (R)") if callable(getattr(self.ctx, "play_again", None)) else None
        go = menu.addAction("Go to line in editor")
        follow = None
        if callable(getattr(self.ctx, "follow", None)):   # v2.84 (#35)
            follow = rare.addAction("The editor and this list follow each other")
            follow.setCheckable(True); follow.setChecked(self._following)
            follow.setToolTip("On: selecting a row here selects its line in the editor, and the other way round.")
        edit = edit_all or edit_added or edit_found
        if edit is not None:   # first, and in bold
            edit.setText(edit.text() + "\tE"); menu.insertAction(menu.actions()[0], edit); menu.setDefaultAction(edit)
        if rare.actions():
            menu.addMenu(rare)
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen in bulk and bulk[chosen][0] in ("merge", "not_same"):
            (self._merge_ask if bulk[chosen][0] == "merge" else self.not_same)(*bulk[chosen][1])
        elif chosen in bulk and bulk[chosen][0] == "next":
            self.take_next(bulk[chosen][1])
        elif chosen in bulk and bulk[chosen][0] == "no_next":
            self.no_next(bulk[chosen][1])
        elif chosen in bulk and bulk[chosen][0] == "add_next":
            on = bulk[chosen][1]; self._add_roll(on["line"], guess=self.next_guess(on))
        elif chosen in bulk:
            self._bulk(many, bulk[chosen])
        elif chosen is add:
            self._add_roll(seg)
        elif edit_all is not None and chosen is edit_all:
            self.open_initiative(x)
        elif edit_added is not None and chosen is edit_added:
            self._edit_row(x)
        elif drop_added is not None and chosen is drop_added:
            self._remove_added(added_key)
        elif edit_found is not None and chosen is edit_found:
            self._edit_row(x)
        elif write_note is not None and chosen is write_note:
            self._write_note_for(x)
        elif link is not None and chosen is link:
            self._link_later(x)
        elif unlink is not None and chosen is unlink:
            self._unlink_later(x)
        elif chosen is ac:
            self._set_ac(who)
        elif chosen is reset:
            self._set_field(f"ac|{who}", "ac", "")
        elif chosen is fight:
            self._use_fight_suggestions(x)
        elif no_intent is not None and chosen is no_intent:
            self._set_field(x["key"].split("|", 1)[1], "intent", "-")
        elif chosen in why:
            self._set_reason(x, why[chosen])
        elif chosen is play:
            self._play_row_audio(r)
        elif again is not None and chosen is again:
            self._play_over(r)
        elif follow is not None and chosen is follow:
            self._set_following(chosen.isChecked())
        elif chosen is go:
            self._go(r)

    def _selected_rows(self):
        """v2.61: the rows selected in the table (shown ones), in table order."""
        try:
            idx = sorted({ix.row() for ix in self.table.selectionModel().selectedRows()})
        except Exception:
            idx = []
        return [self.shown[i] for i in idx if 0 <= i < len(self.shown) and not self.table.isRowHidden(i)]

    def _bulk_rows(self, rows, field):
        """v2.84: [(row key, already answered)] the choice goes on: the rows it fits; a folder's row stands for its roll (for
        Target / by: for every row of the attack)."""
        by_key = {y["key"]: y for y in self.all_rows}
        out, saved, asks = {}, dict(self.ctx.overrides()), getattr(self, "_carried", {})   # v2.84.1: as saved now, also under the row's ask
        for x in rows:
            if field == "target" and x.get("attack"):
                found = [by_key[k] for k in x.get("member_keys") or [] if k in by_key]
            else:
                found = [by_key.get(x["main_key"], x)] if x.get("main_key") else [x]
            for y in found:
                roll = y["type"] == "roll"
                fits = {"target": y.get("side") or y.get("against_row") or x.get("attack"), "who": y["type"] in ("roll", "taken"),
                        "ignore": roll, "outcome": roll and y["kind"] == "roll",
                        "adv": roll and y["kind"] == "roll" and not y.get("dm_attack"), "check": roll,
                        "used": roll and not y.get("dm_attack") and (y["kind"] in ("damage", "healing") or (
                            y["key"] == y["key0"] and y["check"][0] in ("attack", "spell_attack", "unknown", "damage")))}[field]
                if fits:
                    f = "outcome" if field == "ignore" else field
                    out[y["key"]] = bool(y.get("checked") or saved.get((y["key"], f)) or saved.get((asks.get(y["key"]), f)))
        return list(out.items())

    def _bulk(self, rows, what):
        """v2.61: one choice on several rows at once (each kept as your choice, as when set one by one). v2.84: Asked for, Used,
        Pass / fail and Adv / Dis too; rows already answered are left as they are unless only those are selected; one
        Ctrl+Z takes all of it back."""
        from .notices import notify
        ask = {"target": ("Target / by", "Target / by (what they hit, or the creature that attacked):", lambda: self._target_names),
               "who": ("Who", "Who rolled:", self._who_names), "check": ("Asked for", "What was rolled:", lambda: self._fill_choices),
               "used": ("Used", "The weapon, spell or feature used:", lambda: self._used_names(rows))}
        if what in ask or what == "ignore" or isinstance(what, tuple):
            if what in ask:
                name, label, names = ask[what]
                text, ok = QInputDialog.getItem(self, "Several rows", label, [""] + list(names()), 0, what != "check")
                if not ok:
                    return
                field, value = what, text.strip()
                shown = value or "(blank)"
            elif what == "ignore":
                name, field, value, shown = "Pass / fail", "ignore", "ignore", "Ignore this number"
            else:
                (field, value, shown), name = what, {"outcome": "Pass / fail", "adv": "Adv / Dis"}[what[0]]
            keys, left = leave_answered(self._bulk_rows(rows, field))
            f = "outcome" if field == "ignore" else field
            with self._one_step(f"{name} on {len(keys)} row(s)"), self._together():
                for k in keys:
                    self._set_choice(k, f, value)
                    if f == "outcome":
                        self._set_choice(k, "reason", "")
            came_out.choices("Several rolls changed", {(k, f): value for k in keys}, dict(self.ctx.overrides()))
            self._rebuild()
            from .activity_log import result
            result("Several rows", name, f"{len(keys)} changed", f"{left} left alone")
            notify((f"{name} set to “{shown}” on {len(keys)} row(s)." if keys else f"{name} does not apply to these rows.")
                   + (f" {left} already answered left as they were (select only those to change them)." if left else "")
                   + (" Ctrl+Z takes it back." if keys else ""), self)
        elif what in ("checked", "unchecked"):
            todo = []
            for x in rows:
                todo += [y for y in self._with_rows_under(x) if y not in todo]
            self._set_checked(todo, what == "checked")
        elif what == "back":
            with self._one_step("a row back in its folder"):
                for x in rows:
                    self._set_choice(x["key"], "group_under", "")
            self._rebuild()
        elif what in ("group", "ungroup"):
            # v2.65: rows put in (or taken out of) a folder by you. Only how they are shown: every number still counts as
            # before (Ignore one said twice). Kept as your choice ("group_under"; "-" = out of any folder).
            head = rows[0]
            head_key = head.get("scene") if head.get("scene") and head["type"] != "line" and head.get("scene") != head["key"] else head["key"]
            n = 0
            with self._one_step("the folder of several rows"):
                for x in (rows[1:] if what == "group" else rows):
                    if what == "group" and x["key"] != head_key:
                        self._set_choice(x["key"], "group_under", head_key); n += 1
                    elif what == "ungroup":
                        self._set_choice(x["key"], "group_under", "-"); n += 1
            self.overrides = self.ctx.overrides()
            self._expanded.add(head_key)
            self._fill()
            notify((f"{n} row(s) put under the row at {self.fmt_time(head['start'])[:8]}." if what == "group" else
                    f"{n} row(s) taken out of their folder.") + " Only how they are shown: what counts is unchanged. "
                   "Your changes… undoes it.", self)

    def _used_names(self, rows):
        """The weapons and spells on the sheets of the selected rows' characters."""
        out = []
        for x in rows:
            summary = x.get("summary") or {}
            out += [w["name"] for w in summary.get("weapons") or []] + list(summary.get("spells") or [])
        return sorted(dict.fromkeys(out))

    # ---- v2.84 (#35): the editor and this list follow each other ----
    def _set_following(self, on):
        from .window_state import set_value
        self._following = bool(on)
        set_value("roll_finder/follow_editor", "true" if on else "false")
        if on:
            self._follow_timer.start()

    def _follow_row(self):
        """The selected row's line selected in the editor (this window stays in front)."""
        i = self.table.currentRow()
        if self._following and 0 <= i < len(self.shown) and self.shown[i].get("edit_id"):
            self.ctx.follow(self.shown[i]["edit_id"])

    def editor_line_changed(self, edit_id):
        """Called by the editor when another line is selected there."""
        if self._following and edit_id:
            self._editor_eid = edit_id
            self._editor_timer.start()

    def _follow_line(self):
        """The row of the editor's line, or the nearest one within a minute. Nothing moves while corrections wait for Apply."""
        eid, rows = self._editor_eid, self.shown
        i = self.table.currentRow()
        if self._edits or self._speaker_edits or not rows or (0 <= i < len(rows) and rows[i].get("edit_id") == eid):
            return
        k = next((k for k, x in enumerate(rows) if x.get("edit_id") == eid and x["type"] != "line"), None)
        if k is None:
            seg = next((s for s in self.segments if s.get("_edit_id") == eid), None)
            open_rows = [k for k in range(len(rows)) if not self.table.isRowHidden(k)]
            if seg is None or not open_rows:
                return
            k = min(open_rows, key=lambda k: abs(float(rows[k]["start"]) - float(seg["start"])))
            if abs(float(rows[k]["start"]) - float(seg["start"])) > 60:
                return
        p = self._parent.get(rows[k]["key"])
        if p and p not in self._expanded:
            self._expanded.add(p); self._apply_groups()
        self._from_editor = True
        try:
            self.table.setCurrentCell(k, C_TIME)
            self.table.scrollToItem(self.table.item(k, C_TIME), QAbstractItemView.PositionAtCenter)
        finally:
            self._from_editor = False

    # ---- v2.84 (#36): listening ----
    def _play_over(self, i):
        """The row with two seconds before it, again and again until paused (Space) or another row is played."""
        if 0 <= i < len(self.shown) and callable(getattr(self.ctx, "play_again", None)):
            self._playing_row = i
            self.ctx.play_again(max(0.0, float(self.shown[i]["start"]) - 2.0), float(self.shown[i]["end"]))

    def _speed(self, step):
        if callable(getattr(self.ctx, "speed", None)):
            from .notices import notify
            notify(f"Playback speed {self.ctx.speed(step):.2f}x (the editor's speed too).", self)

    # ---- v2.126: attacks that set off another one (follow_on: the books, the sheet and what was said) ----
    def _leap_of(self, e, main, k0, hk, members, first_t, last):
        """-> (the line that set off another attack or None, why)."""
        from . import follow_on
        sids, used = self._sids_of(main), main.get("used") or ""
        dice = [d for y in members if y["type"] == "roll" and y["kind"] == "damage" and y.get("outcome") != "ignore" for d in (y.get("result") or {}).get("dice") or ()]
        seg = next((s for s in self.segments if s.get("speaker_id") in sids and first_t <= float(s["start"]) <= last + 30 and matching_dice(s.get("text"))), None)
        rules = follow_on.rules(used, main.get("summary"), self.spells, "" if used else self._said_before(sids, first_t) + " " + str((seg or {}).get("text") or ""))
        lid = e.get("leap_eid") or self.overrides.get((k0, "leap_line"))
        if lid:
            return next((s for s in self.segments if s.get("_edit_id") == lid), None), "chosen by you" + (f": {follow_on.why(rules[0], dice)}" if rules else "")
        # only known from the sheet: the damage dice must be that spell's too
        rule = next((r for r in rules if r["by"] == "dice" and (r["sure"] or follow_on.slot_level(r, dice))), None)
        if rule is None:
            return None, ""
        depth, up = 0, self.overrides.get((hk, "group_under"))
        while up and up != "-" and depth < 10:   # it is itself the second target of one: how often was that already?
            depth, up = depth + 1, self.overrides.get((up, "group_under"))
        times = follow_on.most(rule, dice)
        if depth and depth >= (times or 9):
            return None, ""
        if seg is not None and not used:
            main["used_suggest"] = rule["name"]
        return seg, "guessed. " + follow_on.why(rule, dice)

    def _said_before(self, sids, t):
        return " ".join(str(s.get("text") or "") for s in self.segments if s.get("speaker_id") in sids and t - 40 <= float(s["start"]) <= t + 5)

    def follow_rules(self, used, who, seg=None, more=""):
        """What an attack made with this, by this person, on this line can set off (follow_on.rules)."""
        from . import follow_on
        said = self._said_before({seg.get("speaker_id")}, float(seg["start"])) + " " + more if seg is not None and not used else ""
        try:
            sheet = self.ctx.sheet_for(who)[0] if who else None
        except Exception:
            sheet = None
        return follow_on.rules(used, sheet, getattr(self, "spells", {}), said)

    def next_attack(self, x):
        """The attack an attack's folder set off, when it is not in that folder yet: {"rule", "leap", "main", "head", "row" or None, "line" or None}, else None.
        row: an attack that was found; line: where it seems to be said when there is no row for it."""
        from . import follow_on
        main, head = self._folder_main(x)
        leap = next((y for y in self.all_rows if head is not None and y.get("scene") == head["key"] and y.get("role") == "leap"), None)
        if leap is None or self.overrides.get((main["key0"], "leap_next")) == "-":
            return None
        parent, t = self._grouped(self.all_rows)[1], leap["start"]
        attack = lambda y: y["type"] == "roll" and y["kind"] == "roll" and not y["dm_attack"] and y["check"][0] in ("attack", "spell_attack") and y.get("outcome") not in ("ignore", "none", "reroll")
        top = lambda y: y["scene"] if y.get("scene") else y["key"]
        same = lambda y: (y.get("character") or y.get("player") or "") == (main.get("character") or main.get("player") or "")
        others = sorted((y for y in self.all_rows if attack(y) and same(y) and top(y) != head["key"]), key=lambda y: y["start"])
        if any(parent.get(top(y)) == head["key"] for y in others):
            return None
        rules = self._rules_of(main)
        out = {"rule": rules[0]["name"] if rules else "", "leap": leap, "main": main, "head": head, "line": None,
               "row": next((y for y in others if t <= y["start"] <= t + follow_on.WITHIN and not parent.get(top(y))), None)}
        if out["row"] is None:
            sids, taken = self._sids_of(main), {y.get("edit_id") for y in self.all_rows if y["type"] == "roll" and y.get("result")}
            out["line"] = next((s for s in self.segments if s.get("speaker_id") in sids and leap["end"] - 0.1 <= float(s["start"]) <= t + follow_on.WITHIN and s.get("_edit_id") not in taken
                                and any(r.get("kind") != "damage" and r.get("total") is not None for r in read_results(str(s.get("text") or "")))), None)
        return out

    def _rules_of(self, main):
        from . import follow_on
        used = main.get("used") or main.get("used_suggest") or ""
        return follow_on.rules(used, main.get("summary"), self.spells, "" if used else self._said_before(self._sids_of(main), main["start"]))

    def take_next(self, x):
        """The attack it set off goes in its folder, made with the same spell or weapon. One Ctrl+Z takes it back. -> the folder's key"""
        n = self.next_attack(x)
        if n is None or n["row"] is None:
            raise ValueError("Its next attack is not on the list any more.")
        y = n["row"]; head = n["head"]["key"]
        with self._one_step("an attack that set off another"), self._together():
            self._set_choice(y.get("scene") or y["key"], "group_under", head)
            for z in (n["main"], y):
                if n["rule"] and not z.get("used"):
                    self._set_choice(z["key0"], "used", n["rule"])
        self._expanded.add(head); self._rebuild()
        return head

    def next_guess(self, n):
        """What Add roll opens with for an attack that was set off and has no row yet."""
        main, seg = n["main"], n["line"]
        who = main.get("character") or main.get("player") or ""
        read = next((r for r in read_results(str(seg.get("text") or "")) if r.get("kind") != "damage" and r.get("total") is not None), {})
        name, _seg = target_from(self, seg, main)
        return {k: v for k, v in {"check": check_label(main["check"]), "who": who, "used": main.get("used") or n["rule"], "total": read.get("total"), "target": name,
                                  "lines": self._guess_lines(seg, check_label(main["check"]), None, n["rule"], who)}.items() if v}

    def no_next(self, x):
        """That attack is another one: not asked about again."""
        with self._one_step("no next attack"):
            self._set_choice(self._folder_main(x)[0]["key0"], "leap_next", "-")
        self.overrides = self.ctx.overrides()

    # ---- v2.125: one roll that was said twice ----
    def twins(self, x):
        """The rows that may be this roll said again (roll_table), without those you called rolls of their own."""
        from .roll_table import table
        now = (id(self.all_rows), self.ctx.overrides())
        if getattr(self, "_table_as", None) != now:
            self._table, self._table_as = {r["key"]: r for r in table(self.log_rows())}, now
        own = {o for (k, f), v in self.overrides.items() if f == "not_same" and v for o in ((v,) if k == x["key"] else (k,) if v == x["key"] else ())}
        by_key = {y["key"]: y for y in self.all_rows}
        return [by_key[k] for k in (self._table.get(x["key"]) or {}).get("same", ()) if k in by_key and k not in own]

    def _fuller(self, a, b):
        """(the row to keep, the one said again): the one with a number, then the one with more filled in, then the later one (the answer usually comes last)."""
        def full(x):
            r = x.get("result") or {}
            return (r.get("total") is not None or r.get("nat") is not None, bool(x["event"].get("added_key")), sum(bool(v) for v in (x.get("vs"), x.get("effect"), x.get("used"), x.get("manual"), x.get("check_set"), r.get("bonus") is not None)), x["start"])
        return (a, b) if full(a) >= full(b) else (b, a)

    def merge_rolls(self, keep, again):
        """Two rows that are one roll said twice: keep stays and counts, with what only the other one had; again is no longer counted and is kept in
        keep's folder as the evidence. One Ctrl+Z takes all of it back. ValueError when they cannot be one."""
        if keep is again or keep["type"] != "roll" or again["type"] != "roll":
            raise ValueError("Only two rolls can be merged (damage taken that was only found cannot).")
        if (keep["kind"] == "damage") != (again["kind"] == "damage"):
            raise ValueError("One is a roll and the other is damage: put one in the folder of the other instead.")
        when = self.fmt_time(keep["start"])[:8]
        _o, parent, children = self._grouped(self.all_rows)
        by_key = {y["key"]: y for y in self.all_rows}
        head = lambda x: x["scene"] if x.get("scene") in by_key and by_key[x["scene"]].get("role") == "check" and by_key[x["scene"]].get("main_key") == x["key"] else x["key"]
        mine, theirs = head(keep), head(again)
        with self._one_step("two rolls merged"), self._together():
            fill = []
            if not (keep["character"] or keep["player"]) and (again["character"] or again["player"]):
                fill.append((keep["key"], "who", again["character"] or again["player"]))
            if keep["kind"] == "roll" and not keep.get("outcome") and again.get("outcome") in ("pass", "fail"):
                fill.append((keep["key"], "outcome", again["outcome"]))
            if keep["check"][0] == "unknown" and again["check"][0] != "unknown" and check_from_label(check_label(again["check"])):
                fill.append((keep["key0"], "check", check_label(again["check"])))
            fill += [(keep["key"], f, again[k]) for f, k in (("target", "vs"), ("effect", "effect"), ("used", "used")) if again.get(k) and not keep.get(k)]
            if not keep.get("adv") and again.get("adv") in ("adv", "dis") and keep["kind"] == "roll" and not keep["dm_attack"]:
                fill.append((keep["key"], "adv", again["adv"]))
            for k, f, v in fill:
                self._set_choice(k, f, v)
            gone = [again]
            if theirs != again["key"]:   # the same damage said again with it
                total = lambda y: damage_total(y["result"]) if y.get("kind") == "damage" and y.get("result") else None
                have = {total(y) for y in self._descend(by_key[mine], children)} - {None}
                gone += [y for y in self._descend(by_key[theirs], children) if y is not again and total(y) is not None and total(y) in have]
            for y in gone:
                self._set_choice(y["key"], "outcome", "ignore")
                self._set_choice(y["key"], "reason", f"the same roll as {when}")
                self._set_choice(y["key"], "checked", "1")
            if parent.get(theirs) != mine and theirs != mine and parent.get(mine) != theirs:
                self._set_choice(theirs, "group_under", mine)
        came_out.choices("Rolls merged", {**{(k, f): v for k, f, v in fill}, **{(y["key"], "outcome"): "ignore" for y in gone}}, dict(self.ctx.overrides()))
        self._expanded.add(mine)
        self._rebuild()

    def not_same(self, a, b):
        """They are two rolls: not asked about again."""
        with self._one_step("two rolls of their own"):
            self._set_choice(a["key"], "not_same", b["key"])
        self.overrides = self.ctx.overrides()

    def _merge_ask(self, a, b):
        from .notices import notify
        keep, again = self._fuller(a, b)
        try:
            self.merge_rolls(keep, again)
        except ValueError as exc:
            notify(str(exc), self); return
        notify(f"Merged: the roll at {self.fmt_time(keep['start'])[:8]} counts; {self.fmt_time(again['start'])[:8]} is in its folder as said again. Ctrl+Z takes it back.", self)

    def _ignored_note(self, x):
        """v2.57: a short note each time a row is set to Ignore this number, so one set by accident is noticed."""
        from .notices import notify
        if x is not None:
            notify(f"Ignored the number at {self.fmt_time(x['start'])[:8]}: not counted. To undo, choose another Pass / fail "
                   "or use Your changes….", self)

    def _set_reason(self, x, reason):
        """v2.56: why a row set to Ignore this number / No roll is not counted (kept with your choices, shown in the Note
        and in the answers file). None asks for it."""
        if reason is None:
            reason, ok = QInputDialog.getText(self, "Why is it not counted?", "Reason (optional):", text=x.get("reason", ""))
            if not ok:
                return
            reason = reason.strip()
        with self._one_step("the reason"):
            self._set_choice(x["key"], "reason", reason)
        self.overrides = self.ctx.overrides()
        for y in self.all_rows:
            if y["key"] == x["key"]:
                y["reason"] = reason
        self._fill()
        self._save_log()

    def _set_ac(self, who):
        current = self._ac_set(who) or 0
        value, ok = QInputDialog.getInt(self, "Set AC", f"{who}'s AC in this session.\n0 = use the sheet and what was said.\n"
                                        "Shield is still added when cast.", current, 0, 40)
        if not ok:
            return
        with self._one_step(f"the AC of {who}"):
            self.ctx.set_override(f"ac|{who}", "ac", str(value) if value else "")
        self._reload()

    def add_roll_at(self, edit_id, selected=None):
        """v2.62: Add roll here for a line chosen in the editor (Mark roll at line…). v2.63: selected: the lines selected
        in the editor, which fill the Asked / Roll / Damage / Result lists."""
        seg = next((s for s in self.segments if s.get("_edit_id") == edit_id), None)
        if seg is None:
            from .notices import notify
            notify("That line is not in the roll finder's copy of the transcript yet: press ↻ Look again, then try again.", self)
            return
        self._add_roll(seg, selected=selected)   # v2.63.1: the row is selected once the window is saved

    def select_line(self, edit_id):
        """v2.62: select the row of this line (or the nearest row in time), opening its folder."""
        from .notices import notify
        seg = next((s for s in self.segments if s.get("_edit_id") == edit_id), None)
        rows = [x for x in self.all_rows if x["type"] in ("roll", "taken", "line")]
        if seg is None or not rows:
            return
        x = next((y for y in rows if y.get("edit_id") == edit_id and y["type"] != "line"), None)
        if x is None:
            x = min(rows, key=lambda y: abs(float(y["start"]) - float(seg["start"])))
            notify(f"No roll on that line; the nearest row is at {self.fmt_time(float(x['start']))[:8]}.", self)
        if x not in self.shown:
            self.show_filter.setCurrentIndex(max(0, self.show_filter.findData("all")))
        p = self._parent.get(x["key"])
        if p:
            self._expanded.add(p); self._apply_groups()
        i = next((i for i, y in enumerate(self.shown) if y["key"] == x["key"]), None)
        if i is not None:
            self.table.setCurrentCell(i, C_TIME)
            self.table.scrollToItem(self.table.item(i, C_TIME), QAbstractItemView.PositionAtCenter)
        if not self.for_phone:   # v2.122: worked on from the phone page: it is not shown here
            self.showNormal(); self.raise_(); self.activateWindow()

    def _found_row_at(self, eid):
        """v2.63: the finder's own row with a number on this line (not one you added), or None."""
        return next((x for x in getattr(self, "all_rows", []) if x["type"] == "roll" and not x["event"].get("added_key")
                     and x.get("edit_id") == eid and x.get("result")), None)

    def _prefill_from(self, x):
        """v2.63: the Add roll window filled in from a row the finder found on the same line."""
        r = x.get("result") or {}
        a = {"check": "DM attack" if x["dm_attack"] else check_label(x["check"]),
             "who": x.get("character") or x.get("player") or "", "adv": x.get("adv") or "",
             "outcome": x.get("outcome") if x.get("outcome") in ("pass", "fail") else "",
             "target": x.get("vs") or x["event"].get("versus") or "", "effect": x.get("effect") or "", "used": x.get("used") or "", "nat": r.get("nat")}
        if x["kind"] == "damage" and x["dm_attack"]:
            a["damage"] = damage_total(r)
        elif x["kind"] == "damage":
            a.update(check="Damage", total=damage_total(r))
        else:
            a["total"] = r.get("total")
        return a

    def _attacks_before(self, t, window=900.0):
        """v2.63: the attack folders in the 15 minutes before t, newest first: (label, attack's start) for Belongs to."""
        heads = [h for h in getattr(self, "all_rows", []) if h.get("attack") and t - window <= float(h["start"]) <= t + 1]
        return [(f"{self.fmt_time(float(h['start']))[:8]}  {h.get('who') or '?'}: {h.get('text', '')[:60]}", h["event"]["start"])
                for h in sorted(heads, key=lambda h: -float(h["start"]))]

    def _roll_types(self):
        try:
            return list(self.ctx.roll_types()) if hasattr(self.ctx, "roll_types") else []
        except Exception:
            return []

    def _editor_seg(self):
        """v2.63.1: the line selected in the editor (the roll finder's copy read again first if the transcript changed)."""
        eid = self.ctx.editor_line() if hasattr(self.ctx, "editor_line") else None
        if not eid:
            return None
        if hasattr(self.ctx, "version") and self.ctx.version() != getattr(self, "_seen_version", None):
            self._reload()
        return next((s for s in self.segments if s.get("_edit_id") == eid), None)

    def _lines_now(self, t):
        from .manual_roll import lines_near
        if hasattr(self.ctx, "version") and self.ctx.version() != getattr(self, "_seen_version", None):
            self._reload()
        return lines_near(self.segments, t)

    def _ac_for(self, who):
        try:
            return (self.ctx.sheet_for(who)[0] or {}).get("ac_estimate") if who else None
        except Exception:
            return None

    def _folder_main(self, x):
        """v2.63.1: the roll a row stands for: a folder row's main roll, a row in a folder that folder's main roll."""
        by_key = {y["key"]: y for y in getattr(self, "all_rows", [])}
        head = x if x.get("main_key") else by_key.get(x.get("scene") or "")
        if head is not None and head.get("main_key"):
            return by_key.get(head["main_key"], x), head
        return x, None

    def _edit_prefill(self, main, head):
        """v2.63.1: the window filled in from a folder the finder found: its numbers, choices and lines."""
        a = self._prefill_from(main)
        kids = [y for y in self.all_rows if head is not None and y.get("scene") == head["key"] and y is not head]
        lines = {"roll": main.get("edit_id")}
        for y in kids:
            role = y.get("role")
            if y["type"] == "line" and role in ("intent", "ask", "result", "target", "leap") and y.get("edit_id"):
                lines[role] = y["edit_id"]
        dmg = [y for y in kids if y["type"] == "roll" and y["kind"] == "damage" and y.get("result")]
        if dmg:
            lines["damage"] = [y["edit_id"] for y in dmg][-2:]
            a["damage"] = damage_total(dmg[-1]["result"])
            if dmg[-1].get("effect"):
                a["effect"] = dmg[-1]["effect"]
        a["lines"] = lines
        mine = self.overrides.get((main["key0"], "note"))
        if mine:
            a["note"] = mine
        return a

    def _edit_row(self, x):
        """v2.127: the one Edit: the roll of yours this row belongs to (or was replaced by), else the finder's own roll."""
        if self._initiative_of(x) is not None:
            return self.open_initiative(x)   # v2.128: everybody's in one table
        key, line_of = self._own_key(x), lambda eid: next((s for s in self.segments if eid and s.get("_edit_id") == eid), None)
        if key and key in self._added:
            a = self._added[key]
            self._add_roll(line_of(a.get("edit_id")) or line_of(x.get("edit_id")) or {"start": a.get("start", 0), "end": a.get("end", 0),
                           "text": a.get("text", ""), "_edit_id": a.get("edit_id")}, key=key)
            return
        main, _h = self._folder_main(x)
        line = line_of(main.get("edit_id")) or line_of(x.get("edit_id"))
        if line is not None:
            self._add_roll(line, edit_row=x)

    # ---- v2.128: everybody's initiative in one table ----
    def _initiative_of(self, x):
        """The fight's initiative this row belongs to (its folder, a number, the ask), or None."""
        key = x.get("key") if x.get("role") == "initiative" else x.get("ask_group") or (x.get("group_parent") or "").partition("|")[2]
        head = next((y for y in self.all_rows if y.get("role") == "initiative" and y["key"] == key), None)
        return head

    def initiative_table(self, x=None, seg=None):
        """What the table opens with: the party and the creatures, each with the number that counts, and the numbers nobody has."""
        head = self._initiative_of(x) if x is not None else None
        if head is None and seg is not None:
            t = float(seg["start"])
            head = next((y for y in self.all_rows if y.get("role") == "initiative" and y["start"] - 30 <= t <= y["end"] + 60), None)
        group = head["group"] if head else {"rows": [], "counted": [], "others": [], "asks": []}
        t0, t1 = (head["start"], head["end"]) if head else (float(seg["start"]), float(seg["end"]))
        calls = [s for s in self.segments if t0 - 60 <= float(s["start"]) <= t1 and initiative.is_call(s.get("text"))]
        ask = next((r["_edit_id"] for r in calls), "")
        rows, names = [], set()
        for y in group["counted"]:
            r, e = y.get("result") or {}, y["event"]
            who = y.get("character") or y.get("player") or y.get("npc") or ""
            names.add(who.casefold())
            rows.append({"key": y["key"], "name": who, "total": r.get("total"), "nat": r.get("nat"), "adv": y.get("adv") or "", "line": r.get("edit_id") or "", "npc": bool(y.get("npc") or e.get("npc")), "first": bool(y.get("goes_first"))})
            ask = ask or ("" if e.get("unasked") else e.get("edit_id") or "")
        rows += [{"name": p} for p in self._present(t0) if p.casefold() not in names]
        dm = self._dm_names()
        for r in rows:   # the DM's own number: a creature's, not named yet
            if r["name"] in dm:
                r.update(name="", npc=True, was=r["name"])
        rows += [{"key": f"place:{p['name']}", "name": p["name"], "npc": True, "after": p["after"], "group": bool(p.get("group")), "joined": p.get("joined")} for p in group.get("places") or []]
        rows.sort(key=lambda r: (bool(r.get("npc")), r["name"].casefold()))
        taken = {r["line"] for r in rows if r.get("line")}
        found = [(y["event"], y) for y in group["others"] if y.get("initiative_other")]
        by_id = {s.get("_edit_id"): s for s in self.segments}
        heard = [(by_id[y["edit_id"]], initiative.number(y), (y["result"] or {}).get("nat")) for _e, y in found if y.get("edit_id") in by_id and y["edit_id"] not in taken]
        known = taken | {s["_edit_id"] for s, _n, _nat in heard} | {y.get("edit_id") for y in group["others"] if not y.get("initiative_other")}   # not one said again
        heard += initiative.heard(self.segments, t0 - 2, t1 + 90, known)
        from .manual_roll import lines_for_window
        chosen = [ask] + [r.get("line") for r in rows]
        lines = lines_for_window([s for s in self.segments if t0 - 120 <= float(s["start"]) <= t1 + 180 or s.get("_edit_id") in chosen], t0, chosen, 120, t1 - t0 + 180)
        return {"title": "Initiative" + (f", fight {head['fight']}" if head else ""), "perhaps": [{"name": c["name"], "group": c["group"], "joined": c["first"], "why": c["why"]} for c in group.get("perhaps") or []], "ask": ask, "rows": rows, "heard": sorted(heard, key=lambda h: float(h[0]["start"])),
                "lines": lines, "targets": list(getattr(self, "_target_names", [])), "near": ask or (seg or {}).get("_edit_id") or "", "dex": self._dex_of, "called": (group.get("how") or {}).get("called") or (lambda name: None), "group": head["key"] if head else ""}

    def open_initiative(self, x=None, seg=None):
        from .initiative_dialog import InitiativeDialog
        was = getattr(self, "_initiative_dlg", None)
        try:
            if was is not None and was.isVisible():
                was.raise_(); was.activateWindow(); return was
        except RuntimeError:
            pass
        table = self.initiative_table(x, seg)
        dlg = InitiativeDialog(self, table); dlg.setModal(False); dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.accepted.connect(lambda: self.save_initiative(table, dlg.values()))
        self._initiative_dlg = dlg; dlg.show(); dlg.raise_(); dlg.activateWindow()
        return dlg

    def _down_at(self, who, t, key=None):
        """v2.132: the death saves of somebody who is down at a time: "1 passed, 2 failed (2 from damage while down)", or "" when they are up."""
        from .death_saves import death_saves, tally
        if not who:
            return ""
        mine = {x["key"] for x in self._own_rows(key)} if key else set()
        rows = [r for r in self.log_rows() if float(r["start"]) < t - 0.5 and r.get("key") not in mine]
        f = next((f for f in reversed(death_saves(rows)) if f["who"].casefold() == who.casefold()), None)
        return "" if f is None or f["ended"] or t - f["start"] > 1800 else tally(f)

    def _next_added(self):
        return f"added|{1 + max([int(m) for (k, _f) in self.ctx.overrides() for m in re.findall(r'added[|]([0-9]+)', str(k))] or [0])}"

    def save_initiative(self, table, now):
        """The table as saved: a number you left as it was stays the finder's (ticked), one you changed or gave is a roll of yours."""
        import json
        by_key, was = {y["key"]: y for y in self.all_rows}, {r.get("key"): r for r in table["rows"] if r.get("key")}
        by_id = {s.get("_edit_id"): s for s in self.segments}
        spare = [y for y in self.all_rows if y.get("initiative_other") and not y["event"].get("added_key")]
        given = 0
        places = [{"name": r["name"], "after": r["after"], "group": bool(r.get("group")), **({"joined": r["joined"]} if r.get("joined") else {})} for r in now["rows"] if r.get("npc") and r["name"] and r["total"] is None and not r["nat"] and r.get("after") is not None]
        with self._one_step("the initiative of a fight"):
            if table.get("group") and (places or any(str(r.get("key")).startswith("place:") for r in table["rows"])):
                self._set_choice(table["group"], "places", json.dumps(places, ensure_ascii=False) if places else "[]")
            for r in now["rows"]:
                if str(r["key"]).startswith("place:"):
                    r = dict(r, key="")
                if r["key"] and not r["name"] and (was.get(r["key"]) or {}).get("was"):
                    continue   # the DM's number, still without a name: left as it is
                x, old = by_key.get(r["key"]), was.get(r["key"]) or {}
                own = x["event"].get("added_key") if x is not None else None
                empty = not r["name"] or r["total"] is None and not r["nat"]
                same = x is not None and all((r[k] or None) == (old.get(k) or None) for k in ("name", "total", "nat", "adv", "line", "first"))
                if empty:
                    if own:
                        self._clear_added(own)
                    elif x is not None:
                        self._set_choice(x["key"], "outcome", "ignore"); self._set_choice(x["key"], "reason", "not an initiative")
                    continue
                given += 1
                if same and not own:
                    self._freeze(x); self._set_choice(x["key"], "checked", "1"); continue
                seg = by_id.get(r["line"]) or by_id.get(now["ask"]) or by_id.get(table["near"]) or {"start": (x or {}).get("start") or 0, "end": (x or {}).get("end") or 0, "text": ""}
                a = dict(self._added.get(own) or {}) if own else {"note": ""}
                a.update(check="Initiative", who=r["name"], total=r["total"], nat=r["nat"], adv=r["adv"], checked=True, named=1, start=float(seg["start"]), end=float(seg["end"]),
                         edit_id=seg.get("_edit_id"), text=seg.get("text", ""))
                a["lines"] = {k: v for k, v in dict(a.get("lines") or {}, ask=now["ask"], roll=r["line"]).items() if v}
                a.pop("npc", None); a.pop("goes_first", None)
                if r["npc"]:
                    a["npc"] = True
                if r.get("first"):
                    a["goes_first"] = True
                if own:
                    self._keep_new_names(own); self._clear_row_choices(own)
                else:
                    hit = x or next((y for y in spare if r["line"] and y.get("edit_id") == r["line"] and initiative.number(y) == (r["total"] if r["total"] is not None else r["nat"])), None)
                    if hit is not None:
                        self._set_choice(hit["key"], "outcome", "ignore"); self._set_choice(hit["key"], "reason", REPLACED); a["instead_of"] = hit["key"]
                    own = self._next_added()
                self.ctx.set_override(own, "added", json.dumps(a, ensure_ascii=False))
        self._reload()
        from .activity_log import result
        result("Initiative table", f"{given} numbers")
        from .notices import notify
        notify(f"Initiative saved: {given} number(s). Ctrl+Z takes it back.", self)

    def _clear_row_choices(self, key):
        """The choices on a saved roll's rows that its own window holds."""
        saved = self.ctx.overrides()
        for x in self._own_rows(key):
            for f in self.IN_WINDOW:
                if saved.get((x["key"], f)) and not (f == "outcome" and saved[(x["key"], f)] not in ("pass", "fail")):
                    self.ctx.set_override(x["key"], f, "")

    def _add_roll(self, seg, selected=None, key=None, edit_row=None, guess=None):
        """v2.46: a roll the finder missed, added at this line. v2.63: the whole roll in one window; a row the finder already
        has on the line fills the window and can be filled in, replaced or kept beside yours; key: edit a roll you added.
        v2.63.1: edit_row: edit a roll the finder found (saved as its rows' choices); the window no longer blocks the
        editor (opened with show(); a stand-in without show() is still run with exec())."""
        editing = key or (self._folder_main(edit_row)[0]["key"] if edit_row is not None else None)
        if editing:   # v2.127: one window for one roll (two could be open, and the last OK won)
            for was in list(getattr(self, "_editing", {}).get(editing) or []):
                try:
                    if was.isVisible():
                        was.showNormal(); was.raise_(); was.activateWindow()
                        return
                except RuntimeError:
                    pass   # closed and gone
        f = self._roll_form(seg, selected, key, edit_row, guess)
        dlg = f["dlg"]

        def done():
            self._save_roll(dlg.values(), seg, key, f["existing"], f["found"], f["custom"], editing_found=edit_row is not None, opened=f["opened"])
            if getattr(dlg, "and_next", False):   # v2.129
                self._next_to_check()
        if isinstance(dlg, QDialog):
            dlg.setModal(False)
            dlg.setAttribute(Qt.WA_DeleteOnClose)
            dlg.accepted.connect(done)
            self._add_dlg = dlg
            if editing:
                self._editing = dict(getattr(self, "_editing", {}), **{editing: [dlg]})
            dlg.show(); dlg.raise_(); dlg.activateWindow()
            return
        if dlg.exec() == QDialog.Accepted:
            done()

    def _roll_form(self, seg, selected=None, key=None, edit_row=None, guess=None, fill=None):
        """v2.123: the Add / Edit roll window for this line or row, not shown yet, and what its save needs. fill: open it with these fields
        instead (the phone page fills in the same window)."""
        from .manual_roll import assign_selected, chosen_line_ids, lines_for_window
        existing = self._with_row_choices(key, getattr(self, "_added", {}).get(key) or {}) if key else {}
        pre = assign_selected(selected) if selected else {}
        found, title = None, None
        if edit_row is not None:
            found, head = self._folder_main(edit_row)
            existing = self._edit_prefill(found, head)
            title = "Edit roll"
        roll_id = pre.get("roll") or (existing.get("lines") or {}).get("roll") or existing.get("edit_id") or seg.get("_edit_id")
        if found is None and not key:
            found = self._found_row_at(roll_id)
            if found is not None and not existing:
                existing = self._prefill_from(found)
        if guess and not existing:
            existing = dict(guess)   # v2.73: from Possible rolls
        anchor_t = float(existing.get("start", seg["start"]))
        new = not key and edit_row is None and not pre and fill is None and len(existing.get("lines") or {}) < 2 and not self.for_phone
        if key:
            existing["_editing"] = True
        custom = self._roll_types()
        targets = []
        try:
            targets = list(self.ctx.targets()) if hasattr(self.ctx, "targets") else []
        except Exception:
            pass
        dlg = AddRollDialog(self.ctx.people(), seg.get("text", ""), self.fmt_time(float(seg["start"]))[:8], self,
                            lines=lines_for_window(self.segments, anchor_t, chosen_line_ids(existing if fill is None else fill, pre)),
                            anchor_id=roll_id, targets=targets,
                            attacks=self._attacks_before(anchor_t), custom_types=custom, existing=existing if fill is None else fill, preselect=pre,
                            fmt_time=self.fmt_time, who_of=self.ctx.who,
                            editor_line=self._editor_seg if hasattr(self.ctx, "editor_line") else None,
                            lines_fn=self._lines_now, ac_for=self._ac_for, title=title, goes_on=lambda used, who: bool(self.follow_rules(used, who, seg)),
                            everybody=lambda: self.open_initiative(seg=seg), creature=self._creature, down=lambda who: self._down_at(who, anchor_t, key), play=None if self.for_phone else self.play,
                            guess=self._guess_lines(seg, existing.get("check"), None, existing.get("used") or "", existing.get("who") or "") if new and seg.get("_edit_id") else None)

        try:
            opened = dlg.values()   # v2.73: as the window opened, to tell what you set or changed
        except Exception:
            opened = None
        return {"dlg": dlg, "existing": existing, "found": found, "custom": custom, "opened": opened}

    def _save_roll(self, a, seg, key, existing, found, custom, editing_found=False, opened=None, how=None):
        """v2.84: the whole save is one step for Ctrl+Z (an edited roll goes back to what it was)."""
        with self._one_step("the roll you " + ("edited" if key or editing_found else "added")):
            saved = self._save_roll_now(a, seg, key, existing, found, custom, editing_found, opened, how)
            if saved and (existing or {}).get("log_key"):
                self._set_choice(existing["log_key"], "possible_dismissed", "1")   # in the same step: Ctrl+Z offers it again
        if saved:
            self._read_back(a, *saved)

    def _read_back(self, a, key, extra=""):
        """v2.84 (N75): what the row shows after saving, and anything you filled in that it does not show."""
        from .manual_roll import read_back
        from .notices import notify
        x = next((y for y in self.all_rows if y["type"] == "roll" and key in (y["key"], y["event"].get("added_key")) and
                  (y.get("result") or key == y["key"]) and not (y.get("result") or {}).get("rerolled")), None) or next(
                 (y for y in self.all_rows if y["type"] == "roll" and key in (y["key"], y["event"].get("added_key"))), None)
        text, missing = read_back(a, dict(self._prefill_from(x), start=x["start"]) if x else None)
        given = len(read_back(a, None)[1])   # v2.156: the boxes you filled in, and how many the row shows
        came_out.say("Roll saved", row=(1, x is not None), boxes=(given, given - len(missing)))
        when = self.fmt_time(float(x["start"]))[:8] if x else ""
        notify((f"Saved and read back at {when}: {text}." if x else "Saved, but no row shows it now.")
               + (f" ⚠ Not shown as you filled it in: {', '.join(missing)}." if missing else "") + extra, self)

    def _save_roll_now(self, a, seg, key, existing, found, custom, editing_found=False, opened=None, how=None):
        """v2.63.1: what the Add roll / Edit roll window saves (after OK). v2.73: when the window holds something a row
        the finder found cannot keep (a natural 1 on a roll whose number was never said, a DC, another "Roll said on"
        line), the roll is saved as your own and the finder's row is set to Ignore, instead of dropping those values."""
        import json
        from .manual_roll import type_names, unkept_fields
        extra, own = unkept_fields(a, opened if opened is not None else existing, editing_found) if found is not None and not key else [], ""
        from . import roll_finder as rf_mod
        rseg = next((s for s in self.segments if s.get("_edit_id") == (a.get("lines") or {}).get("roll")), None) or seg
        if key:
            a.update({k: existing[k] for k in ("start", "end", "edit_id", "text", "instead_of") if k in existing})
            if opened is not None and a.get("check") == opened.get("check"):   # v2.127: what this window has no box for stays as saved
                for k, v in existing.items():
                    if k not in ("lines", "_editing") and v not in (None, "", [], {}) and opened.get(k) in (None, "", [], {}) and a.get(k) in (None, "", [], {}):
                        a[k] = v
                shown, now = opened.get("lines") or {}, dict(a.get("lines") or {})
                a["lines"] = {**{k: v for k, v in (existing.get("lines") or {}).items() if v and k not in shown and k not in now}, **now}
            if (a.get("lines") or {}).get("roll") not in (None, "", a.get("edit_id")):   # v2.127: another "said on" line: its time too
                a.update(start=float(rseg["start"]), end=float(rseg["end"]), edit_id=rseg.get("_edit_id"), text=rseg.get("text", ""))
        else:
            a.update(start=float(rseg["start"]), end=float(rseg["end"]), edit_id=rseg.get("_edit_id"), text=rseg.get("text", ""))
        if a.get("check") and a["check"] not in type_names(custom) and a["check"] != "DM attack":
            custom.append(a["check"])   # a type of your own: kept for the campaign
            if hasattr(self.ctx, "set_roll_types"):
                try:
                    self.ctx.set_roll_types(custom)
                except Exception:
                    pass
            rf_mod.EXTRA_TYPES[:] = custom
        if found is not None and not key:
            r = found.get("result") or {}
            same = a.get("total") is None or a.get("total") in (r.get("total"), damage_total(r))
            if not r and a.get("total") is not None:
                extra = ["Number"] + extra   # the finder's row has no number to hold yours
            if editing_found and (extra or not same):
                choice = "replace"
                own = (" Kept as your own roll, so that " + ", ".join(extra or ["Number"]) + " is kept; the finder's row "
                       "it came from is set to Ignore (Ctrl+Z undoes both).")
            else:
                choice = how if how else "fill" if (editing_found and same) else (self._ask_found(found, a, extra) if extra else self._ask_found(found, a))
            if choice is None:
                return
            if choice == "fill":
                self._fill_found(found, a, opened if editing_found else None)
                self._reload()
                self.select_line(found.get("edit_id"))
                return found["key"], own
            if choice == "replace":
                self._set_choice(found["key"], "outcome", "ignore")
                self._set_choice(found["key"], "reason", REPLACED)
                a["instead_of"] = found["key"]   # v2.127: Edit on that row opens this roll
        placed = ""
        if not key:
            key = self._next_added()
            if a.get("instead_of"):   # the folder you had put the finder's row in
                placed = self.overrides.get((found.get("scene") or found["key"], "group_under")) or ""
        else:
            # v2.127: what the window holds is the roll now: the same choices on its row would win over it, and hide this edit
            self._keep_new_names(key)
            self._clear_row_choices(key)
        a["named"] = 1
        self.ctx.set_override(key, "added", json.dumps(a, ensure_ascii=False))
        if placed and placed != "-":
            self.ctx.set_override(f"scene|{key}|0", "group_under", placed)
        self._reload()
        self.select_line(a.get("edit_id"))
        return key, own

    def _ask_found(self, found, a, extra=()):
        """v2.63: the finder already has a row on this line: fill it in, replace it, or add yours beside it. -> choice or None."""
        r = found.get("result") or {}
        said = read_as(r) if r else "no number"
        same = (a.get("total") is None or a.get("total") in (r.get("total"), damage_total(r))) and not extra
        box = QMessageBox(self)
        box.setWindowTitle("Already found on this line")
        box.setText(f"The roll finder already has a row on this line: {check_label(found['check'])}, {said}, "
                    f"{found.get('character') or found.get('player') or 'no one'}.")
        box.setInformativeText(("Fill in that row: your choices go on it (no second row). " if same else
                                (", ".join(extra) + " cannot be kept on that row, so it cannot just be filled in. " if extra else
                                 "Its number differs from yours, so it cannot just be filled in. "))
                               + "Replace it: that row is set to Ignore and yours is added. Add beside it: both are kept.")
        fill = box.addButton("Fill in that row", QMessageBox.AcceptRole) if same else None
        rep = box.addButton("Replace it", QMessageBox.DestructiveRole)
        add = box.addButton("Add beside it", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        b = box.clickedButton()
        return "fill" if (fill is not None and b is fill) else "replace" if b is rep else "add" if b is add else None

    def _fill_found(self, x, a, was=None):
        """v2.63: the Add roll window's choices put on the finder's own row (as if set in its lists). was (v2.127): what the window
        opened with: a box you emptied takes that choice away (it used to stay as it was)."""
        k, k0 = x["key"], x["key0"]
        for field, at in (("target", k0), ("used", k0), ("note", k0), ("outcome", k)):
            if (was or {}).get(field) and not a.get(field):
                self._set_choice(at, field, "")
        if (was or {}).get("adv") and not a.get("adv"):
            self._set_choice(k, "adv", "-")
        if (was or {}).get("effect") and not a.get("effect"):
            for y in self.all_rows:
                if y["key"] == k or x.get("scene") and y.get("scene") == x["scene"] and y["type"] == "roll":
                    self._set_choice(y["key"], "effect", "")
        if a.get("check") and a["check"] != "DM attack" and a["check"] != check_label(x["check"]):
            self._set_choice(k0, "check", a["check"])
        if a.get("who") and a["who"] != (x.get("character") or x.get("player")):
            self._set_choice(k, "who", a["who"])
        for field in ("adv", "outcome"):
            if a.get(field):
                self._set_choice(k, field, a[field])
        if a.get("target"):
            self._set_choice(k0, "target", a["target"])
        if a.get("used"):
            self._set_choice(k0, "used", a["used"])
        lines = a.get("lines") or {}
        if lines.get("intent"):
            self._set_choice(k0, "intent", lines["intent"])
        # v2.63.1: the result line and target line you chose; Result on the damage it came from; your note; the whole folder ticked
        kids = [y for y in self.all_rows if x.get("scene") and y.get("scene") == x["scene"]]
        now = {y.get("role"): y.get("edit_id") for y in kids if y["type"] == "line"}
        for role, field in (("result", "result_line"), ("target", "target_line"), ("leap", "leap_line")):
            if lines.get(role) and lines[role] != now.get(role):
                self._set_choice(k0, field, lines[role])
        if a.get("effect"):
            dmg = [y for y in kids if y["type"] == "roll" and y["kind"] == "damage" and y.get("result")]
            self._set_choice((dmg[-1] if dmg else x)["key"], "effect", a["effect"])
        if a.get("note") or a.get("why"):
            self._set_choice(k0, "note", "; ".join(p for p in (a.get("note"), a.get("why")) if p))
        for y in kids:
            if y["type"] == "roll" or y.get("role") == "check":
                self._set_choice(y["key"], "checked", "1")
        self._set_choice(k, "checked", "1")

    def _write_note_for(self, x):
        """v2.63.1: the row's (or folder's) details written as its note, e.g. "Grik attacks Mira: 23 vs AC 15, hits,
        9 damage taken; Mira goes down"."""
        import json
        from .manual_roll import compose_note
        from .notices import notify
        key = (x.get("event") or {}).get("added_key")
        if key and key in getattr(self, "_added", {}):
            self._keep_new_names(key)
            a = self._with_row_choices(key, self._added[key]); a["named"] = 1
            for k, f, _v in self._row_choices(key):
                if f == "note":
                    self.ctx.set_override(k, f, "")
            a["note"] = compose_note(dict(a, note=""))
            self.ctx.set_override(key, "added", json.dumps(a, ensure_ascii=False))
            note = a["note"]
        else:
            main, head = self._folder_main(x)
            note = compose_note(self._edit_prefill(main, head))
            self._set_choice(main["key0"], "note", note)
        self._reload() if key else self._rebuild()
        notify(f"Note written: {note}", self)

    def _remove_added(self, key):
        """v2.63: take a roll you added away again (asked first)."""
        if QMessageBox.question(self, "Remove the roll you added", "Remove this roll you added? Ctrl+Z brings it back while this window is open.",
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        self._drop_added(key)

    def _drop_added(self, key):
        with self._one_step("the roll you removed"):   # v2.123: Ctrl+Z brings it back
            self._clear_added(key)
        self._reload()

    def _clear_added(self, key):
        self._keep_new_names(key)
        for (k, f) in list(self.ctx.overrides()):   # v2.127: with the choices on its rows
            if f != "added" and (k.startswith(key + "|") or f"|{key}|" in k):
                self.ctx.set_override(k, f, "")
        self.ctx.set_override(key, "added", "")

    def _corrections(self):
        """v2.69: this session's corrections, grouped (corrections.corrections)."""
        from .corrections import corrections
        # the choices as the rows read them (older keys already carried to the rows' keys); rolls you added are listed
        # as missed, and the choices made in their Add roll window are not counted as corrections
        return corrections(getattr(self, "all_rows", []), dict(self.overrides), getattr(self, "_added", {}), check_label)

    def _what_you_corrected(self):
        win = getattr(self, "_corrected_win", None)
        try:
            if win is not None and win.isVisible():
                win.fill(self._corrections()); win.raise_(); win.activateWindow(); return win
        except RuntimeError:
            pass
        win = CorrectionsDialog(self._corrections(), self.fmt_time, self, go=self.select_line)
        win.setAttribute(Qt.WA_DeleteOnClose, True)
        self._corrected_win = win; win.show()
        return win

    def _your_changes(self):
        """v2.46: every choice made in this window, newest first, with Undo."""
        times = self.ctx.override_times() if hasattr(self.ctx, "override_times") else {}
        by_key = {}
        for x in getattr(self, "all_rows", []):
            by_key.setdefault(x["key"], x)
            if x.get("key_old"):
                by_key.setdefault(x["key_old"], x)   # v2.52: a choice saved under the older key still has its row
        raw = self._raw_overrides = dict(self.ctx.overrides())   # v2.84.1: as saved now
        line_times = {s.get("_edit_id"): float(s["start"]) for s in getattr(self, "segments", []) if s.get("_edit_id")}
        items = []
        for (key, field), value in raw.items():
            if field == "reason":
                continue
            x = by_key.get(key) or by_key.get(next((new for new, ask in getattr(self, "_carried", {}).items() if ask == key), None))
            if x is not None and key != x["key"] and (x["key"], field) in raw:
                continue   # the row's own (newer) choice replaces this older one
            if field == "added":
                x = next((y for y in self.all_rows if y.get("type") == "roll" and y["event"].get("added_key") == key), None)
            item = {"key": key, "field": field, "value": value, "row": x, "when": times.get((key, field), ""),
                    "t": x["start"] if x else _key_time(key, line_times)}
            if x is None and field != "added" and not key.startswith(NO_ROW):
                # v2.50: the roll is found differently now (2:57:23's damage is now under the 2:56:39 attack), so this
                # choice no longer applies to any row: offer the row now at that time
                t = _key_time(key, line_times)
                near = sorted((y for y in self.all_rows if y.get("type") == "roll" and abs(y["start"] - t) <= 30),
                              key=lambda y: abs(y["start"] - t))
                if near:
                    item["move_to"] = near[0]["key"]
                    item["move_row"] = near[0]
            items.append(item)
        if not items:
            QMessageBox.information(self, "Your changes", "You have not changed anything in this transcript's roll finder."); return
        dlg = YourChangesDialog(items, self.fmt_time, self)
        dlg.exec()
        undo = dlg.undone()
        with self._one_step("what you changed in Your changes…"):
            for it in dlg.moved():   # v2.50: re-attach a choice to the row it belongs to now
                self.ctx.set_override(it["move_to"], it["field"], it["value"])
                self.ctx.set_override(it["key"], it["field"], "")
            for key, field in undo:
                self._set_choice(key, field, "")
                if field == "outcome":
                    self._set_choice(key, "reason", "")
        if undo or dlg.moved():
            self._reload()

    def _toggle_row(self, r):
        """v2.43: ▶ on a row also selects it, so the lines panel shows the row you are listening to."""
        if 0 <= r < self.table.rowCount() and r != self.table.currentRow():
            self.table.setCurrentCell(r, C_TIME)
        _RowPlayback._toggle_row(self, r)

    def _set_outcome(self, key, value, reason=None):
        """reason (v2.122): why there was no roll, when it is known already (the phone page): then it is not asked for."""
        self._behind = True
        was_ignored = any(x["key"] == key and x.get("outcome") == "ignore" for x in self.all_rows)
        if reason is None and value == "none":
            old = next((x.get("reason", "") for x in self.all_rows if x["key"] == key), "")
            reason, ok = QInputDialog.getText(self, "No roll", "Why was there no roll? (optional, e.g. \"Sam didn't call it\")", text=old)
            reason = reason.strip() if ok else old
        reason = reason or ""
        with self._one_step("Pass / fail"):   # v2.84.1: with its reason: Ctrl+Z took back only the reason, and never gave back one you had typed
            self._set_choice(key, "outcome", value)
            reason = reason if value in ("none", "ignore") else ""   # v2.123: Ignore keeps one too when it is given
            self._set_choice(key, "reason", reason)
        if value == "ignore" and not was_ignored:
            self._ignored_note(next((x for x in self.all_rows if x["key"] == key), None))
        self.overrides = self.ctx.overrides()
        for x in self.all_rows:
            if x["key"] == key:
                x["outcome"], x["manual"], x["reason"] = value, bool(value), reason
        self._fill()   # v2.44: refreshes the Note of every row of this roll (No roll / Ignored), keeping your place
        self._save_log()

    def _set_adv(self, key, value):
        self._catch_up()
        with self._one_step("Adv / Dis"):   # v2.84.1: Ctrl+Z also gives back the choice it replaced
            self._set_choice(key, "adv", value or "-")   # "-" keeps "none" apart from "not set by you"
        self.overrides = self.ctx.overrides()
        for x in self.all_rows:
            if x["key"] == key:
                x["adv"], x["adv_manual"] = value or "", True
        self._save_log()

    def _set_against_adv(self, key, value):
        """v2.61: the Adv / Dis of one of the other side's rolls in a contest (its row's key): kept, and the rows worked
        out again (their number and the contest's Pass / fail can change)."""
        self._set_choice(key, "adv", value or "-")
        self._rebuild()

    def _catch_up(self):
        """v2.148.5: after Who or Adv the other rows of that roll (its folder, an initiative's order) are worked out again by themselves, not
        only at the next tick. A moment later: never between a mouse press and its release, or while a list is open (its box is made again)."""
        from PySide6.QtWidgets import QApplication
        self._behind = True   # v2.121: a tick, or the phone, that comes first does it
        if not hasattr(self, "_catch_timer"):
            self._catch_timer = QTimer(self); self._catch_timer.setSingleShot(True); self._catch_timer.setInterval(150)

            def now():
                if self._behind and (QApplication.mouseButtons() != Qt.NoButton or QApplication.activePopupWidget() is not None):
                    self._catch_timer.start()
                elif self._behind:
                    self._rebuild()
            self._catch_timer.timeout.connect(now)
        self._catch_timer.start()

    def _set_who(self, key, text):
        self._catch_up()
        with self._one_step("Who"):   # v2.153: Ctrl+Z took the choice away, or an earlier one of another row
            self._set_choice(key, "who", text.strip())
        self.overrides = self.ctx.overrides()
        for x in self.all_rows:
            if x["key"] == key:
                if x["type"] == "taken":
                    x["target"] = text.strip()
                else:
                    x["character"] = text.strip()
                    self._offer_line_speaker(x, text.strip())
        self._save_log()

    def _offer_line_speaker(self, x, character):
        """v2.62: Who set to a character whose line is labelled as someone else (or nobody): the line's speaker is
        changed in the lines below, waiting for Apply (Reviewed lines are asked about), so the transcript and the
        voice learning get the correction too. Nothing changes until you press Apply."""
        from .notices import notify
        r = x.get("result") or {}
        line = next((s for s in self.segments if s.get("_edit_id") == (r.get("edit_id") or x.get("edit_id"))), None)
        if line is None or not character or r.get("said_by") or r.get("dm_answer"):
            return   # a number read out by someone else is theirs to say: the line's speaker is right
        try:
            sids = [sid for sid, _l in (self.ctx.speakers() if hasattr(self.ctx, "speakers") else [])
                    if str(self.ctx.lookup(sid)[0] or "").casefold() == character.casefold()]
        except Exception:
            sids = []
        now = line.get("speaker_id", "") or ""
        if len(sids) != 1 or sids[0] == now:
            if sids[:1] == [now] and self._speaker_edits.pop(line["_edit_id"], None) is not None:   # v2.148.5: Who set back: nothing to change any more
                for row, s in enumerate(getattr(self, "ctx_lines", [])):
                    if s.get("_edit_id") == line["_edit_id"] and self.ctx_table.item(row, 1) is not None:
                        self.ctx_table.item(row, 1).setText(self._ctx_who_label(now))
                self.apply_btn.setEnabled(bool(self._edits or self._speaker_edits))
            return
        self._speaker_edits[line["_edit_id"]] = sids[0]
        for row, s in enumerate(getattr(self, "ctx_lines", [])):
            if s.get("_edit_id") == line["_edit_id"] and self.ctx_table.item(row, 1) is not None:
                self.ctx_table.item(row, 1).setText(self._ctx_who_label(sids[0]) + " (Apply)")
        self.apply_btn.setEnabled(True)
        notify(f"The line at {self.fmt_time(float(line['start']))[:8]} is labelled {self._ctx_who_label(now)}: press Apply changes "
               f"below to set its speaker to {self._ctx_who_label(sids[0])} too (or leave it).", self)

    # ---- v2.54: ✓ Checked and keyboard review ----
    def _current(self):
        i = self.table.currentRow()
        return (i, self.shown[i]) if 0 <= i < len(getattr(self, "shown", [])) else (-1, None)

    def _with_rows_under(self, x):
        """The row, and when its rows are folded away, its damage rows (the dice, the total, the total said again: one
        roll). Any other number folded under it (a second attack, a number about someone else) is not ticked with it:
        the attack is opened so that row shows, and Next to check finds it."""
        children = getattr(self, "_children", {})
        kids = children.get(x["key"]) or []
        if x.get("role") == "askgroup":   # v2.121: several people: each one's folder is ticked by itself
            self._expanded.add(x["key"])
            return [x]
        if x.get("role") == "check" and not x.get("attack"):
            people = [y for y in kids if y.get("role") in ("person", "check")]   # v2.124: a folder in it is a roll of its own
            if people:   # v2.121: their numbers were left without a tick, out of sight in the folder of each
                self._expanded.add(x["key"])
                own = [y for y in kids if y not in people]
                return [x] + own + [z for y in own for z in self._under(y)]
            return [x] + kids + [z for y in kids for z in self._under(y)]   # v2.57: a check's folder is one thing to check
        if x.get("role") in ("person", "initiative", "others"):
            return [x] + self._under(x)
        if x.get("role") == "check":
            # v2.61: an attack's folder: its lines, the roll, its damage and damage taken are ticked with it; any other
            # number in it (someone else's, a second number from the DM) is not: the folder is opened so it shows
            ok = [y for y in kids if y["type"] in ("line", "taken") and y.get("role") not in ("person", "check") or y["key"] == x.get("main_key")
                  or y.get("kind") == "damage" or y.get("repeat") or y.get("reroll")]
            if any(y not in ok and not y.get("checked") for y in kids):
                self._expanded.add(x["key"])
            return [x] + ok
        if not kids or x["key"] in self._expanded:
            return [x]
        damage = [y for y in kids if y.get("kind") in ("damage", "taken") or y.get("repeat") or y.get("reroll")]
        if any(y not in damage and not y.get("checked") for y in kids):
            self._expanded.add(x["key"])
        return [x] + damage

    def _under(self, x):
        """v2.121: every row below x, folders in folders too."""
        out, todo = [], [x]
        while todo:
            for y in getattr(self, "_children", {}).get(todo.pop()["key"]) or []:
                if y is not x and y not in out:
                    out.append(y); todo.append(y)
        return out

    def _left_in(self, x):
        """v2.121: the rolls below x that are not ticked."""
        return sorted((y for y in self._under(x) if y["type"] in ("roll", "taken") and not y.get("checked")), key=lambda y: y["start"])

    def _freeze(self, x):
        """What the row shows now, kept as your choices (only the ones not already yours)."""
        if x["type"] == "line":
            return
        if x["type"] == "taken":
            if x.get("target") and not x.get("manual"):
                self._set_choice(x["key"], "who", x["target"])
            return
        ask = getattr(self, "_carried", {}).get(x["key"])
        if ask:   # v2.84.1: what it shows from its ask is kept under its own key too
            saved = self.ctx.overrides()
            for f, v in self._from_ask((f, v) for (k, f), v in saved.items() if k == ask).items():
                if (x["key"], f) not in saved:
                    self._set_choice(x["key"], f, v)
        if x["kind"] in ("roll", "damage") and x.get("outcome") and not x.get("manual"):
            self._set_choice(x["key"], "outcome", x["outcome"])
        if x["kind"] == "roll" and not x["dm_attack"] and not x.get("adv_manual"):
            self._set_choice(x["key"], "adv", x.get("adv") or "-")
        if x["key"] == x["key0"] and not x["dm_attack"] and not x.get("check_set"):
            label = check_label(x["check"])
            if check_from_label(label):
                self._set_choice(x["key"], "check", label)
        who = x.get("character") or x.get("player")
        if who and (x["key"], "who") not in self.overrides:
            self._set_choice(x["key"], "who", who)

    def _set_checked(self, rows, on):
        with self._one_step(f"✓ on {len(rows)} row(s)" if on else f"✓ taken off {len(rows)} row(s)"), self._together():
            for key in {(y.get("event") or {}).get("added_key") for y in rows if not on} - {None, ""}:
                if (self._added.get(key) or {}).get("checked", True):
                    self._untick_added(key)
            for y in rows:
                if on:
                    self._freeze(y)
                self._set_choice(y["key"], "checked", "1" if on else "")
        if not on or getattr(self, "_behind", False) or self.show_filter.currentData() != "all" or self.kind.currentData():
            self._rebuild()   # v2.59: no new search of the transcript
        else:
            self._show_ticks(rows)

    def _untick_added(self, key):
        """v2.127: a roll you added was saved ticked, so taking the tick off its row did nothing."""
        import json
        self._keep_new_names(key)
        for y in self.all_rows:   # the others keep theirs
            if (y.get("event") or {}).get("added_key") == key and y.get("checked"):
                self.ctx.set_override(y["key"], "checked", "1")
        self._added[key] = dict(self._added[key], checked=False)
        from .manual_roll import presets
        for e in self.events:
            if e.get("added_key") == key:
                e["preset"] = presets(self._added[key])
        a = dict(self._added[key], named=1)
        self.ctx.set_override(key, "added", json.dumps(a, ensure_ascii=False))

    def _show_ticks(self, rows):
        """v2.121: a tick changes no figure, so the rows only get their mark (working all rows out again took 0.8 s for each tick)."""
        in_memory = {k: v for k, v in self.overrides.items() if k not in self._raw_overrides}
        self._raw_overrides = dict(self.ctx.overrides())
        self.overrides = {**in_memory, **self._raw_overrides}
        at = {x["key"]: i for i, x in enumerate(self.shown)}
        self.table.blockSignals(True)
        for y in rows:
            y["checked"] = True
            if y["type"] == "roll":
                y["manual"], y["adv_manual"] = (y["key"], "outcome") in self.overrides, (y["key"], "adv") in self.overrides
            if y.get("flags"):
                y["flags_done"], y["flags"] = y["flags"], []
            i = at.get(y["key"])
            if i is not None and self.table.item(i, C_DONE) is not None:
                self.table.item(i, C_DONE).setCheckState(Qt.Checked)
        self.table.blockSignals(False)
        self._apply_groups(); self._show_progress(); self._show_status(); self._save_log()

    def _done_changed(self, item):
        if item.column() != C_DONE or not (0 <= item.row() < len(getattr(self, "shown", []))):
            return
        x = self.shown[item.row()]
        on = item.checkState() == Qt.Checked
        if on == bool(x.get("checked")):
            return
        if self.table.currentRow() != item.row():
            self.table.setCurrentCell(item.row(), C_TIME)
        QTimer.singleShot(0, lambda: self._set_checked(self._with_rows_under(x), on))   # not while the item is changing

    def _visible_rows(self, start, step):
        n = self.table.rowCount()
        i = start
        while 0 <= i < n:
            if not self.table.isRowHidden(i):
                yield i
            i += step

    def _step(self, d):
        i, _x = self._current()
        nxt = next(self._visible_rows(i + d, d), None)
        if nxt is not None:
            self.table.setCurrentCell(nxt, C_TIME)
            self.table.scrollToItem(self.table.item(nxt, C_TIME), QAbstractItemView.EnsureVisible)
            self._play_along()

    def go_through(self):
        """v2.133: the window that goes through the rolls one at a time; it starts at the selected row."""
        from .walk_dialog import RollWalk
        w = getattr(self, "_walk", None)
        try:
            if w is not None and w.isVisible():
                w.raise_(); w.activateWindow(); return w
        except RuntimeError:
            pass
        r = self.table.currentRow(); at = float(self.shown[r]["start"]) if 0 <= r < len(self.shown) and r > 0 else None
        self._walk = w = RollWalk(self, at); w.setAttribute(Qt.WA_DeleteOnClose); w.show(); w.raise_(); w.activateWindow()
        return w

    def told(self, x):
        """v2.133: a row in a sentence, as its note would say it: what was understood of it."""
        from .manual_roll import compose_note
        if x.get("role") == "initiative":
            return f"Initiative: {x['who'] or 'nobody has a number yet'}"
        if x["type"] == "taken":
            return f"{x['target'] or 'Somebody'} takes {x['taken']['amount']} damage" + (f" from {x['vs']}" if x.get("vs") else "")
        key = self._own_key(x)
        if key in self._added:
            return compose_note(self._with_row_choices(key, self._added[key]))
        main, head = self._folder_main(x); a = self._edit_prefill(main, head)
        return compose_note(a) if main["type"] == "roll" else x.get("text") or ""

    def _key_edit(self):
        """v2.130: E: the selected roll's window."""
        r = self.table.currentRow()
        if 0 <= r < len(self.shown) and self.shown[r]["type"] != "taken":
            self._edit_row(self.shown[r])

    def _key_checked(self):
        from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit
        fw = QApplication.focusWidget()
        if isinstance(fw, QComboBox) and fw.isEditable():
            fw = fw.lineEdit()   # v2.60: Qt gives the focus to the list box, not the line inside it (Enter ticked instead)
        if isinstance(fw, QLineEdit) and self.table.isAncestorOf(fw):
            # v2.59: Enter in a Target / by or Who box you typed in saves it (it ticked the row and moved on instead)
            fw.editingFinished.emit()
            self.table.setFocus()
            return
        i, x = self._current()
        if x is None:
            return
        if not x.get("checked"):
            self._set_checked(self._with_rows_under(x), True)
        self._advance()

    def _key_who(self, n):
        """v2.121: 1 to 9: who, from the names under Selected roll. The row stays: C ticks it."""
        from .notices import notify
        i, x = self._current()
        names = getattr(self, "_fill_people", [])
        if x is None or n > len(names):
            return
        x = next((y for y in self.all_rows if y["key"] == x.get("main_key")), x)
        if x["type"] not in ("roll", "taken"):
            notify("This row has no Who: go to a roll.", self); return
        self._set_who(x["key"], names[n - 1])
        for j, y in enumerate(self.shown):
            if y["key"] == x["key"] and self.table.cellWidget(j, C_WHO) is not None:
                self.table.cellWidget(j, C_WHO).setEditText(names[n - 1])
            if y.get("main_key") == x["key"]:
                y["who"] = names[n - 1]
                if isinstance(self.table.cellWidget(j, C_WHO), QComboBox):
                    self.table.cellWidget(j, C_WHO).setEditText(names[n - 1])
                elif self.table.item(j, C_WHO) is not None:
                    self.table.item(j, C_WHO).setText(names[n - 1])
        self._show_details(i)
        from .activity_log import result
        result("Who by key", "set")

    def _key_kind(self):
        """v2.121: W: what kind of roll, from a list you type into."""
        from .notices import notify
        from .pick_dialog import pick
        _i, x = self._current()
        x = next((y for y in self.all_rows if x is not None and y["key"] == x.get("main_key")), x)
        if x is None or x["type"] != "roll":
            notify("W is for a roll: this row has no Asked for.", self); return
        now = "Damage taken" if x["dm_attack"] and x["kind"] == "damage" else check_label(x["check"])
        label = pick("What kind of roll", in_order(self._fill_choices), now, self)
        self.table.setFocus()
        if label and label != now:
            self._set_field(x["key"], "check", label)
            from .activity_log import result
            result("What kind by key", label)

    def _play_along(self):
        """v2.121: the row a key brought you to is heard, on from the row before when that is close (roll_walk)."""
        i, x = self._current()
        if x is None or not self.play or not self.along.isChecked():
            return
        a, b = span(x, (self._children.get(x["key"]) or []) if x["key"] not in self._expanded else ())
        where = getattr(self.ctx, "position", None)
        at = where() if callable(where) and self._heard is not None else None
        if at is not None and not (self._heard - 1 <= at <= self._heard_to + 1):
            at = None   # something else was played since
        start, end, on = next_span(a, b, at, float(x["start"]) if x["type"] == "roll" else None)
        self._playing_row, self._heard, self._heard_to = i, start, end
        if on and callable(getattr(self.ctx, "play_on", None)):
            self.ctx.play_on(end)
        else:
            self.play(start, end)

    def _advance(self):
        """After a key: the next row below not ticked yet (rows just ticked with it are skipped), else the next row."""
        i, x = self._current()
        j = self._next_open(self._visible_rows(i if x is not None and x.get("checked") else i + 1, 1))   # v2.121: the folder just ticked first: something in it can be left
        if j is None:
            left = [y for y in self.all_rows if y["type"] in ("roll", "taken") and not y.get("checked")]
            if left:
                self._step(1)
            from .notices import notify
            notify(f"No row below is left. {len(left)} above are not ticked: U goes to them." if left else "Every roll is ticked ✓ Checked.", self)
            return
        self.table.setCurrentCell(j, C_TIME)
        self.table.scrollToItem(self.table.item(j, C_TIME), QAbstractItemView.EnsureVisible)
        self._play_along()

    def _next_open(self, places):
        """The first of these rows not ticked; a ticked folder that is closed over rolls without a tick is opened (v2.121)."""
        for j in places:
            x = self.shown[j]
            if not x.get("checked"):
                return j
            left = self._left_in(x) if x["key"] in self._children and x["key"] not in self._expanded else []
            if left:
                p = self._parent.get(left[0]["key"])
                while p:
                    self._expanded.add(p); p = self._parent.get(p) if p != x["key"] else None
                self._apply_groups()
                return self._next_open(self._visible_rows(j + 1, 1))
        return None

    def _key_outcome(self, value):
        """P / F / N / I: Pass / Fail / No roll / Ignore this number on the selected row, ticked ✓, then the next row to
        check."""
        from .notices import notify
        i, x = self._current()
        if x is None:
            return
        head = None
        if x.get("role") == "check":   # v2.57: P / F on a folder sets its roll
            head, x = x, next((y for y in self.all_rows if y["key"] == x.get("main_key")), x)
        allowed = ([v for _l, v in (DM_OUTCOMES if x["dm_attack"] and x["kind"] == "roll" else OUTCOMES)] if x["kind"] == "roll"
                   else [v for _l, v in DAMAGE_OUTCOMES] if x["kind"] == "damage" else [])
        if x["type"] != "roll" or value not in allowed:
            notify("P, F and N are for rolls; on a damage row use I (ignore this number) or C (checked)." if x["kind"] == "damage"
                   else "This row has no Pass / fail: use C (checked) to tick it.", self)
            return
        with self._one_step("Pass / fail and its ✓"):
            self._set_choice(x["key"], "outcome", value)
            self._set_choice(x["key"], "reason", "")
            self.overrides = self.ctx.overrides()
            x["outcome"], x["manual"] = value, True
            self._behind = True
            if value == "ignore":
                self._ignored_note(x)
            self._set_checked(self._with_rows_under(head or x), True)
        self._advance()

    def _next_to_check(self):
        from .notices import notify
        i, _x = self._current()
        n = self.table.rowCount()
        places = [j for j in list(self._visible_rows(i + 1, 1)) + list(self._visible_rows(0, 1)) if j != i or self.shown[j].get("checked")]
        j = self._next_open(places)   # after this row, then from the top
        if j is not None:
            self.table.setCurrentCell(j, C_TIME)
            self.table.scrollToItem(self.table.item(j, C_TIME), QAbstractItemView.PositionAtCenter)
            self._play_along()
            return
        notify("Every row shown is ticked ✓ Checked." if n else "No rows shown.", self)

    def _unsure(self, x):
        """v2.62: (score, reasons) for how likely an unticked row is to be wrong (0 = nothing to say)."""
        if x.get("checked") or x["type"] not in ("roll", "taken") or x.get("outcome") in ("ignore", "none", "reroll") or x.get("repeat"):
            return 0, []
        why = []
        if x.get("flags"):
            why.append((5, "⚑ " + _short_flag(x["flags"][0])))
        if x["type"] == "roll" and _mix_up(x):
            why.append((4, "possible mix-up: " + (x.get("odd") or "")[:60]))
        if x["type"] == "roll" and x.get("result") and not (x.get("character") or x.get("player")):
            why.append((3, "no Who"))
        elif "Who is a guess" in (x.get("odd") or ""):
            why.append((3, "Who is a guess"))
        if x["type"] == "roll" and x["kind"] == "roll":
            if not x.get("outcome"):
                why.append((2, "Pass / fail not known"))
            elif not x.get("manual"):
                why.append((1, "Pass / fail is a guess"))
            if x["check"][0] == "unknown":
                why.append((2, "kind not known"))
        if x.get("side") == "player" and x["kind"] in ("roll", "damage") and not x.get("vs"):
            why.append((1, "no target" + (f" (grey guess: {x['vs_suggest']})" if x.get("vs_suggest") else "")))
        return sum(w for w, _r in why), [r for _w, r in sorted(why, reverse=True)]

    def _next_unsure(self):
        """v2.62: the unticked row most likely to be wrong; among equals, the next one after this row."""
        from .notices import notify
        _i, cur = self._current()
        t0 = float(cur["start"]) if cur else -1.0
        best = None
        for x in self.all_rows:
            score, why = self._unsure(x)
            if not score:
                continue
            after = float(x["start"]) > t0
            rank = (score, after, -float(x["start"]) if after else float(x["start"]))
            if best is None or rank > best[0]:
                best = (rank, x, why)
        if best is None:
            notify("Nothing unsure left among the unticked rows.", self); return
        x = best[1]
        if x not in self.shown:
            self.show_filter.setCurrentIndex(max(0, self.show_filter.findData("all")))
        p = self._parent.get(x["key"])
        if p:
            self._expanded.add(p); self._apply_groups()
        i = next((i for i, y in enumerate(self.shown) if y["key"] == x["key"]), None)
        if i is None:
            return
        self.table.setCurrentCell(i, C_TIME)
        self.table.scrollToItem(self.table.item(i, C_TIME), QAbstractItemView.PositionAtCenter)
        self._play_along()
        notify(f"Unsure ({self.fmt_time(float(x['start']))[:8]}): " + "; ".join(best[2]), self)

    def _show_progress(self):
        """✓ n of m rolls checked: a roll's folded rows count with it (as the table shows them grouped)."""
        rows = getattr(self, "all_rows", [])
        _ordered, parent, _children = self._grouped(rows)
        top = [x for x in rows if x["key"] not in parent]
        under = {x["key"]: [y for y in self._descend(x, _children) if y["type"] in ("roll", "taken")] for x in top}
        done = sum(1 for x in top if x.get("checked") and all(y.get("checked") for y in under[x["key"]]))   # v2.121: with everything in it
        if hasattr(self, "progress"):
            # v2.63: how far through the session: the last ticked row, the session's length, rows left unticked before it
            ticked = [float(x["start"]) for x in top if x.get("checked")]
            length = max([float(s.get("end") or 0) for s in getattr(self, "segments", [])] or [0])
            text = f"✓ {done} of {len(top)} checked"
            if ticked and length:
                upto = max(ticked)
                left = sum(1 for x in top if not x.get("checked") and float(x["start"]) < upto)
                text += (f" · up to {self.fmt_time(upto)[:8]} of {self.fmt_time(length)[:8]} ({100 * upto / length:.0f}%)"
                         + (f" · {left} unticked before that" if left else ""))
            covered = self._covered_all()
            pct = 0
            if covered and length:
                from .coverage import covered_total
                pct = int(round(100 * covered_total(covered) / length))
                text += f" · {pct}% of the session checked"
            self.progress.setText(text); self.progress_bar.setToolTip(text + "\n\nHow much of the session you have checked (ticked rows and stretches with no rolls).")
            self._progress_figures = (pct, done, len(top))   # v2.66: saved when the window closes, for the main window
            if hasattr(self, "progress_bar"):   # v2.65: the same share as a bar, and in the window title
                self.progress_bar.setValue(max(0, min(100, pct)))
            name = getattr(self.ctx, "session_name", "") or ""
            self.setWindowTitle("Roll finder" + (f" · {name}" if name else "") + f" · {pct}% checked · ✓ {done} of {len(top)}")
            self._paint_timeline(top, length)

    @staticmethod
    def _descend(x, children):
        out, todo = [], [x["key"]]
        while todo:
            for y in children.get(todo.pop(), []):
                out.append(y); todo.append(y["key"])
        return out

    # ---- v2.64: stretches checked with no rolls, and the timeline ----
    def _covered(self):
        out = []
        for (k, f), v in getattr(self, "overrides", {}).items():
            if f == "covered" and v:
                try:
                    a, b = (float(x) for x in str(v).split("-", 1))
                    out.append([a, b])
                except ValueError:
                    pass
        return out

    def _covered_all(self):
        """Your stretches with no rolls plus the runs of ticked rows (as the scoring counts them)."""
        from .coverage import union
        from .roll_eval import stretches
        return union(self._covered() + stretches([x for x in getattr(self, "all_rows", []) if x["type"] in ("roll", "taken")]))

    def _cover_to_current(self):
        i = self.table.currentRow()
        if not (0 <= i < len(getattr(self, "shown", []))):
            from .notices import notify
            notify("Select the row you have reached first (the stretch before it is marked).", self); return
        self._cover_to(float(self.shown[i]["start"]) - 0.5)

    def _cover_to(self, t):
        from .coverage import covered_stretch
        from .notices import notify
        _o, parent, _c = self._grouped(self.all_rows)
        top = [x for x in self.all_rows if x["key"] not in parent]
        a, b = covered_stretch(t, self._covered(), [float(x["start"]) for x in top if x.get("checked")])
        if b - a < 1:
            notify("Nothing to mark: the stretch before this row is already checked.", self); return
        open_rows = [x for x in top if a < float(x["start"]) < b and not x.get("checked") and x.get("outcome") not in ("ignore", "none")]
        if open_rows:
            notify(f"{len(open_rows)} row(s) between {self.fmt_time(a)[:8]} and {self.fmt_time(b)[:8]} are not ticked (first at "
                   f"{self.fmt_time(float(open_rows[0]['start']))[:8]}): tick them or set Ignore, then try again.", self)
            return
        if QMessageBox.question(self, "No rolls up to here", f"Mark {self.fmt_time(a)[:8]} – {self.fmt_time(b)[:8]} as checked, with "
                                "no rolls other than the rows ticked in it?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        n = 1 + max([int(k.split("|")[1]) for (k, f) in self.overrides if f == "covered" and k.split("|")[1].isdigit()] or [0])
        self.ctx.set_override(f"covered|{n}", "covered", f"{a:.1f}-{b:.1f}")
        self._rebuild()

    def _paint_timeline(self, top, length):
        if not hasattr(self, "timeline"):
            return
        from .coverage import fight_spans
        kinds = ("attack", "spell_attack", "dm_attack", "initiative")
        fights = fight_spans([x["start"] for x in self.all_rows if x["type"] == "roll" and (x.get("check") or ("",))[0] in kinds])
        marks = [(float(x["start"]), "ticked" if x.get("checked") else ("flag" if x.get("flags") or _mix_up(x) else ""))
                 for x in top if x["type"] in ("roll", "taken", "line")]
        self.timeline.set_data(length, fights, self._covered(), marks)

    def _jump_to_time(self, t):
        rows = getattr(self, "shown", [])
        if not rows:
            return
        visible = [k for k in range(len(rows)) if not self.table.isRowHidden(k)] or list(range(len(rows)))
        i = min(visible, key=lambda k: abs(float(rows[k]["start"]) - t))   # v2.65: not a row folded away
        self.table.setCurrentCell(i, C_TIME)
        self.table.scrollToItem(self.table.item(i, C_TIME), QAbstractItemView.PositionAtCenter)

    def open_on_last_row(self):
        """v2.65: select the row you were on when this transcript's roll finder was closed last."""
        from .window_state import get_value
        try:
            t = get_value(f"roll_finder_row/{getattr(self.ctx, 'run_id', '')}", None)
            if t is not None:
                self._jump_to_time(float(t))
        except (TypeError, ValueError):
            pass

    # ---- context panel ----
    def _extend_context(self, seconds):
        if seconds < 0:
            self._ctx_before += -seconds
        else:
            self._ctx_after += seconds
        self._show_context(self.table.currentRow(), keep=True)

    CTX_MORE = 60   # seconds brought in when the lines list is scrolled to an end

    def _ctx_scrolled(self, value):
        """v2.73: at the top or bottom of the lines list, show a minute more that way and keep your place. Not while
        you have corrections waiting for Apply (bringing lines in rebuilds the list)."""
        bar = self.ctx_table.verticalScrollBar()
        lines = getattr(self, "ctx_lines", [])
        if getattr(self, "_ctx_busy", False) or not lines or bar.maximum() <= 0:
            return
        if getattr(self, "_edits", None) or getattr(self, "_speaker_edits", None):
            return
        up = value <= bar.minimum()
        if not up and value < bar.maximum():
            return
        segs = getattr(self, "segments", [])
        if not segs:
            return
        if up and float(lines[0]["start"]) <= float(segs[0]["start"]):
            return   # already at the start of the transcript
        if not up and float(lines[-1]["start"]) >= float(segs[-1]["start"]):
            return
        keep_id = lines[0].get("_edit_id") if up else None
        if up:
            self._ctx_before += self.CTX_MORE
        else:
            self._ctx_after += self.CTX_MORE
        self._ctx_busy = True
        try:
            self._show_context(self.table.currentRow(), keep=True)
            if up:
                row = next((r for r, s in enumerate(self.ctx_lines) if s.get("_edit_id") == keep_id), 0)
                if self.ctx_table.item(row, 0) is not None:
                    self.ctx_table.scrollToItem(self.ctx_table.item(row, 0), QAbstractItemView.PositionAtTop)
            else:
                bar.setValue(value)
        finally:
            self._ctx_busy = False

    def _show_context(self, i, keep=False):
        self._show_details(i)   # v2.67
        if not keep:
            self._go_from = "table"
        if not keep or getattr(self, "_ctx_row", None) != i:
            self._ctx_before, self._ctx_after = 10, 30
        self._ctx_row = i
        self._edits = {}; self.apply_btn.setEnabled(False)
        if not (0 <= i < len(getattr(self, "shown", []))):
            self.ctx_table.setRowCount(0); self.ctx_lines, self._ctx_combo_row = [], None; return
        x = self.shown[i]
        start = x["event"]["start"] if x["type"] == "roll" else x["start"]
        end = max(x["end"], start) + self._ctx_after
        # v2.50.5: plain cells only. A speaker list and a button on every line made each "Earlier 30 s" rebuild
        # hundreds of widgets, and the window went white; the list is now made when Who is clicked (_ctx_clicked).
        lines, cut = context_lines(self.segments, start, self._ctx_before, end)
        if cut and keep:
            from .notices import notify
            notify("Showing the 1000 lines nearest the roll. To look further, use Go to in the editor.", self)
        if getattr(self, "_ctx_combo_row", None) is not None:
            _set_widget(self.ctx_table, self._ctx_combo_row, 1, None)
        self._ctx_combo_row = None
        self.ctx_lines = lines
        self._speaker_edits = {}
        self._ctx_speakers = self.ctx.speakers() if hasattr(self.ctx, "speakers") else []
        self.ctx_table.blockSignals(True)
        self.ctx_table.clearContents()
        self.ctx_table.setRowCount(len(lines))
        for r, s in enumerate(lines):
            t = QTableWidgetItem(self.fmt_time(float(s["start"]))[:8]); t.setFlags(t.flags() & ~Qt.ItemIsEditable)
            w = QTableWidgetItem(self._ctx_who_label(s.get("speaker_id", "") or "")); w.setFlags(w.flags() & ~Qt.ItemIsEditable)
            if self._ctx_speakers:
                w.setToolTip("Who said this line. Click to change the speaker, then Apply changes.")
            text = QTableWidgetItem(s.get("text", ""))
            if s.get("speaker_confirmed"):
                text.setToolTip("Reviewed segment: the speaker was checked. You can still correct the words.")
            play = QTableWidgetItem("▶"); play.setFlags(play.flags() & ~Qt.ItemIsEditable)
            play.setTextAlignment(Qt.AlignCenter); play.setToolTip("Listen to this line.")
            if s.get("_edit_id") == x["edit_id"]:
                for it in (t, w, text, play):
                    it.setBackground(Qt.darkCyan)
            for c, it in enumerate((t, w, text, play)):
                self.ctx_table.setItem(r, c, it)
        self.ctx_table.blockSignals(False)
        self.ctx_table.resizeRowsToContents()

    def _ctx_who_label(self, sid):
        for opt, label in getattr(self, "_ctx_speakers", []):
            if opt == sid:
                return label
        if not sid and getattr(self, "_ctx_speakers", []):
            return "Unassigned"
        return self.ctx.who(sid)

    def _ctx_clicked(self, r, c):
        """v2.50.5: ▶ plays the line; Who opens a speaker list on that line only."""
        if not (0 <= r < len(getattr(self, "ctx_lines", []))):
            return
        seg = self.ctx_lines[r]
        if c == 3:
            if self.play:
                self.play(float(seg["start"]), float(seg["end"]))
            return
        if c != 1 or not self._ctx_speakers or self._ctx_combo_row == r:
            return
        if self._ctx_combo_row is not None:
            _set_widget(self.ctx_table, self._ctx_combo_row, 1, None)
        sid = self._speaker_edits.get(seg["_edit_id"], seg.get("speaker_id", "") or "")
        combo = QComboBox()
        combo.addItem("Unassigned", "")
        for opt, label in self._ctx_speakers:
            combo.addItem(label, opt)
        if combo.findData(sid) < 0:
            combo.addItem(self.ctx.who(sid), sid)
        combo.setCurrentIndex(max(0, combo.findData(sid)))
        combo.setToolTip("Who said this line. Change it if the speaker is wrong, then Apply changes.")
        combo.currentIndexChanged.connect(lambda _i, cb=combo, seg=seg, row=r: self._ctx_speaker(seg, cb.currentData(), row))
        _set_widget(self.ctx_table, r, 1, combo)
        self._ctx_combo_row = r
        combo.showPopup()

    def _ctx_speaker(self, seg, sid, row=None):
        if row is not None and self.ctx_table.item(row, 1) is not None:
            self.ctx_table.blockSignals(True)
            self.ctx_table.item(row, 1).setText(self._ctx_who_label(sid or ""))   # shown when the list closes
            self.ctx_table.blockSignals(False)
        if (sid or "") != (seg.get("speaker_id", "") or ""):
            self._speaker_edits[seg["_edit_id"]] = sid or ""
        else:
            self._speaker_edits.pop(seg["_edit_id"], None)
        self.apply_btn.setEnabled(bool(self._edits or self._speaker_edits))

    def _ctx_edited(self, item):
        if item.column() != 2 or not (0 <= item.row() < len(self.ctx_lines)):
            return
        seg = self.ctx_lines[item.row()]
        new = item.text().strip()
        if new and new != str(seg.get("text", "")).strip():
            self._edits[seg["_edit_id"]] = new
        else:
            self._edits.pop(seg["_edit_id"], None)
        self.apply_btn.setEnabled(bool(self._edits or self._speaker_edits))

    def _apply_texts(self):
        if not (self._edits or self._speaker_edits):
            return
        reviewed = [s for s in getattr(self, "ctx_lines", []) if s.get("speaker_confirmed") and s["_edit_id"] in self._speaker_edits]
        if reviewed and QMessageBox.question(
                self, "Reviewed lines", f"{len(reviewed)} of these lines were already Reviewed (speaker checked). "
                "Change their speaker anyway?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            if self._speaker_edits:
                n = self.ctx.apply_texts(dict(self._edits), speakers=dict(self._speaker_edits))
            else:
                n = self.ctx.apply_texts(dict(self._edits))
        except ValueError as exc:
            QMessageBox.warning(self, "Roll finder", str(exc)); return
        self._edits = {}; self._speaker_edits = {}; self.apply_btn.setEnabled(False)
        self._reload()   # stays on the same row (v2.43)
        QMessageBox.information(self, "Roll finder", f"Changed {n} line(s) in the transcript (Ctrl+Z in the editor undoes this). "
                                "Rolls were looked for again.")

    def _play_on(self):
        i = self.table.currentRow()
        r = self.ctx_table.currentRow()
        if self.play and getattr(self, "_go_from", "table") == "ctx" and 0 <= r < len(getattr(self, "ctx_lines", [])):
            a = float(self.ctx_lines[r]["start"])   # v2.59: from the line you clicked in the lines below (as Go to line)
            self._playing_row = i
            self.play(a, a + 30)
            return
        if self.play and 0 <= i < len(self.shown):
            a = self.shown[i]["event"]["start"] if self.shown[i]["type"] == "roll" else self.shown[i]["start"]
            self._playing_row = i
            self.play(a, a + 30)

    # ---- playback / navigation ----
    def _play_row_audio(self, i):
        """▶ on a row. v2.61: a closed folder (or a roll with rows folded under it) plays all of it; an open folder plays
        only its roll."""
        if not (self.play and 0 <= i < len(self.shown)):
            return
        x = self.shown[i]
        kids = getattr(self, "_children", {}).get(x["key"]) or []
        a, b = x["start"], x["end"]
        if kids and x["key"] not in self._expanded:
            a, b = min([a] + [k["start"] for k in kids]), max([b] + [k["end"] for k in kids])
        elif not kids and x["key"] not in getattr(self, "_parent", {}):
            a, b = span(x)   # v2.121: with its ask
        elif kids and x.get("main_key"):
            m = next((k for k in kids if k["key"] == x["main_key"]), None)
            if m is not None:
                a, b = m["start"], m["end"]
        self.play(a, b)

    def _go(self, i):
        if not self.ctx.go_to:
            return
        r = self.ctx_table.currentRow() if hasattr(self, "ctx_table") else -1
        if getattr(self, "_go_from", "table") == "ctx" and 0 <= r < len(getattr(self, "ctx_lines", [])):
            self.ctx.go_to(self.ctx_lines[r].get("_edit_id"))   # v2.57: the line you picked in the lines below
            return
        if 0 <= i < len(self.shown):
            self.ctx.go_to(self.shown[i]["edit_id"])

    def _players(self):
        if self.ctx.edit_players and self.ctx.edit_players():
            self._reload()

    def _summary(self):
        rows = self.log_rows()
        SessionSummaryDialog(session_stats(rows), self, rows=rows, fmt_time=self.fmt_time,
                             go=self._go_time, dm_label=self._dm_label(), fights=lambda: self._fight_details(rows),
                             set_contest=self._set_contest, name_fight=getattr(self.ctx, "name_fight", None),
                             award_names={k[6:]: v for (k, f), v in self.overrides.items() if f == "title" and k.startswith("award|") and v},
                             name_award=self._name_award, checked_pct=getattr(self, "_progress_figures", (None,))[0],
                             stat_blocks=getattr(self.ctx, "stat_blocks", None),
                             open_row=lambda r: self._go_time(float(r.get("start") or 0)), show_only=self._show_only).open_beside(self, "_summary_win")

    def _name_award(self, award, title):
        """v2.84: an award's title for this session, typed by you ("" = the built-in one again)."""
        self._set_choice(f"award|{award}", "title", title)
        self._rebuild()

    def _fight_details(self, rows):
        """v2.84: every fight of this session with its rounds, initiative, damage, kills, falls and hit points."""
        from .fight_log import fight_details
        party = sorted(set(self._heal_names().values()))
        party = [p for p in party if any((r.get("target") if r.get("kind") == "taken" else r.get("character")) == p for r in rows)]
        tops = {}
        for p in party:
            try:
                tops[p] = (self.ctx.sheet_for(p)[0] or {}).get("hp_max")
            except Exception:
                pass
        events = self.ctx.events() if callable(getattr(self.ctx, "events", None)) else ()
        dm = self._dm_sids()
        found = fight_details(rows, self.segments, dm, lambda sid: "" if sid in dm else (self.ctx.lookup(sid)[0] or ""),
                              tops, party, events, self.overrides)
        from .conditions_said import conditions_said
        said = conditions_said(self.segments, dm, party)   # v2.84 (N127)
        for f in found:
            f["conditions"] = [c for c in said if f["start"] - 60 <= c["start"] <= f["end"] + 60]
            if not f["title"]:
                f["suggest"] = self._fight_title(f, rows)
        return found

    def _fight_title(self, f, rows):
        """v2.143: a name to suggest for a fight; only shown, and kept when you press Name this fight…"""
        people = getattr(self, "_enemy_names", None)
        us = [*self._present_all(), *(w for p in self._present_all() for w in self._said_as(p))]
        return fight_cast.title(self.segments, rows, f["start"], f["end"], people if isinstance(people, dict) else {}, self._enemy_ways(), us)

    def _set_contest(self, fight, on):
        """v2.84: "Not a fight": its attacks and damage leave the combat stats (or come back). The summary opens again."""
        from .fight_log import CONTEST_KEY, contest_spans
        for a, b, key in contest_spans(self.overrides):
            if a < fight["end"] and b > fight["start"]:
                self._set_choice(key, "contest", "")
        if on:
            self._set_choice(f"{CONTEST_KEY}{int(fight['start'])}", "contest", contest_value(fight))
        self._rebuild()
        self._save_log()
        from .activity_log import result
        result("Fight marked", "contest or game" if on else "a fight")
        self._summary()
        self._summary_win.show_fights(fight["start"])

    def _show_only(self, keys, label, hint=": set Target / by on them here"):
        """v2.60: show only these rows (double-click a Damage dealt / taken line in the summary's Combat table), as a
        choice in the Show list: choose All rows to see everything again."""
        if self.in_finder:
            self.in_finder(lambda d: d._show_only(keys, label, hint)); return
        self._only_keys = set(keys)
        i = self.show_filter.findData("only")
        text = (f"From the summary: {label} ({len(self._only_keys)})" if hint else f"Only {label} ({len(self._only_keys)})")
        if i < 0:
            self.show_filter.addItem(text, "only"); i = self.show_filter.count() - 1
        else:
            self.show_filter.setItemText(i, text)
        if self.show_filter.currentIndex() == i:
            self._fill()
        else:
            self.show_filter.setCurrentIndex(i)
        from .notices import notify
        notify(f"Showing {label}{hint}. Show → All rows shows everything again.", self)

    def _go_time(self, start, session=""):
        """v2.50: go to the row (and the editor line) at this time in this session."""
        if session:
            return False
        if self.in_finder:
            self.in_finder(lambda d: d._show_time(start)); return True
        rows = [x for x in self.all_rows if abs(x["start"] - start) < 0.6]
        if not rows or not self.ctx.go_to:
            return False
        self.ctx.go_to(rows[0]["edit_id"])
        if rows[0] in self.shown:
            self.table.setCurrentCell(self.shown.index(rows[0]), C_TIME)
        return True

    def _show_time(self, start):
        """v2.142: the row at this time, here, without the editor."""
        near = [n for n, x in enumerate(self.shown) if abs(x["start"] - start) < 0.6]
        if not near:   # folded under another row, or left out by Show
            near = [min(range(len(self.shown)), key=lambda n: abs(self.shown[n]["start"] - start))] if self.shown else []
        if near:
            self.table.setCurrentCell(near[0], C_TIME)

    def _dm_label(self):
        """v2.50.1: "<name> (DM)" for the DM row when one DM name is known."""
        names = sorted(n for n in self._dm_names() - {"DM"} if n and not n.startswith("Speaker "))
        return f"{names[0]} (DM)" if len(names) == 1 else "DM"

    def _open_row(self, r):
        """v2.50.1: a roll from the campaign summary: its line, in the editor of the session it belongs to."""
        start = float(r.get("start") or 0)
        if r.get("run") == getattr(self.ctx, "run_id", None):
            return self._go_time(start)
        opener = getattr(self.ctx, "open_session", None)
        return bool(opener and opener(r.get("run"), start))

    def _campaign_summary(self):
        self._save_log()
        logs = self.ctx.campaign_logs()
        from .trends import one_version
        logs = one_version(logs)   # v2.84: a session transcribed again was counted once for each version
        rows = campaign_rows(logs)   # v2.84.1: of those versions only (the figures still counted every version)
        names = ", ".join(n for _run, n, _rr in logs)
        SessionSummaryDialog(session_stats(rows), self, title=f"Campaign summary ({len(logs)} session(s): {names})",
                             rows=rows, fmt_time=self.fmt_time, dm_label=self._dm_label(), open_row=self._open_row,
                             stat_blocks=getattr(self.ctx, "stat_blocks", None), age=self._figures_age).open_beside(self, "_campaign_win")

    def _figures_age(self):
        """v2.111: (what is out of date in the Campaign summary in a line, work it out again: a callable), ("", None) when nothing is."""
        info, work = getattr(self.ctx, "logs_info", None), getattr(self.ctx, "work_out", None)
        if not callable(info) or not callable(work):
            return "", None
        from .roll_finder import RESULTS_SINCE
        from .roll_refresh import in_words, out_of_date
        found = info(); old = out_of_date(found, RESULTS_SINCE)

        def again(window):
            report = work([x["run"] for x in old], window)
            if report:
                self._campaign_summary()
                from .notices import notify
                notify(report, self._campaign_win)
        return in_words(old, len(found)), again if old else None

    # ---- v2.65: view and keyboard helps ----
    def _toggle_help(self, on):
        from .window_state import set_value
        for w in self._help_widgets:
            w.setVisible(on)
        set_value("roll_finder/help_v267", "true" if on else "false")

    def _restore_view_prefs(self):
        from .window_state import get_value
        try:
            self._font_step = int(get_value("roll_finder/text_size", 0) or 0)
        except (TypeError, ValueError):
            self._font_step = 0
        self._base_point = self.table.font().pointSizeF() or 9.0
        if self._font_step:
            self._text_size(None)
        # v2.67: the short list by default (Time, ✓, Asked for, Who, Read as, Pass / fail); the rest are on the right
        default = ",".join(str(c) for c in (C_ASKER, C_SAID, C_SHEET, C_NOTE, C_ADV, C_PLAY, C_USED, C_LINE, C_TARGET, C_EFFECT))
        hidden = str(get_value("roll_finder/hidden_columns_v267", default) or "")
        self._compact_hidden = {c for c in (int(v) for v in hidden.split(",") if v.strip().isdigit()) if 0 <= c < self.table.columnCount()}
        for c in self._compact_hidden:
            self.table.setColumnHidden(c, True)
        if str(get_value("roll_finder/all_columns", "false")).lower() == "true" and hasattr(self, "all_cols_btn"):
            self.all_cols_btn.setChecked(True)

    def _text_size(self, step):
        """Ctrl+= bigger, Ctrl+- smaller, Ctrl+0 back to normal (both tables; remembered)."""
        from .window_state import set_value
        if step == 0:
            self._font_step = 0
        elif step is not None:
            self._font_step = max(-3, min(8, self._font_step + step))
        for t in (self.table, self.ctx_table):
            f = t.font(); f.setPointSizeF(max(6.0, self._base_point + self._font_step)); t.setFont(f)
        self._fit_rows(); self.ctx_table.resizeRowsToContents()
        set_value("roll_finder/text_size", self._font_step)

    def _header_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        from .window_state import set_value
        menu = QMenu(self)
        acts = {}
        for c in range(self.table.columnCount()):
            if c == C_TIME:
                continue   # the time is how rows open and close: always shown
            a = menu.addAction(COLS[c].replace("\n", " ") or f"Column {c + 1}")
            a.setCheckable(True); a.setChecked(not self.table.isColumnHidden(c))
            acts[a] = c
        menu.addSeparator()
        show_all = menu.addAction("Show every column")
        chosen = menu.exec(self.table.horizontalHeader().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is show_all:
            for c in range(self.table.columnCount()):
                self.table.setColumnHidden(c, False)
        elif chosen in acts:
            self.table.setColumnHidden(acts[chosen], not chosen.isChecked())
        self._compact_hidden = {c for c in range(self.table.columnCount()) if self.table.isColumnHidden(c)}
        set_value("roll_finder/hidden_columns_v267", ",".join(str(c) for c in sorted(self._compact_hidden)))

    def _go_to_time_ask(self):
        """Ctrl+G: type a time (1:22:14, 82:14 or 4934 seconds): the row nearest to it is selected."""
        from .coverage import parse_time
        text, ok = QInputDialog.getText(self, "Go to time", "Time (h:mm:ss, m:ss or seconds):")
        if not ok or not text.strip():
            return
        t = parse_time(text)
        if t is None:
            from .notices import notify
            notify(f"“{text}” is not a time: try 1:22:14.", self); return
        self._jump_to_time(t)

    def _undo_last_choice(self):
        """Ctrl+Z: your most recent choice in this window is taken back (the row goes back to what the finder found).
        Typing in a box: that box's own undo."""
        from PySide6.QtWidgets import QApplication, QLineEdit, QTextEdit, QPlainTextEdit
        from .notices import notify
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QTextEdit, QPlainTextEdit)):
            fw.undo(); return
        self._undo_choice()

    def _undo_choice(self):
        from .notices import notify
        times = self.ctx.override_times() if hasattr(self.ctx, "override_times") else {}
        step = self._steps.newest(dict(self.ctx.overrides()), times)
        if step:   # v2.84: everything of one go together, back to what it was before (an earlier choice of yours too)
            label, back, n = step
            put = getattr(self.ctx, "put_back", None) or (lambda key, field, value, _when: self.ctx.set_override(key, field, value))
            with self._together():
                for key, field, was, when in back:
                    put(key, field, was, when)
            came_out.choices("Undo in the roll finder", {(key, field): was for key, field, was, _when in back}, dict(self.ctx.overrides()))
            self._steps.drop()
            self._reload()
            notify(f"Undid {label} ({n} choice(s) back as they were).", self)
            return
        raw = self._raw_overrides = dict(self.ctx.overrides())   # v2.84.1: as saved now: a choice from a row's list was not in the copy, and an older one went
        mine = [(when, k) for k, when in times.items() if when and raw.get(k) not in (None, "")]
        if not mine:
            notify("Nothing to undo: no choice of yours is saved in this window.", self); return
        _when, (key, field) = max(mine)
        self._set_choice(key, field, "")
        if field == "outcome":
            self._set_choice(key, "reason", "")
        self._reload()
        notify(f"Undid your last change ({field.replace('_', ' ')}). Your changes… lists the others.", self)

    def done(self, result):
        # v2.65: corrected lines not applied yet in the lines panel: asked before they are lost
        if self.apply_btn.isEnabled() and (self._edits or self._speaker_edits):
            ans = QMessageBox.question(self, "Lines not applied", "You corrected lines in the panel below but did not press Apply "
                                       "changes. Apply them to the transcript now?",
                                       QMessageBox.Apply | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Apply)
            if ans == QMessageBox.Cancel:
                return
            if ans == QMessageBox.Apply:
                self._apply_texts()
                if self._edits or self._speaker_edits:
                    return   # v2.149: not applied (a name not known, or No to a Reviewed line): stay open, else the corrections were lost
        # v2.84.1: these windows work on this window's rows: left open, they saved the old rows over a newer roll log
        for name in ("_asks_win", "_possible_win", "_summary_win"):
            win = getattr(self, name, None)
            try:
                if win is not None and win.isVisible():
                    win.close()
            except RuntimeError:
                pass   # closed before
        # v2.65: remember the row you were on, to open there next time
        try:
            from .window_state import set_value
            i = self.table.currentRow()
            if 0 <= i < len(getattr(self, "shown", [])) and getattr(self.ctx, "run_id", None):
                set_value(f"roll_finder_row/{self.ctx.run_id}", float(self.shown[i]["start"]))
        except Exception:
            pass
        self._save_log()
        # v2.66: the "% checked" figure for the main window's Rolls checked column
        figures = getattr(self, "_progress_figures", None)
        if figures is not None and callable(getattr(self.ctx, "save_progress", None)):
            try:
                self.ctx.save_progress(*figures)
            except Exception:
                pass
        super().done(result)


def why_with_ask(c, fmt_time):
    """v2.75.1: a possible roll's Why, with the time of the ask that set it off when that is another line."""
    why, t = str(c.get("why") or ""), c.get("trigger_start")
    why = f"Less likely: {c['less']}; {why}" if c.get("less") else why   # v2.108
    if c.get("trigger_text") and t is not None and abs(float(t) - float(c.get("start") or 0)) >= 1.0:
        return f"{why} (asked at {fmt_time(float(t))[:8]})"
    return why


def open_ask(x):
    """v2.75: a roll that was asked for with no number found after it, not yet set to No roll or Ignore."""
    return bool(x.get("type") == "roll" and not x.get("result") and x.get("outcome") not in ("ignore", "none")
                and not x.get("dm_attack") and not x.get("linked_to"))   # v2.76: linked to a later number: answered


class PossibleRollsDialog(QDialog):
    """v2.67: the possible rolls, best first, greyed until you act: A (or Add roll…) opens Add roll on the line, D (or
    Dismiss) hides it for good (Your changes… can undo a dismissal)."""

    # v2.84 (N73): the kinds said most in the sessions looked at
    KINDS = ("Attack roll", "Damage", "DM attack", "Initiative", "Saving throw", "Perception check", "Stealth check", "Healing", "Death save")

    def __init__(self, finder):
        super().__init__(finder)
        from PySide6.QtGui import QKeySequence, QShortcut
        self.finder = finder
        self.setWindowTitle("Possible rolls"); from .window_state import fit_screen; fit_screen(self, 1250, 820)
        lay = QVBoxLayout(self)
        intro = QLabel("Numbers said soon after an ask for a roll, a declared attack or a turn hand-off (or asked back: “is it a 13?”) that the roll finder did "
                       "not take as a roll. Nothing is added by itself. A: add it in Add roll (Who = the line's speaker). "
                       "D: dismiss it (remembered). Space or ▶ plays the line.\n"
                       "A number key adds it as that kind of roll: " + ", ".join(f"{n} {t}" for n, t in enumerate(self.KINDS, 1)) + ".\n"
                       "First come, in bold under Why: “What happened: …” (a point of What happened tells of this roll) and “the DM says it back”.")
        intro.setWordWrap(True); tone(intro, "dim"); lay.addWidget(intro)
        # v2.73: Probably = the roll it is believed to be (from the ask or attack before it); Add roll opens with it
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Time", "Who", "Number", "Probably", "Line", "Why"])
        h = self.table.horizontalHeader()
        for c in (0, 1, 2, 3):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        for c in (4, 5):   # v2.83: half each and wrapped; Why took its longest text's width and left nothing for Line
            h.setSectionResizeMode(c, QHeaderView.Stretch)
        self.table.setWordWrap(True); self.table.setTextElideMode(Qt.ElideNone)
        self._row_timer = QTimer(self); self._row_timer.setSingleShot(True); self._row_timer.setInterval(60)
        self._row_timer.timeout.connect(self.table.resizeRowsToContents)
        h.sectionResized.connect(lambda c, *_: self._row_timer.start() if c >= 4 else None)
        self.table.horizontalHeaderItem(3).setToolTip("The roll this number is believed to be. — when nothing says. "
                                                      "Add roll opens with it chosen; change it there if it is wrong.")
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.add_btn = QPushButton("Add roll… (A)"); self.add_btn.clicked.connect(self.accept_current)
        self.dismiss_btn = QPushButton("Dismiss (D)"); self.dismiss_btn.clicked.connect(self.dismiss_current)
        play = QPushButton("▶ Play (Space)"); play.clicked.connect(self.play_current)
        self.count = QLabel()
        # v2.82 (C1): numbers Whisper never wrote cannot be found in the text: listen to the roll talk again for them
        self.listen_btn = QPushButton("🎧 Listen again for numbers…"); self.listen_btn.clicked.connect(self.listen_again)
        self.listen_btn.setToolTip("Whisper listens again to the short stretches around roll talk and lists the numbers it did not write "
                                   "the first time (“Nat 20” written as “Not plenty”). Their line shows what was written there. "
                                   "Those heard twice are right more often than not; those heard once usually are not. "
                                   "The transcript is not changed.")
        self.listen_btn.setVisible(callable(getattr(finder.ctx, "listen_numbers", None)))
        # v2.84 (N31): what was asked is said before the number
        self.ask_btn = QPushButton("▶ From the ask (Shift+Space)"); self.ask_btn.clicked.connect(self.play_from_ask)
        self.ask_btn.setToolTip("Play from the ask, attack or “your turn” line before the number up to the number's line.")
        self.asks_btn = QPushButton("Asks with no answer…"); self.asks_btn.clicked.connect(self.finder._open_asks)
        self.asks_btn.setToolTip("Every roll that was asked for with no number found after it, in one list: play it, add the roll, "
                                 "link a number said later, or say it was never rolled.")
        self.log_btn = QPushButton("D&&D Beyond log…"); self.log_btn.clicked.connect(self.get_log)   # v2.88
        self.log_btn.setToolTip("Reads the game log of your D&D Beyond campaign with your connected account (Campaign names → D&D Beyond account) and looks for its "
                                "rolls in this session by their numbers. A roll that was also said here but is not in your list comes first above. Rolls nobody "
                                "said, perhaps only tries, are only listed. Nothing is counted by itself.")
        self.log_btn.setVisible(callable(getattr(finder.ctx, "fetch_ddb", None)))
        from .window_state import get_value
        self.by_time = QCheckBox("In time order"); self._time_set = str(get_value("possible_rolls/by_time", "")).lower()   # v2.121; until you choose: on when there is a second reading
        self.by_time.setToolTip("On: as they were said, so you go through the session once. Off: the likeliest first.")
        self.by_time.setChecked(self._time_set == "true")
        self.by_time.toggled.connect(self._order_chosen)
        self.less_btn = QPushButton(); self.less_btn.setCheckable(True); self.less_btn.toggled.connect(self._show_less)   # v2.108
        self.less_btn.setToolTip("Rows that are probably no roll: the number counts something (“two of them”), is a modifier (“plus five”), or is in your list already. In ten sessions 229 "
                                 "rows were such; about 5 were doubtful, none was clearly a missing roll. They come last, with the reason under Why; nothing is dismissed.")
        self.others_btn = QPushButton(); self.others_btn.setCheckable(True); self.others_btn.toggled.connect(lambda *_: self.refill())   # v2.134
        self.others_btn.setToolTip("Every other line with a number, and why it was taken as no roll (feet, levels, time, said just before). So nothing is left out without you being able to see it.")
        for w in (self.add_btn, self.dismiss_btn, play, self.ask_btn, self.listen_btn, self.asks_btn, self.log_btn):
            row.addWidget(w)
        row.addStretch(); lay.addLayout(row)
        under = QHBoxLayout(); under.addWidget(self.count); under.addWidget(self.by_time); under.addWidget(self.less_btn); under.addWidget(self.others_btn); under.addStretch(); lay.addLayout(under)
        for key, fn in (("A", self.accept_current), ("D", self.dismiss_current), ("Space", self.play_current), ("Shift+Space", self.play_from_ask)):
            QShortcut(QKeySequence(key), self.table, activated=fn)
        for n, kind in enumerate(self.KINDS, 1):
            QShortcut(QKeySequence(str(n)), self.table, activated=lambda k=kind: self.accept_current(k))
        self.table.cellDoubleClicked.connect(lambda *_: self.accept_current())
        self.refill()
        from .window_state import finish; finish(self, layout=283, own=False)

    def refill(self):
        keep = self.table.currentRow()
        everything = self.finder._possible_list(); less = sum(bool(c.get("less")) for c in everything)
        self.items = [c for c in everything if self.less_btn.isChecked() or not c.get("less")]
        others = list(getattr(self.finder, "other_numbers", []))   # v2.134
        self.others_btn.setText(f"Hide the {len(others)} other numbers" if self.others_btn.isChecked() else f"Every other number said ({len(others)})"); self.others_btn.setVisible(bool(others))
        if self.others_btn.isChecked():
            self.items += others
        if not self._time_set:
            self.by_time.blockSignals(True); self.by_time.setChecked(any(c.get("second") for c in everything)); self.by_time.blockSignals(False)
        if self.by_time.isChecked():
            self.items.sort(key=lambda c: (bool(c.get("less")), c["start"]))
        self.less_btn.setVisible(bool(less)); self.less_btn.setText(f"Hide the {less} less likely" if self.less_btn.isChecked() else f"Show {less} less likely")
        self.table.setRowCount(len(self.items))
        from PySide6.QtGui import QColor
        grey = QColor("#8b949e")
        for i, c in enumerate(self.items):
            who = self.finder.ctx.who(c["speaker_id"]) if c["speaker_id"] else ""
            vals = [self.finder.fmt_time(c["start"])[:8], who + (" ✓" if c["reviewed"] else ""),
                    (f"≈ {c['number']}" if c.get("unsaid") else "not said" if c["number"] is None else str(c["number"])),
                    c.get("probably") or "—", c["text"], why_with_ask(c, self.finder.fmt_time)]
            for k, v in enumerate(vals):
                it = QTableWidgetItem(v); it.setForeground(grey); self.table.setItem(i, k, it)
            if c.get("told") or c.get("back"):
                it = self.table.item(i, 5); f = it.font(); f.setBold(True); it.setFont(f); it.setData(Qt.ForegroundRole, None)
            self.table.item(i, 1).setToolTip("✓ = the line's speaker is ticked Reviewed" if c["reviewed"] else "")
            if c.get("trigger_text"):
                self.table.item(i, 5).setToolTip(f"{self.finder.fmt_time(c['trigger_start'])[:8]}  {c['trigger_text']}")
        self.table.resizeRowsToContents()
        if self.items:
            self.table.selectRow(min(max(keep, 0), len(self.items) - 1))
        told, back, second = (sum(1 for c in self.items if c.get(k)) for k in ("told", "back", "second"))
        hidden = 0 if self.less_btn.isChecked() else less
        self.count.setText(f"{len(self.items)} possible roll(s)" + (f" · {hidden} less likely not shown" if hidden else "") + (f" · {told} from What happened" if told else "") + (f" · {back} said back by the DM" if back else "") + (f" · {second} from the second reading" if second else ""))
        from .activity_log import once
        once("Possible rolls list", f"{len(self.items)} rows", f"{told} from What happened", f"{back} said back", f"{less} less likely")

    def _order_chosen(self, on):
        from .window_state import set_value
        self._time_set = "true" if on else "false"
        set_value("possible_rolls/by_time", self._time_set); self.refill()

    def _show_less(self, on):
        from .activity_log import result
        result("Possible rolls, less likely", "shown" if on else "hidden"); self.refill()

    def listen_again(self):
        self.finder.ctx.listen_numbers(self.refill)

    def get_log(self):
        """v2.88: read the D&D Beyond log, then say what of it is in this session."""
        news = self.finder.ctx.fetch_ddb(self)
        if news is None:
            return
        self.refill()
        beside = self.finder._log_beside(); state = lambda s: [r for r in beside if r["state"] == s]
        from .activity_log import result
        result("D&D Beyond log beside the rolls", f"{len(beside)} in this session", f"{len(state('listed'))} in the list", f"{len(state('said'))} said only")
        box = QMessageBox(self); box.setWindowTitle("D&D Beyond log")
        if not beside:
            box.setText(news + "\n\nNo place in this session where its rolls fit: nobody rolled in the app that day, or too few of them were said. Two rolls that are in your list with the same person, "
                        "kind and total (initiative, for instance) are enough to find it: add those first, then press the button again.")
        else:
            from datetime import datetime
            where = self.finder._log_place[1]; began = datetime.fromtimestamp(where["start"]); day = self.finder.ctx.session_day() if callable(getattr(self.finder.ctx, "session_day", None)) else ""
            other = bool(day) and abs((began.date() - datetime.fromisoformat(day).date()).days) > 1
            box.setText(news + f"\n\nBy the log's clock this session began on {began:%d %b %Y} at {began:%H:%M}" + (f", found by {where['sure']} rolls of your list with the same person, kind and total" if where["sure"] > 1 else
                        ", found by the numbers said") + "." + (f" Its played-on date says {datetime.fromisoformat(day):%d %b %Y}: is that right?" if other else "") + f"\n\n{len(beside)} rolls were made during it:\n"
                        f"• {len(state('listed'))} are in your roll list already\n• {len(state('said'))} were said but are not in your list: they are the first rows here\n"
                        f"• {len(state('not said'))} were not said near that time: perhaps only tries")
            from .ddb_log import told
            word = {"listed": "in your list", "said": "said, not in your list", "not said": "not said"}
            box.setDetailedText("\n".join(f"{self.finder.fmt_time(max(0.0, r['t']))[:8]}  {told(r)}   [{word[r['state']]}]" for r in beside))
        box.exec()

    def _current(self):
        r = self.table.currentRow()
        return self.items[r] if 0 <= r < len(self.items) else None

    def accept_current(self, kind=None):
        c = self._current()
        if c:
            self.finder._accept_possible(dict(c, probably=kind) if isinstance(kind, str) and kind else c)
            QTimer.singleShot(300, self.refill)

    def dismiss_current(self):
        c = self._current()
        if c:
            self.finder._dismiss_possible(c); self.refill()

    def play_current(self):
        c = self._current()
        if c and self.finder.play:
            self.finder.play(c["start"], c["end"])

    def play_from_ask(self):
        """v2.84 (N31): from the line that set it off (the ask, the attack, the turn) to the end of the number's line."""
        c = self._current()
        if c and self.finder.play:
            t = c.get("trigger_start")
            self.finder.play(min(float(t), c["start"]) if t is not None else max(0.0, c["start"] - 10), c["end"])


class OpenAsksDialog(QDialog):
    """v2.84 (N36): the rolls that were asked for with no number found after them. Never rolled = No roll with that reason
    (a choice of yours: Your changes… takes it back)."""

    def __init__(self, finder):
        super().__init__(finder)
        from PySide6.QtGui import QKeySequence, QShortcut
        self.finder = finder
        self.setWindowTitle("Asks with no answer"); from .window_state import fit_screen; fit_screen(self, 1050, 700)
        lay = QVBoxLayout(self)
        intro = QLabel("Rolls that were asked for with no number found after them. Play listens from the ask for 30 seconds. "
                       "Nothing is changed until you press a button; Never rolled can be undone in Your changes….")
        intro.setWordWrap(True); tone(intro, "dim"); lay.addWidget(intro)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Time", "Asked by", "Who", "Check", "Line"])
        h = self.table.horizontalHeader()
        for c in range(4):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.setWordWrap(True); self.table.setTextElideMode(Qt.ElideNone)
        self._row_timer = QTimer(self); self._row_timer.setSingleShot(True); self._row_timer.setInterval(60)   # heights once the width is known
        self._row_timer.timeout.connect(self.table.resizeRowsToContents)
        h.sectionResized.connect(lambda c, *_: self._row_timer.start() if c == 4 else None)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.play_btn = QPushButton("▶ Play (Space)"); self.play_btn.clicked.connect(self.play_current)
        self.add_btn = QPushButton("Add roll… (A)"); self.add_btn.clicked.connect(self.add_current)
        self.link_btn = QPushButton("Link a number said later… (L)"); self.link_btn.clicked.connect(self.link_current)
        self.never_btn = QPushButton("Never rolled (N)"); self.never_btn.clicked.connect(self.never_current)
        self.never_btn.setToolTip("Sets this ask to No roll with the reason “never rolled”: it leaves this list and is not counted.")
        self.count = QLabel()
        for w in (self.play_btn, self.add_btn, self.link_btn, self.never_btn, self.count):
            row.addWidget(w)
        row.addStretch(); lay.addLayout(row)
        for key, fn in (("A", self.add_current), ("L", self.link_current), ("N", self.never_current), ("Space", self.play_current)):
            QShortcut(QKeySequence(key), self.table, activated=fn)
        self.table.cellDoubleClicked.connect(lambda *_: self.play_current())
        self.refill()
        from .window_state import finish; finish(self)

    def refill(self):
        keep = self.table.currentRow()
        self.items = sorted((x for x in self.finder.all_rows if open_ask(x)), key=lambda x: float(x["start"]))
        self.table.setRowCount(len(self.items))
        for i, x in enumerate(self.items):
            asked = x["event"].get("asked_by") or ""
            for k, v in enumerate((self.finder.fmt_time(x["start"])[:8], self.finder.ctx.who(asked) if asked else "",
                                   x.get("character") or x.get("player") or "", check_label(x["check"]), str(x["event"].get("ask_text") or ""))):
                self.table.setItem(i, k, QTableWidgetItem(v))
        self.table.resizeRowsToContents()
        if self.items:
            self.table.selectRow(min(max(keep, 0), len(self.items) - 1))
        for b in (self.play_btn, self.add_btn, self.link_btn, self.never_btn):
            b.setEnabled(bool(self.items))
        self.count.setText(f"{len(self.items)} ask(s) with no answer")
        from .activity_log import once
        once("Asks with no answer", f"{len(self.items)} rows")

    def _current(self):
        r = self.table.currentRow()
        return self.items[r] if 0 <= r < len(self.items) else None

    def play_current(self):
        x = self._current()
        if x and self.finder.play:
            a = float(x["event"]["start"]); self.finder.play(a, a + 30)

    def add_current(self):
        x = self._current()
        seg = next((s for s in self.finder.segments if x and s.get("_edit_id") == x["edit_id"]), None)
        if seg is not None:
            guess = {"check": check_label(x["check"]) if x["check"][0] != "unknown" else "", "who": x.get("character") or x.get("player") or ""}
            self.finder._add_roll(seg, guess={k: v for k, v in guess.items() if v})
            QTimer.singleShot(300, self.refill)

    def link_current(self):
        x = self._current()
        if x:
            self.finder._link_later(x); self.refill()

    def never_current(self):
        x = self._current()
        if x:
            self.finder._never_rolled(x); self.refill()


# v2.50.5: long titles on two lines ("\n"), so the columns are only as wide as their numbers need
SUMMARY_COLS = [("rolls", "Rolls"), ("pass", "Passed"), ("fail", "Failed"), ("unknown", "Not\nknown"), ("nat20", "Nat 20"),
                ("nat1", "Nat 1"), ("attacks", "Attacks"), ("hits", "Hits"), ("misses", "Misses"),
                ("damage_dealt", "Damage dealt\n(said)"), ("damage_rolls_no_total", "Damage rolls\nwithout a total"),
                ("damage_taken", "Damage\ntaken"), ("attacked", "Attacked\nby DM"), ("hit_by_dm", "Hit\nby DM"),
                ("missed_by_dm", "DM\nmissed"), ("no_roll", "No roll"), ("no_number", "Asked,\nno number"), ("advantage", "Advantage"), ("disadvantage", "Disadvantage"),
                ("kills", "Kills"), ("downs", "Went\ndown"), ("deaths", "Died"), ("healing_done", "Healing\ndone"),
                ("healing_received", "Healing\nreceived"), ("healing_est", "Healing done\n(estimated)"),
                ("healing_est_received", "Healing received\n(estimated)")]   # v2.53, v2.58, v2.72, v2.73


# v2.73: the Stats tab was one very wide table. "Show" picks a group of columns; all-zero columns can be hidden.
STAT_VIEWS = [("Everything", None),
              ("Rolls", ("rolls", "pass", "fail", "unknown", "nat20", "nat1", "advantage", "disadvantage", "no_roll", "no_number")),
              ("Attacks and damage", ("attacks", "hits", "misses", "damage_dealt", "damage_rolls_no_total", "kills")),
              ("Being attacked", ("damage_taken", "attacked", "hit_by_dm", "missed_by_dm", "downs", "deaths")),
              ("Healing", ("healing_done", "healing_received", "healing_est", "healing_est_received"))]


def stat_columns(stats, view="Everything", hide_zero=False):
    """The summary columns to show: [(key, label)] for a Show choice, without the all-zero ones when hide_zero."""
    keys = dict(STAT_VIEWS).get(view)
    cols = [(k, label) for k, label in SUMMARY_COLS if keys is None or k in keys]
    if hide_zero:
        cols = [(k, label) for k, label in cols if any(int(s.get(k, 0) or 0) for s in stats.values())]
    return cols


def wrap_list(lst):
    """v2.73: a list whose long lines wrap to the window's width (word wrap alone does nothing while the list can
    scroll sideways)."""
    from PySide6.QtWidgets import QListView
    lst.setWordWrap(True); lst.setResizeMode(QListView.Adjust)
    lst.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); lst.setTextElideMode(Qt.ElideNone)
    lst.setUniformItemSizes(False)
    return lst


def summary_label(label):
    """A summary column title on one line, for window titles ("Damage rolls without a total")."""
    return label.replace("\n", " ")


def contest_value(fight):
    """The stretch of a fight marked "Not a fight". v2.84.1: not in whole seconds, which could touch the next fight."""
    return f"{float(fight['start']):.3f}-{float(fight['end']):.3f}"


def campaign_rows(logs):
    """The saved roll logs of a campaign as one list, each row knowing its session and version. v2.50.1: a speaker with no
    name is told apart by session ("Speaker 05 (Session 8)"): the same number is a different person in another one."""
    out = []
    for run, name, rows in logs:
        short = str(name).rsplit(".", 1)[0]
        for r in rows:
            r = dict(r, session=name, run=run)
            for field in ("player", "target"):
                if re.fullmatch(r"Speaker \d+", str(r.get(field) or "")):
                    r[field] = f"{r[field]} ({short})"
            out.append(r)
    return out


class SessionSummaryDialog(QDialog):
    def __init__(self, stats, parent=None, title="Session summary", rows=None, fmt_time=None, go=None, dm_label="DM",
                 open_row=None, show_only=None, fights=None, set_contest=None, name_fight=None, award_names=None, name_award=None,
                 checked_pct=None, stat_blocks=None, age=None):
        super().__init__(parent)
        self.award_names, self.name_award, self.checked_pct, self.stat_blocks = dict(award_names or {}), name_award, checked_pct, stat_blocks   # v2.84
        self.fights_of, self.set_contest, self.name_fight = fights, set_contest, name_fight   # v2.84: the Fights tab (one session)
        self.show_only = show_only   # v2.60: double-click a damage line in the Combat table: those rows in the roll finder
        self.rows, self.fmt_time, self.go = rows or [], fmt_time or (lambda s: f"{s:.0f} s"), go
        self.dm_label, self.open_row, self._wanted = dm_label, open_row, None
        self.setWindowTitle(title)
        from .window_state import fit_screen; fit_screen(self, 1000, 360)
        layout = QVBoxLayout(self)
        tip = QLabel("Counted from the roll finder rows (your Pass / fail and Who corrections included). Damage dealt only adds up "
                     "totals that were said; dice without a total are counted separately. The DM's attacks are counted under the "
                     "character attacked and in the DM row (with the DM's own rolls). Rolls you marked No roll are only counted under No roll. "
                     "Double-click a number to see the rolls behind it.")
        tip.setWordWrap(True); layout.addWidget(tip)
        words, again = age() if age else ("", None)
        if words:   # v2.111: the campaign's figures are the ones saved when each roll finder was last closed
            line = QHBoxLayout(); self.age_label = tone(QLabel("⚠ " + words), "warn"); self.age_label.setWordWrap(True); line.addWidget(self.age_label, 1)
            self.again_btn = QPushButton("↻ Work them out again"); self.again_btn.setAutoDefault(False); self.again_btn.clicked.connect(lambda: again(self))
            self.again_btn.setToolTip("Finds the rolls of those sessions again, with the transcripts as they are now and your choices as you made them, and saves the new figures. About three "
                                      "seconds a session. No transcript and no choice of yours is changed; a session's roll finder still tells you what is new when you open it.")
            line.addWidget(self.again_btn); layout.addLayout(line)
        # v2.72: one tab per part (the window had grown to five boxes stacked, each too small to read)
        from PySide6.QtWidgets import QTabWidget
        self.tabs = QTabWidget(); layout.addWidget(self.tabs, 1)
        self.unticked = QCheckBox("Achievements and Luck: also count rows not ticked ✓ yet (unconfirmed)")
        self.unticked.setToolTip("Off: only rows you ticked ✓ Checked count, so every award is something you confirmed. "
                                 "On: every row the roll finder counts is used; awards that then rest on unticked rows are a guide.")
        from .window_state import get_value, set_value
        self.unticked.setChecked(str(get_value("summary/unticked", "false")).lower() == "true")
        self.unticked.toggled.connect(lambda on: (set_value("summary/unticked", "true" if on else "false"), self._fill_awards(), self._fill_luck()))
        moments = notable_moments(self.rows)
        table = QTableWidget(0, 0)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.cellDoubleClicked.connect(lambda r, c: self._details(table, r, c))
        self.table, self.stats = table, stats
        # v2.73: Show (a group of columns), characters down or across, and all-zero columns hidden; each remembered
        self.stat_view = QComboBox()
        for name, _keys in STAT_VIEWS:
            self.stat_view.addItem(name)
        self.stat_view.setToolTip("Which numbers to show. Everything is the whole table.")
        self.stat_across = QCheckBox("Characters across the top")
        self.stat_across.setToolTip("One column per character and one line per number: narrow, and easier to compare people.")
        self.stat_zero = QCheckBox("Hide numbers that are 0 for everyone")
        # v2.97: how sure the numbers are, and only the checked rolls
        self.stat_ticked = QCheckBox("Only rolls you ticked ✓")
        self.stat_ticked.setToolTip("On: the table counts only rows ticked ✓ in the roll finder: fewer, but each one is right. Off: every row the roll finder counts, as below says how many of them "
                                    "you checked.")
        self.stat_ticked.setChecked(str(get_value("summary/stat_ticked", "false")).lower() == "true")
        self.sure = QLabel(); self.sure.setWordWrap(True)
        self.stat_view.setCurrentIndex(max(0, self.stat_view.findText(str(get_value("summary/stat_view", "Everything")))))
        self.stat_across.setChecked(str(get_value("summary/stat_across", "false")).lower() == "true")
        self.stat_zero.setChecked(str(get_value("summary/stat_zero", "true")).lower() == "true")
        from .flow_layout import FlowLayout
        srow = FlowLayout(spacing=6)
        show_label = QLabel("Show")
        for w in (show_label, self.stat_view, self.stat_across, self.stat_zero, self.stat_ticked):
            srow.addWidget(w)
        stats_tab = self._tab("Stats"); stats_tab.addLayout(srow); stats_tab.addWidget(self.sure); stats_tab.addWidget(table, 1)
        self.stat_ticked.toggled.connect(lambda on: (set_value("summary/stat_ticked", "true" if on else "false"), self._fill_stats()))
        self._fill_stats()
        self.stat_view.currentTextChanged.connect(lambda v: (set_value("summary/stat_view", v), self._fill_stats()))
        self.stat_across.toggled.connect(lambda on: (set_value("summary/stat_across", "true" if on else "false"), self._fill_stats()))
        self.stat_zero.toggled.connect(lambda on: (set_value("summary/stat_zero", "true" if on else "false"), self._fill_stats()))
        if moments:   # v2.46: the rare things worth remembering
            box = QGroupBox(f"Notable moments ({len(moments)})")
            bl = QVBoxLayout(box)
            from PySide6.QtWidgets import QListWidget
            lst = wrap_list(QListWidget())   # v2.73: long lines wrap when the window is narrow
            for m in moments:
                lst.addItem((f"{m['session']} · " if m.get("session") else "") + f"{self.fmt_time(float(m['start']))[:8]}  "
                            f"{self.dm_label if m['who'] == DM_ROW else m['who']}: {m['what']}")
            if go:   # v2.50: double-click a moment to go to it in the editor (this session's only)
                lst.setToolTip("Double-click to go to this moment in the editor (moments from this session).")
                lst.itemDoubleClicked.connect(lambda it, ms=moments, l=lst: self.go(float(ms[l.row(it)]["start"]),
                                                                                   ms[l.row(it)].get("session", "")))
            bl.addWidget(lst); self._tab(f"Notable moments ({len(moments)})").addWidget(box)
        if len({str(r.get("session") or "") for r in self.rows}) > 1:   # v2.84 (#41)
            self._trends_box(self._tab("Session by session"))
        self._fights_box(self._tab("Fights"))   # v2.84
        self._combat_box(self._tab("Combat"))
        self._seed = title
        self._achievements_box(self._tab("Achievements"))
        self._luck_box(self._tab("Luck"))
        self._more_box(self._tab("More stats"))   # v2.77: by weapon, per fight, checks per character, DM targets
        for i in reversed(range(self.tabs.count())):   # a part with nothing in it has no tab
            if self.tabs.widget(i).layout().count() == 0:
                self.tabs.removeTab(i)
        if hasattr(self, "awards_list"):
            layout.addWidget(self.unticked)
        else:
            self.unticked.hide()
        buttons = QDialogButtonBox(QDialogButtonBox.Close); buttons.rejected.connect(self.reject)
        self.rests = tone(QLabel(), "dim")   # v2.84 (A4): beside Close, so no tab loses a line to it
        last = QHBoxLayout(); last.addWidget(self.rests, 1); last.addWidget(buttons); layout.addLayout(last)
        self.tabs.currentChanged.connect(self._show_rests); self._show_rests()
        # v2.50.3: wide enough for every column the first time, then the size you left it.
        # v2.50.5: tall enough for every row too (it opened 360 high: two rows showed). Saved under new names so
        # the short size saved before opens once at this size.
        table.resizeColumnsToContents(); table.resizeRowsToContents()
        wanted = table.horizontalHeader().length() + table.verticalHeader().width() + 60
        avail = self.screen().availableGeometry() if self.screen() else None
        screen_w, screen_h = (avail.width(), avail.height()) if avail else (1600, 900)
        rows_h = table.horizontalHeader().sizeHint().height() + table.verticalHeader().length() + 2 * table.frameWidth() + 4
        others = self.sizeHint().height() - table.sizeHint().height()   # the note, Notable moments and Close
        wanted_h = max(620 if self.fights else 360, others + rows_h + 20 + (2 * self.sure.fontMetrics().height() if self.sure.text() else 0))   # v2.97: that line may wrap
        self.resize(max(1000, min(wanted, screen_w - 40)), min(wanted_h, screen_h - 60))
        from .window_state import remember
        remember(self, "campaign_summary_v3" if title.startswith("Campaign") else "session_summary_v3")   # v2.72: tabs, a new size

    def _show_rests(self, *_):
        from .trends import rests_on
        self.rests.setText(rests_on(self.rows, self.tabs.tabText(self.tabs.currentIndex()), self.checked_pct))

    def _trends_box(self, layout):
        """v2.84 (#41): the campaign's sessions under each other, for the party or one character."""
        from .trends import COLUMNS, session_trends
        who = QComboBox(); who.addItem("Whole party", "")
        for name in sorted(self.stats, key=str.casefold):
            if name not in (DM_ROW, "(not set)", ""):
                who.addItem(name, name)
        if DM_ROW in self.stats:   # v2.161
            who.addItem(self.dm_label, DM_ROW)
        tbl = QTableWidget(0, len(COLUMNS) + 1); tbl.setHorizontalHeaderLabels(["Session"] + [label for _k, label in COLUMNS])
        tbl.setEditTriggers(QAbstractItemView.NoEditTriggers); tbl.verticalHeader().setVisible(False); tbl.setWordWrap(False)
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        tbl.setToolTip("One line per session (the version with the most ticked rows when it was transcribed more than once). Passed and "
                       "Attacks hit are of the rolls whose result is known. d20 average: in brackets the number of dice known, advantage and re-rolled dice "
                       "with them; the whole party is without the DM, who can be chosen in the list.")

        def fill(*_):
            found = session_trends(self.rows, who.currentData())
            tbl.setRowCount(len(found))
            for r, t in enumerate(found):
                for c, v in enumerate([str(t["session"]).rsplit(".", 1)[0]] + [t[k] for k, _l in COLUMNS]):
                    it = QTableWidgetItem(str(v))
                    if c:
                        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    tbl.setItem(r, c, it)
            tbl.resizeRowsToContents()
        who.currentIndexChanged.connect(fill); fill()
        self.trend_who, self.trend_table = who, tbl
        row = QHBoxLayout(); row.addWidget(QLabel("Show")); row.addWidget(who); row.addStretch()
        layout.addLayout(row); layout.addWidget(tbl, 1)

    def _fill_stats(self):
        """v2.73: the Stats table for the Show choice, characters down the side or across the top."""
        table = self.table
        from .roll_finder import ticked_of
        self.counted = [r for r in self.rows if r.get("checked")] if self.stat_ticked.isChecked() else self.rows   # what a double-click shows too
        if self.rows:
            self.stats = session_stats(self.counted)
        behind = ticked_of(self.rows); a, b = behind.pop(None)
        # the line at the bottom has the total; here it is per person
        self.sure.setText("" if not b else "Rolls you checked ✓: " + " · ".join(f"{self.dm_label if w == DM_ROW else w} {x} of {y}" for w, (x, y) in sorted(behind.items(), key=lambda kv: kv[0].casefold())) +
                          ("." if a == b else ". Numbers with few checked rolls behind them are a guide, not a fact."))
        tone(self.sure, "warn" if b and a < 0.7 * b else "dim"); self.sure.setVisible(bool(b))
        people = sorted(self.stats.items(), key=lambda kv: kv[0].casefold())
        cols = stat_columns(self.stats, self.stat_view.currentText(), self.stat_zero.isChecked())
        self._stat_people, self._stat_keys = [who for who, _s in people], cols
        across = self._across = self.stat_across.isChecked()
        name = lambda who: self.dm_label if who == DM_ROW else who
        table.clear()
        if across:
            table.setRowCount(len(cols)); table.setColumnCount(len(people) + 1)
            table.setHorizontalHeaderLabels(["Number"] + [name(who) for who, _s in people])
            for r, (k, label) in enumerate(cols):
                table.setItem(r, 0, QTableWidgetItem(summary_label(label)))
                for c, (_who, s) in enumerate(people, 1):
                    it = QTableWidgetItem(str(s.get(k, 0))); it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    table.setItem(r, c, it)
        else:
            table.setRowCount(len(people)); table.setColumnCount(len(cols) + 1)
            table.setHorizontalHeaderLabels(["Character"] + [label for _k, label in cols])
            for r, (who, s) in enumerate(people):
                item = QTableWidgetItem(name(who)); item.setData(Qt.UserRole, who)
                table.setItem(r, 0, item)
                for c, (k, _label) in enumerate(cols, 1):
                    table.setItem(r, c, QTableWidgetItem(str(s.get(k, 0))))
        for c, (k, _label) in enumerate(cols, 1):   # v2.115
            head = table.item(c - 1, 0) if across else table.horizontalHeaderItem(c)
            if k == "no_number" and head is not None:
                head.setToolTip("Asked for or talked about (“Do I need to do a wisdom save?”), with no number heard after it: not counted as a roll. Tick the row in the roll finder, or set "
                                "its Pass / fail, and it is one.")
        table.resizeColumnsToContents(); table.resizeRowsToContents()

    def _more_box(self, layout):
        """v2.77: More stats as read-only text (from the same rows as the other tabs)."""
        from PySide6.QtWidgets import QPlainTextEdit
        from .stats_more import report
        if not self.rows:
            return
        box = QPlainTextEdit(); box.setReadOnly(True)
        box.setPlainText(report(self.rows, lambda t: self.fmt_time(float(t))[:8], getattr(self, "fights", None) or None))
        layout.addWidget(box)

    def _tab(self, title):
        """v2.72: a new tab; -> its layout."""
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(6, 6, 6, 6)
        self.tabs.addTab(w, title)
        return lay

    def open_beside(self, owner, attr):
        """v2.72: shown without blocking the roll finder or the editor (it was a blocking window, so going to a roll
        from it put the editor in front for a moment and then behind again). One of each is kept open."""
        old = getattr(owner, attr, None)
        try:
            if old is not None and old is not self:
                old.close()
        except RuntimeError:
            pass
        setattr(owner, attr, self)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setModal(False)
        self.show(); self.raise_(); self.activateWindow()
        return self

    def _counted_rows(self):
        return not self.unticked.isChecked()

    def _achievements_box(self, layout):
        """v2.70: awards made from the ticked rows (achievements.py): title, who, why. Double-click one that is a single
        roll to go to it; Copy puts them on the clipboard as text for a session note. v2.72: its own tab, more kinds
        of award, and a tick box to count unticked rows too."""
        if not any("checked" in r for r in self.rows):
            return   # a roll log saved before v2.70 (campaign summary): no ticks to go by
        from PySide6.QtWidgets import QListWidget, QApplication
        from .achievements import as_text
        self.awards_head = QLabel(); self.awards_head.setWordWrap(True)
        lst = wrap_list(QListWidget())
        self.awards, self.awards_list = [], lst
        if self.go:
            lst.setToolTip("Double-click an award with a time to go to that roll (this session's).")
            lst.itemDoubleClicked.connect(lambda it, l=lst: self._go_award(l.row(it)))
        if self.name_award:   # v2.84
            lst.setToolTip(lst.toolTip() + " Right-click to give an award your own title.")
            lst.setContextMenuPolicy(Qt.CustomContextMenu)
            lst.customContextMenuRequested.connect(self._award_menu)
        copy = QPushButton("Copy as text"); copy.setToolTip("The awards as text (Markdown), for the session note.")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(
            as_text(self.awards, self.dm_label, lambda t: self.fmt_time(float(t))[:8])))
        row = QHBoxLayout(); row.addWidget(copy); row.addStretch()
        layout.addWidget(self.awards_head); layout.addWidget(lst, 1); layout.addLayout(row)
        self._fill_awards()

    def _award_menu(self, pos):
        i = self.awards_list.indexAt(pos).row()
        if not 0 <= i < len(self.awards):
            return
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        name = menu.addAction("Rename this award…")
        back = menu.addAction("Use the built-in title") if self.awards[i]["award"] in self.award_names else None
        chosen = menu.exec(self.awards_list.viewport().mapToGlobal(pos))
        if chosen is name:
            title, ok = QInputDialog.getText(self, "Rename the award", f"Title for “{self.awards[i]['name']}” in this session:",
                                             text=self.awards[i]["title"])
            if ok:
                self.rename_award(self.awards[i]["award"], title.strip())
        elif back is not None and chosen is back:
            self.rename_award(self.awards[i]["award"], "")

    def rename_award(self, award, title):
        self.name_award(award, title)
        self.award_names.pop(award, None)
        if title:
            self.award_names[award] = title
        self._fill_awards()

    def _go_award(self, i):
        sessions = {str(r.get("session") or "") for r in self.rows}
        if 0 <= i < len(self.awards) and self.awards[i].get("start") is not None and len(sessions) <= 1 and self.go:
            self.go(float(self.awards[i]["start"]), "")

    def _fill_awards(self):
        if not hasattr(self, "awards_list"):
            return
        from .achievements import achievements, coverage, spread
        sessions = sorted({str(r.get("session") or "") for r in self.rows})
        self.awards = achievements(self.rows, seed="|".join(sessions) or self._seed, names=self.award_names, checked_only=self._counted_rows())
        many = len(sessions) > 1
        ticked, total = coverage(self.rows)
        from .trends import awards_over
        won = awards_over(self.rows, self._counted_rows()) if many else spread(self.awards)   # v2.84: added up over the sessions
        who = ", ".join(f"{self.dm_label if w == DM_ROW else w} {n}" for w, n in won)
        self.awards_head.setText(
            (f"{len(self.awards)} award(s) from every counted row ({ticked} of {total} are ticked ✓)." if not self._counted_rows() else
             f"{len(self.awards)} award(s) from the {ticked} of {total} rows ticked ✓. Tick more rows in the roll finder for more.")
            + (f"  Awards {'won in the sessions, added up' if many else 'each'}: {who}." if who else ""))
        self.awards_list.clear()
        for a in self.awards:
            names = ", ".join(self.dm_label if w == DM_ROW else w for w in a["who"])
            when = f"  ·  {self.fmt_time(float(a['start']))[:8]}" if a.get("start") is not None else ""
            if when and a.get("session"):
                when += f" in {str(a['session']).rsplit('.', 1)[0]}"
            self.awards_list.addItem(f"🏆 {a['title']} ({a['name']}): {names}, {a['reason']}{when}")
        if not self.awards:
            self.awards_list.addItem("None yet: tick ✓ the rows you have checked in the roll finder, or tick the box below.")
        i = self.tabs.indexOf(self.awards_list.parentWidget())
        if i >= 0:
            self.tabs.setTabText(i, f"Achievements ({len(self.awards)})")

    def _luck_box(self, layout):
        """v2.70: luck from d20 faces (luck.py): rolls, average, how far from 10.5 and whether that is more than chance
        gives. v2.72: a bare total counts too when the sheet has one bonus for that roll (the face is worked out)."""
        if not any("checked" in r for r in self.rows):
            return
        from PySide6.QtWidgets import QListWidget
        note = QLabel("A fair d20 averages 10.5. With few rolls the average wanders, so each line says what chance alone gives (±). "
                      "It is an average for each die, so rolling more makes nobody luckier. A die face that was said counts (“17 plus 5”); a bare total counts when the "
                      "character's sheet has one bonus for that roll, so the face can be worked out. Rolls with advantage or disadvantage count against their own "
                      "average (13.8 and 7.2), re-rolled dice count too, and the DM has a line.")
        note.setWordWrap(True); tone(note, "dim")
        lst = wrap_list(QListWidget())
        self.luck, self.luck_list = [], lst
        layout.addWidget(note); layout.addWidget(lst, 1)
        self._fill_luck()

    def _fill_luck(self):
        if not hasattr(self, "luck_list"):
            return
        from .luck import luck_table, line, no_face
        self.luck = luck_table(self.rows, checked_only=self._counted_rows())
        self.luck_list.clear()
        for e in self.luck:
            text = line(e, self.dm_label if e["who"] == DM_ROW else None)
            if e["low_run"]:
                text += f"  ·  three low in a row at {self.fmt_time(e['low_run'][0])[:8]} ({', '.join(str(f) for f in e['low_run'][1])})"
            self.luck_list.addItem(text)
        for who, n in no_face(self.rows, self._counted_rows()):   # v2.161: said, so nobody is missing without a reason
            self.luck_list.addItem(f"{self.dm_label if who == DM_ROW else who}: {n} d20 roll{'' if n == 1 else 's'} heard, but never the die itself, only totals or results: no average can be made.")
        if not self.luck_list.count():
            self.luck_list.addItem("No d20 faces on ticked rows yet: tick ✓ more rows, or tick the box below.")
        i = self.tabs.indexOf(self.luck_list.parentWidget())
        if i >= 0:
            self.tabs.setTabText(i, f"Luck ({sum(e['rolls'] for e in self.luck)} rolls)")

    def _fights_box(self, layout):
        """v2.84: the session's fights, one line each, and the chosen one below it: rounds, initiative, damage, killing
        blows, falls and getting back up, hit points."""
        self.fights = self.fights_of() if self.fights_of else []
        if not self.fights:
            return
        from PySide6.QtWidgets import QSplitter, QTextBrowser
        tbl = QTableWidget(0, 8)
        tbl.setHorizontalHeaderLabels(["Fight", "Start", "End", "Minutes", "Damage dealt", "Damage taken", "Kills", "Down"])
        tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tbl.setSelectionBehavior(QAbstractItemView.SelectRows); tbl.setSelectionMode(QAbstractItemView.SingleSelection)
        tbl.verticalHeader().setVisible(False); tbl.setWordWrap(False)
        hh = tbl.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents); hh.setSectionResizeMode(0, QHeaderView.Stretch)
        tbl.setToolTip("A fight goes on over a quiet spell of up to 10 minutes, until initiative is rolled again or the DM says it is over. A name or number with ? is a "
                       "suggestion not chosen yet in the roll finder." + (" Double-click a fight to go to its start in the editor." if self.go else ""))
        self.fight_table, self.fight_page = tbl, QTextBrowser()
        self.fight_name, self.fight_contest = QPushButton("Name this fight…"), QPushButton()
        self.fight_name.setToolTip("Give the fight a title (kept with the session's events, and used in the session note).")
        self.fight_contest.setToolTip("For a contest, a race or a dice game: its attacks, damage and falls are left out of the combat stats. "
                                      "The rolls themselves still count. Press again to take it back.")
        self.fight_name.setVisible(bool(self.name_fight)); self.fight_contest.setVisible(bool(self.set_contest))
        self.fight_name.clicked.connect(self._name_the_fight)
        self.fight_contest.clicked.connect(lambda: self.set_contest(self._fight(), not self._fight()["contest"]))
        split = QSplitter(Qt.Vertical); split.addWidget(tbl); split.addWidget(self.fight_page)
        split.setSizes([170, 420]); split.setStretchFactor(1, 1)
        row = QHBoxLayout(); row.addWidget(self.fight_name); row.addWidget(self.fight_contest); row.addStretch()
        layout.addWidget(split, 1); layout.addLayout(row)
        self._fill_fights()
        tbl.itemSelectionChanged.connect(self._show_fight)
        if self.go:
            tbl.cellDoubleClicked.connect(lambda r, _c: self.go(float(self.fights[r]["start"]), ""))
        tbl.selectRow(0)
        self.tabs.setTabText(self.tabs.indexOf(layout.parentWidget()), f"Fights ({sum(1 for f in self.fights if not f['contest'])})")

    def _fill_fights(self):
        from .fight_log import heading
        count = lambda items: f"{len(items)}" + ("" if all(x["sure"] for x in items) else "?")
        self.fight_table.setRowCount(len(self.fights))
        for i, f in enumerate(self.fights):
            name = heading(f, i + 1) + (" (contest or game)" if f["contest"] else " ⚑" if f["maybe_contest"] or f["missed"] else "")
            for c, v in enumerate((name, self.fmt_time(f["start"])[:8], self.fmt_time(f["end"])[:8], f"{f['minutes']:g}", f["damage_dealt"], f["damage_taken"],
                                   count(f["kills"]), count(f["falls"]))):
                self.fight_table.setItem(i, c, QTableWidgetItem(str(v)))
        self.fight_table.resizeRowsToContents()

    def _fight(self):
        return self.fights[max(0, self.fight_table.currentRow())]

    def _show_fight(self):
        from .fight_log import details_html
        f = self._fight()
        self.fight_page.setHtml(details_html(f, self.fights.index(f) + 1, lambda t: self.fmt_time(float(t))[:8]))
        self.fight_contest.setText("It was a fight" if f["contest"] else "Not a fight (contest or game)")

    def _name_the_fight(self):
        f = self._fight()
        event = self.name_fight(self, f)
        if event:
            from .activity_log import result
            result("Fight named")
            f["event"], f["title"] = event, event["title"]
            self._fill_fights(); self._show_fight()

    def show_fights(self, start):
        """The Fights tab with the fight nearest to a time."""
        if not getattr(self, "fight_table", None):
            return
        self.tabs.setCurrentWidget(self.fight_table.parentWidget().parentWidget())
        self.fight_table.selectRow(min(range(len(self.fights)), key=lambda i: abs(self.fights[i]["start"] - start)))

    def _combat_box(self, layout):
        """v2.53: who killed what, who went down or died and to what, and damage by target (from Target / by and Result).
        v2.59: a table (What, When, Who, Target / by, Details) instead of one line of text each, and the suggestions not
        chosen yet are counted in the title (they were invisible, so a session with kills showed 0)."""
        log = combat_log(self.rows)
        rows = []   # (what, when, who, target, details, moment or None)
        when = lambda m: (f"{m['session']} · " if m.get("session") else "") + self.fmt_time(float(m["start"]))[:8]
        for m in log["kills"]:
            rows.append(("Kill", when(m), m["killer"], m["target"], "", m))
        for m in log["falls"]:
            rows.append(("Died" if m["what"] == "died" else "Went down", when(m), m["who"], m["cause"], "", m))
        # v2.75: death saves counted per fall (passes, failures, how it ended and who healed)
        from .death_saves import death_saves, tally, ending
        for f in death_saves(self.rows):
            if f["saves"]:
                how = ending(f, lambda t: self.fmt_time(float(t))[:8]) or "ending not in the rows"
                rows.append(("Death saves", when(f), f["who"], f["by"] or f["cause"], f"{len(f['saves'])} rolled: {tally(f)} · {how}", f))
        # v2.55: each enemy: its damage and who dealt it, hits and misses on it, who killed it, its AC from the table
        bounds = creature_ac_bounds(self.rows)
        enemies = enemy_tally(self.rows)
        blocks = {}   # v2.84 (N131): what the books say, apart from what the table shows
        if enemies and callable(self.stat_blocks):
            try:
                blocks = self.stat_blocks(sorted({e["target"] for e in enemies}))
            except Exception:
                blocks = {}
        from .stat_blocks import book_text
        for e in enemies:
            by = ", ".join(f"{w} {n}" for w, n in sorted(e["by"].items(), key=lambda kv: -kv[1]))
            parts = [f"took {e['damage']} damage ({by})"] if by else []
            if e["hits"] or e["misses"]:
                parts.append(f"{e['hits']} hit(s), {e['misses']} miss(es) on it")
            b = bounds.get(e["target"].casefold())
            if b and b["clash"]:
                parts.append("AC: hits and misses disagree ⚑")
            elif b and (b["low"] or b["high"]):
                parts.append(f"AC {b['low']}–{b['high']}" if b["low"] and b["high"] and b["low"] < b["high"] else
                             f"AC {b['high']}" if b["low"] and b["high"] else
                             f"AC {b['high']} or less" if b["high"] else f"AC {b['low']} or more")
            if e["killed_by"]:
                parts.append(f"killed by {e['killed_by']} at {self.fmt_time(e['killed_at'])[:8]}")
            elif e["last_hit"]:
                parts.append(f"last damage by {e['last_hit']} (no kill set)")
            said = book_text(blocks.get(e["target"]), e, [r for r in self.rows if (r.get("session") or "") == (e["session"] or "")])
            if said:
                parts.append(said)
            moment = {"start": e["killed_at"] if e["killed_at"] is not None else e["first"], "session": e["session"]}
            rows.append(("Enemy", when(moment), "", e["target"], " · ".join(parts), moment))
        keys = log.get("keys", {})   # v2.60: the roll finder rows behind each damage line
        for (who, target), n in sorted(log["damage_by_target"].items(), key=lambda kv: (-kv[1], kv[0])):
            rows.append(("Damage dealt", "", who, "no target set" if target == "(target not set)" else target, str(n), None,
                         keys.get(("dealt", who, target), [])))
        for (who, source), n in sorted(log["damage_from"].items(), key=lambda kv: (-kv[1], kv[0])):
            rows.append(("Damage taken", "", who, "not set" if source == "(not set)" else source, str(n), None,
                         keys.get(("taken", who, source), [])))
        suggested = sum(1 for r in self.rows if r.get("effect_suggest") and not r.get("effect"))
        if not rows and not suggested:
            return
        box = QGroupBox(f"Combat ({len(log['kills'])} kill(s), {sum(1 for m in log['falls'] if m['what'] == 'down')} down, "
                        f"{sum(1 for m in log['falls'] if m['what'] == 'died')} died"
                        + (f"; {suggested} suggested in grey in the roll finder, not chosen yet" if suggested else "") + ")")
        bl = QVBoxLayout(box)
        tbl = QTableWidget(len(rows), 5)
        tbl.setHorizontalHeaderLabels(["What", "When", "Who", "Target / by", "Details"])
        tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        tbl.verticalHeader().setVisible(False)
        for i, row in enumerate(rows):
            for c, v in enumerate(row[:5]):
                tbl.setItem(i, c, QTableWidgetItem(str(v)))
        hh = tbl.horizontalHeader()
        for c in range(4):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        tbl.setWordWrap(True); tbl.setTextElideMode(Qt.ElideNone)   # v2.84: long details wrap (their end was cut off)
        self._combat_timer = QTimer(self); self._combat_timer.setSingleShot(True); self._combat_timer.setInterval(60)
        self._combat_timer.timeout.connect(tbl.resizeRowsToContents)
        hh.sectionResized.connect(lambda c, *_: self._combat_timer.start() if c == 4 else None)
        tbl.setToolTip("From Target / by and Result in the roll finder: only what you set is counted (a grey suggestion "
                       "counts once you choose it, or right-click a row → Use the suggestions in this fight). Enemy rows: "
                       "the damage dealt to it, hits and misses on it, its AC as the hits and misses show it, and who killed it. "
                       "\"no target set\": damage with no Target / by yet."
                       + (" Double-click a kill, a fall or an enemy to go to it in the editor." if self.go else "")
                       + (" Double-click a Damage dealt or Damage taken line to show only those rows in the roll finder "
                          "(to set their Target / by)." if self.show_only else ""))
        if self.go or self.show_only:
            def go(r, _c, ls=rows):
                m = ls[r][5]
                if m and self.go:
                    self.go(float(m["start"]), m.get("session", ""))
                elif len(ls[r]) > 6 and ls[r][6] and self.show_only:
                    self.show_only(ls[r][6], f"{ls[r][2]}, {ls[r][0].lower()}, {ls[r][3]}")
                    self.accept()
            tbl.cellDoubleClicked.connect(go)
        self.combat_list = tbl
        bl.addWidget(tbl); layout.addWidget(box)
        i = self.tabs.indexOf(layout.parentWidget()) if hasattr(self, "tabs") else -1
        if i >= 0:
            self.tabs.setTabText(i, f"Combat ({len(rows)})")

    def _details(self, table, r, c):
        """v2.44: the rolls behind one number."""
        if c < 1 or not self.rows:
            return
        if getattr(self, "_across", False):   # v2.73: characters across the top
            who, (key, label) = self._stat_people[c - 1], self._stat_keys[r]
            shown_who = self.dm_label if who == DM_ROW else who
        else:
            who, (key, label) = table.item(r, 0).data(Qt.UserRole), self._stat_keys[c - 1]
            shown_who = table.item(r, 0).text()
        found = stat_rows(getattr(self, "counted", self.rows), who, key)   # v2.97: only ticked ones when only those are counted
        dlg = QDialog(self); dlg.setWindowTitle(f"{shown_who}: {summary_label(label)} ({len(found)})"); from .window_state import fit_screen; fit_screen(dlg, 1000, 420)
        lay = QVBoxLayout(dlg)
        many = any(x.get("session") for x in found)
        heads = (["Session"] if many else []) + ["Time", "Roll", "Number", "Pass / fail", "What was said", "Note"]
        t2 = QTableWidget(len(found), len(heads)); t2.setHorizontalHeaderLabels(heads)
        t2.setEditTriggers(QAbstractItemView.NoEditTriggers); t2.setWordWrap(True)
        h = t2.horizontalHeader()
        for i in range(len(heads)):
            h.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(len(heads) - 2, QHeaderView.Stretch)
        for i, x in enumerate(found):
            number = x.get("damage") if x.get("damage") is not None else (x.get("amount") if x.get("kind") == "taken" else x.get("total"))
            if x.get("nat"):
                number = f"natural {x['nat']}" + (" ×2" if (x.get("nat_dice") or 1) > 1 else "")
            vals = ([x.get("session", "")] if many else []) + [
                self.fmt_time(float(x.get("start") or 0))[:8], x.get("check") or ("Damage taken" if x.get("kind") == "taken" else ""),
                "" if number is None else str(number), {"pass": "Pass / hit", "fail": "Fail / miss"}.get(x.get("outcome"), ""),
                x.get("text", ""), x.get("note") or x.get("reason") or ""]
            for j, v in enumerate(vals):
                t2.setItem(i, j, QTableWidgetItem(str(v)))
        t2.resizeRowsToContents()
        if self.open_row:
            hint = QLabel("Double-click a roll to open its transcript at that line. After correcting a speaker there, open that "
                          "session's roll finder once so these totals are counted again.")
            t2.cellDoubleClicked.connect(lambda i, _c, rows=found, d=dlg: (setattr(self, "_wanted", rows[i]), d.accept()))
        else:
            hint = QLabel("Find a row in the roll finder by its time to listen to it or change it.")
        hint.setWordWrap(True); lay.addWidget(hint)
        lay.addWidget(t2, 1)
        b = QDialogButtonBox(QDialogButtonBox.Close); b.rejected.connect(dlg.reject); lay.addWidget(b)
        self._wanted = None
        dlg.exec()
        if self._wanted is not None:   # close the summary first: it would block the editor
            wanted, opener = self._wanted, self.open_row
            self.accept()
            QTimer.singleShot(0, lambda: opener(wanted))


from .roll_form import AddRollDialog   # v2.129: the Add / Edit roll window has a file of its own


def _mix_up(x):
    """A note that says something may be wrong (shown red), not one that only explains the numbers."""
    return bool(x.get("odd") and not x.get("info_only") and not x["odd"].startswith(INFO_NOTES))


NO_ROW = ("ac|", "award|", "fight|", "covered|", "possible|")   # v2.84: choices that are not about one row
def target_from(window, seg, main):
    """v2.126: (name, line) of who the next attack is aimed at, from the lines just before and after its number."""
    from .context_clues import target_from_context
    dm, sids, names = window._dm_sids(), window._sids_of(main), getattr(window, "_enemy_names", {})
    for t in (float(seg["end"]) + 12, float(seg["start"])):   # "…and this one goes to the archer" often follows the number
        name, line = target_from_context([s for s in window.segments if float(s["start"]) >= float(seg["start"]) - 20], t, names, sids, dm)
        if name and name != (main.get("vs") or ""):
            return name, line
    return "", None


FIELD_NAMES = {"not_same": "Not the same roll as", "leap_line": "Set off another attack", "leap_next": "The attack it set off", "title": "Award's title", "places": "Enemies in the initiative order", "contest": "Contest or game", "possible_dismissed": "Possible roll dismissed", "linked": "Linked to a later number", "group_under": "In the folder of", "covered": "No rolls here (stretch)","note": "Note", "result_line": "Result line", "target_line": "Target line", "intent": "What for", "reason": "Why not counted", "checked": "✓ Checked", "outcome": "Pass / fail", "who": "Who", "adv": "Adv / Dis", "check": "Asked for", "used": "Used", "added": "Added roll",
               "ac": "AC", "target": "Target / by", "effect": "Result", "against_adv": "Their Adv / Dis"}
EFFECTS_LABEL = {"hurt": "Damaged", "killed": "Killed it", "down": "Went down", "died": "Died"}


class CorrectionsDialog(QDialog):
    """v2.69: "What you corrected": the session's corrections grouped by what the finder got wrong, biggest group
    first. Double-click one to go to its row. Copy as text for notes. It changes nothing."""

    def __init__(self, groups, fmt_time, parent=None, go=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QTreeWidget
        self.fmt_time, self.go = fmt_time, go
        self.setWindowTitle("What you corrected"); from .window_state import fit_screen; fit_screen(self, 980, 600)
        lay = QVBoxLayout(self)
        self.head = QLabel(); self.head.setWordWrap(True); lay.addWidget(self.head)
        self.tree = QTreeWidget(); self.tree.setHeaderLabels(["Time", "Who", "Asked for", "Was → now", "Said", "Note"])
        self.tree.setAlternatingRowColors(True); self.tree.setWordWrap(True)
        self.tree.itemDoubleClicked.connect(self._go)
        lay.addWidget(self.tree, 1)
        row = QHBoxLayout()
        copy = QPushButton("Copy as text"); copy.clicked.connect(self._copy)
        copy.setToolTip("The whole report as text (Markdown), to paste into your notes.")
        close = QPushButton("Close"); close.clicked.connect(self.close)
        self.note = QLabel("Double-click a line to go to its row. To undo one, use Your changes… (newest first)."); tone(self.note, "dim")
        row.addWidget(copy)
        if parent is not None and hasattr(parent, "_your_changes"):   # v2.72: this list is grouped; undo is in Your changes
            undo = QPushButton("Your changes… (newest first, Undo)"); undo.clicked.connect(parent._your_changes)
            undo.setToolTip("The same choices in the order you made them, newest first, with Undo.")
            row.addWidget(undo)
        row.addWidget(self.note, 1); row.addWidget(close); lay.addLayout(row)
        self.fill(groups)
        from .window_state import finish; finish(self, own=False)

    def fill(self, groups):
        from PySide6.QtWidgets import QTreeWidgetItem
        from .corrections import by_kind, headline
        self.groups = groups
        self.head.setText(headline(groups))
        self.tree.clear()
        for g in groups:
            kinds = by_kind(g["items"], "now" if g["key"] == "check" else "what") if g["key"] != "dismissed" else []
            top = QTreeWidgetItem([f"{g['title']}: {len(g['items'])}"])
            top.setFirstColumnSpanned(True); top.setToolTip(0, g["hint"])
            f = top.font(0); f.setBold(True); top.setFont(0, f)
            self.tree.addTopLevelItem(top); top.setFirstColumnSpanned(True)
            if kinds:
                k = QTreeWidgetItem(["By kind: " + ", ".join(f"{name} {n}" for name, n in kinds[:8])])
                top.addChild(k); k.setFirstColumnSpanned(True)
            for it in g["items"]:
                change = f"{it['was'] or '—'} → {it['now'] or '—'}" if (it["was"] or it["now"]) else ""
                child = QTreeWidgetItem([self.fmt_time(it["t"])[:8], it["who"], it["what"], change, it["said"][:120], it["note"][:160]])
                child.setData(0, Qt.UserRole, it.get("edit_id")); child.setToolTip(4, it["said"]); child.setToolTip(5, it["note"])
                top.addChild(child)
            top.setExpanded(True)
        for c in range(4):
            self.tree.resizeColumnToContents(c)
        self.tree.setColumnWidth(4, 320)

    def _go(self, item, _col=0):
        eid = item.data(0, Qt.UserRole)
        if eid and self.go:
            self.go(eid)

    def _copy(self):
        from PySide6.QtWidgets import QApplication
        from .corrections import report_text
        QApplication.clipboard().setText(report_text(self.groups, lambda t: self.fmt_time(t)[:8]))
        from .notices import notify
        notify("The report is on the clipboard.", self)


class YourChangesDialog(QDialog):
    """v2.46: the choices you made in the roll finder, newest first; tick and Undo the ones made by accident."""

    def __init__(self, items, fmt_time, parent=None):
        super().__init__(parent)
        import json
        self.items = sorted(items, key=lambda i: (i["when"] or "", -i.get("t", _key_time(i["key"]))), reverse=True)
        # v2.130: a tick keeps up to five choices at once: one line for what was set together on one row
        self.together, at = [], {}
        for it in self.items:
            k = (it["key"], str(it["when"] or "")[:19]) if it["when"] and it["field"] != "added" and not it.get("move_to") and it["row"] is not None else id(it)
            if k in at:
                at[k].append(it)
            else:
                at[k] = [it]; self.together.append(at[k])
        self.setWindowTitle(f"Your changes ({len(items)})")
        from .window_state import fit_screen; fit_screen(self, 1100, 520)
        lay = QVBoxLayout(self)
        tip = QLabel("Every choice you made in this transcript's roll finder, newest first. Tick any made by accident (a list "
                     "changed while scrolling, for example) and press Undo ticked: the row goes back to the finder's own guess. "
                     "Choices made before v2.46 have no time and are listed last, in the order of the session.")
        tip.setWordWrap(True); lay.addWidget(tip)
        heads = ["Tick", "Changed", "Roll at", "What", "Set to", "What was said"]
        self.table = QTableWidget(len(self.together), len(heads)); self.table.setHorizontalHeaderLabels(heads)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setWordWrap(True); self.table.setTextElideMode(Qt.ElideRight)
        h = self.table.horizontalHeader()
        for c in range(len(heads)):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(4, QHeaderView.Stretch); h.setSectionResizeMode(5, QHeaderView.Stretch)   # half each: a long added roll took all the width
        labels = {v: l for l, v in OUTCOMES + DM_OUTCOMES + DAMAGE_OUTCOMES if v}
        labels.update({v: l for l, v in ADV if v})
        self.boxes = []
        def told(it):
            value = it["value"]
            if it["field"] == "outcome":
                value = labels.get(value, value)
            elif it["field"] == "adv":
                value = labels.get(value.strip("-"), "Normal")
            elif it["field"] == "added":
                try:
                    from .manual_roll import fields_text   # v2.82 (N74): every field you filled
                    value = fields_text(json.loads(value))
                except Exception:
                    pass
            return value
        name = lambda it: FIELD_NAMES.get(it["field"], it["field"])
        for r, group in enumerate(self.together):
            box = QCheckBox(); self.table.setCellWidget(r, 0, box); self.boxes.append(box)
            it = group[0]
            x = it["row"]
            what = name(it) if len(group) == 1 else check_label(x["check"]) if x.get("type") == "roll" else "Several"
            value = told(it) if len(group) == 1 else " · ".join("✓ Checked" if g["field"] == "checked" else f"{name(g)}: {told(g)}" for g in group)
            when = str(it["when"] or "")[:19].replace("T", " ")
            said = (x["result"] or {}).get("text") if x and x.get("type") == "roll" and x.get("result") else (
                (x["event"]["ask_text"] if x and x.get("type") == "roll" else (x or {}).get("taken", {}).get("text", "")) if x else "")
            start = x["start"] if x else it.get("t", _key_time(it["key"]))
            if x is None and it.get("move_row"):
                y = it["move_row"]
                said = (f"⚠ no row has this choice now: the roll is found differently. Re-attach puts it on the row at "
                        f"{fmt_time(y['start'])[:8]}: “{((y.get('result') or {}).get('text') or y['event'].get('ask_text', ''))[:80]}”")
            elif x is None and it["field"] != "added" and not it["key"].startswith(NO_ROW):
                said = "⚠ no row has this choice now, and none is near that time"
            if it["key"].startswith("ac|"):
                said = f"AC for {it['key'][3:]} in this session"
            for c, v in enumerate([when or "—", fmt_time(float(start))[:8], what, value, said or ""], 1):
                self.table.setItem(r, c, QTableWidgetItem(str(v)))
        self._row_timer = QTimer(self); self._row_timer.setSingleShot(True); self._row_timer.setInterval(60); self._row_timer.timeout.connect(self.table.resizeRowsToContents)
        h.sectionResized.connect(lambda c, *_: self._row_timer.start() if c >= 4 else None)   # heights once the widths are known (rows were very tall)
        lay.addWidget(self.table, 1)
        b = QDialogButtonBox(QDialogButtonBox.Close)
        undo = b.addButton("Undo ticked…", QDialogButtonBox.ActionRole); undo.clicked.connect(self._undo)
        move = b.addButton("Re-attach ticked", QDialogButtonBox.ActionRole); move.clicked.connect(self._move)
        move.setToolTip("For choices marked ⚠: put them on the row the roll is found at now.")
        move.setEnabled(any(i.get("move_to") for i in self.items))
        b.rejected.connect(self.reject); lay.addWidget(b)
        self._undone, self._moved = [], []

    def _undo(self):
        picked = [(it["key"], it["field"]) for r, b in enumerate(self.boxes) if b.isChecked() for it in self.together[r]]
        if not picked:
            QMessageBox.information(self, "Undo", "Tick the changes to undo first."); return
        if QMessageBox.question(self, "Undo", f"Undo {len(picked)} change(s)? Those rows go back to the finder's own guess "
                                "(an added roll is removed).", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        self._undone = picked
        self.accept()

    def undone(self):
        return self._undone

    def _move(self):
        picked = [it for r, b in enumerate(self.boxes) if b.isChecked() for it in self.together[r] if it.get("move_to")]
        if not picked:
            QMessageBox.information(self, "Re-attach", "Tick the choices marked ⚠ to put them on the row the roll is found at now."); return
        self._moved = picked
        self.accept()

    def moved(self):
        return self._moved


def _key_time(key, line_times=None):
    """The time a choice's key points at. v2.52: "line:<edit_id>|n" keys take their line's start (line_times)."""
    key = str(key)
    if key.split("|", 1)[0] in ("scene", "intent", "ask", "result", "against", "target", "leap"):   # v2.57: a check's folder
        key = key.split("|", 1)[1]
    if key.startswith("line:"):
        return float((line_times or {}).get(key[5:].split("|")[0], 0.0))
    try:
        return float(key.split("|")[1] if key.startswith("taken|") else key.split("|")[0])
    except (ValueError, IndexError):
        return 0.0
