from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtCore import QTimer, Signal, Qt
from PySide6.QtGui import QIntValidator
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .ai import LocalPhraseAI
from .camera import CameraPreview
from .gestures import GESTURES
from .models import Phrase, PhraseStore
from .reply_draft import REPLIES, ReplyDraft
from .speech import SpeechInput, SpeechOutput
from .theme import COLORS
from .text_size import text_size
from .widgets import Button, Header, MethodCard, PageTitle, SoftPanel, StepBar, Surface, SvgIllustration, Toast, scrollable_surface


class BaseScreen(QWidget):
    staff_requested = Signal()
    home_requested = Signal()
    settings_requested = Signal()
    library_requested = Signal()
    map_requested = Signal()
    picture_requested = Signal(str)
    logout_requested = Signal()

    def __init__(self, title: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(20)
        self.surface = Surface("surface")
        self.scroll = scrollable_surface(self.surface)
        root.addWidget(self.scroll, 1)
        self.body = QVBoxLayout(self.surface)
        self.body.setContentsMargins(32, 28, 32, 28)
        self.body.setSpacing(20)
        self.header = Header()
        self.header.staff_requested.connect(self.staff_requested)
        self.body.addWidget(self.header)

    def add_footer(self, *buttons: QPushButton) -> None:
        row = QHBoxLayout()
        row.setSpacing(12)
        for button in buttons:
            row.addWidget(button)
        row.addStretch(1)
        self.body.addLayout(row)


class WelcomeScreen(BaseScreen):
    start_requested = Signal(str)
    chat_requested = Signal()
    options_requested = Signal()
    analysis_requested = Signal()
    help_requested = Signal()
    catalog_requested = Signal()

    def __init__(self):
        super().__init__()
        self.body.setContentsMargins(32, 24, 32, 24)
        self.body.setSpacing(15)
        introduction = QVBoxLayout()
        introduction.setSpacing(4)
        self.session_label = QLabel()
        self.session_label.setTextFormat(Qt.PlainText)
        self.session_label.setObjectName("small")
        introduction.addWidget(self.session_label)
        self.mail_profile = Button("Жеке профиль")
        self.mail_profile.hide()
        introduction.addWidget(self.mail_profile, alignment=Qt.AlignLeft)
        introduction.addWidget(PageTitle("", "Сізге қалай сөйлескен ыңғайлы?",
                                         "Хабарды дайындап, басқа адамға көрсетер алдында тексере аласыз."))
        self.body.addLayout(introduction)
        cards = QHBoxLayout()
        cards.setSpacing(14)
        for mode, label, description, asset in [
            ("sign", "Ым тілі", "Қол қимылын мәтінге айналдырыңыз", "illustration_sign.png"),
            ("text", "Мәтін", "Хабарыңызды жазып көрсетіңіз", "illustration_text.png"),
            ("voice", "Дауыс", "Айтылған сөзді экраннан оқыңыз", "illustration_voice.png"),
            ("picture", "Мәтіннен сурет", "Хабар жазыңыз немесе сурет таңдаңыз", "illustration_picture.png"),
        ]:
            card = MethodCard(mode, label, description, asset)
            card.clicked.connect(self.start_requested)
            cards.addWidget(card, 1)
        self.body.addLayout(cards, 1)
        actions = QHBoxLayout()
        advisor = Button("Тәсілдерді салыстыру")
        advisor.clicked.connect(self.options_requested)
        actions.addWidget(advisor)
        analyze = Button("Хабарды ЖИ-мен талдау")
        analyze.clicked.connect(self.analysis_requested)
        actions.addWidget(analyze)
        chat = Button("ЖИ-ботпен сөйлесу", True)
        chat.clicked.connect(self.chat_requested)
        actions.addWidget(chat)
        actions.addStretch()
        self.body.addLayout(actions)
        catalog = Button("Фразалар каталогы")
        catalog.clicked.connect(self.catalog_requested)
        map_button = Button("Навигация картасы")
        map_button.clicked.connect(self.map_requested)
        settings = Button("Баптаулар")
        settings.clicked.connect(self.settings_requested)
        end = Button("Сеансты аяқтау")
        end.clicked.connect(self.logout_requested)
        self.add_footer(catalog, map_button, settings, end)


class LiveScreen(BaseScreen):
    result_requested = Signal(str)

    def __init__(self, mode: str):
        super().__init__()
        self.mode = mode
        self.message_language = "kk"
        labels = {"sign": "Ым арқылы енгізу", "text": "Мәтін арқылы енгізу", "voice": "Дауыс арқылы енгізу"}
        self.body.addWidget(StepBar(1))
        self.body.addWidget(PageTitle("ХАБАРДЫ ЕНГІЗУ", labels.get(mode, labels["text"]), "Алдымен мағынасын тексеріңіз. Қызметкер хабарды тек растағаннан кейін алады."))
        main = QHBoxLayout()
        main.setSpacing(20)
        left = SoftPanel()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(24, 24, 24, 24)
        if mode == "sign":
            self.camera_preview = CameraPreview()
            ll.addWidget(self.camera_preview)
            self.input_button = self.camera_preview.button
        elif mode == "voice":
            ll.addWidget(SvgIllustration("illustration_voice.png", 230, 134), alignment=Qt.AlignCenter)
            self.dictation = SpeechInput()
            ll.addWidget(self.dictation)
            self.input_button = self.dictation.button
        else:
            ll.addWidget(SvgIllustration("illustration_text.png", 230, 134), alignment=Qt.AlignCenter)
            self.editor = QTextEdit()
            self.editor.setAcceptRichText(False)
            self.editor.setAccessibleName("Хабар мәтіні")
            self.editor.setPlaceholderText("Қызметкерге айтқыңыз келген хабарды жазыңыз")
            self.editor.setMinimumHeight(150)
            ll.addWidget(self.editor)
        main.addWidget(left, 1)
        right = Surface()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(24, 24, 24, 24)
        heading = QLabel("Сіздің хабарыңыз")
        heading.setObjectName("sectionTitle")
        rl.addWidget(heading)
        if mode == "sign":
            from .speech import SpeechOutput
            from .gesture_teaching import GestureTeacher
            from .gesture_vocab import ENTRIES

            self.sign_heading = heading
            self.sign_stack = QStackedWidget()
            rl.addWidget(self.sign_stack, 1)
            self.compose = QWidget()
            self.sign_stack.addWidget(self.compose)
            rl = QVBoxLayout(self.compose)
            rl.setContentsMargins(0, 0, 0, 0)
            self.teacher = GestureTeacher(self.camera_preview)
            self.sign_stack.addWidget(self.teacher)
            self.teacher.done.connect(self._end_teaching)
            self.vocabulary = None

            guidance = QLabel(
                "Кестедегі немесе өзіңіз үйреткен қимылдарды бірінен кейін бірін көрсетіңіз. "
                "Мысалы, 👍 — «Иә.», ✌ — «Екі.». Бір қимылды қайталау үшін қолды бір сәт түсіріңіз."
            )
            guidance.setWordWrap(True)
            rl.addWidget(guidance)
            dictionaries = QHBoxLayout()
            self.vocabulary_button = Button(f"Үш тілдегі сөздік · {len(ENTRIES)}", True)
            self.vocabulary_button.clicked.connect(self._begin_vocabulary)
            dictionaries.addWidget(self.vocabulary_button)
            self.video_sign_button = Button("Ым тілін тану")
            self.video_sign_button.clicked.connect(self._video_sign)
            dictionaries.addWidget(self.video_sign_button)
            rl.addLayout(dictionaries)
            modes = QHBoxLayout()
            guide = Button("Қимылдар кестесі")
            guide.clicked.connect(self._gesture_guide)
            modes.addWidget(guide)
            teach = Button("Қимыл үйрету")
            teach.clicked.connect(self._begin_teaching)
            modes.addWidget(teach)
            spell = Button("Әріптеу")
            spell.clicked.connect(self._spell_message)
            modes.addWidget(spell)
            rl.addLayout(modes)
            self.editor = QTextEdit()
            self.editor.setAcceptRichText(False)
            self.editor.setAccessibleName("Танылған ымның мәтіні")
            self.editor.setPlaceholderText("Танылған қимылдың мәтіні осында шығады. Оны түзете аласыз.")
            rl.addWidget(self.editor, 1)
            self.auto_speak = QCheckBox("Танылған қимылды бірден дыбыстау")
            rl.addWidget(self.auto_speak)
            self.sign_speech = SpeechOutput(self)
            self.speech_note = QLabel()
            self.speech_note.setWordWrap(True)
            self.speech_note.setTextFormat(Qt.PlainText)
            rl.addWidget(self.speech_note)
            self.sign_speech.status_changed.connect(self.speech_note.setText)
            self.camera_preview.phrase_recognized.connect(self._add_gesture)
            self.camera_preview.vocabulary_gesture.connect(self._vocabulary_gesture)
        elif mode == "voice":
            self.editor = QTextEdit()
            self.editor.setAcceptRichText(False)
            self.editor.setAccessibleName("Танылған сөздер")
            self.editor.setPlaceholderText("Танылған сөздер осында шығады. Мәтінді өзіңіз де енгізе аласыз.")
            self.dictation.transcribed.connect(self.editor.setPlainText)
            rl.addWidget(self.editor, 1)
        else:
            self.message = QLabel()
            self.message.setTextFormat(Qt.PlainText)
            self.message.setWordWrap(True)
            self.message.setStyleSheet(f"font-size: 22px; color: {COLORS['text']};")
            rl.addWidget(self.message)
            self.editor.textChanged.connect(lambda: self.message.setText(self.editor.toPlainText()))
            rl.addStretch(1)
        main.addWidget(right, 1)
        self.body.addLayout(main, 1)
        back = Button("Артқа")
        back.clicked.connect(self.home_requested)
        if mode == "sign":
            self.review_button = Button("Мәтінді тексеру", True)
            self.read_sign_button = Button("Дыбыстап оқу")
            self.review_button.setEnabled(False)
            self.read_sign_button.setEnabled(False)
            self.editor.textChanged.connect(self._sign_actions)
            self.read_sign_button.clicked.connect(lambda: self.sign_speech.speak(self.editor.toPlainText().strip(), self.message_language))
            self.review_button.clicked.connect(lambda: self.result_requested.emit(self.editor.toPlainText().strip()))
            self.add_footer(back, self.read_sign_button, self.review_button)
        else:
            review = Button("Мәтінді тексеру", True)
            review.setEnabled(False)
            self.editor.textChanged.connect(lambda: review.setEnabled(bool(self.editor.toPlainText().strip())))
            review.clicked.connect(lambda: self.result_requested.emit(self.editor.toPlainText().strip()))
            self.add_footer(back, review)
            if mode == "text":
                self.input_button = review

    def _gesture_guide(self):
        examples = "\n".join(f"{icon}   {pose}  →  {phrase}" for icon, pose, phrase in GESTURES.values())
        if self.camera_preview.personal.examples:
            examples += "\n\nОсы сеанста үйретілген сөздер\n" + ", ".join(self.camera_preview.personal.examples)
        guide = QMessageBox(self)
        guide.setWindowTitle("Қимылдар кестесі")
        guide.setTextFormat(Qt.PlainText)
        guide.setStyleSheet("QMessageBox { background: #FCFCFE; }")
        guide.setText("Бұл кесте терминалда қолданылатын жеті қол қимылының мағынасын көрсетеді.\n\n" + examples)
        guide.exec()

    def _sign_actions(self):
        enabled = self.sign_stack.currentWidget() is self.compose and bool(self.editor.toPlainText().strip())
        self.review_button.setEnabled(enabled)
        self.read_sign_button.setEnabled(enabled)

    def _begin_teaching(self):
        self.sign_speech.stop()
        self.teacher.start()
        self.sign_heading.setText("Қимылға сөз үйрету")
        self.sign_stack.setCurrentWidget(self.teacher)
        self._sign_actions()
        self.teacher.word.setFocus()

    def _end_teaching(self):
        self.sign_heading.setText("Сіздің хабарыңыз")
        self.sign_stack.setCurrentWidget(self.compose)
        self._sign_actions()

    def _begin_vocabulary(self):
        if self.vocabulary is None:
            from .gesture_vocabulary_ui import GestureVocabularyPanel
            self.vocabulary = GestureVocabularyPanel()
            self.vocabulary.committed.connect(self._use_vocabulary)
            self.vocabulary.back_requested.connect(self._leave_vocabulary)
            self.vocabulary.title_changed.connect(self.sign_heading.setText)
        if self.sign_stack.indexOf(self.vocabulary) < 0:
            self.sign_stack.addWidget(self.vocabulary)
        self.sign_speech.stop()
        self.camera_preview.set_vocabulary_mode(True)
        self.vocabulary.reset_prefix()
        self.sign_stack.setCurrentWidget(self.vocabulary)
        self.sign_heading.setText(self.vocabulary.title)
        self.read_sign_button.hide()
        self.review_button.hide()
        self._sign_actions()
        self.vocabulary.language_box.setFocus()

    def _vocabulary_gesture(self, gesture):
        if self.vocabulary is not None and self.sign_stack.currentWidget() is self.vocabulary:
            self.vocabulary.select_gesture(gesture)

    def _leave_vocabulary(self):
        self.camera_preview.set_vocabulary_mode(False)
        self.sign_stack.setCurrentWidget(self.compose)
        if self.vocabulary is not None:
            self.sign_stack.removeWidget(self.vocabulary)
        self.sign_heading.setText("Сіздің хабарыңыз")
        self.read_sign_button.show()
        self.review_button.show()
        self._sign_actions()

    def _use_vocabulary(self, text):
        self._leave_vocabulary()
        self._add_gesture(text, self.vocabulary.language)
        self.editor.setFocus()

    def _video_sign(self):
        from .sign_video_dialog import SignVideoDialog

        camera_was_running = self.camera_preview.camera is not None
        device_id = self.camera_preview.device_picker.currentData()
        self.camera_preview.stop()
        try:
            dialog = SignVideoDialog(self)
            if camera_was_running:
                def start_camera():
                    if not dialog.isVisible():
                        return
                    picker = dialog.preview.device_picker
                    for index in range(picker.count()):
                        if picker.itemData(index) == device_id and device_id is not None:
                            picker.setCurrentIndex(index)
                            dialog.preview.toggle()
                            break

                QTimer.singleShot(0, dialog, start_camera)
            try:
                if dialog.exec() == QDialog.Accepted and dialog.text_result:
                    self._add_gesture(dialog.text_result, dialog.language_result)
            finally:
                dialog.deleteLater()
        finally:
            if camera_was_running and self.isVisible():
                self.camera_preview.toggle()

    def _spell_message(self):
        from .gesture_keyboard import SpellingDialog

        camera_was_running = self.camera_preview.camera is not None
        self.camera_preview.stop()
        dialog = SpellingDialog(self)
        if camera_was_running:
            QTimer.singleShot(0, dialog.keyboard.camera_preview.toggle)
        if dialog.exec() == QDialog.Accepted:
            self._add_gesture(dialog.message)
        dialog.deleteLater()

    def reset_sign_session(self):
        self.camera_preview.stop()
        if self.vocabulary is not None:
            self.vocabulary.reset_session()
            self._leave_vocabulary()
        self.camera_preview.speed.setCurrentIndex(0)
        self.teacher.cancel()
        self.teacher.word.clear()
        self.camera_preview.personal.clear()
        self.message_language = "kk"
        self.editor.clear()
        self.sign_speech.stop()
        self.auto_speak.setChecked(False)
        self.speech_note.clear()

    def _add_gesture(self, phrase, language="kk"):
        self.message_language = language
        self._insert_gesture_text(phrase)
        if self.auto_speak.isChecked():
            self.sign_speech.enqueue(phrase, language)

    def _insert_gesture_text(self, phrase):
        cursor = self.editor.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        if self.editor.toPlainText() and not self.editor.toPlainText()[-1].isspace():
            cursor.insertText(" ")
        cursor.insertText(phrase)
        self.editor.setTextCursor(cursor)

    def hideEvent(self, event):
        if self.mode == "sign":
            self.sign_speech.stop()
            self.auto_speak.setChecked(False)
            if self.camera_preview.vocabulary_mode:
                self.vocabulary.reset_prefix()
            if self.camera_preview.teaching:
                self.teacher.cancel()
        super().hideEvent(event)


class ResultScreen(BaseScreen):
    reply_requested = Signal(str)

    def __init__(self, store: PhraseStore):
        super().__init__()
        self.store = store
        self.confirmed_text = ""
        self.message_language = "kk"
        self.body.addWidget(StepBar(2))
        self.body.addWidget(PageTitle("ХАБАРДЫ ТЕКСЕРУ", "Мағынасын тексеріңіз", "Ештеңе автоматты түрде жіберілмейді және дыбысталып оқылмайды."))
        panel = SoftPanel()
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(24, 24, 24, 24)
        self.message = QLabel("«Маған қызметкердің көмегі керек»." )
        self.message.setTextFormat(Qt.PlainText)
        self.message.setStyleSheet(f"font-size: 24px; font-weight: 700; color: {COLORS['text']};")
        self.message.setWordWrap(True)
        pl.addWidget(self.message)
        pl.addWidget(QLabel("Қызметкер хабарды тек растаудан кейін алады."))
        pl.addStretch(1)
        self.body.addWidget(panel, 1)
        self.ai_panel = SoftPanel()
        ai_layout = QVBoxLayout(self.ai_panel)
        ai_layout.setContentsMargins(24, 16, 24, 16)
        ai_title = QLabel("ЖИ талдауы және ұсыныс")
        ai_title.setObjectName("sectionTitle")
        ai_layout.addWidget(ai_title)
        self.ai_result = QLabel("Хабар енгізілгенде ЖИ ұсынысы осында көрінеді.")
        self.ai_result.setTextFormat(Qt.PlainText)
        self.ai_result.setWordWrap(True)
        ai_layout.addWidget(self.ai_result)
        self.body.addWidget(self.ai_panel)
        controls = QHBoxLayout()
        self.speech = SpeechOutput(self)
        speech_status = QLabel()
        speech_status.setWordWrap(True)
        speech_status.setObjectName("small")
        self.speech.status_changed.connect(speech_status.setText)
        self.body.addWidget(speech_status)
        listen = Button("Дыбыстап оқу")
        listen.clicked.connect(lambda: self.speech.speak(self.confirmed_text, self.message_language))
        controls.addWidget(listen)
        illustrate = Button("Суретпен көрсету")
        illustrate.clicked.connect(lambda: self.picture_requested.emit(self.confirmed_text))
        controls.addWidget(illustrate)
        confirm = Button("Растау және жіберу", True)
        confirm.clicked.connect(lambda: self.reply_requested.emit(self.confirmed_text))
        controls.addWidget(confirm)
        self.body.addLayout(controls)
        back = Button("Тәсілді өзгерту")
        back.clicked.connect(self.home_requested)
        self.add_footer(back)

    def set_message(self, message: str, language="kk"):
        self.confirmed_text = message
        self.message_language = language
        self.message.setText(f"«{message}»")
        analysis = LocalPhraseAI(self.store.all()).analyze(message)
        self.ai_result.setText(analysis.summary())


class ReplyScreen(BaseScreen):
    client_requested = Signal(str)

    def __init__(self, store: PhraseStore | None = None):
        super().__init__()
        self.store = store
        self.body.addWidget(StepBar(3))
        self.body.addWidget(PageTitle("ДИАЛОГ • ҚЫЗМЕТКЕР ЖАУАБЫ", "Жауапты дайындаңыз", "Жауапты өзіңізге ыңғайлы түрде таңдаңыз."))
        main = QHBoxLayout()
        visitor = SoftPanel()
        vl = QVBoxLayout(visitor)
        vl.setContentsMargins(24, 24, 24, 24)
        vl.addWidget(QLabel("Келушінің хабары"))
        self.visitor_message = QLabel()
        self.visitor_message.setTextFormat(Qt.PlainText)
        self.visitor_message.setStyleSheet("font-size: 20px; font-weight: 700;")
        self.visitor_message.setWordWrap(True)
        vl.addWidget(self.visitor_message)
        self.clarification = QLabel()
        self.clarification.setWordWrap(True)
        self.clarification.setTextFormat(Qt.PlainText)
        self.clarification.setAccessibleName("Келушінің өтініші және алдыңғы жауап")
        self.clarification.hide()
        vl.addWidget(self.clarification)
        self.draft = ReplyDraft()
        vl.addWidget(self.draft)
        vl.addStretch(1)
        main.addWidget(visitor, 1)
        answer = Surface()
        al = QVBoxLayout(answer)
        al.setContentsMargins(24, 24, 24, 24)
        al.addWidget(QLabel("Сіздің жауабыңыз"))
        self.answer = QTextEdit()
        self.answer.setAcceptRichText(False)
        self.answer.setAccessibleName("Қызметкердің жауабы")
        self.answer.setPlaceholderText("Келушіге арналған жауапты жазыңыз")
        self.draft.applied.connect(self.answer.setPlainText)
        self.answer.textChanged.connect(self.draft.reset)
        al.addWidget(self.answer)
        self.quick_replies = QComboBox()
        self.quick_replies.setAccessibleName("Қызметкердің дайын жауаптары")
        self.quick_replies.setPlaceholderText("Дайын жауапты таңдаңыз")
        self.quick_replies.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.quick_replies.textActivated.connect(self.answer.setPlainText)
        al.addWidget(self.quick_replies)
        self.dictation = SpeechInput()
        self.dictation.transcribed.connect(self.answer.setPlainText)
        al.addWidget(self.dictation)
        al.addStretch(1)
        main.addWidget(answer, 1)
        self.body.addLayout(main, 1)
        send = Button("Жауапты жіберу", True)
        send.setEnabled(False)
        send.clicked.connect(lambda: self.client_requested.emit(self.answer.toPlainText().strip()))
        self.answer.textChanged.connect(lambda: send.setEnabled(bool(self.answer.toPlainText().strip())))
        edit = Button("Жауапты өзгерту")
        edit.clicked.connect(self.answer.setFocus)
        self.add_footer(edit, send)

    def set_message(self, message: str):
        catalog_replies = [p.text for p in self.store.all() if p.direction == "Қ → К"] if self.store else []
        self.quick_replies.clear()
        self.quick_replies.addItems(list(dict.fromkeys([*catalog_replies, *REPLIES.values()])))
        self.quick_replies.setCurrentIndex(-1)
        self.visitor_message.setText(message)
        self.draft.set_message(message)
        self.clarification.clear()
        self.clarification.hide()
        self.answer.clear()

    def request_clarification(self, previous_answer: str):
        self.clarification.setText(
            "Келуші «Қысқаша түсіндіріңіз» деп сұрады.\n"
            f"Алдыңғы жауабыңыз\n{previous_answer}"
        )
        self.clarification.show()
        self.draft.set_message("Қайталап түсіндіріңіз. " + self.visitor_message.text())
        self.quick_replies.setCurrentIndex(-1)
        self.answer.clear()
        self.answer.setFocus()


class ClientScreen(BaseScreen):
    clarification_requested = Signal()

    def __init__(self):
        super().__init__()
        self.body.addWidget(PageTitle("КЛИЕНТ МОНИТОРЫ", "Сізге арналған жауап", "Жауап жіберілді"))
        panel = QFrame()
        panel.setStyleSheet(f"background: {COLORS['navy']}; border-radius: 24px;")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(44, 44, 44, 44)
        label = QLabel("Қызметкердің жауабы")
        label.setStyleSheet("color: white; font-size: 18px;")
        pl.addWidget(label)
        self.answer = QLabel()
        self.answer.setTextFormat(Qt.PlainText)
        self.answer.setWordWrap(True)
        self.answer.setStyleSheet("color: white; font-size: 32px; font-weight: 700;")
        pl.addWidget(self.answer)
        pl.addStretch(1)
        self.body.addWidget(panel, 1)
        feedback = QHBoxLayout()
        understood = Button("Түсіндім")
        understood.clicked.connect(self._acknowledge)
        feedback.addWidget(understood)
        clarify = Button("Қысқаша түсіндіріңіз")
        clarify.clicked.connect(self.clarification_requested)
        feedback.addWidget(clarify)
        feedback.addStretch()
        self.body.addLayout(feedback)
        self.acknowledgement = QLabel()
        self.acknowledgement.setObjectName("sectionTitle")
        self.acknowledgement.setWordWrap(True)
        self.acknowledgement.hide()
        self.body.addWidget(self.acknowledgement)
        back = Button("Диалогқа оралу")
        back.clicked.connect(self.home_requested)
        self.speech = SpeechOutput(self)
        speech_status = QLabel()
        speech_status.setObjectName("small")
        speech_status.setWordWrap(True)
        self.speech.status_changed.connect(speech_status.setText)
        self.body.addWidget(speech_status)
        listen = Button("Жауапты дыбыстап оқу")
        listen.clicked.connect(lambda: self.speech.speak(self.answer.text()))
        end = Button("Сеансты аяқтау", True)
        end.clicked.connect(self.logout_requested)
        illustrate = Button("Суретпен көрсету")
        illustrate.clicked.connect(lambda: self.picture_requested.emit(self.answer.text()))
        self.add_footer(back, listen, illustrate, end)

    def show_answer(self, message: str):
        self.answer.setText(message)
        self.acknowledgement.clear()
        self.acknowledgement.hide()

    def _acknowledge(self):
        self.acknowledgement.setText("Келушінің жауабы · Түсіндім, рақмет.")
        self.acknowledgement.show()


class LibraryScreen(BaseScreen):
    add_requested = Signal()
    edit_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(self, store: PhraseStore):
        super().__init__()
        self.store = store
        self.body.addWidget(PageTitle("КІТАПХАНА", "Фразалар каталогы",
                                      "Жиі қолданатын фразаларды сақтаңыз. Жергілікті ЖИ осы каталог арқылы хабарға ұқсас фразаларды табады."))
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Мәтін немесе ID бойынша іздеу")
        self.search.setAccessibleName("Фразаның мәтінін немесе ID нөмірін іздеу")
        filters.addWidget(self.search, 2)
        self.category = QComboBox()
        self.category.setAccessibleName("Санат бойынша сүзу")
        filters.addWidget(self.category)
        add = Button("+  Фраза қосу", True)
        add.clicked.connect(self.add_requested)
        filters.addWidget(add)
        clear = Button("Сүзгіні тазалау")
        clear.clicked.connect(self._clear_filters)
        filters.addWidget(clear)
        self.body.addLayout(filters)
        self.table = QTableWidget(0, 6)
        self.table.setAccessibleName("Каталогтағы фразалар")
        self.table.setHorizontalHeaderLabels(["ID", "Фраза мәтіні", "Санат", "Бағыт", "Мәтін тілі", "Ым тілі"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 80)
        self.table.setColumnWidth(1, 370)
        self.body.addWidget(self.table, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.body.addWidget(self.status)
        back = Button("Басты бетке оралу")
        back.clicked.connect(self.home_requested)
        self.edit_button = Button("Өңдеу")
        self.edit_button.clicked.connect(lambda: self._edit_row(self.table.currentRow(), 0))
        self.delete_button = Button("Жою")
        self.delete_button.setObjectName("danger")
        self.delete_button.clicked.connect(self._confirm_delete)
        self.add_footer(back, self.edit_button, self.delete_button)
        self.table.cellDoubleClicked.connect(self._edit_row)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.search.textChanged.connect(self.refresh)
        self.category.currentTextChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        selected = self.table.item(self.table.currentRow(), 0)
        selected_id = selected.text() if selected else None
        current_category = self.category.currentText()
        categories = ["Барлығы", *self.store.categories()]
        if categories != [self.category.itemText(i) for i in range(self.category.count())]:
            self.category.blockSignals(True)
            self.category.clear()
            self.category.addItems(categories)
            if current_category in categories:
                self.category.setCurrentText(current_category)
            self.category.blockSignals(False)
        rows = self.store.all(self.search.text(), self.category.currentText())
        self.table.setCurrentCell(-1, -1)
        self.table.setRowCount(len(rows))
        for i, phrase in enumerate(rows):
            values = [phrase.phrase_id, phrase.text, phrase.category, phrase.direction, phrase.text_language, phrase.sign_language]
            for j, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(i, j, item)
            if phrase.phrase_id == selected_id:
                self.table.selectRow(i)
        self._selection_changed()
        if rows:
            self.status.setText(f"Табылған фразалар саны — {len(rows)}. Өңдеу немесе жою үшін бір жолды таңдаңыз.")
        elif self.search.text().strip() or self.category.currentIndex() > 0:
            self.status.setText("Сәйкес фраза табылмады. Іздеу сөзін өзгертіңіз немесе сүзгіні тазалаңыз.")
        else:
            self.status.setText("Каталог бос. Алғашқы жазбаны енгізу үшін «Фраза қосу» батырмасын басыңыз.")

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def _clear_filters(self):
        self.search.clear()
        self.category.setCurrentIndex(0)

    def _selection_changed(self):
        selected = bool(self.table.selectionModel().selectedRows())
        self.edit_button.setEnabled(selected)
        self.delete_button.setEnabled(selected)

    def _confirm_delete(self):
        item = self.table.item(self.table.currentRow(), 0)
        if not item:
            return
        phrase = self.store.get(item.text())
        if phrase is None:
            self.refresh()
            return
        dialog = DeleteScreen(phrase, self)
        confirmed = dialog.exec() == QDialog.Accepted
        dialog.deleteLater()
        if not confirmed:
            return
        try:
            self.store.delete(phrase.phrase_id, expected=phrase)
        except (ValueError, sqlite3.Error) as exc:
            self.refresh()
            self.status.setText(str(exc) if isinstance(exc, ValueError) else "Фраза жойылмады. Деректер базасын тексеріп, қайталаңыз.")
            return
        self.refresh()
        self.status.setText(f"{phrase.phrase_id} жойылды. " + self.status.text())

    def _edit_row(self, row: int, _column: int):
        item = self.table.item(row, 0)
        if item:
            self.edit_requested.emit(item.text())


class PhraseFormScreen(BaseScreen):
    saved = Signal()

    def __init__(self, store: PhraseStore, editing_id: str | None = None):
        super().__init__()
        self.store = store
        self.original = store.get(editing_id) if editing_id is not None else None
        is_edit = editing_id is not None
        self.body.addWidget(PageTitle("КАТАЛОГ", "Фразаны өзгерту" if is_edit else "Фраза қосу"))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)
        self.id_input = QLineEdit(editing_id or "")
        self.id_input.setReadOnly(True)
        self.id_input.setPlaceholderText("Сақтаған кезде беріледі")
        self.text_input = QLineEdit()
        self.text_input.setPlaceholderText("Фраза мәтінін енгізіңіз")
        self.category_input = QComboBox()
        self.category_input.setEditable(True)
        categories = dict.fromkeys(["Жалпы", "Көмек", "ЦОН", "Банк", "Касса", "Медицина", *store.categories()])
        self.category_input.addItems(categories)
        self.direction_input = QComboBox()
        self.direction_input.addItems(["К → Қ", "Қ → К"])
        self.video_input = QComboBox()
        self.video_input.addItems(["Видео жоқ", "Тексеруге жіберілді", "Тексерілді"])
        form.addRow("ID · автоматты түрде", self.id_input)
        form.addRow("Фраза мәтіні *", self.text_input)
        form.addRow("Санатты таңдаңыз немесе жазыңыз *", self.category_input)
        form.addRow("Қарым-қатынас бағыты *", self.direction_input)
        form.addRow("Мәтін тілі", QLabel(self.original.text_language if self.original else "Қазақша"))
        form.addRow("Ым тілі", QLabel(self.original.sign_language if self.original else "Қазақ ым тілі"))
        form.addRow("Видео / тексеру", self.video_input)
        self.body.addLayout(form)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.body.addWidget(self.error)
        if (phrase := self.original):
            self.text_input.setText(phrase.text)
            self.category_input.setCurrentText(phrase.category)
            for field, value in ((self.direction_input, phrase.direction), (self.video_input, phrase.video_status)):
                if field.findText(value) < 0:
                    field.addItem(value)
                field.setCurrentText(value)
        back = Button("Болдырмау")
        back.clicked.connect(self.home_requested)
        self.save_button = Button("Өзгерістерді сақтау" if is_edit else "Фразаны сақтау", True)
        self.save_button.clicked.connect(self._save)
        self.add_footer(back, self.save_button)
        if is_edit and self.original is None:
            self.error.setText("Бұл фраза каталогтан жойылған.")
            self.save_button.setEnabled(False)

    def _save(self):
        fields = (self.text_input.text(), self.category_input.currentText(),
                  self.direction_input.currentText(), self.video_input.currentText())
        try:
            if self.original:
                self.store.update(self.original, *fields)
            else:
                self.store.create(*fields)
        except ValueError as exc:
            self.error.setText(str(exc))
            return
        except sqlite3.Error:
            self.error.setText("Фраза сақталмады. Деректер базасын тексеріп, қайталаңыз.")
            return
        self.save_button.setEnabled(False)
        self.saved.emit()


class SettingsScreen(BaseScreen):
    applied = Signal()

    def __init__(self):
        super().__init__()
        self.body.addWidget(PageTitle("СЕАНС ПАРАМЕТРЛЕРІ", "Баптаулар", "Қарым-қатынас тәсілдерін өзгерту ағымдағы диалогты өшірмейді."))
        content = QHBoxLayout()
        access = SoftPanel()
        al = QVBoxLayout(access)
        al.setContentsMargins(24, 24, 24, 24)
        title = QLabel("Қолжетімділік")
        title.setObjectName("sectionTitle")
        al.addWidget(title)
        al.addWidget(QLabel("Интерфейс тілі · Қазақша"))
        self.text_sizes = QComboBox()
        self.text_sizes.setAccessibleName("Мәтін өлшемі")
        self.text_sizes.addItems(["Қалыпты · 100%", "Үлкейтілген · 125%"])
        preference = text_size()
        self.text_sizes.setCurrentIndex(int(preference.large))
        self.text_sizes.currentIndexChanged.connect(lambda index: preference.set_large(index == 1))
        preference.changed.connect(self._sync_text_size)
        size_label = QLabel("Мәтін өлшемі")
        size_label.setBuddy(self.text_sizes)
        al.addWidget(size_label)
        al.addWidget(self.text_sizes)
        al.addStretch(1)
        devices = SoftPanel()
        dl = QVBoxLayout(devices); dl.setContentsMargins(24, 24, 24, 24)
        dtitle = QLabel("Құрылғылар"); dtitle.setObjectName("sectionTitle"); dl.addWidget(dtitle)
        dl.addWidget(QLabel("Камера")); dl.addWidget(QLabel("Камераны «Ым тілі» экранында таңдап, қосыңыз."))
        self.microphone = QLabel()
        self.output_device = QLabel()
        self.microphone.setWordWrap(True)
        self.output_device.setWordWrap(True)
        dl.addWidget(QLabel("Микрофон"))
        dl.addWidget(self.microphone)
        dl.addWidget(QLabel("Дыбыс шығатын құрылғы"))
        dl.addWidget(self.output_device)
        dl.addWidget(QLabel("Дыбыстап оқу деңгейі"))
        volume = QSpinBox()
        volume.setRange(0, 100)
        volume.setValue(SpeechOutput.volume())
        volume.setSuffix("%")
        volume.setAccessibleName("Қолданбаның дыбыс деңгейі")
        volume.valueChanged.connect(SpeechOutput.set_volume)
        dl.addWidget(volume)
        preview = QLabel("Алдын ала қарау\n\nБұл мәтінді оқу сізге ыңғайлы ма?")
        preview.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {COLORS['text']};")
        dl.addWidget(preview); dl.addStretch(1)
        content.addWidget(access, 1); content.addWidget(devices, 1)
        self.body.addLayout(content, 1)
        back = Button("Диалогқа оралу"); back.clicked.connect(self.home_requested)
        apply = Button("Баптауларды қолдану", True); apply.clicked.connect(self.applied)
        self.add_footer(back, apply)

    def _sync_text_size(self, large):
        self.text_sizes.setCurrentIndex(int(large))

    def showEvent(self, event):
        super().showEvent(event)
        self.microphone.setText(QMediaDevices.defaultAudioInput().description() or "Микрофон табылмады")
        self.output_device.setText(QMediaDevices.defaultAudioOutput().description() or "Дыбыс құрылғысы табылмады")


class DeleteScreen(QDialog):
    def __init__(self, phrase: Phrase, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Фразаны каталогтан жою")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        title = QLabel("Бұл фразаны біржола жоясыз ба?")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        detail = QLabel(f"{phrase.phrase_id} · {phrase.text}")
        detail.setTextFormat(Qt.PlainText)
        detail.setWordWrap(True)
        layout.addWidget(detail)
        buttons = QHBoxLayout()
        back = Button("Болдырмау")
        back.setDefault(True)
        back.clicked.connect(self.reject)
        buttons.addWidget(back)
        remove = Button("Фразаны жою")
        remove.setObjectName("danger")
        remove.setAutoDefault(False)
        remove.clicked.connect(self.accept)
        buttons.addWidget(remove)
        layout.addLayout(buttons)


class HelpDialog(QDialog):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Қызметкерге көрсету")
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(18)
        title = QLabel("Маған көмек керек")
        title.setObjectName("title")
        title.setWordWrap(True)
        layout.addWidget(title)
        body = QLabel("Осы экранды жаныңыздағы қызметкерге көрсетіңіз.")
        body.setObjectName("body")
        body.setWordWrap(True)
        layout.addWidget(body)
        buttons = QDialogButtonBox()
        buttons.addButton("Қызметкер келді", QDialogButtonBox.AcceptRole)
        buttons.addButton("Артқа", QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class MapScreen(BaseScreen):
    def __init__(self):
        super().__init__()
        self.body.addWidget(PageTitle("SIGNBRIDGE", "Бағдарлама картасы", "Терминалдың негізгі бөлімдері мен қолжетімді әрекеттері."))
        list_widget = QListWidget()
        list_widget.setWordWrap(True)
        list_widget.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        list_widget.setSpacing(6)
        for item in [
            "Кіру → атыңызды жазу, айту немесе қол қимылымен әріптеу → PIN-код. Барлық бөлімге кіру үшін аккаунт қажет. Google аккаунтын да, логин мен құпиясөзді де қолдануға болады.",
            "Хабар енгізу → қол қимылын көрсету, мәтін жазу немесе микрофонмен айту → танылған мәтінді тексеріп, растау.",
            "Қызметкердің жауабы → жауап жазу, айту немесе ЖИ ұсынысын таңдау → өңдеп, келушіге көрсету.",
            "Мәтіннен сурет → ойды жазу немесе дайын карточка таңдау → суретті толық экранға шығару.",
            "ЖИ-бот → сұрақ қою → жауапты оқу немесе суретпен көрсету.",
            "Тәсілдерді салыстыру → өзіңізге қолайлы жағдайларды белгілеу → төрт тәсілдің ұпайын салыстырып, қолайлысын ашу.",
            "Хабарды ЖИ-мен талдау → хабар жазу → санат пен оның себебін тексеру немесе модельді үш дерек жиынында сынау.",
            "Келуші жауабы → «Түсіндім» немесе «Қысқаша түсіндіріңіз» → қызметкер жауабын нақтылай алады.",
            "Фразалар каталогы → іздеу, қосу, өзгерту және өшіру. Баптаулар → мәтін өлшемі мен дыбыс деңгейі.",
            "Сеансты аяқтау → келесі келушінің кіру экраны.",
        ]:
            list_widget.addItem(QListWidgetItem(item))
        self.body.addWidget(list_widget, 1)
        back = Button("Басты бетке оралу"); back.clicked.connect(self.home_requested); self.add_footer(back)
