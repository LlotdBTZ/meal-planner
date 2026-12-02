"""app.main.run(): a port the service may not use gets a plain-English hint, not a crash loop."""

import socket

import pytest
import uvicorn

from app import main


class _DeniedSocket(socket.socket):
    def bind(self, address):
        raise PermissionError(13, "Permission denied")


class _InUseSocket(socket.socket):
    def bind(self, address):
        raise OSError(98, "Address already in use")


def test_port_problem_explains_a_denied_low_port(monkeypatch):
    monkeypatch.setattr(main.socket, "socket", _DeniedSocket)
    problem = main.port_problem(main.LISTEN_HOST, 80)
    assert problem is not None
    assert "port 80" in problem
    assert "deploy/install.sh" in problem
    assert "PORT=8080" in problem


def test_port_problem_is_none_for_a_free_port():
    assert main.port_problem("127.0.0.1", 0) is None


def test_port_problem_leaves_other_bind_errors_to_uvicorn(monkeypatch):
    # e.g. port already in use: uvicorn's own message says so clearly enough
    monkeypatch.setattr(main.socket, "socket", _InUseSocket)
    assert main.port_problem(main.LISTEN_HOST, 8080) is None


def test_run_exits_with_the_hint_instead_of_starting(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MEAL_PLANNER_ENV_FILE", str(tmp_path / "no.env"))
    monkeypatch.setattr(main, "port_problem", lambda host, port: "use another port")
    monkeypatch.setattr(main, "create_app", lambda settings: pytest.fail("app started"))
    with pytest.raises(SystemExit) as exc:
        main.run()
    assert exc.value.code == "use another port"


def test_run_starts_uvicorn_on_the_configured_port(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MEAL_PLANNER_ENV_FILE", str(tmp_path / "no.env"))
    monkeypatch.setenv("PORT", "8123")
    monkeypatch.setattr(main, "port_problem", lambda host, port: None)
    monkeypatch.setattr(main, "create_app", lambda settings: "app")
    started = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: started.update(app=app, **kw))
    main.run()
    assert started == {"app": "app", "host": main.LISTEN_HOST, "port": 8123, "workers": 1}


def test_run_sends_the_apps_info_logs_to_the_journal(monkeypatch, tmp_path):
    # Bug: only warnings reached the journal (Python's last-resort handler), so
    # info lines such as each job step's time were dropped.
    import logging

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MEAL_PLANNER_ENV_FILE", str(tmp_path / "no.env"))
    monkeypatch.setattr(main, "port_problem", lambda host, port: None)
    monkeypatch.setattr(main, "create_app", lambda settings: "app")
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: None)
    app_logger = logging.getLogger("app")
    monkeypatch.setattr(app_logger, "handlers", [])
    monkeypatch.setattr(app_logger, "level", logging.NOTSET)
    main.run()
    main.run()  # a second call doesn't add a second handler (no doubled lines)
    assert app_logger.getEffectiveLevel() == logging.INFO
    assert len(app_logger.handlers) == 1
