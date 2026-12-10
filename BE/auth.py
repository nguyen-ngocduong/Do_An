"""Xác thực đa tài khoản theo vai trò, giữ phiên trong process BE duy nhất."""

import hashlib
import secrets
import threading
import time
from urllib.parse import urlsplit

from fastapi import HTTPException, Request


SESSION_COOKIE = "iot_session"
SESSION_SECONDS = 8 * 60 * 60
ROLES = ("admin", "analyst", "reviewer")
PASSWORD_ITERATIONS = 200_000


def hash_password(password: str, salt_hex: str | None = None) -> str:
    salt = salt_hex or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), PASSWORD_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt}${digest}"


def verify_password(password: str, encoded: str) -> bool:
    parts = encoded.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations).hex()
    return secrets.compare_digest(actual, parts[3])


DUMMY_PASSWORD_HASH = hash_password("nidr-dummy-password", "00" * 16)


def valid_credentials(username, password, settings):
    username_ok = secrets.compare_digest(username.encode(), settings.admin_username.encode())
    password_ok = secrets.compare_digest(password.encode(), settings.admin_password.encode())
    return username_ok and password_ok


def parse_trusted_origins(raw: str) -> tuple[str, ...]:
    """Đọc danh sách origin FE tin cậy (phân tách dấu phẩy) cho chế độ deploy tách FE/BE."""
    origins = []
    for item in (raw or "").split(","):
        text = item.strip().rstrip("/")
        if not text:
            continue
        if "*" in text:
            raise ValueError("TRUSTED_FRONTEND_ORIGINS không cho phép ký tự đại diện (*).")
        parsed = urlsplit(text)
        if parsed.scheme.lower() not in ["http", "https"] or not parsed.netloc:
            raise ValueError(f"Origin không hợp lệ trong TRUSTED_FRONTEND_ORIGINS: {text}")
        if parsed.path not in ["", "/"] or parsed.query or parsed.fragment:
            raise ValueError(f"TRUSTED_FRONTEND_ORIGINS chỉ nhận dạng scheme://host[:port]: {text}")
        normalized = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
        if normalized not in origins:
            origins.append(normalized)
    return tuple(origins)


def forwarded_proto(request: Request) -> str:
    header = request.headers.get("x-forwarded-proto", "")
    if not header:
        return ""
    return header.split(",", 1)[0].strip().lower()


def verify_browser_origin(request: Request, trusted_origins: tuple[str, ...] = ()):
    """Chặn thao tác ghi từ origin khác; client CLI không có Origin vẫn dùng được."""
    scheme = request.url.scheme
    if forwarded_proto(request) == "https":
        scheme = "https"
    host = request.headers.get("host", "")
    # Next rewrites đổi Host sang BE nhưng ghi đè X-Forwarded-Host bằng Host
    # của FE. Chỉ nhận header này từ proxy trên chính máy chủ.
    if request.client and request.client.host in ["127.0.0.1", "::1"]:
        host = request.headers.get("x-forwarded-host") or host
    expected = f"{scheme}://{host}"
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    if not origin and referer:
        parsed = urlsplit(referer)
        origin = f"{parsed.scheme}://{parsed.netloc}"
    if request.headers.get("sec-fetch-site") in ["cross-site", "same-site"]:
        raise HTTPException(403, "Chỉ nhận thao tác từ giao diện cùng địa chỉ server.")
    if origin and origin != expected and origin.lower() not in trusted_origins:
        raise HTTPException(403, "Địa chỉ gửi yêu cầu không khớp server.")


def secure_cookie(request: Request):
    return request.url.scheme == "https" or forwarded_proto(request) == "https"


class SessionStore:
    def __init__(self):
        self.sessions = {}
        self.failures = {}
        self.lock = threading.Lock()

    def create(self, username, role="admin"):
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode()).hexdigest()
        expires_at = time.time() + SESSION_SECONDS
        with self.lock:
            self.sessions = {
                key: value for key, value in self.sessions.items()
                if value["expires_at"] > time.time()
            }
            # Giới hạn bộ nhớ cho ứng dụng một nhóm người dùng.
            if len(self.sessions) >= 128:
                oldest = list(self.sessions)[0]
                del self.sessions[oldest]
            self.sessions[digest] = {"username": username, "role": role, "expires_at": expires_at}
        return token, expires_at

    def read(self, token):
        if not token or len(token) > 256:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.lock:
            session = self.sessions.get(digest)
            if session and session["expires_at"] <= time.time():
                del self.sessions[digest]
                return None
            return session

    def revoke(self, token):
        if token:
            digest = hashlib.sha256(token.encode()).hexdigest()
            with self.lock:
                self.sessions.pop(digest, None)

    def revoke_user(self, username):
        target = username.lower()
        with self.lock:
            self.sessions = {
                key: value for key, value in self.sessions.items()
                if value["username"].lower() != target
            }

    def authenticate_attempt(self, client_ip, username, password, authenticate_fn):
        with self.lock:
            now = time.time()
            self.failures = {
                key: value for key, value in self.failures.items()
                if value["until"] > now
            }
            failure = self.failures.get(client_ip)
            if failure and failure["count"] >= 10:
                raise HTTPException(
                    429, "Đã nhập sai quá nhiều lần. Vui lòng thử lại sau một phút.",
                    headers={"Retry-After": "60"},
                )
        user = authenticate_fn(username, password)
        with self.lock:
            if user is not None:
                self.failures.pop(client_ip, None)
                return user
            if client_ip not in self.failures or self.failures[client_ip]["until"] <= time.time():
                if len(self.failures) >= 512:
                    oldest = list(self.failures)[0]
                    del self.failures[oldest]
                self.failures[client_ip] = {"count": 0, "until": time.time() + 60}
            self.failures[client_ip]["count"] += 1
            return None

    def login_attempt(self, client_ip, username, password, settings):
        user = self.authenticate_attempt(
            client_ip, username, password,
            lambda name, secret: {"username": name, "role": "admin"} if valid_credentials(name, secret, settings) else None,
        )
        return user is not None
