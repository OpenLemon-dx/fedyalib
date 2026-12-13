"""Базовые примитивы OTA-обновления для fedyalib.

Библиотека **не** реализует политику обновления конкретной ОС (откуда
брать манифест, когда перезагружаться) — она даёт проверенные кирпичи:

* :func:`parse_version` / :func:`compare_versions` — сравнение версий
  строкового вида ``"1.2.3"`` без сторонних зависимостей;
* :func:`load_manifest` — чтение и валидация локального ``os.json``;
* :func:`check_update` — решение «есть ли обновление» с учётом
  ``min_fedyalib_version``; ``min_zest_version`` проверяется отдельно;
* :func:`stage_files` + :func:`apply_staged` — двухфазная установка:
  сначала **все** файлы скачиваются в ``*.tmp`` (исходники не трогаются),
  затем подменяются с резервными копиями ``*.bak`` и попыткой отката
  при сбое;
* отказ от записи в :data:`fedyalib.config.RESERVED_FILES`
  (``settings.toml``, ``user_config.json``, ``plugins_state.json``,
  ``state.json``) — пользовательские данные переживают любое обновление.
"""

import json
import os

from .config import is_reserved
from .logger import get_logger
from .net import NetworkError
from . import __version__ as _FEDYALIB_VERSION

#: Имя локального манифеста ОС в корне CIRCUITPY.
MANIFEST_FILE = "os.json"

#: Обязательные поля манифеста.
REQUIRED_MANIFEST_FIELDS = ("name", "os_id", "version")


class OtaError(Exception):
    """Ошибка проверки или установки обновления."""


# ---------------------------------------------------------------------------
# Версии
# ---------------------------------------------------------------------------

def parse_version(text):
    """Разбирает строку версии в кортеж неотрицательных int.

    Понимает ``"1.2.3"``, ``"v2.0"``, ``"1.4.1-beta"`` (суффикс
    отбрасывается), числа с плавающей точкой не поддерживаются намеренно.

    :param text: строка версии (или готовый tuple/list чисел)
    :return: кортеж, например ``(1, 2, 3)``; при пустом вводе — ``(0,)``
    """
    if text is None:
        return (0,)
    if isinstance(text, (tuple, list)):
        parts = []
        for item in text:
            try:
                parts.append(int(item))
            except (TypeError, ValueError):
                parts.append(0)
        return tuple(parts) or (0,)
    normalized = str(text).strip()
    while normalized[:1] in ("v", "V"):
        normalized = normalized[1:]
    parts = []
    for chunk in normalized.split("."):
        digits = ""
        for char in chunk:
            if char.isdigit():
                digits += char
            else:
                break
        parts.append(int(digits) if digits else 0)
        if len(digits) != len(chunk) or len(parts) >= 4:
            break
    return tuple(parts) or (0,)


def compare_versions(a, b):
    """Сравнивает две версии.

    :param a: версия (строка или tuple)
    :param b: версия (строка или tuple)
    :return: -1 если a < b, 0 если равны, 1 если a > b
    """
    left = parse_version(a)
    right = parse_version(b)
    length = max(len(left), len(right))
    left = left + (0,) * (length - len(left))
    right = right + (0,) * (length - len(right))
    if left < right:
        return -1
    if left > right:
        return 1
    return 0


# ---------------------------------------------------------------------------
# Манифесты
# ---------------------------------------------------------------------------

def load_manifest(path=MANIFEST_FILE, logger=None):
    """Читает и валидирует JSON-манифест ОС.

    :param path: путь к os.json
    :param logger: логгер для предупреждений (опционально)
    :return: dict манифеста
    :raises OtaError: файл отсутствует, невалидный JSON, не JSON-объект
        или нет обязательных полей
    """
    log = logger or get_logger("ota")
    try:
        with open(path, "r") as handle:
            data = json.load(handle)
    except OSError as error:
        raise OtaError("манифест {} не читается: {}".format(path, error))
    except ValueError:
        raise OtaError("манифест {} — невалидный JSON".format(path))
    if not isinstance(data, dict):
        raise OtaError("манифест {} должен быть JSON-объектом".format(path))
    for field in REQUIRED_MANIFEST_FIELDS:
        if field not in data:
            raise OtaError("в манифесте {} нет обязательного поля {!r}".format(path, field))
    log.debug("манифест {} загружен: версия {}", path, data.get("version"))
    return data


def is_compatible(manifest, fedyalib_version=None):
    """Проверяет манифест на совместимость с установленной fedyalib.

    :param manifest: dict манифеста
    :param fedyalib_version: версия fedyalib; по умолчанию — текущая
    :return: True, если ``min_fedyalib_version`` не превышает текущую
        версию библиотеки (или поле отсутствует)
    """
    required = manifest.get("min_fedyalib_version")
    if not required:
        return True
    current = fedyalib_version or _FEDYALIB_VERSION
    return compare_versions(required, current) <= 0


def is_zest_compatible(manifest, zest_version):
    """Проверяет манифест на совместимость с прошивкой Zest.

    :param manifest: dict манифеста
    :param zest_version: строка версии прошивки (например ``"10.0.0"``);
        None означает, что проверка пропущена
    :return: True, если ``min_zest_version`` установлен и не превышает
        ``zest_version``; если ``zest_version`` не передан — True
        (проверку нельзя выполнить, но и запрещать старт не будем)
    """
    required = manifest.get("min_zest_version")
    if not required:
        return True
    if not zest_version:
        return True
    return compare_versions(required, zest_version) <= 0


def check_update(manifest, current_version, fedyalib_version=None):
    """Принимает решение об обновлении по удалённому/локальному манифесту.

    :param manifest: dict манифеста с полями ``version``,
        ``min_fedyalib_version`` (опц.) и ``description`` (опц.)
    :param current_version: текущая версия ОС (строка)
    :param fedyalib_version: версия fedyalib; по умолчанию — текущая
    :return: dict::

        {
          "available": bool,      # есть ли что ставить
          "compatible": bool,     # проходит ли min_fedyalib_version
          "current": str,         # что сейчас
          "latest": str,          # что предлагают
          "description": str,     # описание обновления (может быть "")
        }

    :raises OtaError: если в манифесте нет поля ``version``
    """
    if "version" not in manifest:
        raise OtaError("манифест не содержит поля version")
    latest = str(manifest.get("version"))
    compatible = is_compatible(manifest, fedyalib_version)
    available = compatible and compare_versions(latest, current_version) > 0
    return {
        "available": available,
        "compatible": compatible,
        "current": str(current_version),
        "latest": latest,
        "description": str(manifest.get("description", "") or ""),
    }


def fetch_remote_manifest(http, path="update.json", timeout=None):
    """Загружает манифест обновления по HTTP.

    :param http: :class:`fedyalib.net.HttpClient`
    :param path: относительный путь или абсолютный URL манифеста
    :param timeout: таймаут запроса (сек)
    :return: dict манифеста (валидация полей — на стороне
        :func:`check_update`)
    :raises NetworkError: сетевая ошибка (из net)
    :raises OtaError: ответ не является JSON-объектом
    """
    data = http.get_json(path, timeout=timeout)
    if not isinstance(data, dict):
        raise OtaError("удалённый манифест {} не является JSON-объектом".format(path))
    return data


# ---------------------------------------------------------------------------
# Безопасное скачивание и применение файлов
# ---------------------------------------------------------------------------

def _remove(path):
    """Тихо удаляет файл (best-effort)."""
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def _exists(path):
    """True, если файл существует."""
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def download_file(http, url, dest_path, logger=None, max_bytes=None):
    """Скачивает один файл в ``dest_path + ".tmp"`` (оригинал не трогается).

    Файл из :data:`fedyalib.config.RESERVED_FILES` скачивать запрещено —
    это последний рубеж защиты пользовательских настроек.

    :param http: :class:`fedyalib.net.HttpClient`
    :param url: относительный путь или абсолютный URL файла
    :param dest_path: целевой путь на диске
    :param logger: логгер (опционально)
    :param max_bytes: если задан и Content-Length превышает лимит — отказ
        **до** загрузки в RAM (защита от OOM)
    :return: путь к скачанному временному файлу (``dest_path + ".tmp"``)
    :raises OtaError: цель зарезервирована, неполная загрузка,
        превышен лимит размера
    :raises NetworkError: сетевая ошибка (из net)
    """
    log = logger or get_logger("ota")
    if is_reserved(dest_path):
        raise OtaError("файл зарезервирован и не может быть заменён: {}".format(dest_path))
    tmp = str(dest_path) + ".tmp"
    response = None
    try:
        response = http.get_raw(url)
        expected = None
        try:
            raw_length = response.headers.get("content-length") or response.headers.get("Content-Length")
            if raw_length:
                expected = int(raw_length)
        except (ValueError, TypeError, AttributeError):
            expected = None
        if expected is not None and max_bytes is not None and expected > max_bytes:
            raise OtaError(
                "файл {} слишком большой ({} > {} байт)".format(url, expected, max_bytes)
            )
        body = response.content
        written = len(body)
        if max_bytes is not None and written > max_bytes:
            raise OtaError("файл {} слишком большой ({} > {} байт)".format(url, written, max_bytes))
        if expected is not None and written != expected:
            raise OtaError(
                "неполная загрузка {} ({}/{})".format(url, written, expected)
            )
        with open(tmp, "wb") as handle:
            handle.write(body)
        log.info("скачано {} → {} ({} байт)", url, tmp, written)
        return tmp
    except (OtaError, NetworkError):
        _remove(tmp)
        raise
    except Exception as error:
        _remove(tmp)
        raise OtaError("ошибка загрузки {}: {}".format(url, error))
    finally:
        http.close_response(response)


def stage_files(http, files, logger=None, max_bytes=None):
    """Скачивает все файлы обновления во временные (стадия 1 из 2).

    Ни один исходный файл при этом не изменяется: при сбое на любом
    файле уже скачанные ``*.tmp`` удаляются, колонка продолжает работать
    на старой версии.

    :param http: :class:`fedyalib.net.HttpClient`
    :param files: список записей ``{"url": ..., "path": ...}`` или кортежей
        ``(url, path)``
    :param logger: логгер (опционально)
    :param max_bytes: лимит размера одного файла (см. :func:`download_file`)
    :return: список кортежей ``(tmp_path, dest_path)`` в порядке скачивания
    :raises OtaError: неверная запись, зарезервированная цель или сбой
        загрузки (tmp уже удалены)
    :raises NetworkError: сетевая ошибка
    """
    log = logger or get_logger("ota")
    staged = []
    try:
        for item in files:
            if isinstance(item, dict):
                url = item.get("url")
                dest = item.get("path")
            else:
                url, dest = item[0], item[1]
            if not url or not dest:
                raise OtaError("запись обновления должна содержать url и path: {!r}".format(item))
            if is_reserved(dest):
                raise OtaError("зарезервированный файл в манифесте обновления: {}".format(dest))
            tmp = download_file(http, url, dest, logger=log, max_bytes=max_bytes)
            staged.append((tmp, dest))
        log.info("стадия загрузки завершена: {} файл(ов)", len(staged))
        return staged
    except Exception:
        for tmp, _dest in staged:
            _remove(tmp)
        raise


def apply_staged(staged, logger=None):
    """Применяет скачанные файлы (стадия 2 из 2) с откатом при сбое.

    Для каждого файла: существующий оригинал переименовывается в ``*.bak``,
    ``*.tmp`` подменяет оригинал. Если любой шаг не удался — все уже
    применённые файлы откатываются из ``*.bak``, система возвращается в
    исходное состояние. После успеха ``*.bak`` удаляются.

    :param staged: список кортежей ``(tmp_path, dest_path)`` из
        :func:`stage_files`
    :param logger: логгер (опционально)
    :return: число применённых файлов
    :raises OtaError: зарезервированная цель или сбой перемещения
        (после отката)
    """
    log = logger or get_logger("ota")
    for _tmp, dest in staged:
        if is_reserved(dest):
            raise OtaError("зарезервированный файл в манифесте обновления: {}".format(dest))

    applied = []  # (dest, bak)
    try:
        for tmp, dest in staged:
            bak = None
            if _exists(dest):
                bak = dest + ".bak"
                _remove(bak)
                os.rename(dest, bak)
            try:
                os.rename(tmp, dest)
            except OSError as error:
                if bak is not None:
                    try:
                        os.rename(bak, dest)
                    except OSError:
                        pass
                raise OtaError("не удалось применить {}: {}".format(dest, error))
            applied.append((dest, bak))
        for dest, bak in applied:
            if bak is not None:
                _remove(bak)
        log.info("обновление применено: {} файл(ов)", len(applied))
        return len(applied)
    except Exception:
        # Откат в обратном порядке: убрать новые, вернуть оригиналы.
        for dest, bak in reversed(applied):
            _remove(dest)
            if bak is not None:
                try:
                    os.rename(bak, dest)
                except OSError:
                    pass
        raise


def install_update(http, files, logger=None, max_bytes=None):
    """Полный цикл установки: скачать всё во tmp, затем применить с откатом best-effort.

    :param http: :class:`fedyalib.net.HttpClient`
    :param files: список ``{"url", "path"}`` или кортежей ``(url, path)``
    :param logger: логгер (опционально)
    :param max_bytes: лимит размера одного файла
    :return: число применённых файлов
    :raises OtaError: любой сбой на скачивании или применении
        (оригиналы при этом остаются нетронутыми либо откатываются)
    :raises NetworkError: сетевая ошибка
    """
    staged = stage_files(http, files, logger=logger, max_bytes=max_bytes)
    try:
        return apply_staged(staged, logger=logger)
    except Exception:
        for tmp, _dest in staged:
            _remove(tmp)
        raise


def cleanup_stale_tmp(base_dir="", logger=None):
    """Удаляет осиротевшие ``*.tmp`` после сбоя питания (best-effort).

    ``*.bak`` не трогает: они нужны для возможного отката после
    незавершённого apply.

    :param base_dir: каталог (по умолчанию — корень CIRCUITPY)
    :param logger: логгер (опционально)
    :return: список удалённых имён файлов
    """
    log = logger or get_logger("ota")
    removed = []
    try:
        entries = os.listdir(base_dir or "/")
    except OSError:
        return removed
    for name in entries:
        if name.endswith(".tmp"):
            path = _join_path(base_dir, name)
            if _remove(path):
                removed.append(name)
    if removed:
        log.info("удалено осиротевших tmp-файлов: {}", len(removed))
    return removed


def _join_path(base_dir, name):
    """Соединяет базовую директорию и имя файла."""
    if base_dir:
        return str(base_dir).rstrip("/") + "/" + name
    return name
