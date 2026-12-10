"""Экран «Настройки» (SPEC 14).

TgWsProxy config: порт, хост, verbose, guard, автозапуск;
кнопки управления службами и Telegram-ссылка (перенесены из «Статус»).
"""

from __future__ import annotations

from datetime import datetime

from gi.repository import Gdk, Gtk

from ... import api, guard, tgws, util
from ..i18n import _
from . import common

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class SettingsScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.box = common.screen_box(_("Настройки"))

        self.save_hint = common.label(
            _("Кнопка сохранения настроек - внизу страницы."),
            css_class="hint-italic",
        )
        common.pack(self.box, self.save_hint)

        self.grid = Gtk.Grid()
        self.grid.set_column_spacing(8)
        self.grid.set_row_spacing(6)

        self.port_entry = common.entry()
        self.host_entry = common.entry()
        self.log_max_entry = common.entry()
        self.mode_combo = Gtk.ComboBoxText()
        self.mode_combo.append(tgws.MODE_TRAY, _("Трей (нужен X11)"))
        self.mode_combo.append(tgws.MODE_CLI, _("CLI (без графики)"))
        self.font_size_combo = Gtk.ComboBoxText()
        self.font_size_combo.set_wrap_width(4)
        self.font_size_combo.append("0", _("Системный"))
        for size in range(9, 25):
            self.font_size_combo.append(str(size), str(size))
        self.font_size_combo.set_active_id("0")
        self.verbose_switch = common.switch(False)
        self.guard_switch = common.switch(False)
        self.tgws_watchdog_switch = common.switch(False)
        self.autostart_switch = common.switch(False)
        self.zapret2_switch = common.switch(False)

        def attach(row: int, widget: Gtk.Widget, label_text: str) -> None:
            self.grid.attach(Gtk.Label(label=label_text, halign=Gtk.Align.START), 0, row, 1, 1)
            self.grid.attach(widget, 1, row, 1, 1)

        attach(0, self.port_entry, _("Порт:"))
        attach(1, self.host_entry, _("Хост:"))
        attach(2, self.verbose_switch, _("Логирование verbose"))
        attach(3, self.log_max_entry, _("Размер лога, МБ:"))
        attach(4, self.mode_combo, _("Режим TgWsProxy:"))
        # Статус работающего режима — сразу под выбором режима.
        self.mode_status = common.label("", css_class="card-title")
        self.grid.attach(self.mode_status, 1, 5, 2, 1)

        # Guard: подсказка по кнопке «❓» прямо рядом с подписью.
        guard_label_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        guard_label_box.pack_start(
            Gtk.Label(label=_("Guard"), halign=Gtk.Align.START), False, False, 0
        )
        self.guard_info_button = Gtk.Button(label="❓")
        self.guard_info_button.set_tooltip_text(_("Что такое Guard?"))
        self.guard_info_popover = Gtk.Popover()
        self.guard_info_popover.set_relative_to(self.guard_info_button)
        info_label = common.label(self._guard_info_text(), wrap=True)
        info_label.set_max_width_chars(70)
        # Отступы внутри popup: текст не должен прилипать к краям окна.
        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        info_box.set_margin_start(12)
        info_box.set_margin_end(12)
        info_box.set_margin_top(12)
        info_box.set_margin_bottom(12)
        info_box.pack_start(info_label, False, False, 0)
        self.guard_info_popover.add(info_box)
        # GTK3 не показывает детей Popover автоматически — без show_all()
        # на контейнере окно открывается, но остаётся пустым. Не вызываем
        # show_all() на самом Popover: он станет виден ещё до нажатия «❓».
        info_box.show_all()
        self.guard_info_button.connect("clicked", self._show_guard_info)
        guard_label_box.pack_start(self.guard_info_button, False, False, 0)
        self.grid.attach(guard_label_box, 0, 6, 1, 1)
        self.grid.attach(self.guard_switch, 1, 6, 1, 1)

        attach(7, self.tgws_watchdog_switch, _("Watchdog Telegram-прокси"))
        self.tgws_watchdog_hint = common.label(
            _(
                "Если TgWsProxy завис или перестал отвечать, Guard проверяет "
                "его реальным MTProto-запросом (req_pq→resPQ) и после 2 неудач "
                "подряд перезапускает службу. Не чаще 3 раз за 30 минут. "
                "При выключенном прокси ничего не делает."
            ),
            wrap=True,
        )
        self.grid.attach(self.tgws_watchdog_hint, 1, 8, 2, 1)

        attach(9, self.autostart_switch, _("Автозапуск TgWsProxy"))
        attach(10, self.zapret2_switch, _("Автозапуск Zapret2"))

        # Профиль YouTube — отдельный переключатель ALT9/ALT11/GooglevideoWS. Меняем только
        # по кнопке: переключение перезапускает zapret2.
        self.youtube_combo = Gtk.ComboBoxText()
        for profile_id, text in (
            ("off", _("Выключен")),
            ("alt9", _("ALT9 — hostfakesplit (рекомендуется)")),
            ("alt11", _("ALT11 — fake + multisplit (резерв)")),
            ("googlevideows", _("GooglevideoWS — wssize + multidisorder")),
        ):
            self.youtube_combo.append(profile_id, text)
        self.youtube_status = common.label("", wrap=True)
        self.youtube_status.set_max_width_chars(1)
        self.youtube_status.set_hexpand(True)
        self.youtube_status.set_selectable(True)
        self.youtube_button = common.button(
            _("Применить YouTube"), lambda _: self.apply_youtube()
        )
        self.youtube_check_button = common.button(
            _("Проверить видео"), lambda _: self.check_youtube_video()
        )
        self.youtube_test_button = common.button(
            _("Сравнить ALT9 / ALT11 / GooglevideoWS"), lambda _: self.test_youtube_profiles()
        )
        yt_buttons = Gtk.FlowBox()
        yt_buttons.set_selection_mode(Gtk.SelectionMode.NONE)
        yt_buttons.set_max_children_per_line(10)
        yt_buttons.set_min_children_per_line(1)
        yt_buttons.set_column_spacing(6)
        yt_buttons.set_row_spacing(6)
        yt_buttons.set_halign(Gtk.Align.FILL)
        yt_buttons.set_hexpand(True)
        yt_buttons.add(self.youtube_button)
        yt_buttons.add(self.youtube_check_button)
        yt_buttons.add(self.youtube_test_button)
        attach(11, self.youtube_combo, _("Профиль YouTube:"))
        self.grid.attach(yt_buttons, 1, 12, 2, 1)
        self.grid.attach(self.youtube_status, 1, 13, 2, 1)
        self.youtube_hint = common.label(
            _(
                "Проверка идёт по текущему применённому профилю. "
                "Чтобы проверить выбранный в списке: нажмите «Применить YouTube», "
                "затем «Проверить видео». «Сравнить ALT9 / ALT11 / GooglevideoWS» "
                "временно применяет профили, проверяет реальное видео и возвращает "
                "исходный профиль или оставляет лучший."
            ),
            wrap=True,
        )
        self.grid.attach(self.youtube_hint, 1, 14, 2, 1)

        youtube_quic_label_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        youtube_quic_label_box.pack_start(
            Gtk.Label(label=_("QUIC-off для YouTube"), halign=Gtk.Align.START), False, False, 0
        )
        self.youtube_quic_info_button = Gtk.Button(label="❓")
        self.youtube_quic_info_button.set_tooltip_text(_("Что такое QUIC-off для YouTube?"))
        self.youtube_quic_info_popover = Gtk.Popover()
        self.youtube_quic_info_popover.set_relative_to(self.youtube_quic_info_button)
        youtube_quic_info_label = common.label("", wrap=True)
        youtube_quic_info_label.set_max_width_chars(70)
        youtube_quic_info_label.set_markup(self._youtube_quic_info_text())
        youtube_quic_info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        youtube_quic_info_box.set_margin_start(12)
        youtube_quic_info_box.set_margin_end(12)
        youtube_quic_info_box.set_margin_top(12)
        youtube_quic_info_box.set_margin_bottom(12)
        youtube_quic_info_box.pack_start(youtube_quic_info_label, False, False, 0)
        self.youtube_quic_info_popover.add(youtube_quic_info_box)
        youtube_quic_info_box.show_all()
        self.youtube_quic_info_button.connect("clicked", self._show_youtube_quic_info)
        youtube_quic_label_box.pack_start(self.youtube_quic_info_button, False, False, 0)
        self.youtube_quic_drop_switch = common.switch(False)
        self.grid.attach(youtube_quic_label_box, 0, 15, 1, 1)
        self.grid.attach(self.youtube_quic_drop_switch, 1, 15, 1, 1)

        # Показываем последствия выбора сразу, не дожидаясь «Сохранить».
        self.mode_combo.connect("changed", self._on_mode_changed)

        self.box.pack_start(self.grid, False, False, 0)

        # Кнопки управления службами (перенесены из «Статус»).
        # FlowBox переносит кнопки на новую строку, если окно узкое —
        # иначе ряд шире окна и правые кнопки уходят за край.
        self.services_box = Gtk.FlowBox()
        self.services_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.services_box.set_max_children_per_line(10)
        self.services_box.set_min_children_per_line(1)
        self.services_box.set_homogeneous(False)
        self.services_box.set_column_spacing(6)
        self.services_box.set_row_spacing(6)
        self.services_box.set_margin_top(8)
        self.services_box.set_halign(Gtk.Align.FILL)
        self.services_box.set_hexpand(True)

        def add_service(text: str, handler, target) -> None:
            target.add(common.button(text, handler))

        # сначала параграф Zapret2 + его кнопки
        common.pack(self.box, common.label(_("Запуск и остановка Zapret2"), css_class="section-title"))
        zapret_box = Gtk.FlowBox(); zapret_box.set_selection_mode(Gtk.SelectionMode.NONE); zapret_box.set_column_spacing(6); zapret_box.set_row_spacing(6)
        add_service(_("Перезапустить Zapret2"), lambda _: self._run_op(lambda: api.restart_zapret(self.app.cfg)), zapret_box)
        add_service(_("Остановить Zapret2"), lambda _: self._run_op(lambda: api.stop_zapret(self.app.cfg)), zapret_box)
        common.pack(self.box, zapret_box, True, True, 0) if False else self.box.pack_start(zapret_box, False, True, 0)

        # потом параграф TgWsProxy + его кнопки
        common.pack(self.box, common.label(_("Перезапустить TgWsProxy"), css_class="section-title"))
        tgws_box = Gtk.FlowBox(); tgws_box.set_selection_mode(Gtk.SelectionMode.NONE); tgws_box.set_column_spacing(6); tgws_box.set_row_spacing(6)
        add_service(_("Перезапустить TgWsProxy"), lambda _: self._run_op(lambda: api.restart_tgws(self.app.cfg)), tgws_box)
        add_service(_("Остановить TgWsProxy"), lambda _: self._run_op(lambda: api.stop_tgws(self.app.cfg)), tgws_box)
        add_service(_("Подключить Telegram"), lambda _: self.open_telegram(), tgws_box)
        self.box.pack_start(tgws_box, False, True, 0)

        clear_box = Gtk.FlowBox(); clear_box.set_selection_mode(Gtk.SelectionMode.NONE); clear_box.set_column_spacing(6); clear_box.set_row_spacing(6)
        add_service(_("Очистить логи"), lambda _: self.clear_logs(), clear_box)
        self.box.pack_start(clear_box, False, True, 0)

        self.tgws_services_box = tgws_box
        # `services_box` оставляем общим (тесты ссылаются); заполняем его теми же кнопками в правильном порядке, не показывая повторно
        self.services_box.set_visible(False)
        for btn in (("Перезапустить Zapret2", lambda _: self._run_op(lambda: api.restart_zapret(self.app.cfg))),
                    ("Остановить Zapret2", lambda _: self._run_op(lambda: api.stop_zapret(self.app.cfg))),
                    ("Перезапустить TgWsProxy", lambda _: self._run_op(lambda: api.restart_tgws(self.app.cfg))),
                    ("Остановить TgWsProxy", lambda _: self._run_op(lambda: api.stop_tgws(self.app.cfg))),
                    ("Подключить Telegram", lambda _: self.open_telegram()),
                    ("Очистить логи", lambda _: self.clear_logs())):
            self.services_box.add(common.button(_(btn[0]), btn[1]))

        # Telegram: ссылка (перенесена из «Статус»).
        self.link_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, margin_top=12)
        self.link_label = Gtk.Label(label=_("Скопировать ссылку прокси MTPROTO Telegram"), halign=Gtk.Align.START)
        self.link_box.pack_start(self.link_label, False, False, 0)
        self.link_entry = common.entry()
        self.link_entry.set_editable(False)
        self.link_entry.set_placeholder_text(_("tg://proxy?server=127.0.0.1&port=1080&secret=dd…"))
        common.pack_expand(self.link_box, self.link_entry)
        common.pack(self.link_box, common.button(_("Копировать"), lambda _: self.copy_link()))
        common.pack(self.box, self.link_box)

        self.font_size_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, margin_top=12)
        self.font_size_box.pack_start(
            Gtk.Label(label=_("Размер шрифта интерфейса:"), halign=Gtk.Align.START), False, False, 0
        )
        self.font_size_box.pack_start(self.font_size_combo, False, False, 0)
        self.box.pack_start(self.font_size_box, False, False, 0)

        self.save_button = common.button(_("Сохранить"), lambda _: self.save(), css_class="save-button")
        self.save_button.set_halign(Gtk.Align.CENTER)
        self.save_button.set_size_request(160, -1)
        self.save_button.set_margin_top(8)
        self.box.pack_start(self.save_button, False, False, 0)
        self.save_status = common.label("", wrap=True)
        self.save_status.set_halign(Gtk.Align.CENTER)
        self.save_status.set_justify(Gtk.Justification.CENTER)
        self.save_status.set_margin_top(4)
        self.box.pack_start(self.save_status, False, False, 0)

        self.load()
        self._refresh_link()

    def _run_op(self, fn) -> None:
        self.app.run_op(
            fn,
            on_done=self._op_done,
            on_error=self._op_error,
        )

    def _op_done(self, result) -> None:
        """Показать результат операции: успех, ошибка или строка-детали."""

        code, detail = 0, ""
        if isinstance(result, tuple):
            code = result[0] if result else 0
            if len(result) > 1:
                payload = result[1]
                detail = str(payload.get("error") or "") if isinstance(payload, dict) else str(payload or "")
        if code != 0:
            common.message(self.app, detail or _("Операция завершилась с ошибкой"))
        elif detail:
            common.toast(self.app, detail)
        self.load()
        self._refresh_link()

    def _op_error(self, exc: Exception) -> None:
        common.message(self.app, _("Ошибка: {detail}").format(detail=exc))
        self.load()
        self._refresh_link()

    def _load_youtube(self) -> None:
        """Прочитать профиль без root — файлы состояния доступны для чтения."""

        try:
            report = api.youtube_profile_status()
        except Exception as exc:  # noqa: BLE001 — GUI не должен падать из-за статуса
            self.youtube_status.set_text(_("Не удалось прочитать: {err}").format(err=exc))
            return
        profile = str(report.get("profile") or "off")
        if profile in {"alt9", "alt11", "googlevideows", "off"}:
            self.youtube_combo.set_active_id(profile)
        self._saved_youtube = profile
        self.youtube_quic_drop_switch.set_active(bool(report.get("quic_drop")))
        self._saved_youtube_quic_drop = bool(report.get("quic_drop"))
        found = str(report.get("config_profile") or "off")
        if report.get("needs_restore"):
            text = _("Требуется восстановление: в конфиге {profile}").format(profile=found)
        elif found == "off":
            text = _("Правило не задано")
        elif report.get("active"):
            text = _("Активен: {profile}").format(profile=found)
        else:
            text = _("Задан: {profile}, zapret2 не active").format(profile=found)
        if report.get("quic_drop_needs_restore"):
            text += _("; QUIC-off требует восстановления")
        elif report.get("quic_drop"):
            text += _("; QUIC-off включён")
        self.youtube_status.set_text(text)

    def apply_youtube(self) -> None:
        profile = self.youtube_combo.get_active_id() or "off"
        quic_drop = self.youtube_quic_drop_switch.get_active()

        def job():
            result = api.set_youtube_profile(profile)
            code, payload = result if isinstance(result, tuple) else (0, {})
            if code != 0 or (isinstance(payload, dict) and payload.get("ok") is False):
                return result
            if str(profile) == "off":
                return result
            return api.set_youtube_quic_drop(quic_drop)

        def done(result) -> None:
            code, payload = result if isinstance(result, tuple) else (0, {})
            if code != 0 or (isinstance(payload, dict) and payload.get("ok") is False):
                detail = payload.get("error") if isinstance(payload, dict) else str(payload)
                common.message(self.app, detail or _("Не удалось применить профиль YouTube"))
            else:
                label = {"alt9": "ALT9", "alt11": "ALT11", "googlevideows": "GooglevideoWS", "off": _("выключен")}.get(profile, profile)
                extra = _("; QUIC-off включён") if quic_drop and str(profile) != "off" else ""
                common.toast(self.app, _("Профиль YouTube: {profile}{extra}").format(profile=label, extra=extra))
            self._load_youtube()

        self.app.run_op(job, on_done=done, on_error=self._op_error)

    def check_youtube_video(self) -> None:
        self.youtube_check_button.set_sensitive(False)
        self.youtube_check_button.set_label(_("⏳ Проверяю…"))

        def job():
            return api.check_youtube_video()

        def done(probe) -> None:
            self.youtube_check_button.set_sensitive(True)
            self.youtube_check_button.set_label(_("Проверить видео"))
            if not isinstance(probe, dict):
                common.message(self.app, _("Неожиданный ответ проверки видео"))
                return
            detail = str(probe.get("detail") or "")
            checked_at = str(probe.get("checked_at") or "")
            if checked_at:
                detail = f"[{checked_at}] {detail}".strip()
            if probe.get("ok"):
                common.toast(self.app, _("Видео: OK"))
                self.youtube_status.set_text(detail)
            else:
                common.message(self.app, detail or _("Видео не загрузилось"))

        def failed(exc: Exception) -> None:
            self.youtube_check_button.set_sensitive(True)
            self.youtube_check_button.set_label(_("Проверить видео"))
            common.message(self.app, _("Ошибка проверки видео: {err}").format(err=exc))

        from ..worker import run_in_thread

        run_in_thread(job, on_done=done, on_error=failed)

    def test_youtube_profiles(self) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self.app.window,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=_("Сравнить ALT9, ALT11 и GooglevideoWS по реальному видео?"),
        )
        dialog.format_secondary_text(
            _(
                "LinFix временно применит ALT9, перезапустит zapret2, проверит "
                "реальный видеопоток, повторит для ALT11 и GooglevideoWS, затем "
                "вернёт исходный профиль. Это займёт около полторы минуты. Сохранить "
                "лучший профиль после сравнения?"
            )
        )
        dialog.add_button(_("Сравнить и оставить лучший"), Gtk.ResponseType.YES)
        dialog.set_default_response(Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.CANCEL:
            return
        apply_best = response == Gtk.ResponseType.YES

        self.youtube_test_button.set_sensitive(False)
        self.youtube_test_button.set_label(_("⏳ Сравниваю…"))

        def job():
            return api.test_youtube_profiles(apply_best=apply_best)

        def done(result) -> None:
            self.youtube_test_button.set_sensitive(True)
            self.youtube_test_button.set_label(_("Сравнить ALT9 / ALT11 / GooglevideoWS"))
            code, payload = result if isinstance(result, tuple) else (1, {})
            if not isinstance(payload, dict):
                common.message(self.app, _("Неожиданный ответ сравнения профилей"))
                return
            lines = []
            checked_at = ""
            for item in list(payload.get("results") or []):
                probe = dict(item.get("probe") or {})
                if not checked_at and probe.get("checked_at"):
                    checked_at = str(probe.get("checked_at"))
                mark = "OK" if item.get("ok") else "FAIL"
                speed = probe.get("speed_kbps")
                speed_text = f", {float(speed):.0f} кбит/с" if speed else ""
                first = probe.get("first_byte_ms")
                first_text = f", первый байт {first} мс" if first is not None else ""
                lines.append(
                    f"{item.get('profile')}: {mark}{first_text}{speed_text}\n{item.get('detail') or ''}"
                )
            if checked_at:
                lines.insert(0, _("Время проверки: {when}").format(when=checked_at))
                lines.insert(1, "")
            best = payload.get("best_profile")
            lines.append("")
            lines.append(_("Лучший профиль: {profile}").format(profile=best or _("нет рабочего")))
            lines.append(
                _("Итоговый профиль: {profile}").format(profile=payload.get("final_profile") or "—")
            )
            if payload.get("error"):
                lines.append(_("Ошибка: {err}").format(err=payload["error"]))
            text = "\n".join(lines).strip()
            if code == 0 and best:
                common.message(self.app, text)
            else:
                common.message(self.app, text or _("Сравнение не удалось"))
            self._load_youtube()

        def failed(exc: Exception) -> None:
            self.youtube_test_button.set_sensitive(True)
            self.youtube_test_button.set_label(_("Сравнить ALT9 / ALT11 / GooglevideoWS"))
            common.message(self.app, _("Ошибка сравнения профилей: {err}").format(err=exc))
            self._load_youtube()

        from ..worker import run_in_thread

        run_in_thread(job, on_done=done, on_error=failed)

    def on_shown(self) -> None:
        """При входе на вкладку подтянуть актуальный конфиг (мог измениться из CLI)."""
        self.load()
        self._refresh_link()

    def _refresh_link(self) -> None:
        self.link_entry.set_text(api.connect_telegram(self.app.cfg) or "")

    def copy_link(self) -> None:
        link = api.connect_telegram(self.app.cfg)
        if not link:
            common.message(self.app, _("Конфиг TgWsProxy не найден"))
            return
        clipboard = Gtk.Clipboard.get_for_display(Gdk.Display.get_default(), Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(link, len(link.encode("utf-8")))
        common.toast(self.app, _("Ссылка скопирована"))

    def clear_logs(self) -> None:
        """Удалить proxy.log и его ротированные бэкапы (TgWsProxy)."""

        removed: list[str] = []
        candidates = list(tgws.log_candidates())
        path = tgws.find_log_path()
        if path is not None:
            candidates.append(path)
        for base in candidates:
            for target in sorted({base, base.with_suffix(base.suffix + ".1")}):
                try:
                    if target.exists():
                        target.unlink()
                        removed.append(target.name)
                except OSError as exc:
                    common.message(self.app, _("Не удалось удалить {name}: {err}").format(name=target.name, err=exc))
                    return
        scope = _("TgWsProxy proxy.log + rotated .1 (НЕ zapret2/systemd/journal)")
        if removed:
            msg = _("Очистить логи: удалено {names}.\nОчищены только {scope}.").format(names=", ".join(removed), scope=scope)
            common.toast(self.app, _("Удалено: {names}").format(names=", ".join(removed)))
            common.message(self.app, msg)
        else:
            common.toast(self.app, _("Логи уже пусты"))
            common.message(self.app, _("Очистить логи: удалять нечего.\nОчищаются только {scope}.").format(scope=scope))

    def open_telegram(self) -> None:
        link = api.connect_telegram(self.app.cfg)
        if not link:
            common.message(self.app, _("Конфиг TgWsProxy не найден"))
            return
        try:
            Gtk.show_uri(Gdk.Screen.get_default(), link, Gdk.CURRENT_TIME)
            common.toast(self.app, _("Открыта ссылка для настройки Telegram"))
        except Exception:
            self.copy_link()

    def load(self) -> None:
        path = tgws.find_config_path()
        data = tgws.load_json_config(path) if path is not None else {}
        self.port_entry.set_text(str(data.get("port", 1080)))
        self.host_entry.set_text(str(data.get("host", "127.0.0.1")))
        self.verbose_switch.set_active(bool(data.get("verbose", False)))
        self.log_max_entry.set_text(str(data.get("log_max_mb", 5)))
        font_size = str(getattr(self.app.cfg.general, "ui_font_size", 0) or 0)
        if not self.font_size_combo.set_active_id(font_size):
            self.font_size_combo.set_active_id("0")
        mode = tgws.detect_mode(path)
        self.mode_combo.set_active_id(str(mode))
        self._saved_mode = str(mode)
        # Конфиг может говорить одно, а работать — другое (старый процесс).
        self._update_mode_status()

    @staticmethod
    def _guard_info_text() -> str:
        return "\n\n".join(
            (
                _(
                    "Guard — предохранитель для TgWsProxy/Telegram, "
                    "не для YouTube и не для zapret."
                ),
                _(
                    "Раз в минуту читает новые строки proxy.log и считает "
                    "«CF proxy failed» (порог 20 за 60 с). Если порог превышен, "
                    "проверяет TLS к CF-доменам и останавливает прокси только "
                    "при ошибках И провале TLS. Иначе — только предупреждение."
                ),
                _(
                    "Ловит сломанный H2: 5 зависаний плюс провал живого "
                    "запроса выключают H2 и перезапускают прокси на WS-CF — "
                    "Telegram остаётся включённым. Ещё следит за висячими "
                    "IPv6-заглушками без VPN."
                ),
                _(
                    "Зачем: при падении CF-пути клиент переподключается в цикле "
                    "и забивает канал; Guard останавливает прокси, чтобы сеть "
                    "не тормозила. Если выключить, автоматической защиты нет."
                ),
                _("CLI: linfix guard status|check|on|off. Подробности: docs/GUARD.md"),
            )
        )

    def _show_guard_info(self, _button: Gtk.Button) -> None:
        self.guard_info_popover.popup()

    @staticmethod
    def _youtube_quic_info_text() -> str:
        return "\n\n".join(
            (
                "<b>" + _("Аварийный режим:") + "</b> "
                + _(
                    "блокирует QUIC/HTTP3 только для доменов "
                    "YouTube/googlevideo, чтобы клиент перешёл на обычный TCP/HTTPS."
                ),
                "<b>" + _("Когда использовать:") + "</b> "
                + _(
                    "если видео или лента YouTube зависают, а "
                    "TCP-обход zapret уже включён. Помогает только когда проблема "
                    "связана с QUIC/HTTP3."
                ),
                '<span foreground="red"><b>' + _("Риски:") + "</b></span> "
                + _(
                    "YouTube теряет преимущества QUIC (быстрее восстановление, "
                    "меньше задержек на части сетей). "
                )
                + '<span foreground="red">'
                + _(
                    "Не включайте глобально для всех "
                    "сайтов и не используйте как постоянную настройку без нужды."
                )
                + "</span>",
                _(
                    "После изменения LinFix перезапускает zapret2. Эффект зависит от "
                    "клиента/браузера: он должен уметь fallback на TCP."
                ),
            )
        )

    def _show_youtube_quic_info(self, _button: Gtk.Button) -> None:
        self.youtube_quic_info_popover.popup()

    @staticmethod
    def _mode_name(mode: str) -> str:
        return _("трей") if mode == tgws.MODE_TRAY else _("CLI")

    def _refresh_mode_status(self) -> None:
        """Перерисовать статус по текущему выбору и последнему опросу службы."""

        selected = self.mode_combo.get_active_id() or tgws.MODE_TRAY
        running = getattr(self, "_running_mode", None)
        if running is None:
            self.mode_status.set_text(_("Служба не запущена"))
        elif running == selected:
            self.mode_status.set_text(
                _("Работает: {mode}").format(mode=self._mode_name(running))
            )
        elif selected != getattr(self, "_saved_mode", selected):
            self.mode_status.set_text(
                _(
                    "Выбран {selected} (не сохранено), работает {running} — "
                    "нажмите «Сохранить»"
                ).format(
                    selected=self._mode_name(selected),
                    running=self._mode_name(running),
                )
            )
        else:
            self.mode_status.set_text(
                _("Выбран {saved}, но работает {running} — нужен перезапуск").format(
                    saved=self._mode_name(selected),
                    running=self._mode_name(running),
                )
            )

    def _on_mode_changed(self, _combo: Gtk.ComboBoxText | None = None) -> None:
        if hasattr(self, "_running_mode"):
            self._refresh_mode_status()

    def _refresh_running_mode(self) -> None:
        self._running_mode = tgws.running_mode()
        self._refresh_mode_status()

    def _update_mode_status(self) -> None:
        self._refresh_running_mode()
        self.guard_switch.set_active(bool(self.app.cfg.guard.enabled))
        self.tgws_watchdog_switch.set_active(bool(getattr(self.app.cfg.guard, "tgws_watchdog", False)))
        timer = util.run(["systemctl", "--user", "is-enabled", guard.timer_unit()], check=False, timeout=10)
        self._guard_timer_state = (timer.stdout or "").strip() or "disabled"
        completed = util.run(["systemctl", "--user", "is-enabled", tgws.UNIT_NAME], check=False, timeout=10)
        self.autostart_switch.set_active((completed.stdout or "").strip() == "enabled")
        completed_zapret2 = util.run(["systemctl", "is-enabled", "zapret2"], check=False, timeout=10)
        self.zapret2_switch.set_active((completed_zapret2.stdout or "").strip() == "enabled")
        self._load_youtube()

    def save(self) -> None:
        changes: dict[str, object] = {}
        try:
            changes["port"] = int(self.port_entry.get_text() or "1080")
        except ValueError:
            common.message(self.app, _("Некорректный порт"))
            return
        host = self.host_entry.get_text() or "127.0.0.1"
        if host not in LOOPBACK:
            common.message(self.app, _("В MVP разрешён только loopback: 127.0.0.1, localhost, ::1"))
            return
        changes["host"] = host
        changes["verbose"] = self.verbose_switch.get_active()
        try:
            changes["log_max_mb"] = float(self.log_max_entry.get_text() or "5")
        except ValueError:
            common.message(self.app, _("Некорректный размер лога"))
            return

        try:
            ui_font_size = int(self.font_size_combo.get_active_id() or "0")
        except ValueError:
            ui_font_size = 0
        if ui_font_size != 0 and (ui_font_size < 9 or ui_font_size > 24):
            common.message(self.app, _("Некорректный размер шрифта"))
            return

        code, payload = api.set_tgws_config(changes)
        if payload.get("ok") is False:
            common.message(self.app, str(payload.get("error", _("Ошибка"))))
            return

        mode = self.mode_combo.get_active_id()
        previous_mode = self._saved_mode
        if mode in tgws.MODES and mode != previous_mode:
            code, mode_payload = api.set_tgws_mode(self.app.cfg, str(mode))
            if mode_payload.get("ok") is False:
                common.message(self.app, str(mode_payload.get("error", _("Ошибка"))))
                return
            self._saved_mode = str(mode)
            self._refresh_running_mode()
            if not mode_payload.get("restarted"):
                common.toast(
                    self.app,
                    _("Режим сохранён, но служба не перезапустилась — нажмите «Перезапустить TgWsProxy»"),
                )

        api.toggle_guard(self.app.cfg, self.guard_switch.get_active())
        watchdog_enabled = self.tgws_watchdog_switch.get_active()
        code, payload = api.set_tgws_watchdog(watchdog_enabled)
        if code != api.EXIT_OK or not payload.get("ok", True):
            common.message(self.app, str(payload.get("error", _("Ошибка переключения watchdog"))))
        current_font = int(getattr(self.app.cfg.general, "ui_font_size", 0) or 0)
        if ui_font_size != current_font:
            code, payload = api.set_ui_font_size(ui_font_size)
            if code != api.EXIT_OK or not payload.get("ok", True):
                common.message(self.app, str(payload.get("error", _("Ошибка сохранения размера шрифта"))))
            else:
                from ..window import apply_ui_font_size
                from ...config import load_config
                apply_ui_font_size(ui_font_size)
                try:
                    self.app.cfg = load_config()
                except Exception:
                    pass
        api.enable_autostart(self.app.cfg, start=False)

        completed = util.run(["systemctl", "is-enabled", "zapret2"], check=False, timeout=10)
        zapret2_enabled = (completed.stdout or "").strip() == "enabled"
        if self.zapret2_switch.get_active() and not zapret2_enabled:
            code, payload = api.set_zapret2_autostart(True)
            if not payload.get("ok"):
                common.message(self.app, str(payload.get("error", _("Ошибка"))))
        elif not self.zapret2_switch.get_active() and zapret2_enabled:
            code, payload = api.set_zapret2_autostart(False)
            if not payload.get("ok"):
                common.message(self.app, str(payload.get("error", _("Ошибка"))))

        # Автозапуск включён — поднимаем службы через systemd.
        problems: list[str] = []
        if self.autostart_switch.get_active():
            code, message = api.start_tgws(self.app.cfg)
            if code != api.EXIT_OK:
                problems.append(message)
        if self.zapret2_switch.get_active():
            code, message = api.start_zapret(self.app.cfg)
            if code != api.EXIT_OK:
                problems.append(message)

        if problems:
            # Не «Настройки сохранены»: служба могла не подняться (например,
            # сейчас идёт подбор стратегии и zapret трогать нельзя).
            common.message(self.app, "\n\n".join(problems))
        else:
            saved_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
            self.save_status.set_text(_("Настройки сохранены: {when}").format(when=saved_at))
            common.toast(self.app, _("Настройки сохранены"))

        # Служба могла перезапуститься (в том числе из-за смены режима) —
        # переспрашиваем реальный режим, иначе надпись останется старой.
        self._refresh_running_mode()
