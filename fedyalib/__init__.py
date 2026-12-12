"""fedyalib — базовый SDK умной колонки «ФЕДЯ» (проект OpenLemon).

Библиотека даёт **только фундамент** для официальной FedyaOS, форков
и плагинов:

* единый контекст ``ctx`` с безопасным вызовом обработчиков событий;
* работу с пользовательскими настройками и состоянием без их затирания;
* лёгкий HTTP-клиент с заголовками ОС и механизмом claim-привязки;
* примитивы OTA-обновлений с защитой пользовательских файлов;
* компактный логгер с кольцевым буфером в RAM.

Бизнес-логика конкретной ОС в эту библиотеку не входит.

Быстрый старт::

    from fedyalib import create_context, TICK

    ctx = create_context(os_id="my-os", os_version="0.1.0")

    @ctx.on(TICK)
    def on_tick(event):
        pass  # главный цикл колонки

    ctx.run()

Каталог модулей: :mod:`fedyalib.config`, :mod:`fedyalib.context`,
:mod:`fedyalib.events`, :mod:`fedyalib.net`, :mod:`fedyalib.ota`,
:mod:`fedyalib.logger`.
"""

#: Версия библиотеки (семантическое версионирование).
#: Объявляется до импорта подмодулей: net/ota читают её без цикла.
__version__ = "0.1.0"

from .events import (
    Event,
    STANDARD_EVENTS,
    TICK,
    READY,
    SHUTDOWN,
    BUTTON,
    VOICE,
    NET_STATUS,
    UPDATE_AVAILABLE,
    CONFIG_CHANGED,
    PLUGIN_MESSAGE,
    NET_DISCONNECTED,
    NET_CONNECTING,
    NET_CONNECTED,
    NET_STATES,
    ACTION_PRESS,
    ACTION_RELEASE,
    ACTION_LONG_PRESS,
    ACTION_DOUBLE_PRESS,
    BUTTON_ACTIONS,
    VOICE_IDLE,
    VOICE_LISTENING,
    VOICE_PROCESSING,
    VOICE_SPEAKING,
    VOICE_STATES,
)
from .logger import (
    Logger,
    get_logger,
    level_name,
    level_value,
    DEBUG,
    INFO,
    WARN,
    ERROR,
    DEFAULT_RING_SIZE,
)
from .config import (
    ConfigManager,
    ConfigError,
    PROTECTED_FILES,
    RESERVED_FILES,
    SETTINGS_FILE,
    USER_CONFIG_FILE,
    STATE_FILE,
    PLUGINS_STATE_FILE,
    is_protected,
    is_reserved,
    parse_settings_text,
)
from .context import FedyaContext, create_context
from .net import HttpClient, NetworkError
from .ota import (
    OtaError,
    MANIFEST_FILE,
    parse_version,
    compare_versions,
    load_manifest,
    is_compatible,
    is_zest_compatible,
    check_update,
    fetch_remote_manifest,
    download_file,
    stage_files,
    apply_staged,
    install_update,
    cleanup_stale_tmp,
)

__all__ = [
    # версия
    "__version__",
    # события
    "Event",
    "STANDARD_EVENTS",
    "TICK",
    "READY",
    "SHUTDOWN",
    "BUTTON",
    "VOICE",
    "NET_STATUS",
    "UPDATE_AVAILABLE",
    "CONFIG_CHANGED",
    "PLUGIN_MESSAGE",
    "NET_DISCONNECTED",
    "NET_CONNECTING",
    "NET_CONNECTED",
    "NET_STATES",
    "ACTION_PRESS",
    "ACTION_RELEASE",
    "ACTION_LONG_PRESS",
    "ACTION_DOUBLE_PRESS",
    "BUTTON_ACTIONS",
    "VOICE_IDLE",
    "VOICE_LISTENING",
    "VOICE_PROCESSING",
    "VOICE_SPEAKING",
    "VOICE_STATES",
    # логгер
    "Logger",
    "get_logger",
    "level_name",
    "level_value",
    "DEBUG",
    "INFO",
    "WARN",
    "ERROR",
    "DEFAULT_RING_SIZE",
    # конфиг
    "ConfigManager",
    "ConfigError",
    "PROTECTED_FILES",
    "RESERVED_FILES",
    "SETTINGS_FILE",
    "USER_CONFIG_FILE",
    "STATE_FILE",
    "PLUGINS_STATE_FILE",
    "is_protected",
    "is_reserved",
    "parse_settings_text",
    # контекст
    "FedyaContext",
    "create_context",
    # сеть
    "HttpClient",
    "NetworkError",
    # OTA
    "OtaError",
    "MANIFEST_FILE",
    "parse_version",
    "compare_versions",
    "load_manifest",
    "is_compatible",
    "is_zest_compatible",
    "check_update",
    "fetch_remote_manifest",
    "download_file",
    "stage_files",
    "apply_staged",
    "install_update",
    "cleanup_stale_tmp",
]
