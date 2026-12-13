"""Работа с конфигурацией и состоянием устройства (fedyalib).

Источники настроек и их приоритет (от высшего к низшему):

1. ``user_config.json``  — пользовательские данные текущей ОС/плагинов;
2. ``settings.toml``     — пользовательский файл устройства (корень CIRCUITPY),
   читается собственным минимальным парсером;
3. ``os.getenv(KEY)``    — тот же ``settings.toml`` через API CircuitPython/Zest
   (страховка для ключей, которые парсер не разобрал);
4. значение по умолчанию, переданное вызывающим кодом.

Принципы безопасности:

* библиотека **не хардкодит** ни URL серверов, ни токенов: ``api_base_url``
  и ``device_token`` существуют только в пользовательских файлах;
* JSON сначала записывается во временный файл; при ошибке подмены
  выполняется попытка восстановления из резервной копии;
* обновление ОС не имеет права трогать :data:`PROTECTED_FILES`;
* ``claim_device()`` пишет токен в ``user_config.json``, не затирая соседние
  ключи, поэтому пользовательские настройки переживают любое обновление.
"""

import json
import os

from .logger import get_logger

# ---------------------------------------------------------------------------
# Файлы
# ---------------------------------------------------------------------------

#: Пользовательские файлы, которые ОС и OTA-процедуры обязаны сохранять.
PROTECTED_FILES = ("settings.toml", "user_config.json", "plugins_state.json")

#: Файлы, которые не должен перезаписывать OTA-манифест: три пользовательских
#: файла плюс служебный ``state.json``, которым владеет только fedyalib.
RESERVED_FILES = PROTECTED_FILES + ("state.json",)

SETTINGS_FILE = "settings.toml"
USER_CONFIG_FILE = "user_config.json"
STATE_FILE = "state.json"
PLUGINS_STATE_FILE = "plugins_state.json"


class ConfigError(Exception):
    """Ошибка конфигурации (отсутствует обязательный ключ, битый JSON и т.п.)."""


# ---------------------------------------------------------------------------
# Утилиты путей и JSON
# ---------------------------------------------------------------------------

def _join(base_dir, name):
    """Соединяет базовую директорию и имя файла."""
    if base_dir:
        return base_dir.rstrip("/") + "/" + name
    return name


def is_protected(path):
    """Проверяет, относится ли путь к пользовательским защищённым файлам.

    Защита по имени файла в любом каталоге: ``plugins/settings.toml``
    защищён так же, как корневой ``settings.toml``.

    :param path: путь к файлу (строка)
    :return: True, если файл из :data:`PROTECTED_FILES`
    """
    if not path:
        return False
    normalized = str(path).replace("\\", "/").lstrip("/")
    name = normalized.split("/")[-1]
    return name in PROTECTED_FILES


def is_reserved(path):
    """Как :func:`is_protected`, но включает ``state.json``.

    Используется OTA: резервные файлы не перезаписываются при установке
    обновления.

    :param path: путь к файлу (строка)
    :return: True, если файл из :data:`RESERVED_FILES`
    """
    if not path:
        return False
    normalized = str(path).replace("\\", "/").lstrip("/")
    name = normalized.split("/")[-1]
    return name in RESERVED_FILES


def _read_json(path, default):
    """Читает JSON-файл; при любой ошибке возвращает default.

    :param path: путь к файлу
    :param default: значение по умолчанию (возвращается как есть)
    :return: объект из файла либо default
    """
    try:
        with open(path, "r") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def _write_json_atomic(path, data):
    """Пишет JSON через tmp и backup; восстановление при ошибке best-effort.

    Последовательность rename не гарантирует атомарность при потере питания.
    """
    tmp = path + ".tmp"
    bak = path + ".bak"
    try:
        with open(tmp, "w") as handle:
            json.dump(data, handle)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    try:
        os.stat(path)
        exists = True
    except OSError:
        exists = False
    try:
        if exists:
            # Не уничтожать резервную копию от предыдущего сбоя.
            try:
                os.stat(bak)
            except OSError:
                pass
            else:
                raise OSError("резервная копия уже существует: " + bak)
            os.rename(path, bak)
        try:
            os.rename(tmp, path)
        except OSError:
            if exists:
                try:
                    os.rename(bak, path)
                except OSError:
                    pass
            raise
        if exists:
            try:
                os.remove(bak)
            except OSError:
                pass
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Мини-парсер settings.toml
# ---------------------------------------------------------------------------

def _coerce_toml_value(raw):
    """Приводит токен значения TOML к Python-значению.

    Поддерживается ровно то, что нужно для настроек колонки: строки в
    кавычках, числа, float, true/false, null. Таблицы ``[section]``
    разбираются с префиксом ``section.key``.

    :param raw: строка-значение из файла
    :return: str / int / float / bool / None
    """
    if not raw:
        return ""
    first = raw[0]
    if first in ('"', "'"):
        end = raw.find(first, 1)
        if end == -1:
            return raw[1:]
        return raw[1:end]
    lowered = raw.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered in ("none", "null"):
        return None
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        pass
    return raw


def parse_settings_text(text):
    """Разбирает текст settings.toml в плоский dict.

    Поддержаны: комментарии ``#``, пустые строки, ключи ``KEY = value``,
    таблицы ``[name]`` (ключи становятся ``name.KEY``), строковые/числовые/
    булевы значения. Сложные значения (массивы, вложенные таблицы)
    пропускаются — для настроек колонки они не нужны.

    :param text: содержимое settings.toml
    :return: dict ключей и значений
    """
    result = {}
    if not text:
        return result
    section = ""
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        # Отрезаем комментарий в конце незакавыченного значения.
        if value and value[0] not in ('"', "'"):
            comment_at = value.find(" #")
            if comment_at != -1:
                value = value[:comment_at].strip()
        parsed = _coerce_toml_value(value)
        full_key = "{}.{}".format(section, key) if section else key
        result[full_key] = parsed
    return result


# ---------------------------------------------------------------------------
# ConfigManager
# ---------------------------------------------------------------------------

class ConfigManager(object):
    """Менеджер настроек, состояния и пользовательских JSON-файлов.

    :param base_dir: базовый каталог (по умолчанию — корень CIRCUITPY);
        передаётся, если ОС живёт во вложенном каталоге
    :param logger: объект :class:`fedyalib.logger.Logger`; если None —
        берётся общий логгер ``"config"``
    """

    def __init__(self, base_dir="", logger=None):
        self.base_dir = str(base_dir).rstrip("/") if base_dir else ""
        self.log = logger or get_logger("config")
        self._settings = None
        self._user = None
        self._state = None

    # ------------------------------------------------------------------
    # Внутренние пути
    # ------------------------------------------------------------------
    def path(self, name):
        """Возвращает полный путь к файлу внутри base_dir.

        :param name: имя файла, например ``"user_config.json"``
        :return: строка пути
        """
        return _join(self.base_dir, name)

    # ------------------------------------------------------------------
    # settings.toml
    # ------------------------------------------------------------------
    def load_settings(self, force=False):
        """Загружает (и кэширует) настройки из settings.toml.

        :param force: перечитать файл, игнорируя кэш
        :return: dict настроек; если файла нет — пустой dict
        """
        if self._settings is not None and not force:
            return self._settings
        text = ""
        try:
            with open(self.path(SETTINGS_FILE), "r") as handle:
                text = handle.read()
        except OSError:
            text = ""
        data = parse_settings_text(text)
        if self._settings is None:
            self._settings = data
        else:
            self._settings.clear()
            self._settings.update(data)
        return self._settings

    # ------------------------------------------------------------------
    # user_config.json
    # ------------------------------------------------------------------
    def load_user_config(self, force=False):
        """Загружает (и кэширует) user_config.json.

        :param force: перечитать файл, игнорируя кэш
        :return: dict пользовательской конфигурации; при отсутствии/битом
            файле — пустой dict (данные пользователя при этом не удаляются:
            файл просто не трогается до первой записи)
        """
        if self._user is not None and not force:
            return self._user
        data = _read_json(self.path(USER_CONFIG_FILE), {})
        if not isinstance(data, dict):
            self.log.warning("{} не является JSON-объектом — используем пустой dict", USER_CONFIG_FILE)
            data = {}
        if self._user is None:
            self._user = data
        else:
            self._user.clear()
            self._user.update(data)
        return self._user

    def save_user_config(self):
        """Сохраняет user_config.json через tmp и backup.

        :raises OSError: при ошибке записи
        """
        if self._user is None:
            return
        _write_json_atomic(self.path(USER_CONFIG_FILE), self._user)

    def get(self, key, default=None):
        """Читает настройку по приоритету: user_config → settings.toml →
        os.getenv → default.

        :param key: имя ключа (плоский, верхний уровень)
        :param default: значение, если нигде не найдено
        :return: найденное значение или default
        """
        user = self.load_user_config()
        if key in user:
            return user[key]
        settings = self.load_settings()
        if key in settings:
            return settings[key]
        value = None
        try:
            value = os.getenv(key)
            if value is None:
                value = os.getenv(str(key).upper())
        except (AttributeError, OSError):
            value = None
        if value is not None:
            return value
        return default

    def set_user(self, key, value):
        """Устанавливает ключ в user_config.json и сразу сохраняет файл.

        Существующие соседние ключи не затираются.

        :param key: имя ключа
        :param value: JSON-сериализуемое значение
        :return: True (запись выполнена)
        """
        user = self.load_user_config()
        user[key] = value
        self.save_user_config()
        return True

    def merge_user(self, defaults):
        """Добавляет в user_config.json только отсутствующие ключи.

        Используется ОС при первом старте, чтобы применить свои значения по
        умолчанию, **не затирая** то, что пользователь уже настроил.

        :param defaults: dict значений по умолчанию
        :return: список добавленных ключей (пустой, если ничего не добавлено)
        """
        user = self.load_user_config()
        added = []
        for key in defaults:
            if key not in user:
                user[key] = defaults[key]
                added.append(key)
        if added:
            self.save_user_config()
        return added

    # ------------------------------------------------------------------
    # state.json — служебное состояние
    # ------------------------------------------------------------------
    def get_state(self, key=None, default=None):
        """Читает состояние из state.json.

        :param key: ключ верхнего уровня; None — вернуть весь dict
        :param default: значение при отсутствии ключа/файла
        :return: значение, весь dict или default
        """
        if self._state is None:
            state = _read_json(self.path(STATE_FILE), {})
            self._state = state if isinstance(state, dict) else {}
        state = self._state
        if key is None:
            return state
        return state.get(key, default)

    def set_state(self, key, value, save=True):
        """Пишет ключ в state.json.

        :param key: ключ верхнего уровня
        :param value: JSON-сериализуемое значение
        :param save: сохранить файл сразу (False — отложить, вызвав
            :meth:`save_state` позже; так реже пишется flash)
        :return: True
        """
        state = self.get_state()
        state[key] = value
        if save:
            _write_json_atomic(self.path(STATE_FILE), state)
        return True

    def save_state(self, state):
        """Целиком сохраняет dict в state.json.

        :param state: dict состояния
        """
        self._state = state if isinstance(state, dict) else {}
        _write_json_atomic(self.path(STATE_FILE), self._state)

    # ------------------------------------------------------------------
    # Произвольные пользовательские JSON (plugins_state.json и др.)
    # ------------------------------------------------------------------
    def read_json(self, name, default=None):
        """Читает произвольный JSON-файл из базового каталога.

        Имя субкаталогов не поддерживается намеренно: файлы плагинов
        лежат плоско, чтобы не усложнять защиту и OTA.

        :param name: имя файла, например ``"plugins_state.json"``
        :param default: вернуть при отсутствии/ошибке
        :return: объект из файла или default
        """
        file_name = str(name).replace("\\", "/").split("/")[-1]
        data = _read_json(self.path(file_name), default)
        return data

    def write_json(self, name, data):
        """Записывает произвольный JSON через tmp и backup.

        Файл из :data:`PROTECTED_FILES` записывать можно: защита действует
        для OTA-манифеста, а не для владельца файла.

        :param name: имя файла
        :param data: JSON-сериализуемый объект
        :raises OSError: при ошибке записи
        """
        file_name = str(name).replace("\\", "/").split("/")[-1]
        _write_json_atomic(self.path(file_name), data)

    def update_json(self, name, updates):
        """Обновляет верхнеуровневые ключи JSON-файла без потери соседних.

        Идеально для ``plugins_state.json``: плагин пишет только свои ключи,
        состояние остальных плагинов остаётся нетронутым.

        :param name: имя файла
        :param updates: dict обновляемых ключей
        :return: итоговый dict файла
        """
        file_name = str(name).replace("\\", "/").split("/")[-1]
        current = _read_json(self.path(file_name), {})
        if not isinstance(current, dict):
            current = {}
        for key in updates:
            current[key] = updates[key]
        _write_json_atomic(self.path(file_name), current)
        return current

    # ------------------------------------------------------------------
    # Канонические настройки колонки
    # ------------------------------------------------------------------
    @property
    def api_base_url(self):
        """Базовый URL API из пользовательского конфига или None.

        Значение по умолчанию намеренно отсутствует: URL конкретного
        сервера не вшивается в open-source библиотеку.
        """
        url = self.get("api_base_url")
        if not url:
            return None
        return str(url).rstrip("/")

    def require_api_base_url(self):
        """Как :attr:`api_base_url`, но при отсутствии бросает ConfigError.

        :return: строка URL без завершающего слэша
        :raises ConfigError: если api_base_url не настроен
        """
        url = self.api_base_url
        if not url:
            raise ConfigError(
                "api_base_url не настроен: добавьте его в settings.toml "
                "или user_config.json"
            )
        return url

    @property
    def device_token(self):
        """Токен привязки устройства (claim) или None.

        Хранится только в пользовательских файлах — обновление ОС его
        никогда не перезаписывает.
        """
        token = self.get("device_token")
        if not token:
            return None
        return str(token)

    @property
    def device_id(self):
        """Идентификатор устройства (device_id) или None."""
        value = self.get("device_id")
        if not value:
            return None
        return str(value)

    @property
    def is_claimed(self):
        """True, если устройство привязано (токен присутствует)."""
        return self.device_token is not None

    def claim_device(self, token, device_id=None):
        """Сохраняет токен привязки в user_config.json.

        Ключи пишутся поверх с сохранением всех соседних — структура
        пользовательских настроек не меняется.

        :param token: строка device_token, полученная от сервера
        :param device_id: опциональный device_id; если None, не пишется
        :raises ConfigError: если token пуст
        """
        if not token:
            raise ConfigError("claim_device: пустой токен")
        user = self.load_user_config()
        user["device_token"] = str(token)
        if device_id:
            user["device_id"] = str(device_id)
        self.save_user_config()
        self.log.info("устройство привязано (device_token сохранён в {})", USER_CONFIG_FILE)
        return True

    def clear_claim(self):
        """Удаляет токен привязки, не трогая остальные пользовательские ключи.

        :return: True, если токен был и удалён
        """
        user = self.load_user_config()
        if "device_token" in user:
            del user["device_token"]
            self.save_user_config()
            return True
        return False

    def __repr__(self):
        return "ConfigManager(base_dir={!r})".format(self.base_dir)
