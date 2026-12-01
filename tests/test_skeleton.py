from importlib import metadata
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings, key_warnings, load_dotenv
from app.main import create_app


def test_health_returns_ok_and_installed_version(tmp_path):
    client = TestClient(create_app(get_settings({"DATA_DIR": str(tmp_path)})))
    resp = client.get("/health")
    assert resp.status_code == 200
    # The version the deployed release was installed with, so a deploy can be
    # confirmed from outside the Pi.
    assert resp.json() == {"status": "ok", "version": metadata.version("meal-planner")}


def test_health_version_unknown_when_not_installed(tmp_path, monkeypatch):
    def not_installed(name: str) -> str:
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "version", not_installed)
    client = TestClient(create_app(get_settings({"DATA_DIR": str(tmp_path)})))
    assert client.get("/health").json() == {"status": "ok", "version": "unknown"}


def test_settings_defaults():
    s = get_settings({})
    assert s.port == 8080
    assert s.data_dir == Path("data")
    assert s.ytdlp_cookies is None
    assert s.db_path == Path("data/meal-planner.db")
    assert s.claude_model == "claude-opus-5-5"
    assert s.transcribe_model == "whisper-1"


def test_settings_from_env():
    s = get_settings(
        {"PORT": "9000", "DATA_DIR": "/var/lib/mp", "YTDLP_COOKIES": "/c.txt", "APP_PASSWORD": "pw"}
    )
    assert s.port == 9000
    assert s.data_dir == Path("/var/lib/mp")
    assert s.ytdlp_cookies == Path("/c.txt")
    assert s.app_password == "pw"


def test_anthropic_key_as_transcribe_key_is_flagged():
    # A real mix-up: the Claude key pasted into TRANSCRIBE_API_KEY, so OpenAI
    # rejected it the first time a video needed transcribing.
    warnings = key_warnings(get_settings({"TRANSCRIBE_API_KEY": "sk-ant-fake-not-a-real-key"}))
    assert len(warnings) == 1
    assert "TRANSCRIBE_API_KEY" in warnings[0]
    assert "Anthropic" in warnings[0]
    assert "sk-ant-fake" not in warnings[0]  # never echo the key


def test_ordinary_keys_are_not_flagged():
    assert key_warnings(get_settings({})) == []
    assert key_warnings(get_settings({"TRANSCRIBE_API_KEY": "sk-proj-fake"})) == []


def test_effort_defaults_to_low_and_is_read_from_env():
    assert get_settings({}).claude_effort == "low"
    assert get_settings({"CLAUDE_EFFORT": " MAX "}).claude_effort == "max"
    assert key_warnings(get_settings({"CLAUDE_EFFORT": "max"})) == []


def test_unknown_effort_is_flagged_and_falls_back_to_low():
    s = get_settings({"CLAUDE_EFFORT": "maximum"})
    assert s.claude_effort == "low"
    [warning] = key_warnings(s)
    assert "CLAUDE_EFFORT" in warning and "low" in warning


def test_key_mix_up_is_logged_at_startup(tmp_path, caplog):
    create_app(get_settings({"DATA_DIR": str(tmp_path), "TRANSCRIBE_API_KEY": "sk-ant-fake"}))
    assert any(
        r.levelname == "WARNING" and "TRANSCRIBE_API_KEY" in r.getMessage() for r in caplog.records
    )


def test_dotenv_does_not_override_existing(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text('# comment\nMP_TEST_A="from file"\nMP_TEST_B=file\n')
    monkeypatch.setenv("MP_TEST_B", "real")
    monkeypatch.delenv("MP_TEST_A", raising=False)
    load_dotenv(env_file)
    import os

    assert os.environ["MP_TEST_A"] == "from file"
    assert os.environ["MP_TEST_B"] == "real"


def test_app_creates_and_migrates_database(tmp_path):
    app = create_app(get_settings({"DATA_DIR": str(tmp_path / "d")}))
    assert (tmp_path / "d" / "meal-planner.db").is_file()
    from app import db

    conn = db.connect(app.state.settings.db_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] >= 1
