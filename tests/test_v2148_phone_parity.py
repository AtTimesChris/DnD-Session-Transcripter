"""v2.148: the sound on the PC with the phone as its remote control, and the rest that can be done without the PC: guessed lines, a split line's parts, a new
initiative table, the next attack. Made-up lines."""
import time

import pytest
from PySide6.QtMultimedia import QMediaPlayer

from app import phone_along, phone_sound
from tests.test_v2122_phone import LINES, app, line, phone, roll, saved, window   # noqa: F401
from tests.test_v2147_waiting_work import ok, op
from tests.test_v2148_same_rules import js   # noqa: F401


class Player:
    """The editor's player, without a sound."""
    def __init__(self, was): self.was, self.at, self.on, self.media = was, 0, False, QMediaPlayer.MediaStatus.LoadedMedia
    def mediaStatus(self): return self.media
    def setPosition(self, ms): self.at = ms
    def position(self): return self.at
    def play(self): self.on = True
    def pause(self): self.on = False
    def stop(self): self.on = False
    def playbackState(self): return QMediaPlayer.PlaybackState.PlayingState if self.on else QMediaPlayer.PlaybackState.PausedState
    def __getattr__(self, name): return getattr(self.was, name)


@pytest.fixture
def heard(phone, monkeypatch):   # noqa: F811
    monkeypatch.setattr(phone_sound, "QMediaDevices", type("D", (), {"defaultAudioOutput": staticmethod(lambda: type("O", (), {"description": lambda s: "Headphones"})())}))
    phone.call("lines"); ed = phone.w._open_editors[0]; ed.player = Player(ed.player); assert ed.can_play(); yield ed; ed.player = ed.player.was


def test_the_pc_plays_what_the_phone_asks(phone, heard):   # noqa: F811
    s = lambda **k: phone.call("pc_sound", **k)
    assert s(do="on") == {"at": 0, "playing": False, "device": "Headphones"} and not heard.player.on
    assert s(do="play", a=60, b=61.5, speed=1.25)["playing"] and heard.player.on and heard.player.at == 60000 and heard.segment_stop_ms == 61500 and heard._speed() == 1.25
    heard.player.at = 61000; assert s()["at"] == 61 and s(do="on_from_here")["playing"] and heard.segment_stop_ms is None
    assert s(do="speed", speed=1)["playing"] and heard._speed() == 1 and not s(do="pause")["playing"] and not heard.player.on
    for wrong in ({"do": "louder"}, {"do": "play", "a": "x"}): phone.call("pc_sound", 400, **wrong)


def test_the_pc_pauses_when_the_phone_is_gone(phone, heard, monkeypatch):   # noqa: F811
    desk = phone.page.desk; phone.call("pc_sound", do="play", a=5); desk._still_there(); assert heard.player.on
    desk._heard_at = time.monotonic() - 60; desk._still_there(); assert not heard.player.on
    heard.player.play(); desk._still_there(); assert heard.player.on   # you pressed Play on the PC: that is yours
    phone.call("pc_sound", do="play", a=5); desk.finish(); assert not heard.player.on


def test_a_recording_still_being_loaded_begins_there(phone, heard):   # noqa: F811
    heard.player.media = QMediaPlayer.MediaStatus.LoadingMedia; d = phone.call("pc_sound", do="play", a=100, b=103); assert d["playing"] and not heard.player.on and phone.call("pc_sound")["at"] == 100
    heard._audio_media_status_changed(QMediaPlayer.MediaStatus.LoadedMedia); assert heard.player.on and heard.player.at == 100000 and heard.segment_stop_ms == 103000


def test_no_sound_output_is_told(phone, heard, monkeypatch):   # noqa: F811
    monkeypatch.setattr(phone_sound, "QMediaDevices", type("D", (), {"defaultAudioOutput": staticmethod(lambda: type("O", (), {"description": lambda s: ""})())}))
    assert "no sound output" in phone.call("pc_sound", 409, do="on")["error"]


def test_the_lines_are_guessed_the_same(phone, js):   # noqa: F811
    p = phone.call("pack_rolls"); rows = phone.call("pack")["rows"]; c = {k: p[k] for k in ("clues", "dm", "leaps", "chars")}; seen = 0
    for kind in p["form"]["kinds"]:
        fam = p["form"]["families"][kind]
        for i, l in enumerate(rows):
            want = phone.page.desk._finder._guess_lines(next(s for s in phone.page.desk._finder.segments if s["_edit_id"] == l["id"]), kind); seen += len(want) > 1
            r = js("((c,rows,i,f,g)=>guessOf(c,rows,rows[i],f,g,'',''))", c, rows, i, fam, p["form"]["labels"][fam]); assert r == want, (kind, l)
        if seen > 400: break
    assert seen > 40


def test_the_parts_of_a_split_line_get_their_names(phone):   # noqa: F811
    p = phone.call("pack_rolls"); assert p["said_as"]["mira"] == "S1" and p["codes"]["t"] == "S2"
    a = line(phone, "e8"); d = ok(phone.call("send", ops=[op("line", new="new-1", id="e8", before=a["text"], was=a["speaker"], text="Everyone, a save. | {Tov} Which one? | {M} Mine?"), op("line", id="new-1|1", before="Which one?", was="S2", text="Which one then?"), op("line_right", id="new-1|2", before="Mine?", was="S1")]))
    s = saved(phone); assert s["e8"]["text"] == "Everyone, a save." and s[d["ids"]["new-1|1"]]["text"] == "Which one then?" and s[d["ids"]["new-1|2"]]["speaker_id"] == "S1"


def test_a_new_initiative_table(phone):   # noqa: F811
    p = phone.call("pack_rolls"); assert p["dex"].keys() == {"Mira", "Tov"} and ["e9", 8, None] in p["numbers"]
    rows = [{"key": "", "name": "Mira", "total": 8, "line": "e9", "nat": None, "adv": ""}, {"key": "", "name": "Tov", "total": None, "nat": None, "adv": "", "line": ""}, {"key": "", "name": "Wolf", "total": 12, "nat": None, "adv": "", "line": "", "npc": True}]
    d = ok(phone.call("send", ops=[op("save_initiative", new="new-i", edit_id="e9", rows=rows), op("tick", key="new-i|0", on=False)])); t = {r["name"]: r for r in phone.call("initiative", edit_id="e9")["rows"]}
    assert t["Mira"]["total"] == 8 and t["Wolf"]["total"] == 12 and "new-i|2" in d["ids"] and not roll(phone.call("rolls"), lambda x: x["key"] == d["ids"]["new-i|0"])["checked"]
    no = phone.call("send", ops=[op("save_initiative", new="new-j", edit_id="e9", rows=rows)])["did"][0]; assert "of its own" in no["why"]


def test_the_log_taken_along_gives_the_same_table_and_stats(phone, js):   # noqa: F811
    p = phone.call("pack_rolls"); t = js("tableOf", p["log"]); assert [{k: v for k, v in r.items() if k != "text"} for r in t] == [{k: v for k, v in r.items() if k != "text"} for r in p["table"]] and len(t) > 4
    s = js("statsOf", p["log"], p["stats"]); assert {k: sorted(s[k]) if k == "dealt" else s[k] for k in s} == {k: sorted(v) if k == "dealt" else v for k, v in p["stats"].items()}


def test_a_book_is_looked_through_once():
    from app import stat_blocks as B
    book = "# Beasts\n\n### Grey Wolf\n**Armor Class** 13\n**Damage Resistances** cold, fire; slashing from nonmagical attacks\n\n## Grik the Small\nNo figures.\n"; B._HEADS.clear()
    c = B.creature([("Beasts", book)], "grey wolf"); assert c and c["resists"] == ["Cold", "Fire"] and c["book"] == "Beasts" and B.creature([("Beasts", book)], "Nobody Here") is None and B.creature([("Beasts", book)], "Grik the Small") is None and len(B._HEADS) == 1
    assert phone_along.LOG


def test_a_recording_that_cannot_be_played_is_told(phone, heard):   # noqa: F811
    heard.player.media = QMediaPlayer.MediaStatus.InvalidMedia; assert "cannot be played" in phone.call("pc_sound", 409, do="play", a=3)["error"] and not heard.player.on


def test_playing_goes_on_when_the_listening_copy_comes_in(phone, heard, monkeypatch, tmp_path):   # noqa: F811
    """The levelled copy is ready just after a session was opened: stopping the player says "loaded" once more, of the old recording."""
    copy = tmp_path / "copy.wav"; copy.write_bytes(b"RIFF"); p = heard.player; phone.call("pc_sound", do="play", a=60, b=63); p.at = 60500
    def stop(): p.on = False; heard.segment_stop_ms = None; heard._audio_media_status_changed(QMediaPlayer.MediaStatus.LoadedMedia)
    def source(_url): p.on, p.at, p.media = False, 0, QMediaPlayer.MediaStatus.LoadingMedia
    p.stop, p.setSource = stop, source; heard._switch_listening_source(str(copy)); assert not p.on and phone.call("pc_sound")["at"] == 60.5 and phone.call("pc_sound")["playing"]
    p.media = QMediaPlayer.MediaStatus.LoadedMedia; heard._audio_media_status_changed(p.media); assert p.on and p.at == 60500 and heard.segment_stop_ms == 63000
