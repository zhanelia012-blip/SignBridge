"""Phrasebook for SignBridge's combinatorial hand-input mode.

The four positions select topic, intent, group, and item. These addresses are
application shortcuts using seven detected poses, not a sign-language corpus.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
import unicodedata

LANGUAGES = {"kk": "Қазақша", "ru": "Русский", "en": "English"}
_LANG_INDEX = {lang: i for i, lang in enumerate(LANGUAGES)}
GESTURE_ORDER = ("Open_Palm", "Thumb_Up", "Thumb_Down", "Closed_Fist", "Pointing_Up", "Victory", "ILoveYou")
CODE_LENGTH = 4
_POSE_LABELS = (
    ("Ашық алақан", "Открытая ладонь", "Open palm"),
    ("Бас бармақ жоғары", "Большой палец вверх", "Thumb up"),
    ("Бас бармақ төмен", "Большой палец вниз", "Thumb down"),
    ("Жұдырық", "Кулак", "Closed fist"),
    ("Сұқ саусақ жоғары", "Указательный палец вверх", "Index finger up"),
    ("Екі саусақ", "Два пальца", "Two fingers"),
    ("Үш саусақ 🤟", "Три пальца 🤟", "Three fingers 🤟"),
)
Tr = tuple[str, str, str]
Code = tuple[str, ...]


def _tr(labels: Tr, lang: str) -> str:
    return labels[_LANG_INDEX[lang]]


def gesture_name(gesture: str, lang: str = "kk") -> str:
    return _tr(_POSE_LABELS[GESTURE_ORDER.index(gesture)], lang)


def format_code(code: Code, lang: str = "kk") -> str:
    return " → ".join(gesture_name(g, lang) for g in code)


@dataclass(frozen=True)
class Entry:
    key: str
    code: Code
    kind: str
    labels: Tr
    topic_labels: Tr

    def text(self, lang: str = "kk") -> str:
        return _tr(self.labels, lang)

    def topic(self, lang: str = "kk") -> str:
        return _tr(self.topic_labels, lang)


@dataclass(frozen=True)
class Option:
    gesture: str
    label: str
    count: int


_entries: list[Entry] = []
_branches: dict[Code, dict[str, tuple[Tr, int]]] = {}


def _add(key: str, kind: str, indices: tuple[int, int, int, int], path: tuple[Tr, Tr, Tr, Tr]):
    # Rotate the seven choices to avoid a fourfold repetition for the most
    # common first item. Choices at every prefix are still one-to-one.
    positions = [indices[0]]
    for choice in indices[1:]:
        positions.append((positions[-1] + choice + 1) % len(GESTURE_ORDER))
    code = tuple(GESTURE_ORDER[i] for i in positions)
    _entries.append(Entry(key, code, kind, path[-1], path[0]))
    for i, gesture in enumerate(code):
        children = _branches.setdefault(code[:i], {})
        labels, count = children.get(gesture, (path[i], 0))
        if labels != path[i]:
            raise ValueError(f"Inconsistent menu for {code[:i+1]}")
        children[gesture] = (labels, count + 1)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _lines(s: str):
    return [tuple(cell.strip() for cell in line.split("|")) for line in s.strip().splitlines()]


# Each row contains the actual grammatical forms needed by the prompts. In
# particular, words in Kazakh and Russian cannot simply be pasted into every slot.
_TOPICS = (
    ("Сөйлем құрау", "Составить предложение", "Build a sentence"),
    ("Жол табу", "Как добраться", "Finding places"),
    ("Құжаттар", "Документы", "Documents"),
    ("Дүкен мен асхана", "Магазин и кафе", "Shops and cafés"),
    ("Қызмет алу", "Получение услуг", "Getting a service"),
    ("Адамға жүгіну", "Обращение к людям", "Contacting people"),
    ("Ақпарат сұрау", "Запрос информации", "Requesting information"),
)


def _compile_topic(topic, intents, groups):
    for i, (intent, templates) in enumerate(intents):
        for j, (group, source) in enumerate(groups):
            for k, fields in enumerate(_lines(source)):
                phrase = tuple(_cap(pattern.format(*fields)) for pattern in templates)
                _add(f"p.{topic}.{i}.{j}.{k}", "phrase", (topic, i, j, k),
                     (_TOPICS[topic], intent, group, phrase))


# Place columns: Kazakh nominative, goal, accusative; Russian nominative,
# movement phrase, accusative; English noun phrase with its article.
_compile_topic(1, [
    (("Қай жерде?", "Где находится?", "Where is it?"),
     ("{0} қай жерде?", "Где находится {3}?", "Where is {6}?")),
    (("Қалай жетемін?", "Как добраться?", "How do I get there?"),
     ("{1} қалай жетемін?", "Как пройти {4}?", "How do I get to {6}?")),
    (("Картадан көрсету", "Показать на карте", "Show on the map"),
     ("Картадан {2} көрсетіңізші.", "Покажите, пожалуйста, {5} на карте.", "Please show me {6} on the map.")),
    (("Бірге бару", "Проводить", "Accompany me"),
     ("Мені {1} дейін шығарып сала аласыз ба?", "Вы можете проводить меня {4}?", "Could you accompany me to {6}?")),
    (("Арбамен жету", "Проезд на коляске", "Wheelchair access"),
     ("{1} мүгедектер арбасымен жетуге бола ма?", "Можно ли проехать {4} на коляске?", "Can I reach {6} in a wheelchair?")),
], [
    (("Ғимарат ішінде", "В здании", "Inside the building"), """
кіреберіс|кіреберіске|кіреберісті|вход|ко входу|вход|the entrance
шығаберіс|шығаберіске|шығаберісті|выход|к выходу|выход|the exit
лифт|лифтіге|лифтіні|лифт|к лифту|лифт|the lift
ақпарат үстелі|ақпарат үстеліне|ақпарат үстелін|стойка информации|к стойке информации|стойку информации|the information desk
күту залы|күту залына|күту залын|зал ожидания|в зал ожидания|зал ожидания|the waiting room
дәретхана|дәретханаға|дәретхананы|туалет|к туалету|туалет|the restroom
қабылдау бөлмесі|қабылдау бөлмесіне|қабылдау бөлмесін|приёмная|в приёмную|приёмную|the reception office
"""),
    (("Қалада", "В городе", "In town"), """
дәріхана|дәріханаға|дәріхананы|аптека|в аптеку|аптеку|the pharmacy
емхана|емханаға|емхананы|поликлиника|в поликлинику|поликлинику|the clinic
банк бөлімшесі|банк бөлімшесіне|банк бөлімшесін|отделение банка|в отделение банка|отделение банка|the bank branch
пошта бөлімшесі|пошта бөлімшесіне|пошта бөлімшесін|почта|на почту|почту|the post office
кітапхана|кітапханаға|кітапхананы|библиотека|в библиотеку|библиотеку|the library
халыққа қызмет көрсету орталығы|халыққа қызмет көрсету орталығына|халыққа қызмет көрсету орталығын|центр обслуживания населения|в центр обслуживания населения|центр обслуживания населения|the public service centre
азық-түлік дүкені|азық-түлік дүкеніне|азық-түлік дүкенін|продуктовый магазин|в продуктовый магазин|продуктовый магазин|the grocery shop
"""),
    (("Көлік пен сапар", "Транспорт и поездки", "Travel"), """
аялдама|аялдамаға|аялдаманы|остановка|к остановке|остановку|the bus stop
теміржол вокзалы|теміржол вокзалына|теміржол вокзалын|вокзал|на вокзал|вокзал|the railway station
автовокзал|автовокзалға|автовокзалды|автовокзал|на автовокзал|автовокзал|the bus station
әуежай|әуежайға|әуежайды|аэропорт|в аэропорт|аэропорт|the airport
билет кассасы|билет кассасына|билет кассасын|билетная касса|к билетной кассе|билетную кассу|the ticket office
такси тұрағы|такси тұрағына|такси тұрағын|стоянка такси|на стоянку такси|стоянку такси|the taxi rank
тіркеу орны|тіркеу орнына|тіркеу орнын|стойка регистрации|к стойке регистрации|стойку регистрации|the check-in desk
"""),
])

# Document columns: Kazakh nominative/accusative/genitive, Russian
# accusative/genitive, English noun phrase.
_compile_topic(2, [
    (("Қайдан алуға болады?", "Где получить?", "Where to get it"),
     ("{2} түпнұсқасын қайдан алуға болады?", "Где можно получить оригинал {4}?", "Where can I get the original of {5}?")),
    (("Көшірме керек пе?", "Нужна ли копия?", "Is a copy needed?"),
     ("{2} көшірмесі керек пе?", "Нужна ли копия {4}?", "Do I need a copy of {5}?")),
    (("Телефоннан көрсету", "Показать на телефоне", "Show on my phone"),
     ("{1} телефоннан көрсетуге бола ма?", "Можно показать {3} на телефоне?", "May I show {5} on my phone?")),
    (("Кімге көрсетемін?", "Кому показать?", "Who should see it?"),
     ("{1} кімге көрсетемін?", "Кому мне показать {3}?", "Who should I show {5} to?")),
    (("Сканерлеу", "Отсканировать", "Scan the document"),
     ("{1} сканерлеп бере аласыз ба?", "Вы можете отсканировать {3}?", "Could you scan {5} for me?")),
], [
    (("Жеке құжаттар", "Личные документы", "Personal documents"), """
жеке куәлік|жеке куәлікті|жеке куәліктің|удостоверение личности|удостоверения личности|my identity card
төлқұжат|төлқұжатты|төлқұжаттың|паспорт|паспорта|my passport
туу туралы куәлік|туу туралы куәлікті|туу туралы куәліктің|свидетельство о рождении|свидетельства о рождении|the birth certificate
неке туралы куәлік|неке туралы куәлікті|неке туралы куәліктің|свидетельство о браке|свидетельства о браке|the marriage certificate
жүргізуші куәлігі|жүргізуші куәлігін|жүргізуші куәлігінің|водительское удостоверение|водительского удостоверения|my driving licence
студенттік билет|студенттік билетті|студенттік билеттің|студенческий билет|студенческого билета|my student card
диплом|дипломды|дипломның|диплом|диплома|my diploma
"""),
    (("Анықтамалар", "Справки", "Certificates"), """
оқу орнынан анықтама|оқу орнынан анықтаманы|оқу орнынан анықтаманың|справку с места учёбы|справки с места учёбы|my enrolment certificate
жұмыс орнынан анықтама|жұмыс орнынан анықтаманы|жұмыс орнынан анықтаманың|справку с работы|справки с работы|my employment certificate
табыс туралы анықтама|табыс туралы анықтаманы|табыс туралы анықтаманың|справку о доходах|справки о доходах|my income statement
медициналық анықтама|медициналық анықтаманы|медициналық анықтаманың|медицинскую справку|медицинской справки|the medical certificate
банк үзіндісі|банк үзіндісін|банк үзіндісінің|банковскую выписку|банковской выписки|my bank statement
мұрағаттық анықтама|мұрағаттық анықтаманы|мұрағаттық анықтаманың|архивную справку|архивной справки|the archival certificate
біліктілік сертификаты|біліктілік сертификатын|біліктілік сертификатының|сертификат о квалификации|сертификата о квалификации|my qualification certificate
"""),
    (("Шарттар мен түбіртектер", "Договоры и квитанции", "Agreements and receipts"), """
еңбек шарты|еңбек шартын|еңбек шартының|трудовой договор|трудового договора|my employment contract
жалдау шарты|жалдау шартын|жалдау шартының|договор аренды|договора аренды|the rental agreement
сақтандыру полисі|сақтандыру полисін|сақтандыру полисінің|страховой полис|страхового полиса|my insurance policy
сенімхат|сенімхатты|сенімхаттың|доверенность|доверенности|the power of attorney
төлем түбіртегі|төлем түбіртегін|төлем түбіртегінің|квитанцию об оплате|квитанции об оплате|the payment receipt
кепілдік талоны|кепілдік талонын|кепілдік талонының|гарантийный талон|гарантийного талона|the warranty certificate
шақыру хаты|шақыру хатын|шақыру хатының|пригласительное письмо|пригласительного письма|the invitation letter
"""),
])

# Product columns: Kazakh bare/accusative, Russian genitive/accusative,
# English mass/count phrase appropriate after 'do you have' and 'the price of'.
_compile_topic(3, [
    (("Бар-жоғын білу", "Проверить наличие", "Check availability"),
     ("Сіздерде {0} бар ма?", "Можно у вас купить {3}?", "Do you have {4}?")),
    (("Бағасын сұрау", "Узнать цену", "Ask the price"),
     ("{0} қанша тұрады?", "Какая цена у {2}?", "What is the price of {4}?")),
    (("Картамен төлеу", "Оплатить картой", "Pay by card"),
     ("Картамен {0} сатып алуға бола ма?", "Можно оплатить {3} картой?", "Can I pay for {4} by card?")),
    (("Көрсетуді сұрау", "Попросить показать", "Ask to see it"),
     ("{1} көрсетіңізші.", "Покажите, пожалуйста, {3}.", "Could you show me {4}?")),
    (("Тапсырысқа қосу", "Добавить к заказу", "Add to my order"),
     ("Тапсырысыма {0} қосыңызшы.", "Добавьте, пожалуйста, к моему заказу {3}.", "Please add {4} to my order.")),
], [
    (("Сусындар", "Напитки", "Drinks"), """
ауызсу|ауызсуды|питьевой воды|питьевую воду|drinking water
газсыз су|газсыз суды|негазированной воды|негазированную воду|still water
газды су|газды суды|газированной воды|газированную воду|sparkling water
қара шай|қара шайды|чёрного чая|чёрный чай|black tea
көк шай|көк шайды|зелёного чая|зелёный чай|green tea
алма шырыны|алма шырынын|яблочного сока|яблочный сок|apple juice
сүт|сүтті|молока|молоко|milk
"""),
    (("Тағамдар", "Продукты", "Food"), """
нан|нанды|хлеба|хлеб|bread
күріш|күрішті|риса|рис|rice
ірімшік|ірімшікті|сыра|сыр|cheese
айран|айранды|айрана|айран|ayran
алма|алманы|яблок|яблоки|apples
жұмыртқа|жұмыртқаны|яиц|яйца|eggs
йогурт|йогуртты|йогурта|йогурт|yogurt
"""),
    (("Күнделікті заттар", "Бытовые товары", "Everyday items"), """
майлық|майлықты|салфеток|салфетки|napkins
сабын|сабынды|мыла|мыло|soap
сусабын|сусабынды|шампуня|шампунь|shampoo
қағаз сүлгі|қағаз сүлгіні|бумажных полотенец|бумажные полотенца|paper towels
қалам|қаламды|ручек|ручки|pens
дәптер|дәптерді|тетрадей|тетради|notebooks
батарейка|батарейканы|батареек|батарейки|batteries
"""),
])

# Actions in each language use an infinitive, a form shared by these four requests.
_compile_topic(4, [
    (("Қайда жүгінемін?", "Куда обратиться?", "Where to apply"),
     ("{0} үшін қайда жүгінемін?", "Куда обратиться, чтобы {1}?", "Where should I go to {2}?")),
    (("Қажетті құжаттар", "Необходимые документы", "Required documents"),
     ("{0} үшін қандай құжаттар қажет?", "Какие документы нужны, чтобы {1}?", "Which documents do I need to {2}?")),
    (("Алдын ала жазылу", "Предварительная запись", "Appointment needed"),
     ("{0} үшін алдын ала жазылу керек пе?", "Нужно ли заранее записываться, чтобы {1}?", "Do I need an appointment to {2}?")),
    (("Ретін түсіндіру", "Объяснить порядок", "Explain the process"),
     ("{0} тәртібін түсіндіріп беріңізші.", "Объясните, пожалуйста, как {1}.", "Please explain how to {2}.")),
], [
    (("Банк және төлем", "Банк и платежи", "Banking"), """
банк шотын ашу|открыть банковский счёт|open a bank account
жаңа картаға тапсырыс беру|заказать новую карту|order a new card
жоғалған картаны бұғаттау|заблокировать потерянную карту|block a lost card
ақша аудару|перевести деньги|transfer money
банк шотын жабу|закрыть банковский счёт|close a bank account
шот қалдығын тексеру|проверить остаток на счёте|check my account balance
төлемді қайтару|оформить возврат платежа|request a payment refund
"""),
    (("Өтініш пен тіркелу", "Заявления и регистрация", "Applications and registration"), """
өтініш беру|подать заявление|submit an application
өтінішті кері қайтарып алу|отозвать заявление|withdraw an application
қате жазбаны түзету|исправить ошибочную запись|correct an incorrect record
мекенжайды жаңарту|обновить адрес|update my address
байланыс нөмірін ауыстыру|изменить контактный номер|change my contact number
төлқұжатты жаңарту|обновить паспорт|renew my passport
құжаттың телнұсқасын алу|получить дубликат документа|get a duplicate document
"""),
    (("Пошта және сапар", "Почта и поездки", "Post and travel"), """
сәлемдеме жіберу|отправить посылку|send a parcel
сәлемдемені алу|получить посылку|collect a parcel
тапсырысты хат жіберу|отправить заказное письмо|send a registered letter
билетті қайтару|вернуть билет|return a ticket
билетті ауыстыру|обменять билет|exchange a ticket
жүкті тіркеу|зарегистрировать багаж|check in my luggage
жол жүру картасын алу|получить проездную карту|get a travel card
"""),
])

# Person columns: Kazakh nominative/accusative/dative; Russian
# nominative/accusative/dative; English role with a definite article.
_compile_topic(5, [
    (("Осында ма?", "Здесь ли человек?", "Is the person here?"),
     ("{0} қазір осында ма?", "{3} сейчас здесь?", "Is {6} here now?")),
    (("Шақыру", "Позвать", "Call someone over"),
     ("{1} шақырып беріңізші.", "Позовите, пожалуйста, {4}.", "Please ask {6} to come here.")),
    (("Хабарлама жазу", "Написать сообщение", "Send a message"),
     ("{2} хабарлама жаза аламын ба?", "Можно написать сообщение {5}?", "May I send a message to {6}?")),
    (("Жазбаша жауап", "Письменный ответ", "Reply in writing"),
     ("{0} маған жазбаша жауап бере ала ма?", "Может ли {3} ответить мне письменно?", "Could {6} reply to me in writing?")),
    (("Күту", "Ожидание", "Waiting for someone"),
     ("Мен {1} күтіп тұрмын.", "Я жду {4}.", "I am waiting for {6}.")),
], [
    (("Қабылдау қызметі", "Приём посетителей", "Visitor services"), """
әкімші|әкімшіні|әкімшіге|администратор|администратора|администратору|the administrator
кеңесші|кеңесшіні|кеңесшіге|консультант|консультанта|консультанту|the adviser
аудармашы|аудармашыны|аудармашыға|переводчик|переводчика|переводчику|the interpreter
ым тілі аудармашысы|ым тілі аудармашысын|ым тілі аудармашысына|переводчик жестового языка|переводчика жестового языка|переводчику жестового языка|the sign language interpreter
кезекші|кезекшіні|кезекшіге|дежурный|дежурного|дежурному|the person on duty
күзетші|күзетшіні|күзетшіге|охранник|охранника|охраннику|the security guard
бөлім басшысы|бөлім басшысын|бөлім басшысына|руководитель отдела|руководителя отдела|руководителю отдела|the department head
"""),
    (("Оқу және көмек", "Учёба и поддержка", "Education and support"), """
мұғалім|мұғалімді|мұғалімге|учитель|учителя|учителю|the teacher
оқытушы|оқытушыны|оқытушыға|преподаватель|преподавателя|преподавателю|the lecturer
кітапханашы|кітапханашыны|кітапханашыға|библиотекарь|библиотекаря|библиотекарю|the librarian
әлеуметтік қызметкер|әлеуметтік қызметкерді|әлеуметтік қызметкерге|социальный работник|социального работника|социальному работнику|the social worker
дәрігер|дәрігерді|дәрігерге|врач|врача|врачу|the doctor
мейіргер|мейіргерді|мейіргерге|медсестра|медсестру|медсестре|the nurse
ерікті|еріктіні|еріктіге|волонтёр|волонтёра|волонтёру|the volunteer
"""),
    (("Дүкен және сапар", "Магазин и транспорт", "Retail and travel"), """
сатушы|сатушыны|сатушыға|продавец|продавца|продавцу|the shop assistant
кассир|кассирді|кассирге|кассир|кассира|кассиру|the cashier
жүргізуші|жүргізушіні|жүргізушіге|водитель|водителя|водителю|the driver
жолсерік|жолсерікті|жолсерікке|проводник|проводника|проводнику|the train attendant
диспетчер|диспетчерді|диспетчерге|диспетчер|диспетчера|диспетчеру|the dispatcher
курьер|курьерді|курьерге|курьер|курьера|курьеру|the courier
даяшы|даяшыны|даяшыға|официант|официанта|официанту|the waiter
"""),
])

# Accusative phrases for information a visitor might want in another format.
_compile_topic(6, [
    (("Қағазға жазу", "Записать на бумаге", "Write on paper"),
     ("{0} қағазға жазып беріңізші.", "Запишите, пожалуйста, {1} на бумаге.", "Please write {2} on paper.")),
    (("Экраннан көрсету", "Показать на экране", "Show on screen"),
     ("{0} экраннан көрсетіңізші.", "Покажите, пожалуйста, {1} на экране.", "Please show {2} on the screen.")),
    (("Хабарламамен жіберу", "Прислать сообщением", "Send in a message"),
     ("{0} хабарламамен жібере аласыз ба?", "Можете прислать {1} в сообщении?", "Could you send {2} in a message?")),
    (("Қайталау", "Повторить", "Repeat it"),
     ("{0} қайталап айтыңызшы.", "Повторите, пожалуйста, {1}.", "Please tell me {2} again.")),
    (("Үлкен қаріп", "Крупный шрифт", "Large print"),
     ("{0} үлкен қаріппен жазып беріңізші.", "Напишите, пожалуйста, {1} крупным шрифтом.", "Please write {2} in large print.")),
], [
    (("Уақыт", "Время", "Time"), """
қабылдау уақытын|время приёма|the appointment time
ашылатын уақытты|время открытия|the opening time
жабылатын уақытты|время закрытия|the closing time
үзілістің басталу уақытын|время начала перерыва|the time the break starts
автобустың келу уақытын|время прибытия автобуса|the bus arrival time
пойыздың жөнелту уақытын|время отправления поезда|the train departure time
өтініш беру мерзімін|срок подачи заявления|the application deadline
"""),
    (("Нөмір мен мекенжай", "Номера и адреса", "Numbers and addresses"), """
кезек нөмірін|номер очереди|the queue number
бөлме нөмірін|номер комнаты|the room number
терезе нөмірін|номер окна|the service window number
автобус бағытының нөмірін|номер маршрута автобуса|the bus route number
байланыс телефонын|контактный телефон|the contact phone number
мекенжайды|адрес|the address
электрондық пошта мекенжайын|адрес электронной почты|the email address
"""),
    (("Қызмет мәліметтері", "Сведения об услуге", "Service details"), """
қызмет құнын|стоимость услуги|the service fee
төленетін соманы|сумму к оплате|the amount due
қажетті құжаттар тізімін|список нужных документов|the list of required documents
төлем тәсілдерін|способы оплаты|the payment options
жауап берілетін күнді|дату ответа|the date I can expect a reply
тапсырыс нөмірін|номер заказа|the order number
келесі қадамды|следующий шаг|the next step
"""),
])

_WORD_GROUPS = (
    ("Кім?", "Кто?", "Who?"),
    ("Не істейді?", "Какое действие?", "Which action?"),
    ("Кімге, неге қатысты?", "Кого или что?", "Which person or thing?"),
    ("Қашан, қайда?", "Когда и где?", "When and where?"),
    ("Сұрау және сыпайылық", "Вопрос и вежливость", "Questions and courtesy"),
    ("Дайын жауаптар", "Готовые ответы", "Quick responses"),
)


def _word(group, subset, idx, word, key, kind, labels):
    _add(key, kind, (0, group, subset, idx), (_TOPICS[0], _WORD_GROUPS[group], word, labels))


# Subject columns: key, Kazakh/Russian/English nominative, Kazakh dative,
# Russian dative; pronouns use the singular formal "you".
_SUBJECTS = {}
for _i, (_id, _kk, _ru, _en, _kd, _rd) in enumerate(_lines("""
i|Мен|Я|I|маған|мне
we|Біз|Мы|We|бізге|нам
you|Сіз|Вы|You|сізге|вам
they|Олар|Они|They|оларға|им
friend|Досым|Мой друг|My friend|досыма|моему другу
sister|Әпкем|Моя старшая сестра|My sister|әпкеме|моей старшей сестре
visitor|Келуші|Посетитель|The visitor|келушіге|посетителю
""")):
    _SUBJECTS[_id] = (_kk, _ru, _en, _kd, _rd, min(_i, 4))
    _word(0, 0, _i, ("Адамдар", "Люди", "People"), "subject."+_id, "subject", (_kk,_ru,_en))

# Verbs are conjugated by person, independently of the order signed.
# The English pair gives the bare verb and the continuous participle when applicable.
_VERBS = {}
for _i, (_id,_kk,_ru,_en,_kforms,_rforms,_base,_participle) in enumerate(_lines("""
need|Керек|Нуждаться|Need|керек,керек,керек,керек,керек|нужно,нужно,нужно,нужно,нужно|need|-
look|Іздеу|Искать|Look for|іздеп жүрмін,іздеп жүрміз,іздеп жүрсіз,іздеп жүр,іздеп жүр|ищу,ищем,ищете,ищут,ищет|look for|looking for
wait|Күту|Ждать|Wait for|күтіп тұрмын,күтіп тұрмыз,күтіп тұрсыз,күтіп тұр,күтіп тұр|жду,ждём,ждёте,ждут,ждёт|wait for|waiting for
go|Бару|Идти|Go|барамын,барамыз,барасыз,барады,барады|иду,идём,идёте,идут,идёт|go|going
drink|Ішу|Пить|Drink|ішемін,ішеміз,ішесіз,ішеді,ішеді|пью,пьём,пьёте,пьют,пьёт|drink|drinking
eat|Жеу|Есть|Eat|жеймін,жейміз,жейсіз,жейді,жейді|ем,едим,едите,едят,ест|eat|eating
want|Қалау|Хотеть|Want|қалаймын,қалаймыз,қалайсыз,қалайды,қалайды|хочу,хотим,хотите,хотят,хочет|want|-
""")):
    _VERBS[_id] = (_kforms.split(","), _rforms.split(","), _base, _participle)
    _word(1,0,_i,("Әрекеттер","Действия","Actions"),"verb."+_id,"verb",(_kk,_ru,_en))

# Object columns: key, Kazakh nominative/accusative/dative, Russian
# nominative/accusative/goal, gender-number, English phrase (including article).
_OBJECTS = {}
_OBJECT_GROUPS = [
    (("Сусын", "Напитки", "Drinks"), """
water|су|суды|суға|вода|воду|к воде|f|water
tea|шай|шайды|шайға|чай|чай|к чаю|m|tea
juice|шырын|шырынды|шырынға|сок|сок|к соку|m|juice
coffee|кофе|кофені|кофеге|кофе|кофе|к кофе|m|coffee
milk|сүт|сүтті|сүтке|молоко|молоко|к молоку|n|milk
ayran|айран|айранды|айранға|айран|айран|к айрану|m|ayran
lemonade|лимонад|лимонадты|лимонадқа|лимонад|лимонад|к лимонаду|m|lemonade
"""),
    (("Тамақ", "Еда", "Food"), """
bread|нан|нанды|нанға|хлеб|хлеб|к хлебу|m|bread
apple|алма|алманы|алмаға|яблоко|яблоко|к яблоку|n|an apple
rice|күріш|күрішті|күрішке|рис|рис|к рису|m|rice
soup|сорпа|сорпаны|сорпаға|суп|суп|к супу|m|soup
cheese|ірімшік|ірімшікті|ірімшікке|сыр|сыр|к сыру|m|cheese
porridge|ботқа|ботқаны|ботқаға|каша|кашу|к каше|f|porridge
banana|банан|бананды|бананға|банан|банан|к банану|m|a banana
"""),
    (("Адам", "Человек", "People"), """
doctor|дәрігер|дәрігерді|дәрігерге|врач|врача|к врачу|m|a doctor
interpreter|аудармашы|аудармашыны|аудармашыға|переводчик|переводчика|к переводчику|m|an interpreter
employee|қызметкер|қызметкерді|қызметкерге|сотрудник|сотрудника|к сотруднику|m|a staff member
teacher|мұғалім|мұғалімді|мұғалімге|учитель|учителя|к учителю|m|a teacher
cashier|кассир|кассирді|кассирге|кассир|кассира|к кассиру|m|a cashier
volunteer|ерікті|еріктіні|еріктіге|волонтёр|волонтёра|к волонтёру|m|a volunteer
nurse|мейіргер|мейіргерді|мейіргерге|медсестра|медсестру|к медсестре|f|a nurse
"""),
    (("Орын", "Место", "Places"), """
pharmacy|дәріхана|дәріхананы|дәріханаға|аптека|аптеку|в аптеку|f|the pharmacy
clinic|емхана|емхананы|емханаға|поликлиника|поликлинику|в поликлинику|f|the clinic
bank|банк|банкті|банкке|банк|банк|в банк|m|the bank
station|вокзал|вокзалды|вокзалға|вокзал|вокзал|на вокзал|m|the station
stop|аялдама|аялдаманы|аялдамаға|остановка|остановку|на остановку|f|the bus stop
library|кітапхана|кітапхананы|кітапханаға|библиотека|библиотеку|в библиотеку|f|the library
office|кеңсе|кеңсені|кеңсеге|офис|офис|в офис|m|the office
"""),
    (("Зат пен көмек", "Вещи и помощь", "Things and help"), """
ticket|талон|талонды|талонға|талон|талон|к талону|m|a queue ticket
help|көмек|көмекті|көмекке|помощь|помощь|за помощью|f|help
document|құжат|құжатты|құжатқа|документ|документ|к документу|m|a document
pen|қалам|қаламды|қаламға|ручка|ручку|к ручке|f|a pen
phone|телефон|телефонды|телефонға|телефон|телефон|к телефону|m|a phone
taxi|такси|таксиді|таксиге|такси|такси|к такси|n|a taxi
bus|автобус|автобусты|автобусқа|автобус|автобус|к автобусу|m|a bus
"""),
]
for _j, (_group, _raw) in enumerate(_OBJECT_GROUPS):
    for _i, (_id,*_forms) in enumerate(_lines(_raw)):
        _OBJECTS[_id] = tuple(_forms)
        _word(2,_j,_i,_group,"object."+_id,"object",(_forms[0],_forms[3],_forms[7]))

_MODS = {}
VIDEO_GLOSSES = []
# Additional common isolated signs use the same noun cases as the guided words.
# They have no four-pose address in the guided phrasebook.
for _key, *_forms in _lines("""
school|мектеп|мектепті|мектепке|школа|школу|в школу|f|school
shop|дүкен|дүкенді|дүкенге|магазин|магазин|в магазин|m|the shop
university|университет|университетті|университетке|университет|университет|в университет|m|the university
airport|әуежай|әуежайды|әуежайға|аэропорт|аэропорт|в аэропорт|m|the airport
computer|компьютер|компьютерді|компьютерге|компьютер|компьютер|к компьютеру|m|a computer
"""):
    _OBJECTS[_key] = tuple(_forms)
    VIDEO_GLOSSES.append(Entry("object." + _key, (), "object",
                               (_forms[0], _forms[3], _forms[7]), _TOPICS[0]))
for _i, (_id,_kk,_ru,_en) in enumerate(_lines("""
now|қазір|сейчас|now
today|бүгін|сегодня|today
here|осында|здесь|here
again|тағы да|снова|again
together|бірге|вместе|together
""")):
    _MODS[_id]=(_kk,_ru,_en)
    _word(3,0,_i,("Мезгіл мен жағдай","Время и обстоятельства","Time and manner"),
          "modifier."+_id,"modifier",_MODS[_id])

_word(4,0,0,("Сөйлем түрі","Вид предложения","Sentence type"),"question.yesno","question",
      ("Сұрақ","Вопрос","Question"))
_word(4,0,1,("Сөйлем түрі","Вид предложения","Sentence type"),"polite.please","polite",
      ("Өтінемін","Пожалуйста","Please"))
for _i, (_id,_kk,_ru,_en) in enumerate(_lines("""
hello|Сәлеметсіз бе!|Здравствуйте!|Hello!
thanks|Рақмет!|Спасибо!|Thank you!
sorry|Кешіріңіз.|Извините.|Excuse me.
yes|Иә.|Да.|Yes.
no|Жоқ.|Нет.|No.
repeat|Қайталаңызшы.|Повторите, пожалуйста.|Please repeat that.
write|Жазып беріңізші.|Напишите, пожалуйста.|Please write it down.
""")):
    _word(5,0,_i,("Күнделікті жауап","Повседневный ответ","Everyday reply"),"quick."+_id,"phrase",(_kk,_ru,_en))

ENTRIES = tuple(_entries)
_BY_CODE = MappingProxyType({entry.code: entry for entry in ENTRIES})
if len(_BY_CODE) != len(ENTRIES):
    raise ValueError("Gesture addresses must be unique")


def lookup(code: Code) -> Entry | None:
    return _BY_CODE.get(tuple(code))


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().replace("ё", "е").split())


_SEARCH = tuple(_fold(" ".join(entry.labels)) for entry in ENTRIES)
_EXACT: dict[str, list[Entry]] = {}
for _entry in ENTRIES:
    for _term in {_fold(label).rstrip(".!?") for label in _entry.labels}:
        _EXACT.setdefault(_term, []).append(_entry)


def search(query: str = "", language: str = "kk", limit: int | None = None) -> list[Entry]:
    """Match words across all three languages; preserve stable branch order."""
    if language not in LANGUAGES:
        raise ValueError(language)
    words = _fold(query).split()
    if limit is not None and limit <= 0:
        return []
    # Prefer exact matches (e.g. "су" the noun before product requests about water).
    needle = " ".join(words)
    results = list(_EXACT.get(needle, ()))
    exact = {entry.key for entry in results}
    if limit is None or len(results) < limit:
        for entry, indexed in zip(ENTRIES, _SEARCH):
            if entry.key not in exact and all(w in indexed for w in words):
                results.append(entry)
                if limit is not None and len(results) == limit:
                    break
    return results[:limit]


def next_options(prefix: Code = (), language: str = "kk") -> list[Option]:
    children = _branches.get(tuple(prefix), {})
    return [Option(g, _tr(children[g][0], language), children[g][1])
            for g in GESTURE_ORDER if g in children]


def _join(words, lang):
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + _tr((" және ", " и ", " and "), lang) + words[-1]


def _kk_question(word):
    last_vowel = next((c for c in reversed(word) if c in "аәеёиіоөұүуыэяю"), "е")
    front = last_vowel in "әеёиіөүэ"
    final = word[-1].lower()
    pair = ("па","пе") if final in "пфктсшщхһцчқ" else ("ба","бе") if final in "мнңзж" else ("ма","ме")
    return pair[front]


# Combining WANT with an action uses the Kazakh possessive desiderative. The
# other two languages use an infinitive. Do not emit two disconnected sentences.
_DESIRES = {
    "look": ("іздегім,іздегіміз,іздегіңіз,іздегісі,іздегісі", "искать"),
    "wait": ("күткім,күткіміз,күткіңіз,күткісі,күткісі", "ждать"),
    "go": ("барғым,барғымыз,барғыңыз,барғысы,барғысы", "пойти"),
    "drink": ("ішкім,ішкіміз,ішкіңіз,ішкісі,ішкісі", "выпить"),
    "eat": ("жегім,жегіміз,жегіңіз,жегісі,жегісі", "съесть"),
}
_GENITIVE_SUBJECT = {
    "i":"менің", "we":"біздің", "you":"сіздің", "they":"олардың",
    "friend":"досымның", "sister":"әпкемнің", "visitor":"келушінің",
}


def _can_join_verbs(old: str, new: str) -> bool:
    return (old == "want" and new in _DESIRES) or (new == "want" and old in _DESIRES)


def _clause(parts: list[Entry], lang: str) -> str:
    roles = [(p.kind,p.key.split(".")[-1]) for p in parts]
    subject = next((key for role,key in roles if role=="subject"),None)
    verbs = [key for role,key in roles if role=="verb"]
    explicit_verb = next((verb for verb in verbs if verb != "want"), verbs[0] if verbs else None)
    desire = len(verbs) == 2 and "want" in verbs and explicit_verb in _DESIRES
    objs = [_OBJECTS[key] for role,key in roles if role=="object"]
    ask = any(role=="question" for role,_ in roles)
    please = any(role=="polite" for role,_ in roles)
    if not explicit_verb and not (subject and objs):
        words = [p.text(lang) for p in parts if p.kind not in ("question","polite")]
        if not words: return _tr(("Өтінемін.","Пожалуйста.","Please."),lang) if please else ""
        bare = " ".join(words).rstrip(".!?")
        if please: bare += ", " + _tr(("өтінемін","пожалуйста","please"),lang)
        return _cap(bare) + ("?" if ask else "")
    verb = explicit_verb or "need"
    kk,ru,en,kdat,rdat,person = _SUBJECTS[subject or "i"]
    kverbs,rverbs,base,participle = _VERBS[verb]
    mods = [_tr(_MODS[key],lang) for role,key in roles if role=="modifier"]
    if lang=="kk":
        # Indefinite objects of 'eat, drink, want' generally have no accusative suffix.
        case = 2 if verb=="go" else 0 if verb in ("eat","drink","want","need") else 1
        predicate = kverbs[person]
        if verb == "need" and not objs:
            return _cap(" ".join([kdat,*mods,predicate])) + (" пе?" if ask else ".")
        who = kdat if verb=="need" else kk
        if desire:
            who = _GENITIVE_SUBJECT[subject or "i"]
            predicate = _DESIRES[verb][0].split(",")[person] + " келеді"
        words = [who, *mods, _join([o[case] for o in objs],lang), predicate]
        if ask: words.append(_kk_question(predicate))
    elif lang=="ru":
        pred = rverbs[person]
        if verb=="need" and objs:
            gender = "pl" if len(objs)>1 else objs[0][6]
            pred = {"f":"нужна","n":"нужно","pl":"нужны","m":"нужен"}[gender]
        case = 3 if verb=="need" else 5 if verb=="go" else 4
        if desire:
            pred = _VERBS["want"][1][person] + " " + _DESIRES[verb][1]
        words = [rdat if verb=="need" else ru, *mods, pred, _join([o[case] for o in objs],lang)]
    else:
        obj_text=_join([o[7] for o in objs],lang)
        if verb=="go" and obj_text:
            obj_text="to "+obj_text
        if desire:
            words = (["would", en if en=="I" else en.lower()] if ask else [en, "would"])
            words += ["like to", base, obj_text, *mods]
        elif participle!="-":
            aux=["am","are","are","are","is"][person]
            words = ([aux,en if en=="I" else en.lower()] if ask else [en,aux]) + [participle,obj_text,*mods]
        else:
            if ask:
                words=["does" if person==4 else "do",en if en=="I" else en.lower(),base,obj_text,*mods]
            else: words=[en,base+("s" if person==4 else ""),obj_text,*mods]
    sentence = _cap(" ".join(w for w in words if w))
    if please: sentence += ", " + _tr(("өтінемін","пожалуйста","please"),lang)
    return sentence+("?" if ask else ".")


def compose(entries, language: str = "kk") -> str:
    """Combine subjects, objects, actions and modifiers, or concatenate ready phrases.

    WANT plus an action forms a single predicate. A repeated subject/action
    otherwise starts the next clause. Subject + object defaults to a need.
    """
    if language not in LANGUAGES:
        raise ValueError(language)
    chunks = []
    parts = []
    for entry in entries:
        if entry.kind == "phrase":
            if parts:
                chunks.append(_clause(parts,language))
                parts=[]
            chunks.append(entry.text(language))
        else:
            existing = [p for p in parts if p.kind == entry.kind]
            if entry.kind in ("subject","verb") and existing:
                pair = (entry.kind == "verb" and len(existing) == 1
                        and _can_join_verbs(existing[0].key.split(".")[-1], entry.key.split(".")[-1]))
                if not pair:
                    chunks.append(_clause(parts,language))
                    parts=[]
            parts.append(entry)
    if parts: chunks.append(_clause(parts,language))
    return " ".join(chunk for chunk in chunks if chunk)
