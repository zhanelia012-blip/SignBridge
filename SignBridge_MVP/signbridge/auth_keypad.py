from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import QGridLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from .gestures import StableSelection
from .theme import COLORS
from .widgets import Button


KEYS = ("1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "✓")


class PinPad(QWidget):
    key_pressed = Signal(str)

    def __init__(self, camera_slot):
        super().__init__()
        self.camera_slot = camera_slot
        self.camera = None
        self.stability = StableSelection(hold=.75)
        self.highlight = None
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        self.caption = QLabel("Экрандық пернетақта")
        self.caption.setWordWrap(True)
        body.addWidget(self.caption)
        self.grid = QGridLayout()
        self.grid.setSpacing(4)
        self.buttons = {}
        for index, key in enumerate(KEYS):
            button = QToolButton()
            button.setText(key)
            button.setAccessibleName({"✓": "Растау", "⌫": "Соңғы цифрды өшіру"}.get(key, key))
            button.setMinimumSize(53, 42)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # touch should keep the active PIN field
            button.clicked.connect(lambda _checked=False, k=key: self.key_pressed.emit(k))
            self.grid.addWidget(button, index // 3, index % 3)
            self.buttons[key] = button
        body.addLayout(self.grid)
        self.setStyleSheet(
            f"QToolButton {{background: {COLORS['white']}; color: {COLORS['text']}; border: 1px solid {COLORS['border']}; "
            "border-radius: 7px; font-size: 18px; font-weight: bold; padding: 4px;}"
            f"QToolButton:hover {{border-color: {COLORS['primary']};}}"
            f"QToolButton[pointed=true] {{background: {COLORS['primary']}; color: {COLORS['white']};}}"
        )
        self.hand_button = Button("PIN-кодты саусақпен таңдау")
        self.hand_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hand_button.clicked.connect(self.toggle_camera)
        body.addWidget(self.hand_button)
        body.addStretch()

    def _highlight(self, value):
        if self.highlight == value:
            return
        for key in (self.highlight, value):
            if key is not None:
                button = self.buttons[key]
                button.setProperty("pointed", key == value)
                button.style().unpolish(button)
                button.style().polish(button)
        self.highlight = value

    @Slot(object, float)
    def _point(self, position, timestamp):
        target = None
        if position is not None:
            x = (position[0] - .10) / .80
            y = (position[1] - .12) / .66
            if 0 <= x < 1 and 0 <= y < 1:
                target = KEYS[int(y * 4) * 3 + int(x * 3)]
        self._highlight(target)
        key = self.stability.update(target, timestamp)
        if key is not None:
            self.key_pressed.emit(key)

    def open_camera(self):
        if self.camera is None:
            from .camera import CameraPreview
            self.camera = CameraPreview(spelling=True)
            self.camera.preview.setMinimumHeight(80)
            self.camera.preview.setMaximumHeight(132)
            self.camera.pointer_read.connect(self._point)
            self.camera_slot.addWidget(self.camera)
        self.camera.show()
        self.caption.setText("Қажетті цифрды сұқ саусақпен нұсқап, бір сәт ұстап тұрыңыз. Соңында ✓ таңдаңыз.")
        self.hand_button.setText("Камераны жауып, цифрларды басу")
        self.hand_button.setAccessibleName(self.hand_button.text())
        self.camera.toggle()

    def toggle_camera(self):
        if self.camera is not None and not self.camera.isHidden():
            self.stop()
        else:
            self.open_camera()

    def stop(self):
        self.stability.reset()
        self._highlight(None)
        if self.camera is not None:
            self.camera.stop()
            self.camera.hide()
        self.caption.setText("Экрандық пернетақта")
        self.hand_button.setText("PIN-кодты саусақпен таңдау")
        self.hand_button.setAccessibleName(self.hand_button.text())
