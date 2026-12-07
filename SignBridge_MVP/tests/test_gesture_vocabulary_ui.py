import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QPushButton

from qt_fixture import dispose_window, register_test_profile
from signbridge.app import SignBridgeWindow
from signbridge.gesture_vocab import ENTRIES
from signbridge.gestures import GestureWorker, HandReading


class GestureVocabularyFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.window = SignBridgeWindow(Path(directory.name))
        self.addCleanup(dispose_window, self.window)
        self.window.show()
        register_test_profile(self.window.routes["auth"])
        self.window._choose_mode("sign")
        self.sign = self.window.routes["live_sign"]
        self.sign.vocabulary_button.click()
        self.panel = self.sign.vocabulary
        self.preview = self.sign.camera_preview
        self.worker = GestureWorker()
        self.preview.reader = self.worker
        self.worker.reading.connect(self.preview._reading)
        self.timestamp = 0.0

    def feed(self, gesture, frames=7):
        for _ in range(frames):
            self.timestamp += 0.04
            reading = HandReading(gesture, .97, None, self.timestamp, (1.0,) if gesture else None)
            self.worker.reading.emit(reading)

    def manual(self, gesture):
        row = next(i for i in range(self.panel.choices.count())
                   if self.panel.choices.item(i).data(Qt.UserRole) == gesture)
        self.panel.choices.setCurrentRow(row)
        self.panel.choose_button.click()

    def test_held_and_transient_poses_edit_and_reach_staff(self):
        self.assertIs(self.sign.sign_stack.currentWidget(), self.panel)
        self.feed("Victory", frames=1)
        self.assertEqual(self.panel.prefix, ())
        self.feed("Thumb_Up", frames=18)
        self.assertEqual(self.panel.prefix, ("Thumb_Up",))
        for gesture in ("Closed_Fist", "Victory", "Open_Palm"):
            self.feed(gesture)
        self.assertEqual(len(self.panel.entries), 1)
        self.assertEqual(self.panel.sentence.text(), "Емханаға қалай жетемін?")
        self.panel.language_box.setCurrentIndex(self.panel.language_box.findData("ru"))
        self.assertEqual(self.panel.sentence.text(), "Как пройти в поликлинику?")
        self.panel.language_box.setCurrentIndex(self.panel.language_box.findData("en"))
        self.assertEqual(self.panel.sentence.text(), "How do I get to the clinic?")
        self.assertFalse(self.sign.editor.toPlainText())
        self.sign.auto_speak.setChecked(True)
        with patch.object(self.sign.sign_speech, "enqueue") as enqueue:
            self.panel.use_button.click()
            enqueue.assert_called_once_with("How do I get to the clinic?", "en")
        self.assertFalse(self.preview.vocabulary_mode)
        self.assertEqual(self.sign.editor.toPlainText(), "How do I get to the clinic?")
        self.sign.editor.setPlainText("How do I get to the clinic by bus?")
        self.sign.review_button.click()
        result = self.window.routes["result"]
        self.assertIs(self.window.stack.currentWidget(), result)
        self.assertEqual(result.confirmed_text, "How do I get to the clinic by bus?")
        listen = next(b for b in result.findChildren(QPushButton) if b.text() == "Дыбыстап оқу")
        with patch.object(result.speech, "speak") as speak:
            listen.click()
            speak.assert_called_once_with("How do I get to the clinic by bus?", "en")
        confirm = next(b for b in result.findChildren(QPushButton) if b.text() == "Растау және жіберу")
        confirm.click()
        staff = self.window.routes["reply"]
        self.assertIs(self.window.stack.currentWidget(), staff)
        self.assertEqual(staff.visitor_message.text(), "How do I get to the clinic by bus?")

    def test_manual_camera_search_undo_and_session_boundary(self):
        self.manual("Thumb_Up")
        self.feed("Closed_Fist")
        self.assertEqual(self.panel.prefix, ("Thumb_Up", "Closed_Fist"))
        self.manual("Victory")
        self.panel.undo_button.click()
        self.assertEqual(self.panel.prefix, ("Thumb_Up", "Closed_Fist"))
        self.panel.tabs.setCurrentIndex(1)
        self.assertFalse(self.panel.prefix)
        self.panel.query.setText("How do I get to the clinic?")
        self.assertEqual(self.panel.results.count(), 1)
        self.panel.add_button.click()
        self.assertEqual(self.panel.sentence.text(), "Емханаға қалай жетемін?")
        self.panel.undo_button.click()
        self.assertFalse(self.panel.entries)
        self.panel.add_button.click()
        self.panel.clear_button.click()
        self.assertFalse(self.panel.use_button.isEnabled())
        self.panel.add_button.click()
        self.panel.back_button.click()
        self.feed("Victory")
        self.assertEqual(self.sign.editor.toPlainText(), "Екі.")
        self.sign.vocabulary_button.click()
        self.assertEqual(len(self.panel.entries), 1)
        self.panel.tabs.setCurrentIndex(0)
        self.manual("Thumb_Up")
        self.panel.language_box.setCurrentIndex(self.panel.language_box.findData("ru"))
        self.window.end_session()
        self.assertFalse(self.panel.entries or self.panel.prefix or self.panel.query.text())
        self.assertEqual(self.panel.language, "kk")
        self.assertFalse(self.preview.vocabulary_mode)
        self.assertIsNone(self.preview.reader)
        self.assertEqual(self.sign.editor.toPlainText(), "")
        self.assertIs(self.sign.sign_stack.currentWidget(), self.sign.compose)

    def test_repeated_pose_and_word_sequences(self):
        for gesture in ("Thumb_Up", "Victory", "Thumb_Up"):
            self.feed(gesture)
        self.feed("Thumb_Up", frames=20)
        self.assertEqual(len(self.panel.prefix), 3)
        self.feed(None)
        self.feed("Thumb_Up")
        self.assertEqual(self.panel.entries[0].text("en"), "Could you accompany me to the check-in desk?")
        self.panel.clear_button.click()
        tokens = {entry.key: entry for entry in ENTRIES}
        for key in ("subject.i", "object.water", "verb.drink"):
            for gesture in tokens[key].code:
                self.feed(gesture)
        self.assertEqual(self.panel.sentence.text(), "Мен су ішемін.")
        self.panel.language_box.setCurrentIndex(self.panel.language_box.findData("ru"))
        self.assertEqual(self.panel.sentence.text(), "Я пью воду.")
        self.panel.language_box.setCurrentIndex(self.panel.language_box.findData("en"))
        self.assertEqual(self.panel.sentence.text(), "I am drinking water.")

    def test_missing_system_voice_keeps_message_and_offers_text(self):
        self.sign._add_gesture("Я пью воду.", "ru")
        speaker = self.sign.sign_speech
        with patch("signbridge.speech.QTextToSpeech.availableEngines", return_value=[]), patch.object(speaker.job, "start") as job:
            speaker._read_native(self.sign.editor.toPlainText(), self.sign.message_language)
        job.assert_not_called()
        self.assertIn("Орысша дауыс табылмады", self.sign.speech_note.text())
        self.assertEqual(self.sign.editor.toPlainText(), "Я пью воду.")

    def test_isolated_sign_dialog_inherits_running_device_and_returns_language(self):
        selected_devices = []
        device_id = bytes(range(64))

        class Dialog(QDialog):
            def __init__(dialog, parent):
                super().__init__(parent)
                picker = QComboBox(dialog)
                picker.addItem("A", b"other")
                picker.addItem("B", bytes(range(64)))
                dialog.preview = SimpleNamespace(device_picker=picker, toggle=lambda: selected_devices.append(picker.currentData()))
                dialog.text_result = "Спасибо."
                dialog.language_result = "ru"

            def exec(dialog):
                QTimer.singleShot(15, dialog.accept)
                return super().exec()

        self.panel.back_button.click()
        self.preview.device_picker.clear()
        self.preview.device_picker.addItem("B", device_id)
        with patch("signbridge.sign_video_dialog.SignVideoDialog", Dialog), patch.object(self.preview, "camera", object()), \
                patch.object(self.preview, "stop") as stop, patch.object(self.preview, "toggle") as resume:
            self.sign.video_sign_button.click()
        stop.assert_called_once()
        resume.assert_called_once()
        self.assertEqual(selected_devices, [device_id])
        self.assertEqual(self.sign.editor.toPlainText(), "Спасибо.")
        self.assertEqual(self.sign.message_language, "ru")
