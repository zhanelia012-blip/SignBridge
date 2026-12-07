import unittest
from collections import Counter

from signbridge.gesture_vocab import (
    CODE_LENGTH, ENTRIES, GESTURE_ORDER, LANGUAGES, compose, format_code,
    lookup, next_options, search,
)


class GestureVocabularyTests(unittest.TestCase):
    def test_camera_paths_match_listed_translated_entries(self):
        self.assertTrue(500 <= len(ENTRIES) <= 1000)
        self.assertEqual(len({e.key for e in ENTRIES}), len(ENTRIES))
        self.assertEqual(len({e.code for e in ENTRIES}), len(ENTRIES))
        counts = Counter(e.code[:i] for e in ENTRIES for i in range(CODE_LENGTH + 1))
        for lang in LANGUAGES:
            self.assertEqual(len({e.text(lang) for e in ENTRIES}), len(ENTRIES))
            for prefix, count in counts.items():
                choices = next_options(prefix, lang)
                if len(prefix) == CODE_LENGTH:
                    self.assertEqual(choices, [])
                    self.assertIsNotNone(lookup(prefix))
                    continue
                self.assertIsNone(lookup(prefix))
                self.assertEqual(sum(c.count for c in choices), count)
                self.assertLessEqual(len(choices), len(GESTURE_ORDER))
                self.assertEqual(len({o.gesture for o in choices}), len(choices))
                for opt in choices:
                    self.assertIn(opt.gesture, GESTURE_ORDER)
                    self.assertTrue(opt.label.strip())
                    child = prefix + (opt.gesture,)
                    self.assertEqual(opt.count, counts[child])
                    if len(child) == CODE_LENGTH:
                        self.assertEqual(lookup(child).text(lang), opt.label)
        self.assertIsNone(lookup(("DoesNotExist",)))
        self.assertFalse(next_options(("DoesNotExist",)))

    def test_search_works_in_any_of_the_three_languages(self):
        for lang, query in (("ru","WATER"),("en","су"),("kk","вода")):
            self.assertEqual(search(query, lang, limit=1)[0].key, "object.water")
        self.assertTrue(search("приемная", "kk"))
        self.assertTrue(search("queue number", "ru"))
        self.assertFalse(search("zzz-unmatched"))
        self.assertEqual(len(search(limit=10)), 10)
        self.assertEqual(search(limit=0), [])
        self.assertIn(" → ", format_code(ENTRIES[0].code, "kk"))

    def test_compose_in_three_languages_and_accept_signed_order(self):
        entries = {entry.key: entry for entry in ENTRIES}

        def check(keys, expected):
            chosen = [entries[k] for k in keys.split()]
            self.assertEqual(tuple(compose(chosen, lang) for lang in LANGUAGES), expected)

        for keys in ("subject.i object.water verb.drink", "subject.i verb.drink object.water"):
            check(keys, ("Мен су ішемін.", "Я пью воду.", "I am drinking water."))
        check("subject.i object.water", ("Маған су керек.", "Мне нужна вода.", "I need water."))
        check("subject.we object.clinic verb.go modifier.now", (
            "Біз қазір емханаға барамыз.", "Мы сейчас идём в поликлинику.", "We are going to the clinic now."))
        check("subject.visitor verb.need object.document question.yesno", (
            "Келушіге құжат керек пе?", "Посетителю нужен документ?", "Does the visitor need a document?"))
        for keys in ("subject.i object.water verb.drink verb.want",
                     "subject.i verb.want verb.drink object.water"):
            check(keys, ("Менің су ішкім келеді.", "Я хочу выпить воду.", "I would like to drink water."))
        check("subject.we object.apple object.banana verb.need", (
            "Бізге алма және банан керек.", "Нам нужны яблоко и банан.", "We need an apple and a banana."))
        check("quick.hello subject.i verb.look object.interpreter quick.thanks", (
            "Сәлеметсіз бе! Мен аудармашыны іздеп жүрмін. Рақмет!",
            "Здравствуйте! Я ищу переводчика. Спасибо!", "Hello! I am looking for an interpreter. Thank you!"))


if __name__ == "__main__":
    unittest.main()
