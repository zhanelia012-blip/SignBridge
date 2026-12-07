"""A searchable guide to the labels actually supported by each recognizer."""

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QVBoxLayout

from .sign_video_model import MODEL_SPECS, load_labels
from .theme import COLORS
from .widgets import Button


_KRSL_CLIPS = "https://raw.githubusercontent.com/kurshakuz/krsl-recogniton/679ffe14184c6a374b2d8a3daeffabbe99e9bc6d/sign-prediction/spreadthesign-isolated-test"
_CLIP_LINKS = {
    ("ksl", "қай жаққа"): ("SpreadTheSign / KRSL", f"{_KRSL_CLIPS}/kuda/kuda.mp4"),
    ("ksl", "кім"): ("SpreadTheSign / KRSL", f"{_KRSL_CLIPS}/ktoq/ktoq.mp4"),
    ("asl", "computer"): ("WLASL", "https://huggingface.co/datasets/jherng/wlasl_reduced/resolve/main/videos/computer/12311.mp4"),
    ("rsl", "школа"): ("SLOVO", "https://huggingface.co/datasets/zavman/rsl-top100-slovo/resolve/main/videos/test/школа/fe17278e-1357-4800-b7b6-084458adb224.mp4"),
}

def _link(url, title):
    return f'<a href="{escape(url)}" style="color: {COLORS["primary_hover"]}">{escape(title)}</a>'


_FIGURE_CREDIT = _link("https://doi.org/10.3390/technologies14110744", "Kerimbayev, Beisov & Jotsov (2026)") + " · 1-суреттен қиылған үлгі"
_DATASET_CREDIT = _link("https://doi.org/10.5281/zenodo.22830162", "QazSL · Beisov, Jotsov & Kerimbayev (2026)") + " · Үлкейтілген дерекқор үлгісі"
_LICENSE = _link("https://creativecommons.org/licenses/by/4.0/", "CC BY 4.0")


def _normalized(text):
    return text.strip().casefold().replace("ё", "е")


class SignGuide(QDialog):
    def __init__(self, model_key, parent=None):
        super().__init__(parent)
        self.model_key = model_key
        self.alphabet = model_key == "ksl_alpha"
        self.chosen_label = ""
        self.exemplar_path = None
        self.labels = ()
        self.setObjectName("signGuide")
        self.setWindowTitle("Ым анықтамалығы")
        self.resize(640 if self.alphabet else 460, 510)
        layout = QVBoxLayout(self)
        heading = QLabel("Қазақ дактиль әліпбиі" if self.alphabet else MODEL_SPECS[model_key].title)
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Әріпті іздеу" if self.alphabet else "Сөзді іздеу")
        self.search.setAccessibleName(self.search.placeholderText())
        layout.addWidget(self.search)
        self.count_label = QLabel()
        self.count_label.setObjectName("small")
        layout.addWidget(self.count_label)
        content = QHBoxLayout()
        self.list = QListWidget()
        self.list.setObjectName("signVocabulary")
        self.list.setAccessibleName("Әріптер" if self.alphabet else "Модель танитын сөздер")
        content.addWidget(self.list, 1)
        layout.addLayout(content, 1)
        if self.alphabet:
            self.image = QLabel()
            self.image.setWordWrap(True)
            self.image.setAlignment(Qt.AlignCenter)
            self.image.setMinimumWidth(180)
            content.addWidget(self.image, 2)
            motion_note = QLabel("Сурет қолдың бір сәттегі қалпын көрсетеді. Мысалы, К мен Қ әріптерін ажыратуға қолдың қозғалысы да көмектеседі.")
            motion_note.setObjectName("small")
            motion_note.setWordWrap(True)
            layout.addWidget(motion_note)
        self.link = QLabel()
        self.link.setOpenExternalLinks(True)
        self.link.setWordWrap(True)
        self.link.setObjectName("small")
        self.link.hide()
        layout.addWidget(self.link)
        close = Button("Жабу")
        if self.alphabet:
            actions = QHBoxLayout()
            self.choose_button = Button("Осы белгіні енгізу", primary=True)
            self.choose_button.setEnabled(False)
            self.choose_button.setAutoDefault(False)
            self.choose_button.clicked.connect(self._choose_label)
            self.list.itemActivated.connect(lambda _item: self._choose_label())
            self.search.returnPressed.connect(self.list.setFocus)
            close.setAutoDefault(False)
            close.clicked.connect(self.reject)
            actions.addWidget(close)
            actions.addWidget(self.choose_button)
            layout.addLayout(actions)
        else:
            close.clicked.connect(self.accept)
            layout.addWidget(close)
        self.search.textChanged.connect(self._filter)
        self.list.currentTextChanged.connect(self._show_example)
        try:
            if self.alphabet:
                from .ksl_alphabet import ALPHABET, exemplar_path
                self.labels = tuple(ALPHABET)
                self.exemplar_path = exemplar_path
            else:
                background = MODEL_SPECS[model_key].background_id
                self.labels = sorted((word for index, word in enumerate(load_labels(model_key))
                                      if index != background), key=_normalized)
        except (ImportError, OSError, ValueError) as error:
            self.search.setEnabled(False)
            self.count_label.setText("Анықтамалық ашылмады. Модельдің сөздік файлдарын тексеріңіз.")
            self.count_label.setToolTip(str(error))
            return
        self._filter()
        self.search.setFocus()

    def _filter(self):
        normalize = str.casefold if self.alphabet else _normalized
        query = normalize(self.search.text().strip())
        words = [word for word in self.labels if query in normalize(word)]
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems(words)
        self.list.setCurrentRow(0 if words else -1)
        self.list.blockSignals(False)
        if words:
            self.count_label.setText(f"Табылды · {len(words)} / {len(self.labels)}")
        elif self.alphabet and query == "ё":
            self.count_label.setText("Ё әрпін хабардың мәтін өрісінде теріңіз.")
        else:
            self.count_label.setText("Сәйкес нәтиже табылмады.")
        self._show_example(self.list.currentItem().text() if self.list.currentItem() else "")

    def _show_example(self, label):
        self.link.clear()
        self.link.hide()
        if self.alphabet:
            self.choose_button.setEnabled(bool(label))
            self.image.clear()
            self.image.setAccessibleName("")
            if not label:
                return
            path = self.exemplar_path(label) if self.exemplar_path else None
            pixmap = QPixmap(str(path)) if path else QPixmap()
            if pixmap.isNull():
                self.image.setText("Бұл белгінің суреті тіркелмеген.")
                return
            ratio = self.devicePixelRatioF()
            fitted = pixmap.scaled(round(275 * ratio), round(245 * ratio), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            fitted.setDevicePixelRatio(ratio)
            self.image.setPixmap(fitted)
            self.image.setAccessibleName(f"«{label}» белгісінің қол қалпы")
            credit = _DATASET_CREDIT if label in {"Ъ", "Ь", "Бос орын", "Өшіру"} else _FIGURE_CREDIT
            self.link.setText(f"{credit} · {_LICENSE}")
        else:
            sample = _CLIP_LINKS.get((self.model_key, label))
            if not sample:
                return
            source, url = sample
            self.link.setText(_link(url, f"{source} дерекқорындағы ым үлгісін ашу"))
        self.link.show()

    def _choose_label(self):
        selected = self.list.currentItem()
        if selected is not None:
            self.chosen_label = selected.text()
            self.accept()
