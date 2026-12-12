"""Минимальная кастомная ОС на базе fedyalib.

Установка на колонку:

1. Скопируйте содержимое каталога ``fedyalib/`` репозитория в
   ``CIRCUITPY/lib/fedyalib/``.
2. Скопируйте зависимости из ``lib/README.md`` в ``CIRCUITPY/lib/``.
3. Скопируйте этот файл как ``CIRCUITPY/code.py``.
4. Скопируйте ``os.example.json`` в корень диска как ``os.json`` и
   отредактируйте поля под свою ОС.
5. (Опционально) создайте ``CIRCUITPY/settings.toml`` с
   ``api_base_url = "https://ваш-сервер.example"``.

Этот пример — каркас без конкретного железа: аудио, кнопки и LED
инициализируются слоем вашей ОС, а события в контекст отправляются через
``ctx.emit(...)``. Главный цикл, изоляция ошибок, конфиг и логирование —
на стороне fedyalib.
"""

import json

from fedyalib import (
    create_context,
    get_logger,
    TICK,
    READY,
    SHUTDOWN,
    BUTTON,
    VOICE,
    NET_STATUS,
    UPDATE_AVAILABLE,
    ACTION_PRESS,
    VOICE_LISTENING,
    NET_CONNECTED,
)

#: Каждые 60 тиков (при tick_period=0.5 это ~30 секунд) — heartbeat в лог.
HEARTBEAT_EVERY = 60


def load_os_manifest():
    """Читает os.json из корня диска; при отсутствии возвращает заглушку."""
    try:
        with open("os.json", "r") as handle:
            manifest = json.load(handle)
        if isinstance(manifest, dict) and manifest.get("version"):
            return manifest
    except (OSError, ValueError):
        pass
    return {
        "name": "MinimalOS",
        "os_id": "minimal-os",
        "version": "0.0.0",
        "description": "os.json не найден — режим заглушки",
    }


manifest = load_os_manifest()
ctx = create_context(
    os_id=manifest.get("os_id", "minimal-os"),
    os_version=str(manifest.get("version", "0.0.0")),
)
log = get_logger(manifest.get("os_id", "minimal-os"))


# ---------------------------------------------------------------------------
# Хуки жизненного цикла
# ---------------------------------------------------------------------------

@ctx.on(READY)
def on_ready(event):
    """Контекст готов: показываем, что настроено, и что не настроено."""
    log.info("ОС '{}' v{} запускается (fedyalib-контекст готов)",
             manifest.get("name"), ctx.os_version)
    if ctx.config.api_base_url is None:
        log.warning("api_base_url не задан — сетевые функции отключены "
                    "(добавьте строку в settings.toml)")
    if not ctx.config.is_claimed:
        log.info("устройство не привязано (нет device_token в user_config.json)")


# ---------------------------------------------------------------------------
# Хуки событий: каждый обработчик вызывается fedyalib внутри try/except,
# поэтому ошибка здесь не остановит колонку.
# ---------------------------------------------------------------------------

@ctx.on(TICK)
def on_tick(event):
    """Периодический тик главного цикла."""
    ticks = event.get("ticks", 0)
    if ticks % HEARTBEAT_EVERY == 0 and ticks > 0:
        log.info("heartbeat: тик #{} (heap-свободно: проверяйте gc)", ticks)


@ctx.on(BUTTON)
def on_button(event):
    """Реакция на кнопку. Сюда ваш аппаратный слой отправляет ctx.emit(BUTTON, ...)."""
    action = event.get("action")
    button = event.get("button", "?")
    if action == ACTION_PRESS:
        log.info("кнопка {} нажата", button)
        # Пример: одиночное нажатие — событие другим компонентам ОС.
        ctx.emit("plugin_message", {"plugin": "minimal-os", "type": "toggle"}, source="minimal-os")


@ctx.on(VOICE)
def on_voice(event):
    """Состояние речевого конвейера (данные приходят из слоя распознавания)."""
    state = event.get("state")
    if state == VOICE_LISTENING:
        log.info("режим прослушивания включён")
    text = event.get("text")
    if text:
        log.info("распознано: {}", text)


@ctx.on(NET_STATUS)
def on_net_status(event):
    """Смена состояния сети."""
    state = event.get("state")
    if state == NET_CONNECTED:
        log.info("сеть подключена")
        # Пример безопасного сетевого вызова (не блокирует логику ниже):
        # ctx.call(lambda: ctx.http.get_json("ping"))
    else:
        log.warning("сеть: {}", state)


@ctx.on(UPDATE_AVAILABLE)
def on_update_available(event):
    """ОС сообщила, что доступно обновление."""
    log.info("доступно обновление {} → {}",
             event.get("current"), event.get("latest"))


@ctx.on("my-os:custom")
def on_custom(event):
    """Пример пользовательского события: именуйте свои события
    с префиксом os_id, чтобы не конфликтовать со стандартными."""
    log.info("кастомное событие: {}", event.data)


# ---------------------------------------------------------------------------
# Главный цикл
# ---------------------------------------------------------------------------

def main():
    """Точка входа code.py."""
    try:
        # Здесь — инициализация вашего железа (аудио, кнопки, LED).
        # Аппаратный слой дальше отправляет события в контекст, например:
        #   ctx.emit(BUTTON, {"action": "press", "button": "top"})
        ctx.run(tick_period=0.5)
    except KeyboardInterrupt:
        log.info("остановка по KeyboardInterrupt")
    finally:
        ctx.shutdown()


if __name__ == "__main__":
    main()
