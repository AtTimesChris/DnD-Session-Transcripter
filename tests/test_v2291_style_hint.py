import json
import re
from app.transcription import STYLE_HINT, choose_window_prompt
from app.config import default_config
from app.compare_logic import describe_run


def test_style_hint_used_when_no_name_hotwords():
    assert choose_window_prompt("", True) == (STYLE_HINT, "style")


def test_style_hint_can_be_switched_off():
    assert choose_window_prompt("", False) == ("", "")


def test_name_hotwords_take_the_slot_when_user_turns_them_on():
    text, kind = choose_window_prompt("Gleam, Tsu", True)
    assert (text, kind) == ("Gleam, Tsu", "names")


def test_style_hint_has_no_campaign_names_and_is_punctuated():
    # Proper nouns would prime Whisper just like hotwords did; only "I" may be capitalised mid-sentence.
    words = re.findall(r"[A-Za-z']+", STYLE_HINT)
    sentence_starts = {m.group(1) for m in re.finditer(r"(?:^|[.?!]\s+)([A-Za-z']+)", STYLE_HINT)}
    assert all(w.islower() or w in sentence_starts or w in ("I", "I'll") for w in words)
    assert STYLE_HINT.rstrip()[-1] in ".?!" and "," in STYLE_HINT


def test_style_hint_on_by_default():
    assert default_config()["whisper_style_hint"] is True


class _Run(dict):
    def keys(self):
        return super().keys()


def _run(meta):
    return _Run(model_name="large-v3", device="cuda", compute_type="int8_float16",
                created_at="2026-11-22T10:00:00", segment_count=1, metadata_json=json.dumps(meta))


def test_compare_shows_style_hint_state():
    assert "Punctuation style hint: on" in describe_run(_run({"hotwords_used": False, "style_hint_used": True}))
    # Versions from v2.18r1-v2.29r2 recorded hotwords but had no style hint: shown as off.
    assert "Punctuation style hint: off" in describe_run(_run({"hotwords_used": True}))
    # Versions with no settings recorded at all.
    assert "Punctuation style hint: not recorded" in describe_run(_run({}))
