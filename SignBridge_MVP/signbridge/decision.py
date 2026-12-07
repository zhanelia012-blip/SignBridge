"""Decision-support scoring used by the communication-method recommendation."""

from __future__ import annotations

from dataclasses import dataclass


def _weighted_total(values, weights):
    return round(sum(value * weight for value, weight in zip(values, weights, strict=True)), 2)


@dataclass(frozen=True)
class MethodScore:
    name: str
    score: float
    explanation: str


class CommunicationDecisionModel:
    """Simple additive weighting (SAW) model.

    The criteria are intentionally visible to the user so the recommendation is
    explainable during the project defence. Scores are on a 0..10 scale.
    """

    weights = {
        "қолжетімділік": 0.35,
        "құпиялылық": 0.25,
        "жылдамдық": 0.20,
        "құрылғы қолжетімділігі": 0.20,
    }
    matrix = {
        "Ым тілі": {"қолжетімділік": 9, "құпиялылық": 8, "жылдамдық": 7, "құрылғы қолжетімділігі": 6},
        "Мәтін": {"қолжетімділік": 9, "құпиялылық": 9, "жылдамдық": 9, "құрылғы қолжетімділігі": 10},
        "Дауыс": {"қолжетімділік": 7, "құпиялылық": 5, "жылдамдық": 9, "құрылғы қолжетімділігі": 8},
    }

    def rank(self) -> list[MethodScore]:
        results: list[MethodScore] = []
        for name, values in self.matrix.items():
            score = _weighted_total((values[key] for key in self.weights), self.weights.values())
            top = sorted(values.items(), key=lambda item: item[1], reverse=True)[:2]
            explanation = ", ".join(f"{key} {value}/10" for key, value in top)
            results.append(MethodScore(name, round(score, 2), explanation))
        return sorted(results, key=lambda item: item.score, reverse=True)

    def recommendation(self) -> MethodScore:
        return self.rank()[0]


# These are design estimates for the supported SignBridge interactions, on a
# shared 0..10 scale. They are not measurements of a particular user or device.
CRITERIA = ("Хабарға сәйкестік", "Жылдамдық", "Құпиялылық")
PRIORITIES = {
    "Хабарды дәл жеткізу": (0.60, 0.20, 0.20),
    "Тез жауап беру": (0.20, 0.65, 0.15),
    "Ойды үнсіз жеткізу": (0.20, 0.10, 0.70),
}
SHORT_REQUEST = "Қысқа өтініш немесе дайын жауап"
DETAILED_MESSAGE = "Еркін сөйлем немесе толық түсініктеме"
CHANNELS = {"text": "Мәтін", "picture": "Суретті карточка", "sign": "Қол қимылы", "voice": "Дауыс"}
DEVICE_FOR = {"sign": "camera", "voice": "microphone"}
DEVICE_NAMES = {"camera": "Камера", "microphone": "Микрофон"}


@dataclass(frozen=True)
class ChannelProfile:
    ratings: tuple[int, int, int]
    reason: str


PROFILES = {
    SHORT_REQUEST: {
        "text": ChannelProfile((9, 7, 10), "Қажетті сөзді жазып, жіберер алдында түзете аласыз."),
        "picture": ChannelProfile((10, 10, 9), "Таныс өтінішті дайын суретті бір рет басып көрсете аласыз."),
        "sign": ChannelProfile((8, 9, 8), "Дайын қимылға бекітілген қысқа жауап экранға бірден шығады."),
        "voice": ChannelProfile((9, 9, 3), "Қысқа сөзді микрофонға айтып, танылған мәтінді тексере аласыз."),
    },
    DETAILED_MESSAGE: {
        "text": ChannelProfile((10, 6, 10), "Толық сөйлемді жазып, есімдер мен сандарды өзіңіз тексере аласыз."),
        "picture": ChannelProfile((4, 4, 9), "Сурет негізгі ұғымды көрсете алады. Ұзақ хабарда кейбір мағына жоғалуы мүмкін."),
        "sign": ChannelProfile((6, 4, 8), "Дайын қимылдар қорынан тыс сөздерді экрандағы әріптерді нұсқап енгізесіз."),
        "voice": ChannelProfile((9, 10, 3), "Толық сөйлемді бірден айтып, танылған мәтінді өңдей аласыз. Дауысты айналаңыздағылар естуі мүмкін."),
    },
}


@dataclass(frozen=True)
class ChannelAssessment:
    mode: str
    ratings: tuple[int, ...]
    score: float | None
    reason: str


def assess_channels(message_kind: str, priority: str, abilities: set[str], devices: set[str]) -> list[ChannelAssessment]:
    """Rank eligible channels by SAW and append excluded channels with reasons.

    Equal scores retain the stable order of CHANNELS. The UI reports joint
    winners and allows the visitor to select any available option.
    """
    weights = PRIORITIES[priority]
    results = []
    for mode, profile in PROFILES[message_kind].items():
        reasons = []
        if mode not in abilities:
            reasons.append("Бұл тәсілді таңдамадыңыз.")
        device = DEVICE_FOR.get(mode)
        if device and device not in devices:
            reasons.append(f"{DEVICE_NAMES[device]} белгіленбеген.")
        if reasons:
            results.append(ChannelAssessment(mode, (), None, " ".join(reasons)))
        else:
            score = _weighted_total(profile.ratings, weights)
            results.append(ChannelAssessment(mode, profile.ratings, score, profile.reason))
    return sorted(results, key=lambda row: row.score if row.score is not None else -1, reverse=True)
