"""Offline photo messages used by the communication board."""

from dataclasses import dataclass
from pathlib import Path
import re
import unicodedata

from PySide6.QtGui import QImage


PHOTO_DIR = Path(__file__).resolve().parents[1] / "src" / "assets" / "pictures" / "photos"


@dataclass(frozen=True)
class PhotoCard:
    key: str
    title: str
    phrase: str
    aliases: tuple[str, ...]

    @property
    def path(self):
        return PHOTO_DIR / (self.key + ".jpg")

    def image(self):
        image = QImage(str(self.path))
        return None if image.isNull() else image


CARDS = (
    PhotoCard("water", "Су сұрау", "Маған су керек.",
              ("су", "су керек", "су беріңізші", "су ішкім келеді", "шөлдедім", "су ішу",
               "дайте воды", "хочу пить", "вода", "мне нужна вода", "water", "I need water")),
    PhotoCard("restroom", "Дәретхананы табу", "Дәретхана қайда?",
              ("дәретхана", "әжетхана", "әжетхана қайда", "дәретханаға барғым келеді",
               "где туалет", "туалет", "where is the toilet", "restroom")),
    PhotoCard("help", "Көмек сұрау", "Маған көмек керек.",
              ("көмек", "көмектесіңізші", "көмек керек", "маған қызметкердің көмегі керек",
               "мне нужна помощь", "помогите", "помощь", "I need help", "help")),
    PhotoCard("ticket", "Талон алу", "Талонды қайдан аламын?",
              ("талон", "талон керек", "талон беріңізші", "талонды қайдан алуға болады",
               "талон алыңыз", "дайте талон", "где взять талон", "queue ticket")),
    PhotoCard("write", "Жауапты жазу", "Жауапты жазып беріңізші.",
              ("жазу", "жазып беріңізші", "жауабыңызды жазыңызшы", "напишите ответ",
               "напишите пожалуйста", "напишите", "please write it down")),
    PhotoCard("doctor", "Дәрігерге қаралу", "Маған дәрігер керек.",
              ("дәрігер", "дәрігер керек", "дәрігерге барғым келеді", "нужен врач", "мне нужен врач", "doctor")),
    PhotoCard("documents", "Құжат тапсыру", "Құжаттарымды тапсырғым келеді.",
              ("құжат", "құжаттар", "құжат тапсыру", "құжаттарды қайда тапсырамын", "сдать документы", "documents")),
    PhotoCard("payment", "Картамен төлеу", "Картамен төлегім келеді.",
              ("картамен төлеу", "картамен төлеуге бола ма", "оплата картой", "можно оплатить картой", "pay by card")),
    PhotoCard("bus", "Автобусқа отыру", "Автобус аялдамасы қайда?",
              ("автобус", "аялдама", "аялдама қайда", "где остановка", "автобусная остановка", "bus stop")),
    PhotoCard("phone", "Қоңырау шалу", "Маған қоңырау шалу керек.",
              ("қоңырау шалу", "қоңырау шалғым келеді", "мне надо позвонить", "позвонить", "make a phone call")),
    PhotoCard("exit", "Шығатын есікті табу", "Шығатын есік қайда?",
              ("шығатын есік", "шығу жолы қайда", "шығатын жер қайда", "выход", "где выход", "where is the exit")),
    PhotoCard("cat_tree", "Ағаш жанындағы мысық", "Ағаштың қасында мысық отыр.",
              ("мысық ағаштың жанында отыр", "мысық ағаштың қасында отыр", "ағаш жанындағы мысық",
               "кот сидит рядом с деревом", "a cat sitting beside a tree")),
)


def _normalize(text):
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())
    polite = {"сәлеметсіз", "бе", "өтінемін", "пожалуйста", "здравствуйте", "please"}
    while words and words[0] in polite:
        words.pop(0)
    while words and words[-1] in polite:
        words.pop()
    return " ".join(words)


BY_PHRASE = {_normalize(value): card for card in CARDS for value in (card.title, card.phrase, *card.aliases)}


def find_photo(text):
    # An extra word can reverse the request ("су керек емес") or add another need.
    # For those messages the general illustration path retains the whole sentence.
    return BY_PHRASE.get(_normalize(text))
