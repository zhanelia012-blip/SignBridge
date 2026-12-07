"""Teach a visitor's own static sign in three deliberate captures."""

from PySide6.QtCore import QTimer, Signal, Slot
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from .gestures import GESTURES, mean_shape, shape_distance
from .widgets import Button


class GestureTeacher(QWidget):
    done = Signal()

    def __init__(self, preview):
        super().__init__()
        self.preview = preview
        self.examples = []
        self.samples = []
        self.first_time = None
        self.last_time = None
        self.needs_release = False
        self.release_since = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        directions = QLabel(
            "Мысалы, «Су керек» деген сөз жазып, оған бір қолмен көрсетілетін қимыл таңдаңыз. "
            "Камераны қосыңыз. Әр үлгі алдында қолыңызды түсіріп, қайта көтеріңіз. "
            "Үлгілер осы сеанста қолданылады."
        )
        directions.setWordWrap(True)
        layout.addWidget(directions)
        self.word = QLineEdit()
        self.word.setAccessibleName("Қимылдың мағынасы")
        self.word.setPlaceholderText("Қимыл білдіретін сөз немесе фраза")
        self.word.setMaxLength(80)
        layout.addWidget(self.word)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.capture = Button("Үлгі алу")
        self.capture.clicked.connect(self._begin)
        actions.addWidget(self.capture)
        self.save = Button("Сақтау", True)
        self.save.clicked.connect(self._save)
        actions.addWidget(self.save)
        layout.addLayout(actions)
        back = Button("Хабарға оралу")
        back.clicked.connect(self.cancel)
        layout.addWidget(back)
        layout.addStretch(1)
        self.timeout = QTimer(self)
        self.timeout.setInterval(12000)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self._timeout)
        self.word.textChanged.connect(self._buttons)
        self.preview.training_frame.connect(self._reading)

    def start(self):
        self._clear()
        self.preview.set_teaching(True)
        self.word.clear()
        self.status.setText("Үш үлгі қажет. Сөзді жазып, «Үлгі алу» батырмасын басыңыз.")
        self._buttons()

    def _clear(self):
        self.timeout.stop()
        self.examples.clear()
        self.needs_release = False
        self.release_since = None
        self._clear_samples()

    def _clear_samples(self):
        self.samples.clear()
        self.first_time = self.last_time = None

    def _buttons(self):
        valid = bool(self.word.text().strip())
        self.capture.setEnabled(valid and not self.timeout.isActive() and len(self.examples) < 3)
        self.save.setEnabled(valid and len(self.examples) == 3)

    def _begin(self):
        if self.preview.reader is None:
            self.status.setText("Сол жақтан камераны қосып, ым тану жүктелгенін күтіңіз.")
            return
        self._clear_samples()
        self.timeout.start()
        self.status.setText("Бір қимылды шамамен бір секунд қимылдатпай ұстаңыз.")
        self._buttons()

    def _timeout(self):
        self._clear_samples()
        self.status.setText("Үлгі алынбады. Қолыңызды кадрға сыйғызып, қайта көріңіз.")
        self._buttons()

    @Slot(object)
    def _reading(self, reading):
        if self.needs_release:
            released = not reading.features or reading.reserved or shape_distance(reading.features, self.examples[-1]) > 0.22
            if not released:
                self.release_since = None
                if self.timeout.isActive():
                    self.status.setText("Келесі үлгі үшін қолыңызды кадрдан бір сәт алыңыз да, қимылды қайта көрсетіңіз.")
                return
            if self.release_since is None:
                self.release_since = reading.timestamp
            if reading.timestamp - self.release_since < 0.25:
                return
            self.needs_release = False
            self.release_since = None
        if not self.timeout.isActive():
            return
        shape = reading.features
        if not shape or reading.reserved:
            self._clear_samples()
            if reading.reserved:
                known = GESTURES[reading.reserved][1]
                self.status.setText(f"«{known}» дайын қимылдар кестесінде бар. Басқа қимыл көрсетіңіз.")
            return
        if self.samples and (reading.timestamp - self.last_time > 0.4 or shape_distance(shape, self.samples[0]) > 0.11):
            self._clear_samples()
        if not self.samples:
            self.first_time = reading.timestamp
        self.samples.append(shape)
        self.last_time = reading.timestamp
        self.status.setText("Қимыл көрініп тұр. Осы қалыпты ұстап тұрыңыз…")
        if len(self.samples) < 4 or reading.timestamp - self.first_time < 0.55:
            return
        self.timeout.stop()
        sample = mean_shape(self.samples)
        if self.examples and any(shape_distance(sample, other) > 0.20 for other in self.examples):
            self.status.setText("Қимыл алдыңғы үлгіге ұқсамады. Сол қимылды тағы бір рет көрсетіңіз.")
        else:
            self.examples.append(sample)
            total = len(self.examples)
            self.needs_release = total < 3
            self.status.setText("Үш үлгі дайын. Сөздің дұрыстығын тексеріп, сақтаңыз." if total == 3
                                else f"{total}/3 үлгі алынды. Қолды түсіріп, келесі үлгіні көрсетіңіз.")
        self._clear_samples()
        self._buttons()

    def _save(self):
        try:
            self.preview.personal.add(self.word.text(), self.examples)
        except ValueError as error:
            self.status.setText(str(error))
            self._clear()
            self._buttons()
            return
        self.cancel()

    def cancel(self):
        self._clear()
        self.preview.set_teaching(False)
        self.done.emit()
