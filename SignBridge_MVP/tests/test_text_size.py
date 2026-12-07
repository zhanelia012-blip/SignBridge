import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QStackedWidget
from qt_fixture import dispose_window

from signbridge.pictures import PictureScreen
from signbridge.screens import SettingsScreen
from signbridge.text_size import text_size
from signbridge.theme import app_stylesheet


class TextSizeTest(unittest.TestCase):
    def test_size_stays_in_sync_across_modes_and_restores_original(self):
        app = QApplication.instance() or QApplication([])
        original = app.styleSheet()
        app.setStyleSheet(app_stylesheet())
        window = QStackedWidget()
        picture, settings = PictureScreen(), SettingsScreen()
        window.addWidget(picture)
        window.addWidget(settings)
        window.resize(1100, 760)
        window.show()
        try:
            app.processEvents()
            title = picture.findChild(QLabel, "title")
            normal = title.fontMetrics().height()
            picture.header.text_size_button.click()
            app.processEvents()
            self.assertGreater(title.fontMetrics().height(), normal)
            self.assertEqual(settings.text_sizes.currentIndex(), 1)
            self.assertEqual(window.size().toTuple(), (1100, 760))
            window.setCurrentWidget(settings)
            settings.text_sizes.setCurrentIndex(0)
            window.setCurrentWidget(picture)
            app.processEvents()
            self.assertEqual(title.fontMetrics().height(), normal)
            self.assertFalse(picture.header.text_size_button.isChecked())
        finally:
            text_size().set_large(False)
            dispose_window(window)
            app.setStyleSheet(original)
