"""Đăng nhập bằng cookie dùng cùng tài khoản với Swagger/CLI."""

from BE.auth import SESSION_COOKIE, SESSION_SECONDS, SessionStore, parse_trusted_origins, verify_browser_origin
from BE.config import Settings
from BE.main import create_app
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request
import pytest


def sign_in(client, remember=False):
    client.auth = None
    return client.post("/api/auth/login", json={"username": "tester", "password": "test-password", "remember": remember})


def test_cookie_login_read_and_logout(client):
    response = sign_in(client, remember=True)
    assert response.status_code == 200
    assert response.json()["username"] == "tester"
    assert "password" not in response.text
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert f"Max-Age={SESSION_SECONDS}" in cookie and "Path=/" in cookie
    token = client.cookies.get(SESSION_COOKIE)
    assert token and "test-password" not in token
    assert client.get("/api/auth/session").json()["username"] == "tester"
    assert client.get("/api/schema").status_code == 200
    assert client.get("/docs").status_code == 200
    assert client.get("/api/model").json()["model_load_count"] == 1
    assert client.post("/api/auth/logout").status_code == 200
    assert client.cookies.get(SESSION_COOKIE) is None
    assert client.get("/api/auth/session").status_code == 401
    # Token bị thu hồi ở BE, không chỉ xóa trong trình duyệt.
    assert client.get("/api/schema", headers={"Cookie": f"{SESSION_COOKIE}={token}"}).status_code == 401


def test_relogin_rotates_cookie_and_invalid_basic_is_not_masked(client):
    assert sign_in(client).status_code == 200
    old = client.cookies.get(SESSION_COOKIE)
    assert sign_in(client).status_code == 200
    assert client.cookies.get(SESSION_COOKIE) != old
    assert client.get("/api/schema", headers={"Cookie": f"{SESSION_COOKIE}={old}"}).status_code == 401
    assert client.get("/api/schema", auth=("tester", "wrong")).status_code == 401


def test_remember_controls_browser_cookie_persistence(client):
    response = sign_in(client)
    cookie = response.headers["set-cookie"].lower()
    assert "max-age" not in cookie and "expires=" not in cookie
    session_expiry = response.json()["expires_at"]
    assert client.get("/api/auth/session").json()["expires_at"] == session_expiry
    remembered = sign_in(client, remember=True)
    assert f"Max-Age={SESSION_SECONDS}" in remembered.headers["set-cookie"]
    assert remembered.json()["expires_at"] - session_expiry < 10
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/session").status_code == 401


def test_wrong_login_has_no_browser_challenge_or_credential_echo(client):
    client.auth = None
    response = client.post("/api/auth/login", json={"username": "tester", "password": "wrong-private-value"})
    assert response.status_code == 401
    assert "www-authenticate" not in response.headers
    assert "set-cookie" not in response.headers and "wrong-private-value" not in response.text
    invalid = client.post("/api/auth/login", json={"username": "tester", "password": "private" * 1000})
    assert invalid.status_code == 422 and "privateprivate" not in invalid.text
    assert "www-authenticate" not in client.get("/api/schema").headers
    assert client.get("/docs").headers["www-authenticate"] == "Basic"


def test_cookie_security_and_same_origin_mutations(client):
    client.auth = None
    response = client.post(
        "/api/auth/login", json={"username": "tester", "password": "test-password"},
        headers={"X-Forwarded-Proto": "https", "Origin": "https://testserver"},
    )
    assert response.status_code == 200 and "Secure" in response.headers["set-cookie"]
    client.cookies.clear()
    assert sign_in(client).status_code == 200
    token = client.cookies.get(SESSION_COOKIE)
    assert client.post("/api/auth/logout", headers={"Origin": "https://external.invalid"}).status_code == 403
    assert client.get("/api/auth/session").status_code == 200
    assert client.patch("/api/alerts/1", json={"note": "test"}, headers={"Origin": "https://external.invalid"}).status_code == 403
    assert client.patch("/api/alerts/1", auth=("tester", "test-password"), json={"note": "test"}, headers={"Origin": "https://external.invalid"}).status_code == 403
    assert client.post("/api/auth/logout", headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
    assert client.post("/api/auth/logout", headers={"Origin": "http://testserver"}).status_code == 200
    assert not client.app.state.sessions.read(token)
    assert client.post("/api/auth/login", json={"username": "tester", "password": "test-password"}, headers={"Origin": "null"}).status_code == 403


def test_session_expires_and_restart_store_has_no_old_sessions():
    store = SessionStore()
    token, _ = store.create("tester")
    assert store.read(token)["username"] == "tester"
    assert SessionStore().read(token) is None
    for item in store.sessions.values():
        item["expires_at"] = 0
    assert store.read(token) is None
    assert store.read("modified-token") is None


def test_repeated_wrong_logins_are_throttled(client):
    client.auth = None
    for _ in range(10):
        assert client.post("/api/auth/login", json={"username": "tester", "password": "wrong"}).status_code == 401
    response = client.post("/api/auth/login", json={"username": "tester", "password": "test-password"})
    assert response.status_code == 429 and response.headers["retry-after"] == "60"
    for item in client.app.state.sessions.failures.values():
        item["until"] = 0
    assert sign_in(client).status_code == 200


def origin_request(client_ip, origin, forwarded_host=None, referer=None):
    headers = [(b"host", b"127.0.0.1:8000")]
    if origin:
        headers.append((b"origin", origin.encode()))
    if forwarded_host:
        headers.append((b"x-forwarded-host", forwarded_host.encode()))
    if referer:
        headers.append((b"referer", referer.encode()))
    return Request({
        "type": "http", "method": "POST", "scheme": "http", "path": "/api/auth/login",
        "server": ("127.0.0.1", 8000), "client": (client_ip, 50000), "headers": headers,
    })


def test_next_forwarded_host_is_used_only_for_loopback_proxy():
    for client_ip in ["127.0.0.1", "::1"]:
        verify_browser_origin(origin_request(client_ip, "http://localhost:3000", "localhost:3000"))
        verify_browser_origin(origin_request(client_ip, None, "localhost:3000", "http://localhost:3000/login"))
    with pytest.raises(HTTPException) as error:
        verify_browser_origin(origin_request("203.0.113.10", "http://external.invalid", "external.invalid"))
    assert error.value.status_code == 403


def test_forwarded_host_does_not_accept_different_origin():
    for origin in ["https://external.invalid", "http://localhost:3000.external.invalid", "null"]:
        with pytest.raises(HTTPException) as error:
            verify_browser_origin(origin_request("127.0.0.1", origin, "localhost:3000"))
        assert error.value.status_code == 403


def test_user_management_password_hashing_and_lockout_protection(client, settings):
    import sqlite3

    users = client.get("/api/users").json()
    assert users["total"] == 1
    assert users["items"][0]["username"] == "tester"
    assert users["items"][0]["role"] == "admin"
    assert users["items"][0]["is_bootstrap"] is True

    created = client.post("/api/users", json={
        "username": "analyst_01", "password": "analyst-secret-password", "role": "analyst",
    })
    assert created.status_code == 201, created.text
    assert "analyst-secret-password" not in created.text
    assert created.json()["role"] == "analyst" and created.json()["disabled"] is False

    # Trùng tên không phân biệt hoa thường bị từ chối.
    assert client.post("/api/users", json={
        "username": "Analyst_01", "password": "another-password-123", "role": "reviewer",
    }).status_code == 409

    # Mật khẩu gốc không lưu dạng văn bản thuần trong SQLite.
    with sqlite3.connect(settings.runtime_dir / "app.sqlite3") as connection:
        stored_hash = connection.execute(
            "SELECT password_hash FROM users WHERE username='analyst_01'"
        ).fetchone()[0]
    assert stored_hash.startswith("pbkdf2_sha256$")
    assert "analyst-secret-password" not in stored_hash

    # Bảo vệ tài khoản quản trị gốc và tài khoản đang đăng nhập khỏi tự khóa/hạ quyền/xóa.
    assert client.patch("/api/users/tester", json={"role": "analyst"}).status_code == 409
    assert client.patch("/api/users/tester", json={"disabled": True}).status_code == 409
    assert client.patch("/api/users/tester", json={"password": "new-password-123"}).status_code == 409
    assert client.delete("/api/users/tester").status_code == 409
    assert client.patch("/api/users/analyst_01", json={}).status_code == 422

    # Tạo admin thứ hai: không thể tự xóa chính mình khi đang đăng nhập bằng tài khoản đó.
    assert client.post("/api/users", json={
        "username": "admin_02", "password": "second-admin-password", "role": "admin",
    }).status_code == 201
    assert client.delete("/api/users/admin_02", auth=("admin_02", "second-admin-password")).status_code == 409
    assert client.patch("/api/users/admin_02", json={"disabled": True}, auth=("admin_02", "second-admin-password")).status_code == 409
    assert client.delete("/api/users/admin_02").status_code == 200


def test_rbac_permissions_audit_actors_and_session_revocation(client, settings):
    import pandas as pd
    from conftest import wait_run

    assert client.post("/api/users", json={
        "username": "analyst_01", "password": "analyst-password-123", "role": "analyst",
    }).status_code == 201
    assert client.post("/api/users", json={
        "username": "reviewer_01", "password": "reviewer-password-123", "role": "reviewer",
    }).status_code == 201

    sample_csv = pd.read_csv(settings.shap_dir / "selected_input.csv").head(3).to_csv(index=False).encode()

    # Reviewer không được tải CSV tạo lần chạy mới, không quản lý tài khoản và không mở Swagger.
    assert client.post(
        "/api/runs", auth=("reviewer_01", "reviewer-password-123"),
        files={"file": ("samples.csv", sample_csv, "text/csv")}, data={"mode": "batch", "interval_seconds": 0.05},
    ).status_code == 403
    assert client.get("/api/users", auth=("reviewer_01", "reviewer-password-123")).status_code == 403
    assert client.get("/docs", auth=("reviewer_01", "reviewer-password-123")).status_code == 403
    assert client.get("/openapi.json", auth=("reviewer_01", "reviewer-password-123")).status_code == 403

    # Analyst được tải CSV, xem kết quả và xử lý cảnh báo; actor lưu đúng tên tài khoản cá nhân.
    created_run = client.post(
        "/api/runs", auth=("analyst_01", "analyst-password-123"),
        files={"file": ("samples.csv", sample_csv, "text/csv")}, data={"mode": "batch", "interval_seconds": 0.05},
    )
    assert created_run.status_code == 202, created_run.text
    run_id = created_run.json()["id"]
    wait_run(client, run_id)

    alerts = client.get(f"/api/alerts?run_id={run_id}", auth=("analyst_01", "analyst-password-123")).json()
    assert alerts["total"] >= 1
    alert_id = alerts["items"][0]["id"]

    # Reviewer được xem cảnh báo nhưng không được thay đổi trạng thái cảnh báo.
    assert client.get(f"/api/alerts/{alert_id}", auth=("reviewer_01", "reviewer-password-123")).status_code == 200
    assert client.patch(
        f"/api/alerts/{alert_id}", auth=("reviewer_01", "reviewer-password-123"),
        json={"status": "acknowledged", "note": "Reviewer thử đổi trạng thái."},
    ).status_code == 403

    acked = client.patch(
        f"/api/alerts/{alert_id}", auth=("analyst_01", "analyst-password-123"),
        json={"status": "acknowledged", "note": "Analyst đã tiếp nhận kiểm tra."},
    )
    assert acked.status_code == 200
    assert acked.json()["history"][-1]["actor"] == "analyst_01"

    # Analyst không được ghi phiếu Human review và không được xóa lịch sử chạy.
    review_url = f"/api/runs/{run_id}/human-reviews/0"
    signature = client.get(review_url, auth=("analyst_01", "analyst-password-123")).json()["context"]["evidence_signature"]
    review_body = {
        "reviewer_name": "Hà Minh Hải",
        "prediction_assessment": "agree",
        "explanation_clarity": 4,
        "evidence_faithfulness": 5,
        "actionability": 4,
        "notes": "Bằng chứng nhất quán.",
        "evidence_signature": signature,
    }
    assert client.put(review_url, auth=("analyst_01", "analyst-password-123"), json=review_body).status_code == 403
    assert client.delete(f"/api/runs/{run_id}", auth=("analyst_01", "analyst-password-123")).status_code == 403
    assert client.get("/api/users", auth=("analyst_01", "analyst-password-123")).status_code == 403

    # Reviewer lưu phiếu Human review thành công, ghi nhận đúng username và vai trò.
    saved_review = client.put(review_url, auth=("reviewer_01", "reviewer-password-123"), json=review_body)
    assert saved_review.status_code == 200, saved_review.text
    assert saved_review.json()["review"]["reviewer_username"] == "reviewer_01"
    assert saved_review.json()["review"]["reviewer_role"] == "reviewer"
    assert client.delete(f"/api/runs/{run_id}", auth=("reviewer_01", "reviewer-password-123")).status_code == 403

    # Đăng nhập cookie của reviewer: khóa tài khoản sẽ thu hồi phiên ngay lập tức.
    client.auth = None
    login_res = client.post("/api/auth/login", json={"username": "reviewer_01", "password": "reviewer-password-123"})
    assert login_res.status_code == 200 and login_res.json()["role"] == "reviewer"
    reviewer_cookie = client.cookies.get(SESSION_COOKIE)
    assert client.get("/api/auth/session").json()["role"] == "reviewer"

    assert client.patch(
        "/api/users/reviewer_01", auth=("tester", "test-password"), json={"disabled": True},
    ).status_code == 200
    assert client.get("/api/auth/session", headers={"Cookie": f"{SESSION_COOKIE}={reviewer_cookie}"}).status_code == 401
    assert client.get("/api/runs", auth=("reviewer_01", "reviewer-password-123")).status_code == 401

    # Admin xóa lần chạy hoàn tất bình thường.
    assert client.delete(f"/api/runs/{run_id}", auth=("tester", "test-password")).status_code == 200


def test_parse_trusted_origins_validation():
    parsed = parse_trusted_origins(" HTTPS://NIDR.Vercel.App/ , https://nidr.onrender.com, https://nidr.vercel.app ")
    assert parsed == ("https://nidr.vercel.app", "https://nidr.onrender.com")
    assert parse_trusted_origins(" , ") == ()
    for invalid in ["*", "https://*.vercel.app", "ftp://nidr.example", "nidr.vercel.app", "https://nidr.vercel.app/login", "https://nidr.vercel.app?a=1"]:
        with pytest.raises(ValueError):
            parse_trusted_origins(invalid)


def test_trusted_frontend_origin_allows_remote_proxy_and_blocks_others():
    trusted = ("https://nidr-demo.vercel.app",)
    headers = [
        (b"host", b"abc.trycloudflare.com"),
        (b"x-forwarded-proto", b"https, http"),
        (b"origin", b"https://nidr-demo.vercel.app"),
        (b"sec-fetch-site", b"same-origin"),
    ]
    proxied = Request({
        "type": "http", "method": "POST", "scheme": "http", "path": "/api/auth/login",
        "server": ("172.18.0.2", 8000), "client": ("172.18.0.3", 54321), "headers": headers,
    })
    verify_browser_origin(proxied, trusted)

    # Không có whitelist thì bị chặn 403.
    with pytest.raises(HTTPException) as rejected:
        verify_browser_origin(proxied, ())
    assert rejected.value.status_code == 403

    # Origin lạ hoặc cross-site vẫn bị chặn kể cả khi bật whitelist.
    for bad_headers in [
        [(b"host", b"abc.trycloudflare.com"), (b"origin", b"https://evil.example"), (b"sec-fetch-site", b"same-origin")],
        [(b"host", b"abc.trycloudflare.com"), (b"origin", b"null"), (b"sec-fetch-site", b"same-origin")],
        [(b"host", b"abc.trycloudflare.com"), (b"origin", b"https://nidr-demo.vercel.app"), (b"sec-fetch-site", b"cross-site")],
    ]:
        bad_request = Request({
            "type": "http", "method": "POST", "scheme": "http", "path": "/api/auth/login",
            "server": ("172.18.0.2", 8000), "client": ("172.18.0.3", 54321), "headers": bad_headers,
        })
        with pytest.raises(HTTPException) as error:
            verify_browser_origin(bad_request, trusted)
        assert error.value.status_code == 403


def test_split_frontend_login_session_and_logout_with_trusted_origin(tmp_path, model_runtime):
    split_settings = Settings(
        runtime_dir=tmp_path / "split_runtime",
        admin_username="tester",
        admin_password="test-password",
        gemini_pause_seconds=0,
        trusted_frontend_origins=("https://nidr-demo.vercel.app",),
    )
    proxy_headers = {
        "Host": "abc.trycloudflare.com",
        "X-Forwarded-Proto": "https, http",
        "Origin": "https://nidr-demo.vercel.app",
        "Sec-Fetch-Site": "same-origin",
    }
    with TestClient(create_app(split_settings, model_runtime), base_url="https://abc.trycloudflare.com") as http:
        login = http.post(
            "/api/auth/login",
            json={"username": "tester", "password": "test-password", "remember": True},
            headers=proxy_headers,
        )
        assert login.status_code == 200, login.text
        cookie = login.headers["set-cookie"]
        assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
        assert http.get("/api/auth/session").json()["username"] == "tester"
        assert http.post(
            "/api/auth/logout",
            headers={**proxy_headers, "Origin": "https://other.vercel.app"},
        ).status_code == 403
        assert http.post("/api/auth/logout", headers=proxy_headers).status_code == 200
        assert http.get("/api/auth/session").status_code == 401
