import pytest
from fastapi.testclient import TestClient

from app.auth import LoginRateLimiter, safe_next
from app.config import get_settings
from app.main import create_app

PASSWORD = "correct horse"


def make_client(tmp_path, **env):
    settings = get_settings(
        {
            "DATA_DIR": str(tmp_path),
            "APP_PASSWORD": PASSWORD,
            "SESSION_SECRET": "test-secret",
            **env,
        }
    )
    return TestClient(create_app(settings), follow_redirects=False)


@pytest.fixture
def client(tmp_path):
    return make_client(tmp_path)


def login(client, password=PASSWORD, next_="/"):
    return client.post("/login", data={"password": password, "next": next_})


def test_protected_page_redirects_to_login_with_next(client):
    resp = client.get("/add?url=https%3A%2F%2Fwww.tiktok.com%2Fx")
    assert resp.status_code == 303
    assert (
        resp.headers["location"]
        == "/login?next=%2Fadd%3Furl%3Dhttps%253A%252F%252Fwww.tiktok.com%252Fx"
    )


def test_api_without_login_returns_401(client):
    resp = client.get("/api/whoami")
    assert resp.status_code == 401


def test_health_needs_no_login(client):
    assert client.get("/health").status_code == 200


def test_login_page_renders(client):
    resp = client.get("/login?next=/week")
    assert resp.status_code == 200
    assert 'name="password"' in resp.text
    assert 'value="/week"' in resp.text


def test_wrong_password_rejected(client):
    resp = login(client, "nope")
    assert resp.status_code == 401
    assert "Wrong password" in resp.text
    assert "mp_session" not in resp.cookies


def test_right_password_sets_cookie_and_redirects_to_next(client):
    resp = login(client, next_="/week")
    assert resp.status_code == 303
    assert resp.headers["location"] == "/week"
    cookie = resp.headers["set-cookie"]
    assert "mp_session=" in cookie
    assert "HttpOnly" in cookie
    assert "Max-Age=31536000" in cookie
    assert "samesite=lax" in cookie.lower()
    assert client.get("/").status_code == 200
    assert client.get("/api/whoami").json() == {"logged_in": True}


def test_next_must_be_local(client):
    assert login(client, next_="https://evil.example/").headers["location"] == "/"


def test_logout_clears_session(client):
    login(client)
    resp = client.post("/logout")
    assert resp.status_code == 303
    assert client.get("/").status_code == 303


def test_tampered_cookie_rejected(client):
    client.cookies.set("mp_session", "forged.value.here")
    assert client.get("/").status_code == 303


def test_changing_password_logs_everyone_out(tmp_path):
    first = make_client(tmp_path)
    login(first)
    cookie = first.cookies.get("mp_session")
    second = make_client(tmp_path, APP_PASSWORD="new password")
    second.cookies.set("mp_session", cookie)
    assert second.get("/").status_code == 303


def test_no_password_configured_turns_login_off(tmp_path):
    client = make_client(tmp_path, APP_PASSWORD="")
    assert client.get("/").status_code == 200
    assert client.get("/add?url=https%3A%2F%2Fwww.tiktok.com%2Fx").status_code == 200
    assert client.get("/api/whoami").json() == {"logged_in": True}
    resp = client.post("/week/clear?next=/week")
    assert resp.status_code == 303
    assert not resp.headers["location"].startswith("/login")


def test_login_off_is_logged_loudly_at_startup(tmp_path, caplog):
    make_client(tmp_path, APP_PASSWORD="")
    assert any(
        r.levelname == "WARNING" and "login is OFF" in r.getMessage() for r in caplog.records
    )


def test_login_on_logs_no_warning(tmp_path, caplog):
    make_client(tmp_path)
    assert not any("login is OFF" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("next_", ["/week", "https://evil.example/", "/\\evil.example"])
def test_login_goes_home_when_login_is_off(tmp_path, next_):
    # Never redirects to the given next=, so there's nothing to misuse (CodeQL #13, #14).
    client = make_client(tmp_path, APP_PASSWORD="")
    resp = client.get("/login", params={"next": next_})
    assert resp.status_code == 303
    assert resp.headers["location"] == "/"
    resp = login(client, "", next_=next_)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/"


def test_too_many_failures_are_blocked(client):
    for _ in range(5):
        assert login(client, "nope").status_code == 401
    resp = login(client)  # even the right password, while blocked
    assert resp.status_code == 429


@pytest.mark.parametrize(
    "value, expected",
    [
        ("/week", "/week"),
        ("/add?url=x", "/add?url=x"),
        (None, "/"),
        ("", "/"),
        ("https://evil.example", "/"),
        ("//evil.example", "/"),
        ("/\\evil.example", "/"),
        ("week", "/"),
        # Browsers drop tabs/newlines in URLs, turning these into //evil.example.
        ("/\t/evil.example", "/"),
        ("/\n/evil.example", "/"),
        ("/\r\n/evil.example", "/"),
        ("/week\x00", "/"),
    ],
)
def test_safe_next(value, expected):
    assert safe_next(value) == expected


def test_rate_limiter_window_expires():
    now = [1000.0]
    limiter = LoginRateLimiter(max_failures=2, window_seconds=60, clock=lambda: now[0])
    limiter.record_failure("ip")
    assert not limiter.is_blocked("ip")
    limiter.record_failure("ip")
    assert limiter.is_blocked("ip")
    assert not limiter.is_blocked("other")
    now[0] += 61
    assert not limiter.is_blocked("ip")
    limiter.record_failure("ip")
    limiter.reset("ip")
    assert not limiter.is_blocked("ip")


@pytest.mark.parametrize(
    "path, headers, expected",
    [
        # the page the form said to come back to
        ("/week/add/5?next=/%3Fq%3Dtacos", {}, "/?q=tacos"),
        ("/week/clear?next=/week", {}, "/week"),
        # no next: the page the form was on, if it's this app
        ("/recipe/5/edit", {"referer": "http://testserver/recipe/5/edit"}, "/recipe/5/edit"),
        ("/review/3", {"referer": "http://testserver/review/3?x=1"}, "/review/3?x=1"),
        # never another site, and never the POST-only address itself
        ("/week/add/5?next=https://evil.example", {}, "/"),
        ("/week/add/5", {"referer": "https://evil.example/week"}, "/"),
        ("/week/add/5", {}, "/"),
    ],
)
def test_expired_login_on_a_form_post_comes_back_to_a_page(client, path, headers, expected):
    # Bug: next was the POST's own address, so after logging in the browser did a GET
    # on a POST-only route (/week/add/5) and got "Method Not Allowed".
    resp = client.post(path, headers=headers)
    assert resp.status_code == 303
    resp = login(client, next_=parse_next(resp.headers["location"]))
    assert resp.headers["location"] == expected


def parse_next(location):
    from urllib.parse import parse_qs, urlsplit

    return parse_qs(urlsplit(location).query)["next"][0]
