import unittest

from signbridge.phone_numbers import normalize_phone, normalize_spoken_phone, phone_vocabulary


class PhoneNumbersTests(unittest.TestCase):
    def test_kazakhstan_formats(self):
        for form in ("+7 (701) 123-45-67", "8 701 123 45 67", "77011234567", "7011234567"):
            with self.subTest(form=form):
                self.assertEqual(normalize_phone(form), "+77011234567")

    def test_international(self):
        self.assertEqual(normalize_phone("+1 (202) 555-0106"), "+12025550106")

    def test_spelling_and_groups(self):
        for s in (
            "плюс жеті жеті нөл бір бір екі үш төрт бес алты жеті",
            "сегіз, жеті жүз бір, жүз жиырма үш, қырық бес, алпыс жеті",
            "плюс семь семь ноль один один два три четыре пять шесть семь",
            "восемь семьсот один сто двадцать три сорок пять шестьдесят семь",
            "plus seven seven oh one one two three four five six seven",
            "plus seven seven hundred one, one hundred twenty three, forty-five, sixty-seven",
            "плюс 7 701 123 45 67",
        ):
            with self.subTest(spoken=s):
                self.assertEqual(normalize_spoken_phone(s), "+77011234567")
        self.assertEqual(normalize_spoken_phone("плюс бір екі нөл екі бес бес бес нөл бір нөл алты"), "+12025550106")

    def test_unknown_or_incomplete_is_rejected(self):
        for s in ("", "+7 77", "7+7011234567", "00000", "+71234567890 ext. 3",
                  "0077011234567", "+1234567890123456"):
            with self.subTest(value=s), self.assertRaises(ValueError):
                normalize_phone(s)
        for s in ("плюс жеті [unk] 7011234567", "семь может 7011234567", "плюс плюс 77011234567"):
            with self.subTest(spoken=s), self.assertRaises(ValueError):
                normalize_spoken_phone(s)

    def test_offline_vocabulary_has_unknown_and_expected_digits(self):
        self.assertTrue({"жеті", "нөл", "[unk]"} <= set(phone_vocabulary("kk")))
        self.assertTrue({"семь", "ноль", "[unk]"} <= set(phone_vocabulary("ru")))
