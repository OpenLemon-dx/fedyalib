"""Лёгкий HTTP-клиент fedyalib поверх adafruit_requests.

Ключевые свойства:

* ``adafruit_requests`` и ``socketpool``/``wifi`` импортируются **лениво**,
  при первом запросе: сама библиотека fedyalib можно импортировать без
  установленных зависимостей (удобно для отладки на настольном Python);
* создаётся одна ``Session`` на клиент и переиспользуется;
* поддержаны и старое API (``Session(pool, ssl_context)``), и новое
  (``Session(pool)`` / ``Session()`` с adafruit_connection_manager) —
  клиент пробует варианты по порядку;
* все сетевые ошибки, HTTP-статусы >= 400 и битый JSON превращаются в
  :class:`NetworkError` с ``status_code``/``url`` — ОС ловит одно
  исключение вместо десятка;
* в каждый запрос кладутся заголовки идентичности: ``X-OS-ID``,
  ``X-OS-Version``, ``X-Fedyalib-Version``, ``X-Device-ID`` и
  ``Authorization: Bearer <device_token>``, если устройство привязано;
* ``api_base_url`` читается **только** из пользовательского конфига —
  URL сервера в библиотеку не вшит.
"""

import json

from .config import ConfigManager
from .logger import get_logger
from . import __version__ as _FEDYALIB_VERSION


class NetworkError(Exception):
    """Ошибки HTTP-клиента.

    :param message: человекочитаемое описание
    :param status_code: HTTP-статус ответа или None (если до ответа не дошло)
    :param url: URL запроса или None
    """

    def __init__(self, message, status_code=None, url=None):
        super(NetworkError, self).__init__(message)
        self.status_code = status_code
        self.url = url

    def __str__(self):
        base = super(NetworkError, self).__str__()
        if self.status_code is not None:
            return "{} (status={}, url={})".format(base, self.status_code, self.url)
        if self.url is not None:
            return "{} (url={})".format(base, self.url)
        return base


# ---------------------------------------------------------------------------
# Минимальный percent-encoding (urllib в CircuitPython нет)
# ---------------------------------------------------------------------------

_SAFE_BYTES = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~")


def _quote(value):
    """Percent-кодирует строку в UTF-8 (RFC 3986, без urllib)."""
    data = str(value).encode("utf-8")
    out = []
    for index in range(len(data)):
        byte = data[index]
        if byte in _SAFE_BYTES:
            out.append(chr(byte))
        elif byte == 32:
            out.append("%20")
        else:
            out.append("%{:02X}".format(byte))
    return "".join(out)


def _urlencode(params):
    """Собирает query-строку из dict параметров."""
    parts = []
    for key in params:
        parts.append("{}={}".format(_quote(key), _quote(params[key])))
    return "&".join(parts)


def _safe_text(response):
    """Безопасно извлекает текст тела ответа (для диагностики ошибок)."""
    try:
        return str(response.text)
    except Exception:
        return ""


class HttpClient(object):
    """HTTP-клиент с JSON-хелперами, таймаутами и заголовками ОС.

    :param config: :class:`fedyalib.config.ConfigManager` — источник
        ``api_base_url`` и ``device_token``; если None — создаётся свой
    :param logger: логгер; если None — общий логгер ``"net"``
    :param timeout: таймаут запроса в секундах (по умолчанию 10)
    :param os_id: id ОС для заголовка ``X-OS-ID``
    :param os_version: версия ОС для заголовка ``X-OS-Version``
    """

    def __init__(self, config=None, logger=None, timeout=10.0, os_id=None, os_version=None):
        self.config = config if config is not None else ConfigManager(
            logger=logger or get_logger("net")
        )
        self.log = logger or get_logger("net")
        self.timeout = float(timeout)
        self.os_id = os_id
        self.os_version = os_version
        self._session = None

    # ------------------------------------------------------------------
    # Сессия
    # ------------------------------------------------------------------
    @property
    def is_ready(self):
        """True, если HTTP-сессия уже создана (до первого запроса — False)."""
        return self._session is not None

    def _ensure_session(self):
        """Лениво создаёт HTTP-сессию или бросает NetworkError."""
        if self._session is not None:
            return
        try:
            import wifi
            import socketpool
        except ImportError as error:
            raise NetworkError(
                "модули wifi/socketpool недоступны: {}".format(error)
            )
        if not getattr(wifi.radio, "connected", False):
            raise NetworkError("Wi-Fi не подключён — проверьте net_status")
        try:
            import adafruit_requests as requests
        except ImportError as error:
            raise NetworkError(
                "adafruit_requests не установлен (см. lib/README.md): {}".format(error)
            )
        pool = socketpool.SocketPool(wifi.radio)
        ssl_context = None
        try:
            import ssl

            ssl_context = ssl.create_default_context()
        except Exception:
            ssl_context = None

        attempts = []
        if ssl_context is not None:
            attempts.append(lambda: requests.Session(pool, ssl_context))
        attempts.append(lambda: requests.Session(pool))
        attempts.append(lambda: requests.Session())

        errors = []
        session = None
        for factory in attempts:
            try:
                session = factory()
                break
            except Exception as error:  # несовместимая сигнатура Session
                errors.append(str(error))
        if session is None:
            raise NetworkError(
                "не удалось создать HTTP-сессию: {}".format("; ".join(errors) or "нет вариантов")
            )
        self._session = session
        self.log.debug("HTTP-сессия создана")

    # ------------------------------------------------------------------
    # URL и заголовки
    # ------------------------------------------------------------------
    def _resolve_url(self, path):
        """Собирает абсолютный URL: абсолютный путь — как есть, иначе
        base + path.

        :raises NetworkError: если путь относительный, а api_base_url
            не настроен
        """
        text = str(path)
        if text.startswith("http://") or text.startswith("https://"):
            return text
        base = self.config.api_base_url
        if not base:
            raise NetworkError(
                "api_base_url не настроен (settings.toml / user_config.json); "
                "относительный путь: {}".format(text)
            )
        return base + "/" + text.lstrip("/")

    def headers(self, extra=None):
        """Формирует стандартные заголовки запроса.

        :param extra: дополнительные заголовки поверх базовых
        :return: dict заголовков
        """
        headers = {
            "User-Agent": "fedyalib/{}".format(_FEDYALIB_VERSION),
            "Accept": "application/json",
            "X-Fedyalib-Version": _FEDYALIB_VERSION,
            "X-OS-ID": str(self.os_id or self.config.get("os_id", "unknown")),
            "X-OS-Version": str(self.os_version or self.config.get("os_version", "0.0.0")),
        }
        device_id = self.config.device_id
        if device_id:
            headers["X-Device-ID"] = device_id
        token = self.config.device_token
        if token:
            headers["Authorization"] = "Bearer {}".format(token)
        if extra:
            headers.update(extra)
        return headers

    # ------------------------------------------------------------------
    # Запросы
    # ------------------------------------------------------------------
    def request_json(self, method, path, payload=None, params=None, headers=None, timeout=None):
        """Выполняет запрос и возвращает разобранный JSON.

        :param method: HTTP-метод (``"GET"``, ``"POST"`` и т.д.)
        :param path: относительный путь (к api_base_url) или абсолютный URL
        :param payload: объект для тела запроса (будет ``json.dumps``);
            для GET обычно None
        :param params: dict query-параметров
        :param headers: дополнительные заголовки
        :param timeout: таймаут только для этого запроса (сек)
        :return: объект, разобранный из JSON (dict/list/...)
        :raises NetworkError: нет сети/зависимостей, HTTP >= 400,
            не-JSON ответ, таймаут
        """
        url = self._resolve_url(path)
        if params:
            url = url + ("&" if "?" in url else "?") + _urlencode(params)
        request_headers = self.headers(headers)
        data = None
        if payload is not None:
            data = json.dumps(payload)
            if "Content-Type" not in request_headers:
                request_headers["Content-Type"] = "application/json"
        self._ensure_session()

        response = None
        try:
            response = self._session.request(
                method.upper(),
                url,
                data=data,
                headers=request_headers,
                timeout=self.timeout if timeout is None else timeout,
            )
            status = response.status_code
            if status >= 400:
                body = _safe_text(response)[:200]
                self.log.warning("HTTP {} для {}: {}", status, url, body)
                raise NetworkError(
                    "HTTP {}".format(status), status_code=status, url=url
                )
            try:
                return response.json()
            except ValueError:
                body = _safe_text(response)[:200]
                raise NetworkError(
                    "ответ не является JSON: {}".format(body),
                    status_code=status,
                    url=url,
                )
        except NetworkError:
            raise
        except OSError as error:
            # Сетевые сокеты бросают OSError (таймаут, обрыв, нет маршрута).
            self.log.warning("сетевая ошибка для {}: {}", url, error)
            raise NetworkError("сетевая ошибка: {}".format(error), url=url)
        except Exception as error:
            self.log.warning("ошибка запроса {}: {}", url, error)
            raise NetworkError("ошибка запроса: {}".format(error), url=url)
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass

    def get_json(self, path, params=None, headers=None, timeout=None):
        """GET-запрос с возвратом JSON.

        :param path: относительный путь или абсолютный URL
        :param params: dict query-параметров
        :param headers: дополнительные заголовки
        :param timeout: таймаут запроса (сек)
        :return: разобранный JSON
        :raises NetworkError: при любой сетевой/форматной ошибке
        """
        return self.request_json("GET", path, params=params, headers=headers, timeout=timeout)

    def post_json(self, path, payload=None, params=None, headers=None, timeout=None):
        """POST-запрос с JSON-телом и возвратом JSON.

        :param path: относительный путь или абсолютный URL
        :param payload: объект тела запроса (по умолчанию {})
        :param params: dict query-параметров
        :param headers: дополнительные заголовки
        :param timeout: таймаут запроса (сек)
        :return: разобранный JSON
        :raises NetworkError: при любой сетевой/форматной ошибке
        """
        return self.request_json(
            "POST",
            path,
            payload={} if payload is None else payload,
            params=params,
            headers=headers,
            timeout=timeout,
        )

    def get_raw(self, path, params=None, headers=None, timeout=None):
        """GET-запрос, возвращающий «сырой» ответ для потокового чтения.

        Используется OTA: вызывающий сам итерирует тело и **обязан**
        закрыть ответ (:meth:`close_response` или ``response.close()``).

        :param path: относительный путь или абсолютный URL
        :param params: dict query-параметров
        :param headers: дополнительные заголовки
        :param timeout: таймаут запроса (сек)
        :return: объект ответа adafruit_requests
        :raises NetworkError: нет сети/зависимостей или HTTP >= 400
        """
        url = self._resolve_url(path)
        if params:
            url = url + ("&" if "?" in url else "?") + _urlencode(params)
        self._ensure_session()
        try:
            response = self._session.get(
                url,
                headers=self.headers(headers),
                timeout=self.timeout if timeout is None else timeout,
            )
        except NetworkError:
            raise
        except OSError as error:
            raise NetworkError("сетевая ошибка: {}".format(error), url=url)
        except Exception as error:
            raise NetworkError("ошибка запроса: {}".format(error), url=url)
        if response.status_code >= 400:
            status = response.status_code
            try:
                response.close()
            except Exception:
                pass
            raise NetworkError("HTTP {}".format(status), status_code=status, url=url)
        return response

    @staticmethod
    def close_response(response):
        """Безопасно закрывает сырой ответ (ошибки игнорируются).

        :param response: объект ответа из :meth:`get_raw`
        """
        if response is None:
            return
        try:
            response.close()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Claiming / привязка устройства
    # ------------------------------------------------------------------
    def claim(self, claim_code, device_id=None, path="claim"):
        """Привязывает устройство к серверу и сохраняет device_token.

        Ответ сервера должен содержать ``device_token`` (или ``token``).
        Токен немедленно пишется в ``user_config.json`` через
        :meth:`fedyalib.config.ConfigManager.claim_device` — обновление ОС
        его никогда не затирает. Повторный claim заменяет токен.

        :param claim_code: код привязки, показанный пользователю/выданный API
        :param device_id: id устройства; если None — берётся из конфига
        :param path: endpoint относительно api_base_url (по умолчанию
            ``"claim"`` — меняется под API конкретного бэкенда)
        :return: сырой JSON-ответ сервера (в нём минимум device_token)
        :raises NetworkError: сервер недоступен, HTTP >= 400 или не вернул
            токен
        :raises ConfigError: пустой claim_code / ошибка записи конфига
        """
        if not claim_code:
            raise NetworkError("claim: пустой claim_code")
        payload = {"claim_code": str(claim_code)}
        target_id = device_id or self.config.device_id
        if target_id:
            payload["device_id"] = str(target_id)
        result = self.post_json(path, payload)
        token = None
        if isinstance(result, dict):
            token = result.get("device_token") or result.get("token")
        if not token:
            raise NetworkError(
                "claim: сервер не вернул device_token", url=str(path)
            )
        self.config.claim_device(token, device_id=target_id)
        self.log.info("claim выполнен, токен сохранён в user_config.json")
        return result

    def close(self):
        """Закрывает HTTP-сессию (повторный запрос создаст новую)."""
        if self._session is None:
            return
        close = getattr(self._session, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass
        self._session = None

    def __repr__(self):
        return "HttpClient(os_id={!r}, ready={})".format(self.os_id, self.is_ready)
