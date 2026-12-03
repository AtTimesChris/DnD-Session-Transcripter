import io
import sys
import urllib.error

import pytest

from app import ddb_auth, ddb_import

FAKE = "fake-session-value-for-tests-0123456789abcdef"


def test_clean_cookie_accepts_value_pair_or_header():
    assert ddb_auth.clean_cookie(FAKE) == FAKE
    assert ddb_auth.clean_cookie(f" CobaltSession={FAKE} ") == FAKE
    assert ddb_auth.clean_cookie(f"Preferences=x; CobaltSession={FAKE}; other=y") == FAKE
    with pytest.raises(ValueError):
        ddb_auth.clean_cookie("my password")
    with pytest.raises(ValueError):
        ddb_auth.clean_cookie("")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI")
def test_session_is_encrypted_round_trips_and_is_deleted(tmp_path):
    path = tmp_path / "s.bin"
    ddb_auth.save_session(FAKE, path)
    assert FAKE.encode() not in path.read_bytes()
    assert ddb_auth.load_session(path) == FAKE and ddb_auth.has_session(path)
    assert ddb_auth.clear_session(path) and not ddb_auth.has_session(path)
    with pytest.raises(ddb_auth.NotConnected):
        ddb_auth.load_session(path)


def test_token_and_expiry():
    assert ddb_auth.token_from_cookie(FAKE, post=lambda c: {"token": "tok", "ttl": 300}) == "tok"
    with pytest.raises(ddb_auth.SessionExpired):
        ddb_auth.token_from_cookie(FAKE, post=lambda c: {})

    def refused(c):
        raise urllib.error.HTTPError(ddb_auth.TOKEN_URL, 401, "Unauthorized", {}, io.BytesIO(b""))
    with pytest.raises(ddb_auth.SessionExpired):
        ddb_auth.token_from_cookie(FAKE, post=refused)


def test_character_request_carries_token_only_when_given(monkeypatch):
    seen = []

    class Resp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake_open(request, timeout=0):
        seen.append(request.get_header("Authorization"))
        return Resp(b'{"data": {"name": "X"}}')
    monkeypatch.setattr(ddb_import.urllib.request, "urlopen", fake_open)
    ddb_import.fetch_character_payload("https://www.dndbeyond.com/characters/123", None)
    ddb_import.fetch_character_payload("https://www.dndbeyond.com/characters/123", "tok")
    assert seen == [None, "Bearer tok"]


def test_session_file_lives_outside_the_program_folder():
    from pathlib import Path
    program = Path(ddb_import.__file__).resolve().parents[1]
    assert program not in ddb_auth.session_path().resolve().parents
