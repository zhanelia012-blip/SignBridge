from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .theme import COLORS, METHOD_TINTS
from .text_size import text_size


ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "src" / "assets"


class Surface(QFrame):
    def __init__(self, object_name: str = "surfaceCard", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setStyleSheet(
            f"QFrame#{object_name} {{ background: {COLORS['surface']}; border: 1px solid {COLORS['border']}; border-radius: 20px; }}"
        )


class SoftPanel(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("softPanel")
        self.setStyleSheet(
            f"QFrame#softPanel {{ background: {COLORS['soft']}; border: 1px solid {COLORS['border']}; border-radius: 16px; }}"
        )


def scrollable_surface(surface):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    area.setWidget(surface)
    area.viewport().setAutoFillBackground(False)
    return area


class SvgIllustration(QLabel):
    def __init__(self, filename: str, width: int, height: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(width, height)
        path = ASSETS / filename
        if path.exists():
            pixmap = QPixmap(str(path))
            ratio = self.devicePixelRatioF()
            scaled = pixmap.scaled(round(width * ratio), round(height * ratio),
                                   Qt.KeepAspectRatio, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(ratio)
            self.setPixmap(scaled)
        self.setAlignment(Qt.AlignCenter)


class Button(QPushButton):
    def __init__(self, text: str, primary: bool = False, parent: QWidget | None = None):
        super().__init__(text, parent)
        if primary:
            self.setObjectName("primary")
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(text)


class TextSizeButton(Button):
    def __init__(self):
        super().__init__("")
        self.setCheckable(True)
        preference = text_size()
        self.clicked.connect(preference.set_large)
        preference.changed.connect(self._update)
        self._update(preference.large)

    def _update(self, large):
        self.setChecked(large)
        label = "Қалыпты мәтін" if large else "Мәтінді үлкейту"
        self.setText(label)
        self.setAccessibleName(label)


class Header(QWidget):
    staff_requested = Signal()

    def __init__(self, show_staff: bool = True, parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)

        mark = SvgIllustration("bridge_mark.png", 44, 44)
        row.addWidget(mark)
        logo = QLabel("SignBridge")
        logo.setStyleSheet(f"font-size: 24px; font-weight: 700; color: {COLORS['text']};")
        row.addWidget(logo)
        row.addStretch(1)
        language = QLabel("Қазақша")
        language.setAccessibleName("Интерфейс тілі · қазақша")
        language.setObjectName("small")
        row.addWidget(language)
        self.text_size_button = TextSizeButton()
        row.addWidget(self.text_size_button)
        if show_staff:
            staff = Button("Көмек сұрау")
            staff.clicked.connect(self.staff_requested)
            row.addWidget(staff)


def method_photo(filename: str, width: int, height: int) -> QPixmap:
    source = QPixmap(str(ASSETS / filename))
    if source.isNull():
        return source
    # Keep the raised fingertip in the picture when the square photo becomes a landscape tile.
    scale = max(width / source.width(), height / source.height())
    crop_w, crop_h = width / scale, height / scale
    offset_y = 0.26 if filename == "illustration_sign.png" else 0.5
    crop = QRectF((source.width() - crop_w) / 2, (source.height() - crop_h) * offset_y,
                  crop_w, crop_h)
    result = QPixmap(2 * width, 2 * height)
    result.setDevicePixelRatio(2)
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    bounds = QRectF(0, 0, width, height)
    path = QPainterPath()
    path.addRoundedRect(bounds, 12, 12)
    painter.setClipPath(path)
    painter.drawPixmap(bounds, source, crop)
    painter.end()
    return result


class MethodCard(QFrame):
    clicked = Signal(str)

    def __init__(self, mode: str, title: str, description: str, asset: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.mode = mode
        self.asset = asset
        self.photo_width = 0
        self.setObjectName("methodCard")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        self.setAccessibleDescription(description)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            f"QFrame#methodCard {{ background: {METHOD_TINTS[mode]}; border: 2px solid transparent; border-radius: 18px; }}"
            f"QFrame#methodCard:hover, QFrame#methodCard:focus {{ border: 2px solid {COLORS['primary']}; }}"
        )
        self.setMinimumSize(180, 224)
        self.setMaximumHeight(340)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 18)
        layout.setSpacing(8)
        self.photo = QLabel()
        self.photo.setAlignment(Qt.AlignCenter)
        self.photo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.photo.setFixedHeight(116)
        layout.addWidget(self.photo)
        layout.addSpacing(3)
        title_label = QLabel(title)
        title_label.setWordWrap(True)
        title_label.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {COLORS['text']};")
        layout.addWidget(title_label)
        description_label = QLabel(description)
        description_label.setWordWrap(True)
        description_label.setStyleSheet(f"font-size: 16px; color: {COLORS['muted']};")
        layout.addWidget(description_label)
        layout.addStretch(1)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        width = max(1, min(320, self.contentsRect().width() - 28))
        height = max(96, min(164, round(width / 1.65)))
        if width != self.photo_width:
            self.photo_width = width
            self.photo.setFixedHeight(height)
            self.photo.setPixmap(method_photo(self.asset, width, height))

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.mode)
        super().mousePressEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit(self.mode)
            event.accept()
            return
        super().keyPressEvent(event)


class Toast(QLabel):
    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setStyleSheet(
            f"background: {COLORS['blue_soft']}; color: {COLORS['text']}; padding: 12px 16px; border-radius: 12px;"
        )
        self.setWordWrap(True)


class PageTitle(QWidget):
    def __init__(self, eyebrow: str, title: str, subtitle: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        e = QLabel(eyebrow)
        e.setObjectName("eyebrow")
        if eyebrow:
            layout.addWidget(e)
        t = QLabel(title)
        t.setObjectName("title")
        layout.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setObjectName("body")
            s.setWordWrap(True)
            layout.addWidget(s)


class StepBar(QWidget):
    def __init__(self, active: int = 1, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        steps = [("01", "ЕНГІЗУ"), ("02", "РАСТАУ"), ("03", "ЖАУАП")]
        for index, (number, label) in enumerate(steps, start=1):
            item = QLabel(f"{number}  {label}")
            color = COLORS["primary"] if index <= active else COLORS["muted"]
            item.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 700;")
            layout.addWidget(item)
            if index != len(steps):
                dash = QLabel("/")
                dash.setStyleSheet(f"color: {COLORS['border']};")
                layout.addWidget(dash)
        layout.addStretch(1)
