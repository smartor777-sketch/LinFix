# LinFix

**LinFix — Linux-панель настройки и диагностики сетевого доступа.**

Поставил `.deb`, открыл окно, нажал «Далее». Внутри — управляемая связка **zapret2 / nfqws2** + **TgWsProxy** + **DNS** (проверка, per-site `nfqws2 + mdig`, и отдельная смена системного DNS).

Одно окно (GTK3) + CLI + `linfix-helper`, иконка в трее.

---

## Быстрый старт

```bash
# Debian/Ubuntu и др. .deb-системы
sudo apt install ./linfix_X_all.deb      # или: sudo dpkg -i linfix_X_all.deb && sudo apt -f install
# polkit/pkexec спрашивает пароль только для привилегированных шагов
linfix-gui        # GTK-интерфейс   (или кнопка в меню приложений)
linfix status     # CLI
linfix --version  # -> linfix (текущая версия)
```

Из исходников (без `.deb`): `PYTHONPATH=src python3 -m linfix.cli …`, `PYTHONPATH=src python3 -m linfix.gtk.main`, `pip install .`.

---

## Разделы окна

**Статус · Мастер настройки · Диагностика · TgWsProxy · Zapret · DNS · Сайты · Настройки · Логи · Справка.**

- **Мастер настройки** — 5 шагов «Далее»: проверка системы → `zapret2` из GitHub → `TgWsProxy` из GitHub → CF-домены → автозапуск. Пароль только для привилегированных шагов (`pkexec`).
- **Статус** — служба, `nfqws2`, `qnum`/`fwmark`, hostlist, TgWsProxy, порт/Telegram-ссылка.
- **Диагностика** — два режима: **Диагностика Telegram** (DC, порты, DNS/DoH, медиа, MTProto через прокси, история прогонов) и **Подбор стратегий (desync)** (`blockcheck2`, 3 шага, проверка H2-телом 256 КБ, таблица найденных, «Применить выбранную» с backup), `apply_strategy`.
- **DNS** — `check_provider`, `dns_protocol plain|dot|doh`, `provider` (`system`/`quad9`/`cloudflare`/`google`/`custom`...), `scope=zapret_only`, no silent; **Тестирование** + **Custom DNS routing**.
- **TgWsProxy / Zapret** — списки доменов, hostlist, CF-домены, restart/stop.
- **Настройки** — Zapret2/TgWsProxy start-stop, `Очистить логи`, копирование proxy-ссылки, guard, шрифт.

---

## Скриншоты

Актуальные скриншоты разделов (v1.0.16). Нажмите на изображение, чтобы открыть его в полном размере. Значения секретов прокси на скриншотах скрыты.

### Статус

[![Статус](docs/screenshots/status.png)](docs/screenshots/status.png)

### Мастер настройки

[![Мастер настройки](docs/screenshots/setup.png)](docs/screenshots/setup.png)

### Диагностика

**Диагностика Telegram**

[![Диагностика Telegram](docs/screenshots/doctor.png)](docs/screenshots/doctor.png)

**Подбор стратегий (desync)**

[![Диагностика — Подбор стратегий](docs/screenshots/doctor-strategy.png)](docs/screenshots/doctor-strategy.png)

### TgWsProxy

**Ротация**

[![TgWsProxy](docs/screenshots/domains.png)](docs/screenshots/domains.png)

**Запомнить CF домен**

[![TgWsProxy — Запомнить CF домен](docs/screenshots/domains-memory.png)](docs/screenshots/domains-memory.png)

### Zapret

[![Zapret](docs/screenshots/hostlist.png)](docs/screenshots/hostlist.png)

### DNS

**Тестирование**

[![DNS](docs/screenshots/dns.png)](docs/screenshots/dns.png)

**Custom DNS routing**

[![DNS — Custom DNS routing](docs/screenshots/dns-routing.png)](docs/screenshots/dns-routing.png)

### Сайты

[![Сайты](docs/screenshots/sitecheck.png)](docs/screenshots/sitecheck.png)

### Настройки

[![Настройки](docs/screenshots/settings.png)](docs/screenshots/settings.png)

### Логи

[![Логи](docs/screenshots/logs.png)](docs/screenshots/logs.png)

### Справка

[![Справка](docs/screenshots/help.png)](docs/screenshots/help.png)

---

## DNS

### `nfqws2 + mdig` (Zapret-only, per-site, `nfqws2 system DNS not changed`)
- **nfqws2** `--filter-l7=dns`, `udp sport 53 → NFQUEUE` (`80-dns-intercept`, `nftables`), `VERDICT_PASS`, reinject; **nfqws2 не меняет system DNS**, `nfqws2_changed` отдельно; plain **UDP-53 source-port-53**, **не** DoT/DoH; `nftables_changed` отдельно.
- **mdig** (zapret2 `/opt/zapret2/mdig/mdig`, `mdig_wrapper`, `linfix-mdig-wrapper`): `--dns-make-query`/`--dns-parse-query`, `@server`, arbitrary domain list, cap, no raw DNS saved, no secrets, **no silent**; резолвит список → per-site **ipset** (`zapret-ip.txt`, `zapret-ip6.txt`, `zapret-hosts.txt`), **не** все приложения.
- **`nfqws2 + mdig` apply** (`nfqws2_mdig_apply` + `nfqws2_mdig_apply_helper` + `linfix-helper`/`pkexec`): `nfqws2_changed=true` только после реального apply + verify + smoke + rollback; `explicit_confirm`; root/helper; dry-run first; `apply_all=false`, `scope=zapret_only`, `nfqws2 system DNS not changed`. **Readiness/dry-run делаются «под капотом».**
- **`check_provider`** — `ok`, `dns_server`, `tested_dns_server`, `dns_protocol`, `tested_domain`, `addresses`, `timing_ms`, no fallback, no raw persisted; **system**-провайдер → `system_dns_provider`, `system_dns_server_ip`, `system_dns_resolved_upstream`.

### Custom DNS routing + «Сохранить свой DNS»
- custom-DNS (`provider=custom`, IPv4/IPv6 не из списка): проверка синтаксиса + **реальный A/AAAA** + `mdig`, **no silent system-DNS fallback**, `nfqws2`/system DNS **не меняются**; сохраняется `provider=custom`, `custom_servers`, `scope=zapret_only`, `apply_all=false`, **`custom_last_check`** (имя/IP + дата/время проверки), сохраняется после выхода/перезагрузки.
- **«Проверить и сохранить свой DNS»** (+пояснение, поле custom только при выборе) — только при `custom`.
- **«Системный DNS»** в Тестировании → **актуальный провайдер + IP** (`nameserver`, `resolvectl`, `FallbackDNS`...).

### app→X (system DNS → X, Design-1, **отдельная явная кнопка**, `systemd-resolved`/`nmcli`)
**`apply_system_dns_x` + `apply_system_dns_x_rollback` + `linfix-helper` + `pkexec` + GTK.** Меняет **системный DNS ОС-wide** на **один сторонний `X`** — отдельно от `nfqws2`. 

- **`X` = `quad9`→`9.9.9.9` (MVP; меняется в меню), `cloudflare`→`1.1.1.1`, `google`, `custom`, ...** (`X` сторонний; `system`→X нельзя; `system` не в routing-меню). 
- **`check_provider(X)` сначала** (+ Тестирование `DNS → Тестирование`). 
- **`explicit` подтверждение; красное предупреждение; nothing applied по умолчанию; `apply_all=false`; не route-all; `system_dns_changed=true`.** 
- **no silent fallback / custom→system / no silent downgrade**; **`nfqws2 system DNS not changed`.** 
- **`system_dns_now` + `message` «системный DNS изменён + на что (имя + IP)» + `verified_x`.** 
- **`_run_ok` + verify `nameserver==X`/`upstream==X`/app→X + app-resolve + stub `127.0.0.53`.** 
- **systemd-resolved/nmcli-путь:** `resolvectl dns/domain`, `DNS=X`, `~.`, `ignore-auto-dns`, `DNSStubListener`, **`FallbackDNS=` (no silent)**, `nmcli con mod/up/reload`, `reload`, stub `127.0.0.53`, **symlink-safe**; **NetworkManager**; **ifupdown** `nameserver X`+`dns-nameservers X`; plain; dhcpcd/netplan/resolvconf. 
- **Backup ДО изменения** (`/var/lib/linfix/backups/system-dns-x`, `resolv.conf`, `stub-resolv.conf`, `resolved.conf`, `interfaces`, snapshot; `/tmp/stage5-backup`) + **Restore on error** + **rollback-кнопка**; **«нечего/невозможно откатить» в окне**. `system_dns_changed` honest. 
- **no raw DNS/secrets; no arbitrary shell; nothing applied silently.** 

### «Очистить логи»
**только TgWsProxy `proxy.log` + `.1`**, не zapret2/systemd/journal; сообщает, что удалено.

---

## Системные требования

- **Linux**, **Python ≥ 3.10**, **GTK3** (`python3-gi`, `gir1.2-gtk-3.0`; опц. `gir1.2-ayatanaappindicator3-0.1`). 
- **`.deb` Debian-based**; **`systemd`**, **`pkexec`**, **`nftables`**, `curl`, `ca-certificates`, `git`, `python3-httpx`, `python3-h2`, `python3-certifi`, `python3-cryptography`, `python3`. 
- **`nfqws2` + `zapret2`** (`/opt/zapret2`, ставится мастером; `nfqws2`, `qnum`, `fwmark`, `lua`, `nftables`; `nfqws2 system DNS not changed`). 
- **`mdig`** (zapret2). **`nft`.** **`dig`** (когда доступен; иначе `mdig`/pure-python). **`nmcli`/`resolvectl`/`systemd-resolved`, ifupdown, `dhcpcd`, `netplan`, `resolvconf`, `NetworkManager`** — опц. под DNS-manager. **root/`pkexec`.** 

---

## Безопасность (инварианты)

**nothing applied by default; `apply_all=false`; `scope=zapret_only`; `nfqws2 system DNS not changed`; `nfqws2_changed`/`system_dns_changed`/`nftables_changed`/`mdig_changed` honest; `explicit_confirm`; backup + rollback; no silent system-DNS fallback / custom→system / no silent downgrade; no raw DNS saved; no secrets; no arbitrary shell; `system_dns_changed` vs `nfqws2_changed`.** app→X (system DNS) отдельно и явно. 

---

## Сборка `.deb`

```bash
sh packaging/build_deb.sh        # -> dist/linfix_X_all.deb
```

## CLI

`linfix status|doctor|domains|tgws|logs|updates|update|setup|net|youtube|guard|profile|uninstall`; `linfix-gui`; `linfix-helper`; `linfix-mdig-wrapper`.

## Лицензия

MIT.
