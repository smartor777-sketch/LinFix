# Пошаговый запуск DNS-роутинга (LinFix `nfqws2 + mdig`, `nfqws2_mdig_*`)

Дата: 2026-12-03  
Статус: **private working plan** (дополняет `docs/DNS-SECTION-PLAN-2026-12-02.md`; не публиковать в public)  
Код: LinFix **1.0.6**, `main`. `nfqws2` v1.0.8 (`/opt/zapret2/nfq2/nfqws2`, Linux local) / v1.0.6 (`dev`).  
Повод: `nfqws2_mdig_smoke=false` → `UID=2147483647`, `file_open_test`, `cannot access hostlist`; исправлено `os.chmod(tmp_path, 0o755)` (`nfqws2_mdig_dry_run`, `nfqws2_mdig_apply_dry_apply`, `nfqws2_mdig_apply`), LinFix `1.0.6`.

**Ничего из этого плана автоматически не применяется.** Текущий безопасный режим: `nothing applied`, `nfqws2_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `system_dns_changed=false`, `apply_all=false`, `scope=zapret_only`, no silent system-DNS fallback, no raw DNS saved, no secrets. Real apply — отдельный явный шаг с `explicit_confirm=true`, root/helper, backup+verify, explicit restart, smoke + UDP53/`80-dns-intercept`, rollback.

См. также: `docs/DNS-SECTION-PLAN-2026-12-02.md`, `src/linfix/data/help/dns-routing.md`, `src/linfix/api.py`, `src/linfix/dns.py`, `src/linfix/helper.py`, `src/linfix/gtk/screens/dns.py`.

---

## Каноническая нумерация (одинаковая во всех документах, соответствует реальным этапам работы)

**Это один и тот же список в `docs/DNS-SECTION-PLAN-2026-12-02.md`, `docs/DNS-ROUTING-LAUNCH-PLAN-2026-12-03.md`, `src/linfix/data/help/dns-routing.md`.** Номера и названия совпадают; не вводить отдельную параллельную нумерацию. Оригинальные пункты `docs/DNS-SECTION-PLAN-2026-12-02.md` «Порядок реализации» `1`–`7` = этапы `1`–`7`. `0.` — setup/инварианты, не отдельный этап roadmap. `nfqws2 + mdig` операции — подпункты реального этапа `3.`/`4.`, не отдельные top-level.

- **`nfqws2_mdig_dry_run` = `3.1`, не «шаг 1».**
- **`nfqws2_mdig_backup_preview` = `3.2`.**
- **`nfqws2_mdig_apply_dry_apply` = `3.3`** (no-change; не путать с `4.1` real apply).
- **`nfqws2_mdig_apply_readiness` = `3.4`.**
- **`80-dns-intercept` + `nftables` nfqws2 DNS extraction = `3.5`, не top-level `5`.**
- **`systemd-resolved` per-domain routing = `3.6`, не top-level `8`.**
- **`nfqws2_mdig_apply` REAL = `4.1`.** **verify after real apply = `4.2`.**
- **`apply_all`/`system_all` = `5`.** **per-app DNS = `6`.** **protocol hardening = `7`.**
- **`nfqws2_changed=true` only `4.1` real apply + verify + smoke + rollback; restored `nfqws2_changed=false`. `nfqws2_mdig_smoke.ok`=`3.1` rc0, не `nfqws2_changed`.**

---

## 0. Подготовка / инварианты (setup; не отдельный этап `1`)

- `scope=zapret_only`, `apply_all=false`, `nothing applied`, `nothing_applied=true`, `nfqws2_changed=false`, `mdig_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `system_dns_changed=false`, `tgwsproxy_changed=false`, no silent system-DNS fallback, no silent custom→system, no silent downgrade, no raw DNS saved, no secrets, no arbitrary shell.
- `nfqws2` остаётся на **своём** system DNS; **system DNS не меняется**; custom DNS только для `mdig`/`nfqws2+mdig` и проверок LinFix, **не** system DNS; `nfqws2` filtering `--hostlist/--ipset/--filter-*` отдельно от DNS. `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager, `nftables`, ipset/hostlist, TgWsProxy не меняются в safe.
- `kws2.*`/`kws4.*`, TgWsProxy/CF, telegram excluded; `limit∈{5,10,20}` no `all`; `service=zapret|zapret2`; `nfqws2_base=/opt/zapret2`; `qnum` из `/opt/zapret2/config` default 200; `ipset_name=zapret-ip`, `ipset6_name=zapret-ip6`; `mdig --family=4|6|46`, no raw DNS; custom `mdig` needs IP server; `MDIG_MAX_DOMAINS=20`, `MDIG_DNS_FAMILIES=("4","6")`.
- `nfqws2` droproot `UID=2147483647` (`0x7FFFFFFF`, `can_drop_root`, `params.uid=params.gid[0]=0x7FFFFFFF`, `droproot=true`); `test_list_files` `file_open_test(O_RDONLY)` `--hostlist`/`--ipset` после `setuid`; private `0700` temp нечитаем → `file_open_test` + `cannot access hostlist`; baseline `nfqws2 --dry-run` без hostlist ≠ smoke; **LinFix `1.0.6 os.chmod(tmp_path,0o755)`**; temp/applied readable after drop; `nfqws2 --dry-run` после apply ловит perm.
- `nfqws2_mdig_smoke.ok` = **rc0 `nfqws2 --dry-run`, NOT mdig IP**; `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke` separate; `nfqws2_changed=true` only `4.1`.
- **Оси/не путать:** (1) `linfix_only`/app-only vs `system`; (2) `global` vs `per_network`; (3) `plain`/`dot`/`doh`. Отдельно: **(а) `nfqws2 + mdig` zapret-only `nfqws2_changed`**, **(б) `80-dns-intercept`+`nftables` nfqws2 DNS extraction `nftables_changed`**, **(в) `systemd-resolved` per-domain `system_dns_changed`**, **(г) `apply_all`/system-all `apply_all`**, **(д) per-app DNS**. Custom DNS ≠ менять system DNS; `nfqws2_changed` ≠ `nftables_changed` ≠ `system_dns_changed` ≠ `apply_all`; per-app ≠ per-domain; `nfqws2` per-app not native; `nfqws2 + mdig` ipset ≠ nfqws2 seeing DNS (`3.5`).

---

## 1. Custom DNS + arbitrary domain list (safe first)

**1. Custom DNS + arbitrary domain list, safe first.** Original `docs/DNS-SECTION-PLAN-2026-12-02.md` `1`. LinFix `1.0.6`; safe.

**Implemented (safe `1.0.6`):**
- `mdig -f`, stdin, `@server`, `dig`, `dns.check_provider`, `A/AAAA`; **arbitrary valid cleaned domain list** (`dns.mdig_custom_resolve`, `linfix-mdig-wrapper`; `_clean_domain`, no wildcard, no IP-as-domain; not apps; not `kws2/kws4`-auto-filtered here; `kws2/kws4`+TgWsProxy exclusion is `nfqws2`-path `3.1`, not stage `1` raw);
- **no system changes**; no silent system-DNS fallback; **no silent custom→system**; no silent downgrade; no raw DNS persisted; no secrets; no arbitrary shell; nothing applied;
- **no `all`; `max 5/10/20`** for `nfqws2_mdig_dry_run`/`mdig_dns_dry_run` (`limit`); **`max_domains` cap `MDIG_MAX_DOMAINS=20`** for raw `mdig_custom_resolve`/wrapper; `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `tgwsproxy_changed=false`, `raw_dns_saved=false`, `apply_all=false`, `nothing_applied=true`;
- **output contract `tested_domain`, `tested_dns_server`, `dns_protocol`, `timing_ms`, `ok`, `error`** (real `time.monotonic`, not fake; `dns_server` kept for compatibility; per-domain `results[]`; `mdig_custom_resolve`, `mdig_dns_dry_run`, `check_provider`, `mdig_wrapper`);
- `nfqws2 + mdig` `nfqws2_mdig_dry_run` `3.1` safe (`nfqws2_mdig_smoke.ok`=rc0 NOT IP, `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke`, `1.0.6 os.chmod`, `nfqws2_changed=false`) — **separate `scope=zapret_only`, `kws2/kws4`+TgWsProxy/CF+telegram excluded**; `nfqws2` own system DNS; `nfqws2_changed=false until separate apply` (`4.1`); `nfqws2` filtering `--hostlist/--ipset` separate.

**Остаток (не блокирует безопасную часть; см. `3.1`,`3.5`,`4`,`7`):** `nfqws2_mdig_dry_run.output` не равен stage-`1` output (`mdig_custom_dry_run` subset; `nfqws2_mdig_smoke`,`mdig_system_smoke`); `nfqws2`-path `scope=zapret_only` + exclusions; `tested_domain` top-level `null` for multi (`results[]`); `dns_protocol` mdig-channel `plain` (`dot`/`doh` отдельно `check_provider`, no silent); `nfqws2_changed=true` only `4.1`; `nfqws2` system DNS not changed.

---

## 2. `mdig` custom DNS wrapper

**2. `mdig` custom DNS wrapper.** Original `docs/DNS-SECTION-PLAN-2026-12-02.md` `2`. LinFix `1.0.6`; safe. Builds on `1`.

**Implemented (safe `1.0.6`):**
- official **`mdig --dns-make-query=<domain> [--family=4|6]`** + **`mdig --dns-parse-query`** (`mdig --family=4|6|46`, `@server`, `+tcp`);
- `mdig --dns-make-query | <arbitrary custom transport> | mdig --dns-parse-query`; **custom transport** = pure-Python raw plain-DNS relay `_send_plain_dns` to explicit IP server, **instead of `dig`/system DNS**, no silent system-DNS fallback, no silent downgrade, no raw DNS persisted/returned, raw in memory only; `dns_protocol=plain`, `dns_port=53`, `tcp`, no system change; truncated UDP→TCP once (no system fallback);
- **packaged wrapper** `linfix-mdig-wrapper` (`src/linfix/mdig_wrapper.py`, `[project.scripts]`, `python3 -m linfix.mdig_wrapper`, `linfix-mdig-wrapper/v1`); `mdig_make_query`, `mdig_parse_query`, `send_plain_dns`, `mdig_custom_resolve`, `check_provider`; arbitrary domains, `-f`, stdin, no `all`, cap ≤20, explicit IP `--server`, `--mdig`, `--tcp`, `--schema`; **no arbitrary shell from config**; **`MDIG` not set**; custom `MDIG` **only if a service explicitly uses it** (LinFix does not); **`nfqws2_changed=false until separate apply` (`4.1`)**; `mdig_changed=false`, `system_dns_changed=false`, nothing applied; no `nfqws2` change/restart;
- `dns.check_provider(plain|dot|doh, no fallback)` separate; `dns_protocol=plain|dot|doh`, `dig`, no silent downgrade/fallback; **not silently combined with mdig `--dns-parse-query`.**

**Остаток:** `mdig --dns-make-query` + **custom `dig`** + `mdig --dns-parse-query`, **`dot`/`doh` inside mdig-channel + `mdig --dns-parse-query`**, **raw DNS wire/RFC8484 fallback if `dig` unavailable** не добавлены (`dig` not used in `mdig_custom_resolve`; pure-Python relay; `dot`/`doh` отдельно `check_provider`, no fallback); `nfqws2` DNS extraction plain UDP53 (`3.5`); `nfqws2_changed=true` only `4.1`.

---

## 3. Zapret-only `nfqws2` integration (`nfqws2 + mdig`) — safe → отдельно `3.5`,`3.6`

Оригинальный пункт `docs/DNS-SECTION-PLAN-2026-12-02.md` `3`. `nfqws2 + mdig` **не** «только домены Zapret» per se, но LinFix `scope=zapret_only`; `mdig` arbitrary; `nfqws2 + mdig` smoke not only `dig`; `nfqws2_changed=false` until `4.1`. Операционные подэтапы (реальный порядок):

### 3.1 `nfqws2_mdig_dry_run` — A2 SAFE dry-run; **работает**; `nothing applied`; no root для этого подэтапа
- baseline `nfqws2 --dry-run --qnum=N`; `nfqws2_mdig_smoke` `nfqws2 + mdig` `nfqws2 --dry-run --hostlist=<tmp> --ipset=<tmp>` temp; `nfqws2_mdig_smoke.ok`=rc0 NOT IP; `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke`; `mdig --family=46`→temp; read-only `80-dns-intercept`/UDP53; custom `mdig_dns_dry_run` no silent fallback; `nfqws2_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `system_dns_changed=false`, `apply_all=false`, `scope=zapret_only`. `1.0.6 os.chmod(tmp_path,0o755)`. (GTK `⏳ Safe dry-run nfqws2 + mdig`.)

### 3.2 `nfqws2_mdig_backup_preview` — read-only A2 apply-prep; `nothing_applied=true`
- `backup_dir` `/var/lib/linfix/backups/nfqws2-mdig`, `backup_targets`, `apply_gates`, `rollback_plan`, `nfqws2 --dry-run`, `80-dns-intercept` read-only; **`backup_root` not created in safe slice**; `nfqws2_changed=false`, no restart, no `nftables`/ipset/hostlist change, no raw DNS/secrets; no `apply_all`. (GTK `⏳ backup preview nfqws2 + mdig`.)

### 3.3 `nfqws2_mdig_apply_dry_apply` — **no-change pipeline**, no root; `nothing_applied=true`
- `nfqws2_mdig_apply_readiness` + `nfqws2_mdig_dry_run` + `nfqws2_mdig_backup_preview`; temp `mdig` ipset4/ipset6; **`nfqws2 --dry-run` кандидат ДО трогания system ipset**; `temp_candidate_ok`; `would_write` `/opt/zapret2/ipset/zapret-ip.txt`+`zapret-ip6.txt`; `would_restart=false`, `would_enable_80_dns_intercept=false`, `would_change_nftables=false`; `readiness_ok_for_dry_apply` vs `readiness_ok_for_real_apply`; `mdig_dns_mode`; `nfqws2_changed=false`; `no_root_required_for_dry_apply=true`, `helper_required_for_real_apply=…`; root-only blocker `root/helper required…` excluded for no-change, **not** real apply. (GTK `⏳ dry-apply nfqws2 + mdig`.) `1.0.6 os.chmod(tmp_path,0o755)`.

### 3.4 `nfqws2_mdig_apply_readiness` — read-only; `not_gtk_wired=true`, `not_executed=true`, `nfqws2_changed=false`, `nothing_applied=true`
- `nfqws2_mdig_dry_run`+`nfqws2_mdig_backup_preview`+service active read-only+root; `ok`, `blockers`, `warnings`, `service_active_before`, `root`, `helper_required`, `nfqws2_base`, `qnum`, `nfqws2_mdig_dry_run`, `backup_prep`, `nfqws2_mdig_apply.requires`. `nfqws2_mdig_apply.requires`: `explicit_confirm=true`, `root/helper`, `dry-run first`, `backup verify before change`, `nfqws2 --dry-run`, `nfqws2 + mdig smoke`, `UDP53/80-dns-intercept smoke`, `explicit restart`, `rollback`. `nfqws2_changed=true only after real nfqws2_mdig_apply success; restored false on rollback`. (GTK `⏳ readiness nfqws2 + mdig`.)

### 3.5 `80-dns-intercept` + `nftables` `nfqws2` DNS extraction — **отдельный подэтап; не в safe dry-run; `nfqws2_mdig_apply` НЕ включает; not implemented; `nftables_changed=false`, `would_change_nftables=false`, `would_enable_80_dns_intercept=false`, `nftables_changed=false`; read-only `_audit_80_dns_intercept`**
Если цель `nfqws2` видеть DNS: `init.d/custom.d/80-dns-intercept` (`script_example_available=true`, сейчас `script_active_in_custom_d=false`); `nftables`/`iptables mangle` `udp sport 53→NFQUEUE qnum`, queue-bypass; `nfqws2` ordering; `DESYNC_MARK`/`filter-mark`; `wf-filter-lan=0`, `wf-filter-loopback=0`, `wf-udp-in`; `127.0.0.53`; UDP/TCP53; **plain only, no DoT/DoH**; `zapret_custom_firewall_nft_flush`; backup `nft list ruleset` + `nft -f` rollback; verify `udp_sport_53_rules=true`, ordering, `nfqws2` `dns` extraction; restart `nfqws2` explicit. (`nfqws2_mdig_smoke` + UDP53/`80-dns-intercept` smoke `3.4`,`4.1`.) Если цель только `nfqws2+mdig` ipset — можно отложить, но без `3.5` `nfqws2` не увидит DNS.

### 3.6 `systemd-resolved` per-domain routing — plan item 3; **не реализовано**; system DNS не меняется
per-link/per-interface `~domain` routing только Zapret-доменов→custom; `nfqws2`-совместимость; `nfqws2_changed=false` отдельно; `system_dns_changed` honest; NOT `~.`, NOT global, NOT per-app; backup/rollback + dry-run + explicit; `systemd-resolved` + `nfqws2` ordering; UDP53 `nfqws2` re-check. (`nfqws2_mdig_apply` не выполняет.)

---

## 4. Safe `nfqws2` apply — `nfqws2_changed=true` ONLY after real apply + verify; backup/rollback; explicit

Оригинальный пункт `docs/DNS-SECTION-PLAN-2026-12-02.md` `4`. Backup current `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager; dry-run; explicit confirmation; restart explicit; rollback; service validation. **safe `3.1`–`3.4` + `3.5` prep first.**

### 4.1 `nfqws2_mdig_apply` REAL `nfqws2 + mdig` (A2 hard-to-undo; **NOT GTK-wired** `not_gtk_wired=true`, `not_executed=true`; **не выполнял**; `nfqws2_changed=true` ONLY after success + verify + smoke + rollback)
- **`explicit_confirm=true`**; **root/helper** (`nfqws2_mdig_apply_helper`, `linfix-helper nfqws2_mdig_apply`/`pkexec /usr/libexec/linfix-helper`, allowlist `nfqws2_mdig_apply`, no arbitrary shell, no silent privilege; helper itself no privileged writes; `explicit_confirm` else `nothing applied`, readiness failed→`nothing applied`, not root→`root/helper required; nothing applied`); `apply_all=false`, `scope=zapret_only`, `service=zapret|zapret2`, `limit∈{5,10,20}`, `restart=false` default; `ipset_name=zapret-ip`,`ipset6_name=zapret-ip6`.
- **safe dry-run FIRST** + `nfqws2_mdig_backup_preview` + `nfqws2_mdig_apply_readiness`; 
- **backup ДО изменения** private `backup_dir/<timestamp-uuid>`; snapshots `nfqws2` `config`, `ipset`, `init.d/custom.d`, `80-dns-intercept.before`, `zapret2.service.d`, `/etc/systemd/resolved.conf`, `/etc/resolv.conf`, `/etc/linfix/config.toml`, `nft list ruleset`→`nft-ruleset.before.txt`, service-active; applied ipset4/6; **verify readable; refuse if backup incomplete**; no history rewrite; no public; no secrets;
- `mdig` custom/system no silent fallback; `nfqws2 --dry-run` candidate **перед** apply; `kws2/kws4`, TgWsProxy/CF excluded; no raw DNS;
- **APPLY**: `nfqws2 --dry-run` ok перед; write `install_dir/ipset/zapret-ip.txt`+`zapret-ip6.txt`+`zapret-hosts.txt`; snapshot applied; `nfqws2_changed=true`, `mdig_changed=true`; `system_dns_changed=false`, `nftables_changed=false`, `nfqws2 system DNS not changed`, `apply_all=false`, `scope=zapret_only`, `mdig` not system-DNS; `nfqws2 --dry-run` applied (readable after droproot `2147483647`);
- **restart `nfqws2` ONLY `restart=true` + explicit**; `systemctl daemon-reload` + `systemctl restart zapret2`; `nfqws2_restart`; failure→rollback; `nfqws2_changed=true` ONLY after real apply + verify;
- **smoke after apply**: `nfqws2 --dry-run`, `nfqws2 + mdig` `nfqws2_mdig_smoke`, `nfqws2_dry_run_applied`, UDP53/`80-dns-intercept` read-only; 
- **rollback on ANY failure**: restore `nfqws2` `config`, `ipset`, applied ipset4/6, `nft -f`, `custom.d`, `zapret2.service.d`, `80-dns-intercept`, resolved/NetworkManager/resolv.conf **(roadmap; code restores `config`,`ipset`,applied,`nft -f`,`custom.d`; `nfqws2_changed=false restored`)**; `nfqws2_changed=false`, `mdig_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `rollback_executed=true`, `rollback_log`, `rollback_available=true`, `backup_dir`. 
- **`nfqws2_changed=false` restored; `nfqws2 + mdig` smoke not `nfqws2_changed`.**

### 4.2 verify after real apply (отдельно; не внутри safe dry-run)
`nfqws2` active; `nfqws2 --dry-run`; `nfqws2_mdig_smoke`; applied ipset + `zapret-hosts.txt`; `nfqws2_changed=true` only now; `system_dns_changed=false`, `nftables_changed=false` (if `3.5` not done), `apply_all=false`, `scope=zapret_only`, no raw DNS/secrets, backups private, `nfqws2 system DNS not changed`, `mdig_changed`, rollback available; site checks separate; rollback restores `nfqws2_changed=false`.

---

## 5. Risky `apply_all` / `system_all` (plan `5`; **не реализовано**; `apply_all=false`)

Менять **system DNS** ОС, не route all traffic. `nmcli`/`systemd-resolved`, IPv4+IPv6, `ignore-auto-dns`, stub `127.0.0.53`, VPN/captive; backup/rollback; explicit; default off; no silent; `apply_all=false`, `system_dns_changed` honest, `nfqws2_changed` separate; **not implemented**. Не путать `nfqws2 + mdig` `nfqws2_changed=true` (`4.1`) с system DNS.

## 6. Per-app DNS (plan `6`; **не реализовано**)

App discovery + domain extraction + secret-safe output; not per-domain `3.6`; `nfqws2` per-app not native; separate network namespace per app + own `systemd-resolved`/`dnsmasq` + mounted `resolv.conf`; `unshare`/`bwrap`/`firejail`; per-app DNS proxy; `nftables` output by uid/gid/cgroup + `TPROXY`/`REDIRECT`; `LD_PRELOAD` not robust; per-app exclusions TgWsProxy; backup/rollback + tests.

## 7. Optional protocol hardening (plan `7`; **не реализовано**)

`dns_protocol=plain|dot|doh`, `DNSSEC`, `bootstrap`, `tls_name`, endpoint validation; no silent downgrade/fallback; raw DNS wire/RFC8484 fallback; `nfqws2` DNS extraction **plain UDP53** (`3.5`); mdig custom plain currently; `dns.check_provider` `plain|dot|doh` separate; `P5 dns_fingerprint`.

---

## Безопасные инварианты

`nothing applied`/`nothing_applied=true`, `nfqws2_changed=true only real nfqws2_mdig_apply success + explicit_confirm + root/helper + backup verify + smoke + rollback`, `nfqws2_changed=false` default + restored on rollback, `mdig_changed=false`, `system_dns_changed=false`, `nftables_changed=false`, `tgwsproxy_changed=false`, `nfqws2_restart=false` (restart only explicit `4.1`), `apply_all=false`, `scope=zapret_only`, `nfqws2 system DNS not changed`, `mdig` not system-DNS, no silent system-DNS fallback, no silent custom→system, no silent downgrade, no raw DNS persisted, no secrets, no arbitrary shell, no public, no history rewrite, backups private, `kws2/kws4`+TgWsProxy/CF excluded, `limit 5/10/20`, `nfqws2` `UID=2147483647` readable lists, baseline `nfqws2 --dry-run` ≠ smoke, `nfqws2_mdig_smoke.ok`=rc0 not IP, `nfqws2_changed=true` ≠ `nfqws2_mdig_smoke`.

## Текущая реальная позиция

**`0` ✅; `1` safe `1.0.6` (residual `3.1`/`3.5`/`4`/`7`); `2` packaged safe `1.0.6` (residual `dig`/`dot`/`doh`-mdig + raw-DNS fallback); `3.1` ✅; `3.2`,`3.3`,`3.4` ✅ safe read-only/no-change; `3.5` ❌ (read-only audit); `3.6` ❌; `4.1` реализован но **not executed**, `not_gtk_wired`; `4.2` ❌; `5`,`6`,`7` ❌.** `nothing applied`, `nfqws2_changed=false`, `apply_all=false`, `nfqws2_mdig_smoke=true` после `1.0.6`. (Тесты `1.0.6`: **605 OK**.)

## Практически сейчас

После `3.1` (`nfqws2_mdig_smoke=true`) → **`3.2` `nfqws2_mdig_backup_preview`** → **`3.3` `nfqws2_mdig_apply_dry_apply`** → **`3.4` `nfqws2_mdig_apply_readiness`**. Всё no-change, `nothing applied`, `nfqws2_changed=false`. Затем **`3.5`** separate, затем **`4.1` `nfqws2_mdig_apply` separate явно** (`explicit_confirm=true`, root/helper, `scope=zapret_only`, `apply_all=false`, backup+verify, dry-run first, `restart=true` only explicit, smoke UDP53, rollback, `nfqws2_changed=true` only after success, `nfqws2_changed=false` restored), затем **`4.2`**. `5/6/7` separate later. **Ничего не применяем без явного разрешения.**
