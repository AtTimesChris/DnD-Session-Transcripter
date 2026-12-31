from datetime import datetime
from pathlib import Path
import json
import logging
import os
import shutil

APP_NAME = "Local SessionKeeper"
APP_VERSION = "2.159"

def app_root() -> Path:
    # Keep portable data alongside the application when running from source.
    return Path(__file__).resolve().parent.parent

def default_config() -> dict:
    return {
        "data_dir": str(app_root() / "data"),
        "recordings_dir": str(app_root() / "recordings"),
        "logs_dir": str(app_root() / "logs"),
        "backups_dir": str(app_root() / "backups"),
        "obsidian_vault": "",
        "obsidian_export_vault": "",
        "obsidian_folder": "SessionKeeper",
        "allowed_extensions": [".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".mp4", ".mkv", ".webm"],
        "whisper_model": "large-v3",
        "whisper_device": "cuda",
        "whisper_compute_type": "int8_float16",
        # Off: hotwords are re-sent before every 30-second window and made Whisper loop
        # and drop whole windows of speech in a full-session test (v2.29r2).
        "whisper_use_hotwords": False,
        # Neutral punctuated sentence (no names) before every window, so Whisper keeps
        # punctuating instead of cutting after every phrase (v2.29.1).
        "whisper_style_hint": True,
        "whisper_language": "en",   # v2.66: every Whisper run is told the language
        # Lower = keeps quieter speech (faster-whisper default is 0.5). 0 = library default.
        "whisper_vad_threshold": 0.4,
        "audio_normalise_loudness": True,
        "diarization_device": "cuda",
        # 0 = let pyannote decide. Set diarization_num_speakers to the exact
        # table size (players + DM) for the most reliable speaker separation.
        "diarization_num_speakers": 0,
        "diarization_min_speakers": 5,
        "diarization_max_speakers": 0,
        "diarization_match_threshold": 0.60,
        "diarization_short_unknown_seconds": 0,
        "use_campaign_context": False,
        # v2.47: View → Colours…
        "app_theme": "system",          # system / light / dark
        "speaker_colours": "okabe_ito", # see theme.SPEAKER_SCHEMES
        "speaker_symbols": True,        # a symbol beside each speaker, so colour is never the only clue
        # v2.86: where llama-server.exe and a model file (*.gguf) are, for "Recap from kept points"
        "local_model_folder": "overnight-models",
        # v2.88: File → Backup folder… ("" = none chosen)
        "backup_folder": "",
        "backup_folder_daily": True,
        "backup_folder_as_is": "",   # v2.95.1: you said No to using the folder above this one
    }

fault = ""   # v2.153: why config.json could not be read ("" = it could): main.py asks before the program goes on without your settings


def read_settings(path) -> dict:
    """The settings in the file. ValueError when it is no JSON object. Notepad may put a mark (BOM) before the first letter: that is no fault."""
    saved = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(saved, dict):
        raise ValueError("it holds no settings (they stand between { and })")
    return saved


def load_config() -> dict:
    global fault
    path, fault = app_root() / "config.json", ""
    config = default_config()
    if path.exists():
        try:
            config.update(read_settings(path))
        except Exception as exc:
            fault = str(exc) or type(exc).__name__
            # Do not silently discard a hand-edited file: keep a copy, then use defaults.
            try:
                shutil.copy2(path, path.with_suffix(".json.bad"))
            except Exception:
                pass
    return config

# v2.86: on 22 December 2026 a test that opened the main window on an empty folder saved its own settings here, and the
# program then opened that empty folder instead of the user's campaigns. So: only the program itself may write the file, never
# with another data folder than the file names, and the settings it replaces are kept.
_program = False
_tell = None

def let_this_program_save(tell=None) -> None:
    """Called by main.py only. Without it (tests, checks, any script that opens a window) save_config writes nothing."""
    global _program, _tell
    _program, _tell = True, tell or _tell

def is_the_program() -> bool:
    """False in tests, checks and scripts: they must not touch your settings or your backup folder."""
    return _program and os.environ.get("QT_QPA_PLATFORM", "").split(":")[0] not in ("offscreen", "minimal")

def _folder(config: dict) -> str:
    return os.path.normcase((app_root() / str(config.get("data_dir") or "data")).expanduser().resolve())

def _why_not(config: dict, now) -> str:
    """Why these settings may not be written ("" = they may). now: the settings in the file, or None."""
    if not _program:
        return "only the program itself may save them"
    if os.environ.get("QT_QPA_PLATFORM", "").split(":")[0] in ("offscreen", "minimal"):
        return "this run has no screen, so it is a test"
    if _folder(config) != _folder(now if now is not None else default_config()):
        return "they name another data folder than config.json does"
    return ""

def _keep_copy(path: Path, now: dict, config: dict) -> None:
    """The settings about to be replaced go to backups/settings, unless only the campaign last opened changes. None is removed."""
    if all(now.get(k) == config.get(k) for k in {*now, *config} - {"last_campaign_id"}):
        return
    folder = app_root() / "backups" / "settings"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
    shutil.copy2(path, folder / f"config_{stamp}.json")

def save_config(config: dict) -> bool:
    """False: not saved (the reason is in the log, and shown when the program has a window)."""
    path = app_root() / "config.json"
    log = logging.getLogger("localsessionkeeper")
    try:
        now = read_settings(path)
    except (OSError, ValueError):
        now = None   # no file yet, or one that cannot be read
    why = "config.json cannot be read, and saving would put the standard settings over yours" if now is None and path.is_file() else ""
    why = _why_not(config, now) or why
    if why:
        log.warning("Settings not saved: %s", why)
        if _tell:
            _tell(f"The settings were not saved: {why}. Close the program and open it again.")
        return False
    if now is not None:
        try:
            _keep_copy(path, now, config)
        except OSError:
            log.exception("No copy of the settings before this change")
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)  # atomic: a crash never leaves a half-written config
    return True

def ensure_directories(config: dict) -> None:
    for key in ("data_dir", "recordings_dir", "logs_dir", "backups_dir"):
        Path(config[key]).expanduser().mkdir(parents=True, exist_ok=True)
