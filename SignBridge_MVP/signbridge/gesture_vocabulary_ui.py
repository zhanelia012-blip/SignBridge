"""A guided phrasebook controlled by the same poses as the live camera."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QTabWidget, QVBoxLayout, QWidget,
)

from .gesture_vocab import CODE_LENGTH, ENTRIES, LANGUAGES, compose, format_code, gesture_name, lookup, next_options, search
from .gestures import GESTURES
from .widgets import Button


_COPY = {
    "kk": {
        "title": "Ыммен сөйлем құрау", "language": "Хабар тілі", "gestures": "Қимылмен таңдау",
        "search": "Сөз іздеу", "find": "Сөзді үш тілдің бірінде жазыңыз",
        "instructions": "{size} сөз бен тіркес. Әр сөзге {length} қимыл көрсетіңіз. Бір қимылды қайталағанда қолыңызды сәл түсіріңіз.",
        "next": "{step}/{total} · Келесі қимыл", "choose": "Таңдау", "add": "Хабарға қосу",
        "no_match": "Сәйкес сөз табылмады.", "empty": "Таңдалған сөздерден осында сөйлем құралады.",
        "undo": "Кері қадам", "clear": "Тазарту", "use": "Мәтінді өңдеу", "back": "Жылдам ымдар",
        "unavailable": "Осы қадамда тізімдегі қимылдың бірін көрсетіңіз.",
    },
    "ru": {
        "title": "Предложение из жестов", "language": "Язык сообщения", "gestures": "Выбор жестами",
        "search": "Поиск слова", "find": "Введите слово на любом из трёх языков",
        "instructions": "{size} слов и фраз. Покажите {length} жеста для выбора слова. Перед повтором того же жеста ненадолго опустите руку.",
        "next": "{step}/{total} · Следующий жест", "choose": "Выбрать", "add": "Добавить",
        "no_match": "Совпадений нет.", "empty": "Здесь появится предложение из выбранных слов.",
        "undo": "Шаг назад", "clear": "Очистить", "use": "К редактированию", "back": "Быстрые жесты",
        "unavailable": "На этом шаге покажите один из жестов в списке.",
    },
    "en": {
        "title": "Build a sentence with gestures", "language": "Message language", "gestures": "Choose by gesture",
        "search": "Find a word", "find": "Search in any of the three languages",
        "instructions": "{size} words and phrases. Show {length} gestures to choose a word. Briefly lower your hand before repeating the same gesture.",
        "next": "{step}/{total} · Next gesture", "choose": "Choose", "add": "Add to message",
        "no_match": "No matches.", "empty": "Your sentence will appear here as you choose words.",
        "undo": "Undo", "clear": "Clear", "use": "Edit message", "back": "Quick gestures",
        "unavailable": "Show one of the gestures listed for this step.",
    },
}


def _label():
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    return label


def _button_text(button, text):
    button.setText(text)
    button.setAccessibleName(text)


class GestureVocabularyPanel(QWidget):
    committed = Signal(str)
    back_requested = Signal()
    title_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("gestureComposer")
        self.setAttribute(Qt.WA_StyledBackground)
        self.prefix = ()
        self.entries = []
        self.matches = []
        self._options = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        language_row = QHBoxLayout()
        self.language_label = _label()
        self.language_box = QComboBox()
        self.language_box.setObjectName("gestureLanguage")
        for key, label in LANGUAGES.items():
            self.language_box.addItem(label, key)
        self.language_label.setBuddy(self.language_box)
        language_row.addWidget(self.language_label)
        language_row.addWidget(self.language_box, 1)
        layout.addLayout(language_row)
        self.instructions = _label()
        self.instructions.setObjectName("small")
        layout.addWidget(self.instructions)

        self.tabs = QTabWidget()
        guided = QWidget()
        guide_layout = QVBoxLayout(guided)
        self.path = _label()
        guide_layout.addWidget(self.path)
        self.choices = QListWidget()
        self.choices.setObjectName("signVocabulary")
        self.choices.setWordWrap(True)
        self.choices.setMinimumHeight(148)
        self.choose_button = Button("")
        guide_layout.addWidget(self.choices)
        guide_layout.addWidget(self.choose_button)
        self.tabs.addTab(guided, "")

        browse = QWidget()
        find_layout = QVBoxLayout(browse)
        self.query = QLineEdit()
        self.results = QListWidget()
        self.results.setObjectName("signVocabulary")
        self.results.setWordWrap(True)
        self.results.setMinimumHeight(110)
        self.code_hint = _label()
        self.code_hint.setObjectName("small")
        self.add_button = Button("")
        for widget in (self.query, self.results, self.code_hint, self.add_button):
            find_layout.addWidget(widget)
        self.tabs.addTab(browse, "")
        layout.addWidget(self.tabs)

        self.sentence = _label()
        self.sentence.setObjectName("body")
        self.sentence.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.sentence)
        edit_actions = QHBoxLayout()
        self.undo_button = Button("")
        self.clear_button = Button("")
        edit_actions.addWidget(self.undo_button)
        edit_actions.addWidget(self.clear_button)
        layout.addLayout(edit_actions)
        finish_actions = QHBoxLayout()
        self.back_button = Button("")
        self.use_button = Button("", True)
        finish_actions.addWidget(self.back_button)
        finish_actions.addWidget(self.use_button)
        layout.addLayout(finish_actions)

        self.language_box.currentIndexChanged.connect(self._translate)
        self.choices.itemActivated.connect(self._choose_item)
        self.choose_button.clicked.connect(lambda: self._choose_item(self.choices.currentItem()))
        self.add_button.clicked.connect(self._add_search_result)
        self.results.itemActivated.connect(lambda _item: self._add_search_result())
        self.query.returnPressed.connect(self._add_search_result)
        self.results.currentRowChanged.connect(self._show_search_code)
        self.query.textChanged.connect(self._refresh_search)
        self.tabs.currentChanged.connect(self._change_tab)
        self.undo_button.clicked.connect(self.undo)
        self.clear_button.clicked.connect(self.clear)
        self.use_button.clicked.connect(self._use)
        self.back_button.clicked.connect(self.back_requested)
        self._translate()

    @property
    def language(self):
        return self.language_box.currentData()

    @property
    def title(self):
        return _COPY[self.language]["title"]

    def _translate(self):
        copy = _COPY[self.language]
        self.title_changed.emit(copy["title"])
        self.language_label.setText(copy["language"])
        self.language_box.setAccessibleName(copy["language"])
        self.instructions.setText(copy["instructions"].format(size=len(ENTRIES), length=CODE_LENGTH))
        self.tabs.setTabText(0, copy["gestures"])
        self.tabs.setTabText(1, copy["search"])
        self.choices.setAccessibleName(copy["gestures"])
        self.results.setAccessibleName(copy["search"])
        self.query.setAccessibleName(copy["search"])
        self.query.setPlaceholderText(copy["find"])
        for button, key in ((self.choose_button, "choose"), (self.add_button, "add"),
                            (self.undo_button, "undo"), (self.clear_button, "clear"),
                            (self.use_button, "use"), (self.back_button, "back")):
            _button_text(button, copy[key])
        self._refresh_choices()
        self._refresh_sentence()
        if self.tabs.currentIndex() == 1:
            self._refresh_search()

    def _refresh_choices(self):
        self.choices.clear()
        self._options = {opt.gesture: opt for opt in next_options(self.prefix, self.language)}
        for opt in self._options.values():
            pose = gesture_name(opt.gesture, self.language)
            item = QListWidgetItem(f"{GESTURES[opt.gesture][0]}   {pose}   →   {opt.label}")
            item.setData(Qt.UserRole, opt.gesture)
            self.choices.addItem(item)
        if self._options:
            self.choices.setCurrentRow(0)
        step = _COPY[self.language]["next"].format(step=len(self.prefix) + 1, total=CODE_LENGTH)
        path = "  ".join(GESTURES[g][0] for g in self.prefix)
        self.path.setText(f"{path}    {step}" if path else step)
        self.choose_button.setEnabled(bool(self._options))

    def _choose_item(self, item):
        if item is not None:
            self.select_gesture(item.data(Qt.UserRole))

    def select_gesture(self, gesture):
        if self.tabs.currentIndex() != 0:
            return
        if gesture not in self._options:
            self.path.setText(_COPY[self.language]["unavailable"])
            return
        self.prefix += (gesture,)
        entry = lookup(self.prefix)
        if entry is not None:
            self.entries.append(entry)
            self.prefix = ()
        self._refresh_choices()
        self._refresh_sentence()

    def _refresh_sentence(self):
        msg = compose(self.entries, self.language) if self.entries else ""
        self.sentence.setText(msg or _COPY[self.language]["empty"])
        self.use_button.setEnabled(bool(msg) and not self.prefix)
        self.undo_button.setEnabled(bool(self.entries or self.prefix))
        self.clear_button.setEnabled(bool(self.entries or self.prefix))

    def _change_tab(self):
        self.reset_prefix()
        if self.tabs.currentIndex() == 1:
            self._refresh_search()

    def _refresh_search(self):
        self.matches = search(self.query.text().strip(), self.language)
        self.results.clear()
        self.results.addItems([entry.text(self.language) for entry in self.matches])
        self.results.setCurrentRow(0 if self.matches else -1)
        self._show_search_code(self.results.currentRow())

    def _show_search_code(self, row):
        selected = 0 <= row < len(self.matches)
        self.add_button.setEnabled(selected)
        if selected:
            entry = self.matches[row]
            self.code_hint.setText(f"{entry.topic(self.language)}   ·   {format_code(entry.code, self.language)}")
        else:
            self.code_hint.setText(_COPY[self.language]["no_match"])

    def _add_search_result(self):
        row = self.results.currentRow()
        if 0 <= row < len(self.matches):
            self.entries.append(self.matches[row])
            self._refresh_sentence()

    def reset_prefix(self):
        self.prefix = ()
        self._refresh_choices()
        self._refresh_sentence()

    def undo(self):
        if self.prefix:
            self.prefix = self.prefix[:-1]
            self._refresh_choices()
        elif self.entries:
            self.entries.pop()
        self._refresh_sentence()

    def clear(self):
        self.entries.clear()
        self.reset_prefix()

    def reset_session(self):
        self.clear()
        self.tabs.setCurrentIndex(0)
        self.query.clear()
        self.language_box.setCurrentIndex(self.language_box.findData("kk"))

    def _use(self):
        if self.entries and not self.prefix:
            self.committed.emit(compose(self.entries, self.language))
            self.clear()
