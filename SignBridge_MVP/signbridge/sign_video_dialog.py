"""Capture one isolated sign at a time and assemble a reviewed message."""

from time import monotonic

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from .camera import CameraPreview
from .sign_sentence import SentenceSuggestion
from .sign_video_model import MODEL_SPECS, SignVideoModel
from .widgets import Button


class ClipPreview(CameraPreview):
    ready_changed = Signal(bool)
    clip_ready = Signal(object)
    capture_failed = Signal(str)

    def __init__(self, parent):
        super().__init__(parent, spelling=True)
        self.live = False
        self.samples = []
        self.started = None
        self.spec = None
        self.deadline = QTimer(self, singleShot=True)
        self.deadline.timeout.connect(self._timed_out)

    def capture(self, spec):
        self.samples.clear()
        self.spec = spec
        self.started = monotonic()
        self.deadline.start(round(1000 * spec.frame_count / spec.fps) + 1600)

    def cancel_capture(self):
        self.started = None
        self.samples.clear()
        self.deadline.stop()

    def _timed_out(self):
        self.cancel_capture()
        self.capture_failed.emit("Кадр жетіспеді. Камераны тексеріп, қимылды қайталаңыз.")

    def _process_frame(self, frame):
        if not self.live:
            self.startup.stop()
            self.live = True
            self.status.setText("Камера қосулы. Бетіңіз бен екі қолыңыз кадрға сыйсын.")
            self.ready_changed.emit(True)
        if self.started is None:
            return
        now = monotonic()
        if self.samples and now - self.samples[-1][0] < 0.5 / self.spec.fps:
            return
        image = frame.toImage()
        if image.isNull():
            return
        image = image.scaled(512, 512, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        self.samples.append((now, image))
        duration = (self.spec.frame_count - 1) / self.spec.fps
        if now - self.started < duration:
            return
        if len(self.samples) < max(6, self.spec.frame_count // 2) or self.samples[0][0] - self.started > duration / 3:
            self._timed_out()
            return
        frames = [
            min(self.samples, key=lambda item: abs(item[0] - target))[1]
            for target in (self.started + i / self.spec.fps for i in range(self.spec.frame_count))
        ]
        self.cancel_capture()
        self.clip_ready.emit(frames)

    def stop(self, message="Камера өшірулі."):
        self.cancel_capture()
        self.live = False
        self.ready_changed.emit(False)
        super().stop(message)


class _Result(QObject):
    finished = Signal(int, object, object, str, object)


class _Recognition(QRunnable):
    def __init__(self, request, key, model, frames):
        super().__init__()
        self.request, self.key, self.model, self.frames = request, key, model, frames
        self.result = _Result()

    def run(self):
        candidate = None
        alternatives = ()
        error = ""
        try:
            if self.model is None:
                self.model = SignVideoModel(self.key)
            frames = [self.model.prepare_frame(image) for image in self.frames]
            candidate, alternatives = self.model.predict_review(frames)
        except Exception as exc:
            error = str(exc) or type(exc).__name__
        self.result.finished.emit(self.request, self.model, candidate, error, alternatives)


class SignVideoDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("signCapture")
        self.setWindowTitle("Камерамен ым тілін тану")
        self.resize(760, 650)
        self.text_result = ""
        self.language_result = "ru"
        self.model = None
        self.request = 0
        self.busy = False
        self.last_auto_label = None
        layout = QVBoxLayout(self)
        self.picker = QComboBox()
        self.picker.setObjectName("gestureLanguage")
        keys = sorted(MODEL_SPECS, key=lambda key: not key.startswith("ksl"))
        for key in keys:
            spec = MODEL_SPECS[key]
            self.picker.addItem(f"{spec.title} · {spec.class_count} ым", key)
        self.picker.setAccessibleName("Ым тілі")
        top = QHBoxLayout()
        top.addWidget(self.picker, 1)
        self.guide = Button("Ымдар тізімі")
        self.guide.setAutoDefault(False)
        self.guide.clicked.connect(self._guide)
        top.addWidget(self.guide)
        layout.addLayout(top)
        self.preview = ClipPreview(self)
        layout.addWidget(self.preview, 1)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.notice)
        self.capture_button = Button("Бір ымды көрсету", primary=True)
        self.capture_button.setAutoDefault(False)
        capture_row = QHBoxLayout()
        capture_row.addWidget(self.capture_button, 1)
        self.repeat = QCheckBox("Ымдарды кезекпен қабылдау")
        self.repeat.setToolTip("Әр танудан кейін келесі ымға дайындалыңыз. Тоқтату үшін белгіні алып тастаңыз.")
        capture_row.addWidget(self.repeat)
        layout.addLayout(capture_row)
        suggestions = QHBoxLayout()
        self.guesses = QComboBox()
        self.guesses.setAccessibleName("Модель ұсынған ықтимал ымдар")
        self.select_guess = Button("Таңдалған нұсқаны қосу")
        self.select_guess.setAutoDefault(False)
        self.select_guess.clicked.connect(self._select_guess)
        for widget in (self.guesses, self.select_guess):
            suggestions.addWidget(widget)
            widget.hide()
        layout.addLayout(suggestions)
        self.editor = QLineEdit()
        self.editor.setAccessibleName("Танылған сөздер")
        self.editor.setPlaceholderText("Танылған сөздер осында жиналады. Әр сөзді түзете аласыз.")
        self.editor.setClearButtonEnabled(True)
        layout.addWidget(self.editor)
        self.sentence = SentenceSuggestion(self.editor, self)
        self.sentence.applied.connect(self._sentence_language)
        layout.addWidget(self.sentence)
        controls = QHBoxLayout()
        self.space = Button("Бос орын")
        self.space.setAutoDefault(False)
        self.space.clicked.connect(self._space)
        controls.addWidget(self.space)
        self.undo = Button("Соңғы сөзді өшіру")
        self.use = Button("Хабарға қосу", primary=True)
        close = Button("Жабу")
        for button in (self.undo, self.use, close):
            button.setAutoDefault(False)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.countdown = QTimer(self, singleShot=True, interval=800)
        self.countdown.timeout.connect(self._begin)
        self.next_capture = QTimer(self, singleShot=True, interval=900)
        self.next_capture.timeout.connect(self._arm)
        self.repeat.toggled.connect(self._toggle_repeat)
        self.capture_button.clicked.connect(self._arm)
        self.preview.clip_ready.connect(self._classify)
        self.preview.ready_changed.connect(self._camera_state)
        self.preview.capture_failed.connect(self._capture_failed)
        self.picker.currentIndexChanged.connect(self._choose)
        self.editor.textChanged.connect(self._controls)
        self.undo.clicked.connect(self._undo_word)
        self.use.clicked.connect(self._accept_text)
        close.clicked.connect(self.reject)
        self._choose()

    def _controls(self):
        self.capture_button.setEnabled(self.preview.live and not self.busy and self.picker.currentIndex() >= 0)
        self.repeat.setEnabled(self.preview.live)
        self.picker.setEnabled(not self.busy)
        self.guide.setEnabled(not self.busy)
        has_text = bool(self.editor.text().strip())
        self.use.setEnabled(has_text)
        self.undo.setEnabled(has_text)

    def _choose(self):
        self.model = None
        self.repeat.setChecked(False)
        self._clear_guesses()
        self.last_auto_label = None
        if not self.editor.text().strip():
            self.language_result = self._input_language()
        alphabet = self.picker.currentData() == "ksl_alpha"
        self.space.setVisible(alphabet)
        self.repeat.setVisible(not alphabet)
        self.undo.setText("Бір әріпті өшіру" if alphabet else "Соңғы сөзді өшіру")
        self.undo.setAccessibleName(self.undo.text())
        self.notice.setText("Әріпті көрсетіп, ұсыныстардан растаңыз немесе суретті тізімнен таңдаңыз. Білегіңіз бен саусақтарыңыз толық көрінсін."
                            if alphabet else "Камераны қосып, «Бір ымды көрсету» батырмасын басыңыз. Әр ымды жеке көрсетіңіз.")
        self._controls()

    def _input_language(self):
        return {"rsl": "ru", "asl": "en"}.get(self.picker.currentData(), "kk")

    def _guide(self):
        from .sign_guide import SignGuide
        self.repeat.setChecked(False)
        guide = SignGuide(self.picker.currentData(), self)
        try:
            if guide.exec() == QDialog.DialogCode.Accepted and self.picker.currentData() == "ksl_alpha":
                self._append_label(guide.chosen_label)
                self._clear_guesses()
                self.notice.setText(f"Таңдалған белгі · {guide.chosen_label}")
        finally:
            guide.deleteLater()

    def _space(self):
        self.editor.setText(self.editor.text().rstrip() + " " if self.editor.text().strip() else "")

    def _undo_word(self):
        if self.picker.currentData() == "ksl_alpha":
            self.editor.setText(self.editor.text()[:-1])
            return
        words = self.editor.text().split()
        self.editor.setText(" ".join(words[:-1]))

    def _sentence_language(self, language):
        self.language_result = language

    def _camera_state(self, live):
        if not live:
            self.request += 1
            self.countdown.stop()
            self.repeat.setChecked(False)
            self.busy = False
            self.notice.setText("Келесі ымды көрсету үшін камераны қосыңыз.")
        self._controls()

    def _toggle_repeat(self, enabled):
        self.last_auto_label = None
        self.next_capture.stop()
        if enabled and self.preview.live and not self.busy:
            self._arm()
        elif not enabled and self.busy:
            self.request += 1
            self.countdown.stop()
            self.preview.cancel_capture()
            self.busy = False
            self.notice.setText("Кезекпен қабылдау тоқтады.")
            self._controls()

    def _arm(self):
        if self.busy or not self.preview.live:
            return
        self.next_capture.stop()
        self._clear_guesses()
        self.busy = True
        self._controls()
        self.notice.setText("Дайындалыңыз…")
        self.countdown.start()

    def _begin(self):
        if not self.preview.live:
            return
        spec = MODEL_SPECS[self.picker.currentData()]
        self.notice.setText(f"Қазір бір ым көрсетіңіз · {spec.frame_count / spec.fps:.1f} секунд")
        self.preview.capture(spec)

    def _classify(self, frames):
        self.notice.setText("Ым танылып жатыр…")
        self.request += 1
        job = _Recognition(self.request, self.picker.currentData(), self.model, frames)
        self.model = None
        job.result.finished.connect(self._received)
        QThreadPool.globalInstance().start(job)

    def _failed(self, text):
        self.busy = False
        self.notice.setText(text)
        self._controls()

    def _capture_failed(self, reason):
        self.repeat.setChecked(False)
        self._failed(reason)

    def _clear_guesses(self):
        self.guesses.clear()
        self.guesses.hide()
        self.select_guess.hide()

    def _select_guess(self):
        label = self.guesses.currentText()
        if label:
            self._append_label(label)
            self.notice.setText(f"Мәтінге қосылды · {label}")
            self._clear_guesses()

    def _append_label(self, label):
        self.language_result = self._input_language()
        if self.picker.currentData() == "ksl_alpha":
            if label.casefold() in {"бос орын", "space", "босорын"}:
                self._space()
            elif label.casefold() in {"өшіру", "delete"}:
                self._undo_word()
            else:
                text = self.editor.text()
                self.editor.setText(text + (label.upper() if not text else label.lower()))
        else:
            self.editor.setText(" ".join(filter(None, (self.editor.text().strip(), label))))

    @Slot(int, object, object, str, object)
    def _received(self, request, model, candidate, error, alternatives=()):
        if request != self.request:
            return
        self.model = model
        if error:
            self.repeat.setChecked(False)
            self.notice.setToolTip(error)
            self._failed("Ымды тану моделі ашылмады. Модель файлдары мен тәуелділіктерін тексеріңіз.")
        elif candidate is None:
            self.last_auto_label = None
            if alternatives and not self.repeat.isChecked():
                self.guesses.addItems([guess.label for guess in alternatives])
                self.guesses.show()
                self.select_guess.show()
                self._failed("Әріпті тексеріп, сәйкес нұсқаны растаңыз. Керек әріп «Ымдар тізімінде» де бар."
                             if self.picker.currentData() == "ksl_alpha"
                             else "Ым анық танылмады. Сәйкес нұсқаны таңдаңыз немесе ымды қайта көрсетіңіз.")
            else:
                self._failed("Ым анық танылмады. Қимылды басынан бастап қайта көрсетіңіз.")
        elif self.repeat.isChecked() and self.last_auto_label == candidate.label:
            self._failed("Бұл ым мәтінде бар. Қайталау үшін арада қолыңызды түсіріңіз.")
        elif self.picker.currentData() == "ksl_alpha" and candidate.label == "Өшіру":
            self.repeat.setChecked(False)
            self.guesses.addItem(candidate.label)
            self.guesses.show()
            self.select_guess.show()
            self._failed("«Өшіру» белгісі танылды. Соңғы әріпті өшіру үшін таңдауды растаңыз.")
        else:
            label = candidate.label
            self._append_label(label)
            self.last_auto_label = label if self.repeat.isChecked() else None
            self._failed(f"Танылған ым · {label}. Тексеріп, келесі ымды көрсетіңіз.")
        if self.repeat.isChecked() and self.preview.live:
            self.next_capture.start()

    def _accept_text(self):
        self.text_result = self.editor.text().strip()
        if self.text_result:
            self.accept()

    def done(self, result):
        self.sentence.cancel()
        self.preview.stop()
        super().done(result)
