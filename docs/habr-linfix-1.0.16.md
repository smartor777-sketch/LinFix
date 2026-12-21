# LinFix 1.0.16: Linux-панель для zapret2, TgWsProxy, DNS и подбора стратегий

**LinFix** — open-source GTK3 + CLI-оболочка для управляемой настройки и диагностики **zapret2 / nfqws2**, **TgWsProxy**, DNS, per-site правил и системных сервисов. Она не заменяет VPN и не добавляет новый обход, а управляет существующими компонентами прозрачно. Версия — **1.0.16**.

Исходники: [github.com/smartor777-sketch/LinFix](https://github.com/smartor777-sketch/LinFix). Лицензия — MIT. Скриншоты актуальны для **v1.0.16**; значения секретов прокси скрыты.

---

## Быстрый старт

### Установка `.deb`

Пакет называется **`linfix_1.0.16_all.deb`**; в checkout он лежит как `dist/linfix_1.0.16_all.deb`. Основные `.deb`-системы — Debian / Ubuntu / Linux Mint.

```bash
# Пакет скачан отдельно
sudo apt install ./linfix_1.0.16_all.deb

# Из checkout репозитория
sudo apt install ./dist/linfix_1.0.16_all.deb

# Альтернатива
sudo dpkg -i linfix_1.0.16_all.deb
sudo apt -f install

linfix-gui
linfix --version   # -> linfix 1.0.16
linfix status
```

Нужны Python ≥ 3.10, GTK3, `systemd`, `pkexec`, `nftables`. Для полной работы нужны `zapret2` + `nfqws2` + `mdig` + TgWsProxy; **Мастер настройки** умеет помочь установить компоненты. Для системного DNS могут пригодиться `systemd-resolved`, `nmcli`, `resolvectl`, NetworkManager, `ifupdown`, `dhcpcd`, `netplan`, `resolvconf`. Сборка из checkout: `make deb`. Из исходников без `.deb`: `PYTHONPATH=src python3 -m linfix.gtk.main` и `PYTHONPATH=src python3 -m linfix.cli status`.

### CLI basics

```bash
linfix --version
linfix status
linfix doctor
linfix logs --lines 100
linfix domains list
linfix domains update
linfix tgws status
linfix tgws link
linfix youtube status
linfix youtube check
linfix youtube test
linfix youtube test --profiles alt9,alt11,googlevideows
linfix youtube test --apply-best
linfix youtube alt9                   # или alt11
linfix youtube googlevideows
linfix youtube off
linfix setup
```

**Read-only:** `status`, `doctor`, `logs`, `domains list`, `tgws status`, `tgws link`, `youtube status`, `youtube check`. **Меняют состояние:** `domains update`, `setup`, `youtube test`, `youtube alt9`, `youtube alt11`, `youtube googlevideows`, `youtube off`, `youtube test --apply-best`. `youtube test` временно применяет профили, перезапускает zapret2 и восстанавливает исходный; `--apply-best` оставляет лучший. `--profiles` принимает список через запятую. Прочие команды — `linfix --help`.

---

## Модель безопасности

- **`nothing applied by default`.** Открытие раздела, `doctor`, `check_provider`, `mdig`, `check_site`, `blockcheck2`, логи, screenshots ничего не меняют. Изменения запускаются явно. **Мастер** выполняет шаги по «Далее»; автозапуск, установка, DNS, стратегии, `GooglevideoWS`, `apply_best`, `QUIC-off` не включаются молча.
- **Explicit confirmation.** Отдельное подтверждение требуется для стратегии; удаления домена; `CF` removal (для CF — **два вопроса**); `forget` / `reset` `CF memory`; app→X; app→X rollback; per-site `nfqws2 + mdig`; `apply_system_dns_x(explicit_confirm=true)`; `apply_system_dns_x_rollback(explicit_confirm=true)`; `nfqws2_mdig_apply(explicit_confirm=true)`; YouTube; `apply_best`; `QUIC-off`; MTU; service start / stop / restart.
- **Backup + rollback.** Перед изменениями сохраняется исходное состояние. `apply_strategy` копирует config в `.bak-linfix-apply`; on restart failure restore + restart. `verify_candidates`, YouTube tests restore original + restart. App→X сохраняет DNS backup до изменения, проверяет result где предусмотрено, пытается restore + restart + verify rollback при ошибке; explicit `apply_system_dns_x_rollback`. Per-site `nfqws2 + mdig`, custom DNS, `CF memory`, TgWsProxy config paths have backup / restore where implemented. Hostlist changes are atomic + pre-write backup + merge + dedup; foreign lines aren't overwritten. **Rollback нельзя заявлять, если backup отсутствует или restore failed.**
- **No silent.** Показываются `applied`, `nothing_applied`, `nothing applied`, `applied=false`, `changed`, `restarted`, `rolled_back`, `restored`, `rollback`, `backup`, `error`, `status`, `source`, `reason`, `profile`, `final_profile`, `best_profile`. `no silent`, `no silent restart`, `no silent backup`, `no silent apply`, `no silent custom→system`, `no silent FallbackDNS`, `no silent downgrade`.
- **Honest flags.** `system_dns_changed`, `nfqws2_changed`, `nftables_changed`, `mdig_changed`, `nfqws2_system_dns_changed`, `tgwsproxy_changed`. Per-site `nfqws2 + mdig` возвращает `nfqws2_changed`, `mdig_changed`, `nftables_changed`, `system_dns_changed`, `apply_all=false`, `scope=zapret_only`. `*_changed=true` только при реальном изменении; при ошибке — `false`, `rolled_back`, `nothing_applied`, `error`, если это соответствует фактическому результату, а не ложный success. **`nfqws2 system DNS not changed`.**
- **Scope.** `apply_all=false`, `scope=zapret_only`. Per-site `nfqws2 + mdig`, custom DNS, `mdig`, `ipset`, `hostlist`, SiteCheck, GooglevideoWS **не** route-all. Другие приложения, `TgWsProxy`, `CF-proxy`, `kws2`, `kws4`, `GameFilter`, `nft`, `nftables`, `fwmark`, `qnum`, `NFQUEUE`, Zapret-unlisted domains не добавляются молча. **app→X** — отдельное явно подтверждённое **OS-wide** изменение системного DNS.
- **No arbitrary shell.** `linfix-helper` принимает fixed allowlist actions; args + paths validated. No `shell=True`, `os.system`, `sudo bash`, arbitrary `.bat`, arbitrary shell commands, hooks, user-supplied scripts, Windows `wf-*`, `winws2`, Flowseal Windows `.bat`, `GameFilter`, templates, arbitrary mods. `blockcheck2.sh` запускается только predefined helper action.
- **Privileges.** Privileged operations use `linfix-helper`, normally `pkexec`, only for explicitly privileged steps. Password isn't requested for whole app. `sudo` fallback in `util.run_helper`, when `pkexec` unavailable, doesn't grant arbitrary shell.
- **No secrets / raw DNS.** No secret, MTProto secret, `tg://proxy` with secret, passwords, keys, tokens, DNS secrets, raw DNS output / **`no raw DNS persistence`** in article, screenshots, reports, logs. `no secrets`. Sanitize `proxy.log`, journal, `FallbackDNS`, custom servers, `resolv.conf`, `hosts`, `config`, `mdig`, `check_provider`, `system_dns_snapshot`. Screenshots are scrubbed; local app can show proxy details.

---

# Разделы окна

Порядок `PAGES`: **Статус · Мастер настройки · Диагностика · TgWsProxy · Zapret · DNS · Сайты · Настройки · Логи · Справка.**

## 1. Статус

![Статус](screenshots/status.png)

**Функция.** **Zapret:** `service`, `active`, `pid`, `install_dir`, `qnum`, `fwmark`, `user`, `hostlist`, `cf`. **TgWsProxy:** `installed`, `version`, `service`, `port`, listening address. **Домены:** `present / 20`, `total`, `updated`. **Telegram:** `connections`, `status`, `server`, `port`, `secret`, proxy `server / port`. **Update check** для zapret2 + TgWsProxy. **IPv6 blackhole** + VPN. Если `blockcheck` идёт, вместо `inactive` показывается «идёт подбор стратегии».

**Применено.** «Процесс запущен» отделён от «сеть проверена»; `nfqws2 active` не означает рабочую стратегию. `zapret.detect_zapret` ищет `nfqws` / `nfqws2`. Обновление применяется отдельно; backup / restore profile, hostlists, config, current strategy перед update zapret2. Controls + Telegram link в «Настройки».

## 2. Мастер настройки

![Мастер настройки](screenshots/setup.png)

**Пять шагов.** Ничего не запускается просто от открытия; **«Далее»**, **«Назад»**, повтор, retry; error stops current step; **«Готово»**.

1. **Проверка системы:** `doctor`, NFQUEUE, `nft`, `systemd`, DNS, services, domains, environment.
2. **Установка Zapret2:** `bol-van/zapret2`, `git clone`, `install_easy.sh`, `nfqws2`, `mdig`, Lua, nft; already installed + service detected → don't reinstall; `youtube.ensure`, lists / foreign lines not intentionally removed.
3. **Установка TgWsProxy:** GitHub release + Linux asset + **SHA-256** + user service.
4. **Обновление доменов:** CF-домены + merge + backup + restart if changed.
5. **Автозапуск:** enable + start `zapret2` + TgWsProxy.

**Применено.** Privileges `pkexec` / `sudo` only for privileged steps, not arbitrary shell. Wizard doesn't silently change DNS, pick Zapret strategy, or enable YouTube. `.deb`, downloaded release archive, lists, downloaded assets use source checks, checksums, safe extraction where implemented.

## 3. Диагностика

### Режим «Диагностика Telegram»

![Диагностика Telegram](screenshots/doctor.png)

**Функция.** `doctor` `PASS` / `WARN` / `FAIL` + hints + details + copy. Checks `nfqws2`, `nft`, `fwmark`, `qnum`, `lua`, `hostlist`, `mdig`, `systemd`, `journal`, TgWsProxy, `CF`, `CF proxy`, `CF profile`, `CF memory`, `h2`, `H2`, `WS`, `DNS`, `DoH`, `IPv6`, VPN, `guard`. **`netdiag`:** Telegram DC, ping, DNS spoof vs DoH, media, verdict, recommendations, history; clear history. **Video check.** Clear IPv6 blackholes.

**Применено.** No claim `active == works`. `service + process + nft + DNS + proxy + real check`, where available. Recommendations aren't auto-apply. `netdiag` doesn't mutate DNS, `nfqws2`, `mdig`, `nft`, NetworkManager, `systemd-resolved`, TgWsProxy.

### Режим «Подбор стратегий»

![Диагностика — Подбор стратегий](screenshots/doctor-strategy.png)

1. **Подобрать стратегию.** `blockcheck2`; selected domains; `veryquick`, `quick`, `standard`, `force`; per-domain results; `COVERAGE`, `REPORT`, `FOUND`, streaming; `success`, `total`, `score`, `best`, `works_without_bypass`; timeout. Tested strategies include `fake`, `multisplit`, `multidisorder`, `hostfakesplit`, `fakedsplit`, `send`, `syndata`, `wssize`, `udplen`, `quic`, TLS / HTTP, `payload`, `in-range`, `out-range`.
2. **Проверить найденное.** `verify_candidates`: one candidate at a time; real **H2 body 256 KiB**; `body_ok`, `body_ok_count`, `body_total`; always restore. One-shot GET checking only headers isn't enough. Check `ALT9`, `ALT11`, `off`, `QUIC drop`, `GooglevideoWS`, current profiles + no regression; no harm to other sites.
3. **Применить выбранную.** User selects; unverified can be applied only consciously with warning. `apply_strategy`, `apply_strategy_via_helper`, backup `.bak-linfix-apply`, restart, verify where run, rollback. Selected `nfqws2` profile inserted **first** for current hostlist; existing rules preserved; no `apply_all`.

**Stop + restore.** Before `blockcheck`, zapret2 stops; restart if it was active. `_stop_group`, `blockcheck_stop`, `stray_processes`, `blockcheck.lock`. **«Отмена подбора»** uses `zapret.blockcheck_stop` + checks service; timeout stops group + restarts. `blockcheck2` doesn't rewrite profile during scan. `zapret.restore_config`, `zapret.restart` exist for restore where explicitly used. `nfqws2 system DNS not changed`.

## 4. TgWsProxy

![TgWsProxy](screenshots/domains.png)

### Ротация

CF-домены + shared Zapret hostlist. **Source:** read-only **«Список с GitHub (неизменяемый)»** vs **«Пользовательский (ротация)»**. **GitHub mode:** shared list merged; missing shown; saved user list not silently switched. **User mode:** add / remove / edit; `cfproxy_user_domain`; restart when active; backup + validation; list can't be empty. Switching back doesn't delete saved list. **Actions:** `apply`, `update`, `merge`, `restart`, `stop`, test TLS + body + `CF profile`, where exposed. `cf`, `user`, `other`, `MISSING`, `OK`.

### Режим «Запомнить CF домен»

![TgWsProxy — Запомнить CF домен](screenshots/domains-memory.png)

**Per-network `CF memory`.** Remember working CF-домен; optional name; `network_key`, `network signature`, `checked_at`, `source=user`, `source=github`, `source=manual`; choose GitHub / user / manual. Privacy-safe IDs only; no SSID / MAC / resolver / UUID. `order`, `remember`, `recall`, `record_failure`, `failed`, `fallback`, `check remembered`, `check profile`, `H2`, `WS`, `WS-CF`, `h2_disabled`, `rename`, `forget`, `reset`, `restore`, `rollback`. `reset` backup + explicit.

**Fallback.** Remembered domain checked before use; **if it fails, ordinary rotation still tries other CF domains.** Cache optimization, not hard lock-in. Fallback pool + restore original / last working; check remembered failure still runs normal fallback.

## 5. Zapret

![Zapret](screenshots/hostlist.png)

**Hostlist.** Shared `hostlist`; `cf`, `user`, `other`, `CF`. Add domains separated by space, comma, semicolon, `Enter`, newline. Normalize lowercase; strip `http://`, `https://`, path, port, trailing dot; reject invalid; `merge`, `dedup`. No wildcard promise; exclusions separate. Filter = case-insensitive substring, not regex; display limited but scans full. **Remove:** `cf` + `user`, not `other`; `CF` has two confirmations; `CF` removal can break TgWsProxy / Telegram. **Import URL / file:** HTTPS-only, HTTPS redirects checked, size limit; atomic + backup. **Load list** from ready sources in installed zapret `ipset`, e.g. `get_antizapret_domains.sh`, `get_reestr_resolvable_domains.sh`, `get_refilter_domains.sh`, `get_hostlist.sh`, `get_user.sh`; `Antizapret`, `Refilter`, registry, `Rutracker`, `Flowseal`, `GitHub`, `LinFix`, `CF`, `user`, `other` only if installed / provided. Relevant `zapret-hosts`, `zapret-hosts-user`, `zapret-hosts-user-exclude`, `zapret-hosts-rut`, `linfix-cf-hosts`, `zapret-ip`, `zapret-ip6`, `/opt/zapret2`, `/opt/zapret`.

**Profiles.** `nfqws2` `lua-desync`, `lua-init`, `name`, `new`, `final`, `filter`, `payload`, `in-range`, `out-range`, `hostlist`, `ipset`, `exclude`, `multisplit`, `multidisorder`, `hostfakesplit`, `fakedsplit`, `fake`, `send`, `syndata`, `wssize`, `udplen`, `circular`, `ip_id`, `tcp_ts`, `tcp_seq`, `tcp_ack`, `seqovl`. `nfqws2 syntax`, `nft`, `nftables`, `nfqueue`, `fwmark`, `qnum`, `mdig`. **Applied:** per-site, no silent, no DNS. `GooglevideoWS`, `ALT9`, `ALT11`, `QUIC drop`, `QUIC-off`, `YouTube`, `Flowseal`, `multidisorder`, `wssize` only where active.

## 6. DNS

### Тестирование

![DNS](screenshots/dns.png)

- **`check_provider`.** `system`, known third-party + `custom`. Known providers include `cloudflare`, `google`, `quad9`, `adguard`, `opendns`, `yandex`, `comss.one`, `xbox-dns`, `wlrus`, `geohide`, `astracat`, `dagami`, `nullsproxy`. `plain`, `dot`, `doh`. `test_domain`; real `A` / `AAAA`; `mdig`; `ok`, `addresses`, `ipv4`, `ipv6`, `timing_ms`, `dns_server`, `tested_domain`, `error`. No silent fallback.
- **Custom DNS.** IPv4 + IPv6; space / comma / semicolon / newline; syntax + real `A` / `AAAA`; no system fallback. `provider=custom`, `custom_servers`, `custom_last_check`, `checked datetime`, `name / IP`. `scope=zapret_only`, `apply_all=false`. `max` 5 / 10 / 20; per-domain `OK/FAIL`.
- **System DNS snapshot.** `nameserver`, `resolvectl`, `FallbackDNS`, `stub`, `manager`, `systemd-resolved`, NetworkManager, `127.0.0.53`, `DNSStubListener`, `resolv.conf`; read-only.
- **Per-site `nfqws2 + mdig`.** `nfqws2`, `mdig`, `nfqws2_dry_run`, `nfqws2_mdig_dry_run`, `nfqws2_mdig_backup_preview`, `nfqws2_mdig_apply`, `nfqws2_mdig_apply_helper`, `nfqws2_mdig_apply_readiness`, `nfqws2_changed`, `mdig_changed`, `nftables_changed`, `system_dns_changed`, `nothing_applied`, `raw_dns_saved=false`. `mdig` output feeds per-site `ipset`, not system DNS. `apply_all=false`, `scope=zapret_only`. **nfqws2 system DNS not changed.**

### Custom DNS routing

![DNS — Custom DNS routing](screenshots/dns-routing.png)

Custom `provider=custom`: saved only after checking real `A` / `AAAA`, `mdig`, syntax. `custom_servers`, `custom_last_check`, `apply_all=false`, `scope=zapret_only`. `no silent custom→system`, `no silent FallbackDNS`, `no silent downgrade`. Custom-DNS checks don't change DNS. **app→X separate.** `nfqws2 system DNS not changed`.

### app→X: системный DNS → X

Separate explicitly confirmed **OS-wide** system DNS change to one third-party `X`. `apply_system_dns_x`, `apply_system_dns_x_rollback`, `linfix-helper`, `pkexec`, `explicit_confirm=true`, `apply_all=false`. `X`: `quad9`, `cloudflare`, `google`, `adguard`, `opendns`, `yandex`, `comss.one`, `xbox-dns`, `wlrus`, `geohide`, `astracat`, `dagami`, `nullsproxy`, `custom`, known third-party, optional `x_server`. `system→X` disallowed. **GUI default `quad9`; selected provider passed.** `quad9` `9.9.9.9`; `cloudflare` `1.1.1.1`; `google` `8.8.8.8`. `check_provider(X)` first; `test_domain`. `dns_protocol`. `system_dns_changed`, `applied`, `nothing_applied`, `rolled_back`, `restored`, `verified_x`, `mechanism_applied`, `system_dns_now`, `message`, `error`. `nfqws2` itself isn't changed.

**Mechanisms.** **systemd-resolved:** `resolvectl dns`, `resolvectl domain … ~.`, clear **`FallbackDNS=`**, reload / restart, optional `nmcli` `ipv4.ignore-auto-dns`, `ipv6.ignore-auto-dns`, `nmcli con reload`, `nmcli con up`; don't blindly rewrite `127.0.0.53` `stub-resolv.conf`; verify nameserver + upstream + actual resolve. **ifupdown:** `nameserver`, `dns-nameservers X`, `interfaces`. **Plain:** `resolv.conf` `nameserver`. Source can detect `dhcpcd`, `netplan`, `resolvconf`, other NetworkManager scenarios, but standalone NetworkManager app→X isn't claimed; check `mechanism`, error + rollback. `resolvectl revert`.

**Backup + rollback.** Default `/var/lib/linfix/backups/system-dns-x`; `backup_dir`. Before change save `resolv.conf`, `stub-resolv.conf`, `resolved.conf`, `interfaces`, original bytes + symlink target + snapshot where available. `resolv.conf` `/etc/resolv.conf`; `stub-resolv.conf`; `resolved.conf` `/etc/systemd/resolved.conf`; `interfaces` `/etc/network/interfaces`. Restore `resolv.conf`, `stub-resolv.conf`, `resolved.conf`, `interfaces`, `FallbackDNS`, `FallbackDNS=`. On error auto-restore; explicit rollback. `nothing_to_restore`, `nothing restored`, `applied=false`, `system_dns_changed`, `rolled_back`.

## 7. Сайты

![Сайты](screenshots/sitecheck.png)

**`check_site`.** Domain; optional `http://` / `https://` + path; read-only. **Statuses:** `ok`, `slow`, `pmtu`, `sni`, `tls_ip`, `http_only`, `desync`, `ip_block`, `dns`, `error`.

- **DNS:** doesn't resolve. **IP block:** TCP 443 can't connect; check TCP 80; no Zapret SNI help; other IP/mirror or explicitly consider VPN. **TLS IP:** real + foreign SNI (`www.cloudflare.com`) fail.
- **SNI:** real SNI fails, foreign SNI succeeds; add to hostlist + restart; only `sni`. **OK:** TLS + HTTPS body; don't add. **Slow:** slow TLS / body / server / route / conflict. **HTTP only:** HTTPS reset, HTTP opens.
- **Desync:** domain in hostlist but TLS / body fails or transfer breaks; test strategy; exclude only if desync breaks already-working site. **PMTU / MTU:** initial data then stalls; `_path_mtu`, `_interface_mtu`, `suggested_mtu`.

**MTU fix.** `«Починить MTU»` explicit; `tcp_mtu_probing`, `sysctl`, `net.ipv4.tcp_mtu_probing`, `1492`, `1400`, `1480`, `1500`, `increase`, restore 1500, `mtufix`, `enable_probing`, `set_interface_mtu`, backup / restore. **Actions:** `add_to_hostlist`, `remove_from_hostlist`, `merge`, atomic + backup + restart + verify + rollback where implemented. No auto `apply_all`; `ok` baselines; don't add for `dns`, `ip_block`, `tls_ip`. Confirm `add`, `remove`, MTU. If `CF`-proxy uses domain, removing CF-listed Zapret domain can break Telegram. `nfqws2 + mdig`, `DNS`, `SNI`, `PMTU`, `MTU`, `strategy`, `conflict`, `exclude`, `restart`, `verify`, `rollback`, `scope=zapret_only`, `apply_all=false`, `nfqws2 system DNS not changed`.

## 8. Настройки

![Настройки](screenshots/settings.png)

### Services + TgWsProxy

- **Zapret2:** `start`, `stop`, `restart`, `save`, `apply`, `restore`, `backup`, «Перезапустить Zapret2», «Остановить Zapret2», `start_zapret`, `stop_zapret`, `restart_zapret`, autostart.
- **TgWsProxy:** `start`, `stop`, `restart`, `start_tgws`, `stop_tgws`, `restart_tgws`, autostart. Stop own; don't kill foreign; while `blockcheck`, don't restart Zapret.
- **Telegram.** `api.connect_telegram`, `tg://proxy`, `server`, `port`, `secret`, copy MTProto proxy link. Local placeholder masked; don't publish real secret.
- **Proxy config.** `port`, `host`, `verbose`, `log_max_mb`, `mode=tray`, `mode=cli`, `X11`, `Wayland`, `CF`, `H2`, `WS`, `CF memory`, `network`, `restart`. Host only loopback `127.0.0.1`, `localhost`, `::1`. Save only when pressed.
- **Guard.** `guard`, `tgws_watchdog`, `watchdog`. Guard protects TgWsProxy / Telegram, not YouTube / Zapret. `proxy.log`, `CF proxy failed`, `CF memory`, `remember`, `recall`, `check`, `restore`, `failed`, `network`, `event`, `logs`, `history`, `rename`, `forget`, `reset`, `source`, `network_key`, `network signature`. `CF proxy failed` threshold 20 / 60 s; checks TLS. H2 `5` stalls + real check → disable H2 + restart WS-CF. **Watchdog:** real MTProto `req_pq→resPQ`, `2` failures → restart; max `3` / `30` min; disabled proxy no action. `linfix guard status|check|on|off`.
- **Clear logs.** `Очистить логи` clears only TgWsProxy **`proxy.log` + `proxy.log.1`**, in `~/.config/TgWsProxy`, `~/.local/share/TgWsProxy`, active log. **Not** Zapret2, `systemd`, `journal`, `blockcheck`, `doctor`, `sitecheck`, `CF memory`, `event`, backups.
- **UI.** Font size system / 9…24; `settings`, `save`, `restore`, `backup`, `report`, `copy`, `retry`, `cancel`, `conflict`, `version`, `source`, `reason`, `error`, `output`, `failed`, `hung`, `partial`, `ok`, `limited`, `applied`, `changed`, `nothing applied`. `no secrets`, `no raw DNS`, `no arbitrary shell`. GTK3.

### YouTube 1.0.16

**Profiles:** `off`, **ALT9**, **ALT11**, **GooglevideoWS** (`alt9`, `alt11`, `googlevideows`, `off`). Nothing enabled by default. **«Применить YouTube»**; restart zapret2.

- **ALT9:** `hostfakesplit`, `host=www.google.com`, `tcp_ts=-1000`, `repeats=4`, `ip_id=zero`; YouTube + `googlevideo.com`, `gstatic`, `ytimg`, `googlevideo`, `youtube`, `googleapis`, `GGC`; recommended.
- **ALT11:** fake ClientHello + `multisplit`, `seqovl=681`, `tcp_ts=-600000`, `repeats=8`, `ip_id=zero`, `tls_clienthello_www_google_com.bin`, `fake`, `tcp_ts`, `tcp_seq`, `tcp_ack`, `ip_id`; reserve when `hostfakesplit` may stop working. `googlevideo.com` has companion ALT9 on some providers.
- **QUIC-off:** separate emergency; `QUIC drop`; `drop` only QUIC/HTTP3 for YouTube; `quic_initial`; `apply_all=false`; explicit; client must fall back to TCP; loses QUIC advantages; not permanent recommendation.

### GooglevideoWS

Optional separate `googlevideo.com` profile from **Flowseal `ws-disorder`**. Vendored `wssize-compensate.lua`, `wssize-retry.lua`, `Flowseal-MIT.txt`; `wssize_compensate`, `wssize_first_retry`, `wssize`, `multidisorder`, `ipcache-hostname`. `nfqws2` rules: `--name=GooglevideoWS`, `--filter-tcp=443`, `--hostlist-domains=googlevideo.com`, `--payload=all`, `--in-range=-s1`, `wssize_first_retry`, `wssize_compensate`, `--in-range=x`, **`wssize:wsize=1:scale=1`**, `--payload=tls_client_hello`, **`multidisorder`**, `multidisorder:pos=1,midsld-1:ip_id=zero`, `ip_id=zero`, `--ipcache-hostname=1`, `name`, `new`, `final`. Support `--lua-init=@…wssize-compensate.lua`, `--lua-init=@…wssize-retry.lua`.

**Goal:** recover video loading; **speed can drop**. Only `googlevideo.com`. No `ws-disorder2`, `ws-fake`, Windows `wf-tcp-empty`, `wf-tcp-out`, `wf-udp-out`, `wf-*`, Windows `.bat`, `winws2`, `GameFilter`, `templates`, arbitrary Flowseal mods. `wf-tcp-empty`, `wf-tcp-out`, `wf-udp-out` aren't passed on Linux; `--ipcache-hostname=1`. Lua + MIT ship. Nothing auto-enabled.

### Real check + `apply_best`

**«Проверить видео»** `check_youtube_video`, `videocheck`, `api.check_youtube_video`; real YouTube **video stream**, not page. `CHUNK_BYTES=128 KiB`, `speed_kbps`, `first_byte_ms`, `bytes_received`, `ok`, `ok_fallback`, `fallback`, `status`, `detail`, `checked_at`, `stream_host`. Apply selected first.

**«Сравнить ALT9 / ALT11 / GooglevideoWS»** `test_youtube_profiles`. Default `alt9,alt11,googlevideows`. For each `set_profile`, restart, real `probe_report`; `results`, `original_profile`, `final_profile`, `best_profile`, `apply_best`.

**Scoring:** `_score = (ok, speed_kbps, -first_byte_ms)`. Best = highest scoring verified result. `ok`; `speed_kbps`; lower `first_byte_ms` tie-break. Failed probes don't win. `best_profile=null` / no working → restore original. **Restore original by default.** `apply_best` explicitly leaves best. `apply_best`, `restore`, `rollback`, `applied`, `nothing applied`, `nothing_applied`, `apply_all=false`. `apply_best` doesn't pick `GooglevideoWS` merely because it exists; it needs verified `ok`, `speed_kbps`, `first_byte_ms`. **GooglevideoWS can help video loading at speed cost.** `apply_best` chooses actual verified winner, not hypothetical speed.

CLI: `linfix youtube test`, `linfix youtube test --profiles alt9,alt11,googlevideows`, `linfix youtube test --apply-best`, `linfix youtube check`, `linfix youtube googlevideows`.

**Screenshot.** `docs/screenshots/settings.png` for v1.0.16 includes `GooglevideoWS`; published image `screenshots/settings.png`.

## 9. Логи

![Логи](screenshots/logs.png)

**View.** Search + `Обновить` + `Копировать`; filter; byte-safe Cyrillic; copy currently shown / filtered lines.

- **Zapret2:** `journalctl -u zapret2 -n 200 --no-pager`, configured service.
- **TgWsProxy:** `journalctl --user -u tgwsproxy -n 100 --no-pager`, `proxy.log`, `proxy.log.1` for clearing; current view tails `proxy.log` last `200`. `CF`, `CF proxy`, `H2`, `WS`, `restore`, `failed`, `event`, `history`, `check`, `network`, `DNS`, `conflict`.
- **Other diagnostic output.** `blockcheck`, `doctor`, `sitecheck`, `netdiag`, `apply`, `restore`, `rollback`, `report`, `backup`, `status`, `reason`, `source`, `error`.

**No secrets.** Sanitize `secret`, `tg://proxy`, `proxy.log`, raw DNS, `FallbackDNS`, custom servers, hosts, keys, passwords, `config`. **Clear logs in «Настройки»** doesn't clear Zapret2 / systemd / journal.

## 10. Справка

![Справка](screenshots/help.png)

**О программе LinFix.** GTK `AboutDialog`; program name **LinFix**; **version `1.0.16`** `__version__`; comments **«LinFix — Linux-панель настройки и диагностики сетевого доступа»**; website `https://github.com/smartor777-sketch/LinFix`, `github.com/smartor777-sketch/LinFix`; **MIT** `Gtk.License.MIT_X11`; copyright `© LinFix`; logo `linfix`.

**Scope + docs.** `docs/`, README, screenshots, CLI `--help`, `docs/GUARD.md`, `docs/NETFIX-1.2.1-REVIEW.md`, `packaging`, `Flowseal`, `Flowseal-MIT.txt`, `zapret2`, `nfqws2`, `TgWsProxy`, DNS. Not VPN; no new bypass; explicit management; `nothing applied by default`; `apply_all=false`; `scope=zapret_only`; `nfqws2 system DNS not changed`; app→X separate; backup + rollback; no secrets; no raw DNS; no arbitrary shell; `pkexec`.

---

## Что особенного в 1.0.16

1. **GooglevideoWS** + `ALT9` + `ALT11` + `off`; Flowseal `ws-disorder`; `wssize`, `wssize_compensate`, `wssize_first_retry`, `multidisorder`, `wssize:wsize=1:scale=1`, `ipcache-hostname`; vendored Lua + MIT.
2. **Real-video compare + optional `apply_best`.** `speed_kbps`, `first_byte_ms`, `ok`, `results`, `original_profile`, `final_profile`, `best_profile`, `apply_best`, `restore`, `rollback`.
3. **Release.** `linfix 1.0.16`, `__version__`, `pyproject.toml`, `dist/linfix_1.0.16_all.deb`, `.deb`, screenshots incl. `GooglevideoWS`.
4. **Verification.** `tests/test_youtube`, `tests/test_videocheck`, `tests/test_helper`, `tests/test_api`, `tests/test_applystrategy`, `tests/test_gtk`, `nfqws2 --dry-run`, `git diff --check`. Real provider result isn't claimed unless explicitly tested.

---

## Итог

**LinFix 1.0.16** = transparent + explicitly confirmed + reversible management. **Статус** state; **Мастер** preparation; **Диагностика** diagnosis + strategy test + selected apply + restore; **TgWsProxy** CF + rotation + per-network memory; **Zapret** controlled lists + profiles; **DNS** checks + per-site + custom + app→X + rollback; **Сайты** per-site diagnosis + minimal fix; **Настройки** services + TgWsProxy + guard + YouTube `GooglevideoWS` + `apply_best` + `QUIC-off`; **Логи**; **Справка**.

**Main principle:** don't change everything; test; confirm; apply minimally; backup; verify; rollback.

**Source:** [github.com/smartor777-sketch/LinFix](https://github.com/smartor777-sketch/LinFix)
**Release `.deb`:** `dist/linfix_1.0.16_all.deb`
**Article version:** LinFix `1.0.16`.

## Теги

`linux`, `opensource`, `zapret`, `zapret2`, `nfqws2`, `telegram`, `tgwsproxy`, `dns`, `networking`, `gtk`, `python`, `linfix`, `googlevideows`, `youtube`

## Хабы

- Настройка Linux
- Сетевые технологии
- Open source
- Разработка под Linux
- Python
