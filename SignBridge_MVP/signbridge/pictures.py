from __future__ import annotations

import json

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QSizePolicy,
    QStackedWidget, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from .chatbot import choose_local_model
from .photo_cards import CARDS, find_photo
from .picture_art import grounded_scene, render_scene, scene_legend, scene_request, word_scene
from .screens import BaseScreen
from .theme import COLORS
from .widgets import Button, PageTitle


class PictureCanvas(QLabel):
    def __init__(self):
        super().__init__()
        self.image = None
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setMinimumHeight(145)
        self.setStyleSheet(f"background: {COLORS['soft']}; border-radius: 16px; color: {COLORS['muted']};")
        self.setText("Сурет осы жерде көрінеді")

    def show_image(self, image):
        self.image = image
        if image is None:
            self.setText("Сурет осы жерде көрінеді")
        else:
            self.setPixmap(QPixmap.fromImage(image).scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.image is not None:
            self.show_image(self.image)


class PictureScreen(BaseScreen):
    def __init__(self):
        super().__init__()
        self.body.setContentsMargins(28, 20, 28, 20)
        self.body.setSpacing(12)
        self.network = QNetworkAccessManager(self)
        self.network.setProxy(QNetworkProxy(QNetworkProxy.NoProxy))
        self.network.finished.connect(self._finished)
        self.pending = None
        self.deadline = QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(self._fallback)
        self.source_text = ""
        self.body.addWidget(PageTitle("КӨРНЕКІ БАЙЛАНЫС", "Мәтінді суретпен жеткізу",
                                     "Өз ойыңызды жазыңыз немесе төменнен дайын қажеттілікті таңдаңыз."))
        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setMaxLength(600)
        self.input.setPlaceholderText("Мысалы, «Су ішкім келеді» немесе «Ағаштың қасында мысық отыр»")
        self.input.setAccessibleName("Суретке айналдыратын мәтін")
        self.input.returnPressed.connect(self.generate)
        self.input.textChanged.connect(self._edited)
        row.addWidget(self.input, 1)
        self.generate_button = Button("Суретпен көрсету", True)
        self.generate_button.clicked.connect(self.generate)
        row.addWidget(self.generate_button)
        self.body.addLayout(row)
        self.views = QStackedWidget()
        self.gallery = self._gallery()
        self.views.addWidget(self.gallery)
        self.canvas = PictureCanvas()
        self.views.addWidget(self.canvas)
        self.body.addWidget(self.views, 1)
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.PlainText)
        self.caption.setWordWrap(True)
        self.caption.setObjectName("sectionTitle")
        self.body.addWidget(self.caption)
        self.legend = QLabel()
        self.legend.setTextFormat(Qt.PlainText)
        self.legend.setWordWrap(True)
        self.legend.setObjectName("body")
        self.body.addWidget(self.legend)
        self.status = QLabel()
        self.status.setObjectName("small")
        self.status.setWordWrap(True)
        self.body.addWidget(self.status)
        back = Button("Артқа")
        back.clicked.connect(self.home_requested)
        self.present = Button("Ірі суретпен көрсету")
        self.present.clicked.connect(self.show_large)
        self.choose_again = Button("Карточкаларды ашу")
        self.choose_again.clicked.connect(self.reset)
        self.add_footer(back, self.choose_again, self.present)
        self.reset()

    def _gallery(self):
        tabs = QTabWidget()
        tabs.setAccessibleName("Суретті карточкалар")
        for title, cards in (("Күнделікті қажеттіліктер", CARDS[:6]), ("Қызметтер мен мысалдар", CARDS[6:])):
            page = QWidget()
            page.setObjectName("pictureGallery")
            page.setStyleSheet(f"QWidget#pictureGallery {{background: {COLORS['soft']};}}")
            grid = QGridLayout(page)
            grid.setSpacing(8)
            for index, card in enumerate(cards):
                button = QToolButton()
                button.setText(card.title)
                button.setAccessibleName(card.phrase)
                button.setToolTip(card.phrase)
                button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
                button.setFocusPolicy(Qt.StrongFocus)
                button.setCursor(Qt.PointingHandCursor)
                button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
                button.setStyleSheet(
                    f"QToolButton {{background: {COLORS['white']}; color: {COLORS['text']}; "
                    f"border: 1px solid {COLORS['border']}; border-radius:12px; "
                    "padding:5px; font-size:16px; font-weight:600;} "
                    f"QToolButton:focus, QToolButton:hover {{border: 2px solid {COLORS['primary']}; "
                    f"background: {COLORS['blue_soft']};}}"
                )
                pic = QPixmap(str(card.path))
                if not pic.isNull():
                    thumb = pic.scaled(152, 85, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                    thumb = thumb.copy((thumb.width()-152)//2, (thumb.height()-85)//2, 152, 85)
                    button.setIcon(QIcon(thumb))
                    button.setIconSize(QSize(152, 85))
                button.clicked.connect(lambda checked=False, phrase=card.phrase: self.show_quick(phrase))
                grid.addWidget(button, index//3, index%3)
            tabs.addTab(page, title)
        return tabs

    def _abort(self):
        self.deadline.stop()
        reply, self.pending = self.pending, None
        if reply is not None:
            reply.abort()

    def _edited(self):
        self._abort()
        self.canvas.show_image(None)
        self.views.setCurrentWidget(self.gallery)
        self.caption.clear()
        self.caption.hide()
        self.legend.clear()
        self.legend.hide()
        self.source_text = ""
        self.present.setEnabled(False)
        self.present.hide()
        self.choose_again.hide()
        self.generate_button.setEnabled(bool(self.input.text().strip()))
        self.status.clear()
        self.status.hide()

    def reset(self):
        self._abort()
        self.input.clear()
        self.gallery.setCurrentIndex(0)
        self._edited()

    def _show(self, image, status, labels=""):
        self.views.setCurrentWidget(self.canvas)
        self.canvas.show_image(image)
        self.caption.setText(self.source_text)
        self.caption.show()
        self.legend.setText(labels)
        self.legend.setVisible(bool(labels))
        self.choose_again.show()
        self.present.show()
        self.present.setEnabled(image is not None)
        self.status.setText(status)
        self.status.setVisible(bool(status))

    def show_quick(self, text):
        self.input.setText(text)
        self.generate()

    def generate(self):
        text = self.input.text().strip()
        if not text:
            return
        self._abort()
        self.source_text = text
        photo = find_photo(text)
        if photo is not None:
            image = photo.image()
            if image is not None:
                self._show(image, "Дайын көрініс · " + photo.title)
                self.generate_button.setEnabled(True)
                return
        initial = word_scene(text)
        self._show(render_scene(initial) if initial else None, "Жергілікті ЖИ суретті құрастырып жатыр…",
                   scene_legend(initial))
        self.generate_button.setEnabled(False)
        self._request("tags")

    def _request(self, endpoint, payload=None):
        request = QNetworkRequest(QUrl("http://127.0.0.1:11434/api/" + endpoint))
        request.setAttribute(QNetworkRequest.RedirectPolicyAttribute, QNetworkRequest.ManualRedirectPolicy)
        if payload is None:
            self.pending = self.network.get(request)
            self.deadline.start(3000)
        else:
            request.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
            self.pending = self.network.post(request, QByteArray(json.dumps(payload, ensure_ascii=False).encode("utf-8")))
            self.deadline.start(90000)

    def _finished(self, reply):
        reply.deleteLater()
        if reply is not self.pending:
            return
        self.pending = None
        self.deadline.stop()
        if reply.error() == QNetworkReply.NoError:
            try:
                data = json.loads(bytes(reply.readAll()))
                if isinstance(data, dict) and reply.url().path().endswith("/tags"):
                    model = choose_local_model(data)
                    if model:
                        self._request("chat", scene_request(model, self.source_text))
                        return
                elif isinstance(data, dict):
                    output = data.get("message", {}).get("content", "")
                    generated = json.loads(output)
                    best = grounded_scene(self.source_text, generated)
                    image = render_scene(best)
                    if image is not None:
                        self._show(image, "ЖИ құрастырған сурет. Мағынасының дұрыстығын тексеріңіз."
                                   if best.get("from_model") else "Мәтіндегі таныс сөздердің белгілері көрсетілді.",
                                   scene_legend(best))
                        self.generate_button.setEnabled(True)
                        return
            except (TypeError, ValueError, AttributeError):
                pass
        self._fallback()

    def _fallback(self):
        self._abort()
        scene = word_scene(self.source_text)
        if scene:
            self._show(render_scene(scene), "Мәтіндегі таныс сөздердің белгілері көрсетілді.", scene_legend(scene))
        else:
            self._show(None, "Сәйкес белгі табылмады. Дайын карточканы таңдаңыз немесе Ollama іске қосылғанда қайта көріңіз.")
        self.generate_button.setEnabled(bool(self.input.text().strip()))

    def show_large(self):
        if self.canvas.image is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Көрнекі хабар")
        layout = QVBoxLayout(dialog)
        enlarged = PictureCanvas()
        enlarged.show_image(self.canvas.image)
        layout.addWidget(enlarged, 1)
        caption = QLabel(self.source_text)
        caption.setTextFormat(Qt.PlainText)
        caption.setWordWrap(True)
        caption.setAlignment(Qt.AlignCenter)
        caption.setStyleSheet("font-size: 32px; font-weight: 700;")
        layout.addWidget(caption)
        if self.legend.text():
            legend = QLabel(self.legend.text())
            legend.setTextFormat(Qt.PlainText)
            legend.setAlignment(Qt.AlignCenter)
            legend.setWordWrap(True)
            legend.setStyleSheet("font-size: 22px;")
            layout.addWidget(legend)
        back = Button("Жабу")
        back.clicked.connect(dialog.accept)
        layout.addWidget(back)
        dialog.showFullScreen()
        dialog.exec()

    def hideEvent(self, event):
        self.reset()
        super().hideEvent(event)
