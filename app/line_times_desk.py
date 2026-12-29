"""v2.138: what the Tidy times window needs of the editor to show what is said around a line, and to add words that no line has. Nothing is changed
except by use_words and add_line, which the window calls when you press a button; Ctrl+Z in the editor takes both back."""
import json

from . import line_times as lt


class TimesDesk:
    def __init__(self, editor):
        self.ed = editor

    def around(self, row):
        try:
            current = self.ed._read_rows()
        except Exception:   # a time half typed
            return []
        return lt.around(current, self.ed._times_turns(current), row)

    def duplicates(self, edit_id):
        self.ed.review_duplicates(edit_id)

    def listen(self, start, end):
        """ValueError: why it cannot be done now."""
        self.ed.listen_quietly("again", start, end)

    def listening(self):
        return self.ed.listening

    def people(self):
        return [(sid, self.ed._speaker_label(sid)) for sid in self.ed._speaker_ids()]

    def use_words(self, row, text):
        """Other words for a listed line, when it still has the words it was listed with. -> done"""
        ed = self.ed; at = ed._row_for_edit_id(row["id"])
        if at < 0 or " ".join(ed._row_text(at).split()) != " ".join(row["text"].split()):
            return False
        try:
            if not ed.apply_line_changes({row["id"]: text}, where="Tidy times", ask=False):
                return False
        except ValueError as e:
            ed._notify(str(e)); return False
        f = ed._times_found.get(row["id"])
        if f and row["missing"]:   # its words fill the line now: it is no longer too long for them
            f["start"], f["end"] = min(row["start"], row["new_start"]), max(row["end"], row["new_end"])
            ed.name_db.meta_set(f"line_times|{ed.run['id']}", json.dumps(ed._times_found))
        return True

    def add_line(self, heard, text, speaker):
        return self.ed.add_heard(heard, text, speaker) is not None
