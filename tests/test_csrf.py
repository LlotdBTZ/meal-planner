import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.csrf import is_cross_site
from app.main import create_app

HOST = "meals.lan:8080"


@pytest.mark.parametrize(
    "method, headers, blocked",
    [
        # reading is always fine: links and the iOS Shortcut open pages from anywhere
        ("GET", {"sec-fetch-site": "cross-site"}, False),
        ("HEAD", {"origin": "https://evil.example"}, False),
        ("OPTIONS", {"sec-fetch-site": "cross-site"}, False),
        # Sec-Fetch-Site, when the browser sends it
        ("POST", {"sec-fetch-site": "same-origin"}, False),
        ("POST", {"sec-fetch-site": "none"}, False),
        ("POST", {"sec-fetch-site": "cross-site"}, True),
        # same-site is another app on the same host or domain, e.g. Pi-hole on port 80
        ("POST", {"sec-fetch-site": "same-site"}, True),
        ("POST", {"sec-fetch-site": "something-new"}, True),
        # it wins over Origin when both are sent
        ("POST", {"sec-fetch-site": "same-origin", "origin": "http://other"}, False),
        ("POST", {"sec-fetch-site": "cross-site", "origin": f"http://{HOST}"}, True),
        # otherwise Origin must be this app
        ("POST", {"origin": f"http://{HOST}"}, False),
        ("POST", {"origin": f"https://{HOST}"}, False),
        ("POST", {"origin": "http://MEALS.lan:8080"}, False),
        ("POST", {"origin": "http://meals.lan"}, True),  # another port is another app
        ("POST", {"origin": "https://evil.example"}, True),
        ("POST", {"origin": "null"}, True),  # sandboxed frames, data: URLs
        ("DELETE", {"origin": "https://evil.example"}, True),
        # neither header: curl, scripts, older browsers. Browsers attacking send one.
        ("POST", {}, False),
    ],
)
def test_is_cross_site(method, headers, blocked):
    assert is_cross_site(method, headers, HOST) is blocked


def make_client(tmp_path, **env):
    settings = get_settings(
        {"DATA_DIR": str(tmp_path), "APP_PASSWORD": "pw", "SESSION_SECRET": "s", **env}
    )
    return TestClient(create_app(settings), follow_redirects=False)


def test_cross_site_post_is_refused_with_login_off(tmp_path):
    # With no password there's no SameSite session cookie, so this check is all that's left.
    client = make_client(tmp_path, APP_PASSWORD="")
    resp = client.post("/week/clear", headers={"sec-fetch-site": "cross-site"})
    assert resp.status_code == 403
    resp = client.post("/week/clear?next=/week", headers={"sec-fetch-site": "same-origin"})
    assert resp.status_code == 303


def test_cross_site_form_post_is_refused(tmp_path):
    client = make_client(tmp_path)
    client.post("/login", data={"password": "pw"})
    resp = client.post("/week/clear", headers={"sec-fetch-site": "cross-site"})
    assert resp.status_code == 403
    assert "another website" in resp.text


def test_cross_site_api_post_gets_json(tmp_path):
    client = make_client(tmp_path)
    client.post("/login", data={"password": "pw"})
    resp = client.post(
        "/api/jobs", data={"source": "x"}, headers={"origin": "https://evil.example"}
    )
    assert resp.status_code == 403
    assert "another website" in resp.json()["detail"]


def test_cross_site_login_is_refused(tmp_path):
    # Stops another site logging the browser in (login CSRF) or burning rate-limit tries.
    client = make_client(tmp_path)
    resp = client.post("/login", data={"password": "pw"}, headers={"sec-fetch-site": "cross-site"})
    assert resp.status_code == 403
    assert "mp_session" not in resp.cookies


def test_same_origin_post_still_works(tmp_path):
    client = make_client(tmp_path)
    client.post("/login", data={"password": "pw"}, headers={"sec-fetch-site": "same-origin"})
    resp = client.post(
        "/week/clear?next=/week",
        headers={"sec-fetch-site": "same-origin", "origin": "http://testserver"},
    )
    assert resp.status_code == 303


def test_cross_site_get_still_works(tmp_path):
    client = make_client(tmp_path)
    client.post("/login", data={"password": "pw"})
    resp = client.get("/add?url=https%3A%2F%2Fx.com%2Fr", headers={"sec-fetch-site": "cross-site"})
    assert resp.status_code == 200
