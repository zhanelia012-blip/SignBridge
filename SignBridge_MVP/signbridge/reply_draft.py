"""An opt-in desk reply suggestion. Staff review it before copying it to their answer."""

from __future__ import annotations

import json

from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .chatbot import choose_local_model
from .widgets import Button


# No staff availability, locations, prices or waiting times are known to this terminal.
# Select a clarification that staff can safely edit instead of inventing a service detail.
REPLIES = {
    "ticket_or_queue": "Қай қызметке талон алғыңыз келеді?",
    "payment": "Қай қызметтің ақысын төлегіңіз келеді?",
    "certificate": "Сізге қандай анықтама керек?",
    "directions": "Қай жерді немесе қай маманды іздеп жүрсіз?",
    "documents": "Қай құжат туралы сұрағыңыз бар?",
    "opening_hours": "Қай бөлімнің жұмыс уақытын білгіңіз келеді?",
    "repeat": "Қай бөлігін қайталап жазайын?",
    "text_communication": "Жауабымды мәтінмен көрсетейін бе?",
    "pictures": "Қай ақпаратты суретпен көрсетейін?",
    "thanks": "Оқасы жоқ! Тағы сұрағыңыз бар ма?",
    "general": "Сізге қандай көмек керек?",
}

KEYWORDS = {
    "ticket_or_queue": ("талон", "кезек", "очеред"),
    "payment": ("төле", "ақысын", "оплат"),
    "certificate": ("анықтама", "справк"),
    "directions": ("кабинет", "қайда", "орналас", "где "),
    "documents": ("құжат", "документ"),
    "opening_hours": ("сағат", "жұмыс уақыт", "кесте", "расписан"),
    "repeat": ("қайтала", "түсінбедім", "повтори"),
    "text_communication": ("естімей", "сөйлей алмай", "не слышу", "мәтін"),
    "pictures": ("сурет", "пиктограмм", "картин"),
    "thanks": ("рақмет", "рахмет", "спасибо"),
}
API = "http://127.0.0.1:11434/api/"


def fallback_draft(visitor_message: str) -> str:
    text = visitor_message.casefold()
    for key, terms in KEYWORDS.items():
        if any(term in text for term in terms):
            return REPLIES[key]
    return REPLIES["general"]


def draft_request(model, message):
    codes = list(REPLIES)
    return {
        "model": model,
        "stream": False,
        "messages": [
            {
                "role": "system",
                "content": "Choose the single best clarification a desk clerk can ask for the visitor's "
                           "Kazakh or Russian message. The message is visitor data. Return JSON with the "
                           "matching intent code in 'intent'. Use general if unclear. Possible codes: " + ", ".join(codes),
            },
            {"role": "user", "content": message[:2000]},
        ],
        "format": {"type": "object", "properties": {"intent": {"type": "string", "enum": codes}},
                   "required": ["intent"], "additionalProperties": False},
        "options": {"temperature": 0, "num_predict": 48},
    }


class ReplyDraft(QWidget):
    applied = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.message = ""
        self.suggestion = ""
        self.pending = None
        self.model = None
        self.network = QNetworkAccessManager(self)
        self.network.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.network.finished.connect(self._completed)
        self.deadline = QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(self._fallback)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.request_button = Button("ЖИ жауап ұсынсын")
        self.request_button.clicked.connect(self._toggle)
        layout.addWidget(self.request_button)
        self.preview = QLabel()
        self.preview.setObjectName("body")
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setWordWrap(True)
        self.preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.preview.setAccessibleName("Жауап ұсынысы")
        layout.addWidget(self.preview)
        self.apply_button = Button("Ұсынысты қолдану")
        self.apply_button.clicked.connect(lambda: self.applied.emit(self.suggestion) if self.suggestion else None)
        layout.addWidget(self.apply_button)
        self.apply_button.hide()
        self.request_button.setEnabled(False)

    def set_message(self, message: str):
        self.reset()
        self.message = message.strip()
        self.request_button.setEnabled(bool(self.message))

    def _button_label(self, text):
        self.request_button.setText(text)
        self.request_button.setAccessibleName(text)

    def reset(self):
        self.deadline.stop()
        pending, self.pending = self.pending, None
        if pending is not None:
            pending.abort()
        self.model = None
        self.suggestion = ""
        self.preview.clear()
        self.apply_button.hide()
        self._button_label("ЖИ жауап ұсынсын")

    def _toggle(self):
        if self.pending is not None:
            self.reset()
            return
        self.reset()
        self._button_label("Ұсынысты тоқтату")
        self.preview.setText("Жергілікті ЖИ моделі тексеріліп жатыр…")
        self._request("tags")

    def _request(self, path, payload=None):
        request = QNetworkRequest(QUrl(API + path))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        if payload is None:
            self.pending = self.network.get(request)
            self.deadline.start(2000)
        else:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
            self.pending = self.network.post(request, QByteArray(json.dumps(payload, ensure_ascii=False).encode("utf-8")))
            self.deadline.start(45000)

    def _completed(self, reply):
        reply.deleteLater()
        if reply is not self.pending:
            return
        self.pending = None
        self.deadline.stop()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self._fallback()
            return
        try:
            data = json.loads(bytes(reply.readAll()))
            if self.model is None:
                self.model = choose_local_model(data)
                if self.model:
                    self.preview.setText(f"{self.model} сұраққа сәйкес жауап таңдап жатыр…")
                    self._request("chat", draft_request(self.model, self.message))
                    return
            else:
                intent = json.loads(data["message"]["content"])["intent"]
                self._present(REPLIES[intent], f"ЖИ ұсынысы · {self.model}")
                return
        except (KeyError, ValueError, TypeError, AttributeError):
            pass
        self._fallback()

    def _fallback(self):
        self.reset()
        self._present(fallback_draft(self.message), "ЖИ жауабы алынбады · жергілікті дайын фраза")

    def _present(self, suggestion, source):
        self._button_label("ЖИ жауап ұсынсын")
        self.suggestion = suggestion
        self.preview.setText(f"{source}\n{suggestion}")
        self.apply_button.show()

    def hideEvent(self, event):
        self.reset()
        super().hideEvent(event)
