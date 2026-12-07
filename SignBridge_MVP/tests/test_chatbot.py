import unittest

from signbridge.chatbot import CAMERA_HELP, catalog_answer, chat_payload, choose_local_model, prepared_answer
from signbridge.models import Phrase, SEED


class ChatbotTest(unittest.TestCase):
    def test_camera_help_and_missing_model(self):
        self.assertEqual(catalog_answer("Камераны қалай қосамын?", SEED), CAMERA_HELP)
        self.assertIsNone(choose_local_model({"models": []}))

    def test_catalog_uses_current_entries_and_rejects_unrelated_questions(self):
        changed = [Phrase("SB-101", "Кітапхана қайда орналасқан?", "Навигация")]
        self.assertIn(changed[0].text, catalog_answer("Кітапхананы іздеп жүрмін", changed))
        self.assertIn("табылмады", catalog_answer("Мен ғарыш туралы білгім келеді", []))
        self.assertIn("табылмады", catalog_answer("Маған математика керек", SEED))

    def test_catalog_supports_ticket_synonym(self):
        self.assertIn("Талон", catalog_answer("ХҚКО", SEED))

    def test_request_for_polite_ticket_phrase(self):
        answer = prepared_answer("Қызметкерге талон керек деп сыпайы қалай айтамын?", SEED)
        self.assertIn("Сәлеметсіз бе! Талонды қайдан алуға болады?", answer)

    def test_selects_installed_completion_model(self):
        entries = [
            {"name": "embeddinggemma"},
            {"name": "cloud-model:cloud"},
            {"name": "remote", "remote_model": "remote-name"},
            {"name": "small", "capabilities": ["embedding"]},
            {"name": "qwen2.5:3b", "capabilities": ["completion"]},
        ]
        self.assertEqual(choose_local_model({"models": entries}), "qwen2.5:3b")
        self.assertIsNone(choose_local_model({"models": entries[:-1]}))

    def test_chat_sends_question_and_previous_turn(self):
        history = [
            {"role": "user", "content": "Менің сұрағым бар"},
            {"role": "assistant", "content": "Сұрағыңызды жазыңыз"},
            {"role": "user", "content": "Қалай бастаймын?"},
        ]
        request = chat_payload("qwen2.5:3b", history, SEED)
        self.assertEqual(request["messages"][1:], history)
        self.assertEqual(request["model"], "qwen2.5:3b")


if __name__ == "__main__":
    unittest.main()
