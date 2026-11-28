# P1: реальная проверка видеопотока YouTube (в работе)

- **Дата:** 2026-11-28
- **База:** LinFix `0.6.28`, ветка `main...private/main`
- **Цель:** реализовать P1 из `docs/NETFIX-MOBILE-1.0.7-2026-11-28.md` — честная проверка, реально ли идёт YouTube-видео, а не только сайт.
- **Статус:** код и тесты P1 добавлены; полный `unittest discover` пройден (`536 OK`). Релиз/коммит/пуш ещё не сделаны.

## Что сделано

### 1. Версия

- `pyproject.toml`: `0.6.28` → `0.6.29`
- `src/linfix/__init__.py`: `__version__ = "0.6.29"`
- `README.md`: пример установки `.deb` обновлён на `0.6.29`

### 2. Новый модуль проверки видео

- Добавлен `src/linfix/videocheck.py`.
- Проверка:
  1. POST в YouTube player API (`youtubei/v1/player`) с iOS-клиентом.
  2. Fallback player endpoint: `youtubei.googleapis.com`.
  3. Выбор видеодорожки: `mimeType` начинается с `video/`, `contentLength >= chunk`, минимальный `bitrate`.
  4. Скачивание первых `131072` байт (128 КБ) через `Range: bytes=0-131071`.
  5. Замер первого байта, общего времени, скорости.
  6. При ошибке основного узла — попытка запасного узла из `mn`/`fvip` URL.
- Результат: `VideoProbe`/dict с `ok`, `status`, `detail`, `player_url`, `stream_host`, `http_status`, `bytes_received`, `first_byte_ms`, `total_ms`, `speed_kbps`, `used_fallback`, `fallback_host`.
- Статусы: `ok`, `ok_fallback`, `player_error`, `playability`, `no_stream`, `stream_error`.
- Ошибки player API/плейабилити трактуются как мягкая недоступность проверки, не как доказательство поломки видео.

### 3. API / CLI / Doctor / GUI

- `src/linfix/api.py`: `check_youtube_video()` → `videocheck.probe_report()`.
- `src/linfix/cli.py`:
  - добавлена команда `linfix youtube check [--json] [--timeout ...]`;
  - выводит `OK/FAIL`, деталь, host/первый байт/скорость;
  - exit code: `EXIT_OK` / `EXIT_CHECK_FAILED`.
- `src/linfix/doctor.py`:
  - добавлена проверка `YouTube: видеопоток` (`_youtube_video_check`);
  - запускается при `tls`-проверках (`linfix doctor` по умолчанию);
  - `PASS` при успехе, `FAIL` при ошибке потока, `WARN` при ошибке player API/плейабилити/исключении.
- `src/linfix/gtk/screens/settings.py`:
  - кнопка «Проверить видео» рядом с «Применить YouTube»;
  - фоновой запуск через `run_in_thread`;
  - успех: toast + текст в `youtube_status`; ошибка: message dialog.

### 4. Тесты

- Добавлен `tests/test_videocheck.py`:
  - выбор низкобитрейтной видео-дорожки;
  - построение fallback URL из `mn/fvip`;
  - успешная проверка;
  - fallback при ошибке основного узла;
  - ошибка player API.
- Локально прогнаны:
  - `PYTHONPATH=src python3 -m unittest tests.test_videocheck tests.test_youtube tests.test_doctor tests.test_api -v` — **67 tests, OK**.
  - `PYTHONPATH=src python3 -m compileall src tests` — OK.
- Полный прогон:
  - `PYTHONPATH=src python3 -m unittest discover -s tests -p 'test*.py'`
  - **Ran 536 tests in 36.225s — OK**.

## Изменённые/новые файлы

- `README.md`
- `pyproject.toml`
- `src/linfix/__init__.py`
- `src/linfix/api.py`
- `src/linfix/cli.py`
- `src/linfix/doctor.py`
- `src/linfix/gtk/screens/settings.py`
- `src/linfix/videocheck.py` (new)
- `tests/test_videocheck.py` (new)
- `docs/NETFIX-MOBILE-1.0.7-2026-11-28.md` (untracked, анализ)
- `docs/P1-YOUTUBE-VIDEO-CHECK-2026-11-28.md` (этот файл)

## Не сделано / следующие шаги

1. Дождаться полного `unittest discover` и зафиксировать результат.
2. Проверить `linfix youtube check` вручную в текущей системе (без root, сеть нужна).
3. При необходимости поправить GUI/тексты после ручной проверки.
4. Обновить `docs/DECISIONS.md` (новое решение про реальную проверку видео).
5. Собрать/установить `.deb` `0.6.29`, прогнать smoke.
6. Коммит, пуш в `origin` и `private`, тег `v0.6.29`, релизы GitHub (с учётом правил публикации).

## Риски/заметки

- YouTube player API нестабилен: может менять client requirements, требовать PoToken, возвращать playability != OK. Сейчас это WARN/мягкая ошибка проверки.
- Проверка идёт в сеть; в тестах всё мокается.
- Fallback URL строится из `mn`/`fvip` по наблюдаемой схеме NetFix; если формата нет, возвращается только ошибка основного узла.
- Лицензия NetFix Mobile GPL-3.0: код не копировался, использована только идея/поведение.
