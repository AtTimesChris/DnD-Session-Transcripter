"""The Add / Edit roll window (v2.46; v2.129: a file of its own and a new order): who and what, the dice, the result, where it was said, the
note. Each kind of roll shows its own few boxes; the rest are under More, or shown once something is in them. What each kind asks is from
the 2024 rules (docs/DESIGN_NOTES "What each roll needs"). The phone fills in this same window (phone_desk)."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout, QWidget)

from .theme import tone

LINE_LABEL = 150   # v2.68: letters of a line shown in the Add roll window's line lists


class LineCombo(QComboBox):
    """v2.68: a list of transcript lines. With no line chosen it opens scrolled to the roll's line (it opened at the
    top, minutes away); the list is as wide as the screen allows so a long line can be read."""

    def __init__(self, anchor=None, parent=None):
        super().__init__(parent)
        self._anchor = anchor

    def showPopup(self):
        view = self.view()
        try:
            screen = self.screen().availableGeometry().width() if self.screen() else 1600
            view.setMinimumWidth(min(max(self.width(), view.sizeHintForColumn(0) + 30), int(screen * 0.7)))
        except Exception:
            pass
        super().showPopup()
        if not self.currentData():
            i = self.findData(self._anchor() if callable(self._anchor) else self._anchor)
            if i >= 0:
                from PySide6.QtWidgets import QAbstractItemView as _V
                view.scrollTo(self.model().index(i, 0), _V.PositionAtCenter)
                view.setCurrentIndex(self.model().index(i, 0))


def resists(creature, name, kind=""):
    """v2.132: what the book says of this creature and this type of damage (of every type when none is chosen); "" when nothing."""
    c, kind, name = creature or {}, kind.strip().casefold(), name.strip()
    parts = []
    for k, word in (("resists", "resists"), ("vulnerable", "is vulnerable to"), ("immune", "is immune to")):
        of = [t.lower() for t in c.get(k) or () if not kind or t.casefold() == kind]
        if of:
            parts.append(f"{word} {', '.join(of)}")
    return f"{name} {'; '.join(parts)} ({c['book']}). Was the number said before that?" if parts else ""


class AddRollDialog(QDialog):
    """v2.46: a roll the finder missed, added at one line; v2.63.1: also any roll it found. It does not block the editor (opened with
    show(); exec() still works)."""

    ADV = [("Normal", ""), ("Advantage", "adv"), ("Disadvantage", "dis"), ("Both (straight)", "both")]
    OUT = [("not said", ""), ("Pass / hit", "pass"), ("Fail / miss", "fail")]
    EFFECT = [("—", ""), ("Damaged", "hurt"), ("Killed it", "killed"), ("Went down", "down"), ("Died", "died")]
    WAS = [("", ""), ("a bad roll", "bad"), ("a good roll", "good")]
    TAKEN = [("the number said", ""), ("half of it (resistance)", "half"), ("double it (vulnerability)", "double"), ("none of it (immune)", "none")]
    SLOTS = ("ask", "intent", "roll", "damage", "damage2", "leap", "target", "result")

    def __init__(self, people, line_text, time_text, parent=None, lines=None, anchor_id=None, targets=(), attacks=(),
                 custom_types=(), existing=None, preselect=None, fmt_time=None, who_of=None, editor_line=None,
                 lines_fn=None, ac_for=None, title=None, goes_on=None, everybody=None, play=None, guess=None, creature=None, down=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QFormLayout, QScrollArea, QToolButton
        from PySide6.QtGui import QIntValidator, QGuiApplication, QKeySequence, QShortcut
        from .manual_roll import CONDITIONS, COVER, DAMAGE_TYPES, DICE, EXTRA_DAMAGE, type_names
        self.lines = list(lines or [])
        self.fmt = fmt_time or (lambda t: f"{t:.0f}s")
        self.who_of = who_of or (lambda sid: sid)
        self.editor_line, self.lines_fn, self.ac_for, self.play = editor_line, lines_fn, ac_for, play
        self.goes_on = goes_on or (lambda used, who: True)   # v2.126: can this attack set off another?
        known = {}   # each asked once while the window is open
        self._creature = creature or (lambda name: None)
        self._down = lambda who: known[who] if who in known else known.setdefault(who, down(who) if down and who else "")
        self._everybody, self.and_next, self._filling = everybody, False, True
        self._anchor_t = float(self.lines[0]["start"]) if self.lines else 0.0
        a = dict(existing or {})
        pre = dict(a.get("lines") or {})
        pre.update(preselect or {})
        for k, v in (guess or {}).items():   # v2.129: the parts the lines around it seem to have (as the phone does)
            pre.setdefault(k, v)
        self._anchor_id = anchor_id or pre.get("roll") or pre.get("ask")
        if anchor_id and not pre.get("roll"):
            pre["roll"] = anchor_id
        self.setWindowTitle(title or ("Edit roll" if a.get("_editing") else "Add roll here"))
        outer = QVBoxLayout(self)
        top = QHBoxLayout()
        about = QLabel(f"{time_text}  “{line_text[:160]}”"); about.setWordWrap(True); top.addWidget(about, 1)
        about.setToolTip("Fill in what you know; the rest can stay empty. The editor stays usable while this window is open.")
        if play and self.lines:
            hear = QPushButton("▶ Play the roll"); hear.setToolTip("From its first line to its last."); hear.clicked.connect(self._play_all); top.addWidget(hear)
        outer.addLayout(top)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget(); scroll.setWidget(body); lay = QVBoxLayout(body); outer.addWidget(scroll, 1)

        def num(placeholder, lo=-99, hi=999):
            w = QLineEdit(); w.setValidator(QIntValidator(lo, hi, w)); w.setPlaceholderText(placeholder); w.setMaximumWidth(140)
            return w

        def combo(editable=False, items=()):
            c = QComboBox(); c.setEditable(editable)
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); c.setMinimumContentsLength(14 if items else 18)
            for it in items:
                c.addItem(*it) if isinstance(it, tuple) else c.addItem(it)
            return c

        def line_combo():
            # v2.68: a list of lines opens at the roll's own line when none is chosen yet, and is wide enough to read
            c = LineCombo(lambda: self._anchor_id); c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            c.setMinimumContentsLength(18)
            return c

        def form(parent=None):
            f = QFormLayout(parent) if parent is not None else QFormLayout()
            f.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            return f

        def side(*ws, stretch=0):
            w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0)
            for n, x in enumerate(ws):
                h.addWidget(QLabel(x) if isinstance(x, str) else x, 1 if n == stretch else 0)
            if stretch < 0:
                h.addStretch()   # a number stays at the left when what is beside it is hidden
            return w

        # ---- who and what, and the dice
        self.form = f = form()
        self.kind = combo(True); self.kind.addItems(type_names(custom_types))
        self.kind.setToolTip("What kind of roll. Type a new name (e.g. “Wild magic”) to add a type of your own: kept for "
                             "this campaign and offered in Asked for too.")
        self.who = combo(True, [""] + list(people)); self.who.setToolTip("Who rolled, or for a DM attack, who was attacked.")
        self.versus = combo(True, [""] + list(targets)); self.versus.setToolTip("Who or what it was tried on: the one lied to, the guard sneaked past, the door.")
        self.versus.lineEdit().setPlaceholderText("nobody in particular")
        self.number = num("not said")
        self.nat = combo(items=[("—", None), ("natural 20", 20), ("natural 1", 1)])
        self.die = combo(items=[(f"d{d}", d) for d in DICE])
        self.die.setCurrentIndex(self.die.findData(20))
        self.die.setToolTip("The dice rolled (loot can be any dice from the loot table). A type of your own on one d20 "
                            "counts in the d20 stats.")
        self.count = num("1", 1, 99); self.count.setMaximumWidth(60); self.count.setToolTip("How many dice (2 for 2d6).")
        die_row = side(self.count, "×", self.die, stretch=2)
        self.adv = combo(items=self.ADV)
        self.other_die = num("the other die"); self.other_die.setToolTip("With advantage or disadvantage: the die that did not count, if it was said.")
        adv_row = side(self.adv, self.other_die)
        self.added_what = combo(True); self.added_what.lineEdit().setPlaceholderText("Bardic Inspiration, Guidance, Bless…")
        self.added_amount = num("how much")
        added_row = side(self.added_what, self.added_amount); added_row.setToolTip("Dice rolled on top of the d20. The number above is the total with them in it.")
        self._rows = {}
        for key, label, w in (("kind", "Roll", self.kind), ("who", "Who", self.who), ("versus", "Against", self.versus), ("number", "Number (total)", self.number),
                              ("nat", "Natural", self.nat), ("die", "Dice", die_row), ("adv", "Adv / Dis", adv_row), ("added", "Added to it", added_row)):
            f.addRow(label, w); self._rows[key] = w
        lay.addLayout(f)

        # ---- rolled again
        self.hint_row = QWidget(); hh = QHBoxLayout(self.hint_row); hh.setContentsMargins(0, 0, 0, 0)
        self.hint = QLabel(); self.hint.setWordWrap(True); tone(self.hint, "notice"); hh.addWidget(self.hint, 1)
        self.hint_yes = QPushButton("Yes, rolled again"); self.hint_yes.clicked.connect(self._take_hint); hh.addWidget(self.hint_yes)
        lay.addWidget(self.hint_row); self._hint = None
        self.reroll_box = QGroupBox("Rolled again (Lucky, Heroic Inspiration…)")
        rf = form(self.reroll_box)
        self.reroll_box.setCheckable(True); self.reroll_box.setChecked(False); self.reroll_box.toggled.connect(self._show_fields)
        self.reroll_box.setToolTip("Tick when dice were rolled again. The number above is the one that counts; here is the one that did not.")
        self._reroll_rows, self.rerolls, self.was = [], [], []
        for n in range(3):
            nb = num("not heard"); natc = combo(items=[("—", None), ("nat 20", 20), ("nat 1", 1)]); was = combo(items=self.WAS)
            was.setItemText(0, "how it was"); was.setToolTip("When the number was never said but you know it was bad (or good).")
            ln = line_combo(); self._fill_lines(ln, empty="its line —")
            row = side(nb, was, natc, ln, stretch=3)
            self.rerolls.append((nb, natc, ln)); self.was.append(was); self._reroll_rows.append(row)
            rf.addRow(("First roll", "Second roll", "Third roll")[n], row)
            nb.textChanged.connect(self._show_fields)
            for c in (was, natc, ln):
                c.currentIndexChanged.connect(self._show_fields)
        self.again_how = combo(True); self.again_how.lineEdit().setPlaceholderText("what let it be rolled again")
        self.again_line = line_combo(); self._fill_lines(self.again_line, empty="said on —")
        self._again_row = side(self.again_how, self.again_line, stretch=1); rf.addRow("Then", self._again_row)
        lay.addWidget(self.reroll_box)

        # ---- what came of it: an attack (also the DM's)
        self.combat = QGroupBox("Attack")
        cf = self.combat_form = form(self.combat)
        self.target = combo(True, [""] + list(targets))
        self.used = QLineEdit(); self.used.setPlaceholderText("weapon or spell, e.g. Rapier, Booming Blade")
        self.outcome = combo(items=self.OUT); self.outcome.setToolTip("Left on “not said”: a natural 20 hits and a natural 1 misses.")
        self.crit = QCheckBox("Critical hit"); self.crit.setToolTip("A natural 20 is one by itself. Tick it for a critical on a 19, or on somebody paralyzed or unconscious.")
        self.damage = num("not said", 0)
        self.damage_type = combo(True, [""] + list(DAMAGE_TYPES)); self.damage_type.lineEdit().setPlaceholderText("type")
        self.effect = combo(items=self.EFFECT)
        self.after = combo(True, [""] + list(CONDITIONS)); self.after.lineEdit().setPlaceholderText("prone, poisoned, knocked out, its speed…")
        self.after.setToolTip("What else happened to them: a condition, a weapon's mastery (Topple, Sap, Slow, Push), knocked out instead of killed.")
        self.ac = num("not said", 0, 40)
        self.shield = QCheckBox("Shield cast (+5 AC)")
        self.cover = combo(items=[("no cover", "")] + [(f"{k} cover (+{v} AC)", k) for k, v in COVER.items() if k])
        # v2.65: extra damage that came with the attack (Sneak Attack, Divine Smite…), part of the damage given
        self.extra_from = combo(True, [""] + EXTRA_DAMAGE)
        self.extra_from.setToolTip("Extra damage that came with this attack (Sneak Attack, Divine Smite, Hunter's Mark…): "
                                   "type another if it is not listed. Its amount is part of Damage given.")
        self.extra_damage = num("its part", 0)
        # v2.132: resistance, vulnerability, immunity: only when you say the number was said before it
        self.taken_as, self.dealt_as = combo(items=self.TAKEN), combo(items=self.TAKEN)
        for w in (self.taken_as, self.dealt_as):
            w.setToolTip("What was taken of it. Leave “the number said” when the DM had already halved it.")
        self.book_hint, self.dealt_hint = QLabel(), QLabel()
        for w in (self.book_hint, self.dealt_hint):
            w.setWordWrap(True); tone(w, "notice")
        self.while_down = QCheckBox("They were at 0 hit points: two failed death saves"); self.while_down.setToolTip("Your table's rule for damage at 0 hit points (the book says one, two on a critical hit).")
        self._combat = {}
        for key, label, w in (("target", "Target", self.target), ("used", "Used", self.used), ("outcome", "Hit / miss", side(self.outcome, self.crit)), ("damage", "Damage given", side(self.damage, self.damage_type, stretch=-1)),
                              ("taken_as", "Taken as", self.taken_as), ("book", "", self.book_hint), ("while_down", "", self.while_down), ("effect", "Result", self.effect), ("extra", "Extra damage", side(self.extra_from, self.extra_damage)), ("ac", "AC", side(self.ac, self.shield, self.cover, stretch=2)),
                              ("after", "Condition or effect", self.after)):
            cf.addRow(label, w); self._combat[key] = w
        self.target_label, self.damage_label = cf.labelForField(self.target), cf.labelForField(self._combat["damage"])
        lay.addWidget(self.combat)

        # damage, healing: what with, and to whom
        self.dealt_box = QGroupBox("Damage")
        df = self.dealt_form = form(self.dealt_box)
        self.hurt = combo(True, [""] + list(targets)); self.dealt_used = QLineEdit(); self.dealt_used.setPlaceholderText("weapon or spell")
        self.dealt_type = combo(True, [""] + list(DAMAGE_TYPES)); self.dealt_type.lineEdit().setPlaceholderText("type")
        self.link = combo(); self.link.addItem("— its own roll —", None)
        for label, st in attacks:
            self.link.addItem(label[:70], st)
        self.link.setToolTip("Damage that comes later from an attack already made (Booming Blade when the target moves): "
                             "pick that attack and this damage goes in its folder.")
        for label, w in (("To whom", self.hurt), ("Belongs to", self.link), ("Used", self.dealt_used), ("Damage type", self.dealt_type), ("Taken as", self.dealt_as), ("", self.dealt_hint)):
            df.addRow(label, w)
        lay.addWidget(self.dealt_box)

        # v2.65: a saving throw (and a concentration save: the DC from the damage taken)
        self.save_box = QGroupBox("Saving throw")
        sf = form(self.save_box)
        self.cause = combo(True, [""] + list(targets))
        self.cause.setToolTip("What it was against: the spell, trap or creature (Fireball, the hag's Frightful Presence…).")
        self.save_damage = num("not said", 0); self.save_type = combo(True, [""] + list(DAMAGE_TYPES)); self.save_type.lineEdit().setPlaceholderText("type")
        self.half = QCheckBox("Half damage on a pass")
        self._save_row = side(self.save_damage, self.save_type, stretch=-1)
        sf.addRow("Against", self.cause); sf.addRow("Damage taken", self._save_row); sf.addRow("", self.half)
        self.save_damage_label, self.cause_label = sf.labelForField(self._save_row), sf.labelForField(self.cause)
        lay.addWidget(self.save_box)

        # v2.65: a death save: worked out from the number (10 or more passes; natural 1 two failures, natural 20 up)
        self.death_box = QGroupBox("Death save")
        dl = form(self.death_box)
        self.death_text = QLabel(); self.death_text.setWordWrap(True); dl.addRow(self.death_text)
        self.death_after = combo(items=[("—", ""), ("Stable (the third success)", "Stable"), ("Died (the third failure)", "Died")]); dl.addRow("After it", self.death_after)
        lay.addWidget(self.death_box)

        # v2.128: initiative: a table of its own (InitiativeDialog)
        self.init_box = QGroupBox("Everybody's initiative")
        ig = QVBoxLayout(self.init_box)
        self.table_btn = QPushButton("Fill in everybody in one table…")
        self.table_btn.setToolTip("One row for each player and creature of this fight, with the numbers heard. This window closes without saving.")
        self.table_btn.clicked.connect(lambda: (self.reject(), everybody() if everybody else None))
        ig.addWidget(self.table_btn); lay.addWidget(self.init_box)

        # a check: pass or fail, a DC or the other side's rolls
        self.check_box = QGroupBox("What came of it")
        kf = self.check_form = form(self.check_box)
        self.check_outcome = combo(items=self.OUT)
        self.check_outcome.setItemText(1, "Pass"); self.check_outcome.setItemText(2, "Fail")
        self.check_outcome.setToolTip("Left on “not said”: worked out from the numbers (if it meets it beats).")
        self.check_after = combo(True, [""] + list(CONDITIONS)); self.check_after.lineEdit().setPlaceholderText("charmed, frightened, prone…")
        self.dc = num("no DC said", 0, 40)
        self.their_rolls = QCheckBox("The other side rolled too")
        self.their_rolls.setToolTip("Two sides rolling against each other (arm wrestling, stealth against perception): opens the boxes for their rolls.\n"
                                    "By the 2024 rules a grapple or a shove is a saving throw of the target, not a contest.")
        self.their_rolls.toggled.connect(self._show_fields)
        kf.addRow("Pass / fail", self.check_outcome); kf.addRow("Condition or effect", self.check_after); kf.addRow("DC", self.dc); kf.addRow("", self.their_rolls)
        self.against, self._against_rows = [], []
        for n in range(3):
            row = QWidget(); g = QGridLayout(row); g.setContentsMargins(0, 0, 0, 0)
            nb = num("their roll"); adv = combo(items=self.ADV)
            by = combo(True, [""] + list(targets)); by.setToolTip("Who rolled it (Guard 1, the captain…)")
            ln = line_combo(); self._fill_lines(ln, empty="its line —")
            g.addWidget(nb, 0, 0); g.addWidget(adv, 0, 1); g.addWidget(by, 0, 2); g.addWidget(ln, 1, 0, 1, 3)
            self.against.append((nb, adv, by, ln)); self._against_rows.append(row)
            kf.addRow(f"Their roll {n + 1}", row)
        lay.addWidget(self.check_box)

        # healing and loot
        self.heal_box = QGroupBox("Healing")
        hf = form(self.heal_box)
        self.healed = combo(True, [""] + list(people))
        from .roll_hints import HEAL_SOURCES
        self.heal_used = combo(True, [""] + [n for n, _rx in HEAL_SOURCES]); self.heal_used.lineEdit().setPlaceholderText("spell, potion, Hit Dice…")
        self.estimated = QCheckBox("Estimated: the amount was not said aloud")   # v2.73
        self.estimated.setToolTip("Tick when the number is your estimate (a die rolled silently). The summary counts it "
                                  "under Healing (estimated), apart from healing that was said.")
        self.temp = QCheckBox("Temporary hit points"); self.temp.setToolTip("They are no healing by the rules, so they are shown but not counted as healing.")
        hf.addRow("Healed", self.healed); hf.addRow("With", self.heal_used); hf.addRow("", self.temp); hf.addRow("", self.estimated)
        lay.addWidget(self.heal_box)
        self.loot_box = QGroupBox("Found")
        of = form(self.loot_box)
        self.found = QLineEdit(); self.found.setPlaceholderText("what was found, e.g. 30 gold and a silver ring")
        of.addRow("Found", self.found)
        lay.addWidget(self.loot_box)

        # ---- the lines: each list with ▶ and a ◀ button for the line selected in the editor
        self.lines_box = QGroupBox("Where it was said (◀ takes the line selected in the editor)")
        self.lines_form = lf = form(self.lines_box)
        self.slot, self._slot_rows = {}, {}
        for name in self.SLOTS:
            c = line_combo(); self._fill_lines(c)
            want = pre.get(name)
            if name in ("damage", "damage2"):
                d = list(pre.get("damage") or [])
                want = d[0] if name == "damage" and d else (d[1] if name == "damage2" and len(d) > 1 else "")
            self._select(c, want)
            b = QToolButton(); b.setText("◀"); b.setToolTip("Use the line selected in the editor (any time in the session). In the editor, Ctrl+Shift+A / R / D / T / O "
                         "puts its selected line in Asked / Roll / Damage / Target / What came of it.")
            b.setEnabled(editor_line is not None)
            b.clicked.connect(lambda _=False, c=c: self._take_editor_line(c))
            row = side(c, b)
            if play:
                p = QToolButton(); p.setText("▶"); p.setToolTip("Play this line."); p.clicked.connect(lambda _=False, c=c: self._play_line(c)); row.layout().addWidget(p)
            self.slot[name] = c; self._slot_rows[name] = row
            lf.addRow(name, row)
        refresh = QPushButton("↻ Lines after editing the transcript")
        refresh.setToolTip("Read the lines again (text fixed or lines split in the editor since this window opened).")
        refresh.clicked.connect(self._refresh_lines)
        lf.addRow("", refresh); self._refresh_btn = refresh
        lay.addWidget(self.lines_box)

        # ---- the note
        self.note_box = QGroupBox("Note")
        nf = QVBoxLayout(self.note_box)
        nr = QHBoxLayout()
        self.note = QLineEdit(); self.note.setPlaceholderText("no note"); nr.addWidget(self.note, 1)
        self.auto_note = QCheckBox("Write it for me"); self.auto_note.setToolTip("Ticked: the note is written from the boxes and follows every change. Type in it yourself and it is yours.")
        nr.addWidget(self.auto_note); nf.addLayout(nr)
        self.why = QLineEdit(); self.why.setPlaceholderText("why, or anything else worth keeping (added after the note)"); nf.addWidget(self.why)
        self._rows["note"] = self.note
        lay.addWidget(self.note_box)
        lay.addStretch()

        # ---- filling in, and what follows a change
        self._dmg_guess = None
        self.kind.currentTextChanged.connect(self._show_fields)
        self.die.currentIndexChanged.connect(self._show_fields)
        self.die.activated.connect(lambda *_: setattr(self, "_die_touched", True))
        self.who.currentTextChanged.connect(self._guess_ac)
        self.adv.currentIndexChanged.connect(self._show_fields)
        for changed in (self.who.currentTextChanged, self.used.textChanged):   # v2.126
            changed.connect(self._show_fields)
        for w in (self.target, self.hurt, self.damage_type, self.dealt_type):   # v2.132: finished, not at each letter
            w.lineEdit().editingFinished.connect(self._show_fields); w.activated.connect(self._show_fields)
        for name in ("damage", "damage2", "roll"):
            self.slot[name].currentIndexChanged.connect(self._guess_damage)
        self.slot["result"].currentIndexChanged.connect(self._found_from_result)   # v2.65: Found from the line
        self.more_btn = QPushButton("More ▾"); self.more_btn.setCheckable(True); self.more_btn.toggled.connect(self._show_fields)
        self.more_btn.setToolTip("Every box this kind of roll can have. Boxes with something in them are always shown.")
        if not a and not (preselect or {}).get("kind"):
            last = AddRollDialog.last_kind   # v2.65: opens on the type you added last (this session of the app)
            if last:
                i = self.kind.findText(last)
                self.kind.setCurrentIndex(i) if i >= 0 else None
        self._fill(a)
        self._filling = False
        self._look_for_again()
        self._show_fields()
        # v2.65: what will be saved, in words, kept up to date
        self.preview = QLabel(); self.preview.setWordWrap(True); tone(self.preview, "dim")
        self.preview.setToolTip("What this roll will say, worked out from the boxes as you fill them in.")
        outer.addWidget(self.preview)
        self._preview_timer = QTimer(self); self._preview_timer.setSingleShot(True); self._preview_timer.setInterval(150)
        self._preview_timer.timeout.connect(self._update_preview)
        self.auto_note.toggled.connect(lambda on: on and self._write_note())
        self.note.textEdited.connect(lambda *_: self.auto_note.setChecked(False))
        for w_ in self.findChildren(QLineEdit):
            if w_ is not self.note:
                w_.textChanged.connect(self._preview_timer.start)
        for w_ in self.findChildren(QComboBox):
            w_.currentIndexChanged.connect(self._preview_timer.start)
        for w_ in self.findChildren(QCheckBox):
            w_.toggled.connect(self._preview_timer.start)
        self.reroll_box.toggled.connect(self._preview_timer.start)
        self._update_preview()
        b = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        b.button(QDialogButtonBox.Save).setToolTip("Save the roll (Ctrl+Enter)."); b.button(QDialogButtonBox.Save).setDefault(True)
        self.next_btn = b.addButton("Save and next", QDialogButtonBox.ActionRole); self.next_btn.setAutoDefault(False)
        self.next_btn.setToolTip("Save, and go to the next row that is not ticked ✓ (Ctrl+Shift+Enter)."); self.next_btn.clicked.connect(self._accept_next)
        self.more_btn.setAutoDefault(False)
        b.accepted.connect(self.accept); b.rejected.connect(self.reject)
        low = QHBoxLayout(); low.addWidget(self.more_btn); low.addWidget(b, 1); outer.addLayout(low)
        for keys, fn in ((("Ctrl+Return", "Ctrl+Enter"), self.accept), (("Ctrl+Shift+Return", "Ctrl+Shift+Enter"), self._accept_next)):
            for k in keys:
                QShortcut(QKeySequence(k), self, activated=fn)
        self.setMinimumWidth(420)
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else None
        w, hgt = 760, 800
        if avail is not None:
            w, hgt = min(w, avail.width() - 60), min(hgt, avail.height() - 80)
        self.resize(w, hgt)

    last_kind = ""

    def accept(self):
        AddRollDialog.last_kind = self.kind.currentText().strip()
        super().accept()

    def _accept_next(self):
        self.and_next = True
        self.accept()

    def resizeEvent(self, e):
        """v2.65: narrower than 640 px, the labels go above their fields (as phone and web forms do) instead of the
        fields being squeezed; below 420 px the window scrolls."""
        from PySide6.QtWidgets import QFormLayout
        super().resizeEvent(e)
        policy = QFormLayout.WrapAllRows if self.width() < 640 else QFormLayout.DontWrapRows
        for f in self.findChildren(QFormLayout):
            if f.rowWrapPolicy() != policy:
                f.setRowWrapPolicy(policy)

    def _found_from_result(self, *_):
        from .manual_roll import found_from_line
        if self._family() not in ("loot", "other") or self.found.text().strip():
            return
        s = next((x for x in self.lines if x.get("_edit_id") == self.slot["result"].currentData()), None)
        if s:
            self.found.setText(found_from_line(s.get("text")))
            self.found.selectAll()   # typing over it replaces it; or delete the words that are not the item

    @staticmethod
    def _val(w):
        t = w.text().strip()
        try:
            return int(t) if t else None
        except ValueError:
            return None

    # ---- the line lists ----
    def _label(self, s):
        text = str(s.get("text") or "").strip()
        return f"{self.fmt(float(s['start']))[:8]}  {self.who_of(s.get('speaker_id', ''))}: {text[:LINE_LABEL]}" + ("…" if len(text) > LINE_LABEL else "")   # v2.68: was 60 letters

    def _fill_lines(self, c, empty="—", keep=None):
        c.blockSignals(True)
        c.clear(); c.addItem(empty, "")
        for s in self.lines:
            c.addItem(self._label(s), s.get("_edit_id"))
            c.setItemData(c.count() - 1, str(s.get("text") or ""), Qt.ToolTipRole)
        if keep:
            self._select(c, keep)
        c.blockSignals(False)

    def _select(self, c, eid):
        if eid and c.findData(eid) >= 0:
            c.setCurrentIndex(c.findData(eid))

    def _all_line_combos(self):
        return list(self.slot.values()) + [x[2] for x in self.rerolls] + [self.again_line] + [x[3] for x in self.against]

    def _take_editor_line(self, c):
        s = self.editor_line() if self.editor_line else None
        if not s:
            from .notices import notify
            notify("Select a line in the editor first.", self)
            return
        if not any(x.get("_edit_id") == s.get("_edit_id") for x in self.lines):
            self.lines = sorted(self.lines + [s], key=lambda x: float(x.get("start") or 0))
            for cc in self._all_line_combos():
                self._fill_lines(cc, cc.itemText(0), keep=cc.currentData())
        self._select(c, s.get("_edit_id"))

    def take_editor_line_for(self, slot):
        """v2.64 (Ctrl+Shift+A / R / D / T / O in the editor): the editor's selected line into this list."""
        from .notices import notify
        c = self.slot.get(slot)
        if c is None:
            return
        from .manual_roll import LABELS
        has = LABELS.get(self._family(), LABELS["check"])   # v2.129: also a line that is under More
        if slot == "damage" and c.currentData() and has.get("damage2"):
            c = self.slot["damage2"]
        if not has.get(slot):
            notify(f"This kind of roll has no “{slot}” line.", self); return
        self._take_editor_line(c); self._show_fields()

    def _refresh_lines(self):
        if self.lines_fn is None:
            return
        keep = {id(cc): cc.currentData() for cc in self._all_line_combos()}
        chosen = {v for v in keep.values() if v}
        fresh = list(self.lines_fn(self._anchor_t) or [])
        extra = [s for s in self.lines if s.get("_edit_id") in chosen and not any(f.get("_edit_id") == s.get("_edit_id") for f in fresh)]
        self.lines = sorted(fresh + extra, key=lambda x: float(x.get("start") or 0))
        for cc in self._all_line_combos():
            self._fill_lines(cc, cc.itemText(0), keep=keep[id(cc)])

    # ---- guesses ----
    def _guess_ac(self, *_):
        if self._family() != "dm_attack" or self.ac_for is None:
            return
        try:
            ac = self.ac_for(self.who.currentText().strip())
        except Exception:
            ac = None
        self.ac.setPlaceholderText(f"{ac} from the sheet (type to change)" if ac else "not said")

    def _guess_damage(self, *_):
        from .manual_roll import damage_said
        fam = self._family()
        line = self.slot["damage2"].currentData() or self.slot["damage"].currentData()
        if fam == "damage":
            line = self.slot["roll"].currentData()
        s = next((x for x in self.lines if line and x.get("_edit_id") == line), None)
        self._dmg_guess = damage_said(s.get("text")) if s else None
        hint = f"{self._dmg_guess} from the damage line (type to change)" if self._dmg_guess is not None else "not said"
        (self.number if fam == "damage" else self.damage).setPlaceholderText(hint)

    # ---- listening ----
    def _line_of(self, eid):
        return next((s for s in self.lines if eid and s.get("_edit_id") == eid), None)

    def _play_line(self, c):
        s = self._line_of(c.currentData())
        if s and self.play:
            self.play(float(s["start"]), float(s["end"]))

    def _play_all(self):
        at = [s for s in (self._line_of(c.currentData()) for c in self._all_line_combos()) if s] or [s for s in [self._line_of(self._anchor_id)] if s]
        if at and self.play:
            self.play(min(float(s["start"]) for s in at), max(float(s["end"]) for s in at))

    # ---- rolled again: what was said near it ----
    def _look_for_again(self):
        """“Oh, I have lucky” just before the number: asked about, never set by itself."""
        from .manual_roll import said_again
        s = self._line_of(self.slot["roll"].currentData() or self._anchor_id)
        self._hint = said_again(self.lines, float(s["start"])) if s and not self.reroll_box.isChecked() else None
        if self._hint:
            way, line = self._hint
            self.hint.setText(f"{self.fmt(float(line['start']))[:8]} “{str(line.get('text') or '').strip()[:80]}”: was it rolled again?")

    def _take_hint(self):
        way, line = self._hint
        self.reroll_box.setChecked(True); self.again_how.setEditText(way); self._select(self.again_line, line.get("_edit_id"))
        self._hint = None; self._show_fields()

    # ---- filling in ----
    def _fill(self, a):
        def pick(c, value):
            if value is None:
                return
            i = c.findData(value)
            if i < 0 and c.isEditable():
                c.setEditText(str(value)); return
            if i >= 0:
                c.setCurrentIndex(i)
        def put(w, v):
            w.setText("" if v is None else str(v))
        note = a.get("note") or ""
        if a.get("check"):
            i = self.kind.findText(a["check"])
            self.kind.setCurrentIndex(i) if i >= 0 else self.kind.setEditText(a["check"])
        if a.get("who"):
            self.who.setEditText(a["who"])
        pick(self.adv, a.get("adv") or ""); put(self.number, a.get("total")); pick(self.nat, a.get("nat")); pick(self.die, a.get("die"))
        if a.get("die"):
            self._die_touched = True   # v2.155: loot on a d20 (or any die) stays on it
        put(self.other_die, a.get("other_die")); put(self.count, a.get("dice") if (a.get("dice") or 1) > 1 else None)
        more = a.get("added_to") or {}
        self.added_what.setEditText(more.get("what") or ""); put(self.added_amount, more.get("amount"))
        for w in (self.target, self.healed, self.versus, self.hurt):
            w.setEditText(a.get("target") or "")
        self.estimated.setChecked(bool(a.get("estimated"))); self.temp.setChecked(bool(a.get("temp")))
        self.used.setText(a.get("used") or ""); self.dealt_used.setText(a.get("used") or ""); self.heal_used.setEditText(a.get("used") or "")
        pick(self.outcome, a.get("outcome") or ""); pick(self.check_outcome, a.get("outcome") or ""); self.crit.setChecked(bool(a.get("crit")))
        put(self.damage, a.get("damage")); pick(self.effect, a.get("effect") or "")
        for w in (self.damage_type, self.dealt_type, self.save_type):
            w.setEditText(a.get("damage_type") or "")
        for w in (self.after, self.check_after):
            w.setEditText(a.get("after") or "")
        pick(self.death_after, a.get("after") or "")
        pick(self.taken_as, a.get("taken_as") or ""); pick(self.dealt_as, a.get("taken_as") or ""); self.while_down.setChecked(bool(a.get("while_down")))
        put(self.ac, a.get("ac")); self.shield.setChecked(bool(a.get("shield"))); pick(self.cover, a.get("cover") or "")
        pick(self.link, a.get("link_to"))
        from .manual_roll import compose_note, concentration_dc
        # v2.155: a DC that follows from the damage is worked out anew, not kept as one you typed (rolls saved before this have it in them)
        worked_out = a.get("check") == "Concentration save" and a.get("damage") is not None and a.get("dc") == concentration_dc(a["damage"])
        put(self.dc, None if worked_out else a.get("dc"))
        for (nb, adv, by, ln), x in zip(self.against, a.get("against") or []):
            put(nb, x.get("total")); pick(adv, x.get("adv") or ""); by.setEditText(x.get("by") or ""); self._select(ln, x.get("line"))
        for (nb, natc, ln), was, x in zip(self.rerolls, self.was, a.get("rerolls") or []):
            put(nb, x.get("total")); pick(natc, x.get("nat")); pick(was, x.get("was") or ""); self._select(ln, x.get("line"))
        again = a.get("again") or {}
        self.again_how.setEditText(again.get("how") or ""); self._select(self.again_line, again.get("line"))
        self.their_rolls.setChecked(bool(a.get("against"))); self.reroll_box.setChecked(bool(a.get("rerolls") or again))   # v2.84
        self.found.setText(a.get("found") or "")
        self.extra_from.setEditText(a.get("extra_from") or ""); put(self.extra_damage, a.get("extra_damage"))
        self.cause.setEditText(a.get("cause") or "")
        if self._family() == "save":
            put(self.save_damage, a.get("damage"))
        self.half.setChecked(bool(a.get("half")))
        self.why.setText(a.get("why") or "")
        # a note you typed stays yours; an empty one, or the sentence itself, is written from the boxes
        self.auto_note.setChecked(not note or bool(a.get("note_auto")) or note == compose_note(a))
        self.note.setText(note)

    def _family(self):
        from .manual_roll import family, manual_check
        return family(manual_check(self.kind.currentText()))

    def _show_row(self, form, w, show):
        w.setVisible(show)
        lab = form.labelForField(w)
        if lab is not None:
            lab.setVisible(show)

    @staticmethod
    def _has(w):
        """Something is filled in in this box, or in one of a row of boxes."""
        if isinstance(w, QLineEdit):
            return bool(w.text().strip())
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QComboBox):
            return bool(w.currentText().strip()) if w.isEditable() else w.currentData() not in (None, "")
        return any(AddRollDialog._has(x) for x in w.findChildren(QWidget, options=Qt.FindDirectChildrenOnly) if isinstance(x, (QLineEdit, QCheckBox, QComboBox)))

    def _ways(self, box, ways):
        """The ways to roll again, or what was added, for this kind of roll; what is typed stays."""
        if [box.itemText(i) for i in range(1, box.count())] != ways:
            now = box.currentText(); box.blockSignals(True); box.clear(); box.addItems([""] + ways); box.setEditText(now); box.blockSignals(False)

    def _show_fields(self, *_):
        from .manual_roll import LABELS, UNDER_MORE, added_ways, again_ways
        if self._filling:
            return
        fam, more = self._family(), self.more_btn.isChecked()
        self.more_btn.setText("Less ▴" if more else "More ▾")
        hidden = set() if more else UNDER_MORE.get(fam, set())
        def row(form, w, name, fits=True):   # shown when this kind has it and it is one of the few, More is on, or something is in it
            self._show_row(form, w, bool(fits) and (name not in hidden or self._has(w)))
        d20ish = (fam in ("attack", "dm_attack", "check", "save", "death", "initiative")
                  or (fam == "other" and self.die.currentData() == 20))
        self._ways(self.again_how, again_ways(fam)); self._ways(self.added_what, added_ways(fam))
        row(self.form, self.versus, "versus", fam in ("check", "other"))
        row(self.form, self.nat, "nat", d20ish)
        row(self.form, self._rows["adv"], "adv", d20ish)
        self.other_die.setVisible(self.adv.currentData() in ("adv", "dis") or self._has(self.other_die))
        row(self.form, self._rows["added"], "added", d20ish)
        self._show_row(self.form, self._rows["die"], fam in ("other", "loot"))   # v2.63.1: loot can be any dice
        if fam == "loot" and not getattr(self, "_die_touched", False) and self.die.currentData() == 20:
            self.die.blockSignals(True); self.die.setCurrentIndex(self.die.findData(100)); self.die.blockSignals(False)
        self.number.setPlaceholderText("not said")
        self.form.labelForField(self.number).setText({"damage": "Damage (total)", "healing": "Hit points", "passive": "Passive score", "loot": "Number (total)",
                                                      "attack": "To hit (total)", "dm_attack": "To hit (total)"}.get(fam, "Number (total)"))
        self.form.labelForField(self.who).setText("Who was attacked" if fam == "dm_attack" else "Who healed" if fam == "healing" else "Who")
        # rolled again
        self.reroll_box.setVisible(d20ish and ("again" not in hidden or self.reroll_box.isChecked() or self._hint is not None))
        self.hint_row.setVisible(d20ish and self._hint is not None and not self.reroll_box.isChecked())
        on = self.reroll_box.isChecked() or any(self._has(w) for w in self._reroll_rows)
        for n, w in enumerate(self._reroll_rows):   # twice or three times is rare
            self._show_row(self.reroll_box.layout(), w, on and (n == 0 or more or self._has(w)))
        self.reroll_box.setFlat(not on)
        self._show_row(self.reroll_box.layout(), self._again_row, on)
        # where it was said
        for name, label in LABELS.get(fam, LABELS["check"]).items():
            if name == "leap" and label is not None and not self.slot[name].currentData() and not self.goes_on(self.used.text().strip(), self.who.currentText().strip()):
                label = None   # v2.126
            key = "target_line" if name == "target" else name
            self._show_row(self.lines_form, self._slot_rows[name], label is not None and (key not in hidden or bool(self.slot[name].currentData())))
            if label is not None:
                self.lines_form.labelForField(self._slot_rows[name]).setText(label)
        self._refresh_btn.setVisible(self.lines_fn is not None)
        # an attack
        self.combat.setVisible(fam in ("attack", "dm_attack"))
        self.combat.setTitle("The DM's attack" if fam == "dm_attack" else "Attack")
        self.target_label.setText("Attacked by" if fam == "dm_attack" else "Target")
        self.damage_label.setText("Damage taken" if fam == "dm_attack" else "Damage given")
        self.used.setPlaceholderText("which attack, e.g. Brand, Bite" if fam == "dm_attack" else "weapon or spell, e.g. Rapier, Booming Blade")
        for name, fits in (("used", True), ("extra", fam == "attack"), ("ac", fam == "dm_attack"), ("after", True)):
            row(self.combat_form, self._combat[name], name, fits)
        self.shield.setVisible(fam == "dm_attack"); self.cover.setVisible(more or self._has(self.cover))
        self.crit.setVisible(more or self.crit.isChecked()); self.damage_type.setVisible(more or self._has(self.damage_type))
        hint = self._resists(self.target.currentText(), self.damage_type.currentText()) if fam == "attack" else ""
        self.book_hint.setText(hint); self.book_hint.setVisible(bool(hint))
        self._show_row(self.combat_form, self.taken_as, more or bool(hint) or self._has(self.taken_as))
        state = self._down(self.who.currentText().strip()) if fam == "dm_attack" else ""
        self.while_down.setText("They were at 0 hit points: two failed death saves" + (f" (so far {state})" if state else ""))
        self.while_down.setVisible(fam == "dm_attack" and (more or bool(state) or self.while_down.isChecked()))
        hint = self._resists(self.hurt.currentText(), self.dealt_type.currentText()) if fam == "damage" else ""
        self.dealt_hint.setText(hint); self.dealt_hint.setVisible(bool(hint))
        self._show_row(self.dealt_form, self.dealt_as, more or bool(hint) or self._has(self.dealt_as))
        # damage on its own
        self.dealt_box.setVisible(fam == "damage")
        row(self.dealt_form, self.dealt_used, "used"); row(self.dealt_form, self.dealt_type, "damage_type")
        # a check, a save
        self.check_box.setVisible(fam in ("check", "other", "passive", "save"))
        contest = self.their_rolls.isChecked() or any(self._has(w) for w in self._against_rows)
        row(self.check_form, self.dc, "dc"); row(self.check_form, self.check_after, "after", fam in ("check", "other", "save"))
        row(self.check_form, self.their_rolls, "theirs", fam in ("check", "other"))
        for w in self._against_rows:
            self._show_row(self.check_form, w, contest and fam in ("check", "other"))
        self.heal_box.setVisible(fam == "healing")
        self.loot_box.setVisible(fam == "loot" or fam == "other" and ("found" not in hidden or self._has(self.found)))
        conc = self.kind.currentText().strip() == "Concentration save"
        self.save_box.setVisible(fam == "save")
        self.save_box.setTitle("Concentration save (DC 10 or half the damage, whichever is higher)" if conc else "Saving throw")
        self.save_damage_label.setText("Damage that hit them" if conc else "Damage taken"); self.cause_label.setText("Concentrating on" if conc else "Against")
        self.check_after.lineEdit().setPlaceholderText("lost the spell…" if conc else "charmed, frightened, prone…")
        self.half.setVisible(not conc and (more or self.half.isChecked() or self._val(self.save_damage) is not None)); self.save_type.setVisible(more or self._has(self.save_type))
        self.death_box.setVisible(fam == "death")
        self.init_box.setVisible(fam == "initiative" and self._everybody is not None)
        if hasattr(self, "preview"):
            self._update_preview()
        self._guess_ac(); self._guess_damage()

    def _resists(self, name, kind):
        return resists(self._creature(name.strip()), name, kind)

    def _update_preview(self):
        from .manual_roll import compose_note, outcome_from_numbers, concentration_dc
        try:
            v = self.values(with_note=False)
        except Exception:
            return
        text = compose_note(v)
        if self.auto_note.isChecked() and self.note.text() != text:
            self.note.setText(text)
        self.preview.setText("Will save: " + (text or "(nothing filled in yet)"))
        self.preview.setVisible(not self.auto_note.isChecked())   # it is in the note
        if self._family() == "death":
            res = v.get("outcome") or outcome_from_numbers(v)
            state = self._down(self.who.currentText().strip())
            self.death_text.setText((f"Before this one: {state}.\n" if state else "") + "10 or more passes, 9 or less fails; a natural 1 counts as two failures, a natural 20 "
                                    "brings them back with 1 hit point. Three of either ends it.\nThis one: "
                                    + ({"pass": "a success", "fail": "a failure"}.get(res, "not known yet")
                                       + (" (natural 20: up with 1 HP)" if v.get("nat") == 20 else
                                          " (natural 1: two failures)" if v.get("nat") == 1 else "")))
        if self.kind.currentText().strip() == "Concentration save":
            dc = concentration_dc(self._val(self.save_damage))
            self.dc.setPlaceholderText(f"{dc} from the damage (type to change)" if dc else "no DC said")
        elif self.kind.currentText().strip() in ("Deception check", "Intimidation check", "Performance check", "Persuasion check", "Animal Handling check"):
            self.dc.setPlaceholderText("no DC said (15 is usual)")
        else:
            self.dc.setPlaceholderText("no DC said")

    def _write_note(self):
        from .manual_roll import compose_note
        self.note.setText(compose_note(self.values(with_note=False)))

    def values(self, with_note=True):
        fam, val = self._family(), self._val
        fits = lambda w: not w.isHidden()   # a box of another kind of roll is not saved with this one
        shown = {k for k, row in self._slot_rows.items() if fits(row)}
        lines = {k: c.currentData() for k, c in self.slot.items() if c.currentData() and k in shown and k not in ("damage", "damage2")}
        dmg = [c.currentData() for k, c in self.slot.items() if k in ("damage", "damage2") and k in shown and c.currentData()]
        if dmg:
            lines["damage"] = dmg
        total = val(self.number)
        if total is None and fam == "damage" and self._dmg_guess is not None:
            total = self._dmg_guess
        adv_on = fits(self._rows["adv"])
        out = {"check": self.kind.currentText().strip(), "total": total, "nat": self.nat.currentData() if fits(self.nat) else None,
               "who": self.who.currentText().strip(), "note": self.note.text().strip() if with_note else "",
               "adv": (self.adv.currentData() or "") if adv_on else "", "other_die": val(self.other_die) if adv_on and self.adv.currentData() else None, "lines": lines, "checked": True}
        if fits(self._rows["added"]) and self._has(self._rows["added"]):
            out["added_to"] = {k: v for k, v in (("what", self.added_what.currentText().strip()), ("amount", val(self.added_amount))) if v not in (None, "")}
        if fam in ("attack", "dm_attack"):
            damage = val(self.damage)
            if damage is None:
                damage = self._dmg_guess
            out.update(target=self.target.currentText().strip(), outcome=self.outcome.currentData() or "", damage=damage, effect=self.effect.currentData() or "",
                       used=self.used.text().strip(), crit=self.crit.isChecked() or None, damage_type=self.damage_type.currentText().strip(), taken_as=self.taken_as.currentData() or "", after=self.after.currentText().strip())
            if fam == "attack":
                out.update(extra_from=self.extra_from.currentText().strip(), extra_damage=val(self.extra_damage))
            else:
                out.update(ac=val(self.ac), shield=self.shield.isChecked(), while_down=self.while_down.isChecked() or None, cover=self.cover.currentData() or "")
        elif fam == "damage":
            out.update(link_to=self.link.currentData(), target=self.hurt.currentText().strip(), used=self.dealt_used.text().strip(), damage_type=self.dealt_type.currentText().strip(), taken_as=self.dealt_as.currentData() or "")
        elif fam == "healing":
            out.update(target=self.healed.currentText().strip(), used=self.heal_used.currentText().strip(), estimated=self.estimated.isChecked() or None, temp=self.temp.isChecked() or None)
        elif fam in ("check", "other"):
            out["target"] = self.versus.currentText().strip()
        elif fam == "death":
            out["after"] = self.death_after.currentData() or ""
        if fam == "save":   # v2.65
            out.update(cause=self.cause.currentText().strip(), damage=val(self.save_damage), half=self.half.isChecked() or None, damage_type=self.save_type.currentText().strip())
        if fam in ("check", "other", "passive", "save"):
            if val(self.dc) is not None or "dc" not in out:
                out["dc"] = val(self.dc)
            if fam not in ("passive", "save"):
                out["against"] = [{"total": val(nb), "adv": adv.currentData() or "", "by": by.currentText().strip(),
                                   "line": ln.currentData() or ""} for nb, adv, by, ln in self.against
                                  if val(nb) is not None or by.currentText().strip() or ln.currentData()]   # v2.127: also with no number
            if fam != "passive":
                out["after"] = self.check_after.currentText().strip()
            out["outcome"] = self.check_outcome.currentData() or ""
        if fits(self.reroll_box) and self.reroll_box.isChecked():
            out["rerolls"] = [dict({"total": val(nb), "nat": natc.currentData(), "line": ln.currentData() or ""}, **({"was": was.currentData()} if was.currentData() else {}))
                              for (nb, natc, ln), was in zip(self.rerolls, self.was) if val(nb) is not None or natc.currentData() or ln.currentData() or was.currentData()]
            again = {k: v for k, v in (("how", self.again_how.currentText().strip()), ("line", self.again_line.currentData() or "")) if v}
            out["again"] = again
        if fam in ("loot", "other"):
            out.update(die=self.die.currentData(), dice=val(self.count) or 1, found=self.found.text().strip() if fits(self.loot_box) else "")
        out["why"] = self.why.text().strip()
        if with_note and self.auto_note.isChecked():
            from .manual_roll import compose_note
            out["note"] = compose_note({k: v for k, v in out.items() if k != "note"}) if self._worth_a_note(out) else ""
            out["note_auto"] = bool(out["note"]) or None
        return {k: v for k, v in out.items() if v not in (None, "", [], {}) or k in ("check", "total", "nat", "who", "note")}

    @staticmethod
    def _worth_a_note(out):
        """More is known than the row itself shows (who, what, the number)."""
        return any(out.get(k) not in (None, "", [], {}, False) for k in out if k not in ("check", "total", "nat", "who", "note", "lines", "checked", "die", "dice"))
