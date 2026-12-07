import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from qt_fixture import dispose_window
from signbridge.ai import LocalPhraseAI, UNDETERMINED
from signbridge.ai_lab import AILabScreen, CHECK_SETS, CheckResult, evaluate_catalog
from signbridge.chatbot import phrase_suggestion
from signbridge.models import Phrase, PhraseStore, SEED


class ModelEvidenceTest(unittest.TestCase):
    def test_unknown_ambiguous_and_empty_training_do_not_offer_a_phrase(self):
        ambiguous = [Phrase("a", "Үлгі", "Топ A"), Phrase("b", "Үлгі", "Топ B")]
        for phrases, message in [(SEED, "Маған астрономия керек"), (SEED, ""),
                                 (ambiguous, "Үлгі"), ([], "Көмек")]:
            with self.subTest(message=message):
                result = LocalPhraseAI(phrases).analyze(message)
                self.assertIsNone(result.recommendation)
                self.assertEqual(result.category, UNDETERMINED)
                self.assertNotIn("%", result.summary())

    def test_check_sets_are_held_out_and_respond_to_training_changes(self):
        rows, seed_count = evaluate_catalog(SEED)
        self.assertEqual({r.group for r in rows}, set(CHECK_SETS))
        self.assertEqual((len(rows), seed_count), (9, 7))
        missed = [row for row in rows if not row.matched]
        self.assertEqual(len(missed), 1)
        target = missed[0]
        duplicate = Phrase("copy", target.message.upper().rstrip("?") + "!", target.expected)
        identical, count = evaluate_catalog([*SEED, duplicate])
        self.assertEqual(count, seed_count)
        self.assertEqual(identical, rows)
        additional = Phrase("added", "Кезек нөмірін алғым келеді", target.expected)
        revised, count = evaluate_catalog([*SEED, additional])
        self.assertEqual(count, seed_count + 1)
        self.assertTrue(all(row.matched for row in revised))

    def test_user_category_with_unknown_display_name_is_a_real_prediction(self):
        model = LocalPhraseAI([Phrase("sample", "Кино уақытын қарау", UNDETERMINED)])
        analysis = model.analyze("Кино")
        self.assertIsNotNone(analysis.recommendation)
        self.assertFalse(CheckResult("Сынақ", "Кино", UNDETERMINED, analysis).matched)
        self.assertIn(f"«{UNDETERMINED}»", analysis.summary())

    def test_training_and_chat_exclude_explicit_staff_responses_and_keep_legacy_phrases(self):
        staff = Phrase("a", "Құлаққапты үстелден алыңыз.", "Құрылғы", "Қ → К")
        legacy = Phrase("b", "Талонды сұрасам бола ма?", "ЦОН", "")
        model = LocalPhraseAI([staff, legacy])
        self.assertIsNone(model.analyze("құлаққап").recommendation)
        self.assertEqual(model.analyze("талон").recommendation, legacy)
        self.assertEqual(model.analyze("талонды").evidence, ("талонды",))
        self.assertIsNone(phrase_suggestion("Құлаққапты қайдан аламын?", [staff, legacy]))
        rows, count = evaluate_catalog([*SEED, staff])
        self.assertEqual(count, len(LocalPhraseAI(SEED).phrases))
        self.assertFalse(any(row.analysis.recommendation == staff for row in rows))


class AILabScreenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = PhraseStore(Path(temp.name) / "catalog.sqlite3")
        self.addCleanup(self.store.close)
        self.page = AILabScreen(self.store)
        self.page.resize(1100, 760)
        self.page.show()
        self.app.processEvents()
        self.addCleanup(dispose_window, self.page)

    def test_live_review_reads_current_catalog_and_clears_old_choice(self):
        picked = []
        self.page.text_requested.connect(picked.append)
        self.page.message.setText("Маған құлаққап керек")
        self.page.analyze_button.click()
        self.assertFalse(self.page.use_button.isVisible())
        new = Phrase("SB-headset", "Құлаққап беріңізші.", "Құрылғы")
        self.store.upsert(new)
        self.page.analyze_button.click()
        self.assertTrue(self.page.use_button.isVisible())
        self.assertIn("құлаққап", self.page.result.text())
        self.page.use_button.click()
        self.assertEqual(picked, [new.text])
        self.store.delete(new.phrase_id)
        self.page.use_button.click()
        self.assertFalse(self.page.use_button.isVisible())
        self.assertEqual(picked, [new.text])
        self.page.message.setText("талон")
        self.page.analyze_button.click()
        self.page.message.setText("басқа хабар")
        self.assertFalse(self.page.use_button.isVisible())
        self.assertEqual(self.page.result.text(), "")

    def test_display_predictions_and_reset(self):
        self.page.tabs.setCurrentIndex(1)
        self.page.check_button.click()
        self.assertEqual(self.page.table.rowCount(), 9)
        self.assertIn("8/9", self.page.score.text())
        self.assertEqual(self.page.table.item(6, 2).text(), "ЦОН")
        self.assertEqual(self.page.table.item(6, 3).text(), UNDETERMINED)
        self.page.reset()
        self.assertEqual(self.page.table.rowCount(), 0)
        self.assertEqual(self.page.tabs.currentIndex(), 0)
        self.assertFalse(self.page.suggestion)

    def test_deleted_training_set_is_reported_without_recommendation(self):
        for phrase in self.store.all():
            self.store.delete(phrase.phrase_id)
        self.page.message.setText("талон")
        self.page.analyze_button.click()
        self.assertIn("0 фраза", self.page.model_info.text())
        self.assertFalse(self.page.use_button.isVisible())
        self.page.check_button.click()
        self.assertIn("2/9", self.page.score.text())


if __name__ == "__main__":
    unittest.main()
