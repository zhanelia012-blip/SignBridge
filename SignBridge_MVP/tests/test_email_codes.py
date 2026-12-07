import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from signbridge import brevo_mail as mail
from signbridge.auth_store import AccountStore
from signbridge.app import SignBridgeWindow
from qt_fixture import dispose_window,finish_email_test


class CodeTest(unittest.TestCase):
    def setUp(self):
        self.store=AccountStore(":memory:")
        self.addCleanup(self.store.close)
        self.codes=self.store.email_codes
        self.email="someone@gmail.com"

    def test_unaccepted_invalid_consumed_and_shared_profile(self):
        ticket,code=self.codes.begin(self.email)
        with self.assertRaises(ValueError):self.codes.verify(ticket,code)
        self.codes.delivered(ticket)
        with self.assertRaises(ValueError):self.codes.verify(ticket,"invalid")
        pending=self.store.prepare_registration("Айым","test-secret-123","password")
        self.assertFalse(self.store.exists("Айым"))
        self.assertEqual(self.codes.verify(ticket,code,pending),("Айым",self.email))
        self.assertEqual(self.store.sign_in_password("Айым","test-secret-123"),"Айым")
        with self.assertRaises(ValueError):self.codes.verify(ticket,code)
        with patch("signbridge.email_codes.time.time",return_value=4_000_000_000):
            second,new=self.codes.begin(self.email)
            self.codes.delivered(second)
            self.assertEqual(self.codes.verify(second,new),("Айым",self.email))

    def test_expired_locked_cancelled_and_superseded(self):
        with patch("signbridge.email_codes.time.time",return_value=1000):
            old,code=self.codes.begin(self.email)
            self.codes.delivered(old)
            with self.assertRaises(ValueError):self.codes.begin("some.one+alias@gmail.com")
        with patch("signbridge.email_codes.time.time",return_value=1061):
            second,code2=self.codes.begin(self.email)
            self.codes.delivered(second)
            with self.assertRaises(ValueError):self.codes.verify(old,code)
            wrong="999999" if code2!="999999" else "000000"
            for _ in range(5):
                with self.assertRaises(ValueError):self.codes.verify(second,wrong)
            with self.assertRaises(ValueError):self.codes.verify(second,code2)
        with patch("signbridge.email_codes.time.time",return_value=1122):
            third,code3=self.codes.begin(self.email)
            self.codes.delivered(third)
        with patch("signbridge.email_codes.time.time",return_value=1722):
            with self.assertRaises(ValueError):self.codes.verify(third,code3)
            cancelled,_=self.codes.begin(self.email)
            self.codes.cancel(cancelled)
            self.assertFalse(self.codes.delivered(cancelled))
        self.assertEqual(self.store.connection.execute("select count(*) from email_profiles").fetchone()[0],0)

    def test_friend_settings_and_shared_reference_do_not_copy_keys(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(mail,"config_file",return_value=Path(tmp)/"SignBridge"/"brevo.json"), \
                patch.object(mail,"_protect",return_value=b"encrypted-fixture"):
            shared=Path(tmp)/"SproutSpeak"/"mail-config.json"
            shared.parent.mkdir()
            shared.write_text(json.dumps(dict(mode="smtp",host=mail.HOST,port=587,security="starttls",
                sender="sender@example.com",username="fixture@smtp-brevo.com",password_dpapi="protected-fixture")))
            mail.configure("sproutspeak",self.email)
            self.assertEqual(mail.status()["source"],"sproutspeak")
            self.assertNotIn("password_dpapi",mail.config_file().read_text())
            mail.configure("own",self.email,"sender@example.com","fixture@smtp-brevo.com","friend-key-test")
            self.assertEqual(mail.status()["source"],"own")
            self.assertNotIn("friend-key-test",mail.config_file().read_text())
            self.assertIn("protected-fixture",shared.read_text())
            with self.assertRaises(ValueError):mail.configure("own",self.email,"other@gmail.com","fixture@smtp-brevo.com")

    def test_connection_check_cannot_send_and_email_uses_starttls(self):
        with patch.object(mail,"_read",return_value={}),patch.object(mail,"_transport",return_value=dict(
            sender="sender@example.com",username="login",password_dpapi="dGVzdA==")),patch.object(mail,"_protect",return_value=b"sample"), \
                patch.object(mail.smtplib,"SMTP") as smtp:
            session=smtp.return_value.__enter__.return_value
            session.send_message.return_value={}
            mail.check_connection()
            session.send_message.assert_not_called()
            mail.send_code(self.email,"002416")
            msg=session.send_message.call_args.args[0]
            self.assertEqual(str(msg["To"]),self.email)
            self.assertIn("002416",msg.get_content())
            self.assertLess([x[0] for x in session.method_calls].index("starttls"),[x[0] for x in session.method_calls].index("login"))


class MailScreenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_owner_only_and_smtp_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            window=SignBridgeWindow(Path(temp))
            try:
                window.show()
                auth=window.routes["auth"]
                auth.password_page.gmail.click()
                with patch.object(mail,"status",return_value={"owner":"fixture.owner@gmail.com"}),patch.object(mail,"send_code",side_effect=mail.MailError("Brevo error")):
                    page=auth.email_page
                    page.address.setText("fail@gmail.com")
                    page.send.click()
                    for _ in range(150):
                        if page.queue is None:break
                        QTest.qWait(10)
                    self.assertIn("Brevo error",page.status.text())
                    self.assertFalse(page.check.isEnabled())
                    self.assertFalse(window.signed_in)
                finish_email_test(auth,"fixture.owner@gmail.com")
                with patch.object(mail,"status",return_value={"owner":"fixture.owner@gmail.com"}):
                    self.assertTrue(window._is_mail_owner())
                window.end_session()
                self.assertFalse(window._is_mail_owner())
                auth.password_page.gmail.click()
                finish_email_test(auth,"another.person@gmail.com")
                with patch.object(mail,"status",return_value={"owner":"fixture.owner@gmail.com"}):
                    self.assertFalse(window._is_mail_owner())
            finally: dispose_window(window)
