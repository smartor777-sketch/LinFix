# Как работает кастомный DNS

**Custom DNS ≠ автоматически меняется системный DNS.** `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager, TgWsProxy, `apply_all` и routing — отдельные уровни. В этой сборке **ничего не применяется**: `apply_all=false`, `scope=zapret_only`, `nfqws2_changed=false`, no silent system-DNS fallback.

## Уровни custom DNS

### 1. DNS для избранных сайтов (например, списка Zapret)

- **Per-domain / per-list**: выбранный DNS используется **только** для отдельных доменов/списка; всё остальное остаётся на обычном системном DNS.
- `systemd-resolved`: per-link/per-interface + **routing domains** `~domain`; для Zapret-списка можно направить **только эти домены** через custom DNS. `~.` — только отдельный risky-режим.
- `mdig`: custom DNS используется для **resolution списка → ipset**, не для всех приложений. `mdig` резолвит произвольный список доменов, **не «список приложений»**.
- **TgWsProxy/CF-прокси** и `kws2.*` / `kws4.*` исключаются. `nfqws2` фильтрация (`--hostlist`, `--ipset`, `--filter-*`) — **отдельно** от DNS.
- **`nfqws2` DNS extraction** работает только по plain **UDP53 ответам source port 53**, не DoT/DoH; см. `80-dns-intercept`. Отдельный безопасный dry-run `mdig`, **не** `nfqws2 apply`.
- **Текущая сборка**: custom DNS используется **только для собственных проверок LinFix** по Zapret-доменам и safe `mdig` dry-run; **реальный routing не включён**, `nfqws2` остаётся на system DNS.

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

## Пошаговый запуск DNS-роутинга (`nfqws2 + mdig`) — конденсат

Полный план: `docs/DNS-ROUTING-LAUNCH-PLAN-2026-12-03.md`; см. также `docs/DNS-SECTION-PLAN-2026-12-02.md`. LinFix `1.0.6`. **В текущей сборке ничего не применяется.**

**Не путать:** custom DNS ≠ менять system DNS; `nfqws2 + mdig` `nfqws2_changed` (Zapret-only ipset) ≠ `nftables_changed` ≠ `system_dns_changed` ≠ `apply_all`; `nfqws2_mdig_smoke.ok`=rc0 `nfqws2 --dry-run`, **не** mdig IP; `nfqws2` остаётся на **своём** system DNS. Оси: `linfix_only`/`system`, `global`/`per_network`, `plain`/`dot`/`doh`. Отдельные слои: `nfqws2 + mdig` zapret-only; `80-dns-intercept`+nftables `udp sport 53→NFQUEUE` nfqws2 DNS extraction (read-only audit; не включается); `systemd-resolved` per-domain `~domain` (не `~.`; не реализовано); `apply_all`/system-all system DNS (`apply_all=false`; не реализовано); per-app DNS (не реализовано). `kws2/kws4`, TgWsProxy/CF excluded; `limit∈{5,10,20}`; `scope=zapret_only`; no silent fallback; no raw DNS; no secrets.

**`nfqws2` UID=2147483647:** `nfqws2` droproot `0x7FFFFFFF`, `test_list_files` после `setuid`; `--hostlist`/`--ipset` readable; private `0700` temp → `file_open_test` + `cannot access hostlist`; **`1.0.6 os.chmod(tmp_path,0o755)`**; baseline `nfqws2 --dry-run` без hostlist ≠ smoke.

**Порядок (safe → отдельно real; ничего автоматически не применяется):**

1. **`nfqws2_mdig_dry_run`** (уже работает; `nothing applied`, no root для этого шага; `nfqws2_changed=false`): baseline `nfqws2 --dry-run`; `nfqws2 + mdig` smoke temp; `mdig`→temp; `nfqws2_mdig_dns_ok`, `ipset_loaded`; read-only `80-dns-intercept`/UDP53.
2. **`nfqws2_mdig_backup_preview`** (read-only): `backup_dir`, `backup_targets`, `apply_gates`, `rollback_plan`, `nfqws2 --dry-run`, `nothing_applied=true`.
3. **`nfqws2_mdig_apply_dry_apply`** (no-change, no root; `nothing_applied=true`): readiness+dry-run+backup; temp ipset; `nfqws2 --dry-run` кандидат **до** apply; `would_write`; `would_restart=false`; `would_enable_80_dns_intercept=false`; `would_change_nftables=false`; `readiness_ok_for_dry_apply` vs `readiness_ok_for_real_apply`.
4. **`nfqws2_mdig_apply_readiness`** (read-only; `not_gtk_wired=true`, `not_executed=true`, `nfqws2_changed=false`): `ok`, `blockers`, `warnings`, `service_active_before`, root/helper; `requires`: `explicit_confirm=true`, root/helper, dry-run first, backup verify, `nfqws2 --dry-run`, `nfqws2 + mdig smoke`, `UDP53/80-dns-intercept smoke`, explicit restart, rollback.
5. **Отдельно `80-dns-intercept` + `nftables`** (НЕ в safe dry-run; `nfqws2_mdig_apply` **не включает**; `nftables_changed=false`, `would_change_nftables=false`, `would_enable_80_dns_intercept=false`): `init.d/custom.d/80-dns-intercept`; `mangle udp sport 53→NFQUEUE`, queue-bypass; ordering; `DESYNC_MARK`/`filter-mark`; `wf-filter-lan=0`/`wf-filter-loopback=0`, `wf-udp-in`; `127.0.0.53`; UDP/TCP53; no DoT/DoH; backup `nft list ruleset`+`nft -f` rollback; **не автоматизировано**.
6. **REAL `nfqws2_mdig_apply`** (A2 hard-to-undo; НЕ эта вкладка; `nfqws2_changed=true` only after real apply + verify + smoke + rollback): **`explicit_confirm=true`**; **root/helper `linfix-helper nfqws2_mdig_apply`/`pkexec`**, `nfqws2_mdig_apply_helper`, no arbitrary shell; `apply_all=false`, `scope=zapret_only`, `service`, `limit∈{5,10,20}`, `restart=false` default; safe dry-run first + readiness; **backup ДО изменения + verify** (`nfqws2` `config`/`ipset`/`custom.d`/`80-dns-intercept`/`zapret2.service.d`/resolved/NetworkManager/resolv.conf/linfix-config/`nft list ruleset`, private; refuse if incomplete); `mdig` no silent fallback; `nfqws2 --dry-run` candidate before + applied; write `zapret-ip.txt`/`zapret-ip6.txt`/`zapret-hosts.txt`; `nfqws2_changed=true`, `mdig_changed=true`, `system_dns_changed=false`, `nftables_changed=false`, `nfqws2 system DNS not changed`; **restart `zapret2` ONLY `restart=true`+explicit**; smoke `nfqws2 + mdig` + UDP53/`80-dns-intercept`; **rollback on any failure + restored `nfqws2_changed=false`, `nfqws2_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `rollback_executed=true`, `rollback_log`, `rollback_available=true`**; **not GTK-wired**.
7. **Verify** + `systemd-resolved` per-domain (plan 3, не реализовано); **`apply_all`/system-all**, `mdig` wrapper, **per-app**, **protocol hardening** — отдельные поздние пункты плана, сейчас выключено.
8. **Практически сейчас:** `nfqws2_mdig_smoke=true` → `nfqws2_mdig_backup_preview` → `nfqws2_mdig_apply_dry_apply` → `nfqws2_mdig_apply_readiness`; real apply отдельно явно. `nothing applied`, `nfqws2_changed=false`.

## Общие гарантии этой сборки

- **No silent system-DNS fallback**; raw DNS не сохраняется; secrets не логируются.
- `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager, **system DNS**, `TgWsProxy` **не меняются**.
- `apply_all=false`, `scope=zapret_only`, `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `tgwsproxy_changed=false`.
- `nfqws2 + mdig` реальный apply — отдельный последующий этап с backup/rollback + explicit restart + smoke, не эта вкладка.
