from queue import Queue, Empty
from threading import Thread
import sqlite3

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFormLayout,QHBoxLayout,QLabel,QLineEdit,QVBoxLayout,QWidget
from . import brevo_mail as mail
from .widgets import Button


class EmailLogin(QWidget):
    verified=Signal(str,str)
    back_requested=Signal()

    def __init__(self,accounts):
        super().__init__()
        self.codes=accounts.email_codes
        self.ticket=self.queue=self.registration=None
        self.timer=QTimer(self)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self._poll)
        layout=QVBoxLayout(self)
        self.title=QLabel("Gmail кодымен кіру")
        self.title.setObjectName("title")
        layout.addWidget(self.title)
        help_text=QLabel("Gmail адресіңізді енгізіңіз. SignBridge алты таңбалы кодты сол поштаға жібереді. "
                         "Код 10 минут жарамды. Google құпиясөзі қажет емес.")
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        form=QFormLayout()
        layout.addLayout(form)
        self.address=QLineEdit()
        self.address.setPlaceholderText("atym@gmail.com")
        self.address.setMaxLength(254)
        self.address.setAccessibleName("Gmail адресі")
        form.addRow("Gmail адресі",self.address)
        self.code=QLineEdit()
        self.code.setMaxLength(6)
        self.code.setAccessibleName("Растау коды")
        self.code.setPlaceholderText("Хаттағы 6 цифр")
        form.addRow("Растау коды",self.code)
        row=QHBoxLayout()
        self.send=Button("Код жіберу",True)
        self.check=Button("Кодты растау",True)
        self.back=Button("Артқа")
        for button in (self.send,self.check,self.back):row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
        self.status=QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addStretch()
        self.send.clicked.connect(self.request_code)
        self.check.clicked.connect(self.confirm)
        self.back.clicked.connect(self.back_requested)
        self.address.textEdited.connect(self._changed)
        self.address.returnPressed.connect(self.request_code)
        self.code.returnPressed.connect(self.confirm)
        self.clear()

    def _changed(self,*_):
        self.codes.cancel(self.ticket)
        self.ticket=self.queue=None
        self.timer.stop()
        self.check.setEnabled(False)
        self.code.setEnabled(False)
        self.code.clear()
        self.send.setEnabled(True)
        self.send.setText("Код жіберу")
        self.status.clear()

    def clear(self):
        self._changed()
        self.registration=None
        self.address.clear()
        self.address.setReadOnly(False)

    def prepare(self,registration=None):
        self.clear()
        self.registration=registration
        self.title.setText("Тіркелуді Gmail арқылы растау" if registration else "Gmail кодымен кіру")

    def request_code(self):
        if self.queue is not None:return
        try:
            address=mail.gmail(self.address.text())
            mail.status()
            ticket,code=self.codes.begin(address)
        except (ValueError,OSError,sqlite3.Error) as exc:
            self.status.setText(str(exc) if isinstance(exc,ValueError) else "Пошта немесе дерекқор ашылмады.")
            return
        self.ticket=ticket
        q=Queue()
        self.queue=q
        self.address.setReadOnly(True)
        self.send.setEnabled(False)
        self.check.setEnabled(False)
        self.code.clear()
        self.status.setText("Хат жіберіліп жатыр…")
        def deliver():
            try: mail.send_code(address,code)
            except mail.MailError as exc:q.put(str(exc))
            except Exception:q.put("Хат жіберілмеді. Пошта баптауын тексеріңіз.")
            else:q.put(None)
        Thread(target=deliver,name="SignBridge-mail",daemon=True).start()
        self.timer.start()

    def _poll(self):
        if self.queue is None:return
        try:error=self.queue.get_nowait()
        except Empty:return
        self.queue=None
        self.timer.stop()
        self.send.setEnabled(True)
        self.address.setReadOnly(False)
        try:
            if error:self.codes.cancel(self.ticket)
            accepted=not error and self.codes.delivered(self.ticket)
        except sqlite3.Error:
            accepted=False
        if not accepted:
            self.ticket=None
            self.status.setText(error or "Бұл код ескірді. Жаңа код сұратыңыз.")
            return
        self.code.setEnabled(True)
        self.check.setEnabled(True)
        self.send.setText("Кодты қайта жіберу")
        self.status.setText("Brevo хатты қабылдады. Gmail-дегі «Кіріс» пен «Спам» қалталарын тексеріңіз.")
        self.code.setFocus()

    def confirm(self):
        if not self.ticket or not self.check.isEnabled():return
        try:display,address=self.codes.verify(self.ticket,self.code.text(),self.registration)
        except (ValueError,sqlite3.Error) as exc:
            self.status.setText(str(exc) if isinstance(exc,ValueError) else "Профильді сақтау мүмкін болмады.")
            return
        self.ticket=None
        self.clear()
        self.verified.emit(display,address)
