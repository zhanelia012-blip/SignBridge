import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from qt_fixture import dispose_window
from signbridge.sign_guide import SignGuide
from signbridge.sign_video_model import MODEL_SPECS, load_labels


class SignGuideTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_live_lexicons_exclude_background_and_filter_source_examples(self):
        for key, example in (("rsl", "школа"), ("asl", "computer")):
            with self.subTest(key=key):
                guide = SignGuide(key)
                self.addCleanup(dispose_window, guide)
                spec = MODEL_SPECS[key]
                labels = load_labels(key)
                self.assertEqual(guide.list.count(), spec.class_count)
                self.assertNotIn(labels[spec.background_id], guide.labels)
                guide.search.setText(example.upper())
                self.assertIn(example, [guide.list.item(i).text() for i in range(guide.list.count())])
                item = next(guide.list.item(i) for i in range(guide.list.count()) if guide.list.item(i).text() == example)
                guide.list.setCurrentItem(item)
                self.assertIn("https://", guide.link.text())
                guide.search.setText("xxxxx")
                self.assertEqual(guide.list.count(), 0)
                self.assertFalse(guide.link.text())

    def test_kazakh_examples_have_readable_images_and_source(self):
        from signbridge.ksl_alphabet import ALPHABET

        guide = SignGuide("ksl_alpha")
        self.addCleanup(dispose_window, guide)
        self.assertEqual(list(ALPHABET), list(guide.labels))
        for row, letter in enumerate(ALPHABET):
            guide.list.setCurrentRow(row)
            self.assertFalse(guide.image.pixmap().isNull(), letter)
            self.assertIn("CC BY 4.0", guide.link.text(), letter)
        guide.search.setText("Ъ")
        self.assertIn("zenodo", guide.link.text())
        guide.search.setText("Ә")
        self.assertIn("technologies", guide.link.text())
        guide.search.setText("Ё")
        self.assertEqual(guide.list.count(), 0)
        self.assertIn("мәтін өрісінде", guide.count_label.text())

    def test_kazakh_word_model_exposes_each_question(self):
        guide = SignGuide("ksl")
        self.addCleanup(dispose_window, guide)
        self.assertEqual(guide.list.count(), 10)
        guide.search.setText("ҚАЙ")
        shown = {guide.list.item(i).text() for i in range(guide.list.count())}
        self.assertEqual(shown, {"қайда", "қайсы", "қай жаққа"})
        for word, clip in (("кім", "ktoq/ktoq.mp4"), ("қай жаққа", "kuda/kuda.mp4")):
            guide.search.setText(word)
            self.assertIn(clip, guide.link.text())

    def test_only_explicit_alphabet_choice_returns_a_letter_or_control(self):
        for label, keyboard in (("Ә", False), ("Өшіру", True)):
            with self.subTest(label=label):
                guide = SignGuide("ksl_alpha")
                self.addCleanup(dispose_window, guide)
                guide.show()
                guide.search.setText("Ё")
                self.assertFalse(guide.choose_button.isEnabled())
                guide.search.setText(label)
                self.assertTrue(guide.choose_button.isEnabled())
                self.assertEqual(guide.chosen_label, "")
                if keyboard:
                    guide.list.setFocus()
                    QTest.keyClick(guide.list, Qt.Key_Return)
                else:
                    guide.choose_button.click()
                self.assertEqual(guide.result(), QDialog.Accepted)
                self.assertEqual(guide.chosen_label, label)
        guide = SignGuide("ksl_alpha")
        self.addCleanup(dispose_window, guide)
        guide.show()
        QTest.keyClick(guide, Qt.Key_Escape)
        self.assertEqual(guide.chosen_label, "")
        self.assertEqual(guide.result(), QDialog.Rejected)
