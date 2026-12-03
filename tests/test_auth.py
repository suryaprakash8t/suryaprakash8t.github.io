import time

from backend import config
from backend.auth import auth
from conftest import PASSWORD


def test_health_is_public_and_leaks_nothing(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["password_configured"] is True
    assert PASSWORD not in r.text


def test_protected_routes_reject_anonymous(client):
    for method, path in [("get", "/api/models"), ("get", "/api/system"), ("get", "/api/jobs"),
                         ("get", "/api/editor/library"), ("post", "/api/media/sign")]:
        r = getattr(client, method)(path)
        assert r.status_code in (401, 422), path
        if r.status_code == 401:
            assert "Bearer" in r.headers.get("www-authenticate", "")


def test_wrong_password_rejected_and_generic(client):
    r = client.post("/api/auth/login", json={"password": "nope"})
    assert r.status_code == 401
    assert "token" not in r.text


def test_login_session_logout(client):
    r = client.post("/api/auth/login", json={"password": PASSWORD})
    assert r.status_code == 200 and r.json()["expires_in"] == config.SESSION_TTL_SECONDS
    h = {"Authorization": "Bearer " + r.json()["token"]}
    assert client.get("/api/auth/session", headers=h).status_code == 200
    assert client.get("/api/models", headers=h).status_code == 200
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.get("/api/auth/session", headers=h).status_code == 401


def test_forged_and_expired_tokens(client):
    assert client.get("/api/models", headers={"Authorization": "Bearer forged"}).status_code == 401
    token, _ = auth.login(PASSWORD, "t")
    for k in list(auth._sessions):
        auth._sessions[k] = time.time() - 1
    assert client.get("/api/models", headers={"Authorization": "Bearer " + token}).status_code == 401


def test_lockout_after_repeated_failures(client):
    for _ in range(config.MAX_FAILED_LOGINS):
        assert client.post("/api/auth/login", json={"password": "bad"}).status_code == 401
    r = client.post("/api/auth/login", json={"password": PASSWORD})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_server_without_password_refuses_everything(client, monkeypatch):
    monkeypatch.delenv("STUDIO_PASSWORD")
    assert client.post("/api/auth/login", json={"password": "anything"}).status_code == 503
    assert client.get("/api/models", headers={"Authorization": "Bearer x"}).status_code == 503
    assert client.get("/api/health").json()["password_configured"] is False


def test_short_password_is_not_accepted_as_configured(client, monkeypatch):
    monkeypatch.setenv("STUDIO_PASSWORD", "short")
    assert client.post("/api/auth/login", json={"password": "short"}).status_code == 503


def test_cors_preflight_and_origin_restriction(client):
    r = client.options("/api/auth/login", headers={"Origin": "https://x.github.io", "Access-Control-Request-Method": "POST",
                                                     "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.status_code == 200
    assert "authorization" in r.headers["access-control-allow-headers"].lower()
