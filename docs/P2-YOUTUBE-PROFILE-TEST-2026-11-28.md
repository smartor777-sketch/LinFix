# P2: сравнение ALT9/ALT11 по реальному видео (в работе)

- **Дата:** 2026-11-28
- **База:** LinFix `0.6.29` (установлен), рабочее дерево bumped to `0.6.30`
- **Цель:** P2 из `docs/NETFIX-MOBILE-1.0.7-2026-11-28.md` — временно применить ALT9/ALT11, проверить реальный видеопоток, вернуть исходный профиль; опционально оставить лучший.
- **Статус:** код добавлен, `compileall` OK, targeted tests OK, полный `unittest discover` **536 OK**. Ручной smoke/релиз не делались.

## Что сделано

### Версия
- `pyproject.toml`, `src/linfix/__init__.py`, `README.md`: `0.6.29` → `0.6.30`.

### Helper (root)
- `src/linfix/helper.py`: новое действие `youtube.test`.
- Аргументы: `--profiles alt9,alt11`, `--timeout`, `--apply-best`.
- Логика:
  - запоминает `original = youtube.current_profile()`;
  - для каждого профиля: `youtube.set_profile(profile, restart=True)`; при ошибке применения записывает `apply_error`; иначе `videocheck.probe_report(timeout)`;
  - выбирает лучший по `(ok, speed_kbps, -first_byte_ms)`;
  - в `finally` возвращает `original`, либо `best` при `apply_best`;
  - возвращает `original_profile`, `final_profile`, `best_profile`, `results`, `error`.

### API
- `src/linfix/api.py`: `test_youtube_profiles(timeout, apply_best)` → `util.run_helper("youtube.test", ...)`.

### CLI
- `src/linfix/cli.py`: `linfix youtube test [--json] [--timeout N] [--apply-best]`.
- Печатает таблицу по профилям, лучший, итоговый профиль; exit FAIL если нет рабочего профиля.

### GUI
- `src/linfix/gtk/screens/settings.py`:
  - кнопка `Сравнить ALT9/ALT11`;
  - диалог с предупреждением, что zapret2 будет перезапускаться и профиль вернётся;
  - кнопка диалога `Сравнить и оставить лучший` (`apply_best=True`);
  - выполнение через `run_in_thread`, блокировка кнопки, итоговое сообщение, `_load_youtube()`.

### Docs
- `README.md`: добавлены `youtube test` / `--apply-best` и упоминание сравнения видео в Настройках.

## Тесты

- `PYTHONPATH=src python3 -m compileall src tests` — OK.
- `PYTHONPATH=src python3 -m unittest tests.test_videocheck tests.test_youtube -v` — **18 OK**.
- `PYTHONPATH=src python3 -m linfix.cli youtube test --help`/argparse smoke — OK.
- Полный `python3 -m unittest discover -s tests -p 'test*.py'` — **536 OK** (42.96s, затем после правки layout 35.15s).
- GTK layout test падал из-за ширины новой кнопки; кнопки YouTube переведены в `Gtk.FlowBox`, layout tests теперь OK.

## Риски/проверить

- `youtube.test` перезапускает zapret2 несколько раз; нужен root/helper, занимает время.
- Откат должен срабатывать даже при ошибке проверки; есть `finally`, но нужен ручной smoke на реальной системе.
- GUI использует `Gtk.MessageDialog.run()` в main thread до запуска worker — нормально.
- Надо прогнать ручной `linfix youtube test --json` с осторожностью (перезапускает zapret2).

## Следующие шаги

1. Дождаться полного discover.
2. Добавить тесты на `youtube.test` helper/API/CLI (mock youtube.set_profile/videocheck.probe_report).
3. Ручной smoke `linfix youtube test --json` (пользователь должен подтвердить, т.к. перезапускает zapret2).
4. Обновить `docs/DECISIONS.md`.
5. Собрать/установить `.deb 0.6.30`, коммит, пуш private+public, теги/релизы с deb. MD файлы анализа — только private по договорённости.
