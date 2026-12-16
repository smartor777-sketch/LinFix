"""Сборочные функции и базовые виджеты для экранов LinFix (M6)."""

from __future__ import annotations

from typing import Callable

from gi.repository import Gdk, Gtk, Pango

from ..i18n import _


def label(text: str, wrap: bool = False, css_class: str | None = None) -> Gtk.Label:
    result = Gtk.Label(label=text)
    result.set_xalign(0.0)
    result.set_yalign(0.5)
    if wrap:
        result.set_line_wrap(True)
        result.set_max_width_chars(60)
    if css_class:
        result.get_style_context().add_class(css_class)
    return result


def pack(box: Gtk.Box, child: Gtk.Widget) -> None:
    box.pack_start(child, False, False, 0)


def pack_expand(box: Gtk.Box, child: Gtk.Widget) -> None:
    box.pack_start(child, True, True, 0)


def button(text: str, handler: Callable[[object], None], css_class: str | None = None) -> Gtk.Button:
    result = Gtk.Button(label=text)
    if css_class:
        result.get_style_context().add_class(css_class)
    result.connect("clicked", handler)
    return result


def entry(text: str = "") -> Gtk.Entry:
    result = Gtk.Entry()
    result.set_text(text)
    return result


def switch(active: bool = False) -> Gtk.Switch:
    result = Gtk.Switch()
    result.set_active(active)
    result.set_halign(Gtk.Align.START)
    result.set_valign(Gtk.Align.CENTER)
    result.set_size_request(38, 20)
    return result


class Card(Gtk.Box):
    """Карточка: заголовок + строки «ключ — значение»."""

    def __init__(self, title: str) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.set_hexpand(True)
        self.get_style_context().add_class("card")
        self.title_label = label(title, css_class="card-title")
        self.pack_start(self.title_label, False, False, 0)
        self.rows: dict[str, Gtk.Label] = {}

    def add(self, key: str, text: str) -> Gtk.Label:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.set_hexpand(True)
        key_label = label(text)
        value = label("—")
        value.set_hexpand(True)
        row.pack_start(key_label, False, False, 0)
        row.pack_start(value, True, True, 0)
        self.pack_start(row, False, False, 0)
        self.rows[key] = value
        return value

    def set(self, key: str, text: str) -> None:
        self.rows[key].set_text(text or "—")


def status_label(status: str) -> Gtk.Label:
    colors = {"pass": "green", "warn": "yellow", "fail": "red"}
    color = colors.get(status, "gray")
    result = label(status.upper())
    result.get_style_context().add_class("status-label")
    result.get_style_context().add_class(color)
    return result


def scrolled(child: Gtk.Widget) -> Gtk.ScrolledWindow:
    result = Gtk.ScrolledWindow()
    result.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    result.add(child)
    return result


def table_from_store(
    store: Gtk.ListStore,
    columns: list[str],
    tree: Gtk.TreeView | None = None,
    *,
    tooltip_column: int | None = None,
) -> Gtk.TreeView:
    """Таблица из ListStore.

    Длинный текст переносится на следующую строку внутри ячейки (а не
    обрезается «…»): иначе важные детали (стратегии, подсказки) теряются.
    Ширина переноса обновляется вместе с шириной колонки, высота строки
    растёт автоматически.
    """

    tree = tree or Gtk.TreeView(model=store)
    tree.set_fixed_height_mode(False)
    for index, column_title in enumerate(columns):
        renderer = Gtk.CellRendererText()
        renderer.set_property("wrap-mode", Pango.WrapMode.WORD_CHAR)
        renderer.set_property("wrap-width", 120)
        # Небольшой горизонтальный отступ, чтобы текст не лип к левому краю
        # ячейки. Вертикальный — без лишнего: при переносе строки он иначе
        # раздувает таблицу.
        renderer.set_property("xpad", 6)
        renderer.set_property("ypad", 4)
        column = Gtk.TreeViewColumn(column_title, renderer, text=index)
        column.set_expand(True)
        column.set_min_width(0)
        column.set_resizable(True)
        # Перенос должен совпадать с фактической шириной колонки, иначе
        # текст уйдёт за границу или будет переноситься слишком рано.
        def _sync_wrap(col, _pspec, cell=renderer) -> None:
            cell.props.wrap_width = max(col.get_width() - 12, 60)

        column.connect("notify::width", _sync_wrap)
        tree.append_column(column)
    if tooltip_column is not None:
        tree.set_tooltip_column(tooltip_column)
    return tree


def push_status(app, text: str) -> None:
    """Только строка статуса внизу окна — для промежуточных/служебных сообщений."""

    if app.window is not None:
        app.window.statusbar.push(
            app.window.statusbar.get_context_id("linfix"),
            text,
        )


def toast(app, text: str) -> None:
    """Уведомление: строка статуса внизу + модальное окно с тем же текстом."""

    push_status(app, text)
    message(app, text)


#: Пороги, после которых сообщение показывается скроллируемым окном.
#: Длинные ошибки (напр. при подборе стратегии) не должны растягивать
#: диалог так, что кнопка «Копировать» уезжает за низ экрана.
MESSAGE_SCROLL_CHARS = 1000
MESSAGE_SCROLL_LINES = 16


def _is_long_message(text: str) -> bool:
    return len(text) > MESSAGE_SCROLL_CHARS or text.count("\n") + 1 > MESSAGE_SCROLL_LINES


def message(app, text: str, *, message_type: "Gtk.MessageType" = None) -> None:
    if app.window is None:
        return
    if message_type is None:
        message_type = Gtk.MessageType.INFO
    # Длинный текст: скроллируемое + resizable окно с видимой кнопкой
    # «Копировать» и копированием ПОЛНОГО текста (см. scrollable_message).
    if _is_long_message(text):
        scrollable_message(app, text, message_type=message_type)
        return
    dialog = Gtk.MessageDialog(
        transient_for=app.window,
        flags=Gtk.DialogFlags.MODAL,
        message_type=message_type,
        buttons=Gtk.ButtonsType.OK,
        text=text,
    )
    dialog.set_resizable(True)
    # Кнопка копирования доступна в любом сообщении/окне ошибки.
    dialog.add_button(_("Копировать"), Gtk.ResponseType.APPLY)
    copied = False
    while True:
        response = dialog.run()
        if response != Gtk.ResponseType.APPLY:
            break
        clipboard = Gtk.Clipboard.get_for_display(Gdk.Display.get_default(), Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(text, len(text.encode("utf-8")))
        copied = True
    dialog.destroy()
    if copied:
        push_status(app, _("Текст скопирован"))


def error(app, text: str) -> None:
    """Error window with a Copy-text button; never hides the error text."""

    message(app, text, message_type=Gtk.MessageType.ERROR)


def scrollable_message(app, text: str, *, title: str | None = None, message_type: "Gtk.MessageType" = None) -> None:
    """Resizable scrollable status/result window + Copy button + `common.toast`.

    `Gtk.Dialog` + `Gtk.ScrolledWindow(vertical=ALWAYS, no horizontal)`;
    `Gtk.Label` `WORD_CHAR` no selection blue; Copy copies FULL text.  (Gtk.Popover
    is not resizable/scrollable; `common.message` has no scroll; use this for
    long `nfqws2 + mdig` output.)
    """

    if app.window is None:
        return
    if message_type is None:
        message_type = Gtk.MessageType.INFO
    dialog = Gtk.Dialog(
        title=title or _("Результат"),
        transient_for=app.window,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.set_resizable(True)
    dialog.set_default_size(760, 520)
    label = Gtk.Label(label=text, xalign=0.0, yalign=0.0)
    label.set_line_wrap(True)
    label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    label.set_width_chars(0)
    label.set_hexpand(True)
    label.set_vexpand(True)
    label.set_selectable(False)
    label.set_can_focus(False)
    scrolled = Gtk.ScrolledWindow()
    scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.ALWAYS)
    scrolled.set_shadow_type(Gtk.ShadowType.NONE)
    scrolled.set_overlay_scrolling(False)
    scrolled.set_margin_start(12)
    scrolled.set_margin_end(12)
    scrolled.set_margin_top(12)
    scrolled.set_margin_bottom(12)
    scrolled.set_hexpand(True)
    scrolled.set_vexpand(True)
    scrolled.add(label)
    dialog.get_content_area().pack_start(scrolled, True, True, 0)
    dialog.add_button(_("OK"), Gtk.ResponseType.OK)
    dialog.add_button(_("Копировать"), Gtk.ResponseType.APPLY)
    scrolled.show_all()
    copied = False
    while True:
        response = dialog.run()
        if response != Gtk.ResponseType.APPLY:
            break
        clipboard = Gtk.Clipboard.get_for_display(Gdk.Display.get_default(), Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(text, len(text.encode("utf-8")))
        copied = True
    dialog.destroy()
    if copied:
        push_status(app, _("Текст скопирован"))


def screen_box(title: str, *children: Gtk.Widget, spacing: int = 12, margin: int = 16) -> Gtk.Box:
    result = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    result.set_margin_top(margin)
    result.set_margin_bottom(margin)
    result.set_margin_start(margin)
    result.set_margin_end(margin)
    if title:
        result.pack_start(label(title, css_class="screen-title"), False, False, 0)
    for child in children:
        result.pack_start(child, False, False, 0)
    return result
