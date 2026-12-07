"""Local terminal profiles for PIN, password and verified Google identities."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
import unicodedata
from pathlib import Path


def clean_name(value: str) -> str:
    name = " ".join(unicodedata.normalize("NFC", value).split())
    if not name or len(name) > 80 or not any(c.isalpha() for c in name) or not name.isprintable():
        raise ValueError("Атыңызды немесе лақап атыңызды 1–80 таңбамен енгізіңіз.")
    return name


def _key(name: str) -> str:
    return unicodedata.normalize("NFKC", clean_name(name)).casefold()


def _hash(secret: str, salt: bytes) -> bytes:
    return hashlib.scrypt(secret.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)


def _check_pin_format(pin: str):
    if len(pin) != 6 or not pin.isascii() or not pin.isdigit():
        raise ValueError("PIN-код алты цифрдан тұруы керек.")


class AccountStore:
    @classmethod
    def for_application(cls, legacy: Path, *, storage_dir: Path | None = None):
        """Keep accounts across extracted app copies; import legacy verifiers without changing them."""
        if storage_dir is None:
            from PySide6.QtCore import QStandardPaths
            location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
            storage_dir = Path(location) / "SignBridge" if location else legacy.parent
        path = storage_dir / "accounts.sqlite3"
        if path.resolve() == legacy.resolve():
            return cls(legacy)
        try:
            store = cls(path)
        except (OSError, sqlite3.Error):
            return cls(legacy)
        if not legacy.is_file():
            return store
        try:
            source = sqlite3.connect(legacy.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                if source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_accounts'").fetchone():
                    columns = "name_key, display_name, salt, pin_hash, failures, retry_after"
                    if any(col[1] == "credential_kind" for col in source.execute("PRAGMA table_info(local_accounts)")):
                        columns += ", credential_kind"
                    rows = source.execute(f"SELECT {columns} FROM local_accounts")
                    placeholders = ",".join("?" for _ in rows.description)
                    with store.connection:
                        store.connection.executemany(
                            f"INSERT OR IGNORE INTO local_accounts ({columns}) VALUES ({placeholders})", rows
                        )
            finally:
                source.close()
        except sqlite3.Error:
            store.import_notice = "Алдыңғы көшірмедегі профильдерді көшіру аяқталмады. Осы компьютерге сақталған профильдермен кіре аласыз."
        return store

    def __init__(self, path: str | Path):
        self.import_notice = ""
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        from .email_codes import EmailCodes
        self.email_codes = EmailCodes(self.connection)
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS local_accounts ("
            "name_key TEXT PRIMARY KEY, display_name TEXT NOT NULL, "
            "salt BLOB NOT NULL, pin_hash BLOB NOT NULL, "
            "failures INTEGER NOT NULL DEFAULT 0, retry_after INTEGER NOT NULL DEFAULT 0)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS google_profiles ("
            "profile_id INTEGER PRIMARY KEY, subject TEXT NOT NULL UNIQUE, email TEXT NOT NULL)"
        )

        with self.connection:
            if not any(col[1] == "credential_kind" for col in self.connection.execute("PRAGMA table_info(local_accounts)")):
                self.connection.execute(
                    "ALTER TABLE local_accounts ADD COLUMN credential_kind TEXT NOT NULL DEFAULT 'pin' "
                    "CHECK (credential_kind IN ('pin','password'))"
                )

    def google_profile(self, subject: str, email: str) -> str:
        """Call only after verification. Never merge identities by display name or email."""
        if not subject or not email:
            raise ValueError("Google аккаунты расталмады.")
        with self.connection:
            self.connection.execute(
                "INSERT INTO google_profiles(subject,email) VALUES (?,?) "
                "ON CONFLICT(subject) DO UPDATE SET email=excluded.email",
                (subject, email),
            )
            profile_id, = self.connection.execute(
                "SELECT profile_id FROM google_profiles WHERE subject = ?", (subject,)
            ).fetchone()
        return f"Google · {email} · №{profile_id}"

    def exists(self, name: str) -> bool:
        return self.connection.execute(
            "SELECT 1 FROM local_accounts WHERE name_key = ?", (_key(name),)
        ).fetchone() is not None

    def has_accounts(self) -> bool:
        return self.connection.execute("SELECT 1 FROM local_accounts LIMIT 1").fetchone() is not None

    def register(self, name: str, pin: str) -> str:
        _check_pin_format(pin)
        return self._register(name, pin, "pin")

    def register_password(self, name: str, password: str) -> str:
        if not (8 <= len(password) <= 128) or not password.strip():
            raise ValueError("Құпиясөз 8–128 таңбадан тұруы керек.")
        return self._register(name, password, "password")

    def prepare_registration(self, name, secret, kind):
        display=clean_name(name)
        if self.exists(display):
            raise ValueError("Бұл атау тіркелген. Басқа логин таңдаңыз.")
        if kind=="pin":
            _check_pin_format(secret)
        elif kind!="password" or not 8<=len(secret)<=128 or not secret.strip():
            raise ValueError("Құпиясөз 8–128 таңбадан тұруы керек.")
        salt=secrets.token_bytes(16)
        return _key(display),display,salt,_hash(secret,salt),kind

    def _register(self, name: str, secret: str, kind: str) -> str:
        display = clean_name(name)
        salt = secrets.token_bytes(16)
        try:
            with self.connection:
                self.connection.execute(
                    "INSERT INTO local_accounts(name_key, display_name, salt, pin_hash, credential_kind) VALUES (?, ?, ?, ?, ?)",
                    (_key(display), display, salt, _hash(secret, salt), kind),
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("Бұл атау тіркелген. Бар профильге кіріңіз немесе басқа атау таңдаңыз.") from error
        return display

    def sign_in(self, name: str, pin: str) -> str:
        _check_pin_format(pin)
        return self._sign_in(name, pin, "pin")

    def sign_in_password(self, name: str, password: str) -> str:
        if not (1 <= len(password) <= 128):
            raise ValueError("Логин немесе құпиясөз қате.")
        return self._sign_in(name, password, "password")

    def _sign_in(self, name: str, secret: str, kind: str) -> str:
        key = _key(name)
        now = int(time.time())
        with self.connection:
            self.connection.execute("BEGIN IMMEDIATE")
            row = self.connection.execute(
                "SELECT display_name, salt, pin_hash, failures, retry_after FROM local_accounts WHERE name_key = ? AND credential_kind = ?",
                (key, kind),
            ).fetchone()
            if row is None:
                if kind == "password":
                    raise ValueError("Логин немесе құпиясөз қате.")
                raise ValueError("Бұл профиль табылмады. Атауды тексеріңіз.")
            display, salt, expected, failures, retry_after = row
            if retry_after > now:
                raise ValueError(f"Қайта кіру үшін {retry_after - now} секунд күтіңіз.")
            valid = hmac.compare_digest(_hash(secret, salt), expected)
            failures = 0 if valid else failures + 1
            cooldown = failures >= 5
            self.connection.execute(
                "UPDATE local_accounts SET failures = ?, retry_after = ? WHERE name_key = ?",
                (0 if cooldown else failures, now + 30 if cooldown else 0, key),
            )
        if not valid:
            if kind == "password":
                raise ValueError("30 секундтан кейін қайталаңыз." if cooldown else "Логин немесе құпиясөз қате.")
            if cooldown:
                raise ValueError("PIN-код бес рет қате енгізілді. 30 секундтан кейін қайталаңыз.")
            raise ValueError("PIN-код қате. Цифрларды тексеріңіз.")
        return display

    def close(self):
        self.connection.close()
