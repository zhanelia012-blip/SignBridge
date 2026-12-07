from queue import Empty, Queue
from threading import Event, Thread

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import google_oauth
from .widgets import Button


class GoogleLogin(QWidget):
    verified = Signal(str, str)
    back_requested = Signal()

    def __init__(self):
        super().__init__()
        self.job = None
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._poll)
        layout = QVBoxLayout(self)
        title = QLabel("Google аккаунтымен кіру")
        title.setObjectName("title")
        layout.addWidget(title)
        hint = QLabel("Браузерде Google аккаунтыңызды таңдаңыз. Алғаш кіргенде профиль автоматты түрде ашылады.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.start_button = Button("Google арқылы жалғастыру", True)
        self.start_button.clicked.connect(self.start)
        row.addWidget(self.start_button)
        self.back = Button("Артқа")
        self.back.clicked.connect(self.back_requested)
        row.addWidget(self.back)
        row.addStretch()
        layout.addLayout(row)
        self.instructions = QLabel(
            "Жоба иесіне арналған бір реттік баптау\n"
            "1. Google Cloud-та SignBridge жобасын таңдаңыз немесе жасаңыз. Google Auth Platform ішіндегі Branding және Audience бөлімдерін толтырыңыз.\n"
            "2. Clients → Create client → Desktop app → Create тармағын таңдаңыз. JSON файлын жүктеңіз. "
            "Қолданба Testing күйінде болса, Audience → Test users бөліміне сынақ аккаунтын қосыңыз.\n"
            "3. «JSON файлын таңдау» батырмасын басыңыз. Дайын болғанда Google арқылы кіре аласыз."
        )
        self.instructions.setWordWrap(True)
        layout.addWidget(self.instructions)
        config = QHBoxLayout()
        self.console = Button("Google Cloud ашу")
        self.console.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(google_oauth.CLIENTS_URL)))
        self.install = Button("JSON файлын таңдау")
        self.install.clicked.connect(self.choose_config)
        config.addWidget(self.console)
        config.addWidget(self.install)
        config.addStretch()
        layout.addLayout(config)
        layout.addStretch()

    def prepare(self, auto_start=True):
        self.reset()
        try:
            google_oauth.read_client()
        except google_oauth.LoginError:
            self.status.setText("Бұл компьютерде Google арқылы кіру әлі бапталмаған.")
            self.instructions.show()
            self.console.show()
            self.start_button.setEnabled(False)
        else:
            self.instructions.hide()
            self.console.hide()
            self.status.setText("Google аккаунтын браузер арқылы растаңыз.")
            self.start_button.setEnabled(True)
            if auto_start:
                self.start()

    def choose_config(self):
        path, _ = QFileDialog.getOpenFileName(self, "Google Desktop OAuth клиентін таңдау", "", "JSON (*.json)")
        if not path:
            return
        try:
            google_oauth.install_client(path)
        except (ValueError, OSError):
            self.status.setText("Файл қабылданбады. Desktop app түріндегі клиенттің JSON файлын таңдаңыз.")
            return
        self.prepare(auto_start=False)
        self.status.setText("Баптау сақталды. «Google арқылы жалғастыру» батырмасын басыңыз.")

    def start(self):
        if self.job is not None:
            return
        try:
            client = google_oauth.read_client()
        except google_oauth.LoginError as exc:
            self.status.setText(str(exc))
            return
        stopped, result = Event(), Queue()
        self.job = stopped, result
        self.status.setText("Браузерде Google аккаунтын таңдаңыз. Болдырмау үшін «Артқа» басыңыз.")
        self.start_button.setEnabled(False)
        self.install.setEnabled(False)

        def run():
            try:
                value = google_oauth.sign_in(*client, stopped)
            except google_oauth.LoginError as exc:
                result.put((False, str(exc)))
            except Exception:
                result.put((False, "Google арқылы кіру расталмады. Интернетті және клиент баптауын тексеріп, қайта көріңіз."))
            else:
                result.put((True, value))

        Thread(target=run, daemon=True, name="SignBridge-Google").start()
        self.timer.start()

    def _poll(self):
        if self.job is None:
            return
        try:
            success, data = self.job[1].get_nowait()
        except Empty:
            return
        self.reset()
        if success:
            self.verified.emit(*data)
        else:
            self.status.setText(data)

    def reset(self):
        if self.job is not None:
            self.job[0].set()
            self.job = None
        self.timer.stop()
        self.start_button.setEnabled(True)
        self.install.setEnabled(True)

    def hideEvent(self, event):
        self.reset()
        super().hideEvent(event)
