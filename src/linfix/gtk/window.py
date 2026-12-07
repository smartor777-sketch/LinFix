"""Главное окно LinFix: объединяет экраны в Gtk.Notebook (SPEC 14)."""

from __future__ import annotations

from gi.repository import GLib, Gdk, Gtk

from .. import __version__
from .i18n import _
from .screens import (
    DoctorScreen,
    DnsScreen,
    DomainsScreen,
    HelpScreen,
    HostlistScreen,
    LogsScreen,
    SettingsScreen,
    SetupScreen,
    SiteCheckScreen,
    StatusScreen,
)

PAGES: list[tuple[str, str]] = [
    ("status", _("Статус")),
    ("setup", _("Мастер настройки")),
    ("doctor", _("Диагностика")),
    ("domains", _("TgWsProxy")),
    ("hostlist", _("Zapret")),
    ("dns", _("DNS")),
    ("sitecheck", _("Сайты")),
    ("settings", _("Настройки")),
    ("logs", _("Логи")),
    ("help", _("Справка")),
]

# Активная вкладка должна быть визуально очевидна, иначе легко спутать
# соседние разделы («Мастер настройки» и «Настройки»).
_TAB_CSS = """
.tab-button.active {
    background-image: none;
    background-color: #3584e4;
    color: #ffffff;
    font-weight: bold;
}

/* Небольшой внутренний отступ у текста в карточках и заголовках разделов. */
.card {
    padding: 8px;
}

/* Гиперссылки — тёмно-синие, чтобы лучше читались в окне. */
link,
link:visited,
*:link,
*:visited,
button.link label,
button:visited label {
    color: #0b3d91;
}
link:hover,
*:link:hover,
button.link:hover label {
    color: #072b66;
}

/* Обычные серые кнопки — чуть темнее по всей программе. */
button {
    background-image: none;
    background-color: #d2d6db;
    color: #1f1f1f;
    border: 1px solid #b8bdc4;
    box-shadow: none;
}
button:hover {
    background-color: #c7ccd2;
}
button:active {
    background-color: #bcc2c9;
}
button:disabled {
    opacity: 0.55;
}

/* Компактные современные переключатели. */
switch {
    background-image: none;
    min-width: 38px;
    min-height: 20px;
    margin: 2px 0;
    padding: 0;
    border-radius: 10px;
    background-color: #d7dbe0;
    border: none;
    box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.08);
}
switch:checked {
    background-color: #3b82f6;
    box-shadow: none;
}
switch slider {
    background-image: none;
    min-width: 14px;
    min-height: 14px;
    margin: 3px;
    padding: 0;
    border-radius: 999px;
    background-color: #ffffff;
    border: none;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.22);
}

/* Заголовок раздела и заголовки карточек — жирным, чтобы структура
   читалась с первого взгляда, не вчитываясь в текст. */
.screen-title {
    padding-left: 4px;
    font-weight: bold;
    font-size: 22px;
}
.card-title {
    font-weight: bold;
    font-size: 17px;
}

/* Видимое поле ввода доменов для добавления в «Списки». */
#domain-input-scroll,
.domain-input-scroll {
    border: 1px solid #9aa1ab;
    border-radius: 4px;
    background-color: #ffffff;
    box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.08);
    min-height: 72px;
    min-width: 640px;
}
#domain-input-scroll textview,
.domain-input-scroll textview,
#domain-input-scroll text,
.domain-input-scroll text {
    background-color: #ffffff;
    color: #111111;
}

/* Явный, не overlay-scrollbar для списка доменов в «Списки». */
#hostlist-scroll {
    border: 1px solid #b8bdc4;
}
#hostlist-scroll scrollbar {
    min-width: 12px;
    min-height: 12px;
    background-color: #e8eaed;
    border: 1px solid #b8bdc4;
}
#hostlist-scroll scrollbar slider {
    background-color: #8b929c;
    border-radius: 6px;
    min-width: 10px;
    min-height: 24px;
}
#hostlist-scroll scrollbar slider:hover {
    background-color: #6f7782;
}

/* Подпись над полем добавления доменов в «Списки». */
.add-domains-label {
    font-weight: bold;
}

/* Подзаголовок внутри раздела: «Показать:», «Текущая», «Профили desync». */
.section-title {
    font-weight: bold;
    font-size: 16px;
}

/* Курсивная подсказка сразу под заголовком экрана. */
.hint-italic {
    font-style: italic;
}

/* app→X: светло-розовый фон кнопки смены системного DNS. */
.dns-danger-pink {
    background-image: none;
    background-color: #fbd9e5;
    border-color: #f4b3c9;
    color: #333333;
}

/* Информационная надпись перед списком доменов после загрузки источника. */
.source-note {
    font-weight: bold;
}

/* DNS protocol help: no selection blue/background, no horizontal scroll. */
#dns-protocol-help-scroll {
    background-image: none;
    background-color: transparent;
    border: none;
}
#dns-protocol-help-label {
    background-image: none;
    background-color: transparent;
    color: @theme_text_color;
}
#dns-protocol-help-label:selected,
#dns-protocol-help-label selection {
    background-color: transparent;
    color: @theme_text_color;
}
#dns-provider-list-help-scroll {
    background-image: none;
    background-color: transparent;
    border: none;
}
#dns-provider-list-help-label {
    background-image: none;
    background-color: transparent;
    color: @theme_text_color;
}

/* Кнопка сохранения настроек: компактная, по центру, заметная. */
.save-button {
    background-image: none;
    background-color: #dff3e3;
    color: #1f6b3b;
    border: 1px solid #8bc89b;
    border-radius: 8px;
    padding: 6px 14px;
    font-weight: bold;
}
.save-button:hover {
    background-color: #cfead5;
}
.save-button:active {
    background-color: #bfdcbc;
}

/* Строка стратегий на «Диагностике» — чуть крупнее и с цветовыми акцентами. */
.strategy-info {
    font-size: 15px;
}
.strategy-best {
    color: #3584e4;
    font-weight: bold;
}
.strategy-none {
    color: #6c6c6c;
}
.strategy-error {
    color: #e01b24;
}

/* Баннер проблемы вверху раздела «Диагностика». */
.banner-error {
    background-color: #fce8e6;
    color: #a51d2d;
    border: 1px solid #e01b24;
    border-radius: 6px;
    padding: 8px 10px;
    font-weight: bold;
}
/* Результат проверки обновлений под кнопкой. */
/* Время последней проверки — приглушённо, это не результат. */
.check-time {
    color: #6c6c6c;
    font-size: 90%;
}
.check-ok {
    color: #1e6b34;
    font-weight: bold;
}
.check-new {
    color: #b8600a;
    font-weight: bold;
}
.banner-info {
    background-color: #e8f1fb;
    color: #1c4f82;
    border: 1px solid #3584e4;
    border-radius: 6px;
    padding: 8px 10px;
}
.banner-ok {
    background-color: #e6f4ea;
    color: #1e6b34;
    border: 1px solid #26a269;
    border-radius: 6px;
    padding: 8px 10px;
}
"""


_DARK_BUTTON_CSS = """
button {
    background-image: none;
    background-color: #3b4047;
    color: #e8e8e8;
    border: 1px solid #5a616b;
    box-shadow: none;
}
button:hover {
    background-color: #454b53;
}
button:active {
    background-color: #505761;
}
button:disabled {
    opacity: 0.55;
}
button.tab-button.active {
    background-image: none;
    background-color: #3584e4;
    color: #ffffff;
    border: 1px solid #3584e4;
    font-weight: bold;
}
button.save-button {
    background-image: none;
    background-color: #2f6b45;
    color: #eaf6ee;
    border: 1px solid #4f9468;
}
button.save-button:hover {
    background-color: #377a50;
}
button.save-button:active {
    background-color: #2a5f3d;
}
"""
_dark_button_provider: Gtk.CssProvider | None = None
_font_provider: Gtk.CssProvider | None = None
_current_font_size: int = 0


def _is_dark_theme() -> bool:
    settings = Gtk.Settings.get_default()
    if settings is None:
        return False
    try:
        prefer = settings.get_property("gtk-application-prefer-dark-theme")
    except Exception:
        prefer = False
    if bool(prefer):
        return True
    try:
        name = (settings.get_property("gtk-theme-name") or "").lower()
    except Exception:
        name = ""
    return "dark" in name


def apply_ui_font_size(size: int) -> None:
    """Применить размер шрифта интерфейса (0 = системный)."""
    global _font_provider, _current_font_size
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    try:
        size = int(size)
    except (TypeError, ValueError):
        size = 0
    if size != 0 and (size < 9 or size > 24):
        size = 0
    _current_font_size = size

    if _font_provider is not None:
        Gtk.StyleContext.remove_provider_for_screen(screen, _font_provider)
        _font_provider = None
    if size <= 0:
        return
    # Заголовки разделов должны оставаться крупнее обычного текста и при
    # пользовательском размере шрифта: `* { font-size }` в этом же провайдере
    # перекрывал бы базовый .screen-title из _TAB_CSS.
    css = "\n".join(
        (
            f"* {{ font-size: {size}pt; }}",
            f".screen-title {{ font-size: {min(size + 3, 30)}pt; }}",
            f".card-title {{ font-size: {min(size + 1, 28)}pt; }}",
            f".section-title {{ font-size: {min(size + 1, 28)}pt; }}",
        )
    ).encode()
    _font_provider = Gtk.CssProvider()
    _font_provider.load_from_data(css)
    Gtk.StyleContext.add_provider_for_screen(
        screen, _font_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2
    )


def _install_tab_css() -> None:
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(_TAB_CSS.encode())
    Gtk.StyleContext.add_provider_for_screen(
        screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )

    global _dark_button_provider
    if _dark_button_provider is None:
        _dark_button_provider = Gtk.CssProvider()
        _dark_button_provider.load_from_data(_DARK_BUTTON_CSS.encode())

    def apply_dark(*_args) -> None:
        Gtk.StyleContext.remove_provider_for_screen(screen, _dark_button_provider)
        if _is_dark_theme():
            Gtk.StyleContext.add_provider_for_screen(
                screen, _dark_button_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
            )

    apply_dark()
    settings = Gtk.Settings.get_default()
    if settings is not None:
        for prop in ("gtk-application-prefer-dark-theme", "gtk-theme-name"):
            try:
                settings.connect(f"notify::{prop}", apply_dark)
            except Exception:
                pass


class NetFixWindow(Gtk.ApplicationWindow):
    def __init__(self, app) -> None:
        super().__init__(
            application=app,
            title=self._window_title(0),
            default_width=800,
            default_height=560,
        )
        self.app = app
        self._restoring = False
        _install_tab_css()
        self.notebook = Gtk.Notebook()
        self.screens: dict[str, object] = {}

        screen_classes = [
            StatusScreen,
            SetupScreen,
            DoctorScreen,
            DomainsScreen,
            HostlistScreen,
            DnsScreen,
            SiteCheckScreen,
            SettingsScreen,
            LogsScreen,
            HelpScreen,
        ]
        for (key, label), screen_class in zip(PAGES, screen_classes):
            screen = screen_class(app)
            self.screens[key] = screen
            tab = Gtk.Label(label=label)
            self.notebook.append_page(screen.box, tab)

        self.statusbar = Gtk.Statusbar()
        self.statusbar.set_hexpand(True)

        self.notebook.set_show_tabs(False)
        self.notebook.set_scrollable(False)

        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.scrolled.set_hexpand(True)
        self.scrolled.set_vexpand(True)
        self.scrolled.add(self.notebook)

        # Кнопки разделов — закреплены в шапке (не скроллятся с контентом).
        self.tab_bar = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=4,
            margin_top=4,
            margin_bottom=4,
            margin_left=4,
            margin_right=4,
        )
        self._tab_buttons: dict[str, Gtk.Button] = {}
        for index, (key, label) in enumerate(PAGES):
            btn = Gtk.Button(label=label)
            btn.get_style_context().add_class("tab-button")
            btn.connect("clicked", lambda _b, i=index: self.notebook.set_current_page(i))
            self._tab_buttons[key] = btn
            self.tab_bar.pack_start(btn, False, False, 0)
        self.notebook.connect("switch-page", lambda _nb, _p, i: self._activate_tab(i))
        self._activate_tab(0)

        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        main_box.pack_start(self.tab_bar, False, False, 0)
        main_box.pack_start(self.scrolled, True, True, 0)
        main_box.pack_start(self.statusbar, False, False, 0)
        self.add(main_box)
        # Поведение: минимизируется (type hint NORMAL даёт кнопку minimize),
        # закрытие скрывает в трей, а не убивает приложение (см. delete-event).
        self.set_type_hint(Gdk.WindowTypeHint.NORMAL)
        self.set_deletable(True)
        self.set_resizable(True)
        # Обычное окно: не «поверх всех». Раньше здесь стоял keep_above=True,
        # из-за чего панель либо висела над другими приложениями, либо
        # оказывалась за ними при разворачивании из трея.
        self.set_keep_above(False)
        # Запоминаем намерение: у GTK3 нет get_keep_above, а тестам и
        # диагностике полезно знать, что окно обычное.
        self.keep_above = False
        self.set_focus_on_map(True)
        self.connect("delete-event", self._on_delete_event)
        self.connect("window-state-event", self._on_window_state_event)
        self.show_all()

    def _on_delete_event(self, _widget, _event) -> bool:
        # Закрытие (X) прячет окно, трей остаётся живым.
        self.hide()
        return True

    def _on_window_state_event(self, _widget, event) -> bool:
        # Минимизация — скрываем окно в трей.
        state = event.get_state()
        if state is None:
            # GTK3: у EventWindowState get_state() — None; флаги в new_window_state.
            state = getattr(event, "new_window_state", None)
        if isinstance(state, tuple):
            state_mask = state[0] if state else 0
        else:
            state_mask = state
        if state_mask is None:
            return False
        if state_mask & Gdk.WindowState.ICONIFIED:
            # Не скрываем, если сейчас восстанавливаем окно из трея.
            if self._restoring:
                return True
            self.hide()
            return True
        return False

    def _end_restoring(self) -> bool:
        self._restoring = False
        return False

    def restore_from_tray(self) -> None:
        """Восстановить окно из трея: принудительно показать + снять ICONIFIED.

        Гоночные ICONIFIED события, приходящие после восстановления (~2 сек),
        игнорируются — иначе окно перестаёт разворачиваться повторно.
        """

        self._restoring = True
        GLib.timeout_add(2000, self._end_restoring)
        self.set_visible(True)
        self.deiconify()
        self.show_all()
        # Поднять окно поверх остальных только в момент показа из трея,
        # а дальше вести себя как обычное окно (клик по другому приложению
        # спокойно уводит LinFix назад).
        self.present()
        self._raise_once()

    def _raise_once(self) -> bool:
        """Однократно поднять окно и отдать фокус, не включая keep_above."""

        window = self.get_window()
        if window is not None:
            try:
                window.focus(Gdk.CURRENT_TIME)
            except Exception:
                pass
        self.present()
        return False

    def _window_title(self, index: int) -> str:
        """«LinFix v0.4.4 — Статус»: версия видна всегда, раздел — текущий."""

        section = PAGES[index][1] if 0 <= index < len(PAGES) else ""
        base = _("LinFix v{version}").format(version=__version__)
        return f"{base} — {section}" if section else base

    def set_page(self, key: str) -> None:
        for index, (name, _label) in enumerate(PAGES):
            if name == key:
                self.notebook.set_current_page(index)
                break

    def _activate_tab(self, index: int) -> None:
        for btn in self._tab_buttons.values():
            btn.get_style_context().remove_class("active")
        if 0 <= index < len(PAGES):
            key = PAGES[index][0]
            btn = self._tab_buttons.get(key)
            if btn is not None:
                btn.get_style_context().add_class("active")
                # Фокус следует за активной вкладкой, чтобы рамка фокуса
                # не подсвечивала соседний раздел.
                btn.grab_focus()
            self.set_title(self._window_title(index))
            screen = self.screens.get(key)
            hook = getattr(screen, "on_shown", None)
            if callable(hook):
                hook()
            # При смене раздела возвращаем содержимое наверх: иначе страница
            # остаётся на той же прокрутке, и кажется, что контент «пропал».
            self.scroll_to_top()

    def scroll_to_top(self) -> None:
        """Прокрутить содержимое раздела в начало."""

        def reset() -> bool:
            adjustment = self.scrolled.get_vadjustment()
            if adjustment is not None:
                adjustment.set_value(adjustment.get_lower())
            return False

        # После смены страницы GTK заново считает размер — ждём кадр.
        GLib.idle_add(reset)
        GLib.timeout_add(60, reset)
