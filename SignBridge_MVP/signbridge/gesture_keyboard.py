"""Kazakh name entry by pointing at on-screen letters."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QProgressBar, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from .camera import CameraPreview
from .gestures import StableSelection
from .theme import COLORS


LETTERS = "АӘБВГҒДЕЁЖЗИЙКҚЛМНҢОӨПРСТУҰҮФХҺЦЧШЩЪЫІЬЭЮЯ"
KEYS = (*LETTERS, "-", "Бос орын", "Өшіру", "Дайын")
COLUMNS = 8
ROWS = (len(KEYS) + COLUMNS - 1) // COLUMNS


def pointed_key(position, keys=KEYS):
    if position is None:
        return None
    # Map the reachable middle part of the camera frame to the whole keyboard.
    x = (position[0] - 0.10) / 0.80
    y = (position[1] - 0.12) / 0.66
    if not 0 <= x < 1 or not 0 <= y < 1:
        return None
    index = int(y * ROWS) * COLUMNS + int(x * COLUMNS)
    return keys[index] if index < len(keys) else None


class GestureNameInput(QWidget):
    text_changed = Signal(str)
    accepted = Signal(str)

    def __init__(self, parent=None, *, for_message=False):
        super().__init__(parent)
        self.for_message = for_message
        self.key_order = (*KEYS[:-2], ".", "?", *KEYS[-2:]) if for_message else KEYS
        self.text = ""
        self.selection = StableSelection(hold=0.45 if for_message else 0.85)
        self.highlighted = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        help_text = QLabel(
            "Камераны қосыңыз. Сұқ саусағыңызды тік көтеріп, қолыңызды жылжытыңыз. "
            "Қажетті әріп ерекшеленгенде төмендегі жолақ толғанша кідіріңіз. "
            "Әріпті қайталау үшін қолды бір сәт түсіріңіз. Соңында «Дайын» ұяшығын таңдаңыз."
        )
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        content = QHBoxLayout()
        self.camera_preview = CameraPreview(spelling=True)
        content.addWidget(self.camera_preview, 1)
        keyboard = QWidget()
        keyboard.setStyleSheet(
            f"QToolButton {{background: {COLORS['white']}; color: {COLORS['text']}; border: 1px solid {COLORS['border']}; "
            "padding: 2px; border-radius: 6px; font-size: 15px; font-weight: 600;}"
            f"QToolButton:hover {{border-color: {COLORS['primary']};}}"
            f"QToolButton:focus {{border: 2px solid {COLORS['primary']};}}"
            f"QToolButton[pointed=true] {{background: {COLORS['primary']}; color: {COLORS['white']};}}"
        )
        grid = QGridLayout(keyboard)
        grid.setContentsMargins(2, 2, 2, 2)
        grid.setSpacing(3)
        self.keys = {}
        for index, key in enumerate(self.key_order):
            button = QToolButton()
            button.setText({"Бос орын": "␣", "Өшіру": "⌫", "Дайын": "✓"}.get(key, key))
            button.setAccessibleName(key)
            button.setToolTip(key)
            button.setMinimumSize(29, 28)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            button.clicked.connect(lambda checked=False, value=key: self._enter(value))
            self.keys[key] = button
            grid.addWidget(button, index // COLUMNS, index % COLUMNS)
        content.addWidget(keyboard, 1)
        layout.addLayout(content, 1)
        self.feedback = QLabel("Әріпті таңдаңыз.  ␣  Бос орын     ⌫  Өшіру     ✓  Дайын")
        self.feedback.setWordWrap(True)
        feedback_row = QHBoxLayout()
        feedback_row.addWidget(self.feedback, 1)
        self.speed = QComboBox()
        self.speed.setAccessibleName("Әріпті таңдау кідірісі")
        self.speed.addItem("Әріпке 0,45 секунд", 0.45)
        self.speed.addItem("Әріпке 0,85 секунд", 0.85)
        self.speed.setCurrentIndex(0 if for_message else 1)
        self.speed.currentIndexChanged.connect(self._change_speed)
        feedback_row.addWidget(self.speed)
        layout.addLayout(feedback_row)
        self.progress = QProgressBar()
        self.progress.setAccessibleName("Әріпті таңдау барысы")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        self.camera_preview.pointer_read.connect(self._point)

    def _change_speed(self):
        held = self.selection.latched
        self.selection = StableSelection(hold=self.speed.currentData())
        self.selection.latched = held

    @Slot(object, float)
    def _point(self, position, timestamp):
        target = pointed_key(position, self.key_order)
        selected = self.selection.update(target, timestamp)
        if self.highlighted != target:
            for key in (self.highlighted, target):
                if key:
                    button = self.keys[key]
                    button.setProperty("pointed", key == target)
                    button.style().unpolish(button)
                    button.style().polish(button)
                    button.update()
            self.highlighted = target
        if target:
            progress = min(100, int(100 * (timestamp - self.selection.since) / self.selection.hold))
            self.feedback.setText(f"Таңдалған ұяшық · {target}")
        else:
            progress = 0
            self.feedback.setText("Әріпті таңдаңыз.  ␣  Бос орын     ⌫  Өшіру     ✓  Дайын")
        self.progress.setValue(progress)
        if selected is not None:
            self._enter(selected)

    def _enter(self, key):
        if key == "Дайын":
            if self.text.strip():
                self.stop()
                self.accepted.emit(self.text.strip())
            return
        if key == "Өшіру":
            new_text = self.text[:-1]
        else:
            char = " " if key == "Бос орын" else key
            if self.for_message and self.text.strip() and self.text.rstrip()[-1] not in ".?!":
                char = char.lower()
            elif not self.for_message and self.text and self.text[-1] not in " -":
                char = char.lower()
            new_text = (self.text + char)[:2000 if self.for_message else 80]
        if new_text != self.text:
            self.text = new_text
            self.text_changed.emit(new_text)

    def set_text(self, text):
        self.text = text

    def stop(self):
        self.selection.reset()
        self.camera_preview.stop()

    def reset(self):
        self.stop()
        self.set_text("")

    def hideEvent(self, event):
        self.selection.reset()
        super().hideEvent(event)


class SpellingDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("gestureSpelling")
        self.setStyleSheet(f"QDialog#gestureSpelling {{ background: {COLORS['surface']}; }}")
        self.setWindowTitle("Қазақша мәтінді саусақпен әріптеу")
        self.resize(850, 490)
        self.message = ""
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Хабарға қосылатын мәтін"))
        draft = QLineEdit()
        draft.setAccessibleName("Әріптелген мәтін")
        draft.setMaxLength(2000)
        layout.addWidget(draft)
        self.keyboard = GestureNameInput(for_message=True)
        self.keyboard.text_changed.connect(draft.setText)
        draft.textChanged.connect(self.keyboard.set_text)
        self.keyboard.accepted.connect(self._accept_text)
        layout.addWidget(self.keyboard, 1)
        controls = QDialogButtonBox()
        add = controls.addButton("Мәтінге қосу", QDialogButtonBox.AcceptRole)
        add.setEnabled(False)
        draft.textChanged.connect(lambda value: add.setEnabled(bool(value.strip())))
        controls.accepted.connect(lambda: self._accept_text(draft.text()))
        controls.addButton("Болдырмау", QDialogButtonBox.RejectRole)
        controls.rejected.connect(self.reject)
        layout.addWidget(controls)

    def _accept_text(self, text):
        self.message = text.strip()
        if self.message:
            self.accept()

    def done(self, result):
        self.keyboard.stop()
        super().done(result)
