"""Google OpenID Connect for a desktop app. Tokens are used once, in memory only."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

import requests
from google.auth.transport.requests import Request
from google.oauth2 import id_token

CLIENTS_URL = "https://console.cloud.google.com/auth/clients"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"


class LoginError(ValueError):
    pass


def config_path():
    from PySide6.QtCore import QStandardPaths
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)) / "SignBridge" / "google-desktop.json"


def read_client(path=None):
    try:
        path = Path(path) if path else config_path()
        if path.stat().st_size > 65536:
            raise ValueError()
        config = json.loads(path.read_text(encoding="utf-8-sig"))["installed"]
        client, secret = config["client_id"], config["client_secret"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.apps\.googleusercontent\.com", client) or not isinstance(secret, str) or not secret.strip():
            raise ValueError()
        return client, secret
    except (OSError, ValueError, KeyError, TypeError):
        raise LoginError("Google Cloud-тан жүктелген Desktop app OAuth клиентінің JSON файлын таңдаңыз.") from None


def install_client(path):
    client, secret = read_client(path)
    dest = config_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=dest.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        json.dump({"installed": {"client_id": client, "client_secret": secret}}, tmp)
    try:
        os.replace(temp, dest)
    finally:
        temp.unlink(missing_ok=True)


def verified_identity(token, client, nonce):
    claims = id_token.verify_oauth2_token(token, Request(), audience=client)
    if (not isinstance(claims.get("nonce"), str)
            or not hmac.compare_digest(claims["nonce"].encode(), nonce.encode())
            or claims.get("azp", client) != client or claims.get("email_verified") is not True):
        raise LoginError("Google аккаунтының растауы сәйкес келмеді. Қайта кіріңіз.")
    sub, email = claims.get("sub"), claims.get("email")
    if not isinstance(sub, str) or not sub.isascii() or not 1 <= len(sub) <= 255 or not sub.isprintable():
        raise LoginError("Google аккаунтының идентификаторы табылмады.")
    if not isinstance(email, str) or len(email) > 254 or not re.fullmatch(r"[^\s<>@]+@[^\s<>@]+", email):
        raise LoginError("Google растаған пошта мекенжайы табылмады.")
    return sub, email


def sign_in(client, secret, cancelled, *, open_browser=webbrowser.open, wait_seconds=180):
    state, nonce, verifier = (secrets.token_urlsafe(48) for _ in range(3))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass  # The callback URL contains a short-lived authorization code.

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            valid = (self.headers.get("Host") == host and url.path == "/callback"
                     and query.get("state") == [state])
            if valid and "error" in query:
                result["denied"] = True
            elif valid and len(query.get("code", [])) == 1:
                result["code"] = query["code"][0]
            else:
                self.send_error(400)
                return
            body = "SignBridge терезесіне оралыңыз. Бұл бетті жабуға болады.".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    class Loopback(HTTPServer):
        def get_request(self):
            conn, addr = super().get_request()
            conn.settimeout(1)
            return conn, addr

        def handle_error(self, *args):
            pass

    with Loopback(("127.0.0.1", 0), Handler) as server:
        server.timeout = .25
        host = f"127.0.0.1:{server.server_port}"
        redirect = f"http://{host}/callback"
        url = AUTH_URL + "?" + urlencode(dict(client_id=client, redirect_uri=redirect, response_type="code",
                    scope="openid email", state=state, nonce=nonce, prompt="select_account",
                    code_challenge=challenge, code_challenge_method="S256"))
        if cancelled.is_set() or not open_browser(url):
            raise LoginError("Браузер ашылмады немесе кіру тоқтатылды.")
        deadline = time.monotonic() + wait_seconds
        while not result and not cancelled.is_set() and time.monotonic() < deadline:
            server.handle_request()
    if cancelled.is_set() or "denied" in result:
        raise LoginError("Google арқылы кіру тоқтатылды.")
    if not result.get("code"):
        raise LoginError("Күту уақыты аяқталды. Қайта кіріңіз.")
    response = requests.post(TOKEN_URL, data=dict(client_id=client, client_secret=secret,
            redirect_uri=redirect, grant_type="authorization_code", code=result["code"],
            code_verifier=verifier), timeout=15, allow_redirects=False)
    if response.status_code != 200:
        raise LoginError("Google растау кодын қабылдамады. Клиент баптауын тексеріп, қайта кіріңіз.")
    token = response.json().get("id_token")
    if not token or cancelled.is_set():
        raise LoginError("Google кіруді растамады.")
    return verified_identity(token, client, nonce)
