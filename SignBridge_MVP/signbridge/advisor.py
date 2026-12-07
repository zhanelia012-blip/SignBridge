"""Interactive comparison of the communication channels offered by SignBridge."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QGridLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .decision import CHANNELS, CRITERIA, DEVICE_NAMES, PRIORITIES, PROFILES, assess_channels
from .screens import BaseScreen
from .text_size import text_size
from .widgets import Button, PageTitle, SoftPanel


ABILITY_LABELS = {
    "text": "Мәтін жаза аламын",
    "picture": "Суретті таңдай аламын",
    "sign": "Қол қимылын көрсете аламын",
    "voice": "Дауыспен айта аламын",
}


def _number(value):
    return f"{value:.2f}".replace(".", ",")


class AdvisorScreen(BaseScreen):
    mode_requested = Signal(str)

    def __init__(self):
        super().__init__()
        self.body.addWidget(PageTitle("", "Қай тәсіл маған ыңғайлы?",
                                      "Хабарыңызға сай тәсілді табу үшін өзіңізге ыңғайлы әрекеттер мен қолданатын құрылғыларды белгілеңіз."))
        choices = QHBoxLayout()
        self.abilities = {}
        self.devices = {}
        for title, labels, controls in (
            ("Мен орындай алатын әрекеттер", ABILITY_LABELS, self.abilities),
            ("Қолдана алатын құрылғылар", DEVICE_NAMES, self.devices),
        ):
            group = QGroupBox(title)
            layout = QGridLayout(group)
            for index, (key, label) in enumerate(labels.items()):
                check = QCheckBox(label)
                check.setAccessibleName(label)
                check.toggled.connect(self.refresh)
                layout.addWidget(check, index // 2, index % 2)
                controls[key] = check
            choices.addWidget(group, 2 if controls is self.abilities else 1)
        self.body.addLayout(choices)

        inputs = QGridLayout()
        self.message_kind = QComboBox()
        self.priority = QComboBox()
        for column, (prompt, control, values) in enumerate((
            ("Қандай хабар жеткізесіз?", self.message_kind, PROFILES),
            ("Сіз үшін не маңызды?", self.priority, PRIORITIES),
        )):
            label = QLabel(prompt)
            label.setBuddy(control)
            control.setAccessibleName(prompt)
            control.addItems(list(values))
            control.currentIndexChanged.connect(self.refresh)
            inputs.addWidget(label, 0, column)
            inputs.addWidget(control, 1, column)
        self.body.addLayout(inputs)

        panel = SoftPanel()
        result = QVBoxLayout(panel)
        result.setContentsMargins(20, 14, 20, 14)
        self.lead = QLabel()
        self.lead.setObjectName("sectionTitle")
        self.lead.setWordWrap(True)
        result.addWidget(self.lead)
        self.reason = QLabel()
        self.reason.setWordWrap(True)
        result.addWidget(self.reason)
        actions = QHBoxLayout()
        self.open_button = Button("Тәсілді ашу", True)
        self.open_button.clicked.connect(self.open_selection)
        actions.addWidget(self.open_button)
        back = Button("Басты бетке оралу")
        back.clicked.connect(self.home_requested)
        actions.addWidget(back)
        actions.addStretch(1)
        result.addLayout(actions)
        self.body.addWidget(panel)

        self.table = QTableWidget(len(CHANNELS), len(CRITERIA) + 2)
        self.table.setAccessibleName("Тәсілдердің салмақталған ұпайлары")
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for col in (0, self.table.columnCount() - 1):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.currentCellChanged.connect(self.update_selection)
        self.body.addWidget(self.table)
        text_size().changed.connect(self._fit_table)
        note = QLabel("Кестедегі басқа тәсілді де таңдай аласыз. Әр бағанда бастапқы ұпай (0–10) мен оның салмақталған үлесі көрсетілген. "
                      "Мысалы, 8 → 4,80 дегеніміз — 8 ұпайдың 60%-ы. Қорытынды ұпай осы үлестердің қосындысына тең (SAW әдісі). "
                      "Бастапқы ұпайлар SignBridge мүмкіндіктеріне берілген жобалық баға.")
        note.setObjectName("small")
        note.setWordWrap(True)
        self.body.addWidget(note)
        self.body.addStretch(1)
        self.reset()

    def reset(self):
        for controls, checked in ((self.abilities, True), (self.devices, False)):
            for check in controls.values():
                with QSignalBlocker(check):
                    check.setChecked(checked)
        for combo in (self.message_kind, self.priority):
            with QSignalBlocker(combo):
                combo.setCurrentIndex(0)
        self.refresh()
        self.scroll.verticalScrollBar().setValue(0)

    def refresh(self):
        priority = self.priority.currentText()
        weights = PRIORITIES[priority]
        self.results = assess_channels(
            self.message_kind.currentText(), priority,
            {key for key, check in self.abilities.items() if check.isChecked()},
            {key for key, check in self.devices.items() if check.isChecked()},
        )
        with QSignalBlocker(self.table):
            self.table.clearSpans()
            self.table.clearContents()
            headers = [f"{criterion}\n{weight:.0%}" for criterion, weight in zip(CRITERIA, weights)]
            self.table.setHorizontalHeaderLabels(["Тәсіл", *headers, "Қорытынды\n(0–10)"])
            for row, entry in enumerate(self.results):
                self.table.setItem(row, 0, QTableWidgetItem(CHANNELS[entry.mode]))
                if entry.score is None:
                    self.table.setSpan(row, 1, 1, len(CRITERIA))
                    self.table.setItem(row, 1, QTableWidgetItem(entry.reason))
                    total = "—"
                else:
                    for col, (rating, weight) in enumerate(zip(entry.ratings, weights), 1):
                        cell = QTableWidgetItem(f"{rating} → {_number(rating * weight)}")
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        self.table.setItem(row, col, cell)
                    total = _number(entry.score)
                item = QTableWidgetItem(total)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, self.table.columnCount() - 1, item)
            self.table.setCurrentCell(0, 0)
            self.table.selectRow(0)
            self._fit_table()
        best = self.results[0]
        if best.score is None:
            self.lead.setText("Қолжетімді тәсіл табылмады")
        else:
            winners = [CHANNELS[entry.mode] for entry in self.results if entry.score == best.score]
            self.lead.setText(f"Ұсыныс · {' / '.join(winners)} · {_number(best.score)} / 10")
        self.update_selection()

    def _fit_table(self):
        self.table.resizeRowsToContents()
        header_height = self.table.horizontalHeader().sizeHint().height()
        self.table.setFixedHeight(header_height + self.table.verticalHeader().length() +
                                  2 * self.table.frameWidth() + 4)

    def update_selection(self):
        row = self.table.currentRow()
        selected = self.results[row] if row >= 0 else None
        available = selected is not None and selected.score is not None
        self.open_button.setEnabled(available)
        action = f"Ашу · {CHANNELS[selected.mode]}" if available else "Тәсілді ашу"
        self.open_button.setText(action)
        self.open_button.setAccessibleName(action)
        if self.results[0].score is None:
            self.reason.setText("Қолдана алатын әрекетті белгілеңіз. Ымға камера, дауысқа микрофон қажет.")
        elif selected:
            self.reason.setText(f"{CHANNELS[selected.mode]}. {selected.reason}")

    def open_selection(self):
        row = self.table.currentRow()
        if row >= 0 and self.results[row].score is not None:
            self.mode_requested.emit(self.results[row].mode)
