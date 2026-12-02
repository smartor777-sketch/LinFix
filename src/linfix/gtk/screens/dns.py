"""Раздел DNS: safe A1 custom DNS for Zapret-only LinFix checks."""

from __future__ import annotations

from gi.repository import Gtk

from ... import api, dns
from ..i18n import _
from ..worker import run_in_thread
from . import common


class DnsScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.box = common.screen_box(_("DNS"), spacing=8)

        self.hint = common.label(
            _(
                "A1: custom DNS применяется только к собственным проверкам LinFix "
                "для доменов из списка Zapret. Системный DNS Linux, nfqws2, mdig, "
                "systemd-resolved, NetworkManager и TgWsProxy не меняются."
            ),
            wrap=True,
            css_class="hint-italic",
        )
        common.pack(self.box, self.hint)

        self.provider_combo = Gtk.ComboBoxText()
        self.provider_combo.set_hexpand(False)
        self.provider_combo.set_halign(Gtk.Align.START)
        self.provider_combo.set_size_request(360, -1)
        self.provider_combo.append(dns.SYSTEM_PROVIDER, _("Системный DNS (не менять)"))
        for provider in dns.KNOWN_PROVIDERS:
            self.provider_combo.append(provider.id, provider.name)
        self.provider_combo.append(dns.CUSTOM_PROVIDER, _("Свой DNS-сервер (IPv4/IPv6)"))
        self.provider_combo.set_active_id(dns.SYSTEM_PROVIDER)
        self.provider_combo.connect("changed", lambda *_: self._update_custom_sensitivity())
        common.pack(self.box, self.provider_combo)

        self.provider_info = common.label("", wrap=True)
        common.pack(self.box, self.provider_info)

        self.custom_entry = common.entry()
        self.custom_entry.set_placeholder_text(_("DNS-серверы IPv4/IPv6 через пробел/запятую/новую строку"))
        self.custom_entry.set_hexpand(False)
        self.custom_entry.set_halign(Gtk.Align.START)
        self.custom_entry.set_size_request(420, -1)
        common.pack(self.box, self.custom_entry)

        self.scope_label = common.label(
            _("Область: только Zapret-listed domains; TgWsProxy/CF-прокси исключены; системный DNS не меняется."),
            wrap=True,
        )
        common.pack(self.box, self.scope_label)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, margin_top=4)
        self.save_button = common.button(_("Сохранить DNS"), lambda _: self.save(), css_class="save-button")
        self.test_button = common.button(_("Проверить только Zapret-список"), lambda _: self.test_zapret_only())
        common.pack(buttons, self.save_button)
        common.pack(buttons, self.test_button)
        common.pack(self.box, buttons)

        self.status = common.label("", wrap=True)
        common.pack(self.box, self.status)

        self._update_custom_sensitivity()
        self.load()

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

    def save(self) -> None:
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
                    return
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
            return
        try:
            from ...config import load_config
            self.app.cfg = load_config()
        except Exception:
            pass
        common.toast(self.app, _("DNS-настройки сохранены"))
        self.status.set_text(_("Сохранено. Системный DNS не менялся."))

    def test_zapret_only(self) -> None:
        self.test_button.set_sensitive(False)

        def job():
            return api.zapret_dns_preflight(self.app.cfg)

        def done(result) -> None:
            self.test_button.set_sensitive(True)
            code, payload = result
            if code != api.EXIT_OK or payload.get("ok") is False:
                common.message(self.app, str(payload.get("error") or _("Ошибка DNS-проверки")))
                return
            lines = [
                _("Zapret-only DNS: {ok}/{total}").format(ok=payload.get("ok_count", 0), total=payload.get("total", 0)),
                _("system_dns_changed=false, nfqws2_changed=false, tgwsproxy_changed=false"),
            ]
            for item in list(payload.get("results") or [])[:10]:
                addresses = ",".join(str(a) for a in item.get("addresses") or [])
                lines.append(f"{'OK' if item.get('ok') else 'FAIL'} {item.get('domain')} {addresses}")
            self.status.set_text("\n".join(lines))

        def failed(exc: Exception) -> None:
            self.test_button.set_sensitive(True)
            common.message(self.app, _("Ошибка DNS-проверки: {err}").format(err=exc))

        run_in_thread(job, on_done=done, on_error=failed)
