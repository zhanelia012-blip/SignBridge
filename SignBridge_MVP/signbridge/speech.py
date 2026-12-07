"""Local microphone dictation and multilingual speech playback."""

from __future__ import annotations

import json
import math
import sys
from collections import deque
from pathlib import Path

from PySide6.QtCore import (
    QBuffer, QByteArray, QEvent, QIODevice, QMicrophonePermission, QObject,
    QProcess, QTimer, QUrl, Qt, Signal,
)
from PySide6.QtMultimedia import QAudioFormat, QAudioOutput, QAudioSource, QMediaDevices, QMediaPlayer
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import QApplication, QComboBox, QHBoxLayout, QLabel, QProgressBar, QSizePolicy, QVBoxLayout, QWidget

from .speech_engine import MODEL_DIR, mono_pcm, suggested_name
from .widgets import Button


class SpeechJob(QObject):
    completed = Signal(bytes)
    failed = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.process: QProcess | None = None
        self.deadline = QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(self._timeout)

    def start(self, args, data):
        self.cancel()
        process = QProcess(self)
        self.process = process
        process.setWorkingDirectory(str(Path(__file__).resolve().parents[1]))
        interpreter = Path(sys.executable)
        if sys.platform == "win32" and interpreter.name.lower().startswith("pythonw"):
            console_python = interpreter.with_name(interpreter.name.lower().replace("pythonw", "python", 1))
            if console_python.is_file():
                interpreter = console_python
        process.setProgram(str(interpreter))
        process.setArguments(["-m", "signbridge.speech_engine", *args])
        process.finished.connect(lambda code, _status: self._finish(process, code))
        process.errorOccurred.connect(lambda error: self._process_error(process, error))

        def write_input():
            if self.process is process:
                process.write(data)
                process.closeWriteChannel()

        process.started.connect(write_input)
        process.start()
        self.deadline.start(90000)

    def _process_error(self, process, error):
        if process is self.process and error == QProcess.ProcessError.FailedToStart:
            self._finish(process, 1)

    def _finish(self, process, code):
        process.deleteLater()
        if process is not self.process:
            return
        self.deadline.stop()
        self.process = None
        if code == 0:
            self.completed.emit(bytes(process.readAllStandardOutput()))
        elif code == 2:
            self.failed.emit("Дауыс модулі немесе моделі ашылмады. Архивті толық шығарып, бағдарламаны іске қосу файлы арқылы ашыңыз.")
        else:
            self.failed.emit("Дыбысты өңдеу аяқталмады. Қайта көріңіз немесе мәтінмен жалғастырыңыз.")

    def cancel(self):
        self.deadline.stop()
        process, self.process = self.process, None
        if process:
            process.kill()

    def _timeout(self):
        self.cancel()
        self.failed.emit("Дыбысты өңдеу уақыты аяқталды. Қысқа хабармен қайта көріңіз.")


class SpeechInput(QWidget):
    transcribed = Signal(str)

    def __init__(self, parent=None, *, names=False, phone=False):
        super().__init__(parent)
        self.names = names
        self.phone = phone
        self.source: QAudioSource | None = None
        self.stream = None
        self.samples = bytearray()
        self.request_id = 0
        self.awaiting_permission = False
        self.has_signal = False
        self.warned_silent = False
        self.devices = QMediaDevices(self)
        self.devices.audioInputsChanged.connect(self._update_devices)
        self.job = SpeechJob(self)
        self.job.completed.connect(self._transcribed)
        self.job.failed.connect(self._idle)
        self.limit = QTimer(self)
        self.limit.setSingleShot(True)
        self.limit.timeout.connect(self.finish_recording)
        self.poll = QTimer(self)
        self.poll.setInterval(45)
        self.poll.timeout.connect(self._collect)
        self.data_timeout = QTimer(self)
        self.data_timeout.setSingleShot(True)
        self.data_timeout.setInterval(3000)
        self.data_timeout.timeout.connect(self._no_data)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        device_row = QHBoxLayout()
        device_row.addWidget(QLabel("Микрофон"))
        self.input_device = QComboBox()
        self.input_device.setAccessibleName("Микрофонды таңдау")
        self.input_device.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.input_device.setMinimumContentsLength(10)
        self.input_device.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.input_device.activated.connect(self._select_device)
        device_row.addWidget(self.input_device, 1)
        layout.addLayout(device_row)
        row = QHBoxLayout()
        self.language = QComboBox()
        self.language.setAccessibleName("Сөйлеу тілі")
        self.language.addItem("Қазақша", "kk")
        self.language.addItem("Орысша", "ru")
        self.button = Button("Микрофонды қосу")
        self.button.clicked.connect(self.toggle)
        row.addWidget(self.language)
        row.addWidget(self.button, 1)
        layout.addLayout(row)
        self.level = QProgressBar()
        self.level.setAccessibleName("Микрофоннан келіп жатқан дыбыс деңгейі")
        self.level.setRange(0, 100)
        self.level.setValue(0)
        self.level.setFixedHeight(10)
        self.level.setTextVisible(False)
        self.level.setStyleSheet("QProgressBar{background:#dde5ef;border:0;border-radius:4px;} "
                                 "QProgressBar::chunk{background:#087a63;border-radius:4px;}")
        self.level.hide()
        layout.addWidget(self.level)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setObjectName("small")
        layout.addWidget(self.status)
        self._idle()

    def _update_devices(self):
        if not self.isVisible():
            return
        devices = self.devices.audioInputs()
        entries = [bytes(device.id()) for device in devices]
        if self.source is not None and self.input_device.currentData() not in entries:
            self.stop()
            self._idle("Таңдалған микрофон ажыратылды. Басқа құрылғыны таңдаңыз.")
        previous = self.input_device.currentData()
        preferred = QApplication.instance().property("signbridgeMicrophone")
        default = bytes(self.devices.defaultAudioInput().id())
        self.input_device.clear()
        for device in devices:
            self.input_device.addItem(device.description(), bytes(device.id()))
        if devices:
            selected = next((item for item in (preferred, previous, default) if item in entries), entries[0])
            self.input_device.setCurrentIndex(entries.index(selected))
        else:
            self.input_device.addItem("Микрофон табылмады", None)
        self.input_device.setToolTip(self.input_device.currentText())

    def _select_device(self, _index):
        device = self.input_device.currentData()
        if device:
            QApplication.instance().setProperty("signbridgeMicrophone", device)
        self.input_device.setToolTip(self.input_device.currentText())

    def _set_button(self, text):
        self.button.setText(text)
        self.button.setAccessibleName(text)

    def _idle(self, status=""):
        self.language.setEnabled(True)
        self.input_device.setEnabled(True)
        self.level.hide()
        self.level.setValue(0)
        self._set_button("Микрофонды қосу")
        prompt = "Сөйлеу тілін таңдап, микрофонды қосыңыз."
        if self.phone:
            prompt = "Тілді таңдап, нөмірдің цифрларын бір-бірден айтыңыз."
        elif self.names:
            prompt = "Тілді таңдап, микрофонды қосыңыз да, атыңызды айтыңыз."
        self.status.setText(status or prompt)

    def toggle(self):
        if self.source is not None:
            self.finish_recording()
            return
        if self.job.process or self.awaiting_permission:
            self.stop()
            return
        self.start()

    def start(self):
        if self.source is not None or self.job.process or self.awaiting_permission or not self.isVisible():
            return
        app = QApplication.instance()
        permission = QMicrophonePermission()
        state = app.checkPermission(permission)
        if state == Qt.PermissionStatus.Undetermined:
            self.awaiting_permission = True
            self.request_id += 1
            request_id = self.request_id
            self._set_button("Болдырмау")
            self.status.setText("Микрофонды пайдалануға рұқсат беріңіз.")
            app.requestPermission(permission, self, lambda *_: self._permission(request_id))
        elif state == Qt.PermissionStatus.Granted:
            self._record()
        else:
            self._idle("Жүйе микрофонға рұқсат бермеді. Жүйе баптауларын тексеріңіз немесе мәтін жазыңыз.")

    def _permission(self, request_id):
        if request_id != self.request_id or not self.isVisible():
            return
        self.awaiting_permission = False
        if QApplication.instance().checkPermission(QMicrophonePermission()) == Qt.PermissionStatus.Granted:
            self._record()
        else:
            self._idle("Микрофонға рұқсат берілмеді. Мәтінмен жалғастыра аласыз.")

    def _record(self):
        self._update_devices()
        selected = self.input_device.currentData()
        device = next((d for d in self.devices.audioInputs() if bytes(d.id()) == selected), None)
        if device is None:
            self._idle("Микрофон табылмады. Құрылғыны жалғап көріңіз немесе мәтін жазыңыз.")
            return
        fmt = device.preferredFormat()
        if not fmt.isValid():
            fmt = QAudioFormat()
            fmt.setSampleRate(16000)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self.samples.clear()
        self.has_signal = False
        self.warned_silent = False
        source = QAudioSource(device, fmt, self)
        source.setBufferSize(fmt.bytesForDuration(500000))
        self.source = source
        stream = source.start()
        if self.source is not source:
            return
        # Qt 6.12 returns QtAudio.Error; QAudio.Error is a separate Python enum.
        if stream is None or source.error().name != "NoError":
            self.stop()
            self._idle("Микрофон ашылмады. Жүйедегі микрофонды және оған берілген рұқсатты тексеріңіз.")
            return
        self.stream = stream
        self.poll.start()
        self.data_timeout.start()
        self.level.show()
        self.language.setEnabled(False)
        self.input_device.setEnabled(False)
        self._set_button("Тоқтату және тану")
        self.status.setText("Тыңдап тұр. Айтып болған соң «Тоқтату және тану» батырмасын басыңыз (20 секундқа дейін).")
        self.limit.start(20000)

    def _collect(self):
        if self.stream is None:
            return
        if self.source.state().name == "StoppedState" and self.source.error().name != "NoError":
            self.stop()
            self._idle("Микрофонмен байланыс үзілді. Құрылғыны тексеріп, қайта көріңіз.")
            return
        chunk = bytes(self.stream.readAll())
        if not chunk:
            return
        import numpy as np

        self.samples.extend(chunk)
        fmt = self.source.format()
        pcm = np.frombuffer(mono_pcm(chunk, fmt.channelCount(), fmt.sampleFormat().name), dtype="<i2")
        if not pcm.size:
            return
        peak = max(abs(int(pcm.min())), abs(int(pcm.max())))
        if peak:
            self.has_signal = True
        db = 20 * math.log10(max(peak, 1) / 32768)
        reading = max(0, min(100, round((db + 70) * 100 / 70)))
        self.level.setValue(max(reading, self.level.value() - 5))
        self.data_timeout.start()
        if not self.has_signal and not self.warned_silent and len(self.samples) >= fmt.bytesForDuration(1500000):
            self.status.setText("Дыбыс деңгейі нөлде. Микрофон дыбысын тексеріңіз. Басқа құрылғыны таңдау үшін жазуды тоқтатыңыз.")
            self.warned_silent = True
        elif peak and self.warned_silent:
            self.warned_silent = False
            self.status.setText("Дыбыс келіп тұр. Айтып болған соң «Тоқтату және тану» батырмасын басыңыз.")

    def _no_data(self):
        self.stop()
        self._idle("Микрофоннан дыбыс келмеді. Басқа микрофонды таңдаңыз немесе Windows жүйесінде микрофонға рұқсатты тексеріңіз.")

    def _release_source(self):
        self.limit.stop()
        self.poll.stop()
        self.data_timeout.stop()
        self.level.hide()
        source, self.source = self.source, None
        self.stream = None
        if source is not None:
            source.stop()
            source.deleteLater()

    def finish_recording(self):
        if self.source is None:
            return
        self._collect()
        if self.source is None:
            return
        fmt = self.source.format()
        self._release_source()
        samples = bytes(self.samples)
        self.samples.clear()
        if len(samples) < fmt.bytesForDuration(150000):
            self._idle("Дыбыс тым қысқа. Микрофонды қосып, қайта айтыңыз.")
            return
        if not self.has_signal:
            self._idle("Микрофоннан тек үнсіздік келді. Дыбыс деңгейін тексеріп, қажетті микрофонды таңдаңыз.")
            return
        self._set_button("Болдырмау")
        self.status.setText("Сөздер осы компьютерде танылып жатыр…")
        command = "listen-phone" if self.phone else "listen"
        args = [command, self.language.currentData(), str(fmt.sampleRate()), str(fmt.channelCount()), fmt.sampleFormat().name]
        self.job.start(args, samples)

    def _transcribed(self, data):
        text = data.decode("utf-8").strip()
        if self.names:
            text = suggested_name(text)
        if text:
            self._idle("Танылған мәтінді тексеріңіз. Қажет болса, түзетіп жазыңыз.")
            self.transcribed.emit(text)
        else:
            self._idle("Сөз танылмады. Микрофонды жақындатып, қайта айтыңыз немесе мәтін жазыңыз.")

    def stop(self):
        self.request_id += 1
        self.awaiting_permission = False
        self._release_source()
        self.samples.clear()
        self.job.cancel()
        self._idle()

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._update_devices()


class SpeechOutput(QObject):
    status_changed = Signal(str)

    @staticmethod
    def volume():
        value = QApplication.instance().property("speechVolume")
        return 75 if value is None else int(value)

    @staticmethod
    def set_volume(percent):
        QApplication.instance().setProperty("speechVolume", percent)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = SpeechJob(self)
        self.job.completed.connect(self._play)
        self.job.failed.connect(self._failed)
        self.queue = deque()
        self.reading = False
        self.prompts = {}
        prompt_index = MODEL_DIR / "prompts" / "phrases.json"
        if prompt_index.is_file():
            self.prompts = json.loads(prompt_index.read_text(encoding="utf-8"))
        self.player: QMediaPlayer | None = None
        self.native: QTextToSpeech | None = None
        self.audio: QAudioOutput | None = None
        self.buffer: QBuffer | None = None
        if isinstance(parent, QWidget):
            parent.installEventFilter(self)

    def speak(self, text, language="kk"):
        self.stop()
        self._begin(text, language)

    def enqueue(self, text, language="kk"):
        """Read consecutive live gestures in order, without restarting the current word."""
        if not text.strip():
            return
        if self.reading:
            if len(self.queue) < 32:
                self.queue.append((text, language))
            else:
                self.status_changed.emit("Дыбыс кезегі толды. Жиналған мәтінді «Дыбыстап оқу» арқылы тыңдаңыз.")
        else:
            self._begin(text, language)

    def _begin(self, text, language):
        text = text.strip()
        if not text:
            return
        if QMediaDevices.defaultAudioOutput().isNull():
            self.status_changed.emit("Дыбыс құрылғысы табылмады. Динамик немесе құлаққап жалғаңыз.")
            return
        if len(text) > 4000:
            self.status_changed.emit("Бір ретте 4000 таңбаға дейін оқылады. Мәтінді бөліктерге бөліңіз.")
            return
        self.reading = True
        if language in ("ru", "en"):
            self._read_native(text, language)
            return
        filename = self.prompts.get(text)
        if filename:
            path = MODEL_DIR / "prompts" / filename
            if path.is_file():
                self._play(path.read_bytes())
                return
        self.status_changed.emit("Қазақша дауыс дайындалып жатыр…")
        self.job.start(["read"], text.encode("utf-8"))

    def _read_native(self, text, language):
        voice_name = {"ru": "Орысша", "en": "Ағылшынша"}[language]
        engines = [engine for engine in QTextToSpeech.availableEngines() if engine != "mock"]
        if "sapi" in engines:
            engines.remove("sapi")
            engines.insert(0, "sapi")
        for engine in engines:
            speaker = QTextToSpeech(engine, self)
            locale = next((loc for loc in speaker.availableLocales() if loc.name().split("_")[0] == language), None)
            if locale is not None:
                speaker.setLocale(locale)
                if speaker.state() == QTextToSpeech.State.Ready and speaker.locale().language() == locale.language() and speaker.availableVoices():
                    self.native = speaker
                    speaker.setVolume(self.volume() / 100)
                    speaker.stateChanged.connect(self._native_state)
                    self.status_changed.emit(f"{voice_name} мәтін дыбысталып жатыр.")
                    speaker.say(text)
                    return
            speaker.deleteLater()
        self._failed(f"{voice_name} дауыс табылмады. Жүйенің сөйлеу баптауларынан осы тілдің дауысын орнатыңыз. Хабарды мәтін түрінде жіберуге болады.")

    def _native_state(self, state):
        if self.sender() != self.native:
            return
        if state == QTextToSpeech.State.Error:
            self._failed("Дауыс ойнатылмады. Жүйедегі дауыс пен аудио құрылғысын тексеріңіз.")
        elif state == QTextToSpeech.State.Ready:
            self.native.deleteLater()
            self.native = None
            self._finished_reading()

    def _failed(self, message):
        self.stop()
        self.status_changed.emit(message)

    def _play(self, data):
        if not data.startswith(b"RIFF") or len(data) <= 44:
            self._failed("Мәтінді дыбыстау мүмкін болмады.")
            return
        if self.player is None:
            self.player = QMediaPlayer(self)
            self.audio = QAudioOutput(self)
            self.player.setAudioOutput(self.audio)
            self.player.errorOccurred.connect(lambda *_: self._failed("Дыбыс ойнатылмады. Дыбыс құрылғысын тексеріңіз."))
            self.player.mediaStatusChanged.connect(self._status)
        self._detach_audio()
        self.buffer = QBuffer(self)
        self.buffer.setData(QByteArray(data))
        self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self.audio.setVolume(self.volume() / 100)
        self.player.setSourceDevice(self.buffer, QUrl("memory:/signbridge.wav"))
        self.player.play()

    def _status(self, state):
        if state == QMediaPlayer.MediaStatus.BufferedMedia:
            self.status_changed.emit("Мәтін дыбысталып жатыр.")
        elif state == QMediaPlayer.MediaStatus.EndOfMedia:
            self._finished_reading()

    def _finished_reading(self):
        if self.queue:
            QTimer.singleShot(0, self._next)
        else:
            self.reading = False
            self.status_changed.emit("Оқу аяқталды.")

    def _next(self):
        if self.queue and self.reading:
            self._begin(*self.queue.popleft())

    def stop(self):
        self.job.cancel()
        self.queue.clear()
        self.reading = False
        speaker, self.native = self.native, None
        if speaker:
            speaker.stop()
            speaker.deleteLater()
        self._detach_audio()

    def _detach_audio(self):
        if self.player is not None:
            self.player.stop()
            self.player.setSource(QUrl())
        if self.buffer:
            self.buffer.close()
            self.buffer.deleteLater()
            self.buffer = None

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Hide:
            self.stop()
        return super().eventFilter(watched, event)
