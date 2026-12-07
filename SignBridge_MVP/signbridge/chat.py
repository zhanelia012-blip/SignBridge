from __future__ import annotations

import json

from PySide6.QtCore import QByteArray, QTimer, QUrl, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QTextEdit

from .chatbot import catalog_answer, chat_payload, choose_local_model, prepared_answer
from .models import PhraseStore
from .screens import BaseScreen
from .widgets import Button, PageTitle, SoftPanel


OLLAMA_API = "http://127.0.0.1:11434/api"


class ChatScreen(BaseScreen):
    def __init__(self, store: PhraseStore):
        super().__init__()
        self.store = store
        self.history: list[dict[str, str]] = []
        self.keep_for_picture = False
        self.model: str | None = None
        self.pending: QNetworkReply | None = None
        self.network = QNetworkAccessManager(self)
        self.network.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.network.finished.connect(self._response)
        self.deadline = QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(self._use_catalog)

        self.body.addWidget(PageTitle(
            "SIGNBRIDGE", "ЖИ-ботпен сөйлесу",
            "Сұрақ қойыңыз немесе қызметкерге айтқыңыз келген ойды жазыңыз.",
        ))
        panel = SoftPanel()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(20, 16, 20, 16)
        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setAccessibleName("Чат тарихы")
        self.transcript.setPlaceholderText("Мысалы, «Камераны қалай қосамын?» немесе «Талонды қалай сұрасам болады?»")
        layout.addWidget(self.transcript, 1)
        self.status = QLabel()
        self.status.setObjectName("small")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.question = QLineEdit()
        self.question.setAccessibleName("Ботқа хабар жазу")
        self.question.setPlaceholderText("Хабарыңызды жазыңыз")
        self.question.setMaxLength(1500)
        self.question.returnPressed.connect(self.send)
        self.question.textChanged.connect(self._update_send)
        row.addWidget(self.question, 1)
        self.send_button = Button("Жіберу", True)
        self.send_button.clicked.connect(self.send)
        row.addWidget(self.send_button)
        layout.addLayout(row)
        self.body.addWidget(panel, 1)
        back = Button("Басты бетке оралу")
        back.clicked.connect(self.home_requested)
        clear = Button("Чатты тазалау")
        clear.clicked.connect(self.reset_chat)
        self.quick_reply = Button("Каталогтан жауап алу")
        self.quick_reply.clicked.connect(self._use_catalog)
        self.picture_button = Button("Жауапты суретпен көрсету")
        self.picture_button.clicked.connect(lambda: self.picture_requested.emit(self.history[-1]["content"]))
        self.add_footer(back, clear, self.quick_reply, self.picture_button)
        self.reset_chat()

    def _append(self, speaker: str, content: str):
        cursor = self.transcript.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.transcript.document().isEmpty():
            cursor.insertText("\n\n")
        cursor.insertText(f"{speaker}\n{content}")
        self.transcript.setTextCursor(cursor)
        self.transcript.ensureCursorVisible()

    def _update_send(self):
        self.send_button.setEnabled(bool(self.question.text().strip()) and self.pending is None)

    def _request(self, path: str, payload: dict | None = None):
        request = QNetworkRequest(QUrl(f"{OLLAMA_API}/{path}"))
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.ManualRedirectPolicy
        )
        if payload is None:
            self.pending = self.network.get(request)
            self.deadline.start(2000)
        else:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
            body = QByteArray(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            self.pending = self.network.post(request, body)
            self.deadline.start(90000)
        self._update_send()

    def send(self):
        message = self.question.text().strip()
        if not message or self.pending is not None:
            return
        self.question.clear()
        self._append("Сіз", message)
        self.history.append({"role": "user", "content": message})
        self.picture_button.setEnabled(False)
        prepared = prepared_answer(message, self.store.all())
        if prepared:
            self._finish("Офлайн көмекші · SignBridge", prepared)
            return
        self.status.setText("Компьютердегі Ollama моделі тексеріліп жатыр…")
        self.quick_reply.show()
        self._request("tags")

    def _response(self, reply: QNetworkReply):
        reply.deleteLater()
        if reply is not self.pending:
            return
        self.pending = None
        self.deadline.stop()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self._use_catalog()
            return
        try:
            data = json.loads(bytes(reply.readAll()))
        except (ValueError, UnicodeError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        if reply.url().path() == "/api/tags":
            self.model = choose_local_model(data)
            if self.model:
                self.status.setText(f"{self.model} жауап дайындап жатыр…")
                self._request("chat", chat_payload(self.model, self.history, self.store.all()))
                return
        else:
            message = data.get("message")
            if isinstance(message, dict):
                answer = message.get("content")
                if isinstance(answer, str) and answer.strip():
                    self._finish(f"ЖИ-бот · {self.model}", answer.strip())
                    return
        self._use_catalog()

    def _cancel(self):
        self.deadline.stop()
        reply = self.pending
        self.pending = None
        if reply is not None:
            reply.abort()

    def _use_catalog(self):
        self._cancel()
        if self.history and self.history[-1]["role"] == "user":
            answer = catalog_answer(self.history[-1]["content"], self.store.all())
            self._finish("Офлайн көмекші · фразалар каталогы", answer)

    def _finish(self, speaker: str, answer: str):
        self._append(speaker, answer)
        self.history.append({"role": "assistant", "content": answer})
        self.status.setText(speaker)
        self.quick_reply.hide()
        self.picture_button.setEnabled(True)
        self._update_send()
        self.question.setFocus()

    def reset_chat(self):
        self._cancel()
        self.history.clear()
        self.model = None
        self.question.clear()
        self.transcript.clear()
        self.status.setText("Чат осы компьютерде жұмыс істейді. Шыққан кезде хабарлар өшіріледі.")
        self.quick_reply.hide()
        self.picture_button.setEnabled(False)
        self.keep_for_picture = False
        self._update_send()

    def hideEvent(self, event):  # noqa: N802
        if self.keep_for_picture:
            self.keep_for_picture = False
        else:
            self.reset_chat()
        super().hideEvent(event)
