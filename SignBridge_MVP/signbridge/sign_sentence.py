"""Let the signer review a sentence before replacing the original glosses."""

import json
import re

from PySide6.QtCore import QByteArray, Qt, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .chatbot import choose_local_model
from .gesture_vocab import ENTRIES, VIDEO_GLOSSES, compose
from .widgets import Button


_LANGUAGES = {"Kazakh": "kk", "Russian": "ru", "English": "en"}
_WORDS = {}
for _entry in (*ENTRIES, *VIDEO_GLOSSES):
    if _entry.kind in {"subject", "verb", "object", "modifier"}:
        for _label in _entry.labels:
            _WORDS[_label.casefold()] = _entry
        if _entry.kind == "object":
            _WORDS.setdefault(_entry.key.split(".")[-1], _entry)

_QUESTIONS = (
    ("Кім?", "Кто?", "Who?"), ("Не?", "Что?", "What?"),
    ("Қайда?", "Где?", "Where?"), ("Қашан?", "Когда?", "When?"),
    ("Қанша?", "Сколько?", "How much?"), ("Қалай?", "Как?", "How?"),
    ("Қандай?", "Какой?", "What kind?"), ("Қайсы?", "Который?", "Which one?"),
    ("Қай жаққа?", "Куда?", "Where to?"), ("Не үшін?", "Зачем?", "What for?"),
)


def _where_question(phrase, language):
    for where in ("қайда", "где", "where"):
        if phrase.endswith(" " + where):
            noun = phrase.removesuffix(" " + where)
        elif phrase.startswith(where + " "):
            noun = phrase.removeprefix(where + " ")
        else:
            continue
        entry = _WORDS.get(noun)
        if entry and entry.kind == "object":
            word = entry.text(language)
            return {"kk": f"{word.capitalize()} қайда?", "ru": f"Где {word}?",
                    "en": f"Where is {word}?"}[language]
    return ""


def known_sentence(glosses, language):
    """Use the offline grammar only when all words and their roles are explicit."""
    phrase = glosses.casefold().strip().rstrip("?")
    for row in _QUESTIONS:
        if phrase in (item.casefold().rstrip("?") for item in row):
            return row[("kk", "ru", "en").index(language)]
    location = _where_question(phrase, language)
    if location:
        return location
    parts = [_WORDS.get(word) for word in glosses.casefold().split()]
    if not parts or None in parts:
        return ""
    roles = [entry.kind for entry in parts]
    verbs = [entry.key for entry in parts if entry.kind == "verb"]
    if roles.count("subject") != 1 or not (len(verbs) == 1 or (len(verbs) == 2 and "verb.want" in verbs)):
        return ""
    return compose(parts, language)


def _plausible_output(source, draft, language):
    words = set(re.findall(r"[^\W\d_]+", draft.casefold()))
    if not words:
        return False
    for source_word in source.casefold().split():
        entry = _WORDS.get(source_word)
        if entry and entry.kind == "object":
            term = entry.text(_LANGUAGES[language]).casefold().split()[-1]
            if not any(word.startswith(term[:min(4, len(term))]) for word in words):
                return False
    if language == "English":
        return not re.search("[а-яәіңғүұқөһё]", draft.casefold())
    if not re.search("[а-яәіңғүұқөһё]", draft.casefold()):
        return False
    if language == "Kazakh":
        if words & {"школа", "сегодня", "идти", "мне", "нужно", "нужна", "это", "что", "хочу", "в", "я"}:
            return False
    return True


class SentenceSuggestion(QWidget):
    applied = Signal(str)

    def __init__(self, editor, parent):
        super().__init__(parent)
        self.editor = editor
        self.reply = None
        self.network = QNetworkAccessManager(self)
        self.network.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.network.finished.connect(self._finished)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.language = QComboBox()
        for label, key in (("Қазақша", "Kazakh"), ("Русский", "Russian"), ("English", "English")):
            self.language.addItem(label, key)
        self.language.setAccessibleName("Сөйлем тілі")
        self.generate = Button("Сөйлем құрау")
        self.apply = Button("Осы сөйлемді қолдану")
        for button in (self.generate, self.apply):
            button.setAutoDefault(False)
        row.addWidget(self.language)
        row.addWidget(self.generate)
        row.addWidget(self.apply)
        layout.addLayout(row)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.preview)
        self.generate.clicked.connect(self._start)
        self.apply.clicked.connect(self._apply)
        self.editor.textChanged.connect(self.cancel)
        self.language.currentIndexChanged.connect(self.cancel)
        self.cancel()

    def _apply(self):
        text = self.preview.text().strip()
        if text and not self.apply.isHidden():
            self.editor.setText(text)
            self.applied.emit(_LANGUAGES[self.language.currentData()])

    def cancel(self):
        reply, self.reply = self.reply, None
        if reply is not None:
            reply.abort()
        self.preview.clear()
        self.apply.hide()
        self.generate.setEnabled(bool(self.editor.text().strip()))

    def _request(self, path, payload=None):
        request = QNetworkRequest(QUrl("http://127.0.0.1:11434/api/" + path))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setTransferTimeout(3000 if payload is None else 65000)
        if payload is None:
            self.reply = self.network.get(request)
        else:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
            self.reply = self.network.post(request, QByteArray(json.dumps(payload).encode("utf-8")))

    def _start(self):
        self.cancel()
        if not self.editor.text().strip():
            return
        sentence = known_sentence(self.editor.text(), _LANGUAGES[self.language.currentData()])
        if sentence:
            self.preview.setText(sentence)
            self.apply.show()
            return
        self.generate.setEnabled(False)
        self.preview.setText("Жергілікті ЖИ сөйлем ұсынып жатыр…")
        self._request("tags")

    def _finished(self, reply):
        reply.deleteLater()
        if reply is not self.reply:
            return
        self.reply = None
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise ValueError
            data = json.loads(bytes(reply.readAll()))
            if reply.url().path() == "/api/tags":
                model = choose_local_model(data)
                if not model:
                    raise ValueError
                lang = self.language.currentData()
                system = (
                    f"Convert the user's sequence of sign glosses into one short natural {lang} "
                    "sentence. Translate the meaning into that language. Preserve negation, people and "
                    "intent. Add only grammatical words. Do not add new facts or answer questions. "
                    "Return only the sentence, without quotes, labels or commentary."
                )
                self._request("chat", {"model": model, "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": self.editor.text().strip()[:1500]},
                ], "stream": False, "options": {"temperature": 0, "num_predict": 100}})
                return
            text = data["message"]["content"].strip()
            if _plausible_output(self.editor.text(), text, self.language.currentData()):
                self.preview.setText(text)
                self.apply.show()
            else:
                self.preview.setText("Ұсынылған сөйлем бастапқы сөздерге немесе хабар тіліне сәйкес келмеді. Мәтінді өзіңіз түзете аласыз.")
        except (ValueError, TypeError, AttributeError, KeyError):
            self.preview.setText("Сөйлем ұсынысы алынбады. Сөздерді қолмен түзетіңіз немесе Ollama-ны қосып, қайталаңыз.")
        self.generate.setEnabled(bool(self.editor.text().strip()))
