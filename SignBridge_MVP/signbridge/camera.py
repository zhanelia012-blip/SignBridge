from __future__ import annotations

from time import monotonic

from PySide6.QtCore import QCameraPermission, Qt, QTimer, Signal, Slot
from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QVideoFrame
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QApplication, QComboBox, QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget

from .gestures import GESTURES, GestureWorker, PersonalSigns, PhraseSelection
from .widgets import Button, SvgIllustration


class CameraPreview(QWidget):
    phrase_recognized = Signal(str)
    vocabulary_gesture = Signal(str)
    pointer_read = Signal(object, float)
    training_frame = Signal(object)

    def __init__(self, parent=None, *, spelling=False):
        super().__init__(parent)
        self.spelling = spelling
        self.teaching = False
        self.vocabulary_mode = False
        self.await_release = False
        self.release_since = None
        self.personal = PersonalSigns()
        self.reader = None
        self.selection = PhraseSelection()
        self.last_frame = 0.0
        self.camera: QCamera | None = None
        self.session: QMediaCaptureSession | None = None
        self.video: QVideoWidget | None = None
        self.pending_permission = False
        self.request_number = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.preview = QStackedWidget()
        self.preview.setMinimumHeight(160)
        placeholder = QWidget()
        placeholder_layout = QVBoxLayout(placeholder)
        placeholder_layout.setContentsMargins(0, 0, 0, 0)
        placeholder_layout.addWidget(SvgIllustration("illustration_sign_large.png", 280, 155), alignment=Qt.AlignCenter)
        self.preview.addWidget(placeholder)
        layout.addWidget(self.preview, 1)

        self.status = QLabel("Камера өшірулі.")
        self.status.setObjectName("small")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.recognition = QLabel()
        self.recognition.setObjectName("small")
        self.recognition.setWordWrap(True)
        self.recognition.setTextFormat(Qt.PlainText)
        self.recognition.hide()
        layout.addWidget(self.recognition)
        if not spelling:
            speed = QHBoxLayout()
            label = QLabel("Тану қарқыны")
            self.speed = QComboBox()
            self.speed.setAccessibleName(label.text())
            label.setBuddy(self.speed)
            self.speed.addItems(["Жылдам", "Баяу және мұқият"])
            self.speed.currentIndexChanged.connect(self._change_speed)
            speed.addWidget(label)
            speed.addWidget(self.speed, 1)
            layout.addLayout(speed)
        controls = QHBoxLayout()
        self.device_picker = QComboBox()
        self.device_picker.setAccessibleName("Камераны таңдау")
        self.device_picker.setToolTip("Камераны таңдау")
        controls.addWidget(self.device_picker, 1)
        self.button = Button("Камераны қосу")
        self.button.clicked.connect(self.toggle)
        controls.addWidget(self.button)
        layout.addLayout(controls)

        self.devices = QMediaDevices(self)
        self.devices.videoInputsChanged.connect(self._devices_changed)
        self.startup = QTimer(self)
        self.startup.setSingleShot(True)
        self.startup.setInterval(10000)
        self.startup.timeout.connect(lambda: self.stop(
            "Камерадан бейне келмеді. Камераның қақпағын, жүйе рұқсатын тексеріңіз немесе басқа камераны таңдаңыз."
        ))
        QApplication.instance().aboutToQuit.connect(self.stop)

    @Slot()
    def _devices_changed(self):
        if not self.isVisible():
            return
        selected = self.device_picker.currentData()
        devices = QMediaDevices.videoInputs()
        if self.camera and all(d.id() != self.camera.cameraDevice().id() for d in devices):
            self.stop("Камера ажыратылды. Қайта жалғаңыз немесе басқа камераны таңдаңыз.")
        self.device_picker.clear()
        for device in devices:
            self.device_picker.addItem(device.description(), bytes(device.id()))
        if not devices:
            self.device_picker.addItem("Камера табылмады")
            return
        default = QMediaDevices.defaultVideoInput()
        if "virtual" in default.description().casefold():
            default = next((d for d in devices if "virtual" not in d.description().casefold()), default)
        ids = [bytes(d.id()) for d in devices]
        preferred = selected if selected in ids else bytes(default.id())
        self.device_picker.setCurrentIndex(ids.index(preferred) if preferred in ids else 0)

    def _set_button(self, text):
        self.button.setText(text)
        self.button.setAccessibleName(text)

    def _change_speed(self, index):
        held = self.selection.latched
        self.selection = PhraseSelection(fast=index == 0)
        self.selection.latched = held

    def toggle(self):
        if self.camera or self.pending_permission:
            self.stop()
            return
        app = QApplication.instance()
        permission = QCameraPermission()
        state = app.checkPermission(permission)
        if state == Qt.PermissionStatus.Undetermined:
            self.pending_permission = True
            self.request_number += 1
            request = self.request_number
            self._set_button("Болдырмау")
            self.status.setText("Камераны пайдалануға рұқсат беріңіз.")
            app.requestPermission(permission, self, lambda *_: self._permission_result(request))
        elif state == Qt.PermissionStatus.Granted:
            self._open()
        else:
            self._denied()

    def _permission_result(self, request):
        if request != self.request_number or not self.pending_permission or not self.isVisible():
            return
        self.pending_permission = False
        if QApplication.instance().checkPermission(QCameraPermission()) == Qt.PermissionStatus.Granted:
            self._open()
        else:
            self._denied()

    def _denied(self):
        self.stop("Жүйе камераға кіруге рұқсат бермеді. Құпиялық баптауларынан камераға рұқсат беріп, қайта қосыңыз.")

    def _open(self):
        self._devices_changed()
        selected = self.device_picker.currentData()
        device = next((d for d in QMediaDevices.videoInputs() if bytes(d.id()) == selected), None)
        if device is None:
            self.stop("Камера табылмады. Камераны жалғап, қайта қосып көріңіз.")
            return
        self.camera = QCamera(device, self)
        formats = [fmt for fmt in device.videoFormats() if fmt.maxFrameRate() >= 24
                   and 640 <= fmt.resolution().width() <= 1280 and 480 <= fmt.resolution().height() <= 720]
        if formats:
            self.camera.setCameraFormat(min(formats, key=lambda fmt: (
                fmt.resolution().width(), -min(fmt.maxFrameRate(), 60))))
        self.session = QMediaCaptureSession(self)
        self.video = QVideoWidget()
        self.video.setAccessibleName("Камераның тікелей бейнесі")
        self.preview.addWidget(self.video)
        self.preview.setCurrentWidget(self.video)
        self.session.setCamera(self.camera)
        self.session.setVideoOutput(self.video)
        self.camera.errorOccurred.connect(self._error)
        self.camera.activeChanged.connect(self._active_changed)
        self.video.videoSink().videoFrameChanged.connect(self._frame)
        self.status.setText("Камера қосылып жатыр…")
        self._set_button("Камераны өшіру")
        self.device_picker.setEnabled(False)
        self.startup.start()
        self.camera.start()

    @Slot(QVideoFrame)
    def _frame(self, frame: QVideoFrame):
        if not self.video or self.sender() != self.video.videoSink() or not frame.isValid():
            return
        self._process_frame(frame)

    def _process_frame(self, frame: QVideoFrame):
        if self.startup.isActive():
            self.startup.stop()
            self.status.setText("Камера қосулы. Қолыңызды кадрға сыйғызыңыз.")
            self.recognition.setText("Ымды тану моделі жүктеліп жатыр…")
            self.recognition.show()
            self.reader = GestureWorker()
            self.reader.reading.connect(self._reading)
            self.reader.failed.connect(self._failure)
            self.reader.ready.connect(self._ready)
            self.reader.start()
        timestamp = monotonic()
        if self.reader and timestamp - self.last_frame >= 0.024:
            self.last_frame = timestamp
            image = frame.toImage()
            if not image.isNull():
                self.reader.submit(image, timestamp)

    @Slot()
    def _ready(self):
        if self.sender() == self.reader:
            self.recognition.setText("Қимылды күтіп тұр…")

    @Slot(str)
    def _failure(self, reason):
        if self.sender() == self.reader:
            self.reader.stop()
            self.reader = None
            self.recognition.setText("Ым тану іске қосылмады. Қайта қосып көріңіз немесе мәтінді теріңіз.")
            self.recognition.setToolTip(reason)

    @Slot(object)
    def _reading(self, reading):
        if self.sender() != self.reader or self.reader is None:
            return
        if self.spelling:
            self.pointer_read.emit(reading.fingertip, reading.timestamp)
            self.recognition.setText("Меңзер қосулы." if reading.fingertip else "Бір сұқ саусағыңызды жоғары көтеріңіз.")
            return
        if self.teaching:
            self.training_frame.emit(reading)
            self.recognition.setText("Өз қимылыңызды үйрету режимі.")
            return
        if self.await_release:
            if reading.features is not None:
                self.release_since = None
            elif self.release_since is None:
                self.release_since = reading.timestamp
            elif reading.timestamp - self.release_since >= 0.35:
                self.await_release = False
            self.recognition.setText("Хабар жазуды жалғастыру үшін қолыңызды кадрдан бір сәт алыңыз.")
            return
        if self.vocabulary_mode:
            gesture = reading.gesture
            selected = self.selection.update(gesture, reading.timestamp)
            if selected:
                self.vocabulary_gesture.emit(selected)
            if gesture in GESTURES:
                self.recognition.setText(f"{GESTURES[gesture][0]}  {GESTURES[gesture][1]}")
            else:
                self.recognition.setText("Сөздік кестесіндегі қимылды көрсетіңіз.")
            return
        if reading.gesture:
            _, pose, phrase = GESTURES[reading.gesture]
            text = f"{pose}  ·  {phrase}"
        else:
            phrase = self.personal.match(reading.features) if not reading.reserved else None
            if phrase:
                text = f"Өз қимылыңыз  ·  {phrase}"
            elif reading.features:
                text = "Қимыл танылмады. Қимылдар кестесіндегі белгіні көрсетіңіз немесе жаңа қимыл үйретіңіз."
            else:
                text = "Бір қолыңызды камераға көрсетіңіз."
        selected = self.selection.update(phrase, reading.timestamp)
        if selected:
            self.phrase_recognized.emit(selected)
        if phrase and self.selection.latched == phrase:
            text = f"Мәтінге қосылды · {phrase}"
        if self.recognition.text() != text:
            self.recognition.setText(text)

    def set_teaching(self, enabled):
        self.teaching = enabled
        self._reset_input_boundary()

    def set_vocabulary_mode(self, enabled):
        if self.vocabulary_mode == enabled:
            return
        self.vocabulary_mode = enabled
        self._reset_input_boundary()

    def _reset_input_boundary(self):
        self.selection.reset()
        self.await_release = not self.teaching and self.camera is not None
        self.release_since = None

    @Slot(QCamera.Error, str)
    def _error(self, _error, reason):
        if self.sender() == self.camera:
            self.stop(f"Камераны ашу мүмкін болмады. Жүйе рұқсатын тексеріп, қайта қосыңыз. {reason}")

    @Slot(bool)
    def _active_changed(self, active):
        if not active and self.sender() == self.camera:
            self.stop("Камера тоқтады. Қайта қосыңыз немесе басқа камераны таңдаңыз.")

    def stop(self, message="Камера өшірулі."):
        self.startup.stop()
        self.pending_permission = False
        self.request_number += 1
        if self.reader:
            self.reader.stop()
            self.reader = None
        self.selection.reset()
        self.await_release = False
        self.release_since = None
        self.last_frame = 0.0
        self.recognition.hide()
        self.recognition.setToolTip("")
        self.pointer_read.emit(None, monotonic())
        camera, session, video = self.camera, self.session, self.video
        self.camera = self.session = self.video = None
        if camera:
            camera.stop()
            session.setCamera(None)
            session.setVideoOutput(None)
            self.preview.setCurrentIndex(0)
            self.preview.removeWidget(video)
            video.deleteLater()
            session.deleteLater()
            camera.deleteLater()
        self.device_picker.setEnabled(True)
        self._set_button("Камераны қосу")
        self.status.setText(message)

    def showEvent(self, event):
        super().showEvent(event)
        self._devices_changed()

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)
