# Зависимости для CircuitPython 10.x

Ядро fedyalib не требует внешних библиотек. Для HTTP, claim и сетевого OTA
скачайте **10.x mpy bundle** из [Adafruit CircuitPython Bundle](https://github.com/adafruit/Adafruit_CircuitPython_Bundle/releases) и скопируйте из его `lib/` в `CIRCUITPY/lib/`:

* `adafruit_requests.mpy` — HTTP;
* `adafruit_connection_manager.mpy` — зависимость актуального `adafruit_requests`.

Используйте оба файла из одного бандла для 10.x; `.mpy` из другого
мажорного бандла может не загрузиться. Вместо `.mpy` можно использовать
соответствующие исходные `.py` из исходного бандла; не кладите обе версии
одного модуля одновременно. Дополнительные зависимости иных версий библиотек
сверяйте с их документацией. Модули `wifi`, `socketpool`, `ssl`, `json`, `os`,
`sys`, `gc`, `time` предоставляются прошивкой подходящей платы ESP32-S3.

```text
CIRCUITPY/
├── code.py
├── os.json
├── settings.toml              # пользователь
├── user_config.json           # пользователь/claim
├── plugins_state.json         # плагины
└── lib/
    ├── adafruit_requests.mpy
    ├── adafruit_connection_manager.mpy
    └── fedyalib/
        ├── __init__.py
        ├── config.py
        ├── context.py
        ├── events.py
        ├── logger.py
        ├── net.py
        └── ota.py
```

Скопируйте файлы на смонтированный `CIRCUITPY` обычным файловым менеджером;
файлов зависимостей в данном репозитории нет. Для HTTPS нужен рабочий SSL
контекст и подключённая Wi-Fi сеть. Импорт fedyalib не проверяет сетевые
зависимости: они загружаются при первом запросе. Другие библиотеки (LED,
сенсоры, MQTT) и их зависимости добавляет сама ОС.
