"""Tests must never write the real settings file (v2.50.2): a main window built on a temporary database saved that
database's campaign into config.json as the last one used."""
import pytest


@pytest.fixture(autouse=True, scope="session")
def _settings_are_not_saved():
    import app.config as cfg
    patch = pytest.MonkeyPatch()
    patch.setattr(cfg, "save_config", lambda config: None)
    yield
    patch.undo()
