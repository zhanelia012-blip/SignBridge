from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget

from .auth import AccountStore, AuthScreen
from .advisor import AdvisorScreen
from .ai_lab import AILabScreen
from .chat import ChatScreen
from .models import PhraseStore
from .pictures import PictureScreen
from .screens import (
    ClientScreen,
    HelpDialog,
    LibraryScreen,
    LiveScreen,
    MapScreen,
    PhraseFormScreen,
    ReplyScreen,
    ResultScreen,
    SettingsScreen,
    WelcomeScreen,
)
from .theme import app_stylesheet


class SignBridgeWindow(QMainWindow):
    def __init__(self, data_dir: Path | None = None):
        super().__init__()
        self.setWindowTitle("SignBridge — қолжетімді қарым-қатынас")
        self.resize(1440, 1080)
        self.setMinimumSize(1100, 760)
        root = QStackedWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        self.stack = root
        local_data = data_dir is not None
        data_dir = data_dir or Path(__file__).resolve().parent.parent / "data"
        self.catalog_path = data_dir / "signbridge.sqlite3"
        self.store = None
        accounts_path = data_dir / "accounts.sqlite3"
        self.accounts = AccountStore(accounts_path) if local_data else AccountStore.for_application(accounts_path)
        self.signed_in = False
        self.picture_origin = "welcome"
        self.routes: dict[str, object] = {}
        auth = self._add("auth", AuthScreen(self.accounts))
        auth.session_started.connect(self._start_session)
        self.go("auth")

    def _add(self, route: str, widget):
        self.routes[route] = widget
        self.stack.addWidget(widget)
        return widget

    def _build_routes(self):
        self.store = PhraseStore(self.catalog_path)
        welcome = self._add("welcome", WelcomeScreen())
        welcome.mail_profile.clicked.connect(self._open_mail_settings)
        pictures = self._add("pictures", PictureScreen())
        chat = self._add("chat", ChatScreen(self.store))
        advisor = self._add("options", AdvisorScreen())
        analysis = self._add("analysis", AILabScreen(self.store))
        live_text = self._add("live_text", LiveScreen("text"))
        live_sign = self._add("live_sign", LiveScreen("sign"))
        live_voice = self._add("live_voice", LiveScreen("voice"))
        result = self._add("result", ResultScreen(self.store))
        reply = self._add("reply", ReplyScreen(self.store))
        client = self._add("client", ClientScreen())
        library = self._add("library", LibraryScreen(self.store))
        settings = self._add("settings", SettingsScreen())
        map_screen = self._add("map", MapScreen())

        welcome.start_requested.connect(self._choose_mode)
        welcome.logout_requested.connect(self.end_session)
        client.logout_requested.connect(self.end_session)
        pictures.home_requested.connect(lambda: self.go(self.picture_origin))
        pictures.staff_requested.connect(self.open_help)
        for source, widget in (("result", result), ("client", client), ("chat", chat)):
            widget.picture_requested.connect(lambda text, route=source: self._open_picture(route, text))
        welcome.options_requested.connect(lambda: self.go("options"))
        welcome.analysis_requested.connect(lambda: self.go("analysis"))
        welcome.chat_requested.connect(lambda: self.go("chat"))
        chat.home_requested.connect(lambda: self.go("welcome"))
        chat.staff_requested.connect(self.open_help)
        welcome.help_requested.connect(self.open_help)
        welcome.settings_requested.connect(lambda: self.go("settings"))
        welcome.catalog_requested.connect(lambda: self.go("library"))
        welcome.map_requested.connect(lambda: self.go("map"))
        welcome.home_requested.connect(lambda: self.go("welcome"))
        advisor.mode_requested.connect(self._choose_mode)
        advisor.home_requested.connect(lambda: self.go("welcome"))
        analysis.text_requested.connect(self._show_result)
        analysis.home_requested.connect(lambda: self.go("welcome"))
        for live in (live_text, live_sign, live_voice):
            live.result_requested.connect(lambda message, source=live: self._show_result(message, source.message_language))
            live.home_requested.connect(lambda: self.go("welcome"))
            live.staff_requested.connect(self.open_help)
        result.reply_requested.connect(self._show_reply)
        result.home_requested.connect(lambda: self.go("welcome"))
        reply.client_requested.connect(self._show_client)
        reply.home_requested.connect(lambda: self.go("welcome"))
        client.home_requested.connect(lambda: self.go("welcome"))
        client.clarification_requested.connect(self._clarify_answer)
        settings.applied.connect(lambda: self.go("welcome"))
        settings.home_requested.connect(lambda: self.go("welcome"))
        map_screen.home_requested.connect(lambda: self.go("welcome"))
        library.add_requested.connect(lambda: self.open_form(None))
        library.edit_requested.connect(self.open_form)
        library.home_requested.connect(lambda: self.go("welcome"))
        welcome.staff_requested.connect(self.open_help)
        for widget in (library, settings, map_screen, result, reply, client, advisor, analysis):
            widget.staff_requested.connect(self.open_help)

    def go(self, route: str):
        if route == "auth" and self.signed_in:
            self.end_session()
            return
        if route != "auth" and not self.signed_in:
            route = "auth"
        widget = self.routes.get(route)
        if widget:
            self.stack.setCurrentWidget(widget)

    def _start_session(self, name: str):
        if self.signed_in or not name.strip() or self.stack.currentWidget() is not self.routes["auth"]:
            return
        if "welcome" not in self.routes:
            self._build_routes()
        self.signed_in = True
        self.routes["welcome"].mail_profile.setVisible(self._is_mail_owner())
        self.routes["welcome"].session_label.setText(f"Профиль · {name}")
        self.go("welcome")

    def _is_mail_owner(self):
        if not self.signed_in or not self.routes["auth"].verified_email:
            return False
        from . import brevo_mail
        try:
            return self.routes["auth"].verified_email == brevo_mail.status()["owner"]
        except (ValueError, OSError, KeyError):
            return False

    def _open_mail_settings(self):
        if self._is_mail_owner():
            from .mail_settings import MailSettings
            MailSettings(self).exec()
            self.routes["welcome"].mail_profile.setVisible(self._is_mail_owner())

    def _choose_mode(self, mode: str):
        if mode == "picture":
            self._open_picture("welcome", "")
        elif mode in ("sign", "text", "voice"):
            self.go("live_" + mode)

    def _open_picture(self, source: str, text: str):
        if not self.signed_in:
            return
        self.picture_origin = source
        if source == "chat":
            self.routes["chat"].keep_for_picture = True
        self.go("pictures")
        page = self.routes["pictures"]
        page.reset()
        if text:
            page.input.setText(text)
            page.generate()

    def end_session(self):
        if not self.signed_in:
            return
        self.signed_in = False
        if "form" in self.routes:
            form = self.routes.pop("form")
            self.stack.removeWidget(form)
            form.deleteLater()
        self.picture_origin = "welcome"
        self.routes["chat"].reset_chat()
        self.routes["options"].reset()
        self.routes["analysis"].reset()
        self.routes["pictures"].reset()
        self.routes["live_sign"].reset_sign_session()
        for mode in ("live_text", "live_voice"):
            self.routes[mode].editor.clear()
        self.routes["welcome"].session_label.clear()
        result = self.routes["result"]
        result.confirmed_text = ""
        result.message.clear()
        result.ai_result.clear()
        self.routes["reply"].set_message("")
        self.routes["client"].show_answer("")
        self.routes["auth"].reset()
        self.go("auth")

    def _show_result(self, message: str, language="kk"):
        if not self.signed_in:
            return
        result: ResultScreen = self.routes["result"]
        result.set_message(message, language)
        self.go("result")

    def _show_reply(self, message: str):
        if not self.signed_in:
            return
        self.routes["reply"].set_message(message)
        self.go("reply")

    def _show_client(self, message: str):
        if not self.signed_in:
            return
        self.routes["client"].show_answer(message)
        self.go("client")

    def _clarify_answer(self):
        if not self.signed_in:
            return
        self.go("reply")
        self.routes["reply"].request_clarification(self.routes["client"].answer.text())

    def open_form(self, phrase_id: str | None):
        if not self.signed_in:
            return
        if "form" in self.routes:
            old = self.routes.pop("form")
            self.stack.removeWidget(old)
            old.deleteLater()
        form = PhraseFormScreen(self.store, phrase_id)
        self._add("form", form)
        form.saved.connect(lambda: self._after_catalog_change())
        form.home_requested.connect(lambda: self.go("library"))
        form.staff_requested.connect(self.open_help)
        self.go("form")

    def _after_catalog_change(self):
        if not self.signed_in:
            return
        library: LibraryScreen = self.routes["library"]
        library.refresh()
        self.go("library")

    def open_help(self):
        if not self.signed_in:
            return
        dialog = HelpDialog(self)
        dialog.exec()

    def closeEvent(self, event):  # noqa: N802
        self.routes["auth"].email_page.clear()
        if "chat" in self.routes:
            self.routes["chat"].reset_chat()
            self.routes["pictures"].reset()
        self.accounts.close()
        if self.store is not None:
            self.store.close()
        super().closeEvent(event)


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("SignBridge")
    app.setStyleSheet(app_stylesheet())
    window = SignBridgeWindow()
    window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    available = window.screen().availableGeometry().size()
    if window.width() >= available.width() or window.height() >= available.height():
        window.showMaximized()
    else:
        window.show()
    return app.exec()
