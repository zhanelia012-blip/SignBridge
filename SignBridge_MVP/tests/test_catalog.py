import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPushButton

from qt_fixture import dispose_window
from signbridge.models import Phrase, PhraseStore
from signbridge.screens import DeleteScreen, LibraryScreen, PhraseFormScreen


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name, "catalog.sqlite3")
        self.store = PhraseStore(self.path)
        self.addCleanup(self.store.close)

    def page(self, screen):
        screen.show()
        self.app.processEvents()
        self.addCleanup(dispose_window, screen)
        return screen

    def test_new_forms_allocate_ids_at_save_and_reject_blank_inputs(self):
        self.store.upsert(Phrase("SB-OLD", "Архив", "Бұрынғы санат"))
        first = self.page(PhraseFormScreen(self.store))
        second = self.page(PhraseFormScreen(self.store))
        first.text_input.setText("  ")
        first.save_button.click()
        self.assertIn("мәтінін", first.error.text())
        first.text_input.setText(" Кітапханаға қалай барамын? ")
        first.category_input.setCurrentText(" ")
        first.save_button.click()
        self.assertIn("санат", first.error.text())
        first.category_input.setCurrentText(" Бағыт ")
        first.save_button.click()
        second.text_input.setText("Аялдама қайда?")
        second.save_button.click()
        self.assertEqual(self.store.get("SB-011").text, "Кітапханаға қалай барамын?")
        self.assertEqual(self.store.get("SB-011").category, "Бағыт")
        self.assertEqual(self.store.get("SB-012").text, "Аялдама қайда?")
        self.assertEqual(self.store.get("SB-OLD").text, "Архив")

    def test_search_edit_cancel_delete_with_filter_and_reopen(self):
        phrase = Phrase("OWN-1", "ӨЗІМНІҢ 50% ЖЕҢІЛДІГІМ", "Төлем", text_language="Аралас")
        self.store.upsert(phrase)
        library = self.page(LibraryScreen(self.store))
        library.search.setText("жеңілдігім")
        library.category.setCurrentText("Төлем")
        library.refresh()
        self.assertEqual(library.table.rowCount(), 1)
        self.assertFalse(library.edit_button.isEnabled())
        library.table.selectRow(0)
        calls = []
        library.edit_requested.connect(calls.append)
        library.table.cellDoubleClicked.emit(0, 1)
        self.assertEqual(calls, ["OWN-1"])
        form = self.page(PhraseFormScreen(self.store, calls[0]))
        form.text_input.setText("Картадағы жеңілдігім 10%.")
        form.save_button.click()
        library.refresh()
        self.assertEqual(library.table.item(0, 1).text(), "Картадағы жеңілдігім 10%.")
        self.assertEqual(self.store.get("OWN-1").text_language, "Аралас")
        self.assertEqual([p.phrase_id for p in self.store.all("%")], ["OWN-1"])

        def click_dialog(label):
            dialog = QApplication.activeModalWidget()
            if not isinstance(dialog, DeleteScreen):
                if dialog:
                    dialog.reject()
                return
            next(b for b in dialog.findChildren(QPushButton) if b.text() == label).click()

        QTimer.singleShot(0, lambda: click_dialog("Болдырмау"))
        library.delete_button.click()
        self.assertIsNotNone(self.store.get("OWN-1"))
        QTimer.singleShot(0, lambda: click_dialog("Фразаны жою"))
        library.delete_button.click()
        self.assertEqual(library.table.rowCount(), 0)
        self.assertIn("жойылды", library.status.text())
        self.assertEqual(library.category.currentText(), "Барлығы")
        self.assertEqual(library.search.text(), "жеңілдігім")
        reopened = PhraseStore(self.path)
        self.addCleanup(reopened.close)
        self.assertIsNone(reopened.get("OWN-1"))

    def test_empty_catalog_stays_empty_across_restarts(self):
        for phrase in self.store.all():
            self.store.delete(phrase.phrase_id)
        self.store.connection.execute("PRAGMA user_version = 0")
        reopened = PhraseStore(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.all(), [])
        library = self.page(LibraryScreen(reopened))
        self.assertIn("Каталог бос", library.status.text())
        self.assertFalse(library.delete_button.isEnabled())

    def test_staff_seed_directions_and_one_time_migration(self):
        staff_ids = {"SB-007", "SB-008", "SB-010"}
        self.assertEqual(len(self.store.all()), 10)
        self.assertEqual({p.phrase_id for p in self.store.all() if p.direction == "Қ → К"}, staff_ids)
        with self.store.connection:
            self.store.connection.execute("UPDATE phrases SET direction = 'К → Қ'")
            self.store.connection.execute("PRAGMA user_version = 0")
            self.store.connection.execute(
                "UPDATE phrases SET video_status = 'Тексерілді' WHERE phrase_id = 'SB-010'"
            )
            self.store.connection.execute("DELETE FROM phrases WHERE phrase_id = 'SB-008'")
        migrated = PhraseStore(self.path)
        self.addCleanup(migrated.close)
        self.assertEqual(migrated.get("SB-007").direction, "Қ → К")
        self.assertIsNone(migrated.get("SB-008"))
        self.assertEqual(migrated.get("SB-010").direction, "К → Қ")
        self.assertEqual(migrated.get("SB-010").video_status, "Тексерілді")
        self.assertEqual(len(migrated.all()), 9)
        # Deliberately restoring the former direction must survive another startup.
        phrase = migrated.get("SB-007")
        migrated.update(phrase, phrase.text, phrase.category, "К → Қ", phrase.video_status)
        reopened = PhraseStore(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.get("SB-007").direction, "К → Қ")

    def test_stale_update_and_delete_preserve_newer_record(self):
        first = self.store.get("SB-001")
        self.store.update(first, "Жаңа мәтін", first.category, first.direction, first.video_status)
        with self.assertRaises(ValueError):
            self.store.update(first, "Ескі мәтін", first.category, first.direction, first.video_status)
        with self.assertRaises(ValueError):
            self.store.delete(first.phrase_id, expected=first)
        self.assertEqual(self.store.get(first.phrase_id).text, "Жаңа мәтін")
