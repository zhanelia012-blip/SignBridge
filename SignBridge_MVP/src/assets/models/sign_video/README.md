# SignBridge камерасындағы ым тілі модельдері

Модельдер бір адамның жеке көрсеткен ымын компьютердің өзінде таниды. Камерадан алынған кадрлар модельге жедел жад арқылы беріледі. Қазақстанның ым тілі үшін сұрау сөздері мен дактиль әріптері бөлек режимдерде қолданылады.

| Модель | Үлгі | Сөздік | Кадр | Қабылдау шегі |
| --- | --- | --- | --- | --- |
| Қазақстан ым тілі (KRSL) | MediaPipe Hands және кездейсоқ орман | 10 сұрау сөзі | 20 RGB кадр, 12 кадр/с | 0,65 |
| Қазақ дактиль әліпбиі | QazSL қол кескіндері және қол буындарының қалпы | 41 әріп, бос орын, өшіру | 8 RGB кадр, 10 кадр/с | Әр белгі үшін пайдаланушының растауы қажет |
| Орыс ым тілі | Easy_sign S3D | 1 598 ым, 1 фон класы | 32 RGB кадр, SignBridge ішінде 25 кадр/с | 0,50 |
| Америкалық ым тілі | Automated Sign Language Tutor TSM MobileNet | 102 ым, 1 фон класы | 16 RGB кадр, 15 кадр/с | 0,60 |

SignBridge әр көрсету үшін бір үзіндіні өңдейді. Қимыл үзіндінің шегінен шықса немесе басқа ымға ұқсаса, болжам қате болуы мүмкін. Түзету өрісінде сөзді қолмен өзгертуге болады. Мысалы, сынақта «drink» деген ASL ымын модель «mother» деп атады. Фон класы, барлық кадры бірдей қатып қалған бейне және қабылдау шегінен төмен болжам мәтінге қосылмайды.

## Дереккөздер мен лицензиялар

- **Қазақстанның ым тіліндегі сұрау сөздері**. Оқу деректері мен бастапқы лицензиясы `ksl/LICENSE` файлында көрсетілген [KRSL recognition жобасынан](https://github.com/kurshakuz/krsl-recogniton/tree/679ffe14184c6a374b2d8a3daeffabbe99e9bc6d/sign-prediction). SignBridge осы жобада жарияланған қол нүктелерінің жазбаларынан 140 шешім ағашын үйретті. Қазақша сөздердің сәйкестігі мен дербес тексеру нәтижелері [ksl/README.md](ksl/README.md) файлында.
- **QazSL**. Қазақ дактиль әліпбиін көрсететін ашық деректердің авторлары — Нұрбол Бейсов, Владимир Йоцов және Нұрасыл Керімбаев. CC BY 4.0. [Жарияланған деректер мен лицензия](https://doi.org/10.5281/zenodo.22830162).
- **Easy_sign**. ai-forever / Easy_sign авторлары. `rsl/S3D.onnx` пен `rsl/labels.tsv` — авторлар жариялаған салмақтар мен сөздік. Сөздіктің файл атауы өзгертілген. CC BY-SA 4.0 лицензиясы `rsl/LICENSE` файлында. Бастапқы модель және авторлардың тану коды [Easy_sign репозиторийінде](https://github.com/ai-forever/easy_sign/tree/b1be3c089407acb128f75ed335a68f94851f0906).
- **Automated Sign Language Tutor**. Petr Surovtsev, Alexander Nagaev, Alexander Kapitanov, Ilya Ovodov. `asl/mobilenet_demostand_en.onnx` — авторлардың ASL моделі. `asl/labels.tsv` бастапқы `constants_en.py` тізімінен TSV пішіміне ауыстырылған. Репозиторийдегі Apache 2.0 лицензиясы `asl/LICENSE` файлында. [Жоба, конфигурация және модель сілтемелері](https://github.com/ai-forever/Automated-Sign-Language-Tutor/tree/552e9573e1eae96a90a524e13b5f181e0b3b5a23).

| Файл | SHA-256 |
| --- | --- |
| `rsl/S3D.onnx` | `860ecb5e5aff91b4709016c2dc4f5744eea53e024f80c0b3b8f0f916f6bdb949` |
| `asl/mobilenet_demostand_en.onnx` | `b86b6f9696c6bd60595927f73f1cf31b362cda4df31dd1da345ab8e019d6b65f` |

## Қайталанатын тексеріс

Таңбаланған үзінділермен тексеру үшін файлдарды жеке папкаға көрсетілген атаулармен жүктеп, `SIGNBRIDGE_SIGN_SAMPLES` ортасының айнымалысына сол папканы көрсетіңіз. Содан кейін жоба папкасында `python -m unittest discover -s tests -p test_sign_video_model.py -v` пәрменін орындаңыз. Тест кадрларды видеодан оқып, ортасынан тиісті ұзындықтағы үзіндіні таңдайды және модельдің жауабын тексереді.

| Нақты ым | Файл атауы | Сынақ нәтижесі |
| --- | --- | --- |
| [қай жаққа · KRSL репозиторийіндегі салыстыру бейнесі](https://raw.githubusercontent.com/kurshakuz/krsl-recogniton/679ffe14184c6a374b2d8a3daeffabbe99e9bc6d/sign-prediction/spreadthesign-isolated-test/kuda/kuda.mp4) | `ksl_kuda.mp4` | қай жаққа, 0,664 |
| [школа · SLOVO](https://huggingface.co/datasets/zavman/rsl-top100-slovo/resolve/main/videos/test/%D1%88%D0%BA%D0%BE%D0%BB%D0%B0/fe17278e-1357-4800-b7b6-084458adb224.mp4) | `fe17278e-1357-4800-b7b6-084458adb224.mp4` | школа, 0,999 |
| [computer · WLASL](https://huggingface.co/datasets/jherng/wlasl_reduced/resolve/main/videos/computer/12311.mp4) | `asl_computer.mp4` | computer, 0,990 |
