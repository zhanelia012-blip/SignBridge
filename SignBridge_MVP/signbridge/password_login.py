"""Keyboard-accessible local password sign-up and sign-in."""

import sqlite3

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from .widgets import Button


class PasswordLogin(QWidget):
    verified = Signal(str)
    back_requested = Signal()
    google_requested = Signal()
    email_requested = Signal()
    registration_requested = Signal(object)

    def __init__(self, accounts):
        super().__init__()
        self.accounts = accounts
        layout = QVBoxLayout(self)
        self.title = QLabel()
        self.title.setObjectName("title")
        layout.addWidget(self.title)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        form = QFormLayout()
        layout.addLayout(form)
        self.name = QLineEdit()
        self.name.setMaxLength(80)
        self.secret = QLineEdit()
        self.confirm = QLineEdit()
        for edit, caption in ((self.name, "Логин"), (self.secret, "Құпиясөз"), (self.confirm, "Құпиясөзді қайталаңыз")):
            label = QLabel(caption)
            label.setBuddy(edit)
            edit.setAccessibleName(caption)
            form.addRow(label, edit)
            if edit is not self.name:
                edit.setEchoMode(QLineEdit.EchoMode.Password)
                edit.setMaxLength(128)
            if edit is self.confirm:
                self.confirm_label = label
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.submit = Button("", True)
        self.submit.clicked.connect(self.authenticate)
        self.switch = Button("")
        self.switch.clicked.connect(lambda: self.set_mode(not self.registering))
        self.google = Button("Google аккаунтымен кіру")
        self.google.clicked.connect(self.google_requested)
        self.gmail = Button("Gmail кодымен кіру", True)
        self.gmail.clicked.connect(self.email_requested)
        back = Button("PIN арқылы кіру")
        back.clicked.connect(self.back_requested)
        for button in (self.submit, self.switch):
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        other = QHBoxLayout()
        for button in (self.gmail, self.google, back):
            other.addWidget(button)
        other.addStretch()
        layout.addLayout(other)
        layout.addStretch()
        self.name.returnPressed.connect(self.secret.setFocus)
        self.secret.returnPressed.connect(lambda: self.confirm.setFocus() if self.registering else self.authenticate())
        self.confirm.returnPressed.connect(self.authenticate)
        self.set_mode(False)

    def clear(self):
        for field in (self.name, self.secret, self.confirm):
            field.clear()
        self.status.clear()

    def set_mode(self, registering):
        self.registering = registering
        self.secret.clear()
        self.confirm.clear()
        self.status.clear()
        self.confirm.setVisible(registering)
        self.confirm_label.setVisible(registering)
        self.title.setText("Жаңа аккаунт ашу" if registering else "Аккаунтқа кіру")
        self.gmail.setText("Gmail кодымен тіркелу" if registering else "Gmail кодымен кіру")
        self.hint.setText(
            "Бұрын қолданылмаған логин және кемінде 8 таңбалы құпиясөз таңдаңыз. Аккаунт осы компьютерде сақталады."
            if registering else "Осы компьютерде тіркеген логин мен құпиясөзді енгізіңіз. PIN-профиль үшін артқа қайтыңыз."
        )
        for button, caption in ((self.submit, "Тіркелу" if registering else "Кіру"),
                                (self.switch, "Аккаунтым бар" if registering else "Жаңа аккаунт ашу")):
            button.setText(caption)
            button.setAccessibleName(caption)

    def authenticate(self):
        if not self.name.text().strip() or not self.secret.text():
            self.status.setText("Логин мен құпиясөзді енгізіңіз.")
            return
        if self.registering and self.secret.text() != self.confirm.text():
            self.status.setText("Екі құпиясөз сәйкес келмейді.")
            self.confirm.selectAll()
            self.confirm.setFocus()
            return
        try:
            if self.registering:
                pending = self.accounts.prepare_registration(self.name.text(), self.secret.text(), "password")
                self.clear()
                self.registration_requested.emit(pending)
                return
            display = self.accounts.sign_in_password(self.name.text(), self.secret.text())
        except ValueError as error:
            self.status.setText(str(error))
            return
        except sqlite3.Error:
            self.status.setText("Аккаунттар базасы ашылмады. Қайта көріңіз.")
            return
        self.clear()
        self.verified.emit(display)
