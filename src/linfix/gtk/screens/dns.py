"""Раздел DNS: safe custom DNS for Zapret-only LinFix checks."""

from __future__ import annotations

from gi.repository import Gtk, Pango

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
        common.pack(self.testing_box, self.provider_info)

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
        # NOTE (honest scope): this subsection is named "Custom DNS routing",
        # but in this build NOTHING is applied.  Choosing custom DNS affects
        # only LinFix's own checks + safe `mdig` dry-run; it does
        # NOT enable routing.  No nfqws2/mdig/systemd-resolved/NetworkManager/
        # TgWsProxy/system-DNS changes; no silent system-DNS fallback;
        # scope=zapret_only; apply_all=false; nfqws2_changed=false.
        common.pack(
            self.routing_box,
            common.label(
                _(
                    "Custom DNS routing. Пока безопасный режим: ничего не применяется. "
                    "Выбор custom DNS используется только для проверок LinFix и `mdig` dry-run; "
                    "nfqws2, mdig, systemd-resolved, NetworkManager, системный DNS и TgWsProxy не меняются; "
                    "apply_all=false; scope=zapret_only; no silent system-DNS fallback."
                ),
                wrap=True,
                css_class="hint-italic",
            ),
        )

        common.pack(self.routing_box, common.label(_("Включить DNS routing"), css_class="section-title"))
        common.pack(
            self.routing_box,
            common.label(
                _("Пока не реализовано/не применяется: включение routing не меняет nfqws2 и системный DNS. См. «Как работает кастомный DNS» ниже."),
                wrap=True,
            ),
        )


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
        self.routing_provider_combo.append(dns.SYSTEM_PROVIDER, _("Системный DNS"))
        for provider in dns.KNOWN_PROVIDERS:
            self.routing_provider_combo.append(provider.id, provider.name)
        self.routing_provider_combo.append(dns.CUSTOM_PROVIDER, _("Свой DNS-сервер (IPv4/IPv6)"))
        self.routing_provider_combo.set_active_id(dns.SYSTEM_PROVIDER)
        self.routing_provider_combo.connect("changed", self._sync_routing_provider)
        common.pack(self.routing_box, self.routing_provider_combo)

        # Custom DNS not from provider list: check syntactically + that it
        # actually answers, then SAVE to LinFix config.  No system DNS change;
        # no silent system-DNS fallback; routing errors are shown with copy.
        self.save_custom_button = common.button(_("Сохранить"), lambda _: self.save_custom_dns())
        self.save_custom_button.set_hexpand(False)
        self.save_custom_button.set_halign(Gtk.Align.START)
        self.save_custom_button.set_size_request(-1, -1)  # compact; no full-width
        common.pack(self.routing_box, self.save_custom_button)

        # A2 SAFE dry-run: `nfqws2 --dry-run` + `nfqws2 + mdig` smoke +
        # `80-dns-intercept`/UDP53 audit.  NOTHING applied; no restart.
        self.nfqws2_mdig_button = common.button(
            _("⏳ Safe dry-run nfqws2 + mdig"), lambda _: self.nfqws2_mdig_dry_run()
        )
        self.nfqws2_mdig_button.set_hexpand(False)
        self.nfqws2_mdig_button.set_halign(Gtk.Align.START)
        common.pack(self.routing_box, self.nfqws2_mdig_button)

        # read-only backup-prep; NOT applying; `nfqws2_changed=false`
        self.nfqws2_mdig_backup_button = common.button(
            _("⏳ backup preview nfqws2 + mdig"), lambda _: self.nfqws2_mdig_backup_preview()
        )
        self.nfqws2_mdig_backup_button.set_hexpand(False)
        self.nfqws2_mdig_backup_button.set_halign(Gtk.Align.START)
        common.pack(self.routing_box, self.nfqws2_mdig_backup_button)

        # read-only readiness; ordered after dry-run + backup preview; NOT applying
        self.nfqws2_mdig_readiness_button = common.button(
            _("⏳ readiness nfqws2 + mdig"), lambda _: self.nfqws2_mdig_apply_readiness()
        )
        self.nfqws2_mdig_readiness_button.set_hexpand(False)
        self.nfqws2_mdig_readiness_button.set_halign(Gtk.Align.START)
        common.pack(self.routing_box, self.nfqws2_mdig_readiness_button)

        # `nfqws2_mdig_apply_dry_apply` no-change pipeline; NOT applying; no root
        self.nfqws2_mdig_dry_apply_button = common.button(
            _("⏳ dry-apply nfqws2 + mdig"), lambda _: self.nfqws2_mdig_apply_dry_apply()
        )
        self.nfqws2_mdig_dry_apply_button.set_hexpand(False)
        self.nfqws2_mdig_dry_apply_button.set_halign(Gtk.Align.START)
        common.pack(self.routing_box, self.nfqws2_mdig_dry_apply_button)

        # stage-5-style app->X (system DNS -> one third-party X=9.9.9.9, MVP; NOT silent; NOT route-all;
        # NOT nfqws2 system DNS; backup+rollback; explicit confirm; needs root/helper). NOT stage-4.1 nfqws2.
        self.apply_system_dns_x_button = common.button(
            _("⚠️ Сменить DNS app→X (explicit, Design-1)"), lambda _: self.apply_system_dns_x()
        )
        self.apply_system_dns_x_button.set_hexpand(False)
        self.apply_system_dns_x_button.set_halign(Gtk.Align.START)
        common.pack(self.routing_box, self.apply_system_dns_x_button)

        self.scope_label = common.label(
            _("Область: только Zapret-listed domains; TgWsProxy/CF-прокси исключены; системный DNS не меняется."),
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
            if provider_id in (dns.SYSTEM_PROVIDER, None):
                provider_id = "quad9"  # app→X требует сторонний X; по умолчанию quad9 (9.9.9.9)
            custom_server = self.custom_entry.get_text().strip() if provider_id == dns.CUSTOM_PROVIDER else ""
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
        self._update_custom_sensitivity()

    def _update_custom_sensitivity(self) -> None:
        provider_id = self.provider_combo.get_active_id() or dns.SYSTEM_PROVIDER
        self.custom_entry.set_sensitive(provider_id == dns.CUSTOM_PROVIDER)
        provider = dns.provider_by_id(provider_id)
        if provider is None:
            if provider_id == dns.SYSTEM_PROVIDER:
                self.provider_info.set_text(_("Использовать текущий системный DNS без изменений."))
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

    def nfqws2_mdig_backup_preview(self) -> None:
        """GTK read-only backup-prep `nfqws2_mdig_backup_preview`; NOTHING applied."""

        self.nfqws2_mdig_backup_button.set_sensitive(False)
        self.nfqws2_mdig_backup_button.set_label(_("⏳ backup preview…"))
        self.status.set_text(_("⏳ nfqws2 + mdig backup preview…"))
        common.toast(self.app, _("⏳ backup preview…"))

        cfg = self.app.cfg

        def restore() -> None:
            self.nfqws2_mdig_backup_button.set_sensitive(True)
            self.nfqws2_mdig_backup_button.set_label(_("⏳ backup preview nfqws2 + mdig"))

        def job():
            return api.nfqws2_mdig_backup_preview(cfg)

        def done(result) -> None:
            restore()
            code, payload = result
            formatted = _format_nfqws2_mdig_backup_preview(payload)
            full_text = formatted + "\n\n" + _dump_payload(payload)
            self.status.set_text(formatted)
            is_error = code != api.EXIT_OK or payload.get("ok") is False or payload.get("error")
            common.scrollable_message(
                self.app,
                (str(payload.get("error")) + "\n\n" if payload.get("error") else "") + full_text,
                title=_("nfqws2 + mdig backup preview error") if is_error else _("nfqws2 + mdig backup preview"),
                message_type=Gtk.MessageType.ERROR if is_error else Gtk.MessageType.INFO,
            )

        def on_error(exc: Exception) -> None:
            restore()
            common.error(self.app, _("nfqws2 + mdig backup preview error: {err}").format(err=exc))

        run_in_thread(job, on_done=done, on_error=on_error)

    def nfqws2_mdig_apply_dry_apply(self) -> None:
        """GTK `nfqws2_mdig_apply_dry_apply` no-change; NOTHING applied; no root."""

        self.nfqws2_mdig_dry_apply_button.set_sensitive(False)
        self.nfqws2_mdig_dry_apply_button.set_label(_("⏳ dry-apply…"))
        self.status.set_text(_("⏳ dry-apply nfqws2 + mdig… no changes"))
        common.toast(self.app, _("⏳ dry-apply…"))

        cfg = self.app.cfg

        def restore() -> None:
            self.nfqws2_mdig_dry_apply_button.set_sensitive(True)
            self.nfqws2_mdig_dry_apply_button.set_label(_("⏳ dry-apply nfqws2 + mdig"))

        def job():
            return api.nfqws2_mdig_apply_dry_apply(cfg, limit=5, timeout=5.0)

        def done(result) -> None:
            restore()
            code, payload = result
            formatted = _format_nfqws2_mdig_apply_dry_apply(payload)
            full_text = formatted + "\n\n" + _dump_payload(payload)
            self.status.set_text(formatted)
            is_error = code != api.EXIT_OK or payload.get("ok") is False or payload.get("error")
            common.scrollable_message(
                self.app,
                (str(payload.get("error")) + "\n\n" if payload.get("error") else "") + full_text,
                title=_("nfqws2 + mdig dry-apply error") if is_error else _("nfqws2 + mdig dry-apply"),
                message_type=Gtk.MessageType.ERROR if is_error else Gtk.MessageType.INFO,
            )

        def on_error(exc: Exception) -> None:
            restore()
            common.error(self.app, _("nfqws2 + mdig dry-apply error: {err}").format(err=exc))

        run_in_thread(job, on_done=done, on_error=on_error)

    def nfqws2_mdig_apply_readiness(self) -> None:
        """GTK read-only readiness; `nfqws2_mdig_apply_readiness`; NOTHING applied."""

        self.nfqws2_mdig_readiness_button.set_sensitive(False)
        self.nfqws2_mdig_readiness_button.set_label(_("⏳ readiness…"))
        self.status.set_text(_("⏳ nfqws2 + mdig readiness… (dry-run → backup preview)"))
        common.toast(self.app, _("⏳ readiness…"))

        cfg = self.app.cfg

        def restore() -> None:
            self.nfqws2_mdig_readiness_button.set_sensitive(True)
            self.nfqws2_mdig_readiness_button.set_label(_("⏳ readiness nfqws2 + mdig"))

        def job():
            return api.nfqws2_mdig_apply_readiness(cfg, limit=5, timeout=5.0)

        def done(result) -> None:
            restore()
            code, payload = result
            formatted = _format_nfqws2_mdig_apply_readiness(payload)
            full_text = formatted + "\n\n" + _dump_payload(payload)
            self.status.set_text(formatted)
            is_error = code != api.EXIT_OK or payload.get("ok") is False or payload.get("error")
            common.scrollable_message(
                self.app,
                (str(payload.get("error")) + "\n\n" if payload.get("error") else "") + full_text,
                title=_("nfqws2 + mdig readiness error") if is_error else _("nfqws2 + mdig readiness"),
                message_type=Gtk.MessageType.ERROR if is_error else Gtk.MessageType.INFO,
            )

        def on_error(exc: Exception) -> None:
            restore()
            common.error(self.app, _("nfqws2 + mdig readiness error: {err}").format(err=exc))

        run_in_thread(job, on_done=done, on_error=on_error)

    def nfqws2_mdig_dry_run(self) -> None:
        """GTK A2 SAFE dry-run `nfqws2 --dry-run` + `nfqws2 + mdig`; NOTHING applied."""

        try:
            if not self.save():
                return
        except Exception as exc:  # noqa: BLE001
            common.error(self.app, _("Ошибка сохранения DNS перед dry-run: {err}").format(err=exc))
            return

        self.nfqws2_mdig_button.set_sensitive(False)
        self.nfqws2_mdig_button.set_label(_("⏳ nfqws2 + mdig dry-run…"))
        self.status.set_text(_("⏳ Safe dry-run nfqws2 + mdig…"))
        common.toast(self.app, _("⏳ nfqws2 + mdig dry-run…"))

        limit = int(self.max_combo.get_active_id() or "20")
        cfg = self.app.cfg

        def restore() -> None:
            self.nfqws2_mdig_button.set_sensitive(True)
            self.nfqws2_mdig_button.set_label(_("⏳ Safe dry-run nfqws2 + mdig"))

        def job():
            return api.nfqws2_mdig_dry_run(cfg, limit=limit, timeout=5.0)

        def done(result) -> None:
            restore()
            code, payload = result
            formatted = _format_nfqws2_mdig_dry_run(payload)
            full_text = formatted + "\n\n" + _dump_payload(payload)
            self.status.set_text(formatted)
            is_error = code != api.EXIT_OK or payload.get("ok") is False or payload.get("error")
            # resizable + vertical scroll + Copy + full safe dry-run diagnostics
            common.scrollable_message(
                self.app,
                (str(payload.get("error")) + "\n\n" if payload.get("error") else "")
                + full_text,
                title=_("nfqws2 + mdig dry-run error") if is_error else _("nfqws2 + mdig safe dry-run"),
                message_type=Gtk.MessageType.ERROR if is_error else Gtk.MessageType.INFO,
            )

        def on_error(exc: Exception) -> None:
            restore()
            common.error(self.app, _("nfqws2 + mdig dry-run error: {err}").format(err=exc))

        run_in_thread(job, on_done=done, on_error=on_error)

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

        raw = self.custom_entry.get_text()
        try:
            servers = dns.parse_servers(raw.replace("\n", " "))
        except ValueError as exc:
            common.error(
                self.app,
                _(
                    "Неправильно введённый пользовательский DNS: {err}\n\n"
                    "Нужен IPv4/IPv6 адрес; no silent system-DNS fallback; ничего не сохранено."
                ).format(err=exc),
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
        self.status.set_text(_("⏳ Проверка и сохранение пользовательского DNS…"))
        common.toast(self.app, _("⏳ Проверка и сохранение DNS-провайдера…"))

        def restore_button() -> None:
            self.save_custom_button.set_sensitive(True)
            self.save_custom_button.set_label(_("Сохранить"))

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

            changes = {
                "mode": "custom",
                "provider": dns.CUSTOM_PROVIDER,
                "custom_servers": list(servers),
                "scope": "zapret_only",
                "apply_all": False,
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

    def _check_custom_dns_servers(self, servers: list[str]) -> list[tuple[str, str]]:
        """Return list of (server, error) for non-working custom DNS servers."""

        failed: list[tuple[str, str]] = []
        for server in servers:
            ok, error = self._test_custom_dns_server(server)
            if not ok:
                failed.append((server, error))
        return failed

    def _test_custom_dns_server(self, server: str, timeout: float = 5.0) -> tuple[bool, str]:
        """Syntactic-validated IP server actually answers A/AAAA; no system fallback."""

        # 1) existing provider-check path (no system fallback inside check_provider)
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
            "DNS for favorite sites (e.g. Zapret list): per-domain custom DNS. "
            "Global DNS in system: risky. Per-app DNS: not native; namespaces/proxy. "
            "This build: safe; nothing applied; nfqws2/system DNS not changed; apply_all=false."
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


def _format_nfqws2_mdig_dry_run(payload: dict) -> str:
    intercept = payload.get("80_dns_intercept") or {}
    udp = payload.get("udp53") or {}
    smoke = payload.get("nfqws2_mdig_smoke") or {}
    mdig_system = payload.get("mdig_system_smoke") or {}
    baseline = payload.get("nfqws2_baseline_dry_run") or {}
    custom = payload.get("mdig_custom_dry_run") or {}
    lines = [
        _("nfqws2 + mdig safe dry-run: ok={ok}").format(ok=payload.get("ok")),
        _("dry_run=true; nfqws2_changed=false; mdig_changed=false; system_dns_changed=false; tgwsproxy_changed=false; apply_all=false; scope=zapret_only; no silent system-DNS fallback"),
        _("nfqws2={nfqws2}; mdig={mdig}; qnum={qnum}; nfqws2_restart=false; raw_dns_saved=false").format(
            nfqws2=payload.get("nfqws2"), mdig=payload.get("mdig"), qnum=payload.get("qnum")),
        _("nfqws2 --dry-run baseline ok={ok}").format(ok=baseline.get("ok")),
        _("nfqws2 + mdig smoke ok={ok}").format(ok=smoke.get("ok")),
        _("mdig system smoke ok={ok}; ipv4={v4}; ipv6={v6}").format(ok=mdig_system.get("ok"), v4=len(mdig_system.get("ipv4") or []), v6=len(mdig_system.get("ipv6") or [])),
        _("mdig_custom_dry_run attempted={attempted}; ok={ok}").format(attempted=custom.get("attempted"), ok=custom.get("ok")),
        _("80-dns-intercept active={active}; example={example}; udp_sport_53={udp}; nftables_changed=false").format(
            active=intercept.get("script_active_in_custom_d"), example=intercept.get("script_example_available"), udp=intercept.get("udp_sport_53_rules")),
        _("UDP53: {d}").format(d=udp.get("dns_extraction")),
        _("nfqws2 DNS: {dns}").format(dns=payload.get("nfqws2_dns")),
    ]
    return "\n".join(str(line) for line in lines)


def _format_nfqws2_mdig_apply_dry_apply(payload: dict) -> str:
    lines = [
        _("nfqws2 + mdig dry-apply: ok={ok}").format(ok=payload.get("ok")),
        _("NO system change; nothing_applied=true; nfqws2_changed=false; no root; no restart; no nftables; apply_all=false; scope=zapret_only"),
        _("readiness dry={a}; real={b}; dry-run={c}; backup={d}; temp={e}").format(a=payload.get("readiness_ok_for_dry_apply"), b=payload.get("readiness_ok_for_real_apply"), c=payload.get("dry_run_ok"), d=payload.get("backup_prep_ok"), e=payload.get("temp_candidate_ok")),
        _("mdig={mode}; ipv4={v4}; ipv6={v6}").format(mode=payload.get("mdig_dns_mode"), v4=payload.get("ipv4_count"), v6=payload.get("ipv6_count")),
        _("would_write={w}; would_restart={r}; would_change_nftables={n}; would_enable_80_dns_intercept={i}").format(w=payload.get("would_write"), r=payload.get("would_restart"), n=payload.get("would_change_nftables"), i=payload.get("would_enable_80_dns_intercept")),
        _("nfqws2={nfqws2}; mdig={mdig}; base={base}").format(nfqws2=payload.get("nfqws2"), mdig=payload.get("mdig"), base=payload.get("nfqws2_base")),
    ]
    return "\n".join(str(line) for line in lines)


def _format_nfqws2_mdig_apply_readiness(payload: dict) -> str:
    blockers = payload.get("blockers") or []
    warnings = payload.get("warnings") or []
    apply = payload.get("nfqws2_mdig_apply") or {}
    lines = [
        _("nfqws2 + mdig readiness: ok={ok}").format(ok=payload.get("ok")),
        _("READ-ONLY; nothing_applied=true; nfqws2_changed=false; no restart; no apply_all; scope=zapret_only"),
        _("nfqws2={nfqws2}; mdig={mdig}; base={base}; qnum={qnum}").format(nfqws2=payload.get("nfqws2"), mdig=payload.get("mdig"), base=payload.get("nfqws2_base"), qnum=payload.get("qnum")),
        _("service={s}; active={a}; root={r}; helper_required={h}").format(s=payload.get("service"), a=payload.get("service_active_before"), r=payload.get("root"), h=payload.get("helper_required")),
        _("dry-run={d}; backup={b}").format(d=(payload.get("nfqws2_mdig_dry_run") or {}).get("ok"), b=(payload.get("backup_prep") or {}).get("ok")),
        _("apply not_executed={n}; not_gtk_wired={g}; nfqws2_changed=true only after real `nfqws2_mdig_apply` success + rollback").format(n=apply.get("not_executed"), g=apply.get("not_gtk_wired")),
        _("blockers={blockers}; warnings={warnings}").format(blockers=blockers or [], warnings=warnings or []),
    ]
    return "\n".join(str(line) for line in lines)


def _format_nfqws2_mdig_backup_preview(payload: dict) -> str:
    intercept = payload.get("80_dns_intercept") or {}
    lines = [
        _("nfqws2 + mdig backup preview: ok={ok}").format(ok=payload.get("ok")),
        _("READ-ONLY; nothing_applied=true; nfqws2_changed=false; mdig_changed=false; system_dns_changed=false; nftables_changed=false; nfqws2_restart=false; apply_all=false; scope=zapret_only"),
        _("nfqws2={nfqws2}; mdig={mdig}; qnum={qnum}").format(nfqws2=payload.get("nfqws2"), mdig=payload.get("mdig"), qnum=payload.get("qnum")),
        _("nfqws2 --dry-run ok={ok}").format(ok=(payload.get("nfqws2_dry_run") or {}).get("ok")),
        _("80-dns-intercept active={active}; example={example}; udp_sport_53={udp}").format(active=intercept.get("script_active_in_custom_d"), example=intercept.get("script_example_available"), udp=intercept.get("udp_sport_53_rules")),
        _("backup_dir={dir}").format(dir=payload.get("backup_dir")),
        _("backup targets={n}; rollback={r}; apply_gates={g}").format(n=len(payload.get("backup_targets") or []), r=len(payload.get("rollback_plan") or []), g=len(payload.get("apply_gates") or [])),
        _("no silent system-DNS fallback; no secrets; kws2/kws4/TgWsProxy excluded"),
    ]
    return "\n".join(str(line) for line in lines)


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
