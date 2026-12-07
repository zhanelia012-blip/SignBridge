import unittest

from signbridge.ai import LocalPhraseAI
from signbridge.models import SEED


class LocalPhraseAITest(unittest.TestCase):
    def setUp(self):
        self.model = LocalPhraseAI(SEED)

    def test_help_message(self):
        result = self.model.analyze("Маған қызметкердің көмегі керек")
        self.assertEqual(result.category, "Көмек")
        self.assertIsNotNone(result.recommendation)

    def test_ticket_message(self):
        result = self.model.analyze("Талонды қайдан алуға болады")
        self.assertEqual(result.category, "ЦОН")

    def test_payment_message(self):
        result = self.model.analyze("Мен қызмет ақысын төлегім келеді")
        self.assertEqual(result.category, "Касса")


if __name__ == "__main__":
    unittest.main()
