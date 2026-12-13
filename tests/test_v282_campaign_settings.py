"""v2.82 (N170): Audio settings kept for one campaign: used for its sessions only, the shared ones untouched."""
import pytest

from app.campaign_settings import KEYS, own_settings, save_settings, settings_for
from test_v266_main_window import _session, app, window   # noqa: F401  (fixtures)


class Meta(dict):
    meta_get = dict.get

    def meta_set(self, k, v):
        self[k] = v


VALUES = {k: 1 for k in KEYS} | {"whisper_language": "detect", "diarization_min_speakers": 7, "whisper_model": "medium"}


def test_campaign_only_leaves_the_shared_settings():
    db, cfg = Meta(), {"whisper_language": "en", "diarization_min_speakers": 5, "whisper_model": "large-v3"}
    save_settings(cfg, db, "a", VALUES, True)
    assert cfg == {"whisper_language": "en", "diarization_min_speakers": 5, "whisper_model": "medium"}   # the model is the PC's
    assert settings_for(cfg, db, "a")["diarization_min_speakers"] == 7 and settings_for(cfg, db, "b")["diarization_min_speakers"] == 5
    assert cfg["diarization_min_speakers"] == 5


def test_shared_again_removes_the_campaigns_own():
    db, cfg = Meta(), {"diarization_min_speakers": 5}
    save_settings(cfg, db, "a", VALUES, True); save_settings(cfg, db, "a", dict(VALUES, diarization_min_speakers=4), False)
    assert own_settings(db, "a") == {} and settings_for(cfg, db, "a")["diarization_min_speakers"] == 4


def test_odd_saved_values_are_ignored():
    assert own_settings(Meta({"campaign_settings|a": "{bad"}), "a") == {} and own_settings(Meta({"campaign_settings|a": "[1]"}), "a") == {}
    assert own_settings(Meta({"campaign_settings|a": '{"whisper_device": "cpu", "whisper_language": "en"}'}), "a") == {"whisper_language": "en"}
    assert own_settings(None, "a") == {} and own_settings(Meta(), None) == {}


def test_the_window_shows_both(app):
    from app.audio_settings import AudioSettingsDialog
    from app.config import default_config
    d = AudioSettingsDialog(dict(default_config(), diarization_min_speakers=5), campaign="Probe", own={"diarization_min_speakers": 8})
    assert d.campaign_only.isChecked() and d.values()["diarization_min_speakers"] == 8
    d.campaign_only.setChecked(False)   # back to the shared settings: shown, so Save cannot spread the campaign's own
    assert d.values()["diarization_min_speakers"] == 5
    assert set(KEYS) <= set(d.values())
    assert AudioSettingsDialog(default_config()).campaign_only.isHidden()   # no campaign open


def test_saved_from_the_main_window_and_used_by_a_run(window, app, monkeypatch):
    w, db, tmp = window
    rid, run_id = _session(w, db, tmp)
    from app import main_window as mw

    class Dialog(mw.AudioSettingsDialog):
        def exec(self):
            self.min_speakers.setValue(9); self.campaign_only.setChecked(True); return True
    monkeypatch.setattr(mw, "AudioSettingsDialog", Dialog)
    shared = w.config.get("diarization_min_speakers")
    w.audio_settings()
    assert w.config.get("diarization_min_speakers") == shared and own_settings(db, w.current_campaign_id)["diarization_min_speakers"] == 9
    seen = {}

    class Stop(Exception):
        pass

    def worker(*a, **k):
        seen.update(k); raise Stop
    monkeypatch.setattr(mw, "DiarizationWorker", worker)
    monkeypatch.setattr("app.credentials.get_huggingface_token", lambda *a, **k: "probe")
    monkeypatch.setattr(w, "selected_recording_id", lambda: rid)
    monkeypatch.setattr(mw.QInputDialog, "getItem", lambda parent, title, label, items, *a, **k: (items[0], True))
    with pytest.raises(Stop):
        w.diarize_selected(queued=True)
    assert seen["min_speakers"] == 9
