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

Полный план: `docs/DNS-ROUTING-LAUNCH-PLAN-2026-12-03.md`; `docs/DNS-SECTION-PLAN-2026-12-02.md`. LinFix `1.0.6`. **В текущей сборке ничего не применяется.**

**Каноническая нумерация одинакова во всех документах и соответствует реальным этапам работы:** `docs/DNS-SECTION-PLAN-2026-12-02.md`, `docs/DNS-ROUTING-LAUNCH-PLAN-2026-12-03.md`, `src/linfix/data/help/dns-routing.md`. Не вводить параллельную нумерацию. Оригинальные пункты «Порядок реализации» `1`–`7` = этапы `1`–`7`; `0.` setup/инварианты; `nfqws2 + mdig` = подпункты этапа `3.`/`4.`.

**Не путать (не нумеруем отдельно; не путать с этапами `1`–`7`).** custom DNS ≠ менять system DNS; `nfqws2 + mdig` `nfqws2_changed` (`3.*`,`4.1`) ≠ `nftables_changed` (`3.5`) ≠ `system_dns_changed` (`3.6`,`5`) ≠ `apply_all` (`5`); `nfqws2` остаётся на **своём** system DNS; custom DNS только для `mdig`/`nfqws2+mdig`, не system DNS. Оси: `linfix_only`/`system`, `global`/`per_network`, `plain`/`dot`/`doh`. `nfqws2_mdig_smoke.ok`=rc0 `nfqws2 --dry-run`, **не** mdig IP. `kws2/kws4`, TgWsProxy/CF excluded; `limit∈{5,10,20}`; `scope=zapret_only`; `apply_all=false`; no silent fallback; no raw DNS; no secrets; per-app (`6`) отдельно. `nfqws2_mdig_smoke=true`, `nothing applied`, `nfqws2_changed=false`.

### `0`. Подготовка / инварианты (setup, не отдельный этап `1`)
`nothing applied`, `nfqws2_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `system_dns_changed=false`, `apply_all=false`, `scope=zapret_only`; `nfqws2` system DNS not changed. **`nfqws2` UID=2147483647** droproot `0x7FFFFFFF`, `test_list_files` after `setuid`, readable `--hostlist`/`--ipset`, private `0700`→`file_open_test`, **`1.0.6 os.chmod(tmp_path,0o755)`**; baseline `nfqws2 --dry-run` без hostlist ≠ smoke; `nfqws2_changed=true` only `4.1`. `nfqws2_base=/opt/zapret2`, `qnum`.

### `1`. Custom DNS + arbitrary domain list (safe first) — **safe `1` implemented `1.0.6`; residual `3.1`/`3.5`/`4`/`7`**

**1. Custom DNS + arbitrary domain list, safe first.** Original `docs/DNS-SECTION-PLAN-2026-12-02.md` `1`. LinFix `1.0.6`; safe.

**Implemented (safe `1.0.6`):**
- `mdig -f`, stdin, `@server`, `dig`, `dns.check_provider`, `A/AAAA`; **arbitrary valid cleaned domain list** (`dns.mdig_custom_resolve`, `linfix-mdig-wrapper`; `_clean_domain`, no wildcard, no IP-as-domain; not apps; not `kws2/kws4`-auto-filtered here; `kws2/kws4`+TgWsProxy exclusion is `nfqws2`-path `3.1`, not stage `1` raw);
- **no system changes**; no silent system-DNS fallback; **no silent custom→system**; no silent downgrade; no raw DNS persisted; no secrets; no arbitrary shell; nothing applied;
- **no `all`; `max 5/10/20`** for `nfqws2_mdig_dry_run`/`mdig_dns_dry_run` (`limit`); **`max_domains` cap `MDIG_MAX_DOMAINS=20`** for raw `mdig_custom_resolve`/wrapper; `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `tgwsproxy_changed=false`, `raw_dns_saved=false`, `apply_all=false`, `nothing_applied=true`;
- **output contract `tested_domain`, `tested_dns_server`, `dns_protocol`, `timing_ms`, `ok`, `error`** (real `time.monotonic`, not fake; `dns_server` kept for compatibility; per-domain `results[]`; `mdig_custom_resolve`, `mdig_dns_dry_run`, `check_provider`, `mdig_wrapper`);
- `nfqws2 + mdig` `nfqws2_mdig_dry_run` `3.1` safe (`nfqws2_mdig_smoke.ok`=rc0 NOT IP, `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke`, `1.0.6 os.chmod`, `nfqws2_changed=false`) — **separate `scope=zapret_only`, `kws2/kws4`+TgWsProxy/CF+telegram excluded**; `nfqws2` own system DNS; `nfqws2_changed=false until separate apply` (`4.1`); `nfqws2` filtering `--hostlist/--ipset` separate.

**Остаток (не блокирует безопасную часть; см. `3.1`,`3.5`,`4`,`7`):** `nfqws2_mdig_dry_run.output` не равен stage-`1` output (`mdig_custom_dry_run` subset; `nfqws2_mdig_smoke`,`mdig_system_smoke`); `nfqws2`-path `scope=zapret_only` + exclusions; `tested_domain` top-level `null` for multi (`results[]`); `dns_protocol` mdig-channel `plain` (`dot`/`doh` отдельно `check_provider`, no silent); `nfqws2_changed=true` only `4.1`; `nfqws2` system DNS not changed.

### `2`. `mdig` custom DNS wrapper — **packaged safe `2` implemented `1.0.6`; residual `dig`/`dot`/`doh`-mdig + raw-DNS fallback; `nfqws2_changed=false until `4.1`**

**2. `mdig` custom DNS wrapper.** Original `docs/DNS-SECTION-PLAN-2026-12-02.md` `2`. LinFix `1.0.6`; safe. Builds on `1`.

**Implemented (safe `1.0.6`):**
- official **`mdig --dns-make-query=<domain> [--family=4|6]`** + **`mdig --dns-parse-query`** (`mdig --family=4|6|46`, `@server`, `+tcp`);
- `mdig --dns-make-query | <arbitrary custom transport> | mdig --dns-parse-query`; **custom transport** = pure-Python raw plain-DNS relay `_send_plain_dns` to explicit IP server, **instead of `dig`/system DNS**, no silent system-DNS fallback, no silent downgrade, no raw DNS persisted/returned, raw in memory only; `dns_protocol=plain`, `dns_port=53`, `tcp`, no system change; truncated UDP→TCP once (no system fallback);
- **packaged wrapper** `linfix-mdig-wrapper` (`src/linfix/mdig_wrapper.py`, `[project.scripts]`, `python3 -m linfix.mdig_wrapper`, `linfix-mdig-wrapper/v1`); `mdig_make_query`, `mdig_parse_query`, `send_plain_dns`, `mdig_custom_resolve`, `check_provider`; arbitrary domains, `-f`, stdin, no `all`, cap ≤20, explicit IP `--server`, `--mdig`, `--tcp`, `--schema`; **no arbitrary shell from config**; **`MDIG` not set**; custom `MDIG` **only if a service explicitly uses it** (LinFix does not); **`nfqws2_changed=false until separate apply` (`4.1`)**; `mdig_changed=false`, `system_dns_changed=false`, nothing applied; no `nfqws2` change/restart;
- `dns.check_provider(plain|dot|doh, no fallback)` separate; `dns_protocol=plain|dot|doh`, `dig`, no silent downgrade/fallback; **not silently combined with mdig `--dns-parse-query`.**

**Остаток:** `mdig --dns-make-query` + **custom `dig`** + `mdig --dns-parse-query`, **`dot`/`doh` inside mdig-channel + `mdig --dns-parse-query`**, **raw DNS wire/RFC8484 fallback if `dig` unavailable** не добавлены (`dig` not used in `mdig_custom_resolve`; pure-Python relay; `dot`/`doh` отдельно `check_provider`, no fallback); `nfqws2` DNS extraction plain UDP53 (`3.5`); `nfqws2_changed=true` only `4.1`.

### `3`. Zapret-only `nfqws2` integration (`nfqws2 + mdig`; safe → `3.5`,`3.6`)
`nfqws2 + mdig` smoke not only `dig`; `nfqws2_changed=false` until `4.1`; per-domain Zapret-only; `mdig` custom; `kws2/kws4`, TgWsProxy/CF excluded. **Подэтапы:**
- **`3.1` `nfqws2_mdig_dry_run`** (safe; **работает**; `nothing applied`; no root; `nfqws2_changed=false`): baseline `nfqws2 --dry-run`; `nfqws2_mdig_smoke` temp; `mdig`→temp; `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke`; read-only `80-dns-intercept`/UDP53. `1.0.6 os.chmod(tmp_path,0o755)`.
- **`3.2` `nfqws2_mdig_backup_preview`** (read-only; `nothing_applied=true`): `backup_dir`, `backup_targets`, `apply_gates`, `rollback_plan`, `nfqws2 --dry-run`, `nfqws2_changed=false`.
- **`3.3` `nfqws2_mdig_apply_dry_apply`** (**no-change**, no root; `nothing_applied=true`): readiness+dry-run+backup; temp ipset; `nfqws2 --dry-run` candidate **до** apply; `would_write`; `would_restart=false`, `would_enable_80_dns_intercept=false`, `would_change_nftables=false`; `readiness_ok_for_dry_apply` vs `readiness_ok_for_real_apply`; `nfqws2_changed=false`.
- **`3.4` `nfqws2_mdig_apply_readiness`** (read-only; `not_gtk_wired=true`, `not_executed=true`, `nfqws2_changed=false`): `ok`, `blockers`, `warnings`, `service_active_before`, root/helper; `nfqws2_mdig_apply.requires` `explicit_confirm=true`, root/helper, dry-run first, backup verify, `nfqws2 --dry-run`, `nfqws2 + mdig smoke`, `UDP53/80-dns-intercept smoke`, explicit restart, rollback.
- **`3.5` `80-dns-intercept` + `nftables` nfqws2 DNS extraction** (separate; NOT safe dry-run; `nfqws2_mdig_apply` **not enable**; `nftables_changed=false`, `would_change_nftables=false`, `would_enable_80_dns_intercept=false`, `nftables_changed=false`; read-only audit; **not implemented**): `80-dns-intercept`, `mangle udp sport 53→NFQUEUE`, queue-bypass, ordering, `DESYNC_MARK`/`filter-mark`, `wf-filter-lan=0`/`wf-filter-loopback=0`, `wf-udp-in`, `127.0.0.53`, UDP/TCP53, no DoT/DoH, backup `nft list ruleset`+`nft -f`, verify `udp_sport_53_rules`.
- **`3.6` `systemd-resolved` per-domain `~domain`** (**not implemented**; system DNS not changed): per-link `~domain` only Zapret→custom; NOT `~.`, NOT global, NOT per-app; `nfqws2` compat; `nfqws2_changed=false`; backup/rollback + explicit + dry-run.

### `4`. Safe `nfqws2` apply (`nfqws2_changed=true` ONLY after real apply + verify; backup/rollback; explicit; safe `3.1`–`3.4` + `3.5` first)
- **`4.1` `nfqws2_mdig_apply` REAL `nfqws2 + mdig`** (A2 hard-to-undo; **NOT эта вкладка**; **NOT GTK-wired**; `nfqws2_mdig_apply_helper`, `linfix-helper nfqws2_mdig_apply`/`pkexec`, no arbitrary shell; **not executed**; `nfqws2_changed=true` only after real apply + verify + smoke + rollback): **`explicit_confirm=true`**; **root/helper**; `apply_all=false`, `scope=zapret_only`, `service`, `limit∈{5,10,20}`, `restart=false` default; safe dry-run first + readiness; **backup ДО + verify readable; refuse if incomplete** (`nfqws2` `config`, `ipset`, `custom.d`, `80-dns-intercept`, `zapret2.service.d`, resolved/NetworkManager/resolv.conf/linfix-config/`nft list ruleset`, service-active, applied; no history rewrite; no public; no secrets); `mdig` no silent fallback; `nfqws2 --dry-run` candidate before + applied; write `zapret-ip.txt`+`zapret-ip6.txt`+`zapret-hosts.txt`; `nfqws2_changed=true`, `mdig_changed=true`, `system_dns_changed=false`, `nftables_changed=false`, `nfqws2 system DNS not changed`, `apply_all=false`; **restart `zapret2` ONLY `restart=true`+explicit**; smoke `nfqws2 + mdig` + UDP53/`80-dns-intercept`; **rollback on any failure + restored `nfqws2_changed=false`, `mdig_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `rollback_executed=true`, `rollback_log`, `rollback_available=true`, `nfqws2_changed=false restored`** (code restores `config`,`ipset`,applied,`nft -f`,`custom.d`; roadmap resolved/NetworkManager/resolv.conf). `nfqws2 + mdig` smoke not `nfqws2_changed`.
- **`4.2` verify after real apply** (nfqws2 active; `nfqws2 --dry-run`; `nfqws2_mdig_smoke`; applied ipset; `nfqws2_changed=true` only now; `system_dns_changed=false`, `nftables_changed=false`, `apply_all=false`, `scope=zapret_only`, no raw DNS/secrets, backups private; site checks separate; rollback restores `nfqws2_changed=false`).

### `5`. Risky `apply_all` / `system_all` (`apply_all=false`; **not implemented**)
system DNS; `nmcli`/`systemd-resolved`, IPv4+IPv6, `ignore-auto-dns`, `127.0.0.53`, VPN/captive; backup/rollback; explicit; default off; no silent; `system_dns_changed`, `nfqws2_changed` separate. Not `nfqws2 + mdig` `4.1`.

### `6`. Per-app DNS (**not implemented**; not `3.6`)
app discovery + domain extraction + secret-safe; namespaces/unshare/proxy; `nftables` uid/gid/cgroup + `TPROXY`; `nfqws2` per-app not native; exclusions TgWsProxy; backup/rollback + tests.

### `7`. Optional protocol hardening (**not implemented**)
`dns_protocol=plain|dot|doh`, `DNSSEC`, `bootstrap`, `tls_name`, endpoint validation; no silent downgrade/fallback; raw DNS wire/RFC8484 fallback; `nfqws2` DNS extraction plain UDP53 (`3.5`); mdig custom plain; `dns.check_provider` `plain|dot|doh` separate.

**Текущая позиция:** `0`✅; `1` safe `1.0.6` (residual `3.1`/`3.5`/`4`/`7`); `2` packaged safe `1.0.6` (residual `dig`/`dot`/`doh`-mdig + raw-DNS fallback); `3.1`✅; `3.2`,`3.3`,`3.4`✅ safe read-only/no-change; `3.5`❌ read-only audit; `3.6`❌; `4.1` реализован not executed `not_gtk_wired`; `4.2`❌; `5`,`6`,`7`❌. **Практически сейчас:** `3.1`→`3.2`→`3.3`→`3.4` (no-change); `3.5`; `4.1` separate явно; `4.2`. `nothing applied`, `nfqws2_changed=false`, `apply_all=false`, `scope=zapret_only`.

## Общие гарантии этой сборки

- **No silent system-DNS fallback**; raw DNS не сохраняется; secrets не логируются.
- `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager, **system DNS**, `TgWsProxy` **не меняются**.
- `apply_all=false`, `scope=zapret_only`, `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `tgwsproxy_changed=false`.
- `nfqws2 + mdig` реальный apply — отдельный последующий этап с backup/rollback + explicit restart + smoke, не эта вкладка.
