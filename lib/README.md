# Зависимости fedyalib (каталог `lib/` на диске CIRCUITPY)

`fedyalib` намеренно почти не имеет внешних зависимостей: ядро
(контекст, события, конфиг, логгер, OTA-примитивы) работает на чистом
CircuitPython. HTTP-клиент — единственное место, куда подключаются
библиотеки из **Adafruit CircuitPython Bundle**.

## Обязательные для сетевых функций (HTTP / OTA / claim)

Скопируйте из свежего [Adafruit CircuitPython Bundle](https://github.com/adafruit/Adafruit_CircuitPython_Bundle/releases)
(раздел `lib/` архива) в `CIRCUITPY/lib/`:

| Файл | Зачем нужен |
|---|---|
| `adafruit_requests.mpy` (или `.py`) | HTTP-клиент, поверх него работает `fedyalib.net` и скачивание OTA |
| `adafruit_connection_manager.mpy` (или каталог `adafruit_connection_manager/`) | пул соединений/SSL, используется новыми версиями `adafruit_requests` |

Версию `.mpy` (скомпилированную) предпочитайте: она меньше ест RAM и
читается быстрее. Для прошивки Zest (CircuitPython 9.x) берите mpy из
bundle с пометкой **CPY 9.x** — mpy других версий не загрузятся.

> Некоторые версии bundle отдают connection manager в виде каталога
> `adafruit_connection_manager/` с модулем внутри — это нормально,
> `HttpClient` создаёт `Session` по нескольким известным сигнатурам и
> работает с обеими раскладками.

## Модули, которые уже вшиты в прошивку Zest (в `lib/` класть не нужно)

* `wifi` — управление Wi-Fi;
* `socketpool` — пул сокетов;
* `ssl` — TLS-контекст;
* `json`, `os`, `sys`, `gc`, `time` — стандартные модули CircuitPython.

## Опциональные зависимости самой ОС (не нужны fedyalib)

Эти библиотеки ваша ОС может добавлять по своему усмотрению — ядро
fedyalib их не импортирует:

* `neopixel.mpy` — индикация на адресных LED;
* `adafruit_mpu6050.mpy` и прочие сенсоры — если ОС их использует;
* `adafruit_minimqtt.mpy` — MQTT, если бэкенд колонки работает по MQTT.

## Проверка установки

После копирования на диск структура должна выглядеть так:

```
CIRCUITPY/
├── code.py
├── os.json
├── settings.toml            (создаёт пользователь)
├── user_config.json         (создаёт ОС/claim, не удалять)
├── plugins_state.json       (создают плагины, не удалять)
└── lib/
    ├── fedyalib/
    │   ├── __init__.py
    │   ├── config.py
    │   ├── context.py
    │   ├── events.py
    │   ├── logger.py
    │   ├── net.py
    │   └── ota.py
    ├── adafruit_requests.mpy
    └── adafruit_connection_manager.mpy
```

Если `import fedyalib` проходит, а сетевой вызов падает с
`NetworkError: adafruit_requests не установлен` — значит в `lib/`
не хватает файлов из первой таблицы.

## Ручная установка без менеджеров пакетов

Внешние менеджеры пакетов (circup, pip для CircuitPython) на колонке не
требуются: достаточно скопировать файлы обычным способом — через
перетаскивание на диск `CIRCUITPY` или `mpremote cp`:

```bash
mpremote cp lib/adafruit_requests.mpy :
mpremote cp lib/adafruit_connection_manager.mpy :
mpremote cp -r fedyalib/ :lib/fedyalib/
```
