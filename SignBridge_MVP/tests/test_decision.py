import unittest

from signbridge.decision import CommunicationDecisionModel


class CommunicationDecisionTest(unittest.TestCase):
    def test_ranking_is_explainable(self):
        model = CommunicationDecisionModel()
        ranking = model.rank()
        self.assertEqual({item.name for item in ranking}, {"Ым тілі", "Мәтін", "Дауыс"})
        self.assertEqual(ranking[0].name, "Мәтін")
        self.assertTrue(ranking[0].explanation)


if __name__ == "__main__":
    unittest.main()
