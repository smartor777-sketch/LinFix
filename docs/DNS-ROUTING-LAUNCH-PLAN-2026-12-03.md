# Пошаговый запуск DNS-роутинга (LinFix `nfqws2 + mdig`, `nfqws2_mdig_*`)

Дата: 2026-12-03  
Статус: **private working plan** (дополняет `docs/DNS-SECTION-PLAN-2026-12-02.md`; не публиковать в public)  
Код: LinFix **1.0.6**, `main` @ `ccbd264`. `nfqws2` v1.0.8 (`/opt/zapret2/nfq2/nfqws2`, Linux local) / v1.0.6 (`dev`).  
Повод: `nfqws2_mdig_smoke=false` → `UID=2147483647`, `file_open_test`, `cannot access hostlist`; исправлено `os.chmod(tmp_path, 0o755)` (`nfqws2_mdig_dry_run`, `nfqws2_mdig_apply_dry_apply`, `nfqws2_mdig_apply`), commit `1.0.6`.  

**Ничего из этого плана автоматически не применяется.** Текущий безопасный режим: `nothing applied`, `nfqws2_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `system_dns_changed=false`, `apply_all=false`, `scope=zapret_only`, no silent system-DNS fallback, no raw DNS saved, no secrets. Real apply — отдельный явный шаг с `explicit_confirm=true`, root/helper, backup+verify, explicit restart, smoke + UDP53/`80-dns-intercept`, rollback.

См. также: `docs/DNS-SECTION-PLAN-2026-12-02.md` («Порядок реализации» 1→7), `src/linfix/data/help/dns-routing.md`, `src/linfix/api.py` (`nfqws2_mdig_dry_run`, `nfqws2_mdig_backup_preview`, `nfqws2_mdig_apply_readiness`, `nfqws2_mdig_apply_dry_apply`, `nfqws2_mdig_apply`, `nfqws2_mdig_apply_helper`, `_nfqws2_dry_run`, `_audit_80_dns_intercept`, `_mdig_system_smoke`), `src/linfix/helper.py` (`action_nfqws2_mdig_apply`, allowlist `nfqws2_mdig_apply`), `src/linfix/gtk/screens/dns.py`.

---

## Текущее состояние

- `nfqws2_mdig_smoke=true` (`nfqws2 --dry-run` rc=0 + `nfqws2 + mdig` smoke), baseline `nfqws2 --dry-run` ok, `nfqws2_mdig_dns_ok=true`, `ipset_loaded=true`, `mdig_system_smoke.ok=true`. `nfqws2_mdig_smoke.ok` = **rc0 `nfqws2 --dry-run`, НЕ «mdig нашёл IP»**.
- `nfqws2_mdig_smoke=false`, `nfqws2_changed=false`, `nothing applied` случалось при `nfqws2` `can_drop_root()` (например, **root**): `nfqws2` `init_params()` ставит `uid=gid=0x7FFFFFFF` (**=2147483647**), `droproot=true`; в `--dry-run` после `droproot`/`dropcaps` `test_list_files()` `file_open_test(O_RDONLY)` на `--hostlist`/`--ipset`; private `tempfile.TemporaryDirectory` **0700** нечитаем для `2147483647` → `file_open_test: Permission denied` + `cannot access hostlist`, rc=1. Baseline без `--hostlist`/`--ipset` проходит. **Исправлено** `os.chmod(tmp_path, 0o755)`. (При root с `umask 077` дополнительно учитывать читаемость самих temp-файлов; `nfqws2 --dry-run` после apply это ловит.)
- `nfqws2_changed=true` ТОЛЬКО после реального `nfqws2_mdig_apply` успеха; restored `nfqws2_changed=false` on rollback. `nfqws2_mdig_smoke.ok` НЕ означает `nfqws2_changed`.
- `80-dns-intercept`: **не активен** (`script_active_in_custom_d=false`, `udp_sport_53_rules=false`, `nftables_changed=false`, `would_enable_80_dns_intercept=false`, `would_change_nftables=false`); `_audit_80_dns_intercept` **read-only**; пример `/opt/zapret2/init.d/custom.d.examples.linux/80-dns-intercept`.
- `nfqws2_mdig_apply` реализован + `nfqws2_mdig_apply_helper` + `linfix-helper nfqws2_mdig_apply`, **`not_gtk_wired=true`**, `not_executed=true`; GTK в safe-режиме: `nfqws2_mdig_dry_run`, `nfqws2_mdig_backup_preview`, `nfqws2_mdig_apply_readiness`, `nfqws2_mdig_apply_dry_apply`.
- Тесты LinFix `1.0.6`: `PYTHONPATH=src python3 -m unittest discover -s tests -q` → **605 OK**.

---

## Три оси + что НЕ путать (не путать «DNS-роутинг»)

1. **Где применяется DNS:** `linfix_only`/app-only (custom DNS только для проверок LinFix; system DNS не меняется) ⟷ `system` (менять system DNS ОС). Взаимоисключающе для одного профиля; комбинация «LinFix custom + system DNS остаётся» возможна. В текущей сборке system DNS **не меняется**.
2. **Какие сети:** `global` ⟷ `per_network` (+fallback/override). `scope=zapret_only` здесь не значит per-network. Per-network P5 cache ≠ custom per-network DNS. Per-app DNS — отдельно, не реализовано.
3. **Протокол:** `plain` (UDP/TCP53) ⟷ `dot` (853) ⟷ `doh` (443); `DNSSEC` отдельно. **no silent downgrade/fallback**. `nfqws2` DNS extraction работает только по **plain UDP source port 53**, не DoT/DoH.

**Оси «что применяется» (не смешивать):**

- **(а) `nfqws2 + mdig` Zapret-only (`nfqws2_mdig_*`, `scope=zapret_only`)**: резолвить только домены Zapret-списка → temp/applied ipset (`zapret-ip.txt`/`zapret-ip6.txt`, `zapret-hosts.txt`); `kws2/kws4` + TgWsProxy/CF excluded; `apply_all=false`; `nfqws2` остаётся на **своём** system DNS; `nfqws2` filtering `--hostlist/--ipset/--filter-*` отдельно от DNS; custom DNS только для `mdig`, **не** для `nfqws2`, **не** system DNS; `mdig` custom ≠ все приложения. `nfqws2_changed=true` (A2) ≠ `system_dns_changed`.
- **(б) `80-dns-intercept` + nftables `nfqws2` DNS extraction**: `nftables/iptables mangle` `udp sport 53 → NFQUEUE qnum`, queue-bypass; ordering; `DESYNC_MARK`/`filter-mark`; `wf-filter-lan=0`/`wf-filter-loopback=0`; `wf-udp-in`; stub `127.0.0.53`; UDP/TCP53; DoT/DoH exclusion; `zapret_custom_firewall_nft_flush`. Сейчас read-only audit; `nftables_changed=false`. Отдельный шаг, **не автоматизировано**.
- **(в) `systemd-resolved` per-domain routing**: per-link/per-interface `~domain` routing только Zapret-доменов → custom DNS; `nfqws2`-совместимость; НЕ `~.`, НЕ global, НЕ per-app. `system_dns_changed` отдельно. **Не реализовано.**
- **(г) `apply_all` / `system_all`**: менять **system DNS** всей ОС. `apply_all=false`; `system_dns_changed` honest. **Не реализовано.** Отдельный risky шаг.
- **(д) per-app DNS**: discovery + domain extraction + namespaces/proxy/`nftables` uid/gid/`TPROXY`. **Не реализовано.**
- Custom DNS = **не** автоматически менять system DNS; `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager, `TgWsProxy`, `apply_all`, routing — отдельные уровни.

---

## Отношение к `docs/DNS-SECTION-PLAN-2026-12-02.md` «Порядок реализации»

- **1. Custom DNS + arbitrary domain list (safe first)** — `mdig -f`/stdin/`dig`, `dns.check_provider`, A/AAAA, `tested_domain`, `tested_dns_server`, `dns_protocol`, `timing_ms`, `ok`, `error`, `max 5/10/20`, no `all`, no system changes, no silent fallback. В `1.0.6` `nfqws2_mdig_dry_run` + `mdig_dns_dry_run`; arbitrary `mdig` list ≠ list apps; `nfqws2_changed=false`.
- **2. `mdig` custom DNS wrapper** — `mdig --dns-make-query` + custom `dig`/DoT/DoH + `mdig --dns-parse-query`; packaged; no arbitrary shell; custom `MDIG` only if service explicitly uses; `nfqws2_changed=false` until separate apply. **Частично** (`dns.mdig_custom_resolve`, no silent fallback); packaged wrapper не добавлен.
- **3. Zapret-only `nfqws2` integration** — per-domain routing only Zapret; `mdig` custom for hostlist resolution; `systemd-resolved` per-domain + `nfqws2` compat; TgWsProxy/CF excluded; `nfqws2 + mdig` smoke (не только `dig`); `80-dns-intercept`, UDP/TCP53, `nfqws2` `dns` extraction. **Частично**: `nfqws2 + mdig` smoke ✅; `80-dns-intercept`/nftables enabling ❌ (read-only audit); `systemd-resolved` per-domain ❌.
- **4. Safe `nfqws2` apply** — `nfqws2_changed=true` only after real apply; backup current `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager; dry-run; explicit confirmation; restart explicit; rollback; service validation. **Частично**: safe dry-run/backup-prep/readiness/dry-apply ✅; `nfqws2_mdig_apply` ✅; `mdig` backup `MDIG`/wrapper, `systemd-resolved`/NetworkManager backup+restore in code not invoked for those (only snapshots + plan), `80-dns-intercept` enabling not performed; GTK not wired for real apply.
- **5. Risky `apply_all` / `system_all`** — system DNS; `nmcli`/`systemd-resolved`, IPv4+IPv6, `ignore-auto-dns`, VPN/captive, backup/rollback, default off, no silent. **Не реализовано.**
- **6. Per-app DNS** — **не реализовано.**
- **7. Optional protocol hardening** — `dns_protocol=plain|dot|doh`, `DNSSEC`, `bootstrap`, `tls_name`, endpoint validation, no silent downgrade, raw DNS wire/RFC8484 fallback. **Не реализовано** для real system; `nfqws2` DNS extraction plain UDP53.

---

## Пошаговый запуск (безопасный порядок)

Считаем цель **(а) `nfqws2 + mdig` Zapret-only `nfqws2_changed=true`** (не менять system DNS, не `apply_all`, не `80-dns-intercept` если не оговорено отдельно). Каждый шаг отдельно; автоматически ничего не применяется.

### Шаг 0 — область и инварианты (зафиксировать)

- `scope=zapret_only`, `apply_all=false`, `nfqws2` system DNS **не меняем**, no silent system-DNS fallback, no silent custom→system fallback, no silent downgrade, no raw DNS saved, no secrets (`network_key`/`dns_fingerprint` SHA-256; raw SSID/MAC/IP/UUID/resolver не сохраняются/не выводятся; backups private), no arbitrary shell.
- `kws2.*`/`kws4.*` + TgWsProxy/CF excluded; `limit∈{5,10,20}`; `service=zapret|zapret2`; `nfqws2_base=/opt/zapret2`; `qnum` из `/opt/zapret2/config` (default 200); `ipset_name=zapret-ip`, `ipset6_name=zapret-ip6`.
- Custom DNS (`dns.mode=custom`) только для `mdig`/`nfqws2+mdig` и проверок LinFix; custom требует IP-сервер; **no silent system-DNS fallback**; `nfqws2_dns`: `nfqws2` currently uses own system DNS; **nfqws2 NOT changed**.
- `nfqws2` droproot `UID=2147483647` → `--hostlist`/`--ipset` readable после setuid (`test_list_files`); `nfqws2_mdig_smoke.ok`=rc0; `nfqws2 --dry-run` после apply ловит perm-проблемы.

### Шаг 1 — `nfqws2_mdig_dry_run` (A2 SAFE dry-run; **уже работает**, `nothing applied`, no root для этого шага; GTK `⏳ Safe dry-run nfqws2 + mdig`)

- baseline `nfqws2 --dry-run --qnum=N`;
- `nfqws2 + mdig` smoke `nfqws2 --dry-run --hostlist=<tmp> --ipset=<tmp>` (private temp; `1.0.6 os.chmod(tmp_path,0o755)`; temp only); `nfqws2_mdig_smoke.ok`=rc0, **NOT mdig IPs**; отдельно `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke`;
- `mdig --family=46` → temp ipset (system current; `nfqws2`/`mdig` NOT changed; custom `mdig_dns_dry_run`, no silent fallback);
- read-only `80-dns-intercept`/UDP53 audit.
- `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `nothing applied`.
- Требуется `nfqws2`+`mdig`; `limit` 5/10/20; `hostlist не определён`/`нет допустимых Zapret-доменов` → error; `nfqws2_changed=false`.

### Шаг 2 — `nfqws2_mdig_backup_preview` (read-only A2 apply-prep; `nothing_applied=true`; GTK `⏳ backup preview nfqws2 + mdig`)

- `backup_dir` = `dns.default_state_dir()/backups/nfqws2-mdig` (`/var/lib/linfix/backups/nfqws2-mdig`); **`backup_root` ещё не создаётся** в safe-слайсе; private; no secrets;
- `backup_targets` (read-only checked): `nfqws2` `config`, `zapret2.service.d`, `mdig`, `mdig_wrapper`, `hostlists` `ipset`, `ipset_nftables`, `nftables_ruleset` snapshot, `80-dns-intercept`, `/etc/systemd/resolved.conf`+`resolvectl`, NetworkManager DNS, `/etc/resolv.conf`, `/etc/linfix/config.toml`, `/var/lib/linfix`;
- `apply_gates` + `rollback_plan`; `nfqws2 --dry-run`; `nfqws2_changed=false`, `nfqws2_restart=false`, no restart, no `nftables`/ipset/hostlist change, no raw DNS, `apply_all=false`, `scope=zapret_only`.

### Шаг 3 — `nfqws2_mdig_apply_dry_apply` (**no-change full pipeline**, no root; GTK `⏳ dry-apply nfqws2 + mdig`, `nothing_applied=true`)

- `nfqws2_mdig_apply_readiness` + `nfqws2_mdig_dry_run` + `nfqws2_mdig_backup_preview`;
- temp `mdig` ipset4/ipset6; **`nfqws2 --dry-run` на кандидате ДО трогания system ipset**; `temp_candidate_ok`;
- `would_write` = [`/opt/zapret2/ipset/zapret-ip.txt`, `/opt/zapret2/ipset/zapret-ip6.txt`]; `would_restart=false`; `would_enable_80_dns_intercept=false`; `would_change_nftables=false`;
- `readiness_ok_for_dry_apply` vs `readiness_ok_for_real_apply`; `readiness_blockers`/`real_apply_blockers`; blocker `root/helper required…` исключается для no-change (**не** означает real apply без root);
- `mdig_dns_mode` system/custom/custom_failed; `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `nftables_changed=false`, `nfqws2_restart=false`, `apply_all=false`, `raw_dns_saved=false`, `no_silent_system_dns_fallback=true`, `no_root_required_for_dry_apply=true`, `helper_required_for_real_apply=…`. `1.0.6 os.chmod(tmp_path,0o755)`.

### Шаг 4 — `nfqws2_mdig_apply_readiness` (read-only; GTK `⏳ readiness nfqws2 + mdig`; `nfqws2_changed=false`, `nothing_applied=true`, `not_executed=true`, `not_gtk_wired=true`)

- `nfqws2_mdig_dry_run` + `nfqws2_mdig_backup_preview` + service active read-only + root check;
- `ok` + `blockers` (`nfqws2`/`mdig` не найден; `nfqws2 + mdig` dry-run не ok; `backup-prep` не ok; `root/helper required for real apply; current process not root; no silent privilege`); `warnings` (`service not active; would restart only if restart=true + explicit confirm after backup`); `service_active_before`; `root`, `helper_required`; `nfqws2_base`, `qnum`, `nfqws2_mdig_dry_run`, `backup_prep`, `nfqws2_mdig_apply.requires`, `apply_all=false`, `scope=zapret_only`, `nfqws2_restart=false`, `nftables_changed=false`, `system_dns_changed=false`, `mdig_changed=false`, `nfqws2_changed=false`.
- `nfqws2_mdig_apply.requires`: `explicit_confirm=true`, `root/helper`, `dry-run first`, `backup verify before change`, `nfqws2 --dry-run`, `nfqws2 + mdig smoke`, **`UDP53/80-dns-intercept smoke`**, `explicit restart`, `rollback`. `nfqws2_changed`: `true only after real nfqws2_mdig_apply success; restored false on rollback`.
- На `dev`/root `root=true`, `helper_required=false`. (root-blocker исключается отдельно для `nfqws2_mdig_apply_dry_apply`.)

### Шаг 5 — отдельное решение **`80-dns-intercept` + nftables** (НЕ в safe dry-run; `nfqws2_mdig_apply` **не включает**; `nftables_changed=false`, `would_change_nftables=false`, `would_enable_80_dns_intercept=false`)

Если цель — `nfqws2` **DNS extraction** (`nfqws2` видит DNS-ответы):

- включить zapret2 custom `init.d/custom.d/80-dns-intercept` (`script_example_available=true`, сейчас `script_active_in_custom_d=false`);
- `nftables`/`iptables mangle` `udp sport 53 → NFQUEUE qnum`, queue-bypass; **nfqws2 ordering**; `DESYNC_MARK`/`filter-mark`; `wf-filter-lan=0`, `wf-filter-loopback=0`, `wf-udp-in`; stub `127.0.0.53`; UDP/TCP53; DoT/DoH exclusion; `zapret_custom_firewall_nft_flush`; 
- **backup `nft list ruleset` + rollback `nft -f`**; verify `udp_sport_53_rules=true`, `nfqws2` ordering, `nfqws2` `dns` extraction; restart `nfqws2` explicit;
- `nftables_changed=false` до этого отдельного шага; `_audit_80_dns_intercept` read-only. **Не автоматизировано в LinFix.** (Если цель только `nfqws2 + mdig` ipset из DNS — шаг можно отложить; но без пакетов к NFQUEUE `nfqws2` не увидит DNS.)

### Шаг 6 — **REAL `nfqws2_mdig_apply`** (A2, hard-to-undo; `nfqws2_changed=true` только здесь после успеха; **не GTK-wired**, **не выполнял**)

Вызов через privileged helper `pkexec /usr/libexec/linfix-helper nfqws2_mdig_apply …` / `linfix-helper nfqws2_mdig_apply`, `nfqws2_mdig_apply_helper`, allowlist `nfqws2_mdig_apply`, no arbitrary shell. Обязательно:

1. **`explicit_confirm=true`** (`--explicit-confirm`); иначе `nothing applied`, `nfqws2_changed=false`.
2. **root/helper** (`util.is_root()`; `nfqws2_mdig_apply_helper`; no silent privilege; `apply_all=false`, `scope=zapret_only`, `service`, `limit∈{5,10,20}`; `restart=false` по умолчанию). Helper сам не делает privileged writes — gate + call `nfqws2_mdig_apply`.
3. **safe dry-run FIRST** + `nfqws2_mdig_backup_preview` + `nfqws2_mdig_apply_readiness`; readiness failed → `nothing applied`, `nfqws2_changed=false`.
4. **backup ДО изменения** `backup_dir/<timestamp-uuid>`; snapshots: `nfqws2` `config`, `ipset`, `init.d/custom.d`, `80-dns-intercept.before`, `zapret2.service.d`, `/etc/systemd/resolved.conf`, `/etc/resolv.conf`, `/etc/linfix/config.toml`, `nft list ruleset`→`nft-ruleset.before.txt`, service-active; **verify readable; refuse apply if backup incomplete**; no history rewrite; no public; no secrets.
5. `mdig` (custom/system; no silent custom→system fallback; custom→IP server; `mdig_dns_mode`) → temp ipset; `nfqws2 --dry-run` кандидат **перед** apply; `kws2/kws4`, TgWsProxy/CF excluded; no raw DNS.
6. **APPLY** (`changed=true` only after these succeed): писать `install_dir/ipset/zapret-ip.txt` + `zapret-ip6.txt` + `zapret-hosts.txt`; snapshot applied; `nfqws2_changed=true`, `mdig_changed=true`; `system_dns_changed=false`, `nftables_changed=false`, `apply_all=false`, `scope=zapret_only`, `nfqws2 system DNS not changed`, no raw DNS.
7. `nfqws2 --dry-run` на applied ipset (`hostlist + ipset just written/applied`); readable after droproot `2147483647`.
8. **restart `nfqws2` ONLY `restart=true` + explicit**; `systemctl daemon-reload` + `systemctl restart zapret2`; `nfqws2_restart`; failure → rollback. `nfqws2_changed=true` **ONLY after real apply + verify**.
9. **smoke after apply**: `nfqws2 --dry-run`, `nfqws2 + mdig` `nfqws2_mdig_smoke`, `nfqws2_dry_run_applied`, UDP53/`80-dns-intercept` audit (read-only); `nfqws2_changed=true` only now; `system_dns_changed=false`, `nftables_changed=false`.
10. **rollback on ANY failure**: restore `nfqws2` `config`, `ipset`, applied ipset4/6, `nft -f` snapshot, `custom.d`, `zapret2.service.d`, `80-dns-intercept`, resolved/NetworkManager/resolv.conf **(план; в коде восстанавливаются `config`, `ipset`, applied, `nft -f`, `custom.d`)**; `systemctl daemon-reload` + restart `zapret2` only if was running (plan); `nfqws2` `nfqws2 --dry-run` + `nfqws2 + mdig` smoke; `nfqws2_changed=false`, `mdig_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `rollback_executed=true`, `rollback_log`, `rollback_available=true`, `backup_dir`. **`nfqws2_changed=false` restored.**

### Шаг 7 — verify after real apply (отдельно; не внутри safe dry-run)

`nfqws2` active; `nfqws2 --dry-run`; `nfqws2_mdig_smoke`; applied ipset + `zapret-hosts.txt`; `nfqws2_changed=true` only now; `system_dns_changed=false`; `nftables_changed=false` (если шаг 5 не выполнялся); `nothing applied` → нет; `rollback_available=true`; backups private; no secrets; `nfqws2 system DNS not changed`; `mdig` not system-DNS; `apply_all=false`; `scope=zapret_only`; проверки доступности сайтов отдельным шагом. `nfqws2_changed=false` restored on rollback.

### Шаг 8 — `systemd-resolved` per-domain routing (plan item 3; **не реализовано**)

Отдельная фича, если цель **(в)**: per-link/per-interface `~domain` routing только Zapret-доменов → custom DNS; `nfqws2`-совместимость; `nfqws2_changed=false` отдельно; `systemd-resolved` + `nfqws2` порядок; НЕ `~.`, НЕ global system DNS, НЕ per-app; backup/rollback (`resolved.conf`, `resolvectl revert`, restart `systemd-resolved`, `nfqws2` `nfqws2 --dry-run` + UDP53 smoke); dry-run + explicit confirm; `system_dns_changed` honest. Сейчас system DNS **не** меняется.

### Шаг 9 — поздние отдельные пункты плана (НЕ сейчас; `apply_all=false`, `nothing applied`)

- **`apply_all` / `system_all`** (plan 5): менять **system DNS** ОС; `nmcli`/`systemd-resolved`, IPv4+IPv6, `ignore-auto-dns`, stub `127.0.0.53`, VPN/captive; dry-run + backup/rollback + explicit; default off; no silent; `apply_all=false`, `system_dns_changed`, `nfqws2_changed` отдельно; **не реализовано**. `nfqws2 + mdig` `nfqws2_changed=true` **не** равно менять system DNS.
- **`mdig` custom DNS wrapper** (plan 2): `mdig --dns-make-query` + custom `dig`/DoT/DoH + `mdig --dns-parse-query`; packaged; no arbitrary shell; custom `MDIG` только если сервис явно использует; `nfqws2_changed=false` until separate apply.
- **per-app DNS** (plan 6): app discovery + domain extraction + secret-safe output; separate network namespace per app + own `systemd-resolved`/`dnsmasq` + mounted `resolv.conf`; `unshare`/`bwrap`/`firejail`; per-app DNS proxy; `nftables` output by uid/gid/cgroup + `TPROXY`/`REDIRECT`; `LD_PRELOAD` not robust; per-app exclusions TgWsProxy; `nfqws2` per-app не назначает DNS; backup/rollback + tests; **не реализовано**.
- **protocol hardening** (plan 7): `dns_protocol=plain|dot|doh`, `DNSSEC`, `bootstrap`, `tls_name`, endpoint validation; no silent downgrade/fallback; raw DNS wire/RFC8484 fallback; **не реализовано** для system; `nfqws2` DNS extraction plain UDP53.

---

## Безопасные инварианты (всегда)

- **`nothing applied`** в safe dry-run; `nothing_applied=true`; `dry_run=true`; no restart; no raw DNS persisted; no secrets.
- `nfqws2_changed=true` **only real `nfqws2_mdig_apply` success + explicit_confirm + root/helper + backup verify + smoke + rollback**; `nfqws2_changed=false` default + restored on rollback.
- `mdig_changed=false`, `system_dns_changed=false`, `nftables_changed=false`, `tgwsproxy_changed=false`, `nfqws2_restart=false` (restart only explicit real apply), `apply_all=false`, `scope=zapret_only`.
- `nfqws2`, `mdig`, `systemd-resolved`, NetworkManager, **system DNS**, `nftables`, ipset/hostlist, TgWsProxy **не меняются** в dry-run; system DNS не меняется даже в `nfqws2_mdig_apply`.
- `no_silent_system_dns_fallback=true`, no silent custom→system, no silent downgrade, no arbitrary shell, no secrets, no public, no history rewrite; backups private; `nfqws2_mdig_smoke.ok`=rc0 not IP; **`nfqws2_changed=true` ≠ `nfqws2_mdig_smoke`**.
- `kws2.*`/`kws4.*`, TgWsProxy/CF excluded; `limit` 5/10/20; `service=zapret|zapret2`; `nfqws2` base `/opt/zapret2`.
- `nfqws2` droproot `UID=2147483647` readable `--hostlist`/`--ipset` after setuid (`test_list_files`); baseline `nfqws2 --dry-run` without hostlist ≠ smoke.

---

## Практически сейчас (следующий безопасный шаг)

После `nfqws2_mdig_smoke=true`:

1. **шаг 2 `nfqws2_mdig_backup_preview`**,  
2. затем **шаг 3 `nfqws2_mdig_apply_dry_apply`**,  
3. затем **шаг 4 `nfqws2_mdig_apply_readiness`**.  

Всё read-only/no-change, `nothing applied`, `nfqws2_changed=false`. 

**Real apply (`nfqws2_mdig_apply`, `nfqws2_changed=true`, `systemctl restart zapret2`, `80-dns-intercept`/`nftables`, `systemd-resolved` per-domain, `apply_all`, per-app) — только отдельно, явно**: `explicit_confirm=true`, root/helper (`linfix-helper nfqws2_mdig_apply` / `pkexec`), `scope=zapret_only`, `apply_all=false`, `limit∈{5,10,20}`, `service=zapret|zapret2`, readiness ok, dry-run first, полный backup+verify, `restart=…` explicit, smoke + `nfqws2 + mdig` + UDP53/`80-dns-intercept`, rollback, **не из safe dry-run**, не смешивать с system-DNS routing. Ничего не применяем без явного разрешения.
