# FEDYALIB_SPEC — техническая спецификация API для AI-агентов

**Версия спецификации:** 1.0 (соответствует `fedyalib.__version__ = "0.1.0"`)
**Целевая платформа:** Zest (форк CircuitPython 10.x, ESP32-S3 N16R8, 16 МБ Flash, 8 МБ PSRAM)
**Назначение документа:** строгий контракт для генерации кода FedyaOS, форков ОС и плагинов поверх `fedyalib`.

Этот документ — **единственный источник истины** по API. Если сгенерированный код ссылается на модуля/класс/метод, которого здесь нет, — код неверен.

---

## 1. Расположение на устройстве

```
CIRCUITPY/
├── code.py                      # точка входа ОС
├── os.json                      # манифест ОС (см. §7)
├── settings.toml                # пользовательские настройки (ЗАЩИЩЁН)
├── user_config.json             # пользовательский конфиг + device_token (ЗАЩИЩЁН)
├── plugins_state.json           # состояние плагинов (ЗАЩИЩЁН)
├── state.json                   # состояние fedyalib (ЗАЩИЩЁН от OTA)
└── lib/
    ├── fedyalib/                # этот пакет
    │   ├── __init__.py
    │   ├── config.py
    │   ├── context.py
    │   ├── events.py
    │   ├── logger.py
    │   ├── net.py
    │   └── ota.py
    ├── adafruit_requests.mpy    # зависимость (bundle)
    └── adafruit_connection_manager.mpy  # зависимость (bundle)
```

Импорт: `import fedyalib` или `from fedyalib import ...`. Пакет импортируется **без** установленных HTTP-зависимостей (они подгружаются лениво).

---

## 2. Модуль `fedyalib` (публичный API)

```python
__version__ : str            # "0.1.0"
create_context(os_id=None, os_version=None, logger=None, config=None, base_dir="") -> FedyaContext
```

`create_context` — рекомендуемая точка входа. `base_dir` задаёт базовый каталог для `ConfigManager` (по умолчанию — корень `CIRCUITPY`, т.е. `""`).

Экспортируемые имена (все перечислены в `__all__`):

| Группа | Имена |
|---|---|
| События | `Event`, `STANDARD_EVENTS`, `TICK`, `READY`, `SHUTDOWN`, `BUTTON`, `VOICE`, `NET_STATUS`, `UPDATE_AVAILABLE`, `CONFIG_CHANGED`, `PLUGIN_MESSAGE`, `NET_DISCONNECTED`, `NET_CONNECTING`, `NET_CONNECTED`, `NET_STATES`, `ACTION_PRESS`, `ACTION_RELEASE`, `ACTION_LONG_PRESS`, `ACTION_DOUBLE_PRESS`, `BUTTON_ACTIONS`, `VOICE_IDLE`, `VOICE_LISTENING`, `VOICE_PROCESSING`, `VOICE_SPEAKING`, `VOICE_STATES` |
| Логгер | `Logger`, `get_logger`, `level_name`, `level_value`, `DEBUG`, `INFO`, `WARN`, `ERROR`, `DEFAULT_RING_SIZE` |
| Конфиг | `ConfigManager`, `ConfigError`, `PROTECTED_FILES`, `RESERVED_FILES`, `SETTINGS_FILE`, `USER_CONFIG_FILE`, `STATE_FILE`, `PLUGINS_STATE_FILE`, `is_protected`, `is_reserved`, `parse_settings_text` |
| Контекст | `FedyaContext`, `create_context` |
| Сеть | `HttpClient`, `NetworkError` |
| OTA | `OtaError`, `MANIFEST_FILE`, `parse_version`, `compare_versions`, `load_manifest`, `is_compatible`, `is_zest_compatible`, `check_update`, `fetch_remote_manifest`, `download_file`, `stage_files`, `apply_staged`, `install_update`, `cleanup_stale_tmp` |

---

## 3. Модуль `fedyalib.events`

### 3.1 Класс `Event`

```python
Event(name, data=None, source=None, timestamp=None)
```

| Атрибут | Тип | Описание |
|---|---|---|
| `name` | str | имя события |
| `data` | dict (обычно) | полезная нагрузка; `None` → `{}` |
| `source` | str \| None | источник (id плагина/модуля) |
| `timestamp` | float \| None | `time.monotonic()` создания; контекст заполняет сам |

Методы:

```python
Event.get(key, default=None) -> object   # data[key] если data dict, иначе default
```

`__slots__`: `("name", "data", "source", "timestamp")`.

### 3.2 Стандартные события и контракты данных

`STANDARD_EVENTS` = `(TICK, READY, SHUTDOWN, BUTTON, VOICE, NET_STATUS, UPDATE_AVAILABLE, CONFIG_CHANGED, PLUGIN_MESSAGE)`.

| Константа | Значение | Кто отправляет | `data` |
|---|---|---|---|
| `TICK` | `"tick"` | `ctx.run()` | `{"ticks": int, "monotonic": float}` — `ticks` с 0, `monotonic` = `time.monotonic()` |
| `READY` | `"ready"` | `ctx.run()` перед циклом | `{"os_id": str, "os_version": str}` |
| `SHUTDOWN` | `"shutdown"` | `ctx.shutdown()` | `{}` |
| `BUTTON` | `"button"` | аппаратный слой ОС | `{"action": str, "button": str}`; `action` ∈ `BUTTON_ACTIONS` = `("press","release","long_press","double_press")` (константы `ACTION_*`); `button` — идентификатор кнопки |
| `VOICE` | `"voice"` | речевой конвейер ОС | `{"state": str, "text"?: str}`; `state` ∈ `VOICE_STATES` = `("idle","listening","processing","speaking")` (константы `VOICE_*`) |
| `NET_STATUS` | `"net_status"` | сетевой слой ОС | `{"state": str}`; `state` ∈ `NET_STATES` = `("disconnected","connecting","connected")` (константы `NET_*`) |
| `UPDATE_AVAILABLE` | `"update_available"` | слой OTA ОС (на основе `check_update`) | `{"current": str, "latest": str, "description": str}` |
| `CONFIG_CHANGED` | `"config_changed"` | ОС после записи конфига | `{"file": str, "keys": [str, ...]}` |
| `PLUGIN_MESSAGE` | `"plugin_message"` | плагины | `{"plugin": str, ...}` — свободные ключи, `plugin` обязателен по договорённости |

**Свои события:** рекомендуется именовать с префиксом `os_id` через двоеточие: `"my-fedya-os:toggle"`. Библиотека не проверяет имена и полезную нагрузку.

---

## 4. Модуль `fedyalib.context`

### 4.1 `FedyaContext`

```python
FedyaContext(os_id=None, os_version=None, logger=None, config=None, base_dir="")
```

| Атрибут | Тип | Описание |
|---|---|---|
| `os_id` | str | id ОС (по умолчанию `"unknown-os"`) |
| `os_version` | str | версия ОС (по умолчанию `"0.0.0"`) |
| `log` | Logger | логгер ОС |
| `config` | ConfigManager | менеджер конфигурации |
| `tick_count` | int | счётчик тиков текущего `run()` |
| `running` | bool (property) | крутится ли `run()` |
| `http` | HttpClient (property) | лениво созданный HTTP-клиент |

Методы:

```python
ctx.on(name, handler=None)       -> handler/decorator      # подписка; handler(event); дубликаты игнорируются; TypeError если не callable; возвращает handler → можно использовать как декоратор
ctx.once(name, handler)          -> wrapper      # одноразовая подписка; wrapper сам отписывается после первого вызова
ctx.off(name, handler=None)      -> bool         # отписка одного или всех обработчиков события
ctx.handlers(name)               -> tuple        # копия списка обработчиков
ctx.emit(name, data=None, source=None) -> Event  # доставка события ВСЕМ обработчикам, каждый вызов в try/except
ctx.call(fn, *args, **kwargs)    -> bool         # безопасный вызов произвольной функции; False + лог при исключении
ctx.run(tick_period=0.5, max_ticks=None)         # главный цикл: emit READY, затем TICK каждые tick_period сек; gc.collect() каждые 16 тиков; выход по stop()/max_ticks; KeyboardInterrupt пробрасывается
ctx.stop()                                      # остановить run()
ctx.shutdown()                                   # emit SHUTDOWN + закрыть HTTP-сессию; вызывать в finally
```

**Контракт обработчика:** `handler(event: Event) -> None`. Ровно один аргумент. Исключение внутри обработчика перехватывается: лог `ERROR` + `sys.print_exception`, доставка остальным продолжается, главный цикл не прерывается.

### 4.2 `create_context(...)`

См. §2. Возвращает `FedyaContext`.

---

## 5. Модуль `fedyalib.config`

### 5.1 Константы

```python
PROTECTED_FILES = ("settings.toml", "user_config.json", "plugins_state.json")
RESERVED_FILES  = PROTECTED_FILES + ("state.json",)
SETTINGS_FILE = "settings.toml"
USER_CONFIG_FILE = "user_config.json"
STATE_FILE = "state.json"
PLUGINS_STATE_FILE = "plugins_state.json"
```

### 5.2 Функции

```python
is_protected(path: str) -> bool    # имя файла ∈ PROTECTED_FILES (в любом каталоге)
is_reserved(path: str)  -> bool    # имя файла ∈ RESERVED_FILES
parse_settings_text(text: str) -> dict   # мини-TOML: KEY=value, [таблицы] → "table.key", #комментарии, строки/числа/bool/null
```

### 5.3 `ConfigError`

`class ConfigError(Exception)` — ошибки конфигурации (нет обязательного ключа, пустой токен).

### 5.4 `ConfigManager`

```python
ConfigManager(base_dir="", logger=None)
```

**Приоритет чтения** (`get`): `user_config.json` → `settings.toml` → `os.getenv(key)` / `os.getenv(key.upper())` → `default`.

```python
# Пути
cfg.path(name: str) -> str                      # base_dir + "/" + name

# settings.toml
cfg.load_settings(force=False) -> dict          # кэшируется; отсутствующий файл → {}

# user_config.json
cfg.load_user_config(force=False) -> dict       # кэшируется; битый/отсутствующий → {}
cfg.save_user_config()                          # tmp + bak; OSError при сбое
cfg.get(key, default=None) -> object            # см. приоритет выше
cfg.set_user(key, value) -> True                # один ключ + сохранение; соседние ключи не трогаются
cfg.merge_user(defaults: dict) -> list          # добавляет ТОЛЬКО недостающие ключи; возвращает список добавленных

# state.json (владелец — только fedyalib)
cfg.get_state(key=None, default=None)           # key=None → весь dict
cfg.set_state(key, value, save=True) -> True    # save=False — изменить кэш без записи; save_state(cfg.get_state()) сохранит
cfg.save_state(state: dict)

# произвольные JSON (для plugins_state.json и др.)
cfg.read_json(name, default=None)               # имя берётся как basename (без подкаталогов)
cfg.write_json(name, data)                      # tmp + bak
cfg.update_json(name, updates: dict) -> dict    # верхнеуровневое слияние + запись

# канонические настройки колонки
cfg.api_base_url        -> str | None           # из конфига, без завершающего "/"; None если не задан
cfg.require_api_base_url() -> str               # то же или ConfigError
cfg.device_token        -> str | None
cfg.device_id           -> str | None
cfg.is_claimed          -> bool
cfg.claim_device(token, device_id=None) -> True # пишет device_token (+device_id) в user_config.json; ConfigError если token пуст
cfg.clear_claim()       -> bool                 # удаляет только device_token
```

**Исключения:** `ConfigError`, `OSError` (запись), `ValueError` не поднимается — битый JSON читается как default/пустой dict.

---

## 6. Модуль `fedyalib.net`

### 6.1 `NetworkError`

```python
NetworkError(message, status_code=None, url=None)
```

Атрибуты: `status_code: int | None`, `url: str | None`. Бросается при: отсутствии `wifi`/`socketpool`/`adafruit_requests`, отключённом Wi-Fi, неудаче создания `Session`, `OSError` сокета, HTTP ≥ 400, ответе не-JSON, относительном пути без `api_base_url`, пустом `claim_code`, ответе claim без токена.

### 6.2 `HttpClient`

```python
HttpClient(config=None, logger=None, timeout=10.0, os_id=None, os_version=None)
```

| Атрибут | Описание |
|---|---|
| `config` | ConfigManager (свой или созданный) |
| `log` | Logger |
| `timeout` | таймаут по умолчанию, сек (float) |
| `os_id`, `os_version` | значения заголовков `X-OS-ID` / `X-OS-Version` |
| `is_ready` | bool: создана ли уже `Session` |

Методы:

```python
http.headers(extra=None) -> dict    # базовые заголовки:
    # User-Agent: fedyalib/<ver>, Accept: application/json,
    # X-Fedyalib-Version, X-OS-ID, X-OS-Version,
    # X-Device-ID (если device_id), Authorization: Bearer <token> (если is_claimed)

http.get_json(path, params=None, headers=None, timeout=None) -> object
http.post_json(path, payload=None, params=None, headers=None, timeout=None) -> object
    # path: относительный (к api_base_url) или абсолютный http(s):// URL
    # params: dict → query (percent-encoding, UTF-8)
    # payload: объект → json.dumps тела + Content-Type: application/json (POST по умолчанию {})
    # return: разобранный JSON (обычно dict)
    # raise NetworkError

http.request_json(method, path, payload=None, params=None, headers=None, timeout=None) -> object   # универсальный

http.get_raw(path, params=None, headers=None, timeout=None) -> response
    # «сырой» ответ для OTA; ВЫЗЫВАЮЩИЙ ОБЯЗАН закрыть:
    http.close_response(response)   # статически, ошибки игнорируются

http.claim(claim_code, device_id=None, path="claim") -> dict
    # POST {"claim_code": ..., "device_id"?: ...}; ожидает {"device_token": ...} или {"token": ...}
    # сохраняет токен через config.claim_device(); возвращает сырой ответ сервера
    # raise NetworkError / ConfigError

http.close()     # закрыть Session (повторный запрос создаст новую)
```

**Гарантии:** сессия создаётся лениво при первом запросе; поддержаны сигнатуры `Session(pool, ssl_context)`, `Session(pool)`, `Session()`; все тела JSON-ответов закрываются в `finally`.

---

## 7. Модуль `fedyalib.ota`

### 7.1 Версии

```python
parse_version(text) -> tuple[int, ...]
    # "1.2.3" → (1,2,3); "v2.0" → (2,0); "1.4.1-beta" → (1,4,1); None/пусто → (0,)
compare_versions(a, b) -> -1 | 0 | 1    # нормализация длины нулями; суффиксы игнорируются (не полная SemVer)
```

### 7.2 Манифесты

```python
MANIFEST_FILE = "os.json"
REQUIRED_MANIFEST_FIELDS = ("name", "os_id", "version")

load_manifest(path="os.json", logger=None) -> dict
    # raise OtaError: нет файла, невалидный JSON, не объект, нет обязательных поля

is_compatible(manifest, fedyalib_version=None) -> bool
    # min_fedyalib_version <= текущая версия fedyalib (поле может отсутствовать → True)

is_zest_compatible(manifest, zest_version) -> bool
    # min_zest_version <= zest_version; zest_version None → True (проверка пропущена)

check_update(manifest, current_version, fedyalib_version=None) -> dict
    # {"available": bool, "compatible": bool, "current": str, "latest": str, "description": str}
    # available = compatible и latest > current
    # raise OtaError: нет поля "version"

# check_update не проверяет Zest и не отправляет события: вызывающая ОС делает это сама.
# В примере min_zest_version предполагает нумерацию Zest по версии CircuitPython.

fetch_remote_manifest(http, path="update.json", timeout=None) -> dict
    # http.get_json + проверка, что ответ — JSON-объект; raise OtaError / NetworkError
```

Формат локального `os.json` (и эталон `os.example.json`):

```json
{
  "name": "MyFedyaOS",
  "os_id": "my-fedya-os",
  "author": "vasya",
  "version": "0.1.0",
  "description": "...",
  "min_zest_version": "10.0.0",
  "min_fedyalib_version": "0.1.0"
}
```

### 7.3 Установка (двухфазная)

```python
download_file(http, url, dest_path, logger=None, max_bytes=None) -> tmp_path
    # скачивает в dest_path + ".tmp"; ОРИГИНАЛ НЕ ТРОГАЕТСЯ
    # raise OtaError: is_reserved(dest_path), превышение max_bytes (заголовок или фактический размер),
    #                 неполная загрузка (len != Content-Length)
    # raise NetworkError: сетевые ошибки

stage_files(http, files, logger=None, max_bytes=None) -> list[(tmp, dest)]
    # files: [{"url": str, "path": str}, ...] или [(url, dest), ...]
    # при ЛЮБОМ сбое все уже скачанные tmp удаляются; исходники не тронуты
    # raise OtaError: неверная запись, зарезервированная цель, сбой загрузки

apply_staged(staged, logger=None) -> int
    # dest → dest.bak (если есть), tmp → dest; при сбое — попытка отката из .bak
    # после успеха .bak удаляются
    # raise OtaError: зарезервированная цель (проверяется ДО изменений), сбой перемещения

install_update(http, files, logger=None, max_bytes=None) -> int
    # stage_files + apply_staged; при сбое применения tmp удаляются, откат выполняется best-effort

cleanup_stale_tmp(base_dir="", logger=None) -> list[str]
    # удаляет осиротевшие *.tmp (best-effort); *.bak НЕ трогает
```

---

## 8. Модуль `fedyalib.logger`

```python
DEBUG = 10; INFO = 20; WARN = 30; ERROR = 40      # WARN == WARNING
DEFAULT_RING_SIZE = 64

get_logger(name=None, level=None, ring_size=None, echo=None) -> Logger
    # реестр по имени: один объект на имя (кэшируется)

Logger(name="fedyalib", level=INFO, ring_size=64, echo=True)
    logger.set_level(level: int | str)            # "warn", "error", ...
    logger.debug/info/warning/warn/error(message, *args)   # message.format(*args)
    logger.log(level, message, *args)
    logger.exception(message, error, *args)        # ERROR + sys.print_exception
    logger.records() -> list[str]                  # "[12.345] [INFO] name: text"
    logger.last(count=1) -> list[str]
    logger.clear()
    # атрибуты: name, level, ring_size, echo

level_name(level: int) -> str
level_value(level: int | str, default=INFO) -> int
```

Фильтрация: записывается/печатается сообщение с `level >= logger.level`. Ошибка `print` в консоль никогда не поднимается. Форматирование: `str.format(*args)`, при ошибке формата — конкатенация.

---

## 9. Защищённые от перезаписи файлы (жёсткий список)

| Файл | PROTECTED | RESERVED (для OTA) | Владелец |
|---|---|---|---|
| `settings.toml` | ✅ | ✅ | пользователь |
| `user_config.json` | ✅ | ✅ | ОС + claim (хранит `device_token`) |
| `plugins_state.json` | ✅ | ✅ | плагины |
| `state.json` | — | ✅ | fedyalib |

Правила:

1. OTA-манифест, содержащий любой из этих путей (включая подкаталоги: `plugins/settings.toml` и т.п.), отклоняется → `OtaError`.
2. `settings.toml`, `user_config.json`, `plugins_state.json` не удаляются и не перезаписываются **никаким** кодом обновления.
3. Запись владельцем разрешена через `.tmp` и `.bak`; при ошибке восстановления или потере питания атомарность не гарантирована. Если `.bak` уже существует, запись не перезапишет его: восстановите данные вручную.
4. Генерируемый код ОС не должен вызывать `os.remove`/`open(..., "w")` на этих путях напрямую — только через `ConfigManager`.

---

## 10. Исключения (сводка)

| Исключение | Модуль | Причины |
|---|---|---|
| `ConfigError` | `fedyalib.config` | нет `api_base_url` при `require_api_base_url`, пустой токен в `claim_device` |
| `NetworkError` | `fedyalib.net` | см. §6.1 (атрибуты `status_code`, `url`) |
| `OtaError` | `fedyalib.ota` | битый/неполный манифест, зарезервированная цель, неполная загрузка, сбой применения |
| `OSError` | `config` (запись) | физическая ошибка файловой системы |
| `TypeError` | `context.on` | `handler` не callable |

Все они — подклассы `Exception`; `KeyboardInterrupt`/`SystemExit` библиотека не перехватывает.

---

## 11. Правила для AI при генерации кода поверх fedyalib

1. **Не выдумывайте API.** Используйте только методы/константы из §2–§8. Нет метода в спецификации — его нет в библиотеке. Запрещено: `ctx.register`, `ctx.dispatch`, `http.request_get`, `config.save`, `ota.update` и любые «похожие» имена. Сомнение → проверяйте по спецификации, не по аналогии из других библиотек.
2. **Только совместимый с CircuitPython 10.x код.** Наличие модулей зависит от сборки; не предполагайте полное API CPython. Проверяйте модули и зависимости для конкретной платы; аннотации типов в рантайме не использовать.
3. **Не хардкодьте секреты и URL.** `api_base_url`, `device_token`, `claim_code`, пароли Wi-Fi — только из `settings.toml` / `user_config.json` / аргументов. Запрещено писать в код реальные домены бэкендов и токены «по умолчанию».
4. **Все обработчики — через `ctx.on`/`ctx.emit`/`ctx.call`.** Прямой вызов пользовательского кода без try/except запрещён. Ошибка плагина должна логироваться, а не ронять цикл.
5. **Свои события — с префиксом `os_id`** (`"my-os:..."`). Стандартные имена из §3.2 не переопределять.
6. **Не перезаписывайте защищённые файлы** (§9): не открывайте их на запись напрямую, не удаляйте, не включайте в списки файлов OTA/бэкапа. Все изменения настроек — через `ConfigManager`.
7. **Берегите RAM/PSRAM:**
   * не кэшируйте большие строки/байты в глобальных переменных;
   * большие файлы читайте порциями (но учтите: `download_file` держит тело файла в RAM — `max_bytes` предотвращает загрузку только при корректном Content-Length, иначе лимит проверяется после чтения; для надёжного ограничения RAM пишите потоковый загрузчик поверх `get_raw`);
   * вызывайте `gc.collect()` в долгих циклах (это уже делает `ctx.run` каждые 16 тиков);
   * избегайте утечек замыканий на `ctx` в плагинах: отписывайтесь через `ctx.off`, когда плагин выгружается;
   * предпочитайте `str.format()` и `__slots__`-классы.
8. **Ленивая инициализация.** Не создавайте `ctx.http`, не читайте конфиги и не открывайте файлы на импорте модуля — только по факту использования.
9. **`code.py` всегда завершайте** `try: ctx.run(...) finally: ctx.shutdown()`, чтобы событие `SHUTDOWN` дошло до всех плагинов.
10. **Версии.** Сравнение версий — только через `compare_versions`/`parse_version` (не `str`-сравнение: `"1.10.0" < "1.9.0"` как строка — ложь).
11. **Именование JSON-ключей в `user_config.json`/`plugins_state.json`** — плоские, lower_snake_case, без вложенности (слияние в `update_json` верхнеуровневое).
12. **Проверка перед публикацией сгенерированного кода:**
   - [ ] все импорты из списка разрешённых модулей;
   - [ ] все вызовы `fedyalib.*` существуют в §2–§8;
   - [ ] нет прямой записи в `settings.toml` / `user_config.json` / `plugins_state.json` / `state.json`;
   - [ ] нет захардкоженных URL/токенов;
   - [ ] обработчики не бросают исключения наружу (или обёрнуты);
   - [ ] `os.json` содержит все обязательные поля §7.2;
   - [ ] OTA-списки не содержат зарезервированных путей.

---

## 12. Чек-лист минимального `code.py`

```python
import json
from fedyalib import create_context, READY, TICK

with open("os.json", "r") as f:
    manifest = json.load(f)

ctx = create_context(os_id=manifest["os_id"], os_version=manifest["version"])

@ctx.on(READY)
def on_ready(event):
    ctx.log.info("ОС {} v{} запущена", ctx.os_id, ctx.os_version)

@ctx.on(TICK)
def on_tick(event):
    pass

try:
    ctx.run(tick_period=0.5)
except KeyboardInterrupt:
    pass
finally:
    ctx.shutdown()
```

Все дальнейшие генерации (FedyaOS, форки, плагины) должны опираться на эту спецификацию и не расширять её молча: новое публичное API сначала фиксируется в `FEDYALIB_SPEC.md`, потом появляется в коде.

**Файловая система:** запись из CircuitPython должна быть разрешена прошивке; USB-хост и устройство обычно не могут писать одновременно. Настройте `boot.py`/storage перед записью конфигурации или OTA. Удаление `.tmp` не рекурсивно; автоматического восстановления после потери питания нет.
