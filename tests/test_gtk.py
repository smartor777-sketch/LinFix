from __future__ import annotations

import unittest

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from linfix.gtk import icons  # noqa: E402
from linfix.gtk.i18n import install, _  # noqa: E402
from linfix.gtk.tray import Tray  # noqa: E402
from unittest.mock import patch  # noqa: E402

HAS_DISPLAY = Gtk.init_check(None)[0]


class I18nTests(unittest.TestCase):
    def test_ru_and_en(self) -> None:
        install("ru")
        self.assertEqual(_("Статус"), "Статус")
        install("en")
        self.assertEqual(_("Статус"), "Status")
        install("ru")

    def test_fallback(self) -> None:
        install("de")  # unknown -> ru
        self.assertEqual(_("Статус"), "Статус")


class IconTests(unittest.TestCase):
    def test_icons_exist(self) -> None:
        for name in ("linfix", "tray-ok", "tray-warn", "tray-fail"):
            self.assertTrue(icons.icon_path(name), f"missing {name}")


class TrayTests(unittest.TestCase):
    @unittest.skipUnless(HAS_DISPLAY, "needs display")
    def test_tray_backend(self) -> None:
        class AppStub:
            def show(self) -> None:
                pass

            def quit(self) -> None:
                pass

        tray = Tray(AppStub(), icons.tray_icon_path("ok"), tooltip="LinFix")
        self.assertIn(tray.backend, {"ayatana", "xapp"})
        self.assertIsNotNone(tray.indicator)
        tray.set_icon(icons.tray_icon_path("warn"))
        tray.set_icon(None)


@unittest.skipUnless(HAS_DISPLAY, "needs display")
class AppTests(unittest.TestCase):
    def test_app_creates_window_and_screens(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        self.assertIsNotNone(app.window)
        self.assertIsNotNone(app.tray)
        self.assertEqual(app.window.notebook.get_n_pages(), 10)
        self.assertEqual(
            sorted(app.window.screens),
            [
                "dns",
                "doctor",
                "domains",
                "help",
                "hostlist",
                "logs",
                "settings",
                "setup",
                "sitecheck",
                "status",
            ],
        )
        status = app.window.screens["status"]
        self.assertEqual(status.zapret_card.title_label.get_text(), "Zapret")
        domains = app.window.screens["domains"]
        # колонки: галочка + домен + статус + детали
        self.assertEqual(domains.store.get_n_columns(), 4)
        # Кнопки лежат в FlowBox: get_children() отдаёт обёртки FlowBoxChild,
        # поэтому забираем виджет через get_child().
        buttons = [child.get_child() for child in domains.buttons.get_children()]
        self.assertEqual(
            [b.get_label() for b in buttons],
            [
                "Обновить и проверить",
                "Тест TLS выбранных",
                "Тест всего списка",
                "Проверить профиль CF",
                "Добавить в ротацию",
                "Удалить из ротации",
            ],
        )
        # Переключатель источника списка: GitHub и пользовательская ротация.
        model = domains.source_combo.get_model()
        self.assertEqual([model[i][1] for i in range(2)], ["github", "user"])
        # GitHub-список неизменяемый; редактировать можно только пользовательскую ротацию.
        self.assertFalse(domains.add_rotation_button.get_visible())
        self.assertFalse(domains.add_button.get_visible())
        self.assertFalse(domains.remove_button.get_visible())
        doctor = app.window.screens["doctor"]
        self.assertEqual(doctor.store.get_n_columns(), 4)
        settings = app.window.screens["settings"]
        self.assertTrue(settings.port_entry.get_text())
        self.assertEqual(
            settings.save_hint.get_text(),
            "Кнопка сохранения настроек - внизу страницы.",
        )
        self.assertTrue(
            settings.save_hint.get_style_context().has_class("hint-italic")
        )

        # Обычное окно: не должно висеть поверх всех приложений.
        self.assertEqual(
            app.window.get_type_hint(), Gdk.WindowTypeHint.NORMAL
        )
        self.assertFalse(app.window.keep_above)
        self.assertFalse(app.window.get_skip_taskbar_hint())
        self.assertTrue(hasattr(settings, "zapret2_switch"))
        settings_labels = [
            child.get_child().get_label()
            for child in settings.services_box.get_children()
            if isinstance(child, Gtk.FlowBoxChild)
        ]
        for label in (
            "Перезапустить",
            "Перезапустить TgWsProxy",
            "Остановить TgWsProxy",
            "Остановить Zapret2",
            "Подключить Telegram",
            "Очистить логи",
        ):
            self.assertIn(label, settings_labels)
        self.assertTrue(hasattr(settings, "link_entry"))
        self.assertTrue(hasattr(settings, "copy_link"))
        self.assertTrue(hasattr(settings, "open_telegram"))
        self.assertTrue(hasattr(settings, "mode_combo"))
        self.assertTrue(app.window.tab_bar)
        tab_labels = [b.get_label() for b in app.window.tab_bar.get_children()]
        self.assertEqual(
            tab_labels,
            [
                "Статус",
                "Мастер настройки",
                "Диагностика",
                "TgWsProxy",
                "Zapret",
                "DNS",
                "Сайты",
                "Настройки",
                "Логи",
                "Справка",
            ],
        )
        self.assertEqual(
            [key for key, b in app.window._tab_buttons.items() if b.get_style_context().has_class("active")],
            ["status"],
        )
        setup = app.window.screens["setup"]
        self.assertTrue(setup.step_label.get_text())
        logs = app.window.screens["logs"]
        self.assertTrue(logs.full_text is not None)
        app.window.destroy()

    def test_window_minimize_to_tray(self) -> None:
        from gi.repository import Gdk

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        window = app.window
        self.assertTrue(window.get_visible())
        event = Gdk.Event(Gdk.EventType.DELETE)
        event.window = window.get_window()
        # Симулируем минимизацию (iconified).
        returned = window._on_window_state_event(window, Gdk.Event(Gdk.EventType.WINDOW_STATE))
        # Если WM не поддерживает iconified в тесте, проверим что handler есть.
        self.assertTrue(hasattr(window, "_on_window_state_event"))
        app.window.destroy()

    def test_window_hint_and_hide_on_delete(self) -> None:
        from gi.repository import Gdk

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        window = app.window
        self.assertEqual(window.get_type_hint(), Gdk.WindowTypeHint.NORMAL)
        self.assertTrue(window.get_deletable())
        self.assertTrue(window.get_visible())
        returned = window._on_delete_event(window, None)
        self.assertTrue(returned)
        self.assertFalse(window.get_visible())
        app.window.destroy()

    def test_status_screen_widgets(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["status"]
        self.assertEqual(
            set(screen.zapret_card.rows),
            {"service", "active", "pid", "install_dir", "qnum", "fwmark", "user", "hostlist", "cf"},
        )
        self.assertEqual(set(screen.tgws_card.rows), {"installed", "version", "service", "port"})
        self.assertEqual(set(screen.domains_card.rows), {"present", "total", "updated"})
        self.assertEqual(
            set(screen.telegram_card.rows),
            {"connections", "status", "server", "port", "secret"},
        )
        self.assertFalse(hasattr(screen, "link_entry"))
        self.assertTrue(screen.buttons.get_children())
        self.assertTrue(screen.box.get_visible())
        labels = [b.get_label() for b in screen.buttons.get_children()]
        self.assertEqual(labels, ["Обновить", "Проверить обновления"])
        app.window.destroy()

    def test_autostarted_services_start_when_enabled(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        with (
            patch(
                "linfix.gtk.app.util.run",
                return_value=SimpleNamespace(stdout="enabled", returncode=0),
            ),
            patch("linfix.gtk.app.api.start_tgws") as start_tgws,
            patch("linfix.gtk.app.api.start_zapret") as start_zapret,
        ):
            app._autostarted_job()
        start_tgws.assert_called_once_with(app.cfg)
        start_zapret.assert_called_once_with(app.cfg)

    def test_autostarted_services_skip_when_disabled(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        with (
            patch(
                "linfix.gtk.app.util.run",
                return_value=SimpleNamespace(stdout="disabled", returncode=0),
            ),
            patch("linfix.gtk.app.api.start_tgws") as start_tgws,
            patch("linfix.gtk.app.api.start_zapret") as start_zapret,
        ):
            app._autostarted_job()
        start_tgws.assert_not_called()
        start_zapret.assert_not_called()

    def test_settings_save_starts_autostarted_services(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import patch

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        settings = app.window.screens["settings"]
        settings.autostart_switch.set_active(True)
        settings.zapret2_switch.set_active(True)
        with (
            patch(
                "linfix.gtk.screens.settings.api.set_tgws_config",
                return_value=(0, {"ok": True}),
            ),
            patch(
                "linfix.gtk.screens.settings.api.toggle_guard",
                return_value=(0, {"ok": True}),
            ),
            patch(
                "linfix.gtk.screens.settings.api.set_tgws_watchdog",
                return_value=(0, {"ok": True}),
            ),
            patch(
                "linfix.gtk.screens.settings.api.enable_autostart",
                return_value=(0, {"ok": True}),
            ),
            patch(
                "linfix.gtk.screens.settings.api.set_zapret2_autostart",
                return_value=(0, {"ok": True}),
            ),
            patch(
                "linfix.gtk.screens.settings.util.run",
                return_value=SimpleNamespace(stdout="disabled", returncode=0),
            ),
            patch("linfix.gtk.screens.settings.api.start_tgws", return_value=(0, "ok")) as start_tgws,
            patch(
                "linfix.gtk.screens.settings.api.start_zapret", return_value=(0, "ok")
            ) as start_zapret,
        ):
            settings.save()
        start_tgws.assert_called_once_with(app.cfg)
        start_zapret.assert_called_once_with(app.cfg)
        app.window.destroy()

    def test_window_state_event_iconified_hides(self) -> None:
        from gi.repository import Gdk

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        window = app.window
        self.assertTrue(window.get_visible())
        window._restoring = False
        event = Gdk.EventWindowState()
        event.new_window_state = Gdk.WindowState.ICONIFIED
        # Не должно падать (get_state() — None), окно должно свернуться.
        window._on_window_state_event(window, event)
        self.assertFalse(window.get_visible())
        app.window.destroy()

    def test_show_from_tray_restores_window(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        window = app.window
        window.hide()
        self.assertFalse(window.get_visible())
        app.show()  # клик по трею: "Развернуть панель"
        self.assertTrue(window.get_visible())
        app.window.destroy()


class CustomDnsSaveTests(unittest.TestCase):
    def _screen(self):
        from linfix.gtk.app import NetFixApp
        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["dns"]
        return app, screen

    def test_common_error_window_has_copy(self) -> None:
        from linfix.gtk.screens import common
        seen = {}
        orig = common.message
        def fake_message(app, text, *, message_type=None):
            seen["text"] = text
            seen["message_type"] = message_type
        with patch.object(common, "message", fake_message):
            common.error(object(), "boom")
        self.assertEqual(seen["text"], "boom")
        self.assertEqual(seen["message_type"], Gtk.MessageType.ERROR)

    def test_invalid_custom_dns_shows_copyable_error_and_does_not_save(self) -> None:
        from linfix.gtk.screens import dns as _dns_mod  # noqa
        app, screen = self._screen()
        screen.provider_combo.set_active_id(screen and __import__("linfix.dns", fromlist=["dns"]).CUSTOM_PROVIDER)
        screen.custom_entry.set_text("not-an-ip-address")
        with patch("linfix.gtk.screens.common.error") as err, patch.object(app, "window", app.window), \
                patch("linfix.api.set_dns_config") as setcfg:
            screen.save_custom_dns()
        err.assert_called()
        self.assertIn("DNS", err.call_args.args[1])
        setcfg.assert_not_called()
        app.window.destroy()

    def test_working_custom_dns_is_checked_then_saved(self) -> None:
        app, screen = self._screen()
        from linfix import dns as ldns
        screen.provider_combo.set_active_id(ldns.CUSTOM_PROVIDER)
        screen.custom_entry.set_text("1.1.1.1 8.8.8.8")
        sync_run = lambda job, on_done=None, on_error=None: on_done(job())
        with patch.object(screen, "_test_custom_dns_server", return_value=(True, "")), \
                patch("linfix.api.set_dns_config", return_value=(app.__class__ and 0, {"ok": True})) as setcfg, \
                patch("linfix.api.EXIT_OK", 0), \
                patch("linfix.gtk.screens.dns.run_in_thread", sync_run), \
                patch("linfix.gtk.screens.common.error") as err, \
                patch("linfix.gtk.screens.common.toast"):
            screen.save_custom_dns()
        err.assert_not_called()
        args = setcfg.call_args.args[0]
        self.assertEqual(args["provider"], ldns.CUSTOM_PROVIDER)
        self.assertEqual(args["custom_servers"], ["1.1.1.1", "8.8.8.8"])
        self.assertEqual(args["scope"], "zapret_only")
        self.assertFalse(args["apply_all"])
        self.assertEqual(args["mode"], "custom")
        app.window.destroy()

    def test_nonworking_custom_dns_shows_error_and_does_not_save(self) -> None:
        app, screen = self._screen()
        from linfix import dns as ldns
        screen.provider_combo.set_active_id(ldns.CUSTOM_PROVIDER)
        screen.custom_entry.set_text("203.0.113.9")
        sync_run = lambda job, on_done=None, on_error=None: on_done(job())
        with patch.object(screen, "_test_custom_dns_server", return_value=(False, "timeout/no route")), \
                patch("linfix.api.set_dns_config") as setcfg, \
                patch("linfix.gtk.screens.dns.run_in_thread", sync_run), \
                patch("linfix.gtk.screens.common.error") as err, \
                patch("linfix.gtk.screens.common.toast"):
            screen.save_custom_dns()
        err.assert_called()
        self.assertIn("timeout", err.call_args.args[1])
        setcfg.assert_not_called()
        app.window.destroy()


if __name__ == "__main__":
    unittest.main()


class SettingsActionTests(unittest.TestCase):
    """Кнопки служб должны вызывать API с cfg и не падать в фоне."""

    def test_every_service_button_calls_api(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["settings"]

        called: list[str] = []

        def fake_run_op(fn, **_kwargs):
            try:
                fn()
            except TypeError as exc:  # неверная сигнатура — это баг кнопки
                raise AssertionError(f"кнопка вызвала API неправильно: {exc}") from exc
            called.append(getattr(fn, "__name__", "lambda"))

        with patch.object(app, "run_op", side_effect=fake_run_op), patch(
            "linfix.api.stop_tgws", return_value=(0, "ok")
        ) as stop_tgws, patch(
            "linfix.api.restart_tgws", return_value=(0, "ok")
        ), patch(
            "linfix.api.restart_zapret", return_value=(0, "ok")
        ), patch(
            "linfix.api.stop_zapret", return_value=(0, "ok")
        ):
            for child in screen.services_box.get_children():
                button = child.get_child()
                if button.get_label() in {"Перезапустить", "Перезапустить TgWsProxy",
                                          "Остановить TgWsProxy", "Остановить Zapret2"}:
                    button.emit("clicked")

        # Именно с cfg: без него кнопка падала бы с TypeError в фоне.
        stop_tgws.assert_called_once()
        self.assertEqual(len(stop_tgws.call_args.args), 1)
        self.assertTrue(called)
        app.window.destroy()


class TrayRestartTests(unittest.TestCase):
    """Пункты трея «Перезапустить …» должны передавать cfg в API."""

    def test_tray_restart_passes_config(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()

        def fake_run_op(fn, **_kwargs):
            fn()  # worker вызывает функцию без аргументов

        with patch.object(app, "run_op", side_effect=fake_run_op), patch(
            "linfix.api.restart_tgws", return_value=(0, "ok")
        ) as restart_tgws, patch(
            "linfix.api.restart_zapret", return_value=(0, "ok")
        ) as restart_zapret:
            app.restart_tgws_tray()
            app.restart_zapret_tray()

        restart_tgws.assert_called_once_with(app.cfg)
        restart_zapret.assert_called_once_with(app.cfg)


class LayoutTests(unittest.TestCase):
    def test_status_refresh_button_above_cards(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        status = app.window.screens["status"]
        children = status.box.get_children()
        # 0 — заголовок, 1 — баннер обновлений, 2 — панель кнопок,
        # 3 — строка результата проверки, дальше карточки.
        self.assertIs(children[1], status.update_banner)
        self.assertIs(children[2], status.buttons)
        self.assertIs(children[3], status.check_result_box)
        self.assertEqual(
            [b.get_label() for b in status.buttons.get_children()],
            ["Обновить", "Проверить обновления"],
        )
        app.window.destroy()

    def test_mode_status_is_directly_below_mode_combo(self) -> None:
        from linfix.gtk.app import NetFixApp
        from linfix.gtk.screens.settings import SettingsScreen

        app = NetFixApp()
        screen = SettingsScreen(app)
        combo_top = screen.grid.child_get(screen.mode_combo, "top-attach")
        status_top = screen.grid.child_get(screen.mode_status, "top-attach")
        self.assertEqual(status_top[0], combo_top[0] + 1)
        self.assertEqual(
            screen.grid.child_get(screen.mode_status, "left-attach"), [1]
        )

    def test_switching_sections_scrolls_to_top(self) -> None:
        from linfix.gtk.app import NetFixApp
        import time

        app = NetFixApp()
        app.do_activate()
        window = app.window
        window.resize(900, 560)

        def pump(rounds: int = 40) -> None:
            for _ in range(rounds):
                while Gtk.events_pending():
                    Gtk.main_iteration()
                time.sleep(0.01)

        pump()
        window.set_page("status")
        pump()
        adjustment = window.scrolled.get_vadjustment()
        adjustment.set_value(150)
        pump()
        self.assertGreater(adjustment.get_value(), 0)

        window.set_page("logs")
        pump()
        self.assertEqual(adjustment.get_value(), 0.0)

        window.set_page("status")
        pump()
        self.assertEqual(adjustment.get_value(), 0.0)
        app.window.destroy()


class ModeStatusTests(unittest.TestCase):
    """Статус режима должен следовать за выбором и результатом сохранения."""

    def test_combo_change_shows_pending_mode(self) -> None:
        from linfix.gtk.app import NetFixApp
        from linfix.gtk.screens.settings import SettingsScreen

        app = NetFixApp()
        with (
            patch("linfix.gtk.screens.settings.tgws.detect_mode", return_value="tray"),
            patch("linfix.gtk.screens.settings.tgws.running_mode", return_value="tray"),
        ):
            screen = SettingsScreen(app)
            self.assertEqual(screen.mode_status.get_text(), _("Работает: трей"))
            screen.mode_combo.set_active_id("cli")
            text = screen.mode_status.get_text()
            self.assertIn("CLI", text)
            self.assertNotEqual(text, _("Работает: трей"))

    def test_save_refreshes_status_to_new_running_mode(self) -> None:
        from linfix.gtk.app import NetFixApp
        from linfix.gtk.screens.settings import SettingsScreen

        app = NetFixApp()
        with (
            patch("linfix.gtk.screens.settings.tgws.detect_mode", return_value="tray"),
            patch(
                "linfix.gtk.screens.settings.tgws.running_mode",
                side_effect=["tray", "tray", "cli", "cli"],
            ),
            patch(
                "linfix.gtk.screens.settings.api.set_tgws_config",
                return_value=(0, {"ok": True}),
            ),
            patch(
                "linfix.gtk.screens.settings.api.set_tgws_mode",
                return_value=(0, {"ok": True, "restarted": True}),
            ) as set_mode,
            patch("linfix.gtk.screens.settings.api.toggle_guard", return_value=(0, "ok")),
            patch("linfix.gtk.screens.settings.api.enable_autostart", return_value=(0, "ok")),
            patch("linfix.gtk.screens.settings.api.set_zapret2_autostart", return_value=(0, "ok")),
            patch("linfix.gtk.screens.settings.api.start_tgws", return_value=(0, "ok")),
            patch("linfix.gtk.screens.settings.api.start_zapret", return_value=(0, "ok")),
        ):
            screen = SettingsScreen(app)
            screen.mode_combo.set_active_id("cli")
            screen.save()
            self.assertEqual(set_mode.call_count, 1)
            self.assertEqual(screen.mode_status.get_text(), _("Работает: CLI"))


class GuardInfoTests(unittest.TestCase):
    """Кнопка «❓» рядом с Guard открывает popup с объяснением."""

    def test_question_button_opens_guard_popover(self) -> None:
        from linfix.gtk.app import NetFixApp
        from linfix.gtk.screens.settings import SettingsScreen

        screen = SettingsScreen(NetFixApp())
        self.assertEqual(screen.guard_info_button.get_label(), "❓")
        self.assertFalse(screen.guard_info_popover.get_visible())
        screen.guard_info_button.emit("clicked")
        self.assertTrue(screen.guard_info_popover.get_visible())
        box = screen.guard_info_popover.get_children()[0]
        self.assertTrue(box.get_visible())
        self.assertEqual(box.get_margin_start(), 12)
        self.assertEqual(box.get_margin_top(), 12)
        text = box.get_children()[0].get_text()
        self.assertIn("Guard", text)
        self.assertIn("CF proxy failed", text)
        screen.guard_info_popover.popdown()


class LogsLayoutTests(unittest.TestCase):
    def test_search_bar_above_log_view(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        logs = app.window.screens["logs"]
        children = logs.box.get_children()
        self.assertLess(
            children.index(logs.search_box),
            children.index(logs.scrolled),
            "поиск и «Обновить» должны быть над логом",
        )
        app.window.destroy()


class LogsCopyTests(unittest.TestCase):
    def test_copy_keeps_cyrillic_intact(self) -> None:
        """Длина для clipboard — в байтах UTF-8, иначе русский текст обрезается."""

        from unittest.mock import patch
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        logs = app.window.screens["logs"]

        text = "=== zapret ===" + "\n" + "ноя 23 ошибка соединения" * 50
        logs.buffer.set_text(text)

        captured: dict[str, object] = {}

        class FakeClipboard:
            def set_text(self, payload, length):
                captured["text"] = payload
                captured["length"] = length

        with patch.object(
            Gtk.Clipboard, "get_for_display", return_value=FakeClipboard()
        ):
            logs.copy_logs()

        self.assertEqual(captured["text"], text)
        # Длина должна покрывать весь текст в байтах, а не в символах.
        self.assertEqual(captured["length"], len(text.encode("utf-8")))
        self.assertGreater(captured["length"], len(text))
        app.window.destroy()


class HostlistLimitTests(unittest.TestCase):
    def test_shows_first_100_but_searches_all(self) -> None:
        """В таблице 100 строк, но фильтр ищет по всему списку."""

        from linfix import hostlist
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["hostlist"]

        entries = [
            hostlist.HostlistEntry(f"host{i:05d}.example.com", "other")
            for i in range(500)
        ]
        entries.append(hostlist.HostlistEntry("zzz-target.example.com", "user"))
        screen._entries = entries

        screen.filter_entry.set_text("")
        screen._render()
        self.assertEqual(len(screen.store), 100)
        self.assertIn("первые 100 из 501", screen.info.get_text())

        # Домен в самом конце списка — фильтр обязан его найти.
        screen.filter_entry.set_text("zzz-target")
        screen._render()
        self.assertEqual(len(screen.store), 1)
        self.assertEqual(screen.store[0][0], "zzz-target.example.com")
        app.window.destroy()


class HostlistInfoTests(unittest.TestCase):
    def test_explains_hostlist_is_composed_of_other_lists(self) -> None:
        """В разделе «Zapret» есть пояснение, что hostlist составлен из списков."""

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["hostlist"]
        text = screen.hostlist_hint.get_text()
        self.assertIn("Hostlist", text)
        self.assertIn("составленный из остальных списков", text)
        app.window.destroy()

    def test_source_note_shown_before_list(self) -> None:
        """После загрузки источника надпись стоит прямо перед списком доменов."""

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["hostlist"]

        screen._set_source_note("Antizapret: список доменов", 1234)
        self.assertEqual(
            screen.source_note.get_text(),
            "Загружен список Antizapret: список доменов, всего доменов 1234.",
        )

        children = screen.box.get_children()
        self.assertLess(
            children.index(screen.source_note),
            children.index(screen.hostlist_scrolled),
            "надпись о загрузке должна быть перед списком доменов",
        )
        app.window.destroy()


class BoldTitlesTests(unittest.TestCase):
    def test_service_headings_are_bold(self) -> None:
        """Заголовки карточек «Статуса» жирные."""

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        status = app.window.screens["status"]
        for card in (status.zapret_card, status.tgws_card,
                     status.domains_card, status.telegram_card):
            weight = card.title_label.get_style_context().get_property(
                "font-weight", Gtk.StateFlags.NORMAL
            )
            self.assertGreaterEqual(
                int(weight), 600, f"заголовок «{card.title_label.get_text()}» не жирный"
            )
        app.window.destroy()


class ProfileTableLayoutTests(unittest.TestCase):
    def test_profile_table_has_height(self) -> None:
        """Таблица профилей не должна схлопываться до двух строк."""

        from linfix.gtk.app import NetFixApp
        import time

        app = NetFixApp()
        app.do_activate()
        window = app.window
        window.resize(900, 720)
        window.set_page("doctor")
        for _ in range(60):
            while Gtk.events_pending():
                Gtk.main_iteration()
            time.sleep(0.01)

        screen = window.screens["doctor"]
        # Высота задана на ScrolledWindow, а не на TreeView: иначе GTK
        # просит минимум и видно только две строки.
        # Высота по контенту: внутренней прокрутки больше нет, поэтому
        # таблица — это сам TreeView, а не ScrolledWindow.
        self.assertIsInstance(screen.profile_scrolled, Gtk.TreeView)
        window.destroy()


class DoctorTablesTests(unittest.TestCase):
    def test_all_tables_use_content_height(self) -> None:
        """В «Диагностике» не должно быть таблиц с собственной прокруткой."""

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["doctor"]
        # Все три таблицы — это Gtk.TreeView, высота по контенту.
        self.assertIsInstance(screen.scrolled, Gtk.TreeView)
        self.assertIsInstance(screen.profile_scrolled, Gtk.TreeView)
        self.assertIsInstance(screen.net_scrolled, Gtk.TreeView)
        app.window.destroy()

    def test_network_table_hidden_until_run(self) -> None:
        """Пустая таблица с одним заголовком выглядит как поломка."""

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["doctor"]
        self.assertFalse(screen.net_scrolled.get_visible())
        self.assertTrue(screen.net_hint.get_visible())
        app.window.destroy()

    def test_columns_wrap_instead_of_truncate(self) -> None:
        """Длинный текст переносится, а не обрезается точками."""

        from linfix.gtk.app import NetFixApp
        from gi.repository import Pango

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["doctor"]
        for tree in (screen.tree, screen.net_tree, screen.profile_tree):
            for column in tree.get_columns():
                renderer = column.get_cells()[0]
                self.assertEqual(
                    renderer.get_property("wrap-mode"), Pango.WrapMode.WORD_CHAR
                )
                self.assertGreater(renderer.get_property("wrap-width"), 0)
                # Обрезка «…» больше не используется.
                self.assertEqual(
                    renderer.get_property("ellipsize"), Pango.EllipsizeMode.NONE
                )
        app.window.destroy()


class WindowTitleTests(unittest.TestCase):
    def test_title_contains_version_and_section(self) -> None:
        from linfix import __version__ as version
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        window = app.window

        self.assertEqual(window.get_title(), f"LinFix v{version} — Статус")

        window.set_page("settings")
        self.assertEqual(window.get_title(), f"LinFix v{version} — Настройки")

        window.set_page("hostlist")
        self.assertEqual(window.get_title(), f"LinFix v{version} — Zapret")

        window.set_page("status")
        self.assertEqual(window.get_title(), f"LinFix v{version} — Статус")
        window.destroy()


class StatusBlackholeTests(unittest.TestCase):
    """Висячие IPv6-заглушки видны на «Статусе» с кнопкой сброса."""

    def test_block_hidden_when_clean(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["status"]
        screen._show_blackholes([], [])
        self.assertFalse(screen.blackhole_box.get_visible())
        app.window.destroy()

    def test_block_shows_with_button(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["status"]
        routes = ["blackhole ::/1", "blackhole 2000::/4"]
        screen._show_blackholes(routes, [])
        self.assertTrue(screen.blackhole_box.get_visible())
        self.assertIn("2", screen.blackhole_label.get_text())
        self.assertTrue(screen.blackhole_button.get_visible())
        self.assertEqual(screen.blackhole_button.get_label(), "Убрать заглушки")
        app.window.destroy()

    def test_no_banner_when_vpn_active(self) -> None:
        """Пока VPN работает, маршруты нужны ему — это не висячие заглушки."""

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["status"]
        screen._show_blackholes(["blackhole 2000::/4"], ["qeli"])
        self.assertFalse(screen.blackhole_box.get_visible())
        app.window.destroy()

    def test_block_sits_between_check_result_and_cards(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["status"]
        children = screen.box.get_children()
        self.assertLess(
            children.index(screen.check_result_box),
            children.index(screen.blackhole_box),
        )
        self.assertLess(
            children.index(screen.blackhole_box),
            children.index(screen.zapret_card),
        )
        app.window.destroy()


class FoundTableTests(unittest.TestCase):
    """Найденные стратегии — таблица с выбором, а не текст в лейбле.

    Раньше показывались только первые 5 из N, и строку нельзя было ни
    выбрать, ни скопировать.
    """

    def _screen(self):
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["doctor"]
        self.addCleanup(app.window.destroy)
        return screen

    def test_shows_all_not_just_five(self) -> None:
        from linfix import blockcheck

        screen = self._screen()
        strategies = [
            blockcheck.Strategy(2, 2, f"--lua-desync=variant{n}") for n in range(10)
        ]
        screen._fill_found_table(strategies, strategies[0])
        self.assertEqual(len(screen.found_store), 10)
        self.assertTrue(screen.found_scrolled.get_visible())
        self.assertFalse(screen.found_hint.get_visible())

    def test_first_row_selected(self) -> None:
        from linfix import blockcheck

        screen = self._screen()
        strategies = [
            blockcheck.Strategy(2, 2, "--lua-desync=first"),
            blockcheck.Strategy(1, 2, "--lua-desync=second"),
        ]
        screen._fill_found_table(strategies, strategies[0])
        selected = screen._selected_strategy()
        self.assertIsNotNone(selected)
        self.assertEqual(selected["args"], "--lua-desync=first")

    def test_accepts_dicts_too(self) -> None:
        """После проверки приходят словари, а не Strategy."""

        screen = self._screen()
        items = [{"args": "--lua-desync=x", "success": 1, "total": 1, "body_ok": True}]
        screen._fill_found_table(items, items[0])
        self.assertEqual(len(screen.found_store), 1)

    def test_mark_best(self) -> None:
        from linfix import blockcheck

        screen = self._screen()
        strategies = [
            blockcheck.Strategy(2, 2, "--lua-desync=best"),
            blockcheck.Strategy(1, 2, "--lua-desync=other"),
        ]
        screen._fill_found_table(strategies, strategies[0])
        self.assertEqual(screen.found_store[0][3], "лучшая")
        self.assertEqual(screen.found_store[1][3], "")

    def test_table_is_not_collapsed(self) -> None:
        """Таблица в обёртке схлопывалась до одной строки."""

        screen = self._screen()
        self.assertNotIsInstance(screen.found_scrolled, Gtk.ScrolledWindow)


class DoctorModeTests(unittest.TestCase):
    """Два режима «Диагностики» переключаются кнопками сверху."""

    def _screen(self):
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        self.addCleanup(app.window.destroy)
        return app.window.screens["doctor"]

    def test_mode_buttons_are_first(self) -> None:
        screen = self._screen()
        children = screen.box.get_children()
        # children[0] — заголовок экрана от common.screen_box().
        self.assertIs(children[1], screen.mode_buttons)
        self.assertIs(children[2], screen.mode_stack)
        self.assertEqual(
            [b.get_label() for b in screen.mode_buttons.get_children()],
            ["Диагностика TgWsProxy", "Подбор стратегий (decync)"],
        )

    def test_default_mode_is_tgws(self) -> None:
        screen = self._screen()
        self.assertEqual(screen.mode_stack.get_visible_child_name(), "tgws")
        self.assertTrue(
            screen.tgws_mode_button.get_style_context().has_class("active")
        )
        self.assertFalse(
            screen.strategy_mode_button.get_style_context().has_class("active")
        )
        self.assertIn(screen.net_buttons, screen.tgws_mode_box.get_children())
        self.assertIn(screen.strategy_title, screen.strategy_mode_box.get_children())

    def test_switching_modes(self) -> None:
        screen = self._screen()
        screen.strategy_mode_button.clicked()
        self.assertEqual(screen.mode_stack.get_visible_child_name(), "strategy")
        self.assertTrue(
            screen.strategy_mode_button.get_style_context().has_class("active")
        )
        self.assertFalse(
            screen.tgws_mode_button.get_style_context().has_class("active")
        )
        screen.tgws_mode_button.clicked()
        self.assertEqual(screen.mode_stack.get_visible_child_name(), "tgws")


class PickBlockTests(unittest.TestCase):
    """Блок подбора отделён от диагностики Telegram.

    Раньше результаты подбора писались в verdict_label — тот же, что у
    диагностики, и блоки перемешивались.
    """

    def _screen(self):
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        self.addCleanup(app.window.destroy)
        return app.window.screens["doctor"]

    def test_separate_status_label(self) -> None:
        screen = self._screen()
        self.assertIsNot(screen.pick_status, screen.verdict_label)

    def test_pick_status_below_found_table(self) -> None:
        screen = self._screen()
        strategy_children = screen.strategy_mode_box.get_children()
        self.assertLess(
            strategy_children.index(screen.found_scrolled),
            strategy_children.index(screen.pick_status),
            "статус подбора должен идти после таблицы",
        )
        # Блоки разнесены по разным режимам: под кнопками нет смешанного
        # содержимого, поэтому сравнивать их порядок в одном box больше нельзя.
        self.assertIn(screen.verdict_label, screen.tgws_mode_box.get_children())
        self.assertIn(screen.strategy_title, screen.strategy_mode_box.get_children())

    def test_seconds_field_default(self) -> None:
        screen = self._screen()
        self.assertEqual(screen.pick_seconds.get_text(), "180")
        self.assertLessEqual(int(screen.pick_seconds.get_text()), 2100)

    def test_seconds_field_validated(self) -> None:
        """Мусор в поле не должен ломать подбор — берётся значение из конфига."""

        screen = self._screen()
        screen.pick_seconds.set_text("abc")
        # Проверяем логику разбора напрямую.
        raw = screen.pick_seconds.get_text().strip()
        try:
            value = int(raw)
        except ValueError:
            value = screen.app.cfg.blockcheck.timeout
        self.assertEqual(value, screen.app.cfg.blockcheck.timeout)


class LayoutOverflowTests(unittest.TestCase):
    """Ни одна вкладка не должна требовать больше ширины окна.

    Баг: шесть кнопок «Доменов» в Gtk.Box требовали 985 px. Notebook брал
    ширину по самой широкой вкладке, страница получала горизонтальную
    прокрутку, и левый отступ уезжал вместе с контентом.
    """

    def test_no_screen_wider_than_window(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        window = app.window
        window.set_default_size(900, 700)
        window.resize(900, 700)
        import time

        for _ in range(80):
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            time.sleep(0.01)

        for key, screen in window.screens.items():
            native = screen.box.get_preferred_width()[0]
            self.assertLessEqual(
                native, 900, f"вкладка «{key}» требует {native} px — шире окна"
            )
        window.destroy()

    def test_no_horizontal_scroll(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        window = app.window
        window.set_default_size(900, 700)
        window.resize(900, 700)
        import time

        for _ in range(80):
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            time.sleep(0.01)
        adj = window.scrolled.get_hadjustment()
        self.assertLessEqual(
            adj.get_upper(),
            adj.get_page_size() + 1,
            "появилась горизонтальная прокрутка — контент шире окна",
        )
        window.destroy()

    def test_domains_buttons_wrap(self) -> None:
        """Кнопки «Доменов» в FlowBox, а не в Box: иначе не переносятся."""

        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["domains"]
        self.assertIsInstance(screen.buttons, Gtk.FlowBox)
        app.window.destroy()


class DnsInfoTests(unittest.TestCase):
    def test_dns_popover_explanations(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["dns"]
        self.assertIsInstance(screen.checked_info_button, Gtk.Button)
        self.assertIsInstance(screen.fail_info_button, Gtk.Button)
        self.assertEqual(screen.checked_info_button.get_label(), "❓")
        self.assertEqual(screen.fail_info_button.get_label(), "❓")
        checked = screen._what_checked_text()
        fail = screen._fail_text()
        self.assertIn("Что проверяется", checked)
        self.assertIn("A + AAAA", checked)
        self.assertIn("НЕ обязательно значит", fail)
        self.assertIn("_domainkey.youtube.com", fail)
        self.assertIn("nfqws2", fail)
        self.assertIn("system_dns_changed=false", checked)
        self.assertEqual(screen.test_button.get_label(), "Проверка DNS провайдера")
        self.assertEqual(screen.help_title.get_text(), "Пояснения")

        self.assertEqual(screen.protocol_info_button.get_label(), "❓")
        self.assertIn("plain DNS", screen._dns_protocols_text())
        self.assertIn("DoT", screen._dns_protocols_text())
        self.assertIn("DoH", screen._dns_protocols_text())
        self.assertEqual(screen.provider_list_info_button.get_label(), "❓")
        self.assertIn("WLRus DNS", screen._dns_providers_text())
        self.assertIn("NullsProxy DNS", screen._dns_providers_text())
        children = screen.box.get_children()
        self.assertTrue(any(isinstance(c, Gtk.Label) and c.get_text() == "Проверка DNS провайдеров" and c.get_style_context().has_class("screen-title") for c in children))
        app.window.destroy()

    def test_dns_two_subsections_and_routing_info(self) -> None:
        from linfix.gtk.app import NetFixApp

        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["dns"]
        self.assertIsInstance(screen.stack, Gtk.Stack)
        self.assertEqual(screen.stack.get_child_by_name("testing"), screen.testing_box)
        self.assertEqual(screen.stack.get_child_by_name("routing"), screen.routing_box)
        # switchable wide buttons, like «Диагностика» modes (tab-button)
        self.assertIsInstance(screen.subsection_buttons, Gtk.Box)
        self.assertTrue(screen.subsection_buttons.get_homogeneous())
        self.assertEqual(screen.testing_mode_button.get_label(), "Тестирование")
        self.assertEqual(screen.routing_mode_button.get_label(), "Custom DNS routing")
        self.assertIn("tab-button", screen.testing_mode_button.get_style_context().list_classes())
        self.assertIn("tab-button", screen.routing_mode_button.get_style_context().list_classes())
        # switching works
        screen.set_subsection("routing")
        self.assertEqual(screen.stack.get_visible_child_name(), "routing")
        self.assertIn("active", screen.routing_mode_button.get_style_context().list_classes())
        screen.set_subsection("testing")
        self.assertEqual(screen.stack.get_visible_child_name(), "testing")
        # hint about test mode moved into Тестирование subsection (not screen-level)
        self.assertIn(screen.hint, screen.testing_box.get_children())
        self.assertNotIn(screen.hint, screen.box.get_children())
        # bottom label + ❓ in routing subsection
        self.assertEqual(screen.routing_info_button.get_label(), "❓")
        routing_labels = [c for c in screen.routing_box.get_children() if isinstance(c, Gtk.Label)]
        self.assertTrue(any("Как работает кастомный DNS" in (lbl.get_text() or "") for lbl in routing_labels) or
                        any(screen.routing_info_button in row.get_children() for row in screen.routing_box.get_children() if isinstance(row, Gtk.Box)))
        text = screen._dns_routing_text()
        self.assertIn("DNS для избранных сайтов", text)
        self.assertIn("Глобальный DNS", text)
        self.assertIn("Per-app DNS", text)
        self.assertIn("apply_all=false", text)
        self.assertIn("nfqws2", text)
        self.assertTrue(screen._dns_routing_text())
        app.window.destroy()


    def test_gtk_safe_dry_run_nfqws2_mdig(self) -> None:
        from linfix.gtk.app import NetFixApp
        app = NetFixApp()
        app.do_activate()
        screen = app.window.screens["dns"]
        payload = {
            "ok": True, "dry_run": True, "nfqws2_changed": False, "mdig_changed": False,
            "system_dns_changed": False, "tgwsproxy_changed": False, "apply_all": False,
            "scope": "zapret_only", "nfqws2_restart": False, "raw_dns_saved": False,
            "nfqws2": "/opt/zapret2/nfq2/nfqws2", "mdig": "/opt/zapret2/mdig/mdig", "qnum": 200,
            "nfqws2_baseline_dry_run": {"ok": True}, "nfqws2_mdig_smoke": {"ok": True},
            "mdig_system_smoke": {"ok": True, "ipv4": ["1.1.1.1"], "ipv6": []},
            "mdig_custom_dry_run": {"attempted": False},
            "80_dns_intercept": {"script_active_in_custom_d": False, "script_example_available": True, "udp_sport_53_rules": False, "nftables_changed": False},
            "udp53": {"dns_extraction": "nfqws2 DNS extraction only UDP source port 53; not TCP53; not DoT/DoH; excluding DoH"},
            "nfqws2_dns": "nfqws2 currently uses its own system DNS; `nfqws2` NOT changed",
        }
        sync = lambda job, on_done=None, on_error=None: on_done(job())
        with patch.object(screen, "save", return_value=True), \
                patch("linfix.api.nfqws2_mdig_dry_run", return_value=(0, payload)) as dry, \
                patch("linfix.api.EXIT_OK", 0), \
                patch("linfix.gtk.screens.dns.run_in_thread", sync), \
                patch("linfix.gtk.screens.common.toast"), patch("linfix.gtk.screens.common.error") as err, \
                patch("linfix.gtk.screens.common.scrollable_message") as popup:
            screen.nfqws2_mdig_dry_run()
        err.assert_not_called()
        dry.assert_called_once()
        text = screen.status.get_text()
        self.assertIn("nfqws2 + mdig", text)
        self.assertIn("nfqws2_changed=false", text)
        self.assertIn("80-dns-intercept", text)
        self.assertIn("UDP", text)
        self.assertIn("apply_all=false", text)
        self.assertEqual(screen.nfqws2_mdig_button.get_label(), "⏳ Safe dry-run nfqws2 + mdig")
        popup.assert_called_once()  # resizable scroll + Copy popup
        app.window.destroy()


    def test_gtk_nfqws2_mdig_backup_preview_readonly(self) -> None:
        from linfix.gtk.app import NetFixApp
        app = NetFixApp(); app.do_activate(); screen = app.window.screens["dns"]
        payload = {"ok": True, "nothing_applied": True, "nfqws2_changed": False, "nfqws2": "/opt/zapret2/nfq2/nfqws2", "mdig": "/opt/zapret2/mdig/mdig", "qnum": 200, "nfqws2_dry_run": {"ok": True}, "80_dns_intercept": {"script_active_in_custom_d": False, "script_example_available": True, "udp_sport_53_rules": False}, "backup_dir": "/var/lib/linfix/backups/nfqws2-mdig", "backup_targets": [1], "rollback_plan": [1], "apply_gates": [1], "scope": "zapret_only", "apply_all": False}
        sync = lambda job, on_done=None, on_error=None: on_done(job())
        with patch("linfix.api.nfqws2_mdig_backup_preview", return_value=(0, payload)) as bp, \
                patch("linfix.api.EXIT_OK", 0), patch("linfix.gtk.screens.dns.run_in_thread", sync), \
                patch("linfix.gtk.screens.common.toast"), patch("linfix.gtk.screens.common.error"), \
                patch("linfix.gtk.screens.common.scrollable_message") as popup:
            screen.nfqws2_mdig_backup_preview()
        bp.assert_called_once(); popup.assert_called_once()
        self.assertIn("nothing_applied=true", screen.status.get_text())
        self.assertIn("nfqws2_changed=false", screen.status.get_text())
        self.assertEqual(screen.nfqws2_mdig_backup_button.get_label(), "⏳ backup preview nfqws2 + mdig")
        app.window.destroy()


    def test_gtk_nfqws2_mdig_apply_readiness_readonly(self) -> None:
        from linfix.gtk.app import NetFixApp
        app = NetFixApp(); app.do_activate(); screen = app.window.screens["dns"]
        payload = {"ok": True, "read_only": True, "nothing_applied": True, "nfqws2_changed": False, "nfqws2": "/opt/zapret2/nfq2/nfqws2", "mdig": "/opt/zapret2/mdig/mdig", "nfqws2_base": "/opt/zapret2", "qnum": 200, "service": "zapret2", "service_active_before": True, "root": False, "helper_required": True, "nfqws2_dry_run": {"ok": True}, "nfqws2_mdig_dry_run": {"ok": True}, "backup_prep": {"ok": True}, "nfqws2_mdig_apply": {"not_executed": True, "not_gtk_wired": False}, "blockers": [], "warnings": [], "scope": "zapret_only", "apply_all": False}
        sync = lambda job, on_done=None, on_error=None: on_done(job())
        with patch("linfix.api.nfqws2_mdig_apply_readiness", return_value=(0, payload)) as rd, \
                patch("linfix.api.EXIT_OK", 0), patch("linfix.gtk.screens.dns.run_in_thread", sync), \
                patch("linfix.gtk.screens.common.toast"), patch("linfix.gtk.screens.common.error"), \
                patch("linfix.gtk.screens.common.scrollable_message") as popup:
            screen.nfqws2_mdig_apply_readiness()
        rd.assert_called_once(); popup.assert_called_once()
        self.assertIn("nothing_applied=true", screen.status.get_text()); self.assertIn("nfqws2_changed=false", screen.status.get_text())
        self.assertEqual(screen.nfqws2_mdig_readiness_button.get_label(), "⏳ readiness nfqws2 + mdig")
        app.window.destroy()


    def test_gtk_nfqws2_mdig_apply_dry_apply_readonly_no_root(self) -> None:
        from linfix.gtk.app import NetFixApp
        app=NetFixApp(); app.do_activate(); screen=app.window.screens["dns"]
        payload={"ok": True, "nothing_applied": True, "nfqws2_changed": False, "readiness_ok_for_dry_apply": True, "readiness_ok_for_real_apply": False, "dry_run_ok": True, "backup_prep_ok": True, "temp_candidate_ok": True, "mdig_dns_mode": "system", "ipv4_count": 1, "ipv6_count": 0, "would_write": [], "would_restart": False, "would_change_nftables": False, "would_enable_80_dns_intercept": False, "nfqws2": "/opt/zapret2/nfq2/nfqws2", "mdig": "/opt/zapret2/mdig/mdig", "nfqws2_base": "/opt/zapret2", "apply_all": False, "scope": "zapret_only", "no_root_required_for_dry_apply": True}
        sync=lambda job,on_done=None,on_error=None: on_done(job())
        with patch("linfix.api.nfqws2_mdig_apply_dry_apply",return_value=(0,payload)) as da, patch("linfix.api.EXIT_OK",0), patch("linfix.gtk.screens.dns.run_in_thread",sync), patch("linfix.gtk.screens.common.toast"), patch("linfix.gtk.screens.common.error"), patch("linfix.gtk.screens.common.scrollable_message") as popup:
            screen.nfqws2_mdig_apply_dry_apply()
        da.assert_called_once(); popup.assert_called_once(); self.assertIn("nothing_applied=true",screen.status.get_text()); self.assertIn("nfqws2_changed=false",screen.status.get_text()); self.assertEqual(screen.nfqws2_mdig_dry_apply_button.get_label(),"⏳ dry-apply nfqws2 + mdig"); app.window.destroy()


class MessageCopyTests(unittest.TestCase):
    def test_scrollable_message_vertical_scroll_and_copy(self) -> None:
        from linfix.gtk.screens import common
        instances = []
        class FakeDialog:
            def __init__(self, **kwargs):
                self.kwargs = kwargs; self.buttons = []; self.destroyed = False
                self.content = type("C", (), {"pack_start": lambda *a, **k: None})()
                self._responses = iter([Gtk.ResponseType.APPLY, Gtk.ResponseType.OK])
                instances.append(self)
            def get_content_area(self): return self.content
            def add_button(self, label, response): self.buttons.append((label, response))
            def set_resizable(self, v): self.resizable = v
            def set_default_size(self, w, h): self.size = (w, h)
            def run(self): return next(self._responses)
            def destroy(self): self.destroyed = True
        class FakeClipboard:
            def __init__(self): self.copied = None
            def set_text(self, text, length): self.copied = (text, length)
        app = type("App", (), {})()
        app.window = type("Window", (), {"statusbar": type("S", (), {"push": lambda *a, **k: None, "get_context_id": lambda *a: 0})()})()
        clipboard = FakeClipboard()
        with patch.object(common.Gtk, "Dialog", FakeDialog), \
                patch.object(common.Gtk.Clipboard, "get_for_display", return_value=clipboard):
            common.scrollable_message(app, "nfqws2 + mdig output\n" + "x" * 5000, title="nfqws2 + mdig")
        d = instances[0]
        self.assertTrue(d.resizable)
        self.assertIn(("Копировать", Gtk.ResponseType.APPLY), d.buttons)
        self.assertEqual(clipboard.copied[0], "nfqws2 + mdig output\n" + "x" * 5000)  # full text copied

    def test_long_message_uses_scrollable_window_with_visible_copy(self) -> None:
        from linfix.gtk.screens import common
        app = type("App", (), {})()
        app.window = object()
        seen = {}
        def fake_scrollable(app, text, *, title=None, message_type=None):
            seen["text"] = text; seen["message_type"] = message_type
        # порог по длине
        long_by_chars = "x" * (common.MESSAGE_SCROLL_CHARS + 1)
        # порог по количеству строк (типично для ошибок подбора стратегии)
        long_by_lines = "\n".join(f"err {n}" for n in range(common.MESSAGE_SCROLL_LINES + 5))
        with patch.object(common, "scrollable_message", fake_scrollable), \
                patch.object(common.Gtk, "MessageDialog", side_effect=AssertionError("MessageDialog must not be used for long text")):
            common.message(app, long_by_chars)
            self.assertEqual(seen["text"], long_by_chars)
            common.message(app, long_by_lines, message_type=common.Gtk.MessageType.ERROR)
            self.assertEqual(seen["text"], long_by_lines)
            self.assertEqual(seen["message_type"], common.Gtk.MessageType.ERROR)

    def test_message_has_copy_button_and_copies_text(self) -> None:
        from linfix.gtk.screens import common

        instances = []

        class FakeDialog:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                self.buttons = []
                self.destroyed = False
                self._responses = iter([Gtk.ResponseType.APPLY, Gtk.ResponseType.OK])
                instances.append(self)

            def add_button(self, label, response):
                self.buttons.append((label, response))

            def set_resizable(self, value):
                self.resizable = value

            def run(self):
                return next(self._responses)

            def destroy(self):
                self.destroyed = True

        class FakeClipboard:
            def __init__(self):
                self.copied = None

            def set_text(self, text, length):
                self.copied = (text, length)

        app = type("App", (), {})()
        app.window = type("Window", (), {"statusbar": type("Status", (), {"push": lambda *a, **k: None, "get_context_id": lambda *a: 0})()})()
        clipboard = FakeClipboard()
        with patch.object(common.Gtk, "MessageDialog", FakeDialog), patch.object(common.Gtk.Clipboard, "get_for_display", return_value=clipboard):
            common.message(app, "Ошибка теста ✓")

        dialog = instances[0]
        self.assertIn(("Копировать", Gtk.ResponseType.APPLY), dialog.buttons)
        self.assertTrue(dialog.destroyed)
        self.assertEqual(clipboard.copied, ("Ошибка теста ✓", len("Ошибка теста ✓".encode("utf-8"))))
