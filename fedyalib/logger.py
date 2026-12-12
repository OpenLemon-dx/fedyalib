"""Компактный логгер fedyalib с уровнями и кольцевым буфером в RAM.

Особенности для CircuitPython / Zest:

* форматирование через ``str.format()`` (без f-строк и модулей CPython);
* кольцевый буфер хранит последние N сообщений в обычном list — можно
  отдать в ОС/плагин для отладки без обращения к файловой системе;
* вывод в консоль можно отключить (``echo=False``), оставив только буфер;
* ошибки вывода никогда не роняют логгер: ``print`` обёрнут в try/except.
"""

import time

DEBUG = 10
INFO = 20
WARN = 30
ERROR = 40

_LEVEL_NAMES = {
    DEBUG: "DEBUG",
    INFO: "INFO",
    WARN: "WARN",
    ERROR: "ERROR",
}

_LEVEL_VALUES = {
    "DEBUG": DEBUG,
    "INFO": INFO,
    "WARN": WARN,
    "WARNING": WARN,
    "ERROR": ERROR,
    "debug": DEBUG,
    "info": INFO,
    "warn": WARN,
    "warning": WARN,
    "error": ERROR,
}

#: Размер кольцевого буфера по умолчанию (записей).
DEFAULT_RING_SIZE = 64


def level_name(level):
    """Возвращает строковое имя уровня логирования.

    :param level: int-уровень (DEBUG/INFO/WARN/ERROR)
    :return: строка вида ``"INFO"``; для неизвестных — ``"L{level}"``
    """
    return _LEVEL_NAMES.get(level, "L{}".format(level))


def level_value(level, default=INFO):
    """Приводит уровень (int или строка) к int.

    :param level: int (10/20/30/40) или строка (``"info"`` и т.п.)
    :param default: значение, если уровень не распознан
    :return: int-уровень
    """
    if isinstance(level, int):
        return level
    value = _LEVEL_VALUES.get(str(level))
    return default if value is None else value


def _format_message(message, args):
    """Безопасно форматирует сообщение с аргументами."""
    if not args:
        return str(message)
    try:
        return str(message).format(*args)
    except Exception:
        parts = [str(message)]
        for arg in args:
            parts.append(str(arg))
        return " ".join(parts)


class Logger(object):
    """Логгер с фильтром по уровню, кольцевым буфером и опциональным echo.

    :param name: имя логгера (обычно id ОС или модуля)
    :param level: минимальный уровень (int или строка), сообщения ниже
        отбрасываются
    :param ring_size: ёмкость кольцевого буфера; 0 — буфер отключён
    :param echo: выводить ли записи в консоль (``print``)
    """

    def __init__(self, name="fedyalib", level=INFO, ring_size=DEFAULT_RING_SIZE, echo=True):
        self.name = str(name)
        self.level = level_value(level)
        self.ring_size = int(ring_size)
        self.echo = bool(echo)
        self._ring = []

    # ------------------------------------------------------------------
    # Управление
    # ------------------------------------------------------------------
    def set_level(self, level):
        """Устанавливает минимальный уровень логирования.

        :param level: int (DEBUG=10, INFO=20, WARN=30, ERROR=40) или строка
        """
        self.level = level_value(level)

    def clear(self):
        """Очищает кольцевой буфер."""
        del self._ring[:]

    def records(self):
        """Возвращает копию кольцевого буфера отформатированными строками.

        :return: список строк вида ``"[12.345] [INFO] os: сообщение"``
        """
        out = []
        for ts, level, name, message in self._ring:
            out.append(
                "[{:.3f}] [{}] {}: {}".format(ts, level_name(level), name, message)
            )
        return out

    def last(self, count=1):
        """Возвращает последние ``count`` записей буфера (новые в конце).

        :param count: сколько записей вернуть
        :return: список строк
        """
        if count <= 0:
            return []
        return self.records()[-count:]

    # ------------------------------------------------------------------
    # Запись
    # ------------------------------------------------------------------
    def _emit(self, level, name, message):
        if level < self.level:
            return
        ts = time.monotonic()
        if self.ring_size > 0:
            self._ring.append((ts, level, name, message))
            overflow = len(self._ring) - self.ring_size
            if overflow > 0:
                del self._ring[0:overflow]
        if self.echo:
            try:
                print(
                    "[{:.3f}] [{}] {}: {}".format(
                        ts, level_name(level), name, message
                    )
                )
            except Exception:
                # Консоль недоступна — логирование не должно падать.
                pass

    def log(self, level, message, *args):
        """Записывает сообщение с указанным уровнем.

        :param level: int-уровень или строка (``"warn"`` и т.п.)
        :param message: текст; может содержать ``{}`` для ``args``
        :param *args: аргументы для ``str.format``
        """
        value = level_value(level)
        self._emit(value, self.name, _format_message(message, args))

    def debug(self, message, *args):
        """Уровень DEBUG — подробная отладка (по умолчанию может не печататься)."""
        self._emit(DEBUG, self.name, _format_message(message, args))

    def info(self, message, *args):
        """Уровень INFO — штатные сообщения о ходе работы."""
        self._emit(INFO, self.name, _format_message(message, args))

    def warning(self, message, *args):
        """Уровень WARN — подозрительные, но не фатальные ситуации."""
        self._emit(WARN, self.name, _format_message(message, args))

    #: Синоним :meth:`warning` для короткого вызова ``log.warn(...)``.
    warn = warning

    def error(self, message, *args):
        """Уровень ERROR — ошибки, которые пережила обёртка try/except."""
        self._emit(ERROR, self.name, _format_message(message, args))

    def exception(self, message, error, *args):
        """Логирует сообщение уровня ERROR и печатает traceback исключения.

        :param message: текст сообщения (с ``{}`` под ``error`` не нужен —
            исключение подставляется последним аргументом формата)
        :param error: объект исключения
        :param *args: доп. аргументы формата (до error)
        """
        self._emit(ERROR, self.name, _format_message(message, args) + " :: " + str(error))
        try:
            import sys

            sys.print_exception(error)
        except Exception:
            pass

    def __repr__(self):
        return "Logger(name={!r}, level={})".format(self.name, level_name(self.level))


# Реестр именованных логгеров: один логгер на имя — без лишних аллокациций.
_LOGGERS = {}


def get_logger(name=None, level=None, ring_size=None, echo=None):
    """Возвращает (и кэширует) именованный логгер.

    Повторный вызов с тем же именем возвращает тот же объект — это
    позволяет ОС и плагинам управлять уровнем централизованно.

    :param name: имя логгера; None — общий логгер ``"fedyalib"``
    :param level: применить уровень при первом создании
    :param ring_size: применить размер буфера при первом создании
    :param echo: применить режим echo при первом создании
    :return: объект :class:`Logger`
    """
    key = str(name) if name else "fedyalib"
    logger = _LOGGERS.get(key)
    if logger is None:
        kwargs = {}
        if level is not None:
            kwargs["level"] = level
        if ring_size is not None:
            kwargs["ring_size"] = ring_size
        if echo is not None:
            kwargs["echo"] = echo
        logger = Logger(key, **kwargs)
        _LOGGERS[key] = logger
    return logger
