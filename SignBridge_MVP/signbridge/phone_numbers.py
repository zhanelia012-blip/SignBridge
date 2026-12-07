"""Convert typed and dictated phone numbers to an international SMS destination."""

import re


_INVALID = "Нөмірді толық енгізіңіз. Қазақстан үшін +7 және одан кейін 10 цифр керек."
_UNCLEAR = "Нөмір толық танылмады. Цифрларды бір-бірден айтыңыз немесе нөмірді теріңіз."
_DIGIT_WORDS = {
    "kk": "нөл бір екі үш төрт бес алты жеті сегіз тоғыз",
    "ru": "ноль один два три четыре пять шесть семь восемь девять",
    "en": "zero one two three four five six seven eight nine",
}
_TENS_WORDS = {
    "kk": "он жиырма отыз қырық елу алпыс жетпіс сексен тоқсан",
    "ru": "десять двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто",
    "en": "ten twenty thirty forty fifty sixty seventy eighty ninety",
}
_TEEN_WORDS = {
    "ru": "одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать",
    "en": "eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen",
}
_HUNDREDS_RU = "сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот"
_ALIASES = {"kk": {"нол": 0}, "ru": {"нуль": 0, "одна": 1, "два": 2, "две": 2}, "en": {"oh": 0}}
_PLUS = {"kk": "плюс", "ru": "плюс", "en": "plus"}
_SCALE = {"жүз", "hundred"}
_UNIT = {w: n for words in _DIGIT_WORDS.values() for n, w in enumerate(words.split())}
for aliases in _ALIASES.values():
    _UNIT.update(aliases)
_TENS = {w: n * 10 for words in _TENS_WORDS.values() for n, w in enumerate(words.split(), 1)}
_TEENS = {w: n for words in _TEEN_WORDS.values() for n, w in enumerate(words.split(), 11)}
_HUNDREDS = {w: n * 100 for n, w in enumerate(_HUNDREDS_RU.split(), 1)}


def phone_vocabulary(language: str) -> list[str]:
    """Words passed to the selected offline Vosk model in phone dictation mode."""
    words = (_DIGIT_WORDS[language] + " " + _TENS_WORDS[language]).split()
    words += _TEEN_WORDS.get(language, "").split()
    words += {"kk": ["жүз"], "ru": _HUNDREDS_RU.split(), "en": ["hundred"]}[language]
    return list(dict.fromkeys([*words, *_ALIASES[language], _PLUS[language], "[unk]"]))


def normalize_phone(text: str) -> str:
    compact = re.sub(r"[\s().\-]", "", text)
    if re.fullmatch(r"\+[1-9][0-9]{6,14}", compact):
        if compact.startswith("+7") and len(compact) != 12:
            raise ValueError(_INVALID)
        return compact
    if re.fullmatch(r"[78][1-9][0-9]{9}", compact):
        return "+7" + compact[1:]
    if re.fullmatch(r"[1-9][0-9]{9}", compact):
        return "+7" + compact
    raise ValueError(_INVALID)


def _read_group(words: list[str], start: int) -> tuple[str, int]:
    """Consume one spoken digit or one number up to 999. Preserve explicit zeros."""
    i = start
    word = words[i]
    if re.fullmatch(r"[0-9]+", word):
        return word, i + 1
    hundreds = 0
    if word in _HUNDREDS or word in _SCALE:
        hundreds = _HUNDREDS.get(word, 100)
        i += 1
    elif _UNIT.get(word, 0) and i + 1 < len(words) and words[i + 1] in _SCALE:
        hundreds = _UNIT[word] * 100
        i += 2
    # "zero" following "hundred" is a separate digit, e.g. "seven hundred, zero".
    following = words[i] if i < len(words) else ""
    if following in _TEENS:
        return str(hundreds + _TEENS[following]), i + 1
    if following in _TENS:
        value = _TENS[following]
        i += 1
        if i < len(words) and _UNIT.get(words[i], 0) and (value > 10 or following == "он"):
            value += _UNIT[words[i]]
            i += 1
        return str(hundreds + value), i
    if following in _UNIT and (not hundreds or _UNIT[following]):
        return str(hundreds + _UNIT[following]), i + 1
    if hundreds:
        return str(hundreds), i
    raise ValueError(_UNCLEAR)


def normalize_spoken_phone(text: str) -> str:
    """Accept complete number words; reject an unknown part of an utterance."""
    text = text.strip().casefold()
    if not text:
        raise ValueError(_UNCLEAR)
    if re.fullmatch(r"[+0-9()\s.\-]+", text):
        return normalize_phone(text)
    has_plus = re.match(r"^(?:(?:плюс|plus)\b|\+)", text)
    parts = ["+"] if has_plus else []
    if has_plus:
        text = text[has_plus.end():]
    for group in re.split(r"[,.;]", text):
        words = group.replace("-", " ").split()
        i = 0
        while i < len(words):
            digits, i = _read_group(words, i)
            parts.append(digits)
    return normalize_phone("".join(parts))
