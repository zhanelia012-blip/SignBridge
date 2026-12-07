"""Opt-in stationary-kiosk arrival sensing. No frames or face templates are stored."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QObject, QCameraPermission, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QVideoFrame, QVideoSink
from PySide6.QtWidgets import QApplication


class ArrivalDetector(QObject):
    arrived = Signal()
    failed = Signal(str)
    status = Signal(str)
    preview_frame = Signal(QImage)
    preview_cleared = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.camera = None
        self.session = None
        self.sink = None
        self.classifier = None
        self.generation = 0
        self.hits = 0
        self.ready = False
        self.last_sample = 0.0
        self.last_preview = 0.0
        self.watchdog = QTimer(self)
        self.watchdog.setSingleShot(True)
        self.watchdog.setInterval(10000)
        self.watchdog.timeout.connect(self._no_frames)

    def start(self):
        self.stop()
        app = QApplication.instance()
        permission = QCameraPermission()
        state = app.checkPermission(permission)
        if state == Qt.PermissionStatus.Undetermined:
            generation = self.generation
            self.status.emit("Келушіні байқау үшін жүйенің камераға рұқсатын күтіп тұрмыз.")
            app.requestPermission(permission, self, lambda *_: self._after_permission(generation))
        else:
            self._after_permission(self.generation)

    def _after_permission(self, generation: int):
        if self.generation != generation:
            return
        if QApplication.instance().checkPermission(QCameraPermission()) != Qt.PermissionStatus.Granted:
            self._fail("Жүйе камераға рұқсат бермеді. Кіру тәсілін қолмен таңдауға болады.")
            return
        devices = QMediaDevices.videoInputs()
        if not devices:
            self._fail("Камера табылмады. Кіру тәсілін қолмен таңдаңыз.")
            return
        try:
            import cv2
            if self.classifier is None:
                model = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
                self.classifier = cv2.CascadeClassifier(str(model))
            if self.classifier.empty():
                raise RuntimeError("Missing classifier")
        except (ImportError, OSError, RuntimeError, AttributeError):
            self._fail("Келушіні байқау моделі ашылмады. Кіру тәсілін қолмен таңдаңыз.")
            return
        device = QMediaDevices.defaultVideoInput()
        if device.isNull() or "virtual" in device.description().casefold():
            device = next((d for d in devices if "virtual" not in d.description().casefold()), devices[0])
        self.camera = QCamera(device, self)
        self.session = QMediaCaptureSession(self)
        self.sink = QVideoSink(self)
        self.session.setCamera(self.camera)
        self.session.setVideoSink(self.sink)
        self.camera.errorOccurred.connect(self._camera_error)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.status.emit(f"{device.description()} қосылып жатыр…")
        self.watchdog.start()
        self.camera.start()

    @Slot(QCamera.Error, str)
    def _camera_error(self, _error, _detail):
        if self.sender() == self.camera:
            self._fail("Камераны ашу мүмкін болмады. Камераны басқа бағдарлама қолданып тұрғанын тексеріңіз.")

    def _has_face(self, image: QImage) -> bool:
        import cv2
        import numpy as np

        scaled = image.scaledToWidth(320, Qt.TransformationMode.FastTransformation)
        gray = scaled.convertToFormat(QImage.Format.Format_Grayscale8)
        pixels = np.frombuffer(gray.constBits(), np.uint8).reshape(gray.height(), gray.bytesPerLine())
        faces = self.classifier.detectMultiScale(
            cv2.equalizeHist(pixels[:, :gray.width()]), scaleFactor=1.15, minNeighbors=5, minSize=(28, 28)
        )
        return len(faces) > 0

    @Slot(QVideoFrame)
    def _on_frame(self, frame: QVideoFrame):
        now = time.monotonic()
        if self.sink is None or self.sender() != self.sink or not frame.isValid():
            return
        if now - self.last_preview < 1 / 15:
            return
        image = frame.toImage()
        if image.isNull():
            return
        self.last_preview = now
        self.preview_frame.emit(image)
        self.watchdog.start()
        first = not self.ready
        self.ready = True
        if not first and now - self.last_sample < 0.35:
            return
        self.last_sample = now
        try:
            visible = self._has_face(image)
        except Exception:
            self._fail("Бейнені талдау мүмкін болмады. Кіру тәсілін қолмен таңдаңыз.")
            return
        if visible and self.hits == 0:
            self.status.emit("Жүзіңіз көрінді. Камераға бір сәт қарап тұрыңыз.")
        elif not visible and (first or self.hits):
            self.status.emit("Жүзіңіз толық көрінетіндей камераға қараңыз.")
        self._observe(visible)

    def _observe(self, visible: bool):
        self.hits = self.hits + 1 if visible else 0
        if self.hits >= 3:
            self.stop()
            self.arrived.emit()

    def _fail(self, message: str):
        self.stop()
        self.failed.emit(message)

    def _no_frames(self):
        if self.ready:
            self._fail("Камерадан бейне келуі тоқтады. Күту режимін қайта қосуға немесе кіру тәсілін таңдауға болады.")
        else:
            self._fail("Камерадан бейне келмеді. Құрылғыны тексеріңіз немесе кіру тәсілін таңдаңыз.")

    def stop(self):
        self.generation += 1
        self.watchdog.stop()
        self.hits = 0
        self.ready = False
        self.last_sample = 0.0
        self.last_preview = 0.0
        camera, session, sink = self.camera, self.session, self.sink
        self.camera = self.session = self.sink = None
        self.preview_cleared.emit()
        if camera:
            camera.stop()
            session.setCamera(None)
            session.setVideoSink(None)
            sink.deleteLater()
            session.deleteLater()
            camera.deleteLater()
