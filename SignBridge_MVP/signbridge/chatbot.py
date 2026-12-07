"""Local chat model selection, context, and offline catalog answers."""

from __future__ import annotations

import re

from .ai import LocalPhraseAI
from .models import Phrase


CAMERA_HELP = (
    "Басты беттен «Ым тілі» бөлімін ашып, «Камераны қосу» батырмасын басыңыз. "
    "Экрандағы тізімнен бір қимылды таңдап, бір қолыңызбен анық көрсетіңіз. "
    "Танылған сөзді тексеріңіз. Қажет болса мәтінді өзгертіп, «Мәтінді тексеру» батырмасын басыңыз."
)
CATALOG_HELP = (
    "Басты беттегі «Фразалар каталогы» батырмасын басыңыз. "
    "Іздеу өрісіне фразаның бір сөзін жазыңыз немесе санатты таңдаңыз."
)
TEXT_HELP = (
    "Басты беттен «Мәтін» бөлімін таңдаңыз. "
    "Хабарыңызды жазып, «Мәтінді тексеру» батырмасын басыңыз. "
    "Келесі экранда мәтінді тексеріп, «Растау және жіберу» батырмасын басыңыз."
)
CATEGORY_TERMS = {
    "ЦОН": ("талон", "кезек", "хқко", "цон"),
    "Касса": ("касса", "төле", "төлем", "ақша", "ақы"),
    "Көмек": ("көмек", "көмег", "қызметкер", "жәрдем"),
    "Медицина": ("дәрігер", "емхана", "медицина", "кабинет"),
    "Банк": ("банк", "анықтама"),
}


def app_help(question: str) -> str | None:
    words = re.findall(r"\w+", question.casefold())
    if any(word.startswith(("сәлем", "салем", "привет")) for word in words) and (
        len(words) <= 3 or "қалай көмектесе ала" in question.casefold()
    ):
        return "Сәлеметсіз бе! Қандай хабар жеткізгіңіз келеді? Камераны қосуға немесе каталогтан фраза табуға көмектесе аламын."
    if any(word.startswith(("камера", "бейнекамера")) for word in words):
        return CAMERA_HELP
    if any(word.startswith(("сурет", "картина", "картинк", "пиктограмма")) for word in words):
        return "«Мәтіннен сурет» бөлімінде дайын фотокарточканы басыңыз немесе хабар жазып, «Суретпен көрсету» батырмасын таңдаңыз."
    if any(word.startswith(("тіркел", "профиль", "авторизац")) for word in words):
        return "«Жаңа профиль ашу» немесе «Профильге кіру» батырмасын таңдаңыз. Атыңызды дауыспен, саусақпен әріптеп немесе пернетақтамен енгізіп, алты цифрлы PIN-кодты растаңыз."
    if any(word.startswith("каталог") for word in words):
        return CATALOG_HELP
    if any(word.startswith("мәтін") for word in words) and any(
        word.startswith(("қалай", "енгіз", "жібер")) for word in words
    ):
        return TEXT_HELP
    return None


def phrase_suggestion(question: str, phrases: list[Phrase], *, prefer_question: bool = False) -> Phrase | None:
    words = re.findall(r"\w+", question.casefold())
    model = LocalPhraseAI(phrases)
    analysis = model.analyze(question)
    generic_words = {"маған", "мен", "мына", "керек", "қалай", "қайда", "қайдан", "болады", "алуға"}
    keywords = [word for word in words if len(word) >= 3 and word not in generic_words]
    categories = {
        category for category, terms in CATEGORY_TERMS.items()
        if any(word.startswith(terms) for word in keywords)
    }
    if categories - {"Көмек"}:
        categories.discard("Көмек")
        keywords = [word for word in keywords if not word.startswith(CATEGORY_TERMS["Көмек"])]
    best_phrase = None
    best_score = (0, False, False)
    for phrase in model.phrases:
        phrase_words = re.findall(r"\w+", phrase.text.casefold())
        matches = sum(any(term.startswith(word[:5]) for term in phrase_words) for word in keywords)
        relevance = matches + int(phrase.category in categories)
        score = (relevance, prefer_question and phrase.text.rstrip().endswith("?"), phrase == analysis.recommendation)
        if relevance > 0 and score > best_score:
            best_phrase, best_score = phrase, score
    return best_phrase


def prepared_answer(question: str, phrases: list[Phrase]) -> str | None:
    help_text = app_help(question)
    if help_text:
        return help_text
    words = re.findall(r"\w+", question.casefold())
    if any(word.startswith(("сыпайы", "сұрасам", "айтсам", "айтамын")) for word in words):
        phrase = phrase_suggestion(question, phrases, prefer_question=True)
        if phrase:
            return f"Былай деуге болады\n«Сәлеметсіз бе! {phrase.text}»"
    return None


def catalog_answer(question: str, phrases: list[Phrase]) -> str:
    help_text = prepared_answer(question, phrases)
    if help_text:
        return help_text
    best_phrase = phrase_suggestion(question, phrases)
    if best_phrase is not None:
        return f"Каталогтан мына фразаны ұсына аламын\n«{best_phrase.text}»"
    return (
        "Каталогтан сәйкес фраза табылмады. Қызметкерге не айтқыңыз келеді? "
        "Мысалы, «талон», «төлем» немесе «көмек» деп жазып көріңіз."
    )


def choose_local_model(payload: dict) -> str | None:
    models = []
    entries = payload.get("models")
    if not isinstance(entries, list):
        return None
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        capabilities = entry.get("capabilities")
        if not isinstance(name, str) or not name or entry.get("remote_model") or entry.get("remote_host"):
            continue
        if "cloud" in name.casefold() or "embed" in name.casefold():
            continue
        if isinstance(capabilities, list) and "completion" not in capabilities:
            continue
        models.append(name)
    if "qwen2.5:3b" in models:
        return "qwen2.5:3b"
    return next(iter(models), None)


def chat_payload(model: str, history: list[dict[str, str]], phrases: list[Phrase]) -> dict:
    question = history[-1]["content"]
    suggestion = phrase_suggestion(question, phrases)
    guidance = suggestion.text if suggestion else ""
    system = (
        "You are SignBridge, a writing assistant at a public service desk. Answer the user's "
        "question in simple, standard Kazakh. If they ask how to say something politely, "
        "give one ready-to-use sentence in Kazakh, without a preamble. "
        "This terminal recognizes seven quick hand shortcuts, supports a guided 672-entry trilingual phrasebook, "
        "recognizes isolated signs in the dedicated camera dialog, can spell with a hand pointer and "
        "illustrates messages with pictograms. It does not translate continuous sign language. "
        "Do not claim to contact staff or invent addresses, room numbers, prices "
        "or queue information."
    )
    if guidance:
        system += " Potentially relevant Kazakh catalog phrase: " + guidance
    return {
        "model": model,
        "messages": [{"role": "system", "content": system}, *history[-7:]],
        "stream": False,
        "options": {"temperature": 0.3, "num_predict": 160},
    }
