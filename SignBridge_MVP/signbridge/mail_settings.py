"""Mail setup is available to the Windows operator and the verified mail administrator."""
import sys
from PySide6.QtWidgets import (QApplication,QComboBox,QDialog,QFormLayout,QLabel,QLineEdit,
                               QPushButton,QTabWidget,QVBoxLayout,QWidget)
from . import brevo_mail as mail


class MailSettings(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle("SignBridge — Жеке профиль")
        self.resize(580,420)
        base=QVBoxLayout(self)
        tabs=QTabWidget()
        base.addWidget(tabs)
        page=QWidget()
        tabs.addTab(page,"Пошта")
        form=QFormLayout(page)
        hint=QLabel("Brevo SMTP кілті осы Windows пайдаланушысына байланыстырылып қорғалады. "
                    "Басқа ноутбукте бөлек кілт енгізіңіз.")
        hint.setWordWrap(True)
        form.addRow(hint)
        try: info=mail.status()
        except (ValueError,OSError,KeyError): info={}
        self.source=QComboBox()
        self.source.addItem("Осы компьютерге бөлек Brevo кілтін сақтау","own")
        self.source.addItem("SproutSpeak-та сақталған Brevo жіберушісін қолдану","sproutspeak")
        self.source.setCurrentIndex(1 if info.get("source")=="sproutspeak" else 0)
        form.addRow("Жіберу тәсілі",self.source)
        self.owner=QLineEdit(info.get("owner",""))
        self.owner.setPlaceholderText("Осы компьютердегі әкімшінің Gmail адресі")
        self.sender=QLineEdit(info.get("sender",mail.DEFAULT_FROM))
        self.login=QLineEdit(info.get("username",mail.DEFAULT_USER))
        self.sender.setPlaceholderText("Brevo-да расталған жіберуші адресі")
        self.login.setPlaceholderText("Brevo → SMTP & API → SMTP бетіндегі логин")
        self.key=QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Brevo → SMTP & API → SMTP → Generate new SMTP key")
        for label,control in (("Әкімшінің Gmail адресі",self.owner),("Жіберуші пошта",self.sender),
                              ("SMTP пайдаланушысы",self.login),("SMTP сервері",QLabel(mail.HOST)),
                              ("Порт және қорғаныс",QLabel("587 · STARTTLS")),("SMTP кілті",self.key)):
            form.addRow(label,control)
        self.status=QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        save=QPushButton("Пошта баптауын сақтау")
        save.clicked.connect(self.save)
        form.addRow(save)
        close=QPushButton("Жабу")
        close.clicked.connect(self.reject)
        form.addRow(close)
        self.source.currentIndexChanged.connect(self.adjust_mode)
        self.adjust_mode()

    def adjust_mode(self):
        enabled=self.source.currentData()=="own"
        for field in (self.key,self.sender,self.login): field.setEnabled(enabled)

    def save(self):
        try: mail.configure(self.source.currentData(),self.owner.text(),self.sender.text(),self.login.text(),self.key.text())
        except (OSError,ValueError) as exc:
            self.status.setText(str(exc) if isinstance(exc,ValueError) else "Баптауды сақтау мүмкін болмады.")
            return
        self.key.clear()
        self.status.setText("Пошта баптауы сақталды. Хат тек «Код жіберу» батырмасы басылғанда жіберіледі.")


if __name__=="__main__":
    app=QApplication(sys.argv)
    dialog=MailSettings()
    dialog.show()
    sys.exit(app.exec())
