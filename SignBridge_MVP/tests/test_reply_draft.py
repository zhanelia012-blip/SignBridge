import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication
from qt_fixture import dispose_window

from signbridge.reply_draft import REPLIES, draft_request
from signbridge.screens import ReplyScreen


class StaffDraftTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.screen = ReplyScreen()
        self.screen.set_message("Талонды қайдан алуға болады?")
        self.screen.show()
        self.app.processEvents()
        self.addCleanup(dispose_window, self.screen)

    def test_unavailable_model_shows_optional_editable_local_reply(self):
        sent = []
        self.screen.client_requested.connect(sent.append)
        draft = self.screen.draft
        self.screen.answer.setPlainText("Қызметкердің өз мәтіні")
        loop = QEventLoop()
        with patch("signbridge.reply_draft.API", "http://127.0.0.1:1/api/"):
            draft.network.finished.connect(loop.quit)
            draft.request_button.click()
            deadline = QTimer(loop)
            deadline.setSingleShot(True)
            deadline.timeout.connect(loop.quit)
            deadline.start(3100)
            loop.exec()
            deadline.stop()
            draft.network.finished.disconnect(loop.quit)
        self.assertIn("дайын фраза", draft.preview.text())
        self.assertEqual(self.screen.answer.toPlainText(), "Қызметкердің өз мәтіні")
        draft.apply_button.click()
        self.assertEqual(self.screen.answer.toPlainText(), REPLIES["ticket_or_queue"])
        self.assertFalse(draft.suggestion)
        self.assertEqual(sent, [])

    def test_edits_and_navigation_cancel_pending_work(self):
        draft = self.screen.draft
        with patch("signbridge.reply_draft.API", "http://127.0.0.1:1/api/"):
            draft.request_button.click()
            self.assertIsNotNone(draft.pending)
            self.screen.answer.setPlainText("Жаңа жауап")
            self.assertIsNone(draft.pending)
            draft.request_button.click()
            self.screen.hide()
            self.assertIsNone(draft.pending)
            self.app.processEvents()
        self.assertFalse(draft.suggestion)
        self.assertEqual(self.screen.answer.toPlainText(), "Жаңа жауап")

    def test_model_can_only_select_grounded_clarifications(self):
        payload = draft_request("test", "Бөлме нөмірі қандай?")
        self.assertEqual(set(payload["format"]["properties"]["intent"]["enum"]), set(REPLIES))
        self.assertEqual(payload["messages"][-1]["content"], "Бөлме нөмірі қандай?")
