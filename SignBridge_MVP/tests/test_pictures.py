import json
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from signbridge.picture_art import QUICK, grounded_scene, render_scene, scene_legend, scene_request, symbol_data, word_scene


class IllustrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_cards_have_distinct_artwork_and_preserve_negation(self):
        pictures = []
        for icon, _, phrase in QUICK:
            self.assertTrue(symbol_data(icon))
            scene = word_scene(phrase)
            self.assertIn(icon, [item["symbol"] for item in scene["items"]])
            image = render_scene(scene)
            pictures.append(bytes(image.constBits()))
        self.assertEqual(len(set(pictures)), len(QUICK))
        self.assertEqual(word_scene("Су керек емес")["items"][0]["symbol"], "🚫")
        self.assertIsNone(word_scene("abcdefgh"))

    def test_scene_output_requires_real_pictures_and_keeps_subjects(self):
        text = "Ағаштың қасында мысық отыр."
        wrong = {"background": "outside", "items": [{"symbol": "🚂"}]}
        corrected = grounded_scene(text, wrong)
        self.assertEqual([i["symbol"] for i in corrected["items"]], ["🌳", "🐈"])
        centered = {"background": "plain", "items": [
            {"symbol": sym, "x": 50, "y": 50, "size": 40} for sym in ("🌳", "🐈", "💧")]}
        grounded = grounded_scene(text, centered)
        self.assertEqual([i["symbol"] for i in grounded["items"]], ["🌳", "🐈"])
        self.assertGreater(abs(grounded["items"][0]["x"] - grounded["items"][1]["x"]), 25)
        self.assertIsNotNone(render_scene(corrected))
        self.assertIsNone(render_scene({"items": [{"symbol": ["bad"]}, {"symbol": "not-an-image"}]}))
        self.assertIn("🐈", json.dumps(scene_request("model", text), ensure_ascii=False))

    def test_free_text_counts_and_labels_survive_model_repetition(self):
        text = "Екі кітап пен үш алма."
        generated = {"items": [{"symbol": "📖📖", "label": "Қате атау"},
                               {"symbol": "🍎🍎🍎"}, {"symbol": "🍎"}, {"symbol": "💧", "source": "алма", "label": "Су"}]}
        scene = grounded_scene(text, generated)
        self.assertTrue(scene["from_model"])
        self.assertEqual(scene_legend(scene), "2 кітап · 3 алма")
        self.assertEqual([i["symbol"] for i in scene["items"]], ["📖", "🍎"])
        self.assertIsNotNone(render_scene(scene))
        self.assertEqual(scene_legend(word_scene("Он екі кітап")), "12 кітап")
        two = render_scene(word_scene("Екі қызыл алма")).copy(0, 0, 800, 260)
        three = render_scene(word_scene("Үш алма")).copy(0, 0, 800, 260)
        self.assertNotEqual(bytes(two.constBits()), bytes(three.constBits()))
        self.assertIsNotNone(render_scene(word_scene("0 кітап")))
        self.assertEqual(scene_legend(None), "")

    def test_free_text_new_subject_requires_evidence_and_preserves_negative(self):
        scene = grounded_scene("Маған екі қолшатыр керек емес.", {"items": [
            {"symbol": "☂️", "source": "қолшатыр", "label": "Қолшатыр"},
            {"symbol": "🌧️", "source": "жаңбыр", "label": "Жаңбыр"}]})
        self.assertEqual(scene_legend(scene), "Керек емес · 2 қолшатыр")
        self.assertEqual(len(scene["items"]), 2)
        wrong_art = grounded_scene("Маған екі қолшатыр керек емес.", {"items": [
            {"symbol": "👩‍🔧", "label": "Қолшатыр", "source": "қолшатыр"}]})
        self.assertEqual([i["symbol"].replace("\ufe0f", "") for i in wrong_art["items"]], ["🚫", "☂"])
        self.assertEqual(scene_legend(wrong_art), "Керек емес · 2 қолшатыр")
        self.assertIsNone(grounded_scene("abcdefgh", {"items": [{"symbol": "☂️", "source": "жаңбыр", "label": "Қолшатыр"}]}))

    def test_busy_scene_uses_two_rows_of_readable_subjects(self):
        text = "Ит, мысық, ағаш, гүл және алма."
        scene = grounded_scene(text, {"items": [{"symbol": s} for s in ("🐕", "🐈", "🌳", "🌷", "🍎")]})
        self.assertEqual(len(set(i["y"] for i in scene["items"])), 2)
        self.assertTrue(all(i["size"] >= 30 for i in scene["items"]))
