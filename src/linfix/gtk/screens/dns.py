"""Раздел DNS: safe custom DNS for Zapret-only LinFix checks."""

from __future__ import annotations

import time

from gi.repository import GLib, Gtk, Pango

from ... import api, dns
from ..i18n import _
from ..worker import run_in_thread
from . import common


class DnsScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.box = common.screen_box(_("Проверка DNS провайдеров"), spacing=8)

        self.hint = common.label(
            _(
                "Custom DNS применяется только к собственным проверкам LinFix "
                "для доменов из списка Zapret; это подраздел проверки DNS-провайдеров. "
                "Системный DNS Linux, nfqws2, mdig, systemd-resolved, NetworkManager и TgWsProxy не меняются."
            ),
            wrap=True,
            css_class="hint-italic",
        )

        # Two subsections switchable by wide buttons, like «Диагностика»:
        # Тестирование / Custom DNS routing.
        self.subsection_buttons = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=6, margin_bottom=8
        )
        self.subsection_buttons.set_homogeneous(True)
        self.subsection_buttons.set_hexpand(True)
        self.testing_mode_button = common.button(
            _("Тестирование"), lambda _: self.set_subsection("testing"), css_class="tab-button"
        )
        self.routing_mode_button = common.button(
            _("Custom DNS routing"), lambda _: self.set_subsection("routing"), css_class="tab-button"
        )
        for mode_button in (self.testing_mode_button, self.routing_mode_button):
            mode_button.set_hexpand(True)
            common.pack(self.subsection_buttons, mode_button)
        common.pack(self.box, self.subsection_buttons)

        self.stack = Gtk.Stack()
        self.stack.set_homogeneous(False)
        self.stack.set_hexpand(True)
        self.testing_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.routing_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        # ------------------------- Тестирование -------------------------
        # «Пояснения вверху раздела про тестовый режим» живут внутри подвкладки.
        common.pack(self.testing_box, self.hint)

        # DNS provider list (which provider to TEST / use for custom DNS checks).
        # Restored in «Тестирование»; custom DNS routing is a separate subsection.
        self._syncing_provider = False
        self.provider_combo = Gtk.ComboBoxText()
        self.provider_combo.set_hexpand(False)
        self.provider_combo.set_halign(Gtk.Align.START)
        self.provider_combo.set_size_request(360, -1)
        try:
            self.provider_combo.set_popup_fixed_width(True)
            self.provider_combo.set_wrap_width(1)
        except (AttributeError, TypeError):
            pass
        self.provider_combo.append(dns.SYSTEM_PROVIDER, _("Системный DNS"))
        for provider in dns.KNOWN_PROVIDERS:
            self.provider_combo.append(provider.id, provider.name)
        self.provider_combo.append(dns.CUSTOM_PROVIDER, _("Свой DNS-сервер (IPv4/IPv6)"))
        self.provider_combo.set_active_id(dns.SYSTEM_PROVIDER)
        self.provider_combo.connect("changed", self._sync_testing_provider)
        common.pack(self.testing_box, self.provider_combo)

        self.provider_info = common.label("", wrap=True)
        self.system_dns_info = common.label("", wrap=True)
        common.pack(self.testing_box, self.provider_info)
        common.pack(self.testing_box, self.system_dns_info)

        self.custom_entry = common.entry()
        self.custom_entry.set_placeholder_text(_("DNS-серверы IPv4/IPv6 через пробел/запятую/новую строку"))
        self.custom_entry.set_hexpand(False)
        self.custom_entry.set_halign(Gtk.Align.START)
        self.custom_entry.set_size_request(420, -1)
        common.pack(self.testing_box, self.custom_entry)
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, margin_top=4)
        self.test_button = common.button(_("Проверка DNS провайдера"), lambda _: self.test_zapret_only())
        common.pack(buttons, self.test_button)
        self.max_combo = Gtk.ComboBoxText()
        self.max_combo.set_hexpand(False)
        self.max_combo.set_halign(Gtk.Align.START)
        self.max_combo.set_size_request(120, -1)
        for value in ("5", "10", "20"):
            self.max_combo.append(value, _("макс. {n}").format(n=value))
        self.max_combo.set_active_id("20")
        common.pack(buttons, self.max_combo)
        common.pack(self.testing_box, buttons)

        # Prototype provider check on one explicit test target; not limited to Zapret.
        specific_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, margin_top=4)
        self.test_domain_entry = common.entry("example.com")
        self.test_domain_entry.set_placeholder_text(_("example.com / youtube.com / googlevideo.com / конкретный адрес"))
        self.test_domain_entry.set_hexpand(False)
        self.test_domain_entry.set_size_request(300, -1)
        self.protocol_combo = Gtk.ComboBoxText()
        self.protocol_combo.set_hexpand(False)
        self.protocol_combo.set_halign(Gtk.Align.START)
        self.protocol_combo.set_size_request(130, -1)
        self.protocol_combo.append("plain", _("plain DNS"))
        self.protocol_combo.append("dot", _("DoT"))
        self.protocol_combo.append("doh", _("DoH"))
        self.protocol_combo.set_active_id("plain")
        self.specific_test_button = common.button(_("Тестировать конкретный адрес"), lambda _: self.test_specific_target())
        common.pack(specific_row, self.test_domain_entry)
        common.pack(specific_row, self.protocol_combo)
        common.pack(specific_row, self.specific_test_button)
        common.pack(self.testing_box, specific_row)

        self.status = common.label("", wrap=True)
        common.pack(self.testing_box, self.status)

        # Неинтуитивные детали: отдельные ❓-popovers, как Guard/QUIC-off.
        self.help_title = common.label(_("Пояснения"), css_class="section-title")
        common.pack(self.testing_box, self.help_title)
        help_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        checked_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        checked_label = Gtk.Label(label=_("1) Что проверяется"), halign=Gtk.Align.START)
        self.checked_info_button = Gtk.Button(label="❓")
        self.checked_info_button.set_tooltip_text(_("Что проверяется?"))
        self.checked_info_popover = Gtk.Popover()
        self.checked_info_popover.set_relative_to(self.checked_info_button)
        checked_info_label = common.label(self._what_checked_text(), wrap=True)
        checked_info_label.set_max_width_chars(80)
        checked_info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        checked_info_box.set_margin_start(12)
        checked_info_box.set_margin_end(12)
        checked_info_box.set_margin_top(12)
        checked_info_box.set_margin_bottom(12)
        checked_info_box.pack_start(checked_info_label, False, False, 0)
        self.checked_info_popover.add(checked_info_box)
        checked_info_box.show_all()
        self.checked_info_button.connect("clicked", self._show_checked_info)
        checked_row.pack_start(checked_label, False, False, 0)
        checked_row.pack_start(self.checked_info_button, False, False, 0)
        common.pack(help_box, checked_row)

        fail_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        fail_label = Gtk.Label(label=_("2) Что значит FAIL в результате проверки"), halign=Gtk.Align.START)
        self.fail_info_button = Gtk.Button(label="❓")
        self.fail_info_button.set_tooltip_text(_("Что значит FAIL?"))
        self.fail_info_popover = Gtk.Popover()
        self.fail_info_popover.set_relative_to(self.fail_info_button)
        fail_info_label = common.label(self._fail_text(), wrap=True)
        fail_info_label.set_max_width_chars(80)
        fail_info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        fail_info_box.set_margin_start(12)
        fail_info_box.set_margin_end(12)
        fail_info_box.set_margin_top(12)
        fail_info_box.set_margin_bottom(12)
        fail_info_box.pack_start(fail_info_label, False, False, 0)
        self.fail_info_popover.add(fail_info_box)
        fail_info_box.show_all()
        self.fail_info_button.connect("clicked", self._show_fail_info)
        fail_row.pack_start(fail_label, False, False, 0)
        fail_row.pack_start(self.fail_info_button, False, False, 0)
        common.pack(help_box, fail_row)

        protocol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        protocol_label = Gtk.Label(label=_("3) Что такое plain DNS, DoT и DoH"), halign=Gtk.Align.START)
        self.protocol_info_button = Gtk.Button(label="❓")
        self.protocol_info_button.set_tooltip_text(_("Что такое plain DNS, DoT и DoH?"))
        self.protocol_info_popover = Gtk.Popover()
        self.protocol_info_popover.set_relative_to(self.protocol_info_button)
        protocol_info_label = Gtk.Label()
        protocol_info_label.set_xalign(0.0)
        protocol_info_label.set_yalign(0.0)
        protocol_info_label.set_line_wrap(True)
        protocol_info_label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        protocol_info_label.set_width_chars(0)
        protocol_info_label.set_max_width_chars(72)
        protocol_info_label.set_hexpand(True)
        protocol_info_label.set_halign(Gtk.Align.FILL)
        protocol_info_label.set_selectable(False)
        protocol_info_label.set_can_focus(False)
        protocol_info_label.set_name("dns-protocol-help-label")
        protocol_info_label.set_state_flags(Gtk.StateFlags.NORMAL, True)
        protocol_info_label.set_markup(_markdown_to_pango(self._dns_protocols_text()))
        protocol_info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        protocol_info_box.set_margin_start(12)
        protocol_info_box.set_margin_end(12)
        protocol_info_box.set_margin_top(12)
        protocol_info_box.set_margin_bottom(12)
        protocol_info_box.set_size_request(560, -1)
        protocol_info_box.pack_start(protocol_info_label, True, True, 0)
        protocol_info_scrolled = Gtk.ScrolledWindow()
        protocol_info_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.ALWAYS)
        protocol_info_scrolled.set_shadow_type(Gtk.ShadowType.NONE)
        protocol_info_scrolled.set_can_focus(False)
        protocol_info_scrolled.set_overlay_scrolling(False)
        protocol_info_scrolled.set_name("dns-protocol-help-scroll")
        protocol_info_scrolled.set_min_content_width(580)
        protocol_info_scrolled.set_max_content_width(680)
        protocol_info_scrolled.set_min_content_height(320)
        protocol_info_scrolled.set_max_content_height(420)
        protocol_info_scrolled.set_size_request(600, 360)
        protocol_info_scrolled.add(protocol_info_box)
        self.protocol_info_popover.set_size_request(640, 420)
        self.protocol_info_popover.add(protocol_info_scrolled)
        protocol_info_scrolled.show_all()
        self.protocol_info_button.connect("clicked", self._show_protocol_info)
        protocol_row.pack_start(protocol_label, False, False, 0)
        protocol_row.pack_start(self.protocol_info_button, False, False, 0)
        common.pack(help_box, protocol_row)

        provider_list_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        provider_list_label = Gtk.Label(label=_("Информация о провайдерах DNS"), halign=Gtk.Align.START)
        self.provider_list_info_button = Gtk.Button(label="❓")
        self.provider_list_info_button.set_tooltip_text(_("Информация о провайдерах DNS"))
        self.provider_list_info_popover = Gtk.Popover()
        self.provider_list_info_popover.set_relative_to(self.provider_list_info_button)
        provider_list_label_widget = Gtk.Label()
        provider_list_label_widget.set_xalign(0.0)
        provider_list_label_widget.set_yalign(0.0)
        provider_list_label_widget.set_line_wrap(True)
        provider_list_label_widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        provider_list_label_widget.set_width_chars(0)
        provider_list_label_widget.set_max_width_chars(72)
        provider_list_label_widget.set_hexpand(True)
        provider_list_label_widget.set_halign(Gtk.Align.FILL)
        provider_list_label_widget.set_selectable(False)
        provider_list_label_widget.set_can_focus(False)
        provider_list_label_widget.set_name("dns-provider-list-help-label")
        provider_list_label_widget.set_markup(_markdown_to_pango(self._dns_providers_text()))
        provider_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        provider_list_box.set_margin_start(12)
        provider_list_box.set_margin_end(12)
        provider_list_box.set_margin_top(12)
        provider_list_box.set_margin_bottom(12)
        provider_list_box.set_size_request(560, -1)
        provider_list_box.pack_start(provider_list_label_widget, True, True, 0)
        provider_list_scrolled = Gtk.ScrolledWindow()
        provider_list_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.ALWAYS)
        provider_list_scrolled.set_shadow_type(Gtk.ShadowType.NONE)
        provider_list_scrolled.set_overlay_scrolling(False)
        provider_list_scrolled.set_name("dns-provider-list-help-scroll")
        provider_list_scrolled.set_min_content_width(580)
        provider_list_scrolled.set_max_content_width(680)
        provider_list_scrolled.set_min_content_height(320)
        provider_list_scrolled.set_max_content_height(420)
        provider_list_scrolled.set_size_request(600, 360)
        provider_list_scrolled.add(provider_list_box)
        self.provider_list_info_popover.set_size_request(640, 420)
        self.provider_list_info_popover.add(provider_list_scrolled)
        provider_list_scrolled.show_all()
        self.provider_list_info_button.connect("clicked", self._show_provider_list_info)
        provider_list_row.pack_start(provider_list_label, False, False, 0)
        provider_list_row.pack_start(self.provider_list_info_button, False, False, 0)
        common.pack(help_box, provider_list_row)

        common.pack(self.testing_box, help_box)

        # --------------------- Custom DNS routing ---------------------
        # Custom DNS routing — что это, честный scope.
        common.pack(
            self.routing_box,
            common.label(
                _(
                    "Custom DNS routing. "
                    "Выберите DNS-сервис: сначала проверяйте его в «DNS» → «Тестирование»; "
                    "выбор сохраняется для LinFix (`scope=zapret_only`), `nfqws2 system DNS not changed`, `apply_all=false`, no silent fallback. "
                    "Отдельная кнопка app→X меняет системный DNS ОС-wide (`system_dns_changed`) только с явным подтверждением."
                ),
                wrap=True,
                css_class="hint-italic",
            ),
        )


                # ⚠️ Красное предупреждение: риски + обязательная проверка в «DNS → Тестирование».
        self.routing_risk_label = common.label("", wrap=True)
        self.routing_risk_label.set_markup(
            "<span foreground=\"red\"><b>"
            + _("⚠️ Опасно: изменение системного DNS. "
                "DNS-сервисы перед установкой в качестве системных ОБЯЗАТЕЛЬНО проверяйте в разделе «DNS» → «Тестирование». "
                "Если Вы не уверены, что это необходимо сделать, то не делайте! "
                "app→X меняет системный DNS ОС-wide (не nfqws2), не отменяет риски; без подтверждения ничего не применяется; есть backup/rollback; no silent.")
            + "</b></span>"
        )
        self.routing_risk_label.get_style_context().add_class("banner-error")
        common.pack(self.routing_box, self.routing_risk_label)

# DNS provider list is available here too (not only in «Тестирование»).
        # Separate widget because GTK cannot parent one widget twice; selection
        # is synchronized with `provider_combo`.
        self.routing_provider_combo = Gtk.ComboBoxText()
        self.routing_provider_combo.set_hexpand(False)
        self.routing_provider_combo.set_halign(Gtk.Align.START)
        self.routing_provider_combo.set_size_request(360, -1)
        try:
            self.routing_provider_combo.set_popup_fixed_width(True)
            self.routing_provider_combo.set_wrap_width(1)
        except (AttributeError, TypeError):
            pass
        # `system` здесь не нужен: нельзя менять DNS сам на себя; app→X требует сторонний X. (`provider_combo`-тестирование `system` сохранён.)
        for provider in dns.KNOWN_PROVIDERS:
            self.routing_provider_combo.append(provider.id, provider.name)
        self.routing_provider_combo.append(dns.CUSTOM_PROVIDER, _("Свой DNS-сервер (IPv4/IPv6)"))
        self.routing_provider_combo.set_active_id("quad9")  # MVP app→X default
        self.routing_provider_combo.connect("changed", self._sync_routing_provider)
        common.pack(self.routing_box, self.routing_provider_combo)

        # Custom DNS not from provider list: check syntactically + that it
        # actually answers, then SAVE to LinFix config.  No system DNS change;
        # no silent system-DNS fallback; routing errors are shown with copy.
        # Custom DNS-сервер не из списка провайдеров (IPv4/IPv6, через пробел/запятую/новую строку).
        # Поле появляется ТОЛЬКО при выборе «Свой DNS-сервер»; стоит МЕЖДУ dropdown и Save.
        self.routing_custom_entry = common.entry()
        self.routing_custom_entry.set_placeholder_text(_("Свой DNS-сервер(ы) IPv4/IPv6 не из списка"))
        self.routing_custom_entry.set_hexpand(False)
        self.routing_custom_entry.set_halign(Gtk.Align.START)
        self.routing_custom_entry.set_size_request(420, -1)
        self.routing_custom_entry.set_visible(False)  # только при выборе custom
        common.pack(self.routing_box, self.routing_custom_entry)

        self.save_custom_button = common.button(_("Проверить и сохранить свой DNS"), lambda _: self.save_custom_dns())
        self.save_custom_button.set_hexpand(False)
        self.save_custom_button.set_halign(Gtk.Align.START)
        self.save_custom_button.set_size_request(-1, -1)  # compact; no full-width
        # Save + пояснение ТОЛЬКО при выборе пользовательского DNS.
        self.save_custom_button.set_visible(False)
        common.pack(self.routing_box, self.save_custom_button)
        self.save_custom_explain = common.label(
            _("Сохранить свой DNS: проверяет IPv4/IPv6 и что сервер реально отвечает (custom, не из списка), "
               "затем сохраняет provider=custom в LinFix-конфиг; `nfqws2 system DNS not changed`, системный DNS НЕ меняется, no silent."),
            wrap=True,
        )
        self.save_custom_explain.set_visible(False)
        common.pack(self.routing_box, self.save_custom_explain)
        # после проверки+сохранения: название/IP + дата/время проверки; сохраняется (LinFix-конфиг) после выхода/перезагрузки.
        self.saved_custom_info = common.label("", wrap=True)
        self.saved_custom_info.set_visible(False)
        common.pack(self.routing_box, self.saved_custom_info)





        # stage-5-style app->X (system DNS -> one third-party X=9.9.9.9, MVP; NOT silent; NOT route-all;
        # NOT nfqws2 system DNS; backup+rollback; explicit confirm; needs root/helper). NOT stage-4.1 nfqws2.
        self.apply_system_dns_x_button = common.button(
            _("⚠️ Сменить системный DNS → X (app→X, подтверждение)"), lambda _: self.apply_system_dns_x(), css_class="dns-danger-pink"
        )
        self.apply_system_dns_x_button.set_hexpand(False)
        self.apply_system_dns_x_button.set_halign(Gtk.Align.START)
        common.pack(self.routing_box, self.apply_system_dns_x_button)
        # rollback app->X: restore previous system DNS from backup; NOT silent; explicit.
        self.apply_system_dns_x_rollback_button = common.button(
            _("↩️ Вернуть предыдущий системный DNS (backup)"), lambda _: self.apply_system_dns_x_rollback(), css_class="dns-danger-pink"
        )
        self.apply_system_dns_x_rollback_button.set_hexpand(False)
        self.apply_system_dns_x_rollback_button.set_halign(Gtk.Align.START)
        common.pack(self.routing_box, self.apply_system_dns_x_rollback_button)

        self.scope_label = common.label(
            _("Область: per-site Zapret-listed domains (`scope=zapret_only`); TgWsProxy/CF-прокси исключены; `nfqws2 system DNS not changed`; `apply_all=false`; системный DNS меняется ТОЛЬКО отдельной кнопкой app→X с явным подтверждением (`system_dns_changed`); не route-all."),
            wrap=True,
        )
        common.pack(self.routing_box, self.scope_label)

        # Bottom: Как работает кастомный DNS + ❓ popover (levels).
        routing_help_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4, margin_top=8)
        routing_help_label = Gtk.Label(label=_("Как работает кастомный DNS"), halign=Gtk.Align.START)
        self.routing_info_button = Gtk.Button(label="❓")
        self.routing_info_button.set_tooltip_text(_("Как работает кастомный DNS"))
        self.routing_info_popover = Gtk.Popover()
        self.routing_info_popover.set_relative_to(self.routing_info_button)
        routing_info_label = Gtk.Label()
        routing_info_label.set_xalign(0.0)
        routing_info_label.set_yalign(0.0)
        routing_info_label.set_line_wrap(True)
        routing_info_label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        routing_info_label.set_width_chars(0)
        routing_info_label.set_max_width_chars(72)
        routing_info_label.set_hexpand(True)
        routing_info_label.set_halign(Gtk.Align.FILL)
        routing_info_label.set_selectable(False)
        routing_info_label.set_can_focus(False)
        routing_info_label.set_name("dns-routing-help-label")
        routing_info_label.set_markup(_markdown_to_pango(self._dns_routing_text()))
        routing_info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        routing_info_box.set_margin_start(12)
        routing_info_box.set_margin_end(12)
        routing_info_box.set_margin_top(12)
        routing_info_box.set_margin_bottom(12)
        routing_info_box.set_size_request(560, -1)
        routing_info_box.pack_start(routing_info_label, True, True, 0)
        routing_info_scrolled = Gtk.ScrolledWindow()
        routing_info_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.ALWAYS)
        routing_info_scrolled.set_shadow_type(Gtk.ShadowType.NONE)
        routing_info_scrolled.set_overlay_scrolling(False)
        routing_info_scrolled.set_name("dns-routing-help-scroll")
        routing_info_scrolled.set_min_content_width(580)
        routing_info_scrolled.set_max_content_width(680)
        routing_info_scrolled.set_min_content_height(320)
        routing_info_scrolled.set_max_content_height(420)
        routing_info_scrolled.set_size_request(600, 360)
        routing_info_scrolled.add(routing_info_box)
        self.routing_info_popover.set_size_request(640, 420)
        self.routing_info_popover.add(routing_info_scrolled)
        routing_info_scrolled.show_all()
        self.routing_info_button.connect("clicked", self._show_routing_info)
        routing_help_row.pack_start(routing_help_label, False, False, 0)
        routing_help_row.pack_start(self.routing_info_button, False, False, 0)
        common.pack(self.routing_box, routing_help_row)

        self.stack.add_named(self.testing_box, "testing")
        self.stack.add_named(self.routing_box, "routing")
        common.pack(self.box, self.stack)

        self.subsection = "testing"
        self.stack.set_visible_child_name("testing")
        self.set_subsection("testing")

        self._update_custom_sensitivity()
        self.load()

    def apply_system_dns_x_rollback(self, _button=None) -> None:
        """Rollback app->X: restore previous system DNS from backup. NOT silent; explicit confirm."""
        title = _("↩️ Вернуть предыдущий системный DNS (backup)")
        dialog = Gtk.MessageDialog(
            transient_for=self.app.window, flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.NONE,
            text=_("Восстановить предыдущий системный DNS из backup (сохранённого перед app→X)?\n"
                   "resolv.conf / stub / resolved.conf / NetworkManager revert; no silent; `apply_all=false`; `nfqws2 system DNS not changed`. Нужны права."),
        )
        dialog.add_button(_("Отмена"), Gtk.ResponseType.CANCEL)
        dialog.add_button(_("Восстановить"), Gtk.ResponseType.APPLY)
        response = dialog.run(); dialog.destroy()
        if response != Gtk.ResponseType.APPLY:
            return

        def job():
            return api.apply_system_dns_x_rollback(explicit_confirm=True)

        def done(result) -> None:
            code, payload = result
            common.scrollable_message(self.app, _("Rollback системного DNS\n\n") + "\n".join(f"{k}: {v}" for k, v in sorted(payload.items())),
                                      title=title, message_type=Gtk.MessageType.INFO if payload.get("ok") else Gtk.MessageType.ERROR)

        def failed(exc: Exception) -> None:
            common.scrollable_message(self.app, _("Rollback ошибка: {err}").format(err=exc), title=title, message_type=Gtk.MessageType.ERROR)

        run_in_thread(job, on_done=done, on_error=failed)

    def apply_system_dns_x(self, _button=None) -> None:
        """Design-1 app->X (system DNS -> 9.9.9.9, MVP; not silent; backup+rollback; explicit)."""
        title = _("app→X: system DNS → 9.9.9.9")
        prompt = _(
            "Изменить СИСТЕМНЫЙ DNS ОС-wide на X=9.9.9.9 (Quad9)?\n\n"
            "Design-1 app→X only. NOT silent. NOT route-all. NOT nfqws2. "
            "`nfqws2 system DNS not changed`. `apply_all=false`.\n"
            "check_provider(X) сначала; backup; rollback при ошибке; `system_dns_changed` honest.\n"
            "Нужны права (root/pkexec-helper). Ничего не применяется без подтверждения."
        )
        dialog = Gtk.MessageDialog(
            transient_for=self.app.window,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text=prompt,
        )
        dialog.add_button(_("Отмена"), Gtk.ResponseType.CANCEL)
        dialog.add_button(_("Применить app→X"), Gtk.ResponseType.APPLY)
        response = dialog.run()
        dialog.destroy()
        if response != Gtk.ResponseType.APPLY:
            return

        def job():
            provider_id = self.routing_provider_combo.get_active_id() or "quad9"
            if provider_id in (dns.SYSTEM_PROVIDER, None, ""):
                provider_id = "quad9"  # app→X требует сторонний X; по умолчанию quad9 (9.9.9.9)
            custom_server = ""
            if provider_id == dns.CUSTOM_PROVIDER:
                custom_server = self.routing_custom_entry.get_text().strip() or self.custom_entry.get_text().strip()
            return api.apply_system_dns_x(
                provider_id=provider_id,
                test_domain="rutracker.org",
                protocol="plain",
                explicit_confirm=True,  # пользователь нажал кнопку + подтвердил
                apply_all=False,
                custom_server=custom_server,
            )

        def done(result) -> None:
            code, payload = result
            common.scrollable_message(
                self.app,
                _("app→X system DNS\n\n") + "\n".join(f"{k}: {v}" for k, v in sorted(payload.items())),
                title=title,
                message_type=Gtk.MessageType.INFO if payload.get("ok") else Gtk.MessageType.ERROR,
            )

        def failed(exc: Exception) -> None:
            common.scrollable_message(
                self.app, _("app→X ошибка: {err}").format(err=exc), title=title, message_type=Gtk.MessageType.ERROR
            )

        run_in_thread(job, on_done=done, on_error=failed)

    def set_subsection(self, mode: str) -> None:
        """Show only the selected DNS subsection (like «Диагностика» modes)."""

        if mode not in ("testing", "routing"):
            return
        self.subsection = mode
        self.stack.set_visible_child_name(mode)
        for name, button in (
            ("testing", self.testing_mode_button),
            ("routing", self.routing_mode_button),
        ):
            context = button.get_style_context()
            if name == mode:
                context.add_class("active")
            else:
                context.remove_class("active")

    def _sync_testing_provider(self, *_args) -> None:
        if self._syncing_provider:
            return
        active = self.provider_combo.get_active_id()
        self._syncing_provider = True
        try:
            if hasattr(self, "routing_provider_combo") and self.routing_provider_combo.get_active_id() != active:
                self.routing_provider_combo.set_active_id(active)
        finally:
            self._syncing_provider = False
        self._update_custom_sensitivity()

    def _sync_routing_provider(self, *_args) -> None:
        if self._syncing_provider:
            return
        active = self.routing_provider_combo.get_active_id()
        self._syncing_provider = True
        try:
            if self.provider_combo.get_active_id() != active:
                self.provider_combo.set_active_id(active)
        finally:
            self._syncing_provider = False
        is_custom = active == dns.CUSTOM_PROVIDER
        if hasattr(self, "routing_custom_entry"):
            self.routing_custom_entry.set_visible(is_custom)  # только при выборе custom
        if hasattr(self, "save_custom_button"):
            self.save_custom_button.set_visible(is_custom)  # Save ТОЛЬКО при выборе custom
        if hasattr(self, "save_custom_explain"):
            self.save_custom_explain.set_visible(is_custom)
        if hasattr(self, "saved_custom_info"):
            self._refresh_saved_custom_info(is_custom)
        self._update_custom_sensitivity()

    def _refresh_system_dns_info(self) -> None:
        """Показать текущий системный DNS-провайдер + его IP + характеристики (read-only, no secrets)."""
        if not hasattr(self, "system_dns_info"):
            return
        try:
            snap = dns.system_dns_snapshot()
            mgr = snap.get("manager", {}) or {}
            servers = snap.get("nameservers") or []
            resolved_dns = snap.get("resolved_dns", "") or ""
            lines = [
                _("Текущий системный DNS-провайдер: ") + str(mgr.get("mechanism", "?")),
                _("Системный DNS IP (nameserver): ") + (", ".join(servers) if servers else _("(явно не задан)")),
                _("resolvectl/resolved: ") + (resolved_dns.strip().replace("\n", "; ") or "—"),
                _("`nfqws2 system DNS not changed`; read-only; no silent fallback."),
            ]
            self.system_dns_info.set_text("\n".join(lines))
        except Exception as exc:
            self.system_dns_info.set_text(_("Не удалось прочитать системный DNS: {err}").format(err=exc))

    def _update_custom_sensitivity(self) -> None:
        provider_id = self.provider_combo.get_active_id() or dns.SYSTEM_PROVIDER
        self.custom_entry.set_sensitive(provider_id == dns.CUSTOM_PROVIDER)
        self.custom_entry.set_visible(provider_id == dns.CUSTOM_PROVIDER)  # строка кастомного DNS только при выборе custom
        provider = dns.provider_by_id(provider_id)
        if provider is None:
            if provider_id == dns.SYSTEM_PROVIDER:
                self.provider_info.set_text(_("Использовать текущий системный DNS без изменений."))
                self._refresh_system_dns_info()
            elif provider_id == dns.CUSTOM_PROVIDER:
                self.provider_info.set_text(_("Введите DNS-сервер(ы) IPv4/IPv6. Не используется raw-вывод/сохранение системного resolver."))
            else:
                self.provider_info.set_text("")
            return
        servers = ", ".join([*provider.ipv4, *provider.ipv6]) or "—"
        self.provider_info.set_text(
            _("IPv4/IPv6: {servers}\nDoT: {dot}\nDoH: {doh}\n{registration}\n{notes}").format(
                servers=servers,
                dot=provider.dot or "—",
                doh=provider.doh or "—",
                registration=provider.registration,
                notes=provider.notes,
            )
        )
        self._refresh_system_dns_info()

    def on_shown(self) -> None:
        self.load()

    def load(self) -> None:
        dns_cfg = getattr(self.app.cfg, "dns", None)
        if dns_cfg is None:
            return
        provider_id = dns.SYSTEM_PROVIDER if dns_cfg.mode != "custom" else dns_cfg.provider
        if provider_id not in {dns.SYSTEM_PROVIDER, dns.CUSTOM_PROVIDER, *(p.id for p in dns.KNOWN_PROVIDERS)}:
            provider_id = dns.CUSTOM_PROVIDER
        self.provider_combo.set_active_id(provider_id)
        self.custom_entry.set_text(" ".join(dns_cfg.custom_servers))
        self._update_custom_sensitivity()

    def save(self) -> bool:
        provider_id = self.provider_combo.get_active_id() or dns.SYSTEM_PROVIDER
        if provider_id == dns.SYSTEM_PROVIDER:
            changes = {"mode": "system", "provider": "cloudflare", "scope": "zapret_only", "apply_all": False}
        else:
            custom_servers: list[str] = []
            if provider_id == dns.CUSTOM_PROVIDER:
                try:
                    custom_servers = dns.parse_servers(self.custom_entry.get_text().replace("\n", " "))
                except ValueError as exc:
                    common.message(self.app, str(exc))
                    return False
                if not custom_servers:
                    common.message(self.app, _("Укажите хотя бы один DNS-сервер IPv4/IPv6; system-DNS fallback запрещён"))
                    return False
            changes = {
                "mode": "custom",
                "provider": provider_id,
                "custom_servers": custom_servers if provider_id == dns.CUSTOM_PROVIDER else [],
                "scope": "zapret_only",
                "apply_all": False,
            }
        code, payload = api.set_dns_config(changes)
        if code != api.EXIT_OK or payload.get("ok") is False:
            common.message(self.app, str(payload.get("error") or _("Ошибка сохранения DNS")))
            return False
        try:
            from ...config import load_config
            self.app.cfg = load_config()
        except Exception:
            pass
        common.toast(self.app, _("DNS-настройки сохранены"))
        self.status.set_text(_("Сохранено. Системный DNS не менялся."))
        return True

    def _what_checked_text(self) -> str:
        return _(
            "Кнопка «Проверка DNS провайдера» вызывает api.zapret_dns_preflight.\n\n"
            "Что проверяется:\n"
            "• текущий Zapret hostlist target; максимум 20 доменов; timeout 5 с;\n"
            "• DNS-резолвинг домена в хотя бы один валидный IPv4/IPv6 адрес;\n"
            "• A + AAAA; current system DNS или выбранный custom DNS;\n"
            "• custom DNS: `dig @server +short +time=5 +tries=1 +notcp hostname A/AAAA`; "
            "сначала первый DNS-сервер, затем следующий; no silent system-DNS fallback; `dig` требуется;\n"
            "• вывод сводки `Zapret-only DNS: ok/total`, `system_dns_changed=false`, `nfqws2_changed=false`, `tgwsproxy_changed=false`, первые 10 строк `OK/FAIL domain address…`.\n\n"
            "НЕ проверяется:\n"
            "• TLS/HTTP; `nfqws2`; Zapret-стратегия; TgWsProxy; Telegram end-to-end;\n"
            "• не меняется system DNS, nfqws2, mdig, systemd-resolved, NetworkManager, TgWsProxy.\n\n"
            "Фильтры: пустые домены, kws2/kws4, Telegram/CF-прокси, TgWsProxy CF-блок исключаются. "
            "Реальный nfqws2 по-прежнему использует системный DNS; этот режим не меняет nfqws2."
        )

    def _fail_text(self) -> str:
        return _(
            "`FAIL` для конкретного домена означает: не вернулся ни один валидный IPv4/IPv6 адрес (`A`/`AAAA`).\n\n"
            "Это НЕ обязательно значит:\n"
            "• сайт/Telegram заблокирован;\n"
            "• TLS/H2/`nfqws2`/Zapret-стратегия сломаны;\n"
            "• домен удалён.\n\n"
            "Возможные причины:\n"
            "• нет A/AAAA-записи;\n"
            "• домен существует только как DNS namespace/селектор, например `_domainkey.youtube.com` (DKIM), но не является сайтом;\n"
            "• `_domainkey` обычно не имеет A/AAAA; ключи DKIM лежат в `selector._domainkey.domain`;\n"
            "• custom DNS не ответил/не доступен; `dig` отсутствует; custom DNS no-answer;\n"
            "• system DNS/search domains/сеть недоступны.\n\n"
            "Важно для nfqws2 hostlist: если hostlist применяется по именам доменов, само имя может быть полезным даже без A/AAAA. "
            "`FAIL` относится только к DNS-preflight, не к end-to-end проверке. "
            "Общий `ok=true` в API не значит, что каждый домен OK: смотрите `ok_count` из `total`."
        )

    def _show_checked_info(self, _button=None) -> None:
        self.checked_info_popover.popup()

    def _show_fail_info(self, _button=None) -> None:
        self.fail_info_popover.popup()

    def _dns_protocols_text(self) -> str:
        # Packaged Markdown source; installed by deb as /usr/share/linfix/help.
        return dns.read_help_text("dns-protocols.md") or _(
            "plain DNS: обычный нешифрованный DNS, обычно UDP/TCP 53. "
            "DoT: DNS over TLS, TLS + TCP 853. DoH: DNS over HTTPS, RFC8484, HTTPS 443. "
            "DNSSEC отдельно проверяет аутентичность ответа. Ни один из режимов не меняет трафик приложений; nfqws2 не меняется."
        )

    def _show_protocol_info(self, _button=None) -> None:
        self.protocol_info_popover.popup()

    def _dns_providers_text(self) -> str:
        return dns.read_help_text("dns-providers.md") or _(
            "Cloudflare, Google, Quad9, AdGuard, OpenDNS, Yandex, Comss.one, Xbox DNS, WLRus, GeoHide, AstraCat, Dagami, NullsProxy; no system DNS changes."
        )

    def _show_provider_list_info(self, _button=None) -> None:
        self.provider_list_info_popover.popup()





    def save_custom_dns(self) -> None:
        """Validate + test + SAVE user custom DNS (not from provider list).

        Syntactically invalid custom DNS → copyable error window.  Non-working
        DNS / routing (save/apply) errors → copyable error window.  No silent
        system-DNS fallback; no system DNS/nfqws2/mdig change; nothing applied.
        """

        provider_id = self.provider_combo.get_active_id() or dns.SYSTEM_PROVIDER
        if provider_id != dns.CUSTOM_PROVIDER:
            common.error(
                self.app,
                _(
                    "Сохранение своего DNS: выберите «Свой DNS-сервер (IPv4/IPv6)». "
                    "Пользовательский DNS не из списка провайдеров сохраняется как provider=custom."
                ),
            )
            return

        raw = ""
        # читаем custom-поле подраздела Custom DNS routing (между dropdown и Save)
        if hasattr(self, "routing_custom_entry"):
            raw = self.routing_custom_entry.get_text().strip()
        if not raw:
            raw = self.custom_entry.get_text()
        raw = raw.strip()
        try:
            servers = dns.parse_servers(raw.replace("\n", " "))
        except ValueError as exc:
            common.error(
                self.app,
                _(
                    "Неправильно введённый пользовательский DNS: {err}\n"
                    "введённое (raw)={raw!r}; no silent system-DNS fallback; ничего не сохранено.\n\n"
                    "Нужен IPv4/IPv6 адрес. Очистите поле и введите ровно один сервер, напр. `1.1.1.1` (без пробелов/невидимых символов)."
                ).format(err=exc, raw=raw),
            )
            return
        if not servers:
            common.error(
                self.app,
                _(
                    "Неправильно введённый пользовательский DNS: пустой список. "
                    "Укажите хотя бы один IPv4/IPv6 DNS-сервер; system-DNS fallback запрещён; ничего не сохранено."
                ),
            )
            return

        # ⏳ notification: checking + saving custom DNS provider; ASYNC so the
        # hourglass actually renders during the (blocking) network check.
        servers = list(servers)
        self.save_custom_button.set_sensitive(False)
        self.save_custom_button.set_label(_("⏳ Проверка и сохранение…"))
        self.status.set_text(_("⏳ Проверяю {n} DNS-сервер(ов): {servers}…").format(n=len(servers), servers=", ".join(servers)))
        # Промежуточная строка на время проверки: модальное окно с «⏳»
        # заблокировало бы запуск фоновой проверки до нажатия OK.
        common.push_status(self.app, _("⏳ Проверка и сохранение DNS-провайдера…"))

        def restore_button() -> None:
            self.save_custom_button.set_sensitive(True)
            self.save_custom_button.set_label(_("Проверить и сохранить свой DNS"))

        def job():
            return self._check_custom_dns_servers(servers)

        def done(failed) -> None:
            restore_button()
            if failed:
                details = "\n".join(f"• {server}: {error}" for server, error in failed)
                common.error(
                    self.app,
                    _(
                        "Нерабочий пользовательский DNS / ошибка маршрутизации DNS:\n{details}\n\n"
                        "Не вернулся валидный IPv4/IPv6 (A/AAAA), DNS-сервер недоступен/нет маршрута/timeout; "
                        "no silent system-DNS fallback; ничего не сохранено; nfqws2/system DNS не изменены."
                    ).format(details=details),
                )
                return

            checked_at = time.strftime("%Y-%m-%d %H:%M %Z", time.localtime()).strip() or time.strftime("%Y-%m-%d %H:%M", time.localtime())
            custom_last_check = "; ".join(servers) + " · проверено " + checked_at
            changes = {
                "mode": "custom",
                "provider": dns.CUSTOM_PROVIDER,
                "custom_servers": list(servers),
                "scope": "zapret_only",
                "apply_all": False,
                "custom_last_check": custom_last_check,
            }
            try:
                code, payload = api.set_dns_config(changes)
            except Exception as exc:  # noqa: BLE001 — routing/save error window with copy
                common.error(
                    self.app,
                    _("Ошибка маршрутизации/сохранения custom DNS: {err}; nfqws2/system DNS не изменены").format(err=exc),
                )
                return
            if code != api.EXIT_OK or payload.get("ok") is False:
                common.error(
                    self.app,
                    _(
                        "Ошибка маршрутизации/сохранения custom DNS: {err}; "
                        "nfqws2/system DNS не изменены; config откатан backup/rollback если применимо"
                    ).format(err=payload.get("error") or _("неизвестная ошибка")),
                )
                return

            try:
                from ...config import load_config
                self.app.cfg = load_config()
            except Exception:
                pass
            common.toast(self.app, _("Свой DNS проверен и сохранён"))
            self._set_saved_custom_info(custom_last_check)
            self.status.set_text(
                _(
                    "Свой DNS проверен и сохранён: {servers}; system DNS/nfqws2 не менялись; apply_all=false."
                ).format(servers=", ".join(servers))
            )
            self._update_custom_sensitivity()

        def on_error(exc: Exception) -> None:
            restore_button()
            common.error(
                self.app,
                _("Ошибка маршрутизации/сохранения custom DNS: {err}; nfqws2/system DNS не изменены").format(err=exc),
            )

        run_in_thread(job, on_done=done, on_error=on_error)

    def _set_saved_custom_info(self, text: str) -> None:
        if hasattr(self, "saved_custom_info"):
            self.saved_custom_info.set_text(_("Сохранённый кастомный DNS: ") + text)
            self.saved_custom_info.set_visible(True)

    def _refresh_saved_custom_info(self, is_custom: bool) -> None:
        saved = ""
        try:
            saved = (self.app.cfg.dns.custom_last_check or "").strip()
        except Exception:
            saved = ""
        if not saved:
            try:
                saved = (self.app.cfg.dns.custom_last_check or "").strip()
            except Exception:
                saved = ""
        if is_custom and saved:
            self.saved_custom_info.set_text(_("Сохранённый кастомный DNS: ") + saved)
            self.saved_custom_info.set_visible(True)
        elif is_custom:
            self.saved_custom_info.set_visible(False)
        else:
            self.saved_custom_info.set_visible(False)

    def _status_async(self, text: str) -> None:
        """Потокобезопасно показать, что проверяется сейчас."""
        try:
            GLib.idle_add(self.status.set_text, text)
        except Exception:
            try:
                self.status.set_text(text)
            except Exception:
                pass

    def _check_custom_dns_servers(self, servers: list[str]) -> list[tuple[str, str]]:
        """Return list of (server, error) for non-working custom DNS servers."""

        failed: list[tuple[str, str]] = []
        total = len(servers)
        for index, server in enumerate(servers, 1):
            self._status_async(_("⏳ [{i}/{n}] проверяю {server}…").format(i=index, n=total, server=server))
            ok, error = self._test_custom_dns_server(server)
            if not ok:
                failed.append((server, error))
                self._status_async(_("❌ {server}: {error}").format(server=server, error=error))
            else:
                self._status_async(_("✅ {server}: сервер отвечает (A/AAAA, no silent fallback)").format(server=server))
        return failed

    def _test_custom_dns_server(self, server: str, timeout: float = 5.0) -> tuple[bool, str]:
        """Syntactic-validated IP server actually answers A/AAAA; no system fallback."""

        # 1) existing provider-check path (no system fallback inside check_provider)
        self._status_async(_("⏳ {server}: check_provider (проверка DNS-сервиса, A/AAAA, timeout)…").format(server=server))
        try:
            payload = dns.check_provider(
                dns.CUSTOM_PROVIDER,
                protocol="plain",
                test_domain="example.com",
                timeout=timeout,
                custom_servers=[server],
            )
            if payload.get("ok"):
                return True, ""
            first_error = str(payload.get("error") or "provider returned no valid A/AAAA")
        except Exception as exc:  # noqa: BLE001
            first_error = str(exc)

        # 2) our own raw mdig/raw-DNS checker against the SAME explicit server
        #    (not a system-DNS fallback; just a second checker).
        self._status_async(_("⏳ {server}: mdig raw-DNS (example.com A/AAAA, timeout)…").format(server=server))
        try:
            raw = dns.mdig_custom_resolve(["example.com"], server=server, timeout=timeout)
            if raw.get("ok"):
                return True, ""
            second_error = str(raw.get("error") or "mdig returned no valid A/AAAA")
        except Exception as exc:  # noqa: BLE001
            second_error = str(exc)

        return False, f"{first_error}; {second_error}"

    def _dns_routing_text(self) -> str:
        return dns.read_help_text("dns-routing.md") or _(
            "Custom DNS выбирает DNS-сервис; сначала проверяйте в «DNS» → «Тестирование». "
            "`scope=zapret_only`, `nfqws2 system DNS not changed`, `apply_all=false`, no silent. "
            "Сменить системный DNS → X отдельно с явным подтверждением (`system_dns_changed`), backup/rollback."
        )

    def _show_routing_info(self, _button=None) -> None:
        self.routing_info_popover.popup()

    def test_specific_target(self) -> None:
        try:
            if not self.save():
                return
        except Exception as exc:  # noqa: BLE001
            common.message(self.app, _("Ошибка сохранения DNS перед проверкой: {err}").format(err=exc))
            return
        test_domain = self.test_domain_entry.get_text().strip() or "example.com"
        protocol = self.protocol_combo.get_active_id() or "plain"
        provider_id = self.app.cfg.dns.provider if self.app.cfg.dns.mode == "custom" else dns.SYSTEM_PROVIDER
        self.specific_test_button.set_sensitive(False)
        self.status.set_text(_("⏳ Идёт проверка работы DNS…"))

        def job():
            return api.dns_provider_check(
                self.app.cfg,
                provider_id=provider_id,
                protocol=protocol,
                test_domain=test_domain,
            )

        def done(result) -> None:
            self.specific_test_button.set_sensitive(True)
            code, payload = result
            if code != api.EXIT_OK or payload.get("ok") is False:
                common.message(self.app, str(payload.get("error") or _("Ошибка DNS-проверки")))
                return
            addresses = ", ".join(str(a) for a in payload.get("addresses") or [])
            self.status.set_text(
                _("OK {domain} [DNS={server}, {protocol}, {ms} ms] {addresses}").format(
                    domain=payload.get("tested_domain"),
                    server=payload.get("dns_server"),
                    protocol=payload.get("dns_protocol"),
                    ms=payload.get("timing_ms"),
                    addresses=addresses,
                )
            )

        def failed(exc: Exception) -> None:
            self.specific_test_button.set_sensitive(True)
            common.message(self.app, _("Ошибка DNS-проверки: {err}").format(err=exc))

        run_in_thread(job, on_done=done, on_error=failed)

    def test_zapret_only(self) -> None:
        # Проверять текущий выбор UI, а не stale app.cfg; сохранить явно с теми же правилами.
        try:
            if not self.save():
                return
        except Exception as exc:  # noqa: BLE001 — показать реальную ошибку, не падать перед worker
            common.message(self.app, _("Ошибка сохранения DNS перед проверкой: {err}").format(err=exc))
            return
        self.test_button.set_sensitive(False)
        self.test_button.set_label(_("⏳ Идёт проверка работы DNS…"))
        self.status.set_text(_("⏳ Идёт проверка работы DNS…"))

        def job():
            return api.zapret_dns_preflight(self.app.cfg, limit=int(self.max_combo.get_active_id() or "20"))

        def restore_button() -> None:
            self.test_button.set_sensitive(True)
            self.test_button.set_label(_("Проверка DNS провайдера"))

        def done(result) -> None:
            restore_button()
            code, payload = result
            if code != api.EXIT_OK or payload.get("ok") is False:
                common.message(self.app, str(payload.get("error") or _("Ошибка DNS-проверки")))
                return
            tested_servers = ", ".join(str(x) for x in payload.get("tested_dns_servers") or payload.get("effective_servers") or []) or _("system DNS")
            lines = [
                _("Zapret-only DNS: {ok}/{total}").format(ok=payload.get("ok_count", 0), total=payload.get("total", 0)),
                _("system_dns_changed=false, nfqws2_changed=false, tgwsproxy_changed=false"),
                _("mode={mode}, provider={provider}, effective_servers={servers}").format(
                    mode=payload.get("dns_mode"),
                    provider=payload.get("dns_provider"),
                    servers=tested_servers,
                ),
                _("Тестирование выполнено для DNS-сервера(ов): {servers}").format(servers=tested_servers),
            ]
            for item in list(payload.get("results") or [])[:10]:
                addresses = ",".join(str(a) for a in item.get("addresses") or [])
                via = item.get("dns_server") or tested_servers
                lines.append(f"{'OK' if item.get('ok') else 'FAIL'} {item.get('domain')} {addresses} [DNS={via}]")
            self.status.set_text("\n".join(lines))

        def failed(exc: Exception) -> None:
            restore_button()
            common.message(self.app, _("Ошибка DNS-проверки: {err}").format(err=exc))


        run_in_thread(job, on_done=done, on_error=failed)


def _dump_payload(payload: dict) -> str:
    import json
    try:
        return json.dumps(payload, ensure_ascii=False, indent=2, default=str)[:6000]
    except Exception:  # noqa: BLE001
        return repr(payload)[:6000]






def _markdown_to_pango(text: str) -> str:
    """Small Markdown subset -> Pango markup (GTK3 has no full HTML renderer)."""

    import html
    import re

    output: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            output.append("")
            continue
        escaped = html.escape(line, quote=False)
        escaped = re.sub(r"`([^`]+)`", r"<tt>\1</tt>", escaped)
        escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
        if line.startswith("### "):
            output.append(f"<b>{html.escape(line[4:], quote=False)}</b>")
            continue
        if line.startswith("## "):
            output.append(f"<b>{html.escape(line[3:], quote=False)}</b>")
            continue
        if line.startswith("# "):
            output.append(f"<b><span size=\"large\">{html.escape(line[2:], quote=False)}</span></b>")
            continue
        if line.startswith("- "):
            output.append(f"• {escaped[2:]}")
            continue
        output.append(escaped)
    return "\n".join(output)
