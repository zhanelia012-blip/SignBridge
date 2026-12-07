import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton
from qt_fixture import dispose_window, finish_email_test

from signbridge.auth import AccountStore, AuthScreen
from signbridge.auth_presence import ArrivalDetector


class LocalAccountsTest(unittest.TestCase):
    def test_google_profiles_follow_subject_not_email(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "accounts.sqlite3"
            store = AccountStore(path)
            try:
                first = store.google_profile("subject1", "alias@example.com")
                other = store.google_profile("subject2", "alias@example.com")
                self.assertNotEqual(first, other)
            finally:
                store.close()
            store = AccountStore(path)
            try:
                changed = store.google_profile("subject1", "changed@example.com")
                self.assertEqual(first.split("№")[-1], changed.split("№")[-1])
                self.assertEqual(store.connection.execute("SELECT COUNT(*) FROM google_profiles").fetchone()[0], 2)
            finally:
                store.close()

    def test_imported_profile_follows_reextraction_without_overwriting_existing_verifiers(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            old = base / "first copy" / "accounts.sqlite3"
            target = base / "user data"
            source = AccountStore(old)
            source.register("Алия", "123456")
            source.close()
            before = old.read_bytes()
            imported = AccountStore.for_application(old, storage_dir=target)
            self.assertEqual(imported.sign_in("алия", "123456"), "Алия")
            imported.register("Әли", "002345")
            imported.close()
            self.assertEqual(before, old.read_bytes())
            other = base / "other copy" / "accounts.sqlite3"
            duplicate = AccountStore(other)
            duplicate.register("алия", "456789")
            duplicate.close()
            current = AccountStore.for_application(other, storage_dir=target)
            try:
                self.assertEqual(current.sign_in("Алия", "123456"), "Алия")
                self.assertEqual(current.sign_in("Әли", "002345"), "Әли")
                with self.assertRaises(ValueError):
                    current.sign_in("Алия", "456789")
            finally:
                current.close()
            corrupt = base / "broken.sqlite3"
            corrupt.write_bytes(b"invalid sqlite file")
            available = AccountStore.for_application(corrupt, storage_dir=target)
            try:
                self.assertTrue(available.import_notice)
                self.assertEqual(available.sign_in("Әли", "002345"), "Әли")
            finally:
                available.close()

    def test_profile_survives_reopen_and_pin_is_salted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "accounts.sqlite3"
            store = AccountStore(path)
            try:
                self.assertEqual(store.register("  Айжан   Әли  ", "037463"), "Айжан Әли")
                store.register("Бекзат", "037463")
                rows = store.connection.execute("SELECT salt, pin_hash FROM local_accounts").fetchall()
                self.assertNotEqual(rows[0][0], rows[1][0])
                self.assertNotEqual(rows[0][1], rows[1][1])
                self.assertNotIn(b"037463", path.read_bytes())
                with self.assertRaises(ValueError):
                    store.register("АЙЖАН ӘЛИ", "927813")
            finally:
                store.close()
            reopened = AccountStore(path)
            try:
                self.assertEqual(reopened.sign_in("айжан әли", "037463"), "Айжан Әли")
            finally:
                reopened.close()

    def test_invalid_pin_and_cooldown(self):
        accounts = AccountStore(":memory:")
        self.addCleanup(accounts.close)
        with self.assertRaises(ValueError):
            accounts.register("Әли", "111")
        accounts.register("Әли", "192845")
        with patch("signbridge.auth_store.time.time", return_value=100):
            for _ in range(5):
                with self.assertRaises(ValueError):
                    accounts.sign_in("Әли", "000000")
            with self.assertRaisesRegex(ValueError, "30 секунд"):
                accounts.sign_in("Әли", "192845")
        with patch("signbridge.auth_store.time.time", return_value=131):
            self.assertEqual(accounts.sign_in("Әли", "192845"), "Әли")


class AuthScreenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.store = AccountStore(":memory:")
        self.screen = AuthScreen(self.store)
        self.screen.resize(1120, 760)
        self.screen.show()
        self.app.processEvents()
        self.addCleanup(self.store.close)
        self.addCleanup(dispose_window, self.screen)

    def test_voice_sign_and_keyboard_share_editable_name_then_verify(self):
        events = []
        s = self.screen
        s.session_started.connect(events.append)
        s.select_method("voice")
        self.assertTrue(s.speech.names)
        s.speech.transcribed.emit("Меруерт")
        self.assertEqual(s.name_edit.text(), "Меруерт")
        s.select_method("sign")
        s.keyboard.set_text("")
        for letter in "ӘЛИ":
            s.keyboard.keys[letter].click()
        self.assertEqual(s.name_edit.text(), "Әли")
        s.name_edit.setText("Әли")
        s.next_button.click()
        self.assertTrue(s.registering)
        s.pin.setText("123456")
        s.pin_repeat.setText("121111")
        s.submit.click()
        self.assertEqual(events, [])
        s.pin_repeat.setText("123456")
        s.submit.click()
        self.assertFalse(self.store.exists("Әли"))
        finish_email_test(s)
        self.assertEqual(events, ["Әли"])
        self.assertEqual(s.pin.text(), "")
        s.reset()
        s.select_method("text")
        s.name_edit.setText("әли")
        s.next_button.click()
        self.assertFalse(s.registering)
        s.pin.setText("111111")
        s.submit.click()
        self.assertEqual(events, ["Әли"])
        s.pin.setText("123456")
        s.submit.click()
        self.assertEqual(events, ["Әли", "Әли"])

    def test_arrival_does_not_grant_access_and_watch_can_rearm(self):
        s = self.screen
        events = []
        s.session_started.connect(events.append)
        with patch.object(ArrivalDetector, "start", autospec=True) as start:
            s.watch_button.click()
            self.assertIs(s.pages.currentWidget(), s.wait_page)
            self.assertEqual(start.call_count, 1)
            for detection in (True, True, False, True, True):
                s.detector._observe(detection)
            self.assertIs(s.pages.currentWidget(), s.wait_page)
            s.detector._observe(True)
            self.assertIs(s.pages.currentWidget(), s.methods_page)
            self.assertTrue(s.watch_enabled)
            self.assertFalse(hasattr(s, "guest_button"))
            s._finish("")
            self.assertEqual(events, [])
            s.reset()
            self.assertEqual(start.call_count, 2)
            s.detector.failed.emit("Камера табылмады.")
            self.assertIs(s.pages.currentWidget(), s.methods_page)
            self.assertFalse(s.watch_enabled)
            self.assertEqual(s.methods_status.text(), "Камера табылмады.")
        self.assertEqual(self.store.connection.execute("SELECT COUNT(*) FROM local_accounts").fetchone()[0], 0)

    def test_misspelt_login_stays_in_login_and_registration_is_explicit(self):
        self.store.register("Айжан", "031245")
        s = self.screen
        s.reset()
        self.assertTrue(s.login_button.isChecked())
        s.select_method("voice")
        s.speech.transcribed.emit("Айган")
        s.next_button.click()
        self.assertIs(s.pages.currentWidget(), s.name_page)
        self.assertFalse(s.registering)
        self.assertTrue(s.switch_action.isVisible())
        self.assertFalse(self.store.exists("Айган"))
        s.speech.transcribed.emit("Айжан")
        self.assertFalse(s.switch_action.isVisible())
        s.next_button.click()
        self.assertIs(s.pages.currentWidget(), s.pin_page)
        edit = next(b for b in s.pin_page.findChildren(QPushButton) if b.text() == "Атымды өзгерту")
        with patch.object(s.speech, "start") as mic:
            edit.click()
            self.app.processEvents()
            self.assertEqual(s.method, "voice")
            mic.assert_called_once()
        s.name_edit.setText("Гүлназ")
        s.next_button.click()
        s.switch_action.click()
        self.assertTrue(s.registering)
        self.assertTrue(s.pin_repeat.isVisible())

    def test_selected_voice_starts_and_delayed_start_is_cancelled_when_leaving(self):
        s = self.screen
        voice = next(b for b in s.methods_page.findChildren(QToolButton) if b.text() == "Дауыспен айту")
        with patch("signbridge.speech.SpeechInput.start", autospec=True) as start:
            voice.click()
            self.app.processEvents()
            self.assertEqual(start.call_count, 1)
            s.select_method("voice", activate=True)
            s.select_method("text")
            self.app.processEvents()
            self.assertEqual(start.call_count, 1)

    def test_gesture_confirm_and_pointer_pin_complete_signup_without_physical_keys(self):
        from signbridge.auth_keypad import KEYS
        s = self.screen
        events = []
        s.session_started.connect(events.append)
        s.select_method("sign")
        for key in ("Ә", "Л", "И"):
            s.keyboard.keys[key].click()
        with patch.object(s.pad, "open_camera", autospec=True) as open_pin_camera:
            s.keyboard.keys["Дайын"].click()
            self.app.processEvents()
            self.assertIs(s.pages.currentWidget(), s.pin_page)
            open_pin_camera.assert_called_once()
        timestamp = 0
        for key in "012345✓012345✓":
            i = KEYS.index(key)
            pos = (.1 + .8 * (i % 3 + .5) / 3, .12 + .66 * (i // 3 + .5) / 4)
            for _ in range(10):
                s.pad._point(pos, timestamp)
                timestamp += .1
        finish_email_test(s)
        self.assertEqual(events, ["Әли"])
        self.assertEqual(self.store.sign_in("әли", "012345"), "Әли")

    def test_pin_validation_returns_to_the_incorrect_field(self):
        s = self.screen
        s.select_method("text")
        s.name_edit.setText("Бекзат")
        s.next_button.click()
        QTest.keyClicks(s.pin, "12abc")
        self.assertEqual(s.pin.text(), "12")
        s.submit.click()
        self.assertTrue(s.pin.hasFocus())
        self.assertIn("алты", s.pin_status.text())
        s.pin.setText("021487")
        QTest.keyClick(s.pin, Qt.Key.Key_Return)
        self.assertTrue(s.pin_repeat.hasFocus())
        s.pin_repeat.setText("111111")
        s.submit.click()
        self.assertTrue(s.pin_repeat.hasFocus())
        self.assertEqual(s.pin_repeat.selectedText(), "111111")
