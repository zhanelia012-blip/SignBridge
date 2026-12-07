import hashlib
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from qt_fixture import dispose_window, finish_email_test
from signbridge.app import SignBridgeWindow
from signbridge.auth_store import AccountStore


class CredentialsTest(unittest.TestCase):
    def test_old_pin_migrates_and_password_survives_restart(self):
        with tempfile.TemporaryDirectory() as path:
            db = Path(path) / "accounts.sqlite3"
            salt = os.urandom(16)
            digest = hashlib.scrypt(b"034512", salt=salt, n=16384, r=8, p=1, dklen=32)
            con = sqlite3.connect(db)
            with con:
                con.execute("CREATE TABLE local_accounts (name_key TEXT PRIMARY KEY, display_name TEXT, salt BLOB, "
                            "pin_hash BLOB, failures INTEGER DEFAULT 0, retry_after INTEGER DEFAULT 0)")
                con.execute("INSERT INTO local_accounts VALUES (?,?,?,?,0,0)", ("old", "Old", salt, digest))
            con.close()
            imported = AccountStore.for_application(db, storage_dir=Path(path) / "from-original")
            try:
                self.assertEqual(imported.sign_in("Old", "034512"), "Old")
            finally:
                imported.close()
            store = AccountStore(db)
            try:
                self.assertEqual(store.sign_in("Old", "034512"), "Old")
                with self.assertRaises(ValueError):
                    store.register_password("OLD", "Сынақ-12345")
                for name in ("Әлия", "Әсел"):
                    store.register_password(name, "Сынақ-12345")
                rows = store.connection.execute("SELECT salt,pin_hash FROM local_accounts WHERE credential_kind='password'").fetchall()
                self.assertNotEqual(rows[0][0], rows[1][0])
                self.assertNotEqual(rows[0][1], rows[1][1])
            finally:
                store.close()
            self.assertNotIn("Сынақ-12345".encode(), db.read_bytes())
            reopened = AccountStore(db)
            try:
                self.assertEqual(reopened.sign_in_password("ӘЛИЯ", "Сынақ-12345"), "Әлия")
                with self.assertRaises(ValueError):
                    reopened.sign_in_password("Old", "034512")
                for _ in range(5):
                    with self.assertRaises(ValueError):
                        reopened.sign_in_password("Әлия", "Қате-12345")
                with self.assertRaisesRegex(ValueError, "секунд"):
                    reopened.sign_in_password("Әлия", "Сынақ-12345")
            finally:
                reopened.close()
            copied = AccountStore.for_application(db, storage_dir=Path(path) / "from-updated")
            try:
                self.assertEqual(copied.sign_in_password("Әсел", "Сынақ-12345"), "Әсел")
            finally:
                copied.close()


class EntryGateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def test_registration_wrong_password_login_and_logout(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        window = SignBridgeWindow(directory)
        self.addCleanup(dispose_window, window)
        window.show()
        self.qt.processEvents()
        auth = window.routes["auth"]
        form = auth.password_page
        self.assertIs(auth.pages.currentWidget(), form)
        self.assertFalse(hasattr(auth, "guest_button"))
        self.assertEqual(set(window.routes), {"auth"})
        window.open_form(None)
        window.go("library")
        auth._finish("")
        self.assertIs(window.stack.currentWidget(), auth)
        self.assertFalse((directory / "signbridge.sqlite3").exists())
        form.switch.click()
        form.name.setText("Аружан")
        for password, confirm in (("short", "short"), ("Алғашқы-123", "Басқа-124")):
            form.secret.setText(password)
            form.confirm.setText(confirm)
            form.submit.click()
            self.assertTrue(form.status.text())
            self.assertFalse(window.signed_in)
        form.confirm.setText(form.secret.text())
        form.submit.click()
        self.assertFalse(window.signed_in)
        self.assertFalse(window.accounts.exists("Аружан"))
        finish_email_test(auth)
        self.assertTrue(window.signed_in)
        self.assertIs(window.stack.currentWidget(), window.routes["welcome"])
        self.assertIn("Аружан", window.routes["welcome"].session_label.text())
        self.assertEqual(form.secret.text(), "")
        window.open_form(None)
        window.end_session()
        self.assertNotIn("form", window.routes)
        for route in tuple(window.routes):
            window.go(route)
            self.assertIs(window.stack.currentWidget(), auth)
        self.assertFalse(form.registering)
        form.name.setText("аружан")
        form.secret.setText("Қате-құпиясөз")
        form.submit.click()
        self.assertFalse(window.signed_in)
        form.secret.setText("Алғашқы-123")
        form.submit.click()
        self.assertTrue(window.signed_in)
        window.go("library")
        self.assertIs(window.stack.currentWidget(), window.routes["library"])
