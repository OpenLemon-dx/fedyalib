"""Базовые константы и модель событий fedyalib.

События — единственный штатный способ сообщать компонентам ОС и
плагинам о происходящем на колонке. Библиотека содержит только
стабильный кросспрогаммный контракт: бизнес-события конкретной ОС
объявляются самой ОС (рекомендуется именовать их с префиксом os_id).

Модуль не имеет зависимостей и безопасен для импорта на любом этапе.
"""

# ---------------------------------------------------------------------------
# Стандартные события
# ---------------------------------------------------------------------------

#: Главный цикл: периодический тик. data = {"ticks": int, "monotonic": float}
TICK = "tick"

#: Контекст полностью готов к работе (хуки зарегистрированы, старт завершён).
READY = "ready"

#: ОС завершает работу (перезагрузка/выключение). Последний шанс закрыть
#: ресурсы. data = {}
SHUTDOWN = "shutdown"

#: Физическое или виртуальное нажатие кнопки.
#: data = {"action": ACTION_*, "button": str}
BUTTON = "button"

#: Состояние речевого конвейера (прослушивание/распознавание/ответ).
#: data = {"state": VOICE_* , "text": str (опционально)}
VOICE = "voice"

#: Смена состояния сети. data = {"state": NET_*}
NET_STATUS = "net_status"

#: Доступно обновление ОС. data = {"current": str, "latest": str,
#: "description": str}
UPDATE_AVAILABLE = "update_available"

#: Изменился пользовательский конфиг (settings.toml / user_config.json).
#: data = {"file": str, "keys": [str, ...]}
CONFIG_CHANGED = "config_changed"

#: Сообщение от плагина другим компонентам. data = {"plugin": str, ...}
PLUGIN_MESSAGE = "plugin_message"

STANDARD_EVENTS = (
    TICK,
    READY,
    SHUTDOWN,
    BUTTON,
    VOICE,
    NET_STATUS,
    UPDATE_AVAILABLE,
    CONFIG_CHANGED,
    PLUGIN_MESSAGE,
)

# ---------------------------------------------------------------------------
# Состояния сети (для NET_STATUS)
# ---------------------------------------------------------------------------

NET_DISCONNECTED = "disconnected"
NET_CONNECTING = "connecting"
NET_CONNECTED = "connected"

NET_STATES = (NET_DISCONNECTED, NET_CONNECTING, NET_CONNECTED)

# ---------------------------------------------------------------------------
# Действия кнопок (для BUTTON)
# ---------------------------------------------------------------------------

ACTION_PRESS = "press"
ACTION_RELEASE = "release"
ACTION_LONG_PRESS = "long_press"
ACTION_DOUBLE_PRESS = "double_press"

BUTTON_ACTIONS = (ACTION_PRESS, ACTION_RELEASE, ACTION_LONG_PRESS, ACTION_DOUBLE_PRESS)

# ---------------------------------------------------------------------------
# Состояния речевого конвейера (для VOICE)
# ---------------------------------------------------------------------------

VOICE_IDLE = "idle"
VOICE_LISTENING = "listening"
VOICE_PROCESSING = "processing"
VOICE_SPEAKING = "speaking"

VOICE_STATES = (VOICE_IDLE, VOICE_LISTENING, VOICE_PROCESSING, VOICE_SPEAKING)


class Event(object):
    """Одно событие, передаваемое обработчикам.

    Атрибуты вынесены в ``__slots__``, чтобы каждый ``emit`` не создавал
    новый словарь ``__dict__`` — это важно для RAM на ESP32-S3.

    :param name: имя события (одна из констант или строка ОС/плагина)
    :param data: полезная нагрузка; по умолчанию пустой dict
    :param source: имя источника (например, id плагина) или None
    :param timestamp: ``time.monotonic()`` момент создания; если None —
        контекст заполнит его сам
    """

    __slots__ = ("name", "data", "source", "timestamp")

    def __init__(self, name, data=None, source=None, timestamp=None):
        self.name = name
        self.data = {} if data is None else data
        self.source = source
        self.timestamp = timestamp

    def get(self, key, default=None):
        """Возвращает ``data[key]``, если data — dict, иначе default.

        :param key: ключ полезной нагрузки
        :param default: значение при отсутствии ключа
        :return: значение из data или default
        """
        if isinstance(self.data, dict):
            return self.data.get(key, default)
        return default

    def __repr__(self):
        return "Event(name={!r}, source={!r})".format(self.name, self.source)
