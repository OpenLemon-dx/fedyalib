# fedyalib — базовая библиотека умной колонки «ФЕДЯ»

`fedyalib` — это SDK (базовый пакет) умной колонки **ФЕДЯ** проекта
[OpenLemon](https://github.com/OpenLemon-dx). Библиотека устанавливается в
каталог `/lib/` устройства и даёт разработчикам **только фундамент**:
контекст, события, конфигурацию, HTTP-клиент, OTA-примитивы и логгер —
без бизнес-логики конкретной операционной системы.

---

## Содержание

1. [Зачем нужна fedyalib](#зачем-нужна-fedyalib)
2. [Экосистема: Zest, FedyaOS, форки, плагины](#экосистема-zest-fedyaos-форки-плагины)
3. [Быстрый старт: установка на CIRCUITPY](#быстрый-старт-установка-на-circuitpy)
4. [Своё кастомная ОС за 5 минут](#своя-кастомная-ос-за-5-минут)
5. [Настройки и защищённые файлы](#настройки-и-защищённые-файлы)
6. [Система обновлений и защита пользовательских данных](#система-обновлений-и-защита-пользовательских-данных)
7. [События](#события)
8. [Сеть, API и привязка устройства (claim)](#сеть-api-и-привязка-устройства-claim)
9. [Память и стабильность](#память-и-стабильность)
10. [Структура репозитория](#структура-репозитория)
11. [API в одном экране](#api-в-одном-экране)

---

## Зачем нужна fedyalib

Колонка живёт долго: её ОС обновляется, в неё плагины пишут другие
разработчики, поверх неё форкают свою прошивку. Без общего фундамента
каждый писал бы заново обработку событий, запись настроек и HTTP-клиент —
и все ломались бы при первом же обновлении.

`fedyalib` решает четыре повторяющиеся задачи один раз для всех:

* **Единый контекст `ctx`** — регистрация обработчиков событий и их
  безопасный вызов: ошибка плагина логируется, но никогда не останавливает
  главный цикл колонки.
* **Бережная работа с конфигурацией** — настройки (`settings.toml`),
  пользовательский конфиг (`user_config.json`) и состояние
  (`plugins_state.json`, `state.json`) читаются и пишутся так, чтобы
  обновление ОС **не затёрло** то, что настроил пользователь.
* **Сеть без боли** — лёгкий HTTP-клиент поверх `adafruit_requests` с
  JSON, таймаутами, едиными заголовками ОС и механизмом привязки
  устройства (claim).
* **OTA-примитивы** — сравнение версий, проверка совместимости манифеста
  и двухфазная установка файлов с откатом.

Чего в `fedyalib` **нет** намеренно: аудио-конвейера, распознавания
речи, диалогов, навыков, UI-логики. Это территория FedyaOS и форков.

## Экосистема: Zest, FedyaOS, форки, плагины

```
┌─────────────────────────────────────────────────────────┐
│  Zest — форк CircuitPython 10.x для ESP32-S3 N16R8       │
│  (16 МБ Flash, 8 МБ PSRAM, модули wifi/socketpool/ssl)  │
├─────────────────────────────────────────────────────────┤
│  /lib/fedyalib/  ← ЭТОТ ПАКЕТ: общий фундамент          │
│  /lib/adafruit_requests.mpy и др. — зависимости HTTP    │
├──────────────────┬──────────────────┬───────────────────┤
│  FedyaOS         │  Форки ОС        │  Плагины          │
│  (официальная)   │  (сообщества)    │  (внутри любой ОС)│
│  code.py + os.json│  своя логика    │  подключаются     │
│                  │                  │  к ctx плагина    │
└──────────────────┴──────────────────┴───────────────────┘
```

* **Zest** — прошивка (форк CircuitPython) для железа колонки. Даёт
  доступ к Wi-Fi, файловой системе `CIRCUITPY`, PSRAM.
* **FedyaOS** — официальная операционная система колонки. Использует
  `fedyalib` как контракт: события, конфиг, сеть, обновления.
* **Форки ОС** — самодельные ОС сообщества. Они обязаны работать поверх
  того же `fedyalib`, чтобы плагины и пользовательские настройки были
  переносимы.
* **Плагины** — модули внутри любой ОС. Они получают `ctx` и подписываются
  на события, не зная, какая ОС их запустила.

Единая точка контакта = `fedyalib`. Пока она не меняется ломающим образом,
ОС и плагины живут независимо друг от друга.

## Быстрый старт: установка на CIRCUITPY

1. **Скопируйте библиотеку** в каталог `lib/` на диске колонки:

   ```
   CIRCUITPY/lib/fedyalib/   ← сюда   (все .py из каталога fedyalib/ репозитория)
   ```

2. **Скопируйте зависимости** из [Adafruit CircuitPython Bundle](https://github.com/adafruit/Adafruit_CircuitPython_Bundle/releases)
   (под версию CPY 10.x): `adafruit_requests.mpy`,
   `adafruit_connection_manager.mpy` → в `CIRCUITPY/lib/`.
   Подробности и раскладка файлов — в [`lib/README.md`](lib/README.md).

3. **Проверьте импорт** — откройте консоль колонки (REPL) и выполните:

   ```python
   import fedyalib
   fedyalib.__version__
   ```

   Должна вернуться строка вида `"0.1.0"`.

Готово: `fedyalib` установлена. Дальше — своя ОС или официальная FedyaOS.

## Своя кастомная ОС за 5 минут

### Шаг 1. Манифест `os.json` (1 минута)

Скопируйте [`os.example.json`](os.example.json) в **корень** диска как
`os.json` и заполните:

```json
{
  "name": "MyFedyaOS",
  "os_id": "my-fedya-os",
  "author": "vasya",
  "version": "0.1.0",
  "description": "Моя первая ОС для колонки ФЕДЯ",
  "min_zest_version": "10.0.0",
  "min_fedyalib_version": "0.1.0"
}
```

Поля:

| Поле | Назначение |
|---|---|
| `name` | Человекочитаемое имя ОС |
| `os_id` | Стабильный машинный id (латиница, дефисы) — им ОС идентифицирует себя в заголовках и событиях |
| `author` | Автор или команда |
| `version` | Семантическая версия `X.Y.Z` — по ней считается «есть ли обновление» |
| `description` | Короткое описание |
| `min_zest_version` | Минимальная версия прошивки Zest |
| `min_fedyalib_version` | Минимальная версия `fedyalib` |

### Шаг 2. `code.py` (2 минуты)

Скопируйте [`examples/minimal_os.py`](examples/minimal_os.py) в корень
диска как `code.py`. Ядро выглядит так:

```python
import json
from fedyalib import create_context, TICK, READY, BUTTON

with open("os.json", "r") as f:
    manifest = json.load(f)

ctx = create_context(os_id=manifest["os_id"], os_version=manifest["version"])

@ctx.on(READY)
def on_ready(event):
    ctx.log.info("ОС {} запускается", ctx.os_id)

@ctx.on(TICK)
def on_tick(event):
    pass  # периодическая работа

@ctx.on(BUTTON)
def on_button(event):
    if event.get("action") == "press":
        ctx.emit("my-fedya-os:toggle", {}, source="my-fedya-os")

try:
    ctx.run(tick_period=0.5)
finally:
    ctx.shutdown()
```

Все обработчики вызываются `fedyalib` внутри `try/except`: ваша ошибка
попадёт в лог с traceback, но колонка продолжит работать.

### Шаг 3. Настройки (1 минута)

Создайте `CIRCUITPY/settings.toml`:

```toml
# Пользовательские настройки устройства. Файл защищён от обновлений.
api_base_url = "https://api.example.com"
```

Без `api_base_url` всё работает офлайн — сетевые вызовы просто будут
давать `NetworkError` с понятным сообщением. **URL конкретного сервера
не вшит в библиотеку намеренно** — так требует open-source политика
проекта.

### Шаг 4. Запуск (1 минута)

Сохраните файлы, перезагрузите колонку. В консоли вы увидите
`[INFO] my-fedya-os: ОС MyFedyaOS запускается`. Колонка работает.

### Шаг 5. (Опционально) Привязка устройства

Если ваш бэкенд поддерживает claim:

```python
result = ctx.http.claim("КОД-С-СЕРВЕРА")   # сохранит device_token
```

Токен уедет в `user_config.json` и переживёт любое обновление ОС.

## Настройки и защищённые файлы

### Источники настроек (приоритет сверху вниз)

1. **`user_config.json`** — создаёт и обновляет ОС/claim; пользователь
   правит вручную редко.
2. **`settings.toml`** — главный «пользовательский» файл устройства.
3. **`os.getenv(KEY)`** — тот же `settings.toml` через API прошивки
   (страховка).
4. Значение по умолчанию, переданное в коде.

Чтение:

```python
url = ctx.config.get("api_base_url")          # или None
url = ctx.config.require_api_base_url()       # или ConfigError
```

Запись (соседние ключи не затираются):

```python
ctx.config.set_user("theme", "dark")           # один ключ, файл переживёт OTA
ctx.config.merge_user({"volume": 50})          # добавит только недостающие ключи
```

### Служебные JSON-файлы

| Файл | Кто владеет | Запись |
|---|---|---|
| `state.json` | только fedyalib (внутреннее состояние) | `ctx.config.get_state/set_state` |
| `user_config.json` | ОС + claim (токены, пользовательские ключи) | `ctx.config.set_user`, `claim_device` |
| `plugins_state.json` | плагины (каждый — свои ключи) | `ctx.config.update_json("plugins_state.json", {...})` |
| `settings.toml` | пользователь | вручную / инструментами ОС |

`update_json` делает **верхнеуровневое слияние**: плагин пишет только свои
ключи, состояние остальных плагинов не пострадает.

## Система обновлений и защита пользовательских данных

### Как устроено обновление

1. ОС скачивает **удалённый манифест** (`update.json` на вашем сервере):
   те же поля, что и `os.json`, плюс список файлов
   `[{"url": "...", "path": "..."}]`.
2. `fedyalib.ota.check_update(manifest, current_version)` сравнивает
   версии и проверяет только `min_fedyalib_version`. ОС отдельно вызывает
   `is_zest_compatible(manifest, zest_version)` и при необходимости сама
   отправляет `ctx.emit(UPDATE_AVAILABLE, ...)`. `None` пропускает проверку Zest;
   пример предполагает, что версия Zest совпадает с версией CircuitPython.
3. `fedyalib.ota.install_update(http, files)` выполняет установку
   **в две стадии**:
   * **Стадия 1 — скачивание:** каждый файл уходит в `path + ".tmp"`.
     Исходники не трогаются. Сбой на любом файле = все tmp удалены,
     колонка работает на старой версии.
   * **Стадия 2 — применение:** старый файл → `path + ".bak"`, новый
     (`tmp`) → `path`. При ошибке выполняется попытка отката из `.bak`; при потере питания или
     ошибке файловой системы восстановление не гарантируется.
4. После успеха `.bak` удаляются. ОС может вызвать `cleanup_stale_tmp()`
   для очистки `.tmp` в указанном каталоге (без рекурсии).

### Что обновление НИКОГДА не перезапишет

| Файл | Почему |
|---|---|
| `settings.toml` | пользовательские настройки устройства |
| `user_config.json` | пользовательские ключи ОС **и claim-токен** |
| `plugins_state.json` | состояние плагинов |
| `state.json` | служебное состояние fedyalib |

Любая попытка OTA записать эти файлы отклоняется с `OtaError`
(проверка `fedyalib.is_reserved(path)`), даже если манифест обновления
содержит их в списке. Это защита от прямой перезаписи через OTA,
а не гарантия от сбоев накопителя, вредоносного кода обновления или потери питания.

### Claim — привязка устройства

```python
ctx.http.claim("ABCD-1234")   # POST {claim_code} → сервер отдаёт device_token
```

* токен сразу пишется в `user_config.json` (отдельно от системного кода
  ОС);
* при запросах автоматически подставляется заголовок
  `Authorization: Bearer <token>`;
* `ctx.config.is_claimed` сообщает, привязано ли устройство;
* `ctx.config.clear_claim()` отвязывает.

## События

Стандартный набор (константы в `fedyalib.events`):

| Событие | Когда | `data` |
|---|---|---|
| `TICK` | периодический тик `ctx.run()` | `{"ticks": int, "monotonic": float}` |
| `READY` | контекст стартовал, хуки зарегистрированы | `{"os_id": str, "os_version": str}` |
| `SHUTDOWN` | `ctx.shutdown()` — прощание перед перезагрузкой | `{}` |
| `BUTTON` | нажатие кнопки | `{"action": "press"/"release"/"long_press"/"double_press", "button": str}` |
| `VOICE` | состояние речевого конвейера | `{"state": "idle"/"listening"/"processing"/"speaking", "text"?: str}` |
| `NET_STATUS` | смена состояния сети | `{"state": "disconnected"/"connecting"/"connected"}` |
| `UPDATE_AVAILABLE` | ОС нашла обновление | `{"current": str, "latest": str, "description": str}` |
| `CONFIG_CHANGED` | изменился пользовательский конфиг | `{"file": str, "keys": [str]}` |
| `PLUGIN_MESSAGE` | кросс-компонентное сообщение плагина | `{"plugin": str, ...}` |

Подписка и отправка:

```python
@ctx.on(fedyalib.TICK)
def on_tick(event):
    ticks = event.get("ticks")

ctx.emit(fedyalib.BUTTON, {"action": "press", "button": "top"})
```

Своё событие именуйте с префиксом ОС: `"my-fedya-os:toggle"`, чтобы не
конфликтовать со стандартными именами.

## Сеть, API и привязка устройства (claim)

```python
data = ctx.http.get_json("v1/profile")                       # относительный URL
data = ctx.http.post_json("v1/say", {"text": "привет"})       # JSON POST
resp = ctx.http.get_raw("files/big.bin")                      # «сырой» ответ для OTA
ctx.http.close_response(resp)
```

* `api_base_url` берётся **только** из пользовательского конфига;
  относительный путь без базового URL → `NetworkError` с подсказкой.
* Таймаут по умолчанию 10 с (параметр `timeout` у клиента или запроса).
* Ошибки сети, HTTP ≥ 400 и битый JSON → одно исключение
  `NetworkError(message, status_code, url)`.
* Каждый запрос несёт заголовки `X-OS-ID`, `X-OS-Version`,
  `X-Fedyalib-Version`, `X-Device-ID` и `Authorization` (если есть токен).
* Сессия создаётся лениво при первом запросе: `import fedyalib` работает
  даже без `adafruit_requests` в `lib/`. Заголовок с токеном передаётся и
  при абсолютном URL: обращайтесь только к доверенным серверам.

## Память и стабильность

Рекомендации, уже заложенные в библиотеку и полезные для ваших кодов:

* **`gc.collect()` каждые 16 тиков** в `ctx.run()` — против фрагментации
  heap при неделях работы без перезагрузки.
* **`__slots__` у `Event`** и кэш логгеров — минимум аллокаций на горячем
  пути.
* **Ленивая инициализация**: HTTP-сессия, конфиг и логгеры создаются по
  требованию.
* **Изоляция ошибок**: каждый обработчик — в `try/except`; `ctx.call(fn)`
  для безопасного вызова произвольного кода.
* **Запись JSON** через `.tmp` и `.bak`: при ошибке подмены выполняется
  попытка восстановления; атомарность при сбое питания не гарантируется.
* OTA читает файл целиком в RAM. `max_bytes` проверяет заголовок до чтения,
  а фактический размер — после; без корректного Content-Length он не защищает
  от исчерпания памяти. Проверяйте размер на сервере или используйте потоковый загрузчик.
* Запись на CIRCUITPY должна быть разрешена прошивке (USB-хост и устройство
  обычно не могут писать одновременно); настройте `boot.py`/storage и отключите
  запись с хоста перед изменениями.
* Ваши правила: не держите большие строки/байты в глобальных переменных,
  читайте файлы порциями, выбирайте форматирование с учётом бюджета памяти, не
  проверяйте наличие нужных модулей и их API в прошивке CircuitPython.

## Структура репозитория

```
fedyalib/                       ← репозиторий
├── fedyalib/                   ← пакет (копируется в CIRCUITPY/lib/fedyalib/)
│   ├── __init__.py             # публичный API: __version__, create_context(), экспорты
│   ├── config.py               # settings.toml / user_config.json / state.json, claim
│   ├── context.py              # FedyaContext (ctx), хуки, безопасный emit, run()
│   ├── events.py               # константы событий и класс Event
│   ├── net.py                  # HttpClient поверх adafruit_requests, NetworkError
│   ├── ota.py                  # версии, манифесты, безопасная установка обновлений
│   └── logger.py               # уровни логирования + кольцевой буфер в RAM
├── lib/README.md               # зависимости из Adafruit Bundle для каталога lib/
├── examples/minimal_os.py      # готовый code.py минимальной ОС
├── os.example.json             # эталонный манифест ОС
├── README.md                   # этот файл (для людей)
├── FEDYALIB_SPEC.md            # техническая спецификация API (для AI-агентов)
└── .gitignore
```

## API в одном экране

```python
import fedyalib
from fedyalib import create_context, TICK, READY, BUTTON, VOICE, NET_STATUS

ctx = create_context(os_id="my-os", os_version="0.1.0")

ctx.on(name, handler)                 # подписка (возвращает handler → декоратор)
ctx.once(name, handler)               # одноразовая подписка
ctx.off(name, handler=None)           # отписка
ctx.emit(name, data=None, source=None)  # безопасная доставка события
ctx.call(fn, *args, **kwargs)         # безопасный вызов функции → bool
ctx.run(tick_period=0.5, max_ticks=None)  # главный цикл (ready + tick)
ctx.stop(); ctx.shutdown()            # остановка и корректное завершение
ctx.http                              # HttpClient (лениво)
ctx.config                            # ConfigManager
ctx.log                               # Logger ОС

ctx.config.get(key, default=None)     # чтение с приоритетом источников
ctx.config.set_user(key, value)       # запись без затирания соседей
ctx.config.merge_user(defaults)       # добавить только недостающие ключи
ctx.config.api_base_url               # URL из конфига или None
ctx.config.device_token / is_claimed  # состояние привязки
ctx.config.claim_device(token)        # сохранить токен
ctx.config.read_json / update_json    # безопасная работа с plugins_state.json
ctx.config.get_state / set_state      # state.json

fedyalib.compare_versions("1.2.0", "1.10.0")   # -1
fedyalib.check_update(manifest, "1.0.0")       # {"available": True, ...}
fedyalib.install_update(ctx.http, files)       # tmp → bak → применение → откат

fedyalib.get_logger("my-plugin").info("привет {}", 42)
```

Полный контракт (сигнатуры, исключения, поля событий, правила для
AI-агентов) — в [`FEDYALIB_SPEC.md`](FEDYALIB_SPEC.md).
