import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog
from qt_fixture import dispose_window
from signbridge.sign_video_dialog import SignVideoDialog
from signbridge.sign_video_model import SignCandidate, SignVideoModel
from signbridge.sign_sentence import _plausible_output, known_sentence


class SignVideoDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dialog = SignVideoDialog()
        self.addCleanup(dispose_window, self.dialog)

    def test_candidates_build_editable_message_rejected_frame_keeps_words(self):
        dlg = self.dialog
        dlg.picker.setCurrentIndex(dlg.picker.findData("asl"))
        for label in ("I", "drink", "water"):
            dlg._received(dlg.request, None, SimpleNamespace(label=label), "")
        dlg._received(dlg.request, None, None, "")
        self.assertEqual(dlg.editor.text(), "I drink water")
        dlg.undo.click()
        self.assertEqual(dlg.editor.text(), "I drink")
        dlg.editor.setText("I drink water.")
        dlg.use.click()
        self.assertEqual(dlg.result(), QDialog.DialogCode.Accepted)
        self.assertEqual((dlg.text_result, dlg.language_result), ("I drink water.", "en"))

    def test_switching_off_camera_invalidates_old_inference_and_capture(self):
        dlg = self.dialog
        dlg.preview.live = True
        dlg._arm()
        old = dlg.request
        dlg.preview.stop()
        dlg._received(old, None, SimpleNamespace(label="late"), "")
        self.assertFalse(dlg.countdown.isActive())
        self.assertFalse(dlg.capture_button.isEnabled())
        self.assertFalse(dlg.editor.text())

    def test_draft_adoption_updates_spoken_language_and_edits_clear_stale_suggestion(self):
        dlg = self.dialog
        dlg.editor.setText("я вода хотеть")
        panel = dlg.sentence
        panel.preview.setText("Су ішкім келеді.")
        panel.apply.show()
        panel.apply.click()
        self.assertEqual(dlg.editor.text(), "Су ішкім келеді.")
        self.assertEqual(dlg.language_result, "kk")
        self.assertTrue(panel.apply.isHidden())
        self.assertEqual(panel.preview.text(), "")

    def test_recognized_glosses_compose_in_all_three_languages_offline(self):
        expected = ("Маған су керек.", "Мне нужна вода.", "I need water.")
        for code, text in zip(("kk", "ru", "en"), expected):
            self.assertEqual(known_sentence("I water need", code), text)
        self.assertFalse(known_sentence("I do not need water", "kk"))
        self.assertEqual(known_sentence("школа сегодня идти я", "kk"), "Мен бүгін мектепке барамын.")
        self.assertEqual(known_sentence("қай жаққа", "ru"), "Куда?")
        for code, text in zip(("kk", "ru", "en"), ("Банк қайда?", "Где банк?", "Where is the bank?")):
            self.assertEqual(known_sentence("банк қайда", code), text)
        self.assertFalse(_plausible_output("школа сегодня идти я", "Школа сегодня идти я не", "Kazakh"))
        self.assertFalse(_plausible_output("школа сегодня идти я", "Мен дүкенге барамын.", "Kazakh"))

    def test_repeated_capture_requires_release_before_duplicating_a_sign(self):
        dlg = self.dialog
        dlg.picker.setCurrentIndex(dlg.picker.findData("asl"))
        dlg.preview.live = True
        dlg.repeat.setChecked(True)
        word = SimpleNamespace(label="computer")
        for candidate in (word, word, None, word):
            dlg._received(dlg.request, None, candidate, "")
        self.assertEqual(dlg.editor.text(), "computer computer")
        self.assertTrue(dlg.next_capture.isActive())
        dlg.repeat.setChecked(False)
        self.assertFalse(dlg.next_capture.isActive())

    def test_kazakh_spelling_joins_letters_and_executes_editing_controls(self):
        dlg = self.dialog
        dlg.picker.setCurrentIndex(dlg.picker.findData("ksl_alpha"))
        for label in ("С", "Ү", "Өшіру", "У", "Бос орын", "Б", "А", "Р"):
            dlg._append_label(label)
        self.assertEqual(dlg.editor.text(), "Су бар")
        dlg._undo_word()
        self.assertEqual(dlg.editor.text(), "Су ба")
        self.assertEqual(dlg.language_result, "kk")

    def test_camera_spelling_waits_for_confirmation_even_for_strong_prediction(self):
        model = SignVideoModel("ksl_alpha")
        candidate = SignCandidate("А", 0.999)
        model.delegate = Mock()
        model.delegate.rank.return_value = (candidate,)
        assert_candidate, choices = model.predict_review([])
        self.assertIsNone(assert_candidate)
        dlg = self.dialog
        dlg.picker.setCurrentIndex(dlg.picker.findData("ksl_alpha"))
        dlg._received(dlg.request, model, assert_candidate, "", choices)
        self.assertEqual(dlg.editor.text(), "")
        dlg.select_guess.click()
        self.assertEqual(dlg.editor.text(), "А")

    def test_uncertain_word_requires_explicit_choice(self):
        dlg = self.dialog
        dlg.picker.setCurrentIndex(dlg.picker.findData("ksl"))
        dlg._received(dlg.request, None, None, "", [SimpleNamespace(label="кім"), SimpleNamespace(label="не")])
        self.assertFalse(dlg.editor.text())
        dlg.guesses.setCurrentIndex(1)
        dlg.select_guess.click()
        self.assertEqual((dlg.editor.text(), dlg.language_result), ("не", "kk"))
        self.assertTrue(dlg.guesses.isHidden())
