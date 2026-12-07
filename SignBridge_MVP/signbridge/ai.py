"""Offline multinomial Naive Bayes classifier trained on the current phrase catalog."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from .models import Phrase


UNDETERMINED = "Анықталмады"
_COMMON_WORDS = frozenset(
    "маған мен менің сізге сіз біз қай қайда қайдан қалай не осы мына керек қажет "
    "келеді болады алуға және үшін туралы бір да де бар ба бе па пе ма ме".split()
)


def _tokens(text: str) -> list[str]:
    return [word for word in re.findall(r"[а-яәғқңөұүһіёa-z0-9]+", text.casefold())
            if word not in _COMMON_WORDS]


def _term(word: str) -> str:
    # Match longer nouns with and without a regular Kazakh accusative ending.
    if len(word) >= 6 and word.endswith(("ны", "ні", "ды", "ді", "ты", "ті")):
        return word[:-2]
    return word


def _terms(text: str) -> list[str]:
    return [_term(word) for word in _tokens(text)]


@dataclass(frozen=True)
class AIAnalysis:
    category: str
    confidence: float
    recommendation: Phrase | None
    evidence: tuple[str, ...]
    explanation: str

    def summary(self) -> str:
        if self.recommendation is None:
            return f"Санат анықталмады. {self.explanation}"
        return (
            f"Санат · «{self.category}»   |   Модельдің салыстырмалы бағасы · {self.confidence:.0%}\n"
            f"Каталогтан ұсынылған фраза · «{self.recommendation.text}»\n{self.explanation}"
        )


class LocalPhraseAI:
    def __init__(self, phrases: list[Phrase]):
        self.phrases: list[Phrase] = []
        self.word_counts: dict[str, Counter[str]] = defaultdict(Counter)
        self.total_words: Counter[str] = Counter()
        self.vocabulary: set[str] = set()
        for phrase in phrases:
            # Older catalogs may leave direction unspecified. Only an explicit
            # staff-to-visitor label excludes an otherwise eligible phrase.
            direction = "".join((phrase.direction or "").casefold().split()).replace("->", "→")
            if direction in {"қ→к", "қызметкер→келуші"}:
                continue
            tokens = _terms(phrase.text)
            if tokens:
                self.phrases.append(phrase)
                self.word_counts[phrase.category].update(tokens)
                self.total_words[phrase.category] += len(tokens)
                self.vocabulary.update(tokens)
        self.categories = sorted(self.word_counts)

    def analyze(self, message: str) -> AIAnalysis:
        if not self.vocabulary:
            return AIAnalysis(UNDETERMINED, 0, None, (), "Оқыту үшін каталогқа келушінің мазмұнды фразасын қосыңыз.")
        known = [(word, _term(word)) for word in _tokens(message)]
        known = [(word, term) for word, term in known if term in self.vocabulary]
        if not known:
            return AIAnalysis(UNDETERMINED, 0, None, (), "Каталогтан сәйкес мағыналы сөз табылмады.")

        # The catalog is curated, so the number of entries is not a usage prior.
        # Use equal class priors, Laplace smoothing and log-space normalization.
        scores = {}
        for category in self.categories:
            denominator = self.total_words[category] + len(self.vocabulary)
            scores[category] = sum(
                math.log((self.word_counts[category][term] + 1) / denominator) for _, term in known
            )
        best = max(scores, key=scores.get)
        evidence = tuple(dict.fromkeys(word for word, term in known if self.word_counts[best][term]))
        tied = any(cat != best and math.isclose(score, scores[best], abs_tol=1e-12)
                   for cat, score in scores.items())
        if not evidence or tied:
            return AIAnalysis(UNDETERMINED, 0, None, (), "Бір санатты таңдау үшін қосымша сөз жазыңыз.")

        confidence = 1 / sum(math.exp(value - scores[best]) for value in scores.values())
        query = {_term(word) for word in evidence}
        candidates = (phrase for phrase in self.phrases if phrase.category == best)
        recommendation = max(candidates, key=lambda phrase: len(query.intersection(_terms(phrase.text))))
        explanation = "Каталогпен сәйкес сөздер · " + ", ".join(evidence[:8]) + "."
        return AIAnalysis(best, confidence, recommendation, evidence, explanation)
