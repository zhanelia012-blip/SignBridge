import base64
import hashlib
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import requests
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from google.auth import crypt, jwt

from qt_fixture import dispose_window
from signbridge import google_oauth as oauth
from signbridge.app import SignBridgeWindow


class GoogleProtocolTest(unittest.TestCase):
    def test_install_only_accepts_desktop_client(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dest = Path(tmp)/"download.json", Path(tmp)/"settings"/"google-desktop.json"
            client = {"client_id":"unit.apps.googleusercontent.com", "client_secret":"local-fixture"}
            with patch.object(oauth, "config_path", return_value=dest):
                src.write_text(json.dumps({"web":client}))
                with self.assertRaises(oauth.LoginError):
                    oauth.install_client(src)
                self.assertFalse(dest.exists())
                src.write_text(json.dumps({"installed":client}))
                oauth.install_client(src)
                self.assertEqual(oauth.read_client(), tuple(client.values()))

    def test_loopback_login_uses_nonce_pkce_and_account_picker(self):
        seen = {}
        def browser(url):
            q = parse_qs(urlsplit(url).query)
            seen.update({k:v[0] for k,v in q.items()})
            def callback():
                requests.get(seen["redirect_uri"], params={"state":seen["state"], "code":"sample"}, timeout=5)
            Thread(target=callback, daemon=True).start()
            return True
        reply = Mock(status_code=200)
        reply.json.return_value = {"id_token":"verified-by-next-step"}
        with patch.object(oauth.requests, "post", return_value=reply) as token, \
                patch.object(oauth, "verified_identity", return_value=("stable-id","person@example.com")) as verify:
            self.assertEqual(oauth.sign_in("app","secret",Event(),open_browser=browser,wait_seconds=4)[0], "stable-id")
            data = token.call_args.kwargs["data"]
            challenge = base64.urlsafe_b64encode(hashlib.sha256(data["code_verifier"].encode()).digest()).decode().rstrip("=")
            self.assertEqual(challenge, seen["code_challenge"])
            self.assertEqual(seen["prompt"], "select_account")
            self.assertEqual(seen["scope"], "openid email")
            self.assertEqual(data["redirect_uri"], seen["redirect_uri"])
            verify.assert_called_once_with("verified-by-next-step", "app", seen["nonce"])

    def test_denied_consent_does_not_exchange_code(self):
        def browser(url):
            q = parse_qs(urlsplit(url).query)
            target = q["redirect_uri"][0]+"?"+urlencode({"state":q["state"][0], "error":"access_denied"})
            Thread(target=lambda: requests.get(target,timeout=4), daemon=True).start()
            return True
        with patch.object(oauth.requests,'post') as token, self.assertRaises(oauth.LoginError):
            try:
                oauth.sign_in("app","secret",Event(),open_browser=browser,wait_seconds=3)
            finally:
                token.assert_not_called()

    def test_signed_identity_must_match_app_request_and_verified_email(self):
        key=rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now=datetime.now(timezone.utc)
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"Local test key")])
        cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
              .serial_number(1).not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=1))
              .sign(key,hashes.SHA256()))
        signer=crypt.RSASigner.from_string(key.private_bytes(serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,serialization.NoEncryption()),key_id="fixture")
        keys=json.dumps({"fixture":cert.public_bytes(serialization.Encoding.PEM).decode()}).encode()
        transport=Mock(return_value=SimpleNamespace(status=200,data=keys))
        claims=dict(sub="subject",email="test@example.com",email_verified=True,nonce="once",aud="app",
                    iss="https://accounts.google.com",iat=int(time.time()),exp=int(time.time())+300)
        with patch.object(oauth,"Request",return_value=transport):
            def verify(**overrides):
                encoded=jwt.encode(signer,{**claims,**overrides}).decode()
                return oauth.verified_identity(encoded,"app","once")
            self.assertEqual(verify(),("subject","test@example.com"))
            for override in [dict(aud="other"),dict(nonce="other"),dict(email_verified=False),dict(exp=int(time.time())-30)]:
                with self.subTest(override=override), self.assertRaises(ValueError):
                    verify(**override)


class GoogleScreenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt=QApplication.instance() or QApplication([])

    def test_missing_config_then_signup_return_login_and_cancellation(self):
        with tempfile.TemporaryDirectory() as tmp:
            window=SignBridgeWindow(Path(tmp))
            try:
                window.show()
                self.qt.processEvents()
                auth=window.routes["auth"]
                self.assertFalse(any("SMS" in b.text() or "Телефон" in b.text() for b in auth.findChildren(QPushButton)))
                with patch.object(oauth, "config_path", return_value=Path(tmp)/"absent.json"):
                    auth.password_page.google.click()
                    self.assertTrue(auth.google_page.install.isVisible())
                    self.assertFalse(auth.google_page.start_button.isEnabled())
                    self.assertFalse(window.signed_in)
                    auth.google_page.back.click()
                with patch.object(oauth,"read_client",return_value=("client","secret")), \
                        patch.object(oauth,"sign_in",return_value=("same-subject","member@example.com")):
                    auth.password_page.switch.click()
                    for _ in range(2):
                        auth.password_page.google.click()
                        deadline=time.monotonic()+3
                        while not window.signed_in and time.monotonic()<deadline: QTest.qWait(25)
                        self.assertTrue(window.signed_in)
                        self.assertIn("member@example.com",window.routes["welcome"].session_label.text())
                        window.end_session()
                    count=window.accounts.connection.execute("SELECT count(*) FROM google_profiles").fetchone()[0]
                    self.assertEqual(count,1)
                release=Event()
                def delayed(*_):
                    release.wait(2)
                    return "late-subject","late@example.com"
                with patch.object(oauth,"read_client",return_value=("client","secret")), patch.object(oauth,"sign_in",side_effect=delayed):
                    auth.password_page.google.click()
                    auth.google_page.back.click()
                    release.set()
                    QTest.qWait(180)
                    self.assertFalse(window.signed_in)
                    self.assertEqual(window.accounts.connection.execute("SELECT count(*) FROM google_profiles").fetchone()[0],1)
            finally:
                dispose_window(window)
