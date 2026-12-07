import os
import unittest
from contextlib import ExitStack
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage
from PySide6.QtMultimedia import QVideoFrame, QVideoSink
from PySide6.QtWidgets import QApplication

from qt_fixture import dispose_window
from signbridge.auth import AccountStore, AuthScreen


class ArrivalPreviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        accounts = AccountStore(":memory:")
        self.addCleanup(accounts.close)
        self.screen = AuthScreen(accounts)
        self.addCleanup(dispose_window, self.screen)
        self.screen.resize(1100, 760)
        self.screen.show()
        self.app.processEvents()
        self.detector = self.screen.detector
        self.entered = []
        self.screen.session_started.connect(self.entered.append)
        mocks = ExitStack()
        self.addCleanup(mocks.close)
        self.clock = mocks.enter_context(patch("signbridge.auth_presence.time.monotonic", return_value=10.0))
        self.face = mocks.enter_context(patch.object(self.detector, "_has_face", return_value=False))
        mocks.enter_context(patch.object(self.detector, "start", side_effect=self._connect_test_camera))

    def _connect_test_camera(self):
        self.detector.stop()
        sink = QVideoSink(self.screen)
        sink.videoFrameChanged.connect(self.detector._on_frame)
        self.detector.sink = sink

    def _send_frame(self, sink, color, interval=1.0):
        self.clock.return_value += interval
        image = QImage(128, 96, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        sink.setVideoFrame(QVideoFrame(image))
        self.app.processEvents()

    def _assert_preview(self, color):
        label = self.screen.wait_preview
        self.assertTrue(label.isVisible())
        rendered = label.pixmap()
        self.assertFalse(rendered.isNull())
        image = rendered.toImage()
        self.assertEqual(image.pixelColor(image.width() // 2, image.height() // 2).name(), color)

    def _assert_cleared(self):
        pixmap = self.screen.wait_preview.pixmap()
        self.assertTrue(pixmap is None or pixmap.isNull())

    def test_preview_updates_between_face_samples(self):
        self.screen.watch_button.click()
        sink = self.detector.sink
        self._send_frame(sink, "#114499")
        self._assert_preview("#114499")
        self._send_frame(sink, "#55aa11", interval=0.12)
        self._assert_preview("#55aa11")
        self.face.assert_called_once()

    def test_manual_return_and_restart_ignore_old_sink(self):
        self.screen.watch_button.click()
        first = self.detector.sink
        self._assert_cleared()
        self._send_frame(first, "#2277cc")
        self._assert_preview("#2277cc")
        self.face.assert_called_once()
        self.screen._end_wait()
        self.assertIs(self.screen.pages.currentWidget(), self.screen.methods_page)
        self._assert_cleared()
        self.screen.watch_button.click()
        second = self.detector.sink
        self._send_frame(first, "#ff3333")
        self._assert_cleared()
        self._send_frame(second, "#118833")
        self._assert_preview("#118833")
        self.screen._end_wait()
        self.assertEqual(self.entered, [])
        self._assert_cleared()

    def test_auto_arrival_releases_the_last_visible_frame(self):
        self.screen.watch_button.click()
        self.face.return_value = True
        current = self.detector.sink
        for color in ("#cc4400", "#cc5500"):
            self._send_frame(current, color)
            self._assert_preview(color)
        self._send_frame(current, "#cc6600")
        self.assertIs(self.screen.pages.currentWidget(), self.screen.methods_page)
        self._assert_cleared()
        self.assertEqual(self.entered, [])

    def test_hide_and_device_failure_clear_the_visible_frame(self):
        self.screen.watch_button.click()
        self._send_frame(self.detector.sink, "#1199cc")
        self._assert_preview("#1199cc")
        self.screen.hide()
        self._assert_cleared()
        self.screen.show()
        self._send_frame(self.detector.sink, "#119955")
        self._assert_preview("#119955")
        self.detector._fail("Камера ажыратылды.")
        self.assertIs(self.screen.pages.currentWidget(), self.screen.methods_page)
        self.assertIn("Камера", self.screen.methods_status.text())
        self._assert_cleared()
