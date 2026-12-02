# Как работает кастомный DNS

**Custom DNS ≠ автоматически меняется системный DNS.** `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager, TgWsProxy, `apply_all` и routing — отдельные уровни. В этой сборке **ничего не применяется**: `apply_all=false`, `scope=zapret_only`, `nfqws2_changed=false`, no silent system-DNS fallback.

## Уровни custom DNS

### 1. DNS для избранных сайтов (например, списка Zapret)

- **Per-domain / per-list**: выбранный DNS используется **только** для отдельных доменов/списка; всё остальное остаётся на обычном системном DNS.
- `systemd-resolved`: per-link/per-interface + **routing domains** `~domain`; для Zapret-списка можно направить **только эти домены** через custom DNS. `~.` — только отдельный risky-режим.
- `mdig`: custom DNS используется для **resolution списка → ipset**, не для всех приложений. `mdig` резолвит произвольный список доменов, **не «список приложений»**.
- **TgWsProxy/CF-прокси** и `kws2.*` / `kws4.*` исключаются. `nfqws2` фильтрация (`--hostlist`, `--ipset`, `--filter-*`) — **отдельно** от DNS.
- **`nfqws2` DNS extraction** работает только по plain **UDP53 ответам source port 53**, не DoT/DoH; см. `80-dns-intercept`. Отдельный безопасный dry-run `mdig`, **не** `nfqws2 apply`.
- **Текущая сборка**: custom DNS используется **только для собственных проверок LinFix** по Zapret-доменам (A1) и safe `mdig` dry-run (A2 `0.8.0`); **реальный routing не включён**, `nfqws2` остаётся на system DNS.

### 2. Глобальный DNS в системе

- Меняет DNS **всей системы/для всех приложений** (`nmcli` / `systemd-resolved`, IPv4+IPv6, `ignore-auto-dns`, stub `127.0.0.53`, VPN, captive portal, localhost).
- Это **не** «nfqws2 использует custom DNS» и **не** per-domain; большой radius. **Отдельный risky `apply_all` / `system_all` шаг**, сейчас **выключен** (`apply_all=false`).
- Нужен **dry-run + backup/rollback** + explicit confirmation; no silent fallback; `system_dns_changed` honest. **В текущей сборке не реализовано.**
- `systemd-resolved` `resolved.conf`, `resolvectl`, `/etc/resolv.conf`, NetworkManager; не путать global DNS с `nfqws2`.

### 3. Per-app DNS

- **Не native `systemd-resolved` per-app.** `resolved` — per-link/routing domains, **не `app=Firefox`.**
- Список приложений ≠ список доменов; нужно отдельно собрать **домены приложения** (configs, logs, `nftables`, `nfqws2`, `journalctl`, `strace`, `ss`, `tcpdump`, `/proc`, `cgroup`, `nsswitch`, `/etc/hosts`, `resolved`).
- Приложение может использовать **DoT/DoH**, built-in resolver, hardcoded IP, `mDNS`, `.local`, `localhost`, proxy, `resolvectl`, dynamic CDN. Per-app не гарантирует per-app hostnames.
- Реальные варианты: **отдельный network namespace** per app + отдельный `systemd-resolved`/`dnsmasq` + mounted `resolv.conf`; `unshare`, `bwrap`, `firejail`, private `/etc`; per-app **DNS proxy**; **`nftables` output by uid/gid/cgroup + `TPROXY`/`REDIRECT`** к local DNS proxy; `LD_PRELOAD` wrapper `getaddrinfo` (**not robust**); `nfqws2` per-app **не назначает DNS**.
- **В текущей сборке не реализовано.** Отдельный большой feature: app discovery + domain extraction + secret-safe output + namespaces/proxy + `nftables` + backup/rollback + tests.

## Общие гарантии этой сборки

- **No silent system-DNS fallback**; raw DNS не сохраняется; secrets не логируются.
- `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager, **system DNS**, `TgWsProxy` **не меняются**.
- `apply_all=false`, `scope=zapret_only`, `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `tgwsproxy_changed=false`.
- `nfqws2 + mdig` реальный apply — отдельный **A2** этап с backup/rollback + explicit restart + smoke, не эта вкладка.
