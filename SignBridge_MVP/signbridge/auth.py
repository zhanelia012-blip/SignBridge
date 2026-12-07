from __future__ import annotations

import sqlite3

from PySide6.QtCore import QEvent, QRegularExpression, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPixmap, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from .auth_keypad import PinPad
from .auth_presence import ArrivalDetector
from .auth_store import AccountStore, clean_name
from .google_login import GoogleLogin
from .email_login import EmailLogin
from .password_login import PasswordLogin
from .theme import COLORS, METHOD_TINTS
from .widgets import Button, PageTitle, SoftPanel, Surface, SvgIllustration, TextSizeButton, method_photo, scrollable_surface


def _label(text="", style="body"):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setObjectName(style)
    return label


class AuthScreen(QWidget):
    """Authenticate with Google, a password, or a local PIN."""

    session_started = Signal(str)

    def __init__(self, accounts: AccountStore):
        super().__init__()
        self.accounts = accounts
        self.verified_email = ""
        self.watch_enabled = False
        self.registering = not accounts.has_accounts()
        self.method = "text"
        self.start_capture = QTimer(self)
        self.start_capture.setSingleShot(True)
        self.start_capture.timeout.connect(self._activate_capture)
        self.speech = self.keyboard = self.prompt_voice = None
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        panel = Surface("surface")
        root.addWidget(scrollable_surface(panel))
        content = QVBoxLayout(panel)
        content.setContentsMargins(36, 26, 36, 26)
        content.setSpacing(18)
        header = QHBoxLayout()
        header.addWidget(SvgIllustration("bridge_mark.png", 42, 42))
        header.addWidget(_label("SignBridge", "sectionTitle"))
        header.addStretch()
        header.addWidget(TextSizeButton())
        content.addLayout(header)
        self.pages = QStackedWidget()
        content.addWidget(self.pages, 1)
        self.methods_page = self._methods_page()
        self.wait_page = self._wait_page()
        self.name_page = self._name_page()
        self.pin_page = self._pin_page()
        self.password_page = PasswordLogin(self.accounts)
        self.password_page.verified.connect(self._local_verified)
        self.password_page.google_requested.connect(self._open_google)
        self.password_page.email_requested.connect(lambda: self._open_email())
        self.password_page.registration_requested.connect(self._open_email)
        self.password_page.back_requested.connect(lambda: self._methods(""))
        self.google_page = GoogleLogin()
        self.google_page.verified.connect(self._google_verified)
        self.google_page.back_requested.connect(self._leave_google)
        self.email_page = EmailLogin(accounts)
        self.email_page.back_requested.connect(self._leave_email)
        self.email_page.verified.connect(self._email_verified)
        for page in (self.methods_page, self.wait_page, self.name_page, self.pin_page, self.google_page, self.password_page, self.email_page):
            self.pages.addWidget(page)
        self.detector = ArrivalDetector(self)
        self.detector.preview_frame.connect(self._show_wait_frame)
        self.detector.preview_cleared.connect(self._clear_wait_frame)
        self.detector.arrived.connect(self._arrived)
        self.detector.status.connect(self.wait_status.setText)
        self.detector.failed.connect(self._watch_failed)
        self._set_action(self.registering)
        self.methods_status.setText(accounts.import_notice)
        self.pages.setCurrentWidget(self.password_page)
        self.password_page.status.setText(accounts.import_notice)

    def _methods_page(self):
        page = QWidget()
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 8, 0, 0)
        body.setSpacing(18)
        body.addWidget(PageTitle("", "Қалай кіргіңіз келеді?"))
        switch = QFrame()
        switch.setObjectName("authSwitch")
        switch.setStyleSheet(
            f"QFrame#authSwitch {{ background: {COLORS['soft']}; border: 1px solid {COLORS['border']}; border-radius: 13px; }}"
            "QPushButton { background: transparent; border: 2px solid transparent; border-radius: 10px; min-height: 42px; }"
            f"QPushButton:hover {{ background: {COLORS['white']}; color: {COLORS['text']}; }}"
            f"QPushButton:checked {{ background: {COLORS['primary']}; color: white; }}"
            f"QPushButton:focus {{ border-color: {COLORS['primary']}; }}"
            f"QPushButton:checked:focus {{ border-color: {COLORS['text']}; }}"
        )
        options = QHBoxLayout(switch)
        options.setContentsMargins(4, 4, 4, 4)
        options.setSpacing(2)
        group = QButtonGroup(self)
        self.login_button = Button("Профильге кіру")
        self.register_button = Button("Жаңа профиль ашу")
        for button, register in ((self.login_button, False), (self.register_button, True)):
            button.setCheckable(True)
            group.addButton(button)
            button.clicked.connect(lambda _checked=False, chosen=register: self._set_action(chosen))
            options.addWidget(button)
        routes = QHBoxLayout()
        self.password_button = Button("Логин және құпиясөз", True)
        self.password_button.clicked.connect(self._open_password)
        routes.addWidget(self.password_button)
        self.google_button = Button("Google аккаунтымен кіру")
        self.google_button.clicked.connect(self._open_google)
        routes.addWidget(self.google_button)
        routes.addWidget(switch)
        routes.addStretch()
        body.addLayout(routes)
        self.action_hint = _label()
        body.addWidget(self.action_hint)
        row = QHBoxLayout()
        row.setSpacing(16)
        for mode, title, asset in (
            ("text", "Пернетақтамен жазу", "illustration_text.png"),
            ("voice", "Дауыспен айту", "illustration_voice.png"),
            ("sign", "Қол қимылымен әріптеу", "illustration_sign.png"),
        ):
            card = QToolButton()
            card.setText(title)
            card.setAccessibleName(title)
            card.setObjectName("authMethod")
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            card.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            card.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setIcon(QIcon(method_photo(asset, 168, 110)))
            card.setIconSize(QSize(168, 110))
            card.setMinimumHeight(196)
            card.setStyleSheet(
                f"QToolButton#authMethod {{ background: {METHOD_TINTS[mode]}; color: {COLORS['text']}; "
                f"border: 1px solid {COLORS['border']}; "
                "border-radius: 17px; font-size: 17px; font-weight: 600; padding: 12px; }"
                f"QToolButton#authMethod:hover, QToolButton#authMethod:focus {{ border: 2px solid {COLORS['primary']}; }}"
            )
            card.clicked.connect(lambda _checked=False, method=mode: self.select_method(method, activate=True))
            row.addWidget(card, 1)
        body.addLayout(row)
        self.methods_status = _label("", "small")
        feedback = QHBoxLayout()
        feedback.setSpacing(16)
        listen = Button("Сұрақты дыбыстау")
        listen.clicked.connect(self._speak_prompt)
        feedback.addWidget(listen)
        feedback.addWidget(self.methods_status, 1)
        body.addLayout(feedback)
        body.addStretch()
        camera_area = SoftPanel()
        controls = QHBoxLayout(camera_area)
        controls.setContentsMargins(16, 10, 16, 10)
        controls.setSpacing(16)
        self.watch_button = Button("Келушіні камерамен күту")
        self.watch_button.clicked.connect(self._toggle_watch)
        controls.addWidget(self.watch_button)
        controls.addWidget(_label("Камера келушіні байқағанда кіру тәсілдерін көрсетеді. Бейне сақталмайды.", "small"), 1)
        body.addWidget(camera_area)
        return page

    def _wait_page(self):
        page = QWidget()
        row = QHBoxLayout(page)
        content = QWidget()
        content.setMaximumSize(840, 700)
        row.addStretch()
        row.addWidget(content, 12)
        row.addStretch()
        body = QVBoxLayout(content)
        body.setSpacing(14)
        body.addWidget(PageTitle(
            "КЕЛУШІНІ КҮТУ", "Қош келдіңіз!", "Жүзіңіз көрінгенде кіру тәсілдері ашылады."
        ))
        self.wait_preview = QLabel()
        self.wait_preview.setAccessibleName("Күту камерасының тікелей бейнесі")
        self.wait_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wait_preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.wait_preview.setMinimumHeight(176)
        self.wait_preview.setMaximumHeight(450)
        self.wait_preview.setStyleSheet(
            f"background: {COLORS['navy']}; color: white; border-radius: 16px; font-size: 18px;"
        )
        self._clear_wait_frame()
        body.addWidget(self.wait_preview, 1)
        self.wait_status = _label()
        body.addWidget(self.wait_status)
        manual = Button("Камераны өшіріп, кіру тәсілін таңдау", True)
        manual.clicked.connect(self._end_wait)
        body.addWidget(manual, alignment=Qt.AlignmentFlag.AlignLeft)
        return page

    def _show_wait_frame(self, image):
        if self.isVisible() and self.pages.currentWidget() is self.wait_page:
            scaled = image.scaled(
                self.wait_preview.contentsRect().size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.wait_preview.setPixmap(QPixmap.fromImage(scaled))

    def _clear_wait_frame(self):
        self.wait_preview.setText("Камерадан бейне күтілуде…")

    def _name_page(self):
        page = QWidget()
        body = QVBoxLayout(page)
        body.setSpacing(12)
        self.name_title = _label("", "title")
        body.addWidget(self.name_title)
        self.name_hint = _label()
        body.addWidget(self.name_hint)
        self.capture_slot = QVBoxLayout()
        body.addLayout(self.capture_slot, 1)
        name_label = _label("Профильдегі атыңыз", "small")
        body.addWidget(name_label)
        self.name_edit = QLineEdit()
        self.name_edit.setMaxLength(80)
        self.name_edit.setAccessibleName("Профильдегі атыңыз")
        self.name_edit.setPlaceholderText("Атыңыз немесе лақап атыңыз")
        self.name_edit.returnPressed.connect(self.prepare_pin)
        self.name_edit.textEdited.connect(self._sync_keyboard)
        name_label.setBuddy(self.name_edit)
        body.addWidget(self.name_edit)
        self.name_status = _label("", "small")
        body.addWidget(self.name_status)
        self.switch_action = Button("")
        self.switch_action.clicked.connect(self._switch_and_continue)
        self.switch_action.hide()
        body.addWidget(self.switch_action, alignment=Qt.AlignmentFlag.AlignLeft)
        row = QHBoxLayout()
        back = Button("Тәсілді өзгерту")
        back.clicked.connect(lambda: self._methods(""))
        row.addWidget(back)
        row.addStretch()
        self.next_button = Button("Атымды растау", True)
        self.next_button.clicked.connect(self.prepare_pin)
        self.name_edit.textChanged.connect(self._name_changed)
        self.next_button.setEnabled(False)
        row.addWidget(self.next_button)
        body.addLayout(row)
        return page

    def _pin_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 16, 0, 0)
        self.pin_title = _label("", "title")
        outer.addWidget(self.pin_title)
        self.pin_hint = _label()
        outer.addWidget(self.pin_hint)
        box = SoftPanel()
        box.setMaximumWidth(600)
        form = QVBoxLayout(box)
        form.setContentsMargins(24, 20, 24, 20)
        self.pin = self._pin_field(form, "PIN-код")
        self.repeat_label = _label("PIN-кодты қайталаңыз", "small")
        self.pin_repeat = self._pin_field(form, "PIN-кодты қайталаңыз", self.repeat_label)
        self.pin_status = _label("", "small")
        form.addWidget(self.pin_status)
        pad_row = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(box)
        camera_slot = QVBoxLayout()
        left.addLayout(camera_slot)
        left.addStretch()
        pad_row.addLayout(left, 1)
        self.pad = PinPad(camera_slot)
        self.pad.key_pressed.connect(self._pad_key)
        pad_row.addWidget(self.pad, 1, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(pad_row)
        self.active_pin = self.pin
        self.pin.installEventFilter(self)
        self.pin_repeat.installEventFilter(self)
        outer.addStretch()
        buttons = QHBoxLayout()
        edit = Button("Атымды өзгерту")
        edit.clicked.connect(lambda: self.select_method(self.method, activate=True))
        buttons.addWidget(edit)
        self.submit = Button("Кіру", True)
        self.submit.clicked.connect(self.submit_pin)
        buttons.addWidget(self.submit)
        buttons.addStretch()
        outer.addLayout(buttons)
        self.pin.returnPressed.connect(self._pin_enter)
        self.pin_repeat.returnPressed.connect(self.submit_pin)
        return page

    def _pin_field(self, layout, name, label=None):
        label = label if label is not None else _label(name, "small")
        field = QLineEdit()
        field.setAccessibleName(name)
        field.setEchoMode(QLineEdit.EchoMode.Password)
        field.setInputMethodHints(Qt.InputMethodHint.ImhDigitsOnly | Qt.InputMethodHint.ImhHiddenText)
        field.setMaxLength(6)
        field.setValidator(QRegularExpressionValidator(QRegularExpression("[0-9]{0,6}"), field))
        field.setPlaceholderText("6 цифр")
        label.setBuddy(field)
        layout.addWidget(label)
        layout.addWidget(field)
        return field

    def _pin_enter(self):
        if self.registering and len(self.pin.text()) == 6:
            self.active_pin = self.pin_repeat
            self.pin_repeat.setFocus()
        else:
            self.submit_pin()

    def _pad_key(self, key):
        field = self.active_pin if self.registering else self.pin
        field.setFocus()
        if key == "✓":
            if field is self.pin:
                self._pin_enter()
            else:
                self.submit_pin()
        elif key == "⌫":
            field.backspace()
        else:
            field.insert(key)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.FocusIn and obj in (self.pin, self.pin_repeat):
            self.active_pin = obj
        return super().eventFilter(obj, event)

    def _set_action(self, register):
        self.registering = register
        (self.register_button if register else self.login_button).setChecked(True)
        self.action_hint.setText(
            "Жаңа профиль үшін атыңызды енгізіп, алты цифрлы PIN-код ойлап табыңыз."
            if register else "Бұрын тіркелген атыңызды енгізіп, өз PIN-кодыңызбен кіріңіз."
        )

    def _open_password(self):
        self.detector.stop()
        self._stop_name_capture()
        self.password_page.clear()
        self.password_page.set_mode(self.registering)
        self.pages.setCurrentWidget(self.password_page)
        self.password_page.name.setFocus()

    def _open_email(self, registration=None):
        self.detector.stop()
        self._stop_name_capture()
        self.email_origin=self.pages.currentWidget()
        self.email_page.prepare(registration)
        self.pages.setCurrentWidget(self.email_page)
        self.email_page.address.setFocus()

    def _leave_email(self):
        self.email_page.clear()
        self.pages.setCurrentWidget(self.email_origin)

    def _email_verified(self, display, address):
        if self.pages.currentWidget() is not self.email_page or not self.isVisible():
            return
        self.verified_email=address
        self._finish(display)

    def _local_verified(self, display):
        from .auth_store import _key
        row=self.accounts.connection.execute("SELECT address FROM email_profiles WHERE local_key=?",(_key(display),)).fetchone()
        self.verified_email=row[0] if row else ""
        self._finish(display)

    def _open_google(self):
        self.detector.stop()
        self._stop_name_capture()
        self.google_origin = self.pages.currentWidget()
        self.password_page.clear()
        self.pages.setCurrentWidget(self.google_page)
        self.google_page.prepare()

    def _leave_google(self):
        self.google_page.reset()
        self.pages.setCurrentWidget(self.google_origin)

    def _google_verified(self, subject, email):
        if self.pages.currentWidget() is not self.google_page or not self.isVisible():
            return
        try:
            display = self.accounts.google_profile(subject, email)
        except (ValueError, sqlite3.Error):
            self.google_page.status.setText("Google профилі сақталмады. Қайта көріңіз.")
            return
        self.verified_email=email.lower() if email.lower().endswith("@gmail.com") else ""
        self._finish(display)

    def _name_changed(self, value):
        self.next_button.setEnabled(bool(value.strip()))
        self.name_status.clear()
        self.switch_action.hide()

    def _switch_and_continue(self):
        self._set_action(not self.registering)
        self.prepare_pin()

    def _speak_prompt(self):
        if self.prompt_voice is None:
            try:
                from .speech import SpeechOutput
                self.prompt_voice = SpeechOutput(self)
            except (ImportError, OSError):
                self.methods_status.setText("Дыбыстау модулі ашылмады.")
                return
            self.prompt_voice.status_changed.connect(self.methods_status.setText)
        self.prompt_voice.speak("Телефон нөмірі мен хабарламадағы код арқылы кіруге болады. Немесе атыңызды жазып, айтып, қол қимылымен әріптеп, өз пин кодыңызбен кіріңіз.")

    def _stop_name_capture(self, hide=True):
        self.start_capture.stop()
        self.pad.stop()
        if self.prompt_voice is not None:
            self.prompt_voice.stop()
        for widget in (self.speech, self.keyboard):
            if widget is not None:
                widget.stop()
                if hide:
                    widget.hide()

    def select_method(self, method: str, *, activate=False):
        self.detector.stop()
        self._stop_name_capture()
        self.pin.clear()
        self.pin_repeat.clear()
        self.method = method
        title, hint = {
            "text": ("Атыңызды жазыңыз", "Атыңызды немесе өзіңіз таңдаған лақап атыңызды енгізіңіз."),
            "voice": ("Атыңызды айтыңыз", "Микрофон тыңдап тұрғанда атыңызды айтыңыз. «Тоқтату және тану» батырмасын басып, шыққан атты тексеріңіз."),
            "sign": ("Атыңызды қол қимылымен әріптеңіз", "Камераны қосып, экрандағы әріптерді саусағыңызбен таңдаңыз. Соңында атыңызды тексеріңіз."),
        }[method]
        self.name_title.setText(title)
        self.name_hint.setText(hint)
        self.name_hint.setVisible(method != "sign")
        self.name_status.clear()
        self.switch_action.hide()
        self.pages.setCurrentWidget(self.name_page)
        try:
            if method == "voice":
                if self.speech is None:
                    from .speech import SpeechInput
                    self.speech = SpeechInput(names=True)
                    self.speech.transcribed.connect(self._voice_name)
                    self.capture_slot.addWidget(self.speech)
                self.speech.show()
            elif method == "sign":
                if self.keyboard is None:
                    from .gesture_keyboard import GestureNameInput
                    self.keyboard = GestureNameInput()
                    self.keyboard.text_changed.connect(self._gesture_name)
                    self.keyboard.accepted.connect(self._gesture_done)
                    self.capture_slot.addWidget(self.keyboard)
                self.keyboard.set_text(self.name_edit.text())
                self.keyboard.show()
            else:
                self.name_edit.setFocus()
            if activate and method in ("voice", "sign"):
                self.start_capture.start(0)
        except (ImportError, OSError):
            self.name_status.setText("Бұл енгізу модулі ашылмады. Атыңызды төмендегі өріске жаза аласыз.")

    def _activate_capture(self):
        if not self.isVisible():
            return
        if self.pages.currentWidget() is self.pin_page:
            self.pad.open_camera()
        elif self.pages.currentWidget() is self.name_page:
            if self.method == "voice" and self.speech is not None:
                self.speech.start()
            elif self.method == "sign" and self.keyboard is not None:
                camera = self.keyboard.camera_preview
                if camera.camera is None and not camera.pending_permission:
                    camera.toggle()

    def _voice_name(self, value):
        if self.pages.currentWidget() is self.name_page and self.method == "voice" and self.isVisible():
            self.name_edit.setText(value)

    def _gesture_name(self, value):
        if self.pages.currentWidget() is self.name_page and self.method == "sign" and self.isVisible():
            self.name_edit.setText(value)

    def _gesture_done(self, value):
        self._gesture_name(value)
        if self.pages.currentWidget() is self.name_page and self.method == "sign" and self.isVisible():
            self.prepare_pin(by_gesture=True)

    def _sync_keyboard(self, value):
        if self.method == "sign" and self.keyboard is not None:
            self.keyboard.set_text(value)
        elif self.method == "voice" and self.speech is not None:
            self.speech.stop()

    def prepare_pin(self, *, by_gesture=False):
        try:
            name = clean_name(self.name_edit.text())
            exists = self.accounts.exists(name)
        except ValueError as error:
            self.name_status.setText(str(error))
            return
        except sqlite3.Error:
            self.name_status.setText("Профильдер қорын ашу мүмкін болмады. Қайта көріңіз.")
            return
        if exists == self.registering:
            self.name_status.setText(
                "Бұл ат тіркелген. Өз профиліңізге кіріңіз немесе басқа атпен тіркеліңіз."
                if exists else "Осы атпен профиль табылмады. Атыңызды тексеріңіз немесе жаңа профиль ашыңыз."
            )
            action = "Осы профильге кіру" if exists else "Осы атпен жаңа профиль ашу"
            self.switch_action.setText(action)
            self.switch_action.setAccessibleName(action)
            self.switch_action.show()
            self.name_edit.setFocus()
            return
        self._stop_name_capture()
        self.name_edit.setText(name)
        self.pin.clear()
        self.pin_repeat.clear()
        self.pin_status.clear()
        self.pin_title.setText("Жаңа профиль ашу" if self.registering else "Профильге кіру")
        hint = "Жаңа PIN-код ойлап тауып, оны екі рет енгізіңіз." if self.registering else "Профильдің PIN-кодын енгізіңіз."
        self.pin_hint.setText(f"{name} · {hint}")
        self.repeat_label.setVisible(self.registering)
        self.pin_repeat.setVisible(self.registering)
        action = "Профиль ашу" if self.registering else "Кіру"
        self.submit.setText(action)
        self.submit.setAccessibleName(action)
        self.pages.setCurrentWidget(self.pin_page)
        self.active_pin = self.pin
        self.pin.setFocus()
        if by_gesture:
            self.start_capture.start(0)

    def submit_pin(self):
        if self.pages.currentWidget() is not self.pin_page:
            return
        name, pin = self.name_edit.text(), self.pin.text()
        if len(pin) != 6:
            self.pin_status.setText("PIN-кодқа алты цифр енгізіңіз.")
            self.pin.setFocus()
            return
        if self.registering and pin != self.pin_repeat.text():
            self.pin_status.setText("Екінші өріске сол алты цифрды қайта енгізіңіз.")
            self.active_pin = self.pin_repeat
            self.pin_repeat.selectAll()
            self.pin_repeat.setFocus()
            return
        try:
            if self.registering:
                pending = self.accounts.prepare_registration(name, pin, "pin")
                self.pin.clear()
                self.pin_repeat.clear()
                self._open_email(pending)
                return
            else:
                display = self.accounts.sign_in(name, pin)
        except ValueError as error:
            self.pin_status.setText(str(error))
            self.pin.selectAll()
            self.pin.setFocus()
            return
        except sqlite3.Error:
            self.pin_status.setText("Профильдер қорын ашу мүмкін болмады. Қайта көріңіз.")
            return
        self._local_verified(display)

    def wait_for_visitor(self):
        self.watch_enabled = True
        self._stop_name_capture()
        self.wait_status.setText("Камера қосылып жатыр…")
        self.pages.setCurrentWidget(self.wait_page)
        if self.isVisible():
            self.detector.start()

    def _toggle_watch(self):
        if self.watch_enabled:
            self._end_wait()
        else:
            self.wait_for_visitor()

    def _end_wait(self):
        self.watch_enabled = False
        self._methods("")

    def _watch_failed(self, message):
        self.watch_enabled = False
        self._methods(message)

    def _arrived(self):
        self._methods("Келуші байқалды. Камера өшірілді.")

    def _methods(self, message):
        self.password_page.clear()
        self.detector.stop()
        self._stop_name_capture()
        self.methods_status.setText(message)
        action = "Автоматты күтуді өшіру" if self.watch_enabled else "Келушіні камерамен күту"
        self.watch_button.setText(action)
        self.watch_button.setAccessibleName(action)
        self.pages.setCurrentWidget(self.methods_page)

    def _clear_fields(self):
        self.password_page.clear()
        self.email_page.clear()
        self.google_page.reset()
        self.name_edit.clear()
        self.pin.clear()
        self.pin_repeat.clear()
        self.pin_hint.clear()
        if self.keyboard is not None:
            self.keyboard.set_text("")

    def _finish(self, display: str):
        if not display.strip():
            return
        self.detector.stop()
        self._stop_name_capture()
        self._clear_fields()
        self.session_started.emit(display)

    def reset(self):
        self.verified_email=""
        self._clear_fields()
        self._set_action(not self.accounts.has_accounts())
        if self.watch_enabled:
            self.wait_for_visitor()
        else:
            self.password_page.set_mode(False)
            self.pages.setCurrentWidget(self.password_page)
            self.password_page.name.setFocus()

    def hideEvent(self, event):
        self.detector.stop()
        self._stop_name_capture(hide=False)
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if self.watch_enabled and self.pages.currentWidget() is self.wait_page:
            self.detector.start()
