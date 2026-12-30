"""v2.144: a fight's end in the tables, everybody in the hit points table, and correcting new text in the compare window. Made-up names."""
from PySide6.QtWidgets import QDialog, QMessageBox

from app import fight_log as fl, range_dialogs as rd
from app.range_merge import KEEP, NEW, NEW_ALL, apply_choices
from app.stats_more import report
from test_v264_usability import app   # noqa: F401  (a fixture)
from test_v284_fights import FIGHT, clock, details, hit, row


# ---- fights ----
def test_somebody_who_took_no_damage_is_in_the_table():
    f, = details(FIGHT)
    text = fl.details_html(f, 1, clock)
    assert f["no_sign"] == [] and "Nothing said about" not in text
    assert "about 30 of 30" in text and "no damage or healing heard" in text


def test_somebody_without_any_sign_is_named_apart():
    f, = details([r for r in FIGHT if r.get("character") != "Tov"] + [hit(160), hit(170)])
    text = fl.details_html(f, 1, clock)
    assert f["no_sign"] == ["Tov"] and "found in this fight for Tov: not in it, or not heard" in text and "of 30" not in text


def test_hit_points_at_the_start_carry_over():
    a, b = details(FIGHT + [dict(r, start=r["start"] + 2000) for r in FIGHT])
    assert a["hp_start"]["Mira"] == 20 and b["hp_start"]["Mira"] == 11 and b["hp"]["Mira"]["left"] == 2


def test_more_stats_says_the_end_and_the_same_fights():
    f, = details(FIGHT)
    assert f"Fight 1 at {clock(f['start'])} to {clock(f['end'])}:" in report(FIGHT, clock, [f])
    assert "Fight 1" not in report(FIGHT, clock, [dict(f, contest="x")])


# ---- the compare window ----
def line(i, a, text, reviewed=False):
    return {"_edit_id": i, "start": float(a), "end": a + 4.0, "text": text, "speaker_id": "S1", "speaker_confirmed": reviewed}


def window(old, new):
    return rd.RangeMergeDialog(old, new, 0, 60, lambda s: s or "?", lambda t: f"{t:.1f}", speaker_ids=["S1", "S2"])


def typed(monkeypatch, *texts):
    def run(self):
        for b, t in zip(self.boxes, texts): b.setPlainText(t)
        return QDialog.Accepted
    monkeypatch.setattr(rd.EditNewDialog, "exec", run)


def test_corrected_text_is_used(app, monkeypatch):
    old = [line("a", 10, "the gobbling runs")]
    d = window(old, [line("", 10, "the goblet runs")])
    typed(monkeypatch, "The goblin\nruns.")
    d.table.cellWidget(0, rd.C_SPK).combos[0].setCurrentIndex(2)
    d.table.cellDoubleClicked.emit(0, rd.C_NEW)
    assert d.choices() == [NEW] and d.speakers() == [["S2"]] and "goblin" in d.table.item(0, rd.C_NEW).text()
    merged, _s = apply_choices(old, d.slots, d.choices(), speakers=d.speakers())
    assert [(s["text"], s["speaker_id"]) for s in merged] == [("The goblin runs.", "S2")]
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: (asked.append(a[2]), QMessageBox.No)[1])
    d.show(); d.reject(); assert d.isVisible() and len(asked) == 1          # not thrown away without asking
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes); d.reject(); assert not d.isVisible()


def test_an_emptied_box_leaves_that_line_out(app, monkeypatch):
    d = window([line("a", 10, "yes we go there now")], [line("", 10, "Yes."), line("", 12, "We go there now.")])
    assert len(d.slots) == 1 and len(d.slots[0]["new"]) == 2
    d.table.cellWidget(0, rd.C_SPK).combos[1].setCurrentIndex(2)
    typed(monkeypatch, "", "We go there now!")
    d._edit_row(0)
    assert [s["text"] for s in d.slots[0]["new"]] == ["We go there now!"] and d.speakers() == [["S2"]]
    box = rd.EditNewDialog(d.slots[0], lambda s: "x"); box.boxes[0].setPlainText("  "); assert not box.ok.isEnabled()


def test_a_reviewed_row_stays_kept_after_correcting(app, monkeypatch):
    d = window([line("a", 10, "the goblin runs", True)], [line("", 10, "the goblet runs")])
    typed(monkeypatch, "The goblin runs off.")
    d._edit_row(0)
    assert d.choices() == [KEEP]
    d._combo(0).setCurrentIndex(d._combo(0).findData(NEW_ALL)); typed(monkeypatch, "The goblin ran off."); d._edit_row(0)
    assert d.choices() == [NEW_ALL]


def test_nothing_changed_or_nothing_new(app):
    d = window([line("a", 10, "the goblin runs")], [])
    d._edit_row(0); d._edit_row(-1)
    assert not d._edited and d.choices() == [KEEP]
