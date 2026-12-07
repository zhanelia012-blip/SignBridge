"""Apply the terminal's large-text preference to Qt fonts and explicit pixel sizes."""

import re

from PySide6.QtCore import QEvent, QObject, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QWidget


def _larger_fonts(sheet):
    return re.sub(r"(font-size:\s*)(\d+)px", lambda m: f"{m[1]}{round(int(m[2]) * 1.25)}px", sheet)


class TextSize(QObject):
    changed = Signal(bool)

    def __init__(self, app):
        super().__init__(app)
        self.large = False
        self.normal_sheet = ""
        self.normal_font = QFont()
        app.aboutToQuit.connect(self._remove_filter)

    def _remove_filter(self):
        QApplication.instance().removeEventFilter(self)

    def set_large(self, enabled):
        if enabled == self.large:
            return
        app = QApplication.instance()
        if enabled:
            self.normal_sheet = app.styleSheet()
            self.normal_font = QFont(app.font())
            app.installEventFilter(self)
        else:
            self._remove_filter()
        self.large = enabled
        font = QFont(self.normal_font)
        if enabled:
            if font.pointSizeF() > 0:
                font.setPointSizeF(font.pointSizeF() * 1.25)
            elif font.pixelSize() > 0:
                font.setPixelSize(round(font.pixelSize() * 1.25))
        app.setFont(font)
        app.setStyleSheet(_larger_fonts(self.normal_sheet) if enabled else self.normal_sheet)
        for widget in app.allWidgets():
            self._style_widget(widget)
        self.changed.emit(enabled)

    def _style_widget(self, widget):
        # Some cards and label widgets define their own stylesheet, which takes
        # precedence over the app stylesheet. Keep the original for exact restoration.
        original = widget.property("normalTextStylesheet")
        if self.large and original is None:
            sheet = widget.styleSheet()
            if "font-size:" in sheet:
                widget.setProperty("normalTextStylesheet", sheet)
                widget.setStyleSheet(_larger_fonts(sheet))
        elif not self.large and original is not None:
            widget.setProperty("normalTextStylesheet", None)
            widget.setStyleSheet(original)

    def eventFilter(self, target, event):
        if self.large and event.type() == QEvent.Type.Show and isinstance(target, QWidget):
            self._style_widget(target)
        return False


def text_size():
    app = QApplication.instance()
    if not hasattr(app, "_signbridge_text_size"):
        app._signbridge_text_size = TextSize(app)
    return app._signbridge_text_size
