"""Inspect a catalog-trained model on a visitor's message or labelled examples."""

from __future__ import annotations

import re
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QTabWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .ai import AIAnalysis, LocalPhraseAI, UNDETERMINED
from .models import Phrase, PhraseStore
from .screens import BaseScreen
from .widgets import Button, PageTitle, SoftPanel


# Reference labels are independent of the trained model's predictions.
CHECK_SETS = {
    "Қызмет алу": (
        ("Қабылдауға талон іздеп жүрмін.", "ЦОН"),
        ("Бүгін қызмет ақысын төлеуге келдім.", "Касса"),
        ("Банктен анықтама сұрасам бола ма?", "Банк"),
    ),
    "Сөйлесу": (
        ("Қызметкердің көмегі қажет болып тұр.", "Көмек"),
        ("Жауабыңызды қайталаңыз, өтінемін.", "Жалпы"),
        ("Емханадағы маманның кабинеті нешінші қабатта?", "Медицина"),
    ),
    "Тану шегі": (
        ("Кезек нөмірін бересіз бе?", "ЦОН"),
        ("Кино бүгін нешеде басталады?", UNDETERMINED),
        ("Маған керек.", UNDETERMINED),
    ),
}


@dataclass(frozen=True)
class CheckResult:
    group: str
    message: str
    expected: str
    analysis: AIAnalysis

    @property
    def matched(self) -> bool:
        if self.expected == UNDETERMINED:
            return self.analysis.recommendation is None
        return self.analysis.recommendation is not None and self.analysis.category == self.expected


def _sentence_key(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\w+", text.casefold()))


def evaluate_catalog(phrases: list[Phrase]) -> tuple[list[CheckResult], int]:
    held_out = {_sentence_key(message) for group in CHECK_SETS.values() for message, _ in group}
    training = [phrase for phrase in phrases if _sentence_key(phrase.text) not in held_out]
    model = LocalPhraseAI(training)
    rows = [CheckResult(group, message, expected, model.analyze(message))
            for group, cases in CHECK_SETS.items() for message, expected in cases]
    return rows, len(model.phrases)


def _label(text: str = "", style: str = "body") -> QLabel:
    label = QLabel(text)
    label.setObjectName(style)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class AILabScreen(BaseScreen):
    text_requested = Signal(str)

    def __init__(self, store: PhraseStore):
        super().__init__()
        self.store = store
        self.suggestion: Phrase | None = None
        self.body.addWidget(PageTitle("", "Хабарды ЖИ-мен талдау",
                                      "Хабарға сәйкес дайын фразаны тауып, жіберер алдында тексеріңіз."))
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Талдау режимдері")
        self.tabs.addTab(self._message_page(), "Өз хабарым")
        self.tabs.addTab(self._checks_page(), "Модельді тексеру")
        self.body.addWidget(self.tabs, 1)
        back = Button("Басты бетке оралу")
        back.clicked.connect(self.home_requested)
        self.add_footer(back)

    def _message_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        prompt = _label("Қызметкерге не айтқыңыз келеді?", "sectionTitle")
        layout.addWidget(prompt)
        row = QHBoxLayout()
        self.message = QLineEdit()
        self.message.setAccessibleName(prompt.text())
        self.message.setPlaceholderText("Мысалы, қабылдауға талон алғым келеді")
        self.message.setMaxLength(1000)
        self.message.returnPressed.connect(self.analyze_message)
        self.message.textChanged.connect(self._clear_result)
        row.addWidget(self.message, 1)
        self.analyze_button = Button("Фраза іздеу", True)
        self.analyze_button.clicked.connect(self.analyze_message)
        self.analyze_button.setEnabled(False)
        row.addWidget(self.analyze_button)
        layout.addLayout(row)

        panel = SoftPanel()
        details = QVBoxLayout(panel)
        details.setContentsMargins(18, 14, 18, 14)
        self.model_info = _label("", "small")
        details.addWidget(self.model_info)
        self.result = _label()
        self.result.setAccessibleName("ЖИ талдауы")
        details.addWidget(self.result)
        self.use_button = Button("Фразаны тексеруге өту")
        self.use_button.clicked.connect(self.use_suggestion)
        self.use_button.hide()
        details.addWidget(self.use_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(panel)
        layout.addWidget(_label("Байес моделі хабардағы сөздерді каталогтағы сөздермен салыстырады. "
                                "Пайыз таңдалған санаттың басқа санаттарға қатысты бағасын көрсетеді. "
                                "Сөздің өзгерген түрін немесе синонимін модель өткізіп алуы мүмкін.", "small"))
        layout.addStretch()
        return page

    def _checks_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.addWidget(_label("Үш топтағы хабарларды тексеру", "sectionTitle"))
        layout.addWidget(_label("Әр хабарға күтілетін санат алдын ала берілген. "
                                "Модель келуші айтатын фразалардан үйренеді. Сынақтағы сөйлемдер "
                                "оқыту деректерінен шығарылады.", "small"))
        row = QHBoxLayout()
        self.check_button = Button("9 хабарды тексеру", True)
        self.check_button.clicked.connect(self.run_checks)
        row.addWidget(self.check_button)
        self.score = _label()
        row.addWidget(self.score, 1)
        layout.addLayout(row)
        self.table = QTableWidget(0, 5)
        self.table.setAccessibleName("Топтар бойынша ЖИ нәтижелері")
        self.table.setHorizontalHeaderLabels(["Топ", "Хабар", "Күтілетін санат", "ЖИ санаты", "Нәтиже"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(220)
        self.table.hide()
        layout.addWidget(self.table, 1)
        return page

    def _clear_result(self):
        self.suggestion = None
        self.result.clear()
        self.use_button.hide()
        self.analyze_button.setEnabled(bool(self.message.text().strip()))

    def analyze_message(self):
        self._clear_result()
        if not self.message.text().strip():
            return
        model = LocalPhraseAI(self.store.all())
        self._show_catalog_size(model)
        analysis = model.analyze(self.message.text())
        self.suggestion = analysis.recommendation
        self.result.setText(analysis.summary())
        self.use_button.setVisible(self.suggestion is not None)

    def use_suggestion(self):
        if self.suggestion is None:
            return
        current = self.store.get(self.suggestion.phrase_id)
        if current != self.suggestion:
            self.analyze_message()
            return
        self.text_requested.emit(current.text)

    def run_checks(self):
        rows, training_size = evaluate_catalog(self.store.all())
        total_matched = sum(row.matched for row in rows)
        groups = []
        for name in CHECK_SETS:
            subset = [row for row in rows if row.group == name]
            groups.append(f"{name} {sum(row.matched for row in subset)}/{len(subset)}")
        self.score.setText(f"Сәйкес нәтиже · {total_matched}/{len(rows)}. Оқытуға алынған фраза · {training_size}.\n"
                           + "   ·   ".join(groups))
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            predicted = row.analysis.category
            if predicted == UNDETERMINED and row.analysis.recommendation is not None:
                predicted = f"«{predicted}»"
            values = (row.group, row.message, row.expected, predicted,
                      "Сәйкес" if row.matched else "Сәйкеспеді")
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(row.analysis.explanation if column == 3 else value)
                self.table.setItem(index, column, item)
        self.table.show()
        self.table.resizeRowsToContents()

    def _show_catalog_size(self, model: LocalPhraseAI):
        self.model_info.setText(f"Келуші хабарын талдауға алынған SQLite деректері · "
                                f"{len(model.phrases)} фраза, {len(model.categories)} санат")

    def showEvent(self, event):
        super().showEvent(event)
        if self.result.text():
            self.analyze_message()
        else:
            self._show_catalog_size(LocalPhraseAI(self.store.all()))
        if self.table.rowCount():
            self.run_checks()

    def reset(self):
        self.message.clear()
        self._clear_result()
        self.tabs.setCurrentIndex(0)
        self.score.clear()
        self.table.setRowCount(0)
        self.table.hide()
