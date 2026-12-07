import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QToolButton

from qt_fixture import dispose_window
from signbridge.photo_cards import CARDS, find_photo
from signbridge.pictures import PictureScreen


class PhotoBoardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_distinct_offline_assets_and_meaning(self):
        self.assertEqual(len({card.path for card in CARDS}), len(CARDS))
        for card in CARDS:
            self.assertGreaterEqual(QImage(str(card.path)).width(), 400)
            self.assertIs(find_photo(card.phrase), card)
        self.assertEqual(find_photo("Дайте воды, пожалуйста!").key, "water")
        self.assertEqual(find_photo("Су ішкім келеді").key, "water")
        self.assertIsNone(find_photo("Су керек емес."))
        self.assertIsNone(find_photo("Маған су және автобус керек."))

    def test_gallery_and_typed_photo_preserve_original_text(self):
        page = PictureScreen()
        self.addCleanup(dispose_window, page)
        page.show()
        self.app.processEvents()
        self.assertIs(page.views.currentWidget(), page.gallery)
        with patch.object(page, "_request") as network:
            entry = next(b for b in page.gallery.findChildren(QToolButton) if b.text() == "Су сұрау")
            entry.click()
            self.assertIs(page.views.currentWidget(), page.canvas)
            self.assertEqual(page.caption.text(), "Маған су керек.")
            page.choose_again.click()
            self.assertIs(page.views.currentWidget(), page.gallery)
            page.input.setText("Су беріңізші!")
            page.generate_button.click()
            self.assertEqual(page.caption.text(), "Су беріңізші!")
            self.assertEqual(page.canvas.image, find_photo("су").image())
            network.assert_not_called()
