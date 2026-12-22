"""v2.86: only the program itself writes config.json, never with another data folder than the file names, and what it replaces is
kept. On 22 December 2026 a test that opened the main window on an empty folder had saved its settings over the user's."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    """A second copy of the module (conftest switches the saving of the first one off) for a program folder of its own."""
    spec = importlib.util.spec_from_file_location("app.config_for_test", ROOT / "app" / "config.py")
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    monkeypatch.setattr(module, "app_root", lambda: tmp_path)
    monkeypatch.setenv("QT_QPA_PLATFORM", "windows")
    (tmp_path / "config.json").write_text(json.dumps({"data_dir": "data", "app_theme": "dark", "last_campaign_id": "a"}), encoding="utf-8")
    return module


def on_disk(tmp_path):
    return json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))


def copies(tmp_path):
    return sorted((tmp_path / "backups" / "settings").glob("*.json"))


def test_a_script_or_test_writes_nothing(cfg, tmp_path):
    before = on_disk(tmp_path)
    assert cfg.save_config({**cfg.load_config(), "app_theme": "light"}) is False
    assert on_disk(tmp_path) == before and not copies(tmp_path)


def test_the_program_saves_and_keeps_what_it_replaced(cfg, tmp_path):
    cfg.let_this_program_save()
    first = on_disk(tmp_path)
    assert cfg.save_config({**cfg.load_config(), "app_theme": "light"}) is True
    assert on_disk(tmp_path)["app_theme"] == "light"
    assert [json.loads(p.read_text(encoding="utf-8")) for p in copies(tmp_path)] == [first]


def test_another_campaign_alone_keeps_no_copy(cfg, tmp_path):
    cfg.let_this_program_save()
    cfg.save_config(cfg.load_config()); made = len(copies(tmp_path))
    assert cfg.save_config({**cfg.load_config(), "last_campaign_id": "b"}) is True
    assert on_disk(tmp_path)["last_campaign_id"] == "b" and len(copies(tmp_path)) == made


def test_never_with_another_data_folder(cfg, tmp_path):
    said = []
    cfg.let_this_program_save(said.append)
    before = on_disk(tmp_path)
    assert cfg.save_config({**cfg.load_config(), "data_dir": str(tmp_path / "empty")}) is False
    assert on_disk(tmp_path) == before and len(said) == 1 and "another data folder" in said[0]


def test_the_same_folder_written_in_full_is_the_same(cfg, tmp_path):
    cfg.let_this_program_save()
    assert cfg.save_config({**cfg.load_config(), "data_dir": str(tmp_path / "data")}) is True


def test_a_run_without_a_screen_writes_nothing(cfg, tmp_path, monkeypatch):
    cfg.let_this_program_save()
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    before = on_disk(tmp_path)
    assert cfg.save_config({**cfg.load_config(), "app_theme": "light"}) is False
    assert on_disk(tmp_path) == before


def test_the_first_start_can_save(cfg, tmp_path):
    (tmp_path / "config.json").unlink()
    cfg.let_this_program_save()
    assert cfg.save_config(cfg.default_config()) is True and on_disk(tmp_path)["whisper_model"] == "large-v3"


# What happened: the whole program (or only its window) on an empty folder, one campaign selected.
SCRIPT = r"""
import json, sys, logging
from pathlib import Path
root, how = Path(sys.argv[1]), sys.argv[2]
import app.config as cfg, app.main as main
cfg.app_root = lambda: root
test = {**cfg.default_config(), **{k: str(root / "empty" / k) for k in ("data_dir", "recordings_dir", "logs_dir", "backups_dir")}}
cfg.ensure_directories(test)
from app.database import Database
db = Database(f"{test['data_dir']}/localsessionkeeper.sqlite3"); db.create_campaign("Made up", "", "")
if how == "window":
    from PySide6.QtWidgets import QApplication
    app = QApplication([]); w = main.MainWindow(db, test, logging.getLogger("t")); assert w.current_campaign_id
else:
    db.close(); cfg.load_config = main.load_config = lambda: test
    from PySide6.QtCore import QTimer
    show = main.MainWindow.show
    main.MainWindow.show = lambda self: (show(self), QTimer.singleShot(300, main.QApplication.instance().quit))
    main.main()
"""


@pytest.mark.parametrize("how", ["window", "program"])
def test_a_script_on_an_empty_folder_leaves_the_settings_alone(tmp_path, how):
    mine = {"data_dir": "data", "last_campaign_id": "a", "app_theme": "dark"}
    (tmp_path / "config.json").write_text(json.dumps(mine), encoding="utf-8")
    script = tmp_path / "script.py"; script.write_text(SCRIPT, encoding="utf-8")
    done = subprocess.run([sys.executable, str(script), str(tmp_path), how], cwd=ROOT, capture_output=True, text=True, timeout=40,
                          env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(ROOT)})
    assert done.returncode == 0, done.stderr[-2000:]
    assert on_disk(tmp_path) == mine
