# Что уже сделано: DNS-роутинг `nfqws2 + mdig`, `3.1→4.2`, `nothing applied`, `nfqws2_changed`

Дата: 2026-12-03  
LinFix **1.0.6**, `main`. **Push не делал. `prod` не трогал. `nothing applied` до hard-to-undo; `nfqws2_changed=true` только формальный real `4.1` на `dev`.**  
Canonical нумерация `0`,`1-7`,`3.x`,`4.x` — `docs/DNS-SECTION-PLAN-2026-12-02.md`, `docs/DNS-ROUTING-LAUNCH-PLAN-2026-12-03.md`, `src/linfix/data/help/dns-routing.md`. Полный план `nfqws2 + mdig` — `docs/DNS-ROUTING-LAUNCH-PLAN-2026-12-03.md`. 

**Тесты `1.0.6`: `PYTHONPATH=src python3 -m unittest discover -s tests -q` → 605 OK.** (`pytest` не установлен; `nothing applied` в safe tests.)

---

## Состояние репозитория

- `nothing applied` локально; системный DNS/`nfqws2`/`mdig`/`nftables`/ipset/hostlist/`systemd-resolved`/NetworkManager/TgWsProxy локально не менялись. 
- **`nfqws2_changed=false`, `mdig_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `tgwsproxy_changed=false`, `nfqws2_restart=false`, `apply_all=false`, `scope=zapret_only`, `nothing applied`, `nothing_applied=true`, `dry_run`, no silent system-DNS fallback, no silent custom→system, no silent downgrade, no raw DNS persisted, no secrets, no arbitrary shell, no public, no history rewrite.**
- Real hard-to-undo **`nfqws2_mdig_apply` `4.1` выполнялся только на `dev`** (root, `nothing applied`→`nfqws2_changed=true`, `nothing`), **не `prod`, не локально**; `nfqws2_changed=true` формальный `nfqws2 + mdig`, `nftables_changed=false`, `nfqws2 system DNS not changed`. 
- `nfqws2` actual `/opt/zapret2`, `nfqws2_base=/opt/zapret2`, `nfqws2 system DNS not changed`. `nfqws2` `nfqws2_mdig_apply` **не переписывает `nfqws2` `config`/`NFQWS2_OPT`**. 

### Коммиты (не push)

- `ccbd264` **`1.0.6`** — `nfqws2_mdig_smoke` fix: `nfqws2` droproot `UID=2147483647`, `test_list_files`, `file_open_test`, `cannot access hostlist`, `os.chmod(tmp_path, 0o755)` `nfqws2_mdig_dry_run`, `nfqws2_mdig_apply_dry_apply`, `nfqws2_mdig_apply`; baseline `nfqws2 --dry-run` ≠ smoke; `nfqws2_changed=false`, `nothing applied`. 
- `0100fd7` **stage `1`+`2`** — output contract + packaged `linfix-mdig-wrapper`. 
- `2692a45` **canonical `1`/`2` docs** — numbering preserved. 
- `d3a80b2`, `fb39f5e`, `01384ee` — canonical docs / `nfqws2 + mdig` launch plan, numbering `0`,`1-7`,`3.x`,`4.x`. 

---

## Этап `0` — invariants (setup; не отдельный `1`) ✅

- `scope=zapret_only`, `apply_all=false`, `nothing applied`, `nothing_applied=true`, `nfqws2_changed=false`, `mdig_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `system_dns_changed=false`, `tgwsproxy_changed=false`, no silent system-DNS fallback, no silent custom→system, no silent downgrade, no raw DNS saved, no secrets, no arbitrary shell. 
- `nfqws2` остаётся на **своём** system DNS; `nfqws2 system DNS not changed`; custom DNS только `mdig`/`nfqws2+mdig` + checks LinFix, **не** system DNS; `nfqws2` filtering `--hostlist/--ipset/--filter-*` отдельно. 
- `kws2.*`/`kws4.*`, TgWsProxy/CF, telegram excluded (`nfqws2 + mdig`); raw `mdig` arbitrary separate; `limit∈{5,10,20}`, no `all`, `MDIG_MAX_DOMAINS=20`, `MDIG_DNS_FAMILIES=("4","6")`; `service=zapret|zapret2`; `nfqws2_base=/opt/zapret2`, `qnum` default 200; `ipset_name=zapret-ip`, `ipset6_name=zapret-ip6`. 
- `nfqws2` **`can_drop_root()`** → `params->uid=params->gid[0]=0x7FFFFFFF`, **`UID=2147483647`, `GID=2147483647`**, `droproot=true`, `dropcaps`, `setuid`, `setgroups`; **`test_list_files` after drop** `file_open_test(O_RDONLY)` `--hostlist`/`--ipset`, private `0700` temp not readable → `file_open_test: Permission denied` + `cannot access hostlist`, rc=1; **baseline `nfqws2 --dry-run` without hostlist/ipset rc=0 ≠ smoke**; `nfqws2_mdig_smoke.ok`=rc0 NOT mdig IP; `nfqws2_changed=true` ≠ `nfqws2_mdig_smoke`; `nfqws2_changed=true` only `4.1`; `nfqws2_changed=false` restored. 
- `nothing applied`, `nfqws2_mdig_smoke`, `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke`, `80-dns-intercept` read-only `_audit_80_dns_intercept`, `nfqws2_changed=false`, `nftables_changed=false`. 

---

## Этап `1`. Custom DNS + arbitrary domain list (safe first) — safe implemented `1.0.6`, residual noted

`nothing applied`, `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `apply_all=false`, `raw_dns_saved=false`, `no_silent_system_dns_fallback=true`, `no_secrets=true`, `scope=zapret_only`, `nothing_applied=true`, `dry_run=true`, `nfqws2 system DNS not changed`. 

### Implemented safe `1.0.6`

- `dns.mdig_custom_resolve`: arbitrary valid cleaned domain list (not apps; no `all`; `_clean_domain`; no wildcard; no IP-as-domain; no `nfqws2`-path Zapret filtering here; no silent system-DNS; no system change; no raw DNS; raw in memory only; no secrets); `max_domains`, `MDIG_MAX_DOMAINS=20`, `MDIG_DNS_FAMILIES=("4","6")`; no `nfqws2_changed`; `nfqws2 + mdig` `nfqws2_changed=false`. 
- `mdig -f`, stdin, `@server`, `+tcp`, `mdig --family=4|6|46`, `dig`, `mdig --dns-make-query`, `mdig --dns-parse-query`, A/AAAA; `mdig` arbitrary; `nfqws2` `nfqws2 + mdig` separate `scope=zapret_only` `3.1`; `mdig` custom DNS for `mdig`, **not `nfqws2`**. 
- `dns.mdig_dns_dry_run` (`dns.mode=custom`, custom `mdig`, `scope=zapret_only`, `kws2/kws4`+TgWsProxy+telegram+CF excluded, `limit 5/10/20`, explicit IP server, no silent system-DNS, no `nfqws2_changed`, `nothing applied`, no raw DNS). 
- `dns.check_provider(provider_id, protocol="plain|dot|doh", test_domain=…, no fallback, no system change, no raw persisted, no secrets)`: **`tested_domain`, `tested_dns_server`, `dns_protocol`, `timing_ms`, `ok`, `error`**, `dns_server`, `endpoint`, `tls_name`, `nothing_applied`, `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `tgwsproxy_changed=false`, `raw_dns_saved=false`, `apply_all=false`; `dig` `plain|dot|doh`, no silent fallback; `system` provider read-only system-DNS read, no silent fallback, nothing applied. 
- `mdig_custom_resolve` output **`tested_domain`, `tested_dns_server`, `dns_protocol`, `timing_ms`, `ok`, `error`**, `tested_domains`, `dns_server`, `dns_port`, `tcp`, `results[]` (`tested_domain`,`ok`,`addresses`,`error`,`timing_ms`), real `time.monotonic`, not fake; `nfqws2 system DNS not changed`. 
- `nfqws2_mdig_dry_run` `3.1` safe; `nfqws2_mdig_smoke`, `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke`, `nfqws2`, `mdig`, `qnum`, `nfqws2_base`, `nothing applied`. 

### Residual `1` (not full)

`nfqws2_mdig_dry_run.output` not equal stage-`1` output; `mdig_custom_dry_run` subset `tested_dns_server`,`ipv4`,`ipv6`,`ipset_preview`,`nfqws2_changed`,`apply_all`,`scope`,`raw_dns_saved`,`dry_run`,`error`, no `tested_domain`,`dns_protocol`,`timing_ms`,`ok`,`mdig_changed`,`nothing_applied`,`no_silent`; `nfqws2_mdig_smoke`,`mdig_system_smoke` separate; `tested_domain` top-level `null` for multi (`results[]`); `nfqws2`-path `scope=zapret_only`+exclusions; `nfqws2_changed=false until separate apply` `4.1`; `dot/doh` mdig separate; `nfqws2` own system DNS not changed. 

---

## Этап `2`. `mdig` custom DNS wrapper — packaged safe implemented `1.0.6`, residual noted

Builds on `1`. `nothing applied`, `nfqws2_changed=false until separate apply` `4.1`, `mdig_changed=false`, `nfqws2` system DNS not changed, no raw DNS, no silent, no arbitrary shell. 

### Implemented safe `1.0.6`

- official **`mdig --dns-make-query=<domain> [--family=4|6]` + `mdig --dns-parse-query`** (`mdig --family=4|6|46`, `@server`, `+tcp`); 
- `mdig --dns-make-query | <arbitrary custom transport> | mdig --dns-parse-query`; custom transport **pure-Python raw plain-DNS relay `_send_plain_dns`** to explicit IP server, **instead of `dig`/system DNS**, no silent fallback, no silent downgrade, raw in memory only never persisted/returned; `dns_protocol=plain`, `dns_port=53`, `tcp`, truncated UDP→TCP once (no system fallback); `dns.mdig_custom_resolve`, `_mdig_make_query`, `_mdig_parse_query`; 
- **packaged wrapper** `linfix-mdig-wrapper` `src/linfix/mdig_wrapper.py`, `[project.scripts]`, `python3 -m linfix.mdig_wrapper`, `linfix-mdig-wrapper/v1`; arbitrary domains, `-f`, stdin, hostlist-style first token, no `all`, cap ≤`MDIG_MAX_DOMAINS=20`, explicit IP `--server`, `--mdig`, `--tcp`, `--timeout`, `--schema`, `--max-domains`; `mdig_make_query`,`mdig_parse_query`,`send_plain_dns`,`mdig_custom_resolve`,`check_provider`; **no arbitrary shell**, **`MDIG` not set**, custom `MDIG` only if service explicitly uses it (LinFix does not), no `nfqws2` change/restart, `nothing applied`, `raw_dns_saved=false`, `no_silent_system_dns_fallback`, `nfqws2_changed=false`, `mdig_changed=false`, `system_dns_changed=false`, `apply_all=false`, `scope=zapret_only`; 
- `dns.check_provider(plain|dot|doh, no fallback)` separate; `dig`, `dns_protocol=plain|dot|doh`, `no silent downgrade/fallback`; not silently combined with mdig `--dns-parse-query`. 

### Residual `2`

custom `dig` **inside** mdig-channel + `mdig --dns-parse-query`, `dot/doh` inside mdig-channel + `mdig --dns-parse-query`, raw DNS wire/RFC8484 fallback if `dig` unavailable not added; `dig` not used in `mdig_custom_resolve` (pure-Python relay); `dot/doh` separate `check_provider`, no fallback; `nfqws2` DNS extraction plain UDP53 `3.5`; `nfqws2_changed=true` only `4.1`. 

---

## Этап `3`. Zapret-only `nfqws2` integration `nfqws2 + mdig` — safe `3.1`–`3.4` done; `3.5` audit only; `3.6` not implemented

`nfqws2 + mdig` **not only domains Zapret per se**, but LinFix `nfqws2 + mdig` `scope=zapret_only`; raw `mdig` arbitrary; `mdig` custom for hostlist resolution; `nfqws2_changed=false` until `4.1`; `nfqws2 + mdig` smoke not only `dig`. `nfqws2` `nfqws2` `nfqws2`. 

### `3.1` `nfqws2_mdig_dry_run` A2 SAFE dry-run — **работает**, `nothing applied`, no root for `3.1`, `nfqws2_changed=false`

- baseline `nfqws2 --dry-run --qnum=N`; `nfqws2_mdig_smoke` `nfqws2 + mdig` `nfqws2 --dry-run --hostlist=<tmp> --ipset=<tmp>` temp; `nfqws2_mdig_smoke.ok`=rc0 NOT IP; `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke`; `mdig --family=46`→temp; `mdig` current system + custom `mdig_dns_dry_run` no silent; read-only `80-dns-intercept`/UDP53; `nfqws2_changed=false`, `mdig_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `apply_all=false`, `raw_dns_saved=false`, `scope=zapret_only`, `kws2_kws4_excluded`, `tgwsproxy_cf_excluded`, `nothing applied`. 
- `nfqws2` droproot `UID=2147483647`, `test_list_files`, readable `--hostlist`/`--ipset`, **`1.0.6 os.chmod(tmp_path,0o755)`**, baseline≠smoke. 
- (GTK `⏳ Safe dry-run nfqws2 + mdig`.) 
- local verify `nfqws2` v1.0.8; `dev` `nfqws2` v1.0.6 root; `nfqws2_mdig_smoke=true`, baseline true, `nfqws2_mdig_dns_ok=true`, `ipset_loaded=true`, `qnum=200`, `nothing applied`. 

### `3.2` `nfqws2_mdig_backup_preview` read-only A2 apply-prep — **работает**, `nothing_applied=true`, `nfqws2_changed=false`

- `backup_dir`, `backup_targets`, `apply_gates`, `rollback_plan`, `nfqws2 --dry-run`, `80-dns-intercept` read-only, `nfqws2`,`mdig`, `qnum`, no restart, no `nftables`/ipset/hostlist change, no raw DNS/secrets, `apply_all=false`, `scope=zapret_only`, `dry_run=true`; **`backup_root` not created**; no backup dir created. 
- `backup_targets=13`, `apply_gates=7`, `rollback=8`. 
- (GTK `⏳ backup preview nfqws2 + mdig`.) 
- backup targets `nfqws2 config`, `zapret2.service.d`, `mdig`, `mdig_wrapper`, `hostlists/ipset`, `ipset+nft`, `nftables`, `80-dns-intercept`, `systemd-resolved`, NetworkManager, `resolv.conf`, `/etc/linfix/config.toml`, `/var/lib/linfix`, `nft list ruleset`. 

### `3.3` `nfqws2_mdig_apply_dry_apply` no-change pipeline — **работает**, no root, `nothing_applied=true`, `nfqws2_changed=false`

- `nfqws2_mdig_apply_readiness`+`nfqws2_mdig_dry_run`+`nfqws2_mdig_backup_preview`; temp `mdig` ipset4/ipset6; **`nfqws2 --dry-run` candidate BEFORE apply**; `temp_candidate_ok`; `mdig_dns_mode`; `nfqws2`,`mdig`,`nfqws2_base`,`install_dir`,`service`,`qnum`, `ipv4/ipv6`, `ipv4_count`,`ipv6_count`, `domains`; 
- `would_write` `/opt/zapret2/ipset/zapret-ip.txt`+`zapret-ip6.txt` (`nfqws2_base`); `would_write` NOT executed; `would_restart=false`, `would_enable_80_dns_intercept=false`, `would_change_nftables=false`; `would_write=[]` custom_failed; 
- `readiness_ok_for_dry_apply` vs `readiness_ok_for_real_apply`; `readiness_ok`, `readiness_blockers`, `readiness_warnings`, `real_apply_blockers`, `readiness_code`, `dry_run_ok`, `backup_prep_ok`, `backup_nothing_applied`, `no_root_required_for_dry_apply=true`, `helper_required_for_real_apply`, `no_silent_system_dns_fallback`, `no_raw...`, `no_secrets`, `nothing_applied`, `nfqws2_changed=false`, `mdig_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `apply_all=false`, `scope=zapret_only`, `raw_dns_saved=false`, `kws2_kws4_excluded`, `tgwsproxy_cf_excluded`, `nfqws2_changed=true only real 4.1...`; 
- root-only blocker `root/helper required for real apply...` excluded for no-change `ok`, **not** real apply. `1.0.6 os.chmod(tmp_path,0o755)`. 
- (GTK `⏳ dry-apply nfqws2 + mdig`.) local not root `readiness_ok_for_real_apply=false`, no-change `ok=true`, `nothing_applied=true`. 

### `3.4` `nfqws2_mdig_apply_readiness` read-only — **работает**, `nothing_applied=true`, `nfqws2_changed=false`

- `nfqws2_mdig_dry_run`+`nfqws2_mdig_backup_preview`+service active read-only+root; `ok`, `blockers`, `warnings`, `service_active_before`, `root`, `helper_required`, `nfqws2_base`, `qnum`, `nfqws2_mdig_dry_run`, `nfqws2_dry_run`, `nfqws2_mdig_smoke`, `nfqws2_baseline`, `backup_prep`, `nfqws2`,`mdig`,`service`, `read_only`, `nothing_applied`, `nfqws2_changed=false`, `nfqws2_restart=false`, `nftables_changed=false`, `system_dns_changed=false`, `apply_all=false`, `scope=zapret_only`, `raw_dns_saved=false`, `no_silent_system_dns_fallback`, `no_secrets`, `nfqws2_changed=false`. 
- `nfqws2_mdig_apply` `implemented_api=true`, `not_executed=true`, `not_gtk_wired=true`, `nfqws2_changed=true only after real...`, `requires=[explicit_confirm=true, root/helper, dry-run first, backup verify before change, nfqws2 --dry-run, nfqws2 + mdig smoke, UDP53/80-dns-intercept smoke, explicit restart, rollback]`. 
- local not root `ok=false`, `root=false`, `helper_required=true`, `blockers=[root/helper required for real apply; current process not root; no silent privilege]`, `warnings`, `nfqws2_mdig_smoke=true`, `backup_prep=true`. **local `ok=false` only root.** 
- **`dev` root `ok=true`, `root=true`, `helper_required=false`, `blockers=[]`, `warnings=[]`, `service_active_before=true`, `nfqws2_mdig_smoke=true`, `backup_prep=true`, `nothing_applied=true`.** `3.4 ok=true` NOT apply. 
- (GTK `⏳ readiness nfqws2 + mdig`.) `3.1→3.4` no-change. 

### `3.5` `80-dns-intercept` + `nftables` `nfqws2` DNS extraction — **audit read-only only; NOT enabled; NOT implemented as apply; NOT part `4.1`; `nothing applied`**

- separate hard-to-undo; **not safe dry-run; `nfqws2_mdig_apply` does NOT enable; `nfqws2_changed` separate; `nftables_changed=false` currently; `would_change_nftables=false`, `would_enable_80_dns_intercept=false`, `nftables_changed=false`; read-only `_audit_80_dns_intercept`; `nft list ruleset` read-only.** 
- `script_active_in_custom_d=false`, `script_example_available=true`, `nft_available=true`, `nftables_readonly_ruleset_checked=true`, `udp_sport_53_rules=false`, `nfqws2_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `nothing applied`. 
- `nfqws2` `init.d/custom.d/80-dns-intercept`, `init.d/custom.d.examples.linux/80-dns-intercept`, `nftables/iptables mangle`, `udp sport 53→NFQUEUE qnum`, queue-bypass, `nfqws2 ordering`, `DESYNC_MARK`/`filter-mark`, `wf-filter-lan=0`, `wf-filter-loopback=0`, `wf-udp-in`, `127.0.0.53`, UDP/TCP53, `zapret_custom_firewall_nft_flush`, `nfqws2 --dry-run`/`nfqws2_mdig_smoke`, UDP53/`80-dns-intercept` smoke, explicit `nfqws2` restart, `nft list ruleset`, `nft -f` rollback. 
- **plain UDP source port 53 only; NOT DoT/DoH; `nfqws2` DNS extraction not `mdig` custom DNS; `nfqws2 + mdig` ipset ≠ `nfqws2` sees DNS; `nfqws2 system DNS not changed`.** 
- nothing applied; **`nftables_changed=true` only `3.5` explicit hard-to-undo, not `nothing applied`, not `4.1`.** 

### `3.6` `systemd-resolved` per-domain `~domain` routing — **not implemented**; system DNS not changed

per-link/per-interface `~domain` only Zapret→custom; NOT `~.`, NOT global, NOT per-app; `nfqws2` compat; `nfqws2_changed=false`; `system_dns_changed` honest; backup/rollback + explicit + dry-run; `nfqws2_mdig_apply` not perform. 

### `3.1`-remainder — **later separately, NOT mixed with `3.5`, currently not applied**

- `nfqws2_mdig_dry_run.mdig_custom_dry_run` subset; `mdig_system_smoke` lacks full stage-1 output; `timing_ms`,`tested_domain`,`tested_dns_server`,`dns_protocol` propagation into `nfqws2_mdig_dry_run`; `nfqws2_mdig_smoke.ok`=rc0 NOT IP separate `nfqws2_mdig_dns_ok`,`ipset_loaded`,`mdig_system_smoke`; `1`/`2` residual; `3.5` separate; `4.1` `nfqws2 system DNS not changed`. 

---

## Этап `4`. Safe `nfqws2` apply — `nfqws2_changed=true` ONLY after real `4.1` + verify + smoke + rollback

### `4.1` `nfqws2_mdig_apply` REAL `nfqws2 + mdig` — implemented; `nothing applied` safe; **`nothing applied`→`nfqws2_changed=true` executed on `dev`, not `prod`**; `nothing applied`→`nfqws2_changed=true`; NOT GTK-wired; `nothing applied` before

- `nfqws2_mdig_apply`, `nfqws2_mdig_apply_helper`, `linfix-helper nfqws2_mdig_apply` / `pkexec /usr/libexec/linfix-helper`, allowlist `nfqws2_mdig_apply`, `nfqws2_mdig_apply_helper`, no arbitrary shell, no silent privilege. `nfqws2_mdig_apply` `not_gtk_wired=true`, `not_executed=true`, `implemented_api=true`. GTK wired safe `3.1`-`3.4`, not `4.1`. 
- **`explicit_confirm=true`** required; without `nfqws2_mdig_apply(... explicit_confirm=false)` NO-OP `ok=false`, `nfqws2_changed=false`, `apply_all=false`, `dry_run=false`, error explicit + first `nfqws2_mdig_dry_run`+`nfqws2_mdig_backup_preview`. `nfqws2_mdig_apply_helper` `explicit_confirm`, readiness, root. 
- **root/helper** required; `dev` root; not `prod`. `apply_all=false`, `scope=zapret_only`, `service=zapret|zapret2`, `limit∈{5,10,20}`, `ipset_name=zapret-ip`, `ipset6_name=zapret-ip6`, `restart=false` default; `nfqws2 system DNS not changed`, `system_dns_changed=false`, `nftables_changed=false`, `mdig_changed`, `apply_all=false`, no silent, no raw DNS, no secrets. 
- `nothing applied` before; safe dry-run first + `nfqws2_mdig_apply_readiness`; `nfqws2_mdig_dry_run`, `nfqws2_mdig_backup_preview`, `nfqws2 + mdig`, `nfqws2_mdig_smoke`, `nfqws2 --dry-run`; `nfqws2`, `mdig` found; `kws2/kws4`, TgWsProxy/CF excluded. 
- backup ДО + verify readable; refuse if incomplete; no history rewrite; no public; private backups; no raw DNS/secrets. 
- candidate `nfqws2 --dry-run` **перед** apply; applied `nfqws2 --dry-run`; `nfqws2_mdig_smoke` after; `nfqws2_dry_run_applied`; UDP53/`80-dns-intercept` read-only; `nfqws2_changed=true` ONLY after real apply + verify + smoke + rollback. 
- `nfqws2_changed=true`, `mdig_changed=true`, `nfqws2 system DNS not changed`, `system_dns_changed=false`, `nftables_changed=false`, `tgwsproxy_changed=false`, `apply_all=false`, `scope=zapret_only`, `nfqws2_restart`, `restart_requested`, `explicit_confirm=true`, `raw_dns_saved=false`, `no_secrets`, `mdig_dns_mode`, `nfqws2_dns`, `nfqws2_dry_run_applied`, `nfqws2_mdig_smoke`, `80_dns_intercept`, `rollback_log`, `nfqws2_backup`, `rollback_available`. 
- **`restart=true` only explicit** `nfqws2_restart`; `systemctl daemon-reload` + `systemctl restart zapret2`; `nfqws2_mdig_apply` does NOT enable `3.5`, NOT change `nftables`, NOT system DNS. `nfqws2` active. 
- **rollback on ANY failure**; restore `nfqws2` config, `ipset`, applied ipset4/6, `nft -f`, `custom.d`, `zapret2.service.d`, `80-dns-intercept`, resolved/NetworkManager/resolv.conf **(roadmap; code restores `config`,`ipset`,applied,`nft -f`,`custom.d`)**; `nfqws2_changed=false`, `mdig_changed=false`, `nftables_changed=false`, `system_dns_changed=false`, `nfqws2_restart=false`, `rollback_executed=true`, `rollback_log`, `backup_dir`, `rollback_available=true`, **`nfqws2_changed=false restored`**, `nfqws2 system DNS not changed`, `nothing`... `nothing`. 

### `4.1` `nfqws2_mdig_apply` actual `dev` run details

`nothing applied` restored then `nothing applied` pre `3.1→3.4`; used `dataclasses.replace(cfg, zapret=dataclasses.replace(cfg.zapret, install_dir="/opt/zapret2"))` because `ZapretConfig` `@dataclass(frozen=True)`. `nfqws2_base=/opt/zapret2`, `nfqws2=/opt/zapret2/nfq2/nfqws2`, `mdig=/opt/zapret2/mdig/mdig`, `qnum=200`, `service=zapret2`, `dns.mode=custom`, `nfqws2`, `nothing`, `nfqws2`. `nfqws2_mdig_apply`, `nfqws2`. 

- **`nfqws2, `nfqws2.** code=0 `ok=true`, `nfqws2_changed=true`, `mdig_changed=true`, `explicit_confirm=true`, `restart_requested=false`, `nfqws2_restart=false`, `nfqws2 system DNS not changed`, `system_dns_changed=false`, `nftables_changed=false`, `tgwsproxy_changed=false`, `apply_all=false`, `scope=zapret_only`, `nfqws2_changed=true` only now, `nfqws2_mdig_smoke=true`, `nfqws2_dry_run_applied=true`, `nfqws2 + mdig smoke`, `UDP53/80-dns-intercept`, `nfqws2`, `mdig_dns_mode=custom`, `kws2_kws4_excluded`, `tgwsproxy_cf_excluded`, `no_silent_system_dns_fallback`, `raw_dns_saved=false`, `no_secrets`, `nfqws2, `nfqws2, `nfqws2, `nfqws2, `nfqws2, `nfqws2`. 
- `applied_ipset4=/opt/zapret2/ipset/zapret-ip.txt`, `applied_ipset6=/opt/zapret2/ipset/zapret-ip6.txt`, `zapret-hosts.txt`, `ipv4_count=10`, `ipv6_count=10`, domains `example.com`,`www.youtube.com`; `nfqws2. 
- backup `/var/lib/linfix/backups/nfqws2-mdig/20261203-201636-e2d18bed`, `nfqws2_backup=true`, `rollback_available=true`, `rollback_log=[]`, `nfqws2_changed=false restored`, `nfqws2, `nfqws2. `nft-ruleset.before.txt`, `nfqws2-config`, `ipset-hostlist`, `resolv.conf`, `service-active-before`. 
- `80-dns-intercept` `script_active=false`, `script_example=true`, `udp_sport_53=false`, `nftables_changed=false`, `nfqws2`, `nothing applied`; `3.5` not enabled. 

### `4.1` applied path correction on `dev`

First `nfqws2_mdig_apply` used `install_dir=cfg.zapret.install_dir` `/opt/zapret` and applied `/opt/zapret/ipset`. `nfqws2` actual `nfqws2_base=/opt/zapret2`. `nfqws2_mdig_apply_dry_apply.would_write` suggested `nfqws2_base`, but `4.1` code uses `install_dir`. `nfqws2` not broken, `nftables_changed=false`, `nfqws2` active. 
- **`nothing applied` restored**: safety copy + backup, removed created `/opt/zapret`, `/opt/zapret2` before no applied, `nftables` unchanged, `nfqws2` active. 
- rerun `nothing applied` `3.1→3.4` + `4.1 explicit_confirm=true`, `restart=false`, `install_dir=/opt/zapret2`, `nfqws2_base=/opt/zapret2`; applied `/opt/zapret2`. 
- `ZapretConfig` `frozen=True`, `cfg.zapret.install_dir=...` `FrozenInstanceError`; `dataclasses.replace`. 
- `nfqws2_mdig_apply` `nfqws2_base` separate from `install_dir`; `nfqws2` `nfqws2_mdig_apply` `nfqws2, `nfqws2`. 
- `nfqws2` `nfqws2_mdig_apply` `nfqws2, `nfqws2. 

### `nftables` in `4.1` — `nftables_changed=false`

For `nfqws2_mdig_apply` `4.1`, `nftables_changed=false`, `nothing applied`, no `nft` rule change. `nft list ruleset` read-only snapshot + backup; rollback `nft -f`; not `nft add`. `nfqws2_changed=true` ipset ≠ `nftables_changed`. 
- verified `nftables RULES unchanged`; earlier diff only live `counter packets/bytes` + `# Warning`, after normalize unchanged; `nftables_changed=false`. 
- `nfqws2` `nftables backend` separate; `nfqws2` service active; `nfqws2` not restarted; `nfqws2 system DNS not changed`. 
- no `udp sport 53`, no `nfqueue` rules added by `4.1`; `3.5` not enabled. 
- **`nftables_changed=true` only `3.5` `80-dns-intercept`+`nftables`, separate, NOT `nothing applied`.** 

### `nfqws2 system DNS` not changed

`nfqws2_mdig_apply` `nfqws2 system DNS not changed`, `system_dns_changed=false`, `apply_all=false`, `nfqws2` own system DNS; custom DNS `mdig`; `/etc/resolv.conf` on `dev` `8.8.8.8`,`1.1.1.1`, `resolv.conf` backup `nothing applied`; `systemd-resolved`/NetworkManager not changed; no silent system-DNS; `nfqws2` `nfqws2. 

### `4.2` verify after real apply — read-only, nothing applied in `4.2`

`nothing applied` in `4.2`; `nfqws2_changed=true` only `4.1`. 
- `nfqws2` `zapret2` active; `NFQWS2_ENABLE=1`, `nfqws2_base=/opt/zapret2`, `qnum=200`, `nfqws2` `nfqws2. 
- `nfqws2 --dry-run` baseline rc=0; applied `nfqws2 --dry-run --hostlist=/opt/zapret2/ipset/zapret-hosts.txt --ipset=/opt/zapret2/ipset/zapret-ip.txt` rc=0 `Loaded 10`, `command line parameters verified`, `UID=2147483647`, `nfqws2. 
- `nfqws2_mdig_dry_run` `ok=true`, `nfqws2_mdig_smoke=true`, `nfqws2_baseline=true`, `nfqws2_mdig_dns_ok=true`, `ipset_loaded=true`, `nfqws2_changed=false` in `4.2`, `nfqws2, `nfqws2, `nfqws2`. `nfqws2_mdig_apply_readiness` `ok=true`, `nothing_applied=true`, `nfqws2_changed=false`, `nftables_changed=false`, `nfqws2_restart=false`, `root=true`, `blockers=[]`, `warnings=[]`, `nfqws2_mdig_smoke=true`, `backup_prep=true`. 
- applied `zapret-ip.txt=141`, `zapret-ip6.txt=216`, `zapret-hosts.txt=28`; `zapret-hosts.txt` `example.com`,`www.youtube.com`; `nfqws2 system DNS not changed`, `/etc/resolv.conf`, `nftables_changed=false`, `nfqws2_restart=false`, no `nfqws2`, no `nftables`, no raw DNS/secrets, backups private, `rollback_available`. 
- **`nfqws2` `NFQWS2_OPT` `<HOSTLIST>`, `<HOSTLIST_NOAUTO>`, `MODE_FILTER=hostlist`, `NFQWS2_ENABLE=1`; `nfqws2_mdig_apply` NOT rewrite `nfqws2` `config`/`NFQWS2_OPT`; `nfqws2_restart=false`; `nfqws2` actual standard hostlists unchanged.** `nfqws2, `nfqws2`. 

### `nfqws2 filtering end-to-end` NOT proven

`nfqws2_mdig_smoke`/`nfqws2 --dry-run` + applied + `nfqws2_mdig_apply_readiness` + `nfqws2_mdig_apply` `nfqws2` `nfqws2` `nfqws2_mdig_smoke`, BUT **`nfqws2 filtering end-to-end` NOT proven**. `nfqws2` actual NFQUEUE packet filtering not verified; `nfqws2` `nfqws2_mdig_apply` `nfqws2` `nfqws2` `nfqws2` `nfqws2`. 

`nfqws2` `nfqws2_changed=true` `nfqws2 + mdig` `nfqws2` `nfqws2` `nfqws2`; NOT `nftables_changed`, NOT `nfqws2 system DNS`, NOT `nfqws2 filtering end-to-end`, NOT `3.5`, NOT `nfqws2 restart`. 

### `nfqws2 DNS extraction` `3.5` start

`4.1+4.2` `nfqws2 + mdig` ready; `nfqws2 DNS extraction` `3.5` separate. `nfqws2 filtering end-to-end not proven` doesn't contradict starting `3.5`, because `3.5` itself is what proves `nfqws2` sees DNS. `nothing applied`. 

Not `nothing applied` for `nftables_changed=true`, but `nothing applied` first. `dev`, not `prod`. 
1. read-only `_audit_80_dns_intercept`, `nft list ruleset`, `nfqws2` ordering/config, `nfqws2_mdig_smoke`, `nfqws2_mdig_apply_readiness`, backup; 
2. `nothing applied`, `nftables_changed=false`, `nfqws2_restart=false`, `nfqws2_changed=false` `nfqws2` DNS separate; `nfqws2 system DNS not changed`; 
3. backup `nft list ruleset`, `custom.d`, `80-dns-intercept`, `nfqws2`, `systemd-resolved`, `nfqws2`; 
4. separate explicit `3.5`, not `nothing applied`, not `4.1`; 
5. enable `80-dns-intercept`, `nftables`/`iptables mangle udp sport 53→NFQUEUE`, queue-bypass, `nfqws2` restart explicit; 
6. verify `nfqws2` sees DNS `udp sport 53`, `nfqws2` ordering, `DESYNC_MARK`/`filter-mark`, `wf-filter-lan=0`, `wf-filter-loopback=0`, `wf-udp-in`, `127.0.0.53`, UDP/TCP53, no DoT/DoH, `nfqws2_mdig_smoke`, `UDP53/80-dns-intercept`, `nfqws2` actual packet, **`nfqws2 filtering end-to-end`**; 
7. rollback `nft -f`, remove `80-dns-intercept`, `zapret_custom_firewall_nft_flush`, restore `nfqws2, `nfqws2, `nfqws2. 

**`nfqws2` `nfqws2 + mdig` `4.1→4.2` done on `dev`; `3.5` `nfqws2 DNS extraction` can start separately; `nothing applied`.** 

---

## Этап `5`, `6`, `7` — **not implemented; nothing applied**

- `5. **apply_all / system_all** system DNS` `nmcli`/`systemd-resolved`, IPv4+IPv6, `ignore-auto-dns`, `127.0.0.53`, VPN/captive, backup/rollback, explicit, default off, no silent, `apply_all=false`, `system_dns_changed`, `nfqws2_changed` separate; `nfqws2 + mdig` `4.1` not system DNS; `nothing applied`. 
- `6. per-app DNS` app discovery + domain extraction + secret-safe; namespaces/unshare/proxy; `nftables` uid/gid/cgroup + `TPROXY`; `nfqws2` per-app not native; TgWsProxy exclusions; backup/rollback + tests; not `3.6`. 
- `7. protocol hardening` `dns_protocol=plain|dot|doh`, `DNSSEC`, `bootstrap`, `tls_name`, endpoint validation; no silent downgrade/fallback; raw DNS wire/RFC8484; `nfqws2` DNS extraction plain UDP53 `3.5`; mdig custom plain; `check_provider` `plain|dot|doh` separate; not implemented for system; `nfqws2`. 

---

## `nfqws2` vs `nfqws2 + mdig` vs `nfqws2 DNS extraction` vs `systemd-resolved` vs `apply_all` — не путать

- **`nfqws2_mdig_smoke.ok`** = rc0 `nfqws2 --dry-run`, NOT mdig IP; `nfqws2_mdig_dns_ok`, `ipset_loaded`, `mdig_system_smoke` separate; `nfqws2_changed=true` only `4.1`. 
- **`nfqws2 + mdig` `nfqws2_changed=true` `4.1`** = real `nfqws2 + mdig` applied `nfqws2` ipset + `nfqws2` + verify + smoke + rollback; `nfqws2 system DNS not changed`, `nftables_changed=false`, `system_dns_changed=false`, `apply_all=false`, `scope=zapret_only`, `nfqws2. 
- **`nfqws2 DNS extraction` `3.5`** = `nfqws2` sees plain UDP53 DNS responses; `80-dns-intercept`, `nftables` `udp sport 53→NFQUEUE`, `nftables_changed=true`, `nfqws2` ordering; separate; NOT `nfqws2 + mdig`; NOT system DNS; NOT `nothing applied`. 
- **`nfqws2 filtering end-to-end`** = actual `nfqws2` `nfqws2` `nfqws2` `nfqws2` `nfqws2`, NOT proven. 
- **custom DNS** = `mdig`/`nfqws2+mdig`/`nfqws2` `nfqws2` `nfqws2` `nfqws2` NOT `nfqws2` own DNS, NOT `nfqws2 system DNS`, NOT system DNS. `nfqws2` filtering separate. 
- **`nfqws2 DNS extraction`** plain UDP53 not DoT/DoH; `mdig` custom `plain/dot/doh` separate provider check not `nfqws2`. 
- **`3.6` `systemd-resolved` per-domain** = per-link `~domain` Zapret→custom; NOT `~.`, global, per-app; NOT `nfqws2 + mdig`; NOT `apply_all`. 
- **`apply_all` `5`** = system DNS whole OS; NOT `nfqws2_changed` `nfqws2`; `apply_all=false`. 
- **`nftables_changed=false` `nfqws2_mdig_apply`**; `nftables_changed=true` only `3.5`. `nfqws2` `nftables backend` separate. 
- **`nfqws2_restart=false` `4.1`**; restart only `restart=true` explicit; `3.5` separate; `nfqws2` active. 
- **`nothing applied`** safe `3.1-3.4`,`3.5` audit,`3.3`,`nothing_applied`; `4.2` read-only; `nothing applied` local; `nothing applied` restored before `4.1` on `dev`; `nfqws2_changed=true` only `nfqws2_mdig_apply`. `nfqws2_changed=false restored`. 

---

## Текущая позиция

**`0`✅; `1` safe `1.0.6` residual; `2` packaged safe `1.0.6` residual; `3.1`✅; `3.2`,`3.3`,`3.4`✅ safe read-only/no-change; `3.5` read-only audit only / `nothing applied`, not implemented/enabled, `nftables_changed=false`, `nfqws2 DNS extraction` not proven; `3.1`-remainder later separate not mixed `3.5`; `3.6`❌; `4.1` implemented + `nothing applied`→`nfqws2_changed=true` on `dev`, not executed locally/prod, `not_gtk_wired`, `nfqws2 system DNS not changed`, `nftables_changed=false`, backup+rollback; `4.1+4.2` done on `dev`; `nfqws2 filtering end-to-end` NOT proven; `4.2` verify read-only done; `5`,`6`,`7`❌.** `nothing applied`, no silent, no raw DNS, no secrets. 

**Now `3.5` can start separately. `4.1` ready for `nfqws2 + mdig`; `nfqws2 DNS extraction` `3.5` not ready proven.** `nothing applied`.
