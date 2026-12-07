"""Render a bounded local illustration from a model's scene description."""

from functools import lru_cache
import gzip
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtSvg import QSvgRenderer


ASSETS = Path(__file__).resolve().parents[1] / "src" / "assets" / "pictures"
SIZE = (800, 480)
PALETTES = {
    "plain": ("#f9fcff", "#dfedf5", "#d5e5eb"),
    "room": ("#fff6df", "#f5ead4", "#d4b995"),
    "outside": ("#d4efff", "#effbff", "#a4d297"),
    "city": ("#d8edfa", "#eef5f8", "#b6c5cb"),
    "night": ("#152544", "#435779", "#546681"),
    "water": ("#d9f5fa", "#d7eff8", "#76c3d7"),
}
QUICK = [
    ("💧", "Су", "Маған су керек."),
    ("🚻", "Дәретхана", "Дәретхана қайда?"),
    ("🆘", "Көмек", "Маған көмек керек."),
    ("🎫", "Талон", "Талонды қайдан аламын?"),
    ("✍️", "Жазу", "Жауапты жазып беріңізші."),
]
TERMS = {
    "💧": ("^су(?:ды|ға|дан|ым|мен)?$", "^вод[ауы]", "^water$"),
    "🚻": ("^дәретхана", "^әжетхана", "^туалет", "^toilet"),
    "🆘": ("^көмек", "^көмег", "^жәрдем", "^помощ", "^help$"),
    "🎫": ("^талон", "^билет", "^ticket"),
    "✍️": ("^жаз(?:у|ып|ың|а[мсты]|дыр)", "^напиш", "^письм", "^writ"),
    "📄": ("^құжат", "^анықтама", "^документ", "^справк", "^document"),
    "👩‍⚕️": ("^дәрігер", "^врач", "^доктор", "^doctor"),
    "💊": ("^дәрі(?:ні|ге|ден|сі)?$", "^лекарств", "^medicine"),
    "📍": ("^мекенжай", "^адрес", "^address"),
    "🏦": ("^банк", "^bank"),
    "🪙": ("^ақша", "^төле", "^ақы", "^оплат", "^money"),
    "🚪": ("^есік", "^выход", "^двер", "^door"),
    "🚌": ("^автобус", "^bus$"),
    "🚗": ("^көлік", "^машин", "^автомоб", "^car$"),
    "🏠": ("^үй(?:ге|ді|ім|дің|де)?$", "^дом", "^house", "^home"),
    "🐈": ("^мысы", "^кош", "^кот", "^cat$"),
    "🐕": ("^ит(?:ті|ім|тің|ке)?$", "^собак", "^dog$"),
    "🌳": ("^ағаш", "^дерев", "^tree"),
    "🌷": ("^гүл", "^цвето", "^flower"),
    "☀️": ("^күн$", "^солнц", "^sun$"),
    "🍎": ("^алма(?:лар(?:ды|ға|дан|дың|мен)?|ға|ны|мен|ның|дан|да|м)?$", "^ябло", "^apple"),
    "🍞": ("^нан", "^хлеб", "^bread"),
    "📱": ("^телефон", "^phone"),
    "⏰": ("^уақыт", "^сағат", "^время", "^clock"),
    "🪑": ("^орындық", "^стул", "^chair"),
    "🐦": ("^құс", "^птиц", "^bird"),
    "🏔️": ("^тау(?:дың|ға|да|дан)?$", "^гор[аыеу]", "^mountain"),
    "📖": ("^кітап", "^книг", "^book"),
    "👓": ("^көзілдірік", "^очк[иах]", "^glasses"),
    "🧏": ("^естімей", "^глух", "^deaf$"),
    "🔁": ("^қайтала", "^повтор", "^repeat"),
    "🔋": ("^батаре", "^қуат", "^заряд", "^battery"),
}
LABELS = {
    "💧": "Су", "🚻": "Дәретхана", "🆘": "Көмек", "🎫": "Талон", "✍️": "Жазу",
    "📄": "Құжат", "👩‍⚕️": "Дәрігер", "💊": "Дәрі", "📍": "Мекенжай",
    "🏦": "Банк", "🪙": "Ақша", "🚪": "Есік", "🚌": "Автобус", "🚗": "Көлік",
    "🏠": "Үй", "🐈": "Мысық", "🐕": "Ит", "🌳": "Ағаш", "🌷": "Гүл",
    "☀️": "Күн", "🍎": "Алма", "🍞": "Нан", "📱": "Телефон", "⏰": "Сағат",
    "🪑": "Орындық", "🐦": "Құс", "🏔️": "Тау", "📖": "Кітап", "👓": "Көзілдірік",
    "🧏": "Естімеймін", "🔁": "Қайталау", "🔋": "Батарея", "🚫": "Жоқ",
}
NUMBERS = {
    word: value for value, words in (
        (0, "нөл ноль zero"), (1, "бір один одна одно one"), (2, "екі два две two"),
        (3, "үш три three"), (4, "төрт четыре four"), (5, "бес пять five"), (6, "алты шесть six"),
        (7, "жеті семь seven"), (8, "сегіз восемь eight"), (9, "тоғыз девять nine"),
        (10, "он десять ten"), (11, "одиннадцать eleven"), (12, "двенадцать twelve"),
        (20, "жиырма двадцать twenty"), (30, "отыз тридцать thirty"),
        (40, "қырық сорок forty"), (50, "елу пятьдесят fifty"),
        (60, "алпыс шестьдесят sixty"), (70, "жетпіс семьдесят seventy"),
        (80, "сексен восемьдесят eighty"), (90, "тоқсан девяносто ninety"),
    ) for word in words.split()
}
NEGATION = {"жоқ": "Жоқ", "емес": "Емес", "нельзя": "Болмайды", "нет": "Жоқ",
            "не": "Емес", "без": "Жоқ", "not": "Емес", "no": "Жоқ", "without": "Жоқ"}
MAX_SUBJECTS = 6


def _count_before(words, index):
    while index and words[index - 1] in {"қызыл", "көк", "жасыл", "сары", "ақ", "қара", "үлкен",
                                         "кішкентай", "red", "green", "blue", "big", "small"}:
        index -= 1
    if index and words[index - 1] in {"дана", "штук", "штуки"}:
        index -= 1
    if index == 0:
        return None
    token = words[index - 1]
    if re.fullmatch(r"[0-9]{1,4}", token):
        return int(token)
    value = NUMBERS.get(token)
    if value is not None and value < 10 and index > 1:
        tens = NUMBERS.get(words[index - 2], 0)
        if tens >= 10 and tens % 10 == 0:
            value += tens
    return value


def _negative_label(words):
    if "керек емес" in " ".join(words):
        return "Керек емес"
    return next((NEGATION[word] for word in words if word in NEGATION), None)


def _layout_cards(items):
    """Leave room beneath each subject for a readable label."""
    columns = min(3, len(items))
    rows = math.ceil(len(items) / columns)
    size = min(53 if rows == 1 else 32, 136 / columns)
    for index, item in enumerate(items):
        row, col = divmod(index, columns)
        row_length = min(columns, len(items) - row * columns)
        item.update(x=(col+.5)*100/row_length, y=(row+.43)*100/rows, size=size)
    return items


@lru_cache(maxsize=1)
def _symbol_names():
    with gzip.open(ASSETS / "cldr-kk.json.gz", "rt", encoding="utf-8") as file:
        annotations = json.load(file)
    by_name = {}
    for symbol, (name, _) in annotations.items():
        by_name.setdefault(name.casefold(), symbol)
    return annotations, by_name


def _named_subject(words, index):
    annotations, by_name = _symbol_names()
    for length in range(min(3, len(words)-index), 0, -1):
        name = " ".join(words[index:index + length])
        symbol = by_name.get(name)
        if symbol:
            return symbol, annotations[symbol][0], length
    return None


@lru_cache(maxsize=1)
def symbol_archive():
    return ZipFile(ASSETS / "symbols.zip")


@lru_cache(maxsize=240)
def symbol_data(symbol):
    if not isinstance(symbol, str) or not 1 <= len(symbol) <= 18:
        return b""
    code = "-".join(f"{ord(c):x}" for c in symbol)
    for name in (code, "-".join(i for i in code.split("-") if i != "fe0f")):
        try:
            return symbol_archive().read(name + ".svg")
        except KeyError:
            continue
    return b""


def word_scene(text):
    words = re.findall(r"[\w]+", text.casefold())
    subjects = {}
    index = 0
    while index < len(words):
        word = words[index]
        icon = next((s for s, patterns in TERMS.items() if any(re.match(p, word) for p in patterns)), None)
        named = None
        if not icon and word not in NUMBERS and word not in NEGATION and not word.isdecimal():
            named = _named_subject(words, index)
        if icon or named:
            icon, label, length = (icon, LABELS[icon], 1) if icon else named
            if icon not in subjects:
                subjects[icon] = {"symbol": icon, "label": label, "count": _count_before(words, index)}
            index += length
        else:
            index += 1
    if not subjects:
        return None
    items = list(subjects.values())
    negative = _negative_label(words)
    if negative:
        items.insert(0, {"symbol": "🚫", "label": negative})
    outdoors = {"🌳", "☀️", "🌷", "🏔️"}
    return {"background": "outside" if outdoors.intersection(subjects) else "plain",
            "items": _layout_cards(items[:MAX_SUBJECTS])}


SCENE_SCHEMA = {
    "type": "object",
    "properties": {
        "background": {"type": "string", "enum": list(PALETTES)},
        "items": {"type": "array", "minItems": 1, "maxItems": MAX_SUBJECTS, "items": {
            "type": "object", "properties": {
                "symbol": {"type": "string"},
                "label": {"type": "string", "minLength": 1, "maxLength": 30},
                "source": {"type": "string", "minLength": 1, "maxLength": 60},
                "x": {"type": "integer", "minimum": 8, "maximum": 92},
                "y": {"type": "integer", "minimum": 12, "maximum": 86},
                "size": {"type": "integer", "minimum": 10, "maximum": 65},
            }, "required": ["symbol", "label", "source", "x", "y", "size"],
        }},
    }, "required": ["background", "items"],
}


def scene_request(model, text):
    instruction = (
        "Illustrate the meaning of the user's Kazakh, Russian or English sentence as a clear "
        "picture for a non-speaking visitor. Compose a scene with standard Unicode emoji. "
        "Choose the actual subjects, preserve negation (use 🚫), count, actions and spatial relations. "
        "Each symbol is ONE actual emoji, never an English word. x and y are its center percentages "
        "from left and top. Size is percent of image height. Keep main subjects large (45 to 60), "
        "use obvious composition, avoid overlap, draw background items first. Include only "
        "subjects mentioned in the sentence. Give each item a short, simple Kazakh 'label' "
        "(one to three words, no quantity). In 'source', copy the exact subject word or short "
        "phrase from the user's text as evidence. Use one item per distinct subject, keep quantities "
        "in the original source phrase. Prefer 1 to 4 subjects. Return only JSON."
    )
    anchors = word_scene(text)
    if anchors:
        symbols = " ".join(item["symbol"] for item in anchors["items"])
        instruction += f" Required visual subjects from the Kazakh dictionary: {symbols}. Place these exact symbols first."
    return {"model": model, "stream": False, "format": SCENE_SCHEMA,
            "messages": [{"role": "system", "content": instruction}, {"role": "user", "content": text}],
            "options": {"temperature": 0.12, "num_predict": 640}}


def _source_subject(text_words, source):
    if not isinstance(source, str):
        return None
    tokens = re.findall(r"\w+", source.casefold())
    if not 1 <= len(tokens) <= 6:
        return None
    start = next((i for i in range(len(text_words)) if text_words[i:i+len(tokens)] == tokens), None)
    if start is None:
        return None
    # Find the content word after any number at the start of the quoted phrase.
    offset = 0
    while offset < len(tokens) and (tokens[offset] in NUMBERS or tokens[offset].isdecimal()):
        offset += 1
    if offset == len(tokens):
        return None
    return _count_before(text_words, start + offset), tokens[offset:]


def _clean_label(value):
    if not isinstance(value, str):
        return ""
    value = " ".join(value.split())
    return value if len(value) <= 30 and re.fullmatch(
        r"[А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]+(?:[ -][А-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]+){0,3}", value
    ) else ""


def _one_symbol(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 60:
        return ""
    value = value.strip()
    if symbol_data(value):
        return value
    # Small local models sometimes express "three apples" as "🍎🍎🍎".
    for count in range(2, 7):
        part = value[:len(value) // count]
        if part and part * count == value and symbol_data(part):
            return part
    return ""


def _item_text(item):
    label = _clean_label(item.get("label"))
    if not label:
        symbol = item.get("symbol")
        if not isinstance(symbol, str):
            return ""
        label = LABELS.get(symbol) or _symbol_names()[0].get(symbol, [""])[0]
    count = item.get("count")
    if label and isinstance(count, int) and 0 <= count <= 9999:
        return f"{count} {label.lower()}"
    return label


def scene_legend(scene):
    """Return a plain-language caption for the symbols, in display order."""
    if not isinstance(scene, dict) or not isinstance(scene.get("items"), list):
        return ""
    return " · ".join(label for item in scene["items"][:MAX_SUBJECTS]
                      if isinstance(item, dict) and isinstance(item.get("symbol"), str)
                      and (label := _item_text(item)))


def grounded_scene(text, scene):
    """Keep known symbols and require evidence in the input for extra subjects."""
    anchors = word_scene(text)
    if not isinstance(scene, dict) or not isinstance(scene.get("items"), list):
        return anchors
    words = re.findall(r"\w+", text.casefold())
    expected = {i["symbol"].replace("\ufe0f", ""): i for i in (anchors or {}).get("items", [])}
    negative = _negative_label(words)
    if negative:
        expected.setdefault("🚫", {"symbol": "🚫", "label": negative})
    items = []
    seen = set()
    context = {"қасында", "жанында", "алдында", "астында", "үстінде", "отыр", "жатыр",
               "тұр", "жүр", "бар", "маған", "керек", "қайда", "және", "пен", "мен", "бен",
               "the", "a", "at", "in", "next", "to", "near", "рядом", "сидит", "с", "и"}
    for item in scene["items"][:12]:
        if not isinstance(item, dict):
            continue
        symbol = _one_symbol(item.get("symbol"))
        if not symbol:
            continue
        key = symbol.replace("\ufe0f", "")
        if key in seen:
            continue
        if key in expected:
            anchor = expected[key]
            items.append({**item, "symbol": anchor["symbol"], "label": anchor["label"], "count": anchor.get("count")})
        else:
            evidence = _source_subject(words, item.get("source"))
            label = _clean_label(item.get("label"))
            if not evidence or not label:
                continue
            quantity, tokens = evidence
            # An existing known subject or a grammar word is not evidence for an additional object.
            if all(token in context or token in NEGATION or
                   any(re.match(regex, token) for patterns in TERMS.values() for regex in patterns)
                   for token in tokens):
                continue
            # Validate the image itself, not just the model's caption. For example
            # "қолшатыр" must show an umbrella even when the model proposed a mechanic.
            annotations, by_name = _symbol_names()
            symbol = by_name.get(label.casefold(), symbol)
            named = by_name.get(" ".join(tokens))
            if named:
                symbol = named
                label = annotations[named][0]
            name, keywords = annotations.get(symbol, ("", ""))
            if label.casefold() not in {name.casefold(), *(k.strip().casefold() for k in keywords.split("|"))}:
                continue
            key = symbol.replace("\ufe0f", "")
            if key in seen:
                continue
            anchor = expected.get(key, {})
            items.append({**item, "symbol": anchor.get("symbol", symbol),
                          "label": anchor.get("label", LABELS.get(symbol, name)),
                          "count": anchor.get("count", quantity)})
        seen.add(key)
    if not items:
        return anchors
    missing = [item for key, item in expected.items() if key not in seen]
    if missing:
        items = missing + items
    if len(items) > MAX_SUBJECTS:
        # Keep all verified dictionary items (including negation) before trimming extra details.
        items.sort(key=lambda item: item["symbol"].replace("\ufe0f", "") not in expected)
        items = items[:MAX_SUBJECTS]
    if negative:
        items.sort(key=lambda item: item["symbol"] != "🚫")
    if anchors:
        scene = {**scene, "background": anchors["background"]}
    # Keep important objects legible if the model centers or miniaturizes them all.
    positions = [(number(i.get("x"), 50, 0, 100) * 1.67, number(i.get("y"), 50, 0, 100),
                  number(i.get("size"), 44, 10, 65)) for i in items]
    overlap = any(abs(ax-bx) < (az+bz)*.39 and abs(ay-by) < (az+bz)*.39
                  for n, (ax, ay, az) in enumerate(positions) for bx, by, bz in positions[n+1:])
    if negative or missing or len(items) > 3 or overlap or min(size for _, _, size in positions) < 34:
        items = _layout_cards(items)
    return {**scene, "items": items, "from_model": True}


def number(value, default, minimum, maximum):
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return max(minimum, min(maximum, value))


def _draw_subject(painter, svg, rect, quantity):
    if quantity == 0:
        painter.save()
        painter.setOpacity(.35)
        svg.render(painter, rect)
        painter.setOpacity(1)
        painter.setPen(QPen(QColor("#a52e38"), max(3.0, rect.width()*.035), Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(rect.bottomLeft(), rect.topRight())
        painter.restore()
        return
    if not isinstance(quantity, int) or not 2 <= quantity <= 6:
        svg.render(painter, rect)
        return
    columns = math.ceil(math.sqrt(quantity))
    rows = math.ceil(quantity / columns)
    gap = rect.width()*0.025
    side = (rect.width() - (columns-1)*gap)/columns
    top = rect.center().y() - (rows*side + (rows-1)*gap)/2
    for index in range(quantity):
        row, column = divmod(index, columns)
        row_count = min(columns, quantity-row*columns)
        left = rect.center().x() - (row_count*side + (row_count-1)*gap)/2
        svg.render(painter, QRectF(left+column*(side+gap), top+row*(side+gap), side, side))


def render_scene(scene):
    if not isinstance(scene, dict) or not isinstance(scene.get("items"), list):
        return None
    background = scene.get("background")
    top, bottom, ground = PALETTES.get(background if isinstance(background, str) else "", PALETTES["plain"])
    image = QImage(*SIZE, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor(top))
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    gradient = QLinearGradient(0, 0, 0, SIZE[1])
    gradient.setColorAt(0, QColor(top))
    gradient.setColorAt(1, QColor(bottom))
    p.fillRect(image.rect(), gradient)
    if background in ("room", "outside", "night", "city", "water"):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ground))
        p.drawPolygon(QPolygonF([QPointF(0, 352), QPointF(800, 327), QPointF(800, 480), QPointF(0, 480)]))
    count = 0
    try:
        font = QFont("Segoe UI")
        font.setPixelSize(24 if len(scene["items"]) <= 3 else 21)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        labels = []
        for item in scene["items"][:12]:
            if not isinstance(item, dict):
                continue
            symbol = item.get("symbol")
            if not isinstance(symbol, str):
                continue
            data = symbol_data(symbol)
            if not data:
                continue
            w, h = SIZE
            side = number(item.get("size"), 44, 10, 65) * h / 100
            x = number(item.get("x"), 50, 0, 100) * w / 100
            y = number(item.get("y"), 50, 0, 100) * h / 100
            label = _item_text(item) if "label" in item else ""
            label_height = p.fontMetrics().height() + 10 if label else 0
            rect = QRectF(max(8, min(w-side-8, x-side/2)), max(8, min(h-side-label_height-14, y-side/2)), side, side)
            svg = QSvgRenderer(QByteArray(data))
            _draw_subject(p, svg, rect, item.get("count"))
            if label:
                label_width = min(w / min(3, len(scene["items"])) - 16, p.fontMetrics().horizontalAdvance(label) + 26)
                left = max(5, min(w-label_width-5, rect.center().x()-label_width/2))
                labels.append((QRectF(left, rect.bottom()+4, label_width, label_height), label))
            count += 1
        for box, label in labels:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ffffff"))
            p.drawRoundedRect(box, 9, 9)
            p.setPen(QColor("#172646"))
            p.drawText(box, Qt.AlignCenter, p.fontMetrics().elidedText(label, Qt.ElideRight, int(box.width())-12))
    finally:
        p.end()
    return image if count else None
