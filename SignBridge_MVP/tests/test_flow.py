import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from qt_fixture import dispose_window, register_test_profile

from signbridge.app import SignBridgeWindow
from signbridge.widgets import MethodCard


def button(page, label):
    return next(widget for widget in page.findChildren(QPushButton) if widget.text() == label)


class CommunicationFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.window = SignBridgeWindow(Path(directory.name))
        self.window.show()
        self.app.processEvents()
        self.addCleanup(dispose_window, self.window)
        self.pages = self.window.routes
        self.assertIs(self.window.stack.currentWidget(), self.pages["auth"])
        register_test_profile(self.pages["auth"])

    def test_end_session_and_return_to_visual_card(self):
        self.window._choose_mode("picture")
        page = self.pages["pictures"]
        page.show_quick("Маған су керек.")
        self.assertIsNotNone(page.canvas.image)
        self.assertEqual(page.caption.text(), "Маған су керек.")
        button(page, "Артқа").click()
        self.assertIs(self.window.stack.currentWidget(), self.pages["welcome"])
        self.pages["live_text"].editor.setPlainText("Бұрынғы хабар")
        button(self.pages["welcome"], "Сеансты аяқтау").click()
        self.assertIs(self.window.stack.currentWidget(), self.pages["auth"])
        self.assertFalse(self.pages["live_text"].editor.toPlainText())
        self.window.go("live_text")
        self.assertIs(self.window.stack.currentWidget(), self.pages["auth"])

    def test_sign_message_reaches_staff_and_reply_reaches_visitor(self):
        card = next(card for card in self.pages["welcome"].findChildren(MethodCard) if card.mode == "sign")
        QTest.keyClick(card, Qt.Key_Return)
        sign = self.pages["live_sign"]
        self.assertIs(self.window.stack.currentWidget(), sign)
        self.assertIsNone(sign.camera_preview.camera)
        self.assertFalse(sign.review_button.isEnabled())
        message = "Құжатты қай терезеге тапсырамын?"
        sign.editor.setPlainText(message)
        sign.review_button.click()
        self.assertIs(self.window.stack.currentWidget(), self.pages["result"])
        self.assertIn(message, self.pages["result"].message.text())
        button(self.pages["result"], "Растау және жіберу").click()
        staff = self.pages["reply"]
        self.assertEqual(staff.visitor_message.text(), message)
        answer = "Құжатты мына терезеге тапсыра аласыз."
        staff.answer.setPlainText(answer)
        button(staff, "Жауапты жіберу").click()
        self.assertIs(self.window.stack.currentWidget(), self.pages["client"])
        self.assertEqual(self.pages["client"].answer.text(), answer)

    def test_chat_navigation_catalog_reply_and_clear_on_exit(self):
        button(self.pages["welcome"], "ЖИ-ботпен сөйлесу").click()
        chat = self.pages["chat"]
        self.assertIs(self.window.stack.currentWidget(), chat)
        chat.question.setText("Камераны қалай қосамын?")
        QTest.keyClick(chat.question, Qt.Key_Return)
        self.assertIn("Камераны қосу", chat.transcript.toPlainText())
        self.assertIn("Офлайн", chat.status.text())
        with patch.object(chat, "_request") as request:
            chat.question.setText("Талон керек")
            chat.send_button.click()
            request.assert_called_once_with("tags")
            chat.quick_reply.click()
        self.assertIn("фразалар каталогы", chat.status.text())
        button(chat, "Басты бетке оралу").click()
        self.assertIs(self.window.stack.currentWidget(), self.pages["welcome"])
        self.assertFalse(chat.transcript.toPlainText())
        self.assertFalse(chat.history)

    def test_advisor_opens_channel_and_clears_preferences_on_logout(self):
        button(self.pages["welcome"], "Тәсілдерді салыстыру").click()
        advisor = self.pages["options"]
        self.assertIs(self.window.stack.currentWidget(), advisor)
        for key, option in advisor.abilities.items():
            option.setChecked(key == "sign")
        self.assertFalse(advisor.open_button.isEnabled())
        advisor.devices["camera"].setChecked(True)
        advisor.open_button.click()
        self.assertIs(self.window.stack.currentWidget(), self.pages["live_sign"])
        self.assertIsNone(self.pages["live_sign"].camera_preview.camera)
        self.window.end_session()
        self.assertFalse(advisor.devices["camera"].isChecked())
        self.assertTrue(advisor.abilities["text"].isChecked())

    def test_ai_suggestion_requires_confirmation_and_can_be_clarified(self):
        staff_phrase = "Төлеміңізді кассада жасай аласыз."
        self.window.store.create(staff_phrase, "Касса", "Қ → К", "Видео жоқ")
        button(self.pages["welcome"], "Хабарды ЖИ-мен талдау").click()
        analysis = self.pages["analysis"]
        analysis.message.setText("Бүгін қызмет ақысын төлеуге келдім.")
        analysis.analyze_button.click()
        suggested = analysis.suggestion.text
        analysis.use_button.click()
        result = self.pages["result"]
        self.assertIs(self.window.stack.currentWidget(), result)
        self.assertEqual(result.confirmed_text, suggested)
        self.assertIn("Касса", result.ai_result.text())
        button(result, "Растау және жіберу").click()
        reply = self.pages["reply"]
        send = button(reply, "Жауапты жіберу")
        self.assertFalse(send.isEnabled())
        self.assertGreaterEqual(reply.quick_replies.findText(staff_phrase), 0)
        reply.quick_replies.textActivated.emit(staff_phrase)
        self.assertEqual(reply.answer.toPlainText(), staff_phrase)
        send.click()
        client = self.pages["client"]
        button(client, "Қысқаша түсіндіріңіз").click()
        self.assertIs(self.window.stack.currentWidget(), reply)
        self.assertEqual(reply.visitor_message.text(), suggested)
        self.assertIn("кассада", reply.clarification.text())
        self.assertFalse(send.isEnabled())
        reply.answer.setPlainText("Кассаға барыңыз.")
        send.click()
        button(client, "Түсіндім").click()
        self.assertTrue(client.acknowledgement.isVisible())
        button(client, "Сеансты аяқтау").click()
        self.assertFalse(analysis.message.text())
        self.assertFalse(reply.clarification.text())
        self.assertFalse(client.acknowledgement.text())
