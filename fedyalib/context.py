"""Единый контекст колонки FedyaContext (ctx) и фабрика create_context().

Контекст — точка входа для ОС, форков и плагинов:

* регистрирует обработчики событий (``on`` / ``once`` / ``off``);
* вызывает их через ``emit`` **всегда** в обёртке try/except: ошибка
  плагина логируется (включая traceback), но не останавливает главный
  цикл колонки;
* владеет конфигом (:class:`~fedyalib.config.ConfigManager`) и логгером;
* лениво создаёт HTTP-клиент (``ctx.http``) — ``adafruit_requests``
  подгружается только при реальной необходимости;
* предоставляет простой главный цикл :meth:`FedyaContext.run` с событием
  ``tick`` и периодическим ``gc.collect()``.
"""

import gc
import sys
import time

from .config import ConfigManager
from .events import Event, READY, SHUTDOWN, TICK
from .logger import get_logger


class FedyaContext(object):
    """Единый объект контекста (``ctx``) для ОС и плагинов.

    :param os_id: стабильный идентификатор ОС (из os.json), например
        ``"fedyaos"`` или ``"my-fedya-os"``
    :param os_version: версия ОС строкой, например ``"1.2.0"``
    :param logger: свой :class:`fedyalib.logger.Logger`; если None —
        логгер с именем os_id
    :param config: свой :class:`fedyalib.config.ConfigManager`; если None —
        создаётся новый
    :param base_dir: базовый каталог для нового ConfigManager
        (по умолчанию — корень CIRCUITPY)
    """

    def __init__(self, os_id=None, os_version=None, logger=None, config=None, base_dir=""):
        self.os_id = str(os_id) if os_id else "unknown-os"
        self.os_version = str(os_version) if os_version else "0.0.0"
        self.log = logger or get_logger(self.os_id)
        if config is not None:
            self.config = config
        else:
            self.config = ConfigManager(base_dir=base_dir, logger=get_logger("config"))
        self._handlers = {}
        self._running = False
        self._http = None
        #: Счётчик тиков с момента запуска :meth:`run`.
        self.tick_count = 0

    # ------------------------------------------------------------------
    # HTTP-клиент (ленивая инициализация)
    # ------------------------------------------------------------------
    @property
    def http(self):
        """HTTP-клиент :class:`fedyalib.net.HttpClient`, создаваемый лениво.

        Сессия не создаётся до первого запроса; при отсутствии
        ``adafruit_requests`` или Wi-Fi первый запрос бросит NetworkError,
        а сам импорт библиотеки не упадёт.

        :raises NetworkError: при первой неудачной попытке создания сессии
        """
        if self._http is None:
            from .net import HttpClient

            self._http = HttpClient(
                config=self.config,
                logger=get_logger("net"),
                os_id=self.os_id,
                os_version=self.os_version,
            )
        return self._http

    # ------------------------------------------------------------------
    # Реестр обработчиков
    # ------------------------------------------------------------------
    def on(self, name, handler=None):
        """Регистрирует обработчик события и возвращает его (можно декоратором).

        Дубликаты игнорируются. Обработчик вызывается с одним аргументом —
        объектом :class:`fedyalib.events.Event`.

        :param name: имя события (константа или строка ОС/плагина)
        :param handler: вызываемый объект ``handler(event)``
        :return: тот же handler (удобно для ``@ctx.on(TICK)``)
        :raises TypeError: если handler не callable
        """
        if handler is None:
            return lambda fn: self.on(name, fn)
        if not callable(handler):
            raise TypeError("обработчик события должен быть callable")
        bucket = self._handlers.get(name)
        if bucket is None:
            bucket = []
            self._handlers[name] = bucket
        if handler not in bucket:
            bucket.append(handler)
        return handler

    def once(self, name, handler):
        """Регистрирует обработчик, срабатывающий ровно один раз.

        После первого вызова обработчик автоматически отписывается.

        :param name: имя события
        :param handler: вызываемый объект ``handler(event)``
        :return: обёртка-обработчик (её можно передать в :meth:`off`)
        """
        def _wrapper(event):
            self.off(name, _wrapper)
            handler(event)

        return self.on(name, _wrapper)

    def off(self, name, handler=None):
        """Снимает обработчик(и) события.

        :param name: имя события
        :param handler: конкретный обработчик; None — снять все обработчики
            события
        :return: True, если что-то было удалено
        """
        bucket = self._handlers.get(name)
        if not bucket:
            return False
        if handler is None:
            del self._handlers[name]
            return True
        try:
            bucket.remove(handler)
            return True
        except ValueError:
            return False

    def handlers(self, name):
        """Возвращает копию списка обработчиков события.

        :param name: имя события
        :return: tuple обработчиков (возможно, пустой)
        """
        bucket = self._handlers.get(name)
        if not bucket:
            return ()
        return tuple(bucket)

    # ------------------------------------------------------------------
    # Доставка событий
    # ------------------------------------------------------------------
    def emit(self, name, data=None, source=None):
        """Доставляет событие всем обработчикам безопасным способом.

        Каждый обработчик вызывается в try/except Exception: исключение
        логируется (сообщением ERROR и traceback) и **не** прерывает
        доставку остальным обработчикам и работу главного цикла.

        :param name: имя события
        :param data: полезная нагрузка (dict по договорённости)
        :param source: источник события (id плагина/модуля)
        :return: созданный объект :class:`fedyalib.events.Event`
        """
        event = Event(name, data=data, source=source, timestamp=time.monotonic())
        bucket = self._handlers.get(name)
        if not bucket:
            return event
        # Копия: обработчик может менять реестр во время диспетчеризации.
        for handler in tuple(bucket):
            try:
                handler(event)
            except Exception as error:  # noqa: BLE001 — изоляция плагинов
                self._log_handler_error(name, error)
        return event

    def call(self, fn, *args, **kwargs):
        """Безопасно вызывает произвольную функцию (аналог emit для кода).

        :param fn: вызываемая функция
        :param *args: позиционные аргументы
        :param **kwargs: именованные аргументы
        :return: True при успехе, False при исключении (ошибка логируется)
        """
        try:
            fn(*args, **kwargs)
            return True
        except Exception as error:  # noqa: BLE001
            label = getattr(fn, "__name__", repr(fn))
            self._log_handler_error(label, error)
            return False

    def _log_handler_error(self, label, error):
        """Логирует ошибку обработчика, не бросая исключений."""
        try:
            self.log.error("обработчик '{}' не отработал: {}", label, error)
        except Exception:
            pass
        try:
            sys.print_exception(error)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Главный цикл
    # ------------------------------------------------------------------
    def run(self, tick_period=0.5, max_ticks=None):
        """Запускает главный цикл с событиями ``ready`` и ``tick``.

        Цикл завершается по :meth:`stop`, по ``max_ticks`` или по
        прерыванию с клавиатуры (KeyboardInterrupt пробрасывается дальше).
        Каждые 16 тиков вызывается ``gc.collect()`` — защита от
        фрагментации heap при долгой работе.

        :param tick_period: период тика в секундах
        :param max_ticks: остановить после N тиков (удобно для тестов);
            None — работать до :meth:`stop`
        """
        self._running = True
        self.tick_count = 0
        try:
            self.emit(READY, {"os_id": self.os_id, "os_version": self.os_version})
            next_tick = time.monotonic()
            while self._running:
                now = time.monotonic()
                if now >= next_tick:
                    next_tick = now + tick_period
                    ticks = self.tick_count
                    self.tick_count += 1
                    self.emit(TICK, {"ticks": ticks, "monotonic": now})
                    if self.tick_count % 16 == 0:
                        gc.collect()
                    if max_ticks is not None and self.tick_count >= max_ticks:
                        break
                time.sleep(0.01)

        finally:
            self._running = False

    def stop(self):
        """Останавливает цикл :meth:`run` (идемпотентно)."""
        self._running = False

    @property
    def running(self):
        """True, пока крутится :meth:`run`."""
        return self._running

    def shutdown(self):
        """Корректно завершает работу: событие ``shutdown`` + закрытие HTTP.

        Вызывается из ``finally`` в code.py — гарантирует, что ОС успеет
        попрощаться с плагинами перед перезагрузкой.
        """
        self._running = False
        try:
            self.emit(SHUTDOWN, {})
        except Exception as error:  # noqa: BLE001 — emit и так изолирован
            self._log_handler_error("shutdown", error)
        if self._http is not None:
            try:
                self._http.close()
            except Exception:
                pass
            self._http = None

    def __repr__(self):
        return "FedyaContext(os_id={!r}, os_version={!r})".format(
            self.os_id, self.os_version
        )


def create_context(os_id=None, os_version=None, logger=None, config=None, base_dir=""):
    """Фабрика контекста — основная точка входа приложения.

    Рекомендуемый порядок: прочитать ``os.json``, передать из него
    ``os_id`` и ``os_version``, зарегистрировать хуки, вызвать
    ``ctx.run()``.

    :param os_id: идентификатор ОС из os.json
    :param os_version: версия ОС из os.json
    :param logger: свой логгер (по умолчанию — логгер с именем os_id)
    :param config: свой ConfigManager (по умолчанию создаётся)
    :param base_dir: базовый каталог для нового ConfigManager
    :return: объект :class:`FedyaContext`
    """
    return FedyaContext(
        os_id=os_id,
        os_version=os_version,
        logger=logger,
        config=config,
        base_dir=base_dir,
    )
